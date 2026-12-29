"""Exercise both real stdio catalogs offline. Only the project bridge is a test double."""
import asyncio
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator as Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from check_mcp_discovery import GET, PREVIEW, Inspect, ROOT, plan, track
import server

OP = "project.render"
SINGLE = dict(op=OP, stem="Single")
MASTER = dict(stem="Mix", position="master")
TRACKS = [dict(stem=f"Out_{i}", position="post_fader", track_ref=track[:-32]+f"{i:032X}")
          for i in range(10, 19)]


def group(*targets, **options):
    return dict(op=OP, targets=list(targets), **options)


async def exercise(light):
    params = StdioServerParameters(command=sys.executable, args=[
        "-B", str(Path(__file__).resolve()), "serve", *(["--on-demand"] if light else [])])
    results = []
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def check(args, error=None, path=()):
            raw = await client.call_tool(PREVIEW, args)
            data = raw.structuredContent
            assert raw.isError == bool(error) and data == json.loads(raw.content[0].text)
            assert data.get("error") == error and data["writes_performed"] == 0 and "plan_id" not in data, data
            if error:
                assert data["state"] == "rejected" and "wire" not in data
                assert data["path"] == ["operations", 0, *path] and data["reason"], data
                assert OP in data["next_step"] and "private" not in str(data)
            else:
                assert data["state"] == "previewed" and data["wire"].count(" y,") == 1
            results.append(data)
            return data.get("wire")

        # No listing or definitions required, even when master comes first.
        a, b = TRACKS[:2]
        direct = group(MASTER, b, a, start_ms=137, duration_ms=83)
        old = await check(plan(SINGLE))
        assert old == "batch y,render,Single,master,-,0,0"
        assert await check(plan(direct)) == (f"batch y,stems,137,83,Mix,master,-,Out_11,post_fader,{b['track_ref']},"
                                             f"Out_10,post_fader,{a['track_ref']}")
        tools = {t.name: t.inputSchema for t in (await client.list_tools()).tools}
        assert "marine_changes_apply" not in tools
        visible = Validator(tools[PREVIEW])
        assert ("targets" not in str(visible.schema)) == light
        info = (await client.call_tool(GET, {"definitions": [OP], "full": True})).structuredContent
        assert info["writes"] is False and info["limits"]["render_tracks"] == 8
        assert list(info["definitions"]) == [OP] and set(info["definitions"][OP]["$defs"]) == {"track", "ms", "stem"}
        render = Validator(info["definitions"][OP])
        Validator.check_schema(render.schema)
        for step in (SINGLE, direct, group(a), group(b, start_ms=137), group(a, duration_ms=1800000)):
            visible.validate(plan(step))
            render.validate(step)
        assert await check(plan(group(b, start_ms=137))) == f"batch y,stems,137,0,Out_11,post_fader,{b['track_ref']}"
        for count in (1, 2, 8):
            rows = TRACKS[:count][::-1]
            fx = [dict(t, position="post_fx") for t in rows]
            for targets in (rows, fx, [*rows, MASTER]):
                ms = 1800000 // len(targets)
                step = group(*targets, duration_ms=ms)
                visible.validate(plan(step))
                render.validate(step)
                wire = await check(plan(step))
                fields = wire.split(",")
                assert fields[:4] == ["batch y", "stems", "0", str(ms)]
                assert fields[4::3] == [t["stem"] for t in targets]
                assert fields[5::3] == [t["position"] for t in targets]
                assert fields[6::3] == [t.get("track_ref", "-") for t in targets]
            for bad in (group(*fx, MASTER), group(MASTER, *fx)):
                assert not render.is_valid(bad)
                await check(plan(bad), "POST_FX_WITH_MASTER", ["targets"])
        invalid = "INVALID_ARGUMENTS"
        malformed = [
            (dict(op=OP), ["stem"]),
            (group(), ["targets"]), (group(None), ["targets", 0]), (dict(op=OP, targets=None), ["targets"]),
            (group(a, stem="extra"), []), (group(a, position="master"), []), (group(a, track_ref=b["track_ref"]), []),
            (group(a, duration_ms=0), ["duration_ms"]), (group(a, duration_ms=19), ["duration_ms"]),
            (group(a, start_ms=0.5), ["start_ms"]), (group(a, pre_roll_ms=1), ["pre_roll_ms"]),
            (group(a, tail_ms=1), ["tail_ms"]), (group(a, recipient="mcp_client"), ["recipient"]),
            (group(*TRACKS, MASTER), ["targets"]),
        ]
        for target, key in [
            (dict(stem="missing", track_ref=track), "position"), (dict(a, position="pre_fx"), "position"),
            (dict(a, stem="private\n"), "stem"), (dict(a, stem="../private"), "stem"),
            (dict(a, stem="x"*65), "stem"), (dict(a, track_ref=track+"\n"), "track_ref"),
            (dict(a, track_ref="local_private"), "track_ref"), (dict(stem="x", position="post_fx"), "track_ref"),
            (dict(MASTER, track_ref=track), "track_ref"), (dict(a, start_ms=0), "start_ms"),
            (dict(a, file="private"), "file"),
        ]:
            malformed.append((group(b, target), ["targets", 1, key]))
        for step, path in malformed:
            assert not render.is_valid(step) and visible.is_valid(plan(step)) == light, step
            await check(plan(step), invalid, path)
        for step, error, path in [
            (group(MASTER), "BAD_RENDER_TARGET", ["targets"]),
            (group(*TRACKS), "BAD_RENDER_TARGET", ["targets"]),
            (group(a, MASTER, dict(MASTER, stem="Other")), "DUPLICATE_RENDER_TARGET", ["targets", 2, "position"]),
            (group(a, dict(b, position="post_fx")), "MIXED_RENDER_POSITIONS", ["targets"]),
            (group(MASTER, dict(b, position="post_fx"), a), "MIXED_RENDER_POSITIONS", ["targets"]),
        ]:
            assert not render.is_valid(step) and visible.is_valid(plan(step)) == light
            await check(plan(step), error, path)
        # Cross-field identities and total duration also need server-side checks.
        for step, error, path in [
            (group(a, dict(b, stem=a["stem"].upper())), "DUPLICATE_OUTPUT", ["targets", 1, "stem"]),
            (group(a, dict(b, track_ref=a["track_ref"].lower())), "DUPLICATE_RENDER_TARGET", ["targets", 1, "track_ref"]),
            (group(*TRACKS[:8], MASTER, duration_ms=200001), "BAD_WINDOW", ["duration_ms"]),
            (group(a, start_ms=86399981, duration_ms=20), "BAD_WINDOW", ["duration_ms"]),
        ]:
            render.validate(step)
            await check(plan(step), error, path)
        scope = dict(max_rounds=0, duration_seconds=20, delivery="compare_only")
        for request in (plan(direct, SINGLE), plan(direct, scope=scope)):
            await check(request, "STANDALONE_OUTPUT_REQUIRED", ["targets"])
        assert await check(plan(SINGLE)) == old
        assert await check(plan(dict(op=OP, **a))) == f"batch y,render,Out_10,post_fader,{a['track_ref']},0,0"
    return results


