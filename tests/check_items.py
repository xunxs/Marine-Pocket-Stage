"""Regression checks for arrange item selection and REAPER's gain control."""
from configparser import ConfigParser
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

from theme_art import BLUE, accents, check_art, has_blue

from PIL import Image

from check_piano import contrast, luminance, ROOT
from src.theme import midnight_theme as theme


def check(folder, night, *, blue=False):
    stem = BLUE if blue else 'MarinePocketStage' + ('_Night' if night else '')
    with ZipFile(folder / (stem + '.ReaperThemeZip')) as archive:
        assert not archive.testzip()
        accent = accents(archive, stem)
        assert len(archive.namelist()) == len(set(archive.namelist()))
        cfg = ConfigParser(interpolation=None)
        cfg.read_string(archive.read(stem + '.ReaperTheme').decode())

        def rgb(key):
            return tuple(int(cfg['color theme'][key]).to_bytes(3, 'little'))

        def image(name):
            return Image.open(BytesIO(archive.read(stem + '/' + name))).convert('RGBA')

        for key, value in theme.selection_colors(night).items():
            assert rgb(key) == value, key
        for i in ('1', '2'):
            lane = rgb('col_tr' + i + '_bg')
            ink = rgb('col_tr' + i + '_ps2')
            body = rgb('col_tr' + i + '_itembgsel')
            assert contrast(ink, body) > 5
            assert contrast(rgb('col_mi_label_float_sel'), lane) > 4.5
            assert contrast(rgb('col_mi_label_sel'), body) > 4.5
            assert (luminance(ink) < luminance(body)) == night
            assert (luminance(rgb('col_tr' + i + '_peaks')) > luminance(lane)) == night

        selected = image('item_bg_sel.png')
        check_art(selected, theme.selected_item(night), accent, "item_bg_sel.png")
        assert selected.getpixel((0, 0)) == selected.getpixel((199, 71)) == (255, 0, 255, 255)
        assert selected.getpixel((100, 2))[3] == 255
        r, g, b, a = selected.getpixel((100, 36))
        assert 0 < a < 255
        # Check both extremes beneath the translucent stretch area.
        for base in (0, 255):
            fill = tuple(round((v*a + base*(255-a))/255) for v in (r, g, b))
            assert contrast(ink, fill) > 4.5

        for name, expected in theme.knob_assets(night):
            strip = image(name)
            assert strip.size == ((72, 28) if 'hidpi' in name else (48, 20))
            check_art(strip, expected, accent, name)
            w, y = strip.width // 3, strip.height // 2
            faces = [strip.getpixel((i*w + w//4, y)) for i in range(3)]
            assert len(set(faces)) == 3
            for face in faces:
                assert face[3] >= 250 and contrast(face[:3], (0, 0, 0)) > 6
            assert strip.getpixel((0, 0))[3] == 0
        print(stem, 'PASS: selected items, label contrast and gain knobs')


if __name__ == '__main__':
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "themes"
    for dark in (False, True):
        check(folder, dark)
    if has_blue(folder):
        check(folder, True, blue=True)
