# Local PostgreSQL for Tenderlens (portable build, runs as the current user — no admin, no Windows service).
#   powershell -ExecutionPolicy Bypass -File scripts\postgres.ps1 init     # one-time: create cluster, role, database, write .env
#   powershell -ExecutionPolicy Bypass -File scripts\postgres.ps1 start|stop|status
# Binaries:  %LOCALAPPDATA%\Tenderlens\pgsql      Data: %LOCALAPPDATA%\Tenderlens\pgdata      Port: 5433 (localhost only)
param([Parameter(Mandatory = $true)][ValidateSet("init", "start", "stop", "status")][string]$Action)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$appData = Join-Path $env:LOCALAPPDATA "Tenderlens"
$bin = Join-Path $appData "pgsql\bin"
$data = Join-Path $appData "pgdata"
$log = Join-Path $appData "logs\postgres.log"
$port = 5433

function Test-PgRunning { [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) }
function Start-Pg {
  # Own hidden window: postgres must not inherit this script's stdout, or callers that pipe/capture output hang.
  $p = Start-Process -FilePath (Join-Path $bin "pg_ctl.exe") -ArgumentList "-D", "`"$data`"", "-l", "`"$log`"", "-w", "start" -WindowStyle Hidden -PassThru
  $p.WaitForExit(60000) | Out-Null  # wait for pg_ctl only, not the server it launches
  for ($i = 0; ($i -lt 30) -and -not (Test-PgRunning); $i++) { Start-Sleep 1 }
  if (-not (Test-PgRunning)) { throw "PostgreSQL did not start; see $log" }
}
function New-Secret { -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 32 | ForEach-Object { [char]$_ }) }

if (-not (Test-Path (Join-Path $bin "pg_ctl.exe"))) { throw "PostgreSQL binaries not found in $bin" }

switch ($Action) {
  "init" {
    if (Test-Path (Join-Path $data "PG_VERSION")) { Write-Host "Cluster already exists at $data"; break }
    New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
    $superPw = New-Secret; $appPw = New-Secret
    $pwFile = Join-Path $env:TEMP ("tl-pg-" + [guid]::NewGuid() + ".txt")
    [IO.File]::WriteAllText($pwFile, $superPw)
    try {
      & (Join-Path $bin "initdb.exe") -D $data -U postgres --pwfile=$pwFile -A scram-sha-256 -E UTF8 --locale=C | Out-Null
    } finally { Remove-Item $pwFile -Force -ErrorAction SilentlyContinue }
    Add-Content (Join-Path $data "postgresql.conf") "`nlisten_addresses = 'localhost'`nport = $port`nmax_connections = 50`n"
    Start-Pg
    $env:PGPASSWORD = $superPw
    & (Join-Path $bin "psql.exe") -h localhost -p $port -U postgres -v ON_ERROR_STOP=1 -q -c "CREATE ROLE tenderlens LOGIN SUPERUSER PASSWORD '$appPw';" -c "CREATE DATABASE tenderlens OWNER tenderlens;"
    Remove-Item Env:PGPASSWORD
    # Store credentials only in the git-ignored .env and a user-only file in the data folder.
    $envFile = Join-Path $root ".env"
    $url = "postgresql+psycopg://tenderlens:$appPw@localhost:$port/tenderlens"
    $lines = if (Test-Path $envFile) { Get-Content $envFile | Where-Object { $_ -notmatch '^DATABASE_URL=' } } else { @() }
    Set-Content -Path $envFile -Encoding ascii -Value ($lines + "DATABASE_URL_POSTGRES=$url")
    Set-Content -Path (Join-Path $appData "postgres-superuser.txt") -Encoding ascii -Value $superPw
    Write-Host "PostgreSQL cluster ready on localhost:$port (database 'tenderlens'). Connection string saved to .env as DATABASE_URL_POSTGRES."
  }
  "start" {
    if (Test-PgRunning) { Write-Host "PostgreSQL already running on :$port"; break }
    New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
    Start-Pg
    Write-Host "PostgreSQL started on :$port"
  }
  "stop" {
    if (-not (Test-PgRunning)) { Write-Host "PostgreSQL is not running"; break }
    $p = Start-Process -FilePath (Join-Path $bin "pg_ctl.exe") -ArgumentList "-D", "`"$data`"", "-m", "fast", "-w", "stop" -WindowStyle Hidden -PassThru
    $p.WaitForExit(60000) | Out-Null
    Write-Host "PostgreSQL stopped"
  }
  "status" { & (Join-Path $bin "pg_ctl.exe") -D $data status }
}
