"""S03 FIND ALL: collapsible cross-browser search in the pocket deck.

Drives the real assembled panel through gfx_preview/lupa:
  * entry keycap (wide title bar), narrow header key and "/" hotkey
  * groups TRACKS / FX / SAMPLES with project + target always visible
  * same-name tracks, FX and samples remain distinguishable
  * arrow preselect never writes; Enter / GO / LISTEN / + ADD are explicit
  * recording locks FX add and sample audition
  * LISTEN waits for the first audio block, and STOP wins over EOF or timeout
  * Esc leaves the editor first, then collapses and restores the original
    page filter and scroll position; keys return to the deck
  * Chinese, spaces, multi-word, IME code points, paste and Backspace
  * repeated edits reuse the cached FX catalog and sample index (no rescan);
    a newer word never sees rows from a slower earlier word
  * narrow, short, wide, fractional scale and night layouts

Run from the repository root:
    python tests/check_global_search.py
"""
import sys
from pathlib import Path
import tempfile
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_panel
import gfx_preview as gfx

MOCK = r"""
H.tbase=os.clock()
function reaper.time_precise() return H.time + (os.clock()-H.tbase) end

H.project="A";H.projfile="D:/Songs/Demo Set.RPP"
H.prefs={sampleRoot="C:/Lib/"};H.ext={A={},B={}}
H.version,H.fxReads,H.fileReads,H.dirReads,H.starts,H.ps=0,0,0,0,0,0
H.clicks={};H.writes=0;H.listening=nil;H.cue=0;H.addsCount=0;H.added={};H.undos=0;H.shown={}
H.bigFiles=4200
H.fx={
  {"VST: ReaEQ (Cockos)","reaeq.dll"},
  {"VST3: Star Light (Maker)","C:/VST3/StarLight.vst3"},
  {"VST: Star Light (Other)","C:/VST/StarLight.dll"},
  {"VST3i: Drum Room (Maker)","Drum_Room.vst3"},
  {"AU: Maker: Star Delay","delay"},
  {"VST3: 人声延迟 (深海)","vocal_delay.vst3"},
  {"VST3: Snare Verb (Maker)","snare_verb.vst3"},
}
local tnames={[1]="Kick In",[2]="Snare Top",[3]="Bass DI",[4]="Vox Lead",[5]="Synth Pad",[6]="Kick In",[7]="Snare Room"}
H.tracks={}
for i=1,24 do
  H.tracks[i]={ID="tr"..i,name=tnames[i] or ("Stem "..i),IP_TRACKNUMBER=i,D_VOL=1,I_FXEN=1,I_SOLO=0,I_RECARM=0,B_MUTE=0,fx=0}
end
H.sel=1;H.selection={[1]=true}

local LIB={
  ["C:/Lib/"]={dirs={"Perc","Drums","中文素材","Big"},files={"Kick.wav","Bass_Loop.wav"}},
  ["C:/Lib/Perc/"]={dirs={},files={"Kick.wav","Snare_Loop_140.wav"}},
  ["C:/Lib/Drums/"]={dirs={},files={"Kick.wav","Vocal_Chop.wav"}},
  ["C:/Lib/中文素材/"]={dirs={},files={"深夜_Kick_120.wav"}},
}
function reaper.EnumerateSubdirectories(path,i)
  H.dirReads=H.dirReads+1
  if i<0 then return nil end
  local e=LIB[path]
  if e then return e.dirs[i+1] end
  return nil
end
function reaper.EnumerateFiles(path,i)
  H.fileReads=H.fileReads+1
  if i<0 then return nil end
  if path=="C:/Lib/Big/" then
    if i<H.bigFiles then return string.format("Kick_%05d.wav",i+1) end
    return nil
  end
  local e=LIB[path]
  if e then return e.files[i+1] end
  return nil
end

function reaper.EnumProjects() return H.project,H.projfile or "" end
function reaper.CountTracks() return #H.tracks end
function reaper.GetTrack(_,i) return H.tracks[i+1] end
function reaper.GetTrackGUID(t) return t.ID end
function reaper.ValidatePtr2(_,t) return t~=nil and t.ID~=nil end
function reaper.ValidatePtr() return true end
function reaper.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function reaper.SetMediaTrackInfo_Value(t,k,v) t[k]=v;H.writes=H.writes+1;H.version=H.version+1 end
function reaper.GetSetMediaTrackInfo_String(t,k) return true,t.name end
function reaper.GetTrackColor() return 0 end
function reaper.ColorFromNative() return 120,60,180 end
function reaper.SetOnlyTrackSelected(t) H.sel=t.IP_TRACKNUMBER;H.selection={[t.IP_TRACKNUMBER]=true} end
function reaper.IsTrackSelected(t) return H.selection[t.IP_TRACKNUMBER] or false end
function reaper.SetTrackSelected(t,v) H.selection[t.IP_TRACKNUMBER]=v or nil end
function reaper.GetSelectedTrack() return H.tracks[H.sel] end
function reaper.CountSelectedTracks() return 1 end
function reaper.SetMixerScroll(t) H.scroll=t.IP_TRACKNUMBER end
function reaper.GetProjectStateChangeCount() return H.version end
function reaper.GetExtState(s,k) if k=="rackLayout" then return H.layout or "columns" end;return H.prefs[k] or "" end
function reaper.SetExtState(s,k,v) H.prefs[k]=v end
function reaper.DeleteExtState(s,k) H.prefs[k]=nil end
function reaper.SetProjExtState(p,s,k,v) H.ext[H.project][k]=(v~="" and v or nil);H.version=H.version+1 end
function reaper.GetProjExtState(p,s,k) return H.ext[H.project][k] and 1 or 0,H.ext[H.project][k] or "" end
function reaper.GetResourcePath() return H.root or "." end
function reaper.EnumInstalledFX(i)
  H.fxReads=H.fxReads+1
  local t=H.fx[i+1]
  if not t then return false end
  return true,t[1],t[2]
end
function reaper.TrackFX_AddByName(t,name,rec,mode)
  assert(not rec and mode==-1)
  H.addsCount=H.addsCount+1
  H.added[#H.added+1]={track=t,name=name}
  t.fx=(t.fx or 0)+1
  H.version=H.version+1
  return t.fx-1
end
function reaper.TrackFX_Show(t,i,mode) H.shown[#H.shown+1]={t=t,i=i,mode=mode} end
function reaper.TrackFX_GetCount(t) return t and t.fx or 0 end
function reaper.TrackFX_GetFXName(t,i) return true,"FX"..i.." "..(t.name or "") end
function reaper.TrackFX_GetFXGUID(t,i) return "fx"..t.ID.."_"..i end
function reaper.TrackFX_GetEnabled() return true end
function reaper.TrackFX_GetOffline() return false end
function reaper.TrackFX_GetFloatingWindow() return nil end
function reaper.TrackFX_CopyToTrack() end
function reaper.Undo_OnStateChangeEx2(o,d,a,b) H.undos=H.undos+1;H.undoDesc=d end
function reaper.Undo_BeginBlock2() end
function reaper.Undo_EndBlock2() end
function reaper.GetTrackNumSends() return 0 end
function reaper.GetTrackSendInfo_Value() return 0 end
function reaper.GetTrackSendName() return true,"" end
function reaper.GetCursorPosition() return 0 end
function reaper.GetToggleCommandState() return 0 end
function reaper.Main_OnCommand(c,f) H.clicks[#H.clicks+1]=c end
function reaper.GetPlayPosition() return 0 end
function reaper.GetProjectLength() return 20 end
function reaper.SetEditCurPos(t) H.pos=t end
function reaper.GetSet_LoopTimeRange2() return 0,0,0 end
function reaper.GetSetRepeatEx() return 0 end
function reaper.TimeMap2_timeToBeats(p,t) return 0,0,4,0,4 end
function reaper.TimeMap_GetMeasureInfo() return 0 end
function reaper.TimeMap_GetTimeSigAtTime() return 0,0,120 end
function reaper.CountTempoTimeSigMarkers() return 0 end
function reaper.GetMediaSourceLength() return 0.5,false end
function reaper.GetMediaSourceNumChannels() return 2 end
function reaper.new_array(n) local t={} for i=1,n do t[i]=0 end return t end
function reaper.PCM_Source_CreateFromFile(path) return path end
function reaper.PCM_Source_Destroy() end
function reaper.PCM_Source_GetPeaks(src,rate,at,ch,n,other,buf)
  for i=1,n*ch do buf[i]=.1 end
  return n | 0x100000
end
function reaper.MarineDeck_Audition(path,gain,ms,auto)
  if ms==-2 then H.listening=nil;return -1 end
  if ms==-1 then return H.listening and H.cue or -1 end
  assert(gain>=-49 and gain<=-12)
  if path~="" then H.listening=path;H.starts=H.starts+1 end
  if ms>=0 then H.cue=ms end
  return H.cue or 0
end
function reaper.CF_GetClipboard(clear) return H.clip or "" end
function gfx.showmenu(s) H.menu=s;return H.choice or 0 end
function reaper.GetUserInputs(title,n,caption,val)
  H.dialog={title=title,caption=caption,val=val}
  return H.text~=nil,H.text or ""
end
function reaper.MB() return 7 end
function reaper.kbd_getTextFromCmd(id) return "Main "..id end
function reaper.NamedCommandLookup() return 0 end
function reaper.ReverseNamedCommandLookup() return "" end
function reaper.OpenMediaExplorer() return true end
function reaper.CountSelectedMediaItems() return 0 end
function reaper.EnumProjectMarkers3() return 0 end
function reaper.GetLastColorThemeFile() return H.theme or "" end
function reaper.file_exists() return true end
function reaper.GetMousePosition() return 0,0 end
function reaper.UpdateArrange() end
function reaper.atexit(f) H.exit=f end
function reaper.GetSetProjectInfo() return 0 end
"""


