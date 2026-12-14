@echo off
rem Pulls the latest version from GitHub, installs requirements and restarts the server.
cd /d "%~dp0..\.."
set "TCF_PORT=8765"
if exist "deploy\windows\server-settings.bat" call "deploy\windows\server-settings.bat"

net session >nul 2>&1
if errorlevel 1 (set "ELEVATED=0") else (set "ELEVATED=1")

if "%ELEVATED%"=="1" call :stopserver

git pull --ff-only
if errorlevel 1 goto fail
"venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 goto fail

if "%ELEVATED%"=="0" goto notadmin
schtasks /run /tn TeamContactFinder
if errorlevel 1 goto fail
echo.
echo Updated and restarted.
pause
exit /b 0

:stopserver
schtasks /end /tn TeamContactFinder >nul 2>&1
rem ending the task stops the batch file but can leave python running, so stop whatever still listens on the port
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort %TCF_PORT% -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"
exit /b 0

:notadmin
echo.
echo The files are updated, but the server was NOT restarted because this window is not elevated.
echo Close it, then right-click update.bat and choose Run as administrator, or restart the laptop.
pause
exit /b 0

:fail
echo.
echo The update failed. Read the messages above.
pause
exit /b 1
