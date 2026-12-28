"""L03 follow-project-tempo audition: shared tempo model, pitch-preserving
native speed changes, beat-aligned looping, original-speed fallback and UI.

Drives the assembled panel through gfx_preview with a mock of the deck
preview API that behaves like the native extension: the preview runs on a
real-time output timeline, reports the *source* position in milliseconds,
loops at the effective length and only accepts a rate change when the host
pitch-shift API is present.
"""
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_panel
import gfx_preview as gfx

MOCK = r"""
H.bpm,H.tsnum,H.tsden=150,4,4
H.ps,H.pos=0,0
H.project,H.ext,H.prefs="A",{A={},B={}},{}
H.version,H.fileReads,H.dirReads=0,0,0
H.starts,H.cue,H.gain,H.auto=0,0,-18,1
H.listening=nil;H.playing=nil
H.auditionInfo=1;H.failRate=false
H.auditions={}
H.durations={
  ["C:/Lib/Loops/Sync_Loop_120BPM_2bars.wav"]=4.0,
  ["C:/Lib/Loops/Roll_128BPM_4bars.wav"]=7.5,
  ["C:/Lib/Loops/Plain_Loop.wav"]=4.0,
  ["C:/Lib/Loops/Vox_128BPM_2bars.wav"]=2.0,
  ["C:/Lib/Loops/Loud_120BPM_2bars.wav"]=4.0,
  ["C:/Lib/Unknown/808.wav"]=0.5,
  ["C:/Lib/Unknown/Kick_125.wav"]=0.5,
  ["C:/Lib/Unknown/Vocal_Chop.wav"]=0.5,
}
H.lib={
  ["C:/Lib/"]={dirs={"Loops","Unknown"},files={}},
  ["C:/Lib/Loops/"]={dirs={},files={
    "Sync_Loop_120BPM_2bars.wav","Roll_128BPM_4bars.wav","Plain_Loop.wav",
    "Vox_128BPM_2bars.wav","Loud_120BPM_2bars.wav"}},
  ["C:/Lib/Unknown/"]={dirs={},files={"808.wav","Kick_125.wav","Vocal_Chop.wav"}},
}
function H.startPreview(path,gain,ms,auto,rate,preserve,loop)
  local dur=H.durations[path]
  if not dur or gain<-49 or gain>-12 or ms<0 or ms>=dur*1000 then return -1 end
  H.gain,H.auto=gain,auto
  H.playing={path=path,rate=rate,preserve=preserve,loop=loop,duration=dur,
    effective=dur/rate,startMs=ms,out=0,last=H.time,gain=gain,auto=auto}
  H.listening=path;H.starts=H.starts+1;H.cue=ms
  H.auditions[#H.auditions+1]={op="start",path=path,gain=gain,ms=ms,auto=auto,
    rate=rate,preserve=preserve,loop=loop}
  return ms
end
function H.advanceToNow()
  local p=H.playing
  -- A cold device can accept the stream before any audio block is delivered.
  -- Keep the panel clock running without accumulating output to catch up on.
  if p and H.holdAudio then p.last=H.time;return p end
  if p then p.out=p.out+(H.time-p.last);p.last=H.time end
  return p
end
function H.sourceMs(p)
  if H.holdAudio and p.out==0 then
    return math.floor((p.startMs*.001/p.rate)*p.rate*1000)
  end
  local src=(p.startMs/1000)+p.out*p.rate
  if p.loop then src=src%p.duration
  elseif src>=p.duration then return math.floor(p.duration*1000)+1 end
  return math.floor(src*1000)
end
function reaper.MarineDeck_Audition(path,gain,ms,auto)
  if ms==-2 then
    H.auditions[#H.auditions+1]={op="stop"}
    H.playing=nil;H.listening=nil;return -1
  end
  if ms==-1 then
    local p=H.advanceToNow()
    return p and H.sourceMs(p) or -1
  end
  if ms==-3 then
    H.gain,H.auto=gain,auto
    if H.playing then H.playing.gain,H.playing.auto=gain,auto end
    local p=H.advanceToNow()
    return p and H.sourceMs(p) or -1
  end
  if path=="" then
    local p=H.advanceToNow()
    if not p then return -1 end
    H.gain,H.auto=gain,auto;p.gain,p.auto=gain,auto
    p.startMs=ms;p.out=0;p.last=H.time;H.cue=ms
    H.auditions[#H.auditions+1]={op="seek",ms=ms,gain=gain,auto=auto}
    return ms
  end
  return H.startPreview(path,gain,ms,auto,1.0,true,false)
end
function reaper.MarineDeck_AuditionEx(path,gain,ms,auto,rateQ,preserve,loop)
  if path=="" then return -1 end
  local rate=rateQ/100000
  if rate~=1 and ((H.auditionInfo&1)==0 or H.failRate) then return -1 end
  return H.startPreview(path,gain,ms,auto,rate,preserve==1,loop==1)
end
function reaper.MarineDeck_AuditionInfo(what) return what==0 and H.auditionInfo or 0 end
H.AuditionEx=reaper.MarineDeck_AuditionEx
H.AuditionInfo=reaper.MarineDeck_AuditionInfo
function reaper.EnumProjects() return H.project end
function reaper.CountTracks() return 0 end
function reaper.GetTrack() return nil end
function reaper.GetTrackGUID() return "tr" end
function reaper.ValidatePtr2() return false end
function reaper.GetMediaTrackInfo_Value() return 0 end
function reaper.SetMediaTrackInfo_Value() end
function reaper.GetSetMediaTrackInfo_String(t,k) return true,t and t.name or "" end
function reaper.GetTrackColor() return 0 end
function reaper.SetOnlyTrackSelected() end
function reaper.IsTrackSelected() return false end
function reaper.SetTrackSelected() end
function reaper.GetSelectedTrack() return nil end
function reaper.SetMixerScroll() end
function reaper.GetProjectStateChangeCount() return H.version end
function reaper.GetExtState(s,k) return H.prefs[k] or "" end
function reaper.SetExtState(s,k,v) H.prefs[k]=v end
function reaper.DeleteExtState(s,k) H.prefs[k]=nil end
function reaper.SetProjExtState(p,s,k,v) H.ext[H.project][k]=(v~="" and v or nil);H.version=H.version+1 end
function reaper.GetProjExtState(p,s,k) return H.ext[H.project][k] and 1 or 0,H.ext[H.project][k] or "" end
function reaper.GetResourcePath() return H.root or "." end
function reaper.EnumInstalledFX(i) local t=H.fx and H.fx[i+1]; if not t then return false end return true,t[1],t[2] end
function reaper.TrackFX_GetCount() return 0 end
function reaper.TrackFX_GetFXName() return true,"FX" end
function reaper.TrackFX_GetEnabled() return true end
function reaper.TrackFX_GetOffline() return false end
function reaper.TrackFX_GetFloatingWindow() return nil end
function reaper.GetTrackNumSends() return 0 end
function reaper.GetTrackSendInfo_Value() return 0 end
function reaper.GetTrackSendName() return true,"" end
function reaper.GetCursorPosition() return 0 end
function reaper.GetToggleCommandState() return 0 end
function reaper.TrackCtl_SetToolTip(s) H.dropTip=tostring(s or '') end
function reaper.Main_OnCommand(c,f) H.clicks[#H.clicks+1]=c end
function reaper.GetPlayPosition() return H.pos end
function reaper.GetPlayState() return H.ps end
function reaper.Master_GetTempo() return H.bpm end
function reaper.GetProjectLength() return 60 end
function reaper.SetEditCurPos(t) H.pos=t end
function reaper.GetSet_LoopTimeRange2() return 0,0,0 end
function reaper.GetSetRepeatEx() return 0 end
function reaper.TimeMap2_timeToQN(p,t) return t*H.bpm/60 end
function reaper.TimeMap2_timeToBeats(p,t) return 0,0,4,0,4 end
function reaper.TimeMap_GetMeasureInfo() return 0 end
function reaper.TimeMap_GetTimeSigAtTime() return H.tsnum,H.tsden,H.bpm end
function reaper.CountTempoTimeSigMarkers() return 0 end
function reaper.GetMediaSourceLength(src) return H.durations[src] or 0.5,false end
function reaper.GetMediaSourceNumChannels() return 2 end
function reaper.new_array(n) return {} end
function reaper.PCM_Source_CreateFromFile(path) return path end
function reaper.PCM_Source_Destroy() end
function reaper.PCM_Source_GetPeaks(src,rate,at,ch,n,other,buf)
  for i=1,2*n*ch do buf[i]=.1 end
  return n | 0x100000
end
function reaper.EnumerateSubdirectories(path,i)
  H.dirReads=H.dirReads+1
  if i<0 then return nil end
  local e=H.lib[path]
  return e and e.dirs[i+1] or nil
end
function reaper.EnumerateFiles(path,i)
  H.fileReads=H.fileReads+1
  if i<0 then return nil end
  local e=H.lib[path]
  return e and e.files[i+1] or nil
end
function reaper.CF_GetClipboard(clear) return H.clip or "" end
function gfx.showmenu(s) H.menu=s;return H.response or 0 end
function reaper.GetUserInputs(title,n,caption,val)
  H.dialog={title=title,n=n,caption=caption,val=val}
  if H.cancel then H.cancel=false;return false,"" end
  return true,H.text~=nil and H.text or ""
end
function reaper.MB() return 7 end
function reaper.kbd_getTextFromCmd(id) return "Main "..id end
function reaper.NamedCommandLookup() return 0 end
function reaper.ReverseNamedCommandLookup() return "" end
function reaper.OpenMediaExplorer() return true end
function reaper.ValidatePtr() return true end
function reaper.TrackFX_CopyToTrack() end
function reaper.CountSelectedMediaItems() return 0 end
function reaper.EnumProjectMarkers3() return 0 end
function reaper.GetLastColorThemeFile() return "" end
function reaper.file_exists() return true end
function reaper.GetMousePosition() return 0,0 end
function reaper.UpdateArrange() end
function reaper.atexit(f) H.exit=f end
"""

