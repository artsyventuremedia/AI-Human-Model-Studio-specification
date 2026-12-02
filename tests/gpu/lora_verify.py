"""LoRA identity training acceptance (CUDA + SDXL required).

Trains an identity LoRA on 4 reference images of one fictional identity (the outputs of identity_tryon_verify.py
plus the reference portrait), then generates a new scene with IP-Adapter + LoRA and compares identity similarity
against IP-Adapter alone. Writes tests/gpu/results/lora_report.json.
"""
import json
import os
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ai-engine"))
from PIL import Image  # noqa: E402

from ims_ai.engine import Engine  # noqa: E402

D = ROOT / "tests" / "ai-quality" / "identity_tryon"
OUT = ROOT / "tests" / "gpu" / "results"
OUT.mkdir(parents=True, exist_ok=True)
NEG = "cartoon, lowres, blurry, deformed, bad anatomy, nude, child, teen, watermark, text"


def main() -> int:
    eng = Engine()
    ok, why = eng.job_type_status("lora_training")
    if not ok:
        print("LoRA training unavailable on this host:", why)
        (OUT / "lora_report.json").write_text(json.dumps({"available": False, "reason": why}, indent=2))
        return 1
    refs = [Image.open(ROOT / "tests" / "ai-quality" / "cpu_verification.png").convert("RGB")]
    refs += [Image.open(D / f"identity_{n}.png").convert("RGB") for n in ("office", "hotel", "street")]
    t = time.time()
    res = eng.trainer.train(refs, trigger_word="hm_verify", gender="female", steps=800, rank=16, resolution=1024)
    train_s = time.time() - t
    prompt = "photo of a 30-year-old woman in a white linen dress on a beach at sunset"
    ident = {"identity_strength": 0.7, "model_code": "HM-VERIFY", "lora_scale": 0.8}
    plain, _ = eng.identity.generate(prompt, NEG, refs[:1], ident, width=1024, height=1024, steps=30, guidance=6.0,
                                     seed=5, n=1)
    with_lora, _ = eng.identity.generate("hm_verify " + prompt, NEG, refs[:1], ident, width=1024, height=1024,
                                         steps=30, guidance=6.0, seed=5, n=1, lora_local_path=res["path"])
    plain[0].image.save(OUT / "lora_off.png")
    with_lora[0].image.save(OUT / "lora_on.png")
    report = {"available": True, "train": res, "train_seconds": round(train_s, 1),
              "similarity_ip_adapter_only": plain[0].quality.get("identity_similarity"),
              "similarity_ip_adapter_plus_lora": with_lora[0].quality.get("identity_similarity")}
    (OUT / "lora_report.json").write_text(json.dumps(report, indent=2))
    print("REPORT", json.dumps(report))
    return 0


if __name__ == "__main__":
    os.environ.setdefault("IMS_SAFETY_REQUIRED", "1")
    sys.exit(main())
