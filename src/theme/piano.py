"""Native MIDI editor colours, note lookup table and scalable piano keys."""
import io
import zipfile
from PIL import Image, ImageDraw, ImageColor

if __package__:
    from . import glass
else:
    import glass

# Each pair is DEBUT / MIDNIGHT. The ruler doubles as the CC lane canvas.
# The host shares its playhead between the piano roll and arrange. Keep a
# solid colour so the wallpaper can find exactly the native cursor column.
PALETTE = {
    "playcursor_color":    ("A9512D", "B59B63"),
    "midi_rulerbg":        ("EEE9F7", "1B2337"),
    "midi_rulerfg":        ("46345F", "DAE5FF"),
    "midi_trackbg1":       ("FAF7FD", "222A40"),
    "midi_trackbg2":       ("EFEBF7", "1C2337"),
    "midi_trackbg_outer1": ("DFD9EB", "14192A"),
    "midi_trackbg_outer2": ("D8D3E6", "111626"),
    "midi_selpitch1":      ("FFDDE9", "493750"),
    "midi_selpitch2":      ("F7D6E7", "42324B"),
    "midi_selbg":          ("6C70BB", "9095ED"),
    "midi_grid2":          ("93577D", "C58DB0"),  # bar
    "midi_grid3":          ("7876A9", "647EB0"),  # beat
    "midi_grid1":          ("7D80AE", "7185B2"),  # subdivision
    "midioct":             ("AE9DC8", "505D81"),
    "midi_gridh":          ("B0A2CA", "5A668C"),
    "midi_gridhc":         ("9686B9", "6677A0"),
    "midi_ccbut":          ("B3A4CF", "697CA6"),
    "midi_ccbut_text":     ("443458", "F0EBFF"),
    "midi_ccbut_arrow":    ("7D4370", "F5ACBF"),
    "midi_inline_trackbg1":("FAF7FD", "222A40"),
    "midi_inline_trackbg2":("EFEBF7", "1C2337"),
    "midioct_inline":      ("AE9DC8", "505D81"),
    "midi_endpt":          ("714E8D", "E3BE90"),
    "midi_editcurs":       ("AA326B", "E791B8"),
    "midi_itemctl":        ("5A467E", "BECFEF"),
    "midi_ofsn":           ("465EA6", "86C6F2"),
    "midi_ofsnsel":        ("BC295F", "FFCB90"),
    "midi_leftbg":         ("EEE6F5", "1B2136"),
    "midi_pkey1":          ("FFF9FE", "BECBE5"),
    "midi_pkey2":          ("40395F", "1A2037"),
    "midi_pkey3":          ("B7A6CC", "5B688B"),
    "midi_noteon_flash":   ("E27CA6", "CA8FA7"),
    "midi_notebg":         ("475DB2", "84C9EE"),
    "midi_notefg":         ("C12864", "FFCD91"),
    "midi_notemute":       ("9D98B0", "6E7896"),
    "midi_notemute_sel":   ("956276", "B9979C"),
    "midifont_col_light":  ("FFF9FC", "FFF7EF"),
    "midifont_col_dark":   ("311D39", "352239"),
    "midifont_col_light_unsel": ("FCFBFF", "FBF8FF"),
    "midifont_col_dark_unsel":  ("251D42", "121D34"),
}

# Normal compositing. Preserve key-row shading through a time selection.
OPACITY = {
    "playcursor_drawmode": 1,
    "midi_griddm2": 1, "midi_griddm3": .76, "midi_griddm1": .33,
    "midi_gridhdm": .38, "midi_gridhcdm": .86, "midi_selbg_drawmode": .14,
    "midifont_mode": .90, "midifont_mode_unsel": .85,
}


def rgb(h):
    return ImageColor.getrgb("#" + h)


def piano_colors(night):
    return {k: rgb(pair[night]) for k, pair in PALETTE.items()}


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def ramp(stops, t):
    x = t * (len(stops) - 1)
    i = min(int(x), len(stops) - 2)
    return mix(rgb(stops[i]), rgb(stops[i + 1]), x - i)


