#!/usr/bin/env bash
# Create .env from .env.example, replacing every "change-me…" placeholder with a strong random secret.
# Values that must match each other (DB / Redis / S3 credentials inside URLs) are kept consistent.
#   scripts/generate-env.sh [--admin-email you@company.com]      (refuses to overwrite an existing .env)
set -euo pipefail
cd "$(dirname "$0")/.."
[ -e .env ] && { echo ".env already exists - refusing to overwrite" >&2; exit 1; }
ADMIN_EMAIL=""
[ "${1:-}" = "--admin-email" ] && ADMIN_EMAIL="${2:?email required}"
rand() { python3 -c "import secrets,sys; print(secrets.token_urlsafe(int(sys.argv[1])))" "$1"; }
SECRET=$(python3 -c "import secrets; print(secrets.token_hex(32))")
FERNET=$(python3 -c "import base64,os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())")
DB=$(rand 24); REDIS=$(rand 24); S3_KEY="ims$(rand 9 | tr -dc a-z0-9 | head -c12)"; S3_SECRET=$(rand 30)
WORKER=$(rand 32); BACKUP=$(rand 32); GRAFANA=$(rand 18); ADMIN_PW="$(rand 14)A1!"
sed -e "s#change-me-64-hex-chars#${SECRET}#g" \
    -e "s#change-me-fernet-key#${FERNET}#g" \
    -e "s#change-me-worker-token#${WORKER}#g" \
    -e "s#change-me-db-password#${DB}#g" \
    -e "s#change-me-redis-password#${REDIS}#g" \
    -e "s#change-me-s3-access-key#${S3_KEY}#g" \
    -e "s#change-me-s3-secret-key#${S3_SECRET}#g" \
    -e "s#change-me-long-random-passphrase#${BACKUP}#g" \
    -e "s#change-me-grafana-password#${GRAFANA}#g" \
    .env.example | tr -d '\r' > .env
if [ -n "$ADMIN_EMAIL" ]; then
  sed -i -e "s#^IMS_BOOTSTRAP_ADMIN_EMAIL=.*#IMS_BOOTSTRAP_ADMIN_EMAIL=${ADMIN_EMAIL}#" \
         -e "s#^IMS_BOOTSTRAP_ADMIN_PASSWORD=.*#IMS_BOOTSTRAP_ADMIN_PASSWORD=${ADMIN_PW}#" .env
  echo "Bootstrap admin: ${ADMIN_EMAIL} / ${ADMIN_PW}  (change it after first login)"
fi
chmod 600 .env
if grep -v "^#" .env | grep -q "change-me"; then echo "WARNING: unreplaced placeholders:" >&2; grep -n "change-me" .env | grep -v ":#" >&2; exit 2; fi
echo ".env written with random secrets (mode 600). Review domain/CORS/S3 settings before production."
