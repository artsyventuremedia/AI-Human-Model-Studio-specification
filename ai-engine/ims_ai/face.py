"""Face detection (OpenCV Haar cascade, BSD licence) and face/hair refinement via crop -> inpaint -> paste."""
from __future__ import annotations

import logging

import numpy as np
from PIL import Image, ImageDraw

from ims_ai.common import Output, ProgressFn, feather, noop_progress
from ims_ai.errors import EngineUnavailable, InvalidInput

log = logging.getLogger("ims_ai.face")


class FaceDetector:
    def __init__(self):
        self._cascade = None

    def _load(self):
        if self._cascade is None:
            try:
                import cv2
            except ImportError as e:
                raise EngineUnavailable("opencv-python-headless is not installed") from e
            if not hasattr(cv2, "CascadeClassifier"):
                raise EngineUnavailable(f"OpenCV {cv2.__version__} has no CascadeClassifier; install opencv-python-headless<5")
            self._cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        return self._cascade

    def detect(self, img: Image.Image) -> list[tuple[int, int, int, int]]:
        """Return face boxes (x, y, w, h), largest first."""
        cascade = self._load()
        gray = np.asarray(img.convert("L"))
        min_side = max(24, min(img.size) // 20)
        faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(min_side, min_side))
        return sorted([tuple(int(v) for v in f) for f in faces], key=lambda b: b[2] * b[3], reverse=True)

    def largest_face_crop(self, img: Image.Image, margin: float = 0.35) -> Image.Image | None:
        try:
            boxes = self.detect(img)
        except EngineUnavailable:
            return None
        if not boxes:
            return None
        return img.crop(expand_box(boxes[0], margin, img.size))


def expand_box(box, margin: float, size) -> tuple[int, int, int, int]:
    x, y, w, h = box
    mx, my = int(w * margin), int(h * margin)
    return max(0, x - mx), max(0, y - int(my * 1.4)), min(size[0], x + w + mx), min(size[1], y + h + my)


class FaceRefiner:
    def __init__(self, runtime, editor, detector: FaceDetector):
        self.rt, self.editor, self.detector = runtime, editor, detector

    def refine(self, img: Image.Image, prompt: str = "", *, strength: float = 0.35, include_hair: bool = True,
               seed: int | None = None, progress: ProgressFn = noop_progress) -> Output:
        boxes = self.detector.detect(img)
        if not boxes:
            raise InvalidInput("No face detected to refine")
        region = expand_box(boxes[0], 0.6 if include_hair else 0.3, img.size)
        crop = img.crop(region).convert("RGB")
        work = 1024 if self.editor.is_xl else 512
        scale = work / max(crop.size)
        up = crop.resize((max(64, int(crop.width * scale) // 8 * 8), max(64, int(crop.height * scale) // 8 * 8)),
                         Image.LANCZOS)
        mask = Image.new("L", up.size, 0)
        d = ImageDraw.Draw(mask)
        pad = int(min(up.size) * 0.08)
        d.ellipse((pad, pad, up.width - pad, up.height - pad), fill=255)
        p = (prompt + ", " if prompt else "") + ("detailed natural skin texture, sharp eyes, natural hair strands, "
                                                  "photorealistic portrait")
        out = self.editor.inpaint(up, mask, p, "blurry, deformed face, asymmetrical eyes, plastic skin",
                                  strength=strength, seed=seed, n=1, progress=progress)[0]
        refined = out.image.resize(crop.size, Image.LANCZOS)
        paste_mask = feather(mask.resize(crop.size), radius=max(4, crop.width // 30))
        result = img.convert("RGB").copy()
        result.paste(refined, region[:2], paste_mask)
        return Output(result, out.seed)
