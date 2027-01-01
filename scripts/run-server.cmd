@echo off
setlocal
cd /d "%~dp0.."
set "CFG=%~1"
if not defined CFG set "CFG=config\example.json"
if exist .venv\Scripts\python.exe (
    .venv\Scripts\python.exe -m server.main "%CFG%"
) else (
    python -m server.main "%CFG%"
)
if errorlevel 1 pause
