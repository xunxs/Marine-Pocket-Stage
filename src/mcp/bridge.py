"""One stdio process binds to exactly one enabled local REAPER session."""
import ctypes
from ctypes import wintypes
import json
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


class Bridge:
    def __init__(self, profile):
        self.file = profile / "Scripts/MarineMCP/session.txt"
        self.binding = None
        self.lock = threading.Lock()

    def query(self, command, project=None):
        if not self.lock.acquire(timeout=0.5):
            return {"error": "BRIDGE_BUSY"}
        try:
            info = self.file.read_text("ascii")
            if not re.fullmatch(r"[1-9]\d{0,9}( [0-9a-f]{32}){3} (event|timer)", info):
                return {"error": "INVALID_BINDING"}
            pid, addr, secret, session, _ = info.split()
            if self.binding and info != self.binding:
                return {"error": "BINDING_CHANGED"}
            if project is not None and project != "p_" + session:
                return {"error": "PROJECT_CHANGED"}
            self.binding = info
            raw = self._exchange(int(pid), addr, (secret + " " + command).encode("ascii"))
            if info != self.file.read_text("ascii"):
                return {"error": "BINDING_CHANGED"}
            result = json.loads(raw)
            if not isinstance(result, dict) or ("error" not in result and
                                                 result.get("project_ref") != "p_" + session):
                return {"error": "INVALID_RESPONSE"}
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
    def _exchange(pid, addr, message):
        if len(message) > MIDI_REQUEST:
            raise ValueError()
        pipe = r"\\.\pipe\MarineRead-" + addr
        end = time.monotonic() + .5
        while True:
            try:
                handle = win32file.CreateFile(
                    pipe, win32con.GENERIC_READ | win32con.GENERIC_WRITE, 0, None,
                    win32con.OPEN_EXISTING, 0x100000 | win32con.FILE_FLAG_OVERLAPPED, None)
                break
            except pywintypes.error as e:
                if e.winerror != 231 or time.monotonic() >= end:
                    raise
                win32pipe.WaitNamedPipe(pipe, 500)
        try:
            server = wintypes.DWORD()
            if not ctypes.windll.kernel32.GetNamedPipeServerProcessId(
                    wintypes.HANDLE(int(handle)), ctypes.byref(server)) or server.value != pid:
                raise OSError()
            win32pipe.SetNamedPipeHandleState(handle, win32pipe.PIPE_READMODE_MESSAGE, None, None)

            def transfer(fn, data):
                op = pywintypes.OVERLAPPED()
                op.hEvent = win32event.CreateEvent(None, True, False, None)
                status, buf = fn(handle, data, op)
                if status == 997 and win32event.WaitForSingleObject(op.hEvent, 3200) != 0:
                    win32file.CancelIo(handle)
                    try:
                        win32file.GetOverlappedResult(handle, op, True)
                    except pywintypes.error:
                        pass
                    raise TimeoutError()
                size = win32file.GetOverlappedResult(handle, op, True)
                if fn is win32file.ReadFile:
                    return bytes(buf[:size])
                if size != len(data):
                    raise OSError()

            transfer(win32file.WriteFile, message)
            reply = transfer(win32file.ReadFile, 512 * 1024)
            transfer(win32file.WriteFile, b".")
            return reply
        finally:
            handle.Close()
