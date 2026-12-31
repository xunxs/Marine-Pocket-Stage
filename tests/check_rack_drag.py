"""Physical RACK grip gestures, nested destinations and guarded undo."""
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from check_rack_focus import HOST, RACK, TREE, build_panel, gfx


DRAG = r"""
function H.twoLanes()
  local high=lane("High",fx("Air"))
  high.parallel=1
  H.node("Sub").kids[2]=high
  refresh()
end
function H.longRack()
  local root=H.node("Root")
  for i=1,6 do
    table.insert(H.node("Main").kids,fx("Insert"..i))
    local l=lane("Bus"..i,fx("Layer"..i))
    l.parallel=1
    table.insert(root.kids,l)
  end
  for _,l in ipairs(root.kids) do l.alias="MPS Chain - Parallel vocal distortion print" end
  refresh()
end
function H.twins()
  local twin=rack("OtherSub",lane("OtherLow",fx("OtherEQ"),fx("OtherDrive")))
  twin.alias="MPS Rack - Sub"
  twin.kids[1].alias="MPS Chain - Low"
  H.node("Main").alias="MPS Chain - Vocal"
  H.node("Wet").alias="MPS Chain - Vocal"
  H.node("Wet").kids[2]=twin
  refresh()
end
function gfx.showmenu(labels)
  H.menu=labels
  if H.changed then H.version=H.version+1 end
  return H.choice
end
local named=r.TrackFX_GetNamedConfigParm
function r.TrackFX_GetNamedConfigParm(tr,i,k)
  if H.trim and k=="fx_ident" and i==H.node("Drive").idx then
    return true,"MarinePocketStage/RackOutput_v1.jsfx"
  end
  return named(tr,i,k)
end
function r.TrackFX_GetParam() return 0 end
"""


