"""Integration: REAL diffusers pipelines through the REAL ims_ai Engine and worker handlers.

Uses `hf-internal-testing/tiny-sdxl-pipe` (SDXL architecture, randomly-initialised, a few MB, safetensors).
Its outputs are noise. This test proves the production code paths (loading, scheduler, txt2img/img2img/
inpaint/outpaint/relight/upscale/variation, labelling, upload metadata, capability reporting) execute
correctly. It does NOT measure image quality.

The tiny checkpoint is registered ONLY in a temporary test registry, never in model-registry/models.yaml.

Run:  IMS_RUN_INTEGRATION=1 pytest workers/inference/tests/test_integration_real_engine.py
"""
import io
import json
import os
from pathlib import Path

import pytest
from conftest import FakeClient, make_job
from PIL import Image

pytestmark = pytest.mark.skipif(os.environ.get("IMS_RUN_INTEGRATION") != "1",
                                reason="set IMS_RUN_INTEGRATION=1 (downloads a ~10 MB test checkpoint)")

TINY_REPO = "hf-internal-testing/tiny-sdxl-pipe"
CACHE = Path(os.environ.get("IMS_TEST_MODELS_DIR", Path(__file__).resolve().parents[3] / ".models-test"))


@pytest.fixture(scope="module")
def engine():
    os.environ["IMS_MODELS_DIR"] = str(CACHE)
    os.environ["IMS_ALLOW_CPU"] = "1"
    os.environ["IMS_SAFETY_REQUIRED"] = "0"  # NSFW classifier not downloaded in this test (fail-open only here)
    target = CACHE / "tiny-sdxl-test"
    if not (target / ".ims_installed.json").exists():
        from huggingface_hub import snapshot_download

        snapshot_download(TINY_REPO, local_dir=str(target), allow_patterns=["*.json", "*.txt", "*.safetensors"])
        (target / ".ims_installed.json").write_text(json.dumps({"source": TINY_REPO, "test_only": True}))
    reg_file = CACHE / "test-registry.yaml"
    reg_file.write_text(
        "models:\n"
        "  - name: tiny-sdxl-test\n    task: base\n    source: " + TINY_REPO + "\n"
        "    license: test-only\n    commercial_use: allowed\n    approved: true\n"
        "    hardware: {min_vram_gb: 1}\n    install_config: {}\n", encoding="utf-8")
    from ims_ai.engine import Engine
    from ims_ai.registry import Registry
    from ims_ai.runtime import Runtime

    return Engine(runtime=Runtime(), registry=Registry(reg_file))


def _run(engine, job_type, **params):
    from ims_worker.handlers import JobContext, handle

    client = FakeClient()
    client.files["src"] = Image.new("RGB", (64, 64), (120, 90, 80))
    mask = Image.new("L", (64, 64), 0)
    mask.paste(255, (16, 16, 48, 48))
    client.files["mask"] = mask
    res = handle(JobContext(client, make_job(job_type, width=64, height=64, steps=2, num_images=1, **params)), engine)
    return res, client


def _assert_images(client, n, size=None):
    from ims_ai.labeling import read_png_labels

    imgs = [u for u in client.uploads if u["meta"]["kind"] == "image"]
    assert len(imgs) == n
    for u in imgs:
        im = Image.open(io.BytesIO(u["data"]))
        if size:
            assert im.size == size
        assert read_png_labels(u["data"])["ai_generated"] == "true"


def test_capabilities_reflect_installed_weights(engine):
    caps, missing = engine.capabilities(["image", "edit"])
    assert {"txt2img", "img2img", "variation", "inpaint", "outpaint", "relight", "upscale"} <= set(caps)
    # identity needs IP-Adapter weights, which are not installed -> honestly unavailable
    assert "identity" in missing and "photoshoot" in missing


def test_txt2img_real_pipeline(engine):
    res, client = _run(engine, "txt2img")
    _assert_images(client, 1, (64, 64))
    assert client.progress_calls  # step callbacks fired from the real scheduler loop


def test_img2img_and_variation(engine):
    _, c1 = _run(engine, "img2img", strength=0.6, inputs={"source_key": "src"})
    _assert_images(c1, 1)
    _, c2 = _run(engine, "variation", inputs={"source_key": "src"})
    _assert_images(c2, 1)


def test_inpaint_outpaint_relight_upscale(engine):
    _, c = _run(engine, "inpaint", inputs={"source_key": "src", "mask_key": "mask"})
    _assert_images(c, 1)
    _, c = _run(engine, "outpaint", inputs={"source_key": "src"},
                extra={"expand": {"left": 16, "right": 16, "top": 0, "bottom": 0}})
    _assert_images(c, 1)
    out = Image.open(io.BytesIO(c.uploads[0]["data"]))
    assert out.width > out.height  # canvas actually expanded
    _, c = _run(engine, "relight", inputs={"source_key": "src"}, extra={"lighting": "rim"})
    _assert_images(c, 1)
    _, c = _run(engine, "upscale", inputs={"source_key": "src"}, extra={"scale": 2})
    _assert_images(c, 1, (128, 128))


def test_remove_object_face_refine_restore(engine):
    _, c = _run(engine, "remove_object", inputs={"source_key": "src", "mask_key": "mask"})
    _assert_images(c, 1)
    from ims_ai.errors import InvalidInput

    with pytest.raises(InvalidInput, match="No face detected"):  # real OpenCV detector, face-less input
        _run(engine, "face_refine", inputs={"source_key": "src"})
    _, c = _run(engine, "restore", inputs={"source_key": "src"})
    _assert_images(c, 1)


def test_segmentation_dependent_jobs_report_unavailable(engine):
    for jt in ("replace_background", "remove_background", "product_cutout", "color_variation", "tryon"):
        ok, why = engine.job_type_status(jt)
        assert not ok and why, (jt, why)  # unavailable with an explicit reason (missing weights or packages)
