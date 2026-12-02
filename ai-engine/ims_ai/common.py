"""Shared helpers: progress/cancel callbacks, image utilities."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from PIL import Image, ImageFilter

from ims_ai.errors import Cancelled

# progress(fraction 0..1, message) -> True if the job was cancelled
ProgressFn = Callable[[float, str], bool]


def noop_progress(_p: float, _m: str) -> bool:
    return False


@dataclass
class Output:
    image: Image.Image
    seed: int | None = None
    label: str | None = None
    quality: dict = field(default_factory=dict)


def step_callback(progress: ProgressFn, total_steps: int, start: float, span: float, message: str):
    """diffusers callback_on_step_end that reports progress and aborts on cancel."""

    def cb(pipe, step, _timestep, kwargs):
        if progress(start + span * (step + 1) / max(total_steps, 1), message):
            raise Cancelled("cancelled by user")
        return kwargs

    return cb


def effective_steps(steps: int, strength: float) -> int:
    """Diffusers runs int(steps * strength) denoising steps for img2img/inpaint; guarantee at least one,
    otherwise the pipeline receives an empty timestep schedule and crashes."""
    import math

    return max(int(steps), math.ceil(1 / max(float(strength), 1e-3)))


def round8(v: int) -> int:
    return max(64, int(v) - int(v) % 8)


def feather(mask: Image.Image, radius: int = 8) -> Image.Image:
    return mask.convert("L").filter(ImageFilter.GaussianBlur(radius))


def fit_within(img: Image.Image, max_side: int) -> Image.Image:
    if max(img.size) <= max_side:
        return img
    s = max_side / max(img.size)
    return img.resize((round8(img.width * s), round8(img.height * s)), Image.LANCZOS)


def pad_to_multiple8(img: Image.Image) -> Image.Image:
    w, h = round8(img.width), round8(img.height)
    return img if (w, h) == img.size else img.resize((w, h), Image.LANCZOS)
