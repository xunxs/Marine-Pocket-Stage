"""Ranged MIDI intent and reference diagnostics. Uses the assembled Action, no running host."""
import json
import struct
from copy import deepcopy

from jsonschema import Draft202012Validator as Validator

from check_mcp_note_audition import setup_copy, write
from check_mcp_relative_notes import (Memory, g, item, operation, packet, patch, project, query,
                                      schema as preview_schema, seed, server, timeline, wire)


PLAN, KEY = "plan_" + "a"*32, "intent"
APPLY, TIMELINE = "marine_changes_apply", "marine_timeline_get"


class PreviewHost(Memory):
    def __init__(self):
        self.sent = []

    def query(self, command, ref=None):
        if command.startswith("batch "):
            assert ref == project
            reply = query("prepare " + command.removeprefix("batch "))
            assert "\n" in reply, reply
            data = json.loads(reply.split("\n", 2)[1])
            return dict(data, plan_id=PLAN)
        if command.startswith("propose "):
            self.sent.append(command)
            return dict(plan_id=PLAN, idempotency_key=KEY, state="candidate", writes_performed=0)
        return super().query(command, ref)


def submit(values):
    return dict(plan_id=PLAN, idempotency_key=KEY, proposal=dict(round=1, values=values))


def plans():
    setup_copy()
    page = seed(neighbor=3410)
    a, b = [n["note_ref"] for n in page["notes"]]
    edits = [dict(note_ref=k, shift_ms_range=[-25, 30], velocity_range=[45, 100]) for k in (b, a)]
    args = dict(operations=[operation(page, *edits)], scope=write, project_ref=project)
    host = PreviewHost()
    viewed = server.invoke(host, server.PREVIEW, args)
    assert [r["note_ref"] for r in viewed["scope"]["ranges"]] == [b, b, a, a]
    by_note = {a: dict(velocity=61, shift_ms=4), b: dict(velocity=83, shift_ms=-15.25)}
    group = dict(shift_ms=-15.25, velocity=83, notes={a: by_note[a]})
    flat = [-15.25, 83, 4, 61]
    full_schema = Validator(next(t.inputSchema for t in server.catalog_for(True) if t.name == APPLY))
    detailed = Validator(server.definition("scope")["$defs"]["proposal_values"])
    for light in (False, True):
        schema = Validator(next(t.inputSchema for t in server.catalog_for(True, light) if t.name == APPLY))
        for value in (group, dict(notes=by_note), flat):
            schema.validate(submit(value))
            detailed.validate(value)
            assert server.invoke(host, APPLY, submit(value))["state"] == "candidate"
            assert host.sent[-1] == f"propose {PLAN} {KEY} 1 {server.packed(flat)}"
        for value in (dict(shift_ms=True), dict(velocity=94.5), dict(notes={"unknown": dict(velocity=2)}),
                      dict(notes={a: {}}), dict(velocity_delta=127), dict(unused=0), dict(slots={"0": 5})):
            assert not detailed.is_valid(value)
            assert not full_schema.is_valid(submit(value))
            err = next(full_schema.iter_errors(submit(value)))
            problem = server._argument_error(APPLY, submit(value), err)
            assert problem["error"] == "INVALID_ARGUMENTS" and problem["path"][:2] == ["proposal", "values"]
    sent = len(host.sent)
    foreign = "n" + "0"*16 + "_00000000000a"
    for bad in (dict(shift_ms=5), dict(notes={a: by_note[a]}), dict(group, velocity_delta=-1),
                dict(group, slots={"1": 5}), dict(group, notes={foreign: by_note[b]}),
                dict(notes=by_note, velocity=88)):
        problem = server.invoke(host, APPLY, submit(bad))
        assert problem["writes_performed"] == 0 and problem["proposal_only"] and problem["path"]
        assert len(host.sent) == sent
    assert server.invoke(PreviewHost(), APPLY, submit(group))["error"] == "BAD_VALUES"
    assert server.invoke(PreviewHost(), APPLY, submit(flat))["state"] == "candidate"

    # A mismatched preview cannot turn a named value into an address.
    for bad in ("note_ref", "edit_index", "operation_index", "unit", "slot", "max"):
        corrupt = deepcopy(viewed)
        corrupt["scope"]["ranges"][0][bad] = "bad"
        corrupt["project_ref"] = project
        test = PreviewHost()
        server._index_note_plan(test, args, corrupt)
        assert server.invoke(test, APPLY, submit(group))["error"] == "BAD_VALUES"
        assert not test.sent
    # Mixed FX, fader and note units keep their absolute slot numbers.
    preview = deepcopy(viewed)
    preview["project_ref"] = project
    preview["scope"]["ranges"] += [
        dict(operation_index=2, unit="delta_db", slot=5, min=-5, max=1),
        dict(operation_index=3, unit="normalized", slot=6, min=0, max=1)]
    args["operations"] += [dict(op="track.set_gain", delta_db_range=[-5, 1]),
                           dict(op="fx.set_param", range_normalized=[0, 1])]
    mixed = PreviewHost()
    server._index_note_plan(mixed, args, preview)
    assert server.invoke(mixed, APPLY, submit(group))["path"][-1] == "5"
    server.invoke(mixed, APPLY, submit(dict(group, slots={"6": .6, "5": -2})))
    assert mixed.sent[-1].endswith(server.packed([*flat, -2, .6]))
    print("Group, note overrides, arrays, mixed slots, invalid arguments and client boundaries OK")


