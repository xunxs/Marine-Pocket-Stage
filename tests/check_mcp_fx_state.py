"""Exercise stock preset and native copy guards in the assembled Action, in memory."""
import json
from pathlib import Path
import sys

from lupa.lua54 import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
from build_lab import assemble_action

ACTION = assemble_action()
KEY = "0123456789abcdef" * 2
A, B = [f"t_{KEY[:12]}_" + c * 32 for c in "AB"]
FIRST, SOURCE = [f"{A}_fx_{i:032X}" for i in (1, 2)]
COPY = f"copy,{SOURCE},{B},1,"
PRESET = f"preset,{FIRST},0,-"
MODEL = r"""
local r,proj={},{}
reaper=r
local function eq(id,shelf) return {id=id,shelf=shelf,index=1,bands=11} end
src={eq(1,true),eq(2,false)}
dst={eq(3,true)}
local tracks={src,dst}
for i,t in ipairs(tracks) do
  t.IP_TRACKNUMBER,t.I_FXEN,t.I_NCHAN,t.B_MAINSEND=i,1,2,1
end
writes,opens,closes=0,0,0
function r.set_action_options() end
function r.defer(f) f() end
function r.time_precise() return 0 end
function r.MarineRead_Claim() local q=query;query=nil;return q end
function r.MarineRead_Reply(s) reply=s end
function r.EnumProjects() return proj,"D:/Test/session.rpp" end
function r.GetProjectStateChangeCount() return writes end
function r.GetPlayState() return 0 end
function r.GetGlobalAutomationOverride() return -1 end
function r.GetExtState() return "" end
function r.CountTracks() return #tracks end
function r.GetTrack(_,i) return tracks[i+1] end
function r.GetTrackGUID(t) return "{"..(t==src and "A" or "B"):rep(32).."}" end
function r.GetParentTrack() end
function r.GetTrackNumSends() return 0 end
function r.GetSetMediaTrackInfo_String(t) return true,"Track "..t.IP_TRACKNUMBER end
function r.GetMediaTrackInfo_Value(t,key) return t[key] or 0 end
function r.ValidatePtr2(p,t,kind) return p==proj and (t==src or t==dst) and kind=="MediaTrack*" end
function r.GetExePath() return "R" end
function r.GetFXEnvelope(t,k,i,create)
  assert(not create)
  if t[k+1].env==i then return t end
end
function r.TrackFX_GetCount(t) return #t end
function r.TrackFX_GetFXGUID(t,k) return ("{%032X}"):format(t[k+1].id) end
function r.TrackFX_GetEnabled() return not bypassed end
function r.TrackFX_GetOffline() return offline or false end
function r.TrackFX_GetFXName() return true,"Tone" end
function r.TrackFX_GetIOSize() return 3,2,2 end
function r.TrackFX_GetPinMappings(_,_,_,i) return i<2 and 1<<i or 0,0 end
function r.TrackFX_GetPresetIndex(t,k) return t[k+1].index,2 end
function r.TrackFX_GetPreset(t,k) return true,unsafe or t[k+1].index==1 and "Wide" or "Narrow" end
function r.TrackFX_GetNamedConfigParm(t,k,key)
  local x=t[k+1]
  local i=tonumber(key:match("^BAND%u+(%d+)$"))
  if i and i<x.bands then
    if key=="BANDTYPE"..i then return true,i==0 and "0" or "2" end
    if key=="BANDENABLED"..i then return true,i==0 and not x.shelf and "0" or "1" end
  end
  local v=({fx_ident=foreign or "R/Plugins/FX/reaeq.dll<1919247729",fx_type="VST",parallel="0",
            fx_name="VST: ReaEQ (Cockos)",renamed_name="Tone"})[key]
  return v~=nil,v
end
local special={[":bypass"]=3,[":wet"]=2,[":delta"]=1}
-- Swap two identities just beyond the first page, preserving slot labels and values.
local function slot(t,k,i) return t[k+1].swap and (i==32 or i==33) and 65-i or i end
function r.TrackFX_GetNumParams(t,k) return 3*t[k+1].bands+4 end
function r.TrackFX_GetParamIdent(t,k,i)
  for key,tail in pairs(special) do if i==r.TrackFX_GetNumParams(t,k)-tail then return true,key end end
  return true,tostring(slot(t,k,i))
end
function r.TrackFX_GetParamFromIdent(t,k,key)
  if special[key] then return r.TrackFX_GetNumParams(t,k)-special[key] end
  return slot(t,k,tonumber(key))
end
function r.TrackFX_GetParamName(_,_,i) return true,"Control "..i end
function r.TrackFX_GetParamNormalized(t,k,i)
  local tail=r.TrackFX_GetNumParams(t,k)-i
  if tail<=3 then return tail==2 and 1 or 0 end
  return t[k+1].index==1 and .5 or .25
end
function r.TrackFX_FormatParamValueNormalized(_,_,_,v) return true,tostring(v) end
function r.TrackFX_CopyToTrack(t,k,d,j,move)
  assert(not move)
  local x=t[k+1]
  table.insert(d,j+1,{id=4,index=x.index,bands=x.bands,shelf=x.shelf})
  writes=writes+1
end
function r.TrackFX_Delete(t,k) table.remove(t,k+1);writes=writes+1;return true end
function r.TrackFX_SetPresetByIndex(t,k,i)
  writes=writes+1
  if fail then
    if takeover then dst[1].shelf=true end
    return false
  end
  local x=t[k+1]
  if i~=x.index then x.index,x.bands,x.shelf=i,i==0 and 5 or 11,true end
  return true
end
function r.Undo_BeginBlock2() opens=opens+1 end
function r.Undo_EndBlock2(_,label) closes=closes+1;title=label end
function r.Undo_CanUndo2() return title end
function r.PreventUIRefresh() end
function r.TrackList_AdjustWindows() end
function r.UpdateArrange() end
"""


