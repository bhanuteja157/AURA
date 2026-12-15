param(
    [switch]$Reload,
    [switch]$BuildFrontend,
    [string]$BindHost = "",
    [int]$Port = 0
)

$ErrorActionPreference = "Stop"

$ProjectRoot = $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot "desktop_agent\.venv\Scripts\python.exe"
$EnvFile = Join-Path $ProjectRoot ".env"
$FrontendDir = Join-Path $ProjectRoot "frontend"
$FrontendPkg = Join-Path $FrontendDir "package.json"
$FrontendDistIndex = Join-Path $FrontendDir "dist\index.html"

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

# Build React frontend into static production files automatically if package.json exists.
if (Test-Path $FrontendPkg) {
    if ($BuildFrontend -or -not (Test-Path $FrontendDistIndex)) {
        Write-Host "Building React frontend into frontend/dist..." -ForegroundColor Cyan
        Push-Location $FrontendDir
        try {
            if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
                & npm.cmd install
                if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            }
            & npm.cmd run build
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        } finally {
            Pop-Location
        }
    }
} else {
    Write-Host "Frontend package.json not found yet; starting unified backend without static bundle." -ForegroundColor Yellow
}

if (-not $BindHost) {
    $BindHost = if ($env:AURA_HOST) { $env:AURA_HOST } else { "127.0.0.1" }
}
if ($BindHost -notin @("127.0.0.1", "localhost")) {
    Write-Warning "Unsafe host '$BindHost' overridden to loopback '127.0.0.1'."
    $BindHost = "127.0.0.1"
}

if ($Port -le 0) {
    $Port = if ($env:AURA_PORT -and ($env:AURA_PORT -as [int])) {
        [int]$env:AURA_PORT
    } else {
        8000
    }
}

$existing = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    $owningPids = ($existing | Select-Object -ExpandProperty OwningProcess -Unique) -join ", "
    Write-Error "Port $Port is already in use by PID(s): $owningPids. Stop the existing process before starting AURA."
    exit 1
}

Set-Location $ProjectRoot

Write-Host "Starting AURA Unified Server on http://${BindHost}:${Port}" -ForegroundColor Cyan
Write-Host "App URL      : http://${BindHost}:${Port}" -ForegroundColor Green
Write-Host "Health check : http://${BindHost}:${Port}/health" -ForegroundColor Green
Write-Host "Module status: http://${BindHost}:${Port}/api/system/modules" -ForegroundColor Green
Write-Host "Swagger docs : http://${BindHost}:${Port}/docs" -ForegroundColor Green

$uvicornArgs = @("-m", "uvicorn", "main:app", "--host", $BindHost, "--port", "$Port")
if ($Reload) {
    $uvicornArgs += "--reload"
}

& $VenvPython @uvicornArgs
exit $LASTEXITCODE
