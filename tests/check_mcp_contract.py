"""Offline consistency checks for the schema an agent sees and the requests REAPER gets."""
import base64
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/mcp"))
from server import catalog_for, invoke, listen, _error_next_step, _settle_short_apply
from bridge import Bridge

project = "p_" + "a"*32
track = "t_" + "b"*12 + "_" + "A"*32
fx = track + "_fx_" + "F"*32
item = dict(item_ref=track + "_i_" + "B"*32, item_version="b"*16)
lane = dict(track_ref=track, lane="volume", start_ms=0, end_ms=1000)
notes = [dict(tick=0, pitch=60, velocity=80, duration=120)]
examples = {
    "track.create": dict(name="Keys"),
    "track.rename": dict(track_ref=track, name="Bass"),
    "track.delete": dict(track_ref=track),
    "fx.delete": dict(fx_ref=fx),
    "item.delete": item,
    "region.delete": dict(number=1, start_ms=0),
    "routing.set_main_send": dict(track_ref=track,enabled=False),
    "routing.remove_send": dict(source_ref=track,destination_ref=track,source_channels=[1,2],destination_channels=[3,4]),
    "routing.set_send": dict(source_ref=track,destination_ref=track,source_channels=[1,2],destination_channels=[3,4],gain_db=-6),
    "track.set_gain": dict(track_ref=track, delta_db=-3),
    "routing.add_send": dict(source_ref=track, destination_ref="local_bus",
                             source_channels=[1, 2], destination_channels=[3, 4]),
    "fx.add": dict(track_ref=track, plugin="ReaEQ"),
    "fx.set_sample": dict(fx_ref=fx, file="tone.wav", key_start=0, key_end=127),
    "fx.set_preset": dict(fx_ref=fx, preset_index=1),
    "fx.copy": dict(source_fx_ref=fx, track_ref=track, position=1),
    "fx.set_bypass": dict(fx_ref=fx, bypassed=True),
    "fx.set_param": dict(fx_ref=fx, param_ref="k1_"+"c"*16, value_normalized=.5),
    "item.insert_audio": dict(track_ref=track, file="kick.wav", start_ms=0),
    "item.insert_midi": dict(track_ref=track, start_tick=0, length_ticks=960, name="Keys", notes=notes),
    "item.replace_midi": dict(**item, notes=notes),
    "item.edit_notes": dict(**item, note_snapshot="m"+"1"*16,
                            edits=[dict(note_ref="n"+"1"*16+"_00000000003c", velocity=70)]),
    "item.edit_pitch_bend": dict(**item, bend_snapshot="m"+"1"*16,
                                 edits=[dict(bend_ref="b"+"1"*16+"_"+"0"*34, value14=0)]),
    "item.edit": dict(**item, transpose_semitones=12),
    "envelope.write": dict(**lane, unit="db", points=[dict(time_ms=0, value=-3, shape="linear")]),
    "envelope.clear": lane,
    "project.initialize": dict(tempo_bpm=120),
    "project.save_copy": dict(stem="copy"),
    "project.save_first": dict(stem="Session01"),
    "project.render": dict(stem="render"),
    "media.synthesize": dict(stem="tone", duration_ms=250, layers=[dict(wave="sine", hz=220)]),
    "tempo.write": dict(tempo_version="c"*16, points=[dict(tick=0, tempo_bpm=95)]),
    "region.add": dict(name="Intro", start_ms=0, end_ms=1000),
}


class Capture:
    def __init__(self, enabled):
        self.enabled = enabled

    def query(self, command, ref=None):
        if command == "project":
            return {"read_only": not self.enabled}
        assert command.startswith("batch ") and ref == project
        return {"command": command}


