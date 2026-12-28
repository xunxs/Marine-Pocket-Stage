"""Provider-neutral audio client and listen-adjust loop checks.

The HTTP server below is deliberately tiny. It verifies that the adapter sends
the actual MCP WAV bytes in an audio input block. It is a transport contract
test, not a pretend claim about a model's musical taste.
"""

from __future__ import annotations

import asyncio
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sys
import threading
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "mcp"))

from audio_agent import (  # noqa: E402
    AudioAgentError,
    CommandAudioClient,
    Feedback,
    OpenAICompatibleAudioClient,
    run_listen_adjust,
)


def wav_bytes() -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x00\x10\x00\x10" * 48)
    return out.getvalue()


class AudioHandler(BaseHTTPRequestHandler):
    received = None
    contexts = []

    def log_message(self, *_args):
        pass

    def do_POST(self):  # noqa: N802
        length = int(self.headers["Content-Length"])
        payload = json.loads(self.rfile.read(length))
        content = payload["messages"][1]["content"]
        block = next(item for item in content if item["type"] == "input_audio")
        AudioHandler.received = base64.b64decode(block["input_audio"]["data"], validate=True)
        AudioHandler.contexts.append(json.loads(next(item for item in content if item["type"] == "text")["text"]))
        reply = {"choices": [{"message": {"content": json.dumps({
            "decision": "continue", "values": [-1.5], "confidence": 0.82,
            "reason": "the rendered low end remains too forward"
        })}}]}
        body = json.dumps(reply).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def check_http_client():
    server = ThreadingHTTPServer(("127.0.0.1", 0), AudioHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = OpenAICompatibleAudioClient(
            f"http://127.0.0.1:{server.server_port}", "local-audio-test"
        )
        data = wav_bytes()
        for position in ("post_fx", "post_fader", "master"):
            feedback = client.analyze(data, {"position": position, "round": 0})
            assert AudioHandler.received == data
            assert feedback.decision == "continue"
            assert feedback.values == (-1.5,)
            assert feedback.confidence == .82
        assert [item["position"] for item in AudioHandler.contexts[-3:]] == [
            "post_fx", "post_fader", "master"
        ]
    finally:
        server.shutdown()
        thread.join(timeout=2)
    print("OpenAI-compatible audio block and structured feedback OK")


def check_command_client():
    code = (
        "import json,sys; p=json.load(sys.stdin); "
        "assert p['wav_base64']; print(json.dumps({'decision':'stop','select_round':0,'reason':'heard'}))"
    )
    client = CommandAudioClient([sys.executable, "-c", code])
    reply = client.analyze(wav_bytes(), {"position": "track"})
    assert reply.decision == "stop" and reply.select_round == 0
    print("command audio adapter OK")


class FakeReply:
    def __init__(self, data, audio=None):
        self.structuredContent = data
        self.content = []
        if audio is not None:
            self.content.append(type("Audio", (), {
                "type": "audio", "mimeType": "audio/wav",
                "data": base64.b64encode(audio).decode("ascii")
            })())


async def check_loop():
    rendered = wav_bytes()
    current_round = 0
    proposals = []
    listens = []

    async def call(name, *, full_reply=False, **kwargs):
        nonlocal current_round
        if name == "changes_apply" and "proposal" in kwargs:
            proposals.append(kwargs["proposal"])
            current_round = kwargs["proposal"]["round"]
            return {"state": "candidate"}
        if name == "changes_apply" and "select_round" in kwargs:
            assert kwargs["select_round"] == current_round
            return {"state": "compared", "selected_round": current_round}
        if name == "changes_apply":
            return {"state": "authorized"}
        if name == "changes_status":
            return {"state": "authorized"}
        if name == "audio_listen":
            listens.append(kwargs["round"])
            return FakeReply({"round": kwargs["round"], "frames": 48}, rendered)
        raise AssertionError(name)

    class FeedbackClient:
        calls = 0

        def analyze(self, data, context):
            assert data == rendered
            assert context["authorized_ranges"] == [[-6, 3]]
            self.calls += 1
            if self.calls == 1:
                return Feedback("continue", (-1.5,), reason="first candidate")
            return Feedback("select", select_round=1, reason="candidate is best")

    result = await run_listen_adjust(
        call, {"plan_id": "plan_demo", "idempotency_key": "key_demo"}, FeedbackClient(),
        ranges=[[-6, 3]], context={"position": "master"}, max_rounds=2,
    )
    assert listens == [0, 1]
    assert proposals == [{"round": 1, "values": [-1.5]}]
    assert result["state"] == "compared" and result["selected_round"] == 1
    print("MCP WAV -> agent feedback -> bounded proposal -> select OK")


async def check_decisions():
    from unittest.mock import patch
    waits, actions, heard = [], [], []

    async def sleep(delay):
        waits.append(delay)

    async def call(name, **args):
        if name == "audio_listen":
            return FakeReply({"round": args["round"]}, wav_bytes())
        if name == "changes_status":
            return {"state": "candidate" if heard else "authorized"}
        if "stop" in args or "select_round" in args:
            actions.append(args)
            return {"state": "cancelled" if args.get("stop") else "compared"}
        return {"state": "rendering", "retry_after_ms": 2000}

    class Client:
        def analyze(self, wav, context):
            heard.append(context["round"])
            return Feedback("continue", (-1.,)) if context["remaining_rounds"] else last

    for last in (Feedback("continue", (-2.,)), Feedback("stop", select_round=1),
                 Feedback("select", select_round=0), Feedback("select", select_round=1),
                 Feedback("select", select_round=2), Feedback("select")):
        waits.clear()
        actions.clear()
        heard.clear()
        with (patch("audio_agent.asyncio.sleep", sleep),
              patch("audio_agent.perf_counter", lambda: sum(waits), create=True)):
            try:
                await run_listen_adjust(call, {"plan_id": "p", "idempotency_key": "k"}, Client(),
                                        ranges=[[-6, 3]], max_rounds=1)
            except AudioAgentError as exc:
                assert last.decision == "select" and last.select_round in (None, 2)
                assert str(exc) == "AUDIO_MODEL_ROUND_OUT_OF_RANGE"
            else:
                assert last.decision != "select" or last.select_round in (0, 1)
        assert heard == [0, 1] and waits == [2., 2.] and len(actions) == 1
        if last.decision == "select" and last.select_round in (0, 1):
            assert actions[0]["select_round"] == last.select_round
        else:
            assert actions[0]["stop"] and "select_round" not in actions[0]
    print("Last review, explicit choice only, invalid feedback, stop and render back-off OK")


def check_measurements():
    from audio_agent import assess_rms

    def compare(values, **kw):
        return assess_rms([-12]*3, values, target_db=.1, tolerance_db=.02, **kw)

    assert compare([-11.9])["status"] == "insufficient"
    assert compare([-11.9]*3)["status"] == "within"
    assert compare([-12]*3)["status"] == "below"
    assert compare([-11.87]*3)["status"] == "above"
    assert compare([-11.87]*3, previously_met=True, hysteresis_db=.02)["status"] == "within"
    noisy = compare([-11.9, -11.9, -11.5])
    assert noisy["candidate"]["mad_db"] == 0 and noisy["status"] == "uncertain"
    for value in (None, float("inf"), float("nan"), False):
        try:
            compare([value]*3)
        except ValueError:
            continue
        raise AssertionError(value)
    print("Repeated float readings, outlier, hysteresis and silence OK")


def main():
    check_measurements()
    check_http_client()
    check_command_client()
    asyncio.run(check_loop())
    asyncio.run(check_decisions())


if __name__ == "__main__":
    main()
