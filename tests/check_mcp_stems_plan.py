"""Offline grouped project.render checks at the shared Action boundary. No host or file I/O."""
import json

import check_mcp_fx_budget as fx


def model(layout="wide", n=513, sends=2, fault=""):
    h = fx.Model()
    h.stage(fx.Scene(layout, n, sends=sends, fault=fault))
    # The disposable copy evaluates the same planner with renderCopy set.
    # Exercise this boundary independently of the worker's rendering and I/O.
    assert fx.PROBE.count("local renderCopy=false") == 1
    h.copy = h.lua.compile(fx.PROBE.replace("local renderCopy=false", "local renderCopy={controls={}}"))
    h.lua.execute("""
local r=reaper
local project,path=r.EnumProjects()
saved,offset,length,source,probes=path,0,1.25,"D:/model/fixture.wav",0
local voice=r.GetTrack(nil,1)
voice.name="同名"
r.GetTrack(nil,2).name=voice.name
voice.D_VOL=.25
function r.EnumProjects() return project,saved end
function r.GetProjectTimeOffset() return offset end
function r.GetProjectLength() return length end
function r.GetMediaSourceFileName() return source end
function r.GetMediaItemInfo_Value(_,k) return k=="D_LENGTH" and length or 0 end
function r.GetMediaItemTakeInfo_Value(_,k) return k=="D_VOL" and 1 or 0 end
function r.GetSetMediaItemTakeInfo_String() return true,"Fixture" end
function r.file_exists(path)
  probes=probes+1
  return path:lower()==occupied
end
""")
    return h


def request(h, spec, phase="prepare", proof="", copy=False, error=None):
    h.env.request = f"{h.project[2:]} 0 {phase} {proof} {spec}"
    h.env.reply = h.env.metrics = None
    h.env.probes = 0
    (h.copy if copy else h.run)()
    raw = h.env.reply
    h.probe = json.loads(h.env.metrics)
    assert len(raw.encode()) == h.probe["reply_bytes"] <= fx.MAX_REPLY
    assert h.env.source not in raw and h.env.source.encode().hex() not in raw
    evidence = ""
    if raw.startswith("@stems "):
        head, raw = raw.split("\n", 1)
        w = json.loads(raw)["window"]
        assert head.split() == ["@stems", str(w["start_ms"]*48), str(w["duration_ms"]*48),
                                *(str(t.get("track_number", 0)) for t in w["targets"])]
    elif "\n" in raw:
        evidence, raw, review = raw.split("\n", 2)
        assert review == json.loads(raw)["confirmation_text"]
    data = json.loads(raw)
    assert data["writes_performed"] == 0 and data.get("error") == error, (phase, error, data.get("error"))
    if error:
        assert data["state"] == "rejected" and not evidence and not data.get("changes")
    elif phase == "commit":
        assert data["state"] == "file_ready" and not evidence
    else:
        assert data["state"] == "previewed" and bool(evidence) == (phase != "batch")
    return data, evidence


def group(h, tracks=(3, 2), *, position="post_fader", start=125, duration=97):
    rows = [f"Out{n},{position},{h.ids[n]}" if n else "All,master,-" for n in tracks]
    return f"y,stems,{start},{duration}," + ",".join(rows)