def headers(s):
    out = []
    for i in range(1, len(s.lines) + 1):
        l = s.lines[i]
        if l.header:
            out.append(l)
    return out


def make_preview(tmp, dock=(1280, 791), scale=1, *, single_page=False):
    root = Path(tempfile.mkdtemp(dir=str(tmp)))
    (root / "Scripts" / "MarineVSTAGE").mkdir(parents=True, exist_ok=True)
    code = build_panel.assemble()
    entry = "last_draw = reaper.time_precise()\nloop()"
    assert entry in code
    script = root / build_panel.SCRIPT
    script.write_text(code.replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry), encoding="utf-8")
    mock = MOCK + ('\nH.layout=""\n' if single_page else "")
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + mock):
        p = gfx.PanelPreview(str(script), scale=scale, dock_size=dock, auto_dock=False)
    h = p.H
    h.root = str(root)
    h.pkL = h.pkR = .2

    def step(x=-200, y=-200, cap=0, ch=0, dt=.06):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def point(x, y):
        return h.fit.point(h.fit, x, y)

    def click(x, y, cap=None):
        a, b = point(x, y)
        c = 1 if cap is None else cap
        step(a, b, c)
        step(a, b, 0)

    def rclick(x, y):
        a, b = point(x, y)
        step(a, b, 2)
        step(a, b, 0)

    def key(code):
        step(-200, -200, 0, code)

    def wheel(dx, x, y):
        a, b = point(x, y)
        p.set_state(mx=a, my=b, cap=0, ch=0)
        p.rt.globals().gfx.mouse_wheel = dx
        p.step(.06)
        assert not h.err, h.err

    return p, h, step, point, click, rclick, key, wheel