MOCK += r"""
-- L04 placement mocks: virtual track, inserted items/takes, undo, external
-- arrange geometry and tempo map at the landing point.
H.tr=nil; H.items={}; H.undos=0; H.built=0; H.tempoAt=nil; H.clip=nil
H.zoom=100; H.cursor=0; H.arrangePos=0; H.hitFlags=0
function reaper.ValidatePtr2(_,t,_) return H.tr and t==H.tr end
function reaper.CountTracks() return H.tr and 1 or 0 end
function reaper.GetTrack(_,i) if i==0 then return H.tr end end
function reaper.GetSelectedTrack() return H.tr end
function reaper.GetMediaTrackInfo_Value(t,k)
  if k=="IP_TRACKNUMBER" then return t.IP_TRACKNUMBER or 1 end
  return t[k] or 0
end
function reaper.GetSetMediaTrackInfo_String(t,k) return true,t.name or "Track 1" end
function reaper.Undo_OnStateChangeEx2() H.undos=H.undos+1 end
function reaper.AddMediaItemToTrack(t)
  local it={track=t,take={},props={}}
  H.items[#H.items+1]=it; H.item=it; return it
end
function reaper.AddTakeToMediaItem(it) return it.take end
function reaper.SetMediaItemTake_Source(take,s) take.file=s; return true end
function reaper.GetMediaItemTake_Source(take) return take and take.file end
function reaper.SetMediaItemInfo_Value(it,k,v) it.props[k]=v end
function reaper.GetMediaItemInfo_Value(it,k) return it.props[k] or 0 end
function reaper.SetMediaItemTakeInfo_Value(take,k,v) take[k]=v end
function reaper.GetMediaItemTakeInfo_Value(take,k) return take[k] or 0 end
function reaper.GetSetMediaItemTakeInfo_String(take,k,v,set)
  if set then take[tostring(k)]=v end
  return true,tostring(take[tostring(k)] or "")
end
function reaper.UpdateItemInProject() end
function reaper.PCM_Source_BuildPeaks(src,mode) H.built=H.built+1; return 0 end
function reaper.GetCursorPosition() return H.cursor or 0 end
function reaper.GetHZoomLevel() return H.zoom or 100 end
function reaper.GetSet_ArrangeView2(_,set,x,x2)
  if x==0 and x2==0 then return 0,0 end
  return H.arrangePos or 0,(H.arrangePos or 0)+.02
end
function reaper.GetThingFromPoint(x,y) return H.tr,"arrange" end
function reaper.GetTrackFromPoint(x,y) return H.tr,H.hitFlags or 0 end
function reaper.GetMousePosition() return 991,300 end
function reaper.GetToggleCommandState() return 0 end
function reaper.MarineCanvas_Drop(x,y,r,b,dark,peaks)
  if r<=x then H.clip=nil;return end
  H.clip={x,y,r,b,peaks}
end
function reaper.TimeMap_GetTimeSigAtTime(p,t)
  if H.tempoAt and t then local v=H.tempoAt(t); if v then return 4,4,v end end
  return H.tsnum,H.tsden,H.bpm
end
function reaper.TimeMap2_timeToQN(p,t) return t*H.bpm/60 end
"""

SYNC = "C:/Lib/Loops/Sync_Loop_120BPM_2bars.wav"
ROLL = "C:/Lib/Loops/Roll_128BPM_4bars.wav"
PLAIN = "C:/Lib/Loops/Plain_Loop.wav"
VOX = "C:/Lib/Loops/Vox_128BPM_2bars.wav"
LOUD = "C:/Lib/Loops/Loud_120BPM_2bars.wav"
KICK = "C:/Lib/Unknown/Kick_125.wav"


def approx(a, b, eps=1e-6):
    return abs(float(a) - float(b)) <= eps


def start(code, size=(1280, 791)):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        entry = "last_draw = reaper.time_precise()\nloop()"
        assert entry in code
        script = root / build_panel.SCRIPT
        script.write_text(code.replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry), encoding="utf-8")
        with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
            p = gfx.PanelPreview(str(script), scale=1, dock_size=size, auto_dock=False)
    h = p.H
    h.root = "."
    return p, h


def check_model(code):
    p, h = start(code)
    work = h.work
    lua = lambda text, *args: p.rt.eval("function(w, ...) " + text + " end")(work, *args)

    # ---- Shared model: 4/4, 120 BPM, 2 bars, 4 s Loop at 150 BPM = 3.2 s ----
    m = lua("""
      local m=w.sampleSync.compute{duration=4,sourceBpm=120,targetBpm=150,sync=true,
        playing=false,userRate=1,loop=false,preserve=true}
      return m.rate,m.effectiveDuration,m.active,m.fallback,m.loop,m.beatLoop,
        m.loopQN,m.sourceBeats,m.tempoRate,m.preserve,m.changed,m.bars
    """)
    assert approx(m[0], 1.25) and approx(m[1], 3.2), m
    assert m[2] is True and m[3] is False and m[4] is False and m[5] is False
    assert approx(m[6], 8) and approx(m[7], 8) and approx(m[8], 1.25)
    assert m[9] is True and m[10] is True and approx(m[11], 2)

    # Half / double / pitch off / loop combinations keep one shared rate.
    for rate_user, exp_rate, exp_len in ((0.5, 0.625, 6.4), (1, 1.25, 3.2), (2, 2.5, 1.6)):
        m = lua("""
          local m=w.sampleSync.compute{duration=4,sourceBpm=120,targetBpm=150,sync=true,
            userRate=...,preserve=false,loop=true}
          return m.rate,m.effectiveDuration,m.loop,m.preserve,m.pitch,m.userRate
        """, rate_user)
        assert approx(m[0], exp_rate) and approx(m[1], exp_len), (rate_user, m)
        assert m[2] is True and m[3] is False and m[4] is False
    m = lua("""
      local m=w.sampleSync.compute{duration=4,sourceBpm=120,targetBpm=150,sync=false,userRate=1}
      return m.rate,m.effectiveDuration,m.active,m.fallback,m.loop
    """)
    assert approx(m[0], 1) and approx(m[1], 4) and m[2] is False and m[3] is False and m[4] is False
    # Playing forces the beat loop only when tempo following is active.
    m = lua("""
      local m=w.sampleSync.compute{duration=4,sourceBpm=120,targetBpm=150,sync=true,playing=true}
      return m.loop,m.beatLoop,m.startFraction
    """)
    assert m[0] is True and m[1] is True
    # Unknown / unsupported cases always fall back to the original speed.
    for args, reason in (
        ("{duration=4,targetBpm=150,sync=true}", "NO BPM"),
        ("{duration=4,sourceBpm=120,targetBpm=150,sync=true,native=false}", "NO STRETCH"),
        ("{duration=4,sourceBpm=120,targetBpm=20,sync=true}", "RATE RANGE"),
        ("{duration=4,sourceBpm=20,targetBpm=400,sync=true,userRate=2}", "RATE RANGE"),
        ("{duration=4,sourceBpm=120,targetBpm=150,sync=false,userRate=2,native=false}", "NO STRETCH"),
    ):
        m = lua("local m=w.sampleSync.compute(" + args + "); return m.rate,m.effectiveDuration,m.fallback,m.reason,m.active,m.loop")
        assert approx(m[0], 1) and approx(m[1], 4) and m[2] is True and m[3] == reason and m[4] is False and m[5] is False, (args, m)
    # 1.25x keeps pitch (shift 0); varispeed is flagged as PITCH off.
    d = lua("local i,t=w.sampleSync.describe(w.sampleSync.compute{duration=4,sourceBpm=120,targetBpm=150,sync=true}); return i,t")
    assert d[0] == "120→150  ×1.25" and d[1] == "PITCH", d
    d = lua("local i,t=w.sampleSync.describe(w.sampleSync.compute{duration=4,sourceBpm=120,targetBpm=150,sync=true,preserve=false}); return i,t")
    assert d[0] == "120→150  ×1.25" and d[1] == "VARISPEED", d
    d = lua("local i,t=w.sampleSync.describe(w.sampleSync.compute{duration=4,targetBpm=150,sync=true}); return i,t")
    assert d[0] == "原速 / ORIGINAL" and d[1] == "NO BPM", d
    d = lua("local i,t=w.sampleSync.describe(w.sampleSync.compute{duration=4,sourceBpm=120,targetBpm=150,sync=false}); return i,t")
    assert d[0] == "120 BPM 1.00x" and d[1] == "ORIGINAL", d
    # Phase helper: project quarter notes modulo the loop span.
    ph = lua("return w.sampleSync.phase(5,8), w.sampleSync.phase(8,8), w.sampleSync.phase(-1,8)")
    assert approx(ph[0], 0.625) and approx(ph[1], 0) and approx(ph[2], 0.875), ph
    print("OK: shared tempo / rate / effective duration model (120->150 BPM = 3.2 s)")


