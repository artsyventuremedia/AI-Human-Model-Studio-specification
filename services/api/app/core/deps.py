"""Authentication & tenancy dependencies.

Every authenticated request resolves:  user  +  active organization (X-Org-Id header or personal org)  +  org role.
These are attached to the User instance as transient attributes: user.org_id, user.org, user.org_role.
"""
import hashlib
import hmac
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import jwt
from fastapi import Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import decode_token
from app.models import ApiKey, Organization, OrganizationMember, User

bearer = HTTPBearer(auto_error=False)
ORG_ROLE_RANK = {"viewer": 0, "member": 1, "admin": 2, "owner": 3}
API_KEY_PREFIX = "ims_"


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _user_from_api_key(db: Session, key: str) -> tuple[User, uuid.UUID]:
    row = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_api_key(key)))
    if row is None or row.revoked or (row.expires_at and row.expires_at.replace(tzinfo=UTC) < datetime.now(UTC)):
        raise HTTPException(401, "Invalid API key")
    row.last_used_at = datetime.now(UTC)
    user = db.get(User, row.user_id)
    if user is None:
        raise HTTPException(401, "Invalid API key")
    return user, row.org_id


def resolve_org(db: Session, user: User, requested: str | None) -> tuple[Organization, str]:
    stmt = select(OrganizationMember).where(OrganizationMember.user_id == user.id)
    if requested:
        try:
            stmt = stmt.where(OrganizationMember.org_id == uuid.UUID(requested))
        except ValueError as e:
            raise HTTPException(400, "Invalid X-Org-Id") from e
    member = db.scalar(stmt.order_by(OrganizationMember.created_at))
    if member is None:
        raise HTTPException(403, "You are not a member of this organization")
    org = db.get(Organization, member.org_id)
    if org.is_suspended:
        raise HTTPException(403, "Organization suspended")
    return org, member.role


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    x_org_id: str | None = Header(default=None),
    x_execution_mode: str | None = Header(default=None),
    x_target_device: uuid.UUID | None = Header(default=None),
    x_quality_mode: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise HTTPException(401, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    forced_org = None
    if creds.credentials.startswith(API_KEY_PREFIX):
        user, forced_org = _user_from_api_key(db, creds.credentials)
    else:
        try:
            payload = decode_token(creds.credentials, "access")
            user = db.get(User, uuid.UUID(payload["sub"]))
        except (jwt.PyJWTError, KeyError, ValueError) as e:
            raise HTTPException(401, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"}) from e
    if user is None or not user.is_active:
        raise HTTPException(401, "User not found or inactive")
    if user.is_suspended:
        raise HTTPException(403, f"Account suspended: {user.suspension_reason or 'contact support'}")
    org, role = resolve_org(db, user, str(forced_org) if forced_org else x_org_id)
    if org.policies.get("require_mfa") and not user.mfa_enabled and not request.url.path.startswith(
            f"{get_settings().api_prefix}/auth"):
        raise HTTPException(403, {"error": "mfa_required", "message": "Your organization requires MFA. Enable it in settings."})
    ratelimit.hit("api", str(user.id), get_settings().rate_limit_per_minute)
    user.org_id, user.org, user.org_role = org.id, org, role  # transient request context
    user.exec_mode, user.target_device, user.quality_mode = x_execution_mode, x_target_device, x_quality_mode
    request.state.user = user
    return user


def require(*permissions: str, org_role: str | None = None) -> Callable[..., User]:
    """Platform permission check (RBAC roles) + org-role check. Viewers are read-only for unsafe methods."""

    def checker(request: Request, user: User = Depends(get_current_user)) -> User:
        codes = user.permission_codes
        if "*" not in codes:
            missing = [p for p in permissions if p not in codes]
            if missing:
                raise HTTPException(403, f"Missing permission: {', '.join(missing)}")
        if request.method not in ("GET", "HEAD", "OPTIONS") and user.org_role == "viewer":
            raise HTTPException(403, "Viewers have read-only access in this organization")
        if org_role and ORG_ROLE_RANK[user.org_role] < ORG_ROLE_RANK[org_role]:
            raise HTTPException(403, f"Requires organization role '{org_role}' or higher")
        return user

    return checker


def require_worker(x_worker_token: str | None = Header(default=None)) -> str:
    if not x_worker_token or not hmac.compare_digest(x_worker_token, get_settings().worker_token):
        raise HTTPException(401, "Invalid worker token")
    return x_worker_token


def get_owned(db: Session, model, obj_id: uuid.UUID, user: User, owner_field: str = "owner_id"):
    """Fetch an object within the caller's tenant. Org-scoped objects are visible to all org members."""
    obj = db.get(model, obj_id)
    if obj is None:
        raise HTTPException(404, f"{model.__name__} not found")
    if hasattr(obj, "org_id") and getattr(obj, "org_id", None) is not None:
        if obj.org_id != getattr(user, "org_id", None):
            raise HTTPException(404, f"{model.__name__} not found")
    elif getattr(obj, owner_field, None) != user.id:
        raise HTTPException(404, f"{model.__name__} not found")
    return obj