def colormap(night):
    # x = pitch class, velocity (0..127), muted, channel (1..16).
    # Each state has 64 fill samples and one dedicated outline sample.
    im = Image.new("RGB", (157, 130))
    channels = (
        "235991 87349D 16746C A43955 4F509F 946019 356393 9D366C "
        "49702D 7749A1 A3462F 146F84 8D517B 5B609B 805638 40745D",
        "62DDD7 CE9AFA 76D7B6 FF96AB 929EFA F5CD8C 82B5FA E5A0D1 "
        "B2D98B B09BFA F5A48F 6EC4CF D597B4 ADADEE D9B18A 90C7AA",
    )[night].split()
    velocity = (("157383", "266EAB", "405EB2", "574BAD", "703B9D"),
                ("59C6AB", "5CC8E4", "7DB3FF", "A79AFF", "D2A0F1"))[night]
    selected = (("BB367A", "CD285B", "B93147"),
                ("FFAC9D", "FFCA92", "FFE0A0"))[night]
    for active in (False, True):
        start = 65 if active else 0
        for x in range(157):
            if 12 <= x < 140:
                body = ramp(selected if active else velocity, (x-12)/127)
            elif x == 140:
                body = rgb(PALETTE["midi_notemute_sel" if active else "midi_notemute"][night])
            else:
                body = rgb(channels[x-141 if x > 140 else x])
                if active:
                    body = mix(body, rgb("FFE4AD" if night else "6A153C"), .56)
                    if x == 141:  # Also used for CC on the default MIDI channel.
                        body = rgb("FFCB87" if night else "BF2153")
            for y in range(64):
                # A slim inner highlight gives selected notes a second visual cue.
                shine = .40 if active and 1 <= y < 11 else .11 if y < 6 else .045 * (1-y/63)
                fill = mix(body, (255, 255, 255), shine)
                im.putpixel((x, start+y), mix(fill, (29, 19, 58), .11 if y > 56 else 0))
            edge = (rgb("FFF0C9" if night else "78173E") if active
                    else mix(body, rgb("192342" if night else "242044"), .46))
            im.putpixel((x, start+64), edge)
    return im


def piano_key(night, black, selected):
    """Stretch the flat key centre only, including at very small row heights."""
    key = Image.new("RGBA", (18, 12))
    d = ImageDraw.Draw(key)
    # Top/left and bottom/right pink guides are stripped by REAPER.
    for run in ((0, 0, 3, 0), (0, 0, 0, 2), (13, 11, 17, 11), (17, 9, 17, 11)):
        d.line(run, "#FF00FF")
    if black:
        base, top, lip, edge = (("3B4878", "6073A9", "29365E", "90B2EF"),
                                ("232E4D", "476087", "151A32", "89A6DC"))[night]
        if selected:
            base, top, lip, edge = (("AC3664", "CE5283", "8F244D", "F695AC"),
                                    ("884967", "B47994", "5B3659", "FBCF94"))[night]
        d.rectangle((1, 1, 14, 10), "#"+base)
        d.rectangle((15, 2, 16, 9), "#"+base)
        d.line((1, 1, 14, 1), "#"+top)
        d.line((1, 10, 14, 10), "#"+lip)
        d.rectangle((13, 3, 14, 8), "#"+edge)
    else:
        base, top, lip, edge = (("F4F8FF", "FFFFFF", "B6C7E7", "D8E6FD"),
                                ("A8BADC", "CBD7EF", "52678F", "90A8CD"))[night]
        if selected:
            base, top, lip, edge = (("FFBDCF", "FFEAF3", "C47996", "E76891"),
                                    ("F4D39E", "FFE7B3", "9B6E69", "E4A476"))[night]
        d.rectangle((1, 1, 16, 10), "#"+base)
        d.line((1, 1, 16, 1), "#"+top)
        d.line((1, 10, 16, 10), "#"+lip)
        d.rectangle((15, 1, 16, 9), "#"+edge)
    # Shade the fixed ends only. REAPER stretches the flat centre with the
    # width of the keyboard and the height of each note row.
    if not selected:
        end = 12 if black else 14
        d.line((2,2,end,2),mix(rgb(base),rgb(top),.42))
        d.line((2,9,end,9),mix(rgb(base),rgb(lip),.36))
        d.line((end,3,end,8),mix(rgb(base),rgb(edge),.31))
    return key


def toolbar_glyph(kind, night, enabled):
    glyph = Image.new("RGBA", (30,30))
    d = ImageDraw.Draw(glyph)
    ink = glass.toolbar_palette(night)['on' if enabled else 'tool'][0]
    accent = (("#FFD698" if enabled else "#FFB0CD") if night else
              ("#713366" if enabled else "#9B305F"))
    face = (0,0,0,0)
    if kind == "piano_roll":
        d.rectangle((7, 8, 22, 21), outline=ink, width=2)
        for x in (12, 17):
            d.line((x, 9, x, 20), ink)
            d.rectangle((x-1, 9, x+1, 15), ink)
    elif kind in ("named_notes", "event_list"):
        for y, length in ((9, 9), (14, 6), (19, 10)):
            d.rectangle((7, y, 9, y+2), accent)
            d.rectangle((12, y, 12+length, y+1), ink)
        if kind == "event_list":
            d.rectangle((17, 8, 18, 21), face)
            d.rectangle((19, 14, 22, 15), ink)
    elif kind == "musical_notation":
        for x, y in ((10, 19), (19, 17)):
            d.ellipse((x-3, y-2, x+2, y+2), ink)
            d.rectangle((x+1, 10, x+2, y), ink)
        d.polygon([(11, 10), (21, 7), (21, 10), (11, 13)], ink)
    elif kind == "normal_rectangle":
        for x, y in ((7, 18), (11, 13), (15, 8)):
            d.rectangle((x, y, x+7, y+3), accent if y == 13 else ink)
    elif kind == "drum_triangle":
        d.polygon([(9, 7), (22, 14), (9, 22)], ink)
    elif kind == "drum_diamond":
        d.polygon([(7, 14), (14, 7), (22, 14), (14, 22)], ink)
        d.rectangle((13, 13, 15, 15), face)
    elif kind == "step":
        for x, y in ((7, 19), (12, 15), (17, 11)):
            d.rectangle((x, y, x+4, y+2), ink)
        d.line((7, 9, 13, 9), accent, 2)
        d.polygon([(11, 6), (15, 9), (11, 12)], accent)
    elif kind == "quant":
        d.ellipse((7, 7, 20, 20), outline=ink, width=2)
        d.line((16, 16, 22, 22), ink, 3)
    elif kind == "tracksel":
        for y in (8, 13, 18):
            d.rectangle((7, y, 22, y+2), accent if y == 13 else ink)
    elif kind == "itemsel":
        d.rectangle((7, 8, 22, 21), outline=ink, width=2)
        d.rectangle((10, 14, 14, 17), accent)
        d.rectangle((15, 11, 19, 13), ink)
    return glyph


