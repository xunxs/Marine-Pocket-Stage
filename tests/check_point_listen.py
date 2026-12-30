"""Drive actual assembled deck controls against a p2 host, without REAPER."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_point_deck import ENTRY, FIXTURE, HOST, MCP, RACK, TREE, build_panel, gfx


LISTEN = r"""
local old,show=r.MarineRead_Point,gfx.showmenu
H.mode,H.feature,H.taps,H.reads,H.pairs,H.popups,H.features=2,"p2",0,0,0,0,0
H.times,H.dropped,H.nextID,H.us={},0,9007199254740992,-1234567
local function append()
  H.nextID=H.nextID+1
  if #H.times==16 then table.remove(H.times,1);H.dropped=H.dropped+1 end
  local t=tostring(H.nextID).." "..H.us
  H.times[#H.times+1]=t.." "..H.version.." 1000000 0 37"
  return "ok "..t.." "..#H.times.." "..H.dropped
end
function r.MarineRead_Point(command)
  if command=="features" then H.features=H.features+1;return H.feature end
  local verb,token,arg=command:match("^(%a+) (%w+) ?(.*)$")
  if command=="open" then H.times,H.dropped={},0;return old(command) end
  if token~=H.token then return "stale" end
  if verb=="pair" then
    H.sent,H.pairs=arg,H.pairs+1
  elseif verb=="tap" then
    H.taps=H.taps+1
    if arg~="" then return "unavailable" end
    return H.tapFailure or H.ps&4~=0 and "recording" or H.ps~=1 and "stopped" or append()
  elseif verb=="list" then
    H.reads=H.reads+1
    return H.bad or "m1 "..H.dropped..(#H.times>0 and " "..table.concat(H.times," ") or "")
  elseif verb=="pop" or verb=="wipe" then
    H.used=arg
    if not H.times[1] or H.times[#H.times]:match("^%d+")~=arg then return "changed" end
    if verb=="pop" then table.remove(H.times) else H.times={} end
    if not H.times[1] then H.dropped=0 end
  else return old(command) end
  return "ok"
end
function gfx.showmenu(s)
  H.popups=H.popups+1
  if H.during=="append" then append()
  elseif H.during=="remap" then H.newSend=900
  elseif H.during=="edit" then H.paramName="Reassigned"
  elseif H.during=="swap" then H.work.point.sent=H.replacement end
  H.during=nil
  if H.pick then
    local i=0
    H.choice=nil
    for line in s:gmatch("[^|]+") do
      i=i+1
      if line:sub(1,1)~="#" and line:find(H.pick,1,true) then H.choice=i;break end
    end
    assert(H.choice,"missing "..H.pick.." in "..s)
  end
  return show(s)
end
"""


def exercise(root, out=None):
    entry = "last_draw = reaper.time_precise()\nloop()"
    code = build_panel.assemble().replace(entry, "do\n"+ENTRY+"\nend\n"+entry)
    script = root / build_panel.SCRIPT
    script.write_text(code, encoding="utf8")

    def start(size, mode=2):
        host = gfx.MOCK_LUA+HOST+RACK+TREE+MCP+FIXTURE+LISTEN+f"\nH.mode={mode}"
        with patch.object(gfx, "MOCK_LUA", host):
            panel = gfx.PanelPreview(str(script), scale=1, dock_size=size, auto_dock=False)
        panel.H.root = str(root)
        return panel, panel.H, panel.H.work, panel.H.fit

    def step(x=-5, y=-5, cap=0, dt=.09):
        p.set_state(mx=x, my=y, cap=cap)
        p.step(dt)
        assert not h.err, h.err

    def xy(x, y):
        pos = fit.point(fit, x, y)
        assert pos != (0, 0)
        return pos

    def click(pos, cap=1):
        step(*pos, cap)
        step(*pos)

    def page(text):
        item = next(a for a in w.rackText.values() if a[1] == text)
        click(xy(item[2]+item[4]/2, item[3]+item[5]/2))
        step()

    def find(kind, match=lambda b: True):
        b = next(b for b in w.point.shown.values() if b.kind == kind and match(b))
        return xy(b.x+b.w/2, b.y+b.h/2)

    def menu(label=None, during=None):
        h.pick, h.during = label, during
        click(xy(563+fit.extra, 13), 2)
        h.pick, h.choice = None, 0
        return h.menu

    def snap(filename):
        if out:
            p.snap(str(out / (filename+".png")))

    def safe():
        assert not (h.action or h.seek or h.selectionChanged or h.editor or h.envelope or h.bypassed)
        assert h.sel == 1 and w.lock == h.guid(1) and h.writes == h.edits == h.undos == 0

    p, h, w, fit = start((1580, 880))
    step(dt=1)
    assert w.readModel.samePoint and w.readModel.pointParts, "Missing shared point identity helpers"
    assert len([b for b in w.point.shown.values() if b.kind == "moment"]) == 2, "Wire the MCP and clock hit areas"
    p.rt.execute("""
      local point=H.work.point
      local original=point.tip
      function point:tip(now)
        H.mcpHover=original(self,now)
        return H.mcpHover
      end
    """)
    key, clock = xy(563+fit.extra, 13), xy(331, 61)
    for state, message in ((0, "START PLAYBACK"), (2, "START PLAYBACK"), (5, "REC /")):
        h.ps = state
        click(key, 17)
        assert w.msg.startswith(message) and not len(h.times)
    h.ps = 1
    h.version += 1
    step(*key, 17)
    assert len(h.times) == 1 and "-00:01.234" in w.msg and not h.popups
    assert h.mcpHover == w.msg, "MCP hover must show the immediate time receipt"
    snap("01-mcp-night")
    h.us = 61000999
    step(*key, 1)
    step(*clock, 3)
    step(*clock, 64)
    step()
    assert h.taps == 4 and not h.popups
    click(clock, 64)
    assert "01:01.000" in w.msg
    click(xy(387, 90), 64)  # bar counter
    click(xy(200, 10), 17)
    step(*clock, 1)
    step(*key, 17)
    step()
    assert h.taps == 5 and not h.reads and not h.popups
    click(key)
    assert "完全授权" in h.menu and not h.action and h.popups == 1
    assert "时间数字" in menu() and "-00:01.234" in h.menu and "01:01.000" in h.menu
    menu("删除上一个", "append")
    assert len(h.times) == 3 and h.used == "9007199254740994" and w.msg == "TIMES CHANGED"
    menu("清空全部瞬间", "append")
    assert len(h.times) == 4 and w.msg == "TIMES CHANGED"
    menu("删除上一个")
    assert len(h.times) == 3
    for i in range(14):
        h.us = (i+2)*1000000
        click(clock, 64)
    assert "16/16" in menu() and "已自动移除 1 条" in h.menu and "00:15.000" in h.menu
    for raw in ("m1 0 1 2", "m1 0 1 2 3 4 0 6 1 3 4 5 0 7", "m1 0 1 2 3 4 0 6|bad"):
        h.bad = raw
        assert "删除上一个" not in menu() and "清空全部瞬间" not in h.menu
    h.bad = None
    safe()
    print("Clock and MCP down-edge, stop, pause, record, hold, signed times, overflow, guarded removal OK")

    first = find("fx", lambda b: b.idx == 0)
    click(first, 17)
    fx = h.sent
    assert fx.startswith("p1 fx ") and h.shares == 1
    menu("设为参考")
    assert h.sent == fx and h.shares == 1 and w.point.armed
    menu("取消参考")
    assert h.sent == fx and not w.point.armed
    menu("设为参考")
    click(first, 64)
    assert not h.pairs and h.sent == fx and "SAME" in w.msg
    h.touch = "EQ"
    step(dt=.25)
    click(find("param"), 17)
    param = h.sent.split(" with ")[0]
    assert param.startswith("p1 param ") and h.sent == param+" with "+fx
    assert h.pairs == h.shares == 1 and "我的目标" in menu() and "我的参考" in h.menu
    latest = h.nextID
    for failure in ("changed", "unavailable", "ok 9 123 17 0"):
        h.tapFailure = failure
        click(key, 64)
        assert h.sent == param+" with "+fx and h.nextID == latest
        assert w.msg in ("TIME CHANGED / RETRY", "TIME UNAVAILABLE")
    h.tapFailure = None
    menu("只保留目标", "edit")
    assert h.sent == param+" with "+fx and h.shares == 1
    h.paramName = None
    menu("只保留目标")
    assert h.sent == param and h.shares == 2
    h.touch = None
    page("ROUTING")
    click(find("send", lambda b: b.cat == -1), 64)
    route = h.sent
    menu("设为参考", "remap")
    assert not w.point.armed and h.sent == route
    h.newSend = None
    step()
    menu("设为参考")
    w.page = "MARK"
    step()
    h.newSend = 900
    click(find("marker"), 17)
    assert h.sent == route and h.pairs == 1 and w.point.armed
    h.newSend = None
    click(find("marker"), 17)
    mark = h.sent.split(" with ")[0]
    assert h.sent == mark+" with "+route
    w.pageStates.MARK.view = "region"
    step()
    click(find("region"), 64)
    region = h.sent.split(" with ")[0]
    assert h.sent == region+" with "+route and h.pairs == 3
    h.replacement = fx
    menu("只保留目标", "swap")
    assert w.point.sent == fx and h.sent == region+" with "+route and h.shares == 3
    w.point.sent = h.sent
    print("Single, arm, cancel, atomic pair, duplicate, changed reference, replace, stale popup, restore OK")

    h.serial, h.inbox = 1, mark+" with "+region
    step(dt=.8)
    assert not w.point.view and w.pageStates.MARK.view == "region"
    assert "对方的目标" in menu("标出对方的目标") and "对方的参考" in h.menu
    assert w.point.view.payload == mark and w.pageStates.MARK.view == "mark"
    if out:
        (out / "menu.txt").write_text(h.menu.replace("|", "\n")+"\n", encoding="utf8")
    snap("02-target-night")
    menu("标出对方的参考")
    assert w.point.view.payload == region and w.pageStates.MARK.view == "region"
    h.version += 1
    step(dt=.8)
    assert w.point.view.payload == region and w.point.hint.startswith("REF")
    h.swap = fx
    menu("标出对方的参考")
    assert not w.point.view and h.inbox == fx
    p.rt.execute("""
      local model=H.work.readModel
      local point=model.point
      H.fullFX=0
      function model.point(proj,input)
        if type(input)=="string" and input:match("^p1 param ") then H.fullFX=H.fullFX+1 end
        return point(proj,input)
      end
    """)
    h.selected[1] = 1
    before = h.version
    for i, (other, field, change) in enumerate(((param, "paramName", "Moved"), (route, "newSend", 40),
                                               (region+" u", "selected", 1)), 3):
        h.serial, h.inbox = i, mark+" with "+other
        menu("标出对方的目标")
        assert w.point.view.payload == mark
        reads = h.fullFX
        step(dt=.8)
        assert h.fullFX == reads and w.point.view.payload == mark
        if field == "selected":
            h.selected[2] = change
        else:
            h[field] = change
        step(dt=.8)
        assert h.version == before and not w.point.view and not w.point.hint
        assert "对方指的位置已失效" in menu() and "标出对方" not in h.menu
        if field == "selected":
            h.selected[2] = 0
        else:
            h[field] = None
    h.serial, h.inbox = 6, route+" with "+param
    menu("标出对方的参考", "remap")
    assert not w.point.view
    h.newSend = None
    menu("撤回我的指认")
    assert not h.sent and not w.point.armed and h.inbox and len(h.times) == 16
    print("Incoming explicit target/reference, recheck on either half, replacement and independent recall OK")

    page("TRACKS")
    click(find("track", lambda b: b.guid == h.guid(2)), 17)
    track = h.sent
    menu("设为参考")
    page("LIVE")
    page("HOLD")
    click(find("tracks"), 64)
    group = "p1 tracks "+h.guid(2)+" "+h.guid(24)
    assert h.sent == group+" with "+track and w.pageStates.TRACK_FINDER.hold
    menu("清空全部瞬间")
    assert h.sent and h.inbox and not len(h.times)
    for i, pair in enumerate((track+" with p1 tracks "+h.guid(2), region+" with "+region+" s",
                              group+" with p1 tracks "+h.guid(24)+" "+h.guid(2),
                              mark+" with p1 track bad", fx+" with "+route+" with "+track), 7):
        h.serial, h.inbox = i, pair
        assert "已失效" in menu() and "标出对方" not in h.menu
    h.serial, h.inbox = 12, param+" with "+track
    h.theme = "MarinePocketStage.ReaperThemeZip"
    p.resize(340, 760)
    step(dt=1.5)
    step()
    menu("标出对方的参考")
    assert w.point.view.payload == track and "同名|" not in h.menu and "轨道 02" in h.menu
    snap("03-reference-day")
    menu("忽略这条")
    assert not h.inbox and h.sent == group+" with "+track
    safe()
    print("HOLD, single-member aliases, reordered groups, qualifier aliases, malformed pairs, day portrait OK")

    # A modifier or another mouse button lifting must never manufacture
    # a point. Try over the original control and after moving elsewhere.
    key, clock = xy(563+fit.extra, 13), xy(331, 61)
    other = find("track", lambda b: b.guid == h.guid(24))

    def receipts():
        return h.taps, h.shares, h.pairs, h.sent, h.popups

    before = receipts()
    for chord, held in ((72, 64), (68, 64), (80, 64), (96, 64), (124, 64),
                        (65, 64), (66, 64), (67, 64), (83, 17), (25, 17), (21, 17), (49, 17)):
        step(*key, chord)
        step(*key, held)
        step(*other, held)
        step()
        assert receipts() == before, (chord, held, receipts())
    for chord in (1, 2, 3, 72):
        step(-5, -5, chord, dt=.001)
        step(*clock, 64)
        step(*other, 64)
        step()
        assert receipts() == before, (chord, receipts())
    for chord in (64, 17):
        h.flags = 5
        step(*clock, chord)
        step()  # An unfocused window can report a spurious release.
        h.flags = 7
        step(*other, chord)
        step(*key, 1)
        step()
        assert receipts() == before
    step(*clock, 64, dt=.001)
    assert h.taps == before[0]+1
    h.flags = 5
    step()
    h.flags = 7
    step(*key, 64)
    step(*other, 64)
    step(dt=.001)
    step(*key, 16)
    step(*key, 17, dt=.001)
    assert h.taps == before[0]+2 and receipts()[1:] == before[1:]
    step(dt=.001)
    safe()
    print("Physical press edges, chords, inactive window, re-entry and sub-frame releases OK")

    taps = h.taps
    p.resize(350, 760)
    click(xy(331, 61), 64)
    assert h.taps == taps  # the painted layout changed under the press
    for size in ((340, 760), (880, 112), (1190, 620)):
        p.resize(*size)
        step(dt=.8)
        step()
        old = h.taps
        click(xy(563+fit.extra, 13), 64)
        click(xy(331, 61), 17)
        assert h.taps == old+2 and h.sent == group+" with "+track, (size, w.msg)
        safe()
    fit.setFocus(fit, True)
    step(dt=.8)
    step()
    assert fit.focused
    old = h.taps
    click(xy(140, 13), 17)
    assert h.taps == old+1 and not h.action
    assert menu().count("00:15.000") == len(h.times)+1  # repeats are separate cues plus "remove last" time
    snap("04-folded-day")
    assert h.features == 1
    h.feature, h.project = "p1", "B"
    step(dt=1)
    assert not w.point.armed and not w.point.sent and not w.point.view
    reads, taps = h.reads, h.taps
    click(xy(140, 13), 64)
    assert "播放瞬间" not in menu() and h.reads == reads and h.taps == taps
    assert h.features == 2
    p, h, w, fit = start(None, mode=4)
    h.ps = 1
    step(dt=1)
    click(xy(369, 86), 64)
    click(xy(245, 13), 17)
    assert h.taps == 2 and not h.popups and not h.action and h.mode == 4
    print("Narrow, nano, wide, folded and full clocks, project reset and p1 fallback OK")

    # Native edits can leave the revision unchanged. In particular, deleting
    # the hidden reference can renumber the displayed track at the same time.
    p, h, w, fit = start((1190, 620))
    step(dt=1)
    version = h.version
    h.tracks[1].name = h.tracks[2].name = "Guide"
    h.serial, h.inbox = 1, track+" with p1 track "+h.guid(1)
    menu("标出对方的目标")
    assert w.point.hint == "TARGET / TR 02"
    p.rt.execute("""
      local old=table.remove(H.tracks,1)
      old.ID=nil
      for i,t in ipairs(H.tracks) do t.IP_TRACKNUMBER=i end
    """)
    step(dt=.85)
    assert h.version == version and not w.point.view and not w.point.hint, (h.version, w.point.hint)
    assert not w.point.seek and not w.point.root and w.msg == "POINT EXPIRED"
    print("Removed hidden same-name reference without a revision, target outline and hint expired OK")

    p, h, w, fit = start((1190, 620))
    step(dt=1)
    version = h.version
    p.rt.execute("""
      local deck,r=H.work.point,reaper
      local begin=deck.begin
      function deck:begin(now)
        H.probe={GetTrack=0,TrackFX_GetCount=0,TrackFX_GetFXGUID=0}
        H.checking=true
        begin(self,now)
        H.checking=nil
      end
      for _,name in ipairs({"GetTrack","TrackFX_GetCount","TrackFX_GetFXGUID"}) do
        local fn=r[name]
        r[name]=function(...)
          if H.checking then H.probe[name]=H.probe[name]+1 end
          return fn(...)
        end
      end
    """)
    h.serial, h.inbox = 1, track+" with "+route
    menu("标出对方的目标")
    h.newSend = 1000  # matching peers and channels cannot replace the original envelope IDs
    step(dt=.85)
    assert not w.point.view
    h.newSend = None
    step(dt=.85)
    assert not w.point.view
    h.serial, h.inbox = 2, track
    menu("标出对方指的位置")
    p.rt.execute("""
      H.tracks[2],H.tracks[3]=H.tracks[3],H.tracks[2]
      H.tracks[2].IP_TRACKNUMBER,H.tracks[3].IP_TRACKNUMBER=2,3
    """)
    step(dt=.85)
    assert w.point.view.payload == track and w.point.hint == w.msg == "TR 03"
    h.serial, h.inbox = 3, param+" with "+group
    menu("标出对方的目标")
    step(dt=.85)
    assert w.point.view.payload == param
    assert h.probe.GetTrack == 3 and h.probe.TrackFX_GetCount == 0 and h.probe.TrackFX_GetFXGUID == 5
    step()
    assert h.probe.GetTrack == h.probe.TrackFX_GetCount == h.probe.TrackFX_GetFXGUID == 0
    h.tracks[24].ID = h.guid(900)  # reused pointer of a non-leading HOLD member
    step(dt=.85)
    assert not w.point.view
    h.serial, h.inbox = 4, track+" with "+param
    menu("标出对方的目标")
    h.fxid.Sub = h.guid(901)  # same parameter and slot, different ancestor
    step(dt=.85)
    assert not w.point.view
    h.serial, h.inbox = 5, track+" with "+fx
    menu("标出对方的参考")
    p.rt.execute("local v=H.version; reaper.TrackFX_CopyToTrack(nil,0,nil,2,true); H.version=v")
    step(dt=.85)
    assert w.point.view.payload == fx and w.point.hint == w.msg == "REF / TR 01 / FX 3"
    menu("标出对方的目标")
    p.rt.execute("local v=H.version; reaper.TrackFX_Delete(nil,2); H.version=v")
    step(dt=.85)
    assert not w.point.view
    h.serial, h.inbox = 6, track
    menu("标出对方指的位置")
    h.tracks[3].ID = h.guid(902)
    step(dt=.85)
    assert not w.point.view and h.version == version
    safe()
    print("No revision: track and FX moves, deleted FX, replaced ancestor, group member and single, bounded probes OK")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        exercise(Path(tmp))
