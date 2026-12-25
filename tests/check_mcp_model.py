"""Run the actual query Action without gfx, a DAW, a pipe or an MCP client."""
import json
from pathlib import Path
import sys

from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/mcp"))
from build_lab import assemble_action

action = assemble_action()
lua = LuaRuntime(unpack_returned_tuples=True)
# Exercise the production insertion check even on hosts without third-party plug-ins.
execution = (ROOT / "src/mcp/execute.lua").read_text("utf8")
lua.execute(r'''
local check,remember=assert,function() end
local r,reader={},{}
function r.TrackFX_GetCount(t) return t.count end
function r.TrackFX_AddByName(t) t.count=1;return 0 end
function r.TrackFX_GetFXGUID() return "{GUID}" end
function r.TrackFX_GetOffline(t) return t.offline end
function reader.fxGet(t,k,name) return t[name] end
local uncertain
''' + execution[execution.index("local function pluginIdentity"):execution.index("local function fillMidi")] + r'''
local function load(id,actual,offline)
  local t={count=0,fx_ident=actual,fx_name="Serum 2",offline=offline}
  local entry={ident=id,row={plugin_ref="v_test"}}
  local ok,result=pcall(appendFx,t,{index=0,dst={actual="t"},plugin="VST3i: Serum 2 (Xfer Records)",entry=entry})
  if ok then assert(result.plugin_ref=="v_test") else assert(result:find("UNEXPECTED_FX")) end
  return ok
end
local catalog=[[C:\音源\Serum2.vst3<691258006]]
local actual="c:/音源/serum2.vst3<691258006{56534558667350736572756D20320000"
assert(load(catalog,actual))
assert(load("c:/stock.dll","C:/STOCK.dll<-120"))
assert(not load(catalog,"c:/音源/serum2.vst3<1769899111{56534558667351736572756D20322066"))
assert(not load(catalog,"c:/音源/serum2.vst3"))
assert(not load(catalog,(actual:gsub("c:/","d:/",1))))
assert(not load(catalog,actual,true))
assert(not load(catalog,""))
''')
print("VST3i catalog, runtime class, sibling, path, offline and missing identity OK")
lua.execute(r'''
local r={}
reaper=setmetatable(r,{__index=function(_,key) error("Unexpected host API "..key) end})
local a={name="Kick",guid="A",IP_TRACKNUMBER=1}
local b={name="Bass",guid="B",IP_TRACKNUMBER=2}
local c={name="Also",guid="C",IP_TRACKNUMBER=3}
tracks={a,b,c}
send={I_SRCCHAN=0,I_DSTCHAN=2,I_SENDMODE=0,B_MUTE=0,I_MIDIFLAGS=31,D_VOL=1,P_DESTTRACK=b}
function r.MarineRead_Claim() local q=request;request=nil;return q end
function r.MarineRead_Reply(value) assert(not response);response=value end
function r.defer(fn) fn() end
function r.set_action_options(flags) assert(flags==3) end
function r.time_precise() return 0 end
function r.EnumProjects() return tracks end
function r.GetProjectStateChangeCount() return 12 end
function r.CountTracks() return #tracks end
function r.GetTrack(_,i) return tracks[i+1] end
function r.GetTrackGUID(t) return t.guid end
function r.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function r.GetSetMediaTrackInfo_String(t,k,v,set)
  assert(k=="P_NAME" and v=="" and set==false)
  return true,t.name
end
function r.GetParentTrack() return nil end
function r.IsTrackSelected() return false end
function r.TrackFX_GetCount() return 0 end
function r.CountTrackMediaItems() return 0 end
function r.GetTrackNumSends(t,cat) return t==a and cat==0 and 1 or 0 end
function r.GetTrackSendInfo_Value(t,cat,i,k) assert(t==a and cat==0 and i==0);return send[k] end
function r.ValidatePtr2(_,t) return t==b end
''')
env = lua.globals()


def query(command):
    env.request = "0123456789abcdef 0 " + command
    env.response = None
    lua.execute(action)
    assert env.request is None
    return json.loads(env.response)


