"""Offline render preflight guard cases. Real Action and server, synthetic host, no write API."""
import json

import check_mcp_fx_budget as fx


def model(layout="wide", n=1023):
    host = fx.Model()
    host.stage(fx.Scene(layout, n))
    return host


def preview(host, *, export=False, ops=None, full=False):
    window = dict(start_ms=125, duration_ms=500, position="master")
    if export:
        args = dict(operations=[dict(op="project.render", stem="Check", **window)])
    else:
        args = dict(operations=ops or [], scope=dict(delivery="compare_only", max_rounds=int(bool(ops)),
                    duration_seconds=60, render=dict(recipient="local", **window)))
    args.update(project_ref=host.project, full=full)
    name = "marine_changes_preview"
    fx.SCHEMAS[name].validate(args)
    return fx._error_next_step(fx.invoke(host, name, args))


def rejected(data, code):
    assert data.get("error") == code and data["state"] == "rejected", (code, data.get("error"))
    assert data["writes_performed"] == 0
    assert not any(k in data for k in ("plan_id", "confirmation_text", "changes", "tracks", "window"))


def discovery():
    class Project:
        def __init__(self, current):
            self.current = current

        def query(self, command):
            assert command == "project"
            return dict(read_only=False, **(dict(render_scan_ms=300) if self.current else {}))

    for current in (False, True):
        compact = fx.invoke(Project(current), "marine_project_get", {})
        assert "render_scan_ms" not in compact and "limits" not in compact
        info = fx.invoke(Project(current), "marine_project_get", {"full": True})
        assert "render_scan_ms" not in info
        limits = info["limits"]
        assert limits["routes_or_fx"] == 512 and limits["response_bytes"] == fx.MAX_REPLY
        assert ("render_scan_ms" in limits) == ("render_snapshot_bytes" in limits) == current
    print("New scan limits visible on demand with the updated Action only OK")


def late_faults():
    for layout, track, last in [("wide", 200, 1022), ("nested", 2, 1022), ("master", 0, 1021)]:
        for field, value, code in [("offline", True, "FX_OFFLINE"), ("fx_ident", "", "FX_UNAVAILABLE")]:
            h = model(layout)
            r = h.env.reaper
            t = r.GetTrack(None, track-1) if track else r.GetMasterTrack(None)
            i = 1022 if layout == "nested" else t.count-1
            t.nodes[i][field] = value
            for export in (False, True):
                data = preview(h, export=export, full=export)
                rejected(data, code)
                assert data["details"]["phase"] == "render_preflight"
                assert data["details"]["track_number"] == track
                assert data["details"]["fx_checked"] == last
                assert h.probe["nodes"] == last+1 and h.probe["chunks"] == 0
                assert "track_number" in data["next_step"]
    h = model("nested")
    t = h.env.reaper.GetTrack(None, 1)
    t.nodes[1022].guid = t.nodes[0].guid.strip("{}")
    rejected(preview(h), "AMBIGUOUS_FX")
    for invalid in (None, "broken", -1, 1.5):
        h = model("nested")
        inner = h.env.reaper.GetTrack(None, 1).nodes[2]
        inner.fx_ident, inner.container_count = "__builtin_container", invalid
        rejected(preview(h), "SNAPSHOT_CHANGED")
    h = model("nested")
    h.env.reaper.GetTrack(None, 1).nodes[2]["container_item.1019"] = None
    rejected(preview(h), "SNAPSHOT_CHANGED")
    assert h.probe["nodes"] == 1022
    h = model("nested")
    h.lua.execute("""
local r=reaper
local get=r.TrackFX_GetFXName
function r.TrackFX_GetFXName(t,i)
  if i==1022 then t.nodes[2].container_count=1019 end
  return get(t,i)
end""")
    rejected(preview(h, export=True), "SNAPSHOT_CHANGED")
    assert h.probe["nodes"] == 1023 and h.probe["chunks"] == 0
    h = model()
    h.lua.execute("""
local r=reaper
local count,reads=r.TrackFX_GetCount,0
function r.TrackFX_GetCount(t)
  if t.IP_TRACKNUMBER~=200 then return count(t) end
  reads=reads+1
  return count(t)-(reads==2 and 1 or 0)
end""")
    rejected(preview(h), "SNAPSHOT_CHANGED")
    assert h.probe["nodes"] == 1022 and h.probe["chunks"] == 0
    print("Last FX in track 200, nested trim and master: unavailable, offline and ambiguous identity OK")


