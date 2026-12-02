"""Internal worker API (pull-based). See docs/api/worker-protocol.md."""
import hmac
import io
import json
import traceback as tb
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Response, UploadFile
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import serializers as S
from app.core.config import get_settings
from app.core.db import get_db
from app.core.storage import get_storage
from app.models import (
    AIModelVersion,
    Device,
    ErrorLog,
    GarmentAsset,
    GeneratedImage,
    GenerationJob,
    ImageEdit,
    ImageVariation,
    JobStatus,
    JobType,
    ModelIdentityReference,
    ModelProfile,
    ModelTrainingJob,
    ModerationEvent,
    OrganizationMember,
    Photoshoot,
    Product,
    StorageRecord,
    UsageRecord,
    WorkerHeartbeat,
    WorkerNode,
)
from app.schemas import WorkerClaimIn, WorkerCompleteIn, WorkerFailIn, WorkerHeartbeatIn, WorkerProgressIn
from app.services import jobs as jobsvc
from app.services.identity import bump_version
from app.services.notify import notify
from app.services.seed import get_config

router = APIRouter(prefix="/workers", tags=["workers (internal)"])
THUMB_SIZE = 384


@dataclass
class WorkerAuth:
    kind: str  # shared | device
    device: Device | None = None


def worker_auth(x_worker_token: str | None = Header(default=None), authorization: str | None = Header(default=None),
                db: Session = Depends(get_db)) -> WorkerAuth:
    if x_worker_token:
        if hmac.compare_digest(x_worker_token, get_settings().worker_token):
            return WorkerAuth("shared")
        raise HTTPException(401, "Invalid worker token")
    if authorization and authorization.startswith("Device "):
        from app.services.devices import verify_device

        try:
            device_id, secret = authorization[7:].split(":", 1)
            device = verify_device(db, uuid.UUID(device_id), secret)
        except ValueError as e:
            raise HTTPException(401, "Malformed device credentials") from e
        if not device.agent_enabled:
            raise HTTPException(403, "Local agent is disabled for this device")
        return WorkerAuth("device", device)
    raise HTTPException(401, "Worker authentication required")


def _worker(db: Session, auth: WorkerAuth, worker_id: str) -> WorkerNode:
    w = db.scalar(select(WorkerNode).where(WorkerNode.worker_id == worker_id))
    if w is None:
        raise HTTPException(404, "Worker not registered")
    if auth.kind == "device" and w.device_id != auth.device.id:
        raise HTTPException(403, "Worker does not belong to this device")
    if auth.kind == "shared" and w.location == "local":
        raise HTTPException(403, "Local workers must authenticate as a device")
    return w


def _job_for_worker(db: Session, auth: WorkerAuth, job_id: uuid.UUID) -> tuple[GenerationJob, WorkerNode]:
    job = db.get(GenerationJob, job_id)
    if job is None or not job.worker_id:
        raise HTTPException(404, "Job not found")
    w = _worker(db, auth, job.worker_id)
    return job, w


def _runtime_config(db: Session) -> dict:
    return {"nsfw_threshold": get_config(db, "moderation.output_nsfw_threshold", 0.6),
            "identity_min_similarity": get_config(db, "qc.identity_min_similarity", 0.72),
            "garment_max_delta_e": get_config(db, "qc.garment_max_delta_e", 12.0),
            "visible_watermark": get_config(db, "labels.visible_watermark", False)}


