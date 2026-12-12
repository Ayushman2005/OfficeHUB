# Launch both OfficeHub FastAPI backend (port 8000) and Vite frontend (port 5173)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$pyExe = Join-Path $backendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $pyExe)) {
    Write-Error "Backend virtual environment not found at $pyExe. Create it and install backend/requirements.txt first."
}

$env:PYTHONUNBUFFERED = "1"
Write-Host "Starting OfficeHub Backend on http://127.0.0.1:8000 (logs -> backend/logs/officehub.log) ..." -ForegroundColor Cyan
$be = Start-Process -FilePath $pyExe -ArgumentList "-u", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--reload" -WorkingDirectory $backendDir -NoNewWindow -PassThru

try {
    Write-Host "Starting OfficeHub Frontend on http://localhost:5173 ..." -ForegroundColor Cyan
    Push-Location $frontendDir
    npm run dev
} finally {
    Pop-Location -ErrorAction SilentlyContinue
    if ($be -and !$be.HasExited) {
        taskkill /PID $($be.Id) /T /F 2>$null | Out-Null
        Stop-Process -Id $be.Id -Force -ErrorAction SilentlyContinue
    }
}
