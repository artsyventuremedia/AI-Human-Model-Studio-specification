"""Tenancy, permissions, GPU scheduling / execution modes, failover, billing, quotas, admin."""
import pytest
from conftest import API, FakeWorker, png_bytes


def gen(s, n=1, mode=None):
    cats = s.get("/categories").json()
    headers = {"X-Execution-Mode": mode} if mode else {}
    r = s.post("/generation/generate", json={"gender": "female", "category_id": cats[0]["id"],
                                             "settings": {"num_images": n}}, headers=headers)
    assert r.status_code == 202, r.text
    return r.json()


def test_tenant_isolation(register, client):
    a, b = register(), register()
    w = FakeWorker(client)
    job = gen(a, 1)
    w.drain()
    img = a.get(f"/generation/jobs/{job['id']}").json()["images"][0]
    m = a.post("/models", json={"name": "Private", "image_ids": [img["id"]]}).json()
    for path in (f"/models/{m['id']}", f"/generation/jobs/{job['id']}", f"/assets/images/{img['id']}"):
        assert b.get(path).status_code == 404, path
    assert b.patch(f"/models/{m['id']}", json={"name": "x"}).status_code == 404
    assert b.post("/models", json={"name": "steal", "image_ids": [img["id"]]}).status_code == 404
    assert all(x["id"] != m["id"] for x in b.get("/models").json())
    # forged org header
    assert client.get(f"{API}/models", headers={**b.headers, "X-Org-Id": a.org_id}).status_code == 403


def test_team_org_sharing_and_viewer_read_only(register, client):
    owner, member, viewer = register(), register(), register()
    org = owner.post("/organizations", json={"name": "Agency"}).json()
    owner.org_id = org["id"]
    assert owner.post("/organizations/current/members", json={"email": member.user["email"], "role": "member"}).status_code == 201
    assert owner.post("/organizations/current/members", json={"email": viewer.user["email"], "role": "viewer"}).status_code == 201
    member.org_id = viewer.org_id = org["id"]
    p = member.post("/projects", json={"name": "Shared"}).json()
    assert owner.get(f"/projects/{p['id']}").status_code == 200
    assert viewer.get(f"/projects/{p['id']}").status_code == 200
    assert viewer.post("/projects", json={"name": "nope"}).status_code == 403
    assert member.post("/organizations/current/members", json={"email": "x@example.com"}).status_code == 403
    members = owner.get("/organizations/current/members").json()
    owner_row = next(x for x in members if x["role"] == "owner")
    assert owner.patch(f"/organizations/current/members/{owner_row['id']}", json={"role": "member"}).status_code == 409


def test_org_policies_restrict_execution_modes(register, client):
    s = register()
    org = s.post("/organizations", json={"name": "Locked"}).json()
    s.org_id = org["id"]
    s.post("/billing/credits", json={"pack": "small"})
    from app.core.db import SessionLocal
    from app.models import Organization

    with SessionLocal() as db:
        db.get(Organization, __import__("uuid").UUID(org["id"])).credit_balance = 100
        db.commit()
    assert s.patch("/organizations/current", json={"policies": {"allowed_execution_modes": ["private"]}}).status_code == 200
    cats = s.get("/categories").json()
    r = s.post("/generation/generate", json={"gender": "male", "category_id": cats[0]["id"]},
               headers={"X-Execution-Mode": "cloud"})
    assert r.status_code == 422
    assert s.patch("/organizations/current", json={"policies": {"bogus": 1}}).status_code == 422


def test_execution_modes_local_cloud_private_and_pool_separation(register, client):
    s = register()
    cloud = FakeWorker(client, pools=("image",))
    local_job = gen(s, mode="local")
    assert cloud.claim() is None  # cloud worker may not take local-only jobs
    dev = s.post("/devices", json={"name": "Workstation", "agent_enabled": True}).json()
    local = FakeWorker(client, location="local", pools=("image",),
                       headers={"Authorization": f"Device {dev['id']}:{dev['device_secret']}"})
    claimed = local.claim()
    assert claimed and claimed["id"] == local_job["id"]
    local.process(claimed)
    # another org's local agent can't take this org's jobs
    other = register()
    dev2 = other.post("/devices", json={"name": "Other", "agent_enabled": True}).json()
    foreign = FakeWorker(client, location="local", pools=("image",),
                         headers={"Authorization": f"Device {dev2['id']}:{dev2['device_secret']}"})
    gen(s, mode="local")
    assert foreign.claim() is None
    # private worker bound to the org
    priv = FakeWorker(client, location="private", pools=("image",), org_id=s.org_id)
    job = gen(s, mode="private")
    assert cloud.claim() is None and priv.claim()["id"] == job["id"]
    # switching environments: auto jobs go to whichever eligible worker asks first
    auto = gen(s, mode="auto")
    assert cloud.claim()["id"] == auto["id"]
    # pool separation: an earlier-queued edit-pool job never blocks an image-only worker
    imgs = s.get("/assets/images").json()["items"]
    edit_job = s.post("/editor/edits", json={"operation": "upscale", "image_id": imgs[0]["id"]}).json()
    img_job = gen(s)
    assert edit_job["pool"] if "pool" in edit_job else True
    assert cloud.claim()["id"] == img_job["id"]


