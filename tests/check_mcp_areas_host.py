"""Native selection geometry through the real read and render planners, without a DAW."""
import json
from pathlib import Path
import re
import sys

from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/mcp"))
from build_lab import assembled_actions

KEY = "ab" * 16
PROJECT = "project read pcm context"
MODEL = r"""
local r={MarineRead_Sample=false,get_config_var_string=false}
reaper=setmetatable(r,{__index=function(_,k) error("Unexpected host API "..k) end})
function r.set_action_options(x) assert(x==3) end
function r.defer() end
function r.MarineRead_Claim() return request end
function r.MarineRead_Reply(s) assert(not reply);reply=s end
function r.GetResourcePath() return "X:/MarineMCP/Render-ffff" end
function r.EnumProjects() return project,"" end
function r.GetProjectName() return "Demo" end
function r.GetProjectStateChangeCount() return rev end
function r.GetAppVersion() return "model" end
function r.IsProjectDirty() return 0 end
function r.GetProjectLength() return 16 end
function r.GetPlayState() return 0 end
function r.GetCursorPosition() return 0 end
function r.time_precise() return now end
function r.TimeMap_GetTimeSigAtTime(_,s)
  if s<8 then return 4,4,120 else return 3,4,100 end
end
function r.TimeMap2_timeToQN(_,s) return s<8 and s*2 or 16+(s-8)*5/3 end
function r.TimeMap2_timeToBeats(p,s)
  local n,d=r.TimeMap_GetTimeSigAtTime(p,s)
  local q=r.TimeMap2_timeToQN(p,s)
  local at=q-(s<8 and 0 or 16)
  return at%n,(s<8 and 0 or 4)+math.floor(at/n),n,q,d
end
function guid(n) return string.format("{01ABCDEF-0000-0000-0000-%012X}",n) end
function reset(n)
  project,rev,now,tracks,toggles={},4,0,{},{}
  first,last,hook,before,copy,writing=0,0,nil,nil,{},false
  for i=0,n or 5 do
    tracks[i]={guid=guid(i),IP_TRACKNUMBER=i==0 and -1 or i,P_NAME=i==1 and "大提琴" or "TR "..i,
      P_RAZOREDITS="",P_RAZOREDITS_EXT="",items={},selected=false}
  end
  master,t,u=tracks[0],tracks[1],tracks[2]
end
function put(tr,a,b,env,top,bottom)
  local raw=string.format('%.14f %.14f "%s"',a,b,env or "")
  local ext=string.format('%s %.6f %.6f',raw,top or 0,bottom or 1)
  tr.P_RAZOREDITS=(tr.P_RAZOREDITS=="" and "" or tr.P_RAZOREDITS.." ")..raw
  tr.P_RAZOREDITS_EXT=(tr.P_RAZOREDITS_EXT=="" and "" or tr.P_RAZOREDITS_EXT..",")..ext
end
function split()
  reset()
  put(t,4,12);put(u,4,8);put(tracks[3],8,12)
  put(tracks[4],4,7.5);put(tracks[4],8,12);put(tracks[5],12,14)
  first,last=4,11.6
  t.selected,tracks[3].selected,tracks[4].selected=true,true,true
end
function clear(tr) tr.P_RAZOREDITS,tr.P_RAZOREDITS_EXT="","" end
function media(tr,i,pos,len)
  table.insert(tr.items,{track=tr,guid=guid(10000+i),D_POSITION=pos,D_LENGTH=len})
end
function r.GetSet_LoopTimeRange2(p,set,loop,a,b,seek)
  assert(p==project and set==false and loop==false and a==0 and b==0 and seek==false)
  calls.time=calls.time+1
  return first,last
end
function r.CountTracks() return #tracks end
function r.GetTrack(_,i) assert(i>=0);return tracks[i+1] end
function r.GetMasterTrack() return tracks[0] end
function r.GetTrackGUID(tr) return tr.guid end
function r.IsTrackSelected(tr) return tr.selected end
function r.CountSelectedTracks2(_,include)
  local n=0
  for i=include and 0 or 1,#tracks do if tracks[i].selected then n=n+1 end end
  return n
end
function r.GetSelectedTrack2(_,offset,include)
  for i=include and 0 or 1,#tracks do
    if tracks[i].selected then
      if offset==0 then return tracks[i] end
      offset=offset-1
    end
  end
end
function r.ValidatePtr2(p,t,kind)
  return p==project and t and not t.removed and
    ((kind=="MediaTrack*" and t.items~=nil) or (kind=="MediaItem*" and t.track~=nil))
end
function r.GetSetMediaTrackInfo_String(tr,k,s,set)
  assert(s=="" and set==false)
  if k=="P_RAZOREDITS_EXT" then calls.ext=calls.ext+1
  elseif k=="P_RAZOREDITS" then calls.raw=calls.raw+1
  else assert(k=="P_NAME" and tr~=master) end
  if hook then hook(k,tr) end
  return tr[k]~=false,tr[k]
end
function r.GetParentTrack(tr) return tr.parent end
function r.GetMediaTrackInfo_Value(tr,k) return tr[k] or 0 end
function r.GetSetTrackGroupMembership(tr,k,a,b)
  assert(a==0 and b==0 and (k=="MEDIA_EDIT_LEAD" or k=="MEDIA_EDIT_FOLLOW"))
  return tr[k] or 0
end
function r.GetSetTrackGroupMembershipHigh(tr,k,a,b)
  assert(a==0 and b==0 and (k=="MEDIA_EDIT_LEAD" or k=="MEDIA_EDIT_FOLLOW"))
  return tr[k.."_high"] or 0
end
function r.GetToggleCommandState(i)
  assert(i==42580 or i==42581 or i==43725 or i==43734)
  return toggles[i] or 0
end
function r.CountTrackMediaItems(tr) return tr.count or #tr.items end
function r.GetTrackMediaItem(tr,i)
  calls.items=calls.items+1
  if hook then hook("item",tr) end
  return tr.items[i+1]
end
function r.GetMediaItemTrack(it) return it.track end
function r.GetMediaItemInfo_Value(it,k) return it[k] end
function r.GetSetMediaItemInfo_String(it,k,s,set)
  assert(k=="GUID" and s=="" and set==false)
  return true,it.guid
end
reset()
"""

