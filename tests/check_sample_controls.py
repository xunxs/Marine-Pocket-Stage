"""Preview-only gain in SAMPLES, exercised through physical pointer events."""
from tempfile import TemporaryDirectory
from unittest.mock import patch

import check_global_search as host
from check_single import HOST


def exercise(tmp, size, ratio, compact=False):
    platform = "macOS-arm64" if ratio == 2 else "Other"
    mock = HOST + f"""
function reaper.GetOS() return "{platform}" end
local init=gfx.init
function gfx.init(...) init(...);gfx.ext_retina={ratio} end
local preview=reaper.MarineDeck_Audition
function reaper.MarineDeck_Audition(path,gain,ms,auto)
  if ms==-3 then H.gains=(H.gains or 0)+1;H.gain=gain end
  if ms==-1 and H.listening then H.cue=H.cue+5 end
  return preview(path,gain,ms,auto)
end
"""
    pixels = tuple(v * ratio for v in size)
    with patch.object(host, "MOCK", mock):
        p, h, step, point, click, right, _, wheel = host.make_preview(tmp, pixels, single_page=True)
    w, fit = h.work, h.fit
    if size[1] <= 350:
        fit.setFocus(fit, True)
    step()
    step()

    def box(name):
        return next(b for b in w.rackText.values() if b[1] == name)

    for name in ("SAMPLES", "Kick0001.wav"):
        b = box(name)
        click(b[2]+b[4]/2, b[3]+b[5]/2)
        step()
    path = w.playingFile
    assert path and h.starts == 1
    w.setListen(w, -49, True)
    if compact:
        w.singlePage, w.sampleWide, w.rackNext = False, False, None
    step(dt=.4)
    assert h.gain == -49 and h.prefs.auditionGain == "-49"
    if compact:
        assert w.waveHeight >= 64
        left = w.sampleLeft + 34
        width = min(w.sampleRight-w.sampleLeft-131, 260)
        y = w.waveY + w.waveHeight - 11
        thumb = left
    else:
        vol = box("VOL")
        left, y = vol[2]+40, vol[3]+vol[5]/2
        width = box("MUTE")[2]-left-3
        thumb = left+3  # the drawn grip is inset at both ends
    grip, mid = point(thumb, y), point(left+width/2, y)
    calls = h.gains
    step(*grip, 1)
    step(*grip)
    assert w.listenDB == -49 and h.gains == calls, (size, w.listenDB)

    for reason in ("escape", "outside", "right", "blur"):
        step(*grip, 1)
        step(*mid, 1)
        assert -36 < w.listenDB < -26 and h.gain == w.listenDB, (size, w.listenDB)
        step(*mid, 1, dt=.4)
        assert h.prefs.auditionGain == "-49"
        if reason == "blur":
            h.flags = 1
        step(*(mid if reason != "outside" else (pixels[0]+5, mid[1])),
             3 if reason == "right" else 1, 27 if reason == "escape" else 0)
        h.flags = 7
        assert not w.listenDrag and h.gain == w.listenDB == -49, (reason, w.listenDB)
        step(*mid, 1)
        step(*mid)
        assert h.gain == -49 and h.starts == 1 and w.playingFile == path
        assert w.fileOpen and not w.cargo and not h.itemCount

    # Movement may only arrive on mouse-up. A click on the rail still jumps,
    # including the top end, and wheel/reset preserve the preview stream.
    step(*grip, 1)
    step(*mid)
    assert -36 < w.listenDB < -26 and not w.listenDrag
    click(left+width, y)
    assert h.gain == -12
    wheel(-120, left+width, y)
    assert h.gain == -13
    right(left+width, y)
    assert h.gain == -18 and h.starts == 1 and w.playingFile == path
    # A change from another control wins. Cancellation cannot overwrite it.
    step(*mid, 1)
    assert w.listenDrag and w.listenDB < -18
    w.setListen(w, -24, True)
    step(*grip, 1, ch=27)
    step(*grip)
    assert not w.listenDrag and w.listenDB == h.gain == -24 and h.starts == 1
    # A resize and release can arrive together, before the next layout pass.
    step(*mid, 1)
    p.resize(pixels[0]+20*ratio, pixels[1]+5*ratio)
    step(*grip)
    assert not w.listenDrag and w.listenDB == -24
    # Leaving SAMPLES must stop the sound even after the fader had capture.
    w.showSamples(w, False)
    assert not w.playingFile and not h.listening
    print("OK preview gain, cancel, idle grab, release and wheel", size, ratio, compact)


if __name__ == "__main__":
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        exercise(tmp, (340, 250), 1)
        exercise(tmp, (380, 720), 2)
        exercise(tmp, (1280, 791), 1, compact=True)
