@echo off
setlocal DisableDelayedExpansion
py -3.12 -I -V >nul 2>&1
if errorlevel 1 (
    python -I -X utf8 "%~dp0setup_client.py"
) else (
    py -3.12 -I -X utf8 "%~dp0setup_client.py"
)
if errorlevel 1 (
    echo Setup failed. Check Python, the folder and the package index connection.
    if not defined MARINE_BATCH pause
    exit /b 1
)
if not defined MARINE_BATCH pause
exit /b 0