def check_first_block(code):
    p, h = start(code)
    w = h.work
    row = p.rt.table_from({"path": SYNC, "name": SYNC.split("/")[-1]})

    def step(dt):
        p.step(dt)
        assert not h.err, h.err

    step(.04)
    w.showSamples(w, True)
    w.fileFolder(w, "C:/Lib/Loops/")
    step(.04)
    # No Audio_IsRunning API. The native start result is only an offset.
    h.holdAudio = True
    w.listen(w, row, 0)
    step(.1)
    assert w.samplePos == 0 and not w.syncPlaying.audioWait
    step(.12)
    assert w.samplePos == 0 and w.syncPlaying.audioWait, "first block still missing at 220 ms"
    h.cancel = True
    w.editSourceBpm(w, w.sample, row)
    assert len(h.auditions) == 1 and w.syncPlaying.audioWait
    step(2.7)
    assert w.samplePos == 0 and h.starts == 1
    step(.12)
    assert w.msg == "AUDIO TIMEOUT" and not w.syncPlaying and not h.playing
    h.holdAudio = False
    step(.1)
    assert not w.playingFile and h.starts == 1
    w.selectSample(w, p.rt.table_from({"path": ROLL, "name": ROLL.split("/")[-1]}))
    assert w.sample.path == ROLL and not w.previewStatus(w, ROLL)

    # At 1.25x the native positionMs() round trip can truncate 55 to 54
    # before the first block. A waveform seek gets its own deadline.
    w.syncOn, h.holdAudio = True, True
    w.listen(w, row, .014)
    assert w.samplePos == 55 and h.playing.rate == 1.25
    assert h.sourceMs(h.playing) == 54
    step(.25)
    step(2.3)
    assert w.samplePos in (54, 55) and w.syncPlaying.audioWait
    w.listen(w, w.sample, .5)
    assert w.samplePos == 1999 and not w.syncPlaying.audioWait
    step(1.3)
    assert w.samplePos == 1999 and w.syncPlaying.audioWait
    h.holdAudio = False
    step(.08)
    assert 2098 <= w.samplePos <= 2100 and not w.syncPlaying.audioWait
    h.holdAudio = True
    step(.7)
    assert w.playingFile == SYNC and not w.syncPlaying.audioWait
    step(.4)
    assert not h.playing and not w.playingFile

    # A real loop wrap counts as progress even when the source offset falls.
    w.syncLoop, h.holdAudio = True, False
    w.listen(w, row, .99)
    step(.08)
    assert 57 <= w.samplePos <= 61
    h.holdAudio = True
    step(.3)
    assert not w.syncPlaying.audioWait
    step(.8)
    assert not h.playing
    # Legacy DLLs have no Ex entry point. Resume at 1x from the original zero.
    p.rt.execute("reaper.MarineDeck_AuditionEx=nil; reaper.MarineDeck_AuditionInfo=nil")
    w.listen(w, row, 0)
    step(1.4)
    assert w.samplePos == 0 and w.syncPlaying.audioWait
    h.holdAudio = False
    step(.08)
    assert 79 <= w.samplePos <= 81 and not w.syncPlaying.audioWait
    w.stopSample(w)
    assert [h.auditions[i].op for i in range(1, len(h.auditions) + 1)] == [
        "start", "stop", "start", "seek", "stop", "start", "stop", "start", "stop"]

    # At equal BPM both SYNC settings reuse the stream. The new setting
    # must govern the next transport transition even though the rate is 1x.
    p.rt.execute("reaper.MarineDeck_AuditionEx=H.AuditionEx; reaper.MarineDeck_AuditionInfo=H.AuditionInfo")
    h.bpm, h.holdAudio, w.syncLoop = 120, True, False
    w.listen(w, row, 0)
    for active in (False, True):
        w.syncToggle(w, "sync")
        assert w.syncPlaying.model.active == active
        calls = len(h.auditions)
        h.ps = 1
        step(.3)
        assert w.syncPlaying.audioWait and len(h.auditions) == calls
        h.ps = 0

    # Neither starting transport nor a tempo ramp can re-arm a cold cue.
    h.ps = 1
    step(2.8)
    assert not h.playing and w.msg == "AUDIO TIMEOUT" and len(h.auditions) == calls + 1
    w.listen(w, row, 0)
    assert w.syncPlaying.beatLoop
    calls = len(h.auditions)
    for bpm in (121, 122, 123):
        h.bpm = bpm
        step(.95)
        assert w.syncPlaying.audioWait and len(h.auditions) == calls
    step(.2)
    assert not h.playing and w.msg == "AUDIO TIMEOUT"
    w.listen(w, row, 0)
    step(.3)
    h.ps = 0
    step(.04)
    assert not h.playing and not w.syncPlaying and w.msg != "AUDIO TIMEOUT"

    # Once audio actually advances, align once to the latest tempo and beat.
    h.ps, h.pos, h.bpm = 1, 0, 120
    w.listen(w, row, 0)
    starts = h.starts
    h.pos, h.bpm = 2, 150  # 5 of 8 quarter notes => 2499 source milliseconds
    step(1.4)
    assert h.starts == starts and w.syncPlaying.audioWait
    h.holdAudio = False
    step(.08)
    assert h.playing.rate == 1.25 and h.playing.startMs == 2499 and w.syncPlaying.beatLoop
    step(.08)
    assert h.starts == starts + 1 and w.samplePos > 2499 and not w.syncPlaying.audioWait
    print("OK: first block wait, timeout, same-stream seek, loop wrap and SYNC transitions")


