"""Full-stack end-to-end run: real API process + real inference worker process + real diffusers engine.

    .venv-backend/Scripts/python tests/e2e/full_stack_e2e.py

* API: uvicorn on a fresh SQLite DB migrated with Alembic.
* Worker: `ims_worker.main` (the production worker) with the real `ims_ai` Engine, on CPU, using the
  randomly-initialised test checkpoint `hf-internal-testing/tiny-sdxl-pipe` registered in a TEST-ONLY registry
  (prepared by workers/inference/tests/test_integration_real_engine.py). Outputs are noise; this verifies
  wiring end to end, not image quality.
* The flow is driven over HTTP exactly as the web app does. A JSON report is written to tests/e2e/results.json.
"""
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

import httpx
from PIL import Image, PngImagePlugin  # noqa: F401

ROOT = pathlib.Path(__file__).resolve().parents[2]
PORT = int(os.environ.get("E2E_PORT", "8077"))
API = f"http://127.0.0.1:{PORT}/api/v1"
TOKEN = "e2e-worker-token-0123456789"
BACKEND_PY = ROOT / ".venv-backend" / "Scripts" / "python.exe"
AI_PY = ROOT / ".venv-ai" / "Scripts" / "python.exe"
TEST_MODELS = ROOT / ".models-test"
REAL = "--real" in sys.argv  # use the production registry + installed real weights (.models) instead of the tiny test pipe
OUT = ROOT / "tests" / "e2e" / ("output-real" if REAL else "output")
results: dict = {"steps": [], "ok": False}


def step(name, **info):
    results["steps"].append({"step": name, **info})
    print(f"[e2e] {name} {json.dumps(info) if info else ''}", flush=True)


def wait_job(c, h, job_id, timeout=1500):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = c.get(f"{API}/generation/jobs/{job_id}", headers=h).json()
        if j["status"] in ("succeeded", "failed", "blocked", "cancelled"):
            return j, time.time() - t0
        time.sleep(1.5)
    raise TimeoutError(f"job {job_id} still {j['status']}: {j['message']}")


