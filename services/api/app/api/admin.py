"""Platform administration (requires platform RBAC permissions, independent of org role)."""
import csv
import io
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import serializers as S
from app.core.db import get_db
from app.core.deps import require
from app.models import (
    AIModelVersion,
    AuditLog,
    BackupRecord,
    BillingTransaction,
    ConsentRecord,
    ContentReport,
    ErrorLog,
    GeneratedImage,
    GenerationJob,
    JobStatus,
    ModelLicense,
    ModelProfile,
    ModerationEvent,
    Organization,
    OrganizationMember,
    Permission,
    Role,
    StorageRecord,
    SystemConfig,
    UsageQuota,
    UsageRecord,
    User,
    UserSession,
    WorkerNode,
)
from app.schemas import (
    AdminUserUpdateIn,
    AIModelIn,
    AIModelUpdateIn,
    ConfigUpdateIn,
    JobPriorityIn,
    RoleIn,
    SuspendIn,
)
from app.services import jobs as jobsvc
from app.services.audit import audit
from app.services.notify import notify

router = APIRouter(prefix="/admin", tags=["admin"])
A_USERS, A_JOBS, A_SYS = require("admin:users"), require("admin:jobs"), require("admin:system")
A_AI, A_AUDIT, A_CONSENT = require("admin:ai_models"), require("admin:audit"), require("consent:verify")


def _page(limit: int, offset: int) -> tuple[int, int]:
    return min(max(limit, 1), 500), max(offset, 0)


# ---------------------------------------------------------------- overview
@router.get("/overview")
def overview(_: User = Depends(A_JOBS), db: Session = Depends(get_db)):
    today = date.today()
    cutoff = datetime.now(UTC) - timedelta(seconds=90)
    by_status = dict(db.execute(select(GenerationJob.status, func.count()).group_by(GenerationJob.status)).all())
    queue = db.execute(select(GenerationJob.pool, func.count()).where(GenerationJob.status == JobStatus.queued)
                       .group_by(GenerationJob.pool)).all()
    return {
        "users": db.scalar(select(func.count(User.id))), "organizations": db.scalar(select(func.count(Organization.id))),
        "models": db.scalar(select(func.count(ModelProfile.id))),
        "images": db.scalar(select(func.count(GeneratedImage.id)).where(GeneratedImage.is_deleted.is_(False))),
        "jobs_by_status": {k.value: v for k, v in by_status.items()},
        "queue_by_pool": {p: c for p, c in queue},
        "units_today": db.scalar(select(func.coalesce(func.sum(UsageRecord.units), 0)).where(UsageRecord.day == today)),
        "gpu_seconds_today": float(db.scalar(select(func.coalesce(func.sum(UsageRecord.gpu_seconds), 0.0))
                                             .where(UsageRecord.day == today)) or 0),
        "storage_bytes": int(db.scalar(select(func.coalesce(func.sum(StorageRecord.size_bytes), 0)))),
        "workers_online": db.scalar(select(func.count(WorkerNode.id)).where(WorkerNode.last_seen_at >= cutoff,
                                                                             WorkerNode.status == "online")),
        "workers_unavailable": db.scalar(select(func.count(WorkerNode.id)).where(WorkerNode.last_seen_at >= cutoff,
                                                                                  WorkerNode.status == "unavailable")),
        "open_reports": db.scalar(select(func.count(ContentReport.id)).where(ContentReport.status == "open")),
        "pending_consents": db.scalar(select(func.count(ConsentRecord.id)).where(ConsentRecord.verified.is_(False),
                                                                                  ConsentRecord.revoked.is_(False))),
        "errors_24h": db.scalar(select(func.count(ErrorLog.id)).where(ErrorLog.created_at >= datetime.now(UTC) - timedelta(days=1))),
    }


