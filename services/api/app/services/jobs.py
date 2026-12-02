"""Generation job lifecycle: validation -> moderation -> permission/quota/credits -> enqueue -> schedule -> claim.

Scheduling model (see docs/architecture/ADR-003-job-scheduling.md):
  * Jobs live in PostgreSQL (source of truth). Workers PULL work over the internal HTTPS API, so GPU workers
    (cloud, private or a user's desktop) never need to be reachable from the internet.
  * Each job has a pool (image | edit | training | cpu) so training never blocks image queues.
  * Each job has an execution mode (auto | local | cloud | private) that constrains which workers may claim it.
"""
import json
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core import ratelimit
from app.core.config import get_settings
from app.models import (
    BillingTransaction,
    GenerationJob,
    GenerationParameters,
    JobStatus,
    JobType,
    ModerationEvent,
    Organization,
    UsageQuota,
    UsageRecord,
    User,
    WorkerNode,
)
from app.services import moderation

STALE_AFTER = timedelta(minutes=10)
WORKER_OFFLINE_AFTER = timedelta(seconds=90)
MAX_ATTEMPTS = 3
EXECUTION_MODES = ("auto", "local", "cloud", "private")

POOL_BY_TYPE = {
    JobType.txt2img: "image", JobType.img2img: "image", JobType.identity: "image", JobType.photoshoot: "image",
    JobType.tryon: "image", JobType.variation: "image", JobType.color_variation: "image",
    JobType.inpaint: "edit", JobType.outpaint: "edit", JobType.replace_background: "edit", JobType.remove_object: "edit",
    JobType.face_refine: "edit", JobType.restore: "edit", JobType.upscale: "edit", JobType.relight: "edit",
    JobType.remove_background: "cpu", JobType.product_cutout: "cpu",
    JobType.lora_training: "training",
}
# Credits per output unit; training is metered per job.
CREDIT_COST = {"image": 1, "edit": 1, "cpu": 0, "training": 50}
PLAN_DEFAULTS = {
    "creator": {"daily_units": 200, "storage_mb": 10_240, "monthly_credits": 1_000},
    "professional": {"daily_units": 1_000, "storage_mb": 51_200, "monthly_credits": 5_000},
    "business": {"daily_units": 5_000, "storage_mb": 512_000, "monthly_credits": 25_000},
    "enterprise": {"daily_units": None, "storage_mb": None, "monthly_credits": 100_000},
}


def pool_for(job_type: JobType) -> str:
    return POOL_BY_TYPE[job_type]


def daily_quota(db: Session, user: User) -> int | None:
    if "*" in user.permission_codes:
        return None
    org: Organization = user.org
    personal = db.scalar(select(UsageQuota).where(UsageQuota.org_id == org.id, UsageQuota.user_id == user.id,
                                                  UsageQuota.metric == "daily_units"))
    if personal:
        return personal.limit_value
    org_q = db.scalar(select(UsageQuota).where(UsageQuota.org_id == org.id, UsageQuota.user_id.is_(None),
                                               UsageQuota.metric == "daily_units"))
    if org_q:
        return org_q.limit_value
    if "daily_generation_quota" in org.policies:
        return org.policies["daily_generation_quota"]
    plan_q = PLAN_DEFAULTS.get(org.plan, {}).get("daily_units", get_settings().default_daily_generation_quota)
    role_q = [r.daily_generation_quota for r in user.roles if r.daily_generation_quota is not None]
    return max([plan_q] + role_q) if plan_q is not None else None


def used_today(db: Session, user_id: uuid.UUID) -> int:
    return db.scalar(select(func.coalesce(func.sum(UsageRecord.units), 0))
                     .where(UsageRecord.user_id == user_id, UsageRecord.day == date.today())) or 0


def online_workers(db: Session, pool: str, mode: str, org_id: uuid.UUID, device_id: uuid.UUID | None = None,
                   job_type: str | None = None) -> int:
    """Workers that are online, serve the pool, may take this execution mode AND can run this job type."""
    cutoff = datetime.now(UTC) - WORKER_OFFLINE_AFTER
    workers = db.scalars(select(WorkerNode).where(WorkerNode.last_seen_at >= cutoff, WorkerNode.status == "online")).all()
    return sum(1 for w in workers if pool in (w.pools or []) and _worker_may_take(w, mode, org_id, device_id)
               and (job_type is None or not w.capabilities or job_type in w.capabilities))


