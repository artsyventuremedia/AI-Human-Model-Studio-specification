"""Quality evaluation: garment fidelity (CIEDE2000 + SSIM) and identity similarity (CLIP face-crop embeddings).

Pure numpy implementations so metrics work (and are unit-testable) without the GPU stack.
"""
from __future__ import annotations

import logging

import numpy as np
from PIL import Image

from ims_ai.errors import EngineUnavailable

log = logging.getLogger("ims_ai.quality")


# ---------------------------------------------------------------- colour science
def srgb_to_lab(rgb) -> np.ndarray:
    """sRGB (0-255, shape (...,3)) -> CIELAB (D65)."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124564, 0.3575761, 0.1804375],
                  [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    L = 116 * f[..., 1] - 16
    a = 500 * (f[..., 0] - f[..., 1])
    b = 200 * (f[..., 1] - f[..., 2])
    return np.stack([L, a, b], axis=-1)


def ciede2000(lab1, lab2) -> np.ndarray:
    """CIEDE2000 colour difference (Sharma et al. 2005)."""
    L1, a1, b1 = np.moveaxis(np.asarray(lab1, dtype=np.float64), -1, 0)
    L2, a2, b2 = np.moveaxis(np.asarray(lab2, dtype=np.float64), -1, 0)
    C1, C2 = np.hypot(a1, b1), np.hypot(a2, b2)
    Cbar = (C1 + C2) / 2
    G = 0.5 * (1 - np.sqrt(Cbar**7 / (Cbar**7 + 25**7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    dLp = L2 - L1
    dCp = C2p - C1p
    dhp = h2p - h1p
    dhp = np.where(C1p * C2p == 0, 0, np.where(dhp > 180, dhp - 360, np.where(dhp < -180, dhp + 360, dhp)))
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dhp / 2))
    Lbp = (L1 + L2) / 2
    Cbp = (C1p + C2p) / 2
    hsum = h1p + h2p
    hbp = np.where(C1p * C2p == 0, hsum,
                   np.where(np.abs(h1p - h2p) <= 180, hsum / 2, np.where(hsum < 360, (hsum + 360) / 2, (hsum - 360) / 2)))
    T = (1 - 0.17 * np.cos(np.radians(hbp - 30)) + 0.24 * np.cos(np.radians(2 * hbp))
         + 0.32 * np.cos(np.radians(3 * hbp + 6)) - 0.20 * np.cos(np.radians(4 * hbp - 63)))
    dtheta = 30 * np.exp(-(((hbp - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cbp**7 / (Cbp**7 + 25**7))
    Sl = 1 + 0.015 * (Lbp - 50) ** 2 / np.sqrt(20 + (Lbp - 50) ** 2)
    Sc = 1 + 0.045 * Cbp
    Sh = 1 + 0.015 * Cbp * T
    Rt = -np.sin(np.radians(2 * dtheta)) * Rc
    return np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh))


def dominant_colors(img: Image.Image, mask: Image.Image | None = None, k: int = 5) -> list[dict]:
    rgba = img.convert("RGBA")
    rgba.thumbnail((256, 256))
    px = np.asarray(rgba)
    if mask is not None:
        m = np.asarray(mask.convert("L").resize(rgba.size)) > 127
    else:
        m = px[..., 3] > 128
    sel = px[..., :3][m] if m.any() else px[..., :3].reshape(-1, 3)
    strip = Image.fromarray(sel.reshape(1, -1, 3).astype(np.uint8), "RGB")
    pal = strip.quantize(colors=k, method=Image.Quantize.MEDIANCUT)
    counts = sorted(pal.getcolors() or [], reverse=True)
    palette = pal.getpalette() or []
    total = sum(c for c, _ in counts) or 1
    return [{"rgb": palette[i * 3:i * 3 + 3], "share": round(c / total, 4)} for c, i in counts]


def palette_delta_e(reference: list[dict], candidate: list[dict]) -> float:
    """Share-weighted mean of each reference colour's nearest CIEDE2000 distance in the candidate palette."""
    if not reference or not candidate:
        return float("nan")
    ref_lab = srgb_to_lab([c["rgb"] for c in reference])
    cand_lab = srgb_to_lab([c["rgb"] for c in candidate])
    d = ciede2000(ref_lab[:, None, :], cand_lab[None, :, :])
    nearest = d.min(axis=1)
    w = np.array([c["share"] for c in reference], dtype=np.float64)
    return float((nearest * w).sum() / max(w.sum(), 1e-9))