def settle(step, work, limit=90):
    """Let D01 finish saving or verifying so no temp cache handle stays open."""
    for _ in range(limit):
        st = work.sampleIdx
        idx = st and st.idx
        if not (idx and (idx.saveOp or idx.loadOp or idx.build or idx.verifyOp)):
            return
        step()


def wide_flow(tmp):
    p, h, step, point, click, rclick, key, wheel = make_preview(tmp, (1280, 791))
    step()
    step()
    work, fit = h.work, h.fit
    assert fit.rectW >= 926 and fit.rackH >= 105

    # Original page state that FIND ALL must never disturb.
    work.setQuery(work, "stem")
    step()
    work.offsets[1] = 5
    step()
    assert work.offsets[1] == 5
    work.fxQuery = "star"
    step()

    # ---- entry keycap in the wide title bar ----
    box = work.globalEntryBox
    assert box and box.w == 80 and box.x > 300 and box.x + box.w < 600, "wide entry keycap missing"
    click(box.x + box.w / 2, box.y + box.h / 2)
    assert work.searchEditing(work, "global")
    s = work.pageStates.GLOBAL_SEARCH
    assert s.open
    assert s.drawn.project == "Demo Set.RPP", s.drawn.project
    assert "01" in s.drawn.target and "Kick In" in s.drawn.target, s.drawn.target
    assert s.drawn.recording is False
    assert len(s.lines) == 0
    v = s.view
    assert v.wide is True and v.width >= 926 and v.height >= 105
    f = s.hits.field
    assert f.x >= 10 and f.x + f.w <= v.width - 10 and f.y >= 260 and f.y + f.h < 314
    assert s.hits.close.x >= 10 and s.hits.close.y >= 260

    # ---- groups, Chinese, spaces, multi-word, paste, cached catalogs ----
    a, b = point(f.x + 20, f.y + 12)
    for ch in "snare":
        step(a, b, 0, ord(ch))
    # Wait for the sample index to finish building and its scan to complete.
    for _ in range(60):
        if s.scan and s.scan.complete and s.sampleTotal == 1:
            break
        step(a, b)
    assert s.scan and s.scan.complete, "sample scan did not complete"
    hs = headers(s)
    assert [x.key for x in hs] == ["TRACKS", "FX", "SAMPLES"], [x.key for x in hs]
    assert [x.count for x in hs] == [2, 1, 1], [x.count for x in hs]
    kinds = [s.flat[i].kind for i in range(1, len(s.flat) + 1)]
    assert kinds == ["TRACK", "TRACK", "FX", "SAMPLE"], kinds
    assert s.flat[1].name == "Snare Top" and s.flat[2].name == "Snare Room"
    assert s.flat[3].label == "VST3: Snare Verb (Maker)"
    assert s.flat[4].name == "Snare_Loop_140.wav" and s.flat[4].rel == "Perc/"
    assert h.addsCount == 0 and h.writes == 0 and h.undos == 0 and len(h.added) == 0
    assert h.fxReads == len(h.fx) + 1, h.fxReads
    fx_reads = h.fxReads
    file_reads, dir_reads = h.fileReads, h.dirReads
    # Overlay work never touched the original column state.
    assert work.offsets[1] == 5
    assert work.pageStates.TRACKS.query == "stem"
    assert work.fxQuery == "star"

    def type_new(txt):
        f = s.hits.field
        click(f.x + 20, f.y + 12)
        assert work.searchEditing(work, "global")
        a, b = point(f.x + 20, f.y + 12)
        for ch in txt:
            step(a, b, 0, ord(ch))
        return a, b

    # Chinese, full-width aware matching on FX.
    a, b = type_new("人声 延迟")
    assert s.query == "人声 延迟" and len(s.flat) == 1 and s.flat[1].kind == "FX"
    assert "人声延迟" in s.flat[1].label
    # Backspace removes one whole UTF-8 character.
    for _ in range(3):
        step(a, b, 0, 8)
    assert s.query == "人声" and len(s.flat) == 1, s.query
    # REAPER 6.65+ marks Unicode getchar values with ('u'):byte()<<24.
    step(a, b, 0, 1)
    step(a, b, 0, 0x75000000 + ord("深"))
    assert s.query == "深" and len(s.flat) == 1 and "深海" in s.flat[1].label
    # Paste replaces the selected query; spaces/digits never reach transport.
    h.clip = "star maker"
    step(a, b, 0, 1)
    step(a, b, 0, 22)
    assert s.query == "star maker" and len(s.flat) == 2
    labels = [s.flat[i].label for i in range(1, 3)]
    assert "VST3: Star Light (Maker)" in labels and "AU: Maker: Star Delay" in labels
    clicks0 = len(h.clicks)
    step(a, b, 0, 32)
    step(a, b, 0, ord("1"))
    assert s.query == "star maker 1" and len(s.flat) == 0 and len(h.clicks) == clicks0
    step(a, b, 0, 8)
    step(a, b, 0, 8)
    assert s.query == "star maker" and len(s.flat) == 2
    # Order-free, case-insensitive, extra and full-width spaces.
    type_new("MAKER   STAR")
    assert len(s.flat) == 2
    type_new("star\u3000maker")
    assert len(s.flat) == 2
    assert h.fxReads == fx_reads, (h.fxReads, fx_reads)
    assert h.fileReads == file_reads and h.dirReads == dir_reads

    # ---- Esc leaves input first, then collapses and restores everything ----
    # Esc only exits input; the overlay and its trimmed query stay.
    key(27)
    assert s.open and not work.search
    assert s.query == "star maker", s.query
    key(27)
    assert not s.open and not work.search
    assert work.offsets[1] == 5
    assert work.pageStates.TRACKS.query == "stem"
    assert work.fxQuery == "star"
    assert len(h.clicks) == clicks0
    # Deck shortcuts are back: SPACE toggles transport now.
    key(32)
    assert len(h.clicks) == clicks0 + 1, len(h.clicks)
    work.setQuery(work, "")
    step()
    work.fxQuery = "star"

    # ---- "/" opens the unified entry; same-name tracks and safe Enter ----
    key(47)
    assert s.open and work.searchEditing(work, "global")
    a, b = type_new("kick in")
    assert [x.count for x in headers(s)] == [2, 0, 0]
    assert s.flat[1].kind == "TRACK" and s.flat[2].kind == "TRACK"
    assert s.flat[1].name == "Kick In" and s.flat[2].name == "Kick In"
    assert s.flat[1].num == 1 and s.flat[2].num == 6
    key(1685026670)  # Down preselects row 1 only
    assert s.pick == 1 and h.sel == 1
    key(1685026670)
    assert s.pick == 2 and h.sel == 1
    assert h.addsCount == 0 and h.writes == 0
    step()
    assert "01" in s.drawn.target and "Kick In" in s.drawn.target, s.drawn.target
    key(13)  # Enter confirms the preselected track
    assert h.sel == 6
    step()
    assert "06" in s.drawn.target and "Kick In" in s.drawn.target, s.drawn.target

    # ---- PIN is honoured and always visible ----
    work.pin(work, h.tracks[1])
    step()
    step()
    assert work.lock
    assert "PIN" in s.drawn.target and "01" in s.drawn.target and "Kick In" in s.drawn.target, s.drawn.target
    key(1685026670)
    key(1685026670)
    assert s.pick == 2, s.pick
    key(13)
    assert work.msg == "UNPIN TO SWITCH" and h.sel == 6
    work.pin(work, h.tracks[1])
    step()
    assert not work.lock
    assert "PIN" not in s.drawn.target and "06" in s.drawn.target

    # ---- same-name FX: preselect never writes, Enter / + ADD do ----
    type_new("star light")
    assert len(s.flat) == 2 and s.flat[1].kind == "FX" and s.flat[2].kind == "FX"
    r1, r2 = s.flat[1], s.flat[2]
    assert r1.name == r2.name == "Star Light"
    by_label = {r1.label: r1, r2.label: r2}
    assert set(by_label) == {"VST3: Star Light (Maker)", "VST: Star Light (Other)"}, list(by_label)
    v3, v1 = by_label["VST3: Star Light (Maker)"], by_label["VST: Star Light (Other)"]
    assert v3.maker == "Maker" and v3.format == "VST3"
    assert v1.maker == "Other" and v1.format == "VST"
    step()
    hit1 = s.hits.rows[1]
    assert hit1.kind == "FX" and hit1.name == "Star Light" and hit1.maker == r1.maker
    assert hit1.button.disabled is False
    click(hit1.row.x + 40, hit1.row.y + hit1.row.h / 2)  # row click = preselect only
    assert s.pick == 1
    assert h.addsCount == 0 and len(h.added) == 0 and h.undos == 0, "preselect must not write"
    step()
    assert "ADD FX" in s.drawn.hint and "06" in s.drawn.hint, s.drawn.hint
    key(13)  # explicit Enter confirms the highlighted FX
    assert h.addsCount == 1 and len(h.added) == 1
    assert h.added[1].name == r1.label and h.added[1].track.ID == "tr6"
    assert h.undos >= 1
    assert s.pick is None, "highlight clears after one confirmed add"
    # A second Enter must not add another copy by accident.
    key(13)
    assert h.addsCount == 1
    # + ADD button on the other same-named plug-in.
    step()
    hit2 = s.hits.rows[2]
    click(hit2.button.x + hit2.button.w / 2, hit2.button.y + hit2.button.h / 2)
    assert h.addsCount == 2 and h.added[2].name == r2.label

    # ---- recording locks writing/audition; browsing and preselect remain ----
    h.ps = 4
    step()
    assert s.drawn.recording is True and "RECORDING" in s.drawn.hint, s.drawn.hint
    hit1 = s.hits.rows[1]
    assert hit1.button.disabled is True
    click(hit1.button.x + hit1.button.w / 2, hit1.button.y + hit1.button.h / 2)
    assert h.addsCount == 2
    click(hit1.row.x + 40, hit1.row.y + hit1.row.h / 2)
    assert s.pick == 1 and h.addsCount == 2
    key(13)
    assert work.msg == "RECORDING" and h.addsCount == 2
    type_new("vocal")
    for _ in range(40):
        if s.scan and s.scan.complete:
            break
        step()
    assert len(s.flat) == 1 and s.flat[1].kind == "SAMPLE"
    key(1685026670)
    assert s.pick == 1 and h.listening is None and h.starts == 0
    key(13)
    assert work.msg == "RECORDING" and h.listening is None and h.starts == 0 and work.playingFile is None
    h.ps = 0
    step()
    assert s.drawn.recording is False

    # ---- sample audition: preselect silent, Enter / LISTEN toggle, preview only ----
    type_new("vocal")
    for _ in range(20):
        if s.scan and s.scan.complete:
            break
        step()
    assert len(s.flat) == 1 and s.flat[1].name == "Vocal_Chop.wav" and s.flat[1].rel == "Drums/"
    starts, adds = h.starts, h.addsCount
    key(1685026670)
    assert s.pick == 1 and h.listening is None and h.starts == starts and h.addsCount == adds
    key(13)  # Enter confirms: audition only
    assert h.listening == "C:/Lib/Drums/Vocal_Chop.wav" and h.starts == starts + 1
    assert work.playingFile == "C:/Lib/Drums/Vocal_Chop.wav" and h.addsCount == adds
    assert not work.search
    step()
    step()
    assert work.playingFile == "C:/Lib/Drums/Vocal_Chop.wav", "preview must keep playing under FIND ALL"
    assert s.hits.rows[1].button.label == "STOP"
    key(13)  # toggles preview off
    assert work.playingFile is None and h.listening is None and h.starts == starts + 1
    step()
    hit1 = s.hits.rows[1]
    click(hit1.row.x + 40, hit1.row.y + hit1.row.h / 2)
    assert work.playingFile == "C:/Lib/Drums/Vocal_Chop.wav" and h.starts == starts + 2
    step()
    hit1 = s.hits.rows[1]
    click(hit1.button.x + hit1.button.w / 2, hit1.button.y + hit1.button.h / 2)
    assert work.playingFile is None and h.listening is None
    step()
    hit1 = s.hits.rows[1]
    click(hit1.button.x + hit1.button.w / 2, hit1.button.y + hit1.button.h / 2)
    assert work.playingFile == "C:/Lib/Drums/Vocal_Chop.wav"
    key(27)  # Esc collapses and stops the preview started here
    assert not s.open and work.playingFile is None and h.listening is None

    # ---- big sample set: slicing, same names, cache reuse, stale safety ----
    key(47)
    assert s.open and work.searchEditing(work, "global") and s.query == "vocal"
    a, b = point(s.hits.field.x + 20, s.hits.field.y + 12)
    for ch in "kick":
        step(a, b, 0, ord(ch))
    assert s.scan and not s.scan.complete, "large sample scan should be incremental"
    assert s.sampleTotal > 0 and s.sampleTotal < 4204
    assert len(s.samples) == min(s.sampleTotal, 200)
    for i in range(1, len(s.flat) + 1):
        row = s.flat[i]
        if row.kind == "SAMPLE":
            assert "kick" in row.name.lower(), row.name
    for _ in range(30):
        if s.scan and s.scan.complete:
            break
        step(a, b)
    assert s.scan and s.scan.complete
    assert s.sampleTotal == 4204, s.sampleTotal
    assert len(s.samples) == 200, len(s.samples)
    hs = headers(s)
    assert hs[2].key == "SAMPLES" and hs[2].count == 4204 and hs[2].shown == 200
    assert hs[2].note is None
    # Same file name in three folders stays distinguishable by path.
    names = [s.samples[i].name for i in (1, 2, 3)]
    rels = sorted(s.samples[i].rel for i in (1, 2, 3))
    assert names == ["Kick.wav", "Kick.wav", "Kick.wav"], names
    assert rels == ["", "Drums/", "Perc/"], rels
    assert h.fileReads == file_reads and h.dirReads == dir_reads, "index rows must not rescan disk"
    # A new word replaces results immediately: no rows from the slower old word.
    step(a, b, 0, 1)
    for ch in "vocal":
        step(a, b, 0, ord(ch))
    assert all("vocal" in s.samples[i].name.lower() for i in range(1, len(s.samples) + 1))
    assert all("kick" not in s.samples[i].name.lower() for i in range(1, len(s.samples) + 1))
    for _ in range(30):
        if s.scan and s.scan.complete and s.sampleTotal == 1:
            break
        step(a, b)
    assert s.sampleTotal == 1 and len(s.samples) == 1 and s.samples[1].name == "Vocal_Chop.wav"
    for i in range(1, len(s.flat) + 1):
        assert "kick" not in s.flat[i].name.lower()
    assert h.fileReads == file_reads and h.dirReads == dir_reads
    assert h.fxReads == fx_reads
    # Quick double change: start "kick", switch before it completes.
    step(a, b, 0, 1)
    for ch in "kick":
        step(a, b, 0, ord(ch))
    assert s.scan and not s.scan.complete
    step(a, b, 0, 1)
    for ch in "vocal":
        step(a, b, 0, ord(ch))
    for _ in range(30):
        if s.scan and s.scan.complete and s.sampleTotal == 1:
            break
        step(a, b)
    assert s.sampleTotal == 1 and len(s.samples) == 1 and s.samples[1].name == "Vocal_Chop.wav"
    assert all("kick" not in s.samples[i].name.lower() for i in range(1, len(s.samples) + 1))
    # Chinese sample names and multi-word sample search.
    type_new("深夜")
    for _ in range(20):
        if s.scan and s.scan.complete and s.sampleTotal == 1:
            break
        step()
    assert s.sampleTotal == 1 and s.samples[1].name == "深夜_Kick_120.wav"
    type_new("深夜 kick")
    for _ in range(20):
        if s.scan and s.scan.complete and s.sampleTotal == 1:
            break
        step()
    assert s.sampleTotal == 1 and s.samples[1].name == "深夜_Kick_120.wav"
    assert h.fileReads == file_reads and h.dirReads == dir_reads and h.fxReads == fx_reads

    # ---- clear / dialog fallback / right-click clear / empty groups ----
    key(13)  # commit input, keep overlay open
    assert not work.search and s.open and s.query == "深夜 kick"
    c = s.hits.clear
    click(c.x + c.w / 2, c.y + c.h / 2)
    assert s.query == "" and len(s.lines) == 0 and s.open
    assert "TYPE TO SEARCH" in s.drawn.hint, s.drawn.hint
    f = s.hits.field
    click(f.x + 20, f.y + 12)
    assert work.searchEditing(work, "global")
    h.text = "vocal"
    click(f.x + 30, f.y + 12, cap=9)  # Shift + click opens the native dialog fallback
    for _ in range(30):
        if s.scan and s.scan.complete:
            break
        step()
    assert h.dialog and s.query == "vocal" and len(s.flat) == 1 and s.flat[1].kind == "SAMPLE"
    h.text = None
    rclick(f.x + 22, f.y + 12)
    assert s.query == "" and len(s.lines) == 0 and not work.search
    a, b = type_new("zzzz")
    assert len(s.flat) == 0 and [x.count for x in headers(s)] == [0, 0, 0]
    for _ in range(20):
        if s.scan and s.scan.complete:
            break
        step(a, b)
    assert s.sampleTotal == 0 and s.scan.complete
    type_new("#6")
    assert len(s.flat) == 1 and s.flat[1].kind == "TRACK" and s.flat[1].num == 6
    # Page states stayed independent for the whole session.
    assert work.fxQuery == "star"
    key(27)
    key(27)
    assert not s.open and not work.search

    # ---- SAMPLES browser keeps its own D01 query, rows and scroll position ----
    work.showSamples(work, True)
    for _ in range(30):
        step()
        if work.scan is None and (work.branchQueue is None or len(work.branchQueue) == 0):
            break
    assert work.fileOpen and work.directory == "C:/Lib/"
    work.fileFilter(work, "kick")
    for _ in range(60):
        if not work.searchBusy and len(work.fileRows) == 4204:
            break
        step()
    assert work.fileQuery == "kick" and len(work.fileRows) == 4204, len(work.fileRows)
    work.offsets[3] = 25
    step()
    assert work.offsets[3] == 25
    gen = work.sampleIdx.idx.generation
    reads0, dirs0 = h.fileReads, h.dirReads
    key(47)
    assert s.open and work.searchEditing(work, "global")
    a, b = point(s.hits.field.x + 20, s.hits.field.y + 12)
    step(a, b, 0, 1)
    for ch in "vocal":
        step(a, b, 0, ord(ch))
    for _ in range(30):
        if s.scan and s.scan.complete and s.sampleTotal == 1:
            break
        step(a, b)
    assert s.sampleTotal == 1 and s.samples[1].name == "Vocal_Chop.wav"
    # The browser's own filter, rows, offset and index generation stay intact.
    assert work.fileQuery == "kick" and len(work.fileRows) == 4204
    assert work.offsets[3] == 25 and work.sampleIdx.idx.generation == gen
    assert h.fileReads == reads0 and h.dirReads == dirs0
    key(27)
    key(27)
    assert not s.open and not work.search
    assert work.fileQuery == "kick" and len(work.fileRows) == 4204 and work.offsets[3] == 25
    assert h.fileReads == reads0 and h.dirReads == dirs0
    settle(step, work)
    print("OK: wide FIND ALL groups, same names, preselect vs confirm, recording, audition, Esc restore, cache reuse, stale safety")


