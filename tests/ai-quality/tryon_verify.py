"""Real-weight virtual try-on evaluation (CPU, SD 1.5 dev stack).

    IMS_MODELS_DIR=.models IMS_ALLOW_CPU=1 .venv-ai/Scripts/python tests/ai-quality/tryon_verify.py

Garment: the denim jacket worn in identity_street.png, cut out with the production cloth-parsing segmenter.
Person: identity_office.png (same fictional identity, grey suit). The production TryOnEngine replaces the suit jacket
with the denim jacket (outfit replacement path). Reported:
  * garment fidelity QC (CIEDE2000 colour difference + SSIM) - the production gate
  * identity similarity of the result to the reference (face must be preserved)
  * face pixels unchanged (the face is excluded from the garment mask by design)
Outputs + report: tests/ai-quality/identity_tryon/tryon_v2_*.png, tryon_v2_report.json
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
os.environ.setdefault("IMS_SAFETY_REQUIRED", "0")

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from ims_ai.engine import Engine  # noqa: E402

D = ROOT / "tests" / "ai-quality" / "identity_tryon"
REF = ROOT / "tests" / "ai-quality" / "cpu_verification.png"
NEG = "cartoon, lowres, blurry, deformed, bad anatomy, nude, child, teen, watermark, text"


def main() -> int:
    t0 = time.time()
    eng = Engine()
    print("tryon ->", eng.job_type_status("tryon"), flush=True)
    ref = Image.open(REF).convert("RGB")
    street = Image.open(D / "identity_street.png").convert("RGB")
    person = Image.open(D / "identity_office.png").convert("RGB")

    # 1. garment cut-out from a real photo via cloth parsing (upper-body garment) on a white background
    gmask = eng.segmenter.garment_mask(street, "outerwear")
    garment = Image.new("RGBA", street.size, (0, 0, 0, 0))
    garment.paste(street.convert("RGBA"), mask=gmask)
    bbox = gmask.getbbox()
    garment = garment.crop(bbox)
    garment.save(D / "tryon_v2_garment.png")
    pmask = eng.segmenter.garment_mask(person, "outerwear")
    pmask_faces = eng.segmenter.exclude_regions(pmask, eng.scorer.faces.detect(person))
    pmask_faces.save(D / "tryon_v2_mask.png")

    # 2. production try-on (outfit replacement on an existing identity image)
    outs, flags = eng.tryon.tryon(garment, "outerwear", "photo of a woman wearing a blue denim jacket, office",
                                  NEG, base_person=person, references=[ref], identity={"identity_strength": 0.7},
                                  width=person.width, height=person.height, steps=25, guidance=6.0, seed=11, n=1)
    out = outs[0]
    out.image.save(D / "tryon_v2_result.png")

    # 3. measurements
    faces = eng.scorer.faces.detect(person)
    face_unchanged = None
    if faces:
        x, y, w, h = faces[0]
        a = np.asarray(person)[y:y + h, x:x + w].astype(int)
        b = np.asarray(out.image.convert("RGB").resize(person.size))[y:y + h, x:x + w].astype(int)
        face_unchanged = float(np.abs(a - b).mean())
    report = {
        "garment_qc": out.quality.get("garment"),
        "flags": out.quality.get("flags", []) + flags,
        "identity_similarity_result": eng.scorer.similarity(out.image, [ref]),
        "identity_similarity_input": eng.scorer.similarity(person, [ref]),
        "face_mean_abs_pixel_change": face_unchanged,
        "mask_fraction": round(float((np.asarray(pmask_faces) > 0).mean()), 3),
        "seconds": round(time.time() - t0, 1),
    }
    (D / "tryon_v2_report.json").write_text(json.dumps(report, indent=2))
    print("REPORT", json.dumps(report), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
