import threading

import pytest
from conftest import FakeClient, FakeEngine, make_job

from ims_ai.errors import BlockedOutput, Cancelled, EngineUnavailable, InvalidInput
from ims_ai.labeling import read_png_labels
from ims_worker.handlers import HANDLERS, JobContext, handle
from ims_worker.main import Worker

PROTOCOL_JOB_TYPES = {"txt2img", "img2img", "variation", "identity", "photoshoot", "tryon", "color_variation",
                      "inpaint", "outpaint", "remove_object", "remove_background", "product_cutout",
                      "replace_background", "face_refine", "restore", "relight", "upscale", "lora_training"}


def test_every_protocol_job_type_has_a_handler():
    assert PROTOCOL_JOB_TYPES == set(HANDLERS)


def test_txt2img_dispatch_uploads_labeled_images(fake_engine, fake_client):
    res = handle(JobContext(fake_client, make_job()), fake_engine)
    assert len(res["images"]) == 2 and len(fake_client.uploads) == 2
    assert fake_engine.generator.calls[0] == ("txt2img", "a portrait", 64, 96, 2, 100)
    up = fake_client.uploads[0]
    assert up["content_type"] == "image/png"
    assert up["meta"]["kind"] == "image" and up["meta"]["seed"] == 100 and up["meta"]["width"] == 64
    assert up["meta"]["quality"]["nsfw_score"] == 0.01
    labels = read_png_labels(up["data"])
    assert labels["ai_generated"] == "true" and labels["job_id"] == "job-1"


def test_partial_safety_block_skips_output_and_reports(fake_client):
    eng = FakeEngine(blocked_indexes={0})
    res = handle(JobContext(fake_client, make_job()), eng)
    assert len(fake_client.uploads) == 1 and res["blocked_outputs"] == 1


def test_all_outputs_blocked_raises(fake_client):
    with pytest.raises(BlockedOutput):
        handle(JobContext(fake_client, make_job()), FakeEngine(blocked_indexes={0, 1}))
    assert fake_client.uploads == []


def test_unknown_job_type_is_invalid(fake_engine, fake_client):
    with pytest.raises(InvalidInput):
        handle(JobContext(fake_client, make_job("teleport")), fake_engine)


def test_cancel_from_server_progress_response(fake_engine):
    client = FakeClient(cancel_after=1)
    ctx = JobContext(client, make_job(num_images=3))
    ctx._last = -10  # force progress reporting

    def always_report(p, m=""):
        ctx._last = -10
        return JobContext.progress(ctx, p, m)

    ctx.progress = always_report
    with pytest.raises(Cancelled):
        handle(ctx, fake_engine)


def test_missing_required_input_is_invalid(fake_engine, fake_client):
    with pytest.raises(InvalidInput):
        handle(JobContext(fake_client, make_job("img2img")), fake_engine)


# ---------------------------------------------------------------- worker loop outcomes
def _worker(engine, client):
    w = Worker(client, engine, pools=["image"], location="cloud", worker_id="w-test", poll_interval=0.01)
    w._gpus = lambda: []  # GPU probing imports torch (slow); not under test here
    return w


def test_run_job_completes(fake_engine, fake_client):
    assert _worker(fake_engine, fake_client).run_job(make_job()) == "succeeded"
    assert fake_client.completed and fake_client.completed[0][0] == "job-1"


def test_run_job_blocked_reports_blocked(fake_client):
    w = _worker(FakeEngine(blocked_indexes={0, 1}), fake_client)
    assert w.run_job(make_job()) == "blocked"
    assert fake_client.failed[0]["blocked"] is True and fake_client.failed[0]["retryable"] is False


def test_engine_unavailable_is_retryable_and_triggers_status_refresh(fake_client):
    eng = FakeEngine()

    def boom(*a, **k):
        raise EngineUnavailable("weights missing")

    eng.generator.txt2img = boom
    w = _worker(eng, fake_client)
    assert w.run_job(make_job()) == "unavailable"
    assert fake_client.failed[0]["retryable"] is True and "weights missing" in fake_client.failed[0]["error"]


def test_crash_is_reported_with_traceback(fake_client):
    eng = FakeEngine()
    eng.generator.txt2img = lambda *a, **k: 1 / 0
    assert _worker(eng, fake_client).run_job(make_job()) == "failed"
    assert "ZeroDivisionError" in fake_client.failed[0]["error"]


def test_unavailable_worker_registers_but_never_claims(fake_client, monkeypatch):
    import ims_worker.main as m

    monkeypatch.setattr(m, "STATUS_RECHECK_SECONDS", 0.01)
    monkeypatch.setattr(m, "HEARTBEAT_SECONDS", 0.01)
    eng = FakeEngine(status=("unavailable", "No usable GPU detected", []))
    w = _worker(eng, fake_client)
    t = threading.Thread(target=w.run)
    t.start()
    threading.Event().wait(0.2)
    w.stop.set()
    t.join(2)
    assert fake_client.registered["status"] == "unavailable"
    assert fake_client.registered["status_detail"] == "No usable GPU detected"
    assert fake_client.claims == 0


def test_online_worker_claims(fake_engine, fake_client):
    w = _worker(fake_engine, fake_client)
    t = threading.Thread(target=w.run)
    t.start()
    threading.Event().wait(0.15)
    w.stop.set()
    t.join(2)
    assert fake_client.claims > 0
