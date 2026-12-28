"""Opt-in C1 regression. One disposable Windows REAPER, dummy device, generated PCM only."""
import argparse
from array import array
from contextlib import contextmanager
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import wave

import win32process

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/mcp"))
from build_lab import BUILD, make_profile

SR = 48000
# Item seconds, take rate, offset, candidate, mode, A/B source windows in ms.
CASES = {
    "one": (1, 1, 0, "B", "keep", (0, 1000), (0, 1000)),
    "five": (5, 1, 0, "B", "keep", (0, 5000), (0, 5000)),
    "same": (1, 1, 0, "same", "keep", (0, 1000), (0, 1000)),
    "short": (1, 1, .005, "short", "keep", (5, 15), (5, 15)),
    "half": (2, .5, 0, "B", "keep", (0, 1000), (0, 1000)),
    "fast": (.8, 1.25, 0, "B", "keep", (0, 1000), (0, 1000)),
    "double": (.5, 2, .25, "B", "keep", (250, 1000), (250, 1000)),
    "trans": (1, 1, .125, "trans", "transient", (125, 1000), (625, 1000)),
    "sync": (1, .5, .25, "B", "sync", (250, 500), (250, 1250)),
    "end": (5, .5, 0, "B", "sync", (0, 2000), (0, 5000)),
    "silent": (1, 1, 1, "B", "keep", (1000, 1000), (1000, 1000)),
    "gate": (1, 1, 0, "gate", "keep", (0, 1000), (0, 1000)),
    "boost": (1, 1, 0, "quiet", "keep", (0, 1000), (0, 1000)),
}


def signals(folder, resize=False, cycles=False):
    # 1 kHz integer cycles. Read the exact quantized samples back for the oracle.
    pcm = {}
    # (name, file ms, first voiced ms, end ms, peak)
    tones = (("A", 5000, 0, 5000, 5834), ("B", 5000, 0, 1000, 5834),
             ("same", 5000, 0, 5000, 5834), ("short", 20, 0, 20, 2917),
             ("trans", 5000, 625, 5000, 2917), ("gate", 5000, 0, 5000, 5),
             ("quiet", 5000, 0, 5000, 292))
    if resize:
        tones = (("A", 10000, 0, 10000, 6000), ("extend", 6000, 0, 1000, 6000),
                 ("trans", 200, 0, 200, 3000))
    if cycles:
        tones = (("A", 3000, 0, 3000, 6000), ("trans", 200, 0, 200, 3000),
                 ("half", 3000, 0, 3000, 3000), ("gap", 3000, 1500, 3000, 3000),
                 ("zones", 3000, 0, 620, 500), ("other", 2000, 0, 1000, 12000))
    regions = {"zones": [(620, 1620, 2400), (1620, 2620, 12000), (2620, 3000, 700)],
               "other": [(1000, 2000, 2400)]}
    for name, duration, start, stop, peak in tones:
        samples = array("h", [0]) * (48*duration)
        for x, y, amp in [(start, stop, peak), *regions.get(name, [])]:
            period = array("h", (round(amp*math.sin(2*math.pi*i/48)) for i in range(48)))
            samples[48*x:48*y] = period * (y-x)
        path = folder / (name+".wav")
        with wave.open(str(path), "wb") as f:
            f.setparams((1, 2, SR, 0, "NONE", ""))
            f.writeframes(samples.tobytes())
        with wave.open(str(path), "rb") as f:
            pcm[name] = array("h", f.readframes(f.getnframes()))
    if cycles:
        return pcm
    candidate = pcm["extend" if resize else "B"]
    assert pcm["A"][:SR] == candidate[:SR] and not any(candidate[SR:])
    return pcm


def rms(samples, window):
    start, length = window
    x = samples[start*48:(start+length)*48]
    assert len(x) == length*48
    power = sum(v*v for v in x)/(len(x)*32768**2)
    return 10*math.log10(power) if power else -math.inf


