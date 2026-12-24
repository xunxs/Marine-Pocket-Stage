# -*- coding: utf-8 -*-
"""MARINE // POCKET STAGE 3.1 — native REAPER 7 pixel theme and WALTER layout."""
import os, sys, math, zipfile
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
import pxfont
import pan_dial
import glass
from stage_art import box, sprite, charm, wings, txt, WINGS, ART

OUT = os.path.join(ROOT, 'build', 'theme')
UI = os.path.join(OUT, 'MarinePocketStage')
PREV = os.path.join(ROOT, 'build', 'previews')
os.makedirs(UI, exist_ok=True)
os.makedirs(PREV, exist_ok=True)

# ----------------------------------------------------------------- palette (RGBA)
INK       = (74, 59, 87, 255)      # #4A3B57 soft deep plum-berry
PLUM      = (97, 74, 123, 255)   # #7B6482 muted mauve
RASPBERRY = (162, 68, 106, 255)    # #A2446A warm berry

BORDER_LAV  = (201, 185, 214, 255) # #C9B9D6 main soft frame
BORDER_ROSE = (216, 178, 196, 255) # #D8B2C4 soft dusty rose border
BORDER_MAUVE= (182, 165, 198, 255) # #B6A5C6 soft mauve border
BORDER_THUMB= (219, 124, 158, 255) # #DB7C9E fader thumb edge
BORDER_GOLD = (221, 173, 61, 255)  # #DDAD3D master thumb edge
HAIRLINE    = (227, 212, 228, 255) # #E3D4E4 subtle divider

PINK    = (243, 154, 177, 255)
PINK_L  = (250, 192, 208, 255)
PINK_LL = (252, 224, 232, 255)
PINK_HDR= (248, 227, 235, 255)     # #F8E3EB soft blush header
PINK_D  = (224, 130, 158, 255)
PINK_DD = (196, 102, 134, 255)

CREAM   = (249, 242, 244, 255)     # #F9F2F4
CREAM_L = (253, 250, 251, 255)     # #FDFAFB
CREAM_D = (239, 229, 235, 255)     # #EFE5EB
WHITE   = (255, 253, 252, 255)

LAV     = (201, 185, 214, 255)
LAV_HDR = (236, 229, 248, 255)     # #ECE5F8 soft lavender selected header
LAV_D   = (166, 148, 184, 255)
PERI    = (176, 174, 236, 255)
PERI_HDR= (226, 224, 248, 255)     # #E2E0F8 master header
INDIGO  = (99, 101, 166, 255)      # #6365A6
INDIGO_L= (142, 144, 208, 255)
INDIGO_D= (78, 76, 132, 255)

YELLOW  = (248, 206, 34, 255)      # #F8CE22 accent only!
YELLOW_S= (248, 216, 84, 255)      # #F8D854 softer yellow for caps/meters
YELLOW_L= (255, 240, 170, 255)
YELLOW_D= (206, 164, 52, 255)

MIST    = (214, 220, 248, 255)
MINT    = (140, 235, 209, 255)     # #8CEBD1
TEAL    = (110, 212, 194, 255)     # #6ED4C2
ITEM_BG = (58, 51, 92, 255)        # #3A335C soft deep berry-indigo
ITEM_SEL= (71, 63, 114, 255)       # #473F72
ITEM_BD = (142, 128, 186, 255)     # #8E80BA
LCDBG   = (58, 51, 92, 255)        # #3A335C soft deep berry-indigo
GROOVE  = (220, 208, 230, 255)     # #DCD0E6 fader recessed track
GROOVE_S= (191, 174, 208, 255)     # #BFAED0 top/left inner shadow
MAGENTA = (255, 0, 255, 255)


def R(d, x, y, w, h, c):
    if w <= 0 or h <= 0: return
    d.rectangle([x, y, x + w - 1, y + h - 1], fill=c)

def FR(d, x, y, w, h, c, t=1):
    R(d, x, y, w, t, c); R(d, x, y + h - t, w, t, c); R(d, x, y, t, h, c); R(d, x + w - t, y, t, h, c)

def guides(im, L=0, R_=0, T=0, B=0):
    """REAPER pink stretch guides (strictly 1px pure #FF00FF)."""
    W, H = im.size
    px = im.load()
    for x in range(0, L): px[x, 0] = MAGENTA
    for x in range(W - R_, W): px[x, H - 1] = MAGENTA
    for y in range(0, T): px[0, y] = MAGENTA
    for y in range(H - B, H): px[W - 1, y] = MAGENTA
    return im

def new(w, h, bg=(0, 0, 0, 0)):
    im = Image.new('RGBA', (w, h), bg)
    return im, ImageDraw.Draw(im)

def save(im, name):
    p = os.path.join(UI, name)
    im.save(p)
    return p

def ring(d, cx, cy, r, ink, hole=None):
    for dy in range(-r, r + 1):
        oh = int(math.sqrt(max(0, r * r - dy * dy)) + 0.5)
        ih = int(math.sqrt(max(0, (r - 1) * (r - 1) - dy * dy)) + 0.5) if r > 1 else -1
        if ih < 0:
            R(d, cx - oh, cy + dy, 2 * oh + 1, 1, ink)
        else:
            R(d, cx - oh, cy + dy, oh - ih, 1, ink)
            R(d, cx + ih + 1, cy + dy, oh - ih, 1, ink)

def disc(d, cx, cy, r, ink):
    for dy in range(-r, r + 1):
        oh = int(math.sqrt(max(0, r * r - dy * dy)) + 0.5)
        R(d, cx - oh, cy + dy, 2 * oh + 1, 1, ink)

# Native panel surfaces. Pink guides protect motifs through REAPER's 9-slice scaling.
def shell(w, h, sel=False, master=False):
    im, d = new(w,h)
    box(d,3,4,w-4,h-5,'#bfacd2',6)
    box(d,1,1,w-3,h-5,'#997ac0' if sel else '#bcacce',6)
    box(d,2,2,w-5,h-7,'#fffdfc',5)
    box(d,3,4,w-7,h-10,'#fff7ed' if sel else '#f9f4fb',4)
    box(d,6,h-8,w-13,2,'#f8c9b6' if sel else '#e4d9f2',1)
    if master:
        box(d,3,3,w-7,24,'#dcd8ff',4)
    else:
        box(d,3,3,w-7,24,(255,253,254,145 if sel else 126),4)
        R(d,7,2,w-15,3,YELLOW if sel else (255,255,255,8))
    R(d,5,5,w-12,1,WHITE)
    R(d,5,27,w-12,1,'#c9badb')
    R(d,5,28,w-12,1,WHITE)
    return im,d

def build_tcp_classic(sel=False):
    w,h=300,94
    im,d=shell(w,h,sel)
    box(d,3,6,5,h-15,(255,255,255,12),2)
    if sel:
        box(d,3,6,5,20,'#ffca50',2)
        R(d,4,7,2,17,'#fff197')
    # Recessed level slot with independent end caps and a pearl edge.
    box(d,w-25,5,18,h-13,'#c4b2d4',4)
    box(d,w-24,6,16,h-15,'#fffafa',3)
    box(d,w-23,7,14,h-17,'#dfd4e8',2)
    R(d,11,57,w-41,1,'#ede0ed')
    R(d,11,58,w-41,1,WHITE)
    guides(im,L=12,R_=31,T=60,B=10)
    save(im,'Classic/'+('tcp_bgsel.png' if sel else 'tcp_bg.png'))