def check_receipts():
    # Verify filtering by destination identity *and* span, even for wide or muted sends.
    dest = dict(name="Bass", number=4, track_ref="bass")
    wide = dict(peer=dest, destination_first=1, destination_count=4, muted=True, midi_enabled=True)
    sends = [dict(wide, peer=dict(dest, track_ref="other")), dict(wide, destination_count=3), wide]
    row = dict(name="Kick", number=2, connection="connected", destination=dest,
               destination_pair_first=3, sends=sends)

    class Reply:
        data = dict(tracks=[row], project_ref=project)

        def query(self, command, ref=None):
            self.last = command
            return self.data

    host = Reply()
    args = dict(track_name="Kick", destination_name="Bass", destination_pair_first=3)
    matched = invoke(host, "marine_routing_get", args)["tracks"][0]["sends"]
    assert matched == [dict(destination_first=1, destination_count=4, muted=True, midi_enabled=True)]
    assert len(invoke(host, "marine_routing_get", dict(args, full=True))["tracks"][0]["sends"]) == 3
    args = dict(idempotency_key="check")
    host.data = dict(state="applied", warnings=["SAMPLE_PEAK_OVER_0_DBFS"], skipped=[1],
                     verified=[{"gain_db": -3}], changes=[1], writes_performed=1, write_steps=1)
    short = invoke(host, "marine_changes_status", args)
    assert short["warnings"] == host.data["warnings"] and short["skipped"] == [1]
    assert "write_steps" not in short and "changes" not in short
    host.data["verified"] = [{"op": "track.create", "local_ref": "local_bus", "track_ref": "t_bus",
                              "name": "Bus", "parameter": {"display": "0 dB", "options": ["x"]},
                              "send": {"source_first": 1, "destination_first": 3,
                                        "peer": {"name": "large"}, "mode": "post_fader"}}]
    compact = invoke(host, "marine_changes_status", args)
    assert compact["verified_count"] == 1 and compact["operation_counts"] == {"track.create": 1}
    assert compact["verified"][0]["local_ref"] == "local_bus"
    assert compact["verified"][0]["parameter"] == {"display": "0 dB"}
    assert "peer" not in compact["verified"][0]["send"]
    assert invoke(host, "marine_changes_status", dict(args, full=True))["verified"][0]["parameter"]["options"] == ["x"]
    assert invoke(host, "marine_changes_status", dict(args, full=True)) == host.data
    assert host.last == "status check" and host.data["changes"] == [1]
    # Preserve target identity even when two knobs show the same value.
    knobs = [dict(op="fx.set_param", fx_ref=fx, parameter=dict(
        param_ref="k%d_" % i + "a"*16, name="Level", index=i, value_normalized=.5, display="0 dB"))
        for i in (1, 2)]
    rows = [*knobs, dict(op="item.edit", **item, length_ms=500, muted=False, transpose_semitones=-12),
            dict(op="envelope.write", target=dict(**lane, unit="db", active=False), active=True,
                 points=[dict(time_ms=10, value=-1)]),
            dict(op="tempo.write", tempo_version="a"*16, updated=1, total=3)]
    host.data = dict(state="applied", verified=rows)
    result = invoke(host, "marine_changes_status", args)["verified"]
    assert [r["parameter"]["param_ref"] for r in result[:2]] == [r["parameter"]["param_ref"] for r in knobs]
    assert result[2] == rows[2] and result[4] == rows[4]
    assert result[3] == dict(op="envelope.write", target=dict(**lane, unit="db"), active=True, point_count=1)
    assert invoke(host, "marine_changes_status", dict(args, full=True))["verified"] == rows
    host.data = dict(state="previewed", changes=[{"op": "track.create", "name": str(i)} for i in range(12)],
                     writes_performed=0, preview_only=True)
    preview = invoke(host, "marine_changes_preview", {"project_ref": project, "operations": []})
    assert preview["changes_count"] == 12 and preview["operation_counts"] == {"track.create": 12}
    assert "changes" not in preview and "changes" in invoke(
        host, "marine_changes_preview", {"project_ref": project, "operations": [], "full": True})
    host.data = dict(state="rendering", writes_performed=0, round=1)
    rendering = invoke(host, "marine_changes_status", args)
    assert rendering["retry_after_ms"] == 2000
    host.data.update(error="PARTIAL_WRITE", state="unknown")
    assert invoke(host, "marine_changes_status", args) == host.data
    hinted = _error_next_step({"error": "OUTPUT_EXISTS"})
    assert "new stem" in hinted["next_step"]
    hint = _error_next_step({"error": "SAVE_PROJECT_FIRST"})["next_step"]
    assert "project.save_first" in hint and "marine_project_get.saved" in hint
    for code, key in (
        ("ITEM_CHANGED", "item_version"), ("STALE_ITEM", "item_ref"), ("STALE_CURSOR", "next_cursor"),
        ("ITEM_OVERLAP", "view=items"), ("DUPLICATE_OPERATION", "conflicting"),
        ("TRACK_CHANGED", "selected"), ("STALE_TARGET", "local_ref"), ("STALE_SEND", "marine_routing_get"),
        ("AMBIGUOUS_SEND", "marine_routing_get"), ("SEND_IDENTITY_CHANGED", "marine_routing_get"),
        ("STALE_FX", "fx_ref"), ("STALE_PARAM", "param_ref"), ("STALE_REGION", "view=markers"),
        ("REGION_CHANGED", "view=markers"), ("TEMPO_CHANGED", "tempo_version"), ("PLAN_CHANGED", "preview"),
    ):
        original = dict(error=code, state="rejected", operation_index=3, writes_performed=0)
        result = _error_next_step(original)
        assert key in result["next_step"] and "next_step" not in original
        assert result == dict(original, next_step=result["next_step"])
        supplied = dict(original, next_step="Specific host guidance")
        assert _error_next_step(supplied)["next_step"] == "Specific host guidance"
    hint = _error_next_step(dict(error="AMBIGUOUS_SEND", state="rejected"))["next_step"]
    assert "both tracks" in hint and "Do not retry" in hint
    for code in ("ITEM_CHANGED", "ITEM_OVERLAP", "DUPLICATE_OPERATION", "AMBIGUOUS_SEND", "SEND_IDENTITY_CHANGED"):
        for state in ("partial", "unknown"):
            evidence = dict(error=code, state=state, remaining_steps=[1])
            hint = _error_next_step(evidence)
            assert hint["remaining_steps"] == [1] and "Do not replay" in hint["next_step"]
            assert "preview" not in hint["next_step"]
    assert "open tab" in _error_next_step(dict(error="FIRST_SAVE_UNVERIFIED", state="unknown"))["next_step"]
    for full in (False, True):
        host.data = dict(error="SOURCE_UNAVAILABLE", state="rejected", track_ref=track,
                         item_ref="i_test", item_name="Cellos", start_ms=1500, writes_performed=0)
        result = _error_next_step(invoke(host, "marine_changes_preview", dict(
            project_ref=project, operations=[dict(op="project.render", stem="Test")], full=full)))
        assert result["item_ref"]=="i_test" and "marine_timeline_get" in result["next_step"]
    for full in (False, True):
        host.data = dict(error="SESSION_LIMIT", state="rejected", writes_performed=0)
        result = _error_next_step(invoke(host, "marine_changes_apply", dict(
            plan_id="plan_" + "0"*32, idempotency_key="overflow", full=full)))
        assert result["state"] == "rejected" and result["writes_performed"] == 0
        assert all(s in result["next_step"] for s in ("256", "OFF", "ASK", "marine_project_get", "preview"))
    hinted = _error_next_step({"error": "DISPLAY_UNIT_UNAVAILABLE"})
    assert "value_normalized" in hinted["next_step"]
    for full in (False, True):
        host.data = dict(error="RENDERER_DIALOG_BLOCKED", state="rejected", writes_performed=0,
                         details={"window_title": "VST Plug-in Scan", "suspected_plugin": "Delay.dll"})
        rejected = _error_next_step(invoke(host, "marine_changes_status", dict(idempotency_key="scan", full=full)))
        assert rejected["details"] == host.data["details"] and "activation" in rejected["next_step"]
        host.data = dict(error="STALE_PLUGIN", operation_index=2, writes_performed=0)
        stale = _error_next_step(invoke(host, "marine_changes_preview", dict(project_ref=project, full=full,
                                operations=[dict(op="fx.add", track_ref=track, plugin_ref="v_"+"0"*16)])))
        assert stale["operation_index"] == 2 and stale["writes_performed"] == 0
        assert all(s in stale["next_step"] for s in ("marine_project_get", "marine_fx_list", "installed=", "plugin_ref"))
    hinted = _error_next_step({"error": "BAD_DISPLAY_VALUE"})
    assert "supported unit" in hinted["next_step"]
    hinted = _error_next_step({"error": "DISCRETE_PARAM"})
    assert "read-only" in hinted["next_step"] and "value_normalized" in hinted["next_step"]
    for code in ("ENUM_DISPLAY_REQUIRED", "ENUM_VALUE_UNKNOWN"):
        hinted = _error_next_step(dict(error=code, options=["A", "B"]))
        assert hinted["options"] == ["A", "B"] and "value_display" in hinted["next_step"]
    host.data = dict(tracks=[])
    args = dict(project_ref=project, fx_ref=fx)
    invoke(host, "marine_fx_list", args)
    assert host.last == f"fx {track} {fx} 0 32 -"
    invoke(host, "marine_fx_list", dict(args, full=True))
    assert host.last == f"fx {track} {fx} 0 32 - options"
    invoke(host, "marine_fx_list", dict(project_ref=project, fx_ref=fx, state=True))
    assert host.last == f"fx {track} {fx} 0 32 - - - state"
    term = "滤波 [A]+"
    host.data = dict(tracks=[], next_offset=2, page_version="f"+"0"*16)
    cursor = invoke(host, "marine_fx_list", dict(args, search=term, limit=2))["next_cursor"]
    assert host.last == f"fx {track} {fx} 0 2 - - {term.encode().hex()}"
    for changed in (args, dict(args, search="other")):
        assert invoke(host, "marine_fx_list", dict(changed, cursor=cursor))["error"] == "STALE_CURSOR"
    invoke(host, "marine_fx_list", dict(args, search=term, full=True, cursor=cursor))
    assert host.last == f"fx {track} {fx} 2 32 f{'0'*16} options {term.encode().hex()}"
    for full in (True, False):
        host.data = dict(total=0)
        empty = invoke(host, "marine_fx_list", dict(args, search=term, full=full))
        assert empty["total"] == 0 and "omit search" in empty["next_step"] and "error" not in empty
        host.data = dict(total=0)
        assert "next_step" not in invoke(host, "marine_fx_list", args)
        host.data = dict(total=1)
        assert "next_step" not in invoke(host, "marine_fx_list", dict(args, search=term))

    class ShortApply:
        def __init__(self):
            self.states = [{"state": "running"}, {"state": "applied", "verified": []}]

        def query(self, command):
            assert command == "status short-key"
            return self.states.pop(0)

    settled = _settle_short_apply(ShortApply(), {"state": "running"}, "short-key")
    assert settled["state"] == "applied"


