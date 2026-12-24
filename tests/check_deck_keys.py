"""Check the transport key and exercise envelope targeting without REAPER."""
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

import gfx_preview as gfx
from deck_mock import MOCK

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build_panel

HOST = MOCK + r"""
local r=reaper
H.light,H.refresh,H.undos,H.creates,H.patches,H.focus=0,0,0,0,0,0
H.theme="MarinePocketStage.ReaperThemeZip"
function r.GetLastColorThemeFile() return H.theme end
function r.ThemeLayout_GetParameter(n) assert(n==0);return "marineDeckVisible","",H.light end
function r.ThemeLayout_SetParameter(n,v,persist) assert(n==0 and not persist);H.light=v;return true end
function r.ThemeLayout_RefreshAll() H.refresh=H.refresh+1 end
H.track=H.tracks[3];H.track.B_SHOWINTCP=1
H.item={};H.take={};H.fx="id1";H.param=0;H.idx=0;H.ident="param-a"
function r.GetTouchedOrFocusedFX(mode)
  assert(mode==0)
  return not H.missing,2,H.isTake and 2 or -1,H.isTake and 1 or -1,H.idx,H.param
end
function r.GetTrackMediaItem(t,i) assert(t==H.track and i==2);return H.item end
function r.GetTake(item,k) assert(item==H.item and k==1);return H.take end
function r.GetTakeName() return "鼓组" end
function r.GetActiveTake() if not H.inactive then return H.take end end
function r.GetMediaItemInfo_Value(i,k) return ({C_LOCK=H.locked and 1 or 0,D_LENGTH=1,D_POSITION=0})[k] end
function r.GetSet_ArrangeView2(_,set) assert(not set);return 0,10 end
function r.TrackCtl_SetToolTip(s) H.tip=s end
for _,pre in ipairs({"TrackFX_","TakeFX_"}) do
  r[pre.."GetFXGUID"]=function() return H.fx end
  r[pre.."GetNumParams"]=function() return 12 end
  r[pre.."GetParamName"]=function(_,_,p) return true,"Cutoff "..p end
  r[pre.."GetParamIdent"]=function() return true,H.ident end
  r[pre.."GetNamedConfigParm"]=function(_,_,k) if k=="container_count" then return true,"2" end return false,"" end
end
function r.TakeFX_GetFXName() return true,"ReaEQ" end
function r.TakeFX_GetCount() return 2 end
local function env(o,f,p,create)
  assert(o==(H.isTake and H.take or H.track) and f==H.idx and p==H.param)
  if create then
    assert(H.open and not H.env)
    H.creates=H.creates+1
    if not H.fail then H.env="<PARMENV 0\nACT 1\nVIS 1 1 1\n>" end
  end
  if H.env then return "handle" end
end
function r.GetFXEnvelope(...) assert(not H.isTake);return env(...) end
function r.TakeFX_GetEnvelope(...) assert(H.isTake);return env(...) end
function r.GetEnvelopeStateChunk() return true,H.env end
function r.SetEnvelopeStateChunk(_,s) assert(H.open);H.patches=H.patches+1;H.env=s;return true end
function r.GetEnvelopeInfo_Value() return 0 end
function r.TrackList_AdjustWindows() end
function r.SetCursorContext(n,e) assert(n==2 and e=="handle");H.focus=H.focus+1 end
function r.UpdateArrange() end
function r.Undo_BeginBlock2(p) assert(p==H.project and not H.open);H.open=true end
function r.Undo_EndBlock2(p) assert(p==H.project and H.open);H.open=false;H.undos=H.undos+1 end
"""


