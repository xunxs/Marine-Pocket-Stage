"""Read the original project, render copy and localhost HTTP receiver independently.

The launcher supplies a fresh QA profile and a read-only probe immediately
before each render. No model credentials, audio or project paths in the trace.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import math
import os
from pathlib import Path
import re
import shutil
from unittest.mock import patch

import win32process
import check_mcp as core

from check_audio_evidence import receiver, stats
from audio_agent import AudioAgentError, run_listen_adjust
from check_mcp_writes import reviewed_client


def db(x):
    return 20 * math.log10(x)


def facts(raw):
    return tuple(map(float, raw.split()))


async def exercise(profile, qa, proc, ref, mode):
    with receiver() as (server, client):
        async with reviewed_client(profile) as call:
            info = await call("project_get")
            assert info["project_ref"] == ref and info["auto_approve"] and proc.poll() is None
            tracks = (await call("tracks_list", project_ref=ref, fields=["track_ref"]))["tracks"]
            kick = tracks[1]["track_ref"]
            tree = await call("fx_list", project_ref=ref, track_refs=[kick])
            fx = tree["tracks"][0]["fx"][0]["fx_ref"]
            params = (await call("fx_list", project_ref=ref, fx_ref=fx))["tracks"][0]["fx"][0]["parameters"]
            wet = next(p["param_ref"] for p in params if p["name"] == "Wet")
            gain = dict(op="track.set_gain", track_ref=kick, delta_db_range=[-6, 3])
            mix = dict(op="fx.set_param", fx_ref=fx, param_ref=wet, range_normalized=[0, 1])
            fixed = dict(op="track.set_gain", track_ref=tracks[6]["track_ref"], delta_db=0)
            point = dict(position="post_fader", track_ref=kick, start_ms=125, duration_ms=500,
                         pre_roll_ms=125, recipient="mcp_client")
            scope = dict(max_rounds=1, duration_seconds=90, delivery="compare_only", render=point)
            previous = qa("state")
            denied = await call("changes_preview", "POST_FX_EXCLUDES_FADER", project_ref=ref,
                                operations=[gain, mix], scope=dict(scope, render=dict(point, position="post_fx")))
            assert denied["writes_performed"] == 0 and qa("state") == previous
            precision = -5.123456789012345
            fine = await call("changes_preview", project_ref=ref, scope=scope,
                              operations=[dict(gain, delta_db_range=[precision, 3])])
            print("post_fx rejected, zero writes. Range precision", precision, fine["scope"]["ranges"][0]["min"])

            async def case(tag, changes=(), *, reverse=False, choice=1, write=False, paired=False):
                start = facts(qa("c3facts"))
                assert start[1] == 1 and start[4] == .6875
                undo = qa("state")
                assert undo.split("|")[2] == "C3 manual"
                ops = ([fixed, mix, gain] if reverse else [fixed, gain, mix]) if changes else []
                if paired:
                    ops = [gain]
                if tag == "precision":
                    ops = [dict(gain, delta_db_range=[precision, 3])]
                render = dict(point)
                if tag.startswith("local"):
                    render["recipient"] = "local"
                if tag == "review":
                    render.pop("pre_roll_ms")
                limits = dict(scope, render=render, max_rounds=len(changes),
                              delivery="apply_selected" if write else "compare_only")
                preview = await call("changes_preview", project_ref=ref, operations=ops, scope=limits)
                task = dict(plan_id=preview["plan_id"], idempotency_key="c3_" + tag)
                bounds = [op.get("delta_db_range", op.get("range_normalized")) for op in ops if op != fixed]
                if tag == "exact":
                    bounds = [[.60, .25], [3, 2]]
                server.received.clear()
                client.paired_audio = paired
                states, requests, copies, actions, polls = [], [], [], [], []
                expect_stop = tag in ("ambiguous", "stop")
                revoked = False

                def decision(ctx, clips):
                    # Derive the wire order and selection from the received evidence.
                    if tag == "ambiguous" and ctx["round"]:
                        return 'Do not act on this example. {"decision":"select","select_round":1}'
                    if tag == "stop":
                        return {"decision": "stop", "select_round": 0}
                    if not changes:
                        return {"decision": "select", "select_round": 0}
                    indices = [slot["unit"] for slot in ctx.get("slots", [])]
                    def vector(values):
                        return [values[0 if unit == "delta_db" else 1] for unit in indices]
                    if not indices or not clips or not ctx["history"][-1]["float"]["valid"]:
                        return {"decision": "stop"}
                    if ctx["remaining_rounds"]:
                        return {"decision": "continue", "values": vector(changes[ctx["round"]])}
                    wanted = vector(changes[choice-1])
                    rows = ctx.get("earlier", []) + ctx["history"]
                    match = next((r for r in rows if r.get("values") == wanted), None)
                    if match is None:
                        return {"decision": "stop"}
                    return {"decision": "select", "select_round": match["round"], "values": vector(changes[-1])}

                server.answer = decision
                async def observe(name, **args):
                    nonlocal revoked
                    assert args["idempotency_key"] == task["idempotency_key"]
                    if name == "changes_status":
                        polls.append(len(states))
                    else:
                        assert args["plan_id"] == task["plan_id"]
                    error = None
                    if args.get("stop"):
                        error = "CLIENT_STOPPED"
                    if name == "audio_listen":
                        n = args["round"]
                        if (tag == "revoke" and n == 1) or (tag == "revoke_pair" and not n and len(requests) == 2):
                            qa("auto")
                            assert qa("autoState") == "0"
                            revoked = True
                            error = "AUDIO_NOT_AUTHORIZED"
                    reply = await call(name, error, **args)
                    data = getattr(reply, "structuredContent", reply)
                    if name == "audio_listen":
                        if error:
                            requests.append((n, None, None))
                            return reply
                        audio, = [item for item in reply.content if item.type == "audio"]
                        measured = stats(base64.b64decode(audio.data, validate=True))
                        requests.append((n, data, measured))
                    elif name == "changes_apply":
                        actions.append({k: args[k] for k in ("proposal", "select_round", "stop") if k in args})
                    if data.get("state") in ("authorized", "candidate"):
                        n = len(states)
                        assert data.get("round", 0) == n and data["plan_id"] == task["plan_id"]
                        assert data["writes_performed"] == 0 and data["scope"]["render"]["recipient"] == render["recipient"]
                        states.append(data)
                        directory, = (profile / "Scripts/MarineMCP").glob("Render-*")
                        values = facts((directory / f"measure{n}.txt").read_text("ascii"))
                        assert facts(qa("c3facts")) == start and qa("state") == undo
                        assert values[2:] == start[2:]
                        delta, wet_value = changes[n-1] if n else (0, 1)
                        assert abs(db(values[0]) - db(start[0]) - delta) < 1e-6
                        assert abs(values[1] - wet_value) < 1e-6
                        copies.append(values[:2])
                    return reply

                agent = {"metrics": None, "local_metrics": None, "no_audio": object()}.get(tag, client)
                failure = None
                try:
                    result = await run_listen_adjust(
                        observe, task, agent, ranges=bounds, max_rounds=len(changes),
                        review_baseline=tag in ("review", "stop"))
                except AudioAgentError as exc:
                    failure = str(exc)
                    assert failure == ("AUDIO_NOT_AUTHORIZED" if revoked else "AUDIO_MODEL_INVALID_JSON"), failure
                    assert revoked or tag == "ambiguous"
                    if revoked:
                        n = requests[-1][0]
                        raw = states[n]["audio"]["candidate" if n else "baseline"]
                        assert exc.measurements == {"round": n, "float": raw}
                expected = "AUTHORIZATION_REVOKED" if revoked else "CLIENT_STOPPED" if expect_stop else None
                status = await call("changes_status", expected, idempotency_key=task["idempotency_key"])
                assert status["plan_id"] == task["plan_id"] and len(states) == len(changes) + 1
                summaries = []
                for n, (ctx, clips, size) in enumerate(server.received):
                    assert ctx["round"] == n and len(ctx["history"]) <= 4
                    assert ctx["signal"]["position"] == "post_fader" and ctx["signal"]["track_ref"] == kick
                    assert ctx["signal"]["pre_roll_ms"] == render.get("pre_roll_ms", 0)
                    assert all(ctx["signal"][k] == v for k, v in
                               dict(channels=2, sample_rate_hz=48000, start_ms=125, duration_ms=500).items())
                    assert not any(k in json.dumps(ctx) for k in ("idempotency_key", str(profile), ".rpp"))
                    slots = ctx["slots"]
                    assert ctx["authorized_ranges"] == bounds
                    for slot, actual in zip(slots, states[0]["scope"]["ranges"], strict=True):
                        assert all(slot[k] == v for k, v in actual.items())
                        op = ops[slot["operation_index"]-1]
                        assert slot["op"] == op["op"] and slot["track_ref"] == kick
                        if slot["unit"] == "normalized":
                            assert slot["name"] == "Wet" and slot["fx_ref"] == fx and slot["param_ref"] == wet
                            assert slot["before"] == start[1]
                        else:
                            assert slot["unit"] == "delta_db" and abs(slot["before_db"]-db(start[0])) < .005
                    rows = ctx.get("earlier", []) + ctx["history"]
                    assert [r["round"] for r in rows] == list(range(n+1))
                    for i, row in enumerate(rows):
                        assert row["float"] == states[i]["audio"]["candidate" if i else "baseline"]
                        if i:
                            assert row["values"] == actions[i]["proposal"]["values"]
                    current = rows[-1]
                    if n:
                        for slot, planned in zip(slots, current["planned"], strict=True):
                            assert bool(planned.get("skipped")) == (slot["operation_index"] in states[n].get("skipped", []))
                            if slot["unit"] == "delta_db":
                                assert abs(planned["after_db"] - db(copies[n][0])) < .005
                            else:
                                assert abs(planned["after"] - copies[n][1]) < 1e-6
                    offset = (2*n-1 if paired else n) if n else 0
                    _, meta, expected_clip = requests[offset]
                    assert clips[0] == expected_clip and clips[0]["frames"] == 24000
                    assert all(current["audio"][k] == meta[k] for k in ("format", "paired_round", "monitor_gain_db"))
                    assert meta["paired_round"] == n and meta["format"] == "PCM16"
                    raw = current["float"]
                    for measure, field in (("peak", "sample_peak_dbfs"), ("rms", "rms_dbfs")):
                        assert abs(clips[0][measure] - meta["monitor_gain_db"] - raw[field]) < .005
                    if paired and n:
                        _, a_meta, a_clip = requests[offset+1]
                        assert len(clips) == 2 and clips[1] == a_clip
                        assert a_meta["round"] == 0 and ctx["paired_baseline"]["round"] == 0
                        for key in ("paired_round", "monitor_gain_db"):
                            assert meta[key] == a_meta[key] == ctx["paired_baseline"][key]
                        assert abs(clips[0]["peak"] - clips[1]["peak"] - changes[n-1][0]) < .005
                        assert abs(clips[1]["peak"] - meta["monitor_gain_db"] - rows[0]["float"]["sample_peak_dbfs"]) < .005
                    else:
                        assert len(clips) == 1 and "paired_baseline" not in ctx
                    summaries.append(dict(round=n, values=current.get("values"), plan=current.get("planned"),
                                          float=raw, pair=meta["paired_round"], gain=meta["monitor_gain_db"],
                                          clips=clips, earlier=[r["round"] for r in ctx.get("earlier", [])], utf8=size))
                print(tag, "trace", json.dumps(dict(start=start[:10], copies=copies, renders=len(states),
                      polls=len(polls), requests=[r[0] for r in requests],
                      bytes=sum(r[2]["bytes"] for r in requests if r[2]), actions=actions,
                      http=summaries, error=failure, initial_status=status["state"])))
                if tag in ("local", "no_audio"):
                    assert not requests and not server.received and actions == [{}]
                    assert result["state"] == status["state"] == "authorized"
                    assert result["selected_round"] is result["feedback"] is None
                    assert result["rounds"][0]["float"] == states[0]["audio"]["baseline"]
                    status = await call("changes_apply", **task, select_round=0)
                elif tag in ("metrics", "local_metrics"):
                    assert not requests and not server.received and actions == [{}, {"select_round": 0}]
                    assert result["rounds"][0]["float"] == states[0]["audio"]["baseline"]
                elif revoked:
                    assert len(requests) == (3 if paired else 2) and len(server.received) == 1
                    assert actions[-1].get("proposal") and requests[-1][2] is None
                    assert status["error"] == "AUTHORIZATION_REVOKED"
                elif expect_stop:
                    assert actions[-1] == {"stop": True} and status["state"] == "cancelled"
                else:
                    assert result["selected_round"] == (choice if changes else 0)
                    assert len(server.received) == len(states)
                    assert requests and len(requests) == len(states) + (len(changes) if paired else 0)
                    assert actions[-1] == {"select_round": result["selected_round"]}
                    if tag in ("paired_quiet", "paired_loud"):
                        peak = states[0]["audio"]["baseline"]["sample_peak_dbfs"]
                        louder = states[1]["audio"]["candidate"]["sample_peak_dbfs"]
                        assert peak <= 0 and abs(louder-peak-3) < .005
                        assert (louder > 0) == (tag == "paired_loud")
                        assert abs(requests[1][1]["monitor_gain_db"] + max(0, louder)) < .005
                current = facts(qa("c3facts"))
                print(tag, "actual", current[:10], status["state"], status.get("selected_round"),
                      status["writes_performed"], "undo", qa("state"))
                if write and not (revoked or expect_stop):
                    assert status["state"] == "applied" and status["writes_performed"] == 2
                    assert status["selected_round"] == choice and current[2:] == start[2:]
                    assert status["audio"]["candidate"] == states[choice]["audio"]["candidate"]
                    assert abs(current[0]-copies[choice][0]) < 1e-7 and abs(current[1]-copies[choice][1]) < 1e-6
                    qa("undoBatch")
                    assert facts(qa("c3facts")) == start and qa("state").split("|")[2] == "C3 manual"
                    print(tag, "one undo", facts(qa("c3facts"))[:10], qa("state"))
                else:
                    assert status["writes_performed"] == 0 and current == start and qa("state") == undo
                assert not list((profile / "Scripts/MarineMCP").glob("Render-*"))
                if revoked:
                    qa("auto")
                    assert qa("autoState") == "1"

            proposals = [(2, .25), (3, .60), (0, .5), (-1, 1), (0, 1)]
            if mode == "exercise":
                await case("forward", proposals, write=True)
                await case("reverse", proposals, reverse=True, write=True)
                await case("paired_quiet", [(3, 1), (-2, 1)], paired=True)
                qa("c3exact")
                await case("exact", proposals[:2], reverse=True, choice=2)
                qa("c3unity")
                await case("paired_loud", [(3, 1), (-2, 1)], paired=True)
            else:
                for tag in ("local", "no_audio", "metrics", "local_metrics", "review", "stop"):
                    await case(tag)
                await case("ambiguous", proposals[:1], write=True)
                await case("revoke", proposals[:1], write=True)
                await case("revoke_pair", [(3, 1)], write=True, paired=True)
                await case("precision", [(precision, 1)])


FACTS = r'''
  local function c3facts()
    local values={}
    assert(r.CountTracks(0)==7)
    local t=r.GetTrack(0,1)
    local wet=r.TrackFX_GetParamFromIdent(t,0,":wet")
    assert(wet>=0)
    local function add(x) values[#values+1]=string.format("%.17g",x) end
    add(r.GetMediaTrackInfo_Value(t,"D_VOL"))
    add(r.TrackFX_GetParamNormalized(t,0,wet))
    add(r.TrackFX_GetParam(t,0,0))
    add(r.GetMediaItemInfo_Value(r.GetTrackMediaItem(t,0),"D_VOL"))
    for _,i in ipairs({6,0,2,3,4,5}) do add(r.GetMediaTrackInfo_Value(r.GetTrack(0,i),"D_VOL")) end
    for i=0,6 do
      local tr=r.GetTrack(0,i)
      add(r.GetMediaTrackInfo_Value(tr,"D_PAN"))
      add(r.GetTrackNumSends(tr,0));add(r.TrackFX_GetCount(tr))
    end
    add(r.TrackFX_GetParam(r.GetTrack(0,0),0,0))
    return table.concat(values," ")
  end
'''
EXTRA = FACTS + r'''
  if cmd=="c3paths" then
    return r.GetResourcePath().."|"..r.get_ini_file().."|"..select(2,r.EnumProjects(-1,"")).."|"..tostring(r.GetMainHwnd())
  elseif cmd=="c3manual" then
    r.Undo_BeginBlock2(0)
    assert(r.SetMediaTrackInfo_Value(r.GetTrack(0,6),"D_VOL",.6875))
    r.Undo_EndBlock2(0,"C3 manual", -1)
    return c3facts()
  elseif cmd=="c3facts" then return c3facts()
  elseif cmd=="c3exact" then
    assert(r.SetMediaTrackInfo_Value(r.GetTrack(0,1),"D_VOL",10^(-6/20)))
    return c3facts()
  elseif cmd=="c3unity" then
    assert(r.SetMediaTrackInfo_Value(r.GetTrack(0,1),"D_VOL",1))
    local it=r.GetTrackMediaItem(r.GetTrack(0,1),0)
    assert(r.SetMediaItemInfo_Value(it,"D_VOL",4))
    r.UpdateItemInProject(it)
    return c3facts()
  end
'''
COPY = FACTS + r'''
  local obs=assert(io.open(root.."measure"..n..".txt","w"))
  assert(obs:write(c3facts()))
  obs:close()
'''
original = shutil.copyfile


def inject(dll, src, dest, *args, **kwargs):
    ret = original(src, dest, *args, **kwargs)
    file = Path(dest)
    if file.name == "__startup.lua":
        assert Path(src) == core.ROOT / "tests/mcp_fixture.lua"
        profile = file.parents[1]
        assert profile.parents[1] == core.ROOT / "build" and profile.parent.name.startswith("MCP-qa-")
        assert "\nmode=4\n" in (profile / "reaper.ini").read_text("utf8")
        assert (profile / "UserPlugins" / dll.name).read_bytes() == dll.read_bytes()
        for target, anchor, probe in ((file, "local function run(cmd)\n", EXTRA),
                                       (file.parent / "MarineMCP/Render.lua", "  local w=data.window\n", COPY)):
            source = target.read_text("utf8")
            assert source.count(anchor) == 1
            target.write_text(source.replace(anchor, anchor + probe), "utf8")
    return ret


def run(exe, dll, mode):
    from functools import partial

    if not __debug__ or core.ROOT != Path(os.environ["MARINE_TEST_ROOT"]).resolve():
        raise RuntimeError("Run under the isolated QA launcher with assertions enabled")
    lock = Path(os.environ["MARINE_TEST_LOCK"])
    owner = os.environ["MARINE_TEST_OWNER"]

    def owned():
        assert lock.name == "REAPER.lock" and lock.read_text("utf8") == owner
        assert " pid=" in owner and " utc=" in owner

    owned()
    assert dll.samefile(core.ROOT / "build/reaper_marine_read.dll")
    proc = None
    try:
        with patch.object(shutil, "copyfile", partial(inject, dll)), core.host(exe, dll, None, size=7, audio=True) as (profile, qa, proc):
            ini, rpp = profile / "reaper.ini", profile.parent / "lab.rpp"
            assert proc.args == [exe, "-newinst", "-nosplash", "-cfgfile", ini, rpp]
            assert profile.parents[1] == core.ROOT / "build" and profile.parent.name.startswith("MCP-qa-")
            def paths():
                owned()
                p, i, f, hwnd = qa("c3paths").split("|")
                assert Path(p).samefile(profile) and Path(i).samefile(ini) and Path(f).samefile(rpp)
                assert proc.poll() is None
                assert win32process.GetWindowThreadProcessId(int(re.search("[0-9a-fA-F]+$", hwnd)[0], 16))[1] == proc.pid

            def binding(read_only):
                paths()
                bridge = core.Bridge(profile)
                assert int(bridge.file.read_text("ascii").split()[0]) == proc.pid
                info = bridge.query("project")
                assert info["name"] == "lab.rpp" and info["saved"] and info["project_ref"] and info["read_only"] == read_only
                assert info["reaper_version"].startswith("7.86")
                print("bound", proc.pid, info["reaper_version"], "read-only", read_only, "ini", ini, "rpp", rpp)
                return info["project_ref"]

            paths()
            qa("bind")
            binding(True)
            qa("bind")
            qa("renderSetup")
            import time
            time.sleep(1.5)
            qa("save")
            paths()
            qa("review")
            ref = binding(False)
            paths()
            qa("auto")
            assert qa("autoState") == "1" and binding(False) == ref
            qa("c3manual")
            assert qa("state").split("|")[2] == "C3 manual"
            def checked(cmd):
                if cmd in ("auto", "review", "undoBatch", "exit"):
                    paths()
                return qa(cmd)
            asyncio.run(exercise(profile, checked, proc, ref, mode))
            qa("save")
            qa("exit")
            assert proc.wait(timeout=8) == 0
    finally:
        if proc:
            print("exit PID", proc.pid, proc.poll())
            assert proc.poll() is not None
            owned()
            root = profile.parent.resolve()
            assert root.parent == (core.ROOT / "build").resolve() and root.name.startswith("MCP-qa-")
            for name in ("kick.wav", "zero.wav", "bass.wav"):
                for suffix in ("", ".reapeaks"):
                    (root / (name + suffix)).unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Requires the QA launcher's exclusive REAPER.lock")
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--mode", choices=("exercise", "faults"), required=True)
    args = parser.parse_args()
    run(args.reaper.resolve(strict=True), args.dll.resolve(strict=True), args.mode)
