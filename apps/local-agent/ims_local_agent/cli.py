"""ims-agent: local GPU agent for the AI Human Model Studio desktop app.

Device credentials are read from the environment (IMS_DEVICE_ID / IMS_DEVICE_SECRET) - never from CLI arguments,
which would leak into process listings. `pair` optionally persists them DPAPI-encrypted for later runs.

    ims-agent detect                 # JSON GPU report (stdout)
    ims-agent list                   # JSON model registry + install state (stdout)
    ims-agent install sdxl-base      # JSON install result (stdout); licence-gated
    ims-agent remove sdxl-base       # JSON result (stdout)
    ims-agent pair --api-url https://studio.example.com   # stores env creds encrypted
    ims-agent run [--pools image,edit,cpu]

Only JSON is written to stdout; all logs go to stderr.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import shutil
import signal
import sys

from ims_local_agent import config as cfgmod

log = logging.getLogger("ims_agent")


def out(obj) -> None:
    sys.stdout.write(json.dumps(obj, indent=2, default=str) + "\n")
    sys.stdout.flush()


def cmd_pair(a) -> int:
    dev_id, secret = os.environ.get("IMS_DEVICE_ID"), os.environ.get("IMS_DEVICE_SECRET")
    if not dev_id or not secret:
        out({"ok": False, "error": "set IMS_DEVICE_ID and IMS_DEVICE_SECRET in the environment"})
        return 2
    path = cfgmod.save(cfgmod.AgentConfig(api_url=a.api_url, device_id=dev_id, device_secret=secret, pools=a.pools))
    out({"ok": True, "config": str(path), "protection": "dpapi" if sys.platform == "win32" else "file-mode-0600"})
    return 0


def cmd_detect(_a) -> int:
    from ims_ai.runtime import detect_devices

    info = detect_devices()
    info["host"] = {"os": platform.platform(), "python": platform.python_version()}
    out(info)
    return 0


def cmd_list(_a) -> int:
    from ims_ai.registry import get_registry

    out(get_registry().summary())
    return 0


def cmd_install(a) -> int:
    from ims_ai.install import InstallRefused, install
    from ims_ai.registry import get_registry

    reg = get_registry()
    results, rc = [], 0
    for name in a.names:
        try:
            rec = install(reg.by_name(name), ack_restricted=a.ack_restricted or name in reg.acked,
                          token=os.environ.get("HF_TOKEN"))
            results.append({"name": name, "ok": True, "record": rec})
        except KeyError:
            results.append({"name": name, "ok": False, "error": "unknown model"})
            rc = 2
        except InstallRefused as e:
            results.append({"name": name, "ok": False, "error": str(e), "refused": True})
            rc = 2
        except Exception as e:  # noqa: BLE001 - network/disk errors reported as JSON
            log.exception("install %s failed", name)
            results.append({"name": name, "ok": False, "error": f"{type(e).__name__}: {e}"})
            rc = 1
    out({"results": results})
    return rc


def cmd_remove(a) -> int:
    from ims_ai.registry import get_registry

    try:
        e = get_registry().by_name(a.name)
    except KeyError:
        out({"name": a.name, "ok": False, "error": "unknown model"})
        return 2
    if not e.path.exists():
        out({"name": a.name, "ok": False, "error": "not installed"})
        return 1
    shutil.rmtree(e.path)
    out({"name": a.name, "ok": True, "removed": str(e.path)})
    return 0


def cmd_run(a) -> int:
    cfg = cfgmod.load()
    from ims_ai.engine import Engine
    from ims_ai.registry import get_registry
    from ims_worker.client import WorkerClient
    from ims_worker.main import Worker

    from ims_local_agent.status_server import start, status_port

    pools = [p.strip() for p in (a.pools or cfg.pools).split(",") if p.strip()]
    client = WorkerClient(cfg.worker_api, device_id=cfg.device_id, device_secret=cfg.device_secret)
    worker = Worker(client, Engine(), pools=pools, location="local", worker_id=f"device-{cfg.device_id}",
                    engine_name="diffusers-local")

    def status():
        return {"worker_id": worker.worker_id, "status": worker.status, "status_detail": worker.detail,
                "current_job": worker.current_job, "capabilities": worker.caps, "pools": pools,
                "gpus": worker._gpus(), "loaded_models": worker.engine.rt.loaded()}

    def shutdown():
        log.info("shutdown requested via status endpoint")
        worker.request_shutdown(abandon_current=True)

    srv = start(status_port(), status, lambda: get_registry().summary(), shutdown)
    signal.signal(signal.SIGINT, lambda *_: shutdown())
    signal.signal(signal.SIGTERM, lambda *_: shutdown())
    try:
        worker.run()
    finally:
        srv.shutdown()
        client.close()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ims-agent", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log-level", default=os.environ.get("IMS_LOG_LEVEL", "INFO"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pair", help="persist IMS_DEVICE_ID/IMS_DEVICE_SECRET (from env) encrypted")
    p.add_argument("--api-url", required=True)
    p.add_argument("--pools", default="image,edit,cpu")
    p.set_defaults(fn=cmd_pair)
    sub.add_parser("detect").set_defaults(fn=cmd_detect)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    p = sub.add_parser("install")
    p.add_argument("names", nargs="+")
    p.add_argument("--ack-restricted", action="store_true")
    p.set_defaults(fn=cmd_install)
    p = sub.add_parser("remove")
    p.add_argument("name")
    p.set_defaults(fn=cmd_remove)
    p = sub.add_parser("run")
    p.add_argument("--pools", default=None)
    p.set_defaults(fn=cmd_run)
    a = ap.parse_args(argv)
    logging.basicConfig(level=a.log_level, stream=sys.stderr, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