def _worker_may_take(w: WorkerNode, mode: str, org_id: uuid.UUID, device_id: uuid.UUID | None) -> bool:
    if w.location == "cloud":
        return mode in ("auto", "cloud")
    if w.location == "private":
        return mode in ("auto", "private") and w.org_id == org_id
    if w.location == "local":
        return mode in ("auto", "local") and w.org_id == org_id and (device_id is None or device_id == w.device_id)
    return False


def enqueue(
    db: Session,
    user: User,
    job_type: JobType,
    *,
    prompt: str = "",
    negative_prompt: str = "",
    user_prompt: str = "",
    attributes: dict | None = None,
    inputs: dict | None = None,
    extra: dict | None = None,
    width: int = 1024,
    height: int = 1024,
    steps: int = 30,
    guidance_scale: float = 6.0,
    seed: int | None = None,
    num_images: int = 1,
    strength: float | None = None,
    project_id: uuid.UUID | None = None,
    model_id: uuid.UUID | None = None,
    photoshoot_id: uuid.UUID | None = None,
    priority: int = 5,
    execution_mode: str | None = None,
    target_device_id: uuid.UUID | None = None,
    quality_mode: str = "balanced",
    commit: bool = True,
) -> GenerationJob:
    org: Organization = user.org
    attributes = attributes or {}
    # 1-2. validate + moderate everything the user typed and the composed prompt.
    verdict = moderation.check_text(user_prompt, prompt, json.dumps(extra or {}))
    attr_verdict = moderation.check_attributes(attributes)
    reasons = sorted(set(verdict.reasons + attr_verdict.reasons))
    if reasons:
        db.add(ModerationEvent(user_id=user.id, stage="prompt", verdict="blocked", reasons=reasons,
                               excerpt=(user_prompt or prompt)[:500]))
        db.commit()
        raise HTTPException(422, {"error": "content_policy", "reasons": reasons,
                                  "message": "Request violates the responsible-use policy (adult, non-explicit, "
                                             "non-impersonating content only)."})
    from app.services.seed import get_config

    if get_config(db, "maintenance.read_only", False):
        raise HTTPException(503, "Generation is temporarily paused for maintenance")
    pool = pool_for(job_type)

    # 3-4. execution mode policy, rate limit, quota, credits
    mode = execution_mode or getattr(user, "exec_mode", None) or org.policies.get("default_execution_mode", "auto")
    target_device_id = target_device_id or getattr(user, "target_device", None)
    quality_mode = getattr(user, "quality_mode", None) or quality_mode
    if quality_mode not in ("fast", "balanced", "max_identity"):
        raise HTTPException(422, "quality_mode must be fast | balanced | max_identity")
    allowed_modes = org.policies.get("allowed_execution_modes", list(EXECUTION_MODES))
    if mode not in EXECUTION_MODES or mode not in allowed_modes:
        raise HTTPException(422, f"Execution mode '{mode}' not allowed; allowed: {allowed_modes}")
    ratelimit.hit("generate", str(user.id), get_settings().generation_rate_limit_per_minute)
    units = max(1, num_images) if pool != "training" else 1
    quota = daily_quota(db, user)
    if quota is not None and used_today(db, user.id) + units > quota:
        raise HTTPException(429, f"Daily generation quota of {quota} units reached")
    credits = CREDIT_COST[pool] * units
    metered = org.policies.get("credit_metering", True) and "*" not in user.permission_codes
    if metered and credits and org.credit_balance < credits:
        raise HTTPException(402, f"Insufficient credits: {credits} required, {org.credit_balance} available")

    # 5. create job
    job = GenerationJob(owner_id=user.id, org_id=org.id, job_type=job_type, project_id=project_id, model_id=model_id,
                        photoshoot_id=photoshoot_id, priority=priority, pool=pool, execution_mode=mode,
                        target_device_id=target_device_id, quality_mode=quality_mode, message="Queued")
    job.parameters = GenerationParameters(
        prompt=prompt, negative_prompt=negative_prompt, user_prompt=user_prompt, attributes=attributes,
        inputs=inputs or {}, extra=extra or {}, width=width, height=height, steps=steps,
        guidance_scale=guidance_scale, seed=seed, num_images=num_images, strength=strength,
    )
    db.add(job)
    db.flush()
    if online_workers(db, pool, mode, org.id, target_device_id) == 0:
        job.message = (f"Queued - no {pool} worker is currently online for execution mode '{mode}'. "
                       "The job will start when a worker becomes available.")
    elif online_workers(db, pool, mode, org.id, target_device_id, job_type.value) == 0:
        job.message = (f"Queued - online {pool} workers cannot run '{job_type.value}' yet (required model weights "
                       "are not installed or licensed). The job will start when a capable worker is available.")
    db.add(UsageRecord(user_id=user.id, org_id=org.id, job_id=job.id, kind=job_type.value, units=units,
                       credits=credits if metered else 0, day=date.today()))
    if metered and credits:
        org.credit_balance -= credits
        db.add(BillingTransaction(org_id=org.id, user_id=user.id, kind="usage", credits=-credits,
                                  description=f"{job_type.value} x{units}"))
    if commit:
        db.commit()
        notify_workers(job)
    return job


