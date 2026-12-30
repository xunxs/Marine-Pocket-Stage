"""Drive the assembled panel's point gestures, including release and popup races."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_mcp_deck import MOCK as MCP
from check_rack_focus import HOST, RACK, TREE, build_panel, gfx

FIXTURE = r"""
local r=reaper
function H.guid(i) return string.format("%032x",i) end
for i,t in ipairs(H.tracks) do t.ID=H.guid(i) end
H.tracks[2].name="同名|<!& #"
H.tracks[24].name=H.tracks[2].name
H.ext.A.lock=H.tracks[1].ID
local ids,config=r.TrackFX_GetFXGUID,r.TrackFX_GetNamedConfigParm
local guids={}
for i,id in ipairs({"First","Root","Last","Main","Pre","Sub","Post","Low","EQ","Drive","Wet","Verb"}) do
  guids[id]=H.guid(i+100)
end
H.fxid=guids
function r.TrackFX_GetFXGUID(t,i) return guids[ids(t,i)] end
function r.TrackFX_GetNamedConfigParm(t,i,k)
  if k=="fx_ident" then return true,"fixture" end
  return config(t,i,k)
end
function r.TrackFX_GetFXName(t,i) return true,H.node(ids(t,i)).alias or "ReaEQ" end
function r.TrackFX_GetParamName() return true,H.paramName or "Wet" end
function r.GetTouchedOrFocusedFX()
  if H.touch then return true,0,-1,-1,H.node(H.touch).idx,0 end
  return false
end
function r.Track_GetPeakInfo(t) return (t==H.tracks[2] or t==H.tracks[24]) and .5 or 0 end
function r.GetTrackNumSends(t,c)
  if H.duplicate and (t==H.tracks[1] and c==-1 or t==H.tracks[3] and c==0) then return 2 end
  return (t==H.tracks[1] and (c==0 or c==-1) or t==H.tracks[2] and c==-1 or t==H.tracks[3] and c==0) and 1 or 0
end
function r.GetTrackSendInfo_Value(t,c,i,k)
  assert(i<r.GetTrackNumSends(t,c))
  local j=c==0 and t.IP_TRACKNUMBER or t==H.tracks[1] and 3 or 1
  return ({P_SRCTRACK=H.tracks[j],P_DESTTRACK=H.tracks[j==1 and 2 or 1],
    ["P_ENV:<VOLENV"]={ID=H.guid(200+j+i*20)},["P_ENV:<PANENV"]={ID=H.guid(210+j+i*20)},D_VOL=1,I_DSTCHAN=H.pair})[k] or 0
end
function r.GetSetEnvelopeInfo_String(env) return true,H.guid(tonumber(env.ID,16)+(H.newSend or 0)) end
H.selected={0,0}
function r.EnumProjectMarkers3(_,i)
  if i>2 then return 0 end
  return 1,i>0,i+2+(H.shift or 0),8,H.label or "Intro",i==2 and 4 or 3,0
end
function r.CountProjectMarkers() return 3 end
function r.GetRegionOrMarker(_,i) return i end
function r.GetSetRegionOrMarkerInfo_String(_,i,k) return true,k=="GUID" and H.guid(i+300) or H.label or "Intro" end
function r.GetRegionOrMarkerInfo_Value(_,i,k)
  return ({B_ISREGION=i>0 and 1 or 0,I_NUMBER=i==2 and 4 or 3,D_STARTPOS=i+2+(H.shift or 0),
    D_ENDPOS=8,B_UISEL=H.selected[i] or 0})[k]
end

