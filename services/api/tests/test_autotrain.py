"""Self-training identities: automatic LoRA training/retraining and self-curated reference candidates."""
import pytest
from conftest import FakeWorker
from test_workflows import create_model


@pytest.fixture
def worker(client):
    return FakeWorker(client)


def _training_jobs(user, model_id):
    return user.get(f"/models/{model_id}/training").json()


def _approve_set(user, worker, m, n_views=("front", "profile"), exprs=("neutral", "smile")):
    user.post(f"/models/{m['id']}/references/generate-set", json={"views": list(n_views), "expressions": list(exprs)})
    for job in iter(worker.claim, None):  # process only reference-set jobs here (no training jobs exist yet)
        if job["job_type"] == "lora_training":
            return job
        worker.process(job)
    detail = user.get(f"/models/{m['id']}").json()
    for ref in [r for r in detail["references"] if not r["approved"]]:
        user.patch(f"/models/{m['id']}/references/{ref['id']}", params={"approved": True})
    return None


def test_model_trains_itself_when_enough_references(user, worker):
    m, _ = create_model(user, worker)  # 2 approved references
    assert _training_jobs(user, m["id"]) == []
    _approve_set(user, worker, m)  # +4 approved -> 6 >= 4
    tj = _training_jobs(user, m["id"])
    assert len(tj) == 1 and tj[0]["trigger"] == "auto" and tj[0]["reference_count"] >= 4
    kinds = [n["kind"] for n in user.get("/notifications").json()["items"]]
    assert "model.auto_train_started" in kinds
    # approving another reference while training is queued must not queue a duplicate
    img = user.get(f"/models/{m['id']}/images").json()[0]
    user.post(f"/models/{m['id']}/references/from-image", json={"image_id": img["id"], "view": "three_quarter"})
    assert len(_training_jobs(user, m["id"])) == 1
    # the GPU worker finishes training -> the model has its own adapter
    job = worker.claim(["lora_training"])
    worker.process(job)
    after = user.get(f"/models/{m['id']}").json()
    assert after["has_lora"] and _training_jobs(user, m["id"])[0]["status"] == "succeeded"


def test_retrains_after_enough_new_references(user, worker):
    m, _ = create_model(user, worker)
    _approve_set(user, worker, m)
    worker.process(worker.claim(["lora_training"]))
    base = _training_jobs(user, m["id"])[0]["reference_count"]  # references the first adapter was trained on

    def approved():
        return len([r for r in user.get(f"/models/{m['id']}").json()["references"] if r["approved"]])

    # Rule: retrain once >= 4 approved references were NOT part of the last training. References approved while the
    # first training was already queued count as new.
    for views in (("three_quarter",), ("full_body",), ("headshot",)):
        _approve_set(user, worker, m, n_views=views, exprs=("neutral", "smile"))
        runs = _training_jobs(user, m["id"])
        expected = 2 if approved() - base >= 4 else 1
        assert len(runs) == expected, (approved(), base, len(runs))
        if expected == 2:
            assert runs[0]["trigger"] == "auto" and runs[0]["reference_count"] >= base + 4
            break
    else:
        pytest.fail("model never retrained itself")


def test_opt_outs_per_model_and_per_org(user, worker):
    m, _ = create_model(user, worker)
    assert user.patch(f"/models/{m['id']}", json={"auto_train": False}).json()["auto_train"] is False
    _approve_set(user, worker, m)
    assert _training_jobs(user, m["id"]) == []
    user.patch("/organizations/current", json={"policies": {"auto_train_identity": False}})
    user.patch(f"/models/{m['id']}", json={"auto_train": True})
    assert _training_jobs(user, m["id"]) == []  # org policy wins
    user.patch("/organizations/current", json={"policies": {"auto_train_identity": True}})
    user.patch(f"/models/{m['id']}", json={"auto_train": True})
    assert len(_training_jobs(user, m["id"])) == 1  # re-enabling triggers it


def test_insufficient_credits_blocks_and_notifies_once(user, worker):
    from app.core.db import SessionLocal
    from app.models import Organization

    m, _ = create_model(user, worker)
    with SessionLocal() as db:
        db.get(Organization, __import__("uuid").UUID(user.org_id)).credit_balance = 10  # training costs 50
        db.commit()
    _approve_set(user, worker, m)
    assert _training_jobs(user, m["id"]) == []
    notes = [n for n in user.get("/notifications").json()["items"] if n["kind"] == "model.auto_train_blocked"]
    assert len(notes) == 1 and "credits" in notes[0]["body"].lower()


def test_self_curation_proposes_only_good_outputs_for_approval(user, worker):
    m, _ = create_model(user, worker)
    before = user.get(f"/models/{m['id']}").json()
    user.post(f"/models/{m['id']}/generate", json={"settings": {"num_images": 1}})
    worker.process(quality={"identity_similarity": 0.86, "face_px": 180, "nsfw_score": 0.01})
    user.post(f"/models/{m['id']}/generate", json={"settings": {"num_images": 1}})
    worker.process(quality={"identity_similarity": 0.61, "face_px": 180})  # not similar enough
    user.post(f"/models/{m['id']}/generate", json={"settings": {"num_images": 1}})
    worker.process(quality={"identity_similarity": 0.9, "face_px": 60, "flags": ["identity_low_confidence"]})
    after = user.get(f"/models/{m['id']}").json()
    cands = [r for r in after["references"] if r["source"] == "auto_candidate"]
    assert len(cands) == 1 and not cands[0]["approved"]  # proposed, never auto-approved
    assert after["reference_candidates"] == 1
    assert len([r for r in after["references"] if r["approved"]]) == len([r for r in before["references"] if r["approved"]])
    assert any(n["kind"] == "model.reference_candidates" for n in user.get("/notifications").json()["items"])


def test_hourly_sweep(user, worker):
    from app.core.db import SessionLocal
    from app.models import ModelProfile
    from app.services import autotrain

    m, _ = create_model(user, worker)
    with SessionLocal() as db:
        out = autotrain.sweep(db)
        db.commit()
        assert any(k.startswith("waiting for references") for k in out)
        assert autotrain.evaluate(db, db.get(ModelProfile, __import__("uuid").UUID(m["id"]))).startswith("waiting")
