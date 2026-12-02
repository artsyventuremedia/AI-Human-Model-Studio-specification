#!/usr/bin/env bash
# Local development setup (Linux/macOS/Git-Bash). Creates venvs, installs deps, migrates & seeds, installs web deps.
#   ./scripts/dev-setup.sh            # uses SQLite + local storage if no Postgres is configured
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null || PY=python
"$PY" -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ required"'

if [[ -d .venv-backend/Scripts ]]; then BIN=.venv-backend/Scripts; else BIN=.venv-backend/bin; fi
if [[ ! -d .venv-backend ]]; then
  echo "[setup] creating .venv-backend"
  "$PY" -m venv .venv-backend
  if [[ -d .venv-backend/Scripts ]]; then BIN=.venv-backend/Scripts; else BIN=.venv-backend/bin; fi
fi
"$BIN/python" -m pip install --upgrade pip -q
echo "[setup] installing API dependencies"
"$BIN/python" -m pip install -q -r services/api/requirements.txt

if [[ -f workers/inference/pyproject.toml ]]; then
  echo "[setup] installing worker package (without GPU extras)"
  "$BIN/python" -m pip install -q -e "workers/inference" || echo "[setup] worker install skipped (see workers/inference/README)"
fi

if [[ ! -f .env ]]; then
  echo "[setup] creating .env for local development"
  SECRET="$("$BIN/python" -c 'import secrets; print(secrets.token_hex(32))')"
  WTOKEN="$("$BIN/python" -c 'import secrets; print(secrets.token_hex(24))')"
  cat > .env <<EOF
IMS_ENVIRONMENT=development
IMS_DATABASE_URL=${IMS_DATABASE_URL:-sqlite:///./data/dev.db}
IMS_REDIS_URL=
IMS_STORAGE_BACKEND=local
IMS_STORAGE_LOCAL_PATH=./data/storage
IMS_SECRET_KEY=$SECRET
IMS_WORKER_TOKEN=$WTOKEN
IMS_PUBLIC_BASE_URL=http://localhost:8000
EOF
fi
mkdir -p services/api/data

echo "[setup] running migrations and seed"
( cd services/api && set -a && . "$ROOT/.env" && set +a && \
  "$ROOT/$BIN/python" -m alembic upgrade head && \
  "$ROOT/$BIN/python" -c 'from app.core.db import SessionLocal; from app.services.seed import seed; seed(SessionLocal())' )

if [[ -f apps/web/package.json ]]; then
  echo "[setup] installing web dependencies"
  ( cd apps/web && npm install --no-fund --no-audit )
fi

echo
echo "Done. Start the API:   cd services/api && ../../$BIN/python -m uvicorn app.main:app --reload"
echo "Start the web app:     cd apps/web && npm run dev"
