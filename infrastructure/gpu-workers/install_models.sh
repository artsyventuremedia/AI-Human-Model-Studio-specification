#!/usr/bin/env bash
# Licence-gated model weight installation for GPU hosts.
# Delegates to the worker image's model manager, which installs only registry entries whose
# commercial_use is "allowed" (or "restricted" with --accept-restricted) and verifies checksums.
#
#   ./install_models.sh --models-dir /srv/ims/models --tasks base,inpaint,identity,segmentation,upscale,safety
set -euo pipefail
MODELS_DIR="/srv/ims/models"; TASKS="base,inpaint,identity,segmentation,upscale,safety"; IMAGE="ims-worker:latest"
EXTRA=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --models-dir) MODELS_DIR="$2"; shift 2 ;;
    --tasks) TASKS="$2"; shift 2 ;;
    --image) IMAGE="$2"; shift 2 ;;
    --accept-restricted) EXTRA+=("--accept-restricted"); shift ;;
    *) echo "Unknown option $1"; exit 1 ;;
  esac
done
mkdir -p "$MODELS_DIR"
echo "Installing models for tasks: $TASKS into $MODELS_DIR"
echo "Only licence-approved registry entries will be downloaded. Review docs/ai-models before production use."
docker run --rm -e HF_HOME=/models/hf-cache ${HF_TOKEN:+-e HF_TOKEN="$HF_TOKEN"} \
  -v "$MODELS_DIR":/models "$IMAGE" ims-models install --models-dir /models --tasks "$TASKS" "${EXTRA[@]}"
