"""Pair and moment contracts through the assembled read Action and stdio. No REAPER or user files."""
import asyncio
from copy import deepcopy
from itertools import product
from pathlib import Path
import sys

from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from check_mcp_point_object import Pair, PROJECT, server
from check_mcp_context import GET
from check_mcp import check_bound_tools
from marine_schema import DECK_POINT, POINT_TARGETS, POINT_TOOL
from probe import read

POINT, MOMENTS = "deck_point", "deck_moments"
EMPTY = dict(state="none", dropped=0, rows=[])
UNAVAILABLE = dict(EMPTY, state="unavailable")
QUEUE = "m1 2 4 -1000001 0 1250000 1 22 7 -1000001 1 995000 0 0"
NATIVE = r"""
local r=reaper
version="p2"
marks[3],marks[4]=mark(3),mark(4,true)
function r.MarineRead_ListenFeedback() error("feedback read outside status") end
function r.MarineRead_Point(command)
  local verb,rest=command:match("^(%S+) ?(.*)$")
  calls[verb]=(calls[verb] or 0)+1
  if command=="features" then return version end
  if command=="collaboration" then return "unavailable" end
  if command=="moments" then return moments end
  if command=="read" then return payload or "none" end
  if answer then return answer end
  assert(verb=="offer" or verb=="offer_pair")
  offered=rest
  offers=offers+1
  return "ok"
end
"""


def fields(row):
    return {key: row[key] for key in POINT_TARGETS[row["kind"]]}


class Deck(Pair):
    def __init__(self, profile=None):
        super().__init__()
        self.run(NATIVE)
        self.env.moments = QUEUE
        self.queries = []

    def query(self, command, project=None):
        self.queries.append(command)
        if command.startswith("point "):
            assert project == self.project
            return self.raw(command)
        return super().query(command, project)

    def cue(self, target, reference, **kw):
        return server.invoke(self, DECK_POINT, dict(target, reference=reference, project_ref=self.project, **kw))

    def sample(self, expr):
        wire = self.share(expr).payload
        row = self.context(POINT)
        assert row["state"] == "ok", row
        return wire, row


def examples(h, other=False):
    idx = "sibling" if other else "grand"
    return [
        h.sample('{kind="track",tr=%s}' % ("first" if other else "voice")),
        h.sample('{kind="tracks",tracks={voice,%s}}' % ("third" if other else "first")),
        h.sample('{kind="fx",tr=voice,idx=%s}' % idx),
        h.sample('{kind="param",tr=voice,idx=%s,param=0}' % idx),
        h.sample('{kind="send",tr=voice,cat=0,idx=%s}' % int(other)),
        h.sample('{kind="marker",markId=deck.markGuid(proj,%d)}' % (2 if other else 0)),
        h.sample('{kind="region",markId=deck.markGuid(proj,%d)}' % (3 if other else 1)),
    ]


def matrix():
    h = Deck()
    for full in (True, False):
        reply = h.get(full=full)
        assert "context" not in reply and h.calls == {"features": 1, "collaboration": 1, "GetCursorPosition": 1}
        if full:
            assert {"deck.point", "deck.pair", "deck.moments", "audio.listen_feedback"} <= set(reply["features"])
    assert h.context("edit_cursor")["position_seconds"] == 1.25 and "read" not in h.calls and "moments" not in h.calls
    assert h.context(POINT) == {"state": "none"} and "moments" not in h.calls
    validator = Draft202012Validator(POINT_TOOL.inputSchema)
    for (tw, target), (rw, reference) in product(examples(h), examples(h, True)):
        human = h.env.payload = tw + " with " + rw
        pair = dict(target, reference=reference)
        assert h.context(POINT) == pair
        assert h.calls["read"] == 1 and "moments" not in h.calls
        t, r = fields(target), fields(reference)
        validator.validate(dict(t, project_ref=h.project, reference=r))
        data = h.cue(t, r, full=True)
        assert h.calls["offer_pair"] == 1 and "offer" not in h.calls and h.env.offered == human
        assert data["state"] == "offered" and data["project_ref"] == h.project and data["revision"] == "r1"
        assert fields(data[POINT]) == t and fields(data[POINT]["reference"]) == r
        assert h.context(POINT) == pair and h.env.payload == human
    assert h.env.offers == 49
    # Subsequent single gestures and single offers carry no residue from the pair.
    tw, t = h.sample('{kind="track",tr=first}')
    single = server.invoke(h, DECK_POINT, dict(fields(t), project_ref=h.project))
    assert "reference" not in t and "reference" not in single[POINT]
    assert h.env.offered == tw and h.calls["offer"] == 1 and "offer_pair" not in h.calls
    print("Default probes only, 49/49 ordered pairs each way, both identity receipts and clean single replacement OK")