def shared_edits():
    page = seed(neighbor=3410)
    refs = [n["note_ref"] for n in reversed(page["notes"])]
    update = dict(shift_ms=-12.5, velocity_delta=-6)
    ranges = dict(shift_ms_range=[-25, 5], velocity_delta_range=[-12, 0])
    for change in (update, ranges, dict(remove=True), dict(muted=True)):
        row = dict(note_refs=refs, **change)
        many = operation(page, row)
        single = operation(page, *(dict(note_ref=n, **change) for n in refs))
        Validator(server.definition("item.edit_notes")).validate(many)
        if change != ranges:
            assert wire(many) == wire(single)
    host = PreviewHost()
    def preview(edit):
        args = dict(project_ref=project, operations=[operation(page, edit)], scope=write)
        preview_schema.validate(args)
        return server.invoke(host, server.PREVIEW, args)

    row = dict(note_refs=refs, **ranges)
    viewed = preview(row)
    assert [r["edit_index"] for r in viewed["scope"]["ranges"]] == [1, 1, 2, 2]
    assert [r["note_ref"] for r in viewed["scope"]["ranges"]] == [refs[0]]*2 + [refs[1]]*2
    server.invoke(host, APPLY, submit(dict(update, notes={refs[0]: dict(velocity_delta=-3)})))
    assert host.sent[-1].endswith(server.packed([-12.5, -3, -12.5, -6]))
    other = "n" + "0"*16 + "_00000000000a"
    stale = preview(dict(row, note_refs=[refs[0], other]))
    assert stale["error"] == "STALE_NOTE" and stale["path"][-2:] == ["note_refs", 1]
    for bad in (dict(row, note_ref=refs[0]), dict(row, note_refs=[]), dict(note_refs=refs),
                dict(row, note_refs=refs*2), dict(row, remove=True), dict(row, insert=True)):
        assert not Validator(server.definition("item.edit_notes")).is_valid(operation(page, bad))
    large = operation(page, *[dict(note_refs=refs, **update)]*4097)
    assert server.invoke(host, server.PREVIEW, dict(project_ref=project, operations=[large]))["error"] == "MIDI_BATCH_TOO_LARGE"
    print("Shared fields expand to the original wire, retain reference order, path and batch limits OK")


def changes():
    host = Memory()
    original = packet(960, 2640, 120)

    def reset(data, ev="e", other=""):
        g.seed(960, data)
        g.version = f"\n{ev} 100 93 3c 50\n{ev} 120 83 3c 2a\n" + other

    reset(original)
    first = server.invoke(host, TIMELINE, timeline)
    assert "_note_stamp" not in first["item"]
    op = patch(first, velocity_delta=-9)
    args = dict(project_ref=project, operations=[op])
    raw = bytearray.fromhex(original)
    pos = 0
    while pos < len(raw):
        _, flags, size = struct.unpack_from("<iBI", raw, pos)
        if raw[pos + 9] in (0x93, 0x83):
            raw[pos+4] = flags & ~1
        pos += 9 + size
    reset(raw.hex(), "E")
    for full in (False, True):
        rejected = server.invoke(host, server.PREVIEW, dict(args, full=full))
        assert rejected["error"] == "ITEM_CHANGED" and rejected["writes_performed"] == 0, rejected
        assert rejected["details"] == dict(selection_only_changed=True, content_changed=False,
                                           compared="item_at_refusal"), rejected
        assert "_note_check" not in rejected and g.sets == g.blocks == 0
        extra = dict(op="item.edit", item_ref=item[:-1]+"4", item_version="0"*16, muted=True)
        batch = dict(args, operations=[op, extra])
        refused = server.invoke(host, server.PREVIEW, batch)
        assert refused["operation_index"] == 1 and refused["error"] == "ITEM_CHANGED"
        assert "view=selected_notes" in server._preview_guidance(refused, batch)["next_step"]
    later = server.invoke(host, TIMELINE, timeline)
    mixed = operation(later, op["edits"][0])
    refused = server.invoke(host, server.PREVIEW, dict(args, operations=[mixed]))
    assert refused["error"] == "STALE_NOTE" and refused["details"]["selection_only_changed"], refused
    assert refused["details"]["compared"] == "two_reads"
    assert "selected_notes" in server._error_next_step(refused)["next_step"]
    grouped = operation(later, dict(note_refs=[op["edits"][0]["note_ref"]], velocity_delta=-5))
    refused = server.invoke(host, server.PREVIEW, dict(args, operations=[grouped]))
    assert refused["details"]["selection_only_changed"] and refused["path"][-2:] == ["note_refs", 0]
    assert "details" not in server.invoke(Memory(), server.PREVIEW, args)
    for data, ev, other, code in (
            (packet(960, 2640, 120, velocity=78), "e", "", "STALE_NOTE"),
            (raw.hex().replace("933c50", "933c4f"), "E", "", "ITEM_CHANGED"),
            (raw.hex(), "E", "NAME changed", "ITEM_CHANGED"),
            (raw.hex().replace("1003000000b10b40", "1103000000b10b40"), "E", "", "ITEM_CHANGED")):
        reset(data, ev, other)
        error = server.invoke(host, server.PREVIEW, args)
        assert error["error"] == code and not error["details"]["selection_only_changed"], error
        assert error["details"]["content_changed"] and not g.blocks and not g.sets
    reset(raw.hex(), "E", "x" * 524288)
    limited = server.invoke(host, server.PREVIEW, args)
    assert limited["error"] == "ITEM_CHANGED" and "details" not in limited
    print("Selection-only, changed data, mixed references, CC flags, no history and evidence budget OK")


if __name__ == "__main__":
    plans()
    shared_edits()
    changes()
