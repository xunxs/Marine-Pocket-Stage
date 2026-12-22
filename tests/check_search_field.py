"""Keyboard tests for the shared inline search editor across the rack browsers."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

MOCK = r"""
H.project,H.prefs,H.ext="A",{},{A={},B={}}
H.version,H.fxReads,H.fileReads,H.dirReads,H.starts,H.ps=0,0,0,0,0,0
H.clicks={};H.writes=0;H.listening=nil;H.cue=0;H.adds=0
H.fx={
  {"VST: ReaEQ (Cockos)","reaeq.dll"},
  {"VST3: Star Light (Maker)",[[C:\VST3\Star Light.vst3]]},
  {"VST3i: Drum Room (Maker)","Drum_Room.vst3"},
  {"AU: Maker: Star Delay","delay"},
  {"VST3: 人声延迟 (深海)","vocal_delay.vst3"},
}
H.tracks={}
for i=1,24 do
  local name=({[1]="Kick In",[2]="Snare Top",[3]="Bass DI",[4]="Vox Lead",[5]="Synth Pad"})[i] or ("Stem "..i)
  H.tracks[i]={ID="tr"..i,name=name,IP_TRACKNUMBER=i,D_VOL=1,I_FXEN=1,I_SOLO=0,I_RECARM=0,B_MUTE=0}
end
H.sel=1;H.selection={[1]=true}
H.pfiles=4200
function reaper.EnumProjects() return H.project end
function reaper.CountTracks() return #H.tracks end
function reaper.GetTrack(_,i) return H.tracks[i+1] end
function reaper.GetTrackGUID(t) return t.ID end
function reaper.ValidatePtr2(_,t) return t.ID~=nil end
function reaper.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function reaper.SetMediaTrackInfo_Value(t,k,v) H.writes=H.writes+1;t[k]=v;H.version=H.version+1 end
function reaper.GetSetMediaTrackInfo_String(t,k) return true,t.name end
function reaper.GetTrackColor() return 0 end
function reaper.SetOnlyTrackSelected(t) H.sel=t.IP_TRACKNUMBER;H.selection={[t.IP_TRACKNUMBER]=true} end
function reaper.IsTrackSelected(t) return H.selection[t.IP_TRACKNUMBER] or false end
function reaper.SetTrackSelected(t,v) H.selection[t.IP_TRACKNUMBER]=v or nil end
function reaper.GetSelectedTrack() return H.tracks[H.sel] end
function reaper.SetMixerScroll(t) H.scroll=t.IP_TRACKNUMBER end
function reaper.GetProjectStateChangeCount() return H.version end
function reaper.GetExtState(s,k) return H.prefs[k] or "" end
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
function reaper.TrackFX_AddByName(t,name,rec,mode) assert(not rec and mode==-1);H.adds=H.adds+1;return 0 end
function reaper.TrackFX_Show() end
function reaper.TrackFX_GetCount(t) return t.fx or 0 end
function reaper.TrackFX_GetFXName(t,i) return true,"FX"..i end
function reaper.TrackFX_GetEnabled() return true end
function reaper.TrackFX_GetOffline() return false end
function reaper.TrackFX_GetFloatingWindow() return nil end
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
function reaper.new_array(n) return {} end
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
function reaper.EnumerateSubdirectories(path,i)
  H.dirReads=H.dirReads+1
  if path=="C:/Test/" then return ({"Perc","Drums"})[i+1] end
  return nil
end
function reaper.EnumerateFiles(path,i)
  H.fileReads=H.fileReads+1
  if i<0 then return nil end
  if path=="C:/Test/" then
    if i<H.pfiles then return "Kick"..string.format("%04d",i+1)..".wav" end
  elseif path=="C:/Test/Perc/" then
    return ({"Snare_Loop_140.wav","Vocal_Chop.wav"})[i+1]
  elseif path=="C:/Test/Drums/" then
    return ({"Kick_Loop_90.wav"})[i+1]
  end
  return nil