def check_audition(code):
    p, h = start(code, size=(1280, 1000))  # full waveform incl. both clocks
    work, fit = h.work, h.fit

    def step(x=-200, y=-200, cap=0, ch=0, dt=.04):
        if int(h.ps) & 1:
            h.pos = float(h.pos) + dt
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def click(x, y, right=False):
        a, b = fit.point(fit, x, y)
        step(a, b, 2 if right else 1)
        step(a, b, 0)

    def lua(text, *args):
        return p.rt.eval("function(w, ...) " + text + " end")(work, *args)

    def pref(key):
        v = h.prefs[key]
        return None if v is None else str(v)

    def wait(cond, frames=60):
        for _ in range(frames):
            if cond():
                return True
            step()
        return cond()

    def run(seconds, playing=False, dt=.04):
        for _ in range(int(round(seconds / dt))):
            step(dt=dt)

    def row(path):
        for r in work.fileRows.values():
            if r.path == path:
                return r
        raise AssertionError(("row not found", path))

    def entries(ymin=260, ymax=1100, sz=None):
        out = []
        for a in work.rackText.values():
            y = float(a[3])
            if ymin <= y <= ymax and (sz is None or float(a[6]) == sz):
                out.append((str(a[1]), float(a[2]), y, float(a[4]), float(a[5]), float(a[6])))
        out.sort(key=lambda r: (r[2], r[1]))
        return out

    def texts():
        return [a[0] for a in entries()]

    def button(name, ymin=260, ymax=1100):
        for s, x, y, w, hh, _ in entries(ymin, ymax):
            if s == name and x < work.sampleLeft:
                return x + w / 2, y + hh / 2
        raise AssertionError(("button not found", name, entries(260, 1100, 0)))

    def last(op=None):
        a = h.auditions[len(h.auditions)]
        if op:
            assert a["op"] == op, a
        return a

    def model(path=SYNC):
        return lua("""
          local m=w:sampleSyncModel(w.sample or {path=...}, nil)
          return m.rate,m.effectiveDuration,m.active,m.fallback,m.reason,m.loop,
            m.beatLoop,m.sourceBpm,m.targetBpm,m.startFraction,m.preserve,m.projectQN
        """, path)

    step()
    step()
    work.showSamples(work, True)
    work.fileFolder(work, "C:/Lib/Loops/")
    assert wait(lambda: work.scan is None and len(work.files) > 0)
    work.sampleWide = True
    work.offsets[3] = 0
    work.rackNext = None
    step()
    assert work.sampleWide and work.sampleLeft == 250
    assert p.rt.eval("function() return type(_G.H.work.sampleSync) end")() == "table"
    assert p.rt.eval("function() return rawget(_G, 'sampleSync') == nil end")()

    # ---- Default: original speed, click to listen immediately ----
    assert work.syncOn is False and work.syncPitch is True and work.syncLoop is False and work.syncRate == 1
    work.listen(work, row(SYNC), 0)
    a = last("start")
    assert a["path"] == SYNC and approx(a["rate"], 1.0) and a["preserve"] is True and a["loop"] is False and a["ms"] == 0
    assert work.playingFile == SYNC and work.samplePos == 0
    m = model()
    assert approx(m[0], 1) and approx(m[1], 4) and m[2] is False and m[3] is False
    run(3.9)
    assert work.playingFile == SYNC, "original speed must still be playing at 3.9 s"
    run(.16)
    assert work.playingFile is None and h.playing is None, "original preview ends at 4.0 s"
    assert last("stop")
    # Default UI text and duration.
    work.rackNext = None
    step()
    assert "ORIGINAL" in texts() and "120 BPM 1.00x" in texts(), texts()
    assert "4.00 s" in texts(), texts()
    assert {"SYNC", "PITCH", "LOOP", "HALF", "2X", "SRC"} <= set(texts())

    # Clicking the same playing row restarts from the start (old behaviour).
    work.listen(work, row(SYNC), 0)
    assert work.playingFile == SYNC
    work.listen(work, row(SYNC), 0)
    assert work.playingFile == SYNC and last("seek")["ms"] == 0
    starts = h.starts
    # A normal click (no ratio) on the playing row stops.
    work.listen(work, row(SYNC), None)
    assert work.playingFile is None and h.playing is None and h.starts == starts

    # ---- SYNC on, project stopped: direct audition at project tempo ----
    work.listen(work, row(SYNC), 0)
    click(*button("SYNC"))
    assert work.syncOn is True and pref("auditionSync") == "1"
    # Toggling SYNC restarted the current preview at 1.25x, not looping.
    a = last("start")
    assert approx(a["rate"], 1.25) and a["preserve"] is True and a["loop"] is False and a["ms"] == 0
    m = model()
    assert approx(m[0], 1.25) and approx(m[1], 3.2) and m[2] is True and m[3] is False and m[4] is None
    assert approx(m[7], 120) and approx(m[8], 150) and m[9] == 0 and m[10] is True
    step()
    assert "120→150  ×1.25" in texts() and "PITCH" in texts() and "3.20 s" in texts(), texts()
    assert "4.00 s" not in texts()
    # The waveform hover and elapsed readouts use the same scale as the
    # title. The engine continues to report source milliseconds.
    assert work.waveHeight >= 95
    def waveform_seconds():
        return float(next(a[0][:-2] for a in entries(work.waveY, work.waveY + 1) if a[0].endswith(" s")))

    step(*fit.point(fit, (work.sampleLeft + 4) / 2, work.waveY + 24))
    assert abs(waveform_seconds() - 1.60) < .02 and "3.20 s" in texts(), texts()
    # Effective length is 3.2 s, not the 4 s source length.
    work.stopSample(work)
    work.listen(work, row(SYNC), 0)
    assert work.playingFile == SYNC and work.samplePos == 0
    run(3.0)
    assert work.playingFile == SYNC, "still playing at 3.0 s"
    assert 3700 <= int(work.samplePos) <= 3800, work.samplePos  # source position = 3.0 * 1.25
    assert abs(waveform_seconds() - 3.0) < .06, texts()
    run(.16)  # 3.16 s
    assert work.playingFile == SYNC
    run(.08)  # 3.24 s -> past 3.2 s effective length
    assert work.playingFile is None and h.playing is None
    assert last("stop")

    # ---- LOOP toggle while stopped loops the synced preview ----
    click(*button("LOOP"))
    assert work.syncLoop is True and pref("auditionLoop") == "1"
    work.listen(work, row(SYNC), 0)
    a = last("start")
    assert approx(a["rate"], 1.25) and a["loop"] is True and a["ms"] == 0
    run(3.3)
    assert work.playingFile == SYNC, "looped synced preview keeps playing past 3.2 s"
    assert 70 <= int(work.samplePos) <= 170, work.samplePos  # (0.1 s * 1.25) -> ~125 ms
    run(3.2)
    assert work.playingFile == SYNC
    assert 60 <= int(work.samplePos) <= 180, work.samplePos
    work.stopSample(work)
    click(*button("LOOP"))
    assert work.syncLoop is False

    # ---- SYNC + project playing: beat-aligned loop from the current beat ----
    h.ps, h.pos = 1, 2.0  # 150 BPM: 2.0 s = 5 quarter notes; loop is 8 QN
    work.listen(work, row(SYNC), 0)
    a = last("start")
    assert approx(a["rate"], 1.25) and a["loop"] is True and a["preserve"] is True
    assert 2498 <= a["ms"] <= 2500, a  # 5/8 of the 4 s loop
    assert work.syncPlaying and work.syncPlaying.beatLoop is True
    m = model()
    assert approx(m[9], 0.625) and approx(m[11], 5.0) and m[6] is True
    step()

    def beat_phase_ok(tol_ms=60.0):
        # Source progress fraction equals project QN fraction inside the loop.
        eff, loop_qn = lua("local m=w.syncPlaying.model; return m.effectiveDuration,m.loopQN")
        dur = float(work.sample.duration)
        src_frac = (float(work.samplePos) / 1000.0) / dur
        qn = float(h.pos) * float(h.bpm) / 60.0
        proj_frac = (qn % float(loop_qn)) / float(loop_qn)
        d = abs(src_frac - proj_frac)
        d = min(d, 1 - d)
        return d * dur * 1000.0 <= tol_ms, (src_frac, proj_frac, work.samplePos, eff, loop_qn)

    for _ in range(5):
        run(.24, playing=True)
        ok, info = beat_phase_ok()
        assert ok, info
    # One full loop later the phase repeats and the loop wraps on the beat.
    run(1.24, playing=True)
    ok, info = beat_phase_ok()
    assert ok, info
    assert work.playingFile == SYNC and h.playing["loop"] is True
    # Check source beats land on the project beat grid (userRate 1).
    qn = float(h.pos) * float(h.bpm) / 60.0
    src_qn = float(work.samplePos) / 1000.0 * 120.0 / 60.0
    d = abs((src_qn - qn) % 8.0)
    assert min(d, 8.0 - d) < 0.02, (src_qn, qn, work.samplePos)

    # Tempo change during the beat loop restarts aligned at the new tempo.
    h.bpm = 120
    step()
    a = last("start")
    assert approx(a["rate"], 1.0) and a["loop"] is True
    assert work.syncPlaying.targetBpm == 120
    ok, info = beat_phase_ok()
    assert ok, info
    h.bpm = 150
    step()
    assert approx(last("start")["rate"], 1.25)

    # Playhead crossed a tempo marker. The edit cursor stayed at 0 (150 BPM).
    p.rt.execute("H.tempoAt=function(t) if t>0.1 then return 132 end end")
    step()
    assert approx(last("start")["rate"], 1.1) and work.syncPlaying.targetBpm == 132
    p.rt.execute("H.tempoAt=nil")
    step()
    assert approx(last("start")["rate"], 1.25)

    # Stopping the project ends the beat-loop preview with no residue.
    h.ps = 0
    step()
    assert work.playingFile is None and work.syncPlaying is None and h.playing is None
    assert last("stop")

    # ---- Transport starts during a stopped SYNC preview: re-align as loop ----
    h.pos = 1.0  # QN 2.5 -> phase 2.5/8 = 0.3125 -> 1250 ms
    work.listen(work, row(SYNC), 0)
    a = last("start")
    assert a["loop"] is False and a["ms"] == 0 and approx(a["rate"], 1.25)
    h.ps = 1
    step()
    a = last("start")
    qn = float(h.pos) * 150.0 / 60.0
    exp_ms = int(((qn % 8.0) / 8.0) * (4 * 1000 - 1))
    assert a["loop"] is True and abs(a["ms"] - exp_ms) <= 1, (a, exp_ms, h.pos)
    assert work.syncPlaying.beatLoop is True
    h.ps = 0
    step()
    assert work.playingFile is None and h.playing is None

    # ---- Half / double / pitch off through the UI ----
    click(*button("HALF"))
    assert work.syncRate == 0.5 and pref("auditionRate") == "0.5"
    work.listen(work, row(SYNC), 0)
    a = last("start")
    assert approx(a["rate"], 0.625) and a["preserve"] is True and a["loop"] is False, a
    step()
    assert "120→150  ×0.625" in texts() and "6.40 s" in texts(), texts()
    click(*button("2X"))
    assert work.syncRate == 2 and pref("auditionRate") == "2"
    a = last("start")  # restart with the new rate
    assert approx(a["rate"], 2.5) and a["preserve"] is True, a
    step()
    assert "120→150  ×2.50" in texts() and "1.60 s" in texts(), texts()
    click(*button("PITCH"))
    assert work.syncPitch is False and pref("auditionPitch") == "0"
    a = last("start")
    assert approx(a["rate"], 2.5) and a["preserve"] is False, a
    step()
    assert "VARISPEED" in texts() and texts().count("PITCH") == 1, texts()
    click(*button("PITCH"))
    assert work.syncPitch is True and pref("auditionPitch") == "1"
    click(*button("2X"))  # toggle off -> 1x
    assert work.syncRate == 1 and pref("auditionRate") == "1"
    a = last("start")
    assert approx(a["rate"], 1.25), a
    step()
    assert "3.20 s" in texts() and "PITCH" in texts(), texts()
    click(*button("HALF"))
    assert work.syncRate == 0.5
    click(*button("HALF"), right=True)
    assert work.syncRate == 1

    # Preferences reload from ExtState (per machine, not in the project).
    lua("w.syncPrefs=nil; w.syncDenied=nil")
    assert work.syncOn is True and work.syncPitch is True and work.syncLoop is False and work.syncRate == 1
    assert not any(str(k).startswith("audition") for k in h.ext["A"]), h.ext

    # ---- Waveform seek keeps the stream and reports the source position ----
    work.stopSample(work)
    work.listen(work, row(SYNC), 0)
    run(.8)
    assert 990 <= int(work.samplePos) <= 1010, work.samplePos
    starts = h.starts
    work.listen(work, work.sample, 0.5)
    s = last("seek")
    assert s["ms"] == 1999 and h.starts == starts
    assert work.samplePos == 1999
    run(.4)
    assert 2480 <= int(work.samplePos) <= 2520, work.samplePos
    # With LOOP on, the waveform position wraps at the loop point.
    click(*button("LOOP"))
    assert last()["op"] == "start" and last()["loop"] is True
    work.listen(work, work.sample, 0.75)
    a = last()
    assert a["op"] == "start" and a["ms"] == 2999 and a["loop"] is True, a
    run(1.0)
    assert 220 <= int(work.samplePos) <= 280, work.samplePos  # (2999 + 1000*1.25) % 4000
    assert h.playing["loop"] is True
    click(*button("LOOP"))

    # ---- Gain changes and mute use the existing preview path ----
    work.setListen(work, -12, True)
    assert h.playing["gain"] == -12 and h.playing["auto"] == 1
    work.setListen(work, -12, False)
    assert h.playing["auto"] == 0
    work.setListen(work, -49, True)
    work.stopSample(work)
    starts = h.starts
    work.listen(work, row(SYNC), 0)
    assert work.playingFile is None and h.starts == starts and work.msg == "PREVIEW MUTED"
    work.setListen(work, -18, True)
    work.stopSample(work)

    # ---- Rapid sample switching leaves exactly one preview ----
    before_starts = int(h.starts)
    work.listen(work, row(SYNC), 0)
    work.listen(work, row(ROLL), 0)
    work.listen(work, row(PLAIN), 0)
    work.listen(work, row(SYNC), 0)
    assert h.playing["path"] == SYNC and work.playingFile == SYNC
    assert work.syncPlaying["path"] == SYNC and int(h.starts) == before_starts + 4
    assert approx(h.playing["rate"], 1.25)
    starts_list = [h.auditions[i] for i in range(1, len(h.auditions) + 1) if h.auditions[i]["op"] == "start"]
    prev_start = starts_list[-2]
    assert prev_start["path"] == PLAIN and approx(prev_start["rate"], 1.0), prev_start
    assert work.msg is None or "UNKNOWN" not in work.msg
    # Selecting another sample stops the preview cleanly.
    work.selectSample(work, row(ROLL))
    assert work.playingFile is None and h.playing is None and work.syncPlaying is None
    assert last("stop")
    # stopSample is idempotent and sampleTick does nothing afterwards.
    work.stopSample(work)
    before = len(h.auditions)
    run(.2)
    assert len(h.auditions) == before and work.playingFile is None

    # ---- Limiter / auto level settings are passed unchanged at any rate ----
    work.setListen(work, -12, True)
    work.listen(work, row(LOUD), 0)
    a = last("start")
    assert a["path"] == LOUD and approx(a["rate"], 1.25) and a["gain"] == -12 and a["auto"] == 1
    work.stopSample(work)
    work.setListen(work, -18, True)

    print("OK: original-speed default, SYNC stopped/playing, beat loop, half/double, pitch, seek, gain, rapid switching")


