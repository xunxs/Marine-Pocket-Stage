"""Shared fixed header, bounded native rack and variable fader run for both skins."""
import io
import re
import zipfile

from PIL import Image, ImageDraw


def layout(raw):
    text = raw.decode("utf8")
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
        for name, margin, bar in (("fxlist", "5 0 7 0", 3), ("fxparm", "3 0 6 0", 2),
                                  ("sendlist", "3 0 3 0", 2)):
            rack += (f"set {prefix}.{name}.font [0 18 0 0 0 0 0 {bar}]\n"
                     f"set {prefix}.{name}.margin [{margin} 0 0 0 2]\n")
        text = text.replace(anchor, anchor + rack)
        pattern = rf"(?m)^set ({re.escape(prefix)}\.(?:meter|volume)) \[(\d+) 114 (\d+) 176 0 0 0 1\]"
        text, count = re.subn(pattern, r"set \1 [\2 marineY{0} \3 marineRun{0}]", text)
        if count != 2:
            raise ValueError(f"Unexpected {prefix} fader geometry")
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
                    d.line((3, y+4, 3, y+12), {"norm":on, "byp":muted, "off":off}[state], 2)
                if i:
                    d.line((6, y+16, 27, y+16), line)
            d.line((0,0,6,0), "#FF00FF")
            d.line((0,0,0,4), "#FF00FF")
            d.line((27,55,33,55), "#FF00FF")
            d.line((33,51,33,55), "#FF00FF")
            yield f"mcp_{kind}_{state}", im


def apply(theme, night):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(theme)) as src, zipfile.ZipFile(out, "w") as dst:
        config, = (p for p in src.namelist() if p.endswith("/rtconfig.txt"))
        for entry in src.infolist():
            data = src.read(entry)
            if entry.filename.endswith(".ReaperTheme"):
                # Native BGR and 8-bit blend opacity. Keep low mode bits zero.
                for suffix, dark, light in (("", 0xC99C90, 0xBF879E),
                                            ("_mouseover", 0xE2ABC8, 0xBB749F),
                                            ("_mode", 0x2CE00, 0x2C800),
                                            ("_mouseover_mode", 0x28D00, 0x28D00)):
                    key = ("mcp_list_scrollbar" + suffix).encode()
                    data = re.sub(rb"(?m)^" + key + rb"=[^\n]*\n?", b"", data)
                    data = data.rstrip() + b"\n" + key + b"=" + str(dark if night else light).encode() + b"\n"
            dst.writestr(entry, layout(data) if entry.filename == config else data)
        for key, image in elements(night):
            path = config.rsplit("/", 1)[0] + "/" + key + ".png"
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            dst.writestr(zipfile.ZipInfo(path, (2026,12,21,0,0,0)), buf.getvalue(), zipfile.ZIP_DEFLATED)
    return out.getvalue()
