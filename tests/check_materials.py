"""Check the installed artwork and signal inks, including hover and peak hold."""
from configparser import ConfigParser
from io import BytesIO
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from theme_art import BLUE, accents, check_art, has_blue

from PIL import Image, ImageColor

from check_piano import ROOT, contrast
from src.theme import envelope_keys, glass, midnight_theme, mixer, piano

bt = midnight_theme.build_theme


def colors_of(image):
    return {color for _, color in image.getcolors(image.width * image.height)}


def toolbar_states(png, folder, dark, side, accent):
    """Verify the actual latched surface and marquee, including the dark fill."""
    palette = glass.toolbar_palette(dark)
    masks = set()
    for suffix, role in (("off", "tool"), ("on", "on")):
        strip = png(folder + "toolbar_marquee_" + suffix + ".png")
        ink, _, _, foot = map(ImageColor.getrgb, palette[role])
        if accent:
            ink = (218, 229, 249) if role == "tool" else (252, 241, 245)
            foot = (7, 18, 46) if accent == BLUE else (16, 19, 33)
        assert strip.size == (side*3, side)
        for state in range(3):
            cell = strip.crop((side*state, 0, side*(state+1), side))
            masks.add(cell.getchannel("A").tobytes())
            center = cell.getpixel((side//2, side//2))
            assert (*ink, 255) in colors_of(cell)
            assert contrast(ink, center) >= 4.5, (role, state, side, dark, center)
            # Only unlatched, raised tools have a visible foot.
            depth = sum(cell.getpixel((side//2, y))[:3] == foot for y in range(side))
            if state == 2 or role == "on":
                assert depth == 0, (role, state, side, dark, depth)
            else:
                assert 1 <= depth <= 2, (role, state, side, dark, depth)
    assert len(masks) == 1, (folder, dark)


def controls(png, dark, accent):
    # The root track strips carry twice the logical resolution. The toolbar,
    # faders and grooves have discrete scale directories instead.
    def frames(name, reference):
        image = png(name)
        check_art(image, reference, accent, name)
        w, h = image.size
        assert w % 3 == 0
        assert len({image.crop((x, 0, x+w//3, h)).tobytes()
                    for x in range(0, w, w//3)}) == 3, name

    for name in bt.TRACK_KEYS:
        frames(name, bt.track_key(name, dark))
    for name in bt.TRANSPORT:
        frames("transport_" + name + ".png", bt.transport_key(name, dark))
    for name, (kind, active) in envelope_keys.KEYS.items():
        frames(name + ".png", envelope_keys.key(kind, active, dark))
    for dpi in (100, 150, 200):
        folder = "" if dpi == 100 else f"{dpi}/"
        toolbar_states(png, folder, dark, dpi*30//100, accent)
        for name in bt.TOOLBAR:
            frames(folder + name, bt.toolbar_key(name, dpi, dark))
        for name, (kind, active) in piano.toolbar_names():
            frames(folder + name, piano.toolbar_icon(kind, dark, active, dpi))
            # REAPER holds the third frame for the current view and note shape.
            if "_mode_" in name:
                strip = png(folder + name)
                side = strip.height
                x, y = side//2, side//5
                idle = strip.getpixel((x, y))
                held = strip.getpixel((x + 2*side, y))
                assert idle[0] < idle[2] and held[0] > held[2], (name, idle, held)
        for name, w, h in (("mcp_volthumb",22,24), ("mcp_master_volthumb",26,28),
                           ("tcp_volthumb",16,18), ("tcp_volbg",32,18), ("mcp_volbg",22,36)):
            image = png(folder + name + ".png")
            assert image.size == (w*dpi//100, h*dpi//100)
            if dpi != 100:
                base = png(name + ".png").resize(image.size, Image.Resampling.NEAREST)
                assert image.tobytes() == base.tobytes(), (name, dpi)

    # Check the whole central name/glyph area before ink, even where a
    # diagonal crosses the lettering. Edges and the lower lip have no text.
    def check_plate(role, size, colors, **flags):
        w,h = size
        ratios = []
        for state in range(3):
            face, ink = glass.plate(size, colors, state, night=dark, **flags)
            region = face.crop((w//5,h//4,w-w//5,h-h//4))
            ratio = min(contrast(ink, color) for color in colors_of(region))
            assert ratio >= 4.5, (role, size, state, ratio)
            ratios.append(ratio)
        return min(ratios)

    lowest = 100
    for role, colors in (bt.NIGHT_COLORS if dark else bt.TRACK_COLORS).items():
        tool = role in ("on", "tool")
        for size in ([(30,30),(45,45),(60,60)] if tool else [(40,40),(44,40),(48,40)]):
            lowest = min(lowest, check_plate(role, size, colors, toolbar=tool))
    for name in bt.TRANSPORT:
        image = png("transport_" + name + ".png")
        size = image.width//3, image.height
        lowest = min(lowest, check_plate(name, size, bt.transport_colors(name, dark), transport=True))
    for name, (kind, active) in envelope_keys.KEYS.items():
        lowest = min(lowest, check_plate(name, (32,32), envelope_keys.key_colors(kind, active, dark)))
    return lowest


def slots(png, dark, config, accent):
    def color(key):
        return tuple(config.getint(key).to_bytes(3, "little"))

    inks = mixer.slot_colors(dark)
    if accent == BLUE:
        # Muted sends sit over a lighter blue fill on this palette.
        inks["mcp_sends_muted"] = (255, 190, 215)
    for key, value in inks.items():
        assert color(key) == value, key
    ratios = [contrast(color("docker_text"), color("docker_unselface")),
              contrast(color("docker_text_sel"), color("docker_selface"))]
    states = {"norm":"normal", "byp":"bypassed", "off":"offlined", "mute":"muted"}
    for name, reference in mixer.elements(dark):
        image = png(name + ".png")
        check_art(image, reference.convert("RGBA"), accent, name)
        if name.endswith("_empty") or image.size != (34,56):
            continue
        _, kind, tag = name.split("_")
        prefix = {"fxlist":"mcp_fx", "fxparm":"mcp_fxparm", "sendlist":"mcp_sends"}[kind]
        fg = inks[prefix + "_" + states[tag]]
        for row in (1,19,37):
            for bg in colors_of(image.crop((7,row+4,27,row+13))):
                ratios.append(contrast(fg, bg))
                if kind == "sendlist":
                    # Include the approximate native gain fill under the name.
                    alpha = .15 if tag == "mute" else .40
                    ratios.append(contrast(fg, glass.blend(bg[:3], inks["mcp_sends_levels"], alpha)))
    assert min(ratios) >= 4.5, min(ratios)
    return min(ratios)


def meters(png, dark, config, layout, accent):
    for name, image in mixer.meter_images(dark).items():
        shipped = png(name)
        assert shipped.size == image.size
        check_art(shipped, image.convert("RGBA"), accent, name)
    expected = mixer.meter_colors(dark)
    if accent == BLUE:
        expected.update(col_vubg=(39, 77, 121), col_vuintcol=(12, 28, 53))
    for key, color in expected.items():
        assert config.getint(key) == int.from_bytes(bytes(color), "little"), key
    for panel in ("tcp", "mcp", "master.mcp"):
        assert layout.count(f"set {panel}.meter.vu.div [2 1]") == 1
    for form in ("strip_{}", "strip_{}_rms", "clip_{}", "clip_{}_rms"):
        vert = png("meter_" + form.format("v") + ".png")
        horiz = png("meter_" + form.format("h") + ".png")
        flip = Image.Transpose.ROTATE_270 if "strip" in form else Image.Transpose.TRANSPOSE
        assert vert.transpose(flip).tobytes() == horiz.tobytes(), form

    def ink(field):
        name = re.escape("set master.mcp.meter." + field)
        value, = re.findall(rf"(?m)^{name}\s+\[(.*?)\]", layout)
        return tuple(int(v) for v in value.split())

    cap = png("meter_clip_v.png")
    rms = png("meter_clip_v_rms.png")
    # Skip only the two-pixel lip on each end. The glyphs cross both fields.
    def interior(image, active):
        y = image.height//2 * int(active)
        return colors_of(image.crop((0, y+2, image.width, y+image.height//2-2)))
    peak, idle, hot = interior(cap,True), interior(cap,False), interior(rms,True)
    assert idle == interior(rms,False)
    assert min(len(field) for field in (peak, idle, hot)) > 10
    assert all(r > b > g for r,g,b,_ in peak)
    # Both high ranges are pink. The independent peak alarm has a deeper
    # berry face, not another amber or solid red block in the RMS lanes.
    assert all(r > b > g for r,g,b,_ in hot)
    assert max(c[1] for c in peak) < min(c[1] for c in hot)
    readout = ink("readout.color")
    ratios = [min(contrast(readout[:3],c) for c in idle),
              min(contrast(readout[4:7],c) for c in peak | idle),
              contrast(ink("rmsreadout.color")[:3],mixer.meter_colors(dark)["col_vuind1"])]
    for name in ("mute", "foldermute", "automute", "unsolo", "solodim"):
        pixels = colors_of(png(f"meter_{name}.png"))
        ratios.append(min(contrast(c,bg) for c in pixels if c[3] == 255 for bg in idle))

    for suffix in ("", "_rms"):
        strip = png("meter_strip_v" + suffix + ".png")
        assert strip.size == (32,288)
        # The body stays blue to pink through every peak-hold state.
        for x in (8,16,24):
            assert strip.crop((x,0,x+8,288)).tobytes() == strip.crop((0,0,8,288)).tobytes()
        backgrounds = colors_of(strip.crop((0,0,4,288)))
        levels = colors_of(strip.crop((4,0,8,288)))
        assert not peak & levels and len(levels) > 150
        for x in (5,6):
            high, low = (strip.getpixel((x,y)) for y in (12,265))
            assert high[0] > high[2] > high[1] and low[2] > low[1] > low[0]
            # The native strips shrink to just a few pixels on narrow tracks.
            # Catch a sharp replacement stripe inside the pink transition.
            for y in range(1,95):
                before, after = strip.getpixel((x,y-1)), strip.getpixel((x,y))
                assert max(abs(a-b) for a,b in zip(before,after)) <= 30, (x,y,before,after)
        for edge in ("top", "bottom"):
            unlit = ink("scale.color.unlit." + edge)[:3]
            lit = ink("scale.color.lit." + edge)[:3]
            ratios.extend((min(contrast(unlit,c) for c in backgrounds),
                           min(contrast(lit,c) for c in levels | hot)))
        # Bright empty wells must still reveal the last blue pixels of a tail.
        for y in (246,266,287):
            for x in (1,2):
                ratio = contrast(strip.getpixel((x,y)),strip.getpixel((x+4,y)))
                assert ratio >= (1.5 if suffix else 2.5), (suffix,x,y,ratio)
    assert min(ratios) >= 4.5, ratios
    return min(ratios)


def check(dark, folder=ROOT / "themes", *, blue=False):
    stem = BLUE if blue else "MarinePocketStage" + ("_Night" if dark else "")
    with ZipFile(folder / (stem + ".ReaperThemeZip")) as pack:
        def png(name):
            with Image.open(BytesIO(pack.read(stem + "/" + name))) as image:
                return image.convert("RGBA")
        config = ConfigParser(interpolation=None)
        config.read_string(pack.read(stem + ".ReaperTheme").decode("utf-8-sig"))
        layout = pack.read(stem + "/rtconfig.txt").decode()
        accent = accents(pack, stem)
        keys = controls(png, dark, accent)
        signal = meters(png, dark, config["color theme"], layout, accent)
        labels = slots(png, dark, config["color theme"], accent)
        print(f"{stem}  minimum ink contrast  key {keys:.2f}  meter {signal:.2f}  slot/tab {labels:.2f}")


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv)>1 else ROOT / "themes"
    check(False, folder)
    check(True, folder)
    if has_blue(folder):
        check(True, folder, blue=True)