def narrow_flow(tmp):
    p, h, step, point, click, rclick, key, wheel = make_preview(tmp, (700, 800))
    step()
    step()
    work, fit = h.work, h.fit
    assert fit.rectW < 926 and fit.rackH > 0 and not work.rackWide
    # The narrow rack shows FIND ALL in the first column header.
    box = work.globalEntryBox
    assert box and box.w == 58 and box.x >= 10 and box.y >= 260, "narrow header entry missing"
    click(box.x + box.w / 2, box.y + box.h / 2)
    s = work.pageStates.GLOBAL_SEARCH
    assert s.open and work.searchEditing(work, "global")
    v = s.view
    assert v.wide is False and v.width == fit.rectW
    f = s.hits.field
    assert f.x >= 10 and f.x + f.w <= v.width - 10
    assert v.listY + v.listH <= 260 + fit.rackH
    assert s.drawn.project == "Demo Set.RPP" and "01" in s.drawn.target
    a, b = point(f.x + 20, f.y + 12)
    for ch in "snare top":
        step(a, b, 0, ord(ch))
    for _ in range(50):
        if s.scan and s.scan.complete:
            break
        step(a, b)
    assert [x.count for x in headers(s)] == [1, 0, 0], [x.count for x in headers(s)]
    key(1685026670)
    key(13)
    assert h.sel == 2
    # Narrow docks can audition samples while FIND ALL is expanded.
    for _ in range(20):
        if s.scan and s.scan.complete:
            break
        step()
    click(f.x + 20, f.y + 12)
    a, b = point(f.x + 20, f.y + 12)
    step(a, b, 0, 1)
    for ch in "vocal":
        step(a, b, 0, ord(ch))
    for _ in range(30):
        if s.scan and s.scan.complete and s.sampleTotal == 1:
            break
        step(a, b)
    assert len(s.flat) == 1 and s.flat[1].kind == "SAMPLE"
    key(1685026670)
    key(13)
    assert work.playingFile == "C:/Lib/Drums/Vocal_Chop.wav"
    step()
    step()
    assert work.playingFile == "C:/Lib/Drums/Vocal_Chop.wav"
    key(27)
    assert not s.open and work.playingFile is None
    # The narrow header key returns after collapsing.
    step()
    assert work.globalEntryBox and work.globalEntryBox.w == 58
    settle(step, work)
    print("OK: narrow header entry, layout bounds, track jump and sample audition")


