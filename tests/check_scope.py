"""Drive the compact, floating and HiDPI SCOPE controls in the assembled action."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

MOCK = r"""
local r=reaper
H.project,H.reads,H.closes=1,0,0
function r.EnumProjects() return H.project end
function r.atexit(f) H.exit=f end
function r.GetMediaTrackInfo_Value(tr,k) return k=="IP_TRACKNUMBER" and 7 or 0 end
function r.GetSelectedTrack() if not H.empty then return TR_OBJ end end
local read=r.GetAudioAccessorSamples
function r.GetAudioAccessorSamples(...) H.reads=H.reads+1;return read(...) end
function gfx.showmenu(labels) H.menu=labels;return H.choice or 0 end
function r.MarineDeck_Scope(src,num,ms,mode,rate)
  H.source,H.num,H.ms,H.mode=src,num,ms,mode
  if src==0 then H.closes=H.closes+1;return 0 end
  assert(rate==44100)
  if H.fail then return -1 end
  if H.hidden then return 2 end
  local zoom=H.zoom or 0
  H.zoom=nil
  return (mode&2~=0 and 3 or 1) + zoom*16
end
"""

def exercise(script, size, ratio, modes=True):
    extra = f"""
function reaper.GetOS() return '{"OSX64" if ratio==2 else "Other"}' end
local init=gfx.init
function gfx.init(...) init(...);gfx.ext_retina={ratio} end
"""
    if modes:
        extra += "\nreaper.MarineDeck_ScopeView=reaper.MarineDeck_Scope\n"
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK + extra):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=size, auto_dock=False)
    h = p.H
    work, fit = h.work, h.fit
    ps=1
    def step(x=-1, y=-1, button=0):
        h.labels=p.rt.table()
        mx,my=fit.point(fit,x,y)
        p.set_state(mx=mx,my=my,cap=button,ps=ps,pos=.8,acc_amp=.5)
        p.step(.06)
        assert not h.err, h.err
    def click(x,y,button=1):
        step(x,y,button)
        step(x,y)
    step()
    assert h.reads
    w=fit.meter-21
    x,y,width=h.scopeX,h.scopeY,h.scopeWidth
    key=(width-6)//3+3
    open_x=x+width-10
    before=h.reads
    click(open_x,y+7)
    assert h.reads==before and h.source==1 and h.ms==20, (size,h.source,h.ms,h.reads,before)
    if fit.pocket:
        assert all(h.labels[s] for s in ("OUT","20","HLD","L","R")), (size,list(h.labels))
    for ps in (2,0):
        step()
        assert work.scope.autoHold and work.scope.hold and h.mode&2
    if modes:
        click(x+7,y+7)
        assert h.mode>>6==1 and work.scope.autoHold and h.mode&2
        click(x+key+6,y+30)
        assert h.mode&4 and h.mode&2
        h.zoom=2
        step()
        step()
        assert h.mode>>4==5 and work.scope.tilt==1
        click(x+7,y+7)
        assert h.mode>>6==2 and h.mode&2 and not h.mode&12
        click(x+key+6,y+30)
        assert h.mode>>4==9 and work.scope.vecZoom==1
        click(x+7,y+7)
        assert h.mode<4 and work.scope.hold and work.scope.zoom==0
        click(x+7,y+7)
        assert h.mode>>4==5 and h.mode&4
        click(x+7,y+7)
        click(x+7,y+7)
    click(x+2*key+8,y+30)
    assert not work.scope.hold and not work.scope.autoHold
    step()
    assert not h.mode&2
    ps=1
    step()
    click(x+8,y+30)
    assert h.source==2 and h.num==7
    ps=2
    step()
    assert work.scope.autoHold and h.mode&2
    h.zoom=3
    step()
    step()
    assert h.mode>>4==2 and work.scope.autoHold
    ps=1
    step()
    assert not h.mode&2 and not work.scope.hold and h.mode>>4==2
    click(x+2*key+8,y+30)
    for ps in (2,0,1):
        step()
        assert work.scope.hold and not work.scope.autoHold
    assert h.mode&2 and work.scope.hold
    for index in [1,2,0]:
        h.zoom=index+1
        step()
        step()
        assert work.scope.hold and work.scope.result==3 and h.mode>>4==index
    h.choice=6
    click(x+5,y+5,2)
    assert h.mode&2 and h.mode>>4==2
    h.choice=3
    click(x+5,y+5,2)
    assert not work.scope.hold and h.mode&12==8
    for ms in [50,5,10,20]:
        click(x+key+6,y+30)
        assert h.ms==ms
    h.hidden=True
    step()
    assert work.scope.result==2
    h.hidden=False
    step()
    click(open_x,y+7)
    assert not work.scope.open and h.source==0 and h.reads>before
    ps=0
    click(open_x,y+7)
    assert not work.scope.hold and not work.scope.autoHold
    click(open_x,y+7)
    ps=1
    h.empty=True
    click(open_x,y+7)
    assert h.num==0
    click(x+8,y+30)
    assert h.source==1
    if size:
        click(246+(w+3)//6,180)
        assert h.source==0 and not work.scope.open
        click(246,180)
        click(open_x,y+7)
    h.project=2
    step()
    assert h.source==0 and not work.scope.open
    h.fail=True
    click(open_x,y+7)
    assert h.source==0 and not work.scope.open
    h.fail=False
    click(open_x,y+7)
    assert work.scope.open
    h.exit()
    assert h.source==0 and not work.scope.open
    print("OK",size,"scope controls and lifetime")

def exercise_track_meter(script):
    extra = r"""
