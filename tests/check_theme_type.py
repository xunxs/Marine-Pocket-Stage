"""Check B2 title fonts in the generated day/night archives or a supplied folder."""
from configparser import ConfigParser
from pathlib import Path
import struct
import sys
from zipfile import ZipFile

from theme_art import has_blue


def check(folder, stem):
    with ZipFile(folder / (stem + ".ReaperThemeZip")) as archive:
        theme = ConfigParser(interpolation=None)
        theme.read_string(archive.read(stem + ".ReaperTheme").decode("utf-8-sig"))
        layout = archive.read(stem + "/rtconfig.txt").decode().splitlines()
        assert not any(p.lower().endswith((".ttf", ".ttc", ".otf", ".otc")) for p in archive.namelist())

    settings = theme["REAPER"]
    assert settings["ui_img"] == settings["ui_img_path"] == stem
    faces = (("Segoe UI", 400), ("Segoe UI Semibold", 600),
             ("PingFangSC-Regular", 400), ("PingFangSC-Semibold", 600))
    for index, (face, weight) in enumerate(faces):
        key = f"user_font{index}"
        assert key in settings, (stem, key)
        data = bytes.fromhex(settings[key])
        assert len(data) == 61 and sum(data[:60]) % 256 == data[60], (stem, key)
        assert struct.unpack_from("<5i", data) == (-11, 0, 0, 0, weight), (stem, key)
        assert data[20:28] == bytes((0, 0, 0, 1, 3, 2, 1, 34)), (stem, key)
        assert data[28:60] == face.encode().ljust(32, b"\0"), (stem, key)

    # WALTER numbers slots from 1. The Classic layout inherits the base titles.
    lines = [line.strip() for line in layout]
    classic = lines.index('Layout "TCP - 柔光原卡片" "Classic"')
    assert [s for s in lines if s.startswith("want_os_type ")] == ["want_os_type 1"]
    fonts = [s for s in lines if s.startswith("set ") and ".label.font " in s]
    assert fonts == [
        "set tcp.label.font os_type==1 [3] os_type==3 [3] [1]",
        "set mcp.label.font os_type==1 [4] os_type==3 [4] [2]",
        "set master.mcp.label.font os_type==1 [4] os_type==3 [4] [2]",
    ], (stem, fonts)
    assert lines.index("want_os_type 1") < lines.index(fonts[0]) < lines.index(fonts[-1]) < classic
    master = 2 if stem.endswith(("_Night", "_Blue")) else 6
    for panel, margin in (("tcp", "[4 0 2 0]"), ("mcp", "[2 0 2 0 0.5]"),
                          ("master.mcp", f"[{master} 0 {master} 0 0.5]")):
        prefix = f"set {panel}.label.margin "
        rules = [s for s in lines if s.startswith(prefix)]
        assert rules == [prefix + margin] and lines.index(rules[0]) < classic, (stem, rules)
    print("PASS", stem, "B2 title fonts, OS selection, margins and Classic inheritance")


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "build/theme"
    for name in ("MarinePocketStage", "MarinePocketStage_Night"):
        check(folder, name)
    if has_blue(folder):
        check(folder, "MarinePocketStage_Blue")
