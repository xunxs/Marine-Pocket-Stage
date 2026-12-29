"""From a saved blank project to a mix. Only disposable profile and generated media."""
import argparse
import asyncio
from pathlib import Path
import array
import math
import subprocess
import sys
import tempfile
import wave
from check_mcp import host, compile_host
from check_mcp_writes import decide, reviewed_client


def check_wave(path, frames):
    wav = path.read_bytes()
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
    start = wav.index(b"data") + 8
    assert int.from_bytes(wav[start-4:start],"little") == frames*8
    samples = array.array('f',wav[start:start+frames*8])
    assert .001 < max(map(abs,samples)) < 30
    return samples


async def first_save(profile, qa, proc):
    assert profile.parent.name.startswith("MCP-qa-")
    qa("firstDir")  # Assert the effective recording path is inside this disposable profile.
    qa("review")
    async with reviewed_client(profile) as call:
        project = await call("project_get")
        assert not project["saved"] and isinstance(project["dirty"], bool)
        ref = project["project_ref"]
        first = dict(op="project.save_first", stem="First")
        copy = dict(op="project.save_copy", stem="Copy")

        async def plan(*ops, error=None):
            return await call("changes_preview", error, project_ref=ref, operations=list(ops))

        blocked = await plan(copy, error="SAVE_PROJECT_FIRST")
        assert "project.save_first" in blocked["next_step"]
        insert = [dict(op="track.create", name="Sample", local_ref="local_sample"),
                  dict(op="item.insert_audio", track_ref="local_sample", file="Silence.wav", start_ms=0)]
        await plan(*insert, error="SAVE_PROJECT_FIRST")
        await plan(dict(first, stem="../bad"), error="invalid")
        await plan(dict(first, stem="NUL"), error="INVALID_OUTPUT_NAME")
        await plan(first, copy, error="STANDALONE_OUTPUT_REQUIRED")
        target = profile / "First/First.rpp"
        stale = await plan(first)
        qa("auto")
        marker = await plan(dict(op="region.add", name="BeforeSave", start_ms=0, end_ms=1000))
        await call("changes_apply", plan_id=marker["plan_id"], idempotency_key="marker")
        modified = await call("project_get", full=True)
        assert not modified["saved"] and modified["dirty"] is True
        await call("changes_apply", "PLAN_CHANGED", plan_id=stale["plan_id"], idempotency_key="stale")
        qa("auto")
        for key in ("decline", "taken", "save"):
            p = await plan(first)
            assert not target.parent.exists() and str(profile) not in str(p)
            req = dict(plan_id=p["plan_id"], idempotency_key=key)
            assert (await call("changes_apply", **req))["state"] == "awaiting_confirmation"
            if key == "taken":
                target.parent.mkdir()
            decide(proc, key != "decline")
            if key != "save":
                err = "USER_DECLINED" if key == "decline" else "OUTPUT_EXISTS"
                await call("changes_status", err, idempotency_key=key)
                assert not target.exists() and not (await call("project_get"))["saved"]
                if key == "taken":
                    await plan(first, error="OUTPUT_EXISTS")
                    target.parent.rmdir()
        receipt = await call("changes_status", idempotency_key="save")
        assert receipt["state"] == "exported" and receipt["files_created"] == 1, receipt
        assert target.read_bytes().startswith(b"<REAPER_PROJECT") and b"BeforeSave" in target.read_bytes()
        assert await call("changes_apply", **req) == receipt
        project = await call("project_get")
        assert project["saved"] and project["name"] == "First.rpp" and project["project_ref"] == ref
        assert project["dirty"] is False
        saved_bytes = target.read_bytes()
        await plan(first, error="PROJECT_ALREADY_SAVED")
        missing = await plan(*insert, error="SOURCE_UNAVAILABLE")
        assert "Media" in missing["next_step"] and "item_ref" not in missing
        qa("auto")
        p = await plan(copy)
        assert (await call("changes_apply", plan_id=p["plan_id"], idempotency_key="copy"))["state"]=="exported"
        assert target.with_name("Copy.rpp").is_file() and (await call("project_get"))["name"]=="First.rpp"
        # A zero-filled fixture checks the same insertion request after first save.
        media = target.parent / "Media"
        media.mkdir(exist_ok=True)
        with wave.open(str(media / "Silence.wav"), "wb") as wav:
            wav.setparams((1, 2, 48000, 0, "NONE", ""))
            wav.writeframes(bytes(48000))
        p = await plan(*insert)
        assert (await call("changes_apply", plan_id=p["plan_id"], idempotency_key="insert"))["state"]=="applied"
        for full in (False, True):
            edited = await call("project_get", full=full)
            assert edited["saved"] is True and edited["dirty"] is True
        assert target.read_bytes() == saved_bytes
        print("saved/dirty: new modified false/true, saved true/false, edited true/true with unchanged RPP OK")
        p = await plan(dict(op="project.render", stem="SilenceCheck", duration_ms=500))
        result = await call("changes_apply", plan_id=p["plan_id"], idempotency_key="render")
        for _ in range(300):
            if result["state"] != "rendering":
                break
            await asyncio.sleep(.1)
            result = await call("changes_status", idempotency_key="render")
        assert result["state"]=="exported" and result["audio"]["sample_peak_dbfs"] is None, result
        assert (media / "SilenceCheck.wav").is_file()
        qa("badSource")
        bad = await plan(dict(op="project.render", stem="Bad"), error="SOURCE_UNAVAILABLE")
        assert bad["track_number"] == 2 and bad["track_name"] == "Low strings", bad
        assert bad["start_ms"] == 1500 and bad["item_name"] == "Cellos" and bad["writes_performed"] == 0
        items = await call("timeline_get", project_ref=ref, view="items", track_ref=bad["track_ref"])
        assert items["items"][1]["item_ref"] == bad["item_ref"]
        scope = dict(max_rounds=0, duration_seconds=30, delivery="compare_only",
                     render=dict(position="master", start_ms=0, duration_ms=500))
        ab = await call("changes_preview", "SOURCE_UNAVAILABLE", project_ref=ref, operations=[], scope=scope)
        assert ab["item_ref"] == bad["item_ref"] and "marine_timeline_get" in ab["next_step"]
        print("First save, refusal, collision, replay, sibling copy, insertion, render and source diagnostics OK")
    qa("save")
    qa("exit")
    assert proc.wait(timeout=8)==0


