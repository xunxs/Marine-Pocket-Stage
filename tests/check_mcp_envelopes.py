"""Real REAPER base-envelope edits, without altering a user's project."""
import argparse
import asyncio
from pathlib import Path
from check_mcp import host, compile_host
from check_mcp_writes import reviewed_client


async def exercise(profile, qa, proc):
    assert profile.parent.name.startswith("MCP-qa-")
    qa("mark")
    qa("review")
    qa("auto")
    async with reviewed_client(profile) as call:
        ref = (await call("project_get"))["project_ref"]
        rows = (await call("tracks_list", project_ref=ref, fields=["track_ref"]))["tracks"]
        track = rows[5]["track_ref"]

        async def plan(*ops, error=None):
            return await call("changes_preview", error, project_ref=ref, operations=list(ops))

        async def apply(key, *ops):
            p = await plan(*ops)
            assert p["state"] == "previewed", p
            result = await call("changes_apply", plan_id=p["plan_id"], idempotency_key=key)
            assert result["state"] == "applied", result
            return result["verified"]

        async def read(lane, **kw):
            return await call("envelope_get", project_ref=ref, **lane, **kw)

        def write(lane, values, unit, times=(0, 500, 1000, 1500)):
            shapes = ["linear", "square", "bezier", "fast_end"]
            points = [dict(time_ms=t, value=v, shape=s, tension=.42 if s == "bezier" else 0)
                      for t,v,s in zip(times, values, shapes)]
            return dict(op="envelope.write", unit=unit, points=points, **lane)

        fx, comp = await apply("rack", *[dict(op="fx.add", track_ref=track, plugin=n) for n in ("ReaEQ","ReaComp")])

        async def parameter(fx, k):
            data = await call("fx_list", project_ref=ref, fx_ref=fx["fx_ref"])
            return dict(fx_ref=fx["fx_ref"], param_ref=data["tracks"][0]["fx"][0]["parameters"][k]["param_ref"])

        gain = await parameter(fx, 1)
        freq = await parameter(fx, 0)
        attack = await parameter(comp, 2)
        threshold = await parameter(comp, 0)
        lowpass = await parameter(comp, 6)
        params = (await call("fx_list", project_ref=ref, fx_ref=comp["fx_ref"]))["tracks"][0]["fx"][0]["parameters"]
        assert [params[i].get("display_unit") for i in (0, 2, 6)] == ["db", "ms", "hz"], params[:7]
        knob = dict(op="fx.set_param", **gain, value_display="-6 dB")
        await plan(dict(knob,value_display="2 ms"),error="DISPLAY_UNIT_UNAVAILABLE")
        await plan(dict(knob,value_display="90 dB"),error="DISPLAY_OUT_OF_RANGE")
        tuned = await apply("display", knob, dict(op="fx.set_param", **freq, value_display="2 kHz"),
                            dict(op="fx.set_param", **attack, value_display="18 ms"),
                            dict(op="fx.set_param", **threshold, value_display="-18 dB"),
                            dict(op="fx.set_param", **lowpass, value_display="12 kHz"))
        print("Display units", [p["parameter"]["display"] for p in tuned])
        assert [p["parameter"]["param_ref"] for p in tuned] == [
            knob["param_ref"] for knob in (gain, freq, attack, threshold, lowpass)]
        assert abs(tuned[3]["parameter"]["value_normalized"] - 10**(-18/20)/2) < .001
        await plan(dict(op="fx.set_param", **threshold, value_display="18 ms"), error="DISPLAY_UNIT_UNAVAILABLE")
        vol = dict(lane="volume", track_ref=track, start_ms=0, end_ms=2000)
        pan = dict(vol,lane="pan")
        eq = dict(lane="fx", start_ms=0, end_ms=2000, **gain)
        v = write(vol, [-6, -12, 0, -3], "db")
        p = write(pan, [-.5, 0, .5, .2], "pan")
        f = write(eq, ["-3 dB", "-12 dB", "0 dB", "-1 dB"], "display")
        await plan(write(vol, [20], "db"),error="ENVELOPE_VALUE_RANGE")
        await plan(write(vol, [0], "db", [2000]),error="INVALID_POINT")
        await plan(v, v, error="DUPLICATE_OPERATION")
        assert not (await read(eq))["points"]
        # Exercise compensation after creating a new FX envelope. A failed
        # transaction must not leave its dial under automation control.
        action = profile / "Scripts/MarineMCP/Read.lua"
        source = action.read_bytes()
        try:
            op = b"verified[i]=mutate(step)"
            assert source.count(op) == 1
            action.write_bytes(source.replace(op, op + b'\n    check(i<3,"FAULT")'))
            before = [await read(lane) for lane in (vol, pan, eq)]
            fault = await plan(v, p, f)
            reply = await call("changes_apply", "FAULT", plan_id=fault["plan_id"], idempotency_key="fault")
            assert reply["state"] == "rolled_back" and len(reply["restored_steps"]) == 3, reply
            for lane, old in zip((vol, pan, eq), before):
                reread = await read(lane)
                assert reread["target"] == old["target"] and reread["points"] == old["points"], (old,reread)
            await plan(dict(knob, value_display="-4 dB"))
            print("Failed third operation restored track and FX envelopes")
        finally:
            action.write_bytes(source)
        small = await apply("all", v, p, f)
        detail = await call("changes_status", idempotency_key="all", full=True)
        for lane, row, full in zip((vol, pan, eq), small, detail["verified"], strict=True):
            assert lane.items() <= row["target"].items() and row["active"]
            assert row["point_count"] == len(full["points"]) == 4 and "points" not in row
        original = [await read(lane) for lane in (vol, pan, eq)]
        for reply in original:
            assert reply["total"] == 4 and reply["target"]["active"]
            assert abs(reply["points"][2]["tension"] - .42) < 1e-5
        print("Track volume, pan, FX", [r["points"][1] for r in original])
        head = await read(vol, limit=2)
        assert (await read(vol, cursor=head["next_cursor"]))["points"] == original[0]["points"][2:]
        await plan(knob, error="PARAM_CONTROLLED")

        # Unrelated edits outside a pending plan survive the write.
        early = await plan(write(dict(vol,end_ms=500), [-7], "db", [0]))
        await apply("late", write(dict(vol,start_ms=1500), [-8], "db", [1500]))
        out = await call("changes_apply", plan_id=early["plan_id"], idempotency_key="early")
        assert out["state"] == "applied", out
        assert [round(pt["value"]) for pt in (await read(vol))["points"]] == [-7, -12, 0, -8]
        qa("undoBatch")
        qa("undoBatch")
        assert (await read(vol))["points"] == original[0]["points"]

        def clear(lane):
            return dict(lane, op="envelope.clear", start_ms=500, end_ms=1500)
        stale = await plan(write(vol, [-4, -8], "db", [500,1000]))
        await apply("clear", clear(vol), clear(pan), clear(eq))
        for lane in (vol, pan, eq):
            assert [pt["time_ms"] for pt in (await read(lane))["points"]] == [0,1500]
        await call("changes_apply", "PLAN_CHANGED", plan_id=stale["plan_id"], idempotency_key="stale")
        qa("undoBatch")
        for lane,old in zip((vol,pan,eq),original):
            assert (await read(lane))["points"] == old["points"]
        await apply("erase", *[dict(lane,op="envelope.clear") for lane in (vol,pan,eq)])
        for lane in (vol,pan,eq):
            assert (await read(lane))["points"] == []
        qa("undoBatch")
        qa("undoBatch")
        for lane in (vol,pan,eq):
            assert not (await read(lane))["points"]
        print("Boundary preservation, stale review, clear and one Undo OK")
    qa("auto")
    qa("save")
    qa("exit")
    assert proc.wait(timeout=8) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--scan-cache", type=Path)
    parser.add_argument("--langpack", type=Path, help="Test a local REAPER language pack in the isolated profile.")
    args = parser.parse_args()
    with host(args.reaper, args.dll or compile_host(), args.scan_cache, size=8, langpack=args.langpack) as values:
        asyncio.run(exercise(*values))
