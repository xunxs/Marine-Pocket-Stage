param([switch]$DeckOnly)
$ErrorActionPreference='Stop'
Push-Location $PSScriptRoot
try {
    # Keep the preferred image base independent of the output path. ASLR stays enabled.
    if (!$DeckOnly) {
        & g++.exe -std=c++17 -O2 -Wall -Wextra -s -static -shared -municode '-Wl,--no-insert-timestamp,--image-base,0x1d7300000' -o MarineCanvas.dll arrange_canvas.cpp -lcomctl32 -lgdiplus -lgdi32 -luser32 -ldcomp -ld3d11 -ldwmapi
        if ($LASTEXITCODE -ne 0){throw 'Build failed'}
    }
    # REAPER's C++ PCM_source ABI on Windows requires an MSVC-compatible compiler.
    if ($env:VSCMD_ARG_TGT_ARCH -ne 'x64') {
        $vs = & "${env:ProgramFiles(x86)}/Microsoft Visual Studio/Installer/vswhere.exe" -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
        if (!$vs) { throw 'Install the x64 Visual C++ Build Tools' }
        Import-Module "$vs/Common7/Tools/Microsoft.VisualStudio.DevShell.dll"
        Enter-VsDevShell -VsInstallPath $vs -SkipAutomaticLocation -DevCmdArguments '-arch=x64 -host_arch=x64' | Out-Null
    }
    $tmp=New-Item -Path (Join-Path $env:TEMP ([guid]::NewGuid().ToString())) -ItemType Directory
    & cl.exe /nologo /std:c++17 /EHsc /O2 /W3 /LD /MT /utf-8 "/Fo$tmp/deck.obj" /Fe:reaper_marine_deck.dll deck_action.cpp user32.lib gdi32.lib /link /Brepro "/IMPLIB:$tmp/deck.lib"
    if ($LASTEXITCODE -ne 0){throw 'Deck action build failed'}
    Remove-Item -LiteralPath "$tmp/deck.obj","$tmp/deck.lib","$tmp/deck.exp" -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $tmp.FullName
} finally { Pop-Location }