# ---------------------------------------------------------------- users
@router.get("/users")
def list_users(q: str | None = None, suspended: bool | None = None, limit: int = 50, offset: int = 0,
               _: User = Depends(A_USERS), db: Session = Depends(get_db)):
    limit, offset = _page(limit, offset)
    stmt = select(User)
    if q:
        stmt = stmt.where(or_(User.email.ilike(f"%{q}%"), User.full_name.ilike(f"%{q}%")))
    if suspended is not None:
        stmt = stmt.where(User.is_suspended.is_(suspended))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(User.created_at.desc()).limit(limit).offset(offset)).all()
    today = date.today()
    items = []
    for u in rows:
        items.append(S.user(u, private=False) | {
            "mfa_enabled": u.mfa_enabled,
            "units_today": db.scalar(select(func.coalesce(func.sum(UsageRecord.units), 0)).where(
                UsageRecord.user_id == u.id, UsageRecord.day == today)),
            "storage_bytes": int(db.scalar(select(func.coalesce(func.sum(StorageRecord.size_bytes), 0))
                                           .where(StorageRecord.user_id == u.id)))})
    return {"total": total, "items": items}


@router.patch("/users/{user_id}")
def update_user(user_id: uuid.UUID, body: AdminUserUpdateIn, request: Request, admin: User = Depends(A_USERS),
                db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "User not found")
    if body.full_name is not None:
        u.full_name = body.full_name
    if body.is_active is not None:
        if u.id == admin.id and not body.is_active:
            raise HTTPException(409, "You cannot deactivate yourself")
        u.is_active = body.is_active
    if body.roles is not None:
        roles = db.scalars(select(Role).where(Role.name.in_(body.roles))).all()
        if len(roles) != len(set(body.roles)):
            raise HTTPException(422, "Unknown role")
        if u.id == admin.id and "admin" not in body.roles and "admin" in u.role_names:
            raise HTTPException(409, "You cannot remove your own admin role")
        u.roles = list(roles)
    audit(db, admin.id, "admin.user_update", u, request, **body.model_dump(exclude_none=True))
    db.commit()
    return S.user(u, private=False)


@router.post("/users/{user_id}/suspend")
def suspend(user_id: uuid.UUID, body: SuspendIn, request: Request, admin: User = Depends(A_USERS),
            db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None or u.id == admin.id:
        raise HTTPException(404 if u is None else 409, "Cannot suspend this user")
    u.is_suspended, u.suspension_reason = True, body.reason
    for s in db.scalars(select(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))):
        s.revoked_at = datetime.now(UTC)
    for j in db.scalars(select(GenerationJob).where(GenerationJob.owner_id == u.id, GenerationJob.status == JobStatus.queued)):
        j.status, j.message = JobStatus.cancelled, "Cancelled: account suspended"
        jobsvc.refund(db, j, "account suspended")
    audit(db, admin.id, "admin.user_suspend", u, request, reason=body.reason)
    db.commit()
    return S.user(u, private=False)


@router.post("/users/{user_id}/unsuspend")
def unsuspend(user_id: uuid.UUID, request: Request, admin: User = Depends(A_USERS), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "User not found")
    u.is_suspended, u.suspension_reason, u.locked_until, u.failed_login_attempts = False, None, None, 0
    audit(db, admin.id, "admin.user_unsuspend", u, request)
    db.commit()
    return S.user(u, private=False)


# ---------------------------------------------------------------- roles & permissions
@router.get("/roles")
def list_roles(_: User = Depends(A_USERS), db: Session = Depends(get_db)):
    perms = db.scalars(select(Permission).order_by(Permission.code)).all()
    roles = db.scalars(select(Role).order_by(Role.name)).all()
    return {"permissions": [{"code": p.code, "description": p.description} for p in perms],
            "roles": [{"id": str(r.id), "name": r.name, "description": r.description,
                       "daily_generation_quota": r.daily_generation_quota, "storage_quota_mb": r.storage_quota_mb,
                       "permissions": [p.code for p in r.permissions]} for r in roles]}


@router.post("/roles", status_code=201)
def upsert_role(body: RoleIn, request: Request, admin: User = Depends(A_USERS), db: Session = Depends(get_db)):
    perms = db.scalars(select(Permission).where(Permission.code.in_(body.permissions))).all()
    if len(perms) != len(set(body.permissions)):
        raise HTTPException(422, "Unknown permission code")
    role = db.scalar(select(Role).where(Role.name == body.name))
    if role is None:
        role = Role(name=body.name)
        db.add(role)
    if role.name == "admin" and "*" not in body.permissions:
        raise HTTPException(409, "The admin role must keep the '*' permission")
    role.description, role.daily_generation_quota, role.storage_quota_mb = (body.description, body.daily_generation_quota,
                                                                            body.storage_quota_mb)
    role.permissions = list(perms)
    audit(db, admin.id, "admin.role_upsert", role, request, permissions=body.permissions)
    db.commit()
    return {"id": str(role.id), "name": role.name}


