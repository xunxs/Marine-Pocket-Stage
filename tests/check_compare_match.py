"""Verify M02 loudness matching: pre-FX source RMS window, candidate-only trim,
MATCH toggle, limits, silence, short transients, nonlinear FX and cleanup."""
import math
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

LOUD_A = "C:/Lib/Loud_A.wav"
QUIET12_B = "C:/Lib/Quiet12_B.wav"
LOUD12_B = "C:/Lib/Loud12_B.wav"
QUIET24_C = "C:/Lib/Quiet24_C.wav"
LOUD24_D = "C:/Lib/Loud24_D.wav"
LOUD60_E = "C:/Lib/Loud60_E.wav"
SILENT_F = "C:/Lib/Silent_F.wav"
PULSE_G = "C:/Lib/Pulse_G.wav"
PULSEQUIET_H = "C:/Lib/PulseQuiet_H.wav"
SILENT2_I = "C:/Lib/Silent2_I.wav"

ROWS = ["Loud_A.wav", "Quiet12_B.wav", "Loud12_B.wav", "Quiet24_C.wav", "Loud24_D.wav",
        "Loud60_E.wav", "Silent_F.wav", "Pulse_G.wav", "PulseQuiet_H.wav", "Silent2_I.wav"]

MOCK = r"""
local r=reaper
H.project,H.version,H.ext,H.global="A",0,{A={},B={}},{}
H.sel=1 H.exists=true H.ps=0 H.pos=0 H.projlen=20 H.seq=0 H.trial=nil H.restored=0
H.trim=nil H.trimCalls={} H.levelCalls=0 H.levelLog={} H.levelArgs=nil
H.offline={} H.nowave={} H.freed=0 H.writes=0 H.projectWrites=0
H.fxMode=nil H.meterPeak=nil
H.tr={{ID="a",name="KICK",IP_TRACKNUMBER=1,I_FXEN=1,D_VOL=1}}
local function wave()
  return function(col) return 0.5 end
end
H.files={
  ["C:/Lib/Loud_A.wav"]={dur=2.0,level=-6.0206,wave=wave()},
  ["C:/Lib/Quiet12_B.wav"]={dur=2.0,level=-18.0206,wave=wave()},
  ["C:/Lib/Loud12_B.wav"]={dur=2.0,level=5.9794,wave=wave()},
  ["C:/Lib/Quiet24_C.wav"]={dur=2.0,level=-30.0206,wave=wave()},
  ["C:/Lib/Loud24_D.wav"]={dur=2.0,level=17.9794,wave=wave()},
  ["C:/Lib/Loud60_E.wav"]={dur=2.0,level=53.9794,wave=wave()},
  ["C:/Lib/Silent_F.wav"]={dur=1.0,level="silent",wave=function() return 0 end},
  ["C:/Lib/Pulse_G.wav"]={dur=0.02,level=-6.0206,wave=wave()},
  ["C:/Lib/PulseQuiet_H.wav"]={dur=0.02,level=-18.0206,wave=wave()},
  ["C:/Lib/Silent2_I.wav"]={dur=1.0,level="silent",wave=function() return 0 end},
}
function r.GetOS() return "Win64" end
function r.GetSelectedTrack() return H.tr[H.sel] end
function r.GetTrack(p,i) return H.tr[i+1] end
function r.GetTrackGUID(t) return t.ID or "tr" end
function r.ValidatePtr2(p,t) return type(t)=="table" and (t.ID~="a" or H.exists) end
function r.GetSetMediaTrackInfo_String(t) return true,t.name or "TRACK" end
function r.SetOnlyTrackSelected(t) H.sel=t==H.tr[1] and 1 or 2 end
function r.CountTracks() return #H.tr end
function r.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function r.SetMediaTrackInfo_Value(t,k,v) H.writes=H.writes+1;t[k]=v end
function r.GetExtState(s,k) return H.global[k] or "" end
function r.SetExtState(s,k,v) H.global[k]=v end
function r.DeleteExtState(s,k) H.global[k]=nil end
function r.EnumProjects() return H.project end
function r.GetProjectStateChangeCount() return H.version end
function r.SetProjExtState(p,s,k,v) H.projectWrites=H.projectWrites+1;H.ext[H.project][k]=(v~="" and v or nil);H.version=H.version+1 end
function r.GetProjExtState(p,s,k) return 1,H.ext[H.project][k] or "" end
function r.EnumProjExtState(p,s,i) for k,v in pairs(H.ext[H.project]) do if i==0 then return true,k,v end;i=i-1 end;return false end
function r.GetSet_LoopTimeRange2(p,set,loop,a,b) if set then H.a=a;H.b=b end;return H.a or 0,H.b or 0 end
function r.GetSetRepeatEx(p,v) if v>=0 then H.repeatOn=v end;return H.repeatOn or 0 end
function r.TimeMap2_timeToBeats(p,t) local i=t<4 and math.floor(t/2) or 2+math.floor((t-4)/3);return 0,i,4,0,4 end
function r.TimeMap_GetMeasureInfo(p,i) return i<2 and i*2 or 4+3*(i-2) end
function r.GetCursorPosition() return H.pos end
function r.SetEditCurPos(t) H.jump=t;H.pos=t;H.version=H.version+1 end
function r.SetCurrentBPM(p,v) H.setTempo=v end
function r.SetTempoTimeSigMarker() return true end
function r.TimeMap2_beatsToTime(p,beat,bar) return r.TimeMap_GetMeasureInfo(p,bar)+beat*.5 end
function r.Undo_OnStateChangeEx2() H.undos=(H.undos or 0)+1 end
function r.Undo_BeginBlock2() assert(not H.trial);H.block=true end
function r.Undo_EndBlock2() H.block=false;H.applied=true end
function r.CountSelectedMediaItems() return H.item and (H.selCount or 1) or 0 end
function r.GetSelectedMediaItem(p,i) return H.item end
function r.EnumProjectMarkers3() return 0 end
function r.CountProjectMarkers() return 0,0 end
function r.CountTempoTimeSigMarkers() return 0 end
function r.GetMediaItemInfo_Value(it,k) return it[k] or 0 end
function r.GetMediaItemTakeInfo_Value(it,k) return it[k] or 0 end
function r.SetMediaItemInfo_Value(it,k,v) H.writes=H.writes+1;it[k]=v end
function r.GetSetMediaItemTakeInfo_String(it,k,v)
  if v~="" then H.writes=H.writes+1;it.takeName=v end
  return true,it.takeName or ""
end
function r.GetTakeName(t) return t.takeName or "Take label" end
function r.GetActiveTake(it) return it end
function r.TakeIsMIDI() return false end
function r.GetMediaItemTake_Source(it) return it.file end
function r.SetMediaItemTake_Source(it,s) it.file=s;return true end
function r.UpdateItemInProject() end
function r.UpdateArrange() end
function r.GetTakeNumStretchMarkers(it) return it.stretch or 0 end
function r.file_exists(path) return not H.offline[path] and H.files[path]~=nil end
function r.GetMediaSourceFileName(src) return src end
function r.GetMediaSourceParent() end
function r.GetMediaSourceNumChannels(src) return 2 end
function r.GetMediaSourceSampleRate(src) return 1000 end
function r.GetMediaSourceLength(src)
  local f=H.files[src]
  if not f or f.unsupported then return 0,false end
  return f.dur,false
end
function r.PCM_Source_CreateFromFile(path)
  if H.offline[path] or not H.files[path] then return nil end
  return path
end
function r.PCM_Source_Destroy(src) H.freed=H.freed+1 end
function r.PCM_Source_GetPeaks(src,rate,at,ch,n,other,buf)
  assert(ch==2 and at==0)
  if n==256 then return 0 end
  local f=H.files[src]
  if not f or not f.wave or H.nowave[src] then return 0 end
  for i=0,n-1 do
    local v=f.wave(math.floor((i+1)*256/n))
    buf[i*2+1]=v;buf[i*2+2]=v;buf[n*2+i*2+1]=v;buf[n*2+i*2+2]=v
  end
  return n
end
function r.PCM_Source_BuildPeaks() return 0 end
function r.MarineDeck_Audition() return -1 end

-- Comparison trial: one live token; trim belongs to that Trial only.
function r.MarineDeck_Compare(file,token,op)
  if op==0 then
    if token~=H.seq then return -1 end
    if not H.trial then return 0 end
    if H.restoreFail then return -1 end
    H.trial=nil;H.trim=nil;H.restored=H.restored+1;return 0
  end
  if op==2 then H.beats=(H.beats or 0)+1;return H.trial and token==H.seq and token or -1 end
  if op==1 then
    if H.compareFail then return -1 end
    if token~=0 and (not H.trial or token~=H.seq) then return -1 end
    if H.offline[file] or not H.files[file] then return -1 end
    H.seq=H.seq+1;H.trial=file;H.trim=nil;return H.seq
  end
  return -1
end
-- Pre-FX source RMS in centi-dBFS; -32768 error, -32767 digital silent.
function r.MarineDeck_CompareLevel(path,startMs,windowMs)
  H.levelCalls=H.levelCalls+1
  H.levelLog[#H.levelLog+1]={path=path,start=startMs,window=windowMs}
  H.levelArgs={path=path,start=startMs,window=windowMs}
  if H.levelFailPaths and H.levelFailPaths[path] then return -32768 end
  local f=H.files[path]
  if not f or f.level==nil then return -32768 end
  if startMs<0 or windowMs<=0 then return -32768 end
  if startMs/1000>=(f.dur or 1) then return -32768 end
  if f.level=="silent" then return -32767 end
  return math.floor(f.level*100+.5)
end
function r.MarineDeck_CompareTrim(token,centi)
  H.trimCalls[#H.trimCalls+1]={token=token,centi=centi}
  if H.badTrim then return H.badTrim end
  if not H.trial or token~=H.seq then return -32768 end
  if centi<-4800 then centi=-4800 elseif centi>1200 then centi=1200 end
  H.trim=centi
  return centi
end
-- Observed post-FX track meter (peak), optionally through a nonlinear FX model.
function r.GetMediaItem_Track(it) return H.tr[1] end
function r.Track_GetPeakInfo(tr,ch)
  if H.meterPeak~=nil then return H.meterPeak end
  local active=H.trial or (H.item and H.item.file)
  local f=H.files[active]
  if not f or f.level==nil or f.level=="silent" then return 0 end
  local level=f.level+(H.trial and ((H.trim or 0)/100) or 0)
  if H.fxMode=="compress" and level>-10 then level=-10+(level+10)*0.5 end
  if level<=-200 then return 0 end
  return 10^(level/20)
end
function r.GetUserInputs() return true,H.text or "" end
function r.MB() end
function gfx.showmenu(items) H.menu=items;return H.response or 0 end
function r.atexit(f) H.exit=f end
function r.GetResourcePath() return "MARINE" end
H.theme="MarinePocketStage.ReaperThemeZip"
function r.GetLastColorThemeFile() return H.theme end
function r.OpenColorThemeFile(path) H.theme=path end
function r.TrackFX_GetCount() return 0 end
function r.TrackFX_GetEnabled() return true end
function r.TrackFX_GetFXName() return true,"" end
function r.TrackFX_GetOffline() return false end
function r.GetTrackNumSends() return 0 end
function r.TrackList_AdjustWindows() end
function r.GetToggleCommandState() return 0 end
function r.ReverseNamedCommandLookup() end
function r.NamedCommandLookup() return 0 end
function r.kbd_getTextFromCmd(id) return "Main "..id end
function r.GetToggleCommandStateEx() return 0 end
"""

