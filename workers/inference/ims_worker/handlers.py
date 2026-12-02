"""job_type -> engine call mapping (see the job-type table in docs/api/worker-protocol.md).

Every image output passes the safety classifier, is labelled as AI-generated, and is uploaded with QC metadata.
"""
from __future__ import annotations

import io
import logging
import tempfile
import time
from pathlib import Path

from PIL import Image

from ims_ai.common import Output
from ims_ai.errors import BlockedOutput, Cancelled, InvalidInput
from ims_ai.labeling import to_labeled_png

log = logging.getLogger("ims_worker.handlers")


class JobContext:
    def __init__(self, client, job: dict, cancel_flag=None):
        self.client, self.job = client, job
        self.id = job["id"]
        self.params = job.get("params", {})
        self.inputs = self.params.get("inputs") or {}
        self.extra = self.params.get("extra") or {}
        self.config = job.get("config", {})
        self.cancel_flag = cancel_flag  # threading.Event set by heartbeat cancel_job_ids
        self._last = 0.0
        self.uploaded = 0
        self.blocked = 0

    def cancelled(self) -> bool:
        return bool(self.cancel_flag and self.cancel_flag.is_set())

    def progress(self, p: float, message: str = "") -> bool:
        """Report progress at most ~1/s; returns True when the job must stop."""
        if self.cancelled():
            return True
        now = time.monotonic()
        if now - self._last >= 1.0 or p >= 1.0:
            self._last = now
            if self.client.progress(self.id, p, message):
                if self.cancel_flag:
                    self.cancel_flag.set()
                return True
        return False

    def check_cancel(self):
        if self.cancelled():
            raise Cancelled("cancelled by user")

    def image(self, key: str | None, required: bool = True, mode: str | None = None) -> Image.Image | None:
        if not key:
            if required:
                raise InvalidInput("Required input image missing")
            return None
        img = Image.open(io.BytesIO(self.client.download(key)))
        img.load()
        return img.convert(mode) if mode else img

    def images(self, keys: list[str]) -> list[Image.Image]:
        return [self.image(k, mode="RGB") for k in keys]

    def file(self, key: str, suffix: str) -> str:
        data = self.client.download(key)
        f = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        f.write(data)
        f.close()
        return f.name


# ---------------------------------------------------------------------- output handling
def publish_images(ctx: JobContext, engine, outputs: list[Output], kind: str = "image") -> list[dict]:
    threshold = float(ctx.config.get("nsfw_threshold", 0.6))
    watermark = bool(ctx.config.get("visible_watermark", False))
    published = []
    for idx, out in enumerate(outputs):
        ctx.check_cancel()
        score, blocked = engine.safety.check(out.image, threshold)
        if blocked:
            ctx.blocked += 1
            log.warning("job %s output %d blocked by safety classifier (score %.2f)", ctx.id, idx, score)
            continue
        quality = dict(out.quality)
        quality["nsfw_score"] = None if score is None else round(score, 4)
        if score is None:
            quality.setdefault("flags", []).append("safety_unscored")
        img = out.image
        label_meta = {"job_id": ctx.id, "job_type": ctx.job["job_type"], "seed": str(out.seed),
                      "model_code": (ctx.inputs.get("identity") or {}).get("model_code", "")}
        data = to_labeled_png(img, label_meta, watermark=watermark)
        meta = {"kind": kind, "index": idx, "seed": out.seed, "width": img.width, "height": img.height,
                "label": out.label, "quality": quality}
        published.append(ctx.client.upload(ctx.id, data, f"{ctx.id}_{idx}.png", "image/png", meta))
        ctx.uploaded += 1
    if outputs and not published:
        raise BlockedOutput("All outputs were blocked by the safety classifier")
    return published


def _gen_kwargs(ctx: JobContext) -> dict:
    p = ctx.params
    return {"steps": int(p.get("steps", 30)), "guidance": float(p.get("guidance_scale", 6.0)), "seed": p.get("seed"),
            "n": max(1, int(p.get("num_images", 1))), "progress": ctx.progress}


def _identity_args(ctx: JobContext) -> tuple[list[Image.Image], dict, str | None]:
    ident = ctx.inputs.get("identity") or {}
    refs = ctx.images(ident.get("reference_keys") or [])
    lora_local = ctx.file(ident["lora_path"], ".safetensors") if ident.get("lora_path") else None
    return refs, ident, lora_local


