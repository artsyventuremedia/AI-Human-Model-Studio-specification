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

1. Segment the garment region on the target. For a new image, use the model's identity plus a garment
   description; for outfit replacement, segment the existing image with human parsing.
2. Inpaint that region with SDXL Inpainting, conditioned on the product image through IP-Adapter Plus
   (Apache-2.0), at `preserve_strength`.
3. Run **garment QC:** CIEDE2000 colour difference between the product's dominant colours (`products.color_profile`)
   and the generated garment region, plus SSIM of texture patches. Results are stored in
   `generated_assets.quality.garment`; failures are flagged and await human review (`review_status`).

If a commercially licensed dedicated try-on model becomes available, add it to the registry with task `tryon`.
The handler selects it automatically, with no API change.
