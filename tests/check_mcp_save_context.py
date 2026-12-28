"""Pure Lua file plans with synthetic ranges and a project-scoped deck reporter.

The test ends at the native file_ready gate. No REAPER, installer or save API.
"""
import json
import math
from itertools import product

from check_mcp_stems_plan import fx, model, request


def fixture(kind):
    h = model("single", 1, 0)
    h.env.saved = "" if kind == "first" else "D:/model/lab.rpp"
    # Supply the deck's readings only. Execute the actual save guard and
    # keep the existing probe's read counters, proof and phase assertions.
    marker = "local function filePlan(spec)"
    assert fx.PROBE.count(marker) == 1
    h.run = h.lua.compile(fx.PROBE.replace(marker, "reader.temporary=report\n" + marker))
    h.lua.execute("""
local r=reaper
local proj=r.EnumProjects()
local other={}
local states={[other]={b="b",rack="pending",loop="seg"}}
clock={1,2,3,4,0}
marker,transport,revision=1,0,1
folder="D:/model"
calls,ranges,repeats=0,0,0
function deck(b,rack,loop) states[proj]={b=b,rack=rack,loop=loop} end
deck("none","none","none")
function report(p)
  assert(p==proj)
  calls=calls+1
  return states[p]
end
function r.CountProjectMarkers() return 1 end
function r.EnumProjectMarkers3(p,i)
  assert(p==proj and i==0)
  return 1,false,marker,0,"Fixture",1,0
end
function r.GetProjectPathEx(p) assert(p==proj);return folder end
function r.GetPlayState() return transport end
function r.GetProjectStateChangeCount() return revision end
function r.GetSet_LoopTimeRange2(p,set,loop,a,b,seek)
  assert(p==proj and set==false and a==0 and b==0 and seek==false)
  ranges=ranges+1
  if loop then return clock[3],clock[4] end
  return clock[1],clock[2]
end
function r.GetSetRepeatEx(p,v)
  assert(p==proj and v==-1)
  repeats=repeats+1
  return clock[5]
end
""")
    return h


