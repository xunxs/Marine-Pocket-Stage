"""Temporary visual offers and independently sampled deck targets over stdio, no REAPER."""
import asyncio
from pathlib import Path
import sys

from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
import server
from marine_schema import DECK_POINT, POINT_TOOL, catalog_for
from probe import read
from check_mcp import check_bound_tools

GET = "marine_project_get"
KEY = "ab" * 16
PROJECT = "p_" + KEY
A, B, C = ["t_" + KEY[:12] + "_" + ch * 32 for ch in "ABC"]
FX = B + "_fx_" + "F" * 32
PARAM = "k3_" + "dc" * 8
MARK = "mk_" + KEY + "_" + "1" * 32 + "_e_" + "a" * 16
REGION = "rg_" + MARK[3:]
SEND = dict(source_ref=A, destination_ref=B, source_channels=[1, 2], destination_channels=[3, 4])
TARGETS = [
    ("track " + A, dict(track_ref=A)),
    ("tracks " + B + " " + C, dict(track_refs=[B, C])),
    ("fx " + FX, dict(fx_ref=FX)),
    ("param " + FX + " " + PARAM, dict(fx_ref=FX, param_ref=PARAM)),
    (f"send {A} {B} 1 3", SEND),
    ("marker " + MARK, dict(marker_ref=MARK)),
    ("region " + REGION, dict(region_ref=REGION)),
]


def point(wire, args):
    row = dict(args, state="ok", kind=wire.split()[0])
    if "fx_ref" in row:
        row.update(track_ref=B, fx_name="Same name")
    if "param_ref" in row:
        row.update(index=3)
    return row


UNSET = object()


class Host:
    def __init__(self, profile=None):
        self.legacy = False
        self.user = point(*TARGETS[3])
        self.offers = 0
        self.fake = UNSET

    def query(self, command, project=None):
        result = dict(project_ref=PROJECT, revision="r9")
        if command.startswith("project"):
            assert project is None
            result.update(read_only=True, features=["project.context"])
            if not self.legacy:
                result["features"].append("deck.point")
            if command != "project":
                assert command == "project deck_point"
                if self.legacy:
                    return {"error": "BAD_QUERY"}
                result["context"] = dict(deck_point=self.user)
        else:
            assert project == PROJECT
            self.offers += 1
            if self.legacy:
                return {"error": "BAD_QUERY"}
            result["deck_point"] = (self.fake if self.fake is not UNSET else
                                    next(point(wire, row) for wire, row in TARGETS if command == "point " + wire))
        return result


def direct():
    Draft202012Validator.check_schema(POINT_TOOL.inputSchema)
    host = Host()
    for writes in [False, True]:
        for light in [False, True]:
            legacy = catalog_for(writes, light)
            current = catalog_for(writes, light, deck=True)
            assert [t for t in current if t.name != DECK_POINT] == legacy
            check_bound_tools(legacy, reviewed=writes, deck=False)
            check_bound_tools(current, reviewed=writes)
    arg = dict(project_ref=PROJECT, track_ref=A)
    for value in [point(*TARGETS[1]), dict(state="ok", kind="track", track_ref=B),
                  {"state": "none", "track_ref": A}, {"state": "ok", "kind": "track", "track_ref": A, "fx_ref": FX},
                  {"state": "ok"}, {}, None]:
        host.fake = value
        assert server.invoke(host, DECK_POINT, arg)["error"] == "INVALID_RESPONSE"
    for state in ["none", "unavailable", "ambiguous", "stale", "unsupported"]:
        host.fake = host.user = dict(state=state)
        assert server.invoke(host, GET, dict(context=["deck_point"]))["context"]["deck_point"] == host.user
        assert server.invoke(host, DECK_POINT, arg)["error"].startswith("DECK_POINT_")
    for bad in [dict(index=2), dict(track_ref=C), dict(param_ref="x"), dict(parent_fx_ref=A + "_fx_" + "1"*32)]:
        host.user = dict(point(*TARGETS[3]), **bad)
        assert server.invoke(host, GET, dict(context=["deck_point"]))["error"] == "INVALID_RESPONSE"
    host.legacy = True
    assert DECK_POINT not in server.invoke(host, GET, dict(full=True))["capabilities"]
    assert server.invoke(host, GET, dict(context=["deck_point"]))["error"] == "DECK_POINT_UNSUPPORTED"
    assert server.invoke(host, DECK_POINT, arg)["error"] == "DECK_POINT_UNSUPPORTED"
    print("Identity, stale responses, two modes and legacy host OK")


async def sdk(light):
    params = StdioServerParameters(command=sys.executable, args=["-B", "-X", "utf8", str(Path(__file__)), "serve", str(int(light))])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert "marine_changes_apply" not in tools and tools[GET].annotations.readOnlyHint
        ann = tools[DECK_POINT].annotations
        assert not (ann.readOnlyHint or ann.destructiveHint or ann.openWorldHint or ann.idempotentHint)
        p = await read(client, GET, full=True)
        assert "context" not in p and p["capabilities"] == list(tools) and p["permissions"] == ["read"]
        args = dict(context=["deck_point"])
        human = (await read(client, GET, **args))["context"]["deck_point"]
        assert human == point(*TARGETS[3])
        for wire, target in TARGETS:
            reply = await client.call_tool(DECK_POINT, dict(target, project_ref=PROJECT))
            assert not reply.isError and reply.structuredContent["state"] == "offered", reply
            assert reply.structuredContent["deck_point"] == point(wire, target)
        assert human == (await read(client, GET, **args))["context"]["deck_point"]
        for target in [{}, dict(track_ref=A, fx_ref=FX), dict(track_refs=[A, A]), dict(track_refs=[]),
                       dict(track_ref=A + "\n"), dict(track_ref=A, note="private_value"),
                       dict(track_ref=A.replace(KEY[:12], "c"*12)), dict(fx_ref="master"), dict(param_ref=PARAM),
                       dict(region_ref="selected"), dict(marker_ref=REGION), dict(source_ref=A),
                       dict(SEND, destination_channels=[1, 4]), dict(SEND, source_channels=[2, 3]),
                       dict(SEND, source_channels=[True, 2]), dict(SEND, destination_channels=[127, 129])]:
            reply = await client.call_tool(DECK_POINT, dict(target, project_ref=PROJECT))
            assert reply.isError and reply.structuredContent["error"] == "INVALID_ARGUMENTS", reply
            assert "private_value" not in str(reply)
        try:
            await read(client, DECK_POINT, p, track_ref=B)
        except ValueError:
            pass
        else:
            raise AssertionError("read() must never send a cue")
    print("stdio catalog", "on demand" if light else "full", "7 targets, 16 refusals, no read-side hints sent OK")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        server.Bridge = Host
        asyncio.run(server.run(None, bool(int(sys.argv[2]))))
    else:
        direct()
        for setting in (True, False):
            asyncio.run(sdk(setting))
