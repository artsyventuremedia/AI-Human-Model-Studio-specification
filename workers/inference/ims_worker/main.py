"""Inference worker process: register -> heartbeat thread -> claim loop -> dispatch -> upload -> complete/fail.

    ims-worker --api-url https://api.internal/api/v1/workers --pools image,edit --location cloud
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import socket
import threading
import time
import traceback
import uuid

from ims_ai.errors import BlockedOutput, Cancelled, EngineUnavailable, InvalidInput
from ims_worker.client import ApiError, WorkerClient
from ims_worker.handlers import JobContext, handle
from ims_worker.metrics import WorkerMetrics

log = logging.getLogger("ims_worker")
HEARTBEAT_SECONDS = 20
STATUS_RECHECK_SECONDS = 60


class Worker:
    def __init__(self, client: WorkerClient, engine, *, pools: list[str], location: str, worker_id: str,
                 org_id: str | None = None, poll_interval: float = 2.0, engine_name: str = "diffusers"):
        self.client, self.engine = client, engine
        self.pools, self.location, self.worker_id, self.org_id = pools, location, worker_id, org_id
        self.poll_interval, self.engine_name = poll_interval, engine_name
        self.stop = threading.Event()
        self.cancel_current = threading.Event()
        self.abandon = threading.Event()  # set on shutdown: give the running job back to the queue
        self.metrics = WorkerMetrics(self)
        self.current_job: str | None = None
        self.status, self.detail, self.caps = "unavailable", "starting", []

    # ------------------------------------------------------------------ status / heartbeat
    def refresh_status(self) -> None:
        before = (self.status, self.detail)
        self.status, self.detail, self.caps = self.engine.status(self.pools)
        if self.stop.is_set():
            self.status = "draining"
        log.info("engine status: %s - %s", self.status, self.detail)
        if before != (self.status, self.detail) and before[1] != "starting":
            self.push_status()

    def push_status(self) -> None:
        try:
            self.client.set_status(self.worker_id, self.status, self.detail)
        except Exception as e:  # noqa: BLE001 - heartbeat carries the same information
            log.warning("status update failed: %s", e)

    def request_shutdown(self, abandon_current: bool = True) -> None:
        """Stop claiming; optionally abandon the running job so another worker retries it."""
        self.stop.set()
        if abandon_current and self.current_job:
            self.abandon.set()
            self.cancel_current.set()

    def _gpus(self) -> list[dict]:
        from ims_ai.runtime import detect_devices

        try:
            return detect_devices().get("gpus", [])
        except Exception:  # noqa: BLE001
            return []

    def _payload(self) -> dict:
        return {"worker_id": self.worker_id, "gpus": self._gpus(), "current_job_id": self.current_job,
                "status": self.status, "status_detail": self.detail, "loaded_models": self.engine.rt.loaded()}

    def register(self) -> dict:
        p = self._payload() | {"hostname": socket.gethostname(), "location": self.location, "org_id": self.org_id,
                               "pools": self.pools, "capabilities": self.caps, "engine": self.engine_name}
        return self.client.register(p)

    def heartbeat_loop(self) -> None:
        while not self.stop.wait(HEARTBEAT_SECONDS):
            self.heartbeat_once()

    def heartbeat_once(self) -> None:
        try:
            resp = self.client.heartbeat(self._payload())
            if self.current_job and self.current_job in (resp.get("cancel_job_ids") or []):
                log.info("cancel requested for %s", self.current_job)
                self.cancel_current.set()
        except Exception as e:  # noqa: BLE001
            log.warning("heartbeat failed: %s", e)

    # ------------------------------------------------------------------ jobs
    def run_job(self, job: dict) -> str:
        job_id = job["id"]
        self.current_job = job_id
        self.cancel_current.clear()
        ctx = JobContext(self.client, job, self.cancel_current)
        t0 = time.monotonic()
        log.info("job %s (%s) started", job_id, job["job_type"])
        outcome = "failed"
        try:
            outcome = self._execute(job, ctx, t0)
            return outcome
        finally:
            self.metrics.observe_job(outcome, time.monotonic() - t0)
            self.current_job = None
            self.cancel_current.clear()

    def _execute(self, job: dict, ctx: JobContext, t0: float) -> str:
        job_id = job["id"]
        try:
            result = handle(ctx, self.engine)
            self.client.complete(job_id, result, gpu_seconds=round(time.monotonic() - t0, 2))
            return "succeeded"
        except Cancelled:
            if self.abandon.is_set():
                self.client.fail(job_id, f"Abandoned: worker {self.worker_id} shutting down", retryable=True)
                return "abandoned"
            self.client.fail(job_id, "Cancelled by user", retryable=False)
            return "cancelled"
        except BlockedOutput as e:
            self.client.fail(job_id, str(e), retryable=False, blocked=True)
            return "blocked"
        except InvalidInput as e:
            self.client.fail(job_id, f"Invalid input: {e}", retryable=False)
            return "failed"
        except EngineUnavailable as e:
            # Not this worker's job to finish - let another worker retry; re-evaluate our own capabilities.
            self.client.fail(job_id, f"Engine unavailable on {self.worker_id}: {e.reason}", retryable=True)
            self.refresh_status()
            return "unavailable"
        except Exception as e:  # noqa: BLE001
            tb = traceback.format_exc()
            log.exception("job %s crashed", job_id)
            self.client.fail(job_id, f"{type(e).__name__}: {e}", traceback=tb, retryable=True)
            self.client.report_error(f"job {job_id} crashed: {e}", tb, {"job_type": job["job_type"],
                                                                         "worker_id": self.worker_id})
            return "failed"

    def run(self) -> None:
        self.refresh_status()
        self.register()
        threading.Thread(target=self.heartbeat_loop, daemon=True, name="heartbeat").start()
        last_check = time.monotonic()
        while not self.stop.is_set():
            if self.status != "online" or not self.caps:
                # Stay registered + heart-beating so admins see *why* this worker is unavailable; never claim.
                if self.stop.wait(STATUS_RECHECK_SECONDS):
                    break
                self.refresh_status()
                continue
            if time.monotonic() - last_check > STATUS_RECHECK_SECONDS * 10:
                self.refresh_status()
                last_check = time.monotonic()
            try:
                job = self.client.claim(self.worker_id, self.caps)
            except ApiError as e:
                log.error("claim rejected: %s", e)
                self.stop.wait(self.poll_interval * 5)
                continue
            except Exception as e:  # noqa: BLE001
                log.warning("claim failed: %s", e)
                self.stop.wait(self.poll_interval * 2)
                continue
            if job is None:
                self.stop.wait(self.poll_interval)
                continue
            self.run_job(job)
        self.status = "draining"
        self.push_status()
        self.heartbeat_once()


def default_worker_id(pools: list[str]) -> str:
    return f"{socket.gethostname()}-{'-'.join(pools)}-{uuid.uuid4().hex[:6]}"


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="AI Human Model Studio inference worker")
    ap.add_argument("--api-url", default=os.environ.get("IMS_API_URL", "http://localhost:8000/api/v1/workers"))
    ap.add_argument("--worker-token", default=os.environ.get("IMS_WORKER_TOKEN"))
    ap.add_argument("--pools", default=os.environ.get("IMS_WORKER_POOLS", "image,edit,cpu"))
    ap.add_argument("--location", choices=["cloud", "private", "local"], default=os.environ.get("IMS_WORKER_LOCATION", "cloud"))
    ap.add_argument("--org-id", default=os.environ.get("IMS_WORKER_ORG_ID"))
    ap.add_argument("--worker-id", default=os.environ.get("IMS_WORKER_ID"))
    ap.add_argument("--poll-interval", type=float, default=float(os.environ.get("IMS_POLL_INTERVAL", "2")))
    ap.add_argument("--metrics-port", type=int, default=int(os.environ.get("IMS_METRICS_PORT", "9400")),
                    help="Prometheus metrics port (0 disables)")
    ap.add_argument("--log-level", default=os.environ.get("IMS_LOG_LEVEL", "INFO"))
    return ap.parse_args(argv)


def main(argv=None) -> None:
    args = parse_args(argv)
    logging.basicConfig(level=args.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    pools = [p.strip() for p in args.pools.split(",") if p.strip()]
    if args.location == "private" and not args.org_id:
        raise SystemExit("--org-id is required for private workers")
    if not args.worker_token:
        raise SystemExit("IMS_WORKER_TOKEN / --worker-token is required (local agents use ims-agent instead)")
    from ims_ai.engine import Engine

    client = WorkerClient(args.api_url, worker_token=args.worker_token)
    worker = Worker(client, Engine(), pools=pools, location=args.location, org_id=args.org_id,
                    worker_id=args.worker_id or default_worker_id(pools), poll_interval=args.poll_interval)

    if args.metrics_port:
        worker.metrics.serve(args.metrics_port)

    def shutdown(*_):
        log.info("shutdown requested - finishing current job then draining")
        worker.stop.set()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    worker.run()


if __name__ == "__main__":
    main()