@router.post("/register")
def register(body: dict, auth: WorkerAuth = Depends(worker_auth), db: Session = Depends(get_db)):
    worker_id = str(body.get("worker_id", ""))[:100]
    if not worker_id:
        raise HTTPException(422, "worker_id required")
    location = body.get("location", "cloud")
    org_id = None
    device_id = None
    if auth.kind == "device":
        location, org_id, device_id = "local", auth.device.org_id, auth.device.id
        auth.device.gpus = body.get("gpus", [])
        auth.device.last_seen_at = datetime.now(UTC)
    elif location == "private":
        try:
            org_id = uuid.UUID(str(body.get("org_id")))
        except ValueError as e:
            raise HTTPException(422, "private workers must provide org_id") from e
    elif location != "cloud":
        raise HTTPException(422, "location must be cloud or private (local workers authenticate as devices)")
    w = db.scalar(select(WorkerNode).where(WorkerNode.worker_id == worker_id))
    if w is None:
        w = WorkerNode(worker_id=worker_id)
        db.add(w)
    elif auth.kind == "device" and w.device_id not in (None, device_id):
        raise HTTPException(403, "worker_id already registered to another device")
    pools = [p for p in body.get("pools", []) if p in ("image", "edit", "training", "cpu")]
    w.hostname, w.location, w.org_id, w.device_id = str(body.get("hostname", ""))[:200], location, org_id, device_id
    w.pools, w.capabilities = pools, [str(c) for c in body.get("capabilities", [])]
    w.engine, w.gpus, w.loaded_models = str(body.get("engine", "diffusers"))[:30], body.get("gpus", []), body.get("loaded_models", [])
    w.status = body.get("status", "online") if body.get("status") in ("online", "draining", "unavailable") else "online"
    w.status_detail = str(body.get("status_detail", ""))[:500]
    w.last_seen_at = datetime.now(UTC)
    db.commit()
    registry = db.scalars(select(AIModelVersion).where(AIModelVersion.is_active.is_(True))).all()
    return {"worker": {"worker_id": w.worker_id, "location": w.location, "pools": w.pools, "status": w.status},
            "config": _runtime_config(db),
            "registry": [{"name": m.name, "task": m.task, "source": m.source, "revision": m.revision,
                          "commercial_use": m.commercial_use, "config": m.config, "checksum_sha256": m.checksum_sha256}
                         for m in registry if m.commercial_use in ("allowed", "restricted")]}


@router.post("/heartbeat")
def heartbeat(body: WorkerHeartbeatIn, auth: WorkerAuth = Depends(worker_auth), db: Session = Depends(get_db)):
    w = _worker(db, auth, body.worker_id)
    now = datetime.now(UTC)
    w.gpus, w.last_seen_at, w.current_job_id = body.gpus, now, body.current_job_id
    if auth.kind == "device":
        auth.device.last_seen_at, auth.device.gpus = now, body.gpus
    raw = body.model_dump()
    if raw.get("capabilities"):
        w.capabilities = raw["capabilities"]
    db.add(WorkerHeartbeat(worker_id=w.id, gpus=body.gpus, current_job_id=body.current_job_id, status=w.status))
    cancel_ids = []
    if body.current_job_id:
        job = db.get(GenerationJob, body.current_job_id)
        if job and job.worker_id == w.worker_id:
            job.heartbeat_at = now
            if job.cancel_requested or job.status == JobStatus.cancelled:
                cancel_ids.append(str(job.id))
    db.commit()
    return {"cancel_job_ids": cancel_ids, "config": _runtime_config(db)}


@router.post("/status")
def set_status(body: dict, auth: WorkerAuth = Depends(worker_auth), db: Session = Depends(get_db)):
    w = _worker(db, auth, str(body.get("worker_id", "")))
    if body.get("status") not in ("online", "draining", "unavailable"):
        raise HTTPException(422, "invalid status")
    w.status, w.status_detail = body["status"], str(body.get("status_detail", ""))[:500]
    w.last_seen_at = datetime.now(UTC)
    db.commit()
    return {"ok": True}


@router.post("/claim")
def claim(body: WorkerClaimIn, auth: WorkerAuth = Depends(worker_auth), db: Session = Depends(get_db)):
    w = _worker(db, auth, body.worker_id)
    w.last_seen_at = datetime.now(UTC)
    if w.status != "online":
        db.commit()
        return Response(status_code=204)
    job = jobsvc.claim_next(db, w, body.capabilities)
    if job is None:
        return Response(status_code=204)
    p = job.parameters
    return {"id": str(job.id), "job_type": job.job_type.value, "pool": job.pool, "quality_mode": job.quality_mode,
            "params": {"prompt": p.prompt, "negative_prompt": p.negative_prompt, "width": p.width, "height": p.height,
                       "steps": p.steps, "guidance_scale": p.guidance_scale, "seed": p.seed, "num_images": p.num_images,
                       "strength": p.strength, "attributes": p.attributes, "inputs": p.inputs, "extra": p.extra},
            "config": _runtime_config(db)}