def check_unknown_and_fallback(code):
    p, h = start(code)
    work, fit = h.work, h.fit

    def step(x=-200, y=-200, cap=0, ch=0, dt=.04):
        if int(h.ps) & 1:
            h.pos = float(h.pos) + dt
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def click(x, y, right=False):
        a, b = fit.point(fit, x, y)
        step(a, b, 2 if right else 1)
        step(a, b, 0)

    def lua(text, *args):
        return p.rt.eval("function(w, ...) " + text + " end")(work, *args)

    def pref(key):
        v = h.prefs[key]
        return None if v is None else str(v)

    def wait(cond, frames=60):
        for _ in range(frames):
            if cond():
                return True
            step()
        return cond()

    def run(seconds, playing=False, dt=.04):
        for _ in range(int(round(seconds / dt))):
            step(dt=dt)

    def row(path):
        for r in work.fileRows.values():
            if r.path == path:
                return r
        raise AssertionError(("row not found", path))

    def texts():
        if not work.rackText:
            return []
        return [str(a[1]) for a in work.rackText.values()]

    def button(name, ymin=260, ymax=1100):
        for a in work.rackText.values():
            if str(a[1]) == name and a[10] and ymin <= float(a[3]) <= ymax:
                return float(a[2]) + float(a[4]) / 2, float(a[3]) + float(a[5]) / 2
        raise AssertionError(("button not found", name, texts()))

    def model(path):
        return lua("""
          local m=w:sampleSyncModel(w.sample or {path=...}, nil)
          return m.rate,m.effectiveDuration,m.active,m.fallback,m.reason,m.sourceBpm,
            m.manualBpm,m.extension,m.loop,m.stretch
        """, path)

    def last():
        return h.auditions[len(h.auditions)]

    step()
    step()
    work.showSamples(work, True)
    work.fileFolder(work, "C:/Lib/Loops/")
    assert wait(lambda: work.scan is None and len(work.files) > 0)
    work.sampleWide = True
    work.offsets[3] = 0
    work.rackNext = None
    step()

    # ---- Unknown source BPM: SYNC prompts for a manual value ----
    work.selectSample(work, row(PLAIN))
    work.syncOn = True
    work.saveSampleSyncSettings(work)
    work.rackNext = None
    step()
    m = model(PLAIN)
    assert approx(m[0], 1) and approx(m[1], 4) and m[2] is False and m[3] is True and m[4] == "NO BPM"
    assert "原速 / ORIGINAL" in texts() and "NO BPM" in texts(), texts()
    assert "4.00 s" in texts(), texts()
    step(*fit.point(fit, *button("SYNC")))
    assert work.hover == "ORIGINAL / NO BPM"
    step(*fit.point(fit, *button("AUTO")))
    assert "PREVIEW ONLY" in work.hover

    # Cancelling the dialog leaves the manual tags untouched and keeps ORIGINAL.
    h.cancel = True
    h.text = "120"
    click(*button("SRC"))
    assert h.dialog and "SOURCE BPM" in h.dialog["title"]
    assert "20-400" in h.dialog["caption"]
    assert pref("sampleMetaFix1") is None
    m = model(PLAIN)
    assert m[3] is True and m[4] == "NO BPM" and approx(m[1], 4)

    # Invalid input is rejected.
    h.text = "999"
    click(*button("SRC"))
    assert work.msg == "INVALID BPM 20-400"
    assert pref("sampleMetaFix1") is None

    # Manual BPM 120: shared tags and the model pick it up immediately.
    h.text = "120"
    click(*button("SRC"))
    assert work.msg == "BPM SAVED"
    stored = pref("sampleMetaFix1") or ""
    assert PLAIN + "\t120\t\t" in stored, stored
    m = model(PLAIN)
    assert approx(m[0], 1.25) and approx(m[1], 3.2) and m[2] is True and m[3] is False, m
    assert approx(m[5], 120) and m[6] is True
    step()
    assert "120→150  ×1.25" in texts() and "3.20 s" in texts(), texts()
    assert "120" in lua("return w:metaTagText(...)", PLAIN)

    # The manual value is used by the preview too.
    work.listen(work, row(PLAIN), 0)
    a = last()
    assert a["op"] == "start" and approx(a["rate"], 1.25) and a["loop"] is False, a
    run(3.16)
    assert work.playingFile == PLAIN
    run(.08)
    assert work.playingFile is None

    # ---- Manual BPM wins over the parsed tag, and clearing restores it ----
    work.selectSample(work, row(VOX))
    work.listen(work, row(VOX), 0)
    a = last()
    assert approx(a["rate"], 150 / 128.0, 1e-5), a
    m = model(VOX)
    assert approx(m[5], 128) and m[6] is False
    h.text = "120"
    work.editSourceBpm(work, work.sample, work.sampleRow)
    m = model(VOX)
    assert approx(m[5], 120) and m[6] is True
    assert approx(m[0], 1.25) and approx(m[1], 1.6)  # 2.0 s / 1.25
    a = last()
    assert a["op"] == "start" and approx(a["rate"], 1.25), a  # restarted at the new rate
    # Right click SRC clears only the manual BPM.
    click(*button("SRC"), right=True)
    m = model(VOX)
    assert approx(m[5], 128) and m[6] is False
    assert approx(m[0], 150 / 128.0, 1e-5)
    assert lua("return w:metaTagText(...)", VOX).startswith("128 ")
    assert VOX not in (pref("sampleMetaFix1") or "")

    # Editing BPM keeps other manual tags for the same file.
    lua("w:metaSetFix(..., {bpm=125,keyRoot='F',keyMode='minor',bars=2}, 'TAGS SAVED')", VOX)
    lua("w.metaCache={}")
    h.text = "120"
    lua("w:editSourceBpm({path=..., name='Vox_128BPM_2bars.wav'})", VOX)
    stored = pref("sampleMetaFix1") or ""
    assert VOX + "\t120\tFm\t2" in stored, stored
    m = model(VOX)
    assert approx(m[5], 120) and m[6] is True
    lua("w:metaSetFix(..., nil, 'TAGS AUTO')", VOX)
    lua("w.metaCache={}")

    # ---- SYNC on with unknown tempo: clicking SYNC opens the BPM prompt ----
    work.stopSample(work)
    work.syncOn = False
    work.saveSampleSyncSettings(work)
    work.fileFolder(work, "C:/Lib/Unknown/")
    assert wait(lambda: work.scan is None and len(work.files) > 0)
    work.offsets[3] = 0
    work.selectSample(work, row(KICK))
    work.rackNext = None
    step()
    assert "ORIGINAL" in texts() and "? BPM 1.00x" in texts(), texts()  # bare number stays a candidate
    m = model(KICK)
    assert m[5] is None and approx(m[1], 0.5)
    # Clicking SYNC with an unknown tempo opens the BPM prompt and says so.
    h.cancel = True
    h.text = "125"
    click(*button("SYNC"))
    assert work.syncOn is True and work.msg == "SOURCE BPM UNKNOWN / ENTER BPM", work.msg
    assert h.dialog and "SOURCE BPM" in h.dialog["title"]
    m = model(KICK)
    assert m[3] is True and m[4] == "NO BPM", m
    step()
    assert "原速 / ORIGINAL" in texts() and "NO BPM" in texts(), texts()
    # Entering the manual value from the prompt activates SYNC immediately.
    h.text = "125"
    click(*button("SRC"))
    assert work.msg == "BPM SAVED"
    m = model(KICK)
    assert approx(m[5], 125) and approx(m[0], 1.2) and approx(m[1], 0.5 / 1.2), m
    assert KICK + "\t125\t\t" in (pref("sampleMetaFix1") or "")
    lua("w:metaSetFix(..., nil, 'TAGS AUTO')", KICK)
    lua("w.metaCache={}")

    # ---- Old extension without MarineDeck_AuditionEx ----
    work.fileFolder(work, "C:/Lib/Loops/")
    assert wait(lambda: work.scan is None and len(work.files) > 0)
    work.offsets[3] = 0
    work.selectSample(work, row(SYNC))
    work.listen(work, row(SYNC), 0)
    p.rt.execute("reaper.MarineDeck_AuditionEx=nil; reaper.MarineDeck_AuditionInfo=nil")
    assert work.sampleNativeSync(work, ) == (False, False)
    m = model(SYNC)
    assert approx(m[0], 1) and approx(m[1], 4) and m[2] is False and m[3] is True
    assert m[4] == "NO STRETCH" and m[7] is False and m[8] is False
    work.syncToggle(work, "sync")  # off then on clears the denied flag
    work.syncToggle(work, "sync")
    work.rackNext = None
    step()
    assert "原速 / ORIGINAL" in texts() and "OLD DECK" in texts(), texts()
    assert "4.00 s" in texts(), texts()
    work.stopSample(work)
    starts = h.starts
    work.listen(work, row(SYNC), 0)
    a = last()
    assert a["op"] == "start" and approx(a["rate"], 1.0) and a["loop"] is False and a["ms"] == 0
    assert h.starts == starts + 1
    run(3.16)
    assert work.playingFile == SYNC
    run(.88)  # 4.04 s: original speed length
    assert work.playingFile is None
    p.rt.execute("reaper.MarineDeck_AuditionEx=H.AuditionEx; reaper.MarineDeck_AuditionInfo=H.AuditionInfo")

    # ---- New extension, host without pitch shift API ----
    h.auditionInfo = 0
    work.stopSample(work)
    work.rackNext = None
    step()
    assert "原速 / ORIGINAL" in texts() and "NO STRETCH" in texts(), texts()
    m = model(SYNC)
    assert m[3] is True and m[4] == "NO STRETCH" and m[7] is True and approx(m[0], 1)
    work.listen(work, row(SYNC), 0)
    a = last()
    assert a["op"] == "start" and approx(a["rate"], 1.0) and a["loop"] is False, a
    run(3.96)
    assert work.playingFile == SYNC
    run(.12)
    assert work.playingFile is None
    h.auditionInfo = 1

    # ---- Host refuses the rate at runtime: retry original, say so ----
    work.stopSample(work)
    h.failRate = True
    work.listen(work, row(SYNC), 0)
    a = last()
    assert a["op"] == "start" and approx(a["rate"], 1.0) and a["loop"] is False, a
    assert work.msg == "ORIGINAL / 原速"
    m = model(SYNC)
    assert m[3] is True and m[4] == "NO STRETCH" and approx(m[0], 1)
    work.rackNext = None
    step()
    assert "原速 / ORIGINAL" in texts(), texts()
    work.stopSample(work)
    h.failRate = False
    work.syncToggle(work, "sync")  # clears the denied flag
    work.syncToggle(work, "sync")

    # ---- Rate outside the supported range falls back to original ----
    h.bpm = 20
    m = model(SYNC)
    assert m[3] is True and m[4] == "RATE RANGE" and approx(m[0], 1) and approx(m[1], 4)
    work.rackNext = None
    step()
    assert "原速 / ORIGINAL" in texts() and "RATE RANGE" in texts(), texts()
    work.stopSample(work)
    work.listen(work, row(SYNC), 0)
    assert approx(last()["rate"], 1.0)
    work.stopSample(work)
    h.bpm = 400
    work.syncToggle(work, "double")  # 2x -> 400/120*2 = 6.67x, too fast
    m = model(SYNC)
    assert m[3] is True and m[4] == "RATE RANGE" and approx(m[0], 1)
    work.syncToggle(work, "double")
    h.bpm = 150
    work.syncToggle(work, "sync")  # SYNC off again

    print("OK: unknown BPM manual entry, manual priority, old-extension / no-stretch / runtime / range fallback")


