"""Exercise the assembled Action with changing container addresses and colliding old slots."""
import json
from pathlib import Path
import struct
import sys

from lupa.lua54 import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
from build_lab import assemble_action

ACTION = assemble_action()
KEY = "0123456789abcdef" * 2
TRACK = f"t_{KEY[:12]}_" + "A" * 32
MODEL = r"""
local r,t={},{IP_TRACKNUMBER=1,I_FXEN=1,I_NCHAN=2,B_MAINSEND=1}
reaper=r
local function fx(id,ident)
  return {id=("{%032X}"):format(id),ident=ident,on=true,value=.5,lo=36,hi=36,file="D:/QA/Media/a.wav"}
end
local dll="R/Plugins/FX/reasamplomatic.dll<1920167789"
local outer,inner=fx(1,"Container"),fx(2,"Container")
target,twin=fx(4,dll),fx(3,dll)
local leaves={twin,target}
top={outer,fx(5,dll)}
-- With 2 then 4 top-level slots, the old target address is the new
-- neighbor address. Swapping the pair would even preserve the old GUID there.
local function addr(j) return 0x2000001+(1+2*j)*(#top+1) end
local function at(k)
  if k==addr(0) then return inner end
  for j,x in ipairs(leaves) do if k==addr(j) then return x end end
  return top[k+1]
end
local function edit(k)
  edits=edits+1
  assert(at(k)==target)
  return target
end
edits,opens,closes,wrongEnd,underAuto=0,0,0,0,0
local function checkWriting()
  if t.I_AUTOMODE==3 then underAuto=underAuto+1 end
end
function r.set_action_options() end
function r.defer(f) f() end
function r.time_precise() return 0 end
function r.MarineRead_Claim() local q=query;query=nil;return q end
function r.MarineRead_Reply(s) reply=s end
function r.EnumProjects() return t,"D:/QA/test.rpp" end
function r.GetProjectStateChangeCount() return edits+#top end
function r.GetPlayState() return 0 end
function r.GetGlobalAutomationOverride() return -1 end
function r.GetExtState() return "" end
function r.CountTracks() return 1 end
function r.GetTrack() return t end
function r.GetTrackGUID() return "{"..("A"):rep(32).."}" end
function r.GetParentTrack() end
function r.GetSetMediaTrackInfo_String() return true,"Track" end
function r.GetMediaTrackInfo_Value(_,key) return t[key] or 0 end
function r.ValidatePtr2(p,o,kind) return p==t and o==t and kind=="MediaTrack*" end
function r.GetExePath() return "R" end
function r.GetFXEnvelope(_,_,_,create) assert(not create) end
function r.TrackFX_GetCount() return #top end
function r.TrackFX_GetFXGUID(_,k) local x=at(k);return x and x.id end
function r.TrackFX_GetEnabled(_,k) return at(k).on end
function r.TrackFX_GetOffline(_,k) return at(k).offline or false end
function r.TrackFX_GetFXName(_,k) return true,at(k).ident=="Container" and "Container" or "Twin" end
function r.TrackFX_GetIOSize() return 3,0,2 end
function r.TrackFX_GetPinMappings(_,_,_,p) return p<2 and 1<<p or 0,0 end
function r.TrackFX_GetPresetIndex() return -1,0 end
function r.TrackFX_GetPreset() return true,"" end
function r.TrackFX_GetNamedConfigParm(_,k,key)
  if key=="parallel" then return true,"0" end
  local x=at(k)
  local v=({fx_ident=x.ident,fx_type="VSTi",fx_name="Twin",MODE="1",FILE=x.file,FILE0=x.file})[key]
  if key=="container_count" then
    if x==outer then v="1" elseif x==inner then v=tostring(#leaves) end
  elseif key:match("^container_item%.") then
    v=tostring(addr(x==outer and 0 or 1+tonumber(key:match("%d+$"))))
  elseif x==inner and mode=="mapped" and #top==4 and key=="container_map.get."..addr(2)..".0" then
    v="0"
  end
  return v~=nil,v
end
local keys={"0:_Volume",":bypass","Other","3:_Note_range_start","4:_Note_range_end"}
local names={"Volume","Bypass","Other","Note range start","Note range end"}
function r.TrackFX_GetNumParams() return #keys end
function r.TrackFX_GetParamFromIdent(_,_,key)
  for j,v in ipairs(keys) do if v==key then return j-1 end end
  return -1
end
function r.TrackFX_GetParamIdent(_,_,i) return true,keys[i+1] end
function r.TrackFX_GetParamName(_,_,i) return true,names[i+1] end
function r.TrackFX_GetParamNormalized(_,k,i)
  local x=at(k)
  if mode=="protect" and #top==3 and x==target and i==0 then t.I_AUTOMODE=3 end
  return i==0 and x.value or i==3 and x.lo/127 or i==4 and x.hi/127 or 0
end
function r.TrackFX_GetParam(_,k,i) return r.TrackFX_GetParamNormalized(t,k,i),0,1 end
function r.TrackFX_FormatParamValueNormalized(_,k,i,v)
  if mode=="fine" and i==0 then return true,string.format("%.2f Hz",v*20000) end
  if mode=="display" and #top>2 and at(k)==target and i==0 then v=v/2 end
  return true,tostring(math.floor(v*127+.5))
end
function r.TrackFX_GetFormattedParamValue(_,k,i)
  return r.TrackFX_FormatParamValueNormalized(t,k,i,r.TrackFX_GetParamNormalized(t,k,i))
end
function r.MarineRead_Sample(name)
  assert(name=="a.wav" or name=="b.wav")
  local h=name:sub(1,1):rep(64)
  return "OK "..h.." "..h.." 24044 1 48000 12000"
end
function r.TrackFX_SetNamedConfigParm(_,k,key,v)
  checkWriting()
  local x=edit(k)
  if key=="FILE0" then x.file=v else assert(key=="DONE") end
  if mode=="stage" then t.I_AUTOMODE=3 end
  return true
end
function r.TrackFX_SetParamNormalized(_,k,i,v)
  checkWriting()
  local x=edit(k)
  if i==0 then x.value=v else x[i==3 and "lo" or "hi"]=math.floor(v*127+.5) end
  assert(x.lo<=x.hi)
  if mode=="swap" then leaves={target,twin} end
  return true
end
function r.TrackFX_EndParamEdit(_,k)
  if at(k)~=target then wrongEnd=wrongEnd+1 end
  return true
end
function r.TrackFX_SetEnabled(_,k,v) checkWriting();edit(k).on=v end
function intervene(how)
  if how=="move" then leaves={target,twin}
  elseif how=="parent" then inner.id=fx(9).id
  elseif how=="ident" then inner.ident="Other"
  elseif how=="offline" then outer.offline=true
  elseif how=="leaf" then leaves[2]=fx(9,dll)
  elseif how=="sibling" then leaves[3]=fx(9,dll)
  elseif how=="hand" then target.on=false end
end
function r.TrackFX_AddByName()
  if #top==4 then
    if mode=="take" then target.value=.875 end
    if mode=="retain" then top[4].value=.75 end
    if mode=="automation" then t.I_AUTOMODE=3 end
    if mode=="near" then target.value=.5+2^-21 end
    return -1
  end
  top[#top+1]=fx(#top+4,"R/Plugins/FX/ReaComp.dll")
  if #top==4 then
    intervene(mode)
    if mode=="move" then assert(at(0x2000010)==target) end
  elseif mode=="tiny" then target.value=.5+2^-21
  elseif mode=="late" then target.value=.25+2^-21
  end
  return #top-1
end
function r.TrackFX_Delete(_,k) checkWriting();assert(k>=2);table.remove(top,k+1);return true end
function r.Undo_BeginBlock2() opens=opens+1 end
function r.Undo_EndBlock2(_,s) closes=closes+1;title=s end
function r.Undo_CanUndo2() return title end
function r.PreventUIRefresh() end
function r.TrackList_AdjustWindows() end
function r.UpdateArrange() end
"""


