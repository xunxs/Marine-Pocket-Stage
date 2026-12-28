"""Night rendering of the Marine WALTER layout. Never writes the source theme."""
import io, re, sys, zipfile
from pathlib import Path
from functools import lru_cache
from PIL import Image,ImageDraw,ImageColor
ROOT=Path(__file__).resolve().parent
REPO=ROOT.parents[1]
sys.path.insert(0,str(REPO/'src/theme'))
from light_colors import light_colors, selection_colors
from stage_art import charm,txt,sprite,wings,card_portrait
import pxfont,pan_dial,deck_button,build_theme,glass,strip_controls
from src.theme import mixer, night_transport, piano, quiet
from build_theme import guides,rgb_int,theme_color,selected_item,knob_assets
N='MarinePocketStage_Night'
S='#141826'
F='#1F2438'
E='#434D6B'
INK='#EAE6F5'
B='#303954'
def rgb(s):
    return ImageColor.getrgb(s)
def mix(a,b,t):
    return tuple(round(x+(y-x)*t) for x,y in zip(a,b))
def colors():
    c=light_colors()
    def layer(color,keys):
        for k in keys.split():
            c[k]=rgb(color)
    layer(S,'col_main_bg col_main_bg2 col_toolbar_bg col_trans_bg windowtab_bg docker_bg docker_shadow col_tracklistbg col_mixerbg col_main_textshadow io_3dsh inactive_take_overlay_col')
    layer(F,'col_main_editbk col_transport_editbk col_buttonbg docker_unselface midieditorlist_bg genlist_bg score_bg')
    layer('#161A29','col_arrangebg col_tr1_bg midieditorlist_bg2')
    layer('#1B2032','col_tr2_bg')
    layer('#222D43','selcol_tr1_bg')
    layer('#27324A','selcol_tr2_bg')
    layer('#2C3249','col_tr1_divline col_tr2_divline col_envlane1_divline col_envlane2_divline col_main_3dhl col_main_3dsh docker_selface col_toolbar_frame io_3dhl genlist_grid midieditorlist_grid')
    layer('#394260','col_gridlines col_main_resize2 col_seltrack2')
    layer('#495578','col_gridlines2 col_seltrack tcp_list_scrollbar mcp_list_scrollbar')
    layer('#667499','col_gridlines3')
    layer('#B6B7D4','col_main_text2 col_offlinetext docker_text genlist_hilite io_text midieditorlist_fg2 midieditorlist_selfg2 mcp_sends_normal')
    layer(INK,'col_main_text col_toolbar_text col_trans_fg col_tsigmark ts_lane_text docker_text_sel genlist_fg genlist_selfg genlist_seliafg midieditorlist_fg midieditorlist_selfg midieditorlist_seliafg score_fg marker_lane_text region_lane_text col_mi_label col_mi_label_float col_stretchmarker_text col_vuintcol')
    layer('#F8CE22','playcursor_color marker take_marker')
    layer('#F08DAE','col_cursor col_toolbar_text_on col_env1 col_mi_fade2')
    layer('#B9DCFB','col_tr1_peaks col_tr2_peaks col_mi_fg col_mi_fg2 col_peaksedge col_peaksedge2 mcp_fx_normal mcp_fxparm_normal mcp_sends_levels')
    c.update(selection_colors(True))
    layer('#344468','col_mi_bg col_mi_bg2 col_peaksbg genlist_selbg genlist_hilite_sel midieditorlist_selbg midieditorlist_seliabg genlist_seliabg score_timesel')
    layer('#493759','ts_lane_bg midieditorlist_selbg2')
    layer('#303653','col_tl_bg')
    layer('#213A51','marker_lane_bg')
    layer('#36304D','region_lane_bg')
    layer('#61537A','col_tl_bgsel timesig_sel_bg col_tl_bgsel2')
    layer('#D1DBF3','col_tl_fg')
    layer('#B0BCD9','col_tl_fg2')
    c.update(mixer.meter_colors(True))
    c.update(piano.piano_colors(True))
    layer('#927AB2','col_env3')
    layer('#91A8E7','col_env8 col_env15')
    layer('#EFF0FF','col_tr1_text col_tr2_text')
    layer('#413753','col_tr1_bgsel col_tr2_bgsel')
    layer('#414E7B','docker_selface')
    layer('#CBD5F3','docker_text')
    layer('#7E91C5','mcp_list_scrollbar')
    c.update(mixer.slot_colors(True))
    return c
