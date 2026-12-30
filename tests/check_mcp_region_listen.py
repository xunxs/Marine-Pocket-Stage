"""Guarded, positioned region auditions with the actual assembled planner. No REAPER."""
import json

from jsonschema import Draft202012Validator as Validator
from check_mcp_fixed_fx import fixture, reset, edits, snapshot, server, PREVIEW, lua, g, project, query, track

TAP = dict(position="master", region_ref="selected")
READ = "marine_timeline_get"
MODEL = r"""
local r=reaper
function r.MarineRead_InMix() return false end
function new_cues()
  cues={}
  for i=1,4 do
    cues[i]={GUID=string.format("{11111111-1111-1111-1111-%012x}",i),B_ISREGION=1,I_NUMBER=i,
      B_HIDDEN=0,B_VISIBLE=1,B_UISEL=i==2 and 1 or 0,P_NAME="Short",D_STARTPOS=.64,D_ENDPOS=1.1}
  end
  local m=cues[1]
  m.I_NUMBER,m.B_ISREGION,m.D_STARTPOS,m.D_ENDPOS,m.P_NAME,m.B_UISEL=2,0,.413,0,"",1
  cues[2].P_NAME="尾音短一点"
  cues[3].D_STARTPOS,cues[3].D_ENDPOS=.9750269,1.575961
  cues[4].D_STARTPOS,cues[4].D_ENDPOS=1.73,7.42
end
function r.CountProjectMarkers() return #cues,1,#cues-1 end
function r.GetRegionOrMarker(_,i) return cues[i+1] end
function r.GetRegionOrMarkerInfo_Value(_,x,k) return x[k] end
function r.GetSetRegionOrMarkerInfo_String(_,x,k,s,w) assert(not w);return true,x[k] end
new_cues()
"""


class Host:
    """Use both real Lua reads. Only supply the extension's single-listen routing."""
    def __init__(self):
        self.calls = []

    def query(self, cmd, ref):
        assert ref == project
        self.calls.append(cmd)
        if cmd.startswith(("audition ", "measureonce ")):
            cmd = "batch " + cmd.split(" ", 1)[1]
        return json.loads(query(cmd))


def send(h, name, **args):
    return server.invoke(h, name, dict(project_ref=project, full=True, **args))


def listen(h, **changes):
    return send(h, PREVIEW, listen={**TAP, **changes})


def test_contract():
    valid = Validator(server.definition("listen"))
    for duration in (4000, 4001, 16000, 16001):
        clip = dict(position="master", start_ms=0, duration_ms=duration)
        assert valid.is_valid(clip) == (duration <= 16000)
        for recipient in ("mcp_client", "metrics_only", "local"):
            allowed = 16000 if recipient == "local" else 4000
            assert valid.is_valid(dict(clip, recipient=recipient)) == (duration <= allowed)
    for extra in [{}, dict(within_ms=[300, 900]), dict(before_ms=50, after_ms=125, recipient="metrics_only")]:
        valid.validate({**TAP, **extra})
    schema = Validator(next(x.inputSchema for x in server.catalog_for(True) if x.name == PREVIEW))
    for w in [dict(TAP, start_ms=0), dict(TAP, duration_ms=500), dict(TAP, within_ms=[0]),
              dict(TAP, after_ms=True), dict(TAP, before_ms=-1), dict(TAP, before_ms=4001),
              dict(TAP, region_ref="selected\n"), dict(TAP, region_ref="7"), dict(TAP, track_ref=track),
              dict(region_ref="selected"), dict(position="master", start_ms=0, duration_ms=120, after_ms=1)]:
        # Some validators accept a final newline under $. The wire boundary must not.
        if w.get("region_ref") == "selected\n":
            assert listen(Host(), region_ref="selected\n")["error"] == "INVALID_ARGUMENTS"
            continue
        assert not valid.is_valid(w), w
        for form in (dict(listen=w), dict(operations=[], scope=dict(render=w, max_rounds=0,
                                                                   duration_seconds=10, delivery="compare_only"))):
            args = dict(form, project_ref=project)
            err = next(schema.iter_errors(args))
            refused = server._argument_error(PREVIEW, args, err)
            assert refused["state"] == "rejected" and refused["writes_performed"] == 0
    assert not server._valid_listen_window(TAP)


