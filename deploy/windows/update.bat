@echo off
rem Pulls the latest version from GitHub, installs requirements and restarts the server.
cd /d "%~dp0..\.."
git pull --ff-only
if errorlevel 1 goto fail
"venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 goto fail
net session >nul 2>&1
if errorlevel 1 goto notadmin
schtasks /end /tn TeamContactFinder >nul 2>&1
schtasks /run /tn TeamContactFinder
if errorlevel 1 goto fail
echo.
echo Updated and restarted.
pause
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
