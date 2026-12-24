"""Shared fixed header, bounded native rack and variable fader run for both skins."""
import io
import re
import zipfile

from PIL import Image, ImageDraw, ImageColor

if __package__:
    from . import envelope_keys
else:
    import envelope_keys


def meter_palette(night):
    # Dim cells, divider, mint, cream, champagne and the native clip lamp.
    colors = (("#3D396A", "#131931", "#74E8CA", "#F2E0B5", "#F5CA89", "#FF6694")
              if night else
              ("#554F7C", "#353159", "#68F1D8", "#FFE6B6", "#FFBC70", "#FF426F"))
    return tuple(map(ImageColor.getrgb, colors))


def meter_colors(night):
    bed, gap, mint, cream, gold, peak = meter_palette(night)
    return dict(col_vuind1=mint, col_vuind2=cream, col_vuind3=gold, col_vuind4=peak,
                col_vubot=mint, col_vumid=cream, col_vutop=gold, col_vuclip=peak,
                col_vubg=bed, col_vumidi=mint, col_vuintcol=gap,
                col_vudoint=(0, 0, 0))  # Disable REAPER's alternating scanlines.


def meter_images(night):
    """REAPER handles the levels, hold, channel count and overload detection."""
    bed, gap, mint, cream, gold, peak = meter_palette(night)

    def mix(a, b, t):
        return tuple(round(x + (y-x)*t) for x, y in zip(a, b))

    # A single native strip stretches to both short TCPs and tall console strips.
    # Each of its four states is a 4px idle swatch followed by 4px active.
    count, step = 24, 12
    strip = Image.new("RGB", (32, count*step), gap)
    rms = strip.copy()
    leds, smooth = ImageDraw.Draw(strip), ImageDraw.Draw(rms)
    for i in range(count):
        p = i / (count-1)
        color = mix(mint, cream, p/.62) if p < .62 else mix(cream, gold, (p-.62)/.38)
        idle = bed if i < count-3 else mix(bed, peak, .17)
        y = (count-1-i)*step
        for j, lit in enumerate((color, mix(color, gold, .52), mix(color, gold, .70), mix(color, peak, .75))):
            x = 8*j
            # RMS scales carry text across the full width. Keep their cells seamless.
            smooth.rectangle((x, y, x+3, y+step-1), idle)
            smooth.rectangle((x+4, y, x+7, y+step-1), lit)
            leds.rectangle((x, y+2, x+3, y+step-1), idle)
            leds.rectangle((x+4, y, x+7, y+1), mix(gap, lit, .16))
            leds.rectangle((x+4, y+2, x+7, y+step-1), lit)
            leds.line((x+4, y+2, x+7, y+2), mix(lit, (255, 255, 255), .18))

    cap = Image.new("RGB", (4, 8), bed)
    cap.paste(peak, (0, 4, 4, 8))
    assets = {"meter_clip_v_rms2.png": Image.new("RGB", (4, 4), bed)}
    for key, image in (("meter_bg_{}", Image.new("RGB", (6, 6), gap)),
                       ("meter_strip_{}", strip), ("meter_strip_{}_rms", rms),
                       ("meter_clip_{}", cap)):
        assets[key.format("v") + ".png"] = image
        # Horizontal channels start at the left. Preserve the order of state pairs.
        rotation = Image.Transpose.ROTATE_270 if "strip" in key else Image.Transpose.TRANSPOSE
        assets[key.format("h") + ".png"] = image.transpose(rotation)
    return assets