def theme():
    a=['[REAPER]','ui_img='+N,'ui_img_path='+N,*build_theme.title_fonts(),'','[color theme]']
    a.extend(k+'='+str(theme_color(k,v)) for k,v in colors().items())
    a.extend(['timesel_drawmode=139264','itembg_drawmode=196608','col_gridlines1dm=142336','col_gridlines2dm=158720','col_gridlines3dm=167936'])
    return ('\n'.join(a)+'\n').encode()
def color_field(panel):
    # Keep the native custom RGB continuous, including user-defined colours.
    # Cap the gain on saturated tracks, but recover chroma in pastel ones.
    rect=('h<24 [0] h<28 [2 3 272 20 0 0 1 0] [9 3 265 24 0 0 1 0]'
          if panel=='tcp' else '[4 3 76 23 0 0 0 0]')
    return f"""set msRGB [trackcolor_r trackcolor_g trackcolor_b]
set msHigh trackcolor_r>trackcolor_g trackcolor_r trackcolor_g
set msHigh msHigh{{0}}>trackcolor_b msHigh trackcolor_b
set msLow trackcolor_r<trackcolor_g trackcolor_r trackcolor_g
set msLow msLow{{0}}<trackcolor_b msLow trackcolor_b
set msRange - msHigh msLow
set msGain msRange{{0}}>64 / 93 msRange{{0}} 1.46
set msY / + + * trackcolor_r 270 * trackcolor_g 640 * trackcolor_b 90 1000
set msLift msY{{0}}>202 4 msY{{0}}<125 -14 * 0.23 - msY 185
set msBase + [99 90 108] msLift{{0}}
set msColor + msBase * msGain{{0}} - msRGB [msY{{0}} msY{{0}} msY{{0}}]
set msWarm trackcolor_r>=trackcolor_g trackcolor_g>trackcolor_b 1 0 0
custom {panel}.custom.marineField
set {panel}.custom.marineField ?trackcolor_valid {rect} [0]
set {panel}.custom.marineField.color [0 0 0 0 msColor{{0}} msColor{{1}} msColor{{2}} 255]
custom {panel}.custom.marineFade '' 0 '' 'marine_fade'
custom {panel}.custom.marineDusk '' 0 '' 'marine_dusk'
set {panel}.custom.marineFade msWarm{{0}}>0 [0] {panel}.custom.marineField
set {panel}.custom.marineDusk msWarm{{0}}>0 {panel}.custom.marineField [0]
front {panel}.custom.marineFade {panel}.custom.marineDusk
"""

def gradient(warm):
    # The same fade stretches with the name. Bend towards rose on the way
    # to gold, so opposing blue and yellow never meet in a grey midpoint.
    fade=Image.new('RGBA',(265,24))
    d=ImageDraw.Draw(fade)
    for x in range(162):
        t=x/162
        t=t*t*(3-2*t)
        color=mix((42,102,166),(185,70,144) if warm else (101,96,191),t)
        d.line((x,0,x,23),(*color,round(255*(1-t*t))))
    return fade

