"""Segmentation: background removal (rembg U^2-Net) and garment-region masks.

Garment masks use a person-silhouette + body-proportion heuristic. A licensed human-parsing model can be plugged
in via the registry task `human_parsing` (not bundled: the common LIP/ATR parsers are non-commercial)."""
from __future__ import annotations

import logging

import numpy as np
from PIL import Image, ImageFilter

from ims_ai.errors import EngineUnavailable

log = logging.getLogger("ims_ai.segmentation")

# Vertical extent of garment classes as fractions of the person's bounding-box height (head at 0.0).
GARMENT_REGIONS = {
    "top": (0.17, 0.55), "outerwear": (0.15, 0.62), "kurta": (0.17, 0.75), "dress": (0.17, 0.88),
    "saree": (0.17, 0.97), "ethnic": (0.17, 0.97), "suit": (0.15, 0.97), "bottom": (0.47, 0.97),
    "footwear": (0.90, 1.0), "jewellery": (0.10, 0.30), "accessory": (0.10, 0.60), "bag": (0.30, 0.75),
    "eyewear": (0.05, 0.14),
}


class Segmenter:
    def __init__(self, registry):
        self.reg = registry
        self._session = None

    def _rembg(self):
        if self._session is None:
            entry = self.reg.resolve("segmentation") if self.reg.for_task("segmentation") else None
            if entry is None:
                raise EngineUnavailable("No segmentation model registered")
            try:
                from rembg import new_session
            except ImportError as e:
                raise EngineUnavailable("rembg is not installed on this worker") from e
            self._session = new_session("u2net")
        return self._session

    def remove_background(self, img: Image.Image) -> Image.Image:
        from rembg import remove

        out = remove(img.convert("RGBA"), session=self._rembg())
        return out if isinstance(out, Image.Image) else Image.open(out)

    def person_mask(self, img: Image.Image) -> Image.Image:
        return self.remove_background(img).getchannel("A").point(lambda v: 255 if v > 127 else 0)

    @staticmethod
    def garment_mask_from_person(person: Image.Image, category: str, dilate: int = 15) -> Image.Image:
        """Intersect the person silhouette with the band where this garment class sits; dilate for loose fits."""
        m = np.asarray(person.convert("L")) > 127
        ys, xs = np.nonzero(m)
        if len(ys) == 0:
            raise EngineUnavailable("No person detected in the image for garment placement")
        top, bottom = ys.min(), ys.max()
        h = bottom - top
        lo, hi = GARMENT_REGIONS.get(category, GARMENT_REGIONS["top"])
        band = np.zeros_like(m)
        band[int(top + lo * h):int(top + hi * h) + 1, :] = True
        mask = Image.fromarray(((m & band) * 255).astype(np.uint8), "L")
        if dilate:
            mask = mask.filter(ImageFilter.MaxFilter(dilate | 1))
        return mask

    def garment_mask(self, img: Image.Image, category: str) -> Image.Image:
        return self.garment_mask_from_person(self.person_mask(img), category)

    def background_mask(self, img: Image.Image) -> Image.Image:
        person = self.person_mask(img).filter(ImageFilter.MaxFilter(5))
        return person.point(lambda v: 0 if v > 127 else 255)
