"""Exercise the gain wire, reviewed limits and synchronous writes on synthetic tracks."""
import math
import struct

from jsonschema import Draft202012Validator

from check_mcp_send import A, B, C, FREE, MAIN, RENAME, Scene, build_lab, edit, server


CREATE = "c,local_bus,427573"
GAIN = "track.set_gain"


def command(track=A, **spec):
    class Wire:
        def query(self, cmd, ref):
            assert cmd.startswith("batch ")
            return {"wire": cmd[6:]}
    return server.preview(Wire(), None, dict(operations=[dict(op=GAIN, track_ref=track, **spec)]))["wire"]


def schema():
    validator = Draft202012Validator(next(tool.inputSchema for tool in server.catalog_for(False)
                                         if tool.name == "marine_changes_preview"))
    def accepts(track="t_" + "a"*12 + "_" + "1"*32, **spec):
        return validator.is_valid(dict(project_ref="p_"+"b"*32, operations=[dict(op=GAIN, track_ref=track, **spec)]))
    assert accepts(delta_db=-2) and accepts(delta_db_range=[-12, 6])
    assert accepts(target_db=0) and accepts(target_db=-6)
    assert accepts("local_bus", target_db=-6) and accepts("local_bus", delta_db=-2)
    for bad in [{}, {"target_db": None}, {"target_db": False}, {"target_db": "0"},
                {"target_db_range": [-6, 0]}, {"target_db": 0, "delta_db": 0},
                {"target_db": -6, "delta_db_range": [-4, 3]},
                {"delta_db": 1, "delta_db_range": [-1, 1]}]:
        assert not accepts(**bad), bad
    assert command(delta_db=-2) == f"g,{A},c000000000000000"
    assert command(delta_db=0) != command(target_db=0)


class Lab(Scene):
    def __init__(self, action, initial=1):
        super().__init__(action)
        self.g.a.D_VOL = initial
        self.vm.execute("""
local r=reaper
local proj=r.EnumProjects()
local valid,rename,set,send=r.ValidatePtr2,r.GetSetMediaTrackInfo_String,r.SetMediaTrackInfo_Value,r.SetTrackSendInfo_Value
local created=0
function r.ValidatePtr2(p,t,k)
  if k=="MediaTrack*" and t.fresh then return proj[t.IP_TRACKNUMBER]==t end
  return valid(p,t,k)
end
function r.InsertTrackInProject(p,i,flags)
  assert(p==proj and i==#p and flags==0)
  created=created+1
  local t={fresh=true,color=0,guid="F"..created,name="",IP_TRACKNUMBER=i+1,I_NCHAN=2,B_MAINSEND=1,
           D_VOL=created==1 and (initial or .75) or .5,sends={}}
  table.insert(proj,t)
  newest=t
end
function r.GetTrackColor(t) return t.color end
function r.TrackFX_GetRecCount() return 0 end
function r.CountTrackEnvelopes() return 0 end
function r.DeleteTrack(t)
  assert(t==proj[#proj] and t.fresh)
  table.remove(proj)
  deleted=true
end
function r.GetSetMediaTrackInfo_String(t,k,v,w)
  if w and t.fresh then t.name=v;return true,v end
  if w and v=="test" and handoff then newest[handoff]=.25 end
  return rename(t,k,v,w)
end
function r.SetMediaTrackInfo_Value(t,k,v)
  if k=="D_VOL" and refusal then
    if refusal~="none" then t[k]=v end
    if refusal=="throw" then error("setter") end
    return false
  end
  return set(t,k,v)
end
function r.SetTrackSendInfo_Value(t,cat,i,k,v)
  local ok=send(t,cat,i,k,v)
  if held and k=="D_VOL" and v<1 then a.D_VOL=held end
  return ok
end
""")

    def reject(self, cmd):
        result, proof = self.preview(cmd)
        assert not proof and result.get("error") and result["state"] == "rejected", result

    def run(self, cmd):
        return self.commit(cmd, self.plan(cmd))


def lv(db):
    return 10**(db/20)


