"""Pocket Stage controls for REAPER's native envelope lanes."""
from math import pi, sin
from PIL import Image, ImageDraw

if __package__:
    from . import glass
else:
    import glass

# The four 20-unit WALTER slots use normal / hover / down horizontal strips.
# Keep param modulation, MIDI learn and bypass latched independently.
KEYS = {"envcp_parammod": ("wave", False), "envcp_parammod_on": ("wave", True),
        "envcp_learn": ("midi", False), "envcp_learn_on": ("midi", True),
        "envcp_bypass_off": ("power", False), "envcp_bypass_on": ("power", True),
        "envcp_hide": ("hide", False)}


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


def key_colors(kind,active,night):
    if active:
        return {
            "wave":  ("#292655","#C3BDFF","#998ADD","#655A9F"),
            "midi":  ("#163D4C","#93EBDC","#54B6AF","#427A93"),
            "power": ("#472937","#FFDC83","#DDA752","#AB7740")
        }[kind]
    if kind=="hide":
        return (("#FFB3D2","#42304A","#AF658F","#231A31") if night else
                ("#992754","#FFF1F7","#E694BA","#C76F9A"))
    return (("#DCE4FF","#2F3856","#7787B5","#141826") if night else
            ("#353C7A","#EFF4FF","#8F9CD4","#757FB6"))


def key(kind, active, night):
    # Preserve the 2px logical inset on all sides. A hover leaves the face
    # neutral so a latched modulation, learn or bypass state is unambiguous.
    colors = key_colors(kind,active,night)
    out = Image.new("RGBA",(120,40))
    for state in range(3):
        cell,ink = glass.plate((32,32),colors,state,night=night)
        pad = Image.new("RGBA",(40,40))
        pad.paste(cell,(4,4))
        glyph(ImageDraw.Draw(pad),kind,ink,state==2)
        out.paste(pad,(state*40,0))
    return out


def lane(night, selected):
    """The track card's ribbon without the TCP-only meter well and pan divider."""
    w,h = 240,52
    canvas = Image.new("RGBA",(w,h), "#141826" if night else "#D9E1F4")
    d = ImageDraw.Draw(canvas)
    edge = ("#EC96B8" if selected else "#414E70") if night else ("#D572A3" if selected else "#AABADF")
    base = ("#29304B" if selected else "#1F2438") if night else ("#F0F6FF" if selected else "#FAFBFF")
    d.rounded_rectangle((1,1,w-2,h-3),6,base,edge,2 if selected else 1)
    left,right = (((45,102,163,255),(44,52,86,245)) if night else
                  ((118,204,255,255),(226,222,255,230)))
    # Leave some native track tint in the ribbon. The body stays quiet.
    for x in range(3,w-3):
        u = max(0,min(1,(x-10)/(w*.66)))
        c = glass.blend(left,right,u*u*(3-2*u))
        for y in range(3+max(0,6-min(x,w-1-x)),22):
            glint = .22 if y==3 else .05*(22-y)/19
            if x+.7*y < 54:
                glint += .045 if night else .14
            d.point((x,y),glass.blend(c[:3],glass.WHITE,glint)+(c[3],))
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
