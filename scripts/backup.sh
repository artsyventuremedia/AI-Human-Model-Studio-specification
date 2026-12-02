#!/usr/bin/env bash
# Encrypted backup of PostgreSQL + object storage.
#
#   BACKUP_ENCRYPTION_KEY=... ./scripts/backup.sh                 # uses docker compose services
#   BACKUP_MODE=direct PGHOST=... PGUSER=... PGPASSWORD=... PGDATABASE=... ./scripts/backup.sh
#
# Output: $BACKUP_DIR/<timestamp>/{db.dump.gz.enc, db.dump.gz.enc.sha256, assets/ (mirror), manifest.txt}
# Database dumps are AES-256 encrypted (openssl, PBKDF2). Asset mirrors are copied as-is; enable
# server-side encryption on the backup target bucket/volume.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[[ -f "$ROOT/.env" ]] && set -a && . "$ROOT/.env" && set +a

BACKUP_MODE="${BACKUP_MODE:-compose}"
BACKUP_DIR="${BACKUP_DIR:-$ROOT/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
KEY="${BACKUP_ENCRYPTION_KEY:?BACKUP_ENCRYPTION_KEY must be set}"
[[ "$KEY" == change-me* ]] && { echo "Refusing to use placeholder BACKUP_ENCRYPTION_KEY"; exit 1; }
SKIP_ASSETS="${SKIP_ASSETS:-0}"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$BACKUP_DIR/$STAMP"
mkdir -p "$OUT"
umask 077

log() { echo "[backup $(date -u +%H:%M:%S)] $*"; }

# ---------------------------------------------------------------- database
log "Dumping PostgreSQL ($BACKUP_MODE mode)"
if [[ "$BACKUP_MODE" == "compose" ]]; then
  docker compose -f "$ROOT/docker-compose.yml" exec -T postgres \
    pg_dump -U "${POSTGRES_USER:-ims}" -d "${POSTGRES_DB:-ims}" --format=custom --no-owner
else
  pg_dump --format=custom --no-owner
fi | gzip -9 | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_ENCRYPTION_KEY -out "$OUT/db.dump.gz.enc"
( cd "$OUT" && sha256sum db.dump.gz.enc > db.dump.gz.enc.sha256 )
log "Database dump: $(du -h "$OUT/db.dump.gz.enc" | cut -f1)"

# ---------------------------------------------------------------- object storage
if [[ "$SKIP_ASSETS" != "1" ]]; then
  if [[ "${IMS_STORAGE_BACKEND:-s3}" == "s3" ]]; then
    log "Mirroring object storage bucket ${IMS_S3_BUCKET:-ims-assets}"
    if [[ "$BACKUP_MODE" == "compose" ]]; then
      docker run --rm --network ims_internal -v "$OUT":/backup \
        -e RCLONE_CONFIG_S3_TYPE=s3 -e RCLONE_CONFIG_S3_PROVIDER=Other \
        -e RCLONE_CONFIG_S3_ACCESS_KEY_ID="${IMS_S3_ACCESS_KEY}" -e RCLONE_CONFIG_S3_SECRET_ACCESS_KEY="${IMS_S3_SECRET_KEY}" \
        -e RCLONE_CONFIG_S3_ENDPOINT="${IMS_S3_ENDPOINT_URL:-http://objectstore:8333}" \
        rclone/rclone:latest sync "s3:${IMS_S3_BUCKET:-ims-assets}" /backup/assets
    else
      command -v rclone >/dev/null || { echo "rclone required for direct mode (https://rclone.org)"; exit 1; }
      RCLONE_CONFIG_S3_TYPE=s3 RCLONE_CONFIG_S3_PROVIDER=Other RCLONE_CONFIG_S3_ACCESS_KEY_ID="${IMS_S3_ACCESS_KEY:?}" \
      RCLONE_CONFIG_S3_SECRET_ACCESS_KEY="${IMS_S3_SECRET_KEY:?}" RCLONE_CONFIG_S3_ENDPOINT="${IMS_S3_ENDPOINT_URL:?}" \
        rclone sync "s3:${IMS_S3_BUCKET:-ims-assets}" "$OUT/assets"
    fi
  else
    log "Copying local storage volume"
    docker compose -f "$ROOT/docker-compose.yml" cp api:/app/data/storage "$OUT/assets"
  fi
fi

cat > "$OUT/manifest.txt" <<EOF
created_utc=$STAMP
mode=$BACKUP_MODE
database=db.dump.gz.enc (custom format, gzip, aes-256-cbc pbkdf2 iter=200000)
assets=$([[ "$SKIP_ASSETS" == "1" ]] && echo skipped || echo assets/)
EOF

# ---------------------------------------------------------------- retention
log "Pruning backups older than $RETENTION_DAYS days"
find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -mtime "+$RETENTION_DAYS" -print -exec rm -rf {} +

log "Backup complete: $OUT"
