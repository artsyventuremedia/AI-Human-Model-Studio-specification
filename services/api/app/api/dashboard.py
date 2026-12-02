"""Dashboard, notifications, misuse reporting and real-time job updates over WebSocket."""
import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import serializers as S
from app.core.db import SessionLocal, get_db
from app.core.deps import get_current_user, get_owned, require
from app.core.security import decode_token
from app.models import (
    AuditLog,
    Campaign,
    ContentReport,
    GeneratedImage,
    GenerationJob,
    Influencer,
    JobStatus,
    ModelProfile,
    Notification,
    OrganizationMember,
    Photoshoot,
    Project,
    StorageRecord,
    User,
    WorkerNode,
)
from app.services.files import signed_url

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    org_id = user.org_id
    active_states = [JobStatus.queued, JobStatus.running]
    storage = db.scalar(select(func.coalesce(func.sum(StorageRecord.size_bytes), 0)).where(StorageRecord.org_id == org_id))
    cutoff = datetime.now(UTC) - timedelta(seconds=90)
    workers = db.scalars(select(WorkerNode).where(WorkerNode.last_seen_at >= cutoff)).all()
    visible = [w for w in workers if w.location == "cloud" or w.org_id == org_id]
    pools: dict[str, dict] = {}
    for w in visible:
        for p in w.pools or []:
            s = pools.setdefault(p, {"online": 0, "unavailable": 0, "busy": 0})
            if w.status == "online":
                s["online"] += 1
                s["busy"] += 1 if w.current_job_id else 0
            elif w.status == "unavailable":
                s["unavailable"] += 1
    recent_activity = db.scalars(select(AuditLog).where(AuditLog.actor_id == user.id)
                                 .order_by(AuditLog.created_at.desc()).limit(10)).all()
    return {
        "totals": {
            "models": db.scalar(select(func.count(ModelProfile.id)).where(ModelProfile.org_id == org_id)),
            "images": db.scalar(select(func.count(GeneratedImage.id)).where(GeneratedImage.org_id == org_id,
                                                                            GeneratedImage.is_deleted.is_(False),
                                                                            GeneratedImage.kind == "image")),
            "favorites": db.scalar(select(func.count(GeneratedImage.id)).where(GeneratedImage.org_id == org_id,
                                                                               GeneratedImage.is_favorite.is_(True))),
            "influencers": db.scalar(select(func.count(Influencer.id)).where(Influencer.org_id == org_id,
                                                                            Influencer.kind == "influencer")),
            "ambassadors": db.scalar(select(func.count(Influencer.id)).where(Influencer.org_id == org_id,
                                                                            Influencer.kind == "ambassador")),
            "active_jobs": db.scalar(select(func.count(GenerationJob.id)).where(GenerationJob.org_id == org_id,
                                                                                GenerationJob.status.in_(active_states))),
            "storage_bytes": int(storage),
            "credit_balance": user.org.credit_balance,
        },
        "active_jobs": [S.job(j) for j in db.scalars(select(GenerationJob).where(
            GenerationJob.org_id == org_id, GenerationJob.status.in_(active_states))
            .order_by(GenerationJob.created_at.desc()).limit(10)).unique().all()],
        "recent_jobs": [S.job(j) for j in db.scalars(select(GenerationJob).where(GenerationJob.org_id == org_id)
                                                    .order_by(GenerationJob.created_at.desc()).limit(10)).unique().all()],
        "recent_projects": [S.project(p) for p in db.scalars(select(Project).where(
            Project.org_id == org_id, Project.archived.is_(False)).order_by(Project.updated_at.desc()).limit(6)).all()],
        "recent_photoshoots": [S.photoshoot(p) for p in db.scalars(select(Photoshoot).where(Photoshoot.org_id == org_id)
                                                                   .order_by(Photoshoot.created_at.desc()).limit(6)).all()],
        "recent_campaigns": [S.campaign(c) for c in db.scalars(select(Campaign).where(Campaign.org_id == org_id)
                                                               .order_by(Campaign.created_at.desc()).limit(6)).all()],
        "saved_models": [S.model_profile(m) for m in db.scalars(select(ModelProfile).where(
            ModelProfile.org_id == org_id, ModelProfile.status == "active").order_by(ModelProfile.updated_at.desc())
            .limit(8)).all()],
        "favorite_images": [S.image(i) for i in db.scalars(select(GeneratedImage).where(
            GeneratedImage.org_id == org_id, GeneratedImage.is_favorite.is_(True), GeneratedImage.is_deleted.is_(False))
            .order_by(GeneratedImage.created_at.desc()).limit(12)).all()],
        "gpu_status": {"pools": pools, "workers_visible": len(visible)},
        "recent_activity": [{"action": a.action, "target_type": a.target_type, "at": a.created_at.isoformat()}
                            for a in recent_activity],
    }


