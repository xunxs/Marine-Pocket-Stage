"""Write only explicitly selected files, with a checksum manifest and Mac launch modes."""
from hashlib import sha256
from pathlib import PurePosixPath
import stat
import zipfile

from build_panel import ROOT, SCRIPT
from build_guide import guide_html, plain_text

BASE = "Profile/Scripts/MarineVSTAGE/"
DAY = "Profile/ColorThemes/MarinePocketStage.ReaperThemeZip"
NIGHT = DAY.replace(".ReaperThemeZip", "_Night.ReaperThemeZip")
STARTUP = "Profile/Scripts/__startup.lua"
ART = BASE + "assets/"
VERSION = "MARINE_4.9.2_Preview_"
WIN_DECK = "UserPlugins/reaper_marine_deck.dll"
MAC_CANVAS = "UserPlugins/reaper_marine_canvas.dylib"
WALLPAPERS = ("wings.jpg", "stage.jpg", "sing.jpg", "wink.png", "MidnightStage.png")

# Check each platform (and each universal slice) independently. Older 4.9
# binaries export Audition but omit sync, or declare rateX100000 as a double.
DECK_API = tuple(b"API_MarineDeck_" + name + b"\0" for name in (
    b"Audition", b"AuditionEx", b"AuditionInfo", b"Compare", b"CompareLevel",
    b"CompareTrim", b"CompareAlign", b"Scope", b"ScopeView",
)) + (b"int\0const char*,int,int,int,int,int,int\0file,db,ms,automatic,rateX100000,preserve,loop\0",)


def windows_modules():
    # Native and portable builds must ship the same renderer, even when
    # their artwork comes from different historical releases.
    canvas = ROOT / "src/canvas"
    binary = (canvas/"reaper_marine_deck.dll").read_bytes()
    if (not binary.startswith(b"MZ") or b"MARINEPOCKETSTAGE" not in binary
            or any(name not in binary for name in DECK_API + (b"API_MarineDeck_Wheel\0",))):
        raise ValueError("Rebuild the Win64 Pocket Stage action with synchronized audition, IN MIX and ScopeView")
    renderer = (canvas/"MarineCanvas.dll").read_bytes()
    if not renderer.startswith(b"MZ") or any(name not in renderer for name in
            (b"DropPaint", b"PianoPlay\0", b"PianoStop\0")):
        raise ValueError("Rebuild the Win64 canvas with drop preview and MIDI playhead support")
    return {"Profile/"+WIN_DECK: binary,
            ART+"arrange/MarineCanvas.dll": renderer,
            **{"Source/"+name: (canvas/name).read_bytes()
               for name in ("deck_action.cpp","deck_action.h","deck_preview.h","deck_compare.h","Build.ps1",
                            "preview_guard.h","preview_source_api.h","deck_scope.h","scope_signal.h","scope_analysis.h",
                            "scope_screen.h","scope_surface.h","scope_font.h","wheel_motion.h","deck_wheel.h",
                            "arrange_canvas.cpp","deck_row.h","ruler_sky.h","drop_overlay.h","piano_cursor.h")}}


def mac_canvas():
    binary = (ROOT / "build" / "reaper_marine_canvas.dylib").read_bytes()
    if not binary.startswith(bytes.fromhex("cafebabe00000002")):
        raise ValueError("Build the Universal Mac canvas with src/macos/build_canvas.sh")
    cpus = {int.from_bytes(binary[i:i+4], "big") for i in (8, 28)}
    if cpus != {0x01000007, 0x0100000c}:
        raise ValueError("Both Intel and arm64 are required")
    for header in (8, 28):
        offset = int.from_bytes(binary[header+8:header+12], "big")
        size = int.from_bytes(binary[header+12:header+16], "big")
        arch = binary[offset:offset+size]
        if any(name not in arch for name in DECK_API + (b"API_MarineCanvas_Drop",)):
            raise ValueError("Rebuild the Mac canvas with synchronized audition, IN MIX and ScopeView for both architectures")
    return binary


