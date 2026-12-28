"""Exercise the assembled sampler plan and journal without REAPER, files or a pipe."""
import json
from pathlib import Path
import sys

from lupa.lua54 import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
from build_lab import assemble_action

ACTION = assemble_action()
KEY = "0123456789abcdef" * 2
TRACK = f"t_{KEY[:12]}_" + "A" * 32
MODEL = r"""
local r={}
reaper=r
local t={fx={},B_MAINSEND=1,I_NCHAN=2,I_FXEN=1,IP_TRACKNUMBER=1}
local function id(n) return ("{%032X}"):format(n) end
local base="D:/测试/Media/"
local dll="R/Plugins/FX/reasamplomatic.dll<1920167789"
local ids={[3]="3:_Note_range_start",[4]="4:_Note_range_end"}
local names={[3]="Note range start",[4]="Note range end"}
for i=1,total do t.fx[i]={id=id(i),lo=36,hi=36,path=base.."old.wav"} end
fx=t.fx
writes,opens,closes=0,0,0
function r.set_action_options() end
function r.defer(f) f() end
function r.time_precise() return 0 end
function r.MarineRead_Claim() local q=query;query=nil;return q end
function r.MarineRead_Reply(s) reply=s end
function r.EnumProjects() return t,unsaved and "" or "D:/测试/session.rpp" end
function r.GetProjectStateChangeCount() return writes end
function r.GetPlayState() return 0 end
function r.GetGlobalAutomationOverride() return -1 end
function r.GetExtState() return "" end
function r.CountTracks() return 1 end
function r.GetTrack() return t end
function r.GetTrackGUID() return "{"..("A"):rep(32).."}" end
function r.GetParentTrack() end
function r.GetSetMediaTrackInfo_String() return true,"Keys" end
function r.GetMediaTrackInfo_Value(_,key) return t[key] or 0 end
function r.ValidatePtr2(p,o,kind) return p==t and o==t and kind=="MediaTrack*" end
function r.GetExePath() return "R" end
function r.GetFXEnvelope() return envelope end
function r.TrackFX_GetCount() return #fx end
function r.TrackFX_GetFXGUID(_,k) return fx[k+1].id end
function r.TrackFX_GetEnabled() return true end
function r.TrackFX_GetOffline() return offline or false end
function r.TrackFX_GetFXName() return true,"Keys" end
function r.TrackFX_GetIOSize() return 3,0,2 end
function r.TrackFX_GetPinMappings(_,_,_,p) return p<2 and 1<<p or 0,0 end
function r.TrackFX_GetPresetIndex() return -1,0 end
function r.TrackFX_GetPreset() return true,"" end
function r.TrackFX_GetNamedConfigParm(_,k,key)
  if key=="parallel" then return true,"0" end
  local p=fx[k+1].path
  if key=="FILE" or key=="FILE0" then return p~=nil,p end
  local v=({fx_ident=foreign or dll,fx_type="VSTi",fx_name="Sampler",MODE="1",
            FILE1=extra,FILE2=gap,["param.3.mod.active"]=mod,["param.4.plink.active"]=link})[key]
  return v~=nil,v
end
function r.TrackFX_GetNumParams() return 5 end
function r.TrackFX_GetParamName(_,_,i) return true,names[i] or "Tone" end
function r.TrackFX_GetParamIdent(_,_,i) return true,ids[i] or tostring(i) end
function r.TrackFX_GetParamFromIdent(_,_,key) return wrong and -1 or tonumber(key:sub(1,1)) end
function r.TrackFX_GetParamNormalized(_,k,i)
  local x=fx[k+1]
  return (i==3 and x.lo or i==4 and x.hi or 1)/127
end
function r.TrackFX_FormatParamValueNormalized(_,_,_,x) return true,tostring(math.floor(x*127+.5)) end
function r.TrackFX_GetFormattedParamValue(t,k,i)
  return r.TrackFX_FormatParamValueNormalized(t,k,i,r.TrackFX_GetParamNormalized(t,k,i))
end
function r.MarineRead_Sample(name)
  if name~="old.wav" and name~="new.wav" then return "ERR SAMPLE_MISSING" end
  local hash=name=="old.wav" and "a" or (changed and "c" or "b")
  return "OK "..hash:rep(64).." "..("d"):rep(64).." 24044 1 48000 12000"
end
function r.TrackFX_SetNamedConfigParm(_,k,key,value)
  writes=writes+1
  if key=="DONE" then return not refused end
  assert(key=="FILE0")
  fx[k+1].path=value
  return true
end
function r.TrackFX_SetParamNormalized(_,k,i,value)
  writes=writes+1
  local x=fx[k+1]
  if stop==i and fault=="unchanged" then return false end
  local v=math.floor(value*127+.5)
  if stop==i and fault=="different" then v=v+1 end
  if i==3 then x.lo=v else assert(i==4);x.hi=v end
  assert(x.lo<=x.hi)
  if stop==i and fault=="throw" then error("after assignment") end
  return not (stop==i and fault=="false")
end
function r.TrackFX_EndParamEdit() return true end
function r.Undo_BeginBlock2() opens=opens+1 end
function r.Undo_EndBlock2(_,label) closes=closes+1;title=label end
function r.Undo_CanUndo2() return title end
function r.PreventUIRefresh() end
function r.TrackList_AdjustWindows() end
function r.UpdateArrange() end
"""