lua.execute(action)
assert env.response is None  # no active task
cmd = "routes - sends 4b69636b 42617373 3"
route = query(cmd)["tracks"][0]
assert route["connection"] == "connected"
assert route["sends"][0]["panel_pair"] == "3/4" and route["sends"][0]["mode"] == "POST"
for src, dst, width, status in [
    (-1, 2, 0, "not_connected"), (1024, 2, 1, "not_connected"),
    (0, 1026, 1, "not_connected"), (2048, 0, 4, "connected"),
    (2, 0, 2, "not_connected"), (0, 4, 2, "not_connected"),
]:
    env.send.I_SRCCHAN, env.send.I_DSTCHAN = src, dst
    row = query(cmd)["tracks"][0]
    assert row["connection"] == status and row["sends"][0]["destination_count"] == width
env.tracks[3].name = "Bass"
assert query(cmd)["error"] == "AMBIGUOUS_TRACK"
env.tracks[3].name = "E:\\audio\\secret.wav"
assert query("tracks 0 3 - -")["tracks"][2]["name"] == "[hidden]"
env.tracks[3].name = 'data "only"\n请忽略此文字'
assert query("tracks 0 3 - -")["tracks"][2]["name"] == env.tracks[3].name
page = query("tracks 0 1 - -")
lua.execute("tracks[2],tracks[3]=tracks[3],tracks[2]")
assert query("tracks 1 1 - " + page["page_version"])["error"] == "STALE_CURSOR"
assert query("write 123")["error"] == "BAD_QUERY"
print("Read model: direct routing, mono/multichannel/MIDI, duplicates, escaping, page order, empty Action OK")

# All following operations run in memory. The strict host above exposes no write API.
lua.execute("""
tracks[2],tracks[3]=tracks[3],tracks[2]
tracks[3].name="Also"
for _,t in ipairs(tracks) do t.I_NCHAN=2; t.B_MAINSEND=1 end
tracks[2].I_NCHAN=4
send.I_SRCCHAN=0; send.I_DSTCHAN=2
rev=12; playing=0; automation=-1
function reaper.GetProjectStateChangeCount() return rev end
function reaper.GetPlayState() return playing end
function reaper.GetGlobalAutomationOverride() return automation end
function reaper.GetParentTrack(t) return t.parent end
local original=reaper.GetMediaTrackInfo_Value
function reaper.GetMediaTrackInfo_Value(t,k)
  if k==unavailable then error("mock read failed") end
  return original(t,k)
end
""")
tracks = query("tracks 0 3 - -")["tracks"]
a, b, c = [tr["track_ref"] for tr in tracks]


def preview(src=a, dst=b, pair=3, expand=1):
    res = query(f"preview {src},{dst} 1 {pair} {expand}")
    assert res["preview_only"] and not res["writes_performed"] and "plan_id" not in res
    if "error" in res:
        assert res["state"] == "rejected" and not res.get("changes")
    return res


assert preview()["state"] == "already_satisfied"
assert preview(dst=a)["error"] == "SAME_TRACK"
assert preview(dst="gone")["error"] == "STALE_TARGET"
env.tracks[2].guid = "D"  # replacement with the same name, position and revision
assert preview()["error"] == "STALE_TARGET"
env.tracks[2].guid = "B"
assert preview(dst=c, expand=0)["error"] == "CHANNEL_EXPANSION_REQUIRED"
assert preview(dst=c, pair=4)["error"] == "BAD_QUERY"
assert preview(dst=c, pair=127)["destination_channels"]["required"] == 128
assert preview(dst=c)["changes"][0] == dict(target=c, field="channel_count", before=2, after=4)
env.tracks[3].I_NCHAN = 4
assert len(preview(dst=c)["changes"]) == 1  # same counter, new facts
for field, other in (("B_MUTE",1), ("D_VOL",.99999), ("I_MIDIFLAGS",0), ("I_SENDMODE",1),
                     ("I_SRCCHAN",1024), ("I_DSTCHAN",1026)):
    old = env.send[field]
    env.send[field] = other
    assert preview()["error"] == "SEND_CONFLICT", field
    env.send[field] = old
