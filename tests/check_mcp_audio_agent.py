"""Drive real REAPER renders through the provider-neutral audio agent loop."""

from __future__ import annotations

import argparse
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sys
import threading
import time
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "mcp"))

from audio_agent import OpenAICompatibleAudioClient, run_listen_adjust
from check_mcp import compile_host, host
from check_mcp_writes import decide, reviewed_client


class FeedbackHandler(BaseHTTPRequestHandler):
    calls = []

    def log_message(self, *_args):
        pass

    def do_POST(self):  # noqa: N802
        size = int(self.headers["Content-Length"])
        payload = json.loads(self.rfile.read(size))
        content = payload["messages"][1]["content"]
        context = json.loads(next(item for item in content if item["type"] == "text")["text"])
        encoded = next(item for item in content if item["type"] == "input_audio")["input_audio"]["data"]
        data = base64.b64decode(encoded, validate=True)
        with wave.open(io.BytesIO(data), "rb") as wav:
            frames = wav.readframes(wav.getnframes())
            peak = max(abs(int.from_bytes(frames[i:i + 2], "little", signed=True))
                       for i in range(0, len(frames), 2))
            metadata = {"frames": wav.getnframes(), "peak": peak}
        FeedbackHandler.calls.append({"context": context, "audio": metadata})
        values = [-1.0] if context["round"] == 0 else [-2.0]
        body = json.dumps({"choices": [{"message": {"content": json.dumps({
            "decision": "continue", "values": values, "confidence": .9,
            "reason": "the rendered candidate still has room for a bounded gain change"
        })}}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def run(reaper: Path, dll: Path, scan_cache: Path | None):
    server = ThreadingHTTPServer(("127.0.0.1", 0), FeedbackHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = OpenAICompatibleAudioClient(
            f"http://127.0.0.1:{server.server_port}", "local-audio-contract"
        )
        with host(reaper, dll, scan_cache, size=7, audio=True) as env:
            profile, qa, proc = env
            qa("renderSetup")
            time.sleep(1.5)
            qa("save")
            qa("review")
            import asyncio

            async def exercise():
                async with reviewed_client(profile) as call:
                    project = (await call("project_get"))["project_ref"]
                    rows = (await call("tracks_list", project_ref=project, fields=["track_ref"]))["tracks"]
                    kick = rows[1]["track_ref"]
                    for index, position in enumerate(("post_fx", "post_fader", "master")):
                        render = {"position": position, "start_ms": 0, "duration_ms": 1000,
                                  "recipient": "mcp_client"}
                        if position != "master":
                            render["track_ref"] = kick
                        plan = await call(
                            "changes_preview", project_ref=project,
                            operations=[{"op": "track.set_gain", "track_ref": kick,
                                         "delta_db_range": [-6, 3]}],
                            scope={"max_rounds": 2, "duration_seconds": 90,
                                   "delivery": "compare_only", "render": render},
                        )
                        task = {"plan_id": plan["plan_id"],
                                "idempotency_key": f"agent_{index}"}
                        await call("changes_apply", **task)
                        decide(proc)
                        result = await run_listen_adjust(
                            call, task, client, ranges=[[-6, 3]],
                            context={"position": position, "track_ref": kick},
                            max_rounds=2, wait_seconds=90,
                        )
                        assert result["state"] == "compared"
                        assert result["selected_round"] == 2
                        print(position, "selected round", result["selected_round"])

            asyncio.run(exercise())
            qa("save")
            qa("exit")
            assert proc.wait(timeout=8) == 0
    finally:
        server.shutdown()
        thread.join(timeout=2)
    calls = FeedbackHandler.calls
    assert [item["context"]["position"] for item in calls] == [
        "post_fx", "post_fx", "post_fader", "post_fader", "master", "master"
    ]
    assert all(item["audio"]["frames"] == 48000 and item["audio"]["peak"] > 0 for item in calls)
    print("real REAPER track, bus and master WAV -> audio agent -> two bounded candidates OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--scan-cache", type=Path)
    args = parser.parse_args()
    run(args.reaper, args.dll or compile_host(), args.scan_cache)