def last_source():
    h = model()
    h.lua.execute("""
local r=reaper
local count,get=r.CountTrackMediaItems,r.GetTrackMediaItem
function r.CountTrackMediaItems(t) return t.IP_TRACKNUMBER==200 and 1 or count(t) end
function r.GetTrackMediaItem(t,j) return t.IP_TRACKNUMBER==200 and t or get(t,j) end
function r.GetMediaSourceSampleRate(it) return it.IP_TRACKNUMBER==200 and 0 or 48000 end
function r.GetSetMediaItemTakeInfo_String() return true,"Tail" end
function r.GetMediaItemInfo_Value() return 1.5 end
""")
    for export in (False, True):
        data = preview(h, export=export, full=export)
        rejected(data, "SOURCE_UNAVAILABLE")
        assert data["track_ref"] == h.ids[200] and data["track_number"] == 200
        assert data["item_name"] == "Tail" and data["start_ms"] == 1500
        assert data["details"]["fx_checked"] == h.probe["nodes"] == 1023
        assert h.probe["media"] == 2 and h.probe["chunks"] == 0
    h.lua.execute("reaper.GetMediaSourceSampleRate=function() return 48000 end")
    assert preview(h)["state"] == "previewed" and h.probe["media"] == 2
    print("Offline media beyond both the window and the old FX limit still blocks the whole snapshot OK")


def interrupts():
    for change, code in [
        ("r.GetProjectStateChangeCount=function() return 2 end", "SNAPSHOT_CHANGED"),
        ("r.EnumProjects=function() return {} end", "SNAPSHOT_CHANGED"),
        ("r.CountTracks=function() return 7 end", "SNAPSHOT_CHANGED"),
        ("r.GetPlayState=function() return 4 end", "RECORDING"),
        ("r.GetGlobalAutomationOverride=function() return 3 end", "AUTOMATION_WRITE"),
        ("r.time_precise=function() return .300 end", "RENDER_SCAN_TIMEOUT"),
        ("r.time_precise=function() return .299 end", None),
    ]:
        h = model("nested")
        h.lua.execute("""
local r=reaper
local original,n=r.TrackFX_GetFXName,0
function r.TrackFX_GetFXName(...)
  n=n+1
  if n==513 then """ + change + """ end
  return original(...)
end""")
        data = preview(h)
        if code:
            rejected(data, code)
            assert h.probe["nodes"] == data["details"]["fx_checked"] == 576
            assert h.probe["chunks"] == 0
            if code == "RENDER_SCAN_TIMEOUT":
                assert data["details"]["limit"] == data["details"]["observed"] == 300
                assert data["details"]["resource"] == "scan_ms"
        else:
            assert data["state"] == "previewed" and h.probe["nodes"] == 1023
    for export in (False, True):
        h = model()
        h.lua.execute("""
local r=reaper
local original=r.GetTrackStateChunk
function r.GetTrackStateChunk(t,...)
  if t.IP_TRACKNUMBER==200 then r.GetProjectStateChangeCount=function() return 2 end end
  return original(t,...)
end""")
        rejected(preview(h, export=export), "SNAPSHOT_CHANGED")
        assert h.probe["nodes"] == 1023 and h.probe["chunks"] == 201
    print("Project switch, revision, membership, transport, automation, scan time and final chunk OK")


