"""W3. Sample-level checks for synthetic, isolated REAPER audition workers.
Run only inside a locked test harness with a verified profile, PID and binding.
The existing check_mcp_render test and its assertions remain unchanged.
"""
import array
import asyncio
import base64
from contextlib import asynccontextmanager
import hashlib
import io
import json
import math
import runpy
import struct
import sys
import time
from unittest.mock import patch
import wave

import win32gui
import win32process

import check_mcp_writes as writes
import build_lab
from build_lab import assembled_actions


# In the controlled experiment only, remove idle dummy-device callbacks.
# This is injected before the first edit in an already authorized QA worker.
STALL = r'''
  if n==1 and request:find(" p,",1,true) then
    assert(root:match("/build/MCP%-qa%-[^/]+/Profile/Scripts/MarineMCP/Render%-%x+/$"))
    assert(r.get_ini_file():gsub("\\","/")==root.."reaper.ini")
    assert(select(2,r.EnumProjects(-1,"")):gsub("\\","/")==project)
    assert(r.GetPlayState()==0 and select(2,r.GetAudioDeviceInfo("MODE"))=="Dummy Audio")
    r.Audio_Quit()
  end
'''

# Collect the worker state only once its output has been rendered and read.
# The observer consumes each original output in place and immediately unlinks it.
OBSERVE = r'''
  if request:find(" p,",1,true) then
    local t,idx=r.GetTrack(0,1),0
    local _,child=r.TrackFX_GetNamedConfigParm(t,0,"container_item.0")
    if tonumber(child) then idx=tonumber(child) end
    local k=r.TrackFX_GetParamFromIdent(t,idx,":wet")
    local folder,master=r.GetTrack(0,0),r.GetMasterTrack(0)
    local path=select(2,r.EnumProjects(-1,"")):gsub("\\","/")
    local line={wet=r.TrackFX_GetParamNormalized(t,idx,k),trim=r.TrackFX_GetParam(t,idx,0),
      limit=r.TrackFX_GetParam(t,idx,1),bus=r.GetMediaTrackInfo_Value(folder,"D_VOL"),
      reopened=path==project and 0 or 1,idx=idx,
      fader=r.GetMediaTrackInfo_Value(t,"D_VOL"),folder=r.TrackFX_GetParam(folder,0,0),
      master=r.TrackFX_GetParam(master,0,0),start=w.start_ms,duration=w.duration_ms,
      lead=lead,frames=#pcm/8}
    local f=assert(io.open(root.."audit-"..n..".txt","wb"))
    for key,v in pairs(line) do assert(f:write(key," ",string.format("%.17g",v),"\n")) end
    assert(f:close())
  else
    os.remove(target)
  end
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def input_pcm(profile):
    assert profile.parent.name.startswith("MCP-qa-") and profile.parents[1] == ROOT/"build"
    assert (profile/"UserPlugins"/dll.name).read_bytes() == dll.read_bytes()
    assert b"mode=4" in (profile/"reaper.ini").read_bytes().splitlines()
    with wave.open(str(profile.parent/"kick.wav"), "rb") as source:
        assert source.getframerate() == 48000 and source.getnframes() == 192000
        assert source.getsampwidth() == source.getnchannels() == 2
        return array.array("h", source.readframes(192000))


def worker_output(folder, n, frames, skip):
    path, = folder.glob(f"round{n}_*.wav")
    assert path.resolve().parent == folder.resolve()
    buf = path.read_bytes()
    path.unlink()
    assert buf[:4] == b"RIFF" and buf[8:12] == b"WAVE"
    pos, fmt = 12, False
    while pos+8 <= len(buf):
        name, length = struct.unpack_from("<4sI", buf, pos)
        pos += 8
        if name == b"fmt ":
            fmt = struct.unpack_from("<HHIIHH", buf, pos) == (3, 2, 48000, 384000, 8, 32)
        if name == b"data":
            assert fmt and length == (frames+skip)*8 and pos+length <= len(buf)
            return array.array("f", buf[pos+skip*8:pos+length])
        pos += length+length%2
    raise AssertionError("missing data chunk")


def peak(samples, start=0):
    value = max(map(abs, samples))
    pos = next(i for i, v in enumerate(samples) if abs(v) == value)
    return value, start+pos//2, pos%2


def levels(pcm):
    return max(map(abs, pcm)), math.sqrt(math.fsum(x*x for x in pcm)/len(pcm))


def inspect(profile, source, reply, audio, tag, n, wet, start, ms, lead, position,
            paired=None, pair_peak=1., additional_gain=1., limit_db=0., baseline=None, graph=False):
    """Scan every channel and every frame. Save scalar evidence before asserting."""
    folder, = (profile/"Scripts/MarineMCP").glob("Render-*")
    assert folder.resolve().parent == profile/"Scripts/MarineMCP"
    frames = ms*48
    actual = reply.structuredContent
    blob, = [item for item in reply.content if item.type == "audio"]
    buf = base64.b64decode(blob.data, validate=True)
    assert blob.mimeType == "audio/wav" and len(buf) == frames*4+44
    with wave.open(io.BytesIO(buf)) as wav:
        assert wav.getframerate() == 48000 and wav.getnframes() == frames
        assert wav.getnchannels() == wav.getsampwidth() == 2
        monitor = array.array("h", wav.readframes(frames))
    raw = baseline if baseline is not None else worker_output(folder, n, frames, lead*48)
    copy = dict((key, float(val)) for key, val in
                map(str.split, (folder/f"audit-{n}.txt").read_text("ascii").splitlines()))
    x = source[2*start*48:2*(start+ms)*48]
    assert len(x) == len(raw) == len(monitor) == frames*2
    k = additional_gain/32768/{"master": 8, "post_fx": 1, "post_fader": 2}[position]
    if graph:
        assert position == "master" and copy["notes"] == 24576 and copy["item_bytes"] > 500000
        assert copy["recv"] == .5 and copy["sends"] == 2
        k *= 1.5  # A second post-fader path through the silent sibling.
    target = k*(1+wet)
    if limit_db:
        limit = 32768*2**(limit_db/6)
        want = array.array("d", (k*(v*(1-wet)+wet*min(limit, max(-limit, 2*v))) for v in x))
    else:
        want = array.array("d", (target*v for v in x))
    error = array.array("d", (abs(a-b) for a, b in zip(raw, want)))
    cuts = sorted(set(min(frames, i) for i in (0, 1, 32, 128, 256, 512, 960, 1024, 2048, 4800, 24000, frames)))
    spans = []
    for a, b in zip(cuts, cuts[1:]):
        section = slice(2*a, 2*b)
        spans.append([a, b, *peak(raw[section], a), max(error[section]), *peak(monitor[section], a)])
    measured, rms = levels(raw)
    divisor = max(pair_peak, measured, 1.)
    quantization = max(abs(a*32767/divisor-b) for a, b in zip(raw, monitor))
    predicted = max(abs(a*32767/divisor-b) for a, b in zip(want, monitor))
    pcode, at, channel = peak(monitor)
    issues = []
    if (actual["round"], actual["paired_round"], actual["position"], actual["frames"],
            actual["start_ms"], actual["duration_ms"], actual.get("pre_roll_ms", 0)) != (
            n, n if paired is None else paired, position, frames, start, ms, lead):
        issues.append("metadata")
    if abs(copy["wet"]-wet) > 1e-6 or copy["frames"] != frames:
        issues.append("worker")
    if "trim" in copy and (abs(copy["trim"]-6) > 1e-5 or abs(copy["limit"]-limit_db) > 1e-5
                           or copy["folder"] != -6 or copy["master"] != -6 or copy["fader"] != .5
                           or abs(copy["bus"]-additional_gain) > 1e-6):
        issues.append("copy_chain")
    if abs(actual["monitor_gain_db"]+20*math.log10(divisor)) > 1e-6:
        issues.append("pair")
    if abs(audio["sample_peak_dbfs"]-20*math.log10(measured)) > 1e-5:
        issues.append("peak")
    if abs(audio["rms_dbfs"]-20*math.log10(rms)) > 1e-5:
        issues.append("rms")
    if quantization > .502:
        issues.append("quantization")
    if max(error) > 1e-6:
        issues.append("render")
    if predicted > .55:
        issues.append("source_to_monitor")
    row = dict(tag=tag, n=n, wet=wet, position=position, paired=actual["paired_round"],
               copy=copy, float_peak=peak(raw), target_peak=max(map(abs, want)),
               rms=rms, stats=[audio["sample_peak_dbfs"], audio["rms_dbfs"]],
               origin=[start, ms, lead], i16=[pcode, at, channel], first=[raw[0], raw[1]],
               at120=[raw[240], raw[241]], monitor_gain_db=actual["monitor_gain_db"],
               frames=frames, float_error=max(error), quant_error_lsb=quantization,
               target_error_lsb=predicted, spans=spans, issues=issues)
    if issues:
        bad = [i//2 for i, e in enumerate(error) if e > 1e-6]
        row["mismatch"] = [bad[0], bad[-1], len(set(bad))] if bad else []
        row["fit"] = {} if limit_db else {
            span: [max(abs(a-b*k*(1+wet+(1-wet)*max(0, 1-(i//2+offset+lead*48)/span)))
                       for i, (a, b) in enumerate(zip(raw[:8192], x))) for offset in (0, 1)]
            for span in (128, 256, 512, 1024, 2048, 4096)
        }
    print("MEASURE", json.dumps(row, separators=(",", ":")), flush=True)
    return issues


def observe(profile, stall=False, graph=False):
    worker = profile/"Scripts/MarineMCP/Render.lua"
    body = worker.read_text("utf8")
    assert body == assembled_actions()["Render.lua"]
    print("Loaded Render.lua", sha(worker), flush=True)
    anchor = "  os.remove(target)\n  return pcm"
    assert body.count(anchor) == 1
    if stall:
        hook = "local function run(n,request)\n"
        assert body.count(hook) == 1
        body = body.replace(hook, hook+STALL)
    observer = OBSERVE
    if graph:
        observer = observer.replace("    local f=assert", r'''
    local recv=r.GetTrack(0,2)
    local notes=assert(r.GetTrackMediaItem(r.GetTrack(0,6),0))
    local ok,chunk=r.GetItemStateChunk(notes,"",false)
    assert(ok and r.GetTrackSendInfo_Value(recv,-1,0,"P_SRCTRACK")==t)
    line.notes=select(2,r.MIDI_CountEvts(r.GetActiveTake(notes)))
    line.item_bytes=#chunk
    line.recv=r.GetTrackSendInfo_Value(recv,-1,0,"D_VOL")
    line.sends=r.GetTrackNumSends(t,0)
    local f=assert''')
    worker.write_text(body.replace(anchor, observer+"\n  return pcm"), "utf8")
    print("Post-render observer", sha(worker), flush=True)


def original(stall=False):
    client = writes.reviewed_client
    errors = []

    @asynccontextmanager
    async def recorded(profile):
        source = input_pcm(profile)
        observe(profile, stall)
        latest = {}
        async with client(profile) as call:
            async def measured(name, *args, **kw):
                value = await call(name, *args, **kw)
                if kw.get("idempotency_key") == "wet":
                    if name == "changes_status" and value["state"] == "candidate":
                        latest.update(value["audio"])
                    if name == "audio_listen" and kw.get("full_reply"):
                        n = kw["round"]
                        if n == 1:
                            folder, = (profile/"Scripts/MarineMCP").glob("Render-*")
                            raw = worker_output(folder, 0, 192000, 0)
                            level, rms = levels(raw)
                            print("BASE_FLOAT", peak(raw), rms, latest["baseline"], flush=True)
                            if abs(level-.0625) > 1e-6:
                                errors.append("baseline")
                        errors.extend(inspect(profile, source, value, latest["candidate"], "original",
                                              n, [None, 0., .5][n], 0, 4000, 0, "master"))
                return value
            yield measured

    script = ROOT/"tests/check_mcp_render.py"
    with patch.object(writes, "reviewed_client", recorded):
        sys.argv = [str(script), "--reaper", str(exe), "--dll", str(dll)]
        runpy.run_path(str(script), run_name="__main__")
    assert not errors, errors


def asymmetric_audio(folder):
    """A non-periodic stereo reference with signal at sample zero."""
    assert folder.parent == ROOT/"build" and folder.name.startswith("MCP-qa-")
    make_audio(folder)
    stereo = array.array("h")
    for i in range(192000):
        stereo.extend((8192-(i*137 % 15043), (i*199 % 9353)-4971))
    with wave.open(str(folder/"kick.wav"), "wb") as wav:
        wav.setparams((2, 2, 48000, 0, "NONE", ""))
        wav.writeframes(stereo.tobytes())


async def matrix(profile, qa, proc, nested=False, graph=False):
    source = input_pcm(profile)
    observe(profile, stall=not graph, graph=graph)
    root = profile/"Scripts/MarineMCP"
    qa("renderSetup")
    if nested:
        assert qa("wetNested") == "nested"
        assert source[0] != source[1] and source[0] != source[960]
    if graph:
        peers = qa("wetGraph")
        print("PEERS", peers, flush=True)
    await asyncio.sleep(1.5)  # Allow the fixture's own delayed JS undo entries.
    # Native setup calls bypass the editor. Register the complete initial graph
    # before measuring whether one undo restores it.
    assert qa("wetMark") == "W3 fixture"
    qa("save")
    qa("review")
    errors = []
    async with writes.reviewed_client(profile) as call:
        project = (await call("project_get"))["project_ref"]
        ids = (await call("tracks_list", project_ref=project, fields=["track_ref"]))["tracks"]
        kick, bus = ids[1]["track_ref"], ids[0]["track_ref"]
        tree = (await call("fx_list", project_ref=project, track_refs=[kick]))["tracks"][0]["fx"]
        assert len(tree) == 1+int(nested)
        if nested:
            assert tree[0]["container"] and tree[1]["parent_fx_ref"] == tree[0]["fx_ref"]
        fx = tree[-1]["fx_ref"]
        params = (await call("fx_list", project_ref=project, fx_ref=fx, full=True))["tracks"][0]["fx"][0]["parameters"]
        wet = next(p for p in params if p["name"] == "Wet")
        limit = next(p for p in params if p["index"] == 1)
        assert wet["value_normalized"] == 1 and abs(limit["value_normalized"]-.5) < 1e-6
        wet_op = dict(op="fx.set_param", fx_ref=fx, param_ref=wet["param_ref"], range_normalized=[0, 1])
        # Use the host's advertised detents for the fixed clip control.
        assert limit["writable_enum"]
        clip = next(s for s in limit["options"] if float(s) == -30)
        clip_op = dict(op="fx.set_param", fx_ref=fx, param_ref=limit["param_ref"], value_display=clip)
        gain_op = dict(op="track.set_gain", track_ref=bus, delta_db_range=[-4, 3])

        async def task(key, values, start=0, ms=4000, lead=0, position="master", mixed=False):
            owned()
            assert not list(root.glob("Render-*"))
            initial = qa("state")
            before = qa("wetFacts").split("|")
            assert len(before) == 57 and before[-2] == "W3 fixture"
            window = dict(position=position, start_ms=start, duration_ms=ms, recipient="mcp_client")
            if position != "master":
                window["track_ref"] = kick
            if lead:
                window["pre_roll_ms"] = lead
            scope = dict(max_rounds=len(values), duration_seconds=180, delivery="apply_selected", render=window)
            ops = [gain_op, wet_op, clip_op] if mixed else [wet_op]
            plan = await call("changes_preview", project_ref=project, operations=ops, scope=scope)
            assert plan["state"] == "previewed" and plan["writes_performed"] == 0
            req = dict(plan_id=plan["plan_id"], idempotency_key=key)
            assert (await call("changes_apply", **req))["state"] == "awaiting_confirmation"
            await call("audio_listen", "AUDIO_NOT_AUTHORIZED", **req, round=0)
            hwnd = writes.review(proc.pid)
            assert hwnd and proc.poll() is None and win32process.GetWindowThreadProcessId(hwnd)[1] == proc.pid
            button = win32gui.GetDlgItem(hwnd, 3)
            assert win32gui.GetParent(button) == hwnd and win32process.GetWindowThreadProcessId(button)[1] == proc.pid
            win32gui.PostMessage(button, 0xf5, 0, 0)

            async def ready(state):
                tick = time.monotonic()
                for _ in range(350):
                    await asyncio.sleep(.1)
                    status = await call("changes_status", idempotency_key=key)
                    if status["state"] not in ("rendering", "awaiting_confirmation"):
                        break
                assert status["state"] == state and status["plan_id"] == req["plan_id"], status
                print("RENDER", key, state, round(time.monotonic()-tick, 4), flush=True)
                return status

            # As in the original, no audio_listen before proposal 1.
            base = (await ready("authorized"))["audio"]["baseline"]
            folder, = root.glob("Render-*")
            assert folder.resolve().parent == root
            frozen = sha(folder/"snapshot.rpp")
            for n, setting in enumerate(values, 1):
                gain, value = setting if mixed else (0, setting)
                proposal = dict(round=n, values=list(setting) if mixed else [setting])
                assert (await call("changes_apply", **req, proposal=proposal))["state"] == "rendering"
                status = await ready("candidate")
                reply = await call("audio_listen", **req, full_reply=True, round=n)
                if n == 1:
                    heard = status["audio"]
                    baseline = worker_output(folder, 0, ms*48, lead*48)
                assert sha(folder/"snapshot.rpp") == frozen and status["audio"]["baseline"] == base
                assert not list(folder.glob("candidate*.rpp"))
                issues = inspect(profile, source, reply, status["audio"]["candidate"], key, n, value,
                                 start, ms, lead, position, additional_gain=10**(gain/20),
                                 limit_db=float(clip) if mixed else 0, graph=graph)
                paired = await call("audio_listen", **req, full_reply=True, round=0)
                issues += inspect(profile, source, paired, base, key, 0, 1, start, ms, lead,
                                  position, paired=n, baseline=baseline, graph=graph)
                if issues:
                    errors.append((key, n, issues))
                assert await call("changes_apply", **req, proposal=proposal) == status
            assert qa("state") == initial and qa("wetFacts").split("|") == before
            if graph:
                assert qa("wetPeers") == peers
            selected = int(mixed and not errors)
            result = await call("changes_apply", **req, select_round=selected)
            assert result["selected_round"] == selected and result["writes_performed"] == selected*3
            assert result == await call("changes_apply", **req, select_round=selected)
            assert not list(root.glob("Render-*")) and not win32gui.IsWindow(hwnd)
            await call("audio_listen", "AUDIO_NOT_AUTHORIZED", **req, round=0)
            if selected:
                assert result["state"] == "applied" and result["audio"] == heard
                current = qa("wetFacts").split("|")
                changed = {i for i, (a, b) in enumerate(zip(before[:-2], current[:-2])) if a != b}
                assert changed == {11, 28, 29}, changed
                assert abs(float(current[11])-10**(values[0][0]/20)) < 1e-6
                assert abs(float(current[28])-float(clip)) < 1e-5
                assert float(current[29]) == values[0][1] and current[-2].startswith("MARINE MCP")
                if graph:
                    assert qa("wetPeers") == peers
                qa("undoBatch")
                undo = qa("wetFacts").split("|")
                print("EARLY", key, "initial/live/undo", before, current, undo, flush=True)
                assert undo[:-1] == before[:-1] and undo[-1] == current[-2]
                if graph:
                    assert qa("wetPeers") == peers
            else:
                assert result["state"] == "compared" and qa("state") == initial
                assert qa("wetFacts").split("|") == before
            print("END", key, "selected", selected, "writes", result["writes_performed"], "snapshot", frozen)

        if graph:
            await task("graph", [1, .5], 47, 250, 47)
        elif nested:
            await task("nested", [.5, 0, 1], 0, 500, 0, "post_fx")
            await task("markers", [0, .5], 137, 77, 17)
        else:
            await task("wet", [0, .5])
            await task("reverse", [.5, 0], 0, 20)
            await task("same", [1, 1, 0, 0], 0, 500, 0, "post_fx")
            await task("offset", [0], 125, 500)
            await task("preroll", [0], 125, 500, 125)
        await task("mix", [(2, .5), (-3, 0)], 0, 500, mixed=True)
    qa("save")
    qa("exit")
    assert proc.wait(timeout=8) == 0
    print("MATRIX deviations", errors, flush=True)
    assert not errors, errors


if __name__ == "__main__":
    if not __debug__ or "owned" not in globals():
        raise SystemExit("Requires the isolated, locked QA host with PID and binding checks.")
    owned()
    if suite in ("w3Trace", "w3Forced"):
        original(stall=suite == "w3Forced")
    elif suite in ("w3Matrix", "w3Control", "w3Graph", "w3GraphBase"):
        make_audio = build_lab.make_audio
        graph = suite in ("w3Graph", "w3GraphBase")
        nested = graph or suite == "w3Control"
        with patch.object(build_lab, "make_audio", asymmetric_audio if nested else make_audio):
            with core.host(exe, dll, None, size=7, audio=True) as args:
                asyncio.run(matrix(*args, nested=nested, graph=graph))
    else:
        raise ValueError(suite)
