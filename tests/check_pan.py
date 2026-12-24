"""Check that pan controls have stable integer-sized assets at common DPI levels."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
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

for night in (False, True):
    stem = "MarinePocketStage" + ("_Night" if night else "")
    with ZipFile(ROOT / "themes" / (stem + ".ReaperThemeZip")) as z:
        names = set(z.namelist())
        config = z.read(stem + "/rtconfig.txt").decode("utf8")
        for line in ("misc_dpi_translate 50 100", "misc_dpi_translate 134 150",
                     "misc_dpi_translate 174 200"):
            assert line in config, (stem, line)
        for folder, size in EXPECTED.items():
            for sub in ("", "PanA/", "PanB/"):
                for panel in ("tcp", "mcp"):
                    path = f"{stem}/{folder + '/' if folder else ''}{sub}{panel}_pan_knob_stack.png"
                    assert path in names, path
                    image = Image.open(BytesIO(z.read(path)))
                    assert image.size == (size, 201 * size), (path, image.size)
        assert len([n for n in names if "pan_knob_stack" in n]) == 18
        for dpi, scale in ((150, 1.5), (200, 2.0)):
            for name, (w, h) in FADER_SIZES.items():
                path = f"{stem}/{dpi}/{name}"
                assert path in names, path
                assert Image.open(BytesIO(z.read(path))).size == (round(w * scale), round(h * scale))
    print(stem, "PASS: 100/150/200% pan stacks")
