"""Exercise send faders through the assembled deck and a memory-only REAPER mock."""
from io import StringIO
from math import isclose, log10
from unittest.mock import patch

from check_routing import MOCK, build_panel, gfx


def exercise(code, size, ratio=1):
    host = MOCK + f"""
function reaper.GetOS() return "{'Other' if ratio == 1 else 'macOS-arm64'}" end
local init=gfx.init
function gfx.init(...) init(...);gfx.ext_retina={ratio} end
H.prefs.rackLayout=""
-- As on the current host, changing automation mode may increment the
-- project revision without creating a new undo entry. Legacy hosts are
-- exercised separately by check_send_overlap.
function reaper.Undo_GetCurEntry() return H.undo end
function reaper.Undo_GetNumEntries() return H.undo+1 end
function reaper.Undo_GetEntryTime(_,i) return 12345+i end
function reaper.Undo_IsEntryAltTree() return 0 end
"""
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + host), \
            patch.object(gfx, "open", return_value=StringIO(code), create=True):
        p = gfx.PanelPreview("mock.lua", scale=1, auto_dock=False,
                             dock_size=tuple(v * ratio for v in size))
    h, w, fit = p.H, p.H.work, p.H.fit

    def step(x=-1, y=-1, cap=0, ch=0, wheel=0):
        p.rt.globals().gfx.mouse_wheel = wheel
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(.08)
        assert not h.err and not h.quit, (size, h.err)

    def box(text):
        return next(t for t in w.rackText.values() if t[1] == text)

    def center(text):
        b = box(text)
        return fit.point(fit, b[2] + b[4]/2, b[3] + b[5]/2)

    def tap(xy, cap=1):
        step(*xy, cap)
        step(*xy)
        step()

    step()
    if size[1] < 400:
        fit.setFocus(fit, True)
    step()
    step()
    tap(center("ROUTING"))
    state, send = w.pageStates.ROUTING_WIDE, h.tr[1].sends[1]
    level, pan = box("+0.0"), box("C")
    width = 68 if fit.sideTabs else 78
    y = level[3] + level[5]/2

    def point(frac):
        return fit.point(fit, level[2] - 4 - width + frac * width, y)

    # Grabbing a painted thumb must not quantize the original value, even
    # at the inset limits of a narrow rail. The label is also a relative grip.
    for xy in (point(.8), center("+0.0"), center("C")):
        tap(xy)
    send.vol, send.pan = 0, 1
    step()
    tap(point(3/width))
    tap(fit.point(fit, pan[2] - 2 - 3, y))
    assert send.vol == 0 and send.pan == 1 and h.undo == 0 and len(h.writes) == 0
    send.vol, send.pan = 1, 0
    w.rackNext = None
    step()

    # Shift can be pressed or lifted during the gesture, without a step.
    # The same physical displacement must then act ten times as fast.
    x, yy = center("+0.0")
    dx = 5 * ratio
    step(x, yy, 9)
    assert len(h.writes) == 0
    step(x-dx, yy, 9)
    fine = log10(send.vol)
    assert fine < 0
    step(x-dx, yy, 1)
    assert log10(send.vol) == fine
    step(x-2*dx, yy, 1)
    assert isclose(log10(send.vol), 11*fine, abs_tol=1e-8)
    step(x-2*dx, yy, 9, wheel=-120)
    assert isclose(log10(send.vol), 11*fine, abs_tol=1e-8) and state.offsets[2] == 0
    labels = [t[1] for t in w.rackText.values()]
    assert any(s.endswith("FINE") for s in labels)
    assert any(" > " in s and s.endswith(" DB") for s in labels)
    step(x-2*dx, yy)
    assert h.undo == 1
    tap((x, yy), 2)
    assert send.vol == 1 and h.undo == 2
    step(x, yy, 4, wheel=120)
    step(*center("C"), 4, wheel=-120)
    assert isclose(20*log10(send.vol), .1) and send.pan == -.01
    assert h.undo == 4 and state.offsets[2] == 0
    send.vol, send.pan = .001, 0
    step(x, yy, wheel=120)
    assert isclose(20*log10(send.vol), -59.5)
    send.vol = 10**(-.001/20)
    w.rackNext = None
    step()
    assert box("+0.0")

    # Release was the first moved frame and Shift lifted with the mouse.
    old, initial = h.undo, log10(send.vol)
    step(x, yy, 9)
    step(x-dx, yy)
    assert isclose(log10(send.vol)-initial, fine, abs_tol=1e-8) and h.undo == old+1
    # Keep the original coordinate system across the top strip. Cancel
    # without creating a second reset action or a spurious undo entry.
    send.vol = .5
    start = h.undo
    q = point(.56)
    for cancel in ("esc", "right", "both", "outside", "blur"):
        step(*q, 1)
        moved = send.vol
        assert moved != .5 and w.routingDrag
        step(q[0], 2, 1)
        assert send.vol == moved
        if cancel == "esc":
            step(*q, 1, 27)
        elif cancel in ("right", "both"):
            step(*q, 2 if cancel == "right" else 3)
        elif cancel == "outside":
            step(p.win_w + 3, q[1], 1)
        else:
            h.flags = 1
            step(*q, 1)
        h.flags = 7
        step(*q)
        assert not w.routingDrag and send.vol == .5 and h.undo == start, cancel

    # Esc runs before routingTick. Neither path may write into a recording
    # or automation pass, even when the current send has its own mode.
    for guard in ("record", "global", "send"):
        for ch in (0, 27):
            step(*q, 1)
            moved, writes = send.vol, len(h.writes)
            assert moved != .5 and w.routingDrag
            if guard == "record":
                h.ps = 5
            elif guard == "global":
                h.globalAuto = 3
            else:
                send.automode = 4
                h.version += 1
            step(*point(.3), 1, ch)
            assert w.msg == "SEND KEPT / " + ("RECORDING" if guard == "record" else "AUTO WRITE")
            assert not w.routingDrag and send.vol == moved and len(h.writes) == writes
            h.ps, h.globalAuto, send.automode = 0, -1, -1
            step(*q)
            start += 1
            assert send.vol == moved and h.undo == start and len(h.writes) == writes
            send.vol = .5

    if size == (1280, 791):
        # Demonstrate that the upper MIX target works on its own, but a
        # secondary release from the lower mixer cannot activate it.
        p.rt.execute("""
        function reaper.Main_OnCommand(cmd) H.command=cmd end
        function reaper.SetMediaTrackInfo_Value(_,key) H.trackEdit=key;return true end
        """)
        mix = fit.point(fit, 606 + fit.middle, 140)
        tap(mix, 2)
        assert h.command
        h.command = None
        step(*q, 1)
        for key in ("r", "m", " "):
            step(*q, 1, ord(key))
            assert w.routingDrag and not h.command and not h.trackEdit
        step(*mix, 2)
        step()
        assert not h.command and not w.routingDrag and send.vol == .5 and h.undo == start
        # Let the real sample tick perform its normal hidden-page cleanup.
        # The earlier Esc dispatch must have cancelled only the fader.
        step(*q, 1)
        p.rt.execute("""
        local tick=H.work.sampleTick
        H.work.playingFile="already-playing.wav"
        function H.work:sampleTick(...)
          H.sampleBeforeTick=self.playingFile
          self.sampleTick=tick
          return tick(self,...)
        end
        """)
        step(*q, 1, 27)
        assert h.sampleBeforeTick == "already-playing.wav"
        assert not w.routingDrag and send.vol == .5 and h.undo == start
        step(*q)
        step(*q, 1)
        state.open = False
        step(*q, 1)
        assert not w.routingDrag and send.vol == .5 and h.undo == start

    if size == (340, 250) and ratio == 1:
        # No movement means no writes or undo, even on an interrupted drag.
        before = len(h.writes)
        step(x, yy, 1)
        h.globalAuto = 3
        step(x, yy, 1, 27)
        h.globalAuto = -1
        step(x, yy)
        assert len(h.writes) == before and h.undo == start and send.vol == .5
        # An unrelated state increment should not steal a distinct send.
        step(*q, 1)
        h.version += 1
        step(*point(.3), 1)
        assert w.routingDrag and len(h.writes) == before+2
        step(*q, 1, 27)
        step(*q)
        assert send.vol == .5 and h.undo == start and len(h.writes) == before+3
        # Two unhinted sends can have exactly the same visible controls.
        # If the project changes and the rows exchange places, neither a
        # move nor Esc may write to the replacement. Own setter increments
        # alone must still permit continuing a gesture or restoring it.
        twin = h.tr[1].sends[2]
        send.slot, twin.slot = -1, -1
        twin.pan, twin.mute, twin.mode = send.pan, send.mute, send.mode
        for auto, changed, ch in ((-1, False, 27), (-1, True, 0), (-1, True, 27), (1, True, 0), (3, True, 27)):
            step(*q, 1)
            moved, writes = send.vol, len(h.writes)
            twin.vol, twin.automode = moved, auto
            if changed:
                p.rt.execute("local s=H.tr[1].sends; s[2],s[1]=s[1],s[2]; H.version=H.version+1")
            step(*point(.3), 1, ch)
            step(*q)
            assert not w.routingDrag and h.undo == start and twin.vol == moved
            if changed:
                assert w.msg == "SEND CHANGED" and send.vol == moved and len(h.writes) == writes
                p.rt.execute("local s=H.tr[1].sends; s[2],s[1]=s[1],s[2]")
            else:
                assert send.vol == .5 and len(h.writes) == writes+1
            send.vol = .5
        twin.vol, twin.pan, twin.mute, twin.mode, twin.automode = .5, -.5, 1, 3, -1
        # Esc must not restore over a more recent external edit.
        step(*q, 1)
        send.vol = .125
        step(*q, 1, 27)
        step(*q)
        assert send.vol == .125 and w.msg == "SEND CHANGED"
        # An unhinted pair to the same reverb may be reordered while the
        # native mode menu is open. The replacement must never be edited.
        p.rt.execute("""
        local menu=gfx.showmenu
        function gfx.showmenu()
          gfx.showmenu=menu
          local s=H.tr[1].sends
          s[2],s[1]=s[1],s[2];H.version=H.version+1
          return 3
        end
        """)
        send.slot = h.tr[1].sends[2].slot = -1
        tap(center("POST"), 2)
        assert send.mode == 0 and h.tr[1].sends[1].mode == 3 and h.undo == start
        p.rt.execute("local s=H.tr[1].sends; s[2],s[1]=s[1],s[2]")
        step()
        step(*q, 1)
        p.rt.execute("local s=H.tr[1].sends; s[2],s[1]=s[1],s[2]")
        step(*point(.3), 1)
        step(*q)
        assert w.msg == "SEND CHANGED" and h.tr[1].sends[1].vol == .5
        # A setter that claims success without applying the value must not
        # produce a false success notice. A failed rollback stays undoable.
        p.rt.execute("""
        local set=reaper.SetTrackSendInfo_Value
        function reaper.SetTrackSendInfo_Value(...)
          if H.skipWrite then return true end
          return set(...)
        end
        """)
        h.skipWrite = True
        tap(q)
        assert w.msg == "SEND EDIT FAILED" and h.undo == start
        tap(center("MUTE"))
        assert w.msg == "SEND EDIT FAILED" and h.undo == start
        h.skipWrite = False
        step(*q, 1)
        h.skipWrite = True
        step(*q, 1, 27)
        step(*q)
        assert w.msg == "SEND RESTORE FAILED" and h.undo == start+1
    # An inactive audio path cannot be trimmed. Existing MIDI-only sends
    # may explicitly enable volume/pan via bit 1024, in which case they can.
    send = h.tr[1].sends[1]  # The previous test deliberately swapped the two sends.
    if not state.open:
        step()
        tap(center("ROUTING"))
    send.srcchan, send.midi, send.vol = -1, 0, 1
    w.rackNext, h.skipWrite = None, False
    state.offsets[2] = 0
    step()
    step()
    assert box("MIDI / FADERS OFF")
    old = h.undo
    tap(point(.3))
    assert send.vol == 1 and h.undo == old and not w.routingDrag
    send.midi, w.rackNext = 1024, None
    step()
    tap(point(.3))
    assert send.vol < .1 and h.undo == old+1
    print("OK", size, ratio, "x send precision, cancellation, conflicts and readback")


if __name__ == "__main__":
    entry = "last_draw = reaper.time_precise()\nloop()"
    script = build_panel.assemble()
    assert entry in script
    script = script.replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry)
    for size in ((340, 250), (380, 720), (1280, 791)):
        exercise(script, size)
    exercise(script, (340, 250), 2)
