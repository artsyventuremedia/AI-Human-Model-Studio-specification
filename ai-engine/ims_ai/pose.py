"""Pose conditioning. Uses ControlNet-OpenPose when that registry entry is licensed + installed and a skeleton for
the preset exists in the pose library; otherwise degrades to prompt-only posing and reports the degradation."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from PIL import Image

from ims_ai.errors import EngineUnavailable

log = logging.getLogger("ims_ai.pose")
POSE_LIBRARY = Path(os.environ.get("IMS_POSE_LIBRARY", Path(__file__).resolve().parent.parent / "pose-library"))


class PoseControl:
    def __init__(self, runtime, registry):
        self.rt, self.reg = runtime, registry

    def skeleton(self, preset: str | None, width: int, height: int) -> Image.Image | None:
        if not preset:
            return None
        p = POSE_LIBRARY / f"{preset}.png"
        if not p.exists():
            return None
        return Image.open(p).convert("RGB").resize((width, height))

    def controlnet(self):
        entry = self.reg.resolve("pose")
        from diffusers import ControlNetModel

        return self.rt.get(f"controlnet:{entry.name}",
                           lambda: ControlNetModel.from_pretrained(str(entry.path), torch_dtype=self.rt.dtype,
                                                                   use_safetensors=True).to(self.rt.device),
                           est_gb=entry.hardware.get("min_vram_gb", 3))

    def prepare(self, preset: str | None, width: int, height: int) -> tuple[object | None, Image.Image | None, list[str]]:
        """Return (controlnet, skeleton_image, flags)."""
        if not preset:
            return None, None, []
        try:
            cn = self.controlnet()
        except EngineUnavailable as e:
            log.info("pose control prompt-only for %s: %s", preset, e.reason)
            return None, None, ["pose_prompt_only"]
        img = self.skeleton(preset, width, height)
        if img is None:
            return None, None, ["pose_prompt_only"]
        return cn, img, []

    def extract(self, img: Image.Image) -> Image.Image:
        """Extract an OpenPose skeleton from a reference photo (custom pose upload)."""
        try:
            from controlnet_aux import OpenposeDetector
        except ImportError as e:
            raise EngineUnavailable("controlnet_aux not installed") from e
        detector_entry = self.reg.resolve("pose_detector")
        det = self.rt.get("openpose_detector", lambda: OpenposeDetector.from_pretrained(str(detector_entry.path)), 0.3)
        return det(img)
