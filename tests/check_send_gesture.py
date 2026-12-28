"""Exercise ROUTING's original hit, tick and cancel paths against a controlled send."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_routing import MOCK, build_panel, gfx


def run(script):
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    p.set_state(mx=0, my=0, cap=0, ch=0)
    p.step(.1)
    p.step(.1)
    assert not p.H.err, p.H.err
    work, hit, fit = p.H.work, p.H.hit, p.H.fit
    mouse = p.rt.globals().gfx
    start_x, start_y = fit.point(fit, 710, 345)

    def case(kind, change, event):
        # Independent tracks for each scenario. No reset within a gesture.
        p.rt.execute(MOCK + """
local native=r.SetTrackSendInfo_Value
function r.SetTrackSendInfo_Value(t,cat,i,k,v)
  H.calls=(H.calls or 0)+1
  H.request=v
  if H.effect=="deny" then return false end
  if H.effect=="ignore" then return true end
  if H.effect=="round" then v=math.floor(v*16+.5)/16 end
  local ok=native(t,cat,i,k,v)
  if H.effect=="replacedAfter" then H.envelopes(t.sends[i+1]) end
  return ok and H.effect~="failedAfter"
end
function r.Undo_CanUndo2() return H.undolog[H.undo] end
H.calls=0
""")
        h = p.rt.globals().H
        src, dest, other = (h.tr[i] for i in (1, 2, 3))
        a, b, c = (src.sends[i] for i in (1, 2, 3))
        work.proj, work.msg, work.routingDrag = h.project, None, None
        other.name = dest.name
        a.vol, a.pan, a.slot = .5, -.25, -1
        b.dstchan, b.slot = 2, -1
        opposite = "pan" if kind == "vol" else "vol"
        key = "VOL" if kind == "vol" else "PAN"
        label = "MARINE - Send " + ("volume" if kind == "vol" else "pan")
        original = a[kind]
        if change in ("twins", "ambiguous", "weak"):
            b.mode, b.dstchan = a.mode, a.dstchan
        if change == "ambiguous":
            b[key].guid = a[key].guid
        elif change == "weak":
            b[key] = None
        elif change == "missing":
            a[key] = None
        elif change == "blank":
            a[key].guid = ""
        elif change == "invalid":
            a[key].guid = "unavailable"
        elif change == "zero":
            a[key].guid = "{00000000-0000-0000-0000-000000000000}"
        elif change == "track":
            dest.id = None
        elif change == "unsupported":
            p.rt.globals().reaper.GetSetEnvelopeInfo_String = None
        elif change == "quantize":
            h.effect = "round"
        elif change == "read":
            src.I_AUTOMODE, dest.I_AUTOMODE, a.automode, h.globalAuto = 2, 3, 4, 1
        elif change == "preflight":
            dest.I_AUTOMODE = 3
        elif change == "unchanged":
            h.effect = "ignore"

        if event == "wheel":
            # One undo per notch, using the actual readback for the banner.
            # Both directions deliberately land off the requested value.
            mouse.mouse_cap = 0
            work.pageState(work, "ROUTING_WIDE").open = True
            a.vol, a.pan = .75, -.25
            neighbor = a[opposite]
            arg = p.rt.table(tr=src, idx=0, dest=dest)
            if change == "replace":
                h.effect = "replacedAfter"
            elif change == "deny":
                h.effect = "deny"
            for n, direction in enumerate((1, -1), 1):
                before = a[kind]
                arg.dir = direction
                hit(work, "ROUTING_WIDE", "wheel" + kind.title(), arg)
                actual = a[kind]
                assert h.calls == n and not work.routingDrag and not h.prefs["sendUndo:A"]
                assert a[opposite] == neighbor and (b.vol, b.pan, c.vol, c.pan) == (.5, -.5, .25, .25)
                if change == "quantize":
                    assert actual == math.floor(h.request * 16 + .5) / 16 != h.request
                    assert (actual - before) * direction > 0
                    text = (f"SEND VOL {20*math.log10(actual):+.1f}" if kind == "vol"
                            else f"SEND PAN L{math.floor(-100*actual+.5)}")
                    print(kind, "wheel", direction, "requested", h.request, "actual", actual,
                          "reply", work.msg, "undo", h.undo)
                    assert work.msg == text and h.undo == n and h.undolog[n] == label
                else:
                    assert actual == (h.request if change == "replace" else before)
                    assert h.undo == 0 and work.msg and not work.msg.startswith(("SEND VOL ", "SEND PAN "))
            return

        def pointer(pos, down=True):
            mouse.mouse_cap = 1 if down else 0
            mouse.mouse_x, mouse.mouse_y = start_x, start_y
            fit.mouse(fit)
            region = fit.parts[fit.hover]
            mouse.mouse_x += (pos - 62) * region[7] / region[3]
            work.x, work.down = pos, down

        def tick(pos, down=True):
            pointer(pos, down)
            work.routingTick(work, work.target(work))

        work.pageState(work, "ROUTING_WIDE").open = True
        pointer(62)
        arg = p.rt.table(tr=src, idx=0, dest=dest, which=kind, barX=0, barW=100)
        hit(work, "ROUTING_WIDE", "start", arg)
        if event == "start":
            assert work.routingDrag is None and work.msg
            assert h.calls == h.undo == 0 and a[kind] == original
            return
        if change == "unchanged":
            assert h.calls == 1 and work.routingDrag is None and work.msg == "SEND EDIT FAILED"
            tick(71)
            tick(71, False)
            assert h.calls == 1 and a[kind] == original and h.undo == 0
            return
        tick(71)
        assert h.calls == 2 and h.undo == 0
        actual = a[kind]
        assert actual != original
        tick(71)
        assert h.calls == 2  # A rounded readback must not cause repeated writes.
        if change == "quantize":
            assert actual == round(h.request * 16) / 16 != h.request
        elif change == "external":
            a[kind] = .3125
        elif change == "other":
            a[opposite] = .3125
        elif change == "replace":
            h.envelopes(a)
        elif change == "reused":
            a[key].guid = c[key].guid
        elif change == "copied":
            a[key] = p.rt.table(guid=a[key].guid)
        elif change == "lost":
            a[key].removed = True
        elif change == "mapped":
            a.mode = 3
        elif change == "duplicate":
            b.mode, b.dstchan, b[key].guid = a.mode, a.dstchan, a[key].guid
        elif change == "project":
            h.project = "another"
        elif change in ("deny", "ignore", "failedAfter"):
            h.effect = change
        elif change == "marked":
            p.rt.execute('reaper.Undo_OnStateChangeEx2(0,"Other edit"); H.version=H.version+1')
        elif change in ("batch", "newOwner", "newSend", "otherProject"):
            if change == "newOwner":
                a[kind] = .3125
            elif change == "newSend":
                h.envelopes(a)
            elif change == "otherProject":
                h.project = "B"
            # Exactly the call used by the live Action before its undo block.
            work.writeModel.finishStripUndo("A")
            assert h.undo == int(change == "batch")
            if change == "batch":
                assert h.undolog[1] == label
                p.rt.execute('reaper.Undo_OnStateChangeEx2(0,"MCP edit"); H.version=H.version+1')
            work.writeModel.finishStripUndo("A")
        if event == "tiny":
            a[kind] = math.nextafter(actual, math.inf)
            assert a[kind] != actual
        protection = change in ("record", "source", "dest", "send", "global", "marked")
        if change == "record":
            h.ps = 5
        elif change in ("source", "marked"):
            src.I_AUTOMODE = 3
        elif change == "dest":
            dest.I_AUTOMODE = 4
        elif change == "send":
            a.automode = 2
        elif change == "global":
            h.globalAuto = 3
        if protection and event == "handover":
            a[kind] = .3125
        before, neighbor = a[kind], a[opposite]
        if event == "close":
            hit(work, "ROUTING_WIDE", "close")
        elif event in ("cancel", "tiny", "handover"):
            work.routingCancel(work)
        else:
            tick(44, event == "move")
        calls = h.calls
        if event != "move" or change not in ("other", "twins", "read", "quantize"):
            assert work.routingDrag is None
        tick(44, False)
        assert h.calls == calls and work.routingDrag is None
        assert a[opposite] == neighbor and (b.vol, b.pan, c.vol, c.pan) == (.5, -.5, .25, .25)
        if change == "batch":
            assert calls == 2 and a[kind] == actual and h.undo == 2 and h.undolog[2] == "MCP edit"
        elif before != actual or change in ("replace", "reused", "copied", "lost", "mapped", "duplicate", "project",
                                            "newSend", "otherProject"):
            assert calls == 2 and a[kind] == before and h.undo == 0 and work.msg
        elif protection:
            assert calls == 2 and a[kind] == actual and h.undo == 1
            assert h.undolog[1] == ("Other edit" if change == "marked" else label)
            assert work.msg == ("SEND KEPT / RECORDING" if change == "record" else "SEND KEPT / AUTO WRITE")
            # A controller can take over after interruption and before re-enabling.
            a[kind] = .125
            h.ps, h.globalAuto, src.I_AUTOMODE, dest.I_AUTOMODE, a.automode = 0, -1, 0, 0, -1
            tick(62)
            tick(62, False)
            assert a[kind] == .125 and h.calls == calls and h.undo == 1
        elif change in ("deny", "ignore", "failedAfter"):
            assert work.msg == ("SEND EDIT FAILED" if event == "move" else "SEND RESTORE FAILED") and calls == 3
            assert a[kind] == (h.request if change == "failedAfter" else actual)
        elif event in ("cancel", "close"):
            assert calls == 3 and a[kind] == original and h.undo == 0
            assert work.msg == "SEND EDIT CANCELLED"
        else:
            assert calls == (3 if event == "move" else 2)
            assert h.undo == 1 and h.undolog[1] == label
            if event == "move":
                assert a[kind] != actual
            if change == "quantize" and event == "release":
                assert work.msg == ("SEND VOL -5.0" if kind == "vol" else "SEND PAN R44")

    scenarios = [
        *((name, "wheel") for name in ("quantize", "unchanged", "deny", "replace")),
        *((name, "start") for name in ("ambiguous", "weak", "missing", "blank", "invalid", "zero",
                                       "track", "unsupported", "preflight")),
        *((name, event) for name in ("external", "other", "quantize", "twins", "read")
          for event in ("move", "release", "cancel", "close")),
        *((name, "cancel") for name in ("replace", "reused", "copied", "lost", "mapped", "duplicate", "project",
                                       "deny", "ignore", "unchanged")),
        ("quantize", "tiny"), ("failedAfter", "move"), ("marked", "release"),
        *((name, event) for name in ("batch", "newOwner", "newSend", "otherProject")
          for event in ("move", "release", "cancel")),
        *((name, event) for name in ("source", "dest", "global", "send", "record")
          for event in ("move", "release", "cancel", "handover")),
    ]
    failures = []
    for kind in ("vol", "pan"):
        for name, event in scenarios:
            try:
                case(kind, name, event)
            except AssertionError as e:
                failures.append((kind, name, event, e.__traceback__.tb_next.tb_lineno))
        print(kind, len(scenarios), "cases", sum(item[0] == kind for item in failures), "failed")
    assert not failures, failures


if __name__ == "__main__":
    marker = 'ui.register{id="ROUTING_WIDE",'
    source = build_panel.assemble()
    assert source.count(marker) == 1
    with TemporaryDirectory() as tmp:
        entry = Path(tmp) / build_panel.SCRIPT
        entry.write_text(source.replace(marker, "_G.H.hit,_G.H.work,_G.H.fit=ui.hit,work,fit\n" + marker), "utf8")
        run(entry)