local other={tr=54}
local function selected() return H.other and other or TR_OBJ end
function r.GetSelectedTrack() if not H.empty then return selected() end end
function r.GetMediaTrackInfo_Value(t,k) return k=="IP_TRACKNUMBER" and (t==other and 54 or 1) or 0 end
function r.CountTrackMediaItems(t) return H.items end
function r.Track_GetPeakInfo(t,ch)
  if t.master then return .85 end
  assert(t==selected())
  return ch==0 and H.left or H.right
end
local samples=r.GetAudioAccessorSamples
function r.GetAudioAccessorSamples(...)
  local rv=samples(...)
  return H.silentBuffer and 1 or rv
end
local line=gfx.line
function gfx.line(x,y,xx,yy,...)
  if x>=274 and xx<634 and y>=373 and y<416 and yy>=373 and yy<416 then
    H.lines=H.lines+1
  end
  return line(x,y,xx,yy,...)
end
H.lines=0
"""
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK + extra):
        p = gfx.PanelPreview(str(script), scale=1, auto_dock=False)
    h = p.H
    def frame(want, **state):
        h.labels=p.rt.table()
        h.lines=0
        p.set_state(**state)
        p.step(.05)
        assert not h.err, h.err
        assert h.labels[want], (want, list(h.labels))
        assert not h.labels["NO AUDIO"]

    # An active master must not light a silent track. A folder with no
    # items needs no accessor, including with only one channel active.
    frame("NO SIGNAL", ps=1, pos=1, left=0, right=0, items=0)
    blank=p.snap()
    upper,lower=(630,390),(630,398)
    frame("SCOPE TR 1", right=.5)
    frame("SCOPE TR 1", right=.25)
    assert h.lines and not h.reads and not h.labels["SCOPE TR 1  PEAK"]
    assert not h.labels["-12.0 DB"] and not h.labels["NO SIGNAL"]
    # Stereo bars and the extra dB label are available on explicit selection.
    h.choice=4
    frame("SCOPE TR 1  PEAK", right=.5,mx=355,my=389,cap=2)
    frame("SCOPE TR 1  PEAK", cap=0)
    assert h.labels["-6.0 DB"] and not h.reads
    image=p.snap()
    assert image.getpixel(lower)!=blank.getpixel(lower) and image.getpixel(upper)==blank.getpixel(upper)
    frame("NO SIGNAL", other=True, right=0)
    frame("SCOPE TR 54  PEAK", left=.25, items=1)
    assert h.labels["-12.0 DB"] and not h.reads
    image=p.snap()
    assert image.getpixel(upper)!=blank.getpixel(upper) and image.getpixel(lower)==blank.getpixel(lower)
    h.choice=1
    frame("SCOPE TR 54", silentBuffer=True,cap=2)
    frame("SCOPE TR 54", cap=0)
    assert h.reads and 0<h.lines<40 and not h.labels["NO SIGNAL"]
    frame("SCOPE TR 54", acc_amp=.6)
    assert h.lines>=359 and not h.labels["SCOPE TR 54  PRE"]
    frame("NO SIGNAL", acc_amp=0, left=0)
    frame("SCOPE TR 54", left=.4)
    frame("NO SIGNAL", pos=10, left=0)
    frame("SCOPE TR 54", right=.3)
    frame("IDLE", ps=2)
    frame("NO SIGNAL", ps=1, right=0)
    frame("SCOPE TR 54", right=.5)
    frame("NO SIGNAL", project=2, right=0)
    frame("SELECT TRACK", empty=True)
    frame("SCOPE TR 54", empty=False, right=.5)
    p.click(624,363)
    assert h.work.scope.open and h.source==1
    p.click(624,363)
    assert not h.work.scope.open
    frame("SCOPE TR 54")
    frame("SCOPE TR 54", right=0)
    assert h.lines and not h.labels["NO SIGNAL"]
    p.run(40,dt=.05)
    frame("NO SIGNAL")
    h.exit()
    print("OK selected-track stereo peaks, PRE, silence and projection return")

def exercise_mini_views(script, size, modes=True):
    extra = r"""
