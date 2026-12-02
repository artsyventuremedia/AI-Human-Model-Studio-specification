"""Real-weight evaluation of identity consistency and virtual try-on (CPU, SD 1.5 dev base + IP-Adapter Plus).

    IMS_MODELS_DIR=.models IMS_ALLOW_CPU=1 .venv-ai/Scripts/python tests/ai-quality/identity_tryon_verify.py

Identity: the same 3 scene/outfit prompts are generated WITH identity conditioning (IP-Adapter Plus Face on the
reference) and WITHOUT it (baseline, same seeds). Each output's face is scored against the reference with the
production IdentityScorer (CLIP ViT-H face-crop similarity). Consistency is shown by the score gap, not assumed.

Try-on: a garment product image is generated, then fitted onto an identity output via the production TryOnEngine
(segmentation mask + inpaint + IP-Adapter garment conditioning) and scored with the garment-fidelity QC (CIEDE2000).

Outputs + report: tests/ai-quality/identity_tryon/.
"""
import json
import os
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ai-engine"))
os.environ.setdefault("IMS_MODELS_DIR", str(ROOT / ".models"))
os.environ.setdefault("IMS_ALLOW_CPU", "1")
os.environ.setdefault("IMS_SAFETY_REQUIRED", "0")  # NSFW classifier not installed on this dev host

from PIL import Image  # noqa: E402

from ims_ai.engine import Engine  # noqa: E402

OUT = ROOT / "tests" / "ai-quality" / "identity_tryon"
OUT.mkdir(parents=True, exist_ok=True)
REF = ROOT / "tests" / "ai-quality" / "cpu_verification.png"
NEG = ("cartoon, illustration, lowres, blurry, deformed, extra fingers, bad anatomy, nude, child, teen, "
       "watermark, text")
SCENES = [
    ("hotel", "photo of a 30-year-old woman in an elegant red evening gown, luxury hotel lobby, soft warm light"),
    ("street", "photo of a 30-year-old woman in a denim jacket, city street, daylight, street style photography"),
    ("office", "photo of a 30-year-old woman in a grey business suit, modern office, window light, headshot"),
]
SIZE, STEPS, SEED0 = 512, 20, 2026


def main() -> int:
    t0 = time.time()
    eng = Engine()
    for jt in ("identity", "tryon"):
        print(jt, "->", eng.job_type_status(jt))
    ref = Image.open(REF).convert("RGB")
    ident = {"identity_strength": 0.7, "model_code": "HM-VERIFY"}
    report = {"reference": str(REF.relative_to(ROOT)), "size": SIZE, "steps": STEPS, "identity": [], "tryon": None}

    for i, (name, prompt) in enumerate(SCENES):
        seed = SEED0 + i
        t = time.time()
        outs, flags = eng.identity.generate(prompt, NEG, [ref], ident, width=SIZE, height=SIZE, steps=STEPS,
                                            guidance=6.0, seed=seed, n=1, quality_mode="balanced")
        with_id = outs[0]
        with_id.image.save(OUT / f"identity_{name}.png")
        t_id = time.time() - t
        t = time.time()
        base = eng.generator.txt2img(prompt, NEG, width=SIZE, height=SIZE, steps=STEPS, guidance=6.0, seed=seed, n=1)[0]
        base.image.save(OUT / f"baseline_{name}.png")
        s_base = eng.scorer.similarity(base.image, [ref])
        row = {"scene": name, "seed": seed, "identity_similarity": with_id.quality.get("identity_similarity"),
               "baseline_similarity": s_base, "flags": with_id.quality.get("flags", []) + flags,
               "seconds_identity": round(t_id, 1), "seconds_baseline": round(time.time() - t, 1)}
        report["identity"].append(row)
        print(json.dumps(row), flush=True)

    scored = [r for r in report["identity"] if r["identity_similarity"] is not None and r["baseline_similarity"] is not None]
    if scored:
        report["identity_mean"] = round(sum(r["identity_similarity"] for r in scored) / len(scored), 4)
        report["baseline_mean"] = round(sum(r["baseline_similarity"] for r in scored) / len(scored), 4)
        report["identity_gain"] = round(report["identity_mean"] - report["baseline_mean"], 4)

    # ---- try-on: garment product photo -> fit onto the hotel identity image (outfit replacement path)
    t = time.time()
    garment = eng.generator.txt2img("product photo of a plain emerald green silk blouse, flat lay, isolated on pure "
                                    "white background, studio lighting", NEG + ", person, model, mannequin",
                                    width=SIZE, height=SIZE, steps=STEPS, guidance=6.0, seed=77, n=1)[0].image
    garment.save(OUT / "garment_product.png")
    person = Image.open(OUT / "identity_hotel.png").convert("RGB")
    outs, flags = eng.tryon.tryon(garment, "top", "photo of a woman wearing the emerald green silk blouse",
                                  NEG, base_person=person, references=[ref], identity=ident, width=SIZE, height=SIZE,
                                  steps=STEPS, guidance=6.0, seed=77, n=1)
    outs[0].image.save(OUT / "tryon_result.png")
    report["tryon"] = {"garment": outs[0].quality.get("garment"), "flags": outs[0].quality.get("flags", []) + flags,
                       "seconds": round(time.time() - t, 1)}
    print(json.dumps(report["tryon"]), flush=True)
    report["total_seconds"] = round(time.time() - t0, 1)
    (OUT / "report.json").write_text(json.dumps(report, indent=2))
    print("REPORT", json.dumps({k: report.get(k) for k in ("identity_mean", "baseline_mean", "identity_gain")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
