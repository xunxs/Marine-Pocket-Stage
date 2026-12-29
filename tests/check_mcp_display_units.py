"""Exercise exact display intents in the assembled Action, with no live host or plug-ins."""
import ast
import json
from pathlib import Path
import struct
import sys

from lupa.lua54 import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
from build_lab import assemble_action

# Reuse the in-memory FX tree and edit counters without running its test suite.
fixture = ast.parse(Path(__file__).with_name("check_mcp_container_batch.py").read_bytes())
model = next(ast.literal_eval(n.value) for n in fixture.body
             if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "MODEL")
lua = LuaRuntime(unpack_returned_tuples=True)
g, run = lua.globals(), lua.compile(assemble_action())
lua.execute(model + r"""
local config,set=r.TrackFX_GetNamedConfigParm,r.TrackFX_SetParamNormalized
function r.TrackFX_GetNamedConfigParm(t,i,key)
  if key=="param.0.automatable" then return true,"1" end
  return config(t,i,key)
end
function r.TrackFX_GetParameterStepSizes() return discrete,1,0,0,false end
local function single(x) return (string.unpack("f",string.pack("f",x))) end
function r.TrackFX_SetParamNormalized(t,i,k,v) return set(t,i,k,single(v)) end
function r.TrackFX_FormatParamValueNormalized(t,i,k,x)
  probes=probes+1
  if badReadback and edits==1 then return true,"0.00349999 secs" end
  local s=display(x)
  return s~=nil,s
end
function r.TrackFX_GetParam(t,i,k) return 4*target.value-1,-1,3 end
function r.TrackFX_FormatParamValue(t,i,k,x)
  return r.TrackFX_FormatParamValueNormalized(t,i,k,(x+1)/4)
end
-- Synthetic nonlinear display with single-precision inputs and compact notation.
function quartic(x) return string.format("%.6g secs",32.0003*single(x)^4) end
display=quartic
""")
KEY = "0123456789abcdef" * 2
TRACK = f"t_{KEY[:12]}_" + "A" * 32


def call(command):
    g.query, g.reply, g.probes = KEY + " 0 " + command, None, 0
    before = g.opens, g.edits, g.target.value
    run()
    if not command.startswith("commit "):
        assert (g.opens, g.edits, g.target.value) == before
    lines = g.reply.split("\n", 2)
    proof = lines.pop(0) if len(lines) > 1 else None
    return json.loads(lines[0]), proof


fx = call(f"fx {TRACK}")[0]["tracks"][0]["fx"][3]["fx_ref"]


def parameter():
    return call(f"fx {TRACK} {fx} 0 5 - options")[0]["tracks"][0]["fx"][0]["parameters"][0]


row = parameter()
assert row["display"] == "2.00002 secs" and row["display_unit"] == "ms"
param = row["param_ref"]


def edit(text):
    return f"u,{fx},{param},{text.encode().hex()}"


def preview(text, error=None):
    data, _ = call("batch " + edit(text))
    assert data["preview_only"] and data["writes_performed"] == 0, data
    if error:
        assert data["state"] == "rejected" and data["error"] == error and not data.get("changes"), data
        return data
    assert data["state"] == "previewed", data
    return data["changes"][0]


def commit(text):
    op = edit(text)
    plan, proof = call("prepare " + op)
    assert proof and plan["state"] == "previewed", plan
    assert call(f"verify {proof} {op}")[1] == proof
    return call(f"commit {proof} {op}")[0]


for text, seconds in (("1.6 ms", "0.0016 secs"), ("3.5 ms", "0.0035 secs"), ("40 ms", "0.04 secs")):
    p = preview(text)
    assert p == preview(seconds) and p["display_after"] == seconds
    assert g.quartic(p["after"]) == seconds and g.probes <= 75
    print(text, "->", p["after"], seconds, "format calls", g.probes)
    result = commit(text)
    assert result["state"] == "applied" and result["writes_performed"] == 1, result
    assert result["verified"][0]["parameter"]["display"] == seconds
    assert call("batch " + edit(seconds))[0]["state"] == "already_satisfied"

for text in ("3.5ms", "+3.50 毫秒", "0.0035 SEC", "0.0035 s", "0.0035 秒", "3.5E−3\u202fSECS",
             "3.5000000000000000000 ms"):
    assert preview(text) == preview("0.0035 secs")