@router.delete("/roles/{name}", status_code=204)
def delete_role(name: str, request: Request, admin: User = Depends(A_USERS), db: Session = Depends(get_db)):
    if name in ("admin", "creator", "moderator", "basic"):
        raise HTTPException(409, "Built-in roles cannot be deleted")
    role = db.scalar(select(Role).where(Role.name == name))
    if role is None:
        raise HTTPException(404, "Role not found")
    audit(db, admin.id, "admin.role_delete", role, request)
    db.delete(role)
    db.commit()


# ---------------------------------------------------------------- organizations, quotas, billing
@router.get("/organizations")
def list_orgs(q: str | None = None, limit: int = 50, offset: int = 0, _: User = Depends(A_USERS),
              db: Session = Depends(get_db)):
    limit, offset = _page(limit, offset)
    stmt = select(Organization)
    if q:
        stmt = stmt.where(Organization.name.ilike(f"%{q}%"))
    rows = db.scalars(stmt.order_by(Organization.created_at.desc()).limit(limit).offset(offset)).all()
    return [{"id": str(o.id), "name": o.name, "plan": o.plan, "is_personal": o.is_personal, "is_suspended": o.is_suspended,
             "credit_balance": o.credit_balance, "policies": o.policies,
             "members": db.scalar(select(func.count(OrganizationMember.id)).where(OrganizationMember.org_id == o.id)),
             "storage_bytes": int(db.scalar(select(func.coalesce(func.sum(StorageRecord.size_bytes), 0))
                                            .where(StorageRecord.org_id == o.id))),
             "created_at": o.created_at.isoformat()} for o in rows]


class OrgAdminIn(BaseModel):
    plan: str | None = Field(default=None, pattern="^(creator|professional|business|enterprise)$")
    is_suspended: bool | None = None
    policies: dict | None = None
    grant_credits: int | None = Field(default=None, ge=-1_000_000, le=10_000_000)


@router.patch("/organizations/{org_id}")
def admin_update_org(org_id: uuid.UUID, body: OrgAdminIn, request: Request, admin: User = Depends(A_USERS),
                     db: Session = Depends(get_db)):
    o = db.get(Organization, org_id)
    if o is None:
        raise HTTPException(404, "Organization not found")
    if body.plan:
        o.plan = body.plan
    if body.is_suspended is not None:
        o.is_suspended = body.is_suspended
    if body.policies is not None:
        o.policies = {**o.policies, **body.policies}
    if body.grant_credits:
        o.credit_balance += body.grant_credits
        db.add(BillingTransaction(org_id=o.id, user_id=admin.id, kind="credit_grant", credits=body.grant_credits,
                                  description="Administrative credit adjustment"))
    audit(db, admin.id, "admin.org_update", o, request, **body.model_dump(exclude_none=True))
    db.commit()
    return {"id": str(o.id), "plan": o.plan, "is_suspended": o.is_suspended, "credit_balance": o.credit_balance,
            "policies": o.policies}


class QuotaIn(BaseModel):
    org_id: uuid.UUID
    user_id: uuid.UUID | None = None
    metric: str = Field(pattern="^(daily_units|storage_mb)$")
    limit_value: int = Field(ge=0)


@router.get("/quotas")
def list_quotas(_: User = Depends(A_USERS), db: Session = Depends(get_db)):
    return [{"id": str(q.id), "org_id": str(q.org_id), "user_id": str(q.user_id) if q.user_id else None,
             "metric": q.metric, "limit_value": q.limit_value} for q in db.scalars(select(UsageQuota)).all()]


@router.put("/quotas")
def set_quota(body: QuotaIn, request: Request, admin: User = Depends(A_USERS), db: Session = Depends(get_db)):
    q = db.scalar(select(UsageQuota).where(UsageQuota.org_id == body.org_id, UsageQuota.metric == body.metric,
                                           UsageQuota.user_id.is_(None) if body.user_id is None
                                           else UsageQuota.user_id == body.user_id))
    if q is None:
        q = UsageQuota(org_id=body.org_id, user_id=body.user_id, metric=body.metric, limit_value=body.limit_value)
        db.add(q)
    q.limit_value = body.limit_value
    audit(db, admin.id, "admin.quota_set", q, request, **body.model_dump(mode="json"))
    db.commit()
    return {"id": str(q.id), "limit_value": q.limit_value}