def check_beat_grid(code):
    p, h = start(code)
    work, fit = h.work, h.fit

    def step(x=-200, y=-200, cap=0, ch=0, dt=.04):
        if int(h.ps) & 1:
            h.pos = float(h.pos) + dt
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def lua(text, *args):
        return p.rt.eval("function(w, ...) " + text + " end")(work, *args)

    def wait(cond, frames=60):
        for _ in range(frames):
            if cond():
                return True
            step()
        return cond()

    def row(path):
        for r in work.fileRows.values():
            if r.path == path:
                return r
        raise AssertionError(("row not found", path))

    step()
    step()
    work.showSamples(work, True)
    work.fileFolder(work, "C:/Lib/Loops/")
    assert wait(lambda: work.scan is None and len(work.files) > 0)
    work.sampleWide = True
    work.offsets[3] = 0
    work.syncOn = True
    work.syncPitch = True
    work.syncLoop = False
    work.syncRate = 1
    work.saveSampleSyncSettings(work)

    cases = [
        (SYNC, 120.0, 4.0, 150.0, 1.0, 0.0),
        (SYNC, 120.0, 4.0, 100.0, 1.0, 1.3),
        (SYNC, 120.0, 4.0, 150.0, 0.5, 0.7),
        (SYNC, 120.0, 4.0, 150.0, 2.0, 2.1),
        (ROLL, 128.0, 7.5, 150.0, 1.0, 3.0),
        (ROLL, 128.0, 7.5, 90.0, 1.0, 4.4),
    ]
    for path, src_bpm, dur, target, user_rate, start_pos in cases:
        h.bpm, h.ps, h.pos = target, 1, start_pos
        work.syncRate = user_rate
        work.stopSample(work)
        work.listen(work, row(path), 0)
        a = h.auditions[len(h.auditions)]
        rate = (target / src_bpm) * user_rate
        assert a["op"] == "start" and approx(a["rate"], rate, 1e-5) and a["loop"] is True, (path, a)
        # Effective duration is source length / rate; loop span in project QN.
        eff = dur / rate
        loop_qn = eff * target / 60.0
        for _ in range(12):
            step(dt=.07)
            step(dt=.04)
            m = lua("""
              local m=w:sampleSyncModel(w.sample,nil)
              return m.rate,m.effectiveDuration,m.loopQN,m.beatLoop,m.active
            """)
            assert approx(m[0], rate, 1e-5) and approx(m[1], eff, 1e-5) and approx(m[2], loop_qn, 1e-5)
            assert m[3] is True and m[4] is True
            # Source progress fraction matches the project phase inside the loop.
            src_frac = (float(work.samplePos) / 1000.0) / dur
            qn = float(h.pos) * target / 60.0
            proj_frac = (qn % loop_qn) / loop_qn
            d = abs(src_frac - proj_frac)
            d = min(d, 1 - d)
            assert d * dur < 0.012, (path, target, user_rate, h.pos, work.samplePos, src_frac, proj_frac)
        work.stopSample(work)
    h.ps, h.bpm, h.pos = 0, 150, 0
    print("OK: beat grid alignment across tempos, half/double rates and 4-bar loops")