def short_and_scaled_flow(tmp):
    # Short wide rack: fewer rows, scrolling keeps the highlight visible.
    p, h, step, point, click, rclick, key, wheel = make_preview(tmp, (1000, 420))
    step()
    step()
    work, fit = h.work, h.fit
    assert fit.rectW >= 926 and 80 <= fit.rackH < 200
    key(47)
    s = work.pageStates.GLOBAL_SEARCH
    assert s.open and work.searchEditing(work, "global") and s.visRows >= 2
    f = s.hits.field
    a, b = point(f.x + 20, f.y + 12)
    for ch in "snare":
        step(a, b, 0, ord(ch))
    for _ in range(40):
        if s.scan and s.scan.complete and s.sampleTotal == 1:
            break
        step(a, b)
    n = len(s.flat)
    assert n == 4, n
    assert s.view.rows < len(s.lines)
    for _ in range(4):
        key(1685026670)
    assert s.pick == 4
    row = s.flat[4]
    assert row.line > s.visRows and s.offset > 0, (row.line, s.visRows, s.offset)
    assert s.offset + s.visRows >= row.line
    # Wheel scrolling inside the list stays clamped.
    wheel(-120, s.hits.list.x + 40, s.hits.list.y + 20)
    wheel(1200, s.hits.list.x + 40, s.hits.list.y + 20)
    assert s.offset == 0
    key(27)  # first Esc leaves input only
    assert s.open and not work.search
    key(27)
    assert not s.open
    settle(step, work)

    # Extra-wide dock with fractional scaling, then night colours.
    p, h, step, point, click, rclick, key, wheel = make_preview(tmp, (1800, 1000))
    step()
    step()
    work, fit = h.work, h.fit
    assert fit.rectW > 1000 and fit.s > 1.2 and fit.rackH >= 105
    box = work.globalEntryBox
    assert box and box.w == 80 and box.x + box.w < 608 + fit.extra
    # Switch to the night theme and verify the keycap follows the shorter title.
    h.theme = "C:/Themes/MarinePocketStage_Night.ReaperThemeZip"
    for _ in range(6):
        step()
    box2 = work.globalEntryBox
    assert box2 and box2.w == 80 and box2.x < box.x and box2.x > 200, (box.x, box2.x)
    click(box2.x + box2.w / 2, box2.y + box2.h / 2)
    s = work.pageStates.GLOBAL_SEARCH
    assert s.open and work.searchEditing(work, "global")
    assert s.drawn.project == "Demo Set.RPP"
    f = s.hits.field
    assert f.x >= 10 and f.x + f.w <= s.view.width - 10
    a, b = point(f.x + 20, f.y + 12)
    for ch in "snare":
        step(a, b, 0, ord(ch))
    for _ in range(90):
        if s.scan and s.scan.complete and s.sampleTotal == 1:
            break
        step(a, b)
    assert [x.count for x in headers(s)] == [2, 1, 1], [x.count for x in headers(s)]
    step(a, b)
    # Clicking rows at fractional scale still maps to the right result.
    hit = s.hits.rows[2]
    click(hit.row.x + 40, hit.row.y + hit.row.h / 2)
    assert s.pick == 2 and h.sel == 7, (s.pick, h.sel)
    step()
    hit = s.hits.rows[3]
    assert hit.kind == "FX" and s.flat[3].kind == "FX"
    click(hit.row.x + 40, hit.row.y + hit.row.h / 2)
    assert s.pick == 3 and h.addsCount == 0, "FX row click only preselects"
    key(13)
    assert h.addsCount == 1 and h.added[1].track.ID == "tr7"
    settle(step, work)
    key(27)
    assert not s.open
    step()
    print("OK: short rack scrolling, extra-wide fractional scale and night entry keycap")