def run(sequence, mode="normal", during=None):
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(MODEL)
    g, execute = lua.globals(), lua.compile(ACTION)
    g.mode = mode

    def call(command):
        g.query, g.reply = KEY + " 0 " + command, None
        execute()
        lines = g.reply.split("\n", 2)
        proof = lines.pop(0) if len(lines) > 1 else None
        return json.loads(lines[0]), proof

    rows = call("fx " + TRACK)[0]["tracks"][0]["fx"]
    ref = rows[3]["fx_ref"]
    assert ref.endswith("04") and rows[2]["name"] == rows[3]["name"]
    param = call(f"fx {TRACK} {ref} 0 5 -")[0]["tracks"][0]["fx"][0]["parameters"][0]["param_ref"]
    ops = dict(A=f"x,{TRACK},ReaComp", B=f"b,{ref},1", E=f"b,{ref},0",
               P=f"p,{ref},{param}," + struct.pack(">d", .25).hex(),
               D=f"u,{ref},{param}," + b"64".hex(), C=f"a,fx,{ref},{param},0,500,clear,-",
               F=f"u,{ref},{param}," + b"10000.01 Hz".hex(),
               S=f"sample,{ref}," + b"b.wav".hex() + ",40,41",
               N=f"sample,{ref}," + b"a.wav".hex() + ",36,36")
    plan = " ".join(ops[k] for k in sequence)
    before, proof = call("prepare " + plan)
    assert before["state"] == "previewed" and proof
    assert call(f"verify {proof} {plan}")[1] == proof
    assert not g.opens and not g.edits and len(g.top) == 2
    if during:
        g.intervene(during)
    result = call(f"commit {proof} {plan}")[0]
    print(sequence, during or mode, result["state"], result.get("error"), result.get("restored_steps"), result.get("remaining_steps"))
    assert g.opens == g.closes == (0 if during else 1) and not g.underAuto and not g.wrongEnd
    assert g.twin.on and g.twin.value == .5 and g.twin.file.endswith("a.wav") and g.twin.lo == g.twin.hi == 36
    return g, result


