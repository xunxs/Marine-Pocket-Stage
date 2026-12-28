"""Offline source selection through the real stdio SDK, with an in-memory bridge."""
import asyncio
import json
from pathlib import Path
import sys
from unittest.mock import Mock

from jsonschema import Draft202012Validator as Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from check_mcp_contract import ROOT, project, track
from check_mcp_listen_once import REQUEST, TAP, TestHost
import server

PREVIEW = server.PREVIEW
MEASURE = "marine_audio_measure"
SCOPE = dict(max_rounds=1, duration_seconds=60, delivery="compare_only")
GAIN = dict(op="track.set_gain", track_ref=track, delta_db_range=[-1, 1])
TARGETS = [dict(stem="Bus", position="post_fader", track_ref=track), dict(stem="All", position="master")]
OTHER = track[:-1] + "C"
METER = dict(project_ref=project, track_refs=[track, OTHER], position="pre_fx", start_ms=30, duration_ms=60)


def cases(source):
    choice = {} if not source else dict(source=source)
    suffix = {None: "", "project": ",p", "in_mix": ",b"}[source]
    base = dict(project_ref=project)
    render = dict(op="project.render", **choice)
    yield PREVIEW, dict(base, listen=dict(TAP, recipient="mcp_client", **choice)), (
        f"audition q,0,120,0,300,2250{suffix} r,master,-,100,1")
    tap = dict(position="post_fx", track_ref=track, start_ms=0, duration_ms=90, **choice)
    yield PREVIEW, dict(base, operations=[GAIN], scope=dict(SCOPE, render=tap)), (
        f"batch q,1,60,0,0,90{suffix} r,post_fx,{track},0 g,{track},bff0000000000000,3ff0000000000000")
    yield PREVIEW, dict(base, operations=[dict(render, stem="Mix")]), f"batch y,render,Mix,master,-,0,0{suffix}"
    yield PREVIEW, dict(base, operations=[dict(render, targets=TARGETS, start_ms=20, duration_ms=100)]), (
        f"batch y,stems,20,100,Bus,post_fader,{track},All,master,-{suffix}")
    if source != "in_mix":
        yield MEASURE, dict(METER, **choice), f"measure {track},{OTHER} pre_fx 30 60" + (" p" if source else "")


def receipt(name, args, source):
    field = {} if not source else dict(source=source)
    if name == MEASURE:
        audio = dict(partial=True, failed_count=1, retryable_track_refs=[OTHER], stems=[
            dict(track_ref=track, state="measured"), dict(track_ref=OTHER, state="read_error", reason="READ_TIMEOUT")])
        return dict(window=field, audio=dict(audio, **field))
    result = dict(state="previewed", plan_id=REQUEST["plan_id"], writes_performed=0, window=field,
                  confirmation="required" if source == "in_mix" else "automatic")
    if "scope" in args or "listen" in args:
        result.update(scope=dict(render=field.copy()))
    else:
        result.update(changes=[dict(op="project.render", **field)])
    return result


class Host(TestHost):
    def query(self, cmd, ref=None):
        if cmd == "project":
            return dict(super().query(cmd), auto_approve=True)
        if cmd.startswith(("batch ", "audition ", "measure ")):
            assert ref == project
            for source in (None, "project", "in_mix"):
                for name, args, wire in cases(source):
                    if wire == cmd:
                        return receipt(name, args, source)
            raise AssertionError(cmd)
        row = super().query(cmd, ref)
        if cmd.startswith("cliponce "):
            row["source"] = "in_mix"
        if "audio" in row:
            row["audio"] = dict(row["audio"], source="in_mix")
        if "scope" in row:
            row["scope"] = dict(row["scope"], render=dict(row["scope"]["render"], source="in_mix"))
        return row


