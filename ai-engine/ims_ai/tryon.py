"""Virtual try-on (commercial-safe pipeline).

Dedicated try-on networks with permissive licences are not currently available (IDM-VTON / OOTDiffusion / CatVTON
are CC BY-NC-SA), so try-on is composed from licensed parts:
  1. base person image: generated with the saved identity (or the user's existing image for outfit replacement)
  2. garment region mask from segmentation + garment-class body band
  3. SDXL inpainting conditioned on the garment cutout via IP-Adapter Plus (and the face via IP-Adapter Plus Face)
  4. garment fidelity QC (CIEDE2000 palette distance + SSIM) - failing results are flagged for human review."""
from __future__ import annotations

import logging

import numpy as np
from PIL import Image

from ims_ai.common import Output, ProgressFn, noop_progress
from ims_ai.errors import EngineUnavailable, InvalidInput
from ims_ai.identity import adapter_task, ensure_ip_adapters
from ims_ai.quality import garment_fidelity

log = logging.getLogger("ims_ai.tryon")

PLAIN_GARMENT = {"top": "plain fitted white t-shirt", "bottom": "plain grey trousers", "dress": "plain slip dress",
                 "outerwear": "plain t-shirt", "saree": "plain fitted blouse and skirt", "ethnic": "plain fitted kurta",
                 "kurta": "plain fitted kurta", "suit": "plain fitted clothing", "footwear": "plain sneakers"}


class TryOnEngine:
    def __init__(self, runtime, registry, identity, editor, segmenter):
        self.rt, self.reg, self.identity, self.editor, self.seg = runtime, registry, identity, editor, segmenter

    def tryon(self, garment: Image.Image, category: str, prompt: str, negative: str, *,
              base_person: Image.Image | None = None, references: list[Image.Image] | None = None,
              identity: dict | None = None, width: int = 832, height: int = 1216, steps: int = 30,
              guidance: float = 6.0, seed: int | None = None, n: int = 1, preserve_strength: float = 0.85,
              garment_profile: dict | None = None, max_delta_e: float = 12.0, quality_mode: str = "balanced",
              progress: ProgressFn = noop_progress) -> tuple[list[Output], list[str]]:
        flags: list[str] = []
        # 1. person
        if base_person is None:
            if not references or identity is None:
                raise EngineUnavailable("Try-on needs either a source image or a model identity")
            plain = PLAIN_GARMENT.get(category, "plain fitted clothing")
            persons, f = self.identity.generate(
                prompt.replace("wearing the", f"wearing {plain} (to be replaced by) the"), negative, references, identity,
                width=width, height=height, steps=steps, guidance=guidance, seed=seed, n=n, quality_mode=quality_mode,
                progress=lambda p, m: progress(p * 0.45, "Generating model base image"))
            flags += f
        else:
            persons = [Output(base_person.convert("RGB"), seed)]
        # 2-3. garment inpaint per person
        garment_rgba = garment if garment.mode == "RGBA" else self.seg.remove_background(garment)
        garment_rgb = Image.new("RGB", garment_rgba.size, (255, 255, 255))
        garment_rgb.paste(garment_rgba, mask=garment_rgba.getchannel("A"))
        pipe = self.editor.inpaint_pipe()
        g, i = adapter_task(self.identity.gen, "garment"), adapter_task(self.identity.gen, "identity")
        tasks = (g, i) if references else (g,)
        try:
            ensure_ip_adapters(pipe, self.rt, self.reg, tasks)
            pipe.set_ip_adapter_scale([preserve_strength, 0.6][:len(tasks)])
            ip_images = [[garment_rgb]] + ([references[:2]] if references else [])
        except EngineUnavailable as e:
            log.warning("garment IP-Adapter unavailable (%s); text-guided try-on only", e.reason)
            flags.append("garment_conditioning_unavailable")
            ip_images = None
        outs = []
        for i, person in enumerate(persons):
            mask = self.seg.garment_mask(person.image, category)
            # Identity protection: the face must never be inside a garment mask, whatever the pose or parser output.
            mask = self.seg.exclude_regions(mask, self.identity.scorer.faces.detect(person.image))
            if not np.asarray(mask).any():
                raise InvalidInput("Could not locate the garment area on this image")
            kw = {"ip_adapter_image": ip_images} if ip_images else {}
            res = self.editor.inpaint(
                person.image, mask, prompt, negative + ", distorted pattern, wrong logo, altered print",
                strength=0.99, steps=steps, guidance=guidance, seed=person.seed, n=1, pipe=pipe,
                progress=lambda p, m, i=i: progress(0.45 + 0.5 * (i + p) / len(persons), "Fitting garment"), **kw)[0]
            res.quality.update(person.quality)
            res.quality["garment"] = garment_fidelity(res.image, mask, garment_profile, garment_rgba,
                                                      max_delta_e=max_delta_e)
            if not res.quality["garment"]["passed"]:
                res.quality.setdefault("flags", []).extend(res.quality["garment"]["flags"] + ["needs_review"])
            outs.append(res)
        return outs, flags
