$ErrorActionPreference='Stop'
Push-Location $PSScriptRoot
try {
    # Keep the preferred image base independent of the output path. ASLR stays enabled.
    & g++.exe -std=c++17 -O2 -Wall -Wextra -s -static -shared -municode '-Wl,--no-insert-timestamp,--image-base,0x1d7300000' -o MarineCanvas.dll arrange_canvas.cpp -lcomctl32 -lgdiplus -lgdi32 -luser32 -ldcomp -ld3d11 -ldwmapi
    if ($LASTEXITCODE -ne 0){throw 'Build failed'}
    & g++.exe -std=c++17 -O2 -Wall -Wextra -s -static -shared '-Wl,--no-insert-timestamp' -o reaper_marine_deck.dll deck_action.cpp
    if ($LASTEXITCODE -ne 0){throw 'Deck action build failed'}
} finally { Pop-Location }
