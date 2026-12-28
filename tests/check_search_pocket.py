"""FIND ALL scopes must keep drawing, scrolling and gestures on the same row."""
from tempfile import TemporaryDirectory

from check_global_search import make_preview, settle


DOWN, UP = 1685026670, 30064


def exercise(tmp, size, *, overflow=False):
    p, h, step, point, click, _, key, wheel = make_preview(tmp, size, single_page=True)
    h.bigFiles = 201 if overflow else 20
    p.rt.execute('H.fx[#H.fx+1]={"VST: Kick EQ (Maker)","kickeq.dll"}')
    w, fit = h.work, h.fit
    if size[1] <= 350:
        fit.setFocus(fit, True)
    step()
    step()
    key(ord("/"))
    s = w.pageStates.GLOBAL_SEARCH
    for c in "kick":
        key(ord(c))
    settle(step, w)
    for _ in range(40):
        step()
        if s.scan and s.scan.complete and not s.sampleNote:
            break
    assert s.scan.complete and not s.sampleNote
    counts = {"TRACKS": 2, "FX": 1, "SAMPLES": h.bigFiles+4}

    def tap(box):
        click(box.x+box.w/2, box.y+box.h/2)
        step()

    def scope(name):
        tap(s.hits.groups[name])
        assert s.group == (None if name == "ALL" else name)
        assert s.offset == 0 and not s.pick
        if name == "ALL":
            assert dict(s.drawn.groups) == counts
            lines = [s.lines[i] for i in range(1, len(s.lines)+1)]
            assert [line.key for line in lines if line.header] == list(counts)
        else:
            assert dict(s.drawn.groups) == {name: counts[name]}
            assert f"{name} {counts[name]}" in [b[1] for b in w.rackText.values()]

    def body(index):
        b = s.hits.rows[index].row
        return point(b.x+55, b.y+b.h/2)

    def check_picked(i):
        assert s.pick == i and s.offset < s.flat[i].line <= s.offset+s.visRows
        assert s.hits.rows[i].path == s.flat[i].path

    scope("SAMPLES")
    if overflow:
        assert s.lines[1].header and s.lines[1].shown == 200
        assert s.flat[1].line == 2 and len(s.lines) == 201
        assert any("(+5 MORE)" in b[1] for b in w.rackText.values())
        return
    assert s.flat[1].line == 1 and len(s.lines) == counts["SAMPLES"]
    assert s.hits.rows[1].row.y == s.hits.list.y
    assert len(s.hits.rows) == s.visRows
    if size[1] == 250:
        assert s.visRows >= (4 if size[0] == 340 else 3)

    pick = s.visRows+2
    for _ in range(pick):
        key(DOWN)
    check_picked(pick)
    # The index can change status after a cached search has finished.
    first = s.hits.rows[s.offset+1].path
    for limited in (True, False):
        w.sampleIdx.idx.limited = limited
        step()
        assert bool(s.lines[1].header) == limited
        if limited:
            assert s.lines[1].note == "LIMITED ROWS"
        check_picked(pick)
        assert s.lines[s.offset+1].row.path == first
    if size == (340, 250):
        # At this height the tabs disappear. The header owns the count again.
        for height in (180, 250):
            p.resize(340, height)
            step()
            step()
            assert bool(s.hits.groups) == (height == 250)
            assert bool(s.lines[1].header) == (height == 180)
            check_picked(pick)
    key(UP)
    check_picked(pick-1)
    key(13)
    assert h.listening == s.flat[pick-1].path
    tap(s.hits.rows[pick-1].button)
    assert not h.listening
    box = s.hits.list
    wheel(12000, box.x+15, box.y+12)
    assert s.offset == 0 and not s.pick
    click(box.x+box.w-6, box.y+box.h-2)
    step()
    last = len(s.flat)
    assert s.offset == last-s.visRows and s.hits.rows[last]
    tap(s.hits.rows[last].button)
    assert h.listening == s.flat[last].path
    scope("ALL")
    assert not h.listening

    scope("TRACKS")
    assert s.flat[1].line == 1 and s.flat[2].line == 2
    tap(s.hits.rows[2].button)
    assert h.sel == 6
    tap(s.hits.rows[1].button)
    assert h.sel == 1
    scope("FX")
    assert len(s.lines) == 1 and s.flat[1].line == 1
    step(*body(1), 1)
    step(*point(65, 325), 1)
    dst = next(b for b in w.rackText.values() if b[1] == "02   Snare Top")
    xy = point(dst[2]+dst[4]/2, dst[3]+dst[5]/2)
    step(*xy, 1)
    assert w.cargo.moved and not h.addsCount
    step(*xy)
    step()
    assert not w.cargo and h.addsCount == 1 and h.added[1].track.ID == "tr2"
    assert h.sel == 1 and s.open

    # Retyping in the same scope must clear stale hits and restore row one.
    scope("SAMPLES")
    key(ord("x"))
    step()
    assert s.group == "SAMPLES" and not len(s.lines) and not s.hits.rows[1]
    assert "SAMPLES 0" in [b[1] for b in w.rackText.values()]
    key(8)
    assert s.query == ""
    for c in "kick":
        key(ord(c))
    step()
    assert s.query == "kick" and s.flat[1].line == 1
    xy = body(1)
    step(*xy, 1)
    step(*xy)
    assert h.listening == s.flat[1].path
    tap(s.hits.rows[1].button)
    # A release far from the name without an intervening hover is no click.
    starts = h.starts
    step(*body(1), 1)
    step(*point(280, 330))
    step()
    assert not w.cargo and not h.listening and h.starts == starts
    assert not w.projectBasket(w).count
    print("OK: FIND ALL scopes, live status, counts, arrows, scrollbar and drag", size)


if __name__ == "__main__":
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for size in ((340, 250), (558, 250), (380, 720)):
            exercise(tmp, size)
        exercise(tmp, (340, 250), overflow=True)
