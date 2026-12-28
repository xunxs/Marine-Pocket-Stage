"""Small, bounded specular highlights for Pocket Stage's native UI generator.
Source-over arithmetic keeps the dynamic track-colour layer underneath the glass.
All highlights go on before text, glyphs, meters and nine-slice guides.
"""
import math
from functools import lru_cache

WHITE=(255,255,255)
FROST=(134,213,255)
BLUSH=(255,159,202)
LILAC=(166,150,232)

def light(im,x,y,rgb,a):
    if a<=0: return
    r,g,b,v=im.getpixel((x,y))
    k=v*(1-a)/255
    out=a+k
    im.putpixel((x,y),tuple(round((src*a+dst*k)/out) for src,dst in zip(rgb,(r,g,b)))+(round(out*255),))

def streak(d,half):
    return max(0,1-abs(d)/half)**1.4

def blend(a,b,t):
    t=max(0,min(1,t))
    return tuple(round(u+(v-u)*t) for u,v in zip(a,b))

def title(im, tcp=False, selected=False, master=False):
    """Sky-blue planes over REAPER's track tint. Keep the name field quiet."""
    w, h = im.size
    start = 2 if tcp else 3
    end = w-26 if tcp else w-4
    for x in range(start, end):
        u = max(0, min(1, (x-10)/(w-42)))
        hue = blend((102,213,255), (168,191,255), u*1.5)
        for y in range(start, 29 if tcp else 27):
            alpha = im.getpixel((x,y))[3]
            if not alpha:
                continue
            if tcp and (y == 2 or x == 2):
                rim = (blend((80,157,235),(239,104,159),u) if selected else
                       blend((104,180,239),(186,164,238),u))
                im.putpixel((x,y), (*rim,alpha))
                continue
            color = hue if tcp else blend(hue, WHITE, .42)
            if master:
                color = blend((168,191,255), WHITE, .32+y/126)
            if y == start+1:
                color = blend(color, WHITE, .68)
            color = blend(color, WHITE, .12*(1-y/28))
            q = (x + y*.74)/(1 if tcp else .62)
            if q < 42:
                color = blend(color, (75,157,255), .17)
            elif q < 75:
                color = blend(color, WHITE, .27)
            elif q < 94:
                color = blend(color, WHITE, .05)
            if q < 138 and x-y*.74 > 68:
                color = blend(color, (100,99,213), .085)
            if not tcp and not master and y >= 5:
                # Dark custom colours still need a light field under the name.
                # Reveal their full hue in the dedicated ribbon over the label.
                alpha = round((221 if selected else 210) - 27*x/w)
                if selected:
                    color = blend(color, WHITE, .30)
            im.putpixel((x,y), (*color,alpha))

    # The shaded regions stop before the elastic middle of the nine-slice.
    # A single lower seam separates adjacent cards, without a cast shadow.
    bottom = h-7 if tcp else h-9
    for y in range(29,bottom):
        u = min(1,(y-29)/(32 if tcp else 82))
        for x in range(4,w-5):
            if y >= bottom-3 and min(x-4,w-6-x) < 3:
                continue
            color = blend(WHITE,(238,246,255),u)
            if selected:
                color = blend(color,(254,253,255),.42)
            if tcp:
                if y == 30:
                    color = (229,235,251)
                if x+y*.72 < 98:
                    color = blend(color,(154,207,248),.115)
                if x-y*.72 < 14:
                    color = blend(color,(182,218,254),.13)
                if 10 < x < w-30:
                    if y == 58: color = (206,220,242)
                    if y == 59: color = WHITE
            im.putpixel((x,y), (*color,255))
    if tcp:
        for y in range(30,h-9):
            if not selected:
                for x, c in ((2,(104,180,239)),(w-3,(186,164,238))):
                    im.putpixel((x,y),(*c,im.getpixel((x,y))[3]))
        for x in range(8,w-9):
            im.putpixel((x,bottom), (*WHITE,255))
            rim = (blend((77,154,232),(241,111,170),x/w) if selected else
                   blend((104,180,239),(186,164,238),x/w))
            im.putpixel((x,h-6), (*rim,255))
    for x in range(8,w-9):
        im.putpixel((x,h-5 if tcp else h-6),(144,159,198,255))
        im.putpixel((x,h-4 if tcp else h-5),(186,199,227,255))


