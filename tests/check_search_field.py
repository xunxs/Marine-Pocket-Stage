"""Keyboard tests for the shared inline search editor across the rack browsers."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

from deck_mock import MOCK

# Exercise the compact/expanded handoff in the embedded layout.
MOCK += '\nH.prefs.rackLayout="columns"\n'

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    code = build_panel.assemble()
    entry = "last_draw = reaper.time_precise()\nloop()"
    assert entry in code
    script = root / build_panel.SCRIPT
    script.write_text(code.replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry), encoding="utf-8")
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    h = p.H
    h.root = str(root)
    work, fit = h.work, h.fit
    h.pkL = h.pkR = .2

    def step(x=-200, y=-200, cap=0, ch=0, dt=.06):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def point(x, y):
        a, b = fit.point(fit, x, y)
        return a, b

    def click(x, y, right=False, cap=None):
        a, b = point(x, y)
        c = (2 if right else 1) if cap is None else cap
        step(a, b, c)
        step(a, b, 0)

    def key(code, x=600, y=400):
        a, b = point(x, y)
        step(a, b, 0, ch=code)

    def typein(x, y, text, enter=True):
        click(x, y)
        assert work.search, ("field did not open", x, y)
        a, b = point(x, y)
        for ch in text:
            step(a, b, 0, ch=ord(ch))
        if enter:
            step(a, b, 0, ch=13)

    def wait(cond, frames=12):
        for _ in range(frames):
            if cond():
                return True
            step()
        return cond()

    step()
    step()
    width = fit.rectW
    left = int(width * .30)
    fx = int(width * .68) - 6
    end = width - 10

    # ---- Expanded FX Library: inline text, arrows, Esc, transport guard ----
    click(left + 118, 272)
    assert work.catalogOpen
    reads = h.fxReads
    assert reads == len(h.fx) + 1
    click(int(width * .68) - 38, 272)
    s = work.pageState(work,"FX_BROWSER")
    assert s.open and len(s.results) == len(h.fx)
    x = min(370, max(250, int(width * .265)))

    click(x + 142, 277)
    assert work.searchEditing(work,"fx_browser")
    for ch in "  Star   MAKER ":
        key(ord(ch), x + 142, 277)
    assert s.query == "Star   MAKER" and len(s.results) == 2
    # Chinese characters, Backspace and pseudo-IME code points.
    key(27)
    assert not work.search and s.query == "Star   MAKER"
    typein(x + 142, 277, "延迟")
    assert s.query == "延迟" and len(s.results) == 1 and "人声" in s.results[1].label
    # REAPER 6.65+ marks Unicode gfx.getchar values with ('u'):byte()<<24.
    click(x + 142, 277)
    a, b = point(x + 142, 277)
    step(a, b, 0, ch=0x75000000 + ord("深"))
    assert s.query == "深" and len(s.results) == 1
    step(a, b, 0, ch=8)
    assert s.query == "" and len(s.results) == len(h.fx)
    step(a, b, 0, ch=13)
    # Re-open through the real field and edit with Backspace.
    click(x + 142, 277)
    assert work.search
    for ch in "延迟":
        key(ord(ch), x + 142, 277)
    assert s.query == "延迟"
    # Insert a separating space, then remove the last Chinese character.
    a, b = point(x + 142, 277)
    step(a, b, 0, ch=1919379572)   # Right arrow collapses selection to end
    step(a, b, 0, ch=32)
    assert s.query == "延迟"
    for ch in "abc":
        step(a, b, 0, ch=ord(ch))
    assert s.query == "延迟 abc"
    step(a, b, 0, ch=8)
    step(a, b, 0, ch=8)
    step(a, b, 0, ch=8)
    assert s.query == "延迟", s.query
    step(a, b, 0, ch=8)
    assert s.query == "延迟"
    step(a, b, 0, ch=8)
    assert s.query == "延" and len(s.results) == 1
    # Paste replaces the selected query. Transport and other shortcuts are eaten.
    click(x + 142, 277)
    assert work.search and work.search.sel
    h.clip = "star maker"
    a, b = point(x + 142, 277)
    step(a, b, 0, ch=22)
    assert s.query == "star maker" and len(s.results) == 2
    step(a, b, 0, ch=32)
    step(a, b, 0, ch=ord("1"))
    assert s.query == "star maker 1" and len(h.clicks) == 0 and h.starts == 0
    step(a, b, 0, ch=8)
    step(a, b, 0, ch=8)
    assert s.query == "star maker" and len(s.results) == 2
    assert h.fxReads == reads
    # Arrow keys move the highlighted playback result without changing query.
    step(a, b, 0, ch=1685026670)
    first = s.results[1].label
    assert s.selected == first
    step(a, b, 0, ch=1685026670)
    second = s.results[2].label
    assert s.selected == second
    step(a, b, 0, ch=30064)
    assert s.selected == first
    # First Esc only leaves the field; the applied query stays.
    step(a, b, 0, ch=27)
    assert not work.search and s.query == "star maker" and len(s.results) == 2
    assert not h.quit and not work.quit
    # Clicking in the arrange view never generates a mouse event in gfx.
    # The query remains applied, but a refocused deck must not keep typing.
    click(x + 142, 277)
    assert work.search
    h.flags = 5  # gfx is visible and no longer has keyboard focus
    step()
    assert not work.search and s.query == "star maker"
    h.flags = 7
    click(x + 142, 277)
    assert work.search
    h.flags = 5
    step(ch=32)  # pending input on the blur frame must not start playback
    assert not work.search and s.query == "star maker" and len(h.clicks) == 0
    h.flags = 7
    # Keys work again after blur/Esc.
    click(x + 140, 338)  # click a result row
    assert not work.search
    key(32)              # SPACE toggles transport now
    assert len(h.clicks) == 1
    clicks = len(h.clicks)
    key(ord("1"))
    assert len(h.clicks) == clicks  # transport unchanged, no page shortcut

    # ---- FX compact library keeps its own query and scroll ----
    click(width - 50, 273)  # restore three columns
    assert not s.open and work.catalogOpen
    click(int(width * .68) - 151, 272)
    assert work.searchEditing(work,"fx")
    for ch in "star":
        key(ord(ch), int(width * .68) - 151, 272)
    key(13, int(width * .68) - 151, 272)
    assert not work.search and work.fxQuery == "star" and len(work.fxResults) == 2
    assert s.query == "star maker" and len(s.results) == 2  # expanded state is independent
    assert h.fxReads == reads
    # Up/Down highlight rows in the compact library.
    click(int(width * .68) - 151, 272)
    key(1685026670, int(width * .68) - 151, 272)
    assert work.fxPick == 1 and work.offsets[2] == 0
    key(1685026670, int(width * .68) - 151, 272)
    assert work.fxPick == 2
    key(30064, int(width * .68) - 151, 272)
    assert work.fxPick == 1
    key(27, int(width * .68) - 151, 272)
    assert not work.search and work.fxQuery == "star"
    fx_keep = (work.fxQuery, len(work.fxResults))
    # Repeat edits never reload the catalog.
    for q in ("maker star", "深海", "star"):
        typein(int(width * .68) - 151, 272, q)
        assert h.fxReads == reads
    assert work.fxQuery == "star" and len(work.fxResults) == 2

    # ---- SAMPLES: compact inline search, cached tree, stale results ----
    click(fx + 110, 272)
    assert work.fileOpen and not work.fileQuery
    work.fileFolder(work,"C:/Test/")
    # Ask Lua for the logical length of a large, lazily displayed folder.
    size = p.rt.eval("function(rows) return #rows end")
    assert wait(lambda: work.scan is None and size(work.files) > 4200, 8)
    step()
    assert size(work.fileRows) > 4200
    assert work.fileRows[4200].name and work.fileRows[size(work.fileRows)].name
    reads = h.fileReads
    typein(end - 147, 272, "Snare")
    assert wait(lambda: not work.searchBusy, 8)
    assert work.fileQuery == "Snare" and len(work.fileRows) == 1
    assert work.fileRows[1].name == "Snare_Loop_140.wav"
    done_reads = h.fileReads
    assert done_reads >= reads
    # Changing the word again does not enumerate the folder or its subfolders.
    for q, n in (("vocal", 1), ("kick", 4201), ("snare", 1), ("kick", 4201)):
        typein(end - 147, 272, q)
        assert wait(lambda: not work.searchBusy, 8)
        assert work.fileQuery == q and len(work.fileRows) == n, (q, len(work.fileRows))
        assert h.fileReads == done_reads, (q, h.fileReads, done_reads)
    # A stale partial scan cannot overwrite the newer query.
    click(end - 147, 272)
    a, b = point(end - 147, 272)
    for ch in "kick":
        step(a, b, 0, ch=ord(ch))
    assert len(work.fileRows) > 0 and work.searchBusy  # partial results from the first word
    click(end - 147, 272)
    assert work.search and work.search.sel
    for ch in "zzzz":
        step(a, b, 0, ch=ord(ch))
    step(a, b, 0, ch=13)
    assert work.fileQuery == "zzzz"
    assert wait(lambda: not work.searchBusy, 8)
    assert len(work.fileRows) == 0, len(work.fileRows)
    assert h.fileReads == done_reads

    # ---- Expanded SAMPLES header: Esc stops editing first; basket keys ----
    work.setProjectValue(work,"basket.1", "C:/Test/Perc/Snare_Loop_140.wav")
    click(end - 32, 272)
    assert work.sampleWide
    step()
    click(work.sampleLeft + 448, 308)  # more tools
    step()
    assert work.sampleTools
    # Project media and basket controls must have disjoint hit areas,
    # including on a dock just above the three-column width threshold.
    buttons = {v[1]: (v[2], v[2] + v[4]) for _, v in work.rackText.items() if 295 <= v[3] <= 353}
    assert buttons["PROJ"][1] < buttons["+ KEEP"][0]
    basket = work.pageState(work,"BASKET")
    basket.open = True
    step()
    assert wait(lambda: basket.slots[1] and basket.slots[1].path == "C:/Test/Perc/Snare_Loop_140.wav", 4)
    # Expanded SAMPLES header has the same inline field.
    typein(end - 190, 272, "snare")
    assert wait(lambda: not work.searchBusy, 8)
    assert work.fileQuery == "snare" and len(work.fileRows) == 1
    # The same recessed input as Finder and FX, with space for long names.
    found = [v for _, v in work.rackText.items() if v[1] == "snare" and v[3] == 265]
    assert len(found) == 1 and found[0][5] == 25 and found[0][6] == 17
    # Typing digits/spaces inside the field never reaches BASKET or transport.
    starts, clicks_before = h.starts, len(h.clicks)
    click(end - 190, 272)
    assert work.searchEditing(work,"samples")
    a, b = point(end - 190, 272)
    for ch in "1 2":
        step(a, b, 0, ch=ord(ch))
    assert work.fileQuery == "1 2" and h.starts == starts and len(h.clicks) == clicks_before
    assert basket.slots[1] and not work.cargo
    step(a, b, 0, ch=13)
    assert not work.search
    # Start a preview while editing and press Esc: first Esc only leaves input.
    click(end - 190, 272)
    a, b = point(end - 190, 272)
    for ch in "snare":
        step(a, b, 0, ch=ord(ch))
    assert wait(lambda: not work.searchBusy, 8)
    assert work.fileQuery == "snare" and len(work.fileRows) == 1
    work.listen(work, work.fileRows[1], 0)
    assert work.playingFile
    step(a, b, 0, ch=27)
    assert not work.search and work.playingFile and not h.quit
    # The same key is no longer consumed: it stops preview, then digit 1 listens.
    step(a, b, 0, ch=27)
    assert not work.playingFile
    starts = h.starts
    key(ord("1"))
    assert h.starts == starts + 1
    # Blur by clicking another place restores normal keys as well.
    click(end - 190, 272)
    assert work.searchEditing(work,"samples")
    a, b = point(end - 190, 272)
    for ch in "vocal":
        step(a, b, 0, ch=ord(ch))
    click(30, 307)  # click outside the field/sample list
    assert not work.search
    assert wait(lambda: not work.searchBusy, 8)
    assert work.fileQuery == "vocal" and len(work.fileRows) == 1
    assert work.fileRows[1].name == "Vocal_Chop.wav"
    samples_keep = (work.fileQuery, len(work.fileRows))
    # Leaving SAMPLES stops playback but keeps the current folder and query.
    work.listen(work, work.fileRows[1], 0)
    assert work.playingFile
    click(122, 277)  # FX RACK
    assert not work.playingFile and not work.sampleWide and work.pageStates.FX_BROWSER.open
    click(206, 277)  # SAMPLES
    assert work.sampleWide and not work.pageStates.FX_BROWSER.open
    assert (work.fileQuery, len(work.fileRows)) == samples_keep
    # Restore three columns; the sample query and rows stay cached.
    click(width - 50, 275)  # COMPACT
    assert not work.sampleWide
    assert (work.fileQuery, len(work.fileRows)) == samples_keep

    # ---- TRACK FINDER shares the editor but keeps its own state ----
    click(left - 38, 273)  # expand TRACKS -> TRACK FINDER
    assert work.finderOpen
    fs = work.pageState(work,"TRACK_FINDER")
    assert wait(lambda: len(fs.rows) >= 24, 6)
    fx_x = min(370, max(250, int(width * .265))) + 100
    clicks_before = len(h.clicks)
    click(fx_x, 278)
    assert work.searchEditing(work,"finder")
    a, b = point(fx_x, 278)
    for ch in "stem":
        step(a, b, 0, ch=ord(ch))
    assert fs.query == "stem"
    step(a, b, 0, ch=1685026670)
    assert fs.pick == 1
    step(a, b, 0, ch=1685026670)
    assert fs.pick == 2 and fs.offsets[1] >= 0
    step(a, b, 0, ch=30064)
    assert fs.pick == 1
    step(a, b, 0, ch=ord(" "))
    step(a, b, 0, ch=ord("5"))
    assert len(h.clicks) == clicks_before
    step(a, b, 0, ch=13)
    assert not work.search and fs.query == "stem 5"
    # #number jumps through the same editor, invalid numbers keep the old word.
    typein(fx_x, 278, "#999")
    assert work.msg == "TRACK NOT FOUND" and fs.query == "stem 5"
    typein(fx_x, 278, "#5")
    assert h.sel == 5 and fs.query == ""
    typein(fx_x, 278, "vox")
    assert fs.query == "vox" and len(fs.rows) == 1 and fs.rows[1].name == "Vox Lead"
    finder_keep = (fs.query, len(fs.rows))
    # Other browser states survived the finder.
    assert (work.fxQuery, len(work.fxResults)) == fx_keep
    assert (work.fileQuery, len(work.fileRows)) == samples_keep
    # Close and reopen: the three browsers remain independent.
    click(width - 50, 273)
    assert not work.finderOpen
    assert (work.fxQuery, len(work.fxResults)) == fx_keep
    assert (work.fileQuery, len(work.fileRows)) == samples_keep
    click(left - 38, 273)
    assert work.finderOpen and (fs.query, len(fs.rows)) == finder_keep
    # Project switch discards the editor and per-project browser queries.
    click(fx_x, 278)
    assert work.searchEditing(work,"finder")
    h.project = "B"
    step()
    assert not work.search and not work.finderOpen and not work.fileOpen and not work.catalogOpen
    assert work.offsets[1] == 0 and work.offsets[2] == 0 and work.offsets[3] == 0
    print("OK: shared inline search keyboard, Chinese/UTF-8, paste, Esc/blur, transport and basket guards, cached rescans, stale results, independent browsers")
