"""Pose conditioning with a commercially licensed OpenPose ControlNet and code-drawn preset skeletons.

* Skeletons for the preset poses are rendered by ims_ai.skeletons (no pose estimator, no third-party weights).
  A custom PNG in the pose library (IMS_POSE_LIBRARY/<preset>.png) overrides the built-in drawing.
* The ControlNet is paired with the base architecture: `pose` (SDXL, xinsir Apache-2.0) or `pose_dev`
  (SD 1.5, lllyasviel v1.1 OpenRAIL-M).
* If no licensed ControlNet is installed, posing degrades to prompt-only and the job is flagged `pose_prompt_only`.
* Extracting a pose from a user photo needs a pose estimator; the common OpenPose/controlnet_aux weights are CMU
  non-commercial, so extraction stays unavailable until a commercially licensed estimator is registered.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from PIL import Image

from ims_ai import skeletons
from ims_ai.errors import EngineUnavailable

log = logging.getLogger("ims_ai.pose")
POSE_LIBRARY = Path(os.environ.get("IMS_POSE_LIBRARY", Path(__file__).resolve().parent.parent / "pose-library"))


class PoseControl:
    def __init__(self, runtime, registry):
        self.rt, self.reg = runtime, registry

    def skeleton(self, preset: str | None, width: int, height: int) -> Image.Image | None:
        if not preset:
            return None
        custom = POSE_LIBRARY / f"{preset}.png"
        if custom.exists():
            return Image.open(custom).convert("RGB").resize((width, height))
        return skeletons.render(preset, width, height)

    def controlnet(self, is_xl: bool = True):
        entry = self.reg.resolve("pose" if is_xl else "pose_dev")
        from diffusers import ControlNetModel

        def load():
            kw = {"torch_dtype": self.rt.dtype, "use_safetensors": True}
            if entry.install_config.get("variant"):
                kw["variant"] = entry.install_config["variant"]
            return ControlNetModel.from_pretrained(str(entry.path), **kw).to(self.rt.device)

        return self.rt.get(f"controlnet:{entry.name}", load, est_gb=entry.hardware.get("min_vram_gb", 3))

    def prepare(self, preset: str | None, width: int, height: int,
                is_xl: bool = True) -> tuple[object | None, Image.Image | None, list[str]]:
        """Return (controlnet, skeleton_image, flags)."""
        if not preset:
            return None, None, []
        img = self.skeleton(preset, width, height)
        if img is None:
            log.info("no skeleton for pose preset %s; prompt-only", preset)
            return None, None, ["pose_prompt_only"]
        try:
            cn = self.controlnet(is_xl)
        except EngineUnavailable as e:
            log.info("pose control prompt-only for %s: %s", preset, e.reason)
            return None, None, ["pose_prompt_only"]
        return cn, img, []

    def extract(self, img: Image.Image) -> Image.Image:
        """Pose from a reference photo. Requires a commercially licensed estimator (task `pose_estimator`)."""
        entry = self.reg.resolve("pose_estimator")  # raises EngineUnavailable with the reason when none is approved
        raise EngineUnavailable(f"pose estimator '{entry.name}' is registered but no adapter is implemented for it yet")
