"""Composition tests: real Lua and public contracts, simulated project/transport."""
from copy import deepcopy
from pathlib import Path
import re

from jsonschema import Draft202012Validator
from check_point_changes import Delta, FX, GROUP, PARAM, PROJECT, SEND, SESSION, TRACK
from check_mcp_context import GET, server
from marine_collab import project_command, valid_local_status, valid_observations, without_shared_status
from marine_schema import OBSERVE, POINT_TARGETS, catalog_for, definition

HOST = r"""
memory={}
function reaper.MarineRead_Point(cmd)
  if cmd=="features" then return "p2" end
  if cmd=="collaboration" then return "c1" end
  if cmd=="read" then calls.read=(calls.read or 0)+1;return payload end
  if cmd=="demo_read" then return demo or "none" end
  if cmd:match("^remember ") then
    memory[#memory+1]=cmd:sub(10)
    return "ob_"..string.format("%032x",#memory)
  end
  if cmd:match("^recall ") then return memory[tonumber(cmd:sub(11),16)] or "expired" end
  error(cmd)
end
"""
ROOT = Path(__file__).resolve().parents[1]


class Private(Delta):
    def __init__(self):
        super().__init__()
        self.run(HOST)
        self.env.codec = self.vm.execute((ROOT / "src/panel/observation_wire.lua").read_text("utf8"))

    def query(self, cmd, project=None):
        op, _, text = cmd.partition(" ")
        assert op in ("project", "observe") and project is None
        return self.raw(PROJECT + (" " + text if text else ""))


def endpoints():
    for spec, edit in [(TRACK, "voice.D_PAN=.500000000000001"), (FX, "leaf[1]=.45"),
                       (PARAM, "leaf[0]=.55"), (SEND, "aux.D_VOL=.75"),
                       (GROUP, "leaf[1]=.45; env[2][2]=.5; take.notes[2][7]=42; aux.D_VOL=.5")]:
        h = Private().begin(spec)
        h.run("voice.D_PAN=.5")
        before = h.get("deck_point", "deck_changes", observe="deck_point", full=True)
        assert h.calls["read"] == 1 and before["context"]["deck_changes"] == {"state": "none"}, before
        assert {"project.observe", "deck.demo"} <= set(before["features"])
        original = before["observation"]
        scope = original["scope"]
        fields = {k: scope[k] for k in POINT_TARGETS[scope["kind"]]}
        assert scope == h.get(observe=fields)["observation"]["scope"]
        assert h.get(since=original["ref"])["observation"]["ref"] == original["ref"]
        h.run("initial=assert(sample());clock=clock+1;" + edit)
        h.run("""
        endpoint=assert(sample(initial)); change=assert(deck.pointChanges(initial,endpoint,key))
        change.state="ok";demo=assert(codec.pack(change,codec.shared))
        """)
        request = dict(since=original["ref"], context=["deck_changes"])
        reply = h.get(full=True, **request)
        assert "error" not in reply, (spec, reply)
        shared, now = reply["context"]["deck_changes"], reply["observation"]
        assert shared["changes"] == now["changes"] and now["change_count"] >= 1
        assert now["ref"] != original["ref"] and now["since"] == original["ref"]
        assert h.get(since=now["ref"])["observation"]["change_count"] == 0
        if spec == TRACK:
            delta, = now["changes"]
            assert delta["after"]["pan"] == .500000000000001 and delta["before"]["pan"] == .5
        for bad in ({"path": "private"}, {"before_revision": "x"}, {"change_count": True}, {"changes": []}):
            tampered = deepcopy(reply)
            tampered["context"]["deck_changes"].update(bad)
            assert not valid_observations(tampered, request)
        tampered = deepcopy(reply)
        tampered["observation"]["changes"][0]["after"]["gain_linear"] = True
        assert not valid_observations(tampered, request)
        h.run("rev=rev+1;clock=clock+1;third.D_VOL=.25;selectedTracks={third}")
        assert h.get(since=original["ref"])["observation"]["changes"] == now["changes"]
        assert h.get("deck_changes")["context"]["deck_changes"]["revision_changed"]
        assert "context" not in h.get() and "observation" not in h.get()
        h.run("demo=nil;memory={}")
        assert h.get(since=original["ref"])["error"] == "OBSERVATION_EXPIRED"
    h = Private().begin("item")
    tid, iid = h.env.payload.split()[2:]
    fields = {"item_ref": "t_" + SESSION[:12] + "_" + tid + "_i_" + iid}
    start = h.get(observe=fields)["observation"]
    h.run("take.notes[2][7]=72;clock=clock+1")
    report = h.get(since=start["ref"])["observation"]
    change, = report["changes"]
    assert change["kind"] == "note" and (change["before"]["velocity"], change["after"]["velocity"]) == (82, 72)
    assert "note_edit_blockers" not in report
    h.run("item.B_LOOPSRC=1;take.D_PLAYRATE=.75;take.D_STARTOFFS=.01")
    check = dict(since=start["ref"])
    blocked = h.get(**check)
    reasons = blocked["observation"]["note_edit_blockers"]
    assert reasons == dict(looped=True, source_offset_ms=10, play_rate=.75)
    assert blocked["observation"]["changes"][0]["after"]["velocity"] == 72
    for bogus in (dict(looped=1), dict(looped=False), dict(play_rate=1), dict(source_offset_ms=0),
                  dict(file="hidden"), {}, None):
        invalid = deepcopy(blocked)
        invalid["observation"]["note_edit_blockers"] = bogus
        assert not valid_observations(invalid, check)
    h.run('take.token=string.rep("F",32)')
    assert h.get(since=start["ref"])["error"] == "OBSERVATION_STALE"
    print("Endpoint identity, exact numeric change, private samples, immutable history, selection and handoff OK")


