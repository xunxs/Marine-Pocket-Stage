"""Check mixer WALTER and native strips in memory, or pass a packed theme folder."""
from io import BytesIO
from itertools import combinations
from pathlib import Path
import sys
from zipfile import ZipFile

from theme_art import accents, has_blue

from PIL import Image

from check_piano import contrast
from src.theme import mixer, mixer_keys


SCALES = (1, 1.25, 1.5, 1.75, 2)
MODES = ("mute_off", "mute_on", "solo_off", "solo_on", "recarm_off", "recarm_on",
         "fx_empty", "fx_norm", "fx_off", "io")


def generate(stem, night):
    from src.theme import midnight_theme as mt
    raw = (mt.build_theme.RTCONFIG + "\n" + mt.pan_dial.layouts()).encode()
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr(stem + "/rtconfig.txt", mt.rtconfig(raw) if night else raw)
        for name in mt.build_theme.TRACK_KEYS:
            data = b"original"
            if name.startswith("mcp_"):
                buf = BytesIO()
                mt.build_theme.track_key(name, night).save(buf, format="PNG")
                data = buf.getvalue()
            z.writestr(stem + "/" + name, data)
    result = BytesIO(mixer.apply(stream.getvalue(), night))
    with ZipFile(result) as z:
        for name in mt.build_theme.TRACK_KEYS:
            if name.startswith("track_"):
                assert z.read(stem + "/" + name) == b"original", name
    return result