def check_ui_layout(code):
    p, h = start(code)
    work, fit = h.work, h.fit

    def step(x=-200, y=-200, cap=0, ch=0, dt=.04):
        if int(h.ps) & 1:
            h.pos = float(h.pos) + dt
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def wait(cond, frames=60):
        for _ in range(frames):
            if cond():
                return True
            step()
        return cond()

    step()
    step()
    work.showSamples(work, True)
    work.fileFolder(work, "C:/Lib/Loops/")
    assert wait(lambda: work.scan is None and len(work.files) > 0)
    work.sampleWide = True
    work.offsets[3] = 0
    work.syncOn = True
    work.saveSampleSyncSettings(work)
    work.selectSample(work, work.fileRows[1])
    work.rackNext = None
    step()
    # Sync strip sits between the waveform and the gain row, inside the left pane.
    entries = []
    for a in work.rackText.values():
        entries.append((str(a[1]), float(a[2]), float(a[3]), float(a[4]), float(a[5]), float(a[6])))
    buttons = {s: (x, y, w, hh) for s, x, y, w, hh, sz in entries if x < work.sampleLeft and sz >= 12}
    for name in ("SYNC", "PITCH", "LOOP", "HALF", "2X", "SRC"):
        assert name in buttons, (name, sorted(buttons))
    # Buttons stay in the monitor pane and never overlap each other.
    xs = [(buttons[n][0], buttons[n][0] + buttons[n][2]) for n in ("SYNC", "PITCH", "LOOP", "HALF", "2X")]
    assert xs[0][0] >= 10 and xs[-1][1] <= work.sampleLeft, xs
    for i in range(len(xs) - 1):
        assert xs[i][1] <= xs[i + 1][0], xs
    assert all(buttons[n][1] >= 260 for n in buttons)
    # The waveform still has room and the list rows are untouched.
    assert work.waveHeight >= 30 and work.syncY and work.syncY > work.waveY
    assert len(work.fileRows) >= 5
    assert work.sampleLeft == 250
    work.syncOn = False
    work.saveSampleSyncSettings(work)
    print("OK: expanded browser sync strip layout")



