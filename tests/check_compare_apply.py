"""M03 replacement strategies, transient alignment, tempo sync, temporary loop
and safe APPLY/undo. Uses the real assembled panel with a deterministic mock
of REAPER item/take/TimeMap/peaks/undo/trial APIs; no audio device or files.
"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

FILES = ["A.wav", "B.wav", "Early.wav", "NoTone.wav", "NoWave.wav", "Tiny.wav", "Plain_Loop.wav"]

MOCK = r"""
local r=reaper
H.project,H.version,H.ext,H.global="A",0,{A={},B={}},{}
H.sel=1 H.exists=true H.ps=0 H.pos=0 H.projlen=60 H.seq=0 H.trial=nil H.restored=0
H.offline={} H.nowave={} H.freed=0 H.sourceSets=0
H.writes=0 H.infoWrites={} H.takeWrites={} H.takeNameWrites={}
H.projectWrites=0 H.loopWrites=0 H.repeatWrites=0
H.ranges={A={a=1,b=3,on=0},B={a=20,b=22,on=1}}
H.undoOpen=false H.undoSnap=nil H.undoAvail=nil H.undoCount=0 H.undoLabels={}
H.undoRuns=0 H.sourceFail=nil H.globalAuto=-1 H.stretch=true
H.alignCalls={} H.deltaUs=0 H.rateQ=100000 H.preserve=1 H.alignFail=nil
H.trim=nil H.trimCalls={} H.levelCalls=0 H.levelLog={}
H.bpm=150 H.tsnum=4 H.tsden=4 H.tempoAt=nil H.meterPeak=0
H.tr={{ID="a",name="KICK",IP_TRACKNUMBER=1,I_FXEN=1,D_VOL=1,I_AUTOMODE=0}}
local function seekWave(lead,amp)
  amp=amp or 0.8
  return function(col) return (col>lead and col<=lead+4) and amp or 0 end
end
local function flatWave()
  return function() return 0 end
end
H.files={
  ["C:/Lib/A.wav"]={dur=2.0,level=-6.0206,wave=seekWave(32)},
  ["C:/Lib/B.wav"]={dur=4.0,level=5.9794,wave=seekWave(64)},
  ["C:/Lib/Early.wav"]={dur=2.0,level=-6.0206,wave=seekWave(0)},
  ["C:/Lib/NoTone.wav"]={dur=1.0,level=-6.0206,wave=flatWave()},
  ["C:/Lib/NoWave.wav"]={dur=2.0,level=-6.0206},
  ["C:/Lib/Tiny.wav"]={dur=0.02,level=-6.0206,wave=seekWave(1)},
  ["C:/Lib/Plain_Loop.wav"]={dur=2.0,level=-6.0206,wave=seekWave(32)},
}
function r.GetOS() return "Win64" end
function r.GetSelectedTrack() return H.tr[H.sel] end
function r.GetTrack(p,i) return H.tr[i+1] end
function r.GetTrackGUID(t) return t and t.ID or "tr" end
function r.ValidatePtr2(p,t,typ)
  if typ=="ReaProject*" then return t=="A" or t=="B" or t==H.project end
  return type(t)=="table"
end
function r.ValidatePtr() return true end
function r.GetSetMediaTrackInfo_String(t) return true,t and t.name or "TRACK" end
function r.SetOnlyTrackSelected(t) H.sel=t==H.tr[1] and 1 or 2 end
function r.IsTrackSelected(t) return t==H.tr[1] end
function r.CountTracks() return #H.tr end
function r.GetMediaTrackInfo_Value(t,k) return t and t[k] or 0 end
function r.SetMediaTrackInfo_Value(t,k,v) t[k]=v end
function r.GetMasterTrack() return {master=true} end
function r.GetTrackNumSends() return 0 end
function r.TrackFX_GetCount() return 0 end
function r.TrackFX_GetEnabled() return true end
function r.TrackFX_GetFXName() return true,"" end
function r.TrackFX_GetOffline() return false end
function r.TrackList_AdjustWindows() end
function r.SetCurrentBPM() end
function r.GetToggleCommandState() return 0 end
function r.GetToggleCommandStateEx() return 0 end
function r.ReverseNamedCommandLookup() end
function r.NamedCommandLookup() return 0 end
function r.kbd_getTextFromCmd(id) return "Main "..id end
function r.GetExtState(s,k) return H.global[k] or "" end
function r.SetExtState(s,k,v) H.global[k]=v end
function r.DeleteExtState(s,k) H.global[k]=nil end
function r.EnumProjects() return H.project end
function r.GetProjectStateChangeCount() return H.version end
function r.SetProjExtState(p,s,k,v)
  H.projectWrites=H.projectWrites+1
  H.ext[H.project][k]=(v~="" and v or nil);H.version=H.version+1
end
function r.GetProjExtState(p,s,k) local v=H.ext[H.project][k];return v and 1 or 0,v or "" end
function r.EnumProjExtState(p,s,i) for k,v in pairs(H.ext[H.project]) do if i==0 then return true,k,v end;i=i-1 end;return false end
local function rangeFor(p) return H.ranges[(p=="A" or p=="B") and p or H.project] end
function r.GetSet_LoopTimeRange2(p,set,loop,a,b)
  assert(loop)
  local rg=rangeFor(p)
  if set then H.loopWrites=H.loopWrites+1;rg.a=a;rg.b=b end
  return rg.a,rg.b
end
function r.GetSetRepeatEx(p,v)
  local rg=rangeFor(p)
  if v>=0 then H.repeatWrites=H.repeatWrites+1;rg.on=v end
  return rg.on
end
function r.TimeMap_GetTimeSigAtTime(p,t) return H.tsnum,H.tsden,(H.tempoAt and H.tempoAt(t) or H.bpm) end
function r.TimeMap2_timeToQN(p,t) return t*(H.tempoAt and H.tempoAt(t) or H.bpm)/60 end
function r.TimeMap2_timeToBeats(p,t) return 0,math.floor(math.max(0,t or 0)/2),4,0,4 end
function r.TimeMap_GetMeasureInfo(p,i) return math.max(0,i or 0)*2 end
function r.Master_GetTempo() return H.bpm end
function r.GetCursorPosition() return H.pos end
function r.GetPlayPosition() return H.pos end
function r.GetPlayState() return H.ps end
function r.SetEditCurPos(t) H.pos=t end
function r.GetProjectLength() return H.projlen end
function r.GetGlobalAutomationOverride() return H.globalAuto end
function r.GetMediaItem_Track(it) return H.tr[1] end
function r.Track_GetPeakInfo(tr,ch) return H.meterPeak or 0 end
-- Undo mock: snapshots the single item/take table at Begin and commits only
-- the explicit replacement block. H.undo() restores that snapshot.
function H.copy(t) local o={} for k,v in pairs(t) do o[k]=v end return o end
function r.Undo_BeginBlock2(p)
  assert(not H.trial)
  H.undoOpen=true;H.undoSnap=H.copy(H.item)
