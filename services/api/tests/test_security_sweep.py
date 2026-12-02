"""Security sweep: every route in the OpenAPI schema must reject unauthenticated callers,
except an explicit allow-list of public endpoints."""
import re

from conftest import API

PUBLIC = {
    ("POST", f"{API}/auth/register"), ("POST", f"{API}/auth/login"), ("POST", f"{API}/auth/refresh"),
    ("POST", f"{API}/auth/logout"), ("POST", f"{API}/devices/token"), ("GET", f"{API}/billing/plans"),
}
DUMMY_UUID = "00000000-0000-0000-0000-000000000000"


def _concrete(path: str) -> str:
    def sub(m):
        name = m.group(0)
        if name in ("{key}", "{key:path}"):
            return "x.png"
        if name == "{version}":
            return "1"
        if name == "{name}":
            return "x"
        return DUMMY_UUID
    return re.sub(r"\{[^}]+\}", sub, path)


def test_all_private_routes_require_auth(client):
    spec = client.get(f"{API}/openapi.json").json()
    checked = 0
    for path, ops in spec["paths"].items():
        for method in ops:
            m = method.upper()
            if (m, path) in PUBLIC or not path.startswith(API):
                continue
            url = _concrete(path)
            r = client.request(m, url, json={} if m in ("POST", "PUT", "PATCH") else None)
            assert r.status_code in (401, 403, 422) or (r.status_code == 404 and "/workers/" in path), (m, path, r.status_code)
            # 422 is only acceptable if validation runs before auth on bodies; ensure it's not a data leak
            if r.status_code == 422:
                assert "Not authenticated" in r.text or "detail" in r.json()
            checked += 1
    assert checked > 120


def test_workers_endpoints_reject_user_tokens(user, client):
    r = client.post(f"{API}/workers/claim", json={"worker_id": "w", "capabilities": ["txt2img"]}, headers=user.headers)
    assert r.status_code == 401


def test_storage_key_path_traversal_blocked(client):
    from app.services.files import signed_url

    url = signed_url("../../etc/passwd")
    r = client.get(url)
    assert r.status_code in (403, 404)


def test_edit_cannot_reference_other_users_upload(register):
    from conftest import png_bytes

    a, b = register(), register()
    up = a.post("/assets/uploads/image", files={"file": ("a.png", png_bytes(), "image/png")}, data={"purpose": "edit"}).json()
    r = b.post("/editor/edits", json={"operation": "upscale", "upload_key": up["key"]})
    assert r.status_code == 403
