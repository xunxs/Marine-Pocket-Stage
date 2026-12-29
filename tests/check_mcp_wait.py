"""State changes on the same key, including cancellation and late status replies."""
import asyncio
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/mcp"))
import server

STATUS = "marine_changes_status"
P = "plan_" + "1"*32
PROJECT = "p_" + "2"*32
ARGS = dict(idempotency_key="K")
RUN = dict(ARGS, state="running", project_ref=PROJECT, plan_id=P)
DONE = dict(RUN, state="applied", verified=[], writes_performed=1)


def contract():
    for light in (False, True):
        assert not any(t.name == STATUS for t in server.catalog_for(False, light))
        tool = next(t for t in server.catalog_for(True, light) if t.name == STATUS)
        assert tool.annotations.readOnlyHint
        schema = Draft202012Validator(tool.inputSchema)
        for args in (ARGS, dict(ARGS, wait_ms=0), dict(ARGS, wait_ms=10000, full=True)):
            schema.validate(args)
        for bad in (-1, 10001, 1.5, True, None, [], "2000"):
            assert not schema.is_valid(dict(ARGS, wait_ms=bad))
        assert not schema.is_valid(dict(ARGS, wait_ms=1000, stop=True))


class Script:
    def __init__(self, replies, early=False):
        self.replies = iter(replies)
        self.now = 0
        self.reads = []
        self.early = early

    def query(self, cmd, *, deadline):
        assert cmd == "status K" and self.now < deadline <= self.now + .25
        self.reads.append(self.now)
        data = next(self.replies, None)
        assert data is not None, self.reads
        if isinstance(data, tuple):
            latency, data = data
            self.now += latency
        return data.copy()

    async def sleep(self, seconds):
        assert seconds > 0
        self.now += seconds / 2 if self.early else seconds
        self.early = False


async def scenarios():
    async def check(*replies, ms=5000, times=(0,), full=False, early=False, elapsed=None):
        script = Script(replies, early)

        async def observe(read, timeout):
            # Use virtual time for both admission and observation. The SDK
            # tests below run with the actual event loop and worker pool.
            assert 0 < timeout <= ms/1000
            return await read

        clock = SimpleNamespace(perf_counter=lambda: script.now)
        with (patch.object(server, "time", clock), patch.object(asyncio, "sleep", script.sleep),
              patch.object(asyncio, "wait_for", observe)):
            result = await server._wait_status(script, dict(ARGS, wait_ms=ms, full=full))
        assert script.reads == list(times)
        assert result.pop("status_elapsed_ms") == int(script.now*1000)
        if elapsed is not None:
            assert int(script.now*1000) == elapsed
        return server._error_next_step(result)

    waiting = dict(RUN, state="awaiting_confirmation")
    render = dict(RUN, state="rendering", round=0, phase="loading_snapshot")
    for state in ("authorized", "candidate", "compared", "exported", "applied"):
        assert (await check(dict(DONE, state=state), elapsed=0))["state"] == state
    assert await check(RUN, RUN, DONE, times=(0, .25, .5), full=True, early=True) == DONE
    assert (await check(waiting, RUN, DONE, times=(0, .25)))["state"] == "running"
    for altered in (dict(render, round=1), dict(render, state="authorized"), dict(RUN, state="rendering", round=0)):
        found = await check(render, altered, times=(0, 2))
        assert altered.items() <= found.items()
    assert (await check(dict(RUN, retry_after_ms=1500), DONE, times=(0, 1.5)))["state"] == "applied"
    for ms in (1, 249, 250):
        pending = await check(RUN, ms=ms)
        assert pending == dict(state="running", plan_id=P, retry_after_ms=250)
    for ms in (1, 250, 1250, 2000):
        pending = await check(render, ms=ms, elapsed=ms, early=True)
        assert pending["retry_after_ms"] == 2000-ms and pending["state"] == "rendering"
    pending = await check(render, render, render, ms=5000, elapsed=5000, times=(0, 2, 4))
    assert pending["retry_after_ms"] == 1000
    assert (await check(dict(render, retry_after_ms=7000), ms=5000, elapsed=5000))["retry_after_ms"] == 2000
    assert (await check(render, DONE, ms=2001, times=(0, 2)))["state"] == "applied"
    # At or beyond the deadline, a late answer cannot be attributed to this observation.
    for latency in (.125, .25):
        late = await check((latency, DONE), ms=125)
        assert late["state"] == "unknown" and "writes_performed" not in late and "plan_id" not in late
        assert (await check(DONE))["state"] == "applied"
    for err in ("NOT_BOUND", "READ_ONLY", "HOST_BUSY", "BRIDGE_BUSY", "BINDING_CHANGED", "PROJECT_CHANGED"):
        fail = await check(RUN, dict(error=err), times=(0, .25))
        assert fail["state"] == "unknown" and fail["error"] == err and "plan_id" not in fail
    for state, error in (("expired", "PLAN_EXPIRED"), ("cancelled", "CLIENT_STOPPED"),
                         ("cancelled", "CLIENT_DISCONNECTED"), ("partial", "OUTPUT_PARTIAL")):
        end = dict(RUN, state=state, error=error)
        assert end.items() <= (await check(waiting, end, DONE, times=(0, .25))).items()
        assert (await check(waiting, DONE, end, times=(0, .25)))["state"] == "applied"
    stop = dict(RUN, state="cancelled", writes_performed=0, cancel_reason="CLIENT_STOPPED")
    legacy = dict(stop, error=stop["cancel_reason"])
    del legacy["cancel_reason"]
    for end in (legacy, stop):
        assert await check(end, full=True, elapsed=0) == stop
    for contradiction in (dict(legacy, files_created=1), dict(legacy, selected_round=1),
                          dict(legacy, cancel_reason="USER_STOPPED"), dict(legacy, writes_performed=1),
                          dict(legacy, state="partial"), dict(legacy, state="unknown")):
        view = await check(contradiction)
        assert view["error"] == "CLIENT_STOPPED" and contradiction.items() <= view.items()
    for changed in (dict(plan_id="plan_"+"3"*32), dict(project_ref="p_"+"4"*32), dict(idempotency_key="Q")):
        result = await check(RUN, dict(DONE, private="private", **changed), times=(0, .25), full=True)
        assert result["state"] == "unknown" and "private" not in result and "plan_id" not in result
    for old in (dict(state="running"), dict(state="applied", verified=[{"op": "track.rename"}])):
        view = await check(old, full=True)
        assert old.items() <= view.items() and "plan_id" not in view and "original key" in view["next_step"]
    print("Identity, early wake, state/phase/round, back-off, completion/expiry, cancellation and late reply OK")