def rtconfig(b):
    s=deck_button.strip(b.decode('utf8'))
    def label(m):
        key=m.group(1)
        if 'meter.readout' in key and 'master' not in key:return m[0]
        if key.strip()=='set trans.bpm.edit.color [':return key+'49 37 59'
        ink='#F8DA91' if 'master.mcp.volume' in key else '#BDC9EC' if any(x in key for x in ('pan','trackidx','volume','meter')) else '#EFF2FF'
        if key.strip().startswith(('set tcp.label.', 'set mcp.label.', 'set master.mcp.label.')):ink='#F5F6FF'
        return key+' '.join(map(str,rgb(ink)))
    s=re.sub(r'(?m)^( *set [^\n ]+\.color \[)\d+ \d+ \d+',label,s)
    s=re.sub(r'(?m)^(set master\.mcp\.meter\.scale\.color\.unlit\.\w+ \[)104 86 132 215',r'\g<1>168 179 212 245',s)
    # Only the night MASTER has narrower padding. TCP keeps the day left edge.
    s=re.sub(r'(?m)^(set master\.mcp\.label\.margin )\[[^\]]+\]',r'\g<1>[2 0 2 0 0.5]',s)
    # Draw the colour field underneath the original editable label and buttons.
    for panel,buttons in (('tcp','recarm label mute solo fx'),('mcp','label')):
        first='set '+panel+'.'+buttons.split()[0]+' '
        s=s.replace(first,color_field(panel)+first,1)
        pan='set '+panel+'.pan '
        s=s.replace(pan,'front '+' '.join(panel+'.'+key for key in buttons.split())+'\n'+pan,1)
    s=s.replace('tcp_vol_zeroline AA8D70AD','tcp_vol_zeroline FFE4DBFF')
    s=s.replace('mcp_vol_zeroline AA8D70AD','mcp_vol_zeroline FFCBBDEB')
    s=night_transport.layout(s)
    return s.replace('AA8D70AD','AA899BC7').encode()
def rr(d,x,y,w,h,k,c):
    d.rounded_rectangle((x,y,x+w-1,y+h-1),radius=k,fill=c)
@lru_cache(None)
def scene():
    with Image.open(ROOT/'assets/arrange/MidnightStage.png') as picture:
        assert picture.size==(1344,756)
        return picture.convert('RGB')
def portrait_slot(im,x,y,w,h):
    d=ImageDraw.Draw(im)
    rr(d,x,y,w,h,6,'#CA83A8' if h<30 else '#9975A5')
    rr(d,x+1,y+1,w-2,h-2,5,'#352D4B')
    width,height=w-4,h-4
    tile=card_portrait(width,height,night=True)
    clip=Image.new('L',tile.size)
    rr(ImageDraw.Draw(clip),0,0,width,height,4,255)
    im.paste(tile,(x+2,y+2),clip)
    sprite(d,'spark',x-1,y+2,'#F0C263')
    sprite(d,'heart5',x+w-6,y+h-7,'#EC87A7')
def header_tint(t,master):
    """Blend through periwinkle, with a translucent end stop over REAPER's live tint."""
    left,bridge,right=(42,102,166),(92,101,194),(12,10,23)
    if master:
        left,bridge,right=(52,88,130),(83,93,161),(96,66,126)
    reveal=0 if master else .43
    a,b,c=(1-t)**2,2*t*(1-t),t*t*(1-reveal)
    opacity=a+b+c
    color=tuple(round((a*l+b*m+c*r)/opacity) for l,m,r in zip(left,bridge,right))
    return color,round(255*opacity)

