@echo off
cd /d "%~dp0"
title TeamContactFinder
venv\Scripts\python.exe -m app
if errorlevel 1 pause