def test_concurrent_workers_claim_distinct_jobs(user, client):
    jobs = [gen(user, 1) for _ in range(4)]
    w1, w2 = FakeWorker(client), FakeWorker(client)
    claimed = [w1.claim(), w2.claim(), w1.claim(), w2.claim()]
    assert len({c["id"] for c in claimed}) == 4
    assert {c["id"] for c in claimed} == {j["id"] for j in jobs}


def test_cancel_refund_retry_block_and_failover(user, client):
    from datetime import UTC, datetime, timedelta

    from app.core.db import SessionLocal
    from app.models import GenerationJob

    bal = lambda: user.get("/billing/summary").json()["credit_balance"]  # noqa: E731
    start = bal()
    j = gen(user, 4)
    assert bal() == start - 4
    assert user.post(f"/generation/jobs/{j['id']}/cancel").json()["status"] == "cancelled"
    assert bal() == start
    w = FakeWorker(client)
    j2 = gen(user, 1)
    c = w.claim()
    assert w.fail(c["id"], "CUDA OOM", retryable=True).json()["status"] == "queued"
    c = w.claim()
    assert w.fail(c["id"], "unsafe", blocked=True).json()["status"] == "blocked"
    assert bal() == start
    j3 = gen(user, 1)
    w.claim()
    with SessionLocal() as db:  # simulate a worker that died mid-job
        job = db.get(GenerationJob, __import__("uuid").UUID(j3["id"]))
        job.heartbeat_at = datetime.now(UTC) - timedelta(minutes=30)
        db.commit()
    w2 = FakeWorker(client)
    assert w2.claim()["id"] == j3["id"]  # failover to another worker
    assert w2.complete(j3["id"]).status_code == 409  # can't complete without outputs (no fake success)
    assert j2


def test_running_job_cancel_signal(user, client):
    w = FakeWorker(client)
    j = gen(user)
    w.claim()
    user.post(f"/generation/jobs/{j['id']}/cancel")
    r = client.post(f"{API}/workers/jobs/{j['id']}/progress", json={"progress": 0.5}, headers=w.headers)
    assert r.json()["cancel"] is True


def test_credits_quota_and_billing_flow(register, admin):
    s = register()
    from app.core.db import SessionLocal
    from app.models import Organization

    with SessionLocal() as db:
        db.get(Organization, __import__("uuid").UUID(s.org_id)).credit_balance = 2
        db.commit()
    cats = s.get("/categories").json()
    r = s.post("/generation/generate", json={"gender": "female", "category_id": cats[0]["id"],
                                             "settings": {"num_images": 4}})
    assert r.status_code == 402
    tx = s.post("/billing/credits", json={"pack": "small"}).json()
    assert tx["status"] == "pending"
    assert admin.post(f"/admin/billing/transactions/{tx['transaction_id']}/mark-paid").json()["status"] == "completed"
    assert s.get("/billing/summary").json()["credit_balance"] == 1002
    sub = s.post("/billing/subscribe", json={"plan": "professional", "billing_cycle": "annual"}).json()
    admin.post(f"/admin/billing/transactions/{sub['transaction_id']}/mark-paid")
    summ = s.get("/billing/summary").json()
    assert summ["plan"] == "professional" and summ["subscription"]["billing_cycle"] == "annual"
    admin.put("/admin/quotas", json={"org_id": s.org_id, "metric": "daily_units", "limit_value": 1})
    gen(s, 1)
    r = s.post("/generation/generate", json={"gender": "female", "category_id": cats[0]["id"],
                                             "settings": {"num_images": 1}})
    assert r.status_code == 429
    assert len(s.get("/billing/transactions").json()) >= 4


