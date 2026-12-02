#!/usr/bin/env bash
# Deploy a standalone GPU inference worker on a Linux GPU host (cloud or private infrastructure).
# The worker only makes OUTBOUND HTTPS calls to the API; open NO inbound ports on this host.
#
#   ./deploy_worker.sh --api-url https://studio.example.com --token "$IMS_WORKER_TOKEN" \
#       --pools image,edit,cpu --location cloud [--org-id <uuid>] [--gpus all|0|1] [--image registry/ims/worker:1.0.0]
set -euo pipefail

API_URL=""; TOKEN="${IMS_WORKER_TOKEN:-}"; POOLS="image,edit,cpu"; LOCATION="cloud"; ORG_ID=""
GPUS="all"; IMAGE="ims-worker:latest"; MODELS_DIR="/srv/ims/models"; NAME=""

usage() { sed -n '2,7p' "$0"; exit 1; }
while [[ $# -gt 0 ]]; do
  case "$1" in
    --api-url) API_URL="$2"; shift 2 ;;
    --token) TOKEN="$2"; shift 2 ;;
    --pools) POOLS="$2"; shift 2 ;;
    --location) LOCATION="$2"; shift 2 ;;
    --org-id) ORG_ID="$2"; shift 2 ;;
    --gpus) GPUS="$2"; shift 2 ;;
    --image) IMAGE="$2"; shift 2 ;;
    --models-dir) MODELS_DIR="$2"; shift 2 ;;
    --name) NAME="$2"; shift 2 ;;
    -h|--help) usage ;;
    *) echo "Unknown option $1"; usage ;;
  esac
done

[[ -n "$API_URL" && -n "$TOKEN" ]] || { echo "--api-url and --token are required"; usage; }
[[ "$LOCATION" =~ ^(cloud|private)$ ]] || { echo "--location must be cloud or private (desktop agents use the app)"; exit 1; }
[[ "$LOCATION" != "private" || -n "$ORG_ID" ]] || { echo "--org-id is required for private workers"; exit 1; }
[[ "$API_URL" == https://* || "$API_URL" == http://api:* || "$API_URL" == http://localhost* ]] \
  || { echo "Refusing non-HTTPS API URL for a remote worker"; exit 1; }

command -v docker >/dev/null || { echo "docker not installed; run install_nvidia_ubuntu.sh first"; exit 1; }
docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi >/dev/null \
  || { echo "GPU not accessible from containers"; exit 1; }
[[ -d "$MODELS_DIR" ]] || { echo "Models dir $MODELS_DIR missing. Install licence-verified weights first (install_models.sh)."; exit 1; }

NAME="${NAME:-ims-worker-${POOLS//,/-}}"
GPU_FLAG="--gpus all"; [[ "$GPUS" != "all" ]] && GPU_FLAG="--gpus device=${GPUS}"

docker rm -f "$NAME" >/dev/null 2>&1 || true
# shellcheck disable=SC2086
docker run -d --name "$NAME" --restart unless-stopped $GPU_FLAG \
  --read-only --tmpfs /tmp:rw,size=50g --security-opt no-new-privileges \
  -e IMS_API_URL="$API_URL" -e IMS_WORKER_TOKEN="$TOKEN" -e IMS_MODELS_DIR=/models -e HF_HOME=/models/hf-cache \
  -e HF_HUB_OFFLINE=1 ${ORG_ID:+-e IMS_WORKER_ORG_ID="$ORG_ID"} \
  -v "$MODELS_DIR":/models:ro \
  -p 127.0.0.1:9400:9400 \
  "$IMAGE" ims-worker --pools "$POOLS" --location "$LOCATION" ${ORG_ID:+--org-id "$ORG_ID"}

echo "Worker $NAME started. Logs: docker logs -f $NAME"
echo "Metrics bound to 127.0.0.1:9400 only (scrape via a local agent or SSH tunnel)."
