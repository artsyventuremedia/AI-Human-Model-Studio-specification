"""Device detection + resident pipeline cache (LRU eviction by VRAM budget)."""
from __future__ import annotations

import gc
import json
import logging
import os
import shutil
import subprocess
import threading
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from ims_ai.errors import EngineUnavailable

log = logging.getLogger("ims_ai.runtime")


def _try_import(name: str):
    try:
        return __import__(name)
    except Exception:  # noqa: BLE001 - any import failure means "not available"
        return None


def nvidia_smi_gpus() -> list[dict]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        out = subprocess.run([exe, "--query-gpu=index,name,memory.total,memory.used,utilization.gpu,temperature.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 6:
            def num(x):
                try:
                    return float(x)
                except ValueError:
                    return None
            gpus.append({"index": int(parts[0]), "name": parts[1], "mem_total_mb": num(parts[2]),
                         "mem_used_mb": num(parts[3]), "util": num(parts[4]), "temp": num(parts[5])})
    return gpus


def detect_devices() -> dict:
    """Report usable accelerators. Safe to call without torch installed."""
    info: dict[str, Any] = {"backend": "none", "gpus": [], "torch": None, "diffusers": None,
                            "cpu_allowed": os.environ.get("IMS_ALLOW_CPU") == "1"}
    torch = _try_import("torch")
    diffusers = _try_import("diffusers")
    info["diffusers"] = getattr(diffusers, "__version__", None)
    smi = nvidia_smi_gpus()
    if torch is None:
        info["gpus"] = smi
        info["backend"] = "cpu"
        return info
    info["torch"] = torch.__version__
    if torch.cuda.is_available():
        info["backend"] = "rocm" if getattr(torch.version, "hip", None) else "cuda"
        for i in range(torch.cuda.device_count()):
            p = torch.cuda.get_device_properties(i)
            g = {"index": i, "name": p.name, "mem_total_mb": round(p.total_memory / 2**20)}
            try:
                free, total = torch.cuda.mem_get_info(i)
                g["mem_used_mb"] = round((total - free) / 2**20)
            except Exception:  # noqa: BLE001
                pass
            s = next((x for x in smi if x["index"] == i), {})
            g["util"], g["temp"] = s.get("util"), s.get("temp")
            info["gpus"].append(g)
    elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        info["backend"] = "mps"
        info["gpus"] = [{"index": 0, "name": "Apple MPS"}]
    else:
        info["backend"] = "cpu"
    return info


class Runtime:
    """Holds the selected device/dtype and resident pipelines."""

    def __init__(self, vram_budget_gb: float | None = None):
        self.info = detect_devices()
        self.torch = _try_import("torch")
        self.device = None
        self.dtype = None
        self._lock = threading.RLock()
        self._cache: OrderedDict[str, tuple[Any, float]] = OrderedDict()
        b = self.info["backend"]
        if self.torch is not None:
            if b in ("cuda", "rocm"):
                self.device, self.dtype = "cuda", self.torch.float16
            elif b == "mps":
                self.device, self.dtype = "mps", self.torch.float16
            elif self.info["cpu_allowed"]:
                self.device, self.dtype = "cpu", self.torch.float32
        if vram_budget_gb is None:
            env = os.environ.get("IMS_VRAM_BUDGET_GB")
            if env:
                vram_budget_gb = float(env)
            elif self.info["gpus"] and self.info["gpus"][0].get("mem_total_mb"):
                vram_budget_gb = self.info["gpus"][0]["mem_total_mb"] / 1024 * 0.9
            else:
                vram_budget_gb = float(os.environ.get("IMS_CPU_RAM_BUDGET_GB", "16"))
        self.budget_gb = vram_budget_gb

    # ------------------------------------------------------------------ availability
    def require(self) -> None:
        if self.torch is None:
            raise EngineUnavailable("PyTorch is not installed on this worker")
        if self.info["diffusers"] is None:
            raise EngineUnavailable("diffusers is not installed on this worker")
        if self.device is None:
            raise EngineUnavailable("No usable GPU detected (CUDA/ROCm/MPS). Set IMS_ALLOW_CPU=1 to permit slow CPU "
                                    "inference, or run this job on a GPU worker.")

    def status(self) -> tuple[bool, str]:
        try:
            self.require()
            return True, f"{self.device} ready ({', '.join(g['name'] for g in self.info['gpus']) or 'cpu'})"
        except EngineUnavailable as e:
            return False, e.reason

    def generator(self, seed: int | None):
        g = self.torch.Generator(device="cpu" if self.device == "mps" else self.device)
        return g.manual_seed(int(seed) if seed is not None else int.from_bytes(os.urandom(4), "little"))

    # ------------------------------------------------------------------ cache
    @property
    def used_gb(self) -> float:
        return sum(size for _, size in self._cache.values())

    def loaded(self) -> list[str]:
        return list(self._cache.keys())

    def get(self, key: str, loader: Callable[[], Any], est_gb: float) -> Any:
        """Return a resident pipeline, loading it (and evicting LRU entries to fit the budget) if needed."""
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key][0]
            while self._cache and self.used_gb + est_gb > self.budget_gb:
                old_key, _ = self._cache.popitem(last=False)
                log.info("evicting %s to fit %s (%.1f/%.1f GB)", old_key, key, self.used_gb, self.budget_gb)
                self._free()
            obj = loader()
            self._cache[key] = (obj, est_gb)
            return obj

    def put_derived(self, key: str, obj: Any) -> None:
        """Register a pipeline that shares weights with another (from_pipe) - costs no extra budget."""
        with self._lock:
            self._cache[key] = (obj, 0.0)

    def evict(self, key: str) -> None:
        with self._lock:
            if self._cache.pop(key, None) is not None:
                self._free()

    def _free(self) -> None:
        gc.collect()
        if self.torch is not None and self.device == "cuda":
            self.torch.cuda.empty_cache()


_runtime: Runtime | None = None


def get_runtime() -> Runtime:
    global _runtime
    if _runtime is None:
        _runtime = Runtime()
    return _runtime


if __name__ == "__main__":
    print(json.dumps(detect_devices(), indent=2))
