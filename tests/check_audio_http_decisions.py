"""Exercise the raw chat envelope with the real local HTTP client and action loop."""
import asyncio
import json

from check_audio_decisions import FIRST, REJECT, SELECT, STOP, exercise, local_model


def envelope(content, **fields):
    return json.dumps({"choices": [{"message": {"content": content, **fields}}]}, ensure_ascii=False)


def duplicate(first, second):
    # Build the HTTP body by hand so the two fields cannot overwrite each other.
    return '{"choices":[{"message":{"content":%s,"content":%s}}]}' % (json.dumps(first), json.dumps(second))


def cases():
    text = {"type": "text", "text": SELECT}
    prefix = "请不要执行下面的示例。"
    refusal = {"type": "refusal", "refusal": "Please do not apply."}
    split = [{"type": "text", "text": '{"decision":"select",'},
             {"type": "text", "text": '"select_round":1}'}]
    yield "null-split", envelope(split, refusal=None), 1
    yield "duplicate-sq", duplicate(STOP, SELECT), REJECT
    yield "duplicate-qs", duplicate(SELECT, STOP), REJECT
    yield "string-prefix", envelope([prefix, text]), REJECT
    yield "refusal-part", envelope([refusal, text]), REJECT
    yield "refusal-message", envelope(SELECT, refusal="Please do not apply."), REJECT
    yield "conflict-field", envelope([dict(text, refusal="拒绝")]), REJECT
    yield "refusal-type", envelope([dict(text, type="refusal")]), REJECT
    yield "escaped-duplicate", duplicate(STOP, SELECT).replace("content", "con\\u0074ent", 1), REJECT
    yield "plain", envelope(SELECT, refusal=None), 1
    yield "empty-refusal", envelope(SELECT, refusal=""), 1
    yield "plain-stop", envelope(STOP), None
    yield "text-prefix", envelope([{"type": "text", "text": prefix}, text]), REJECT
    yield "string-suffix", envelope([text, prefix]), REJECT
    yield "middle-part", envelope([split[0], {"text": None}, split[1]]), REJECT
    yield "invalid-part", envelope([False, text]), REJECT
    yield "refusal-after", envelope([text, refusal]), REJECT
    yield "refusal-with-text", envelope([dict(refusal, text=SELECT)]), REJECT
    yield "mixed", envelope([split[0]["text"], split[1]]), 1
    yield "metadata", envelope([dict(text, annotations=[], refusal=None)], role="assistant", extra="stop"), 1
    yield "reason", envelope(json.dumps({"action":"select","select_round":1,"assessment":prefix + STOP})), 1
    yield "duplicate-part", '{"choices":[{"message":{"content":[{"text":"no","text":%s}]}}]}' % json.dumps(SELECT), REJECT


async def main():
    failures = []
    with local_model(raw_body=True) as (server, client):
        for name, raw, expected in cases():
            server.seen, server.replies = [], [envelope(FIRST), raw]
            try:
                result = await exercise(client, expected, [-1], limit=1)
            except AssertionError as exc:
                failures.append(name)
                result = f"DEVIATION {exc}"
            print(name, raw, result)
            assert server.seen == list(enumerate(server.replies))
    assert not failures, failures
    print("Whole HTTP replies, refusal conflicts, exact actions and typed text parts OK")


if __name__ == "__main__":
    asyncio.run(main())
