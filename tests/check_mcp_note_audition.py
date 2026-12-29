"""Run the shared planner on a model host and inside its disposable renderer."""
import json

from jsonschema import Draft202012Validator as Validator

from check_mcp_relative_notes import (Capture, g, lua, packet, patch, project, query,
                                      rejected, rename, schema, seed, server)
from build_lab import assembled_actions


render = dict(start_ms=0, duration_ms=4000, position="master")
scope = dict(render=render)
write = dict(scope, delivery="apply_selected", max_rounds=3)


def setup_copy():
    lua.execute(r"""
    local r=reaper
    local master={}
    local count,get,info=r.CountTrackMediaItems,r.GetTrackGUID,r.GetMediaTrackInfo_Value
    function r.GetMasterTrack() return master end
    function r.TrackFX_GetCount() return 0 end
    function r.GetTrackNumSends() return 0 end
    function r.GetTrackStateChunk(t) return true,t==master and "MASTER" or "MIDI" end
    function r.GetTrackGUID(t) return t==master and string.rep("A",32) or get(t) end
    function r.CountTrackMediaItems(t) return t==master and 0 or count(t) end
    function r.GetMediaTrackInfo_Value(t,k)
      if k=="B_MUTE" and copy_muted then return 1 end
      if k=="D_VOL" or k=="I_FXEN" then return 1 end
      return info(t,k)
    end
    function r.GetResourcePath() return "X:/MarineMCP/Render-ffff" end
    """)
    main = assembled_actions()["Render.lua"].split("local function requireOK", 1)[0]
    return lua.execute(main + "\nreturn evaluate")


def preview(operations, options=scope):
    args = dict(project_ref=project, operations=operations, scope=options)
    schema.validate(args)
    for op in operations:
        Validator(server.definition(op["op"])).validate(op)
    Validator(server.definition("scope")).validate(options)
    return server.preview(Capture(True), project, args)


def plan(*ops, options=scope):
    cmd = preview(list(ops), options)["command"].removeprefix("batch ")
    prepared = query("prepare " + cmd)
    assert "\n" in prepared, prepared
    proof, data, text = prepared.split("\n", 2)
    assert query(f"verify {proof} {cmd}").split("\n", 2)[2] == text
    assert json.loads(data)["confirmation_text"] == text
    base = json.loads(query(f"begin {proof} {cmd}"))
    assert base["state"] == "authorized" and base["writes_performed"] == 0, base
    assert g.sets == g.blocks == 0
    return cmd, proof, json.loads(data)


def propose(body):
    head, result = query("trial " + body).split("\n", 1)
    assert head.startswith("@midi ") and len(head) == 22
    plan, rest = body.split(" ", 1)
    pinned = plan + "_midi" + head[6:] + " " + rest
    assert json.loads(query("trial " + pinned)) == json.loads(result)
    return pinned, json.loads(result)