lua = LuaRuntime(unpack_returned_tuples=True)
lua.execute(MODEL)
env = lua.globals()
actions = assembled_actions()
read = lua.compile(actions["Read.lua"])
lua.compile(actions["Render.lua"])
module = (ROOT / "src/mcp/areas.lua").read_text("utf8")
shared = (ROOT / "src/panel/area_read.lua").read_text("utf8")
assert all(body.count(module) == body.count(shared) == 1 for body in actions.values())

# Project through the private resolver in the actual lexical scope. No probe
# verb or direct access to track pointers is part of the shipped Action.
probe = module + """
if op=="repeat_probe" then
  for i=1,tonumber(a[5]) do areaIO.resolve(a[4]) end
  return {done=true}
end
if op=="probe" or op=="many" then
  if before then before() end
  if op=="probe" then
    local row,track=areaIO.resolve(a[4],writing)
    assert(tracks[row.number]==track)
    return {areas=row,area=row,receipt=row}
  end
  local tokens={table.unpack(a,4)}
  local matches,selection=areaIO.resolveAll(tokens,writing)
  for _,id in ipairs(tokens) do
    local m=matches[id]
    assert(m and tracks[m.row.number]==m.track and id==m.row.area_ref)
  end
  return {total=#tokens,selection=selection}
end
"""
live = lua.compile(actions["Read.lua"].replace(module, probe))
worker = actions["Render.lua"].split("local function requireOK", 1)[0]
render = lua.execute(worker.replace(module, probe) + """
return function(req)
  local ok,data=pcall(evaluate,req,copy)
  assert(ok or type(data)=="table",data)
  return data
end
""")


def query(cmd, action=read, key=KEY):
    env.calls = lua.table(ext=0, raw=0, time=0, items=0)
    env.request, env.reply = f"{key} 1 {cmd}", None
    action()
    assert len(env.reply.encode()) + 32 <= 512 * 1024
    return json.loads(env.reply)


def areas(action=read):
    return query(PROJECT + " areas", action)["context"]["areas"]


def resolve(token, *, worker=False, key=KEY):
    if not worker:
        return query("probe " + token, live, key)
    env.calls = lua.table(ext=0, raw=0, time=0, items=0)
    value = dict(render(f"{key} 1 probe {token}"))
    if "areas" in value:
        value["areas"] = dict(value["areas"])
    return value


def empty(row, state):
    assert row["state"] == state and row["rows"] == [], row
    if state == "none":
        assert row["total"] == 0
    else:
        assert row.get("total") != 0 and row["reason"]


