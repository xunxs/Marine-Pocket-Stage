"""Real host: independently match each nested envelope to the approved FX GUID."""
import argparse
import asyncio
from pathlib import Path
from typing import NamedTuple
from uuid import UUID

from check_mcp import host, compile_host
from check_mcp_writes import decide, reviewed_client


class Node(NamedTuple):
    address: str
    ident: str
    dial: str
    modulation: tuple
    mapping: str
    lane: str
    points: tuple


def inspect(qa, phase):
    raw = qa("a1 inspect")
    print(phase, raw)
    top, other, volume, undo, redo, *children = raw.split("|")
    nodes = {}
    for child in children:
        guid, address, ident, dial, mod, lfo, acs, link, mapping, lane, *points = child.split(",")
        nodes[UUID(guid).hex.upper()] = Node(address, ident, dial, (mod, lfo, acs, link), mapping, lane, tuple(points))
    assert len(nodes) == 3 and float(volume) == .625
    return (int(top), int(other)), undo, redo, nodes


async def exercise(profile, qa, proc):
    qa("review")
    async with reviewed_client(profile) as call:
        for mode in ("setup", "nested", "existing"):
            await check_layout(profile, qa, proc, call, mode)
    qa("save")
    qa("exit")
    assert proc.wait(timeout=8) == 0