@router.get("/billing/transactions")
def billing_tx(status: str | None = None, _: User = Depends(A_USERS), db: Session = Depends(get_db)):
    stmt = select(BillingTransaction)
    if status:
        stmt = stmt.where(BillingTransaction.status == status)
    rows = db.scalars(stmt.order_by(BillingTransaction.created_at.desc()).limit(500)).all()
    return [{"id": str(t.id), "org_id": str(t.org_id), "kind": t.kind, "description": t.description,
             "amount_cents": t.amount_cents, "credits": t.credits, "status": t.status,
             "created_at": t.created_at.isoformat()} for t in rows]


@router.post("/billing/transactions/{tx_id}/mark-paid")
def mark_paid(tx_id: uuid.UUID, request: Request, admin: User = Depends(A_USERS), db: Session = Depends(get_db)):
    from app.api.billing import settle_transaction

    tx = db.get(BillingTransaction, tx_id)
    if tx is None:
        raise HTTPException(404, "Transaction not found")
    settle_transaction(db, tx)
    audit(db, admin.id, "admin.billing_mark_paid", tx, request)
    db.commit()
    return {"id": str(tx.id), "status": tx.status}


@router.get("/usage")
def usage(days: int = 30, _: User = Depends(A_JOBS), db: Session = Depends(get_db)):
    since = date.today() - timedelta(days=min(days, 365))
    rows = db.execute(select(UsageRecord.day, UsageRecord.kind, func.sum(UsageRecord.units), func.sum(UsageRecord.gpu_seconds))
                      .where(UsageRecord.day >= since).group_by(UsageRecord.day, UsageRecord.kind)
                      .order_by(UsageRecord.day)).all()
    top = db.execute(select(UsageRecord.org_id, func.sum(UsageRecord.units)).where(UsageRecord.day >= since)
                     .group_by(UsageRecord.org_id).order_by(func.sum(UsageRecord.units).desc()).limit(10)).all()
    return {"daily": [{"day": d.isoformat(), "kind": k, "units": int(u or 0), "gpu_seconds": float(g or 0)}
                      for d, k, u, g in rows],
            "top_orgs": [{"org_id": str(o), "units": int(u or 0)} for o, u in top]}


# ---------------------------------------------------------------- jobs & queue
@router.get("/jobs")
def admin_jobs(status: str | None = None, pool: str | None = None, job_type: str | None = None,
               user_id: uuid.UUID | None = None, limit: int = 100, offset: int = 0, _: User = Depends(A_JOBS),
               db: Session = Depends(get_db)):
    limit, offset = _page(limit, offset)
    stmt = select(GenerationJob)
    if status:
        stmt = stmt.where(GenerationJob.status == JobStatus(status))
    if pool:
        stmt = stmt.where(GenerationJob.pool == pool)
    if job_type:
        stmt = stmt.where(GenerationJob.job_type == job_type)
    if user_id:
        stmt = stmt.where(GenerationJob.owner_id == user_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(GenerationJob.created_at.desc()).limit(limit).offset(offset)).unique().all()
    return {"total": total, "items": [S.job(j) | {"pool": j.pool, "execution_mode": j.execution_mode} for j in rows]}


@router.get("/queue")
def queue(_: User = Depends(A_JOBS), db: Session = Depends(get_db)):
    rows = db.execute(select(GenerationJob.pool, GenerationJob.status, func.count())
                      .where(GenerationJob.status.in_([JobStatus.queued, JobStatus.running]))
                      .group_by(GenerationJob.pool, GenerationJob.status)).all()
    oldest = db.execute(select(GenerationJob.pool, func.min(GenerationJob.created_at))
                        .where(GenerationJob.status == JobStatus.queued).group_by(GenerationJob.pool)).all()
    out: dict = {}
    for pool, st, c in rows:
        out.setdefault(pool, {"queued": 0, "running": 0})[st.value] = c
    for pool, ts in oldest:
        ts = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
        out.setdefault(pool, {"queued": 0, "running": 0})["oldest_wait_seconds"] = int((datetime.now(UTC) - ts).total_seconds())
    return out