def run():
    copy = setup_copy()

    def render_copy(request):
        return copy(project[2:] + " 0 " + request, lua.table(controls=lua.table()))

    page = seed()
    note = patch(page, velocity=72)
    cmd, proof, data = plan(note)
    assert cmd.startswith("q,1,120,0,0,4000 r,master,-,0 e,")
    assert data["scope"]["fixed_candidate"] and not data["scope"]["ranges"]
    assert "禁止写回" in data["confirmation_text"]
    assert render_copy(f"begin {proof} {cmd}").state == "authorized"
    g.copy_muted = True
    assert render_copy(f"begin {proof} {cmd}").error == "PLAN_CHANGED"
    g.copy_muted = False
    trial = f"trial {proof} - {cmd}"
    pinned, candidate = propose(trial[6:])
    assert candidate["state"] == "candidate"
    rejected(f"choose {proof} - {cmd}", "BAD_SCOPE")
    rejected(f"trial {proof} {server.packed([1])} {cmd}", "BAD_VALUES")
    rejected("batch " + cmd.replace(",notes,", ",bend,"), "UNSUPPORTED_RENDER_OPERATION")
    assert g.blocks == g.sets == 0
    assert render_copy(trial).error == "PLAN_CHANGED" and g.sets == 0
    assert render_copy("trial " + pinned).state == "applied"
    assert g.physical() == packet(960, 2640, 120, 72) and g.blocks == g.sets == 1
    page = seed()
    # A changed stream with an unchanged revision and item chunk must still fail.
    g.seed(960, packet(960, 2640, 120, 81))
    rejected(trial, "STALE_NOTE")
    protected = lua.eval("function(f,... ) local ok,x=pcall(f,...) return ok,x.error end")
    assert protected(copy, project[2:]+" 0 "+trial, lua.table()) == (False, "STALE_NOTE")
    assert g.sets == 0
    page = seed()
    assert preview([note], dict(scope, max_rounds=0))["error"] == "INVALID_ARGUMENTS"
    dry = dict(write, duration_seconds=60, render=dict(start_ms=0, duration_ms=500))
    assert preview([note], dry)["path"] == ["scope", "render", "position"]
    for incomplete in ({}, dict(render=dict(start_ms=0, duration_ms=1000))):
        args = dict(project_ref=project, operations=[note], scope=incomplete)
        refusal = server._argument_error(server.PREVIEW, args, next(schema.iter_errors(args)))
        assert refusal["path"] == ["scope", "render", "position"] and "post_fx" in refusal["reason"]
    for ops in ([], [rename]):
        assert not schema.is_valid(dict(project_ref=project, operations=ops, scope=scope))
    print("Fixed note comparison, protected baseline and stale source rejection OK")

    request = patch(page, shift_ms_range=[-50, 300], velocity_range=[51, 100])
    cmd, proof, data = plan(request, options=write)
    a, b = data["scope"]["ranges"]
    assert (a["slot"], a["unit"], b["slot"], b["unit"]) == (1, "shift_ms", 2, "velocity")
    assert a["note_ref"] == b["note_ref"] == request["edits"][0]["note_ref"]
    assert all(x["edit_index"] == x["operation_index"] == 1 for x in (a, b))
    assert "允许客户端" in data["confirmation_text"] and "51, 100" in data["confirmation_text"]
    for values, code in (([0, 45], "SCOPE_EXCEEDED"), ([12, 90.1], "BAD_VALUES"),
                         ([301, 80], "SCOPE_EXCEEDED"), ([-12], "BAD_VALUES"),
                         ([-12, 60, 0], "BAD_VALUES")):
        rejected(f"trial {proof} {server.packed(values)} {cmd}", code)
    for values, ppq in (([250, 87], 3000), ([-12.5, 60], 2616), ([0, 80], 2640)):
        page = seed()
        body = f"{proof} {server.packed(values)} {cmd}"
        bare = body
        body, candidate = propose(body)
        assert candidate["state"] == "candidate" and not g.blocks and not g.sets, candidate
        assert [s["value"] for s in candidate["scope"]["ranges"]] == values
        want = packet(960, ppq, 120, values[1])
        state = "already_satisfied" if values == [0, 80] else "applied"
        rejected("choose " + bare, "PLAN_CHANGED")
        if values[0] == 250:
            changed = body.replace(server.packed(values), server.packed([249, 87]))
            rejected("choose " + changed, "PLAN_CHANGED")
            assert render_copy("trial " + changed).error == "PLAN_CHANGED" and g.sets == 0
        assert render_copy("trial " + body).state == state
        assert g.physical() == want
        seed()
        result = json.loads(query("choose " + body))
        assert result["state"] == state and g.physical() == want, result
        assert g.blocks == g.sets == int(state == "applied")
    page = seed()
    cmd, proof, data = plan(patch(page, velocity_range=[80, 90]), options=write)
    assert len(data["scope"]["ranges"]) == 1 and "80, 90" in data["confirmation_text"]
    body, _ = propose(f"{proof} {server.packed([89])} {cmd}")
    trial = "trial " + body
    assert render_copy(trial).state == "applied" and g.physical() == packet(960, 2640, 120, 89)
    print("MIDI ranges, original-valued boundaries, tempo crossing, proposal order and copy/choice equality OK")

    page = seed()
    for extras in (dict(shift_ms=3), dict(velocity_delta=-2), dict(velocity=46),
                   dict(tick=120), dict(remove=True), dict(velocity_range=[1.5, 20])):
        op = dict(request, edits=[request["edits"][0] | extras])
        assert not schema.is_valid(dict(project_ref=project, operations=[op], scope=scope))
    assert preview([patch(page, velocity_range=[72, 70])])["error"] == "INVALID_RANGE"
    assert server.preview(Capture(True), project, dict(operations=[request]))["error"] == "SCOPE_REQUIRED"
    cmd, proof, data = plan(patch(page, shift_ms=250, velocity_range=[1, 127]), rename, options=write)
    body, _ = propose(f"{proof} {server.packed([86])} {cmd}")
    g.fault = "rename"
    failed = json.loads(query("choose " + body))
    assert failed["state"] == "rolled_back" and failed["restored_steps"] == [2, 1], failed
    assert failed["failed_step"] == 2 and not failed["remaining_steps"] and g.sets == 2
    assert g.physical() == packet(960, 2640, 120)
    print("Conflicting fields, missing authorization and compensation of a selected round OK")
    page = seed()
    bounds = [10.000000000000002, 10.000000000000004]
    cmd, proof, data = plan(patch(page, shift_ms_range=bounds), options=write)
    slot, = data["scope"]["ranges"]
    assert [slot["min"], slot["max"]] == bounds
    for value in bounds:
        _, reply = propose(f"{proof} {server.packed([value])} {cmd}")
        assert reply["scope"]["ranges"][0]["value"] == value
    print("Narrow timing intervals round-trip at their approved precision OK")


if __name__ == "__main__":
    run()
