"""C4. Compare independent 48 kHz zero-round tasks and local float exports.

No renderer patching. The caller provides a locked, independently checked
check_mcp.host with mcp_preroll_export.lua in the QA command loop. The
listen_window helper can also share a reviewed_client with a preceding task.
Run with --model for the host-free signal and comparison checks.
"""
from array import array
import asyncio
import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path
import struct
import sys
import time
import wave
import win32gui
import win32process

from check_mcp import Bridge, ROOT
from check_mcp_writes import review, reviewed_client
from build_lab import assembled_actions

RATE = 48000
SOURCE_FRAMES = 9 * RATE
SCALE = 32767
# Absolute full-scale units. A float32 ULP at 1.0, plus a small margin.
FLOAT_ERROR = 1.3e-7
# Half a code, plus <=0.00189 codes at full scale for six-decimal monitor dB.
CODE_ERROR = .502


def log(label, **values):
    print("C4", label, json.dumps(values, separators=(",", ":"), allow_nan=False), flush=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source(history=True):
    """Asymmetric, isolated timing marks, including both sides of the window."""
    x = array("h", [0]) * (2*SOURCE_FRAMES)

    def burst(ms, frame, length, level):
        for j in range(length):
            i = 2*(48*ms + frame + j)
            x[i] = level if j == 0 else (137*j % 7753)-3876
            if j >= 3:
                x[i+1] = 2673-(233*j % 5281)

    burst(0, 13, 67, 11264)
    burst(17, 71, 43, -8960)
    for start, duration in ((2000, 1000), (4137, 4000)):
        if history:
            for back, shift, height in ((479, 4, -21504), (239, 13, 8192),
                                        (103, 21, -12288), (11, 6, 28672)):
                burst(start-back, shift, 89, height)
            burst(start, -1, 1, -24576)
        burst(start, 301, 113, -10368)
        burst(start+500, 41, 129, 22528)
        burst(start+duration, -31, 31, -4864)
        burst(start+duration, 0, 1, 29440)
    return x


def write_fixture(folder, x):
    assert folder.resolve().parent == ROOT/"build" and folder.name.startswith("MCP-qa-")
    (folder/"Profile/no-fixture").touch(exist_ok=False)
    with wave.open(str(folder/"ticks.wav"), "wb") as f:
        f.setparams((2, 2, RATE, 0, "NONE", "NONE"))
        f.writeframes(x.tobytes())


def project_fixture(extra, audio):
    assert extra == 0 and audio
    rows = ['<REAPER_PROJECT 0.1 "7.86/x64" 0', '  MASTERMUTESOLO 0', '  SAMPLERATE 48000 1 0']
    for i, name in enumerate(("Dry", "Double", "Echo", "Peer1", "Peer2", "Peer3", "Peer4")):
        rows += ["  <TRACK", f'    NAME "{name}"']
        if i < 3:
            rows += ["    <ITEM", "      POSITION 0", "      LENGTH 9", "      FADEIN 1 0",
                     "      FADEOUT 1 0", "      <SOURCE WAVE", '        FILE "ticks.wav"',
                     "      >", "    >"]
        rows.append("  >")
    return "\n".join(rows + [">", ""])


def prediction(x, signal, start, ms, lead, position, delay):
    """Offline reference from input codes, without host audio or fitted offsets."""
    a = (start-lead)*96
    b = (start+ms)*96
    v = array("d", (n/32768 for n in x[a:b]))
    if signal == "Double":
        v = array("d", (2*n for n in v))
    elif signal == "Echo":
        # Direct signal plus a 1/2 tap and 1/4 feedback, no buffer saturation.
        ring = array("d", [0]) * (delay*96)
        for i, n in enumerate(v):
            j = i % len(ring)
            old = ring[j]
            ring[j] = n + old/4
            assert abs(ring[j]) < 4
            v[i] = n + old/2
    else:
        assert signal == "Dry"
    gain = .5 if signal == "Echo" and position != "post_fx" else 1.
    return array("f", (n*gain for n in v[lead*96:]))


def to_db(level):
    return 20*math.log10(level) if level else None


def levels(v):
    return max(map(abs, v)), math.sqrt(math.fsum(n*n for n in v)/len(v))


def report_levels(v):
    return [to_db(n) for n in levels(v)]


def check_levels(v, raw):
    for db, field in zip(report_levels(v), ("sample_peak_dbfs", "rms_dbfs")):
        assert db is not None and abs(db - raw[field]) <= 1e-6, (field, db, raw[field])


def decode_float(buf, frames):
    """Read RIFF chunks, allowing metadata and odd-sized padding."""
    assert buf[:4] == b"RIFF" and buf[8:12] == b"WAVE"
    assert struct.unpack_from("<I", buf, 4)[0] == len(buf)-8
    pos, fmt, data = 12, None, None
    while pos + 8 <= len(buf):
        tag, size = struct.unpack_from("<4sI", buf, pos)
        pos += 8
        assert pos + size <= len(buf)
        if tag == b"fmt ":
            assert fmt is None and size >= 16
            fmt = struct.unpack_from("<HHIIHH", buf, pos)
            assert fmt == (3, 2, RATE, 8*RATE, 8, 32)
        if tag == b"data":
            assert fmt and data is None and size == frames*8
            data = array("f", buf[pos:pos+size])
        pos += size + size % 2
    assert pos == len(buf) and data and all(math.isfinite(n) for n in data)
    return data


def decoded(reply):
    clip, = [part for part in reply.content if part.type == "audio"]
    assert clip.mimeType == "audio/wav"
    buf = base64.b64decode(clip.data, validate=True)
    frames = reply.structuredContent["frames"]
    assert len(buf) == 44 + frames*4
    with wave.open(io.BytesIO(buf)) as f:
        assert (f.getframerate(), f.getnchannels(), f.getsampwidth(), f.getnframes()) == (RATE, 2, 2, frames)
        pcm = array("h", f.readframes(frames))
    assert len(pcm) == frames*2 and -32768 not in pcm
    return pcm


def bound(profile, proc, project_ref):
    assert __debug__ and proc.poll() is None
    lock = Path(os.environ["MARINE_TEST_LOCK"])
    assert lock.name == "REAPER.lock" and lock.read_text("utf8") == os.environ["MARINE_TEST_OWNER"]
    assert Path(os.environ["MARINE_TEST_ROOT"]).resolve() == ROOT
    assert profile.parents[1] == ROOT/"build" and profile.parent.name.startswith("MCP-qa-")
    assert proc.args[1:] == ["-newinst", "-nosplash", "-cfgfile", profile/"reaper.ini", profile.parent/"lab.rpp"]
    bridge = Bridge(profile)
    assert int(bridge.file.read_text("ascii").split()[0]) == proc.pid
    project = bridge.query("project")
    assert project["saved"] and project["name"] == "lab.rpp" and project["project_ref"] == project_ref
    assert project["read_only"] is False
    return profile/"Scripts/MarineMCP"


def confirm(proc, approve):
    hwnd = review(proc.pid)
    assert proc.poll() is None and hwnd
    button = win32gui.GetDlgItem(hwnd, 3 if approve else 2)
    assert button and win32gui.GetParent(button) == hwnd
    assert win32process.GetWindowThreadProcessId(button)[1] == proc.pid
    win32gui.PostMessage(button, 0xF5, 0, 0)
    return hwnd


def closed(proc, root):
    """Running tasks change their title after confirmation. Check those too."""
    assert proc.poll() is None and not list(root.glob("Render-*"))

    def check(hwnd, _):
        if (win32process.GetWindowThreadProcessId(hwnd)[1] == proc.pid and
                win32gui.GetClassName(hwnd) == "MarineMCPReadOnlyDispatcher"):
            title = win32gui.GetWindowText(hwnd)
            assert not any(word in title for word in ("确认本批", "运行中", "本地文件输出"))
    win32gui.EnumWindows(check, None)


async def denied_audio(call, req):
    denied = await call("audio_listen", "AUDIO_NOT_AUTHORIZED", **req, round=0, full_reply=True)
    assert not any(item.type == "audio" for item in denied.content)


def identity(row, req, project_ref):
    assert row["project_ref"] == project_ref and all(row[k] == req[k] for k in ("plan_id", "idempotency_key"))
    assert row["writes_performed"] == 0


async def begin(call, proc, plan, req, project_ref, root, expected, destination=None):
    closed(proc, root)
    assert plan["state"] == "previewed" and plan["writes_performed"] == 0
    result = await call("changes_apply", **req, full=True)
    identity(result, req, project_ref)
    if plan["confirmation"] == "required":
        assert result["state"] == "awaiting_confirmation" and not list(root.glob("Render-*"))
        await denied_audio(call, req)
        if destination is not None:
            assert not destination.exists()
        confirm(proc, True)
    else:
        assert plan["confirmation"] == "automatic" and result["state"] == "rendering" and destination is None
    until = time.monotonic()+45
    busy = 0
    while result["state"] in ("awaiting_confirmation", "rendering"):
        assert time.monotonic() < until
        await asyncio.sleep(max(.06, result.get("retry_after_ms", 0)/1000))
        try:
            result = await call("changes_status", idempotency_key=req["idempotency_key"], full=True)
        except AssertionError as exc:
            # reviewed_client asserts on every unexpected error. Observe only
            # a busy status query, never resubmit a write or change ownership.
            diagnostic = exc.args[0] if exc.args else None
            if not isinstance(diagnostic, tuple) or diagnostic[:2] != ("changes_status", "HOST_BUSY"):
                raise
            busy += 1
            log("status", error="HOST_BUSY", query=busy, original_key=True, replay=False)
            if busy >= 3:
                raise
            await asyncio.sleep(.5)
            continue
        identity(result, req, project_ref)
    assert result["state"] == expected
    if busy:
        log("resolved", queries=busy, plan_matched=True, state=expected, writes=result["writes_performed"])
    return result


def scope_for(window, lead, recipient="mcp_client"):
    return dict(max_rounds=0, duration_seconds=90, delivery="compare_only",
                render=dict(window, pre_roll_ms=lead, recipient=recipient))


def point(data, window, lead):
    assert all(data[k] == v for k, v in window.items())
    assert data.get("track_ref") == window.get("track_ref")
    assert (data["sample_rate_hz"], data["channels"], data.get("pre_roll_ms", 0)) == (RATE, 2, lead)


async def listen_window(call, profile, proc, project_ref, key, window, *, pre_roll_ms=0, previous=None):
    """One authorized PCM16 read on the caller's live, reviewed QA connection."""
    root = bound(profile, proc, project_ref)
    assert set(window) <= {"position", "track_ref", "start_ms", "duration_ms"}
    if previous is not None:
        assert previous["idempotency_key"] != key
        old = await call("changes_status", previous.get("error"),
                         idempotency_key=previous["idempotency_key"], full=True)
        identity(old, previous, project_ref)
        assert old["state"] in ("compared", "cancelled", "rejected")
        await denied_audio(call, {k: previous[k] for k in ("plan_id", "idempotency_key")})
    scope = scope_for(window, pre_roll_ms)
    plan = await call("changes_preview", project_ref=project_ref, operations=[], scope=scope, full=True)
    assert "WAV" in plan["confirmation_text"]
    assert ("预热" in plan["confirmation_text"]) == bool(pre_roll_ms)
    point(plan["scope"]["render"], window, pre_roll_ms)
    assert plan["scope"]["render"]["recipient"] == "mcp_client"
    req = dict(plan_id=plan["plan_id"], idempotency_key=key)
    started = await begin(call, proc, plan, req, project_ref, root, "authorized")
    audio = started["audio"]
    point(audio, window, pre_roll_ms)
    assert audio["model"] == "reaper_offline" and "candidate" not in audio
    assert len(list(root.glob("Render-*"))) == 1
    if previous is not None:
        assert previous["plan_id"] != req["plan_id"]
        await denied_audio(call, {k: previous[k] for k in ("plan_id", "idempotency_key")})
    reply = await call("audio_listen", **req, round=0, full_reply=True)
    meta = reply.structuredContent
    point(meta, window, pre_roll_ms)
    assert meta["plan_id"] == req["plan_id"] and meta["project_ref"] == project_ref
    assert (meta["round"], meta["paired_round"], meta["format"]) == (0, 0, "PCM16")
    raw = audio["baseline"]
    assert raw["frames"] == meta["frames"] == 48 * window["duration_ms"]
    samples = decoded(reply)
    done = await call("changes_apply", **req, select_round=0, full=True)
    identity(done, req, project_ref)
    assert done["state"] == "compared" and done["selected_round"] == 0
    assert done["audio"] == audio
    closed(proc, root)
    await denied_audio(call, req)
    bound(profile, proc, project_ref)
    return dict(samples=samples, meta=meta, raw=raw, req=req, done=done)


async def export(call, profile, proc, ref, stem, window):
    root = bound(profile, proc, ref)
    dest = profile.parent / "Media" / (stem + ".wav")
    assert not dest.exists() and dest.resolve().parent == profile.parent/"Media"
    operation = dict(op="project.render", stem=stem, **window)
    plan = await call("changes_preview", project_ref=ref, operations=[operation], full=True)
    assert plan["window"]["recipient"] == "local" and plan["window"]["file"] == "Media/" + dest.name
    assert "不覆盖" in plan["confirmation_text"]
    point(plan["window"], window, 0)
    req = dict(plan_id=plan["plan_id"], idempotency_key=stem)
    result = await begin(call, proc, plan, req, ref, root, "exported", dest)
    assert result["files_created"] == 1 and result["window"] == plan["window"]
    closed(proc, root)
    await denied_audio(call, req)
    data = dest.read_bytes()
    samples = decode_float(data, window["duration_ms"]*48)
    raw = result["audio"]
    check_levels(samples, raw)
    assert raw["over_0_dbfs"] == (max(map(abs, samples)) > 1)
    assert ("SAMPLE_PEAK_OVER_0_DBFS" in result["warnings"]) == raw["over_0_dbfs"]
    # A new preview cannot overwrite these exact bytes, even under the old stem.
    collision = await call("changes_preview", "OUTPUT_EXISTS", project_ref=ref, operations=[operation])
    assert collision["writes_performed"] == 0 and "plan_id" not in collision
    assert dest.read_bytes() == data
    return dict(samples=samples, raw=raw, size=len(data), file=digest(data))


async def refusals(call, profile, proc, ref, tracks, check):
    root = bound(profile, proc, ref)
    window = dict(position="post_fx", track_ref=tracks["Dry"], start_ms=17, duration_ms=20)
    output = dict(op="project.render", stem="Rejected", **window)

    async def reject(label, ops, scope=None, error="INVALID_ARGUMENTS"):
        kwargs = {"scope": scope} if scope else {}
        row = await call("changes_preview", error, project_ref=ref, operations=ops, **kwargs)
        assert row["writes_performed"] == 0 and "plan_id" not in row
        log("rejected", case=label, error=row["error"], path=row.get("path"), reason=row.get("reason"))
        check()

    for start, lead in ((0, 1), (17, 18), (4137, 4001), (4137, -1)):
        await reject(f"{start}-lead{lead}", [], scope_for(dict(window, start_ms=start), lead))
    for ms in (19, 4001):
        await reject(f"length{ms}", [], scope_for(dict(window, duration_ms=ms), 0))
    await reject("export-pre", [dict(output, pre_roll_ms=17)])
    await reject("export-recipient", [dict(output, recipient="mcp_client")])
    await reject("export-render-scope", [output], dict(scope_for(window, 17), max_rounds=1),
                 "UNSUPPORTED_RENDER_OPERATION")
    await reject("export-scope", [output], dict(max_rounds=1, duration_seconds=90, delivery="compare_only"),
                 "STANDALONE_OUTPUT_REQUIRED")
    await reject("outside", [dict(output, stem="../no")])
    plan = await call("changes_preview", project_ref=ref, operations=[output])
    req = dict(plan_id=plan["plan_id"], idempotency_key="decline")
    first = await call("changes_apply", **req, full=True)
    identity(first, req, ref)
    assert first["state"] == "awaiting_confirmation" and not list(root.glob("Render-*"))
    await denied_audio(call, req)
    hwnd = confirm(proc, False)
    for _ in range(100):
        if not win32gui.IsWindow(hwnd):
            break
        await asyncio.sleep(.03)
    assert not win32gui.IsWindow(hwnd)
    declined = await call("changes_status", "USER_DECLINED", idempotency_key="decline", full=True)
    identity(declined, req, ref)
    assert declined["state"] == "rejected"
    check()
    log("refusal", case="file", state=declined["state"], error=declined["error"])
    scope = scope_for(window, 17, "local")
    plan = await call("changes_preview", project_ref=ref, operations=[], scope=scope)
    assert "WAV" not in plan["confirmation_text"]
    req = dict(plan_id=plan["plan_id"], idempotency_key="metrics")
    result = await begin(call, proc, plan, req, ref, root, "authorized")
    raw = result["audio"]["baseline"]
    assert raw["valid"] and raw["frames"] == 960
    await denied_audio(call, req)
    done = await call("changes_apply", **req, select_round=0, full=True)
    identity(done, req, ref)
    assert done["state"] == "compared"
    await denied_audio(call, req)
    check()
    log("refusal", case="local", error="AUDIO_NOT_AUTHORIZED", raw=raw)


def compare(left, right, threshold):
    assert len(left) == len(right) and len(left) % 2 == 0
    errors = array("d", (abs(a-b) for a, b in zip(left, right)))
    first, last, bad = None, None, 0
    for i, err in enumerate(errors):
        if err > threshold:
            if first is None:
                first = i // 2
            last = i // 2
            bad += 1
    maximum, rms = levels(errors)
    return dict(max_abs=maximum, rms=rms, first_frame=first, last_frame=last, over=bad)


def features(v):
    def channel(values):
        active = [i for i, n in enumerate(values) if abs(n) > 1/SCALE]
        peak = max(map(abs, values))
        at = next(i for i, n in enumerate(values) if abs(n) == peak)
        return [active[0], active[-1], len(active), at, peak] if active else None
    return [channel(v[c::2]) for c in (0, 1)]


def check_monitor(pcm, samples, db):
    assert db <= 0 and math.isfinite(db)
    gain = 10**(db/20)
    assert abs(db+20*math.log10(max(1., max(map(abs, samples))))) <= 1e-6
    corrected = array("d", (n/(SCALE*gain) for n in pcm))
    return corrected, compare(pcm, array("d", (n*gain*SCALE for n in samples)), CODE_ERROR)


def record(key, row, signal, window, lead, expected, elapsed, trim=0):
    """Never shift for a best fit. Only the separately authorized reference is cut."""
    pcm = "meta" in row
    raw = row["raw"]
    data = row["samples"]
    frames = window["duration_ms"]*48
    assert len(data) == 2*(frames+trim*48)
    values = data[trim*96:]
    peak, rms = report_levels(expected)
    if pcm:
        gain = row["meta"]["monitor_gain_db"]
        v, error = check_monitor(values, expected, gain)
        details = dict(format="PCM16", paired_round=row["meta"]["paired_round"], gain_db=gain,
                       full_scale_codes=sum(abs(n) == SCALE for n in values), units="codes")
    else:
        v, error = values, compare(values, expected, FLOAT_ERROR)
        details = dict(format="float32", bytes=row["size"], file=row["file"], units="FS")
    row["aligned"] = v
    row["threshold"] = CODE_ERROR/(SCALE*10**(gain/20)) if pcm else FLOAT_ERROR
    raw_db = [raw["sample_peak_dbfs"], raw["rms_dbfs"]]
    limit = row["threshold"]
    spans = sorted({min(frames, i) for i in (0, 1, 208, 816, 960, 1024, 4800, 5760, 12000,
                                             24000, 48000, 96000, frames)})
    blocks = []
    for a, b in zip(spans, spans[1:]):
        p = slice(2*a, 2*b)
        blocks.append([a, b, max(abs(x-y) for x, y in zip(v[p], expected[p]))])
    log("window", key=key, signal=signal, position=window["position"], rate=RATE, channels=2,
        start=window["start_ms"]*48, frames=frames, lead_ms=lead, trim_ms=trim, seconds=elapsed,
        raw_full_dbfs=raw_db, predicted_target_dbfs=[peak, rms], received_target_dbfs=report_levels(v),
        channels_activity=features(v), content=digest(values), error=error, blocks_fs=blocks, **details)
    assert error["over"] == 0 and all(b[2] <= limit for b in blocks), key
    if not trim:
        check_levels(expected, raw)


def pair(tag, left, right, match=True):
    threshold = left["threshold"] + right["threshold"]
    diff = compare(left["aligned"], right["aligned"], threshold)
    row = dict(pair=tag, threshold_fs=threshold, **diff)
    if "meta" in left and "meta" not in right:
        gain = 10**(left["meta"]["monitor_gain_db"]/20)
        codes = array("d", (v*SCALE*gain for v in right["aligned"]))
        row["codes"] = compare(left["samples"], codes, CODE_ERROR)
    log("pair", **row)
    if match:
        assert diff["over"] == 0 and row.get("codes", {}).get("over", 0) == 0, tag


def model():
    x = source()
    def predict(sig, lead):
        return prediction(x, sig, 2000, 1000, lead, "post_fx", 120)
    for signal in ("Dry", "Double"):
        assert predict(signal, 0) == predict(signal, 2000)
    cold = predict("Echo", 0)
    warm = [predict("Echo", lead) for lead in (17, 250, 2000)]
    assert len({digest(v) for v in [cold, *warm]}) == 4
    assert len({max(map(abs, v)) for v in [cold, *warm]}) == 1
    for v in (cold, *warm, predict("Double", 0)):
        div = max(1., max(map(abs, v)))
        gain = round(-20*math.log10(div), 6)
        pcm = array("h", (int(math.copysign(math.floor(abs(z)*SCALE/div+.5), z)) for z in v))
        assert not check_monitor(pcm, v, gain)[1]["over"]
        swapped = array("h", pcm)
        swapped[0::2], swapped[1::2] = pcm[1::2], pcm[0::2]
        for shifted in (pcm[2:]+pcm[:2], pcm[2048:]+pcm[:2048], swapped, array("h", reversed(pcm))):
            assert check_monitor(shifted, v, gain)[1]["over"]
        pcm[0] += 1
        assert check_monitor(pcm, v, gain)[1]["over"]
    print("Model: equal peaks, four distinct Echo histories, >0 dBFS, 1 code, swapped channels and shifts detected")


CASES = {
    "control": [("dry", "Dry", "post_fx", 2000, 1000, (2000,)),
                ("twice", "Double", "post_fx", 2000, 1000, (2000,))],
    "memory": [("tap", "Echo", "post_fx", 2000, 1000, (17, 250, 2000))],
    "bounds": [("origin", "Echo", "master", 0, 20, ()),
               ("early", "Echo", "post_fader", 17, 20, (17,)),
               ("limit", "Echo", "post_fader", 4137, 4000, (4000,))],
}


async def exercise(profile, qa, proc, x, group, delay, owned):
    owned()
    root = profile/"Scripts/MarineMCP"
    lab, media = profile.parent, profile.parent/"Media"
    assert lab.parent == ROOT/"build" and lab.name.startswith("MCP-qa-")
    assert (profile/"UserPlugins/reaper_marine_read.dll").read_bytes() == (ROOT/"build/reaper_marine_read.dll").read_bytes()
    for name, body in assembled_actions().items():
        assert (root/name).read_text("utf8") == body
    with wave.open(str(lab/"ticks.wav")) as f:
        assert (f.getframerate(), f.getnchannels(), f.getsampwidth(), f.getnframes()) == (RATE, 2, 2, SOURCE_FRAMES)
        assert f.readframes(SOURCE_FRAMES) == x.tobytes()
    media.mkdir(exist_ok=False)
    assert qa(f"c4Setup {delay}") == "ready"
    await asyncio.sleep(1.6)  # Let the fixture's delayed JS edit finish, before the first snapshot.
    assert qa("c4Mark") == "C4 sources"
    qa("save")
    qa("review")
    state = qa("c4Facts")
    assert state.split("|")[1:5] == ["0", "C4 sources", "-", "0"]
    originals = {p: digest(p.read_bytes()) for p in (lab/"lab.rpp", lab/"ticks.wav")}
    binding = (root/"session.txt").read_bytes()
    files = {}
    log("fixture", group=group, pid=proc.pid, state=digest(state.encode()), status=state.split("|")[:10],
        source=digest(x), rpp=originals[lab/"lab.rpp"], delay_ms=delay, feedback_db=-12,
        wet_db=-6, dry_db=0, double_db=6, double_limit=12, echo_fader=.5)

    def check():
        owned()
        assert qa("c4Facts") == state
        assert (root/"session.txt").read_bytes() == binding
        assert all(digest(p.read_bytes()) == sha for p, sha in originals.items())
        assert set(media.iterdir()) == set(files)
        assert all(digest(p.read_bytes()) == sha for p, sha in files.items())
        closed(proc, root)

    async with reviewed_client(profile) as call:
        project = await call("project_get")
        assert project["saved"] and not project["dirty"] and project["confirmation_required"]
        ref = project["project_ref"]
        rows = (await call("tracks_list", project_ref=ref, fields=["track_ref"]))["tracks"]
        tracks = {row["name"]: row["track_ref"] for row in rows}
        assert len(tracks) == 7
        check()
        if group == "bounds":
            await refusals(call, profile, proc, ref, tracks, check)

        async def run_case(tag, signal, position, start, ms, leads):
            window = dict(position=position, start_ms=start, duration_ms=ms)
            if position != "master":
                window["track_ref"] = tracks[signal]
            order = [("A", 0), *((f"B{h}", h) for h in leads), ("C", 0)]
            if group == "memory":
                order.extend((f"R{h}", h) for h in leads)
            forward = {}
            predicted = {h: prediction(x, signal, start, ms, h, position, delay) for h in (0, *leads)}
            for direction in ("fwd", "rev"):
                results = {}
                previous = None
                for action, lead in (order if direction == "fwd" else reversed(order)):
                    key = f"{tag}_{direction}_{action}"
                    check()
                    before = time.monotonic()
                    if action[0] in "AB":
                        row = await listen_window(call, profile, proc, ref, key, window, pre_roll_ms=lead,
                                                  previous=previous)
                        previous = row["done"]
                    else:
                        extended = dict(window, start_ms=start-lead, duration_ms=ms+lead)
                        row = await export(call, profile, proc, ref, key, extended)
                        files[media/(key+".wav")] = row["file"]
                    elapsed = time.monotonic()-before
                    check()
                    trim = lead if action.startswith("R") else 0
                    record(key, row, signal, window, lead-trim, predicted[lead], elapsed, trim)
                    if trim:
                        complete = prediction(x, signal, start-trim, ms+trim, 0, position, delay)
                        check_levels(complete, row["raw"])
                        assert compare(row["samples"], complete, FLOAT_ERROR)["over"] == 0
                    results[action] = row
                    if direction == "rev":
                        pair(f"{tag}_repeat_{action}", forward[action], row)
                        shift = compare(forward[action]["samples"], row["samples"], 0.)
                        log("repeat", key=key, difference=shift, units="codes" if "meta" in row else "FS",
                            peak_rms_delta_db=[row["raw"][k]-forward[action]["raw"][k]
                                               for k in ("sample_peak_dbfs", "rms_dbfs")])
                if direction == "fwd":
                    forward = results
                prefix = tag+"_"+direction
                pair(prefix+"_AC", results["A"], results["C"])
                for h in leads:
                    b = results[f"B{h}"]
                    same = predicted[h] == predicted[0]
                    pair(prefix+f"_AB{h}", results["A"], b, same)
                    pair(prefix+f"_B{h}C", b, results["C"], same)
                    if f"R{h}" in results:
                        pair(prefix+f"_B{h}R{h}", b, results[f"R{h}"])
        for case in CASES[group]:
            await run_case(*case)
        check()
        assert (await call("project_get"))["project_ref"] == ref
        log("verified", pid=proc.pid, files=len(files), unchanged=digest(state.encode()),
            outputs=sorted(p.name for p in files), workers=0)
    qa("exit")
    assert proc.wait(timeout=8) == 0


def matrix(core, exe, dll, owned, group, delay=120, history=True):
    """Run only in a guarded host with private fixture commands installed."""
    import build_lab
    from unittest.mock import patch
    assert __debug__ and sys.byteorder == "little" and group in CASES
    owned()
    x = source(history)
    with patch.object(build_lab, "make_audio", lambda folder: write_fixture(folder, x)), \
         patch.object(build_lab, "fixture", project_fixture):
        with core.host(exe, dll, None, size=7, audio=True) as env:
            asyncio.run(exercise(*env, x, group, delay, owned))


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] != ["--model"]:
        raise SystemExit("Use --model or call matrix() under a locked, PID-checked QA host.")
    model()
