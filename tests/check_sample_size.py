"""Check SAMPLES size keys and the fonts that actually reach gfx, using a fake library."""
from tempfile import TemporaryDirectory
from unittest.mock import patch

import check_global_search as host
from check_single import HOST


MOCK = HOST + r"""
H.prefs.sampleSize="2"
H.sizeWrites=0
local save=reaper.SetExtState
function reaper.SetExtState(ns,k,v,permanent)
  if k=="sampleSize" then
    assert(ns=="MarinePocketStage4" and permanent)
    H.sizeWrites=H.sizeWrites+1
  end
  return save(ns,k,v,permanent)
end
local setfont,drawstr=gfx.setfont,gfx.drawstr
local fonts,current={}
function gfx.setfont(id,font,px,...)
  if px then fonts[id]=px end
  current=fonts[id]
  return setfont(id,font,px,...)
end
function gfx.drawstr(text,...)
  if text=="Drums" then H.px=current end
  return drawstr(text,...)
end
"""


def exercise(tmp, size, scale=1):
    mock = MOCK
    if scale > 1:
        mock += f"""
function reaper.GetOS() return "macOS-arm64" end
local init=gfx.init
function gfx.init(...) init(...); gfx.ext_retina={scale} end
"""
    with patch.object(host, "MOCK", mock):
        _, h, step, _, click, *_ = host.make_preview(tmp, tuple(x*scale for x in size), single_page=True)
    w = h.work

    def box(text):
        labels = [row for row in w.rackText.values() if row[1] == text]
        assert len(labels) == 1, (text, size, len(labels))
        return tuple(labels[0][i] for i in range(2, 6))

    def tap(text, button=1):
        x, y, width, height = box(text)
        h.px = None
        click(x + width/2, y + height/2, button)
        step(dt=.35)

    step(dt=.35)
    tap("SAMPLES")
    top = w.sampleTop
    minus, plus = box("A-"), box("A+")
    assert minus[0] + minus[2] < plus[0]
    tap("A-")
    fonts = []
    for level in range(1, 5):
        assert w.sampleSize == level and w.sampleTop == top and w.sampleRows > 0
        assert (box("A-"), box("A+")) == (minus, plus)
        assert h.px, (size, level)
        fonts.append(h.px)
        tap("A+")
    assert all(a < b for a, b in zip(fonts, fonts[1:])), fonts
    assert h.sizeWrites == 4 and w.sampleSize == 4
    tap("A-", 2)
    assert w.sampleSize == 2 and h.sizeWrites == 5
    tap("...")
    assert w.sampleTools and box("A+") == plus
    tap("A+")
    assert w.sampleSize == 3 and box("SIZE 3/4")
    tap("A+", 2)
    assert w.sampleSize == 2 and not h.starts
    print("PASS SAMPLES portrait fonts, limits and reset", size, scale, fonts)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        exercise(tmp, (340, 390))
        exercise(tmp, (380, 720))
        exercise(tmp, (380, 720), 2)
        exercise(tmp, (693, 2024))
