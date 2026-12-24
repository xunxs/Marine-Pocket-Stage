"""Pocket Stage controls for REAPER's native envelope lanes."""
from math import pi, sin
from PIL import Image, ImageDraw

# The four 20-unit WALTER slots use normal / hover / down horizontal strips.
# Keep param modulation, MIDI learn and bypass latched independently.
KEYS = {"envcp_parammod": ("wave", False), "envcp_parammod_on": ("wave", True),
        "envcp_learn": ("midi", False), "envcp_learn_on": ("midi", True),
        "envcp_bypass_off": ("power", False), "envcp_bypass_on": ("power", True),
        "envcp_hide": ("hide", False)}


def mix(a, b, t):
    return tuple(round(x+(y-x)*t) for x, y in zip(a, b))


def glyph(d, kind, ink, pressed):
    # WALTER's default envelope layout scales the root strip even at 150%.
    # Draw a single 2x master so a thin stem survives at 100%, too.
    y = 2 * pressed
    if kind == "wave":
        for x in range(9,31):
            v = round(19+6*sin(pi*(x-19.5)/10.5))+y
            d.line((x,v-1,x,v+2),ink)
    elif kind == "midi":
        # Four white keys, C# and D#. The gap before F distinguishes this
        # silhouette from a three-column menu at 16 logical pixels.
        d.rounded_rectangle((8,11+y,31,28+y),2,outline=ink,width=2)
        for x in (14,19,24):
            d.line((x,13+y,x,27+y),ink,2)
        for x in (14,19):
            d.rectangle((x-1,12+y,x+2,21+y),fill=ink)
    elif kind == "power":
        d.arc((10,11+y,29,30+y),-52,232,ink,3)
        d.rectangle((18,9+y,21,20+y),fill=ink)
    else:
        for x in (13,26):
            d.line((x,13+y,39-x,26+y),ink,3)


def key(kind, active, night):
    size = 40
    out = Image.new("RGBA",(3*size,size))
    tint = {"wave": (192,177,255), "midi": (131,237,213),
            "power": (255,207,122), "hide": (255,154,184)}[kind]
    rim, face, ink = (((126,138,185),(43,52,82),(206,215,251)) if night else
                      ((168,149,199),(255,249,255),(91,76,145)))
    dark = (51,43,79)
    for state in range(3):
        pressed = int(state==2)
        inset = 4
        last = size-1-inset
        pad = Image.new("RGBA",(size,size))
        d = ImageDraw.Draw(pad)
        radius = 6
        lit = active or state>0
        # Resting surfaces catch just the top edge. A latched key gets a
        # filled cap and a coloured lower lip, visible even without hover.
        tone = mix(face,tint,.11 if kind=="hide" else .035)
        border = rim
        text = ((255,167,198) if night else (174,71,120)) if kind=="hide" else ink
        if active:
            tone = mix(tint,(255,255,255),.25 if state==1 else .04)
            border = mix(tint,dark,.45 if not night else .14)
            text = dark
        elif lit:
            tone = mix(tint,(255,255,255),.42 if not night else .06)
            border = mix(tint,dark,.34 if not night else .08)
            text = dark
        if pressed:
            tone = mix(tone,dark,.16)
        d.rounded_rectangle((inset,inset,last,last),radius, (*border,255 if lit else 156))
        d.rounded_rectangle((inset+2,inset+2,last-2,last-2),radius-2,(*tone,255 if lit else 202))
        sheen = mix(tone,(255,255,255),.54 if lit or not night else .23)
        d.line((inset+radius,inset+2,last-radius,inset+2),border if pressed else sheen,2)
        d.line((inset+radius,last-3,last-radius,last-3),mix(tone,border,.7 if active else .32),2)
        glyph(d,kind,text,pressed)
        out.alpha_composite(pad,(state*size,0))
    return out


def lane(night, selected):
    """The track card's ribbon without the TCP-only meter well and pan divider."""
    w,h = 240,52
    canvas = Image.new("RGBA",(w,h), "#141826" if night else "#E4DAE9")
    d = ImageDraw.Draw(canvas)
    edge = ("#EC96B8" if selected else "#444F71") if night else ("#B77BAC" if selected else "#C6B4D9")
    base = ("#292F48" if selected else "#1F2438") if night else ("#FFF8F6" if selected else "#FCF9FE")
    d.rounded_rectangle((1,1,w-2,h-3),6,base,edge,2 if selected else 1)
    left, right = (((46,104,164,255),(49,54,86,237)) if night else
                   ((111,198,255,255),(239,228,254,199)))
    # Leave some native track tint in the ribbon. The body stays quiet.
    for x in range(3,w-3):
        u = max(0,min(1,(x-10)/(w*.66)))
        c = mix(left,right,u*u*(3-2*u))
        for y in range(3+max(0,6-min(x,w-1-x)),22):
            glint = .32 if y==3 else .07*(22-y)/19
            glint += (.06 if night else .18)*max(0,1-abs(x+.84*y-87)/16)
            d.point((x,y),mix(c[:3],(255,255,255),glint)+(c[3],))
    d.line((4,22,w-5,22),"#151C32" if night else "#FFFFFF")
    if selected:
        d.line((6,7,6,18),"#FFDA71" if night else "#FFF0A2",2)
    # Fixed corners and header, freely stretchable lane body.
    for line in ((0,0,12,0),(0,0,0,23),(w-13,h-1,w-1,h-1),(w-1,h-8,w-1,h-1)):
        d.line(line,"#FF00FF")
    return canvas


def assets(night):
    yield "envcp_bg.png",lane(night,False)
    yield "envcp_bgsel.png",lane(night,True)
    for name,(kind,active) in KEYS.items():
        yield name+".png",key(kind,active,night)
