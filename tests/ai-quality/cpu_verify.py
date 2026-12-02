"""Real-output verification on CPU: installs the licensed SD1.5 dev model through the licence-gated installer and
generates ONE 512x512 image through the production ims_ai generation module (no mocks).

    IMS_MODELS_DIR=.models IMS_ALLOW_CPU=1 python tests/ai-quality/cpu_verify.py
Writes tests/ai-quality/cpu_verification.png and cpu_verification.json.
"""
import json
import os
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ai-engine"), str(ROOT / "ai-engine" / "scripts")]
OUT = Path(__file__).resolve().parent
os.environ.setdefault("IMS_ALLOW_CPU", "1")
os.environ.setdefault("IMS_MODELS_DIR", str(ROOT / ".models"))

import install_models  # noqa: E402

from ims_ai.generation import ImageGenerator  # noqa: E402
from ims_ai.labeling import to_labeled_png  # noqa: E402
from ims_ai.registry import Registry  # noqa: E402
from ims_ai.runtime import Runtime  # noqa: E402

report = {"host": platform.platform(), "python": platform.python_version(), "started": time.strftime("%Y-%m-%d %H:%M:%S")}
reg = Registry()
entry = reg.by_name("sd15-dev")
t0 = time.time()
if not entry.installed:
    rec = install_models.install(entry)
    report["install"] = rec
report["install_seconds"] = round(time.time() - t0, 1)

rt = Runtime()
report["device"] = rt.device
report["torch"] = rt.info["torch"]
gen = ImageGenerator(rt, reg)
prompt = ("professional studio portrait photo of a 30-year-old adult woman, corporate attire, soft lighting, "
          "photorealistic, sharp focus")
negative = "cartoon, illustration, lowres, blurry, deformed, nude, child"
last = {"p": 0}


def progress(p, msg):
    if p - last["p"] >= 0.1:
        print(f"{p:.0%} {msg}", flush=True)
        last["p"] = p
    return False


t1 = time.time()
pipe = gen.text2img_pipe()
report["load_seconds"] = round(time.time() - t1, 1)
t2 = time.time()
outs = gen.txt2img(prompt, negative, width=512, height=512, steps=20, guidance=7.0, seed=1234, n=1, progress=progress)
report["generate_seconds"] = round(time.time() - t2, 1)
img = outs[0].image
(OUT / "cpu_verification.png").write_bytes(to_labeled_png(img, {"verification": "cpu", "seed": "1234",
                                                                "model": entry.name}))
import numpy as np  # noqa: E402

arr = np.asarray(img, dtype=float)
report.update(model=entry.name, model_source=entry.source, licence=entry.license, prompt=prompt, seed=1234, steps=20,
              size=list(img.size), pixel_std=round(float(arr.std()), 2), pixel_mean=round(float(arr.mean()), 2),
              finished=time.strftime("%Y-%m-%d %H:%M:%S"))
(OUT / "cpu_verification.json").write_text(json.dumps(report, indent=2, default=str))
print(json.dumps(report, indent=2, default=str))
