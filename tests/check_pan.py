"""Verify the native dial states, sprite alignment and fader sizes at each DPI."""
from io import BytesIO
import math
from pathlib import Path
import sys
from zipfile import ZipFile
from PIL import Image, ImageColor
from check_piano import contrast

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "theme"))
import pan_dial

EXPECTED = {"": 27, "150": 41, "200": 54}
FADER_SIZES = {
    "gen_panbg_horz.png": (32, 18), "gen_volbg_horz.png": (32, 18),
    "gen_volbg_vert.png": (22, 36), "mcp_pan_knob_large.png": (40, 40),
    "mcp_pan_knob_small.png": (27, 27), "mcp_volbg.png": (22, 36),
    "mcp_volthumb.png": (22, 24), "mcp_master_volthumb.png": (26, 28),
    "tcp_pan_knob_large.png": (40, 40), "tcp_pan_knob_small.png": (27, 27),
    "tcp_panbg.png": (32, 18), "tcp_volbg.png": (32, 18),
    "tcp_volthumb.png": (16, 18),
}


def check_frames(strip, style, night, size):
    assert strip.mode == "RGBA" and strip.size == (size, 201 * size)
    shell = pan_dial.shell(style, night).resize((size, size), Image.Resampling.BOX)
    for pos in (-100, -50, -1, 0, 1, 50, 100):
        state = (style, night, size, pos)
        y0 = (100 + pos) * size
        frame = strip.crop((0, y0, size, y0 + size))
        assert frame.tobytes() == pan_dial.frame(pos, style, night, size).tobytes(), state

        # REAPER indexes the strip from hard left to hard right over 270°.
        angle = math.radians(pos * 1.35)
        heart = style == "C" and pos == 0
        radius = (11.95 if heart else 6) * size / 27
        x = int(size / 2 + radius * math.sin(angle))
        y = int(size / 2 - radius * math.cos(angle))
        r, g, b, a = frame.getpixel((x, y))
        assert a == 255, state
        if pos < 0:
            assert b > g > r, state
        elif pos > 0:
            assert r > b > g, state
        else:
            assert r > g > b, state
        if pos:
            assert contrast((r, g, b), shell.getpixel((x, y))) >= 3, state

        if heart:
            ink = ImageColor.getrgb(pan_dial.BERRY)
            xs, ys = zip(*((x, y) for x in range(size) for y in range(size)
                           if frame.getpixel((x, y))[:3] == ink))
            assert (max(xs) - min(xs) + 1, max(ys) - min(ys) + 1) == (
                round(7 * size / 27), round(6 * size / 27)), state
            for axis in (xs, ys):
                assert abs(min(axis) + max(axis) + 1 - size) <= 1, state


def check_theme(night):
    stem = "MarinePocketStage" + ("_Night" if night else "")
    with ZipFile(ROOT / "themes" / (stem + ".ReaperThemeZip")) as z:
        names = set(z.namelist())
        config = z.read(stem + "/rtconfig.txt").decode("utf8")
        for line in ("misc_dpi_translate 50 100", "misc_dpi_translate 134 150",
                     "misc_dpi_translate 174 200"):
            assert line in config, (stem, line)
        for folder, size in EXPECTED.items():
            for style, sub in (("C", ""), ("A", "PanA/"), ("B", "PanB/")):
                for panel in ("tcp", "mcp"):
                    path = f"{stem}/{folder + '/' if folder else ''}{sub}{panel}_pan_knob_stack.png"
                    assert path in names, path
                    image = Image.open(BytesIO(z.read(path)))
                    assert image.size == (size, 201 * size), (path, image.size)
                    check_frames(image, style, night, size)
            # A nontransparent fallback adds the stock knob behind the arc.
            for panel in ("tcp", "mcp"):
                for suffix in ("large", "small"):
                    path = f"{stem}/{folder + '/' if folder else ''}{panel}_pan_knob_{suffix}.png"
                    assert Image.open(BytesIO(z.read(path))).getchannel("A").getbbox() is None, path
        assert len([n for n in names if "pan_knob_stack" in n]) == 18
        for dpi, scale in ((150, 1.5), (200, 2.0)):
            for name, (w, h) in FADER_SIZES.items():
                path = f"{stem}/{dpi}/{name}"
                assert path in names, path
                assert Image.open(BytesIO(z.read(path))).size == (round(w * scale), round(h * scale))
    print(stem, "PASS: 100/150/200% pan stacks")


if __name__ == "__main__":
    for dark in (False, True):
        check_theme(dark)
