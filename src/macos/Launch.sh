#!/bin/bash
# macOS ships bash 3.2. Use an isolated configuration beside these launchers.
set -eu
cd -P -- "$(dirname -- "$0")"
root=$PWD
profile="$root/Profile"
project="$root/Demo/MARINE_PocketStage_10Track_Template.rpp"
mode=$1
app=${2:-}
fail() { printf 'MARINE  ·  %s\n' "$1" >&2; exit 1; }
[[ -f "$profile/Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua" && -f "$profile/Scripts/__startup.lua" &&
   -f "$profile/ColorThemes/MarinePocketStage.ReaperThemeZip" &&
   -f "$profile/ColorThemes/MarinePocketStage_Night.ReaperThemeZip" && -f "$root/Profile.ini" &&
   -f "$project" && -f "$root/Demo/demo_123bpm.wav" ]] || fail '请先将整个 ZIP 完整解压。'
[[ -w "$profile" ]] || fail '请把解压后的文件夹放在有写入权限的位置。'
if [[ -z "$app" ]]; then
  for candidate in /Applications/REAPER.app "$HOME/Applications/REAPER.app"; do
    if [[ -d "$candidate" ]]; then app=$candidate; break; fi
  done
fi
if [[ -z "$app" ]]; then
  app=$(/usr/bin/osascript -e 'POSIX path of (choose application with prompt "请选择已安装的 REAPER" as alias)') || exit 1
fi
exe="$app/Contents/MacOS/REAPER"
[[ -x "$exe" ]] || fail '找不到 REAPER 可执行文件，请安装 REAPER 7 Universal。'
pidfile="$profile/Marine.pid"
if [[ -f "$pidfile" ]]; then
  previous=$(cat "$pidfile")
  if [[ "$previous" =~ ^[0-9]+$ ]]; then
    command_line=$(/bin/ps -ww -p "$previous" -o command= 2>/dev/null || true)
    if [[ "$command_line" == *"/Contents/MacOS/REAPER "*"$profile/reaper.ini"* ]]; then
      fail '此配置已打开，请切换到正在运行的 REAPER。'
    fi
  fi
fi
ini="$profile/reaper.ini"
if [[ ! -f "$ini" ]]; then
  tmp=$(mktemp "$profile/.marine.XXXXXX")
  while IFS= read -r line || [[ -n "$line" ]]; do
    case "$line" in
      *@PROFILE@*) printf '%s%s%s\n' "${line%%@PROFILE@*}" "$profile" "${line#*@PROFILE@}" ;;
      *) printf '%s\n' "$line" ;;
    esac
  done < "$root/Profile.ini" > "$tmp"
  mv -n "$tmp" "$ini"
fi
set -- -newinst -cfgfile "$ini"
if [[ "$mode" == demo ]]; then set -- "$@" "$project"; fi
printf '%s\n' "$$" > "$pidfile"
exec "$exe" "$@"
