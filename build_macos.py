"""Build the portable Mac ZIP from checked release art and the current Lua source."""
import argparse
from pathlib import Path
import zipfile

from build_panel import ROOT, SCRIPT, build
from release_zip import BASE, NIGHT, digest, packages

WIN = "MARINE_4.1_Preview_Standalone_Win64"
EXPECTED = "c2a703e2ded5f9beacbced32e94c583a57e1666491e2db8ab3c7f0e3dc51ef7c"
LAUNCH = ROOT / "src" / "macos"


def contents(archive):
    if digest(archive.read_bytes()) != EXPECTED:
        raise ValueError("Please supply the unmodified 4.1 preview Windows release")
    entries = {}
    with zipfile.ZipFile(archive) as source:
        for name in source.namelist():
            folder, _, rel = name.partition("/")
            if folder != WIN:
                raise ValueError(name)
            if rel == BASE+"assets/arrange/MidnightStage.png":
                entries[rel] = source.read(name)
            elif rel.startswith(("Demo/", "Profile/ColorThemes/", "Profile/LangPack/",
                               "Profile/Data/", BASE+"assets/")) and not rel.startswith(BASE+"assets/arrange/"):
                entries[rel] = source.read(name)
    if len([p for p in entries if p.startswith(BASE+"assets/")]) != 39 or NIGHT not in entries:
        raise ValueError("Missing deck art")
    # The published Windows ZIP predates the shared night-theme update.
    entries[NIGHT] = (ROOT / "themes" / Path(NIGHT).name).read_bytes()
    entries[BASE+SCRIPT] = build().encode()
    entries["Profile/Scripts/__startup.lua"] = (ROOT/"src/launcher/Profile/Scripts/__startup.lua").read_bytes()
    for name in ("Profile.ini", "Start.command", "Studio.command", "Launch.sh", "reaper-extstate.ini"):
        target = ("Profile/" if name == "reaper-extstate.ini" else "") + name
        entries[target] = (LAUNCH/name).read_text("utf-8").encode()
    entries["README.txt"] = (ROOT/"docs/macos.md").read_bytes()
    guide = (ROOT/"docs/guide.md").read_text("utf-8")
    guide = guide.replace("四个像素", "四个逻辑点").replace("屏幕像素", "逻辑点")
    guide = guide.replace("系统字体小字号", "苹方小字号")
    entries["Guide.txt"] = ("请先阅读 README.txt。Mac 版辅助点按对应右键。\n\n" +
        "\n".join(line for line in guide.splitlines() if not line.startswith("独立版请先"))+"\n").encode()
    return entries


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("windows_zip", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT/"build")
    args = parser.parse_args()
    packages(contents(args.windows_zip), "macOS", args.out)
