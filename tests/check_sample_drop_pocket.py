"""Only the most recently previewed sample destination may receive a drop."""
from tempfile import TemporaryDirectory
from unittest.mock import patch

import check_global_search as host
from check_single import HOST


def exercise(tmp, size, ratio):
    platform = "macOS-arm64" if ratio == 2 else "Other"
    mock = HOST + f"""
function reaper.GetOS() return "{platform}" end
local init=gfx.init
function gfx.init(...) init(...);gfx.ext_retina={ratio} end
"""
    pixels = tuple(v * ratio for v in size)
    with patch.object(host, "MOCK", mock):
        p, h, step, point, click, _, key, _ = host.make_preview(tmp, pixels, single_page=True)
    w, fit = h.work, h.fit
    if size[1] <= 350:
        fit.setFocus(fit, True)
    step()
    step()
    assert (fit.ww, fit.hh, fit.ratio) == (*pixels, ratio)

    def center(label):
        for b in w.rackText.values():
            if b[1] == label:
                return b[2]+b[4]/2, b[3]+b[5]/2
        raise AssertionError((size, ratio, label, [b[1] for b in w.rackText.values()]))

    def tap(label):
        click(*center(label))
        step()

    tap("SAMPLES")
    tap("BASKET 0")
    if not any(b[1].endswith(".wav") for b in w.rackText.values()):
        tap(">")
    tray = w.pageStates.BASKET
    slot = point(tray.geom.x+20, tray.geom.y+tray.geom.h/2)

    def carry():
        name = next(b[1] for b in w.rackText.values() if b[1].endswith(".wav"))
        src = point(*center(name))
        step(*src, 1)
        assert w.cargo and w.cargo.kind == "SAMPLE"
        step(src[0]+20*ratio, src[1], 1)
        first = point(*center("01   Kick In"))
        second = point(*center("02   Snare Top"))
        step(*first, 1)
        assert w.dropRow.IP_TRACKNUMBER == 1
        return first, second

    def cancel_at(xy):
        step(*xy)
        step()
        assert not w.cargo and not h.itemCount and not tray.count, (size, ratio, w.msg)

    # Moving to a neighbouring track only in the release frame is too late.
    first, second = carry()
    cancel_at(second)
    # Crossing a tray slot must retire the earlier track, even when the
    # release is back on exactly the same track as before.
    first, second = carry()
    step(*slot, 1)
    assert w.cargo.keepSlot == 1 and not w.dropRow
    cancel_at(first)
    # One held frame on the final destination is enough, even after a slot.
    first, second = carry()
    step(*slot, 1)
    step(*second, 1)
    assert w.dropRow.IP_TRACKNUMBER == 2 and not h.itemCount
    assert not w.ghostActive
    assert any(a[1] == "INSERT  TR 02" for a in w.rackText.values())
    step(*second)
    step()
    assert not w.cargo and not tray.count
    assert h.itemCount == 1 and h.item.track == 2
    assert w.dropResult.title == "INSERTED  TR 02"
    print("OK: SAMPLES track / tray / track release guard", size, ratio)

    if size != (340, 250):
        return
    key(ord("/"))
    for c in "kick":
        key(ord(c))
    host.settle(step, w)
    s = w.pageStates.GLOBAL_SEARCH
    group = s.hits.groups.SAMPLES
    click(group.x+group.w/2, group.y+group.h/2)
    step()
    result = s.hits.rows[1]
    # The right edge of the file name lies just left of the temporary
    # slot. At 2x a 12-pixel wobble enters it but must not arm a write.
    x, y = point(result.keep.x-8, result.row.y+result.row.h/2)
    dest = (x+16*ratio, y)
    step(x, y, 1)
    step(x+6*ratio, y, 1)
    assert w.cargo and w.cargo.findRow and w.cargo.moved and not w.cargo.keepSlot
    step(*dest)
    step()
    assert not w.cargo and not tray.count and h.itemCount == 1 and not w.playingFile
    # Prove the very same release coordinate is a real, empty slot.
    step(x, y, 1)
    step(*dest, 1)
    assert w.cargo.keepSlot == 1
    step(*dest)
    step()
    assert tray.count == 1 and tray.slots[1].path == result.path and h.itemCount == 1
    print("OK: FIND ALL slot wobble and explicit placement", size, ratio)


if __name__ == "__main__":
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for size in ((340, 250), (558, 250), (380, 720)):
            for ratio in (1, 2):
                exercise(tmp, size, ratio)
