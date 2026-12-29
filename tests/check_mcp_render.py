"""Inspect PCM received via real MCP stdio from an isolated REAPER render."""
import argparse
import array
import asyncio
import base64
import io
import math
from pathlib import Path
import time
import wave

import win32gui
from check_mcp import Bridge, compile_host, host
from check_mcp_writes import review, reviewed_client
from build_lab import make_lab, rack_output as rack_asset


async def rack_output(profile, qa, proc):
    """A user-profile JSFX must have the same gain in the disposable copy."""
    assert profile.parent.name.startswith("MCP-qa-")
    name, source = rack_asset()
    jsfx = profile / "Effects" / name
    print("MIX+ output", qa("mixPlus"))
    assert jsfx.read_bytes() == source.encode()
    await asyncio.sleep(1.5)
    qa("save")
    qa("review")
    qa("auto")
    async with reviewed_client(profile) as call:
        async def run(req):
            result = await call("changes_apply", **req)
            for _ in range(110):
                if result["state"] != "rendering":
                    break
                await asyncio.sleep(.3)
                result = await call("changes_status", idempotency_key=req["idempotency_key"])
            return result

        ref = (await call("project_get"))["project_ref"]
        kick = (await call("tracks_list", project_ref=ref, name_contains="Kick"))["tracks"][0]["track_ref"]
        render = dict(position="post_fx", track_ref=kick, start_ms=125, duration_ms=500)
        scope = dict(max_rounds=0, duration_seconds=60, delivery="compare_only", render=render)
        plan = await call("changes_preview", project_ref=ref, operations=[], scope=scope)
        req = dict(plan_id=plan["plan_id"], idempotency_key="rack")
        result = await run(req)
        assert result["state"] == "authorized", result
        peak = result["audio"]["baseline"]["sample_peak_dbfs"]
        assert abs(peak - (20 * math.log10(.25) - 6)) < .005, peak
        assert (await call("changes_apply", **req, select_round=0))["state"] == "compared"
        output = dict(op="project.render", stem="RackCheck", **render)
        plan = await call("changes_preview", project_ref=ref, operations=[output])
        result = await run(dict(plan_id=plan["plan_id"], idempotency_key="rack_export"))
        assert result["state"] == "exported" and (profile.parent / "Media/RackCheck.wav").is_file(), result
        assert abs(result["audio"]["sample_peak_dbfs"] - peak) < .005
        plan = await call("changes_preview", project_ref=ref, operations=[], scope=scope)
        jsfx.write_bytes(source.encode() + b"\n// modified in QA only\n")
        rejected = await call("changes_apply", "RACK_OUTPUT_UNAVAILABLE",
                              plan_id=plan["plan_id"], idempotency_key="changed")
        assert rejected["writes_performed"] == 0 and not review(proc.pid)
        failed = await call("changes_preview", "RACK_OUTPUT_UNAVAILABLE", project_ref=ref, operations=[], scope=scope)
        assert failed["writes_performed"] == 0 and failed["next_step"]
        assert not list((profile / "Scripts/MarineMCP").glob("Render-*"))
        print("MIX+ output verified at", peak, "dBFS")
    qa("save")
    qa("exit")
    assert proc.wait(timeout=8) == 0


