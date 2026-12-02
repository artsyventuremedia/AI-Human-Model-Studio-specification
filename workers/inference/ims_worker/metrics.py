"""Prometheus text-format metrics endpoint (default :9400). Dependency-free.

Exposed:
  ims_worker_gpu_utilization_percent{worker_id,gpu,name}
  ims_worker_gpu_memory_used_bytes{worker_id,gpu,name}
  ims_worker_gpu_memory_total_bytes{worker_id,gpu,name}
  ims_worker_gpu_temperature_celsius{worker_id,gpu,name}
  ims_worker_up{worker_id,status}
  ims_worker_busy{worker_id}
  ims_worker_jobs_total{worker_id,outcome}
  ims_worker_job_duration_seconds_sum / _count{worker_id}
  ims_worker_loaded_pipelines{worker_id}

Bind address defaults to 0.0.0.0 inside containers - only expose it on the private monitoring network.
"""
from __future__ import annotations

import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _esc(v) -> str:
    return str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def _labels(**kw) -> str:
    return "{" + ",".join(f'{k}="{_esc(v)}"' for k, v in kw.items()) + "}"


class WorkerMetrics:
    def __init__(self, worker):
        self.worker = worker
        self.outcomes: Counter[str] = Counter()
        self.duration_sum = 0.0
        self.duration_count = 0
        self._lock = threading.Lock()

    def observe_job(self, outcome: str, seconds: float) -> None:
        with self._lock:
            self.outcomes[outcome] += 1
            self.duration_sum += seconds
            self.duration_count += 1

    def render(self) -> str:
        w = self.worker
        wid = w.worker_id
        lines = []

        def metric(name, mtype, help_, samples):
            lines.append(f"# HELP {name} {help_}")
            lines.append(f"# TYPE {name} {mtype}")
            for labels, value in samples:
                if value is not None:
                    lines.append(f"{name}{labels} {float(value)}")

        gpus = w._gpus()
        gl = [(g, _labels(worker_id=wid, gpu=g.get("index", 0), name=g.get("name", ""))) for g in gpus]
        metric("ims_worker_gpu_utilization_percent", "gauge", "GPU utilisation percent",
               [(lab, g.get("util")) for g, lab in gl])
        metric("ims_worker_gpu_memory_used_bytes", "gauge", "GPU memory used",
               [(lab, None if g.get("mem_used_mb") is None else g["mem_used_mb"] * 2**20) for g, lab in gl])
        metric("ims_worker_gpu_memory_total_bytes", "gauge", "GPU memory total",
               [(lab, None if g.get("mem_total_mb") is None else g["mem_total_mb"] * 2**20) for g, lab in gl])
        metric("ims_worker_gpu_temperature_celsius", "gauge", "GPU temperature", [(lab, g.get("temp")) for g, lab in gl])
        metric("ims_worker_up", "gauge", "1 when the engine can serve jobs",
               [(_labels(worker_id=wid, status=w.status), 1 if w.status == "online" else 0)])
        metric("ims_worker_busy", "gauge", "1 while a job is running", [(_labels(worker_id=wid), 1 if w.current_job else 0)])
        with self._lock:
            metric("ims_worker_jobs_total", "counter", "Jobs processed by outcome",
                   [(_labels(worker_id=wid, outcome=o), c) for o, c in sorted(self.outcomes.items())])
            lines.append("# HELP ims_worker_job_duration_seconds Job wall time")
            lines.append("# TYPE ims_worker_job_duration_seconds summary")
            lines.append(f"ims_worker_job_duration_seconds_sum{_labels(worker_id=wid)} {self.duration_sum}")
            lines.append(f"ims_worker_job_duration_seconds_count{_labels(worker_id=wid)} {self.duration_count}")
        try:
            loaded = len(w.engine.rt.loaded())
        except Exception:  # noqa: BLE001
            loaded = 0
        metric("ims_worker_loaded_pipelines", "gauge", "Resident pipelines in the model cache",
               [(_labels(worker_id=wid), loaded)])
        return "\n".join(lines) + "\n"

    def serve(self, port: int, host: str = "0.0.0.0") -> ThreadingHTTPServer:
        metrics = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):  # noqa: N802
                if self.path.rstrip("/") not in ("/metrics", ""):
                    self.send_response(404)
                    self.end_headers()
                    return
                body = metrics.render().encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer((host, port), H)
        threading.Thread(target=srv.serve_forever, daemon=True, name="metrics").start()
        return srv