def plans():
    h = model()
    old = f"y,render,Old,post_fx,{h.ids[2]},125,97"
    legacy, old_proof = request(h, old)
    assert legacy["window"] == legacy["changes"][0] == dict(
        op="project.render", file="Media/Old.wav", position="post_fx", track_number=2, name="同名",
        track_ref=h.ids[2], start_ms=125, duration_ms=97, end_ms=222, sample_rate_hz=48000,
        channels=2, recipient="local")
    for n in (1, 2, 8):
        for mode, master in (("post_fx", False), ("post_fader", False), ("post_fader", True)):
            tracks = list(range(n + 1, 1, -1))
            if master:
                tracks.insert(1, 0)
            spec = group(h, tracks, position=mode)
            data, proof = request(h, spec)
            assert proof and h.env.probes == len(tracks)
            assert h.probe["nodes"] == 513 and h.probe["indexed"] == 0
            assert h.probe["chunks"] == 201 and h.probe["media"] == 1 and h.probe["identity_reads"] == 2
            assert h.probe["io_sizes"] == 2*513 and h.probe["pins"] == 16*513
            rows = [dict(position=mode, file=f"Media/Out{i}.wav", track_ref=h.ids[i], track_number=i,
                         name="同名" if i in (2, 3) else f"T{i}") if i else dict(position="master", file="Media/All.wav")
                    for i in tracks]
            assert data["window"] == dict(targets=rows, start_ms=125, duration_ms=97, end_ms=222,
                                          sample_rate_hz=48000, channels=2, recipient="local", pre_roll_ms=0, tail_ms=0)
            assert data["changes"] == [dict(op="project.render", **data["window"])]
            targets = [dict(stem=f"Out{i}", position=mode, track_ref=h.ids[i]) if i else
                       dict(stem="All", position="master") for i in tracks]
            args = dict(project_ref=h.project, operations=[dict(op="project.render", targets=targets,
                                                               start_ms=125, duration_ms=97)])
            name = "marine_changes_preview"
            fx.SCHEMAS[name].validate(args)
            for full in (False, True):
                preview = fx.invoke(h, name, dict(args, full=full))
                assert preview["window"] == data["window"] and preview["changes"] == data["changes"]
                assert h.env.request.split(" ", 3)[3] == spec
            lines = data["confirmation_text"].splitlines()
            assert "同一遍" in lines[0] and "125" in lines[0] and "222" in lines[0]
            assert len(lines) == len(rows) + 2
            for line, row in zip(lines[1:], rows):
                assert line.endswith("→ " + row["file"])
                if "track_ref" in row:
                    assert line.startswith(f"#{row['track_number']} ") and row["name"] in line
                    assert ("推子前" if mode == "post_fx" else "推子后") in line
                else:
                    assert "完整主控" in line and "未选中" in line
            print(f"{mode} 轨={n} 主控={int(master)} FX=513 索引=0 状态块=201 回复字节={h.probe['reply_bytes']}")
            assert request(h, spec, "batch")[0]["changes"] == data["changes"]
            assert request(h, spec, "verify", proof)[1] == proof
            for copy in (False, True):
                ready, _ = request(h, spec, "commit", proof, copy)
                assert ready["window"] == data["window"] and h.env.probes == 0
                assert h.probe["nodes"] == 513 and h.probe["chunks"] == (0 if copy else 201)
    assert request(h, old) == (legacy, old_proof)
    print("旧单件前后回执、同名反序、只读预览、审核、原件与副本一致")