@contextmanager
def exclusive(lock, command, profile):
    lock.parent.mkdir(parents=True, exist_ok=True)
    owner = f"C1 pid={os.getpid()} utc={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}"
    create = """
    $ErrorActionPreference='Stop'
    $f=[IO.File]::Open($env:C1_LOCK,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try { $b=[Text.Encoding]::UTF8.GetBytes($env:C1_OWNER); $f.Write($b,0,$b.Length) }
    finally { $f.Dispose() }
    """
    subprocess.run(["powershell.exe", "-NoProfile", "-Command", create], check=True,
                   env=dict(os.environ, C1_LOCK=str(lock), C1_OWNER=owner))
    print(owner, "lock acquired", flush=True)
    startup = subprocess.STARTUPINFO()
    startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    proc = None
    try:
        proc = subprocess.Popen(command, cwd=profile, startupinfo=startup)
        yield proc
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
            proc.wait()
            print("C1 process exited", proc.pid)
        if lock.read_text("utf8") == owner:
            lock.unlink()
            print("C1 lock released")


def wait(proc, path, timeout=40):
    end = time.monotonic()+timeout
    while proc.poll() is None and time.monotonic() < end:
        try:
            if path.exists():
                return path.read_text("utf8")
            if path.name != "done" and (path.parent/"done").exists():
                raise RuntimeError((path.parent/"done").read_text("utf8"))
        except PermissionError:
            pass  # A file being renamed may be momentarily locked on Windows.
        time.sleep(.025)
    raise RuntimeError(path.name, proc.poll())


def run(exe, lock, resize=False, cycles=False):
    profile = make_profile(BUILD/"reaper_marine_read.dll", exe, qa=True, tracks=0)
    folder = profile.parent
    assert folder.is_relative_to(BUILD) and folder.name.startswith("MCP-qa-")
    ini, project = profile/"reaper.ini", folder/"lab.rpp"
    # No MCP session. Only the deck DLL from this checkout is needed.
    (profile/"UserPlugins/reaper_marine_read.dll").unlink()
    shutil.copy(ROOT/"src/canvas/reaper_marine_deck.dll", profile/"UserPlugins")
    pcm = signals(folder, resize, cycles)
    project.write_text("""<REAPER_PROJECT 0.1 "7.86/x64" 0
  TEMPO 150 4 4
  SAMPLERATE 48000 1 0
  <TRACK
    NAME C1
    <ITEM
      POSITION 2
      LENGTH 1
      LOOP 0
      SEL 1
      FADEIN 1 0
      FADEOUT 1 0
      <SOURCE WAVE
        FILE "A.wav"
      >
    >
  >
  <TRACK
    NAME Neighbor
  >
>
""", "utf8")
    cases = ",\n".join('{"%s",%g,%g,%g,"%s","%s"}' % ((key,)+case[:5])
                       for key, case in CASES.items())
    panel = ROOT/"src/panel"
    script = (ROOT/"tests/compare_match_host.lua").read_text("utf8")
    extra = (ROOT/"tests/compare_match_resize.lua").read_text("utf8") if resize else ""
    if cycles:
        extra = (ROOT/"tests/compare_match_cycles.lua").read_text("utf8")
    script = script.replace("@RESIZE@", extra)
    script = script.replace("@ROOT@", folder.as_posix()).replace("@CASES@", cases)
    for module in ("read_model", "sample_sync", "workflow", "samples", "compare"):
        script = script.replace("@"+module+"@", (panel/(module+".lua")).read_text("utf8"))
    (profile/"Scripts/__startup.lua").write_text(script, "utf8")
    with exclusive(lock, [exe, "-newinst", "-nosplash", "-cfgfile", ini, project], profile) as proc:
        hwnd, version, resource, config, rpp = wait(proc, profile/"ready").splitlines()
        handle = re.search(r"[0-9A-Fa-f]+$", hwnd)
        assert handle and win32process.GetWindowThreadProcessId(int(handle[0], 16))[1] == proc.pid, hwnd
        assert Path(resource).samefile(profile) and Path(config).samefile(ini)
        assert Path(rpp).samefile(project) and proc.poll() is None
        print(version, "PID", proc.pid, folder.name, "verified HWND, profile, ini, RPP", flush=True)
        (profile/"go").touch()
        result = wait(proc, profile/"done", timeout=110 if cycles else 60)
    for name, before in pcm.items():
        with wave.open(str(folder/(name+".wav")), "rb") as f:
            assert before.tobytes() == f.readframes(f.getnframes())
    if cycles:
        print("cycle key rev span speed offset loopSource left right state displayMs startA startB "
              "rmsA rmsB gain applied nativeTrim reads newWindows")
    elif resize:
        print("measure key rev length rate loopStart loopEnd repeat displayMs startA msA startB msB "
              "rmsA rmsB suggested applied nativeTrim totalReads")
    else:
        print("case startA msA startB msB rmsA rmsB suggested applied displayMs livePeakDeltaDb")
    print(result)
    assert "ERROR" not in result
    if cycles:
        check_cycles(result, pcm)
    elif resize:
        check_resize(result, pcm)
    else:
        check(result, pcm)


