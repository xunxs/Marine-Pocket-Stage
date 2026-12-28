"""Isolated Windows B1 parity matrix and unmodified reviewed-write regression."""
import argparse
import asyncio
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
from unittest.mock import patch

import win32con
import win32gui
import win32process

import check_mcp
import check_mcp_writes as writes
from check_b1_send import CASES, expected, panel_code

ROOT = check_mcp.ROOT


def binding(profile, proc, readonly):
    assert proc.poll() is None
    bridge = check_mcp.Bridge(profile)
    assert int(bridge.file.read_text("ascii").split()[0]) == proc.pid
    state = bridge.query("project")
    assert state["name"] == "lab.rpp" and state["saved"] and state["read_only"] is readonly
    assert not state.get("auto_approve")
    print("PID", proc.pid, "profile", profile.parent.name, "cfg+lab.rpp+binding OK",
          "read" if readonly else "review", state["reaper_version"])
    return state["project_ref"]


@contextmanager
def isolated(exe, dll, matrix):
    def startup(source, dest):
        assert source == ROOT / "tests/mcp_fixture.lua"
        profile = dest.parents[1]
        assert profile.parents[1] == ROOT / "build" and profile.parent.name.startswith("MCP-qa-")
        if matrix:
            ini = profile / "reaper.ini"
            ini.write_text(ini.read_text("utf8").replace("[reaper]",
                           "[reaper]\ndefsendvol=0.7\ndefsendflag=259"), "utf8")
            tracks = "".join(f'  <TRACK\n    NAME "{name}"\n  >\n'
                             for name in ("Source", "Target", "Manual", "Silent"))
            (profile.parent / "lab.rpp").write_text(
                '<REAPER_PROJECT 0.1 "7.86/x64" 0\n  MASTERMUTESOLO 1\n'+tracks+'>\n', "utf8")
            (dest.parent / "b1_panel.lua").write_text(panel_code(), "utf8")
            source = ROOT / "tests/b1_qa.lua"
        shutil.copyfile(source, dest)

    # Select an independent startup only for B1. Keep host()'s launch, QA and exit fencing.
    with patch.object(check_mcp, "shutil", SimpleNamespace(copyfile=startup)), \
            check_mcp.host(exe, dll, None, size=24) as values:
        profile, qa, proc = values
        assert proc.args == [exe, "-newinst", "-nosplash", "-cfgfile", profile/"reaper.ini",
                             profile.parent/"lab.rpp"]
        qa("bind")
        binding(profile, proc, True)
        qa("bind")  # turn read-only session off before REVIEW
        yield values


def tracks(qa, proc):
    x, y, z = map(int, qa("deck").split())
    found = []

    def find(hwnd, _):
        if (win32process.GetWindowThreadProcessId(hwnd)[1] == proc.pid and
                win32gui.GetWindowText(hwnd).startswith("B1 TRACKS")):
            found.append(hwnd)

    win32gui.EnumWindows(find, None)
    hwnd, = found
    print("TRACKS", x, y, z, win32gui.GetClientRect(hwnd))

    def step(msg, at, cap):
        command = ("press" if cap else "source") if at == y else ("hover" if cap else "target")
        for _ in range(10):
            assert proc.poll() is None and win32process.GetWindowThreadProcessId(hwnd)[1] == proc.pid
            win32gui.SendMessage(hwnd, msg, cap, x | at << 16)
            event = qa(command)
            if event != "no press":
                break
            # No frame was dispatched, no cargo and no write. Never replay a release.
            assert command == "press" and proc.poll() is None
            print("Press not latched before first frame")
        frame = event.split("|")
        print("UI", frame)
        assert list(map(float, frame[:3])) == [x, at, cap], frame
        return frame

    def drag(change=None):
        step(win32con.WM_MOUSEMOVE, y, 0)
        assert step(win32con.WM_LBUTTONDOWN, y, 1)[3:5] == ["SEND", "src"]
        hover = step(win32con.WM_MOUSEMOVE, z, 1)
        assert hover[3:6] == ["SEND", "src", "dst"], hover
        assert qa("facts").split("|")[8:12] == ["0"]*4
        changed = change() if change else None
        release = step(win32con.WM_LBUTTONUP, z, 0)
        assert release[3] == "-"
        return (release[6], changed) if change else release[6]

    return drag


