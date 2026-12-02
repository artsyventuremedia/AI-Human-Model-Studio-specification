# security/

Security controls are implemented in the application code. This directory indexes them for reviewers.

| Area | Implementation |
|---|---|
| Authentication | `services/api/app/api/auth.py` (Argon2id, lockout, JWT, refresh rotation and reuse detection, TOTP MFA), `app/core/security.py`, `app/core/totp.py` |
| Permissions | `app/core/deps.py` (`require()`: platform RBAC + org role + read-only viewers; `get_owned()`: tenant isolation), roles/permissions seeded in `app/services/seed.py` |
| Encryption | `EncryptedString` (Fernet) for sensitive columns; encrypted backups (`app/tasks.py`, `scripts/backup.sh`); TLS at NGINX; S3 server-side encryption (Terraform) |
| Audit | `app/services/audit.py` → `audit_logs`; admin viewer + CSV export (`/admin/audit`) |
| Uploads | `app/services/uploads.py` (size limit, Pillow verify, decompression-bomb guard, re-encode, signature checks) |
| Rate limiting | `app/core/ratelimit.py` (Redis fixed window + in-memory fallback), NGINX `limit_req` zones |
| Device/API tokens | `app/services/devices.py`, `app/api/orgs.py` (hashed secrets, shown once, revocable) |
| Responsible AI | `app/services/moderation.py`, worker safety classifier (`ai-engine`), consent workflow, AI labelling, misuse reports |
| Threat model and ADR | `docs/architecture/adr/ADR-002-tenancy-and-security.md` |
| Automated checks | `services/api/tests/test_security_sweep.py`, `tests/test_auth_security.py`, tenant-isolation tests in `tests/test_platform.py` |