def build_tcp(sel=False):
    """To. Jealousy window card. Pink-guide edges are outside the visible art."""
    w,h=300,94
    im,d=new(w,h,'#e4dae9')
    box(d,3,3,w-4,h-4,'#c8b6d9',8)
    # Draw a single variable-opacity window silhouette, with no track tint in the gutters.
    mask=Image.new('L',(w,h))
    md=ImageDraw.Draw(mask)
    md.rounded_rectangle((2,2,w-3,h-4),radius=8,fill=255)
    px=im.load()
    for x in range(2,w-2):
        u=max(0,min(1,(x-14)/(w-45)))
        f=max(0,min(1,(u-.025)/.765))
        f=f*f*(3-2*f)
        # Lift the central transition slightly so blue meeting yellow stays luminous.
        sky=(round(108+118*f),round(196+25*f),255)
        a=round(255*(1-f))
        rim=(round(104+67*u),round(175-37*u),239,round(255-147*f))
        if sel: rim=(round(67+160*u),round(148-47*u),round(225-46*u),255)
        for y in range(2,h-3):
            if not mask.getpixel((x,y)):continue
            if y<29:
                c=(*sky,a)
                if y==2: c=rim
                elif y==3:
                    # Over the solid sky use a tinted glint, never a line of exposed colour.
                    gloss=.20
                    opacity=gloss+(1-gloss)*a/255
                    c=tuple(round((255*gloss+v*(opacity-gloss))/opacity) for v in sky)+(round(255*opacity),)
            else:
                c=rim
            px[x,y]=c
    # Cream centre; the frame picks up the track colour only at the far edge.
    box(d,3 if not sel else 4,29,w-(6 if not sel else 8),h-(34 if not sel else 35),'#FDF9FB',6)
    R(d,3 if not sel else 4,29,w-(6 if not sel else 8),9,'#FDF9FB')
    R(d,5,29,w-10,1,WHITE)
    R(d,11,58,w-43,1,'#f1e5f0')
    R(d,11,59,w-43,1,WHITE)
    glass.title(im,tcp=True,selected=sel)
    # Preserve the height, width and hit area of the meter, as well as the PAN row.
    box(d,w-25,5,18,h-13,'#b4a4ce',5)
    box(d,w-24,6,16,h-15,'#fffdff',4)
    box(d,w-23,7,14,h-17,'#dfd4e8',3)
    glass.well(im,w-23,7,14,h-17)
    guides(im,L=14,R_=31,T=61,B=11)
    save(im,'tcp_bgsel.png' if sel else 'tcp_bg.png')

def tcp_name_veil():
    # Transparent name field. A second, soft light underlay is used only on
    # dark custom colours. Keep the left side blue and feather all four edges.
    save(Image.new('RGBA',(17,17)),'tcp_namebg.png')
    im,d=new(176,26)
    for x in range(1,175):
        t=min(1,(x-1)/85)
        alpha=round(178*t*t*(3-2*t))
        for y in range(1,25):
            edge=min(1,y/5,(25-y)/5,(175-x)/6)
            im.putpixel((x,y),(255,253,255,round(alpha*edge)))
    guides(im,4,7,6,6)
    save(im,'marine_name_mist.png')

def sticker_and_labels():
    for sel in (False,True):
        im,d=new(44,24)
        if sel:
            box(d,0,0,44,24,'#ee8cae',6)
            box(d,1,1,42,22,WHITE,5)
            # Native WALTER art occupies a dedicated bottom-row slot, with no hit target.
            wink=Image.open(ART/'marine_cards'/'wink_v.png').convert('RGB')
            tile=wink.resize((40,20), Image.Resampling.LANCZOS, box=(14,70,164,145))
            im.paste(tile,(2,2))
            sprite(d,'spark',0,3,'#ffc456')
            sprite(d,'heart5',39,17,'#e46190')
        else:
            charm(d,22,7)
            sprite(d,'spark',1,4,'#d9c1e3')
            sprite(d,'spark',37,12,'#d9c1e3')
        save(im,'marine_focus.png' if sel else 'marine_wings.png')
    for name,face,rim in [
        ('tcp_namebg',(255,255,255,38),(255,255,255,110)),
        ('mcp_namebg',(255,255,255,18),(255,255,255,65)),
        ('mcp_main_namebg',(255,255,255,12),(255,255,255,55)),
        ('tcp_idxbg','#eadffd','#ceb9eb'), ('tcp_idxbg_sel','#ffedaf','#e1b658'),
        ('tcp_vol_label','#f1ebf9','#d9cce8'), ('tcp_pan_label','#f1ebf9','#d9cce8'),
        ('mcp_vol_label','#f1ebf9','#cbbbe3'), ('mcp_master_vol_label','#fff0cb','#dec189'),
        ('transport_status_bg','#fff8fc','#beabd8'),('transport_bpm_bg','#fff0c6','#ddb770'),
        ('transport_edit_bg','#fffbf6','#ecc6b6')]:
        im,d=new(17,17)
        box(d,1,1,15,15,rim,4)
        box(d,2,2,13,13,face,3)
        R(d,5,14,7,1,(255,255,255,160))
        if name.startswith('tcp_idxbg') or name.endswith('_label'):
            glass.readout(im)
        guides(im,6,6,6,6)
        save(im,name+'.png')

def build_mcp(name,W=84,H=320,sel=False,master=False):
    im,d=shell(W,H,sel,master)
    glass.title(im,selected=sel,master=master)
    if master:
        R(d,6,2,W-13,3,YELLOW_S)
        card=Image.open(ART/'marine_cards'/'wink_v.png').convert('RGB')
        box(d,8,32,52,46,'#bca2d7',6)
        box(d,9,33,50,44,WHITE,5)
        im.paste(card.resize((46,40),Image.Resampling.LANCZOS,box=(0,22,207,202)),(11,35))
        sprite(d,'spark',5,29,'#ffc549')
        sprite(d,'spark',54,67,'#ff87ac')
        badge=Image.open(os.path.join(HERE,'marine_logo_badge.png')).convert('RGBA')
        im.alpha_composite(badge.resize((27,20),Image.Resampling.LANCZOS),(84,6))
    else:
        # Coloured ribbon follows the real track colour.
        R(d,8,H-8,W-17,2,(255,255,255,27))
        for x in (9,W-17):
            sprite(d,'heart5' if sel else 'spark',x,61,'#ed789e' if sel else '#d2bee4')
    # Leave open space around the dial. Its complete artwork lives in the PAN sprite.
    # Two long inset wells. The middle is the only elastic region.
    for x,width in ([(10,34),(45,62)] if master else [(14,30),(47,20)]):
        box(d,x,112,width,H-140,'#e5dbee',5)
        box(d,x+1,113,width-2,H-142,'#fffafd',4)
        box(d,x+2,114,width-4,H-145,'#f4eef9',3)
        glass.well(im,x+2,114,width-4,H-145)
    for x in (7,W-13):
        if not master: sprite(d,'heart5',x,H-21,'#dc91ae' if sel else '#cebcdf')
    guides(im,L=10 if not master else 62,R_=W-13 if not master else 56,T=121,B=36)
    save(im,name)

def selected_item(night, w=200, h=72):
    # Alpha leaves a trace of the track tint. Short, symmetric stretch margins
    # keep the contrasting rim visible even on tightly chopped audio.
    if night:
        body, edge, trim = (227,193,150,193), '#51394A', '#FFE1A9'
        highlight = (255,235,211,116)
    else:
        body, edge, trim = (57,29,89,198), '#471E52', '#F09CBD'
        highlight = (82,55,109,149)
    im,d = new(w,h)
    for i, color in enumerate((edge, trim, body), 1):
        d.rounded_rectangle((i,i,w-1-i,h-1-i), 5-i, fill=color)
    if not night:
        # The optional arrange canvas keys this one-pixel reflection.
        d.line((6,2,w-7,2), '#FFF6E5')
    d.line((5,3,w-6,3), highlight)
    d.line((5,h-4,w-6,h-4), (48,35,65,98))
    return guides(im,9,9,8,8)


def build_item(sel=False):
    if sel:
        save(selected_item(False),'item_bg_sel.png')
        return
    w,h=200,72
    im,d=new(w,h)
    box(d,1,1,w-2,h-2,(105,72,139,130),5)
    box(d,2,2,w-4,h-4,(255,252,250,61),4)
    glass.item(im)
    # REAPER fills the flexible centre with a single colour on long items.
    # Retain the small shoulder highlight at either end, even when zoomed out.
    guides(im,56,9,22,10)
    save(im,'item_bg.png')

