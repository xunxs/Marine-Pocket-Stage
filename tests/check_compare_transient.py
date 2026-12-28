"""S4. Assembled panel, sparse synthetic PCM and a mock ReaScript decoder."""
from array import array
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import wave

from check_compare_apply import ITEM, MOCK, build_panel, gfx


SOURCE = r"""
local r=reaper
function r.GetMediaSourceSampleRate(path) return H.files[path].rate end
function r.GetMediaSourceNumChannels(path) return H.files[path].channels end
function r.PCM_Source_GetPeaks(path,rate,at,ch,n,other,buf)
  local f=H.files[path]
  local tail=rate==2*f.rate and n==2
  local fine=rate==f.rate or tail
  if fine then
    H.calls=H.calls+1
    H.frames=H.frames+n
    H.maxRead=math.max(H.maxRead,n)
    if f.fail=="throw" then error("decoder") end
    if f.fail=="zero" then return 0 end
    if f.cost then H.time=H.time+f.cost end
  elseif f.noWave then return 0 end
  local size=n*ch
  for i=1,2*size do buf[i]=0 end
  for _,p in ipairs(f.events) do
    local j=math.floor((p[1]/f.rate-at)*rate+1e-7)
    if j>=0 and j<n then
      local i=j*ch+p[2]
      if p[3]>0 then buf[i]=math.max(buf[i],p[3])
      else buf[i+size]=math.min(buf[i+size],p[3]) end
    end
  end
  if fine and f.fail=="nan" then buf[size+1]=0/0 end
  if fine and f.fail=="short" then return n-1 end
  if fine and not tail and f.fail=="eof" and at*f.rate+n>=f.dur*f.rate-1e-7 then
    if n>1 then return n-1 end
    for i=1,2*size do buf[i]=0 end
  end
  return n | (fine and (1<<20) or 0)
end
function H.setup(a,b)
  local w=H.work
  w:cancelMix()
  H.calls,H.frames,H.maxRead,H.writes,H.undoCount,H.sourceSets=0,0,0,0,0,0
  H.tr[1].I_AUTOMODE=0;H.enableTransAlign()
  w.sample=nil
  w.fileOpen=true;w.sampleWide=true;w.page="VU"
  H.item.file=a
  H.row={path=b,name="候选.wav"}
  w:selectSample(H.row)
  w:startMix()
  assert(w.compare and w.compare.mode=="keep" and H.calls==0,w.msg)
end
function H.finish()
  for i=0,160 do
    if not H.work.compare or not H.work.compare.transientJob then return i end
    local reads=H.calls
    H.work:checkMix()
    assert(H.calls-reads<=8 and H.maxRead<=8192)
  end
  error("TRANS did not finish")
end
"""