def folder_badge(night):
    """The mixer's passive parent marker uses a different asset from its collapse key."""
    rim, tab, face, sheen, lip, mark = (
        ("#998ECB", "#ECA0BF", "#50517D", "#7979AB", "#383956", "#FAF8FF") if night else
        ("#9075B4", "#F9A0BD", "#E5DAFA", "#FFF9FF", "#CFBFE9", "#735291"))
    icon = Image.new("RGBA", (36, 36))
    d = ImageDraw.Draw(icon)
    d.polygon([(2,8), (5,5), (14,5), (18,9), (30,9), (33,12),
               (33,28), (30,31), (5,31), (2,28)], rim)
    d.polygon([(4,9), (6,7), (13,7), (17,11), (29,11), (31,13),
               (31,15), (4,15)], tab)
    d.rectangle((6,11,27,12),sheen)
    d.rectangle((4,13,31,14),rim)
    d.polygon([(4,15), (31,15), (31,27), (29,29), (6,29), (4,27)],face)
    d.rectangle((4,15,31,16),sheen)
    d.line((6,28,29,28),lip,width=2)
    # Marine's single wing, with separated feather tips pointing down-left.
    d.polygon([(27, 16), (27, 19), (24, 23), (19, 27), (20, 22),
               (12, 27), (16, 22), (6, 25), (13, 20), (8, 20), (15, 17)], mark)
    # REAPER scales the root strip even at 150%. Repeat the 2x marker
    # without suggesting a press when the mixer collapse option is off.
    strip = Image.new("RGBA", (108, 36))
    for x in (0, 36, 72):
        strip.paste(icon, (x, 0))
    return strip


def folder_buttons(night):
    """Parent marker (action 41154 off) and native collapse keys."""
    yield "mcp_folder_on.png", folder_badge(night)
    face, edge, ink = (("#303A5C", "#7184B9", "#A8EFEC") if night
                       else ("#F8F4FF", "#927AC5", "#58417F"))
    for state in ("off", "small", "tiny"):
        strip = Image.new("RGBA", (54, 18))
        draw = ImageDraw.Draw(strip)
        for frame in range(3):
            x = 18 * frame
            y = int(frame == 2)
            fill = (face if state != "tiny" else ("#583451" if night else "#FFE2ED"),
                    "#B6F5E7", "#FFACC9")[frame]
            color = ("#403051" if frame else
                     ("#FFACC9" if night else "#A22B64") if state == "tiny" else ink)
            draw.rounded_rectangle((x, 0, x+17, 17), 3, fill, edge)
            draw.line((x+3, 1, x+14, 1), "#FFFFFF" if not night or frame else "#555E85")
            if state == "small":
                for row in (6, 10):
                    draw.rectangle((x+5, row+y, x+12, row+1+y), fill=color)
            else:
                for j in range(4):
                    for dx in (4+j, 11-j):
                        a,b = (6+j, dx) if state == "tiny" else (dx, 6+j)
                        draw.rectangle((x+a, b+y, x+a+1, b+y+1), fill=color)
        yield "track_fcomp_"+state+".png", strip
        if state != "small":
            yield "mcp_fcomp_"+state+".png", strip


