param(
    [switch]$Reload,
    [string]$BindHost = "",
    [int]$Port = 0
)

$ErrorActionPreference = "Stop"

$ScriptDir = $PSScriptRoot
$ProjectRoot = Split-Path -Parent $ScriptDir
$VenvPython = Join-Path $ScriptDir ".venv\Scripts\python.exe"
$EnvFile = Join-Path $ProjectRoot ".env"

if (-not (Test-Path $VenvPython)) {
    Write-Error "Virtual environment not found at $VenvPython. Create it with 'python -m venv desktop_agent\.venv' and install desktop_agent\requirements.txt."
    exit 1
}

# Load .env variables into process environment without overriding explicit environment values.
if (Test-Path $EnvFile) {
    Get-Content $EnvFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $key = $parts[0].Trim()
            $val = $parts[1].Trim()
            if ($key -and -not [Environment]::GetEnvironmentVariable($key, "Process")) {
                [Environment]::SetEnvironmentVariable($key, $val, "Process")
            }
        }
    }
}

if (-not $BindHost) {
    $BindHost = if ($env:DESKTOP_AGENT_HOST) { $env:DESKTOP_AGENT_HOST } else { "127.0.0.1" }
}
if ($BindHost -notin @("127.0.0.1", "localhost")) {
    Write-Warning "Unsafe host '$BindHost' overridden to loopback '127.0.0.1'."
    $BindHost = "127.0.0.1"
}

if ($Port -le 0) {
    $Port = if ($env:DESKTOP_AGENT_PORT -and ($env:DESKTOP_AGENT_PORT -as [int])) {
        [int]$env:DESKTOP_AGENT_PORT
    } else {
        8001
    }
}

$existing = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    $owningPids = ($existing | Select-Object -ExpandProperty OwningProcess -Unique) -join ", "
    Write-Error "Port $Port is already in use by PID(s): $owningPids. Stop the existing process before starting AURA Desktop Agent."
    exit 1
}

Set-Location $ProjectRoot

Write-Host "Starting AURA Desktop Agent on http://${BindHost}:${Port}" -ForegroundColor Cyan
Write-Host "Health check : http://${BindHost}:${Port}/health" -ForegroundColor Green
Write-Host "Swagger docs : http://${BindHost}:${Port}/docs" -ForegroundColor Green

$uvicornArgs = @("-m", "uvicorn", "desktop_agent.main:app", "--host", $BindHost, "--port", "$Port")
if ($Reload) {
    $uvicornArgs += "--reload"
}

& $VenvPython @uvicornArgs
exit $LASTEXITCODE
