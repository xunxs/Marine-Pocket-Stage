"""Exercise appended-FX compensation in the assembled Action. Synthetic host callbacks only."""
import ast
import json
from pathlib import Path
import sys

from lupa.lua54 import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
from build_lab import assemble_action

ACTION = assemble_action()
KEY = "0123456789abcdef" * 2
A, B = (f"t_{KEY[:12]}_" + c * 32 for c in "AB")


def model(file, *names):
    # Reuse the host fixtures without executing the other scripts' top-level tests.
    source = Path(__file__).with_name("check_mcp_" + file + ".py").read_bytes()
    parts = {n.targets[0].id: ast.literal_eval(n.value) for n in ast.parse(source).body
             if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) in names}
    return "\n".join(parts[name] for name in names)


def commit(code, name, ops, **settings):
    vm = LuaRuntime(unpack_returned_tuples=True)
    g, run = vm.globals(), vm.compile(ACTION)
    for field, value in settings.items():
        g[field] = value
    vm.execute(code)

    def call(command):
        g.query, g.reply = KEY + " 0 " + command, None
        run()
        lines = g.reply.split("\n", 2)
        proof = lines.pop(0) if len(lines) > 1 else None
        assert "private/" not in lines[0] and "R/Plugins" not in lines[0]
        return json.loads(lines[0]), proof

    if "TOKEN" in ops:
        plugin, = call("fx installed - - - 0 64 -")[0]["installed"]
        ops = ops.replace("TOKEN", plugin["plugin_ref"])
    preview, proof = call("prepare " + ops)
    assert proof and preview["state"] == "previewed", preview
    assert call(f"verify {proof} {ops}")[1] == proof and g.opens == g.writes == 0
    result, _ = call(f"commit {proof} {ops}")
    print(name, result["state"], result.get("error"),
          result.get("restored_steps"), result.get("remaining_steps"))
    assert g.opens == g.closes == 1
    return g, result


def recovery(result, restored, remaining):
    total = len(restored) + len(remaining)
    assert result["error"] == "FX_INSERT_FAILED" and result["failed_step"] == total + 1, result
    assert result["writes_performed"] == result["write_steps"] == total
    assert result["restored_steps"] == restored and result["remaining_steps"] == remaining, result
    assert result["state"] == ("partial" if remaining else "rolled_back")


# The destination starts with one EQ. A synthetic VST has a dropdown with
# duplicate labels. Its parameter values do not depend on the selected slot.
HOST = model("fx_state", "MODEL", "CARRIER") + r"""
local config,read,drop=r.TrackFX_GetNamedConfigParm,r.TrackFX_GetParamNormalized,r.TrackFX_Delete
local preset,index,count=r.TrackFX_GetPreset,r.TrackFX_GetPresetIndex,r.TrackFX_GetNumParams
local vendor="VST: Fixture"
function r.EnumInstalledFX(i) return i==0,vendor,"fixture.dll" end
local function change()
  assert(not fired)
  fired=true
  target[field]=value
end
added={}
function r.TrackFX_AddByName(t,name,rec,pos)
  assert(not rec and pos==-1 and (t==dst or t==carrier))
  if #added==successes then
    failed=true
    if phase=="direct" then change() end
    return -1
  end
  local x={id=10+#added,name=name,bands=11,index=1,shelf=true,slot=0,label=initial or "Same",dial=.5}
  if name==vendor then x.ident="fixture.dll"
  elseif name=="VST: ReaComp (Cockos)" then x.ident="R/Plugins/FX/ReaComp.dll"
  else assert(name=="VST: ReaEQ (Cockos)") end
  if #added==1 and phase=="between" then change() end
  table.insert(t,x)
  table.insert(added,x)
  target=added[which]
  writes=writes+1
  return #t-1
end
function r.TrackFX_Delete(t,k)
  t[k+1].deleted=true
  return drop(t,k)
end
function r.TrackFX_GetNumParams(t,k) return t[k+1].ident and 24 or count(t,k) end
function r.TrackFX_GetNamedConfigParm(t,k,key)
  local x=t[k+1]
  if key:match("^param%.") and x[key] then return true,x[key] end
  if x.ident and key=="fx_ident" then return true,x.ident end
  if x.ident and key=="fx_name" then return true,x.name end
  if key=="parallel" and x.mode then return true,x.mode end
  if key=="parallel" and x.noMode then return false,"" end
  return config(t,k,key)
end
function r.TrackFX_GetParamNormalized(t,k,i)
  local x=t[k+1]
  if x==target and failed and phase=="reading" and i==20 and not fired then change() end
  if x.dial and i==0 then return x.dial end
  return read(t,k,i)
end
function r.TrackFX_GetPresetIndex(t,k)
  local x=t[k+1]
  if x.noIndex then return nil,nil end
  if x.slot then return x.slot,x.count or 4 end
  return index(t,k)
end
function r.TrackFX_GetPreset(t,k)
  local x=t[k+1]
  if x.noLabel then return false,"" end
  if x.label then return true,x.label end
  return preset(t,k)
end
function r.TrackFX_GetIOSize(t,k)
  local x=t[k+1]
  if unavailable or x.noIO or (field=="incomplete" and not failed) then return -1,0,0 end
  if x.shift then return 3,1,3 end
  return 3,x.ins or 2,x.outs or 2
end
function r.TrackFX_GetPinMappings(t,k,d,p)
  local x=t[k+1]
  -- A direction boundary may move while the concatenated pin bytes stay identical.
  local lo,hi=p<2 and 1<<p or 0,0
  if x==target and field=="shift" then return 0,0 end
  if x==target and d==direction and p==pin then
    if x.noHigh then return lo,nil end
    if field=="nonstandard" then return 32,-2147483648 end
    if x.fault then error("mapping unavailable") end
    lo,hi=x.low or lo,x.high or hi
    -- The mapping changes just after this read, without a revision change.
    if not fired and ((failed and phase=="pin") or (not failed and phase=="first")) then change() end
  end
  return lo,hi
end
"""

