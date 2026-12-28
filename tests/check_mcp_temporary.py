"""Exercise the assembled Action's real transient-state reader, no REAPER or disk output."""
import json

from check_mcp_stems_plan import model, request, group

TAKE = "{ABCDABCD-1111-4321-ABCD-123412341234}"


def fixture():
    h = model("single", 1, 0)
    h.env.take = TAKE
    h.lua.execute("""
local r=reaper
local proj=r.EnumProjects()
local key="tempV1:"..tostring(proj)..":"..r.GetTrackGUID(r.GetMasterTrack(proj))
marker,live,eligible,repeatOn,loopA,loopB="","",true,1,.5,2
function r.GetExtState(ns,id)
  if ns~="MarinePocketStage" or not id:find("^tempV1:") then return "" end
  return id==key and marker or "unrelated|profile"
end
function r.MarineDeck_CompareState() return live end
function r.MarineRead_InMix() return eligible end
function r.GetSet_LoopTimeRange2(p,set,loop)
  assert(p==proj and not set)
  if loop then return loopA,loopB end
  return .125,.25
end
function r.GetSetRepeatEx(p,v) assert(p==proj and v==-1); return repeatOn end
function r.CountProjectMarkers() return 0 end
function r.GetSetMediaItemTakeInfo_String(item,k) return true,k=="GUID" and take or "Fixture" end
function r.GetMediaSourceSampleRate() return hz or 48000 end
function r.GetMediaSourceNumChannels() return channels or 2 end
function r.GetSelectedMediaItem() return r.GetTrack(nil,1) end
function r.GetMediaItemTrack(item) return item end
""")
    return h


def transient(h, token=51, gain=602, delta=26000, flags=513, matched=1):
    h.env.live = f"{token}|{gain}|{delta}|100000|{flags}|48000|2|{TAKE}"
    h.env.marker = f"b|{matched}|{gain}|none|mix|0.5|2|1|{token}|trans|{delta}|100000"


def event(h, op, error=None):
    h.env.request = f"{h.project[2:]} 0 {op}"
    h.env.reply = h.env.metrics = None
    h.run()
    reply = h.env.reply
    data = json.loads(reply.split("\n")[-1])
    assert data.get("error") == error, (op, data)
    if error:
        assert not reply.startswith("@pcm")
    return data


def run():
    h = fixture()
    g = h.env
    single = f"y,render,Output,post_fx,{h.ids[2]},125,97"
    multi = group(h)
    listen = f"q,0,120,0,125,97 r,post_fx,{h.ids[2]},1"
    measure = f"measure {h.ids[2]} pre_fx 125 97"
    save = "y,save,Output"
    normal = {spec: request(h, spec)[1] for spec in (listen, single, multi, save)}
    for state, code in (("listen", "MONITOR_ACTIVE"), ("solo", "MONITOR_ACTIVE"),
                        ("track", "MONITOR_ACTIVE"), ("dry", "MONITOR_ACTIVE"),
                        ("check", "RESTORE_PENDING"), ("pending", "RESTORE_PENDING")):
        g.marker = f"none|0|0|{state}|none|0|0|0|0|none|0|0"
        for spec, proof in normal.items():
            request(h, spec, error="DECK_" + code)
            request(h, spec, "verify", proof, error="DECK_" + code)
        event(h, measure)
    for case in ("not|valid", "none|0|0|none|none|0|0|0|0|none|0|0|extra"):
        g.marker = case
        request(h, single, error="DECK_RESTORE_PENDING")
    g.marker = "none|0|0|none|seg|1e999|1e999|1|0|none|0|0"
    request(h, save, error="DECK_RESTORE_PENDING")
    request(h, single)
    print("Project-specific markers, temporary monitor holds and uncertain restoration verified")

    for kind in ("mix", "seg", "check", "pending"):
        g.marker = f"none|0|0|none|{kind}|0.5|2|1|0|none|0|0"
        for spec in (single, multi, listen):
            assert request(h, spec, "verify", normal[spec])[1] == normal[spec]
        request(h, save, error="DECK_" + ("LOOP_ACTIVE" if kind in ("mix", "seg") else "RESTORE_PENDING"))
    g.marker = "none|0|0|none|seg|0.5|2|1|0|none|0|0"
    g.loopA = 1.75
    request(h, save)
    request(h, save, "commit", normal[save], error="PLAN_CHANGED")
    g.loopA = .5
    print("Fixed windows independent of loop-only changes, manual takeover still binds new save range")

    transient(h)
    event(h, measure, "DECK_COMPARE_ACTIVE")
    event(h, measure.replace(h.ids[2], h.ids[1]))
    event(h, measure.replace("125 97", "1250 97"))
    assert event(h, measure + " p")["window"]["source"] == "project"
    for spec in (single, multi, listen, save):
        request(h, spec, error="DECK_COMPARE_ACTIVE")
        request(h, spec, "verify", normal[spec], error="DECK_COMPARE_ACTIVE")
    print("No implicit A for B, disjoint pre-FX windows and unrelated tracks still readable")

    for src, label in (("p", "project"), ("b", "in_mix")):
        for spec in (single + "," + src, multi + "," + src, listen.replace(" r,", "," + src + " r,")):
            transient(h)
            # Trial B can have a different native format. The frozen RPP
            # must be verified as the original A, even for multi-target B.
            g.hz, g.channels = 44100, 1
            pre, proof = request(h, spec)
            assert pre["window"]["source"] == label and ("_deck" + src) in proof
            assert TAKE not in json.dumps(pre) and g.marker not in proof
            assert request(h, spec, "verify", proof)[1] == proof
            if spec.startswith("y,"):
                request(h, spec, "commit", proof)
                g.hz, g.channels = 48000, 2
                request(h, spec, "commit", proof, copy=True)
                g.hz, g.channels = 44100, 1
            else:
                assert event(h, f"begin {proof} {spec}")["state"] == "authorized"
            for changes in (dict(token=52), dict(gain=601), dict(delta=-1000), dict(flags=512), dict(matched=0)):
                transient(h, **changes)
                request(h, spec, "verify", proof, error="SOURCE_CHANGED" if src == "b" else None)
            transient(h)
            g.eligible = False
            request(h, spec, error="DECK_SOURCE_UNAVAILABLE" if src == "b" else None)
            g.eligible = True
            g.live = g.marker = ""
            g.hz, g.channels = 48000, 2
            request(h, spec, "verify", proof, error="DECK_COMPARE_REQUIRED" if src == "b" else None)
    print("A/B choices bound across preview, approval and worker, including token, trim, offset, pitch and format")
    transient(h)
    g.marker = ""
    request(h, single, error="DECK_COMPARE_ACTIVE")
    g.live = "?"
    request(h, single, error="DECK_RESTORE_PENDING")
    transient(h)
    g.marker = g.marker.replace("602", "600")
    request(h, single + ",b", error="DECK_RESTORE_PENDING")
    g.live = g.marker = ""
    g.reaper.MarineRead_InMix = False
    request(h, single + ",p", error="DECK_SOURCE_UNAVAILABLE")
    request(h, single)
    print("Missing marker, stale mapping, uncertain source and old bridge verified")


if __name__ == "__main__":
    run()
