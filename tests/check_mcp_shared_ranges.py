"""Explicit shared MIDI ranges through stdio, the Action and Render.lua. No DAW."""
import asyncio
from copy import deepcopy
import json
from math import isclose
from pathlib import Path
import struct
import sys

from jsonschema import Draft202012Validator as Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from check_mcp_note_audition import plan, preview, propose, setup_copy, write
from check_mcp_note_delta_ranges import phrase, stream, trial
from check_mcp_note_intent import APPLY, KEY, PLAN, submit
from check_mcp_relative_notes import (Memory, g, lua, operation, project, query, rejected,
                                      rename, server, timeline)
from check_mcp_trial_budget import Host, gain, plan as request


original = list(range(74, 91))
both = dict(shift_ms_range=[-12.5, 0], velocity_delta_range=[-8, 0])
values = dict(shift_ms=-12.5, velocity_delta=-8)


def shared(page):
    refs = [x["note_ref"] for x in reversed(page["notes"])]
    return operation(page, dict(note_refs=refs, shared_ranges=True, **both))


class Review(Memory):
    """Supply a local test identity and relay the actual encoded proposal to Lua."""
    def query(self, command, ref=None):
        if command == "project":
            return dict(super().query(command), read_only=False)
        if command.startswith("batch "):
            self.cmd = command[6:]
            reply = query("prepare " + self.cmd)
            if "\n" not in reply:
                return json.loads(reply)
            self.proof, body, _ = reply.split("\n", 2)
            return dict(json.loads(body), plan_id=PLAN)
        if command.startswith("propose "):
            _, plan_id, key, number, packed = command.split()
            assert (plan_id, key, number) == (PLAN, KEY, "1")
            verified = query(f"verify {self.proof} first,{packed} {self.cmd}")
            assert json.loads(verified)["state"] == "proposal_checked"
            self.body, result = propose(f"{self.proof} {packed} {self.cmd}")
            return dict(result, plan_id=PLAN, idempotency_key=KEY, round=1)
        if command == f"select {PLAN} {KEY} 1":
            return dict(json.loads(query("choose " + self.body)), plan_id=PLAN, idempotency_key=KEY)
        return super().query(command, ref)


async def stdio(light):
    entry = StdioServerParameters(command=sys.executable, args=[
        "-B", "-X", "utf8", str(Path(__file__).resolve()), "--model", str(int(light))])
    async with stdio_client(entry) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(tool, args, error=None):
            reply = await client.call_tool(tool, args)
            data = reply.structuredContent
            assert reply.isError == bool(error) and data.get("error") == error, data
            assert data == json.loads(reply.content[0].text)
            return data

        info = await call("marine_project_get", dict(full=True, definitions=["scope", "item.edit_notes"]))
        assert "midi.shared_ranges" in info["features"]
        assert "shared_ranges" in info["definitions"]["scope"]["description"]
        definition = Validator(info["definitions"]["item.edit_notes"])
        page = await call("marine_timeline_get", timeline)
        change = shared(page)
        definition.validate(change)
        row, = change["edits"]
        refs = row["note_refs"]
        for bad in (dict(row, shared_ranges=1), dict(row, note_refs=refs[:1]),
                    dict(note_ref=refs[0], shared_ranges=True, **both),
                    dict(note_refs=refs, shared_ranges=True, velocity=80)):
            op = operation(page, bad)
            assert not definition.is_valid(op)
            result = await call(server.PREVIEW, request(op), "INVALID_ARGUMENTS")
            assert result["path"] == ["operations", 0, "edits", 0, "shared_ranges"]
        old = operation(page, dict(note_refs=refs, **both))
        refused = await call(server.PREVIEW, request(old), "TOO_MANY_RANGES")
        assert refused["trial_budget"]["requested"] == 34 and refused["writes_performed"] == 0
        viewed = await call(server.PREVIEW, request(change))
        assert viewed["trial_budget"] == dict(requested=2, remaining=30, limit=32,
                                               source="scope.ranges", by_operation=[2])
        for ref in (refs[0], refs[-1]):
            bad = submit(dict(values, notes={ref: dict(velocity_delta=-4)}))
            problem = await call(APPLY, bad, "BAD_VALUES")
            assert problem["proposal_only"] and problem["path"][-2:] == [ref, "velocity_delta"]
        candidate = await call(APPLY, submit(values))
        assert candidate["state"] == "candidate" and await call("marine_timeline_get", timeline) == page
        selected = await call(APPLY, dict(plan_id=PLAN, idempotency_key=KEY, select_round=1))
        assert selected["state"] == "applied" and selected["scope"] == candidate["scope"]
        after = await call("marine_timeline_get", timeline)
        assert [n["velocity"] for n in after["notes"]] == [v-8 for v in original]
        print("MCP stdio", info["catalog_mode"], "schema, named proposal, selection and readback OK")


