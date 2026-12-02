#!/usr/bin/env bash
# GPU acceptance run (production SDXL stack). Run on a Linux host with an NVIDIA GPU (>= 24 GB VRAM recommended),
# NVIDIA driver + CUDA, Python 3.12 and this repository checked out.
#
#   HF_TOKEN=hf_xxx bash tests/gpu/run_gpu_acceptance.sh
#
# What it does (all through the production code paths, results in tests/gpu/results/):
#   1. installs the licence-approved SDXL weights via the registry installer (safetensors only, checksummed)
#   2. identity consistency on SDXL + IP-Adapter Plus Face, with baseline comparison  (identity_tryon_verify.py)
#   3. virtual try-on on SDXL inpainting + cloth parsing + garment IP-Adapter         (tryon_verify.py)
#   4. LoRA identity training (CUDA only) followed by a generation using the adapter  (lora_verify.py)
#   5. full stack: API + worker + SDXL end to end                                     (full_stack_e2e.py --real)
set -euo pipefail
cd "$(dirname "$0")/../.."
command -v nvidia-smi >/dev/null || { echo "nvidia-smi not found - this script needs an NVIDIA GPU host"; exit 1; }
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
OUT=tests/gpu/results; mkdir -p "$OUT"
export IMS_MODELS_DIR="${IMS_MODELS_DIR:-$PWD/.models}" IMS_SAFETY_REQUIRED="${IMS_SAFETY_REQUIRED:-1}"

python3 -m venv .venv-gpu
. .venv-gpu/bin/activate
pip install -q --upgrade pip
pip install -q torch --index-url https://download.pytorch.org/whl/cu124
pip install -q -r workers/inference/requirements.txt -r services/api/requirements.txt httpx pyyaml
pip install -q -e ai-engine -e workers/inference

ims-models install sdxl-base sdxl-inpaint ip-adapter-plus-face-sdxl ip-adapter-plus-sdxl \
  rembg-u2net rembg-u2net-cloth-seg realesrgan-x4plus falconsai-nsfw 2>&1 | tee "$OUT/install.log"

python -c "import sys; sys.path.insert(0,'ai-engine'); from ims_ai.engine import Engine; e=Engine(); \
print({jt: e.job_type_status(jt) for jt in ['txt2img','identity','photoshoot','tryon','inpaint','upscale','lora_training']})" \
  | tee "$OUT/capabilities.txt"

python tests/ai-quality/identity_tryon_verify.py 2>&1 | tee "$OUT/identity.log"
python tests/ai-quality/tryon_verify.py 2>&1 | tee "$OUT/tryon.log"
python tests/gpu/lora_verify.py 2>&1 | tee "$OUT/lora.log"
python tests/e2e/full_stack_e2e.py --real 2>&1 | tee "$OUT/full_stack.log"
cp -r tests/ai-quality/identity_tryon "$OUT/" 2>/dev/null || true
echo "GPU acceptance finished - review $OUT (images + JSON reports)."
