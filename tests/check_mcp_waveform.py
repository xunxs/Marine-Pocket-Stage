"""Check approved waveform views against independent stereo reads, including real SDK stdio."""
import asyncio
import base64
import io
import json
import math
from pathlib import Path
import struct
import sys
import wave
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from check_mcp_listen_once import DONE, IDENTITY, PLAN, POINT, READY, REQUEST, TestHost, project, server, track

APPLY, GET = "marine_changes_apply", "marine_audio_listen"
TASK = dict(REQUEST, round=1)
RATE, FRAMES, START = 48000, 108000, 14400  # 300 ms start, 2250 ms long, 100 ms warm-up
TAP = dict(POINT, position="post_fx", source="in_mix", track_ref=track)
EXACT = dict(project_seconds=[.3, .30002, 2.3, 2.55, .1], bins=4, offset_frames=-2, frames_per_bin=1)


def signal():
    raw = bytearray(FRAMES * 4)
    for i in range(5, FRAMES):
        struct.pack_into("<hh", raw, i*4, i % 12289 - 4100, 3123 - i % 14091)
    # A tie across two pipe parts and independent extrema on the right.
    struct.pack_into("<hhhhhh", raw, 95999*4, -32767, 5, 32767, -30000, 4, 32767)
    return bytes(raw)


PCM = signal()


class Host(TestHost):
    read_only = False
    fault = ""
    asked = False

    def query(self, cmd, ref=None):
        if cmd == "project":
            return dict(project_ref=project, revision="r1", read_only=self.read_only)
        if self.read_only:
            return dict(state="rejected", error="READ_ONLY", writes_performed=0)
        if cmd.startswith("applylisten "):
            if cmd != f"applylisten {PLAN} listen1":
                return dict(state="rejected", error="WAVEFORM_REQUIRES_SHARED_LISTEN", writes_performed=0)
            if not self.asked:
                self.asked = True
                return dict(IDENTITY, state="awaiting_confirmation", retry_after_ms=10000)
            return (DONE if self.done else READY).copy()
        if cmd.startswith("apply ") and cmd != f"apply {PLAN} listen1":
            return dict(state="rejected", error="IDEMPOTENCY_CONFLICT", writes_performed=0)
        if cmd.startswith("apply ") and self.asked:
            assert self.done  # A pending waveform request must still use applylisten.
        if cmd.startswith("clipbin "):
            self.calls.append(cmd)
            if cmd.split()[2] != "listen1":
                return dict(state="rejected", error="AUDIO_NOT_AUTHORIZED", writes_performed=0)
            part = int(cmd.split()[-1])
            assert cmd == f"clipbin {PLAN} listen1 1 {part}" and part in (0, 1)
            row = dict(TAP, project_ref=project, round=1, paired_round=1, frames=FRAMES,
                       monitor_gain_db=-3.25, offset_frames=96000 * part)
        else:
            row = super().query(cmd, ref)
            if not cmd.startswith("cliponce "):
                if self.fault == "race" and cmd.startswith("select "):
                    row.pop("closed_now")
                return row
        at = row["offset_frames"] * 4
        row["pcm16"] = PCM[at:at + 384000]
        if self.fault == "partial" and at:
            row["pcm16"] = row["pcm16"][:-4]
        if self.fault == "changed" and at:
            row["start_ms"] += 1
        if isinstance(self.fault, dict):
            row.update(self.fault)
        return row


def verify(view, raw=PCM):
    assert view["columns"] == ["start_frame", "end_frame_exclusive", "project_seconds",
                               "min_l", "max_l", "peak_frame_l", "rms_l", "min_r", "max_r", "peak_frame_r", "rms_r"]
    assert view["unit"] == "PCM16_after_monitor_gain" and view["pre_roll_ms"] == 100
    assert view["frame_zero_project_seconds"] == .3 and view["frames"] == FRAMES
    for window in view["windows"]:
        for lo, hi, seconds, *values in window["rows"]:
            assert 0 <= lo < hi <= FRAMES and seconds == (START + lo)/RATE
            channels = zip(*struct.iter_unpack("<hh", raw[4*lo:4*hi]))
            for i, channel in enumerate(channels):
                peak = max(channel, key=abs)
                rms = math.sqrt(sum(x**2 for x in channel) / (hi-lo))
                assert values[i*4:i*4+4] == [min(channel), max(channel),
                                            lo + channel.index(peak) if peak else None, round(rms, 3)]


async def overlapping_replies():
    host = Host()
    paused, resume = asyncio.Event(), asyncio.Event()

    async def pause_first():
        if not paused.is_set():
            paused.set()
            await resume.wait()

    with patch.object(server, "checkpoint_if_cancelled", pause_first):
        reading = asyncio.create_task(server._deliver_listen(host, dict(REQUEST, waveform=EXACT), READY))
        await asyncio.wait_for(paused.wait(), timeout=3)
        pending = dict(IDENTITY, state="rendering", retry_after_ms=10000)
        await server._deliver_listen(host, dict(REQUEST, waveform={"include_wav": True}), pending)
        resume.set()
        receipt, clip = await reading
        assert clip is None and len(receipt["waveform"]["windows"]) == len(EXACT["project_seconds"])


