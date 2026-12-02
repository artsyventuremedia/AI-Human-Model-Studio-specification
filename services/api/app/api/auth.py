import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import serializers as S
from app.core import ratelimit, totp
from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import get_current_user
from app.core.security import create_token, decode_token, hash_password, validate_password_strength, verify_password
from app.models import (
    BillingTransaction,
    Organization,
    OrganizationMember,
    Role,
    Subscription,
    User,
    UserSession,
    UserSettings,
)
from app.schemas import ChangePasswordIn, RefreshIn, RegisterIn, SettingsIn
from app.services.audit import audit
from app.services.jobs import PLAN_DEFAULTS
from app.services.notify import notify

router = APIRouter(prefix="/auth", tags=["auth"])
MAX_FAILED = 5
LOCKOUT = timedelta(minutes=15)


class LoginIn(BaseModel):
    email: EmailStr
    password: str
    mfa_code: str | None = Field(default=None, max_length=6)
    device_name: str | None = None


class MfaCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=6)


class MfaDisableIn(MfaCodeIn):
    password: str


def _slug(name: str) -> str:
    return (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "org") + "-" + secrets.token_hex(3)


def create_personal_org(db: Session, user: User, plan: str = "creator") -> Organization:
    org = Organization(name=f"{user.full_name or user.email.split('@')[0]}'s Studio", slug=_slug(user.email.split("@")[0]),
                       is_personal=True, plan=plan, credit_balance=PLAN_DEFAULTS[plan]["monthly_credits"])
    db.add(org)
    db.flush()
    db.add(OrganizationMember(org_id=org.id, user_id=user.id, role="owner"))
    db.add(Subscription(org_id=org.id, user_id=user.id, plan=plan, monthly_credits=PLAN_DEFAULTS[plan]["monthly_credits"],
                        current_period_start=datetime.now(UTC), current_period_end=datetime.now(UTC) + timedelta(days=30)))
    db.add(BillingTransaction(org_id=org.id, user_id=user.id, kind="credit_grant",
                              credits=PLAN_DEFAULTS[plan]["monthly_credits"], description=f"{plan.title()} plan monthly credits"))
    return org


def issue_tokens(db: Session, user: User, request: Request | None, device_id: uuid.UUID | None = None) -> dict:
    refresh = create_token(user.id, "refresh")
    payload = decode_token(refresh, "refresh")
    db.add(UserSession(user_id=user.id, refresh_jti=payload["jti"], device_id=device_id,
                       user_agent=(request.headers.get("user-agent", "") if request else "")[:300],
                       ip_address=ratelimit.client_ip(request) if request else None,
                       expires_at=datetime.fromtimestamp(payload["exp"], UTC), last_used_at=datetime.now(UTC)))
    db.commit()
    return {"access_token": create_token(user.id, "access"), "refresh_token": refresh, "token_type": "bearer",
            "user": S.user(user) | {"organizations": memberships(db, user)}}


def memberships(db: Session, user: User) -> list[dict]:
    rows = db.execute(select(OrganizationMember, Organization).join(Organization, Organization.id == OrganizationMember.org_id)
                      .where(OrganizationMember.user_id == user.id).order_by(OrganizationMember.created_at)).all()
    return [{"id": str(o.id), "name": o.name, "slug": o.slug, "role": m.role, "plan": o.plan, "is_personal": o.is_personal}
            for m, o in rows]


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    if not get_settings().allow_registration:
        raise HTTPException(403, "Registration is disabled")
    ratelimit.hit("register", ratelimit.client_ip(request), get_settings().register_rate_limit_per_hour, 3600)
    try:
        validate_password_strength(body.password)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    role = db.scalar(select(Role).where(Role.name == "creator"))
    user = User(email=email, password_hash=hash_password(body.password), full_name=body.full_name,
                roles=[role] if role else [], settings=UserSettings(preferences={"onboarding_complete": False}))
    db.add(user)
    db.flush()
    create_personal_org(db, user)
    audit(db, user.id, "auth.register", user, request)
    db.commit()
    return issue_tokens(db, user, request)


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    ratelimit.hit("login", ratelimit.client_ip(request), get_settings().login_rate_limit_per_minute)
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    now = datetime.now(UTC)
    if user and user.locked_until and user.locked_until.replace(tzinfo=UTC) > now:
        raise HTTPException(429, "Account temporarily locked after repeated failed logins")
    if not user or not verify_password(body.password, user.password_hash):
        if user:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= MAX_FAILED:
                user.locked_until, user.failed_login_attempts = now + LOCKOUT, 0
                notify(db, user.id, "security.alert", "Account locked after repeated failed sign-in attempts")
            audit(db, user.id, "auth.login_failed", user, request)
            db.commit()
        raise HTTPException(401, "Invalid email or password")
    if not user.is_active:
        raise HTTPException(403, "Account disabled")
    if user.is_suspended:
        raise HTTPException(403, f"Account suspended: {user.suspension_reason or ''}")
    if user.mfa_enabled:
        if not body.mfa_code:
            raise HTTPException(401, {"error": "mfa_required", "message": "Enter your authenticator code"})
        if not totp.verify(user.mfa_secret or "", body.mfa_code):
            user.failed_login_attempts += 1
            audit(db, user.id, "auth.mfa_failed", user, request)
            db.commit()
            raise HTTPException(401, {"error": "mfa_invalid", "message": "Invalid authenticator code"})
    user.failed_login_attempts, user.locked_until, user.last_login_at = 0, None, now
    if user.settings is None:
        user.settings = UserSettings()
    if not db.scalar(select(OrganizationMember).where(OrganizationMember.user_id == user.id)):
        create_personal_org(db, user)
    audit(db, user.id, "auth.login", user, request)
    db.commit()
    return issue_tokens(db, user, request)


