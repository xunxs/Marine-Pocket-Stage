"""Static native transport art for Midnight Stage. WALTER places each piece in free space."""
from math import sin
from PIL import Image, ImageDraw, ImageColor
import pxfont
from build_theme import (guides, icon_home, icon_end, icon_play, icon_pause, icon_rec_t,
                         icon_loop, tri3_states)
from stage_art import sprite, txt, wings

GOLD = '#E6C896'
PINK = '#F19ABA'
ICE = '#D1DAF9'
MINT = '#8AE6CF'
HEIGHT = 46
# Fixed sizes in WALTER units keep the sprite grid and the portrait undistorted.
ART = (400, 224, 142)
SKY = (880, 540, 300, 146)


def layout(text):
    # Use a little of the empty space around Tap for the localized play state.
    # Keep BPM and every control to its right at the original position.
    text = text.replace('set trans.status [282 8 230 30 0 0 0 0]',
                        'set trans.status [282 8 256 30 0 0 0 0]\nset trans.status.margin [5 0 5 0]')
    text = text.replace('set trans.bpm.tap [522 10 56 26 0 0 0 0]',
                        'set trans.bpm.tap [542 10 38 26 0 0 0 0]')
    anchor, = (line for line in text.splitlines() if line.startswith('set trans.rate.color '))
    # Measure the last field actually present after REAPER evaluates the layout.
    rules = [anchor,
             'set marineLast trans.rate{2}>0 trans.rate trans.sel{2}>0 trans.sel '
             'trans.curtimesig{2}>0 trans.curtimesig trans.bpm.edit',
             'set marineStop + marineLast{0} marineLast{2}',
             'set marineRoom - w marineStop{0}']
    # Keep a gutter next to the live controls. Images have no mouse actions.
    for group, widths, room in [('Scene', ART, 'marineRoom'), ('Sky', SKY, 'marineSlack')]:
        if group == 'Sky':
            rules.append('set marineSlack - marineRoom marineSceneW{0}')
        var = 'marine' + group
        choice = ''.join(f'{room}{{0}}>{w+9} {w} ' for w in widths)
        rules.append(f'set {var}W {choice}0')
        start = 'w' if group == 'Scene' else 'marineSceneX'
        rules.append(f'set {var}X - {start} {var}W{{0}}')
        for width in widths:
            item = 'trans.custom.' + var + str(width)
            rules.append(f"custom {item} '' 0 '' 'marine_{group.lower()}{width}'")
            rules.append(f'set {item} {var}W{{0}}<{width} [0] {var}W{{0}}>{width} [0] '
                         f'[{var}X{{0}} 0 {width} {HEIGHT}]')
    return text.replace(anchor, '\n'.join(rules))


def blend(a, b, t):
    return tuple(round(x+(y-x)*t) for x, y in zip(a,b))


def panel(size):
    w,h = size
    im = Image.new('RGBA', size)
    d = ImageDraw.Draw(im)
    for y in range(1,h-1):
        d.line((1,y,w-2,y), blend((36,43,68),(26,32,53),y/(h-1)))
    d.line((1,1,w-2,1),'#4D5777')
    d.line((1,h-3,w-2,h-3),'#745778')
    d.line((1,h-2,w-2,h-2),'#181D31')
    return guides(im, 24, 24, 6, 6)


def field(size, kind):
    w,h = size
    im = Image.new('RGBA',size)
    d = ImageDraw.Draw(im)
    rim,fill = {'bpm':('#CAA576',GOLD), 'status':('#576187','#1B2036'),
                'edit':('#596384','#2A324C')}[kind]
    d.rounded_rectangle((1,1,w-2,h-2),4,fill=rim)
    d.rounded_rectangle((2,2,w-3,h-3),3,fill=fill)
    return guides(im,6,6,6,6)


