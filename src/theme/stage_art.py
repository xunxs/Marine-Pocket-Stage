"""Shared pixel sprites & native UI surfaces for MARINE / Pocket Stage 3.1."""
from pathlib import Path
import pxfont

ART = Path(__file__).resolve().parent / 'assets'
WINGS = ART / 'arrange' / 'wings.jpg'


def card_portrait(width, height, night=False):
    """Use the two matching close-ups only in the existing native card slots."""
    from PIL import Image
    name = 'Marine_Night.png' if night else 'Marine_Day.png'
    with Image.open(ART / 'marine_cards' / name) as source:
        # Show the expression on the 2:1 strip, keep the halo on the master.
        span = source.width * height / width
        top = source.height * (0.275 if width == 2*height else 0.015)
        return source.convert('RGB').resize((width, height), Image.Resampling.LANCZOS,
                                            box=(0, top, source.width, top + span))


WHITE = '#fffdfb'
ROSE = '#f579a0'
INK = '#655395'
GOLD = '#ffd55b'

def box(d, x, y, w, h, col, radius=3):
    """Fill pixel corners in whole steps, including very small contact surfaces."""
    d.rounded_rectangle((x, y, x+w-1, y+h-1), radius, fill=col)

def sprite(d, name, x, y, col, size=1):
    if isinstance(col, str):
        from PIL.ImageColor import getrgb
        col = getrgb(col)
    pxfont.draw_sprite(d, name, x, y, size, col)

def txt(d, s, x, y, scale, c, spacing=1):
    from PIL.ImageColor import getrgb
    pxfont.draw(None, d, s, x, y, scale, getrgb(c) if isinstance(c, str) else c, spacing)

# Left primary feathers, drawn outwards from the centre line. Fixed pixel scale.
WING = [
    '.........ooo..',
    '.......oowwo..',
    '.....oowwwso..',
    '...oowwwsso...',
    '.oowwwwsswoo..',
    'owwwsswwwso...',
    'owwwwwssso....',
    '.osssswwwo....',
    '..owwwsso.....',
    '...ooooo......',
]
def wings(d, cx, top, gap=6, scale=1, line='#b5a1cf', shade='#e4daf8', fill=WHITE):
    palette = {'w':fill, 'o':line, 's':shade}
    for y, row in enumerate(WING):
        for x, cell in enumerate(row):
            if cell == '.': continue
            for xx in (cx+(gap+x)*scale, cx-(gap+x+1)*scale):
                yy = top + y*scale
                d.rectangle((xx, yy, xx+scale-1, yy+scale-1), palette[cell])

def charm(d, x, y, scale=1, light=False):
    wings(d,x,y,3,scale,'#bdadd7' if not light else '#9282c9','#eee6ff')
    for dx,dy,c in [(0,1,'#d7668a'),(0,0,'#ff94b0')]:
        sprite(d, 'heart', x-3*scale, y+(2+dy)*scale, c, scale)
    box(d, x-2*scale, y+3*scale, scale, scale, WHITE, 0)
