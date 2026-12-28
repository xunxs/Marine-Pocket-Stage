"""One stdio process binds to exactly one enabled local REAPER session."""
import asyncio
import ctypes
from contextlib import closing, contextmanager, suppress
from contextvars import ContextVar
from ctypes import wintypes
import json
import math
import re
import threading
import time

import pywintypes
import win32con
import win32event
import win32file
import win32pipe


MAX_REQUEST = 16384
MIDI_REQUEST = 256 * 1024
MAX_REPLY = 512 * 1024


# asyncio.to_thread copies the originating request context, even if the worker
# starts later. Never key cancellation by plan, binding or worker thread.
_request = ContextVar("bridge_request", default=None)


@contextmanager
def request_scope():
    owner = asyncio.current_task()
    finished = threading.Event()
    token = _request.set((owner, finished))
    try:
        yield
    finally:
        # The SDK's cancel scope may clear the task's cancellation on exit.
        finished.set()
        _request.reset(token)


def _check_cancelled():
    request = _request.get()
    if request is not None:
        owner, finished = request
        # Task.cancel() precedes delivery of CancelledError to the coroutine.
        if owner.cancelling() or finished.is_set():
            raise asyncio.CancelledError


class Bridge:
    def __init__(self, profile):
        self.file = profile / "Scripts/MarineMCP/session.txt"
        self.binding = None
        self.lock = threading.Lock()

    def query(self, command, project=None, *, deadline=None):
        # Optional status probes yield to ordinary requests. Never queue a
        # worker behind a busy bridge, or keep the lock across a back-off.
        _check_cancelled()
        if deadline is not None and time.perf_counter() >= deadline:
            return {"error": "HOST_BUSY"}
        if not self.lock.acquire(timeout=0 if deadline is not None else 0.5):
            return {"error": "BRIDGE_BUSY"}
        try:
            _check_cancelled()
            info = self.file.read_text("ascii")
            _check_cancelled()
            if not re.fullmatch(r"[1-9]\d{0,9}( [0-9a-f]{32}){3} (event|timer)", info):
                return {"error": "INVALID_BINDING"}
            pid, addr, secret, session, _ = info.split()
            if self.binding and info != self.binding:
                return {"error": "BINDING_CHANGED"}
            if project is not None and project != "p_" + session:
                return {"error": "PROJECT_CHANGED"}
            self.binding = info
            message = (secret + " " + command).encode("ascii")
            raw = (self._exchange(int(pid), addr, message) if deadline is None else
                   self._exchange(int(pid), addr, message, deadline))
            if info != self.file.read_text("ascii"):
                return {"error": "BINDING_CHANGED"}
            binary = raw.startswith(b"MPCM1 ")
            if binary:
                header, sep, pcm = raw.partition(b"\n")
                if not command.startswith(("clipbin ", "cliponce ")) or not sep or len(header) > 2048:
                    return {"error": "INVALID_RESPONSE"}
                result = json.loads(header[6:])
            else:
                result = json.loads(raw)
            if not isinstance(result, dict) or ("error" not in result and
                                                 result.get("project_ref") != "p_" + session):
                return {"error": "INVALID_RESPONSE"}
            if binary:
                if "error" in result or not pcm or len(pcm) > 384000 or len(pcm) % 4:
                    return {"error": "INVALID_RESPONSE"}
                result["pcm16"] = pcm
            return result
        except FileNotFoundError:
            return {"error": "NOT_BOUND"}
        except TimeoutError:
            return {"error": "HOST_BUSY"}
        except (OSError, pywintypes.error, ValueError):
            return {"error": "HOST_UNAVAILABLE"}
        finally:
            self.lock.release()

    @staticmethod
    def _exchange(pid, addr, message, deadline=None):
        if len(message) > MIDI_REQUEST:
            raise ValueError()

        def budget(normal_ms):
            if deadline is None:
                return normal_ms
            left = math.ceil((deadline - time.perf_counter()) * 1000)
            if left <= 0:  # WaitNamedPipe treats zero as the default timeout.
                raise TimeoutError()
            return min(normal_ms, left)

        pipe = r"\\.\pipe\MarineRead-" + addr
        end = time.monotonic() + .5
        while True:
            budget(500)
            _check_cancelled()
            try:
                handle = win32file.CreateFile(
                    pipe, win32con.GENERIC_READ | win32con.GENERIC_WRITE, 0, None,
                    win32con.OPEN_EXISTING, 0x100000 | win32con.FILE_FLAG_OVERLAPPED, None)
                break
            except pywintypes.error as e:
                if e.winerror != 231 or time.monotonic() >= end:
                    raise
                win32pipe.WaitNamedPipe(pipe, budget(500))
        try:
            server = wintypes.DWORD()
            if not ctypes.windll.kernel32.GetNamedPipeServerProcessId(
                    wintypes.HANDLE(int(handle)), ctypes.byref(server)) or server.value != pid:
                raise OSError()
            win32pipe.SetNamedPipeHandleState(handle, win32pipe.PIPE_READMODE_MESSAGE, None, None)

            # These three operations never overlap. Drain any cancelled I/O
            # before the event is reused or released, including on wait errors.
            def transfer(fn, data, *, command=False, cancellable=False):
                budget(3200)
                win32event.ResetEvent(event)
                op = pywintypes.OVERLAPPED()
                op.hEvent = event
                # Once a write-capable command starts, finish the exchange
                # (including the ACK) under its normal limits.
                if command:
                    budget(3200)
                    _check_cancelled()
                status, buf = fn(handle, data, op)
                if status == 997:  # ERROR_IO_PENDING
                    try:
                        left = budget(3200)
                        end = time.monotonic() + left / 1000
                        while True:
                            wait = min(left, 20) if cancellable else left
                            status = win32event.WaitForSingleObject(event, wait)
                            if status == win32event.WAIT_OBJECT_0:
                                break
                            if not cancellable or status != win32event.WAIT_TIMEOUT:
                                raise TimeoutError()
                            _check_cancelled()
                            left = math.ceil((end - time.monotonic()) * 1000)
                            if left <= 0:
                                raise TimeoutError()
                    except BaseException:
                        with suppress(pywintypes.error):
                            win32file.CancelIo(handle)
                        with suppress(pywintypes.error):  # may report ERROR_OPERATION_ABORTED
                            win32file.GetOverlappedResult(handle, op, True)
                        raise
                size = win32file.GetOverlappedResult(handle, op, True)
                if fn is win32file.ReadFile:
                    return bytes(buf[:size])
                if size != len(data):
                    raise OSError()

            with closing(win32event.CreateEvent(None, True, False, None)) as event:
                transfer(win32file.WriteFile, message, command=True)
                # Only measure can abandon an in-flight read. Closing its
                # pipe tells the host to stop before the next stem.
                measure = _request.get() is not None and message.partition(b" ")[2].startswith(b"measure ")
                reply = transfer(win32file.ReadFile, MAX_REPLY, cancellable=measure)
                transfer(win32file.WriteFile, b".")
                return reply
        finally:
            handle.Close()