class Simulated:
    def __init__(self, profile):
        self.stopped = False
        self.count = 0
        self.lock = threading.Lock()

    def query(self, cmd, *, deadline=None):
        with self.lock:
            if cmd == "project":
                return dict(project_ref=PROJECT, read_only=False, reads=self.count)
            if cmd == "status R":
                return dict(RUN, idempotency_key="R", state="rendering", round=1)
            if cmd == "status K":
                self.count += 1
            else:
                assert cmd == f"stop {P} K" and not self.stopped
                self.stopped = True
            if self.stopped:
                return dict(RUN, state="cancelled", writes_performed=0, error="CLIENT_STOPPED")
            return RUN.copy()


async def sdk(light):
    params = StdioServerParameters(command=sys.executable, args=["-B", __file__, "serve", str(int(light))])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert "wait_ms" in tools[STATUS].inputSchema["properties"]

        async def call(name=STATUS, **args):
            reply = await client.call_tool(name, args)
            data = reply.structuredContent
            assert reply.isError == ("error" in data) and len(reply.content) == 1
            assert data == json.loads(reply.content[0].text)
            return data

        for bad in (-1, 10001, 1.5, True, False, None, [], "2000"):
            assert (await call(**ARGS, wait_ms=bad))["error"] == "INVALID_ARGUMENTS"
        assert (await call(**ARGS, wait_ms=500, stop=True))["error"] == "INVALID_ARGUMENTS"
        assert (await call("marine_project_get"))["reads"] == 0
        pending = await call(idempotency_key="R", wait_ms=100)
        assert pending["status_elapsed_ms"] >= 100 and pending["status_elapsed_ms"] + pending["retry_after_ms"] >= 1999
        assert await call(**ARGS) == await call(**ARGS, wait_ms=0) == dict(state="running", plan_id=P)
        pending = asyncio.create_task(call(**ARGS, wait_ms=10000, full=True))
        for _ in range(50):
            if (await call("marine_project_get"))["reads"] > 2:
                break
            await asyncio.sleep(.01)
        else:
            raise AssertionError("no pending status read")
        assert not pending.done()
        stop = await call("marine_changes_apply", **ARGS, plan_id=P, stop=True)
        assert stop["cancel_reason"] == "CLIENT_STOPPED" and "error" not in stop
        assert await call(**ARGS) == stop
        end = await asyncio.wait_for(pending, 2)
        assert stop.items() <= end.items() and end["status_elapsed_ms"] >= 250
        print("SDK", "light" if light else "full", "validation, immediate, concurrent read and stop OK")


if __name__ == "__main__":
    if "serve" in sys.argv:
        server.Bridge = Simulated
        asyncio.run(server.run(ROOT, bool(int(sys.argv[-1]))))
    else:
        contract()
        asyncio.run(scenarios())
        for light in (False, True):
            asyncio.run(sdk(light))
