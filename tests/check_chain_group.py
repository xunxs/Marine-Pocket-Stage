"""Exercise top-level GROUP and name-only pin clicks in the assembled deck."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_focus import HOST, RACK, build_panel, gfx


FIXTURE = r"""
local H=_G.H
H.work,H.fit,H.calls,H.pins=work,fit,{},{}
H.tracks[2].fx=3
H.ids={"a","b","c"}
function reaper.TrackFX_GetFXGUID(t,i) return H.ids[i+1] or "fx"..i end
function reaper.TrackFX_GetOffline(t,i) return H.offline==i end
function reaper.TrackFX_GetEnabled(t,i) return H.bypass~=i end
function reaper.TrackFX_SetEnabled(t,i,on) H.bypass=not on and i or nil end
function reaper.TrackFX_GetIOSize(t,i) return 1,2,H.multi==i and 4 or 2 end
-- Capture only the handoff to the engine and the pin menu. The production
-- key routing, selection, button layout and preflight all run unchanged.
function work.fxRack.fromTrack(t,ids)
  H.calls[#H.calls+1]=t.ID.."/"..table.concat(ids,",")
end
function work:fxInputMenu(t,id) H.pins[#H.pins+1]=t.ID.."/"..id end
"""


def exercise(root, columns):
    entry = "last_draw = reaper.time_precise()\nloop()"
    script = root / build_panel.SCRIPT
    code = build_panel.assemble()
    assert entry in code
    script.write_text(code.replace(entry, FIXTURE + entry), encoding="utf8")
    host = HOST + RACK
    if columns:
        host += 'H.prefs.rackLayout="columns"\nfunction reaper.GetOS() return "OSX64" end'
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + host):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    h, work, fit = p.H, p.H.work, p.H.fit
    h.root = str(root)

    def step(x=-20, y=-20, cap=0, ch=0, dt=.17):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def pos(text, role=None):
        for a in work.rackText.values():
            if a[1] == text and (role is None or a[10] == role):
                return fit.point(fit, a[2]+a[4]/2, a[3]+a[5]/2)
        raise AssertionError((text, [a[1] for a in work.rackText.values()]))

    def click(xy, cap=1):
        step(*xy, cap)
        step(*xy)

    def slot(i):
        click(pos(f"{i:02d}", "range"))

    def group(xy=(-20, -20), cap=4, ch=7):
        step(*xy, cap, ch)

    step()
    step()
    state = work.pageStates.CHAIN
    assert bool(work.singlePage) != columns
    first = pos("VST: ReaEQ (Cockos)" if columns else "ReaEQ")
    second = pos("VST: ReaComp (Cockos)" if columns else "ReaComp")
    group(first)
    assert not len(h.calls)
    click(first, 2)
    assert len(h.pins) == 1 and h.pins[1] == "tr1/a" and not len(state.selected)
    click(second, 9)
    click(first, 9)
    assert len(state.selected) == 2 and pos("GROUP 2")
    group(first, 0, ord("g"))
    group(first, 12)  # Ctrl+Shift+G is not GROUP
    h.flags = 1
    group(first)
    h.flags = 0
    group(first)
    h.flags = 7
    assert not len(h.calls)

    if columns:
        group()
        assert not len(h.calls)
        group(first, 4, ord("g"))
        assert len(h.calls) == 1 and h.calls[1] == "tr1/a,b"
        click(second, 9)
        state.mode = "ON"
        step()
        assert not len(state.selected)
        click(first, 9)
        group(first)
        assert not len(state.selected) and len(h.calls) == 1
        state.mode = None
        p.rt.execute('H.nodes={[1]={renamed_name="MPS Rack - Tape",container_count="1"}}')
        step()
        click(second, 9)
        assert pos("OPEN RACK")
        work.sampleIndexClose(work)
        print("OK compact chain, Shift range, cursor scope, filters and OPEN RACK")
        return

    for xy in (pos("01", "range"), pos("ON", "lcd"), pos("Cockos"), pos("VST", "lcd")):
        click(xy, 2)
    assert len(h.pins) == 1 and len(state.selected) == 2
    # Listening through a switch never changes the identity of a group.
    click(pos("ON", "lcd"))
    assert h.bypass == 0 and pos("GROUP 2")
    click(pos("BYPASS", "lcd"))
    assert h.bypass is None and pos("GROUP 2")
    h.offline = 2
    step()
    click(pos("OFFLINE", "lcd"))
    assert work.msg == "FX OFFLINE" and [state.selected[i] for i in (1, 2)] == ["a", "b"]
    h.offline = None
    step()
    click(pos("Find in chain..."))
    group(first)
    assert work.search and not len(h.calls)
    step(ch=27)
    click(pos("ADD FX >"))
    group(first)
    assert work.catalogOpen and not len(h.calls)
    click(pos("< CHAIN"))
    assert len(state.selected) == 2
    h.ps = 5
    group()
    click(pos("GROUP 2"))
    assert not len(h.calls) and work.msg == "RECORDING"
    h.ps = 0
    h.offline = 1
    group()
    assert not len(h.calls) and work.msg == "OFFLINE FX"
    h.offline, h.multi = None, 1
    group()
    assert not len(h.calls) and work.msg == "CHECK FX PINS"
    h.multi = None
    p.rt.execute('H.nodes={[2]={parallel="1"}}')
    group()
    assert not len(h.calls) and work.msg == "PARALLEL BOUNDARY"
    h.nodes = None
    group()
    assert len(h.calls) == 1 and h.calls[1] == "tr1/a,b" and not len(state.selected)
    group()
    assert len(h.calls) == 1

    slot(3)
    slot(1)
    click(pos("GROUP 3"))
    assert len(h.calls) == 2 and h.calls[2] == "tr1/a,b,c"
    slot(1)
    h.sel = 2  # different track with matching mock GUIDs
    group()
    assert not len(state.selected) and len(h.calls) == 2
    slot(1)
    slot(2)
    h.ids[1], h.ids[2] = "b", "a"
    group()
    assert not len(state.selected) and len(h.calls) == 2
    slot(1)
    old_key = pos("GROUP 1")
    h.ids[1] = "replacement"
    click(old_key)
    assert not len(state.selected) and len(h.calls) == 2  # never + NEW RACK
    h.ids[2] = h.ids[1]
    slot(1)
    slot(2)
    group()
    assert not len(state.selected) and len(h.calls) == 2
    h.ids[2] = "other"
    slot(1)
    h.tracks[2].fx = 4
    group()
    assert not len(state.selected) and len(h.calls) == 2
    slot(1)
    state.query = "EQ"
    group()
    assert not len(state.selected) and len(h.calls) == 2
    state.query = ""
    step()
    slot(1)
    click(pos("ROUTING", "tab"))
    group(first)
    assert work.pageStates.ROUTING_WIDE.open and len(h.calls) == 2
    click(pos("FX RACK", "tab"))
    assert len(state.selected) == 1
    p.resize(1280, 208)
    group()
    assert fit.rackH == 0 and len(h.calls) == 2
    p.resize(576, 1510)
    step()
    assert fit.sideTabs
    p.rt.execute('H.nodes={[0]={renamed_name="MPS Rack - Tape",container_count="1"}}')
    step()
    click(pos("VST: ReaEQ (Cockos)"), 2)
    assert len(h.pins) == 1 and pos("OPEN RACK")
    group(cap=0)  # control character delivered after modifier release
    assert len(h.calls) == 3 and h.calls[3] == "tr2/replacement"
    # Rendering a long selection should not scan every pin on every frame.
    # Version changes and expiry refresh the preview. The key and the
    # button both catch a pin change even with a fresh, permissive preview.
    p.rt.execute("""
    H.nodes=nil
    H.tracks[2].fx=32
    H.reads=0
    for i=1,32 do H.ids[i]="long"..i end
    function reaper.TrackFX_GetPinMappings(tr,i,out,pin)
      H.reads=H.reads+1
      if pin>=0x1000000 then return 0,0 end
      if i==31 and H.custom and out==1 and pin==1 then return 1,0 end
      return 1<<pin,0
    end
    """)
    step()
    slot(1)
    work.offsets[2] = 31
    step()
    slot(32)
    btn = pos("GROUP 32")
    h.reads = 0
    h.version += 1
    step(*btn, dt=.05)
    reads = h.reads
    assert reads == 32*8
    step(*btn, dt=.05)
    assert h.reads == reads
    step(*btn, dt=.22)
    assert h.reads == 2*reads
    h.custom = True
    step(*btn, 4, 7, dt=.05)
    assert work.msg == "CHECK FX PINS" and len(h.calls) == 3 and h.reads > 2*reads
    h.reads = 0
    step(*btn, 1, dt=.05)
    assert h.reads and len(h.calls) == 3 and len(state.selected) == 32
    step(*btn)
    h.custom = False
    h.version += 1
    step(*btn)
    group()
    assert len(h.calls) == 4 and h.calls[4].endswith("long31,long32")
    assert not h.writes and not h.adds
    work.sampleIndexClose(work)
    print("OK visible chain only, stale targets, filters, recording, serial FX, pins and portrait")


if __name__ == "__main__":
    for columns in (False, True):
        with TemporaryDirectory() as tmp:
            exercise(Path(tmp), columns)
