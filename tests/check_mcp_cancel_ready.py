"""在真实 SDK 自动取目录时取消。只控制执行次序，不改动 Future、任务或 SDK。"""
import asyncio
from concurrent.futures import ThreadPoolExecutor, wait
import json
import sys
import threading

from anyio.streams.memory import MemoryObjectSendStream
from mcp.server.lowlevel.server import request_ctx
from mcp.shared.session import BaseSession


def request_id():
    ctx = request_ctx.get(None)
    return ctx.request_id if ctx else None


class Schedule:
    """21 占用桥，22 刷新目录。31 是被测请求，取消时观察其原始 responder。"""
    def __init__(self, bridge, order):
        self.query = bridge.Bridge.query.__code__
        self.order = order
        self.busy, self.unlock = threading.Event(), threading.Event()
        self.listed, self.resume = threading.Event(), threading.Event()
        self.queued, self.next_turn = threading.Event(), threading.Event()
        self.local = threading.local()
        self.events, self.jobs, self.faults = [], [], []
        self.owner = self.cancel = None

    def log(self, *args):
        self.events.append(args)

    def worker(self, frame, event, arg):
        try:
            if frame.f_code is self.query:
                if request_id() == 21 and event == "c_return" and getattr(arg, "__name__", "") == "acquire":
                    if getattr(arg, "__self__", None) is frame.f_locals["self"].lock:
                        self.busy.set()
                        assert self.unlock.wait(8)
                if request_id() != 31:
                    return
                verb = frame.f_locals["command"].split()[0]
                if event == "call":
                    self.log("query", verb)
                    if verb == "apply" and self.order == "loop":
                        assert self.next_turn.wait(8)
                if event == "return" and verb == "project":
                    self.log("catalog-read", arg.get("read_only"))
                    self.listed.set()
                    assert self.resume.wait(8)
                    self.local.catalog = True
            elif (event == "return" and frame.f_code is asyncio.BaseEventLoop.call_soon_threadsafe.__code__
                  and getattr(self.local, "catalog", False)):
                cb = frame.f_locals["callback"]
                if getattr(cb, "__qualname__", "").endswith("_chain_future.<locals>._set_state"):
                    self.local.catalog = False
                    self.log("catalog-completion-queued")
                    self.queued.set()
        except BaseException as error:
            self.faults.append(repr(error))

    def loop(self, frame, event, arg):
        try:
            code = frame.f_code
            if event == "return" and code is ThreadPoolExecutor.submit.__code__ and request_id() == 31:
                self.owner = asyncio.current_task()
                self.jobs.append(arg)
                self.log("submitted", len(self.jobs), self.owner.cancelling())
                if len(self.jobs) == 2 and self.order == "worker":
                    # 只允许这项已经提交的工作先结束，不启动任何额外调用。
                    assert not wait([arg], timeout=8).not_done
                    self.log("worker-first")
            elif event == "call" and code is MemoryObjectSendStream.send_nowait.__code__:
                msg = getattr(frame.f_locals["item"], "message", None)
                notice = getattr(msg, "root", None)
                if (getattr(notice, "method", None) == "notifications/cancelled"
                        and notice.params.get("requestId") == 31 and self.order in ("worker", "loop")):
                    self.log("notice-decoded")
                    self.resume.set()
                    assert self.queued.wait(8)
            elif event == "call" and code is BaseSession._send_response.__code__ and not self.cancel:
                if (frame.f_locals["request_id"] == 31 and
                        getattr(frame.f_locals["response"], "message", None) == "Request cancelled"):
                    responder = frame.f_back.f_locals["self"]
                    future = self.owner._fut_waiter
                    self.cancel = (responder.cancelled, future.done(), future.cancelled(), self.owner.cancelling())
                    self.log("sdk-cancel", *self.cancel)
        except BaseException as error:
            self.faults.append(repr(error))

    def install(self):
        self.old_loop, self.old_worker = sys.getprofile(), threading.getprofile()
        threading.setprofile(self.worker)
        sys.setprofile(self.loop)

    def close(self):
        self.unlock.set()
        self.resume.set()
        self.next_turn.set()
        sys.setprofile(self.old_loop)
        threading.setprofile(self.old_worker)