def plans(kind):
    h = fixture(kind)
    g = h.env
    spec = "y," + kind + ",Test"
    name = "project.save_first" if kind == "first" else "project.save_copy"

    def check(phase, proof="", error=None):
        before = (g.calls, g.ranges, g.repeats)
        data, evidence = request(h, spec, phase, proof, error=error)
        assert g.calls == before[0]+1
        assert "D:/model" not in json.dumps(data)
        if error and error.startswith("DECK_"):
            assert h.probe["chunks"] == 0 and (g.ranges, g.repeats) == before[1:]
        elif error != "SNAPSHOT_UNAVAILABLE":
            assert (g.ranges, g.repeats) == (before[1]+2, before[2]+1)
        if not error:
            assert data["changes"][0]["op"] == name
        return evidence

    proof = check("prepare")
    assert check("verify", proof) == proof
    check("batch")
    check("commit", proof)
    for full in (False, True):
        args = dict(project_ref=h.project, operations=[dict(op=name, stem="Test")], full=full)
        fx.SCHEMAS["marine_changes_preview"].validate(args)
        preview = fx.invoke(h, "marine_changes_preview", args)
        assert preview["state"] == "previewed" and preview["writes_performed"] == 0
        assert preview["changes"][0]["op"] == name and "D:/model" not in str(preview)

    # A temporary state may start before preview, before apply or in the
    # confirmation window. All combinations must honor the same priority.
    for b, rack, loop in product(("none", "b", "check"),
                                 ("none", "listen", "solo", "pending", "check", "track", "dry"),
                                 ("none", "mix", "seg", "pending", "check")):
        g.deck(b, rack, loop)
        if {"check", "pending"}.intersection((b, rack, loop)):
            error = "DECK_RESTORE_PENDING"
        elif rack != "none":
            error = "DECK_MONITOR_ACTIVE"
        elif b != "none":
            error = "DECK_COMPARE_ACTIVE"
        elif loop != "none":
            error = "DECK_LOOP_ACTIVE"
        else:
            continue
        check("batch", error=error)
        check("prepare", error=error)
        check("verify", proof, error)
        check("commit", proof, error)
    g.deck("none", "none", "none")
    check("commit", proof)
    print(name, "104 temporary combinations in four phases blocked, other project ignored")

    # Same revision, one changed endpoint at a time. Even one ULP may
    # disappear in tostring(). A new plan with this manual range is valid.
    for i in range(1, 6):
        value = g.clock[i]
        g.clock[i] = math.nextafter(value, math.inf) if i < 5 else 1
        check("verify", proof, "PLAN_CHANGED")
        check("commit", proof, "PLAN_CHANGED")
        fresh = check("prepare")
        assert fresh != proof
        check("commit", fresh)
        g.clock[i] = value
    h.lua.execute("clock={0,0,-1,.5,1}")
    manual = check("prepare")
    g.revision = 9
    check("commit", manual)
    g.marker = 2
    check("commit", manual, "PLAN_CHANGED")
    g.marker = 1
    h.lua.execute("reaper.GetTrack(nil,2).D_VOL=.375")
    check("commit", manual, "PLAN_CHANGED")
    print(name, "all five independent facts, stable manual values, revision, marker and track guards OK")

    h.lua.execute("""
local getRange,getRepeat=reaper.GetSet_LoopTimeRange2,reaper.GetSetRepeatEx
function resetClock()
  clock={1,2,3,4,0}
  reaper.GetSet_LoopTimeRange2,reaper.GetSetRepeatEx=getRange,getRepeat
end
resetClock()
""")
    valid = check("prepare")
    for bad in ("clock[1]=0/0", "clock[2]=math.huge", "clock[3]=5", "clock[4]=nil", "clock[5]=-1",
                "clock[5]=false", "reaper.GetSetRepeatEx=function() error('private') end",
                "reaper.GetSetRepeatEx=nil", "reaper.GetSet_LoopTimeRange2=nil"):
        h.lua.execute(bad)
        check("prepare", error="SNAPSHOT_UNAVAILABLE")
        check("commit", valid, "SNAPSHOT_UNAVAILABLE")
        g.resetClock()
        check("commit", valid)
    g.report = None
    request(h, spec, "commit", valid, error="DECK_RESTORE_PENDING")
    print(name, "invalid, unavailable and throwing range/repeat reads rejected")


def controls():
    h = fixture("first")
    g = h.env
    spec = "y,first,Demo"
    _, proof = request(h, spec)
    g.transport = 1
    request(h, spec, "commit", proof, error="STOP_TRANSPORT")
    g.transport, g.folder = 0, "D:/other"
    request(h, spec, "commit", proof, error="PLAN_CHANGED")
    g.saved = "D:/model/lab.rpp"
    request(h, spec, error="PROJECT_ALREADY_SAVED")
    g.occupied = "d:/model/demo.rpp"
    request(h, "y,save,Demo", error="OUTPUT_EXISTS")
    # Explicit audio windows don't acquire the RPP's extra dependencies.
    spec = "y,render,Audio,master,-,125,97"
    _, proof = request(h, spec)
    before = g.ranges, g.repeats
    g.deck("none", "none", "seg")
    h.lua.execute("clock={3,5,6,8,1}")
    request(h, spec, "commit", proof)
    tone = dict(op="media.synthesize", stem="Tone", duration_ms=50, layers=[dict(wave="sine", hz=220)])
    data = fx.invoke(h, "marine_changes_preview", dict(project_ref=h.project, operations=[tone]))
    assert data["state"] == "previewed" and (g.ranges, g.repeats) == before
    print("First-save, file collision and unchanged fixed-window render and synth guards OK")


if __name__ == "__main__":
    for kind in ("first", "save"):
        plans(kind)
    controls()
