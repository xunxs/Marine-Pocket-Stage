"""Relative velocity trials, audible-round identity and bounded note feedback. No DAW."""
import json
from math import isclose, nextafter
import struct

from jsonschema import Draft202012Validator as Validator

from check_mcp_note_audition import plan, preview, propose, setup_copy, write
from check_mcp_relative_notes import (Capture, Memory, g, lua, operation, packet, patch, project,
                                      query, rejected, rename, schema, seed, server, timeline, track)


def stream(velocities, shift=0):
    # Include native flags, nonzero releases, CC+CCBZ and a pitch bend. Compare
    # the complete source after each trial, independent of the public response.
    events = [(0, 16, "b10b40"), (0, 0, "ff0f4343425a200000000000"), (79, 0, "e34b41")]
    for i, velocity in enumerate(velocities):
        at, pitch, flags = 240+80*i+shift, 60+i % 12, 1+2*(i % 2)
        events += [(at, flags, f"93{pitch:02x}{velocity:02x}"), (at+33, flags, f"83{pitch:02x}2a")]
    events.append((5760, 0, "b07b00"))
    raw, previous = bytearray(), 0
    for at, flags, msg in events:
        raw.extend(struct.pack("<iBI", at-previous, flags, len(msg)//2) + bytes.fromhex(msg))
        previous = at
    return raw.hex()


def phrase(velocities):
    g.seed(960, stream(velocities))
    page = server.invoke(Memory(), "marine_timeline_get", dict(timeline, limit=128))
    assert [n["velocity"] for n in page["notes"]] == velocities
    return page


def group(page, **fields):
    return operation(page, *(dict(note_ref=n["note_ref"], **fields) for n in page["notes"]))


def trial(proof, cmd, values):
    return propose(f"{proof} {server.packed(values) or '-'} {cmd}")


def questionnaire(copy):
    # Same requested deltas and tempo as the three-note field report.
    restore = lua.execute("""
        local r=reaper
        local qn,tempo,time=r.TimeMap2_timeToQN,r.TimeMap_GetTimeSigAtTime,r.MIDI_GetProjTimeFromPPQPos
        function r.TimeMap2_timeToQN(_,s) return 1+(s-.5)*113/60 end
        function r.TimeMap_GetTimeSigAtTime() return 4,4,113 end
        function r.MIDI_GetProjTimeFromPPQPos(_,p) return .5+p/res*60/113 end
        return function() r.TimeMap2_timeToQN,r.TimeMap_GetTimeSigAtTime,r.MIDI_GetProjTimeFromPPQPos=qn,tempo,time end
    """)
    original = [96, 74, 87]
    page = phrase(original)
    request = group(page, shift_ms_range=[-66, 0], velocity_delta_range=[-29, 0])
    cmd, proof, approved = plan(request, options=write)
    assert "力度增量（相对原值）" in approved["confirmation_text"]
    slots = approved["scope"]["ranges"]
    assert [x["unit"] for x in slots] == ["shift_ms", "velocity_delta"]*3
    assert all("value" not in x and "actual_velocity" not in x and "actual_shift_ms" not in x for x in slots)
    assert [r["source_velocity"] for r in slots[1::2]] == original
    rounds = []
    for ms, delta, pulses, target in ((-66, -29, -119, [67, 45, 58]), (-21.6, -16, -39, [80, 58, 71])):
        values = [ms, delta]*3
        pinned, candidate = trial(proof, cmd, values)
        assert candidate["state"] == "candidate" and g.sets == g.blocks == 0 and g.physical() == stream(original)
        slots = candidate["scope"]["ranges"]
        assert [s["value"] for s in slots] == values
        for i, n in enumerate(page["notes"]):
            shift, level = slots[2*i:2*i+2]
            assert all(s["operation_index"] == 1 and s["edit_index"] == i+1 and
                       s["note_ref"] == n["note_ref"] for s in (shift, level))
            assert shift["source_start_ppq"] == n["start_ppq"]
            assert shift["start_ppq"] == n["start_ppq"]+pulses and shift["end_ppq"] == n["end_ppq"]+pulses
            assert isclose(shift["actual_shift_ms"], pulses*60000/(113*960))
            assert level["source_velocity"] == original[i] and level["actual_velocity"] == target[i]
            assert level["actual_velocity_delta"] == delta
        assert copy("trial " + pinned).state == "applied" and g.physical() == stream(target, pulses)
        phrase(original)
        fixed, evidence, _ = plan(group(page, shift_ms=ms, velocity_delta=delta), options=write)
        body, constant = trial(evidence, fixed, [])
        rows = constant["scope"]["fixed_note_results"]
        assert [r["actual_velocity"] for r in rows] == target and all(r["velocity_delta"] == delta for r in rows)
        assert copy("trial " + body).state == "applied" and g.physical() == stream(target, pulses)
        phrase(original)
        rounds.append((pinned, candidate))
    # Choose the earlier round after the later one was heard, then repeat
    # from a fresh original with the other choice. Never accumulate deltas.
    for (body, candidate), target, pulses in zip(rounds, ([67, 45, 58], [80, 58, 71]), (-119, -39)):
        result = json.loads(query("choose " + body))
        assert result["state"] == "applied" and result["writes_performed"] == g.blocks == g.sets == 1
        assert g.physical() == stream(target, pulses)
        assert server._brief(result, "marine_changes_apply", {})["scope"] == candidate["scope"]
        phrase(original)
    # Absolute slots intentionally flatten the accents when requested.
    cmd, proof, _ = plan(group(page, velocity_range=[40, 100]), options=write)
    body, candidate = trial(proof, cmd, [68]*3)
    assert [r["actual_velocity"] for r in candidate["scope"]["ranges"]] == [68]*3
    assert copy("trial " + body).state == "applied" and g.physical() == stream([68]*3)
    restore()
    print("113 BPM, three accents, two independent rounds, fixed controls and absolute slots OK")


def invalid_ranges():
    page = seed()
    op = patch(page, velocity_delta_range=[-79, 47])
    definition = Validator(server.definition("item.edit_notes"))
    definition.validate(op)
    assert server.preview(Capture(True), project, dict(operations=[op]))["error"] == "SCOPE_REQUIRED"
    bad = [patch(page, velocity_delta_range=v) for v in
           ([], [0], [0, 1, 2], [-127, 0], [1, 127], [-2.5, 0], [0, 1.5], [False, 1], [-2, "1"])]
    bad += [patch(page, velocity_delta_range=[-10, 10], **extra) for extra in
            (dict(velocity=64), dict(velocity_delta=0), dict(velocity_range=[1, 80]), dict(remove=True))]
    bad += [operation(page, dict(insert=True, tick=0, pitch=60, velocity=80, duration=6, velocity_delta_range=[0, 3]))]
    for edit in bad:
        assert not definition.is_valid(edit)
        args = dict(project_ref=project, operations=[edit], scope=write)
        err = server._argument_error(server.PREVIEW, args, next(schema.iter_errors(args)))
        assert err["path"][:5] == ["operations", 0, "edits", 0, "velocity_delta_range"], err
        assert err["writes_performed"] == 0
    for v in ([-1, -1], [5, 2]):
        err = preview([patch(page, velocity_delta_range=v)])
        assert err["error"] == "INVALID_RANGE" and err["path"][-1] == "velocity_delta_range"

    # Host-side checks still apply if the schema is bypassed.
    cmd = preview([op])["command"]
    base, slot = cmd.split(",vary,")
    assert slot == "0001d" + struct.pack(">dd", -79, 47).hex()
    for bounds in ((1, 1), (5, 2), (-127, 0), (1, 127), (-1.5, 0), (-1, .5)):
        rejected(base + ",vary,0001d" + struct.pack(">dd", *bounds).hex(), "INVALID_RANGE")
    absolute = "0001v" + struct.pack(">dd", 1, 127).hex()
    for slots in (slot[:-1], slot+slot, absolute+slot, slot+absolute, slot+"0001s"+slot[5:],
                  "0000"+slot[4:], "0002"+slot[4:], "0001f"+slot[5:]):
        rejected(base + ",vary," + slots, "INVALID_RANGE")
    for extras in (dict(velocity_delta=0), dict(velocity=66), dict(remove=True)):
        rejected(preview([patch(page, **extras)])["command"] + ",vary," + slot, "INVALID_RANGE")
    rejected("batch " + cmd.split(" ", 3)[3], "UNSUPPORTED_SCOPE_OPERATION")
    cmd, proof, _ = plan(op, options=write)
    for value, code in ((-80, "SCOPE_EXCEEDED"), (48, "SCOPE_EXCEEDED"), (-2.5, "BAD_VALUES"),
                        (float("nan"), "BAD_VALUES"), (float("inf"), "BAD_VALUES")):
        rejected(f"trial {proof} {server.packed([value])} {cmd}", code)
    for malformed in ("-", "0000", server.packed([1, 2])):
        rejected(f"trial {proof} {malformed} {cmd}", "BAD_VALUES")
    assert g.blocks == 0
    print("Schema paths, wire exclusions, increasing integer endpoints and bounded proposals OK")


def safety(copy):
    for original, bounds in ((1, [-1, 2]), (127, [-2, 1]), (80, [-80, 0]), (80, [0, 48])):
        page = seed(velocity=original)
        request = patch(page, velocity_delta_range=bounds)
        error = json.loads(query(preview([request])["command"]))
        assert error["error"] == "INVALID_VELOCITY" and error["edit_index"] == 1
        assert error["source_velocity"] == original and error["note_ref"] == page["notes"][0]["note_ref"]
        assert error["writes_performed"] == g.sets == g.blocks == 0
    for v, delta in ((1, 126), (127, -126), (80, -79), (80, 47)):
        page = seed(velocity=v)
        cmd, proof, _ = plan(patch(page, velocity_delta_range=[1-v, 127-v]), options=write)
        body, candidate = trial(proof, cmd, [delta])
        assert candidate["scope"]["ranges"][0]["actual_velocity"] == v+delta
        assert json.loads(query("choose " + body))["state"] == "applied"
        assert g.physical() == packet(960, 2640, 120, v+delta)

    page = seed()
    op = patch(page, velocity_delta_range=[0, 47])
    cmd, proof, _ = plan(op, options=write)
    body, candidate = trial(proof, cmd, [0])
    assert candidate["skipped"] == [1] and not candidate["changes"]
    slot, = candidate["scope"]["ranges"]
    assert slot["actual_velocity_delta"] == slot["value"] == 0 and slot["actual_velocity"] == 80
    assert copy("trial " + body).state == "already_satisfied"
    result = json.loads(query("choose " + body))
    assert result["state"] == "already_satisfied" and result["scope"] == candidate["scope"]
    assert result["writes_performed"] == g.blocks == g.sets == 0
    cmd, proof, _ = plan(op, rename, options=write)
    body, _ = trial(proof, cmd, [0])
    g.fault = "takeover"
    result = json.loads(query("choose " + body))
    assert result["state"] == "rolled_back" and result["skipped"] == [1]
    assert g.sets == 0 and g.physical() == g.handed

    seed()
    cmd, proof, _ = plan(op)
    body, _ = trial(proof, cmd, [3])
    rejected("choose " + body, "BAD_SCOPE")
    cmd, proof, _ = plan(op, options=write)
    body, _ = trial(proof, cmd, [3])
    rejected("choose " + body.replace(server.packed([3]), server.packed([4])), "PLAN_CHANGED")
    widened = body.replace(struct.pack(">dd", 0, 47).hex(), struct.pack(">dd", -1, 47).hex())
    rejected("choose " + widened, "PLAN_CHANGED")
    for attribute, value, code in (("version", "new", "ITEM_CHANGED"), ("takeGuid", "new", "STALE_NOTE")):
        seed()
        setattr(g, attribute, value)
        rejected("choose " + body, code)
    g.seed(960, packet(960, 2640, 120).replace("0303000000933c50", "0203000000933c50"))
    rejected("choose " + body, "STALE_NOTE")
    seed(velocity=81)
    rejected("choose " + body, "STALE_NOTE")
    seed()
    g.it.C_LOCK = 1
    rejected("choose " + body, "PROTECTED_ITEM")
    for mode, state in (("rename", "rolled_back"), ("armed", "partial"), ("record", "partial")):
        seed()
        cmd, proof, _ = plan(op, rename, options=write)
        body, _ = trial(proof, cmd, [3])
        g.fault = mode
        result = json.loads(query("choose " + body))
        assert result["state"] == state and result["failed_step"] == 2
        slot, = result["scope"]["ranges"]
        assert slot["value"] == 3 and slot["source_velocity"] == 80 and "actual_velocity" not in slot
        assert g.physical() == packet(960, 2640, 120, 80 if mode == "rename" else 83)
    page = seed(neighbor=3120)
    cmd, proof, _ = plan(patch(page, shift_ms_range=[0, 300], velocity_delta_range=[-20, 5]), options=write)
    for ms, code in ((.001, "MIDI_RESOLUTION"), (251, "NOTE_OVERLAP")):
        rejected(f"trial {proof} {server.packed([ms, -16])} {cmd}", code)
    body, _ = trial(proof, cmd, [250, -16])
    g.remap = True
    rejected("choose " + body, "PLAN_CHANGED")
    print("Snapshot endpoints, satisfied rows, immutable choice, drift, recovery and automation protection OK")


def mixed_and_bounded():
    # Adjacent doubles can map to exactly the same source time. Keep both
    # the chosen request and the result, and do not swap the reviewed round.
    page = seed()
    a, b = nextafter(10, 11), nextafter(nextafter(10, 11), 11)
    cmd, proof, _ = plan(patch(page, shift_ms_range=[a, b], velocity_delta_range=[-20, 10]), options=write)
    pin, first = trial(proof, cmd, [a, -16])
    _, second = trial(proof, cmd, [b, -16])
    x, y = (r["scope"]["ranges"][0] for r in (first, second))
    assert [x["value"], y["value"]] == [a, b] and x["actual_shift_ms"] == y["actual_shift_ms"]
    rejected("choose " + pin.replace(server.packed([a, -16]), server.packed([b, -16])), "PLAN_CHANGED")

    # Fixed companions do not add slots. A fader before the notes still has
    # its original unit, position and record shape in a flat proposal.
    lua.execute("""
        local get=reaper.GetMediaTrackInfo_Value
        function reaper.GetMediaTrackInfo_Value(t,k)
          if k=="I_NCHAN" then return 2 end
          return get(t,k)
        end
        function reaper.GetTrackEnvelopeByChunkName() end
    """)
    gain = dict(op="track.set_gain", track_ref=track, delta_db_range=[-2, 2])
    page = phrase([96, 74, 87, 72])
    refs = [n["note_ref"] for n in page["notes"]]
    op = operation(page, dict(note_ref=refs[2], shift_ms=a, velocity_delta_range=[-16, 10]),
                   dict(note_ref=refs[1], shift_ms_range=[0, 12], velocity_delta=-10),
                   dict(note_ref=refs[0], velocity_range=[40, 100]),
                   dict(note_ref=refs[3], shift_ms=b, velocity_delta=0))
    cmd, proof, _ = plan(gain, op, options=write)
    body, candidate = trial(proof, cmd, [0, -16, b, 80])
    fader, delta, shift, absolute = candidate["scope"]["ranges"]
    assert fader == dict(slot=1, operation_index=1, unit="delta_db", min=-2, max=2)
    assert [s["edit_index"] for s in (delta, shift, absolute)] == [1, 2, 3]
    assert [s["note_ref"] for s in (delta, shift, absolute)] == refs[2::-1]
    assert all(s["operation_index"] == 2 for s in (delta, shift, absolute))
    assert delta["value"] == -16 and delta["actual_velocity"] == 71 and delta["shift_ms"] == a
    assert shift["value"] == b and shift["actual_velocity"] == 64 and shift["velocity_delta"] == -10
    assert absolute["unit"] == "velocity" and absolute["value"] == absolute["actual_velocity"] == 80
    fixed, = candidate["scope"]["fixed_note_results"]
    assert fixed["edit_index"] == 4 and fixed["note_ref"] == refs[3] and fixed["shift_ms"] == b
    for row in (delta, shift, fixed):
        assert isclose(row["actual_shift_ms"], 19*500/960) and row["end_ppq"]-row["start_ppq"] == 33
    wrong = body.replace(server.packed([-16]), server.packed([-15]))
    error = json.loads(query("choose " + wrong))
    assert error["error"] == "PLAN_CHANGED" and "fixed_note_results" not in error["scope"]
    assert not any(k.startswith("actual_") for row in error["scope"]["ranges"] for k in row)
    assert json.loads(query("choose " + body))["scope"] == candidate["scope"]
    print("Mixed fixed/variable precision, non-note slot order and rounded-request identity OK")

    page = phrase([80]*64)
    many = group(page, shift_ms=b, velocity_delta=-7)
    for n in many["edits"][:16]:
        n.pop("shift_ms")
        n.pop("velocity_delta")
        n.update(shift_ms_range=[0, 12], velocity_delta_range=[-10, 0])
    cmd, proof, _ = plan(many, options=write)
    body, candidate = trial(proof, cmd, [b, -7]*16)
    feedback = candidate["scope"]
    assert len(feedback["ranges"]) == len(feedback["fixed_note_results"]) == 32
    assert feedback["fixed_note_results_omitted"] == 16
    assert feedback["fixed_note_results"][-1]["edit_index"] == 48
    excess = dict(many, edits=many["edits"][:16] + [dict(note_ref=page["notes"][16]["note_ref"],
                                                        velocity_delta_range=[-10, 0])])
    rejected(preview([excess])["command"], "TOO_MANY_RANGES")
    result = query("choose " + body)
    assert json.loads(result)["scope"] == feedback
    assert len(result.encode()) < 32768 and g.sets == g.blocks == 1
    print("32 slots plus 48 fixed edits, extra details bounded, selected receipt bytes", len(result.encode()))


def run():
    render = setup_copy()

    def copy(command):
        return render(project[2:] + " 0 " + command, lua.table(controls=lua.table()))

    questionnaire(copy)
    invalid_ranges()
    safety(copy)
    mixed_and_bounded()


if __name__ == "__main__":
    run()
