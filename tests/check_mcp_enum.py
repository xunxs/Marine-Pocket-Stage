"""Opt-in enum tests via stdio in blank, disposable REAPER instances."""
import argparse
import asyncio
import os
from pathlib import Path

from check_mcp import compile_host, host
from check_mcp_writes import reviewed_client


async def exercise(profile, qa, proc, other=False):
    assert profile.parent.name.startswith("MCP-qa-")
    qa("auto")
    async with reviewed_client(profile) as call:
        project = await call("project_get", full=True)
        assert "fx.writable_enum" in project["features"]
        ref = project["project_ref"]

        async def plan(*ops, error=None, **kw):
            p = await call("changes_preview", error, project_ref=ref, operations=list(ops), **kw)
            assert p["writes_performed"] == 0
            return p

        async def commit(p, key, error=None):
            args = dict(plan_id=p["plan_id"], idempotency_key=key)
            data = await call("changes_apply", error, **args)
            for _ in range(100):
                if data["state"] != "running":
                    break
                await asyncio.sleep(.2)
                data = await call("changes_status", error, idempotency_key=key)
            assert data == await call("changes_apply", error, **args)
            if not error:
                assert data["state"] == "applied" and data["undo_label"]
            return data

        name = "kHs Distortion" if other else "Pro-Q 4"
        catalog = await call("fx_list", project_ref=ref, installed=dict(format="VST3", name_contains=name))
        plugin, = catalog["installed"]
        create = await plan(dict(op="track.create", local_ref="local_fx", name="Test"),
                            dict(op="fx.add", track_ref="local_fx", plugin_ref=plugin["plugin_ref"]))
        fx = (await commit(create, "load"))["verified"][1]["fx_ref"]

        async def params(full=False):
            rows, page = [], {}
            while True:
                reply = await call("fx_list", project_ref=ref, fx_ref=fx, full=full, limit=64, **page)
                rows.extend(reply["tracks"][0]["fx"][0]["parameters"])
                if "next_cursor" not in reply:
                    assert len(rows) == reply["total"]
                    return rows
                page = dict(cursor=reply["next_cursor"])

        before = await params()
        detail = await params(full=True)
        allowed = [p for p in before if p.get("writable_enum")]
        assert all(p["discrete"] and "blocked_reason" not in p for p in allowed)
        assert before == [{k: v for k, v in p.items() if k != "options"} for p in detail]
        assert all(bool(p.get("options")) == bool(p.get("writable_enum")) for p in detail)
        print(plugin["name"], len(before), "parameters,", len(allowed), "writable enums")

        def param(name):
            row, = (p for p in detail if p["name"] == name)
            return row

        def edit(name, value=None, **kw):
            if value is not None:
                kw["value_display"] = value
            return dict(op="fx.set_param", fx_ref=fx, param_ref=param(name)["param_ref"], **kw)

        shape = "Type" if other else "Band 1 Shape"
        for full, rows in ((False, before), (True, detail)):
            page = await call("fx_list", project_ref=ref, fx_ref=fx, search=shape.lower(), full=full)
            matches = [p for p in rows if shape.lower() in p["name"].lower()]
            assert page["total"] == len(matches)
            assert page["tracks"][0]["fx"][0]["parameters"] == matches[:32]
        options = param(shape)["options"]
        print(shape, options)
        for bad in (edit(shape, "HP"), edit(shape, value_normalized=.25)):
            code = "ENUM_VALUE_UNKNOWN" if "value_display" in bad else "ENUM_DISPLAY_REQUIRED"
            failed = await plan(bad, error=code)
            assert failed["options"] == options and "value_display" in failed["next_step"]
        await plan(edit(shape, range_normalized=[0, 1]), error="ENUM_DISPLAY_REQUIRED",
                   scope=dict(max_rounds=1, duration_seconds=30, delivery="compare_only"))
        if other:
            target = next(s for s in options if s != param(shape)["display"])
            ops = [edit(shape, target.lower())]
        else:
            assert len(options) == 10 and param("Band 1 Used")["options"] == ["Unused", "Used"]
            for name in ("Analyzer Freeze", "Internal"):
                blocked = next(p for p in detail if p["name"] == name and p.get("discrete"))
                assert blocked["blocked_reason"] == "DISCRETE_PARAM", blocked
                await plan(dict(op="fx.set_param", fx_ref=fx, param_ref=blocked["param_ref"],
                                value_display="On"), error="DISCRETE_PARAM")
            target = "Low Cut"
            ops = [edit(shape, "low cut"), edit("Band 1 Frequency", "80 Hz"), edit("Band 1 Used", "USED")]
        p = await plan(*ops)
        assert target in p["confirmation_text"] and await params() == before
        data = await commit(p, "set")
        actual = [row["parameter"]["display"] for row in data["verified"]]
        assert actual[0] == target
        if not other:
            assert actual[2] == "Used" and float(actual[1].split()[0]) == 80
        assert (await plan(*ops))["state"] == "already_satisfied"
        changed = [a["param_ref"] for a, b in zip(before, await params(), strict=True) if a != b]
        assert sorted(changed) == sorted(op["param_ref"] for op in ops)
        qa("undoBatch")
        assert await params() == before
        print("All parameters restored by one undo after", actual)

        if other:
            # A real numeric control alongside the enum. Preserve the plug-in's
            # formatting on reads, including the narrow space used by some builds.
            drive = param("Drive")
            assert drive["display_unit"] == "db"
            await plan(edit("Drive", "+3 dBTP"), error="DISPLAY_UNIT_UNAVAILABLE")
            assert (await plan(edit("Drive", "+3\u202fdB")))["state"] == "previewed"
            batch = await commit(await plan(edit("Drive", "+3 dB")), "drive")
            actual_drive = batch["verified"][0]["parameter"]["display"]
            assert float(actual_drive.removesuffix("dB")) == 3
            assert (await plan(edit("Drive", actual_drive)))["state"] == "already_satisfied"
            qa("undoBatch")
            assert await params() == before
            print("Numeric Drive, formatted readback and one undo OK", repr(actual_drive))

        if not other:
            # Exercise every detent besides the initial label, in one batch.
            shapes = [s for s in options if s != param(shape)["display"]]
            edits = [edit(f"Band {i} Shape", s.lower()) for i, s in enumerate(shapes, 1)]
            batch = await commit(await plan(*edits), "shapes")
            assert [v["parameter"]["display"] for v in batch["verified"]] == shapes
            qa("undoBatch")
            assert await params() == before
            print("All shape labels round-trip, one undo OK")

        # Simulate a wrong live label despite a correct normalized value.
        action = profile / "Scripts/MarineMCP/Read.lua"
        source = action.read_bytes()
        needle = b"local actual=ok and safe(text) and text or nil"
        assert source.count(needle) == 1
        try:
            last = next(p for p in before if p.get("param_ref") == ops[-1]["param_ref"])
            fault = (f'\n  if readback and k=={last["index"]} and row.value_normalized~={last["value_normalized"]}'
                     f' then actual="{last["display"]}" end').encode()
            action.write_bytes(source.replace(needle, needle + fault))
            result = await commit(await plan(*ops), "fault", "DISPLAY_READBACK_FAILED")
            assert result["state"] == "rolled_back" and len(result["restored_steps"]) == len(ops)
            assert await params() == before
        finally:
            action.write_bytes(source)
        print("Rollback, compact, full, text-only inputs and protected controls OK")
    qa("save")
    qa("exit")
    assert proc.wait(timeout=10) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--scan-cache", type=Path)
    parser.add_argument("--vst-dir", type=Path, default=Path(os.environ["CommonProgramFiles"]) / "VST3/FabFilter")
    parser.add_argument("--khs-dir", type=Path, help="Also test kHs Distortion in a separate profile")
    args = parser.parse_args()
    dll = args.dll or compile_host()
    for other, folder in ((False, args.vst_dir), (True, args.khs_dir)):
        if folder:
            with host(args.reaper, dll, args.scan_cache, size=0, vst_dir=folder) as values:
                asyncio.run(exercise(*values, other=other))
