"""Drive the assembled deck through its frame loop, including Esc before sync."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_routing import MOCK, build_panel, gfx

# Native setters need not advance the project counter. An explicit undo point does.
HOST = r"""
local t=H.tr[1]
t.D_VOL,t.D_PAN,t.sends[1].vol=1,0,.5
H.projects={A=H.tr,B={}}
H.frames={}
H.stripWrites=0
local send=r.SetTrackSendInfo_Value
function r.SetTrackSendInfo_Value(...)
  assert(H.project=="A")
  local rev=H.version
  local ok=send(...)
  H.version=rev
  return ok
end
function r.SetMediaTrackInfo_Value(track,key,value)
  assert(H.project=="A" and track==t)
  H.stripWrites=H.stripWrites+1
  track[key]=value
  return true
end
function r.EnumProjects(i)
  if i==-1 then return H.project end
  if i==0 then return "B" end
  if i==1 and H.open then return "A" end
end
local valid=r.ValidatePtr2
function r.ValidatePtr2(p,obj,kind)
  if kind=="ReaProject*" then return obj=="B" or obj=="A" and not H.invalid end
  return valid(p,obj,kind)
end
local function project(p)
  if p==0 then p=H.project end
  assert(p=="B" or not H.invalid and H.open, "read closed project")
  return H.projects[p]
end
function r.CountTracks(p) return #project(p) end
function r.GetTrack(p,i) return project(p)[i+1] end
function r.GetProjectStateChangeCount(p)
  return project(p)==H.projects.A and H.version or 0
end
-- Multiple distinct, even identically named entries can share a timestamp.
H.undolog[0]="manual"
function r.Undo_GetCurEntry(p) project(p);return H.cursor or H.undo+1 end
function r.Undo_GetNumEntries(p) project(p);return H.entries or H.undo+2 end
function r.Undo_GetEntryTime(p,i) project(p);return H.stamp or 12345 end
function r.Undo_IsEntryAltTree(p,i) project(p);return H.alternate or 0 end
local undo=r.Undo_OnStateChangeEx2
function r.Undo_OnStateChangeEx2(p,...)
  assert(project(p)==H.projects.A, "wrong project")
  undo(p,...)
  H.version=H.version+1
  local a=t.sends[1]
  H.frames[H.undo]={a.vol,a.pan,t.D_VOL,t.D_PAN}
