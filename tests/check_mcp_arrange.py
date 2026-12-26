"""Real stdio + REAPER. Never points at an existing session or project."""
import argparse
import asyncio
from pathlib import Path
from check_mcp import host, compile_host
from check_mcp_writes import reviewed_client
from build_lab import make_audio


async def exercise(profile, qa, proc):
    assert profile.parent.name.startswith("MCP-qa-")
    media = profile.parent / "Media"
    media.mkdir()
    make_audio(media)
    qa("mark")
    qa("review")
    qa("auto")
    assert qa("autoState") == "1"
    async with reviewed_client(profile) as call:
        project = await call("project_get")
        ref = project["project_ref"]
        assert "limits" not in project
        limits = (await call("project_get", full=True))["limits"]
        assert limits["page"] == 256 and limits["timeline_page"] == 128
        invalid = await call("timeline_get", "INVALID_ARGUMENTS", project_ref=ref, limit=limits["page"])
        assert invalid["path"] == ["limit"] and invalid["reason"] == "maximum"
        assert "128" in invalid["next_step"] and "marine_timeline_get" in invalid["next_step"]
        assert project["tempo_bpm"] > 0 and project["time_signature"]["denominator"] > 0
        assert project["length_seconds"] == project["position_qn"] == 0

        async def plan(*ops, error=None):
            return await call("changes_preview", error, project_ref=ref, operations=list(ops))

        async def tracks():
            return (await call("tracks_list", project_ref=ref, fields=["track_ref", "fx_count", "sends", "item_count"]))["tracks"]

        before = await tracks()
        target = before[5]["track_ref"]
        audio = dict(op="item.insert_audio", file="kick.wav", start_ms=0, track_ref=target)
        instrument = dict(op="fx.add", plugin="ReaSynth", track_ref="local_keys")
        note = dict(tick=0, duration=240, pitch=68, velocity=106)
        midi = dict(op="item.insert_midi", track_ref="local_keys", start_tick=0, length_ticks=3840,
                    name="Spark", notes=[note, dict(note, tick=240), dict(note, pitch=75)])
        create = dict(op="track.create", name="Keys", local_ref="local_keys")
        send = dict(op="routing.add_send", source_ref="local_keys", destination_ref=target,
                    source_channels=[1, 2], destination_channels=[1, 2], gain_db=-12)
        await plan(dict(audio, file="../kick.wav"), error="invalid")
        await plan(dict(audio, file="nul.wav"), error="INVALID_MEDIA_NAME")
        await plan(dict(audio, file="missing.wav"), error="SOURCE_UNAVAILABLE")
        await plan(dict(instrument, plugin="arbitrary.dll"), error="invalid")
        conflict = await plan(audio, dict(audio, start_ms=3999), error="ITEM_OVERLAP")
        assert conflict["state"] == "rejected" and conflict["writes_performed"] == 0
        assert all(k in conflict["next_step"] for k in ("same track", "batch", "ms or ticks"))
        await plan(create, dict(midi, notes=[note, note]), error="NOTE_OVERLAP")
        await plan(create, dict(midi, length_ticks=120), error="INVALID_NOTE")
        await plan(create, dict(send, gain_db=2), error="invalid")
        request = await plan(create, instrument, midi, audio, dict(audio, start_ms=4000), send)
        assert await tracks() == before
        args = dict(plan_id=request["plan_id"], idempotency_key="insert")
        result = await call("changes_apply", **args)
        assert result["state"] == "applied" and result["writes_performed"] == 6
        assert result["verified"][2]["note_count"] == 3
        assert result["verified"][-1]["send"]["gain_db"] == -12
        assert await call("changes_apply", **args) == result
        live = await tracks()
        assert live[-1]["fx_count"] == live[-1]["item_count"] == 1 and live[5]["item_count"] == 2
        assert (await call("project_get"))["length_seconds"] >= 8
        existing = await call("changes_preview", "ITEM_OVERLAP", project_ref=ref, operations=[audio], full=True)
        assert existing["writes_performed"] == 0 and "marine_timeline_get" in existing["next_step"]
        clips = (await call("timeline_get", project_ref=ref, view="items", track_ref=target))["items"]
        end = max(c["start_ms"] + c["length_ms"] for c in clips)
        assert end == 8000 and (await plan(dict(audio, start_ms=end)))["state"] == "previewed"
        print("Overlap in batch and against existing clips rejected with zero writes, adjacent range accepted")
        qa("undoBatch")
        after = await tracks()
        assert after == before, (len(after), [(a,b) for a,b in zip(before, after) if a!=b])
        missing = await call("timeline_get", "STALE_ITEM", project_ref=ref, view="notes",
                             item_ref=result["verified"][2]["item_ref"])
        assert "view=items" in missing["next_step"]
        gone = await call("timeline_get", "STALE_TARGET", project_ref=ref, track_ref=live[-1]["track_ref"])
        assert "marine_tracks_list" in gone["next_step"]
        assert (await plan(audio))["state"] == "previewed"
        child = dict(create, name="Child", local_ref="local_child", parent_local_ref="local_keys", color_rgb="76A6F2")
        await plan(child, error="INVALID_FOLDER_PARENT")
        await plan(create, child, audio, error="FOLDERS_REQUIRE_CREATE_BATCH")
        p = await plan(create, child, dict(create, local_ref="local_other"))
        done = await call("changes_apply", plan_id=p["plan_id"], idempotency_key="folder", full=True)
        assert done["verified"][1]["parent_ref"] == done["local_refs"]["local_keys"]
        qa("undoBatch")
        assert await tracks() == before
        # A changed source cannot be substituted after preview.
        stale = await plan(audio)
        wav = media / "kick.wav"
        original = wav.read_bytes()
        try:
            wav.write_bytes(original[:-2] + b"\x00\x01")
            reply = await call("changes_apply", "PLAN_CHANGED", plan_id=stale["plan_id"], idempotency_key="stale")
            assert reply["writes_performed"] == 0
        finally:
            wav.write_bytes(original)
        # Fail after appending a real plug-in, a MIDI item and a WAV on an existing track.
        action = profile / "Scripts/MarineMCP/Read.lua"
        source = action.read_text("utf8")
        try:
            injected = source.replace("verified[i]=mutate(step)", 'verified[i]=mutate(step)\n    check(i<4,"FAULT")')
            action.write_text(injected, "utf8")
            p = await plan(create, instrument, midi, audio)
            reply = await call("changes_apply", "FAULT", plan_id=p["plan_id"], idempotency_key="fault")
            assert reply["state"] == "rolled_back" and len(reply["restored_steps"]) == 4, reply
            assert await tracks() == before
            assert (await plan(audio))["state"] == "previewed"
        finally:
            action.write_text(source, "utf8")
        print("MIDI, WAV, stock FX, send level, folders, overlap, replay, undo, stale media and rollback OK")

        async def apply(key, *ops):
            p = await plan(*ops)
            start = asyncio.get_running_loop().time()
            out = await call("changes_apply", plan_id=p["plan_id"], idempotency_key=key)
            print(key, "apply ms", round((asyncio.get_running_loop().time()-start)*1000, 1))
            assert out["state"] == "applied", out
            return out["verified"]

        async def timeline(**kw):
            return await call("timeline_get", project_ref=ref, **kw)

        seq = [dict(note, tick=k*120, duration=100, pitch=60+k%12) for k in range(8192)]
        big = dict(midi, length_ticks=120*8192, notes=seq)
        await plan(create, big, midi, error="MIDI_BATCH_TOO_LARGE")
        created, fx, inserted, _ = await apply("big", create, instrument, big, audio)
        qa("addCC")
        page = await timeline(limit=1)
        assert page["total"] == 2 and page["items"][0]["kind"] == "audio"
        clip = (await timeline(limit=1, cursor=page["next_cursor"]))["items"][0]
        assert clip["item_ref"] == inserted["item_ref"] and clip["note_count"] == len(seq)
        notes = await timeline(view="notes", item_ref=clip["item_ref"], limit=limits["timeline_page"])
        assert notes["notes"] == seq[:128]
        assert (await timeline(view="notes", item_ref=clip["item_ref"], cursor=notes["next_cursor"]))["notes"] == seq[128:192]
        rep = dict(op="item.replace_midi", item_ref=clip["item_ref"], item_version=clip["item_version"], notes=midi["notes"])
        src = page["items"][0]
        edit = dict(op="item.edit", item_ref=src["item_ref"], item_version=src["item_version"],
                    start_ms=500, length_ms=1500, name="Short", muted=True, gain_db=-4.5)
        replaced, changed = await apply("edit", rep, edit)
        qa("checkCC")
        assert replaced["note_count"] == 3 and changed["start_ms"] == 500 and changed["length_ms"] == 1500
        assert changed["name"] == "Short" and changed["gain_db"] == -4.5 and changed["muted"]
        before_rejection = qa("state")
        for full in (False, True):
            rejected = await call("changes_preview", "ITEM_CHANGED", project_ref=ref, operations=[rep], full=full)
            assert rejected["state"] == "rejected" and rejected["writes_performed"] == 0
            assert all(k in rejected["next_step"] for k in ("marine_timeline_get", "item_version", "item_ref"))
        stale = await call("timeline_get", "STALE_CURSOR", project_ref=ref, cursor=page["next_cursor"])
        assert "without cursor" in stale["next_step"]
        await call("timeline_get", "STALE_CURSOR", project_ref=ref, view="notes", item_ref=clip["item_ref"],
                   cursor=notes["next_cursor"])
        refreshed, = (await timeline(view="items", track_ref=clip["track_ref"]))["items"]
        assert refreshed["item_ref"] == clip["item_ref"] and refreshed["item_version"] == replaced["item_version"]
        assert (await plan(dict(rep, item_version=refreshed["item_version"])))["state"] == "previewed"
        assert qa("state") == before_rejection
        print("timeline 256 rejected with max 128, stale item/track/cursor, item_version refresh and zero writes OK")
        qa("undoBatch")
        assert (await timeline(view="notes", item_ref=clip["item_ref"]))["total"] == 8192
        assert (await timeline(track_ref=target))["items"][0]["length_ms"] == 4000
        print("8192 notes in one transaction, timeline pages, item edits, stale references and undo OK")
    qa("auto")
    qa("save")
    qa("exit")
    assert proc.wait(timeout=8) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--scan-cache", type=Path)
    args = parser.parse_args()
    with host(args.reaper, args.dll or compile_host(), args.scan_cache, size=8) as values:
        asyncio.run(exercise(*values))