def receipts():
    p, key = "plan_" + "a"*32, "original"
    args = dict(idempotency_key=key, plan_id=p)
    row = dict(file="Media/Out_10.wav", track_number=3, position="post_fader", track_ref=TRACKS[0]["track_ref"])
    master = dict(file="Media/Mix.wav", position="master")
    window = dict(targets=[dict(row, name="同名"), master], start_ms=137, duration_ms=83, end_ms=220,
                  sample_rate_hz=48000, channels=2, recipient="local", pre_roll_ms=0, tail_ms=0)
    preview = dict(state="previewed", plan_id=p, writes_performed=0, window=window, changes=[dict(window, op=OP)])
    assert server._brief(preview, PREVIEW, {}) == preview
    host = Inspect(ROOT)
    host.lost_reply = "BAD_WINDOW"  # Host rejected the duration calculated from project length.
    refused = server.invoke(host, PREVIEW, plan(group(*TRACKS[:8], MASTER)))
    assert refused["error"] == "BAD_WINDOW" and "200000" in refused["reason"]
    assert refused["path"] == ["operations", 0, "duration_ms"] and refused["writes_performed"] == 0
    measured = dict(state="delivered", start_frame=6576, frames=3984,
                    audio=dict(sample_peak_dbfs=-3., rms_dbfs=-6., over_0_dbfs=False))
    for state, count, error in [("exported", 2, None), ("partial", 1, "OUTPUT_PARTIAL"), ("cancelled", 0, "CLIENT_STOPPED")]:
        files = [dict(t, **measured) if i < count else dict(t, state="not_delivered") for i, t in enumerate([row, master])]
        receipt = dict(args, state=state, files=files, files_created=count, cleanup_pending=count == 1, writes_performed=0)
        if error:
            receipt["error"] = error

        class Host:
            def query(self, command):
                assert command in (f"status {key}", f"apply {p} {key}")
                return receipt.copy()

        for full in (False, True):
            status = server.invoke(Host(), "marine_changes_status", dict(idempotency_key=key, full=full))
            replay = server.invoke(Host(), "marine_changes_apply", dict(args, full=full))
            expected = receipt.copy()
            if state == "cancelled":
                expected["cancel_reason"] = expected.pop("error")
            assert status == replay == expected
            if state == "partial":
                assert "Do not replay" in server._error_next_step(status)["next_step"]


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        server.Bridge = Inspect
        asyncio.run(server.run(ROOT, "--on-demand" in sys.argv))
    else:
        full = asyncio.run(exercise(False))
        assert full == asyncio.run(exercise(True))
        print("完整与按需各", len(full), "条预览，结果相同")
        for case in full:
            print(case.get("wire") or (case["error"], case["path"], case["reason"]))
        receipts()
        print("模拟回执通过，预览、交付、部分、取消、原键和逐件实得均保留")
