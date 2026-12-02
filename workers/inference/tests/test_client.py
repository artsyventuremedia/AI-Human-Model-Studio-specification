import json

import httpx
import pytest

from ims_worker.client import ApiError, WorkerClient


def make(handler, **kw):
    return WorkerClient("http://api/api/v1/workers", worker_token="tok", transport=httpx.MockTransport(handler),
                        backoff=0, **kw)


def test_worker_token_header_and_register():
    seen = {}

    def handler(req):
        seen["token"] = req.headers.get("x-worker-token")
        seen["path"] = req.url.path
        return httpx.Response(200, json={"worker": {"id": "w"}})

    assert make(handler).register({"worker_id": "w1"}) == {"worker": {"id": "w"}}
    assert seen == {"token": "tok", "path": "/api/v1/workers/register"}


def test_device_auth_header():
    seen = {}

    def handler(req):
        seen["auth"] = req.headers.get("authorization")
        return httpx.Response(200, json={})

    c = WorkerClient("http://api/api/v1/workers", device_id="d1", device_secret="s3cret",
                     transport=httpx.MockTransport(handler))
    c.heartbeat({})
    assert seen["auth"] == "Device d1:s3cret"


def test_requires_credentials():
    with pytest.raises(ValueError):
        WorkerClient("http://api")


def test_claim_204_returns_none_and_job_is_returned():
    responses = iter([httpx.Response(204), httpx.Response(200, json={"id": "j1", "job_type": "txt2img"})])
    c = make(lambda req: next(responses))
    assert c.claim("w", ["txt2img"]) is None
    assert c.claim("w", ["txt2img"])["id"] == "j1"


def test_retries_transient_errors_then_succeeds():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503, json={"detail": "busy"})
        return httpx.Response(200, json={"cancel": True})

    assert make(handler).progress("j1", 0.5, "half") is True
    assert calls["n"] == 3


def test_retries_network_errors():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json={})

    make(handler).heartbeat({})
    assert calls["n"] == 2


def test_client_errors_are_not_retried():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(401, json={"detail": "Invalid worker token"})

    with pytest.raises(ApiError) as e:
        make(handler).claim("w", [])
    assert e.value.status == 401 and calls["n"] == 1


def test_upload_is_multipart_with_meta():
    seen = {}

    def handler(req):
        body = req.read()
        seen["ctype"] = req.headers["content-type"]
        seen["has_meta"] = b'name="meta"' in body and b'"kind": "image"' in body
        seen["has_file"] = b"PNGDATA" in body
        return httpx.Response(200, json={"storage_key": "x"})

    make(handler).upload("j1", b"PNGDATA", "a.png", "image/png", {"kind": "image", "index": 0})
    assert seen["ctype"].startswith("multipart/form-data") and seen["has_meta"] and seen["has_file"]


def test_progress_clamps_values():
    seen = {}

    def handler(req):
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"cancel": False})

    make(handler).progress("j", 1.7, "x")
    assert seen["progress"] == 1.0
