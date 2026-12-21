"""Small, bounded specular highlights for Pocket Stage's native UI generator.
Source-over arithmetic keeps the dynamic track-colour layer underneath the glass.
All highlights go on before text, glyphs, meters and nine-slice guides.
"""
import math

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

def title(im,tcp=False,selected=False,master=False):
    """Tint the card without shading the name baseline or shifting the track hue."""
    w,h=im.size
    first=3 if tcp else 5
    right=w-28 if tcp else w-7
    base=29 if tcp else 27
    for x in range(6,right):
        u=(x-6)/(right-6)
        fade=min(1,(x-5)/6,(right-x)/6)
        # Keep a single soft diagonal ribbon. No dark band underneath it.
        for y in range(first,base):
            if not tcp and not master and y>first:
                im.putpixel((x,y),(255,251,255,115 if selected else 96))
            if y==first: light(im,x,y,WHITE,.59*fade)
            if y<first+6: light(im,x,y,WHITE,.105*fade*(first+6-y)/6)
            if tcp:
                q=x+.89*y
                strength=.28*streak(q-129,25)+.17*streak(q-154,6)
                if strength:
                    c=im.getpixel((x,y))
                    im.putpixel((x,y),(*blend(c[:3],WHITE,strength),c[3]))
            elif x>7:
                q=x+.74*y
                light(im,x,y,WHITE,.20*streak(q-23,10)+.12*streak(q-34,3))
            if y==base-1: light(im,x,y,WHITE,.22*fade)
    # An even, pearlescent colour wash. Keep the cream centre at full opacity.
    left=5 if tcp else 4
    end=h-8 if tcp else h-9
    for y in range(30 if tcp else 29,end):
        if tcp and y in (58,59): continue
        wash=min(1,abs(y-50)/34) if tcp else .62+.38*streak(y-49,55)
        for x in range(left,w-left-1):
            if y>=end-3 and min(x-left,w-left-2-x)<3: continue
            haze=blend((213,226,255),(255,213,236),x/w)
            rgb=blend((253,249,251),haze,.13*wash)
            if selected: rgb=blend(rgb,(255,242,210),.11*wash)
            alpha=255 if master else 255-round(18*wash)
            im.putpixel((x,y),(*rgb,alpha))
            if y==30: light(im,x,y,(168,151,216),.10)
    for y in range(9,end-2):
        light(im,left-1,y,WHITE,.57)
        light(im,w-left-1,y,WHITE,.53)
    for x in range(8,w-9):
        light(im,x,end,WHITE,.48)

def well(im,x,y,w,h):
    """A low-contrast wash across a flat fader bed."""
    for dx in range(w):
        c=blend((235,230,248),(247,239,248),dx/(w-1))
        for dy in range(h):
            if min(dy,h-1-dy)<3 and min(dx,w-1-dx)<3: continue
            im.putpixel((x+dx,y+dy),(*c,255))

def readout(im):
    w,h=im.size
    for x in range(4,w-4):
        for y in range(2,h-2):
            if y<6: light(im,x,y,(139,118,184),.07*(6-y)/4)
            if y>10: light(im,x,y,WHITE,.24*(y-10)/4)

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

def rail(im,vertical):
    # Muted lilac rail. Neither edge should read as a second moving line.
    profile=[(198,184,216),(217,207,230),(219,209,233),
             (222,212,235),(226,217,238),(207,192,224)]
    length=im.height if vertical else im.width
    for j,c in enumerate(profile):
        start=(4,3,2,2,3,4)[j]
        for i in range(start,length-start):
            im.putpixel((8+j,i) if vertical else (i,6+j),(*c,255))

def thumb(im,gold=False):
    """Strawberry or lemon enamel with a small off-centre glint."""
    w,h=im.size
    top,foot=(((255,222,104),(249,201,64)) if gold
              else ((255,161,189),(242,128,163)))
    for y in range(1,h-2):
        c=blend(top,foot,(y-1)/(h-4))
        for x in range(1,w-1):
            if x in (1,w-2) and y in (1,h-3): continue
            im.putpixel((x,y),(*c,255))
            if y==1 and 2<x<w-3: light(im,x,y,WHITE,.53)
            light(im,x,y,WHITE,.20*streak(x+.9*y-w*.36,4)*max(0,1-y/(h*.54)))
    for x in range(3,w-2):
        im.putpixel((x,h-1),(137,109,160,30))

def item(im,selected):
    """Diffuse a flat reflection over the track colour. Keep note-row RGBA exact."""
    w,h=im.size
    # These exact, opaque inner edges also key the optional wallpaper reflection.
    line=(255,246,229,255) if selected else (249,248,254,255)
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
                light(im,x,y,(255,222,106) if selected else WHITE,.84 if selected else .28)
            if side<3:
                light(im,x,y,WHITE,(.38,.12,.045)[side])
            if side==0 and selected:
                im.putpixel((x,y),(255,225,105,255))
