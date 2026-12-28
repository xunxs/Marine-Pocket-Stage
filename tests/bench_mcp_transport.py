"""Compare legacy hex and binary delivery of the SAME authorized clip via stdio."""
import argparse
import asyncio
import base64
import json
import math
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from check_mcp import Bridge, compile_host, host
import server


class Trace(Bridge):
    """Test process only. Measure wire traffic without recording any messages."""

    def _exchange(self, pid, addr, message):
        raw = super()._exchange(pid, addr, message)
        self.stats["bytes"] += len(raw)
        self.stats["calls"] += 1
        return raw

    def query(self, command, project=None):
        # Model an old bridge choosing hex directly, without an extra IPC round trip.
        if self.legacy and command.startswith("clipbin "):
            return {"error": "BAD_QUERY"}
        started = perf_counter_ns()
        data = super().query(command, project)
        self.stats["pipe_ms"] += (perf_counter_ns() - started)/1e6
        self.stats["encode_us"] += data.pop("_encode_us", 0)
        return data

    legacy = False
    stats = dict(bytes=0, calls=0, pipe_ms=0, encode_us=0)


def serve(profile):
    listen = server.listen

    def traced(bridge, args):
        bridge.legacy = not bridge.legacy
        bridge.stats = dict(bytes=0, calls=0, pipe_ms=0, encode_us=0)
        result = listen(bridge, args)
        if isinstance(result, tuple):
            result[0]["_qa"] = dict(bridge.stats, codec="hex" if bridge.legacy else "binary")
        return result

    server.Bridge = Trace
    server.listen = traced
    asyncio.run(server.run(profile))


async def exercise(profile, qa, proc, count):
    assert profile.parent.name.startswith("MCP-qa-")
    qa("renderSetup")
    await asyncio.sleep(1.5)
    qa("save")
    qa("review")
    qa("auto")
    params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).resolve()), "--serve", str(profile)])
    async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
        await client.initialize()

        async def call(name, **kwargs):
            result = await client.call_tool("marine_"+name, kwargs)
            assert not result.isError, result.structuredContent
            return result.structuredContent

        ref = (await call("project_get"))["project_ref"]
        for ms in (500, 4000):
            render = dict(position="master", start_ms=0, duration_ms=ms, recipient="mcp_client")
            scope = dict(max_rounds=0, duration_seconds=180, delivery="compare_only", render=render)
            plan = await call("changes_preview", project_ref=ref, operations=[], scope=scope)
            req = dict(plan_id=plan["plan_id"], idempotency_key="bench"+str(ms))
            state = await call("changes_apply", **req)
            while state["state"] == "rendering":
                await asyncio.sleep(state["retry_after_ms"]/1000)
                state = await call("changes_status", idempotency_key=req["idempotency_key"])
            assert state["state"] == "authorized"
            groups = {"hex": [], "binary": []}
            baseline = None
            for i in range(2*(count+2)):
                start = perf_counter_ns()
                reply = await client.call_tool("marine_audio_listen", dict(req, round=0))
                elapsed = (perf_counter_ns()-start)/1e6
                assert not reply.isError, reply.structuredContent
                stats = reply.structuredContent.pop("_qa")
                audio, = [c for c in reply.content if c.type == "audio"]
                if baseline is None:
                    baseline = (reply.structuredContent, audio.data)
                    assert len(base64.b64decode(audio.data, validate=True)) == 44+ms*192
                assert baseline == (reply.structuredContent, audio.data)
                assert stats["encode_us"] > 0, "Use the benchmark DLL"
                if i >= 4:
                    groups[stats["codec"]].append(dict(stats, stdio_ms=elapsed))
            for label, rows in groups.items():
                assert len(rows) == count
                times = sorted(row["stdio_ms"] for row in rows)
                metrics = {k: round(median(r[k] for r in rows), 3) for k in rows[0] if k != "codec"}
                print(json.dumps(dict(ms=ms, codec=label, n=count, wav_base64=len(baseline[1]),
                                      p95=round(times[math.ceil(count*.95)-1], 3), **metrics)))
            assert (await call("changes_apply", **req, select_round=0))["writes_performed"] == 0
    qa("exit")
    assert proc.wait(timeout=8) == 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--serve", type=Path)
    mode.add_argument("--reaper", type=Path)
    p.add_argument("--dll", type=Path)
    p.add_argument("--count", type=int, default=30)
    args = p.parse_args()
    if args.serve:
        assert args.serve.parent.name.startswith("MCP-qa-")
        serve(args.serve)
    else:
        with host(args.reaper, args.dll or compile_host(bench=True), None, size=7, audio=True) as env:
            asyncio.run(exercise(*env, args.count))