async def exercise(profile, qa, proc):
    qa("review")
    ref = binding(profile, proc, False)
    drag = tracks(qa, proc)
    native = qa("native").split("|")
    print("native", native[16:23])
    assert list(map(float, native[16:23])) == [0, 0, .7, 0, 3, 31, 0]
    print("facts: src dst localS localD global effS effD recBit out in reverse reverseIn nS nD "
          "peer sender srcChan dstChan gain pan mode midi mute neighbor1 neighbor2 undo revision")
    failures = []
    async with writes.reviewed_client(profile) as call:
        project = await call("project_get")
        assert project["confirmation_required"] and project["project_ref"] == ref
        rows = (await call("tracks_list", project_ref=ref, fields=["track_ref"]))["tracks"]
        a, b = (i["track_ref"] for i in rows[:2])
        for track, guid in zip((a, b), native[:2]):
            assert track.endswith(guid.strip("{}").replace("-", ""))
        op = dict(op="routing.add_send", source_ref=a, destination_ref=b,
                  source_channels=[1, 2], destination_channels=[1, 2])

        def facts():
            return qa("facts").split("|")

        for name, src, dst, override, rec, allowed in CASES:
            for path in ("drag", "plan", "mcp"):
                qa(f"set {src} {dst} {override}")
                if rec:
                    qa("record")
                before = facts()
                eff = [override]*2 if override >= 0 else [src, dst]
                assert before[:2] == native[:2] and before[-2].startswith("B1 manual ")
                assert list(map(float, before[2:14])) == [src, dst, override, *eff, 4*rec, 0, 0, 0, 0, 2, 2], before
                preview = "-"
                if path == "drag":
                    result = drag()
                elif path == "plan":
                    preview = qa("plan")
                    assert facts() == before
                    result = qa("confirm")
                    assert result == preview
                else:
                    error = None if allowed else ("RECORDING" if rec else "AUTOMATION_WRITE")
                    data = await call("changes_preview", error, project_ref=ref, operations=[op])
                    assert not data["writes_performed"] and facts() == before
                    preview = result = data.get("error") or data["state"]
                    if allowed:
                        req = await call("changes_apply", plan_id=data["plan_id"], idempotency_key=name)
                        assert req["state"] == "awaiting_confirmation" and facts() == before
                        writes.decide(proc)
                        done = await call("changes_status", idempotency_key=name)
                        assert done["writes_performed"] == 1
                        result = done["state"]
                    assert not writes.review(proc.pid)
                after = facts()
                print(name, path, "pre", preview, "result", result, "oldTop", before[-2], "|".join(after))
                count = int(after[8])
                if count:
                    assert after[:8] == before[:8] and after[8:12] == ["1", "1", "0", "0"]
                    assert after[12:14] == before[12:14] and after[14:16] == before[1::-1]
                    assert list(map(float, after[16:18])) == [0, 0] and after[23:25] == before[23:25]
                    if path == "drag":
                        assert after[16:23] == native[16:23]
                    assert after[-2].startswith("MARINE ")
                    qa("undo")
                    restored = facts()
                    assert restored[:-1] == before[:-1], restored
                    print("one undo restored routes+neighbors+manual", restored[-2])
                else:
                    assert after == before
                if count != int(allowed) or result != expected(path, rec, allowed):
                    failures.append((name, path, count, result))
                if rec:
                    qa("stop")
        for phase in ("submit", "approved"):
            qa("set 0 0 -1")
            before = facts()
            p = await call("changes_preview", project_ref=ref, operations=[op])
            assert p["state"] == "previewed" and facts() == before
            request = dict(plan_id=p["plan_id"], idempotency_key=phase)
            if phase == "approved":
                status = await call("changes_apply", **request)
                assert status["state"] == "awaiting_confirmation" and facts() == before
            qa("set 0 4 -1")
            changed = facts()
            assert float(changed[6]) == 4 and changed[8] == "0"
            if phase == "approved":
                writes.decide(proc)
                data = await call("changes_status", "AUTOMATION_WRITE", idempotency_key=phase)
            else:
                data = await call("changes_apply", "AUTOMATION_WRITE", **request)
            assert not writes.review(proc.pid) and facts() == changed
            print("MCP changed before", phase, data["error"], "|".join(changed))

        for cmd, notice in (("set 0 4 -1", "AUTOMATION WRITE"), ("record", "RECORDING")):
            qa("set 0 0 -1")

            def intervene():
                qa(cmd)
                return facts()
            result, changed = drag(intervene)
            after = facts()
            print("during drag", cmd, "result", result, "|".join(after))
            if result != notice or after != changed:
                failures.append((cmd, result))
            if cmd == "record":
                assert changed[7] == "4"
                qa("stop")
            elif after[8] == "1":
                qa("undo")
    qa("exit")
    assert proc.wait(timeout=8) == 0
    assert not failures, failures
    print("OK 12x3")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--reaper", type=Path, required=True)
    args.add_argument("--suite", choices=("matrix", "writes"), required=True)
    options = args.parse_args()
    lock = Path(os.environ["B1_LOCK"])
    assert lock.name == "REAPER.lock" and lock.read_text("utf8") == os.environ["B1_OWNER"]
    assert os.environ["B1_OWNER"].startswith("B1 pid=")
    matrix = options.suite == "matrix"
    with isolated(options.reaper, ROOT/"build/reaper_marine_read.dll", matrix) as values:
        asyncio.run((exercise if matrix else writes.exercise)(*values))