if __name__ == "__main__":
    import argparse
    from functools import partial
    from importlib.metadata import version
    from pathlib import Path
    from unittest.mock import patch
    from mcp.server.stdio import stdio_server

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--wt02", action="store_true", help="要求复现 WT02 的旧行为")
    options = parser.parse_args()
    sys.path.insert(0, str(options.root.resolve(strict=True) / "src/mcp"))
    import bridge
    import server
    import check_mcp_cancel as fixture
    fixture.bridge = bridge
    from check_mcp_cancel import APPLY, PLAN, PROJECT, STATUS

    print("SDK", version("mcp"), "AnyIO", version("anyio"), "WT02" if options.wt02 else "修后")

    class Pipe(fixture.Pipe):
        def WriteFile(self, handle, data, op):
            if data != b".":
                self.observer.log("write", data.split()[1].decode())
            return super().WriteFile(handle, data, op)

        def handle(self, command):
            if command == "project":
                return dict(project_ref=PROJECT, read_only=False, auto_approve=not self.ask)
            if command.startswith("batch n,"):
                self.valid = True
                return dict(state="previewed", project_ref=PROJECT, plan_id=PLAN, writes_performed=0)
            if command == APPLY:
                assert self.valid and self.state == "not_found"
                self.state = "awaiting_confirmation" if self.ask else "applied"
                self.observer.log("model", self.state)
            if command.startswith("status ") and command != STATUS:
                return dict(error="UNKNOWN_REQUEST", state="not_found")
            if command == APPLY or command == STATUS:
                return super().handle(STATUS)
            return super().handle(command)

    async def run(start, order, ask=False):
        observer = Schedule(bridge, order)
        pipe, lines = Pipe(APPLY, False), fixture.Lines()
        pipe.observer, pipe.ask, pipe.valid = observer, ask, start in ("cold", "list")
        client = bridge.Bridge(Path())
        client.file = pipe
        pool = fixture.Workers()
        asyncio.get_running_loop().set_default_executor(pool)
        observer.install()
        with (pipe.transport(), patch.object(server, "Bridge", lambda _: client),
              patch.object(server, "stdio_server", partial(stdio_server, lines, lines))):
            job = asyncio.create_task(server.run(Path(), on_demand=True))
            try:
                lines.send(1, "initialize", protocolVersion="2025-11-25", capabilities={},
                           clientInfo=dict(name="refresh-test", version="1"))
                await lines.receive(1)
                lines.send(None, "notifications/initialized")
                if start in ("refresh", "warm"):
                    lines.send(2, "tools/list")
                    assert len((await lines.receive(2))["tools"]) == 11
                    rename = dict(op="track.rename", track_ref="t_"+"a"*12+"_"+"b"*32, name="C")
                    lines.send(3, "tools/call", name="marine_changes_preview",
                               arguments=dict(project_ref=PROJECT, operations=[rename], full=True))
                    assert (await lines.receive(3))["plan_id"] == PLAN
                if start == "refresh":
                    lines.send(21, "tools/call", name="marine_changes_status", arguments=dict(idempotency_key="B"))
                    assert await asyncio.to_thread(observer.busy.wait, 4)
                    lines.send(22, "tools/list")
                    tools = (await lines.receive(22))["tools"]
                    assert len(tools) == 8 and all(x["name"] != "marine_changes_apply" for x in tools)
                    observer.log("busy-list", len(tools))
                    observer.unlock.set()
                    assert (await lines.receive(21))["error"] == "UNKNOWN_REQUEST"
                if start == "list":
                    lines.send(31, "tools/list")
                else:
                    if start == "warm" and order != "normal":
                        pipe.point = "prepare"
                    lines.call(31, APPLY)
                if start != "warm":
                    assert await asyncio.to_thread(observer.listed.wait, 4)
                elif order != "normal":
                    assert await asyncio.to_thread(pipe.arrived.wait, 4)
                if order in ("normal", "wrong"):
                    if order == "wrong":
                        lines.send(None, "notifications/cancelled", requestId=310)
                        lines.send(32, "ping")
                        assert await lines.receive(32) == {}
                    observer.resume.set()
                    assert (await lines.receive(31))["state"] == ("awaiting_confirmation" if ask else "applied")
                else:
                    lines.send(None, "notifications/cancelled", requestId=31)
                    await lines.receive(31, cancelled=True)
                    observer.log("cancel-received")
                    observer.next_turn.set()
                    observer.resume.set()
                    pipe.release.set()
                    if order in ("worker", "loop"):
                        assert observer.cancel == (True, True, False, 0), observer.events
                    else:
                        assert observer.cancel and observer.cancel[0]
                if start == "list":
                    lines.call(33, APPLY)
                    assert (await lines.receive(33))["state"] == "applied"
                await pool.drain(cancelled=bool(observer.cancel))
                lines.call(41, STATUS)
                result = await lines.receive(41)
                await pool.drain(cancelled=False)
                observed = pipe.processed.count(APPLY)
                print(json.dumps([start, order, "ASK" if ask else "AUTO", observer.events, observed,
                                  result["state"], observer.faults], separators=(",", ":")), flush=True)
                assert not observer.faults and not client.lock.locked() and all(h.closed for h in pipe.handles)
                assert pipe.entered == pipe.processed == pipe.acks
                expected = order in ("normal", "wrong") or start == "list" or (options.wt02 and order == "worker")
                assert observed == int(expected)
                if order == "worker":
                    events = observer.events
                    cancelled = events.index(("sdk-cancel", True, True, False, 0))
                    if options.wt02:
                        assert cancelled < events.index(("query", "apply")) < events.index(("write", "apply"))
                        assert events.index(("write", "apply")) < events.index(("cancel-received",))
                    else:
                        assert ("write", "apply") not in events
                if expected:
                    assert result["plan_id"] == PLAN and result["idempotency_key"] == "K"
                    assert result["state"] == ("awaiting_confirmation" if ask else "applied")
                else:
                    assert result["state"] == "not_found" and result["error"] == "UNKNOWN_REQUEST"
            finally:
                observer.close()
                pipe.release.set()
                lines.incoming.put_nowait(None)
                await job
            assert lines.outgoing.empty()

    for mode in ("cold", "refresh"):
        for policy in ("normal", "wrong", "waiting", "worker", "loop"):
            asyncio.run(asyncio.wait_for(run(mode, policy), 20))
    for mode, policy, ask in (("warm", "normal", False), ("warm", "waiting", False),
                              ("list", "waiting", False), ("refresh", "worker", True), ("cold", "normal", True)):
        asyncio.run(asyncio.wait_for(run(mode, policy, ask), 20))