def check_plan_receipts():
    p, q = "plan_" + "a"*32, "plan_" + "b"*32
    key = "original"

    class Reply:
        def query(self, command, ref=None):
            self.commands.append(command)
            return self.data.copy()

    host = Reply()
    host.commands = []
    host.data = dict(state="previewed", plan_id=p, project_ref=project, changes=[], writes_performed=0)
    for full in (False, True):
        preview = invoke(host, "marine_changes_preview", dict(project_ref=project, operations=[], full=full))
        assert preview["plan_id"] == p

    readback = [dict(op="track.rename", track_ref=track, name="小鼓")]
    old = dict(state="applied", verified=readback, writes_performed=1)
    for tool, args in (("marine_changes_apply", dict(plan_id=p, idempotency_key=key)),
                       ("marine_changes_status", dict(idempotency_key=key))):
        # Freeze one host reply, including all three bounded polls for a long-running apply.
        for raw in (dict(state="awaiting_confirmation", writes_performed=0), dict(state="running"), old):
            host.data = dict(raw, project_ref=project, idempotency_key=key, plan_id=p)
            short = invoke(host, tool, args)
            detail = invoke(host, tool, dict(args, full=True))
            assert short["state"] == detail["state"] == raw["state"]
            assert short.get("plan_id") == detail["plan_id"] == p
            assert detail == host.data and "idempotency_key" not in short and "project_ref" not in short
            if raw is old:
                assert short["verified"] == readback and short["writes_performed"] == 1

        for raw in (old, dict(error="HOST_BUSY"), dict(error="UNKNOWN_REQUEST", state="not_found"),
                    dict(error="TEST_PARTIAL", state="partial", plan_id=p, remaining_steps=[1])):
            host.data = raw
            for full in (False, True):
                view = invoke(host, tool, dict(args, full=full))
                if full and raw is old:
                    assert view == old
                receipt = _error_next_step(view)
                assert raw.items() <= receipt.items()
                assert receipt.get("plan_id") == raw.get("plan_id")
                assert receipt.get("writes_performed") == raw.get("writes_performed")
                hint = receipt["next_step"]
                assert "Do not replay" in hint and "original key" in hint
                assert hint.index("marine_changes_status") < hint.index("plan_id") < hint.index("affected")

    # Losing Q's conflict cannot turn the historical success for P into evidence for Q.
    host.commands = []
    host.data = dict(error="IDEMPOTENCY_CONFLICT", state="rejected", writes_performed=0)
    conflict = _error_next_step(invoke(host, "marine_changes_apply", dict(plan_id=q, idempotency_key=key)))
    assert host.data.items() <= conflict.items() and "plan_id" not in conflict
    assert "original key" in conflict["next_step"]
    host.data = dict(old, plan_id=p, idempotency_key=key)
    history = invoke(host, "marine_changes_status", dict(idempotency_key=key))
    assert history["plan_id"] == p != q and history["verified"] == readback
    assert host.commands == [f"apply {q} {key}", f"status {key}"]

    # A synthetic mismatched reply must expose its own identity, never echo Q.
    for full in (False, True):
        received = invoke(host, "marine_changes_apply", dict(plan_id=q, idempotency_key=key, full=full))
        assert received["plan_id"] == p and received["verified"] == readback
        assert "Do not replay" in received["next_step"]