def fixture():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(MODEL)
    g, run = lua.globals(), lua.compile(ACTION)

    def call(command):
        before = g.writes, g.opens
        g.query, g.reply = KEY + " 0 " + command, None
        run()
        lines = g.reply.split("\n")
        proof = lines.pop(0) if len(lines) > 1 else None
        assert "R/Plugins" not in lines[0] and "D:/Test" not in lines[0]
        result = json.loads(lines[0])
        assert result.get("error") not in ("READ_FAILED", "WRITE_FAILED"), result
        assert g.opens == g.closes
        if not command.startswith("commit "):
            assert before == (g.writes, g.opens)
        return result, proof

    return g, call


def state(call, fx, detail=True):
    page, _ = call(f"fx {A} {fx} 0 32 -" + (" - - state" if detail else ""))
    return page["tracks"][0]["fx"][0]


def reviewed(call, ops):
    plan, proof = call("prepare " + ops)
    assert proof and plan["state"] == "previewed", plan
    checked, again = call(f"verify {proof} {ops}")
    assert again == proof and checked["changes"] == plan["changes"], checked
    return f"commit {proof} {ops}"


# The display name is neither an identity nor a file-loading capability.
g, call = fixture()
g.unsafe = "D:/Test/private.vstpreset"
assert state(call, SOURCE)["preset"]["status"] == "index_only"
g.unsafe = None
assert call("batch " + f"preset,{FIRST},2,-")[0]["error"] == "INVALID_PRESET"
assert call("batch " + f"copy,{SOURCE},{B},3,-")[0]["error"] == "INVALID_FX_POSITION"
for field, val, error in (("foreign", "R/Other/reaeq.dll<1919247729", "FX_STATE_UNSUPPORTED"),
                          ("foreign", "R/Plugins/FX/reasamplomatic.dll<1920167789", "FX_STATE_UNSUPPORTED"),
                          ("offline", True, "FX_OFFLINE"), ("bypassed", True, "PROTECTED_FX")):
    g[field] = val
    for op in (COPY + "-", PRESET):
        assert call("batch " + op)[0]["error"] == error
    g[field] = None
