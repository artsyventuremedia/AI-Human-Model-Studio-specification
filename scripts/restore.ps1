<#
.SYNOPSIS
  Restore a backup created by backup.ps1 / backup.sh into the Docker Compose deployment. DESTRUCTIVE.
.EXAMPLE
  $env:BACKUP_ENCRYPTION_KEY = '...'; .\scripts\restore.ps1 -BackupPath .\backups\20260101T000000Z -YesIUnderstand -WithAssets
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory)][string]$BackupPath,
  [switch]$YesIUnderstand,
  [switch]$WithAssets
)
$ErrorActionPreference = 'Stop'
if (-not $YesIUnderstand) { throw 'Refusing to restore without -YesIUnderstand (this overwrites the database).' }
$Root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $Root '.env'
if (Test-Path $envFile) {
  Get-Content $envFile | Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*=' } | ForEach-Object {
    $k, $v = $_ -split '=', 2
    if (-not [Environment]::GetEnvironmentVariable($k.Trim())) { [Environment]::SetEnvironmentVariable($k.Trim(), $v.Trim()) }
  }
}
if (-not $env:BACKUP_ENCRYPTION_KEY) { throw 'BACKUP_ENCRYPTION_KEY must be set' }
$BackupPath = (Resolve-Path $BackupPath).Path
$dump = Join-Path $BackupPath 'db.dump.gz.enc'
$expected = ((Get-Content (Join-Path $BackupPath 'db.dump.gz.enc.sha256')) -split '\s+')[0]
$actual = (Get-FileHash $dump -Algorithm SHA256).Hash.ToLower()
if ($expected -ne $actual) { throw "Checksum mismatch: expected $expected got $actual" }
Write-Host '[restore] Checksum OK'

$Compose = Join-Path $Root 'docker-compose.yml'
$PgUser = if ($env:POSTGRES_USER) { $env:POSTGRES_USER } else { 'ims' }
$PgDb = if ($env:POSTGRES_DB) { $env:POSTGRES_DB } else { 'ims' }

docker compose -f $Compose stop api celery-worker celery-beat
$tmpDir = Join-Path ([IO.Path]::GetTempPath()) ("ims-restore-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory $tmpDir | Out-Null
try {
  Copy-Item $dump (Join-Path $tmpDir 'db.dump.gz.enc')
  docker run --rm -v "${tmpDir}:/w" -e BACKUP_ENCRYPTION_KEY alpine/openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_ENCRYPTION_KEY -in /w/db.dump.gz.enc -out /w/db.dump.gz
  if ($LASTEXITCODE -ne 0) { throw 'Decryption failed (wrong key?)' }
  $cid = (docker compose -f $Compose ps -q postgres).Trim()
  docker cp (Join-Path $tmpDir 'db.dump.gz') "${cid}:/tmp/db.dump.gz" | Out-Null
} finally {
  Remove-Item -Recurse -Force $tmpDir -Confirm:$false
}
docker compose -f $Compose exec -T postgres sh -c "gunzip -f /tmp/db.dump.gz && pg_restore -U $PgUser -d $PgDb --clean --if-exists --no-owner --single-transaction /tmp/db.dump; rc=`$?; rm -f /tmp/db.dump; exit `$rc"
if ($LASTEXITCODE -ne 0) { throw 'pg_restore failed' }

if ($WithAssets -and (Test-Path (Join-Path $BackupPath 'assets'))) {
  $bucket = if ($env:IMS_S3_BUCKET) { $env:IMS_S3_BUCKET } else { 'ims-assets' }
  docker run --rm --network ims_internal -v "$(Join-Path $BackupPath 'assets'):/restore:ro" -e RCLONE_CONFIG_S3_TYPE=s3 -e RCLONE_CONFIG_S3_PROVIDER=Other -e "RCLONE_CONFIG_S3_ACCESS_KEY_ID=$($env:IMS_S3_ACCESS_KEY)" -e "RCLONE_CONFIG_S3_SECRET_ACCESS_KEY=$($env:IMS_S3_SECRET_KEY)" -e "RCLONE_CONFIG_S3_ENDPOINT=$(if ($env:IMS_S3_ENDPOINT_URL) { $env:IMS_S3_ENDPOINT_URL } else { 'http://objectstore:8333' })" rclone/rclone:latest copy /restore "s3:$bucket"
  if ($LASTEXITCODE -ne 0) { throw 'Asset restore failed' }
}

docker compose -f $Compose run --rm migrate
docker compose -f $Compose start api celery-worker celery-beat
Write-Host "[restore] Complete from $BackupPath"
