"""Real reviewed writes. Only an isolated fixture process and its exact review HWND."""
import argparse
from contextlib import asynccontextmanager
import asyncio
from pathlib import Path
import runpy
import sys
import time

import win32con
import win32gui
import win32process
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from check_mcp import ROOT, host, Bridge, check_popup, compile_host


def review(pid):
    found = []

    def find(hwnd, _):
        if (win32process.GetWindowThreadProcessId(hwnd)[1] == pid
                and win32gui.GetClassName(hwnd) == "MarineMCPReadOnlyDispatcher"
                and "确认本批" in win32gui.GetWindowText(hwnd)):
            found.append(hwnd)

    win32gui.EnumWindows(find, None)
    assert len(found) <= 1
    return found[0] if found else None


def scrollable(hwnd):
    edit = win32gui.GetDlgItem(hwnd, 12)
    return bool(win32gui.GetWindowLong(edit, win32con.GWL_STYLE) & win32con.WS_VSCROLL)


def decide(proc, accept=True, close=False):
    assert proc.poll() is None
    hwnd = review(proc.pid)
    assert hwnd
    check_popup(hwnd, {2, 3, 6, 11, 12, 13})
    if close:
        win32gui.PostMessage(hwnd, 16, 0, 0)
    else:
        button = win32gui.GetDlgItem(hwnd, 3 if accept else 2)
        assert button and win32gui.GetParent(button) == hwnd
        win32gui.PostMessage(button, 0xF5, 0, 0)  # BM_CLICK, only the test instance
    until = time.monotonic()+3
    while time.monotonic()<until and review(proc.pid):
        time.sleep(.02)
    assert not review(proc.pid)


@asynccontextmanager
async def reviewed_client(profile):
    params = StdioServerParameters(command=sys.executable,
                                   args=[str(ROOT / "src/mcp/server.py"), "--profile", str(profile)])
    async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        assert len(tools) == 11 and [t.name for t in tools if not t.annotations.readOnlyHint] == ["marine_changes_apply"]

        async def call(name, error=None, *, full_reply=False, **args):
            reply = await client.call_tool("marine_"+name, args)
            data = reply.structuredContent
            assert bool(error) == reply.isError, (name, data and data.get("error"), data and data.get("failed_step"), reply.content[0].text[:130])
            if error and error != "invalid":
                assert data["error"] == error, data
            return reply if full_reply else data

        yield call


