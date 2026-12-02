#!/usr/bin/env bash
# Restore a backup produced by backup.sh. DESTRUCTIVE: replaces the current database contents.
#
#   BACKUP_ENCRYPTION_KEY=... ./scripts/restore.sh backups/20260101T000000Z --yes-i-understand [--with-assets]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[[ -f "$ROOT/.env" ]] && set -a && . "$ROOT/.env" && set +a

SRC="${1:-}"; shift || true
CONFIRM=0; WITH_ASSETS=0
for a in "$@"; do
  case "$a" in
    --yes-i-understand) CONFIRM=1 ;;
    --with-assets) WITH_ASSETS=1 ;;
    *) echo "Unknown option $a"; exit 1 ;;
  esac
done
[[ -n "$SRC" && -d "$SRC" ]] || { echo "Usage: $0 <backup-dir> --yes-i-understand [--with-assets]"; exit 1; }
[[ "$CONFIRM" == "1" ]] || { echo "Refusing to restore without --yes-i-understand (this overwrites the database)."; exit 1; }
: "${BACKUP_ENCRYPTION_KEY:?BACKUP_ENCRYPTION_KEY must be set}"
BACKUP_MODE="${BACKUP_MODE:-compose}"

log() { echo "[restore $(date -u +%H:%M:%S)] $*"; }

log "Verifying checksum"
( cd "$SRC" && sha256sum -c db.dump.gz.enc.sha256 )

TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
log "Decrypting"
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_ENCRYPTION_KEY -in "$SRC/db.dump.gz.enc" | gunzip > "$TMP"

log "Stopping application services"
if [[ "$BACKUP_MODE" == "compose" ]]; then
  docker compose -f "$ROOT/docker-compose.yml" stop api celery-worker celery-beat || true
  log "Restoring database"
  docker compose -f "$ROOT/docker-compose.yml" exec -T postgres \
    pg_restore -U "${POSTGRES_USER:-ims}" -d "${POSTGRES_DB:-ims}" --clean --if-exists --no-owner --single-transaction < "$TMP"
else
  pg_restore --clean --if-exists --no-owner --single-transaction -d "${PGDATABASE:?}" "$TMP"
fi

if [[ "$WITH_ASSETS" == "1" && -d "$SRC/assets" ]]; then
  log "Restoring object storage"
  if [[ "$BACKUP_MODE" == "compose" ]]; then
    docker run --rm --network ims_internal -v "$SRC/assets":/restore:ro \
      -e MC_HOST_dst="http://${IMS_S3_ACCESS_KEY}:${IMS_S3_SECRET_KEY}@minio:9000" \
      minio/mc:latest mirror --overwrite /restore "dst/${IMS_S3_BUCKET:-ims-assets}"
  else
    MC_HOST_dst="${S3_BACKUP_SOURCE_URL:?}" mc mirror --overwrite "$SRC/assets" "dst/${IMS_S3_BUCKET:-ims-assets}"
  fi
fi

if [[ "$BACKUP_MODE" == "compose" ]]; then
  log "Applying any newer migrations and restarting"
  docker compose -f "$ROOT/docker-compose.yml" run --rm migrate
  docker compose -f "$ROOT/docker-compose.yml" start api celery-worker celery-beat
fi
log "Restore complete from $SRC"
