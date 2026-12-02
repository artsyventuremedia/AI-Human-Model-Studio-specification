"""Fixed-window rate limiting backed by Redis, with an in-process fallback when Redis is unavailable."""
import threading
import time
from functools import lru_cache

from fastapi import HTTPException, Request

from app.core.config import get_settings


@lru_cache
def get_redis():
    url = get_settings().redis_url
    if not url or get_settings().environment == "test":
        return None
    try:
        import redis

        client = redis.Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)
        client.ping()
        return client
    except Exception:  # noqa: BLE001
        return None


class _MemoryCounter:
    def __init__(self):
        self._lock = threading.Lock()
        self._data: dict[str, tuple[int, float]] = {}

    def incr(self, key: str, window: int) -> int:
        now = time.time()
        with self._lock:
            count, expires = self._data.get(key, (0, now + window))
            if now > expires:
                count, expires = 0, now + window
            count += 1
            self._data[key] = (count, expires)
            if len(self._data) > 50_000:
                self._data = {k: v for k, v in self._data.items() if v[1] > now}
            return count

    def reset(self):
        with self._lock:
            self._data.clear()


memory_counter = _MemoryCounter()


def hit(bucket: str, identity: str, limit: int, window: int = 60) -> None:
    key = f"rl:{bucket}:{identity}:{int(time.time() // window)}"
    r = get_redis()
    if r is not None:
        try:
            pipe = r.pipeline()
            pipe.incr(key)
            pipe.expire(key, window + 5)
            count = pipe.execute()[0]
        except Exception:  # noqa: BLE001
            count = memory_counter.incr(key, window)
    else:
        count = memory_counter.incr(key, window)
    if count > limit:
        raise HTTPException(429, "Rate limit exceeded, please slow down", headers={"Retry-After": str(window)})


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")
