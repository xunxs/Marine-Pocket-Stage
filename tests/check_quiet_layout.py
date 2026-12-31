"""Verify the optional layout in both generated archives or in themes/."""
from io import BytesIO
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from theme_art import has_blue

from PIL import Image

from check_piano import ROOT, contrast


def check(folder, suffix):
    night = bool(suffix)
    stem = "MarinePocketStage" + suffix
    with ZipFile(folder / (stem + ".ReaperThemeZip")) as archive:
        assert archive.testzip() is None
        paths = archive.namelist()
        assert len(paths) == len(set(paths))
        text = archive.read(stem + "/rtconfig.txt").decode()
        title = '"Quiet - 静海"'
        assert text.count(title) == 2
        section = text.split(f'Layout {title} "Quiet"\n')[1].split("EndLayout\n")[0]
        assert f'EndLayout\nGlobalLayout {title}' in text
        # A custom-only layout will not appear in the host's TCP list.
        native = [s.strip() for s in section.splitlines() if ".custom." not in s]
        assert native == ["set tcp.pan .", "set mcp.pan ."]
        assert all(f"set tcp.custom.{key} [0]" in section
                   for key in ("marineWings", "marineFocus", "nameMist"))
        assert 'Layout "TCP - 柔光原卡片" "Classic"' in text
        assert all(f'GlobalLayout "PAN {key} - ' in text for key in "ABC")

        def read(path):
            return Image.open(BytesIO(archive.read(stem + "/" + path))).convert("RGBA")

        ratios = []
        for area in ("tcp", "mcp"):
            for key in ("marineField", "marineFade", "marineDusk"):
                assert (f"set {area}.custom.{key} [0]" in section) == night
            ink = tuple(map(int, re.search(
                rf"(?m)^set {area}\.label\.color \[(\d+) (\d+) (\d+)", text).groups()))
            rims = []
            for suffix in ("", "sel"):
                name = f"{area}_bg{suffix}.png"
                image = read("Quiet/" + name)
                w, h = image.size
                assert image.size == read(name).size
                rims.append(image.getpixel((1, 10)))
                # Contrast is worst at a black or white native tint, as
                # every component of a flat blend is monotone.
                region = (38, 4, w-31, h-4) if area == "tcp" else (7, 4, w-6, 25)
                tint = image.crop(region).getcolors(2)
                assert tint and len(tint) == 1, (name, "line through a collapsed title")
                _, (r, g, b, a) = tint[0]
                assert 0 < a < 255
                for stop in (0, 255):
                    bg = tuple(round((v*a + stop*(255-a))/255) for v in (r, g, b))
                    ratios.append(contrast(ink, bg))
                stripe = (4, 14) if area == "tcp" else (w//2, h-8)
                assert image.getpixel(stripe)[3] == 0
            assert rims[0] != rims[1]
            for dpi in ("", "150/", "200/"):
                thumb = read(f"{dpi}Quiet/{area}_volthumb.png")
                assert thumb.size == read(f"{dpi}{area}_volthumb.png").size
                x, y = thumb.width//2, thumb.height//2
                assert contrast(thumb.getpixel((x, y)), thumb.getpixel((x//2, y//2))) >= 3
        assert min(ratios) >= 4.5
        assert all(not any(t in name for t in ("master", "mainbg", "meter", "pan_knob", "track_"))
                   for name in paths if "/Quiet/" in name)
        print(f"{stem} Quiet OK, lowest title contrast {min(ratios):.2f}")


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "themes"
    for dark in ("", "_Night"):
        check(folder, dark)
    if has_blue(folder):
        check(folder, "_Blue")
