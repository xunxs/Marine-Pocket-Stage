#!/bin/bash
# Run only on a disposable hosted Mac. The opt-in Intel setup is VM-only.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${MAC_ENV:-}" == github-hosted &&
   "${RUNNER_OS:-}" == macOS && -d "$RUNNER_TEMP" ]]
test "$(git rev-parse HEAD)" = "$GITHUB_SHA"
test "$(uname -m)" = "$EXPECTED_ARCH"
echo "Testing $(sw_vers -productVersion) $(uname -m), commit $GITHUB_SHA"
python3 build_release.py --verify --out build/candidate
shopt -s nullglob
packages=(build/candidate/*_Theme_macOS.zip)
[[ ${#packages[@]} == 1 ]]
package=${packages[0]##*/}
tests=$(cd -P -- "$(dirname -- "$0")" && pwd)
probe="$tests/macos_probe.lua"
sandbox=$(mktemp -d "$RUNNER_TEMP/Marine.XXXXXX")
mkdir -p "$sandbox/音乐 & Stage"
ditto -x -k "${packages[0]}" "$sandbox/音乐 & Stage"
clang++ -std=c++17 -fobjc-arc -framework Cocoa -framework QuartzCore tests/canvas_mac.mm -o "$sandbox/test-canvas"
cd -P "$sandbox/音乐 & Stage/${package%.zip}"
shasum -a 256 -c SHA256SUMS.txt
test ! -e Profile/LangPack
test ! -e Profile/reaper-kb.ini
if grep -qi '^[[:space:]]*langpack[[:space:]]*=' Profile.ini; then exit 1; fi
for f in Profile/ColorThemes/MarinePocketStage{,_Night,_Blue}.ReaperThemeZip; do unzip -tq "$f"; done
for art in wings.jpg stage.jpg sing.jpg wink.png MidnightStage.png; do
  test -s "Profile/Scripts/MarineVSTAGE/assets/arrange/$art"
done
dylib=Profile/UserPlugins/reaper_marine_canvas.dylib
lipo "$dylib" -verify_arch arm64 x86_64
codesign --verify --strict --all-architectures "$dylib"
"$sandbox/test-canvas" "$PWD/$dylib" "$PWD/Profile"
for f in Start.command Launch.sh; do test -x "$f"; bash -n "$f"; done
# Validate argument boundaries and fresh/reused configs with a harmless stand-in.
fake="$sandbox/Test App.app"
mkdir -p "$fake/Contents/MacOS"
printf '%s\n' '#!/bin/bash' 'printf "%s\n" "$@"' > "$fake/Contents/MacOS/REAPER"
chmod 755 "$fake/Contents/MacOS/REAPER"
./Start.command "$fake" > "$sandbox/args"
printf '%s\n' -newinst -cfgfile "$PWD/Profile/reaper.ini" | diff - "$sandbox/args"
grep -Fx "lastthemefn5=$PWD/Profile/ColorThemes/MarinePocketStage_Night.ReaperThemeZip" Profile/reaper.ini
shasum Profile/reaper.ini > "$sandbox/initial"
./Start.command "$fake" > "$sandbox/args"
printf '%s\n' -newinst -cfgfile "$PWD/Profile/reaper.ini" | diff - "$sandbox/args"
shasum -c "$sandbox/initial"
echo 'PASS launcher reuse / isolated profile'
if [[ "${TEST_REAPER:-false}" != true ]]; then exit 0; fi
curl -fsSL --retry 3 -o "$sandbox/reaper.dmg" https://www.reaper.fm/files/7.x/reaper786_universal.dmg
echo "259f140eccd919b57d1faf5b2851a35ca077dd9993ca7cc5eb28d6d57b777866  $sandbox/reaper.dmg" | shasum -a 256 -c -
hdiutil attach -readonly -nobrowse -mountpoint "$sandbox/vol" "$sandbox/reaper.dmg" <<< 'Y' > "$sandbox/attach.log"
# Keep all support components outside the tested package.
app="$sandbox/REAPER.app"
test -f "$PWD/Profile/reaper.ini"
ditto "$sandbox/vol/REAPER.app" "$app"
codesign --verify --deep --strict --all-architectures "$app"
hdiutil detach "$sandbox/vol"
clang++ -std=c++17 -fobjc-arc -framework Cocoa -framework ApplicationServices \
  "$tests/macos_audio.mm" -o "$sandbox/audio"
