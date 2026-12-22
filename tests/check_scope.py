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
        mx,my=fit.point(fit,x,y)
        p.set_state(mx=mx,my=my,cap=button,ps=ps,pos=.8,acc_amp=.5)
        p.step(.06)
        assert not h.err, h.err
    def click(x,y,button=1):
        step(x,y,button)
        step(x,y)
    step()
    assert h.reads
    if size:
        w=fit.meter-21
        x,y=229+int(w*.65)+7,192
        width=229+w-x-3
    else:
        x,y,width=274,356,360
    key=(width-6)//3+3
    open_x=x+width-10
    before=h.reads
    click(open_x,y+7)
    assert h.reads==before and h.source==1 and h.ms==20, (size,h.source,h.ms,h.reads,before)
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

with TemporaryDirectory() as tmp:
    entry="last_draw = reaper.time_precise()\nloop()"
    script=Path(tmp) / build_panel.SCRIPT
    script.write_text(build_panel.assemble().replace(entry,"_G.H.work,_G.H.fit=work,fit\n"+entry),encoding="utf-8")
    for size,ratio in [(None,1),((926,260),1),((720,410),1),((2560,1582),2)]:
        exercise(script,size,ratio)

    exercise(script,None,1,modes=False)
