"""Exercise the assembled read, plan and copy paths with an in-memory host."""
import json
from pathlib import Path
import struct
import sys

from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src/mcp"))
from build_lab import assembled_actions


lua = LuaRuntime(unpack_returned_tuples=True)
env = lua.globals()
lua.execute(r'''
local r={}
reaper=r
local root="QA/MarineMCP/Render-00/"
local base=root.."snapshot.rpp"
local copy=root.."candidate1.rpp"
local master={id="M",name="Main",D_VOL=1}
local t={id="AA",name="A",D_VOL=.5,I_NCHAN=2,I_FXEN=1,IP_TRACKNUMBER=1}
local values,config,current,saved
function reset(case)
  fault=case
  t.I_FXEN,t.B_PHASE,t.parallel,t.enabled=1,0,0,true
  t.B_MAINSEND,t.rightIn,t.rightOut=1,1,2
  scans,saves,writes,opens,renders=0,0,0,0,0
  values,config,current,saved={[0]=.5,[1]=1},{},base,case=="occupied"
  master.D_VOL=1
end
function r.GetResourcePath() return root:sub(1,-2) end
function r.GetPlayState() return 0 end
function r.defer() end
function r.set_action_options() end
function r.time_precise() return 1 end
function r.MarineRead_Claim() return request end
function r.MarineRead_Reply(s) response=s end
function r.EnumProjects() return t,current end
function r.GetProjectStateChangeCount() return 1 end
function r.CountTracks() return 1 end
function r.GetTrack(_,i) assert(i==0);return t end
function r.GetMasterTrack() return master end
function r.GetTrackGUID(tr) return tr.id end
function r.GetSetMediaTrackInfo_String(tr,k,v,set) assert(not set);return true,tr.name end
function r.GetMediaTrackInfo_Value(tr,k) return tr[k] or 0 end
function r.GetTrackNumSends(track) return track==t and fault=="send" and 1 or 0 end
function r.GetTrackSendInfo_Value(track,category,idx,key)
  assert(track==t and category==0 and idx==0)
  if key=="P_DESTTRACK" then return master end
  if key=="D_VOL" and current==copy then return .1 end
  return 0
end
function r.GetParentTrack() end
function r.GetTrackStateChunk(tr) return true,tr.name end
function r.CountTrackMediaItems(tr)
  return tr==t and (fault=="midi" or fault=="selection") and 1 or 0
end
function r.GetTrackMediaItem(tr,i) assert(tr==t and i==0);return t end
function r.GetActiveTake(it) assert(it==t);return it end
function r.TakeIsMIDI() return true end
function r.GetItemStateChunk(it,_,set)
  assert(it==t and not set)
  local selection=(fault=="selection" and current==copy) and 1 or 0
  local pitch=(fault=="midi" and current==copy) and "40" or "48"
  return true,"<ITEM\nSEL "..selection.."\n<SOURCE MIDI\nE 0 90 "..pitch.." 48\nE 3 80 "..pitch.." 00\n>\n>"
end
function r.TimeMap_GetTimeSigAtTime() return 4,4,(current==copy and fault=="tempo") and 130 or 120 end
function r.CountTempoTimeSigMarkers() return 0 end
function r.ValidatePtr2(_,tr) return tr==t end
function r.TrackFX_GetCount(tr) return tr==t and 1 or 0 end
function r.TrackFX_GetIOSize() return 2,2,2 end
function r.TrackFX_GetPinMappings(tr,i,d,p)
  if p==1 then return d==0 and tr.rightIn or tr.rightOut,0 end
  return p==0 and 1 or 0,0
end
function r.TrackFX_GetFXGUID() return (current==copy and fault=="fx_guid") and "{DEF}" or "{ABC}" end
function r.TrackFX_GetFXName() scans=scans+1;return true,"Test" end
function r.TrackFX_GetNamedConfigParm(tr,idx,k)
  local value=({fx_ident="unit",fx_name="Test",parallel=tostring(tr.parallel)})[k]
  return value~=nil,value
end
function r.TrackFX_GetOffline() return false end
function r.TrackFX_GetEnabled(tr) return tr.enabled end
function r.TrackFX_SetEnabled(tr,idx,v) tr.enabled=v end
function r.TrackFX_GetNumParams() return 2 end
function r.TrackFX_GetParamName(tr,idx,k) return true,k==0 and "Wet" or "Other" end
function r.TrackFX_GetParamIdent(tr,idx,k) return true,k==0 and "control" or "mix" end
function r.TrackFX_GetParamFromIdent(tr,idx,id) return ({control=0,mix=1,[":wet"]=1,[":bypass"]=2})[id] or -1 end
function r.TrackFX_GetParamNormalized(tr,idx,k) return values[k] end
function r.TrackFX_GetFormattedParamValue(tr,idx,k) return true,tostring(values[k]) end
function r.TrackFX_SetParamNormalized(tr,idx,k,v) writes=writes+1;values[k]=v;return true end
function r.TrackFX_EndParamEdit()
  if fault=="during_edit" then t.parallel=1 end
  if fault=="edit_main" then t.B_MAINSEND=0 end
  if fault=="edit_in" then t.rightIn=2 end
  if fault=="edit_out" then t.rightOut=0 end
  if fault=="unexpected_bypass" then t.enabled=false end
  return true
end
function r.GetFXEnvelope() end
function r.Undo_BeginBlock2() end
function r.Undo_EndBlock2() end
function r.PreventUIRefresh() end
function r.Undo_CanUndo2() return "" end
function r.file_exists(path) return path==copy and saved end
function r.Main_SaveProjectEx(proj,path,opt)
  assert(path==copy and current==base and proj==t and opt==0 and not saved)
  saves=saves+1;saved=fault~="unsaved"
  if fault=="throw" then error("save failed") end
end
function r.Main_openProject(path)
  if path=="noprompt:"..base then current=base;return end
  assert(path=="noprompt:"..copy and saved)
  opens=opens+1
  if fault=="unopened" then return end
  current=fault=="wrongpath" and "elsewhere/candidate1.rpp" or copy
  if fault=="wet" then values[1]=1 end
  if fault=="skipped" then values[0]=.4 end
  if fault=="neighbour" then master.D_VOL=.95 end
  if fault=="chain" then t.I_FXEN=0 end
  if fault=="phase" then t.B_PHASE=1 end
  if fault=="parallel" then t.parallel=2 end
  if fault=="pin_in" then t.rightIn=2 end
  if fault=="pin_out" then t.rightOut=0 end
end
function r.GetSetProjectInfo(_,k,v,set) if set then config[k]=v end;return config[k] end
function r.GetSetProjectInfo_String(_,k,v,set) return true,root.."round1_00.wav" end
function r.Main_OnCommand(id)
  assert(id==42230)
  if fault=="requested_bypass" then assert(not t.enabled and values[1]==.5) end
  renders=renders+1;error("AT_RENDER",0)
end
function os.remove(path) assert(path==root.."1.request");return true end
function io.open(file,mode)
  assert(file==copy and saved and mode=="rb")
  return setmetatable({seek=function() return fault=="empty" and 0 or 100 end},{__close=function() end})
end
reset("")
''')
actions = assembled_actions()
# Drive the production entry synchronously, up to the render call, with no poller.
run = lua.execute(actions["Render.lua"].split("local round,last=0,0", 1)[0]+"\nreturn run")
invoke = lua.eval("function(f,s) local ok,e=pcall(f,1,s);return type(e)=='table' and e.error or e end")
prefix = "0123456789abcdef 0 "