def refusals():
    for source in (None, "", "private,secret", False, 1, [], {}):
        yield PREVIEW, dict(project_ref=project, listen=dict(TAP, source=source))
        yield PREVIEW, dict(project_ref=project, operations=[dict(op="project.render", stem="Mix", source=source)])
        yield MEASURE, dict(METER, source=source)
    yield MEASURE, dict(METER, source="in_mix")
    yield PREVIEW, dict(project_ref=project, operations=[GAIN], scope=dict(
        SCOPE, render=dict(start_ms=0, duration_ms=60, source="project")))
    yield PREVIEW, dict(project_ref=project, operations=[dict(op="project.render", targets=[
        dict(TARGETS[0], source="project"), TARGETS[1]])])
    yield PREVIEW, dict(project_ref=project, operations=[dict(op="project.save_copy", stem="Mix", source="project")])
    yield PREVIEW, dict(project_ref=project, listen=TAP, source="in_mix")
    yield "marine_audio_listen", dict(REQUEST, round=0, source="in_mix")


async def sdk(light):
    params = StdioServerParameters(command=sys.executable, args=[
        "-B", "-X", "utf8", str(Path(__file__).resolve()), "serve"] + (["light"] if light else []))
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(name, args, error=False, clip=False):
            response = await client.call_tool(name, args)
            data = response.structuredContent
            assert data == json.loads(response.content[0].text)
            assert response.isError == error and len(response.content) == 1 + int(clip), data
            return data

        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert len(tools) == 11 and tools[MEASURE].inputSchema["properties"]["source"]["const"] == "project"
        info = await call("marine_project_get", dict(definitions=["listen", "scope", "project.render"]))
        assert info["auto_approve"] and not info["confirmation_required"]
        defs = info["definitions"]
        for schema in (defs["listen"], defs["scope"]["properties"]["render"], defs["project.render"]):
            field = schema["properties"]["source"]
            assert field["enum"] == ["project", "in_mix"] and "default" not in field
            assert all(word in field["description"] for word in ("AUTO", "alignment", "matching"))
        for source in ("in_mix", "project", None):
            for name, args, wire in cases(source):
                Validator(tools[name].inputSchema).validate(args)
                for full in (False, True):
                    data = await call(name, dict(args, full=full))
                    assert data["window"] == ({"source": source} if source else {}), wire
                    if name == MEASURE:
                        audio = data["audio"]
                        assert audio.get("source") == source and audio["failures"] == {OTHER: "READ_TIMEOUT"}
                        assert audio["retryable_track_refs"] == [OTHER] and audio["partial"]
                    elif source == "in_mix":
                        assert data["confirmation"] == "required"
        for name, args in refusals():
            data = await call(name, args, error=True)
            assert data["error"] == "INVALID_ARGUMENTS" and "private" not in json.dumps(data)
            if name == MEASURE:
                assert "listen" in data["next_step"]
        # An AUTO project can still return awaiting_confirmation for a B plan.
        await call(PREVIEW, next(cases("in_mix"))[1])
        closed = await call("marine_changes_apply", REQUEST, clip=True)
        assert closed["state"] == "compared" and closed["audio"]["source"] == "in_mix"


