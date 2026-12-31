"""Check the shipped MIDI table, contrast and timing hierarchy without REAPER."""
from configparser import ConfigParser
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from theme_art import BLUE, accents, check_art, has_blue
import sys

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.theme import piano


def luminance(rgb):
    def linear(v):
        v /= 255
        return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4
    return sum(w * linear(v) for w, v in zip((.2126, .7152, .0722), rgb))


def contrast(a, b):
    lo, hi = sorted((luminance(a), luminance(b)))
    return (hi + .05) / (lo + .05)


def check(folder, night, *, blue=False):
    stem = BLUE if blue else "MarinePocketStage" + ("_Night" if night else "")
    raw = (folder / (stem + ".ReaperThemeZip")).read_bytes()
    with ZipFile(BytesIO(raw)) as z:
        assert z.testzip() is None
        accent = accents(z, stem)
        assert len(set(z.namelist())) == len(z.namelist())
        cfg = ConfigParser(interpolation=None)
        cfg.read_string(z.read(stem + ".ReaperTheme").decode())
        colors = cfg["color theme"]
        assert cfg["REAPER"]["ui_img"] == stem
        for filename, expected in piano.assets(night):
            with Image.open(BytesIO(z.read(stem + "/" + filename))) as image:
                check_art(image, expected, accent, filename)
        lut = Image.open(BytesIO(z.read(stem + "/midi_note_colormap.png")))
        assert lut.size == (157, 130) and lut.mode == "RGB"

    def rgb(key):
        return tuple(int(colors[key]).to_bytes(3, "little"))

    def overlay(key, mode, base):
        opacity = (int(colors[mode]) - 0x20000) / 65536
        assert 0 < opacity <= 1
        return piano.mix(base, rgb(key), opacity)

    assert contrast(rgb("midi_rulerfg"), rgb("midi_rulerbg")) > 6
    cursor = rgb("playcursor_color")
    assert int(colors["playcursor_drawmode"]) == 0x30000
    assert cursor != rgb("midi_editcurs")
    for background in ("midi_trackbg1","midi_trackbg2","midi_rulerbg"):
        assert contrast(cursor, rgb(background)) > 3.5
    for module in ("piano_cursor.h", "arrange_canvas.cpp"):
        assert "0x"+bytes(cursor).hex() in (ROOT/"src/canvas"/module).read_text("utf8")
    assert contrast(rgb("midi_pkey1"), rgb("midi_pkey2")) > 6
    floors = []
    for key in ("midi_trackbg1", "midi_trackbg2", "midi_rulerbg"):
        row = rgb(key)
        for base in (row, overlay("midi_selbg", "midi_selbg_drawmode", row)):
            # REAPER numbers grid colours by role, not in visual order.
            fine, beat, bar = (contrast(base, overlay("midi_grid"+i, "midi_griddm"+i, base))
                               for i in ("1", "3", "2"))
            assert 1.15 < fine < beat < bar and bar > 2.3, (key, fine, beat, bar)
            for y in (32, 97):
                floors.append(min(contrast(base, lut.getpixel((x, y))) for x in range(157) if x != 140))
    assert min(floors) >= 3.0, floors
    for x in range(157):
        assert lut.getpixel((x, 32)) != lut.getpixel((x, 97))
        assert lut.getpixel((x, 64)) != lut.getpixel((x, 129))
    for y in (32, 97):
        assert len({lut.getpixel((x, y)) for x in range(12, 140)}) >= 64
        assert len({lut.getpixel((x, y)) for x in range(141, 157)}) == 16
    for x in range(12, 140):
        # Warm selection stays distinct even at maximum velocity.
        normal, selected = (lut.getpixel((x, y)) for y in (32, 97))
        assert normal[2] > normal[0] and selected[0] > selected[2], x
    # Applying the base artwork to a tinted pack changes its colors.
    base = piano.apply(raw, night) if accent else raw
    assert piano.apply(base, night) == base
    print(stem, "PASS, minimum active note body/background contrast %.2f:1" % min(floors))


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "themes"
    for dark in (False, True):
        check(folder, dark)
    if has_blue(folder):
        check(folder, True, blue=True)