assert "project.areas" in query(PROJECT)["features"]
assert not any(env.calls.values())
for wrong in ("areas,areas", "areas,", "Areas", "areas unknown"):
    assert query(PROJECT + " " + wrong) == {"error": "BAD_QUERY"}
    assert not any(env.calls.values())
for part in areas().values():
    empty(part, "none")
lua.execute("first,last=1,4")
empty(areas()["selection"], "none")
lua.execute("master.selected=true")
only = areas()["selection"]
empty(only, "unsupported")
assert only["reason"] == "master" and only["master_selected"] is True
lua.execute("first=last;t.selected=true")
empty(areas()["selection"], "none")

env.split()
context = query(PROJECT + " areas,time_selection,selected_tracks")["context"]
razor, selection = (context["areas"][k] for k in ("razor", "selection"))
assert razor["state"] == selection["state"] == "ok"
assert (razor["total"], selection["total"]) == (6, 3)
assert [(r["number"], r["start_seconds"], r["end_seconds"]) for r in razor["rows"]] == [
    (1, 4, 12), (2, 4, 8), (3, 8, 12), (4, 4, 7.5), (4, 8, 12), (5, 12, 14)]
assert [r["number"] for r in selection["rows"]] == [1, 3, 4]
assert [r["track_ref"] for r in selection["rows"]] == [r["track_ref"] for r in context["selected_tracks"]["rows"]]
for source, part in (("r", razor), ("s", selection)):
    for row in part["rows"]:
        assert row["kind"] == "media" and row["editable"] is True
        assert row["item_count"] == 0 and row["item_refs"] == [] and not row["item_refs_truncated"]
        assert re.fullmatch(rf"az_{KEY}_{source}_[a-fA-F0-9]{{32}}_[a-f0-9]{{16}}", row["area_ref"])
        assert row["start_ms"] == row["start_seconds"] * 1000 and row["end_ms"] == row["end_seconds"] * 1000
        assert row["area_ref"].split("_")[3] == row["track_ref"].split("_")[2]
        if source == "s":
            assert (row["start_qn"], row["end_qn"], row["start_meter"], row["end_meter"]) == (8, 22, "4/4", "3/4")
            assert (row["start_bar"], row["end_bar"], row["start_beat"], row["end_beat"]) == (3, 7, 1, 1)
refs = [row["area_ref"] for row in razor["rows"] + selection["rows"]]
assert len(set(refs)) == len(refs)
r_ref, s_ref = refs[0], refs[-3]
assert razor["rows"][0]["name"] == "大提琴"
lua.execute('reset();put(t,5.56,6.789045612345678);first,last=.12345678901234568,10.567890123456789;t.selected=true')
precise = areas()
assert precise["razor"]["rows"][0]["end_seconds"] == 6.78904561234568
assert precise["selection"]["rows"][0]["start_seconds"] == .12345678901234568
assert precise["selection"]["rows"][0]["end_seconds"] == 10.567890123456789
single = resolve(precise["selection"]["rows"][0]["area_ref"])
assert single["area"] == single["areas"] == single["receipt"]
assert single["area"]["start_seconds"] == .12345678901234568
print("Lazy read, two independent native sources, empty tracks, gaps, sub-ms positions and meter changes OK")

# Only actual intersections count. Items touching an edge and items entirely
# inside the gap are absent. An item spanning both ranges is reported twice.
lua.execute("""
reset()
put(t,1,2);put(t,3,4)
media(t,1,.5,.5);media(t,2,.75,2.75);media(t,3,2,1)
for i=4,8 do media(t,i,1.25,.5) end
media(t,9,4,2)
""")
a, b = areas()["razor"]["rows"]
assert env.calls["items"] == 9
assert (a["item_count"], b["item_count"]) == (6, 1)
assert a["item_refs_truncated"] and not b["item_refs_truncated"]
assert len(a["item_refs"]) == 4 and b["item_refs"] == a["item_refs"][:1]
assert a["item_refs"][0] == a["track_ref"] + "_i_" + "01ABCDEF000000000000" + f"{10002:012X}"
assert resolve(a["area_ref"])["areas"]["editable"] and env.calls["items"] == 0
lua.execute("media(t,10,3.5,.25)")
assert areas()["razor"]["rows"][1]["item_count"] == 2
assert resolve(b["area_ref"])["areas"]["editable"]  # item writes do not re-key a span
for damage in (
    "t.items[2].removed=true", "t.items[2].track=u", "t.items[2].D_LENGTH=-1",
    "t.items[2].D_POSITION=0/0", "t.items[2].guid=t.items[1].guid",
    "t.items[2].guid='C:/private'", "t.count=3",
):
    lua.execute("reset();put(t,1,2);media(t,1,0,2);media(t,2,1,2);" + damage)
    empty(areas()["razor"], "unavailable")
