"""From a saved blank project to a mix. Only disposable profile and generated media."""
import argparse
import asyncio
from pathlib import Path
import array
import sys
from check_mcp import host, compile_host
from check_mcp_writes import decide, reviewed_client


def check_wave(path, frames):
    wav = path.read_bytes()
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
    start = wav.index(b"data") + 8
    assert int.from_bytes(wav[start-4:start],"little") == frames*8
    samples = array.array('f',wav[start:start+frames*8])
    assert .001 < max(map(abs,samples)) < 1.2
    return samples


async def exercise(profile, qa, proc):
    folder = profile.parent
    assert folder.name.startswith("MCP-qa-")
    qa("review")
    async with reviewed_client(profile) as call:
        ref = (await call("project_get"))["project_ref"]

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
                assert result["files_created"] == 1 and result["writes_performed"] == 0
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
        await apply("sound",tone)
        check_wave(folder/"Media/Bell.wav",24000)
        await apply("music",dict(op="track.create", name="Glass", local_ref="local_a"),
                    dict(op="item.insert_audio",track_ref="local_a",file="Bell.wav",start_ms=0),
                    dict(op="item.insert_audio",track_ref="local_a",file="Bell.wav",start_ms=5900))
        track=(await call("tracks_list",project_ref=ref))["tracks"][0]["track_ref"]
        await apply("copy",dict(op="project.save_copy",stem="Draft"))
        assert "Bell.wav" in (folder/"Draft.rpp").read_text("utf8")
        assert (await call("project_get"))["name"] == "lab.rpp"
        pending = await plan(dict(output, stem="Abort"))
        req = dict(plan_id=pending["plan_id"], idempotency_key="stop")
        assert (await call("changes_apply", **req))["state"] == "rendering"
        stopped = await call("changes_apply", "CLIENT_STOPPED", **req, stop=True)
        assert stopped["state"] == "cancelled" and not (folder / "Media/Abort.wav").exists()
        assert not list((profile / "Scripts/MarineMCP").glob("Render-*"))
        await apply("mix",output)
        check_wave(folder/"Media/Mix.wav",307200)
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
    args=parser.parse_args()
    with host(args.reaper, args.dll or compile_host(), args.scan_cache, size=0) as values:
        asyncio.run(exercise(*values))