assert g.writes == g.opens == 0

# Same alias, layout, parameter values and dropdown. Only the low shelf differs.
g, call = fixture()
before = state(call, SOURCE)
other, brief = state(call, FIRST), state(call, SOURCE, False)
assert "state_ref" not in brief and brief["preset"] == before["preset"] == other["preset"]
assert before["preset"]["index"] == 1 and before["preset"]["modified"] == "unknown"
assert before["param_count"] == other["param_count"] == 37
assert not before["eq_bands"][0]["enabled"] and other["eq_bands"][0]["enabled"]
pending = reviewed(call, COPY + "-")
g.src[2].shelf = True
assert call("batch " + COPY + before["state_ref"])[0]["error"] == "FX_STATE_CHANGED"
assert call(pending)[0]["error"] == "PLAN_CHANGED"
g.src[2].shelf, g.src[2].swap = False, True
assert call("batch " + COPY + before["state_ref"])[0]["error"] == "FX_STATE_CHANGED"
assert g.writes == g.opens == 0

# A successful return from reselecting the same slot cannot certify a reset.
g, call = fixture()
result, _ = call(reviewed(call, f"preset,{SOURCE},1,-"))
assert result["error"] == "PRESET_UNVERIFIED" and g.writes == 1 and not g.src[2].shelf, result

g, call = fixture()
before = state(call, SOURCE)
g.src[1].env = 35  # Wet moves to slot 17 in the shorter layout.
assert call("batch " + PRESET)[0]["error"] == "PARAM_CONTROLLED"
g.src[1].env = None
result, _ = call(reviewed(call, PRESET))
assert result["state"] == "applied" and g.src[1].index == 0 and g.writes == 1, result
delta = result["verified"][0]["state_evidence"]
assert delta["bindings_changed"] and delta["values_changed"] and delta["bands_changed"]
assert state(call, FIRST)["param_count"] == 19 and state(call, SOURCE) == before

for fail, takeover in ((False, False), (True, False), (True, True)):
    g, call = fixture()
    g.fail, g.takeover = fail, takeover
    before = state(call, SOURCE)
    ops = COPY + before["state_ref"] + (" " + PRESET if fail else "")
    result, _ = call(reviewed(call, ops))
    assert state(call, SOURCE) == before and g.dst[len(g.dst)].id == 3
    if fail:
        assert result["error"] == "PRESET_WRITE_FAILED" and result["failed_step"] == 2, result
    if not fail:
        assert result["state"] == "applied" and len(g.dst) == 2 and not g.dst[1].shelf, result
        row = result["verified"][0]
        assert row["source_fx_ref"] == SOURCE and row["fx_ref"] == f"{B}_fx_{4:032X}"
        assert row["state_evidence"]["bands_checked"] == 11 and not row["state_evidence"]["audio_verified"]
    elif takeover:
        assert result["state"] == "partial" and result["remaining_steps"] == [1], result
        residue, = result["fx_remaining"]
        assert residue["fx_ref"] == f"{B}_fx_{4:032X}" and residue["source_fx_ref"] == SOURCE
        assert len(g.dst) == 2 and g.dst[1].id == 4 and g.dst[1].shelf
    else:
        assert result["state"] == "rolled_back" and len(g.dst) == 1, result
print("Stock EQ state, stale shelf and layout, controlled preset, native copy and handoff OK")


