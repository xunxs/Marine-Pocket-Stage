"""Drag the existing routing keys on a live mock deck, never a real project."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_sidechain import MOCK, build_panel, gfx


def exercise(script, size, ratio=1):
    host = MOCK + f"""
function reaper.GetOS() return "{'Other' if ratio == 1 else 'macOS-arm64'}" end
local init=gfx.init
function gfx.init(...) init(...);gfx.ext_retina={ratio} end
if {ratio}==2 then H.theme="MarinePocketStage_Night.ReaperThemeZip" end
"""
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + host):
        p = gfx.PanelPreview(str(script), scale=1, auto_dock=False,
                             dock_size=tuple(v * ratio for v in size))
    h, w, fit = p.H, p.H.work, p.H.fit

    def step(x=-1, y=-1, cap=0, ch=0, dt=.08):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err and not h.quit, (size, h.err)

    def point(text):
        box = next(t for t in w.rackText.values() if t[1] == text)
        xy = fit.point(fit, box[2] + box[4] / 2, box[3] + box[5] / 2)
        assert xy != (0, 0) and 0 <= xy[0] < p.win_w and 0 <= xy[1] < p.win_h
        return xy

    def tap(text):
        xy = point(text)
        step(*xy, 1)
        step(*xy)
        step()

    def start(key="SIDECHAIN"):
        xy = point(key)
        step(*xy, 1)
        assert w.cargo and w.cargo.kind == "ROUTE" and not state.plan
        # The temporary track bank faces the key across an inert gutter.
        step(*fit.point(fit, 65 if fit.sideTabs else 480, 332), 1)
        assert w.cargo.moved and not state.plan
        return xy

    step()
    if size[1] < 400:
        fit.setFocus(fit, True)
    step()
    step()
    tap("ROUTING")
    state = w.pageStates.ROUTING_WIDE
    assert state.open
    # A click, including tiny pointer motion, retains the original defaults.
    x, y = point("FX RETURN")
    step(x, y, 1)
    step(x + 2, y, 1)
    assert not w.cargo.moved and not state.plan
    step(x + 2, y)
    assert state.plan.newTrack and point("CANCEL")
    tap("CANCEL")
    h.ps = 4
    tap("SIDECHAIN")
    assert state.plan.dstId == "T2" and w.routePlanCheck(w, state.plan) == "RECORDING"
    tap("CANCEL")
    h.ps = 0

    # The pinned origin can differ from the native selection. A highlighted
    # row, not the row under the pointer after a refresh, is the only target.
    w.pin(w, h.tr[1])
    h.sel = h.tr[4]
    step(dt=.3)
    assert w.target(w).id == "T1"
    for cancel in ("esc", "right", "source", "gutter", "changed", "outside", "record"):
        start()
        target = point("03   BUS A")
        step(*target, 1)
        assert w.dropRow.id == "T3"
        if cancel == "esc":
            step(*target, 1, 27)
        elif cancel == "right":
            step(*target, 3)
        elif cancel == "changed":
            target = point("02   BASS")
        elif cancel == "record":
            h.ps = 4
            step(*target, 1)
            h.ps = 0
        else:
            target = (-1, -1) if cancel == "outside" else point(
                "01   KICK" if cancel == "source" else "Drop here to cancel")
            step(*target, 1)
            assert not w.dropRow
        step(*target)
        step()
        assert not w.cargo and not state.plan and not h.undo and not len(h.log), cancel

    for key, kind, channel in (("SIDECHAIN", "sidechain", 2), ("FX RETURN", "return", 0)):
        start(key)
        target = point("03   BUS A")
        step(*target, 1)
        step(*target)
        plan = state.plan
        assert not w.cargo and plan.kind == kind and plan.srcId == "T1" and plan.dstId == "T3"
        assert not plan.newTrack and plan.dstChan == channel and point("CONFIRM")
        assert h.sel.id == "T4" and w.lock == "T1"
        before = len(h.log), h.undo
        tap("CONFIRM")  # accidental second press during the settling period
        assert state.plan and (len(h.log), h.undo) == before
        step(dt=.35)
        tap("CONFIRM")
        assert not state.plan and h.undo == before[1] + 1 and len(h.tr) == 4
        send = h.tr[1].sends[1]
        assert send.dest.id == "T3" and send.dstchan == channel
        assert h.tr[3].I_NCHAN == channel + 2 and h.tr[3].B_MAINSEND == 1
        assert h.undoLast() and not len(h.tr[1].sends) and h.tr[3].I_NCHAN == 2
        step(dt=.3)
        step()

    # Wheel events belong to the temporary list, never to the send behind it.
    p.rt.execute("""
    for i=4,35 do reaper.InsertTrackAtIndex(i,false) end
    H.addSend(1,2)
    H.log={}
    """)
    step()
    step()
    start()
    target = point("02   BASS")
    step(*target, 1)
    p.rt.globals().gfx.mouse_wheel = -120
    step(*target, 1)
    assert w.dropAt > 0 and w.dropRow.id != "T2" and not len(h.log)
    dest = w.dropRow.id
    step(*target)
    assert state.plan.dstId == dest and not len(h.log) and not w.dropAt
    tap("CANCEL")

    # An appended send can be many screens down. Show the correct destination
    # once; the highlight must not keep pulling the page back after scrolling.
    h.tr[2].name = "长轨名 Bass Reverb Return " * 7
    for i in range(5, 19):
        h.addSend(1, i)
    step(dt=.3)
    tap("SIDECHAIN")
    tap("CONFIRM")
    assert state.offsets[2] > 0 and state.recent.idx == 15 and point("SC 3/4")
    assert point(h.tr[2].name) and h.sel.id == "T4" and w.lock == "T1"
    at = state.offsets[2]
    tap("<")
    assert state.offsets[2] < at
    at = state.offsets[2]
    step(dt=2)
    assert not state.recent
    tap("FX RETURN")
    tap("CANCEL")
    assert state.offsets[2] == at

    # Leave the filter in place when the new send is deliberately excluded.
    h.response = 3
    tap("ROUTES")
    h.response = 0
    tap("FX RETURN")
    tap("CONFIRM")
    assert state.kind == "IN" and not state.recent and "FILTER" in w.msg
    assert w.dropResult and "HIDDEN BY FILTER" in w.dropResult.detail
    tap("RESET")

    # A different source in the preview does not retarget the pinned deck.
    tap("SIDECHAIN")
    h.response = 3
    tap("SOURCE")
    h.response = 0
    assert state.plan.srcId == "T3" and point("03   BUS A")
    if not fit.sideTabs:
        assert point("0 SEND")
    tap("CONFIRM")
    assert h.tr[3].sends[1].dest.id == "T2" and "03 > 02" in w.msg
    assert not state.recent and h.sel.id == "T4" and w.lock == "T1"
    print("OK", size, ratio, "x route click, cancel, pinned drag, preview, undo, wheel and reveal")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / build_panel.SCRIPT
        entry = "last_draw = reaper.time_precise()\nloop()"
        code = build_panel.assemble()
        assert entry in code
        script.write_text(code.replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry), encoding="utf8")
        for size in ((340, 250), (558, 250), (380, 720), (1280, 791)):
            exercise(script, size)
        exercise(script, (340, 250), 2)