def spec(index=1, file="new.wav", low=40, high=40):
    value = file.encode().hex() if file else "-"
    return f"sample,{TRACK}_fx_{index:032X},{value},{low},{high}"


def fixture(count=1, extend=""):
    runtime = LuaRuntime(unpack_returned_tuples=True)
    g = runtime.globals()
    g.total = count
    runtime.execute(MODEL + extend)
    run = runtime.compile(ACTION)

    def call(command):
        g.query, g.reply = KEY + " 0 " + command, None
        run()
        lines = g.reply.split("\n")
        proof = lines.pop(0) if len(lines) > 1 else None
        assert "D:/" not in lines[0] and "D:\\\\" not in lines[0]
        result = json.loads(lines[0])
        assert result.get("error") not in ("READ_FAILED", "WRITE_FAILED"), result
        assert g.opens == g.closes
        return result, proof

    return g, call


def commit(call, ops):
    before, proof = call("prepare " + ops)
    assert proof and not before["writes_performed"], before
    checked, again = call(f"verify {proof} {ops}")
    assert again == proof and checked["changes"] == before["changes"]
    return call(f"commit {proof} {ops}")[0]


for field, value, blocked in (
    ("unsaved", True, "SAVE_PROJECT_FIRST"), ("offline", True, "FX_OFFLINE"),
    ("foreign", "Other/reasamplomatic.dll<1920167789", "SAMPLE_UNSUPPORTED"),
    ("mod", "1", "PARAM_CONTROLLED"), ("link", "1", "PARAM_CONTROLLED"),
    ("envelope", True, "PARAM_CONTROLLED"), ("wrong", True, "SAMPLE_KEYS_UNAVAILABLE"),
    ("extra", "D:/测试/Media/new.wav", "SAMPLE_MULTIPLE"),
    ("gap", "D:/测试/Media/new.wav", "SAMPLE_LIST_INCOMPLETE"),
):
    g, call = fixture()
    g[field] = value
    result, _ = call("batch " + spec())
    assert result["error"] == blocked and g.writes == g.opens == 0, result

g, call = fixture()
for ops, code in [(spec(file="absent.wav"), "SAMPLE_MISSING"), (spec(low=41), "INVALID_KEY_RANGE"),
                  (spec() + " " + spec(), "DUPLICATE_OPERATION")]:
    assert call("batch " + ops)[0]["error"] == code
_, proof = call("prepare " + spec())
g.changed = True
assert call(f"verify {proof} " + spec())[0]["error"] == "PLAN_CHANGED"
g.fx[1].path = None
assert call("batch " + spec())[0]["error"] == "SAMPLE_EMPTY"
assert g.writes == g.opens == 0
assert commit(call, spec(file=None))["state"] == "applied" and g.fx[1].path is None

