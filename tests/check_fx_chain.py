"""Effect chain direct gestures: name opens, status bypasses, grip reorders or
copies by FX GUID, library drops choose a real insertion position even while
the chain is filtered, and every write is a single undo step."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

MOCK = r"""
H.project,H.prefs,H.ext,H.version="A",{},{A={},B={}},0
H.ps,H.pos,H.undos,H.writes=0,0,0,0
H.ops,H.shows,H.adds,H.undoDesc={},{},{},{}
H.ps=0
local gid=0
local function newGuid() gid=gid+1;return "new"..gid end
function H.newGuid() return newGuid() end
local function copyParams(p)
  local c={}
  for k,v in pairs(p or {}) do c[k]=type(v)=="table" and copyParams(v) or v end
  return c
end
local function echoA() return {name="VST: Echo (Acme)",guid="gA",enabled=true,params={delay=0.25,fb=0.4}} end
local function echoB() return {name="VST: Echo (Acme)",guid="gB",enabled=true,params={delay=0.5,fb=0.6}} end
local function gateC() return {name="VST: Gate (Acme)",guid="gC",enabled=false,params={thresh=-30}} end
function H.rebuild()
  H.tracks[1].fx={echoA(),echoB(),gateC()}
  H.tracks[2].fx={}
  H.version=H.version+1
