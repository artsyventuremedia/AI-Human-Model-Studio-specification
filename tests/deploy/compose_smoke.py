"""Smoke test of a running Docker Compose deployment through NGINX (HTTPS).

    python tests/deploy/compose_smoke.py https://localhost ADMIN_EMAIL ADMIN_PASSWORD
"""
import io
import json
import sys
import time
import uuid

import httpx
from PIL import Image

BASE, ADMIN, ADMIN_PW = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
API = f"{BASE}/api/v1"
results, ok = [], True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    results.append({"check": name, "pass": bool(cond), "info": str(info)[:300]})
    print(("PASS " if cond else "FAIL ") + name + (f"  ({info})" if info else ""), flush=True)


def png(color=(200, 120, 90)):
    b = io.BytesIO()
    Image.new("RGB", (96, 128), color).save(b, "PNG")
    return b.getvalue()


EICAR = rb"X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"

with httpx.Client(verify=False, timeout=120) as c:  # self-signed certificate in this test deployment
    r = c.get(f"{BASE}/")
    check("web served via nginx (HTTPS)", r.status_code == 200 and "<html" in r.text.lower(), r.status_code)
    check("security headers (HSTS)", "strict-transport-security" in r.headers, r.headers.get("strict-transport-security"))
    check("HTTP redirects to HTTPS", c.get(BASE.replace("https", "http") + "/", follow_redirects=False).status_code in (301, 308))
    check("API health via nginx", c.get(f"{API}/health").json().get("status") == "ok")
    r = c.post(f"{API}/auth/login", json={"email": ADMIN, "password": ADMIN_PW})
    check("bootstrap admin login", r.status_code == 200, r.status_code)
    ah = {"Authorization": f"Bearer {r.json()['access_token']}"}
    email = f"deploy-{uuid.uuid4().hex[:6]}@example.com"
    r = c.post(f"{API}/auth/register", json={"email": email, "password": "DeployPassw0rd", "accept_terms": True})
    check("user registration", r.status_code == 201, r.status_code)
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    check("categories seeded", len(c.get(f"{API}/categories", headers=h).json()) == 6)
    models = c.get(f"{API}/admin/ai-models", headers=ah).json()
    check("model registry seeded from models.yaml", len(models) >= 17 and not any(m["task"] == "video" for m in models), len(models))

    r = c.post(f"{API}/assets/uploads/image", headers=h, files={"file": ("a.png", png(), "image/png")}, data={"purpose": "edit"})
    check("clean upload passes ClamAV + stored in S3 object storage", r.status_code == 201, r.status_code)
    if r.status_code == 201:
        f = c.get(BASE + r.json()["url"])
        check("signed file URL served back from object storage", f.status_code == 200 and f.content[:4] == b"\x89PNG", f.status_code)
    # EICAR must be the start of the file (EICAR spec); scanning runs on raw bytes before image parsing.
    r = c.post(f"{API}/assets/uploads/image", headers=h, files={"file": ("e.png", EICAR, "image/png")}, data={"purpose": "edit"})
    check("EICAR test file rejected by real ClamAV", r.status_code == 422 and "malware" in r.text.lower(), r.text[:120])
    r = c.post(f"{API}/products", headers=h, data={"name": "Deploy shirt", "category": "top"},
               files={"file": ("p.png", png((20, 80, 200)), "image/png")})
    check("product upload + colour profile", r.status_code == 201 and r.json()["color_profile"]["dominant"], r.status_code)
    cats = c.get(f"{API}/categories", headers=h).json()
    r = c.post(f"{API}/generation/generate", headers=h, json={"gender": "female", "category_id": cats[0]["id"]})
    check("generation job queued with honest no-GPU message", r.status_code == 202 and "no image worker" in r.json()["message"], r.json().get("message", "")[:90])
    r = c.post(f"{API}/admin/backups", headers=ah, json={"kind": "database"})
    check("backup requested", r.status_code == 202)
    status = None
    for _ in range(30):
        time.sleep(4)
        b = next((x for x in c.get(f"{API}/admin/backups", headers=ah).json() if x["id"] == r.json()["id"]), None)
        status = b and b["status"]
        if status in ("completed", "failed"):
            break
    check("encrypted pg_dump backup completed via Celery into object storage", status == "completed", b)
    m = c.get(f"{BASE}/api/v1/metrics")
    check("metrics not publicly exposed via nginx", m.status_code in (403, 404), m.status_code)

print(json.dumps({"ok": ok, "passed": sum(r["pass"] for r in results), "total": len(results)}))
open("tests/deploy/compose_smoke_results.json", "w").write(json.dumps({"ok": ok, "results": results}, indent=2))
sys.exit(0 if ok else 1)