def synthetic(folder, name, duration, onset, channel, sample):
    """Generate a stereo WAV. Read the PCM back to derive the independent oracle."""
    path = folder / name
    rate = 48000
    samples = array("h", [0]) * (2 * duration * rate)
    samples[onset * 48 * 2 + channel - 1] = sample
    with wave.open(str(path), "wb") as f:
        f.setparams((2, 2, rate, 0, "NONE", ""))
        f.writeframes(samples.tobytes())
    with wave.open(str(path), "rb") as f:
        samples = array("h", f.readframes(f.getnframes()))
    events = [(i // 2, i % 2 + 1, v / 32768) for i, v in enumerate(samples) if v]
    return path.as_posix(), dict(dur=duration, rate=rate, channels=2, events=events, level=-20)


def run(folder):
    entry = "last_draw = reaper.time_precise()\nloop()"
    script = folder / build_panel.SCRIPT
    script.write_text(build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry),
                      encoding="utf-8")
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK + SOURCE):
        panel = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    panel.step(.08)
    panel.step(.08)
    h, lua = panel.H, panel.rt.execute
    assert not h.err, h.err

    def setup(a, b, **fields):
        h.item = panel.rt.table_from(dict(ITEM, **dict({"D_STARTOFFS": 0}, **fields)))
        for path, data in (a, b):
            h.files[path] = panel.rt.table_from(data, recursive=True)
        h.setup(a[0], b[0])

    errors = []
    for seconds in (4, 8):
        a = synthetic(folder, f"原声 {seconds}.wav", seconds, 254, 1, 4096)
        b = synthetic(folder, f"候选 {seconds}.wav", seconds, 259, 2, -4096)
        setup(a, b)
        m = h.work.compare
        assert len(m.original.wave) == len(m.candidate.wave) == 256
        cols = [[i for i, v in s.wave.items() if v] for s in (m.original, m.candidate)]
        assert cols[0] == cols[1] and len(cols[0]) == 1
        time_a, time_b = [f["events"][0][0] / f["rate"] for _, f in (a, b)]
        expect = time_b - time_a
        lua("H.work:setCompareMode('transient'); H.work:auditionMix(H.row); H.finish()")
        q = m.plan
        lua("H.work:applyMix(); H.finish()")
        print(f"{seconds}s 256-col A/B={cols} PCM={time_a:.6f}/{time_b:.6f} expected={expect:.6f}",
              f"plan={q.offset} preview_us={h.deltaUs} applied={h.item.D_STARTOFFS} reads={h.calls}")
        if not (q.mode == "transient" and abs(q.offset - expect) < 1e-9 and
                h.deltaUs == round(expect * 1e6) and abs(h.item.D_STARTOFFS - expect) < 1e-9):
            errors.append(seconds)
        assert h.undoCount == 1 and h.item.file == b[0]
        h.undo()
        assert h.item.file == a[0] and h.item.D_STARTOFFS == 0
    assert not errors, ("same-column transient", errors)

    def file(name, *events, rate=48000, dur=4, channels=1, **opts):
        return name, dict(dur=dur, rate=rate, channels=channels, events=events, level=-20, **opts)

    def trans():
        lua("H.work:setCompareMode('transient');H.finish()")
        return h.work.compare

    def play():
        lua("H.work:auditionMix(H.work.compare.candidate);H.finish()")
        assert h.work.compare.token and h.work.compare.plan.ok, h.work.msg

    setup(file("A", (8191, 1, -.2)), file("B", (8192, 1, .2)))
    m = trans()
    play()
    assert h.deltaUs == 21 and "O0.000021" in m.plan.badge
    assert abs(m.plan.offset - 1/48000) < 1e-10
    lua("H.files.B.dur=8; H.files.B.events={{8200,1,.5}}")
    lua("H.work:auditionMix({path='B',name='new.wav'});H.finish()")
    assert m.candidate.duration == 8 and m.candidate.name == "new.wav"
    assert abs(m.plan.offset - 9/48000) < 1e-10
    print("single-frame 48 kHz delta 21 us, new same-path row reloaded")

    # No thumbnail, clipped-off loud event, subthreshold noise, inclusive
    # negative threshold on the other channel and different source rates.
    a = file("A", (4409, 1, 1), (4410, 1, .009999), (11025, 1, -.01), rate=44100, noWave=True)
    b = file("B", (8191, 1, .009999), (24864, 2, -.01), rate=96000, channels=2, noWave=True)
    setup(a, b, D_STARTOFFS=.1, D_LENGTH=.4, D_PLAYRATE=1.5)
    m = trans()
    assert m.original.wave is None and m.candidate.wave is None
    assert m.plan.originalTransient == .25 and m.plan.candidateTransient == .259
    assert abs(m.plan.anchor - .1) < 1e-10 and abs(m.plan.offset - .109) < 1e-10
    reads = h.calls
    play()
    assert h.deltaUs == 9000 and h.preserve == 513 and m.match.candidateStartMs == 109
    lua("for i=1,60 do H.version=H.version+1; assert(H.work:checkMix()) end")
    lua("H.work:nudgeTransient(1)")
    assert h.calls == reads and h.deltaUs == 10500 and m.match.candidateStartMs == 111
    assert m.plan.nudgeMs == 1 and "+1MS" in m.plan.badge and h.undoCount == 0
    lua("H.tr[1].I_AUTOMODE=3; H.work:nudgeTransient(-1); H.work:applyMix()")
    assert h.deltaUs == 10500 and h.undoCount == h.writes == 0 and h.work.msg == "AUTOMATION WRITE"
    lua("H.tr[1].I_AUTOMODE=0; H.work:originalMix()")
    play()
    assert h.deltaUs == 10500
    lua("H.work:applyMix(); H.finish()")
    assert abs(h.item.D_STARTOFFS - .1105) < 1e-10 and h.item.D_PLAYRATE == 1.5
    assert h.item.D_LENGTH == .4 and h.undoCount == 1
    h.undo()
    assert h.item.D_STARTOFFS == .1 and h.item.file == "A"
    print("44.1/96 kHz no thumbnail: .1s anchor, .109 -> .1105 at 1.5x, 60 revisions reread 0")

    # The half-open A window excludes both adjacent hits. A silent window
    # falls back to item start. A wheel cannot place B before the item.
    setup(file("A", (11999, 1, .9), (18000, 1, .9)),
          file("B", (24000, 1, .9)), D_STARTOFFS=.25, D_LENGTH=.25, D_PLAYRATE=.5)
    m = trans()
    assert m.plan.anchor == 0 and m.plan.offset == .5 and m.plan.originalTransient is None
    play()
    lua("H.work:nudgeTransient(1)")
    assert h.deltaUs == 250000 and m.plan.nudgeMs == 0 and h.work.msg == "TRANS OUTSIDE ITEM"
    lua("H.work:nudgeTransient(-1); H.files.C={dur=4,channels=1,rate=48000,events={{8192,1,-.01}}}")
    lua("H.work:auditionMix({path='C',name='C'}); H.finish()")
    assert m.plan.nudgeMs == 0 and m.plan.candidateTransient == 8192/48000
    assert m.candidate.path == "C" and h.undoCount == 0
    print("half-open A: item-start fallback, B clamp guard, candidate change resets nudge")

    # Short final block, a hit before the gap, and failed reads on either side.
    sound = file("A", (1000, 1, .25))
    tone = file("B", (2000, 1, .25))
    setup(sound, file("B", (450, 1, -.5), dur=.02, fail="short"))
    assert trans().plan.candidateTransient == 450/48000
    for fault, reason in ((None, "NO TRANSIENT"), ("short", "TRANS READ INCOMPLETE"),
                          ("zero", "TRANS READ FAILED"), ("nan", "TRANS READ FAILED"),
                          ("throw", "TRANS READ FAILED")):
        bad = file("silent", dur=.02, fail=fault)
        setup(sound, bad)
        m = trans()
        assert m.mode == "keep" and h.work.msg == reason and h.writes == h.undoCount == 0, h.work.msg
        if fault:
            setup(bad, tone)
            assert trans().mode == "keep" and h.work.msg == reason
    print("silence / incomplete / decoder returns zero / NaN / exception, A and B errors refused")

    # 7.86 can omit the very last frame at source rate, even when it
    # reports one empty bin for a one-frame request. Do not lose a wrap
    # or invent a transient when the missing bin cannot be recovered.
    setup(file("A", (12192, 1, .3), dur=.4, fail="eof"),
          file("B", (17232, 1, .4), dur=.4), D_STARTOFFS=.3, D_LENGTH=1., B_LOOPSRC=1)
    m = trans()
    assert m.mode == "transient" and abs(m.plan.anchor - .354) < 1e-9, h.work.msg
    assert abs(m.plan.offset - .005) < 1e-9
    for frames in (8192, 8193, 19200):
        setup(sound, file("last", (frames-1, 2, -.25), dur=frames/48000, channels=2, fail="eof"))
        m = trans()
        assert m.mode == "transient" and m.plan.candidateTransient == (frames-1)/48000
    setup(sound, file("quiet", dur=.4, fail="eof"))
    assert trans().mode == "keep" and h.work.msg == "NO TRANSIENT"
    print("terminal frame, lone last bin, silent suffix and first A hit after the loop seam")

    # A newly identified B can be heard with MATCH. Editing or replacing
    # its onset before APPLY must never write the stale plan.
    setup(sound, tone)
    m = trans()
    play()
    lua("H.files.B.events={{4000,1,.5}};H.work:applyMix();H.finish()")
    assert h.item.file == "A" and h.writes == h.sourceSets == h.undoCount == 0
    assert h.work.msg == "TRANS UPDATED / CHECK B" and not m.token
    play()
    assert h.deltaUs == 62500
    lua("H.files.B.fail='throw';H.work:applyMix();H.finish()")
    assert h.work.msg == "TRANS READ FAILED" and h.undoCount == h.writes == 0
    lua("H.files.B.fail=nil;H.item.D_STARTOFFS=.02;H.work:applyMix();H.finish()")
    assert h.writes == h.undoCount == 0 and h.item.D_STARTOFFS == .02
    print("same path and duration: changed onset and thrown decode refused, new B confirmed")

    # No loop support on the old deck. Repeating at the wrong boundary
    # would make the B audition differ from the subsequent replacement.
    for loop in (0, 1):
        setup(file("A", (26400, 1, .7)), file("B", (24000, 1, .5), dur=.6),
              D_STARTOFFS=.45, D_LENGTH=.35, B_LOOPSRC=loop)
        lua("reaper.MarineDeck_CompareAlign=H.CompareAlign")
        assert trans().mode == "keep" and h.work.msg == "UPDATE DECK"
        lua("H.enableTransAlign()")
        m = trans()
        play()
        assert h.deltaUs == -50000 and h.preserve == 513 and m.match.usedMs == 200
        assert h.undoCount == h.writes == 0
    setup(file("A", (4800, 1, .5), dur=.5), file("B", (26400, 1, .5), dur=.6),
          D_STARTOFFS=.45, D_LENGTH=.35, B_LOOPSRC=1)
    m = trans()
    assert abs(m.plan.anchor - .15) < 1e-10
    print("legacy cross-boundary guard, mapped loop and end, A wraps inside the item")

    long_file = file("B", (144000, 1, -.3), dur=3600)
    setup(sound, long_file)
    lua("H.work:setCompareMode('transient')")
    assert h.calls == 8 and h.maxRead == 8192 and h.work.compare.transientJob
    lua("for i=1,10 do H.work:setCompareMode('transient');H.work:auditionMix(H.row) end; H.work:applyMix()")
    assert h.calls == 8 and h.writes == h.undoCount == 0
    assert h.finish() == 2 and h.calls == 19 and h.work.compare.token
    lua("H.work:applyMix()")
    assert h.work.compare.transientJob and h.undoCount == 0
    lua("H.tr[1].I_AUTOMODE=3; H.finish()")
    assert h.undoCount == h.sourceSets == 0 and h.work.msg == "AUTOMATION WRITE"
    setup(sound, file("B", (144000, 1, -.3), dur=3600, cost=.004))
    lua("H.work:setCompareMode('transient')")
    assert h.calls == 1
    previous = h.freed
    lua("H.work:cancelMix();H.finish()")
    assert h.calls == 1 and h.freed == previous+1 and not h.work.compare
    setup(sound, file("B", dur=3600))
    m = trans()
    assert h.work.msg == "TRANS SCAN LIMIT" and h.calls == 512 and h.frames == 4194304
    assert m.mode == "keep" and h.undoCount == 0
    print("1-hour file: 19 blocks for 3s onset, no repeated scans, cancel, 4,194,304-frame cap")
    lua("H.work:cancelMix()")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