ADD = f"x,{B},ReaComp"
VST = f"x,{B},TOKEN"
EQ = f"x,{B},ReaEQ"


def fail(field, value, *, op=ADD, phase="direct", direction=1, pin=0,
         count=1, which=1, new=False, initial=None):
    start = "c,local_new,43 " if new else ""
    ops = start + " ".join([op] * count + [ADD])
    if new:
        ops = ops.replace(B, "local_new")
    case = f"{op.split(',')[-1]} {phase} {field} dir={direction} pin={pin:#x} fx={which}/{count}"
    g, result = commit(HOST, case + (" new-track" if new else ""),
                       ops, phase=phase, field=field, value=value, direction=direction, pin=pin,
                       successes=count, which=which, default=0, initial=initial)
    assert g.failed and g.fired and g.target[field] == value, "fault or read hook did not run"
    keep = field not in ("control", "nonstandard")
    retained = ([which + 1, 1] if new else [which]) if keep else []
    restored = [i for i in range(count + int(new), 0, -1) if i not in retained]
    recovery(result, restored, retained)
    assert g.dst[1].id == 3 and g.dst[1].shelf and g.src[1].id == 1 and g.src[2].id == 2
    assert len(g.dst) == 1 + int(keep and not new)
    assert bool(g.carrier) == (new and keep)
    if keep:
        assert (g.carrier[1] if new else g.dst[2]).id == g.target.id
    for i in range(1, count + 1):
        assert bool(g.added[i].deleted) == (not keep or which != i)


for direction in (0, 1):
    for pin in (0, 0x1000001):
        for field in ("low", "high"):
            fail(field, 2 if not pin else -2147483648, direction=direction, pin=pin)
for field, value in (("control", True), ("nonstandard", True), ("dial", .875), ("mode", "2"),
                     ("ins", 3), ("outs", 3), ("shift", True), ("incomplete", True),
                     ("slot", 2), ("label", "Other"), ("count", 5), ("noHigh", True), ("noIO", True),
                     ("noMode", True), ("noIndex", True), ("noLabel", True), ("fault", True)):
    fail(field, value)
for suffix in ("lfo.active", "acs.active", "learn.osc", "learn.midi1"):
    fail("param.11." + suffix, {"learn.osc": "/gain", "learn.midi1": "176"}.get(suffix, "1"))
for op in (VST, EQ):
    fail("control", True, op=op)
    fail("slot", 2, op=op)
    fail("label", "Other", op=op, phase="reading")
    fail("low", 2, op=op, phase="pin")
