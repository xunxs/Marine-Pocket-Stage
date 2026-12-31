"""Real stdio in both catalogs, strict receipts and area-relative placement. Host tests are separate."""
import asyncio
import copy
from pathlib import Path
import struct
import sys

from jsonschema import Draft202012Validator as Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
import server
from marine_areas import AREA_REF_HINT, valid_areas
from marine_phrase import note_pair
from marine_schema import DECK_POINT, PREVIEW, catalog_for, definition

GET = "marine_project_get"
KEY = "ab" * 16
P = "p_" + KEY
TR = f"t_{KEY[:12]}_" + "A" * 32
ALT = TR[:-32] + "B" * 32
ITEM = TR + "_i_" + "1" * 32
R = f"az_{KEY}_r_{TR[-32:]}_" + "a" * 16
S = f"az_{KEY}_s_{TR[-32:]}_" + "b" * 16
NOTE = dict(pitch=36, velocity=96)
CLIP = dict(op="item.insert_midi", area_ref=R, notes=[dict(NOTE, tick=0, duration=120)])
EDIT = dict(op="item.edit_notes", item_ref=ITEM, item_version="3" * 16,
            note_snapshot="m" + "4" * 16, within=dict(area_ref=R))
WINDOW = dict(area_ref=R, track_ref=TR, start_ms=125, end_ms=875, start_seconds=.125, end_seconds=.875,
              number=1, name="Kit")
ROW = dict(WINDOW, kind="media", editable=True, top=0, bottom=1, track_mode="normal",
           start_qn=.25, end_qn=1.75, item_refs=[], item_count=0)
AREAS = dict(razor=dict(state="ok", total=1, rows=[ROW]),
             selection=dict(state="ok", total=1, rows=[dict(ROW, area_ref=S)]))


def check_definitions():
    defs = {k: Validator(definition(k)) for k in ("item.insert_midi", "item.insert_audio", "item.edit_notes", "listen")}
    audio = dict(op="item.insert_audio", area_ref=S, file="Kit/Sub 01.wav")
    for item in [CLIP, audio]:
        test = defs[item["op"]]
        test.validate(item)
        for k, v in dict(track_ref=TR, start_ms=0, duration_ms=100, start_tick=0, length_ticks=120,
                         area_ref="selected").items():
            assert not test.is_valid(dict(item, **{k: v}))
    test = defs["item.edit_notes"]
    for timing in (dict(offset_tick=960, duration=60), dict(offset_ms=.125, duration_ms=8.5),
                   dict(tick=960, duration=60), dict(start_ms=5, duration_ms=10), dict(start_ppq=3, end_ppq=4)):
        row = dict(NOTE, **timing)
        test.validate(dict(EDIT, edits=[dict(row, insert=True)]))
        test.validate(dict(EDIT, replace_within=[row]))
        for k, v in dict(tick=1, duration=1, offset_tick=1, offset_ms=1, duration_ms=1,
                         start_ms=1, start_ppq=1, end_ppq=2).items():
            if k not in timing:
                assert not test.is_valid(dict(EDIT, replace_within=[dict(row, **{k: v})])), (row, k)
    for timing in (dict(offset_tick=30), dict(offset_ms=1), dict(offset_ms=0, duration=120),
                   dict(offset_tick=2.1, duration=1), dict(offset_tick=-1, duration=1)):
        assert not test.is_valid(dict(EDIT, edits=[dict(NOTE, insert=True, **timing)]))
    assert not test.is_valid(dict(EDIT, edits=[dict(note_ref="n"+"4"*16+"_"+"c"*12, offset_ms=0, duration_ms=20)]))
    assert note_pair(dict(offset_tick=1, duration=3), placement=True) == "q" + struct.pack(">dd", 1, 3).hex()
    assert note_pair(dict(offset_ms=0, duration_ms=.25), placement=True) == "w" + struct.pack(">dd", 0, .25).hex()
    for position in ("post_fx", "post_fader", "master"):
        tap = dict(position=position, area_ref=S)
        defs["listen"].validate(tap)
        for wrong in [dict(region_ref="selected"), dict(start_ms=0), dict(duration_ms=100)]:
            assert not defs["listen"].is_valid(dict(tap, **wrong))
    assert not defs["listen"].is_valid(dict(area_ref=S))
    assert not defs["listen"].is_valid(dict(position="post_fx"))
    assert not defs["listen"].is_valid(dict(position="master", area_ref=S, track_ref=TR))


