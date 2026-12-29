"""Fixed native comparisons through the review dispatcher, Action and copy planner. No DAW."""
import json
from math import isclose
from pathlib import Path
import tempfile

from check_mcp_note_audition import plan, preview, propose, setup_copy
from check_mcp_recheck import APPLY, PREVIEW, STATUS, compile_model, model
from check_mcp_relative_notes import g, lua, patch, project, query, rename, seed, server, track


window = dict(position="master", start_ms=0, duration_ms=2550, recipient="mcp_client")
compare = dict(max_rounds=1, duration_seconds=480, delivery="compare_only", render=window)
write = dict(compare, delivery="apply_selected", max_rounds=20)
gain = dict(op="track.set_gain", track_ref=track, delta_db=-3)
fx = [track + "_fx_" + c*32 for c in "DE"]
bypass = dict(op="fx.set_bypass", fx_ref=fx[1], bypassed=True)


def fixture():
    worker = setup_copy()
    lua.execute(r"""
    local r=reaper
    local info=r.GetMediaTrackInfo_Value
    function reset_fx()
      controls={[0]={[0]=.1,.2}, [1]={[0]=0,.5}}
      enabled={[0]=true,true}
      volume,setsFx,controlled=1,0,nil
    end
    function r.GetMediaTrackInfo_Value(t,k)
      if k=="I_NCHAN" then return 2 end
      if k=="D_VOL" and t==r.GetTrack() then return volume end
      return info(t,k)
    end
    function r.SetMediaTrackInfo_Value(t,k,v)
      assert(t==r.GetTrack() and k=="D_VOL")
      volume=v
      return true
    end
    function r.GetTrackEnvelopeByChunkName() end
    function r.GetFXEnvelope(_,i,k) if controlled==i*10+k then return {} end end
    function r.TrackFX_GetCount(t) return t==r.GetTrack() and 2 or 0 end
    function r.TrackFX_GetIOSize() return 2,2,2 end
    function r.TrackFX_GetPinMappings(_,_,_,k) return 1<<k,0 end
    function r.TrackFX_GetFXGUID(_,i) return "{"..(i==0 and "D" or "E"):rep(32).."}" end
    function r.TrackFX_GetFXName(_,i) return true,i==0 and "Synth" or "EQ" end
    function r.TrackFX_GetNamedConfigParm(t,i,key)
      local _,name=r.TrackFX_GetFXName(t,i)
      local value=({fx_ident=name,fx_name=name,parallel="0",["param.0.automatable"]="1"})[key]
      return value~=nil,value
    end
    function r.TrackFX_GetOffline() return false end
    function r.TrackFX_GetEnabled(_,i) return enabled[i] end
    function r.TrackFX_SetEnabled(_,i,v) enabled[i]=v;setsFx=setsFx+1 end
    function r.TrackFX_GetNumParams() return 2 end
    function r.TrackFX_GetParamIdent(_,_,k) return true,tostring(k) end
    function r.TrackFX_GetParamFromIdent(_,_,key) return key==":bypass" and 2 or tonumber(key) or -1 end
    function r.TrackFX_GetParamName(_,i,k)
      return true,(i==0 and {"Attack","Release"} or {"Band Used","Gain"})[k+1]
    end
    function r.TrackFX_GetParameterStepSizes(_,i,k) return i==1 and k==0,1,0,0,true end
    function r.TrackFX_GetParamNormalized(_,i,k) return controls[i][k] end
    function r.TrackFX_FormatParamValueNormalized(_,i,k,v)
      if i==0 then return true,tostring(v) end
      if k==0 then return true,v==0 and "Unused" or "Used" end
      return true,string.format("%.2f dB",v*20-10)
    end
    function r.TrackFX_GetFormattedParamValue(t,i,k)
      return r.TrackFX_FormatParamValueNormalized(t,i,k,controls[i][k])
    end
    function r.TrackFX_SetParamNormalized(_,i,k,v)
      controls[i][k]=v;setsFx=setsFx+1
      return true
    end
    function r.TrackFX_EndParamEdit() return true end
    """)
    return worker


def reset():
    g.reset_fx()
    return seed()


def edits():
    def edit(i, k, **value):
        data = json.loads(query(f"fx {track} {fx[i]} 0 2 -"))
        row = data["tracks"][0]["fx"][0]["parameters"][k]
        return dict(op="fx.set_param", fx_ref=fx[i], param_ref=row["param_ref"], **value)

    return [edit(0, 0, value_normalized=.102266), edit(0, 1, value_normalized=.188030),
            edit(1, 0, value_display="Used"), edit(1, 1, value_display="-3.5 dB")]