@router.post("/refresh")
def refresh(body: RefreshIn, request: Request, db: Session = Depends(get_db)):
    try:
        payload = decode_token(body.refresh_token, "refresh")
    except jwt.PyJWTError as e:
        raise HTTPException(401, "Invalid refresh token") from e
    session = db.scalar(select(UserSession).where(UserSession.refresh_jti == payload["jti"]))
    if session is None or session.revoked_at is not None:
        # Re-use of a rotated/revoked refresh token: revoke every session for this user (token theft defence).
        if session is not None:
            for s in db.scalars(select(UserSession).where(UserSession.user_id == session.user_id,
                                                          UserSession.revoked_at.is_(None))):
                s.revoked_at = datetime.now(UTC)
            db.commit()
        raise HTTPException(401, "Session revoked")
    user = db.get(User, uuid.UUID(payload["sub"]))
    if not user or not user.is_active or user.is_suspended:
        raise HTTPException(401, "User unavailable")
    session.revoked_at = datetime.now(UTC)  # rotate
    db.flush()
    return issue_tokens(db, user, request, session.device_id)


@router.post("/logout")
def logout(body: RefreshIn, db: Session = Depends(get_db)):
    try:
        payload = decode_token(body.refresh_token, "refresh")
    except jwt.PyJWTError:
        return {"ok": True}
    s = db.scalar(select(UserSession).where(UserSession.refresh_jti == payload["jti"]))
    if s and s.revoked_at is None:
        s.revoked_at = datetime.now(UTC)
        db.commit()
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return S.user(user) | {"organizations": memberships(db, user), "active_org_id": str(user.org_id),
                           "org_role": user.org_role, "mfa_enabled": user.mfa_enabled}


@router.patch("/me/settings")
def update_settings(body: SettingsIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.settings is None:
        user.settings = UserSettings()
    data = body.model_dump(exclude_none=True)
    if "full_name" in data:
        user.full_name = data.pop("full_name")
    if "preferences" in data:
        data["preferences"] = {**(user.settings.preferences or {}), **data["preferences"]}
    for k, v in data.items():
        setattr(user.settings, k, v)
    db.commit()
    return S.user(user)


@router.post("/me/password")
def change_password(body: ChangePasswordIn, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    try:
        validate_password_strength(body.new_password)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    user.password_hash = hash_password(body.new_password)
    for s in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))):
        s.revoked_at = datetime.now(UTC)
    audit(db, user.id, "auth.password_changed", user, request)
    notify(db, user.id, "security.alert", "Your password was changed; other sessions were signed out")
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- sessions
@router.get("/sessions")
def list_sessions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None),
                                                UserSession.expires_at > datetime.now(UTC))
                      .order_by(UserSession.created_at.desc())).all()
    return [{"id": str(s.id), "user_agent": s.user_agent, "ip_address": s.ip_address,
             "created_at": s.created_at.isoformat(), "last_used_at": s.last_used_at.isoformat() if s.last_used_at else None,
             "device_id": str(s.device_id) if s.device_id else None} for s in rows]


@router.delete("/sessions/{session_id}", status_code=204)
def revoke_session(session_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = db.get(UserSession, session_id)
    if s is None or s.user_id != user.id:
        raise HTTPException(404, "Session not found")
    s.revoked_at = datetime.now(UTC)
    db.commit()


# ---------------------------------------------------------------- MFA (TOTP)
@router.post("/mfa/setup")
def mfa_setup(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.mfa_enabled:
        raise HTTPException(409, "MFA already enabled")
    secret = totp.new_secret()
    user.mfa_secret = secret
    db.commit()
    return {"secret": secret, "otpauth_uri": totp.provisioning_uri(secret, user.email)}


@router.post("/mfa/enable")
def mfa_enable(body: MfaCodeIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.mfa_secret or not totp.verify(user.mfa_secret, body.code):
        raise HTTPException(400, "Invalid code")
    user.mfa_enabled = True
    audit(db, user.id, "auth.mfa_enabled", user, request)
    db.commit()
    return {"mfa_enabled": True}


@router.post("/mfa/disable")
def mfa_disable(body: MfaDisableIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.password, user.password_hash) or not totp.verify(user.mfa_secret or "", body.code):
        raise HTTPException(400, "Invalid password or code")
    user.mfa_enabled, user.mfa_secret = False, None
    audit(db, user.id, "auth.mfa_disabled", user, request)
    notify(db, user.id, "security.alert", "Two-factor authentication was disabled")
    db.commit()
    return {"mfa_enabled": False}