async def check_layout(profile, qa, proc, call, mode):
    qa("a1 " + mode)
    existing = mode == "existing"
    ref = (await call("project_get"))["project_ref"]
    rows = (await call("tracks_list", project_ref=ref, fields=["track_ref"]))["tracks"]
    track = rows[5]["track_ref"]
    before, manual, _, initial = inspect(qa, mode)
    assert before == (3 if existing else 1, 0) and manual == "A1 manual volume"
    target = list(initial)[2]
    for guid, node in initial.items():
        if existing and guid == target:
            assert node.lane == "envelope" and node.points == ("0:0.5:0:0", "0.5:0.75:0:0")
        else:
            assert node.mapping == "-" and node.lane == "none"
    fx = (await call("fx_list", project_ref=ref, track_refs=[track]))["tracks"][0]["fx"]
    fx_ref, = [row["fx_ref"] for row in fx if row["fx_ref"].endswith(target)]
    params = (await call("fx_list", project_ref=ref, fx_ref=fx_ref))["tracks"][0]["fx"][0]["parameters"]
    param = params[0]
    assert param["name"] == "Threshold" and (existing or not param.get("blocked_reason"))
    write = dict(op="envelope.write", fx_ref=fx_ref, param_ref=param["param_ref"], lane="fx",
                 start_ms=0, end_ms=500, unit="fx_raw", points=[dict(time_ms=0, value=.25, shape="linear")])
    add = dict(op="fx.add", track_ref=track, plugin="ReaEQ")

    async def submit(key, ops, error=None, during=None):
        key = mode + "_" + key
        preview = await call("changes_preview", project_ref=ref, operations=ops)
        assert preview["state"] == "previewed"
        pending = await call("changes_apply", plan_id=preview["plan_id"], idempotency_key=key)
        assert pending["state"] == "awaiting_confirmation"
        if during:
            during()
        decide(proc)
        result = await call("changes_status", error, idempotency_key=key, full=True)
        if error:
            print(key, error, {k: result.get(k) for k in
                               ("state", "failed_step", "writes_performed", "restored_steps", "remaining_steps")})
            return result
        assert result["state"] == "applied", result
        receipt, = [v for v in result["verified"] if v["op"] == "envelope.write"]
        assert receipt["target"]["fx_ref"] == fx_ref and receipt["target"]["param_ref"] == param["param_ref"]
        print(key, "previewed -> ASK ->", result["state"], "target", UUID(target), "points", receipt["points"])
        assert receipt["points"][0]["value"] == .25

    cases = [("writefirst", [write, add]), ("addfirst", [add, write])]
    if mode == "setup":
        cases.insert(0, ("alone", [write]))
        other_add = dict(add, track_ref=rows[6]["track_ref"])
        cases.append(("cross", [other_add, write]))
        cases.append(("cross_writefirst", [write, other_add]))
        cases.append(("sandwich", [add, write, add]))

    def check_nodes(nodes):
        assert nodes.keys() == initial.keys()
        for guid, node in nodes.items():
            old = initial[guid]
            if guid == target:
                assert node.ident == old.ident and node.lane == "envelope"
                if not existing:
                    assert node.mapping == ("0/0" if mode == "nested" else "0")
                    assert node.modulation == old.modulation
                assert node.points == ("0:0.25:0:0", *old.points[1:])
                # At the first read the dial may still show the original value
                # until REAPER evaluates the active lane at the edit cursor.
                assert node.dial in (old.dial, "0.25")
            else:
                assert node == old._replace(address=node.address), ("unexpected change to unapproved FX", guid, node)

    for key, ops in cases:
        await submit(key, ops)
        counts_after, label_after, _, actual = inspect(qa, key)
        assert counts_after == (before[0] + ops.count(add), int(key in ("cross", "cross_writefirst")))
        assert label_after.startswith("MARINE MCP")
        check_nodes(actual)
        if key == "addfirst" and not existing:
            # A host-created container mapping stays protected on a new request.
            state = qa("state")
            rejection = await call("changes_preview", "PARAM_CONTROLLED", project_ref=ref, operations=ops)
            assert rejection["writes_performed"] == 0 and state == qa("state")
            check_nodes(inspect(qa, "mapped-rejected")[3])
        qa("undoBatch")
        counts, undo, _, restored = inspect(qa, "undo")
        assert (counts, undo, restored) == (before, manual, initial)
        assert qa("a1 checkManual") == "ok"
        assert inspect(qa, "manual 0.625 -> 1 -> 0.625") == (before, manual, label_after, initial)
        qa("a1 redo")
        redo_counts, redo_label, _, redone = inspect(qa, "redo")
        assert (redo_counts, redo_label) == (counts_after, label_after)
        check_nodes(redone)
        assert redone[target]._replace(dial=actual[target].dial) == actual[target]
        qa("undoBatch")
        assert inspect(qa, "reset")[3] == initial

    if mode == "setup":
        saved = []

        def edit():
            qa("a1 external")
            saved.append(qa("state"))

        result = await submit("conflict", [add, write], "PLAN_CHANGED", edit)
        assert result["state"] == "rejected" and result["writes_performed"] == 0
        assert saved == [qa("state")]
        counts, undo, _, current = inspect(qa, "manual-preserved")
        assert counts == before and undo == "A1 external dial" and current[target].dial == "0.875"
        assert current == {**initial, target: initial[target]._replace(dial="0.875")}
        qa("a1 undoExternal")
        assert inspect(qa, "restored")[3] == initial

    # Only patch the private QA copy of the assembled Action.
    path = profile / "Scripts/MarineMCP/Read.lua"
    source = path.read_bytes()
    marker = b"verified[i]=mutate(step)"
    assert source.count(marker) == 1

    async def injected(key, ops, code, error):
        try:
            path.write_bytes(source.replace(marker, marker + b'\n    ' + code))
            return await submit(key, ops, error)
        finally:
            path.write_bytes(source)

    if mode == "setup":
        # Simulate an intervening edit after the commit planner has finished.
        changed = await injected("stale", [add, write], b'''if i==1 then
          local t=step.dst.t
          local ok,idx=r.TrackFX_GetNamedConfigParm(t,0,"container_item.2")
          assert(ok and r.TrackFX_SetParam(t,tonumber(idx),0,.875))
          assert(r.TrackFX_EndParamEdit(t,tonumber(idx),0))
        end''', "PLAN_CHANGED")
        assert changed["state"] == "rolled_back" and changed["restored_steps"] == [1]
        counts, _, _, preserved = inspect(qa, "mid-batch-edit")
        assert counts == before and preserved == {**initial, target: initial[target]._replace(dial="0.875")}
        qa("undoBatch")
        assert inspect(qa, "mid-batch-undo")[3] == initial

        # A later edit must fail final readback and must not be erased by cleanup.
        changed = await injected("late", [write, add], b'''if i==2 then
          assert(r.SetEnvelopePoint(steps[1].x.env,0,0,.375,0,0,false,false))
        end''', "ENVELOPE_READBACK_FAILED")
        assert changed["state"] == "partial" and changed["remaining_steps"] == [1]
        assert changed["failed_step"] == 1 and changed["restored_steps"] == [2]
        counts, _, _, preserved = inspect(qa, "late-edit")
        assert counts == before and preserved[target].points == ("0:0.375:0:0",)
        assert all(preserved[g] == initial[g] for g in initial if g != target)
        qa("undoBatch")
        assert inspect(qa, "late-undo")[3] == initial

        # Re-enumerate by host address independently of the planner. An append
        # on a different track must not disable final or pre-rollback checks.
        for key, dest, outside in (("outside", add, True), ("cross_outside", other_add, True),
                                   ("cross_late", other_add, False)):
            code = b'''if i==2 then
              local t=r.GetTrack(0,5)
              local ok,a=r.TrackFX_GetNamedConfigParm(t,0,"container_item.2")
              local idx=assert(tonumber(a))
              assert(ok and r.TrackFX_GetFXGUID(t,idx):gsub("[{}%-]","")=="TARGET")
              local e=assert(r.GetFXEnvelope(t,idx,0,false))
              local got,time,value=r.GetEnvelopePoint(e,0)
              assert(got and time==0 and value==.25 and r.CountEnvelopePoints(e)==1)
            '''.replace(b"TARGET", target.encode())
            if outside:
                code += b'''assert(r.InsertEnvelopePoint(e,.75,.3125,0,0,false,false))
                  local a,t0,v0=r.GetEnvelopePoint(e,0)
                  local b,t1,v1=r.GetEnvelopePoint(e,1)
                  assert(r.CountEnvelopePoints(e)==2 and a and t0==0 and v0==.25 and b and t1==.75 and v1==.3125)
                  check(false,"G1_FAULT")
                end'''
                error, failed, points = "G1_FAULT", 2, ("0:0.25:0:0", "0.75:0.3125:0:0")
            else:
                code += b'''assert(r.SetEnvelopePoint(e,0,0,.375,0,0,false,false))
                  local a,t0,v0=r.GetEnvelopePoint(e,0)
                  assert(a and t0==0 and v0==.375)
                end'''
                error, failed, points = "ENVELOPE_READBACK_FAILED", 1, ("0:0.375:0:0",)
            result = await injected(key, [write, dest], code, error)
            assert result["state"] == "partial" and result["failed_step"] == failed
            assert result["restored_steps"] == [2] and result["remaining_steps"] == [1]
            assert result["verified"][0]["target"]["fx_ref"] == fx_ref
            for phase in ("post", "redo"):
                if phase == "redo":
                    qa("a1 redo")
                counts, label, _, nodes = inspect(qa, key + "-" + phase)
                assert counts == before and label == result["undo_label"]
                expected = initial[target]._replace(mapping="0", lane="envelope", points=points)
                assert nodes[target].dial in (expected.dial, points[0].split(":")[1])
                assert nodes == {**initial, target: expected._replace(dial=nodes[target].dial)}
                qa("undoBatch")
                assert inspect(qa, key + "-undo") == (before, manual, label, initial)

    if existing:
        # The non-creating lookup can hide the original handle after its last
        # point is cleared. Its exact rollback must still restore both points.
        clear = dict(op="envelope.clear", lane="fx", fx_ref=fx_ref, param_ref=param["param_ref"],
                     start_ms=0, end_ms=1000)
        other = dict(add, track_ref=rows[6]["track_ref"])
        erased = await injected("erase", [clear, other], b'check(i<2,"FAULT")', "FAULT")
        assert erased["state"] == "rolled_back" and erased["restored_steps"] == [2, 1]
        assert erased["failed_step"] == 2 and erased["remaining_steps"] == []
        counts, _, _, restored = inspect(qa, "erase-restored")
        assert (counts, restored) == (before, initial)

    fault = await injected("fault", [add, write, add], b'check(i<3,"FAULT")', "FAULT")
    counts, _, _, restored = inspect(qa, "fault")
    assert counts == before and fault["failed_step"] == 3
    assert restored.keys() == initial.keys()
    for guid in restored:
        if guid != target:
            assert restored[guid] == initial[guid]
    if restored == initial:
        assert fault["state"] == "rolled_back" and fault["restored_steps"] == [3, 2, 1]
    else:
        assert not existing and fault["state"] == "partial" and fault["remaining_steps"] == [2]
        assert fault["restored_steps"] == [3, 1]
        assert restored[target].mapping != "-"
        assert restored[target].mapping == ("0/0" if mode == "nested" else "0")
        assert restored[target]._replace(mapping="-") == initial[target]
        qa("undoBatch")
        counts, undo, _, restored = inspect(qa, "partial-undo")
        assert (counts, undo, restored) == (before, manual, initial)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path)
    args = parser.parse_args()
    with host(args.reaper, args.dll or compile_host(), None, size=8) as values:
        asyncio.run(exercise(*values))