def levels(action):
    for start, value in [(-4, -6), (-5, -6), (-4, 0), (-4, -0.), (0, .004), (0, -.004),
                         (-11.996, -6), (-12, -6), (-17, -11), (-21.6, -15.6), (-7.6, -19.6),
                         (-6, 0), (12, 0), (-6.004, -6), (-5.996, -6), (-120, -132)]:
        lab = Lab(action, lv(start))
        lab.g.a.B_MUTE, lab.g.a.D_PAN = 1, -.375
        cmd = command(target_db=value)
        before, proof = lab.preview(cmd)
        change, = before["changes"]
        assert change["target_db"] == value and change["before_db"] == start
        assert math.isclose(change["delta_db"], value-start, abs_tol=1e-12)
        assert lab.commit(cmd, proof)["state"] == "applied"
        assert math.isclose(lab.g.a.D_VOL, lv(value), rel_tol=1e-14)
        assert lab.g.a.B_MUTE == 1 and lab.g.a.D_PAN == -.375 and lab.g.c.D_VOL == 1
        assert lab.preview(cmd)[0]["state"] == "already_satisfied" and lab.g.begun == 1
    for start, target in [(0, -6), (4, 0), (lv(-12.004), -6), (lv(-20), -6),
                          (1, math.nextafter(6, 7)), (1, math.nextafter(-12, -13)),
                          (lv(-8.246), -20.25), (3.75, 12.042), (1e-30, -600), (1.1e-13, -265)]:
        Lab(action, start).reject(command(target_db=target))
    for start in (math.ulp(0.), 1e-13, 1e-30, 2.52e-13):
        for fields in (dict(delta_db=-12), dict(delta_db_range=[-12, 0])):
            cmd = command(**fields)
            Lab(action, start).reject(("q,2,30,1,0,0 " if "delta_db_range" in fields else "") + cmd)
    for value in (math.nan, math.inf, -math.inf):
        Lab(action).reject("G," + A + "," + struct.pack(">d", value).hex())
    lab = Lab(action, lv(-4))
    cmd = command(target_db=-6)
    proof = lab.plan(cmd)
    lab.g.a.D_VOL = math.nextafter(lab.g.a.D_VOL, 0)
    assert lab.reject_commit(cmd, proof) == "PLAN_CHANGED"
    lab.g.a.D_VOL = lv(-6)
    assert lab.reject_commit(cmd, proof) == "PLAN_CHANGED"
    assert lab.preview(cmd)[0]["state"] == "already_satisfied"
    lab.reject(cmd + " " + command(delta_db=-3))
    for change in ("src2", "src3", "record", "global3"):
        lab = Lab(action)
        proof = lab.plan(cmd)
        lab.external(change)
        lab.reject_commit(cmd, proof)
    print("target, delta and range limits, raw baseline, unchanged levels, late guards")


def undo_resolution(action):
    low = math.nextafter(1.05e-13, math.inf)
    blocked = "GAIN_BELOW_RESOLUTION"
    # Adjacent D_VOL values on opposite sides of observed REAPER 7.86
    # VOLPAN boundaries. A surviving change must have an independent Undo.
    for start, goal in [(1.0000000000001048, 0), (.50118723362727502, -6)]:
        Lab(action, start).reject(command(target_db=goal))
        lab = Lab(action, math.nextafter(start, math.inf))
        assert lab.run(command(target_db=goal))["state"] == "applied"
    restored = .50118723362727
    lab = Lab(action, restored)
    level = command(target_db=-6)
    assert lab.preview(level)[0]["state"] == "already_satisfied"
    paired = lab.run(level + " " + RENAME)
    assert paired["skipped"] == [1] and paired["writes_performed"] == 1
    assert lab.g.a.D_VOL == restored and lab.g.c.name == "test"
    Lab(action, math.nextafter(restored, 1)).reject(level)
    Lab(action, restored).reject(command(delta_db=1e-15))
    Lab(action, 1.1e-13).reject(command(target_db=-259))
    for start, fields in [(low, dict(target_db=-259)), (low, dict(delta_db=.5)),
                          (lv(-4), dict(target_db=-4.00000000000004)), (lv(-4), dict(delta_db=-4e-14)),
                          (1, dict(delta_db=1e-17)), (1, dict(target_db=1e-17)),
                          (.99999999999989, dict(target_db=0))]:
        lab = Lab(action, start)
        body, proof = lab.preview(command(**fields))
        assert not proof and body["error"] == blocked and lab.g.begun == 0
    for start, fields in [(low, dict(delta_db=1)), (lv(-4), dict(delta_db=1e-13)),
                          (1, dict(target_db=1e-12)), (1, dict(target_db=1e-8))]:
        lab = Lab(action, start)
        assert lab.run(command(**fields))["state"] == "applied"
        assert lab.g.a.D_VOL != start and lab.g.begun == 1
    lab = Lab(action, lv(-4))
    prefix = "q,2,30,1,0,0 "
    lab.reject(prefix + command(delta_db_range=[1e-17, 2e-17]))
    batch = prefix + command(delta_db_range=[-1, 1])
    proof = lab.plan(batch)
    for phase in ("trial", "choose"):
        bits = struct.pack(">d", -4e-14).hex()
        out, _ = lab.ask(f"{phase} {proof} {bits} {batch}")
        assert out["error"] == blocked and lab.g.begun == 0
    for fields in (dict(target_db=1e-13), dict(delta_db=1e-13)):
        lab = Lab(action)
        lab.g.initial = 1
        out = lab.run(CREATE + " " + command("local_bus", **fields) + " " + RENAME)
        assert out["error"] == blocked and out["state"] == "rolled_back"
        assert out["write_steps"] == 1 and lab.g.deleted and lab.g.c.name == "Twin"
    print("independent Undo resolution, retained small changes and proposal guards")


