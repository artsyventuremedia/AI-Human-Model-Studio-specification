# Database

PostgreSQL 16, with UUID primary keys, `created_at`/`updated_at` timestamps (timestamptz), foreign keys with
explicit `ON DELETE` behaviour, and JSONB for flexible configuration. All tables are defined in
`services/api/app/models.py`. Migrations live in `services/api/alembic/versions`, and the full generated DDL is in
`database/schemas/schema_postgresql.sql`.

```bash
cd services/api
alembic upgrade head            # apply migrations (IMS_DATABASE_URL must be set)
python -m app.cli seed          # roles, permissions, categories, model registry, system config (idempotent)
alembic revision --autogenerate -m "describe change"   # after editing models.py
alembic check                   # CI: fails if models and migrations drift
```

## Tables (50)

| Domain | Tables |
|---|---|
| Identity & access | `users`, `roles`, `permissions`, `role_permissions`, `user_roles`, `user_settings`, `user_sessions`, `api_keys`, `devices` |
| Tenancy | `organizations`, `organization_members` |
| Billing | `subscriptions`, `billing_transactions`, `usage_records`, `usage_quotas`, `storage_records` |
| Model identities | `model_categories`, `model_profiles`, `model_references`, `model_versions`, `identity_training_jobs`, `consent_records` |
| Generation | `generation_jobs`, `generation_parameters`, `generated_assets`, `image_variations`, `image_edits`, `asset_tags` |
| Projects & assets | `projects`, `asset_folders`, `project_assets` |
| Studios | `photoshoots`, `products`, `garment_assets`, `outfits` |
| Influencers & brands | `influencer_profiles` (kind = influencer or ambassador), `brands`, `campaigns`, `content_calendar` |
| AI infrastructure | `model_registry`, `model_licenses`, `gpu_workers`, `worker_heartbeats` |
| Operations | `audit_logs`, `error_logs`, `moderation_events`, `content_reports`, `notifications`, `system_config`, `backup_records` |

### Key indexes
* `ix_jobs_queue (status, priority, created_at)` serves the worker claim query (`FOR UPDATE SKIP LOCKED`).
* `ix_usage_user_day (user_id, day)` serves quota checks.
* `org_id` and `owner_id` are indexed on every tenant table.
* Unique constraints include `model_profiles.model_code`, `(model_id, version)`, `(org_id, user_id)` membership,
  `(asset_id, tag)` and `(task, name)` in the registry.

### Tenancy
Tenant tables include `owner_id` (creator) and `org_id` (tenant) through `TenantMixin`, and every API query is
scoped by `org_id`.

### Sensitive data
`consent_records.subject_name`, `consent_records.subject_contact` and `users.mfa_secret` are encrypted at the
application layer (`EncryptedString`, Fernet). For disk-level encryption at rest, use encrypted volumes or the
managed database's encryption.

### Binary data
Images, LoRA weights, consent documents and backups are kept in object storage. The database stores only
keys, sizes and SHA-256 hashes (`storage_records`).