# ---------------------------------------------------------------- structure
def ssim(img1: Image.Image, img2: Image.Image, size: int = 256) -> float:
    """Mean SSIM on grayscale images resized to size x size (gaussian window, sigma 1.5)."""
    a = np.asarray(img1.convert("L").resize((size, size), Image.BICUBIC), dtype=np.float64)
    b = np.asarray(img2.convert("L").resize((size, size), Image.BICUBIC), dtype=np.float64)
    C1, C2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    r = np.arange(-5, 6)
    g = np.exp(-(r**2) / (2 * 1.5**2))
    g /= g.sum()

    def blur(x):
        x = np.apply_along_axis(lambda v: np.convolve(v, g, mode="same"), 0, x)
        return np.apply_along_axis(lambda v: np.convolve(v, g, mode="same"), 1, x)

    mu_a, mu_b = blur(a), blur(b)
    s_a = blur(a * a) - mu_a**2
    s_b = blur(b * b) - mu_b**2
    s_ab = blur(a * b) - mu_a * mu_b
    m = ((2 * mu_a * mu_b + C1) * (2 * s_ab + C2)) / ((mu_a**2 + mu_b**2 + C1) * (s_a + s_b + C2))
    return float(m[5:-5, 5:-5].mean())


def crop_to_mask(img: Image.Image, mask: Image.Image) -> Image.Image:
    bbox = mask.convert("L").point(lambda v: 255 if v > 127 else 0).getbbox()
    return img.crop(bbox) if bbox else img


def garment_fidelity(output: Image.Image, garment_mask: Image.Image | None, garment_profile: dict | None,
                     garment_image: Image.Image | None, max_delta_e: float = 12.0, min_ssim: float = 0.25) -> dict:
    """Compare the generated garment region with the uploaded product."""
    region_palette = dominant_colors(output, garment_mask)
    ref_palette = (garment_profile or {}).get("dominant") or (dominant_colors(garment_image) if garment_image else [])
    de = palette_delta_e(ref_palette, region_palette)
    s = None
    if garment_image is not None and garment_mask is not None:
        s = ssim(crop_to_mask(garment_image.convert("RGB"), garment_image.getchannel("A")
                              if garment_image.mode == "RGBA" else Image.new("L", garment_image.size, 255)),
                 crop_to_mask(output.convert("RGB"), garment_mask))
    flags = []
    if not np.isnan(de) and de > max_delta_e:
        flags.append("garment_color_drift")
    if s is not None and s < min_ssim:
        flags.append("garment_structure_drift")
    return {"delta_e": None if np.isnan(de) else round(de, 2), "ssim": None if s is None else round(s, 3),
            "passed": not flags, "flags": flags}


# ---------------------------------------------------------------- identity
class IdentityScorer:
    """Cosine similarity of CLIP image embeddings of detected face crops (commercial-safe approximation).

    Scores are relative: compare against qc.identity_min_similarity calibrated on your own approved references."""

    def __init__(self, runtime, registry, face_detector):
        self.runtime, self.registry, self.faces = runtime, registry, face_detector
        self._model = None

    def _load(self):
        entry = self.registry.resolve("face_similarity")
        from transformers import CLIPImageProcessor, CLIPVisionModelWithProjection

        def loader():
            model = CLIPVisionModelWithProjection.from_pretrained(entry.path, use_safetensors=True)
            return model.to(self.runtime.device), CLIPImageProcessor.from_pretrained(entry.path)

        return self.runtime.get("clip_face_similarity", loader, est_gb=2.5)

    def embed(self, img: Image.Image) -> np.ndarray | None:
        crop = self.faces.largest_face_crop(img)
        if crop is None:
            return None
        model, proc = self._load()
        torch = self.runtime.torch
        with torch.no_grad():
            inputs = proc(images=crop, return_tensors="pt").to(self.runtime.device)
            emb = model(**inputs).image_embeds[0].float().cpu().numpy()
        return emb / (np.linalg.norm(emb) + 1e-9)

    def similarity(self, candidate: Image.Image, references: list[Image.Image]) -> float | None:
        try:
            c = self.embed(candidate)
            refs = [e for e in (self.embed(r) for r in references) if e is not None]
        except EngineUnavailable as e:
            log.warning("identity scoring unavailable: %s", e.reason)
            return None
        if c is None or not refs:
            return None
        return float(np.mean([float(c @ r) for r in refs]))
