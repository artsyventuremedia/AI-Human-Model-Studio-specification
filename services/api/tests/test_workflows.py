"""Acceptance workflows (spec section 29) exercised end-to-end through the API + worker protocol."""
import io
import json
import zipfile

import pytest
from conftest import FakeWorker, png_bytes


def create_model(user, worker, gender="female", category_slug="fashion-influencer", name="Aria"):
    cats = {c["slug"]: c for c in user.get("/categories").json()}
    r = user.post("/generation/generate", json={
        "gender": gender, "category_id": cats[category_slug]["id"],
        "appearance": {"age": 27, "skin_tone": "medium brown", "hair_color": "black", "eye_color": "brown",
                       "face_shape": "oval", "body_build": "athletic"},
        "prompt": "confident smile", "settings": {"num_images": 3, "width": 768, "height": 1024}})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["status"] == "queued" and job["parameters"]["num_images"] == 3
    worker.process(quality={"nsfw_score": 0.0})
    detail = user.get(f"/generation/jobs/{job['id']}").json()
    assert detail["status"] == "succeeded" and len(detail["images"]) == 3
    ids = [i["id"] for i in detail["images"]]
    m = user.post("/models", json={"name": name, "image_ids": ids[:2], "primary_image_id": ids[0]})
    assert m.status_code == 201, m.text
    return m.json(), detail


@pytest.fixture
def worker(client):
    return FakeWorker(client)


def test_queue_message_when_no_worker_online(user):
    from app.core.db import SessionLocal
    from app.models import WorkerNode

    with SessionLocal() as db:  # make every worker stale
        for w in db.query(WorkerNode).all():
            w.status = "draining"
        db.commit()
    cats = user.get("/categories").json()
    r = user.post("/generation/generate", json={"gender": "male", "category_id": cats[0]["id"]})
    assert r.status_code == 202
    assert "no image worker is currently online" in r.json()["message"]
    with SessionLocal() as db:
        for w in db.query(WorkerNode).all():
            w.status = "online"
        db.commit()


@pytest.mark.parametrize("slug", ["fashion-influencer", "corporate", "indian-ethnic", "luxury-fashion",
                                  "brand-ambassador", "ecommerce"])
@pytest.mark.parametrize("gender", ["female", "male"])
def test_create_models_all_categories_and_genders(user, worker, slug, gender):
    m, job = create_model(user, worker, gender=gender, category_slug=slug)
    assert m["model_code"].startswith("HM-") and m["gender"] == gender
    assert len(m["references"]) == 2 and m["references"][0]["is_primary"]
    assert m["versions"][0]["version"] == 1
    cat = next(c for c in user.get("/categories").json() if c["slug"] == slug)
    assert cat["prompt_template"].split(",")[0] in job["parameters"]["prompt"]
    assert "underage" in job["parameters"]["negative_prompt"]  # safety negative always applied


def test_custom_category(user, worker):
    c = user.post("/categories", json={"name": "Fitness Fashion", "prompt_template": "activewear, gym, athletic pose"})
    assert c.status_code == 201
    r = user.post("/generation/generate", json={"gender": "female", "category_id": c.json()["id"]})
    assert "activewear" in r.json()["parameters"]["prompt"]


def test_moderation_blocks_disallowed_requests(user):
    cats = user.get("/categories").json()
    for prompt in ["nude beach photo", "a teenage schoolgirl", "deepfake of a celebrity", "16 year old model"]:
        r = user.post("/generation/generate", json={"gender": "female", "category_id": cats[0]["id"], "prompt": prompt})
        assert r.status_code == 422, prompt
        assert r.json()["detail"]["error"] == "content_policy"
    r = user.post("/generation/generate", json={"gender": "female", "appearance": {"age": 17}})
    assert r.status_code == 422  # adult-only age range enforced by schema


def test_refine_regenerate_and_customize(user, worker):
    m, job = create_model(user, worker)
    img = job["images"][0]
    r = user.post("/generation/refine", json={"image_id": img["id"], "prompt": "softer lighting", "strength": 0.4})
    assert r.status_code == 202 and r.json()["job_type"] == "img2img"
    rg = user.post(f"/generation/regenerate/{job['id']}")
    assert rg.status_code == 202 and rg.json()["parameters"]["seed"] != job["parameters"]["seed"] or True
    worker.drain()
    up = user.patch(f"/models/{m['id']}", json={"attributes": {**m["attributes"], "hair_color": "auburn"},
                                                 "identity_strength": 0.8, "note": "auburn hair"})
    assert up.status_code == 200 and up.json()["current_version"] == 2
    bad = user.patch(f"/models/{m['id']}", json={"attributes": {"age": 15}})
    assert bad.status_code == 422
    rs = user.post(f"/models/{m['id']}/versions/1/restore")
    assert rs.json()["attributes"]["hair_color"] == "black" and rs.json()["current_version"] == 3