def keystrip(size, name):
    w,h = size[0]//3, size[1]
    action = name.split('_')[1]
    active = name.endswith('_on')
    ink = {'play':MINT,'record':PINK,'pause':'#CDC0E9'}.get(action, ICE)
    fill,edge = '#303A56','#56638A'
    if active:
        fill,edge,ink = {
            'play':('#32645F','#82CFBF','#C3FFEB'),
            'pause':('#544776','#BB9EDB','#F1E4FF'),
            'record':('#944560',PINK,'#FFE9F1'),
            'repeat':('#50477E','#AE9BDD','#F2E8FF'),
        }[action]
    icon = {'home':icon_home,'end':icon_end,'play':icon_play,'pause':icon_pause,
            'record':icon_rec_t,'repeat':icon_loop}.get(action)
    states = []
    for state in range(3):
        im = Image.new('RGBA',(w,h))
        d = ImageDraw.Draw(im)
        tint = '#111528' if state==2 else '#C6C7F9'
        face = blend(ImageColor.getrgb(fill),ImageColor.getrgb(tint),(0,.13,.22)[state])
        d.rounded_rectangle((0,0,w-1,h-1),5,fill=face,outline=edge if state!=1 else '#BCA8DB')
        d.line((4,1,w-5,1),blend(face,(210,212,255),.13) if state!=2 else '#272D43')
        if action=='stop':
            d.rectangle((w//2-6,h//2-6,w//2+5,h//2+5),fill=ink)
        elif action=='tap':
            txt(d,'TAP',(w-pxfont.measure('TAP'))//2,(h-7)//2,1,ink)
        else:
            icon(d,w,h,ImageColor.getrgb(ink))
        states.append(im)
    return tri3_states(*states)


def surface(filename, size):
    name = filename.removesuffix('.png')
    if name == 'transport_bg':
        return panel(size)
    if name.endswith('_bg'):
        return field(size,name.split('_')[1])
    return keystrip(size,name)


def badge(d, x):
    d.rounded_rectangle((x,8,x+143,37),7,fill='#272B49',outline='#9C86B9')
    d.line((x+7,9,x+136,9),'#51466C')
    wings(d,x+23,17,3,1,'#A597D0','#C3C2EF','#E9EAFF')
    sprite(d,'heart',x+20,19,PINK)
    for text, scale, y, color in [('MARINE',2,12,'#F3B1CE'),('POCKET STAGE',1,27,'#CACCF4')]:
        txt(d,text,x+81-(pxfont.measure(text)*scale)//2,y,scale,color)
    sprite(d,'spark',x+127,14,GOLD)
    d.point((x+125,24),'#AA99C1')


def ticket(width, photo):
    im = Image.new('RGBA',(width,HEIGHT))
    d = ImageDraw.Draw(im)
    # Clip the original stage frame through a banner viewport, at its native aspect.
    w,h = min(width,246),43
    span = min(photo.width, 258*w/h)
    left = min(photo.width-span, max(0,553 - span*.41))
    top = 148 - span*h/w/2
    frame = photo.resize((w,h),Image.Resampling.LANCZOS,box=(left,top,left+span,top+span*h/w))
    mask = Image.new('L',(w,h))
    md = ImageDraw.Draw(mask)
    for i in range(w):
        t = min(1,i/44)
        # Dampen the bright stage light at the outer edge.
        md.line((i,0,i,h-1),round((226-118*(i/w)**4)*t*t*(3-2*t)))
    im.paste(frame.convert('RGBA'),(width-w,1))
    alpha = Image.new('L',im.size)
    alpha.paste(mask,(width-w,1))
    im.putalpha(alpha)
    if width == ART[0]:
        badge(d,27)
        sprite(d,'spark',6,20,'#9288B7')
        sprite(d,'spark',180,9,'#C4ADC8')
        d.point((193,28),GOLD)
    for x,y,c in [(48,10,'#CAB4EA'),(34,29,'#ECC3D5'),(16,16,GOLD)]:
        sprite(d,'spark',width-x,y,c)
    return im


def sky(width):
    """Fine pixel arcs bridge wide docks. The fixed patterns never stretch or animate."""
    im = Image.new('RGBA',(width,HEIGHT))
    d = ImageDraw.Draw(im)
    for x in range(width):
        t = x/width
        fade = min(1,x/48,(width-x)/44)
        tone = blend((107,165,219),(217,133,188),t)
        for j in (0,1):
            y = round(32+sin(x/82+.5)*4 + sin(x/39+j*.85)*(7-j*3))
            d.point((x,y),tone+(round((81-j*35)*fade),))
    for i,x in enumerate(range(28,width-12,51)):
        y = (20,9,25,13,29,18,8)[i%7]
        sprite(d,'spark',x,y,('#7384B0','#B291B2','#7A78A2','#9A94C4')[i%4])
        d.point((x+17,y+5),'#77718E')
        d.point((x-9,y-4),'#645E83')
    return im


def pieces(photo):
    for w in ART:
        yield 'marine_scene'+str(w), ticket(w,photo)
    for w in SKY:
        yield 'marine_sky'+str(w), sky(w)