assert preview("9.5e-7 secs") == preview("0.00095 ms")
assert "e-" in preview("9.5e-7 secs")["display_after"]
assert preview("0 ms")["after"] == 0 and preview("32000.3 ms")["after"] == 1
assert preview("32000.4 ms", "DISPLAY_OUT_OF_RANGE")["nearest"] == "32.0003 secs"
for text in ("1e secs", "1e- secs", "1 e3 secs", "1e-999 secs", "1e309 secs", "1e-320 secs",
             "3.50000000000000001 ms", "18446744073709552 secs", "1e-3e2 s", "1,6 ms", "1 m s",
             "-inf secs", "NaN ms", "3.5 msecs", "3.5 secs extra"):
    preview(text, "BAD_DISPLAY_VALUE")
for text in ("3.5", "3.5 Hz", "3.5 dB", "3.5 dBTP", "3.5 %"):
    preview(text, "DISPLAY_UNIT_UNAVAILABLE")

# The raw envelope interval differs from [0,1]. Both paths use the host formatter.
points = "_".join(struct.pack(">d", i).hex() + "0"*17 + text.encode().hex()
                  for i, text in enumerate(("1.6 ms", "0.0035 secs", "40 ms")))
result, _ = call(f"batch a,fx,{fx},{param},0,500,display,{points}")
assert [p["display"] for p in result["changes"][0]["after"]] == ["0.0016 secs", "0.0035 secs", "0.04 secs"]
g.badReadback, g.edits = True, 0
old = g.target.value
failed = commit("3.5 ms")
assert failed["error"] == "DISPLAY_READBACK_FAILED" and failed["state"] == "rolled_back", failed
assert g.target.value == old and failed["restored_steps"] == [1]
g.badReadback = False


def curve(expression):
    g.display = lua.eval("function(x) return " + expression + " end")


curve('string.format("%.12g secs",32*x^4)')
assert preview("3.5 ms")["display_after"] == "0.0035 secs"  # narrower than 2^-27
curve('string.format("%.6g secs",0.000999068*x)')
assert preview("0.499534 ms")["display_after"] == "0.000499534 secs"  # avoid double rounding
curve('string.format("%.6g kHz",8*x)')
assert preview("3200 Hz") == preview("3.2 kHz")
curve('x<.001 and "-inf 分贝" or x>.999 and "+inf dB" or string.format("%.1f dB",20*x-10)')
assert preview("-3.5 dB")["display_after"] == "-3.5 dB"
preview("-3.5 dBTP", "DISPLAY_UNIT_UNAVAILABLE")
curve('x<.5 and string.format("%.2f ms",2000*x) or string.format("%.5f s",2*x)')
assert preview("1 sec")["display_after"] == "1.00000 s"
curve('x<.5 and "0.004 secs" or "0.003 secs"')
for text, nearest in (("3.45 ms", "0.003 secs"), ("3.55 ms", "0.004 secs")):
    assert preview(text, "DISPLAY_NOT_REPRESENTABLE")["nearest"] == nearest
outside = preview("2 ms", "DISPLAY_OUT_OF_RANGE")
assert (outside["unit"], outside["min"], outside["max"], outside["nearest"]) == ("ms", 3, 4, "0.003 secs")
for expression in ('"2 ms"', 'string.format("%.4f ms",math.sin(x*4))',
                   'x==.34375 and "0 ms" or string.format("%.5f ms",x*10)'):
    curve(expression)
    preview("3.5 ms", "DISPLAY_NOT_MONOTONIC")
for expression in ('nil', 'tostring(x)', 'x==0 and "0 Hz" or quartic(x)', 'x==1 and "32" or quartic(x)',
                   'x==.5 and "1 dB" or quartic(x)', 'x==0 and "-inf dB" or quartic(x)'):
    curve(expression)
    preview("3.5 ms", "DISPLAY_UNIT_UNAVAILABLE")
curve('string.format("%.2f",x)')
assert parameter()["display_unit"] == "number" and preview("0.75")["display_after"] == "0.75"

# Two discrete labels can denote the same physical time. They remain distinct choices.
g.discrete, g.target.value = True, 0
curve('x<.5 and "3.5 ms" or "0.0035 secs"')
assert parameter()["options"] == ["3.5 ms", "0.0035 secs"]
assert preview("0.0035 SECS")["after"] == 1
preview("0.0035 s", "ENUM_VALUE_UNKNOWN")
preview("3.50 ms", "ENUM_VALUE_UNKNOWN")
print("Display aliases, precision, raw envelopes, readback, units, bounds, monotonicity and enum labels OK")
