"""Compact deck: wing heart, beat lamps, and read-only navigation."""
from tempfile import TemporaryDirectory

from check_global_search import make_preview


def main():
    with TemporaryDirectory() as tmp:
        preview, h, step, point, click, _, _, wheel = make_preview(
            tmp, (1276, 360), single_page=True
        )
        preview.rt.execute("""
            local r=reaper
            H.cursor,H.seeks,H.bigFiles=5.5,0,0
            H.loopA,H.loopB,H.repeatOn=1.25,3.5,0
            function r.GetCursorPosition() return H.cursor end
            function r.SetEditCurPos(t) H.cursor=t;H.seeks=H.seeks+1 end
            function r.GetPlayPosition() return H.play or 0 end
            function r.TimeMap2_timeToBeats(_,v)
              return (v%2)*2,math.floor(v/2),4,v*2,4
            end
            function r.TimeMap_GetMeasureInfo(_,i) return i*2 end
            function r.GetSet_LoopTimeRange2(_,set,loop)
              assert(not set and loop)
              return H.loopA,H.loopB
            end
            function r.GetSetRepeatEx(_,n) assert(n==-1);return H.repeatOn end
            function r.EnumProjectMarkers3(_,i)
              if i==0 then return 1,true,2.25,4.5,'Bridge',1,0 end
              return 0
            end
        """)
        h.version = 1
        for _ in range(6):
            step()

        w = h.work
        wing = (874, 53)
        lights = (740, 60)
        step(*point(*wing))
        assert w.wingHot and not w.meterHot and w.beatHover.startswith("BAR START")
        assert h.seeks == 0
        click(*wing)
        assert h.cursor == 4
        h.cursor = 3
        click(*wing)
        assert w.beatHover.startswith("REGION START") and h.cursor == 2.25
        h.repeatOn = 1
        click(*wing)
        assert w.beatHover.startswith("LOOP START") and h.cursor == 1.25
        h.loopB, h.cursor = h.loopA, 3
        click(*wing)
        assert h.cursor == 2.25  # Repeat on without a valid loop.

        h.ps, h.play = 1, 7.5
        click(*wing)
        assert h.cursor == 6
        h.ps = 0
        wheel(-120, *lights)
        assert h.cursor == 4
        preview.rt.globals().gfx.mouse_wheel = 120
        step(*point(*lights), 8)
        assert h.cursor == 12

        h.ps = 5
        seeks = h.seeks
        click(*wing)
        assert not w.wingHot and w.beatHover == "LOCKED WHILE RECORDING"
        wheel(-120, *lights)
        assert h.seeks == seeks and len(h.clicks) == 0 and h.writes == 0
        step()
        assert not w.beatHover and not w.wingHot
        print("OK: wing return, loop priority, playback, bar wheel, recording lock")


if __name__ == "__main__":
    main()
