"""HTTP client for the worker <-> API job protocol (docs/api/worker-protocol.md)."""
from __future__ import annotations

import json
import logging
import random
import time

import httpx

log = logging.getLogger("ims_worker.client")
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"API {status}: {detail}")
        self.status, self.detail = status, detail


class WorkerClient:
    def __init__(self, base_url: str, *, worker_token: str | None = None, device_id: str | None = None,
                 device_secret: str | None = None, timeout: float = 60.0, retries: int = 5, backoff: float = 1.0,
                 transport: httpx.BaseTransport | None = None):
        if not worker_token and not (device_id and device_secret):
            raise ValueError("worker_token or device credentials are required")
        headers = {"User-Agent": "ims-worker/0.1"}
        if worker_token:
            headers["X-Worker-Token"] = worker_token
        else:
            headers["Authorization"] = f"Device {device_id}:{device_secret}"
        self.base = base_url.rstrip("/")
        self.retries, self.backoff = retries, backoff
        self.http = httpx.Client(base_url=self.base, headers=headers, timeout=timeout, transport=transport)

    def close(self):
        self.http.close()

    # ------------------------------------------------------------------ transport with retries
    def _request(self, method: str, path: str, **kw) -> httpx.Response:
        attempt = 0
        while True:
            try:
                r = self.http.request(method, path, **kw)
            except (httpx.TransportError, httpx.TimeoutException) as e:
                if attempt >= self.retries:
                    raise
                log.warning("%s %s failed (%s), retrying", method, path, e)
            else:
                if r.status_code < 400:
                    return r
                if r.status_code not in RETRY_STATUS or attempt >= self.retries:
                    try:
                        detail = r.json().get("detail", r.text)
                    except ValueError:
                        detail = r.text
                    raise ApiError(r.status_code, detail if isinstance(detail, str) else json.dumps(detail))
                log.warning("%s %s -> %s, retrying", method, path, r.status_code)
            attempt += 1
            delay = min(30.0, self.backoff * 2 ** (attempt - 1)) * (0.5 + random.random() / 2)
            time.sleep(delay)

    # ------------------------------------------------------------------ protocol
    def register(self, payload: dict) -> dict:
        return self._request("POST", "/register", json=payload).json()

    def heartbeat(self, payload: dict) -> dict:
        return self._request("POST", "/heartbeat", json=payload).json()

    def set_status(self, worker_id: str, status: str, status_detail: str = "") -> dict:
        return self._request("POST", "/status", json={"worker_id": worker_id, "status": status,
                                                       "status_detail": status_detail[:500]}).json()

    def claim(self, worker_id: str, capabilities: list[str]) -> dict | None:
        r = self._request("POST", "/claim", json={"worker_id": worker_id, "capabilities": capabilities})
        return None if r.status_code == 204 or not r.content else r.json()

    def download(self, key: str) -> bytes:
        return self._request("GET", f"/files/{key}").content

    def progress(self, job_id: str, progress: float, message: str = "") -> bool:
        r = self._request("POST", f"/jobs/{job_id}/progress",
                          json={"progress": max(0.0, min(1.0, progress)), "message": message[:500]})
        return bool(r.json().get("cancel"))

    def upload(self, job_id: str, data: bytes, filename: str, content_type: str, meta: dict) -> dict:
        files = {"file": (filename, data, content_type)}
        return self._request("POST", f"/jobs/{job_id}/results", files=files, data={"meta": json.dumps(meta)}).json()

    def complete(self, job_id: str, result: dict, gpu_seconds: float) -> dict:
        return self._request("POST", f"/jobs/{job_id}/complete", json={"result": result, "gpu_seconds": gpu_seconds}).json()

    def fail(self, job_id: str, error: str, traceback: str | None = None, retryable: bool = False,
             blocked: bool = False) -> dict:
        return self._request("POST", f"/jobs/{job_id}/fail", json={"error": error[:4000], "traceback": traceback,
                                                                    "retryable": retryable, "blocked": blocked}).json()

    def report_error(self, message: str, traceback: str | None = None, context: dict | None = None) -> None:
        try:
            self._request("POST", "/errors", json={"message": message[:4000], "traceback": traceback,
                                                   "context": context or {}})
        except Exception:  # noqa: BLE001 - error reporting must never crash the worker
            log.exception("could not report error")
