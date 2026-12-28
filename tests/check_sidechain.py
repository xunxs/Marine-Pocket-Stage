"""Drive R02 sidechain and FX return creation against a strict REAPER mock.

The mock mirrors REAPER's send/track semantics: channels 0=1/2, 2=3/4 and
4=5/6 via I_SRCCHAN/I_DSTCHAN, I_NCHAN even 2..128, send/receive index spaces,
CreateTrackSend/RemoveTrackSend and one undo snapshot restored by H.undoLast.
Every mutation is logged so preview-only paths can prove they never write.
"""
import math
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

MOCK = r"""
local r=reaper
H={
  project="A", tr={}, prefs={}, ext={A={},B={}}, version=0,
  undo=0, undolog={}, undoStack={}, snapBefore=nil, log={}, fail={},
  ps=0, globalAuto=-1, sel=nil, pos=0, bpm=120, time=0, response=0,
  text="", menu=nil, theme="MarinePocketStage.ReaperThemeZip", nextId=1,
}

local function valid(t) return t and not t.removed end
local function assertTrack(t,where) assert(valid(t),(where or "track op").." on invalid track") end
local function renumber() for i,t in ipairs(H.tr) do t.IP_TRACKNUMBER=i end end
local function newTrack(id,name)
  return {id=id,name=name,IP_TRACKNUMBER=0,I_NCHAN=2,B_MAINSEND=1,C_MAINSEND_OFFS=0,
    I_AUTOMODE=0,I_FOLDERDEPTH=0,sends={},hw={}}
end
local function copySend(s)
  return {destId=s.dest and s.dest.id or nil,vol=s.vol,pan=s.pan,panlaw=s.panlaw,
    mute=s.mute,phase=s.phase,mono=s.mono,mode=s.mode,automode=s.automode,
    srcchan=s.srcchan,dstchan=s.dstchan,midi=s.midi,slot=s.slot}
end
local function snapshot()
  local tracks={}
  for i,t in ipairs(H.tr) do
    local sends={}
    for j,s in ipairs(t.sends or {}) do sends[j]=copySend(s) end
    tracks[i]={id=t.id,name=t.name,I_NCHAN=t.I_NCHAN,B_MAINSEND=t.B_MAINSEND,
      C_MAINSEND_OFFS=t.C_MAINSEND_OFFS,I_AUTOMODE=t.I_AUTOMODE,
      I_FOLDERDEPTH=t.I_FOLDERDEPTH,IP_TRACKNUMBER=i,sends=sends}
  end
  return {tracks=tracks,selId=H.sel and H.sel.id or nil}
end
local function mark()
  if H.snapBefore==nil then H.snapBefore=snapshot() end
  H.version=H.version+1
end
function H.clearPending() H.snapBefore=nil end
function H.fresh()
  H.version=H.version+1
  H.undo,H.undolog,H.undoStack,H.snapBefore=0,{},{},nil
  H.log,H.fail,H.sendAttempts={},{},0
  H.ps,H.globalAuto,H.response,H.menu=0,-1,0,nil
  H.ext={A={},B={}}
  H.nextId=1
  H.tr={newTrack("T1","KICK"),newTrack("T2","BASS"),newTrack("T3","BUS A"),newTrack("T4","VOCAL")}
  renumber();H.sel=H.tr[1]
end
function H.addSend(si,di,opts)
  opts=opts or {}
  local t=H.tr[si];assert(t,"bad source index")
  local s={dest=H.tr[di],vol=opts.vol or 1,pan=opts.pan or 0,panlaw=1,
    mute=opts.mute or 0,phase=0,mono=0,mode=opts.mode or 0,
    automode=opts.automode==nil and -1 or opts.automode,
    srcchan=opts.srcchan or 0,dstchan=opts.dstchan or 0,
    midi=opts.midi or 0,slot=opts.slot==nil and -1 or opts.slot}
  t.sends[#t.sends+1]=s
  H.version=H.version+1
  return s
end
function H.undoLast()
  local snap=table.remove(H.undoStack)
  if not snap then return false end
  for _,t in ipairs(H.tr) do t.removed=true end
  local tr,byId={},{}
  for i,sv in ipairs(snap.tracks) do
    local t=newTrack(sv.id,sv.name)
    t.I_NCHAN,t.B_MAINSEND,t.C_MAINSEND_OFFS=sv.I_NCHAN,sv.B_MAINSEND,sv.C_MAINSEND_OFFS
    t.I_AUTOMODE,t.I_FOLDERDEPTH=sv.I_AUTOMODE,sv.I_FOLDERDEPTH
    tr[i],byId[sv.id]=t,t
  end
  for i,sv in ipairs(snap.tracks) do
    local t=tr[i]
    for j,ss in ipairs(sv.sends or {}) do
      local s={dest=ss.destId and byId[ss.destId] or nil,vol=ss.vol,pan=ss.pan,
        panlaw=ss.panlaw,mute=ss.mute,phase=ss.phase,mono=ss.mono,mode=ss.mode,
        automode=ss.automode,srcchan=ss.srcchan,dstchan=ss.dstchan,midi=ss.midi,slot=ss.slot}
      t.sends[j]=s
    end
  end
  H.tr=tr
  renumber()
  H.sel=nil
  for _,t in ipairs(H.tr) do if t.id==snap.selId then H.sel=t end end
  H.version=H.version+1
  H.snapBefore=nil
  return true
end

local function resolveSend(tr,cat,idx)
  if cat==0 then
    local s=tr.sends[idx+1]
    assert(s,"send read out of range cat=0 idx="..tostring(idx))
    return s,tr
  elseif cat==-1 then
    local n=-1
    for _,t in ipairs(H.tr) do
      for _,s in ipairs(t.sends) do
        if s.dest==tr then
          n=n+1
          if n==idx then return s,t end
        end
      end
    end
    error("receive read out of range cat=-1 idx="..tostring(idx))
  elseif cat==1 then
    local s=tr.hw[idx+1]
    assert(s,"hardware send read out of range idx="..tostring(idx))
    return s,nil
  end
  error("bad send category "..tostring(cat))
end

function r.GetTrackNumSends(tr,cat)
  assertTrack(tr,"GetTrackNumSends")
  if cat==0 or cat==0x10000000 then return #tr.sends end
  if cat==-1 then
    local n=0
    for _,t in ipairs(H.tr) do
      for _,s in ipairs(t.sends) do if s.dest==tr then n=n+1 end end
    end
    return n
  end
  if cat==1 then return #(tr.hw or {}) end
  return 0
end
local envelopeId=0
function r.GetSetEnvelopeInfo_String(env,k,_,set)
  assert(k=="GUID" and not set)
  return true,env.guid
end
function r.CountEnvelopePoints(env) assert(env.guid);return 0 end
function r.CountAutomationItems(env) assert(env.guid);return 0 end
function r.GetEnvelopeStateChunk(env)
  assert(env.guid)
  return true,"<AUXVOLENV\nACT 0 -1\nARM 0\n>\n"
end
function r.GetTrackSendInfo_Value(tr,cat,idx,key)
  assertTrack(tr,"GetTrackSendInfo_Value")
  local s,src=resolveSend(tr,cat,idx)
  if key=="P_DESTTRACK" then
    if cat==0 then return s.dest end
    if cat==-1 then return tr end
    return nil
  elseif key=="P_SRCTRACK" then
    if cat==0 then return tr end
    if cat==-1 then return src end
    return nil
  elseif key=="B_MUTE" then return s.mute or 0
  elseif key=="B_PHASE" then return s.phase or 0
  elseif key=="B_MONO" then return s.mono or 0
  elseif key=="D_VOL" then return s.vol
  elseif key=="D_PAN" then return s.pan
  elseif key=="D_PANLAW" then return s.panlaw or 1
  elseif key=="I_SENDMODE" then return s.mode or 0
  elseif key=="I_AUTOMODE" then return s.automode==nil and -1 or s.automode
  elseif key=="I_SRCCHAN" then return s.srcchan or 0
  elseif key=="I_DSTCHAN" then return s.dstchan or 0
  elseif key=="I_MIDIFLAGS" then return s.midi or 0
  elseif key=="I_SLOT_HINT" then return s.slot==nil and -1 or s.slot
  elseif key=="P_ENV:<VOLENV" or key=="P_ENV:<PANENV" then
    if not s[key] then
      envelopeId=envelopeId+1
      s[key]={guid=string.format("{00000000-0000-0000-0000-%012d}",envelopeId)}
    end
    return s[key]
  elseif key:match("^P_ENV") then return nil
  end
  error("unexpected send attribute "..tostring(key).." cat "..tostring(cat))
end
function r.SetTrackSendInfo_Value(tr,cat,idx,key,value)
  assertTrack(tr,"SetTrackSendInfo_Value")
  assert(cat==0,"write only ordinary sends, got category "..tostring(cat))
  assert(key=="I_SRCCHAN" or key=="I_DSTCHAN" or key=="I_SENDMODE" or key=="I_MIDIFLAGS" or
    key=="D_VOL" or key=="D_PAN" or key=="B_MUTE" or key=="I_AUTOMODE",
    "unexpected send write "..tostring(key))
  local s=tr.sends[idx+1]
  assert(s,"send write out of range idx="..tostring(idx))
  if key=="I_SRCCHAN" or key=="I_DSTCHAN" or key=="I_SENDMODE" or key=="I_MIDIFLAGS" then
    assert(type(value)=="number" and value==math.floor(value),"integer send attribute "..key)
  end
  if H.fail.setSend==key then
    H.log[#H.log+1]={op="setSendRejected",src=tr.id,idx=idx,key=key}
    return false
  end
  if H.fail.setSendNoop==key then
    H.log[#H.log+1]={op="setSendNoop",src=tr.id,idx=idx,key=key}
    return true
  end
  mark()
  if key=="I_SRCCHAN" then s.srcchan=value
  elseif key=="I_DSTCHAN" then s.dstchan=value
  elseif key=="I_SENDMODE" then s.mode=value
  elseif key=="I_MIDIFLAGS" then s.midi=value
  elseif key=="D_VOL" then s.vol=value
  elseif key=="D_PAN" then s.pan=value
  elseif key=="B_MUTE" then s.mute=value
  elseif key=="I_AUTOMODE" then s.automode=value end
  H.log[#H.log+1]={op="setSend",src=tr.id,idx=idx,key=key,value=value}
  return true
end
function r.CreateTrackSend(src,dest)
  H.sendAttempts=H.sendAttempts+1 -- include rejected calls and unlogged no-ops
  assertTrack(src,"CreateTrackSend");assertTrack(dest,"CreateTrackSend")
  assert(src~=dest,"CreateTrackSend same track")
  if H.fail.createSend=="fail" then
    H.log[#H.log+1]={op="createSendRejected",src=src.id,dest=dest.id}
    return -1
  end
  if H.fail.createSend=="noop" then return 0 end
  mark()
  local s={dest=dest,vol=1,pan=0,panlaw=1,mute=0,phase=0,mono=0,mode=0,
    automode=-1,srcchan=0,dstchan=0,midi=0,slot=-1}
  if H.customDefaults then s.vol,s.pan,s.mode,s.midi=.7,-.25,3,31 end
  src.sends[#src.sends+1]=s
  H.log[#H.log+1]={op="createSend",src=src.id,dest=dest.id,idx=#src.sends-1}
  if H.fail.createSend=="badIndex" then return -1 end
  if H.fail.createSend=="neighborIndex" then return 0 end
  return #src.sends-1
end
function r.RemoveTrackSend(tr,cat,idx)
  assertTrack(tr,"RemoveTrackSend")
  assert(cat==0,"remove only ordinary sends")
  local s=tr.sends[idx+1]
  assert(s,"remove send out of range idx="..tostring(idx))
  if H.fail.removeSend then return false end
  mark()
  table.remove(tr.sends,idx+1)
  H.log[#H.log+1]={op="removeSend",src=tr.id,idx=idx}
  return true
end

function r.CountTracks() return #H.tr end
function r.GetTrack(_,i) return H.tr[i+1] end
function r.InsertTrackAtIndex(idx,wantDefaults)
  assert(type(idx)=="number" and idx==math.floor(idx) and idx>=0 and idx<=#H.tr,
    "bad insert index "..tostring(idx))
  assert(wantDefaults==false,"return track must not load default envelopes or FX")
  if H.fail.insert=="noop" then
    H.log[#H.log+1]={op="insertNoop",idx=idx}
    return
  end
  mark()
  local id="N"..H.nextId;H.nextId=H.nextId+1
  local t=newTrack(id,"Track "..(idx+1))
  if H.fail.output then t.B_MAINSEND=0 end
  table.insert(H.tr,idx+1,t)
  renumber()
  H.log[#H.log+1]={op="insertTrack",idx=idx,id=id}
end
function r.InsertTrackInProject(_,idx,flags)
  error("InsertTrackInProject should not be needed when InsertTrackAtIndex exists")
end
function r.DeleteTrack(t)
  assertTrack(t,"DeleteTrack")
  if H.fail.delete then return end
  local idx
  for i,v in ipairs(H.tr) do if v==t then idx=i;break end end
  assert(idx,"DeleteTrack unknown track")
  mark()
  t.removed=true
  table.remove(H.tr,idx)
  for _,v in ipairs(H.tr) do
    for i=#v.sends,1,-1 do if v.sends[i].dest==t then table.remove(v.sends,i) end end
  end
  renumber()
  H.log[#H.log+1]={op="deleteTrack",id=t.id}
end
function r.GetTrackGUID(t) return t and not t.removed and t.id or "" end
function r.ValidatePtr(p) return p==H.project end
function r.ValidatePtr2(p,t) return valid(t) end
function r.GetSetMediaTrackInfo_String(t,k,s,set)
  assertTrack(t,"GetSetMediaTrackInfo_String")
  assert(k=="P_NAME","unexpected track string "..tostring(k))
  if set then
    if H.fail.name then
      H.log[#H.log+1]={op="setNameRejected",id=t.id}
      return false,""
    end
    mark();t.name=s
    H.log[#H.log+1]={op="setName",id=t.id,name=s}
    return true,t.name
  end
  return true,t.name or ""
end
function r.GetMediaTrackInfo_Value(t,k)
  assertTrack(t,"GetMediaTrackInfo_Value")
  if k=="I_NCHAN" then return t.I_NCHAN or 2 end
  if k=="B_MAINSEND" then return t.B_MAINSEND==nil and 1 or t.B_MAINSEND end
  if k=="IP_TRACKNUMBER" then return t.IP_TRACKNUMBER or 0 end
  if k=="I_FOLDERDEPTH" then return t.I_FOLDERDEPTH or 0 end
  if k=="C_MAINSEND_OFFS" then return t.C_MAINSEND_OFFS or 0 end
  if k=="I_AUTOMODE" then return t.I_AUTOMODE or 0 end
  return t[k] or 0
end
function r.SetMediaTrackInfo_Value(t,k,v)
  assertTrack(t,"SetMediaTrackInfo_Value")
  if k=="I_NCHAN" then
    assert(type(v)=="number" and v==math.floor(v) and v>=2 and v<=128 and v%2==0,
      "I_NCHAN must be even 2..128, got "..tostring(v))
    if H.fail.chan then
      H.log[#H.log+1]={op="setChannelRejected",id=t.id,v=v}
      return false
    end
    if H.fail.chanNoop or H.fail.restore and v==2 then
      H.log[#H.log+1]={op="setChannelNoop",id=t.id,v=v}
      return true
    end
    mark();t.I_NCHAN=v
    H.log[#H.log+1]={op="setChannel",id=t.id,v=v}
    return true
  elseif k=="B_MAINSEND" then
    assert(v==0 or v==1,"B_MAINSEND must be 0 or 1")
    if H.fail.output then return true end
    mark();t.B_MAINSEND=v
    H.log[#H.log+1]={op="setMainSend",id=t.id,v=v}
    return true
  end
  error("unexpected track write "..tostring(k))
end
function r.GetParentTrack(t)
  if not valid(t) then return nil end
  local stack={}
  for _,cur in ipairs(H.tr) do
    if cur==t then return stack[#stack] end
    local d=cur.I_FOLDERDEPTH or 0
    if d>0 then stack[#stack+1]=cur end
    if d<0 then for _=1,-d do stack[#stack]=nil end end
  end
  return nil
end
function r.GetSelectedTrack() return H.sel end
function r.SetOnlyTrackSelected(t) H.sel=t end
function r.IsTrackSelected(t) return t==H.sel end
function r.SetTrackSelected(t,v) if v then H.sel=t elseif H.sel==t then H.sel=nil end end
function r.SetMixerScroll() end
function r.UpdateArrange() end
function r.UpdateTimeline() end
function r.UpdateItemInProject() end
function r.GetPlayState() return H.ps end
function r.GetGlobalAutomationOverride() return H.globalAuto end
function r.Undo_OnStateChangeEx2(p,desc,which,flags)
  assert(type(desc)=="string" and desc~="","undo needs a description")
  H.undo=H.undo+1
  H.undolog[#H.undolog+1]=desc
  H.undoStack[#H.undoStack+1]=H.snapBefore or snapshot()
  H.snapBefore=nil
end
function r.EnumProjects() return H.project end
function r.GetProjectStateChangeCount() return H.version end
function r.GetExtState(_,k) return H.prefs[k] or "" end
function r.SetExtState(_,k,v) H.prefs[k]=v end
function r.DeleteExtState(_,k) H.prefs[k]=nil end
function r.GetProjExtState(_,ns,k)
  local v=H.ext[H.project] and H.ext[H.project][k]
  return v and 1 or 0,v or ""
end
function r.SetProjExtState(_,ns,k,v)
  H.ext[H.project]=H.ext[H.project] or {}
  H.ext[H.project][k]=(v~="" and v or nil)
  H.version=H.version+1
end
function r.MarkProjectDirty() end
function r.GetSet_LoopTimeRange2() return 0,0 end
function r.GetSetRepeatEx() return 0 end
function r.GetCursorPosition() return H.pos end
function r.SetEditCurPos() end
function r.TrackFX_GetCount(t) return t.fx or 0 end
function r.TrackFX_GetRecCount(t) return t.recfx or 0 end
function r.CountTrackMediaItems(t) return t.items or 0 end
function r.CountTrackEnvelopes(t) return t.env or 0 end
function r.Track_GetPeakInfo() return 0 end
function r.GetMasterTrack() return {master=true} end
function r.GetUserInputs() return true,H.text end
function r.atexit(f) H.exit=f end
function r.GetResourcePath() return "MARINE" end
function r.GetLastColorThemeFile() return H.theme end
function r.file_exists() return true end
function r.OpenColorThemeFile(p) H.theme=p end
function gfx.showmenu(items) H.menu=items;return H.response or 0 end
H.fresh()
"""

