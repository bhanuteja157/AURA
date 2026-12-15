$ErrorActionPreference = "Stop"

$HealthcareDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $HealthcareDir
$PythonExe = Join-Path $HealthcareDir ".venv\Scripts\python.exe"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Virtual environment not found at $PythonExe. Create it with: python -m venv healthcare\.venv && .\healthcare\.venv\Scripts\python.exe -m pip install -r healthcare\requirements.txt"
    exit 1
}

Set-Location $RepoRoot
Write-Host "Starting AURA Healthcare Backend on http://127.0.0.1:8003 ..." -ForegroundColor Cyan
& $PythonExe -m uvicorn healthcare.main:app --host 127.0.0.1 --port 8003
