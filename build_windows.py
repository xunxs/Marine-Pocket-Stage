"""Build the Windows stand-alone release and the upgrade from the clean 4.0 art."""
import argparse
from pathlib import Path
import zipfile

from build_panel import ROOT, SCRIPT, build
from release_zip import ART, BASE, DAY, NIGHT, STARTUP, VERSION, WALLPAPERS, archive, digest, packages, windows_action
from src.theme import midnight_theme

EXPECTED = "f1276e612df3bf01e4f383dcd0543dd6c1a81c889719604dda44c3012ee23aeb"


def contents(archive):
    if digest(archive.read_bytes()) != EXPECTED:
        raise ValueError("Use the original MARINE 4.0 Preview Windows standalone ZIP")
    with zipfile.ZipFile(archive) as z:
        files = {}
        for name in z.namelist():
            key = name.split("/", 1)[1]
            if key.startswith(("Demo/", "Profile/Data/", "Profile/LangPack/", ART)) or key in (
                    DAY, "Profile/reaper-extstate.ini"):
                files[key] = z.read(name)
    for name in ("Profile.ini", "Start.cmd", "Studio.cmd", STARTUP):
        files[name] = (ROOT/"src/launcher"/name).read_bytes()
    canvas = ROOT/"src/canvas"
    files.update(windows_action())
    for name in ("arrange_canvas.cpp", "deck_row.h", "ruler_sky.h"):
        files["Source/"+name] = (canvas/name).read_bytes()
    files[ART+"arrange/MarineCanvas.dll"] = (canvas/"MarineCanvas.dll").read_bytes()
    files[ART+"arrange/MidnightStage.png"] = (ROOT/"src/theme/assets/arrange/MidnightStage.png").read_bytes()
    files[ART+"ui/midnight.png"] = midnight_theme.bg()
    files[ART+"ui/midnight_full.png"] = midnight_theme.bg(False)
    files[NIGHT] = midnight_theme.create(files[DAY])
    files[DAY] = midnight_theme.day_shell(files[DAY])
    files[BASE+SCRIPT] = build().encode()
    for dest, doc in [("README.txt", "windows.md"), ("使用说明.txt", "guide.md")]:
        files[dest] = (ROOT/"docs"/doc).read_text("utf8").encode("utf-8-sig")
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("previous_zip", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT/"build")
    args = parser.parse_args()
    files = contents(args.previous_zip)
    packages(files, "Win64", args.out)
    art = {name: files[ART+"arrange/"+name] for name in WALLPAPERS}
    art["README.txt"] = (ROOT/"docs/wallpapers.md").read_text("utf8").encode("utf-8-sig")
    archive(art, VERSION+"Wallpapers", args.out)
