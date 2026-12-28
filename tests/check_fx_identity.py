"""Real chain/library gestures, with duplicate names and a filtered signal path."""
from io import StringIO
from unittest.mock import patch

from check_global_search import MOCK, build_panel, gfx


FX = MOCK + r"""
H.layout=""
H.fx,H.slots,H.events={},{},{}
H.tracks[1].fx,H.tracks[2].fx=26,26
for i=1,26 do
  local name=i<=2 and "Halo" or ("Resonance "..i)
  local maker=i==1 and "PulseLab" or i==2 and "Kite DSP" or "Wave"
  local label="VST3: "..name.." ("..maker..")"
  H.fx[i]={label,"path"..i}
  H.slots[i]={label=label,id="fx"..i,on=true}
end
function gfx.showmenu() return H.choice end
function reaper.GetOS() return "macOS-arm64" end
function reaper.TrackFX_GetFXName(t,i) return true,H.slots[i+1].label end
function reaper.TrackFX_GetFXGUID(t,i) return H.slots[i+1].id end
function reaper.TrackFX_GetEnabled(t,i) return H.slots[i+1].on end
function reaper.TrackFX_SetEnabled(t,i,on)
  local fx=H.slots[i+1]
  H.events[#H.events+1]=fx.id
  if not H.refuse then fx.on=on;H.version=H.version+1 end
end
local add=reaper.TrackFX_AddByName
function reaper.TrackFX_AddByName(t,name,rec,mode)
  local i=add(t,name,rec,mode)
  H.slots[i+1]={label=name,id="new"..H.addsCount,on=true}
  return i
end
function reaper.TrackFX_CopyToTrack(t,i,dest,j,move)
  assert(move and t==dest)
  table.insert(H.slots,j+1,table.remove(H.slots,i+1))
  H.version=H.version+1
end
"""


