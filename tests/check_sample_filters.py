"""L02 BPM / key / bar-count filters, shared tags and manual tag overrides.

Drives the assembled panel action through gfx_preview with a synthetic library.
Covers tag consistency across folder browsing, deep search and favourites,
near-project-BPM / range / key / bars filters, unknown visibility, stacked
filters, clear, BACK and favourites scroll restoration, manual tag edits in
ExtState (cancel, clear, undo, reload, stale entries) and a 24k-path run that
checks cached filtering never re-enumerates the folder tree.
"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_panel
import gfx_preview as gfx

MOCK = r"""
H.bpm=128
H.project,H.ext,H.prefs="A",{A={},B={}},{}
H.version,H.fxReads,H.fileReads,H.dirReads,H.starts,H.ps=0,0,0,0,0,0
H.clicks={};H.writes=0;H.listening=nil;H.cue=0;H.adds=0;H.response=0;H.cancel=false
H.lib={
  ["C:/Lib/"]={
    dirs={"Loops","Perc","Unknown","Pack_140BPM_F#m_2bars"},
    files={"Root_128BPM_F#m_2bars.wav","Kick_125.wav"},
  },
  ["C:/Lib/Loops/"]={dirs={},files={
    "Vox_128BPM_F#m_2bars.wav","Bass_140_bpm_Db_minor_4bars.wav","Drum_Loop_90.wav",
    "Hat_128BPM_C_maj_8bars.wav","Pad_124BPM_Gm_2bars.wav"}},
  ["C:/Lib/Perc/"]={dirs={},files={
    "Snare_Loop_140.wav","Clap_128BPM_Am_2bars.wav","Tom_100BPM_Em_1bar.wav"}},
  ["C:/Lib/Unknown/"]={dirs={},files={"808.wav","Kick_125_only.wav","Vocal_Chop.wav"}},
  ["C:/Lib/Pack_140BPM_F#m_2bars/"]={dirs={},files={"Vox_Loop.wav"}},
}
function reaper.EnumProjects() return H.project end
function reaper.CountTracks() return 0 end
function reaper.GetTrack() return nil end
function reaper.GetTrackGUID() return "tr" end
function reaper.ValidatePtr2() return false end
function reaper.GetMediaTrackInfo_Value() return 0 end
function reaper.SetMediaTrackInfo_Value() H.writes=H.writes+1 end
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
function reaper.Main_OnCommand(c,f) H.clicks[#H.clicks+1]=c end
function reaper.GetPlayPosition() return 0 end
function reaper.GetProjectLength() return 20 end
function reaper.SetEditCurPos(t) H.pos=t end
function reaper.GetSet_LoopTimeRange2() return 0,0,0 end
function reaper.GetSetRepeatEx() return 0 end
function reaper.TimeMap2_timeToBeats(p,t) return 0,0,4,0,4 end
function reaper.TimeMap_GetMeasureInfo() return 0 end
function reaper.TimeMap_GetTimeSigAtTime() return 4,4,H.bpm end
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
  if path~="" then H.listening=path;H.starts=H.starts+1 end
  if ms>=0 then H.cue=ms end
  return H.cue or 0
end
function reaper.EnumerateSubdirectories(path,i)
  H.dirReads=H.dirReads+1
  if i<0 then return nil end
  if path=="C:/Big/" then
    if i<40 then return string.format("Pack_%02d",i) end
    return nil
  end
  local e=H.lib[path]
  return e and e.dirs[i+1] or nil
end
function reaper.EnumerateFiles(path,i)
  H.fileReads=H.fileReads+1
  if i<0 then return nil end
  local pack=path:match("^C:/Big/Pack_(%d+)/$")
  if pack then
    if i>=600 then return nil end
    local n=tonumber(pack)*600+i+1
    if i<400 then
      local bpm=120+(i%20)
      local key=({"Am","Cm","Dm","Em"})[(i%4)+1]
      local bars=({2,4,8})[(i%3)+1]
      return string.format("Loop_%05d_%dBPM_%s_%dbars.wav",n,bpm,key,bars)
    end
    return string.format("Kick_%05d.wav",n)
  end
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
    h.root = tmp
    return p, h


def check_functional(code):
    p, h = start(code)
    work, fit = h.work, h.fit

    def step(x=-200, y=-200, cap=0, ch=0, dt=.06):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def click(x, y, right=False):
        a, b = fit.point(fit, x, y)
        step(a, b, 2 if right else 1)
        step(a, b, 0)

    def lua(code_text, *args):
        return p.rt.eval("function(w, ...) " + code_text + " end")(work, *args)

    def pref(key):
        v = h.prefs[key]
        return None if v is None else str(v)

    def wait(cond, frames=40):
        for _ in range(frames):
            if cond():
                return True
            step()
        return cond()

    def tags():
        out = []
        for a in work.rackText.values():
            out.append(a[1])
            if len(out) > 400:
                break
        return out

    def rack_entries(ymin, ymax, sz=None):
        rows = []
        for a in work.rackText.values():
            y = float(a[3])
            if ymin <= y <= ymax and (sz is None or float(a[6]) == sz):
                rows.append((str(a[1]), float(a[2]), y, float(a[4]), float(a[5]), float(a[6])))
        rows.sort(key=lambda r: (r[1], r[2]))
        return rows

    def find_button(name, ymin=295, ymax=353):
        for s, x, y, w, hh, _ in rack_entries(ymin, ymax):
            if s == name:
                return x + w / 2, y + hh / 2
        raise AssertionError(("button not found", name, rack_entries(260, 400)))

    def meta_state(path):
        return lua("""
          w.metaCache={}
          local m=w:metaFor(...)
          return tostring(m.bpm), tostring(m.keyText), tostring(m.bars)
        """, path)

    def row_index(path):
        for i, row in enumerate(work.fileRows.values(), start=1):
            if row.path == path:
                return i
        return None

    def tag_point(path):
        n = len(work.fileRows)
        idx = row_index(path)
        assert idx, path
        assert idx > work.offsets[3] and idx <= work.offsets[3] + work.sampleRows, ("row not visible", path)
        w = work.rackText and None
        right = (258 + 663) - (16 if n > work.sampleRows else 0)
        metaW = min(118, max(92, int(663 * .17)))
        metaX = right - 153 - metaW - 4
        y = work.sampleTop + (idx - 1 - work.offsets[3]) * work.sampleH + work.sampleH // 2
        return metaX + metaW / 2, y

    step()
    step()
    assert p.rt.eval("function() return type(_G.H.work.sampleMetadata) end")() == "table"
    assert p.rt.eval("function() return rawget(_G, 'sampleMetadata') == nil end")()
    h.root = "."
    work.showSamples(work, True)
    work.fileFolder(work, "C:/Lib/")
    assert wait(lambda: work.scan is None and len(work.files) > 0)
    step()

    # ---- Parser labels and consistency across directory/search/favourites ----
    root_file = "C:/Lib/Root_128BPM_F#m_2bars.wav"
    vox = "C:/Lib/Loops/Vox_128BPM_F#m_2bars.wav"
    bass = "C:/Lib/Loops/Bass_140_bpm_Db_minor_4bars.wav"
    pack = "C:/Lib/Pack_140BPM_F#m_2bars/Vox_Loop.wav"
    drum = "C:/Lib/Loops/Drum_Loop_90.wav"
    assert meta_state(root_file) == ("128", "F#m", "2")
    assert meta_state(bass) == ("140", "Dbm", "4")
    assert meta_state(pack) == ("140", "F#m", "2")
    assert meta_state(drum) == ("nil", "nil", "nil")
    assert meta_state("C:/Lib/Unknown/808.wav") == ("nil", "nil", "nil")

    work.sampleWide = True
    work.offsets[3] = 0
    work.rackNext = None
    step()
    assert work.sampleWide and work.sampleLeft == 250
    assert "128 F#m 2b" in tags()
    assert "? ? ?" not in tags()  # Unknown fields appear on hover only.

    # Same file in deep search keeps identical tags.
    work.fileFilter(work, "vox")
    assert wait(lambda: not work.searchBusy)
    assert sorted(r.name for r in work.fileRows.values()) == ["Vox_128BPM_F#m_2bars.wav", "Vox_Loop.wav"]
    assert meta_state(vox) == ("128", "F#m", "2")
    step()
    assert "128 F#m 2b" in tags()
    work.fileFilter(work, "")
    assert wait(lambda: work.scan is None and not work.searchBusy)
    step()

    # Starred list resolves the same path to the same labels.
    lua("w.starPaths={...}; w.starSet={[...]=true}", vox)
    work.favoriteSamples(work)
    step()
    assert work.starSamples and len(work.fileRows) == 1 and work.fileRows[1].path == vox
    assert meta_state(vox) == ("128", "F#m", "2")
    assert "128 F#m 2b" in tags()
    work.favoriteSamples(work)
    step()
    assert not work.starSamples

    # ---- Expanded filter controls: near, range, key, bars, unknown, clear ----
    work.fileFolder(work, "C:/Lib/")
    assert wait(lambda: work.scan is None and len(work.files) > 0)
    work.sampleWide = True
    step()
    click(*find_button("..."))
    step()
    assert work.sampleTools
    assert {s for s, *_ in rack_entries(295, 353)} >= {"BPM", "KEY", "BARS", "UNK+"}

    def all_deep():
        return wait(lambda: not work.searchBusy and work.fileDeep)

    def names():
        return sorted(r.name for r in work.fileRows.values())

    # Near project tempo 128 BPM +/-2% keeps 128 BPM rows and unknown rows.
    h.response = 2
    click(*find_button("BPM"))
    h.response = 0
    assert work.metaNearTol == 2 and all_deep()
    assert len(work.fileRows) == 10, names()
    step()
    assert "~128 2%" in tags() and "UNK+" in tags()
    # Hiding unknown rows leaves only the four known 128 BPM files.
    click(*find_button("UNK+"))
    assert work.metaUnknown is False and all_deep()
    assert len(work.fileRows) == 4, names()
    assert set(names()) == {"Root_128BPM_F#m_2bars.wav", "Vox_128BPM_F#m_2bars.wav",
                            "Hat_128BPM_C_maj_8bars.wav", "Clap_128BPM_Am_2bars.wav"}
    step()
    assert "UNK-" in tags()
    # Unknown rows come back when enabled; right click resets to shown.
    click(*find_button("UNK-"), right=True)
    assert work.metaUnknown is True and work.metaNearTol == 2
    assert all_deep() and len(work.fileRows) == 10

    # Right click on BPM clears the near filter and returns to browsing.
    step()
    click(*find_button("~128 2%"), right=True)
    assert work.metaNearTol == 0 and not work.fileDeep and not work.metaFilterActive(work)
    step()
    assert "BPM" in tags()

    # Range dialog: 128-130, then key F#m, then bars 2 stacked.
    h.response = 4
    h.text = "128-130"
    click(*find_button("BPM"))
    h.response = 0
    assert work.metaBpmText == "128-130" and all_deep()
    assert len(work.fileRows) == 10
    step()
    assert "128-130" in tags()

    h.text = "F#m"
    click(*find_button("KEY"))
    assert work.metaKeyText == "F#m" and all_deep()
    assert len(work.fileRows) == 8  # two F#m rows in range + six unknown
    h.text = "2"
    click(*find_button("BARS"))
    assert work.metaBarsText == "2" and all_deep()
    assert len(work.fileRows) == 8
    click(*find_button("UNK+"))
    assert all_deep() and len(work.fileRows) == 2
    assert set(names()) == {"Root_128BPM_F#m_2bars.wav", "Vox_128BPM_F#m_2bars.wav"}
    step()
    assert "F#m" in tags() and "2" in tags()

    # Invalid dialog input keeps the previous filter.
    h.text = "nonsense"
    click(*find_button("2"))
    assert work.metaBarsText == "2"
    h.text = "Bm"
    click(*find_button("F#m"))
    assert work.metaKeyText == "Bm" and all_deep()
    assert len(work.fileRows) == 0  # no known Bm and unknowns hidden
    h.text = ""
    click(*find_button("Bm"))
    assert work.metaKeyText is None and all_deep()

    # Clearing restores the browse offset and resets every metadata filter.
    click(*find_button("X", 260, 292), right=False)
    assert wait(lambda: work.scan is None and not work.searchBusy)
    assert not work.fileDeep and not work.metaFilterActive(work) and work.metaUnknown is True
    assert work.fileQuery == "" and work.metaBpmText is None and work.metaBarsText is None

    # Range + unknown mode with a query: X clears them together.
    h.response = 4
    h.text = "100-140"
    step()
    click(*find_button("BPM"))
    h.response = 0
    assert all_deep() and len(work.fileRows) == 14  # eight known + six unknown
    click(*find_button("UNK+"))
    assert all_deep() and len(work.fileRows) == 8
    h.text = ""
    step()
    click(*find_button("X", 260, 292))
    assert wait(lambda: work.scan is None and not work.searchBusy)
    assert not work.metaFilterActive(work) and work.metaUnknown is True and not work.fileDeep

    # ---- BACK restores query, filters and scroll position ----
    work.offsets[3] = 0
    work.fileFilter(work, "wav")
    assert wait(lambda: not work.searchBusy)
    h.response = 4
    h.text = "100-140"
    step()
    click(*find_button("BPM"))
    h.response = 0
    assert wait(lambda: not work.searchBusy and work.fileDeep)
    total = len(work.fileRows)
    assert total == 14, names()
    work.offsets[3] = 2
    step()
    assert work.offsets[3] == 2, work.offsets[3]
    target = work.fileRows[3]
    work.revealSample(work, target)
    assert wait(lambda: work.scan is None and not work.searchBusy)
    assert work.returnSearch and work.directory != "C:/Lib/"
    work.fileAction(work, "up")
    step()
    assert work.directory == "C:/Lib/" and work.fileQuery == "wav"
    assert work.metaBpmText == "100-140" and work.metaUnknown is True
    assert work.fileDeep and len(work.fileRows) == total
    assert work.offsets[3] == 2, work.offsets[3]
    assert "100-140" in tags() and "UNK+" in tags()
    # Unknown rows stay visible unless hidden; the filter still applies.
    assert any(r.name == "Drum_Loop_90.wav" for r in work.fileRows.values())

    # ---- Favourites save and restore metadata filters and scroll ----
    work.fileAction(work, "clear")
    assert wait(lambda: work.scan is None and not work.searchBusy and not work.fileDeep)
    h.response = 4
    h.text = "100-140"
    step()
    click(*find_button("BPM"))
    h.response = 0
    assert all_deep() and len(work.fileRows) == 14
    click(*find_button("UNK+"))
    assert all_deep() and len(work.fileRows) == 8
    work.offsets[3] = 1
    step()
    assert work.offsets[3] == 1
    lua("w.starPaths={...}; w.starSet={[...]=true}", "C:/Lib/Loops/Vox_128BPM_F#m_2bars.wav")
    work.favoriteSamples(work)
    step()
    assert work.starSamples and work.metaBpmText is None and work.metaUnknown is True
    assert len(work.fileRows) == 1
    # Filters also work inside favourites.
    h.text = "F#m"
    click(*find_button("KEY"))
    assert work.starSamples and len(work.fileRows) == 1 and work.metaKeyText == "F#m"
    h.text = "Am"
    click(*find_button("F#m"))
    assert len(work.fileRows) == 0 and work.metaKeyText == "Am"
    h.text = ""
    step()
    click(*find_button("Am"))
    assert work.metaKeyText is None and len(work.fileRows) == 1
    work.favoriteSamples(work)
    assert wait(lambda: not work.searchBusy and len(work.fileRows) == 8)
    step()
    assert not work.starSamples and work.metaBpmText == "100-140" and work.metaUnknown is False
    assert len(work.fileRows) == 8 and work.offsets[3] == 1
    work.fileAction(work, "clear")
    assert wait(lambda: work.scan is None and not work.searchBusy)

    # ---- Manual tag override: click tag, cancel, persistence, clear, undo ----
    work.fileFolder(work, "C:/Lib/Loops/")
    assert wait(lambda: work.scan is None and not work.searchBusy)
    work.sampleWide = True
    work.offsets[3] = 0
    step()
    assert meta_state(vox) == ("128", "F#m", "2")
    assert "128 F#m 2b" in tags()

    # Escape/cancel in the dialog protects the parser tags.
    h.cancel = True
    h.text = "999"
    click(*tag_point(vox))
    step()
    assert meta_state(vox) == ("128", "F#m", "2")
    assert h.dialog.title and "SAMPLE TAGS" in h.dialog.title.upper()
    assert h.dialog.val == "128 F#m 2"

    # Save BPM 130 and bars 4 (key stays automatic: no redundant override).
    h.text = "130 F#m 4"
    click(*tag_point(vox))
    step()
    assert meta_state(vox) == ("130", "F#m", "4")
    assert lua("local m=w:metaFor(...); return m.manual.bpm==true, m.manual.key==nil, m.manual.bars==true", vox) == (True, True, True)
    assert "130 F#m 4b" in tags()
    pages = int(pref("sampleMetaPages"))
    assert pages >= 1
    stored = "\n".join(pref("sampleMetaFix" + str(i)) or "" for i in range(1, pages + 1))
    assert vox + "\t130\t\t4" in stored, stored

    # The same override shows up in search and favourites.
    work.fileFilter(work, "vox")
    assert wait(lambda: not work.searchBusy)
    assert meta_state(vox) == ("130", "F#m", "4")
    step()
    assert "130 F#m 4b" in tags()
    work.fileFilter(work, "")
    assert wait(lambda: work.scan is None and not work.searchBusy)
    lua("w.starPaths={...}; w.starSet={[...]=true}", vox)
    work.favoriteSamples(work)
    step()
    assert "130 F#m 4b" in tags()
    work.favoriteSamples(work)
    step()

    # Simulate a reload from ExtState, including stale/invalid entries from
    # another machine: valid overrides stay, bad lines fall back quietly.
    h.prefs["sampleMetaFix1"] = (pref("sampleMetaFix1") or "") + (
        "\nC:/Old/Other/Device_Only.wav\t131\tCm\t8\n"
        + vox + "\t999\tnotakey\t0\nbroken line"
    )
    lua("w.metaFix=nil; w.metaCache={}; w.metaFixPages=nil")
    assert meta_state(vox) == ("130", "F#m", "4")
    # An override for a path absent on this machine stays dormant but valid;
    # the malformed duplicate line for voxel was ignored above.
    assert meta_state("C:/Old/Other/Device_Only.wav") == ("131", "Cm", "8")
    step()
    assert "130 F#m 4b" in tags()

    # Right click: menu -> CLEAR; again -> UNDO restores the edited values.
    step()
    h.response = 2
    click(*tag_point(vox), right=True)
    h.response = 0
    step()
    assert meta_state(vox) == ("128", "F#m", "2")
    assert "128 F#m 2b" in tags()
    h.response = 2
    click(*tag_point(vox), right=True)
    h.response = 0
    step()
    assert meta_state(vox) == ("130", "F#m", "4")
    assert "130 F#m 4b" in tags()
    # Empty dialog text clears the manual override completely.
    h.text = ""
    click(*tag_point(vox))
    step()
    assert meta_state(vox) == ("128", "F#m", "2")
    assert pref("sampleMetaFix1") is None or vox not in (pref("sampleMetaFix1") or "")
    assert "128 F#m 2b" in tags()

    # A manually fixed row can now satisfy a filter its parsed tags miss.
    h.text = "130 F#m 4"
    click(*tag_point(vox))
    assert meta_state(vox) == ("130", "F#m", "4")
    work.fileFolder(work, "C:/Lib/")
    assert wait(lambda: work.scan is None and len(work.files) > 0)
    step()
    work.setMetaBarsFilter(work, "4")
    work.setMetaKeyFilter(work, "F#m")
    assert all_deep()
    click(*find_button("UNK+"))
    assert all_deep()
    # Known F#m with 4 bars: only the manually fixed Vox (parsed bars=2).
    assert names() == ["Vox_128BPM_F#m_2bars.wav"], names()
    work.fileAction(work, "clear")
    assert wait(lambda: work.scan is None and not work.searchBusy)

    print("OK: metadata filters, shared tags, unknown visibility, manual ExtState tags, clear, BACK and favourites restore")


def check_24k(code):
    p, h = start(code)
    work, fit = h.work, h.fit
    # Lupa len() reports raw slots. Ask Lua for the actual visible prefix.
    row_count = p.rt.eval("function() return #H.work.fileRows end")

    def step(dt=.06):
        p.set_state(mx=-200, my=-200, cap=0, ch=0)
        p.step(dt)
        assert not h.err, h.err

    def wait(cond, frames=200):
        for _ in range(frames):
            if cond():
                return True
            step()
        return cond()

    step()
    step()
    h.root = "."
    work.showSamples(work, True)
    work.fileFolder(work, "C:/Big/")
    assert wait(lambda: work.scan is None and len(work.files) == 40)
    work.sampleWide = True
    work.rackNext = None
    step()
    reads0, dirs0 = int(h.fileReads), int(h.dirReads)

    import time
    t0 = time.perf_counter()
    assert work.setMetaBpmRange(work, "126-130")
    assert wait(lambda: not work.searchBusy and row_count() == 12000, 320)
    cold = time.perf_counter() - t0
    reads1, dirs1 = int(h.fileReads), int(h.dirReads)
    builds = int(work.metaBuilds)
    assert builds == 24000, builds
    assert row_count() == 12000
    assert reads1 > reads0 and dirs1 > dirs0
    tree = p.rt.eval("function(w) return tostring(w.tree) end")(work)
    max_step = 0.0

    # Narrowing later uses the cached tags and the cached tree only.
    def timed(label, action, expect):
        nonlocal max_step
        t = time.perf_counter()
        action()
        for _ in range(200):
            if not work.searchBusy and row_count() == expect:
                break
            s = time.perf_counter()
            step()
            max_step = max(max_step, time.perf_counter() - s)
        else:
            raise AssertionError((label, row_count(), expect))
        elapsed = time.perf_counter() - t
        assert int(h.fileReads) == reads1 and int(h.dirReads) == dirs1, (label, h.fileReads, h.dirReads)
        assert int(work.metaBuilds) == builds, (label, work.metaBuilds)
        assert p.rt.eval("function(w) return tostring(w.tree) end")(work) == tree
        assert elapsed < 2.5, (label, elapsed)
        return elapsed

    warm = timed("range 124-132", lambda: work.setMetaBpmRange(work, "124-132"), 15200)
    timed("unknown hidden", lambda: work.setMetaUnknown(work, False), 7200)
    timed("key Am", lambda: work.setMetaKeyFilter(work, "Am"), 2400)
    timed("bars 2", lambda: work.setMetaBarsFilter(work, "2"), 800)

    # Clearing returns to normal browsing without enumerating anything.
    t = time.perf_counter()
    work.clearMetaFilter(work)
    assert wait(lambda: work.scan is None and not work.searchBusy and not work.fileDeep, 60)
    assert int(h.fileReads) == reads1 and int(h.dirReads) == dirs1
    assert int(work.metaBuilds) == builds

    # Switching project tempo while NEAR is active only re-runs the cached tree.
    p.rt.execute("""
      local tempo=H.work.projectTempo
      H.tempoReads=0
      H.work.projectTempo=function(self)
        H.tempoReads=H.tempoReads+1
        return tempo(self)
      end
    """)
    work.setMetaNear(work, 2)
    assert wait(lambda: not work.searchBusy and row_count() == 12000)
    work.setMetaUnknown(work, False)
    assert wait(lambda: not work.searchBusy and row_count() == 4000)
    work.offsets[3] = 3
    step()
    assert work.offsets[3] == 3
    h.bpm = 139
    t = time.perf_counter()
    for _ in range(120):
        step()
        if not work.searchBusy and row_count() == 2400:
            break
    else:
        raise AssertionError(("tempo", row_count()))
    tempo_time = time.perf_counter() - t
    assert work.offsets[3] == 3, work.offsets[3]
    assert int(h.fileReads) == reads1 and int(h.dirReads) == dirs1
    assert int(work.metaBuilds) == builds
    assert p.rt.eval("function(w) return tostring(w.tree) end")(work) == tree
    assert tempo_time < 2.5
    # The visible page polls tempo changes. Candidate rows share a snapshot.
    assert 0 < h.tempoReads < 600, h.tempoReads
    assert "~139 2%" in [a[1] for a in work.rackText.values()]
    print(f"OK: 24k paths cold {cold:.2f}s, cached filter {warm:.3f}s, tempo {tempo_time:.3f}s, max frame {max_step:.3f}s")


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    code = build_panel.assemble()
    check_functional(code)
    check_24k(code)
print("OK: L02 sample metadata filters complete")
