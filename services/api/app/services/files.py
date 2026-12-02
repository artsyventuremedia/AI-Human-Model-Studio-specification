"""Expiring HMAC-signed file URLs, so <img> tags can load private assets without exposing bearer tokens."""
import hashlib
import hmac
import time

from app.core.config import get_settings

URL_TTL_SECONDS = 6 * 3600


def _sig(key: str, exp: int) -> str:
    msg = f"{key}:{exp}".encode()
    return hmac.new(get_settings().secret_key.encode(), msg, hashlib.sha256).hexdigest()[:32]


def signed_url(key: str | None) -> str | None:
    if not key:
        return None
    # Round expiry to the hour so URLs are cache-friendly within a window.
    exp = (int(time.time()) // 3600 + 1) * 3600 + URL_TTL_SECONDS
    return f"{get_settings().api_prefix}/assets/files/{key}?exp={exp}&sig={_sig(key, exp)}"


def verify(key: str, exp: int, sig: str) -> bool:
    return exp >= time.time() and hmac.compare_digest(_sig(key, exp), sig)
