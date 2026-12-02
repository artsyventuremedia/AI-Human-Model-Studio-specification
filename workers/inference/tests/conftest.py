"""Test fixtures. The FakeEngine here exists ONLY for tests - production code never fabricates images."""
import io
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "ai-engine"))
sys.path.insert(0, str(ROOT / "workers" / "inference"))

from ims_ai.common import Output  # noqa: E402


class FakeSafety:
    def __init__(self, blocked_indexes=()):
        self.blocked, self.calls = set(blocked_indexes), 0

    def check(self, img, threshold):
        i = self.calls
        self.calls += 1
        return (0.99, True) if i in self.blocked else (0.01, False)


class FakeGenerator:
    def __init__(self):
        self.calls = []

    def txt2img(self, prompt, negative="", *, width, height, n=1, seed=None, progress=None, **kw):
        self.calls.append(("txt2img", prompt, width, height, n, seed))
        outs = []
        for i in range(n):
            if progress and progress((i + 1) / n, f"img {i}"):
                from ims_ai.errors import Cancelled

                raise Cancelled("cancelled")
            outs.append(Output(Image.new("RGB", (width, height), (10 * i, 20, 30)), (seed or 0) + i))
        return outs


class FakeRuntime:
    def loaded(self):
        return []


class FakeEngine:
    def __init__(self, blocked_indexes=(), status=("online", "ok", ["txt2img"])):
        self.generator = FakeGenerator()
        self.safety = FakeSafety(blocked_indexes)
        self.rt = FakeRuntime()
        self._status = status

    def status(self, pools):
        return self._status


class FakeClient:
    def __init__(self, cancel_after=None):
        self.uploads, self.progress_calls, self.completed, self.failed = [], [], [], []
        self.files = {}
        self.cancel_after = cancel_after
        self.claims = 0

    def download(self, key):
        buf = io.BytesIO()
        self.files.get(key, Image.new("RGB", (64, 64))).save(buf, "PNG")
        return buf.getvalue()

    def progress(self, job_id, p, msg=""):
        self.progress_calls.append(p)
        return self.cancel_after is not None and len(self.progress_calls) > self.cancel_after

    def upload(self, job_id, data, filename, content_type, meta):
        self.uploads.append({"data": data, "meta": meta, "content_type": content_type})
        return {"storage_key": f"k/{filename}"}

    def complete(self, job_id, result, gpu_seconds):
        self.completed.append((job_id, result))
        return {}

    def fail(self, job_id, error, traceback=None, retryable=False, blocked=False):
        self.failed.append({"error": error, "retryable": retryable, "blocked": blocked})
        return {}

    def report_error(self, *a, **k):
        pass

    def claim(self, worker_id, caps):
        self.claims += 1
        return None

    def register(self, payload):
        self.registered = payload
        return {}

    def heartbeat(self, payload):
        return {"cancel_job_ids": []}


def make_job(job_type="txt2img", **params):
    base = {"prompt": "a portrait", "negative_prompt": "", "width": 64, "height": 96, "steps": 4,
            "guidance_scale": 5.0, "seed": 100, "num_images": 2, "strength": None, "attributes": {}, "inputs": {},
            "extra": {}}
    base.update(params)
    return {"id": "job-1", "job_type": job_type, "pool": "image", "quality_mode": "balanced", "params": base,
            "config": {"nsfw_threshold": 0.6}}


@pytest.fixture
def fake_engine():
    return FakeEngine()


@pytest.fixture
def fake_client():
    return FakeClient()
