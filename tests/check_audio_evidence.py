"""Capture only decoded statistics and approved evidence at a local HTTP endpoint."""
from __future__ import annotations

import array
import asyncio
import base64
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import math
import threading
import wave

from check_audio_agent import FakeReply, wav_bytes
from audio_agent import AudioAgentError, Feedback, OpenAICompatibleAudioClient, run_listen_adjust


def stats(wav):
    with wave.open(io.BytesIO(wav), "rb") as stream:
        frames = stream.getnframes()
        assert stream.getnchannels() == stream.getsampwidth() == 2 and stream.getframerate() == 48000
        pcm = array.array("h", stream.readframes(frames))
        assert len(pcm) == frames * 2 and pcm[::2] == pcm[1::2]

    def db(value):
        return 20 * math.log10(value / 32767) if value else None

    signs = [x > 0 for x in pcm[::2] if x]
    return dict(bytes=len(wav), frames=frames, peak=db(max(map(abs, pcm))),
                crossings=sum(a != b for a, b in zip(signs, signs[1:])),
                rms=db(math.sqrt(sum(x*x for x in pcm)/len(pcm))))


@contextmanager
def receiver():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            packet = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            content = packet["messages"][1]["content"]
            text = next(x["text"] for x in content if x["type"] == "text")
            clips = [stats(base64.b64decode(x["input_audio"]["data"], validate=True))
                     for x in content if x["type"] == "input_audio"]
            ctx = json.loads(text)
            self.server.received.append((ctx, clips, len(text.encode())))
            answer = self.server.answer(ctx, clips)
            raw = answer if isinstance(answer, str) else json.dumps(answer)
            body = json.dumps({"choices": [{"message": {"content": raw}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            server.received = []
            yield server, OpenAICompatibleAudioClient(f"http://127.0.0.1:{server.server_port}", "local")
        finally:
            server.shutdown()
            thread.join(timeout=2)


TASK = dict(plan_id="plan", idempotency_key="private-key")
POINT = dict(position="post_fader", track_ref="kick", start_ms=125, duration_ms=1,
             channels=2, sample_rate_hz=48000, pre_roll_ms=125)
BOUNDS = [[-6, 3], [0, 1]]
SLOTS = [dict(slot=1, operation_index=2, unit="delta_db", min=-6, max=3),
         dict(slot=2, operation_index=3, unit="normalized", min=0, max=1)]
GAIN = dict(op="track.set_gain", track_ref="kick", before_db=-6.02)
WET = dict(op="fx.set_param", track_ref="kick", fx_ref="fx", param_ref="p", name="Wet", before=1.)
LEVEL = dict(valid=True, state="measured", frames=48, sample_peak_dbfs=-18.0618, rms_dbfs=-18.0618)


class Host:
    def __init__(self):
        self.receipt = dict(state="authorized", **TASK,
                            scope=dict(render=dict(POINT, recipient="mcp_client"), ranges=SLOTS),
                            changes=[dict(WET, range=SLOTS[1]), dict(GAIN, range=SLOTS[0])],
                            skipped=[1], audio=dict(POINT, model="reaper_offline", baseline=LEVEL))
        self.candidate = dict(state="candidate", **TASK, round=1,
                              skipped=[1, 2], changes=[dict(WET, after=.25)],
                              audio=dict(POINT, model="reaper_offline", baseline=LEVEL, candidate=LEVEL))
        self.actions = []
        self.listens = []
        self.monitor = lambda n, data: data
        self.wav = wav_bytes()

    async def __call__(self, name, *, full_reply=False, **args):
        assert args.pop("plan_id") == TASK["plan_id"] and args.pop("idempotency_key") == TASK["idempotency_key"]
        if name == "audio_listen":
            n = args["round"]
            self.listens.append(n)
            meta = dict(POINT, round=n, format="PCM16", frames=48,
                        paired_round=int(bool(self.actions)), monitor_gain_db=0.)
            return FakeReply(self.monitor(n, meta), self.wav)
        assert name == "changes_apply"
        if not args:
            return self.receipt
        self.actions.append(args)
        if args.get("proposal"):
            return self.candidate
        if args.get("stop"):
            return dict(state="cancelled")
        return dict(state="compared", selected_round=args["select_round"])


async def evidence(server, client):
    host = Host()
    host.receipt["scope"]["ranges"] = list(reversed(SLOTS))
    host.receipt["audio"]["project_path"] = "private-project"
    host.receipt["changes"][0]["private"] = "private-note"
    host.monitor = lambda n, m: dict(m, path="private-path", idempotency_key="private-key")
    server.answer = lambda ctx, clips: (dict(decision="select", select_round=1) if ctx["round"]
                                         else dict(decision="continue", values=[0, .25]))
    result = await run_listen_adjust(host, TASK, client, ranges=BOUNDS, max_rounds=1)
    ctx, clips, size = server.received[-1]
    print("received", sorted(ctx), sorted(ctx["history"][-1]), len(clips), size)
    assert ctx["slots"] == [dict(SLOTS[0], **GAIN), dict(SLOTS[1], **WET)]
    assert ctx["signal"] == dict(POINT, model="reaper_offline")
    assert [row["float"] for row in ctx["history"]] == [LEVEL, LEVEL]
    assert ctx["history"][-1]["planned"] == [{"after_db": -6.02, "skipped": True}, {"after": .25}]
    assert host.listens == [0, 1] and len(clips) == 1
    assert "private-" not in json.dumps(server.received)
    assert result["selected_round"] == 1 and result["rounds"][1]["values"] == [0, .25]


async def reject(server, client):
    for case in ("wrong-order", "wrong-unit", "wrong-id", "wrong-round",
                 "other-point", "other-warmup", "other-recipient", "bad-monitor",
                 "other-start", "other-baseline"):
        host = Host()
        bounds = BOUNDS
        if case == "wrong-order":
            bounds = BOUNDS[::-1]
        elif case == "wrong-unit":
            host.receipt["scope"]["ranges"] = [dict(SLOTS[0], unit="normalized"), SLOTS[1]]
        elif case == "wrong-id":
            host.candidate["plan_id"] = "other"
        elif case == "wrong-round":
            host.candidate["round"] = 2
        elif case == "other-point":
            host.candidate["audio"]["position"] = "post_fx"
        elif case == "other-warmup":
            host.candidate["audio"]["pre_roll_ms"] = 0
        elif case == "other-recipient":
            host.candidate["scope"] = {"render": {"recipient": "local"}}
        elif case == "other-start":
            host.candidate["changes"][0]["before"] = .7
        elif case == "other-baseline":
            host.candidate["audio"]["baseline"] = dict(LEVEL, rms_dbfs=-90)
        else:
            host.monitor = lambda n, m: dict(m, track_ref="not-the-target") if n else m
        server.received.clear()
        try:
            await run_listen_adjust(host, TASK, client, ranges=bounds, max_rounds=1)
        except AudioAgentError as exc:
            print(case, str(exc), "delivered", len(server.received), "times")
        else:
            raise AssertionError(case)
        assert not any("select_round" in a for a in host.actions)
        if case in ("wrong-order", "wrong-unit"):
            assert not host.listens and not server.received
        else:
            assert len(server.received) == 1


async def older(server, client):
    # Bounds without named units must not be interpreted as dB or normalized.
    host = Host()
    client.paired_audio = True
    host.receipt = {"state": "authorized", "scope": {"ranges": BOUNDS}}
    host.candidate = {"state": "candidate"}
    host.monitor = lambda n, m: {"round": n, "frames": 48}
    await run_listen_adjust(host, TASK, client, ranges=BOUNDS, max_rounds=1)
    ctx, clips, _ = server.received[-1]
    assert all(slot["unit"] is None and "op" not in slot for slot in ctx["slots"])
    assert host.listens == [0, 1] and len(clips) == 1 and "paired_baseline" not in ctx
    for row in ctx["history"]:
        assert row["audio"]["paired_round"] is None and row["audio"]["monitor_gain_db"] is None
        assert row["float"]["state"] == "unknown" and row["float"]["sample_peak_dbfs"] is None
    host = Host()
    host.monitor = lambda n, m: {k: v for k, v in m.items() if k != "paired_round"}
    await run_listen_adjust(host, TASK, client, ranges=BOUNDS, max_rounds=1)
    ctx, clips, _ = server.received[-1]
    assert host.listens == [0, 1] and len(clips) == 1 and "paired_baseline" not in ctx
    assert ctx["history"][1]["audio"]["paired_round"] is None
    client.paired_audio = False
    print("Older bounds, missing raw measurements, missing paired_round OK")


async def baseline(server, client):
    server.answer = lambda ctx, clips: dict(decision="select", select_round=0, reason="reviewed")
    for mode in ("local", "metrics", "unavailable", "legacy", "review", "silent"):
        host = Host()
        host.receipt["scope"]["ranges"] = []
        host.receipt["changes"] = []
        if mode == "local":
            host.receipt["scope"]["render"]["recipient"] = "local"
        if mode == "silent":
            host.receipt["audio"]["baseline"] = dict(LEVEL, state="silent", sample_peak_dbfs=None, rms_dbfs=None)
            host.wav = host.wav[:44] + bytes(len(host.wav)-44)
        receiver_client = {"metrics": None, "unavailable": object()}.get(mode, client)
        server.received.clear()
        result = await run_listen_adjust(host, TASK, receiver_client, ranges=[], max_rounds=0,
                                         **({"review_baseline": True} if mode in ("review", "silent") else {}))
        reviewed = mode in ("review", "silent")
        unavailable = mode in ("local", "unavailable")
        assert result["rounds"][0]["float"] == host.receipt["audio"]["baseline"]
        assert host.listens == ([0] if reviewed or mode == "legacy" else [])
        assert len(server.received) == int(reviewed)
        assert bool(result["feedback"]) == reviewed
        assert host.actions == ([] if unavailable else [{"select_round": 0}])
        assert result["state"] == ("authorized" if unavailable else "compared")
        if unavailable:
            assert result["audio_status"] in ("local_only", "no_audio_client")
        if mode == "silent":
            ctx, clips, _ = server.received[0]
            assert clips[0]["peak"] is clips[0]["rms"] is None
            assert ctx["history"][0]["float"] == host.receipt["audio"]["baseline"]
        print(mode, "WAV", len(host.listens), "reviews", len(server.received), "actions", host.actions)


async def transport(server, client):
    host = Host()
    pending, status = [], []

    async def asynchronous(name, **args):
        if name == "changes_status":
            status.append(args["idempotency_key"])
            return pending.pop()
        result = await host(name, **args)
        if isinstance(result, dict) and result["state"] in ("authorized", "candidate"):
            pending.append(result)
            return {"state": "rendering", "retry_after_ms": 1}
        return result

    cue = dict(goal="Keep the attack", music={"key": "Am", "sections": ["verse", "chorus"]},
               details=[{"project_path": "private-song.rpp", "token": "private-token",
                         "annotation": r"D:\private-project\song.rpp", "note": "keep"}],
               nested=dict(headers={"Authorization": "private-auth"}, api_key="private-secret",
                           reference=b"private-clip"),
               paired_baseline={"round": 1}, position="master", earlier=[{"round": 90}])
    server.received.clear()
    await run_listen_adjust(asynchronous, TASK, client, ranges=BOUNDS, context=cue, max_rounds=1,
                            poll_seconds=.001)
    print("status keys match", [value == TASK["idempotency_key"] for value in status])
    assert status == [TASK["idempotency_key"]]*2
    assert "private-" not in json.dumps(server.received)
    for ctx, clips, _ in server.received:
        assert ctx["music"] == cue["music"] and ctx["goal"] == cue["goal"]
        assert ctx["nested"]["reference"] == "[hidden]"
        assert ctx["details"][0]["note"] == "keep" and ctx["position"] == "post_fader"
        assert not ctx.get("earlier") and not ctx.get("paired_baseline") and len(clips) == 1


async def signatures(server, client):
    calls = []

    def legacy(name, *, plan_id, idempotency_key, round=None, select_round=None):
        if name == "audio_listen":
            calls.append(round)
            return FakeReply({"round": round}, wav_bytes())
        return {"state": "authorized" if select_round is None else "compared"}

    def failure(name, *, full_reply=False, **args):
        if name == "audio_listen":
            calls.append(args["round"])
            raise TypeError("failed after a read")
        return legacy(name, **args)

    await run_listen_adjust(legacy, TASK, client, ranges=[], max_rounds=0)
    assert calls == [0]
    calls.clear()
    try:
        await run_listen_adjust(failure, TASK, client, ranges=[], max_rounds=0)
    except TypeError as exc:
        assert str(exc) == "failed after a read"
    else:
        raise AssertionError("transport error hidden")
    print("synchronous reads before TypeError", len(calls))
    assert calls == [0]


async def missing(server, client):
    for kind in ("structured", "metadata", "error", "empty"):
        host = Host()
        server.received.clear()

        async def stripped(name, **args):
            reply = await host(name, **args)
            if name == "audio_listen" and args["round"]:
                if kind == "error":
                    return {"error": "AUDIO_NOT_AUTHORIZED"}
                if kind == "metadata":
                    return reply.structuredContent
                if kind == "empty":
                    reply.content[0].data = ""
                if kind == "structured":
                    reply.content = []
            return reply

        try:
            await run_listen_adjust(stripped, TASK, client, ranges=BOUNDS, max_rounds=1)
        except AudioAgentError as exc:
            assert str(exc) == ("AUDIO_NOT_AUTHORIZED" if kind == "error" else "MCP_AUDIO_CONTENT_MISSING")
            assert exc.measurements == {"round": 1, "float": LEVEL}
        else:
            raise AssertionError(kind)
        assert host.listens == [0, 1] and len(server.received) == 1
        assert host.actions == [{"proposal": {"round": 1, "values": [0, .25]}}]
        print(kind, "no duplicate read, no unheard selection, float preserved")


async def pairing(server, client):
    # A missing field never establishes that this request contains a pair.
    client.paired_audio = True
    for altered in ("matched", "old", "other_pair", "other_gain", "denied"):
        host = Host()
        server.received.clear()
        def monitor(n, data):
            if n or len(host.listens) != 3:
                return data
            if altered == "old":
                data.pop("paired_round")
            elif altered == "other_pair":
                data["paired_round"] = 0
            elif altered == "other_gain":
                data["monitor_gain_db"] = -6.
            elif altered == "denied":
                data["error"] = "AUDIO_NOT_AUTHORIZED"
            return data
        host.monitor = monitor
        try:
            await run_listen_adjust(host, TASK, client, ranges=BOUNDS, max_rounds=1)
        except AudioAgentError as exc:
            assert altered == "denied" and str(exc) == "AUDIO_NOT_AUTHORIZED"
            assert len(server.received) == 1 and host.actions == [{"proposal": {"round": 1, "values": [0, .25]}}]
        else:
            assert altered != "denied"
            ctx, clips, _ = server.received[-1]
            assert len(clips) == (2 if altered == "matched" else 1)
            assert ("paired_baseline" in ctx) == (altered == "matched")
        assert host.listens == [0, 1, 0]
        print(altered, "requested", host.listens, "delivered", [len(c) for _, c, _ in server.received])
    client.paired_audio = False


async def shapes(server, client):
    # Three different 48-frame signals with identical RMS. No ranking rule.
    results, crossings = [], []
    for signal in ([2048, -2048]*24, [2048]*24 + [-2048]*24, [4096, 0, 0, 0]*12):
        pcm = array.array("h", [v for x in signal for v in (x, x)])
        host = Host()
        host.wav = wav_bytes()[:44] + pcm.tobytes()
        raw = dict(LEVEL, sample_peak_dbfs=20*math.log10(max(signal)/32768),
                   rms_dbfs=20*math.log10(2048/32768))
        host.receipt["audio"]["baseline"] = raw
        server.answer = lambda ctx, clips: dict(decision="select", select_round=0)
        await run_listen_adjust(host, TASK, client, ranges=BOUNDS, max_rounds=1)
        ctx, clips, _ = server.received[-1]
        assert ctx["history"][0]["float"] == raw and clips == [stats(host.wav)]
        crossings.append(clips[0]["crossings"])
        results.append(raw)
    assert results[0] == results[1] and results[2]["sample_peak_dbfs"] != results[1]["sample_peak_dbfs"]
    assert crossings == [47, 1, 0]
    assert len({r["rms_dbfs"] for r in results}) == 1
    print("Equal RMS, different shapes and peaks passed through unchanged")


async def local_signals(server, client):
    for mode in ("pre_fx", "metadata", "unsupported"):
        host = Host()
        server.received.clear()
        if mode == "pre_fx":
            host.receipt["scope"]["render"] = {"position": "pre_fx"}
            host.receipt["audio"] = dict(model="pre_fx_media_times_fader_sum", baseline=LEVEL)
        elif mode == "metadata":
            host.receipt.pop("scope")
            host.receipt["audio"]["recipient"] = "local"
        elif mode == "unsupported":
            client.supports_audio = False
        try:
            result = await run_listen_adjust(host, TASK, client, ranges=BOUNDS, max_rounds=1)
        finally:
            if mode == "unsupported":
                del client.supports_audio
        assert not host.listens and not host.actions and not server.received, mode
        assert result["state"] == "authorized" and result["rounds"][0]["float"] == LEVEL
        print(mode, result["audio_status"])


async def boundaries(server, client):
    host = Host()
    host.receipt["changes"][0]["name"] = "D:/fixture/private-name.rpp"
    server.received.clear()
    server.answer = lambda ctx, clips: (dict(decision="select", select_round=1) if ctx["round"]
                                         else dict(decision="continue", values=[0, .25], reason="D:/fixture/private.rpp"))
    result = await run_listen_adjust(host, TASK, client, ranges=BOUNDS, max_rounds=1)
    assert result["slots"][1]["name"] == host.receipt["changes"][0]["name"]
    safe = "private" not in json.dumps(server.received)
    print("HTTP private parameters and feedback hidden", safe)
    assert all(ctx["slots"][1]["param_ref"] == "p" for ctx, _, _ in server.received)
    observed = []
    class Custom:
        def analyze(self, wav, ctx):
            param = ctx["slots"][1]
            monitor = ctx["history"][0]["audio"]
            observed.append((param["unit"], param["before"], monitor["monitor_gain_db"]))
            param.update(unit="percent", before=100)
            monitor["monitor_gain_db"] = -36
            ctx["history"][0]["float"]["rms_dbfs"] = -45
            print("custom input before edits", observed[-1])
            ctx["signal"]["position"] = "master"
            return Feedback("select", select_round=1) if ctx["round"] else Feedback("continue", (0, .25))
    result = await run_listen_adjust(Host(), TASK, Custom(), ranges=BOUNDS, max_rounds=1)
    print("private path hidden", safe, "views", observed)
    assert safe and observed == [("normalized", 1., 0.)]*2
    assert result["signal"]["position"] == "post_fader"
    assert result["slots"][1]["unit"] == "normalized" and result["slots"][1]["before"] == 1.
    assert result["rounds"][0]["audio"]["monitor_gain_db"] == 0
    assert result["rounds"][0]["float"] == LEVEL


async def precision(server, client):
    # Lua reports 14 significant digits. Keep exact client bounds for proposals.
    exact = -5.123456789012345
    shown = -5.1234567890123
    for desired in (exact, math.nextafter(exact, -math.inf), exact-.00000001):
        host = Host()
        rounded = dict(SLOTS[0], min=shown)
        host.receipt["scope"]["ranges"] = [rounded, SLOTS[1]]
        host.receipt["changes"][1]["range"] = rounded
        host.candidate.update(skipped=[1], changes=[dict(GAIN, delta_db=desired, after_db=-11.14),
                                                   dict(WET, after=.25)])
        server.answer = lambda ctx, clips: (dict(decision="select", select_round=0) if ctx["round"]
                                             else dict(decision="continue", values=[desired, .25]))
        try:
            await run_listen_adjust(host, TASK, client, ranges=[[exact, 3], [0, 1]], max_rounds=1)
        except AudioAgentError as exc:
            assert desired < exact and str(exc) == "AUDIO_MODEL_VALUE_OUT_OF_RANGE", str(exc)
            assert host.actions == [{"stop": True}]
        else:
            assert desired == exact and host.actions[0]["proposal"]["values"] == [exact, .25]
    print("Reported precision, exact endpoint and rejected outside value OK")


async def limits(server, client):
    for bounds, delta in (([[3, -6], [1, 0]], 0.), ([[1, -1], [.2, .5]], 0.),
                          ([[-1, 1], [.2, .5]], 1.1)):
        host = Host()
        server.answer = lambda ctx, clips: (dict(decision="select", select_round=0) if ctx["round"]
                                             else dict(decision="continue", values=[delta, .25]))
        try:
            await run_listen_adjust(host, TASK, client, ranges=bounds, max_rounds=1)
        except AudioAgentError as exc:
            assert delta > 1 and str(exc) == "AUDIO_MODEL_VALUE_OUT_OF_RANGE", str(exc)
            assert host.actions == [{"stop": True}]
        else:
            assert delta == 0 and host.actions[0]["proposal"]["values"] == [delta, .25]
        ctx = server.received[-1][0]
        assert ctx["authorized_ranges"] == bounds
        assert [[slot["min"],slot["max"]] for slot in ctx["slots"]] == BOUNDS
        print("client bounds", bounds, "proposed", delta, "actions", host.actions)


async def main():
    with receiver() as (server, client):
        await evidence(server, client)
        await transport(server, client)
        await signatures(server, client)
        await missing(server, client)
        await reject(server, client)
        await older(server, client)
        await pairing(server, client)
        await shapes(server, client)
        await baseline(server, client)
        await local_signals(server, client)
        await boundaries(server, client)
        await precision(server, client)
        await limits(server, client)


if __name__ == "__main__":
    asyncio.run(main())