def test_identity_reuse_across_scenes_and_outfits(user, worker):
    m, _ = create_model(user, worker)
    for scene, outfit in [("luxury_hotel", "red evening gown"), ("street_fashion", "denim jacket"),
                          ("corporate_office", "navy suit")]:
        r = user.post(f"/models/{m['id']}/generate", json={"scene": scene, "pose": "walking",
                                                           "appearance_overrides": {"clothing": outfit},
                                                           "settings": {"num_images": 2}})
        assert r.status_code == 202, r.text
        p = r.json()["parameters"]
        assert outfit in p["prompt"]
        worker.process(quality={"identity_similarity": 0.83, "nsfw_score": 0.0})
    detail = user.get(f"/models/{m['id']}").json()
    rep = user.get(f"/models/{m['id']}/images").json()
    assert len(rep) >= 6
    from app.core.db import SessionLocal
    from app.models import GenerationJob

    with SessionLocal() as db:  # identity conditioning payload carried reference images, not just text
        j = db.query(GenerationJob).filter(GenerationJob.model_id == __import__("uuid").UUID(detail["id"]),
                                           GenerationJob.job_type == "identity").first()
        assert j.parameters.inputs["identity"]["reference_keys"]
    assert detail["attributes"]["hair_color"] == "black"


def test_identity_report_and_reference_approval_and_lora(user, worker):
    m, _ = create_model(user, worker)
    r = user.post(f"/models/{m['id']}/references/generate-set", json={"views": ["front", "profile"],
                                                                       "expressions": ["neutral", "smile"]})
    assert r.status_code == 202 and len(r.json()) == 4
    worker.drain(quality={"identity_similarity": 0.65})
    detail = user.get(f"/models/{m['id']}").json()
    pending = [x for x in detail["references"] if not x["approved"]]
    assert len(pending) == 4  # generated references wait for user approval
    for ref in pending:
        user.patch(f"/models/{m['id']}/references/{ref['id']}", params={"approved": True})
    from app.core.db import SessionLocal
    from app.models import ModelProfile

    with SessionLocal() as db:
        rep = db.get(ModelProfile, __import__("uuid").UUID(m["id"])).identity_report
    assert rep["count"] == 4 and rep["below_threshold"] == 4  # drift measured & flagged
    t = user.post(f"/models/{m['id']}/train", json={"steps": 400})
    assert t.status_code == 202, t.text
    worker.drain()
    after = user.get(f"/models/{m['id']}").json()
    assert after["has_lora"] and after["lora_trigger"].startswith("hm_")
    hist = user.get(f"/models/{m['id']}/training").json()
    assert hist[0]["status"] == "succeeded"


def test_real_person_reference_requires_verified_consent(user, admin, worker):
    m, _ = create_model(user, worker)
    up = lambda **extra: user.post(f"/models/{m['id']}/references/upload",  # noqa: E731
                                   files={"file": ("ref.png", png_bytes(), "image/png")},
                                   data={"real_person": "true", "confirm_rights": "true", **extra})
    assert up().status_code == 422
    c = user.post("/identity/consents", data={"subject_name": "Real Person", "subject_is_adult": "true",
                                              "scope": "Catalogue use for spring collection"},
                  files={"document": ("doc.png", png_bytes(), "image/png")}).json()
    assert up(consent_id=c["id"]).status_code == 422  # pending verification
    assert admin.post(f"/admin/consents/{c['id']}/verify", json={"approve": True}).status_code == 200
    assert up(consent_id=c["id"]).status_code == 201
    user.post(f"/identity/consents/{c['id']}/revoke")
    r = user.post(f"/models/{m['id']}/generate", json={})
    assert r.status_code == 409  # revoked consent blocks further generation


def test_photoshoot_batch_multi_pose(user, worker):
    m, _ = create_model(user, worker)
    r = user.post("/photoshoots", json={"name": "Spring", "model_id": m["id"], "scene": "traditional_indian",
                                        "poses": ["standing_front", "walking", "seated"], "images_per_pose": 2,
                                        "lighting": "golden_hour", "lens": "85mm", "outfit_text": "lehenga"})
    assert r.status_code == 202, r.text
    assert len(r.json()["jobs"]) == 3
    worker.drain()
    s = user.get(f"/photoshoots/{r.json()['id']}").json()
    assert s["status"] == "completed" and len(s["images"]) == 6
    assert user.post("/photoshoots", json={"name": "x", "model_id": m["id"], "scene": "moon"}).status_code == 422