@router.post("/jobs/{job_id}/cancel")
def admin_cancel(job_id: uuid.UUID, request: Request, admin: User = Depends(A_JOBS), db: Session = Depends(get_db)):
    j = db.get(GenerationJob, job_id)
    if j is None:
        raise HTTPException(404, "Job not found")
    if j.status in (JobStatus.queued, JobStatus.running):
        if j.status == JobStatus.queued:
            jobsvc.refund(db, j, "cancelled by admin")
        j.cancel_requested = True
        j.status, j.message, j.finished_at = JobStatus.cancelled, "Cancelled by administrator", datetime.now(UTC)
        notify(db, j.owner_id, "job.cancelled", "A job was cancelled by an administrator", link=f"/jobs/{j.id}")
    audit(db, admin.id, "admin.job_cancel", j, request)
    db.commit()
    return S.job(j)


@router.post("/jobs/{job_id}/retry")
def admin_retry(job_id: uuid.UUID, request: Request, admin: User = Depends(A_JOBS), db: Session = Depends(get_db)):
    j = db.get(GenerationJob, job_id)
    if j is None:
        raise HTTPException(404, "Job not found")
    if j.status not in (JobStatus.failed, JobStatus.cancelled):
        raise HTTPException(409, "Only failed or cancelled jobs can be retried")
    j.status, j.error, j.worker_id, j.attempts, j.progress = JobStatus.queued, None, None, 0, 0.0
    j.cancel_requested, j.finished_at, j.message = False, None, "Re-queued by administrator"
    audit(db, admin.id, "admin.job_retry", j, request)
    db.commit()
    return S.job(j)


@router.post("/jobs/{job_id}/priority")
def admin_priority(job_id: uuid.UUID, body: JobPriorityIn, admin: User = Depends(A_JOBS), db: Session = Depends(get_db)):
    j = db.get(GenerationJob, job_id)
    if j is None:
        raise HTTPException(404, "Job not found")
    j.priority = body.priority
    db.commit()
    return S.job(j)


# ---------------------------------------------------------------- workers / GPU
@router.get("/workers")
def admin_workers(_: User = Depends(A_SYS), db: Session = Depends(get_db)):
    cutoff = datetime.now(UTC) - timedelta(seconds=90)
    out = []
    for w in db.scalars(select(WorkerNode).order_by(WorkerNode.location, WorkerNode.worker_id)).all():
        seen = w.last_seen_at if w.last_seen_at.tzinfo else w.last_seen_at.replace(tzinfo=UTC)
        out.append({"id": str(w.id), "worker_id": w.worker_id, "hostname": w.hostname, "location": w.location,
                    "pools": w.pools, "capabilities": w.capabilities, "engine": w.engine, "gpus": w.gpus,
                    "status": w.status if seen >= cutoff else "offline", "status_detail": w.status_detail,
                    "org_id": str(w.org_id) if w.org_id else None, "loaded_models": w.loaded_models,
                    "current_job_id": str(w.current_job_id) if w.current_job_id else None,
                    "jobs_completed": w.jobs_completed, "jobs_failed": w.jobs_failed, "last_seen_at": seen.isoformat()})
    return out


@router.post("/workers/{worker_pk}/status")
def admin_worker_status(worker_pk: uuid.UUID, body: dict, request: Request, admin: User = Depends(A_SYS),
                        db: Session = Depends(get_db)):
    w = db.get(WorkerNode, worker_pk)
    if w is None:
        raise HTTPException(404, "Worker not found")
    if body.get("status") not in ("online", "draining"):
        raise HTTPException(422, "status must be online or draining")
    w.status = body["status"]
    audit(db, admin.id, "admin.worker_status", w, request, status=w.status)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- storage & config
