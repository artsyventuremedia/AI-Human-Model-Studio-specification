"""Self-training identities.

1. Auto-training: when a model has enough approved identity references it automatically queues an identity-LoRA
   training job, and retrains once enough *new* references have been approved since the last training.
2. Self-curation: high-quality outputs of a model (clear face, high identity similarity, no QC flags) are proposed as
   new reference *candidates*. Candidates stay unapproved until the user approves them (user-controlled references),
   so a model never trains on images nobody reviewed.

Controls: per model `auto_train` (on by default) and organization policies
  auto_train_identity (bool, default true), auto_train_min_references (default 4),
  auto_train_retrain_delta (default 4), auto_curate_references (bool, default true).
Training runs on GPU workers in the `training` pool; without one, jobs wait in the queue with an explanatory message.
"""
from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    GenerationJob,
    JobStatus,
    JobType,
    ModelIdentityReference,
    ModelProfile,
    ModelStatus,
    ModelTrainingJob,
    Organization,
    OrganizationMember,
    User,
)

DEFAULT_MIN_REFERENCES = 4
DEFAULT_RETRAIN_DELTA = 4
DEFAULT_STEPS, DEFAULT_RANK, DEFAULT_LR = 1200, 16, 1e-4
# Self-curation thresholds: only clearly good, confidently scored outputs become candidates.
CANDIDATE_MIN_SIMILARITY = 0.80
CANDIDATE_MIN_FACE_PX = 120
MAX_PENDING_CANDIDATES = 12


def _policy(org: Organization, key: str, default):
    return (org.policies or {}).get(key, default)


def start_training(db: Session, m: ModelProfile, user: User, *, steps: int = DEFAULT_STEPS, rank: int = DEFAULT_RANK,
                   learning_rate: float = DEFAULT_LR, trigger_word: str | None = None,
                   trigger: str = "manual") -> ModelTrainingJob:
    """Queue identity-LoRA training on the model's approved references (shared by the API and auto-training)."""
    from app.services import identity, jobs

    identity.assert_model_usable(db, m)
    refs = [r for r in m.references if r.approved]
    if len(refs) < DEFAULT_MIN_REFERENCES:
        raise HTTPException(409, f"LoRA training needs at least {DEFAULT_MIN_REFERENCES} approved reference images "
                                 "(generate a reference set first)")
    word = trigger_word or m.lora_trigger or f"hm_{m.model_code[3:].lower()}"
    gj = jobs.enqueue(db, user, JobType.lora_training, prompt=f"photo of {word} person", model_id=m.id,
                      inputs={"reference_keys": [r.storage_key for r in refs]},
                      extra={"steps": steps, "rank": rank, "learning_rate": learning_rate, "trigger_word": word,
                             "gender": m.gender.value, "trigger": trigger}, num_images=0, priority=8, commit=False)
    t = ModelTrainingJob(model_id=m.id, generation_job_id=gj.id, steps=steps, rank=rank, learning_rate=learning_rate,
                         trigger_word=word, metrics={"reference_count": len(refs), "trigger": trigger})
    db.add(t)
    return t


def _training_in_progress(db: Session, model_id: uuid.UUID) -> bool:
    return db.scalar(select(ModelTrainingJob.id).join(GenerationJob, GenerationJob.id == ModelTrainingJob.generation_job_id)
                     .where(ModelTrainingJob.model_id == model_id,
                            GenerationJob.status.in_([JobStatus.queued, JobStatus.running])).limit(1)) is not None


def _refs_at_last_training(db: Session, model_id: uuid.UUID) -> int | None:
    t = db.scalar(select(ModelTrainingJob).where(ModelTrainingJob.model_id == model_id,
                                                 ModelTrainingJob.status == JobStatus.succeeded)
                  .order_by(ModelTrainingJob.created_at.desc()))
    return None if t is None else int((t.metrics or {}).get("reference_count", 0))


def _acting_user(db: Session, m: ModelProfile) -> User | None:
    """The model owner, with the request-scoped tenancy attributes jobs.enqueue expects."""
    user = db.get(User, m.owner_id)
    org = db.get(Organization, m.org_id)
    member = db.scalar(select(OrganizationMember).where(OrganizationMember.org_id == m.org_id,
                                                        OrganizationMember.user_id == m.owner_id))
    if user is None or org is None or member is None or not user.is_active or user.is_suspended or org.is_suspended:
        return None
    user.org_id, user.org, user.org_role = org.id, org, member.role
    user.exec_mode = user.target_device = user.quality_mode = None
    return user


