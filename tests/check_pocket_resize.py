"""Resize a live mock deck without tearing down its page or pointer state."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_pocket_top import HOST, PROBE, build_panel, gfx


# Capture the rendered meter keys so a later spacing change can move them.
KEYS = """
local key=work.key
function work:key(x,y,w,h,text,...)
  if y<260 and (text=="FX" or text=="DRY") then
    _G.H.controls[text]={x=x,y=y,w=w,h=h}
  end
  return key(self,x,y,w,h,text,...)
end
local printLegends=fit.printLegends
function fit:printLegends()
  _G.H.legends=self.legends
  return printLegends(self)
end
"""


def exercise(script, ratio):
    # Keep the mock manually undocked unless resize explicitly attaches it.
    # Both runs use the Mac host so we can vary only the backing scale.
    mock = HOST + """
function reaper.GetOS() return "macOS-arm64" end
"""
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + mock):
        p = gfx.PanelPreview(str(script), scale=1, auto_dock=False)
    h, work, fit, boxes = p.H, p.H.work, p.H.fit, p.H.controls
    h.root = str(script.parent)
    screen = p.rt.globals().gfx
    screen.ext_retina = ratio

    def step(x=-1, y=-1, cap=0, dt=.08):
        p.set_state(mx=x, my=y, cap=cap)
        p.step(dt)
        assert not h.err and not h.quit, (p.win_w, p.win_h, ratio, h.err)

    def resize(width, height, attached=False):
        p.dockstate = int(attached)
        p.resize(width * ratio, height * ratio)
        step()
        step()
        assert (fit.ww, fit.hh, fit.ratio) == (p.win_w, p.win_h, ratio)

    def center(box):
        xy = fit.point(fit, box.x + box.w / 2, box.y + box.h / 2)
        assert xy != (0, 0) and 0 <= xy[0] < p.win_w and 0 <= xy[1] < p.win_h
        return xy

    def click(xy, cap=1):
        step(*xy, cap)
        step(*xy)
        step()

    def tap_label(text):
        for _ in range(15):
            for box in work.rackText.values():
                if box[1] == text:
                    click(fit.point(fit, box[2] + box[4] / 2, box[3] + box[5] / 2))
                    return
            step()
        raise AssertionError((text, [b[1] for b in work.rackText.values()]))

    def original_window():
        resize(660, 462)
        assert not fit.dock and not fit.pocket and not fit.focused and fit.rackH == 0
        assert len(fit.parts) == 1
        assert tuple(fit.parts[1][i] for i in range(1, 9)) == (0, 0, 660, 462, 0, 0, p.win_w, p.win_h)

    # A manually detached portrait keeps its page across the ribbon breakpoint.
    original_window()
    for i, width in enumerate((719, 720, 721, 719)):
        resize(width, 1050)
        assert not fit.returnDock and not fit.floatBox
        assert fit.dock and fit.sideTabs and fit.rackH >= 105, width
        tabs = {t[1] for t in work.rackText.values() if t[10] == "tab"}
        assert {"TRACKS", "FX RACK", "ROUTING", "SAMPLES"} <= tabs, (width, tabs)
        if i == 0:
            tap_label("ROUTING")
        assert work.pageStates.ROUTING_WIDE.open and "Find routes..." in [t[1] for t in work.rackText.values()]
    original_window()

    # At the minimum threshold the lower workspace needs 105 actual points.
    for width, short, top in ((340, 185, 179), (380, 210, 179), (558, 304, 255)):
        for height in (short, top + 104, top + 105, short):
            resize(width, height, attached=True)
            assert not fit.focused
            if height < top + 105:
                assert fit.rackH == 0 and fit.point(fit, 15, 265) == (0, 0), (width, height)
                count = len(h.clicks)
                click(center(boxes.transport[2]))
                assert len(h.clicks) == count + 1 and h.clicks[count + 1] == 1007
            else:
                view = fit.parts[len(fit.parts)]
                assert fit.rackH >= 105 and view[2] == 260
                tabs = fit.sideTabs
                assert tabs and tabs[6] == top * ratio and tabs[8] >= 22 * ratio
                assert view[6] == tabs[6] + tabs[8] and view[8] + tabs[8] == 105 * ratio
                assert view[8] >= 80 * ratio, (width, height)

    # The hidden meter cannot receive a title shortcut. Confirm the same
    # action still works when visible, to rule out a stale title hit box.
    resize(558, 110, attached=True)
    assert fit.noMeter and work.page == "VU"
    click(center(boxes.title), cap=2)
    assert work.page == "VU"
    resize(558, 250, attached=True)
    assert not fit.noMeter and work.page == "VU"
    click(center(boxes.title), cap=2)
    assert work.page == "FAV"

    # Hiding DRY mid-press must restore the chain before mouse-up.
    track = h.tracks[1]
    track.fx = 3
    click(center(boxes.FX))
    assert work.page == "FX" and track.I_FXEN == 1
    dry = center(boxes.DRY)
    step(*dry, 1)
    assert work.dryState and track.I_FXEN == 0
    p.resize(558 * ratio, 110 * ratio)
    step(*dry, 1)
    assert fit.noMeter and not work.dryState and track.I_FXEN == 1
    step()

    # In the shortest window the title doubles as the state display.
    # Paused recording still needs a visible REC indicator.
    resize(340, 94, attached=True)
    for state, badge in ((1, "PLAY"), (2, "PAUSE"), (5, "REC"), (6, "REC")):
        h.ps = state
        step()
        texts = {item[1] for item in h.legends.values()}
        assert badge in texts and any(t.startswith("#01 ") for t in texts), (state, texts)
    h.ps = 0
    step()

    # Below the minimum list height, picking a page is independent of
    # opening a portrait window. The original dock can still be restored.
    def fold():
        click(fit.point(fit, fit.bw//2, 12))

    fold()
    tap_label("TRACKS")
    assert fit.pageKeysOnly and work.finderOpen and fit.rackH == 0
    tap_label("ROUTING")
    assert work.pageStates.ROUTING_WIDE.open and p.dockstate == 1
    assert not work.finderOpen and not work.activeRack and not work.playingFile
    assert not any("Find " in a[1] for a in work.rackText.values())
    if ratio == 1:
        p.auto_dock, p.dock_size = True, (340, 94)
        tap_label("PORTRAIT >")
        assert p.dockstate == 0 and fit.returnDock == 1 and fit.focused
        assert not fit.pageKeysOnly and fit.rackH > 0 and work.pageStates.ROUTING_WIDE.open
        assert any(a[1] == "Find routes..." for a in work.rackText.values())
        click(fit.point(fit, fit.bw//2-84, 12))
        assert p.dockstate == 1 and fit.pageKeysOnly and (p.win_w, p.win_h) == (340, 94)
        p.auto_dock = False
    fold()
    assert not fit.focused and not fit.pageKeysOnly

    # The secondary LCD pages use the same destination font as the clock.
    # Exercise the actual hit areas, including the bottom region switch.
    resize(340, 720, attached=True)
    for i, (page, labels) in enumerate((("VU", {"MASTER"}), ("LOOP", {"SEG", "ORIG"}),
                                         ("FAV", {"FOLLOW", "PIN"}), ("FX", {"CHAIN", "DRY"}),
                                         ("MARK", {"+MARK", "MRK 0", "RGN 0"}), ("USER", {"+ 1"}))):
        click(fit.point(fit, 229 + (i+.5)*(fit.meter-21)/6, 182))
        texts = {item[1] for item in h.legends.values()}
        assert work.page == page and labels <= texts, (page, texts)
        if page == "MARK":
            click(fit.point(fit, 311, 242))
            assert work.pageStates.MARK.view == "region"
            click(fit.point(fit, 250, 242))
            assert work.pageStates.MARK.view == "mark"

    if ratio == 1:
        # Identical backing dimensions on a Retina display are only 279×360
        # points. Release the live preview once and discard the old hit map.
        resize(558, 720, attached=True)
        assert fit.sideTabs
        tap_label("SAMPLES")
        tap_label("Kick0001.wav")
        assert h.listening == work.playingFile == "C:/Test/Kick0001.wav"
        starts = h.starts
        screen.ext_retina = 2
        step()
        assert fit.ratio == 2 and fit.rackH == 0 and not fit.sideTabs and len(fit.parts) == 0
        assert not h.listening and not work.playingFile
        screen.ext_retina = 1
        step()
        step()
        assert fit.ratio == 1 and fit.sideTabs and fit.rackH >= 105
        assert not h.listening and not work.playingFile and h.starts == starts

        # A hidden native surface can report either dimension as zero.
        # Restoring its size and audio device must not resume a pending file.
        p.rt.execute("function reaper.Audio_IsRunning() return H.running end")
        for axis, name in (("w", "Kick0002.wav"), ("h", "Kick0001.wav")):
            h.running = 0
            tap_label(name)
            starts = h.starts
            assert h.listening == work.playingFile == "C:/Test/" + name
            saved, screen[axis] = screen[axis], 0
            step()
            assert not h.listening and not work.playingFile and not work.syncPlaying, axis
            screen[axis], h.running, h.cue = saved, 1, 41
            step()
            assert not h.listening and not work.playingFile and h.starts == starts

        # The portrait waveform may not have room for a second status row.
        h.running = 0
        tap_label("Kick0002.wav")
        step(dt=.25)
        assert work.syncPlaying and work.syncPlaying.audioWait is not None
        assert any(b[1] == "WAIT" for b in work.rackText.values())
        step(dt=2.55)
        assert h.listening and work.syncPlaying.audioWait is not None
        step(dt=.25)
        assert not h.listening and not work.syncPlaying and work.msg == "AUDIO TIMEOUT"
        h.running = 1

        # The first pixel below the page keys belongs to the workspace.
        # Rounding spans independently used to introduce one-pixel seams.
        for scale in (1.25, 1.5, 1.75):
            screen.ext_retina = scale
            for width, height in ((341, 720), (558, 1050), (719, 1100)):
                p.resize(int(width * scale + .5), int(height * scale + .5))
                step()
                step()
                tabs, view = fit.sideTabs, fit.parts[len(fit.parts)]
                assert tabs and tabs[6]+tabs[8] == view[6]
                assert view[6]+view[8] == p.win_h and view[7] == p.win_w
                p.set_state(mx=p.win_w // 2, my=view[6])
                assert fit.mouse(fit)[1] == 260
                rectangles = []
                for part in fit.parts.values():
                    x, y, w, hgt = (part[i] for i in range(5, 9))
                    assert 0 <= x < x+w <= p.win_w and 0 <= y < y+hgt <= p.win_h
                    for left, top, right, bottom in rectangles:
                        assert x+w <= left or x >= right or y+hgt <= top or y >= bottom
                    rectangles.append((x, y, x+w, y+hgt))
        screen.ext_retina = 1

    # A short window gives the list its entire width. The bottom strip
    # owns the waveform, even after crossing a page-key or density boundary.
    fit.setFocus(fit, True)
    for width, height in ((340, 250), (420, 350), (558, 250), (558, 198)):
        resize(width, height, attached=True)
        if not work.fileOpen:
            tap_label("SAMPLES")
        view = fit.parts[len(fit.parts)]
        assert work.sampleMini and not work.sampleSplit
        assert view[2] + view[4] <= fit.bh and view[3] == max(480, width)
        assert work.sampleLeft == 10 and work.sampleRows >= 1
        assert work.sampleTop + work.sampleRows * work.sampleH < work.waveY
        assert work.waveY + work.waveHeight < view[2] + view[4]
        if work.fileRows[work.offsets[3] + 1].dir:
            tap_label(">")
        assert not work.fileRows[work.offsets[3] + 1].dir
        first = fit.point(fit, work.sampleLeft + 86, work.sampleTop + work.sampleH // 2)
        starts = h.starts
        click(first)
        step(dt=.25)
        assert h.listening and h.starts == starts + 1 and work.samplePos == 0
        shown = {b[1] for b in work.rackText.values()}
        assert {"WAIT", "VOL", "AUTO", "LIBRARIES"} <= shown
        if fit.rackH >= 188:
            assert {"SYNC", "PITCH", "LOOP", "HALF", "2X", "+ KEEP"} <= shown
            previous = work.listenAuto
            tap_label("AUTO")
            assert work.listenAuto != previous and h.starts == starts + 1
            tap_label("AUTO")
            tap_label("BASKET 0")
            shelf = work.pageStates.BASKET.geom
            assert shelf and shelf.y + shelf.h <= work.sampleTop < work.waveY
            tap_label("BASKET 0")
        click(fit.point(fit, 98, work.waveY + work.waveHeight // 2), cap=2)
        assert not h.listening and not work.syncPlaying and h.starts == starts + 1
    fit.setFocus(fit, False)
    resize(380, 800, attached=True)
    assert work.sampleStack and not work.sampleMini
    original_window()
    print(f"OK {ratio}x float, portrait, workspace threshold, hidden meter, DRY and restore")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / build_panel.SCRIPT
        entry = "last_draw = reaper.time_precise()\nloop()"
        code = build_panel.assemble()
        assert entry in code
        script.write_text(code.replace(entry, PROBE + KEYS + entry), encoding="utf8")
        for scale in (1, 2):
            exercise(script, scale)