def capacity():
    h = Deck()
    h.run("bulk(160,0)")
    halves = [h.sample('{kind="tracks",tracks={table.unpack(selectedTracks,%s,%s)}}' % (i, i+79)) for i in (1, 81)]
    (tw, t), (rw, r) = halves
    assert len(t["track_refs"]) == len(r["track_refs"]) == 80
    pair = h.cue(fields(t), fields(r))
    assert pair[POINT] == dict(t, reference=r)
    message_bytes, native_bytes = 33 + len(h.queries[-1].encode()), len(("offer_pair " + h.env.offered).encode())
    assert message_bytes <= server.MAX_REQUEST and native_bytes > 4096
    assert h.env.offered == tw + " with " + rw
    h.env.payload = h.env.offered
    assert h.context(POINT) == pair[POINT]
    assert h.cue(fields(t), dict(track_refs=r["track_refs"]+t["track_refs"][:1]))["error"] == "INVALID_ARGUMENTS"
    assert h.env.offers == 1
    print(f"80 + 80 tracks preserved in order, {message_bytes} bytes with pipe prefix, {native_bytes} native offer bytes, 81 refused")


def identities():
    h = Deck()
    a, b = examples(h), examples(h, True)
    tw, t = a[2]
    rw, r = b[3]
    h.env.payload = tw + " with " + rw
    h.run("local n=voice.nodes;n[grand],n[sibling]=n[sibling],n[grand]")
    ctx = h.context(POINT, "last_touched_param", MOMENTS)
    row = ctx[POINT]
    assert fields(row) == fields(t) and fields(row["reference"]) == fields(r)
    assert row["fx_slots"] == "2.1.2" and row["reference"]["fx_slots"] == "2.1.1"
    assert h.calls["TrackFX_GetCount"] == h.calls["read"] == h.calls["moments"] == 1
    assert h.cue(fields(t), fields(r))["state"] == "offered"
    assert h.env.offered == h.env.payload
    h.run("voice.nodes[grand].params=0")
    assert h.context(POINT) == {"state": "stale"}
    for lhs, rhs in [(t, r), (r, t)]:
        assert h.cue(fields(lhs), fields(rhs)) == {"error": "DECK_POINT_STALE"}
    h.env.payload = a[4][0] + " with " + b[4][0]
    h.run("voice.sends={aux,mono,main}")
    assert h.context(POINT) == dict(a[4][1], reference=b[4][1])
    h.run("other=connect(99,0,2)")
    assert h.context(POINT) == {"state": "ambiguous"}
    assert h.cue(fields(a[4][1]), fields(b[4][1])) == {"error": "DECK_POINT_AMBIGUOUS"}
    h.run("voice.sends={other,main};first.receives={main,other}")
    assert h.context(POINT) == {"state": "stale"}
    h.env.payload = a[0][0] + " with " + b[5][0]
    h.run('marks[3].P_NAME="other"')
    assert h.context(POINT) == {"state": "stale"}
    assert h.cue(fields(a[0][1]), fields(b[5][1])) == {"error": "DECK_POINT_STALE"}
    assert h.env.offers == 1 and h.env.offered == tw + " with " + rw
    print("Same-name FX reorder, shared tree, invalid parameter, duplicate and replaced sends, stale marker reject whole pair OK")