# ---------------------------------------------------------------------- handlers
def h_txt2img(ctx, engine):
    p = ctx.params
    outs = engine.generator.txt2img(p["prompt"], p.get("negative_prompt", ""), width=p["width"], height=p["height"],
                                    **_gen_kwargs(ctx))
    return {"images": publish_images(ctx, engine, outs)}


def h_img2img(ctx, engine, variation: bool = False):
    p = ctx.params
    src = ctx.image(ctx.inputs.get("source_key"), mode="RGB")
    fn = engine.generator.variation if variation else engine.generator.img2img
    outs = fn(src, p.get("prompt", ""), p.get("negative_prompt", ""), strength=float(p.get("strength") or 0.45),
              **_gen_kwargs(ctx))
    return {"images": publish_images(ctx, engine, outs)}


def h_identity(ctx, engine):
    p = ctx.params
    refs, ident, lora = _identity_args(ctx)
    outs, flags = engine.identity.generate(
        p["prompt"], p.get("negative_prompt", ""), refs, ident, width=p["width"], height=p["height"],
        quality_mode=ctx.job.get("quality_mode", "balanced"), pose_preset=ctx.inputs.get("pose_preset"),
        lora_local_path=lora, min_similarity=float(ctx.config.get("identity_min_similarity", 0.72)), **_gen_kwargs(ctx))
    sims = [o.quality.get("identity_similarity") for o in outs if o.quality.get("identity_similarity") is not None]
    return {"images": publish_images(ctx, engine, outs), "flags": flags,
            "identity_similarity_mean": round(sum(sims) / len(sims), 4) if sims else None}


def h_tryon(ctx, engine):
    p = ctx.params
    garment = ctx.image(ctx.inputs.get("garment_key"))
    source = ctx.image(ctx.inputs.get("source_key"), required=False, mode="RGB")
    refs, ident, _ = _identity_args(ctx) if ctx.inputs.get("identity") else ([], None, None)
    kw = _gen_kwargs(ctx)
    outs, flags = engine.tryon.tryon(
        garment, ctx.inputs.get("garment_category", "top"), p["prompt"], p.get("negative_prompt", ""),
        base_person=source, references=refs or None, identity=ident, width=p["width"], height=p["height"],
        preserve_strength=float(ctx.extra.get("preserve_strength", 0.85)),
        garment_profile=ctx.inputs.get("garment_color_profile"),
        max_delta_e=float(ctx.config.get("garment_max_delta_e", 12.0)),
        quality_mode=ctx.job.get("quality_mode", "balanced"), **kw)
    return {"images": publish_images(ctx, engine, outs), "flags": flags, "product_id": ctx.extra.get("product_id")}


def h_color_variation(ctx, engine):
    src = ctx.image(ctx.inputs.get("source_key"), mode="RGB")
    mask = engine.segmenter.garment_mask(src, ctx.extra.get("garment_category", "top"))
    outs = engine.editor.color_variations(src, ctx.extra.get("colors") or [], mask, ctx.params.get("prompt", ""),
                                          progress=ctx.progress, seed=ctx.params.get("seed"))
    return {"images": publish_images(ctx, engine, outs)}


def h_inpaint(ctx, engine):
    p = ctx.params
    src = ctx.image(ctx.inputs.get("source_key"), mode="RGB")
    mask = ctx.image(ctx.inputs.get("mask_key"), mode="L")
    outs = engine.editor.inpaint(src, mask, p.get("prompt", ""), p.get("negative_prompt", ""),
                                 strength=float(p.get("strength") or 0.99), **_gen_kwargs(ctx))
    return {"images": publish_images(ctx, engine, outs)}


def h_outpaint(ctx, engine):
    p = ctx.params
    src = ctx.image(ctx.inputs.get("source_key"), mode="RGB")
    outs = engine.editor.outpaint(src, ctx.extra.get("expand") or {}, p.get("prompt", ""), p.get("negative_prompt", ""),
                                  **_gen_kwargs(ctx))
    return {"images": publish_images(ctx, engine, outs)}


def h_remove_object(ctx, engine):
    src = ctx.image(ctx.inputs.get("source_key"), mode="RGB")
    mask = ctx.image(ctx.inputs.get("mask_key"), mode="L")
    outs = engine.editor.remove_object(src, mask, ctx.params.get("prompt", ""), **_gen_kwargs(ctx))
    return {"images": publish_images(ctx, engine, outs)}


