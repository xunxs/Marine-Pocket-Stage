"""离线重放 SDK 取消。--root 指向对照树，--baseline 核对修前的迟到交接。"""
import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from importlib.metadata import version
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
from unittest.mock import patch

from mcp.server.stdio import stdio_server


PLAN = "plan_" + "1"*32
PROJECT = "p_" + "2"*32
APPLY, STOP = f"apply {PLAN} K", f"stop {PLAN} K"
SELECT, PROPOSE = f"select {PLAN} K 0", f"propose {PLAN} K 1 3fe0000000000000"
STATUS = "status K"
OTHER = "apply plan_" + "3"*32 + " Q"
ARGS = {APPLY: {}, STOP: dict(stop=True), SELECT: dict(select_round=0),
        PROPOSE: dict(proposal=dict(round=1, values=[.5]))}


class Lines:
    """只替代 stdin/stdout，编解码、分派和请求号归属均由 SDK 处理。"""
    def __init__(self):
        self.incoming = asyncio.Queue()
        self.outgoing = asyncio.Queue()

    def __aiter__(self):
        return self

    async def __anext__(self):
        line = await self.incoming.get()
        if line is None:
            raise StopAsyncIteration
        return line

    async def write(self, line):
        self.outgoing.put_nowait(json.loads(line))

    async def flush(self):
        pass

    def send(self, number, method, **params):
        msg = dict(jsonrpc="2.0", method=method, params=params)
        if number is not None:
            msg["id"] = number
        self.incoming.put_nowait(json.dumps(msg) + "\n")

    def call(self, number, command, **extra):
        if command == STATUS:
            tool, args = "marine_changes_status", dict(idempotency_key="K", **extra)
        else:
            _, plan, key, *_ = command.split()
            tool = "marine_changes_apply"
            args = dict(plan_id=plan, idempotency_key=key, **ARGS.get(command, {}))
        self.send(number, "tools/call", name=tool, arguments=dict(args, full=True))

    async def receive(self, number, cancelled=False):
        msg = await self.outgoing.get()
        assert msg["id"] == number, msg
        if cancelled:
            assert msg["error"] == dict(code=0, message="Request cancelled"), msg
            return
        result = msg["result"]
        if "structuredContent" in result:
            data = result["structuredContent"]
            assert result["isError"] == ("error" in data)
            assert data == json.loads(result["content"][0]["text"])
            return data
        return result


class Workers(ThreadPoolExecutor):
    # SDK 响应取消时后台线程可能尚未结束。先等这些工作全部退出再查原键。
    def __init__(self):
        super().__init__()
        self.jobs = []

    def submit(self, *args, **kwargs):
        job = super().submit(*args, **kwargs)
        self.jobs.append(job)
        return job

    async def drain(self, cancelled):
        jobs, self.jobs = self.jobs, []
        results = await asyncio.gather(*(asyncio.wrap_future(job) for job in jobs), return_exceptions=True)
        assert all(job.done() for job in jobs)
        for result in results:
            if cancelled and isinstance(result, asyncio.CancelledError):
                continue
            if isinstance(result, BaseException):
                raise result


class Handle(int):
    closed = False

    def close(self):
        assert not self.closed
        self.closed = True

    Close = close


class Pipe:
    PIPE_READMODE_MESSAGE = 2
    point = None

    def __init__(self, command, follow):
        self.arrived = threading.Event()
        self.release = threading.Event()
        self.contended = threading.Event()
        self.handles, self.entered, self.processed, self.acks = [], [], [], []
        self.follow = follow
        self.state = {STATUS: "running", APPLY: "not_found"}.get(command, "authorized")

    def read_text(self, encoding):
        return "17 " + "a"*32 + " " + "b"*32 + " " + PROJECT[2:] + " event"

    def block(self, point):
        if self.point == point and (not self.follow or self.acks):
            self.point = None
            self.arrived.set()
            assert self.release.wait(10)

    def CreateFile(self, *args):
        if self.point == "pipe":
            raise bridge.pywintypes.error(231, "CreateFile", "busy")
        return self.CreateEvent()

    def WaitNamedPipe(self, path, timeout):
        assert timeout > 0
        self.block("pipe")

    def GetNamedPipeServerProcessId(self, handle, pid):
        pid.value = 17
        return True

    def SetNamedPipeHandleState(self, *args):
        pass

    def CreateEvent(self, *args):
        handle = Handle(1 + len(self.handles))
        self.handles.append(handle)
        return handle

    def ResetEvent(self, event):
        self.block("prepare")

    def WriteFile(self, handle, data, operation):
        operation.size = len(data)
        if data == b".":
            self.block("ack")
            self.acks.append(self.processed[-1])
            return 0, None
        secret, command = data.decode("ascii").split(" ", 1)
        assert secret == "b"*32
        self.entered.append(command)
        self.block("write")
        self.processed.append(command)
        self.reply = json.dumps(self.handle(command)).encode()
        return 0, None

    def ReadFile(self, handle, size, operation):
        self.block("read")
        operation.size = len(self.reply)
        return 0, self.reply

    def handle(self, command):
        if command == "project":
            return dict(project_ref=PROJECT, read_only=False)
        if command == OTHER:
            return dict(project_ref=PROJECT, plan_id=OTHER.split()[1], idempotency_key="Q", state="applied")
        if command == PROPOSE and self.follow:
            return dict(state="rejected", error="SCOPE_EXCEEDED", writes_performed=0)
        if command != STATUS:
            self.state = {APPLY: "running" if self.follow else "applied", STOP: "cancelled",
                          SELECT: "compared", PROPOSE: "candidate"}[command]
        if self.state == "not_found":
            return dict(state=self.state, error="UNKNOWN_REQUEST")
        return dict(project_ref=PROJECT, plan_id=PLAN, idempotency_key="K", state=self.state)

    def transport(self):
        file = SimpleNamespace(FILE_FLAG_OVERLAPPED=0, CreateFile=self.CreateFile,
                               WriteFile=self.WriteFile, ReadFile=self.ReadFile,
                               GetOverlappedResult=lambda handle, op, wait: op.size)
        ctypes = SimpleNamespace(windll=SimpleNamespace(kernel32=self), byref=lambda value: value)
        types = SimpleNamespace(error=bridge.pywintypes.error, OVERLAPPED=SimpleNamespace)
        return patch.multiple(bridge, win32file=file, win32pipe=self, win32event=self,
                              ctypes=ctypes, pywintypes=types)