def refusals():
    h = Deck()
    a, b = examples(h), examples(h, True)
    ta, tb = fields(a[0][1]), fields(b[0][1])
    x, y = ta["track_ref"], tb["track_ref"]
    selected = h.raw("timeline markers selected 0 10 -")["markers"]
    duplicates = [(fields(row), fields(row)) for _, row in a] + [
        (ta, dict(track_refs=[x])), (dict(track_refs=[y, x]), dict(track_refs=[x, y])),
        (fields(a[5][1]), dict(marker_ref=selected[0]["marker_ref"])),
        (fields(a[6][1]), dict(region_ref=selected[1]["region_ref"])),
    ]
    before = len(h.queries)
    for lhs, rhs in duplicates:
        assert h.cue(lhs, rhs)["error"] == "INVALID_ARGUMENTS"
    cross = x.replace(h.project[2:14], "d"*12)
    for bad in [None, False, {}, [tb], dict(tb, reference=ta), dict(tb, project_ref=h.project),
                dict(tb, full=False), dict(tb, note="private"), dict(tb, **fields(a[2][1])),
                dict(track_ref=cross), dict(track_refs=[y, cross]), dict(param_ref=a[3][1]["param_ref"]),
                dict(fields(a[4][1]), destination_channels=[2, 3]),
                dict(fields(a[4][1]), source_channels=[True, 2]), dict(track_ref=y+"\n")]:
        assert h.cue(ta, bad)["error"] == "INVALID_ARGUMENTS"
    assert before == len(h.queries)
    for wire, _ in a:
        h.env.payload = wire + " with " + wire
        assert h.context(POINT) == {"state": "ambiguous"}
    for left, right in [(f"track {x}", f"tracks {x}"), (f"tracks {x} {y}", f"tracks {y} {x}"),
                        ("marker " + a[5][1]["marker_ref"], "marker " + selected[0]["marker_ref"])]:
        assert h.raw(f"point pair {left} with {right}")[POINT] == {"state": "ambiguous"}
    for bad in ["", f"track {x}", f"track {x} with", f"with track {y}", f"track {x} with track {y} with track {x}",
                f"track {x}  with track {y}", f"track {x} with track {y} extra"]:
        assert h.raw("point pair " + bad) == {"error": "BAD_QUERY"}
    for bad in ["", "none", "unavailable", "p1", a[0][0] + " with " + b[0][0], "p1 track " + "a"*4097]:
        h.env.payload = a[0][0] + " with " + bad
        assert h.context(POINT) == {"state": "stale"}
    assert h.raw(f"point pair track {x} with track {cross}")[POINT] == {"state": "stale"}
    h.env.answer = "unavailable"
    assert h.cue(ta, tb) == {"error": "DECK_POINT_UNAVAILABLE"}
    assert "offer" not in h.calls and h.env.offers == 0
    h.env.version, h.env.answer, h.env.payload = "unavailable", None, a[0][0]
    assert h.cue(ta, tb) == {"error": "DECK_POINT_UNSUPPORTED"}
    assert "offer_pair" not in h.calls and h.env.offers == 0
    assert server.invoke(h, DECK_POINT, dict(tb, project_ref=h.project))["state"] == "offered"
    legacy = h.get(POINT, MOMENTS, full=True)
    assert legacy["context"] == {POINT: a[0][1], MOMENTS: UNAVAILABLE} and "moments" not in h.calls
    assert "deck.point" in legacy["features"] and not {"deck.pair", "deck.moments"} & set(legacy["features"])
    h.query = lambda *args: {"error": "BAD_QUERY"}
    assert h.cue(ta, tb) == {"error": "DECK_POINT_UNSUPPORTED"}
    assert h.get(POINT, MOMENTS) == {"error": "DECK_MOMENTS_UNSUPPORTED"}
    print("No partial sends. Duplicate aliases, cross-project, nested, malformed, unavailable and old hosts OK")


