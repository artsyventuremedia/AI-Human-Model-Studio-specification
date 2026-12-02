# GPU inference worker. Build from the repository root:
#   docker build -f workers/inference/Dockerfile -t ims-worker .
# Run with the NVIDIA Container Toolkit:
#   docker run --gpus all -e IMS_API_URL=... -e IMS_WORKER_TOKEN=... -e IMS_WORKER_POOLS=image,edit \
#              -v ims-models:/models ims-worker
FROM nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    IMS_MODELS_DIR=/models HF_HOME=/models/.hf U2NET_HOME=/models/.u2net

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3.11 python3.11-venv python3-pip libgl1 libglib2.0-0 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && python3.11 -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

COPY workers/inference/requirements.txt /tmp/requirements.txt
RUN pip install --upgrade pip \
    && pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cu124 \
    && pip install -r /tmp/requirements.txt

COPY ai-engine /opt/ims/ai-engine
COPY workers/inference /opt/ims/worker
RUN pip install /opt/ims/ai-engine /opt/ims/worker

# Non-root runtime user; model volume owned by it.
RUN useradd --create-home --uid 10001 ims && mkdir -p /models && chown -R ims:ims /models
USER ims
WORKDIR /home/ims
VOLUME ["/models"]
# Prometheus metrics (keep on the private monitoring network only)
ENV IMS_METRICS_PORT=9400
EXPOSE 9400
# Model management inside the image:  docker run ... ims-worker-image ims-models install sdxl-base

HEALTHCHECK --interval=60s --timeout=10s CMD python -c "import ims_ai, ims_worker" || exit 1
# Default command runs the worker; override with e.g. `ims-models list`
CMD ["ims-worker"]