end
function reaper.CF_GetClipboard(clear) return H.clip or "" end
function gfx.showmenu(s) H.menu=s;return H.choice or 0 end
function reaper.GetUserInputs() return H.text~=nil,H.text or "" end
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
function reaper.file_exists(path) return true end
function reaper.GetMousePosition() return 0,0 end
function reaper.UpdateArrange() end
function reaper.atexit(f) H.exit=f end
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
    h.root = str(root)
    work, fit = h.work, h.fit
    h.pkL = h.pkR = .2

    def step(x=-200, y=-200, cap=0, ch=0, dt=.06):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def point(x, y):
        a, b = fit.point(fit, x, y)
        return a, b

    def click(x, y, right=False, cap=None):
        a, b = point(x, y)
        c = (2 if right else 1) if cap is None else cap
        step(a, b, c)
        step(a, b, 0)

    def key(code, x=600, y=400):
        a, b = point(x, y)
        step(a, b, 0, ch=code)

    def typein(x, y, text, enter=True):
        click(x, y)
        assert work.search, ("field did not open", x, y)
        a, b = point(x, y)
        for ch in text:
            step(a, b, 0, ch=ord(ch))
        if enter:
            step(a, b, 0, ch=13)

    def wait(cond, frames=12):
        for _ in range(frames):
            if cond():
                return True
            step()
        return cond()

    step()
    step()
    width = fit.rectW
    left = int(width * .30)
    fx = int(width * .68) - 6
    end = width - 10

    # ---- Expanded FX Library: inline text, arrows, Esc, transport guard ----
    click(left + 118, 272)
    assert work.catalogOpen
    reads = h.fxReads
    assert reads == len(h.fx) + 1
    click(left + 228, 272)
    s = work.pageState(work,"FX_BROWSER")
    assert s.open and len(s.results) == len(h.fx)
    x = min(370, max(250, int(width * .265)))

    click(x + 55, 277)
    assert work.searchEditing(work,"fx_browser")
    for ch in "  Star   MAKER ":
        key(ord(ch), x + 55, 277)
    assert s.query == "Star   MAKER" and len(s.results) == 2
    # Chinese characters, Backspace and pseudo-IME code points.
    key(27)
    assert not work.search and s.query == "Star   MAKER"
    typein(x + 55, 277, "延迟")
    assert s.query == "延迟" and len(s.results) == 1 and "人声" in s.results[1].label
    # REAPER 6.65+ marks Unicode gfx.getchar values with ('u'):byte()<<24.
    click(x + 55, 277)
    a, b = point(x + 55, 277)
    step(a, b, 0, ch=0x75000000 + ord("深"))
    assert s.query == "深" and len(s.results) == 1
    step(a, b, 0, ch=8)
    assert s.query == "" and len(s.results) == len(h.fx)
    step(a, b, 0, ch=13)
    # Re-open through the real field and edit with Backspace.
    click(x + 55, 277)
    assert work.search
    for ch in "延迟":
        key(ord(ch), x + 55, 277)
    assert s.query == "延迟"
    # Insert a separating space, then remove the last Chinese character.
    a, b = point(x + 55, 277)
    step(a, b, 0, ch=1919379572)   # Right arrow collapses selection to end
    step(a, b, 0, ch=32)
    assert s.query == "延迟"
    for ch in "abc":
        step(a, b, 0, ch=ord(ch))
    assert s.query == "延迟 abc"
    step(a, b, 0, ch=8)
    step(a, b, 0, ch=8)
    step(a, b, 0, ch=8)
    assert s.query == "延迟", s.query
    step(a, b, 0, ch=8)
    assert s.query == "延迟"
    step(a, b, 0, ch=8)
    assert s.query == "延" and len(s.results) == 1
    # Paste replaces the selected query. Transport and other shortcuts are eaten.
    click(x + 55, 277)
    assert work.search and work.search.sel
    h.clip = "star maker"
    a, b = point(x + 55, 277)
    step(a, b, 0, ch=22)
    assert s.query == "star maker" and len(s.results) == 2
    step(a, b, 0, ch=32)
    step(a, b, 0, ch=ord("1"))
    assert s.query == "star maker 1" and len(h.clicks) == 0 and h.starts == 0
    step(a, b, 0, ch=8)
    step(a, b, 0, ch=8)
    assert s.query == "star maker" and len(s.results) == 2
    assert h.fxReads == reads
    # Arrow keys move the highlighted playback result without changing query.
    step(a, b, 0, ch=1685026670)
    first = s.results[1].label
    assert s.selected == first
    step(a, b, 0, ch=1685026670)
    second = s.results[2].label
    assert s.selected == second
    step(a, b, 0, ch=30064)
    assert s.selected == first
    # First Esc only leaves the field; the applied query stays.
    step(a, b, 0, ch=27)
    assert not work.search and s.query == "star maker" and len(s.results) == 2
    assert not h.quit and not work.quit
    # Clicking in the arrange view never generates a mouse event in gfx.
    # The query remains applied, but a refocused deck must not keep typing.
    click(x + 55, 277)
    assert work.search
    h.flags = 5  # gfx is visible and no longer has keyboard focus
    step()
    assert not work.search and s.query == "star maker"
    h.flags = 7
    click(x + 55, 277)
    assert work.search
    h.flags = 5
    step(ch=32)  # pending input on the blur frame must not start playback
    assert not work.search and s.query == "star maker" and len(h.clicks) == 0
    h.flags = 7
    # Keys work again after blur/Esc.
    click(x + 140, 338)  # click a result row
    assert not work.search
    key(32)              # SPACE toggles transport now
    assert len(h.clicks) == 1
    clicks = len(h.clicks)
    key(ord("1"))
    assert len(h.clicks) == clicks  # transport unchanged, no page shortcut

    # ---- FX compact library keeps its own query and scroll ----
    click(28, 273)  # restore three columns
    assert not s.open and work.catalogOpen
    click(left + 256, 272)
    assert work.searchEditing(work,"fx")
    for ch in "star":
        key(ord(ch), left + 256, 272)
    key(13, left + 256, 272)
    assert not work.search and work.fxQuery == "star" and len(work.fxResults) == 2
    assert s.query == "star maker" and len(s.results) == 2  # expanded state is independent
    assert h.fxReads == reads
    # Up/Down highlight rows in the compact library.
    click(left + 256, 272)
    key(1685026670, left + 256, 272)
    assert work.fxPick == 1 and work.offsets[2] == 0
    key(1685026670, left + 256, 272)
    assert work.fxPick == 2
    key(30064, left + 256, 272)
    assert work.fxPick == 1
    key(27, left + 256, 272)
    assert not work.search and work.fxQuery == "star"
    fx_keep = (work.fxQuery, len(work.fxResults))
    # Repeat edits never reload the catalog.
    for q in ("maker star", "深海", "star"):
        typein(left + 256, 272, q)
        assert h.fxReads == reads
    assert work.fxQuery == "star" and len(work.fxResults) == 2

    # ---- SAMPLES: compact inline search, cached tree, stale results ----
    click(fx + 110, 272)
    assert work.fileOpen and not work.fileQuery
    work.fileFolder(work,"C:/Test/")
    assert wait(lambda: work.scan is None and len(work.files) > 4200, 8)
    step()
    assert len(work.fileRows) > 4200
    reads = h.fileReads
    typein(end - 108, 272, "Snare")
    assert wait(lambda: not work.searchBusy, 8)
    assert work.fileQuery == "Snare" and len(work.fileRows) == 1
    assert work.fileRows[1].name == "Snare_Loop_140.wav"
    done_reads = h.fileReads
    assert done_reads >= reads
    # Changing the word again does not enumerate the folder or its subfolders.
    for q, n in (("vocal", 1), ("kick", 4201), ("snare", 1), ("kick", 4201)):
        typein(end - 108, 272, q)
        assert wait(lambda: not work.searchBusy, 8)
        assert work.fileQuery == q and len(work.fileRows) == n, (q, len(work.fileRows))
        assert h.fileReads == done_reads, (q, h.fileReads, done_reads)
    # A stale partial scan cannot overwrite the newer query.
    click(end - 108, 272)
    a, b = point(end - 108, 272)
    for ch in "kick":
        step(a, b, 0, ch=ord(ch))
    assert len(work.fileRows) > 0 and work.searchBusy  # partial results from the first word
    click(end - 108, 272)
    assert work.search and work.search.sel
    for ch in "zzzz":
        step(a, b, 0, ch=ord(ch))
    step(a, b, 0, ch=13)
    assert work.fileQuery == "zzzz"
    assert wait(lambda: not work.searchBusy, 8)
    assert len(work.fileRows) == 0, len(work.fileRows)
    assert h.fileReads == done_reads

    # ---- Expanded SAMPLES header: Esc stops editing first; basket keys ----
    work.setProjectValue(work,"basket.1", "C:/Test/Perc/Snare_Loop_140.wav")
    click(fx + 158, 272)
    assert work.sampleWide
    step()
    basket = work.pageState(work,"BASKET")
    basket.open = True
    step()
    assert wait(lambda: basket.slots[1] and basket.slots[1].path == "C:/Test/Perc/Snare_Loop_140.wav", 4)
    # Expanded SAMPLES header has the same inline field.
    typein(end - 110, 272, "snare")
    assert wait(lambda: not work.searchBusy, 8)
    assert work.fileQuery == "snare" and len(work.fileRows) == 1
    # The same recessed input as Finder and FX, with space for long names.
    found = [v for _, v in work.rackText.items() if v[1] == "snare" and v[3] == 265]
    assert len(found) == 1 and found[0][5] == 25 and found[0][6] == 17
    # Typing digits/spaces inside the field never reaches BASKET or transport.
    starts, clicks_before = h.starts, len(h.clicks)
    click(end - 110, 272)
    assert work.searchEditing(work,"samples")
    a, b = point(end - 110, 272)
    for ch in "1 2":
        step(a, b, 0, ch=ord(ch))
    assert work.fileQuery == "1 2" and h.starts == starts and len(h.clicks) == clicks_before
    assert basket.slots[1] and not work.cargo
    step(a, b, 0, ch=13)
    assert not work.search
    # Start a preview while editing and press Esc: first Esc only leaves input.
    click(end - 110, 272)
    a, b = point(end - 110, 272)
    for ch in "snare":
        step(a, b, 0, ch=ord(ch))
    assert wait(lambda: not work.searchBusy, 8)
    assert work.fileQuery == "snare" and len(work.fileRows) == 1
    work.listen(work, work.fileRows[1], 0)
    assert work.playingFile
    step(a, b, 0, ch=27)
    assert not work.search and work.playingFile and not h.quit
    # The same key is no longer consumed: it stops preview, then digit 1 listens.
    step(a, b, 0, ch=27)
    assert not work.playingFile
    starts = h.starts
    key(ord("1"))
    assert h.starts == starts + 1
    # Blur by clicking another place restores normal keys as well.
    click(end - 110, 272)
    assert work.searchEditing(work,"samples")
    a, b = point(end - 110, 272)
    for ch in "vocal":
        step(a, b, 0, ch=ord(ch))
    click(600, 300)  # click outside the field/sample list
    assert not work.search
    assert wait(lambda: not work.searchBusy, 8)
    assert work.fileQuery == "vocal" and len(work.fileRows) == 1
    assert work.fileRows[1].name == "Vocal_Chop.wav"
    samples_keep = (work.fileQuery, len(work.fileRows))
    # Restore three columns; the sample query and rows stay cached.
    click(31, 275)  # expanded monitor corner toggle
    assert not work.sampleWide
    assert (work.fileQuery, len(work.fileRows)) == samples_keep

    # ---- TRACK FINDER shares the editor but keeps its own state ----
    click(34, 273)  # expand TRACKS -> TRACK FINDER
    assert work.finderOpen
    fs = work.pageState(work,"TRACK_FINDER")
    assert wait(lambda: len(fs.rows) >= 24, 6)
    fx_x = min(370, max(250, int(width * .265))) + 100
    clicks_before = len(h.clicks)
    click(fx_x, 278)
    assert work.searchEditing(work,"finder")
    a, b = point(fx_x, 278)
    for ch in "stem":
        step(a, b, 0, ch=ord(ch))
    assert fs.query == "stem"
    step(a, b, 0, ch=1685026670)
    assert fs.pick == 1
    step(a, b, 0, ch=1685026670)
    assert fs.pick == 2 and fs.offsets[1] >= 0
    step(a, b, 0, ch=30064)
    assert fs.pick == 1
    step(a, b, 0, ch=ord(" "))
    step(a, b, 0, ch=ord("5"))
    assert len(h.clicks) == clicks_before
    step(a, b, 0, ch=13)
    assert not work.search and fs.query == "stem 5"
    # #number jumps through the same editor, invalid numbers keep the old word.
    typein(fx_x, 278, "#999")
    assert work.msg == "TRACK NOT FOUND" and fs.query == "stem 5"
    typein(fx_x, 278, "#5")
    assert h.sel == 5 and fs.query == ""
    typein(fx_x, 278, "vox")
    assert fs.query == "vox" and len(fs.rows) == 1 and fs.rows[1].name == "Vox Lead"
    finder_keep = (fs.query, len(fs.rows))
    # Other browser states survived the finder.
    assert (work.fxQuery, len(work.fxResults)) == fx_keep
    assert (work.fileQuery, len(work.fileRows)) == samples_keep
    # Close and reopen: the three browsers remain independent.
    click(28, 273)
    assert not work.finderOpen
    assert (work.fxQuery, len(work.fxResults)) == fx_keep
    assert (work.fileQuery, len(work.fileRows)) == samples_keep
    click(34, 273)
    assert work.finderOpen and (fs.query, len(fs.rows)) == finder_keep
    # Project switch discards the editor and per-project browser queries.
    click(fx_x, 278)
    assert work.searchEditing(work,"finder")
    h.project = "B"
    step()
    assert not work.search and not work.finderOpen and not work.fileOpen and not work.catalogOpen
    assert work.offsets[1] == 0 and work.offsets[2] == 0 and work.offsets[3] == 0
    print("OK: shared inline search keyboard, Chinese/UTF-8, paste, Esc/blur, transport and basket guards, cached rescans, stale results, independent browsers")