def evaluate(db: Session, m: ModelProfile) -> str:
    """Decide whether to auto-train `m` now. Returns a short reason (also used by tests and the beat task)."""
    from app.services.notify import notify

    if m.status != ModelStatus.active or not m.auto_train:
        return "disabled for model"
    org = db.get(Organization, m.org_id)
    if not _policy(org, "auto_train_identity", True):
        return "disabled by organization policy"
    approved = sum(1 for r in m.references if r.approved)
    need = int(_policy(org, "auto_train_min_references", DEFAULT_MIN_REFERENCES))
    if approved < max(need, DEFAULT_MIN_REFERENCES):
        return f"waiting for references ({approved}/{max(need, DEFAULT_MIN_REFERENCES)})"
    if _training_in_progress(db, m.id):
        return "training already queued or running"
    last = _refs_at_last_training(db, m.id)
    delta = int(_policy(org, "auto_train_retrain_delta", DEFAULT_RETRAIN_DELTA))
    if m.lora_path and last is not None and approved - last < delta:
        return f"up to date ({approved - last}/{delta} new references since last training)"
    user = _acting_user(db, m)
    if user is None:
        return "owner unavailable"
    try:
        start_training(db, m, user, trigger="auto")
    except HTTPException as e:  # e.g. insufficient credits, quota, consent
        if not (m.identity_report or {}).get("auto_train_blocked_notified"):
            notify(db, m.owner_id, "model.auto_train_blocked", f"Automatic training of {m.name} is waiting",
                   body=str(e.detail)[:300], link=f"/identity?model={m.id}")
            m.identity_report = {**(m.identity_report or {}), "auto_train_blocked_notified": True}
        return f"blocked: {e.detail}"
    m.identity_report = {**(m.identity_report or {}), "auto_train_blocked_notified": False}
    notify(db, m.owner_id, "model.auto_train_started", f"{m.name} is training itself",
           body=f"An identity adapter is being trained on {approved} approved references.", link=f"/identity?model={m.id}")
    return "training queued"


def maybe_auto_train(db: Session, model_id: uuid.UUID) -> str:
    m = db.get(ModelProfile, model_id)
    return "missing" if m is None else evaluate(db, m)


def propose_candidate(db: Session, m: ModelProfile, *, storage_key: str, image_id: uuid.UUID, quality: dict,
                      view: str = "front") -> bool:
    """Self-curation: add a high-quality output as an unapproved reference candidate. Returns True if added."""
    from app.services.notify import notify

    org = db.get(Organization, m.org_id)
    if not _policy(org, "auto_curate_references", True) or not m.auto_train:
        return False
    sim, face_px = quality.get("identity_similarity"), quality.get("face_px") or 0
    if sim is None or sim < CANDIDATE_MIN_SIMILARITY or face_px < CANDIDATE_MIN_FACE_PX or quality.get("flags"):
        return False
    pending = sum(1 for r in m.references if not r.approved and r.source == "auto_candidate")
    if pending >= MAX_PENDING_CANDIDATES:
        return False
    db.add(ModelIdentityReference(model_id=m.id, storage_key=storage_key, source="auto_candidate",
                                  source_image_id=image_id, view=view, approved=False))
    if pending == 0:
        notify(db, m.owner_id, "model.reference_candidates", f"New reference candidates for {m.name}",
               body="High-quality images were proposed as identity references. Approve them to help the model "
                    "train itself.", link=f"/identity?model={m.id}")
    return True


def sweep(db: Session) -> dict:
    """Periodic safety net (Celery beat): evaluate every active auto-training model."""
    out: dict[str, int] = {}
    for m in db.scalars(select(ModelProfile).where(ModelProfile.status == ModelStatus.active,
                                                   ModelProfile.auto_train.is_(True))).all():
        reason = evaluate(db, m).split(":")[0].split(" (")[0]
        out[reason] = out.get(reason, 0) + 1
    return out
