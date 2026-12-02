"""Organizations, members/teams, org policies, brands, devices and API keys."""
import re
import secrets
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import API_KEY_PREFIX, get_current_user, get_owned, hash_api_key, require
from app.models import (
    ApiKey,
    Brand,
    Campaign,
    Device,
    Influencer,
    ModelProfile,
    Organization,
    OrganizationMember,
    User,
    UserSession,
    WorkerNode,
)
from app.services import devices as devsvc
from app.services.audit import audit
from app.services.files import signed_url
from app.services.notify import notify
from app.services.uploads import save_image_upload

router = APIRouter(tags=["organizations"])

POLICY_KEYS = {"daily_generation_quota", "storage_quota_mb", "allowed_execution_modes", "default_execution_mode",
               "retention_days", "require_mfa", "allow_real_person_references", "credit_metering", "auto_train_identity",
               "auto_train_min_references", "auto_train_retrain_delta", "auto_curate_references"}


class OrgIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)


class MemberIn(BaseModel):
    email: EmailStr
    role: str = Field(default="member", pattern="^(admin|member|viewer)$")
    team: str | None = Field(default=None, max_length=100)


class MemberUpdateIn(BaseModel):
    role: str | None = Field(default=None, pattern="^(owner|admin|member|viewer)$")
    team: str | None = Field(default=None, max_length=100)


class BrandIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    guidelines: dict = {}


class DeviceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    platform: str = "windows"
    app_version: str = ""
    agent_enabled: bool = False
    gpus: list[dict] = []


class DeviceUpdateIn(BaseModel):
    name: str | None = None
    agent_enabled: bool | None = None


class DeviceTokenIn(BaseModel):
    device_id: uuid.UUID
    device_secret: str


class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[str] = ["studio"]
    expires_at: datetime | None = None


def _org(o: Organization, role: str | None = None) -> dict:
    return {"id": str(o.id), "name": o.name, "slug": o.slug, "plan": o.plan, "is_personal": o.is_personal,
            "credit_balance": o.credit_balance, "policies": o.policies, "is_suspended": o.is_suspended,
            "role": role, "created_at": o.created_at.isoformat()}


# ---------------------------------------------------------------- organizations
@router.get("/organizations")
def my_orgs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(OrganizationMember, Organization).join(Organization, Organization.id == OrganizationMember.org_id)
                      .where(OrganizationMember.user_id == user.id)).all()
    return [_org(o, m.role) for m, o in rows]


