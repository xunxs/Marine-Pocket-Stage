"""Static native transport art for Midnight Stage. WALTER places each piece in free space."""
from math import sin
from PIL import Image, ImageDraw
from build_theme import guides, transport_key, transport_plate
from glass import blend, readout
from stage_art import sprite

GOLD = '#E6C896'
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


def surface(filename, size):
    name = filename.removeprefix('transport_').removesuffix('.png')
    if name == 'bg':
        return transport_plate(night=True)
    if name.endswith('_bg'):
        field = Image.new('RGBA', size)
        # The native tempo field uses dark ink on gold in both themes.
        readout(field,night=name!='bpm_bg',gold=name=='bpm_bg',recessed=name=='status_bg')
        return guides(field,6,6,6,6)
    return transport_key(name,night=True)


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
        # The translucent deck key occupies the old badge slot. Keep its backing clear.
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
