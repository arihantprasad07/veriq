$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$oldLocation = Get-Location
Set-Location $root
$python = Join-Path $root ".venv\Scripts\python.exe"
try {
    if (-not (Test-Path $python)) { throw "Create .venv and install requirements-dev.txt first." }
    & $python -u -m local.server --host 0.0.0.0 --port 8000 --https --seed 25
} finally {
    Set-Location $oldLocation
}
