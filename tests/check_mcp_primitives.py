"""Real REAPER, local stdio only. No user projects, instruments or client settings needed."""
import argparse
import asyncio
import os
from pathlib import Path
from check_mcp import host, compile_host
from check_mcp_writes import reviewed_client, decide


async def exercise(profile, qa, proc, instrument=None):
    assert profile.parent.name.startswith("MCP-qa-")
    qa("review")
    async with reviewed_client(profile) as call:
        ref = (await call("project_get"))["project_ref"]

        async def timeline(view, error=None, **kw):
            return await call("timeline_get", error, view=view, project_ref=ref, **kw)

        async def plan(*ops, error=None):
            return await call("changes_preview", error, project_ref=ref, operations=list(ops))

        async def commit(tag, *ops, ask=False):
            preview = await plan(*ops)
            assert preview["writes_performed"] == 0
            key = dict(idempotency_key=tag)
            params = dict(plan_id=preview["plan_id"], **key)
            result = await call("changes_apply", **params)
            if ask:
                assert result["state"] == "awaiting_confirmation"
                decide(proc)
            for _ in range(400):
                if result["state"] == "applied":
                    break
                assert result["state"] in ("running", "awaiting_confirmation")
                await asyncio.sleep(.1)
                result = await call("changes_status", **key)
            assert result["state"] == "applied" and result["undo_label"]
            assert await call("changes_apply", **params) == result
            return result["verified"]

        async def fault(tag, op):
            action = profile / "Scripts/MarineMCP/Read.lua"
            source = action.read_bytes()
            needle = b"verified[i]=mutate(step)"
            assert source.count(needle) == 1
            try:
                action.write_bytes(source.replace(needle, needle + b'\n    check(false,"FAULT")'))
                p = await plan(op)
                result = await call("changes_apply", "FAULT", plan_id=p["plan_id"], idempotency_key=tag)
                assert result["state"] == "rolled_back", result
            finally:
                action.write_bytes(source)

        async def search(q, **kwargs):
            return await call("fx_list", project_ref=ref, installed=q, **kwargs)

        first = await search({}, limit=1)
        assert first["total"] > 1 and "next_cursor" in first
        second = await search({}, limit=1, cursor=first["next_cursor"])
        assert first["installed"] != second["installed"]
        fx = (await search(dict(name_contains="reaSYNth", instrument=True, format="VST")))["installed"]
        assert len(fx) == 1 and set(fx[0]) == {"name", "instrument", "format", "plugin_ref"}
        create = dict(op="track.create", local_ref="local_keys", name="Keys")
        load = dict(op="fx.add", track_ref="local_keys", plugin_ref=fx[0]["plugin_ref"])
        stale = await plan(create, dict(load, plugin_ref="v_"+"0"*16), error="STALE_PLUGIN")
        assert stale["writes_performed"] == 0 and "marine_fx_list" in stale["next_step"] and "installed=" in stale["next_step"]
        await plan(create, dict(load, plugin_ref="C:\\file.dll"), error="invalid")
        await plan(create, dict(load, plugin="ReaEQ"), error="invalid")
        print("Installed index, identity and paging OK", flush=True)
        start = await timeline("tempo")
        points = [dict(tick=0, tempo_bpm=94.637, numerator=6, denominator=8),
                  dict(tick=2880, tempo_bpm=96.463), dict(tick=5760, tempo_bpm=99.613),
                  dict(tick=23040, tempo_bpm=110, numerator=4, denominator=4),
                  dict(tick=284160, tempo_bpm=110, numerator=3, denominator=4),
                  dict(tick=287040, tempo_bpm=110, numerator=6, denominator=8)]
        clock = dict(op="tempo.write", tempo_version=start["tempo_version"], points=points)
        await plan(clock, create, error="TEMPO_REQUIRES_OWN_BATCH")
        await plan(dict(clock, points=points[::-1]), error="INVALID_TEMPO")
        await plan(dict(clock, points=[dict(tick=0, tempo_bpm=80, numerator=2)]), error="invalid")
        qa("auto")
        await fault("initial_fail", clock)
        start2 = await timeline("tempo")
        assert start["tempo_version"] == start2["tempo_version"], (start, start2)
        await commit("offset", dict(clock, points=points[1:2]))
        offset = await timeline("tempo")
        assert [row["tick"] for row in offset["tempo"]] == [0, 2880], offset
        assert offset["tempo"][0]["tempo_bpm"] == start["initial"]["tempo_bpm"]
        qa("undoBatch")
        qa("auto")
        receipt = (await commit("clock", clock, ask=True))[0]
        qa("auto")
        now = await timeline("tempo")
        assert receipt["tempo_version"] == now["tempo_version"] and receipt["updated"] == len(points)
        tempo_page = await timeline("tempo", limit=2)
        assert (await timeline("tempo", cursor=tempo_page["next_cursor"]))["tempo"] == now["tempo"][2:]
        assert now["tempo"][4]["bar"] == 77 and now["tempo"][5]["bar"] == 78
        assert all(dict(row, **p) == row for p, row in zip(points, now["tempo"], strict=True))
        await plan(clock, error="TEMPO_CHANGED")
        assert (await plan(dict(clock, tempo_version=now["tempo_version"])))["state"] == "already_satisfied"
        update = dict(clock, tempo_version=now["tempo_version"], points=[dict(tick=0, tempo_bpm=85),
                                                                      dict(tick=8640, tempo_bpm=104)])
        await fault("tempo_fail", update)
        await commit("retime", update)
        await timeline("tempo", "STALE_CURSOR", cursor=tempo_page["next_cursor"])
        later = await timeline("tempo")
        assert later["tempo"][0]["numerator"] == 6 and later["tempo"][3]["tick"] == 8640
        qa("undoBatch")
        undone = (await timeline("tempo"))["tempo"]
        assert len(undone) == len(points)
        for a, b in zip(undone, now["tempo"]):
            assert abs(a["start_ms"]-b["start_ms"]) < 1e-4 and dict(a, start_ms=b["start_ms"]) == b, (a, b)
        print("Clock batch, update, precondition, undo OK", flush=True)
        notes = [dict(tick=0, pitch=30, duration=960, velocity=90)]
        cc = [dict(tick=0, controller=64, value=127), dict(tick=1200, controller=64, value=0),
              dict(tick=0, channel=3, controller=1, value=12)]
        clip = dict(op="item.insert_midi", track_ref="local_keys", name="Keys", start_tick=2880,
                    length_ticks=5760, notes=notes, transpose_semitones=12, cc=cc)
        await plan(create, dict(clip, cc=[cc[1]]*2), error="DUPLICATE_CC")
        await plan(create, dict(clip, cc=[dict(cc[0], tick=5760)]), error="INVALID_CC")
        if instrument:
            choices = (await search(dict(name_contains=instrument, instrument=True, format="VST3")))["installed"]
            assert len(choices) == 1, choices
            vst = dict(load, plugin_ref=choices[0]["plugin_ref"])
            loaded = (await commit("third_party", create, vst))[1]
            assert loaded["plugin_ref"] == vst["plugin_ref"] and loaded["fx_ref"]
            qa("undoBatch")
            assert (await call("project_get"))["track_count"] == 0
            print("VST3i load, readback and undo OK:", loaded["plugin"], flush=True)
        rows = await commit("load", create, load, clip)
        print("Loaded", rows[1]["plugin"], flush=True)
        assert rows[1]["plugin_ref"] == load["plugin_ref"] and rows[2]["cc_changes"] == 3
        item = dict(item_ref=rows[2]["item_ref"])
        before = await timeline("cc", **item)
        assert before["total"] == 3 and before["item"]["transpose_semitones"] == 12
        assert (await timeline("notes", **item))["notes"] == notes
        page = await timeline("cc", limit=2, **item)
        assert (await timeline("cc", cursor=page["next_cursor"], **item))["cc"] == before["cc"][2:]
        edit = dict(op="item.edit", **item, item_version=before["item"]["item_version"], transpose_semitones=-3,
                    cc=[dict(cc[0], value=120), dict(cc[1], value=None), dict(cc[1], tick=1440)])
        await fault("midi_fail", edit)
        assert (await timeline("cc", **item))["cc"] == before["cc"]
        receipt = (await commit("edit", edit))[0]
        assert receipt["transpose_semitones"] == -3
        await timeline("cc", "STALE_CURSOR", cursor=page["next_cursor"], **item)
        after = await timeline("cc", **item)
        assert after["item"]["transpose_semitones"] == -3
        assert sorted((a["tick"], a["channel"], a["value"]) for a in after["cc"]) == [(0,1,120),(0,3,12),(1440,1,0)]
        assert (await timeline("notes", **item))["notes"] == notes
        await plan(edit, error="ITEM_CHANGED")
        qa("undoBatch")
        assert (await timeline("cc", **item))["cc"] == before["cc"]
        current = (await timeline("items"))["items"][0]
        assert current["transpose_semitones"] == 12
        patch = dict(op="item.edit", **item, item_version=current["item_version"],
                     cc=[dict(tick=i, channel=2, controller=11, value=i%128) for i in range(1500)])
        assert (await commit("dense_cc", patch))[0]["cc_changes"] == 1500
        dense = await timeline("cc", **item)
        assert dense["total"] == 1503
        patch["item_version"] = dense["item"]["item_version"]
        assert (await plan(patch))["state"] == "already_satisfied"
        qa("undoBatch")
        assert (await timeline("cc", **item))["cc"] == before["cc"]
        qa("undoBatch")
        assert (await call("project_get"))["track_count"] == 0
        print("Load + insert, CC patch, non-destructive transpose, 1500 CC, status, fault rollback, undo OK")
        qa("midiBatch", timeout=30)
        clips = (await timeline("items", limit=32))["items"]
        edits = [dict(op="item.edit", item_ref=it["item_ref"], item_version=it["item_version"],
                      cc=[dict(tick=0, controller=11, value=70)]) for it in clips]
        receipts = await commit("midi_batch", *edits)
        assert len(receipts) == 32 and all(r["cc_changes"] == 1 for r in receipts)
        for it in (clips[0], clips[-1]):
            assert (await timeline("cc", item_ref=it["item_ref"]))["cc"][0]["value"] == 70
        qa("undoBatch")
        assert (await timeline("items", limit=1))["total"] == 1000
        assert (await timeline("cc", item_ref=clips[-1]["item_ref"]))["total"] == 0
        print("32 independent CC edits on 1000 items, one undo OK")
    qa("auto")
    qa("save")
    qa("exit")
    assert proc.wait(timeout=60 if instrument else 10) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--scan-cache", type=Path)
    parser.add_argument("--vst-dir", type=Path)
    parser.add_argument("--instrument", help="Unique VST3i name. Defaults to Serum 2 when installed.")
    args = parser.parse_args()
    if not (args.vst_dir or args.instrument or args.scan_cache):
        bundle = Path(os.environ.get("CommonProgramFiles", "C:/Program Files/Common Files"))
        binary = bundle / "VST3/Serum2.vst3/Contents/x86_64-win/Serum2.vst3"
        if binary.is_file():
            args.vst_dir, args.instrument = binary.parent, "Serum 2"
        else:
            print("No local Serum 2 bundle. Real VST3i smoke skipped. See check_mcp_model for shell cases.")
    with host(args.reaper, args.dll or compile_host(), args.scan_cache, size=0, vst_dir=args.vst_dir) as values:
        asyncio.run(exercise(*values, instrument=args.instrument))
