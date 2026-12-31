"""Drive the assembled deck through physical dock pixels, including Retina 2x."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_focus import HOST, build_panel, gfx


SIZES = ((340, 94), (380, 126), (420, 178), (558, 148), (558, 250),
         (340, 580), (380, 720), (558, 1050), (560, 632), (719, 1050),
         (720, 1050), (820, 150), (936, 94), (1216, 189))

# Export the live hit boxes, not a second copy of the layout calculations.
PROBE = """
_G.H.work,_G.H.fit=work,fit
_G.H.controls={transport=CBTNS,workflow=CPIL,seek=C_SEEK,bpm=C_BPM,
               vol=C_TR_VOL,pan=C_TR_PAN,title=C_TR_TITLE}
"""


def exercise(script, ratio):
    platform = "macOS-arm64" if ratio == 2 else "Other"
    mock = HOST + f"""
function reaper.GetOS() return "{platform}" end
local init=gfx.init
function gfx.init(...) init(...);gfx.ext_retina={ratio} end
function reaper.SetCurrentBPM(_,v) H.tempo=v end
"""
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + mock):
        p = gfx.PanelPreview(str(script), scale=1, auto_dock=False,
                             dock_size=tuple(v * ratio for v in SIZES[0]))
    h, work, fit, boxes = p.H, p.H.work, p.H.fit, p.H.controls
    h.root = str(script.parent)
    track = h.tracks[1]

    def step(x=-1, y=-1, cap=0):
        p.set_state(mx=x, my=y, cap=cap)
        p.step(.08)
        assert not h.err and not h.quit, (size, h.err)

    def point(x, y):
        a, b = fit.point(fit, x, y)
        assert 0 <= a < p.win_w and 0 <= b < p.win_h and (a, b) != (0, 0), (size, x, y, a, b)
        return a, b

    def hit(box, fraction=.5):
        point(box.x + 1, box.y + 1)
        point(box.x + box.w - 1, box.y + box.h - 1)
        xy = point(box.x + box.w * fraction, box.y + box.h / 2)
        p.set_state(mx=xy[0], my=xy[1])
        x, y = fit.mouse(fit)
        assert box.x <= x < box.x + box.w and box.y <= y < box.y + box.h, (size, xy, x, y)
        return xy

    def click(xy, command=None):
        before = len(h.clicks)
        step(*xy, 1)
        if command is not None:
            step(*xy, 1)  # Holding the key cannot send the command twice.
        step(*xy)
        actual = [h.clicks[i] for i in range(before + 1, len(h.clicks) + 1)]
        assert actual == ([] if command is None else [command]), (size, xy, command, actual)

    def wings():
        click(point(fit.bw // 2, 12))

    def bounds():
        assert (fit.ww, fit.hh, fit.ratio) == (*p.dock_size, ratio), size
        for rect in fit.parts.values():
            x, y, w, height = (rect[i] for i in range(5, 9))
            assert 0 <= x < x+w <= p.win_w and 0 <= y < y+height <= p.win_h, (size, x, y, w, height)

    def over_ribbon(origin, x):
        # Without pointer capture this pixel belongs to the title, not the fader.
        y = point(fit.bw // 2, 12)[1]
        p.set_state(mx=x, my=y)
        _, local_y = fit.mouse(fit)
        assert 0 <= local_y < 28 and y < origin[1], (size, origin, x, y, local_y)
        return x, y

    def slide(box, value, low, high):
        start, end = hit(box, .25), hit(box, .75)
        target = over_ribbon(start, end[0])
        step(*start, 1)
        initial = value()
        step(*target, 1)
        final = value()
        step(*target)
        assert low[0] <= initial <= low[1] and high[0] <= final <= high[1], (size, initial, final)
        assert value() == final and not fit.drag, size

    for width, height in SIZES:
        size = width, height, ratio
        p.dock_size = width * ratio, height * ratio
        p.resize(*p.dock_size)
        step()
        step()
        bounds()
        folded = (width, height) == (560, 632)
        assert bool(fit.focused) == folded, size
        if folded:
            click(point(25, 12), 1007)
            h.ps = 1
            click(point(25, 12), 1008)
            h.ps = 0
            click(point(63, 12), 1016)
            wings()
            assert not fit.focused, size
            bounds()

        if (width, height) in ((558, 1050), (380, 720)):
            tabs = fit.sideTabs
            expected = (255 if width == 558 else 179) if ratio == 2 else (293 if width == 558 else 205)
            assert tabs and point(tabs[1], tabs[2])[1] == expected * ratio, size
            keys = [t for t in work.rackText.values() if t[10] == "tab"]
            assert {t[1] for t in keys} >= {"TRACKS", "FX RACK", "ROUTING", "SAMPLES"}, size
            for t in keys:
                point(t[2] + t[4]/2, t[3] + t[5]/2)

        for group, commands in ((boxes.transport, (40042, 1007, 1008, 1016, 1013)),
                                (boxes.workflow, (1068, 40364, 40029, 40026))):
            for i, command in enumerate(commands, 1):
                click(hit(group[i]), command)

        title = boxes.title
        pin = point(title.x + title.w - 20, title.y + title.h / 2)
        click(pin)
        assert work.lock == track.ID, size
        before = len(h.clicks)
        # The mock project is 20 seconds long. Allow for physical pixel rounding.
        slide(boxes.seek, lambda: h.pos, (4, 6), (14, 16))
        slide(boxes.vol, lambda: track.D_VOL, (.01, .04), (.5, 1))
        slide(boxes.pan, lambda: track.D_PAN, (-.7, -.3), (.3, .7))
        start = hit(boxes.bpm, .2)
        stop = over_ribbon(start, start[0])
        undos = h.undoCount or 0
        step(*start, 1)
        step(*stop, 1)
        step(*stop)
        assert h.tempo == 120 + (start[1] - stop[1]) // (4 * ratio), (size, h.tempo)
        assert h.undoCount == undos + 1 and not work.dragBpm and not fit.drag, size
        assert len(h.clicks) == before and work.lock == track.ID, size
        click(pin)
        assert not work.lock, size

        wings()
        assert fit.focused, size
        bounds()
        wings()
        assert not fit.focused, size
        bounds()
        print("OK pocket", size, "transport, workflow, PIN, seek, volume, pan, tempo, fold")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / build_panel.SCRIPT
        entry = "last_draw = reaper.time_precise()\nloop()"
        code = build_panel.assemble()
        assert entry in code
        script.write_text(code.replace(entry, PROBE + entry), encoding="utf8")
        for scale in (1, 2):
            exercise(script, scale)
