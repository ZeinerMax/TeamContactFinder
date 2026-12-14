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
Get-NetFirewallRule -DisplayName "TeamContactFinder (Tailscale only)" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Remove-Item (Join-Path $PSScriptRoot "server-settings.bat") -ErrorAction SilentlyContinue
Write-Host "Firewall rule removed. Power settings were left as they are (change them in Windows power options if you want)."
