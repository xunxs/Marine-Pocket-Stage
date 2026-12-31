"""Exercise the side dock's physical hit map and keyboard paging."""
from tempfile import TemporaryDirectory

from check_global_search import make_preview

DOWN = 1685026670


def exercise(tmp, width, height):
    preview, h, step, point, click, rclick, key, wheel = make_preview(
        tmp, (width, height), single_page=True
    )
    h.bigFiles = 0
    preview.rt.execute("""
        H.tracks[6].name="和声 · 高八度"
        for i=1,28 do
          H.fx[i]={"VST3: Equalizer "..i.." (Test Vendor)", "eq"..i}
        end
    """)
    work, fit = h.work, h.fit

    def entry(text):
        for label in work.rackText.values():
            if label[1] == text:
                return label
        raise AssertionError((text, [a[1] for a in work.rackText.values()]))

    def tap(text):
        a = entry(text)
        click(a[2]+a[4]/2, a[3]+a[5]/2)
        step()

    def check_width():
        p = fit.parts[len(fit.parts)]
        assert fit.sideTabs and p[3] == max(440, width) and p[7] == width
        for a in work.rackText.values():
            if a[3] < fit.sideTabs[2]:
                assert 0 <= a[2] < a[2]+a[4] <= p[3], a[1]
                assert 260 <= a[3] < a[3]+a[5] <= 260+p[4], a[1]

    step()
    step()
    key(ord("/"))
    step()
    b = work.pageStates.GLOBAL_SEARCH.hits.pages[1]
    click(b.x+b.w/2, b.y+b.h/2)
    step()
    check_width()
    tracks = work.pageStates.TRACK_FINDER
    if (width, height) == (380, 720):
        assert not fit.focused
        click(fit.bw//2, 12)
        step()
        assert fit.focused
        # Retain the name width and font from the roomy two-line layout.
        # Each row must still own its own action targets, including the last.
        def check_density(count, size):
            check_width()
            assert tracks.visibleRows == count, tracks.visibleRows
            fx = [a for a in work.rackText.values() if a[1] == "FX"]
            assert len(fx) == count
            for i, action in enumerate(fx, 1):
                name = entry(h.tracks[i].name)
                assert name[4] >= 260 and name[6] == size
                assert name[3]+name[5] <= action[3] and action[5] >= 19
                if i < count:
                    assert action[3]+action[5] <= entry(f"{i+1:02d}")[3]
            return fx[-1]

        check_density(12, 21)
        tap("A-")
        check_density(13, 18)
        tap("A-")
        check_density(14, 15)
        reset = entry("A+")
        rclick(reset[2]+reset[4]/2, reset[3]+reset[5]/2)
        step()
        tap("A+")
        check_density(10, 24)
        tap("A-")
        bottom = check_density(12, 21)
        click(bottom[2]+bottom[4]/2, bottom[3]+bottom[5]/2)
        step()
        assert len(h.shown) == 1 and h.shown[1].t.ID == "tr12" and h.sel == 1
        wheel(-120, bottom[2], bottom[3])
        assert tracks.offsets[1] == 1
        tap("Stem 13")
        assert h.sel == 13
        # A previously visible selection stays in view as the deck unfolds.
        click(fit.bw//2, 12)
        step()
        assert not fit.focused and tracks.visibleRows == 8 and fit.sideTabs[6] == 205
        assert tracks.offsets[1] == 5 and tracks.offsets[1] + tracks.visibleRows == 13
        # Once scrolled out of view it must not drag the list back.
        last = entry("Stem 13")
        wheel(120, last[2]+8, last[3]+8)
        tap("A+")
        assert tracks.offsets[1] == 4 and h.sel == 13
        tap("A-")
        click(fit.bw//2, 12)
        step()
        assert fit.focused and tracks.visibleRows == 12
        tap("<")
        tap("01")
        assert h.sel == 1
    tap("Find tracks or #...")
    for _ in range(17):
        key(DOWN)
        assert tracks.offsets[1] < tracks.pick <= tracks.offsets[1]+tracks.visibleRows
    assert h.sel == 1
    key(27)
    tap("FX RACK")
    tap("FX LIBRARY")
    check_width()
    fx = work.pageStates.FX_BROWSER
    maker = entry("Test Vendor")
    if width < 610:
        assert maker[3] > entry(fx.results[1].display)[3]
    tap("Find plug-ins...")
    for i in range(1, 18):
        key(DOWN)
        assert fx.selected == fx.results[i].label
        assert fx.offsets[2] < i <= fx.offsets[2]+fx.visibleRows
    key(27)
    tap("CHAINS")
    assert fx.view == "CHAINS"
    tap("CHAINS")
    tap("< CHAIN")
    assert not work.catalogOpen and not h.writes and not h.addsCount and not h.undos
    print("OK: side dock, visible selection, library and presets", width, height)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for size in ((380, 720), (480, 800), (660, 1000)):
            exercise(tmp, *size)