def layout(raw):
    text = raw.decode("utf8")
    # A real channel divider follows the host's meter count, including mono
    # and multichannel tracks. Keep the narrow TCP and the master in sync.
    for panel in ("tcp", "mcp", "master.mcp"):
        anchor = f"set {panel}.meter.readout.color "
        if text.count(anchor) != 1:
            raise ValueError(f"Unexpected {panel} meter")
        text = text.replace(anchor, f"set {panel}.meter.vu.div [2 1]\n" + anchor)
    text = text.replace("set master.mcp.meter.readout.color ",
                        "set master.mcp.meter.rmsreadout.color [39 31 72 255]\n"
                        "set master.mcp.meter.readout.color ")
    # Readouts and ticks change ink over the lit and unlit parts of the master.
    for key, color in (("readout.color", "240 241 255 255 40 14 44 255"),
                       ("scale.color.lit", "38 34 67 255 240 250 255 150"),
                       ("scale.color.unlit", "215 217 248 255 28 23 48 128")):
        field = re.escape("set master.mcp.meter." + key)
        text = re.sub(rf"(?m)^({field}(?:\.(?:top|bottom))? )\[.*?\]", rf"\1[{color}]", text)
    for prefix, width in (("mcp", 84), ("master.mcp", 120)):
        anchor = f"set {prefix}.size [{width} 320]"
        if text.count(anchor) != 1:
            raise ValueError(f"Unexpected {prefix} layout")
        # h is the full mixer strip height in WALTER units. Keep 96+ for
        # the fader and 30 below it for readout. Give tall mixers more travel.
        rack = f"""
set marineRack h<300 0 h>552 198 h<328 50 * 0.66 - h 252
set marineGap marineRack{{0}}>0 + 5 marineRack{{0}} 0
set marineY + 114 marineGap{{0}}
set marineRun - - h 144 marineGap{{0}}
set {prefix}.extmixer.mode [1]
set {prefix}.extmixer.position marineRack{{0}}>0 [5 112 {width-10} marineRack{{0}}] [0]
set marineCapY + 112 marineRack{{0}}
custom {prefix}.custom.railCap '' 0 '' 'marine_cap{width}'
set {prefix}.custom.railCap marineRack{{0}}>0 [5 marineCapY{{0}} {width-10} 8] [0]
"""
        # REAPER expands the scroll thumb inward to three times its resting
        # width on hover. Budget the extra width in the text margin.
        for name, margin, bar in (("fxlist", "8 0 7 0", 3), ("fxparm", "3 0 6 0", 2),
                                  ("sendlist", "3 0 3 0", 2)):
            rack += (f"set {prefix}.{name}.font [0 18 0 0 0 0 0 {bar}]\n"
                     f"set {prefix}.{name}.margin [{margin} 0 0 0 2]\n")
        text = text.replace(anchor, anchor + rack)
        pattern = rf"(?m)^set ({re.escape(prefix)}\.(?:meter|volume)) \[(\d+) 114 (\d+) 176 0 0 0 1\]"
        text, count = re.subn(pattern, r"set \1 [\2 marineY{0} \3 marineRun{0}]", text)
        if count != 2:
            raise ValueError(f"Unexpected {prefix} fader geometry")
    # Only parents spend header space on the folder control. Preserve the
    # track name's right edge, the record button and all normal track layouts.
    for anchor, controls in (
        ("front tcp.label", """
set tcp.foldercomp folderstate>0 h<24 [0] [5 3 18 18 0 0 0 0] [0]
set tcp.recarm folderstate>0 w<72 [0] [26 4 20 20 0 0 0 0] .
set tcp.mute folderstate>0 w<182 [0] . .
set tcp.solo folderstate>0 w<182 [0] . .
set tcp.fx folderstate>0 w<120 [0] . .
set tcp.label folderstate>0 w<82 [0] w<120 [50 5 224 20 0 0 1 0] w<182 [50 5 196 20 0 0 1 0] [50 5 152 20 0 0 1 0] .
front tcp.foldercomp"""),
        ("set mcp.size [84 320]", """
set mcp.folder folderstate>0 [7 86 18 18 0 0 0 0] [0]"""),
    ):
        if text.count(anchor) != 1:
            raise ValueError(f"Unexpected folder layout anchor: {anchor}")
        text = text.replace(anchor, anchor + controls)
    return text.encode("utf8")