def main() -> int:
    if not REAL and not (TEST_MODELS / "test-registry.yaml").exists():
        print("Run the integration test first to fetch the tiny test checkpoint:\n"
              "  IMS_RUN_INTEGRATION=1 .venv-ai/Scripts/python -m pytest workers/inference/tests/test_integration_real_engine.py")
        return 2
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="ims-e2e-"))
    env = {**os.environ, "IMS_DATABASE_URL": f"sqlite:///{(tmp / 'e2e.db').as_posix()}",
           "IMS_STORAGE_LOCAL_PATH": str(tmp / "storage"), "IMS_WORKER_TOKEN": TOKEN, "IMS_REDIS_URL": "",
           "IMS_SECRET_KEY": "e2e-secret-key-0123456789abcdef", "IMS_ENVIRONMENT": "development"}
    api_dir = ROOT / "services" / "api"
    subprocess.run([str(BACKEND_PY), "-m", "alembic", "upgrade", "head"], cwd=api_dir, env=env, check=True,
                   capture_output=True)
    step("migrated", db=env["IMS_DATABASE_URL"])
    api = subprocess.Popen([str(BACKEND_PY), "-m", "uvicorn", "app.main:app", "--port", str(PORT)], cwd=api_dir, env=env,
                           stdout=open(tmp / "api.log", "w"), stderr=subprocess.STDOUT)
    worker = None
    try:
        with httpx.Client(timeout=60) as c:
            for _ in range(60):
                try:
                    if c.get(f"http://127.0.0.1:{PORT}/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.5)
            step("api_up")
            wenv = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "ai-engine"), str(ROOT / "workers" / "inference")]),
                    "IMS_ALLOW_CPU": "1", "IMS_SAFETY_REQUIRED": "0"}
            if REAL:
                wenv["IMS_MODELS_DIR"] = str(ROOT / ".models")  # production registry (models.yaml) + real weights
            else:
                wenv.update(IMS_MODELS_DIR=str(TEST_MODELS), IMS_REGISTRY_FILE=str(TEST_MODELS / "test-registry.yaml"))
            worker = subprocess.Popen([str(AI_PY), "-m", "ims_worker.main", "--api-url", f"{API}/workers",
                                       "--worker-token", TOKEN, "--pools", "image,edit", "--location", "cloud",
                                       "--worker-id", "e2e-cpu-worker", "--poll-interval", "1", "--metrics-port", "9411"],
                                      env=wenv, stdout=open(tmp / "worker.log", "w"), stderr=subprocess.STDOUT)
            r = c.post(f"{API}/auth/register", json={"email": "e2e@example.com", "password": "E2ePassw0rd!",
                                                     "full_name": "E2E", "accept_terms": True})
            h = {"Authorization": f"Bearer {r.json()['access_token']}"}
            step("registered")
            # wait for the worker to register & report capabilities
            for _ in range(120):
                ws = c.get(f"{API}/organizations/current/workers", headers=h).json()
                if any(w["status"] in ("online", "unavailable") for w in ws):
                    break
                time.sleep(1)
            step("worker_registered", workers=ws)

            cats = {x["slug"]: x for x in c.get(f"{API}/categories", headers=h).json()}
            r = c.post(f"{API}/generation/generate", headers=h, json={
                "gender": "female", "category_id": cats["indian-ethnic"]["id"], "appearance": {"age": 28},
                "settings": {"num_images": 2, "width": 512, "height": 512, "steps": 10}})  # API minimum is 10 steps
            assert r.status_code == 202, r.text
            job, secs = wait_job(c, h, r.json()["id"])
            step("txt2img", status=job["status"], seconds=round(secs, 1), images=len(job.get("images", [])),
                 error=job.get("error"))
            assert job["status"] == "succeeded" and len(job["images"]) == 2, job
            img = job["images"][0]
            OUT.mkdir(parents=True, exist_ok=True)
            for n, im in enumerate(job["images"]):
                (OUT / f"txt2img_{n}.png").write_bytes(c.get(f"http://127.0.0.1:{PORT}{im['url']}").content)
            raw = c.get(f"http://127.0.0.1:{PORT}{img['url']}").content
            pil = Image.open(io.BytesIO(raw))
            assert pil.size == (512, 512) and pil.info.get("ai_generated") == "true", pil.info
            step("asset_served_with_ai_label", size=list(pil.size), labels={k: v for k, v in pil.info.items()
                                                                           if isinstance(v, str)})

            m = c.post(f"{API}/models", headers=h, json={"name": "E2E Model", "image_ids": [i["id"] for i in job["images"]]})
            assert m.status_code == 201
            step("model_saved", model_code=m.json()["model_code"])

            mask = Image.new("L", (512, 512), 0)
            mask.paste(255, (128, 128, 384, 384))
            buf = io.BytesIO()
            mask.save(buf, "PNG")
            mk = c.post(f"{API}/assets/uploads/mask", headers=h, files={"file": ("m.png", buf.getvalue(), "image/png")}).json()
            for op in ({"operation": "inpaint", "mask_key": mk["key"], "prompt": "gold necklace"},
                       {"operation": "outpaint", "expand": {"left": 64, "right": 64, "top": 0, "bottom": 0}},
                       {"operation": "upscale", "scale": 2}):
                r = c.post(f"{API}/editor/edits", headers=h, json={"image_id": img["id"], "steps": 6, **op})
                assert r.status_code == 202, r.text
                ej, secs = wait_job(c, h, r.json()["id"])
                step(f"edit_{op['operation']}", status=ej["status"], seconds=round(secs, 1),
                     size=[ej["images"][0]["width"], ej["images"][0]["height"]] if ej.get("images") else None,
                     error=ej.get("error"))
                assert ej["status"] == "succeeded"
                (OUT / f"edit_{op['operation']}.png").write_bytes(
                    c.get(f"http://127.0.0.1:{PORT}{ej['images'][0]['url']}").content)

            # identity needs IP-Adapter weights that are not installed: must stay queued with an honest message
            r = c.post(f"{API}/models/{m.json()['id']}/generate", headers=h, json={"scene": "studio"})
            time.sleep(5)
            ij = c.get(f"{API}/generation/jobs/{r.json()['id']}", headers=h).json()
            step("identity_job_without_weights", status=ij["status"], message=ij["message"])
            assert ij["status"] == "queued"
            c.post(f"{API}/generation/jobs/{ij['id']}/cancel", headers=h)

            d = c.get(f"{API}/dashboard", headers=h).json()
            step("dashboard", totals=d["totals"], gpu=d["gpu_status"])
            results["ok"] = True
    except Exception as e:  # noqa: BLE001
        step("FAILED", error=repr(e))
    finally:
        for p in (worker, api):
            if p:
                p.terminate()
        results["logs"] = {"api": str(tmp / "api.log"), "worker": str(tmp / "worker.log")}
        (ROOT / "tests" / "e2e" / ("results-real.json" if REAL else "results.json")).write_text(json.dumps(results, indent=2))
    print("E2E", "PASSED" if results["ok"] else "FAILED", "- logs in", tmp)
    return 0 if results["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