print("Half-open, same-track item intersections, four-reference disclosure, ownership and duplicate checks OK")

lua.execute("""
reset(9)
put(master,2,3);master.selected=true;first,last=1,3;t.selected=true
put(t,1,1.25);put(t,1.5,2.75,guid(22));put(t,1.5,2.75,guid(23))
put(u,2,4,"",.25,.75);media(u,1,2,1)
tracks[3].I_FREEMODE=1;put(tracks[3],1,4)
tracks[4].I_FREEMODE=2;tracks[4].I_NUMFIXEDLANES=2
put(tracks[4],1,4,"",0,.5)
tracks[5].C_LANESCOLLAPSED=2;tracks[5].I_NUMFIXEDLANES=3;put(tracks[5],1,4)
tracks[6].I_FOLDERDEPTH=1;tracks[6].I_FOLDERCOMPACT=2;put(tracks[6],1,4)
tracks[7].I_FOLDERDEPTH=-1;tracks[7].parent=tracks[6];put(tracks[7],1,4)
tracks[8].MEDIA_EDIT_LEAD=1;put(tracks[8],1,4)
tracks[9].MEDIA_EDIT_FOLLOW_high=0x80000000;put(tracks[9],1,4)
""")
mixed = areas()
assert mixed["selection"]["master_selected"] is True and mixed["selection"]["total"] == 1
rows = mixed["razor"]["rows"]
assert len(rows) == 12
assert [v.get("reason") for v in rows] == [
    "master", None, "envelope", "envelope", "vertical", "free", "vertical", "fixed", "folder", None,
    "media_group", "media_group"]
for i, row in enumerate(rows):
    assert row["editable"] == (i in (1, 9))
    assert resolve(row["area_ref"])["areas"]["editable"] == row["editable"]
assert rows[0]["track_ref"] == "master" and rows[0]["master"] is True and rows[0]["number"] == 0
assert rows[2]["area_ref"] != rows[3]["area_ref"] and rows[2]["kind"] == "envelope"
assert [row["envelope_guid"] for row in rows[2:4]] == ["01ABCDEF000000000000000000000016", "01ABCDEF000000000000000000000017"]
assert all("item_count" not in rows[i] for i in (0, 2, 3))
assert (rows[4]["top"], rows[4]["bottom"], rows[4]["item_count"]) == (.25, .75, 1)
assert all(rows[i]["item_scope"] == "track_time" for i in range(4, 8))
assert (rows[6]["track_mode"], rows[6]["lane_count"], rows[7]["lane_collapse"]) == ("fixed", 2, 2)
assert rows[9]["parent_ref"] == rows[8]["track_ref"] and rows[9]["parent_compact"] == 2
for toggle in (42580, 42581, 43725, 43734):
    lua.execute(f"toggles={{[{toggle}]=1}}")
    child = areas()["razor"]["rows"][9]
    assert child["media_group"] == "automatic" and not child["editable"]
lua.execute('reset();put(t,1,2);t.P_NAME="D:/private/path"')
assert areas()["razor"]["rows"][0]["name"] == "[hidden]"
lua.execute('t.P_NAME="";t.P_RAZOREDITS_EXT="1 2"')
assert areas()["razor"]["rows"][0]["name"] == "TR 1"
lua.execute('clear(t);put(t,1,2,guid(42));t.P_RAZOREDITS_EXT=t.P_RAZOREDITS')
assert areas()["razor"]["rows"][0]["kind"] == "envelope"
print("MASTER, envelopes, full/partial lanes, folded parents, ordinary children and media groups OK")

