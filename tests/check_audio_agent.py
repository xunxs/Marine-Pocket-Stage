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


def main():
    check_http_client()
    check_command_client()
    asyncio.run(check_loop())


if __name__ == "__main__":
    main()
