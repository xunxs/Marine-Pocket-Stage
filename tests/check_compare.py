"""Verify IN MIX keeps original and candidate names, waveforms, playhead and offset."""
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

A = "C:/Lib/Pulse_A.wav"
B = "C:/Lib/LongTail_B.wav"

MOCK = r"""
local r=reaper
H.project,H.version,H.ext,H.global="A",0,{A={},B={}},{}
H.sel=1 H.exists=true H.ps=0 H.pos=0 H.projlen=20 H.seq=0 H.trial=nil H.restored=0
H.offline={} H.nowave={}
H.tr={{ID="a",name="KICK",IP_TRACKNUMBER=1,I_FXEN=1,D_VOL=1}}
H.files={
  ["C:/Lib/Pulse_A.wav"]={dur=0.12,wave=function(col) return col<=4 and 1 or 0 end},
  ["C:/Lib/LongTail_B.wav"]={dur=3.6,wave=function(col) return 0.8*(1-col/400) end},
  ["C:/Lib/NoWave_C.wav"]={dur=1.0},
  ["C:/Lib/Tiny_D.wav"]={dur=0.02,wave=function(col) return 0.5 end},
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
function r.SetMediaTrackInfo_Value(t,k,v) H.writes=(H.writes or 0)+1;t[k]=v end
function r.GetExtState(s,k) return H.global[k] or "" end
function r.SetExtState(s,k,v) H.global[k]=v end
function r.DeleteExtState(s,k) H.global[k]=nil end
function r.EnumProjects() return H.project end
function r.GetProjectStateChangeCount() return H.version end
function r.SetProjExtState(p,s,k,v) H.ext[H.project][k]=(v~="" and v or nil);H.version=H.version+1 end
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
function r.SetMediaItemInfo_Value(it,k,v) it[k]=v end
function r.GetSetMediaItemTakeInfo_String(it,k,v)
  if v~="" then it.takeName=v end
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
function r.PCM_Source_Destroy(src) H.freed=(H.freed or 0)+1 end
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
function r.MarineDeck_Compare(file,token,op)
  if op==0 then
    if not H.trial or token~=H.seq then return -1 end
    if H.restoreFail then return -1 end
    H.trial=nil;H.restored=H.restored+1;return 0
  end
  if op==2 then return H.trial and token==H.seq and token or -1 end
  if op==1 then
    if H.compareFail then return -1 end
    if token~=0 and (not H.trial or token~=H.seq) then return -1 end
    if H.offline[file] or not H.files[file] then return -1 end
    H.seq=H.seq+1;H.trial=file;return H.seq
  end
  return -1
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
function r.MarineDeck_Audition() return -1 end
function r.ReverseNamedCommandLookup() end
function r.NamedCommandLookup() return 0 end
function r.kbd_getTextFromCmd(id) return "Main "..id end
function r.GetToggleCommandStateEx() return 0 end
"""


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

    def monitor_name():
        found = [s for s, x, y, w, hh, sz in texts()
                 if s.endswith(".wav") and 285 <= y <= 315]
        return found[0] if found else None

    def duration_text():
        for s, x, y, w, hh, sz in texts():
            if 295 <= y <= 310 and re.fullmatch(r"\d+\.\d\d s", s):
                return s
        return None

    def progress_text():
        for s, x, y, w, hh, sz in texts():
            if 300 <= y <= 345 and re.fullmatch(r"\d+\.\d\d s", s):
                return s
        return None

    def button(name):
        refresh()
        for s, x, y, w, hh, sz in texts():
            if s == name and 295 <= y <= 353 and sz >= 12:
                click(x + w / 2, y + hh / 2)
                return
        raise AssertionError((name, texts()))

    def mix_original():
        return p.rt.eval("function() local c=H.work.compare; if not c or not c.original then return nil end; return H.work:mixTime(c.original) end")()

    def mix_candidate():
        return p.rt.eval("function() local c=H.work.compare; if not c or not c.candidate then return nil end; return H.work:mixTime(c.candidate) end")()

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
          for _,n in ipairs({"Pulse_A.wav","LongTail_B.wav","NoWave_C.wav","Tiny_D.wav"}) do
            w.fileRows[#w.fileRows+1]={path="C:/Lib/"..n,name=n,category="OTHER",kind="ONE SHOT",type="WAV",depth=0}
          end
          w.sample=nil;w.sampleRow=nil
          H.ps=0;H.offline={};H.nowave={};H.compareFail=nil;H.restoreFail=nil
          H.item={file="C:/Lib/Pulse_A.wav",C_LOCK=0,D_POSITION=10,D_LENGTH=0.2,B_LOOPSRC=0,
                  D_PLAYRATE=1,D_STARTOFFS=0.03,takeName="Take label"}
        """)
        refresh()

    def select_row(i):
        lua(f"H.work:selectSample(H.work.fileRows[{i}])")

    sample_view()
    work = h.work

    # Start in normal browsing with the long-tail candidate selected.
    select_row(2)
    assert work.sample.name == "LongTail_B.wav"
    assert not work.compare

    # IN MIX must keep both sides separately. Initially A is sounding, so
    # the main waveform shows the short original even though B is selected.
    button("IN MIX")
    assert work.compare and not work.compare.token and not h.trial
    refresh()
    assert monitor_name() == "Pulse_A.wav", (monitor_name(), all_text())
    assert duration_text() == "0.12 s", duration_text()
    assert "No waveform" not in all_text(), all_text()
    assert work.compare.original.name == "Pulse_A.wav"
    assert work.compare.candidate.name == "LongTail_B.wav"
    assert work.sample.name == "LongTail_B.wav"
    assert work.compare.original.wave[1] > .9 and work.compare.original.wave[64] == 0
    assert work.compare.candidate.wave[1] > .5 and work.compare.candidate.wave[64] > .5

    # B plays the long tail through the take.
    button("B")
    assert h.trial == B and work.compare.token
    assert work.compare.candidate.name == "LongTail_B.wav"
    h.ps, h.pos = 1, 10.04  # playing, 0.04 after item start plus 0.03 offset
    refresh()
    assert monitor_name() == "LongTail_B.wav", monitor_name()
    assert duration_text() == "3.60 s", duration_text()
    assert abs(mix_candidate() - 0.07) < 1e-6, mix_candidate()
    assert progress_text() == "0.07 s", progress_text()

    # Past the end of A but inside B: only B has a valid playhead.
    h.pos = 10.10
    refresh()
    assert abs(mix_candidate() - 0.13) < 1e-6, mix_candidate()
    assert progress_text() == "0.13 s", progress_text()

    # Switch back to A while playing. The waveform, name, duration and
    # playhead follow A, and the B candidate stays selected and available.
    restored = h.restored
    button("A")
    assert h.trial is None and h.restored == restored + 1
    assert not work.compare.token
    assert work.compare.candidate.name == "LongTail_B.wav"
    assert work.sample.name == "LongTail_B.wav"
    refresh()
    assert monitor_name() == "Pulse_A.wav", monitor_name()
    assert duration_text() == "0.12 s", duration_text()
    assert mix_original() is None, mix_original()
    assert progress_text() == "0.00 s", progress_text()
    h.pos = 10.04
    refresh()
    assert abs(mix_original() - 0.07) < 1e-6, mix_original()
    assert progress_text() == "0.07 s", progress_text()

    # Looping follows each side's own duration.
    lua("H.item.B_LOOPSRC=1")
    h.pos = 10.10
    refresh()
    assert abs(mix_original() - 0.01) < 1e-6, mix_original()
    assert progress_text() == "0.01 s", progress_text()
    lua("H.item.B_LOOPSRC=0")

    # B can be recalled from the preserved candidate slot.
    button("B")
    assert h.trial == B and work.compare.token
    h.pos = 10.10
    refresh()
    assert monitor_name() == "LongTail_B.wav", monitor_name()
    assert abs(mix_candidate() - 0.13) < 1e-6, mix_candidate()
    assert progress_text() == "0.13 s", progress_text()
    h.ps = 0

    # CANCEL restores the take and returns to ordinary sample browsing.
    restored = h.restored
    button("CANCEL")
    assert work.compare is None and h.trial is None and h.restored == restored + 1
    refresh()
    assert "TRACK LEVEL" not in all_text()
    assert work.sample.name == "LongTail_B.wav"

    # Escape cancels too.
    select_row(2)
    button("IN MIX")
    button("B")
    assert work.compare.token and h.trial == B
    h.ch = 27
    step()
    h.ch = 0
    refresh()
    assert work.compare is None and h.trial is None

    # A missing waveform is announced, never borrowed from the previous item.
    lua('H.nowave["C:/Lib/Pulse_A.wav"]=true')
    select_row(2)
    button("IN MIX")
    assert work.compare and work.compare.original.wave is None
    refresh()
    assert monitor_name() == "Pulse_A.wav", monitor_name()
    assert duration_text() == "0.12 s", duration_text()
    assert "No waveform" in all_text(), all_text()
    button("B")
    refresh()
    assert monitor_name() == "LongTail_B.wav" and "No waveform" not in all_text()
    button("A")
    refresh()
    assert monitor_name() == "Pulse_A.wav"
    assert "No waveform" in all_text(), all_text()
    assert work.compare.candidate.name == "LongTail_B.wav"
    assert work.sample.name == "LongTail_B.wav"
    button("CANCEL")

    # A candidate without peaks never keeps B's old waveform.
    lua('H.nowave["C:/Lib/Pulse_A.wav"]=nil')
    select_row(2)
    button("IN MIX")
    lua("H.work:listen(H.work.fileRows[3],0)")  # NoWave_C
    assert work.compare.token and work.compare.candidate.name == "NoWave_C.wav"
    assert work.compare.candidate.wave is None
    refresh()
    assert monitor_name() == "NoWave_C.wav", monitor_name()
    assert duration_text() == "1.00 s", duration_text()
    assert "No waveform" in all_text(), all_text()
    button("A")
    refresh()
    assert monitor_name() == "Pulse_A.wav" and "No waveform" not in all_text()
    button("CANCEL")

    # A candidate shorter than the take's start offset is rejected and the
    # original remains the sounding source.
    select_row(2)
    button("IN MIX")
    lua("H.work:listen(H.work.fileRows[4],0)")  # Tiny_D is 0.02s < 0.03s offset
    assert work.compare and not work.compare.token and h.trial is None
    assert work.msg == "SHORTER THAN OFFSET", work.msg
    refresh()
    assert monitor_name() == "Pulse_A.wav", monitor_name()
    assert work.compare.candidate.name == "LongTail_B.wav"
    # Rejected files cannot become the hidden +KEEP / drag selection.
    assert work.sample.name == work.sampleRow.name == work.compare.candidate.name
    lua("H.work:keepSampleInBasket(1)")
    assert work.pageStates.BASKET.slots[1].path == work.compare.candidate.path
    button("CANCEL")

    # Offline source cannot start IN MIX.
    select_row(2)
    lua('H.offline["C:/Lib/Pulse_A.wav"]=true')
    button("IN MIX")
    assert work.compare is None and h.trial is None
    assert work.msg == "SOURCE OFFLINE", work.msg
    lua('H.offline["C:/Lib/Pulse_A.wav"]=nil')

    # Offline candidate cannot be opened; A stays displayed and B works again
    # once the file returns.
    lua("H.work.sample=nil;H.work.sampleRow=nil")
    button("IN MIX")
    assert work.compare and not work.compare.token
    lua('H.offline["C:/Lib/LongTail_B.wav"]=true')
    lua("H.work:listen(H.work.fileRows[2],0)")
    assert work.compare and not work.compare.token and h.trial is None
    assert work.msg == "CANNOT OPEN AUDIO", work.msg
    refresh()
    assert monitor_name() == "Pulse_A.wav", monitor_name()
    lua('H.offline["C:/Lib/LongTail_B.wav"]=nil')
    lua("H.work:listen(H.work.fileRows[2],0)")
    assert work.compare.token and h.trial == B
    assert work.compare.candidate.name == "LongTail_B.wav"

    # A cached candidate that goes offline is rejected by the deck and the
    # main waveform stays on the original.
    button("A")
    assert not work.compare.token and h.trial is None
    lua('H.offline["C:/Lib/LongTail_B.wav"]=true')
    button("B")
    assert not work.compare.token and h.trial is None and work.compare
    assert work.msg == "CANNOT COMPARE FILE", work.msg
    refresh()
    assert monitor_name() == "Pulse_A.wav", monitor_name()
    lua('H.offline["C:/Lib/LongTail_B.wav"]=nil')
    button("B")
    assert work.compare.token and h.trial == B

    # Switching projects ends the comparison and restores the original.
    restored = h.restored
    h.project = "B"
    step(dt=.3)
    refresh()
    assert work.compare is None and h.trial is None and h.restored == restored + 1
    assert "TRACK LEVEL" not in all_text()
    h.project = "A"
    step(dt=.3)
    refresh()
    assert work.compare is None and h.trial is None

    h.exit()


with TemporaryDirectory() as tmp:
    entry = "last_draw = reaper.time_precise()\nloop()"
    script = Path(tmp) / build_panel.SCRIPT
    script.write_text(build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry),
                      encoding="utf-8")
    exercise(script)
    print("OK IN MIX A/B waveform, name, duration, playhead, offset, cancel, offline and project switch")