for i in (3, 4):
    for fault in ("unchanged", "false", "throw", "different"):
        g, call = fixture()
        g.stop, g.fault = i, fault
        result = commit(call, spec())
        x = g.fx[1]
        assert x.path.endswith("old.wav")
        if fault == "unchanged":
            assert result["state"] == "rolled_back" and x.lo == x.hi == 36, result
        else:
            assert result["state"] == "partial" and result["remaining_steps"] == [1], result
            actual = x.lo if i == 3 else x.hi
            assert actual == 40 + (fault == "different")
            assert result["sample_remaining"][0]["observed"]["key_start" if i == 3 else "key_end"] == actual
g, call = fixture()
g.refused = True
result = commit(call, spec())
assert result["state"] == "partial" and result["sample_remaining"][0]["slot_unrestored"]
assert g.writes == 2 and g.fx[1].path.endswith("new.wav")
print("Stock identity, controls, stale source, slot and key guards, two-endpoint handoff and DONE refusal OK")

# Keep the values identical while a new FX acquires an envelope or a link.
# Also switch an untouched field after a successful setter readback.
HANDOFF = r"""
local config,value,assign=r.TrackFX_GetNamedConfigParm,r.TrackFX_GetParamNormalized,r.TrackFX_SetNamedConfigParm
function r.EnumInstalledFX(i) return i==0,"VSTi: ReaSamplOmatic5000 (Cockos)",dll end
function r.TrackFX_AddByName(_,name)
  if fx[1] then
    if hand~="none" then fx[1].hand=hand end
    return -1
  end
  writes=writes+1
  fx[1]={id=id(1),lo=0,hi=127,eq=name=="VST: ReaEQ (Cockos)"}
  return 0
end
function r.TrackFX_Delete(_,k) table.remove(fx,k+1);writes=writes+1;return true end
function r.GetFXEnvelope(_,k,i,create)
  assert(not create)
  if i==1 and fx[k+1].hand=="env" then return fx[k+1] end
end
function r.TrackFX_GetNamedConfigParm(t,k,key)
  local x=fx[k+1]
  if key=="fx_ident" and x.eq then return true,"R/Plugins/FX/ReaEQ.dll" end
  if key=="param.1.mod.active" then return true,x.hand=="mod" and "1" or "0" end
  if key=="param.1.plink.active" then return true,x.hand=="link" and "1" or "0" end
  return config(t,k,key)
end
function r.TrackFX_SetNamedConfigParm(t,k,key,v)
  local ok=assign(t,k,key,v)
  if key=="DONE" and post then armed=true;post=false end
  return ok
end
function r.TrackFX_GetParamNormalized(t,k,i)
  if armed and i==0 then
    armed=false
    if hand=="file" then fx[k+1].path="D:/other/new.wav" else fx[k+1].lo=41 end
  end
  return (string.unpack("f",string.pack("f",value(t,k,i))))
end
"""
for hand, kind in (("none", "init"), ("env", "init"), ("mod", "bare"), ("link", "eq"),
                   ("file", "post"), ("key", "post"), ("key", "next")):
    g, call = fixture(0, HANDOFF)
    token = call("fx installed - - - 0 64 -")[0]["installed"][0]["plugin_ref"]
    g.hand, g.post = hand, kind in ("post", "next")
    ops = f"x,{TRACK}," + ("ReaEQ" if kind == "eq" else token)
    if kind in ("init", "post", "next"):
        ops += ",sample," + "new.wav".encode().hex() + (",36,37" if kind == "init" else
                                                      ",36,-" if kind == "next" else ",-,-")
    if not g.post:
        ops += f" x,{TRACK},ReaEQ"
    result = commit(call, ops)
    if hand == "none":
        assert result["state"] == "rolled_back" and not len(g.fx), result
    else:
        assert result["state"] == "partial" and result["remaining_steps"] == [1] and len(g.fx) == 1, result
        if hand == "file":
            assert g.fx[1].path == "D:/other/new.wav"
        elif hand == "key":
            assert g.fx[1].lo == 41
        else:
            assert g.fx[1].hand == hand
print("New FX: untouched controls, post-read file and key takeovers, clean rollback OK")

