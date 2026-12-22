"""Drive the assembled finder with changing, silent and removed tracks."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

MOCK = r"""
local r=reaper
H.project,H.tr,H.prefs,H.selections="A",{},{},{}
H.writes,H.reads,H.version,H.flags=0,0,0,7
for i=1,160 do
  H.tr[i]={id="T"..i,name="Stem "..i,IP_TRACKNUMBER=i,l=0,r=0,I_SOLO=0}
end
H.tr[2].name="Kick"
H.tr[3].name="Vox return"
H.tr[3].receives=true
H.tr[4].name="Vox"
H.tr[1].I_FOLDERDEPTH=1
H.tr[4].I_FOLDERDEPTH=-1
H.tr[2].r=.1
H.tr[4].l=.5
function r.EnumProjects() return H.project end
function r.CountTracks() return #H.tr end
function r.GetTrack(_,i) return H.tr[i+1] end
function r.GetTrackGUID(t) return t.id end
function r.GetExtState(_,k) return H.prefs[k] or "" end
function r.SetExtState(_,k,v) H.prefs[k]=v end
function r.DeleteExtState(_,k) H.prefs[k]=nil end
function r.GetProjectStateChangeCount() return H.version end
function r.ValidatePtr2(_,t) return not t.removed end
function r.GetSelectedTrack() return H.sel end
function r.SetOnlyTrackSelected(t) H.sel=t;H.selections={[t.id]=true} end
function r.IsTrackSelected(t) return H.selections[t.id] end
function r.SetTrackSelected(t,v) H.selections[t.id]=v end
function r.GetMediaTrackInfo_Value(t,key) assert(not t.removed);return t[key] or 0 end
function r.SetMediaTrackInfo_Value(t,k,v)
  assert(k=="I_SOLO" and not t.removed)
  H.writes=H.writes+1;t[k]=v;H.version=H.version+1
end
function r.Track_GetPeakInfo(t,c)
  if t.master then return 0 end
  assert(not t.removed)
  H.reads=H.reads+1
  return c==0 and t.l or t.r
end
function r.TrackFX_GetCount(t) return t.fx or 0 end
function r.TrackFX_Show(t,i,mode) H.fx=t.id end
function r.GetTrackNumSends(t,k) return t.receives and k==-1 and 1 or 0 end
function r.GetTrackSendInfo_Value(t,k,i,key)
 if key=="P_SRCTRACK" then return H.tr[4] end
 return 0
end
function r.GetSetMediaTrackInfo_String(t,k) return true,t.name end
function gfx.showmenu(menu) H.menu=menu;return H.choice or 0 end
function r.GetUserInputs() return true,H.text end
function r.atexit(f) H.exit=f end
function gfx.getchar(k) if k==65537 then return H.flags end;return H.ch or 0 end
"""

def exercise(script, ratio):
    platform = "macOS-arm64" if ratio == 2 else "Other"
    mock = MOCK + f"""
