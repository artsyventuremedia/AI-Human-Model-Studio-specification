<#
.SYNOPSIS
  Encrypted backup of the Docker Compose deployment (PostgreSQL + S3 object-storage assets) from Windows.
.DESCRIPTION
  Requires Docker Desktop. Encryption runs inside a container with openssl, so no local openssl is needed.
  Output: $env:BACKUP_DIR\<timestamp>\db.dump.gz.enc (+ .sha256) and assets\
.EXAMPLE
  $env:BACKUP_ENCRYPTION_KEY = '...'; .\scripts\backup.ps1
#>
[CmdletBinding()]
param([switch]$SkipAssets)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot

# Load .env (simple KEY=VALUE lines)
$envFile = Join-Path $Root '.env'
if (Test-Path $envFile) {
  Get-Content $envFile | Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*=' } | ForEach-Object {
    $k, $v = $_ -split '=', 2
    if (-not [Environment]::GetEnvironmentVariable($k.Trim())) { [Environment]::SetEnvironmentVariable($k.Trim(), $v.Trim()) }
  }
}
if (-not $env:BACKUP_ENCRYPTION_KEY -or $env:BACKUP_ENCRYPTION_KEY -like 'change-me*') { throw 'Set BACKUP_ENCRYPTION_KEY to a real secret.' }

$BackupDir = if ($env:BACKUP_DIR) { $env:BACKUP_DIR } else { Join-Path $Root 'backups' }
if (-not [IO.Path]::IsPathRooted($BackupDir)) { $BackupDir = Join-Path $Root $BackupDir }
$Stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
$Out = Join-Path $BackupDir $Stamp
New-Item -ItemType Directory -Force $Out | Out-Null
$Compose = Join-Path $Root 'docker-compose.yml'
$PgUser = if ($env:POSTGRES_USER) { $env:POSTGRES_USER } else { 'ims' }
$PgDb = if ($env:POSTGRES_DB) { $env:POSTGRES_DB } else { 'ims' }

Write-Host "[backup] Dumping PostgreSQL"
# Dump + gzip inside the postgres container, copy out, encrypt in a throwaway openssl container, delete plaintext.
docker compose -f $Compose exec -T postgres sh -c "pg_dump -U $PgUser -d $PgDb --format=custom --no-owner | gzip -9 > /tmp/db.dump.gz"
if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed' }
$cid = (docker compose -f $Compose ps -q postgres).Trim()
docker cp "${cid}:/tmp/db.dump.gz" (Join-Path $Out 'db.dump.gz') | Out-Null
docker compose -f $Compose exec -T postgres rm -f /tmp/db.dump.gz | Out-Null
docker run --rm -v "${Out}:/w" -e BACKUP_ENCRYPTION_KEY alpine/openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_ENCRYPTION_KEY -in /w/db.dump.gz -out /w/db.dump.gz.enc
$encRc = $LASTEXITCODE
Remove-Item -Force (Join-Path $Out 'db.dump.gz') -Confirm:$false
if ($encRc -ne 0) { throw 'Encryption failed' }
$hash = (Get-FileHash (Join-Path $Out 'db.dump.gz.enc') -Algorithm SHA256).Hash.ToLower()
"$hash  db.dump.gz.enc" | Out-File -Encoding ascii (Join-Path $Out 'db.dump.gz.enc.sha256')

if (-not $SkipAssets) {
  $bucket = if ($env:IMS_S3_BUCKET) { $env:IMS_S3_BUCKET } else { 'ims-assets' }
  Write-Host "[backup] Mirroring bucket $bucket"
  docker run --rm --network ims_internal -v "${Out}:/backup" -e RCLONE_CONFIG_S3_TYPE=s3 -e RCLONE_CONFIG_S3_PROVIDER=Other -e "RCLONE_CONFIG_S3_ACCESS_KEY_ID=$($env:IMS_S3_ACCESS_KEY)" -e "RCLONE_CONFIG_S3_SECRET_ACCESS_KEY=$($env:IMS_S3_SECRET_KEY)" -e "RCLONE_CONFIG_S3_ENDPOINT=$(if ($env:IMS_S3_ENDPOINT_URL) { $env:IMS_S3_ENDPOINT_URL } else { 'http://objectstore:8333' })" rclone/rclone:latest sync "s3:$bucket" /backup/assets
  if ($LASTEXITCODE -ne 0) { throw 'Asset mirror failed' }
}

@"
created_utc=$Stamp
database=db.dump.gz.enc (custom format, gzip, aes-256-cbc pbkdf2 iter=200000)
assets=$(if ($SkipAssets) { 'skipped' } else { 'assets/' })
"@ | Out-File -Encoding ascii (Join-Path $Out 'manifest.txt')

$Retention = if ($env:BACKUP_RETENTION_DAYS) { [int]$env:BACKUP_RETENTION_DAYS } else { 14 }
Get-ChildItem $BackupDir -Directory | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-$Retention) } |
  ForEach-Object { Write-Host "[backup] pruning $($_.Name)"; Remove-Item -Recurse -Force $_.FullName -Confirm:$false }

Write-Host "[backup] Complete: $Out"
