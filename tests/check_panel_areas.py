"""Exercise native Razor gestures and deck points in the assembled gfx panel.

The mock deliberately never advances the project revision for a Razor change.
Run with python tests/check_panel_areas.py. No REAPER process or media required.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import check_global_search as host
from check_mcp_deck import MOCK as MCP


FIXTURE = r"""
local r=reaper
local function id(n) return string.format("{12345678-ABCD-EFAB-CDEF-%012X}",n) end
H.master={ID=id(500),IP_TRACKNUMBER=0,raw="",ext="",name="MASTER"}
for i,t in ipairs(H.tracks) do t.ID,t.raw,t.ext=id(i),"","" end
H.tracks[1].name,H.tracks[2].name,H.tracks[3].name="Empty Drums","Piano","Brushes"
H.selectedItems,H.log,H.forbidden,H.polls={}, {}, 0,0
H.A,H.B,H.cursor,H.selection,H.bigFiles=4,11.6,4,{[1]=true,[3]=true,[4]=true},0
function r.GetMasterTrack() return H.master end
function r.GetParentTrack(t) return t.parent end
function r.CountSelectedTracks2(_,master)
  local n=0
  for k,v in pairs(H.selection) do if v and (k~=0 or master) then n=n+1 end end
  return n
end
function r.CountSelectedTracks(proj) return r.CountSelectedTracks2(proj,false) end
function r.GetSetTrackGroupMembership(t,k,a,b)
  assert(a==0 and b==0)
  return t.group or 0
end
r.GetSetTrackGroupMembershipHigh=r.GetSetTrackGroupMembership
function r.GetSet_LoopTimeRange2(_,set,loop,a,b,seek)
  if set or seek then H.forbidden=H.forbidden+1 end
  if loop then return 2,4 end
  return H.A,H.B
end
function r.GetCursorPositionEx() return H.cursor end
-- The displayed measure number and the zero-based API index differ.
function H.tempoMap(change,before,after)
  local split=change*4
  local time=split*60/before
  local function index(q) return q<split and q//4 or change+(q-split)//3 end
  function r.TimeMap2_timeToQN(_,t) return t<=time and t*before/60 or split+(t-time)*after/60 end
  function r.TimeMap2_QNToTime(_,q) return q<=split and q*60/before or time+(q-split)*60/after end
  function r.TimeMap_GetMeasureInfo(_,i)
    local q=i<change and i*4 or split+(i-change)*3
    local beats=i<change and 4 or 3
    return r.TimeMap2_QNToTime(nil,q),q,q+beats,beats,4,i<change and before or after
  end
  function r.TimeMap_QNToMeasures(_,qn)
    local i=index(qn)
    local _,a,b=r.TimeMap_GetMeasureInfo(nil,i)
    return i+1+(H.displayOffset or 0),a,b
  end
  function r.TimeMap2_timeToBeats(_,t)
    local q=r.TimeMap2_timeToQN(nil,t)
    local i=index(q+1e-11)
    local _,a,b=r.TimeMap_GetMeasureInfo(nil,i)
    return q+1e-11-a,i,b-a,q,4
  end
end
H.tempoMap(4,120,100)
function H.item(i,a,length)
  return {ID=id(i+1000),tr=H.tracks[2],D_POSITION=a,D_LENGTH=length}