env.split()
result = query("many " + " ".join(refs + refs), live)
assert result["total"] == 18 and set(result["selection"]) == {r["track_ref"] for r in selection["rows"]}
assert env.calls.ext == env.calls.raw == 12 and env.calls["items"] == 0
original = result["selection"]
env.master.selected = True
with_master = areas()["selection"]
flags = query("many " + with_master["rows"][0]["area_ref"], live)["selection"]
assert flags == dict(original, master=True)
env.master.selected = False
for worker in (False, True):
    for ref in refs:
        row = resolve(ref, worker=worker)["areas"]
        assert row["area_ref"] == ref and row["editable"]
    assert resolve(r_ref, worker=worker, key=KEY[:-1] + "f") == {"error": "STALE_AREA"}
    for token in (r_ref[:-1], r_ref + "f", r_ref.replace("_r_", "_s_"), r_ref.replace("_r_", "_x_"),
                  r_ref.replace("01ABCDEF", "11ABCDEF"), "az", "selected"):
        assert resolve(token, worker=worker) == {"error": "STALE_AREA"}
for mutation, ref in (
    ("put(u,13,14)", r_ref),
    ("clear(tracks[4]);put(tracks[4],4,7.50000000000001);put(tracks[4],8,12)", r_ref),
    ('clear(u);put(u,4,8,"",0,.9)', r_ref),
    ('clear(u);put(u,4,8,guid(29))', r_ref),
    ("put(master,2,3)", r_ref), ("clear(tracks[5])", r_ref),
    ("u.I_FREEMODE=1", r_ref), ("u.MEDIA_EDIT_FOLLOW=8", r_ref),
    ("tracks[3].selected=false;u.selected=true", s_ref), ("t.selected=false", s_ref),
    ("first=first+1e-15", s_ref), ("last=first", s_ref), ("master.selected=true", s_ref),
    ("t.guid=guid(222)", s_ref), ("t.guid=guid(222)", r_ref),
):
    env.split()
    lua.execute(mutation)
    for worker in (False, True):
        assert resolve(ref, worker=worker) == {"error": "STALE_AREA"}, mutation
env.split()
lua.execute("clear(u)")
assert resolve(s_ref)["areas"]["area_ref"] == s_ref
lua.execute("split();last=4")
assert resolve(r_ref)["areas"]["area_ref"] == r_ref
lua.execute("split();before=function() rev=rev+1 end")
assert resolve(r_ref) == {"error": "STALE_AREA"}
env.writing = True
assert resolve(r_ref)["areas"]["area_ref"] == r_ref
env.split()
lua.execute("before=function() project={} end")
assert resolve(s_ref) == {"error": "STALE_AREA"}
env.split()
lua.execute("t.selected=false;tracks[3].selected=false;tracks[4].selected=false;u.selected=true")
assert resolve(s_ref, worker=True) == {"error": "STALE_AREA"}
env.copy.areaSelection = lua.table_from(original)
assert resolve(s_ref, worker=True)["areas"]["area_ref"] == s_ref
assert resolve(s_ref) == {"error": "STALE_AREA"}  # a live Action cannot accept an override
lua.execute("first=first+1")
assert resolve(s_ref, worker=True) == {"error": "STALE_AREA"}
lua.execute("first=first-1;copy.areaSelection.bad=true")
assert resolve(s_ref, worker=True) == {"error": "AREA_UNAVAILABLE"}
print("Full project and source witnesses, fresh batch resolutions, live/renderer selection and own-write rules OK")

# Neither a host exception nor a malformed member permits dropping a block
# and continuing with a partial scope. The other source stays independent.
for ext in (" ", "1", "1 2 ?", "1 2 5 6", '1 2 "" 0 1 0', '1 2 "" 1 1', '1 2 "" -1 1',
            '1 2 "" 0 1.0001', '1 2 "" .2 .2', '1 2 "" 0', '1 1 ""', '2 1 ""', "0x1 2",
            "nan 2", "1 inf", "1e10 2e10", '1 2 "C:/private"', '1 2 "{00000000-0000-0000-0000-000000000000}"',
            "1 2,", ",1 2", '1 2,,3 4', '1 2 "" 0 1, invalid', '1 2 "" 0 1,3 4 ""'):
    env.split()
    env.u.P_RAZOREDITS_EXT = ext
    reply = areas()
    empty(reply["razor"], "unavailable")
    assert reply["selection"] == selection
    assert resolve(r_ref) == {"error": "AREA_UNAVAILABLE"}