for handoff in (False, True):
    g, call = fixture(1, HANDOFF)
    x = g.fx[1]
    x.lo, x.hi, g.hand, g.post = 0, 127, "key", handoff
    result = commit(call, spec(low=36, high="-"))
    assert x.hi == 127
    if handoff:
        assert result["state"] == "partial" and result["remaining_steps"] == [1], result
        assert x.lo == 41 and x.path.endswith("old.wav") and g.writes == 4
        row = result["sample_remaining"][0]
        assert row["key_start_unrestored"] and not row["key_end_unrestored"] and not row["slot_unrestored"]
        assert row["observed"]["key_start"] == 41 and row["observed"]["file"] == "old.wav"
    else:
        assert result["state"] == "applied" and x.lo == 36 and x.path.endswith("new.wav") and g.writes == 3
print("Existing FX: keep a later key edit and restore only the acknowledged slot OK")

# Two distinct objects with identical audio and a third with different content.
# No directory or file may be inferred from the basename, bytes or slot index.
NESTED = r"""
local sample=r.MarineRead_Sample
local assign=r.TrackFX_SetNamedConfigParm
local resources={
  ["鼓 组/Kit A/底鼓 01.wav"]={"1","a"},
  ["鼓 组/Kit B/底鼓 01.wav"]={"2","a"},
  ["KitC/底鼓 01.wav"]={"3","b"}
}
fx[1].path=base.."鼓 组/Kit A/底鼓 01.wav"
function r.MarineRead_Sample(name)
  assert(not name:find("\\",1,true) and not name:find("..",1,true))
  local x=resources[name]
  if not x then return sample(name) end
  local token=(moved and x[1]=="2") and "4" or x[1]
  return "OK "..x[2]:rep(64).." "..token:rep(64).." 24044 1 48000 12000"
end
function r.TrackFX_SetNamedConfigParm(t,k,key,path)
  if key=="FILE0" and misdirect then path=base.."鼓 组/Kit A/底鼓 01.wav" end
  return assign(t,k,key,path)
end
"""
a, b, c = "鼓 组/Kit A/底鼓 01.wav", "鼓 组/Kit B/底鼓 01.wav", "KitC/底鼓 01.wav"
g, call = fixture(2, NESTED)
ops = spec(file=b.replace("/", "\\"), low="-", high="-") + " " + spec(2, c)
plan, proof = call("prepare " + ops)
assert proof and not g.writes and not g.opens, plan
change = plan["changes"][0]["sample"]
assert change["before"]["file"] == a and change["after"]["file"] == b
assert change["before"]["sha256"] == change["after"]["sha256"]
assert all("Media/"+name in plan["confirmation_text"] for name in (a, b, c))
g.moved = True
assert call(f"verify {proof} " + ops)[0]["error"] == "PLAN_CHANGED"
g.moved = False
assert g.opens == g.writes == 0
result = commit(call, ops)
assert result["state"] == "applied" and g.opens == 1, result
assert [item["sample"]["file"] for item in result["verified"]] == [b, c]
assert [g.fx[i].path.replace("\\", "/") for i in (1, 2)] == ["D:/测试/Media/"+n for n in (b, c)]
assert call("batch " + ops)[0]["state"] == "already_satisfied"
# The previous project's digest must be checked even for an apparent no-op.
# Given the wrong content at the right path, reject the entire plan at preview.
assert [v["sample"]["instance_guid"] for v in result["verified"]] == [g.fx[i].id for i in (1, 2)]
g, call = fixture(2, NESTED)
first = spec(2, c) + "," + "b"*64
same = spec(file=a, low=36, high=36)
result = call(f"batch {first} {same}," + "c"*64)[0]
assert result["error"] == "SAMPLE_HASH_MISMATCH" and result["operation_index"] == 2
assert result["path"] == ["operations", 1, "if_sha256"] and g.writes == g.opens == 0
for invalid in (spec(file=None) + "," + "a"*64, same+",", same+","+"a"*63, same+","+"z"*64):
    assert call("batch "+invalid)[0]["error"] == "BAD_QUERY"
