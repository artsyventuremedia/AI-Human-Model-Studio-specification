"""Human model creation engine + identity consistency engine."""
import random
import re
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import serializers as S
from app.core.db import get_db
from app.core.deps import get_owned, require
from app.core.storage import get_storage
from app.models import (
    ConsentRecord,
    GeneratedImage,
    GenerationJob,
    Gender,
    JobType,
    ModelCategory,
    ModelIdentityReference,
    ModelProfile,
    ModelStatus,
    ModelTrainingJob,
    ModelVersion,
    User,
)
from app.schemas import (
    CategoryIn,
    ConsentIn,
    CreateModelGenerationIn,
    IdentityGenerateIn,
    ModelUpdateIn,
    ReferenceFromImageIn,
    ReferenceSetIn,
    RefineIn,
    SaveModelIn,
    TrainLoraIn,
)
from app.services import autotrain, identity, jobs, presets
from app.services.audit import audit
from app.services.prompts import build_prompt
from app.services.uploads import save_document_upload, save_image_upload

router = APIRouter(tags=["models"])
studio = require("studio:use")

VIEW_PROMPTS = {
    "front": ("headshot", "close_up", "front-facing portrait looking at camera"),
    "three_quarter": ("standing_three_quarter", "head_shoulders", "three-quarter view portrait"),
    "profile": ("side_profile", "head_shoulders", "side profile portrait"),
    "full_body": ("standing_front", "full_body", "full body shot standing"),
}


# ---------------------------------------------------------------- catalogue
@router.get("/presets")
def get_presets(_: User = Depends(studio)):
    return presets.PRESETS_PAYLOAD


@router.get("/categories")
def list_categories(user: User = Depends(studio), db: Session = Depends(get_db)):
    rows = db.scalars(select(ModelCategory).where(or_(ModelCategory.owner_id.is_(None), ModelCategory.org_id == user.org_id))
                      .order_by(ModelCategory.is_builtin.desc(), ModelCategory.name)).all()
    return [S.category(c) for c in rows]


