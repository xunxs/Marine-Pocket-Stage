"""Verify the native backing colours below the two shipped TCP ramps."""
from configparser import ConfigParser
from io import BytesIO
import re
from zipfile import ZipFile

from PIL import Image

from check_piano import ROOT, contrast
from src.theme import midnight_theme as night


def check(dark, *, blue=False):
    folder = "MarinePocketStage_Blue" if blue else "MarinePocketStage" + ("_Night" if dark else "")
    palette = night.colors() if dark else night.light_colors()
    if blue:
        palette = dict(col_main_bg=(10, 21, 42), col_seltrack2=(48, 81, 124), col_seltrack=(71, 104, 145))
    with ZipFile(ROOT / "themes" / (folder + ".ReaperThemeZip")) as pack:
        raw = pack.read(folder + ".ReaperTheme")
        config = ConfigParser()
        config.read_string(raw.decode("utf-8-sig"))
        colors = config["color theme"]
        layout = pack.read(folder + "/rtconfig.txt").decode("utf-8-sig")
        match = re.search(r"(?m)^set tcp\.label\.color \[(\d+) (\d+) (\d+) ", layout)
        assert match
        ink = tuple(map(int, match.groups()))
        for key in ("col_main_bg", "col_seltrack2", "col_seltrack"):
            v = colors.getint(key)
            assert v == night.theme_color(key, palette[key]), (folder, key, v)
            assert (v < 0) == (key != "col_seltrack")
            assert (v & 0xffffff) == int.from_bytes(bytes(palette[key]), "little")
        if dark and not blue:
            assert f"col_seltrack2={colors['col_seltrack2']}".encode() in night.theme().splitlines()
        elif not dark:
            assert night.day_backgrounds(raw) == raw
            # Re-enable the two existing RGBs exactly once for legacy inputs.
            legacy = re.sub(rb"(?m)^(col_main_bg|col_seltrack2)=(-\d+)",
                            lambda m: m[1] + b"=" + str(int(m[2]) & 0xffffff).encode(), raw)
            assert legacy != raw and night.day_backgrounds(legacy) == raw
        for selected in (False, True):
            stop = palette["col_seltrack" if selected else "col_seltrack2"]
            name = "tcp_bgsel.png" if selected else "tcp_bg.png"
            im = Image.open(BytesIO(pack.read(folder + "/" + name)))
            assert im.size == (300, 94) and im.mode == "RGBA"
            assert im.getpixel((222, 14))[3] < im.getpixel((43, 14))[3]
            # Scan the name area, including the extended end on narrow strips.
            def ratio(x, y):
                rgba = im.getpixel((x, y))
                alpha = rgba[3] / 255
                bg = tuple(round(a * alpha + b * (1 - alpha)) for a, b in zip(rgba, stop))
                return contrast(ink, bg)
            low = min(ratio(x, y) for x in range(40, 248) for y in range(8, 22))
            assert low > 4.5, (folder, name, low)
            print(folder, name, stop, "minimum contrast", round(low, 2))


if __name__ == "__main__":
    check(False)
    check(True)
    check(True, blue=True)