async def scenario(label, point, command=APPLY, *, follow=False, wrong=False):
    pool = Workers()
    asyncio.get_running_loop().set_default_executor(pool)
    lines, pipe = Lines(), Pipe(command, follow)
    client = bridge.Bridge(Path())
    client.file = pipe
    lock = client.lock

    def acquire(*args, **kwargs):
        if lock.locked():
            pipe.contended.set()
        return lock.acquire(*args, **kwargs)

    client.lock = SimpleNamespace(acquire=acquire, release=lock.release)
    with (pipe.transport(), patch.object(server, "Bridge", lambda profile: client),
          patch.object(server, "stdio_server", partial(stdio_server, lines, lines))):
        task = asyncio.create_task(server.run(Path(), on_demand=True))
        try:
            lines.send(1, "initialize", protocolVersion="2025-11-25", capabilities={},
                       clientInfo=dict(name="cancel-test", version="1"))
            assert (await lines.receive(1))["serverInfo"]["name"] == "marine"
            lines.send(None, "notifications/initialized")
            lines.send(2, "tools/list")
            tools = {t["name"] for t in (await lines.receive(2))["tools"]}
            assert {"marine_changes_apply", "marine_changes_status"} <= tools
            assert pipe.entered == pipe.processed == pipe.acks == ["project"]
            pipe.entered.clear()
            pipe.processed.clear()
            pipe.acks.clear()

            holder = {"lock": OTHER, "same": APPLY}.get(point)
            pipe.point = "prepare" if holder else point
            if holder:
                lines.call(3, holder)
                assert await asyncio.to_thread(pipe.arrived.wait, 5)
            lines.call(4, command, **({"wait_ms": 10000} if command == STATUS else {}))
            if point:
                barrier = pipe.contended if holder else pipe.arrived
                assert await asyncio.to_thread(barrier.wait, 5), label
                lines.send(None, "notifications/cancelled", requestId=404 if wrong else 4)
                if wrong:
                    lines.send(5, "ping")
                    assert await lines.receive(5) == {}
                else:
                    await lines.receive(4, cancelled=True)
                assert pipe.entered == ([command] if follow or point in ("write", "read", "ack") else [])
                assert pipe.processed == ([command] if follow or point in ("read", "ack") else [])
                assert pipe.acks == ([command] if follow else [])
                pipe.release.set()
            if holder:
                result = await lines.receive(3)
                assert (result["state"], result["plan_id"], result["idempotency_key"]) == (
                    "applied", *holder.split()[1:])
            if not point or wrong:
                assert (await lines.receive(4))["state"] == "applied"
            await pool.drain(cancelled=bool(point) and not wrong)
            expected = [holder] if holder else []
            if baseline or follow or wrong or point in (None, "write", "read", "ack"):
                expected.append(command)
            if follow and baseline:
                expected.extend([STATUS] * (3 if command == APPLY else 1))
            assert pipe.entered == pipe.processed == pipe.acks == expected, (label, pipe.entered, pipe.processed, pipe.acks)
            state = pipe.state
            lines.call(6, STATUS)
            receipt = await lines.receive(6)
            assert receipt["state"] == state, receipt
            if state == "not_found":
                assert receipt["error"] == "UNKNOWN_REQUEST"
            else:
                assert (receipt["plan_id"], receipt["idempotency_key"], receipt["project_ref"]) == (PLAN, "K", PROJECT)
            await pool.drain(cancelled=False)
            assert pipe.entered == pipe.processed == pipe.acks == expected + [STATUS]
            assert not lock.locked() and all(h.closed for h in pipe.handles)
            print(label, "原键回查前交接", [cmd.split()[0] for cmd in pipe.acks[:-1]], "原键", state)
        finally:
            pipe.release.set()
            lines.incoming.put_nowait(None)
            await task
        assert lines.outgoing.empty()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--baseline", action="store_true")
    options = parser.parse_args()
    baseline = options.baseline
    sys.path.insert(0, str(options.root.resolve(strict=True) / "src/mcp"))
    import bridge
    import server

    print("MCP", version("mcp"), "修前复现" if baseline else "取消回归")

    def check(*args, **kwargs):
        asyncio.run(asyncio.wait_for(scenario(*args, **kwargs), 15))

    check("正常", None)
    check("错号取消", "prepare", wrong=True)
    check("异键持锁", "lock")
    check("同键持锁，取消第二次", "same")
    check("等管道", "pipe")
    check("写前准备", "prepare")
    check("已进写接口", "write")
    check("等回执", "read")
    check("确认回执", "ack")
    check("停止", "prepare", STOP)
    check("选择", "prepare", SELECT)
    check("提案", "prepare", PROPOSE)
    check("短等", "prepare", STATUS)
    check("执行后查状态", "prepare", follow=True)
    check("提案拒绝后查状态", "prepare", PROPOSE, follow=True)
