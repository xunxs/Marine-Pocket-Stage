"""One transport key in the existing tour badge slot. No user toolbar changes."""
from io import BytesIO
from math import hypot
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
from PIL import Image, ImageDraw
from stage_art import charm

BEGIN = "; MARINE deck key"
END = "; end deck key"
# Stable REAPER action name for Scripts/MarineVSTAGE/MARINE_Toggle.lua.
# The installer checks it before enabling this first-session fallback.
FALLBACK = "_RS2e825edbb413618c46bd0558c524ef427eb99411"


def strip(text):
    return re.sub(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?", "", text, flags=re.S)


def layout(text, night):
    text = strip(text)
    rules = [BEGIN, 'define_parameter "marineDeckVisible" "Pocket Stage" 0 0 3',
             'set trans.status w<750 [274 8 166 30] trans.status',
             'set trans.bpm.tap w<750 [444 10 38 26] trans.bpm.tap',
             'set trans.bpm.edit w<750 [484 10 64 26] trans.bpm.edit',
             f'set marineKeyX w<807 - w 93 w<1060 654 - w {374 if night else 365}']
    if night:
        # Let the portrait yield to the key when the transport floats at a narrow width.
        for width in (142, 224, 400):
            item = f"trans.custom.marineScene{width}"
            rules.append(f"set {item} w<{1060 if width == 400 else 800 + width} [0] {item}")
    else:
        rules += ["custom trans.custom.deckPortrait '' 0 '' 'marine_deckPortrait'",
                  'set trans.custom.deckPortrait w<1026 [0] [834 1 226 44 1 0 1 0]']
    for active in range(4):
        mode, label = ("hide", "收起掌机") if active % 2 else ("open", "打开掌机")
        command = FALLBACK if active >= 2 else "_MARINEPOCKETSTAGE"
        for width in (146, 86):
            asset = f"marine_{mode}{width}"
            key = f"trans.custom.{asset}_{active}"
            size = "w<807" if width == 146 else "w>806"
            box = f"{size} [0] [marineKeyX{{0}} 7 {width} 32]"
            rules += [f"custom {key} '' '{command}' '{label} / Pocket Stage' '{asset}'",
                      f"set {key} marineDeckVisible=={active} {box} [0]", f"front {key}"]
    rules.append(END)
    return text.rstrip() + "\n" + "\n".join(rules) + "\n"


def lens(d, bounds, night, state, opened, inner=False):
    """Translucent resin. Refract a little colour at the edge, not over the artwork."""
    left, top, right, bottom = bounds
    w, h = right-left, bottom-top
    radius = 4 if inner else 5
    aqua = (85, 226, 246) if night else (78, 205, 238)
    berry = (255, 128, 185) if night else (255, 124, 175)
    lilac = (157, 139, 255) if night else (142, 129, 240)
    shadow = (16, 25, 57) if night else (99, 77, 155)
    white = (240, 253, 255) if night else (255, 255, 255)

    def blend(a, b, gain):
        return tuple(round(c+(k-c)*gain) for c, k in zip(a, b))

    for j in range(h+1):
        t = j/h
        for i in range(w+1):
            # Rounded corners follow the existing pixel silhouette.
            dx = max(radius-min(i, w-i), 0)
            dy = max(radius-min(j, h-j), 0)
            depth = radius-hypot(dx, dy) if dx or dy else min(i, w-i, j, h-j)
            if depth < -.35:
                continue
            u = i/w
            tint = blend(lilac, aqua if (u < .5) != opened else berry, abs(2*u-1))
            # The wide outer lens admits the transport colour through both faces.
            a = (84 if inner else 25) + (25, 55, 12)[state]
            c = blend(tint, white, (.34 if night else .6)*(1-t))
            if inner and abs(i-w//2) <= 20 and 0 < j < h:
                # The heart is still printed at full contrast. The clear window
                # carries the same two colours through from the control wells.
                c = blend((37, 41, 80) if night else white, tint, .06+.22*t*t)
                a = 204 if night else 185
                if j == 1 or j == h-1:
                    c, a = (shadow, 138) if j == 1 else (white, 109)
            elif depth < .65:
                c = blend(tint if state or inner else lilac, shadow, t)
                a = 182 if inner or state else 110
            elif depth < 1.65:
                c, a = blend(white, tint, t), 155 if night else 235
            else:
                # One short reflection and a return line, split by a clear centre.
                gloss = max(0, 1-abs(u+.15*t-.24)*6)**2
                shine = max(0, 1-abs(.21-t)*4)**2
                if state == 2:
                    c, a = blend(c, shadow, .55), a+22
                else:
                    c = blend(c, white, min(1, gloss + .68*shine))
                    a += round((51 if night else 83)*shine+(40 if inner else 64)*gloss)
                    if h-j == 2:
                        c, a = blend(tint, white, .55), 120
            d.point((left+i, top+j), (*c, a))


def key(width, night, opened):
    """The handheld sits on its dock, then rises on the scope's light cone."""
    out = Image.new("RGBA", (width * 3, 32))
    compact = width < 100
    cx = (width-24)//2
    half = 25 if compact else 45
    for i in range(3):
        d = ImageDraw.Draw(out)
        dx = i*width
        x = dx+cx
        active = "#84f2db" if night else "#127d80"
        rose = "#ffa8c4" if night else "#ba426d"
        edge = active if opened else rose
        ink = "#d9d9ff" if night else "#665693"
        lens(d, (dx, 0, dx+width-1, 31), night, i, opened)
        # The screen and the two physical controls are one contiguous target.
        y = (3 if opened else 7) + int(i==2) - int(i==1)
        l, r = x-half, x+half
        rim = edge if opened or i else ("#b5aae9" if night else "#9178b4")
        lens(d, (l, y, r, y+17), night, i, opened, inner=True)
        charm(d,x,y+4,light=not night)
        if not compact:
            d.rectangle((l+10,y+4,l+12,y+13),fill=ink)
            d.rectangle((l+7,y+7,l+15,y+10),fill=ink)
            d.rectangle((l+10,y+8,l+12,y+9),fill=rim)
            for bx,by,c in ((r-15,y+10,rose),(r-8,y+6,"#ffda85" if night else "#bf771b")):
                d.rounded_rectangle((bx-2,by-2,bx+2,by+2),1,fill=c)
        foot = 10 if compact else 16
        if opened or i == 1:
            for sign in (-1,1):
                d.line((x+sign*(half-4),y+18,x+sign*foot,27), "#66859f" if night else "#b1c4d7")
            d.rectangle((x-foot-2,26,x+foot+2,29), fill="#436477" if night else "#b4ebec")
        d.rectangle((x-foot,27,x+foot,28),fill=edge)
        # One pixel-stepped fold symbol, with a lit edge on hover.
        ax = dx+width-14
        d.line((ax-12,7,ax-12,24), (192,198,250,84) if night else (120,105,174,82))
        for j in range(-6,7):
            top = (17-abs(j) if opened else 11+abs(j))+int(i==2)
            d.line((ax+j,top,ax+j,top+2), ink if i else edge)
    return png(out)


def png(out):
    b = BytesIO()
    out.save(b, format="PNG")
    return b.getvalue()


def apply(archive, night):
    output = BytesIO()
    with ZipFile(BytesIO(archive)) as src, ZipFile(output, "w") as dst:
        config, = (n for n in src.namelist() if n.endswith("/rtconfig.txt"))
        root = config.rsplit("/", 1)[0]
        for info in src.infolist():
            if info.filename.startswith((root+"/marine_open", root+"/marine_hide", root+"/marine_deckPortrait")):
                continue
            data = src.read(info)
            if info.filename == config:
                data = layout(data.decode("utf8"), night).encode("utf8")
            elif not night and info.filename == root+"/transport_bg.png":
                from build_theme import transport_plate
                data = png(transport_plate())
            dst.writestr(info, data)
        if not night:
            from build_theme import transport_portrait
            name = root + "/marine_deckPortrait.png"
            dst.writestr(ZipInfo(name, (2026, 12, 24, 0, 0, 0)), png(transport_portrait()), ZIP_DEFLATED)
        for mode in ("open", "hide"):
            for width in (146, 86):
                name = f"{root}/marine_{mode}{width}.png"
                dst.writestr(ZipInfo(name, (2026, 12, 24, 0, 0, 0)), key(width, night, mode=="hide"), ZIP_DEFLATED)
    return output.getvalue()


if __name__ == "__main__":
    for path in (Path(__file__).resolve().parents[2] / "themes").glob("MarinePocketStage*.ReaperThemeZip"):
        path.write_bytes(apply(path.read_bytes(), "_Night" in path.name))