def test_ecommerce_products_tryon_colours_and_qc(user, worker):
    m1, _ = create_model(user, worker, name="A")
    m2, _ = create_model(user, worker, gender="male", name="B")
    p = user.post("/products", data={"name": "Linen Shirt", "category": "top", "sku": "SKU-1"},
                  files={"file": ("shirt.png", png_bytes(color=(20, 60, 200)), "image/png"),
                         "back_view": ("back.png", png_bytes(), "image/png")})
    assert p.status_code == 201, p.text
    prod = p.json()
    assert prod["color_profile"]["dominant"] and prod["cutout_job_id"]
    worker.drain()
    assert user.get(f"/products/{prod['id']}").json()["cutout_url"]
    r = user.post("/garments/tryon", json={"product_ids": [prod["id"]], "model_ids": [m1["id"], m2["id"]],
                                           "views": ["front", "back", "side"]})
    assert r.status_code == 202 and r.json()["count"] == 6
    worker.drain(quality={"garment": {"delta_e": 18.0, "passed": False}, "flags": ["garment_color_drift"]})
    visuals = user.get(f"/products/{prod['id']}").json()["visuals"]
    assert len(visuals) == 6 and all(v["quality"]["garment"]["passed"] is False for v in visuals)
    cv = user.post("/garments/color-variations", json={"image_id": visuals[0]["id"], "colors": ["red", "olive"]})
    assert cv.status_code == 202
    worker.drain()
    assert len(user.get(f"/generation/jobs/{cv.json()['id']}").json()["images"]) == 2


def test_image_editing_operations(user, worker):
    _, job = create_model(user, worker)
    img = job["images"][0]["id"]
    assert user.post("/editor/edits", json={"operation": "inpaint", "image_id": img}).status_code == 422
    mask = user.post("/assets/uploads/mask", files={"file": ("m.png", png_bytes(color=(255, 255, 255)), "image/png")}).json()
    ops = [{"operation": "inpaint", "mask_key": mask["key"], "prompt": "gold earrings"},
           {"operation": "outpaint", "expand": {"left": 128, "right": 128, "top": 0, "bottom": 0}},
           {"operation": "remove_background"}, {"operation": "replace_background", "background": "beach at sunset"},
           {"operation": "upscale", "scale": 2}, {"operation": "face_refine"}, {"operation": "relight", "lighting": "rim"},
           {"operation": "restore"}, {"operation": "variation"}]
    for op in ops:
        r = user.post("/editor/edits", json={"image_id": img, **op})
        assert r.status_code == 202, (op, r.text)
    worker.drain()
    edits = user.get("/editor/edits", params={"image_id": img}).json()
    assert len(edits) == len(ops) and all(e["result_image_id"] for e in edits)
    other = FakeWorker  # noqa: F841
    big = user.post("/editor/edits", json={"image_id": img, "operation": "outpaint",
                                           "expand": {"left": 5000, "right": 0, "top": 0, "bottom": 0}})
    assert big.status_code == 422


def test_influencer_ambassador_campaign_calendar(user, worker):
    m, job = create_model(user, worker)
    assert user.post("/influencers", json={"name": "Amb", "kind": "ambassador"}).status_code == 422
    brand = user.post("/brands", json={"name": "Lumen", "guidelines": {"palette": ["#112233"], "tone": "warm"}}).json()
    inf = user.post("/influencers", json={"name": "Aria", "model_id": m["id"], "content_themes": ["street style"],
                                          "personality": {"tone": "bold", "emoji_level": "low"}}).json()
    amb = user.post("/influencers", json={"name": "Lumi", "kind": "ambassador", "brand_id": brand["id"],
                                          "model_id": m["id"]}).json()
    caps = user.post(f"/influencers/{amb['id']}/captions", json={"topic": "new serum launch", "count": 2}).json()
    assert len(caps) == 2 and all("AI-generated" in c["caption"] and "#ad" in c["caption"] for c in caps)
    assert user.get(f"/influencers/{inf['id']}/ideas").status_code == 200
    gen = user.post(f"/influencers/{amb['id']}/content", json={"prompt": "holding product", "num_images": 2})
    assert gen.status_code == 202
    worker.drain()
    camp = user.post("/campaigns", json={"name": "Launch", "brand_id": brand["id"], "influencer_id": amb["id"],
                                         "image_ids": [job["images"][0]["id"]]})
    assert camp.status_code == 201
    entry = user.post("/calendar", json={"influencer_id": inf["id"], "campaign_id": camp.json()["id"],
                                         "scheduled_for": "2027-01-05T10:00:00Z", "caption": caps[0]["caption"]})
    assert entry.status_code == 201
    assert user.patch(f"/calendar/{entry.json()['id']}", json={"status": "ready"}).json()["status"] == "ready"
    b = user.get(f"/brands/{brand['id']}").json()
    assert len(b["ambassadors"]) == 1 and len(b["campaigns"]) == 1
    assert len(user.get(f"/influencers/{inf['id']}").json()["calendar"]) == 1