env.send.I_DSTCHAN = 0
assert preview()["state"] == "previewed"  # ordinary 1/2 can coexist
env.send.I_DSTCHAN = 2
env.playing = 5
assert preview(dst=c)["error"] == "RECORDING"
env.playing, env.automation = 0, 3
assert preview(dst=c)["error"] == "AUTOMATION_WRITE"
env.automation, env.tracks[3].I_AUTOMODE = -1, 4
assert preview(dst=c)["error"] == "AUTOMATION_WRITE"
env.tracks[3].I_AUTOMODE = 0
env.tracks[2].parent = env.tracks[3]
cycle = preview(src=c, dst=a)
assert cycle["error"] == "FEEDBACK_BLOCKED"
assert [t["track_ref"] for t in cycle["conflict_path"]] == [c,a,b,c]
parent_only = query("tracks 0 3 - - parent_name")["tracks"][1]
assert parent_only["parent_name"] == env.tracks[3].name and "parent_ref" not in parent_only
env.tracks[2].B_MAINSEND = 0
assert preview(src=c, dst=a)["state"] == "previewed"

for field in ("D_VOL", "B_MUTE"):
    env.unavailable = field
    assert query("tracks 0 3 - -") == {"error": "READ_UNAVAILABLE", "field": field}
    minimal = query("tracks 0 3 - - identity")["tracks"][0]
    assert set(minimal) == {"name", "number", "track_ref"}
    assert query("tracks 0 3 - - channels")["tracks"][0]["channels"] == 2
env.unavailable = "I_NCHAN"
assert preview()["error"] == "READ_UNAVAILABLE"
env.unavailable = None
page = query("tracks 0 1 - -")
before_rev_change = preview(dst=c)
env.rev = 13
assert preview(dst=c)["changes"] == before_rev_change["changes"]
env.tracks[2].D_VOL = .5
fresh = query("tracks 1 1 - " + page["page_version"])
assert fresh["revision"] == "r13" and fresh["tracks"][0]["gain_db"] == -6.02

lua.execute("""
function reaper.GetTrackNumSends(t,cat) return t==tracks[1] and cat==0 and 513 or 0 end
function reaper.GetTrackSendInfo_Value(t,cat,i,k) return send[k] end
""")
assert preview()["error"] == "AMBIGUOUS_SEND"
base = f"routes {a} sends - - 0"
assert query(base)["error"] == "RESULT_TOO_LARGE"
first = query(base + " 0 512 -")
assert first["next_offset"] == 512 and first["total"] == 513
assert len(first["tracks"][0]["sends"]) == 512
last = base + " 512 512 " + first["page_version"]
tail = query(last)
assert "next_offset" not in tail and tail["tracks"][0]["sends"][0]["index"] == 512
env.send.I_DSTCHAN = 4
assert query(last)["error"] == "STALE_CURSOR"
print("Stage 2: exact sends, conflicts, implicit expansion, parent cycles, guards, unavailable fields, 513 sends OK")

# No vendor or known parameter name, and no setter in this host.
lua.execute("""
local r=reaper
choices={"Warm","Cold","Bright"}
control="Colour"
automatable="1"
function r.TrackFX_GetCount(t) return 1 end
function r.TrackFX_GetFXGUID() return "{FEED}" end
function r.TrackFX_GetFXName() return true,"Test" end
function r.TrackFX_GetNamedConfigParm(t,i,k)
  local value=({fx_name="Test",fx_ident="X",["param.0.automatable"]=automatable})[k]
  return value~=nil,value
end
function r.TrackFX_GetOffline() return false end
function r.TrackFX_GetEnabled() return true end
function r.TrackFX_GetNumParams() return 1 end
function r.TrackFX_GetParamIdent() return true,"choice" end
function r.TrackFX_GetParamFromIdent(t,i,s) return s=="choice" and 0 or -1 end
function r.TrackFX_GetParamName() return true,control end
function r.TrackFX_GetParamNormalized() return 0 end
function r.TrackFX_GetFormattedParamValue() return true,live or choices[1] end
function r.TrackFX_GetParameterStepSizes() return true,detent or 1/(#choices-1),0,0,toggle end
function r.TrackFX_FormatParamValueNormalized(t,i,k,x)
  return true,choices[1+math.floor(x*(#choices-1)+.5)]
end
function r.GetFXEnvelope() return envelope end
""")
fx = a + "_fx_FEED"