function reaper.GetOS() return "{platform}" end
local init=gfx.init
function gfx.init(...) init(...);gfx.ext_retina={ratio} end
"""
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + mock):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280*ratio, 791*ratio), auto_dock=False)
    h = p.H
    work, fit, t = h.work, h.fit, h.tr

    def step(x=0, y=0, cap=0, dt=.08, ch=0):
        a, b = fit.point(fit, x, y)
        p.set_state(mx=a, my=b, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def click(x, y, cap=1, choice=0):
        h.choice = choice
        step(x, y, cap)
        step(x, y)

    def typein(x, y, text, enter=True):
        click(x, y)
        for key in text:
            step(x, y, ch=ord(key))
        step(x, y, ch=13 if enter else 0)

    step()
    step()
    assert h.reads == 0 and fit.ratio == ratio
    click(34, 273)
    s = work.pageStates.TRACK_FINDER
    assert work.finderOpen and s.mode == "LIVE"
    width = fit.rectW
    x = min(370, max(250, int(width*.265))) + 100
    y, second = 343, 380

    def names():
        return [s.rows[i].id for i in range(1, len(s.rows)+1)]

    assert names() == ["T2","T4"] and s.rows[1].r == .1 and s.rows[2].l == .5
    # A track earlier in project order cannot move a row even before hover.
    t[1].l = .12
    step()
    assert names() == ["T2","T4","T1"]
    # Hold the same row across incoming earlier tracks, total silence in the
    # original rows, a scrollbar appearing and a changed project version.
    step(x, second)
    t[2].r, t[4].l = 0, 0
    for i in range(5, 31):
        t[i].l = .2
    t[1].l = .15
    step(x, second, dt=3.5)
    assert names()[:3] == ["T2","T4","T1"] and s.rows[2].l == 0
    h.version += 1
    click(x, second)
    assert h.sel.id == "T4" and h.writes == 0
    step(25, 120, dt=.25)
    assert names()[1] == "T4"
    step(25, 120, dt=1.1)
    assert names()[:2] == ["T1","T5"]
    click(45, 350)  # HOLD
    assert s.hold
    old = names()
    for i in range(1, 31):
        t[i].l = 0
    t[3].l = 1.2
    step(dt=3.2)
    assert names() == old and s.rows[1].l == 0 and s.clips == 1
    click(45, 350)
    assert names() == ["T3"] and not s.hold
    click(185, 375)  # CLIP
    t[3].l = 0
    step(dt=4)
    assert names() == ["T3"] and s.mode == "CLIP"
    assert s.rows[1].clipL and not s.rows[1].clipR
    click(width-185, 307)
    assert not names() and s.clips == 0
    t[2].r, t[4].l, t[3].l = .1, .6, .3
    step()
    click(43, 375)  # HOT, descending peak
    assert s.mode == "HOT" and names() == ["T4","T3","T2"] and s.hold
    t[2].r = .9
    step(dt=4)
    assert names() == ["T4","T3","T2"] and s.rows[3].r == .9
    click(x, y)
    click(x, second, cap=9)
    assert set(h.selections.keys()) == {"T4","T3"}
    click(188, 352)  # RECENT
    assert s.hold and s.mode == "RECENT"
    click(196, 313)  # LIVE
    assert not s.hold and names() == ["T2","T3","T4"]
    click(x-75, 305, choice=3)  # BUS
    assert names() == ["T3"] and s.rows[1].bus
    click(width-54, y, choice=2)
    assert "IN" in h.menu and h.sel.id == "T4" and s.mode == "ALL"
    typein(x, 278, "vox")
    assert names() == ["T3","T4"]
    click(width-108, y)
    assert h.fx == "T3"
    # Deletion while hovered leaves a disabled slot, never the new occupant.
    t[3].removed = True
    p.rt.execute("table.remove(H.tr,3); for i,t in ipairs(H.tr) do t.IP_TRACKNUMBER=i end;H.version=H.version+1")
    step(x, y)
    assert s.rows[1].missing and names()[1] == "T4"
    click(width-108, y)
    assert h.fx == "T3"
    step(dt=1.3)
    assert names() == ["T4"]
    typein(x, 278, "#90")
    assert h.sel.IP_TRACKNUMBER == 90 and s.offsets[1] > 0
    click(width-185, 277)  # RESET
    assert s.offsets[1] == 0 and not h.writes
    # Ordinary solo states are temporary. Solo safe and subsequent manual
    # changes must survive early release, escape, resize and tab switches.
    t[2].I_SOLO, t[3].I_SOLO, t[4].I_SOLO = 1, 2, 5
    listen = width-158
    def start():
        step(listen,y,1)
        assert work.audition and [t[i].I_SOLO for i in range(1,5)] == [2,0,0,5]

    def restored():
        assert not work.audition and [t[i].I_SOLO for i in range(1,5)] == [0,1,2,5]

    start()
    step(listen,y)
    restored()
    start()
    step(listen,y,1,ch=27)
    restored()
    step()
    start()
    h.ps = 5
    step(listen,y,1)
    restored()
    step()
    click(listen,y)
    restored()
    h.ps = 0
    start()
    h.flags = 1
    step(listen,y,1)
    restored()
    step()
    h.flags = 7
    start()
    step(listen,y,1,dt=15.1)
    restored()
    step()
    start()
    t[2].I_SOLO = 2
    step()
    assert t[2].I_SOLO == 2
    t[2].I_SOLO = 1
    start()
    p.resize(812*ratio,500*ratio)
    step(listen,y,1)
    restored()
    reads=h.reads
    step()
    assert h.reads==reads
    p.resize(1280*ratio,791*ratio)
    step()
    start()
    h.project="B"
    step(listen,y,1)
    restored()
    assert not work.finderOpen
    step()
    click(34,273)
    click(28,273)
    reads=h.reads
    step(dt=1)
    assert not work.finderOpen and h.reads==reads
    click(34,273)
    click(45,313)
    start()
    h.exit()
    restored()
    print("OK",platform,"160 tracks, stable rows, snapshots, clipping, routing, ranges, safe momentary solo")

with TemporaryDirectory() as tmp:
    entry = "last_draw = reaper.time_precise()\nloop()"
    script = Path(tmp) / build_panel.SCRIPT
    script.write_text(build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n"+entry), encoding="utf-8")
    for ratio in (1,2):
        exercise(script, ratio)