H.calls,H.shares,H.opens,H.closes,H.serial={},0,0,0,0
function r.MarineRead_Point(command)
  H.calls[#H.calls+1]=command
  if H.fault then return H.fault end
  if command=="open" then
    H.opens=H.opens+1
    H.token=H.guid(400+H.opens)
    return H.token
  end
  local cmd,token,arg=command:match("^(%a+) (%w+) ?(.*)$")
  assert(H.token==token and H.mode>=2 and H.mode<=4)
  if cmd=="ping" then return "ok "..H.serial end
  if cmd=="get" then return H.inbox and H.serial.." "..H.inbox or "none" end
  if cmd=="share" then H.sent=arg;H.shares=H.shares+1
  elseif cmd=="clear" then H.sent=nil
  elseif cmd=="dismiss" then assert(tonumber(arg)==H.serial);H.inbox,H.serial=nil,0
  elseif cmd=="close" then H.token,H.sent,H.inbox,H.serial=nil,nil,nil,0;H.closes=H.closes+1
  else error(cmd) end
  return "ok"
end
function gfx.showmenu(text)
  H.menu=text
  if H.swap then H.inbox,H.serial,H.swap=H.swap,H.serial+1,nil end
  if H.pickEntry and text:find("完全授权") then
    H.pickEntry=nil
    local i=0
    for line in text:gmatch("[^|]+") do
      i=i+1
      if line:find("指给对方看") then return i end
    end
  end
  return H.choice or 0
end
function r.TrackFX_Show() H.editor=true end
function r.TrackFX_SetEnabled() H.bypassed=true end
function r.GetFXEnvelope() H.envelope=true end
function r.SetEditCurPos() H.seek=true end
function r.SetOnlyTrackSelected() H.selectionChanged=true end
"""

# The standalone UI branch can also run against a small set of host fixtures
# until the shared read model is included in the build.
ENTRY = r"""
local H=_G.H
H.work,H.fit=work,fit
local model=work.readModel
if not model.point then
  local rows={}
  function model.markGuid(_,i) return H.guid(i+300) end
  function model.point(_,b)
    if type(b)=="string" then
      local body,mode=b:match("^(.-) ([su])$")
      local row=rows[body or b]
      if row and row.mark then
        if H.label or H.shift or mode and H.selected[1]~=1 or mode=="u" and H.selected[2]==1 then return end
        row.payload=b
      end
      return row
    end
    local row={kind=b.kind,tr=b.tr,id=b.id,idx=b.idx,tracks=b.tracks,mark=b.mark}
    local ids={b.tr and b.tr.ID or b.mark and b.mark.guid}
    if b.tracks then for i,t in ipairs(b.tracks) do ids[i]=t.ID end;row.tr=b.tracks[1] end
    if b.kind=="fx" or b.kind=="param" then
      local s={tr=b.tr}
      model.readFx(s)
      row.node=s.nodes[b.id]
      if not row.node or row.node.idx~=b.idx then return nil end
      row.name=row.node.name
      local parts,n={},row.node
      while n.pos do table.insert(parts,1,n.pos);n=n.parent end
      row.slots=table.concat(parts,".")
      row.param,row.paramIdent,row.paramName=b.param,b.paramIdent,b.paramName
      ids[2]=b.id
    elseif b.kind=="send" then
      row.src,row.dst=b.cat==0 and b.tr or b.peer,b.cat==0 and b.peer or b.tr
      row.from,row.to,row.receive=1,1,0
      ids={row.src.ID,row.dst.ID}
    end
    row.payload="p1 "..b.kind.." "..table.concat(ids," ")
    rows[row.payload]=row
    return row
  end
  H.fixture=true
end
"""


def exercise(root, out=None):
    entry = "last_draw = reaper.time_precise()\nloop()"
    code = build_panel.assemble().replace(entry, "do\n"+ENTRY+"\nend\n"+entry)
    script = root / build_panel.SCRIPT
    script.write_text(code, encoding="utf8")
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA+HOST+RACK+TREE+MCP+FIXTURE):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1580, 880), auto_dock=False)
    h, w, fit = p.H, p.H.work, p.H.fit
    h.root = str(root)

    def step(x=-5, y=-5, cap=0, dt=.09, ch=0):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def click(xy, cap=1):
        step(*xy, cap)
        step(*xy)

    def tap(text):
        item = next(a for a in w.rackText.values() if a[1] == text)
        click(fit.point(fit, item[2]+item[4]/2, item[3]+item[5]/2))
        step()

    def find(kind, match=lambda b: True):
        boxes = list(w.point.shown.values())
        matches = [b for b in boxes if b.kind == kind and match(b)]
        assert matches, (kind, [(b.kind, b.idx, b.x, b.y) for b in boxes])
        b = matches[0]
        xy = fit.point(fit, b.x+b.w/2, b.y+b.h/2)
        assert xy != (0, 0), (kind, b.x, b.y)
        return xy

    def send(kind, match=lambda b: True, cap=64):
        old = h.shares
        xy = find(kind, match)
        step(*xy, cap)
        step(12, 20, 1 if cap == 17 else 64)
        step()
        assert h.shares == old+1 and h.sent.startswith("p1 "+kind+" "), (kind, w.msg, h.sent)
        assert not w.cargo and not w.routingDrag
        return h.sent

    def menu(choice, cap=2):
        h.choice = choice
        click(fit.point(fit, 563+fit.extra, 13), cap)
        h.choice = 0
        step()

    def snap(name):
        if out:
            p.snap(str(out / (name+".png")))

    def lit(kind, match, rgb=(140, 235, 209)):
        b = next(b for b in w.point.shown.values() if b.kind == kind and match(b))
        return p.img.getpixel(fit.point(fit, b.x, b.y+b.h/2)) == rgb

    step(dt=.8)
    assert not w.point and not len(h.calls)
    menu(0, 1)
    assert "指给对方看" not in h.menu and not len(h.calls)
    lamp = fit.point(fit, 145, 355)
    click(lamp, 17)
    assert not h.bypassed and not len(h.calls)
    h.mode = 2
    step(dt=.8)
    assert h.opens == 1 and w.lock == h.guid(1)
    menu(1, 1)
    menu(2, 1)
    assert h.mode == fit.mcpMode == 2 and not w.point
    h.action = None
    step(*lamp, 17)
    h.mode = 1
    step(*lamp, 1, dt=.8)
    h.mode = 2
    step(*lamp, 1, dt=.8)
    step(*lamp)
    assert not h.bypassed and not h.editor and h.shares == 0
    step(10, 8, 1)
    step(*lamp, 17)
    step(*lamp)
    assert h.shares == 0
    step(dt=.8)
    assert h.shares == 0 and h.serial == 0
    menu(0, 1)
    assert "指给对方看" in h.menu and "完全授权" in h.menu
    h.pickEntry = True
    menu(0, 1)
    assert "忽略这条" in h.menu and "完全授权" not in h.menu
    first = send("fx", lambda b: b.idx == 0, 17)
    last = send("fx", lambda b: b.idx == 2)
    assert h.fxid.First in first and h.fxid.Last in last
    assert not w.activeRack
    h.touch = "EQ"
    step(dt=.25)
    touched = send("param", cap=17)
    assert h.fxid.EQ in touched
    h.touch = "Drive"
    click(find("param"), 17)
    assert h.sent == touched and not h.envelope
    h.touch = None
    step(dt=.25)
    print("MCP permissions, OFF, read mode, FX slots and ENV refresh passed")

    rack = w.fxRack
    s = rack.new(h.tracks[1])
    rack.open(s, h.fxid.Root)
    rack.focus(s, h.fxid.EQ)
    step()
    step()
    rack_id = send("fx", lambda b: b.id == h.fxid.EQ)
    assert h.fxid.EQ in rack_id
    p.rt.execute("local s=H.work.activeRack; s.pins[s.sel]={H.work.fxRack.binding(s,s.nodes[s.sel],0)}")
    step()
    assert send("param", cap=17) == touched
    s.mode = "map"
    step()
    assert h.fxid.Drive in send("fx", lambda b: b.id == h.fxid.Drive)
    h.serial, h.inbox = 1, touched
    step(dt=.8)
    assert w.point.serial == "1" and not w.point.view
    menu(1)
    assert "FX 2.1.2.1.1" in h.menu and "参数 1" in h.menu and "Wet" in h.menu, h.menu
    assert w.point.view.id == h.fxid.EQ and w.point.view.param == 0
    assert lit("param", lambda b: b.id == h.fxid.EQ)
    assert not lit("fx", lambda b: b.id == h.fxid.Drive)
    snap("01-rack")
    before, h.paramName = h.version, "Reassigned"
    step(dt=.8)
    assert before == h.version and not w.point.view and not w.point.hint
    h.paramName = None
    menu(2)
    assert not w.point.view and h.serial == 0 and h.sent
    rack.close(s)
    step()
    step()
    print("Nested rack MIX, MAP, pinned parameter and receive passed")

    tap("ROUTING")
    for cat, button in ((0, 17), (-1, 64)):
        xy = find("send", lambda b: b.cat == cat)
        before, shares = h.version, h.shares
        h.newSend = 1000
        click(xy, button)
        assert h.version == before and h.shares == shares
        h.newSend = None
        step(*xy)
    outgoing = send("send", lambda b: b.cat == 0)
    incoming = send("send", lambda b: b.cat == -1, 17)
    assert h.guid(2) in outgoing and h.guid(3) in incoming
    h.serial, h.inbox = 2, incoming
    menu(1)
    assert "轨道 03" in h.menu and "接收 1" in h.menu and w.point.view.src.ID == h.guid(3)
    assert lit("send", lambda b: b.cat == -1) and not lit("send", lambda b: b.cat == 0)
    snap("02-send")
    before, h.newSend = h.version, 1000
    step(dt=.8)
    assert before == h.version and not w.point.view and not w.point.hint
    assert not lit("send", lambda b: b.cat == -1)
    h.newSend = None
    menu(1)
    assert w.point.view
    h.duplicate = True
    step(dt=.8)
    assert h.version == before and not w.point.view
    h.duplicate = None
    print("Same-revision parameter rename, replacement before send/receive press, replacement and duplicate after reveal passed")
    h.pair = 2
    click(find("send"), 17)
    assert h.sent == incoming
    h.pair = None
    menu(2)
    w.page = "MARK"
    step()
    mark = send("marker")
    assert h.guid(300) in mark
    w.pageStates.MARK.view = "region"
    step()
    region = send("region", cap=17)
    assert h.guid(301) in region
    before = h.version
    for serial, suffix in enumerate((" u", " s", "", ""), 3):
        h.selected[1], h.selected[2] = 1, 0
        h.serial, h.inbox = serial, region+suffix
        step(dt=.8)
        menu(1)
        assert w.point.view and lit("region", lambda b: b.mark.index == 1)
        if suffix == " u":
            h.selected[2] = 1
            step(dt=.8)
        elif suffix == " s":
            h.selected[1] = 0
            menu(0)
            assert "已失效" in h.menu
        else:
            if serial == 5:
                h.label = "Renamed"
            else:
                h.shift = 1
            step(dt=.8)
        assert h.version == before and not w.point.view and not w.point.hint
        assert not w.point.root and not w.point.seek and not lit("region", lambda b: b.mark.index == 1)
        h.label, h.shift = None, None
        menu(2)
    print("Unchanged revision, second region, deselection in popup, rename and move passed")
    h.serial, h.inbox = 7, mark
    step(dt=.8)
    assert w.pageStates.MARK.view == "region" and not h.seek
    menu(1)
    assert w.pageStates.MARK.view == "mark" and not h.seek
    menu(2)
    print("Send and receive direction, remapping, MARK and REGIONS passed")

    tap("TRACKS")
    track2 = send("track", lambda b: b.guid == h.guid(2), 17)
    assert h.guid(2) in track2 and "同名" not in track2
    f = w.pageStates.TRACK_FINDER
    f.offsets[1] = 20
    w.rackNext = None
    click(find("track", lambda b: b.guid == h.guid(2)), 17)
    assert h.sent == track2
    track24 = send("track", lambda b: b.guid == h.guid(24))
    assert h.guid(24) in track24
    f.offsets[1] = 0
    w.rackNext = None
    h.serial, h.inbox = 8, track24
    step(dt=.8)
    assert f.offsets[1] == 0 and not w.point.view and w.finderOpen
    snap("03-pending")
    menu(1)
    assert f.offsets[1] > 0 and w.point.view.tr.ID == h.guid(24)
    assert lit("track", lambda b: b.guid == h.guid(24))
    assert "轨道 24" in h.menu and "同名|" not in h.menu
    snap("04-located")
    h.swap = track2
    menu(2)
    assert h.serial == 9 and h.inbox == track2 and not w.point.view
    menu(1)
    assert w.point.view.tr.ID == h.guid(2)
    menu(3)
    assert h.inbox == track2 and not h.sent
    menu(2)
    h.serial, h.inbox = 10, "p1 track bad"
    menu(0)
    assert "已失效" in h.menu and not w.point.view
    menu(2)
    tap("LIVE")
    tap("HOLD")
    assert f.hold and len(f.rows) == 2
    held = send("tracks", cap=17)
    assert h.guid(2) in held and h.guid(24) in held and h.guid(1) not in held and f.hold
    xy = find("track", lambda b: b.guid == h.guid(2))
    h.version += 1
    click(xy, 17)
    assert h.sent == held and f.hold
    print("Same names, PIN, long list reveal, menu races, HOLD, stale press passed")

    h.theme = "MarinePocketStage.ReaperThemeZip"
    h.serial, h.inbox = 11, track2
    p.resize(380, 800)
    step(dt=1.5)
    step()
    menu(1)
    assert "轨道 02" in h.menu and w.point.view.tr.ID == h.guid(2)
    assert lit("track", lambda b: b.guid == h.guid(2), (108, 108, 178))
    assert not lit("track", lambda b: b.guid == h.guid(24), (108, 108, 178))
    snap("05-portrait")
    assert h.guid(2) in send("track", lambda b: b.guid == h.guid(2), 17)
    assert h.sel == 1 and w.lock == h.guid(1) and not h.selectionChanged
    assert not h.seek and not h.action and not h.editor and not h.envelope
    assert h.writes == h.edits == h.undos == 0
    count, opens, closes = h.shares, h.opens, h.closes
    step(ch=27)
    assert h.quit and h.closes == closes+1 and not w.point
    h.prefs.deckRequest = "toggle"
    step(dt=1)
    assert h.opens == opens+1 and h.shares == count and not h.sent
    h.fault = "stale"
    step(dt=1)
    step(dt=1)
    assert not w.point and h.opens == opens+1
    p.resize(1580, 880)
    step()
    tap("FX RACK")
    click(lamp, 17)
    assert not h.bypassed and not h.editor and h.shares == count
    h.mode, h.fault = 1, None
    step(dt=1)
    h.mode = 3
    step(dt=1)
    assert h.opens == opens+2
    h.project = "B"
    step(dt=1)
    assert h.closes == closes+2 and h.opens == opens+3 and not w.point.sent and not w.point.view
    h.exit()
    assert h.closes == closes+3
    print("Portrait, clean gestures, close, reopen, stale token, exit passed",
          "(UI fixture)" if h.fixture else "(shared read model)")

    # TRACKS paints first in the three-column layout. It must leave the
    # one-shot scroll request for the FX or route beside it.
    columns = gfx.MOCK_LUA+HOST+RACK+TREE+MCP+FIXTURE+'\nH.prefs.rackLayout="columns";H.mode=2'
    with patch.object(gfx, "MOCK_LUA", columns):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1200, 480), auto_dock=False)
    h, w, fit = p.H, p.H.work, p.H.fit
    h.root = str(root)
    step()
    assert w.offsets[2] == 0 and all(b.idx != 2 for b in w.point.shown.values() if b.kind == "fx")
    h.serial, h.inbox = 1, last
    if h.fixture:
        h.inbox = p.rt.execute('return H.work.readModel.point(H.project,{kind="fx",tr=H.tracks[1],idx=2,id=H.fxid.Last}).payload')
    menu(1)
    assert w.offsets[2] == 1 and lit("fx", lambda b: b.idx == 2)
    snap("06-columns")
    print("Three-column reveal, FX 3 beyond first page passed")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        exercise(Path(tmp))