@router.get("/storage")
def storage(_: User = Depends(A_SYS), db: Session = Depends(get_db)):
    by_purpose = db.execute(select(StorageRecord.purpose, func.count(), func.sum(StorageRecord.size_bytes))
                            .group_by(StorageRecord.purpose)).all()
    by_org = db.execute(select(StorageRecord.org_id, func.sum(StorageRecord.size_bytes)).group_by(StorageRecord.org_id)
                        .order_by(func.sum(StorageRecord.size_bytes).desc()).limit(20)).all()
    return {"by_purpose": [{"purpose": p, "files": c, "bytes": int(b or 0)} for p, c, b in by_purpose],
            "top_orgs": [{"org_id": str(o) if o else None, "bytes": int(b or 0)} for o, b in by_org],
            "soft_deleted_images": db.scalar(select(func.count(GeneratedImage.id)).where(GeneratedImage.is_deleted.is_(True)))}


@router.get("/config")
def get_config(_: User = Depends(A_SYS), db: Session = Depends(get_db)):
    return [{"key": c.key, "value": c.value, "description": c.description, "updated_at": c.updated_at.isoformat()}
            for c in db.scalars(select(SystemConfig).order_by(SystemConfig.key)).all()]


@router.put("/config/{key}")
def set_config(key: str, body: ConfigUpdateIn, request: Request, admin: User = Depends(A_SYS), db: Session = Depends(get_db)):
    c = db.scalar(select(SystemConfig).where(SystemConfig.key == key))
    if c is None:
        raise HTTPException(404, "Unknown config key")
    if c.value is not None and body.value is not None and type(c.value) is not type(body.value) and not (
            isinstance(c.value, (int, float)) and isinstance(body.value, (int, float))):
        raise HTTPException(422, f"Expected {type(c.value).__name__}")
    old, c.value = c.value, body.value
    audit(db, admin.id, "admin.config_set", c, request, key=key, old=old, new=body.value)
    db.commit()
    return {"key": c.key, "value": c.value}


# ---------------------------------------------------------------- AI model registry & licences
def _ai(m: AIModelVersion) -> dict:
    return {"id": str(m.id), "name": m.name, "task": m.task, "source": m.source, "revision": m.revision,
            "version": m.version, "architecture": m.architecture, "supported_tasks": m.supported_tasks,
            "hardware": m.hardware, "checksum_sha256": m.checksum_sha256, "install_config": m.install_config,
            "license": m.license, "license_url": m.license_url, "commercial_use": m.commercial_use,
            "license_reviewed_by": m.license_reviewed_by,
            "license_reviewed_at": m.license_reviewed_at.isoformat() if m.license_reviewed_at else None,
            "is_active": m.is_active, "config": m.config}


@router.get("/ai-models")
def list_ai_models(_: User = Depends(A_AI), db: Session = Depends(get_db)):
    return [_ai(m) for m in db.scalars(select(AIModelVersion).order_by(AIModelVersion.task, AIModelVersion.name)).all()]


@router.post("/ai-models", status_code=201)
def create_ai_model(body: AIModelIn, request: Request, admin: User = Depends(A_AI), db: Session = Depends(get_db)):
    m = AIModelVersion(**body.model_dump(), is_active=False)
    db.add(m)
    db.flush()
    audit(db, admin.id, "admin.ai_model_create", m, request, source=body.source)
    db.commit()
    return _ai(m)


@router.patch("/ai-models/{model_id}")
def update_ai_model(model_id: uuid.UUID, body: AIModelUpdateIn, request: Request, admin: User = Depends(A_AI),
                    db: Session = Depends(get_db)):
    m = db.get(AIModelVersion, model_id)
    if m is None:
        raise HTTPException(404, "AI model not found")
    data = body.model_dump(exclude_none=True)
    if data.get("license_reviewed_by"):
        data["license_reviewed_at"] = datetime.now(UTC)
        db.add(ModelLicense(registry_id=m.id, license_name=data.get("license", m.license), license_url=m.license_url,
                            commercial_use=data.get("commercial_use", m.commercial_use),
                            reviewed_by=data["license_reviewed_by"], evidence=str(body.config or "")[:2000]))
    for k, v in data.items():
        setattr(m, k, v)
    if m.is_active and m.commercial_use not in ("allowed", "restricted"):
        raise HTTPException(409, f"Cannot activate a model whose commercial-use status is '{m.commercial_use}'")
    if m.is_active and not m.license_reviewed_by and data.get("is_active"):
        raise HTTPException(409, "Record a licence review (license_reviewed_by) before activating")
    if data.get("is_active"):
        # one active version per task
        for other in db.scalars(select(AIModelVersion).where(AIModelVersion.task == m.task, AIModelVersion.id != m.id,
                                                             AIModelVersion.is_active.is_(True))):
            other.is_active = False
    audit(db, admin.id, "admin.ai_model_update", m, request, **{k: str(v) for k, v in data.items()})
    db.commit()
    return _ai(m)


