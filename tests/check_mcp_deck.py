"""Exercise the optional MCP title key with the deck's actual layout and hit testing."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import gfx_preview as gfx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel

MOCK = """
local r=reaper
local ids={READ=53000,EXAMPLE=53001,STATUS=53002,REVIEW=53003,AUTO=53004}
if H.folders then
  ids.SAMPLE_FOLDER=53005;ids.SAMPLE_STOP=53006
  function r.MarineRead_Replay(choice)
    if choice=="" then return H.gallery or "" end
    H.played=choice
    return H.response or "ok"
  end
end
H.mode=1
H.theme="MarinePocketStage_Night.ReaperThemeZip"
function r.GetLastColorThemeFile() return H.theme end
function r.NamedCommandLookup(s) return ids[s:match("^_MARINE_MCP_(.+)$")] or 0 end
function r.GetToggleCommandState(id)
  if id==ids.SAMPLE_FOLDER then return H.shared and 1 or 0 end
  if id==ids.AUTO and H.mode==5 then return -1 end
  if id==ids.READ and H.mode==2 or id==ids.REVIEW and H.mode>=3 or id==ids.AUTO and H.mode==4 then return 1 end
  return 0
end
function r.Main_OnCommand(id)
  H.action=id
  if id==ids.AUTO then H.mode=H.mode==4 and 3 or 4
  elseif id==ids.REVIEW or id==ids.READ then H.mode=H.mode~=1 and 1 or id==ids.READ and 2 or 3 end
end
function gfx.showmenu(text) H.menu=text;return H.choice or 0 end
"""


def exercise(script, size, enabled=True, wheel=False, folders=False):
    config = MOCK if enabled else MOCK + "reaper.NamedCommandLookup=nil"
    if folders:
        config = "H.folders=true\n" + config
    if wheel:
        config += "function reaper.MarineDeck_Wheel(mode) return mode end"
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA+config):
        panel = gfx.PanelPreview(str(script), scale=1, dock_size=size, auto_dock=False)
    h = panel.H
    fit = h.fit
    panel.step(.3)
    assert bool(fit.mcp) == enabled
    x = 531+fit.extra if size else (136 if wheel else 213)
    mx, my = fit.point(fit, x+32, 13)
    if not enabled:
        panel.click(mx, my)
        assert not h.menu
        return
    edge = fit.point(fit, x+67, 13)[0]
    assert 0 < mx < edge < fit.point(fit, x+77, 13)[0]

    def pick(choice, expected):
        h.choice = choice
        panel.click(mx, my)
        panel.step(.3)
        assert h.menu and "获取 WAV" in h.menu and not h.err, (size, h.err)
        assert h.mode == fit.mcpMode == expected, (size, choice, h.mode, fit.mcpMode)

    pick(0, 1)
    pick(4, 4)
    assert "!OFF" in h.menu
    pick(4, 4)
    assert "!AUTO" in h.menu
    pick(3, 3)
    pick(2, 2)
    pick(4, 4)
    pick(5, 4)
    assert h.action == 53002
    pick(6, 4)
    assert h.action == 53001
    pick(7, 4)
    if folders:
        assert h.action == 53005 and "选择额外采样目录" in h.menu
        pick(8, 4)
        assert h.action == 53005 and "#停止共享额外采样目录" in h.menu
        h.shared = True  # Test only the menu state reported by a host.
        pick(8, 4)
        assert h.action == 53006 and "查看或更换额外采样目录" in h.menu
        h.gallery = "9.2 post_fx 500 2500 project -14"
        pick(0, 4)
        assert "500–3000 ms" in h.menu and "监听 -1.4 dB" in h.menu and not h.played
        for row, choice in ((10, "0"), (11, "1"), (12, "2"), (13, "stop")):
            pick(row, 4)
            assert h.played == "9.2 " + choice and h.action == 53006
        h.response = "changed"  # Popup was open across a task switch.
        h.gallery = "10.20 post_fader 0 4000 in_mix -33"
        pick(30, 4)
        assert "IN MIX B" in h.menu and "播放第 20 轮" in h.menu and h.played == "10.20 20"
        h.gallery = ""
        pick(11, 4)
        assert "回听" not in h.menu and h.played == "10.20 20" and h.action == 53006
    else:
        assert h.action == 53001 and "仅支持 Media" in h.menu
    h.mode = 5
    previous = h.action
    pick(7, 5)
    assert h.action == previous
    pick(3, 3)
    pick(1, 1)
    previous = h.action
    pick(7, 1)
    assert h.action == previous
    print(size, "MCP states, menu mapping, reconnect and hit bounds OK")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / build_panel.SCRIPT
        entry = "last_draw = reaper.time_precise()\nloop()"
        script.write_text(build_panel.assemble().replace(entry, "_G.H.fit=fit\n"+entry), "utf8")
        for shape in [None, (340, 720), (380, 720), (672, 410), (799, 400), (912, 480), (926, 260), (1894, 815)]:
            exercise(script, shape)
        exercise(script, None, wheel=True)
        exercise(script, (926, 260), False)
        exercise(script, (926, 260), folders=True)
        exercise(script, (340, 720), folders=True)
