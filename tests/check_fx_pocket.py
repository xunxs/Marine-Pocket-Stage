"""Exercise FX page geometry, selection and drag intent at pocket sizes."""
from tempfile import TemporaryDirectory
from unittest.mock import patch

import check_global_search as host

DOWN = 1685026670
NAMES = ("TRACKS", "FX RACK", "ROUTING", "SAMPLES")


def exercise(tmp, ratio):
    mock = host.MOCK + """
    function reaper.GetOS() return "macOS-arm64" end
    H.tracks[1].fx=13
    for i=1,26 do H.fx[i]={"VST3: Device "..i.." (Maker)","dev"..i} end
    function reaper.TrackFX_GetFXName(t,i) return true,"VST: Echo "..(i+1).." (Builder)" end
    function reaper.TrackFX_GetEnabled(t,i) return i~=1 end
    function reaper.TrackFX_CopyToTrack() error("unintended drop") end
    """
    with patch.object(host, "MOCK", mock):
        p, h, step, point, click, _, key, _ = host.make_preview(tmp, (380, 720), single_page=True)
    work, fit = h.work, h.fit
    p.rt.globals().gfx.ext_retina = ratio
    p.rt.execute("""
        local printLegends=H.fit.printLegends
        function H.fit:printLegends()
          H.legends=self.legends
          return printLegends(self)
        end
    """)

    def resize(width, height, folded):
        fit.setFocus(fit, folded)
        p.resize(round(width * ratio), round(height * ratio))
        step()
        step()
        assert fit.sideTabs and fit.ratio == ratio

    def entry(text, role=None):
        for a in work.rackText.values():
            if a[1] == text and (not role or a[10] == role):
                return a
        raise AssertionError((text, [a[1] for a in work.rackText.values()]))

    def center(text, role=None):
        a = entry(text, role)
        return a[2] + a[4]/2, a[3] + a[5]/2

    def tap(text, role=None):
        click(*center(text, role))
        step()

    def check_boxes():
        view, tabs = fit.parts[len(fit.parts)], fit.sideTabs
        assert tabs[6] + tabs[8] == view[6] and view[6] + view[8] == p.win_h
        for a in work.rackText.values():
            area = tabs if a[3] >= tabs[2] else view
            assert 0 <= a[2] < a[2]+a[4] <= area[3], (a[1], a[2], a[4], area[3])
            assert area[2] <= a[3] < a[3]+a[5] <= area[2]+area[4], a[1]
        return [point(*center(text, "tab")) for text in NAMES]

    resize(380, 720, False)
    tap("FX RACK")
    assert "FX13" in {a[1] for a in h.legends.values()}
    chain = work.pageStates.CHAIN
    tap("08", "range")
    resize(340, 250, True)
    assert chain.first == 7 and work.offsets[2] <= 7 < work.offsets[2] + chain.visibleRows
    tap("08", "range")
    work.offsets[2] = 0
    work.rackNext = None
    step()
    # A pinned field is a fixed target on both pages, even at 340 px.
    work.pin(work, h.tracks[1])
    work.rackNext = None
    step()
    tap("01  Kick In")
    assert work.msg == "UNPIN TO SWITCH" and work.lock == "tr1"
    tap("ADD FX >")
    tap("01 Kick In")
    assert work.msg == "UNPIN TO SWITCH" and work.lock == "tr1" and h.sel == 1
    work.pin(work, h.tracks[1])
    resize(380, 720, False)
    fx = work.pageStates.FX_BROWSER
    tap("Find plug-ins...")
    for _ in range(8):
        key(DOWN)
    assert fx.selected == fx.results[8].label
    # A keyboard selection does not light a second + ADD when hovering
    # the star, menu or add key of a different plug-in.
    star = (entry(fx.results[1].display)[2]-18, center("...")[1])
    for target, count in ((star, 0), (center("..."), 0), (center("+ ADD"), 1)):
        step(*point(*target))
        raised = [a for a in work.rackText.values() if a[1] == "+ ADD" and a[10] == "key"]
        assert len(raised) == count, (target, len(raised))
        assert fx.selected == fx.results[8].label
    resize(558, 250, True)
    assert fx.offsets[2] < 8 <= fx.offsets[2] + fx.visibleRows
    key(27)
    tap("RESET")
    tap("< CHAIN")

    for width, height, folded, rows in (
        (340, 250, True, 3), (420, 350, True, 4), (558, 250, True, 3),
        (340, 720, False, 9), (380, 720, False, 9), (558, 1050, False, 14),
        (340, 284, False, 2), (558, 198, True, 2),
    ):
        resize(width, height, folded)
        keys = check_boxes()
        assert chain.visibleRows >= rows
        assert center("01", "range")[0] < center("ON")[0] < center("Echo 1")[0]
        slot = entry("02", "range")
        for text in ("Echo 2", "BYPASS"):
            row = entry(text)
            assert slot[3] <= row[3] < row[3]+row[5] <= slot[3]+slot[5]
        tap("01", "range")
        tap("02", "range")
        entry("GROUP 2")
        tap("02", "range")
        tap("ADD FX >")
        assert check_boxes() == keys and fx.visibleRows >= rows
        tap(">")
        assert fx.offsets[2] > 0
        tap("<")
        assert fx.offsets[2] == 0
        tap("CHAINS")
        assert fx.view == "CHAINS" and check_boxes() == keys
        tap("CHAINS")
        tap("< CHAIN")
        assert not work.catalogOpen and check_boxes() == keys

    resize(340, 250, True)
    x, y = center("Echo 1")
    _, y2 = center("Echo 2")
    # A small slip while opening an effect must not turn into a track copy.
    step(*point(x, y), 1)
    for _ in range(2):
        step(*point(x, y+12), 1)
    assert work.cargo.kind == "COPY FX" and not work.dropRow
    entry("Drop here to cancel")
    step(*point(x, y+12))
    step()
    assert not work.cargo and not h.shown[1]

    def drag(start, dest, kind):
        step(*point(*start), 1)
        for _ in range(2):
            step(*point(*dest), 1)
        assert work.cargo.kind == kind and work.cargo.moved
        if kind == "COPY FX":
            assert work.dropRow.ID == "tr2" and not work.cargo.fxAt
        else:
            assert work.dropRow.ID == "tr1" and work.cargo.fxAt.index == 2
        step(*point(*dest), 1, 27)
        step()
        step()
        assert not work.cargo

    drag((x, y), (54, 341), "COPY FX")
    drag((21, y), (21, y2+6), "MOVE FX")
    tap("ADD FX >")
    drag(center(fx.results[1].display), (301, 342), "ADD FX")
    for width in (340, 558):
        resize(width, 250, True)
        x, y = point(*center(fx.results[1].display))
        step(x, y, 1)
        step(x+3*ratio, y+2*ratio, 1)
        assert not work.cargo.moved
        step(x+6*ratio, y, 1)
        assert work.cargo.moved and not work.dropRow and not work.cargo.fxAt
        step(x+6*ratio, y)
        step()
        assert not work.cargo and not h.addsCount
        # A return to the original press clears an earlier valid preview.
        step(x, y, 1)
        step(*point(54, 341), 1)
        assert work.dropRow and work.dropRow.ID == "tr2"
        step(x, y, 1)
        assert not work.dropRow and not work.cargo.fxAt
        step(x, y)
        step()
    assert not h.addsCount and not h.writes and not h.undos and not h.shown[1]
    # In a wide dock the start of a long FX name can be directly under
    # the transient track list, even if the pointer only drifted sideways.
    tap("< CHAIN")
    fit.setFocus(fit, False)
    p.resize(round(1196*ratio), round(705*ratio))
    step()
    step()
    b = entry("Echo 1")
    x, y = point(b[2]+3, b[3]+b[5]/2)
    step(x, y, 1)
    step(x+6*ratio, y, 1)
    assert work.cargo.kind == "COPY FX" and work.cargo.moved
    assert not work.dropRow
    step(x+6*ratio, y)
    step()
    assert not work.cargo and not h.writes and not h.undos
    assert work.resultLeft > 200
    print("OK: pocket FX pages, keyboard selection, grip and drop cancellation", ratio)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for scale in (1, 1.25, 2):
            exercise(tmp, scale)