def invalid():
    h = model()
    a, b = h.ids[2], h.ids[3]
    for spec, error in (
        (group(h, (2, 0), position="post_fx"), "POST_FX_WITH_MASTER"),
        (group(h, (0, 2, 3), position="post_fx"), "POST_FX_WITH_MASTER"),
        (group(h, (0,)), "BAD_RENDER_TARGET"),
        (group(h, range(1, 10)), "BAD_RENDER_TARGET"),
        (group(h, (2, 2)), "DUPLICATE_RENDER_TARGET"),
        (group(h, (0, 2, 0)), "DUPLICATE_RENDER_TARGET"),
        (group(h).replace("Out2", "out3"), "DUPLICATE_OUTPUT"),
        (group(h).replace("Out2", "com1"), "INVALID_OUTPUT_NAME"),
        (group(h).replace("Out2", "../Bad"), "INVALID_OUTPUT_NAME"),
        (group(h).replace("Out2", "a"*65), "INVALID_OUTPUT_NAME"),
        (group(h).replace(a, "stale"), "STALE_TARGET"),
        (group(h).replace(b, "-"), "BAD_RENDER_TARGET"),
        (group(h).replace("post_fader", "post_fx", 1), "MIXED_RENDER_POSITIONS"),
        (group(h).replace("post_fader", "pre_fx"), "BAD_RENDER_TARGET"),
        (group(h) + ",x,master," + a, "BAD_RENDER_TARGET"),
        (group(h) + ",", "BAD_RENDER_TARGET"),
        (group(h) + " " + group(h), "STANDALONE_OUTPUT_REQUIRED"),
        ("q,1,60,0,0,0 " + group(h), "STANDALONE_OUTPUT_REQUIRED"),
        (group(h, duration=19), "BAD_WINDOW"),
        (group(h, start=86399981, duration=20), "BAD_WINDOW"),
        (group(h, range(9), duration=200001), "BAD_WINDOW"),
    ):
        request(h, spec, error=error)
        assert h.probe["nodes"] == h.probe["chunks"] == 0
        print("登记前拒绝", error)
    request(h, group(h, range(9), duration=200000))
    assert request(h, group(h, duration=0))[0]["window"]["end_ms"] == 1250
    h.env.length = 2000
    request(h, group(h, duration=0), error="BAD_WINDOW")
    h.env.saved = ""
    request(h, group(h), error="SAVE_PROJECT_FIRST")
    print("总时长边界、默认工程尾、未保存工程符合预期")


def identity():
    h = model("nested")
    spec = group(h, (3, 0, 2))
    _, proof = request(h, spec)
    for change in (group(h, (2, 0, 3)), spec.replace("Out2", "Other"), group(h, (3, 0, 2), duration=98)):
        request(h, change, "commit", proof, error="PLAN_CHANGED")
    h.env.occupied = "d:/model/media/out2.wav"
    for phase in ("batch", "prepare", "verify"):
        request(h, spec, phase, proof if phase == "verify" else "", error="OUTPUT_EXISTS")
    request(h, spec, "commit", proof)  # The host checks the unpublished suffix separately.
    assert h.env.probes == 0
    h.env.occupied = None
    h.env.saved = "D:/model/other.rpp"
    request(h, spec, "commit", proof, error="SOURCE_CHANGED")
    h.env.saved = "D:/model/lab.rpp"
    r = h.env.reaper
    voice, other, master = r.GetTrack(None, 1), r.GetTrack(None, 7), r.GetMasterTrack(None)
    other.chunk += "\nSEL 1\n"
    request(h, spec, "commit", proof)
    other.chunk += "\nMUTE 1"
    request(h, spec, "commit", proof, error="SOURCE_CHANGED")
    other.chunk = other.chunk.removesuffix("\nMUTE 1")
    cases = [
        (h.env, "source", "D:/model/replaced.wav"), (h.env, "length", 1.5), (h.env, "offset", .25),
        (master, "D_VOL", .4), (other, "B_MAINSEND", 0), (other, "C_MAINSEND_OFFS", 2),
        (other, "B_MUTE", 1), (other, "parent", voice), (voice, "D_VOL", .5),
        (voice.sends[2], "D_VOL", .25), (voice.sends[2], "B_PHASE", 1), (voice.sends[1], "I_DSTCHAN", 2),
        (voice.nodes[512], "bankHigh", 1), (voice.nodes[1], "rightIn", 1), (voice.nodes[2], "parallel", 1),
    ]
    for obj, key, value in cases:
        old = obj[key]
        obj[key] = value
        for copy in (False, True):
            request(h, spec, "commit", proof, copy, "PLAN_CHANGED")
        obj[key] = old
        request(h, spec, "commit", proof, True)
        print("原件及副本漂移拒绝，复原可用", key)
    outer, inner = voice.nodes[1], voice.nodes[2]
    outer.container_count, outer["container_item.1"], inner.container_count = 2, 512, 509
    request(h, spec, "commit", proof, True, "PLAN_CHANGED")
    print("同序不同父槽、路径、仅选区变化、末件抢名与重复原件核验符合预期")