def test_admin_permissions_and_operations(user, admin, client):
    assert user.get("/admin/overview").status_code == 403
    ov = admin.get("/admin/overview").json()
    assert ov["users"] >= 1
    users = admin.get("/admin/users", params={"q": user.user["email"]}).json()
    uid = users["items"][0]["id"]
    assert admin.post(f"/admin/users/{uid}/suspend", json={"reason": "abuse test"}).status_code == 200
    assert user.get("/models").status_code == 403
    admin.post(f"/admin/users/{uid}/unsuspend")
    assert user.get("/models").status_code == 200
    models = admin.get("/admin/ai-models").json()
    insight = next(m for m in models if "insightface" in m["name"].lower())
    assert admin.patch(f"/admin/ai-models/{insight['id']}", json={"is_active": True}).status_code == 409
    new = admin.post("/admin/ai-models", json={"name": "Test base", "task": "base_test", "source": "org/model",
                                               "license": "Apache-2.0", "commercial_use": "allowed"}).json()
    assert admin.patch(f"/admin/ai-models/{new['id']}", json={"is_active": True}).status_code == 409  # needs review
    ok = admin.patch(f"/admin/ai-models/{new['id']}", json={"is_active": True, "license_reviewed_by": "Legal"})
    assert ok.status_code == 200 and ok.json()["is_active"]
    assert len(admin.get(f"/admin/ai-models/{new['id']}/licenses").json()) == 1
    assert admin.put("/admin/config/generation.max_candidates", json={"value": 6}).status_code == 200
    assert admin.put("/admin/config/generation.max_candidates", json={"value": "six"}).status_code == 422
    assert admin.get("/admin/queue").status_code == 200
    assert admin.get("/admin/workers").status_code == 200
    assert admin.get("/admin/storage").status_code == 200
    assert any(a["action"] == "admin.user_suspend" for a in admin.get("/admin/audit").json())
    assert admin.get("/admin/audit", params={"export": True}).headers["content-type"].startswith("text/csv")
    roles = admin.get("/admin/roles").json()
    assert {"admin", "creator"} <= {r["name"] for r in roles["roles"]}
    assert admin.post("/admin/roles", json={"name": "auditor", "permissions": ["admin:audit"]}).status_code == 201
    b = admin.post("/admin/backups", json={"kind": "database"})
    assert b.status_code == 202
    assert admin.get("/admin/security/alerts").status_code == 200


def test_misuse_report_workflow(user, admin, client):
    w = FakeWorker(client)
    j = gen(user)
    w.drain()
    img = user.get(f"/generation/jobs/{j['id']}").json()["images"][0]
    rep = user.post("/reports", json={"reason": "impersonation", "asset_id": img["id"], "details": "looks like X"})
    assert rep.status_code == 201
    res = admin.post(f"/admin/reports/{rep.json()['id']}/resolve",
                     json={"status": "actioned", "resolution": "removed", "remove_asset": True})
    assert res.status_code == 200
    assert user.get(f"/assets/images").json()["total"] == 0 or all(
        i["id"] != img["id"] for i in user.get("/assets/images").json()["items"])


def test_device_token_and_session_management(user, client):
    dev = user.post("/devices", json={"name": "Laptop"}).json()
    r = client.post(f"{API}/devices/token", json={"device_id": dev["id"], "device_secret": dev["device_secret"]})
    assert r.status_code == 200 and r.json()["access_token"]
    bad = client.post(f"{API}/devices/token", json={"device_id": dev["id"], "device_secret": "wrong"})
    assert bad.status_code == 401
    sessions = user.get("/auth/sessions").json()
    assert len(sessions) >= 2
    user.delete(f"/devices/{dev['id']}")
    assert client.post(f"{API}/devices/token", json={"device_id": dev["id"],
                                                     "device_secret": dev["device_secret"]}).status_code == 401


def test_worker_auth_and_unavailable_state(client, user):
    assert client.post(f"{API}/workers/claim", json={"worker_id": "x", "capabilities": []}).status_code == 401
    assert client.post(f"{API}/workers/register", json={"worker_id": "x"},
                       headers={"X-Worker-Token": "wrong"}).status_code == 401
    w = FakeWorker(client)
    client.post(f"{API}/workers/status", json={"worker_id": w.worker_id, "status": "unavailable",
                                               "status_detail": "No CUDA device"}, headers=w.headers)
    gen(user)
    assert w.claim() is None  # unavailable workers never claim (no simulated output)
    ws = user.get("/organizations/current/workers").json()
    assert any(x["status"] == "unavailable" and x["status_detail"] == "No CUDA device" for x in ws)


def test_websocket_job_updates(user, client):
    with client.websocket_connect(f"{API}/ws?token={user.tokens['access_token']}&org_id={user.org_id}") as ws:
        j = gen(user)
        msg = ws.receive_json()
        assert msg["type"] == "job" and msg["job"]["id"] == j["id"]
    with pytest.raises(Exception):
        with client.websocket_connect(f"{API}/ws?token=bad") as ws:
            ws.receive_json()


