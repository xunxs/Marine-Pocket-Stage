"""A comparison can wait for the requested WAV. Only the host can grant access."""
import asyncio
from pathlib import Path
import sys
from unittest.mock import Mock, patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from check_mcp_contract import ROOT, project
import server

TOOL = "marine_audio_listen"
TASK = {"plan_id": "plan_" + "3" * 32, "idempotency_key": "Key", "round": 1}
PENDING = {"state": "rejected", "error": "RENDER_PENDING", "writes_performed": 0}


def wav(duration=20, paired=1):
    return dict(project_ref=project, position="master", start_ms=0, duration_ms=duration, channels=2,
                sample_rate_hz=48000, frames=48*duration, monitor_gain_db=0, paired_round=paired,
                offset_frames=0, round=1, pcm16=bytes(min(duration*192, 384000)))


class Script:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.times, self.clock = [], 0
        self.early = True

    def query(self, cmd):
        self.times.append(self.clock)
        assert cmd in [f"clipbin {TASK['plan_id']} Key 1 {part}" for part in (0, 1)]
        return self.responses.pop(0).copy()

    def perf_counter(self):
        return self.clock

    async def sleep(self, dt):
        assert dt > 0
        self.clock += dt / 2 if self.early else dt
        self.early = False  # Timers can resume early.


async def edges():
    async def check(*replies, ms=5000, expected=(0,), cancel=False):
        host = Script(*replies)

        async def checkpoint():
            if cancel and host.times:
                raise asyncio.CancelledError

        with patch.object(server, "time", host), patch.object(asyncio, "sleep", host.sleep):
            try:
                result = await server._wait_clip(host, dict(TASK, wait_ms=ms), check_cancelled=checkpoint)
                assert not cancel
            except asyncio.CancelledError:
                assert cancel
                result = None
        assert tuple(host.times) == expected and not host.responses, host.times
        return result

    assert await check(PENDING, ms=0) == PENDING
    assert (await check(PENDING, ms=1200))["retry_after_ms"] == 800
    assert (await check(PENDING, PENDING, ms=2750, expected=(0, 2)))["retry_after_ms"] == 1250
    await check(PENDING, cancel=True)
    for error in ("AUDIO_NOT_AUTHORIZED", "ROUND_UNAVAILABLE", "BINDING_CHANGED", "HOST_BUSY"):
        denied = dict(PENDING, error=error)
        assert await check(denied) == denied
    unknown = dict(PENDING, state="unknown")
    assert await check(unknown) == unknown
    assert await check(PENDING, {"error": "AUDIO_NOT_AUTHORIZED"}, expected=(0, 2)) == {"error": "AUDIO_NOT_AUTHORIZED"}
    assert await check(wav(3000), PENDING, expected=(0, 0)) == {"error": "INCOMPLETE_AUDIO"}
    assert await check(wav(paired=2)) == {"error": "INVALID_RESPONSE"}
    meta, clip = await check(PENDING, PENDING, wav(), expected=(0, 2, 4))
    assert meta["round"] == meta["paired_round"] == 1 and clip.type == "audio"
    host = Mock()
    baseline = dict(TASK, round=0, paired_round=1)
    host.query.return_value = dict(wav(paired=2), round=0)
    assert server.listen(host, baseline)["error"] == "INVALID_RESPONSE"
    host.query.assert_called_once_with(f"clipbin {TASK['plan_id']} Key 0 0 1")
    host.query.reset_mock()
    for pair in (True, -1, 21):
        assert server.listen(host, dict(baseline, paired_round=pair))["error"] == "INVALID_ARGUMENTS"
    assert server.listen(host, dict(TASK, paired_round=1))["error"] == "INVALID_ARGUMENTS"
    host.query.assert_not_called()
    host.query.return_value = {"error": "BAD_QUERY"}
    assert server.listen(host, baseline)["error"] == "BAD_QUERY"
    host.query.assert_called_once()  # Never fall back to a different pair.
    print("Clip readiness, replay pairing, bounded backoff, cancellation, revocation and mismatched samples OK")


async def sdk(light):
    p = StdioServerParameters(command=sys.executable, args=["-B", str(Path(__file__).resolve()), str(int(light))])
    async with stdio_client(p) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {x.name: x for x in (await client.list_tools()).tools}
        assert len(tools) == 11
        field = tools[TOOL].inputSchema["properties"]["wait_ms"]
        assert field["minimum"] == 0 and field["maximum"] == 10000
        for value in (-1, True, 10001):
            result = await client.call_tool(TOOL, dict(TASK, wait_ms=value))
            assert result.isError and result.structuredContent["error"] == "INVALID_ARGUMENTS"
        for req in (TASK, dict(TASK, wait_ms=0)):
            result = await client.call_tool(TOOL, req)
            assert result.isError and result.structuredContent["error"] == "RENDER_PENDING"
        result = await client.call_tool(TOOL, dict(TASK, wait_ms=8000))
        assert not result.isError and [v.type for v in result.content] == ["text", "audio"]
        assert result.structuredContent["paired_round"] == 1
        print("SDK", "compact" if light else "full", "clip read only OK")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        class Fixture(Script):
            def __init__(self, profile):
                assert profile == ROOT
                super().__init__(PENDING, PENDING, PENDING, wav())

            def query(self, cmd):
                if cmd == "project":
                    return dict(read_only=False)
                return super().query(cmd)

        server.Bridge = Fixture
        asyncio.run(server.run(ROOT, bool(int(sys.argv[1]))))
    else:
        asyncio.run(edges())
        for mode in (False, True):
            asyncio.run(sdk(mode))
