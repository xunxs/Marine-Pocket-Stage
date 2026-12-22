"""Assemble extra tools in a temporary tree, then exercise the actual action."""
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

# Every module deliberately reuses the same private names. Only tests see _G.H.
TOOL = """
local id = "EXTRA"
local function draw(self,state,c)
  if not c:begin(100) then return end
  _G.H.tool=id
  if self:key(c.x+8,c.top,50,18,"CLICK","normal")==1 then ui.hit(self,id,2) end
end
ui.register{
  id=id,title=id,slot="tools",draw=draw,
  state=function() return {value=0} end,
  hit=function(self,state,delta) state.value=state.value+delta end,
  key=function(self,state,ch)
    if ch~=65 then return false end
    ui.hit(self,id,1)
    return true
  end,
}
"""
TAB = """
local id="DEMO"
ui.register{
  id=id,title=id,
  draw=function(self,state,ctx) _G.H.tab=id end,
  key=function(self,state,ch) return ch==66 end,
}
"""
PROBE = """
-- Verify malformed definitions are rejected before they affect the menu.
local function rejected(spec)
  assert(not pcall(ui.register,spec))
end
local noop=function() end
rejected{id="VU",title="Duplicate",draw=noop}
rejected{id="?",title="Invalid",draw=noop}
rejected{id="BAD",title="Missing draw"}
rejected{id="BAD",title="Bad callback",draw=noop,key=true}
rejected{id="BAD",title="Unknown slot",draw=noop,slot="unknown"}
assert(not ui.byId.BAD)
assert(#ui.tabs==16 and #ui.tools==3)
assert(not pcall(work.pageState,work,"MISSING"))
_G.H.work,_G.H.fit=work,fit
"""
MOCK = """
_G.H.project="A"
function reaper.EnumProjects() return _G.H.project end
function reaper.CountTracks() return 100 end
function gfx.showmenu(options) _G.H.menu=options;return _G.H.choice or 0 end
"""


def check(root):
    src = root / "panel"
    shutil.copytree(build_panel.SRC, src)
    pages = src / "pages"
    for name in ("EXTRA", "OTHER"):
        (pages / (name + ".lua")).write_text(TOOL.replace("EXTRA", name), encoding="utf-8")
    for i in range(10):
        (pages / f"extra_{i}.lua").write_text(TAB.replace("DEMO", f"DEMO{i}"), encoding="utf-8")
    (pages / "zz_checks.lua").write_text(PROBE, encoding="utf-8")
    with patch.object(build_panel, "SRC", src):
        code = build_panel.assemble()
        assert code == build_panel.assemble()
    script = root / build_panel.SCRIPT
    script.write_text(code, encoding="utf-8")
    # No module file can be loaded dynamically by the installed script.
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
        preview = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    h = preview.H
    work, fit = h.work, h.fit

    def step(x=-200, y=-200, cap=0):
        preview.set_state(mx=x, my=y, cap=cap)
        preview.step(.06)
        assert not h.err, h.err

    def click(x, y, choice=0):
        h.choice = choice
        mx, my = fit.point(fit, x, y)
        step(mx, my, 1)
        step(mx, my)

    step()
    step()
    assert not work.pageStates.EXTRA
    work.offsets[1] = 8
    click(35, 271, 2)
    assert h.menu == "TRACKS|EXTRA|OTHER" and h.tool == "EXTRA"
    assert work.offsets[1] == 0
    click(35, 316)
    assert work.pageStates.EXTRA.value == 2
    assert work.pageKey(work, 65, 35, 316)
    assert not work.pageKey(work, 65, 600, 316)
    assert not work.pageKey(work, 65, 35, 160)
    assert work.pageStates.EXTRA.value == 3
    work.offsets[1] = 15
    click(35, 271, 3)
    assert h.tool == "OTHER" and work.pageStates.OTHER.value == 0
    click(35, 271, 1)
    assert work.offsets[1] == 8 and not work.pageKey(work, 65, 35, 316)
    click(35, 271, 2)
    assert work.offsets[1] == 15 and work.pageStates.EXTRA.value == 3
    last = 229 + (fit.meter - 18) * 11 // 12
    click(last, 179, 11)
    assert h.menu.split("|") == ["USER"] + [f"DEMO{i}" for i in range(10)]
    assert work.page == h.tab == "DEMO9" and work.pageKey(work, 66, 260, 190)
    click(last, 179, 0)
    assert work.page == "DEMO9"
    click(245, 179)
    assert work.page == "VU" and not work.pageKey(work, 66, 260, 190)
    h.project = "B"
    step()
    assert not work.tool and not work.pageStates.EXTRA
    assert not work.pageKey(work, 65, 35, 316)
    click(35, 271, 2)
    assert work.pageStates.EXTRA.value == 0 and work.offsets[1] == 0


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        check(Path(folder))
    print("Passed page discovery, validation, overflow, gestures, focus and project isolation")
