"""Image editing: inpaint, outpaint, object removal, background removal/replacement, relight, colour variations."""
from __future__ import annotations

import colorsys
import logging
import os

import numpy as np
from PIL import Image, ImageColor, ImageFilter, ImageOps

from ims_ai.common import Output, ProgressFn, effective_steps, feather, noop_progress, pad_to_multiple8, step_callback
from ims_ai.errors import EngineUnavailable, InvalidInput

log = logging.getLogger("ims_ai.editing")

LIGHTING_PROMPTS = {
    "natural": "soft natural daylight", "golden_hour": "warm golden hour sunlight", "softbox": "soft studio softbox light",
    "rembrandt": "dramatic rembrandt lighting", "high_key": "bright even high-key lighting",
    "low_key": "moody low-key lighting", "rim": "cinematic rim light", "neon": "neon colored city lights",
    "warm_window": "warm window light", "overcast": "soft overcast light",
}


OUTPAINT_NEGATIVE = ("extra person, additional people, second person, duplicate face, extra face, cropped face, "
                     "extra limbs, extra hands, text, watermark, frame, border")


class Editor:
    def __init__(self, runtime, registry, generator, segmenter):
        self.rt, self.reg, self.gen, self.seg = runtime, registry, generator, segmenter

    @property
    def is_xl(self) -> bool:
        try:
            self.reg.resolve("inpaint")
            return True
        except EngineUnavailable:
            return self.gen.is_xl

    def inpaint_pipe(self):
        self.rt.require()
        from diffusers import AutoPipelineForInpainting

        try:
            # Dedicated inpainting weights must match the base architecture (SDXL <-> SD 1.5 dev).
            entry = self.reg.resolve("inpaint" if self.is_xl else "inpaint_dev")
        except EngineUnavailable as e:
            # Fallback: derive an inpainting pipeline from the base model (shares weights, lower quality).
            log.warning("dedicated inpainting model unavailable (%s); deriving from base model", e.reason)
            key = f"inpaint_from:{self.gen.base_entry().name}"
            if key not in self.rt.loaded():
                self.rt.put_derived(key, AutoPipelineForInpainting.from_pipe(self.gen.text2img_pipe()))
            return self.rt.get(key, lambda: None, 0)

        def load():
            kw = {"torch_dtype": self.rt.dtype, "use_safetensors": True}
            if entry.install_config.get("variant"):  # fp16 weights load (upcast) as fp32 on CPU
                kw["variant"] = entry.install_config["variant"]
            if entry.task == "inpaint_dev":
                # SD 1.5 pipelines bundle a safety checker; outputs are screened by ims_ai.safety instead.
                kw.update(safety_checker=None, feature_extractor=None, requires_safety_checker=False)
            p = AutoPipelineForInpainting.from_pretrained(str(entry.path), **kw).to(self.rt.device)
            p.set_progress_bar_config(disable=True)
            return p

        return self.rt.get(f"inpaint:{entry.name}", load, est_gb=entry.hardware.get("min_vram_gb", 8))

    # ------------------------------------------------------------------ core inpaint
    def inpaint(self, img: Image.Image, mask: Image.Image, prompt: str, negative: str = "", *, strength: float = 0.99,
                steps: int = 30, guidance: float = 7.0, seed: int | None = None, n: int = 1,
                progress: ProgressFn = noop_progress, pipe=None, **extra) -> list[Output]:
        if mask is None:
            raise InvalidInput("A mask is required")
        src = pad_to_multiple8(img.convert("RGB"))
        m = mask.convert("L").resize(src.size, Image.NEAREST)
        if not np.asarray(m).any():
            raise InvalidInput("Mask is empty - paint the area to edit")
        pipe = pipe or self.inpaint_pipe()
        steps = effective_steps(steps, strength)
        base = seed if seed is not None else int.from_bytes(os.urandom(4), "little")
        outs = []
        for i in range(n):
            s = (base + i) % 2**32
            res = pipe(prompt=prompt, negative_prompt=negative or None, image=src, mask_image=m, strength=strength,
                       width=src.width, height=src.height, num_inference_steps=steps, guidance_scale=guidance,
                       generator=self.rt.generator(s),
                       callback_on_step_end=step_callback(progress, max(1, int(steps * strength)), i / n, 1 / n,
                                                          f"Editing {i + 1}/{n}"), **extra).images[0]
            # Composite so unmasked pixels stay byte-identical to the source.
            res = res.resize(src.size)
            out = Image.composite(res, src, feather(m, 4))
            outs.append(Output(out.resize(img.size) if out.size != img.size else out, s))
        return outs

    # ------------------------------------------------------------------ operations
    def outpaint(self, img: Image.Image, expand: dict, prompt: str, negative: str = "", **kw) -> list[Output]:
        left, right = int(expand.get("left", 0)), int(expand.get("right", 0))
        top, bottom = int(expand.get("top", 0)), int(expand.get("bottom", 0))
        if min(left, right, top, bottom) < 0 or (left + right + top + bottom) == 0:
            raise InvalidInput("Outpaint needs positive expand values")
        src = img.convert("RGB")
        W, H = src.width + left + right, src.height + top + bottom
        # Seed new area with stretched edge pixels (helps the model continue the scene) then blur.
        canvas = src.resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(25))
        canvas.paste(src, (left, top))
        mask = Image.new("L", (W, H), 255)
        # Keep the original area (minus an 8px blend margin, clamped for tiny images) unmasked.
        m8 = min(8, src.width // 4, src.height // 4)
        mask.paste(0, (left + m8, top + m8, left + src.width - m8, top + src.height - m8))
        # Outpainting extends the *environment*; without this the model tends to invent extra people at the edges.
        neg = ", ".join(x for x in [negative, OUTPAINT_NEGATIVE] if x)
        fill = prompt or "seamless continuation of the background and environment, empty surroundings"
        return self.inpaint(canvas, mask, fill, neg, strength=1.0, **kw)

    def remove_object(self, img: Image.Image, mask: Image.Image, prompt: str = "", **kw) -> list[Output]:
        m = mask.convert("L").filter(ImageFilter.MaxFilter(9))
        return self.inpaint(img, m, prompt or "clean empty background, seamless", "person, object, text, artifact",
                            strength=1.0, **kw)

    def remove_background(self, img: Image.Image) -> Output:
        return Output(self.seg.remove_background(img))

    def replace_background(self, img: Image.Image, background_prompt: str, negative: str = "", **kw) -> list[Output]:
        mask = self.seg.background_mask(img)
        return self.inpaint(img, mask, f"{background_prompt}, photorealistic background, consistent lighting",
                            negative, strength=1.0, **kw)

    def relight(self, img: Image.Image, lighting: str | None, prompt: str = "", strength: float = 0.3, **kw):
        phrase = LIGHTING_PROMPTS.get(lighting or "", lighting or "balanced professional lighting")
        return self.gen.img2img(img, f"{prompt}, {phrase}, photorealistic".strip(", "),
                                "overexposed, harsh shadows", strength=min(max(strength, 0.15), 0.45), **kw)

    @staticmethod
    def hue_shift_region(img: Image.Image, mask: Image.Image, color: str) -> Image.Image:
        """Recolour the masked region to the target hue/saturation while keeping luminance (texture) intact."""
        try:
            r, g, b = ImageColor.getrgb(color)
        except ValueError as e:
            raise InvalidInput(f"Unknown colour '{color}'") from e
        th, _tl, ts = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        hsv = np.asarray(img.convert("RGB").convert("HSV"), dtype=np.float64)
        hsv[..., 0] = th * 255
        hsv[..., 1] = np.clip(np.maximum(hsv[..., 1], 60) * (0.4 + ts), 0, 255)
        recol = Image.fromarray(hsv.astype(np.uint8), "HSV").convert("RGB")
        # match target lightness roughly
        target_l = (0.299 * r + 0.587 * g + 0.114 * b)
        lum = ImageOps.grayscale(img)
        mean_l = np.asarray(lum)[np.asarray(mask.convert("L")) > 127].mean() if np.asarray(mask).any() else 128
        factor = np.clip((target_l + 1) / (mean_l + 1), 0.35, 2.5)
        recol = Image.fromarray(np.clip(np.asarray(recol, dtype=np.float64) * factor, 0, 255).astype(np.uint8))
        return Image.composite(recol, img.convert("RGB"), feather(mask, 3))

    def color_variations(self, img: Image.Image, colors: list[str], garment_mask: Image.Image, prompt: str = "",
                         progress: ProgressFn = noop_progress, harmonize: bool = True, **kw) -> list[Output]:
        outs = []
        for i, c in enumerate(colors):
            shifted = self.hue_shift_region(img, garment_mask, c)
            if harmonize:
                res = self.inpaint(shifted, garment_mask, f"{prompt}, {c} colored fabric, realistic folds and shading",
                                   "color bleeding, wrong color", strength=0.3, n=1,
                                   progress=lambda p, m, i=i: progress((i + p) / len(colors), f"Colour {c}"), **kw)[0]
                res.label = c
                outs.append(res)
            else:
                outs.append(Output(shifted, label=c))
        return outs