assert call("batch "+same+","+"a"*64)[0]["state"] == "already_satisfied" and not g.opens
assert commit(call, first)["verified"][0]["sample"]["sha256"] == "b"*64
g, call = fixture(2, NESTED)
result = call("batch " + spec(file=a, low=36, high=36) + " " + spec(2, "missing/底鼓 01.wav"))[0]
assert result["error"] == "SAMPLE_MISSING" and result["operation_index"] == 2 and not g.writes
assert result["path"] == ["operations", 1, "file"]
g2, call2 = fixture(0, HANDOFF)
token = call2("fx installed - - - 0 64 -")[0]["installed"][0]["plugin_ref"]
adds = " ".join(f"x,{TRACK},{token},sample,{name.encode().hex()},36,36" for name in ("new.wav", b))
result = call2("batch " + adds)[0]
assert result["error"] == "SAMPLE_MISSING" and result["operation_index"] == 2
assert result["path"] == ["operations", 1, "sample", "file"] and g2.opens == g2.writes == 0
result = call2("batch " + adds.split()[0] + "," + "a"*64)[0]
assert result["error"] == "SAMPLE_HASH_MISMATCH" and result["operation_index"] == 1
assert result["path"] == ["operations", 0, "sample", "if_sha256"] and g2.opens == g2.writes == 0
for folder in ("D:/测试/MediaX/", "D:/other/Media/", "D:/测试/Media/../"):
    g.fx[1].path = folder+a
    result = call("batch "+spec(file=b))[0]
    assert result["error"] == "SAMPLE_OUTSIDE_PROJECT" and result["path"] == ["operations", 0, "fx_ref"]
assert g.opens == g.writes == 0
g, call = fixture(1, NESTED)
g.misdirect = True
result = commit(call, spec(file=b))
assert result["state"] == "partial" and result["error"] == "SAMPLE_READBACK_FAILED", result
assert result["sample_remaining"][0]["observed"]["file"] == a and g.writes == 1
print("Media-relative names, immutable resources, no basename fallback and wrong-slot readback OK")

g, call = fixture(101)
for start in range(1, 102, 32):
    indices = range(start, min(start + 32, 102))
    ops = " ".join(spec(k) for k in indices)
    result = commit(call, ops)
    assert result["state"] == "applied" and len(result["verified"]) == len(indices)
    assert call("batch " + ops)[0]["state"] == "already_satisfied"
    for k, item in zip(indices, result["verified"], strict=True):
        assert item["fx_ref"].endswith(f"{k:032X}") and item["sample"]["file"] == "new.wav"
        assert g.fx[k].lo == g.fx[k].hi == 40
assert g.writes == 404 and g.opens == 4
print("101 distinct existing samplers in 32 + 32 + 32 + 5 independent plans, repeated previews did not write")

# In-memory host replies only. Never open folders or simulate a user selection.
ROOTS = r"""
root="sr_"..("a"):rep(32)
folder="鼓 组/Kit"
reads,late=0,0
function r.GetProjectName() return "Test" end
function r.IsProjectDirty() return 0 end
function r.GetCursorPosition() return 0 end
function r.TimeMap_GetTimeSigAtTime() return 4,4,120 end
function r.TimeMap2_timeToQN() return 0 end
function r.GetProjectLength() return 1 end
function r.GetAppVersion() return "Test" end
local sample,config,key=r.MarineRead_Sample,r.TrackFX_SetNamedConfigParm,r.TrackFX_SetParamNormalized
function r.MarineRead_Sample(name)
  if name=="!" then return lost and "ERR SAMPLE_ROOT_UNAVAILABLE" or "OK" end
  if name=="?" then
    if legacy then return "ERR INVALID_MEDIA_NAME" end
    return lost and "ERR SAMPLE_ROOT_UNAVAILABLE" or "ROOT "..root.." "..folder
  end
  if not name:find("|",1,true) then return sample(name) end
  reads=reads+1
  if lost then late=late+1;return "ERR SAMPLE_ROOT_UNAVAILABLE" end
  if name:sub(1,#root+1)~=root.."|" then return "ERR SAMPLE_ROOT_UNAVAILABLE" end
  if name:sub(#root+2)~="new.wav" then return "ERR SAMPLE_MISSING" end
  return "OK "..("b"):rep(64).." "..(swapped and "e" or "c"):rep(64).." 24044 1 48000 12000"
end
function r.TrackFX_SetNamedConfigParm(t,k,field,value)
  local ok=config(t,k,field,value)
  if field==revoke then lost=true end
  return ok
end
function r.TrackFX_SetParamNormalized(t,k,i,v)
  if k==1 and fail then
    if handover then fx[1].path=base.."new.wav" end
    if revoke=="later" then lost=true end
    return false
  end
  local ok=key(t,k,i,v)
  if revoke=="key" then lost=true end
  return ok
end
"""
g, call = fixture(2, ROOTS)
selected = spec(low="-", high="-") + "," + g.root
extra = "D:/测试/" + g.folder + "/new.wav"
lookup = f"fx {TRACK} {TRACK}_fx_{1:032X} 0 8 -"
title, query = fixture(1, ROOTS + """
local get=r.TrackFX_GetNamedConfigParm
function r.TrackFX_GetNamedConfigParm(t,k,key)
  if key=="renamed_name" and alias then return true,alias end
  return get(t,k,key)
end
function r.TrackFX_GetFXName() return true,caption or ("声"):rep(16)..string.char(0xe5) end
""")
assert query(lookup)[0]["tracks"][0]["fx"][0]["name"] == "ReaSamplOmatic5000"
_, title_proof = query("prepare " + selected)
title.caption = "Private file"
assert query(f"verify {title_proof} " + selected)[0]["error"] == "PLAN_CHANGED"
assert "Private file" not in json.dumps(query(lookup)[0])
title.alias = "My sampler"
assert query(lookup)[0]["tracks"][0]["fx"][0]["name"] == title.alias
assert not title.writes
assert call("project")[0]["sample_root"] == dict(root_ref=g.root, folder=g.folder)
for bad in ("", "/Kit", "Kit/../Drums", "C:/Kit", "mEdIa/Kit", "Media", "Kit//A", "Kit\nA"):
    g.folder = bad
    assert "sample_root" not in call("project")[0]