def check_wire():
    host = Capture(True)
    long = "海"*85
    rename = dict(op="track.rename", track_ref=track, name=long)
    def preview(ops):
        return invoke(host, "marine_changes_preview", dict(project_ref=project, operations=ops))

    assert (long+"a").encode().hex() in preview([dict(rename, name=long+"a")])["command"]
    for text in (long+"洋", "\0", "\ud800", "😀"*65):
        error = preview([rename, dict(rename, name=text)])
        assert error["error"] == "INVALID_ARGUMENTS" and error["writes_performed"] == 0
        assert error["path"] == ["operations", 1, "name"] and error["max_utf8_bytes"] == 256
    assert invoke(host, "marine_fx_list", dict(project_ref=project,
                  installed={"name_contains": long+"洋"}))["path"] == ["installed", "name_contains"]
    assert len(preview([rename]*29)["command"]) + 33 == 16307
    big = preview([rename]*30)
    assert big["request_bytes"] == 16868 and big["max_request_bytes"] == 16384
    assert big["error"] == "BATCH_TOO_LARGE" and big["writes_performed"] == 0

    # Exercise the real binding and decoder, substituting only the pipe I/O.
    class Pipe(Bridge):
        class Binding:
            def read_text(self, _):
                return "1 " + ("a"*32+" ")*3 + "event"

        def __init__(self, mode):
            super().__init__(ROOT)
            self.file, self.mode, self.calls = self.Binding(), mode, []

        def _exchange(self, pid, addr, message):
            _, verb, _, _, _, offset = message.decode().split()
            self.calls.append(verb)
            part = int(offset)
            if self.mode == "denied":
                return b'{"error":"AUDIO_NOT_AUTHORIZED"}'
            if verb == "clipbin" and self.mode == "old":
                return b'{"error":"BAD_QUERY"}'
            data = dict(project_ref=project, frames=192000, duration_ms=4000, monitor_gain_db=-1.,
                        sample_rate_hz=48000, channels=2)
            if verb == "clip":
                return json.dumps(dict(data, pcm16=pcm[part*192000:(part+1)*192000].hex())).encode()
            data.update(round=1, offset_frames=part*96000, paired_round=1)
            if part:
                data.update({"mixed": dict(paired_round=2), "gap": dict(offset_frames=1),
                             "foreign": dict(project_ref="other"), "wrong": dict(round=2)}.get(self.mode, {}))
            chunk = pcm[part*384000:(part+1)*384000]
            if self.mode == "short":
                chunk = chunk[:-4]
            return b"MPCM1 "+json.dumps(data).encode()+b"\n"+chunk

    pcm = bytes(range(256))*3000
    args = dict(round=1, plan_id="p", idempotency_key="k")
    for mode in ("new", "old"):
        pipe = Pipe(mode)
        data, audio = listen(pipe, args)
        assert pipe.calls == (["clipbin"]*2 if mode == "new" else ["clipbin"]+["clip"]*4)
        assert "pcm16" not in data and base64.b64decode(audio.data)[44:] == pcm
    for mode in ("denied", "mixed", "gap", "foreign", "short", "wrong"):
        pipe = Pipe(mode)
        assert "error" in listen(pipe, args) and "clip" not in pipe.calls
    print("UTF-8 and byte bounds, binary and legacy PCM, mismatched parts and authorization OK")