def volume_knob(night, hidpi):
    """REAPER draws its moving needle over the three native item gain states."""
    size, height = (24, 28) if hidpi else (16, 20)
    scale = 6  # supersample the small rings separately at both resolutions
    w, h = size * scale, height * scale
    result = Image.new('RGBA', (3 * size, height))
    for i in range(3):
        frame = Image.new('RGBA', (w, h))
        draw = ImageDraw.Draw(frame)
        cx, cy = (w - 1) / 2, (h - 1) / 2

        def circle(radius, color):
            r = round(radius * w / 24)
            draw.ellipse((cx-r, cy-r, cx+r, cy+r), color)

        border = ('#FFD99D', '#A4BAE8', '#FF9DBB') if night else ('#9B2C5F', '#513863', '#644184')
        face = ('#F4C89A', '#B6C7ED', '#FFBBCF') if night else ('#FFBFD6', '#E8D9FF', '#D2BEF1')
        circle(11.55, border[i])
        circle(10.1, '#272039' if night else '#9275B1')
        circle(8.6, '#F6F3FF')
        circle(7.6, face[i])
        circle(1.7, '#39264C')
        result.paste(frame.resize((size, height), Image.Resampling.LANCZOS), (i*size, 0))
    return result


def knob_assets(night):
    for hidpi in (False, True):
        name = 'item_volknob' + ('_hidpi' if hidpi else '') + '.png'
        yield name, volume_knob(night, hidpi)