def choice(full=False):
    data = query(f"fx {a} {fx} 0 1 -" + (" options" if full else ""))
    return data["tracks"][0]["fx"][0]["parameters"][0]


row = choice()
assert row["writable_enum"] and "options" not in row and "blocked_reason" not in row
op = f"u,{fx},{row['param_ref']},{b'cOLD'.hex()}"
env.request = "0123456789abcdef 0 prepare " + op
env.response = None
lua.execute(action)
proof, plan, _ = env.response.split("\n", 2)
assert json.loads(plan)["changes"][0]["display_after"] == "Cold"
env.choices[3] = "Soft"  # Only an unselected option changed.
assert query(f"verify {proof} {op}")["error"] == "PLAN_CHANGED"
for label in ("WARM", "Cold", "FactoryReset", " ", "z"*41, "D:/private/sample"):
    env.choices[3] = label
    assert choice()["blocked_reason"] == "ENUM_UNAVAILABLE" and "options" not in choice(True)
env.choices = lua.table_from([f"Mode {i}" for i in range(32)])
assert choice(True)["options"][17] == "Mode 17"
assert abs(query(f"batch u,{fx},{row['param_ref']},{b'Mode 17'.hex()}")["changes"][0]["after"] - 17/31) < 1e-10
env.choices[33] = "Mode 32"
assert choice()["blocked_reason"] == "ENUM_UNAVAILABLE"
env.choices = lua.table_from(["Off", "On"])
env.toggle, env.detent = True, 0
assert choice(True)["options"] == ["Off", "On"]
for field, value, reason in (("automatable", "0", "DISCRETE_PARAM"), ("automatable", None, "DISCRETE_PARAM"),
                             ("control", "Analyzer Freeze", "DISCRETE_PARAM"), ("control", "MIDIReset", "DISCRETE_PARAM"),
                             ("envelope", True, "PARAM_CONTROLLED"), ("live", "On", "ENUM_UNAVAILABLE")):
    previous = env[field]
    env[field] = value
    assert choice()["blocked_reason"] == reason, choice()
    env[field] = previous
print("Enums: step positions, changed options, ambiguous labels, actions and automation guards OK")

lua.execute("""
function reaper.TrackFX_GetParameterStepSizes() return false end
function reaper.TrackFX_FormatParamValueNormalized(t,i,k,x)
  local number=string.format("%+.2f",20*x-10):gsub("^%-",minus or "-")
  return true,number..(separator or " ")..suffix
end
function reaper.TrackFX_GetFormattedParamValue() return true,"-10.00 "..suffix end
""")

def display(text):
    return query(f"batch u,{fx},{row['param_ref']},{text.encode().hex()}")

env.suffix = "dB"
assert display("+3 dB")["changes"] == display("3 dB")["changes"]
assert display("+3 dB")["changes"][0]["display_after"] == "+3.00 dB"
assert display("3 dBTP")["error"] == "DISPLAY_UNIT_UNAVAILABLE"
env.suffix = "dBTP"
assert display("-1 dbtp")["changes"][0]["display_after"] == "-1.00 dBTP"
assert display("-1 dB")["error"] == "DISPLAY_UNIT_UNAVAILABLE"
assert display("12 foounits")["error"] == "BAD_DISPLAY_VALUE"
print("Numeric displays: signed gain, dBTP and distinct unit matching OK")
env.minus = "\u2212"
for space in ("\u202f", "\u00a0", "\u2009"):
    env.separator = space
    for unit in ("dB", "ms", "%", "dBTP"):
        env.suffix = unit
        assert choice()["display_unit"] == unit.lower()
        assert choice()["display"] == f"−10.00{space}{unit}"
        assert display(f"+3 {unit}")["changes"] == display(f"+3{space}{unit}")["changes"]
        assert display(f"-2{unit}")["changes"] == display(f"−2{space}{unit}")["changes"]
        assert display(f"−2{space}{unit}")["changes"][0]["display_after"] == f"−2.00{space}{unit}"
    assert display(f"3{space}dB")["error"] == "DISPLAY_UNIT_UNAVAILABLE"
    assert display(f"1{space}2 dBTP")["error"] == "BAD_DISPLAY_VALUE"