end
H.open=true
"""


def exercise(path, kind, case, target="vol"):
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK + HOST):
        p = gfx.PanelPreview(str(path), scale=1, dock_size=(1280, 791), auto_dock=False)
    h = p.H
    w, fit = h.work, h.fit
    t = h.tr[1]
    a = t.sends[1]
    before = (a.vol, a.pan)
    label = "MARINE - Send " + ("volume" if kind == "vol" else "pan")
    host = p.rt.globals().reaper
    if case.startswith("legacy"):
        host.Undo_GetCurEntry = None

    def step(x=0, y=0, cap=0, wheel=0, ch=0, dt=.08):
        mx, my = fit.point(fit, x, y)
        p.set_state(mx=mx, my=my, cap=cap, ch=ch)
        p.rt.globals().gfx.mouse_wheel = wheel
        p.step(dt)
        assert not h.err and p.rt.globals().gfx.mouse_wheel == 0, h.err

    step()
    step()
    step(fit.rectW - 40, 273, 1)
    step(fit.rectW - 40, 273)
    assert w.pageState(w, "ROUTING_WIDE").open
    step(714 if kind == "vol" else 625, 345, 1)
    assert w.routingDrag and len(h.writes) == 1 and (a.vol, a.pan) != before

    if case.startswith(("history", "legacy")):
        applied = (a.vol, a.pan)
        if case in ("historySame", "historyAfter"):
            host.Undo_OnStateChangeEx2("A", "manual", 1, -1)
            if case == "historyAfter":
                h.tr[3].D_VOL = .8125
        elif case == "historyTime":
            h.stamp = 12346
        elif case == "historyBranch":
            h.alternate = 1
        elif case == "historyUndo":
            h.cursor = 0
        elif case == "historyRedo":
            h.entries = 3
        elif case != "legacy":
            # Additional track selection changes the revision only. The first
            # selected track and the current undo entry remain unchanged.
            h.version += 2 if case == "historyRound" else 1
        step(dt=.55)
        assert not w.routingDrag and (a.vol, a.pan) == applied and len(h.writes) == 1
        assert not h.prefs["sendUndo:A"] and h.stripWrites == 0
        if case in ("historySelect", "historyRound", "legacy"):
            assert h.undo == 1 and h.undolog[1] == label
        elif case in ("historySame", "historyAfter"):
            assert h.undo == 1 and h.undolog[1] == "manual"
            if case == "historyAfter":
                assert h.tr[3].D_VOL == .8125
        else:
            assert h.undo == 0
        return

    if case.startswith("tab"):
        step(700 if kind == "vol" else 615, 345, 1)
        assert len(h.writes) == 2
        if case == "tabTaken":
            a[kind] = .3125
        elif case == "tabReplaced":
            h.envelopes(a)
        elif case == "tabMarked":
            p.rt.globals().reaper.Undo_OnStateChangeEx2("A", "manual", 1, -1)
        applied = (a.vol, a.pan)
        h.invalid, h.open = case == "tabInvalid", case != "tabClosed"
        h.project, h.tr, h.sel = "B", h.projects.B, None
        step(0, 0, 1, ch=27 if case == "tabEsc" else 0)
        step(dt=.55)
        assert not w.routingDrag and (a.vol, a.pan) == applied and len(h.writes) == 2
        assert not h.prefs["sendUndo:A"]
        if case in ("tab", "tabEsc"):
            assert h.undo == 1 and h.undolog[1] == label
            assert tuple(h.frames[1][i] for i in (1, 2)) == applied
        elif case == "tabMarked":
            assert h.undo == 1 and h.undolog[1] == "manual"
        else:
            assert h.undo == 0
        return

    if case == "resize":
        p.resize(720, 500)
        step(0, 0, 1)
        # Geometry changed. The deck rolls back immediately and consumes
        # the remaining held frames until release, including their wheel.
        assert not w.rackWide and not w.routingDrag and w.mixCapture
        assert (a.vol, a.pan) == before and h.undo == 0 and h.stripWrites == 0
    x, y = (693 if target == "vol" else 845), 231
    if case == "taken":
        a[kind] = .3125
    step(x, y, 0 if case == "up" else 1, 120, 27 if case == "escWheel" else 0)
    if case in ("held", "resize"):
        step(x, y, 1)
        assert bool(w.routingDrag) == (case == "held")
        assert not w.mixDrag and not w.mixWheel and not h.prefs["stripUndo:A"]
        step(x, y, 1, ch=27)
    applied = (a.vol, a.pan)
    step(x, y)
    step(x, y, dt=.55)
    assert not w.routingDrag and not w.mixDrag and not w.mixWheel and h.stripWrites == 0
    assert not h.prefs["stripUndo:A"] and not h.prefs["sendUndo:A"]
    assert (t.D_VOL, t.D_PAN) == (1, 0) and (a.vol, a.pan) == applied
    if case in ("held", "resize", "escWheel"):
        assert applied == before and h.undo == 0 and w.msg == "SEND EDIT CANCELLED"
    elif case == "taken":
        assert a[kind] == .3125 and len(h.writes) == 1 and h.undo == 0 and w.msg == "SEND CHANGED"
    else:
        assert applied != before and h.undo == 1 and h.undolog[1] == label
        assert tuple(h.frames[1][i] for i in range(1, 5)) == (*applied, 1, 0)
    # A new wheel after release is a separate, legal gesture.
    n, count = h.undo, len(h.writes)
    step(x, y, 0, 120)
    step(x, y, dt=.55)
    expected = (10 ** (.5 / 20), 0) if target == "vol" else (1, .05)
    assert (a.vol, a.pan) == applied and len(h.writes) == count
    assert (t.D_VOL, t.D_PAN) == expected and h.stripWrites == 1 and h.undo == n + 1
    assert h.undolog[h.undo] == "MARINE - Track " + ("volume" if target == "vol" else "pan")


if __name__ == "__main__":
    entry = "last_draw = reaper.time_precise()\nloop()"
    source = build_panel.assemble()
    assert source.count(entry) == 1
    errors = []
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / build_panel.SCRIPT
        script.write_text(source.replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry), "utf8")
        for kind in ("vol", "pan"):
            cases = [(case, target) for case in ("held", "resize", "release", "up", "escWheel", "taken")
                     for target in ("vol", "pan")]
            cases.extend((case, None) for case in ("tab", "tabEsc", "tabInvalid", "tabClosed",
                                                    "tabTaken", "tabReplaced", "tabMarked"))
            cases.extend((case, None) for case in ("historySelect", "historyRound", "historySame",
                                                    "historyAfter", "historyTime", "historyBranch",
                                                    "historyUndo", "historyRedo", "legacy", "legacyChanged"))
            for case, target in cases:
                try:
                    exercise(script, kind, case, target)
                except AssertionError as exc:
                    errors.append((kind, case, target, exc.__traceback__.tb_next.tb_lineno, str(exc)))
            print(kind, len(cases), "cases", sum(e[0] == kind for e in errors), "failed")
    assert not errors, errors
