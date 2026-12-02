"""Test harness: SQLite DB created through the real Alembic migrations, local storage in a temp dir.

The `FakeWorker` here speaks the real worker protocol but uploads synthetic PNG bytes. It exists ONLY to test
API orchestration (queueing, scheduling, tenancy, billing, linking). It is never used outside tests.
"""
import io
import json
import os
import pathlib
import sys
import tempfile
import uuid

_tmp = tempfile.mkdtemp(prefix="ims-test-")
os.environ.update({
    "IMS_ENVIRONMENT": "test",
    # IMS_TEST_DATABASE_URL lets the same suite run against PostgreSQL (see tests/run_postgres.py)
    "IMS_DATABASE_URL": os.environ.get("IMS_TEST_DATABASE_URL")
    or f"sqlite:///{pathlib.Path(_tmp, 'test.db').as_posix()}",
    "IMS_STORAGE_LOCAL_PATH": str(pathlib.Path(_tmp, "storage")),
    "IMS_WORKER_TOKEN": "test-worker-token",
    "IMS_SECRET_KEY": "test-secret-key-0123456789abcdef",
    "IMS_BOOTSTRAP_ADMIN_EMAIL": "admin@example.com",
    "IMS_BOOTSTRAP_ADMIN_PASSWORD": "AdminPassw0rd!",
    "IMS_REDIS_URL": "",
})
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

API = "/api/v1"
WORKER_HEADERS = {"X-Worker-Token": "test-worker-token"}
ALL_TYPES = ["txt2img", "img2img", "identity", "photoshoot", "tryon", "inpaint", "outpaint", "remove_background",
             "replace_background", "remove_object", "face_refine", "restore", "upscale", "relight", "variation",
             "color_variation", "product_cutout", "lora_training"]


@pytest.fixture(scope="session", autouse=True)
def database():
    root = pathlib.Path(__file__).resolve().parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    command.upgrade(cfg, "head")
    from app.core.db import SessionLocal
    from app.services.seed import seed

    with SessionLocal() as db:
        seed(db)
    yield


@pytest.fixture(autouse=True)
def _isolate_queue():
    """Each test starts with an empty queue so FakeWorkers only see that test's jobs."""
    from app.core.db import SessionLocal
    from app.models import GenerationJob, JobStatus

    with SessionLocal() as db:
        for j in db.query(GenerationJob).filter(GenerationJob.status.in_([JobStatus.queued, JobStatus.running])):
            j.status = JobStatus.cancelled
        db.commit()
    yield


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    from app.core.ratelimit import memory_counter

    memory_counter.reset()
    yield


@pytest.fixture(scope="session")
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


def png_bytes(w=64, h=80, color=(180, 120, 100), mode="RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, (w, h), color if mode == "RGB" else (*color, 255)).save(buf, "PNG")
    return buf.getvalue()


class Session:
    def __init__(self, client, tokens):
        self.client = client
        self.tokens = tokens
        self.user = tokens["user"]
        self.org_id = tokens["user"]["organizations"][0]["id"]
        self.extra_headers: dict = {}

    @property
    def headers(self):
        return {"Authorization": f"Bearer {self.tokens['access_token']}", "X-Org-Id": self.org_id, **self.extra_headers}

    def get(self, path, **kw):
        return self.client.get(API + path, headers={**self.headers, **kw.pop("headers", {})}, **kw)

    def post(self, path, **kw):
        return self.client.post(API + path, headers={**self.headers, **kw.pop("headers", {})}, **kw)

    def patch(self, path, **kw):
        return self.client.patch(API + path, headers={**self.headers, **kw.pop("headers", {})}, **kw)

    def put(self, path, **kw):
        return self.client.put(API + path, headers={**self.headers, **kw.pop("headers", {})}, **kw)

    def delete(self, path, **kw):
        return self.client.delete(API + path, headers={**self.headers, **kw.pop("headers", {})}, **kw)


@pytest.fixture
def register(client):
    def _register(email=None, password="Passw0rdSecure", full_name="Test User") -> Session:
        email = email or f"user-{uuid.uuid4().hex[:10]}@example.com"
        r = client.post(f"{API}/auth/register", json={"email": email, "password": password, "full_name": full_name,
                                                       "accept_terms": True})
        assert r.status_code == 201, r.text
        return Session(client, r.json())

    return _register


@pytest.fixture
def user(register) -> Session:
    return register()


@pytest.fixture
def admin(client) -> Session:
    r = client.post(f"{API}/auth/login", json={"email": "admin@example.com", "password": "AdminPassw0rd!"})
    assert r.status_code == 200, r.text
    return Session(client, r.json())


class FakeWorker:
    """Test double speaking the worker protocol (see docs/api/worker-protocol.md)."""

    def __init__(self, client, worker_id=None, location="cloud", pools=("image", "edit", "cpu", "training"),
                 headers=None, org_id=None):
        self.client = client
        self.worker_id = worker_id or f"test-{location}-{uuid.uuid4().hex[:6]}"
        self.headers = headers or WORKER_HEADERS
        body = {"worker_id": self.worker_id, "hostname": "pytest", "location": location, "pools": list(pools),
                "capabilities": ALL_TYPES, "gpus": [{"name": "TestGPU", "mem_total": 24000}], "status": "online"}
        if org_id:
            body["org_id"] = org_id
        r = client.post(f"{API}/workers/register", json=body, headers=self.headers)
        assert r.status_code == 200, r.text

    def claim(self, capabilities=None):
        r = self.client.post(f"{API}/workers/claim", json={"worker_id": self.worker_id,
                                                           "capabilities": capabilities or ALL_TYPES},
                             headers=self.headers)
        assert r.status_code in (200, 204), r.text
        return r.json() if r.status_code == 200 else None

    def upload(self, job_id, data, meta):
        return self.client.post(f"{API}/workers/jobs/{job_id}/results", headers=self.headers,
                                files={"file": ("out.bin", data, "application/octet-stream")},
                                data={"meta": json.dumps(meta)})

    def complete(self, job_id, result=None):
        return self.client.post(f"{API}/workers/jobs/{job_id}/complete", json={"result": result or {}, "gpu_seconds": 1.5},
                                headers=self.headers)

    def fail(self, job_id, error="boom", retryable=False, blocked=False):
        return self.client.post(f"{API}/workers/jobs/{job_id}/fail",
                                json={"error": error, "retryable": retryable, "blocked": blocked}, headers=self.headers)

    def process(self, job=None, quality=None):
        """Claim (or take given) job and produce outputs appropriate to its type."""
        job = job or self.claim()
        assert job is not None, "expected a job to claim"
        jid, jt, p = job["id"], job["job_type"], job["params"]
        if jt == "lora_training":
            r = self.upload(jid, b"safetensors-bytes", {"kind": "lora"})
            assert r.status_code == 201, r.text
        else:
            n = max(1, len(p["extra"].get("colors", [])) or p["num_images"] or 1)
            for i in range(n):
                mode = "RGBA" if jt in ("product_cutout", "remove_background") else "RGB"
                r = self.upload(jid, png_bytes(mode=mode), {"kind": "image", "index": i, "seed": (p.get("seed") or 0) + i,
                                                            "quality": quality or {"nsfw_score": 0.01}})
                assert r.status_code == 201, r.text
        r = self.complete(jid)
        assert r.status_code == 200, r.text
        return r.json()

    def drain(self, quality=None, limit=200):
        done = []
        for _ in range(limit):
            job = self.claim()
            if job is None:
                break
            done.append(self.process(job, quality))
        return done