def read(command):
    env.request, env.response = prefix+command, None
    lua.execute(actions["Read.lua"])
    return env.response


track = "t_0123456789ab_AA"
fx = track+"_fx_ABC"
params = json.loads(read(f"fx {track} {fx} 0 2 -"))["tracks"][0]["fx"][0]["parameters"]
assert [p["name"] for p in params] == ["Wet", "Other"]


def bits(x):
    return struct.pack(">d", x).hex()


def test(case, values, expected, saves, opens):
    env.reset(case)
    ops = "q,2,90,1,0,20 r,master,-,1"+"".join(
        f" p,{fx},{params[k]['param_ref']},{bits(0)},{bits(1)}" for k in values)
    if case == "requested_bypass":
        ops += f" b,{fx},1"
    response = read("prepare "+ops)
    assert "\n" in response, response
    proof = response.split("\n", 1)[0]
    request = f"trial {proof} "+",".join(map(bits, values.values()))+" "+ops
    env.scans = 0
    assert json.loads(read(request))["state"] == "candidate"
    assert (env.scans, env.writes, env.saves, env.opens) == (1, 0, 0, 0)
    env.scans = 0
    result = invoke(run, prefix+request)
    print(case, values, "got", result, "scans/writes/saves/loads/renders",
          env.scans, env.writes, env.saves, env.opens, env.renders)
    assert result == expected and env.renders == int(expected == "AT_RENDER")
    assert (env.saves, env.opens) == (saves, opens)
    assert env.writes == sum(v != [.5, 1.][k] for k, v in values.items())
    if values.get(1, 1) == 1:
        assert env.scans == 1


test("same", {1: 1}, "AT_RENDER", 0, 0)
test("name_only", {0: .1}, "AT_RENDER", 0, 0)
test("same_mix", {0: .1, 1: 1}, "AT_RENDER", 0, 0)
test("changed", {1: .5, 0: .2}, "AT_RENDER", 1, 1)
test("selection", {1: .5}, "AT_RENDER", 1, 1)
test("requested_bypass", {1: .5}, "AT_RENDER", 1, 1)
for mode, code, saved, opened in [
    ("occupied", "COPY_EXISTS", 0, 0),
    ("throw", "COPY_SAVE_FAILED", 1, 0),
    ("unsaved", "COPY_SAVE_FAILED", 1, 0),
    ("empty", "COPY_SAVE_FAILED", 1, 0),
    ("unopened", "COPY_REOPEN_FAILED", 1, 1),
    ("wrongpath", "COPY_REOPEN_FAILED", 1, 1),
    ("fx_guid", "STALE_FX", 1, 1),
    ("wet", "COPY_PARAM_CHANGED", 1, 1),
    ("skipped", "COPY_PARAM_CHANGED", 1, 1),
    ("neighbour", "COPY_RELOAD_CHANGED", 1, 1),
    ("chain", "COPY_RELOAD_CHANGED", 1, 1),
    ("phase", "COPY_RELOAD_CHANGED", 1, 1),
    ("parallel", "COPY_RELOAD_CHANGED", 1, 1),
    ("pin_in", "COPY_RELOAD_CHANGED", 1, 1),
    ("pin_out", "COPY_RELOAD_CHANGED", 1, 1),
    ("edit_main", "COPY_RELOAD_CHANGED", 0, 0),
    ("edit_in", "COPY_RELOAD_CHANGED", 0, 0),
    ("edit_out", "COPY_RELOAD_CHANGED", 0, 0),
    ("during_edit", "COPY_RELOAD_CHANGED", 0, 0),
    ("unexpected_bypass", "COPY_RELOAD_CHANGED", 0, 0),
    ("tempo", "COPY_RELOAD_CHANGED", 1, 1),
    ("send", "COPY_RELOAD_CHANGED", 1, 1),
    ("midi", "COPY_RELOAD_CHANGED", 1, 1),
]:
    test(mode, {0: .5, 1: 0}, code, saved, opened)