def tint_card(name,w,h):
    tcp=name.startswith('tcp')
    sel='sel'in name
    master='main'in name
    im=Image.new('RGBA',(w,h),S)
    d=ImageDraw.Draw(im)
    rr(d,2,3,w-3,h-4,8,'#0F1322')
    rr(d,1,1,w-3,h-4,7,'#EA93B6' if sel else '#404965')
    q=3 if sel else 2
    rr(d,q,q,w-2*q-1,h-2*q-2,6,'#2B3049' if sel else F)
    mask=Image.new('1',(w,h))
    md=ImageDraw.Draw(mask)
    rr(md,q,q,w-2*q-1,36,6,1)
    edge=28 if tcp else 27
    # Stop the TCP ribbon at the meter well; preserve the outer rounded corner.
    end=w-26 if tcp else w-q-1
    span=w*(.80 if master else .44 if tcp else .54)
    for x in range(q,end):
        t=max(0,min(1,(x-10)/span))
        t=t*t*(3-2*t)
        tint,a=header_tint(t,master)
        for y in range(q,edge):
            if not mask.getpixel((x,y)):continue
            gloss=(edge-y)/edge*.048
            color=mix(tint,(127,179,221),gloss)
            color=mix(color,(40,130,193),.15)
            if 34<x+y*.72<77:
                color=mix(color,(100,194,255),.075)
            if y==q:color=mix(color,(137,182,227),.33)
            # A narrow colour continuation below the name can carry the full
            # track hue without sacrificing the contrast behind the text.
            opacity=round(a*(1-.76*t)) if not master and y==edge-1 else a
            im.putpixel((x,y),(*color,opacity))
    # Fade the cool tint to the unadorned floor before the stretch band.
    floor=rgb('#2B3049' if sel else F)
    span=30 if tcp else 70
    for y in range(edge+1,edge+span):
        tone=mix(floor,(86,111,197),.105*(1-(y-edge)/span))
        d.line((4,y,w-6,y),tone)
    d.line((5,edge,min(w-7,end-1),edge),fill='#121A2C')
    if tcp:
        d.line((11,58,w-31,58),fill='#3D425E' if sel else '#303950')
        rr(d,w-25,5,18,h-13,5,'#525E82')
        rr(d,w-24,6,16,h-15,4,'#12192D')
        if sel:d.line((6,5,6,23),fill='#F8CE22',width=2)
        guides(im,14,31,61,11)
    else:
        if not master:
            rr(d,7,h-9,w-16,3,1,(23,29,50,78))
            for x in (9,w-17):sprite(d,'heart5' if sel else 'spark',x,61,'#ED84AC' if sel else '#565777')
            for x in (7,w-13):sprite(d,'heart5',x,h-21,'#F894B1' if sel else '#6A6086')
        else:
            portrait_slot(im,8,32,52,46)
            rr(d,6,2,w-13,2,1,'#D9AC48')
        for x,width in ([(10,34),(45,62)] if master else [(14,30),(47,20)]):
            rr(d,x,112,width,h-140,5,'#39435F')
            rr(d,x+1,113,width-2,h-142,4,'#151B2B')
        guides(im,10 if not master else 62,w-13 if not master else 56,121,36)
    return im
def item(name,w,h):
    if '_sel' in name:
        return selected_item(True,w,h)
    im=Image.new('RGBA',(w,h))
    d=ImageDraw.Draw(im)
    rr(d,1,1,w-2,h-2,5,(29,34,62,112))
    rr(d,2,2,w-4,h-4,4,(33,32,62,181))
    d.line((6,2,w-7,2),fill=(102,88,119,60))
    d.line((7,h-4,w-8,h-4),fill=(13,22,40,196))
    return guides(im,56,9,22,10)
@lru_cache(None)
def ui_tone(role,rgba):
    r,g,b,a=rgba
    if not a or (r,g,b)==(255,0,255):return rgba
    Y=(r*30+g*58+b*12)/100
    if role=='fader':
        if min(r,g,b)>234:return (255,230,240,a)
        if g>b+24:return (238,190,69,a)
        return (*mix((122,55,95),(229,127,160),min(1,max(0,(Y-94)/94))),a)
    if role=='wings':
        return (*mix((107,104,153),(211,151,190) if r>g+30 else (163,184,230),max(0,min(1,(Y-155)/90))),a)
    if role=='groove':return (*mix((61,72,99),(17,23,42),max(0,min(1,(Y-161)/80))),a)
    if role=='scroll':
        if min(r,g,b)>248:return (177,188,220,a)
        if r>g+40:return (186,106,145,a)
        if b>g+25 and Y>150:return (92,103,155,a)
    if role=='on':
        if Y<141:return (255,230,243,a)
        if r>g+14:return (145,67,104,a)
        return (68,84,132,a)
    if Y<148:return (244,148,180,a) if r>g+29 else (201,208,244,a)
    if r>g+53 and b>g:return (213,119,157,a)
    if r>b+32 and r>g:return (194,148,67,a)
    if role=='key' and r>g+17 and b>g-3 and Y>210:return (77,50,78,a)
    v=min(1,max(0,(Y-155)/92))
    return (*mix((97,103,145),(42,50,76) if role!='meter' else (16,22,39),v),a)