async def exercise(profile, qa, proc, *, expire=False):
    assert profile.parent.name.startswith("MCP-qa-")
    qa("review")
    bridge = Bridge(profile)
    for raw in ["commit - c,local_x,41", "verify - c,local_x,41", "prepare c,local_x,41", "approve"]:
        assert bridge.query(raw)["error"] == "BAD_QUERY"
    async with reviewed_client(profile) as call:

        project = await call("project_get")
        ref = project["project_ref"]
        assert project["writes"] and project["confirmation_required"]
        rows = (await call("tracks_list", project_ref=ref, fields=["track_ref"]))["tracks"]
        kick, bass, orch = [rows[i]["track_ref"] for i in (1, 3, 4)]
        def send(dst, src=kick):
            return dict(op="routing.add_send", source_ref=src, destination_ref=dst,
                        source_channels=[1,2], destination_channels=[3,4], allow_channel_expansion=True)
        create = dict(op="track.create", local_ref="local_bus", name="返回 A")
        rename = dict(op="track.rename", track_ref=orch, name="弦乐组")
        ops = [create, rename, send("local_bus"), send(orch)]

        async def plan(items, err=None):
            return await call("changes_preview", err, project_ref=ref, operations=items)

        async def apply(p, k, err=None):
            return await call("changes_apply", err, plan_id=p["plan_id"], idempotency_key=k)

        async def status(k, err=None):
            return await call("changes_status", err, idempotency_key=k)

        assert (await status("never_used","UNKNOWN_REQUEST"))["state"]=="not_found"
        before = qa("state")
        facts = qa("facts")
        assert (await plan([send(bass)]))["state"] == "already_satisfied"
        assert (await plan([send("local_bus"), create], "STALE_TARGET"))["writes_performed"] == 0
        await plan([create, send("local_bus"), send(kick,"local_bus")], "FEEDBACK_BLOCKED")
        await plan([rename,dict(op="track.delete",track_ref=orch)], "SEPARATE_DELETE_BATCH")
        await plan([dict(rename,name="x\ny")], "BAD_NAME")
        long = "海"*85
        assert (await plan([dict(rename, name=long+"a")]))["writes_performed"] == 0
        invalid = await plan([create, dict(rename, name=long+"浪")], "INVALID_ARGUMENTS")
        assert invalid["path"] == ["operations",1,"name"] and invalid["utf8_bytes"] == 258
        assert invalid["max_utf8_bytes"] == 256 and invalid["writes_performed"] == 0
        too_big = await plan([dict(rename, name=long)]*30, "BATCH_TOO_LARGE")
        assert too_big["request_bytes"] > too_big["max_request_bytes"] == 16384
        assert too_big["writes_performed"] == 0 and too_big["next_step"] and qa("state") == before
        print("UTF-8 text and encoded batch limits, zero writes OK")
        p = await plan(ops)
        other = await plan([rename])
        assert len(p["changes"]) == 6 and not review(proc.pid)
        await call("changes_apply", "invalid", plan_id=p["plan_id"], idempotency_key="deny", confirmed=True)
        assert not review(proc.pid)
        first = await apply(p, "deny")
        w = review(proc.pid)
        assert w and first["state"] == "awaiting_confirmation"
        assert await apply(p,"deny") == await status("deny") == first
        await apply(p,"new_key","PLAN_ALREADY_SUBMITTED")
        await apply(other,"deny","IDEMPOTENCY_CONFLICT")
        await apply(other,"other","BUSY")
        assert review(proc.pid) == w
        decide(proc,False)
        assert (await status("deny","USER_DECLINED"))["state"] == "rejected"
        await apply(p,"deny","USER_DECLINED")
        assert not review(proc.pid)
        assert (await apply(other,"other"))["state"] == "awaiting_confirmation"
        assert not scrollable(review(proc.pid))
        decide(proc,close=True)
        await status("other","USER_DECLINED")
        assert before == qa("state") and facts == qa("facts")
        print("No-op, invalid operations, batch cycle, one window, reject, close, key reuse and BUSY OK")

        changed = await plan([send(orch)])
        qa("orch4")
        await apply(changed,"before","PLAN_CHANGED")
        assert not review(proc.pid)
        qa("orch2")
        changed = await plan(ops)
        await apply(changed,"after")
        qa("rename")
        decide(proc)
        await status("after","PLAN_CHANGED")
        assert qa("facts") == facts.replace("Orchestra","Manual")
        qa("restore")
        print("Pre-submit channel expansion and manual edit at approval both preserved")

        p = await plan(ops)
        assert p["expires_in_seconds"]==600 and p["review_seconds"]==120
        qa("select")
        qa("zoom")
        panel = runpy.run_path(str(ROOT / "build_panel.py"))["assemble"]()
        (profile / "Scripts/strip_qa.lua").write_text(panel, "utf8")
        initial = qa("strip read")
        idle = "strip -1,0,0,500"
        qa("mark")
        assert (await apply(p,"one"))["state"] == "awaiting_confirmation"
        # x, left button, wheel, elapsed ms. Approve before the wheel timer fires.
        adjusted = qa("strip 740,0,-120,50 740,0,-120,50 740,0,-120,50")
        assert abs(float(adjusted.split()[0])-10**(-1.5/20)) < 1e-10
        assert qa("state").split("|")[2] == "Fixture routing edit"
        decide(proc)
        done = await status("one")
        assert done["state"] == "applied" and done["writes_performed"] == 4 and done["write_steps"] == 6, done
        assert done["undo_label"].startswith("MARINE MCP")
        assert qa("facts") == f"{len(rows)+1}|弦乐组|3|4"
        assert "local_refs" not in done and "changes" not in done
        detail = await call("changes_status", idempotency_key="one", full=True)
        assert detail["changes"] == p["changes"]
        assert len(detail["verified"]) == len(done["verified"]) == 6
        for full_row, short_row in zip(detail["verified"], done["verified"], strict=True):
            if "send" in full_row:
                assert short_row["source_ref"] == full_row["source_ref"]
                assert short_row["destination_ref"] == full_row["send"]["peer"]["track_ref"]
                assert "peer" not in short_row["send"] and "index" not in short_row["send"]
                assert short_row["send"].items() <= full_row["send"].items()
            else:
                assert full_row == short_row
        bus = detail["local_refs"]["local_bus"]
        assert done["verified"][0]["track_ref"] == bus
        focused = await call("routing_get", track_name="Kick", destination_name="Bass", destination_pair_first=3)
        assert len(focused["tracks"][0]["sends"]) == 1
        live = await call("routing_get",project_ref=ref,track_refs=[kick],direction="sends")
        sends = live["tracks"][0]["sends"]
        assert len(sends)==3 and {s["peer"]["track_ref"] for s in sends} == {bus,bass,orch}
        assert all(s["source_first"]==1 and s["destination_first"]==3 and s["gain_db"]==0
                   and not s["midi_enabled"] and s["mode_id"]==0 and not s["muted"] for s in sends)
        assert await apply(p,"one")==done
        assert not review(proc.pid)
        assert qa(idle) == adjusted  # no late deck point above the batch
        qa("undoBatch")
        assert qa("facts")==facts, qa("facts")
        assert qa("strip read") == adjusted
        assert qa("strip undo") == initial
        assert qa("state").split("|")[2] == "Fixture routing edit"
        assert await apply(p,"one")==done and not review(proc.pid)
        print("Create, rename, two 3/4 sends, real GUIDs, 6 verified changes, one undo, retry after undo OK")

        for field, x, drag in [
            ("volume", 725, "strip 740,1,0,50 750,1,0,500 760,1,0,50 760,0,0,50"),
            ("pan", 832, "strip 845,1,0,50 850,1,0,500 860,1,0,50 860,0,0,50"),
        ]:
            reset = f"strip {x},1,0,50 {x},0,0,50 {x},1,0,50 {x},0,0,50"
            assert qa(reset) == qa(idle) == initial  # reset at default is a no-op
            assert qa("state").split("|")[2] == "Fixture routing edit"
            moved = qa(drag)
            assert moved != initial and qa(idle) == moved
            assert qa("state").split("|")[2] == "MARINE - Track " + field
            for gesture, expected in [("drag", moved), ("reset", initial)]:
                if gesture == "reset":
                    assert qa(reset) == initial
                key = field + gesture
                assert (await apply(await plan([send(orch)]), key))["state"] == "awaiting_confirmation"
                decide(proc)
                assert (await status(key))["state"] == "applied"
                assert qa(idle) == expected
                qa("undoBatch")
                assert qa("facts") == facts and qa("strip read") == expected
            assert qa("strip undo") == moved
            assert qa("strip undo") == initial
            assert qa("state").split("|")[2] == "Fixture routing edit"
        # A quiet wheel burst ends on its own. A batch during a held drag
        # must close the gesture and suppress the next held frame.
        panned = qa("strip 850,0,-120,50 850,0,-120,50 850,0,-120,50")
        assert float(panned.split()[1]) == -.15 and qa(idle) == panned
        assert qa("state").split("|")[2] == "MARINE - Track pan"
        assert qa("strip undo") == initial
        held = qa("strip 740,1,0,50 750,1,0,50")
        assert held != initial and qa("state").split("|")[2] == "Fixture routing edit"
        assert (await apply(await plan([send(orch)]), "held"))["state"] == "awaiting_confirmation"
        decide(proc)
        assert (await status("held"))["state"] == "applied"
        assert qa("strip 765,1,0,50 765,0,0,50") == qa(idle) == held
        qa("undoBatch")
        assert qa("facts") == facts and qa("strip read") == held
        assert qa("strip undo") == initial
        assert qa("state").split("|")[2] == "Fixture routing edit"
        print("Deck wheel during review, held drags, double resets and no-op resets isolated from MCP OK")

        # Inject only into this disposable Action after a preview, then restore it.
        action = profile / "Scripts/MarineMCP/Read.lua"
        original = action.read_text("utf8")
        try:
            fault = original.replace("local err=writer.configure(", 'error({error="TEST_FAILURE"},0)\n  local err=writer.configure(')
            assert fault!=original
            action.write_text(fault,"utf8")
            p = await plan(ops)
            await apply(p,"fault")
            decide(proc)
            failed = await status("fault","TEST_FAILURE")
            assert failed["state"]=="rolled_back" and len(failed["restored_steps"])==4, failed
            assert qa("facts")==facts
        finally:
            action.write_text(original,"utf8")
        print("Injected send failure after creation: reverse compensation, channels and names restored")

        # Give recovery a stale slot pointing to the original 3/4 send to
        # this same peer. The 1/2 send has different level and MIDI flags.
        initial = await call("routing_get", project_ref=ref, track_refs=[kick], direction="sends")
        try:
            needle = 'check(ok,"SEND_READBACK_FAILED")'
            assert original.count(needle) == 1
            action.write_text(original.replace(needle, needle +
                '\n  step.idx=1-step.idx\n  error({error="STALE_SLOT"},0)'), "utf8")
            p = await plan([dict(send(bass),destination_channels=[1,2],gain_db=-6,send_midi=True)])
            await apply(p, "stale_slot")
            decide(proc)
            failed = await status("stale_slot", "STALE_SLOT")
            assert failed["state"] == "rolled_back", failed
            current = await call("routing_get", project_ref=ref, track_refs=[kick], direction="sends")
            assert current["tracks"][0]["sends"] == initial["tracks"][0]["sends"]
        finally:
            action.write_text(original, "utf8")
        print("Stale slot, same peer: original 3/4 send preserved")

        # If new media appeared, do not delete that track to make rollback look complete.
        try:
            fault = original.replace("local err=writer.configure(",
                'r.AddMediaItemToTrack(t)\n  error({error="TEST_MEDIA"},0)\n  local err=writer.configure(')
            action.write_text(fault, "utf8")
            p = await plan(ops)
            await apply(p,"partial")
            decide(proc)
            partial = await status("partial","TEST_MEDIA")
            assert partial["state"]=="partial" and partial["remaining_steps"]==[1], partial
            assert qa("facts")==f"{len(rows)+1}|Orchestra|1|2"
            assert await apply(p,"partial","TEST_MEDIA")==partial
            qa("undoBatch")
            assert qa("facts")==facts
        finally:
            action.write_text(original,"utf8")
        print("Partial compensation preserves new media and refuses replay")


        same = await plan([dict(rename,name="Manual")])
        qa("rename")
        assert (await apply(same,"satisfied"))["state"]=="already_satisfied" and not review(proc.pid)
        qa("restore")

        if expire:
            unsubmitted = await plan([rename])
            deadline = await plan([create])
            await apply(deadline,"timeout")
            win = review(proc.pid)
            assert win
            await asyncio.sleep(deadline["review_seconds"] + .5)
            assert not review(proc.pid) and qa("facts")==facts
            await status("timeout","PLAN_EXPIRED")
            await apply(deadline,"timeout","PLAN_EXPIRED")
            assert not review(proc.pid)
            await asyncio.sleep(6)
            late = await apply(unsubmitted,"slowAgent")
            assert late["state"] == "awaiting_confirmation"
            decide(proc,False)
            await status("slowAgent","USER_DECLINED")
            print("120 s pending review expired; 126 s old unsubmitted plan accepted")
        renames = [dict(op="track.rename", track_ref=t["track_ref"], name=f"Take {i:02d}")
                   for i, t in enumerate(rows[:20], 1)]
        group = await plan(renames)
        assert len(group["changes"]) == 20
        await apply(group, "twenty")
        assert scrollable(review(proc.pid))
        decide(proc)
        bulk = await status("twenty")
        assert bulk["writes_performed"] == 20 and len(bulk["verified"]) == 20
        assert not review(proc.pid)
        qa("undoBatch")
        restored = (await call("tracks_list", project_ref=ref, fields=["track_ref"]))["tracks"]
        assert rows == restored
        print("Twenty real track renames in one confirmation and one undo OK")
        last = await plan([create])
        await apply(last,"disconnect")
        assert review(proc.pid)
    await asyncio.sleep(.6)
    assert not review(proc.pid) and qa("facts")==facts
    assert bridge.query("status disconnect")["error"]=="CLIENT_DISCONNECTED"
    print("Client exit cancelled pending review without edits")
    qa("save")
    qa("exit")
    assert proc.wait(timeout=8)==0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--expire", action="store_true")
    parser.add_argument("--scan-cache", type=Path)
    args = parser.parse_args()
    with host(args.reaper, args.dll or compile_host(), args.scan_cache, size=24) as values:
        asyncio.run(exercise(*values, expire=args.expire))
