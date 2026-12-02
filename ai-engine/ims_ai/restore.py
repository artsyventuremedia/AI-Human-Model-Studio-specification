"""Image restoration: denoise + deblock (OpenCV non-local means) + AI face refinement when a face is present."""
from __future__ import annotations

import logging

import numpy as np
from PIL import Image, ImageFilter

from ims_ai.common import Output, ProgressFn, noop_progress
from ims_ai.errors import EngineUnavailable, InvalidInput

log = logging.getLogger("ims_ai.restore")


class Restorer:
    def __init__(self, face_refiner, upscaler):
        self.face, self.up = face_refiner, upscaler

    def restore(self, img: Image.Image, prompt: str = "", seed: int | None = None,
                progress: ProgressFn = noop_progress) -> Output:
        steps = []
        try:
            import cv2
        except ImportError as e:
            raise EngineUnavailable("opencv-python-headless is not installed") from e
        arr = np.asarray(img.convert("RGB"))[:, :, ::-1]
        arr = cv2.fastNlMeansDenoisingColored(arr, None, 5, 5, 7, 21)
        out = Image.fromarray(arr[:, :, ::-1]).filter(ImageFilter.UnsharpMask(radius=1.0, percent=50, threshold=3))
        steps.append("denoise")
        progress(0.3, "Denoised")
        if max(out.size) < 768:
            out = self.up.upscale(out, 2).image
            steps.append("upscale_x2")
        try:
            out = self.face.refine(out, prompt, strength=0.3, seed=seed,
                                   progress=lambda p, m: progress(0.4 + 0.6 * p, "Refining face")).image
            steps.append("face_refine")
        except InvalidInput:
            pass  # no face: nothing to refine
        return Output(out, seed, quality={"restore_steps": steps})