def refund(db: Session, job: GenerationJob, reason: str) -> None:
    """Refund credits for jobs that failed/blocked/cancelled before producing output."""
    rec = db.scalar(select(UsageRecord).where(UsageRecord.job_id == job.id))
    if rec is None or rec.credits <= 0:
        return
    org = db.get(Organization, job.org_id)
    org.credit_balance += rec.credits
    db.add(BillingTransaction(org_id=org.id, user_id=job.owner_id, kind="refund", credits=rec.credits,
                              description=f"Refund {job.job_type.value}: {reason}"[:300]))
    rec.credits, rec.units = 0, 0


def notify_workers(job: GenerationJob) -> None:
    r = ratelimit.get_redis()
    if r is not None:
        try:
            r.publish(f"ims:jobs:{job.pool}", str(job.id))
        except Exception:  # noqa: BLE001
            pass


def requeue_stale(db: Session) -> int:
    """Automatic failover: running jobs whose worker stopped heart-beating go back to the queue."""
    cutoff = datetime.now(UTC) - STALE_AFTER
    stale = db.scalars(select(GenerationJob).where(GenerationJob.status == JobStatus.running,
                                                   GenerationJob.heartbeat_at < cutoff)).all()
    for job in stale:
        if job.attempts >= MAX_ATTEMPTS:
            job.status, job.error, job.finished_at = JobStatus.failed, "Worker timed out repeatedly", datetime.now(UTC)
            refund(db, job, "worker timeout")
        else:
            job.status, job.worker_id, job.message = JobStatus.queued, None, "Re-queued after worker timeout (failover)"
    return len(stale)


def claim_next(db: Session, worker: WorkerNode, capabilities: list[str]) -> GenerationJob | None:
    if requeue_stale(db):
        db.flush()  # make re-queued jobs visible to the claim query below (autoflush is disabled)
    types = [JobType(c) for c in capabilities if c in JobType._value2member_map_]
    if not types:
        return None
    stmt = select(GenerationJob).where(GenerationJob.status == JobStatus.queued, GenerationJob.job_type.in_(types),
                                       GenerationJob.pool.in_(worker.pools or []))
    if worker.location == "cloud":
        stmt = stmt.where(GenerationJob.execution_mode.in_(["auto", "cloud"]))
    elif worker.location == "private":
        stmt = stmt.where(GenerationJob.execution_mode.in_(["auto", "private"]), GenerationJob.org_id == worker.org_id)
    else:  # local desktop agent: only its own organization's jobs
        stmt = stmt.where(GenerationJob.execution_mode.in_(["auto", "local"]), GenerationJob.org_id == worker.org_id,
                          or_(GenerationJob.target_device_id.is_(None), GenerationJob.target_device_id == worker.device_id))
    stmt = stmt.order_by(GenerationJob.priority.asc(), GenerationJob.created_at.asc()).limit(5)
    if db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True, of=GenerationJob)  # lock only the job row, not the joined params
    candidates = [j.id for j in db.scalars(stmt).unique().all()]
    now = datetime.now(UTC)
    for job_id in candidates:
        # Atomic compare-and-set: only one worker can move a given job from queued -> running, on any database.
        res = db.execute(update(GenerationJob)
                         .where(GenerationJob.id == job_id, GenerationJob.status == JobStatus.queued)
                         .values(status=JobStatus.running, worker_id=worker.worker_id, started_at=now, heartbeat_at=now,
                                 attempts=GenerationJob.attempts + 1, message="Starting")
                         .execution_options(synchronize_session=False))
        if res.rowcount == 1:
            worker.current_job_id = job_id
            db.commit()
            job = db.get(GenerationJob, job_id)
            db.refresh(job)
            return job
    db.commit()
    return None
