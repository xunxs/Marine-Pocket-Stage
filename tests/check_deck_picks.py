"""Single-page search rehearsal using the assembled panel and actual mouse gestures."""
from tempfile import TemporaryDirectory

from check_global_search import make_preview, settle


def run(tmp):
    preview, h, step, point, click, _, key, _ = make_preview(tmp, (1276, 360), single_page=True)
    h.bigFiles = 0
    w = h.work
    preview.rt.execute("""
    function reaper.AddMediaItemToTrack(tr) H.item={track=tr};return H.item end
    function reaper.AddTakeToMediaItem(item) return item end
    function reaper.SetMediaItemTake_Source(t,p) t.path=p;return true end
    function reaper.SetMediaItemInfo_Value(t,k,v) t[k]=v end
    function reaper.GetSetMediaItemTakeInfo_String() end
    function reaper.UpdateItemInProject() end
    """)

    def tap(b):
        click(b.x+b.w/2, b.y+b.h/2)
        step()

    def find(text, group):
        key(47)
        for letter in text:
            key(ord(letter))
        for _ in range(6):
            step()
        tap(s.hits.groups[group])
        step()

    def drag(index, x, y, before_release=None, cancel=0):
        b = s.hits.rows[index].row
        step(*point(b.x+68, b.y+b.h/2), 1)
        assert w.cargo and w.cargo.findRow
        step(*point(x, y), 1)
        step(*point(x, y), 1)
        assert w.cargo and w.cargo.moved
        assert not w.hint(w, "OLD ACTION", False, h.time)
        if before_release:
            before_release()
        step(*point(x, y), 0, cancel)
        step()
        assert not w.cargo and s.open

    step()
    step()
    key(47)
    s = w.pageStates.GLOBAL_SEARCH
    key(27)
    find("kick", "SAMPLES")
    assert s.sampleTotal >= 4
    paths = [s.flat[i].path for i in range(1, 5)]
    drag(1, 540, 344)
    assert h.ext.A["basket.1"] == paths[0], (w.msg, s.view.width, s.view.height)
    drag(2, 540, 344)
    assert h.ext.A["basket.1"] == paths[0] and not h.item
    tap(s.hits.rows[2].keep)
    assert h.ext.A["basket.2"] == paths[1] and h.starts == 0
    drag(1, 164, 357, cancel=27)
    assert not h.item
    drag(1, 164, 357, lambda: setattr(h.tracks[2], "ID", "changed"))
    assert not h.item
    h.tracks[2].ID = "tr2"
    drag(1, 164, 357, lambda: setattr(h, "ps", 4))
    assert not h.item
    h.ps = 0
    step()
    drag(3, 164, 357)
    assert h.item.track.ID == "tr2" and h.item.path == paths[2] and h.sel == 1
    assert h.starts == 0
    # Explicit one-pass preview. Progress is driven by the audio cursor,
    # never by a panel timer or the project's transport.
    tap(s.hits.player.run)
    assert h.listening == paths[0]
    h.cue = 260
    step()
    assert w.samplePos == 260 and h.starts == 1
    # The current result toggles stop. Moving to another result only
    # advertises play and must not interrupt the running list.
    for index, action in ((1, "STOP"), (2, "PLAY"), (1, "STOP")):
        row = s.hits.rows[index].row
        step(*point(row.x+68, row.y+row.h/2))
        assert w.hover.startswith(action) and s.hits.rows[1].button.label == "STOP"
        assert h.listening == paths[0] and h.starts == 1
    for i in range(1, len(paths)):
        h.cue = 500
        step()
        step()
        assert h.listening == paths[i] and h.starts == i+1
    h.cue = 500
    step()
    assert not h.listening and h.starts == len(paths)
    tap(s.hits.player.run)
    assert h.listening == paths[0]
    tap(s.hits.player.next)
    assert h.listening == paths[1] and w.syncPlaying.series
    h.cue = 500
    step()
    step()
    assert h.listening == paths[2]
    # The press coincides with a file ending. Keep what was on screen.
    h.cue = 500
    tap(s.hits.player.keep)
    assert h.ext.A["basket.3"] == paths[2]
    assert h.listening == paths[3]
    tap(s.hits.player.prev)
    assert h.listening == paths[2]
    tap(s.hits.player.run)
    assert not h.listening
    tap(s.hits.player.run)
    assert w.syncPlaying.series
    key(27)
    assert not h.listening and s.open

    # A late UI frame is harmless if the audio cursor moved. A stopped
    # device, on the other hand, can keep reporting the last valid block.
    tap(s.hits.player.run)
    current, starts = h.listening, h.starts
    h.cue = 139
    step()
    step(dt=.6)
    assert h.listening == current and w.samplePos == 139
    h.cue = 417
    step(dt=1.2)
    assert h.listening == current and w.samplePos == 417
    h.cue = 510
    step(dt=1.2)
    assert h.listening and h.listening != current and h.starts == starts+1
    h.cue = 417
    step()
    step(dt=1.2)
    assert not h.listening and not w.syncPlaying and h.starts == starts+1
    # Late audio after a stall must never restart the queue. Losing focus
    # on the final block also wins over natural advancement.
    h.cue = 510
    step()
    assert not h.listening and h.starts == starts+1
    tap(s.hits.player.run)
    assert w.syncPlaying.series
    flags = h.flags
    h.flags, h.cue = 5, 510  # Window open and visible, keyboard focus lost.
    step()
    h.flags = flags
    step()
    assert not h.listening and not w.syncPlaying and h.starts == starts+2

    # REAPER's inactive-device setting can suspend a valid preview. Hold
    # this same stream until the first real block, even when focus also
    # drops or the device reports "running" one frame before the cursor.
    preview.rt.execute("""
    H.running=1
    function reaper.Audio_IsRunning() return H.running end
    """)
    tap(s.hits.player.run)
    current, starts = h.listening, h.starts
    h.cue = 417
    step()
    h.flags = 5
    step()
    h.running = 0
    step()
    step(dt=1.45)
    assert h.listening == current and w.samplePos == 417 and h.starts == starts
    assert any(row[1] == "WAIT" for row in w.rackText.values())
    h.flags, h.running = flags, 1
    step()
    assert h.listening == current and h.starts == starts
    h.cue = 464
    step()
    assert w.samplePos == 464 and h.starts == starts
    assert all(row[1] != "WAIT" for row in w.rackText.values())
    h.cue = 510
    step()
    assert h.listening and h.listening != current and h.starts == starts+1
    # A suspended final block cannot start the next file. STOP wins even
    # when the device comes back on the same frame as the button press.
    h.running, h.cue = 0, 510
    step()
    step(dt=1.25)
    assert h.listening and h.starts == starts+1
    h.running = 1
    tap(s.hits.player.run)
    assert not h.listening and h.starts == starts+1

    # An offline device cannot keep a pending queue alive indefinitely.
    # An invalid preview and explicit cancellation remain immediate.
    for cancel in ("timeout", "lost", "escape", "record", "blur", "stop", "deadline"):
        tap(s.hits.player.run)
        starts = h.starts
        h.cue = 139
        step()
        h.running = 0
        step()
        step(dt=1.25)
        assert h.listening and w.syncPlaying.series
        if cancel == "timeout":
            step(dt=2)
            assert w.msg == "AUDIO TIMEOUT"
        elif cancel == "deadline":
            # A STOP press right as the deadline expires is never PLAY.
            b = s.hits.player.run
            step(*point(b.x+b.w/2, b.y+b.h/2), 1, dt=2)
            step()
        elif cancel == "lost":
            h.cue = -1
            step()
        elif cancel == "escape":
            key(27)
        elif cancel == "record":
            h.ps = 4
            step()
        elif cancel == "blur":
            h.flags, h.running = 5, 1
            step()
            step(dt=.25)
        else:
            tap(s.hits.player.run)
        assert not h.listening and not w.syncPlaying and s.open, cancel
        h.ps, h.flags, h.running, h.cue = 0, flags, 1, 510
        step()
        assert not h.listening and h.starts == starts, cancel

    tap(s.hits.player.run)
    h.ps = 4
    h.cue = 550
    step()
    assert not h.listening
    h.ps = 0
    step()
    tap(s.hits.player.run)
    h.running = 0
    step()
    step(dt=1.25)
    assert h.listening
    tap(s.hits.groups.ALL)
    h.running = 1
    step()
    assert not h.listening and not h.clicks[1]
    tap(s.hits.player.basket)
    assert not s.open and w.fileOpen and w.pageStates.BASKET.open and not h.listening
    find("reaeq", "FX")
    tap(s.hits.rows[1].row)
    assert s.pick == 1 and h.addsCount == 0
    drag(1, 640, 333)
    assert h.addsCount == 1 and h.tracks[1].fx == 1
    drag(1, 164, 357)
    assert h.addsCount == 2 and h.tracks[2].fx == 1 and h.sel == 1
    # A gap was visible on track 1. Do not retarget it when the selected
    # track changes before mouse-up.
    drag(1, 640, 333, lambda: setattr(h, "sel", 2))
    assert h.addsCount == 2

    # Once audio has moved, single previews retain their short stall guard. Project changes
    # discard a suspended run, even when switching back to the old tab.
    key(27)
    if s.open:
        key(27)
    find("kick", "SAMPLES")
    tap(s.hits.rows[1].button)
    assert h.listening and not w.syncPlaying.series
    h.cue = 139
    step()
    assert w.samplePos == 139
    h.running = 0
    step()
    step(dt=1.25)
    assert not h.listening
    h.running = 1
    tap(s.hits.player.run)
    starts = h.starts
    h.running = 0
    step()
    step(dt=1.25)
    assert h.listening and w.syncPlaying.series
    h.project = "B"
    step()
    assert not h.listening and not w.syncPlaying
    h.project, h.running, h.cue = "A", 1, 510
    step()
    assert not h.listening and h.starts == starts
    settle(step, w)
    w.sampleIndexClose(w)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        run(directory)
    print("deck picks OK")