@router.post("/organizations", status_code=201)
def create_org(body: OrgIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    slug = (re.sub(r"[^a-z0-9]+", "-", body.name.lower()).strip("-")[:60] or "org") + "-" + secrets.token_hex(3)
    org = Organization(name=body.name, slug=slug, plan="business", credit_balance=0,
                       policies={"allowed_execution_modes": ["auto", "local", "cloud", "private"]})
    db.add(org)
    db.flush()
    db.add(OrganizationMember(org_id=org.id, user_id=user.id, role="owner"))
    audit(db, user.id, "org.create", org, request)
    db.commit()
    return _org(org, "owner")


@router.get("/organizations/current")
def current_org(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    o = user.org
    stats = {
        "members": db.scalar(select(func.count(OrganizationMember.id)).where(OrganizationMember.org_id == o.id)),
        "models": db.scalar(select(func.count(ModelProfile.id)).where(ModelProfile.org_id == o.id)),
        "brands": db.scalar(select(func.count(Brand.id)).where(Brand.org_id == o.id)),
    }
    return _org(o, user.org_role) | {"stats": stats}


@router.patch("/organizations/current")
def update_org(body: dict, request: Request, user: User = Depends(require(org_role="admin")), db: Session = Depends(get_db)):
    o = user.org
    if "name" in body:
        o.name = str(body["name"])[:200]
    if "policies" in body:
        unknown = set(body["policies"]) - POLICY_KEYS
        if unknown:
            raise HTTPException(422, f"Unknown policy keys: {sorted(unknown)}")
        modes = body["policies"].get("allowed_execution_modes")
        if modes is not None and (not modes or set(modes) - {"auto", "local", "cloud", "private"}):
            raise HTTPException(422, "Invalid allowed_execution_modes")
        o.policies = {**o.policies, **body["policies"]}
    audit(db, user.id, "org.update", o, request, fields=list(body))
    db.commit()
    return _org(o, user.org_role)


@router.get("/organizations/current/members")
def list_members(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(OrganizationMember, User).join(User, User.id == OrganizationMember.user_id)
                      .where(OrganizationMember.org_id == user.org_id).order_by(OrganizationMember.created_at)).all()
    return [{"id": str(m.id), "user_id": str(u.id), "email": u.email, "full_name": u.full_name, "role": m.role,
             "team": m.team, "mfa_enabled": u.mfa_enabled, "joined_at": m.created_at.isoformat()} for m, u in rows]


@router.post("/organizations/current/members", status_code=201)
def add_member(body: MemberIn, request: Request, user: User = Depends(require(org_role="admin")),
               db: Session = Depends(get_db)):
    if user.org.is_personal:
        raise HTTPException(409, "Personal studios cannot have members; create a team organization")
    target = db.scalar(select(User).where(User.email == body.email.lower()))
    if target is None:
        raise HTTPException(404, "No user with that email; ask them to register first")
    if db.scalar(select(OrganizationMember).where(OrganizationMember.org_id == user.org_id,
                                                  OrganizationMember.user_id == target.id)):
        raise HTTPException(409, "Already a member")
    db.add(OrganizationMember(org_id=user.org_id, user_id=target.id, role=body.role, team=body.team))
    notify(db, target.id, "org.invited", f"You were added to {user.org.name}", link="/settings/organization")
    audit(db, user.id, "org.member_add", user.org, request, member=target.email, role=body.role)
    db.commit()
    return {"ok": True}


@router.patch("/organizations/current/members/{member_id}")
def update_member(member_id: uuid.UUID, body: MemberUpdateIn, request: Request,
                  user: User = Depends(require(org_role="admin")), db: Session = Depends(get_db)):
    m = db.get(OrganizationMember, member_id)
    if m is None or m.org_id != user.org_id:
        raise HTTPException(404, "Member not found")
    if body.role:
        if (body.role == "owner" or m.role == "owner") and user.org_role != "owner":
            raise HTTPException(403, "Only owners can grant or change the owner role")
        if m.role == "owner" and body.role != "owner":
            owners = db.scalar(select(func.count(OrganizationMember.id)).where(
                OrganizationMember.org_id == user.org_id, OrganizationMember.role == "owner"))
            if owners <= 1:
                raise HTTPException(409, "An organization needs at least one owner")
        m.role = body.role
    if body.team is not None:
        m.team = body.team or None
    audit(db, user.id, "org.member_update", m, request, role=m.role, team=m.team)
    db.commit()
    return {"id": str(m.id), "role": m.role, "team": m.team}


@router.delete("/organizations/current/members/{member_id}", status_code=204)
def remove_member(member_id: uuid.UUID, request: Request, user: User = Depends(require(org_role="admin")),
                  db: Session = Depends(get_db)):
    m = db.get(OrganizationMember, member_id)
    if m is None or m.org_id != user.org_id:
        raise HTTPException(404, "Member not found")
    if m.role == "owner":
        raise HTTPException(409, "Transfer ownership before removing an owner")
    audit(db, user.id, "org.member_remove", m, request)
    db.delete(m)
    db.commit()


@router.get("/organizations/current/workers")
def org_workers(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """GPU execution status visible to the org: cloud pool summary + the org's private/local workers."""
    from datetime import timedelta

    cutoff = datetime.now(UTC) - timedelta(seconds=90)
    rows = db.scalars(select(WorkerNode)).all()
    out = []
    for w in rows:
        if w.location != "cloud" and w.org_id != user.org_id:
            continue
        online = w.last_seen_at and w.last_seen_at.replace(tzinfo=UTC) >= cutoff
        out.append({"worker_id": w.worker_id if w.location != "cloud" else w.worker_id.split("-")[0] + "-…",
                    "location": w.location, "pools": w.pools, "status": w.status if online else "offline",
                    "status_detail": w.status_detail, "gpus": [{"name": g.get("name"), "util": g.get("util"),
                                                                 "mem_used": g.get("mem_used"), "mem_total": g.get("mem_total")}
                                                                for g in (w.gpus or [])],
                    "device_id": str(w.device_id) if w.device_id else None})
    return out


# ---------------------------------------------------------------- brands
def _brand(b: Brand, counts: dict | None = None) -> dict:
    return {"id": str(b.id), "name": b.name, "description": b.description, "guidelines": b.guidelines,
            "logo_url": signed_url(b.logo_key), "created_at": b.created_at.isoformat(), **(counts or {})}


@router.get("/brands")
def list_brands(user: User = Depends(require("influencer:use")), db: Session = Depends(get_db)):
    rows = db.scalars(select(Brand).where(Brand.org_id == user.org_id).order_by(Brand.name)).all()
    out = []
    for b in rows:
        out.append(_brand(b, {
            "ambassador_count": db.scalar(select(func.count(Influencer.id)).where(Influencer.brand_id == b.id)),
            "campaign_count": db.scalar(select(func.count(Campaign.id)).where(Campaign.brand_id == b.id)),
            "model_count": db.scalar(select(func.count(ModelProfile.id)).where(ModelProfile.brand_id == b.id))}))
    return out


@router.post("/brands", status_code=201)
def create_brand(body: BrandIn, user: User = Depends(require("influencer:use")), db: Session = Depends(get_db)):
    b = Brand(org_id=user.org_id, owner_id=user.id, **body.model_dump())
    db.add(b)
    db.commit()
    return _brand(b)


@router.get("/brands/{brand_id}")
def get_brand(brand_id: uuid.UUID, user: User = Depends(require("influencer:use")), db: Session = Depends(get_db)):
    from app import serializers as S

    b = get_owned(db, Brand, brand_id, user)
    ambassadors = db.scalars(select(Influencer).where(Influencer.brand_id == b.id)).all()
    campaigns = db.scalars(select(Campaign).where(Campaign.brand_id == b.id).order_by(Campaign.created_at.desc())).all()
    models = db.scalars(select(ModelProfile).where(ModelProfile.brand_id == b.id)).all()
    return _brand(b) | {"ambassadors": [S.influencer(i) for i in ambassadors],
                        "campaigns": [S.campaign(c) for c in campaigns], "models": [S.model_profile(m) for m in models]}


@router.patch("/brands/{brand_id}")
def update_brand(brand_id: uuid.UUID, body: BrandIn, user: User = Depends(require("influencer:use")),
                 db: Session = Depends(get_db)):
    b = get_owned(db, Brand, brand_id, user)
    for k, v in body.model_dump().items():
        setattr(b, k, v)
    db.commit()
    return _brand(b)


@router.post("/brands/{brand_id}/logo")
def upload_logo(brand_id: uuid.UUID, file: UploadFile = File(...), user: User = Depends(require("influencer:use")),
                db: Session = Depends(get_db)):
    b = get_owned(db, Brand, brand_id, user)
    b.logo_key, _, _ = save_image_upload(db, user.id, file, "brand")
    db.commit()
    return _brand(b)


@router.delete("/brands/{brand_id}", status_code=204)
def delete_brand(brand_id: uuid.UUID, user: User = Depends(require("influencer:use", org_role="admin")),
                 db: Session = Depends(get_db)):
    db.delete(get_owned(db, Brand, brand_id, user))
    db.commit()


# ---------------------------------------------------------------- devices (desktop app / local agent)
def _device(d: Device) -> dict:
    return {"id": str(d.id), "name": d.name, "platform": d.platform, "app_version": d.app_version, "gpus": d.gpus,
            "agent_enabled": d.agent_enabled, "revoked": d.revoked, "created_at": d.created_at.isoformat(),
            "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None}


@router.get("/devices")
def list_devices(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Device).where(Device.user_id == user.id, Device.org_id == user.org_id)
                      .order_by(Device.created_at.desc())).all()
    return [_device(d) for d in rows]


@router.post("/devices", status_code=201)
def register_device(body: DeviceIn, request: Request, user: User = Depends(require("studio:use")),
                    db: Session = Depends(get_db)):
    if body.agent_enabled and "local" not in user.org.policies.get("allowed_execution_modes", ["auto", "local", "cloud", "private"]):
        raise HTTPException(403, "Local execution is disabled by your organization")
    secret, digest = devsvc.new_secret()
    d = Device(user_id=user.id, org_id=user.org_id, name=body.name, platform=body.platform, app_version=body.app_version,
               agent_enabled=body.agent_enabled, gpus=body.gpus, secret_hash=digest, last_seen_at=datetime.now(UTC))
    db.add(d)
    db.flush()
    audit(db, user.id, "device.register", d, request, name=body.name)
    notify(db, user.id, "security.alert", f"New device registered: {body.name}")
    db.commit()
    # The secret is returned exactly once; the desktop app stores it in the OS credential vault.
    return _device(d) | {"device_secret": secret}


@router.patch("/devices/{device_id}")
def update_device(device_id: uuid.UUID, body: DeviceUpdateIn, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    d = db.get(Device, device_id)
    if d is None or d.user_id != user.id:
        raise HTTPException(404, "Device not found")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(d, k, v)
    db.commit()
    return _device(d)


@router.delete("/devices/{device_id}", status_code=204)
def revoke_device(device_id: uuid.UUID, request: Request, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    d = db.get(Device, device_id)
    if d is None or d.user_id != user.id:
        raise HTTPException(404, "Device not found")
    d.revoked, d.agent_enabled = True, False
    for s in db.scalars(select(UserSession).where(UserSession.device_id == d.id, UserSession.revoked_at.is_(None))):
        s.revoked_at = datetime.now(UTC)
    for w in db.scalars(select(WorkerNode).where(WorkerNode.device_id == d.id)):
        w.status = "offline"
    audit(db, user.id, "device.revoke", d, request)
    db.commit()


@router.post("/devices/token")
def device_token(body: DeviceTokenIn, request: Request, db: Session = Depends(get_db)):
    """Desktop app silent sign-in: exchange stored device credentials for a session."""
    from app.api.auth import issue_tokens

    d = devsvc.verify_device(db, body.device_id, body.device_secret)
    user = db.get(User, d.user_id)
    if user is None or not user.is_active or user.is_suspended:
        raise HTTPException(401, "User unavailable")
    return issue_tokens(db, user, request, d.id) | {"org_id": str(d.org_id)}


# ---------------------------------------------------------------- API keys
@router.get("/api-keys")
def list_keys(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ApiKey).where(ApiKey.user_id == user.id, ApiKey.org_id == user.org_id)
                      .order_by(ApiKey.created_at.desc())).all()
    return [{"id": str(k.id), "name": k.name, "prefix": k.prefix, "scopes": k.scopes, "revoked": k.revoked,
             "created_at": k.created_at.isoformat(), "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
             "expires_at": k.expires_at.isoformat() if k.expires_at else None} for k in rows]


@router.post("/api-keys", status_code=201)
def create_key(body: ApiKeyIn, request: Request, user: User = Depends(require("studio:use")), db: Session = Depends(get_db)):
    raw = API_KEY_PREFIX + secrets.token_urlsafe(32)
    k = ApiKey(user_id=user.id, org_id=user.org_id, name=body.name, prefix=raw[:12], key_hash=hash_api_key(raw),
               scopes=body.scopes, expires_at=body.expires_at)
    db.add(k)
    db.flush()
    audit(db, user.id, "apikey.create", k, request, name=body.name)
    db.commit()
    return {"id": str(k.id), "name": k.name, "prefix": k.prefix, "key": raw}  # shown once


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_key(key_id: uuid.UUID, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    k = db.get(ApiKey, key_id)
    if k is None or k.user_id != user.id:
        raise HTTPException(404, "API key not found")
    k.revoked = True
    audit(db, user.id, "apikey.revoke", k, request)
    db.commit()
