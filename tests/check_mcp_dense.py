"""Envelope wire boundaries and host-side ownership, without REAPER."""
from pathlib import Path
import re
import sys

from jsonschema import Draft202012Validator
from lupa.lua54 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/mcp"))
from server import catalog_for, invoke

project = "p_" + "a"*32
track = "t_" + "b"*12 + "_" + "A"*32
target = dict(track_ref=track, lane="pan", start_ms=100, end_ms=2200)
points = [dict(time_ms=101+i*.5+(i % 3)*.03125, value=(i % 17-8)/8,
               shape="bezier", tension=(i % 7-3)/4) for i in range(4097)]


def write(n, **options):
    return dict(op="envelope.write", points=points[:n], unit="pan", **target, **options)


def batch(*ops):
    return dict(project_ref=project, operations=list(ops))


class Inspect:
    def query(self, command, ref):
        assert ref == project
        return {"wire": command}


def preview(*ops):
    return invoke(Inspect(), "marine_changes_preview", batch(*ops))


clear = dict(op="envelope.clear", dense=True, **target)
for writes in (False, True):
    schema = next(t.inputSchema for t in catalog_for(writes) if t.name == "marine_changes_preview")
    validator = Draft202012Validator(schema)
    for op in (write(256), write(257, dense=True), write(4096, dense=True), clear):
        validator.validate(batch(op))
    for op in (write(257), write(4097, dense=True), write(257, dense=False), write(1, dense="yes"),
               dict(clear, points=[]), dict(clear, param_ref="k0_"+"b"*16)):
        assert not validator.is_valid(batch(op))

assert preview(write(256))["wire"].startswith("batch a,pan,")
wire = preview(write(1024, dense=True))["wire"]
assert wire.startswith("batch_env A,pan,") and 16384 < len(wire)+33 <= 262144
assert preview(clear)["wire"].endswith(",clear,-")
assert preview(write(256), write(256))["max_request_bytes"] == 16384
assert preview(write(256), write(256), clear)["error"] == "BATCH_TOO_LARGE"
assert preview(write(4096, dense=True), write(4096, dense=True))["error"] == "BATCH_TOO_LARGE"
assert preview(write(256), write(1024, dense=True))["wire"].startswith("batch_env a,pan,")
print("Read/review schemas, explicit envelope transport and ordinary/total ceilings OK")


class Receipt:
    def query(self, command, ref=None):
        assert command == "status test"
        return dict(state="applied", verified=[dict(op="envelope.write", target={**target, "unit":"pan"},
                                                     active=True, points=points[:1])])


single = invoke(Receipt(), "marine_changes_status", {"idempotency_key": "test"})
assert single["verified"][0]["curve"]["first"] == points[0]
assert single["verified"][0]["curve"]["last"] == points[0]

# A peer can edit the next point while DeleteEnvelopePointEx is returning.
# A count alone misses the value and selection cases. Also test an insertion
# whose return value cannot identify who put the new point there.
lua = LuaRuntime(unpack_returned_tuples=True)
lane = (ROOT / "src/mcp/envelopes.lua").read_text("utf8")
lua.execute(r"""
local r,e={},{}
local count,proj,op=1,1,"check"
local function ref(t) return "t_1" end
local function number(t,field) return 0 end
local function array() return {} end
local function requireThat(pass,code) if not pass then error(code) end end
local function fold(h,v) for i=1,#v do h=h*33+v:byte(i) end return h end
function r.GetTrack() return 1 end
function r.GetTrackEnvelopeByChunkName() return e end
function r.CountAutomationItems() return 0 end
function r.GetEnvelopeScalingMode() return 0 end
function r.GetEnvelopeStateChunk() return true,"<PANENV2\nACT 1\n>" end
function r.GetEnvelopePoint(env,i) return true,table.unpack(env[i+1]) end
function r.CountEnvelopePoints(env) return #env end
function r.ScaleFromEnvelopeMode(_,v) return v end
function r.ScaleToEnvelopeMode(_,v) return v end
function r.Envelope_SortPoints(env) table.sort(env,function(a,b) return a[1]<b[1] end) end
""" + lane + r"""
local function setup()
  local x=envIO.resolve("pan,t_1,-,1000,2000")
  local old,n
  old,n,x.outside,x.indices,x.total=envIO.points(x,0,256)
  return {x=x,after={},action="envelope.clear",dst={}}
end
for _,mode in ipairs({"left","value","select"}) do
  e={{.875,.375,5,-.25,true},{1.125,.25,5,-.125,true},{1.625,.5,0,0,false},{2,.625,4,0,true}}
  local calls=0
  function r.DeleteEnvelopePointEx(env,_,i)
    calls=calls+1
    table.remove(env,i+1)
    if mode=="left" then table.insert(env,2,{.9375,.4375,0,0,false})
    elseif mode=="value" then env[2][2]=.4375
    else env[2][5]=false end
    return true
  end
  local step=setup()
  assert(not pcall(envIO.write,step) and calls==1)
  assert(not envIO.restore(step.x))
end
e={{.875,.375,5,-.25,true},{2,.625,4,0,true}}
function r.InsertEnvelopePoint(env,t,v,s,b,sel)
  table.insert(env,2,{t,v,s,b,sel})
  return false
end
local step=setup()
step.after={{time_ms=1250,value=.5,shape="linear",tension=0}}
step.action="envelope.write"
assert(not pcall(envIO.write,step))
assert(not envIO.restore(step.x) and #e==3)
""")
print("Rechecked exact point before each deletion and retained unowned insert")

# Both write and clear show the first and last times from the chosen curve.
review = (ROOT / "src/mcp/changes.lua").read_text("utf8")
start = review.index("  local c=envIO.curve(#after>0 and after or old)")
body = review[start:review.index("  if x.byDisplay then", start)]
render = lua.execute(lane + """
return function(old,after)
  local detail=""
""" + body + """
  return detail
end
""")
for times in ((1001.99999999999,), (1001.99999999998, 1001.99999999999),
              (1001.5, 1001.5000000000006), (1001.0000000000003, 1001.00000000001),
              (86399998.0000001, 86399999.99999999), (129.125, 1919.41015625)):
    pts = lua.table_from([dict(time_ms=t, value=.25, shape="linear", tension=0) for t in times],
                         recursive=True)
    for text in (render(pts, lua.table()), render(lua.table(), pts)):
        shown = re.findall(r"([0-9.eE+-]+) ms=", text)
        assert list(map(float, shown)) == [times[0], times[-1]], text
        if times[0] == 129.125:
            assert shown == ["129.125", "1919.41015625"]
print("Envelope review preserves exact endpoint times and ordinary labels")