async def edges():
    await overlapping_replies()
    args = dict(TASK, waveform={})
    for fault in ("partial", "changed", {"source": "other"}, {"pre_roll_ms": 301}, {"start_ms": -1},
                  {"error": "AUDIO_NOT_AUTHORIZED"}, {"waveform": {}},
                  {"position": "master"}, {"metrics_only": True}, {"track_ref": ""}, {"paired_round": 2}):
        host = Host()
        host.fault = fault
        result = server.listen(host, args)
        assert result.get("error") in ("INCOMPLETE_AUDIO", "INVALID_RESPONSE") and "waveform" not in result
    host = Host()
    host.fault = "race"
    duplicate = await server._deliver_listen(host, dict(REQUEST, waveform=EXACT), READY)
    assert host.done and duplicate["state"] == "compared" and "waveform" not in duplicate
    assert not server._listen_views(host)
    host = Host()
    pending = dict(IDENTITY, state="rendering", retry_after_ms=10000)
    await server._deliver_listen(host, dict(REQUEST, waveform={}), pending)
    assert server._listen_views(host) == {(PLAN, "listen1"): {}}
    assert (await server._deliver_listen(Host(), REQUEST, READY))[1] is not None
    host.fault = "partial"
    failed = await server._deliver_listen(host, REQUEST, READY)
    assert failed["state"] == "unknown" and "waveform" not in failed and not host.done
    host.fault = ""
    assert (await server._deliver_listen(host, REQUEST, READY))[1] is None
    assert not server._listen_views(host)
    for bad in (dict(bins=17, project_seconds=[.5]*16), dict(project_seconds=[float("nan")])):
        host = Host()
        for tool, task in ((GET, TASK), (APPLY, REQUEST)):
            assert server.invoke(host, tool, dict(task, waveform=bad))["error"] == "INVALID_ARGUMENTS"
        assert not host.calls
    # Half a frame on the project grid and partial bins at both clip edges.
    view = server.listen(Host(), dict(TASK, waveform=dict(project_seconds=[.30078125, .3, 2.55],
                                                         offset_frames=-3, frames_per_bin=5, bins=2)))[0]["waveform"]
    verify(view)
    ties, first, last = view["windows"]
    assert ties["anchor_frame"] == 38
    # Decimal half frames can fall just below the tie after binary64 multiplication.
    exact = 1.00109375
    positions = [math.nextafter(exact, 0), exact, math.nextafter(exact, 2), -exact]
    details = server.listen(Host(), dict(TASK, waveform=dict(project_seconds=positions, frames_per_bin=1, bins=1)))
    assert [w["anchor_frame"] + START for w in details[0]["waveform"]["windows"]] == [48052, 48053, 48053, -48052]
    assert [r[:2] for r in first["rows"]] == [[0, 2], [2, 7]]
    assert [r[:2] for r in last["rows"]] == [[FRAMES-3, FRAMES]]
    chord = dict(project_seconds=[.3]*16, bins=16, frames_per_bin=FRAMES // 16)
    view = server.listen(Host(), dict(TASK, waveform=chord))[0]["waveform"]
    assert len(view["windows"]) == 16 and view["windows"] == [view["windows"][0]]*16
    assert len(view["windows"][0]["rows"]) == 16
    assert len(json.dumps(view)) < 32768

    class LimitHost:
        def query(self, cmd):
            part = int(cmd.split()[-1])
            return dict(project_ref=project, position="post_fader", track_ref=track, source="project",
                        start_ms=86400000, duration_ms=4000, sample_rate_hz=RATE, channels=2, frames=192000,
                        paired_round=1, round=0, offset_frames=part*96000, monitor_gain_db=0, pcm16=bytes(384000))

    end = dict(project_seconds=[86404], offset_frames=-1, frames_per_bin=1, bins=2)
    view = server.listen(LimitHost(), dict(TASK, round=0, waveform=end))[0]["waveform"]
    assert view["pre_roll_ms"] == 0 and view["source"] == "project" and view["position"] == "post_fader"
    assert view["windows"][0]["rows"] == [[191999, 192000, 86404-1/RATE, 0, 0, None, 0, 0, 0, None, 0]]


async def sdk(mode):
    params = StdioServerParameters(command=sys.executable, args=["-B", str(Path(__file__).resolve()), mode])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {t.name: t for t in (await client.list_tools()).tools}

        async def call(name, args, error=None, audio=False):
            reply = await client.call_tool(name, args)
            data = reply.structuredContent
            assert reply.isError == bool(error) and data.get("error") == error, data
            assert json.loads(reply.content[0].text) == data and "pcm16" not in data
            assert len(reply.content) == 1 + int(audio)
            if error:
                assert "waveform" not in data
            if audio:
                with wave.open(io.BytesIO(base64.b64decode(reply.content[1].data))) as stream:
                    assert stream.readframes(FRAMES + 1) == PCM
            return data

        if mode == "read":
            assert APPLY not in tools and GET not in tools
            for name, args in ((GET, TASK), (APPLY, REQUEST)):
                await call(name, dict(args, waveform=EXACT), "READ_ONLY")
            return
        assert len(tools) == 11
        for name, args in ((GET, TASK), (APPLY, REQUEST)):
            assert "project_seconds" in tools[name].inputSchema["properties"]["waveform"]["properties"]
            for bad in (None, {"bins": True}, {"bins": 0}, {"bins": 257}, {"frames_per_bin": 0},
                        {"offset_frames": 192001}, {"project_seconds": []}, {"project_seconds": [0]*17},
                        {"project_seconds": [.5]*16, "bins": 17}, {"include_wav": 1}, {"source": "project"}):
                await call(name, dict(args, waveform=bad), "INVALID_ARGUMENTS")
        await call(APPLY, dict(REQUEST, waveform={}, select_round=0), "INVALID_ARGUMENTS")
        denied = dict(REQUEST, waveform={}, idempotency_key="wrong")
        await call(GET, dict(denied, round=1), "AUDIO_NOT_AUTHORIZED")
        await call(APPLY, denied, "WAVEFORM_REQUIRES_SHARED_LISTEN")
        whole = (await call(GET, dict(TASK, waveform={})))["waveform"]
        verify(whole)
        rows = whole["windows"][0]["rows"]
        assert len(rows) == 16 and rows[0][0] == 0 and rows[-1][1] == FRAMES
        assert all(a[1] == b[0] for a, b in zip(rows, rows[1:]))
        assert max(rows, key=lambda r: max(-r[3], r[4]))[5] == 95999
        assert not whole["wav_included"] and whole["monitor_gain_db"] == -3.25
        assert whole["track_ref"] == track and whole["source"] == "in_mix" and whole["position"] == "post_fx"
        detail = (await call(GET, dict(TASK, waveform=dict(EXACT, include_wav=True), wait_ms=1000), audio=True))["waveform"]
        verify(detail)
        assert detail["wav_included"] and detail["round"] == detail["paired_round"] == 1
        assert [w["anchor_frame"] for w in detail["windows"]] == [0, 1, 96000, FRAMES, -9600]
        assert [w["state"] for w in detail["windows"]] == ["clipped", "clipped", "complete", "clipped", "outside"]
        assert [r[:2] for r in detail["windows"][2]["rows"]] == [[i, i+1] for i in range(95998, 96002)]
        assert detail["windows"][-1]["rows"] == []
        both = mode == "full"
        req = dict(REQUEST, waveform=dict(EXACT, include_wav=both), full=both)
        pending = await call(APPLY, dict(req, waveform={}) if both else req)
        assert pending["state"] == "awaiting_confirmation" and "waveform" in pending["next_step"]
        assert (await call("marine_changes_status", dict(idempotency_key="listen1")))["state"] == "authorized"
        # Neither half of the task identity is sufficient. Bad input cannot overwrite a pending view.
        await call(APPLY, dict(REQUEST, plan_id="plan_" + "b"*32), "IDEMPOTENCY_CONFLICT")
        await call(APPLY, dict(REQUEST, idempotency_key="other"), "IDEMPOTENCY_CONFLICT")
        await call(APPLY, dict(REQUEST, waveform={"bins": -1}), "INVALID_ARGUMENTS")
        result = await call(APPLY, req if both else REQUEST, audio=both)
        assert result["state"] == "compared" and result["writes_performed"] == 0
        assert result["waveform"]["windows"] == detail["windows"] and result["waveform"]["monitor_gain_db"] == -1
        assert result["waveform"]["position"] == "master" and result["waveform"]["wav_included"] is both
        assert "waveform" not in await call(APPLY, req)
        assert "waveform" not in await call("marine_changes_status", dict(idempotency_key="listen1"))
        assert len(json.dumps(whole)) < 4096


if __name__ == "__main__":
    if len(sys.argv) == 2:
        Host.read_only = sys.argv[1] == "read"
        server.Bridge = Host
        asyncio.run(server.run(Path.cwd(), on_demand=sys.argv[1] == "light"))
    else:
        asyncio.run(edges())
        for mode in ("full", "light", "read"):
            asyncio.run(sdk(mode))
        print("PASS waveform SDK, authorization, close, replay, PCM16 stereo, project time, boundaries and budgets")
