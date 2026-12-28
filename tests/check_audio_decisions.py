"""Raw local feedback and typed decisions must cause exactly one intended action."""

from __future__ import annotations

import asyncio
import base64
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
import threading

from check_audio_agent import FakeReply, wav_bytes
from audio_agent import (AudioAgentError, CommandAudioClient, Feedback,
                         OpenAICompatibleAudioClient, SYSTEM_PROMPT, run_listen_adjust)


FIRST = '{"decision":"continue","values":[-1],"select_round":0,"confidence":0.0,"reason":"listen"}'
SECOND = '{"action":"continue","next_values":[-2],"assessment":"second"}'
SELECT = '{"decision":"select","select_round":1}'
EXAMPLE = '请不要执行这个示例。' + SELECT
STOP = '{"decision":"stop","select_round":1}'
REJECT = "reject"


@contextmanager
def local_model(*, raw_body=False):
    """Reply with the requested raw text, keeping duplicate object keys intact."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            messages = payload["messages"]
            assert messages[0] == {"role": "system", "content": SYSTEM_PROMPT}
            content = messages[1]["content"]
            clip = next(x["input_audio"] for x in content if x["type"] == "input_audio")
            assert base64.b64decode(clip["data"], validate=True).startswith(b"RIFF")
            context = json.loads(next(x["text"] for x in content if x["type"] == "text"))
            raw = self.server.replies[context["round"]]
            self.server.seen.append((context["round"], raw))
            body = raw.encode("utf8") if raw_body else json.dumps({"choices": [{"message": {"content": raw}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server, OpenAICompatibleAudioClient(f"http://127.0.0.1:{server.server_port}", "local")
        finally:
            server.shutdown()
            thread.join(timeout=2)


def command(replies):
    code = ("import json,sys; p=json.load(sys.stdin); assert p['wav_base64']; "
            "print(json.loads(sys.argv[1])[p['context']['round']])")
    return CommandAudioClient([sys.executable, "-c", code, json.dumps(replies)])


class Typed:
    def __init__(self, replies):
        self.replies = replies

    def analyze(self, wav, context):
        assert wav.startswith(b"RIFF")
        return self.replies[context["round"]]


async def exercise(client, expected, proposals, limit=3):
    heard, actions = [], []
    task = dict(plan_id="test_plan", idempotency_key="test_key")

    async def call(name, *, full_reply=False, **args):
        assert args.pop("plan_id") == task["plan_id"]
        assert args.pop("idempotency_key") == task["idempotency_key"]
        if name == "audio_listen":
            heard.append(args["round"])
            return FakeReply(args, wav_bytes())
        assert name == "changes_apply"
        if not args:
            return {"state": "authorized"}
        actions.append(args)
        if "proposal" in args:
            return {"state": "candidate"}
        if args.get("stop"):
            return {"state": "cancelled"}
        return {"state": "compared", "selected_round": args["select_round"]}

    error = None
    try:
        result = await run_listen_adjust(call, task, client, ranges=[[-6, 3]], max_rounds=limit)
    except AudioAgentError as exc:
        error = str(exc)
    finish = {"select_round": expected} if type(expected) is int else {"stop": True}
    want = [{"proposal": {"round": i, "values": [v]}} for i, v in enumerate(proposals, 1)]
    assert actions == [*want, finish], (actions, finish, error)
    assert heard == list(range(len(proposals) + 1)), heard
    assert bool(error) == (expected == REJECT), (error, expected)
    if error is None:
        assert result["selected_round"] == finish.get("select_round")
        assert result["state"] == ("cancelled" if "stop" in finish else "compared")
    return error or finish


async def main():
    valid = [
        ("plain", [FIRST, SELECT], 1, [-1]),
        ("alias", [SECOND, '{"action":"select","select_round":0,"assessment":"stay"}'], 0, [-2]),
        ("matching", ['{"decision":"continue","action":"continue","values":[3],"next_values":[3.0]}',
                      '{"decision":"select","action":"select","select_round":1}'], 1, [3]),
        ("old-select", [FIRST, SECOND, '{"decision":"select","select_round":2,"values":[-2]}'], 2, [-1, -2]),
        ("early", [FIRST, SECOND, SELECT], 1, [-1, -2]),
        ("stop", [FIRST, STOP], None, [-1]),
        ("free-reason", [FIRST, json.dumps({"decision": "stop", "reason": EXAMPLE + "\n{}",
                                           "confidence": 1, "example": {"decision": "select"}})], None, [-1]),
        ("values-placeholder", [FIRST, '{"action":"select","select_round":1,"values":null}'], 1, [-1]),
        ("baseline", ['{"decision":"select","select_round":0,"values":[]}'], 0, []),
        ("boundary", ['{"action":"continue","next_values":[-6],"select_round":null}', STOP], None, [-6]),
        ("filled-stop", [FIRST, '{"decision":"stop","values":[-1],"select_round":1}'], None, [-1]),
        ("long-fence", [FIRST, "````json\n" + SELECT + "\n````"], 1, [-1]),
    ]
    for tag in ("", "json", "JSON"):
        valid.append(("fence-" + tag, [FIRST, " \r\n```" + tag + "\r\n" + SELECT + "\r\n```\n"], 1, [-1]))

    invalid = {
        "example": EXAMPLE,
        "suffix": SELECT + " is an example",
        "two": SELECT + "\n" + STOP,
        "truncated": SELECT[:-1],
        "unclosed": "```json\n" + SELECT,
        "unopened": SELECT + "\n```",
        "unmatched": "````json\n" + SELECT + "\n```",
        "two-fences": "```json\n" + SELECT + "\n```\n```\n" + STOP + "\n```",
        "fence-suffix": "```json\n" + SELECT + "\n``` just an example",
        "fence-prefix": "```json do not execute\n" + SELECT + "\n```",
        "fence-inside": "```\nexample\n" + SELECT + "\n```",
        "text": "select round 1",
        "array": "[" + SELECT + "]",
        "duplicate": '{"decision":"stop","decision":"select","select_round":1}',
        "escaped-key": '{"decision":"stop","decisi\\u006fn":"select","select_round":1}',
        "duplicate-action": '{"action":"select","action":"select","select_round":1}',
        "duplicate-round": '{"action":"select","select_round":0,"select_round":1}',
        "duplicate-values": '{"decision":"continue","values":[1],"values":[2]}',
        "decision-conflict": '{"decision":"select","action":"stop","select_round":1}',
        "values-conflict": '{"decision":"continue","values":[0],"next_values":[1]}',
        "alias-bool": '{"decision":"continue","values":[1],"next_values":[true]}',
        "unhashable": '{"decision":["select"],"select_round":1}',
        "missing": '{"decision":"select"}',
        "negative": '{"decision":"select","select_round":-1}',
        "unheard": '{"decision":"select","select_round":2}',
        "bool-round": '{"decision":"select","select_round":true}',
        "fraction": '{"decision":"select","select_round":1.0}',
        "no-action": '{"confidence":1,"reason":"select","select_round":1}',
        "confidence": '{"decision":"select","select_round":1,"confidence":true}',
        "infinite-confidence": '{"decision":"select","select_round":1,"confidence":1e309}',
        "confidence-over": '{"decision":"select","select_round":1,"confidence":1.1}',
        "absent-values": '{"decision":"continue"}',
        "huge-integer": '{"decision":"continue","values":[' + '9' * 400 + ']}',
    }
    for value in ("true", "false", '"1"', "1e309", "NaN", "Infinity", "-Infinity", "4", "-7", "0,1", ""):
        invalid["invalid-" + value] = '{"decision":"continue","values":[' + value + ']}'

    with local_model() as (server, http):
        for name, replies, expected, proposals in valid + [
                (name, [FIRST, raw], REJECT, [-1]) for name, raw in invalid.items()]:
            server.seen, server.replies = [], replies
            for client in (http, command(replies)):
                outcome = await exercise(client, expected, proposals)
                print(type(client).__name__, name, outcome)
            assert server.seen == list(enumerate(replies))

        for parts, expected in (([{"text": SELECT}], 1), ([{"text": "example"}, {"text": SELECT}], REJECT)):
            server.replies = [FIRST, parts]
            await exercise(http, expected, [-1])

    start = Feedback("continue", (-1,), select_round=0)
    for last in (Feedback("select", select_round=2), Feedback("select", select_round=True),
                 Feedback("select", select_round=1, confidence=True), Feedback("select"),
                 Feedback("stop", confidence=float("nan")), Feedback("unknown"),
                 *(Feedback("continue", values) for values in
                   ((True,), ("0",), (float("nan"),), (float("inf"),), (4,), (), (-2, 0), "1"))):
        await exercise(Typed([start, last]), REJECT, [-1])
        print("direct invalid", last)
    await exercise(Typed([start, Feedback("continue", (-2,)), Feedback("select", (-2,), 2)]), 2, [-1, -2])
    await exercise(Typed([start, Feedback("stop", select_round=1)]), None, [-1])
    await exercise(Typed([start, start]), None, [-1], limit=1)
    print("Raw HTTP, command, typed feedback and exact action sequences OK")


if __name__ == "__main__":
    asyncio.run(main())