def elements(night):
    base, line, face, hover, down, idle, on, muted, off = (
        ("#191F34","#46516D","#29344F","#374666","#393C62","#20273C","#80CECC","#E6C896","#DD8DA7")
        if night else
        ("#F0E9F5","#CEC0DF","#FFFAFD","#E6E3FB","#DED8F6","#F7F1FA","#539FBB","#D09B49","#D7658B"))
    for key in ("mcp_extmixbg", "mcp_extmixbgsel", "mcp_mainextmixbg", "mcp_mainextmixbgsel"):
        yield key, Image.new("RGB", (8, 8), base)
    # Close the tops of the two fixed wells just under the moving rack.
    for width, wells in ((84, ((14,30),(47,20))), (120, ((10,34),(45,62)))):
        cap = Image.new("RGBA", (width-10, 8))
        d = ImageDraw.Draw(cap)
        d.rectangle((0,0,width-11,4), "#1F2438" if night else "#FCF8FB")
        for left,span in wells:
            x = left-5
            d.rounded_rectangle((x,5,x+span-1,20),4,"#39435F" if night else "#E5DBEE")
            d.rounded_rectangle((x+1,6,x+span-2,19),3,"#151B2B" if night else "#F4EEF9")
        yield f"marine_cap{width}", cap
    for kind in ("fxlist", "fxparm", "sendlist"):
        yield f"mcp_{kind}_bg", Image.new("RGB", (8, 8), base)
        states = ("norm", "mute", "empty") if kind == "sendlist" else ("norm", "byp", "off", "empty")
        for state in states:
            im = Image.new("RGBA", (34, 56))
            d = ImageDraw.Draw(im)
            for i, fill in enumerate((face, hover, down)):
                y = 1 + i * 18
                d.rectangle((1, y, 32, y+17), base)
                d.rounded_rectangle((1, y, 32, y+16), 3, idle if state=="empty" and i==0 else fill)
                if kind == "fxlist" and state != "empty":
                    d.rectangle((2, y+4, 3, y+12), {"norm":on, "byp":muted, "off":off}[state])
                if i:
                    d.line((6, y+16, 27, y+16), line)
            d.line((0,0,6,0), "#FF00FF")
            d.line((0,0,0,4), "#FF00FF")
            d.line((27,55,33,55), "#FF00FF")
            d.line((33,51,33,55), "#FF00FF")
            yield f"mcp_{kind}_{state}", im


def apply(theme, night):
    out = io.BytesIO()
    meters = meter_images(night)
    controls = {**dict(folder_buttons(night)), **dict(envelope_keys.assets(night))}
    with zipfile.ZipFile(io.BytesIO(theme)) as src, zipfile.ZipFile(out, "w") as dst:
        config, = (p for p in src.namelist() if p.endswith("/rtconfig.txt"))
        root = config.rsplit("/", 1)[0] + "/"
        for entry in src.infolist():
            data = src.read(entry)
            basename = entry.filename.rsplit("/", 1)[-1]
            if basename in meters or entry.filename.removeprefix(root) in controls:
                continue  # Regenerate the native controls once per theme.
            if entry.filename.endswith(".ReaperTheme"):
                # The source ZIP can still contain the original 4.0 palette.
                for key, rgb in meter_colors(night).items():
                    value = str(int.from_bytes(bytes(rgb), "little")).encode()
                    data = re.sub(rb"(?m)^"+key.encode()+rb"=[^\n]*", key.encode()+b"="+value, data)
                # Native BGR and 8-bit blend opacity. Keep low mode bits zero.
                for suffix, dark, light in (("", 0xC99C90, 0xBF879E),
                                            ("_mouseover", 0xE2ABC8, 0xBB749F),
                                            ("_mode", 0x2CE00, 0x2C800),
                                            ("_mouseover_mode", 0x28D00, 0x28D00)):
                    key = ("mcp_list_scrollbar" + suffix).encode()
                    data = re.sub(rb"(?m)^" + key + rb"=[^\n]*\n?", b"", data)
                    data = data.rstrip() + b"\n" + key + b"=" + str(dark if night else light).encode() + b"\n"
            dst.writestr(entry, layout(data) if entry.filename == config else data)
        assets = {key+".png": image for key, image in elements(night)}
        for name, image in {**assets, **meters, **controls}.items():
            path = root + name
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            dst.writestr(zipfile.ZipInfo(path, (2026,12,21,0,0,0)), buf.getvalue(), zipfile.ZIP_DEFLATED)
    return out.getvalue()