for sequence in ("AAB", "BAA", "APA", "AAS", "SAA", "NAA", "AAE", "PASAB", "CAA", "AAD"):
    g, result = run(sequence)
    assert result["state"] == "applied" and len(g.top) == 4, result
    assert result["skipped"] == [i for i, k in enumerate(sequence, 1) if k in "NECD"]
    assert result["writes_performed"] == len(sequence) - len(result["skipped"])
    assert g.target.on == ("B" not in sequence) and g.target.value == (.25 if "P" in sequence else .5)
    assert g.target.file.endswith("b.wav" if "S" in sequence else "a.wav")
    assert (g.target.lo, g.target.hi) == ((40, 41) if "S" in sequence else (36, 36))
    for ack in result["verified"]:
        if ack["op"] != "fx.add":
            assert ack["fx_ref"].endswith("04")
            if "bypassed" in ack:
                assert ack["bypassed"] == ("B" in sequence) and ack["effective_enabled"] == g.target.on

for mode, error in (("move", "STALE_FX"), ("parent", "STALE_FX"), ("ident", "FX_UNAVAILABLE"),
                    ("offline", "FX_OFFLINE"), ("leaf", "STALE_FX"), ("sibling", "STALE_FX"),
                    ("mapped", "PARAM_CONTROLLED"), ("hand", "PLAN_CHANGED")):
    g, result = run("AAE" if mode == "hand" else "AAP", mode)
    assert result["error"] == error and result["state"] == "rolled_back", result
    assert result["restored_steps"] == [2, 1] and result["remaining_steps"] == [] and not g.edits
    assert result["operation_index" if mode == "hand" else "failed_step"] == 3
    assert len(g.top) == 2 and g.target.on == (mode != "hand")

for mode, restored, remaining in (("fail", [3, 2, 1], []), ("take", [3, 1], [2]), ("retain", [2, 1], [3])):
    g, result = run("APAA", mode)
    assert result["state"] == ("partial" if remaining else "rolled_back"), result
    assert result["error"] == "FX_INSERT_FAILED" and result["failed_step"] == 4 and result["writes_performed"] == 3
    assert result["restored_steps"] == restored and result["remaining_steps"] == remaining
    assert g.target.value == (.875 if mode == "take" else .5)
    assert len(g.top) == (3 if mode == "retain" else 2)
    if mode == "retain":
        assert g.top[3].value == .75

for sequence in ("CA", "AC"):
    for change in ("move", "parent", "ident"):
        g, result = run(sequence, during=change)
        assert result["state"] == "rejected" and result["error"] == "PLAN_CHANGED"
        assert result["writes_performed"] == 0 and len(g.top) == 2 and not g.edits

for sequence, mode, error in (("AP", "tiny", "PLAN_CHANGED"), ("AD", "display", "DISPLAY_READBACK_FAILED")):
    g, result = run(sequence, mode)
    assert result["state"] == "rolled_back" and result["error"] == error
    assert result["restored_steps"] == [1] and len(g.top) == 2 and not g.edits

# A representable display increment can be smaller than the normalized tolerance.
for sequence in ("FA", "AF"):
    g, result = run(sequence, "fine")
    assert result["state"] == "applied" and not result["skipped"] and g.edits == 1
    assert result["verified"][sequence.index("F")]["parameter"]["display"] == "10000.01 Hz"

for sequence, mode, value, remaining in (("PA", "late", .25 + 2**-21, [1]), ("APAA", "near", .5 + 2**-21, [2])):
    g, result = run(sequence, mode)
    assert result["state"] == "partial" and result["remaining_steps"] == remaining
    assert len(g.top) == 2 and g.target.value == value and g.edits == 1

for sequence in ("APAA", "ASAA", "ABAA"):
    g, result = run(sequence, "automation")
    assert result["state"] == "partial" and result["remaining_steps"] == [3, 2, 1] and len(g.top) == 4

g, result = run("AS", "stage")
assert result["error"] == "AUTOMATION_WRITE" and result["remaining_steps"] == [2, 1] and g.edits == 1
g, result = run("AP", "protect")
assert result["error"] == "AUTOMATION_WRITE" and result["failed_step"] == 2 and not g.edits
assert result["writes_performed"] == result["write_steps"] == 1 and result["remaining_steps"] == [1]
for sequence in ("AP", "AS"):
    g, result = run(sequence, "swap")
    assert result["error"] == "STALE_FX" and result["remaining_steps"] == [2] and result["restored_steps"] == [1]
