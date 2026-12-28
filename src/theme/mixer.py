"""Shared fixed header, bounded native rack and variable fader run for both skins."""
import io
import re
import zipfile

from PIL import Image, ImageDraw, ImageColor

if __package__:
    from . import envelope_keys, glass, mixer_keys
else:
    import envelope_keys, glass, mixer_keys


def meter_palette(night):
    # Empty well, stereo divider, four ramp stops, peak hold.
    colors = (("#354767","#18203B","#4AAEED","#54EFF7","#7CB9FF","#FF90C6","#FF86B6")
              if night else
              ("#EFF7FF","#A7BDDD","#3398D8","#28B1E6","#689DED","#FF84B4","#F55186"))
    return tuple(map(ImageColor.getrgb, colors))


def meter_colors(night):
    bed, gap, low, mid, high, top, peak = meter_palette(night)
    # On the master the first colour also sits under the bottom RMS number.
    readout = (142,195,246) if night else (193,222,255)
    return dict(col_vuind1=readout, col_vuind2=mid, col_vuind3=high, col_vuind4=peak,
                col_vubot=low, col_vumid=mid, col_vutop=top, col_vuclip=peak,
                col_vubg=bed, col_vumidi=low, col_vuintcol=gap,
                col_vudoint=(0, 0, 0))


def meter_states(night):
    """Small native state icons fit where REAPER's full mute labels clip."""
    if __package__:
        from . import pxfont
    else:
        import pxfont
    rose, alert, soft, dim = (("#FFADD1","#FFBCA9","#C7D9FF","#FFE390") if night else
                              ("#942454","#A21D48","#465681","#524487"))
    for name, glyph, color in (("mute","M",rose), ("foldermute","M",rose),
                               ("automute","A",alert), ("unsolo","-",soft), ("solodim","D",dim)):
        im = Image.new("RGBA",(18,18))
        d = ImageDraw.Draw(im)
        if glyph == "-":
            d.rounded_rectangle((5,8,12,9),1,fill=color)
        else:
            pxfont.draw(None,d,glyph,4,2,2,ImageColor.getrgb(color))
            if name == "foldermute":
                d.line((4,16,13,16),fill=color)
        yield f"meter_{name}.png", im