def test_bounds():
    h = Host()
    ordinary = send(h, READ, view="markers")
    rows = ordinary["markers"]
    assert rows[0]["number"] == rows[1]["number"] == 2
    assert rows[0]["marker_ref"].startswith("mk_") and "region_ref" not in rows[0]
    selected = send(h, READ, view="markers", selected_only=True)
    assert selected["total"] == 2 and h.calls[-1].startswith("timeline markers selected ")
    assert send(h, READ, view="markers", visible_only=True, selected_only=True)["total"] == 2
    assert send(h, READ, view="items", selected_only=True)["error"] == "INVALID_ARGUMENTS"
    timed = send(h, READ, view="markers", limit=1)
    assert send(h, READ, view="markers", selected_only=True, cursor=timed["next_cursor"])["error"] == "STALE_CURSOR"
    for recipient in ("local", "metrics_only", "mcp_client"):
        d = listen(h, recipient=recipient, before_ms=125, after_ms=125, pre_roll_ms=350, source="project")
        assert d["state"] == "previewed" and not d["writes_performed"], d
        w = d["window"]
        assert (w["start_ms"], w["duration_ms"], w["end_ms"], w["pre_roll_ms"]) == (515, 710, 1225, 350)
        assert w["recipient"] == recipient and "区域 2" in d["confirmation_text"]
        assert "前 125 ms、后 125 ms 的实际音频" in d["confirmation_text"]
        assert "selected" not in h.calls[-1] and ",region,rg_" in h.calls[-1]
    assert listen(h, before_ms=641)["error"] == "BAD_REGION_WINDOW"
    assert listen(h, pre_roll_ms=641)["error"] == "INVALID_ARGUMENTS"
    assert listen(h, within_ms=[0, 19])["error"] == "BAD_REGION_WINDOW"
    assert listen(h, within_ms=[0, 20])["window"]["duration_ms"] == 20
    assert listen(h, within_ms=[0, 461])["error"] == "BAD_REGION_WINDOW"
    assert listen(h, within_ms=[1, 1])["error"] == "INVALID_ARGUMENTS"
    assert listen(h, region_ref=rows[0]["marker_ref"])["error"] == "INVALID_ARGUMENTS"
    assert listen(h, region_ref=rows[1]["region_ref"].replace(project[2:], "f"*32))["error"] == "STALE_REGION"
    fractional = listen(h, region_ref=rows[2]["region_ref"])["window"]
    assert (fractional["start_ms"], fractional["end_ms"]) == (976, 1575)
    excerpt = listen(h, region_ref=rows[2]["region_ref"], within_ms=[100, 200])["window"]
    assert (excerpt["start_ms"], excerpt["end_ms"]) == (1076, 1175)
    assert listen(h, region_ref=rows[2]["region_ref"], within_ms=[0, 20])["error"] == "BAD_REGION_WINDOW"
    assert listen(h, region_ref=rows[2]["region_ref"], within_ms=[0, 600])["window"] == fractional
    long = rows[3]["region_ref"]
    for recipient in ("metrics_only", "mcp_client"):
        err = listen(h, region_ref=long, recipient=recipient)
        assert err["error"] == "BAD_REGION_WINDOW" and err["details"]["max_duration_ms"] == 4000
    assert listen(h, region_ref=long)["window"]["duration_ms"] == 5690
    assert err["error"] == "BAD_REGION_WINDOW" and err["details"]["region_usable_ms"] == 5690
    assert listen(h, region_ref=long, within_ms=[1000, 5000])["window"]["start_ms"] == 2730
    assert listen(h, region_ref=long, within_ms=[1000, 5000], after_ms=1)["window"]["duration_ms"] == 4001
    assert listen(h, region_ref=long, within_ms=[1000, 5000], after_ms=1, recipient="mcp_client")["error"] == "BAD_REGION_WINDOW"
    g.cues[2].B_UISEL = 0
    assert listen(h)["error"] == "NO_SELECTED_REGION"
    assert listen(h, region_ref=rows[1]["region_ref"])["state"] == "previewed"
    assert listen(h, region_ref=selected["markers"][1]["region_ref"])["error"] == "REGION_SELECTION_CHANGED"
    g.cues[2].B_UISEL = g.cues[3].B_UISEL = 1
    assert listen(h)["error"] == "AMBIGUOUS_REGION"
    assert listen(h, region_ref=selected["markers"][1]["region_ref"])["state"] == "previewed"
    g.new_cues()
    g.cues[2].D_STARTPOS, g.cues[2].D_ENDPOS = .6402, .6408
    for side in ("before_ms", "after_ms"):
        assert listen(h, **{side: 21})["error"] == "BAD_REGION_WINDOW"
    g.new_cues()


