# Reverse proxy

`nginx.conf` is the only internet-facing component.

| Path | Upstream | Notes |
|---|---|---|
| `/api/v1/ws` | api | WebSocket upgrade, 1h read timeout |
| `/api/v1/auth/` | api | strict rate limit (10 req/min/IP, burst 20) |
| `/api/v1/workers/` | api | **restricted**: requires `Authorization: Device …` (desktop local agent) or a source IP in `worker-allowlist.conf`; 200 MB body for result uploads |
| `/api/v1/uploads…`, `/products`, `/consents`, reference uploads | api | upload rate limit, streaming request body |
| `/api/v1/metrics`, `/metrics` | – | blocked (Prometheus scrapes the API on the internal network) |
| `/api/` | api | 20 req/s/IP, burst 60 |
| `/grafana/` | grafana | only when the `monitoring` profile is running |
| `/` | web | Next.js |

The device header check at the proxy is only a coarse filter: the API validates every device secret, so a forged
header is still rejected with 401.

## TLS

Place `fullchain.pem` and `privkey.pem` in `infrastructure/nginx/certs/` (git-ignored). For Let's Encrypt, run
certbot with the webroot `/var/www/certbot` (served on port 80) or terminate TLS at a cloud load balancer and keep
this config for headers and routing.

For local development without certificates, generate a self-signed pair:

```bash
openssl req -x509 -nodes -newkey rsa:2048 -days 365 \
  -keyout infrastructure/nginx/certs/privkey.pem -out infrastructure/nginx/certs/fullchain.pem -subj "/CN=localhost"
```
