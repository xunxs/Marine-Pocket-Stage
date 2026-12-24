"""Exercise title bar navigation preferences in the assembled ReaScript."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

MOCK = """
local r=reaper
H.calls,H.writes,H.native=0,0,0
H.theme="MarinePocketStage_Night.ReaperThemeZip"
function r.GetLastColorThemeFile() return H.theme end
function r.atexit(f) H.exit=f end
local get,set=r.GetExtState,r.SetExtState
function r.GetExtState(ns,key)
  if key=="wheelMode" then return H.saved or "" end
  return get and get(ns,key) or ""
end
function r.SetExtState(ns,key,value,save)
  if key=="wheelMode" then
    assert(ns=="MarinePocketStage" and save)
    H.saved,H.writes=value,H.writes+1
  elseif set then set(ns,key,value,save) end
end
function gfx.showmenu(text) H.menu=text;return H.choice or 0 end
function r.MB(text) H.warning=text end
function r.MarineDeck_Wheel(mode)
  H.calls=H.calls+1
  if H.conflict and mode>0 then return -2 end
  H.native=mode
  return mode
end
"""

def exercise(script, size, saved=None, available=True):
    init=f'H.saved="{saved or ""}"' if available else "r.MarineDeck_Wheel=nil"
    with patch.object(gfx,"MOCK_LUA",gfx.MOCK_LUA+MOCK+init):
        p=gfx.PanelPreview(str(script),scale=1,dock_size=size,auto_dock=False)
    h=p.H
    fit=h.fit

    def step(cap=0):
        x=608+fit.extra if size else (213 if fit.singlePage else 315)
        mx,my=fit.point(fit,x+22,13)
        p.set_state(mx=mx,my=my,cap=cap,ps=0)
        p.step(.25)
        assert not h.err,h.err

    def click(choice,button=1):
        h.choice=choice
        step(button)
        step()

    p.step(.25)
    if not available:
        click(3)
        assert not h.menu and h.calls==h.writes==0
        return
    assert h.calls==int(saved=="2") and h.native==(2 if saved=="2" else 0)
    click(0)
    assert ("!FLOW" if saved=="2" else "!NATIVE") in h.menu and h.writes==0
    click(2)
    assert h.saved=="1" and h.native==1
    click(3)
    assert "!PRECISE" in h.menu and h.saved=="2" and h.native==2
    calls=h.calls
    h.theme="MarinePocketStage.ReaperThemeZip"
    step()
    assert h.calls==calls
    h.theme="Default_7.0.ReaperThemeZip"
    step()
    assert h.native==0 and h.saved=="2"
    h.theme="MarinePocketStage_Night.ReaperThemeZip"
    step()
    assert h.native==2 and h.writes==2
    click(0,2)
    assert h.native==0 and h.saved=="0"
    h.conflict=True
    click(2)
    assert h.native==0 and "SmoothWheelScroll" in h.warning and h.saved=="0"
    h.conflict=False
    click(2)
    h.exit()
    assert h.native==0 and h.saved=="1"
    print("OK",size,"wheel menu, persistence, conflict and cleanup")

def piano(script):
    with patch.object(gfx,"MOCK_LUA",gfx.MOCK_LUA+MOCK):
        p=gfx.PanelPreview(str(script),scale=1,dock_size=(926,260),auto_dock=False)
    p.step(.25)
    p.rt.execute("""
        local c=H.canvas
        c.present,c.pianoSmooth=true,true
        local active,starts,stops=true,0,0
        function reaper.MIDIEditor_GetActive() return active end
        function reaper.MIDIEditor_GetMode() return 0 end
        c.api={PianoPlay=function() starts=starts+1 end,PianoStop=function() stops=stops+1 end}
        H.ps=1;c:transport()
        assert(starts==1 and c.piano)
        H.ps=2;c:transport()
        assert(stops==1 and not c.piano)
        H.ps=5;c:transport()
        assert(starts==1)
        H.ps=1;c:transport()
        H.choice=4
        c:wheelButton(608,623,10,true,false)
        assert(H.menu:find("!钢琴窗平滑播放线",1,true) and not c.pianoSmooth)
        c:transport()
        assert(stops==2 and starts==2 and H.writes==0)
        c:wheelButton(608,623,10,true,false)
        c:transport()
        active=nil;c:transport()
        assert(starts==3 and stops==3 and H.writes==0)
        c.present=false
    """)
    p.H.exit()
    print("OK piano playhead, pause, recording, independent menu toggle and editor close")

with TemporaryDirectory() as tmp:
    entry="last_draw = reaper.time_precise()\nloop()"
    script=Path(tmp)/build_panel.SCRIPT
    script.write_text(build_panel.assemble().replace(entry,"_G.H.fit,_G.H.canvas=fit,canvas\n"+entry),encoding="utf-8")
    piano(script)
    for size in (None,(926,260),(672,410),(799,400),(1894,815)):
        exercise(script,size,"2" if size is None else None)
    exercise(script,(926,260),"99")
    exercise(script,(926,260),available=False)
