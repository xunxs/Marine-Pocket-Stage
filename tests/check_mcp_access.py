"""Open-project approval, exercised only in a disposable REAPER instance."""
import argparse
import asyncio
from pathlib import Path

import win32con
import win32gui
import win32process
from check_mcp import Bridge, check_popup, compile_host, host
from check_mcp_writes import reviewed_client, review, decide


def popup(proc):
    assert proc.poll() is None
    found = []

    def find(hwnd, _):
        if (win32process.GetWindowThreadProcessId(hwnd)[1] == proc.pid
                and win32gui.GetClassName(hwnd) == "MarineMCPReadOnlyDispatcher"
                and win32gui.IsWindowVisible(hwnd)):
            found.append(hwnd)

    win32gui.EnumWindows(find, None)
    assert len(found) <= 1
    return found[0] if found else None


def press(proc, control):
    hwnd = popup(proc)
    button = win32gui.GetDlgItem(hwnd, control)
    assert button and win32gui.IsWindowVisible(button) and win32gui.IsWindowEnabled(button)
    win32gui.SendMessageTimeout(button, win32con.BM_CLICK, 0, 0, win32con.SMTO_ABORTIFHUNG, 4000)


async def exercise(profile, qa, proc):
    assert profile.parent.name.startswith("MCP-qa-")
    has_deck = (profile / "Scripts/MarineVSTAGE").is_dir()
    if has_deck:
        qa("deck")
        await asyncio.sleep(1.5)
        assert qa("deckstate") == "running=1 hidden=0"
    qa("bind")
    assert Bridge(profile).query("project")["read_only"]
    qa("status")
    check_popup(popup(proc), {2, 6, 10, 11, 13})
    qa("auto")
    assert qa("autoState") == "0" and Bridge(profile).query("project")["read_only"]
    press(proc, 2)
    qa("bind")
    qa("review")
    async with reviewed_client(profile) as call:
        info = await call("project_get")
        ref = info["project_ref"]
        assert not info["auto_approve"] and info["confirmation_required"]
        rows = (await call("tracks_list", project_ref=ref, fields=["track_ref"]))["tracks"]
        rename = dict(op="track.rename", track_ref=rows[4]["track_ref"], name="Strings")
        gain = dict(op="track.set_gain", track_ref=rows[1]["track_ref"], delta_db_range=[-3, 2])
        scope = dict(max_rounds=2, duration_seconds=60, delivery="compare_only")

        async def plan(ops=None, **kwargs):
            return await call("changes_preview", project_ref=ref, operations=ops or [rename], **kwargs)

        def request(p, key):
            return dict(plan_id=p["plan_id"], idempotency_key=key)

        before = qa("facts")
        first = request(await plan(), "once")
        await call("changes_apply", "invalid", **first, auto_approve=True)
        assert (await call("changes_apply", **first))["state"] == "awaiting_confirmation"
        check_popup(review(proc.pid), {2, 3, 6, 11, 12, 13})
        press(proc, 2)
        assert qa("facts") == before and not (await call("project_get"))["auto_approve"]
        qa("auto")
        assert qa("autoState") == "1"
        if has_deck:
            qa("deck")
            await asyncio.sleep(.4)
            assert qa("deckstate") == "running=1 hidden=1"
            assert qa("autoState") == "1"
        info = await call("project_get")
        assert info["auto_approve"] and not info["confirmation_required"]
        assert qa("facts") == before
        p = await plan()
        assert p["confirmation"] == "automatic"
        auto = request(p, "auto")
        done = await call("changes_apply", **auto)
        assert done["state"] == "applied" and done["writes_performed"] == 1
        assert not popup(proc) and qa("facts") == before.replace("Orchestra", "Strings")
        assert await call("changes_apply", **auto) == done and not popup(proc)
        qa("undoBatch")
        assert qa("facts") == before
        changed = request(await plan(), "changed")
        qa("rename")
        rejected = await call("changes_apply", "PLAN_CHANGED", **changed)
        assert rejected["writes_performed"] == 0 and not popup(proc)
        qa("restore")
        print("No model flag, offer/reject, one local grant, immediate apply, retry, undo, stale target OK")

        async with reviewed_client(profile) as other:
            assert (await other("project_get"))["auto_approve"]
            p = await other("changes_preview", project_ref=ref, operations=[rename])
            assert p["confirmation"] == "automatic"
            other_req = request(p, "peer")
            assert (await other("changes_apply", **other_req))["state"] == "applied"
            assert not popup(proc)
            qa("undoBatch")
            assert qa("facts") == before
        qa("auto")
        assert not (await call("project_get"))["auto_approve"]
        assert qa("autoState") == "0"
        qa("auto")
        assert (await call("project_get"))["auto_approve"]
        print("Project permission shared, explicit revoke and re-enable OK")

        task = request(await plan([gain], scope=scope), "auto_scope")
        assert (await call("changes_apply", **task))["state"] == "authorized"
        assert not popup(proc)
        async with reviewed_client(profile) as peer:
            await peer("changes_apply", "WRONG_CLIENT", **task, proposal=dict(round=1, values=[-1]))
        await call("changes_apply", "SCOPE_EXCEEDED", **task, proposal=dict(round=1, values=[8]))
        trial = await call("changes_apply", **task, proposal=dict(round=1, values=[-1]))
        assert trial["state"] == "candidate" and not popup(proc)
        assert (await call("changes_apply", **task, select_round=1))["state"] == "compared"
        other_task = request(await plan([gain], scope=scope), "abort_auto")
        assert (await call("changes_apply", **other_task))["state"] == "authorized"
        qa("status")
        press(proc, 2)
        await call("changes_status", "USER_STOPPED", idempotency_key="abort_auto")
        assert (await call("project_get"))["auto_approve"]
        revoke = request(await plan([gain], scope=scope), "revoke")
        assert (await call("changes_apply", **revoke))["state"] == "authorized"
        qa("auto")
        await call("changes_status", "AUTHORIZATION_REVOKED", idempotency_key="revoke")
        assert not (await call("project_get"))["auto_approve"]
        qa("auto")
        qa("save")
        assert (await call("project_get"))["auto_approve"]
    # No other client is running. A fresh stdio process can start its own plan.
    async with reviewed_client(profile) as other:
        assert (await other("project_get"))["auto_approve"]
        p = await other("changes_preview", project_ref=ref, operations=[rename])
        assert (await other("changes_apply", **request(p, "reconnect")))["state"] == "applied"
        assert not popup(proc)
        qa("undoBatch")
        qa("save")
        assert (await other("project_get"))["auto_approve"]
        qa("load")  # same path, same REAPER tab, fresh project incarnation
        await other("project_get", "PROJECT_CHANGED")
        qa("review")  # disconnect stale binding
        qa("review")
    async with reviewed_client(profile) as fresh:
        info = await fresh("project_get")
        assert not info["auto_approve"] and info["confirmation_required"]
        assert info["project_ref"] != ref
        tracks = (await fresh("tracks_list", project_ref=info["project_ref"], fields=["track_ref"]))["tracks"]
        op = dict(rename, track_ref=tracks[4]["track_ref"])
        p = await fresh("changes_preview", project_ref=info["project_ref"], operations=[op])
        assert p["confirmation"] == "required"
        assert (await fresh("changes_apply", **request(p, "reopen")))["state"] == "awaiting_confirmation"
        decide(proc, False)
    qa("review")
    qa("auto")  # choose AUTO directly while disconnected
    assert qa("autoState") == "1"
    async with reviewed_client(profile) as direct:
        project = await direct("project_get")
        assert project["auto_approve"]
        render = dict(position="master", start_ms=0, duration_ms=400, recipient="mcp_client")
        listen = dict(max_rounds=0, duration_seconds=60, delivery="compare_only", render=render)
        p = await direct("changes_preview", project_ref=project["project_ref"], operations=[], scope=listen)
        req = request(p, "auto_wav")
        data = await direct("changes_apply", **req)
        for _ in range(300):
            assert not popup(proc)
            if data["state"] == "authorized":
                break
            assert data["state"] == "rendering", data
            await asyncio.sleep(.1)
            data = await direct("changes_status", idempotency_key="auto_wav")
        assert data["state"] == "authorized"
        wav = await direct("audio_listen", full_reply=True, **req, round=0)
        assert any(item.type == "audio" and item.mimeType == "audio/wav" for item in wav.content)
        done = await direct("changes_apply", **req, select_round=0)
        assert done["state"] == "compared" and done["writes_performed"] == 0
        print("Hidden master render, explicit recipient, local WAV delivery and cleanup OK")
    qa("review")
    assert qa("autoState") == "0"
    print("Private running task, stop, save, client restart, same-file reload and new prompt OK")
    qa("save")
    qa("exit")
    assert proc.wait(timeout=8) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--scan-cache", type=Path)
    parser.add_argument("--deck", type=Path)
    args = parser.parse_args()
    with host(args.reaper, args.dll or compile_host(), args.scan_cache, args.deck, size=7, audio=True) as values:
        asyncio.run(exercise(*values))