H.scale,H.fft,H.stereo=1,0,0
function r.CountTrackMediaItems() return H.bus and 0 or 1 end
local normal=r.GetAudioAccessorSamples
function r.GetAudioAccessorSamples(a,sr,ch,pos,n,buf)
  if ch==1 then return normal(a,sr,ch,pos,n,buf) end
  assert(ch==2 and sr==44100 and n==2048)
  H.stereo=H.stereo+1
  for i=0,n-1 do
    local v=H.acc_amp*math.cos(2*math.pi*i*64/n)
    buf[2*i+1],buf[2*i+2]=v,v*H.scale
  end
  return 1
end
function r.new_array(size)
  local buf={}
  function buf.convolve(win)
    assert(win[1]==0 and win[2049]==1 and win[2050]==0)
    for i=1,size,2 do
      buf[i],buf[i+1]=buf[i]*win[i],buf[i+1]*win[i]
    end
  end
  -- Stand in for the host transform with a mirrored peak. The view must
  -- consider the negative-frequency half of the packed stereo transform.
  function buf.fft(n,ordered)
    assert(n==size/2 and ordered and buf[1]==0)
    H.fft=H.fft+1
    local peak=buf[n+1]*n/2
    for i=1,size do buf[i]=0 end
    buf[2*(n-64)+1]=peak
  end
  return buf
end
"""
    if modes:
        extra+="reaper.MarineDeck_ScopeView=reaper.MarineDeck_Scope\n"
    with patch.object(gfx,"MOCK_LUA",gfx.MOCK_LUA+MOCK+extra):
        p=gfx.PanelPreview(str(script),scale=1,dock_size=size,auto_dock=False)
    h=p.H
    p.set_state(ps=1,acc_amp=.5,pos=1,pkL=.4,pkR=.2)
    p.step(.05)
    fit=h.fit
    x,y=h.scopeX,h.scopeY
    edge=x+h.scopeWidth-10
    def step(cap=0, u=x+11,v=y+26):
        h.labels=p.rt.table()
        mx,my=fit.point(fit,u,v)
        p.set_state(mx=mx,my=my,cap=cap)
        p.step(.05)
        assert not h.err, h.err
    def select(index):
        h.choice=index
        step(2)
        step()
        assert not h.work.scope.open and "FFT" in h.menu and "PEAK" in h.menu
    def project(u=edge,v=y+7):
        step(1,u,v)
        step(0,u,v)
    def shown(view):
        return any(view in s and "TR 7" in s for s in h.labels)

    select(2)
    assert shown("FFT") and h.fft>0
    if not size: assert h.labels["1378 HZ"]
    select(0)  # dismissed
    assert shown("FFT")
    before=h.stereo
    project(x+7,y+30)
    assert h.source==1 and h.mode>>6==(1 if modes else 0) and h.stereo==before
    project()
    assert shown("FFT")
    project((x+edge)//2,y+30)
    assert not h.work.scope.ms and h.ms==20
    project()
    h.bus=True
    before=h.stereo
    step()
    assert shown("PEAK") and h.stereo==before
    h.bus=False
    step()
    assert shown("FFT")
    before=h.fft
    select(3)
    assert shown("VEC") and h.labels["+1.00"]
    for scale,reading in [(-1,"-1.00"),(0,"--")]:
        h.scale=scale
        step()
        assert h.labels[reading]
    project(edge,y+30)
    assert h.mode>>6==(2 if modes else 0) and not h.work.scope.hold
    project()
    assert shown("VEC") and h.fft==before
    h.acc_amp=0
    step()
    assert shown("PEAK")
    h.acc_amp=.5
    before=h.stereo,h.reads
    select(4)
    assert shown("PEAK")
    select(5)
    assert shown("VU") and (h.stereo,h.reads)==before
    h.bus=True
    step()
    assert shown("VU") and (h.stereo,h.reads)==before
    h.bus=False
    select(1)
    assert h.labels["SCOPE TR 7" if not size or size[0]>=926 else "TR 7"]
    assert not shown("PRE") and not shown("PEAK") and h.reads>before[1]
    h.exit()
    print("OK mini views, stereo, fallback and projection",size,modes)

def exercise_midi(script):
    extra = r"""