def h_replace_background(ctx, engine):
    src = ctx.image(ctx.inputs.get("source_key"), mode="RGB")
    bg = ctx.extra.get("background") or ctx.params.get("prompt") or ""
    if not bg:
        raise InvalidInput("replace_background needs a background description")
    outs = engine.editor.replace_background(src, bg, ctx.params.get("negative_prompt", ""), **_gen_kwargs(ctx))
    return {"images": publish_images(ctx, engine, outs)}


def h_remove_background(ctx, engine):
    src = ctx.image(ctx.inputs.get("source_key"))
    ctx.progress(0.2, "Segmenting")
    out = engine.editor.remove_background(src)
    return {"images": publish_images(ctx, engine, [out]), "product_id": ctx.extra.get("product_id")}


def h_face_refine(ctx, engine):
    src = ctx.image(ctx.inputs.get("source_key"), mode="RGB")
    out = engine.face_refiner.refine(src, ctx.params.get("prompt", ""), strength=float(ctx.params.get("strength") or 0.35),
                                     seed=ctx.params.get("seed"), progress=ctx.progress)
    return {"images": publish_images(ctx, engine, [out])}


def h_restore(ctx, engine):
    src = ctx.image(ctx.inputs.get("source_key"), mode="RGB")
    out = engine.restorer.restore(src, ctx.params.get("prompt", ""), seed=ctx.params.get("seed"), progress=ctx.progress)
    return {"images": publish_images(ctx, engine, [out])}


def h_upscale(ctx, engine):
    src = ctx.image(ctx.inputs.get("source_key"), mode="RGB")
    ctx.progress(0.1, "Upscaling")
    out = engine.upscaler.upscale(src, int(ctx.extra.get("scale", 2)), ctx.params.get("prompt", ""))
    return {"images": publish_images(ctx, engine, [out]), "method": out.quality.get("upscale_method")}


def h_relight(ctx, engine):
    src = ctx.image(ctx.inputs.get("source_key"), mode="RGB")
    kw = _gen_kwargs(ctx)
    outs = engine.editor.relight(src, ctx.extra.get("lighting"), ctx.params.get("prompt", ""),
                                 strength=float(ctx.params.get("strength") or 0.3), **kw)
    return {"images": publish_images(ctx, engine, outs)}


def h_lora_training(ctx, engine):
    refs = ctx.images(ctx.inputs.get("reference_keys") or [])
    e = ctx.extra
    res = engine.trainer.train(refs, trigger_word=e["trigger_word"], gender=e.get("gender", "female"),
                               steps=int(e.get("steps", 1200)), rank=int(e.get("rank", 16)),
                               learning_rate=float(e.get("learning_rate", 1e-4)), progress=ctx.progress)
    data = Path(res["path"]).read_bytes()
    up = ctx.client.upload(ctx.id, data, f"{e['trigger_word']}.safetensors", "application/octet-stream",
                           {"kind": "lora", "index": 0, "quality": {"final_loss": res["final_loss"]}})
    ctx.uploaded += 1
    return {"lora": up, "trigger_word": res["trigger_word"], "final_loss": res["final_loss"], "steps": res["steps"],
            "rank": res["rank"]}


HANDLERS = {
    "txt2img": h_txt2img, "img2img": h_img2img, "variation": lambda c, e: h_img2img(c, e, variation=True),
    "identity": h_identity, "photoshoot": h_identity, "tryon": h_tryon, "color_variation": h_color_variation,
    "inpaint": h_inpaint, "outpaint": h_outpaint, "remove_object": h_remove_object,
    "replace_background": h_replace_background, "remove_background": h_remove_background,
    "product_cutout": h_remove_background, "face_refine": h_face_refine, "restore": h_restore, "upscale": h_upscale,
    "relight": h_relight, "lora_training": h_lora_training,
}


def handle(ctx: JobContext, engine) -> dict:
    jt = ctx.job["job_type"]
    if jt not in HANDLERS:
        raise InvalidInput(f"Unsupported job type {jt}")
    ctx.progress(0.01, "Loading inputs")
    result = HANDLERS[jt](ctx, engine)
    if ctx.blocked:
        result["blocked_outputs"] = ctx.blocked
    return result
