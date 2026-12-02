#!/usr/bin/env bash
# Run all automated test suites. Exit code is non-zero if any suite fails.
#   ./scripts/run-tests.sh [api|worker|web|all]
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="${1:-all}"
if [[ -x "$ROOT/.venv-backend/Scripts/python" || -f "$ROOT/.venv-backend/Scripts/python.exe" ]]; then
  PY="$ROOT/.venv-backend/Scripts/python"
elif [[ -x "$ROOT/.venv-backend/bin/python" ]]; then
  PY="$ROOT/.venv-backend/bin/python"
else
  PY="${PYTHON:-python3}"
fi

declare -A RESULTS
FAILED=0
run() {
  local name="$1"; shift
  echo "=================== $name ==================="
  if "$@"; then RESULTS[$name]=PASS; else RESULTS[$name]=FAIL; FAILED=1; fi
}

if [[ "$TARGET" == all || "$TARGET" == api ]]; then
  run api bash -c "cd '$ROOT/services/api' && IMS_ENVIRONMENT=test '$PY' -m pytest -q"
fi
if [[ "$TARGET" == all || "$TARGET" == worker ]]; then
  if [[ -d "$ROOT/workers/inference/tests" ]]; then
    run worker bash -c "cd '$ROOT/workers/inference' && '$PY' -m pytest -q"
  fi
  if [[ -d "$ROOT/ai-engine/tests" ]]; then
    run ai-engine bash -c "cd '$ROOT/ai-engine' && '$PY' -m pytest -q"
  fi
fi
if [[ "$TARGET" == all || "$TARGET" == web ]]; then
  if [[ -f "$ROOT/apps/web/package.json" ]]; then
    run web-lint bash -c "cd '$ROOT/apps/web' && npm run lint --if-present"
    run web-typecheck bash -c "cd '$ROOT/apps/web' && (npm run typecheck --if-present || npx tsc --noEmit)"
    run web-test bash -c "cd '$ROOT/apps/web' && npm test --if-present"
  fi
fi

echo
echo "=================== summary ==================="
for k in "${!RESULTS[@]}"; do printf '%-16s %s\n' "$k" "${RESULTS[$k]}"; done
exit $FAILED
