@echo off
rem Starts TeamContactFinder in server mode. Used by the "TeamContactFinder" scheduled task.
cd /d "%~dp0..\.."
if not exist logs mkdir logs
set "TCF_HOST_NAME="
set "TCF_PORT=8765"
if exist "deploy\windows\server-settings.bat" call "deploy\windows\server-settings.bat"
set "NAME_ARG="
if defined TCF_HOST_NAME set "NAME_ARG=--allowed-host %TCF_HOST_NAME%"
echo [%date% %time%] starting >> logs\server.log
"venv\Scripts\python.exe" -m app --host 0.0.0.0 --port %TCF_PORT% --no-browser %NAME_ARG% >> logs\server.log 2>&1
echo [%date% %time%] stopped with exit code %errorlevel% >> logs\server.log
