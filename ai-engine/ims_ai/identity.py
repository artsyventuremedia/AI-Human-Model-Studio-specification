"""Identity consistency engine.

Identity is preserved by *reference-image conditioning* (IP-Adapter Plus Face on SDXL) plus an optional per-model
LoRA, never by prompt text alone. Every output is scored for identity similarity; quality_mode=max_identity
over-generates candidates and keeps the best-scoring ones (quality-based regeneration)."""
from __future__ import annotations

import logging

from PIL import Image

from ims_ai.common import Output, ProgressFn, noop_progress
from ims_ai.errors import EngineUnavailable

log = logging.getLogger("ims_ai.identity")

QUALITY_SCALE = {"fast": 0.85, "balanced": 1.0, "max_identity": 1.15}
OVERSAMPLE = {"fast": 1, "balanced": 1, "max_identity": 2}


def ip_scale(identity_strength: float, quality_mode: str) -> float:
    return max(0.0, min(1.0, identity_strength * QUALITY_SCALE.get(quality_mode, 1.0)))


MIN_SCORABLE_FACE_PX = 80  # below this the face crop is too small for a reliable similarity score


def adapter_task(generator, kind: str) -> str:
    """Registry task for an IP-Adapter matching the active base model: SDXL -> 'identity'/'garment',
    SD 1.5 dev base -> 'identity_dev'/'garment_dev'. Adapters only work with the architecture they were trained on."""
    return kind if generator.is_xl else f"{kind}_dev"


def ensure_ip_adapters(pipe, rt, registry, tasks: tuple[str, ...]) -> list[str]:
    """Load the IP-Adapters for the given registry tasks onto a pipeline (idempotent).

    Pipelines derived with from_pipe() share one UNet, and IP-Adapter attention processors live on that UNet, so the
    loaded-adapter state is tracked on the UNet (not the pipeline) to keep every sharing pipeline consistent."""
    entries = [registry.resolve(t) for t in tasks]
    names = tuple(e.name for e in entries)
    unet = pipe.unet
    if getattr(unet, "_ims_ip", None) == names and getattr(pipe, "image_encoder", None) is not None:
        return list(names)
    if getattr(unet, "_ims_ip", None):
        pipe.unload_ip_adapter()
    cfg = [e.install_config for e in entries]
    pipe.load_ip_adapter([str(e.path) for e in entries], subfolder=[c["subfolder"] for c in cfg],
                         weight_name=[c["weight_name"] for c in cfg],
                         image_encoder_folder=cfg[0].get("image_encoder_folder"))
    unet._ims_ip = names
    return list(names)


def drop_ip_adapters(pipe) -> None:
    if getattr(pipe.unet, "_ims_ip", None):
        pipe.unload_ip_adapter()
        pipe.unet._ims_ip = None


class IdentityEngine:
    def __init__(self, runtime, registry, generator, pose, scorer):
        self.rt, self.reg, self.gen, self.pose, self.scorer = runtime, registry, generator, pose, scorer

    def _pipe(self):
        pipe = self.gen.text2img_pipe()
        ensure_ip_adapters(pipe, self.rt, self.reg, (adapter_task(self.gen, "identity"),))
        return pipe

    def _with_lora(self, pipe, identity: dict, lora_local_path: str | None):
        if not lora_local_path:
            return None
        name = f"id_{identity.get('model_code', 'model').replace('-', '_')}"
        pipe.load_lora_weights(lora_local_path, adapter_name=name)
        pipe.set_adapters([name], adapter_weights=[float(identity.get("lora_scale", 0.8))])
        return name

    def generate(self, prompt: str, negative: str, references: list[Image.Image], identity: dict, *, width: int,
                 height: int, steps: int, guidance: float, seed: int | None, n: int, quality_mode: str = "balanced",
                 pose_preset: str | None = None, lora_local_path: str | None = None, min_similarity: float = 0.72,
                 progress: ProgressFn = noop_progress) -> tuple[list[Output], list[str]]:
        if not references:
            raise EngineUnavailable("No identity reference images supplied")
        pipe = self._pipe()
        flags: list[str] = []
        pipe.set_ip_adapter_scale(ip_scale(float(identity.get("identity_strength", 0.7)), quality_mode))
        lora = self._with_lora(pipe, identity, lora_local_path)
        if lora_local_path is None and identity.get("lora_path"):
            flags.append("lora_not_available_locally")
        extra = {"ip_adapter_image": [references[:4]]}
        cn, skeleton, pflags = self.pose.prepare(pose_preset, width, height, is_xl=self.gen.is_xl)
        flags += pflags
        run_pipe = pipe
        if cn is not None:
            from diffusers import StableDiffusionControlNetPipeline, StableDiffusionXLControlNetPipeline

            cls = StableDiffusionXLControlNetPipeline if self.gen.is_xl else StableDiffusionControlNetPipeline
            run_pipe = cls.from_pipe(pipe, controlnet=cn)  # shares the UNet (and its IP-Adapter) with `pipe`
            extra.update(image=skeleton, controlnet_conditioning_scale=0.8)
            flags.append(f"pose_controlnet:{pose_preset}")
        total = min(8, n * OVERSAMPLE.get(quality_mode, 1))
        try:
            outs = self.gen.txt2img(prompt, negative, width=width, height=height, steps=steps, guidance=guidance,
                                    seed=seed, n=total, progress=lambda p, m: progress(p * 0.92, m), pipe=run_pipe,
                                    **extra)
        finally:
            if lora:
                pipe.unload_lora_weights()
        progress(0.94, "Scoring identity consistency")
        for o in outs:
            o.quality["identity_similarity"] = self.scorer.similarity(o.image, references)
            sim = o.quality["identity_similarity"]
            faces = self.scorer.faces.detect(o.image) if sim is not None else []
            face_px = max(faces[0][2], faces[0][3]) if faces else 0
            o.quality["face_px"] = face_px
            if sim is None:
                o.quality.setdefault("flags", []).append("identity_unscored")
            elif face_px < MIN_SCORABLE_FACE_PX:
                # Tiny faces (full-body shots) give unreliable CLIP crop embeddings: don't raise false drift alarms.
                o.quality["identity_confidence"] = "low"
                o.quality.setdefault("flags", []).append("identity_low_confidence")
            elif sim < min_similarity:
                o.quality.setdefault("flags", []).append("identity_drift")
        if total > n:
            outs.sort(key=lambda o: o.quality.get("identity_similarity") or -1.0, reverse=True)
            outs = outs[:n]
            flags.append(f"best_{n}_of_{total}")
        return outs, flags