def moments():
    h = Deck()
    first = dict(id=4, position_seconds=-1.000001, revision="r0", playrate=1.25,
                 repeat_enabled=True, age_ms=22, revision_changed=True)
    last = dict(first, id=7, revision="r1", playrate=.995, repeat_enabled=False, age_ms=0, revision_changed=False)
    expected = dict(state="ok", dropped=2, rows=[first, last])
    for playing in (0, 1, 2):
        h.env.transport = playing
        assert h.context(MOMENTS) == expected
        assert h.calls["moments"] == 1 and "read" not in h.calls
    h.run("function reaper.GetProjectStateChangeCount() return 2 end")
    assert h.context(MOMENTS)["rows"] == [first, dict(last, revision_changed=True)]
    h.env.moments = "m1 0"
    assert h.context(MOMENTS) == EMPTY
    cap = 2**53-1
    h.env.moments = f"m1 {cap} {cap} -{cap} 2147483647 {cap} 0 {cap}"
    limit = h.context(MOMENTS)
    assert limit["dropped"] == cap and limit["rows"][0]["position_seconds"] == -cap / 1e6
    h.env.moments = "m1 3" + "".join(f" {2*i+1} {16-i} 2 1000000 0 0" for i in range(16))
    assert [row["id"] for row in h.context(MOMENTS)["rows"]] == list(range(1, 32, 2))
    many = h.env.moments + " 33 1 1 1000000 1 0"
    bad = [many, None, False, "unavailable", "m1 1", "m1 -1", "m1  0", "m1 0\n", QUEUE + " 2", QUEUE + " 2 3",
           QUEUE.replace(" 7 ", " 4 "), QUEUE.replace(" 7 ", " 3 "), QUEUE.replace(" 22 ", " -1 "), QUEUE[:-1]+"23"]
    for i, wrong in enumerate(([0, -1, cap+1], ["NaN", "inf", "1e9", ".1", cap+1, -cap-1],
                               [-1, "1.2", 2147483648], [0, -1, cap+1], [-1, 2], [-1, cap+1])):
        for value in wrong:
            words = QUEUE.split()
            words[i+2] = str(value)
            bad.append(" ".join(words))
    for value in bad:
        h.env.moments = value
        assert h.context(MOMENTS) == UNAVAILABLE, value
    assert h.env.offers == 0
    print(f"Repeat, negative timeline, playback history, revision changes, 16 row cap, {len(bad)} malformed/unavailable queues OK")


def interrupted():
    h = Deck()
    a, b = examples(h), examples(h, True)
    h.run("""
      local r=reaper
      local read=r.GetRegionOrMarker
      function r.GetRegionOrMarker(...)
        r.GetProjectStateChangeCount=function() return 2 end
        return read(...)
      end
    """)
    assert h.cue(fields(a[0][1]), fields(b[5][1])) == {"error": "DECK_POINT_STALE"}
    assert h.env.offers == 0 and "offer_pair" not in h.calls
    h.run("""
      local r=reaper
      local bridge=r.MarineRead_Point
      function r.MarineRead_Point(command)
        if command=="moments" then r.EnumProjects=function() return {} end end
        return bridge(command)
      end
    """)
    assert h.get(MOMENTS) == {"error": "SNAPSHOT_CHANGED"}
    print("Revision interruption before offer and project switch during moment read OK")


