# Stops the Tenderlens API (:8410) and web (:3410). -All also stops background jobs and PostgreSQL.
param([switch]$All)
foreach ($port in 8410, 3410) {
  $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
  foreach ($c in $conns) {
    try { Stop-Process -Id $c.OwningProcess -Force -Confirm:$false -ErrorAction Stop; Write-Host "Stopped process on :$port" } catch { }
  }
}

if ($All) {
  Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'app\.backfill' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; Write-Host "Stopped background job $($_.ProcessId)" }
  $pg = Join-Path $PSScriptRoot "postgres.ps1"
  $pgCtl = [IO.Path]::Combine($env:LOCALAPPDATA, "Tenderlens", "pgsql", "bin", "pg_ctl.exe")
  if (Test-Path $pgCtl) { & powershell -NoProfile -ExecutionPolicy Bypass -File $pg stop }
}