def label_key(name,w,h):
    """Keep the 5x7 ink fixed on the same centre across all three mouse states."""
    action=name.split('_')[1].split('.')[0]
    text={'mute':'M','solo':'S','fx':'FX','io':'I/O','env':'ENV'}[action]
    face,rim,ink='#2A324C','#586486','#C9D0F4'
    if name in ('track_mute_off.png','track_solo_off.png'):rim='#BAC4EB'
    if name=='track_fx_empty.png':rim,ink='#E689AD','#FFAFCA'
    if name=='track_fx_norm.png':face,rim,ink='#445484','#A5B9EA','#FFF0FA'
    if name=='track_mute_on.png':face,rim,ink='#FFE6F3','#FFE6F3','#445484'
    if name=='track_solo_on.png':face,rim,ink='#914368','#914368','#FFE6F3'
    im=Image.new('RGBA',(w,h))
    d=ImageDraw.Draw(im)
    cell=w//3
    for i in range(3):
        x=cell*i
        rr(d,x,0,cell,h,4,rim if i==0 else '#F29BBB')
        rr(d,x+1,1,cell-2,h-2,3,mix(rgb(face),(220,224,255) if i==1 else (16,18,36),[0,.10,.14][i]))
        txt(d,text,x+(cell-pxfont.measure(text))//2,(h-7)//2,1,ink)
    return im

@lru_cache(maxsize=1)
def item_keys():
    return strip_controls.item_buttons(True)

def surface(path,ref):
    name=path.split('/')[-1]
    w,h=ref.size
    dpi=next((int(n) for n in path.split('/') if n in ('150','200')),100)
    if name in build_theme.TOOLBAR:
        return build_theme.toolbar_key(name,dpi,night=True)
    if name in build_theme.TRACK_KEYS and 'Classic/' not in path:
        return build_theme.track_key(name,night=True)
    if name in ('tcp_volthumb.png','mcp_volthumb.png','mcp_master_volthumb.png'):
        gold=name=='mcp_master_volthumb.png'
        thumb=build_theme.thumb_image(round(w*100/dpi),round(h*100/dpi),
            build_theme.YELLOW_S if gold else build_theme.PINK,
            build_theme.BORDER_GOLD if gold else build_theme.BORDER_THUMB,
            build_theme.WHITE,night=True)
        return thumb.resize((w,h),Image.Resampling.NEAREST)
    if name in ('tcp_volbg.png','mcp_volbg.png','tcp_panbg.png',
                'gen_volbg_horz.png','gen_panbg_horz.png','gen_volbg_vert.png'):
        vertical=name in ('mcp_volbg.png','gen_volbg_vert.png')
        original=Image.new('RGBA',(round(w*100/dpi),round(h*100/dpi)))
        glass.rail(original,vertical,night=True)
        guides(original,*((2,2,10,10) if vertical else (10,10,2,2)))
        return original.resize((w,h),Image.Resampling.NEAREST)
    if name=='scrollbar.png':
        return strip_controls.scrollbar(True)
    if name.startswith('item_') and name in item_keys():
        return item_keys()[name]
    if re.fullmatch(r'(track|mcp)_(mute_(on|off)|solo_(on|off)|fx_(norm|off|empty)|io|env)\.png',name):
        return label_key(name,w,h)
    if name.startswith(('tcp_bg','mcp_bg','mcp_mainbg')):
        im=tint_card(name,w,h)
        if 'mainbg' in name:
            with Image.open(REPO/'src/theme/marine_logo_badge.png') as badge:
                im.alpha_composite(badge.convert('RGBA').resize((27,20),Image.Resampling.LANCZOS),(84,6))
        return im
    if name.startswith('item_bg'):return item(name,w,h)
    if name in ('tcp_idxbg.png','tcp_idxbg_sel.png','mcp_master_vol_label.png',
                'tcp_vol_label.png','tcp_pan_label.png','mcp_vol_label.png'):
        im=Image.new('RGBA',(w,h))
        glass.readout(im,night=True,gold=name in ('tcp_idxbg_sel.png','mcp_master_vol_label.png'))
        return guides(im,6,6,6,6)
    if name=='marine_focus.png':
        im=Image.new('RGBA',ref.size)
        portrait_slot(im,0,0,w,h)
        return im
    if 'name' in name:
        im=Image.new('RGBA',ref.size)
        for x in range(w):
            for y in range(h):
                if ref.getpixel((x,y))[:3]==(255,0,255):im.putpixel((x,y),(255,0,255,255))
        return im
    if 'pan_knob_stack' in name:
        style='A' if 'PanA/' in path else 'B' if 'PanB/' in path else 'C'
        size=next((pan_dial.DPI_SIZES[int(part)] for part in path.split('/')
                   if part.isdigit() and int(part) in pan_dial.DPI_SIZES),pan_dial.SIZE)
        return pan_dial.stack(style,night=True,size=size)
    if name.startswith('transport_'):
        return night_transport.surface(name,ref.size)
    role='fader' if 'thumb' in name else 'groove' if 'volbg' in name or 'panbg' in name else 'wings' if 'marine_wings' in name else 'scroll' if name=='scrollbar.png' else 'on' if name.endswith('_on.png') or name=='track_fx_norm.png' else 'key'
    im=Image.new('RGBA',ref.size)
    im.putdata([ui_tone(role,x) for x in ref.getdata()])
    return im
def write_knobs(out, folder, night):
    for name, image in knob_assets(night):
        buf=io.BytesIO()
        image.save(buf,format='PNG')
        out.writestr(zipfile.ZipInfo(folder+'/'+name,(2026,12,21,0,0,0)),buf.getvalue(),zipfile.ZIP_DEFLATED)

def create(day):
    stream=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(day)) as z,zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED) as out:
        for path in z.namelist():
            if path.endswith(('/item_volknob.png','/item_volknob_hidpi.png')):continue
            if path.rsplit('/',1)[-1].startswith(('marine_open','marine_hide','marine_deckPortrait')):continue
            raw=z.read(path)
            if path.endswith('.ReaperTheme'):data=theme()
            elif path.endswith('rtconfig.txt'):data=rtconfig(raw) + quiet.layout(True)
            elif path.rsplit('/',1)[-1].startswith('meter_'):data=raw  # mixer.apply rebuilds these
            else:
                ref=Image.open(io.BytesIO(raw)).convert('RGBA')
                im=surface(path,ref)
                assert im.size==ref.size,(path,im.size,ref.size)
                b=io.BytesIO();im.save(b,format='PNG');data=b.getvalue()
            out.writestr(zipfile.ZipInfo(path.replace('MarinePocketStage',N),(2026,12,21,0,0,0)),data,zipfile.ZIP_DEFLATED)
        write_knobs(out, N, True)
        quiet.write(out, N, True)
        for key,art in night_transport.pieces(scene()):
            buf=io.BytesIO()
            art.save(buf,format='PNG')
            out.writestr(zipfile.ZipInfo(N+'/'+key+'.png',(2026,12,21,0,0,0)),buf.getvalue(),zipfile.ZIP_DEFLATED)
        for key in ('marine_fade','marine_dusk'):
            buf=io.BytesIO()
            gradient(key=='marine_dusk').save(buf,format='PNG')
            out.writestr(zipfile.ZipInfo(N+'/'+key+'.png',(2026,12,21,0,0,0)),buf.getvalue(),zipfile.ZIP_DEFLATED)
        surface_bg=io.BytesIO()
        Image.new('RGB',(8,8),S).save(surface_bg,format='PNG')
        for k in ('toolbar_bg','info_bg'):
            out.writestr(zipfile.ZipInfo(N+'/'+k+'.png',(2026,12,21,0,0,0)),surface_bg.getvalue(),zipfile.ZIP_DEFLATED)
    return deck_button.apply(piano.apply(mixer.apply(stream.getvalue(), True), True), True)