if [[ "$(uname -m)" == x86_64 ]]; then
  osacompile -o "$sandbox/decline-rewire.scpt" "$tests/macos_cancel_rewire.applescript"
  osascript "$sandbox/decline-rewire.scpt" 0
fi

# A headless Intel 26 image can wait on an invisible ReWire authorization.
# Only on explicit opt-in, try the signed user bundles first. Never overwrite.
if [[ "${SETUP_REWIRE:-false}" == true ]]; then
  [[ "$RUNNER_ARCH" == X64 && "$(uname -m)" == x86_64 &&
     "$(sw_vers -productVersion)" == 26.* && "$HOME" == /Users/runner ]]
  plugins="$app/Contents/Plugins"
  for component in ReWire.bundle REAPERReWireDev.bundle; do
    [[ -d "$plugins/$component" && ! -L "$plugins/$component" ]]
    /usr/bin/codesign --verify --strict --all-architectures "$plugins/$component"
  done
  rw="Library/Application Support/Propellerhead Software/ReWire"
  place_bundles() {
    local component dest="$HOME/$rw"
    local -a launch
    launch=(/usr/bin/env)
    if [[ "$1" == system ]]; then
      dest="/$rw"
      launch=(/usr/bin/sudo -n)
    fi
    if [[ -e "$dest" || -L "$dest" || -L "${dest%/*}" ]]; then
      echo "Refusing to replace a ReWire installation"; exit 1
    fi
    "${launch[@]}" /bin/mkdir -p "${dest%/*}"
    "${launch[@]}" /bin/mkdir "$dest"
    for component in ReWire.bundle REAPERReWireDev.bundle; do
      "${launch[@]}" /usr/bin/ditto "$plugins/$component" "$dest/$component"
      /usr/bin/codesign --verify --strict --all-architectures "$dest/$component"
      diff -rq "$plugins/$component" "$dest/$component"
      echo "Verified official $component in fresh $1 folder"
    done
  }
  place_bundles user
fi
export MARINE_PROBE_PROFILE="$PWD/Profile"
export MARINE_PROBE_ARCH="$(uname -m)"
# The probe runs only in this test copy, after the deck has displayed a frame.
python3 - "$probe" <<'PY'
from pathlib import Path
import math, struct, sys, wave
with wave.open("Profile/test-tone.wav", "wb") as tone:
    tone.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
    tone.writeframes(b"".join(struct.pack("<h", round(3276.7 * math.sin(math.tau * 440 * i / 48000)))
                              for i in range(48000)))
p=Path('Profile/Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua')
s=p.read_text()
key='        work:dispatch()'
assert s.count(key)==1
p.write_text(s.replace(key,key+'\n'+Path(sys.argv[1]).read_text()))
with Path('Profile/Scripts/__startup.lua').open('a') as f:
    f.write('\nlocal f=assert(io.open(reaper.GetResourcePath().."/boot.log","w")); f:write(reaper.GetOS()," ",reaper.GetLastColorThemeFile()," tracks ",reaper.CountTracks(0)); f:close()\n')
