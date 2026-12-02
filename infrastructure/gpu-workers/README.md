# GPU worker hosts

## 1. Prepare the host (Ubuntu 22.04 / 24.04)

```bash
sudo ./install_nvidia_ubuntu.sh       # driver + Docker + NVIDIA Container Toolkit (reboot if prompted, then re-run)
```

## 2. Install licence-verified weights

```bash
./install_models.sh --models-dir /srv/ims/models --tasks base,inpaint,identity,segmentation,upscale,safety
```

The installer uses the model registry. Entries marked `review_required` or `prohibited` are never downloaded.
`restricted` entries (licences with conditions such as revenue thresholds) require
`--accept-restricted` **after** your legal team has confirmed eligibility.

## 3. Start a worker

```bash
./deploy_worker.sh --api-url https://studio.example.com --token "$IMS_WORKER_TOKEN" --pools image,edit,cpu --location cloud
./deploy_worker.sh --api-url https://studio.example.com --token "$IMS_WORKER_TOKEN" --pools training --gpus 1 --name ims-training
```

Workers only make **outbound** HTTPS requests: they pull jobs, download inputs and upload results. Do not open
inbound ports. Metrics bind to `127.0.0.1:9400`.

- **Private-infrastructure workers** (`--location private --org-id <uuid>`) only take jobs for that organization.
- **Desktop local agents** register through the Windows app with device authentication, not with this script.

## Sizing notes

> **These figures are planning assumptions, not guarantees.** Validate them with the benchmark suite
> (`tests/performance`) against the exact model versions, resolutions, step counts and concurrency you deploy.
> Generation times are not promised until those benchmarks exist.

| Pool | Typical workload | Starting point | Notes |
|---|---|---|---|
| image | SDXL-class txt2img / img2img, IP-Adapter identity, ControlNet pose | 24 GB VRAM minimum; 48 GB class recommended for production (several pipelines resident) | Each additional resident pipeline (inpaint, ControlNet, IP-Adapter encoders) adds VRAM. |
| edit | inpaint/outpaint, upscaling, restoration | 16–24 GB | Can share a GPU with `image` at low volume. |
| cpu | background removal, product cut-outs | No GPU; 4+ vCPU, 8 GB RAM | Runs on the image worker by default. |
| training | identity LoRA fine-tuning | 48–80 GB class | Batch overnight. Keep `replicas: 0` until offered. |

Other recommendations:

- **Host RAM:** at least 2× the VRAM. **Storage:** NVMe, about 200–500 GB for weights plus cache.
- **Local development** target from the spec: an RTX 5090-class card (32 GB), 128 GB RAM and 2 TB NVMe.
- Measure with `nvidia-smi dmon` and the Grafana *GPU memory* panel. The `GpuMemoryNearlyFull` alert fires above 95%.
