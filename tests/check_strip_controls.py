"""Check native strips in memory. Pass the theme folder to verify both packed skins."""
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

from theme_art import BLUE, accents, check_art, has_blue

from PIL import Image

from check_piano import contrast, luminance
from src.theme import pxfont, strip_controls


def check_items(images, night):
    # One ink sample per symbol, and its original pixel count.
    symbols = {"mute": (4, 7, 18), "fx": (1, 3, 27), "note": (6, 3, 18),
               "env": (4, 4, 19), "lock": (3, 7, 40)}
    assert len(images) == 20
    for kind, (gx, gy, count) in symbols.items():
        for active in (False, True):
            stem = f"item_{kind}_{'on' if active else 'off'}"
            strip = images[stem+".png"]
            large = images[stem+"_hidpi.png"]
            assert strip.size == (42, 14) and large.size == (84, 28)
            assert strip.mode == large.mode == "RGBA"
            assert large.tobytes() == strip.resize(large.size, Image.Resampling.NEAREST).tobytes(), stem
            faces = set()
            for i in range(3):
                im = strip.crop((14*i, 0, 14*i+14, 14))
                assert im.getpixel((0, 0))[3] == 0 and im.getbbox() == (0, 0, 14, 14)
                dy = int(i == 2)
                ink = im.getpixel((gx, gy+dy))
                face = im.getpixel((2, 2))
                faces.add(face)
                assert contrast(ink, face) >= 5, (stem, i)
                assert (luminance(ink) > luminance(face)) == (active != night)
                shape = {(x, y-dy) for x in range(14) for y in range(14) if im.getpixel((x, y)) == ink}
                assert len(shape) == count + (3 if kind == "lock" and active else 0), stem
                if not i:
                    rest = shape
                assert shape == rest, (stem, i)
            assert len(faces) == 3, stem


def check_scrollbar(im):
    assert im.mode == "RGBA" and im.size == (204, 238) and im.getchannel("A").getextrema() == (255, 255)
    p = im.load()
    guides = {(x, 35) for x in (*range(14), *range(190, 204))}
    guides.update((x, 89) for x in (*range(12), *range(77, 90), *range(155, 167)))
    guides.update((168, y) for y in (*range(37, 51), *range(224, 238)))
    guides.update((52, y) for y in (*range(91, 103), *range(158, 171), *range(226, 238)))
    assert {(x, y) for y in range(238) for x in range(204) if p[x, y][:3] == (255, 0, 255)} == guides
    heart = {(x, y) for y, row in enumerate(pxfont.SPRITES["heart"].split("/"))
             for x, bit in enumerate(row) if bit == "1"}
    keys, thumbs = set(), set()
    for state in range(3):
        n = state*17
        thumbs.add(p[25, 45+n])
        for x, y in ((80, 42+n), (5+n, 161)):
            ink = p[x+3, y+2]
            assert contrast(ink, p[x, y]) >= 5
            assert {(i, j) for i in range(7) for j in range(6) if p[x+i, y+j] == ink} == heart
        # Both stretches must stay flat. No gloss or grip leaks into either run.
        for i in range(17):
            assert len({p[x, 37+n+i] for x in (*range(12, 77), *range(90, 155))}) == 1
            assert len({p[n+i, y] for y in (*range(103, 158), *range(171, 226))}) == 1
        x = 124+n
        keys.add(p[x-4, 125])
        for j in range(6):
            y = 129+20*j
            face = p[x-4, y-4]
            ink = p[x+int(j == 2), y+int(j == 3)]
            assert contrast(ink, face) >= 5, (state, j)
            shape = {(i, k) for i in range(-4, 5) for k in range(-4, 5) if p[x+i, y+k] == ink}
            assert len(shape) == (14, 14, 14, 14, 13, 7)[j], (state, j)
            if j >= 4:
                assert all((k, 0) in shape for k in range(-3, 4))
                assert ((0, 1) in shape) == (j == 4)
    assert len(keys) == len(thumbs) == 3


def check(night, folder=None, *, blue=False):
    stem = BLUE if blue else "MarinePocketStage" + ("_Night" if night else "")
    images = strip_controls.item_buttons(night)
    check_items(images, night)
    images["scrollbar.png"] = strip_controls.scrollbar(night)
    check_scrollbar(images["scrollbar.png"])
    if folder:
        with ZipFile(folder / (stem+".ReaperThemeZip")) as z:
            accent = accents(z, stem)
            for name, expected in images.items():
                path = stem+"/"+name
                assert z.namelist().count(path) == 1, name
                with Image.open(BytesIO(z.read(path))) as actual:
                    assert actual.mode == expected.mode and actual.size == expected.size
                    check_art(actual, expected, accent, name)
    print(stem, "PASS: scrollbar guides, grips, key contrast and item states",
          "(packaged)" if folder else "(generated)")


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    for dark in (False, True):
        check(dark, folder)
    if has_blue(folder):
        check(True, folder, blue=True)
