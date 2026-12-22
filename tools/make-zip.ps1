# Builds the zip you send to friends, straight from the latest commit.
# Only committed files go in: no git history, no user\ folder (your config, log cache, marks),
# no export\ folder, no tests. If something is not committed yet the script stops, so the zip is always a known version.
# Usage: powershell -File tools\make-zip.ps1 [-OutDir <folder>]
# The zip is written next to the project folder (..\releases), never inside it.
param([string]$OutDir)

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
if (-not $OutDir) { $OutDir = Join-Path (Split-Path $root -Parent) "releases" }
$git = (Get-Command git -ErrorAction SilentlyContinue).Source
if (-not $git) { $git = "C:\Program Files\Git\cmd\git.exe" }
if (-not (Test-Path $git)) { throw "git was not found. Install Git for Windows first." }

Push-Location $root
try {
    if (& $git status --porcelain) {
        throw "There are uncommitted changes. Commit them first, so the zip contains exactly the latest version."
    }
    $short = & $git rev-parse --short HEAD
    New-Item -ItemType Directory -Force $OutDir | Out-Null
    $out = Join-Path $OutDir ("tarkov-raid-planner-{0}-{1}.zip" -f (Get-Date -Format "yyyyMMdd"), $short)
    & $git archive --format=zip --prefix=tarkov-raid-planner/ -o $out HEAD
    if ($LASTEXITCODE -ne 0) { throw "git archive failed." }
    Write-Host ("Created {0} ({1:N1} MB, commit {2})" -f $out, ((Get-Item $out).Length / 1MB), $short)
} finally {
    Pop-Location
}