def snapshot():
    return ([g.controls[i][k] for i in (0, 1) for k in (0, 1)], g.enabled[1], g.volume, g.physical())


def copies(worker, ops):
    def render(command):
        return worker(project[2:]+" 0 "+command, lua.table(controls=lua.table()))

    page = reset()
    fader = dict(op="track.set_gain", track_ref=track, target_db=-2)
    same = dict(ops[0], value_normalized=.1)
    note = patch(page, velocity=66)
    for batch, tap in [(ops[:2], "master"), (ops[2:], "post_fx"), ([bypass], "post_fx"),
                       ([gain], "post_fader"), ([fader], "master"), ([same, gain], "master"),
                       ([rename, *ops, gain, bypass], "post_fader"), ([note, *ops], "master")]:
        reset()
        before = snapshot()
        target = window if tap == "master" else dict(window, position=tap, track_ref=track, recipient="local")
        cmd, proof, prepared = plan(*batch, options=dict(write, render=target))
        assert prepared["scope"]["fixed_candidate"] and prepared["scope"]["max_rounds"] == 1
        assert not prepared["scope"]["ranges"] and prepared["window"]["position"] == tap
        assert render(f"begin {proof} {cmd}").state == "authorized"
        body = f"{proof} - {cmd}"
        if note in batch:
            # Mixed requests still require the private per-round MIDI proof.
            assert render("trial "+body).error == "PLAN_CHANGED"
            body, candidate = propose(body)
        else:
            candidate = json.loads(query("trial "+body))
        assert candidate["state"] == "candidate" and candidate["changes"] == prepared["changes"]
        assert g.blocks == g.setsFx == g.sets == 0 and snapshot() == before
        copy = render("trial "+body)
        after = snapshot()
        assert copy.state == "applied" and after != before and g.blocks == 1
        reset()
        chosen = json.loads(query("choose "+body))
        assert chosen["state"] == "applied" and chosen["scope"] == candidate["scope"]
        assert snapshot() == after and g.blocks == 1 and chosen["undo_label"] == g.title
        assert chosen["writes_performed"] == len(chosen["verified"]) == len(batch)-int(same in batch)
        if gain in batch or fader in batch:
            assert isclose(g.volume, 10**((-3 if gain in batch else -2)/20))
        if bypass in batch:
            assert not g.enabled[1]
    print("Fixed FX, display, enum, bypass, faders and MIDI: baseline, copy and selected readback OK")


def boundaries(ops):
    reset()
    dry = dict(compare, render=dict(start_ms=0, duration_ms=2550))
    no_render = dict(max_rounds=1, duration_seconds=60, delivery="compare_only")
    pre = dict(compare, render=dict(window, position="post_fx", track_ref=track))
    same = dict(ops[0], value_normalized=.1)
    zero = dict(gain, delta_db=0)
    for batch, scope, code in [
        ([rename], write, "EMPTY_SCOPE"), ([same, rename], write, "EMPTY_SCOPE"),
        ([rename, zero], write, "EMPTY_SCOPE"), (ops, no_render, "EMPTY_SCOPE"),
        (ops, dry, "RENDER_REQUIRES_GAINS"), ([gain], dry, "MIDI_BEFORE_INSTRUMENT"),
        (ops+[gain], pre, "POST_FX_EXCLUDES_FADER"), ([ops[0]]*2, write, "DUPLICATE_OPERATION"),
        (ops+[dict(op="fx.add", track_ref=track, plugin="ReaEQ")], write, "UNSUPPORTED_RENDER_OPERATION"),
        (ops+[dict(op="fx.delete", fx_ref=fx[1])], write, "UNSUPPORTED_RENDER_OPERATION"),
    ]:
        result = json.loads(query(preview(batch, scope)["command"]))
        assert result["error"] == code and result["writes_performed"] == 0, result
    cmd, proof, _ = plan(*ops, options=compare)
    for command, code in [(f"choose {proof} - {cmd}", "BAD_SCOPE"),
                          (f"commit {proof} {cmd}", "BAD_SCOPE"),
                          (f"trial {proof} {server.packed([.2])} {cmd}", "BAD_VALUES")]:
        assert json.loads(query(command))["error"] == code
    empty = cmd.split(" p,")[0]
    for invalid, code in [(empty, "BAD_BATCH_SIZE"),
                          (cmd.replace("q,1,", "q,0,"), "BAD_BATCH_SIZE"),
                          (cmd.replace("r,master,-,1", "r,master,-,m"), "BAD_SCOPE"),
                          (cmd.replace("q,1,", "q,21,"), "BAD_SCOPE")]:
        assert json.loads(query("batch "+invalid))["error"] == code
    once = json.loads(query("batch "+empty.replace("q,1,", "q,0,")))
    assert once["scope"]["max_rounds"] == 0 and "fixed_candidate" not in once["scope"]
    g.controlled = 0
    assert json.loads(query("batch "+cmd))["error"] == "PARAM_CONTROLLED"
    g.controlled = None
    # A usable dry source still requires a real range. No FX or native render.
    lua.execute("""
      function reaper.TakeIsMIDI() return false end
      function reaper.GetMediaSourceSampleRate() return 48000 end
      function reaper.GetMediaSourceNumChannels() return 2 end
    """)
    assert json.loads(query(preview([gain], dry)["command"]))["error"] == "EMPTY_SCOPE"
    ranged = dict(op=gain["op"], track_ref=track, delta_db_range=[-3, 1])
    estimated = json.loads(query(preview([ranged], dry)["command"]))
    assert estimated["state"] == "previewed" and estimated["window"]["position"] == "pre_fx"
    assert "fixed_candidate" not in estimated["scope"]
    assert g.blocks == g.setsFx == g.sets == 0
    print("Metadata only, unpositioned, empty, single listen, excluded fader and unsupported writes OK")


