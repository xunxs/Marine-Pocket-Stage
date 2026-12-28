"""Interrupt an actual panel solo between frames, including parked and hidden views."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_rack_focus import HOST, RACK, TREE, build_panel, gfx
from check_rack_gestures import GESTURES


def exercise(root):
    script = root / build_panel.SCRIPT
    start = "last_draw = reaper.time_precise()\nloop()"
    script.write_text(build_panel.assemble().replace(
        start, "_G.H.work,_G.H.fit,_G.H.hide=work,fit,closeDeck\n" + start), encoding="utf8")
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + HOST + RACK + TREE + GESTURES):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(380, 720), auto_dock=False)
    h, work, fit = p.H, p.H.work, p.H.fit
    h.root = str(root)
    rack = work.fxRack

    def step(x=-10, y=-10, cap=0):
        p.set_state(mx=x, my=y, cap=cap, ch=0)
        p.step(.09)
        assert not h.err, h.err

    step()
    for trigger in ("record", "global", "track", "takeover", "return", "envelope", "park", "hide"):
        if work.activeRack:
            rack.close(work.activeRack)
        h.reset(False)
        h.override, h.auto, h.ps, h.env, h.observed = -1, 0, 0, None, None
        h.flags, h.params, h.ends = 7, 0, 0
        s = rack.new(h.tracks[1])
        rack.open(s, "Root")
        rack.focus(s, "Pre")
        step()
        step()
        a, b = h.node("Main"), h.node("Wet")
        a.wet, b.wet = 0, .82
        assert rack.monitor(s, "Main", False, 2)
        assert s.monitor and a.wet == .25 and b.wet == 0
        if trigger == "global":
            h.override = 3
        elif trigger == "track":
            h.auto = 2
        else:
            h.ps = 5
        step()
        step()
        assert not s.monitor and rack.pendingSolo and h.params == 2, trigger
        assert not rack.monitor(s, "Main", False, 2)
        if trigger == "park":
            work.parkRack(work)
        elif trigger == "hide":
            h.hide(False)
        else:
            xy = fit.point(fit, 866+fit.extra, 90)
            step(*xy, 1)
            step(*xy)
            assert not h.observed
        if trigger in ("takeover", "return"):
            b.wet = .53
            step()
            if trigger == "return":
                b.wet = 0  # An external controller now owns this value.
        if trigger == "envelope":
            h.env = "Wet"
        step()
        assert h.params == h.ends == 2 and rack.pendingSolo
        h.override, h.auto, h.ps = -1, 0, 0
        step()
        step()
        assert not rack.pendingSolo and a.wet == 0, trigger
        assert b.wet == {"takeover": .53, "return": 0, "envelope": 0}.get(trigger, .82)
        assert h.params == h.ends == (3 if trigger in ("takeover", "return", "envelope") else 4)
        assert h.undos == 0
        if trigger not in ("park", "hide"):
            step(*xy, 1)
            step(*xy)
            assert h.observed.id == 40026 and h.observed.wet == b.wet
    work.sampleIndexClose(work)
    print("OK: SOLO deferred recovery, no writes during recording or automation, ownership, save and hide")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        exercise(Path(tmp))
