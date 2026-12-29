"""Operation and proposal budgets against the assembled Lua planner. No running REAPER."""
import json
from copy import deepcopy

from jsonschema import Draft202012Validator as Validator

from check_mcp_note_delta_ranges import g, lua, operation, phrase, project, query, rename, server, setup_copy, track, write
from check_mcp_note_intent import APPLY, PLAN, PreviewHost, submit


class Host(PreviewHost):
    def __init__(self, writable):
        super().__init__()
        self.writable = writable

    def query(self, command, ref=None):
        if command == "project":
            return dict(project_ref=project, read_only=not self.writable)
        if not command.startswith("batch "):
            return super().query(command, ref)
        assert ref == project
        answer = query("prepare " + command[6:] if self.writable else command)
        if "\n" in answer:
            assert self.writable
            self.raw = dict(json.loads(answer.split("\n", 2)[1]), plan_id=PLAN)
        else:
            self.raw = json.loads(answer)
        return deepcopy(self.raw)


gain = dict(op="track.set_gain", track_ref=track, delta_db_range=[-2, 2])
both = dict(shift_ms_range=[-12, -3], velocity_delta_range=[-8, -1])
fixed = dict(shift_ms=-6, velocity_delta=-3)


def group(n, **fields):
    page = phrase([80] * n)
    refs = [note["note_ref"] for note in page["notes"]]
    return operation(page, dict(note_refs=refs, **fields))


def plan(*ops):
    return dict(operations=list(ops), scope=dict(write, duration_seconds=120), project_ref=project)


def check(counts, *ops):
    args = plan(*ops)
    total = sum(counts)
    for writable in (False, True):
        for light in (False, True):
            tool = next(t for t in server.catalog_for(writable, light) if t.name == server.PREVIEW)
            Validator(tool.inputSchema).validate(args)
            assert "32 trial variables" in tool.description
        before = g.physical()
        host = Host(writable)
        result = server.invoke(host, server.PREVIEW, dict(args, full=writable))
        assert result["writes_performed"] == g.blocks == g.sets == 0 and g.physical() == before
        budget = result["trial_budget"]
        assert budget["limit"] == 32 and budget["by_operation"] == counts and budget["requested"] == total
        assert budget["remaining"] == max(0, 32-total)
        if total <= 32:
            assert budget["source"] == "scope.ranges" and "first_excess" not in budget
            assert result["state"] == "previewed" and len(result["scope"]["ranges"]) == total
            assert ("plan_id" in result) == writable
            has_note = any("note_ref" in row for row in result["scope"]["ranges"])
            assert hasattr(host, "_note_plans") == (writable and has_note)
        else:
            assert result["error"] == "TOO_MANY_RANGES" and result["state"] == "rejected"
            assert "plan_id" not in result and not hasattr(host, "_note_plans")
            assert budget["source"] == "request"
            first = budget["first_excess"]
            assert host.raw["trial_budget"] == dict(limit=32, first_excess={k: v for k, v in first.items() if k != "target_path"})
            assert first["slot"] == 33 and first["operation_index"] == result["operation_index"]
            assert "32 trial variables" in server._error_next_step(result)["next_step"]
    return result