PAD = "aaaaaaaaaaaaaaaaaaaaaaaa"


def exercise(script, ratio):
    platform = "macOS-arm64" if ratio == 2 else "Other"
    mock = MOCK + f"""
function reaper.GetOS() return "{platform}" end
local init=gfx.init
function gfx.init(...) init(...);gfx.ext_retina={ratio} end
"""
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + mock):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280 * ratio, 791 * ratio), auto_dock=False)
    h = p.H
    work, fit = h.work, h.fit

    def step(x=0, y=0, cap=0, dt=.08, ch=0):
        a, b = fit.point(fit, x, y)
        p.set_state(mx=a, my=b, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def click(x, y, cap=1, response=None):
        if response is not None:
            h.response = response
        step(x, y, cap)
        step(x, y, 0)
        h.response = 0

    def texts():
        rt = work.rackText
        return [str(rt[i][1]) for i in range(1, len(rt) + 1)]

    def blob():
        return "\n".join(texts())

    def fresh():
        s.plan = None
        p.rt.execute("H.fresh(); H.work.lock=nil")
        step()
        step()

    def info(plan):
        return work.routePlanInfo(work, plan)

    def check(plan):
        return work.routePlanCheck(work, plan)

    step()
    step()
    assert fit.rackH >= 105 and fit.rectW >= 926

    W = fit.rectW
    open_x, open_y = min(370, max(250, int(W*.265))) * .58, 273
    click(open_x, open_y)
    s = work.pageState(work, "ROUTING_WIDE")
    assert s.open
    step()

    # Simple drag/drop uses the same identity checks but keeps REAPER's defaults.
    def drag_send(block=None):
        before = (h.version, h.undo, h.sendAttempts, len(h.log))
        p.rt.execute("""
            local w=H.work
            w:beginDrop("SEND",H.tr[1],nil,"Kick")
            w.down,w.right,w.cargo.moved,w.dropRow=true,false,true,H.tr[2]
            w:dropFrame()
            assert(w.cargo.shownDest==H.tr[2] and w.cargo.shownTrack=="T2")
        """)
        assert work.cargo.shownBlock == block
        assert (h.version, h.undo, h.sendAttempts, len(h.log)) == before
        work.down = False
        work.dropFrame(work)
        assert work.cargo is None

    fresh()
    h.customDefaults = True
    drag_send()
    ordinary = h.tr[1].sends[1]
    assert work.msg == "SEND OK" and h.undo == h.sendAttempts == 1
    assert ordinary.dest.id == "T2" and ordinary.srcchan == ordinary.dstchan == 0
    assert (ordinary.vol, ordinary.pan, ordinary.mode, ordinary.midi) == (.7, -.25, 3, 31)
    assert len(h.log) == 1 and h.log[1].op == "createSend" and h.log[1].idx == 0
    drag_send("SEND EXISTS")
    assert h.sendAttempts == 1
    assert work.msg == "SEND EXISTS" and h.undo == 1 and len(h.tr[1].sends) == 1
    p.rt.execute("assert(H.undoLast())")
    assert len(h.tr[1].sends) == 0
    h.customDefaults = False
    for failure in ("fail", "noop", "badIndex"):
        fresh()
        h.fail.createSend = failure
        drag_send()
        changed = failure == "badIndex"
        assert work.msg == ("CHECK SEND / UNDO" if changed else "SEND FAILED")
        assert h.sendAttempts == 1 and h.undo == len(h.tr[1].sends) == int(changed)
        if work.singlePage:
            assert work.dropResult.title == work.msg and work.dropResult.good is not True
        if changed:
            assert h.undolog[h.undo] == "MARINE - Incomplete send"
            p.rt.execute("assert(H.undoLast())")
            assert len(h.tr[1].sends) == 0
    fresh()

    # Layout constants mirrored from pages/routing.lua and rack.lua.
    cx = min(370, max(250, math.floor(W * .265)))
    cw = W - 4 - cx - 6
    side_w = cx - 16
    side_h = fit.rackH - 8
    side_bw = (side_w - 16 - 6) // 2
    side_top = 356
    btn_y = side_top + 8 + 15
    sidechain_x = 18 + side_bw // 2
    return_x = 18 + side_bw + 6 + side_bw // 2
    plan_x, plan_y, plan_w = cx + 8, 295, cw - 20
    row_x, row_w = plan_x + 10, plan_w - 20

    def row_xy(i):
        return row_x + 200, plan_y + 34 + i * 33 + 15

    confirm_xy = (plan_x + 12 + 75, plan_y + 211 + 15)
    cancel_xy = (plan_x + 170 + 55, plan_y + 211 + 15)

    # ---- A. Sidechain preview, manual source/target/mapping, cancel/Esc ----
    fresh()
    u, trn = h.undo, len(h.tr)
    click(sidechain_x, btn_y)
    plan = s.plan
    assert plan is not None and plan.kind == "sidechain"
    inf = info(plan)
    assert inf.srcId == "T1" and inf.srcName == "KICK" and inf.srcIndex == 1
    assert inf.dstId == "T2" and inf.dstName == "BASS" and inf.dstIndex == 2
    assert inf.sidechain is True and inf.mainKeep is True
    assert inf.srcPair == "1/2" and inf.dstPair == "3/4" and inf.mainPair == "1/2"
    assert inf.addTracks == 0 and inf.addSends == 1
    assert inf.currentChannels == 2 and inf.requiredChannels == 4 and inf.addChannels == 2
    assert inf.mode == 0 and inf.newTrack is False
    assert check(plan) is None
    txt = blob()
    for want in ("PREVIEW", "SIDECHAIN", "SOURCE", "TARGET", "KICK", "BASS",
                 "SIDECHAIN 3/4", "MAIN 1/2 KEEP", "+1 SEND", "TARGET CH 2 -> 4",
                 "TARGET FX RACK / RIGHT-CLICK FX NAME / CHECK TRACK CH 3/4", "READY"):
        assert want in txt, (want, txt)
    # Preview only: no API mutation, no track, channel, send or undo.
    assert h.undo == u and len(h.tr) == trn and len(h.log) == 0
    assert h.tr[2].I_NCHAN == 2 and len(h.tr[1].sends) == 0

    # Choose sidechain pair 5/6 explicitly, then return to 3/4.
    click(*row_xy(2), response=2)
    assert s.plan.dstChan == 4
    inf = info(s.plan)
    assert inf.dstPair == "5/6" and inf.requiredChannels == 6 and inf.addChannels == 4
    assert "TARGET CH 2 -> 6" in blob()
    assert "CHECK TRACK CH 5/6" in blob()
    assert len(h.log) == 0 and h.undo == u
    click(*row_xy(2), response=1)
    assert s.plan.dstChan == 2 and info(s.plan).dstPair == "3/4"

    # Change destination, source, reject same-track selection, restore.
    click(*row_xy(1), response=3)
    assert s.plan.dstId == "T3" and info(s.plan).dstName == "BUS A"
    click(*row_xy(0), response=2)
    assert s.plan.srcId == "T2" and info(s.plan).srcName == "BASS"
    click(*row_xy(0), response=3)
    assert work.msg == "SAME TRACK" and s.plan.srcId == "T2"
    click(*row_xy(0), response=1)
    click(*row_xy(1), response=2)
    assert s.plan.srcId == "T1" and s.plan.dstId == "T2"
    assert len(h.log) == 0 and h.undo == u

    # Cancel button: no writes, notice, preview removed.
    click(*cancel_xy)
    assert s.plan is None and work.msg == "CANCELLED"
    assert len(h.log) == 0 and h.undo == u and len(h.tr) == trn

    # Esc cancels the preview without closing the deck or closing ROUTING_WIDE.
    click(sidechain_x, btn_y)
    assert s.plan is not None
    step(sidechain_x, btn_y, 0, ch=27)
    assert s.plan is None and work.msg == "CANCELLED" and not h.quit and s.open
    assert len(h.log) == 0 and h.undo == u

    # The active tab leaves the preview alone. Switching tools discards
    # a pending preview, even if we immediately come back.
    click(sidechain_x, btn_y)
    click(open_x, 277)
    assert s.open and s.plan
    click(cx*.35, 277)
    assert work.pageStates.FX_BROWSER.open and not s.open and s.plan is None
    click(open_x, 277)
    assert s.open and s.plan is None and not work.pageStates.FX_BROWSER.open
    assert len(h.log) == 0 and h.undo == u and len(h.tr) == trn

    # ---- B. Confirm sidechain: 1/2 main kept, explicit 3/4, one undo ----
    fresh()
    click(sidechain_x, btn_y)
    click(*confirm_xy)
    assert s.plan is None and work.msg == "SEND > TR 02 CH 3/4 / FX RACK / RIGHT-CLICK FX NAME"
    assert work.target(work).id == "T1"
    t1, t2 = h.tr[1], h.tr[2]
    assert len(t1.sends) == 1 and t2.I_NCHAN == 4 and len(h.tr) == 4
    snd = t1.sends[1]
    assert snd.dest.id == "T2" and snd.srcchan == 0 and snd.dstchan == 2
    assert snd.mode == 0 and snd.midi == 31
    assert t1.B_MAINSEND == 1 and t2.B_MAINSEND == 1
    assert t1.C_MAINSEND_OFFS == 0 and t2.C_MAINSEND_OFFS == 0
    assert h.undo == 1 and h.undolog[1] == "MARINE - Create sidechain"
    ops = [h.log[i].op for i in range(1, len(h.log) + 1)]
    assert "setChannel" in ops and "createSend" in ops and "setSend" in ops
    step()
    assert "SC 3/4" in blob()
    # Undo restores track count, channel count, main send and routing.
    p.rt.execute("H.undoLast()")
    step()
    t1, t2 = h.tr[1], h.tr[2]
    assert len(h.tr) == 4 and t2.I_NCHAN == 2 and len(t1.sends) == 0
    assert t1.B_MAINSEND == 1 and t2.B_MAINSEND == 1 and h.undo == 1

    # Target with 6 channels is kept at 6; no channel write occurs.
    fresh()
    p.rt.execute("H.tr[2].I_NCHAN=6")
    step()
    click(sidechain_x, btn_y)
    inf = info(s.plan)
    assert inf.currentChannels == 6 and inf.requiredChannels == 6 and inf.addChannels == 0
    assert "TARGET CH 6 READY" in blob()
    click(*confirm_xy)
    assert h.tr[2].I_NCHAN == 6 and h.tr[1].sends[1].dstchan == 2
    assert "setChannel" not in [h.log[i].op for i in range(1, len(h.log) + 1)]
    p.rt.execute("H.undoLast()")
    step()
    assert h.tr[2].I_NCHAN == 6 and len(h.tr[1].sends) == 0

    # Duplicate sidechain rejected while ordinary send and another pair work.
    fresh()
    click(sidechain_x, btn_y)
    click(*confirm_xy)
    assert len(h.tr[1].sends) == 1
    u = h.undo
    click(sidechain_x, btn_y)
    assert check(s.plan) == "SIDECHAIN EXISTS"
    assert "BLOCKED: SEND EXISTS  1/2 > 3/4" in blob()
    assert "No changes" in blob() and "+1 SEND" not in blob()
    click(*confirm_xy)
    assert work.msg == "SEND EXISTS  1/2 > 3/4" and s.plan is not None
    assert len(h.tr[1].sends) == 1 and h.undo == u
    # Offset-level duplicate protection is intentionally stricter than
    # exact equality. Do not describe a conflicting mapping as a stereo send.
    old = h.tr[1].sends[1]
    log_count = len(h.log)
    for src, dst, text in ((-1, 2, "NO AUDIO"), (1024, 1026, "1 > 3"), (2048, 2, "1-4 > 3-6")):
        old.srcchan, old.dstchan = src, dst
        h.version += 1
        work.rackNext = None
        step()
        assert check(s.plan) == "SIDECHAIN EXISTS"
        assert "BLOCKED: SEND CONFLICT  " + text in blob()
        assert "Check existing send" in blob() and "SEND EXISTS" not in blob()
        click(*confirm_xy)
        assert work.msg == "SEND CONFLICT  " + text and s.plan is not None
        assert h.undo == u and len(h.log) == log_count
    # A second source may feed the same pair. Warn only for real overlap,
    # including a single channel or the tail of a wider receive.
    click(*row_xy(0), response=3)
    assert s.plan.srcId == "T3" and s.plan.dstId == "T2"
    for src, dst, shared in ((0, 2, True), (1024, 1027, True), (2048, 0, True),
                             (-1, 2, False), (0, 0, False), (0, 4, False)):
        old.srcchan, old.dstchan = src, dst
        h.version += 1
        work.rackNext = None
        step()
        assert check(s.plan) is None and "BLOCKED" not in blob()
        assert ("SHARED INPUT 3/4 / SENDS MIX" in blob()) == shared
        assert "TARGET FX RACK / RIGHT-CLICK FX NAME / CHECK TRACK CH 3/4" in blob()
        assert h.undo == u and len(h.log) == log_count
    old.srcchan, old.dstchan = 0, 2
    step(sidechain_x, btn_y, 0, ch=27)
    assert s.plan is None
    # Ordinary 1/2 send to the same destination is a different route.
    p.rt.execute("H.plan=H.work:newRoutePlan('send',H.tr[1],H.tr[2]);"
                 "H.res,H.err=H.work:confirmRoutePlan(H.plan)")
    assert h.err is None and h.res.kind == "send" and len(h.tr[1].sends) == 2
    assert h.undolog[h.undo] == "MARINE - Create send"
    normal = h.tr[1].sends[2]
    assert normal.dstchan == 0 and normal.srcchan == 0 and normal.mode == 0
    p.rt.execute("H.plan=H.work:newRoutePlan('send',H.tr[1],H.tr[2]);"
                 "H.res2,H.err2=H.work:confirmRoutePlan(H.plan)")
    assert h.err2 == "SEND EXISTS" and len(h.tr[1].sends) == 2
    # A different sidechain pair 5/6 is allowed and grows channels 4 -> 6.
    click(sidechain_x, btn_y)
    click(*row_xy(2), response=2)
    assert s.plan.dstChan == 4
    click(*confirm_xy)
    assert work.msg == "SEND > TR 02 CH 5/6 / FX RACK / RIGHT-CLICK FX NAME"
    assert len(h.tr[1].sends) == 3 and h.tr[2].I_NCHAN == 6
    assert h.tr[1].sends[3].dstchan == 4
    # 5/6 duplicate rejected.
    click(sidechain_x, btn_y)
    click(*row_xy(2), response=2)
    assert check(s.plan) == "SIDECHAIN EXISTS"
    step(sidechain_x, btn_y, 0, ch=27)
    # Undo of the 5/6 creation restores 4 channels and two sends.
    p.rt.execute("H.undoLast()")
    step()
    assert h.tr[2].I_NCHAN == 4 and len(h.tr[1].sends) == 2
    p.rt.execute("H.p=H.work:newRoutePlan('send',H.tr[1],H.tr[1]);H.e=H.work:routePlanCheck(H.p)")
    assert h.e == "SAME TRACK"

    # The shared-input warning is advisory. Switching pairs clears it,
    # confirming writes only the new send and undo preserves the old one.
    fresh()
    p.rt.execute("H.tr[2].I_NCHAN=4; H.addSend(3,2,{dstchan=2})")
    click(sidechain_x, btn_y)
    assert "SHARED INPUT 3/4" in blob()
    click(*row_xy(2), response=2)
    assert "SHARED INPUT" not in blob() and "READY" in blob()
    click(*row_xy(2), response=1)
    assert "SHARED INPUT 3/4" in blob()
    click(*confirm_xy)
    assert s.plan is None and h.undo == 1
    assert h.tr[1].sends[1].dstchan == h.tr[3].sends[1].dstchan == 2
    p.rt.execute("H.undoLast()")
    step()
    assert len(h.tr[1].sends) == 0 and h.tr[3].sends[1].dstchan == 2

    # ---- C. FX return track: new track, cancel, undo, existing bus ----
    fresh()
    u = h.undo
    click(return_x, btn_y)
    plan = s.plan
    assert plan is not None and plan.kind == "return" and plan.newTrack is True
    inf = info(plan)
    assert inf.newTrack is True and inf.newName == "FX RETURN"
    assert inf.dst is None and inf.dstIndex == 5
    assert inf.addTracks == 1 and inf.addSends == 1 and inf.addChannels == 0
    assert inf.requiredChannels == 2 and inf.newTrackChannels == 2
    assert inf.dstPair == "1/2" and inf.mainPair == "1/2" and inf.mainKeep is True
    assert check(plan) is None
    txt = blob()
    for want in ("CREATE FX RETURN", "+1 TRACK", "FX RETURN", "2 CH", "MAIN 1/2 KEEP", "READY"):
        assert want in txt, (want, txt)
    assert len(h.log) == 0 and len(h.tr) == 4 and h.undo == u
    click(*cancel_xy)
    assert s.plan is None and work.msg == "CANCELLED" and len(h.log) == 0 and len(h.tr) == 4
    click(return_x, btn_y)
    click(*confirm_xy)
    assert s.plan is None and work.msg == "FX RETURN CREATED"
    assert len(h.tr) == 5 and h.undo == 1 and h.undolog[1] == "MARINE - Create FX return"
    t1, ret = h.tr[1], h.tr[5]
    assert ret.name == "FX RETURN" and ret.I_NCHAN == 2 and ret.B_MAINSEND == 1
    assert len(ret.sends) == 0 and len(t1.sends) == 1
    rs = t1.sends[1]
    assert rs.dest.id == ret.id and rs.srcchan == 0 and rs.dstchan == 0 and rs.mode == 0
    assert t1.B_MAINSEND == 1
    assert work.trackRoleOf(work, ret) == "RETURN"
    assert work.trackRoleOf(work, t1) == "SOURCE"
    # Build a Lua-entry table for the route helper.
    p.rt.execute("H.entry={tr=H.tr[1],folder=false}")
    routes = work.trackRouteList(work, h.entry)
    found = [routes[i] for i in range(1, len(routes) + 1) if routes[i].track.id == ret.id]
    assert len(found) == 1 and found[0].kind == "TO RETURN"
    assert "TO RETURN" in found[0].label
    p.rt.execute("H.entry={tr=H.tr[5],folder=false}")
    rr = work.trackRouteList(work, h.entry)
    assert len(rr) == 1 and rr[1].kind == "IN" and rr[1].track.id == "T1"
    # Undo removes the new track and send, restoring track count and main send.
    p.rt.execute("H.undoLast()")
    step()
    assert len(h.tr) == 4 and len(h.tr[1].sends) == 0 and h.tr[1].B_MAINSEND == 1

    # Unique FX return name.
    fresh()
    p.rt.execute("H.tr[4].name='FX RETURN'")
    step()
    click(return_x, btn_y)
    assert s.plan.name == "FX RETURN 2"
    click(*cancel_xy)

    # FX return to an existing target track (bus / return).
    fresh()
    click(return_x, btn_y)
    click(*row_xy(1), response=4)  # new, T1, T2, T3
    assert s.plan.newTrack is False and s.plan.dstId == "T3"
    inf = info(s.plan)
    assert inf.newTrack is False and inf.dstName == "BUS A"
    assert inf.addTracks == 0 and inf.addSends == 1 and inf.addChannels == 0
    assert "EXISTING RETURN OR BUS" in blob()
    assert "SEND TO FX RETURN" in blob() and "CREATE FX RETURN" not in blob()
    click(*confirm_xy)
    assert work.msg == "SEND > TR 03 CH 1/2" and len(h.tr) == 4
    t1, t3 = h.tr[1], h.tr[3]
    assert len(t1.sends) == 1 and t1.sends[1].dest.id == "T3"
    assert t1.sends[1].dstchan == 0 and t1.sends[1].srcchan == 0 and t1.sends[1].mode == 0
    assert t3.I_NCHAN == 2 and t3.B_MAINSEND == 1 and h.undo == 1
    assert work.trackRoleOf(work, t3) == "RETURN"
    p.rt.execute("H.undoLast()")
    step()
    assert len(h.tr[1].sends) == 0
    # Existing ordinary send to that return duplicates the route.
    p.rt.execute("H.addSend(1,3,{})")
    step()
    click(return_x, btn_y)
    click(*row_xy(1), response=4)
    assert check(s.plan) == "SEND EXISTS"
    u = h.undo
    click(*confirm_xy)
    assert work.msg == "SEND EXISTS" and len(h.tr[1].sends) == 1 and h.undo == u
    click(*cancel_xy)

    # ---- D. Feedback loop blocking: direct, multi-hop, folder ----
    fresh()
    p.rt.execute("H.addSend(2,1,{})")
    step()
    click(sidechain_x, btn_y)
    assert check(s.plan) == "FEEDBACK BLOCKED"
    assert "BLOCKED: FEEDBACK BLOCKED" in blob()
    u = h.undo
    click(*confirm_xy)
    assert work.msg == "FEEDBACK BLOCKED" and len(h.tr[1].sends) == 0
    assert len(h.tr[2].sends) == 1 and h.undo == u
    click(*cancel_xy)
    # Return to an existing target also checks feedback.
    click(return_x, btn_y)
    click(*row_xy(1), response=3)
    assert s.plan.dstId == "T2" and check(s.plan) == "FEEDBACK BLOCKED"
    click(*cancel_xy)
    # Multi-hop loop T2 -> T3 -> T4 -> T1 blocks T1 -> T2.
    fresh()
    p.rt.execute("H.addSend(2,3,{});H.addSend(3,4,{});H.addSend(4,1,{})")
    step()
    click(sidechain_x, btn_y)
    assert check(s.plan) == "FEEDBACK BLOCKED"
    click(*confirm_xy)
    assert work.msg == "FEEDBACK BLOCKED" and len(h.tr[1].sends) == 0
    click(*cancel_xy)
    # Folder path: T2's enabled main send feeds parent folder T1, closing a loop.
    fresh()
    p.rt.execute("H.tr[1].I_FOLDERDEPTH=1;H.tr[4].I_FOLDERDEPTH=-1")
    step()
    p.rt.execute("H.parentId=reaper.GetParentTrack(H.tr[2]).id")
    assert h.parentId == "T1"
    click(sidechain_x, btn_y)
    assert check(s.plan) == "FEEDBACK BLOCKED"
    click(*cancel_xy)
    p.rt.execute("H.tr[2].B_MAINSEND=0")
    step()
    click(sidechain_x, btn_y)
    assert check(s.plan) is None
    click(*cancel_xy)
    # A brand new FX return track cannot form a loop and is allowed.
    fresh()
    p.rt.execute("H.addSend(2,1,{})")
    step()
    click(return_x, btn_y)
    assert check(s.plan) is None
    click(*cancel_xy)

    # A redraw may reorder or replace sends to the same track. The new row
    # can only stay highlighted while the same physical edge is present.
    for case in ("unchanged", "moved", "removed", "replaced", "later"):
        fresh()
        h.afterRoute = case
        p.rt.execute("""
            local r,t=reaper,H.tr[1]
            H.tr[2].I_NCHAN=4
            assert(r.CreateTrackSend(t,H.tr[2])==0)
            H.neighbor=t.sends[1]
            H.neighbor.vol,H.neighbor.pan=.375,.25
            H.replaceEdge=function()
              local copy={}
              for k,v in pairs(t.sends[2]) do
                if not k:find("^P_ENV") then copy[k]=v end
              end
              t.sends[2]=copy
              H.version=H.version+1
            end
            local arrange=r.UpdateArrange
            H.created=nil
            r.UpdateArrange=function()
              if #t.sends==2 then
                r.UpdateArrange=arrange
                H.created=t.sends[2]
                if H.afterRoute=="moved" then t.sends[1],t.sends[2]=t.sends[2],t.sends[1]
                elseif H.afterRoute=="replaced" then H.replaceEdge()
                elseif H.afterRoute=="removed" then t.sends[2]=nil end
              end
              return arrange()
            end
        """)
        step()
        click(sidechain_x, btn_y)
        click(*confirm_xy)
        step()
        assert h.created.dstchan == 2 and s.plan is None and h.undo == 1
        assert (h.neighbor.vol, h.neighbor.pan, h.neighbor.dstchan) == (.375, .25, 0)
        if case in ("unchanged", "moved", "later"):
            assert s.recent and s.recent.idx == (0 if case == "moved" else 1)
            h.lit = s.recent.idx
            assert p.rt.eval("H.tr[1].sends[H.lit+1]==H.created")
            if case == "later":
                p.rt.execute("H.replaceEdge()")
                step()
                assert s.recent is None
        else:
            assert s.recent is None and work.msg == "CHECK SEND / UNDO"

    # The target can vanish in a redraw. Keep the preview's channel change
    # and do not ask the host for a deleted handle's GUID.
    fresh()
    p.rt.execute("""
        local r,w=reaper,H.work
        local dst=H.tr[2]
        local refresh,id=r.UpdateArrange,r.GetTrackGUID
        function r.UpdateArrange()
          r.DeleteTrack(dst)
          r.GetTrackGUID=function(t)
            assert(t~=dst,"read after target removal")
            return id(t)
          end
        end
        local res=w:confirmRoutePlan(w:newRoutePlan("sidechain",H.tr[1],dst))
        r.UpdateArrange,r.GetTrackGUID=refresh,id
        assert(res and res.index==nil and res.addChannels==2 and H.undo==1)
    """)

    # Recording and automation can start inside a host setter. An external
    # return path may roll back our edge, but must survive that rollback.
    p.rt.execute("""
        local r,w=reaper,H.work
        local track,send=r.SetMediaTrackInfo_Value,r.SetTrackSendInfo_Value
        for _,stage in ipairs({"I_NCHAN","I_DSTCHAN"}) do
          for _,evt in ipairs({"read","record","source","destination","feedback"}) do
            H.fresh();w.lock=nil
            local a,b=H.tr[1],H.tr[2]
            local mapping=stage=="I_DSTCHAN"
            if mapping then b.I_NCHAN=4 end
            local plan=w:newRoutePlan("sidechain",a,b)
            local at
            local function interrupt(key)
              if at or key~=stage then return end
              if evt=="record" then H.ps=5
              elseif evt=="source" then a.I_AUTOMODE=3
              elseif evt=="destination" then b.I_AUTOMODE=4
              elseif evt=="read" then a.I_AUTOMODE,H.globalAuto=3,1
              else H.addSend(2,1,{vol=.375,pan=.25}) end
              at=#H.log
            end
            function r.SetMediaTrackInfo_Value(t,k,v)
              local ok=track(t,k,v);interrupt(k);return ok
            end
            function r.SetTrackSendInfo_Value(t,c,i,k,v)
              local ok=send(t,c,i,k,v);interrupt(k);return ok
            end
            local res,why=w:confirmRoutePlan(plan)
            r.SetMediaTrackInfo_Value,r.SetTrackSendInfo_Value=track,send
            assert(at)
            if evt=="read" then
              assert(res and H.undo==1 and #a.sends==1 and a.sends[1].dstchan==2)
            else
              assert(not res and why)
              for i=at+1,#H.log do
                local op=H.log[i].op
                assert(evt=="feedback" and (op=="removeSend" or op=="setChannel"),op)
              end
              if evt=="feedback" then
                local back=b.sends[1]
                assert(#b.sends==1 and back.dest==a and back.vol==.375 and back.pan==.25)
                assert(#a.sends==0 and H.undo==0 and b.I_NCHAN==(mapping and 4 or 2))
              else
                assert(H.undo==1 and #a.sends==(mapping and 1 or 0) and b.I_NCHAN==4)
                assert(why=="SEND CLEANUP INCOMPLETE")
              end
            end
          end
        end
    """)

    # ---- E. Failure rollback: no half-created tracks/channels/sends ----
    fresh()
    u = h.undo

    def open_sidechain():
        click(sidechain_x, btn_y)
        assert s.plan is not None

    def expect_side_fail(flag, value, msg, op=None):
        p.rt.execute(f"H.fail.{flag}={value}")
        open_sidechain()
        click(*confirm_xy)
        assert work.msg == msg, (work.msg, msg)
        t1, t2 = h.tr[1], h.tr[2]
        assert len(h.tr) == 4 and t2.I_NCHAN == 2 and len(t1.sends) == 0
        assert t1.B_MAINSEND == 1 and t2.B_MAINSEND == 1
        assert h.undo == u and s.plan is not None
        if op:
            assert any(h.log[i].op == op for i in range(1, len(h.log) + 1)), op
        step(sidechain_x, btn_y, 0, ch=27)
        assert s.plan is None
        p.rt.execute(f"H.fail.{flag}=nil; H.clearPending()")
        step()

    expect_side_fail("chan", "true", "CHANNEL WRITE FAILED", "setChannelRejected")
    expect_side_fail("chanNoop", "true", "CHANNEL WRITE FAILED", "setChannelNoop")
    expect_side_fail("createSend", "'fail'", "SEND FAILED", "createSendRejected")
    expect_side_fail("createSend", "'noop'", "SEND FAILED")
    expect_side_fail("setSend", "'I_SRCCHAN'", "SEND MAPPING FAILED", "setSendRejected")
    expect_side_fail("setSend", "'I_DSTCHAN'", "SEND MAPPING FAILED", "setSendRejected")
    expect_side_fail("setSendNoop", "'I_DSTCHAN'", "SEND MAPPING FAILED", "setSendNoop")
    expect_side_fail("setSend", "'I_MIDIFLAGS'", "SEND MAPPING FAILED")
    expect_side_fail("setSend", "'I_SENDMODE'", "SEND MODE FAILED", "setSendRejected")
    # After rollbacks the same plan can be retried and succeeds once.
    p.rt.execute("H.log={}")
    open_sidechain()
    click(*confirm_xy)
    assert s.plan is None and work.msg == "SEND > TR 02 CH 3/4 / FX RACK / RIGHT-CLICK FX NAME"
    assert h.tr[2].I_NCHAN == 4 and len(h.tr[1].sends) == 1 and h.undo == u + 1
    p.rt.execute("H.undoLast()")
    step()
    assert h.tr[2].I_NCHAN == 2 and len(h.tr[1].sends) == 0

    # Failed mapping restores channels only after removing the created send.
    fresh()
    p.rt.execute("H.fail.setSend='I_DSTCHAN'")
    click(sidechain_x, btn_y)
    click(*confirm_xy)
    ops = [h.log[i].op for i in range(1, len(h.log) + 1)]
    assert work.msg == "SEND MAPPING FAILED" and len(h.tr[1].sends) == 0 and h.tr[2].I_NCHAN == 2
    assert ops.index("removeSend") > ops.index("setChannel")
    assert ops[-1] == "setChannel" and h.log[len(h.log)].v == 2
    assert h.undo == 0
    step(sidechain_x, btn_y, 0, ch=27)

    # A live send still needs its destination channels if cleanup fails.
    fresh()
    p.rt.execute("H.fail.setSend='I_MIDIFLAGS';H.fail.removeSend=true")
    open_sidechain()
    click(*confirm_xy)
    assert work.msg == "SEND CLEANUP INCOMPLETE" and h.undo == 1
    assert len(h.tr[1].sends) == 1 and h.tr[2].I_NCHAN == 4
    p.rt.execute("H.undoLast()")
    step(sidechain_x, btn_y, 0, ch=27)
    assert len(h.tr[1].sends) == 0 and h.tr[2].I_NCHAN == 2

    # If the host leaves a widened bus or an orphan return, preserve an
    # undo point. A cleanup attempt by itself is not proof of restoration.
    for side, failure in ((True, "H.fail.setSend='I_DSTCHAN';H.fail.restore=true"),
                          (False, "H.fail.name=true;H.fail.delete=true")):
        fresh()
        p.rt.execute(failure)
        click(sidechain_x if side else return_x, btn_y)
        click(*confirm_xy)
        assert work.msg == "SEND CLEANUP INCOMPLETE" and h.undo == 1
        assert not len(h.tr[1].sends)
        assert h.tr[2].I_NCHAN == (4 if side else 2) and len(h.tr) == (4 if side else 5)
        p.rt.execute("H.undoLast()")
        step(sidechain_x, btn_y, 0, ch=27)
        assert h.tr[2].I_NCHAN == 2 and len(h.tr) == 4

    # New FX return track failures remove the created track and send.
    fresh()

    def expect_return_fail(flag, value, msg, ops_wanted):
        p.rt.execute(f"H.log={{}}; H.fail.{flag}={value}")
        click(return_x, btn_y)
        click(*confirm_xy)
        assert work.msg == msg, (work.msg, msg)
        assert len(h.tr) == 4 and len(h.tr[1].sends) == 0 and h.undo == 0
        assert h.tr[1].B_MAINSEND == 1
        ops = [h.log[i].op for i in range(1, len(h.log) + 1)]
        for o in ops_wanted:
            assert o in ops, (o, ops)
        if "deleteTrack" in ops_wanted:
            assert ops.index("deleteTrack") > ops.index("insertTrack")
        if "removeSend" in ops_wanted:
            assert ops.index("deleteTrack") > ops.index("removeSend")
        assert s.plan is not None
        step(return_x, btn_y, 0, ch=27)
        assert s.plan is None
        p.rt.execute(f"H.fail.{flag}=nil; H.clearPending()")
        step()

    expect_return_fail("insert", "'noop'", "TRACK CREATE FAILED", ["insertNoop"])
    expect_return_fail("output", "true", "RETURN OUTPUT FAILED", ["insertTrack", "deleteTrack"])
    expect_return_fail("name", "true", "TRACK NAME FAILED", ["insertTrack", "setNameRejected", "deleteTrack"])
    expect_return_fail("createSend", "'fail'", "SEND FAILED",
                       ["insertTrack", "createSendRejected", "deleteTrack"])
    expect_return_fail("setSend", "'I_DSTCHAN'", "SEND MAPPING FAILED",
                       ["insertTrack", "createSend", "removeSend", "deleteTrack"])
    # Clean retry after failures still works and undo restores track count.
    click(return_x, btn_y)
    click(*confirm_xy)
    assert work.msg == "FX RETURN CREATED" and len(h.tr) == 5 and h.undo == 1
    p.rt.execute("H.undoLast()")
    step()
    assert len(h.tr) == 4 and len(h.tr[1].sends) == 0

    # Failure can coincide with a hand edit or an unrelated new connection.
    # Remove our route only. The new track or channels are now in use.
    p.rt.execute("""
        local r,w=reaper,H.work
        local set=r.SetTrackSendInfo_Value
        for _,event in ipairs({"rename","gain","receive","fx","input","output"}) do
          H.fresh();w.lock=nil;H.fail.setSend="I_DSTCHAN"
          local a,b=H.tr[1],H.tr[2]
          local side=event=="input" or event=="output"
          local plan=side and w:newRoutePlan("sidechain",a,b)
            or w:newRoutePlan("return",a,nil,{newTrack=true})
          local edited,edge
          function r.SetTrackSendInfo_Value(t,c,i,k,v)
            if k=="I_DSTCHAN" then
              edited=side and b or H.tr[5]
              if event=="rename" then edited.name="manual"
              elseif event=="gain" then edited.D_VOL=.37
              elseif event=="fx" then edited.fx=1
              elseif event=="receive" then edge=H.addSend(2,5,{vol=.37})
              elseif event=="input" then edge=H.addSend(3,2,{vol=.37,dstchan=2})
              else edge=H.addSend(2,3,{vol=.37,srcchan=2}) end
            end
            return set(t,c,i,k,v)
          end
          local ok,err=w:confirmRoutePlan(plan)
          r.SetTrackSendInfo_Value=set
          assert(not ok and err=="SEND CLEANUP INCOMPLETE" and H.undo==1)
          assert(#a.sends==0 and edited and edited==H.tr[side and 2 or 5])
          if side then assert(b.I_NCHAN==4) end
          if edge then assert(edge.vol==.37 and H.tr[event=="input" and 3 or 2].sends[1]==edge)
          elseif event=="rename" then assert(edited.name=="manual")
          elseif event=="gain" then assert(edited.D_VOL==.37)
          else assert(edited.fx==1) end
        end
    """)

    # ---- F. Recording and automation-write guards ----
    fresh()
    click(sidechain_x, btn_y)
    h.ps = 4
    step()
    assert check(s.plan) == "RECORDING" and "BLOCKED: RECORDING" in blob()
    u = h.undo
    click(*confirm_xy)
    assert work.msg == "RECORDING" and h.undo == u
    assert len(h.tr[1].sends) == 0 and h.tr[2].I_NCHAN == 2 and len(h.log) == 0
    h.ps = 0
    step()
    assert check(s.plan) is None
    step(sidechain_x, btn_y, 0, ch=27)
    click(return_x, btn_y)
    h.ps = 4
    step()
    assert check(s.plan) == "RECORDING"
    click(*confirm_xy)
    assert work.msg == "RECORDING" and len(h.tr) == 4 and h.undo == u and len(h.log) == 0
    h.ps = 0
    step(sidechain_x, btn_y, 0, ch=27)

    fresh()
    p.rt.execute("H.tr[1].I_AUTOMODE=3")
    step()
    click(sidechain_x, btn_y)
    assert check(s.plan) == "AUTOMATION WRITE"
    click(*confirm_xy)
    assert work.msg == "AUTOMATION WRITE" and len(h.tr[1].sends) == 0 and h.undo == 0
    step(sidechain_x, btn_y, 0, ch=27)
    p.rt.execute("H.tr[1].I_AUTOMODE=0;H.tr[2].I_AUTOMODE=2")
    step()
    click(sidechain_x, btn_y)
    assert check(s.plan) == "AUTOMATION WRITE"
    click(*confirm_xy)
    assert work.msg == "AUTOMATION WRITE" and len(h.tr[1].sends) == 0 and h.undo == 0
    step(sidechain_x, btn_y, 0, ch=27)
    p.rt.execute("H.tr[2].I_AUTOMODE=0")
    h.globalAuto = 3
    step()
    click(return_x, btn_y)
    assert check(s.plan) == "AUTOMATION WRITE"
    click(*confirm_xy)
    assert work.msg == "AUTOMATION WRITE" and len(h.tr) == 4 and h.undo == 0
    step(sidechain_x, btn_y, 0, ch=27)
    # Global read override disables track write modes, matching R01.
    p.rt.execute("H.tr[2].I_AUTOMODE=4")
    h.globalAuto = 1
    step()
    click(sidechain_x, btn_y)
    assert check(s.plan) is None
    click(*cancel_xy)
    h.globalAuto = -1
    p.rt.execute("H.tr[2].I_AUTOMODE=0")
    step()

    # ---- G. PIN and existing interactions stay intact ----
    fresh()
    p.rt.execute("H.work:pin(H.tr[2])")
    step()
    assert work.lock == "T2"
    click(sidechain_x, btn_y)
    assert s.plan.srcId == "T2" and s.plan.dstId == "T1"
    assert h.sel.id == "T1"
    step(sidechain_x, btn_y, 0, ch=27)
    assert s.plan is None and work.lock == "T2"
    p.rt.execute("H.work:pin(H.tr[2]);H.r=H.work:routingCancel(H.work)")
    step()
    assert work.lock is None and h.r is False

    # ---- H. Track roles and routes distinguish sidechain / return / bus ----
    fresh()
    p.rt.execute("""
      H.addSend(1,3,{})                 -- T1 -> T3 normal
      H.addSend(1,4,{})                 -- T1 -> T4 normal
      H.addSend(2,3,{dstchan=2})        -- T2 -> T3 sidechain 3/4
      H.addSend(2,4,{dstchan=2})        -- T2 -> T4 sidechain 3/4
      H.addSend(4,2,{dstchan=2})        -- T4 -> T2 sidechain only
      H.addSend(4,3,{})                 -- T4 -> T3 normal (T4 = bus)
    """)
    step()
    t1, t2, t3, t4 = h.tr[1], h.tr[2], h.tr[3], h.tr[4]
    assert work.trackRoleOf(work, t1) == "SOURCE"
    # Sidechain-only receives do not turn a source into a return or bus.
    assert work.trackRoleOf(work, t2) == "SOURCE"
    # Normal receives without sends are an FX return; with sends they are a bus.
    assert work.trackRoleOf(work, t3) == "RETURN"
    assert work.trackRoleOf(work, t4) == "BUS"
    # T1 sends to RETURN and BUS destinations.
    p.rt.execute("H.entry={tr=H.tr[1],folder=false}")
    r1 = work.trackRouteList(work, h.entry)
    kinds1 = [r1[i].kind for i in range(1, len(r1) + 1)]
    assert kinds1 == ["TO RETURN", "TO BUS"], kinds1
    labels1 = [str(r1[i].label) for i in range(1, len(r1) + 1)]
    assert any(l.startswith("TO RETURN") and "BUS A" in l for l in labels1)
    # T2 sends two sidechain 3/4 routes; its own sidechain receive stays SOURCE.
    p.rt.execute("H.entry={tr=H.tr[2],folder=false}")
    r2 = work.trackRouteList(work, h.entry)
    kinds2 = [r2[i].kind for i in range(1, len(r2) + 1)]
    assert kinds2 == ["IN SC", "TO SC", "TO SC"], kinds2
    assert any("TO SC" in str(r2[i].label) for i in range(1, len(r2) + 1))
    # T3 receives ordinary and sidechain routes from several tracks.
    p.rt.execute("H.entry={tr=H.tr[3],folder=false}")
    r3 = work.trackRouteList(work, h.entry)
    kinds3 = [r3[i].kind for i in range(1, len(r3) + 1)]
    assert kinds3 == ["IN", "IN SC", "IN"], kinds3
    labels3 = [str(r3[i].label) for i in range(1, len(r3) + 1)]
    assert any(l.startswith("IN SC") for l in labels3)
    assert any(l.startswith("IN ") and "KICK" in l for l in labels3)
    # Muted sidechain keeps the MUTE marker and sidechain tag.
    p.rt.execute("H.tr[2].sends[1].mute=1;H.version=H.version+1")
    step()
    p.rt.execute("H.entry={tr=H.tr[2],folder=false}")
    r2 = work.trackRouteList(work, h.entry)
    assert r2[2].kind == "TO SC (MUTE)"
    # A created FX return track gets RETURN role and normal IN routes.
    click(return_x, btn_y)
    click(*confirm_xy)
    ret = h.tr[5]
    assert work.trackRoleOf(work, ret) == "RETURN"
    p.rt.execute("H.entry={tr=H.tr[5],folder=false}")
    rr = work.trackRouteList(work, h.entry)
    assert len(rr) == 1 and rr[1].kind == "IN" and rr[1].track.id == "T1"

    print("OK", "Retina" if ratio == 2 else "1x",
          "R02 preview, sidechain 3/4 + main 1/2, FX return, duplicates, feedback, rollback, undo, guards, routes")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        entry = "last_draw = reaper.time_precise()\nloop()"
        script = Path(tmp) / build_panel.SCRIPT
        code = build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry)
        script.write_text(code, encoding="utf-8")
        for ratio in (1, 2):
            exercise(script, ratio)