@router.get("/files/{key:path}")
def worker_file(key: str, auth: WorkerAuth = Depends(worker_auth), db: Session = Depends(get_db)):
    if auth.kind == "device":
        # Local agents may only read assets that belong to members of their own organization.
        owner_segment = key.split("/")[1] if key.count("/") >= 2 else ""
        try:
            owner_id = uuid.UUID(owner_segment)
        except ValueError as e:
            raise HTTPException(403, "Access denied") from e
        member = db.scalar(select(OrganizationMember).where(OrganizationMember.org_id == auth.device.org_id,
                                                            OrganizationMember.user_id == owner_id))
        if member is None:
            raise HTTPException(403, "Access denied")
    try:
        return Response(get_storage().get(key), media_type="application/octet-stream")
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, "File not found") from e


@router.post("/jobs/{job_id}/progress")
def progress(job_id: uuid.UUID, body: WorkerProgressIn, auth: WorkerAuth = Depends(worker_auth),
             db: Session = Depends(get_db)):
    job, _ = _job_for_worker(db, auth, job_id)
    cancel = job.cancel_requested or job.status == JobStatus.cancelled
    if job.status == JobStatus.running:
        job.progress, job.message, job.heartbeat_at = body.progress, body.message[:500], datetime.now(UTC)
    db.commit()
    return {"cancel": cancel}


def _thumbnail(data: bytes) -> bytes:
    im = Image.open(io.BytesIO(data))
    im.thumbnail((THUMB_SIZE, THUMB_SIZE))
    out = io.BytesIO()
    im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(out, "WEBP", quality=82)
    return out.getvalue()


def _store(db: Session, job: GenerationJob, data: bytes, ext: str, content_type: str, purpose: str) -> str:
    import hashlib

    key = f"{purpose}/{job.owner_id}/{job.id.hex}/{uuid.uuid4().hex}.{ext}"
    get_storage().put(key, data, content_type)
    db.add(StorageRecord(user_id=job.owner_id, org_id=job.org_id, storage_key=key, size_bytes=len(data),
                         content_type=content_type, purpose=purpose, sha256=hashlib.sha256(data).hexdigest()))
    return key


def _update_identity_report(m: ModelProfile, similarity: float, threshold: float) -> None:
    r = dict(m.identity_report or {})
    n = r.get("count", 0)
    r["count"] = n + 1
    r["mean_similarity"] = round((r.get("mean_similarity", 0.0) * n + similarity) / (n + 1), 4)
    r["min_similarity"] = round(min(r.get("min_similarity", 1.0), similarity), 4)
    r["below_threshold"] = r.get("below_threshold", 0) + (1 if similarity < threshold else 0)
    r["last_similarity"] = round(similarity, 4)
    r["updated_at"] = datetime.now(UTC).isoformat()
    m.identity_report = r