def boundaries():
    for writable in (False, True):
        info = server.invoke(Host(writable), "marine_project_get", dict(full=True))
        assert info["limits"]["preview_operations"] == 32 and info["limits"]["rename_operations"] == 80
        assert info["limits"]["trial_variables"] == 32
    for name in ("item.edit_notes", "track.set_gain", "fx.set_param", "scope"):
        assert "32 trial variables" in server.definition(name)["description"]
    array, named = server.definition("scope")["$defs"]["proposal_values"]["anyOf"]
    assert array["maxItems"] == 32 and all(named["properties"][key]["maxProperties"] == 32 for key in ("notes", "slots"))
    over = server.invoke(None, server.PREVIEW, plan(*[gain]*33))
    assert over["error"] == "BAD_BATCH_SIZE" and "trial_budget" not in over
    assert over["requested_operations"] == 33 and over["max_operations"] == 32
    assert json.loads(query("batch " + " ".join(["b,fx,0"] * 33)))["error"] == "BAD_BATCH_SIZE"
    # A rejected proposal still belongs to its original preview. Its size
    # has nothing to do with the rename-only capacity.
    validators = {t.name: Validator(t.inputSchema) for t in server.catalog_for(True)}
    for name, request, hint in [(server.PREVIEW, plan(*[rename]*81), "80"),
                                (APPLY, submit([0]*33), "32 trial variables"),
                                (APPLY, submit(dict(slots={str(i+1): 0 for i in range(33)})), "scope.ranges")]:
        err = next(validators[name].iter_errors(request))
        rejected = server._argument_error(name, request, err)
        assert hint in rejected["next_step"]

    check([1, 30], gain, group(15, **both))
    check([32], group(16, **both))
    check([0], group(17, **fixed))
    check([1], gain)
    check([33], group(33, velocity_delta_range=[-6, -1]))
    check([17], group(17, shift_ms=-6, velocity_range=[40, 90]))
    check([0, 32], rename, group(32, velocity_delta_range=[-6, -1]))
    result = check([1, 32], gain, group(16, **both))
    assert result["path"] == ["operations", 1, "edits", 0, "velocity_delta_range"]
    assert result["trial_budget"]["first_excess"] == dict(
        slot=33, operation_index=2, edit_index=16, unit="velocity_delta",
        target_path=["operations", 1, "edits", 0, "note_refs", 15])
    result = check([34], group(17, **both))
    assert result["path"] == ["operations", 0, "edits", 0, "shift_ms_range"]
    assert result["trial_budget"]["first_excess"]["target_path"][-1] == 16
    # The host stops at the fader. The unchecked FX still counts in the submitted request.
    fx = dict(op="fx.set_param", fx_ref=track+"_fx_"+"F"*32, param_ref="k1_"+"0"*16, range_normalized=[.2, .5])
    result = check([32, 1, 1], group(16, **both), gain, fx)
    assert result["path"] == ["operations", 1, "delta_db_range"]
    result = check([32, 1], group(16, **both), fx)
    assert result["path"] == ["operations", 1, "range_normalized"]

    page = phrase([80]*18)
    ids = [n["note_ref"] for n in page["notes"]]
    mixed = operation(page, dict(note_refs=ids[:16], **both), dict(note_ref=ids[16], **fixed),
                      dict(note_ref=ids[17], velocity_range=[45, 75]))
    result = check([33], mixed)
    assert result["path"] == ["operations", 0, "edits", 2, "velocity_range"]
    first = result["trial_budget"]["first_excess"]
    assert first["edit_index"] == 18 and first["target_path"] == ["operations", 0, "edits", 2, "note_ref"]
    print("READ, ASK, both listings, raw planner, fixed fields, note groups, mixed plans and original paths OK")


def identities():
    host = Host(True)
    change = group(15, **both)
    middle = change["edits"][0]["note_refs"][7]
    viewed = server.invoke(host, server.PREVIEW, plan(gain, change))
    values = dict(**fixed, notes={middle: dict(velocity_delta=-2)}, slots={"1": -1})
    assert server.invoke(host, APPLY, submit(values))["state"] == "candidate"
    assert host.sent[-1].endswith(server.packed([-1, *([-6, -3]*7), -6, -2, *([-6, -3]*7)]))
    assert len(viewed["scope"]["ranges"]) == 31

    def replay(data, request):
        client = Host(True)
        client.query = lambda *args: deepcopy(data)
        result = server.invoke(client, server.PREVIEW, request)
        assert not hasattr(client, "_note_plans")
        return result

    bad = deepcopy(host.raw)
    bad["scope"]["ranges"][2]["slot"] = 99
    assert "trial_budget" not in replay(bad, plan(gain, change))
    no_scope = dict(project_ref=project, operations=[group(3, **fixed)])
    assert "trial_budget" not in server.invoke(host, server.PREVIEW, no_scope)
    args = plan(group(17, **both))
    old = replay(dict(error="TOO_MANY_RANGES"), args)
    assert old["trial_budget"]["requested"] == 34 and old["trial_budget"]["source"] == "request"
    inconsistent = dict(error="TOO_MANY_RANGES", trial_budget=dict(limit=24))
    conflict = replay(inconsistent, args)
    assert "path" not in conflict and conflict["trial_budget"] == {"limit": 24}
    for error in ("HOST_UNAVAILABLE", "STALE_NOTE", "BAD_VALUES"):
        assert "trial_budget" not in replay(dict(error=error), args)
    print("Named overrides keep their slot order. No plan on legacy refusal or mismatched evidence OK")


if __name__ == "__main__":
    setup_copy()
    lua.execute("""
        local get=reaper.GetMediaTrackInfo_Value
        function reaper.GetMediaTrackInfo_Value(t,k)
          if k=="I_NCHAN" then return 2 end
          return get(t,k)
        end
        function reaper.GetTrackEnvelopeByChunkName() end
    """)
    boundaries()
    identities()
