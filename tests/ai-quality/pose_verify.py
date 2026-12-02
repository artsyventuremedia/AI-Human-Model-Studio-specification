"""Real-weight pose control evaluation (CPU, SD 1.5 + OpenPose ControlNet v1.1 + IP-Adapter identity).

    IMS_MODELS_DIR=.models IMS_ALLOW_CPU=1 .venv-ai/Scripts/python tests/ai-quality/pose_verify.py

For each preset, the code-drawn skeleton (ims_ai.skeletons) conditions the ControlNet while the IP-Adapter keeps the
identity of the reference. Writes skeleton/output pairs + identity scores to tests/ai-quality/identity_tryon/.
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

from PIL import Image, ImageDraw  # noqa: E402

from ims_ai.engine import Engine  # noqa: E402

D = ROOT / "tests" / "ai-quality" / "identity_tryon"
REF = ROOT / "tests" / "ai-quality" / "cpu_verification.png"
NEG = "cartoon, lowres, blurry, deformed, bad anatomy, extra limbs, nude, child, teen, watermark, text"
POSES = ["arms_crossed", "hands_on_hips", "walking"]
W, H = 512, 768


def main() -> int:
    eng = Engine()
    ref = Image.open(REF).convert("RGB")
    report = []
    tiles = []
    for i, pose in enumerate(POSES):
        t = time.time()
        prompt = (f"full body photo of a 30-year-old woman in a navy blazer and white trousers, studio, "
                  f"plain grey background, {pose.replace('_', ' ')}")
        outs, flags = eng.identity.generate(prompt, NEG, [ref], {"identity_strength": 0.6}, width=W, height=H,
                                            steps=20, guidance=6.0, seed=300 + i, n=1, pose_preset=pose)
        img = outs[0].image
        img.save(D / f"pose_{pose}.png")
        row = {"pose": pose, "flags": flags + outs[0].quality.get("flags", []),
               "identity_similarity": outs[0].quality.get("identity_similarity"), "seconds": round(time.time() - t, 1)}
        report.append(row)
        print(json.dumps(row), flush=True)
        tiles.append((eng.pose.skeleton(pose, W, H), img, pose))
    sheet = Image.new("RGB", (len(tiles) * 2 * 256, 384 + 20), "white")
    d = ImageDraw.Draw(sheet)
    for i, (sk, img, pose) in enumerate(tiles):
        sheet.paste(sk.resize((256, 384)), (i * 512, 20))
        sheet.paste(img.resize((256, 384)), (i * 512 + 256, 20))
        d.text((i * 512 + 4, 4), f"{pose}: skeleton -> output", fill="black")
    sheet.save(D / "pose_sheet.png")
    (D / "pose_report.json").write_text(json.dumps(report, indent=2))
    print("REPORT", json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
