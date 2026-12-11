$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$oldLocation = Get-Location
$oldPythonPath = $env:PYTHONPATH
Set-Location $root
$python = Join-Path $root ".venv\Scripts\python.exe"
$paths = @((Join-Path $root "src\layer\python"), $root)
if ($oldPythonPath) { $paths += $oldPythonPath }
$env:PYTHONPATH = $paths -join [System.IO.Path]::PathSeparator
try {
    if (-not (Test-Path $python)) { throw "Create .venv and install requirements-dev.txt first." }
    & $python -u -m local.server --host 0.0.0.0 --port 8000 --https --seed 25
} finally {
    Set-Location $oldLocation
    if ($null -eq $oldPythonPath) { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue }
    else { $env:PYTHONPATH = $oldPythonPath }
}
