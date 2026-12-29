"""Stage 5. Real REAPER, isolated generated PCM, no playback or daily profile."""
import argparse
import asyncio
import math
from pathlib import Path

import win32gui
from check_mcp import Bridge, check_popup, compile_host, host
from check_mcp_writes import decide, review, reviewed_client


async def exercise(profile, qa, proc):
    assert profile.parent.name.startswith("MCP-qa-")
    qa("midi")
    qa("bind")
    bridge = Bridge(profile)
    project = bridge.query("project")
    assert project.get("pre_fx_available"), project
    refs = [t["track_ref"] for t in bridge.query("tracks 0 10 - - -")["tracks"]]
    initial = qa("state")
    measurement = bridge.query(f"measure {refs[1]} pre_fx 0 4000")
    print("read-only", measurement.get("audio", measurement))
    peak = 20*math.log10(.25)
    assert abs(measurement["audio"]["stems"][0]["sample_peak_dbfs"] - peak) < .001
    assert initial == qa("state")
    qa("bind")
    qa("review")
    bridge = Bridge(profile)
    async with reviewed_client(profile) as call:
        project = await call("project_get", full=True)
        assert project["audio_measurement"] and project["task_scope"]
        ref = project["project_ref"]
        rows = (await call("tracks_list", project_ref=ref, fields=["track_ref"]))["tracks"]
        ids = [t["track_ref"] for t in rows]
        kick, zero, bass, midi = [ids[i] for i in (1, 2, 3, 6)]
        window = dict(start_ms=0, duration_ms=4000)

        async def measure(*tracks, pos="pre_fx", start=0):
            data = await call("audio_measure", project_ref=ref, track_refs=list(tracks), position=pos,
                              start_ms=start, duration_ms=4000)
            assert data["window"]["position"] == pos
            audio = data["audio"]
            assert not audio["partial"] and audio["failed_count"] == 0 and audio["retryable_track_refs"] == []
            for stem in audio["stems"]:
                assert stem.pop("elapsed_ms") >= 0  # Timings may differ across identical reads.
            return audio["stems"]

        a, silence, b, m = await measure(kick, zero, bass, midi)
        print("stems", a, silence, b, m)
        assert a["frames"] == 192000 and abs(a["rms_dbfs"]-(peak-3.0103)) < .001
        assert silence["valid"] and silence["state"] == "silent" and silence["rms_dbfs"] is None
        assert not m["valid"] and m["reason"] == "MIDI_BEFORE_INSTRUMENT"
        assert (await measure(kick, start=4000))[0]["reason"] == "NO_MEDIA_IN_WINDOW"
        for pos in ["post_fx", "post_fader"]:
            err = await call("audio_measure", "INVALID_ARGUMENTS", project_ref=ref, track_refs=[kick],
                             position=pos, **window)
            assert err["path"]==["position"] and "scope.render" in err["reason"]
        qa("fader")
        assert (await measure(bass))[0] == b
        qa("resetFader")
        qa("save")
        print("pre-FX invariant, digital silence, MIDI, empty, post-FX unavailable OK")

        gains = [dict(op="track.set_gain", track_ref=t, delta_db_range=[-6, 3]) for t in [kick,bass]]
        scope = dict(max_rounds=2, duration_seconds=60, delivery="compare_only", render=window)

        async def plan(ops=gains, options=scope, error=None):
            return await call("changes_preview", error, project_ref=ref, operations=ops, scope=options)

        async def start(key, ops=gains, options=scope):
            p = await plan(ops, options)
            args = dict(plan_id=p["plan_id"], idempotency_key=key)
            pending = await call("changes_apply", **args)
            assert pending["state"] == "awaiting_confirmation"
            await call("changes_apply", "NOT_AUTHORIZED", **args, proposal=dict(round=1, values=[0,0]))
            hwnd = review(proc.pid)
            assert hwnd and proc.poll() is None
            qa("example")
            qa("status")
            assert review(proc.pid) == hwnd
            win32gui.PostMessage(win32gui.GetDlgItem(hwnd, 3), 0xF5, 0, 0)
            for _ in range(100):
                await asyncio.sleep(.02)
                status = await call("changes_status", idempotency_key=key)
                if status["state"] != "awaiting_confirmation":
                    break
            assert status["state"] == "authorized", status
            assert win32gui.IsWindow(hwnd) and not win32gui.IsWindowVisible(win32gui.GetDlgItem(hwnd, 3))
            if "render" in options:
                assert status["audio"]["model"] == "pre_fx_media_times_fader_sum"
                check_popup(hwnd, {2, 4, 5, 6, 11, 12, 13})
            return args, hwnd

        async def propose(args, n, values, error=None):
            return await call("changes_apply", error, **args, proposal=dict(round=n,values=values))

        unchanged = qa("state")
        await plan([dict(gains[0], track_ref=midi)], scope, "MIDI_BEFORE_INSTRUMENT")
        await plan(options=dict(scope, render=dict(start_ms=4010, duration_ms=200)), error="NO_MEDIA_IN_WINDOW")
        request, hwnd = await start("compare")
        await propose(request, 1, [3.1, 0], "SCOPE_EXCEEDED")
        await propose(request, 1, [1], "BAD_VALUES")
        await propose(request, 2, [0,0], "ROUND_SEQUENCE")
        one = await propose(request, 1, [-3,0])
        assert one == await propose(request, 1, [-3,0])
        assert win32gui.IsWindowEnabled(win32gui.GetDlgItem(hwnd,5))
        await propose(request, 1, [-3,1], "ROUND_CONFLICT")
        two = await propose(request, 2, [-6,-6])
        pair = two["audio"]
        print("compare", pair["baseline"], pair["candidate"])
        assert abs(pair["baseline"]["rms_dbfs"] - pair["candidate"]["rms_dbfs"] - 6) < .001
        await propose(request, 3, [1,1], "ROUND_LIMIT")
        assert qa("state") == unchanged
        done = await call("changes_apply", **request, select_round=1)
        assert done["state"] == "compared" and done["audio"] == one["audio"]
        assert qa("state") == unchanged and not win32gui.IsWindow(hwnd)
        print("one approval, immutable scope, two candidates, retries, compare-only OK")
        write = {**scope, "delivery": "apply_selected"}
        request, hwnd = await start("deliver", options=write)
        await propose(request, 1, [-3,2])
        await propose(request, 2, [2,-4])
        assert qa("state") == unchanged
        qa("zoom")
        qa("select")
        done = await call("changes_apply", **request, select_round=1)
        assert done["state"] == "applied" and done["writes_performed"] == 2
        assert [t["gain_db"] for t in done["verified"]] == [-3,2]
        assert done["audio"]["candidate"]["valid"]
        assert await call("changes_apply", **request, select_round=1) == done
        assert await call("changes_status", idempotency_key="deliver") == done
        assert not win32gui.IsWindow(hwnd)
        assert (await measure(kick, bass)) == [a,b]
        qa("undoBatch")
        rows = (await call("tracks_list", project_ref=ref, fields=["track_ref", "gain_db"]))["tracks"]
        assert rows[1]["gain_db"] == rows[3]["gain_db"] == 0
        print("selected earlier round once, readback, unrelated edits, undo OK")

        tree = await call("fx_list", project_ref=ref, track_refs=[bass])
        comp = tree["tracks"][0]["fx"][1]["fx_ref"]
        params = await call("fx_list", project_ref=ref, fx_ref=comp, limit=1)
        param = params["tracks"][0]["fx"][0]["parameters"][0]
        ops = [dict(op="track.rename", track_ref=ids[4], name="Layers"),
               dict(op="fx.set_param", fx_ref=comp, param_ref=param["param_ref"], range_normalized=[.2,.8])]
        await plan(ops, scope, "RENDER_REQUIRES_GAINS")
        await call("changes_preview", "SCOPE_REQUIRED", project_ref=ref, operations=ops)
        await plan([{**gains[0], "delta_db_range":[2,-2]}], scope, "INVALID_RANGE")
        control = dict(max_rounds=2, duration_seconds=30, delivery="apply_selected")
        request, hwnd = await start("generic", ops, control)
        await propose(request,1,[.9],"SCOPE_EXCEEDED")
        choice = await propose(request,1,[.4])
        assert "audio" not in choice and choice["writes_performed"] == 0
        await propose(request,2,[.35])
        assert "Orchestra" in qa("facts")
        done = await call("changes_apply", **request, select_round=1)
        assert done["state"] == "applied" and "Layers" in qa("facts")
        assert abs(done["verified"][1]["parameter"]["value_normalized"]-.4)<1e-6
        qa("undoBatch")
        assert "Orchestra" in qa("facts")
        print("generic parameter scope with a fixed rename and one Undo OK")

        # Inject a failure in this disposable Action only, after the gain step.
        action = profile / "Scripts/MarineMCP/Read.lua"
        code = action.read_text("utf8")
        request, hwnd = await start("restore", [gains[0], ops[0]], write)
        await propose(request, 1, [2])
        try:
            action.write_text(code.replace("local ok=writer.rename(o.t,name)",
                              'error({error="TEST_AFTER_GAIN"},0)'), "utf8")
            failed = await call("changes_apply", "TEST_AFTER_GAIN", **request, select_round=1)
            assert failed["state"] == "rolled_back"
            tracks = await call("tracks_list", project_ref=ref, fields=["track_ref", "gain_db"])
            assert tracks["tracks"][1]["gain_db"] == 0 and "Orchestra" in qa("facts")
        finally:
            action.write_text(code, "utf8")
        print("gain journal rollback after a failed second operation OK")
        fixed = dict(op="track.set_gain", track_ref=kick, delta_db=1.5)
        p = await call("changes_preview", project_ref=ref, operations=[fixed])
        assert "scope" not in p
        await call("changes_apply", plan_id=p["plan_id"], idempotency_key="fixed")
        decide(proc)
        done = await call("changes_status", idempotency_key="fixed")
        assert done["state"] == "applied" and done["verified"][0]["gain_db"] == 1.5
        qa("undoBatch")
        request, hwnd = await start("unchanged", options=write)
        await propose(request, 1, [0, 0])
        done = await call("changes_apply", **request, select_round=1)
        assert done["state"] == "already_satisfied" and done["writes_performed"] == 0
        print("fixed gain, undo, no-op candidate OK")
        request, hwnd = await start("stop")
        assert bridge.query("propose "+request["plan_id"]+" stop 1 0")["error"]=="WRONG_CLIENT"
        for verb in ["begin", "choose", "trial"]:
            assert bridge.query(verb+" x y")["error"] == "BAD_QUERY"
        stopped = await call("changes_apply", **request, stop=True)
        assert stopped["state"] == "cancelled" and stopped["cancel_reason"] == "CLIENT_STOPPED"
        assert not win32gui.IsWindow(hwnd)
        request, hwnd = await start("cancel")
        win32gui.PostMessage(hwnd, 16, 0, 0)
        await asyncio.sleep(.2)
        await propose(request, 1, [1,1], "USER_STOPPED")
        request, hwnd = await start("stale", options=write)
        await propose(request,1,[-3,1])
        qa("fader")
        await call("changes_apply", "PLAN_CHANGED", **request, select_round=1)
        rows = (await call("tracks_list", project_ref=ref, fields=["track_ref", "gain_db"]))["tracks"]
        assert rows[3]["gain_db"] == -6.02 and rows[1]["gain_db"] == 0
        qa("resetFader")
        request, hwnd = await start("media", options=write)
        await propose(request,1,[-1,1])
        qa("changeSource")
        await call("changes_apply", "SOURCE_CHANGED", **request, select_round=1)
        assert not win32gui.IsWindow(hwnd)
        print("bound client, cancellation, manual fader and source edits protected OK")
        request, hwnd = await start("expiry", options={**scope, "duration_seconds":5})
        await asyncio.sleep(5.3)
        await propose(request,1,[1,1],"PLAN_EXPIRED")
        assert not win32gui.IsWindow(hwnd)
        request, hwnd = await start("disconnect")
        await propose(request, 1, [-1,1])
    await asyncio.sleep(.4)
    assert not win32gui.IsWindow(hwnd)
    assert bridge.query("status disconnect")["error"] == "CLIENT_DISCONNECTED"
    qa("gainEnvelope")
    assert bridge.query(f"batch g,{kick},3ff0000000000000").get("error") == "GAIN_AUTOMATED"
    print("expiry, disconnect and gain envelope block OK")
    qa("save")
    qa("exit")
    assert proc.wait(timeout=8) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", required=True, type=Path)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--scan-cache", type=Path)
    args = parser.parse_args()
    with host(args.reaper, args.dll or compile_host(), args.scan_cache, size=7, audio=True) as env:
        asyncio.run(exercise(*env))