H.items,H.checked,H.revision=25,0,1
function reaper.CountTrackMediaItems() return H.items end
function reaper.GetTrackMediaItem(_,i) H.checked=H.checked+1;return i end
function reaper.GetActiveTake(item) return item end
function reaper.TakeIsMIDI(i) return i~=H.audio end
function reaper.GetMediaItemInfo_Value() return H.all and 1 or 0 end
function reaper.GetProjectStateChangeCount() return H.revision end
function reaper.MIDIEditor_GetActive() return H.piano end
function reaper.MIDIEditor_GetMode() return 0 end
function gfx.getchar(k) if k==65537 then return 1 end return 0 end
"""
    with patch.object(gfx,"MOCK_LUA",gfx.MOCK_LUA+MOCK+extra):
        p=gfx.PanelPreview(str(script),scale=1,auto_dock=False)
    h=p.H
    p.set_state(mx=-1,my=-1,ps=1,pos=1,acc_amp=.5,pkL=.4,pkR=.3)
    def frame():
        p.step(.033)
        assert not h.err,h.err
    frame()
    assert h.checked==12
    for _ in range(4): frame()
    assert h.checked==25 and h.reads==2
    h.audio,h.revision=0,2
    frame()
    assert h.reads==3
    h.audio,h.revision,h.all=None,3,True
    frame()
    assert h.reads==4
    h.piano=True
    for _ in range(6): frame()
    assert h.reads==6
    p.set_state(mx=23,my=85)
    frame()
    assert h.reads==7
    h.exit()
    print("OK MIDI-only, mixed media, all takes, passive redraw and input wake")


with TemporaryDirectory() as tmp:
    entry="last_draw = reaper.time_precise()\nloop()"
    script=Path(tmp) / build_panel.SCRIPT
    source=build_panel.assemble().replace(entry,"""
_G.H.work,_G.H.fit=work,fit
do
  local draw=work.scope.draw
  function work.scope:draw(st,tr,x,y,w,h)
    _G.H.scopeX,_G.H.scopeY,_G.H.scopeWidth=x,y,w
    return draw(self,st,tr,x,y,w,h)
  end
end
"""+entry)
    px="local function px(s, x, y, d, c, a)"
    capture="\n  if _G.H.labels then _G.H.labels[s]=true end"
    # Small windows stamp the track number after compositing. Observe it
    # only when the pixel font actually fits, not when it is queued.
    stamp="  if d<9 then d=7 end"
    assert source.count(stamp)==1
    source=source.replace(stamp,stamp+capture)
    script.write_text(source.replace(px,px+capture),encoding="utf-8")
    exercise_track_meter(script)
    exercise_midi(script)
    for size in [None,(380,720),(672,260),(926,260),(1920,260)]:
        exercise_mini_views(script,size)
    exercise_mini_views(script,None,modes=False)
    for size,ratio in [(None,1),((340,250),1),((760,1440),2),((926,260),1),((720,410),1),((2560,1582),2)]:
        exercise(script,size,ratio)

    exercise(script,None,1,modes=False)
