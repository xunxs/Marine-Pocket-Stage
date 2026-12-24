"""Drive the built FX Library via actual rack hit targets, against a temporary REAPER index."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

MOCK = r"""
H.project,H.prefs,H.reads,H.adds="A",{},0,{}
H.tracks={{IP_TRACKNUMBER=1,title="Lead"},{IP_TRACKNUMBER=2,title="Drums"}}
H.sel=H.tracks[1]
H.fx={
  {"CLAP: Aster (Acme)","com.acme.aster"},
  {"JS: Frequency Spectrum Analyzer Meter (Cockos)","analysis/gfxanalyzer"},
  {"JS: MIDI Sequencer","midi/seq"},
  {"VST: ReaEQ (Cockos)","reaeq.dll"},
  {"VST3: Star Light (Maker)",[[C:\VST3\Star Light.vst3]]},
  {"VST3i: Drum Room (Maker)","Drum_Room.vst3"},
  {"AU: Maker: Star Delay","delay"},
  {"VST3: 人声延迟 (深海)","vocal_delay.vst3"},
}
for i=1,32 do H.fx[#H.fx+1]={"VST: Number "..i.." (Test)","test"..i} end
function reaper.GetResourcePath() return H.root end
function reaper.GetExtState(ns,k) if k=="rackLayout" then return "columns" end;return H.prefs[k] or "" end
function reaper.SetExtState(ns,k,v) H.prefs[k]=v end
function reaper.DeleteExtState(ns,k) H.prefs[k]=nil end
function reaper.EnumInstalledFX(i)
  H.reads=H.reads+1
  local t=H.fx[i+1]
  if not t then return false end
  return true,t[1],t[2]
end
function reaper.EnumProjects() return H.project end
function gfx.showmenu(s) H.menu=s;return H.choice or 0 end
function reaper.MB() return H.confirm or 7 end
function reaper.GetUserInputs() return H.text~=nil,H.text end
function reaper.GetTrack(_,i) return H.tracks[i+1] end
function reaper.CountTracks() return #H.tracks end
function reaper.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function reaper.GetSetMediaTrackInfo_String(t,k) return true,t.title end
function reaper.GetSelectedTrack() return H.sel end
function reaper.SetOnlyTrackSelected(t) H.sel=t end
function reaper.TrackFX_GetCount() return 0 end
function reaper.TrackFX_AddByName(t,name,rec,mode)
  assert(not rec and mode==-1)
  if H.fail then return -1 end
  H.adds[#H.adds+1]={track=t.IP_TRACKNUMBER,name=name}
  return 0
end
function reaper.TrackFX_Show() end
function reaper.GetCursorPosition() return 0 end
"""

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "reaper-fxtags.ini").write_text(
        "[category]\nStar_Light.vst3=Dynamics|Mastering\ncom.acme.aster=Reverb\n"
        "[developer]\ncom.acme.aster=EQ\n", encoding="utf-8")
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

    def step(x=-100, y=-100, cap=0, ch=0):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(.06)
        assert not h.err, h.err

    def click(x, y, choice=0, right=False):
        h.choice = choice
        point = fit.point(fit, x, y)
        step(*point, 2 if right else 1)
        step(*point)

    def typein(x, y, text, enter=True):
        click(x, y)
        point = fit.point(fit, x, y)
        for key in text:
            step(*point, ch=ord(key))
        if enter:
            step(*point, ch=13)

    step()
    step()
    width = fit.rectW
    left = int(width * .30)
    x = min(370, max(250, int(width * .265)))

    def expand():
        click(left + 118, 272)
        assert work.catalogOpen
        click(int(width * .68) - 38, 272)
        state = work.pageStates.FX_BROWSER
        assert state.open and len(state.results) == len(h.fx)
        return state

    # The three WIDE entries use one navigation row. Opening FX CHAIN
    # must not scan the library, create a rack, or insert any effects.
    click(int(width * .68) - 38, 272)
    fx = work.pageStates.FX_BROWSER
    assert fx.open and not work.catalogOpen and not work.activeRack
    click(206, 277)  # SAMPLES
    assert work.fileOpen and work.sampleWide and not fx.open
    click(42, 277)  # ROUTING
    routing = work.pageStates.ROUTING_WIDE
    assert routing.open and not work.fileOpen and not work.sampleWide
    click(122, 277)  # FX RACK
    assert fx.open and not routing.open and not work.catalogOpen
    click(width - 50, 277)  # COMPACT
    assert not fx.open and not work.activeRack and not h.reads and not len(h.adds)

    s = expand()
    assert h.reads == len(h.fx) + 1
    assert [work.fxLookup[h.fx[i][1]].kind for i in range(1, 8)] == [
        "REVERB", "METER", "OTHER", "EQ", "DYNAMICS", "INST", "DELAY"]
    assert s.results[1].display == "Star Delay"
    assert len(h.adds) == 0 and not h.prefs.fxGroups
    click(width - 111, 277)
    assert s.offsets[2] > 0 and work.offsets[2] == 0
    click(width - 143, 277)
    assert s.offsets[2] == 0
    click(width - 186, 277)
    assert s.size == 4
    click(x + 140, 338)
    first = s.results[1].label
    assert s.selected == first and len(h.adds) == 0 and not work.cargo
    click(x + 17, 338)
    click(x // 2, 306)
    assert s.mode == "FAV" and len(s.results) == 1
    h.text = "人声 FX 100%"
    click(width - 102, 338, 1)
    assert work.fxCollections.members[1][first]
    click(45, 306)
    click(38, 367)
    assert s.group == 1 and len(s.results) == 1
    h.text = "人声"
    click(55, 337, 3)
    assert s.names[1] == h.text
    click(55, 337, 4)
    assert s.group == 1 and len(s.names) == 1  # cancel deletion
    click(38, 367)
    assert not s.group
    typein(x + 142, 277, "maker star")
    assert len(s.results) == 2
    click(x + 46, 307, 3)
    assert s.format == "VST3" and len(s.results) == 1
    click(x + 159, 307, 2)
    assert s.maker == "Maker"
    # Switching subviews or tools keeps the expanded filters and scroll state.
    click(x + 46, 277)  # CHAIN
    assert not work.catalogOpen and s.open and not work.activeRack
    click(x + 64, 310)  # ADD FX › opens the library
    assert work.catalogOpen and s.open and len(s.results) == 1
    click(206, 277)
    assert work.sampleWide and not s.open
    click(42, 277)
    assert routing.open and work.catalogOpen
    click(122, 277)
    assert s.open and not routing.open and work.catalogOpen
    assert s.maker == "Maker" and s.query == "maker star" and len(s.results) == 1
    assert not len(h.adds) and h.reads == len(h.fx) + 1
    click(x + 142, 277, right=True)
    assert not s.query and len(s.results) == 2
    click(width - 351, 277)
    assert not s.format and not s.maker and len(s.results) == len(h.fx)
    assert h.reads == len(h.fx) + 1
    click(width - 276, 277)
    assert h.reads == 2 * (len(h.fx) + 1)
    click(x + 340, 307, 3)
    assert h.sel.IP_TRACKNUMBER == 2
    h.fail = True
    click(width - 66, 338)
    assert not h.prefs.fxRecent and not len(h.adds)
    h.fail = False
    h.ps = 5
    click(width - 66, 338)
    assert len(h.adds) == 0
    h.ps = 0
    click(width - 66, 338)
    assert len(h.adds) == 1 and h.adds[1].track == 2 and h.adds[1].name == first
    step(*fit.point(fit, x + 140, 338), 1)
    step(*fit.point(fit, 35, 303), 1)
    step(*fit.point(fit, 35, 303))
    assert len(h.adds) == 2 and h.adds[2].track == 1 and h.sel.IP_TRACKNUMBER == 2
    click(x - 45, 307)
    assert s.mode == "RECENT" and len(s.results) == 1 and s.results[1].label == first
    click(width - 50, 273)
    assert not s.open and work.catalogOpen and work.fxQuery == ""
    # Compact Library uses the same multi-word rules as the expanded browser.
    star_au, star_vst3 = "AU: Maker: Star Delay", "VST3: Star Light (Maker)"
    zh_fx = "VST3: 人声延迟 (深海)"
    reads = h.reads
    typein(int(width * .68) - 151, 272, "maker star")
    assert work.fxQuery == "maker star" and len(work.fxResults) == 2
    assert {work.fxResults[1], work.fxResults[2]} == {star_au, star_vst3}
    click(left + 48, 295, 3)
    assert work.format == "VST3" and len(work.fxResults) == 1 and work.fxResults[1] == star_vst3
    click(left + 48, 295, right=True)
    assert not work.format and len(work.fxResults) == 2
    typein(int(width * .68) - 151, 272, "  Star   MAKER ")
    assert len(work.fxResults) == 2
    typein(int(width * .68) - 151, 272, "人声")
    assert len(work.fxResults) == 1 and work.fxResults[1] == zh_fx
    typein(int(width * .68) - 151, 272, "延迟 深海")
    assert len(work.fxResults) == 1 and work.fxResults[1] == zh_fx
    typein(int(width * .68) - 151, 272, "延迟 不存在")
    assert len(work.fxResults) == 0
    click(int(width * .68) - 125, 272)
    assert work.fxQuery == "" and len(work.fxResults) == len(h.fx)
    typein(int(width * .68) - 151, 272, "   ")
    assert work.fxQuery == "" and len(work.fxResults) == len(h.fx)
    typein(int(width * .68) - 151, 272, "maker star")
    click(left + 230, 295)
    assert work.starOnly and len(work.fxResults) == 1 and work.fxResults[1] == first
    click(left + 230, 295)
    assert not work.starOnly and len(work.fxResults) == 2
    reads = h.reads
    click(left + 118, 272, right=True)
    assert h.reads == reads + len(h.fx) + 1
    assert work.fxQuery == "maker star" and len(work.fxResults) == 2
    click(int(width * .68) - 125, 272)
    assert work.fxQuery == "" and len(work.fxResults) == len(h.fx) and h.reads == reads + len(h.fx) + 1
    h.project, work.fxCollections = "B", None
    step()
    step()
    s = expand()
    assert s.size == 4 and len(s.names) == 1 and s.names[1] == "人声"
    assert work.fxCollections.members[1][first] and s.recent[1] == first
    click(38, 367)
    h.confirm = 6
    click(55, 337, 4)
    assert not s.group and not len(s.names) and not h.prefs["fxGroup1.1"]
    assert len(h.adds) == 2 and s.starred[first] and s.recent[1] == first
    # Group membership is many-to-many, including when removing the first group.
    for group in ("Lead", "Live"):
        h.text = group
        click(width - 118, 338, 1)
    assert work.fxCollections.members[1][first] and work.fxCollections.members[2][first]
    click(38, 367)
    click(55, 337, 5)
    assert s.names[1] == "Live" and work.fxCollections.members[1][first]
    click(width - 118, 338, 2)
    click(38, 367)
    assert s.emptyGroup and len(s.results) == 0 and len(h.adds) == 2
    # Shrinking cannot route a click on a chain row to the hidden browser.
    p.resize(812, 500)
    step()
    assert not work.rackWide
    click(719, 339)
    assert len(h.adds) == 2
    p.resize(1280, 791)
    step()
    assert work.rackWide and s.open and s.emptyGroup
    # Expanded browser shares word order, Chinese, clear, favorites and refresh.
    click(38, 367)
    assert not s.group
    typein(x + 142, 277, "star maker")
    assert s.query == "star maker" and len(s.results) == 2
    assert {s.results[1].label, s.results[2].label} == {star_au, star_vst3}
    typein(x + 142, 277, "  STAR   maker ")
    assert len(s.results) == 2
    typein(x + 142, 277, "人声")
    assert len(s.results) == 1 and s.results[1].label == zh_fx
    typein(x + 142, 277, "延迟 深海")
    assert len(s.results) == 1 and s.results[1].label == zh_fx
    typein(x + 142, 277, "maker star 深海")
    assert len(s.results) == 0
    click(width - 351, 277)
    assert s.query == "" and not s.format and not s.maker and len(s.results) == len(h.fx)
    typein(x + 142, 277, "   ")
    assert len(s.results) == len(h.fx)
    click(width - 351, 277)
    typein(x + 142, 277, "maker star")
    assert len(s.results) == 2
    click(x // 2, 306)
    assert s.mode == "FAV" and len(s.results) == 1 and s.results[1].label == first
    click(45, 306)
    assert s.mode == "ALL" and len(s.results) == 2
    reads = h.reads
    click(width - 276, 277)
    assert h.reads == reads + len(h.fx) + 1
    assert s.query == "maker star" and len(s.results) == 2
    click(width - 351, 277)
    assert s.query == "" and len(s.results) == len(h.fx) and h.reads == reads + len(h.fx) + 1
    print("OK: FX browser, metadata, filters, groups, persistence, recording guard, drag and track target")
