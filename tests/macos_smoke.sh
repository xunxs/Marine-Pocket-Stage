#!/bin/bash
# Run only on a disposable hosted Mac. All files live under RUNNER_TEMP.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == macOS && -d "$RUNNER_TEMP" ]]
test "$(git rev-parse HEAD)" = "$GITHUB_SHA"
test "$(uname -m)" = "$EXPECTED_ARCH"
echo "Testing $(sw_vers -productVersion) $(uname -m), commit $GITHUB_SHA"
python3 build_release.py --verify --out build/candidate
shopt -s nullglob
packages=(build/candidate/*_Theme_macOS.zip)
[[ ${#packages[@]} == 1 ]]
package=${packages[0]##*/}
probe="$PWD/tests/macos_probe.lua"
sandbox=$(mktemp -d "$RUNNER_TEMP/Marine.XXXXXX")
mkdir -p "$sandbox/音乐 & Stage"
ditto -x -k "${packages[0]}" "$sandbox/音乐 & Stage"
clang++ -std=c++17 -fobjc-arc -framework Cocoa -framework QuartzCore tests/canvas_mac.mm -o "$sandbox/test-canvas"
cd -P "$sandbox/音乐 & Stage/${package%.zip}"
shasum -a 256 -c SHA256SUMS.txt
test ! -e Profile/LangPack
test ! -e Profile/reaper-kb.ini
if grep -qi '^[[:space:]]*langpack[[:space:]]*=' Profile.ini; then exit 1; fi
for f in Profile/ColorThemes/MarinePocketStage{,_Night}.ReaperThemeZip; do unzip -tq "$f"; done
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
hdiutil attach -readonly -nobrowse -mountpoint "$sandbox/vol" "$sandbox/reaper.dmg" <<< 'Y'
ditto "$sandbox/vol/REAPER.app" "$sandbox/REAPER.app"
hdiutil detach "$sandbox/vol"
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
./Start.command "$sandbox/REAPER.app" > "$sandbox/host.log" 2>&1 &
host=$!
stop_host() {
  local cmd
  cmd=$(ps -ww -p "$host" -o command= 2>/dev/null || true)
  if [[ "$cmd" == *"$sandbox/REAPER.app/Contents/MacOS/REAPER "*"$PWD/Profile/reaper.ini"* ]]; then
    kill -TERM "$host" 2>/dev/null || true
    for _ in {1..5}; do kill -0 "$host" 2>/dev/null || break; sleep 1; done
    if [[ "$(ps -ww -p "$host" -o command= 2>/dev/null || true)" == "$cmd" ]]; then
      kill -KILL "$host" 2>/dev/null || true
    fi
    wait "$host" || true
  fi
}
trap stop_host EXIT
for i in {1..90}; do
  if [[ -s Profile/probe.log ]]; then
    if grep -q '^FAIL ' Profile/probe.log; then break; fi
    if grep -Fxq 'PASS native REAPER / six tabs' Profile/probe.log; then
      cat Profile/probe.log
      kill -0 "$host"
      exit 0
    fi
  fi
  if ! kill -0 "$host" 2>/dev/null; then break; fi
  if [[ "$i" == 15 || "$i" == 40 || "$i" == 70 ]]; then
    echo "Waiting for REAPER UI ($i seconds)"
    ps -p "$host" -o stat=,etime=,%cpu=,rss=
    cat Profile/boot.log Profile/probe.log 2>/dev/null || true
    if sample "$host" 1 -file "$sandbox/startup.txt"; then
      # A fresh Intel Mac may ask for permission to install ReWire. Only
      # cancel a REAPER-labelled request while our own host waits on it.
      if [[ "$MARINE_PROBE_ARCH" == x86_64 && ! -f Profile/boot.log &&
            "$(ps -ww -p "$host" -o command=)" == *"$sandbox/REAPER.app/Contents/MacOS/REAPER "*"$PWD/Profile/reaper.ini"* ]] &&
         grep -q 'doRewireDeviceInstall' "$sandbox/startup.txt" &&
         grep -q 'AuthorizationCopyRights' "$sandbox/startup.txt"; then
        echo "Waiting for the optional Intel ReWire dialog"
        osascript <<'APPLESCRIPT' || echo "No accessible ReWire cancel button"
with timeout of 5 seconds
  tell application "System Events"
    repeat with agent in {"SecurityAgent", "LocalAuthenticationRemoteService", "authorizationhost"}
      if exists application process (contents of agent) then
        tell application process (contents of agent)
          repeat with dlg in windows
            set namedHost to false
            set cancelAction to missing value
            repeat with control in (entire contents of dlg)
              try
                if role of control is "AXStaticText" and value of control contains "REAPER" then set namedHost to true
                if role of control is "AXButton" and name of control is "Cancel" then set cancelAction to contents of control
              end try
            end repeat
            if namedHost and cancelAction is not missing value then
              click cancelAction
              return "Declined the optional REAPER installation"
            end if
          end repeat
        end tell
      end if
    end repeat
  end tell
end timeout
return "No matching REAPER authorization dialog"
APPLESCRIPT
      else
        awk '/^Call graph:/{n=32} n-->0 {print substr($0,1,156)}' "$sandbox/startup.txt"
      fi
    fi
  fi
  sleep 1
done
ls -1 Profile
cat Profile/boot.log Profile/probe.log 2>/dev/null || true
tail -n 12 "$sandbox/host.log"
exit 1