def limits():
    h = model()
    spec = group(h, range(9))
    last = h.env.reaper.GetTrack(None, 199)
    fx_tail = last.nodes[last.count - 1]
    fx_tail.offline = True
    data, _ = request(h, spec, error="FX_OFFLINE")
    assert data["details"]["track_number"] == 200 and h.probe["nodes"] == 513
    fx_tail.offline = False
    h.lua.execute("""
local r=reaper
local count,get=r.CountTrackMediaItems,r.GetTrackMediaItem
function r.CountTrackMediaItems(t) return t.IP_TRACKNUMBER==200 and 1 or count(t) end
function r.GetTrackMediaItem(t,j) return t.IP_TRACKNUMBER==200 and t or get(t,j) end
function r.GetMediaSourceSampleRate(it) return it.IP_TRACKNUMBER==200 and 0 or 48000 end
""")
    data, _ = request(h, spec, error="SOURCE_UNAVAILABLE")
    assert data["track_number"] == 200 and h.probe["nodes"] == 513 and h.probe["chunks"] == 0
    print("非目标末轨离线 FX 与失效源均在第 513 节点后拒绝")
    h = model(sends=512)
    request(h, spec)
    assert h.probe["identity_reads"] == 512
    for scene, resource in ((dict(sends=513), "routes_or_fx"), (dict(n=6000), "evidence_bytes"),
                            (dict(fault="8MiB+1"), "snapshot_bytes")):
        data, _ = request(model(**scene), spec, error="RESULT_TOO_LARGE" if not scene.get("fault") else "SNAPSHOT_TOO_LARGE")
        assert data["details"]["resource"] == resource
        print("拒绝", data["error"], resource)
    h = model()
    last = h.env.reaper.GetTrack(None, 199)
    node = last.nodes[last.count - 1]
    request(h, spec)
    node.fx_ident = "x"*(2 + (fx.MAX_REPLY - h.probe["reply_bytes"])//2)
    data, _ = request(h, spec, error=fx.BIG)
    assert data["details"]["resource"] == "reply_bytes" and h.probe["chunks"] == 201
    h = model()
    h.lua.execute("""
local r=reaper
local name,n=r.TrackFX_GetFXName,0
function r.TrackFX_GetFXName(...)
  n=n+1
  if n==513 then r.time_precise=function() return .300 end end
  return name(...)
end
""")
    data, _ = request(h, spec, error="RENDER_SCAN_TIMEOUT")
    assert data["details"]["resource"] == "scan_ms" and h.probe["chunks"] == 0
    print("回复整帧上限与模拟 300 ms 截止均生效")


def late_mix():
    for change, code in (("other.D_VOL=.25", "PLAN_CHANGED"), ("voice.sends[2].D_VOL=.5", "PLAN_CHANGED"),
                         ("voice.B_MAINSEND=0", "SNAPSHOT_CHANGED"), ("voice.nodes[0].rightIn=0", "SNAPSHOT_CHANGED")):
        h = model()
        spec = group(h, (3, 0, 2))
        _, proof = request(h, spec)
        h.lua.execute("""
local r=reaper
local name,n=r.TrackFX_GetFXName,0
local voice,other=r.GetTrack(nil,1),r.GetTrack(nil,7)
function r.TrackFX_GetFXName(...)
  n=n+1
  if n==513 then """ + change + """ end
  return name(...)
end
""")
        request(h, spec, "commit", proof, True, code)
        assert h.probe["nodes"] == 513 and h.probe["chunks"] == 0
        print("第 513 个 FX 改变前轨", change, code)


if __name__ == "__main__":
    assert __debug__
    fx.emit = lambda **_: None
    plans()
    invalid()
    identity()
    limits()
    late_mix()
