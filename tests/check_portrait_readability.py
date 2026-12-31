"""Hit and paint the assembled portrait deck on the backing-pixel grid."""
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_pocket_top import HOST, PROBE, build_panel, gfx
from check_mcp_deck import MOCK as MCP


# Observe the actual 5x7 strokes. A queued label can still lose its last
# letters when it falls back to a proportional, ellipsized font.
CAPTURE = PROBE + """
;(function(H)
  H.night=night
  H.canvas=canvas
  H.strip={prev=C_TR_PREV,next=C_TR_NEXT,R=C_TR_ARM,M=C_TR_MUTE,S=C_TR_SOLO,
           fx=C_TR_FX,tap=C_VSTAGE,pan=C_TR_PAN,vol=C_TR_VOL}
  H.caps={}
  local key,env=work.key,work.envelopeKey
  function work:key(x,y,w,h,s,...)
    if y<192 then H.caps[s]={x=x,y=y,w=w,h=h} end
    return key(self,x,y,w,h,s,...)
  end
  function work:envelopeKey(x,y,w,...)
    H.strip.ENV={x=x,y=y,w=w,h=21}
    return env(self,x,y,w,...)
  end
  local stamp,emit=fit.legend,fit.printLegends
  function fit:printLegends()
    H.ink={}
    return emit(self)
  end
  function fit.legend(s,...)
    local rect=GFX.rect
    local a,b,c,d=GFX.w,GFX.h,0,0
    GFX.rect=function(x,y,w,h,...)
      a,b,c,d=min(a,x),min(b,y),max(c,x+w),max(d,y+h)
      return rect(x,y,w,h,...)
    end
    local ok=stamp(s,...)
    GFX.rect=rect
    if ok then H.ink[#H.ink+1]={s,a,b,c,d} end
    return ok
  end
  -- Walk outward in device pixels using the live inverse mouse map.
  -- No assumption about the scale, the number of blits or their offsets.
  function H.bounds(box)
    local x,y=fit:point(box.x+box.w/2,box.y+box.h/2)
    local mx,my=GFX.mouse_x,GFX.mouse_y
    local function inside(i,j)
      GFX.mouse_x,GFX.mouse_y=i,j
      local u,v=fit:mouse()
      return u>=box.x and u<box.x+box.w and v>=box.y and v<box.y+box.h
    end
    assert(inside(x,y))
    local l,t,r,b=x,y,x+1,y+1
    while inside(l-1,y) do l=l-1 end
    while inside(x,t-1) do t=t-1 end
    while inside(r,y) do r=r+1 end
    while inside(x,b) do b=b+1 end
    GFX.mouse_x,GFX.mouse_y=mx,my
    return l,t,r,b
  end
end)(_G.H)
"""
MOCK = HOST + """
function reaper.GetOS() return "macOS-arm64" end
function reaper.GetTouchedOrFocusedFX() return false end
function reaper.MarineDeck_Wheel() return 0 end
function reaper.TrackFX_Show() H.shown=(H.shown or 0)+1 end
H.tracks[1].fx=23
H.tracks[1].D_PAN=1
H.tracks[1].D_VOL=.1
"""
TABS = ("VU", "LOOP", "FAV", "FX", "MARK", "USER")


