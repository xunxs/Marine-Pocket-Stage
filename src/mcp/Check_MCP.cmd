@echo off
setlocal DisableDelayedExpansion
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Run Setup_MCP.cmd first.
    if not defined MARINE_BATCH pause
    exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -E -s -X utf8 "%~dp0probe.py" --profile "%~dp0..\.." --inspect
set "result=%errorlevel%"
if not defined MARINE_BATCH pause
exit /b %result%
