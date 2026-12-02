# AI models & licensing

The source of truth is [`ai-engine/model-registry/models.yaml`](../../ai-engine/model-registry/models.yaml). The
API seeds its registry from the same file. Generated from it:

| Model | Task | Source | License | Commercial use | VRAM min / rec. (GB, unbenchmarked) | Checksum |
|---|---|---|---|---|---|---|
| sdxl-base | base | `stabilityai/stable-diffusion-xl-base-1.0` | CreativeML Open RAIL++-M | **allowed** | 10 / 24 | — |
| sd15-dev | base_dev | `stable-diffusion-v1-5/stable-diffusion-v1-5` | CreativeML Open RAIL-M | **allowed** | 4 / 8 | ✅ pinned |
| sdxl-inpaint | inpaint | `diffusers/stable-diffusion-xl-1.0-inpainting-0.1` | CreativeML Open RAIL++-M | **allowed** | 10 / 24 | — |
| sd15-inpaint-dev | inpaint_dev | `stable-diffusion-v1-5/stable-diffusion-inpainting` | CreativeML Open RAIL-M | **allowed** | 4 / 6 | ✅ pinned |
| ip-adapter-plus-face-sdxl | identity | `h94/IP-Adapter` | Apache-2.0 | **allowed** | 2 / 2 | — |
| ip-adapter-plus-sdxl | garment | `h94/IP-Adapter` | Apache-2.0 | **allowed** | 2 / 2 | — |
| ip-adapter-sd15-dev | identity_dev | `h94/IP-Adapter` | Apache-2.0 | **allowed** | 1 / 2 | ✅ pinned |
| ip-adapter-plus-sd15-garment-dev | garment_dev | `h94/IP-Adapter` | Apache-2.0 | **allowed** | 1 / 2 | ✅ pinned |
| controlnet-openpose-sdxl | pose | `xinsir/controlnet-openpose-sdxl-1.0` | Apache-2.0 | **allowed** | 3 / 4 | — |
| controlnet-openpose-sd15-dev | pose_dev | `lllyasviel/control_v11p_sd15_openpose` | CreativeML Open RAIL-M | **allowed** | 1 / 2 | — |
| controlnet-openpose-sdxl-thibaud | pose_legacy | `thibaud/controlnet-openpose-sdxl-1.0` | other - "refers to the OpenPose's one" (CMU academic, non-commercial research only) | **prohibited** | 3 / 4 | — |
| rembg-u2net | segmentation | `rembg:u2net` | Apache-2.0 | **allowed** | 0 / 0 | ✅ pinned |
| rembg-u2net-cloth-seg | cloth_segmentation | `rembg:u2net_cloth_seg` | MIT | **allowed** | 0 / 0 | ✅ pinned |
| realesrgan-x4plus | upscale | `https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth` | BSD-3-Clause | **allowed** | 2 / 4 | — |
| sd-x4-upscaler | upscale_diffusion | `stabilityai/stable-diffusion-x4-upscaler` | CreativeML Open RAIL++-M | **allowed** | 8 / 16 | — |
| falconsai-nsfw | safety | `Falconsai/nsfw_image_detection` | Apache-2.0 | **allowed** | 1 / 1 | — |
| clip-vit-h-face-similarity | face_similarity | `laion/CLIP-ViT-H-14-laion2B-s32B-b79K` | MIT | **allowed** | 2 / 4 | — |
| insightface-antelopev2 | face_embedding | `insightface/antelopev2` | Non-commercial research only | **prohibited** | - / - | — |
| idm-vton | tryon_model | `yisol/IDM-VTON` | CC BY-NC-SA 4.0 | **prohibited** | - / - | — |
| ootdiffusion | tryon_model | `levihsu/OOTDiffusion` | CC BY-NC-SA 4.0 | **prohibited** | - / - | — |
| catvton | tryon_model | `zhengchong/CatVTON` | CC BY-NC-SA 4.0 | **prohibited** | - / - | — |
| openpose-annotators-cmu | pose_detector | `lllyasviel/Annotators` | CMU OpenPose academic licence (non-commercial research only) | **prohibited** | 0 / 0 | — |

## Policy
* `allowed`: may be installed and activated after a recorded legal review.
* `restricted`: commercial use carries conditions (for example a revenue threshold); installation requires an
  explicit acknowledgement.
* `review_required`: cannot be installed or activated until reviewed.
* `prohibited`: non-commercial licences. They are never installed or activated, and the API refuses activation.

The installer (`ims-models install <name>`, see `ai-engine/scripts/install_models.py`) downloads **safetensors
only** (never pickle), pinned to a revision, and records or verifies SHA-256 checksums. The admin UI keeps an
audit trail of licence reviews (`model_licenses`).

**These licence classifications are engineering assessments, not legal advice. Have counsel confirm each one
before production use.**

## Approach notes
* **Identity:** IP-Adapter Plus Face + optional LoRA + CLIP-based similarity QC. InsightFace is prohibited
  (non-commercial). See ADR-004.
* **Try-on:** SDXL inpainting + IP-Adapter garment conditioning + colour/SSIM QC, because the public VTON models
  are CC BY-NC-SA.
* **Pose:** xinsir ControlNet OpenPose (Apache-2.0) on SDXL, ControlNet v1.1 OpenPose (OpenRAIL-M) on SD 1.5,
  conditioned on skeletons drawn in code (`ims_ai/skeletons.py`). There's no pose estimator, because the
  CMU-derived detectors are non-commercial. Licence research: `docs/legal/DRAFT-acceptable-use-ai-models.md`.
* **Video:** not part of the product scope; no video models are registered.
