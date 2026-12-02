# ADR-004: Identity consistency and virtual try-on with commercially usable weights

**Status:** accepted. Licences must be re-verified by legal before production.

## Identity consistency

Text prompts alone don't keep a face consistent. The engine stacks several mechanisms, each controllable by
the user:

1. **Reference-image conditioning:** IP-Adapter *Plus Face* for SDXL (Apache-2.0) conditioned on up to four
   approved references, with the primary reference first. Strength is per model, can be overridden per request,
   and is scaled by `quality_mode`.
2. **Optional identity LoRA:** a per-model low-rank adapter trained on at least four approved references
   (`identity_training_jobs`), with a unique trigger token.
3. **Structured appearance attributes:** the model's saved attributes are re-applied on every generation, and
   only explicitly overridden ones change (outfit, scene, pose and so on).
4. **Pose conditioning:** ControlNet OpenPose when a licensed model is activated. Otherwise pose is
   prompt-guided, and the worker records the downgrade.
5. **Measurable evaluation:** each output gets an `identity_similarity` score, computed as the cosine similarity
   of CLIP embeddings of face crops against the references. Scores accumulate in `model_profiles.identity_report`
   (mean, min, count below threshold), and outputs under `qc.identity_min_similarity` are flagged `identity_drift`.
6. **Quality-based regeneration:** `quality_mode=max_identity` generates extra candidates and keeps the best by
   similarity. `fast` disables the extra passes. Speed is never traded for identity silently.
7. **User-controlled approval:** generated reference sets are stored `approved=false` and don't condition future
   generations until the user approves them. Every change creates a `model_versions` snapshot, and any version can
   be restored.

InsightFace / ArcFace models (antelopev2, buffalo_l) give better face embeddings, but their weights are licensed
for **non-commercial research only**. The registry marks them `prohibited`, and the admin API refuses to activate
them.

The product never promises perfect identity preservation. The UI shows similarity scores and flags.

## Virtual try-on

The well-known open try-on models (IDM-VTON, OOTDiffusion, CatVTON) are released under **CC BY-NC-SA**, which
prohibits commercial use, so they're registered as `prohibited`. The commercial pipeline is:

1. **Segment the garment region** with the U²-Net cloth-parsing model (`rembg-u2net-cloth-seg`, MIT). It returns
   upper-body, lower-body and full-outfit masks, and product categories map onto them. Accessories, or images where
   the parser finds nothing, fall back to a person-silhouette proportion heuristic.
2. **Protect the face:** detected faces, plus a 25% margin, are always removed from the garment mask. Verified:
   zero face pixels changed. This was added after the proportion heuristic covered a reclining model's face.
3. **Inpaint** the masked region with an inpainting model whose architecture matches the base: SDXL Inpainting
   in production, SD 1.5 Inpainting for dev/CPU. It's conditioned on the product image through IP-Adapter Plus
   (Apache-2.0) at `preserve_strength`, plus the identity adapter.
4. **Run garment QC** with two gates, stored in `generated_assets.quality.garment`:
   * colour: CIEDE2000 between the product's dominant colours and the generated region (≤ 12)
   * texture: an alignment-free signature (gradient-orientation and LBP histograms plus edge density, measured on
     the fabric interior) with similarity ≥ 0.85

   Pixel-aligned SSIM is reported for information only, because a garment on a posed body is never aligned with
   its flat product photo, so SSIM would flag nearly every valid result. Failures await human review
   (`review_status`). The thresholds are provisional, calibrated on a small sample; recalibrate on your catalogue.

If a commercially licensed dedicated try-on model becomes available, add it to the registry with task `tryon`.
The handler selects it automatically, with no API change.

## Architecture pairing (added 2026-12-02)

IP-Adapters and inpainting weights only work with the base architecture they were trained for. The engine pairs
them automatically:

| Base | Identity / garment adapters | Inpainting |
|---|---|---|
| `base` (SDXL) | `identity` / `garment` | `inpaint` |
| `base_dev` (SD 1.5) | `identity_dev` / `garment_dev` | `inpaint_dev` |

A job type is advertised only when a complete pair is installed. Adapter state is tracked on the **shared UNet**,
not on individual pipelines, because `from_pipe()` pipelines share one UNet. The identity scorer reuses the
IP-Adapter's CLIP ViT-H/14 image encoder when the dedicated scorer model isn't installed, which avoids a duplicate
multi-GB download. Real-weight results are in `tests/ai-quality/CPU_VERIFICATION.md`.
