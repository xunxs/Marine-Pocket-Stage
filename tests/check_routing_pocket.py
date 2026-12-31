"""Exercise ROUTING via displayed controls and check the final numeric glyphs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_sidechain import MOCK, build_panel, gfx


# Logical dock width, height and minimum visible sends with paging enabled.
SIZES = ((340, 250, 2), (420, 350, 3), (558, 250, 2), (340, 720, 7),
         (380, 720, 7), (558, 720, 6), (558, 1050, 12))


def exercise(script, size, ratio=1):
    width, height, minimum = size
    host = MOCK + f"""
function reaper.GetOS() return "{'Other' if ratio == 1 else 'macOS-arm64'}" end
local init,draw=gfx.init,gfx.drawstr
function gfx.init(...) init(...);gfx.ext_retina={ratio} end
H.printed={{}}
function gfx.drawstr(s,...)
  if gfx.dest==-1 then H.printed[s]=true end
  return draw(s,...)
end
"""
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + host):
        p = gfx.PanelPreview(str(script), scale=1, auto_dock=False,
                             dock_size=(width * ratio, height * ratio))
    h, work, fit = p.H, p.H.work, p.H.fit

    def step(x=-1, y=-1, cap=0, dt=.08, ch=0):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err and not h.quit, (size, h.err)

    def boxes(text):
        return [b for b in work.rackText.values() if b[1] == text]

    def point(text, index=0, left=0):
        box = boxes(text)[index]
        x = box[2] - left if left else box[2] + box[4] / 2
        xy = fit.point(fit, x, box[3] + box[5] / 2)
        assert xy != (0, 0) and 0 <= xy[0] < p.win_w and 0 <= xy[1] < p.win_h
        return xy

    def tap(text, index=0, choice=0):
        h.response = choice
        xy = point(text, index)
        step(*xy, 1)
        step(*xy)
        step()
        h.response = 0

    def printed(*values):
        # rackText stores the originals even when the visible number is "...".
        h.printed = p.rt.table()
        work.rackNext = None
        step()
        assert set(values) <= set(h.printed.keys()), (size, values, list(h.printed.keys()))

    step()
    if height < 400:
        fit.setFocus(fit, True)
    step()
    step()
    tap("ROUTING")
    state = work.pageStates.ROUTING_WIDE
    assert fit.sideTabs and state.open
    tap("SIDECHAIN")
    assert point("FIND")[1] < point("FIND", 1)[1] < point("MAPPING")[1]
    tap("MAPPING", choice=2)
    printed("1/2 → AUX 5/6   /   MAIN 1/2")
    tap("FIND")
    tap("< BACK")
    tap("FIND", 1)
    for char in "bus":
        step(ch=ord(char))
    step()
    assert len(boxes("USE  >")) == 1
    tap("BUS A")
    assert state.plan.dstId == "T3" and not h.undo and not len(h.log)
    step(dt=.4)
    tap("CONFIRM")
    assert h.undo == 1 and h.tr[3].I_NCHAN == 6 and h.tr[1].sends[1].dstchan == 4
    assert h.undoLast() and h.tr[3].I_NCHAN == 2 and not len(h.tr[1].sends)
    step()
    step()
    tap("FX RETURN")
    tap("CANCEL")
    assert not state.plan and h.undo == 1 and len(h.tr) == 4

    def send(source, target, **opts):
        return h.addSend(source, target, p.rt.table_from(opts))

    send(3, 2, dstchan=2)
    tap("SIDECHAIN")
    printed("SHARED INPUT 3/4 / SENDS MIX")
    tap("CANCEL")
    first = send(1, 2, pan=1, vol=.001, dstchan=2)
    tap("SIDECHAIN")
    printed("BLOCKED: SEND EXISTS  1/2 > 3/4")
    tap("CONFIRM")
    assert state.plan and h.undo == 1
    tap("CANCEL")
    second = send(1, 2, pan=-1, vol=4, dstchan=4)
    for _ in range(11):
        send(1, 2)
    send(4, 1, dstchan=6)
    printed("R100", "L100", "-60.0", "+12.0")
    assert len(boxes("TO")) >= minimum and boxes(">") and boxes("SC 5/6")
    assert point("MUTE", 1)[1] > point("SC 5/6")[1] > point("MUTE")[1]
    if size == SIZES[0] and ratio == 1:
        # The same screen slot still exists, but its channel pair changed
        # outside the deck just before mouse-down. No mute or wheel edit.
        mute = point("MUTE")
        first.dstchan = 6
        h.version += 1
        step(*mute, 1)
        step(*mute)
        assert h.undo == 1 and work.msg == "SEND CHANGED"
        first.dstchan = 2
        h.version += 1
        p.rt.globals().gfx.mouse_wheel = 120
        step(*point("-60.0", left=12))
        step()
        assert h.undo == 1 and first.vol == .001
        # Both tracks have multiple pages. Retain the location on a round
        # trip, but never carry the old offset or a pending click to another.
        for _ in range(5):
            send(3, 2)
        tap(">")
        at = state.offsets[2]
        tap("FX RACK")
        tap("ROUTING")
        assert state.offsets[2] == at and at > 0
        tap("FX RACK")
        h.sel = h.tr[3]
        step()
        tap("ROUTING")
        assert state.offsets[2] == 0 and boxes(">")
        mute = point("MUTE")
        h.sel = h.tr[1]
        step(*mute, 1)
        step(*mute)
        step()
        assert work.msg == "TRACK CHANGED" and h.undo == 1
    # Probe the visible end of each rail, then the matching read-only row.
    for readout in ("R100", "-60.0"):
        p.rt.globals().gfx.mouse_wheel = -120
        step(*point(readout, left=12))
    assert first.pan < 1 and first.vol < .001 and second.pan == -1 and second.vol == 4
    assert h.undo == 3
    tap("ROUTES", choice=3)
    assert boxes("IN") and boxes("SC 7/8")
    tap("LEVEL")
    assert h.undo == 3 and h.sel.id == "T1"
    tap("VOCAL")
    assert h.sel.id == "T4" and h.undo == 3
    print("OK", (width, height), ratio, "x routing, values, endpoints, preview, undo, wheel, receive")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / build_panel.SCRIPT
        entry = "last_draw = reaper.time_precise()\nloop()"
        code = build_panel.assemble()
        # Compact value labels may be stamped as pixel runs instead of
        # drawstr. Count them only after a complete, in-bounds draw.
        box = "  local top=floor(y-want/2+.5)\n  local box=GFX.rect"
        end = "  return true\nend\nlocal function legend("
        assert code.count(box) == code.count(end) == 1
        code = code.replace(box, """  local top=floor(y-want/2+.5)
  local x1,x2,y1,y2=1e6,-1,1e6,-1
  local function box(u,v,a,b)
    x1,x2,y1,y2=min(x1,u),max(x2,u+a),min(y1,v),max(y2,v+b)
    GFX.rect(u,v,a,b)
  end""").replace(end, """  if _G.H.printed and GFX.dest==-1 and x1>=x-.51 and x2<=x+width+.51
    and y2-y1>=9 and x2-x1>=span+space-3 then _G.H.printed[s]=true end
""" + end)
        assert entry in code
        script.write_text(code.replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry), encoding="utf8")
        for size in SIZES:
            exercise(script, size)
        exercise(script, SIZES[0], 2)
        exercise(script, SIZES[3], 2)
