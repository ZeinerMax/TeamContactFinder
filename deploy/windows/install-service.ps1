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
New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port `
    -RemoteAddress "100.64.0.0/10" -Profile Any | Out-Null
Write-Host "Firewall rule '$ruleName' added (port $Port, Tailscale addresses only)."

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