@router.post("/jobs/{job_id}/results", status_code=201)
def upload_result(job_id: uuid.UUID, file: UploadFile = File(...), meta: str = Form("{}"),
                  auth: WorkerAuth = Depends(worker_auth), db: Session = Depends(get_db)):
    job, _ = _job_for_worker(db, auth, job_id)
    if job.status != JobStatus.running:
        raise HTTPException(409, f"Job is {job.status.value}")
    try:
        m = json.loads(meta)
    except json.JSONDecodeError as e:
        raise HTTPException(422, "meta must be JSON") from e
    data = file.file.read()
    if len(data) > 512 * 1024 * 1024:
        raise HTTPException(413, "Result too large")
    kind = m.get("kind", "image")
    extra = job.parameters.extra or {}
    quality = m.get("quality") or {}

    if kind == "lora":
        key = _store(db, job, data, "safetensors", "application/octet-stream", "lora")
        job.result = {**(job.result or {}), "lora_key": key}
        db.commit()
        return {"storage_key": key}

    # ---- images
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt, (w, h) = probe.format, probe.size
            probe.verify()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, "Result is not a valid image") from e
    if fmt not in ("PNG", "JPEG", "WEBP"):
        raise HTTPException(422, "Unsupported result format")
    ext = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}[fmt]

    if job.job_type == JobType.product_cutout:
        key = _store(db, job, data, ext, f"image/{ext if ext != 'jpg' else 'jpeg'}", "product")
        pid = extra.get("product_id")
        product = db.get(Product, uuid.UUID(pid)) if pid else None
        if product and product.org_id == job.org_id:
            product.cutout_key = key
            db.add(GarmentAsset(product_id=product.id, view="front", kind="cutout", storage_key=key,
                                color_profile=product.color_profile))
        db.commit()
        return {"storage_key": key}

    key = _store(db, job, data, ext, f"image/{ext if ext != 'jpg' else 'jpeg'}", "generated")
    thumb_key = _store(db, job, _thumbnail(data), "webp", "image/webp", "thumb")
    parent_id = extra.get("parent_image_id")
    flags = list(quality.get("flags", []))
    img = GeneratedImage(
        owner_id=job.owner_id, org_id=job.org_id, job_id=job.id, model_id=job.model_id, project_id=job.project_id,
        parent_image_id=uuid.UUID(parent_id) if parent_id else None, storage_key=key, thumbnail_key=thumb_key,
        width=w, height=h, size_bytes=len(data), seed=m.get("seed"), quality=quality, kind="image",
        review_status="unreviewed",
        meta={"job_type": job.job_type.value, "label": m.get("label"), "index": m.get("index"),
              **{k: extra.get(k) for k in ("purpose", "product_id", "view", "pose", "scene", "operation", "expression")
                 if extra.get(k) is not None}, "flags": flags})
    db.add(img)
    db.flush()

    if extra.get("purpose") == "reference_set" and job.model_id:
        # Generated references require explicit user approval before they condition future generations.
        db.add(ModelIdentityReference(model_id=job.model_id, storage_key=key, source="generated", source_image_id=img.id,
                                      view=extra.get("view", "front"), expression=extra.get("expression", "neutral"),
                                      approved=False))
    if parent_id and job.job_type in (JobType.variation, JobType.color_variation, JobType.img2img, JobType.tryon):
        db.add(ImageVariation(source_image_id=uuid.UUID(parent_id), variation_image_id=img.id,
                              variation_type={"color_variation": "color", "tryon": "outfit"}.get(job.job_type.value, "variation"),
                              params={"label": m.get("label")}))
    edit = db.scalar(select(ImageEdit).where(ImageEdit.job_id == job.id))
    if edit and edit.result_image_id is None:
        edit.result_image_id = img.id
    if job.model_id and job.job_type in (JobType.identity, JobType.photoshoot) and extra.get("purpose") != "reference_set":
        from app.services import autotrain

        mp = db.get(ModelProfile, job.model_id)
        if mp is not None:
            autotrain.propose_candidate(db, mp, storage_key=key, image_id=img.id, quality=quality,
                                        view=extra.get("view") or "front")
    sim = quality.get("identity_similarity")
    # Low-confidence scores (face too small to compare reliably) are kept on the asset but excluded from the report.
    if sim is not None and job.model_id and quality.get("identity_confidence") != "low":
        mp = db.get(ModelProfile, job.model_id)
        if mp:
            _update_identity_report(mp, float(sim), float(get_config(db, "qc.identity_min_similarity", 0.72)))
    db.commit()
    return {"asset_id": str(img.id), "storage_key": key}


def _finish_related(db: Session, job: GenerationJob, success: bool) -> None:
    if job.photoshoot_id:
        shoot = db.get(Photoshoot, job.photoshoot_id)
        if shoot:
            pending = db.scalar(select(GenerationJob.id).where(
                GenerationJob.photoshoot_id == shoot.id,
                GenerationJob.status.in_([JobStatus.queued, JobStatus.running]), GenerationJob.id != job.id).limit(1))
            if pending is None:
                shoot.status = "completed"
    if job.job_type == JobType.lora_training:
        t = db.scalar(select(ModelTrainingJob).where(ModelTrainingJob.generation_job_id == job.id))
        if t:
            t.status = job.status
            t.metrics = {**(t.metrics or {}), **((job.result or {}).get("metrics", {}))}
            lora_key = (job.result or {}).get("lora_key")
            if success and lora_key:
                t.output_path = lora_key
                m = db.get(ModelProfile, t.model_id)
                if m:
                    m.lora_path, m.lora_trigger = lora_key, t.trigger_word
                    from app.models import User

                    owner = db.get(User, job.owner_id)
                    bump_version(db, m, owner, f"Attached identity LoRA ({t.steps} steps)")