def gain_history(action):
    for mode in ("normal", "same", "missing", "lost", "branch"):
        lab = Lab(action)
        lab.g.cursor = mode
        lab.vm.execute("""
function reaper.Undo_GetCurEntry()
  if cursor=="missing" then return -1 end
  if ended==0 then return 8 end
  if cursor=="lost" then error("cursor unavailable") end
  if cursor=="branch" then return 7 end
  return cursor=="normal" and 9 or 8
end
""")
        body = lab.run(command(target_db=-6))
        if mode == "missing":
            assert body["error"] == "UNDO_UNAVAILABLE" and body["writes_performed"] == 0
            assert lab.g.a.D_VOL == 1
        elif mode == "normal":
            assert body["state"] == "applied" and body["undo_label"] == lab.g.last
        else:
            assert body["state"] == "unknown" and body["error"] == "COMPLETION_UNVERIFIED"
            assert "writes_performed" not in body and "undo_label" not in body
            assert lab.g.a.D_VOL == lv(-6) and body["verified"][0]["gain_db"] == -6
    print("fader history distinguishes consecutive batches and preserves uncertain readbacks")


def routing(action):
    fader, level = command(target_db=-6), edit(3, -6)
    for mixed in (False, True):
        for midi in (False, True):
            for reverse in (False, True):
                lab = Lab(action)
                lab.vm.execute("a.sends[2].I_MIDIFLAGS=0")
                for src, dst in ([(1024, 2), (0, 1026), (2048, 2)] if mixed else []) + ([(-1, 2)] if midi else []):
                    lab.vm.execute(f"""
local i=reaper.CreateTrackSend(a,b)
a.sends[i+1].I_SRCCHAN={src}
a.sends[i+1].I_DSTCHAN={dst}
""")
                commands = [fader, level, FREE, MAIN]
                cmd = " ".join(commands[::-1] if reverse else commands)
                start = lab.snapshot()
                body, proof = lab.preview(cmd)
                gain, = [r for r in body["changes"] if r.get("op") == GAIN]
                count = 6 if mixed else 3
                assert gain["post_fader_sends"] == count
                assert f"推子后发送 {count} 路" in body["confirmation_text"]
                assert lab.commit(cmd, proof)["state"] == "applied"
                end = lab.snapshot()
                for uid, edge in start["tx"].items():
                    assert end["tx"][uid] == (dict(edge, D_VOL=lv(-6)) if uid == 1 else edge)
    for cmd in (level + " " + command(target_db=0), command(target_db=0) + " " + level):
        lab = Lab(action)
        lab.g.held = lv(.004)
        body = lab.run(cmd)
        assert body["state"] == "rolled_back" and lab.g.a.D_VOL == lv(.004) and lab.g.s0.D_VOL == 1
        assert all(e["op"] != "track" for e in lab.events)
    print("mixed-width sends, existing levels, final counts and satisfied fader ownership")


def local_refs(action):
    absolute = command("local_bus", target_db=-6)
    relative = command("local_bus", delta_db=-2)
    other = "c,local_two,427573"
    for cmd in (absolute, absolute + " " + CREATE, CREATE + " " + CREATE, CREATE + " " + absolute + " " + relative):
        Lab(action).reject(cmd)
    for pair in ((CREATE, other), (other, CREATE)):
        lab = Lab(action)
        out = lab.run(" ".join((*pair, absolute, command("local_two", delta_db=-2))))
        assert out["state"] == "applied"
        for name, n in [("local_bus", pair.index(CREATE)), ("local_two", pair.index(other))]:
            t = lab.g.reaper.GetTrack(lab.g.reaper.EnumProjects(), 3+n)
            assert out["local_refs"][name].endswith(t.guid)
            assert math.isclose(t.D_VOL, lv(-6) if name == "local_bus" else [.75, .5][n]*lv(-2))
    for field in ("D_VOL", "D_PAN", "B_MUTE", None):
        lab = Lab(action)
        lab.g.handoff, lab.g.failRename = field, True
        out = lab.run(" ".join((CREATE, absolute, RENAME)))
        assert out["state"] == ("partial" if field else "rolled_back")
        assert bool(lab.g.deleted) == (not field)
        if field:
            assert lab.g.newest[field] == .25 and 1 in out["remaining_steps"]
    for refusal in ("false", "throw", "none"):
        lab = Lab(action)
        lab.g.refusal = refusal
        out = lab.run(" ".join((CREATE, absolute, RENAME)))
        assert out["state"] == ("rolled_back" if refusal == "none" else "partial")
        assert lab.g.c.name == "Twin" and bool(lab.g.deleted) == (refusal == "none")
    lab = Lab(action)
    lab.g.initial = .5
    body = lab.run(CREATE + " " + MAIN + " " + command("local_bus", target_db=0))
    assert body["state"] == "rolled_back" and body["writes_performed"] == 1
    assert lab.g.deleted and lab.g.a.B_MAINSEND == 1 and not lab.events
    print("local bindings, guarded creation, preserved user changes and legitimate undo")


if __name__ == "__main__":
    schema()
    source = build_lab.assembled_actions()["Read.lua"]
    levels(source)
    undo_resolution(source)
    gain_history(source)
    routing(source)
    local_refs(source)
