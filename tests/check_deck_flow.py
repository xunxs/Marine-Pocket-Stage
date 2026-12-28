"""Default single-page deck: short dock, search jumps and route picker.

Run from the repository root with python tests/check_deck_flow.py.
"""
from tempfile import TemporaryDirectory

from check_global_search import make_preview, settle

ESC, ENTER, DOWN = 27, 13, 1685026670


def check_flow(tmp):
    preview, h, step, _, click, _, key, wheel = make_preview(tmp, (1276, 360), single_page=True)
    w, fit = h.work, h.fit
    h.bigFiles = 0

    def tap(box):
        click(box.x + box.w / 2, box.y + box.h / 2)
        step()

    def label(name, i=0):
        btn = [b for b in w.rackText.values() if b[1] == name][i]
        click(btn[2] + btn[4] / 2, btn[3] + btn[5] / 2)
        step()

    def type_text(text):
        for char in text:
            key(ord(char))

    step()
    step()
    assert w.singlePage and not fit.focused and fit.rackH == 0
    tap(w.globalEntryBox)
    s = w.pageStates.GLOBAL_SEARCH
    assert s.open and s.fromDeck and fit.focused and len(s.hits.pages) == 4
    field = s.hits.field
    assert s.hits.close.x + s.hits.close.w <= field.x < s.hits.close.x + s.hits.close.w + 10
    assert field.x + field.w <= s.hits.clear.x < s.hits.groups.ALL.x
    bounds = (field.x, field.w)
    key(ESC)
    assert s.open and not w.search
    assert (s.hits.field.x, s.hits.field.w) == bounds
    key(ESC)
    step()
    assert not fit.focused and fit.rackH == 0

    key(ord("/"))
    type_text("stem")
    for height in (486, 520, 640, 860, 520, 486):
        preview.resize(1280, height)
        step()
        step()
        assert s.open and s.query == "stem" and s.visRows >= 7, (height, s.visRows)
        assert bool(fit.focused) == (height != 860)
    preview.resize(1280, 520)
    step()
    key(ESC)
    key(ESC)
    step()
    assert not fit.focused and fit.rackH == 118
    preview.resize(1276, 360)
    step()
    key(ord("/"))
    step()
    key(DOWN)
    assert s.pick == 1
    wheel(-360, s.hits.list.x + 50, s.hits.list.y + 12)
    assert not s.pick
    key(ENTER)
    assert h.sel == 1
    tap(s.hits.field)
    type_text("#2")
    assert s.trackTotal == 1 and s.hits.rows[1].num == 2
    w.lock = "tr1"
    step()
    tap(s.hits.rows[1].fx)
    assert s.open and h.sel == 1
    w.lock = None
    tap(s.hits.clear)
    tap(s.hits.pages[3])
    route = w.pageStates.ROUTING_WIDE
    assert route.open and fit.focused and not s.open and 156 <= fit.rackH < 245
    label("SIDECHAIN")
    plan = route.plan
    assert plan.dstId == "tr2"
    label("FIND", 1)
    assert len(plan.chooser.rows) == 23 and plan.chooser.rows[1].num == 2
    type_text("snare")
    key(ENTER)
    assert w.search.target == "route_pick" and len(plan.chooser.rows) == 2
    key(DOWN)
    key(DOWN)
    assert plan.chooser.pick == 2 and plan.dstId == "tr2"
    key(ENTER)
    assert plan.dstId == "tr7" and h.sel == 1 and not plan.chooser
    label("FIND")
    type_text("#21")
    key(ESC)
    assert not plan.chooser and plan.srcId == "tr1" and plan.dstId == "tr7"
    label("FIND")
    type_text("#21")
    h.tracks[21].ID = "other"
    key(ENTER)
    assert plan.chooser and plan.srcId == "tr1" and not plan.chooser.pick
    h.tracks[21].ID = "tr21"
    key(1)
    type_text("#20")
    key(ENTER)
    assert plan.srcId == "tr20" and not plan.chooser
    preview.resize(380, 720)
    step()
    step()
    assert fit.sideTabs and fit.parts[len(fit.parts)][3] == 410
    label("FIND", 1)
    type_text("#5")
    key(ENTER)
    assert plan.dstId == "tr5" and h.sel == 1
    key(ESC)
    assert not route.plan and h.sel == 1
    label("FX RETURN")
    assert route.plan.newTrack
    label("FIND", 1)
    type_text("#3")
    key(ENTER)
    assert not route.plan.newTrack and route.plan.dstId == "tr3"
    label("CANCEL")
    assert not route.plan and h.sel == 1
    preview.resize(1276, 360)
    step()
    step()
    assert not fit.sideTabs and fit.parts[len(fit.parts)][3] == fit.rackW

    key(ord("/"))
    type_text("snare")
    for _ in range(60):
        step()
        if s.sampleTotal == 1:
            break
    assert (s.trackTotal, s.fxTotal, s.sampleTotal) == (2, 1, 1)
    key(DOWN)
    fx_reads = h.fxReads
    tap(s.hits.groups.FX)
    assert not s.pick and len(s.flat) == 1 and h.fxReads == fx_reads
    key(ENTER)
    assert h.addsCount == 0
    tap(s.hits.groups.SAMPLES)
    # Moving between the file and its action must not shift the name or
    # the hit boxes, start playback, or commit a search selection.
    def sample_geometry():
        a = next(t for t in w.rackText.values() if t[1] == "Snare_Loop_140.wav")
        row = s.hits.rows[1]
        return a[2], a[4], row.keep.x, row.dir.x, row.button.x

    bounds = sample_geometry()
    for target in ("row", "dir", "button", "keep"):
        box = s.hits.rows[1][target]
        step(*fit.point(fit, box.x + 8, box.y + box.h / 2))
        assert sample_geometry() == bounds and not h.listening and not s.pick
    tap(s.hits.rows[1].dir)
    for _ in range(5):
        step()
    assert w.fileOpen and w.sample.name == "Snare_Loop_140.wav" and not h.listening
    assert w.directory == "C:/Lib/Perc/" and w.returnSearch
    label("BACK")
    for _ in range(5):
        step()
    assert w.directory == "C:/Lib/" and len(w.fileRows) == 6
    key(ord("/"))
    type_text("#3")
    tap(s.hits.rows[1].fx)
    assert h.sel == 3 and not s.open and not w.fileOpen and not w.catalogOpen
    key(ord("/"))
    type_text("#6")
    tap(s.hits.rows[1].route)
    assert h.sel == 6 and route.open and not route.plan
    assert h.writes == h.addsCount == h.undos == h.starts == 0
    # A stereo-only destination is unknown, even if Track_GetPeakInfo
    # would return zero. Only read auxiliary channels in multi mode.
    preview.rt.execute("""
    local r=reaper
    local src,dst=H.tracks[6],H.tracks[7]
    src.I_NCHAN,dst.I_NCHAN=2,4
    H.auxReads=0
    function r.GetTrackNumSends(t,k)
      return ((t==src and k==0) or (t==dst and k==-1)) and 1 or 0
    end
    function r.GetTrackSendInfo_Value(t,k,i,key)
      return ({P_DESTTRACK=dst,P_SRCTRACK=src,I_SRCCHAN=0,I_DSTCHAN=2,D_VOL=1})[key] or 0
    end
    function r.Track_GetPeakInfo(t,c)
      if c<2 then return .25 end
      assert(t==dst and dst.I_VUMODE==2 and c<=3)
      H.auxReads=H.auxReads+1
      return c==2 and .5 or .125
    end
    H.version=H.version+1
    """)
    def meter_labels():
        for _ in range(5):
            step()
        return {b[1] for b in w.rackText.values()}

    assert "MULTI METER OFF" in meter_labels() and h.auxReads == 0
    h.tracks[7].I_VUMODE = 2
    assert {"SC 3/4", "AUX", "AUX 3/4", "-6.0"} <= meter_labels() and h.auxReads > 0
    # A long destination name cannot take the sidechain pair's column.
    old_name = h.tracks[7].name
    h.tracks[7].name = "超长的侧链目标轨道" * 12
    h.version += 1
    for width, height in ((380, 720), (1276, 360)):
        preview.resize(width, height)
        assert "SC 3/4" in meter_labels()
        title = next(b for b in w.rackText.values() if h.tracks[7].name in b[1])
        pair = next(b for b in w.rackText.values() if b[1] == "SC 3/4")
        assert title[2] + title[4] <= pair[2] and title[3] == pair[3]
    h.tracks[7].name = old_name
    h.version += 1
    h.sel = 7
    assert {"SRC 1/2", "AUX 3/4", "-6.0"} <= meter_labels()
    h.sel = 6
    assert h.writes == h.undos == 0
    step()
    label("SIDECHAIN")
    label("FIND", 1)
    h.project = "B"
    step()
    step()
    assert not w.search and not w.pageState(w, "ROUTING_WIDE").plan
    settle(step, w)
    print("OK: short dock, exact track IDs, PIN, picker, changed tracks, DIR/BACK and page jumps")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        check_flow(tmp)
