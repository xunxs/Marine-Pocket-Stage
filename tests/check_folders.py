"""Validate parent-only WALTER controls and their three-frame image strips."""
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

from PIL import Image
from check_piano import ROOT, contrast
from src.theme import mixer


def check(folder, stem):
    with ZipFile(folder / (stem + ".ReaperThemeZip")) as archive:
        layout = archive.read(stem + "/rtconfig.txt").decode().splitlines()
        assert "set tcp.foldercomp folderstate>0 h<24 [0] [5 3 18 18 0 0 0 0] [0]" in layout
        assert "set tcp.recarm folderstate>0 w<72 [0] [26 4 20 20 0 0 0 0] ." in layout
        assert "set mcp.folder folderstate>0 [7 86 18 18 0 0 0 0] [0]" in layout
        assert "front tcp.foldercomp" in layout
        # REAPER reads this marker instead of mcp_fcomp_* when the user
        # hasn't enabled clickable folder icons in the mixer.
        path = stem + "/mcp_folder_on.png"
        assert archive.namelist().count(path) == 1
        badge = Image.open(BytesIO(archive.read(path)))
        assert badge.mode == "RGBA" and badge.size == (108, 36)
        assert badge.tobytes() == mixer.folder_badge(stem.endswith("_Night")).tobytes()
        tiles = [badge.crop((x, 0, x+36, 36)) for x in (0, 36, 72)]
        assert len({f.tobytes() for f in tiles}) == 1
        assert tiles[0].getbbox() == (2, 5, 34, 32)
        # The single wing has a high right shoulder and tapered left tips.
        wing = badge.getpixel((17, 20))
        face = badge.getpixel((29, 20))
        assert contrast(wing[:3], face[:3]) > 3
        assert badge.getpixel((25, 18)) == badge.getpixel((9, 24)) == wing
        assert badge.getpixel((9, 18)) == badge.getpixel((25, 24)) == face
        glyphs = set()
        for state in ("off", "small", "tiny"):
            filename = "_fcomp_" + state + ".png"
            raw = archive.read(stem + "/track" + filename)
            if state != "small":
                assert raw == archive.read(stem + "/mcp" + filename)
            strip = Image.open(BytesIO(raw)).convert("RGBA")
            assert strip.size == (54, 18)
            frames = [strip.crop((x, 0, x+18, 18)) for x in (0, 18, 36)]
            assert len({f.tobytes() for f in frames}) == 3
            for f in frames:
                assert f.getpixel((0, 0))[3] == 0
                bg = f.getpixel((2, 4))
                colors = f.crop((4, 4, 14, 14)).getcolors()
                assert max(contrast(bg[:3], p[:3]) for _, p in colors) > 4.5
            glyphs.add(frames[0].tobytes())
        assert len(glyphs) == 3
        print("PASS", stem, "folder layout, state strips and contrast")


if __name__ == "__main__":
    for name in ("MarinePocketStage", "MarinePocketStage_Night"):
        check(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "themes", name)
