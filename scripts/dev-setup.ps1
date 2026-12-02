<#
.SYNOPSIS
  Local development setup on Windows: venv, API deps, migrations + seed, web deps.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\dev-setup.ps1
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$py = (Get-Command python -ErrorAction SilentlyContinue)
if ($null -eq $py) { throw 'Python 3.11+ not found on PATH' }
& python -c "import sys; assert sys.version_info >= (3, 11), 'Python 3.11+ required'"
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11+ required' }

$venvPy = Join-Path $Root '.venv-backend\Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
  Write-Host '[setup] creating .venv-backend'
  & python -m venv .venv-backend
}
& $venvPy -m pip install --upgrade pip -q
Write-Host '[setup] installing API dependencies'
& $venvPy -m pip install -q -r services\api\requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }

if (Test-Path 'workers\inference\pyproject.toml') {
  Write-Host '[setup] installing worker package (without GPU extras)'
  & $venvPy -m pip install -q -e 'workers\inference'
  if ($LASTEXITCODE -ne 0) { Write-Warning 'worker install skipped (see workers/inference/README)' }
}

$envFile = Join-Path $Root '.env'
if (-not (Test-Path $envFile)) {
  Write-Host '[setup] creating .env for local development'
  $secret = & $venvPy -c "import secrets; print(secrets.token_hex(32))"
  $wtoken = & $venvPy -c "import secrets; print(secrets.token_hex(24))"
  @"
IMS_ENVIRONMENT=development
IMS_DATABASE_URL=sqlite:///./data/dev.db
IMS_REDIS_URL=
IMS_STORAGE_BACKEND=local
IMS_STORAGE_LOCAL_PATH=./data/storage
IMS_SECRET_KEY=$secret
IMS_WORKER_TOKEN=$wtoken
IMS_PUBLIC_BASE_URL=http://localhost:8000
"@ | Out-File -Encoding utf8 $envFile
}

# Export .env into this process for alembic/seed
Get-Content $envFile | Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*=' } | ForEach-Object {
  $k, $v = $_ -split '=', 2
  [Environment]::SetEnvironmentVariable($k.Trim().TrimStart([char]0xFEFF), $v.Trim())
}

New-Item -ItemType Directory -Force (Join-Path $Root 'services\api\data') | Out-Null
Push-Location (Join-Path $Root 'services\api')
try {
  Write-Host '[setup] running migrations'
  & $venvPy -m alembic upgrade head
  if ($LASTEXITCODE -ne 0) { throw 'alembic upgrade failed' }
  Write-Host '[setup] seeding reference data'
  & $venvPy -c "from app.core.db import SessionLocal; from app.services.seed import seed; seed(SessionLocal())"
  if ($LASTEXITCODE -ne 0) { throw 'seed failed' }
} finally { Pop-Location }

if (Test-Path 'apps\web\package.json') {
  Write-Host '[setup] installing web dependencies'
  Push-Location 'apps\web'
  try { npm install --no-fund --no-audit; if ($LASTEXITCODE -ne 0) { throw 'npm install failed' } } finally { Pop-Location }
}

Write-Host ''
Write-Host 'Done. Start the API:   cd services\api; ..\..\.venv-backend\Scripts\python -m uvicorn app.main:app --reload'
Write-Host 'Start the web app:     cd apps\web; npm run dev'
