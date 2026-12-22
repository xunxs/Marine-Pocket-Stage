"""Build add-on installers for an existing REAPER profile from verified 4.1 art."""
import argparse
from pathlib import Path
from zipfile import ZipFile
from zlib import crc32

from build_macos import EXPECTED, WIN
from build_panel import ROOT, SCRIPT, build
from release_zip import ART, BASE, STARTUP, VERSION, archive, digest, mixer_files, MAC_CANVAS, WALLPAPERS, mac_canvas, windows_modules, WIN_DECK

NATIVE = VERSION + "Native_"


def installer(payload, platform):
    manifest = "\n".join(
        f'  {{"{key}", {len(data)}, 0x{crc32(data):08x}}},'
        for key, data in sorted(payload.items())
    )
    source = (ROOT / "src/native/Install.lua").read_text("utf8")
    hook = (ROOT / "src/launcher" / STARTUP).read_text("utf8").strip()
    return (source.replace("@PLATFORM@", platform)
            .replace("--@FILES@", manifest)
            .replace("--@START@", hook).encode())


def build_packages(windows_zip, out, platforms=("Win64", "macOS")):
    if digest(windows_zip.read_bytes()) != EXPECTED:
        raise ValueError("Use the published MARINE 4.1 Preview Windows standalone ZIP")
    deck = build().encode()
    with ZipFile(windows_zip) as z:
        # Never import INI, LangPack, keyboard shortcuts or the standalone startup file.
        files = {k[len(WIN)+1:]: z.read(k) for k in z.namelist()
                 if k.startswith(WIN + "/") and k[len(WIN)+1:].startswith(
                     (ART, "Profile/Data/track_icons/marine_", "Profile/Data/MARINE_", "Source/"))}
    files.update(mixer_files())
    files.update(windows_modules())
    files[BASE + SCRIPT] = deck
    for platform in platforms:
        payload = {}
        for key, data in files.items():
            if not key.startswith("Profile/"):
                continue
            if platform == "macOS" and key == "Profile/"+WIN_DECK:
                continue
            if platform == "macOS" and key.startswith(ART + "arrange/") and Path(key).name not in WALLPAPERS:
                continue
            payload[key[len("Profile/"):]] = data
        if platform == "macOS":
            payload[MAC_CANVAS] = mac_canvas()
        items = {"REAPER/" + key: data for key, data in payload.items()}
        items["Install.lua"] = installer(payload, platform)
        if platform == "Win64":
            items.update((k, v) for k, v in files.items() if k.startswith("Source/"))
        for name in ("native", "guide"):
            dest = "README.txt" if name == "native" else "Guide.txt"
            items[dest] = (ROOT / "docs" / (name + ".md")).read_text("utf8").encode("utf-8-sig")
        archive(items, NATIVE + platform, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("windows_zip", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "build")
    parser.add_argument("--platform", choices=("Win64", "macOS"), help="Build just one native installer")
    args = parser.parse_args()
    if args.platform:
        build_packages(args.windows_zip, args.out, (args.platform,))
    else:
        build_packages(args.windows_zip, args.out)