def bg(compact=True):
    w,h=(926,260) if compact else (660,462)
    im=Image.new('RGBA',(w,h),S)
    d=ImageDraw.Draw(im)
    def panel(x,y,b,r,fill=F,bd=E,k=4):
        rr(d,x,y,b,r,k,bd)
        rr(d,x+1,y+1,b-2,r-2,k-1,fill)
    def lcd(x,y,b,r):
        panel(x,y,b,r,'#1D223B','#535574')
        for j in range(y+3,y+r-2,4):d.line((x+3,j,x+b-4,j),'#20253F')
    def dotted(x,y,b,r,fill):
        panel(x,y,b,r,fill,'#AA7C54')
        for j in range(y+4,y+r-3,4):
            for i in range(x+3,x+b-4,4):d.point((i,j),'#DDBE90')
    for x in range(w):
        t=x/w
        c=mix(rgb('#214C68'),rgb('#504680'),min(1,t*1.7)) if t<=.588 else mix(rgb('#504680'),rgb('#884469'),(t-.588)/.412)
        d.line((x,1,x,25 if compact else 30),c)
        d.point((x,1),mix(c,rgb('#B6BBED'),.38))
    for x in range(344,w-170,43):
        y=4+(x*7%14)
        sprite(d,'spark',x,y,'#A1A9DA' if x%2 else '#F1BCD5')
    if compact:
        charm(d,630,6)
        panel(10,30,204,222,'#75415E','#AF6387',8)
        panel(17,44,190,189,'#151C2E','#9D5C80',3)
        panel(24,46,176,181,'#171C30','#674668',2)
        txt(d,'POCKET STAGE',78,35,1,'#F2CFDD');charm(d,60,32);charm(d,167,32)
        lcd(222,32,444,84)
        lcd(672,32,244,84)
        panel(671,120,246,44,'#232A43','#3F4965')
        panel(674,138,239,14,'#131C30','#795677',2)
        panel(658,168,258,82,'#242B42','#565675')
        d.line((662,169,910,169),'#946281')
        lcd(222,168,430,82)
        dotted(560,122,106,40,'#E6C896')
        # Leave space for the one live 21 px heart at x=872.
        wings(d,872,44,gap=7,scale=2,line='#9989C1',shade='#D5C9F6',fill='#F3F0FF')
    else:
        panel(0,30,660,23,'#333956')
        dotted(580,35,70,14,'#EBC33D')
        panel(14,65,240,360,'#774462','#AC6487',8)
        panel(22,82,224,238,'#14192A','#593A5B')
        txt(d,'POCKET STAGE',100,72,1,'#F2CFDD')
        lcd(264,64,382,92)
        panel(264,162,344,20,'#1B2039')
        dotted(566,192,80,44,'#E6C896')
        lcd(264,246,382,48)
        lcd(264,302,382,124)
        panel(0,432,660,30,'#202940')
    b=io.BytesIO();im.save(b,format='PNG')
    return b.getvalue()