def test_lifetime(worker):
    h = Host()
    before = snapshot()
    plan = dict(operations=edits()[:2], scope=dict(render=TAP, delivery="apply_selected"))
    p = send(h, PREVIEW, **plan)
    assert p["state"] == "previewed" and p["scope"]["fixed_candidate"], p
    body = h.calls[-1].removeprefix("batch ")
    assert ",640,460,region," in body
    assert json.loads(query("batch "+body.replace(",640,", ",641,")))["error"] == "REGION_CHANGED"
    proof = query("prepare "+body).split("\n", 1)[0]
    live = proof+" "+body
    assert json.loads(query("begin "+live))["state"] == "authorized"
    assert json.loads(query("trial "+proof+" - "+body))["state"] == "candidate"
    g.cues[2].B_UISEL = 0
    assert worker(project[2:]+" 0 begin "+live, lua.table(controls=lua.table())).state == "authorized"
    for prefix in ("verify ", "begin ", "trial ", "choose "):
        work = proof + (" - " if prefix in ("trial ", "choose ") else " ") + body
        assert json.loads(query(prefix+work))["error"] == "REGION_SELECTION_CHANGED"
    for key, value, code in (("P_NAME", "保留", "REGION_CHANGED"), ("D_STARTPOS", .6401, "REGION_CHANGED"),
                             ("I_NUMBER", 5, "REGION_CHANGED"), ("GUID", "bad", "MARKER_STATE_UNAVAILABLE"),
                             ("GUID", "9"*32, "REGION_SELECTION_CHANGED")):
        g.new_cues()
        g.cues[2][key] = value
        for cmd in ("begin "+live, "choose "+proof+" - "+body):
            refused = json.loads(query(cmd))
            assert refused["error"] == code, (key, refused)
    assert snapshot() == before and g.setsFx == g.blocks == 0
    g.new_cues()
    # Simulated change during the first setter. Restore that change only.
    lua.execute("""
    local r=reaper
    local set=r.TrackFX_SetParamNormalized
    function r.TrackFX_SetParamNormalized(...)
      if setsFx==0 then cues[2].B_UISEL=0 end
      return set(...)
    end
    """)
    refused = json.loads(query("choose "+proof+" - "+body))
    assert refused["error"] == "REGION_SELECTION_CHANGED" and refused["state"] == "rolled_back", refused
    assert refused["restored_steps"] == [1] and snapshot() == before and not refused["remaining_steps"]


def test_responses():
    for mode in ("old", "wrong_id", "changed", "wrong_window", "missing", "end", "scope", "delivery"):
        class Fault(Host):
            def query(self, cmd, ref):
                if mode == "old":
                    assert cmd.startswith("timeline ")
                    return {"error": "BAD_QUERY"}
                res = super().query(cmd, ref)
                if cmd.startswith("timeline "):
                    if mode == "wrong_id":
                        res["region"]["region_ref"] = res["region"]["region_ref"].replace("_u_", "_e_")
                    if mode == "changed":
                        g.cues[3].B_UISEL = 1
                elif mode == "wrong_window":
                    res["window"]["duration_ms"] = 20
                elif mode == "end":
                    res["window"]["end_ms"] = res["scope"]["render"]["end_ms"] = 123456
                elif mode == "scope":
                    res["scope"] = None
                elif mode == "delivery":
                    res["scope"]["delivery"] = "apply_selected"
                else:
                    res.pop("region", None)
                return res
        g.new_cues()
        result = listen(Fault())
        assert result["error"] == {"old":"MARKER_STATE_UNAVAILABLE", "changed":"REGION_SELECTION_CHANGED"}.get(
            mode, "INVALID_RESPONSE"), result
        assert result["preview_only"] and "plan_id" not in result
    g.new_cues()


if __name__ == "__main__":
    worker = fixture()
    reset()
    lua.execute(MODEL)
    test_contract()
    test_bounds()
    test_responses()
    test_lifetime(worker)
    print("PASS region references, exact windows, conflict handling, render copy, compensation and host responses.")