def check_drop_sync(code):
    p, h = start(code)
    work = h.work

    def step(x=-200, y=-200, cap=0, ch=0, dt=.04):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def wait(cond, frames=120):
        for _ in range(frames):
            if cond():
                return True
            step()
        return cond()

    def lua(text, *args):
        return p.rt.eval("function(w, ...) " + text + " end")(work, *args)

    step()
    step()
    work.showSamples(work, True)
    work.fileFolder(work, "C:/Lib/Loops/")
    assert wait(lambda: work.scan is None and len(work.files) > 0)
    work.sampleWide = True
    work.offsets[3] = 0
    work.rackNext = None
    step()
    work.rackWide = True
    work.proj = h.project
    p.rt.execute("H.tr={IP_TRACKNUMBER=1,name='Track 1',I_TCPY=80,I_TCPH=60,I_FREEMODE=0,I_NUMFIXEDLANES=3}")

    def setup(sync=False, rate=1, pitch=True, loop=False, bpm=150, tsnum=4, tsden=4):
        h.bpm = bpm
        h.tsnum, h.tsden = tsnum, tsden
        work.syncOn, work.syncRate = sync, rate
        work.syncPitch, work.syncLoop = pitch, loop
        work.saveSampleSyncSettings(work)
        p.rt.execute("""H.items={}; H.undos=0; H.built=0; H.pos=0; H.sel='keep'; H.ps=0;
          H.clip=nil; H.dropTip=nil; H.tempoAt=nil; H.cursor=0; H.arrangePos=0; H.hitFlags=0;
          H.tr.I_FREEMODE=0; H.tr.I_NUMFIXEDLANES=3""")

    def drop(name, pos=4.0, lane=None, mode="arrange", cancel_right=False, cursor=0):
        # mode "arrange" / "lane" go through the external arrange geometry;
        # mode "mixer" drops onto the internal track row at the edit cursor.
        path = "C:/Lib/Loops/" + name
        res = p.rt.eval("""function(w,path,pos,lane,mode,cancelRight,cursor)
          local row
          for _,r in ipairs(w.fileRows) do if r.path==path then row=r end end
          assert(row, "row missing "..path)
          H.cursor=cursor or 0
          H.arrangePos=pos or 0
          if mode=="lane" then
            H.tr.I_FREEMODE=2; H.tr.I_NUMFIXEDLANES=3; H.hitFlags=(lane or 1)<<8
          else
            H.tr.I_FREEMODE=0; H.hitFlags=0
          end
          w.rackWide=true; w.right=false; w.down=true; w.left=false
          w.x,w.y=100,100
          -- Each gesture starts back on the sample, including when the
          -- previous release was over the very same arrange position.
          gfx.mouse_x,gfx.mouse_y=100,100
          w:beginDrop("SAMPLE",nil,row,row.name)
          w.x,w.y=140,140
          if mode=="mixer" then
            gfx.mouse_x,gfx.mouse_y=200,300; w.dropRow=H.tr
          else
            gfx.mouse_x,gfx.mouse_y=-75,-75; w.dropRow=nil
          end
          local label,shape,m={"",nil,nil}
          local clipOn=0
          if cancelRight then
            w.right=true; w:dropFrame()
          else
            w:dropFrame()
            label=tostring(H.dropTip or w.dropLine or "")
            m=w.cargo and w.cargo.syncModel
            shape=H.clip and (H.clip[3]-H.clip[1]) or nil
            clipOn=H.clip and 1 or 0
            w.down=false; w:dropFrame()
          end
          local out={label=label,width=shape,items=#H.items,undos=H.undos,built=H.built,
            clip=clipOn,pos=H.pos,sel=H.sel,ps=H.ps}
          if m then out.rate=m.rate;out.len=m.effectiveDuration;out.active=m.active
            out.fallback=m.fallback;out.preserve=m.preserve;out.loop=m.loop end
          local it=H.items[#H.items]
          if it then
            out.dpos=it.props.D_POSITION;out.dlen=it.props.D_LENGTH
            out.loop2=it.props.B_LOOPSRC;out.lane=it.props.I_FIXEDLANE
            out.rate2=it.take.D_PLAYRATE;out.ppitch=it.take.B_PPITCH
            out.pitch=it.take.D_PITCH;out.track=it.track.name;out.file=it.take.file
            out.tname=it.take.P_NAME
          end
          w:clearDrop()
          return out
        end""")(work, path, pos, lane, mode, cancel_right, cursor)
        return res

    # ---- Original placement (SYNC off): 4 s stays 4 s at rate 1 ----
    setup(sync=False)
    r = drop("Sync_Loop_120BPM_2bars.wav", pos=4.0)
    assert r["items"] == 1 and r["undos"] == 1, r
    assert approx(r["dlen"], 4.0) and approx(r["rate2"], 1.0) and approx(r["dpos"], 4.0), r
    assert "ORIGINAL" in r["label"] and "1.00x" in r["label"] and "4.00 s" in r["label"], r["label"]
    assert r["width"] == 400 and r["clip"] == 1, r
    assert r["ppitch"] == 1 and r["loop2"] == 0 and r["pitch"] == 0, r
    assert r["file"] == SYNC and r["track"] == "Track 1" and r["built"] > 0, r
    assert r["pos"] == 0 and r["sel"] == "keep", r

    # ---- SYNC placement at 150 BPM: 120 BPM 2-bar 4 s -> 3.2 s at 1.25x ----
    setup(sync=True, bpm=150)
    r = drop("Sync_Loop_120BPM_2bars.wav", pos=4.0)
    assert r["items"] == 1 and r["undos"] == 1, r
    assert approx(r["dlen"], 3.2) and approx(r["rate2"], 1.25) and approx(r["dpos"], 4.0), r
    assert approx(r["len"], 3.2) and approx(r["rate"], 1.25) and r["active"] is True, r
    assert "SYNC" in r["label"] and "120→150" in r["label"] and "×1.25" in r["label"] and "3.20 s" in r["label"] and "PITCH" in r["label"], r["label"]
    assert "[4.00 s]" not in r["label"], r["label"]
    assert r["width"] == 320 and r["clip"] == 1, r
    assert r["ppitch"] == 1 and r["loop2"] == 0 and r["pitch"] == 0, r
    assert r["pos"] == 0 and r["sel"] == "keep", r

    setup(sync=True, bpm=150, rate=0.5)
    r = drop("Sync_Loop_120BPM_2bars.wav", pos=4.0)
    assert approx(r["dlen"], 6.4) and approx(r["rate2"], 0.625) and r["width"] == 640, r
    assert "×0.625" in r["label"] and "6.40 s" in r["label"], r["label"]
    setup(sync=True, bpm=150, rate=2)
    r = drop("Sync_Loop_120BPM_2bars.wav", pos=4.0)
    assert approx(r["dlen"], 1.6) and approx(r["rate2"], 2.5) and r["width"] == 160, r
    assert "×2.5" in r["label"] and "1.60 s" in r["label"], r["label"]

    setup(sync=True, bpm=150, pitch=False, loop=True)
    r = drop("Sync_Loop_120BPM_2bars.wav", pos=4.0)
    assert approx(r["dlen"], 3.2) and r["ppitch"] == 0 and r["loop2"] == 1, r
    assert "VARISPEED" in r["label"], r["label"]

    # ---- Tempo change under the landing point: preview and item agree ----
    setup(sync=True, bpm=150)
    p.rt.execute("H.tempoAt=function(t) if t and t>=10 then return 100 end return 150 end")
    r = drop("Sync_Loop_120BPM_2bars.wav", pos=12.0)
    assert approx(r["dlen"], 4.8) and approx(r["rate2"], 100 / 120), r
    assert "SYNC" in r["label"] and "120→100" in r["label"] and "4.80 s" in r["label"], r["label"]
    assert "TEMPO 150→100" in r["label"], r["label"]
    assert r["width"] == 480, r

    # ---- Track row / mixer target: internal drop uses the edit cursor ----
    setup(sync=True, bpm=150)
    r = drop("Sync_Loop_120BPM_2bars.wav", mode="mixer", cursor=5)
    assert r["items"] == 1 and approx(r["dlen"], 3.2) and approx(r["dpos"], 5.0), r

    # ---- Fixed lane target keeps the lane and shared length ----
    setup(sync=True, bpm=150)
    r = drop("Sync_Loop_120BPM_2bars.wav", pos=4.0, lane=1, mode="lane")
    assert r["items"] == 1 and r["lane"] == 1 and approx(r["dlen"], 3.2), r
    assert "LANE 2" in r["label"], r["label"]

    # ---- Cancel before release and recording guard write nothing ----
    setup(sync=True, bpm=150)
    r = drop("Sync_Loop_120BPM_2bars.wav", pos=4.0, cancel_right=True)
    assert r["items"] == 0 and r["undos"] == 0, r
    setup(sync=True, bpm=150)
    p.rt.execute("H.ps=4")
    r = drop("Sync_Loop_120BPM_2bars.wav", pos=4.0)
    assert r["items"] == 0 and r["undos"] == 0 and r["ps"] == 4, r

    # ---- Unknown source BPM: SYNC safely falls back to original speed ----
    setup(sync=True, bpm=150)
    r = drop("Plain_Loop.wav", pos=4.0)
    assert r["items"] == 1 and approx(r["dlen"], 4.0) and approx(r["rate2"], 1.0), r
    assert "原速 / ORIGINAL" in r["label"] and "NO BPM" in r["label"], r["label"]

    print("OK: L04 drop preview/ghost, arrange/mixer/lane placement, 4.0 s original vs 3.2 s sync, tempo point, cancel and undo")

with TemporaryDirectory() as tmp:
    code = build_panel.assemble()
    check_model(code)
    check_first_block(code)
    check_audition(code)
    check_unknown_and_fallback(code)
    check_beat_grid(code)
    check_ui_layout(code)
    check_drop_sync(code)
print("OK: L03/L04 sample tempo sync and placement complete")