def check_measurement_summary():
    # Equal display names, distinct identities. A missing source cannot be retried like a timeout.
    refs = ["t_" + "b"*12 + "_" + c*32 for c in "ABCD"]
    args = dict(project_ref=project, track_refs=refs, position="pre_fx", start_ms=0, duration_ms=20)
    ok = dict(track_ref=refs[0], state="measured", valid=True, rms_dbfs=-15)
    silent = dict(track_ref=refs[1], state="silent", valid=True, rms_dbfs=None)
    timeout = dict(track_ref=refs[2], state="read_error", valid=False, reason="READ_TIMEOUT")
    missing = dict(track_ref=refs[3], state="read_error", valid=False, reason="SOURCE_UNAVAILABLE")
    empty = [dict(track_ref=t, state="unavailable", valid=False, reason="NO_MEDIA_IN_WINDOW") for t in refs[2:]]

    class Host:
        def query(self, command, ref):
            assert command == f"measure {','.join(refs)} pre_fx 0 20" and ref == project
            return self.data

    host = Host()
    for last, expected, retry in [([timeout, missing], {refs[2]: timeout["reason"], refs[3]: missing["reason"]}, [refs[2]]),
                                  (empty, {}, [])]:
        stems = [ok, silent, *last]
        audio = dict(stems=stems, partial=bool(expected), failed_count=len(expected), retryable_track_refs=retry)
        host.data = dict(project_ref=project, tracks=[dict(name="A", track_ref=t) for t in refs], audio=audio)
        original = json.dumps(host.data)
        for full in (False, True):
            data = invoke(host, "marine_audio_measure", dict(args, full=full))
            assert next(iter(data)) == "audio"
            result = data["audio"]
            assert result.get("failures", {}) == expected and ("failures" in result) == bool(expected)
            assert list(result)[-1] == "stems" and {k: v for k, v in result.items() if k != "failures"} == audio
            assert ("project_ref" in data) == full and json.dumps(host.data) == original
    host.data = {"error": "HOST_BUSY"}
    assert invoke(host, "marine_audio_measure", args) == host.data


