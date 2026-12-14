<# Removes the TeamContactFinder scheduled task and firewall rule. Run as Administrator. #>
$ErrorActionPreference = "Stop"
$principalCheck = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principalCheck.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run this script as Administrator."
}
$taskName = "TeamContactFinder"
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    Write-Host "Scheduled task removed."
}
$port = 8765
$bat = Join-Path $PSScriptRoot "server-settings.bat"
if (Test-Path $bat) { $m = Select-String -Path $bat -Pattern 'TCF_PORT=(\d+)'; if ($m) { $port = [int]$m.Matches[0].Groups[1].Value } }
# ending the task stops the batch file but can leave python running: stop whatever still listens on the port
Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
Get-NetFirewallRule -DisplayName "TeamContactFinder (Tailscale only)" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Remove-Item (Join-Path $PSScriptRoot "server-settings.bat") -ErrorAction SilentlyContinue
Write-Host "Firewall rule removed. Power settings were left as they are (change them in Windows power options if you want)."
