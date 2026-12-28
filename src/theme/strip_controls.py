"""Pixel-sized REAPER media item keys and the native scrollbar atlas."""
from PIL import Image, ImageColor, ImageDraw

if __package__:
    from . import pxfont
    from .glass import blend
else:  # build_theme.py can also run directly
    import pxfont
    from glass import blend


# Ink, face, edge and lower lip. A latched key reverses the resting
# light/dark relationship, even at the smallest arrange zoom.
_DAY = {
    "key":  ("#353C7A", "#EFF4FF", "#8F9CD4", "#757FB6"),
    "mute": ("#FFFFFF", "#5852A6", "#5546A2", "#443B88"),
    "on":   ("#FFFFFF", "#A33768", "#992E5B", "#73264D"),
}
_NIGHT = {
    "key":  ("#DCE4FF", "#2F3856", "#7889B6", "#141826"),
    "mute": ("#282943", "#E0DCFF", "#C1BAF3", "#655F96"),
    "on":   ("#551936", "#FFB2D1", "#F383AF", "#913C67"),
}


def _cap(size, role, state, night):
    """One-pixel highlight and lip leave room for 11 pixels of FX lettering."""
    ink, face, edge, foot = map(ImageColor.getrgb, (_NIGHT if night else _DAY)[role])
    down = state == 2
    if state == 1:
        edge = (238, 127, 175)
        face = blend(face, (255, 255, 255), .06 if min(ink) > 150 else .23)
    elif down:
        face = blend(face, foot, .22)
    cap = Image.new("RGBA", (size, size))
    d = ImageDraw.Draw(cap)
    radius = 3 if size == 14 else 4
    end = size - 1
    base = end if down else end - 1
    d.rounded_rectangle((0, 0, end, end), radius, foot)
    d.rounded_rectangle((0, 0, end, base), radius, edge)
    d.rounded_rectangle((1, 1, end-1, base-1), radius-1, face)
    if not down:
        sheen = blend(face, (255, 255, 255), .12 if min(ink) > 150 else .65)
        d.line((radius, 1, end-radius, 1), sheen)
    return cap, ink


def _item_icon(d, kind, active, dy, ink):
    if kind in ("mute", "fx"):
        label = "M" if kind == "mute" else "FX"
        pxfont.draw(None, d, label, (14-pxfont.measure(label))//2, 3+dy, 1, ink)
    elif kind == "note":
        pxfont.draw_sprite(d, "note", 3, 3+dy, 1, ink)
    elif kind == "lock":
        d.arc((4, 2+dy, 9, 9+dy), 180, 350 if active else 275, ink)
        d.rounded_rectangle((3, 6+dy, 10, 10+dy), 1, ink)
    else:
        d.line((2, 9+dy, 5, 5+dy, 9, 8+dy, 11, 4+dy), ink)
        d.rectangle((4, 4+dy, 6, 6+dy), ink)


def item_buttons(night: bool) -> dict[str, Image.Image]:
    """The two native resolutions share exactly the same ink and state."""
    result = {}
    for kind in ("mute", "fx", "note", "env", "lock"):
        for active in (False, True):
            name = f"item_{kind}_{'on' if active else 'off'}"
            role = ("mute" if kind == "mute" else "on") if active else "key"
            strip = Image.new("RGBA", (42, 14))
            for state in range(3):
                cap, ink = _cap(14, role, state, night)
                _item_icon(ImageDraw.Draw(cap), kind, active, int(state == 2), ink)
                strip.paste(cap, (state*14, 0))
            result[name+".png"] = strip
            result[name+"_hidpi.png"] = strip.resize((84, 28), Image.Resampling.NEAREST)
    return result


def _scroll_icon(d, index, ink):
    # Each 15px key sits one pixel inside its 17px native cell.
    if index < 4:
        for k in range(-3, 4):
            a = abs(k)-1
            dx, dy = ((k, a), (a, k), (-a, k), (k, -a))[index]
            x, y = 7+dx, 7+dy
            d.line((x, y, x+int(index in (1, 2)), y+int(index in (0, 3))), ink)
    else:
        d.line((4, 7, 10, 7), ink)
        if index == 4:
            d.line((7, 4, 7, 10), ink)


def scrollbar(night: bool) -> Image.Image:
    """REAPER stretches the long flats on either side of each fixed heart."""
    groove, hot = ("#1C2338", "#33283F") if night else ("#E6EBF8", "#F7E4EF")
    # Face, rim and centre grip for normal, hover and held.
    thumbs = (
        (("#4B608E", "#8192BB", "#F4F6FF"),
         ("#8B466F", "#DD86AB", "#FFF1F8"),
         ("#70345A", "#C46F98", "#FFF1F8")) if night else
        (("#A8C6F6", "#697DBB", "#30396F"),
         ("#FFB8D1", "#C76593", "#792047"),
         ("#E99BBC", "#A74876", "#641337"))
    )
    atlas = Image.new("RGBA", (204, 238), groove)
    d = ImageDraw.Draw(atlas)
    d.rectangle((0, 17, 203, 33), hot)
    d.rectangle((187, 37, 203, 237), hot)
    for state, (face, rim, ink) in enumerate(thumbs):
        shine = blend(ImageColor.getrgb(face), (255, 255, 255), .22 if night else .65)
        for x, y, w, h in ((2, 40+17*state, 163, 11), (3+17*state, 93, 11, 143)):
            d.rounded_rectangle((x, y, x+w-1, y+h-1), 4, rim)
            d.rounded_rectangle((x+1, y+1, x+w-2, y+h-2), 3, face)
            if state != 2:
                if w > h:
                    d.line((x+4, y+1, x+w-5, y+1), shine)
                else:
                    d.line((x+1, y+4, x+1, y+h-5), shine)
            pxfont.draw_sprite(d, "heart", x+w//2-3, y+h//2-3, 1, ImageColor.getrgb(ink))
        for index in range(6):
            cap, text = _cap(15, "on" if state == 2 else "key", state, night)
            _scroll_icon(ImageDraw.Draw(cap), index, text)
            atlas.paste(cap, (117+17*state, 122+20*index), cap)

    # Internal one-pixel stretch guides, including the two 13px grip spans.
    for start, end in ((0, 13), (190, 203)):
        d.line((start, 35, end, 35), "#FF00FF")
    for start, end in ((0, 11), (77, 89), (155, 166)):
        d.line((start, 89, end, 89), "#FF00FF")
    for start, end in ((37, 50), (224, 237)):
        d.line((168, start, 168, end), "#FF00FF")
    for start, end in ((91, 102), (158, 170), (226, 237)):
        d.line((52, start, 52, end), "#FF00FF")
    return atlas
