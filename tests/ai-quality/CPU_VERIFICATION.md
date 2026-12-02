# CPU real-output verification: COMPLETED

- **Date:** 2026-12-02
- **Host:** Windows 11, Intel Iris Xe (no NVIDIA GPU), 31.7 GB RAM
- **Stack:** torch 2.15.0+cpu, diffusers 0.43.0
- **Script:** `tests/ai-quality/cpu_verify.py`. It uses the licence-gated installer, then the production
  `ims_ai.generation.ImageGenerator`. Nothing is mocked.

## Result

| | |
|---|---|
| Model | `sd15-dev`: `stable-diffusion-v1-5/stable-diffusion-v1-5`, CreativeML Open RAIL-M, commercial use allowed |
| Install | Licence-gated installer, safetensors only. SHA-256 recorded: `7028d75f…cb4d`. Took 48 min over a ~1 MB/s connection. |
| Generation | 512×512, 20 steps, seed 1234, CPU. Load 14.6 s, generate 502.9 s. |
| Output | [`cpu_verification.png`](cpu_verification.png): a photorealistic corporate portrait of an adult woman matching the prompt |
| Labels | PNG text `ai_generated=true`, `generator`, `digital_source_type` (IPTC *trainedAlgorithmicMedia*), XMP packet |

Metadata is in `cpu_verification.json`.

## What this proves, and what it doesn't
* **Proven:** the production install, load, generate and label path produces real photorealistic output.
* **Not proven:** SDXL quality, identity conditioning (IP-Adapter weights not installed), try-on and
  LoRA training. Those still need a GPU host.
* **CPU speed:** about 25 s per step at 512². CPU is for verification only; production targets NVIDIA GPUs.

---

# Identity consistency & virtual try-on: real weights (CPU, SD 1.5 dev stack)

Scripts: `tests/ai-quality/identity_tryon_verify.py` and `tests/ai-quality/tryon_verify.py`. Outputs and JSON reports
are in [`identity_tryon/`](identity_tryon/).

**Stack:**
- `sd15-dev` base
- `ip-adapter-sd15-dev` (IP-Adapter Plus Face + Plus, Apache-2.0)
- `sd15-inpaint-dev`
- `rembg-u2net-cloth-seg` (MIT)
- identity scoring with CLIP ViT-H, reusing the IP-Adapter image encoder

All weights were installed by the licence-gated installer with pinned checksums.

## Identity consistency (reference: `cpu_verification.png`)

The same prompt and seed were generated **with** identity conditioning and **without** it (baseline). See
[`contact_sheet.png`](identity_tryon/contact_sheet.png).

| Scene | With identity | Baseline | Note |
|---|---|---|---|
| Office, grey suit | **0.759** | 0.639 | +0.12 |
| Hotel, red gown | 0.694 (flagged `identity_drift`, < 0.72) | not scored | baseline face not detected |
| Street, denim jacket | not scored | not scored | face cropped at frame top; Haar detector missed it |

Visually, all three identity images show the **same woman** as the reference, and all baselines show different
people. Two caveats:
- The OpenCV Haar face detector limits scoring coverage. A stronger, commercially licensed face detector is
  recommended.
- The thresholds are uncalibrated.

## Virtual try-on (outfit replacement)

Garment: the denim jacket from `identity_street.png`, cut out by cloth parsing. Person: `identity_office.png`. See
[`tryon_v2_sheet.png`](identity_tryon/tryon_v2_sheet.png).

| Measurement | Result |
|---|---|
| Garment colour ΔE (CIEDE2000) | **6.0** (gate < 12) ✅ |
| Garment texture similarity (alignment-free) | **0.906** (gate ≥ 0.85) ✅ |
| Face pixels changed | **0.0** (face is excluded from the mask by design) |
| Identity similarity, input → result | 0.759 → 0.756 (preserved) |

The first try-on attempt failed visibly. These fixes followed:
- cloth parsing replaced the proportion-guess mask, which had covered the face
- the face is always excluded from the mask
- an architecture-matched inpainting model replaced the derived pipeline that produced blur
- an alignment-free texture gate replaced SSIM, which flags every re-posed garment

QC re-scoring of the earlier outputs: correct 0.906 ✅; wrong garments (suit 0.804, gown 0.643) and the broken
blur (0.598) all fail on texture **and** colour.

## Not verified here
- **SDXL quality:** needs an NVIDIA GPU.
- **LoRA identity training:** CUDA only by design.

`tests/gpu/run_gpu_acceptance.sh` runs all of the above on the production SDXL stack, plus LoRA training, on any
NVIDIA host.

---

# Pose control: real weights (CPU, SD 1.5 + ControlNet v1.1 OpenPose + IP-Adapter identity)

Script: `tests/ai-quality/pose_verify.py`. The skeletons are drawn in code (`ims_ai/skeletons.py`); no pose
estimator or CMU weights are involved. See [`pose_sheet.png`](identity_tryon/pose_sheet.png).

| Pose | Pose followed | Same identity (visual) | Face size | Score |
|---|---|---|---|---|
| Arms crossed | ✅ exact | ✅ | 64 px | 0.605, now flagged *low confidence* |
| Hands on hips | ◐ hands at the hips (in pockets) | ✅ | 64 px | 0.595, low confidence |
| Walking | ◐ subtle stride; a frontal walk barely differs from standing in 2D | ✅ | 60 px | 0.654, low confidence |

**Finding:** full-body shots make faces too small (about 60 px) for a reliable CLIP face-crop score. These were
false `identity_drift` alarms. Faces under 80 px are now flagged `identity_low_confidence` and excluded from the
model's rolling identity report. Portraits (98 px or more) are still scored and gated.
