@echo off
setlocal DisableDelayedExpansion
set "MARINE_HOME=%~dp0"
set "MARINE_QUIET=%MARINE_BATCH%"
set "MARINE_BATCH=1"
powershell.exe -NoLogo -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $base=$env:MARINE_HOME; $dir=Join-Path $base 'Profile\Scripts\MarineMCP'; & (Join-Path $dir 'Setup_MCP.cmd'); if($LASTEXITCODE -ne 0){exit 1}; $file=Join-Path $dir 'client.json'; $cfg=[IO.File]::ReadAllText($file) | ConvertFrom-Json; if(!(Test-Path -LiteralPath $cfg.mcpServers.marine.command -PathType Leaf)){exit 1}; Copy-Item -LiteralPath $file -Destination (Join-Path $base 'client.json') -Force; $toml=Join-Path $dir 'client.toml'; if(Test-Path -LiteralPath $toml -PathType Leaf){Copy-Item -LiteralPath $toml -Destination (Join-Path $base 'client.toml') -Force}; Write-Host 'Ready. Open Start.cmd and select MCP > READ. Give AGENTS.md and client.json to your local agent.'"
set "rc=%errorlevel%"
if not defined MARINE_QUIET pause
exit /b %rc%