g.folder = "鼓 组/Kit"
g.unsaved = True
assert "sample_root" not in call("project")[0]
g.unsaved = False
for mode in ("legacy", "lost"):
    g[mode] = True
    assert "sample_root" not in call("project")[0]
    for name in ("new.wav", "missing.wav"):
        denied = call("batch " + spec(file=name) + "," + g.root)[0]
        assert denied["error"] == "SAMPLE_ROOT_UNAVAILABLE" and denied["path"][-1] == "root_ref"
    assert call("batch " + spec())[0]["state"] == "previewed"
    g[mode] = False
for bad in (spec(file=None) + "," + g.root, selected[:-1], selected + "," + g.root):
    assert call("batch " + bad)[0]["error"] == "BAD_QUERY"
for reserved in (g.root + "|new.wav", "?", "!"):
    assert call("batch " + spec(file=reserved))[0]["error"] == "INVALID_MEDIA_NAME"
assert not g.reads and not g.writes and not g.opens
assert call("batch " + spec(file="missing.wav") + "," + g.root)[0]["error"] == "SAMPLE_MISSING"
plan, proof = call("prepare " + selected)
assert g.folder + "/new.wav" in plan["confirmation_text"] and g.root in plan["confirmation_text"]
assert plan["changes"][0]["sample"]["after"]["root_ref"] == g.root
g.swapped = True
assert call("verify " + proof + " " + selected)[0]["error"] == "PLAN_CHANGED"
g.swapped = False
g.root = "sr_" + "b"*32
assert call("commit " + proof + " " + selected)[0]["error"] == "SAMPLE_ROOT_UNAVAILABLE"
assert g.writes == g.opens == 0
g.root = "sr_" + "a"*32
g.fx[1].path, g.fx[2].path = "D:/测试/Media/new.wav", extra
back = spec(2, low="-", high="-")
result = commit(call, selected + " " + back)
one, two = (row["sample"] for row in result["verified"])
assert one["root_ref"] == g.root and one["folder"] == g.folder and "root_ref" not in two
assert one["file"] == two["file"] and one["sha256"] == two["sha256"]
assert g.fx[1].path.replace("\\", "/") == extra and g.fx[2].path.replace("\\", "/") == "D:/测试/Media/new.wav"
assert call("batch " + selected)[0]["state"] == "already_satisfied"
assert call("batch " + spec(low=36, high=36) + "," + "a"*64 + "," + g.root)[0]["error"] == "SAMPLE_HASH_MISMATCH"
slot = call(lookup)[0]["tracks"][0]["fx"][0]["sampler"]["slots"][0]
assert (slot["root_ref"], slot["folder"], slot["file"]) == (g.root, g.folder, "new.wav")
key_only = spec(file=None)
g.fx[1].path = extra.replace("Kit/", "KitX/")
count = g.reads
assert call("batch " + key_only)[0]["error"] == "SAMPLE_OUTSIDE_PROJECT"
g.fx[1].path = extra
assert call("batch " + selected.replace(g.root, "sr_" + "c"*32))[0]["error"] == "SAMPLE_ROOT_UNAVAILABLE"
assert g.reads == count
_, proof = call("prepare " + key_only)
g.root = "sr_" + "b"*32
assert call("verify " + proof + " " + key_only)[0]["error"] == "PLAN_CHANGED"
assert commit(call, key_only)["verified"][0]["sample"]["root_ref"] == g.root
g.lost = True
assert call("batch " + key_only)[0]["error"] == "SAMPLE_OUTSIDE_PROJECT"
slot = call(lookup)[0]["tracks"][0]["fx"][0]["sampler"]["slots"][0]
assert slot == dict(slot=0, error="SAMPLE_OUTSIDE_PROJECT") and not g.late
print("Sampler root identity, old host, cross-root swap, same bytes, key-only proof and lookup OK")

