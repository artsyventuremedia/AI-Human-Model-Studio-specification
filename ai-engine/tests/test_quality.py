import numpy as np
import pytest
from PIL import Image, ImageDraw

from ims_ai.quality import ciede2000, dominant_colors, garment_fidelity, palette_delta_e, srgb_to_lab, ssim

# Reference pairs from Sharma, Wu & Dalal (2005) CIEDE2000 test data.
SHARMA = [
    ((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485), 2.0425),
    ((50.0, 3.1571, -77.2803), (50.0, 0.0, -82.7485), 2.8615),
    ((50.0, 2.5, 0.0), (50.0, 0.0, -2.5), 4.3065),
    ((50.0, 2.5, 0.0), (73.0, 25.0, -18.0), 27.1492),
    ((60.2574, -34.0099, 36.2677), (60.4626, -34.1751, 39.4387), 1.2644),
    ((22.7233, 20.0904, -46.6940), (23.0331, 14.9730, -42.5619), 2.0373),
]


@pytest.mark.parametrize("lab1,lab2,expected", SHARMA)
def test_ciede2000_reference_values(lab1, lab2, expected):
    assert ciede2000(np.array(lab1), np.array(lab2)) == pytest.approx(expected, abs=1e-3)


def test_srgb_to_lab_white_and_black():
    assert srgb_to_lab([255, 255, 255]) == pytest.approx([100, 0, 0], abs=0.05)
    assert srgb_to_lab([0, 0, 0]) == pytest.approx([0, 0, 0], abs=0.05)


def test_palette_delta_e_same_vs_different():
    red = [{"rgb": [200, 20, 30], "share": 1.0}]
    assert palette_delta_e(red, red) == pytest.approx(0, abs=1e-6)
    blue = [{"rgb": [20, 30, 200], "share": 1.0}]
    assert palette_delta_e(red, blue) > 40


def test_dominant_colors_respects_mask():
    img = Image.new("RGB", (100, 100), (0, 0, 255))
    ImageDraw.Draw(img).rectangle((0, 0, 49, 99), fill=(255, 0, 0))
    mask = Image.new("L", (100, 100), 0)
    ImageDraw.Draw(mask).rectangle((0, 0, 49, 99), fill=255)
    top = dominant_colors(img, mask)[0]
    assert top["rgb"][0] > 200 and top["rgb"][2] < 50


def test_ssim_identity_and_degradation():
    rng = np.random.default_rng(0)
    base = Image.fromarray((rng.random((128, 128)) * 255).astype(np.uint8)).convert("RGB")
    assert ssim(base, base) == pytest.approx(1.0, abs=1e-6)
    noisy = Image.fromarray(np.clip(np.asarray(base, dtype=float) + rng.normal(0, 60, (128, 128, 3)), 0, 255)
                            .astype(np.uint8))
    assert ssim(base, noisy) < 0.9


def _garment(color):
    g = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(g).rectangle((8, 8, 56, 56), fill=color + (255,))
    return g


def test_garment_fidelity_pass_and_color_drift():
    garment = _garment((180, 30, 40))
    profile = {"dominant": dominant_colors(garment)}
    out_ok = Image.new("RGB", (200, 300), (230, 230, 230))
    ImageDraw.Draw(out_ok).rectangle((50, 80, 150, 200), fill=(182, 32, 42))
    mask = Image.new("L", (200, 300), 0)
    ImageDraw.Draw(mask).rectangle((50, 80, 150, 200), fill=255)
    ok = garment_fidelity(out_ok, mask, profile, garment)
    assert ok["passed"] and ok["delta_e"] < 3

    out_bad = Image.new("RGB", (200, 300), (230, 230, 230))
    ImageDraw.Draw(out_bad).rectangle((50, 80, 150, 200), fill=(30, 140, 40))
    bad = garment_fidelity(out_bad, mask, profile, garment)
    assert not bad["passed"] and "garment_color_drift" in bad["flags"]


def test_texture_similarity_is_pose_invariant_but_detects_lost_detail():
    from PIL import ImageFilter

    from ims_ai.quality import texture_signature, texture_similarity

    rng = np.random.default_rng(0)
    stripes = np.zeros((96, 96, 3), np.uint8)
    stripes[:, ::6] = 255  # vertical stripes pattern
    stripes = np.clip(stripes.astype(int) + rng.integers(0, 20, stripes.shape), 0, 255).astype(np.uint8)
    garment = Image.fromarray(stripes)
    shifted = Image.fromarray(np.roll(stripes, 17, axis=1))  # same pattern, different placement (pose change)
    blurred = garment.filter(ImageFilter.GaussianBlur(4))  # pattern lost (broken try-on)
    sig = texture_signature(garment, None)
    assert texture_similarity(sig, texture_signature(shifted, None)) > 0.9
    assert texture_similarity(sig, texture_signature(blurred, None)) < 0.85