# Advance one dial after its slot has been read, within the same host call
# sequence and without changing the project revision. An early edit at 9
# and a late edit at 20 must both prevent deletion of the new copy.
def intervene(phase, ops, trigger, target):
    g, call = fixture()
    g.phase, g.trigger, g.target = phase, trigger, target
    if target == 1:
        g.src[2].shelf = True  # Make the other selector independently reversible.
    g.load(r"""
      local r = reaper
      local select, read = r.TrackFX_SetPresetByIndex, r.TrackFX_GetParamNormalized
      local copy = r.TrackFX_CopyToTrack
      function r.TrackFX_CopyToTrack(...)
        copy(...)
        armed=phase=="copied"
      end
      function r.TrackFX_AddByName(t)
        assert(t==dst)
        table.insert(dst,{id=4,index=1,bands=11,shelf=true})
        writes=writes+1
        armed=phase=="added"
        return 1
      end
      function r.TrackFX_SetPresetByIndex(t,k,i)
        if phase=="rollback" and t[k+1].id~=target then armed=true;return false end
        if t[k+1].id==target and touched then t[k+1].level=nil;overwritten=true end
        local ok=select(t,k,i)
        armed=phase=="selected" or (phase=="final" and t[k+1].id~=target)
        return ok
      end
      function r.TrackFX_GetParamNormalized(t,k,i)
        local x=t[k+1]
        if armed and x.id==target and i==trigger and not touched then
          touched=true
          x.level=.61
        end
        if i==10 and x.level then return x.level end
        return read(t,k,i)
      end
    """)()
    result, _ = call(reviewed(call, ops))
    survivor = g.src[1] if target == 1 else g.dst[1 if ops.startswith("copy") else 2]
    print(phase, ops.split(",")[0], trigger, result["state"], result.get("error"),
          result.get("remaining_steps"), survivor and survivor.level)
    assert g.touched
    expected = "PRESET_WRITE_FAILED" if phase == "rollback" else "FX_STATE_CHANGED"
    return (survivor is not None and survivor.id == target and survivor.level == .61
            and not g.overwritten and result.get("error") == expected
            and result["state"] == "partial" and result["remaining_steps"] == [1])


add = f"x,{B},ReaEQ"
copy_then_select = COPY + "- " + PRESET
cases = [
    ("rollback", copy_then_select, 9, 4),
    ("rollback", copy_then_select, 20, 4),
    ("rollback", add + " " + PRESET, 20, 4),
    ("rollback", PRESET + f" preset,{SOURCE},0,-", 14, 1),
    ("added", add, 20, 4),
    ("copied", COPY + "-", 20, 4),
    ("selected", PRESET, 14, 1),
    ("final", add + " " + PRESET, 20, 4),
    ("final", PRESET + f" preset,{SOURCE},0,-", 14, 1),
    ("final", copy_then_select, 20, 4),
]
for case in cases:
    assert intervene(*case), case


# A stock switch can return false even when its public readback changed.
# Do not perform any more writes after that uncertain acknowledgement.
for hand in (False, True):
    g, call = fixture()
    g.hand = hand
    g.load(r"""
      local r,x=reaper,src[2]
      local select,read=r.TrackFX_SetPresetByIndex,r.TrackFX_GetParamNormalized
      x.level=.578
      function r.TrackFX_SetPresetByIndex(t,k,i)
        if t[k+1]~=x then return false end
        x.level=nil
        return select(t,k,i)
      end
      function r.TrackFX_GetParamNormalized(t,k,i)
        if t[k+1]==x and i==10 and x.level then return x.level end
        return read(t,k,i)
      end
      function r.TrackFX_SetParamNormalized(t,k,i,v)
        assert(t[k+1]==x and not switched and i==10)
        x.level=v
        return true
      end
      function r.TrackFX_EndParamEdit() return true end
      function r.TrackFX_SetNamedConfigParm(t,k,key,v)
        assert(t[k+1]==x and key=="BANDENABLED0" and v=="0")
        switched,x.shelf=true,false
        if hand then x.level=.607 end
        return false
      end
    """)()
    result, _ = call(reviewed(call, f"preset,{SOURCE},0,- " + PRESET))
    assert result["error"] == "PRESET_WRITE_FAILED" and g.switched and not g.src[2].shelf
    assert g.src[2].level == (.607 if hand else .578)
    assert result["state"] == ("partial" if hand else "rolled_back")
    assert result["remaining_steps"] == ([1] if hand else [])


