<#
.SYNOPSIS
  Build the Windows desktop app (Tauri 2) into NSIS and MSI installers.
.DESCRIPTION
  Prerequisites (checked here): Rust toolchain (rustup/cargo, MSVC target), Node.js 20+,
  Microsoft C++ Build Tools, and WebView2 (bundled bootstrapper in the installer).
  Updater artifacts are signed when TAURI_SIGNING_PRIVATE_KEY / TAURI_SIGNING_PRIVATE_KEY_PASSWORD are set.
.EXAMPLE
  .\scripts\build-desktop.ps1                 # release build
  .\scripts\build-desktop.ps1 -Bundles nsis   # only NSIS; -DebugBuild for a debug build
#>
[CmdletBinding()]
param(
  [ValidateSet('nsis', 'msi', 'nsis,msi')][string]$Bundles = 'nsis,msi',
  [switch]$DebugBuild
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Desktop = Join-Path $Root 'apps\desktop'
if (-not (Test-Path (Join-Path $Desktop 'package.json'))) { throw "apps/desktop not found at $Desktop" }

function Test-Tool($name) { $null -ne (Get-Command $name -ErrorAction SilentlyContinue) }

if (-not (Test-Tool 'cargo') -or -not (Test-Tool 'rustup')) {
  throw @'
Rust toolchain not found. Install it first:
  winget install --id Rustlang.Rustup -e
  rustup default stable-msvc
Also install "Desktop development with C++" (Visual Studio Build Tools):
  winget install --id Microsoft.VisualStudio.2022.BuildTools -e
'@
}
$hostTriple = (rustc -vV | Select-String '^host:').ToString().Split(':')[1].Trim()
if ($hostTriple -notlike '*msvc*') { Write-Warning "Rust host is $hostTriple; MSVC toolchain recommended (rustup default stable-msvc)." }
if (-not (Test-Tool 'node')) { throw 'Node.js 20+ is required' }
$nodeMajor = [int]((node --version).TrimStart('v').Split('.')[0])
if ($nodeMajor -lt 20) { throw "Node.js 20+ required (found $(node --version))" }

Push-Location $Desktop
try {
  Write-Host '[desktop] installing npm dependencies'
  npm install --no-fund --no-audit
  if ($LASTEXITCODE -ne 0) { throw 'npm install failed' }

  # Use the project-local @tauri-apps/cli if present, otherwise install it.
  $hasCli = (Test-Path 'node_modules\.bin\tauri.cmd')
  if (-not $hasCli) {
    Write-Host '[desktop] installing @tauri-apps/cli@^2'
    npm install --save-dev '@tauri-apps/cli@^2' --no-fund --no-audit
    if ($LASTEXITCODE -ne 0) { throw 'failed to install tauri cli' }
  }

  if (-not $env:TAURI_SIGNING_PRIVATE_KEY) {
    Write-Warning 'TAURI_SIGNING_PRIVATE_KEY not set: updater artifacts will not be signed (auto-update will reject them).'
  }

  $tauriArgs = @('tauri', 'build', '--bundles', $Bundles)
  if ($DebugBuild) { $tauriArgs += "--debug" }
  Write-Host "[desktop] npx $($tauriArgs -join ' ')"
  npx @tauriArgs
  if ($LASTEXITCODE -ne 0) { throw 'tauri build failed' }

  $buildProfile = if ($DebugBuild) { 'debug' } else { 'release' }
  $bundleDir = Join-Path $Desktop "src-tauri\target\$buildProfile\bundle"
  Write-Host "[desktop] installers:"
  Get-ChildItem $bundleDir -Recurse -Include *.exe, *.msi -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "  $($_.FullName)" }
} finally { Pop-Location }
