"""Probe reads with SDK result objects. No profile, server or REAPER required."""
import asyncio
from pathlib import Path
import sys
from unittest.mock import AsyncMock, call

from mcp.types import CallToolResult

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
from probe import pages, read


def reply(data, error=False):
    return CallToolResult(content=[], structuredContent=data, isError=error)


async def check():
    client = AsyncMock()
    client.call_tool.return_value = reply(dict(project_ref="p_" + "a"*32, revision="r7"))
    project = await read(client, "marine_project_get")
    client.call_tool.assert_awaited_once_with("marine_project_get", {})
    client.call_tool.reset_mock()
    query = "marine_timeline_get"
    for binding, extra in (
        (project["project_ref"], {}), (None, {}), ({}, {}),
        (dict(project_ref=project["project_ref"]), {}), (dict(revision="r7"), {}),
        (dict(project, project_ref=42), {}), (dict(project, project_ref=""), {}),
        (dict(project, revision="  "), {}), (dict(project, revision=7), {}),
        (project, dict(project_ref=project["project_ref"])), (project, dict(revision="r7")),
        (None, dict(project_ref=project["project_ref"])),
    ):
        args = () if binding is None else (binding,)
        options = dict(view="items", full=True, **extra)
        for helper in (read, pages):
            try:
                result = helper(client, query, *args, **options)
                await (result if helper is read else anext(result))
            except ValueError as exc:
                assert all(s in str(exc) for s in ("marine_project_get", 'p["project_ref"] with p', "revision")), exc
            else:
                raise AssertionError("Accepted an invalid project binding")
            client.call_tool.assert_not_awaited()

    options = dict(view="items", full=True, limit=1)
    first = reply(dict(project, items=[{"name": "A"}], next_cursor="opaque"))
    end = reply(dict(project, items=[{"name": "B"}]))
    client.call_tool.side_effect = [first, end]
    stream = pages(client, query, project, **options)
    assert await anext(stream) is first.structuredContent
    assert client.call_tool.await_count == 1
    assert await anext(stream) is end.structuredContent
    assert await anext(stream, None) is None
    args = dict(options, project_ref=project["project_ref"])
    assert client.call_tool.await_args_list == [call(query, args), call(query, dict(args, cursor="opaque"))]

    error = dict(error="STALE_CURSOR", next_step="Restart the query")
    for bad, reason in (
        (reply(error, True), error),
        (reply(dict(project, revision="r8")), "SNAPSHOT_CHANGED"),
        (reply(dict(project, project_ref="other")), "PROJECT_CHANGED"),
        (reply(dict(project, revision=7)), "INVALID_RESPONSE"),
        (reply(dict(revision="r7")), "INVALID_RESPONSE"),  # full must echo the project
        (reply(None), "INVALID_RESPONSE"),
        (first, "INVALID_RESPONSE"),  # repeated cursor
    ):
        client.call_tool.reset_mock()
        client.call_tool.side_effect = [first, bad]
        received = []
        try:
            async for page in pages(client, query, project, **options):
                received.append(page)
        except RuntimeError as exc:
            assert exc.args[0] == reason, exc
        else:
            raise AssertionError("Accepted an invalid continuation")
        assert received == [first.structuredContent] and client.call_tool.await_count == 2

    refs = ["t_" + "a"*12 + "_" + str(i)*32 for i in (1, 2)]
    stems = [dict(track_ref=refs[0], state="read_error", valid=False, reason="READ_TIMEOUT"),
             dict(track_ref=refs[1], state="measured", valid=True, rms_dbfs=-12)]
    partial = reply(dict(revision="r7", audio=dict(partial=True, stems=stems)))
    client.call_tool.side_effect = [partial]
    result = await read(client, "marine_audio_measure", project, track_refs=refs,
                        position="pre_fx", start_ms=0, duration_ms=20)
    assert result is partial.structuredContent and result["audio"]["stems"] == stems
    client.call_tool.reset_mock()
    try:
        await read(client, "marine_changes_apply", project)
    except ValueError:
        client.call_tool.assert_not_awaited()
    else:
        raise AssertionError("Accepted a write as a data query")
    print("Probe: binding hints, lazy pages, stable query, errors, project/revision checks and partial measurements OK")


if __name__ == "__main__":
    asyncio.run(check())