def rounds(render):
    page = phrase(original)
    op = shared(page)
    cmd, proof, approved = plan(op, options=write)
    assert "17 颗音" in approved["confirmation_text"] and approved["confirmation_text"].count("共用") == 2
    assert [r["unit"] for r in approved["scope"]["ranges"]] == ["shift_ms", "velocity_delta"]
    heard = []
    for ms, delta, pulses in ((-12.5, -8, -24), (-6.25, -4, -12), (0, 0, 0)):
        body, candidate = trial(proof, cmd, [ms, delta])
        assert g.blocks == g.sets == 0 and g.physical() == stream(original)
        shift, level = candidate["scope"]["ranges"]
        assert [shift["value"], level["value"]] == [ms, delta]
        for row in (shift, level):
            assert "note_ref" not in row and [n["note_ref"] for n in row["notes"]] == op["edits"][0]["note_refs"]
        for i, old in enumerate(reversed(page["notes"])):
            a, b = shift["notes"][i], level["notes"][i]
            assert a["edit_index"] == b["edit_index"] == i+1
            assert a["source_start_ppq"] == old["start_ppq"] and a["start_ppq"] == old["start_ppq"]+pulses
            assert a["end_ppq"] == old["end_ppq"]+pulses and isclose(a["actual_shift_ms"], ms)
            assert b["source_velocity"] == old["velocity"] and b["actual_velocity_delta"] == delta
            assert b["actual_velocity"] == old["velocity"]+delta
        expected = stream([v+delta for v in original], pulses)
        state = "applied" if pulses else "already_satisfied"
        copy = render(project[2:]+" 0 trial "+body, lua.table(controls=lua.table()))
        assert copy.state == state and g.physical() == expected
        heard.append((body, candidate["scope"], expected, state))
        phrase(original)
    for body, scope, expected, state in heard:
        result = json.loads(query("choose " + body))
        assert result["state"] == state and result["scope"] == scope
        assert g.physical() == expected and g.blocks == g.sets == int(state == "applied")
        phrase(original)
    print("17 notes, three independent rounds, byte-exact worker, earlier choice and no-op OK")