class Host:
    def __init__(self, profile=None):
        self.calls = []
        self.mutate = lambda cmd, response: response
        self.clips = 0

    def query(self, cmd, project=None):
        self.calls.append(cmd)
        result = dict(project_ref=P, revision="r2")
        if cmd in ("project", "project areas"):
            assert project is None
            result.update(read_only=False, features=["project.context", "project.areas", "deck.point", "deck.pair"])
            if cmd == "project areas":
                result["context"] = dict(areas=copy.deepcopy(AREAS))
        else:
            assert project == P, project
            if cmd == "timeline region_window " + R + ",-,-,0,0 local":
                result.update(area=dict(WINDOW, before_ms=0, after_ms=0), start_ms=125, duration_ms=750)
            elif cmd.startswith("audition "):
                assert f",125,750,region,{R},-,-,0,0" in cmd
                position, track = cmd.split(" r,")[1].split(",")[:2]
                assert (position, track) in (("master", "-"), ("post_fx", TR), ("post_fader", ALT))
                tap = dict(position=position, start_ms=125, end_ms=875, duration_ms=750, recipient="local")
                if track != "-":
                    tap.update(track_ref=track)
                result.update(state="previewed", writes_performed=0, area=dict(WINDOW, before_ms=0, after_ms=0),
                              window=tap, scope=dict(render=tap, max_rounds=0, delivery="compare_only"))
            elif cmd in ("point area " + R, f"point pair area {R} with track {ALT}"):
                row = dict(kind="area", state="ok", area_ref=R, track_ref=TR, start_ms=125, end_ms=875)
                if " with " in cmd:
                    row.update(reference=dict(kind="track", state="ok", track_ref=ALT))
                result["deck_point"] = row
            elif cmd.startswith("batch "):
                if cmd.startswith("batch M,"):
                    assert cmd == f"batch M,{TR},area,{R},4d494449,00000000000000782460", cmd
                    result["changes"] = [dict(op=CLIP["op"], track_ref=TR, area_ref=R, note_count=1)]
                    row = dict(NOTE, note_index=1, channel=1, project_seconds=.125, project_end_seconds=.1875)
                    result["_note_previews"] = {"1": dict(operation_index=1, timing="project", rows=[row], truncated=False)}
                elif cmd.startswith("batch w,"):
                    assert cmd == f"batch w,{TR},area,{S}," + "tap.wav".encode().hex(), cmd
                else:
                    assert cmd.startswith("batch e,") and f",within,{R}," in cmd and ",at,0001q" in cmd, cmd
                result.update(state="previewed", writes_performed=0)
            else:
                raise AssertionError(cmd)
        return self.mutate(cmd, result)


def direct():
    host = Host()
    def get():
        return server.invoke(host, GET, dict(context=["areas"]))
    result = get()
    assert result["context"]["areas"] == AREAS
    assert result["area_ref_hint"] == AREA_REF_HINT
    empty = dict(state="none", rows=[], total=0)
    host.mutate = lambda cmd, data: dict(data, context=dict(areas=dict(razor=empty, selection=empty)))
    assert "area_ref_hint" not in get()
    assert server._error_next_step({"error": "AREA_CHANGED"})["next_step"] == AREA_REF_HINT
    partial = server._error_next_step(dict(error="STALE_AREA", state="partial"))
    assert "Do not replay" in partial["next_step"] and "area_ref" not in partial["next_step"]
    for change in [dict(track_ref=ALT), dict(area_ref=S), dict(start_ms=-100), dict(editable=1), dict(master=True),
                   dict(item_refs=[ITEM]), dict(item_count=1, item_refs=[ALT + "_i_" + "1" * 32]),
                   dict(top=.2), dict(track_mode="free"), dict(kind="envelope"), dict(start_qn=float("nan"))]:
        bad = copy.deepcopy(result)
        bad["context"]["areas"]["razor"]["rows"][0].update(change)
        assert not valid_areas(bad), change
    host.mutate = lambda cmd, data: {"error": "BAD_QUERY"}
    assert get()["error"] == "AREA_UNAVAILABLE"
    host.mutate = lambda cmd, data: dict(data, features=["project.context"])
    assert get()["error"] == "AREA_UNAVAILABLE"
    host.mutate = lambda cmd, data: dict(data, area=dict(data["area"], track_ref=ALT))
    args = dict(project_ref=P, listen=dict(position="post_fx", area_ref=R))
    assert server.invoke(host, PREVIEW, args)["error"] == "INVALID_RESPONSE"
    assert host.calls[-1].startswith("timeline ")
    host.mutate = lambda cmd, data: dict(data, area=dict(data["area"], area_ref=S)) if cmd.startswith("audition") else data
    assert server.invoke(host, PREVIEW, args)["error"] == "INVALID_RESPONSE"
    host.mutate = lambda cmd, data: dict(data, deck_point=dict(data["deck_point"], track_ref=ALT))
    assert server.invoke(host, DECK_POINT, dict(project_ref=P, area_ref=R))["error"] == "INVALID_RESPONSE"
    assert server._compact_verified(dict(op=CLIP["op"], area_ref=R, item_ref=ITEM))["area_ref"] == R
    assert len(catalog_for(True, deck=True)) == len(catalog_for(True, True, deck=True))
    for missing in [None, {"1": {"rows": [], "truncated": False}}]:
        host.mutate = lambda cmd, data: dict(data, _note_previews=missing)
        details = server.invoke(host, PREVIEW, dict(project_ref=P, operations=[CLIP], full=True))
        assert details["changes"][0]["note_preview"] == dict(rows=[], truncated=True, reason="unavailable")


