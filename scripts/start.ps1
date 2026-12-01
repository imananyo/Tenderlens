# Starts Tenderlens locally: API on :8410, web on :3410, then opens the browser.
#   powershell -ExecutionPolicy Bypass -File scripts\start.ps1 [-Dev] [-Rebuild]
param([switch]$Dev, [switch]$Rebuild, [switch]$NoBrowser)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$appData = Join-Path $env:LOCALAPPDATA "Tenderlens"
$py = Join-Path $appData "venv\Scripts\python.exe"
New-Item -ItemType Directory -Force (Join-Path $appData "logs") | Out-Null

function Test-Port($port) { [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) }

if (-not (Test-Path $py)) {
  Write-Host "Creating Python environment (first run)..."
  & py -3.12 -m venv (Join-Path $appData "venv")
  & $py -m pip install --upgrade pip | Out-Null
  & $py -m pip install -r (Join-Path $root "backend\requirements-dev.txt")
}
if (-not (Test-Path (Join-Path $root "web\node_modules"))) {
  Write-Host "Installing web dependencies (first run)..."
  Push-Location (Join-Path $root "web"); npm install; Pop-Location
}

# PostgreSQL (portable, per-user) when the install uses it — see scripts\postgres.ps1
$envFile = Join-Path $root ".env"
if ((Test-Path $envFile) -and (Select-String -Path $envFile -Pattern '^DATABASE_URL=postgresql' -Quiet)) {
  & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "postgres.ps1") start
}

if (Test-Port 8410) { Write-Host "API already running on :8410" } else {
  Write-Host "Starting API on http://127.0.0.1:8410 ..."
  Start-Process -FilePath $py -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8410" `
    -WorkingDirectory (Join-Path $root "backend") -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $appData "logs\api.log") -RedirectStandardError (Join-Path $appData "logs\api.err.log")
}

$web = Join-Path $root "web"
if (Test-Port 3410) { Write-Host "Web already running on :3410" } else {
  $env:BACKEND_URL = "http://127.0.0.1:8410"
  if ($Dev) {
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npx next dev -p 3410" -WorkingDirectory $web -WindowStyle Hidden `
      -RedirectStandardOutput (Join-Path $appData "logs\web.log") -RedirectStandardError (Join-Path $appData "logs\web.err.log")
  } else {
    $env:NEXT_DIST_DIR = ".next-prod"
    if ($Rebuild -or -not (Test-Path (Join-Path $web ".next-prod\BUILD_ID"))) {
      Write-Host "Building web app (one-time, ~1 minute)..."
      Push-Location $web; npx next build; Pop-Location
    }
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npx next start -p 3410" -WorkingDirectory $web -WindowStyle Hidden `
      -RedirectStandardOutput (Join-Path $appData "logs\web.log") -RedirectStandardError (Join-Path $appData "logs\web.err.log")
  }
}

Write-Host "Waiting for services..."
for ($i = 0; $i -lt 120; $i++) {
  try {
    $h = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 http://127.0.0.1:8410/api/health
    $w = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 http://127.0.0.1:3410/
    if ($h.StatusCode -eq 200 -and $w.StatusCode -eq 200) { break }
  } catch { Start-Sleep -Seconds 2 }
}
Write-Host "Tenderlens is running: http://localhost:3410  (API docs: http://127.0.0.1:8410/docs)"
Write-Host "Admin sign-in: admin@tenderlens.local / Admin@12345 (change it in Settings > Account)"
if (-not $NoBrowser) { Start-Process "http://localhost:3410" }