def identity():
    for export in (False, True):
        h = model()
        assert preview(h, export=export)["state"] == "previewed"
        proof, _, _ = h.env.reply.split("\n", 2)
        spec = h.env.request.split(" ", 3)[3]

        def verify(phase):
            h.env.request = f"{h.project[2:]} 0 {phase} {proof} {spec}"
            h.env.reply = h.env.metrics = None
            h.run()
            raw = h.env.reply
            if "\n" in raw:
                again, raw, _ = raw.split("\n", 2)
                assert proof == again
            return json.loads(raw)

        assert verify("verify")["state"] == "previewed"
        phase = "commit" if export else "begin"
        assert verify(phase)["state"] == ("file_ready" if export else "authorized")
        t = h.env.reaper.GetTrack(None, 199)
        # No revision bump. Rebuild from live state even after a successful verify.
        chunk = t.chunk
        t.chunk += "AUX\n"
        for step in ("verify", phase):
            data = verify(step)
            assert data["error"] == "SOURCE_CHANGED" and data["writes_performed"] == 0
        t.chunk = chunk
        t.nodes[t.count-1].offline = True
        rejected(verify(phase), "FX_OFFLINE")
    print("Recheck before authorization and export with unchanged project counter OK")


def limits():
    # No new project-wide 1023/1024 cliff. With many small, valid
    # identifiers the actual proof eventually fills the frame instead.
    h = model(n=2048)
    assert preview(h)["state"] == "previewed" and h.probe["nodes"] == 2048
    assert h.probe["indexed"] == 0 and h.probe["chunks"] == 201
    h = model(n=6000)
    data = preview(h)
    rejected(data, fx.BIG)
    assert data["details"]["resource"] == "evidence_bytes"
    assert 2048 < h.probe["nodes"] < 6000 and h.probe["chunks"] == 0
    print("Small synthetic identifiers: 2048 complete, 6000 hit evidence budget at node", h.probe["nodes"])

    h = model("single")
    # Requesting only an audition does not grant a larger editable tree.
    param = model("single", 1)
    args = dict(project_ref=param.project, fx_ref=param.fx, limit=1)
    knob = fx.invoke(param, "marine_fx_list", args)["tracks"][0]["fx"][0]["parameters"][0]
    edit = dict(op="fx.set_param", fx_ref=h.fx, param_ref=knob["param_ref"], range_normalized=[.2, .8])
    assert preview(h)["state"] == "previewed" and h.probe["indexed"] == 0
    data = preview(h, ops=[edit])
    rejected(data, fx.BIG)
    assert h.probe["indexed"] == h.probe["nodes"] == data["details"]["limit"] == 512
    assert data["details"]["resource"] == "routes_or_fx"
    # Checkpoints also run while constructing an explicit target's tree.
    h.lua.execute("""
local r=reaper
local get=r.TrackFX_GetFXName
function r.TrackFX_GetFXName(t,i)
  if i==64 then r.time_precise=function() return .31 end end
  return get(t,i)
end""")
    stopped = preview(h, ops=[edit])
    rejected(stopped, "RENDER_SCAN_TIMEOUT")
    assert h.probe["nodes"] == h.probe["indexed"] == stopped["details"]["fx_checked"] == 128

    # Both chains fit separately. Together they must spend one shared
    # lookup allowance regardless of operation order or audition position.
    for n in (512, 513):
        h = model("remote", n)
        remote = h.env.reaper.GetTrack(None, 7)
        edits = []
        for key in (h.fx, h.ids[8]+"_fx_"+remote.nodes[0].guid.strip("{}")):
            info = fx.invoke(h, "marine_fx_list", dict(project_ref=h.project, fx_ref=key, limit=1))
            ref = info["tracks"][0]["fx"][0]["parameters"][0]["param_ref"]
            edits.append(dict(op="fx.set_param", fx_ref=key, param_ref=ref, range_normalized=[.2, .8]))
        assert preview(h, ops=edits[1:])["state"] == "previewed"
        assert h.probe["indexed"] == n-1 and h.probe["nodes"] == n
        for pair in (edits, list(reversed(edits))):
            data = preview(h, ops=pair)
            if n == 512:
                assert data["state"] == "previewed" and h.probe["chunks"] == 9
            else:
                rejected(data, fx.BIG)
                assert data["details"]["resource"] == "routes_or_fx" and h.probe["chunks"] == 0
            assert h.probe["indexed"] == h.probe["nodes"] == 512

    h = model()
    t = h.env.reaper.GetTrack(None, 199)
    node = t.nodes[t.count-1]
    node.fx_ident = "x"*210000
    data = preview(h)
    rejected(data, fx.BIG)
    assert data["details"]["resource"] == "evidence_bytes"
    assert data["details"]["observed"] > fx.MAX_REPLY == data["details"]["limit"]
    assert h.probe["nodes"] == 1023 and h.probe["chunks"] == 0
    # Hold the proof just under the host cap. The JSON + review cross it.
    node.fx_ident = node.fx_ident[:-(data["details"]["observed"]-fx.MAX_REPLY)//2-100]
    data = preview(h)
    rejected(data, fx.BIG)
    assert data["details"]["resource"] == "reply_bytes"
    assert h.probe["chunks"] == 201 and h.probe["reply_bytes"] < 512
    assert data["details"]["observed"] > fx.MAX_REPLY == data["details"]["limit"]
    # The ident contributes two hex digits per byte. Reach the last
    # representable complete frame, then cross it by one byte of input.
    for export in (False, True):
        node.fx_ident = "x"*204800
        data = preview(h, export=export)
        if data.get("error"):
            assert data["details"]["resource"] == "reply_bytes"
            size = data["details"]["observed"]
        else:
            size = h.probe["reply_bytes"]
        node.fx_ident = "x"*(204800+(fx.MAX_REPLY-size)//2)
        assert preview(h, export=export)["state"] == "previewed"
        assert fx.MAX_REPLY-1 <= h.probe["reply_bytes"] <= fx.MAX_REPLY
        node.fx_ident += "x"
        data = preview(h, export=export)
        rejected(data, fx.BIG)
        assert data["details"]["resource"] == "reply_bytes" and h.probe["reply_bytes"] < 512
    print("Retained-tree budget, proof growth and combined reply bytes independently bounded OK")


def first_copy():
    # Run the unmodified worker until its render command. The fake host has
    # no audio device or real file API. A rejected job must stop before 42230.
    from build_lab import assembled_actions
    worker = assembled_actions()["Render.lua"]
    setup = r"""
local r,path=reaper,"X:/MarineMCP/Render-0123/"
local project=r.EnumProjects(-1,"")
local get=r.TrackFX_GetFXName
local fields={}
function r.GetResourcePath() return path:sub(1,-2) end
function r.EnumProjects() return project,path.."snapshot.rpp" end
function r.time_precise() return 1 end
function r.defer(fn) poll=fn end
function r.GetSetProjectInfo(_,k,v,set) if set then fields[k]=v end;return fields[k] end
function r.GetSetProjectInfo_String(_,k)
  return true,k=="RENDER_TARGETS" and path.."round0_0.wav" or ""
end
function r.Main_OnCommand(id)
  assert(id==42230)
  commands=commands+1
  error("RENDER_REACHED",0)
end
function r.TrackFX_GetFXName(t,i,...)
  visited=visited+1
  if visited==total and inject then inject() end
  return get(t,i,...)
end
io={open=function(file,mode)
  if mode=="rb" then
    assert(file==path.."0.request")
    return {read=function() return request end,close=function() end}
  end
  assert(file==path.."0.tmp" and mode=="wb")
  return {write=function(_,s) outcome=s;return true end,close=function() end}
end}
os={remove=function() return true end,rename=function() return true end}
"""

    for export in (False, True):
        for n in (4, 600, 1023):
            h = model("nested", n)
            h.lua.execute("""
local r=reaper
function r.TrackFX_GetEnabled(t,i) return not t.nodes[i].bypass end
voice=r.GetTrack(nil,1)
voice.nodes[2].bypass=true
""")
            assert preview(h, export=export)["state"] == "previewed"
            proof = h.env.reply.partition("\n")[0]
            spec = h.env.request.split(" ", 3)[3]
            phase = "commit" if export else "begin"
            h.env.request = f"{h.project[2:]} 0 {phase} {proof} {spec}"
            h.env.total = n
            h.lua.execute(setup)
            run = h.lua.compile(worker)

            def check_copy(code):
                h.lua.execute("visited,commands,outcome=0,0,nil")
                run()
                h.env.poll()
                assert h.env.outcome == code, (phase, n, code, h.env.outcome)
                assert h.env.commands == int(code == "RENDER_REACHED")
                assert h.env.visited == n

            outer, inner = h.env.voice.nodes[1], h.env.voice.nodes[2]
            check_copy("RENDER_REACHED")
            for obj, field, value in ((h.env.voice, "I_FXEN", 0), (h.env.voice, "B_PHASE", 1),
                                      (h.env.voice, "B_MAINSEND", 0), (inner, "rightOut", 0),
                                      (outer, "bankLow", 1), (inner, "outHigh", -2147483648),
                                      (inner, "inHigh", 1), (inner, "bankHigh", 0x80000000),
                                      (outer, "inputs", 3), (inner, "outputs", 1),
                                      (h.env.voice.nodes[n-1], "rightIn", 1),
                                      (outer, "parallel", 1), (h.env.voice.nodes[n-1], "parallel", 2)):
                saved = obj[field]
                obj[field] = value
                check_copy("PLAN_CHANGED")
                obj[field] = saved
                check_copy("RENDER_REACHED")
            inner.bypass = False
            check_copy("PLAN_CHANGED")
            inner.bypass = True
            # Move just the last child from B to its parent A. Preorder,
            # indices, GUIDs, enabled flags, chunks and revision all match.
            outer.container_count, outer["container_item.1"] = 2, n-1
            inner.container_count = n-4
            check_copy("PLAN_CHANGED")
            outer.container_count, outer["container_item.1"] = 1, None
            inner.container_count = n-3
            check_copy("RENDER_REACHED")
            for field, value, code in (("offline", "true", "FX_OFFLINE"),
                                       ("bypass", "true", "SNAPSHOT_CHANGED"),
                                       ("fx_ident", "''", "FX_UNAVAILABLE")):
                h.lua.execute(f"function inject() voice.nodes[0].{field}={value} end")
                check_copy(code)
                h.lua.execute("inject=nil")
                h.env.voice.nodes[0][field] = "A3" if field == "fx_ident" else None
                check_copy("RENDER_REACHED")
            for path, changed, saved in (("I_FXEN", 0, 1), ("B_PHASE", 1, 0),
                                         ("B_MAINSEND", 0, 1), ("nodes[0].rightIn", 1, 2),
                                         ("nodes[0].rightOut", 0, 2), ("nodes[0].bankHigh", 1, 0),
                                         ("nodes[0].parallel", 1, 0)):
                h.lua.execute(f"function inject() voice.{path}={changed} end")
                check_copy("SNAPSHOT_CHANGED")
                h.lua.execute(f"inject=nil; voice.{path}={saved}")
                check_copy("RENDER_REACHED")
    print("First worker evaluation binds container placement and rechecks earlier FX without a revision bump OK")


def processing():
    for export in (False, True):
        h = model("master", 600)
        t = h.env.reaper.GetMasterTrack(None)
        t.I_FXEN, t.B_PHASE, t.B_MAINSEND = 0, 1, 0
        t.nodes[1].parallel = 1
        t.nodes[1].rightIn, t.nodes[1].rightOut = 1, 0
        t.nodes[2].inputs, t.nodes[2].outputs = 0, 8
        assert preview(h, export=export)["state"] == "previewed"
        proof = h.env.reply.partition("\n")[0]
        spec = h.env.request.split(" ", 3)[3]
        phase = "commit" if export else "begin"
        for obj, field, changed in ((t, "I_FXEN", 1), (t, "B_PHASE", 0), (t.nodes[1], "parallel", 2),
                                    (t, "B_MAINSEND", 1), (t.nodes[1], "rightIn", 2),
                                    (t.nodes[1], "rightOut", 2), (t.nodes[2], "inputs", 2)):
            saved = obj[field]
            for value in (changed, saved):
                obj[field] = value
                h.env.request = f"{h.project[2:]} 0 {phase} {proof} {spec}"
                h.env.reply = h.env.metrics = None
                h.run()
                data = json.loads(h.env.reply)
                if value == changed:
                    # The raw begin/commit receipt retains the reviewed window.
                    assert data["error"] == "PLAN_CHANGED" and data["state"] == "rejected"
                    assert data["writes_performed"] == 0 and data["changes"] == []
                    assert "plan_id" not in data and "confirmation_text" not in data
                else:
                    assert data["state"] == ("file_ready" if export else "authorized")
        for key, invalid in (("inputs", -1), ("outputs", 1.5), ("missing", True)):
            t.nodes[1][key] = invalid
            rejected(preview(h, export=export), "FX_UNAVAILABLE")
            t.nodes[1][key] = None
        for invalid in (None, "", "unknown", -1, 1.5):
            t.nodes[1].parallel = invalid
            rejected(preview(h, export=export), "FX_UNAVAILABLE")
    print("Master chain, phase, main send, parallel modes, pin maps and missing routing reads OK")


def late_recheck():
    # A later track can change a previously read one even when its index
    # was retained for an explicit control. Include the final pass in the clock.
    for kind in ("offline", "deadline", "chain", "parallel"):
        h = model()
        h.lua.execute("""
local r=reaper
local name,off=r.TrackFX_GetFXName,r.TrackFX_GetOffline
local first=r.GetTrack(nil,1)
counter=0
function r.TrackFX_GetFXName(...)
  counter=counter+1
  if counter==1023 and fault=="offline" then first.nodes[0].offline=true end
  if counter==1023 and fault=="chain" then first.I_FXEN=0 end
  if counter==1023 and fault=="parallel" then first.nodes[0].parallel=1 end
  return name(...)
end
function r.TrackFX_GetOffline(t,i)
  if counter==1023 and t==first and i==0 and fault=="deadline" then
    r.time_precise=function() return .300 end
  end
  return off(t,i)
end""")
        args = dict(project_ref=h.project, fx_ref=h.fx, limit=1)
        row = fx.invoke(h, "marine_fx_list", args)["tracks"][0]["fx"][0]
        edit = dict(op="fx.set_param", fx_ref=h.fx, param_ref=row["parameters"][0]["param_ref"],
                    range_normalized=[.2, .8])
        h.env.counter, h.env.fault = 0, kind
        data = preview(h, ops=[edit])
        rejected(data, {"offline": "FX_OFFLINE", "deadline": "RENDER_SCAN_TIMEOUT"}.get(kind, "SNAPSHOT_CHANGED"))
        assert h.probe["nodes"] == 1023 and h.probe["chunks"] == 0
        assert data["details"]["track_number"] == 2
        assert 0 < data["details"]["fx_rechecked"] < 1023
    print("Cross-track drift on an indexed control and deadline during the last pass OK")


if __name__ == "__main__":
    assert __debug__
    fx.emit = lambda **_: None
    discovery()
    late_faults()
    last_source()
    interrupts()
    identity()
    limits()
    first_copy()
    processing()
    late_recheck()
