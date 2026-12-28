"""New sources and real note endings, isolated at a selected host PPQ."""
import argparse
import sys
import check_mcp as base
import check_mcp_notes as notes


async def exercise(m, baseline, old_action, resolution):
    assert not baseline and not old_action
    m.qa("bind")
    m.bound(True)
    m.qa("bind")
    m.paths()
    m.qa("review")
    m.bound(False)
    async with notes.reviewed_client(m.profile) as call:
        ref = (await call("project_get"))["project_ref"]
        rows = (await call("tracks_list", project_ref=ref, fields=["track_ref"]))["tracks"]
        target = rows[6]["track_ref"]
        gain = dict(op="track.set_gain", track_ref=rows[5]["track_ref"], delta_db=-1)
        serial = 0

        async def write(*ops, proxy="observe", error=None):
            nonlocal serial
            serial += 1
            key = "edge_" + str(serial)
            fault = f'local r=assert(loadfile(r.GetResourcePath().."/../../../tests/mcp_notes_owner.lua"))("{proxy}")'
            with m.fault(fault, "local renderCopy=false"):
                plan = await call("changes_preview", project_ref=ref, operations=list(ops))
                result = await call("changes_apply", plan_id=plan["plan_id"], idempotency_key=key)
                assert result["state"] == "awaiting_confirmation"
                notes.decide(m.proc)
                receipt = await call("changes_status", error, idempotency_key=key, full=True)
            print(key, receipt["state"], receipt.get("error"), receipt.get("remaining_steps"))
            return receipt

        def get(stage):
            if stage == "final":
                assert m.qa("notes owned") == "kept"
            values = (m.profile/("owner." + stage)).read_text("utf8").split("|")
            extra = (m.profile/("owner." + stage + ".settings")).read_text("utf8").split("|")
            return values[:-1] + extra, notes.decode(bytes.fromhex(values[-1]))

        def clip(span, *events):
            return dict(op="item.insert_midi", track_ref=target, start_tick=1, length_ticks=span,
                        name="Source", notes=list(events))

        def note(duration, pitch=50):
            return dict(tick=0, duration=duration, pitch=pitch, velocity=77)

        def check_stream(rows, marker, span, pitches):
            print("events", notes.printable(rows))
            assert len(rows) == 2*len(pitches)+1 and rows[-1] == marker
            assert all(a[0] <= b[0] for a, b in zip(rows, rows[1:]))
            for pitch, (duration, velocity) in pitches.items():
                assert (0, 0, bytes([144, pitch, velocity])) in rows
                off, = (p for p, f, msg in rows if f == 0 and msg == bytes([128, pitch, 0]))
                assert 0 < off <= marker[0] and abs(off*960-duration*resolution) <= 480
                if abs(marker[0]*960-duration*resolution) <= 480 and duration == span:
                    assert off == marker[0]

        async def page():
            items = (await call("timeline_get", project_ref=ref))["items"]
            item, = [entry for entry in items if entry["track_ref"] == target]
            return await call("timeline_get", project_ref=ref, view="notes", note_refs=True, item_ref=item["item_ref"])

        for span, duration in ((31, 31), (32, 31), (239, 239), (240, 240), (241, 241), (321, 321),
                               (481, 481), (481, 480), (511, 511), (512, 511), (513, 513), (961, 961)):
            before = m.seed(ppq=resolution)
            print("length", span, "duration", duration, "ppq", resolution)
            receipt = await write(clip(span, note(duration), note(duration, 54)))
            assert receipt["state"] == "applied"
            birth, stream = get("birth")
            marker, = stream
            assert marker[1:] == (0, bytes([176, 123, 0]))
            assert f"HASDATA 1 {resolution} QN" in (m.profile/"owner.birth.chunk").read_text("utf8")
            if span < 240:
                assert marker[0] == resolution//4
            else:
                assert abs(marker[0]*960-span*resolution) <= 480
            final, current = get("final")
            assert final[:2] == birth[:2] and abs(float(final[4])-span/1920) < 1e-7
            check_stream(current, marker, span, {50: (duration, 77), 54: (duration, 77)})
            p = await page()
            props = {k: p["item"][k] for k in ("item_ref", "item_version")}
            assert (await write(dict(props, op="item.replace_midi", notes=[note(duration)])))["state"] == "applied"
            check_stream(get("final")[1], marker, span, {50: (duration, 77)})
            p = await page()
            obj = {k: p["item"][k] for k in ("item_ref", "item_version", "note_snapshot")}
            exact = duration - duration%2 if resolution == 480 else duration
            add = dict(insert=True, **note(exact, 57))
            edit = dict(note_ref=p["notes"][0]["note_ref"], velocity=78)
            op = dict(obj, op="item.edit_notes", edits=[edit, add])
            assert (await write(op))["state"] == "applied"
            check_stream(get("final")[1], marker, span, {50: (duration, 78), 57: (exact, 77)})
            p = await page()
            bad = {k: p["item"][k] for k in obj}
            rejected = dict(bad, op="item.edit_notes", edits=[dict(insert=True, **note(span+3, 63))])
            previous = get("final")
            await call("changes_preview", "invalid", project_ref=ref, operations=[rejected])
            assert previous == get("final") and m.expect(notes.PAIR, before)[2] == before[2]
        if resolution == 480:
            before = m.seed(ppq=resolution)
            result = await write(clip(481, dict(note(1), tick=480)), error="MIDI_RESOLUTION")
            assert result["state"] == "rolled_back" and m.qa("notes owned") == "missing"
            assert m.expect(notes.PAIR, before)[2] == before[2]
        for kind, column, value in (("volume", 5, .5), ("mute", 6, 1), ("pan", 7, .25), ("itemgain", 8, .75),
                                    ("snap", 9, .125), ("fadein", 12, .125), ("fadeout", 13, .125),
                                    ("autoin", 14, .125), ("autoout", 15, .125), ("channel", 16, 3)):
            for fail in (False, True):
                m.seed(ppq=resolution)
                op = clip(960, note(240))
                result = await write(*([op, gain] if fail else [op]), proxy="create_"+kind,
                                     error="GAIN_WRITE_FAILED" if fail else None)
                before, blank = get("foreign")
                final, rows = get("final")
                print("initial setting", kind, value, "late failure", fail, "retained", final)
                assert final[:2] == before[:2] and float(final[column]) == float(before[column]) == value
                check_stream(rows, blank[0], 960, {50: (240, 77)})
                if fail:
                    assert result["state"] == "partial" and result["remaining_steps"] == [1] and result["restored_steps"] == [2]
                else:
                    assert result["state"] == "applied"
        print("source edges and first observed controls passed", resolution, serial)
    m.qa("save")
    m.qa("exit")
    assert m.proc.wait(timeout=8) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--ppq", type=int, choices=(480, 960, 3840), required=True)
    args, rest = parser.parse_known_args()
    sys.argv[1:] = rest
    create = base.make_profile

    def with_ppq(*a, **kw):
        profile = create(*a, **kw)
        assert profile.parents[1] == notes.ROOT/"build" and profile.parent.name.startswith("MCP-qa-")
        ini = profile/"reaper.ini"
        original = ini.read_text("utf8")
        assert original.count("[reaper]") == 1 and "miditicksperbeat" not in original
        ini.write_text(original.replace("[reaper]", f"[reaper]\nmiditicksperbeat={args.ppq}"), "utf8")
        return profile

    base.make_profile = with_ppq
    notes.exercise = lambda *a: exercise(*a, args.ppq)
    notes.main()
