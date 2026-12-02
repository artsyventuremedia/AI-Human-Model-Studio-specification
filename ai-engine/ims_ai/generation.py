"""Text-to-image / image-to-image / variations on the registry's base model (SDXL, or SD1.5 for dev/CPU)."""
from __future__ import annotations

import logging
import os

from PIL import Image

from ims_ai.common import Output, ProgressFn, effective_steps, noop_progress, round8, step_callback
from ims_ai.errors import EngineUnavailable

log = logging.getLogger("ims_ai.generation")


class ImageGenerator:
    def __init__(self, runtime, registry):
        self.rt, self.reg = runtime, registry

    # ------------------------------------------------------------------ model selection
    def base_entry(self):
        forced = os.environ.get("IMS_BASE_MODEL")
        if forced:
            e = self.reg.by_name(forced)
            return self.reg.resolve(e.task)
        try:
            return self.reg.resolve("base")
        except EngineUnavailable as primary:
            try:
                e = self.reg.resolve("base_dev")
                log.warning("SDXL base unavailable (%s); using dev base model %s", primary.reason, e.name)
                return e
            except EngineUnavailable:
                raise primary from None

    @property
    def is_xl(self) -> bool:
        return self.base_entry().task == "base"

    def text2img_pipe(self):
        self.rt.require()
        entry = self.base_entry()

        def load():
            from diffusers import AutoPipelineForText2Image, DPMSolverMultistepScheduler

            kw = {"torch_dtype": self.rt.dtype, "use_safetensors": True}
            if entry.install_config.get("variant"):  # fp16 weights load (upcast) as fp32 on CPU
                kw["variant"] = entry.install_config["variant"]
            if entry.task == "base_dev":
                kw.update(safety_checker=None, requires_safety_checker=False)  # replaced by ims_ai.safety
            pipe = AutoPipelineForText2Image.from_pretrained(str(entry.path), **kw)
            pipe.scheduler = DPMSolverMultistepScheduler.from_config(pipe.scheduler.config, use_karras_sigmas=True)
            pipe = pipe.to(self.rt.device)
            if self.rt.device == "cpu":
                if os.environ.get("IMS_ATTENTION_SLICING") == "1":  # saves RAM, ~4x slower on CPU
                    pipe.enable_attention_slicing()
            else:
                pipe.enable_vae_tiling()
            pipe.set_progress_bar_config(disable=True)
            return pipe

        est = entry.hardware.get("min_vram_gb", 8)
        return self.rt.get(f"t2i:{entry.name}", load, est_gb=est)

    def img2img_pipe(self):
        key = f"i2i:{self.base_entry().name}"
        if key in self.rt.loaded():
            return self.rt.get(key, lambda: None, 0)
        from diffusers import AutoPipelineForImage2Image

        pipe = AutoPipelineForImage2Image.from_pipe(self.text2img_pipe())
        self.rt.put_derived(key, pipe)
        return pipe

    # ------------------------------------------------------------------ generation
    def txt2img(self, prompt: str, negative: str = "", *, width: int = 1024, height: int = 1024, steps: int = 30,
                guidance: float = 6.0, seed: int | None = None, n: int = 1, progress: ProgressFn = noop_progress,
                span: tuple[float, float] = (0.0, 1.0), pipe=None, **extra) -> list[Output]:
        if pipe is None:
            pipe = self.text2img_pipe()
            from ims_ai.identity import drop_ip_adapters

            drop_ip_adapters(pipe)  # identity jobs may have attached adapters to the shared UNet
        outs = []
        base_seed = seed if seed is not None else int.from_bytes(os.urandom(4), "little")
        start, total = span
        for i in range(n):
            s = (base_seed + i) % 2**32
            img = pipe(prompt=prompt, negative_prompt=negative or None, width=round8(width), height=round8(height),
                       num_inference_steps=steps, guidance_scale=guidance, generator=self.rt.generator(s),
                       callback_on_step_end=step_callback(progress, steps, start + total * i / n, total / n,
                                                          f"Generating image {i + 1}/{n}"),
                       **extra).images[0]
            outs.append(Output(img, s))
        return outs

    def img2img(self, source: Image.Image, prompt: str, negative: str = "", *, strength: float = 0.5, steps: int = 30,
                guidance: float = 6.0, seed: int | None = None, n: int = 1, progress: ProgressFn = noop_progress,
                span: tuple[float, float] = (0.0, 1.0), pipe=None, **extra) -> list[Output]:
        if pipe is None:
            from ims_ai.identity import drop_ip_adapters

            drop_ip_adapters(self.text2img_pipe())
            pipe = self.img2img_pipe()
        src = source.convert("RGB").resize((round8(source.width), round8(source.height)))
        base_seed = seed if seed is not None else int.from_bytes(os.urandom(4), "little")
        steps = effective_steps(steps, strength)
        eff_steps = max(1, int(steps * strength))
        start, total = span
        outs = []
        for i in range(n):
            s = (base_seed + i) % 2**32
            img = pipe(prompt=prompt, negative_prompt=negative or None, image=src, strength=strength,
                       num_inference_steps=steps, guidance_scale=guidance, generator=self.rt.generator(s),
                       callback_on_step_end=step_callback(progress, eff_steps, start + total * i / n, total / n,
                                                          f"Transforming image {i + 1}/{n}"),
                       **extra).images[0]
            outs.append(Output(img, s))
        return outs

    def variation(self, source: Image.Image, prompt: str, negative: str = "", *, strength: float = 0.4, **kw):
        return self.img2img(source, prompt or "high quality photo", negative, strength=min(max(strength, 0.2), 0.6), **kw)