@router.get("/ai-models/{model_id}/licenses")
def license_history(model_id: uuid.UUID, _: User = Depends(A_AI), db: Session = Depends(get_db)):
    rows = db.scalars(select(ModelLicense).where(ModelLicense.registry_id == model_id)
                      .order_by(ModelLicense.reviewed_at.desc())).all()
    return [{"license_name": r.license_name, "commercial_use": r.commercial_use, "reviewed_by": r.reviewed_by,
             "reviewed_at": r.reviewed_at.isoformat(), "evidence": r.evidence} for r in rows]


# ---------------------------------------------------------------- logs, moderation, security
@router.get("/errors")
def errors(source: str | None = None, limit: int = 100, _: User = Depends(A_AUDIT), db: Session = Depends(get_db)):
    stmt = select(ErrorLog)
    if source:
        stmt = stmt.where(ErrorLog.source == source)
    rows = db.scalars(stmt.order_by(ErrorLog.created_at.desc()).limit(min(limit, 500))).all()
    return [{"id": str(e.id), "source": e.source, "level": e.level, "message": e.message, "traceback": e.traceback,
             "context": e.context, "created_at": e.created_at.isoformat()} for e in rows]


@router.get("/audit")
def audit_logs(action: str | None = None, actor_id: uuid.UUID | None = None, limit: int = 100, offset: int = 0,
               export: bool = False, _: User = Depends(A_AUDIT), db: Session = Depends(get_db)):
    limit, offset = _page(limit, offset)
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"{action}%"))
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    rows = db.scalars(stmt.order_by(AuditLog.created_at.desc()).limit(10_000 if export else limit)
                      .offset(0 if export else offset)).all()
    items = [{"id": str(a.id), "actor_id": str(a.actor_id) if a.actor_id else None, "action": a.action,
              "target_type": a.target_type, "target_id": a.target_id, "ip_address": a.ip_address, "details": a.details,
              "created_at": a.created_at.isoformat()} for a in rows]
    if export:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(items[0]) if items else ["id"])
        w.writeheader()
        w.writerows(items)
        return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition": 'attachment; filename="audit.csv"'})
    return items


@router.get("/moderation")
def moderation_events(limit: int = 100, _: User = Depends(A_AUDIT), db: Session = Depends(get_db)):
    rows = db.scalars(select(ModerationEvent).order_by(ModerationEvent.created_at.desc()).limit(min(limit, 500))).all()
    return [{"id": str(m.id), "user_id": str(m.user_id) if m.user_id else None, "stage": m.stage, "verdict": m.verdict,
             "reasons": m.reasons, "excerpt": m.excerpt, "created_at": m.created_at.isoformat()} for m in rows]


@router.get("/reports")
def reports(status: str = "open", _: User = Depends(A_AUDIT), db: Session = Depends(get_db)):
    rows = db.scalars(select(ContentReport).where(ContentReport.status == status)
                      .order_by(ContentReport.created_at.desc()).limit(200)).all()
    return [{"id": str(r.id), "reason": r.reason, "details": r.details, "status": r.status,
             "asset_id": str(r.asset_id) if r.asset_id else None, "model_id": str(r.model_id) if r.model_id else None,
             "resolution": r.resolution, "created_at": r.created_at.isoformat()} for r in rows]


class ResolveIn(BaseModel):
    status: str = Field(pattern="^(actioned|dismissed)$")
    resolution: str = Field(min_length=3, max_length=2000)
    remove_asset: bool = False
    archive_model: bool = False


