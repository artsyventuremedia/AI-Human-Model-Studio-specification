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


_LBP_OFFSETS = [(-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1)]


def texture_signature(img: Image.Image, mask: Image.Image | None, bins: int = 12) -> tuple:
    """Pose-invariant texture descriptor of a masked region: magnitude-weighted gradient-orientation histogram,
    8-neighbour local-binary-pattern histogram and edge density. Captures pattern, print, weave and stitching
    without requiring the garment to be pixel-aligned with the product photo."""
    a = np.asarray(img.convert("L"), dtype=np.float32) / 255.0
    if mask is not None:
        # Measure the fabric interior only: the silhouette outline is shape, not texture (erode ~3 px).
        from PIL import ImageFilter

        m = np.asarray(mask.convert("L").resize(img.size).filter(ImageFilter.MinFilter(7))) > 127
        if not m.any():
            m = np.asarray(mask.convert("L").resize(img.size)) > 127
    else:
        m = np.ones_like(a, dtype=bool)
    gy, gx = np.gradient(a)
    mag = np.hypot(gx, gy)
    ang = np.arctan2(gy, gx) % np.pi
    edges = m & (mag > 0.02)
    h_or, _ = np.histogram(ang[edges], bins=bins, range=(0, np.pi), weights=mag[edges])
    c = a[1:-1, 1:-1]
    code = np.zeros_like(c, dtype=np.int32)
    for k, (dy, dx) in enumerate(_LBP_OFFSETS):
        code |= (a[1 + dy:a.shape[0] - 1 + dy, 1 + dx:a.shape[1] - 1 + dx] >= c).astype(np.int32) << k
    h_lbp = np.bincount(code[m[1:-1, 1:-1]].ravel(), minlength=256).astype(float)
    density = edges.sum() / max(1, m.sum())
    return h_or / (h_or.sum() + 1e-9), h_lbp / (h_lbp.sum() + 1e-9), float(density)


def texture_similarity(a: tuple, b: tuple) -> float:
    """0..1 (histogram intersections + edge-density agreement)."""
    (oa, la, da), (ob, lb, db) = a, b
    flat_a, flat_b = oa.sum() < 1e-6, ob.sum() < 1e-6
    if flat_a and flat_b:  # both plain/untextured (e.g. a solid-colour tee): orientation and density agree
        orient, dens = 1.0, 1.0
    else:
        orient = 0.0 if (flat_a or flat_b) else float(np.minimum(oa, ob).sum())
        dens = 1.0 - abs(da - db) / max(da, db, 1e-6)
    return float(0.4 * orient + 0.4 * np.minimum(la, lb).sum() + 0.2 * dens)


def garment_fidelity(output: Image.Image, garment_mask: Image.Image | None, garment_profile: dict | None,
                     garment_image: Image.Image | None, max_delta_e: float = 12.0, min_texture: float = 0.85) -> dict:
    """Compare the generated garment region with the uploaded product.

    Gates: colour (CIEDE2000 between dominant palettes) and texture (alignment-free signature). Pixel-aligned SSIM
    is reported for information only: a garment worn on a posed body is never aligned with its flat product photo,
    so SSIM flags nearly every valid try-on. min_texture=0.85 is a provisional threshold calibrated on a small
    sample (correct 0.90 vs wrong-garment 0.81 / broken 0.60) - recalibrate on your own catalogue."""
    region_palette = dominant_colors(output, garment_mask)
    ref_palette = (garment_profile or {}).get("dominant") or (dominant_colors(garment_image) if garment_image else [])
    de = palette_delta_e(ref_palette, region_palette)
    s = tex = None
    if garment_image is not None and garment_mask is not None:
        g_alpha = (garment_image.getchannel("A") if garment_image.mode == "RGBA"
                   else Image.new("L", garment_image.size, 255))
        s = ssim(crop_to_mask(garment_image.convert("RGB"), g_alpha), crop_to_mask(output.convert("RGB"), garment_mask))
        tex = texture_similarity(texture_signature(garment_image, g_alpha), texture_signature(output, garment_mask))
    flags = []
    if not np.isnan(de) and de > max_delta_e:
        flags.append("garment_color_drift")
    if tex is not None and tex < min_texture:
        flags.append("garment_texture_drift")
    return {"delta_e": None if np.isnan(de) else round(de, 2),
            "texture_similarity": None if tex is None else round(tex, 3),
            "ssim": None if s is None else round(s, 3),  # informational only
            "passed": not flags, "flags": flags}


# ---------------------------------------------------------------- identity
class IdentityScorer:
    """Cosine similarity of CLIP image embeddings of detected face crops (commercial-safe approximation).

    Scores are relative: compare against qc.identity_min_similarity calibrated on your own approved references."""

    def __init__(self, runtime, registry, face_detector):
        self.runtime, self.registry, self.faces = runtime, registry, face_detector
        self._model = None

    def _encoder_path(self):
        """Dedicated CLIP ViT-H entry if installed; otherwise reuse the IP-Adapter's image encoder, which is the same
        CLIP ViT-H/14 vision tower (avoids a duplicate multi-GB download)."""
        try:
            e = self.registry.resolve("face_similarity")
            return e.path, True
        except EngineUnavailable as primary:
            for task in ("identity", "identity_dev"):
                try:
                    e = self.registry.resolve(task)
                except EngineUnavailable:
                    continue
                folder = e.install_config.get("image_encoder_folder")
                if folder and (e.path / folder / "config.json").exists():
                    return e.path / folder, False
            raise primary

    def _load(self):
        path, has_processor = self._encoder_path()
        from transformers import CLIPImageProcessor, CLIPVisionModelWithProjection

        def loader():
            model = CLIPVisionModelWithProjection.from_pretrained(path, use_safetensors=True)
            # IP-Adapter encoder folders ship no preprocessor config; CLIPImageProcessor defaults are the standard
            # CLIP 224px resize/center-crop + OpenAI mean/std used by ViT-H/14.
            proc = CLIPImageProcessor.from_pretrained(path) if has_processor else CLIPImageProcessor()
            return model.to(self.runtime.device), proc

        return self.runtime.get(f"clip_face_similarity:{path}", loader, est_gb=2.5)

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