def exceptions():
    page = phrase(original+[100])
    refs = [n["note_ref"] for n in page["notes"]]
    first = dict(note_refs=refs[:8], shared_ranges=True, **both)
    second = dict(first, note_refs=refs[8:16])
    one = dict(note_ref=refs[16], shift_ms=-12.5, velocity_delta_range=[-8, 0])
    fixed = dict(note_ref=refs[17], **values)
    op = operation(page, first, second, one, fixed)
    host = Host(True)
    viewed = server.invoke(host, server.PREVIEW, request(op))
    assert viewed["trial_budget"]["by_operation"] == [5]
    named = dict(values, slots={"4": -2}, notes={refs[16]: dict(velocity_delta=-3)})
    assert server.invoke(host, APPLY, submit(named))["state"] == "candidate"
    flat = [-12.5, -8, -12.5, -2, -3]
    assert host.sent[-1].endswith(server.packed(flat))
    for bad in (dict(velocity_delta=-6), dict(values, slots={"5": -4}), dict(values, slots={"7": 0})):
        assert server.invoke(host, APPLY, submit(bad))["error"] == "BAD_VALUES"
    for field, value in (("note_ref", refs[0]), ("edit_index", 1)):
        forged = deepcopy(host.raw)
        forged["scope"]["ranges"][0]["notes"][-1][field] = value
        assert server._index_note_plan(Host(True), request(op), forged) is None
    cmd, proof, _ = plan(op, options=write)
    body, candidate = trial(proof, cmd, flat)
    assert len(candidate["scope"]["fixed_note_results"]) == 1
    assert json.loads(query("choose "+body))["state"] == "applied"
    assert g.physical() == stream([v-8 for v in original[:8]]+[v-2 for v in original[8:16]]+[87, 92], -24)

    page = phrase(original+[100])
    other = dict(note_refs=refs[:15], **both)
    pair = dict(first, note_refs=refs[16:])
    for writable in (False, True):
        for extras in ([], [dict(note_ref=refs[15], velocity_range=[40, 90])]):
            op = operation(page, other, *extras, pair)
            result = server.invoke(Host(writable), server.PREVIEW, request(op))
            assert result["trial_budget"]["requested"] == 32 + len(extras)
            if extras:
                assert result["error"] == "TOO_MANY_RANGES"
                assert result["trial_budget"]["first_excess"]["target_path"] == ["operations", 0, "edits", 2, "note_refs"]
            else:
                assert result["state"] == "previewed"
    print("Equal but separate ranges, named exceptions, fixed fields, mismatched receipts and 32/33 slots OK")


def companions():
    lua.execute("""
        local get=reaper.GetMediaTrackInfo_Value
        function reaper.GetMediaTrackInfo_Value(t,k)
          if k=="I_NCHAN" then return 2 end
          return get(t,k)
        end
        function reaper.GetTrackEnvelopeByChunkName() end
    """)
    page = phrase(original)
    refs = [n["note_ref"] for n in page["notes"]]
    op = operation(page, dict(note_refs=refs[:8], shared_ranges=True, shift_ms=-12.5, velocity_range=[60, 80]),
                   dict(note_refs=refs[8:], shared_ranges=True, shift_ms_range=[-12.5, 0], velocity_delta=-2))
    host = Host(True)
    assert server.invoke(host, server.PREVIEW, request(gain, op))["trial_budget"]["by_operation"] == [1, 2]
    assert server.invoke(host, APPLY, submit(dict(slots={"1": 0}, velocity=63, shift_ms=-12.5)))["state"] == "candidate"
    assert host.sent[-1].endswith(server.packed([0, 63, -12.5]))
    cmd, proof, _ = plan(gain, op, options=write)
    body, candidate = trial(proof, cmd, [0, 63, -12.5])
    _, level, shift = candidate["scope"]["ranges"]
    assert all(n["shift_ms"] == -12.5 and n["actual_velocity"] == 63 for n in level["notes"])
    assert all(n["velocity_delta"] == n["actual_velocity_delta"] == -2 for n in shift["notes"])
    assert json.loads(query("choose "+body))["state"] == "applied"
    assert g.physical() == stream([63]*8+[v-2 for v in original[8:]], -24)
    print("Mixed fader, shared absolute velocity and shift with opposite fixed companions OK")


