# Start Tenderlens automatically when you sign in to Windows (per-user, no admin rights needed).
#   powershell -ExecutionPolicy Bypass -File scripts\autostart.ps1 enable    # add to your Startup folder
#   powershell -ExecutionPolicy Bypass -File scripts\autostart.ps1 disable   # remove it
#   powershell -ExecutionPolicy Bypass -File scripts\autostart.ps1 status
# At sign-in it starts PostgreSQL, the API (with its scheduler: GeM hourly, GeM results hourly, NIC portals every 2 h,
# World Bank every 6 h, full GeM re-read nightly at 01:30) and the web app, without opening a browser window.
# Note: nothing runs while the PC is shut down or asleep. For 24x7 collection, deploy to a server (docs\DEPLOY.md).
param([Parameter(Mandatory = $true)][ValidateSet("enable", "disable", "status")][string]$Action)
$startup = [Environment]::GetFolderPath("Startup")
$entry = Join-Path $startup "Tenderlens.cmd"
$start = Join-Path $PSScriptRoot "start.ps1"

switch ($Action) {
  "enable" {
    $cmd = "@echo off`r`nrem Starts Tenderlens at sign-in (created by scripts\autostart.ps1)`r`n" +
           "start `"`" /min powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$start`" -NoBrowser`r`n"
    [IO.File]::WriteAllText($entry, $cmd)
    Write-Host "Enabled: $entry"
  }
  "disable" {
    if (Test-Path $entry) { Remove-Item $entry -Force -Confirm:$false; Write-Host "Disabled (removed $entry)" } else { Write-Host "Not enabled" }
  }
  "status" { if (Test-Path $entry) { Write-Host "Enabled: $entry" } else { Write-Host "Not enabled" } }
}