def well(im,x,y,w,h):
    """A pale floor, one recessed edge and no texture in the stretch band."""
    for u in range(w):
        for v in range(h):
            if min(v,h-v-1)<3 and min(u,w-u-1)<3:
                continue
            depth = .22 if min(u,v)==0 else .08 if min(u,v)==1 else 0
            c = blend((230,240,255),(148,157,195),depth)
            im.putpixel((x+u,y+v), (*c,255))


def readout(im, *, night=False, gold=False, recessed=False):
    """A quiet numerical field. Only the fixed edges are lit on a 9-slice."""
    from PIL import ImageDraw
    if gold:
        rim, floor, edge = (((149,110,81),(64,48,63),(252,203,136)) if night else
                            ((220,166,72),(255,241,192),(255,255,247)))
    elif night:
        rim, floor, edge = (80,97,139), (34,44,70), (138,170,221)
    else:
        rim, floor, edge = (157,182,226), (231,243,255), WHITE
    if recessed:
        floor = (23,32,54) if night else (248,251,255)
    d = ImageDraw.Draw(im)
    w,h = im.size
    d.rounded_rectangle((1,1,w-2,h-2),4,fill=rim)
    d.rounded_rectangle((2,2,w-3,h-3),3,fill=floor)
    for y,amount in ((2,.34),(3,.14),(4,.05),(h-5,.10),(h-4,.17),(h-3,.32 if night else 1)):
        d.line((4,y,w-5,y),fill=blend(floor,rim if y<6 else edge,amount))
    d.line((2,5,2,h-6),blend(floor,rim,.19))


# The main and MIDI toolbars have the same key spacing, light and press depth.
def toolbar_palette(night):
    if night:
        return {'tool': ('#D9E6FF','#293654','#607598','#0E1425'),
                'on': ('#FFF3FA','#71314E','#CE79A1','#4A1D37')}
    return {'tool': ('#394B88','#D9E8FF','#9EB5DE','#7F96C5'),
            'on': ('#771640','#FFBDDA','#E576A1','#D85E93')}


def _key_shell(size, pad, radius, line, lip, edge, foot):
    """Use the same stepped corners on the face, outline and lower edge."""
    from PIL import Image, ImageDraw
    w, h = size
    right, bottom = w-1-pad, h-1-pad
    key = Image.new('RGBA', size)
    d = ImageDraw.Draw(key)
    d.rounded_rectangle((pad, pad, right, bottom), radius, fill=foot)
    d.rounded_rectangle((pad, pad, right, bottom-lip), radius, fill=edge)
    mask = Image.new('L', size)
    ImageDraw.Draw(mask).rounded_rectangle(
        (pad+line, pad+line, right-line, bottom-lip-line), radius-line, fill=255)
    return key, mask


@lru_cache(maxsize=36)
def _toolbar_face(side, colors, state, night):
    """One thin edge above a cool face. Pink toggles sit in a shallow well."""
    from PIL import ImageColor
    ink, face, edge, foot = map(ImageColor.getrgb, colors)
    pad, radius = round(side/15), round(side/6)
    line = 2 if side >= 60 else 1
    end = side - pad - 1
    on = colors == toolbar_palette(night)['on']
    down = state == 2
    inset = on or down
    lip = 0 if inset else (side+15)//30
    if state == 1:
        highlight = BLUSH if on else FROST
        edge = blend(edge, highlight if night else ink, .52 if night else .27)
    if down:
        edge = blend(edge, foot, .55)
    image, mask = _key_shell((side, side), pad, radius, line, lip, edge, foot)
    start, stop = pad+line, end-line
    # Keep the diagonal plane quiet. Reserve the darker edge for contact.
    top = blend(face, WHITE, .10 if night else .84)
    if on:
        top = blend(face, BLUSH if night else WHITE, .22 if night else .46)
    if down:
        top, face = blend(face, foot, .39), blend(face, edge, .16)
    rim_tint = .53 if inset else (.15 if night else .75)
    for y in range(start, stop-lip+1):
        v = (y-start)/(stop-lip-start)
        row = blend(top, face, v)
        if state == 1:
            row = blend(row, WHITE, .044 if night else .18)
        for x in range(start, stop+1):
            if not mask.getpixel((x, y)):
                continue
            u = (x-start)/(stop-start)
            tone = row
            if y < start+line:
                tone = blend(row, foot if inset else WHITE, rim_tint)
            elif inset and y > stop-line:
                tone = blend(row, WHITE, .19 if night else .53)
            elif not inset and y == stop-lip:
                tone = blend(row, edge, .17)
            elif not down:
                if u + .56*v < .44:
                    tone = blend(tone, WHITE, .040 if night else .24)
                elif u + .56*v > 1.18:
                    tone = blend(tone, edge, .087 if night else .12)
            image.putpixel((x, y), (*tone, 255))
    return image, ink


