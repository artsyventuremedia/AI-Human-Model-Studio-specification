# AI models & licensing

The source of truth is [`ai-engine/model-registry/models.yaml`](../../ai-engine/model-registry/models.yaml). The
API seeds its registry from the same file. Generated from it:

| Model | Tasks | Source | License | Commercial use | VRAM min / rec. (GB, unbenchmarked) |
|---|---|---|---|---|---|
| sdxl-base | txt2img, img2img, identity, photoshoot, variation, relight, color_variation | `stabilityai/stable-diffusion-xl-base-1.0` | CreativeML Open RAIL++-M | **allowed** | 10 / 24 |
| sd15-dev | txt2img, img2img, variation | `stable-diffusion-v1-5/stable-diffusion-v1-5` | CreativeML Open RAIL-M | **allowed** | 4 / 8 |
| sdxl-inpaint | inpaint, outpaint, remove_object, replace_background, face_refine, tryon, color_variation | `diffusers/stable-diffusion-xl-1.0-inpainting-0.1` | CreativeML Open RAIL++-M | **allowed** | 10 / 24 |
| ip-adapter-plus-face-sdxl | identity, photoshoot, tryon | `h94/IP-Adapter` | Apache-2.0 | **allowed** | 2 / 2 |
| ip-adapter-plus-sdxl | tryon | `h94/IP-Adapter` | Apache-2.0 | **allowed** | 2 / 2 |
| controlnet-openpose-sdxl | photoshoot, identity | `thibaud/controlnet-openpose-sdxl-1.0` | see model card | **review_required** | 3 / 4 |
| rembg-u2net | remove_background, product_cutout, replace_background, tryon | `rembg:u2net` | Apache-2.0 | **allowed** | 0 / 0 |
| realesrgan-x4plus | upscale, restore | `https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth` | BSD-3-Clause | **allowed** | 2 / 4 |
| sd-x4-upscaler | upscale | `stabilityai/stable-diffusion-x4-upscaler` | CreativeML Open RAIL++-M | **allowed** | 8 / 16 |
| falconsai-nsfw | safety | `Falconsai/nsfw_image_detection` | Apache-2.0 | **allowed** | 1 / 1 |
| clip-vit-h-face-similarity | quality | `laion/CLIP-ViT-H-14-laion2B-s32B-b79K` | MIT | **allowed** | 2 / 4 |
| insightface-antelopev2 |  | `insightface/antelopev2` | Non-commercial research only | **prohibited** | - / - |
| idm-vton |  | `yisol/IDM-VTON` | CC BY-NC-SA 4.0 | **prohibited** | - / - |
| ootdiffusion |  | `levihsu/OOTDiffusion` | CC BY-NC-SA 4.0 | **prohibited** | - / - |
| catvton |  | `zhengchong/CatVTON` | CC BY-NC-SA 4.0 | **prohibited** | - / - |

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
* **Pose:** prompt-guided until the ControlNet OpenPose licence is reviewed; skeleton presets go in
  `ai-engine/pose-library/`.
* **Video:** not part of the product scope; no video models are registered.