ERROR = -32768
SILENT = -32767


def exercise(script):
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    h = p.H
    step_ = p.step

    def lua(code):
        p.rt.execute(code)

    def step(mx=-200, my=-200, cap=0, dt=.08):
        p.set_state(mx=mx, my=my, cap=cap)
        step_(dt)
        assert not h.err, h.err

    def refresh(dt=.08):
        lua("if H.work then H.work.rackNext=nil end")
        step(dt=dt)

    def val(expr):
        return p.rt.eval("function() return " + expr + " end")()

    def match_val(key):
        return p.rt.eval(
            "function() local m=H.work.compare; local mm=m and m.match; if not mm then return nil end;"
            " return mm." + key + " end")()

    def point(x, y):
        sx, sy = p.rt.eval("function(x,y) return H.fit:point(x,y) end")(x, y)
        assert sx > 0 and sy > 0, (x, y, sx, sy)
        return sx, sy

    def click(x, y, cap=1):
        sx, sy = point(x, y)
        step(sx, sy, cap)
        step(sx, sy, 0)

    def texts():
        rt = h.work.rackText
        if rt is None:
            return []
        return [(str(a[1]), float(a[2]), float(a[3]), float(a[4]), float(a[5]), float(a[6]))
                for a in rt.values()]

    def all_text():
        return [row[0] for row in texts()]

    def button(name):
        refresh()
        for s, x, y, w, hh, sz in texts():
            if s == name and 295 <= y <= 353 and sz >= 12:
                click(x + w / 2, y + hh / 2)
                refresh()
                return
        raise AssertionError((name, all_text()))

    def sample_view():
        lua("""
          local w=H.work
          w:cancelMix()
          w:stopSample(true)
          w:sampleHistory()
          w.fileOpen=true;w.sampleWide=true
          w.directory="C:/Lib/"
          w.fileDeep=false;w.scan=nil;w.searchBusy=nil;w.starSamples=false;w.rootClosed=false
          w.fileQuery="";w.fileCategory=nil;w.fileKind=nil;w.fileType=nil
          w.offsets={0,0,0}
          w.files={}
          w.fileRows={}
          for _,n in ipairs({""" + ",".join('"%s"' % n for n in ROWS) + """}) do
            w.fileRows[#w.fileRows+1]={path="C:/Lib/"..n,name=n,category="OTHER",kind="ONE SHOT",type="WAV",depth=0}
          end
          w.sample=nil;w.sampleRow=nil
          H.ps=0;H.offline={};H.nowave={};H.compareFail=nil;H.restoreFail=nil;H.levelFailPaths=nil
          H.fxMode=nil;H.meterPeak=nil;H.trim=nil;H.trimCalls={};H.levelCalls=0;H.levelLog={};H.levelArgs=nil
          H.global={}
          H.writes=0;H.projectWrites=0;H.freed=0
          H.item={file="C:/Lib/Loud_A.wav",C_LOCK=0,D_POSITION=10,D_LENGTH=2.0,B_LOOPSRC=0,
                  D_PLAYRATE=1,D_STARTOFFS=0,takeName="Take label"}
        """)
        refresh()

    def start(row, original=LOUD_A, offset=0):
        """Fresh sample browser, original item set to `original`, candidate row selected, IN MIX."""
        sample_view()
        lua(f'H.item.file="{original}"')
        lua(f"H.item.D_STARTOFFS={offset}")
        lua(f"H.work:selectSample(H.work.fileRows[{row}])")
        refresh()
        button("IN MIX")
        assert val("H.work.compare~=nil")
        assert not val("H.work.compare.token")
        assert not val("H.trial")
        assert val("H.work.compare.match.available")

    def play_b():
        button("B")
        assert val("H.work.compare.token") and val("H.trial")

    def heard_db():
        """Level the ear hears for the sounding side (pre-FX source + trial trim; FX model not included)."""
        return val("""
          (function()
            local m=H.work.compare
            local path=H.trial or (m and m.original and m.original.path) or H.item.file
            local f=H.files[path]
            if not f or f.level==nil or f.level=="silent" then return nil end
            local trim=(H.trial and (H.trim or 0)/100) or 0
            return f.level + trim
          end)()
        """)

    step()
    step()

    # The selected item ends at 1 s. Only B's *unplayed* tail is silent.
    # Read power from the requested interval instead of returning a preset dB.
    sample_view()
    lua("""
      H.item.D_LENGTH=1
      H.files[H.item.file].dur=5
      local b=H.work.fileRows[2]
      H.files[b.path].dur=5
      H.savedLevel=reaper.MarineDeck_CompareLevel
      function reaper.MarineDeck_CompareLevel(path,at,ms)
        H.savedLevel(path,at,ms)
        local voiced=path==b.path and math.min(ms,math.max(0,1000-at)) or ms
        if voiced==0 then return -32767 end
        return math.floor(-1800+1000*math.log(voiced/ms,10)+.5)
      end
      H.work:selectSample(b)
      H.work:startMix()
      H.work:auditionMix(b)
    """)
    assert h.trim == 0 and match_val("gainDb") == 0, (h.trim, match_val("usedMs"))
    assert val("H.levelLog[1].window==1000 and H.levelLog[2].window==1000")
    assert match_val("windowMs") == 1000
    # Resizing the item does not implicitly resize the active REAPER loop.
    lua("H.item.D_LENGTH=4; H.version=H.version+1; H.work:checkMix()")
    assert (h.a, h.b, h.repeatOn) == (10, 11, 1)
    assert (match_val("windowMs"), h.trim, h.levelCalls) == (1000, 0, 2)
    refresh()
    assert "RMS 1S PRE-FX / GATE -70" in all_text()
    assert "MATCHED 0.0 DB / NO WRITE" in all_text()
    # A loop-only edit can leave the project revision unchanged. Measure
    # from the new start, including the case where the item itself moves.
    lua("H.a=10.5; H.b=11.5; H.work:checkMix()")
    assert (match_val("startMs"), match_val("candidateStartMs"), h.trim) == (500, 500, 301)
    lua("H.item.D_POSITION=10.25; H.version=H.version+1; H.work:checkMix()")
    assert (match_val("startMs"), match_val("candidateStartMs"), h.trim) == (250, 250, 125)
    lua("H.a=16; H.b=17; H.work:checkMix()")
    assert match_val("state") == "NO WINDOW" and h.trim == 0
    lua("H.repeatOn=0; H.work:checkMix()")
    assert (match_val("windowMs"), h.trim) == (4000, 602)
    lua("H.work:cancelMix(); H.item.D_POSITION=10")
    assert (h.a, h.b, h.repeatOn, h.item.D_LENGTH) == (16, 17, 0, 4)
    for rate, ms, caption in ((.75, 1333, "1.333S"), (2, 500, "500MS")):
        lua(f"""
          H.item.D_PLAYRATE={rate}; H.item.D_LENGTH=1/{rate}
          H.work:startMix(); H.work:auditionMix(H.work.sample)
          H.item.D_LENGTH=4/{rate}; H.version=H.version+1; H.work:checkMix()
        """)
        refresh()
        assert match_val("usedMs") == match_val("windowMs") == ms
        assert f"RMS {caption} PRE-FX / GATE -70" in all_text(), all_text()
        assert "MATCHED 0.0 DB / NO WRITE" in all_text() and h.trim == 0
        lua("H.work:cancelMix()")
    lua("H.item.D_PLAYRATE=1")
    print("[C1 resize] fixed loop, changed loop, moved item, no overlap, repeat off and user edits")
    # Same KEEP badge, different item geometry. A real 5 s audition must
    # still show the original five-second legend and use the full interval.
    lua("H.work:cancelMix(); H.item.D_LENGTH=5; H.work:startMix(); H.work:auditionMix(H.work.sample)")
    refresh()
    assert h.trim == 699 and match_val("usedMs") == 5000
    assert match_val("algorithm") == "RMS" and match_val("windowMs") == 5000
    txt = all_text()
    assert "RMS 5S PRE-FX / GATE -70" in txt, txt
    lua("H.item.D_LENGTH=1; H.version=H.version+1; H.work:checkMix()")
    assert h.trim == 0 and match_val("usedMs") == 1000
    assert val("H.levelLog[#H.levelLog].window") == 1000
    lua("H.item.D_PLAYRATE=2; H.version=H.version+1; H.work:checkMix()")
    assert h.trim == 301 and match_val("usedMs") == 1000
    assert val("H.levelLog[#H.levelLog].window") == 2000
    reads, trims = h.levelCalls, len(h.trimCalls)
    lua("for i=1,100 do H.version=H.version+1; H.work:checkMix() end")
    assert (h.levelCalls, len(h.trimCalls)) == (reads, trims)
    # The millisecond API must never round an end past the selected audio.
    lua("H.item.D_LENGTH=.5004; H.version=H.version+1; H.work:checkMix()")
    assert h.trim == 0 and h.levelCalls == reads  # same 1000 ms source window
    lua("H.item.D_LENGTH=.00025; H.version=H.version+1; H.work:checkMix()")
    assert h.trim == 0 and match_val("state") == "NO WINDOW"
    assert match_val("windowMs") == 0 and match_val("originalDb") is None
    # Bound both project time and per-source decode work. A looping item
    # uses only the first shared pass, even when the item lasts many cycles.
    lua("""
      H.work:cancelMix()
      H.files[H.item.file].dur=20
      H.files[H.work.fileRows[2].path].dur=20
      H.item.D_LENGTH=12; H.item.D_PLAYRATE=.5
      H.work:stopSample(true); H.work:selectSample(H.work.fileRows[2])
      H.work:startMix()
    """)
    assert match_val("usedMs") == 5000 and val("H.levelArgs.window") == 2500
    lua("H.item.D_PLAYRATE=2; H.version=H.version+1; H.work:checkMix()")
    assert match_val("usedMs") == 2500 and val("H.levelArgs.window") == 5000
    lua("H.item.D_STARTOFFS=19.5; H.item.B_LOOPSRC=1; H.version=H.version+1; H.work:checkMix()")
    assert match_val("usedMs") == 250 and val("H.levelArgs.window") == 500
    lua("""
      H.work:cancelMix()
      reaper.MarineDeck_CompareLevel=H.savedLevel
      H.files[H.item.file].dur=2
      H.files[H.work.fileRows[2].path].dur=2
    """)
    print("[C1] 1 s excludes silent tail / 5 s retains +6.99 dB / length, rate, cache, caps and loop")

    # Repeating the source and repeating a project range are independent.
    # A new project range can address exactly the same source samples.
    sample_view()
    lua("""
      local b=H.work.fileRows[2]
      H.files[H.item.file].dur=3
      H.files[b.path].dur=3; H.files[b.path].level=-12.04
      H.item.D_LENGTH=7; H.item.B_LOOPSRC=1
      H.work:selectSample(b); H.work:startMix(); H.work:auditionMix(b)
    """)
    for a in (10.4, 13.4):
        lua(f"H.a={a}; H.b=H.a+1; H.work:checkMix()")
        assert (match_val("startMs"), match_val("candidateStartMs"), match_val("windowMs")) == (400, 400, 1000)
        assert h.trim == 602 and h.levelCalls == 4
        refresh()
        assert "RMS 1S PRE-FX / GATE -70" in all_text() and "MATCHED +6.0 DB / NO WRITE" in all_text()
    lua("H.item.B_LOOPSRC=0; H.version=H.version+1; H.work:checkMix()")
    assert match_val("state") == "NO WINDOW" and h.trim == 0 and h.levelCalls == 4
    lua("H.item.B_LOOPSRC=1; H.version=H.version+1; H.work:checkMix()")
    assert h.trim == 602 and h.levelCalls == 4
    lua("H.a=15.6; H.b=16.4; H.work:checkMix()")
    assert (match_val("startMs"), match_val("windowMs"), h.levelCalls) == (2600, 400, 6)
    lua("H.a=16; H.b=16.8; H.work:checkMix()")
    assert (match_val("startMs"), match_val("windowMs")) == (0, 800)
    lua("H.a=17; H.b=18; H.work:checkMix()")
    assert match_val("state") == "NO WINDOW" and h.trim == 0
    # Isolate the quantized Trial mapping. REAPER wraps B at duration/mult
    # before the native source adds delta, not at a shifted file boundary.
    lua("""
      local m=H.work.compare
      H.a=13.4; H.b=14.4
      m.plan={ok=true,rateQ=125000,delta=0}
      H.work:matchRefresh(m)
    """)
    assert (match_val("startMs"), match_val("candidateStartMs"), match_val("windowMs")) == (400, 1250, 1000)
    assert val("H.levelArgs.window") == 1250
    lua("""
      H.a=15.8; H.b=16.8
      H.work.compare.plan={ok=true,rateQ=100000,delta=.4}
      H.work:matchRefresh(H.work.compare)
    """)
    assert (match_val("startMs"), match_val("candidateStartMs"), match_val("windowMs")) == (0, 400, 800)
    lua("H.work.compare.plan.delta=-.4; H.work:matchRefresh(H.work.compare)")
    assert (match_val("startMs"), match_val("candidateStartMs"), match_val("windowMs")) == (2800, 2400, 200)
    lua("H.a=16.1; H.work:matchRefresh(H.work.compare)")
    assert (match_val("startMs"), match_val("candidateStartMs"), match_val("windowMs")) == (400, 0, 400)
    lua("""
      H.work:cancelMix()
      H.files[H.item.file].dur=2
      local b=H.files[H.work.fileRows[2].path]
      b.dur=2; b.level=-18.0206
    """)
    print("[C1 cycles] same source phase reused, source repeat toggled, edge clipped, empty overlap cleared")

    sample_view()
    lua("""
      local w=H.work
      local b=w.fileRows[2]
      H.files[b.path].level=-70
      w:selectSample(b); w:startMix(); w:auditionMix(b)
    """)
    assert h.trim == 0 and match_val("state") == "B SILENT"
    lua("""
      H.files[H.work.sample.path].level=-69.99
      H.work:cancelMix(); H.work:startMix(); H.work:auditionMix(H.work.sample)
    """)
    assert h.trim == 1200 and match_val("state") == "BOOST LIMITED"
    lua("""
      H.files[H.work.sample.path].level=-18.0206
      H.levelFailPaths={[H.work.sample.path]=true}
      H.item.D_LENGTH=.2; H.version=H.version+1; H.work:checkMix()
    """)
    assert h.trim == 0 and match_val("state") == "MEASURE FAILED"
    assert match_val("candidateDb") is None and match_val("gainDb") is None
    lua("H.work:cancelMix()")
    print("[C1] -70 dB gate and failed remeasurement clear the live trim")

    # ------------------------------------------------------------------ 1
    # Same source 12 dB apart: B louder -> attenuate the candidate by 12 dB.
    # A (-6.02 dBFS) stays untouched; B (+5.98 dBFS) is trimmed to -6.02.
    start(3)  # Loud12_B vs Loud_A
    a_db, b_db = match_val("originalDb"), match_val("candidateDb")
    assert abs(a_db - (-6.0206)) < .02 and abs(b_db - 5.9794) < .02, (a_db, b_db)
    assert abs(match_val("gainDb") - (-12.0)) < .05, match_val("gainDb")
    assert match_val("state") == "MATCHED" and match_val("limited") is False
    assert match_val("appliedDb") == 0 and h.trim is None  # A is sounding
    assert match_val("algorithm") == "RMS" and match_val("windowMs") == 2000
    assert match_val("usedMs") == 2000 and match_val("startMs") == 0
    assert match_val("gateDb") == -70 and match_val("cutDb") == -48 and match_val("boostDb") == 12
    assert match_val("measured") == "pre-fx" and match_val("outputStage") == "post-fx"
    assert match_val("write") is False
    assert val("H.levelLog[1].path") == LOUD_A and val("H.levelLog[2].path") == LOUD12_B
    assert val("H.levelArgs.start") == 0 and val("H.levelArgs.window") == 2000
    assert val("H.levelCalls") == 2  # original + candidate measured once

    play_b()
    assert val("H.trial") == LOUD12_B and val("H.trim") == -1200
    assert abs(match_val("appliedDb") - (-12.0)) < .05
    assert val("H.trimCalls[#H.trimCalls].token") == val("H.seq")
    assert val("H.levelCalls") == 2  # cached on B/A switches
    out = heard_db()
    residual = abs(out - a_db)
    assert residual <= 1.0, (out, a_db)
    assert abs(residual - 0.0) < .05, residual
    # Post-FX track meter is only an observation; here the linear FX passes -6.02.
    assert match_val("outputDb") is not None and abs(match_val("outputDb") - (-6.0206)) < .05
    assert val("H.trimCalls[#H.trimCalls].centi") == -1200
    # Never writes project or take gain; only the temporary Trial trim moved.
    assert h.writes == 0 and h.projectWrites == 0
    assert val('H.item.D_VOL or 0') == 0 and val('H.item.takeName') == "Take label"
    txt = all_text()
    assert "MATCH" in txt and "IN MIX" in txt and "-12.0 DB" in txt, txt
    assert "RMS 2S PRE-FX / GATE -70" in txt, txt
    assert "MATCHED -12.0 DB / NO WRITE" in txt, txt
    assert any("SRC A -6.0 B 6.0 DB" == s for s in txt), txt
    assert any(s.startswith("OUT ") and s.endswith("POST-FX") for s in txt), txt
    print(f"[12dB B louder]  A={a_db:.2f} dBFS  B={b_db:.2f} dBFS  match={match_val('gainDb'):+.2f} dB "
          f"residual={residual:.3f} dB  heard B={out:.2f} dBFS  window={match_val('usedMs')} ms")
    button("CANCEL")
    assert not val("H.work.compare") and not val("H.trial") and h.trim is None

    # ------------------------------------------------------------------ 2
    # Same source 12 dB apart: B quieter -> boost is capped at +12 dB and matches.
    start(2)  # Quiet12_B vs Loud_A
    assert abs(match_val("gainDb") - 12.0) < .05, match_val("gainDb")
    assert match_val("state") == "MATCHED" and match_val("limited") is False
    play_b()
    assert val("H.trim") == 1200
    out = heard_db()
    residual = abs(out - match_val("originalDb"))
    assert residual <= 1.0 and abs(residual) < .05, (out, residual)
    assert "+12.0 DB" in all_text(), all_text()
    print(f"[12dB B quieter]  match={match_val('gainDb'):+.2f} dB  residual={residual:.3f} dB  "
          f"heard B={out:.2f} dBFS")
    button("CANCEL")

    # ------------------------------------------------------------------ 3
    # Large level differences: -24 dB cut is exact; beyond limits is clamped
    # and reported; attenuation is generous, boost is capped at +12 dB.
    start(5)  # Loud24_D (+24 dB) vs Loud_A
    assert abs(match_val("gainDb") - (-24.0)) < .05
    assert match_val("state") == "MATCHED" and match_val("limited") is False
    play_b()
    assert val("H.trim") == -2400
    out = heard_db()
    assert abs(out - match_val("originalDb")) < .05
    print(f"[-24dB cut]      match={match_val('gainDb'):+.2f} dB  residual={abs(out-match_val('originalDb')):.3f} dB")
    button("CANCEL")

    start(4)  # Quiet24_C (-24 dB) vs Loud_A -> boost cap +12, residual -12 reported
    assert match_val("gainDb") == 12.0 and match_val("state") == "BOOST LIMITED"
    assert match_val("limited") is True
    assert abs(match_val("residualDb") - (-12.0)) < .05, match_val("residualDb")
    play_b()
    assert val("H.trim") == 1200
    out = heard_db()
    assert abs((out - match_val("originalDb")) - (-12.0)) < .05
    txt = all_text()
    assert any("BOOST LIMITED +12.0 DB / NO WRITE" == s for s in txt), txt
    print(f"[-24dB boost cap] match={match_val('gainDb'):+.2f} dB  state={match_val('state')}  "
          f"residual={out - match_val('originalDb'):+.2f} dB")
    button("CANCEL")

    start(6)  # Loud60_E (+60 dB) vs Loud_A -> cut cap -48, residual +12 reported
    assert match_val("gainDb") == -48.0 and match_val("state") == "CUT LIMITED"
    assert match_val("limited") is True
    assert abs(match_val("residualDb") - 12.0) < .05, match_val("residualDb")
    play_b()
    assert val("H.trim") == -4800
    out = heard_db()
    assert abs((out - match_val("originalDb")) - 12.0) < .05
    assert any("CUT LIMITED -48.0 DB / NO WRITE" == s for s in all_text()), all_text()
    print(f"[+60dB cut cap]  match={match_val('gainDb'):+.2f} dB  state={match_val('state')}  "
          f"residual={out - match_val('originalDb'):+.2f} dB")
    button("CANCEL")

    # ------------------------------------------------------------------ 4
    # Silence on either side never boosts or mutes; it reports and leaves 0 dB.
    start(7)  # Silent_F vs Loud_A
    assert match_val("candidateDb") == float("-inf") or match_val("candidateDb") is None
    assert match_val("state") == "B SILENT" and match_val("gainDb") == 0
    play_b()
    assert val("H.trim") == 0 and match_val("appliedDb") == 0
    assert any("B SILENT 0.0 DB / NO WRITE" == s for s in all_text()), all_text()
    print("[silent B]       state=B SILENT  gain=0.0 dB  trim=0 centi")
    button("CANCEL")

    start(1, original=SILENT_F)  # Loud_A vs silent original -> no match to silence
    assert match_val("state") == "A SILENT" and match_val("gainDb") == 0
    play_b()
    assert val("H.trim") == 0 and match_val("appliedDb") == 0
    assert any("A SILENT 0.0 DB / NO WRITE" == s for s in all_text()), all_text()
    print("[silent A]       state=A SILENT  gain=0.0 dB  trim=0 centi")
    button("CANCEL")

    start(10, original=SILENT_F)  # both silent (two distinct silent files)
    assert match_val("state") == "SILENT" and match_val("gainDb") == 0
    play_b()
    assert val("H.trim") == 0 and match_val("appliedDb") == 0
    print("[both silent]    state=SILENT    gain=0.0 dB  trim=0 centi")
    button("CANCEL")

    # ------------------------------------------------------------------ 5
    # Short transient: window shrinks to the shorter remaining source; the
    # files are only 20 ms long, so the shared window is 20 ms (or 15 ms with
    # a 5 ms start offset), never the 5 s cap.
    start(9, original=PULSE_G, offset=0)  # PulseQuiet_H (-12 dB) vs Pulse_G
    assert match_val("usedMs") == 20 and match_val("startMs") == 0
    assert match_val("windowMs") == 20
    assert "RMS 20MS PRE-FX / GATE -70" in all_text(), all_text()
    assert val("H.levelArgs.start") == 0 and val("H.levelArgs.window") == 20
    assert match_val("gainDb") == 12.0 and match_val("state") == "MATCHED"
    play_b()
    out = heard_db()
    assert abs(out - match_val("originalDb")) < .05, out
    print(f"[20ms pulse]     window={match_val('usedMs')} ms  match={match_val('gainDb'):+.2f} dB  "
          f"residual={abs(out-match_val('originalDb')):.3f} dB")
    button("CANCEL")

    start(9, original=PULSE_G, offset=0.005)
    assert match_val("startMs") == 5 and match_val("usedMs") == 15, (match_val("startMs"), match_val("usedMs"))
    assert "RMS 15MS PRE-FX / GATE -70" in all_text()
    assert val("H.levelArgs.start") == 5 and val("H.levelArgs.window") == 15
    play_b()
    assert val("H.trim") == 1200
    print(f"                  offset 5 ms -> window={match_val('usedMs')} ms  start={match_val('startMs')} ms")
    button("CANCEL")

    # ------------------------------------------------------------------ 6
    # Nonlinear FX: a compressor above -10 dB changes the un-matched output by
    # only ~4 dB, but matching uses the pre-FX source difference (-12 dB).
    sample_view()
    lua("H.fxMode='compress'")
    lua("H.item.file='C:/Lib/Loud_A.wav'")
    lua("H.work:selectSample(H.work.fileRows[3])")  # Loud12_B
    refresh()
    button("IN MIX")
    assert match_val("gainDb") == -12.0, match_val("gainDb")
    assert abs(match_val("originalDb") - (-6.0206)) < .02
    assert abs(match_val("candidateDb") - 5.9794) < .02
    # While A plays, the post-FX meter reads the compressed A output:
    # compressor above -10 dB with ratio 2: -6.02 -> -8.01 dBFS.
    fx_a = -10.0 + (-6.0206 + 10.0) * 0.5
    fx_b_unmatched = -10.0 + (5.9794 + 10.0) * 0.5
    assert abs(fx_a - (-8.0103)) < .01 and abs(fx_b_unmatched - (-2.0103)) < .01
    assert abs(match_val("outputDb") - fx_a) < .05, match_val("outputDb")
    play_b()
    # Compressor input after trim: 5.98 - 12 = -6.02 dBFS -> output -8.01 dB,
    # identical to A. The un-trimmed post-FX pair would suggest only ~6 dB.
    out = heard_db()
    assert abs(out - match_val("originalDb")) < .05
    assert abs(match_val("outputDb") - fx_a) < .05, match_val("outputDb")
    assert match_val("measured") == "pre-fx" and match_val("outputStage") == "post-fx"
    print(f"[nonlinear FX]   pre-FX A={match_val('originalDb'):.2f} B={match_val('candidateDb'):.2f} "
          f"-> match={match_val('gainDb'):+.2f} dB; post-FX A={fx_a:.2f} B(unmatched)={fx_b_unmatched:.2f} "
          f"B(matched)={match_val('outputDb'):.2f} dB -> output meter is observed only")
    # A bogus post-FX meter cannot pull the gain away from the source measurement.
    lua("H.meterPeak=0.97")
    refresh()
    assert abs(match_val("outputDb") - (20 * math.log10(.97))) < .01, match_val("outputDb")
    assert match_val("gainDb") == -12.0 and val("H.trim") == -1200
    assert val("H.levelCalls") == 2
    button("CANCEL")
    assert not val("H.work.compare") and not val("H.trial") and h.trim is None

    # ------------------------------------------------------------------ 7
    # MATCH switch: default on, one click off removes trim and reports OFF,
    # on again restores; the off preference persists to the next comparison.
    sample_view()
    lua("H.item.file='C:/Lib/Loud_A.wav'")
    lua("H.work:selectSample(H.work.fileRows[3])")
    refresh()
    button("IN MIX")
    assert match_val("on") is True
    play_b()
    assert val("H.trim") == -1200 and abs(heard_db() - match_val("originalDb")) < .05
    button("MATCH")
    assert match_val("on") is False and match_val("state") == "OFF"
    assert val("H.trim") == 0 and match_val("appliedDb") == 0
    assert val("H.trimCalls[#H.trimCalls].centi") == 0
    assert abs(heard_db() - 5.9794) < .02  # candidate back to its own level
    txt = all_text()
    assert "OFF" in txt and any("MATCH OFF / NO WRITE" == s for s in txt), txt
    assert val('H.global.auditionMatch') == "0"
    button("MATCH")
    assert match_val("on") is True and match_val("state") == "MATCHED"
    assert val("H.trim") == -1200 and abs(heard_db() - match_val("originalDb")) < .05
    button("MATCH")  # off again and leave it off
    assert val("H.trim") == 0 and val('H.global.auditionMatch') == "0"
    button("CANCEL")
    assert not val("H.work.compare") and not val("H.trial") and h.trim is None
    # New comparison remembers the off preference but still can be turned on.
    lua("H.work:selectSample(H.work.fileRows[3])")
    refresh()
    button("IN MIX")
    assert match_val("on") is False and match_val("state") == "OFF"
    button("B")
    assert val("H.trial") == LOUD12_B and val("H.trim") == 0  # 0 dB sent to new Trial
    assert val("H.trimCalls[#H.trimCalls].centi") == 0
    button("MATCH")
    assert match_val("on") is True and val("H.trim") == -1200
    print("[MATCH switch]   off -> trim 0 / state OFF / preference 0; on -> trim -12.0 dB again")
    button("CANCEL")

    # An unsafe level mismatch must never leave B sounding with a badge
    # claiming the intended trim. Retry B once the API accepts the level.
    start(3)
    for bad in (-32768, 0):
        h.badTrim = bad
        button("B")
        assert not h.trial and not h.work.compare.token
        assert match_val("state") == "TRIM FAILED" and match_val("appliedDb") == 0
        assert "FAIL" in all_text() and "-12.0 DB" not in all_text()
        assert h.work.msg == "TRIM FAILED" and not h.writes
    h.badTrim = None
    play_b()
    assert match_val("state") == "MATCHED" and h.trim == -1200
    button("MATCH")
    lua("H.work:auditionMix(H.work.fileRows[2])")
    refresh()
    assert match_val("state") == "OFF" and h.trim == 0
    assert match_val("usedMs") == match_val("windowMs") == 0
    assert not any(s.startswith("SRC A ") and " B 6.0 " in s for s in all_text())
    button("CANCEL")

    # A paused Trial can be remapped without a project revision. A failed
    # trim must stop this operation, including a failed return to A.
    start(3)
    play_b()
    lua("""
      local w=H.work
      H.ps=2;H.badTrim=0;H.a=10.5
      assert(w:checkMix()==false and w.msg=="TRIM FAILED" and not H.trial)
      assert(w.compare.match.startMs==500 and w.compare.match.appliedDb==0)
      H.badTrim=nil
      w:auditionMix(w.fileRows[3])
      assert(H.trial and H.trim==-1200)
      H.restoreFail=true;H.badTrim=0;H.item.D_LENGTH=1;H.version=H.version+1
      assert(w:checkMix()==false and w.msg=="CHECK AUDIO SOURCE")
      assert(w.compare.restorePending and w.compare.match.state=="TRIM FAILED")
      local beats=H.beats
      H.restoreFail=nil;H.badTrim=nil
      assert(w:checkMix()==false and not w.compare and not H.trial and H.beats==beats)
      assert(H.writes==0 and H.a==10.5)
    """)
    print("[C1 trim]        paused loop edit, rejected trim and restore, retry without heartbeat")

    # ------------------------------------------------------------------ 8
    # A/B switch, candidate change, offline, recording, heartbeat loss,
    # project switch and APPLY never leave an audition trim behind.
    start(3)
    play_b()
    tok1 = val("H.seq")
    assert val("H.trim") == -1200 and val("H.trimCalls[#H.trimCalls].token") == tok1
    button("A")
    assert not val("H.trial") and not val("H.work.compare.token")
    assert h.trim is None and match_val("appliedDb") == 0
    assert val("H.work.compare.match.gainDb") == -12.0  # measured value stays visible
    button("B")
    tok2 = val("H.seq")
    assert tok2 > tok1 and val("H.trial") == LOUD12_B and val("H.trim") == -1200
    assert val("H.trimCalls[#H.trimCalls].token") == tok2 and match_val("appliedDb") == -12.0

    # Candidate change while B plays: new trial gets its own measurement/trim.
    lua("H.work:listen(H.work.fileRows[2],0)")  # Quiet12_B
    refresh()
    tok3 = val("H.seq")
    assert tok3 > tok2 and val("H.trial") == QUIET12_B and val("H.trim") == 1200
    assert match_val("candidateDb") < -17.9 and match_val("gainDb") == 12.0
    assert val("H.trimCalls[#H.trimCalls].token") == tok3 and match_val("appliedDb") == 12.0

    # Cached candidate going offline fails the native request; A is restored
    # and the trim attached to the previous Trial disappears with it.
    lua("H.work:selectSample(H.work.fileRows[4])")  # cache Quiet24_C while online
    lua(f'H.offline["{QUIET24_C}"]=true')
    restored = h.restored
    lua("H.work:listen(H.work.fileRows[4],0)")  # cached sample, file now offline
    refresh()
    assert val("H.work.compare~=nil") and not val("H.work.compare.token")
    assert not val("H.trial") and h.trim is None and h.restored == restored + 1
    assert match_val("appliedDb") == 0
    assert val("H.work.msg") == "CANNOT COMPARE FILE", val("H.work.msg")
    lua(f'H.offline["{QUIET24_C}"]=nil')

    # Recording cancels the comparison and restores the original.
    play_b()
    assert val("H.trim") == 1200
    restored = h.restored
    h.ps = 4
    refresh()
    assert not val("H.work.compare") and not val("H.trial") and h.trim is None
    assert h.restored == restored + 1
    assert val("H.work.msg") == "COMPARISON ENDED"
    h.ps = 0

    # Heartbeat loss (native timer/render restored the Trial) cancels cleanly.
    start(3)
    play_b()
    assert val("H.trim") == -1200
    lua("H.trial=nil;H.trim=nil;H.watchRestored=(H.watchRestored or 0)+1")
    refresh()
    assert not val("H.work.compare") and not val("H.trial") and h.trim is None

    # Project switch restores the take and drops trim.
    start(3)
    play_b()
    assert val("H.trim") == -1200
    restored = h.restored
    h.project = "B"
    refresh()
    assert not val("H.work.compare") and not val("H.trial") and h.trim is None
    assert h.restored == restored + 1
    h.project = "A"
    refresh()

    # APPLY replaces only the take after restoring A; no match gain written.
    start(3)
    play_b()
    assert val("H.trim") == -1200
    writes = h.writes
    button("APPLY")
    assert not val("H.work.compare") and not val("H.trial") and h.trim is None
    assert val("H.applied") and val("H.item.file") == LOUD12_B
    assert h.writes == writes  # APPLY's take swap only; MATCH wrote no gain
    assert match_val("write") is None  # compare dropped with its match state
    h.project = "A"
    refresh()

    # ------------------------------------------------------------------ 9
    # Old native extension: no CompareLevel/CompareTrim. Comparison still
    # works, MATCH is disabled with N/A + update hint, and B stays un-trimmed.
    sample_view()
    lua("reaper.MarineDeck_CompareLevel=nil;reaper.MarineDeck_CompareTrim=nil")
    lua("H.item.file='C:/Lib/Loud_A.wav'")
    lua("H.work:selectSample(H.work.fileRows[3])")
    refresh()
    button("IN MIX")
    assert val("H.work.compare~=nil")
    assert match_val("available") is False and match_val("state") == "UNAVAILABLE"
    assert match_val("gainDb") is None and match_val("appliedDb") == 0
    txt = all_text()
    assert "N/A" in txt and any("MATCH N/A / UPDATE DECK" == s for s in txt), txt
    button("MATCH")
    assert match_val("available") is False and val("H.work.msg") == "MATCH NEEDS NEW DECK"
    button("B")
    assert val("H.trial") == LOUD12_B and h.trim is None and val("H.trimCalls[#H.trimCalls]") is None
    assert abs(heard_db() - 5.9794) < .02
    button("A")
    assert not val("H.trial") and val("H.work.compare~=nil")
    button("CANCEL")
    assert not val("H.work.compare")

    h.exit()


with TemporaryDirectory() as tmp:
    entry = "last_draw = reaper.time_precise()\nloop()"
    script = Path(tmp) / build_panel.SCRIPT
    script.write_text(build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry),
                      encoding="utf-8")
    exercise(script)
    print("OK M02 MATCH: pre-FX RMS window, candidate-only trim, 12 dB match, silence, "
          "transient, +-24/60 dB limits, nonlinear FX, toggle, cleanup and old-deck fallback")
