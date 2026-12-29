"""Synthetic timeline reads and region rechecks through the assembled Lua planner."""
import json
from pathlib import Path
import re
import sys

from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/mcp"))
from build_lab import assembled_actions

KEY = "a" * 32
MODEL = r"""
local r={}
reaper=setmetatable(r,{__index=function(_,k) error("Unexpected host API "..k) end})
function r.set_action_options() end
function r.defer() end
function r.MarineRead_Claim() return request end
function r.MarineRead_Reply(s) assert(not reply);reply=s end
function r.EnumProjects() return project end
function r.GetProjectStateChangeCount() return rev end
function r.CountTracks() return 0 end
function r.GetResourcePath() return "X:/MarineMCP/Render-ffff" end
function r.time_precise() return now end
function r.CountProjectMarkers() return #rows end
function r.EnumProjectMarkers3(_,i)
  local x=rows[i+1]
  return i+1,x.B_ISREGION==1,x.D_STARTPOS,x.D_ENDPOS,x.P_NAME,x.I_NUMBER,x.I_CUSTOMCOLOR
end
function r.ColorFromNative(c) return c&255,(c>>8)&255,(c>>16)&255 end
local function get(_,i,guid)
  assert(i>=0 and guid=="")
  if inject then inject(i) end
  return rows[i+1]
end
local function value(_,x,k)
  if k=="B_UISEL" then selections=selections+1 end
  return x[k]
end
local function text(_,x,k,v,set)
  assert(v=="" and set==false and (k=="GUID" or k=="P_NAME"))
  return x[k]~=nil,x[k]
end
function make(i,number,start,finish,name,selected,color)
  return {GUID=string.format("{12345678-ABCD-ABCD-ABCD-%012X}",i),I_NUMBER=number,
    B_ISREGION=finish and 1 or 0,D_STARTPOS=start,D_ENDPOS=finish or 0,P_NAME=name,
    B_UISEL=selected or 0,B_HIDDEN=0,B_VISIBLE=1,I_CUSTOMCOLOR=color or 0}
end
function reset()
  r.GetRegionOrMarker,r.GetRegionOrMarkerInfo_Value,r.GetSetRegionOrMarkerInfo_String=get,value,text
  now,rev,project,selections,inject,before=0,1,{},0,nil,nil
  rows={make(1,7,.413,nil,"这里有点硬",1,0x1764ad5),make(2,7,.64,1.1,"尾音短一点",1,0x1998c22),
        make(3,8,.975,1.575,"轻重起伏保留"),make(4,9,1.504,nil,"这里有点硬"),
        make(5,9,1.73,2.2,"尾音短一点"),make(6,11,2.36,nil,"")}
  rows[6].B_HIDDEN,rows[6].B_VISIBLE=1,0
end
reset()
"""

lua = LuaRuntime(unpack_returned_tuples=True)
lua.execute(MODEL)
env = lua.globals()
actions = assembled_actions()
read = lua.compile(actions["Read.lua"])
lua.compile(actions["Render.lua"])
# Exercise the private resolver at its actual scope. No test operation ships.
markers = (ROOT / "src/mcp/markers.lua").read_text("utf8")
assert all(body.count(markers) == 1 for body in actions.values())
instrumented = markers + """
if op=="probe" then
  if before then before() end
  return markerIO.resolve(a[4],testDuringWrite)
end
"""
probe = lua.compile(actions["Read.lua"].replace(markers, instrumented))
worker = actions["Render.lua"].split("local function requireOK", 1)[0]
render = lua.execute(worker.replace(markers, instrumented) + """
return function(req)
  local ok,data=pcall(evaluate,req,{})
  assert(ok or type(data)=="table",data)
  return data
end
""")


def query(cmd, *, action=read, key=KEY):
    env.request, env.reply = f"{key} 0 {cmd}", None
    action()
    assert len(env.reply.encode()) <= 512 * 1024
    return json.loads(env.reply)


def page(mode="-", limit=128, offset=0, token="-", **kwargs):
    return query(f"timeline markers {mode} {offset} {limit} {token}", **kwargs)


def resolve(token, copy=False, during_write=False, key=KEY):
    env.testDuringWrite, env.selections = during_write, 0
    result = dict(render(f"{key} 0 probe {token}")) if copy else query(f"probe {token}", action=probe, key=key)
    if copy or "_e_" in token:
        assert env.selections == 0
    return result


def rejects(response, reason):
    assert response == {"error": reason}, (reason, response)


all_rows = page()["markers"]
assert len(all_rows) == 6
for index, row in enumerate(all_rows, 1):
    region = index in (2, 3, 5)
    kind, prefix = ("region", "rg") if region else ("marker", "mk")
    assert row["kind"] == kind and ("end_ms" in row) == region
    assert ("marker_ref" in row) != ("region_ref" in row)
    assert re.fullmatch(f"{prefix}_{KEY}_12345678abcdabcdabcd{index:012x}_e_[0-9a-f]{{16}}", row[kind + "_ref"])
    assert row["selected"] is (index <= 2) and row["hidden"] is (index == 6) and row["visible"] is (index != 6)
