"""Password hashing (Argon2id), JWT tokens and field-level encryption (Fernet)."""
import base64
import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet
from sqlalchemy import String, TypeDecorator

from app.core.config import get_settings

_hasher = PasswordHasher()
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def validate_password_strength(password: str) -> None:
    if len(password) < 10:
        raise ValueError("Password must be at least 10 characters")
    if password.lower() == password or password.upper() == password or not any(c.isdigit() for c in password):
        raise ValueError("Password must mix upper/lower case letters and digits")


def create_token(subject: uuid.UUID, kind: str = "access", extra: dict | None = None) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    exp = now + (timedelta(minutes=s.access_token_minutes) if kind == "access" else timedelta(days=s.refresh_token_days))
    payload = {"sub": str(subject), "type": kind, "iat": now, "exp": exp, "jti": secrets.token_hex(8)}
    if extra:
        payload.update(extra)
    return jwt.encode(payload, s.secret_key, algorithm=ALGORITHM)


def decode_token(token: str, kind: str = "access") -> dict:
    payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
    if payload.get("type") != kind:
        raise jwt.InvalidTokenError("wrong token type")
    return payload


def _fernet() -> Fernet:
    s = get_settings()
    key = s.encryption_key
    if not key:
        # Derive a deterministic key from the secret key (dev only; set IMS_ENCRYPTION_KEY in production).
        key = base64.urlsafe_b64encode(hashlib.sha256(s.secret_key.encode()).digest()).decode()
    return Fernet(key.encode())


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


class EncryptedString(TypeDecorator):
    """Transparently encrypts a string column at rest."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else encrypt(value)

    def process_result_value(self, value, dialect):
        return None if value is None else decrypt(value)