@router.post("/jobs/{job_id}/complete")
def complete(job_id: uuid.UUID, body: WorkerCompleteIn, auth: WorkerAuth = Depends(worker_auth),
             db: Session = Depends(get_db)):
    job, w = _job_for_worker(db, auth, job_id)
    if job.status != JobStatus.running:
        raise HTTPException(409, f"Job is {job.status.value}")
    produced = db.scalar(select(GeneratedImage.id).where(GeneratedImage.job_id == job.id).limit(1))
    if job.job_type not in (JobType.lora_training, JobType.product_cutout) and produced is None:
        raise HTTPException(409, "No results uploaded; report failure instead of completion")
    if job.job_type == JobType.lora_training and not (job.result or {}).get("lora_key"):
        raise HTTPException(409, "LoRA weights not uploaded")
    now = datetime.now(UTC)
    job.status, job.progress, job.finished_at, job.message = JobStatus.succeeded, 1.0, now, "Completed"
    job.result = {**(job.result or {}), **body.result}
    rec = db.scalar(select(UsageRecord).where(UsageRecord.job_id == job.id))
    if rec:
        rec.gpu_seconds = body.gpu_seconds
    w.jobs_completed += 1
    w.current_job_id = None
    _finish_related(db, job, True)
    notify(db, job.owner_id, "job.succeeded", f"{job.job_type.value.replace('_', ' ').title()} completed",
           link=f"/jobs/{job.id}")
    db.commit()
    return S.job(job)


@router.post("/jobs/{job_id}/fail")
def fail(job_id: uuid.UUID, body: WorkerFailIn, auth: WorkerAuth = Depends(worker_auth), db: Session = Depends(get_db)):
    job, w = _job_for_worker(db, auth, job_id)
    if job.status not in (JobStatus.running, JobStatus.cancelled):
        raise HTTPException(409, f"Job is {job.status.value}")
    w.current_job_id = None
    db.add(ErrorLog(source="worker", message=body.error[:2000], traceback=(body.traceback or "")[:20000],
                    context={"job_id": str(job.id), "worker_id": w.worker_id, "job_type": job.job_type.value}))
    if job.status == JobStatus.cancelled:
        jobsvc.refund(db, job, "cancelled")
        db.commit()
        return S.job(job)
    if body.blocked:
        job.status, job.error = JobStatus.blocked, "Output blocked by safety moderation"
        db.add(ModerationEvent(user_id=job.owner_id, job_id=job.id, stage="output", verdict="blocked",
                               reasons=["output_classifier"], excerpt=body.error[:500]))
    elif body.retryable and job.attempts < jobsvc.MAX_ATTEMPTS:
        job.status, job.worker_id, job.message = JobStatus.queued, None, f"Retrying after error: {body.error[:200]}"
        db.commit()
        return S.job(job)
    else:
        job.status, job.error = JobStatus.failed, body.error[:4000]
    job.finished_at = datetime.now(UTC)
    job.message = "Blocked by safety checks" if body.blocked else "Failed"
    w.jobs_failed += 1
    jobsvc.refund(db, job, job.status.value)
    _finish_related(db, job, False)
    notify(db, job.owner_id, "job.failed", f"{job.job_type.value.replace('_', ' ').title()} {job.status.value}",
           body=job.error or "", link=f"/jobs/{job.id}")
    db.commit()
    return S.job(job)


@router.post("/errors")
def report_error(body: dict, auth: WorkerAuth = Depends(worker_auth), db: Session = Depends(get_db)):
    db.add(ErrorLog(source="worker", message=str(body.get("message", ""))[:2000],
                    traceback=str(body.get("traceback", ""))[:20000], context=body.get("context") or {}))
    db.commit()
    return {"ok": True}


def log_api_error(db: Session, exc: Exception, context: dict) -> None:
    try:
        db.add(ErrorLog(source="api", message=str(exc)[:2000], traceback=tb.format_exc()[:20000], context=context))
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()