assert [r.get("color_rgb") for r in all_rows] == ["D54A76", "228C99", None, None, None, None]
assert all_rows[0]["number"] == all_rows[1]["number"] == 7
assert all_rows[0]["name"] == all_rows[3]["name"] and all_rows[5]["name"] == ""
assert page("visible")["markers"] == all_rows[:5]
selected = page("selected")["markers"]
assert len(selected) == 2 and selected == page("selected,visible")["markers"]
assert "_s_" in selected[0]["marker_ref"]
ordinary = all_rows[1]["region_ref"]
member = selected[1]["region_ref"]
unique = resolve("selected")["region_ref"]
expected = dict(number=7, name="尾音短一点", start_seconds=.64, end_seconds=1.1)
for token, mode in ((ordinary, "e"), (member, "s"), (unique, "u")):
    assert f"_{mode}_" in token
    assert resolve(token) == dict(expected, region_ref=token)
rejects(resolve(all_rows[0]["marker_ref"]), "STALE_REGION")
rejects(resolve(ordinary, key="a"*31 + "b"), "STALE_REGION")
rejects(resolve(ordinary, copy=True, key="a"*31 + "b"), "STALE_REGION")
rejects(resolve(ordinary.replace("_e_", "_s_")), "REGION_CHANGED")
rejects(resolve(ordinary[:-1]), "STALE_REGION")
rejects(resolve("selected", copy=True), "BAD_QUERY")
lua.execute("rows[3].B_UISEL=1")
rejects(resolve("selected"), "AMBIGUOUS_REGION")
rejects(resolve(unique), "REGION_SELECTION_CHANGED")
assert resolve(member)["region_ref"] == member
lua.execute("rows[2].B_UISEL=0")
assert resolve(ordinary)["region_ref"] == ordinary
for token in (member, unique):
    rejects(resolve(token), "REGION_SELECTION_CHANGED")
    assert resolve(token, copy=True)["region_ref"] == token
assert resolve("selected")["number"] == 8
lua.execute("rows[3].B_UISEL=0")
rejects(resolve("selected"), "NO_SELECTED_REGION")  # A point is still selected.
lua.execute("rows[1].B_UISEL=0")
empty = page("selected")
assert empty["total"] == 0 and empty["markers"] == [] and "next_offset" not in empty
lua.execute("rows[6].B_UISEL=1;rows[4].B_VISIBLE=0")
assert page("selected")["total"] == 1 and page("selected,visible")["total"] == 0
assert page("visible")["total"] == 4  # A lane may be invisible without B_HIDDEN.
print("Native point/region separation, labels, RGB, selection, visibility and copy rules OK")

for mutation, reason in (
    ("rows[2].I_NUMBER=9", "REGION_CHANGED"),
    ('rows[2].P_NAME="x"', "REGION_CHANGED"),
    ("rows[2].D_STARTPOS=.64000001", "REGION_CHANGED"),
    ("rows[2].D_ENDPOS=1.10000001", "REGION_CHANGED"),
    ("rows[2].B_ISREGION=0", "STALE_REGION"),
    ('rows[2]=make(77,7,.64,1.1,"尾音短一点",1,0x1998c22)', "STALE_REGION"),
    ("rows[5].GUID=rows[2].GUID", "AMBIGUOUS_REGION"),
):
    env.reset()
    lua.execute(mutation)
    rejects(resolve(ordinary), reason)
    rejects(resolve(member, copy=True), reason)
    rejects(resolve(unique, copy=True), reason)
env.reset()
lua.execute("rows[2].D_STARTPOS=.64000000000001;rows[2].D_ENDPOS=1.09999999999999")
assert resolve(unique, copy=True)["region_ref"] == unique
lua.execute('rows[2].P_NAME="C:/x";rows[5].P_NAME="/path"')
masked = page()["markers"]
assert masked[1]["name"] == masked[4]["name"] == "[hidden]"
assert resolve(masked[1]["region_ref"])["name"] == "[hidden]"
lua.execute('rows[2].P_NAME="C:/y"')
rejects(resolve(masked[1]["region_ref"]), "REGION_CHANGED")
env.reset()
lua.execute('rows[2].P_NAME="Aa"')
first_name = resolve("selected")["region_ref"]
lua.execute('rows[2].P_NAME="B@"')
rejects(resolve(first_name), "REGION_CHANGED")
print("Frozen rechecks reject same-number replacements, ambiguous identities, text and time changes OK")

