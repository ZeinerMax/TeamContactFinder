<#
Installs TeamContactFinder as an always-on server on this Windows computer.
Run from an elevated PowerShell (right-click > Run as administrator):

    powershell -ExecutionPolicy Bypass -File deploy\windows\install-service.ps1 -HostName <tailscale-name>

What it does: scheduled task that starts at boot (as SYSTEM, restarts after a crash), a firewall
rule that lets only Tailscale addresses reach the port, and power settings so the computer never
sleeps while plugged in (also with the lid closed). Safe to run again: it replaces its own task and rule.
#>
param(
    [Parameter(Mandatory = $true)][string]$HostName,
    [ValidateRange(1024, 65535)][int]$Port = 8765
)
$ErrorActionPreference = "Stop"

$principalCheck = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principalCheck.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run this script as Administrator (right-click PowerShell, then Run as administrator)."
}
if ($HostName -notmatch '^[A-Za-z0-9][A-Za-z0-9.-]*$') {
    throw "HostName may only contain letters, digits, dots and dashes (use the name shown in the Tailscale app)."
}

$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$python = Join-Path $root "venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Python environment not found at $python. Create it first (see docs\deploy-windows-laptop.md)."
}

$settingsFile = Join-Path $root "app_data\settings.json"
$hasPassword = $false
if (Test-Path $settingsFile) {
    try { $hasPassword = [bool](Get-Content $settingsFile -Raw | ConvertFrom-Json).password_hash } catch { $hasPassword = $false }
}
if (-not $hasPassword) {
    throw "No shared password is set yet. Run:  venv\Scripts\python.exe -m app set-password   and then run this script again."
}

# 0. The server runs as SYSTEM, so nobody else may be able to edit the code or read the key and password hash.
#    Only SYSTEM, Administrators and the person running this script keep access to the project folder.
$me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
icacls $root /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" "*${me}:(OI)(CI)M" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Could not restrict the permissions of $root." }
Write-Host "Folder permissions restricted to SYSTEM, Administrators and you."

# 1. Settings read by run-server.bat
$settingsBat = Join-Path $PSScriptRoot "server-settings.bat"
Set-Content -Path $settingsBat -Encoding ASCII -Value @("@echo off", "set `"TCF_HOST_NAME=$HostName`"", "set `"TCF_PORT=$Port`"")

# 2. Scheduled task: starts at boot, restarts after failures, no time limit
$taskName = "TeamContactFinder"
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
}
$bat = Join-Path $PSScriptRoot "run-server.bat"
$action = New-ScheduledTaskAction -Execute ('"{0}"' -f $bat) -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings `
    -Description "TeamContactFinder server (Tailscale + shared password)" | Out-Null
Write-Host "Scheduled task '$taskName' registered."

# 3. Firewall: only Tailscale addresses may connect
$ruleName = "TeamContactFinder (Tailscale only)"
Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
try {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port `
        -RemoteAddress "100.64.0.0/10" -InterfaceAlias "Tailscale" -Profile Any -ErrorAction Stop | Out-Null
    Write-Host "Firewall rule '$ruleName' added (port $Port, Tailscale network adapter only)."
} catch {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port `
        -RemoteAddress "100.64.0.0/10" -Profile Any | Out-Null
    Write-Warning "Could not tie the rule to the Tailscale adapter (is Tailscale installed and running?). It allows 100.64.0.0/10 only."
}

# Leftover rules for python.exe can undo this rule: a Block rule wins over our Allow, an Allow for any address removes the limit.
$leftover = @(Get-NetFirewallApplicationFilter -ErrorAction SilentlyContinue |
    Where-Object { $_.Program -like "*python*.exe" } |
    ForEach-Object { Get-NetFirewallRule -AssociatedNetFirewallApplicationFilter $_ -ErrorAction SilentlyContinue } |
    Where-Object { $_.Enabled -eq "True" -and $_.Direction -eq "Inbound" })
foreach ($r in $leftover) {
    Write-Warning "Existing inbound firewall rule for python.exe: '$($r.DisplayName)' ($($r.Action)). Remove it if it came from a Windows pop-up:  Remove-NetFirewallRule -DisplayName '$($r.DisplayName)'"
}

# 4. Power: never sleep or hibernate on mains, do nothing when the lid is closed
powercfg /change standby-timeout-ac 0 | Out-Null
powercfg /change hibernate-timeout-ac 0 | Out-Null
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0 | Out-Null
powercfg /setactive SCHEME_CURRENT | Out-Null
Write-Host "Power settings: no sleep or hibernate on mains, lid close does nothing."

# 5. Start it and check
Start-ScheduledTask -TaskName $taskName
Start-Sleep -Seconds 6
try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/login" -UseBasicParsing -TimeoutSec 10
    Write-Host "Server is answering (HTTP $($r.StatusCode))." -ForegroundColor Green
} catch {
    Write-Warning "The server did not answer yet. Read logs\server.log in $root."
}
Write-Host ""
Write-Host "Open from any computer on your Tailscale network:  http://${HostName}:$Port" -ForegroundColor Green
