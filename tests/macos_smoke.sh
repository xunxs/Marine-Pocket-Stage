#!/bin/bash
# Run only on a disposable hosted Mac. All files live under RUNNER_TEMP.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == macOS && -d "$RUNNER_TEMP" ]]
probe="$PWD/tests/macos_probe.lua"
sandbox=$(mktemp -d "$RUNNER_TEMP/Marine.XXXXXX")
mkdir -p "$sandbox/音乐 & Stage"
ditto -x -k build/MARINE_4.0_Preview_Standalone_macOS.zip "$sandbox/音乐 & Stage"
cd "$sandbox/音乐 & Stage/MARINE_4.0_Preview_Standalone_macOS"
shasum -a 256 -c SHA256SUMS.txt
for f in Start.command Studio.command Launch.sh; do test -x "$f"; bash -n "$f"; done
# Validate argument boundaries and fresh/reused configs with a harmless stand-in.
fake="$sandbox/Test App.app"
mkdir -p "$fake/Contents/MacOS"
printf '%s\n' '#!/bin/bash' 'printf "%s\n" "$@"' > "$fake/Contents/MacOS/REAPER"
chmod 755 "$fake/Contents/MacOS/REAPER"
./Start.command "$fake" > "$sandbox/args"
printf '%s\n' -newinst -cfgfile "$PWD/Profile/reaper.ini" "$PWD/Demo/MARINE_PocketStage_10Track_Template.rpp" | diff - "$sandbox/args"
grep -Fx "lastthemefn5=$PWD/Profile/ColorThemes/MarinePocketStage.ReaperThemeZip" Profile/reaper.ini
shasum Profile/reaper.ini > "$sandbox/initial"
./Studio.command "$fake" > "$sandbox/args"
printf '%s\n' -newinst -cfgfile "$PWD/Profile/reaper.ini" | diff - "$sandbox/args"
shasum -c "$sandbox/initial"
echo 'PASS both launchers / isolated profile'
if [[ "${TEST_REAPER:-false}" != true ]]; then exit 0; fi
curl -fsSL --retry 3 -o "$sandbox/reaper.dmg" https://www.reaper.fm/files/7.x/reaper786_universal.dmg
echo "259f140eccd919b57d1faf5b2851a35ca077dd9993ca7cc5eb28d6d57b777866  $sandbox/reaper.dmg" | shasum -a 256 -c -
hdiutil attach -readonly -nobrowse -mountpoint "$sandbox/vol" "$sandbox/reaper.dmg" <<< 'Y'
ditto "$sandbox/vol/REAPER.app" "$sandbox/REAPER.app"
hdiutil detach "$sandbox/vol"
# The probe runs only in this test copy, after the deck has displayed a frame.
python3 - "$probe" <<'PY'
from pathlib import Path
import sys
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
for i in {1..90}; do
  if [[ -f Profile/probe.log ]] && grep -q '^PASS' Profile/probe.log; then
    cat Profile/probe.log
    exit 0
  fi
  if ! kill -0 "$host" 2>/dev/null; then break; fi
  if [[ "$i" == 15 || "$i" == 33 || "$i" == 55 || "$i" == 78 ]]; then
    echo "Waiting for REAPER UI ($i seconds)"
    ps -p "$host" -o stat=,etime=,%cpu=,rss=
    ls -1 Profile
    cat Profile/boot.log Profile/probe.log 2>/dev/null || true
    # A fresh Intel VM may ask to install ReWire even with mixer support off.
    # Only in this disposable test desktop, decline that optional install.
    if sample "$host" 1 -file "$sandbox/startup.txt" ; then
      if [[ ! -f Profile/boot.log && "$(uname -m)" == x86_64 ]] &&
         grep -q 'doRewireDeviceInstall' "$sandbox/startup.txt" &&
         grep -q 'AuthorizationCopyRights' "$sandbox/startup.txt"; then
        echo 'Declining optional ReWire installation on the Intel test desktop.'
        # Never press Return or grant rights. Recheck the targeted wait before
        # each retry. Some runners activate the authentication dialog late.
        # Select only an explicitly labelled Cancel control in the OS dialog.
        # Never modify system settings or interact with password fields.
        osascript <<'APPLESCRIPT' || echo 'Cancel unavailable on this test desktop.'
with timeout of 8 seconds
  tell application "System Events"
    set activeName to name of first application process whose frontmost is true
    log ("Active app on test Mac: " & activeName)
    repeat with procName in {"SecurityAgent", "CoreServicesUIAgent", "authorizationhost", "LocalAuthenticationRemoteService", "Authentication Dialog", "SecurityAgentHelper"}
      if exists process (contents of procName) then
        tell process (contents of procName)
          repeat with dlg in windows
            repeat with elem in (entire contents of dlg)
              if role of elem is "AXButton" and name of elem is "Cancel" then
                perform action "AXPress" of elem
                return "Cancelled optional setup"
              end if
            end repeat
          end repeat
        end tell
      end if
    end repeat
    key code 53
  end tell
end timeout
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