async def sdk(light):
    params = StdioServerParameters(command=sys.executable, args=["-B", "-X", "utf8", __file__, "serve", str(int(light))])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        async def call(name, expected=None, **args):
            response = await client.call_tool(name, args if name == GET else dict(project_ref=P, **args))
            data = response.structuredContent
            assert data and bool(response.isError) == bool(expected) and data.get("error") == expected, response
            return data

        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert "areas" in tools[GET].inputSchema["properties"]["context"]["items"]["enum"]
        assert "note_preview" in tools[PREVIEW].description
        plain = await call(GET, full=True)
        assert "context" not in plain and "area_ref_hint" not in plain
        result = await call(GET, context=["areas"], definitions=["item.insert_midi"])
        assert result["context"]["areas"] == AREAS
        assert "same revision" in result["area_ref_hint"]
        assert (await call(GET, context=["areas"], full=True))["area_ref_hint"] == AREA_REF_HINT
        assert result["definitions"]["item.insert_midi"] == definition("item.insert_midi")
        short = await call(PREVIEW, operations=[CLIP])
        detail = await call(PREVIEW, operations=[CLIP], full=True)
        assert "_note_previews" not in short and "_note_previews" not in detail
        assert "note_preview" not in short["changes"][0]
        assert detail["changes"][0]["note_preview"]["rows"][0]["velocity"] == NOTE["velocity"]
        for op in (CLIP, dict(op="item.insert_audio", file="tap.wav", area_ref=S),
                   dict(EDIT, edits=[dict(NOTE, insert=True, offset_tick=0, duration=60)])):
            assert (await call(PREVIEW, operations=[op]))["state"] == "previewed"
        for more in [dict(position="post_fx"), dict(position="master"), dict(position="post_fader", track_ref=ALT)]:
            assert (await call(PREVIEW, listen=dict(area_ref=R, **more)))["area"]["area_ref"] == R
        assert (await call(DECK_POINT, area_ref=R, reference=dict(track_ref=ALT)))["state"] == "offered"
        wrong = R.replace(KEY, "f"*32)
        for op, code in [(dict(CLIP, area_ref=wrong), "STALE_AREA"), (dict(CLIP, track_ref=ALT), "INVALID_ARGUMENTS"),
                         (dict(CLIP, duration_ms=100), "INVALID_ARGUMENTS"),
                         (dict(EDIT, within=dict(allow=["insert"]), edits=[dict(NOTE, insert=True, offset_ms=0, duration_ms=5)]),
                          "INVALID_NOTE_WINDOW")]:
            failure = await call(PREVIEW, code, operations=[op])
            assert failure["writes_performed"] == 0 and failure["path"][:2] == ["operations", 0], failure
            if code == "STALE_AREA":
                assert AREA_REF_HINT in failure["next_step"]
        await call(PREVIEW, "STALE_AREA", listen=dict(position="master", area_ref=wrong))
        await call(DECK_POINT, "INVALID_ARGUMENTS", area_ref=wrong)
        await call(DECK_POINT, "INVALID_ARGUMENTS", area_ref=R, track_ref=ALT)
        await call(PREVIEW, "INVALID_ARGUMENTS", listen=dict(area_ref=R))
        await call(PREVIEW, "INVALID_ARGUMENTS", listen=dict(area_ref=R, region_ref="selected", position="master"))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "serve":
        server.Bridge = Host
        asyncio.run(server.run(None, bool(int(sys.argv[2]))))
    else:
        check_definitions()
        direct()
        for mode in (True, False):
            asyncio.run(sdk(mode))
        print("PASS full and on-demand area references, clocks, guarded transport, refusals and receipts")