def build_item_buttons():
    for name, image in knob_assets(False):
        save(image,name)
    for typ, label in [('mute','M'),('fx','FX'),('note',None),('env',None),('lock',None)]:
        for active in (False,True):
            states=[]
            for i in range(3):
                im,d=new(14,14)
                outline='#ba709c' if active or i else '#ac98c5'
                fill=('#7662a9' if typ=='mute' else '#b8507e') if active else ('#fff9fb','#ffe0ef','#e0d3fa')[i]
                ink=WHITE if active else '#644e83'
                box(d,0,0,14,14,outline,3)
                box(d,1,1,12,12,fill,2)
                if label:
                    txt(d,label,(14-pxfont.measure(label))//2,3+(i==2),1,ink)
                elif typ=='note':
                    sprite(d,'note',3,3,ink)
                elif typ=='lock':
                    d.arc((4,2,9,9),180,350 if active else 275,fill=ink)
                    box(d,3,6,8,5,ink,1)
                else:
                    d.line((2,9,5,5,9,8,11,4),fill=ink)
                    box(d,4,4,3,3,ink,0)
                states.append(im)
            strip=tri3_states(*states)
            base='item_'+typ+('_on' if active else '_off')
            save(strip,base+'.png')
            save(strip.resize((84,28),Image.Resampling.NEAREST),base+'_hidpi.png')

def build_scrollbar():
    # Native REAPER composite, 17px strips. Preserve the centre grip in both orientations.
    im,d=new(204,238,'#e7dff0')
    for i in (0,1):
        col=('#e9e1f2','#f5ddec')[i]
        R(d,0,i*17,204,17,col)
        R(d,170+17*i,37,17,201,col)
    for x,n in [(0,14),(190,14)]: R(d,x,35,n,1,MAGENTA)
    for x,n in [(0,12),(77,13),(155,12)]: R(d,x,89,n,1,MAGENTA)
    for y,n in [(37,14),(224,14)]: R(d,168,y,1,n,MAGENTA)
    for y,n in [(91,12),(158,13),(226,12)]: R(d,52,y,1,n,MAGENTA)
    for i in range(3):
        rim=['#a999c9','#d485aa','#a95189'][i]
        base=['#c8bce9','#fbb3cb','#ea8bb4'][i]
        for vert in (False,True):
            x,y,w,h=(17*i+3,93,11,143) if vert else (2,37+17*i+3,163,11)
            box(d,x,y,w,h,rim,4)
            box(d,x+1,y+1,w-2,h-2,base,3)
            R(d,x+1 if vert else x+4,y+4 if vert else y+1,1 if vert else w-8,h-8 if vert else 1,'#fdf6ff')
            sprite(d,'heart',x+w//2-3,y+h//2-3,WHITE)
        for j in range(6):
            x,y=116+i*17,121+j*20
            box(d,x+1,y+1,15,15,rim,4)
            box(d,x+2,y+2,13,13,'#fffaff' if i==0 else base,3)
            cx,cy=x+8,y+8
            ink='#705895' if i!=2 else WHITE
            if j<4:
                for k in range(-3,4):
                    a=abs(k)-1
                    xx,yy=[(k,a),(a,k),(-a,k),(k,-a)][j]
                    R(d,cx+xx,cy+yy,2 if j in (1,2) else 1,2 if j in (0,3) else 1,ink)
            else:
                R(d,cx-3,cy,7,1,ink)
                if j==4: R(d,cx,cy-3,1,7,ink)
    save(im,'scrollbar.png')

def build_meters():
    import mixer
    for name, image in mixer.meter_images(False).items():
        save(image, name)

# ============================================================================ fader rails (6px rounded recessed pill grooves!)
def pill_h(d, x0, y0, x1, y1, rad, col):
    for y in range(y0, y1 + 1):
        dy = min(y - y0, y1 - y)
        ins = 0 if dy >= rad else int(round(rad - math.sqrt(max(0, rad * rad - (rad - dy) ** 2))))
        R(d, x0 + ins, y, (x1 - x0 + 1) - 2 * ins, 1, col)

def pill_v(d, x0, y0, x1, y1, rad, col):
    for x in range(x0, x1 + 1):
        dx = min(x - x0, x1 - x)
        ins = 0 if dx >= rad else int(round(rad - math.sqrt(max(0, rad * rad - (rad - dx) ** 2))))
        R(d, x, y0 + ins, 1, (y1 - y0 + 1) - 2 * ins, col)

def build_rail_h(name, W=32, H=18):
    # Centered 6px-tall soft recessed groove (rows 6..11) + white bottom rim (row 12)
    im, d = new(W, H, (0, 0, 0, 0))
    pill_h(d, 2, 6, W - 3, 11, 2, GROOVE_S)
    pill_h(d, 3, 7, W - 4, 11, 2, GROOVE)
    R(d, 4, 12, W - 8, 1, WHITE)
    glass.rail(im,False)
    guides(im, L=10, R_=10, T=2, B=2)
    save(im, name)

def build_rail_v(name, W=22, H=36):
    # Centered 6px-wide soft recessed groove (cols 8..13) + white right rim (col 14)
    im, d = new(W, H, (0, 0, 0, 0))
    pill_v(d, 8, 2, 13, H - 3, 2, GROOVE_S)
    pill_v(d, 9, 3, 13, H - 4, 2, GROOVE)
    R(d, 14, 4, 1, H - 8, WHITE)
    glass.rail(im,True)
    guides(im, L=2, R_=2, T=10, B=10)
    save(im, name)

# ============================================================================ soft rounded capsule fader thumbs
def build_thumb(name, W, H, body, border, grip):
    im, d = new(W, H, (0, 0, 0, 0))
    # rounded capsule border
    pill_h(d, 0, 0, W - 1, H - 2, 3, border)
    # rounded capsule fill
    pill_h(d, 1, 1, W - 2, H - 3, 2, body)
    glass.thumb(im,gold=body==YELLOW_S)
    # subtle center grip line (cream-white, not black!)
    gy = (H - 1) // 2
    if W >= 20:
        for xx in (3,W-7): R(d,xx,gy,4,1,grip)
        sprite(d,'heart',W//2-3,gy-2, '#df749c' if body==PINK else '#db9f3e')
        sprite(d,'heart',W//2-3,gy-3,WHITE)
    else:
        sprite(d,'heart',W//2-4,gy-2,'#df749c')
        sprite(d,'heart',W//2-4,gy-3,WHITE)
    save(im, name)

def dpi_theme_assets():
    """Write high-DPI copies of the small native fader controls.

    REAPER keeps the WALTER geometry in logical pixels and selects these
    folders at 150% and 200%. Keeping the rail and thumb at the same integer
    grid prevents a fractional resample from lagging behind a fine drag.
    """
    names = (
        'gen_panbg_horz.png', 'gen_volbg_horz.png', 'gen_volbg_vert.png',
        'mcp_pan_knob_large.png', 'mcp_pan_knob_small.png',
        'mcp_volbg.png', 'mcp_volthumb.png', 'mcp_master_volthumb.png',
        'tcp_pan_knob_large.png', 'tcp_pan_knob_small.png',
        'tcp_panbg.png', 'tcp_volbg.png', 'tcp_volthumb.png',
    )
    for dpi in (150, 200):
        scale = dpi / 100
        target = os.path.join(UI, str(dpi))
        os.makedirs(target, exist_ok=True)
        for name in names:
            source = os.path.join(UI, name)
            if not os.path.isfile(source):
                continue
            with Image.open(source).convert('RGBA') as image:
                w, h = image.size
                out = image.resize((round(w * scale), round(h * scale)), Image.Resampling.NEAREST)
                px = image.load()
                magenta = (255, 0, 255)
                top = sum(px[x, 0][:3] == magenta for x in range(w))
                bottom = sum(px[x, h-1][:3] == magenta for x in range(w))
                left = sum(px[0, y][:3] == magenta for y in range(h))
                right = sum(px[w-1, y][:3] == magenta for y in range(h))
                guides(out, round(top * scale), round(bottom * scale),
                       round(left * scale), round(right * scale))
                out.save(os.path.join(target, name), optimize=True)

def build_knob(name, S=24, body=(202, 200, 244, 255), hi=WHITE, sh=INDIGO_L, border=(152, 146, 198, 255), pointer=INK):
    im, d = new(S, S, (0, 0, 0, 0))
    c = S // 2
    r = S // 2 - 1
    disc(d, c, c, r, border)
    disc(d, c, c, r - 1, body)
    # soft lower-right shade crescent
    for dy in range(-r + 2, r - 1):
        for dx in range(-r + 2, r - 1):
            if dx * dx + dy * dy <= (r - 1) ** 2 and (dx * 0.7 + dy * 0.7) > r * 0.48:
                d.point((c + dx, c + dy), fill=sh)
    # delicate highlight arc upper-left
    for a in range(205, 265, 10):
        ax = c + int((r - 3) * math.cos(math.radians(a)))
        ay = c + int((r - 3) * math.sin(math.radians(a)))
        R(d, ax, ay, 2, 2, hi)
    # subtle center dot (REAPER draws the live rotating indicator needle itself!)
    disc(d, c, c, 1, border)
    save(im, name)

def tri3(im):
    """REAPER track/transport button images are 3x wide (normal / hover / pressed)."""
    w, h = im.size
    out = Image.new('RGBA', (w * 3, h), (0, 0, 0, 0))
    for i in range(3):
        out.paste(im, (i * w, 0))
    return out

def tri3_states(im_n, im_h, im_p):
    w, h = im_n.size
    out = Image.new('RGBA', (w * 3, h), (0, 0, 0, 0))
    out.paste(im_n, (0, 0))
    out.paste(im_h, (w, 0))
    out.paste(im_p, (w * 2, 0))
    return out

# ============================================================================ track buttons (tactile 2px physical keycaps — Pocket Stage style!)
def make_key(w, h, fill, glyph=None, ink=PLUM, icon=None, border=BORDER_ROSE, sh=None, pressed=False, hover=False):
    im, d = new(w, h, (0, 0, 0, 0))
    box(d,0,0,w,h,border,4)
    box(d,1,1,w-2,h-2,fill,3)
    lip = sh or (214, 198, 224, 255)
    ox, oy = (1, 1) if pressed else (0, 0)
    if h==20:
        # Track caps have one quiet rim, with no cast shadow.
        if pressed:
            R(d,3,1,w-6,1,lip)
        else:
            R(d,3,1,w-6,1,(255,255,255,195))
            R(d,3,h-2,w-6,1,lip)
    elif not pressed:
        # Pocket Stage tactile bevel: crisp 1px white top+left gloss, 2px bottom + 1px right shadow!
        R(d, 2, 1, w - 4, 1, (255, 255, 255, 235))
        R(d, 1, 2, 1, h - 4, (255, 255, 255, 200))
        R(d, 3, h - 3, w - 6, 2, lip)
        R(d, w - 2, 3, 1, h - 6, lip)
    else:
        R(d, 2, 1, w - 4, 1, lip)
        R(d, 1, 2, 1, h - 4, lip)
    glass.key(im,pressed=pressed,hover=hover)
    if glyph:
        tw = pxfont.measure(glyph)
        gy = (h - 7) // 2 - (1 if not pressed else 0)
        pxfont.draw(None, d, glyph, int((w - tw) / 2 + 0.5) + ox, gy, 1, ink)
    if icon:
        icon(d, w, h - (1 if not pressed else 0), ink)
    return im

def icon_rec(d, w, h, ink):
    cx, cy = w // 2, h // 2
    ring(d, cx, cy, 4, ink)
    disc(d, cx, cy, 1, ink)

def icon_rec_on(d, w, h, ink):
    cx, cy = w // 2, h // 2
    disc(d, cx, cy, 4, ink)
    R(d, cx - 2, cy - 2, 2, 2, PINK_LL)

def icon_phase(d, w, h, ink):
    cx, cy = w // 2, h // 2
    ring(d, cx, cy, 4, ink)
    for i in range(-4, 5):
        d.point((cx + i, cy + i), fill=ink)

def build_track_buttons():
    def btn(name, w, h, fill, glyph=None, ink=PLUM, icon=None, border=BORDER_ROSE, sh=(214, 198, 224, 255)):
        hv_fill = (255, 248, 250, 255) if fill == CREAM_L else fill
        pr_fill = CREAM_D if fill == CREAM_L else fill
        n  = make_key(w, h, fill, glyph, ink, icon, border, sh, pressed=False)
        hv = make_key(w, h, hv_fill, glyph, ink, icon, PINK_D, sh, pressed=False, hover=True)
        pr = make_key(w, h, pr_fill, glyph, ink, icon, BORDER_MAUVE, sh, pressed=True)
        save(tri3_states(n, hv, pr), name)

    btn('track_recarm_off.png', 20, 20, CREAM_L, icon=icon_rec, ink=PINK_DD, border=BORDER_ROSE, sh=(228, 204, 218, 255))
    btn('track_recarm_on.png',  20, 20, PINK,    icon=icon_rec_on, ink=WHITE, border=PINK_D, sh=(208, 114, 144, 255))
    btn('track_mute_off.png',   20, 20, CREAM_L, 'M', PLUM, border=BORDER_LAV)
    btn('track_mute_on.png',    20, 20, INDIGO,  'M', WHITE, border=INDIGO_D, sh=(72, 70, 126, 255))
    btn('track_solo_off.png',   20, 20, CREAM_L, 'S', PLUM, border=BORDER_LAV)
    btn('track_solo_on.png',    20, 20, YELLOW,  'S', INK, border=YELLOW_D, sh=(206, 160, 40, 255))
    btn('track_fx_off.png',     20, 20, CREAM_L, 'FX', PLUM, border=BORDER_LAV)
    btn('track_fx_norm.png',      20, 20, PERI,    'FX', INK, border=INDIGO_L, sh=(124, 124, 192, 255))
    btn('track_fx_empty.png',   20, 20, CREAM_D, 'FX', (136,112,154,255), border=HAIRLINE, sh=(216, 204, 224, 255))
    btn('track_io.png',         22, 20, CREAM_L, 'I/O', PLUM, border=BORDER_LAV)
    btn('track_env.png',        24, 20, CREAM_L, 'ENV', PLUM, border=BORDER_LAV)
    btn('track_phase_norm.png', 20, 20, CREAM_L, icon=icon_phase, ink=PLUM, border=BORDER_LAV)
    btn('track_phase_inv.png',  20, 20, PINK,    icon=icon_phase, ink=WHITE, border=PINK_D, sh=(208, 114, 144, 255))

# ============================================================================ transport buttons 34x34 (soft pastel!)
def window_keys():
    # Give the three real title controls the window-card silhouette.
    # Keep the previous pale mixer buttons, including their hover and down states.
    for action,text in [('mute_off','M'),('solo_off','S'),('fx_empty','FX'),('recarm_off',None)]:
        name='track_'+action+'.png'
        with Image.open(os.path.join(UI,name)) as base:
            save(base,'mcp_'+action+'.png')
            save(base,'Classic/'+name)
        states=[]
        for active in (0,1,2):
            icon=icon_rec if text is None else None
            pink=text is None or text=='FX'
            face=('#fff6fc' if not pink else '#ffeff5') if active==0 else ('#fffdfd' if active==1 else '#f4e6f7')
            ink=(185,68,113) if text is None else ((139,81,125) if pink else (73,65,112))
            border=('#b46998' if pink else '#8377af') if not active else '#d96194'
            lip='#efc3d3' if pink else '#dcd7f4'
            states.append(make_key(20,20,face,text,ink,icon,border,lip,active==2,active==1))
        save(tri3_states(*states),name)

def icon_home(d, w, h, ink):
    cx, cy = w // 2, h // 2
    R(d, cx - 9, cy - 7, 3, 14, ink)
    pxfont.draw(None, d, '\x07', cx - 5, cy - 7, 2, ink)

def icon_end(d, w, h, ink):
    cx, cy = w // 2, h // 2
    pxfont.draw(None, d, '\x06', cx - 8, cy - 7, 2, ink)
    R(d, cx + 6, cy - 7, 3, 14, ink)

def icon_play(d, w, h, ink):
    cx, cy = w // 2, h // 2
    pxfont.draw(None, d, '\x06', cx - 5, cy - 7, 2, ink)

def icon_pause(d, w, h, ink):
    cx, cy = w // 2, h // 2
    R(d, cx - 7, cy - 7, 5, 14, ink); R(d, cx + 2, cy - 7, 5, 14, ink)

def icon_stop(d, w, h, ink):
    cx, cy = w // 2, h // 2
    R(d, cx - 6, cy - 6, 12, 12, ink)
    R(d, cx - 5, cy - 5, 10, 1, WHITE)

def icon_rec_t(d, w, h, ink):
    cx, cy = w // 2, h // 2
    disc(d, cx, cy, 6, ink)
    R(d, cx - 3, cy - 3, 2, 2, WHITE)

def icon_loop(d, w, h, ink):
    pxfont.draw_sprite(d, 'loop', (w - 9) // 2, (h - 11) // 2, 1, ink)

def build_transport():
    save(tri3(make_key(34, 34, CREAM_L, icon=icon_home, ink=INK, border=BORDER_LAV, sh=CREAM_D)), 'transport_home.png')
    save(tri3(make_key(34, 34, CREAM_L, icon=icon_play, ink=INK, border=BORDER_LAV, sh=CREAM_D)), 'transport_play.png')
    save(tri3(make_key(34, 34, YELLOW,  icon=icon_play, ink=INK, border=YELLOW_D, sh=YELLOW_D)), 'transport_play_on.png')
    save(tri3(make_key(34, 34, CREAM_L, icon=icon_pause, ink=INK, border=BORDER_LAV, sh=CREAM_D)), 'transport_pause.png')
    save(tri3(make_key(34, 34, MIST,    icon=icon_pause, ink=INK, border=INDIGO_L, sh=INDIGO_L)), 'transport_pause_on.png')
    save(tri3(make_key(34, 34, CREAM_L, icon=icon_stop, ink=INK, border=BORDER_LAV, sh=CREAM_D)), 'transport_stop.png')
    save(tri3(make_key(34, 34, CREAM_L, icon=icon_rec_t, ink=PINK_D, border=BORDER_ROSE, sh=CREAM_D)), 'transport_record.png')
    save(tri3(make_key(34, 34, PINK,    icon=icon_rec_t, ink=WHITE, border=PINK_D, sh=PINK_D)), 'transport_record_on.png')
    save(tri3(make_key(34, 34, CREAM_L, icon=icon_loop, ink=PLUM, border=BORDER_LAV, sh=CREAM_D)), 'transport_repeat_off.png')
    save(tri3(make_key(34, 34, PERI,    icon=icon_loop, ink=INK, border=INDIGO_L, sh=INDIGO_L)), 'transport_repeat_on.png')
    save(tri3(make_key(28, 34, CREAM_L, icon=icon_end, ink=INK, border=BORDER_LAV, sh=CREAM_D)), 'transport_end.png')

    save(tri3_states(*[make_key(56,26,c,'TAP',INK,border=BORDER_ROSE,pressed=(i==2))
                        for i,c in enumerate([PINK_LL,PINK_L,PINK])]), 'transport_tap.png')

    save(transport_plate(),'transport_bg.png')


def transport_plate():
    w,h=1060,48
    im,d=new(w,h,'#efe7f7')
    for y in range(1,h-1):
        t=y/(h-1)
        R(d,1,y,w-2,1,(255-int(16*t),246-int(21*t),249-int(8*t),255))
    R(d,1,1,w-2,1,WHITE)
    R(d,1,h-3,w-2,2,'#dd97b9')
    return guides(im,24,24,6,6)


def transport_portrait():
    # The same official 2:14 frame as the dock, pixel aspect preserved.
    print_area=Image.open(WINGS).convert('RGB').resize((226,44),Image.Resampling.LANCZOS,box=(0,80,1279,329))
    edge=Image.new('L',(226,44),255)
    for x in range(48):
        ImageDraw.Draw(edge).line((x,0,x,43),fill=x*255//48)
    print_area.putalpha(edge)
    return print_area


# ============================================================================ custom flat linear toolbar icons (90x30)
def make_toolbar_icon(name, draw_fn, on=False):
    im = Image.new('RGBA', (90, 30), (0, 0, 0, 0))
    for state in range(3):
        cell = Image.new('RGBA', (30, 30), (0, 0, 0, 0))
        d = ImageDraw.Draw(cell)
        ox = state * 30
        if on:
            # tactile strawberry-pink keycap with 2px bottom shadow thickness
            pill_h(d, 2, 2, 27, 27, 5, BORDER_ROSE if state == 0 else PINK_D)
            pill_h(d, 3, 3, 26, 26, 4, PINK_LL if state != 2 else PINK_L)
            if state != 2:
                R(d, 6, 3, 18, 1, (255, 255, 255, 230))
                R(d, 5, 25, 20, 2, (226, 152, 178, 255))
            ink = RASPBERRY
        else:
            if state == 0:
                # Pocket Stage tactile pearl-white capsule keycap sitting on #E4DAE9!
                pill_h(d, 2, 2, 27, 27, 5, (196, 182, 212, 255))
                pill_h(d, 3, 3, 26, 26, 4, (249, 246, 252, 255))
                R(d, 6, 3, 18, 1, (255, 255, 255, 255))
                R(d, 5, 25, 20, 2, (218, 204, 228, 255))
            elif state == 1:
                pill_h(d, 2, 2, 27, 27, 5, PINK_D)
                pill_h(d, 3, 3, 26, 26, 4, WHITE)
                R(d, 6, 3, 18, 1, (255, 255, 255, 255))
                R(d, 5, 25, 20, 2, (228, 206, 222, 255))
            elif state == 2:
                pill_h(d, 2, 2, 27, 27, 5, BORDER_ROSE)
                pill_h(d, 3, 3, 26, 26, 4, PINK_LL)
            ink = INDIGO if state != 2 else RASPBERRY
        glass.key(cell,inset=2,pressed=state==2,hover=state==1)
        draw_fn(d, ink)
        im.paste(cell, (ox, 0))
    save(im, name)

def _tb_new(d, c):
    d.rectangle([9, 7, 20, 22], outline=c, width=2)
    d.polygon([(16, 7), (20, 11), (16, 11)], fill=c)
    d.line([(12, 14), (17, 14)], fill=c, width=1)
    d.line([(12, 18), (17, 18)], fill=c, width=1)

def _tb_load(d, c):
    d.rectangle([7, 11, 22, 21], outline=c, width=2)
    d.line([(7, 11), (7, 9), (13, 9), (15, 11)], fill=c, width=2)

def _tb_save(d, c):
    d.rectangle([8, 8, 21, 21], outline=c, width=2)
    d.rectangle([11, 8, 18, 13], outline=c, width=1)
    d.rectangle([11, 16, 18, 21], outline=c, width=1)

def _tb_projprop(d, c):
    for y, kx in [(10, 12), (15, 18), (20, 14)]:
        d.line([(8, y), (22, y)], fill=c, width=1)
        d.rectangle([kx - 2, y - 2, kx + 2, y + 2], fill=c)

def _tb_undo(d, c):
    d.arc([9, 11, 21, 22], 240, 60, fill=c, width=2)
    d.line([(9, 13), (14, 9)], fill=c, width=2)
    d.line([(9, 13), (14, 15)], fill=c, width=2)

def _tb_redo(d, c):
    d.arc([8, 11, 20, 22], 120, 300, fill=c, width=2)
    d.line([(20, 13), (15, 9)], fill=c, width=2)
    d.line([(20, 13), (15, 15)], fill=c, width=2)

def _tb_metro(d, c):
    d.polygon([(15, 7), (9, 22), (21, 22)], outline=c, width=2)
    d.line([(15, 19), (20, 10)], fill=c, width=2)
    d.ellipse([18, 9, 21, 12], fill=c)

def _tb_xfade(d, c):
    d.line([(8, 20), (13, 10), (21, 20)], fill=c, width=2)
    d.line([(8, 20), (16, 10), (21, 20)], fill=c, width=2)

def _tb_group(d, c):
    d.rectangle([8, 10, 16, 18], outline=c, width=2)
    d.rectangle([13, 13, 21, 21], outline=c, width=2)

def _tb_ripple(d, c):
    for y in (10, 15, 20):
        d.line([(8, y), (22, y)], fill=c, width=2)
    d.rectangle([10, 12, 14, 18], fill=c)

def _tb_ripple_one(d, c):
    _tb_ripple(d, c)
    d.ellipse([18, 7, 23, 12], fill=c)

def _tb_envitem(d, c):
    d.line([(8, 19), (13, 12), (18, 16), (22, 9)], fill=c, width=2)
    for px_, py_ in [(8, 19), (13, 12), (18, 16), (22, 9)]:
        d.ellipse([px_ - 2, py_ - 2, px_ + 2, py_ + 2], fill=c)

def _tb_grid(d, c):
    for x in (9, 14, 19):
        d.line([(x, 8), (x, 21)], fill=c, width=1)
    for y in (9, 14, 19):
        d.line([(8, y), (21, y)], fill=c, width=1)
    d.rectangle([8, 8, 21, 21], outline=c, width=1)

def _tb_snap(d, c):
    d.arc([9, 11, 20, 22], 0, 180, fill=c, width=2)
    d.line([(10, 9), (10, 17)], fill=c, width=2)
    d.line([(19, 9), (19, 17)], fill=c, width=2)
    d.line([(9, 9), (12, 9)], fill=c, width=2)
    d.line([(17, 9), (20, 9)], fill=c, width=2)

def _tb_lock(d, c):
    d.rectangle([9, 14, 20, 22], outline=c, width=2)
    d.arc([11, 8, 18, 16], 180, 0, fill=c, width=2)
    d.point((15, 18), fill=c)

def _tb_relsnap(d, c):
    d.line([(8, 19), (22, 19)], fill=c, width=2)
    for x in (9, 13, 17, 21):
        d.line([(x, 15), (x, 19)], fill=c, width=1)
    d.polygon([(15, 13), (12, 8), (18, 8)], fill=c)

def _tb_filter(d, c):
    d.polygon([(8, 9), (22, 9), (17, 15), (17, 21), (13, 21), (13, 15)], outline=c, width=2)

def _tb_dock(d, c):
    d.rectangle([8, 9, 21, 21], outline=c, width=2)
    d.line([(8, 16), (21, 16)], fill=c, width=2)

def _tb_razor(d, c):
    # dashed selection box with diagonal razor cut line
    for x in range(8, 22, 3):
        d.line([(x, 8), (min(x + 1, 21), 8)], fill=c, width=1)
        d.line([(x, 21), (min(x + 1, 21), 21)], fill=c, width=1)
    for y in range(8, 22, 3):
        d.line([(8, y), (8, min(y + 1, 21))], fill=c, width=1)
        d.line([(21, y), (21, min(y + 1, 21))], fill=c, width=1)
    d.line([(10, 19), (19, 10)], fill=c, width=2)

def _tb_marquee(d, c):
    # soft tinted marquee box + crisp dashed border + corner dots
    fill_c = (224, 218, 246, 115) if c == INDIGO else (252, 214, 226, 120)
    d.rectangle([9, 9, 20, 20], fill=fill_c)
    for x in range(8, 22, 3):
        d.line([(x, 8), (min(x + 1, 21), 8)], fill=c, width=2)
        d.line([(x, 21), (min(x + 1, 21), 21)], fill=c, width=2)
    for y in range(8, 22, 3):
        d.line([(8, y), (8, min(y + 1, 21))], fill=c, width=2)
        d.line([(21, y), (21, min(y + 1, 21))], fill=c, width=2)

def _tb_ruler_tri(d, c):
    d.polygon([(8, 8), (22, 22), (8, 22)], outline=c, width=2)
    for k in (12, 16, 19):
        d.line([(k, 22), (k, 19)], fill=c, width=1)

def build_toolbar_icons():
    spec = [
        ('toolbar_new.png', _tb_new, False),
        ('toolbar_load.png', _tb_load, False),
        ('toolbar_save.png', _tb_save, False),
        ('toolbar_projprop.png', _tb_projprop, False),
        ('toolbar_undo.png', _tb_undo, False),
        ('toolbar_redo.png', _tb_redo, False),
        ('toolbar_metro_off.png', _tb_metro, False),
        ('toolbar_metro_on.png', _tb_metro, True),
        ('toolbar_xfade_off.png', _tb_xfade, False),
        ('toolbar_xfade_on.png', _tb_xfade, True),
        ('toolbar_group_off.png', _tb_group, False),
        ('toolbar_group_on.png', _tb_group, True),
        ('toolbar_ripple_off.png', _tb_ripple, False),
        ('toolbar_ripple_one.png', _tb_ripple_one, True),
        ('toolbar_ripple_all.png', _tb_ripple, True),
        ('toolbar_envitem_off.png', _tb_envitem, False),
        ('toolbar_envitem_on.png', _tb_envitem, True),
        ('toolbar_grid_off.png', _tb_grid, False),
        ('toolbar_grid_on.png', _tb_grid, True),
        ('toolbar_snap_off.png', _tb_snap, False),
        ('toolbar_snap_on.png', _tb_snap, True),
        ('toolbar_lock_off.png', _tb_lock, False),
        ('toolbar_lock_on.png', _tb_lock, True),
        ('toolbar_relsnap_off.png', _tb_relsnap, False),
        ('toolbar_relsnap_on.png', _tb_relsnap, True),
        ('toolbar_filter_off.png', _tb_filter, False),
        ('toolbar_filter_on.png', _tb_filter, True),
        ('toolbar_dock_off.png', _tb_dock, False),
        ('toolbar_dock_on.png', _tb_dock, True),
        ('toolbar_razor_off.png', _tb_razor, False),
        ('toolbar_razor_on.png', _tb_razor, True),
        ('toolbar_marquee_off.png', _tb_marquee, False),
        ('toolbar_marquee_on.png', _tb_marquee, True),
        ('toolbar_marqueesel_off.png', _tb_marquee, False),
        ('toolbar_marqueesel_on.png', _tb_marquee, True),
        ('toolbar_marquee_cursor_selection_off.png', _tb_marquee, False),
        ('toolbar_marquee_cursor_selection_on.png', _tb_marquee, True),
        ('toolbar_ex_off.png', _tb_ruler_tri, False),
        ('toolbar_ex_on.png', _tb_ruler_tri, True),
    ]
    for nm, fn, on in spec:
        make_toolbar_icon(nm, fn, on)

# ============================================================================ rtconfig (soft borders, clean track meters!)
RTCONFIG = '''; ============================================================================
; MARINE // POCKET STAGE  —  soft pastel pixel theme for REAPER 7  (v3.1)
; Palette: strawberry pink / blush cream / soft lavender-gray / V STAGE yellow accent
; ============================================================================

version 7
use_pngs 1
use_overlays 1
; Keep the custom pan control on integer pixel assets at common Windows
; scaling levels. Falling back to the 27px strip makes fine Ctrl/Shift drags
; sensitive to the host's fractional resampling at 150%.
misc_dpi_translate 50 100
misc_dpi_translate 134 150
misc_dpi_translate 174 200
tinttcp 298
peaksedges 0
no_meter_reclbl 0
tcp_showborders 0
mcp_showborders 0
trans_showborders 0
tcp_vol_zeroline AA8D70AD
mcp_vol_zeroline AA8D70AD
tcp_heights 4 24 52 76
mcp_min_height 240

; ---- Track Control Panel (TCP) ----
clear tcp.*
set tcp.size [300 94]
set tcp.recarm [12 5 20 20 0 0 0 0]
set marineLuma / + + * trackcolor_r 213 * trackcolor_g 715 * trackcolor_b 72 1000
custom tcp.custom.nameMist '' 0 '' 'marine_name_mist'
set tcp.custom.nameMist !trackcolor_valid [0] marineLuma{0}<162 w<145 [30 3 222 24 0 0 1 0] [30 3 178 24 0 0 1 0] [0]
set tcp.label w<145 [36 5 210 20 0 0 1 0] [36 5 166 20 0 0 1 0]
set tcp.label.color [59 49 86 255 0 0 0 0]
set tcp.label.margin [4 0 2 0]
front tcp.label
set tcp.mute w<145 [0] [206 5 20 20 1 0 1 0]
set tcp.solo w<145 [0] [228 5 20 20 1 0 1 0]
set tcp.fx w<92 [0] [250 5 20 20 1 0 1 0]
set tcp.volume h<54 [0] w<192 [12 35 225 18 0 0 1 0] [12 35 139 18 0 0 1 0]
; The whole pan dial is one custom frame. C is the default, A and B share its bounds.
set tcp.pan h<54 [0] w<192 [242 29 27 27 1 0 1 0] [156 29 27 27 1 0 1 0]
set tcp.pan.fadermode [1]
set tcp.io h<54 [0] w<192 [0] [199 34 22 20 1 0 1 0]
set tcp.env h<54 [0] w<192 [0] [223 34 24 20 1 0 1 0]
set tcp.phase h<54 [0] w<192 [0] [249 34 20 20 1 0 1 0]
set tcp.meter [278 7 12 76 1 0 1 1]
set tcp.trackidx h<85 [0] [12 65 26 17 0 0 0 0]
set tcp.trackidx.color [91 65 127 255 0 0 0 0]
set tcp.trackidx.margin [0 0 0 0 0.5]
set tcp.volume.label h<85 [0] w<132 [0] [42 65 65 17 0 0 0 0]
set tcp.volume.label.color [94 71 127 255 0 0 0 0]
set tcp.volume.label.margin [0 0 0 0 0.5]
set tcp.pan.label h<85 [0] w<201 [0] [111 65 53 17 0 0 0 0]
set tcp.pan.label.color [98 76 140 255 0 0 0 0]
set tcp.pan.label.margin [0 0 0 0 0.5]
custom tcp.custom.marineWings '' 0 '' 'marine_wings'
custom tcp.custom.marineFocus '' 0 '' 'marine_focus'
set tcp.custom.marineWings h<90 [0] w<240 [0] ?track_selected [0] [225 62 44 24 1 0 1 0]
set tcp.custom.marineFocus h<90 [0] w<240 [0] ?track_selected [225 62 44 24 1 0 1 0] [0]
; Light slim TCP meter — ultra-clean bar, readout hidden on slim 12px strip
set tcp.meter.readout.color [0 0 0 0 0 0 0 0]
set tcp.meter.scale.color.lit.bottom [0 0 0 0 0 0 0 0]
set tcp.meter.scale.color.lit.top [0 0 0 0 0 0 0 0]
set tcp.meter.scale.color.unlit.bottom [0 0 0 0 0 0 0 0]
set tcp.meter.scale.color.unlit.top [0 0 0 0 0 0 0 0]

; ---- Mixer Control Panel (MCP — spacious 84px cards w/ sleek 14px light meter!) ----
clear mcp.*
set mcp.size [84 320]
set mcp.label [4 6 76 20 0 0 0 0]
set mcp.label.color [74 59 87]
set mcp.label.margin [2 0 2 0 0.5]
set mcp.recarm [9 32 20 20 0 0 0 0]
set mcp.mute [32 32 20 20 0 0 0 0]
set mcp.solo [55 32 20 20 0 0 0 0]
set mcp.fx [19 56 20 20 0 0 0 0]
set mcp.io [43 56 22 20 0 0 0 0]
set mcp.pan [28 82 27 27 0 0 0 0]
set mcp.pan.fadermode [1]
set mcp.volume [18 114 22 176 0 0 0 1]
set mcp.volume.label [14 292 56 17 0 1 0 1]
set mcp.volume.label.color [95 73 132 255 0 0 0 0]
set mcp.volume.label.margin [0 0 0 0 0.5]
set mcp.meter [50 114 14 176 0 0 0 1]
; Clean slim 14px lilac meter (no clipped text, no dark cap — Ableton/Logic light style!)
set mcp.meter.readout.color [0 0 0 0 0 0 0 0]
set mcp.meter.scale.color.lit.bottom [0 0 0 0 0 0 0 0]
set mcp.meter.scale.color.lit.top [0 0 0 0 0 0 0 0]
set mcp.meter.scale.color.unlit.bottom [0 0 0 0 0 0 0 0]
set mcp.meter.scale.color.unlit.top [0 0 0 0 0 0 0 0]

; ---- Master MCP (light lilac 54px meter + soft plum ticks!) ----
clear master.mcp.*
set master.mcp.size [120 320]
set master.mcp.label [5 6 74 20 0 0 0 0]
set master.mcp.label.color [74 59 87]
set master.mcp.label.margin [6 0 6 0]
set master.mcp.mute [65 32 20 20 0 0 0 0]
set master.mcp.solo [89 32 20 20 0 0 0 0]
set master.mcp.fx [65 56 20 20 0 0 0 0]
set master.mcp.io [88 56 22 20 0 0 0 0]
set master.mcp.pan [46 82 27 27 0 0 0 0]
set master.mcp.pan.fadermode [1]
set master.mcp.volume [14 114 26 176 0 0 0 1]
set master.mcp.volume.label [26 292 68 17 0 1 0 1]
set master.mcp.volume.label.color [116 79 94 255 0 0 0 0]
set master.mcp.volume.label.margin [0 0 0 0 0.5]
set master.mcp.meter [48 114 56 176 0 0 0 1]
set master.mcp.meter.readout.color [92 76 112 255 0 0 0 0]
set master.mcp.meter.scale.color.lit.bottom [74 59 87 215 0 0 0 0]
set master.mcp.meter.scale.color.lit.top [74 59 87 215 0 0 0 0]
set master.mcp.meter.scale.color.unlit.bottom [104 86 132 215 0 0 0 0]
set master.mcp.meter.scale.color.unlit.top [104 86 132 215 0 0 0 0]

; ---- Transport Bar (kept cohesive when visible) ----
clear trans.*
set trans.size [1060 46]
set trans.size.dockedheight [46]
set trans.size.minmax [650 46 4096 90]
set trans.rew [10 6 34 34 0 0 0 0]
set trans.stop [48 6 34 34 0 0 0 0]
set trans.play [86 6 34 34 0 0 0 0]
set trans.pause [124 6 34 34 0 0 0 0]
set trans.rec [162 6 34 34 0 0 0 0]
set trans.fwd [202 6 28 34 0 0 0 0]
set trans.repeat [234 6 34 34 0 0 0 0]
set trans.status [282 8 230 30 0 0 0 0]
set trans.status.color [74 59 87]
set trans.bpm.tap [522 10 56 26 0 0 0 0]
set trans.bpm.edit [584 10 64 26 0 0 0 0]
set trans.bpm.edit.color [74 59 87]
set trans.curtimesig w<1140 [0] [662 10 58 26]
set trans.curtimesig.color [99 78 147 255 0 0 0 0]
set trans.sel w<1520 [0] [736 10 362 26]
set trans.sel.color [95 74 134 255 0 0 0 0]
set trans.rate w<1660 [0] [1110 10 104 26]
set trans.rate.color [99 78 147 255 0 0 0 0]
'''

def rgb_int(c):
    return int(c[0]) + (int(c[1]) << 8) + (int(c[2]) << 16)

def build_theme_file():
    from light_colors import light_colors
    cols = light_colors()
    lines = ["[REAPER]", "ui_img=MarinePocketStage", "ui_img_path=MarinePocketStage", "", "[color theme]"]
    for k, v in cols.items():
        lines.append('%s=%d' % (k, rgb_int(v)))
    lines.extend(['timesel_drawmode=139264','itembg_drawmode=196608','col_gridlines1dm=142336','col_gridlines2dm=158720','col_gridlines3dm=167936'])
    open(os.path.join(OUT, 'MarinePocketStage.ReaperTheme'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    open(os.path.join(UI, 'rtconfig.txt'), 'w', encoding='utf-8').write(RTCONFIG + '\n' + pan_dial.layouts() +
          '\nLayout "TCP - 柔光原卡片" "Classic"\n  set tcp.label.color [72 54 100 255 0 0 0 0]\n  set tcp.custom.nameMist [0]\nEndLayout\n')

def zip_theme():
    zp = os.path.join(OUT, 'MarinePocketStage.ReaperThemeZip')
    with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(OUT, 'MarinePocketStage.ReaperTheme'), 'MarinePocketStage.ReaperTheme')
        for f in sorted(os.listdir(UI)):
            if os.path.isfile(os.path.join(UI,f)):
                z.write(os.path.join(UI, f), 'MarinePocketStage/' + f)
        for item in ('tcp_bg.png','tcp_bgsel.png','tcp_namebg.png','track_mute_off.png','track_solo_off.png','track_recarm_off.png','track_fx_empty.png'):
            z.write(os.path.join(UI,'Classic',item),'MarinePocketStage/Classic/'+item)
        # Pan stacks have explicit 100/150/200% variants. REAPER selects the
        # matching folder through misc_dpi_translate instead of resampling the
        # 27px control while the mouse is in a fine-adjust gesture.
        for dpi in ('150','200'):
            for name in (
                'gen_panbg_horz.png', 'gen_volbg_horz.png', 'gen_volbg_vert.png',
                'mcp_pan_knob_large.png', 'mcp_pan_knob_small.png',
                'mcp_volbg.png', 'mcp_volthumb.png', 'mcp_master_volthumb.png',
                'tcp_pan_knob_large.png', 'tcp_pan_knob_small.png',
                'tcp_panbg.png', 'tcp_volbg.png', 'tcp_volthumb.png',
            ):
                f=os.path.join(UI,dpi,name)
                if os.path.isfile(f): z.write(f,'MarinePocketStage/'+dpi+'/'+name)
            for sub in ('','PanA','PanB'):
                for panel in ('tcp','mcp'):
                    f=panel+'_pan_knob_stack.png'
                    rel=os.path.join(dpi,sub,f) if sub else os.path.join(dpi,f)
                    z.write(os.path.join(UI,rel), 'MarinePocketStage/'+rel.replace('\\','/'))
    import mixer, piano, deck_button
    from pathlib import Path
    path = Path(zp)
    path.write_bytes(deck_button.apply(piano.apply(mixer.apply(path.read_bytes(), False), False), False))
    return zp

def contact_sheet():
    files = sorted(f for f in os.listdir(UI) if f.endswith('.png'))
    items = [(f, Image.open(os.path.join(UI, f)).convert('RGBA')) for f in files]
    W = 1400
    x = y = 12
    rowh = 0
    sheet = Image.new('RGBA', (W, 1800), (243, 236, 244, 255))
    d = ImageDraw.Draw(sheet)
    for f, im in items:
        if f.endswith('_pan_knob_stack.png'):
            # Show five distinct states instead of squashing all the frames to a hairline.
            indices = (0,50,100,150,200)
            w,h=im.width,pan_dial.SIZE
            samples = Image.new('RGBA',(w*len(indices),h))
            for j,k in enumerate(indices):
                samples.paste(im.crop((0,h*k,w,h*(k+1))),(j*w,0))
            im=samples
        scale = 1 if im.height <= 120 else 120.0 / im.height
        show = im if scale == 1 else im.resize((max(1, int(im.width * scale)), 120), Image.NEAREST)
        tw = max(show.width, int(len(f) * 6.2))
        if x + tw + 16 > W:
            x = 12; y += rowh + 26; rowh = 0
        d.text((x, y), f, fill=(74, 59, 87, 255))
        sheet.alpha_composite(show, (x, y + 14))
        x += tw + 16
        rowh = max(rowh, show.height + 4)
    sheet.crop((0, 0, W, min(1800, y + rowh + 40))).convert('RGB').save(os.path.join(PREV, 'theme_assets_sheet.png'))


if __name__ == '__main__':
    # Clean stale files from UI folder first
    for f in os.listdir(UI):
        if os.path.isfile(os.path.join(UI,f)):
            os.remove(os.path.join(UI, f))
    os.makedirs(os.path.join(UI,'Classic'),exist_ok=True)
    build_tcp_classic(False); build_tcp_classic(True)
    build_tcp(False); build_tcp(True)
    build_mcp('mcp_bg.png', 84, 320, False, False)
    build_mcp('mcp_bgsel.png', 84, 320, True, False)
    build_mcp('mcp_mainbg.png', 120, 320, False, True)
    build_mcp('mcp_mainbgsel.png', 120, 320, True, True)
    sticker_and_labels()
    os.replace(os.path.join(UI,'tcp_namebg.png'),os.path.join(UI,'Classic','tcp_namebg.png'))
    tcp_name_veil()
    build_scrollbar()
    build_item_buttons()
    build_item(False); build_item(True)
    build_meters()
    # Provide BOTH tcp_/mcp_ AND gen_ rails so REAPER 7 always draws our soft pill groove!
    build_rail_h('gen_volbg_horz.png'); build_rail_h('gen_panbg_horz.png')
    build_rail_h('tcp_volbg.png'); build_rail_h('tcp_panbg.png')
    build_rail_v('gen_volbg_vert.png'); build_rail_v('mcp_volbg.png')
    # Soft rounded pink/gold capsule thumbs (no black border!)
    build_thumb('tcp_volthumb.png', 16, 18, PINK, BORDER_THUMB, WHITE)
    build_thumb('mcp_volthumb.png', 22, 24, PINK, BORDER_THUMB, WHITE)
    build_thumb('mcp_master_volthumb.png', 26, 28, YELLOW_S, BORDER_GOLD, WHITE)
    # REAPER composites the generic knob underneath transparent PAN pixels.
    # Supply empty PAN-only backing images so the iris and arc stay separated.
    for panel in ('tcp','mcp'):
        for category,side in (('small',27),('large',40)):
            save(Image.new('RGBA',(side,side)),panel+'_pan_knob_'+category+'.png')
    pan_dial.save_all(UI)
    dpi_theme_assets()
    pan_dial.preview(PREV)
    build_knob('gen_knob_bg_small.png', 26)
    build_knob('gen_knob_bg_large.png', 40)
    build_track_buttons()
    window_keys()
    build_transport()
    build_toolbar_icons()
    build_theme_file()
    zp = zip_theme()
    contact_sheet()
    print('built', zp, os.path.getsize(zp), 'bytes,', len(zipfile.ZipFile(zp).namelist()), 'archive entries')