def mixer_files():
    # Mac and Native builders use the verified 4.1 art, except the new skins
    # and both baked night faces. Keep these builds free of Pillow dependencies.
    keys = (DAY, NIGHT, ART+"ui/midnight.png", ART+"ui/midnight_full.png")
    return {k: (ROOT/"themes"/PurePosixPath(k).name).read_bytes() for k in keys}


def digest(data):
    return sha256(data).hexdigest()


def archive(files, name, out, *, include_guide=True):
    # Reject user settings before opening the destination archive.
    for key, data in files.items():
        path = PurePosixPath(key.lower())
        if ("langpack" in path.parts or path.suffix in (".reaperlangpack", ".reaperkeymap")
                or path.name == "reaper-kb.ini"):
            raise ValueError(key)
        if path.suffix == ".ini" and any(
                line.partition("=")[0].strip().lower() == "langpack"
                for line in data.decode("utf-8-sig").splitlines()):
            raise ValueError(f"Remove the language override in {key}")
    if include_guide and name.endswith(("_Win64", "_macOS")):
        files = dict(files)
        files["Guide.html"] = guide_html()
        for key in ("使用说明.txt", "Guide.txt"):
            if key in files:
                files[key] = plain_text(files[key])
    out.mkdir(parents=True, exist_ok=True)
    dest = out / (name + ".zip")
    items = dict(files)
    items["SHA256SUMS.txt"] = "".join(
        digest(data) + "  " + key + "\n" for key, data in sorted(files.items())).encode()
    with zipfile.ZipFile(dest, "w") as z:
        for key, data in sorted(items.items()):
            p = PurePosixPath(key)
            if (p.is_absolute() or ".." in p.parts or "\\" in key or ":" in key or
                    p.name.lower() in ("reaper.ini", "running.txt", "reaperpath.txt", "marine.pid") or
                    key.lower().endswith((".exe", ".log", ".rpp-bak", ".reapeaks"))):
                raise ValueError(key)
            if key.lower().endswith(".dylib") and not (name.endswith("_macOS") and
                    key in ("Profile/"+MAC_CANVAS, "REAPER/"+MAC_CANVAS)):
                raise ValueError(key)
            if name.endswith("_macOS") and key.lower().endswith((".dll", ".cmd", ".ps1")):
                raise ValueError(key)
            info = zipfile.ZipInfo(name + "/" + key, (2026, 12, 21, 0, 0, 0))
            info.create_system = 3
            mode = 0o755 if key.endswith((".command", ".sh", ".dylib")) else 0o644
            info.external_attr = (stat.S_IFREG | mode) << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(dest) as z:
        if z.testzip() or any(z.read(name+"/"+k) != v for k, v in items.items()):
            raise ValueError("ZIP verification failed")
    checksum = digest(dest.read_bytes())
    dest.with_suffix(".sha256").write_bytes(f"{checksum}  {dest.name}\n".encode())
    print(dest.name, len(items), dest.stat().st_size, checksum)


def packages(files, osname, out):
    # Upgrade existing portable profiles without replacing their INI, project or launchers.
    archive(files, VERSION+"Standalone_"+osname, out)
    keys = [DAY, NIGHT, STARTUP, BASE + SCRIPT,
            ART + "ui/midnight.png", ART + "ui/midnight_full.png"]
    keys.extend(ART + "arrange/" + name for name in WALLPAPERS)
    if osname == "Win64":
        keys.append(ART + "arrange/MarineCanvas.dll")
        keys.append("Profile/" + WIN_DECK)
        keys.extend(k for k in files if k.startswith("Source/"))
    elif osname == "macOS":
        keys.append("Profile/" + MAC_CANVAS)
    else:
        raise ValueError(osname)
    patch = {k: files[k] for k in keys}
    patch["README.txt"] = (ROOT/"docs/upgrade.md").read_text("utf-8").encode("utf-8-sig")
    archive(patch, VERSION+"Update_"+osname, out)