for revoke in (None, "DONE"):
    g, call = fixture(0, HANDOFF + ROOTS)
    g.revoke = revoke
    token = call("fx installed - - - 0 64 -")[0]["installed"][0]["plugin_ref"]
    init = f"x,{TRACK},{token},sample," + "new.wav".encode().hex() + ",-,-," + g.root
    result = commit(call, init)
    if revoke:
        assert result["state"] == "partial" and result["remaining_steps"] == [1]
        assert result["sample_remaining"][0]["error"] == "SAMPLE_ROOT_UNAVAILABLE"
    else:
        assert result["state"] == "applied" and result["verified"][0]["sample"]["root_ref"] == g.root
    assert len(g.fx) == 1 and not g.late and g.writes == 3
    assert g.fx[1].path.replace("\\", "/") == extra
for revoke in ("FILE0", "DONE", "key", "later"):
    g, call = fixture(2, ROOTS)
    g.revoke, g.fail = revoke, True
    result = commit(call, spec() + "," + g.root + " " + spec(2, file=None))
    assert result["state"] == "partial" and result["remaining_steps"] == [1]
    assert result["sample_remaining"][0]["error"] == "SAMPLE_ROOT_UNAVAILABLE"
    if revoke != "later":
        assert result["error"] == "SAMPLE_ROOT_UNAVAILABLE"
    assert g.lost and not g.late and g.writes == dict(FILE0=1, DONE=2, key=3, later=4)[revoke]
    assert g.fx[1].path.replace("\\", "/") == extra and g.fx[2].path.endswith("old.wav")
for handover in (False, True):
    g, call = fixture(2, ROOTS)
    g.fail, g.handover = True, handover
    result = commit(call, selected + " " + spec(2, file=None))
    assert result["state"] == ("partial" if handover else "rolled_back")
    assert g.fx[1].path.replace("\\", "/") == "D:/测试/Media/" + ("new.wav" if handover else "old.wav")
    if handover:
        assert "root_ref" not in result["sample_remaining"][0]["observed"]
for revoke in (None, "later"):
    g, call = fixture(2, ROOTS)
    g.fx[1].path, g.fail, g.revoke = extra, True, revoke
    result = commit(call, spec(low="-", high="-") + " " + spec(2, file=None))
    assert result["state"] == ("partial" if revoke else "rolled_back") and not g.late
    assert g.fx[1].path.replace("\\", "/") == ("D:/测试/Media/new.wav" if revoke else extra)
    if revoke:
        row = result["sample_remaining"][0]
        assert row["error"] == "SAMPLE_ROOT_UNAVAILABLE" and "observed" not in row
        assert row["fx_ref"].endswith(f"{1:032X}") and row["operation_index"] == 1
print("Explicit root initialization, stop on revocation, rollback and cross-root takeover OK")