def safety():
    page = phrase(original)
    op = shared(page)
    cmd, proof, _ = plan(op, options=write)
    base, records = cmd.split(",vary,g")
    a, b = records[:41], records[41:]
    for bad in (a+b[:-1], a+a, b+a, a+b.replace("0011d", "0010d"), a.replace("0011s", "0000s"),
                a.replace("0011s", "0012s"), a.replace("0011s", "0001s"), a+b.replace("0001", "0002", 1)):
        rejected("batch "+base+",vary,g"+bad, "INVALID_RANGE")
    for proposal, code in (([-13, -8], "SCOPE_EXCEEDED"), ([-6, 1], "SCOPE_EXCEEDED"),
                           ([-6, -1.5], "BAD_VALUES"), ([-6], "BAD_VALUES"), ([-6, -1, 0], "BAD_VALUES")):
        rejected(f"trial {proof} {server.packed(proposal)} {cmd}", code)
    body, _ = trial(proof, cmd, [-6, -4])
    rejected("choose "+body.replace(server.packed([-6, -4]), server.packed([-6.01, -4])), "PLAN_CHANGED")
    ids = op["edits"][0]["note_refs"]
    swapped = operation(page, dict(op["edits"][0], note_refs=ids[::-1]))
    other = preview([swapped], write)["command"][6:]
    rejected("choose "+body.replace(cmd, other), "PLAN_CHANGED")
    g.remap = True
    rejected("choose "+body, "PLAN_CHANGED")
    phrase(original[:-1]+[91])
    rejected("choose "+body, "STALE_NOTE")
    page = phrase([8]+original[1:])
    refusal = server.invoke(Host(True), server.PREVIEW, request(shared(page)))
    assert refusal["error"] == "INVALID_VELOCITY" and refusal["edit_index"] == 17
    assert refusal["note_ref"] == page["notes"][0]["note_ref"] and g.blocks == g.sets == 0
    for fault, state in (("rename", "rolled_back"), ("armed", "partial")):
        phrase(original)
        cmd, proof, _ = plan(op, rename, options=write)
        body, _ = trial(proof, cmd, [-6, -4])
        g.fault = fault
        result = json.loads(query("choose "+body))
        assert result["state"] == state and result["failed_step"] == 2
        for row in result["scope"]["ranges"]:
            assert all(not any(k.startswith("actual_") for k in member) for member in row["notes"])
        assert g.physical() == (stream(original) if fault == "rename" else stream([v-4 for v in original], -12))
    print("Malformed spans, bounds, proposal shape, proof, stale last member, rollback and automation OK")


def reply_limit():
    for n in (1000, 2000):
        events = [(180+i+off, 3, status, 60+i%16, vel)
                  for i in range(n) for off, status, vel in ((0, 147, 80), (1, 131, 42))]
        previous, raw = 0, bytearray()
        for at, flags, status, pitch, vel in sorted(events)+[(5760, 0, 176, 123, 0)]:
            raw.extend(struct.pack("<iBIBBB", at-previous, flags, 3, status, pitch, vel))
            previous = at
        g.seed(960, raw.hex())
        page = server.invoke(Memory(), "marine_timeline_get", dict(timeline, limit=1))
        prefix = "n"+page["item"]["note_snapshot"][1:]+"_"
        refs = [prefix+f"{180+i:08x}03{60+i%16:02x}" for i in range(n)]
        op = operation(page, dict(shared_ranges=True, note_refs=refs, **both))
        if n == 1000:
            cmd, proof, _ = plan(op, options=write)
            body, _ = trial(proof, cmd, [-6, -4])
            reply = query("choose "+body)
            assert len(reply.encode()) < 512*1024 and json.loads(reply)["state"] == "applied"
            print(n, "notes, selected receipt bytes", len(reply.encode()))
        else:
            for writable in (False, True):
                refusal = server.invoke(Host(writable), server.PREVIEW, request(op))
                assert refusal["error"] == "RESULT_TOO_LARGE" and refusal["details"]["resource"] == "shared_note_results"
                assert "plan_id" not in refusal and g.blocks == g.sets == 0
            print(n, "notes refused before approval to keep the full receipt within 512 KiB")


if __name__ == "__main__":
    worker = setup_copy()
    if "--model" in sys.argv:
        phrase(original)
        server.Bridge = lambda profile: Review()
        asyncio.run(server.run(Path(), bool(int(sys.argv[-1]))))
    else:
        rounds(worker)
        exceptions()
        companions()
        safety()
        reply_limit()
        for light in (False, True):
            asyncio.run(stdio(light))
