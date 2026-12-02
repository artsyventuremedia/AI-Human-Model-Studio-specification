import pytest

from ims_ai.engine import Engine
from ims_ai.errors import EngineUnavailable
from ims_ai.runtime import Runtime, detect_devices


def test_detect_devices_never_raises():
    info = detect_devices()
    assert info["backend"] in {"cuda", "rocm", "mps", "cpu", "none"}


def test_runtime_unavailable_without_gpu_or_cpu_permission():
    rt = Runtime()
    if rt.info["backend"] in ("cuda", "rocm", "mps"):
        pytest.skip("a real GPU is present on this host")
    with pytest.raises(EngineUnavailable):
        rt.require()
    ok, reason = rt.status()
    assert not ok and reason


def test_cpu_only_when_explicitly_allowed(monkeypatch):
    rt = Runtime()
    if rt.torch is None or rt.info["backend"] != "cpu":
        pytest.skip("needs torch on a CPU-only host")
    monkeypatch.setenv("IMS_ALLOW_CPU", "1")
    rt2 = Runtime()
    assert rt2.device == "cpu"


def test_pipeline_cache_lru_eviction():
    rt = Runtime(vram_budget_gb=10)
    loads = []
    rt.get("a", lambda: loads.append("a") or "A", 4)
    rt.get("b", lambda: loads.append("b") or "B", 4)
    assert rt.get("a", lambda: "never", 4) == "A"  # cache hit refreshes recency of a
    rt.get("c", lambda: loads.append("c") or "C", 4)  # evicts LRU = b
    assert rt.loaded() == ["a", "c"]
    assert loads == ["a", "b", "c"]


def test_engine_reports_unavailable_with_reasons_when_nothing_installed():
    eng = Engine(runtime=Runtime())
    status, detail, caps = eng.status(["image", "edit", "cpu", "training"])
    assert status == "unavailable" and caps == [] and detail
    ok, why = eng.job_type_status("identity")
    assert not ok and why
