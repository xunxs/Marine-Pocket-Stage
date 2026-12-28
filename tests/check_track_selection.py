"""Exercise selection, inline search and temporary solo on the assembled deck."""
from tempfile import TemporaryDirectory

from check_global_search import make_preview


DOWN, ENTER, ESC = 1685026670, 13, 27


def exercise(tmp, size):
    p, h, step, point, click, _, key, _ = make_preview(tmp, size, single_page=True)
    w, fit = h.work, h.fit
    p.rt.execute("""
        H.bigFiles=0
        H.tracks[1].name,H.tracks[3].name,H.tracks[5].name="Mix A","Mix B","Mix C"
        H.tracks[1].level,H.tracks[3].level,H.tracks[5].level=.6,.2,.9
        function reaper.Track_GetPeakInfo(t) return t.level or 0 end
        function reaper.GetGlobalAutomationOverride() return H.override or -1 end
        local write=reaper.SetMediaTrackInfo_Value
        function reaper.SetMediaTrackInfo_Value(t,k,v)
          if k=="I_SOLO" and H.refuse==t.ID then
            H.refusals=(H.refusals or 0)+1
            if H.once then H.refuse=nil end
            if H.takeover then t.I_SOLO=H.takeover end
            return false
          end
          return write(t,k,v)
        end
    """)
    if size[1] <= 350:
        fit.setFocus(fit, True)
    step()
    step()

    def center(text, index=0):
        b = [b for b in w.rackText.values() if b[1] == text][index]
        return b[2]+b[4]/2, b[3]+b[5]/2

    def tap(text, cap=1):
        click(*center(text), cap)
        step()

    tap("TRACKS")
    s = w.pageStates.TRACK_FINDER
    tap("Find tracks or #...")
    for ch in "mix":
        key(ord(ch))
    step()
    assert [r.id for r in s.rows.values()] == ["tr1", "tr3", "tr5"]
    for target in ("Mix C", "05"):
        tap("Mix A")
        tap(target, 9)
        assert set(h.selection) == {1, 3, 5} and w.target(w).ID == "tr5"
    # HOT sorts on peak, so 05 through 01 must exclude both 03 and all
    # the invisible tracks between them in project order.
    tap("HOT")
    assert [r.id for r in s.rows.values()] == ["tr5", "tr1", "tr3"]
    for target in ("Mix A", "01"):
        tap("Mix C")
        tap(target, 9)
        assert set(h.selection) == {5, 1} and w.target(w).ID == "tr1"
    tap("Mix C")
    xy = point(*center("03"))
    step(*xy, 9)
    assert w.cargo and not w.cargo.moved
    # Another controller changes the anchor during a stationary press.
    p.rt.execute("reaper.SetOnlyTrackSelected(H.tracks[1])")
    step(*xy)
    step()
    assert not w.cargo and set(h.selection) == {1}
    step(*xy, 9)
    # A refreshed snapshot reorders the tracks while the pointer is down.
    p.rt.execute("local s=H.work.pageStates.TRACK_FINDER; s.rows[1],s.rows[2]=s.rows[2],s.rows[1]")
    step(*xy)
    step()
    assert not w.cargo and set(h.selection) == {1}
    tap("ALL")
    for exit_mode in ("escape", "blur", "enter"):
        tap("mix")
        key(DOWN)
        key(DOWN)
        assert w.search and s.pick == 2 and h.sel == 1
        if exit_mode == "blur":
            h.flags = 1
            step()
            h.flags = 7
        else:
            key(ESC if exit_mode == "escape" else ENTER)
        step()
        assert not w.search and not s.pick and s.query == "mix"
        assert set(h.selection) == ({3} if exit_mode == "enter" else {1})
    tap("mix")
    key(DOWN)
    w.pin(w, h.tracks[3])
    key(ENTER)
    step()
    assert h.sel == 3 and w.msg == "UNPIN TO SWITCH"
    tap("RESET")
    tap(">")
    tap(">")
    tap("HOLD")
    at = s.offsets[1]
    assert at > 0 and s.hold
    h.text = "5"
    tap("GO")
    assert s.hold and s.offsets[1] == at and h.sel == 3 and w.msg == "UNPIN TO SWITCH"
    p.rt.execute("""
        H.priorCount,H.priorInfo=reaper.GetTrackNumSends,reaper.GetTrackSendInfo_Value
        function reaper.GetTrackNumSends(t,k) return k==-1 and 1 or 0 end
        function reaper.GetTrackSendInfo_Value(t,k,i,key) return key=="P_SRCTRACK" and H.tracks[1] or 0 end
    """)
    h.choice, w.msg = 2, None
    tap("I/O")
    assert s.hold and s.offsets[1] == at and h.sel == 3 and w.msg == "UNPIN TO SWITCH"
    p.rt.execute("H.choice=0;reaper.GetTrackNumSends,reaper.GetTrackSendInfo_Value=H.priorCount,H.priorInfo")
    w.pin(w, h.tracks[3])
    tap("RESET")
    tap("Find tracks or #...")
    for ch in "mix":
        key(ord(ch))
    key(ESC)
    step()
    assert not h.writes

    # Check the entire solo set before making even a momentary change.
    phones = point(*center("", 1))
    a, b, c = (h.tracks[i] for i in (1, 3, 5))
    a.I_SOLO, c.I_SOLO = 1, 5
    # A simultaneous secondary press cancels before the solo set is touched.
    for cap in (3, 1, 0):
        step(*phones, cap)
        assert not w.audition and not h.writes
        assert (a.I_SOLO, b.I_SOLO, c.I_SOLO) == (1, 0, 5)
    a.I_AUTOMODE = 3
    step(*phones, 1)
    assert not w.audition and not h.writes and w.msg == "AUTOMATION WRITE"
    step(*phones)
    a.I_AUTOMODE = 0
    h.refuse = "tr1"  # A failed second write must restore the first one.
    step(*phones, 1)
    assert not w.audition and (a.I_SOLO, b.I_SOLO, c.I_SOLO) == (1, 0, 5)
    assert w.msg == "SOLO UNAVAILABLE"
    step(*phones)
    h.refuse = None
    step(*phones, 1)
    assert w.audition and (a.I_SOLO, b.I_SOLO, c.I_SOLO) == (0, 2, 5)
    h.override = 2
    step(*phones, 1)
    assert not w.audition and (a.I_SOLO, b.I_SOLO, c.I_SOLO) == (1, 0, 5)
    step(*phones)
    h.override = -1
    step(*phones, 1)
    assert w.audition
    a.I_SOLO = 2  # Preserve the external edit and restore only our own change.
    step(*phones, 1)
    assert not w.audition and (a.I_SOLO, b.I_SOLO, c.I_SOLO) == (2, 0, 5)
    step(*phones)
    b.I_SOLO = 1
    step(*phones, 1)
    assert w.audition and (a.I_SOLO, b.I_SOLO) == (0, 1)
    b.I_SOLO = 0
    step(*phones, 1)
    assert not w.audition and (a.I_SOLO, b.I_SOLO) == (2, 0)
    step(*phones)

    # A release can be the final tick before closing. Retry one refusal
    # immediately, without overriding an external solo change on that track.
    for refused, once, takeover, expected in [
            ("tr1", True, None, (2, 0)), ("tr3", True, None, (2, 0)),
            ("tr3", False, 1, (2, 1)), ("tr3", False, None, (2, 2))]:
        a.I_SOLO, b.I_SOLO = 2, 0
        step(*phones, 1)
        assert w.audition and (a.I_SOLO, b.I_SOLO) == (0, 2)
        h.refuse, h.once, h.takeover, h.refusals = refused, once, takeover, 0
        step(*phones)
        assert not w.audition and (a.I_SOLO, b.I_SOLO) == expected
        assert h.refusals == (2 if not once and not takeover else 1)
        if not once and not takeover:
            assert w.msg == "CHECK SOLO"
        h.refuse, h.takeover = None, None

    a.I_SOLO, b.I_SOLO = 0, 0
    # A press must not follow the list as a wheel notch or an external
    # folder fold replaces the row originally visible at these coordinates.
    for action in ("wheel", "number", "fold"):
        tap("RESET")
        a.I_FOLDERDEPTH, h.tracks[4].I_FOLDERDEPTH = 1, -1
        h.version += 1
        step()
        assert s.offsets[1] == 0 and s.rows[2].id == "tr2"
        xy = point(*center("02")) if action == "number" else point(*center("", 1))
        if action == "fold":
            a.I_FOLDERCOMPACT = 2
            h.version += 1
        else:
            p.rt.globals().gfx.mouse_wheel = -120
        before = h.writes
        step(*xy, 1)
        assert s.rows[s.offsets[1]+2].id != "tr2"
        assert not w.cargo and not w.audition and h.writes == before
        step(*xy, 1)
        step(*xy)
        assert not w.cargo and not w.audition and h.writes == before and h.sel == 3
        step()
        # A fresh click on the newly displayed row still works.
        step(*xy, 1)
        if action == "number":
            assert w.cargo and w.cargo.src.ID == s.rows[s.offsets[1]+2].id
        else:
            assert w.audition and w.audition.track.id == s.rows[s.offsets[1]+2].id
        step(*xy)
    print("OK: TRACKS filtered ranges, HOT order, preselection and solo guards", size)