def exercise(script):
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(380, 720), auto_dock=False)
    h, fit, work = p.H, p.H.fit, p.H.work
    h.root = str(script.parent)
    track = h.tracks[1]

    def step(x=-1, y=-1, cap=0, dt=.09):
        p.set_state(mx=x, my=y, cap=cap)
        p.step(dt)
        assert not h.err and not h.quit, h.err

    def click(x, y, cap=1):
        step(x, y, cap)
        step(x, y)

    def resize(w, height, scale):
        p.rt.globals().gfx.ext_retina = scale
        p.resize(int(w*scale+.5), int(height*scale+.5))
        step(dt=.25)
        step()

    def disjoint(rects):
        for (s, (x, y, r, b)), (t, (i, j, a, d)) in combinations(rects, 2):
            assert r <= i or a <= x or b <= j or d <= y, (size, s, t, x, y, i, j)

    def check_ink():
        ink = [(v[1], tuple(v[j] for j in range(2, 6))) for v in h.ink.values()]
        disjoint(ink)
        return ink

    def caption(name, box, height=9):
        x, y, r, b = box
        for s, (i, j, a, d) in ink:
            if s == name and x <= i < a <= r and y <= j < d <= b:
                assert d-j >= int(height*scale), (size, name, d-j)
                return
        raise AssertionError((size, name, box, ink))

    for size in ((340, 720, 1), (380, 720, 1), (380, 1440, 1), (341, 720, 1.25),
                 (380, 720, 1.5), (380, 720, 1.75), (380, 720, 2), (558, 1050, 1), (719, 1050, 2)):
        w, height, scale = size
        h.theme = "MarinePocketStage" + ("" if scale == 1.5 else "_Night") + ".ReaperThemeZip"
        resize(*size)
        assert not fit.focused and fit.sideTabs and fit.ratio == scale
        assert bool(h.night.on) == ("_Night" in h.theme)
        if w <= 380:
            assert fit.sideTabs[6] == int(179*scale+.5)
        boxes = {k: h.bounds(v) for k, v in h.strip.items()}
        boxes.update({k: h.bounds(h.caps[k]) for k in (*TABS, "PIN")})
        for group in (h.controls.workflow, h.controls.transport):
            boxes.update({v.id: h.bounds(v) for v in group.values()})
        boxes["bpm"] = h.bounds(h.controls.bpm)
        boxes["find"] = h.bounds(work.globalEntryBox)
        disjoint(boxes.items())
        ink = check_ink()
        for k, (x, y, r, b) in boxes.items():
            assert r-x >= int(17*scale) and b-y >= int(13*scale), (size, k, r-x, b-y)
        for k in (*TABS, "PIN", "ENV", "R", "M", "S"):
            caption(k, boxes[k], 10 if k in ("R", "M", "S") else 9)
        for k, text in (("prev", "<"), ("next", ">"), ("fx", "FX23"), ("pan", "R100"),
                        ("find", "FIND ALL"), ("bpm", "BPM"), ("undo", "UNDO")):
            caption(text, boxes[k])

        # Use the real controls to enter LOCK and the pending tempo state.
        pin, tap = boxes["PIN"], boxes["tap"]
        click(pin[0], pin[1])
        assert work.lock == track.ID
        for _ in range(2):
            step(dt=.32)
            click(tap[0]+2, tap[1]+2)
        assert work.preview == 120
        ink = check_ink()
        caption("LOCK", pin)
        caption("APPLY", boxes["bpm"])
        caption("120.00", boxes["bpm"], 10)
        click(*boxes["bpm"][:2], cap=2)
        click(pin[2]-1, pin[3]-1)
        assert not work.lock and not work.preview and h.sel == 1
        click(*boxes["next"][:2])
        assert h.sel == 2 and not work.lock
        click(*boxes["prev"][:2])
        assert h.sel == 1 and not work.lock
        assert not h.writes and not len(h.clicks)
        print("OK", size, "tab row", fit.sideTabs[6], "prev", boxes["prev"], "PIN", pin)

    # Gaps never dispatch either neighbour. The last pixel of one cap and
    # first of the next must each send only the intended action.
    for scale in (1, 1.5, 2):
        resize(380, 720, scale)
        for left, right in zip(("R", "M", "S", "fx"), ("M", "S", "fx", "ENV")):
            x, y, r, b = h.bounds(h.strip[left])
            edge = h.bounds(h.strip[right])[0]
            before = h.writes, h.shown
            assert edge > r
            for i in range(r, edge):
                click(i, (y+b)//2)
            assert (h.writes, h.shown) == before and not work.touchHot
        for key, field in (("R", "I_RECARM"), ("M", "B_MUTE"), ("S", "I_SOLO")):
            x, y, r, b = h.bounds(h.strip[key])
            writes = h.writes
            click(x, y)
            assert track[field] and h.writes == writes+1
            click(r-1, b-1)
            assert not track[field] and h.writes == writes+2
        for name in (*TABS[1:], "VU"):
            x, y, r, b = h.bounds(h.caps[name])
            click(r-1, b-1)
            assert work.page == name
        x, y, r, b = h.bounds(h.strip.fx)
        shown = h.shown or 0
        click(r-1, b-1)
        assert h.shown == shown+1 and not work.touchHot
        click(*h.bounds(h.strip.ENV)[:2])
        assert h.shown == shown+1 and work.touchHot and not len(h.clicks)

        # A held fader crossing into the same-width landscape layout must
        # restore its starting value without activating the control beneath.
        x, y, r, b = h.bounds(h.strip.vol)
        initial = track.D_VOL
        step(x+4, y+3, 1)
        assert work.mixDrag and track.D_VOL != initial
        p.resize(int(380*scale), int(320*scale))
        step(x+4, y+3, 1)
        assert not fit.drag and not work.mixDrag and track.D_VOL == initial
        assert h.strip.prev.w == 17 and h.strip.pan.w == 42 and not len(h.clicks)
        step()
        resize(380, 720, scale)
        assert h.strip.prev.w > 17 and h.strip.pan.w > 42
        print("OK", scale, "gutters, edge clicks, resize during volume drag")


def ribbon(script):
    # Full has a fifth tool on the second row. Validate the actual strokes
    # after both wrapping and fractional scaling, including every access mode.
    mock = MOCK + MCP + """
function reaper.MarineCanvas_Set() return 1 end
function reaper.MarineDeck_Wheel(mode) return mode end
"""
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + mock):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(340, 720), auto_dock=False)
    h = p.H
    h.root = str(script.parent)
    for width, scale in ((340, 1), (340, 1.25), (380, 1), (380, 1.5), (380, 1.75), (380, 2)):
        p.rt.globals().gfx.ext_retina = scale
        p.resize(round(width*scale), round(720*scale))
        for mode, label in enumerate(("OFF", "READ", "ASK", "AUTO", "LOST"), 1):
            h.mode = mode
            dark = mode % 2
            h.theme = "MarinePocketStage" + ("_Night" if dark else "") + ".ReaperThemeZip"
            p.step(.35)
            h.canvas.wheelMode = (mode-1) % 3
            p.step(.32)
            assert not h.err and h.fit.portraitRail and h.fit.classicPortrait and not h.fit.portrait and h.fit.mcpMode == mode
            ink = {v[1]: tuple(v[i] for i in range(2, 6)) for v in h.ink.values()}
            labels = ("MCP " + label, ("WHEEL", "PRECISE", "FLOW")[(mode-1) % 3],
                      "DAY" if dark else "NIGHT", "BG 10%" if dark else "BG 1 28%", "DECK")
            right = 0
            for name in labels:
                x, y, r, b = ink[name]
                assert right < x < r <= p.win_w and b-y >= int(9*scale), (width, scale, name, ink)
                right = r
            assert ink["TOOLS"][3] - ink["TOOLS"][1] >= int(9*scale)
    print("OK portrait ribbon, five MCP modes and WHEEL labels")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / build_panel.SCRIPT
        entry = "last_draw = reaper.time_precise()\nloop()"
        code = build_panel.assemble()
        assert entry in code
        script.write_text(code.replace(entry, CAPTURE + entry), encoding="utf8")
        exercise(script)
        ribbon(script)
