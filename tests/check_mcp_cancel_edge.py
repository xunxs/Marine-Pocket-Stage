"""真实 SDK 在最后一次工作返回时处理取消。同连接继续 ping、查原键、提交另一键。"""
import argparse
import asyncio
from functools import partial
import json
from pathlib import Path
import sys
from unittest.mock import patch

from mcp.server.stdio import stdio_server
from mcp.shared.session import RequestResponder

import check_mcp_cancel as fixture
from check_mcp_cancel import APPLY, OTHER, PLAN, PROJECT, STATUS
from check_mcp_cancel_ready import Schedule, request_id


class Observe(Schedule):
    def worker(self, frame, event, arg):
        # 复用 Future 完成排队的观测。这里只停在最终结果产生后。
        if frame.f_code is asyncio.BaseEventLoop.call_soon_threadsafe.__code__:
            super().worker(frame, event, arg)

    def loop(self, frame, event, arg):
        if event == "call" and frame.f_code is RequestResponder.respond.__code__:
            responder = frame.f_locals["self"]
            if responder.request_id == 31:
                self.log("respond", responder.cancelled, responder._completed)
        super().loop(frame, event, arg)


class Pipe(fixture.Pipe):
    target = "original"

    def handle(self, command):
        if command == APPLY:
            self.target = "renamed"
        return super().handle(command)


class Workers(fixture.Workers):
    def submit(self, fn, *args, **kwargs):
        if request_id() != 31:
            return super().submit(fn, *args, **kwargs)

        def finish():
            value = fn(*args, **kwargs)
            self.watch.log("result", value.get("state"), value.get("error"))
            self.watch.listed.set()
            assert self.watch.resume.wait(8)
            self.watch.local.catalog = True
            return value

        return super().submit(finish)


async def ping(lines, runner):
    lines.send(35, "ping")
    pong = asyncio.create_task(lines.receive(35))
    try:
        done, _ = await asyncio.wait([pong, runner], timeout=5, return_when=asyncio.FIRST_COMPLETED)
        if pong in done:
            assert pong.result() == {}
            return True
        assert runner in done
        return False
    finally:
        pong.cancel()
        await asyncio.gather(pong, return_exceptions=True)


async def run(case, order, before):
    watch = Observe(bridge, order)
    pool, lines = Workers(), fixture.Lines()
    pool.watch = watch
    asyncio.get_running_loop().set_default_executor(pool)
    pipe = Pipe(APPLY, False)
    if case == "pending":
        pipe.state = "awaiting_confirmation"
    client = bridge.Bridge(Path())
    client.file = pipe
    watch.install()
    cancelled = order in ("worker", "waiting")
    broken = before and order == "worker" and case != "pending"
    crash = status = None
    with (pipe.transport(), patch.object(server, "Bridge", lambda _: client),
          patch.object(server, "stdio_server", partial(stdio_server, lines, lines))):
        job = asyncio.create_task(server.run(Path(), on_demand=True))
        try:
            lines.send(1, "initialize", protocolVersion="2025-11-25", capabilities={},
                       clientInfo=dict(name="cancel-edge-test", version="1"))
            await lines.receive(1)
            lines.send(None, "notifications/initialized")
            if case != "first":
                lines.send(2, "tools/list")
                assert len((await lines.receive(2))["tools"]) == 11
            start = len(pipe.entered)
            if case == "first":
                lines.send(31, "tools/list")
            elif case == "invalid":
                op = dict(op="track.rename", track_ref="t_"+"a"*12+"_"+"b"*32, name="C", confirmed=True)
                lines.send(31, "tools/call", name="marine_changes_preview",
                           arguments=dict(project_ref=PROJECT, operations=[op]))
            elif case == "pending":
                lines.call(31, STATUS, wait_ms=3500)
            else:
                lines.call(31, APPLY)
            assert await asyncio.to_thread(watch.listed.wait, 4)
            expected = {"first": ["project"], "invalid": [], "applied": [APPLY], "pending": [STATUS]}
            assert pipe.entered[start:] == expected[case]
            if case == "invalid":
                assert ("result", "rejected", "INVALID_ARGUMENTS") in watch.events, watch.events
            if case == "applied":
                assert pipe.state == "applied" and pipe.acks[-1] == APPLY and pipe.target == "renamed"
                pipe.target = "manual"
                watch.log("manual")
            if cancelled:
                lines.send(None, "notifications/cancelled", requestId=31)
                await lines.receive(31, cancelled=True)
                watch.log("cancel-received")
                if order == "worker":
                    assert watch.cancel == (True, True, False, 0), watch.events
                else:
                    assert watch.cancel and watch.cancel[0] and not watch.queued.is_set()
                watch.resume.set()
            else:
                if order == "wrong":
                    lines.send(None, "notifications/cancelled", requestId="31")
                    lines.send(32, "ping")
                    assert await lines.receive(32) == {}
                watch.resume.set()
                result = await lines.receive(31)
                assert not watch.cancel
                if case == "first":
                    assert len(result["tools"]) == 11
                elif case == "invalid":
                    assert result["error"] == "INVALID_ARGUMENTS"
                else:
                    assert result["state"] == "applied"
            await pool.drain(cancelled)
            alive = await ping(lines, job)
            assert pipe.entered[start:] == expected[case]
            if alive:
                lines.call(36, STATUS)
                receipt = await lines.receive(36)
                status = receipt["state"]
                assert status == pipe.state
                if status == "not_found":
                    assert receipt["error"] == "UNKNOWN_REQUEST"
                else:
                    assert receipt["plan_id"] == PLAN and receipt["idempotency_key"] == "K"
                lines.call(37, OTHER)
                assert (await lines.receive(37))["idempotency_key"] == "Q"
                await pool.drain(False)
        finally:
            watch.close()
            lines.incoming.put_nowait(None)
            try:
                await job
            except BaseExceptionGroup as group:
                error = group
                while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
                    error = error.exceptions[0]
                if not (broken and isinstance(error, AssertionError) and str(error) == "Request already responded to"):
                    raise
                crash = str(error)
    print("EDGE", json.dumps(dict(case=case, order=order, events=watch.events, ping=alive, crash=crash,
                                  status=status, live=pipe.target, writes=pipe.processed.count(APPLY)), separators=(",", ":")), flush=True)
    assert not watch.faults and not client.lock.locked() and all(h.closed for h in pipe.handles)
    assert lines.outgoing.empty() and pipe.entered == pipe.processed == pipe.acks
    assert pipe.processed.count(APPLY) == int(case == "applied")
    assert pipe.target == ("manual" if case == "applied" else "original")
    assert pipe.processed.count(OTHER) == int(alive)
    assert bool(crash) == broken == (not alive)
    assert (("respond", True, True) in watch.events) == broken


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--wt02", action="store_true", help="要求复现重复响应引发的断连")
    options = parser.parse_args()
    sys.path.insert(0, str(options.root.resolve(strict=True) / "src/mcp"))
    import bridge
    import server
    fixture.bridge = bridge
    for item in ("first", "invalid", "applied", "pending"):
        for policy in (("worker",) if item == "pending" else ("worker", "waiting", "normal", "wrong")):
            asyncio.run(asyncio.wait_for(run(item, policy, options.wt02), 20))