def exercise(script, size):
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + HOST):
        panel = gfx.PanelPreview(str(script), scale=1, dock_size=size, auto_dock=False)
    h = panel.H
    panel.step(.3)
    fit = h.fit
    if size:
        b = h.fxButton
        key = fit.point(fit, b.x+b.w+24, 208)
    else:
        key = fit.point(fit, 542, 42)
    panel.set_state(mx=key[0], my=key[1])
    panel.step(.2)
    assert not h.err and "Bass DI" in h.tip and "Cutoff 0" in h.tip, (h.tip, h.err)
    assert (h.light, h.refresh, h.undos) == (1, 1, 0)
    panel.click(*key)
    panel.click(*key)
    assert (h.creates, h.focus, h.undos, h.sel) == (1, 2, 1, 1), (size, h.err)
    # A click on the last rendered label must not adopt a replacement or a new project.
    for field, new in (("fx", "id2"), ("param", 4), ("project", "B"), ("ident", "changed")):
        h[field] = new
        panel.set_state(cap=1)
        panel.step(.05)
        panel.set_state(cap=0)
        panel.step(.18)
        assert h.focus == 2 and h.undos == 1, field
    old = "<PARMENV 4\nACT 0 -1\nVIS 0 0 1\nARM 0\nPT 0 0.64 5 1 1 0 0.4\n>"
    h.isTake, h.idx, h.env = True, 0x2000005, old
    panel.step(.25)
    assert "Take 2" in h.tip and "FX 2.1" in h.tip and "鼓组" in h.tip, h.tip
    for field, value in (("ps", 5), ("locked", True), ("inactive", True), ("missing", True),
                         ("idx", 0x1000000), ("param", 99)):
        original = h[field]
        h[field] = value
        panel.step(.2)
        panel.click(*key)
        assert h.focus == 2 and h.undos == 1 and h.env == old, field
        h[field] = original
        panel.step(.2)
    panel.click(*key)
    assert h.env == old.replace("VIS 0", "VIS 1")
    assert (h.undos, h.patches, h.creates, h.focus) == (2, 1, 1, 3)
    h.env, h.fail = None, True
    panel.click(*key)
    assert h.undos == 3 and not h.open and h.focus == 3
    h.prefs.deckRequest = "toggle"
    panel.step(.3)
    assert h.light == 0 and not h.tip, h.err
    h.prefs.firstSessionKey, h.prefs.deckRequest = "1", "toggle"
    panel.step(.3)
    assert h.light == 3 and not h.err, h.err
    print(size, "target, guarded click, visibility, undo, deck state OK")


if __name__ == "__main__":
    for path in (ROOT / "themes").glob("MarinePocketStage*.ReaperThemeZip"):
        with ZipFile(path) as archive:
            assert not archive.testzip()
            layout = archive.read(path.stem+"/rtconfig.txt").decode()
            assert layout.count('define_parameter "marineDeckVisible"') == 1
            assert "master.mcp.custom.marine_" not in layout
            assert layout.count("custom trans.custom.marine_") == 8
            if path.stem.endswith("_Night"):
                # The old opaque wordmark must not bleed through the key.
                with Image.open(BytesIO(archive.read(path.stem+"/marine_scene400.png"))) as scene:
                    assert scene.getpixel((90, 22))[3] == 0
            for action in ("open", "hide"):
                assert f"{path.stem}/marine_{action}54.png" not in archive.namelist()
                for w in (86, 146):
                    with Image.open(BytesIO(archive.read(f"{path.stem}/marine_{action}{w}.png"))) as key:
                        assert key.size == (w*3, 32)
                        for frame in range(3):
                            # Test the clear outer face away from the icon.
                            assert 0 < key.getpixel((frame*w+4, 16))[3] < 255
                            assert key.getpixel((frame*w, 0))[3] == 0
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / build_panel.SCRIPT
        entry = "last_draw = reaper.time_precise()\nloop()"
        script.write_text(build_panel.assemble().replace(entry, "_G.H.fit,_G.H.fxButton=fit,C_TR_FX\n"+entry), "utf8")
        for size in [None, (672, 410), (926, 260), (1900, 725)]:
            exercise(script, size)