end
function r.Undo_EndBlock2(p,label,flag)
  assert(H.undoOpen);H.undoOpen=false
  H.undoFlag=flag
  H.undoCount=H.undoCount+1;H.undoLabels[#H.undoLabels+1]=tostring(label or "")
  if flag==4 and label and tostring(label):find("Replace") then H.undoAvail=H.undoSnap end
  H.undoSnap=nil
end
function H.undo()
  assert(H.undoAvail,"no undo snapshot")
  for k in pairs(H.item) do H.item[k]=nil end
  for k,v in pairs(H.undoAvail) do H.item[k]=v end
  H.undoAvail=nil;H.undoRuns=H.undoRuns+1
end
local function readFault(key)
  if H.undoOpen and H.fault==key and not H.thrown then
    H.thrown=true;error("APPLY mock "..key)
  end
end
function r.GetMediaItemInfo_Value(it,k) return it[k] or 0 end
function r.GetMediaItemTakeInfo_Value(it,k)
  if k=="D_PLAYRATE" then
    readFault("readRate")
    if #H.takeWrites>1 then readFault("readAfterRate") end
  end
  return it[k] or 0
end
function r.SetMediaItemInfo_Value(it,k,v)
  if H.fault==k or H.fault=="reverse" then return true end -- acknowledged but unchanged
  if k=="D_LENGTH" and H.undoOpen and not H.lengthHit then
    H.lengthHit=true
    if H.fault=="permission" then H.tr[1].I_AUTOMODE=3;return false end
    if H.fault=="external" or H.fault=="late" then
      it.D_PITCH=5
      if H.fault=="external" then return false end
    end
  end
  H.writes=H.writes+1;H.infoWrites[#H.infoWrites+1]={key=k,value=v};it[k]=v
  readFault("throwAfterWrite")
  return true
end
function r.SetMediaItemTakeInfo_Value(it,k,v)
  if H.fault==k then return k~="D_PLAYRATE" end
  H.writes=H.writes+1;H.takeWrites[#H.takeWrites+1]={key=k,value=v};it[k]=v
  return true
end
function r.GetSetMediaItemTakeInfo_String(it,k,v,set)
  if not set then
    if H.disposed and H.fault=="beforeName" then error("APPLY snapshot") end
    readFault("readName")
    if #H.takeNameWrites>0 then readFault("readAfterName") end
  end
  if set and H.fault~=k then H.writes=H.writes+1;H.takeNameWrites[#H.takeNameWrites+1]=v;it.takeName=v end
  return true,it.takeName or ""
end
function r.GetTakeName(t) return t.takeName or "Take" end
function r.CountSelectedMediaItems() return H.item and (H.selCount or 1) or 0 end
function r.GetSelectedMediaItem(p,i) return H.item end
function r.GetActiveTake(it) return it end
function r.TakeIsMIDI() return false end
function r.GetMediaItemTake_Source(it)
  readFault("readSource")
  if H.sourceSets>0 then readFault("readAfterSource") end
  if H.undoOpen and H.sourceSets>0 and H.fault=="unknown" then error("cannot establish source ownership") end
  return it.file
end
function r.SetMediaItemTake_Source(it,s)
  H.sourceSets=H.sourceSets+1
  if H.fault=="unchanged" then return true end
  if H.sourceFail or H.fault=="reverse" and s=="C:/Lib/A.wav" then return false end
  assert(not H.disposed or not H.disposed[s],"reattaching a destroyed source")
  it.file=s;return H.fault~="falseAfterWrite"
end
function r.UpdateItemInProject() readFault("update") end
function r.UpdateArrange() end
function r.UpdateTimeline() end
function r.GetTakeNumStretchMarkers(it) return it.stretch or 0 end
function r.EnumProjectMarkers3() return 0 end
function r.CountProjectMarkers() return 0,0 end
function r.CountTempoTimeSigMarkers() return 0 end
function r.file_exists(path) return not H.offline[path] and H.files[path]~=nil end
function r.GetMediaSourceFileName(src) return src end
function r.GetMediaSourceParent() end
function r.GetMediaSourceNumChannels(src) return 2 end
function r.GetMediaSourceSampleRate(src) return 48000 end
function r.GetMediaSourceLength(src)
  local f=H.files[src]
  if not f or f.unsupported then return 0,false end
  return f.dur,false
end
function r.PCM_Source_CreateFromFile(path)
  if H.offline[path] or not H.files[path] then return nil end
  return path
end
function r.PCM_Source_Destroy(src)
  if H.disposed then
    if src==H.item.file or H.disposed[src] then H.invalidDestroy=true end
    assert(src~=H.item.file and not H.disposed[src],"destroying an attached or released source")
    H.disposed[src]=true
  end
  H.freed=H.freed+1
end
function r.PCM_Source_GetPeaks(src,rate,at,ch,n,other,buf)
  assert(ch==2 and (at==0 or rate==48000))
  local f=H.files[src]
  if not f or not f.wave or H.nowave[src] then return 0 end
  if rate==48000 then
    local frame=math.floor(at*rate+.5)
    for i=0,n-1 do
      local v=f.wave(1+math.floor((frame+i)*256/(rate*f.dur))) or 0
      buf[i*2+1]=v;buf[i*2+2]=v;buf[n*2+i*2+1]=v;buf[n*2+i*2+2]=v
    end
    return n
  end
  if n~=256 then return 0 end
  for i=0,n-1 do
    local v=f.wave(i+1) or 0
    buf[i*2+1]=v;buf[i*2+2]=v;buf[n*2+i*2+1]=v;buf[n*2+i*2+2]=v
  end
  return n
end
function r.PCM_Source_BuildPeaks() return 0 end
function r.MarineDeck_Audition() return -1 end
function r.MarineDeck_AuditionEx() return -1 end
function r.MarineDeck_AuditionInfo() return H.stretch and 1 or 0 end
-- Trial: one live token; trim and affine map belong to that Trial only.
function r.MarineDeck_Compare(file,token,op)
  if op==0 then
    if token~=H.seq then return -1 end
    if not H.trial then return 0 end
    if H.restoreFail then return -1 end
    H.trial=nil;H.trim=nil;H.restored=H.restored+1;return 0
  end
  if op==2 then return H.trial and token==H.seq and token or -1 end
  if op==1 then
    if H.compareFail then return -1 end
    if token~=0 and (not H.trial or token~=H.seq) then return -1 end
    if H.offline[file] or not H.files[file] then return -1 end
    H.seq=H.seq+1;H.trial=file;H.trim=nil;H.deltaUs=0;H.rateQ=100000;H.preserve=1
    return H.seq
  end
  return -1
end
function r.MarineDeck_CompareAlign(token,deltaUs,rateQ,preserve)
  H.alignCalls[#H.alignCalls+1]={token=token,deltaUs=deltaUs,rateQ=rateQ,preserve=preserve}
  if H.alignFail then return -32768 end
  if not H.trial or token~=H.seq then return -32768 end
  H.deltaUs,H.rateQ,H.preserve=deltaUs,rateQ,preserve
  return 0
end
H.CompareAlign=r.MarineDeck_CompareAlign
function H.enableTransAlign()
  function r.MarineDeck_CompareAlign(token,delta,rate,flags)
    if token==0 and delta==0 and rate==0 and flags==512 then return 1 end
    return H.CompareAlign(token,delta,rate,flags)
  end
end
function H.enableSyncAlign()
  function r.MarineDeck_CompareAlign(token,delta,rate,flags)
    if token==0 and delta==0 and rate==0 and flags==256 then return 1 end
    return H.CompareAlign(token,delta,rate,flags)
  end
end
function r.MarineDeck_CompareLevel(path,startMs,windowMs)
  H.levelCalls=H.levelCalls+1
  H.levelLog[#H.levelLog+1]={path=path,start=startMs,window=windowMs}
  if H.levelFailPaths and H.levelFailPaths[path] then return -32768 end
  local f=H.files[path]
  if not f or f.level==nil then return -32768 end
  if startMs<0 or windowMs<=0 or startMs/1000>=(f.dur or 1) then return -32768 end
  if f.level=="silent" then return -32767 end
  return math.floor(f.level*100+.5)
end
function r.MarineDeck_CompareTrim(token,centi)
  H.trimCalls[#H.trimCalls+1]={token=token,centi=centi}
  if not H.trial or token~=H.seq then return -32768 end
  if centi<-4800 then centi=-4800 elseif centi>1200 then centi=1200 end
  H.trim=centi;return centi
end
function r.GetUserInputs() return true,H.text or "" end
function r.MB() end
function gfx.showmenu(items) H.menu=items;return H.response or 0 end
function r.atexit(f) H.exit=f end
function r.GetResourcePath() return "MARINE" end
H.theme="MarinePocketStage.ReaperThemeZip"
function r.GetLastColorThemeFile() return H.theme end
function r.OpenColorThemeFile(path) H.theme=path end
"""

# Values in the item/take table (the mock shares one table like REAPER's
# per-item/take fields addressed through their own API calls).
ITEM = {
    "file": "C:/Lib/A.wav", "C_LOCK": 0, "D_POSITION": 10.0, "D_LENGTH": 2.0,
    "D_STARTOFFS": 0.03, "D_PLAYRATE": 1.0, "B_PPITCH": 1, "D_PITCH": 0,
    "B_LOOPSRC": 0, "D_VOL": 0.5, "D_FADEINLEN": 0.05, "D_FADEOUTLEN": 0.12,
    "AUTO_FADEIN": 1, "AUTO_FADEOUT": 1, "takeName": "A take", "stretch": 0,
}


def exercise(script):
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    h = p.H
    step_ = p.step

    def lua(code):
        p.rt.execute(code)

    def val(expr):
        return p.rt.eval("function() return " + expr + " end")()

    def step(mx=-200, my=-200, cap=0, dt=.08):
        p.set_state(mx=mx, my=my, cap=cap)
        step_(dt)
        assert not h.err, h.err

    def refresh(dt=.08):
        lua("if H.work then H.work.rackNext=nil end")
        step(dt=dt)

    def point(x, y):
        sx, sy = p.rt.eval("function(x,y) return H.fit:point(x,y) end")(x, y)
        assert sx > 0 and sy > 0, (x, y, sx, sy)
        return sx, sy

    def click(x, y, cap=1):
        sx, sy = point(x, y)
        step(sx, sy, cap)
        step(sx, sy, 0)

    step()
    step()

    def texts():
        rt = h.work.rackText
        if rt is None:
            return []
        return [(str(a[1]), float(a[2]), float(a[3]), float(a[4]), float(a[5]), float(a[6]))
                for a in rt.values()]

    def all_text():
        return [row[0] for row in texts()]

    def has(text):
        return any(text in s for s in all_text())

    def click_text(name, ymin=0, ymax=400, right=False):
        refresh()
        for s, x, y, w, hh, sz in texts():
            if s == name and ymin <= y <= ymax:
                click(x + w / 2, y + hh / 2, cap=2 if right else 1)
                refresh()
                return
        raise AssertionError((name, ymin, ymax, all_text()))

    def bar(name):
        click_text(name, 295, 353)

    def mode_click(name):
        click_text(name, 325, 353)

    def sample_view():
        lua("""
          local w=H.work
          w:cancelMix()
          w:stopSample(true)
          w:sampleHistory()
          w.fileOpen=true;w.sampleWide=true;w.page="VU"
          w.directory="C:/Lib/"
          w.fileDeep=false;w.scan=nil;w.searchBusy=nil;w.starSamples=false;w.rootClosed=false
          w.fileQuery="";w.fileCategory=nil;w.fileKind=nil;w.fileType=nil
          w.offsets={0,0,0}
          w.files={}
          w.fileRows={}
          for _,n in ipairs({""" + ",".join('"%s"' % n for n in FILES) + """}) do
            w.fileRows[#w.fileRows+1]={path="C:/Lib/"..n,name=n,category="OTHER",kind="ONE SHOT",type="WAV",depth=0}
          end
          w.sample=nil;w.sampleRow=nil
          w.metaCache={};w.metaFix={};w.metaFixPages=0
          w.metaCache["C:/Lib/B.wav"]={bpm=120,bars=2,keyText="C",source={},confidence={},manual={}}
          w.metaCache["C:/Lib/Plain_Loop.wav"]={source={},confidence={},manual={}}
          H.project="A";H.ps=0;H.pos=0;H.offline={};H.nowave={};H.global={}
          H.compareFail=nil;H.restoreFail=nil;H.levelFailPaths=nil;H.sourceFail=nil
          H.trim=nil;H.trimCalls={};H.levelCalls=0;H.levelLog={}
          H.writes=0;H.infoWrites={};H.takeWrites={};H.takeNameWrites={}
          H.projectWrites=0;H.loopWrites=0;H.repeatWrites=0;H.freed=0;H.sourceSets=0
          H.alignCalls={};H.deltaUs=0;H.rateQ=100000;H.preserve=1;H.alignFail=nil
          H.undoCount=0;H.undoLabels={};H.undoAvail=nil;H.undoRuns=0;H.undoOpen=false
          H.globalAuto=-1;H.stretch=true;H.bpm=150;H.tsnum=4;H.tsden=4;H.tempoAt=nil
          H.tr[1].I_AUTOMODE=0
          reaper.MarineDeck_CompareAlign=H.CompareAlign
          H.ranges={A={a=1,b=3,on=0},B={a=20,b=22,on=1}}
        """)
        lua("H.item={" + ",".join('%s=%s' % (
            k, ('"%s"' % v.replace('\\', '\\\\').replace('"', '\\"')
                if isinstance(v, str) else str(v))) for k, v in ITEM.items()) + "}")
        refresh()

    def rng(proj="A"):
        return val("string.format('%%.6f,%%0.6f,%%d', H.ranges['%s'].a, H.ranges['%s'].b, H.ranges['%s'].on)" % (proj, proj, proj))

    def expect_rng(proj, a, b, on):
        got = [float(x) for x in rng(proj).split(",")]
        assert abs(got[0] - a) < 1e-6 and abs(got[1] - b) < 1e-6 and int(got[2]) == on, (proj, got, (a, b, on))

    def select_row(i):
        lua(f"H.work:selectSample(H.work.fileRows[{i}])")

    def start_mix(row=None):
        if row is not None:
            select_row(row)
        refresh()
        bar("IN MIX")
        assert val("H.work.compare~=nil"), val("H.work.msg")

    def play_b():
        bar("B")
        assert val("H.compare.token") or val("H.work.compare.token")

    def wkeys(expr):
        joined = str(val("(function() local t={} for _,w in ipairs(" + expr +
                         ") do t[#t+1]=w.key end return table.concat(t,',') end)()"))
        return [k for k in joined.split(",") if k]

    def no_volume_write():
        keys = wkeys("H.infoWrites") + wkeys("H.takeWrites")
        assert not any(("VOL" in k) or ("GAIN" in k) for k in keys), keys

    # ------------------------------------------------------------------ 1
    # Default KEEP, explicit loop of the selected item span, MATCH writes no
    # gain, A/B switch keeps the item untouched, cancel restores range/repeat.
    sample_view()
    start_mix(2)  # B.wav selected -> candidate
    m = val("H.work.compare")
    assert m["mode"] == "keep" and m["plan"]["ok"] is True
    assert abs(m["plan"]["offset"] - 0.03) < 1e-9
    expect_rng("A", 10.0, 12.0, 1)  # temporary item loop
    assert val("H.ranges.A.a") == 10 and val("H.ranges.A.b") == 12 and val("H.ranges.A.on") == 1
    assert val("H.work.compare.loop.origA") == 1 and val("H.work.compare.loop.origB") == 3
    assert val("H.loopWrites") >= 1 and val("H.projectWrites") == 0
    assert has("KEEP") and has("KEEP O0.030 / LOOP"), all_text()
    assert val("H.writes") == 0 and val("H.trial") is None

    bar("B")
    assert val("H.trial") == "C:/Lib/B.wav" and val("H.work.compare.token")
    assert val("H.deltaUs") == 0 and val("H.rateQ") == 100000 and val("H.preserve") == 1
    # MATCH measured the pre-FX difference and trimmed only the audition Trial.
    assert val("H.trim") == -1200 and abs(float(val("H.work.compare.match.gainDb")) + 12.0) < 0.05
    assert val("H.item.D_VOL") == 0.5 and val("H.writes") == 0
    # KEEP playhead = take offset + elapsed * take rate.
    lua("H.ps=1;H.pos=10.05")
    refresh()
    assert abs(float(val("H.work:mixTime(H.work.compare.candidate)")) - 0.08) < 1e-6
    lua("H.ps=0")
    refresh()
    # A/B switch drops the trim and keeps the candidate and loop.
    bar("A")
    assert val("H.trial") is None and val("H.trim") is None and val("H.writes") == 0
    assert val("H.work.compare.candidate.path") == "C:/Lib/B.wav"
    expect_rng("A", 10.0, 12.0, 1)
    bar("B")
    assert val("H.trial") == "C:/Lib/B.wav" and val("H.trim") == -1200
    bar("CANCEL")
    assert val("H.work.compare") is None and val("H.trial") is None
    expect_rng("A", 1.0, 3.0, 0)
    assert val("H.item.file") == "C:/Lib/A.wav" and val("H.item.D_STARTOFFS") == 0.03
    assert val("H.writes") == 0 and val("H.projectWrites") == 0
    # KEEP APPLY swaps only the take source and one undo restores A.
    sample_view()
    start_mix(2)
    bar("B")
    assert val("H.trial") == "C:/Lib/B.wav" and val("H.trim") == -1200
    bar("APPLY")
    assert val("H.item.file") == "C:/Lib/B.wav" and abs(val("H.item.D_STARTOFFS") - 0.03) < 1e-9
    assert abs(val("H.item.D_LENGTH") - 2.0) < 1e-9 and abs(val("H.item.D_PLAYRATE") - 1.0) < 1e-9
    assert wkeys("H.infoWrites") == []
    assert wkeys("H.takeWrites") == []
    no_volume_write()
    assert val("H.undoCount") == 1 and val("H.item.D_VOL") == 0.5
    expect_rng("A", 1.0, 3.0, 0)
    lua("H.undo()")
    assert val("H.item.file") == "C:/Lib/A.wav" and val("H.item.takeName") == "A take"
    print("[KEEP]           temp loop 10-12 / repeat on; MATCH -12 dB audition only; cancel restores 1-3 / off")

    # ------------------------------------------------------------------ 2
    # TRANSIENT: original leads 0.25 s (offset 0.03), B leads 1.0 s.
    # Anchor = 0.25 - 0.03 = 0.22 s -> B offset = 1.0 - 0.22 = 0.78 s.
    sample_view()
    start_mix(2)
    mode_click("KEEP")  # cycle KEEP -> TRANS
    assert val("H.work.compare.mode") == "transient"
    pl = val("H.work.compare.plan")
    assert pl["ok"] is True and abs(pl["offset"] - 0.78) < 1e-9 and abs(pl["delta"] - 0.75) < 1e-9
    assert has("TRANS") and has("TRANS O0.780 / LOOP"), all_text()
    assert val("H.work.msg") == "TRANSIENT ALIGNED", val("H.work.msg")
    assert val("H.writes") == 0 and val("H.trial") is None
    bar("B")
    assert val("H.trial") == "C:/Lib/B.wav"
    assert val("H.deltaUs") == 750000 and val("H.rateQ") == 100000 and val("H.preserve") == 1
    # Candidate B RMS is measured from the aligned offset 0.78 s.
    lua("H.ps=1;H.pos=10.05")
    refresh()
    assert abs(float(val("H.work:mixTime(H.work.compare.candidate)")) - 0.83) < 1e-6
    assert val("H.work.compare.match.candidateStartMs") == 780
    assert val("H.work.compare.match.startMs") == 30
    assert abs(float(val("H.work.compare.match.gainDb")) + 12.0) < 0.05
    assert val("H.trim") == -1200
    lua("H.ps=0")
    refresh()
    before_vol = val("H.item.D_VOL")
    bar("APPLY")
    assert val("H.work.compare") is None and val("H.trial") is None and val("H.trim") is None
    assert val("H.item.file") == "C:/Lib/B.wav"
    assert abs(val("H.item.D_STARTOFFS") - 0.78) < 1e-9
    assert abs(val("H.item.D_PLAYRATE") - 1.0) < 1e-9
    assert abs(val("H.item.D_LENGTH") - 2.0) < 1e-9
    assert val("H.item.D_VOL") == before_vol
    assert abs(val("H.item.D_FADEINLEN") - 0.05) < 1e-9
    assert abs(val("H.item.D_FADEOUTLEN") - 0.12) < 1e-9
    assert val("H.item.AUTO_FADEIN") == 1 and val("H.item.AUTO_FADEOUT") == 1
    assert val("H.item.takeName") == "A take"
    assert val("H.undoCount") == 1 and "Replace" in val("H.undoLabels[1]")
    tk = wkeys("H.takeWrites")
    assert tk == ["D_STARTOFFS"], tk
    assert wkeys("H.infoWrites") == []
    no_volume_write()
    expect_rng("A", 1.0, 3.0, 0)  # APPLY ended compare and restored the user loop
    lua("H.undo()")
    assert val("H.item.file") == "C:/Lib/A.wav" and abs(val("H.item.D_STARTOFFS") - 0.03) < 1e-9
    assert abs(val("H.item.D_LENGTH") - 2.0) < 1e-9 and abs(val("H.item.D_PLAYRATE") - 1.0) < 1e-9
    assert val("H.item.D_VOL") == before_vol and abs(val("H.item.D_FADEOUTLEN") - 0.12) < 1e-9
    assert val("H.item.AUTO_FADEOUT") == 1 and val("H.item.takeName") == "A take"
    assert abs(val("H.item.D_POSITION") - 10.0) < 1e-9 and val("H.item.B_LOOPSRC") == 0
    print("[TRANSIENT]      A lead 0.25 s/B lead 1.0 s -> B offset 0.78 s; fades/gain preserved; undo restores A")

    # Dispatch through the real strategy key. A plain wheel, a held drag
    # and Shift+wheel over another button cannot touch the audition.
    sample_view()
    start_mix(2)
    mode_click("KEEP")
    bar("B")
    _, x, y, width, height, _ = next(row for row in texts() if row[0] == "TRANS")
    sx, sy = point(x + width / 2, y + height / 2)
    for mx, cap, wheel, delta in ((sx, 0, 120, 750000), (sx - 100, 8, 120, 750000),
                                  (sx, 8, 120, 751000), (sx, 8, -120, 750000)):
        lua(f"gfx.mouse_wheel={wheel};H.work.rackNext=nil")
        step(mx, sy, cap)
        refresh()
        assert h.deltaUs == delta and h.work.compare.mode == "transient"
        assert h.writes == h.undoCount == 0 and h.item.D_STARTOFFS == .03
    step(-200, -200, 9)
    lua("gfx.mouse_wheel=120;H.work.rackNext=nil")
    step(sx, sy, 9)
    refresh()
    assert h.deltaUs == 750000 and h.work.compare.mode == "transient"
    bar("CANCEL")
    print("[TRANS wheel]     Shift+wheel on strategy changes B by one project ms, no writes")

    # Candidate whose transient is earlier than the original anchor clamps
    # to offset 0 and clearly reports CLAMP; no negative source offset.
    sample_view()
    start_mix(2)
    mode_click("KEEP")
    lua("H.enableTransAlign(); H.work:auditionMix(H.work.fileRows[3])")  # Early.wav, transient at t=0
    refresh()
    assert val("H.work.compare.candidate.path") == "C:/Lib/Early.wav"
    pl = val("H.work.compare.plan")
    assert pl["ok"] is True and pl["offset"] == 0 and pl["clamped"] is True
    assert any("TRANS O0.000 CLAMP / LOOP" == s for s in all_text()), all_text()
    assert val("H.deltaUs") == -30000 and val("H.trial") == "C:/Lib/Early.wav"
    assert val("H.preserve") == 513
    bar("CANCEL")
    expect_rng("A", 1.0, 3.0, 0)

    # No valid transient / missing waveform are refused with a clear reason.
    sample_view()
    start_mix(2)
    mode_click("KEEP")
    lua("H.work:auditionMix(H.work.fileRows[4])")  # NoTone.wav all-zero wave
    refresh()
    assert val("H.work.compare.token") is None and val("H.trial") is None
    assert val("H.work.msg") == "NO TRANSIENT", val("H.work.msg")
    lua("H.work:auditionMix(H.work.fileRows[5])")  # NoWave.wav nil waveform
    refresh()
    assert val("H.work.msg") == "NO WAVEFORM", val("H.work.msg")
    assert val("H.work.compare.candidate.path") == "C:/Lib/B.wav"  # old candidate kept
    bar("CANCEL")

    # A has no transient inside the item (offset after the transient): the
    # item start is the anchor, so B starts at its own transient (1.0 s).
    sample_view()
    lua("H.item.D_STARTOFFS=0.3")
    start_mix(2)
    mode_click("KEEP")
    pl = val("H.work.compare.plan")
    assert pl["ok"] is True and abs(pl["offset"] - 1.0) < 1e-9 and pl["anchor"] == 0
    bar("CANCEL")
    print("[TRANSIENT edge] clamp to 0 / NO TRANSIENT / NO WAVEFORM / no transient in A -> item-start anchor")

    # ------------------------------------------------------------------ 3
    # Candidate shorter than the take offset is rejected in every strategy
    # and never replaces the previous candidate or sounds B.
    sample_view()
    start_mix(2)
    assert val("H.work.compare.candidate.path") == "C:/Lib/B.wav"
    lua("H.work:auditionMix(H.work.fileRows[6])")  # Tiny.wav 0.02 s < 0.03 offset
    refresh()
    assert val("H.work.msg") == "SHORTER THAN OFFSET", val("H.work.msg")
    assert val("H.work.compare.token") is None and val("H.trial") is None
    assert val("H.work.compare.candidate.path") == "C:/Lib/B.wav"
    bar("CANCEL")
    sample_view()
    lua("H.work.sample=H.work:readSample(H.work.fileRows[6])")  # Tiny selected before IN MIX
    lua("H.work.sampleRow=H.work.fileRows[6]")
    refresh()
    bar("IN MIX")
    assert val("H.work.compare") and val("H.work.compare.candidate.path") == "C:/Lib/Tiny.wav"
    assert val("H.work.compare.plan.ok") is False and val("H.work.compare.plan.reason") == "SHORTER THAN OFFSET"
    lua("H.work:setCompareMode('transient')")
    refresh()
    assert val("H.work.compare.mode") == "keep" and val("H.work.msg") == "SHORTER THAN OFFSET"
    lua("H.work:setCompareMode('sync')")
    refresh()
    assert val("H.work.compare.mode") == "keep" and val("H.work.msg") == "SHORTER THAN OFFSET"
    bar("B")
    assert val("H.trial") is None and val("H.work.msg") == "SHORTER THAN OFFSET"
    bar("CANCEL")
    expect_rng("A", 1.0, 3.0, 0)
    print("[SHORT]         candidate 0.02 s < 0.03 s offset rejected with notice; A stays sounding")

    # ------------------------------------------------------------------ 4
    # SYNC: 4 s @120 BPM in a 150 BPM project -> x1.25, 3.2 s, PITCH on.
    sample_view()
    lua("H.item.D_STARTOFFS=0")
    start_mix(2)
    assert has("KEEP O0.000 / LOOP")
    mode_click("KEEP")  # TRANS
    mode_click("TRANS")  # SYNC
    assert val("H.work.compare.mode") == "sync"
    pl = val("H.work.compare.plan")
    assert pl["ok"] is True and abs(pl["rateQ"] - 125000) < 1 and abs(pl["mult"] - 1.25) < 1e-9
    assert abs(pl["length"] - 3.2) < 1e-9 and abs(pl["effective"] - 3.2) < 1e-9
    assert pl["badge"] == "SYNC 120>150 x1.25 3.20S", pl["badge"]
    assert has("SYNC") and has("SYNC 120>150 x1.25 3.20S / LOOP"), all_text()
    assert val("H.work.msg") == "SYNCED", val("H.work.msg")
    bar("B")
    assert val("H.trial") == "C:/Lib/B.wav"
    assert val("H.deltaUs") == 0 and val("H.rateQ") == 125000 and val("H.preserve") == 1
    assert abs(float(val("H.work.compare.match.gainDb")) + 12.0) < 0.05 and val("H.trim") == -1200
    assert has("3.20 s"), all_text()
    lua("H.ps=1;H.pos=10.05")
    refresh()
    # B playhead follows the sync map: 0.05 project s -> 0.0625 source s.
    assert abs(float(val("H.work:mixTime(H.work.compare.candidate)")) - 0.0625) < 1e-6
    lua("H.ps=0")
    refresh()
    bar("APPLY")
    assert val("H.work.compare") is None and val("H.trial") is None
    assert val("H.item.file") == "C:/Lib/B.wav"
    assert val("H.item.D_STARTOFFS") == 0
    assert abs(val("H.item.D_PLAYRATE") - 1.25) < 1e-9
    assert val("H.item.B_PPITCH") == 1 and val("H.item.D_PITCH") == 0
    assert abs(val("H.item.D_LENGTH") - 3.2) < 1e-9
    assert val("H.item.D_VOL") == 0.5 and abs(val("H.item.D_FADEOUTLEN") - 0.12) < 1e-9
    assert val("H.item.AUTO_FADEIN") == 1
    tk = wkeys("H.takeWrites")
    assert tk == ["D_STARTOFFS", "D_PLAYRATE", "B_PPITCH", "D_PITCH"], tk
    ik = wkeys("H.infoWrites")
    assert ik == ["D_LENGTH"], ik
    no_volume_write()
    assert val("H.undoCount") == 1
    expect_rng("A", 1.0, 3.0, 0)
    lua("H.undo()")
    assert val("H.item.file") == "C:/Lib/A.wav" and val("H.item.D_STARTOFFS") == 0
    assert abs(val("H.item.D_PLAYRATE") - 1.0) < 1e-9 and val("H.item.B_PPITCH") == 1
    assert abs(val("H.item.D_LENGTH") - 2.0) < 1e-9 and val("H.item.D_VOL") == 0.5
    print("[SYNC 120>150]   x1.25 / 3.2 s; take D_PLAYRATE/B_PPITCH/D_PITCH + length; undo restores A")

    # At a nonzero take offset the waveform spans the entire synced file
    # while the strategy predicts only the length APPLY will actually write.
    sample_view()
    lua("H.item.D_STARTOFFS=0.25")
    start_mix(2)
    mode_click("KEEP")
    mode_click("TRANS")
    pl = val("H.work.compare.plan")
    assert abs(pl["length"] - 3.0) < 1e-9 and pl["effective"] == pl["length"]
    assert abs(pl["model"]["effectiveDuration"] - 3.2) < 1e-9
    assert pl["badge"] == "SYNC 120>150 x1.25 3.00S", pl["badge"]
    bar("B")
    assert has("3.20 s") and has("SYNC 120>150 x1.25 3.00S / LOOP"), all_text()
    bar("APPLY")
    assert abs(val("H.item.D_LENGTH") - 3.0) < 1e-9
    lua("H.undo(); H.item.D_STARTOFFS=0")

    # Reject stale acknowledgements and partial writes. Track ownership only
    # during APPLY (the preview mock also uses paths for independent PCM handles).
    for fault in ("D_PLAYRATE", "D_LENGTH", "D_PITCH", "B_PPITCH", "D_STARTOFFS", "P_NAME",
                  "unchanged", "rejected", "falseAfterWrite", "reverse", "trial",
                  "readName", "readRate", "readSource", "readAfterName", "readAfterRate",
                  "readAfterSource", "unknown", "update", "beforeName", "throwAfterWrite",
                  "external", "late", "permission"):
        sample_view()
        h.fault = fault
        lua("""
          local w=H.work
          H.item.takeName="A.wav";H.item.B_PPITCH=0;H.item.D_PITCH=2
          H.before=H.copy(H.item)
          H.enableSyncAlign() -- existing pitch needs the compensated Trial
          w:selectSample(w.fileRows[2]);w:startMix()
          local mode=H.fault=="D_STARTOFFS" and "transient" or "sync"
          w:setCompareMode(mode)
          w:auditionMix(w.fileRows[2])
          assert(w.compare.token and w.compare.mode==mode and w.compare.plan.ok,w.msg)
          if mode=="sync" then assert(H.preserve==257) end
          H.disposed={};H.thrown=nil;H.invalidDestroy=nil;H.undoFlag=nil;H.lengthHit=nil
          H.sourceFail=H.fault=="rejected";H.restoreFail=H.fault=="trial"
          w:applyMix()
        """)
        assert not h.undoOpen and h.undoCount == (0 if fault in ("trial", "beforeName") else 1), fault
        assert not h.invalidDestroy and not h.disposed[h.item.file], fault
        assert len(list(h.disposed.keys())) == (0 if fault == "unknown" else 1), fault
        if fault.startswith("read") or fault in ("update", "throwAfterWrite"):
            assert h.thrown, fault
        if fault == "readSource":
            assert h.sourceSets == 0 and h.writes == 0
        if fault == "readAfterSource":
            assert h.sourceSets == 2 and h.writes == 0
        h.disposed = h.fault = None
        if fault in ("external", "late"):
            assert h.lengthHit and h.item.D_PITCH == 5 and h.undoFlag == 4
            assert "D_PITCH" in h.work.msg and "UNDO" in h.work.msg
            assert dict(h.item.items()) == dict(h.before.items(), D_PITCH=5)
            h.undo()
        elif fault == "permission":
            assert h.lengthHit and h.item.file == "C:/Lib/B.wav" and h.undoFlag == 4
            assert h.sourceSets == 1 and h.item.D_LENGTH == h.before.D_LENGTH
            assert h.item.D_PLAYRATE == 1.25 and h.item.D_PITCH == 0 and h.item.B_PPITCH == 1
            assert "SOURCE" in h.work.msg and "UNDO" in h.work.msg
            lua("H.tr[1].I_AUTOMODE=0")
            h.undo()
        elif fault in ("reverse", "unknown"):
            assert "SOURCE" in h.work.msg
            assert h.item.file == "C:/Lib/B.wav" and "UNDO" in h.work.msg and h.undoFlag == 4, h.work.msg
            if fault == "unknown":
                assert h.sourceSets == 1 and h.writes == 0
            h.undo()
        elif fault == "update":
            assert h.item.file == "C:/Lib/B.wav" and h.undoFlag == 4 and h.work.msg == "SAMPLE REPLACED / CHECK VIEW"
            h.undo()
        elif fault == "beforeName":
            assert h.work.msg == "CANNOT APPLY" and h.sourceSets == 0
            lua("H.work:cancelMix()")
        elif fault == "trial":
            assert h.work.msg == "CHECK AUDIO SOURCE" and h.trial and h.sourceSets == 0
            lua("H.restoreFail=nil;H.work:cancelMix()")
        else:
            assert h.work.msg == "REPLACE FAILED" and h.undoFlag == 0, (fault, h.work.msg)
        assert h.undoAvail is None, fault
        assert dict(h.item.items()) == dict(h.before.items()), (fault, dict(h.item.items()))
        assert h.trial is None and h.work.compare is None, fault
        no_volume_write()
        expect_rng("A", 1.0, 3.0, 0)
    print("[APPLY faults]   rejected/ignored source or fields restore A, never free a live source, undo on incomplete restore")

    # A live mode change must not duplicate the trim or mask a rejected
    # acknowledgement with the success message from a valid SYNC plan.
    sample_view()
    lua("""
      local w=H.work
      w:startMix();w:auditionMix(w.fileRows[2])
      assert(H.trial and H.trim==-1200)
      local trim,count=reaper.MarineDeck_CompareTrim,0
      function reaper.MarineDeck_CompareTrim() count=count+1;return 0 end
      w:setCompareMode("sync")
      reaper.MarineDeck_CompareTrim=trim
      assert(count==1 and not H.trial and not w.compare.token)
      assert(w.msg=="TRIM FAILED" and w.compare.match.appliedDb==0)
      w:auditionMix(w.fileRows[2])
      assert(w.compare.mode=="sync" and H.trial and H.trim==-1200)
      assert(H.undoCount==0 and H.writes==0)
      w:cancelMix()
    """)
    expect_rng("A", 1.0, 3.0, 0)

    # A take edit made as the Trial returns to A must not be overwritten by
    # the earlier SYNC plan, even if the edit arrives after the initial check.
    for increment in (0, 1):
        sample_view()
        h.editStamp = increment
        lua("""
          local w=H.work
          H.enableSyncAlign()
          w:startMix();w:setCompareMode("sync");w:auditionMix(w.fileRows[2])
          assert(H.trial and H.preserve==257)
          local compare=reaper.MarineDeck_Compare
          function reaper.MarineDeck_Compare(file,token,op)
            local result=compare(file,token,op)
            if op==0 then H.item.D_PITCH=5;H.version=H.version+H.editStamp end
            return result
          end
          w:applyMix()
          reaper.MarineDeck_Compare=compare
          assert(w.msg=="SYNC UPDATED / CHECK B" and not H.trial and not w.compare.token,w.msg)
          assert(H.item.D_PITCH==5 and H.undoCount==0 and H.writes==0 and H.sourceSets==0)
          w:cancelMix()
        """)
        expect_rng("A", 1.0, 3.0, 0)
    print("[SYNC handoff]   trim rejection stops B, manual edit on return to A prevents stale APPLY")

    # Pitch preference off: same rate, B_PPITCH 0 (L04 VARISPEED compatibility).
    sample_view()
    lua("H.item.D_STARTOFFS=0; H.work.syncPitch=false")
    start_mix(2)
    lua("H.work:setCompareMode('sync')")
    refresh()
    assert val("H.work.compare.mode") == "sync" and val("H.work.compare.plan.preserve") == 0
    bar("B")
    assert val("H.preserve") == 0 and val("H.trial") == "C:/Lib/B.wav"
    bar("APPLY")
    assert val("H.item.B_PPITCH") == 0 and abs(val("H.item.D_PLAYRATE") - 1.25) < 1e-9
    lua("H.undo()")
    assert val("H.item.B_PPITCH") == 1
    lua("H.work.syncPitch=true")
    print("[SYNC pitch off] x1.25 with B_PPITCH 0; undo restores original pitch flag")

    # Unknown source BPM -> explicit NO BPM and the mode does not change.
    sample_view()
    lua("H.item.D_STARTOFFS=0")
    start_mix(7)  # Plain_Loop.wav has no BPM tag
    lua("H.work:setCompareMode('sync')")
    refresh()
    assert val("H.work.compare.mode") == "keep" and val("H.work.msg") == "NO BPM", val("H.work.msg")
    assert val("H.work.compare.plan.ok") is True  # KEEP stays usable
    bar("CANCEL")
    # No stretch API / old deck without CompareAlign disables non-KEEP modes.
    start_mix(2)
    lua("H.stretch=false")
    lua("H.work:setCompareMode('sync')")
    refresh()
    assert val("H.work.compare.mode") == "keep" and val("H.work.msg") == "NO STRETCH"
    lua("H.stretch=true; reaper.MarineDeck_CompareAlign=nil")
    lua("H.work:setCompareMode('transient')")
    refresh()
    assert val("H.work.compare.mode") == "keep" and val("H.work.msg") == "UPDATE DECK"
    bar("CANCEL")
    print("[SYNC guards]    NO BPM / NO STRETCH / UPDATE DECK refuse mode change; KEEP remains")

    # Complex tempo change inside the item refuses SYNC; a tempo edit during
    # an active synced comparison ends it explicitly and restores the loop.
    sample_view()
    lua("H.item.D_STARTOFFS=0; H.work.metaCache['C:/Lib/B.wav']={bpm=120,bars=2,source={},confidence={},manual={}}")
    lua("H.tempoAt=function(t) if t and t>=10.5 then return 100 end return 150 end")
    start_mix(2)
    lua("H.work:setCompareMode('sync')")
    refresh()
    assert val("H.work.compare.mode") == "keep" and val("H.work.msg") == "TEMPO CHANGE", val("H.work.msg")
    bar("CANCEL")
    lua("H.tempoAt=nil")
    sample_view()
    lua("H.item.D_STARTOFFS=0")
    start_mix(2)
    lua("H.work:setCompareMode('sync')")
    refresh()
    bar("B")
    assert val("H.trial") == "C:/Lib/B.wav" and val("H.work.compare.mode") == "sync"
    lua("H.tempoAt=function(t) if t and t>=10.5 then return 100 end return 150 end; H.version=H.version+1")
    refresh()
    assert val("H.work.compare") is None and val("H.trial") is None
    assert val("H.work.msg") == "TEMPO CHANGE", val("H.work.msg")
    expect_rng("A", 1.0, 3.0, 0)
    lua("H.tempoAt=nil")
    print("[SYNC tempo]     static tempo map required; change during compare cancels and restores loop")

    # ExtState edits do not increment the project revision. Exercise real
    # metadata writes against the in-memory ExtState, including quick clear.
    edge_errors = []
    for scenario in ("tag", "clear", "unchanged", "immediate", "oldRate", "long", "range"):
        sample_view()
        lua('H.scenario="' + scenario + '"')
        lua("""
            local w,k=H.work,H.scenario
            H.stopWrites,H.stopUndo,H.stopReply=nil,nil,nil
            local row={path="C:/Lib/Loop_120BPM.wav",name="Loop_120BPM.wav"}
            H.files[row.path]=H.copy(H.files["C:/Lib/B.wav"])
            w.syncRate,w.syncPitch=1,true
            H.item.D_STARTOFFS=0
            H.enableSyncAlign()
            if k=="clear" then w:metaSetFix(row.path,{bpm=100}) end
            if k=="oldRate" then
              H.item.D_STARTOFFS,H.item.B_PPITCH,H.item.D_LENGTH=.25,0,1.6
              H.global.auditionMatch="0"
            elseif k=="long" or k=="range" then
              local off=k=="long" and 280 or 300
              H.files[H.item.file].dur=320
              H.files[row.path].dur=off+.5
              H.item.D_STARTOFFS,H.item.D_PLAYRATE,H.item.D_LENGTH=off,2,2.5
              H.bpm,w.syncRate=82,.5
              w:metaSetFix(row.path,{bpm=160})
            end
            w:startMix()
            w:auditionMix(row)
            w:setCompareMode("sync")
            assert(w:checkMix())
            local m=w.compare
            H.firstRate,H.calls,H.tagRev=H.rateQ,#H.alignCalls,H.version
            if k=="tag" or k=="immediate" or k=="unchanged" then
              H.text=k=="unchanged" and "120 C 4" or "100 C 2"
              assert(w:editSampleMeta(row))
            elseif k=="clear" then assert(w:clearSampleMeta(row.path))
            elseif k=="oldRate" then
              H.bpm,H.item.D_PLAYRATE,H.item.D_LENGTH=120,.8,2
              H.version=H.version+1
            end
            if k~="immediate" then assert(w:checkMix()) end
            local p=m.plan
            H.prior,H.afterCalls,H.planRate,H.planLen,H.planMode=H.rateQ,#H.alignCalls,p.takeRate,p.length,m.mode
            H.win=m.match.candidateStartMs
            if k=="long" or k=="range" then
              H.reason=w.msg
              w:cancelMix()
              H.files[H.item.file].dur=2
            else
              w:applyMix()
              H.stopWrites,H.stopUndo,H.stopReply=H.sourceSets,H.undoCount,w.msg
              if k=="immediate" and w.compare then
                H.prior,H.planRate,H.planLen=H.rateQ,m.plan.takeRate,m.plan.length
                w:applyMix()
              end
            end
            w.syncRate=1
        """)
        print("[B2 edges]", scenario, "stamp", h.tagRev, h.version,
              "sent", h.firstRate, h.prior, h.deltaUs, "calls", h.calls, h.afterCalls,
              "display", h.planMode, h.planRate, h.planLen, "matchMs", h.win,
              "first apply", h.stopWrites, h.stopUndo, h.stopReply, "reply", h.work.msg,
              "item", h.item.D_PLAYRATE, h.item.D_LENGTH)
        if scenario == "long":
            q = h.prior/100000
            start = (280+h.deltaUs/1e6)*q
            end = (280.5-start)/(2*q)
            print("[B2 phase]", start, end, "expected", 280, .5/.25625)
            if (h.planMode != "sync" or abs(start-280) > 1/48000 or
                    abs(end-.5/.25625) > .0001 or abs(h.win-280000) > 1):
                edge_errors.append(scenario)
        elif scenario == "range":
            if h.planMode != "keep" or h.reason != "OFFSET RANGE" or h.undoCount or h.writes:
                edge_errors.append(scenario)
        else:
            target = {"clear": 1.25, "unchanged": 1.25, "oldRate": 1}.get(scenario, 1.5)
            length = (3.75 if scenario == "oldRate" else 4)/target
            expected_calls = h.calls + (0 if scenario == "unchanged" else 1)
            if (h.prior != (125000 if scenario == "oldRate" else round(target*100000)) or
                    abs(h.planRate-target) > 1e-9 or abs(h.planLen-length) > 1e-9 or
                    abs(h.item.D_PLAYRATE-target) > 1e-9 or abs(h.item.D_LENGTH-length) > 1e-9 or
                    h.undoCount != 1 or h.work.msg != "SAMPLE REPLACED" or
                    (scenario != "oldRate" and h.version != h.tagRev) or
                    (scenario == "immediate" and (h.stopWrites or h.stopUndo or h.stopReply == "SAMPLE REPLACED")) or
                    (scenario != "immediate" and h.afterCalls != expected_calls)):
                edge_errors.append(scenario)
    assert not edge_errors, edge_errors

    # B2. Both original and post-offset candidate are half-open project intervals.
    # Set a real B first: a rejected change must leave the previous mapping audible.
    for marker, end, want in ((13.0, None, "sync"), (13.001, None, "sync"),
                             (12.99995, None, "transient"), (10.5, 10.75, "transient")):
        sample_view()
        lua(f"""
            H.item.D_STARTOFFS=.25
            H.tempoAt=function(t)
              if t>={marker} and t<{end or 1000} then return 100 end
              return 150
            end
            H.markers={{{{0,150}},{{{marker},100}},{{{end or 1000},150}}}}
            function reaper.CountTempoTimeSigMarkers() return #H.markers end
            function reaper.GetTempoTimeSigMarker(_,i)
              local p=H.markers[i+1]
              return true,p[1],0,0,p[2],0,0,false
            end
            H.work:startMix()
            H.work:setCompareMode("transient")
            H.work:auditionMix(H.work.fileRows[2])
            assert(H.work.compare.mode=="transient" and H.work.compare.token)
            H.work:setCompareMode("sync")
        """)
        assert val("H.work.compare.mode") == want and val("H.work.compare.token")
        if want == "sync":
            assert val("H.work.compare.plan.badge") == "SYNC 120>150 x1.25 3.00S"
            assert val("H.work.compare.plan.effective") == val("H.work.compare.plan.length") == 3
        else:
            assert val("H.work.msg") == "TEMPO CHANGE" and val("H.rateQ") == 100000
        lua("H.work:cancelMix();H.markers={};H.tempoAt=nil")
        assert val("H.undoCount") == val("H.writes") == 0
    print("[B2 span]        interior / return / exact end / outside and retained TRANS")

    # An apparently successful take setter can be a no-op. Observe the host,
    # including ownership of both sources and preservation of a later edit.
    for edit in (False, True):
        sample_view()
        lua("""
            H.item.D_STARTOFFS=.25
            H.work:startMix()
            H.work:setCompareMode("sync")
            H.work:auditionMix(H.work.fileRows[2])
            assert(H.work.compare.token)
            local put=reaper.SetMediaItemTakeInfo_Value
            local free=reaper.PCM_Source_Destroy
            function reaper.PCM_Source_Destroy(src)
              assert(H.item.file~=src,"free while attached")
              free(src)
            end
            function reaper.SetMediaItemTakeInfo_Value(t,k,v)
              if k=="D_PLAYRATE" then
                if %s then t.D_PITCH=5 end
                return true
              end
              return put(t,k,v)
            end
            H.work:applyMix()
            reaper.SetMediaItemTakeInfo_Value=put
            reaper.PCM_Source_Destroy=free
        """ % str(edit).lower())
        assert val("H.work.msg") != "SAMPLE REPLACED" and val("H.trial") is None
        assert val("H.item.file") == "C:/Lib/A.wav" and val("H.item.D_PLAYRATE") == 1
        assert val("H.item.D_PITCH") == (5 if edit else 0)
        if edit:
            assert "PITCH" in h.work.msg and "UNDO" in h.work.msg and h.undoFlag == 4
        else:
            assert h.work.msg == "REPLACE FAILED" and h.undoFlag == 0
        assert val("H.item.D_LENGTH") == 2 and val("H.item.D_STARTOFFS") == .25
        assert val("H.undoRuns") == 0 and not val("H.undoOpen")
        expect_rng("A", 1.0, 3.0, 0)
    print("[B2 readback]    no-op after source swap detected, selective restoration, manual edit retained")

    # Older Align supports the unshifted control above. A correction it cannot
    # render must not silently change strategy. The optional new flag is
    # requested again on real edits to the existing take, even at unity.
    sample_view()
    lua("""
        H.item.D_PITCH=12; H.item.D_PLAYRATE=1.25
        H.work:startMix();H.work:auditionMix(H.work.fileRows[2])
        H.work:setCompareMode("sync")
        assert(H.work.compare.mode=="keep" and H.work.msg=="UPDATE DECK")
        assert(H.work.compare.token and H.trial=="C:/Lib/B.wav")
        H.enableSyncAlign()
        H.work:setCompareMode("sync")
        assert(H.work.compare.mode=="sync" and H.preserve==257 and H.rateQ==100000)
        local count=#H.alignCalls
        H.item.D_PITCH=-12;H.version=H.version+1
        assert(H.work:checkMix() and #H.alignCalls==count+1)
        H.item.B_PPITCH=0;H.version=H.version+1
        assert(H.work:checkMix() and #H.alignCalls==count+2)
        H.item.B_LOOPSRC=1;H.version=H.version+1
        assert(H.work:checkMix() and #H.alignCalls==count+3)
        H.work:cancelMix()
        assert(H.item.D_PITCH==-12 and H.item.B_PPITCH==0 and H.item.B_LOOPSRC==1)
        assert(H.undoCount==0 and H.writes==0)
    """)
    print("[B2 legacy]      incompatible pitch refused, take edits remapped, no project writes")

    # ------------------------------------------------------------------ 5
    # Complex stretch markers: IN MIX refuses a stretched take; a take that
    # becomes stretched mid-comparison cannot switch strategy or APPLY.
    sample_view()
    lua("H.item.stretch=2")
    refresh()
    bar("IN MIX")
    assert val("H.work.compare") is None and val("H.work.msg") == "STRETCHED TAKE", val("H.work.msg")
    expect_rng("A", 1.0, 3.0, 0)
    lua("H.item.stretch=0")
    sample_view()
    start_mix(2)
    bar("B")
    assert val("H.trial") == "C:/Lib/B.wav"
    lua("H.item.stretch=1")
    lua("H.work:setCompareMode('sync')")
    refresh()
    assert val("H.work.compare.mode") == "keep" and val("H.work.msg") == "STRETCHED TAKE"
    writes_before = val("H.writes")
    bar("APPLY")
    assert val("H.work.msg") == "STRETCHED TAKE", val("H.work.msg")
    assert val("H.work.compare") is not None and val("H.trial") == "C:/Lib/B.wav"
    assert val("H.item.file") == "C:/Lib/A.wav" and val("H.writes") == writes_before
    assert val("H.undoCount") == 0
    lua("H.item.stretch=0")
    refresh()
    bar("APPLY")
    assert val("H.item.file") == "C:/Lib/B.wav" and val("H.undoCount") == 1
    print("[STRETCH]       stretched take refused at IN MIX, mode switch and APPLY; no writes")

    # ------------------------------------------------------------------ 6
    # Locked item, recording and automation-write protection.
    sample_view()
    lua("H.item.C_LOCK=1")
    refresh()
    bar("IN MIX")
    assert val("H.work.compare") is None and val("H.work.msg") == "ITEM LOCKED"
    expect_rng("A", 1.0, 3.0, 0)
    lua("H.item.C_LOCK=0")
    sample_view()
    start_mix(2)
    lua("H.item.C_LOCK=1")
    refresh()
    assert val("H.work.compare") is None and val("H.trial") is None
    expect_rng("A", 1.0, 3.0, 0)
    lua("H.item.C_LOCK=0")
    print("[LOCK]          locked item refused; locking during compare ends it and restores loop")

    sample_view()
    lua("H.ps=4")
    refresh()
    bar("IN MIX")
    assert val("H.work.compare") is None and val("H.work.msg") == "RECORDING"
    expect_rng("A", 1.0, 3.0, 0)
    lua("H.ps=0")
    sample_view()
    lua("H.tr[1].I_AUTOMODE=3")
    refresh()
    bar("IN MIX")
    assert val("H.work.compare") is None and val("H.work.msg") == "AUTOMATION WRITE", val("H.work.msg")
    expect_rng("A", 1.0, 3.0, 0)
    lua("H.tr[1].I_AUTOMODE=0; H.globalAuto=3")
    refresh()
    bar("IN MIX")
    assert val("H.work.compare") is None and val("H.work.msg") == "AUTOMATION WRITE"
    expect_rng("A", 1.0, 3.0, 0)
    lua("H.globalAuto=-1")
    # Automation write during an active compare blocks APPLY but keeps the
    # comparison alive; once cleared APPLY succeeds and restores the loop.
    sample_view()
    start_mix(2)
    bar("B")
    lua("H.tr[1].I_AUTOMODE=3")
    refresh()
    bar("APPLY")
    assert val("H.work.msg") == "AUTOMATION WRITE", val("H.work.msg")
    assert val("H.work.compare") is not None and val("H.trial") == "C:/Lib/B.wav"
    assert val("H.item.file") == "C:/Lib/A.wav" and val("H.undoCount") == 0
    lua("H.tr[1].I_AUTOMODE=0")
    refresh()
    bar("APPLY")
    assert val("H.item.file") == "C:/Lib/B.wav" and val("H.undoCount") == 1
    expect_rng("A", 1.0, 3.0, 0)
    print("[WRITE guards]  recording / automation write block IN MIX and APPLY; loop untouched or restored")

    # Recording starting during compare cancels it, defers the loop restore
    # while recording, and restores the user range once recording stops.
    sample_view()
    start_mix(2)
    bar("B")
    assert val("H.work.compare.token") and val("H.trial") == "C:/Lib/B.wav"
    lua("H.ps=4")
    refresh()
    assert val("H.work.compare") is None and val("H.trial") is None
    assert val("H.work.msg") == "COMPARISON ENDED"
    assert val("H.work.compareLoop~=nil")
    expect_rng("A", 10.0, 12.0, 1)  # protected while recording
    lua("H.ps=0")
    refresh()
    expect_rng("A", 1.0, 3.0, 0)
    assert val("H.work.compareLoop") is None
    print("[RECORD loop]   recording cancels compare, defers loop restore, restores after stop")

    # ------------------------------------------------------------------ 7
    # Page switch, project switch and panel exit restore the user range and
    # repeat state; the other project's range is never written.
    sample_view()
    lua("H.ranges.A={a=4,b=8,on=1}")
    start_mix(2)
    expect_rng("A", 10.0, 12.0, 1)
    lua("H.work.page='LOOP'")
    refresh()
    assert val("H.work.compare") is None and val("H.trial") is None
    expect_rng("A", 4.0, 8.0, 1)
    lua("H.work.page='VU'")
    refresh()
    print("[PAGE switch]   leaving VU page cancels compare and restores 4-8 / repeat on")

    sample_view()
    start_mix(2)
    expect_rng("A", 10.0, 12.0, 1)
    b_before = val("H.loopWrites")
    lua("H.project='B'")
    refresh()
    assert val("H.work.compare") is None and val("H.trial") is None
    expect_rng("A", 1.0, 3.0, 0)
    expect_rng("B", 20.0, 22.0, 1)  # new project untouched
    assert val("H.work.proj") == "B"
    # switch back for the final exit check
    lua("H.project='A'")
    refresh()
    print("[PROJECT switch] old project loop restored (1-3 / off); new project 20-22 / on untouched")

    # Final: closing the panel / atexit cleanup restores the temporary loop.
    sample_view()
    start_mix(2)
    expect_rng("A", 10.0, 12.0, 1)
    h.exit()
    expect_rng("A", 1.0, 3.0, 0)
    print("[EXIT]          cleanup cancels comparison and restores user loop/repeat")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        entry = "last_draw = reaper.time_precise()\nloop()"
        script = Path(tmp) / build_panel.SCRIPT
        script.write_text(build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry),
                          encoding="utf-8")
        exercise(script)
        print("OK M03 compare strategies: KEEP / TRANSIENT / SYNC, loop restore, MATCH no-write, guards, undo")