def day_backgrounds(data):
    # Upgrades older day archives too. Keep their actual RGB values and
    # leave signed (already enabled) entries alone on a repeated build.
    def enable(m):
        rgb=int(m[2]).to_bytes(3,'little')
        return m[1]+b'='+str(theme_color(m[1].decode('ascii'),rgb)).encode('ascii')
    return re.sub(rb'(?m)^(col_main_bg|col_seltrack2)=(\d+)(?=\r?$)',enable,data)

def day_shell(archive):
    # Keep the day workspace light even when the separate profile has native dark menus.
    s=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(archive)) as z,zipfile.ZipFile(s,'w') as out:
        for entry in z.infolist():
            if entry.filename.endswith(('/item_volknob.png','/item_volknob_hidpi.png')):continue
            data=z.read(entry)
            if entry.filename.endswith('.ReaperTheme'):
                data=day_backgrounds(data)
                # Release builds start from the older day archive.
                for key, color in selection_colors(False).items():
                    data=re.sub(rb'(?m)^'+key.encode()+rb'=-?\d+', f'{key}={rgb_int(color)}'.encode(), data)
            elif entry.filename.endswith('/rtconfig.txt'):
                data += quiet.layout(False)
            elif entry.filename.endswith('/item_bg_sel.png'):
                buf=io.BytesIO()
                selected_item(False).save(buf,format='PNG')
                data=buf.getvalue()
            out.writestr(entry,data)
        write_knobs(out, 'MarinePocketStage', False)
        quiet.write(out, 'MarinePocketStage', False)
    return deck_button.apply(piano.apply(mixer.apply(s.getvalue(), False), False), False)