env.reset()
lua.execute("before=function() rev=rev+1;now=now+1 end")
rejects(resolve(unique), "SNAPSHOT_CHANGED")
assert resolve(unique, during_write=True) == dict(expected, region_ref=unique)
for injection, reason in (
    ("inject=function(i) if i==5 then rev=rev+1 end end", "SNAPSHOT_CHANGED"),
    ("inject=function(i) if i==5 then now=now+.251 end end", "MARKER_UNAVAILABLE"),
    ("inject=function(i) if i==5 then project={} end end", "SNAPSHOT_CHANGED"),
    ("before=function() project={} end", "SNAPSHOT_CHANGED"),
    ("before=function() rows[2].B_UISEL=0 end", "REGION_SELECTION_CHANGED"),
):
    env.reset()
    lua.execute(injection)
    rejects(resolve(unique, during_write=True), reason)
print("During-write scans accept prior edits, reject mid-scan changes, other tabs and stale selection OK")

env.reset()
head = page(limit=2)
cursor = head["page_version"]
assert head["next_offset"] == 2
for change in (
    "rows[5].B_UISEL=1", "rows[5].B_HIDDEN=1", "rows[5].B_VISIBLE=0", "rows[5].I_CUSTOMCOLOR=0x1000000",
    "rows[5].I_NUMBER=1", "rows[5].D_STARTPOS=1.74", "rows[5].D_ENDPOS=2.20000000000001",
    'rows[5].P_NAME="新批注"', 'rows[5]=make(99,9,1.73,2.2,"尾音短一点")',
    "rows[5],rows[6]=rows[6],rows[5]", "table.remove(rows,1)",
):
    env.reset()
    lua.execute(change)
    rejects(page("-", 2, 2, cursor), "STALE_CURSOR")
env.reset()
env.rev += 1
assert page("-", 4, 2, cursor)["markers"] == all_rows[2:]
rejects(page("-", 2, 2, cursor, key="a"*31 + "b"), "STALE_CURSOR")
rejects(page("-", 2, 7, cursor), "BAD_OFFSET")
rejects(page("visible", 2, 2, cursor), "STALE_CURSOR")
first = page("selected", 1)
filtered_token = first["page_version"]
lua.execute('rows[5].P_NAME="不在所选中"')
assert page("selected", 1, 1, filtered_token)["markers"] == selected[1:]
lua.execute("rows[2].B_UISEL=0;rows[5].B_UISEL=1")
rejects(page("selected", 1, 1, filtered_token), "STALE_CURSOR")
for invalid in ("all", "selected,", "visible,selected", "visible,visible", "hidden", "editor"):
    rejects(page(invalid), "BAD_QUERY")
for invalid in (0, 1.5, 129):
    rejects(page(limit=invalid), "BAD_QUERY")
print("Cursor membership, exact bounds, relevant states, filtering, query and page limits OK")

for api in ("GetRegionOrMarker", "GetRegionOrMarkerInfo_Value", "GetSetRegionOrMarkerInfo_String"):
    env.reset()
    env.reaper[api] = None
    old = page()
    assert old["total"] == 6
    assert old["markers"] == [{k: v for k, v in row.items()
                               if k not in {"marker_ref", "region_ref", "hidden", "visible", "selected"}}
                              for row in all_rows]
    for mode in ("visible", "selected", "selected,visible"):
        rejects(page(mode), "MARKER_STATE_UNAVAILABLE")
    for token in ("selected", ordinary):
        rejects(resolve(token), "MARKER_STATE_UNAVAILABLE")
    lua.execute("rows={}")
    rejects(page("selected"), "MARKER_STATE_UNAVAILABLE")
for mutation, code in (
    ("rows[3].B_UISEL=nil", "MARKER_STATE_UNAVAILABLE"),
    ("rows[3].B_VISIBLE=2", "MARKER_STATE_UNAVAILABLE"),
    ('rows[3].GUID="bad"', "MARKER_STATE_UNAVAILABLE"),
    ('rows[3].GUID=string.rep("0",32)', "MARKER_STATE_UNAVAILABLE"),
    ('rows[3].GUID=string.rep("F",32).."-"', "MARKER_STATE_UNAVAILABLE"),
    ("rows[3].GUID=rows[2].GUID", "MARKER_STATE_UNAVAILABLE"),
    ("rows[2].P_NAME=nil", "MARKER_UNAVAILABLE"),
    ("rows[2].P_NAME=string.char(255)", "MARKER_UNAVAILABLE"),
    ("rows[2].D_STARTPOS=0/0", "MARKER_UNAVAILABLE"),
    ("rows[2].D_ENDPOS=1e307", "MARKER_UNAVAILABLE"),
    ("inject=function() rev=rev+1 end", "SNAPSHOT_CHANGED"),
    ("inject=function() project={} end", "SNAPSHOT_CHANGED"),
):
    env.reset()
    lua.execute(mutation)
    rejects(page(), code)
env.reset()
lua.execute("rows={};for i=1,129 do rows[i]=make(i,i,i,nil,string.rep('a',4096)) end")
rejects(page(), "RESULT_TOO_LARGE")
assert page(limit=64)["next_offset"] == 64
lua.execute("inject=function() now=now+.01 end")
rejects(page(), "MARKER_UNAVAILABLE")
print("Legacy list fallback, unavailable flags, project changes, oversized and slow pages OK")
