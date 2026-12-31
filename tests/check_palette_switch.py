"""Exercise the top-bar palette switch through the assembled deck's hit areas."""
from tempfile import TemporaryDirectory
from unittest.mock import patch

import check_global_search as host
from check_single import HOST

MOCK = HOST + """
H.theme="MarinePocketStage_Night.ReaperThemeZip"
H.menuCalls,H.opens=0,0
function reaper.GetLastColorThemeFile() return H.theme end
function gfx.showmenu(menu)
  H.picker=menu
  H.menuCalls=H.menuCalls+1
  if H.startRecording then H.ps=4 end
  return H.choice
end
function reaper.OpenColorThemeFile(path)
  H.opens=H.opens+1
  H.theme=path
end
function reaper.file_exists(path)
  return not (H.missing and path:find("_Blue.ReaperThemeZip",1,true))
end
function reaper.MB(msg) H.warning=msg end
"""


def exercise(tmp, size):
    with patch.object(host, "MOCK", MOCK):
        _, h, step, point, *_ = host.make_preview(tmp, size, single_page=True)
    step(dt=.4)
    step(dt=.4)

    def hit(button, choice=0):
        h.choice = choice
        pos = point(715+h.fit.extra, 13)
        for cap in (0, button, button, 0):
            step(*pos, cap)
        step(dt=.4)
        step(dt=.4)

    def check(suffix, opens, menus):
        assert h.theme.endswith("MarinePocketStage" + suffix + ".ReaperThemeZip"), h.theme
        assert (h.opens, h.menuCalls) == (opens, menus), (size, h.opens, h.menuCalls)

    hit(2, 3)
    assert "!午夜" in h.picker and h.picker.count("|") == 2
    check("_Blue", 1, 1)
    hit(2)  # Cancel
    hit(2, 3)  # Already active
    assert "!澄澈午夜蓝" in h.picker
    check("_Blue", 1, 3)
    hit(1)
    check("", 2, 3)
    hit(1)
    check("_Blue", 3, 3)
    hit(2, 2)
    hit(1)
    hit(1)
    check("_Night", 6, 4)
    h.ps = 4
    hit(1)
    hit(2, 3)
    h.ps = 0
    hit(3, 3)
    check("_Night", 6, 4)
    h.startRecording = True  # Start recording while the menu is open
    hit(2, 3)
    check("_Night", 6, 5)
    h.startRecording, h.ps, h.missing = False, 0, True
    hit(2, 3)
    assert h.warning and "ColorThemes" in h.warning
    check("_Night", 6, 6)
    h.missing = False
    hit(2, 1)
    check("", 7, 7)
    hit(2, 3)
    hit(1)
    h.missing = True
    hit(1)  # Missing preferred blue falls back to midnight
    check("_Night", 10, 8)
    print("PASS palettes, remember last dark, cancel, recording, missing file", size)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for size in ((340, 640), (380, 720), (960, 548)):
            exercise(tmp, size)