def exercise():
    entry = "last_draw = reaper.time_precise()\nloop()"
    code = build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry)
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + HOST + RACK + TREE + DRAG), \
            patch.object(gfx, "open", return_value=StringIO(code), create=True):
        p = gfx.PanelPreview(str(Path.cwd()/build_panel.SCRIPT), scale=1, dock_size=(558, 1050), auto_dock=False)
    h, work, fit = p.H, p.H.work, p.H.fit
    rack = work.fxRack

    def step(x=-1, y=-1, cap=0, key=0, dt=.1):
        p.set_state(mx=x, my=y, cap=cap, ch=key)
        p.step(dt)
        assert not h.err, h.err

    def start(mode, size=(558, 1050), source="Pre", multi=False, trim=False, long=False):
        if work.activeRack:
            rack.close(work.activeRack)
        p.resize(*size)
        fit.setFocus(fit, size[1] < 400)
        step()
        h.reset(False)
        h.flags, h.changed, h.trim = 7, False, trim
        if multi:
            h.twoLanes()
        if long:
            h.longRack()
        s = rack.new(h.tracks[1])
        rack.open(s, "Root")
        rack.focus(s, source)
        s.mode = mode
        step()
        step()
        return s

    def point(label, where="name"):
        # The editor is above OUTLINE. Nested groups also have a tree row.
        hits = sorted((a for a in work.rackText.values() if a[1] == label and a[3] >= 296), key=lambda a: a[3])
        a = hits[-1] if where == "tree" else hits[0]
        x, y, w, h = (a[i] for i in range(2, 6))
        dx, dy = 10, h//2
        if where == "grip":
            dx = -41 if s.mode == "mix" else -44 if label == "Sub" else -22
        elif where in ("before", "after"):
            if s.mode == "map":
                dx = (-43 if label == "Sub" else -7) if where == "before" else w+9
            else:
                dy = 3 if where == "before" else h-3
        xy = fit.point(fit, x+dx, y+dy)
        assert xy != (0, 0), (label, where, x, y)
        return xy

    def begin(label="Pre", copy=False):
        step(*point(label, "grip"), 5 if copy else 1)
        assert s.drag.id == label

    def release(dest):
        step(*dest)
        step()
        assert not s.drag and not h.pending

    def undo():
        assert h.edits == h.undos == 1
        p.rt.execute("reaper.Undo_DoUndo2()")
        step(dt=.5)
        assert h.list("Main") == "Pre,Sub,Post" and h.list("Low") == "EQ,Drive"

    step()
    for mode in ("mix", "map"):
        for copy in (False, True):
            s = start(mode)
            begin(copy=copy)
            dest = point("Sub")
            step(*dest, 1)
            assert s.message.startswith("COPY" if copy else "MOVE") and "Sub" in s.message
            release(dest)
            moved = "Pre copy" if copy else "Pre"
            assert h.list("Main") == ("Pre,Sub,Post" if copy else "Sub,Post")
            assert h.list("Low") == moved + ",EQ,Drive"
            assert (s.rid, s.lid, s.sel) == ("Sub", "Low", moved)
            undo()
        for edge in ("before", "after"):
            s = start(mode)
            begin()
            dest = point("Sub", edge)
            step(*dest, 1)
            release(dest)
            assert not h.menu and h.list("Low") == "EQ,Drive"
            if edge == "before":
                assert h.edits == 0 and h.list("Main") == "Pre,Sub,Post"
            else:
                assert h.list("Main") == "Sub,Pre,Post"
                undo()
        for choice, changed in ((0, False), (2, False), (2, True)):
            s = start(mode, multi=True)
            h.choice, h.changed = choice, changed
            begin()
            dest = point("Sub")
            step(*dest, 1)
            assert not h.menu and not h.edits
            release(dest)
            assert "Low" in h.menu and "High" in h.menu
            if choice and not changed:
                assert s.lid == "High" and h.list("High") == "Pre,Air"
                undo()
            else:
                assert not h.edits and h.list("Main") == "Pre,Sub,Post"

    # A following insert goes at the end, immediately before Rack Output.
    s = start("mix", source="Post", trim=True)
    begin("Post")
    dest = point("Sub")
    step(*dest, 1)
    release(dest)
    assert h.list("Low") == "EQ,Post,Drive" and s.nodes.Low.trim.id == "Drive"
    undo()

    # OUTLINE can address a nested lane or leave a child for its parent's
    # sibling. No picker should appear for an explicit lane.
    for source, lane, expected in (("Pre", "Low", "EQ,Drive,Pre"), ("EQ", "Wet", "Verb,EQ")):
        s = start("map", source=source)
        begin(source)
        dest = point(lane, "tree")
        step(*dest, 1)
        release(dest)
        assert not h.menu and h.list(lane) == expected and s.lid == lane
        undo()

    for copy in (False, True):
        s = start("map", source="Sub")
        begin("Sub", copy)
        dest = point("Low", "tree")
        step(*dest, 1)
        release(dest)
        assert not h.edits and h.list("Main") == "Pre,Sub,Post"

    for reason in ("pin", "bus", "parallel", "version", "esc", "right", "stale", "rollback"):
        s = start("mix")
        begin()
        dest = point("Sub")
        step(*dest, 1)
        if reason == "pin":
            h.pin("Pre", 0, 0, 1, 0, 8)
        elif reason == "bus":
            h.node("Low").container_nch = 4
        elif reason == "parallel":
            h.node("Pre").parallel = 1
        elif reason == "version":
            h.version += 1
        elif reason == "rollback":
            h.redirect = "Pre"
        elif reason == "right":
            step(*dest, 3)
        elif reason == "stale":
            dest = point("Sub", "after")
        else:
            step(*dest, 1, 27)
        release(dest)
        assert h.list("Main") == "Pre,Sub,Post" and h.list("Low") == "EQ,Drive"
        assert h.edits == h.rollbacks == int(reason == "rollback") and not len(h.history), reason

    # Drag through the outer viewport, then scroll a longer tree while
    # still holding the grip. The final, visible target owns the release.
    for size in ((340, 250), (420, 350), (558, 250)):
        s = start("map", size)
        begin()
        for _ in range(18):
            step(54, size[1]-2, 1)
        assert s.viewY > 0
        if size[0] == 558:
            x, y = point("Low", "tree")
            for _ in range(6):
                step(x, y+15, 1)
            assert s.scroll.tree > 0
            lane, expected = "Wet", "Verb,Pre"
        else:
            lane, expected = "Low", "EQ,Drive,Pre"
        dest = point(lane, "tree")
        step(*dest, 1)
        release(dest)
        assert s.viewY == 0 and s.lid == lane and h.list(lane) == expected
        undo()
    # Distance is measured on screen. A three-pixel tremor used to duplicate
    # the insert on a narrow dock because the canvas expands horizontally.
    for mode in ("mix", "map"):
        for dx, dy in ((3, 0), (3, 4)):
            s = start(mode, (340, 250))
            x, y = point("Pre", "grip")
            begin(copy=True)
            step(x+dx, y+dy, 5)
            release((x+dx, y+dy))
            assert h.undos == int(dy != 0), (mode, dx, dy)

    # Returning to the grip cancels a copy. Explicitly choosing an edge
    # of the same insert still creates a copy on the intended side.
    for mode in ("mix", "map"):
        for where in ("grip", "before", "after"):
            s = start(mode, (340, 250))
            begin(copy=True)
            step(*point("Sub"), 5)
            dest = point("Pre", where)
            step(*dest, 5)
            release(dest)
            if where == "grip":
                assert h.edits == 0 and h.list("Main") == "Pre,Sub,Post"
            else:
                order = "Pre copy,Pre" if where == "before" else "Pre,Pre copy"
                assert h.undos == 1 and h.list("Main") == order+",Sub,Post"

    for size in ((340, 250), (380, 720)):
        small = size[0] == 340
        # Both paths are named Vocal / Sub / Low, each Sub is insert 02,
        # each Low is branch 01. Only the outer branch differs.
        s = start("map", size)
        h.twins()
        step(dt=.5)
        begin()
        if small:
            for _ in range(18):
                step(54, size[1]-2, 1)
        dest = point("Low")
        step(*dest, 1)
        one = s.message
        assert s.drag.preview.pid == "Low"
        for _ in range(2):
            p.rt.globals().gfx.mouse_wheel = -120
            step(*dest, 1)
        dest = point("Low", "tree")
        step(*dest, 1)
        assert s.drag.preview.pid == "OtherLow" and s.message != one and "Low" in s.message
        release(dest)
        assert h.list("Low") == "EQ,Drive" and h.list("OtherLow") == "OtherEQ,OtherDrive,Pre"
        undo()

        s = start("mix", size, long=True)
        begin()
        # Sub is now the last fully exposed MIX row in the 380px layout.
        if not small:
            assert size == (380, 720) and fit.sideTabs[6] == 205
            assert not any(a[1] == "Post" and a[3] >= 296 for a in work.rackText.values())
        edge = point("Sub", "after")
        step(*edge, 1)
        assert not s.scroll.mix
        for _ in range(6):
            step(*edge, 1)
        assert s.scroll.mix and not s.viewY
        if not small:
            assert point("Post")
        step(*edge, 1, 27)
        release(edge)
        assert not s.scroll.mix and not h.edits and point("Pre")

        # Travel down the whole editor, then along the list of branches.
        # Cancel back to the original pane, including its child offsets.
        begin()
        if small:
            for _ in range(18):
                step(54, size[1]-2, 1)
        level = max((a for a in work.rackText.values() if a[1] == "LEVEL"), key=lambda a: a[3])
        end = fit.point(fit, level[2]+5, level[3]+22)
        for _ in range(7):
            step(*end, 1)
        assert s.scroll.lanes
        step(*end, 3)
        release(end)
        assert not s.viewY and not s.scroll.lanes and not h.edits

        begin()
        if small:
            for _ in range(18):
                step(54, size[1]-2, 1)
        dest = point("Parallel vocal distortion print", "tree")
        step(*dest, 1)
        notice = {a[1] for a in work.rackText.values() if 260 <= a[3] < 296}
        assert {"MOVE > 02", "FX 02"} <= notice, notice
        release(dest)
        assert s.lid == "Wet" and s.sel == "Pre" and h.list("Wet") == "Verb,Pre"
        assert not s.viewY and point("Pre") and h.undos == 1

    # A passing pointer must not pan the canvas. Holding at the port
    # scrolls along the chain, and Esc restores the original visible slots.
    s = start("map", (380, 720), long=True)
    begin()
    port = point("OUT")
    step(*port, 1)
    assert not s.scroll.mapRootslots
    for _ in range(6):
        step(*port, 1)
    assert s.scroll.mapRootslots
    step(*port, 1, 27)
    release(port)
    assert not s.scroll.mapRootslots and not h.edits

    work.sampleIndexClose(work)
    print("OK Rack drag: nested moves, copy, picker, gaps, outline, scrolling, guards, undo and rollback")


if __name__ == "__main__":
    exercise()
