"""Output safety moderation (NSFW classifier). Fails CLOSED when the classifier is unavailable,
unless IMS_SAFETY_REQUIRED=0 is explicitly set (development only)."""
from __future__ import annotations

import logging
import os

from PIL import Image

from ims_ai.errors import EngineUnavailable

log = logging.getLogger("ims_ai.safety")


class SafetyChecker:
    def __init__(self, runtime, registry):
        self.runtime, self.registry = runtime, registry
        self.required = os.environ.get("IMS_SAFETY_REQUIRED", "1") != "0"

    def _classifier(self):
        entry = self.registry.resolve("safety")
        from transformers import pipeline

        dev = self.runtime.device or "cpu"
        return self.runtime.get("safety_classifier",
                                lambda: pipeline("image-classification", model=str(entry.path), device=dev),
                                est_gb=0.4)

    def available(self) -> tuple[bool, str]:
        try:
            self.registry.resolve("safety")
            __import__("transformers")
            return True, "ok"
        except (EngineUnavailable, ImportError) as e:
            return False, getattr(e, "reason", str(e))

    def score(self, img: Image.Image) -> float | None:
        """Probability that the image is NSFW, or None if not scored (only when not required)."""
        try:
            clf = self._classifier()
        except (EngineUnavailable, ImportError) as e:
            reason = getattr(e, "reason", str(e))
            if self.required:
                raise EngineUnavailable(f"Output safety classifier unavailable (fail-closed): {reason}") from e
            log.warning("safety classifier unavailable, NOT scoring output (IMS_SAFETY_REQUIRED=0): %s", reason)
            return None
        preds = clf(img.convert("RGB"))
        return float(next((p["score"] for p in preds if p["label"].lower() in ("nsfw", "porn", "sexy", "hentai")), 0.0))

    def check(self, img: Image.Image, threshold: float) -> tuple[float | None, bool]:
        s = self.score(img)
        return s, (s is not None and s >= threshold)
