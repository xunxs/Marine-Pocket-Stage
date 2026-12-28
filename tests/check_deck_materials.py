"""Probe the assembled deck's button faces and meter colours without a live session."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_piano import contrast
from check_pocket_top import HOST, build_panel, gfx

PROBE = """
do
local H=_G.H
H.glass,H.night=glass,night
H.key,H.vu=draw_keycap,draw_true_vu
H.db,H.update=meter_db_norm,update_meters
H.peak=function() return clipL,clipR end
H.reset=function() work:resetMasterPeak() end
H.coral,H.paper,H.ice,H.yellow=CORAL,WHITE,ICE,YELLOW_L
end
"""


def rgb(color):
    return tuple(round(color[i]*255) for i in (1,2,3))


def check(panel):
    h = panel.H
    # Record commands from the real controls after the panel has loaded.
    panel.rt.execute("""
    local color
    function gfx.set(r,g,b) color={r,g,b} end
    function gfx.rect(x,y,w,h) table.insert(H.boxes,{x=x,y=y,w=w,h=h,color=color}) end
    function gfx.gradrect(x,y,w,h,r,g,b,a)
      if H.washes==0 then H.baseAlpha=a end
      H.washes=H.washes+1
    end
    function gfx.blit(...) H.reflections=(H.reflections or 0)+1 end
    function gfx.triangle(...) H.facets=H.facets+1 end
    """)
    for dark in (False, True):
        h.night.on = dark
        bars = h.glass.nightBars if dark else h.glass.dayBars
        ramp = [rgb(bars[i]) for i in range(129)]
        # Adjacent positions may quantise to the same RGB triplet.
        assert len(set(ramp)) >= 110
        assert ramp[0][2] > ramp[0][1] > ramp[0][0]
        assert ramp[114][0] > ramp[114][2] > ramp[114][1]
        assert max(abs(a-b) for last, curr in zip(ramp, ramp[1:])
                   for a,b in zip(last, curr)) < 10
        assert rgb(h.coral) not in ramp
        assert contrast(rgb(h.glass.alarmInk), (76,64,127)) >= 4.5
        for enabled, down in ((False,False), (True,False), (True,True)):
            h.glass.enabled = enabled
            h.boxes, h.washes, h.facets = panel.rt.table(), 0, 0
            h.key(10, 10, 50, 24, h.paper, h.glass.dayEdge, h.paper,
                  h.glass.dayLip, down, False, .5)
            assert h.washes == h.facets == int(enabled and not down)
            for box in h.boxes.values():
                assert 10 <= box.x < box.x+box.w <= 60
                assert 10 <= box.y < box.y+box.h <= 34

        # FX headers share the clock reflection. Within signal displays
        # only the large window uses it, never the repeated narrow meters.
        h.glass.slot = 1
        for enabled in (False, True):
            h.glass.enabled = enabled
            h.washes, h.reflections = 0, 0
            h.focus.fxTint(10, 10, 240, 28)
            assert h.washes == h.reflections == int(enabled)
            if enabled:
                assert 0 < h.baseAlpha < 1
            for face in (None, "strip", True):
                h.boxes, h.washes, h.reflections = panel.rt.table(), 0, 0
                h.focus.display(10, 10, 152, 8 if face == "strip" else 65, face)
                assert h.washes and 0 < h.baseAlpha <= 1
                assert (h.baseAlpha < 1) == (enabled and bool(face))
                assert h.reflections == int(enabled and face is True)

            h.washes, h.reflections = 0, 0
            h.glass.clock(h.glass, 224, 34, 184, 44)
            h.glass.readout(h.glass, 226, 191, 265, 57, False)
            assert h.reflections == int(enabled)
            h.glass.readout(h.glass, 226, 191, 265, 57, True)
            assert h.reflections == 2 * int(enabled)
            assert (h.washes > 0) == enabled
            if enabled:
                assert 0 < h.baseAlpha < 1
            h.boxes = panel.rt.table()
            h.glass.cue(h.glass, 229, 194, 140, False, True)
            for ink in (h.ice, h.yellow):
                assert contrast(rgb(ink), rgb(h.boxes[1].color)) >= 4.5
            for fraction in (0, .5, 1):
                h.boxes, h.washes = panel.rt.table(), 0
                h.glass.progress(h.glass, 678, 138, 232, 12, fraction, 18, 1)
                assert (h.washes > 0) == enabled
                boxes = list(h.boxes.values())
                assert all(678 <= b.x < b.x+b.w <= 910 and b.y+b.h <= 153 for b in boxes)
                assert rgb(boxes[-1].color) == rgb(h.paper)

        for width in (8,11):
            h.boxes = panel.rt.table()
            h.focus.scroll(0,0,width,83,56,27,None)
            bed, grip = h.boxes[1], h.boxes[2]
            assert (grip.x, grip.y, grip.w, grip.h) == (1,56,width-2,27)
            assert contrast(rgb(grip.color), rgb(bed.color)) >= 3

        # The high pink range starts before overload. Only the channel that
        # crossed full scale should light and hold its separate cap.
        for left in (False, True):
            h.reset()
            assert h.peak() == (False,False)
            h.pkL, h.pkR = ((1, .97) if left else (.97, 1))
            h.update(.08)
            h.pkL, h.pkR = 0, 0
            h.update(.08)
            assert h.peak() == (left,not left)
            for clipped in h.peak():
                h.boxes = panel.rt.table()
                h.vu(14, 24, 6, 7, 20, 0 if clipped else -.3, -99, clipped, "", 9)
                boxes = list(h.boxes.values())
                lights = [b for b in boxes if b.x == 14+24*7+1 and b.y == 20]
                assert len(lights) == int(clipped)
                if clipped:
                    assert rgb(lights[0].color) == rgb(h.coral)
                for i in range(21):
                    bar = next(b for b in boxes if b.x == 14+7*i and b.h == 9)
                    assert rgb(bar.color) == ramp[int((i+.5)/24*128+.5)]
        # The slim TRACKS meter must not bleed its clip cap into the gap
        # between channels or over the bottom edge of the display.
        h.boxes = panel.rt.table()
        h.vu(14, 24, 3, 4, 20, 1.7, -99, True, "", 2)
        assert any(rgb(b.color) == rgb(h.coral) for b in h.boxes.values())
        assert all(20 <= b.y < b.y+b.h <= 22 for b in h.boxes.values())
        print("night" if dark else "day", "PASS key faces, signal glass, track grip, dB ramp and L/R clip hold")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + HOST):
        script = Path(tmp) / build_panel.SCRIPT
        entry = "last_draw = reaper.time_precise()\nloop()"
        code = build_panel.assemble()
        assert code.count(entry) == 1
        probe = "function focus.scroll("
        assert code.count(probe) == 1
        code = code.replace(probe, "_G.H.focus=focus\n" + probe)
        script.write_text(code.replace(entry, PROBE + entry), encoding="utf8")
        check(gfx.PanelPreview(str(script), scale=1, auto_dock=False, dock_size=(380,720)))