# Ownership of a new track is independent of the FX copied to that track.
CARRIER = r"""
local r=reaper
local track,guid,valid,name=r.GetTrack,r.GetTrackGUID,r.ValidatePtr2,r.GetSetMediaTrackInfo_String
function r.InsertTrackInProject(p,i)
  assert(i==2 and not carrier)
  carrier={IP_TRACKNUMBER=3,I_NCHAN=2,I_FXEN=1,B_MAINSEND=1,name="",color=default}
  writes=writes+1
end
function r.CountTracks() return carrier and 3 or 2 end
function r.GetTrack(p,i) if i==2 then return carrier end return track(p,i) end
function r.GetTrackGUID(t) return t==carrier and "{"..("C"):rep(32).."}" or guid(t) end
function r.ValidatePtr2(p,t,k) return (carrier and t==carrier) or valid(p,t,k) end
function r.CountTrackMediaItems() return 0 end
function r.TrackFX_GetRecCount() return 0 end
function r.CountTrackEnvelopes() return 0 end
function r.DeleteTrack(t) assert(t==carrier);carrier=nil end
function r.GetSetMediaTrackInfo_String(t,k,v,set)
  if t~=carrier then return name(t,k,v,set) end
  if set then
    t.name=v
    if mode=="before" then t.color=28002055 end
  end
  return true,t.name
end
function r.ColorToNative(a,b,c) return a|(b<<8)|(c<<16) end
function r.GetTrackColor(t) return t.color end
function r.SetTrackColor(t,v)
  attempted=true
  if mode~="refuse" then t.color=mode=="other" and 28002055 or v end
end
local select=r.TrackFX_SetPresetByIndex
function r.TrackFX_SetPresetByIndex(t,k,i)
  if i==0 then
    if mode=="color" or mode=="final" then carrier.color=28002055 end
    if mode=="solo" then carrier.I_SOLO=2 end
    if mode~="final" then return false end
  end
  return select(t,k,i)
end
"""
for color, initial, mode, expected in [
        (True, 0, "ok", "applied"), (False, 19096332, "ok", "applied"),
        (True, 0, "fail", "rolled_back"), (False, 19096332, "fail", "rolled_back"),
        (True, 0, "color", "partial"), (False, 19096332, "color", "partial"),
        (True, 0, "final", "partial"), (False, 0, "solo", "partial"),
        (True, 19096332, "refuse", "rolled_back"), (True, 0, "other", "partial"),
        (True, 19096332, "before", "partial")]:
    g, call = fixture()
    g.default, g.mode = initial, mode
    g.load(CARRIER)()
    ops = "c,local_new,43" + (",203040,-" if color else "")
    direct = mode in ("before", "other", "refuse", "ok")
    if not direct:
        ops += f" copy,{SOURCE},local_new,1,- " + PRESET
    result, _ = call(reviewed(call, ops))
    print(mode, initial, result["state"], result.get("error"), result.get("remaining_steps"))
    assert result["state"] == expected, result
    if mode == "ok":
        assert g.carrier.color == (20983840 if color else initial)
        assert result["verified"][0].get("color_rgb") == ("203040" if color else None)
        continue
    assert result["error"] == ("COLOR_READBACK_FAILED" if direct or mode == "final" else "PRESET_WRITE_FAILED")
    assert result["remaining_steps"] == ([1] if expected == "partial" else [])
    if expected == "rolled_back":
        assert g.carrier is None
    else:
        assert g.carrier is not None and not len(g.carrier)
        assert g.carrier.I_SOLO == 2 if mode == "solo" else g.carrier.color == 28002055
        if mode == "before":
            assert not g.attempted