def toolbar_strip(glyph, dpi, night, active, *, latched_glyph=None):
    from PIL import Image
    palette = toolbar_palette(night)
    colors = palette['on' if active else 'tool']
    side = 30*dpi//100
    strip = Image.new('RGBA', (side*3,side))
    overlay = glyph.resize((side,side), Image.Resampling.NEAREST)
    for state in range(3):
        if state == 2 and latched_glyph is not None:
            colors = palette['on']
            overlay = latched_glyph.resize((side,side), Image.Resampling.NEAREST)
        cell, _ = plate((side,side), colors, state, toolbar=True, night=night)
        shift = 1 if state == 2 else (0 if active else -1)
        cell.alpha_composite(overlay, (0,shift))
        strip.paste(cell,(state*side,0))
    return strip


def key(im,inset=0,pressed=False,hover=False):
    """Rim and soft arc under the icon. Never touch the exterior outline."""
    w,h=im.size
    left=inset+1
    right=w-left-1
    bottom=h-left-1
    if h==20 and inset==0:
        # The glyph carries the contrast. The key surface is almost flat.
        for x in range(2,w-2):
            for y in range(2,h-2):
                if pressed:
                    light(im,x,y,(126,104,166),.09*max(0,1-(y-2)/5))
                else:
                    light(im,x,y,WHITE,(.16 if hover else .095)*streak(x+.78*y-11,8))
                    light(im,x,y,LILAC,.062*y/h)
        return
    if pressed:
        for x in range(left+3,right-2): light(im,x,bottom-1,WHITE,.30)
        return
    for x in range(left+2,right-1):
        t=(x-left)/(right-left)
        light(im,x,left,WHITE,.68)
        light(im,x,left+1,FROST,.24 if not hover else .30)
        edge=left+round(h*(.27+.09*math.cos(3.4*t)))
        for y in range(left+2,bottom-1):
            # Pearl enamel, one broad reflection that breaks just above the text.
            glow=.13 if y<=edge else 0
            if y==edge: glow+=.06
            if y>edge:
                mix=(y-edge)/(bottom-edge)
                light(im,x,y,LILAC,.18*mix*(.45+.55*t))
                light(im,x,y,BLUSH,.09*mix*(1-t))
            light(im,x,y,WHITE,glow+.04*hover)
        light(im,x,bottom-1,BLUSH,.19)
        light(im,x,bottom,WHITE,.16)
    for y in range(left+3,bottom-2):
        light(im,left,y,WHITE,.68)
        light(im,left+1,y,FROST,.22)
        light(im,right-1,y,BLUSH,.18)
        if hover: light(im,right,y,WHITE,.55)

