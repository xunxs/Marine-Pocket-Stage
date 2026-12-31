"""Exercise the short TRACKS header and narrow FIND ALL rows through gfx."""
from tempfile import TemporaryDirectory

from check_global_search import make_preview


def exercise(tmp, size, minimum):
    p, h, step, _, click, _, key, _ = make_preview(tmp, size, single_page=True)
    work, fit = h.work, h.fit
    p.rt.execute("""
        H.bigFiles=0
        H.tracks[1].name="Kick 鼓组 MIDI 返送 / 合成器-01"
        H.tracks[2].name="Kick 鼓组 MIDI 返送 / 合成器-02"
        H.tracks[3].fx=13
        local files=reaper.EnumerateFiles
        function reaper.EnumerateFiles(path,i)
          if path=="C:/Lib/" then return ({"Kick0001.wav","Kick0011.wav"})[i+1] end
          return files(path,i)
        end
        local draw=gfx.drawstr
        H.printed={}
        function gfx.drawstr(s,...)
          H.printed[s]=true
          return draw(s,...)
        end
    """)

    def label(name):
        for b in work.rackText.values():
            if b[1] == name:
                return b
        raise AssertionError((size, name, [b[1] for b in work.rackText.values()]))

    def tap(name):
        b = label(name)
        click(b[2]+b[4]/2, b[3]+b[5]/2)
        step()

    step()
    step()
    if size[1] <= 350 and not fit.focused:
        click(fit.bw//2, 12)
        step()
    tap("TRACKS")
    state = work.pageStates.TRACK_FINDER
    assert fit.sideTabs and state.visibleRows >= minimum, (size, state.visibleRows)
    viewport = fit.parts[len(fit.parts)]
    for b in work.rackText.values():
        if b[3] < fit.sideTabs[2]:
            assert 0 <= b[2] < b[2]+b[4] <= viewport[3], (size, b[1])
            assert 260 <= b[3] < b[3]+b[5] <= 260+viewport[4], (size, b[1])

    if size == (380, 720):
        # The taller portrait deck starts the tab row at y=205. Check the
        # actual action targets, not just the number of logical rows.
        assert fit.sideTabs[6] == 205 and state.visibleRows == 8
        assert sum(item[1] == "I/O" for item in work.rackText.values()) == 8

    # A filter and the pager should be independent of the adjacent tools.
    h.choice = 5  # WITH FX
    tap("STATE")
    assert len(state.rows) == 1 and state.rows[1].tr.ID == "tr3"
    tap("RESET")
    assert len(state.rows) == 24
    tap(">")
    assert state.offsets[1] > 0
    tap("<")
    assert state.offsets[1] == 0
    tap("FX13")
    assert len(h.shown) == 1 and h.shown[1].t.ID == "tr3" and h.sel == 1
    last = state.visibleRows
    tap(h.tracks[last].name)
    tap("A+")
    assert state.size == 4 and h.sel == last
    assert state.offsets[1] < last <= state.offsets[1]+state.visibleRows

    # Check what reached gfx.drawstr, after the device-pixel ellipsis pass.
    key(ord("/"))
    for ch in "kick0":
        key(ord(ch))
    search = work.pageStates.GLOBAL_SEARCH
    for _ in range(30):
        step()
        if search.scan and search.scan.complete:
            break
    assert search.sampleTotal == 2
    h.printed = p.rt.table()
    step()
    assert h.printed["Kick0001.wav"] and h.printed["Kick0011.wav"], (size, list(h.printed))

    def toggle_second():
        b = search.hits.rows[2].button
        click(b.x+b.w/2, b.y+b.h/2)
        step()

    toggle_second()
    assert h.listening == search.flat[2].path
    step(dt=.25)
    label("WAIT")
    label(f"{last:02d}")
    toggle_second()
    assert h.starts == 1 and not h.listening and h.sel == last
    assert not h.addsCount and not h.writes
    print("OK: TRACKS filter, FX, paging, selection and FIND ALL takes", size)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for case in [((340, 250), 3), ((420, 350), 3), ((558, 250), 3),
                     ((340, 720), 8), ((380, 720), 8), ((558, 720), 8), ((558, 1050), 14)]:
            exercise(tmp, *case)
