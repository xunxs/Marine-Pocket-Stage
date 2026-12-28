"""Exercise the real Win32 transport against a disposable local echo pipe."""
from concurrent.futures import ThreadPoolExecutor
import asyncio
from contextlib import closing
import os
from pathlib import Path
import sys
import threading
from unittest.mock import patch
import uuid

import pywintypes
import win32event
import win32file
import win32pipe

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
from bridge import Bridge, request_scope


async def cancel_measure():
    """A cancelled read disconnects while the server is still preparing its reply."""
    address = uuid.uuid4().hex
    server = win32pipe.CreateNamedPipe(
        r"\\.\pipe\MarineRead-" + address, win32pipe.PIPE_ACCESS_DUPLEX,
        win32pipe.PIPE_TYPE_MESSAGE | win32pipe.PIPE_READMODE_MESSAGE | win32pipe.PIPE_WAIT,
        1, 8192, 8192, 500, None)
    received = threading.Event()
    message = b"test measure t1,t2 pre_fx 0 20"

    def serve():
        try:
            win32pipe.ConnectNamedPipe(server, None)
        except pywintypes.error as exc:
            if exc.winerror != 535:
                raise
        assert win32file.ReadFile(server, 128)[1] == message
        received.set()
        try:
            win32file.ReadFile(server, 1)
        except pywintypes.error as exc:
            assert exc.winerror in (109, 232, 233), exc
        else:
            raise AssertionError("unexpected ACK before reply")

    with closing(server), ThreadPoolExecutor(1) as pool:
        worker = pool.submit(serve)
        with request_scope():
            query = asyncio.create_task(asyncio.to_thread(Bridge._exchange, os.getpid(), address, message))
            assert await asyncio.to_thread(received.wait, 3)
        # Leaving request_scope simulates cancellation after command handoff.
        try:
            await asyncio.wait_for(asyncio.shield(query), 2)
        except asyncio.CancelledError:
            assert query.cancelled()
        else:
            raise AssertionError("cancelled measurement returned a reply")
        worker.result(timeout=2)
    print("PASS cancelled measurement releases pipe without waiting for the batch")


def check(count, outcome):
    address = uuid.uuid4().hex
    server = win32pipe.CreateNamedPipe(
        r"\\.\pipe\MarineRead-" + address, win32pipe.PIPE_ACCESS_DUPLEX,
        win32pipe.PIPE_TYPE_MESSAGE | win32pipe.PIPE_READMODE_MESSAGE | win32pipe.PIPE_WAIT,
        1, 8192, 8192, 500, None)
    done = threading.Event()
    # If an assertion fails, do not leave the server waiting for a new client.
    next_call = threading.Barrier(2, timeout=5)

    def serve():
        for _ in range(count):
            try:
                win32pipe.ConnectNamedPipe(server, None)
            except pywintypes.error as error:
                if error.winerror != 535:  # already connected
                    raise
            assert win32file.ReadFile(server, 32)[1] == b"hello"
            if outcome == "ok":
                win32file.WriteFile(server, b"reply")
                assert win32file.ReadFile(server, 32)[1] == b"."
            elif outcome == "timeout":
                assert done.wait(8)
            win32pipe.DisconnectNamedPipe(server)
            next_call.wait()

    # Retain the original wrappers so reference counting cannot mask a missed close.
    handles = []

    def capture(create):
        def open_handle(*args):
            handle = create(*args)
            handles.append(handle)
            return handle
        return open_handle

    with (closing(server), ThreadPoolExecutor(1) as pool,
          patch.object(win32event, "CreateEvent", capture(win32event.CreateEvent)),
          patch.object(win32file, "CreateFile", capture(win32file.CreateFile))):
        worker = pool.submit(serve)
        for _ in range(count):
            try:
                result = Bridge._exchange(os.getpid(), address, b"hello")
                assert outcome == "ok" and result == b"reply"
            except TimeoutError:
                assert outcome == "timeout"
            except pywintypes.error as exc:
                assert outcome == "disconnect" and exc.winerror in (109, 232, 233), exc
            finally:
                done.set()
            assert len(handles) == 2 and all(int(handle) == 0 for handle in handles)
            handles.clear()
            next_call.wait()
        worker.result(timeout=5)
    print(outcome, count, "pipe and event explicitly closed")


if __name__ == "__main__":
    asyncio.run(cancel_measure())
    check(1020, "ok")
    check(500, "disconnect")
    check(1, "timeout")