PY
./Start.command "$app" > "$sandbox/host.log" 2>&1 &
host=$!
stop_host() {
  local cmd
  cmd=$(ps -ww -p "$host" -o command= 2>/dev/null || true)
  if [[ "$cmd" == *"$app/Contents/MacOS/REAPER "*"$PWD/Profile/reaper.ini"* ]]; then
    kill -TERM "$host" 2>/dev/null || true
    for _ in {1..5}; do kill -0 "$host" 2>/dev/null || break; sleep 1; done
    if [[ "$(ps -ww -p "$host" -o command= 2>/dev/null || true)" == "$cmd" ]]; then
      kill -KILL "$host" 2>/dev/null || true
    fi
    wait "$host" || true
  fi
}
trap stop_host EXIT
used_system=0
declined_audio=0
poll_end=90
for ((i=1; i<=poll_end; i++)); do
  if [[ -s Profile/probe.log ]]; then
    if grep -q '^FAIL ' Profile/probe.log; then break; fi
    if grep -Fxq 'PASS native REAPER / six tabs' Profile/probe.log; then
      cat Profile/probe.log
      kill -0 "$host"
      exit 0
    fi
  fi
  if ! kill -0 "$host" 2>/dev/null; then break; fi
  if (( i==8 || i==22 || i==48 || i==70 || i==82 || (i>90 && i%30==0) )); then
    echo "Waiting for REAPER UI (poll $i)"
    ps -p "$host" -o stat=,etime=,%cpu=,rss=
    cat Profile/boot.log Profile/probe.log 2>/dev/null || true
    if [[ ! -f Profile/boot.log &&
          "$(ps -ww -p "$host" -o command=)" == *"$app/Contents/MacOS/REAPER "*"$PWD/Profile/reaper.ini"* ]] &&
       sample "$host" 1 -file "$sandbox/startup.txt" && [[ ! -f Profile/boot.log ]]; then
      # A cold Intel 26 VM can spend the entire first window loading
      # AppKit's audio question. Waiting for its nib is never permission to click.
      if (( i==82 && used_system && !declined_audio )) &&
         grep -Fq 'Init_Audio(' "$sandbox/startup.txt" &&
         grep -Fq 'NSAlert init]' "$sandbox/startup.txt" &&
         grep -Fq 'loadNibNamed:' "$sandbox/startup.txt"; then
        echo "REAPER is still loading the audio dialog; extending startup wait"
        poll_end=240
      fi
      if [[ "$MARINE_PROBE_ARCH" == x86_64 ]] &&
         grep -q 'doRewireDeviceInstall' "$sandbox/startup.txt" &&
         grep -q 'AuthorizationCopyRights' "$sandbox/startup.txt"; then
        echo "Waiting for the optional Intel ReWire dialog"
        if [[ "${SETUP_REWIRE:-false}" == true && "$used_system" == 0 ]]; then
          echo "REAPER still requested ReWire installation after user setup"
          stop_host
          if kill -0 "$host" 2>/dev/null; then echo "Original host did not exit"; exit 1; fi
          test ! -e Profile/boot.log
          test ! -e Profile/probe.log
          place_bundles system
          used_system=1
          ./Start.command "$app" >> "$sandbox/host.log" 2>&1 &
          host=$!
        else
          # Decline only a new, unique dialog with this REAPER in front.
          osascript "$sandbox/decline-rewire.scpt" "$host" || echo "No accessible ReWire cancel button"
        fi
      elif [[ "$declined_audio" == 0 ]] &&
           grep -q 'Init_Audio(' "$sandbox/startup.txt" &&
           grep -q 'MessageBox(' "$sandbox/startup.txt" &&
           grep -q 'NSRunAlertPanel' "$sandbox/startup.txt" &&
           grep -q 'NSApplication runModalForWindow:' "$sandbox/startup.txt"; then
        # Only decline a recognized device setup question on this host.
        if "$sandbox/audio" "$host" "$app/Contents/MacOS/REAPER" --decline; then
          declined_audio=1
          # Leave time for the actual probe if the prompt appeared late.
          if (( used_system && i>50 )); then poll_end=$((i+40)); fi
        else
          echo "Could not verify a device question on the focused REAPER window"
        fi
      else
        awk '/^Call graph:/{n=48} n-->0 {print substr($0,1,156)}' "$sandbox/startup.txt"
      fi
    fi
  fi
  sleep 1
done
ls -1 Profile
cat Profile/boot.log Profile/probe.log 2>/dev/null || true
tail -n 12 "$sandbox/host.log"
exit 1