def check():
    check_wire()
    check_measurement_summary()
    check_receipts()
    check_plan_receipts()
    docs = "\n".join((ROOT / "docs" / name).read_text("utf8")
                     for name in ("mcp-lab.md", "mcp-primitives.md"))
    for enabled in (False, True):
        tools = catalog_for(enabled)
        host = Capture(enabled)
        info = invoke(host, "marine_project_get", {"full": True})
        assert [t.name for t in tools] == info["capabilities"]
        assert info["writes"] == enabled
        assert [t.name for t in tools if not t.annotations.readOnlyHint] == (
            ["marine_changes_apply"] if enabled else [])
    schemas = {t.name: t.inputSchema for t in tools}
    assert len(schemas) == len(tools)
    for name, schema in schemas.items():
        assert name in docs, name
        Draft202012Validator.check_schema(schema)
        assert schema["properties"]["full"] == {"type": "boolean"}
    tool = next(t for t in tools if t.name == "marine_changes_preview")
    schema = tool.inputSchema
    ops = schema["properties"]["operations"]
    variants = ops["items"]["anyOf"]
    tags = [v["properties"]["op"]["const"] for v in variants]
    assert len(tags) == len(set(tags)) and set(tags) == examples.keys()
    limits = info["limits"]
    assert limits["page"] == 256 and limits["routes_or_fx"] == 512
    assert limits["fx_installed_page"] == limits["fx_param_page"] == 64
    for name, key, default, maximum in (
        ("marine_tracks_list", "tracks_page", 64, 256),
        ("marine_envelope_get", "envelope_page", 128, 256),
        ("marine_timeline_get", "timeline_page", 64, 128),
        ("marine_routing_get", "routing_page", 128, 512),
        ("marine_fx_list", "fx_param_page", 32, 64),
    ):
        page = schemas[name]["properties"]["limit"]
        if name == "marine_fx_list":
            assert page["maximum"] == limits["fx_names_page"] == 512
            assert schemas[name]["anyOf"] == [{"required": ["names_only"]},
                                              {"properties": {"limit": {"maximum": maximum}}}]
            assert limits["fx_display_at"] == 8
        else:
            assert page["maximum"] == maximum
        assert page["minimum"] == 1 and limits[key] == maximum
        if name == "marine_routing_get":
            assert "default" not in page
        else:
            assert page["default"] == default
        description = next(t.description for t in tools if t.name == name)
        assert f"{default}, max {maximum}" in description
    project_help = next(t.description for t in tools if t.name == "marine_project_get")
    assert "file path" in project_help and "dirty" in project_help
    assert ops["maxItems"] == limits["rename_operations"]
    assert schema["$defs"]["notes"]["maxItems"] == limits["midi_notes"]
    assert schema["$defs"]["note_edits"]["maxItems"] == limits["midi_notes"]
    assert schema["$defs"]["bend_edits"]["maxItems"] == limits["midi_cc"]
    assert schema["$defs"]["cc"]["maxItems"] == limits["midi_cc"]
    assert schemas["marine_fx_list"]["properties"]["track_refs"]["maxItems"] == limits["fx_tracks"]
    assert schemas["marine_audio_measure"]["properties"]["duration_ms"]["maximum"] == limits["audio_ms"]
    assert schema["properties"]["scope"]["properties"]["render"]["properties"]["position"]["enum"] == info["render_positions"]
    validator = Draft202012Validator(schema)
    render = dict(start_ms=4000, duration_ms=1000, position="master", recipient="mcp_client")
    scope = dict(max_rounds=0, duration_seconds=30, delivery="compare_only", render=render)
    task = dict(project_ref=project, operations=[], scope=scope)
    validator.validate(task)
    original = invoke(host, tool.name, task)["command"]
    assert original.endswith(" r,master,-,1")
    render["pre_roll_ms"] = 0
    assert invoke(host, tool.name, task)["command"] == original
    render["pre_roll_ms"] = limits["pre_roll_ms"]
    validator.validate(task)
    assert invoke(host, tool.name, task)["command"].endswith(" r,master,-,4000,1")
    for invalid in (4001, -1, .5, False):
        render["pre_roll_ms"] = invalid
        assert not validator.is_valid(task)
    scope["render"] = dict(start_ms=4000, duration_ms=1000, pre_roll_ms=1)
    assert not validator.is_valid(task)
    assert "stop" in _error_next_step({"error": "SOURCE_CHANGED"})["next_step"]

    def request(op, **params):
        return dict(project_ref=project, operations=[dict(op=op, **params)])

    for tag, params in examples.items():
        assert tag in tool.description and tag in docs, tag
        args = request(tag, **params)
        validator.validate(args)
        assert "command" in invoke(host, tool.name, args), tag
        assert not validator.is_valid(request(tag, **params, confirmed=True)), tag

    level = examples["routing.set_send"]
    for db in (-60, -6.25, 0):
        args = request("routing.set_send", **dict(level, gain_db=db))
        validator.validate(args)
        assert invoke(host, tool.name, args)["command"].startswith(f"batch S,{track},{track},1,3,")
    for wrong in (dict(gain_db=-60.01), dict(gain_db=True), dict(gain_db=1), dict(position="pre_fx"),
                  dict(allow_channel_expansion=True), dict(send_midi=False), dict(destination_ref="local_bus")):
        assert not validator.is_valid(request("routing.set_send", **dict(level, **wrong)))
    for key in level:
        assert not validator.is_valid(request("routing.set_send", **{k:v for k,v in level.items() if k != key}))
    for pair in ([2, 3], [1, 3]):
        args = request("routing.set_send", **dict(level, source_channels=pair))
        assert invoke(host, tool.name, args)["error"] == "INVALID_CHANNEL_PAIR"

    for op, parts in (("fx.set_preset", f"preset,{fx},1"), ("fx.copy", f"copy,{fx},{track},1")):
        guard = "s" + "c"*16
        args = request(op, **examples[op], if_state=guard)
        validator.validate(args)
        assert invoke(Capture(True), tool.name, args)["command"] == f"batch {parts},{guard}"
        for field in ("name", "preset", "path", "file", "chunk", "replace", "plugin", "if_state"):
            assert not validator.is_valid(request(op, **examples[op], **{field: "external"}))
    assert not validator.is_valid(request("fx.set_preset", fx_ref=fx, preset_index=-1))
    assert not validator.is_valid(request("fx.copy", source_fx_ref=fx, track_ref=track, position=0))
    installed = request("fx.add", track_ref=track, plugin_ref="v_"+"a"*16)
    validator.validate(installed)
    installed["operations"][0]["plugin"] = "ReaEQ"
    assert not validator.is_valid(installed)
    assert not validator.is_valid(request("fx.add", track_ref=track))
    plug = dict(track_ref="local_keys", plugin_ref="v_"+"a"*16)
    root = "sr_"+"a0"*16
    for sample in (dict(file="tone.wav"), dict(key_start=0), dict(key_end=127),
                   dict(file="底鼓 01.wav"), dict(file="Drums/Kick.wav"),
                   dict(file="鼓组/底鼓/底鼓 01.wav"), dict(file="Kit A/C#4 (短) [02]+.wav"),
                   dict(file="KitB/Kick.wav", if_sha256="ab"*32),
                   dict(file="Hit.wav", root_ref=root),
                   dict(file="鼓 组/Hit.wav", root_ref=root, if_sha256="ab"*32, key_start=64),
                   dict(file="tone-1.wav", key_start=36, key_end=36)):
        validator.validate(request("fx.set_sample", fx_ref=fx, **sample))
        validator.validate(request("fx.add", **plug, sample=sample))
        file = sample["file"].encode("utf8").hex() if "file" in sample else "-"
        fields = f"{file},{sample.get('key_start', '-')},{sample.get('key_end', '-')}"
        if "if_sha256" in sample:
            fields += "," + sample["if_sha256"]
        if "root_ref" in sample:
            fields += "," + sample["root_ref"]
        args = request("fx.set_sample", fx_ref=fx, **sample)
        assert invoke(host, tool.name, args)["command"] == f"batch sample,{fx},{fields}"
        args = request("fx.add", **plug, sample=sample)
        assert invoke(host, tool.name, args)["command"] == f"batch x,{plug['track_ref']},{plug['plugin_ref']},sample,{fields}"
    for name in ("Kick01.wav", "鼓组/Kit A/Kick 01.wav", r"鼓 组\Room 02\底鼓 01.wav",
                 r"Drums\Kit B/C#4 (短) [02]+.wav", "a/"*8+"鼓"*78+"01.wav"):
        assert len(name.encode()) <= 256
        validator.validate(request("fx.set_sample", fx_ref=fx, file=name))
        validator.validate(request("fx.add", **plug, sample=dict(file=name)))
        args = request("item.insert_audio", track_ref=track, file=name, start_ms=250)
        validator.validate(args)
        assert invoke(host, tool.name, args)["command"] == f"batch w,{track},250,{name.encode().hex()}"
    for name in (r"鼓 组\..\底鼓.wav", "/Drums/Kick.wav", r"\\server\share\Kick.wav", "A//Kick.wav",
                 "A/./Kick.wav", "A/../Kick.wav", "A /Kick.wav", "A/ Kick.wav", "A/鼓 .wav",
                 "A/鼓.wav:stream", "Kit/鼓\u202e.wav", "a/"*9+"b.wav", "鼓"*81+".wav",
                 "a.wav\n", "C:/a.wav", "a.WAV", "a.1.wav", root+"|a.wav"):
        assert not validator.is_valid(request("fx.set_sample", fx_ref=fx, file=name))
        assert not validator.is_valid(request("fx.add", **plug, sample=dict(file=name)))
        assert not validator.is_valid(request("item.insert_audio", track_ref=track, file=name, start_ms=0))
    for extra in (dict(root_ref=root), dict(if_sha256="a"*64), dict(key_start=0)):
        assert not validator.is_valid(request("item.insert_audio", **examples["item.insert_audio"], **extra))
    too_long = "aa\\" + "a/"*7 + "鼓"*80 + ".wav"
    error = invoke(host, tool.name, request("item.insert_audio", track_ref=track, file=too_long, start_ms=0))
    assert error["error"] == "INVALID_ARGUMENTS" and error["path"] == ["operations", 0, "file"]
    assert error["writes_performed"] == 0 and error["utf8_bytes"] == 261
    error = invoke(host, tool.name, request("fx.add", **plug, sample=dict(file=too_long)))
    assert error["error"] == "INVALID_ARGUMENTS" and error["path"] == ["operations", 0, "sample", "file"]
    assert error["writes_performed"] == 0 and error["utf8_bytes"] == 261
    batch = request("fx.add", **plug, sample=dict(file="a/"*8+"鼓"*78+"01.wav"))
    batch["operations"] *= 32
    error = invoke(host, tool.name, batch)
    assert error["error"] == "BATCH_TOO_LARGE" and error["request_bytes"] > error["max_request_bytes"] == 16384
    assert error["writes_performed"] == 0
    for bad in ({}, {"file": "../demo.wav"}, {"file": "C:/A.wav"}, {"file":"a.wav\n"},
                {"key_start": False}, {"key_end": 128}, {"key_end": -1},
                {"key_start": 1.5}, {"file": "a.wav", "FILE0": "b.wav"},
                {"if_sha256": "a"*64}, {"key_end": 37, "if_sha256": "a"*64},
                {"root_ref": root}, {"root_ref": root, "key_start": 36},
                {"file": "a.wav", "folder": "Kit"}, {"file": "a.wav", "authorized": True},
                *({"file": "a.wav", "root_ref": v} for v in
                  (None, True, "Kit", "sr_"+"A"*32, "sr_"+"z"*32, root[:-1], root+"a", root+"\n")),
                *({"file": "a.wav", "if_sha256": s} for s in (None, "", "b"*63, "g"*64, "b"*64+"\n"))):
        assert not validator.is_valid(request("fx.set_sample", fx_ref=fx, **bad))
        assert not validator.is_valid(request("fx.add", **plug, sample=bad))
    assert not validator.is_valid(request("fx.add", track_ref=track, plugin="ReaEQ", sample={"file":"a.wav"}))
    for tag in ("item.insert_audio", "project.render", "media.synthesize", "project.save_copy"):
        assert not validator.is_valid(request(tag, **examples[tag], root_ref=root))
    assert not validator.is_valid(request("track.delete", track_ref="local_test"))
    assert schemas["marine_audio_measure"]["properties"]["position"]["enum"] == ["pre_fx"]
    assert not validator.is_valid(request("envelope.clear", **dict(lane,lane="fx",fx_ref=fx,param_ref="k1_"+"b"*16)))
    assert not validator.is_valid(request("fx.set_param", **examples["fx.set_param"], value_display="12 dB"))
    assert not validator.is_valid(request("track.set_gain", track_ref=track, delta_db=0, delta_db_range=[-3, 3]))
    gain_description = schemas["marine_changes_preview"]["properties"]["operations"]["items"]["anyOf"]
    gain_schema = next(v for v in gain_description if v["properties"]["op"]["const"] == "track.set_gain")
    assert "CURRENT fader" in gain_schema["properties"]["delta_db"]["description"]
    fx_schema = next(v for v in gain_description if v["properties"]["op"]["const"] == "fx.set_param")
    assert "value_normalized" in fx_schema["properties"]["value_display"]["description"]
    assert "writable_enum" in fx_schema["properties"]["value_display"]["description"]
    assert "retry_after_ms" in next(t for t in tools if t.name == "marine_changes_status").description
    listing = Draft202012Validator(schemas["marine_fx_list"])
    assert listing.schema["properties"]["limit"]["default"] == 32
    assert not listing.is_valid(dict(project_ref=project, track_refs=[track], limit=1))
    listing.validate(dict(project_ref=project, fx_ref=fx, search="Cutoff", full=True, limit=2))
    for invalid in (dict(track_refs=[track], search="x"), dict(installed={}, search="x"),
                    dict(fx_ref=fx, search="  "), dict(fx_ref=fx, search="x"*129)):
        assert not listing.is_valid(dict(project_ref=project, **invalid))
    assert not validator.is_valid(dict(project_ref=project, operations=[None]))
    cc = [dict(tick=0, controller=64, value=None)]
    validator.validate(request("item.edit", **item, cc=cc))
    assert not validator.is_valid(request("item.insert_midi", **examples["item.insert_midi"], cc=cc))
    bend = examples["item.edit_pitch_bend"]
    point = bend["edits"][0]
    def bends(edits):
        return request("item.edit_pitch_bend", **dict(bend, edits=edits))
    assert ",bend,m" in invoke(host, tool.name, bends([point]))["command"]
    for bad in (dict(point, channel=1), dict(point, ppq=0), dict(point, remove=True), dict(point, tick=1),
                dict(point, bend_ref=""), dict(point, flags=3), dict(point, insert=True), dict(value14=8192),
                *(dict(point, value14=v) for v in (-1, 16384, 8192.1, True, None, "1"))):
        assert not validator.is_valid(bends([bad])), bad
    assert not validator.is_valid(bends([]))
    add_bend = dict(insert=True, ppq=7, channel=2, value14=8193, shape="linear")
    onset = dict(tick=0, channel=16, value14=0, shape="hold")
    def born(*points, **opts):
        return request("item.insert_midi", **dict(examples["item.insert_midi"], pitch_bend=list(points), **opts))
    for args in [bends([add_bend]), bends([point, add_bend]), born(onset)]:
        validator.validate(args)
        assert ",pb," in invoke(host, tool.name, args)["command"]
    for invalid in (dict(insert=False), dict(insert=1), dict(ppq=-1), dict(ppq=2**53), dict(ppq=7.5),
                    dict(tick=0), dict(bend_ref=point["bend_ref"]), dict(tension=.25), dict(shape="bezier"),
                    dict(shape=1), dict(channel=0), dict(channel=17), dict(value14=16384), dict(selected=True)):
        assert not validator.is_valid(bends([dict(add_bend, **invalid)]))
    for field in add_bend:
        assert not validator.is_valid(bends([{k: v for k, v in add_bend.items() if k != field}]))
    for invalid in (dict(ppq=0), dict(tick=-1), dict(insert=True), dict(tick=True), dict(shape="smooth"),
                    dict(tension=0), dict(flags=0), dict(channel=17), dict(value14=-1), dict(value14=False)):
        assert not validator.is_valid(born(dict(onset, **invalid)))
    assert not validator.is_valid(born()) and not validator.is_valid(born(onset, notes=[]))
    assert not validator.is_valid(request("item.edit", **item, pitch_bend=[onset]))
    assert not validator.is_valid(request("item.replace_midi", **item, notes=notes, pitch_bend=[onset]))
    many = born(*([onset]*4095), cc=[dict(cc[0], value=2)])
    assert "command" in invoke(host, tool.name, many)
    many["operations"].extend(bends([point])["operations"])
    assert invoke(host, tool.name, many)["error"] == "CC_BATCH_TOO_LARGE"
    stale = invoke(host, tool.name, bends([dict(point, bend_ref="b"+"2"*16+"_"+"0"*34)]))
    assert stale["error"] == "STALE_BEND" and stale["writes_performed"] == 0
    current = examples["item.edit_notes"]
    target = dict(note_ref=current["edits"][0]["note_ref"])
    remove = dict(**target, remove=True)
    add = dict(insert=True, **notes[0], channel=16, muted=True, selected=False)
    change = dict(**target, channel=1, selected=True)
    def local(edits):
        return request("item.edit_notes", **dict(current, edits=edits))
    validator.validate(local([add, change]))
    validator.validate(local([remove]))
    for edits in ([], [target], [dict(**target, remove=False)], [dict(remove, pitch=5)],
                  [dict(**target, velocity=0)], [dict(add, duration=0)], [dict(add, channel=17)],
                  [dict(change, selected=1)], [dict(change, selected=None)], [dict(change, channel=0)],
                  [dict(add, insert=False)], [dict(add, **target)], [dict(tick=0, insert=True)],
                  [dict(**target, start_ppq=0)], [dict(velocity=70)], [dict(**target, velocity=True)]):
        assert not validator.is_valid(local(edits)), edits
    assert not validator.is_valid(request("item.replace_midi", **item, notes=[dict(notes[0], channel=2, muted=True)]))
    assert not validator.is_valid(request("item.edit", **current))
    assert "command" in invoke(host, tool.name, local([add, change]))
    assert invoke(host, tool.name, local([remove]))["command"].startswith("batch e,")
    stale = invoke(host, tool.name, local([dict(change, note_ref="n"+"2"*16+"_00000000003c")]))
    assert stale["error"] == "STALE_NOTE" and stale["writes_performed"] == 0
    listing = Draft202012Validator(schemas["marine_timeline_get"])
    detail = dict(project_ref=project, view="notes", item_ref=item["item_ref"], note_refs=True)
    listing.validate(detail)
    assert not listing.is_valid(dict(detail, note_refs=1))
    assert invoke(host, "marine_timeline_get", dict(detail, view="cc"))["error"] == "BAD_TARGETS"
    many = request("item.insert_midi", **dict(examples["item.insert_midi"], notes=notes * 8192))
    many["operations"].extend(local([change])["operations"])
    assert invoke(host, tool.name, many)["error"] == "MIDI_BATCH_TOO_LARGE"
    oversized = invoke(host, tool.name, local([change] * 8192))
    assert oversized["error"] == "BATCH_TOO_LARGE" and oversized["max_request_bytes"] == 262144
    assert not validator.is_valid(request("tempo.write", tempo_version="c"*16,
                                          points=[dict(tick=0, tempo_bpm=95, numerator=3)]))
    apply = Draft202012Validator(schemas["marine_changes_apply"])
    for opts in ({}, {"full": True}, {"full": False}):
        args = dict(plan_id="plan_"+"0"*32, idempotency_key="check", stop=True, **opts)
        apply.validate(args)
        assert not apply.is_valid(dict(args, select_round=0))
    assert not apply.is_valid(dict(args, full=1))
    sizes = {k: len(json.dumps(v, separators=(",", ":")).encode()) for k, v in schemas.items()}
    print(f"{len(tags)} operations, {len(tools)} tools. Compact schema bytes: "
          f"preview {sizes[tool.name]}, total {sum(sizes.values())}")


if __name__ == "__main__":
    check()