def plate(size, colors, state, *, toolbar=False, transport=False, night=False):
    """One short lip and two matte planes inside the original key outline."""
    from PIL import ImageColor
    w, h = size
    if toolbar:
        # The caller stamps its own icon. Never paint into the shared face.
        key, ink = _toolbar_face(h, tuple(colors), state, night)
        return key.copy(), ink
    ink, face, edge, foot = map(ImageColor.getrgb, colors)
    # Transport strips are 1x assets, unlike the 2x track and envelope keys.
    radius = round(h/6) if transport else 8
    stroke = 1 if transport else 2
    lip = 0 if state == 2 else (2 if transport else 3)
    key, mask = _key_shell(size, 0, radius, stroke, lip,
                           edge if state == 0 else (238, 127, 175), foot)
    right, bottom = w-1, h-1

    # Keep light ink on a dark surface even during hover.
    dark = min(ink) > 150
    cool = night or dark
    top = blend(face, WHITE, .07 if cool else .11 if min(face) < 210 else .52)
    inset = stroke
    for y in range(inset, bottom-lip-stroke+1):
        tone = blend(top, face, y/(bottom-lip))
        if state == 1:
            tone = blend(tone, WHITE, .037 if dark else .20)
        elif state == 2:
            tone = blend(tone, foot, .20)
        for x in range(inset, right-stroke+1):
            if not mask.getpixel((x,y)):
                continue
            value = tone
            if y == inset:
                value = blend(tone, WHITE, .115 if cool else .55)
            elif x + .55*y < w*.47:
                value = blend(tone, WHITE, .048 if cool else .25)
            elif x + .55*y > w*1.04:
                value = blend(tone, foot, .11)
            key.putpixel((x,y), (*value, 255))
    return key, ink

def rail(im, vertical, night=False):
    """Same six-pixel groove in either orientation, including both end caps."""
    for j, weight in enumerate((0,.62,.94,1,1,.43)):
        color = (blend((55,68,105),(128,155,204),weight) if night else
                 blend((146,159,206),(193,217,251),weight))
        start = (4,3,2,2,3,4)[j]
        length = im.height if vertical else im.width
        for p in range(start,length-start):
            im.putpixel((8+j,p) if vertical else (p,6+j), (*color,255))


def thumb(im, gold=False, night=False):
    """Short edge beneath the grip. The caller adds the existing heart."""
    w,h = im.size
    if gold:
        top,foot,edge = (255,226,103),(255,173,51),(203,133,37)
    elif night:
        top,foot,edge = (244,156,186),(224,104,154),(176,72,118)
    else:
        top,foot,edge = (255,148,185),(255,81,141),(204,82,127)
    for y in range(1,h-2):
        c = blend(top,foot,(y-1)/(h-4))
        if y == 1:
            c = blend(c,WHITE,.44)
        if y == h-3:
            c = blend(c,edge,.65)
        edge_color = blend(c,(221,113,34) if gold else (177,25,100),.12)
        for x in range(1,w-1):
            if x in (1,w-2) and y in (1,h-3):
                continue
            tone = edge_color if x+.58*y > w*.95 else c
            im.putpixel((x,y),(*tone,255))
    for x in range(3,w-3):
        im.putpixel((x,h-2),(*edge,255))
        im.putpixel((x,h-1),(101,67,119,86))

def item(im):
    """Diffuse a flat reflection over the track colour. Keep note-row RGBA exact."""
    w,h=im.size
    # These exact, opaque inner edges also key the optional wallpaper reflection.
    line=(249,248,254,255)
    for x in range(2,w-2):
        side=min(x-2,w-x-3)
        if side>=4: im.putpixel((x,2),line)
        for y in range(3,h-2):
            if min(y-2,h-3-y)<3 and side<3: continue
            # REAPER paints the stretchable centre with a single colour.
            # A diffused diagonal highlight ends inside the fixed margins.
            if y<21:
                ray=x+.86*y
                glow=.168*streak(ray-31,17)+.083*streak(ray-49,5)
                light(im,x,y,WHITE,min(.235,.15*(21-y)/18+glow*min(1,(21-y)/9)))
                if y==3: light(im,x,y,WHITE,.08)
            depth=h-2-y
            if depth<8:
                light(im,x,y,(116,88,163),.068*(8-depth)/7)
            if depth==1:
                light(im,x,y,WHITE,.28)
            if side<3:
                light(im,x,y,WHITE,(.38,.12,.045)[side])
