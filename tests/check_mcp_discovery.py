"""Real local SDK and stdio service with a project/preview-only test double."""
import asyncio
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator as Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from check_mcp_contract import ROOT, examples, project, track
import server

GET = "marine_project_get"
PREVIEW = "marine_changes_preview"


class Inspect:
    def __init__(self, profile):
        assert profile == ROOT
        self.lost_reply = None

    def query(self, command, ref=None):
        if command == "project":
            return dict(project_ref=project, revision="r7", read_only=True)
        assert command.startswith(("batch ", "batch_env ")) and ref == project
        if self.lost_reply:
            return {"error": self.lost_reply}
        if ",bend," in command:
            return {"error": "ITEM_CHANGED"}
        return dict(state="previewed", preview_only=True, writes_performed=0, wire=command)


def op(tag, **updates):
    return dict(op=tag, **examples[tag]) | updates


def plan(*steps, **options):
    return dict(project_ref=project, operations=list(steps), **options)


async def exercise(light):
    args = ["-B", str(Path(__file__).resolve()), "serve"]
    params = StdioServerParameters(command=sys.executable, args=args + (["--on-demand"] if light else []))
    sent = []
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(tool, args, error=None):
            raw = await client.call_tool(tool, args)
            data = raw.structuredContent
            assert raw.isError == bool(error) and data.get("error") == error, (tool, error, data)
            assert data == json.loads(raw.content[0].text)
            if tool == PREVIEW:
                assert data["writes_performed"] == 0 and "plan_id" not in data
                assert data["state"] == ("rejected" if error else "previewed")
                if not error:
                    sent.append(data["wire"])
            return data

        rename = op("track.rename", name="never_echo_私有")
        await call(PREVIEW, plan(rename))  # no prior lookup or explicit listing
        root = "sr_" + "ab"*16
        selected = op("fx.set_sample", file="鼓 组/Hit.wav", root_ref=root)
        initial = dict(op="fx.add", track_ref=track, plugin_ref="v_"+"1"*16,
                       sample=dict(file="Hit.wav", root_ref=root, if_sha256="1"*64))
        assert (await call(PREVIEW, plan(initial, selected)))["wire"].count("," + root) == 2
        tools = {t.name: t.inputSchema for t in (await client.list_tools()).tools}
        assert len(tools) == 8
        visible = Validator(tools[PREVIEW])
        items = visible.schema["properties"]["operations"]["items"]
        if light:
            assert set(items["properties"]) == {"op"} and "anyOf" not in items
            assert set(items["properties"]["op"]["enum"]) == set(examples)
            assert "pre_roll_ms" not in str(visible.schema)
        else:
            assert len(items["anyOf"]) == len(examples)
        single = await call(GET, dict(definitions=["track.rename"]))
        assert single["writes"] is False and list(single["definitions"]) == ["track.rename"]
        assert set(single["definitions"]["track.rename"]["$defs"]) == {"target", "track"}
        bend = dict(insert=True, ppq=120, value14=8250, channel=1, shape="linear")
        midi = op("item.insert_midi", pitch_bend=[dict(tick=120, value14=8250, channel=1, shape="linear")])
        mix = plan(rename, midi, op("track.set_gain"), op("track.rename", track_ref=track[:-32]+"B"*32))
        visible.validate(mix)
        await call(PREVIEW, mix)
        for bad in ([], None, False, [None], "scope", ["scope", "scope"], ["track.rename", "unknown"]):
            refused = await call(GET, dict(definitions=bad), "INVALID_ARGUMENTS")
            assert "project_ref" not in refused and "definitions" not in refused
        all_names = ["scope", *reversed(examples)]
        info = await call(GET, dict(definitions=all_names, full=True))
        defs = info["definitions"]
        assert set(defs) == set(all_names) and not info["writes"]
        assert defs["track.rename"] == single["definitions"]["track.rename"]
        assert "definitions" not in await call(GET, {})
        for name in examples:
            visible.validate(plan(op(name)))
            schema = Validator(defs[name])
            schema.validate(op(name))
            assert all(not schema.is_valid(x) for x in [None, 1, [], op(name, confirmed=True)])
        cc = [dict(tick=0, controller=11, value=None)]
        assert Validator(defs["item.edit"]).is_valid(op("item.edit", cc=cc))
        assert not Validator(defs["item.insert_midi"]).is_valid(dict(midi, cc=cc))
        # All three ways of writing a phrase can audition without expanding
        # protocol defaults. Only the user can allow a later write.
        assert "midi.audition_insert" in defs["item.insert_midi"]["description"]
        assert "item.insert_midi" in defs["scope"]["description"]
        tap = dict(position="master", start_ms=0, duration_ms=350)
        for change in (midi, op("item.replace_midi"), op("item.edit_notes")):
            trial = plan(change, scope=dict(render=tap))
            visible.validate(trial)
            receipt = await call(PREVIEW, trial)
            assert receipt["wire"].startswith("batch q,1,120,0,0,350 r,master,-,0 ")
        refused = await call(PREVIEW, plan(midi, scope=dict(render=dict(start_ms=0, duration_ms=350))),
                             "INVALID_ARGUMENTS")
        assert refused["path"] == ["scope", "render", "position"]
        zero = dict(render=tap, max_rounds=0)
        refused = await call(PREVIEW, plan(midi, scope=zero), "INVALID_ARGUMENTS")
        assert refused["path"] == ["scope", "max_rounds"]
        sampler = dict(op="fx.add", track_ref=track, plugin_ref="v_"+"1"*16, sample={"file": "tone.wav"})
        nested = dict(sampler, sample={"file": "鼓 组/Kit B/底鼓 01.wav"})
        replacement = op("fx.set_sample", file=r"鼓 组\Kit A\底鼓 01.wav", if_sha256="a"*64)
        for step in (nested, replacement, initial, selected):
            visible.validate(plan(step))
            Validator(defs[step["op"]]).validate(step)
        await call(PREVIEW, plan(rename, nested, replacement))
        for step in (midi, op("item.edit_pitch_bend", edits=[bend]), sampler, op("fx.copy", if_state="s"+"2"*16)):
            visible.validate(plan(step))
            Validator(defs[step["op"]]).validate(step)
        scope = dict(delivery="compare_only", max_rounds=0, duration_seconds=10,
                     render=dict(position="master", start_ms=0, duration_ms=40))
        Validator(defs["scope"]).validate(scope)
        visible.validate(plan(scope=scope))
        await call(PREVIEW, plan(scope=scope))
        changed = await call(PREVIEW, plan(op("item.edit_pitch_bend")), "ITEM_CHANGED")
        assert all(s in changed["next_step"] for s in ("pitch_bend", "item_version", "bend_snapshot", "bend_ref"))
        edited = op("item.edit_pitch_bend")
        point = op("envelope.write")["points"][0]
        for step, path in [
            (op("item.edit_pitch_bend", edits=edited["edits"]+[dict(bend, value14=16384)]),
             ["edits", 1, "value14"]),
            (op("envelope.write", points=[point, dict(point, time_ms=30, confirmed=True)]),
             ["points", 1, "confirmed"]),
            (op("track.set_gain", gain_db=-2), ["gain_db"]),
            (op("fx.set_sample", key_start=128), ["key_start"]),
            (dict(sampler, sample={"file": "Kit/../other.wav"}), ["sample", "file"]),
            (op("fx.set_sample", file=r"Kit\..\other.wav"), ["file"]),
            (dict(sampler, sample={"if_sha256": "c"*64}), ["sample", "if_sha256"]),
            (op("fx.set_sample", if_sha256="a"*63), ["if_sha256"]),
            (op("fx.set_sample", root_ref="Kit"), ["root_ref"]),
            (dict(sampler, sample={"root_ref": root}), ["sample", "root_ref"]),
            (dict(sampler, sample={"file": "a.wav", "folder": "Kit"}), ["sample", "folder"]),
            (op("item.insert_audio", root_ref=root), ["root_ref"]),
            (op("project.render", root_ref=root), ["root_ref"]),
            (op("fx.set_preset", preset_index=-1), ["preset_index"]),
        ]:
            result = await call(PREVIEW, plan(rename, step), "INVALID_ARGUMENTS")
            assert result["path"] == ["operations", 1, *path]
            assert all(s in result["next_step"] for s in (GET, "definitions", step["op"]))
            assert "never_echo" not in str(result) and track not in str(result)
    return sent


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        server.Bridge = Inspect
        asyncio.run(server.run(ROOT, "--on-demand" in sys.argv))
    else:
        bridge = Inspect(ROOT)
        for code in ("NOT_BOUND", "BINDING_CHANGED", "HOST_BUSY", "HOST_UNAVAILABLE", "INVALID_RESPONSE"):
            bridge.lost_reply = code
            data = server._error_next_step(server.invoke(bridge, PREVIEW, plan(op("track.rename"))))
            assert data["error"] == code and data["state"] == "unknown" and data["preview_only"]
            assert "key" not in data["next_step"] and "writes_performed" not in data
        legacy = asyncio.run(exercise(False))
        light = asyncio.run(exercise(True))
        assert legacy == light and len(light) == 5 + 3
        print(len(examples), "operation schemas + scope, both listings and identical preview commands OK")