def geometry(text):
    lines = text.splitlines()
    assert "mcp_min_height 240" in lines
    assert "set master.mcp.recarm " not in text
    assert "set mcp.folder folderstate>0 [7 86 18 18 0 0 0 0] [0]" in lines
    for panel, width, label, pan, volume, meter, readout in (
        ("mcp", 84, "4 6 76 20", 28, (18, 22), (50, 14), "14 292 56 17"),
        ("master.mcp", 120, "5 6 74 20", 46, (14, 26), (48, 56), "26 292 68 17"),
    ):
        prefix = "set " + panel + "."
        assert prefix + f"size [{width} 320]" in lines
        assert prefix + f"label [{label} 0 0 0 0]" in lines
        assert prefix + f"pan [{pan} 82 27 27 0 0 0 0]" in lines
        assert prefix + f"volume.label [{readout} 0 1 0 1]" in lines
        for name, (x, w) in (("volume", volume), ("meter", meter)):
            assert prefix + f"{name} [{x} marineY{{0}} {w} marineRun{{0}}]" in lines
        assert "set marineY + 114 marineGap{0}" in lines
        assert "set marineRun - - h 144 marineGap{0}" in lines
        # Cover the original key centres, with room for the two edge sparkles
        # on row two and the portrait on the left of the master controls.
        centers = ({"recarm": 19, "mute": 42, "solo": 65, "fx": 29, "io": 54}
                   if width == 84 else {"mute": 75, "solo": 99, "fx": 75, "io": 99})
        boxes = []
        for action, old_center in centers.items():
            rule, = (s for s in lines if s.lstrip().startswith(prefix + action + " "))
            x, y, w, h, *anchors = map(int, rule.split("[")[1].split("]")[0].split())
            assert anchors == [0]*4 and (w, h) == (24 if action == "io" else 22, 22), rule
            assert y == (56 if action in ("fx", "io") else 30)
            assert abs(x + w//2 - old_center) <= 2
            lo, hi = (63, 115) if width == 120 else ((17, 66) if y == 56 else (5, 79))
            assert lo <= x < x+w <= hi, rule
            boxes.append((x, y, x+w, y+h))
        for scale in SCALES:
            scaled = [tuple(round(v*scale) for v in box) for box in boxes]
            for (l, t, r, b), (x, y, u, v) in combinations(scaled, 2):
                assert max(x-r, l-u, y-b, t-v) >= 3, (panel, scaled, scale)


def components(mask):
    """Four-connected components catch broken stems and merged routing symbols."""
    pixels = mask.load()
    pending = {(x, y) for y in range(mask.height) for x in range(mask.width)
               if pixels[x, y] >= 128}
    total = 0
    while pending:
        stack = [pending.pop()]
        total += 1
        while stack:
            x, y = stack.pop()
            for p in ((x-1, y), (x+1, y), (x, y-1), (x, y+1)):
                if p in pending:
                    pending.remove(p)
                    stack.append(p)
    return total


def artwork(strip, mode):
    action = mode.split("_")[0]
    w = 48 if action == "io" else 44
    assert strip.size == (3*w, 44) and strip.mode == "RGBA"
    sx, sy = {"mute": (12, 8), "solo": (18, 8), "recarm": (20, 9),
              "fx": (6, 10), "io": (6, 10)}[action]
    count = {"io": 3, "fx_empty": 2, "fx_norm": 3, "fx_off": 4}.get(mode, 1)
    frames, ratios = set(), []
    for i in range(3):
        cell = strip.crop((i*w, 0, (i+1)*w, 44))
        frames.add(cell.tobytes())
        assert cell.getbbox() == (0, 0, w, 44) and cell.getpixel((0, 0))[3] == 0
        dy = 2 * (i == 2)
        ink = cell.getpixel((sx, sy+dy))
        region = cell.crop((6, 6, w-6, 38))
        ratios.append(min(contrast(ink, c) for _, c in region.getcolors(2000) if c != ink))
        mask = Image.new("L", cell.size)
        mask.putdata([255 * (p == ink) for p in cell.get_flattened_data()])
        l, t, r, b = mask.getbbox()
        assert (r-l, b-t) == {"mute": (20, 24), "solo": (20, 24), "recarm": (24, 24),
                              "fx": (32, 20 if mode == "fx_empty" else 26), "io": (36, 20)}[action]
        if action == "recarm":
            assert bool(mask.getpixel((22, 20+dy))) == (mode == "recarm_on")
        if not i:
            rest = mask
        assert mask.crop((0, dy, w, 44+dy)).tobytes() == rest.tobytes()
        for scale in SCALES:
            rendered = mask.resize((round(w*scale/2), round(22*scale)), Image.Resampling.BILINEAR)
            assert components(rendered) == count, (mode, i, scale)
    assert len(frames) == 3 and min(ratios) >= 4.5, (mode, ratios)
    return min(ratios)


def check(night, folder, *, blue=False):
    stem = "MarinePocketStage" + ("_Blue" if blue else "_Night" if night else "")
    source = folder / (stem + ".ReaperThemeZip") if folder else generate(stem, night)
    with ZipFile(source) as z:
        assert len(z.namelist()) == len(set(z.namelist()))
        accent = accents(z, stem)
        geometry(z.read(stem + "/rtconfig.txt").decode())
        ratios = []
        faces = {}
        for mode in MODES:
            name = "mcp_" + mode + ".png"
            with Image.open(BytesIO(z.read(stem + "/" + name))) as strip:
                base = mixer_keys.key(name, night)
                if accent:
                    # The two dark skins recolor the same reference artwork.
                    # Preserve all source geometry, opacity and glyph runs.
                    assert base.size == strip.size
                    assert base.getchannel("A").tobytes() == strip.getchannel("A").tobytes()
                    palette = {}
                    for x, y in zip(base.get_flattened_data(), strip.get_flattened_data()):
                        if x[3]:
                            assert palette.setdefault(x, y) == y, name
                else:
                    assert strip.tobytes() == base.tobytes(), name
                ratios.append(artwork(strip, mode))
                faces[mode] = [strip.getpixel((i*strip.width//3 + 4, 20)) for i in range(3)]
        for action in ("mute", "solo"):
            for off, on in zip(faces[action + "_off"], faces[action + "_on"]):
                assert max(abs(a-b) for a, b in zip(off, on)) >= 90, (action, off, on)
        print(f"{stem} PASS  9 WALTER keys, 10 strips, 3 frames, 5 scales, min ink {min(ratios):.2f}")


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    for dark in (False, True):
        check(dark, folder)
    if has_blue(folder):
        check(True, folder, blue=True)
