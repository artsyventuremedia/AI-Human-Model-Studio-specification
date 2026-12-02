<#
.SYNOPSIS
  Run all automated test suites on Windows. Exits non-zero if any suite fails.
.EXAMPLE
  .\scripts\run-tests.ps1            # all
  .\scripts\run-tests.ps1 -Target api
#>
[CmdletBinding()]
param([ValidateSet('all', 'api', 'worker', 'web')][string]$Target = 'all')
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root '.venv-backend\Scripts\python.exe'
if (-not (Test-Path $Py)) { $Py = 'python' }
$Results = [ordered]@{}

function Invoke-Suite([string]$Name, [string]$Dir, [scriptblock]$Cmd) {
  Write-Host "=================== $Name ==================="
  Push-Location $Dir
  try { & $Cmd; $Results[$Name] = if ($LASTEXITCODE -eq 0) { 'PASS' } else { 'FAIL' } }
  finally { Pop-Location }
}

if ($Target -in 'all', 'api') {
  $env:IMS_ENVIRONMENT = 'test'
  Invoke-Suite 'api' (Join-Path $Root 'services\api') { & $Py -m pytest -q }
}
if ($Target -in 'all', 'worker') {
  if (Test-Path (Join-Path $Root 'workers\inference\tests')) {
    Invoke-Suite 'worker' (Join-Path $Root 'workers\inference') { & $Py -m pytest -q }
  }
  if (Test-Path (Join-Path $Root 'ai-engine\tests')) {
    Invoke-Suite 'ai-engine' (Join-Path $Root 'ai-engine') { & $Py -m pytest -q }
  }
}
if ($Target -in 'all', 'web') {
  $web = Join-Path $Root 'apps\web'
  if (Test-Path (Join-Path $web 'package.json')) {
    Invoke-Suite 'web-lint' $web { npm run lint --if-present }
    Invoke-Suite 'web-typecheck' $web { npm run typecheck --if-present; if ($LASTEXITCODE -ne 0) { npx tsc --noEmit } }
    Invoke-Suite 'web-test' $web { npm test --if-present }
  }
}

Write-Host ''
Write-Host '=================== summary ==================='
$Results.GetEnumerator() | ForEach-Object { '{0,-16} {1}' -f $_.Key, $_.Value }
if ($Results.Values -contains 'FAIL') { exit 1 } else { exit 0 }