def exercise(width, height, ratio):
    entry = "last_draw = reaper.time_precise()\nloop()"
    code = build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry)
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + FX), \
            patch.object(gfx, "open", return_value=StringIO(code), create=True):
        p = gfx.PanelPreview(build_panel.SCRIPT, scale=1, auto_dock=False, dock_size=(380, 720))
    h, w, fit = p.H, p.H.work, p.H.fit
    g = p.rt.globals().gfx
    g.ext_retina = ratio
    if ratio == 2:
        h.theme = "C:/Themes/MarinePocketStage_Night.ReaperThemeZip"

    def step(pt=(-10, -10), cap=0, key=0, wheel=0):
        g.mouse_wheel = wheel
        p.set_state(mx=pt[0], my=pt[1], cap=cap, ch=key)
        p.step(.09)
        assert not h.err and not h.quit, h.err

    def rows(text, role=None):
        return [a for a in w.rackText.values() if a[1] == text and (not role or a[10] == role)]

    def point(text, index=0, role=None):
        a = rows(text, role)[index]
        return fit.point(fit, a[2]+a[4]/2, a[3]+a[5]/2)

    def press(pt):
        step(pt, 1)
        step(pt)

    def tap(text, role=None):
        press(point(text, role=role))
        step()

    def query(text):
        tap("Find FX...")
        for ch in text:
            step(key=ord(ch))
        step(key=13)
        step()

    step()
    step()
    fit.setFocus(fit, height < 400)
    p.resize(width*ratio, height*ratio)
    step()
    step()
    assert fit.ratio == ratio
    tap("FX RACK")
    chain = w.pageStates.CHAIN
    assert len(rows("Halo")) == 2 and rows("PulseLab")[0][3] < rows("Kite DSP")[0][3]
    assert len(rows("VST3")) >= 3
    if height < 400:
        assert not rows("Wave")  # No extra detail on unrelated rows.

    # Mouse-down still belongs to the previously visible target, even if
    # a controller has selected another track or swapped two Halo instances.
    pt = point("ON", 1, "lcd")
    h.sel = 2
    press(pt)
    assert not len(h.events) and w.msg == "TRACK CHANGED"
    h.sel = 1
    step()
    step()
    h.tracks[1].ID = "replacement"
    press(pt)
    assert not len(h.events) and w.msg == "TRACK CHANGED"
    h.tracks[1].ID = "tr1"
    step()
    step()
    swap = "H.slots[1],H.slots[2]=H.slots[2],H.slots[1]; H.version=H.version+1"
    p.rt.execute(swap)
    press(pt)
    assert not len(h.events) and w.msg == "FX CHANGED"
    p.rt.execute(swap)
    step()
    step()

    # A sweep still displays live rows on release. A replacement already
    # shown then can be selected, one arriving on the next press cannot.
    h.slots[2].id = "new2"
    press(point("01", role="range"))
    press(point("02", role="range"))
    assert list(chain.selected.values()) == ["fx1", "new2"]
    h.slots[3].id = "new3"
    press(point("03", role="range"))
    assert not len(chain.selected) and w.msg == "FX CHANGED"
    h.slots[2].id, h.slots[3].id = "fx2", "fx3"
    step()
    step()

    # Repeated A/B clicks stay on one instance until we leave the switch.
    h.choice = 2
    tap("STATE")
    pt = point("ON", 1, "lcd")
    for on in (False, True, False):
        press(pt)
        step(pt)
        assert h.slots[2].on == on and h.slots[3].on
        assert rows("02") and bool(rows("BYPASS", "lcd")) != on
    assert list(h.events.values()) == ["fx2"]*3 and h.undos == 3
    # A controller bypasses the preceding FX while the pointer stays put.
    # Give the native change time to reach the filtered list between clicks.
    h.slots[1].on = False
    h.version += 1
    for _ in range(4):
        step(pt)
    assert len(rows("BYPASS", "lcd")) == 2
    press(pt)
    assert h.slots[2].on and h.slots[3].on
    press(pt)
    assert list(h.events.values()) == ["fx2"]*5 and h.undos == 5
    h.slots[1].on = True
    h.version += 1
    if ratio == 2:
        h.flags = 1
        step(pt)
        h.flags = 7
    else:
        step()
    assert not rows("02") and len(chain.index) == 25
    h.choice = 3
    tap("ON", "tab")
    pt = point("BYPASS", role="lcd")
    press(pt)
    assert rows("02") and rows("ON", "lcd") and h.slots[2].on
    press(pt)
    assert h.undos == 7 and not h.slots[2].on
    h.refuse = True
    press(pt)
    assert h.undos == 7 and rows("BYPASS", "lcd") and not h.slots[2].on
    h.refuse = False
    writes = len(h.events)
    # A replacement cannot inherit the ongoing comparison. Moving off
    # and back deliberately starts a new one on the displayed instance.
    h.slots[2].id = "replacement"
    h.version += 1
    step(pt)
    press(pt)
    assert h.undos == 7 and len(h.events) == writes and not h.slots[2].on
    step()
    press(point("BYPASS", role="lcd"))
    assert h.undos == 8 and h.events[writes+1] == "replacement" and h.slots[2].on
    step()
    h.choice = 1
    tap("BYPASS", "tab")

    # The same names sort differently in the library. Borrow the entire
    # chain for placement; its first hidden row must not become "append".
    query("halo")
    assert len(chain.index) == 2
    tap("ADD FX >")
    fx = w.pageStates.FX_BROWSER
    assert rows("Kite DSP")[0][3] < rows("PulseLab")[0][3]
    assert len(rows("Halo")) == 2 and len(rows("VST3")) >= 3
    if height < 400:
        tap("A-")
        tap("A-")
        assert rows("Kite DSP") and rows("PulseLab") and not rows("Wave")
        tap("A+")
        tap("A+")
    h.sel = 2
    press(point("+ ADD"))
    assert not h.addsCount and w.msg == "TRACK CHANGED"
    h.sel = 1
    step()
    step()
    step(point("Halo"), 1)
    step(fit.point(fit, 306, 340), 1)
    a = rows("03", "lcd")[0]
    for dy in (-3, 3):
        dest = fit.point(fit, a[2]+a[4], a[3]+dy)
        step(dest, 1)
        assert w.cargo.fxAt.index == 2 and w.cargo.fxAt.anchor == "fx3"
    step(dest, 1, wheel=-240)
    assert w.cargo.fxAt.index == 4
    step(dest, 1, key=27)
    step()
    step()
    assert w.catalogOpen and not w.cargo and not h.addsCount and fx.offsets[2] == 0
    tap("< CHAIN")
    assert chain.query == "halo" and len(chain.index) == 2 and w.offsets[2] == 0

    # Even a zero-result chain search cannot make a nonempty path blank.
    press(point("halo"))
    for ch in "zzz":
        step(key=ord(ch))
    step(key=13)
    step()
    assert len(chain.index) == 0
    tap("ADD FX >")
    step(point("Halo"), 1)
    step(dest, 1)
    step(dest, 1)
    assert w.cargo.fxAt.anchor == "fx3"
    step(dest)
    step()
    assert h.addsCount == 1 and h.slots[3].label == "VST3: Halo (Kite DSP)"
    assert h.slots[4].id == "fx3" and h.shown[1].i == 2
    print("OK FX identity / filtered A-B / insertion / cancel", width, height, ratio)


if __name__ == "__main__":
    for size in ((340, 250, 1), (420, 350, 2), (380, 720, 1)):
        exercise(*size)