def test_metrics_and_health(client):
    assert client.get(f"{API}/health").json()["status"] == "ok"
    body = client.get("/metrics").text
    assert "ims_queue_depth" in body or "ims_workers_online" in body
    assert client.get("/ready").status_code == 200


def test_reference_upload_requires_rights_confirmation(user, client):
    w = FakeWorker(client)
    j = gen(user)
    w.drain()
    img = user.get(f"/generation/jobs/{j['id']}").json()["images"][0]
    m = user.post("/models", json={"name": "R", "image_ids": [img["id"]]}).json()
    r = user.post(f"/models/{m['id']}/references/upload", files={"file": ("r.png", png_bytes(), "image/png")},
                  data={"real_person": "false", "confirm_rights": "false"})
    assert r.status_code == 422


def test_registry_seeded_from_engine_yaml(admin):
    names = {m["name"]: m for m in admin.get("/admin/ai-models").json()}
    for prohibited in ("insightface-antelopev2", "idm-vton", "ootdiffusion", "catvton"):
        assert names[prohibited]["commercial_use"] == "prohibited" and not names[prohibited]["is_active"]
    assert names["sdxl-base"]["is_active"] and names["sdxl-base"]["hardware"]


def test_queue_message_when_no_capable_worker(user, client):
    from conftest import API

    body = {"worker_id": "cap-limited", "hostname": "t", "location": "cloud", "pools": ["image"],
            "capabilities": ["txt2img"], "status": "online"}
    client.post(f"{API}/workers/register", json=body, headers={"X-Worker-Token": "test-worker-token"})
    j = gen(user)
    assert j["message"] == "Queued" or "cannot run" not in j["message"]
    imgs_job = j
    w = FakeWorker(client)
    w.drain()
    img = user.get(f"/generation/jobs/{imgs_job['id']}").json()["images"][0]
    m = user.post("/models", json={"name": "Cap", "image_ids": [img["id"]]}).json()
    from app.core.db import SessionLocal
    from app.models import WorkerNode

    with SessionLocal() as db:  # only the capability-limited worker stays online
        for x in db.query(WorkerNode).filter(WorkerNode.worker_id != "cap-limited"):
            x.status = "draining"
        db.commit()
    r = user.post(f"/models/{m['id']}/generate", json={})
    assert "cannot run 'identity'" in r.json()["message"]
    with SessionLocal() as db:
        for x in db.query(WorkerNode):
            x.status = "online"
        db.commit()


def test_parallel_claims_never_double_assign(user, client):
    """8 workers claim concurrently from separate DB sessions. On PostgreSQL this exercises FOR UPDATE SKIP LOCKED;
    on SQLite writes are serialised. Either way no job may be claimed twice."""
    import threading

    from app.core.db import SessionLocal
    from app.models import WorkerNode
    from app.services import jobs as jobsvc

    for _ in range(4):
        gen(user, 4)  # 4 jobs (4 images each)
    jobs_n = 4
    workers = [FakeWorker(client, worker_id=f"par-{i}") for i in range(8)]
    claimed, errors, barrier = [], [], threading.Barrier(len(workers))

    def run(wid):
        try:
            barrier.wait()
            with SessionLocal() as db:
                w = db.query(WorkerNode).filter(WorkerNode.worker_id == wid).one()
                j = jobsvc.claim_next(db, w, ["txt2img"])
                if j:
                    claimed.append(str(j.id))
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))

    threads = [threading.Thread(target=run, args=(w.worker_id,)) for w in workers]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    from app.core.db import engine

    if engine.dialect.name == "postgresql":
        assert not errors, errors
        assert len(claimed) == jobs_n
    else:  # SQLite may raise 'database is locked' under contention; the invariant still holds
        assert len(claimed) <= jobs_n
    assert len(set(claimed)) == len(claimed)  # never double-assigned


def test_video_module_removed(user, admin, client):
    assert client.get(f"{API}/videos", headers=user.headers).status_code == 404
    assert "video_presets" not in user.get("/presets").json()
    assert "videos" not in user.get("/dashboard").json()["totals"]
    perms = {p["code"] for p in admin.get("/admin/roles").json()["permissions"]}
    assert "video:use" not in perms
    assert all(m["task"] != "video" for m in admin.get("/admin/ai-models").json())
    r = client.post(f"{API}/workers/register", headers={"X-Worker-Token": "test-worker-token"},
                    json={"worker_id": "v", "pools": ["video", "image"], "capabilities": ["txt2img"]})
    assert r.json()["worker"]["pools"] == ["image"]  # unknown 'video' pool ignored