end
function r.CountSelectedMediaItems() return #H.selectedItems end
function r.GetSelectedMediaItem(_,i) return H.selectedItems[i+1] end
function r.IsMediaItemSelected(it) return true end
function r.GetSetMediaItemInfo_String(it,k,s,set) assert(k=="GUID" and not set);return true,it.ID end
function r.GetMediaItemTrack(it) return it.tr end
function r.GetMediaItemInfo_Value(it,k) return it[k] end
function H.put(t,raw)
  local pieces,prior={},nil
  for a,b in raw:gmatch('([%d.%-]+) ([%d.%-]+) ""') do pieces[#pieces+1]={a=tonumber(a),b=tonumber(b)} end
  table.sort(pieces,function(a,b) return a.a<b.a end)
  local values,ext={},{}
  for _,v in ipairs(pieces) do
    assert(not prior or prior<v.a,"panel tried to merge ranges")
    prior=v.b
    local p=string.format('%.14f %.14f ""',v.a,v.b)
    values[#values+1]=p
    ext[#ext+1]=p.." 0.000000 1.000000"
  end
  t.raw,t.ext=table.concat(values," "),table.concat(ext,",")
end
function r.GetSetMediaTrackInfo_String(t,k,s,set)
  if k=="P_NAME" then assert(not set);return true,t.name end
  if not set then
    H.polls=H.polls+1
    if H.deny==t then return false,"" end
    if k=="P_RAZOREDITS_EXT" then return true,t.ext end
    if k=="P_RAZOREDITS" then return true,t.raw end
    return false,""
  end
  assert(k=="P_RAZOREDITS")
  H.log[#H.log+1]={track=t.IP_TRACKNUMBER,value=s}
  if H.before and H.before(t,s,#H.log) then return false,"" end
  H.put(t,s)
  if H.after and H.after(t,s,#H.log) then return false,"" end
  return true,s
end
function r.UpdateArrange() if H.refresh then H.refresh() end end
local function reject() H.forbidden=H.forbidden+1 end
for _,name in ipairs({"SetOnlyTrackSelected","SetTrackSelected","SetMediaTrackInfo_Value","SetMixerScroll",
    "Main_OnCommand","Main_OnCommandEx","SetEditCurPos","SetEditCurPos2","CreateNewMIDIItemInProj",
    "AddMediaItemToTrack","SetMediaItemSelected","OnPlayButton","OnStopButton","Undo_DoUndo2"}) do
  r[name]=reject
end
"""

POINTS = r"""
H.token,H.mode,H.serial,H.shares=string.rep("a",32),2,0,0
function reaper.MarineRead_Point(cmd)
  if cmd=="open" then return H.token end
  if cmd=="features" then return "p2" end
  local verb,token,arg=cmd:match("^(%a+) (%w+) ?(.*)$")
  if H.token~=token then return "unavailable" end
  if verb=="ping" then return "ok "..H.serial end
  if verb=="get" then return H.inbox and H.serial.." "..H.inbox or "none" end
  if verb=="share" or verb=="pair" then H.sent=arg;H.shares=H.shares+1;return "ok" end
  if verb=="close" then return "ok" end
  return "unavailable"
end
"""


class Deck:
    def __init__(self, tmp, size=(1280, 791), *, single=True, mode=0, night=False):
        mock = host.MOCK + FIXTURE + ((MCP + POINTS) if mode else "")
        mock += f"\nH.mode={mode};H.theme=" + ('"MarinePocketStage_Night.ReaperThemeZip"' if night else '""')
        with patch.object(host, "MOCK", mock):
            self.p, self.h, self.step, self.point, self.click, _, self.key, self.wheel = host.make_preview(
                tmp, size, single_page=single)
        self.run, self.w, self.fit = self.p.rt.execute, self.h.work, self.h.fit
        if size[1] <= 350 and not self.fit.focused:
            self.fit.setFocus(self.fit, True)
        self.step(dt=.8)
        self.step()
        if single:
            self.tap("TRACKS")

    def box(self, text, index=0):
        labels = list(self.w.rackText.values())
        matches = [b for b in labels if b[1] == text]
        assert index < len(matches), (text, index, [b[1] for b in labels], self.w.msg)
        b = matches[index]
        return b[2]+b[4]/2, b[3]+b[5]/2

    def tap(self, text, index=0):
        self.click(*self.box(text, index))
        self.step()

    @property
    def view(self):
        return self.w.pageStates.TRACK_FINDER.areas

    def assert_safe(self):
        assert not self.h.forbidden and not self.h.writes and not self.h.undos
        assert not self.h.addsCount and not self.h.starts and not self.h.err

    def draw(self):
        self.tap("RAZOR")
        assert not self.view.error and self.view.frame, self.view.error
        return self

    def reload(self):
        self.view.due = None
        self.w.rackNext = None
        self.step()

    def hold(self, label="+ 3 TRACKS"):
        xy = self.point(*self.box(label))
        self.step(*xy, 1)
        assert self.w.areaPress and not len(self.h.log)
        return xy


def layouts(tmp):
    for size, single, mode, night in [
        ((340, 250), True, 0, False), ((380, 720), True, 1, True),
        ((558, 250), True, 0, False), ((1280, 791), True, 2, True),
        ((1280, 791), False, 0, False),
    ]:
        d = Deck(tmp, size, single=single, mode=mode, night=night).draw()
        assert not len(d.h.log) and d.view.mode == "TIME"
        assert all(b[1] != "4 BARS" for b in d.w.rackText.values())
        viewport = d.fit.parts[len(d.fit.parts)]
        for b in d.w.rackText.values():
            if not d.fit.sideTabs or b[3] < d.fit.sideTabs[2]:
                assert 0 <= b[2] < b[2]+b[4] <= viewport[3], (size, b[1])
                assert 260 <= b[3] < b[3]+b[5] <= 260+viewport[4], (size, b[1])
        d.tap("+ 3 TRACKS")
        assert [j.track for j in d.h.log.values()] == [1, 3, 4], d.w.msg
        assert d.h.tracks[1].raw == '4.00000000000000 11.60000000000000 ""'
        assert not d.h.tracks[2].raw and d.h.sel == 1 and set(d.h.selection) == {1, 3, 4}
        d.tap("EXISTS")
        assert len(d.h.log) == 3
        d.tap("UNDO")
        assert all(not t.raw for t in d.h.tracks.values()) and len(d.h.log) == 6, d.w.msg
        d.tap("< TRACKS")
        assert not d.view
        old = d.h.polls
        for _ in range(5):
            d.step(dt=.4)
        assert d.h.polls == old
        d.assert_safe()
        print("OK", size, "single" if single else "columns", "mode", mode, "night", night)


def sample_preview(tmp):
    d = Deck(tmp, single=False)
    d.run('H.work:showSamples(true);H.work:startSamplePreview({path="C:/Lib/Kick.wav",name="Kick.wav"},0)')
    d.step()
    assert d.h.listening and d.h.starts == 1
    d.tap("RAZOR")
    assert not d.w.finderOpen and d.w.fileOpen and d.w.msg == "STOP SAMPLE FIRST"
    assert d.h.listening == "C:/Lib/Kick.wav" and d.h.starts == 1
    d.run("H.work:stopSample()")
    d.step()
    d.draw()
    assert not d.h.listening and not len(d.h.log) and not d.h.forbidden and not d.h.err
    print("OK columns preserve an active sample preview")


def sources(tmp):
    d = Deck(tmp, (380, 720))
    d.run("""
        H.A,H.B,H.selection=0,0,{[2]=true}
        H.selectedItems={H.item(1,8,1.5),H.item(2,1,1.5),H.item(3,2,1),H.item(4,1,1.5)}
        H.put(H.tracks[1],'4 5 ""')
    """)
    d.draw()
    assert d.view.mode == "ITEMS"
    d.tap("2 RANGES")
    assert "1 – 3 s" in d.h.menu and "8 – 9.5 s" in d.h.menu, d.h.menu
    d.tap("+ ADD")
    assert [op.track for op in d.h.log.values()] == [1]
    assert d.h.tracks[1].raw == ('1.00000000000000 3.00000000000000 "" 4.00000000000000 5.00000000000000 "" '
                                 '8.00000000000000 9.50000000000000 ""')
    assert not d.h.tracks[2].raw and set(d.h.selection) == {2}
    d.tap("UNDO")
    assert d.h.tracks[1].raw == '4.00000000000000 5.00000000000000 ""'
    d.tap("CURSOR")
    d.tap("+ ADD")  # Track 1 overlaps. Track 2 is first available.
    assert d.h.tracks[2].raw == '4.00000000000000 11.60000000000000 ""', d.w.msg
    d.tap("UNDO")
    d.h.cursor = 5  # halfway through 4/4 -> halfway through the target 3/4
    d.h.choice = 3
    d.tap("4 BARS")
    d.tap("+ ADD")
    assert d.h.tracks[2].raw == '5.00000000000000 12.50000000000000 ""'
    d.tap("UNDO")
    d.h.choice, d.h.text = 7, "3"
    d.tap("4 BARS")
    assert d.view.bars == 3
    d.tap("TIME")
    assert d.view.frame.notice == "SELECT TIME ON RULER"
    d.h.A,d.h.B = 6, 7
    d.reload()
    d.tap("+ ADD")
    d.h.A,d.h.B = 8, 9
    d.reload()
    d.tap("+ ADD", 1)
    assert d.h.tracks[1].raw.endswith('6.00000000000000 7.00000000000000 ""')
    assert d.h.tracks[2].raw == '8.00000000000000 9.00000000000000 ""'
    d.tap("UNDO")
    assert d.h.tracks[1].raw.endswith('6.00000000000000 7.00000000000000 ""') and not d.h.tracks[2].raw
    d.assert_safe()
    print("OK exact item union, cursor across meter and tempo, disjoint tracks, last batch only")


def cursor_measures(tmp):
    # Pocket01 and Edges03, REAPER 7.86: QN 8 changes 123 BPM 4/4 to 105 BPM 3/4.
    d = Deck(tmp)
    d.run("""
        H.tempoMap(2,123,105)
        H.A,H.B,H.cursor=0,0,1.125
        local r=reaper
        assert(r.TimeMap_QNToMeasures(0,2.30625)==1)
        assert(select(2,r.TimeMap2_timeToBeats(0,H.cursor))==0)
    """)
    d.draw()
    assert d.view.mode == "CURSOR" and d.view.bars == 4

    def check_span(start, end):
        d.h.cursor = start
        d.reload()
        d.tap("+ ADD")
        a,b,_ = d.h.tracks[1].raw.split()
        assert float(a) == round(start,14)
        q = d.run(f"return reaper.TimeMap2_timeToQN(0,{b})")
        assert abs(q-end) < 1e-10, (start,q,end)
        d.tap("UNDO")
        assert not d.h.tracks[1].raw

    check_span(1.125, 15.7296875)  # The displayed measure number used to produce QN 18.7296875.
    d.h.displayOffset = 23
    check_span(1.125, 15.7296875)
    check_span(4*60/123, 17)
    check_span(8*60/123, 20)
    check_span((8-2e-12)*60/123, 20)
    # Conversion rounded to the previous measure just as QN reached 8.
    d.run("""
        local beats=reaper.TimeMap2_timeToBeats
        function reaper.TimeMap2_timeToBeats(proj,t)
          if t==H.cursor then return 4-1e-12,1,4,8,4 end
          return beats(proj,t)
        end
    """)
    check_span(8*60/123, 20)
    d.h.choice = 1
    d.tap("4 BARS")
    check_span(8*60/123, 11)
    d.h.cursor = 1.125  # Still reporting index 1, now far from the boundary.
    d.reload()
    assert d.view.frame.notice == "CHECK TEMPO MAP"
    assert not d.view.shown["selected"] and not d.view.shown[1]
    d.assert_safe()
    print("OK native zero-based cursor measures, display offset and tempo-map boundaries")


def conflicts(tmp):
    d = Deck(tmp).draw()
    cases = {
        "FOLDER": "t.I_FOLDERDEPTH=1",
        "LANES": "t.I_FREEMODE=2;t.I_NUMFIXEDLANES=2",
        "FREE": "t.I_FREEMODE=1",
        "LAYER": """t.raw='0 2 ""';t.ext='0 2 "" 0.2 1'""",
        "ENV": """t.raw='0 2 "" 2 3 "'..t.ID..'"';t.ext='0 2 "" 0 1,2 3 "'..t.ID..'" 0 1'""",
        "GROUP": "t.group=4",
        "MASTER": "H.selection[0]=true",
        "CLASH": """H.put(t,'1 4 ""')""",
    }
    for label, setup in cases.items():
        d.run("local t=H.tracks[3];" + setup)
        d.reload()
        raw = d.h.tracks[3].raw
        d.tap(label)
        assert not len(d.h.log) and d.h.tracks[3].raw == raw
        d.run("""
          local t=H.tracks[3]
          t.I_FOLDERDEPTH,t.I_FREEMODE,t.group,H.selection[0]=0,0,0,nil
          H.put(t,"")
        """)
    d.run("""H.put(H.master,'0 3 ""');H.put(H.tracks[3],'4 11.6 ""')""")
    d.reload()
    d.tap("+ 3 TRACKS")
    assert [j.track for j in d.h.log.values()] == [1, 4]
    d.tap("UNDO")
    assert d.h.tracks[3].raw and d.h.master.raw and not d.h.tracks[1].raw
    d.tap("+ 3 TRACKS")
    d.run("""H.put(H.tracks[4],'1 2 ""')""")
    d.tap("UNDO")
    assert d.h.tracks[1].raw and d.h.tracks[4].raw == '1.00000000000000 2.00000000000000 ""'
    d.assert_safe()
    print("OK folder, lanes, layer, envelope, group, master, abutting, exact duplicate, stale undo")


def unavailable(tmp):
    d = Deck(tmp).draw()
    d.h.deny = d.h.tracks[3]
    d.reload()
    assert d.view.error and not d.view.frame
    d.tap("AREAS ?")
    assert d.view.error
    d.tap("< DRAW")
    d.h.deny = None
    for setup in (
        """t.raw='0 1 ""'; t.ext='0 2 "" 0 1'""",
        """t.raw='0 1 ""'; t.ext='0 1 "" 0 1,bad'""",
        """t.raw='0 1 "" 1 2 ""'; t.ext='0 1 "" 0 1,1 2 "" 0 1'""",
        """t.raw='0 1.1234567890123456 ""'; t.ext='0 1.1234567890123456 "" 0 1'""",
    ):
        d.run("local t=H.tracks[3];" + setup)
        d.reload()
        assert d.view.error or d.view.frame.blocked
    d.run("""H.put(H.tracks[3],"");H.selection={};H.ps=1""")
    d.reload()
    d.tap("NO TRACKS")
    assert not len(d.h.log)
    d.tap("+ ADD")
    assert len(d.h.log)==1 and d.h.ps==1 and d.h.cursor==4 and d.h.A==4 and d.h.B==11.6
    d.tap("UNDO")
    assert not d.h.tracks[1].raw
    d.assert_safe()
    print("OK malformed projections, unsafe roundtrip, empty selection and unchanged playback")


def gestures(tmp):
    d = Deck(tmp).draw()
    for cancel in ("drag", "blur", "escape", "wheel", "chord", "record", "range", "selection", "same_slot", "box"):
        x, y = d.hold()
        if cancel == "drag":
            d.step(x+12, y, 1)
        elif cancel == "blur":
            d.h.flags = 1
            d.step(x, y, 1)
            d.h.flags = 7
        elif cancel == "escape":
            d.step(x, y, 1, 27)
        elif cancel == "wheel":
            d.p.rt.globals().gfx.mouse_wheel = 120
        elif cancel == "chord":
            d.step(x, y, 3)
        elif cancel == "record":
            d.h.ps = 4
        elif cancel == "range":
            d.h.A = 3
        elif cancel == "selection":
            d.run("H.selection[3]=nil; H.selection[7]=true")
        elif cancel == "same_slot":
            d.run("local t=H.tracks[3];local u={};for k,v in pairs(t) do u[k]=v end;H.tracks[3]=u")
        elif cancel == "box":
            d.run("""H.put(H.tracks[23],'0 2 ""')""")
        d.step(x,y)
        assert not len(d.h.log) and not d.w.areaPress, (cancel, d.w.msg)
        d.run("H.ps,H.A,H.selection[3],H.selection[7]=0,4,true,nil")
        d.reload()
    for cap in (2, 9, 17, 64):
        d.click(*d.box("+ 3 TRACKS"), cap)
        assert not len(d.h.log)
    d.run("H.selectedItems={H.item(1,1,2)}")
    d.tap("ITEMS")
    x, y = d.hold("+ ADD")
    d.run("H.selectedItems={H.item(2,1,2)}")
    d.step(x,y)
    assert not len(d.h.log)
    x, y = d.hold()
    d.h.project = "B"
    d.step(x,y)
    assert not len(d.h.log)
    d.assert_safe()
    print("OK unmodified click, drag, blur, wheel, escape, change before release and project isolation")


def failures(tmp):
    d = Deck(tmp).draw()
    for fault in (
        "H.before=function(t,s,n) return n==2 end",
        "H.after=function(t,s,n) return n==2 end",
        "H.after=function(t,s,n) if n==2 then error('written') end end",
        "H.after=function(t,s,n) if n==2 then H.B=12 end end",
        "H.after=function(t,s,n) if n==1 then H.selection[3]=nil end end",
        "H.refresh=function() H.refresh=nil;error('paint') end",
    ):
        d.run("H.log={};"+fault)
        d.tap("+ 3 TRACKS")
        assert d.w.msg=="FAILED / RESTORED", (fault,d.w.msg)
        assert all(not t.raw for t in d.h.tracks.values()), fault
        d.run("H.B,H.before,H.after,H.selection[3]=11.6,nil,nil,true")
        d.reload()
    d.run("""H.log={};H.after=function(t,s,n)
      if n==2 then H.put(H.tracks[1],'20 21 ""');return true end end""")
    d.tap("+ 3 TRACKS")
    assert d.w.msg=="CHECK RAZOR / PARTIAL"
    assert d.h.tracks[1].raw == '20.00000000000000 21.00000000000000 ""' and not d.h.tracks[3].raw
    d.run("""H.log={};H.after=nil;H.refresh=function()
      H.refresh=nil;H.put(H.tracks[15],'22 23 ""') end""")
    d.reload()
    d.tap("+ 3 TRACKS")
    assert d.w.msg=="CHECK RAZOR / PARTIAL"
    assert d.h.tracks[15].raw and not d.h.tracks[3].raw and not d.h.tracks[4].raw
    d.reload()
    d.tap("+ 3 TRACKS")
    before=[t.raw for t in d.h.tracks.values()]
    d.run("H.log={};H.before=function(t,s,n) return n==2 end")
    d.tap("UNDO")
    assert d.w.msg=="FAILED / RESTORED" and before==[t.raw for t in d.h.tracks.values()]
    d.run("H.before=nil")
    d.tap("UNDO")
    assert not d.h.tracks[3].raw and not d.h.tracks[4].raw
    d.run("H.log={};H.after=function(t,s,n) if n==2 then H.deny=t end end")
    d.tap("+ 3 TRACKS")
    assert d.w.msg=="CHECK RAZOR / PARTIAL" and d.h.tracks[3].raw and d.view.error
    d.run("H.deny=nil;H.put(H.tracks[3],'')")
    d.reload()
    d.run("H.log={};H.after=function(t,s,n) if n==1 then H.ps=4 end end")
    d.tap("+ 3 TRACKS")
    assert len(d.h.log)==1 and d.h.ps==4 and d.w.msg=="CHECK RAZOR / PARTIAL"
    d.assert_safe()
    print("OK refused write, throw after effect, takeover, neighbour, refresh, reverse compensation, recording")


def points(tmp):
    d=Deck(tmp,mode=2)
    h,w=d.h,d.w
    d.run("""H.put(H.tracks[1],'0 1 "" 1.5 3 ""');H.put(H.tracks[3],'8 10 ""')""")
    d.draw()
    d.tap("AREAS 3")

    def send(i):
        b=[b for b in w.point.shown.values() if b.kind=="area"][i]
        d.click(b.x+30,b.y+10,64)
        return h.sent

    first,second=send(0),send(1)
    assert first.startswith("p1 area 12345678ABCDEFABCDEF000000000001 r ") and first!=second
    for malformed in (first+" ", first.replace(" r ", " x "), first[:-1], first+" extra"):
        row, reason=w.readModel.point(w.proj, malformed)
        assert not row and reason=="stale"
    h.inbox,h.serial=second+" with "+first,1
    d.step(dt=.8)
    h.choice=1
    d.click(563+d.fit.extra,13,2)
    d.step()
    assert "剃刀框" in h.menu and w.point.view.area.a==1.5 and w.point.view.other.area.a==0
    assert d.run("local w=H.work;return w.readModel.observePoint(w.proj,H.sent)")==(None,"unsupported")
    h.choice=4
    d.click(563+d.fit.extra,13,2)
    d.step()
    assert w.point.view.isRef and w.point.view.area.b==1
    d.run("""H.put(H.tracks[3],'9 10 ""')""")
    d.step(dt=.9)
    assert not w.point.view and w.msg=="POINT EXPIRED"
    d.tap("TIME X TRACKS")
    h.inbox,h.serial=send(0),2
    assert " s " in h.inbox
    h.choice=1
    d.step(dt=.8)
    d.click(563+d.fit.extra,13,2)
    d.step()
    assert w.point.view.area.b==11.6 and "选轨 × 时间选区" in h.menu
    h.B=10
    d.step(dt=.9)
    assert not w.point.view
    d.h.A,d.h.B=0,1
    d.reload()
    d.run("""
      local r=H.work.readModel
      local function resolve(mode)
        local row=r.readAreas(H.project,mode).rows[1]
        return assert(r.point(H.project,{kind="area",mode=mode,ids={row.guid},areaStamp=row.stamp}))
      end
      assert(r.samePoint(resolve("r"),resolve("s")))
    """)
    assert not len(h.log) and not h.version
    d.assert_safe()
    print("OK current geometry, two different intervals on one track, time × selection, no demo or writes")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        layouts(Path(folder))
        sample_preview(folder)
        cursor_measures(folder)
        sources(folder)
        conflicts(folder)
        unavailable(folder)
        gestures(folder)
        failures(folder)
        points(folder)