@router.post("/reports/{report_id}/resolve")
def resolve_report(report_id: uuid.UUID, body: ResolveIn, request: Request, admin: User = Depends(A_AUDIT),
                   db: Session = Depends(get_db)):
    r = db.get(ContentReport, report_id)
    if r is None:
        raise HTTPException(404, "Report not found")
    r.status, r.resolution = body.status, body.resolution
    if body.remove_asset and r.asset_id:
        img = db.get(GeneratedImage, r.asset_id)
        if img:
            img.is_deleted, img.deleted_at = True, datetime.now(UTC)
    if body.archive_model and r.model_id:
        m = db.get(ModelProfile, r.model_id)
        if m:
            m.status = "archived"
    audit(db, admin.id, "admin.report_resolve", r, request, **body.model_dump())
    db.commit()
    return {"id": str(r.id), "status": r.status}


@router.get("/security/alerts")
def security_alerts(hours: int = 24, _: User = Depends(A_AUDIT), db: Session = Depends(get_db)):
    since = datetime.now(UTC) - timedelta(hours=min(hours, 720))
    failed = db.execute(select(AuditLog.actor_id, func.count()).where(
        AuditLog.action.in_(["auth.login_failed", "auth.mfa_failed"]), AuditLog.created_at >= since)
        .group_by(AuditLog.actor_id).having(func.count() >= 3)).all()
    blocked = db.execute(select(ModerationEvent.user_id, func.count()).where(
        ModerationEvent.verdict == "blocked", ModerationEvent.created_at >= since)
        .group_by(ModerationEvent.user_id).having(func.count() >= 3)).all()
    locked = db.scalars(select(User).where(User.locked_until > datetime.now(UTC))).all()
    alerts = [{"type": "repeated_failed_logins", "user_id": str(u), "count": c} for u, c in failed]
    alerts += [{"type": "repeated_policy_violations", "user_id": str(u), "count": c} for u, c in blocked]
    alerts += [{"type": "account_locked", "user_id": str(u.id), "email": u.email} for u in locked]
    return alerts


# ---------------------------------------------------------------- consent verification
@router.get("/consents")
def pending_consents(verified: bool = False, _: User = Depends(A_CONSENT), db: Session = Depends(get_db)):
    rows = db.scalars(select(ConsentRecord).where(ConsentRecord.verified.is_(verified), ConsentRecord.revoked.is_(False))
                      .order_by(ConsentRecord.created_at)).all()
    return [S.consent(c) for c in rows]


@router.post("/consents/{consent_id}/verify")
def verify_consent(consent_id: uuid.UUID, body: dict, request: Request, admin: User = Depends(A_CONSENT),
                   db: Session = Depends(get_db)):
    c = db.get(ConsentRecord, consent_id)
    if c is None:
        raise HTTPException(404, "Consent not found")
    approve = bool(body.get("approve", True))
    if approve:
        if not c.document_key or not c.subject_is_adult:
            raise HTTPException(409, "Consent needs a signed document and an adult subject")
        c.verified, c.verified_by_id = True, admin.id
    else:
        c.revoked = True
    notify(db, c.owner_id, "consent.verified" if approve else "consent.rejected",
           "Consent record approved" if approve else "Consent record rejected", body=str(body.get("note", ""))[:500])
    audit(db, admin.id, "admin.consent_verify", c, request, approve=approve)
    db.commit()
    return S.consent(c)


# ---------------------------------------------------------------- backups
@router.get("/backups")
def list_backups(_: User = Depends(A_SYS), db: Session = Depends(get_db)):
    rows = db.scalars(select(BackupRecord).order_by(BackupRecord.created_at.desc()).limit(100)).all()
    return [{"id": str(b.id), "kind": b.kind, "status": b.status, "location": b.location, "size_bytes": b.size_bytes,
             "notes": b.notes, "created_at": b.created_at.isoformat()} for b in rows]


@router.post("/backups", status_code=202)
def request_backup(body: dict, request: Request, admin: User = Depends(A_SYS), db: Session = Depends(get_db)):
    kind = body.get("kind", "database")
    if kind not in ("database", "storage", "full"):
        raise HTTPException(422, "kind must be database, storage or full")
    b = BackupRecord(kind=kind, status="requested", requested_by_id=admin.id, notes=str(body.get("notes", ""))[:500])
    db.add(b)
    db.flush()
    audit(db, admin.id, "admin.backup_request", b, request, kind=kind)
    db.commit()
    from app.tasks import enqueue_backup

    enqueue_backup(str(b.id))
    return {"id": str(b.id), "status": b.status}