@router.post("/categories", status_code=201)
def create_category(body: CategoryIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    slug = re.sub(r"[^a-z0-9]+", "-", body.name.lower()).strip("-")[:70] or "custom"
    if db.scalar(select(ModelCategory).where(ModelCategory.org_id == user.org_id, ModelCategory.slug == slug)):
        raise HTTPException(409, "You already have a category with this name")
    c = ModelCategory(owner_id=user.id, org_id=user.org_id, slug=slug, is_builtin=False, **body.model_dump())
    db.add(c)
    db.commit()
    return S.category(c)


@router.patch("/categories/{category_id}")
def update_category(category_id: uuid.UUID, body: CategoryIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    c = db.get(ModelCategory, category_id)
    if c is None or c.org_id != user.org_id:
        raise HTTPException(404, "Category not found (built-in categories are read-only)")
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    db.commit()
    return S.category(c)


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    c = db.get(ModelCategory, category_id)
    if c is None or c.org_id != user.org_id:
        raise HTTPException(404, "Category not found (built-in categories cannot be deleted)")
    db.delete(c)
    db.commit()


# ---------------------------------------------------------------- creation studio
@router.post("/generation/generate", status_code=202)
def generate_candidates(body: CreateModelGenerationIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    cat = None
    if body.category_id:
        cat = db.get(ModelCategory, body.category_id)
        if cat is None or (cat.org_id not in (None, user.org_id)):
            raise HTTPException(404, "Category not found")
    attrs = {**(cat.default_attributes if cat else {}), **body.appearance.model_dump(exclude_none=True)}
    prompt, negative = build_prompt(attrs, gender=body.gender, user_prompt=body.prompt,
                                    category_template=cat.prompt_template if cat else "",
                                    category_negative=cat.negative_prompt if cat else "", extra_negative=body.negative_prompt)
    st = body.settings
    seed = st.seed if st.seed is not None else random.randint(0, 2**32 - 1)
    job = jobs.enqueue(db, user, JobType.txt2img, prompt=prompt, negative_prompt=negative, user_prompt=body.prompt,
                       attributes={**attrs, "gender": body.gender}, width=st.width, height=st.height, steps=st.steps,
                       guidance_scale=st.guidance_scale, seed=seed, num_images=st.num_images, project_id=body.project_id,
                       extra={"category_id": str(cat.id) if cat else None, "purpose": "model_candidates"})
    return S.job(job)


@router.post("/generation/refine", status_code=202)
def refine(body: RefineIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    img = get_owned(db, GeneratedImage, body.image_id, user)
    src_job = db.get(GenerationJob, img.job_id) if img.job_id else None
    base = src_job.parameters if src_job else None
    prompt = ", ".join(x for x in [base.prompt if base else "", body.prompt] if x)
    job = jobs.enqueue(db, user, JobType.img2img, prompt=prompt, negative_prompt=base.negative_prompt if base else "",
                       user_prompt=body.prompt, attributes=base.attributes if base else {},
                       width=img.width, height=img.height, strength=body.strength, num_images=body.num_images,
                       seed=random.randint(0, 2**32 - 1), project_id=img.project_id,
                       inputs={"source_key": img.storage_key},
                       extra={"parent_image_id": str(img.id), "purpose": "model_candidates",
                              "category_id": (base.extra or {}).get("category_id") if base else None})
    return S.job(job)


@router.post("/generation/regenerate/{job_id}", status_code=202)
def regenerate(job_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    src = get_owned(db, GenerationJob, job_id, user)
    p = src.parameters
    job = jobs.enqueue(db, user, src.job_type, prompt=p.prompt, negative_prompt=p.negative_prompt, user_prompt=p.user_prompt,
                       attributes=p.attributes, inputs=p.inputs, extra=p.extra, width=p.width, height=p.height,
                       steps=p.steps, guidance_scale=p.guidance_scale, seed=random.randint(0, 2**32 - 1),
                       num_images=p.num_images, strength=p.strength, project_id=src.project_id, model_id=src.model_id,
                       photoshoot_id=src.photoshoot_id)
    return S.job(job)


# ---------------------------------------------------------------- model library
@router.post("/models", status_code=201)
def save_model(body: SaveModelIn, request: Request, user: User = Depends(studio), db: Session = Depends(get_db)):
    images = [get_owned(db, GeneratedImage, i, user) for i in body.image_ids]
    first_job = db.get(GenerationJob, images[0].job_id) if images[0].job_id else None
    p = first_job.parameters if first_job else None
    attrs = dict(p.attributes) if p else {}
    gender = attrs.pop("gender", None) or "female"
    cat_id = (p.extra or {}).get("category_id") if p else None
    m = ModelProfile(owner_id=user.id, org_id=user.org_id, model_code=identity.new_model_code(db), name=body.name, gender=Gender(gender),
                     status=ModelStatus.active, attributes=attrs, seed=images[0].seed,
                     category_id=uuid.UUID(cat_id) if cat_id else None, project_id=body.project_id, tags=body.tags,
                     negative_prompt="")
    db.add(m)
    db.flush()
    primary = body.primary_image_id or images[0].id
    for img in images:
        db.add(ModelIdentityReference(model_id=m.id, storage_key=img.storage_key, source="generated", source_image_id=img.id,
                                      is_primary=img.id == primary, view="front"))
        img.model_id = m.id
    db.flush()
    db.refresh(m)
    db.add(ModelVersion(model_id=m.id, version=1, snapshot=identity.snapshot(m), note="Initial identity", created_by_id=user.id))
    audit(db, user.id, "model.create", m, request, model_code=m.model_code)
    db.commit()
    db.refresh(m)
    _auto(db, m.id)
    return S.model_profile(m, detail=True)


@router.get("/models")
def list_models(status: ModelStatus | None = None, gender: Gender | None = None, category_id: uuid.UUID | None = None,
                favorite: bool | None = None,
                q: str | None = Query(default=None, max_length=100), project_id: uuid.UUID | None = None,
                user: User = Depends(studio), db: Session = Depends(get_db)):
    stmt = select(ModelProfile).where(ModelProfile.org_id == user.org_id)
    if status:
        stmt = stmt.where(ModelProfile.status == status)
    else:
        stmt = stmt.where(ModelProfile.status != ModelStatus.archived)
    if gender:
        stmt = stmt.where(ModelProfile.gender == gender)
    if favorite is not None:
        stmt = stmt.where(ModelProfile.is_favorite.is_(favorite))
    if category_id:
        stmt = stmt.where(ModelProfile.category_id == category_id)
    if project_id:
        stmt = stmt.where(ModelProfile.project_id == project_id)
    if q:
        stmt = stmt.where(or_(ModelProfile.name.ilike(f"%{q}%"), ModelProfile.model_code.ilike(f"%{q}%")))
    return [S.model_profile(m) for m in db.scalars(stmt.order_by(ModelProfile.updated_at.desc())).all()]


@router.get("/models/{model_id}")
def get_model(model_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    return S.model_profile(get_owned(db, ModelProfile, model_id, user), detail=True)


@router.patch("/models/{model_id}")
def update_model(model_id: uuid.UUID, body: ModelUpdateIn, request: Request, user: User = Depends(studio),
                 db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    data = body.model_dump(exclude_none=True, exclude={"note"})
    if "attributes" in data:
        from app.services.moderation import check_attributes

        v = check_attributes(data["attributes"])
        if not v.allowed:
            raise HTTPException(422, {"error": "content_policy", "reasons": v.reasons})
    for k, val in data.items():
        setattr(m, k, val)
    if set(data) - {"is_favorite", "tags", "auto_train"}:
        identity.bump_version(db, m, user, body.note or "Updated " + ", ".join(data))
    audit(db, user.id, "model.update", m, request, fields=list(data))
    db.commit()
    db.refresh(m)
    if data.get("auto_train"):
        _auto(db, m.id)
    return S.model_profile(m, detail=True)


@router.post("/models/{model_id}/versions/{version}/restore")
def restore_version(model_id: uuid.UUID, version: int, user: User = Depends(studio), db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    v = db.scalar(select(ModelVersion).where(ModelVersion.model_id == m.id, ModelVersion.version == version))
    if v is None:
        raise HTTPException(404, "Version not found")
    snap = v.snapshot
    for k in ("name", "attributes", "base_prompt", "negative_prompt", "seed", "identity_strength", "lora_path",
              "lora_trigger", "lora_scale", "tags"):
        if k in snap:
            setattr(m, k, snap[k])
    keys = set(snap.get("reference_keys", []))
    for r in m.references:
        r.approved = r.storage_key in keys
        r.is_primary = r.storage_key == snap.get("primary_reference")
    identity.bump_version(db, m, user, f"Restored from version {version}")
    db.commit()
    db.refresh(m)
    _auto(db, m.id)
    return S.model_profile(m, detail=True)


@router.post("/models/{model_id}/duplicate", status_code=201)
def duplicate_model(model_id: uuid.UUID, request: Request, user: User = Depends(studio), db: Session = Depends(get_db)):
    src = get_owned(db, ModelProfile, model_id, user)
    m = ModelProfile(owner_id=user.id, org_id=user.org_id, model_code=identity.new_model_code(db), name=f"{src.name} (copy)", gender=src.gender,
                     status=ModelStatus.active, attributes=dict(src.attributes), base_prompt=src.base_prompt,
                     negative_prompt=src.negative_prompt, seed=src.seed, identity_strength=src.identity_strength,
                     lora_path=src.lora_path, lora_trigger=src.lora_trigger, lora_scale=src.lora_scale,
                     category_id=src.category_id, project_id=src.project_id, tags=list(src.tags), duplicated_from_id=src.id)
    db.add(m)
    db.flush()
    for r in src.references:
        db.add(ModelIdentityReference(model_id=m.id, storage_key=r.storage_key, source=r.source, view=r.view,
                                      expression=r.expression, is_primary=r.is_primary, approved=r.approved,
                                      real_person=r.real_person, consent_id=r.consent_id, face_embedding=r.face_embedding))
    db.flush()
    db.refresh(m)
    db.add(ModelVersion(model_id=m.id, version=1, snapshot=identity.snapshot(m), note=f"Duplicated from {src.model_code}",
                        created_by_id=user.id))
    audit(db, user.id, "model.duplicate", m, request, source=src.model_code)
    db.commit()
    db.refresh(m)
    return S.model_profile(m, detail=True)


@router.post("/models/{model_id}/archive")
def archive_model(model_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    m.status = ModelStatus.archived
    db.commit()
    return S.model_profile(m)


@router.post("/models/{model_id}/restore")
def unarchive_model(model_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    m.status = ModelStatus.active
    db.commit()
    return S.model_profile(m)


@router.delete("/models/{model_id}", status_code=204)
def delete_model(model_id: uuid.UUID, request: Request, user: User = Depends(studio), db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    audit(db, user.id, "model.delete", m, request, model_code=m.model_code)
    db.delete(m)
    db.commit()


# ---------------------------------------------------------------- identity references
@router.post("/models/{model_id}/references/from-image", status_code=201)
def add_reference_from_image(model_id: uuid.UUID, body: ReferenceFromImageIn, user: User = Depends(studio),
                             db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    img = get_owned(db, GeneratedImage, body.image_id, user)
    if body.is_primary:
        for r in m.references:
            r.is_primary = False
    db.add(ModelIdentityReference(model_id=m.id, storage_key=img.storage_key, source="generated", source_image_id=img.id,
                                  view=body.view, expression=body.expression, is_primary=body.is_primary))
    db.flush()
    db.refresh(m)
    identity.bump_version(db, m, user, f"Added {body.view}/{body.expression} reference")
    db.commit()
    db.refresh(m)
    _auto(db, m.id)
    return S.model_profile(m, detail=True)


@router.post("/models/{model_id}/references/upload", status_code=201)
def upload_reference(model_id: uuid.UUID, request: Request, file: UploadFile = File(...), view: str = Form("front"),
                     expression: str = Form("neutral"), real_person: bool = Form(...),
                     consent_id: uuid.UUID | None = Form(None), confirm_rights: bool = Form(...),
                     user: User = Depends(studio), db: Session = Depends(get_db)):
    if not confirm_rights:
        raise HTTPException(422, "You must confirm you hold the rights to use this reference image")
    m = get_owned(db, ModelProfile, model_id, user)
    if real_person:
        identity.assert_consent_valid(db, user, consent_id)
    key, _, _ = save_image_upload(db, user.id, file, "reference")
    db.add(ModelIdentityReference(model_id=m.id, storage_key=key, source="upload", view=view, expression=expression,
                                  real_person=real_person, consent_id=consent_id if real_person else None))
    db.flush()
    db.refresh(m)
    identity.bump_version(db, m, user, "Uploaded reference image")
    audit(db, user.id, "model.reference_upload", m, request, real_person=real_person, consent_id=consent_id)
    db.commit()
    db.refresh(m)
    _auto(db, m.id)
    return S.model_profile(m, detail=True)


@router.patch("/models/{model_id}/references/{ref_id}")
def update_reference(model_id: uuid.UUID, ref_id: uuid.UUID, approved: bool | None = None, is_primary: bool | None = None,
                     user: User = Depends(studio), db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    ref = next((r for r in m.references if r.id == ref_id), None)
    if ref is None:
        raise HTTPException(404, "Reference not found")
    if is_primary:
        for r in m.references:
            r.is_primary = False
        ref.is_primary = True
        ref.approved = True
    if approved is not None:
        ref.approved = approved
    identity.bump_version(db, m, user, "Updated identity references")
    db.commit()
    db.refresh(m)
    if approved or is_primary:
        _auto(db, m.id)
    return S.model_profile(m, detail=True)


@router.delete("/models/{model_id}/references/{ref_id}", status_code=204)
def delete_reference(model_id: uuid.UUID, ref_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    ref = next((r for r in m.references if r.id == ref_id), None)
    if ref is None:
        raise HTTPException(404, "Reference not found")
    m.references.remove(ref)
    db.flush()
    identity.bump_version(db, m, user, "Removed identity reference")
    db.commit()


@router.post("/models/{model_id}/references/generate-set", status_code=202)
def generate_reference_set(model_id: uuid.UUID, body: ReferenceSetIn, user: User = Depends(studio),
                           db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    identity.assert_model_usable(db, m)
    cond = identity.conditioning(m)
    created = []
    for view in body.views:
        pose, framing, phrase = VIEW_PROMPTS.get(view, ("standing_front", "half_body", view.replace("_", " ")))
        for expr in body.expressions:
            prompt, negative, attrs = identity.model_prompt(
                db, m, overrides={"pose": pose, "framing": framing, "expression": expr, "background": "plain light grey studio"},
                user_prompt=f"{phrase}, identity reference photo")
            created.append(jobs.enqueue(db, user, JobType.identity, prompt=prompt, negative_prompt=negative, attributes=attrs,
                                        inputs={"identity": cond}, seed=random.randint(0, 2**32 - 1), num_images=1,
                                        width=896, height=1152 if view == "full_body" else 896, model_id=m.id,
                                        extra={"purpose": "reference_set", "view": view, "expression": expr}, commit=False))
    db.commit()
    for j in created:
        jobs.notify_workers(j)
    return [S.job(j) for j in created]


@router.post("/models/{model_id}/generate", status_code=202)
def generate_with_identity(model_id: uuid.UUID, body: IdentityGenerateIn, user: User = Depends(studio),
                           db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    if m.status == ModelStatus.archived:
        raise HTTPException(409, "Model is archived")
    identity.assert_model_usable(db, m)
    cond = identity.conditioning(m, identity_strength=body.identity_strength, use_lora=body.use_lora)
    overrides = dict(body.appearance_overrides)
    if body.pose:
        overrides["pose"] = body.pose
    prompt, negative, attrs = identity.model_prompt(db, m, overrides=overrides, user_prompt=body.prompt, scene=body.scene,
                                                    use_lora=body.use_lora)
    st = body.settings
    job = jobs.enqueue(db, user, JobType.identity, prompt=prompt, negative_prompt=negative, user_prompt=body.prompt,
                       attributes=attrs, inputs={"identity": cond}, width=st.width, height=st.height, steps=st.steps,
                       guidance_scale=st.guidance_scale, seed=st.seed if st.seed is not None else random.randint(0, 2**32 - 1),
                       num_images=st.num_images, model_id=m.id, project_id=body.project_id,
                       extra={"purpose": "identity_generation", "pose": body.pose, "scene": body.scene})
    return S.job(job)


@router.get("/models/{model_id}/images")
def model_images(model_id: uuid.UUID, limit: int = Query(100, le=500), offset: int = 0, user: User = Depends(studio),
                 db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    rows = db.scalars(select(GeneratedImage).where(GeneratedImage.model_id == m.id, GeneratedImage.is_deleted.is_(False))
                      .order_by(GeneratedImage.created_at.desc()).limit(limit).offset(offset)).all()
    return [S.image(i) for i in rows]


# ---------------------------------------------------------------- LoRA training
@router.post("/models/{model_id}/train", status_code=202)
def train_lora(model_id: uuid.UUID, body: TrainLoraIn, request: Request, user: User = Depends(require("studio:use", "training:use")),
               db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    t = autotrain.start_training(db, m, user, steps=body.steps, rank=body.rank, learning_rate=body.learning_rate,
                                 trigger_word=body.trigger_word)
    audit(db, user.id, "model.train_lora", m, request, steps=body.steps)
    db.commit()
    gj = db.get(GenerationJob, t.generation_job_id)
    jobs.notify_workers(gj)
    return {"training_job_id": str(t.id), "job": S.job(gj)}


def _auto(db: Session, model_id: uuid.UUID) -> None:
    """Self-training hook: re-evaluate after references change (never fails the user's request)."""
    try:
        if autotrain.maybe_auto_train(db, model_id) == "training queued":
            db.commit()
            from sqlalchemy import select as _select

            gj = db.scalar(_select(GenerationJob).join(ModelTrainingJob, ModelTrainingJob.generation_job_id == GenerationJob.id)
                           .where(ModelTrainingJob.model_id == model_id).order_by(GenerationJob.created_at.desc()))
            if gj:
                jobs.notify_workers(gj)
        else:
            db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()


@router.get("/models/{model_id}/training")
def list_training(model_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    m = get_owned(db, ModelProfile, model_id, user)
    rows = db.scalars(select(ModelTrainingJob).where(ModelTrainingJob.model_id == m.id)
                      .order_by(ModelTrainingJob.created_at.desc())).all()
    return [{"id": str(t.id), "status": t.status.value, "steps": t.steps, "rank": t.rank, "trigger_word": t.trigger_word,
             "trigger": (t.metrics or {}).get("trigger", "manual"), "reference_count": (t.metrics or {}).get("reference_count"),
             "generation_job_id": str(t.generation_job_id) if t.generation_job_id else None, "metrics": t.metrics,
             "created_at": t.created_at.isoformat()} for t in rows]


# ---------------------------------------------------------------- consent
@router.post("/identity/consents", status_code=201)
def create_consent(request: Request, subject_name: str = Form(...), subject_is_adult: bool = Form(...),
                   scope: str = Form(...), subject_contact: str | None = Form(None),
                   document: UploadFile = File(...), user: User = Depends(studio), db: Session = Depends(get_db)):
    body = ConsentIn(subject_name=subject_name, subject_is_adult=subject_is_adult, scope=scope, subject_contact=subject_contact)
    if not body.subject_is_adult:
        raise HTTPException(422, "Only adults can consent to likeness use")
    key = save_document_upload(db, user.id, document)
    c = ConsentRecord(owner_id=user.id, org_id=user.org_id, subject_name=body.subject_name, subject_contact=body.subject_contact,
                      subject_is_adult=True, scope=body.scope, document_key=key)
    db.add(c)
    db.flush()
    audit(db, user.id, "consent.create", c, request)
    db.commit()
    return S.consent(c)


@router.get("/identity/consents")
def list_consents(user: User = Depends(studio), db: Session = Depends(get_db)):
    rows = db.scalars(select(ConsentRecord).where(ConsentRecord.org_id == user.org_id).order_by(ConsentRecord.created_at.desc()))
    return [S.consent(c) for c in rows]


@router.post("/identity/consents/{consent_id}/revoke")
def revoke_consent(consent_id: uuid.UUID, request: Request, user: User = Depends(studio), db: Session = Depends(get_db)):
    c = get_owned(db, ConsentRecord, consent_id, user)
    c.revoked = True
    audit(db, user.id, "consent.revoke", c, request)
    db.commit()
    return S.consent(c)


@router.get("/identity/consents/{consent_id}/document")
def consent_document(consent_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    from fastapi.responses import Response

    c = db.get(ConsentRecord, consent_id)
    if c is None or (c.org_id != user.org_id and not ({"*", "consent:verify"} & user.permission_codes)):
        raise HTTPException(404, "Consent record not found")
    if not c.document_key:
        raise HTTPException(404, "No document")
    data = get_storage().get(c.document_key)
    return Response(data, media_type="application/pdf" if c.document_key.endswith(".pdf") else "image/png")
