"""Opt-in, isolated REAPER reproducibility test. No daily project or real audio."""
import argparse
import array
import asyncio
import base64
import io
import json
import math
import os
import wave
from pathlib import Path

from check_mcp import compile_host, host
from check_mcp_writes import reviewed_client
from audio_agent import assess_rms

FIXTURES = {
    "eq": ("FabFilter", "Pro-Q 4"),
    "compressor": ("FabFilter", "Pro-C 3"),
    "modulation": ("kiloHearts", "kHs Chorus"),
    "distortion": ("kiloHearts", "kHs Distortion"),
    "instrument": ("Serum2.vst3/Contents/x86_64-win", "VST3i: Serum 2"),
    "synth": (None, "ReaSynth"),
}


def stimulus(path):
    # Continuous sine, step from loud to quiet at 2 s to expose compressor memory.
    with wave.open(str(path), "wb") as out:
        out.setparams((2, 2, 48000, 0, "NONE", "NONE"))
        for level in (30000, 3000):
            period = array.array("h", (round(level * math.sin(i * math.tau / 480))
                                       for i in range(480) for _ in range(2)))
            out.writeframes(period.tobytes() * 200)


async def exercise(profile, qa, proc, case, repeats, independent, manual_trim, guard_param=None):
    assert profile.parent.name.startswith("MCP-qa-")
    qa("auto")
    media = profile.parent / "Media"
    media.mkdir()
    stimulus(media / "Step.wav")
    async with reviewed_client(profile) as call:
        ref = (await call("project_get"))["project_ref"]

        async def plan(operations, key, **kw):
            p = await call("changes_preview", project_ref=ref, operations=operations, **kw)
            assert p["writes_performed"] == 0
            return dict(plan_id=p["plan_id"], idempotency_key=key)

        async def apply(req, **kw):
            value = await call("changes_apply", **req, **kw)
            for _ in range(60):
                if value["state"] not in ("running", "rendering"):
                    return value
                await asyncio.sleep(value.get("retry_after_ms", 250) / 1000)
                value = await call("changes_status", idempotency_key=req["idempotency_key"])
            raise TimeoutError(req)

        directory, name = FIXTURES[case]
        if directory:
            selector = dict(format="VST3", name_contains=name)
            plugin, = (await call("fx_list", project_ref=ref, installed=selector))["installed"]
            effect = dict(plugin_ref=plugin["plugin_ref"])
        else:
            effect = dict(plugin=name)
        print(case, name)
        source = dict(op="item.insert_audio", file="Step.wav", start_ms=0)
        if case in ("instrument", "synth"):
            source = dict(op="item.insert_midi", name="Tone", start_tick=0, length_ticks=7680,
                          notes=[dict(tick=3840, duration=2800, pitch=60, velocity=100)])
        load = await plan([dict(op="track.create", local_ref="local_fx", name="Measurement"),
                           dict(op="fx.add", track_ref="local_fx", **effect),
                           dict(source, track_ref="local_fx")], "load")
        created = (await apply(load))["verified"]
        track, fx = created[0]["track_ref"], created[1]["fx_ref"]
        if case == "eq":
            page = await call("fx_list", project_ref=ref, fx_ref=fx, limit=64)
            params = {p["name"]: p["param_ref"] for p in page["tracks"][0]["fx"][0]["parameters"]}
            edits = [dict(op="fx.set_param", fx_ref=fx, param_ref=params[k], value_display=v)
                     for k, v in [("Band 1 Shape", "Low Cut"), ("Band 1 Frequency", "80 Hz"),
                                  ("Band 1 Used", "Used")]]
            assert (await apply(await plan(edits, "eq")))["state"] == "applied"
        await asyncio.sleep(1.5)
        qa("save")
        await asyncio.sleep(2)
        state = qa("state")
        # Separate read-only plans for sources that invalidate scoped trials.
        windows = [0] * (repeats if independent else 1) + [250, 2000]
        for run, lead in enumerate([] if guard_param else windows):
            n = 2 * repeats if not lead and not independent else 0
            trim = lead if manual_trim else 0
            render = dict(position="post_fader", track_ref=track, start_ms=2000-trim,
                          duration_ms=1000+trim, recipient="mcp_client")
            if lead and not manual_trim:
                render["pre_roll_ms"] = lead
            scope = dict(max_rounds=n, duration_seconds=240, delivery="compare_only", render=render)
            ops = [dict(op="track.set_gain", track_ref=track, delta_db_range=[-1, 1])] if n else []
            req = await plan(ops, "run"+str(run), scope=scope)
            groups = [[], []]
            for i in range(n+1):
                db = .1 if i % 2 else 0.
                args = dict(proposal=dict(round=i, values=[db])) if i else {}
                result = await apply(req, **args)
                assert result["state"] == ("candidate" if i else "authorized"), result
                shell_index = profile/"reaper-vstshells64.ini"
                if i == 0 and shell_index.is_file():
                    worker, = (profile/"Scripts/MarineMCP").glob("Render-*")
                    assert (worker/shell_index.name).read_bytes() == shell_index.read_bytes()
                raw = result["audio"]["candidate" if i else "baseline"]
                groups[i % 2].append(raw["rms_dbfs"])
                reply = await call("audio_listen", full_reply=True, **req, round=i)
                audio, = [item for item in reply.content if item.type == "audio"]
                with wave.open(io.BytesIO(base64.b64decode(audio.data, validate=True))) as wav:
                    assert wav.getnframes() == (1000+trim)*48
                    assert reply.structuredContent.get("pre_roll_ms", 0) == lead-trim
                    wav.setpos(trim*48)
                    s = array.array("h", wav.readframes(48000))
                assert len(s) == 96000 and max(s) > 0
                gain = reply.structuredContent["monitor_gain_db"]
                rms = 10*math.log10(sum(v*v for v in s)/len(s)/32767**2)-gain
                print(json.dumps(dict(case=case, lead_ms=lead, run=run, round=i, delta=db, monitor_db=gain,
                                      window_rms=rms, full_rms=raw["rms_dbfs"],
                                      full_peak=raw["sample_peak_dbfs"])))
            end = await apply(req, select_round=0)
            assert end["state"] == "compared" and end["writes_performed"] == 0
            if n:
                print("Repeatability", assess_rms(*groups, target_db=.1, tolerance_db=.01))
        assert state == qa("state")
        if guard_param:
            page = await call("fx_list", project_ref=ref, fx_ref=fx, search=guard_param)
            row, = [p for p in page["tracks"][0]["fx"][0]["parameters"] if p["name"] == guard_param]
            read = "labParam "+str(row["index"])
            original = qa(read)
            for edit in (False, True):
                scope = dict(max_rounds=1, duration_seconds=120, delivery="apply_selected",
                             render=dict(position="post_fader", track_ref=track, start_ms=2000, duration_ms=500))
                req = await plan([dict(op="track.set_gain", track_ref=track, delta_db_range=[-1,1])],
                                 "guard"+str(int(edit)), scope=scope)
                await asyncio.sleep(2.2)
                assert (await apply(req))["state"] == "authorized"
                trial = await apply(req, proposal=dict(round=1, values=[.1]))
                assert trial["state"] == "candidate" and qa(read) == original
                if edit:
                    changed = qa("moveLabParam "+str(row["index"]))
                    assert changed != original and changed.split()[0] == original.split()[0]
                    await asyncio.sleep(2.2)
                    blocked = await call("changes_apply", "SOURCE_CHANGED", **req, select_round=1)
                    assert blocked["state"] == "rejected" and blocked["writes_performed"] == 0
                    assert qa(read) == changed
                    print("Live edit retained", guard_param, original, "->", changed, "zero writes")
                else:
                    await asyncio.sleep(2.2)
                    result = await apply(req, select_round=1)
                    assert result["state"] == "applied" and result["writes_performed"] == 1
                    assert abs(20*math.log10(float(qa(read).split()[0])/float(original.split()[0]))-.1)<.001
                    qa("undoBatch")
                    assert qa(read) == original
                    print("Delayed approval, proposal, explicit writeback and native undo OK")
            qa("save")
        else:
            print(case, "complete, original track state preserved")
    qa("exit")
    assert proc.wait(timeout=8) == 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--reaper", type=Path, required=True)
    p.add_argument("--dll", type=Path)
    p.add_argument("--vst", type=Path, default=Path(os.environ["CommonProgramFiles"]) / "VST3")
    p.add_argument("--case", choices=list(FIXTURES), action="append")
    p.add_argument("--guard-param", help="Test one write/undo, then a conflicting manual edit, using this parameter")
    p.add_argument("--independent", action="store_true", help="Baseline only, separate unmodified plans")
    p.add_argument("--manual-trim", action="store_true", help="Reference: crop an extended WAV in the client")
    p.add_argument("--repeats", type=int, choices=range(3, 11), default=3)
    options = p.parse_args()
    if options.guard_param and (not options.case or options.independent or options.manual_trim):
        p.error("Use --guard-param with an explicit --case, without --independent or --manual-trim")
    dll = options.dll or compile_host()
    for case in options.case or ["eq", "compressor", "synth", "modulation"]:
        directory = FIXTURES[case][0]
        with host(options.reaper, dll, None, size=7, audio=True,
                  vst_dir=options.vst/directory if directory else None) as env:
            asyncio.run(exercise(*env, case, options.repeats, options.independent, options.manual_trim, options.guard_param))