def guards():
    for name, args in refusals():
        host = Mock()
        assert server.invoke(host, name, args)["error"] == "INVALID_ARGUMENTS"
        host.query.assert_not_called()
    for source in ("project", "in_mix"):
        for name, args, wire in cases(source):
            for bad in ("missing", "conflict", "wrong_window", "old_host", "automatic"):
                row = receipt(name, args, source)
                if bad == "missing":
                    row = receipt(name, args, None)
                elif bad == "old_host":
                    row = dict(error="BAD_QUERY")
                elif bad == "conflict":
                    second = row.get("audio") or row.get("scope", {}).get("render") or row["changes"][0]
                    second["source"] = "project" if source == "in_mix" else "in_mix"
                elif bad == "wrong_window":
                    row["window"]["source"] = "private"
                elif source == "in_mix":
                    row["confirmation"] = "automatic"
                else:
                    continue
                host = Mock()
                host.query.return_value = row
                data = server.invoke(host, name, args)
                host.query.assert_called_once_with(wire, project)
                assert data["error"] == ("BAD_QUERY" if bad == "old_host" else "INVALID_RESPONSE")
                assert "plan_id" not in data and "private" not in json.dumps(data) and "source" in data["next_step"]
    for code, word in (("DECK_COMPARE_ACTIVE", "in_mix"), ("DECK_COMPARE_REQUIRED", "Never substitute"),
                       ("DECK_MONITOR_ACTIVE", "DRY"), ("DECK_LOOP_ACTIVE", "loop"),
                       ("DECK_RESTORE_PENDING", "restoration"), ("DECK_SOURCE_UNAVAILABLE", "source"),
                       ("SOURCE_CHANGED", "A/B")):
        assert word in server._error_next_step({"error": code})["next_step"]
    host = Mock()
    host.query.side_effect = lambda *a: {"error": "DECK_COMPARE_ACTIVE"}
    assert "listen" in server.invoke(host, MEASURE, METER)["next_step"]
    for op in ("project.save_first", "project.save_copy"):
        data = server.invoke(host, PREVIEW, dict(project_ref=project, operations=[dict(op=op, stem="Copy")]))
        assert "do not accept source" in data["next_step"] and "in_mix" not in data["next_step"]
    for key in ("window", "changes"):
        _, args, wire = list(cases("project"))[2]
        row = receipt(PREVIEW, args, "project")
        row.pop(key)
        host = Mock()
        host.query.return_value = row
        assert server.invoke(host, PREVIEW, args) == row
        host.query.assert_called_once_with(wire, project)
    assert "source" not in server._compact_verified(dict(op="track.set_gain", source="private"))
    assert "source" not in server._compact_verified(dict(op="project.render", source="private"))
    assert server._compact_verified(dict(op="project.render", source="in_mix"))["source"] == "in_mix"


def approved_rounds():
    # Follow-up rounds use the same approval and carry only the original plan, key and round.
    for source in ("project", "in_mix"):
        for n in (0, 2):
            host = Mock()
            host.query.return_value = dict(project_ref=project, source=source, paired_round=2, round=n,
                offset_frames=0, sample_rate_hz=48000, channels=2, frames=960, duration_ms=20,
                position="master", start_ms=0, monitor_gain_db=0, pcm16=bytes(960*4))
            data, wav = server.invoke(host, "marine_audio_listen", dict(REQUEST, round=n))
            host.query.assert_called_once_with(f"clipbin {REQUEST['plan_id']} listen1 {n} 0")
            assert data["source"] == source and data["paired_round"] == 2 and wav.mimeType == "audio/wav"


async def delivery():
    for fault in ("audio", "missing", "clip", "part", "closed", "invalid", "local"):
        host = Host()
        ready = host.query("status listen1")
        if fault == "audio":
            ready["audio"]["source"] = "project"
        if fault == "missing":
            ready["scope"]["render"].pop("source")
        if fault == "local":
            ready["scope"]["render"]["recipient"] = "local"
        original = host.query

        def query(cmd):
            row = original(cmd)
            if cmd.startswith("cliponce "):
                if fault == "clip" or (fault == "part" and cmd.endswith(" 1")):
                    row["source"] = "project"
                if fault == "invalid":
                    row["source"] = "private"
            if fault == "closed" and cmd.startswith("select "):
                row["audio"].pop("source")
            return row

        host.query = query
        data = await server._deliver_listen(host, REQUEST, ready)
        assert isinstance(data, dict)
        if fault == "local":
            assert data["state"] == "authorized" and data["audio"]["source"] == "in_mix"
        else:
            assert data["error"] in ("INVALID_RESPONSE", "INCOMPLETE_AUDIO") and "private" not in json.dumps(data)
        assert host.done == (fault == "closed")


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        server.Bridge = Host
        asyncio.run(server.run(ROOT, on_demand="light" in sys.argv))
    else:
        guards()
        approved_rounds()
        asyncio.run(delivery())
        for light in (False, True):
            asyncio.run(sdk(light))
        print("PASS audition source wire, catalogs, approval, evidence, delivery and refusals")