def columns(tmp):
    p, h, step, point, click, _, key, _ = make_preview(tmp, (1280, 791))
    step()
    step()
    state = h.work.pageStates.TRACKS
    click(101, 275)  # FIND
    for ch in "kick":
        key(ord(ch))
    key(DOWN)
    key(DOWN)
    assert state.pick == 2 and h.sel == 1
    key(ENTER)
    step()
    assert state.query == "kick" and not state.pick and h.sel == 6
    click(93, 318)
    click(30, 339, 9)
    assert set(h.selection) == {1, 6}
    # A filter update cannot redirect a still-held number press.
    click(93, 318)
    xy = point(30, 339)
    step(*xy, 9)
    assert h.work.cargo and not h.work.cargo.moved
    h.work.setQuery(h.work, "snare")
    step(*xy)
    assert set(h.selection) == {1} and not h.work.cargo and not h.writes
    h.work.setQuery(h.work, "")
    step()
    p.rt.globals().gfx.mouse_wheel = -120
    step(*xy, 1)
    assert h.work.offsets[1] > 0 and not h.work.cargo
    step(*xy)
    assert set(h.selection) == {1} and not h.writes
    print("OK: TRACKS column selection and stale press cancellation")


if __name__ == "__main__":
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for size in ((340, 250), (380, 720)):
            exercise(tmp, size)
        columns(tmp)
