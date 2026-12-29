"""Loaded FX parameter search through the assembled Action and stdio. No DAW."""
import asyncio
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from check_mcp_fx_budget import Model, Scene, SCHEMAS
import server

FX = "marine_fx_list"
QUERY = "Env 1 Att"
LABELS = ["Envelope 11 Attack", "Envelope 1 Attack", "Envelope 1 Attack Power",
          "Envelope 1 Attack", "Envelope 01 Attack", "Envelope 1 Slow Attack",
          "MyEnvelope 1 Attack", "Band-1/Frequency", "包络1起音", "Cutoff", "Band-10/Frequency",
          "Main Envelope Envelope1_Attack"] + ["MIDI CC"] * 130
EXPECTED = [dict(index=k, name=LABELS[k]) for k in (1, 2, 3, 11)]


class Host(Model):
    def __init__(self, profile=None):
        super().__init__()
        with redirect_stdout(StringIO()):
            self.stage(Scene("single", 1, params=len(LABELS)))
        self.target = dict(project_ref=self.project, fx_ref=self.fx)
        self.env.labels = self.lua.table_from(LABELS)
        self.lua.execute("""
            local r=reaper
            clock=0
            function r.time_precise() return clock end
            function r.TrackFX_GetParamName(t,i,k)
              if k==4 then
                if fault=="timeout" then clock=0.3 end
                if fault=="exception" then error("unavailable") end
                if fault=="failed" then return false,"Envelope 1 Attack" end
                if fault=="changed" then t.nodes[i].params=#labels-1 end
              end
              return true,labels[k+1]
            end
        """)

    def query(self, command, project=None):
        if command == "project":
            return dict(read_only=True)
        assert command.startswith("fx ")
        self.env.clock = 0
        return super().query(command, project)

    def get(self, term=QUERY, **options):
        args = dict(self.target, search=term, **options)
        SCHEMAS[FX].validate(args)
        return server.invoke(self, FX, args)


def rows(data):
    return data["tracks"][0]["fx"][0]["parameters"]


def miss(data, expected=()):
    assert data["total"] == 0 and not rows(data) and "next_cursor" not in data
    if expected:
        assert data["suggestions"] == expected[:8] and data["suggestion_total"] == len(expected)
        assert "param_ref" in data["next_step"]
    else:
        assert "suggestions" not in data and "suggestion_total" not in data
        assert "omit search" in data["next_step"]


def search():
    api = Host()
    for options in ({}, dict(names_only=True, limit=512), dict(full=True, display_at=[0, 1], limit=1)):
        miss(api.get(**options), EXPECTED)
        assert api.probe["names"] == len(LABELS) and not api.probe["values"]
    miss(api.get("eNv1-aTT"), EXPECTED)
    miss(api.get("Env 1"), [dict(index=k, name=LABELS[k]) for k in (1, 2, 3, 5, 11)])
    miss(api.get("ba 1 fr"), [dict(index=7, name=LABELS[7])])
    miss(api.get("包 1 起"), [dict(index=8, name=LABELS[8])])
    miss(api.get("mi cc"), [dict(index=k, name="MIDI CC") for k in range(12, len(LABELS))])
    for term in ("---", ".*", "Env 1000", "Env Att", "Att 1 Env", "and 1 fr", "b 001 fr"):
        miss(api.get(term))
    for bad in ("D:\\private\\Envelope 1 Attack", "/Envelope 1 Attack", "Envelope 1 Attack\n",
                "Envelope 1 Attack\u202e", "Envelope 1 Attack" + "x"*256):
        api.env.labels[1] = bad
        miss(api.get(), EXPECTED)
    # A late literal match wins over all earlier candidates, including on later pages.
    api.env.labels[len(LABELS)-1] = api.env.labels[len(LABELS)] = QUERY.upper()
    first = api.get(limit=1, names_only=True)
    assert first["total"] == 2 and rows(first)[0]["index"] == len(LABELS)-2
    second = api.get(cursor=first["next_cursor"])
    assert rows(second)[0]["index"] == len(LABELS)-1 and rows(second)[0]["param_ref"]
    for page in (first, second):
        assert not {"suggestions", "suggestion_total", "next_step"} & page.keys()
    api.env.labels[len(LABELS)] = "Other"
    assert api.get(cursor=first["next_cursor"])["error"] == "STALE_CURSOR"


def native():
    api = Host()
    reference = api.get()
    first = api.get("Envelope 1 Attack", limit=1, names_only=True)
    stamp = first["next_cursor"].split("_")[0][1:]
    # Replay the native API's stamp and ordered indices. A zero returns no labels.
    api.lua.execute("""
        function reaper.MarineRead_ParamPage(t,i,n,offset,limit,term,seed,buf)
          return nativeTotal,nativePage or seed
        end
    """)
    api.env.nativeTotal, api.env.nativePage = first["total"], stamp + " 1"
    assert api.get("Envelope 1 Attack", limit=1, names_only=True) == first
    assert api.probe["names"] == 1 and api.probe["native_names"] == len(LABELS)
    api.env.nativeTotal, api.env.nativePage = 0, None
    assert api.get() == reference
    assert api.probe["names"] == api.probe["native_names"] == len(LABELS) and not api.probe["values"]
    for term in ("absent", "---"):
        miss(api.get(term))
        assert api.probe["names"] == 0
    for total in (0, -1):
        api.env.nativeTotal = total
        for fault in ("timeout", "failed", None):
            api.env.fault = fault
            miss(api.get(), [] if fault else EXPECTED)
    api.env.nativeTotal, api.env.fault = 0, "exception"
    miss(api.get())
    api.env.fault = None
    api.env.labels[1] = QUERY
    assert api.get()["error"] == "SNAPSHOT_CHANGED"
    api.env.labels[1], api.env.fault = LABELS[0], "changed"
    assert api.get()["error"] == "SNAPSHOT_CHANGED"


async def sdk(light):
    args = ["-B", "-X", "utf8", str(Path(__file__).resolve()), "serve"] + (["light"] if light else [])
    params = StdioServerParameters(command=sys.executable, args=args)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert tools[FX].annotations.readOnlyHint and "marine_changes_apply" not in tools
        assert "suggestion_total" in tools[FX].description
        target = Host().target

        async def call(**options):
            reply = await client.call_tool(FX, dict(target, **options))
            assert not reply.isError and reply.structuredContent == json.loads(reply.content[0].text)
            return reply.structuredContent

        miss(await call(search=QUERY, names_only=True), EXPECTED)
        detail = await call(search=EXPECTED[0]["name"], full=True)
        assert detail["total"] == 4 and "suggestions" not in detail
        assert [row["index"] for row in rows(detail)] == [1, 2, 3, 6]
        assert len({row["param_ref"] for row in rows(detail)}) == 4


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        server.Bridge = Host
        asyncio.run(server.run(None, on_demand="light" in sys.argv))
    else:
        search()
        native()
        for light in (False, True):
            asyncio.run(sdk(light))
        print("FX search suggestions, literal priority, visibility, scan budgets, snapshot and stdio OK")
