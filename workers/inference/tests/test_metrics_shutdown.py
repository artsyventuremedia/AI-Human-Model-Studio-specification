import threading
import urllib.request

from conftest import FakeClient, FakeEngine, make_job

from ims_worker.main import Worker


def _worker(engine, client):
    w = Worker(client, engine, pools=["image"], location="cloud", worker_id="w-m", poll_interval=0.01)
    w._gpus = lambda: [{"index": 0, "name": "RTX Test", "util": 37.0, "mem_used_mb": 1024, "mem_total_mb": 32768,
                        "temp": 61.0}]
    return w


def test_metrics_render_contains_required_series():
    w = _worker(FakeEngine(), FakeClient())
    w.status = "online"
    w.run_job(make_job())
    text = w.metrics.render()
    assert 'ims_worker_gpu_utilization_percent{worker_id="w-m",gpu="0",name="RTX Test"} 37.0' in text
    assert 'ims_worker_gpu_memory_used_bytes{worker_id="w-m",gpu="0",name="RTX Test"} 1073741824.0' in text
    assert 'ims_worker_gpu_memory_total_bytes{worker_id="w-m",gpu="0",name="RTX Test"} 34359738368.0' in text
    assert 'ims_worker_jobs_total{worker_id="w-m",outcome="succeeded"} 1.0' in text
    assert 'ims_worker_up{worker_id="w-m",status="online"} 1.0' in text


def test_metrics_http_endpoint():
    w = _worker(FakeEngine(), FakeClient())
    srv = w.metrics.serve(0, host="127.0.0.1")
    try:
        body = urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/metrics", timeout=5).read().decode()
        assert "# TYPE ims_worker_gpu_utilization_percent gauge" in body
    finally:
        srv.shutdown()


def test_shutdown_abandons_running_job_as_retryable():
    client = FakeClient()
    eng = FakeEngine()
    w = _worker(eng, client)
    started = threading.Event()
    orig = eng.generator.txt2img

    def slow(*a, progress=None, **k):
        started.set()
        for _ in range(200):
            if progress(0.5, "working"):
                from ims_ai.errors import Cancelled

                raise Cancelled("stop")
            threading.Event().wait(0.01)
        return orig(*a, progress=progress, **k)

    eng.generator.txt2img = slow
    result = {}
    t = threading.Thread(target=lambda: result.setdefault("outcome", w.run_job(make_job())))
    t.start()
    assert started.wait(2)
    w.request_shutdown(abandon_current=True)
    t.join(5)
    assert result["outcome"] == "abandoned"
    assert client.failed[0]["retryable"] is True and "Abandoned" in client.failed[0]["error"]
    assert w.stop.is_set()


def test_status_change_is_pushed():
    client = FakeClient()
    pushed = []
    client.set_status = lambda wid, status, detail="": pushed.append((wid, status, detail)) or {}
    eng = FakeEngine(status=("online", "ok", ["txt2img"]))
    w = _worker(eng, client)
    w.refresh_status()  # initial (from "starting") - not pushed, register carries it
    eng._status = ("unavailable", "weights removed", [])
    w.refresh_status()
    assert pushed == [("w-m", "unavailable", "weights removed")]
