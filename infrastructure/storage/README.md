# Object storage

All image, LoRA and consent-document binaries live in S3-compatible object storage. PostgreSQL holds only
the metadata and storage keys.

| Environment | Backend | Notes |
|---|---|---|
| Local dev without Docker | `IMS_STORAGE_BACKEND=local` | Files under `IMS_STORAGE_LOCAL_PATH` |
| Docker Compose | SeaweedFS S3 gateway (`objectstore` service) | Bucket created automatically by the API on first use; access restricted to the generated S3 key; backups via rclone |
| Cloud | S3 / GCS (S3 interop) / Azure via S3 gateway | See `infrastructure/terraform` (SSE-KMS, versioning, TLS-only policy) |

Asset delivery goes through the API's HMAC-signed, expiring URLs (`/api/v1/files/...`), never through public
bucket URLs. To put a CDN in front, cache `/api/v1/files/*` keyed on the full URL, including `exp` and `sig`. The
signatures are hour-bucketed, so URLs stay cache-friendly within a window.

Retention: soft-deleted assets are purged by the Celery `retention` task after the organization's
`retention_days` policy expires. Back up with `scripts/backup.sh` / `scripts/backup.ps1`.
