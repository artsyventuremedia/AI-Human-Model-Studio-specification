# Installation & production deployment

## 1. Requirements

| Component | Minimum |
|---|---|
| Application host | Linux x86-64, 8 vCPU, 32 GB RAM, 200 GB SSD, Docker 24+ with Compose v2 |
| GPU host (per worker) | NVIDIA GPU (see the sizing notes below), recent driver, NVIDIA Container Toolkit |
| Object storage | S3-compatible (SeaweedFS is included, or AWS S3 / Ceph / R2) |
| Database | PostgreSQL 16 (the bundled container, or managed) |
| DNS / TLS | a domain and a TLS certificate for NGINX |

**GPU sizing has not been benchmarked yet.** The numbers in `infrastructure/gpu-workers/README.md` are starting
assumptions: SDXL with IP-Adapter at fp16 needs roughly 12–16 GB VRAM, and LoRA training 24–48 GB+.
Validate them with your chosen weights, resolution and batch sizes before buying hardware. The platform makes no
promises about generation speed.

## 2. Single-server install (Docker Compose)

```bash
git clone <repo> ims && cd ims
scripts/generate-env.sh --admin-email admin@yourco.com   # .env with random secrets for every placeholder (mode 600)
#   then set IMS_PUBLIC_BASE_URL / IMS_CORS_ORIGINS to your domain
scripts/self-signed-cert.sh studio.yourco.com              # testing only - install a real certificate for production
#   (infrastructure/nginx/certs/fullchain.pem + privkey.pem)
docker compose up -d --build    # postgres, redis, objectstore (SeaweedFS S3), clamav, migrate, api, celery, web, nginx
docker compose ps               # all services should report "healthy" (ClamAV needs a few minutes for signatures)
docker compose --profile monitoring up -d       # prometheus, grafana, exporters
```

The `migrate` one-shot service runs `alembic upgrade head` and the idempotent seed before the API starts. Schema
changes always go through Alembic. The bootstrap admin printed by `generate-env.sh` should change its password at
first login, or create admins with `docker compose exec api python -m app.cli create-admin you@yourco.com`.

**Verified deployment (2026-12-02):**
- **Environment:** Docker Engine 29.1 + Compose 2.40 on Ubuntu 26.04 (WSL2). All 9 services became healthy.
- **Smoke test:** `tests/deploy/compose_smoke.py https://<host> <admin> <password>` passed 16/16. It covers:
  - HTTPS with HSTS, and HTTP→HTTPS redirect
  - admin login, registration and seeded data
  - an upload stored in S3 storage and served back through a signed URL
  - the EICAR test file rejected by the real ClamAV
  - a generation job queued with the honest no-GPU message
  - an encrypted backup completed through Celery
  - metrics not publicly exposed
- **`scripts/backup.sh`:** produced an AES-256 database dump plus an rclone mirror of the bucket.

**Object storage:** MinIO no longer publishes community container images, so Compose ships **SeaweedFS** (Apache-2.0,
S3 API). Any S3 service works instead: set `IMS_S3_ENDPOINT_URL` and the keys, and remove the `objectstore` service.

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
      `IMS_WORKER_TOKEN`, the database, S3 object storage and the backup key.
- [ ] TLS certificate installed in NGINX; HSTS enabled.
- [ ] `IMS_ENVIRONMENT=production`, and `IMS_CORS_ORIGINS` limited to your web origin.
- [ ] Postgres, Redis and object storage on the internal network only.
- [ ] Worker endpoint allow-list configured (`infrastructure/nginx/worker-allowlist.conf`).
- [ ] An admin with MFA enabled; `require_mfa` policy set for enterprise orgs.
- [ ] Malware scanning: put ClamAV or an equivalent in front of uploads if your threat model requires it. Uploads
      are already re-encoded, which strips embedded payloads; documents (PDF consent forms) aren't re-encoded.
- [ ] Monitoring alerts routed (Alertmanager / on-call).
- [ ] Backups scheduled and a **restore drill** done (below).

## 7. Backup & recovery

| What | How |
|---|---|
| Database | Nightly Celery task (`app.tasks.scheduled_backup`) uploads `pg_dump` → gzip → Fernet-encrypted copies to `backups/` in object storage; *Admin → Backups* starts one on demand. `scripts/backup.sh` also does pg_dump + AES-256 (openssl) + `rclone sync` of the bucket, with retention. |
| Object storage | Use bucket versioning/replication (SeaweedFS replication or S3 CRR), plus `scripts/backup.sh`. |
| Restore | `scripts/restore.sh --confirm <backup file>` (decrypt → `pg_restore --clean`). Then run `alembic upgrade head` to bring older backups up to the current schema. |
| Drill | At least once a quarter: restore into a staging stack, run `scripts/run-tests.sh` plus a manual login, and check that a recent image is visible. |

## 8. Upgrades

```bash
git pull && docker compose build && docker compose up -d migrate && docker compose up -d
```

Migrations are forward-only in production. Take a backup first.

## 9. Payments (Stripe)

Billing defaults to **manual invoices**: admins mark them paid under *Admin → Billing*. To take card payments:

1. In the Stripe Dashboard, create a **recurring Price** for each plan and cycle (creator, professional and
   business; monthly and annual), plus a **one-time Price** for each credit pack (small, medium, large). The
   amounts should match `EDITIONS` and `CREDIT_PACKS` in `services/api/app/api/billing.py`.
2. Add a webhook endpoint `https://<your-domain>/api/v1/billing/webhooks/stripe` with these events:
   `checkout.session.completed`, `invoice.paid`, `invoice.payment_failed`, `customer.subscription.deleted`.
3. Set `IMS_PAYMENT_PROVIDER=stripe`, `IMS_STRIPE_SECRET_KEY`, `IMS_STRIPE_WEBHOOK_SECRET` and the
   `IMS_STRIPE_PRICES` JSON in `.env`, then run `docker compose up -d`.
4. Enable the **Customer Portal** in Stripe (Settings → Billing → Customer portal) so owners can manage their card,
   invoices and cancellation.
5. Test end to end with Stripe **test mode** keys and card `4242 4242 4242 4242`, then switch to live keys.

**How it works:**
- **Checkout:** customers pay on Stripe-hosted Checkout, so no card data reaches this platform.
- **Webhooks:** every webhook is verified with HMAC-SHA256 and a 5-minute replay window, then applied
  **exactly once** (the `payment_events` table), even when Stripe retries.
- **Renewals:** each renewal (`invoice.paid`) grants the plan's monthly credits.
- **Failed payments:** the owner is notified.
- **Cancellation:** the organization returns to the Creator plan.
- **Verification:** `services/api/tests/test_stripe.py` runs these flows against a mock of the Stripe API. They have
  **not** run against Stripe itself, which needs your keys.
- **Desktop app:** Checkout opens inside the desktop window. Opening it in the system browser instead is a
  possible later refinement.
