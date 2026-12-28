"""Ordinary send parity. Run without REAPER, with the assembled panel and Read Action."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_sidechain import MOCK, build_panel, gfx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
from build_lab import assemble_action

# name, source, destination, global override, recording, expected creation
CASES = [
    ("normal", 0, 0, -1, False, True),
    *[("src"+str(m), m, 0, -1, False, False) for m in (2, 3, 4)],
    *[("dst"+str(m), 0, m, -1, False, False) for m in (2, 3, 4)],
    *[("global"+str(m), 0, 0, m, False, False) for m in (2, 3, 4)],
    ("record", 0, 0, -1, True, False),
    ("read", 3, 4, 1, False, True),
]


def expected(path, rec, allowed):
    if allowed:
        return {"drag": "SEND OK", "plan": "ok", "mcp": "applied"}[path]
    if rec:
        return "RECORDING"
    return "AUTOMATION_WRITE" if path == "mcp" else "AUTOMATION WRITE"


def panel_code():
    entry = "last_draw = reaper.time_precise()\nloop()"
    source = build_panel.assemble()
    assert source.count(entry) == 1
    return source.replace(entry, "B1.work,B1.fit=work,fit\n"+entry)


def exercise(script):
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK + "\nB1=H"):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    h, lua = p.H, p.rt
    w = h.work
    lua.execute("""
    local r=reaper
    function r.MarineRead_Claim() local q=H.request;H.request=nil;return q end
    function r.MarineRead_Reply(s) H.response=s end
    function r.set_action_options(flags) assert(flags==3) end
    function r.Undo_BeginBlock2() end
    r.Undo_EndBlock2=r.Undo_OnStateChangeEx2
    function r.Undo_CanUndo2() return H.undolog[H.undo] end
    function r.PreventUIRefresh() end
    """)
    action = lua.compile(assemble_action())
    op = "s,t_0123456789ab_T1,t_0123456789ab_T2,1,1,0"

    def query(phase):
        h.request, h.response = "0123456789abcdef 0 "+phase+" "+op, None
        action()
        assert h.request is None
        parts = h.response.split("\n", 2)
        if len(parts) == 3:
            return parts[0], json.loads(parts[1])
        return None, json.loads(h.response)

    def fresh(src=0, dst=0, override=-1, rec=False):
        lua.execute("H.project='A';H.fresh();H.work.lock=nil")
        h.tr[1].I_AUTOMODE, h.tr[2].I_AUTOMODE = src, dst
        h.globalAuto, h.ps, h.customDefaults = override, 5 if rec else 0, True
        p.set_state(mx=0, my=0, cap=0, ch=0)
        p.step(.2)
        p.step(.2)
        assert not h.err and w.rackWide and w.proj == "A", h.err
        w.msg = None

    def begin():
        w.beginDrop(w, "SEND", h.tr[1], None, "Kick")
        w.down, w.right, w.cargo.moved, w.dropRow = True, False, True, h.tr[2]
        assert w.singlePage and not w.cargo.sidechain

    def held_frame(target):
        # workspace clears the drawing fields before each held repaint.
        # Only the last completed preview survives into the release frame.
        d = w.cargo
        d.shownTrack, d.shownGap, d.shownGroup, d.shownBlock = None, None, None, None
        w.down, w.dropRow = True, h.tr[target]
        w.dropFrame(w)

    def hover(target=2):
        before = (h.version, h.undo, h.sendAttempts, len(h.log))
        held_frame(target)
        assert w.cargo is not None, (target, w.msg)
        assert (h.version, h.undo, h.sendAttempts, len(h.log)) == before
        if w.cargo.recording:
            assert w.cargo.shownDest is None and w.cargo.shownTrack is None
            return "RECORDING"
        assert lua.eval("H.work.cargo.shownDest==H.work.dropRow")
        assert w.cargo.shownTrack == h.tr[target].id
        return w.cargo.shownBlock or "ok"

    def release():
        w.down = False
        w.dropFrame(w)
        assert w.cargo is None

    def blocked(message):
        assert w.msg == message and w.dropResult and w.dropResult.title == message, (message, w.msg)
        assert w.dropResult.good is not True
        assert h.sendAttempts == h.undo == len(h.log) == len(h.undoStack) == 0

    failures = []
    for name, src, dst, override, rec, allowed in CASES:
        for path in ("drag", "plan", "mcp"):
            fresh(src, dst, override, rec)
            before = h.version
            preview = "-"
            if path == "drag":
                begin()
                preview = hover()
                assert preview == ("ok" if allowed else expected(path, rec, allowed)), name
                release()
                result = w.msg
                if allowed:
                    assert w.dropResult.title == "SENT 01 > 02" and w.dropResult.good
                    assert len(h.log) == 1 and h.log[1].op == "createSend" and h.log[1].idx == 0
                    assert h.undolog[1] == "MARINE - Create send"
                else:
                    blocked(expected(path, rec, allowed))
            elif path == "plan":
                plan = w.newRoutePlan(w, "send", h.tr[1], h.tr[2])
                preview = w.routePlanCheck(w, plan) or "ok"
                assert not h.undo and h.version == before
                result = "ok" if allowed else preview
                response = w.confirmRoutePlan(w, plan)
                if allowed:
                    assert response.index == 0
                else:
                    assert response == (None, preview)
            else:
                proof, data = query("prepare")
                preview = data.get("error") or data["state"]
                assert h.version == before and not h.undo and not data["writes_performed"]
                if proof:
                    _, data = query("commit "+proof)
                result = data.get("error") or data["state"]
            a, b = h.tr[1], h.tr[2]
            count = len(a.sends)
            s = a.sends[1]
            effective = (override, override) if override >= 0 else (src, dst)
            print(name, path, a.id, b.id, effective, "rec", rec, "pre", preview, "result", result,
                  "count", count, "peer/src/dst/vol/pan/mode/midi",
                  (s.dest.id, s.srcchan, s.dstchan, s.vol, s.pan, s.mode, s.midi) if s else "-",
                  "reverse", len(b.sends), "undo", h.undo, h.undolog[h.undo])
            assert not len(b.sends) and not len(h.tr[3].sends) and not len(h.tr[4].sends)
            assert a.I_NCHAN == b.I_NCHAN == 2 and h.undo == h.sendAttempts == count
            if count:
                assert count == 1 and s.dest.id == b.id and s.srcchan == s.dstchan == 0
                if path == "drag":
                    assert (s.vol, s.pan, s.mode, s.midi) == (.7, -.25, 3, 31)
                assert h.undoLast() and not len(h.tr[1].sends)
            else:
                assert h.version == before and len(h.log) == 0
            if result != expected(path, rec, allowed) or count != int(allowed):
                failures.append((name, path, result, count))

    # Intervening changes, including still-valid pointers with a new GUID.
    for change in ("H.tr[1].I_AUTOMODE=3", "H.tr[2].I_AUTOMODE=4", "H.ps=5",
                   "H.project='B'", "H.tr[1].removed=true", "H.tr[2].removed=true", "H.tr[1].id='new'",
                   "H.tr[2].id='new'", "H.tr[2].removed=true;H.work.dropRow=H.tr[3]", "H.project='B';H.work.proj='B'",
                   "H.addSend(1,2)", "H.addSend(2,1)"):
        fresh()
        begin()
        assert hover() == "ok"
        lua.execute(change)
        before = (h.version, len(h.tr[1].sends), len(h.tr[2].sends))
        release()
        assert h.sendAttempts == len(h.log) == 0, change
        print("during drag", change, w.msg, "undo", h.undo)
        if (h.undo or w.msg == "SEND OK" or
                before != (h.version, len(h.tr[1].sends), len(h.tr[2].sends))):
            failures.append(change)
        w.proj = "A"
    # The number still acts as a quick selection on click, even during automation.
    fresh(dst=3)
    w.beginDrop(w, "SEND", h.tr[2], None, "Bass")
    w.down, w.right = False, False
    w.dropFrame(w)
    assert h.sel.id == "T2" and not h.undo and not len(h.log) and not h.sendAttempts

    # A quick flick has no advertised destination. A change on the release
    # frame is also unsafe, but a new held frame deliberately retargets.
    fresh()
    begin()
    release()
    blocked("DROP CANCELLED")
    for target, same_guid in ((None, False), (3, False), (3, True)):
        fresh()
        begin()
        assert hover() == "ok"
        if same_guid:
            h.tr[target].id = h.tr[2].id  # a new pointer cannot inherit the held preview
        w.dropRow = h.tr[target] if target else None
        release()
        blocked("TARGET CHANGED" if target else "DROP CANCELLED")
    fresh()
    begin()
    assert hover() == "ok"
    assert hover(2) == "ok"  # a repaint on the same track must keep the drag alive
    assert hover(3) == "ok"
    release()
    assert w.msg == "SEND OK" and w.dropResult.title == "SENT 01 > 03" and w.dropResult.good
    assert h.sendAttempts == h.undo == len(h.tr[1].sends) == len(h.log) == 1
    assert h.tr[1].sends[1].dest.id == "T3" and h.undoLast() and not len(h.tr[1].sends)

    # Losing the last previewed track cancels the gesture even when another
    # row moves under the pointer while the button is still down.
    fresh()
    begin()
    assert hover() == "ok"
    h.tr[2].removed = True
    held_frame(3)
    assert w.cargo is None and w.msg == "TRACK CHANGED"
    release()
    assert h.sendAttempts == len(h.log) == h.undo == 0
    fresh(dst=3)
    begin()
    assert hover() == "AUTOMATION WRITE"
    h.tr[2].I_AUTOMODE = 0
    release()
    blocked("AUTOMATION WRITE")

    # A missing GUID is unsafe even when it is stable from press to release.
    for track in (1, 2):
        fresh()
        h.tr[track].id = ""
        begin()
        assert hover() == "ok"
        release()
        blocked("TRACK CHANGED")

    # Only inject after the normal preview and release checks have passed.
    # Prove the hook ran once, and distinguish its own edits from panel writes.
    interruptions = (
        ("H.tr[1].removed=true", "DROP CANCELLED"),
        ("H.tr[2].removed=true", "DROP CANCELLED"),
        ("H.tr[1].id='new'", "TRACK CHANGED"),
        ("H.tr[2].id='new'", "TRACK CHANGED"),
        ("H.tr[1].id=''", "TRACK CHANGED"),
        ("H.tr[2].id=''", "TRACK CHANGED"),
        ("H.project='B';H.work.proj='B'", "PROJECT CHANGED"),
        ("H.tr[1].I_AUTOMODE=3", "AUTOMATION WRITE"),
        ("H.tr[2].I_AUTOMODE=4", "AUTOMATION WRITE"),
        ("H.globalAuto=2", "AUTOMATION WRITE"),
        ("H.ps=5", "RECORDING"),
        ("H.addSend(1,2)", "SEND EXISTS"),
        ("H.addSend(2,1)", "FEEDBACK BLOCKED"),
        ("H.work.compare={token=7}", "CHECK AUDIO SOURCE"),
    )
    for change, reason in interruptions:
        fresh()
        begin()
        assert hover() == "ok"
        lua.execute("""
            H.cancelCalls,H.restoreCalls=0,0
            H.cancel,H.compareAPI=H.work.cancelMix,reaper.MarineDeck_Compare
            function reaper.MarineDeck_Compare(file,token,op)
              assert(file=="" and token==7 and op==0)
              H.restoreCalls=H.restoreCalls+1
              return -1
            end
            function H.work:cancelMix()
              H.cancelCalls=H.cancelCalls+1
              assert(H.sendAttempts==0 and H.undo==0 and #H.log==0)
              """ + change + """
              H.cancelVersion,H.aCount,H.bCount=H.version,#H.tr[1].sends,#H.tr[2].sends
              return H.cancel(self)
            end
        """)
        try:
            release()
        finally:
            lua.execute("H.work.cancelMix=H.cancel;reaper.MarineDeck_Compare=H.compareAPI")
        print("during cancelMix", change, w.msg, "calls", h.cancelCalls, "restores", h.restoreCalls,
              "creates", h.sendAttempts, "undo", h.undo)
        assert h.cancelCalls == 1 and h.restoreCalls == int(reason == "CHECK AUDIO SOURCE"), change
        assert (h.version, len(h.tr[1].sends), len(h.tr[2].sends)) == (h.cancelVersion, h.aCount, h.bCount), change
        blocked(reason)
        w.proj = "A"

    # A false index with an actual new route needs one undo. A plausible
    # index that points to the existing neighbor is just as ambiguous.
    for fault in ("fail", "noop", "badIndex", "neighborIndex"):
        fresh()
        lua.execute("H.addSend(1,3,{vol=.23})")
        h.fail.createSend = fault
        before = h.version
        begin()
        assert hover() == "ok"
        release()
        changed = fault in ("badIndex", "neighborIndex")
        message = "CHECK SEND / UNDO" if changed else "SEND FAILED"
        assert w.msg == w.dropResult.title == message and w.dropResult.good is not True
        assert h.sendAttempts == 1 and h.undo == len(h.undoStack) == int(changed)
        assert len(h.tr[1].sends) == 1 + int(changed)
        assert h.tr[1].sends[1].dest.id == "T3" and h.tr[1].sends[1].vol == .23
        if changed:
            assert h.undolog[1] == "MARINE - Incomplete send"
            assert len(h.log) == 1 and h.log[1].op == "createSend" and h.log[1].idx == 1
            s = h.tr[1].sends[2]
            assert (s.dest.id, s.vol, s.pan, s.mode, s.midi) == ("T2", .7, -.25, 3, 31)
            assert h.undoLast() and len(h.tr[1].sends) == 1
            assert h.tr[1].sends[1].dest.id == "T3" and h.tr[1].sends[1].vol == .23
        else:
            assert h.version == before and not h.undoLast()
        print("create", fault, message, "attempts", h.sendAttempts, "undo", h.undo, "neighbor", .23)
    print("Click selection, held retarget, interlocks and failed-send recovery OK")
    fresh()
    proof, data = query("prepare")
    assert proof and data["state"] == "previewed"
    h.tr[2].I_AUTOMODE = 4
    _, data = query("commit "+proof)
    print("changed after prepare", data.get("error"))
    assert data["error"] == "AUTOMATION_WRITE" and not h.undo and not len(h.log)
    assert not failures, failures
    print("OK 12x3 + intervening changes")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / build_panel.SCRIPT
        script.write_text(panel_code(), encoding="utf8")
        exercise(script)
