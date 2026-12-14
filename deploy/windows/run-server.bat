@echo off
rem Runs TeamContactFinder in server mode and starts it again if it stops. Used by the "TeamContactFinder" scheduled task.
cd /d "%~dp0..\.."
if not exist logs mkdir logs
set "TCF_HOST_NAME="
set "TCF_PORT=8765"
if exist "deploy\windows\server-settings.bat" call "deploy\windows\server-settings.bat"
set "NAME_ARG="
if defined TCF_HOST_NAME set "NAME_ARG=--allowed-host %TCF_HOST_NAME%"

:loop
if exist "logs\server.log" for %%A in ("logs\server.log") do if %%~zA gtr 5000000 move /y "logs\server.log" "logs\server.old.log" >nul
echo [%date% %time%] starting >> logs\server.log
"venv\Scripts\python.exe" -m app --host 0.0.0.0 --port %TCF_PORT% --no-browser %NAME_ARG% >> logs\server.log 2>&1
echo [%date% %time%] stopped with exit code %errorlevel%, restarting in 30 seconds >> logs\server.log
rem ping is the sleep: "timeout" does not work without a console
ping -n 31 127.0.0.1 >nul
goto loop