async def exercise(profile, qa, proc):
    assert profile.parent.name.startswith("MCP-qa-")
    qa("renderSetup")
    # Allow REAPER's delayed JS parameter undo entries from fixture creation.
    await asyncio.sleep(1.5)
    qa("save")
    qa("review")
    bridge = Bridge(profile)
    before = qa("state")
    root = profile / "Scripts/MarineMCP"

    async with reviewed_client(profile) as call:
        project = (await call("project_get"))["project_ref"]
        rows = (await call("tracks_list", project_ref=project, fields=["track_ref"]))["tracks"]
        kick, bus = rows[1]["track_ref"], rows[0]["track_ref"]
        gain = dict(op="track.set_gain", track_ref=kick, delta_db_range=[-6, 3])
        tree = (await call("fx_list", project_ref=project, track_refs=[kick]))["tracks"][0]["fx"]
        fx = tree[0]["fx_ref"]
        params = (await call("fx_list", project_ref=project, fx_ref=fx))["tracks"][0]["fx"][0]["parameters"]
        print("JS", [(p["name"],p.get("blocked_reason")) for p in params])

        async def ready(args, expected):
            start = time.monotonic()
            for _ in range(350):
                await asyncio.sleep(.1)
                data = await call("changes_status", idempotency_key=args["idempotency_key"])
                if data["state"] not in ("awaiting_confirmation", "rendering"):
                    break
            assert data["state"] == expected, data
            print(args["idempotency_key"], expected, round(time.monotonic()-start, 2), "s")
            assert data["audio"]["model"] == "reaper_offline"
            return data

        async def start(key, pos, track=None, ops=None, share=True, write=False, wait=True, lead=0):
            render = dict(position=pos, start_ms=125 if track else 0, duration_ms=1275 if track else 4000)
            if track:
                render["track_ref"] = track
            if share:
                render["recipient"] = "mcp_client"
            if lead:
                render["pre_roll_ms"] = lead
            scope = dict(max_rounds=2 if ops else 0, duration_seconds=80, render=render,
                         delivery="apply_selected" if write else "compare_only")
            plan = await call("changes_preview", project_ref=project, operations=ops or [], scope=scope)
            assert ("WAV" in plan["confirmation_text"]) == share
            if lead:
                assert "预热" in plan["confirmation_text"] and plan["scope"]["render"]["pre_roll_ms"] == lead
            args = dict(plan_id=plan["plan_id"], idempotency_key=key)
            assert (await call("changes_apply", **args))["state"] == "awaiting_confirmation"
            hwnd = review(proc.pid)
            assert hwnd and proc.poll() is None and not list(root.glob("Render-*"))
            await call("audio_listen", "AUDIO_NOT_AUTHORIZED", **args, round=0)
            win32gui.PostMessage(win32gui.GetDlgItem(hwnd,3), 0xf5,0,0)
            if not wait:
                await asyncio.sleep(.25)
                return args, hwnd, {}
            data = await ready(args,"authorized")
            assert data["audio"]["position"] == pos and data["audio"].get("track_ref") == track
            assert data["audio"].get("pre_roll_ms", 0) == lead
            assert len(list(root.glob("Render-*"))) == 1
            assert bridge.query(f"clip {args['plan_id']} {key} 0 0")["error"] == "AUDIO_NOT_AUTHORIZED"
            assert bridge.query(f"clipbin {args['plan_id']} {key} 0 0")["error"] == "AUDIO_NOT_AUTHORIZED"
            return args, hwnd, data["audio"]["baseline"]

        async def listen(args, n, expected, paired_peak=None):
            reply = await call("audio_listen", full_reply=True, **args, round=n)
            data = reply.structuredContent
            if paired_peak is not None:
                assert data["paired_round"] == 1 and data["pre_roll_ms"] == 125
                assert data["frames"] == 1275*48 and data["start_ms"] == 125
                assert abs(data["monitor_gain_db"]+paired_peak) < .00001, data
            audio, = [item for item in reply.content if item.type=="audio"]
            assert audio.mimeType == "audio/wav" and data["round"] == n
            buf = base64.b64decode(audio.data, validate=True)
            assert len(buf) == 44+data["frames"]*4 and b"bext" not in buf[:44]
            with wave.open(io.BytesIO(buf)) as wav:
                assert wav.getframerate() == 48000 and wav.getnchannels() == wav.getsampwidth() == 2
                assert wav.getnframes() == data["frames"] == data["duration_ms"]*48
                samples = array.array("h", wav.readframes(data["frames"]))
            assert samples[::2] == samples[1::2]
            amp = max(map(abs, samples)) / 32767
            assert abs(amp-expected)<.0002, (amp, expected)
            # Verify polarity, frequency and non-zero offset, not just a level number.
            assert samples[240*2] * (1 if data["start_ms"] == 0 else -1) >= -10
            assert abs(samples[120*2]/32767 - expected*(1 if data["start_ms"] == 0 else -1)) < .0002
            return 20 * math.log10(amp)

        async def finish(args, hwnd, n, expected="compared"):
            result = await call("changes_apply", **args, select_round=n)
            assert result["state"] == expected and not win32gui.IsWindow(hwnd)
            assert not list(root.glob("Render-*"))
            await call("audio_listen", "AUDIO_NOT_AUTHORIZED", **args, round=0)
            assert await call("changes_apply", **args, select_round=n) == result
            return result

        # 0.25 sine -> JS +6 (x2) -> fader 0.5 -> folder JS -6 -> master JS -6.
        denied=await call("changes_preview", "POST_FX_EXCLUDES_FADER", project_ref=project,
            operations=[dict(op="track.set_gain",track_ref=kick,delta_db_range=[-2,2])],
            scope=dict(max_rounds=2,duration_seconds=120,delivery="compare_only",
                render=dict(position="post_fx",track_ref=kick,start_ms=0,duration_ms=500)))
        assert denied["writes_performed"]==0 and "post_fader" in denied["next_step"]
        for key,pos,track,amp in [("pre","post_fx",kick,.5), ("post","post_fader",kick,.25),
                                  ("bus","post_fader",bus,.125)]:
            args,hwnd,baseline = await start(key,pos,track,share=key!="post")
            assert abs(baseline["sample_peak_dbfs"]-20*math.log10(amp)) < .005
            if key=="post":
                await call("audio_listen", "AUDIO_NOT_AUTHORIZED", **args, round=0)
            else:
                await listen(args,0,amp)
            await finish(args,hwnd,0)
        print("track FX, track fader, bus FX, bounded WAV and local-only policy OK")
        args,hwnd,_ = await start("keep","post_fader",kick,ops=[gain],share=False,write=True)
        await call("changes_apply", **args, proposal=dict(round=1,values=[3]))
        await ready(args,"candidate")
        kept = await finish(args,hwnd,0)
        assert kept["selected_round"] == kept["writes_performed"] == 0 and qa("state")==before
        print("Explicit baseline selection after candidate under write authorization: zero writes OK")
        args,hwnd,base = await start("target","post_fader",kick,ops=[gain],share=False)
        await call("changes_apply",**args,proposal=dict(round=1,values=[3]))
        trial = await ready(args,"candidate")
        delta = trial["audio"]["candidate"]["rms_dbfs"]-base["rms_dbfs"]
        assert abs(delta-3)<.001, trial
        await finish(args,hwnd,1)
        assert qa("state")==before
        print("Post-fader RMS delta",delta,"target met, stopped at round 1/2")
        args,hwnd,base = await start("master","master",ops=[gain])
        heard = await listen(args,0,.0625)
        assert abs(base["sample_peak_dbfs"]-heard)<.005
        delta = 0
        expected = {}
        for n in (1,2):
            # The decoded audio determines the next move. Never accumulate deltas.
            delta = max(-6,min(3,round(delta + max(-2,min(2,-27-heard)),1)))
            proposal = dict(round=n,values=[delta])
            sent = await call("changes_apply", **args,proposal=proposal)
            assert sent["state"]=="rendering"
            data = await ready(args,"candidate")
            assert await call("changes_apply", **args,proposal=proposal) == data
            expected[n] = .0625*10**(delta/20)
            heard = await listen(args,n,expected[n])
            assert abs(data["audio"]["candidate"]["sample_peak_dbfs"]-heard)<.005
            print("round",n,"delta",delta,"WAV peak",round(heard,4))
        assert abs(heard+27)<.06
        await listen(args,1,expected[1])
        await call("audio_listen","ROUND_UNAVAILABLE",**args,round=3)
        await finish(args,hwnd,1)
        assert qa("state")==before, (before,qa("state"))
        print("MCP WAV -> proposal -> fresh render -> WAV, replay, compare and unchanged live project OK")
        wet = next(p for p in params if p["name"] == "Wet")
        param = dict(op="fx.set_param",fx_ref=fx,param_ref=wet["param_ref"],range_normalized=[0,1])
        args,hwnd,_ = await start("wet","master",ops=[param],write=True)
        for n,value in enumerate([0,.5],1):
            await call("changes_apply",**args,proposal=dict(round=n,values=[value]))
            await ready(args,"candidate")
            await listen(args,n,.0625*(.5+.5*value))
        assert qa("state")==before
        result = await finish(args,hwnd,1,"applied")
        assert result["writes_performed"]==1 and result["verified"][0]["parameter"]["value_normalized"]==0
        assert abs(result["audio"]["candidate"]["sample_peak_dbfs"]+30.103)<.005
        qa("undoBatch")
        print("two wet settings rendered, earlier choice applied once, undo OK")
        invalid = await call("changes_preview", "INVALID_ARGUMENTS", project_ref=project, operations=[],
            scope=dict(max_rounds=0, duration_seconds=30, delivery="compare_only",
                       render=dict(position="master", start_ms=125, duration_ms=500, pre_roll_ms=126)))
        assert invalid["writes_performed"] == 0 and invalid["path"][-1] == "pre_roll_ms"
        qa("loudSource")
        args,hwnd,_ = await start("matched","post_fader",kick,ops=[gain],lead=125)
        await call("changes_apply",**args,proposal=dict(round=1,values=[3]))
        trial = await ready(args,"candidate")
        peak = trial["audio"]["candidate"]["sample_peak_dbfs"]
        assert peak > 0 and abs(peak-trial["audio"]["baseline"]["sample_peak_dbfs"]-3)<.005
        print("Raw peaks", peak-3, peak)
        b = await listen(args,1,1.,paired_peak=peak)
        a = await listen(args,0,10**(-3/20),paired_peak=peak)
        assert abs(b-a-3)<.005
        await finish(args,hwnd,0)
        print("Pre-roll trimmed, >0 dBFS float retained, A/B monitoring difference preserved OK")
        qa("fraction")
        args,hwnd,_ = await start("conflict","master",ops=[gain],write=True)
        qa("select")
        qa("zoom")
        await call("changes_apply",**args,proposal=dict(round=1,values=[-3]))
        await ready(args,"candidate")
        qa("changeSource")
        await call("changes_apply","SOURCE_CHANGED",**args,select_round=1)
        assert not win32gui.IsWindow(hwnd) and not list(root.glob("Render-*"))
        args,hwnd,_ = await start("abort","master",ops=[gain],wait=False)
        stopped = await call("changes_apply",**args,stop=True)
        assert stopped["state"] == "cancelled" and stopped["cancel_reason"] == "CLIENT_STOPPED"
        assert not win32gui.IsWindow(hwnd) and not list(root.glob("Render-*"))
        args,hwnd,_ = await start("drop","master",ops=[gain],wait=False)
    for _ in range(25):
        if not win32gui.IsWindow(hwnd) and not list(root.glob("Render-*")):
            break
        await asyncio.sleep(.1)
    assert not win32gui.IsWindow(hwnd) and not list(root.glob("Render-*"))
    print("manual source change, stop during startup, disconnected task cleanup OK")

    qa("save")
    qa("exit")
    assert proc.wait(timeout=8)==0


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--reaper",type=Path,required=True)
    parser.add_argument("--dll",type=Path)
    parser.add_argument("--scan-cache",type=Path)
    parser.add_argument("--demo",action="store_true")
    args=parser.parse_args()
    dll=args.dll or compile_host()
    if not args.demo:
        with host(args.reaper,dll,args.scan_cache,size=7,audio=True) as env:
            asyncio.run(rack_output(*env))
    with host(args.reaper,dll,args.scan_cache,size=7,audio=True) as env:
        if args.demo:
            profile,qa,proc=env
            qa("renderSetup")
            time.sleep(1.5)
            qa("save")
            qa("exit")
            assert proc.wait(timeout=8)==0
            print(make_lab(args.reaper,dll,fx_sample=profile.parent/"lab.rpp",audio=True))
        else:
            asyncio.run(exercise(*env))