def single_preview_flow(tmp):
    """A LISTEN gesture owns one file, even at the instant it would stop."""
    p, h, step, point, click, _, key, _ = make_preview(tmp, (380, 720), single_page=True)
    h.bigFiles = 0
    work = h.work
    step()
    step()
    key(47)
    s = work.pageStates.GLOBAL_SEARCH
    for ch in "kick":
        key(ord(ch))
    settle(step, work)
    for _ in range(30):
        if s.scan and s.scan.complete:
            break
        step()
    assert s.sampleTotal >= 2

    def center(box):
        return box.x + box.w / 2, box.y + box.h / 2

    click(*center(s.hits.groups.SAMPLES))
    step()
    # Keep elapsed time independent of this machine's rendering speed.
    p.rt.execute("""
    local offset=reaper.time_precise()-H.time
    function reaper.time_precise() return H.time+offset end
    function reaper.Audio_IsRunning() return H.running end
    """)

    def listen(running, index=1):
        h.running = running
        starts = h.starts
        click(*center(s.hits.rows[index].button))
        assert h.starts == starts + 1 and h.listening == s.flat[index].path
        assert work.samplePos == 0 and work.syncPlaying and not work.syncPlaying.series
        return h.starts

    # STOP is dispatched on press for buttons, on release for draggable names.
    # Crossing EOF or the deadline mid-gesture must never start another preview.
    for event in ("eof", "timeout"):
        for target in ("row", "player", "name"):
            starts = listen(int(event == "eof"))
            if event == "eof":
                h.cue = 120
                step()
            else:
                step(dt=.2)
            assert s.hits.rows[1].button.label == "STOP"
            if target == "name":
                row = s.hits.rows[1].row
                xy = point(row.x + 40, row.y + row.h / 2)
                step(*xy, 1, dt=2.66 if event == "timeout" else .06)
                if event == "eof":
                    h.cue = 510
                step(*xy, dt=.14)
            else:
                button = s.hits.player.run if target == "player" else s.hits.rows[1].button
                xy = point(*center(button))
                if event == "eof":
                    h.cue = 510
                step(*xy, 1, dt=3.01 if event == "timeout" else .06)
                step(*xy)
            step()
            assert h.starts == starts and not h.listening and not work.syncPlaying, (event, target)
            if target != "name" or event != "timeout":
                assert work.msg != "AUDIO TIMEOUT", (event, target)

    # A running flag does not guarantee that the first audio block has arrived.
    starts = listen(1)
    step(dt=.2)
    assert work.syncPlaying.audioWait
    assert any(row[1] == "WAIT" for row in work.rackText.values())
    step(dt=1.3)
    assert h.starts == starts and h.listening and work.samplePos == 0
    h.cue = 46
    step()
    assert h.starts == starts and work.samplePos == 46 and not work.syncPlaying.audioWait
    assert all(row[1] != "WAIT" for row in work.rackText.values())
    h.cue = 510
    step()
    assert not h.listening and h.starts == starts

    starts = listen(0)
    step(dt=.2)
    assert work.syncPlaying.audioWait
    key(1685026670)  # Preselect the next result without playing it.
    assert s.pick == 2 and any(row[1] == "WAIT" for row in work.rackText.values())
    step(dt=2.4)
    assert h.starts == starts and h.listening and work.samplePos == 0
    step(dt=.5)
    assert h.starts == starts and not h.listening and not work.syncPlaying
    assert work.msg == "AUDIO TIMEOUT"
    assert s.pick == 2 and any(row[1] == "TIMEOUT" for row in work.rackText.values())
    starts = listen(1, 2)
    h.cue = 138
    step()
    assert work.samplePos == 138 and h.starts == starts and work.msg != "AUDIO TIMEOUT"
    key(27)
    assert not h.listening
    settle(step, work)
    print("OK: FIND ALL single preview wait, recovery, timeout, retry and STOP at deadline or EOF")