# ---------------------------------------------------------------- notifications
@router.get("/notifications")
def notifications(unread: bool = False, limit: int = Query(50, le=200), user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread:
        stmt = stmt.where(Notification.read_at.is_(None))
    rows = db.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit)).all()
    unread_count = db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id,
                                                                       Notification.read_at.is_(None)))
    return {"unread": unread_count, "items": [{"id": str(n.id), "kind": n.kind, "title": n.title, "body": n.body,
                                               "link": n.link, "read": n.read_at is not None,
                                               "created_at": n.created_at.isoformat()} for n in rows]}


@router.post("/notifications/read")
def mark_read(body: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ids = body.get("ids")
    stmt = select(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if ids:
        stmt = stmt.where(Notification.id.in_([uuid.UUID(str(i)) for i in ids]))
    for n in db.scalars(stmt):
        n.read_at = datetime.now(UTC)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- misuse reporting
class ReportIn(BaseModel):
    reason: str = Field(pattern="^(impersonation|non_consensual|minor|sexual|deceptive_endorsement|copyright|other)$")
    asset_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None
    details: str = Field(default="", max_length=4000)


@router.post("/reports", status_code=201)
def report(body: ReportIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not (body.asset_id or body.model_id):
        raise HTTPException(422, "Report an asset or a model")
    if body.asset_id:
        get_owned(db, GeneratedImage, body.asset_id, user)
    if body.model_id:
        get_owned(db, ModelProfile, body.model_id, user)
    r = ContentReport(reporter_id=user.id, **body.model_dump())
    db.add(r)
    db.commit()
    return {"id": str(r.id), "status": r.status}


# ---------------------------------------------------------------- websocket
@router.websocket("/ws")
async def ws_updates(websocket: WebSocket, token: str = Query(...), org_id: str | None = Query(None)):
    """Pushes {type: job, job} and {type: notification} events. Clients fall back to polling /jobs?active=true."""
    try:
        payload = decode_token(token, "access")
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        await websocket.close(code=4401)
        return
    with SessionLocal() as db:
        user = db.get(User, user_id)
        stmt = select(OrganizationMember).where(OrganizationMember.user_id == user_id)
        if org_id:
            try:
                stmt = stmt.where(OrganizationMember.org_id == uuid.UUID(org_id))
            except ValueError:
                await websocket.close(code=4400)
                return
        member = db.scalar(stmt)
        if user is None or not user.is_active or user.is_suspended or member is None:
            await websocket.close(code=4403)
            return
        tenant = member.org_id
    await websocket.accept()
    last = datetime.now(UTC) - timedelta(seconds=5)
    try:
        while True:
            now = datetime.now(UTC)
            with SessionLocal() as db:
                changed = db.scalars(select(GenerationJob).where(GenerationJob.org_id == tenant,
                                                                 GenerationJob.owner_id == user_id,
                                                                 GenerationJob.updated_at > last)
                                     .order_by(GenerationJob.updated_at).limit(50)).unique().all()
                notes = db.scalars(select(Notification).where(Notification.user_id == user_id,
                                                              Notification.created_at > last)).all()
                events = [{"type": "job", "job": S.job(j)} for j in changed] + [
                    {"type": "notification", "notification": {"id": str(n.id), "kind": n.kind, "title": n.title,
                                                              "body": n.body, "link": n.link}} for n in notes]
            last = now
            for e in events:
                await websocket.send_json(e)
            try:
                msg = await asyncio.wait_for(websocket.receive_text(), timeout=1.5)
                if msg == "ping":
                    await websocket.send_json({"type": "pong"})
            except TimeoutError:
                pass
    except WebSocketDisconnect:
        return