def check_cycles(result, pcm):
    # Independent source windows (A start, B start, common source ms,
    # displayed project ms, cumulative native calls). One cache per session.
    expected = {
        "first": ("half", 400, 400, 1000, 1000, 4),
        "second": ("half", 400, 400, 1000, 1000, 4),
        "disabled": ("half", 0, 0, 0, 0, 4),
        "resumed": ("half", 400, 400, 1000, 1000, 4),
        "early": ("zones", 620, 620, 1000, 800, 4),
        "late": ("zones", 1620, 1620, 1000, 800, 6),
        "secondFast": ("zones", 620, 620, 1000, 800, 6),
        "secondHot": ("zones", 1620, 1620, 1000, 800, 6),
        "different": ("other", 200, 1200, 700, 700, 4),
        "cross": ("other", 600, 1600, 400, 400, 6),
        "third": ("other", 1200, 200, 700, 700, 8),
        "edge": ("other", 0, 0, 800, 800, 10),
        "silent": ("gap", 400, 400, 1000, 1000, 4),
    }
    rows = {(tag, key): values for tag, key, *values in map(str.split, result.splitlines())
            if tag in ("cycle", "peaks")}
    errors = []
    for key, (path, x, y, n, ms, reads) in expected.items():
        *_, state, display, sa, sb, a, b, gain, applied, trim, count, calls = rows["cycle", key]
        p, q, u, v, e, f = map(float, rows["peaks", key])
        hit = key in ("second", "disabled", "resumed", "secondFast", "secondHot")
        ok = (float(sa), float(sb), float(display), float(count)) == (x, y, ms, reads)
        ok &= calls == ("-" if hit else f"{x},{n},{y},{n}")
        if not n:
            print("oracle", key, "no overlap", "max peak", max(p, q, u, v, e, f))
            ok &= state == "NO_WINDOW" and gain == a == b == "nil" and float(trim) == 0
            ok &= max(p, q, u, v, e, f) < 1e-6
        else:
            ar, br = rms(pcm["A"], (x, n)), rms(pcm[path], (y, n))
            want = max(-48, min(12, ar-br)) if min(ar, br) > -70 else 0
            ok &= a != "nil" and b != "nil" and abs(float(a)-ar) < .02
            ok &= b != "nil" and (float(b) == br or abs(float(b)-br) < .02)
            ok &= gain != "nil" and all(abs(float(t)-want) <= .1 for t in (gain, applied, trim))
            if br == -math.inf:
                ok &= state == "B_SILENT" and min(e, f) > .1 and max(p, q, u, v) < 1e-6
                print("oracle", key, ar, br, want, "silent B", max(p, q, u, v))
            else:
                assert min(p, q, u, v, e, f) > 0, (key, "missing signal")
                live = [20*math.log10(t/s) for t, s in ((p, u), (q, v))]
                raw = [20*math.log10(t/s) for t, s in ((e, u), (f, v))]
                # At a wrap the second band hears the next pass. Only the
                # first continuous segment contributes to the single trim.
                late = ar-rms(pcm[path], (0, 400)) if key == "cross" else want
                print("oracle", key, ar, br, want, "A-rawB", *raw, "live", *live)
                ok &= state == "MATCHED" and all(abs(t-want) <= .1 for t in live)
                ok &= abs(raw[0]-want) <= .1 and abs(raw[1]-late) <= .1
        if not ok:
            errors.append(key)
    assert not errors, errors