def malformed_replies():
    h = Deck()
    a, b = examples(h), examples(h, True)
    t, ref = a[0][1], b[3][1]
    pair = dict(t, reference=ref)
    current = h.get(full=True)
    marks = h.context(MOMENTS)
    ack = dict(project_ref=h.project, revision="r1", deck_point=pair)
    invalid = {"error": "INVALID_RESPONSE"}
    for bad in [None, {}, dict(state="stale"), dict(ref, reference=t), dict(ref, project_ref=h.project),
                dict(ref, full=False), dict(ref, text="private"), dict(ref, track_ref=t["track_ref"]+"x"),
                dict(ref, index=3), dict(ref, fx_slots="1.2.9"), dict(ref, param_name=1),
                dict(ref, parent_fx_ref=ref["fx_ref"]), dict(ref, fx_ref=ref["fx_ref"].replace(h.project[2:14], "d"*12)),
                t, dict(state="ok", kind="tracks", track_refs=[t["track_ref"]])]:
        h.query = lambda *args: dict(ack, deck_point=dict(t, reference=bad))
        assert h.cue(fields(t), fields(ref)) == invalid
        h.query = lambda *args: dict(current, context={POINT: dict(t, reference=bad)})
        assert h.get(POINT) == invalid
    for bad in [dict(ack, deck_point=t), dict(ack, deck_point=dict(ref, reference=t)),
                dict(ack, deck_point=dict(t, reference=b[0][1])), dict(ack, project_ref="p_"+"9"*32),
                dict(ack, revision="bad"), dict(ack, approval=True)]:
        h.query = lambda *args: bad
        assert h.cue(fields(t), fields(ref)) == invalid
    h.query = lambda *args: ack
    assert server.invoke(h, DECK_POINT, dict(fields(t), project_ref=h.project)) == invalid
    h.query = lambda *args: dict(current, context={POINT: pair})
    assert h.get(full=True) == invalid
    for bad in [dict(marks, dropped=True), dict(marks, state="none"), dict(marks, extra="private"),
                dict(marks, rows=marks["rows"]*9), dict(marks, rows=marks["rows"][::-1]), dict(EMPTY, dropped=1)]:
        h.query = lambda *args: dict(current, context={MOMENTS: bad})
        assert h.get(MOMENTS) == invalid
    for edit in [dict(id=True), dict(id=4), dict(age_ms=30), dict(position_seconds=float("nan")),
                 dict(playrate=-1), dict(playrate=float("inf")), dict(position_seconds=10**999),
                 dict(revision="r00"), dict(revision_changed=0), dict(revision_changed=True),
                 dict(repeat_enabled=1), dict(approved=True)]:
        bad = deepcopy(marks)
        bad["rows"][-1].update(edit)
        h.query = lambda *args: dict(current, context={MOMENTS: bad})
        assert h.get(MOMENTS) == invalid
    print("Incomplete, swapped, unsolicited and malformed point/moment replies rejected OK")


class StdioDeck(Deck):
    def __init__(self, profile=None):
        super().__init__()
        self.env.payload = examples(self)[0][0] + " with " + examples(self, True)[3][0]


async def sdk(light):
    args = ["-B", "-X", "utf8", str(Path(__file__).resolve()), "serve", str(int(light))]
    params = StdioServerParameters(command=sys.executable, args=args)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        catalog = (await client.list_tools()).tools
        check_bound_tools(catalog, deck=True)
        schema = Draft202012Validator(next(t for t in catalog if t.name == DECK_POINT).inputSchema)
        data = await read(client, GET, full=True, context=[POINT, MOMENTS])
        assert data["permissions"] == ["read"] and not data["writes"]
        assert data["catalog_mode"] == ("on_demand" if light else "full")
        assert data["context"][MOMENTS]["dropped"] == 2
        row = data["context"][POINT]
        t, ref = fields(row), fields(row["reference"])
        base = dict(t, project_ref=data["project_ref"])
        schema.validate(dict(base, reference=ref))
        reply = await client.call_tool(DECK_POINT, dict(base, reference=ref))
        assert not reply.isError and reply.structuredContent["state"] == "offered", reply
        assert fields(reply.structuredContent[POINT]["reference"]) == ref
        for bad in [None, {}, dict(ref, reference=t), dict(ref, full=True), dict(ref, project_ref=data["project_ref"]),
                    dict(ref, note="private"), dict(param_ref=ref["param_ref"])]:
            arg = dict(base, reference=bad)
            assert not schema.is_valid(arg)
            reply = await client.call_tool(DECK_POINT, arg)
            assert reply.isError and reply.structuredContent["error"] == "INVALID_ARGUMENTS", reply
            assert "private" not in str(reply)
        duplicate = await client.call_tool(DECK_POINT, dict(base, reference=t))
        assert duplicate.isError and duplicate.structuredContent["path"] == ["reference"]
        assert "context" not in await read(client, GET, full=True)
        assert (await read(client, GET, context=[MOMENTS, POINT]))["context"] == data["context"]
    print("stdio", "on demand" if light else "full", "unchanged tool count, closed schema, contextual read and atomic receipt OK")


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        server.Bridge = StdioDeck
        asyncio.run(server.run(None, bool(int(sys.argv[2]))))
    else:
        matrix()
        capacity()
        identities()
        refusals()
        moments()
        interrupted()
        malformed_replies()
        for mode in (False, True):
            asyncio.run(sdk(mode))