fail("shelf", False, op=EQ)
fail("label", "private/b", op=VST, initial="private/a")
fail("low", 2, phase="first")
for field in ("control", "high"):
    fail(field, 4, new=True)
for which in (1, 2):
    fail("high", 4, count=2, which=which)
fail("fault", True, count=2, which=2)
fail("mode", "1", phase="between", count=2)

# The inability to prove deletion ownership does not forbid a normal addition.
g, result = commit(HOST, "unknown", VST, successes=1, which=1, direction=1, pin=0, unavailable=True)
assert result["state"] == "applied" and result["writes_performed"] == 1 and len(g.dst) == 2

# A later approved insertion shifts both the append and an unchanged
# bypass target. Keep the approved order and verify the skipped step.
copy = f"copy,{A}_fx_{2:032X},{B},1,-"
skip = f"b,{B}_fx_{3:032X},0"
for ops, skipped in ((f"{ADD} {copy} {skip}", 3), (f"{skip} {copy} {ADD}", 1)):
    g, result = commit(HOST, f"copy/skip/{skipped}", ops, successes=1, which=1, direction=1, pin=0)
    assert result["state"] == "applied" and result["writes_performed"] == 2, result
    assert result["skipped"] == [skipped]
    assert [g.dst[i].id for i in (1, 2, 3)] == [4, 3, 10] and not g.target.deleted

# Acknowledged file/key changes belong to this operation. They must neither
# disqualify a clean reversal nor authorize a later pin or preset edit.
SAMPLER = model("sample", "MODEL", "HANDOFF") + r"""
local assign=r.TrackFX_SetNamedConfigParm
function r.TrackFX_SetNamedConfigParm(t,k,key,v)
  local ok=assign(t,k,key,v)
  if hand=="during" and key=="DONE" then pinChanged=true end
  return ok
end
function r.TrackFX_GetPresetIndex() return 0,2 end
function r.TrackFX_GetPreset() return true,fx[1].hand=="preset" and "Other" or "Default" end
function r.TrackFX_GetIOSize() return 3,0,2 end
function r.TrackFX_GetPinMappings(_,_,d,p)
  assert(d==1)
  return p<2 and 1<<p or 0,(pinChanged or fx[1].hand=="pin") and p==1 and 4 or 0
end
"""
for hand in ("none", "pin", "preset", "during"):
    ops = f"x,{A},TOKEN,sample,{b'new.wav'.hex()},35,40 x,{A},ReaComp"
    g, result = commit(SAMPLER, f"sampler/{hand}", ops, total=0, hand=hand)
    if hand == "none":
        recovery(result, [1], [])
        assert not len(g.fx)
    else:
        recovery(result, [], [1])
        assert bool(g.pinChanged) == (hand == "during")
        assert len(g.fx) == 1 and g.fx[1].hand == hand and g.fx[1].path.endswith("new.wav")
        assert g.fx[1].lo == 35 and g.fx[1].hi == 40
        assert result["sample_remaining"][0]["instance_retained"]

# A later approved copy can shift the appended instance. A hand edit of
# only the copy must not prevent undoing the append. A real move must.
MIXED = HOST + r"""
local insert=r.TrackFX_AddByName
function r.TrackFX_AddByName(t,...)
  local k=insert(t,...)
  if k==-1 then
    assert(t[position].id==4 and not t[position].shelf)
    t[position].shelf=true
    if moved then t[1],t[3]=t[3],t[1] end
  end
  return k
end
"""
for position, moved in ((1, False), (3, False), (3, True)):
    clone = f"copy,{A}_fx_{2:032X},{B},{position},-"
    g, result = commit(MIXED, f"copy/keep/{position}/{moved}", f"{ADD} {clone} {ADD}",
                       position=position, moved=moved, successes=1, which=1, direction=1, pin=0)
    recovery(result, [] if moved else [1], [2, 1] if moved else [2])
    assert [g.dst[i].id for i in range(1, len(g.dst) + 1)] == ([4, 10, 3] if moved else [4, 3] if position == 1 else [3, 4])
    assert g.dst[1 if moved or position == 1 else 2].shelf and not g.src[2].shelf