end
function H.order(ti)
  local o={}
  for _,f in ipairs(H.tracks[ti].fx) do o[#o+1]=f.guid end
  return table.concat(o,",")
end
function H.names(ti)
  local o={}
  for _,f in ipairs(H.tracks[ti].fx) do o[#o+1]=f.name end
  return table.concat(o,",")
end
function H.param(ti,index,key)
  local f=H.tracks[ti].fx[index+1]
  return f and f.params[key] or nil
end
function H.guidAt(ti,index)
  local f=H.tracks[ti].fx[index+1]
  return f and f.guid or ""
end
function H.removeFx(ti,index)
  local f=table.remove(H.tracks[ti].fx,index+1)
  H.version=H.version+1
  return f and f.guid or ""
end
function H.insertFx(ti,index,guid,name)
  table.insert(H.tracks[ti].fx,index+1,{name=name or "VST: NewVerb (Acme)",guid=guid,enabled=true,params={}})
  H.version=H.version+1
end
function H.setGuid(ti,index,guid)
  H.tracks[ti].fx[index+1].guid=guid
  H.version=H.version+1
end

H.tracks={
  {ID="T1",name="Lead",IP_TRACKNUMBER=1,D_VOL=1,I_FXEN=1,I_SOLO=0,I_RECARM=0,B_MUTE=0,fx={echoA(),echoB(),gateC()}},
  {ID="T2",name="Drums",IP_TRACKNUMBER=2,D_VOL=1,I_FXEN=1,I_SOLO=0,I_RECARM=0,B_MUTE=0,fx={}},
}
H.sel=1
H.selection={[1]=true}
H.catalog={
  {"VST: Echo (Acme)","echo.dll"},
  {"VST: Gate (Acme)","gate.dll"},
  {"VST: NewVerb (Acme)","newverb.dll"},
  {"VST3: 人声延迟 (深海)","vocal_delay.vst3"},
}
function reaper.GetResourcePath() return H.root or "." end
function reaper.GetExtState(ns,k) if k=="rackLayout" then return "columns" end;return H.prefs[k] or "" end
function reaper.SetExtState(ns,k,v) H.prefs[k]=v end
function reaper.DeleteExtState(ns,k) H.prefs[k]=nil end
function reaper.EnumInstalledFX(i)
  local t=H.catalog[i+1]
  if not t then return false end
  return true,t[1],t[2]
end
function reaper.EnumProjects() return H.project end
function gfx.showmenu(s) H.menu=s;return H.choice or 0 end
function reaper.MB() return H.confirm or 7 end
function reaper.GetUserInputs() return H.text~=nil,H.text or "" end
function reaper.CountTracks() return #H.tracks end
function reaper.GetTrack(_,i) return H.tracks[i+1] end
function reaper.GetTrackGUID(t) return t and t.ID or "" end
function reaper.ValidatePtr2(_,t) return t~=nil and t.ID~=nil end
function reaper.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function reaper.SetMediaTrackInfo_Value(t,k,v) H.writes=H.writes+1;t[k]=v;H.version=H.version+1 end
function reaper.GetSetMediaTrackInfo_String(t,k,s,b) return true,t.name end
function reaper.GetTrackColor() return 0 end
function reaper.GetTrackDepth() return 0 end
function reaper.SetOnlyTrackSelected(t) H.sel=t.IP_TRACKNUMBER;H.selection={[t.IP_TRACKNUMBER]=true} end
function reaper.IsTrackSelected(t) return H.selection[t.IP_TRACKNUMBER] or false end
function reaper.SetTrackSelected(t,v) if v then H.selection[t.IP_TRACKNUMBER]=true else H.selection[t.IP_TRACKNUMBER]=nil end end
function reaper.GetSelectedTrack() return H.tracks[H.sel] end
function reaper.SetMixerScroll(t) H.scroll=t.IP_TRACKNUMBER end
function reaper.GetProjectStateChangeCount() return H.version end
function reaper.GetProjectStateChangeCount2() return H.version end
function reaper.SetProjExtState(p,ns,k,v)
  H.ext[H.project][k]=(v~="" and v or nil);H.version=H.version+1
end
function reaper.GetProjExtState(p,ns,k)
  local v=H.ext[H.project][k]
  return v and 1 or 0,v or ""
end
function reaper.GetTrackNumSends() return 0 end
function reaper.GetTrackSendName() return true,"" end
function reaper.GetTrackSendInfo_Value() return 0 end
function reaper.GetCursorPosition() return 0 end
function reaper.GetToggleCommandState() return 0 end
function reaper.GetLastColorThemeFile() return "" end
function reaper.file_exists() return false end
function reaper.UpdateArrange() end
function reaper.Undo_OnStateChangeEx2(p,desc,which,flags)
  assert(not H.undoBlock)
  H.undos=H.undos+1
  H.undoDesc[#H.undoDesc+1]=desc
end
function reaper.Undo_BeginBlock2()
  assert(not H.undoBlock)
  H.undoBlock=true
end
function reaper.Undo_EndBlock2(p,desc,flags)
  assert(H.undoBlock)
  H.undoBlock=false
  if flags~=0 then reaper.Undo_OnStateChangeEx2(p,desc,flags,-1) end
end
function reaper.TrackFX_GetCount(t) return #(t.fx or {}) end
function reaper.TrackFX_GetFXName(t,i)
  local f=t.fx[i+1]
  if not f then return false,"" end
  return true,f.name
end
function reaper.TrackFX_GetFXGUID(t,i)
  local f=t.fx[i+1]
  return f and f.guid or ""
end
function reaper.TrackFX_GetEnabled(t,i)
  local f=t.fx[i+1]
  return f and f.enabled and true or false
end
function reaper.TrackFX_SetEnabled(t,i,v)
  local f=t.fx[i+1]
  assert(f,"TrackFX_SetEnabled bad index")
  H.setEnabled=(H.setEnabled or 0)+1
  f.enabled=v and true or false
  H.version=H.version+1
end
function reaper.TrackFX_GetOffline(t,i)
  local f=t.fx[i+1]
  return f and f.offline and true or false
end
function reaper.TrackFX_GetFloatingWindow(t,i)
  local f=t.fx[i+1]
  return f and f.open and 12345 or nil
end
function reaper.TrackFX_Show(t,i,mode)
  local f=t.fx[i+1]
  assert(f,"TrackFX_Show bad index "..tostring(i))
  H.shows[#H.shows+1]={track=t.IP_TRACKNUMBER,guid=f.guid,index=i,mode=mode}
  H.showGuid,H.showIndex,H.showMode=f.guid,i,mode
  if mode==2 then f.open=false elseif mode==3 then f.open=true end
end
function reaper.TrackFX_AddByName(t,name,rec,mode)
  assert(rec==false and mode==-1)
  if H.failAdd then return -1 end
  H.adds[#H.adds+1]={track=t.IP_TRACKNUMBER,name=name}
  local f={name=name,guid=newGuid(),enabled=true,params={}}
  t.fx[#t.fx+1]=f
  H.version=H.version+1
  H.addedGuid=f.guid
  H.addedIndex=#t.fx-1
  return #t.fx-1
end
function reaper.TrackFX_CopyToTrack(st,si,dt,dj,move)
  local f=st.fx[si+1]
  assert(f,"TrackFX_CopyToTrack bad source")
  H.ops[#H.ops+1]={sidx=si,didx=dj,move=move and true or false,sguid=f.guid,
                   strack=st.IP_TRACKNUMBER,dtrack=dt.IP_TRACKNUMBER,name=f.name}
  if move then
    assert(dj>=0 and dj<=#dt.fx-1,"bad move destination")
    -- REAPER registers a same-track reorder on its own. An extra
    -- Undo_OnStateChangeEx2 would be an empty first undo on this host.
    if not H.undoBlock then reaper.Undo_OnStateChangeEx2(0,"Reorder FX",-1,-1) end
    table.remove(st.fx,si+1)
    table.insert(dt.fx,dj+1,f)
  else
    assert(dj>=0 and dj<=#dt.fx,"bad copy destination")
    local c={name=f.name,guid=newGuid(),enabled=f.enabled,offline=false,
             params=copyParams(f.params),source=f.guid}
    table.insert(dt.fx,dj+1,c)
    H.copiedGuid=c.guid
  end
  H.version=H.version+1
end
"""

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    code = build_panel.assemble()
    entry = "last_draw = reaper.time_precise()\nloop()"
    assert entry in code
    script = root / build_panel.SCRIPT
    script.write_text(code.replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry), encoding="utf-8")
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    h = p.H
    h.root = tmp
    work, fit = h.work, h.fit

    def step(x=-100, y=-100, cap=0, ch=0, dt=.06):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def point(x, y): return fit.point(fit, x, y)

    def click(x, y, right=False):
        a, b = point(x, y)
        step(a, b, 2 if right else 1)
        step(a, b, 0)

    def settle(n=4):
        for _ in range(n):
            step()

    def drag(x0, y0, x1, y1, mid=None, cancel=None):
        a, b = point(x0, y0)
        step(a, b, 1)
        c, d = point(x1, y1)
        step(c, d, 1)
        step(c, d, 1)          # rendered with moved=true: gap is resolved
        if mid:
            mid()
        if cancel == "esc":
            step(c, d, 1, ch=27)
            step(c, d, 0)
        elif cancel == "right":
            step(c, d, 3)
            step(c, d, 0)
        else:
            step(c, d, 0)
            step()
        settle(1)

    def typein(x, y, text, enter=True):
        click(x, y)
        a, b = point(x, y)
        for ch in text:
            step(a, b, 0, ch=ord(ch))
        if enter:
            step(a, b, 0, ch=13)

    step()
    step()
    assert work.rackWide and fit.rackH > 0 and work.rackTop == 309
    width, height, top = fit.rectW, fit.rackH, work.rackTop
    assert width == fit.rectW and work.rackWide
    edge2, edge3 = int(.30 * width), int(.68 * width)
    cx, cw = edge2, edge3 - edge2 - 6
    right = cx + cw
    available = height - (top - 260) - 10
    rows = max(1, min(48, available // 21))
    rowH = min(32, available // rows)
    assert work.rackRows == rows
    def ry(i): return top + i * rowH
    def cy(i): return ry(i) + (rowH - 7) // 2
    def name_x(): return cx + 60
    def handle_x(): return cx + 10
    def status_x(): return right - 6 - 46 + 23
    # Make sure the chosen points fall into the intended zones.
    assert handle_x() < cx + 18 < name_x() < right - 52
    track_y = top + rowH + rowH // 2
    settle(3)
    assert h.order(1) == "gA,gB,gC" and h.order(2) == ""

    # ---- 1. Name toggles the window of the exact instance (two same names) ----
    click(name_x(), cy(0))
    assert h.showGuid == "gA" and h.showIndex == 0 and h.showMode == 3
    assert h.tracks[1].fx[1].open and not h.tracks[1].fx[2].open
    shows = len(h.shows)
    click(name_x(), cy(0))
    assert len(h.shows) == shows + 1
    assert h.showGuid == "gA" and h.showIndex == 0 and h.showMode == 2
    assert not h.tracks[1].fx[1].open
    click(name_x(), cy(1))
    assert h.showGuid == "gB" and h.showIndex == 1 and h.showMode == 3
    assert h.tracks[1].fx[2].open and not h.tracks[1].fx[1].open
    # Closing only affects the second same-named plug-in.
    click(name_x(), cy(1))
    assert h.showGuid == "gB" and h.showIndex == 1 and h.showMode == 2
    assert not h.tracks[1].fx[2].open and not h.tracks[1].fx[1].open
    # Offline plug-ins refuse to open or bypass without writing.
    h.tracks[1].fx[2].offline = True
    shows = len(h.shows)
    click(name_x(), cy(1))
    assert len(h.shows) == shows and work.msg == "FX OFFLINE"
    h.tracks[1].fx[2].offline = False
    settle(1)

    # ---- 2. Status chip toggles only that same-named instance, one undo ----
    u, w0 = h.undos, h.writes
    click(status_x(), cy(1))
    assert h.tracks[1].fx[2].enabled is False
    assert h.tracks[1].fx[1].enabled is True and h.tracks[1].fx[3].enabled is False
    assert h.undos == u + 1 and h.writes == w0 and work.msg == "FX BYPASS"
    assert h.undoDesc[len(h.undoDesc)] == "MARINE - Toggle FX"
    click(status_x(), cy(1))
    assert h.tracks[1].fx[2].enabled is True and h.undos == u + 2 and work.msg == "FX ON"
    # The bypassed third plug-in can be enabled and bypassed again.
    click(status_x(), cy(2))
    assert h.tracks[1].fx[3].enabled is True and h.undos == u + 3 and work.msg == "FX ON"
    click(status_x(), cy(2))
    assert h.tracks[1].fx[3].enabled is False and h.undos == u + 4 and work.msg == "FX BYPASS"
    # Recording blocks bypass, enabling and window changes to the chain state.
    h.ps = 4
    click(status_x(), cy(0))
    assert h.tracks[1].fx[1].enabled is True and h.undos == u + 4 and work.msg == "RECORDING"
    # Showing a window is read-only; it never toggles or reorders while recording.
    click(name_x(), cy(0))
    assert h.showGuid == "gA" and h.showMode == 3 and h.undos == u + 4
    assert h.order(1) == "gA,gB,gC"
    h.ps = 0
    click(name_x(), cy(0))                   # close the window again
    assert h.showMode == 2 and not h.tracks[1].fx[1].open
    settle(1)
    # Offline plug-ins stay read-only for the status chip too.
    h.tracks[1].fx[3].offline = True
    click(status_x(), cy(2))
    assert h.tracks[1].fx[3].enabled is False and h.undos == u + 4 and work.msg == "FX OFFLINE"
    h.tracks[1].fx[3].offline = False
    settle(1)

    # ---- 3. Grip reorders within the track; one undo per move ----
    ops = len(h.ops)
    click(handle_x(), cy(0))                 # clicking the grip alone does nothing
    assert len(h.ops) == ops and h.undos == u + 4 and h.order(1) == "gA,gB,gC"
    lines = []
    def drop_gA_end():
        assert work.cargo and work.cargo.kind == "MOVE FX" and work.cargo.guid == "gA"
        assert work.cargo.fxAt and work.cargo.fxAt.anchor == ""
        assert "APPEND AT END" in work.dropLine, work.dropLine
        assert h.undos == u + 4, "dragging must not add undo steps mid-gesture"
        lines.append(work.dropLine)
    drag(handle_x(), cy(0), handle_x(), ry(2) + rowH - 4, mid=drop_gA_end)
    assert lines and "MOVE FX" in lines[0]
    assert h.order(1) == "gB,gC,gA"
    assert h.undos == u + 5 and h.undoDesc[len(h.undoDesc)] == "MARINE - Move FX"
    assert not h.undoBlock
    op = h.ops[len(h.ops)]
    assert op.move is True and op.sidx == 0 and op.didx == 2 and op.sguid == "gA"
    assert op.strack == 1 and op.dtrack == 1 and len(h.ops) == ops + 1
    assert work.msg == "MOVE FX OK"
    # Parameters moved with the instance.
    assert h.param(1, 2, "delay") == .25 and h.param(1, 2, "fb") == .4
    assert h.order(1) == "gB,gC,gA"
    # Move the bypassed third plug-in (now index 1) to the very top.
    moved = []
    def drop_gate_top():
        assert work.cargo.fxAt.index == 0 and work.cargo.fxAt.anchor == "gB"
        assert "INSERT BEFORE #01" in work.dropLine, work.dropLine
        moved.append(work.dropLine)
    drag(handle_x(), cy(1), handle_x(), ry(0) + 3, mid=drop_gate_top)
    assert moved and h.order(1) == "gC,gB,gA"
    assert h.undos == u + 6 and h.param(1, 0, "thresh") == -30
    assert h.tracks[1].fx[1].enabled is False   # bypass state preserved by the move
    op = h.ops[len(h.ops)]
    assert op.move is True and op.sidx == 1 and op.didx == 0 and op.sguid == "gC"
    # Dropping into either half of its own row is a no-op and writes nothing.
    bops, bu = len(h.ops), h.undos
    drag(handle_x(), cy(0), handle_x(), ry(0) + 1)        # upper half: before itself
    assert work.msg == "NO CHANGE" and h.order(1) == "gC,gB,gA"
    drag(handle_x(), cy(0), handle_x(), ry(0) + rowH - 2) # lower half: after itself
    assert work.msg == "NO CHANGE" and h.order(1) == "gC,gB,gA"
    assert len(h.ops) == bops and h.undos == bu
    # A body (name) drag never reorders in place; it remains a copy gesture.
    drag(name_x(), cy(1), name_x(), ry(2) + rowH - 4)
    assert h.order(1) == "gC,gB,gA" and len(h.ops) == bops and h.undos == bu
    assert work.msg == "DROP CANCELLED"

    # ---- 4. Re-check by GUID when the chain changes during a drag ----
    p.rt.execute("H.rebuild()")
    p.rt.execute("H.ops={} H.shows={} H.adds={}")
    settle(4)
    assert h.order(1) == "gA,gB,gC"
    # 4a. Dragged instance removed mid-drag -> cancel, never touch another plug-in.
    def remove_dragged():
        assert work.cargo.fxAt and work.cargo.fxAt.anchor == "gC"
        p.rt.execute("H.removeFx(1,0)")   # gA disappears; gB/gC remain
    bops, bu = len(h.ops), h.undos
    drag(handle_x(), cy(0), handle_x(), ry(1) + rowH - 4, mid=remove_dragged)
    assert h.order(1) == "gB,gC" and len(h.ops) == bops and h.undos == bu
    assert work.msg == "FX CHANGED"
    # 4b. Same-named sibling replaced by a new GUID mid-drag -> cancel.
    p.rt.execute("H.rebuild()")
    settle(4)
    bops, bu = len(h.ops), h.undos
    def replace_sibling():
        assert work.cargo.guid == "gB"
        p.rt.execute('H.setGuid(1,1,"gB2")')
    drag(handle_x(), cy(1), handle_x(), ry(2) + rowH - 4, mid=replace_sibling)
    assert h.order(1) == "gA,gB2,gC" and len(h.ops) == bops and h.undos == bu
    assert work.msg == "FX CHANGED"
    # 4c. An external insert shifts every index mid-drag; GUIDs still resolve the
    #     dragged instance and its gap target, so the move lands correctly.
    p.rt.execute("H.rebuild()")
    settle(4)
    bops, bu = len(h.ops), h.undos
    def grow_chain():
        assert work.cargo.kind == "MOVE FX" and work.cargo.guid == "gA"
        assert work.cargo.fxAt and work.cargo.fxAt.index == 3 and work.cargo.fxAt.anchor == ""
        p.rt.execute('H.insertFx(1,0,"gX","VST: NewVerb (Acme)")')
    drag(handle_x(), cy(0), handle_x(), ry(2) + rowH - 4, mid=grow_chain)
    assert h.order(1) == "gX,gB,gA,gC", h.order(1)
    op = h.ops[len(h.ops)]
    assert op.move is True and op.sidx == 1 and op.didx == 2 and op.sguid == "gA"
    assert h.undos == bu + 1 and work.msg == "MOVE FX OK"
    # 4d. Removing the row below the gap turns the drop into a verified append.
    p.rt.execute("H.rebuild()")
    settle(4)
    bops, bu = len(h.ops), h.undos
    def drop_gate():
        assert work.cargo.fxAt.anchor == "gC"
        p.rt.execute("H.removeFx(1,2)")   # gC (the gap anchor) disappears
    drag(handle_x(), cy(0), handle_x(), ry(1) + rowH - 4, mid=drop_gate)
    assert h.order(1) == "gB,gA", h.order(1)
    op = h.ops[len(h.ops)]
    assert op.move is True and op.sidx == 0 and op.didx == 1 and op.sguid == "gA"
    assert h.undos == bu + 1
    # 4e. Recording during a drag blocks the write.
    p.rt.execute("H.rebuild()")
    settle(4)
    bops, bu = len(h.ops), h.undos
    def start_recording():
        h.ps = 4
    drag(handle_x(), cy(0), handle_x(), ry(2) + rowH - 4, mid=start_recording)
    assert h.order(1) == "gA,gB,gC" and len(h.ops) == bops and h.undos == bu
    assert work.msg == "RECORDING"
    h.ps = 0
    settle(1)

    # ---- 5. Cross-track drag keeps copying (parameters preserved) ----
    p.rt.execute("H.rebuild()")
    p.rt.execute("H.ops={}")
    settle(4)
    bu = h.undos
    # A preview on the other track is not permission to sort the source
    # on release if the last frame jumps back to a chain gap.
    step(*point(handle_x(), cy(0)), 1)
    step(*point(60, track_y), 1)
    assert work.cargo.shownTrack
    step(*point(handle_x(), ry(2) + rowH - 4))
    settle()
    assert work.msg == "TARGET CHANGED" and not len(h.ops) and h.undos == bu
    drag(handle_x(), cy(0), 60, track_y)
    assert h.order(1) == "gA,gB,gC" and h.order(2) != ""
    assert h.names(2) == "VST: Echo (Acme)", h.names(2)
    assert len(h.tracks[2].fx) == 1
    c1 = h.tracks[2].fx[1]
    assert c1.params.delay == .25 and c1.params.fb == .4
    assert c1.enabled is True and c1.guid != "gA" and c1.source == "gA"
    op = h.ops[len(h.ops)]
    assert op.move is False and op.sidx == 0 and op.didx == 0 and op.strack == 1 and op.dtrack == 2
    assert h.undos == bu + 1 and work.msg == "COPY FX OK"
    # The source instance and its settings are untouched.
    assert h.param(1, 0, "delay") == .25 and h.param(1, 0, "fb") == .4
    # Body drag across tracks keeps the existing copy behavior too.
    drag(name_x(), cy(1), 60, track_y)
    assert len(h.tracks[2].fx) == 2 and h.names(2) == "VST: Echo (Acme),VST: Echo (Acme)"
    c2 = h.tracks[2].fx[2]
    assert c2.params.delay == .5 and c2.params.fb == .6 and c2.source == "gB" and c2.enabled is True
    assert h.order(1) == "gA,gB,gC" and h.undos == bu + 2
    assert work.msg == "COPY FX OK"
    # Selection was not changed by the drag drop.
    assert h.sel == 1 and work.lock is None
    # A cross-track copy re-locates its source by GUID if the chain shifts.
    p.rt.execute("H.rebuild()")
    p.rt.execute("H.ops={}")
    settle(4)
    bu = h.undos
    def shift_source():
        p.rt.execute('H.insertFx(1,0,"gZ","VST: NewVerb (Acme)")')
    drag(name_x(), cy(0), 60, track_y, mid=shift_source)
    assert h.order(1) == "gZ,gA,gB,gC" and h.order(2) != ""
    assert h.names(2) == "VST: Echo (Acme)" and h.tracks[2].fx[1].source == "gA"
    op = h.ops[len(h.ops)]
    assert op.move is False and op.sidx == 1 and op.sguid == "gA" and op.dtrack == 2
    assert h.undos == bu + 1 and work.msg == "COPY FX OK"
    p.rt.execute("H.tracks[2].fx={}")
    p.rt.execute("H.rebuild()")
    settle(4)

    # ---- 6. PIN and favorites stay effective ----
    pin_x = 684 + fit.middle + (206 + fit.side) - 20
    click(pin_x, 184)                        # PIN the current track
    assert work.lock == "T1"
    h.sel = 2                                # selection moves to the other track
    settle(3)
    assert work.target(work).ID == "T1"
    u = h.undos
    click(status_x(), cy(2))                 # acts on pinned track 1's Gate
    assert h.tracks[1].fx[3].enabled is True and len(h.tracks[2].fx) == 0
    assert h.undos == u + 1 and h.sel == 2
    click(status_x(), cy(2))
    assert h.tracks[1].fx[3].enabled is False
    click(pin_x, 184)                        # release PIN
    assert work.lock is None
    h.sel = 1
    p.rt.execute("H.selection={[1]=true}")
    settle(3)

    # ---- 7. Library drop chooses a real insertion position, even filtered ----
    tab_x = cx + 6
    click(tab_x + 76 + 40, 272)              # FX LIBRARY tab opens compact library
    assert work.catalogOpen, "compact FX library did not open"
    settle(2)
    # + ADD appends; failure keeps the chain untouched.
    p.rt.execute("H.rebuild()")
    settle(4)
    u, adds, nops = h.undos, len(h.adds), len(h.ops)
    click(right - 33, cy(0) + 2)             # "+ ADD" of the first compact row
    assert len(h.adds) == adds + 1 and h.adds[len(h.adds)].track == 1
    assert h.adds[len(h.adds)].name == "VST: Echo (Acme)"
    added0 = h.addedGuid
    assert h.order(1) == "gA,gB,gC," + added0, (h.order(1), h.undos, u, len(h.ops), nops, work.msg)
    assert h.undos == u + 1 and len(h.ops) == nops
    assert h.showGuid == added0 and h.showIndex == 3 and h.showMode == 3
    p.rt.execute("H.failAdd=true")
    settle(1)
    click(right - 33, cy(1) + 2)
    assert len(h.adds) == adds + 1 and h.undos == u + 1 and work.msg == "FX NOT FOUND"
    p.rt.execute("H.failAdd=false H.rebuild()")
    settle(4)
    # Drag a library plug-in between row 1 and row 2 (gap = 2, anchored at Gate).
    u, adds, nops = h.undos, len(h.adds), len(h.ops)
    seen = []
    def lib_gap():
        assert work.cargo and work.cargo.kind == "ADD FX"
        assert work.cargo.fxAt and work.cargo.fxAt.index == 2 and work.cargo.fxAt.anchor == "gC"
        assert "INSERT BEFORE #03" in work.dropLine, work.dropLine
        seen.append(work.dropLine)
    drag(cx + 120, cy(2), cx + 120, ry(1) + rowH - 4, mid=lib_gap)  # NewVerb row
    assert seen and "ADD FX" in seen[0]
    assert len(h.adds) == adds + 1 and h.adds[len(h.adds)].name == "VST: NewVerb (Acme)"
    added1 = h.addedGuid
    assert h.order(1) == "gA,gB," + added1 + ",gC", h.order(1)
    op = h.ops[len(h.ops)]
    assert op.move is True and op.sidx == 3 and op.didx == 2 and op.strack == 1 and op.dtrack == 1
    assert h.undos == u + 1 and "FX ADDED" in work.msg and "#03" in work.msg
    assert h.showGuid == added1 and h.showIndex == 2 and h.showMode == 3
    assert h.param(1, 0, "delay") == .25 and h.param(1, 1, "fb") == .6
    # A drop on another track's row in TRACKS still appends to that track.
    p.rt.execute("H.rebuild()")
    settle(4)
    u, adds = h.undos, len(h.adds)
    drag(cx + 120, cy(0), 60, track_y)      # Echo row -> TRACKS row 2
    assert len(h.adds) == adds + 1 and h.adds[len(h.adds)].track == 2
    assert h.names(2) == "VST: Echo (Acme)" and h.order(1) == "gA,gB,gC"
    assert h.undos == u + 1 and h.sel == 1
    # Close the compact library so the CHAIN list is visible, then filter it.
    click(tab_x + 42, 272)
    assert not work.catalogOpen
    settle(2)
    typein(cx + 200, 272, "Gate")
    st = work.pageState(work, "CHAIN")
    assert work.search is None and st.query == "Gate", (work.search, st.query, work.msg)
    assert work.catalogOpen is False and work.fxQuery == ""
    settle(1)
    assert st.index is not None and len(st.index) == 1 and st.index[1] == 2
    # Reopen the library while the chain filter is active.
    click(tab_x + 76 + 40, 272)
    assert work.catalogOpen
    settle(2)
    p.rt.execute("H.rebuild()")
    p.rt.execute("H.ops={}")
    settle(4)
    u, adds = h.undos, len(h.adds)
    filtered = []
    def filtered_gap():
        assert work.cargo.kind == "ADD FX"
        # Only "Gate" is displayed, labelled 03; the gap must be real index 2.
        assert work.cargo.fxAt and work.cargo.fxAt.index == 2 and work.cargo.fxAt.anchor == "gC"
        assert "INSERT BEFORE #03" in work.dropLine, work.dropLine
        assert "#01" not in work.dropLine
        filtered.append(work.dropLine)
    # NewVerb is row 2 in the compact library; "Gate" is the only shown chain row.
    drag(cx + 120, cy(2), cx + 120, ry(0) + 3, mid=filtered_gap)
    assert filtered
    added2 = h.addedGuid
    assert h.order(1) == "gA,gB," + added2 + ",gC", h.order(1)
    assert len(h.adds) == adds + 1 and h.adds[len(h.adds)].name == "VST: NewVerb (Acme)"
    op = h.ops[len(h.ops)]
    assert op.move is True and op.sidx == 3 and op.didx == 2
    assert h.undos == u + 1 and "#03" in work.msg
    # Lower half of the filtered row is the real end of the chain (index 3).
    p.rt.execute("H.rebuild()")
    p.rt.execute("H.ops={}")
    settle(4)
    u, adds = h.undos, len(h.adds)
    tail = []
    def tail_gap():
        assert work.cargo.fxAt and work.cargo.fxAt.index == 3 and work.cargo.fxAt.anchor == ""
        assert "APPEND AT END" in work.dropLine, work.dropLine
        tail.append(work.dropLine)
    drag(cx + 120, cy(3), cx + 120, ry(0) + rowH - 4, mid=tail_gap)  # fourth library row
    assert tail, (work.msg, work.dropLine, h.order(1), len(h.adds), h.adds[len(h.adds)].name, work.catalogOpen, len(st.index))
    added3 = h.addedGuid
    assert h.order(1) == "gA,gB,gC," + added3, h.order(1)
    assert h.adds[len(h.adds)].name == "VST3: 人声延迟 (深海)"
    assert len(h.ops) == 0 and h.undos == u + 1
    # Clear the filter for the remaining checks.
    click(tab_x + 42, 272)                   # close library
    assert not work.catalogOpen
    settle(2)
    click(cx + 200, 272)
    a, b = point(cx + 200, 272)
    step(a, b, 0, ch=8)                      # selected query clears in one press
    step(a, b, 0, ch=13)
    st = work.pageState(work, "CHAIN")
    assert st.query == "" and st.index is None, (st.query, st.index, work.msg)
    settle(1)

    # ---- 8. Expanded FX library: sidebar track list and chain pane gaps ----
    click(tab_x + 76 + 40, 272)
    assert work.catalogOpen
    settle(1)
    click(right - 32, 273)                     # expand the library
    s = work.pageState(work, "FX_BROWSER")
    assert s.open and work.catalogOpen
    settle(1)
    # Expanded list geometry.
    esz = 15
    eavail = height - 76
    erows = max(1, min(60, eavail // (esz + 13)))
    erowH = min(43, eavail // erows)
    def ercy(i): return 326 + i * erowH + erowH // 2
    pane_x = max(250, int(width * .265))
    pane_rows = max(1, min(48, available // 21))
    p_rowH = min(32, available // pane_rows)
    p_right = pane_x + (width - 4 - pane_x - 6)
    p_status = p_right - 6 - 46 + 23
    assert ercy(0) > 326 and p_rowH > 0
    p.rt.execute("H.rebuild()")
    p.rt.execute("H.ops={}")
    settle(4)
    u, adds = h.undos, len(h.adds)
    pane_seen = []
    def pane_gap():
        assert work.cargo.kind == "ADD FX"
        assert work.cargo.fxAt and work.cargo.fxAt.index == 2 and work.cargo.fxAt.anchor == "gC"
        assert "INSERT BEFORE #03" in work.dropLine, work.dropLine
        pane_seen.append(work.dropLine)
    # Drag NewVerb (third expanded row) into the chain pane between rows 1 and 2.
    drag(pane_x + 90, ercy(2), pane_x + 160, top + p_rowH + p_rowH - 4, mid=pane_gap)
    assert pane_seen
    added4 = h.addedGuid
    assert h.order(1) == "gA,gB," + added4 + ",gC", h.order(1)
    assert len(h.adds) == adds + 1 and h.adds[len(h.adds)].name == "VST: NewVerb (Acme)"
    assert h.undos == u + 1 and "#03" in work.msg
    # Dropping on the sidebar destination list still appends to that track.
    p.rt.execute("H.rebuild()")
    p.rt.execute("H.ops={}")
    settle(4)
    u, adds = h.undos, len(h.adds)
    # Sidebar destinations rows: top 294, row height 26; row 2 is track 2.
    drag(pane_x + 90, ercy(0), 100, 294 + 26 + 10)
    assert len(h.adds) == adds + 1 and h.adds[len(h.adds)].track == 2
    assert h.names(2) == "VST: Echo (Acme)" and h.order(1) == "gA,gB,gC"
    assert len(h.ops) == 0 and h.undos == u + 1 and h.sel == 1
    # Collapse the expanded library and return to the compact chain.
    click(width - 50, 273)
    assert not s.open and work.catalogOpen
    settle(1)
    click(tab_x + 42, 272)                   # compact FX CHAIN tab closes catalog
    assert not work.catalogOpen
    settle(1)

    # ---- 9. FX deck page: name, status lamp, grip, shortcuts, favorites ----
    p.rt.execute("H.rebuild()")
    settle(4)
    W = fit.meter - 18
    click(229 + int(W * 3.5 / 6), 181)       # fourth tab = FX
    assert work.page == "FX"
    settle(1)
    fw = fit.meter - 21
    per = 4 if fw >= 370 else 3
    w3 = fw + 3
    def fcell(j):
        a = (w3 * (j - 1)) // per
        bx = 229 + a
        bw = (w3 * j) // per - a - 3
        return bx, bw
    b1, w1 = fcell(1)
    b2, w2 = fcell(2)
    b3, w3w = fcell(3)
    assert b1 < b1 + 5 < b1 + w1 - 16 < b1 + w1
    p.rt.execute("H.shows={}")
    click(b1 + w1 // 2, 205)
    assert h.showGuid == "gA" and h.showIndex == 0 and h.showMode == 3
    click(b2 + w2 // 2, 205)
    assert h.showGuid == "gB" and h.showIndex == 1 and h.showMode == 3
    click(b2 + w2 // 2, 205)
    assert h.showGuid == "gB" and h.showMode == 2 and not h.tracks[1].fx[2].open
    # Left-click the status lamp toggles bypass only for that instance.
    u = h.undos
    click(b2 + w2 - 8, 205)
    assert h.tracks[1].fx[2].enabled is False and h.tracks[1].fx[1].enabled is True
    assert h.undos == u + 1 and work.msg == "FX BYPASS"
    click(b2 + w2 - 8, 205)
    assert h.tracks[1].fx[2].enabled is True and h.undos == u + 2
    # Existing shortcut: right-click bypasses; Shift-click toggles favorite.
    click(b1 + w1 // 2, 205, right=True)
    assert h.tracks[1].fx[1].enabled is False and h.undos == u + 3
    click(b1 + w1 // 2, 205, right=True)
    assert h.tracks[1].fx[1].enabled is True and h.undos == u + 4
    a, b = point(b1 + w1 // 2, 205)
    step(a, b, 9)                            # Shift+click: favorite
    step(a, b, 0)
    assert work.fxStars and "VST: Echo (Acme)" in list(work.fxStars.values()), list(work.fxStars.values())
    assert "VST: Echo (Acme)" in h.prefs.fx
    # Grip drag on the grid reorders by cell halves with one undo.
    ops, bu = len(h.ops), h.undos
    def grid_end():
        assert work.cargo.kind == "MOVE FX" and work.cargo.guid == "gA"
        assert work.cargo.fxAt and work.cargo.fxAt.index == 3 and work.cargo.fxAt.anchor == ""
        assert "APPEND AT END" in work.dropLine, work.dropLine
    drag(b1 + 5, 205, b3 + w3w - 10, 205, mid=grid_end)
    assert h.order(1) == "gB,gC,gA"
    op = h.ops[len(h.ops)]
    assert op.move is True and op.sidx == 0 and op.didx == 2 and len(h.ops) == ops + 1
    assert h.undos == bu + 1 and h.param(1, 2, "delay") == .25
    # Move the break again to the first slot.
    drag(b2 + 5, 205, b1 + 12, 205)          # Gate is now cell 2 -> left half cell 1
    assert h.order(1) == "gC,gB,gA" and h.undos == bu + 2
    op = h.ops[len(h.ops)]
    assert op.move is True and op.sidx == 1 and op.didx == 0 and op.sguid == "gC"
    # Esc cancels a pending grid drag without writing.
    bops, bu2 = len(h.ops), h.undos
    drag(b1 + 5, 205, b2 + w2 - 10, 205, cancel="esc")
    assert not work.cargo and len(h.ops) == bops and h.undos == bu2 and h.order(1) == "gC,gB,gA"
    # Right-click cancels too.
    drag(b1 + 5, 205, b2 + w2 - 10, 205, cancel="right")
    assert not work.cargo and len(h.ops) == bops and h.undos == bu2 and h.order(1) == "gC,gB,gA", (
        work.cargo, len(h.ops), bops, h.undos, bu2, h.order(1), work.msg, work.dropLine)

    # ---- 10. Short compact dock (no rack): deck grid still reorders safely ----
    p.resize(960, 260)
    for _ in range(3):
        step()
    assert fit.rackH == 0 and not work.rackWide and work.page == "FX"
    p.rt.execute("H.rebuild()")
    p.rt.execute("H.ops={}")
    for _ in range(5):
        step()
    assert h.order(1) == "gA,gB,gC"
    Wn = fit.meter - 18
    assert work.offsets is not None
    fw2 = fit.meter - 21
    per2 = 4 if fw2 >= 370 else 3
    def ncell(j):
        a = ((fw2 + 3) * (j - 1)) // per2
        bx = 229 + a
        bw = ((fw2 + 3) * j) // per2 - a - 3
        return bx, bw
    n1, nw1 = ncell(1)
    n3, nw3 = ncell(3)
    u, ops = h.undos, len(h.ops)
    seen0 = []
    def short_move():
        assert h.undos == u
        seen0.append(work.dropLine)
    drag(n1 + 5, 205, n3 + nw3 - 8, 205, mid=short_move)
    assert seen0
    assert h.order(1) == "gB,gC,gA", h.order(1)
    op = h.ops[len(h.ops)]
    assert op.move is True and op.sidx == 0 and op.didx == 2 and len(h.ops) == ops + 1
    assert h.undos == u + 1 and work.msg == "MOVE FX OK"
    # Esc cancel in the short dock clears the carried plug-in.
    bops, bu = len(h.ops), h.undos
    drag(n1 + 5, 205, n3 + nw3 - 8, 205, cancel="esc")
    assert not work.cargo and len(h.ops) == bops and h.undos == bu and h.order(1) == "gB,gC,gA"

    # ---- 11. Project switch cancels a pending drag without writing ----
    p.resize(1280, 791)
    for _ in range(3):
        step()
    p.rt.execute("H.rebuild()")
    settle(4)
    assert work.rackWide and h.order(1) == "gA,gB,gC"
    bops, bu = len(h.ops), h.undos
    a, b = point(handle_x(), cy(0))
    step(a, b, 1)
    c, d = point(handle_x(), ry(2) + rowH - 4)
    step(c, d, 1)
    step(c, d, 1)
    assert work.cargo and work.cargo.kind == "MOVE FX"
    h.project = "B"
    step(c, d, 1)
    assert not work.cargo, "project switch must drop the carried plug-in"
    h.project = "A"
    step(-100, -100, 0)
    settle(3)
    assert h.order(1) == "gA,gB,gC" and len(h.ops) == bops and h.undos == bu
    assert work.msg is None

    # An append can succeed even if the native reorder refuses the move.
    # Never open the old occupant or confirm the requested slot as landed.
    p.rt.execute("function reaper.TrackFX_CopyToTrack() end")
    ok = work.insertFromLibrary(work, h.tracks[1], "VST: New", True, 1)
    assert not ok and "CHECK POSITION" in work.msg
    assert h.showGuid == h.addedGuid and h.order(1).endswith(h.addedGuid)
    assert not h.undoBlock and h.undos == bu + 1

    print("OK: FX chain name open, status bypass, GUID grip reorder/copy, list-change re-check, library insertion gaps, filters, undo and guards")