def meter_images(night):
    """Native peak and RMS swatches. REAPER controls signal height and hold."""
    bed, gap, low, mid, high, top, peak = meter_palette(night)
    shade = (40,57,88) if night else (218,234,252)
    white, indigo = (255,255,255), (63,71,165)
    rms_colors = (("#699ADF","#73C8F1","#EAA4DD") if night else
                  ("#94D0FA","#7FBCFA","#F1ACD5"))
    rms_low, rms_mid, rms_top = map(ImageColor.getrgb, rms_colors)

    def mix(a,b,t):
        return tuple(round(x+(y-x)*t) for x,y in zip(a,b))

    def ramp(a,b,c,d,v):
        if v < .48:
            return mix(a,b,v/.48)
        if v < .71:
            return mix(b,c,(v-.48)/.23)
        # Ease into pink near the top. Colour follows the position on the
        # native scale, while the clip indicator still belongs to REAPER.
        t = (v-.71)/.29
        return mix(c,d,t*t*(3-2*t))

    # Four 4px off/on pairs share a common light direction. Keep the hue
    # stable on overload so a held peak never recolours the whole channel.
    height = 288
    strip = Image.new("RGB",(32,height))
    rms = strip.copy()
    rms_high = mix(high,rms_mid,.64)
    for y in range(height):
        v = 1-y/(height-1)
        signal = ramp(low,mid,high,top,v)
        average = ramp(rms_low,rms_mid,rms_high,rms_top,v)
        idle = mix(bed,shade,v)
        for u in range(4):
            light = (y+u*9)%170 < 54
            bg = mix(idle,gap,.26) if u == 0 else idle
            if u == 3:
                bg = mix(bg,white,.032 if night else .13)
            if light:
                bg = mix(bg,white,.047 if night else .28)
            if y%48 < 2:
                bg = mix(bg,gap,.32)
            for plane,hue in ((strip,signal),(rms,average)):
                wash = bg if plane is strip else mix(idle,bg,.35)
                if plane is rms and not night:
                    wash = mix(wash,white,.38)
                fg = hue
                if u == 0:
                    fg = mix(fg,white,.115)
                elif u == 3:
                    fg = mix(fg,indigo,.11 if plane is strip else .18)
                if light:
                    fg = mix(fg,white,.10)
                if plane is strip and y%48 < 2:
                    fg = mix(fg,indigo,.11)
                for x in range(u,32,8):
                    plane.putpixel((x,y),wash)
                    plane.putpixel((x+4,y),fg)

    def cap_image(average):
        # The outer RMS columns can reach their reference before a peak
        # clips. Reserve the short berry-coloured cap for peak overload.
        idle = ((54,68,103),(33,42,70)) if night else ((223,239,255),(191,209,246))
        if average:
            lit = (mix(rms_top,top,.68),rms_top)
        elif night:
            # The plus sign can straddle the header boundary. Use light ink
            # over both fields with a brighter two-pixel clip edge.
            lit = ((174,53,106),(142,29,76))
        else:
            lit = ((255,107,157),peak)
        size = 24
        im = Image.new("RGB",(size,size*2))
        for state,(start,end) in enumerate((idle,lit)):
            for y in range(size):
                base = mix(start,end,y/(size-1))
                for x in range(size):
                    col = mix(base,white,.08 if night else .145) if x+.7*y < 14 else base
                    if y == 0:
                        col = mix(col,white,.25)
                    if y == size-1:
                        col = mix(col,indigo,.20)
                    if state and night and not average and (y < 2 or y >= size-2):
                        col = peak
                    im.putpixel((x,y+state*size),col)
        return im

    cap = cap_image(False)
    assets = dict(meter_states(night))
    assets["meter_clip_v_rms2.png"] = cap.crop((0,0,cap.width,cap.height//2))
    for key, image in (("meter_bg_{}",Image.new("RGB",(6,6),gap)),
                       ("meter_strip_{}",strip), ("meter_strip_{}_rms",rms),
                       ("meter_clip_{}",cap), ("meter_clip_{}_rms",cap_image(True))):
        assets[key.format("v")+".png"] = image
        rotation = Image.Transpose.ROTATE_270 if "strip" in key else Image.Transpose.TRANSPOSE
        assets[key.format("h")+".png"] = image.transpose(rotation)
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


def meter_ink(text, night):
    """Set only the master meter inks, including on an already built layout."""
    readout = "240 241 255 255 255 250 253 255" if night else "41 54 98 255 45 12 43 255"
    unlit = "215 227 248 255 28 23 48 128" if night else "46 63 108 255 255 255 255 168"
    signal = "14 28 54 255" if night else "14 28 59 255"
    for key, color in (("readout.color",readout),
                       ("rmsreadout.color",signal),
                       ("scale.color.lit",signal+" 240 250 255 144"),
                       ("scale.color.unlit",unlit)):
        field = re.escape("set master.mcp.meter."+key)
        text = re.sub(rf"(?m)^({field}(?:\.(?:top|bottom))? )\[.*?\]", rf"\1 [{color}]", text)
    return text

def layout(raw, night=False):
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
    text = meter_ink(text,night)
    for prefix, width in (("mcp", 84), ("master.mcp", 120)):
        anchor = f"set {prefix}.size [{width} 320]"
        if text.count(anchor) != 1:
            raise ValueError(f"Unexpected {prefix} layout")
        # Change the native hit boxes, not the label, pan or fader anchors.
        # The rows leave four units above, between and below the buttons.
        for action, (x, y) in mixer_keys.POSITIONS[prefix].items():
            w, h = mixer_keys.size(action)
            field = f"set {prefix}.{action} "
            pattern = rf"(?m)^{re.escape(field)}\[\d+ \d+ \d+ \d+ 0 0 0 0\](?=\r?$)"
            text, count = re.subn(pattern, f"{field}[{x} {y} {w} {h} 0 0 0 0]", text)
            if count != 1:
                raise ValueError(f"Unexpected {prefix}.{action} geometry")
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
set tcp.custom.nameMist folderstate>0 !trackcolor_valid [0] marineLuma{0}<162 w<82 [0] w<120 [30 3 250 24 0 0 1 0] w<182 [30 3 222 24 0 0 1 0] . [0] .
front tcp.foldercomp"""),
        ("set mcp.size [84 320]", """
set mcp.folder folderstate>0 [7 86 18 18 0 0 0 0] [0]"""),
    ):
        if text.count(anchor) != 1:
            raise ValueError(f"Unexpected folder layout anchor: {anchor}")
        text = text.replace(anchor, anchor + controls)
    return text.encode("utf8")


def slot_colors(night):
    # REAPER composites sends_levels behind the name, including its hidden
    # right half when the pan knob is shown. It is a fill, not text ink.
    normal, bypass, offline, send, bar, midi = map(ImageColor.getrgb, (
        ("#D1E4FF","#FFDC98","#FFB6CF","#F5F7FF","#709AD7","#98ECDE") if night else
        ("#38467D","#79500D","#962451","#273867","#72A6E5","#156761")))
    return dict(mcp_fx_normal=normal, mcp_fx_bypassed=bypass, mcp_fx_offlined=offline,
                mcp_fxparm_normal=normal, mcp_fxparm_bypassed=bypass, mcp_fxparm_offlined=offline,
                mcp_sends_normal=send, mcp_sends_levels=bar, mcp_sends_muted=offline, mcp_send_midihw=midi)


def elements(night):
    base, line, face, hover, down, idle, on, muted, off = (
        ("#171E32","#536890","#2C3857","#344667","#2D3860","#1E273E","#80CECC","#E6C896","#DD8DA7")
        if night else
        ("#DEE8FA","#ACBFE5","#F5FAFF","#E1F0FF","#D2E1FA","#EDF4FF","#3379C8","#B77615","#C94377"))
    for key in ("mcp_extmixbg", "mcp_extmixbgsel", "mcp_mainextmixbg", "mcp_mainextmixbgsel"):
        yield key, Image.new("RGB", (8, 8), base)
    # Close the tops of the two fixed wells just under the moving rack.
    for width, wells in ((84, ((14,30),(47,20))), (120, ((10,34),(45,62)))):
        cap = Image.new("RGBA", (width-10, 8))
        d = ImageDraw.Draw(cap)
        d.rectangle((0,0,width-11,4), "#1F2438" if night else "#EEF6FF")
        for left,span in wells:
            x = left-5
            d.rounded_rectangle((x,5,x+span-1,20),4,"#39435F" if night else "#C6D4F1")
            d.rounded_rectangle((x+1,6,x+span-2,19),3,"#151B2B" if night else "#E6F0FF")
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
                empty = state=="empty" and i==0
                tone = ImageColor.getrgb(idle if empty else fill)
                d.rounded_rectangle((1,y,32,y+16),3,tone)
                # The elastic centre stays quiet under native text and knobs.
                # Separate used slots by a short lip. Empty rows sit below it.
                if empty or i==2:
                    d.line((4,y,29,y),glass.blend(tone,ImageColor.getrgb(base),.66))
                else:
                    d.line((4,y,29,y),glass.blend(tone,glass.WHITE,.095 if night else .95))
                    for j in range(1,4):
                        d.line((3,y+j,30,y+j),glass.blend(tone,glass.WHITE,(4-j)*(.013 if night else .14)))
                    d.line((3,y+16,30,y+16),glass.blend(tone,ImageColor.getrgb(line),.41))
                if kind == "fxlist" and state != "empty":
                    d.rectangle((2, y+4, 3, y+12), {"norm":on, "byp":muted, "off":off}[state])
                if i:
                    d.line((4, y+16, 29, y+16), line)
            d.line((0,0,6,0), "#FF00FF")
            d.line((0,0,0,4), "#FF00FF")
            d.line((27,55,33,55), "#FF00FF")
            d.line((33,51,33,55), "#FF00FF")
            yield f"mcp_{kind}_{state}", im


def apply(theme, night):
    out = io.BytesIO()
    meters = meter_images(night)
    controls = {**dict(folder_buttons(night)), **dict(envelope_keys.assets(night)),
                **dict(mixer_keys.assets(night))}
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
            dst.writestr(entry, layout(data, night) if entry.filename == config else data)
        assets = {key+".png": image for key, image in elements(night)}
        for name, image in {**assets, **meters, **controls}.items():
            path = root + name
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            dst.writestr(zipfile.ZipInfo(path, (2026,12,21,0,0,0)), buf.getvalue(), zipfile.ZIP_DEFLATED)
    return out.getvalue()