def toolbar_icon(kind, night, enabled=False, dpi=100):
    """REAPER holds the third frame for modes without a separate on strip."""
    latched = None
    if kind not in ("quant", "tracksel", "itemsel") and not enabled:
        latched = toolbar_glyph(kind, night, True)
    return glass.toolbar_strip(toolbar_glyph(kind, night, enabled), dpi, night,
                               enabled, latched_glyph=latched)


def toolbar_names():
    for mode in ("piano_roll", "named_notes", "event_list", "musical_notation"):
        yield "toolbar_midi_mode_"+mode+".png", (mode, False)
    for shape in ("normal_rectangle", "drum_triangle", "drum_diamond"):
        yield "toolbar_midi_events_mode_"+shape+".png", (shape, False)
    yield "toolbar_midi_step.png", ("step", False)
    for kind in ("tracksel", "itemsel", "quant"):
        prefix = "toolbar_" if kind == "quant" else "toolbar_midi_"
        for on in (False, True):
            yield prefix+kind+("_on.png" if on else "_off.png"), (kind, on)


def assets(night):
    yield "midi_note_colormap.png", colormap(night)
    for black in (False, True):
        for selected in (False, True):
            name = "piano_" + ("black" if black else "white") + "_key"
            yield name + ("_sel.png" if selected else ".png"), piano_key(night, black, selected)
    for filename,(kind,active) in toolbar_names():
        for dpi in (100,150,200):
            prefix = "" if dpi == 100 else f"{dpi}/"
            yield prefix+filename,toolbar_icon(kind,night,active,dpi)


def apply(archive, night):
    colors = {k: int.from_bytes(bytes(v), "little") for k, v in piano_colors(night).items()}
    colors.update({k: 0x20000 + round(a * 256) * 256 for k, a in OPACITY.items()})
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(archive)) as src, zipfile.ZipFile(out, "w") as dst:
        folder, = (p.rsplit("/", 1)[0] for p in src.namelist() if p.endswith("/rtconfig.txt"))
        images = {folder+"/"+name: im for name, im in assets(night)}
        # Keep the archive byte-stable when the generated piano assets and
        # color entries are already current. This matters for themes carrying
        # extra DPI asset folders, which should not be reordered on every
        # build merely because the piano pass is idempotent.
        current = True
        for path, im in images.items():
            buf = io.BytesIO()
            im.save(buf, "PNG")
            if path not in src.namelist() or src.read(path) != buf.getvalue():
                current = False
                break
        if current:
            for entry in src.infolist():
                if not entry.filename.endswith(".ReaperTheme"):
                    continue
                lines = src.read(entry).decode().splitlines()
                found = {line.split("=", 1)[0]: line.split("=", 1)[1]
                         for line in lines if "=" in line}
                if any(str(found.get(k)) != str(v) for k, v in colors.items()):
                    current = False
                    break
        if current:
            return archive
        for entry in src.infolist():
            if entry.filename in images:
                continue
            data = src.read(entry)
            if entry.filename.endswith(".ReaperTheme"):
                newline = "\r\n" if b"\r\n" in data else "\n"
                lines = data.decode().splitlines()
                lines = [line for line in lines if line.partition("=")[0] not in colors]
                i = lines.index("[color theme]") + 1
                lines[i:i] = [f"{k}={v}" for k, v in colors.items()]
                data = (newline.join(lines) + newline).encode()
            dst.writestr(entry, data)
        for path, im in images.items():
            buf = io.BytesIO()
            im.save(buf, "PNG")
            dst.writestr(zipfile.ZipInfo(path, (2026, 12, 21, 0, 0, 0)), buf.getvalue(), zipfile.ZIP_DEFLATED)
    return out.getvalue()
