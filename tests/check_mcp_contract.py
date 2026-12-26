"""Offline consistency checks for the schema an agent sees and the requests REAPER gets."""
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/mcp"))
from server import catalog_for, invoke, _error_next_step, _settle_short_apply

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
    "track.set_gain": dict(track_ref=track, delta_db=-3),
    "routing.add_send": dict(source_ref=track, destination_ref="local_bus",
                             source_channels=[1, 2], destination_channels=[3, 4]),
    "fx.add": dict(track_ref=track, plugin="ReaEQ"),
    "fx.set_bypass": dict(fx_ref=fx, bypassed=True),
    "fx.set_param": dict(fx_ref=fx, param_ref="k1_"+"c"*16, value_normalized=.5),
    "item.insert_audio": dict(track_ref=track, file="kick.wav", start_ms=0),
    "item.insert_midi": dict(track_ref=track, start_tick=0, length_ticks=960, name="Keys", notes=notes),
    "item.replace_midi": dict(**item, notes=notes),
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
        ("STALE_FX", "fx_ref"), ("STALE_PARAM", "param_ref"), ("STALE_REGION", "view=markers"),
        ("REGION_CHANGED", "view=markers"), ("TEMPO_CHANGED", "tempo_version"), ("PLAN_CHANGED", "preview"),
    ):
        original = dict(error=code, state="rejected", operation_index=3, writes_performed=0)
        result = _error_next_step(original)
        assert key in result["next_step"] and "next_step" not in original
        assert result == dict(original, next_step=result["next_step"])
        supplied = dict(original, next_step="Specific host guidance")
        assert _error_next_step(supplied)["next_step"] == "Specific host guidance"
    for code in ("ITEM_CHANGED", "ITEM_OVERLAP", "DUPLICATE_OPERATION"):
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


def check():
    check_receipts()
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
        assert page["minimum"] == 1 and page["maximum"] == limits[key] == maximum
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
    assert schema["$defs"]["cc"]["maxItems"] == limits["midi_cc"]
    assert schemas["marine_fx_list"]["properties"]["track_refs"]["maxItems"] == limits["fx_tracks"]
    assert schemas["marine_audio_measure"]["properties"]["duration_ms"]["maximum"] == limits["audio_ms"]
    assert schema["properties"]["scope"]["properties"]["render"]["properties"]["position"]["enum"] == info["render_positions"]
    validator = Draft202012Validator(schema)

    def request(op, **params):
        return dict(project_ref=project, operations=[dict(op=op, **params)])

    for tag, params in examples.items():
        assert tag in tool.description and tag in docs, tag
        args = request(tag, **params)
        validator.validate(args)
        assert "command" in invoke(host, tool.name, args), tag
        assert not validator.is_valid(request(tag, **params, confirmed=True)), tag

    installed = request("fx.add", track_ref=track, plugin_ref="v_"+"a"*16)
    validator.validate(installed)
    installed["operations"][0]["plugin"] = "ReaEQ"
    assert not validator.is_valid(installed)
    assert not validator.is_valid(request("fx.add", track_ref=track))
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
