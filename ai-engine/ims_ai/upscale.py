"""Super-resolution: Real-ESRGAN (preferred) -> SD x4 upscaler -> Lanczos+unsharp ("basic", reported as such)."""
from __future__ import annotations

import logging

import numpy as np
from PIL import Image, ImageFilter

from ims_ai.common import Output
from ims_ai.errors import EngineUnavailable

log = logging.getLogger("ims_ai.upscale")


class Upscaler:
    def __init__(self, runtime, registry):
        self.rt, self.reg = runtime, registry

    def _realesrgan(self):
        entry = self.reg.resolve("upscale")
        try:
            from basicsr.archs.rrdbnet_arch import RRDBNet
            from realesrgan import RealESRGANer
        except ImportError as e:
            raise EngineUnavailable("realesrgan/basicsr not installed") from e
        weights = next(entry.path.glob("*.pth"), None)
        if weights is None:
            raise EngineUnavailable("Real-ESRGAN weights missing")

        def load():
            net = RRDBNet(num_in_ch=3, num_out_ch=3, num_feat=64, num_block=23, num_grow_ch=32, scale=4)
            return RealESRGANer(scale=4, model_path=str(weights), model=net, tile=512, tile_pad=16,
                                half=self.rt.device == "cuda", device=self.rt.device)

        return self.rt.get(f"upscale:{entry.name}", load, est_gb=1.5)

    def _sdx4(self):
        entry = self.reg.resolve("upscale_diffusion")
        from diffusers import StableDiffusionUpscalePipeline

        return self.rt.get(f"sdx4:{entry.name}", lambda: StableDiffusionUpscalePipeline.from_pretrained(
            str(entry.path), torch_dtype=self.rt.dtype, use_safetensors=True).to(self.rt.device), est_gb=6)

    def upscale(self, img: Image.Image, scale: int = 2, prompt: str = "") -> Output:
        src = img.convert("RGB")
        target = (src.width * scale, src.height * scale)
        if self.rt.device is not None:
            try:
                up = self._realesrgan()
                arr, _ = up.enhance(np.asarray(src)[:, :, ::-1], outscale=scale)
                return Output(Image.fromarray(arr[:, :, ::-1]), quality={"upscale_method": "realesrgan_x4plus"})
            except EngineUnavailable as e:
                log.info("Real-ESRGAN unavailable: %s", e.reason)
            try:
                pipe = self._sdx4()
                out = pipe(prompt=prompt or "high quality photo", image=src).images[0]
                if out.size != target:
                    out = out.resize(target, Image.LANCZOS)
                return Output(out, quality={"upscale_method": "sd_x4_upscaler"})
            except EngineUnavailable as e:
                log.info("SD x4 upscaler unavailable: %s", e.reason)
        out = src.resize(target, Image.LANCZOS).filter(ImageFilter.UnsharpMask(radius=1.2, percent=60, threshold=2))
        return Output(out, quality={"upscale_method": "basic_lanczos", "flags": ["basic_upscale_no_ai_model"]})
