@echo off
setlocal
cd /d "%~dp0.."
set "CFG=%~1"
if not defined CFG set "CFG=config\example.json"
if "%~1"=="" if exist config\local.json set "CFG=config\local.json"
if exist .venv\Scripts\python.exe (
    .venv\Scripts\python.exe -m client.gui "%CFG%"
) else (
    python -m client.gui "%CFG%"
)
if errorlevel 1 pause