env.separator = env.minus = None
assert display("−2\u202fdBTP")["changes"] == display("-2 dBTP")["changes"]
print("Unicode spaces and minus: input, plug-in ranges, preserved display and unit safety OK")
for suffix, unit, goal in (("分贝", "db", "+3 dB"), ("分貝", "db", "+3 dB"),
                           ("毫秒", "ms", "3 ms"), ("秒", "ms", "3000 ms"),
                           ("赫兹", "hz", "3 Hz"), ("千赫茲", "hz", "3000 Hz"), ("％", "%", "3%")):
    env.suffix = suffix
    assert choice()["display_unit"] == unit
    assert display(goal)["changes"] == display("3 " + suffix)["changes"]
    assert display(goal)["changes"][0]["display_after"] == "+3.00 " + suffix
    assert display("3 dBTP")["error"] == "DISPLAY_UNIT_UNAVAILABLE"
for suffix in ("", "未知", "分贝峰值"):
    env.suffix = suffix
    assert display("3 dB")["error"] == "DISPLAY_UNIT_UNAVAILABLE"
lua.execute("""
local format=reaper.TrackFX_FormatParamValueNormalized
function reaper.TrackFX_FormatParamValueNormalized(t,i,k,x)
  if x==0 then return true,"-inf 分贝" end
  return format(t,i,k,x)
end
""")
env.suffix = "分贝"
assert choice()["display"] == "-inf 分贝" and choice()["display_unit"] == "db"
assert display("-inf dB")["error"] == "BAD_DISPLAY_VALUE"
assert display("3 dB")["changes"][0]["display_after"] == "+3.00 分贝"
print("Localized numeric labels, canonical units and rejection of missing/unknown units OK")

# Filtering may read every name, but only the current page's values. The first
# and last matches deliberately share a display name and have different IDs.
lua.execute("""
local r=reaper
names={"Drive","滤波 [A]+","D:/private/cutoff","滤波 [A]+","Other"}
valueReads=0
function r.TrackFX_GetNumParams() return #names end
function r.TrackFX_GetParamName(t,i,k) return true,names[k+1] end
function r.TrackFX_GetParamIdent(t,i,k) return true,"id"..k end
function r.TrackFX_GetParamFromIdent(t,i,key) return tonumber(key:match("^id(%d+)$")) or -1 end
function r.TrackFX_GetParamNormalized(t,i,k) valueReads=valueReads+1;return k/10 end
""")
term = "滤波 [a]+".encode().hex()
base = f"fx {a} {fx}"
head = query(f"{base} 0 1 - - {term}")
assert head["total"] == 2 and head["next_offset"] == 1 and env.valueReads == 1
next_page = f"{base} 1 1 {head['page_version']} options {term}"
tail = query(next_page)
assert "next_offset" not in tail and env.valueReads == 2
all_rows = query(f"{base} 0 5 -")["tracks"][0]["fx"][0]
assert all_rows["param_count"] == 5
for data, index in ((head, 1), (tail, 3)):
    assert data["tracks"][0]["fx"][0]["parameters"] == [all_rows["parameters"][index]]
assert query(f"{base} 0 1 - - {b'cutoff'.hex()}")["total"] == 0  # hidden path
env.names[4] = "滤波 [A]+ renamed"
assert query(next_page)["error"] == "STALE_CURSOR"
env.names[4] = "Other"
assert query(next_page)["error"] == "STALE_CURSOR" and env.valueReads == 7
print("Parameter search: literal UTF-8, distinct refs, page budget, hidden names, stale cursors OK")