def dispatch(host, ops):
    def view(batch, scope):
        return server.invoke(host, PREVIEW, dict(project_ref=project, operations=batch, scope=scope, full=True))

    def new(key, batch=ops, scope=write):
        p = view(batch, scope)
        assert p["state"] == "previewed" and p["writes_performed"] == 0, p
        if not p["scope"]["ranges"]:
            assert p["scope"]["fixed_candidate"] and p["scope"]["max_rounds"] == 1
            assert p["trial_budget"]["requested"] == 0 and p["trial_budget"]["by_operation"] == [0]*len(batch)
        return dict(plan_id=p["plan_id"], idempotency_key=key)

    def apply(task, **kw):
        return server.invoke(host, APPLY, dict(task, full=True, **kw))

    def status(task):
        return server.invoke(host, STATUS, dict(idempotency_key=task["idempotency_key"], full=True))

    def ready(task):
        assert apply(task)["state"] == "rendering"
        host.query("@tick")
        host.query("@tick")
        result = status(task)
        assert result["state"] == "candidate" and result["round"] == 1 and result["writes_performed"] == 0
        assert host.jobs[-2:] == ["0 ", "1 -"] and g.blocks == g.setsFx == 0
        return result

    reset()
    before = snapshot()
    host.query("@read")
    read = view(ops[:2], compare)
    print("Fixed normalized pair", read["state"], read.get("error"), "writes", read["writes_performed"])
    assert read["state"] == "previewed" and read["scope"]["fixed_candidate"] and "plan_id" not in read
    host.query("@review")
    host.query("@ask")
    task = new("ask")
    proposal = dict(round=1, values=[.2])
    assert apply(task, proposal=proposal)["error"] == "NO_PROPOSAL_SLOTS"
    assert status(task)["state"] == "not_found" and not host.jobs
    assert apply(task)["state"] == "awaiting_confirmation"
    assert apply(task, select_round=1)["error"] == "NOT_AUTHORIZED" and not host.jobs
    host.query("@approve")
    for index, code in enumerate(("RENDER_PENDING", "ROUND_CONFLICT")):
        assert status(task)["round"] == index and apply(task) == status(task)
        assert apply(task, proposal=proposal)["error"] == code
        assert apply(task, select_round=1)["error"] == "RENDER_PENDING"
        host.query("@tick")
    candidate = status(task)
    assert candidate["state"] == "candidate" and candidate["round"] == 1
    assert "proposal" not in candidate["next_step"] and host.jobs == ["0 ", "1 -"]
    assert apply(task, proposal=proposal)["error"] == "ROUND_CONFLICT"
    assert apply(task, proposal=dict(proposal, round=2))["error"] == "ROUND_LIMIT"
    assert apply(task, select_round=2)["error"] == "UNKNOWN_ROUND"
    assert host.query(f"!select {task['plan_id']} ask 1")["error"] == "WRONG_CLIENT"
    host.query("@start")
    assert snapshot() == before and g.setsFx == g.blocks == 0
    done = apply(task, select_round=1)
    assert done["state"] == "applied" and done["selected_round"] == 1 and done["writes_performed"] == 4
    assert done["undo_label"] == g.title and g.blocks == 1 and g.setsFx == 4
    assert [row["parameter"]["display"] for row in done["verified"]][2:] == ["Used", "-3.50 dB"]
    for i, ref in enumerate(fx):
        page = server.invoke(host, "marine_fx_list", dict(project_ref=project, fx_ref=ref))
        rows = page["tracks"][0]["fx"][0]["parameters"]
        assert rows == [row["parameter"] for row in done["verified"][2*i:2*i+2]]
    assert apply(task) == status(task) == apply(task, select_round=1) == done
    assert host.phases.count("choose") == 1 and "commit" not in host.phases
    assert g.blocks == 1 and g.setsFx == 4
    print("ASK, no-slot proposal, automatic single round, ownership, explicit write and retry OK")

    host.query("@auto")
    reset()
    for scope, selected in ((compare, 1), (compare, 0), (write, 0)):
        task = new(scope["delivery"]+str(selected), scope=scope)
        ready(task)
        result = apply(task, select_round=selected)
        assert result["state"] == "compared" and result["selected_round"] == selected
        assert result["writes_performed"] == g.blocks == g.setsFx == 0 and snapshot() == before
    same = dict(ops[0], value_normalized=.1)
    satisfied = view([same, dict(gain, delta_db=0)], write)
    assert satisfied["state"] == "already_satisfied" and "plan_id" not in satisfied
    assert satisfied["skipped"] == [1, 2]
    for name, batch, mutate in [
        ("reached", ops[:1], lambda: lua.execute("controls[0][0]=.102266")),
        ("skipped", [same, bypass], lambda: lua.execute("controls[0][0]=.4")),
        ("bypassed", [bypass, rename], lambda: lua.execute("enabled[1]=false")),
        ("gain", [gain], lambda: lua.execute("volume=.8")),
    ]:
        reset()
        task = new(name, batch)
        ready(task)
        mutate()
        latest = snapshot()
        changed = apply(task, select_round=1)
        assert changed["state"] == "rejected" and changed["error"] == "PLAN_CHANGED"
        assert snapshot() == latest and changed["writes_performed"] == g.blocks == g.setsFx == 0
    reset()
    task = new("rollback", ops+[rename])
    ready(task)
    g.fault = "rename"
    failed = apply(task, select_round=1)
    assert failed["state"] == "rolled_back" and failed["restored_steps"] == [5, 4, 3, 2, 1]
    assert not failed["remaining_steps"] and snapshot() == before
    print("Compare-only, keep original, satisfied controls, intervening edits and compensation OK")

    reset()
    task = new("stale")
    apply(task)
    host.query("@tick")
    g.controls[0][0] = .4
    host.query("@tick")
    assert status(task)["error"] == "SOURCE_CHANGED" and g.blocks == g.setsFx == 0
    reset()
    task = new("stop")
    apply(task)
    assert apply(task, stop=True)["state"] == "cancelled" and g.blocks == g.setsFx == 0
    host.query("@closed")
    jobs = len(host.jobs)
    direct = server.invoke(host, PREVIEW, dict(project_ref=project, operations=ops[:1]))
    assert "scope" not in direct
    assert apply(dict(plan_id=direct["plan_id"], idempotency_key="direct"))["state"] == "applied"
    assert len(host.jobs) == jobs and g.blocks == g.setsFx == 1
    reset()
    variable = {k: v for k, v in ops[0].items() if k != "value_normalized"}
    task = new("range", [dict(variable, range_normalized=[.1, .4]), *ops[1:]])
    first = dict(round=1, values=[.25])
    assert apply(task, proposal=first)["pending_round"] == 1
    host.query("@tick")
    host.query("@tick")
    one = status(task)
    assert one["scope"]["max_rounds"] == 20 and "fixed_candidate" not in one["scope"]
    assert apply(task, proposal=dict(round=2, values=[.37]))["round"] == 2
    host.query("@tick")
    assert apply(task, proposal=first) == one and status(task)["round"] == 2
    assert snapshot() == before and g.blocks == g.setsFx == 0
    chosen = apply(task, select_round=1)
    assert chosen["state"] == "applied" and chosen["selected_round"] == 1
    assert g.controls[0][0] == .25 and g.setsFx == 4 and g.blocks == 1
    print("Source change during render, cancellation, direct write and earlier ranged round OK")


if __name__ == "__main__":
    assert __debug__
    worker = fixture()
    reset()
    ops = edits()
    with tempfile.TemporaryDirectory() as folder, model(compile_model(Path(folder))) as host:
        dispatch(host, ops)
    copies(worker, ops)
    boundaries(ops)
