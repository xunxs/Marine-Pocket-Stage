"""Build the portable Mac ZIP from checked release art and the current Lua source."""
import argparse
from hashlib import sha256
from pathlib import Path
import stat
import zipfile

from build_panel import ROOT, SCRIPT, build

WIN = "MARINE_4.0_Preview_Standalone_Win64"
EXPECTED = "f1276e612df3bf01e4f383dcd0543dd6c1a81c889719604dda44c3012ee23aeb"
MAC = "MARINE_4.0_Preview_Standalone_macOS"
BASE = "Profile/Scripts/MarineVSTAGE/"
LAUNCH = ROOT / "src" / "macos"


def digest(data):
    return sha256(data).hexdigest()


def contents(archive):
    if digest(archive.read_bytes()) != EXPECTED:
        raise ValueError("Please supply the unmodified 4.0 preview Windows release")
    entries = {}
    with zipfile.ZipFile(archive) as source:
        for name in source.namelist():
            folder, _, rel = name.partition("/")
            if folder != WIN:
                raise ValueError(name)
            if rel.startswith(("Demo/", "Profile/ColorThemes/", "Profile/LangPack/",
                               "Profile/Data/", BASE+"assets/")) and not rel.startswith(BASE+"assets/arrange/"):
                entries[rel] = source.read(name)
    if len([p for p in entries if p.startswith(BASE+"assets/")]) != 36:
        raise ValueError("Missing deck art")
    entries[BASE+SCRIPT] = build().encode()
    entries["Profile/Scripts/__startup.lua"] = (ROOT/"src/launcher/Profile/Scripts/__startup.lua").read_bytes()
    for name in ("Profile.ini", "Start.command", "Studio.command", "Launch.sh", "reaper-extstate.ini"):
        target = ("Profile/" if name == "reaper-extstate.ini" else "") + name
        entries[target] = (LAUNCH/name).read_text("utf-8").encode()
    entries["README.txt"] = (ROOT/"docs/macos.md").read_bytes()
    guide = (ROOT/"docs/guide.md").read_text("utf-8")
    guide = guide[:guide.index("## 从 3.1.3 升级或回退")]
    guide = guide.replace("四个像素", "四个逻辑点").replace("屏幕像素", "逻辑点")
    guide = guide.replace("系统字体小字号", "苹方小字号")
    entries["Guide.txt"] = ("请先阅读 README.txt。Mac 版辅助点按对应右键。\n\n" +
        "\n".join(line for line in guide.splitlines() if not line.startswith("独立版请先"))+"\n").encode()
    entries["SHA256SUMS.txt"] = "".join(digest(d)+"  "+k+"\n" for k,d in sorted(entries.items())).encode()
    return entries


def package(archive, out):
    files = contents(archive)
    out.mkdir(exist_ok=True, parents=True)
    dest = out/(MAC+".zip")
    with zipfile.ZipFile(dest, "w") as z:
        for name, data in sorted(files.items()):
            if name.endswith((".exe", ".cmd", ".ps1", ".dll", ".dylib", ".rpp-bak", "/reaper.ini")):
                raise ValueError(name)
            info = zipfile.ZipInfo(MAC+"/"+name, (2026,12,21,0,0,0))
            info.create_system = 3
            mode = 0o755 if name.endswith((".command", ".sh")) else 0o644
            info.external_attr = (stat.S_IFREG | mode) << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(dest) as z:
        if z.testzip() or any(z.read(MAC+"/"+key) != val for key,val in files.items()):
            raise ValueError("ZIP verification failed")
    checksum = digest(dest.read_bytes())
    dest.with_suffix(".sha256").write_bytes(f"{checksum}  {dest.name}\n".encode())
    print(dest.name, len(files), dest.stat().st_size, checksum)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("windows_zip", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT/"build")
    args = parser.parse_args()
    package(args.windows_zip, args.out)
