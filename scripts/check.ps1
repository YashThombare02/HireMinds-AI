# Run the checks every pull request must pass (TEAM_PLAYBOOK.md Section 5).
# Usage, from the repo root:  .\scripts\check.ps1
# Add -SkipFrontend when you only touched the backend.
param([switch]$SkipFrontend)

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "HireMinds-AI_sprint_1\backend"
$frontend = Join-Path $root "HireMinds-AI_sprint_1\frontend"
$python = Join-Path $backend "venv\Scripts\python.exe"
$failed = @()

Push-Location $backend

Write-Host "`n== pytest ==" -ForegroundColor Cyan
Write-Host "(tests/test_auth.py needs a real MySQL; a connection error there is not a code bug)"
& $python -m pytest -q --deselect tests/test_gemini_live.py
if ($LASTEXITCODE -ne 0) { $failed += "pytest" }

Write-Host "`n== alembic heads (must print exactly one line) ==" -ForegroundColor Cyan
$heads = & $python -m alembic heads
$heads
$headCount = @($heads | Where-Object { $_ -match "\(head\)" }).Count
if ($headCount -ne 1) { $failed += "alembic heads ($headCount heads)" }

Pop-Location

if (-not $SkipFrontend) {
    Push-Location $frontend
    Write-Host "`n== npm run build ==" -ForegroundColor Cyan
    npm run build
    if ($LASTEXITCODE -ne 0) { $failed += "npm run build" }
    Pop-Location
}

Write-Host ""
if ($failed.Count -eq 0) {
    Write-Host "ALL CHECKS PASSED" -ForegroundColor Green
    exit 0
}
Write-Host ("FAILED: " + ($failed -join ", ")) -ForegroundColor Red
exit 1
