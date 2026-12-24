"""Offline consistency checks for the schema an agent sees and the requests REAPER gets."""
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/mcp"))
from server import catalog_for, invoke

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


def check():
    docs = "\n".join((ROOT / "docs" / name).read_text("utf8")
                     for name in ("mcp-lab.md", "mcp-primitives.md"))
    for enabled in (False, True):
        tools = catalog_for(enabled)
        host = Capture(enabled)
        info = invoke(host, "marine_project_get", {})
        assert [t.name for t in tools] == info["capabilities"]
        assert info["writes"] == enabled
        assert [t.name for t in tools if not t.annotations.readOnlyHint] == (
            ["marine_changes_apply"] if enabled else [])
    schemas = {t.name: t.inputSchema for t in tools}
    assert len(schemas) == len(tools)
    for name, schema in schemas.items():
        assert name in docs, name
        Draft202012Validator.check_schema(schema)
    tool = next(t for t in tools if t.name == "marine_changes_preview")
    schema = tool.inputSchema
    ops = schema["properties"]["operations"]
    variants = ops["items"]["anyOf"]
    tags = [v["properties"]["op"]["const"] for v in variants]
    assert len(tags) == len(set(tags)) and set(tags) == examples.keys()
    limits = info["limits"]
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
    assert not Draft202012Validator(schemas["marine_fx_list"]).is_valid(dict(
        project_ref=project, track_refs=[track], limit=1))
    assert not validator.is_valid(dict(project_ref=project, operations=[None]))
    cc = [dict(tick=0, controller=64, value=None)]
    validator.validate(request("item.edit", **item, cc=cc))
    assert not validator.is_valid(request("item.insert_midi", **examples["item.insert_midi"], cc=cc))
    assert not validator.is_valid(request("tempo.write", tempo_version="c"*16,
                                          points=[dict(tick=0, tempo_bpm=95, numerator=3)]))
    assert not Draft202012Validator(schemas["marine_changes_apply"]).is_valid(dict(
        plan_id="plan_"+"0"*32, idempotency_key="check", select_round=0, stop=True))
    sizes = {k: len(json.dumps(v, separators=(",", ":")).encode()) for k, v in schemas.items()}
    print(f"{len(tags)} operations, {len(tools)} tools. Compact schema bytes: "
          f"preview {sizes[tool.name]}, total {sum(sizes.values())}")


if __name__ == "__main__":
    check()
