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
H.ext={A={},B={}};H.seeks={};H.cursor=0;H.plays=0;H.seekBlock=nil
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
function r.GetExtState(_,k) if k=="rackLayout" then return "columns" end;return H.prefs[k] or "" end
function r.SetExtState(_,k,v) H.prefs[k]=v end
function r.DeleteExtState(_,k) H.prefs[k]=nil end
function r.GetProjExtState(_,ns,k)
  local v=H.ext[H.project] and H.ext[H.project][k]
  return v and 1 or 0,v or ""
end
function r.SetProjExtState(_,ns,k,v)
  H.ext[H.project]=H.ext[H.project] or {}
  H.ext[H.project][k]=(v~="" and v or nil)
end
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
function r.GetTrackNumSends(t,k)
  if t.sends and t.sends[k] then return t.sends[k] end
  if k==-1 then return t.receives and 1 or 0 end
  return 0
end
function r.SetEditCurPos(pos,moveview,seekplay)
  if H.seekBlock=="error" then error("seek failed") end
  if H.seekBlock then return end
  H.seeks[#H.seeks+1]={pos=pos,moveview=moveview,seekplay=seekplay}
  H.cursor=pos
  if (H.ps&1)~=0 then H.pos=pos end
end
function r.GetCursorPosition() return H.cursor or 0 end
function r.OnPlayButton() H.plays=H.plays+1 end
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
    click(int(fit.rectW * .30) - 38, 273)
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
    click(x-75, 305, choice=4)  # RETURN (receives sends, no track sends)
    assert names() == ["T3"] and s.rows[1].bus and s.rows[1].role == "RETURN"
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
    click(width-266, 277)  # RESET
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
    click(int(fit.rectW * .30) - 38, 273)
    click(fit.rectW - 50, 273)
    reads=h.reads
    step(dt=1)
    assert not work.finderOpen and h.reads==reads
    click(int(fit.rectW * .30) - 38, 273)
    click(45,313)
    start()
    h.exit()
    restored()
    print("OK",platform,"160 tracks, stable rows, snapshots, clipping, routing, ranges, safe momentary solo")

def exercise_history(script, ratio):
    """Background signal history: closed finder capture, freeze, HOLD, isolation and cost."""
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

    def step(x=0, y=0, cap=0, dt=.05, ch=0):
        a, b = fit.point(fit, x, y)
        p.set_state(mx=a, my=b, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def click(x, y, cap=1, choice=0):
        h.choice = choice
        step(x, y, cap)
        step(x, y)

    def stats():
        st = work.trackHistoryStats()
        return {k: st[k] for k in ("enabled", "window", "active", "project", "cursor", "count", "cap",
                                   "interval", "polls", "reads", "stored", "dropped")}

    def names():
        s = work.pageStates.TRACK_FINDER
        return [s.rows[i].id for i in range(1, len(s.rows)+1)]

    def run(seconds, dt=.05):
        for _ in range(round(seconds/dt)):
            step(dt=dt)

    step()
    step()
    assert stats()["window"] == 0 and not stats()["enabled"] and (h.prefs["trackHistory"] or "") in ("", "0")
    # Default off: loud tracks while playing and the finder closed read no meters.
    t[2].r, t[4].l = .5, .3
    h.ps = 1
    reads, polls = h.reads, stats()["polls"]
    run(1.0)
    assert h.reads == reads and stats()["polls"] == polls and stats()["count"] == 0
    h.ps = 0
    step()

    # Enable 5 s capture from the wide finder header; the button cycles 5/15/30/off.
    click(int(fit.rectW * .30) - 38, 273)
    s = work.pageStates.TRACK_FINDER
    assert work.finderOpen and s.mode == "LIVE"
    width = fit.rectW
    xf = min(370, max(250, int(width*.265)))
    hist_btn_x, hist_btn_y = xf + (width - 4 - xf - 6) - 372 - 81 + 12 + 33, 277
    click(hist_btn_x, hist_btn_y)
    st = stats()
    assert st["enabled"] and st["window"] == 5 and st["count"] == 0
    assert h.prefs["trackHistory"] == "5" and work.msg == "HISTORY 5 S"
    # HIST mode before any capture is empty and keeps the finder usable.
    click(60, 405)
    assert s.mode == "HIST" and len(s.rows) == 0
    click(fit.rectW - 50, 273)
    assert not work.finderOpen and work.trackHistoryStats()["window"] == 5

    # Capture with the big view closed; only 5 s window events are stored.
    h.ps = 1
    t[2].r, t[4].l, t[7].l = .4, .2, 0
    reads0 = h.reads
    run(.35)
    t[2].r, t[4].l = 0, 0
    t[7].l = .6
    run(.3)
    st = stats()
    assert st["count"] > 0 and st["polls"] > 0
    assert h.reads - reads0 == st["polls"] * 2 * len(t), (h.reads - reads0, st)
    assert st["stored"] >= st["count"] or st["dropped"] > 0
    # Stop: stored events and the history cursor freeze even after a long wait.
    h.ps = 0
    step()
    frozen = stats()
    run(10.0, dt=.5)
    after = stats()
    assert after["count"] == frozen["count"] and after["cursor"] == frozen["cursor"]
    assert after["reads"] == frozen["reads"] and after["polls"] == frozen["polls"]

    # Opening the finder after stopping still shows the captured window in order.
    click(int(fit.rectW * .30) - 38, 273)
    click(60, 405)  # HIST
    assert s.mode == "HIST" and names() == ["T7", "T2", "T4"], names()
    assert all(s.rows[i].hAge >= 0 for i in range(1, 4))
    old_age = [s.rows[i].hAge for i in range(1, 4)]
    # HOLD freezes the order and shown history even while new signals arrive.
    # Resuming playback after the long stop drops the old events from the live
    # 5 s window, but the held rows keep their frozen slots and values.
    click(45, 350)
    assert s.hold and names() == ["T7", "T2", "T4"]
    h.ps = 1
    t[7].l = 0
    t[1].l = .9
    run(.5)
    assert names() == ["T7", "T2", "T4"], names()
    assert [s.rows[i].hAge for i in range(1, 4)] == old_age
    h.ps = 0
    step()
    click(45, 350)  # release HOLD: the current window only has the resumed T1
    assert not s.hold and names() == ["T1"], names()

    # Fresh rows with close timestamps, then hover while an earlier track sounds:
    # existing history rows keep their slots and the newcomer appends at the end.
    t[1].l = 0
    t[2].r, t[4].l = .5, .4
    h.ps = 1
    run(.25)
    t[2].r, t[4].l = 0, 0
    t[5].r = .6
    run(.25)
    h.ps = 0
    step()
    assert names() == ["T5", "T2", "T4", "T1"], names()
    step(xf+100, 343)
    h.ps = 1
    t[5].r, t[3].l = 0, .7
    run(.35)
    assert names()[:4] == ["T5", "T2", "T4", "T1"], names()
    assert names()[4:] == ["T3"], names()
    h.ps = 0
    step(25, 120, dt=1.1)  # leave the list and wait out the hover grace period
    assert names()[0] == "T3", names()

    # Window cycling while stopped: 5 -> 15 -> 30 -> off releases the cache.
    t[3].l = 0
    for expected in ("15", "30"):
        click(hist_btn_x, hist_btn_y)
        st = stats()
        assert st["window"] == int(expected) and h.prefs["trackHistory"] == expected
    click(hist_btn_x, hist_btn_y)
    st = stats()
    assert not st["enabled"] and st["window"] == 0 and st["count"] == 0 and h.prefs["trackHistory"] == "0"
    # Disabled: close the finder, then no capture even while playing.
    click(fit.rectW - 50, 273)
    assert not work.finderOpen
    h.ps = 1
    t[1].l, t[2].r, t[4].l, t[7].l = .5, .5, .5, .5
    reads, polls = h.reads, stats()["polls"]
    run(1.0)
    assert h.reads == reads and stats()["polls"] == polls and stats()["count"] == 0

    # Overhead on: measure a 2 s simulated playback with the finder closed.
    click(int(fit.rectW * .30) - 38, 273)
    click(hist_btn_x, hist_btn_y)  # off -> 5
    click(fit.rectW - 50, 273)
    h.ps = 1
    t[1].l, t[3].l = 0, 0
    before = stats()
    reads_t0, time_t0 = h.reads, h.time
    frames = 40
    for _ in range(frames):
        step(dt=.05)
    on = stats()
    elapsed = h.time - time_t0
    dpolls, dreads = on["polls"] - before["polls"], h.reads - reads_t0
    assert dpolls >= int(elapsed / .1) and dpolls <= int(elapsed / .1) + 2, (dpolls, elapsed)
    assert dreads == dpolls * 2 * len(t)
    on_line = (f"on: {dpolls} polls / {elapsed:.2f}s simulated ({dpolls/elapsed:.1f} Hz), "
               f"{dreads} peak reads ({dreads/elapsed:.0f}/s, {dreads/frames:.0f}/frame, {dreads/dpolls:.0f}/poll)")
    # Pause and record freeze, and project changes drop the previous project's events.
    h.ps = 2  # paused is not playback: frozen
    frozen = stats()
    run(1.0)
    assert stats()["count"] == frozen["count"] and stats()["cursor"] == frozen["cursor"] and h.reads == reads_t0 + dreads
    h.ps = 1
    old_project = stats()["project"]
    h.project = "B"
    run(.3)
    b = stats()
    assert b["project"] != old_project and b["count"] > 0
    click(int(fit.rectW * .30) - 38, 273)
    s = work.pageStates.TRACK_FINDER
    click(60, 405)
    assert s.mode == "HIST" and names() == ["T2", "T4", "T7"], names()
    assert "T1" not in names() and "T3" not in names()
    h.project = "A"
    h.ps = 0
    step()
    assert not work.finderOpen
    step()
    # Back on project A history is isolated and empty for this window.
    click(int(fit.rectW * .30) - 38, 273)
    s = work.pageStates.TRACK_FINDER
    click(60, 405)
    assert s.mode == "HIST" and len(s.rows) == 0, names()
    assert work.trackHistoryStats()["window"] == 5
    click(fit.rectW - 50, 273)

    # A stale event ages out of the selected 5 s window while playback runs.
    t[2].r, t[4].l, t[7].l = 0, 0, 0
    t[9].l = .5
    h.ps = 1
    run(.3)
    assert stats()["count"] > 0
    t[9].l = 0
    run(5.3, dt=.1)
    st = stats()
    assert st["count"] == 0 and st["window"] == 5 and st["polls"] > before["polls"] + dpolls
    h.ps = 0
    step()

    # CLEAR empties history without disabling capture; HOLD is released.
    h.ps = 1
    t[9].l = .5
    run(.25)
    assert stats()["count"] > 0
    h.ps = 0
    step()
    click(int(fit.rectW * .30) - 38, 273)
    click(60, 405)
    assert len(s.rows) > 0
    click(185, 405)
    st = stats()
    assert st["count"] == 0 and len(s.rows) == 0 and work.msg == "HISTORY CLEARED"
    assert st["enabled"] and st["window"] == 5
    print("OK", platform, "history", on_line)
    return on_line

def exercise_history_off(script, ratio):
    """Cost of the default-off state with the finder closed while playing."""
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

    def step(x=0, y=0, cap=0, dt=.05, ch=0):
        a, b = fit.point(fit, x, y)
        p.set_state(mx=a, my=b, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    step()
    step()
    for i in range(1, 11):
        t[i].l = .5
    h.ps = 1
    st0 = work.trackHistoryStats()
    reads0, polls0 = h.reads, st0["polls"]
    frames = 40
    t0 = h.time
    for _ in range(frames):
        step(dt=.05)
    elapsed = h.time - t0
    st = work.trackHistoryStats()
    assert st["window"] == 0 and not st["enabled"]
    assert h.reads == reads0 and st["polls"] == polls0 and st["count"] == 0
    return f"off: {h.reads - reads0} peak reads / {elapsed:.2f}s simulated, 0 polls, 0 events, 0 B cache"

def exercise_overload(script, ratio):
    """T02 overload records: L/R observed peaks, project time, merge, roles, seek, CLR PK isolation."""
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

    def step(x=0, y=0, cap=0, dt=.05, ch=0):
        a, b = fit.point(fit, x, y)
        p.set_state(mx=a, my=b, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def click(x, y, cap=1, choice=0, dt=.05):
        h.choice = choice
        step(x, y, cap, dt)
        step(x, y, 0, dt)

    def stats():
        st = work.trackHistoryStats()
        return {k: st[k] for k in ("enabled", "window", "active", "project", "cursor", "count",
                                   "interval", "polls", "reads", "stored", "dropped", "precision",
                                   "pollHz", "peakSource", "precisionNote", "overloads",
                                   "overloadCap", "overloadProjects", "overloadTotal",
                                   "overloadThreshold", "breaks")}

    def events(proj=None):
        ev = work.trackHistoryEvents(work, proj) if proj is not None else work.trackHistoryEvents(work)
        return [ev[i] for i in range(1, len(ev)+1)]

    def overloads(proj=None):
        ov = work.trackHistoryOverloads(work, proj) if proj is not None else work.trackHistoryOverloads(work)
        return [ov[i] for i in range(1, len(ov)+1)]

    def segs(proj, guid):
        return [o for o in overloads(proj) if o.guid == guid]

    def names():
        s = work.pageStates.TRACK_FINDER
        return [s.rows[i].id for i in range(1, len(s.rows)+1)]

    def find(guid):
        s = work.pageStates.TRACK_FINDER
        for i in range(1, len(s.rows)+1):
            if s.rows[i].id == guid:
                return s.rows[i], i-1
        raise AssertionError(f"{guid} not in rows {names()}")

    def row_y(i):
        s = work.pageStates.TRACK_FINDER
        sz = {1: 15, 2: 18, 3: 21, 4: 24}[int(s.size)]
        avail = int(fit.rackH) - 76 - 24
        rows = max(1, min(60, avail // (sz + 15)))
        rh = min(45, avail // rows)
        return 326 + i*rh + rh//2

    def zero():
        for i in range(1, 161):
            t[i].l, t[i].r = 0, 0

    def poll(pos, dt=.105):
        h.pos = pos
        step(dt=dt)

    step()
    step()
    width = fit.rectW
    fx = min(370, max(250, int(width*.265)))
    fw = width - 4 - fx - 6
    right = fx + fw - 22
    hist_x = fx + fw - 372 - 81 + 12 + 33
    name_x, time_x, y_header = fx + 110, right - 184, 307

    # ---- Enable 5 s history; precision and sampling rate are explicit ----
    click(int(fit.rectW * .30) - 38, 273)
    s = work.pageStates.TRACK_FINDER
    assert work.finderOpen and s.mode == "LIVE"
    click(hist_x, 277)
    st = stats()
    assert st["enabled"] and st["window"] == 5
    assert st["precision"] == "observed" and st["pollHz"] == 10 and st["interval"] == .1
    assert st["overloadCap"] == 256 and st["overloadProjects"] == 8
    assert st["overloadThreshold"] == 1 and "observed" in st["precisionNote"]
    click(60, 405)  # HIST
    assert s.mode == "HIST"
    rt = work.rackText
    texts = [rt[i][1] for i in range(1, len(rt)+1)]
    assert any("OBSERVED PEAK" in str(x) and "10 HZ" in str(x) and "NOT TRUE PEAK" in str(x)
               for x in texts), texts
    click(fit.rectW - 50, 273)  # close finder: capture still runs in the background
    assert not work.finderOpen

    # ---- Project A: L/R peaks, sustained overload merge, role classification ----
    zero()
    p.rt.execute("H.tr[5].sends={[0]=1};H.tr[5].receives=1;H.tr[6].sends={[0]=1}")
    t[2].l, t[2].r, t[3].l, t[3].r, t[1].l, t[1].r = .5, .8, .3, .2, .2, .1
    t[5].l, t[5].r, t[6].l = .4, .4, .3   # receive+send bus; send-only stays source
    h.ps = 1
    poll(10.0)
    t[5].l, t[5].r, t[6].l = 0, 0, 0
    t[2].l, t[2].r = .4, 1.05          # T2 overload R starts at 10.1
    poll(10.1)
    t[2].l, t[2].r = 1.25, .9          # sustained overload: peakL 1.25 merged
    poll(10.2)
    t[2].l, t[2].r, t[3].l, t[3].r, t[1].l, t[1].r = .2, .3, 0, 0, 0, 0
    poll(10.3)                         # below overload closes segment
    t[2].l, t[2].r = 1.1, 1.2          # second T2 overload event
    poll(10.4)
    t[2].l, t[2].r = 1.2, 1.1
    poll(10.5)
    t[2].l, t[2].r = 0, 0
    t[3].l, t[3].r = .1, 1.4           # RETURN track overload
    poll(10.6)
    t[3].l, t[3].r = .1, 1.45
    poll(10.7)
    t[3].l, t[3].r = 0, 0
    t[1].l, t[1].r = 1.05, 1.02        # BUS (folder parent) overload
    poll(10.8)
    t[1].l, t[1].r = 1.05, 0
    poll(10.9)
    t[1].l, t[1].r = 0, 0
    poll(11.0)
    h.ps = 0
    step()

    ev = events()
    t2ev = [e for e in ev if e.guid == "T2"]
    assert len(t2ev) == 6, len(t2ev)
    assert [round(e.pos, 3) for e in t2ev] == [10.0, 10.1, 10.2, 10.3, 10.4, 10.5]
    hit = [e for e in t2ev if abs(e.pos - 10.1) < 1e-6][0]
    assert abs(hit.l - .4) < 1e-6 and abs(hit.r - 1.05) < 1e-6 and hit.role == "SOURCE", hit
    assert all(e.role == "RETURN" for e in ev if e.guid == "T3")
    assert all(e.role == "BUS" for e in ev if e.guid == "T1")
    assert any(e.guid == "T5" and e.role == "BUS" for e in ev)     # receives + forwards
    assert any(e.guid == "T6" and e.role == "SOURCE" for e in ev)  # sends only stays source
    assert any(e.guid == "T3" and abs(e.pos - 10.6) < 1e-6 and abs(e.r - 1.4) < 1e-6 for e in ev)
    assert any(e.guid == "T1" and abs(e.pos - 10.8) < 1e-6 and abs(e.l - 1.05) < 1e-6 for e in ev)

    ov = overloads()
    assert len(ov) == 4, len(ov)
    t2s = segs("A", "T2")
    assert len(t2s) == 2
    assert abs(t2s[0].startPos - 10.1) < 1e-6 and abs(t2s[0].endPos - 10.2) < 1e-6
    assert t2s[0].polls == 2 and abs(t2s[0].peakL - 1.25) < 1e-6 and abs(t2s[0].peakR - 1.05) < 1e-6
    assert t2s[0].role == "SOURCE" and t2s[0].clipL and t2s[0].clipR
    assert abs(t2s[1].startPos - 10.4) < 1e-6 and abs(t2s[1].endPos - 10.5) < 1e-6
    assert t2s[1].polls == 2 and abs(t2s[1].peakL - 1.2) < 1e-6 and abs(t2s[1].peakR - 1.2) < 1e-6
    t3s = segs("A", "T3")
    assert len(t3s) == 1 and t3s[0].role == "RETURN" and t3s[0].polls == 2
    assert abs(t3s[0].startPos - 10.6) < 1e-6 and abs(t3s[0].peakR - 1.45) < 1e-6
    t1s = segs("A", "T1")
    assert len(t1s) == 1 and t1s[0].role == "BUS" and t1s[0].polls == 2
    assert abs(t1s[0].startPos - 10.8) < 1e-6 and abs(t1s[0].peakL - 1.05) < 1e-6

    # ---- HIST rows show observed L/R, merged overload summary, roles, time ----
    click(int(fit.rectW * .30) - 38, 273)
    click(60, 405)
    assert s.mode == "HIST" and names()[:3] == ["T1", "T3", "T2"], names()
    r2, i2 = find("T2")
    assert r2.role == "SOURCE" and r2.hProject == "A"
    assert abs(r2.hPos - 10.4) < 1e-6 and abs(r2.hEndPos - 10.5) < 1e-6
    assert abs(r2.hL - 1.2) < 1e-6 and abs(r2.hR - 1.1) < 1e-6
    assert abs(r2.hPeakL - 1.25) < 1e-6 and abs(r2.hPeakR - 1.2) < 1e-6
    assert r2.hOverload == 2 and r2.hOvlPolls == 4
    assert abs(r2.hOvlStart - 10.4) < 1e-6 and abs(r2.hOvlEnd - 10.5) < 1e-6
    assert abs(r2.hOvlPeakL - 1.25) < 1e-6 and abs(r2.hOvlPeakR - 1.2) < 1e-6
    r3, i3 = find("T3")
    assert r3.role == "RETURN" and r3.hOverload == 1 and abs(r3.hPos - 10.6) < 1e-6
    assert abs(r3.hL - .1) < 1e-6 and abs(r3.hR - 1.45) < 1e-6
    r1, i1 = find("T1")
    assert r1.role == "BUS" and r1.hOverload == 1 and abs(r1.hPos - 10.8) < 1e-6
    assert abs(r1.hL - 1.05) < 1e-6 and abs(r1.hR - 0) < 1e-6
    rt = work.rackText
    texts = [str(rt[i][1]) for i in range(1, len(rt)+1)]
    assert any("OVL " in x for x in texts), texts
    for role in ("SOURCE", "RETURN", "BUS"):
        assert role in texts, (role, texts)

    # Clicking the track name selects the recorded track.
    click(name_x, row_y(i2))
    assert h.sel.id == "T2" and not h.writes

    # Clicking the time button seeks without forcing playback or selecting.
    p.rt.execute("reaper.SetOnlyTrackSelected(H.tr[4])")
    assert h.sel.id == "T4"
    h.cursor, h.seeks0 = 0, len(h.seeks)
    assert h.ps == 0 and h.plays == 0
    click(time_x, row_y(i2))
    assert len(h.seeks) == h.seeks0 + 1
    assert abs(h.cursor - 10.4) < 1e-6 and abs(h.seeks[len(h.seeks)].pos - 10.4) < 1e-6
    assert h.seeks[len(h.seeks)].moveview
    assert h.ps == 0 and h.plays == 0 and h.sel.id == "T4"
    assert work.msg.startswith("SEEK "), work.msg
    # Seek failure is gentle: cursor, selection and transport stay untouched.
    nseeks = len(h.seeks)
    h.cursor, h.seekBlock = 0, True
    click(time_x, row_y(i2))
    assert len(h.seeks) == nseeks and h.cursor == 0 and h.sel.id == "T4"
    assert h.ps == 0 and h.plays == 0 and "SEEK" in work.msg
    h.seekBlock = "error"
    click(time_x, row_y(i2))
    assert len(h.seeks) == nseeks and h.cursor == 0 and h.sel.id == "T4" and "SEEK" in work.msg
    h.seekBlock = None

    # ---- PIN blocks switching; time jump still works and preserves PIN ----
    p.rt.execute("H.work:pin(H.tr[4])")
    assert work.lock == "T4" and h.sel.id == "T4"
    click(name_x, row_y(i2))
    assert h.sel.id == "T4" and work.msg == "UNPIN TO SWITCH"
    h.cursor = 0
    click(time_x, row_y(i2))
    assert abs(h.cursor - 10.4) < 1e-6 and h.sel.id == "T4" and work.lock == "T4"
    p.rt.execute("H.work:pin(H.tr[4])")
    assert not work.lock
    click(name_x, row_y(i2))
    assert h.sel.id == "T2"

    # ---- Reorder: the record follows its GUID to the new row number ----
    p.rt.execute("""
      local tr=table.remove(H.tr,3)
      table.insert(H.tr,6,tr)
      for i,tr in ipairs(H.tr) do tr.IP_TRACKNUMBER=i end
      H.version=H.version+1
    """)
    step()
    r3, i3 = find("T3")
    assert r3.index == 5, r3.index
    assert work.trackByGuid(work, "T3").id == "T3"
    p.rt.execute("reaper.SetOnlyTrackSelected(H.tr[3])")  # old number 3 is now T4
    assert h.sel.id == "T4"
    click(name_x, row_y(i3))
    assert h.sel.id == "T3"

    # ---- Delete T1 and reuse its number for a brand-new track ----
    p.rt.execute("""
      H.tr[1]={id="N1",name="New Track 1",IP_TRACKNUMBER=1,l=0,r=0,I_SOLO=0,B_MUTE=0,I_FOLDERDEPTH=0}
      for i,tr in ipairs(H.tr) do tr.IP_TRACKNUMBER=i end
      H.version=H.version+1
    """)
    step()
    r1, i1 = find("T1")
    assert r1.missing and r1.role == "BUS" and r1.hOverload == 1
    assert "N1" not in names()
    p.rt.execute("reaper.SetOnlyTrackSelected(H.tr[2])")
    assert h.sel.id == "T2"
    click(name_x, row_y(i1))
    assert h.sel.id == "T2" and h.sel.id != "N1" and work.msg == "TRACK CHANGED"
    # A removed track's record can still seek to its recorded project time.
    h.cursor, nseeks = 0, len(h.seeks)
    click(time_x, row_y(i1))
    assert len(h.seeks) == nseeks + 1 and abs(h.cursor - 10.8) < 1e-6 and h.sel.id == "T2"

    # ---- Project B: loop wrap, playhead drags, pause/resume, recording ----
    h.project = "B"
    h.ps = 0
    step()
    s = work.pageStates.TRACK_FINDER
    st = stats()
    assert st["project"] == "B" and st["overloads"] == 0 and st["count"] == 0
    assert len(overloads("A")) == 4 and len(overloads()) == 0, (len(overloads("A")), len(overloads()), st)
    assert not work.finderOpen
    zero()
    h.ps = 1
    t[8].l, t[9].l = 1.05, 1.1
    poll(28.0)
    t[8].l, t[8].r = 0, 0
    t[9].l = 1.2
    poll(28.1)
    t[9].l, t[10].l = 1.3, 1.06   # loop wrap 28.x -> 1.x is a discontinuity
    poll(1.0)
    t[10].l, t[10].r = 0, 0
    t[9].l = 1.4
    poll(1.1)
    t[9].l = 1.5                  # drag playhead forward
    poll(15.0)
    t[9].l = 1.6
    poll(15.1)
    t[9].l = 1.7                  # drag playhead backward
    poll(5.0)
    t[9].l = 1.8
    poll(5.1)
    t[9].l, t[9].r = 0, 0
    h.ps = 0
    step()
    st = stats()
    assert st["project"] == "B" and st["breaks"] == 3, st
    t9ev = [e for e in events() if e.guid == "T9"]
    assert [round(e.pos, 2) for e in t9ev] == [28.0, 28.1, 1.0, 1.1, 15.0, 15.1, 5.0, 5.1]
    assert all(t9ev[i].time < t9ev[i+1].time for i in range(len(t9ev)-1))
    t9s = segs("B", "T9")
    assert len(t9s) == 4, [(x.startPos, x.endPos) for x in t9s]
    expect = [(28.0, 28.1, 1.2), (1.0, 1.1, 1.4), (15.0, 15.1, 1.6), (5.0, 5.1, 1.8)]
    for seg, (a, b, pk) in zip(t9s, expect):
        assert abs(seg.startPos-a) < 1e-6 and abs(seg.endPos-b) < 1e-6, (seg.startPos, seg.endPos)
        assert seg.polls == 2 and abs(seg.peakL-pk) < 1e-6 and abs(seg.peakR) < 1e-6
    assert len(segs("B", "T8")) == 1 and abs(segs("B", "T8")[0].peakL - 1.05) < 1e-6
    assert len(segs("B", "T10")) == 1 and abs(segs("B", "T10")[0].peakL - 1.06) < 1e-6

    click(int(fit.rectW * .30) - 38, 273)
    s = work.pageStates.TRACK_FINDER
    click(60, 405)
    assert s.mode == "HIST" and names()[:3] == ["T9", "T10", "T8"], names()
    r9, i9 = find("T9")
    assert r9.hOverload == 4 and abs(r9.hPos - 5.0) < 1e-6 and abs(r9.hEndPos - 5.1) < 1e-6
    assert abs(r9.hOvlPeakL - 1.8) < 1e-6 and abs(r9.hPeakL - 1.8) < 1e-6
    r10, _ = find("T10")
    assert abs(r10.hPos - 1.0) < 1e-6 and abs(r10.hOverload - 1) < 1e-6
    # Overload record time jumps to the start of the merged overload event.
    h.cursor = 0
    click(time_x, row_y(i9))
    assert abs(h.cursor - 5.0) < 1e-6 and h.ps == 0 and h.plays == 0

    # Resume after stop: a new segment; pause freezes the capture.
    h.ps = 1
    t[9].l = 1.9
    poll(20.0)
    t[9].l = 2.0
    poll(20.1)
    t9s = segs("B", "T9")
    assert len(t9s) == 5 and abs(t9s[4].startPos - 20.0) < 1e-6 and t9s[4].polls == 2
    h.ps = 2
    frozen = stats()
    for _ in range(10):
        step(dt=.05)
    nowst = stats()
    assert nowst["count"] == frozen["count"] and nowst["cursor"] == frozen["cursor"]

    # Recording capture still merges overloads; seeking is blocked while recording.
    h.ps = 5
    t[9].l = 0
    t[12].l, t[12].r = 0, 1.1
    poll(30.0)
    t[12].r = 1.2
    poll(30.1)
    t12s = segs("B", "T12")
    assert len(t12s) == 1 and t12s[0].polls == 2 and abs(t12s[0].peakR - 1.2) < 1e-6
    assert t12s[0].role == "SOURCE"
    r12, i12 = find("T12")
    nseeks, h.cursor = len(h.seeks), 0
    click(time_x, row_y(i12), dt=.03)
    assert len(h.seeks) == nseeks and h.cursor == 0 and h.ps == 5 and h.plays == 0
    assert work.msg == "RECORDING", work.msg
    h.ps = 0
    step()
    assert len(overloads()) == 8  # T8 + T10 + 5 T9 + T12
    assert events() and len(events()) > 0

    # CLR PK clears this project's overloads and clip flags only.
    t[9].l, t[9].r = 1.5, 1.5
    step()
    assert s.clips >= 1
    zero()                   # keep the sticky finder clip flag, not fresh peaks
    click(width-185, 307)  # CLR PK
    st = stats()
    assert st["overloads"] == 0 and len(overloads()) == 0 and s.clips == 0
    assert len(overloads("A")) == 4, len(overloads("A"))
    assert len(events()) > 0  # signal history itself is not discarded by CLR PK

    # Returning to A restores A's overload records; B's are gone.
    zero()
    h.project = "A"
    step()
    st = stats()
    assert st["project"] == "A" and st["overloads"] == 4
    assert len(overloads("B")) == 0 and len(overloads("A")) == 4
    assert st["count"] == 0  # T01 window history is still per-project and starts fresh
    click(int(fit.rectW * .30) - 38, 273)
    s = work.pageStates.TRACK_FINDER
    click(60, 405)
    assert s.mode == "HIST" and names() == ["T1", "T3", "T2"], names()
    ra, _ = find("T1")
    assert ra.missing and ra.role == "BUS" and ra.hOverload == 1 and abs(ra.hPos - 10.8) < 1e-6
    rb, _ = find("T2")
    assert rb.role == "SOURCE" and rb.hOverload == 2 and abs(rb.hPos - 10.4) < 1e-6
    rc, _ = find("T3")
    assert rc.role == "RETURN" and rc.hOverload == 1 and abs(rc.hPos - 10.6) < 1e-6
    print("OK", platform, "T02 overload records: L/R peaks, 10 Hz observed precision, merge, roles, wrap/drag, reorder/delete/PIN, seek without play, CLR PK isolation")

def exercise_folders(script, ratio):
    mock = MOCK + """
H.tr[2].I_FOLDERDEPTH=1
H.tr[4].I_FOLDERDEPTH=-2
function r.GetTrackDepth(t)
  local i=t.IP_TRACKNUMBER
  return i==2 and 1 or (i==3 or i==4) and 2 or 0
end
function r.SetMediaTrackInfo_Value(t,k,v)
  assert(k=="I_FOLDERCOMPACT" and t.I_FOLDERDEPTH==1 and not t.removed)
  t[k]=v;H.writes=H.writes+1
end
r.SetOnlyTrackSelected(H.tr[5])
""" + f"""
function reaper.GetOS() return "{'macOS-arm64' if ratio == 2 else 'Other'}" end
local init=gfx.init
function gfx.init(...) init(...);gfx.ext_retina={ratio} end
"""
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + mock):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280*ratio,791*ratio), auto_dock=False)
    h = p.H
    work, fit, t = h.work, h.fit, h.tr

    def step(x=0, y=0, cap=0, dt=.10):
        a,b = fit.point(fit,x,y)
        p.set_state(mx=a,my=b,cap=cap)
        p.step(dt)
        assert not h.err, h.err

    def click(x,y,cap=1):
        step(x,y,cap)
        assert not work.cargo and h.sel.id == "T5"
        step(x,y)
        assert h.sel.id == "T5"

    step()
    step()
    assert fit.ratio == ratio
    state = work.pageStates.TRACKS
    click(64,340)  # Nested parent, both levels end on track 4.
    assert t[2].I_FOLDERCOMPACT == 2 and state.matches[3] == 4
    click(56,319)
    assert t[1].I_FOLDERCOMPACT == 2 and len(state.matches) == 157 and state.matches[2] == 4
    # Shift from track 5 to the parent must skip the three folded tracks.
    step(104,319,9)
    step()
    assert h.selections.T1 and h.selections.T5
    assert not any(h.selections["T"+str(i)] for i in (2,3,4))
    step(30,319,1)
    assert work.cargo.kind == "SEND" and work.cargo.src.id == "T1"
    step(30,319)
    work.chooseTrack(work,t[5],False)
    assert not work.cargo and h.writes == 2
    work.setQuery(work,"Vox")
    step()
    assert len(state.matches) == 2 and state.matches[1] == 2
    n,order = work.trackRows(work,True)
    assert n == 157 and order[2] == 4
    work.setQuery(work,"")
    step()
    # Changes from native TCP may not increment the project version.
    t[1].I_FOLDERCOMPACT = 0
    step(dt=.45)
    assert len(state.matches) == 158 and t[2].I_FOLDERCOMPACT == 2
    click(64,340,2)
    assert t[2].I_FOLDERCOMPACT == 1 and len(state.matches) == 160
    click(64,340,2)
    assert t[2].I_FOLDERCOMPACT == 0 and h.writes == 4
    click(56,319)
    click(int(fit.rectW * .30) - 38, 273)
    s = work.pageStates.TRACK_FINDER
    assert s.mode == "LIVE" and [s.rows[i].id for i in (1,2)] == ["T2","T4"]
    s.mode,s.reset = "ALL",True
    step(dt=.3)
    assert len(s.rows) == 157 and s.rows[2].id == "T5"
    x = min(370,max(250,int(fit.rectW*.265))) + 71
    click(x,343)
    assert len(s.rows) == 160 and t[1].I_FOLDERCOMPACT == 0
    click(x,343)
    assert len(s.rows) == 157 and t[1].I_FOLDERCOMPACT == 2 and h.writes == 7
    assert t[4].I_FOLDERDEPTH == -2 and h.version == 0
    print("OK",ratio,"nested folders, native refresh, search, narrow dock, LIVE and ALL")


with TemporaryDirectory() as tmp:
    entry = "last_draw = reaper.time_precise()\nloop()"
    script = Path(tmp) / build_panel.SCRIPT
    script.write_text(build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n"+entry), encoding="utf-8")
    for ratio in (1,2):
        exercise_folders(script, ratio)
        exercise(script, ratio)
        off_line = exercise_history_off(script, ratio) if ratio == 1 else ""
        if ratio == 1:
            on_line = exercise_history(script, ratio)
            exercise_overload(script, ratio)
            print("HISTORY OVERHEAD", off_line, "|", on_line)
        else:
            exercise_history(script, ratio)
            exercise_overload(script, ratio)
