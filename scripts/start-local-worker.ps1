<#
.SYNOPSIS
  Start the local CPU inference worker against the Docker deployment running in WSL (demo / development only).

.DESCRIPTION
  1. Starts the Docker stack in WSL (Ubuntu) if it is not running.
  2. Reads the worker token from /opt/ims/.env inside WSL (never printed or written to disk on Windows).
  3. Runs the production worker (ims_worker) on this PC's CPU with the installed real models (.models),
     with the output safety classifier REQUIRED.
  Requires the local-only API binding (docker-compose.override.yml in /opt/ims publishing 127.0.0.1:8001).
  Close the window (or press Ctrl+C) to stop the worker; queued jobs fail over automatically.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\start-local-worker.ps1
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "Starting Docker stack in WSL..."
wsl.exe -d Ubuntu -u root -- bash -c "cd /opt/ims && docker compose up -d >/dev/null 2>&1"
for ($i = 0; $i -lt 30; $i++) {
  try { if ((Invoke-RestMethod -Uri "http://127.0.0.1:8001/api/v1/health" -TimeoutSec 5).status -eq "ok") { break } } catch {}
  Start-Sleep -Seconds 5
}

$token = (wsl.exe -d Ubuntu -u root -- bash -c "grep -m1 ^IMS_WORKER_TOKEN= /opt/ims/.env | cut -d= -f2-") -replace "`0", "" | ForEach-Object { $_.Trim() }
if (-not $token -or $token.Length -lt 20) { throw "Could not read IMS_WORKER_TOKEN from /opt/ims/.env in WSL" }

$env:IMS_WORKER_TOKEN = $token
$env:PYTHONPATH = "ai-engine;workers/inference"
$env:IMS_MODELS_DIR = Join-Path $Root ".models"
$env:IMS_ALLOW_CPU = "1"
$env:IMS_SAFETY_REQUIRED = "1"
New-Item -ItemType Directory -Force (Join-Path $Root ".worker-logs") | Out-Null

Write-Host "Worker starting (portal: https://localhost). Logs: .worker-logs\worker.log - Ctrl+C to stop."
& (Join-Path $Root ".venv-ai\Scripts\python.exe") -m ims_worker.main `
  --api-url http://127.0.0.1:8001/api/v1/workers --pools image,edit,cpu --location cloud `
  --worker-id local-cpu-worker --poll-interval 2 --metrics-port 9412 *>> (Join-Path $Root ".worker-logs\worker.log")
