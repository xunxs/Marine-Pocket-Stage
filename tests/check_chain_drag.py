"""Use the actual CHAIN, library and rack hit areas, including native undo."""
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from check_rack_focus import HOST, RACK, TREE, build_panel, gfx


GESTURES = r"""
function H.prepend()
  table.insert(H.tree.kids,1,fx("A"))
  table.insert(H.tree.kids,2,fx("B"))
  refresh()
end
function gfx.showmenu(names)
  H.menu=names
  if H.changed then refresh() end
  return H.choice
end
local add=r.TrackFX_AddByName
function r.TrackFX_AddByName(tr,name,rec,mode)
  if name=="Container" then return add(tr,name,rec,mode) end
  assert(not rec and mode<=-1000)
  local dest=slots[-1000-mode]
  table.insert(dest[1],dest[2],fx("Library"))
  refresh()
  return H.node("Library").idx
end
"""


def exercise():
    entry = "last_draw = reaper.time_precise()\nloop()"
    code = build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry)
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + HOST + RACK + TREE + GESTURES), \
            patch.object(gfx, "open", return_value=StringIO(code), create=True):
        p = gfx.PanelPreview(str(Path.cwd()/build_panel.SCRIPT), scale=1, dock_size=(380, 720), auto_dock=False)
    h, w, fit = p.H, p.H.work, p.H.fit

    def step(pt=None, cap=0, ch=0):
        x, y = fit.point(fit, *pt) if pt else (-10, -10)
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(.1)
        assert not h.err, h.err

    def point(text, role=None):
        for a in w.rackText.values():
            if a[1] == text and (role is None or a[10] == role):
                return a[2]+a[4]/2, a[3]+a[5]/2
        raise AssertionError((text, [a[1] for a in w.rackText.values()]))

    def slot(i):
        return point(f"{i:02d}", "range")

    def grip(i):
        return 20, slot(i)[1]

    def tap(text):
        pt = point(text)
        step(pt, 1)
        step(pt)
        step()

    def hover(src, dst):
        step(src, 1)
        assert w.cargo, src
        step(dst, 1)
        step(dst, 1)
        assert w.cargo and w.cargo.moved, dst

    def release(dst):
        step(dst)
        step()
        assert not w.cargo and not h.pending

    def drag(src, dst):
        hover(src, dst)
        release(dst)

    def reset(serial=True, extra=False):
        if w.activeRack:
            w.fxRack.close(w.activeRack)
        h.reset(serial)
        if extra:
            h.prepend()
        h.changed, h.ps, h.flags = False, 0, 7
        w.rackNext, w.msg, w.offsets[2] = None, None, 0
        step()
        step()

    def undo():
        assert h.edits == h.undos == 1 and not h.pending
        p.rt.execute("reaper.Undo_DoUndo2(0)")
        step()
        step()

    step()
    step()
    tap("FX RACK")
    state = w.pageStates.CHAIN
    for size in ((340, 250), (558, 250), (380, 720)):
        fit.setFocus(fit, size[1] < 400)
        p.resize(*size)
        reset()
        # Front insert, tail append, native undo and the narrow zone above
        # a group name. A changed release cannot silently become a reorder.
        dst = point("Root")
        hover(grip(1), dst)
        assert w.cargo.groupAt.id == "Root" and not w.cargo.fxAt
        assert w.cargo.groupAt.action == "MOVE  /  FIRST"
        release(dst)
        assert h.list() == "Root,Last" and h.list("Main") == "First,Pre,Sub,Post", w.msg
        assert state.flash["Root"] and w.dropResult.title == "MOVED INTO RACK"
        undo()
        assert h.list() == "First,Root,Last" and h.list("Main") == "Pre,Sub,Post"
        reset()
        dst = point("Root")
        hover(grip(3), dst)
        release((20, dst[1]))
        assert h.undos == 0 and h.list() == "First,Root,Last"
        drag(grip(3), dst)
        assert h.list("Main") == "Pre,Sub,Post,Last", w.msg
        undo()
        reset()
        hover(grip(1), dst)
        step(dst, 1, 27)
        release(dst)
        assert h.undos == 0
        hover(grip(3), dst)
        h.version += 1
        release(dst)
        assert h.undos == 0
        hover(grip(3), dst)
        h.ps = 4
        release(dst)
        assert h.undos == 0

    reset(False)
    drag(grip(1), point("Root"))
    assert "Wet" in h.menu and "Main" in h.menu and not h.edits
    h.choice, h.changed = 2, True
    drag(grip(1), point("Root"))
    assert not h.edits
    h.changed = False
    drag(grip(1), point("Root"))
    assert h.list("Wet") == "First,Verb" and h.list("Main") == "Pre,Sub,Post"
    undo()
    reset()
    h.pin("First", 0, 0, 4)
    hover(grip(1), point("Root"))
    assert w.cargo.shownBlock == w.cargo.groupAt.reason == "CHECK FX PINS"
    release(point("Root"))
    assert not h.edits and w.msg == "CHECK FX PINS"
    reset()
    h.node("Last").parallel = 1
    drag(grip(1), point("Root"))
    assert not h.edits and w.msg == "PARALLEL BOUNDARY"
    reset()
    h.redirect = "First"
    drag(grip(1), point("Root"))
    assert h.rollbacks == 1 and h.list() == "First,Root,Last"

    reset(extra=True)
    hover(slot(1), slot(2))
    assert len(state.selected) == 2
    step(slot(2), 1, 27)
    release(slot(2))
    assert not len(state.selected) and not h.edits
    drag(slot(2), slot(1))
    assert list(state.selected.values()) == ["A", "B"] and not h.edits
    drag(grip(2), point("Root"))
    assert h.list("Main") == "A,B,Pre,Sub,Post" and not len(state.selected), w.msg
    undo()
    initial = "A,B,First,Root,Last"
    assert h.list() == initial
    reset(extra=True)
    drag(slot(1), slot(2))
    end = (20, slot(3)[1]+7)
    hover(grip(1), end)
    assert any(a[1] == "MOVE 01-02 > 02-03" for a in w.rackText.values())
    release(end)
    assert h.list() == "First,A,B,Root,Last", (w.msg, h.list())
    assert w.dropResult.title == "MOVED TO 02-03"
    assert set(state.flash) == {"A", "B"} and not len(state.selected)
    undo()
    reset(extra=True)
    drag(slot(2), slot(3))
    drag(grip(3), (20, slot(1)[1]-7))
    assert h.list() == "B,First,A,Root,Last"
    undo()
    reset(extra=True)
    drag(slot(1), slot(2))
    drag(grip(2), (20, slot(1)[1]+6))
    assert not h.edits and h.list() == initial
    assert w.dropResult.title == "NO CHANGE"
    drag(grip(1), point("GROUP 2"))
    assert w.activeRack and len(w.activeRack.nodes[w.activeRack.lid].kids) == 2
    w.fxRack.close(w.activeRack)
    undo()
    assert h.list() == initial

    # A single sweep can finish on GROUP without requiring a second drag.
    reset(extra=True)
    hover(slot(1), slot(3))
    dst = point("GROUP 3")
    step(dst, 1)
    release(dst)
    assert w.activeRack and len(w.activeRack.nodes[w.activeRack.lid].kids) == 3
    w.fxRack.close(w.activeRack)
    undo()
    assert h.list() == initial

    # In the temporary right-hand chain, the body of the same rack adds
    # a library entry inside the selected branch, not on the parent track.
    fit.setFocus(fit, True)
    p.resize(340, 250)
    reset(extra=True)
    edge = slot(3)[0], slot(3)[1]+14
    hover(slot(1), edge)
    assert w.offsets[2] == 0
    for _ in range(12):
        step(edge, 1)
    assert w.offsets[2] == 2 and len(state.selected) == 5
    step(edge, 1, 27)
    release(edge)
    assert not h.edits and not len(state.selected)
    assert w.offsets[2] == 0
    reset()
    tap("ADD FX >")
    result = w.pageStates.FX_BROWSER.results[1]
    hover(point(result.display), (301, 340))
    assert w.cargo.groupAt.id == "Root" and not w.cargo.fxAt
    release((301, 340))
    assert h.list("Main") == "Pre,Sub,Post,Library" and h.list() == "First,Root,Last"
    undo()
    assert h.list("Main") == "Pre,Sub,Post"
    print("OK CHAIN sweep / group / move range / drop into rack / library / guards / undo")


if __name__ == "__main__":
    exercise()
