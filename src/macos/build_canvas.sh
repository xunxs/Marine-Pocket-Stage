#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p build
out=build/reaper_marine_canvas.dylib
clang++ -std=c++17 -O2 -fobjc-arc -dynamiclib -arch arm64 -arch x86_64 -mmacosx-version-min=11.0 \
  -fvisibility=hidden -framework Cocoa -framework QuartzCore -install_name @rpath/reaper_marine_canvas.dylib \
  src/macos/MarineCanvas.mm -o "$out"
codesign --force -s - --timestamp=none "$out"
codesign --verify --strict --all-architectures "$out"
lipo -verify_arch arm64 x86_64 "$out"
shasum -a 256 "$out"
if [[ $# -gt 0 ]]; then
  clang++ -std=c++17 -fobjc-arc -framework Cocoa -framework QuartzCore tests/canvas_mac.mm -o build/test-canvas
  build/test-canvas "$PWD/$out" "$1"
fi
