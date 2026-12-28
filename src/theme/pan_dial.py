"""Hand-drawn Marine dials A/B/C. The host chooses one complete sprite.
No stock pointer, text, tick marks, or separate numeric element on the dial.
"""
import math
from pathlib import Path
import sys
from functools import lru_cache
from PIL import Image,ImageDraw,ImageColor

import pxfont

SIZE=27
STEPS=100
SPAN=135
SCALE=6
DPI_SIZES={100:SIZE,150:41,200:54}
DAY_INK=('#237AC4','#C5840A','#CE3D77')
NIGHT_INK=('#6EB8F2','#F8CE22','#F38DAE')
BERRY='#F38DAE'
KINDS={'A':'糖果圆钮','B':'马卡龙弧光钮','C':'天使爱心钮'}

def color(pos,night=False):
    # The bright night inks disappear against the pale daytime face.
    left,center,right=NIGHT_INK if night else DAY_INK
    return left if pos<0 else right if pos>0 else center

def point(degrees,r):
    a=math.radians(degrees)
    return (SIZE*.5+r*math.sin(a),SIZE*.5-r*math.cos(a))

def xy(pt):
    return tuple(round(k*SCALE-.5) for k in pt)

def dot(draw,pt,r,fill):
    x,y=pt
    draw.ellipse((round((x-r)*SCALE),round((y-r)*SCALE),
                  round((x+r)*SCALE)-1,round((y+r)*SCALE)-1),fill=fill)

def stroke(draw,p,q,width,fill):
    draw.line((xy(p),xy(q)),fill=fill,width=round(width*SCALE))
    dot(draw,p,width/2,fill)
    dot(draw,q,width/2,fill)

def arc(draw,start,end,fill):
    # One soft two-pixel stroke. No dark inner or outer border.
    a,b=sorted((start,end))
    draw.arc((0,0,SIZE*SCALE-1,SIZE*SCALE-1),a-90,b-90,fill=fill,width=SCALE*2)
    for angle in (a,b):
        dot(draw,point(angle,12.5),1,fill)

@lru_cache(maxsize=6)
def shell(style,night=False):
    im=Image.new('RGBA',(SIZE*SCALE,)*2)
    d=ImageDraw.Draw(im)
    center=(SIZE/2,SIZE/2)
    rail,rim,foot,face,shade=(
        ('#536286','#7989B1','#131B2D','#36415E','#2D3752') if night else
        ('#BACCF0','#8EA0D4','#7383B6','#F5F8FF','#E2EBFB'))
    radius=12.3 if style=='A' else 9.75
    if style!='A':
        arc(d,-SPAN,SPAN,rail)
    dot(d,(13.5,14.4),radius,foot)
    dot(d,center,radius,rim)
    # One diagonal plane, aligned with the cut on the track keys.
    mask=Image.new('L',im.size)
    dot(ImageDraw.Draw(mask),center,radius-1,255)
    plate=Image.new('RGBA',im.size,face)
    w=plate.width
    ImageDraw.Draw(plate).polygon(((w,0),(w,w),(w//2,w)),fill=shade)
    im.paste(plate,mask=mask)
    return im

def frame(pos,style='C',night=False,size=SIZE):
    assert -STEPS<=pos<=STEPS and style in KINDS
    im=shell(style,night).copy()
    d=ImageDraw.Draw(im)
    degrees=SPAN*pos/STEPS
    ink=color(pos,night)
    if style=='A':
        stroke(d,point(degrees,3.0),point(degrees,8.55),2.1,ink)
    elif style=='C' and not pos:
        # Leave the entire face clear except for one 7x6 pixel heart.
        dot(d,(13.5,1.55),1.52,ink)
    else:
        if pos:
            arc(d,0,degrees,ink)
        dot(d,point(degrees,6),1.78,ink)
    out=im.resize((size,size),Image.Resampling.BOX)
    if style=='C' and not pos:
        # At 150% the 7x6 heart occupies 11x9 pixels, not a 2x sprite.
        heart=Image.new('RGBA',(7,6))
        pxfont.draw_sprite(ImageDraw.Draw(heart),'heart',0,0,1,ImageColor.getrgb(BERRY))
        w,h=round(7*size/SIZE),round(6*size/SIZE)
        heart=heart.resize((w,h),Image.Resampling.NEAREST)
        out.alpha_composite(heart,((size-w)//2,(size-h+1)//2))
    return out

def stack(style,night=False,size=SIZE):
    im=Image.new('RGBA',(size,(2*STEPS+1)*size))
    for k in range(-STEPS,STEPS+1):
        im.paste(frame(k,style,night,size),(0,(k+STEPS)*size))
    return im

def save_all(folder):
    for dpi,size in DPI_SIZES.items():
        root=Path(folder) if dpi==100 else Path(folder)/str(dpi)
        for style in KINDS:
            target=root if style=='C' else root/('Pan'+style)
            target.mkdir(parents=True,exist_ok=True)
            strip=stack(style,size=size)
            for panel in ('tcp','mcp'):
                strip.save(target/(panel+'_pan_knob_stack.png'),optimize=True)

def layouts():
    result=[]
    for style,name in KINDS.items():
        title='"PAN '+style+' - '+name+'"'
        sub=' "Pan'+style+'"' if style!='C' else ''
        result+=['Layout '+title+sub,'  set tcp.pan .','  set mcp.pan .',
                 '  set master.mcp.pan .','EndLayout','GlobalLayout '+title,'']
    return '\n'.join(result)

def preview(directory):
    # Use the actual 27 px frames under each enlarged sample.
    w,h=876,421
    image=Image.new('RGB',(w,h),'#F3EDF6')
    d=ImageDraw.Draw(image)
    def text(s,x,y,c='#766394',scale=1):
        pxfont.draw(None,d,s,x,y,scale,ImageColor.getrgb(c))
    d.rounded_rectangle((8,8,w-9,40),radius=6,fill='#8E7CB9')
    text('MARINE // PAN',21,18,'#FFFEFF',2)
    text('POCKET STAGE',w-98,21,'#FFFBFE')
    vals=(-100,-65,-30,-5,0,5,30,65,100)
    for j,(style,title) in enumerate(zip(KINDS,('CANDY','MACARON','ANGEL HEART'))):
        y=49+j*123
        d.rounded_rectangle((9,y,w-10,y+116),radius=9,fill='#FFFEFF',outline='#D8C9E8')
        text(style,26,y+20,'#8870AB',3)
        text(title,26,y+52,'#766394')
        if style=='C': text('DEFAULT',26,y+73,'#CB5783')
        for i,p in enumerate(vals):
            cx=149+i*85
            dial=frame(p,style)
            large=dial.resize((54,54),Image.Resampling.NEAREST)
            image.paste(large,(cx-27,y+8),large)
            image.paste(dial,(cx-13,y+67),dial)
            label='C' if p==0 else str(abs(p))+('L' if p<0 else 'R')
            text(label,cx-pxfont.measure(label)//2,y+101,'#3B83BE' if p<0 else '#C95382' if p>0 else '#94701C')
    image.save(Path(directory)/'PAN_声像刻度.png')

if __name__=='__main__':
    preview(Path(__file__).resolve().parents[2]/'build'/'previews')