def check_resize(result, pcm):
    # Hand-defined windows, independent of the observed calls. The last
    # values are cumulative native reads, including the first A/B pair.
    expected = {}
    for rate in (1, .75, 2):
        for stage, seconds in (("before", 1), ("after", 4)):
            expected[f"x{rate}-{stage}"] = (seconds/rate, rate, 0, 1000, 2)
    expected.update(long=(2, 1, 0, 2000, 2), shorter=(1, 1, 0, 1000, 4),
                    shift=(2, 1, 250, 1000, 4), off=(2, 1, 0, 2000, 4))
    rows = {(tag, key): list(map(float, values)) for tag, key, *values in
            map(str.split, result.splitlines()) if tag in ("measure", "peaks", "wrap", "linear")}
    errors = []
    for key, (length, rate, start, size, count) in expected.items():
        rev, item, speed, x, y, on, ms, sa, la, sb, lb, a, b, gain, applied, trim, reads = rows["measure", key]
        assert abs(item-length) < 1e-8 and speed == rate
        if key.endswith("-after"):
            assert rev != rows["measure", f"x{rate}-before"][0]
        if on:
            first, last, back = rows["wrap", key]
            assert abs(first-x) < .2 and abs(last-y) < .12 and abs(back-x) < .12
        else:
            assert key == "off" and rows["linear", key][1] > y
        ar, br = (rms(pcm[name], (start, size)) for name in ("A", "extend"))
        want = max(-48, min(12, ar-br)) if min(ar, br) > -70 else 0
        # Same B at the same speed. Its first pass is untrimmed and equal to A.
        ref = rows["peaks", f"x{rate}-before"]
        live = [20*math.log10(p/q) for p, q in zip(rows["peaks", key], ref)]
        print(f"oracle {key} rms={ar:.6f},{br:.6f} gain={want:.6f} "
              f"live={live[0]:.6f},{live[1]:.6f} trimError={trim-want:+.6f}")
        if not ((sa, la, sb, lb) == (start, size, start, size) and reads == count
                and ms == math.floor(size/rate) and abs(a-ar) < .02 and abs(b-br) < .02
                and all(abs(v-want) <= .1 for v in (gain, applied, trim, *live))):
            errors.append(key)
    assert not errors, errors


def check(result, pcm):
    failed = []
    rows = {s.split()[0]: s.split()[1:] for s in result.splitlines()}
    for key, (_, _, _, name, mode, wa, wb) in CASES.items():
        a, b = rms(pcm["A"], wa), rms(pcm[name], wb)
        expected = max(-48, min(12, a-b)) if min(a, b) > -70 else 0
        x, y, u, v, ma, mb, gain, applied, display, peak = map(float, rows[key])
        ok = ((x, y, u, v) == wa+wb and abs(ma-a) < .02 and
              (mb == b or abs(mb-b) < .02) and abs(gain-expected) <= .1 and
              abs(applied-expected) <= .1 and abs(display-wa[1]/CASES[key][1]) < 1)
        if key in ("one", "five"):
            ok = ok and abs(peak-expected) <= .1
        print(f"{key}: reference A={a:.5f} B={b:.5f} gain={expected:.5f} "
              f"applied error={applied-expected:+.5f} {'OK' if ok else 'FAIL'}")
        if not ok:
            failed.append(key)
    assert not failed, failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--lock", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--resize", action="store_true", help="Exercise real edits during MATCH")
    mode.add_argument("--cycles", action="store_true", help="Exercise source cycles inside project loops")
    args = parser.parse_args()
    if not __debug__ or args.lock.name != "REAPER.lock":
        parser.error("C1 requires assertions and the shared REAPER.lock")
    run(args.reaper.resolve(strict=True), args.lock.resolve(), args.resize, args.cycles)