for damage in (
    "t.P_RAZOREDITS_EXT=false", 't.P_RAZOREDITS=""', 't.P_RAZOREDITS="C:/private"',
    't.P_RAZOREDITS=[[4 12 "" 13 14 ""]]', 't.P_RAZOREDITS_EXT="4 12 extra"',
    "t.P_NAME=string.char(255)", 't.guid="bad"', "t.guid=u.guid", "t.removed=true",
    "t.IP_TRACKNUMBER=4", "t.I_FREEMODE=0/0", "t.parent=t", "t.MEDIA_EDIT_LEAD=0/0",
    'hook=function(k) if k=="P_RAZOREDITS" then error("C:/private") end end',
):
    env.split()
    lua.execute(damage)
    reply = areas()
    assert reply["razor"]["state"] in ("unsupported", "unavailable") and not reply["razor"]["rows"]
    assert "private" not in str(reply)
for damage in ("last=0/0", "first=last+1", "last=math.huge", "u.selected=0"):
    env.split()
    lua.execute(damage)
    reply = areas()
    empty(reply["selection"], "unavailable")
    assert reply["razor"] == razor
for api, source in (("GetSet_LoopTimeRange2", "selection"), ("CountSelectedTracks2", "selection"),
                    ("GetSetMediaTrackInfo_String", "razor")):
    env.split()
    old = env.reaper[api]
    env.reaper[api] = None
    empty(areas()[source], "unsupported")
    env.reaper[api] = old
env.split()
lua.execute("""
media(t,1,4,1)
hook=function(k)
  if k=="item" then clear(u);put(u,4,7);hook=nil end
end
""")
empty(areas()["razor"], "unavailable")
env.split()
lua.execute("""
hook=function(k,tr)
  if k=="P_RAZOREDITS" and tr==tracks[5] then
    clear(t);put(t,4,11);hook=nil
  end
end
""")
assert resolve(r_ref) == {"error": "STALE_AREA"}
env.split()
lua.execute('hook=function(k) if k=="P_RAZOREDITS" then rev=rev+1 end end')
assert query(PROJECT + " areas") == {"error": "SNAPSHOT_CHANGED"}
print("Malformed and missing native data, API exceptions and mid-scan changes fail closed OK")

lua.execute("reset();for i=1,128 do put(t,2*i,2*i+1) end")
assert areas()["razor"]["total"] == 128
lua.execute("put(t,258,259)")
empty(areas()["razor"], "limit")
lua.execute("reset(129);first,last=1,2;for i=1,128 do tracks[i].selected=true end")
assert areas()["selection"]["total"] == 128
env.tracks[129].selected = True
empty(areas()["selection"], "limit")
assert areas()["selection"]["total"] == 129
env.reset(4097)
for part in areas().values():
    empty(part, "limit")
assert env.calls.ext == 0
lua.execute('reset();put(t,1,2);t.P_RAZOREDITS_EXT=string.rep("x",65537)')
assert areas()["razor"]["reason"] == "razor_bytes"
lua.execute("reset();put(t,1,2);t.count=16385")
empty(areas()["razor"], "limit")
assert env.calls["items"] == 0
lua.execute("reset();put(t,1,2);for i=1,16384 do media(t,i,1,1) end")
assert areas()["razor"]["rows"][0]["item_count"] == 16384
lua.execute('split();hook=function(k) if k=="P_RAZOREDITS" then now=now+.13 end end')
reply = areas()
empty(reply["razor"], "limit")
assert reply["selection"] == selection
assert resolve(r_ref) == {"error": "AREA_UNAVAILABLE"}
lua.execute('split();hook=function(k) if k=="P_RAZOREDITS" then now=now+.007 end end')
assert query(f"repeat_probe {r_ref} 3", live) == {"done": True}
assert query(f"repeat_probe {r_ref} 4", live) == {"error": "AREA_UNAVAILABLE"}
assert resolve(r_ref)["areas"]["area_ref"] == r_ref  # budget belongs to one Action

# Exercise the existing JSON encoder with extra data from a co-read. A
# source must stay whole or explicitly report its total and byte limit.
padded = lua.compile(actions["Read.lua"].replace("local function reply()",
    'data.other=string.rep("x",padding)\nlocal function reply()'))
env.split()
env.padding = 512 * 1024 - 4096
reply = areas(padded)
for source, total in (("razor", 6), ("selection", 3)):
    empty(reply[source], "limit")
    assert reply[source]["total"] == total and reply[source]["reason"] == "reply_bytes"
env.padding = 512 * 1024
assert query(PROJECT + " areas", padded) == {"error": "RESULT_TOO_LARGE"}
print("Bounded track, row, string, item, clock and combined-response reads OK")
