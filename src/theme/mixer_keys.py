"""Native mixer buttons. Each horizontal strip has three frames at 2x."""
from PIL import Image, ImageDraw

if __package__:
    from . import glass, pxfont
else:
    import glass, pxfont


# A shared pitch keeps the two panels on the same pixel grid. The second
# row fits between the channel sparkles, or just right of the master portrait.
POSITIONS = {
    "mcp": {"recarm": (6, 30), "mute": (31, 30), "solo": (56, 30),
            "fx": (17, 56), "io": (42, 56)},
    "master.mcp": {"mute": (64, 30), "solo": (90, 30),
                   "fx": (64, 56), "io": (89, 56)},
}


def size(action):
    return (24 if action == "io" else 22), 22


# Ink, face, edge and lower lip. Give routing the darkest/lightest ink:
# REAPER can dim the entire I/O plate independently of the mouse frame.
_DAY = {
    "key":        ("#303974", "#EFF4FF", "#8F9CD4", "#757FB6"),
    "io":         ("#101B49", "#F8FBFF", "#8F9CD4", "#757FB6"),
    "mute_on":    ("#FFFFFF", "#554FA3", "#5546A2", "#443B88"),
    "solo_on":    ("#493243", "#FFDA42", "#E6B02D", "#C08B24"),
    "recarm_off": ("#972855", "#FFF0F7", "#E99ABB", "#C66A99"),
    "recarm_on":  ("#631234", "#FF94B8", "#EC6795", "#BB4474"),
    "fx_empty":   ("#574968", "#EFEDF5", "#C8BEDB", "#AFA4C6"),
    "fx_norm":    ("#1A336A", "#A5D5FF", "#689EEB", "#637ABA"),
    "fx_off":     ("#69400F", "#FFE0A1", "#D9A355", "#AD7640"),
}
_NIGHT = {
    "key":        ("#E4EAFF", "#2F3856", "#818BB3", "#141826"),
    "io":         ("#FAFBFF", "#222D49", "#818BB3", "#141826"),
    "mute_on":    ("#282943", "#E0DCFF", "#C1BAF3", "#655F96"),
    "solo_on":    ("#4A2536", "#FFDA70", "#F4C973", "#896839"),
    "recarm_off": ("#FFB2D1", "#472B48", "#B86D97", "#22152C"),
    "recarm_on":  ("#FFF3F8", "#972552", "#F383AF", "#702545"),
    "fx_empty":   ("#C4CDEC", "#2F3650", "#647295", "#141826"),
    "fx_norm":    ("#F5FAFF", "#294F83", "#84BDEE", "#1A305D"),
    "fx_off":     ("#FFE4A2", "#57402E", "#D49D61", "#372738"),
}

# Two-pixel strokes on the logical grid. The narrow I, slash and open
# counter of the O leave a full pixel of air even at native resolution.
_LABELS = {
    "mute": (
        "1100000011",
        "1110000111",
        "1110000111",
        "1111001111",
        "1101111011",
        "1100110011",
        "1100110011",
        "1100000011",
        "1100000011",
        "1100000011",
        "1100000011",
        "1100000011",
    ),
    "solo": (
        "0011111111",
        "0111111111",
        "1110000000",
        "1100000000",
        "1110000000",
        "0111111100",
        "0011111110",
        "0000000111",
        "0000000011",
        "0000000111",
        "1111111110",
        "1111111100",
    ),
    "fx": (
        "1111110011000011",
        "1111110011000011",
        "1100000001100110",
        "1100000001100110",
        "1111100000111100",
        "1111100000111100",
        "1100000001100110",
        "1100000001100110",
        "1100000011000011",
        "1100000011000011",
    ),
    "io": (
        "111100000110011110",
        "111100000110111111",
        "011000001100110011",
        "011000001100110011",
        "011000011000110011",
        "011000011000110011",
        "011000110000110011",
        "011000110000110011",
        "111101100000111111",
        "111101100000011110",
    ),
}


def _symbol(draw, mode, ink, down):
    y = 2 * down
    if mode.startswith("recarm"):
        draw.ellipse((10, 8+y, 33, 31+y), outline=ink, width=4,
                     fill=ink if mode == "recarm_on" else None)
    else:
        action = mode.split("_")[0]
        rows = _LABELS[action]
        w, h = size(action)
        left, top = w - len(rows[0]), h - len(rows) - 2
        for x, row, run in pxfont.glyph_runs(rows):
            a, b = left + 2*x, top+y + 2*row
            draw.rectangle((a, b, a+2*run-1, b+1), ink)
        # Empty, running and bypassed chains remain distinct in greyscale.
        if mode == "fx_norm":
            draw.rectangle((12, 32+y, 31, 35+y), ink)
        elif mode == "fx_off":
            for x in (12, 24):
                draw.rectangle((x, 32+y, x+7, 35+y), ink)


def key(name, night):
    mode = name.removeprefix("mcp_").removesuffix(".png")
    role = "key" if mode in ("mute_off", "solo_off") else mode
    palette = (_NIGHT if night else _DAY)[role]
    w, h = size(mode.split("_")[0])
    strip = Image.new("RGBA", (6*w, 2*h))
    for state in range(3):
        cell, ink = glass.plate((2*w, 2*h), palette, state, night=night)
        _symbol(ImageDraw.Draw(cell), mode, ink, state == 2)
        strip.paste(cell, (state*2*w, 0))
    return strip


def assets(night):
    for mode in ("mute_off", "mute_on", "solo_off", "solo_on", "recarm_off",
                 "recarm_on", "fx_empty", "fx_norm", "fx_off", "io"):
        name = "mcp_" + mode + ".png"
        yield name, key(name, night)
