"""Drive the real RACK editor through narrow docks and a moving viewport."""
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from check_rack_focus import HOST, RACK, TREE, build_panel, gfx
from check_rack_gestures import GESTURES


def exercise():
    entry = "last_draw = reaper.time_precise()\nloop()"
    code = build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry)
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + HOST + RACK + TREE + GESTURES), \
            patch.object(gfx, "open", return_value=StringIO(code), create=True):
        p = gfx.PanelPreview(str(Path.cwd()/build_panel.SCRIPT), scale=1, dock_size=(1580, 880), auto_dock=False)
    h, work, fit = p.H, p.H.work, p.H.fit
    rack = work.fxRack

    def step(x=-1, y=-1, cap=0, key=0):
        p.set_state(mx=x, my=y, cap=cap, ch=key)
        p.step(.10)
        assert not h.err, h.err

    def start(width, height):
        if work.activeRack:
            rack.close(work.activeRack)
        p.resize(width, height)
        fit.setFocus(fit, height < 400)
        step()
        h.reset(False)
        h.flags = 7
        s = rack.new(h.tracks[1])
        rack.open(s, "Root")
        rack.focus(s, "Pre")
        step()
        step()
        p.rt.execute("""
            local s=H.work.activeRack
            local b={id="Pre",fx="",key=":wet",name="Wet",lo=0,hi=1,role="Blend"}
            s.pins.Pre={b}
            s.macros[1].targets={b}
        """)
        step()
        return s

    def point(name, dx=None, dy=None, upper=False):
        # A label centre can map onto a clipped row whose text is not drawn.
        # Require both edges before using it as a physical click target.
        labels = work.rackText.values()
        for a in sorted(labels, key=lambda v: v[3]) if upper else labels:
            if a[1] != name:
                continue
            x, y, w, h = (a[i] for i in range(2, 6))
            if all(fit.point(fit, x, iy) != (0, 0) for iy in (y, y+h-1)):
                return fit.point(fit, x+(w//2 if dx is None else dx), y+(h//2 if dy is None else dy))
        raise AssertionError((p.win_w, p.win_h, name, work.activeRack.mode, work.activeRack.viewY))

    def tap(name, upper=False):
        xy = point(name, upper=upper)
        step(*xy)
        step(*xy, 1)
        step(*xy)
        step()

    def scroll(d, x, y):
        p.rt.globals().gfx.mouse_wheel = d*120
        step(x, y)
        step()

    step()
    sizes = ((340, 250), (420, 350), (558, 250), (340, 720), (380, 720), (558, 720), (558, 1050))
    for width, height in sizes:
        s = start(width, height)
        short = height < 400
        assert fit.sideTabs and bool(fit.navPart) == short
        assert point("Pre") and point("Sub") and point("LISTEN") and point("PRESETS")
        back, modes = point("< CHAIN"), [point(k) for k in ("MIX", "MAP", "MACRO")]
        tap("+ FX")
        assert s.pick and not fit.navPart and point("< RACK") == back
        assert point("FAV") and point("+ ADD")
        tap("< RACK")
        assert not s.pick
        tap("MAP")
        assert s.mode == "map" and point("TRACE") and point("Sub")
        assert point("Verb")  # both parallel paths fit at the default zoom
        tap("Sub", upper=True)  # the node, not its matching outline entry
        assert s.sel == "Sub"
        tap("Pre")
        assert s.sel == "Pre"
        tap("MACRO")
        assert s.mode == "macro" and point("RANGE") and point("LINK")
        if short:
            for _ in range(7):
                scroll(-1, 4, height-3)
            assert s.viewY > 0
        assert [point(k) for k in ("MIX", "MAP", "MACRO")] == modes
        assert point("MACRO BANK") and point("PINNED")
        tap("02   Macro 2")
        assert s.macro == 2
        tap("MIX")
        assert s.mode == "mix" and s.viewY == 0 and point("Pre")
        if short:
            for _ in range(7):
                scroll(-1, 4, height-3)
        assert point("LEVEL") and point("Wet") and point("PARAMS")
        before = s.viewY
        tap("PARAMS")
        assert s.pick.params and point("PIN") and not fit.navPart
        tap("< RACK")
        assert not s.pick and s.viewY == before and point("PARAMS")
        assert h.undos == 0
        step(*point("LEVEL", 79, 10), 1)
        assert s.drag and 0 < h.node("Main").wet < 1
        step(*point("LEVEL", 79, 10))
        assert not s.drag and h.undos == 1
        if short:
            # Drag past the first pane without releasing. The lower destination
            # should become visible, and only the final release can edit the tree.
            tap("MIX")
            grip = point("Pre", -40, 12)
            step(*grip, 1)
            assert s.drag.id == "Pre"
            for _ in range(18):
                step(45, height-2, 1)
            assert s.viewY > 0 and h.undos == 1
            dest = point("Wet", 10, 12)
            step(*dest, 1)
            step(*dest)
            step()
            assert h.list("Wet") == "Verb,Pre" and h.undos == 2

    # A few pixels of the next branch can remain at the clipping edge. An
    # invisible name must not be selectable, even if its row reaches the mouse.
    s = start(340, 250)
    wet = next(a for a in work.rackText.values() if a[1] == "Wet")
    pane = fit.parts[len(fit.parts)]
    s.viewY = wet[3]+10-pane[4]-pane[2]
    step()
    xy = fit.point(fit, wet[2]+4, wet[3]+4)
    assert xy != (0, 0)
    step(*xy, 1)
    step(*xy)
    assert s.lid == "Main" and h.undos == 0
    tap("MIX")
    tap("Find...")
    assert point("PRESETS") and point("SAVE")
    assert not any(a[1] in ("X", "<", ">") for a in work.rackText.values())
    step(key=ord("v"))
    step()
    assert s.mode == "map" and s.sel == "Drive" and point(">") and point("1/2")
    tap(">")
    assert s.sel == "Verb" and point("2/2")
    step(key=27)

    # Wheel steps belong to the numbered keys. The decorative ends of
    # this strip still scroll the page to the mixer underneath.
    s = start(340, 250)
    x, y = point("LEVEL 100%")
    step(x, y, 1)
    assert s.drag.axis == "level"
    step(x-12, y, 9)
    assert .95 < h.node("Main").wet < 1
    wet = 100*h.node("Main").wet
    level = ">99%" if wet > 99 else f"{wet:.0f}%"
    assert point("LEVEL " + level) and point(f"100.0% > {wet:.1f}%")
    step(x-12, y, 1, 27)
    step()
    assert not s.drag and h.node("Main").wet == 1 and h.undos == 0
    scroll(-1, 4, 242)
    before = s.viewY
    x, y = point("1")
    scroll(-1, x, y)
    assert s.sel == "Sub" and s.viewY == before
    scroll(-1, 25, y)
    assert s.sel == "Sub" and s.viewY > before

    # Editing the same mapping through a pin must keep the original
    # endpoints (including a reversed sweep), curve and role.
    s = start(340, 250)
    p.rt.execute("""
        local s,R=H.work.activeRack,H.work.fxRack
        local a,b,c=R.binding(s,s.nodes.Pre,0),R.binding(s,s.nodes.Verb,0),R.binding(s,s.nodes.Post,0)
        b.lo,b.hi,b.curve,b.role=.8,.2,"slow","Tail"
        s.macros[1].targets={a,b,c}
        s.pins={Verb={R.binding(s,s.nodes.Verb,0)}}
        H.saved=0
        H.oldAsk=H.work.ask
        function H.work:ask(_,_,value) H.range=value;return value end
    """)
    tap("MACRO")
    assert point("0 > 100 %") and point("80 > 20 %")
    # Dwell on the bottom edge, then cancel without losing the viewport.
    _, y = point("RANGE")
    step(18, y, 1)
    assert s.drag.target.id == "Pre"
    for _ in range(7):
        step(18, 248, 1)
    assert s.scroll.targets == 1
    step(18, 248, 1, 27)
    step()
    assert not s.drag and not s.scroll.targets and h.saved == 0
    assert point("0 > 100 %") and point("80 > 20 %")
    x, y = point("0%")
    step(x, y, 1)
    assert s.drag.macro == 1 and s.viewY == 0
    step(x, y)
    for _ in range(6):
        scroll(-1, 4, 242)
    x, y = point("01   Macro 1", 6, 32)
    step(x, y, 9)
    assert s.drag.macro == 1 and s.viewY > 0
    step(x, y)
    tap("01   Macro 1")
    assert s.viewY == 0 and point("80 > 20 %")
    for _ in range(6):
        scroll(-1, 4, 242)
    tap("EDIT")
    assert h.range == "80 20" and h.saved == 0 and s.viewY == 0
    assert s.macroTarget == 2 and s.sel == "Verb" and point("RANGE")
    tap("ROUTING")
    assert not work.activeRack and work.parkedRack
    tap("FX RACK")
    assert work.activeRack.mode == "macro" and s.macroTarget == 2 and point("80 > 20 %")
    tap("X", upper=True)
    b = s.macros[1].targets[1]
    assert s.macroTarget == 1 and b.id == "Verb" and b.curve == "slow" and b.role == "Tail"
    tap("RANGE")
    assert h.range == "80 20" and h.saved == 1 and b.lo == .8 and b.hi == .2
    tap("X", upper=True)
    assert s.macroTarget == 1 and s.sel == "Post"
    tap("X", upper=True)
    assert s.macroTarget is None and point("Choose a pinned parameter")
    p.rt.execute("H.work.ask=H.oldAsk")

    # Reflow a scrolled editor without closing it. Retain the insert and
    # remove the old clip on the first frame with enough room.
    s = start(340, 250)
    rack.focus(s, "Post")
    step()
    assert point("Post")
    scroll(-1, 4, 242)
    assert s.viewY > 0
    fit.setFocus(fit, False)
    p.resize(380, 720)
    step()
    assert not fit.navPart and s.sel == "Post" and point("Post") and point("PARAMS")
    p.resize(1580, 880)
    step()
    assert not fit.navPart and not s.editorHeight and point("Post")
    # A wide rack notice shares the track row, never the live search box.
    search = next(a[1] for a in work.rackText.values() if a[1].startswith("Find"))
    field = point(search)
    rack.note(s, "Esc to restore")
    step()
    assert point(search) == field and point("Esc to restore")[1] < field[1]
    tap(search)
    assert work.search
    step(key=27)
    work.sampleIndexClose(work)
    print("OK Rack pocket: MIX/MAP/MACRO, picker return, viewport, fader, cross-pane drag and resize")


if __name__ == "__main__":
    exercise()
