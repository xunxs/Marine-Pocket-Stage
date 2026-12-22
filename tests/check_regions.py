"""K01: region sections in MARK/LOOP, temporary section loops and safe exits.

Drives the assembled panel with a project-aware mock TimeMap that changes both
tempo and time signature, overlapping regions, gaps and two projects.
"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

MOCK = r'''
local r=reaper
H.project="A"
H.ext={A={},B={}}
H.prefs={}
H.version=0
H.writes=0
H.clicks={}
H.loopWrites=0
H.repeatWrites=0
H.markerWrites=0
H.mbWrites=0
H.undoBegin=0
H.undoEnd=0
H.undoLabels={}
H.undoOpen=false
H.pos=0
H.jump=0
H.ps=0
H.response=0
H.menu=nil
H.text=""
H.mb=nil
H.ranges={A={a=50,b=60,on=0},B={a=100,b=110,on=1}}
H.items={
  A={
    {region=true,a=4,b=8,label="VERSE",num=3},
    {region=true,a=28,b=36,label="OUTRO",num=6},
    {region=true,a=0,b=4,label="PICKUP",num=2},
    {region=true,a=0,b=16,label="INTRO",num=1},
    {region=true,a=12,b=20,label="BRIDGE",num=5},
    {region=true,a=8,b=12.5,label="CHORUS",num=4},
    {region=false,a=6,label="MARK A",num=10},
  },
  B={
    {region=true,a=10,b=20,label="B1",num=1},
    {region=true,a=30,b=40,label="B2",num=2},
  },
}
-- Bars: 4 bars of 4/4 at 120 (2 s), 4 bars of 3/4 at 120 (1.5 s),
-- then 6/8 at 180 (1 s per bar). 0-based measure index like REAPER.
H.tm={}
do
  local t,qn=0,0
  local function add(count,num,den,bpm)
    local dur=num*(4/den)*(60/bpm)
    for _=1,count do
      H.tm[#H.tm+1]={t=t,n=num,d=den,bpm=bpm,dur=dur,qnS=qn,qnE=qn+num*(4/den)}
      t=t+dur;qn=qn+num*(4/den)
    end
  end
  add(4,4,4,120)
  add(4,3,4,120)
  add(56,6,8,180)
end
local function barAt(t)
  t=math.max(0,t or 0)
  for i=1,#H.tm do
    local b=H.tm[i]
    if t<b.t+b.dur-1e-9 or i==#H.tm then return b,i-1 end
  end
end
function r.EnumProjects() return H.project end
function r.GetProjectStateChangeCount() return H.version end
function r.GetExtState(s,k) return H.prefs[k] or "" end
function r.SetExtState(s,k,v) H.prefs[k]=v end
function r.DeleteExtState(s,k) H.prefs[k]=nil end
function r.SetProjExtState(p,s,k,v)
  H.ext[H.project][k]=(v~="" and v or nil);H.version=H.version+1;H.writes=H.writes+1
end
function r.GetProjExtState(p,s,k)
  local v=H.ext[H.project][k]
  return v and 1 or 0,v or ""
end
function r.GetSet_LoopTimeRange2(p,set,loop,a,b)
  assert(loop)
  local target=(p=="A" or p=="B") and p or H.project
  local rng=H.ranges[target]
  if set then H.loopWrites=H.loopWrites+1;rng.a=a;rng.b=b end
  return rng.a,rng.b
end
function r.GetSetRepeatEx(p,v)
  local target=(p=="A" or p=="B") and p or H.project
  local rng=H.ranges[target]
  if v>=0 then H.repeatWrites=H.repeatWrites+1;rng.on=v end
  return rng.on
end
function r.Undo_BeginBlock2(proj)
  assert(not H.undoOpen);H.undoOpen=true;H.undoBegin=H.undoBegin+1
  H.undoProj=proj or H.project
end
function r.Undo_EndBlock2(p,label)
  assert(H.undoOpen);H.undoOpen=false;H.undoEnd=H.undoEnd+1
  H.undoLabels[#H.undoLabels+1]=label
end
function r.Undo_OnStateChangeEx2() H.undoStates=(H.undoStates or 0)+1 end
function r.TimeMap2_timeToBeats(p,t)
  local b,i=barAt(t)
  local frac=math.max(0,math.min(1,(math.max(0,t or 0)-b.t)/b.dur))
  local beats=frac*b.n
  local full=0
  for k=1,i do full=full+H.tm[k].n end
  return beats,i,b.n,full+beats,b.d
end
function r.TimeMap_GetMeasureInfo(p,i)
  local b=H.tm[math.floor(i)+1]
  if not b then return nil end
  return b.t,b.qnS,b.qnE,b.n,b.d,b.bpm
end
function r.TimeMap_GetTimeSigAtTime(p,t)
  local b=barAt(t)
  return b.n,b.d,b.bpm
end
function r.TimeMap2_beatsToTime(p,beat,bar)
  local b=H.tm[(bar or 0)+1]
  if not b then return 0 end
  return b.t+(beat/b.n)*b.dur
end
function r.CountTempoTimeSigMarkers() return 0 end
function r.GetSetProjectInfo(p,k,mode,set) if k=="PROJECT_SRATE" then return 44100 end;return 0 end
function r.GetCursorPosition() return H.pos end
function r.GetPlayPosition() return H.pos end
function r.GetPlayState() return H.ps end
function r.SetEditCurPos(t) H.jump=t;H.pos=t end
function r.Master_GetTempo() return 120 end
function r.GetProjectLength() return 60 end
function r.GetToggleCommandState() return 0 end
function r.IsProjectDirty() return 0 end
function r.Main_OnCommand(c,f) H.clicks[#H.clicks+1]=c end
function r.UpdateTimeline() end
function r.UpdateArrange() end
function r.EnumProjectMarkers3(p,i)
  local list=H.items[H.project]
  local it=list and list[i+1]
  if not it then return 0 end
  return 1,it.region and true or false,it.a,it.region and it.b or 0,it.label or "",it.num or (i+1),it.color or 0
end
function r.AddProjectMarker2(p,isRegion,a,b,name,num,color)
  local list=H.items[H.project]
  H.markerWrites=H.markerWrites+1
  list[#list+1]={region=isRegion and true or false,a=a,b=b,label=name or "",num=(num and num>=0) and num or (#list+20),color=color or 0}
  H.version=H.version+1
  return #list
end
function r.SetProjectMarkerByIndex2(p,idx,isRegion,a,b,num,name,color,flags)
  local it=H.items[H.project][idx+1]
  if not it then return false end
  H.markerWrites=H.markerWrites+1;it.a=a;it.label=name or "";H.version=H.version+1;return true
end
function r.DeleteProjectMarkerByIndex(p,idx)
  local list=H.items[H.project]
  if not list[idx+1] then return false end
  table.remove(list,idx+1);H.markerWrites=H.markerWrites+1;H.version=H.version+1;return true
end
function r.GetUserInputs() return true,H.text or "" end
function r.MB(msg,title) H.mb=msg;return 6 end
function gfx.showmenu(s) H.menu=s;return H.response or 0 end
H.tr={{ID="a",name="KICK",IP_TRACKNUMBER=1,D_VOL=1,I_FXEN=1,I_SOLO=0,I_RECARM=0,B_MUTE=0}}
function r.GetSelectedTrack() return H.tr[1] end
function r.GetTrack(p,i) return H.tr[i+1] end
function r.CountTracks() return #H.tr end
function r.GetTrackGUID(t) return t.ID end
function r.ValidatePtr2() return true end
function r.ValidatePtr() return true end
function r.GetSetMediaTrackInfo_String(t,k) return true,t.name or "" end
function r.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function r.SetMediaTrackInfo_Value(t,k,v) H.writes=H.writes+1;t[k]=v end
function r.GetMasterTrack() return {master=true} end
function r.Track_GetPeakInfo() return 0 end
function r.TrackFX_GetCount() return 0 end
function r.GetTrackNumSends() return 0 end
function r.GetTrackSendInfo_Value() return 0 end
function r.SetOnlyTrackSelected() end
function r.IsTrackSelected() return false end
function r.CountSelectedMediaItems() return 0 end
function r.GetSelectedMediaItem() return nil end
function r.GetMediaSourceLength() return 0,false end
function r.GetMediaSourceNumChannels() return 2 end
function r.new_array(n) return {} end
function r.PCM_Source_CreateFromFile(path) return path end
function r.PCM_Source_Destroy() end
function r.PCM_Source_GetPeaks() return 0 end
function r.atexit(f) H.exit=f end
function r.GetLastColorThemeFile() return "" end
function r.file_exists() return false end
function r.GetResourcePath() return "." end
function r.GetUserFileName() return false,"" end
function r.GetMousePosition() return 0,0 end
'''

def expected_bars():
    return {"INTRO": 10, "PICKUP": 2, "VERSE": 2, "CHORUS": 3, "BRIDGE": 8, "OUTRO": 8}


def run(script):
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(926, 260), auto_dock=False)
    h = p.H
    work, fit = h.work, h.fit

    def step(x=-200, y=-200, cap=0, dt=.06, wheel=0):
        p.set_state(mx=x, my=y, cap=cap)
        if wheel:
            p.rt.globals().gfx.mouse_wheel = wheel
        p.step(dt)
        assert not h.err, h.err

    def click(x, y, cap=1, dt=.06):
        a, b = fit.point(fit, x, y)
        step(a, b, cap, dt)
        step(a, b, 0, dt)

    def lua(code):
        p.rt.execute(code)

    def call(expr):
        return p.rt.eval("function() return " + expr + " end")()

    lua('''
function _cur(pos)
  local v=H.work:currentSection(pos)
  return v and v.text or ""
end
function _ord(v) return H.work:sectionOrd(v) or 0 end
''')
    g = p.rt.globals()

    def region_texts():
        return [work.regions[i].text for i in range(1, len(work.regions) + 1)]

    def region_fields():
        return [(work.regions[i].num, work.regions[i].a, work.regions[i].b,
                 work.regions[i].bars) for i in range(1, len(work.regions) + 1)]

    W = None

    def cell(i, n, y, b=1):
        click(229 + int(W * (i - .5) / n), y, b)

    def page(j):
        cell(j, 6, 181)
        assert work.page == ['VU', 'LOOP', 'FAV', 'FX', 'MARK', 'USER'][j - 1], work.page

    def mark_state():
        return p.rt.eval('function() return H.work:pageState("MARK") end')()

    def counters():
        return (h.undoBegin, h.undoEnd, h.loopWrites, h.repeatWrites,
                h.markerWrites, h.writes)

    def range_a():
        return (h.ranges.A.a, h.ranges.A.b, h.ranges.A.on)

    def range_b():
        return (h.ranges.B.a, h.ranges.B.b, h.ranges.B.on)

    def set_range_a(a, b, on):
        lua(f'H.ranges.A.a={a};H.ranges.A.b={b};H.ranges.A.on={on}')

    step(); step()
    W = fit.meter - 18
    assert W == 418, W
    assert work.proj == "A"
    assert region_texts() == ["INTRO", "PICKUP", "VERSE", "CHORUS", "BRIDGE", "OUTRO"], region_texts()
    bars = expected_bars()
    for i in range(1, 7):
        v = work.regions[i]
        assert v.bars == bars[v.text], (v.text, v.bars, bars[v.text])
    assert [(work.regions[i].a, work.regions[i].b) for i in range(1, 7)] == [
        (0, 16), (0, 4), (4, 8), (8, 12.5), (12, 20), (28, 36)]
    assert counters() == (0, 0, 0, 0, 0, 0), counters()

    # Overlap rule: latest start wins, equal starts keep the shorter inner region.
    expected_current = [(0, "PICKUP"), (1, "PICKUP"), (3.9, "PICKUP"), (4, "VERSE"),
                        (5, "VERSE"), (8, "CHORUS"), (10, "CHORUS"), (12, "BRIDGE"),
                        (12.2, "BRIDGE"), (15, "BRIDGE"), (18, "BRIDGE"), (20, ""),
                        (22, ""), (28, "OUTRO"), (35.9, "OUTRO"), (36, ""), (40, "")]
    for pos, name in expected_current:
        assert g._cur(pos) == name, (pos, g._cur(pos), name)
    assert g._ord(work.regions[2]) == 2 and g._ord(work.regions[6]) == 6

    # Existing marker page remains the default view and still adds native markers.
    page(5)
    st = mark_state()
    assert st.view == "mark" and st.page == 0
    assert [work.marks[i].label for i in range(1, len(work.marks) + 1)] == ["MARK A"]
    h.pos = 7
    step()
    click(550, 205)  # + MARK
    assert len(work.marks) == 2 and h.markerWrites == 1, (len(work.marks), h.markerWrites)
    assert region_texts() == ["INTRO", "PICKUP", "VERSE", "CHORUS", "BRIDGE", "OUTRO"]
    base = counters()

    # Region view: sorted list, times, bars and current section. Browsing is read-only.
    h.pos = 0
    step()
    click(352, 252)  # REGIONS tab
    st = mark_state()
    assert st.view == "region" and st.rpage == 0, (st.view, st.rpage)
    step(300, 205, 0)  # hover first region row
    assert work.hover == "R1  00:00.00-00:16.00  10 BARS / CLICK GO / RIGHT MENU", work.hover
    step()
    click(631, 252)  # next page
    assert st.rpage == 1
    step(300, 205, 0)
    assert work.hover == "R3  00:04.00-00:08.00  2 BARS / CLICK GO / RIGHT MENU", work.hover
    step()
    click(300, 205)  # VERSE row -> seek only
    assert (h.jump, h.pos) == (4, 4) and work.msg == "SECTION 3/6", (h.jump, h.pos, work.msg)
    assert g._cur(h.pos) == "VERSE"
    assert counters() == base, (counters(), base)

    # Rendered highlight follows the current section on row 1 / row 2.
    step()
    row1_a = p.img.crop((229, 194, 532, 217)).tobytes()
    row2_a = p.img.crop((229, 222, 532, 245)).tobytes()
    click(300, 233)  # CHORUS row
    assert h.jump == 8 and g._cur(h.pos) == "CHORUS"
    step()
    row1_b = p.img.crop((229, 194, 532, 217)).tobytes()
    row2_b = p.img.crop((229, 222, 532, 245)).tobytes()
    assert row1_a != row1_b and row2_a != row2_b, "current section highlight did not move"

    # Pagination label jumps to the current section page; arrows clamp.
    h.pos = 30
    step()
    click(598, 252)
    assert st.rpage == 2, st.rpage
    click(631, 252)
    assert st.rpage == 2
    click(563, 252)
    assert st.rpage == 1
    click(563, 252)
    assert st.rpage == 0
    click(563, 252)
    assert st.rpage == 0
    assert counters() == base

    # Previous / next navigate section starts only, across gaps and overlaps.
    h.pos = 10
    step()
    click(613, 205)  # NEXT -> BRIDGE (12)
    assert (h.jump, work.msg) == (12, "SECTION 5/6"), (h.jump, work.msg)
    click(555, 205)  # PREV at 12 -> CHORUS (8)
    assert (h.jump, work.msg) == (8, "SECTION 4/6"), (h.jump, work.msg)
    lua('H.pos=12.2'); step()
    click(613, 205)  # inside overlapping BRIDGE -> next start OUTRO (28)
    assert h.jump == 28 and g._cur(h.pos) == "OUTRO"
    lua('H.pos=22'); step()
    click(613, 205)  # gap -> next OUTRO
    assert h.jump == 28
    lua('H.pos=22'); step()
    click(555, 205)  # gap -> previous BRIDGE
    assert h.jump == 12
    lua('H.pos=40;H.jump=12'); step()
    click(613, 205)  # trailing gap -> none
    assert h.jump == 12 and work.msg == "NO NEXT SECTION", (h.jump, work.msg)
    lua('H.pos=0;H.jump=0'); step()
    click(555, 205)  # at project start -> none
    assert h.jump == 0 and work.msg == "NO PREV SECTION", (h.jump, work.msg)
    lua('H.pos=4'); step()
    click(555, 205)  # equal-start group -> lands on inner current PICKUP at 0
    assert h.jump == 0 and work.msg == "SECTION 2/6"
    lua('H.pos=0'); step()
    click(613, 205)  # same-start siblings are skipped for next
    assert h.jump == 4 and work.msg == "SECTION 3/6"
    assert counters() == base, (counters(), base)

    # Row menu: go, loop and detail; browsing never edits regions.
    lua('H.pos=10'); step()
    click(598, 252)  # page at playhead (CHORUS, page 1)
    assert st.rpage == 1
    h.response = 1
    click(300, 233, 2)
    assert h.jump == 8 and "跳转到起点" in h.menu
    h.response = 3
    click(300, 233, 2)
    assert "CHORUS" in h.mb and "00:08.00 - 00:12.50" in h.mb and "3 小节" in h.mb, h.mb
    assert counters() == base, (counters(), base)

    # Temporary section loop from MARK: saves user's range and repeat.
    set_range_a(50, 60, 0)
    lua('H.pos=10'); step()
    u, lw, rw = h.undoEnd, h.loopWrites, h.repeatWrites
    click(555, 233)  # LOOP current CHORUS
    assert range_a() == (8, 12.5, 1), range_a()
    assert h.loopWrites == lw + 1 and h.repeatWrites == rw + 1 and h.undoEnd == u + 1
    assert h.undoLabels[len(h.undoLabels)] == "MARINE - SECTION LOOP"
    assert not h.undoOpen
    t = work.loopTemp
    assert t and (t.num, t.a, t.b, t.origA, t.origB, t.origOn, t.proj) == (4, 8, 12.5, 50, 60, 0, "A")
    assert work.msg == "SECTION LOOP"
    # Pressing the same section again restores immediately.
    u, lw, rw = h.undoEnd, h.loopWrites, h.repeatWrites
    click(555, 233)
    assert range_a() == (50, 60, 0), range_a()
    assert work.loopTemp is None and work.msg == "RESTORE LOOP"
    assert h.loopWrites == lw + 1 and h.repeatWrites == rw + 1 and h.undoEnd == u + 1
    assert h.undoLabels[len(h.undoLabels)] == "MARINE - RESTORE LOOP"
    # ORIG with nothing saved does not write.
    before = counters()
    click(613, 233)
    assert work.msg == "NO ORIGINAL LOOP" and counters() == before

    # LOOP page strip (SEG / ORIG) shares the same temporary section loop.
    lua('H.pos=10'); step()
    page(2)
    u, lw = h.undoEnd, h.loopWrites
    click(570, 252)  # SEG
    assert range_a() == (8, 12.5, 1) and work.loopTemp.num == 4
    assert h.undoEnd == u + 1 and h.loopWrites == lw + 1
    page(5)  # MARK
    assert work.loopTemp is not None and range_a() == (8, 12.5, 1)
    assert mark_state().view == "region"
    page(2)  # LOOP still keeps it
    assert work.loopTemp is not None
    # Leaving for any other page restores the user's loop.
    u = h.undoEnd
    page(1)  # VU
    step()
    assert work.loopTemp is None and range_a() == (50, 60, 0), (work.loopTemp, range_a())
    assert h.undoEnd == u + 1 and h.undoLabels[len(h.undoLabels)] == "MARINE - RESTORE LOOP"

    # Switching the temporary loop to another section keeps the saved original.
    lua('H.pos=10'); step(); page(2)
    click(570, 252)  # SEG -> CHORUS
    assert range_a() == (8, 12.5, 1) and work.loopTemp.num == 4
    lua('H.pos=30'); step()
    click(570, 252)  # SEG -> OUTRO replaces the temporary target
    assert range_a() == (28, 36, 1) and work.loopTemp.num == 6
    t = work.loopTemp
    assert (t.origA, t.origB, t.origOn) == (50, 60, 0)
    click(622, 252)  # ORIG
    assert range_a() == (50, 60, 0) and work.loopTemp is None

    # Blank gap and equal-start / overlapping selection.
    lua('H.pos=22'); step()
    before = counters()
    click(570, 252)
    assert work.msg == "NO SECTION HERE" and counters() == before and work.loopTemp is None
    lua('H.pos=2'); step()
    click(570, 252)
    assert range_a() == (0, 4, 1) and work.loopTemp.num == 2
    click(622, 252)
    assert range_a() == (50, 60, 0) and work.loopTemp is None
    lua('H.pos=12.2'); step()
    click(570, 252)
    assert range_a() == (12, 20, 1) and work.loopTemp.num == 5
    # Moving into a gap and pressing SEG keeps the active temporary loop.
    lua('H.pos=22'); step()
    click(570, 252)
    assert work.msg == "NO SECTION HERE" and work.loopTemp is not None
    assert range_a() == (12, 20, 1)
    click(622, 252)
    assert range_a() == (50, 60, 0) and work.loopTemp is None

    # MARK LOOP button uses the current overlapping section too.
    page(5); lua('H.pos=12.2'); step()
    click(555, 233)
    assert range_a() == (12, 20, 1) and work.loopTemp.num == 5
    click(613, 233)
    assert range_a() == (50, 60, 0) and work.loopTemp is None

    # A manual loop edit ends the temporary state instead of fighting the user.
    page(2); lua('H.pos=10'); step()
    click(570, 252)
    assert range_a() == (8, 12.5, 1) and work.loopTemp is not None
    cell(3, 6, 205)  # "4" bars at bar 5 (9.5 s) -> 15 s
    assert range_a() == (9.5, 15, 1), range_a()
    assert work.loopTemp is None and work.msg == "LOOP 4 BARS", (work.loopTemp, work.msg)
    before = counters()
    click(622, 252)
    assert work.msg == "NO ORIGINAL LOOP" and counters() == before
    assert range_a() == (9.5, 15, 1)
    # LOOP BACK also leaves the temporary state and restores the saved loop.prev.
    set_range_a(50, 60, 0)
    lua('H.pos=10'); step()
    click(570, 252)
    assert work.loopTemp is not None
    cell(3, 4, 233)  # BACK
    assert range_a() == (50, 60, 0) and work.loopTemp is None, (range_a(), work.loopTemp)

    # External manual range or repeat edits silently drop the temporary state.
    set_range_a(50, 60, 0)
    lua('H.pos=5'); step(); page(2); click(570, 252)  # VERSE 4..8
    assert range_a() == (4, 8, 1) and work.loopTemp is not None
    lw, u = h.loopWrites, h.undoEnd
    lua('H.ranges.A.a=70;H.ranges.A.b=80'); step()
    assert work.loopTemp is None and range_a() == (70, 80, 1)
    assert h.loopWrites == lw and h.undoEnd == u
    before = counters()
    click(622, 252)
    assert work.msg == "NO ORIGINAL LOOP" and counters() == before
    set_range_a(50, 60, 0)
    lua('H.pos=5'); step(); click(570, 252)
    assert range_a() == (4, 8, 1)
    lua('H.ranges.A.on=0'); step()
    assert work.loopTemp is None and range_a() == (4, 8, 0)
    set_range_a(50, 60, 0)

    # Recording blocks entering and restoring; leaving the page waits until stop.
    lua('H.pos=10'); step()
    h.ps = 4
    step()
    before = counters()
    click(570, 252)
    assert work.msg == "RECORDING" and work.loopTemp is None and counters() == before
    h.ps = 0; step()
    click(570, 252)
    assert work.loopTemp is not None and range_a() == (8, 12.5, 1)
    h.ps = 4; step()
    click(622, 252)
    assert work.msg == "RECORDING" and work.loopTemp is not None and range_a() == (8, 12.5, 1)
    page(1)  # leaving while recording must not write
    step()
    assert work.loopTemp is not None and range_a() == (8, 12.5, 1)
    h.ps = 0
    step(dt=.3)
    assert work.loopTemp is None and range_a() == (50, 60, 0), (work.loopTemp, range_a())

    # Deleting the looped region restores the user's range.
    page(5); lua('H.pos=10'); step()
    click(555, 233)
    assert work.loopTemp is not None and range_a() == (8, 12.5, 1)
    lua('''
local list=H.items.A
for i=#list,1,-1 do if list[i].region and list[i].label=="CHORUS" then table.remove(list,i) end end
H.version=H.version+1
''')
    u = h.undoEnd
    step(dt=.35)
    assert "CHORUS" not in region_texts() and len(work.regions) == 5
    assert work.loopTemp is None and range_a() == (50, 60, 0), (work.loopTemp, range_a())
    assert h.undoEnd == u + 1 and h.undoLabels[len(h.undoLabels)] == "MARINE - RESTORE LOOP"
    step()

    # Editing the looped region's bounds invalidates and restores too.
    set_range_a(50, 60, 0)
    lua('H.pos=5'); step()
    click(555, 233)  # VERSE
    assert work.loopTemp is not None and range_a() == (4, 8, 1)
    lua('''
for _,it in ipairs(H.items.A) do if it.region and it.label=="VERSE" then it.b=9 end end
H.version=H.version+1
''')
    step(dt=.35)
    assert work.loopTemp is None and range_a() == (50, 60, 0), (work.loopTemp, range_a())
    lua('''
for _,it in ipairs(H.items.A) do if it.region and it.label=="VERSE" then it.b=8 end end
H.version=H.version+1
''')
    step(dt=.35)

    # Deleting a different region keeps the temporary section loop alive.
    set_range_a(50, 60, 0)
    lua('H.pos=5'); step()
    click(555, 233)
    assert work.loopTemp is not None and range_a() == (4, 8, 1)
    lua('''
local list=H.items.A
for i=#list,1,-1 do if list[i].region and list[i].label=="OUTRO" then table.remove(list,i) end end
H.version=H.version+1
''')
    step(dt=.35)
    assert work.loopTemp is not None and range_a() == (4, 8, 1)
    click(613, 233)
    assert range_a() == (50, 60, 0) and work.loopTemp is None

    # Switching projects restores project A's own loop and never writes project B.
    set_range_a(50, 60, 0)
    lua('H.pos=5'); step()
    click(555, 233)
    assert work.loopTemp is not None and range_a() == (4, 8, 1)
    lw, rw, u = h.loopWrites, h.repeatWrites, h.undoEnd
    lua('H.project="B"')
    step(dt=.35)
    assert work.proj == "B" and work.loopTemp is None
    assert range_b() == (100, 110, 1) and range_a() == (50, 60, 0), (range_b(), range_a())
    assert h.loopWrites == lw + 1 and h.repeatWrites == rw + 1 and h.undoEnd == u + 1
    assert h.undoProj == "A" and h.undoLabels[len(h.undoLabels)] == "MARINE - RESTORE LOOP"
    assert region_texts() == ["B1", "B2"] and [work.regions[i].bars for i in range(1, 3)] == [9, 10]
    assert mark_state().view == "mark"
    # Leading and internal gaps in project B.
    step()
    click(352, 252)
    h.pos = 5
    step()
    click(555, 205)
    assert work.msg == "NO PREV SECTION"
    click(613, 205)
    assert h.jump == 10 and work.msg == "SECTION 1/2"
    h.pos = 25; step()
    click(613, 205)
    assert h.jump == 30 and work.msg == "SECTION 2/2"
    click(555, 205)
    assert h.jump == 10 and work.msg == "SECTION 1/2"
    assert range_b() == (100, 110, 1)

    # A project without regions reports it and never writes.
    lua('''
local list=H.items.B
for i=#list,1,-1 do if list[i].region then table.remove(list,i) end end
H.version=H.version+1
''')
    step(dt=.35); step()
    assert len(work.regions) == 0
    before = counters()
    click(555, 205)  # PREV in region view
    assert work.msg == "NO REGIONS"
    click(555, 233)  # LOOP with no regions
    assert work.msg == "NO REGIONS"
    click(613, 233)  # ORIG with no temp
    assert work.msg == "NO ORIGINAL LOOP"
    assert counters() == before and range_b() == (100, 110, 1)

    # A project with its own loop keeps that loop when switching in.
    lua('H.project="A"')
    step(dt=.35); step()
    assert work.proj == "A" and work.loopTemp is None
    assert range_a() == (50, 60, 0), range_a()
    assert region_texts() == ["INTRO", "PICKUP", "VERSE", "BRIDGE"]
    assert [work.regions[i].bars for i in range(1, 5)] == [10, 2, 2, 8]
    assert h.undoOpen is False and h.undoBegin == h.undoEnd
    print("Passed K01 region sections, overlaps, gaps, meter/tempo bars, deletion and project isolation")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        root = Path(folder)
        code = build_panel.assemble()
        entry = "last_draw = reaper.time_precise()\nloop()"
        assert entry in code
        script = root / build_panel.SCRIPT
        script.write_text(code.replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry), encoding="utf-8")
        run(script)