async def exercise(profile, qa, proc, scan_dir=None):
    folder = profile.parent
    assert folder.name.startswith("MCP-qa-")
    qa("review")
    async with reviewed_client(profile) as call:
        project = await call("project_get")
        assert project["saved"] and not project["master_fx_writable"]
        ref = project["project_ref"]

        async def plan(*ops, error=None):
            return await call("changes_preview", error, project_ref=ref, operations=list(ops))

        async def apply(key, *ops):
            p = await plan(*ops)
            request = dict(plan_id=p["plan_id"], idempotency_key=key)
            result = await call("changes_apply", **request)
            for _ in range(500):
                if result["state"] != "rendering":
                    break
                await asyncio.sleep(.1)
                result = await call("changes_status", idempotency_key=key)
            print(key, result["state"])
            assert result["state"] in ("applied", "exported"), result
            if result["state"] == "exported":
                assert result["files_created"] == len(ops) and result["writes_performed"] == 0
                assert await call("changes_apply", **request) == result
                await plan(*ops,error="OUTPUT_EXISTS")
            return result

        reject = await plan(dict(op="project.save_copy", stem="Rejected"))
        denied = await call("changes_apply", plan_id=reject["plan_id"], idempotency_key="denied")
        assert denied["state"] == "awaiting_confirmation"
        decide(proc, False)
        await call("changes_status", "USER_DECLINED", idempotency_key="denied")
        assert not (folder / "Rejected.rpp").exists()
        qa("auto")
        init = dict(op="project.initialize", tempo_bpm=150, numerator=4, denominator=4)
        await apply("init", init)
        assert (await call("project_get"))["tempo_bpm"] == 150
        await apply("regions", dict(op="region.add", name="A", start_ms=0, end_ms=3200, color_rgb="ACDACD"),
                    dict(op="region.add", name="B", start_ms=3200, end_ms=6400))
        page = await call("timeline_get", project_ref=ref, view="markers")
        assert page["total"] == 2 and page["markers"][1]["name"] == "B"
        await plan(init,error="EMPTY_PROJECT_REQUIRED")
        output = dict(op="project.render", stem="Mix")
        await plan(dict(output,stem="../bad"),error="invalid")
        await plan(dict(output,stem="CON"),error="INVALID_OUTPUT_NAME")
        await plan(output,init,error="STANDALONE_OUTPUT_REQUIRED")
        await plan(dict(output,position="post_fader"),error="BAD_RENDER_TARGET")
        tone = dict(op="media.synthesize", stem="Bell", duration_ms=500, layers=[
            dict(wave="sine", hz=660, end_hz=330, sweep_ms=80, gain_db=-8),
            dict(wave="noise", hz=15000, attack_ms=0, decay_ms=12, gain_db=-22)])
        await plan(tone,dict(tone,stem="bell"),error="DUPLICATE_OUTPUT")
        await plan(tone,init,error="STANDALONE_OUTPUT_REQUIRED")
        await apply("sound",tone,*(dict(tone,stem="Bell_"+str(i)) for i in range(7)))
        for i in range(7):
            check_wave(folder/f"Media/Bell_{i}.wav",24000)
        check_wave(folder/"Media/Bell.wav",24000)
        # Another writer takes the second basename after approval. Keep
        # their file, expose the published prefix, and never replay it.
        race = await plan(*(dict(tone,stem=f"Race{i}") for i in range(3)))
        req = dict(plan_id=race["plan_id"],idempotency_key="collision")
        assert (await call("changes_apply",**req))["state"]=="rendering"
        with (folder/"Media/Race1.wav").open("xb") as other:
            other.write(b"reserved")
        for _ in range(300):
            await asyncio.sleep(.1)
            if (folder/"Media/Race0.wav").exists():
                break
        partial = await call("changes_status","OUTPUT_PARTIAL",idempotency_key="collision")
        assert partial["state"]=="partial" and partial["files_created"]==1
        assert "Do not replay" in partial["next_step"] and "output files" in partial["next_step"]
        assert partial==await call("changes_apply","OUTPUT_PARTIAL",**req)
        check_wave(folder/"Media/Race0.wav",24000)
        assert (folder/"Media/Race1.wav").read_bytes()==b"reserved"
        assert not (folder/"Media/Race2.wav").exists()
        print("Partial batch: one file published, collision preserved, no retry")
        await apply("music",dict(op="track.create", name="Glass", local_ref="local_a"),
                    dict(op="item.insert_audio",track_ref="local_a",file="Bell.wav",start_ms=0),
                    dict(op="item.insert_audio",track_ref="local_a",file="Bell.wav",start_ms=5900))
        track=(await call("tracks_list",project_ref=ref, fields=["track_ref"]))["tracks"][0]["track_ref"]
        await apply("copy",dict(op="project.save_copy",stem="Draft"))
        assert "Bell.wav" in (folder/"Draft.rpp").read_text("utf8")
        assert (await call("project_get"))["name"] == "lab.rpp"
        pending = await plan(dict(output, stem="Abort"))
        req = dict(plan_id=pending["plan_id"], idempotency_key="stop")
        started = await call("changes_apply", **req)
        assert started["state"] == "rendering" and started["phase"] == "loading_snapshot"
        root = profile / "Scripts/MarineMCP"
        worker, = root.glob("Render-*")
        def vst_paths(folder):
            return next(line for line in (folder/"reaper.ini").read_bytes().splitlines()
                        if line.startswith(b"vstpath64="))
        assert vst_paths(worker) == vst_paths(profile) and b"Marine VST " in vst_paths(worker)
        stopped = await call("changes_apply", **req, stop=True)
        assert stopped["cancel_reason"] == "CLIENT_STOPPED"
        assert stopped["state"] == "cancelled" and not (folder / "Media/Abort.wav").exists()
        assert not list(root.glob("Render-*"))

        # Simulate a modal load warning in the disposable worker only. The
        # parent must reject, release its slot and never publish a dry mix.
        script = root / "Render.lua"
        original = script.read_bytes()
        blocked = await plan(dict(output, stem="Blocked"))
        req = dict(plan_id=blocked["plan_id"], idempotency_key="blocked")
        try:
            script.write_bytes(b'reaper.MB("private body", "C:/private/title", 0)\n' + original)
            assert (await call("changes_apply", **req))["state"] == "rendering"
        finally:
            script.write_bytes(original)
        mix_plan = await plan(output)
        busy = await call("changes_apply", "BUSY", plan_id=mix_plan["plan_id"], idempotency_key="busy")
        assert "stop=true" in busy["next_step"] and "marine_changes_status" in busy["next_step"]
        for _ in range(100):
            if not list(root.glob("Render-*")):
                break
            await asyncio.sleep(.2)
        failed = await call("changes_status", "RENDERER_DIALOG_BLOCKED", idempotency_key="blocked")
        assert failed["state"] == "rejected" and failed["writes_performed"] == 0 and failed["next_step"]
        assert failed["details"] == {"phase": "loading_snapshot"} and "private" not in str(failed)
        assert failed == await call("changes_apply", "RENDERER_DIALOG_BLOCKED", **req)
        assert not list(root.glob("Render-*")) and not (folder/"Media/Blocked.wav").exists()
        print("Worker search paths, modal warning, cleanup and replay OK")
        if scan_dir:
            # Delay discovery of a dummy module in the disposable worker's own VST path.
            dummy = scan_dir / "Marine Test Delay.dll"
            subprocess.run(["g++", "-shared", "-static", "-x", "c++", "-", "-o", dummy.name],
                           cwd=scan_dir, check=True, input=b'#include <windows.h>\n'
                           b'extern "C" __declspec(dllexport) void* VSTPluginMain(void*){Sleep(40000);return nullptr;}')
            p = await plan(dict(output, stem="Scan"))
            req = dict(plan_id=p["plan_id"], idempotency_key="scan")
            assert (await call("changes_apply", **req))["state"] == "rendering"
            for _ in range(170):
                if not list(root.glob("Render-*")):
                    break
                await asyncio.sleep(.2)
            fail = await call("changes_status", "RENDERER_DIALOG_BLOCKED", idempotency_key="scan")
            assert fail["writes_performed"] == 0 and not (folder / "Media/Scan.wav").exists()
            assert fail["details"] == dict(phase="loading_snapshot", window_title="VST Plug-in Scan",
                                            suspected_plugin=dummy.name), fail
            assert "activation" in fail["next_step"] and str(scan_dir) not in str(fail)
            assert fail == await call("changes_apply", "RENDERER_DIALOG_BLOCKED", **req, full=True)
            dummy.unlink()
            print("Real REAPER scan dialog, filename only, replay OK", fail["details"])
        mix=await apply("mix",output)
        samples=check_wave(folder/"Media/Mix.wav",307200)
        for field,value in (("sample_peak_dbfs",max(map(abs,samples))),
                            ("rms_dbfs",math.sqrt(sum(v*v for v in samples)/len(samples)))):
            assert abs(mix["audio"][field]-20*math.log10(value)) < .00001, mix
        assert not mix["audio"]["over_0_dbfs"] and not mix.get("warnings")
        await apply("reroute",dict(op="track.create",name="Bus",local_ref="local_bus"),
                    dict(op="routing.add_send",source_ref=track,destination_ref="local_bus",
                         source_channels=[1,2],destination_channels=[1,2]),
                    dict(op="routing.set_main_send",track_ref=track,enabled=False))
        bus=await apply("busMix",dict(output,stem="BusMix"))
        diff=bus["audio"]["rms_dbfs"]-mix["audio"]["rms_dbfs"]
        assert abs(diff)<.00001, (bus,mix)
        print("RMS change after routing through unity bus:",diff)
        qa("undoBatch")
        await apply("hot",dict(op="media.synthesize",stem="Hot",duration_ms=500,
            layers=[dict(wave="sine",hz=880,gain_db=0)]*8))
        await apply("place",dict(op="item.insert_audio",track_ref=track,file="Hot.wav",start_ms=1000))
        await apply("boost",dict(op="track.set_gain",track_ref=track,delta_db=4))
        loud=await apply("loud",dict(output,stem="Loud",start_ms=1000,duration_ms=500))
        print("Hot render:",loud["audio"],loud["warnings"])
        assert abs(loud["audio"]["sample_peak_dbfs"]-4)<.0001
        assert loud["audio"]["over_0_dbfs"] and "SAMPLE_PEAK_OVER_0_DBFS" in loud["warnings"]
        await apply("slice",dict(output,stem="Cut",position="post_fx",track_ref=track,duration_ms=250))
        check_wave(folder/"Media/Cut.wav",12000)
        assert (await call("project_get"))["track_count"] == 1
        print("Clock, regions, generated media, copy, render, slice, no overwrite and replay OK")
    qa("auto")
    qa("save")
    qa("exit")
    assert proc.wait(timeout=8)==0


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--scan-cache", type=Path)
    parser.add_argument("--scan-warning", action="store_true", help="Exercise the real VST scan warning with a slow dummy DLL.")
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="Marine VST ") as vst:
        dll = args.dll or compile_host()
        with host(args.reaper, dll, args.scan_cache, size=0, vst_dir=Path(vst), unsaved=True) as values:
            asyncio.run(first_save(*values))
        with host(args.reaper, dll, args.scan_cache, size=0, vst_dir=Path(vst)) as values:
            asyncio.run(exercise(*values, scan_dir=Path(vst) if args.scan_warning else None))
