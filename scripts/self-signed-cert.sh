#!/usr/bin/env bash
# Self-signed TLS certificate for local/staging NGINX (use a real CA / Let's Encrypt certificate in production).
#   scripts/self-signed-cert.sh [hostname]   -> infrastructure/nginx/certs/{fullchain,privkey}.pem
set -euo pipefail
cd "$(dirname "$0")/.."
HOST="${1:-localhost}"
mkdir -p infrastructure/nginx/certs
openssl req -x509 -nodes -newkey rsa:2048 -days 365 -subj "/CN=${HOST}" \
  -addext "subjectAltName=DNS:${HOST},DNS:localhost,IP:127.0.0.1" \
  -keyout infrastructure/nginx/certs/privkey.pem -out infrastructure/nginx/certs/fullchain.pem 2>/dev/null
chmod 600 infrastructure/nginx/certs/privkey.pem
echo "certificate for ${HOST} written to infrastructure/nginx/certs/"
