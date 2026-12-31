"""Write only explicitly selected files, with a checksum manifest and Mac launch modes."""
from hashlib import sha256
from pathlib import Path, PurePosixPath
import stat
import zipfile

from build_panel import ROOT, SCRIPT
from build_guide import guide_html, plain_text
from release_versions import STAGE_VERSION

BASE = "Profile/Scripts/MarineVSTAGE/"
DAY = "Profile/ColorThemes/MarinePocketStage.ReaperThemeZip"
NIGHT = DAY.replace(".ReaperThemeZip", "_Night.ReaperThemeZip")
BLUE = DAY.replace(".ReaperThemeZip", "_Blue.ReaperThemeZip")
STARTUP = "Profile/Scripts/__startup.lua"
ART = BASE + "assets/"
VERSION = f"MARINE_{STAGE_VERSION}_"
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
    # Use the exact tested skins, including all high-DPI layouts.
    keys = (DAY, NIGHT, BLUE, ART+"ui/midnight.png", ART+"ui/midnight_full.png",
            ART+"ui/blue.png", ART+"ui/blue_full.png")
    return {k: (ROOT/"themes"/PurePosixPath(k).name).read_bytes() for k in keys}


def digest(data):
    return sha256(data).hexdigest()


def checksums(files):
    return "".join(digest(data) + "  " + key + "\n" for key, data in sorted(files.items())).encode()


def write_new(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def check_names(names):
    seen = set()
    for key in names:
        if (key.casefold() in seen or "\\" in key or ":" in key
                or any(not part or part.endswith((".", " ")) for part in key.split("/"))):
            raise ValueError(f"Duplicate or unsafe path: {key}")
        seen.add(key.casefold())


def read_package(path):
    """Read an exact package root and its complete, ordered checksum table."""
    with zipfile.ZipFile(path) as z:
        members = z.infolist()
        check_names(z.namelist())
        files = {}
        for item in members:
            root, _, key = item.filename.partition("/")
            mode = 0o755 if key.endswith((".command", ".sh", ".dylib")) else 0o644
            if root != path.stem or not key or item.external_attr >> 16 != stat.S_IFREG | mode:
                raise ValueError(f"Unexpected ZIP member or mode: {item.filename}")
            files[key] = z.read(item)
    if files.pop("SHA256SUMS.txt", None) != checksums(files):
        raise ValueError(f"Incomplete or incorrect SHA256SUMS.txt in {path.name}")
    return files


def compare(label, expected, actual):
    errors = []
    for key in sorted(expected.keys() | actual.keys()):
        if key not in expected:
            errors.append("extra " + key)
        elif key not in actual:
            errors.append("missing " + key)
        elif actual[key] != expected[key]:
            errors.append("changed " + key)
    if errors:
        raise ValueError(f"{label}: " + ", ".join(errors))


def archive(files, name, out, *, include_guide=True):
    # Never accept session data, projects or audio in a release.
    for key, data in files.items():
        path = PurePosixPath(key.lower())
        if (path.name in {"client.json", "client.toml", "session.txt", "binding.lock"}
                or ".venv" in path.parts or "demo" in path.parts
                or path.suffix in (".rpp", ".mid", ".wav", ".ogg", ".flac", ".mp3")
                or "langpack" in path.parts or path.suffix in (".reaperlangpack", ".reaperkeymap")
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
    if dest.with_suffix(".sha256").exists():
        raise FileExistsError(dest.with_suffix(".sha256"))
    check_names([*files, "SHA256SUMS.txt"])
    items = dict(files)
    items["SHA256SUMS.txt"] = checksums(files)
    with zipfile.ZipFile(dest, "x") as z:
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
    compare(name, files, read_package(dest))
    checksum = digest(dest.read_bytes())
    write_new(dest.with_suffix(".sha256"), f"{checksum}  {dest.name}\n".encode())
    print(dest.name, len(items), dest.stat().st_size, checksum)
    return files  # Exact verified payload, including the generated guide, without the manifest.


def check_copy(package, trusted_sha256, folder, *, profile=False, mcp_only=False):
    """An installed profile has user files and a consent-dependent, merged startup hook."""
    if digest(package.read_bytes()) != trusted_sha256.lower():
        raise ValueError(f"Reference ZIP differs from trusted SHA-256: {package.name}")
    files = read_package(package)
    if mcp_only and not (profile and package.stem.endswith("_AddOn_Win64")):
        raise ValueError("--mcp-only requires an AddOn profile")
    folder = folder.resolve(strict=True)
    if profile:
        excluded = {STARTUP, "Profile/reaper-extstate.ini"}
        if mcp_only:
            excluded.add(BASE + SCRIPT)
        files = {k.removeprefix("Profile/"): v for k, v in files.items()
                 if k.startswith("Profile/") and k not in excluded}
        paths = [folder / k for k in files]
    else:
        files["SHA256SUMS.txt"] = checksums(files)
        paths = folder.rglob("*")
    actual = {}
    for path in paths:
        if path.resolve() != path:
            raise ValueError(f"Linked path: {path.relative_to(folder)}")
        if path.is_file():
            actual[path.relative_to(folder).as_posix()] = path.read_bytes()
    compare(package.stem, files, actual)
    print("PASS", package.stem, len(files), "managed files" if profile else "extracted files")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Check a copy offline against a trusted package.")
    parser.add_argument("zip", type=Path)
    parser.add_argument("--sha256", required=True, help="Expected ZIP digest from a trusted build")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--profile", type=Path, help="Resource directory, managed files only")
    target.add_argument("--extracted", type=Path, help="Entire extracted ZIP root before launch")
    parser.add_argument("--mcp-only", action="store_true", help="AddOn installed without Pocket Stage")
    args = parser.parse_args()
    try:
        check_copy(args.zip, args.sha256, args.profile or args.extracted,
                   profile=bool(args.profile), mcp_only=args.mcp_only)
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        parser.error(str(error))
