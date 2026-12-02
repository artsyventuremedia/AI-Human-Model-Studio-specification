# ADR-002: Multi-tenancy, authentication and responsible-AI controls

**Status:** accepted

## Tenancy
* **Organizations:**
  * Every user gets a personal organization at registration.
  * Team organizations have members with the roles owner, admin, member or viewer, plus optional teams.
* **Tenant-owned rows:** every tenant-owned row carries `org_id` (via `TenantMixin`). `get_owned()` returns
  **404** for any object outside the caller's active org, so object existence isn't leaked.
* **Active org:** selected per request with `X-Org-Id`. Membership is verified on every request, and API keys
  are pinned to one org.
* **Viewers:** read-only, enforced centrally in `require()` for all unsafe HTTP methods.
* **Org policies (JSONB):** allowed execution modes, default mode, daily quota, storage quota, retention days,
  MFA requirement, credit metering.
* **Database-level isolation:** PostgreSQL row-level security can be layered on `org_id` for defence in depth. It
  isn't enabled by default because the API already scopes every query.

## Authentication
* **Passwords:** Argon2id hashing, a strength policy, and a 15-minute lockout after 5 failures.
* **Tokens:** JWT access tokens (30 min) and refresh tokens (14 days). Refresh tokens are stored as
  `user_sessions` and **rotated** on every use; re-using a rotated token revokes all of the user's sessions.
* **MFA:** TOTP per RFC 6238, which orgs can make mandatory.
* **API keys:** `ims_…`, stored as SHA-256 hashes and shown once.
* **Devices (desktop and local agent):** a 256-bit secret, stored as a SHA-256 hash server-side and in Windows
  Credential Manager client-side.
* **Workers:** a shared worker token (cloud/private), or device credentials (local).

## Data protection
* **Field-level encryption:** Fernet (AES-128-CBC + HMAC) for consent subject data and MFA secrets
  (`EncryptedString`). The key comes from `IMS_ENCRYPTION_KEY`.
* **Uploads:** size-limited, Pillow-verified, decompression-bomb guarded and **re-encoded to PNG**, which strips
  EXIF/GPS and any appended payloads. Unsupported formats are rejected, and PDF uploads are checked by
  signature.
* **Files:** private assets are served only through expiring HMAC-signed URLs.
* **Backups:** pg_dump output is gzipped and encrypted before upload.

## Responsible AI
* **Adult-only models:** 21+ appearance is enforced in schemas, the age regex and safety negative prompts.
* **Prompt moderation:** blocks content involving minors, sexual content, impersonation, violence and hate.
  Every block is recorded in `moderation_events`.
* **Output safety classifier:** runs in the worker and fails closed. Blocked outputs are never stored.
* **Real-person likeness:**
  * Needs a consent record: adult subject, signed release, moderator verification, expiry and revocation.
  * Consent is re-checked at every generation.
  * Uploads also require the user to confirm they hold the rights.
* **AI disclosure:**
  * Metadata labels are written on every output and in exports (PNG text chunks, EXIF, and a manifest in ZIPs).
  * A visible watermark is optional.
  * Captions always carry persona disclosure, plus `#ad · Paid partnership` for brand content to prevent
    deceptive endorsements.
* **Misuse reporting:** users file reports, and admins resolve them, with options to remove the asset or archive
  the model.
