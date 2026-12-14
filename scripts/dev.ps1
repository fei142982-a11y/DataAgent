param(
    [switch]$StopAll
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$venvPy = Join-Path $root "backend\.venv\Scripts\python.exe"

if ($StopAll) {
    & powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "pg-local.ps1") -Action stop
    Write-Output "Local PostgreSQL stopped."
    exit 0
}

Write-Output "[1/3] Starting local PostgreSQL 17..."
& powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "pg-local.ps1") -Action start

Write-Output "[2/3] Starting FastAPI backend on http://127.0.0.1:8000 ..."
Start-Process -FilePath $venvPy -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--reload" -WorkingDirectory (Join-Path $root "backend")

Write-Output "[3/3] Starting Vite frontend on http://localhost:5173 ..."
Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev" -WorkingDirectory (Join-Path $root "frontend")

Write-Output "DataAgent services launched! Open http://localhost:5173 in your browser."