def contract():
    h = Private().begin(PARAM)
    target = h.read_point()
    knob = dict(fx_ref=target["fx_ref"], param_ref=target["param_ref"])
    invalid = [dict(observe=knob, since="ob_"+"0"*32), dict(observe={}), dict(observe=dict(param_ref=knob["param_ref"])),
               dict(observe=dict(**knob, track_ref=target["track_ref"])), dict(observe="watch_all"),
               dict(observe={"marker_ref": "m"}), dict(since="x"), dict(observe={"item_ref": "bad"})]
    assert h.get(definitions=["observe"])["definitions"]["observe"] == definition("observe") == OBSERVE
    for brief in (True, False):
        getter = next(t for t in catalog_for(True, brief, deck=True) if t.name == GET)
        valid = Draft202012Validator(getter.inputSchema).is_valid
        for args in (dict(observe="deck_point"), dict(observe=knob), dict(since="ob_"+"1"*32)):
            assert valid(args) and project_command(args)
        for args in invalid:
            assert project_command(args) is None
            if not brief:
                assert not valid(args)
    h.run(r"""
      local all={}
      for i=0,255 do all[#all+1]=string.char(i) end
      local raw=table.concat(all)
      local s=assert(codec.pack({a=raw,b=1.0000000000000002,c=false},1000))
      local x=assert(codec.read(s,1000))
      assert(x.a==raw and x.c==false and x.b>1 and not s:find("%z"))
      assert(not codec.pack({a=raw},35) and not codec.pack({f=function()end},100))
      assert(not codec.read(s.."!",1000) and not codec.read(s:sub(1,-2),1000))
      local cycle={};cycle.cycle=cycle;assert(not codec.pack(cycle,1000))
    """)
    print("Closed scope, optional definitions, binary round trip, invalid or oversized messages OK")


def local():
    project = "p_" + SESSION
    point = dict(start_ms=1200, duration_ms=400, source="project", position="master")
    item = dict(id=1, round=0, clock="manual", offset_ms=390, end_offset_ms=400,
                project_ms=1590, project_end_ms=1600, intent='起音和“尾巴”都保留')
    record = dict(project_ref=project, plan_id="plan_"+"a"*32, state="authorized", writes_performed=0,
                  idempotency_key="review", listen_moments=dict(**point, revision=1, items=[item]))
    assert valid_local_status(record, "review")
    assert not valid_local_status(record, "other")
    for change in [dict(round=1), dict(clock="x"), dict(id=True), dict(project_ms=99), dict(intent="X"*241),
                   dict(project_end_ms=1601), dict(offset_ms=400), dict(intent="x\n"), dict(script="x")]:
        marks = dict(record["listen_moments"], items=[dict(item, **change)])
        assert not valid_local_status(dict(record, listen_moments=marks), "review"), change
    new = dict(record, state="candidate", round=2, local_trials=[dict(round=2, from_round=1, values=[-3.5])],
               scope=dict(render=point, ranges=[dict(min=-5, max=0, unit="delta_db")]))
    assert valid_local_status(new, "review") and valid_local_status(dict(new, state="rendering", round=3), "review")
    for change in [dict(round=1), dict(state="rendering"), dict(state="applied"), dict(writes_performed=1),
                   dict(local_trials=[]), dict(local_trials=new["local_trials"]*2), dict(selected_round=1)]:
        assert not valid_local_status(dict(new, **change), "review"), change
    for change in [dict(values=[-6]), dict(from_round=True), dict(round=3), dict(values=[True]), dict(extra="x")]:
        trial = dict(new["local_trials"][0], **change)
        assert not valid_local_status(dict(new, local_trials=[trial]), "review")
    assert without_shared_status(new).keys() == new.keys() - {"listen_moments", "local_trials"}
    class Local:
        def query(self, cmd):
            assert cmd == "status review"
            return dict(new, scope=dict(new["scope"], max_rounds=4))

    conflict = {"state": "rejected", "error": "ROUND_CONFLICT", "writes_performed": 0}
    retry = server._proposal_refusal(Local(), conflict, new["plan_id"], "review")
    assert retry["next_round"] == 3 and "marine_changes_status" in retry["next_step"]
    assert "local_trials" in retry["next_step"] and "local_trials" not in retry
    assert "loop" in server._error_next_step({"error": "UNSUPPORTED_MIDI_SOURCE"})["next_step"]
    print("Original, interval, pending or stale round, annotation bounds, value and client checks OK")


if __name__ == "__main__":
    contract()
    endpoints()
    local()