def changed_target_flow(tmp):
    for size, single in (((340, 250), True), ((380, 720), True), ((1280, 791), False)):
        p, h, step, _, click, _, key, _ = make_preview(tmp, size, single_page=single)
        step()
        if size[1] < 400:
            h.fit.setFocus(h.fit, True)
        step()
        work = h.work
        key(47)
        h.clip = "star light"
        key(22)
        settle(step, work)
        s = work.pageStates.GLOBAL_SEARCH

        # The keyboard and the mouse can arrive between a native selection
        # change and the first frame showing it. Even the names are identical.
        key(1685026670)
        assert s.pick == 1 and s.drawn.target == "01  Kick In"
        p.rt.execute("reaper.SetOnlyTrackSelected(H.tracks[6])")
        key(13)
        assert not h.addsCount and not h.undos and not s.pick, (size, work.msg)
        assert work.msg == "TARGET CHANGED"
        step()
        button = s.hits.rows[2].button
        assert s.drawn.target == "06  Kick In"
        p.rt.execute("reaper.SetOnlyTrackSelected(H.tracks[4]);H.version=H.version+1")
        click(button.x + 8, button.y + 6)
        assert not h.addsCount and not h.undos and work.msg == "TARGET CHANGED"
        step()
        assert s.drawn.target == "04  Vox Lead"

        # A prior highlight does not silently follow a newly selected track.
        key(1685026670)
        assert s.pick == 1
        p.rt.execute("reaper.SetOnlyTrackSelected(H.tracks[2])")
        step()
        assert not s.pick and s.drawn.target == "02  Snare Top"
        key(13)
        assert not h.addsCount and not h.undos

        # A different matching FX now occupies the former +ADD hit area.
        button = s.hits.rows[1].button
        p.rt.execute("""
            local s=H.work.pageStates.GLOBAL_SEARCH
            s.trackIndex=nil
            H.work.catalog={s.flat[2].item,s.flat[1].item}
        """)
        expected = s.flat[2].label
        click(button.x + 8, button.y + 6)
        step()
        assert s.flat[1].label == expected and not h.addsCount and not h.undos, (size, work.msg)

        # Selection changes elsewhere are harmless if the visible pin still owns the insert.
        work.pin(work, h.tracks[4])
        step()
        assert "PIN" in s.drawn.target
        p.rt.execute("reaper.SetOnlyTrackSelected(H.tracks[1])")
        button = s.hits.rows[1].button
        click(button.x + 8, button.y + 6)
        assert h.addsCount == h.undos == 1
        assert h.added[1].track.ID == "tr4" and h.added[1].name == expected
        settle(step, work)
    print("OK: FIND ALL checks the displayed target, PIN and FX before inserting")


def main():
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        changed_target_flow(tmp)
        wide_flow(tmp)
        narrow_flow(tmp)
        short_and_scaled_flow(tmp)
        single_preview_flow(tmp)
    print("Passed FIND ALL cross-browser search")


if __name__ == "__main__":
    main()
