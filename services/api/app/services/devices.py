"""Device (desktop app / local agent) credentials. Secrets are random 256-bit values stored as SHA-256 hashes."""
import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Device


def new_secret() -> tuple[str, str]:
    secret = secrets.token_urlsafe(32)
    return secret, hashlib.sha256(secret.encode()).hexdigest()


def verify_device(db: Session, device_id: uuid.UUID, secret: str) -> Device:
    d = db.get(Device, device_id)
    if d is None or d.revoked or not hmac.compare_digest(d.secret_hash, hashlib.sha256(secret.encode()).hexdigest()):
        raise HTTPException(401, "Invalid device credentials")
    d.last_seen_at = datetime.now(UTC)
    return d