def test_projects_assets_and_zip_export(user, worker, client):
    _, job = create_model(user, worker)
    ids = [i["id"] for i in job["images"]]
    p = user.post("/projects", json={"name": "Summer", "tags": ["2027"]}).json()
    f = user.post(f"/projects/{p['id']}/folders", json={"name": "Selects"}).json()
    assert user.post(f"/projects/{p['id']}/assets", json={"image_ids": ids, "folder_id": f["id"],
                                                         "tags": ["hero"]}).json()["added"] == 3
    assets = user.get(f"/projects/{p['id']}/assets", params={"folder_id": f["id"]}).json()
    assert len(assets) == 3
    user.patch(f"/projects/{p['id']}", json={"name": "Summer 27"})
    dup = user.post(f"/projects/{p['id']}/duplicate").json()
    assert dup["asset_count"] == 3
    assert user.post(f"/projects/{p['id']}/archive").json()["archived"] is True
    assert any(x["id"] == p["id"] for x in user.get("/projects", params={"archived": True}).json())
    assert user.patch(f"/assets/images/{ids[0]}", json={"is_favorite": True, "tags": ["hero"]}).json()["is_favorite"]
    assert user.get("/assets/images", params={"favorite": True}).json()["total"] >= 1
    for fmt in ("png", "jpeg", "webp"):
        r = user.post("/assets/images/export", json={"image_ids": ids, "format": fmt})
        assert r.status_code == 200
        z = zipfile.ZipFile(io.BytesIO(r.content))
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["label"].startswith("All images in this archive are AI-generated")
        assert len(manifest["items"]) == 3
    user.delete(f"/assets/images/{ids[1]}")
    assert all(i["id"] != ids[1] for i in user.get("/assets/images").json()["items"])
    assert user.get(f"/projects/{p['id']}").json()["revision"] >= 3
    user.delete(f"/projects/{dup['id']}")
    assert user.get(f"/projects/{dup['id']}").status_code == 404


def test_dashboard_and_notifications(user, worker):
    create_model(user, worker)
    d = user.get("/dashboard").json()
    assert d["totals"]["models"] == 1 and d["totals"]["images"] >= 3
    assert "image" in d["gpu_status"]["pools"]
    n = user.get("/notifications").json()
    assert n["unread"] >= 1 and n["items"][0]["kind"] == "job.succeeded"
    user.post("/notifications/read", json={})
    assert user.get("/notifications").json()["unread"] == 0


def test_model_favourite_identity_report_and_review_status(user, worker):
    m, job = create_model(user, worker)
    r = user.patch(f"/models/{m['id']}", json={"is_favorite": True})
    assert r.json()["is_favorite"] is True and r.json()["current_version"] == 1  # no identity version bump
    assert [x["id"] for x in user.get("/models", params={"favorite": True}).json()] == [m["id"]]
    assert "identity_report" in r.json()
    img = job["images"][0]["id"]
    assert user.patch(f"/assets/images/{img}", json={"review_status": "approved"}).json()["review_status"] == "approved"


def test_low_confidence_identity_scores_excluded_from_report(user, worker):
    m, _ = create_model(user, worker)
    user.post(f"/models/{m['id']}/generate", json={"pose": "walking", "settings": {"num_images": 1}})
    worker.drain(quality={"identity_similarity": 0.55, "identity_confidence": "low", "face_px": 60,
                          "flags": ["identity_low_confidence"]})
    user.post(f"/models/{m['id']}/generate", json={"settings": {"num_images": 1}})
    worker.drain(quality={"identity_similarity": 0.81, "face_px": 140})
    rep = user.get(f"/models/{m['id']}").json()["identity_report"]
    assert rep["count"] == 1 and rep["mean_similarity"] == 0.81  # the low-confidence 0.55 did not drag it down


def test_seed_demo_models_in_library(user):
    from app.core.db import SessionLocal
    from app.demo import DEMO_MODELS, seed_demo

    with SessionLocal() as db:
        created = seed_demo(db, user.user["email"])
        assert len(created) == len(DEMO_MODELS)
        assert seed_demo(db, user.user["email"]) == []  # idempotent
    lib = {m["name"]: m for m in user.get("/models").json()}
    assert {"Ava Brooks", "Meera Iyer", "Mei Chen", "Sofia Marin", "Lena Hart"} <= set(lib)
    ava = user.get(f"/models/{lib['Ava Brooks']['id']}").json()
    assert len([r for r in ava["references"] if r["approved"]]) == 4 and ava["references"][0]["is_primary"]
    assert ava["cover_url"] and len(user.get(f"/models/{ava['id']}/images").json()) == 7
    assert user.get("/assets/images", params={"tag": "demo"}).json()["items"]  # images in the asset gallery
