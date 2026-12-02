# Installation & production deployment

## 1. Requirements

| Component | Minimum |
|---|---|
| Application host | Linux x86-64, 8 vCPU, 32 GB RAM, 200 GB SSD, Docker 24+ with Compose v2 |
| GPU host (per worker) | NVIDIA GPU (see the sizing notes below), recent driver, NVIDIA Container Toolkit |
| Object storage | S3-compatible (MinIO is included, or AWS S3 / Ceph / R2) |
| Database | PostgreSQL 16 (the bundled container, or managed) |
| DNS / TLS | a domain and a TLS certificate for NGINX |

**GPU sizing has not been benchmarked yet.** The numbers in `infrastructure/gpu-workers/README.md` are starting
assumptions: SDXL with IP-Adapter at fp16 needs roughly 12–16 GB VRAM, and LoRA training 24–48 GB+.
Validate them with your chosen weights, resolution and batch sizes before buying hardware. The platform makes no
promises about generation speed.

## 2. Single-server install (Docker Compose)

```bash
git clone <repo> ims && cd ims
cp .env.example .env            # fill in every secret; generate keys as described inside the file
# IMS_ENCRYPTION_KEY: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
docker compose build
docker compose up -d            # postgres, redis, minio, migrate (alembic + seed), api, celery, web, nginx
docker compose --profile monitoring up -d       # prometheus, grafana, exporters
docker compose exec api python -m app.cli create-admin admin@yourco.com
```

The `migrate` one-shot service runs `alembic upgrade head` and the idempotent seed before the API starts. Schema
changes always go through Alembic.

## 3. GPU workers

GPU workers make **outbound** HTTPS requests to the API only, and never accept inbound connections.

```bash
# on each GPU host (Ubuntu 22.04/24.04)
sudo infrastructure/gpu-workers/install_nvidia_ubuntu.sh       # driver + container toolkit (idempotent)
infrastructure/gpu-workers/install_models.sh                   # licence-gated weight download into /models
infrastructure/gpu-workers/deploy_worker.sh                    # runs workers/inference container per pool
# or on the app host with a GPU:
docker compose --profile gpu up -d gpu-worker-image
```

* **Pools:** run separate worker processes for `image`, `edit` and `training` so that heavy jobs never
  block image generation.
* **Private infrastructure:** customer-hosted workers start with `--location private --org-id <org uuid>` and
  only serve that organization.
* **Local GPUs:** desktop users enable the local agent in the desktop app (*Local GPU & Offline*). It
  authenticates with device credentials.

A worker that has no usable GPU, or that's missing licensed weights, reports `unavailable` with the reason, and
admins see this under *Admin → Workers*. Jobs stay queued with a visible message; nothing is simulated.

## 4. Model weights & licensing

1. Review `ai-engine/model-registry/models.yaml` and `docs/ai-models/README.md`.
2. Have legal confirm each licence. Record the review in *Admin → AI Models* (`license_reviewed_by`). Activation
   is refused until a review is recorded, and is always refused for `prohibited` licences.
3. Install with the registry installer. It downloads only approved entries, uses safetensors only and verifies
   checksums.

## 5. Kubernetes

Use the overlays in `infrastructure/kubernetes` (Kustomize):

```bash
kubectl apply -k infrastructure/kubernetes/overlays/staging
```

Default-deny NetworkPolicies give GPU workers egress to the API and storage only. The README there also covers
managed PostgreSQL and Redis, HPA, GPU node pools and ingress.

## 6. Security checklist (production)

- [ ] Every secret in `.env` / Kubernetes secrets is unique and random: `IMS_SECRET_KEY`, `IMS_ENCRYPTION_KEY`,
      `IMS_WORKER_TOKEN`, the database, MinIO and the backup key.
- [ ] TLS certificate installed in NGINX; HSTS enabled.
- [ ] `IMS_ENVIRONMENT=production`, and `IMS_CORS_ORIGINS` limited to your web origin.
- [ ] Postgres, Redis and MinIO on the internal network only.
- [ ] Worker endpoint allow-list configured (`infrastructure/nginx/worker-allowlist.conf`).
- [ ] An admin with MFA enabled; `require_mfa` policy set for enterprise orgs.
- [ ] Malware scanning: put ClamAV or an equivalent in front of uploads if your threat model requires it. Uploads
      are already re-encoded, which strips embedded payloads; documents (PDF consent forms) aren't re-encoded.
- [ ] Monitoring alerts routed (Alertmanager / on-call).
- [ ] Backups scheduled and a **restore drill** done (below).

## 7. Backup & recovery

| What | How |
|---|---|
| Database | Nightly Celery task (`app.tasks.scheduled_backup`) uploads `pg_dump` → gzip → Fernet-encrypted copies to `backups/` in object storage; *Admin → Backups* starts one on demand. `scripts/backup.sh` also does pg_dump + AES-256 (openssl) + `mc mirror` of the bucket, with retention. |
| Object storage | Use bucket versioning/replication (MinIO site replication or S3 CRR), plus `scripts/backup.sh`. |
| Restore | `scripts/restore.sh --confirm <backup file>` (decrypt → `pg_restore --clean`). Then run `alembic upgrade head` to bring older backups up to the current schema. |
| Drill | At least once a quarter: restore into a staging stack, run `scripts/run-tests.sh` plus a manual login, and check that a recent image is visible. |

## 8. Upgrades

```bash
git pull && docker compose build && docker compose up -d migrate && docker compose up -d
```

Migrations are forward-only in production. Take a backup first.
