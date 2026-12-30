"""Actual review dispatcher, Action and both stdio catalogs. Uses synthetic data, no DAW."""
import asyncio
from contextlib import contextmanager
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

from jsonschema import Draft202012Validator as Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from check_mcp_first_round import DRIVER, Host, ROOT
from check_mcp_relative_notes import g, lua, operation, patch, project, rename, seed, server, timeline, track
from marine_recheck import _batch_outcomes

PREVIEW, APPLY, STATUS = server.PREVIEW, "marine_changes_apply", "marine_changes_status"


class Review(Host):
    def query(self, command, *args, **kwargs):
        # host_win.cpp checks then strips the dense wire marker before handle().
        if command.startswith("batch_env "):
            command = "batch " + command[10:]
        return super().query(command, *args, **kwargs)

    def plan(self, key, *operations):
        args = dict(project_ref=project, operations=list(operations))
        p = server.invoke(self, PREVIEW, args)
        assert p["state"] == "previewed", p
        return dict(plan_id=p["plan_id"], idempotency_key=key)

    def submit(self, key, *ops):
        request = self.plan(key, *ops)
        applied = server.invoke(self, APPLY, request)
        assert applied["state"] == "applied", applied
        return request

    def check(self, *batches, **options):
        before = g.blocks, g.sets, g.physical(), len(self.phases)
        data = server.invoke(self, STATUS, dict(batches=list(batches), **options))
        assert (g.blocks, g.sets, g.physical()) == before[:3]
        assert set(self.phases[before[3]:]) <= {"recheck"}
        return data


def fixtures():
    page = seed(neighbor=3410)
    lua.execute(r"""
    local r=reaper
    e={}
    function r.GetTrackEnvelopeByChunkName() return e end
    function r.CountAutomationItems() return 0 end
    function r.GetEnvelopeScalingMode() return 0 end
    function r.GetEnvelopeStateChunk() return true,"<PANENV2\nACT 1\nEGUID {"..(eguid or "AAA").."}\n>" end
    function r.GetEnvelopePoint(env,i)
      if i==badRead then return false end
      return true,table.unpack(env[i+1])
    end
    function r.CountEnvelopePoints(env) return #env end
    function r.ScaleFromEnvelopeMode(_,v) return v end
    function r.ScaleToEnvelopeMode(_,v) return v end
    function r.Envelope_SortPoints(env) table.sort(env,function(a,b) return a[1]<b[1] end) end
    function r.InsertEnvelopePoint(env,t,v,s,b,sel) env[#env+1]={t,v,s,b,sel};return true end
    function r.DeleteEnvelopePointEx(env,_,i) table.remove(env,i+1);return true end
    """)
    return page


@contextmanager
def model(exe):
    with subprocess.Popen([str(exe)], cwd=exe.parent, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, encoding="utf8") as child:
        try:
            host = Review(child)
            host.query("@auto")
            yield host
        finally:
            child.stdin.close()
            assert child.wait(timeout=8) == 0


def lane(lo, hi):
    return dict(op="envelope.write", dense=True, lane="pan", track_ref=track, unit="pan", start_ms=lo, end_ms=hi,
                points=[dict(time_ms=i, value=(i % 17-8)/8, shape="linear") for i in range(lo, hi)])


def check(host):
    page = fixtures()
    batches = [host.submit("first", lane(0, 4096)), host.submit("last", lane(4096, 7927)),
               host.submit("notes", patch(page, velocity=62))]
    assert g.blocks == 3
    historical = server.invoke(host, STATUS, dict(idempotency_key="first", full=True))
    data = host.check(*batches)
    assert data["check_counts"] == {"match": 3}, data
    assert [b["checks"][0]["point_count"] for b in data["batches"][:2]] == [4096, 3831]
    size = len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
    assert size < 2500, size
    assert all(b["outcomes"] == {"applied": [1]} for b in data["batches"])
    print("7927 points in 2 writes, 1 MIDI patch, 1 MCP check,", size, "structured bytes")
    lua.execute(r"""
      e[2050][2]=.8125; e[7050][2]=-.8125
      reaper.MIDI_SetAllEvts(it,(it.raw:gsub("\x93\x3c\x3e","\x93\x3c\x67")))
    """)
    assert host.check(*batches)["check_counts"] == {"different": 3}
    assert server.invoke(host, STATUS, dict(idempotency_key="first", full=True)) == historical
    for i, at in enumerate((2049, 7049, None)):
        reply = host.check(*batches, differences=dict(batch=i+1, operation=1))
        for j, b in enumerate(reply["batches"]):
            row, = b["checks"]
            assert row["difference_count"] == 1
            assert ("differences" in row) == (i == j)
        change, = reply["batches"][i]["checks"][0]["differences"]
        if at is not None:
            assert change["field"] == "point" and change["current"]["time_ms"] == at
            assert change["receipt"]["value"] == (at % 17-8)/8
            assert change["current"]["value"] == (.8125 if not i else -.8125)
        else:
            assert change["field"] == "note" and change["current"]["start_ppq"] == 2640
            assert (change["receipt"]["velocity"], change["current"]["velocity"]) == (62, 103)
        print(json.dumps(change, ensure_ascii=False))
    assert server.invoke(host, APPLY, batches[0])["state"] == "applied" and g.blocks == 3
    assert host.check(batches[0])["check_counts"] == {"different": 1}
    lua.execute("table.remove(e,3); table.insert(e,5,{.00425,.25,0,0,true}); e[2049][5]=true")
    options = dict(batch=1, operation=1, limit=1)
    def one(**kw):
        return host.check(batches[0], differences=dict(options, **kw))["batches"][0]["checks"][0]
    row = one()
    assert row["difference_count"] == 4 and "current" not in row["differences"][0], row
    cursor = row["next_cursor"]
    assert "receipt" not in one(cursor=cursor)["differences"][0]
    assert host.check(batches[1], differences=dict(options, cursor=cursor))["error"] == "STALE_CURSOR"
    fields = []
    while True:
        fields.extend(row["differences"])
        if "next_cursor" not in row:
            break
        row = one(cursor=row["next_cursor"])
    assert len(fields) == 4 and fields[2]["current"]["selected"]
    lua.execute("e[4000][2]=.375")
    assert one(cursor=cursor)["reason"] == "STALE_CURSOR"
    g.eguid = "BBB"
    assert one()["reason"] == "ENVELOPE_CHANGED"
    g.eguid, g.badRead = None, 0
    assert one()["reason"] == "ENVELOPE_UNAVAILABLE"
    g.badRead, g.takeGuid = None, "peer"
    assert host.check(batches[2])["batches"][0]["checks"][0]["reason"] == "STALE_TAKE"
    g.takeGuid = "take"
    unknown = dict(batches[0], plan_id="plan_"+"c"*32)
    for request, reason in ((unknown, "UNKNOWN_REQUEST"), (dict(batches[0], idempotency_key="last"), "IDEMPOTENCY_CONFLICT")):
        row, = host.check(request)["batches"]
        assert row["state"] == "unknown" and row["reason"] == reason and "writes_performed" not in row
    assert host.check(batches[0], batches[0])["error"] == "BAD_TARGETS"
    print("Historical replay stays historical. Sparse changes, selection, pagination, stale identity and key errors OK")


def conflicts(host):
    page = fixtures()
    prior = host.submit("stable", lane(0, 20))
    rollback = host.plan("rollback", patch(page, velocity=63), rename, lane(50, 60))
    g.fault = "rename"
    result = server.invoke(host, APPLY, rollback)
    assert result["state"] == "rolled_back", result
    g.fault = None
    partial = host.plan("partial", patch(page, velocity=64), rename, lane(50, 60))
    g.fault = "armed"
    result = server.invoke(host, APPLY, partial)
    assert result["state"] == "partial", result
    g.fault = g.automation = None
    unsubmitted = host.plan("later", lane(50, 60))
    del unsubmitted["idempotency_key"]
    blocked = host.plan("blocked", lane(0, 21))
    lua.execute("e[3][2]=.25")
    assert server.invoke(host, APPLY, blocked)["error"] == "PLAN_CHANGED"
    result = host.check(prior, rollback, partial, blocked, unsubmitted)
    a, b, c, d, e = result["batches"]
    assert a["outcomes"] == {"applied": [1]} and a["checks"][0]["state"] == "different"
    assert b["outcomes"] == {"restored": [1, 2], "not_executed": [3]}, b
    assert b["checks"][0]["state"] == "different"  # later partial write changed the restored source
    assert c["outcomes"] == {"remaining": [1], "restored": [2], "not_executed": [3]}, c
    assert c["checks"][0]["state"] == "unknown"  # no ownership claim from an intermediate read
    assert d["state"] == "rejected" and d["outcomes"] == {"not_executed": [1]}
    assert e["state"] == "not_submitted" and e["outcomes"] == {"not_executed": [1]}
    print("Independent historical outcomes", [b["outcomes"] for b in result["batches"]])
    # Sender may have expanded the destination first. An operation with
    # one remaining physical step is not fully restored.
    mixed = dict(state="partial", writes_performed=2, write_steps=3, journal_operations=[2, 2, 3], skipped=[1],
                 remaining_steps=[1], restored_steps=[3, 2])
    assert _batch_outcomes(mixed, 4) == dict(skipped=[1], remaining=[2], restored=[3], not_executed=[4])
    assert _batch_outcomes(dict(mixed, journal_operations=[]), 4) == dict(unknown=[1, 2, 3, 4])
    assert _batch_outcomes(dict(mixed, state="unknown"), 4) == dict(unknown=[1, 2, 3, 4])
    page = fixtures()
    skipped = host.submit("skipped", patch(page, velocity_delta=0), lane(0, 10))
    b, = host.check(skipped)["batches"]
    assert b["outcomes"] == dict(skipped=[1], applied=[2]) and b["checks"][0]["state"] == "match", b
    host.query("@ask")
    pending = host.plan("expire", patch(page, velocity=67))
    assert server.invoke(host, APPLY, pending)["state"] == "awaiting_confirmation"
    b, = host.check(pending)["batches"]
    assert b["state"] == "awaiting_confirmation" and b["checks"][0]["state"] == "unknown"
    host.query("@expire")
    b, = host.check(pending)["batches"]
    assert b["state"] == "expired" and b["outcomes"] == dict(not_executed=[1])
    host.query("@auto")
    host.query("@read")
    assert host.check(prior)["batches"][0]["reason"] == "READ_ONLY"
    host.query("@review")
    print("Already satisfied, separate preview, ASK expiry, unknown progress and retained originals OK")


def interference(host):
    page = fixtures()
    envelope = host.submit("stable-lane", lane(0, 10))
    notes = host.submit("stable-notes", patch(page, velocity=78))
    assert host.check(envelope, notes)["check_counts"] == {"match": 2}
    lua.execute(r"""
      local get=reaper.GetEnvelopePoint
      function reaper.GetEnvelopePoint(env,i)
        if i==8 then
          env[1][2]=.8125
          reaper.GetEnvelopePoint=get
        end
        return get(env,i)
      end
    """)
    b, = host.check(envelope)["batches"]
    assert b["checks"][0]["reason"] == "SNAPSHOT_CHANGED"
    assert host.check(envelope)["check_counts"] == {"different": 1}
    lua.execute(r"""
      local get=reaper.MIDI_GetAllEvts
      function reaper.MIDI_GetAllEvts(t)
        takeGuid="replacement"
        reaper.MIDI_GetAllEvts=get
        return get(t)
      end
    """)
    assert host.check(notes)["batches"][0]["checks"][0]["reason"] == "SNAPSHOT_CHANGED"
    g.takeGuid = "take"
    lua.execute(r"""
      local get=reaper.EnumProjects
      function reaper.EnumProjects(...)
        reaper.EnumProjects=get
        return {}
      end
    """)
    assert host.check(notes)["batches"][0]["checks"][0]["reason"] == "SNAPSHOT_CHANGED"
    lua.execute(r'it.raw=it.raw:gsub("\xb1\x0b\x40","\xb1\x0b\x41")')
    detail = host.check(notes, differences=dict(batch=1, operation=1))["batches"][0]["checks"][0]
    assert detail["differences"] == [dict(field="other_midi_events")]
    clear = host.submit("clear", dict(op="envelope.clear", dense=True, lane="pan", track_ref=track, start_ms=0, end_ms=10))
    assert host.check(clear)["check_counts"] == {"match": 1}
    assert host.check(envelope)["batches"][0]["checks"][0]["difference_count"] == 10
    lua.execute("table.insert(e,{.001,.5,0,0,true})")
    assert host.check(clear)["check_counts"] == {"different": 1}
    class Invalid:
        def query(self, command):
            response = host.query(command)
            if command.split()[1] == notes["plan_id"]:
                edit(response)
            return response
    for edit in (lambda d: d["_check"]["checks"][0].update(state="match"),
                 lambda d: d["_check"]["checks"][0].pop("difference_count"),
                 lambda d: d["_check"]["checks"].append(None),
                 lambda d: d["_check"]["checks"][0].update(operation_index=2),
                 lambda d: d.update(state="unknown"),
                 lambda d: d["_check"].update(project_ref="another")):
        actual = server.invoke(Invalid(), STATUS, dict(batches=[notes]))
        assert actual["check_counts"] == {"unknown": 1}, actual
    edit = lambda d: d["_check"].update(revision="r1")
    changed = server.invoke(Invalid(), STATUS, dict(batches=[envelope, notes]))
    assert changed["check_counts"] == {"unknown": 2}
    assert all(row["state"] == "applied" for row in changed["batches"])
    print("Mid-read lane edits, replacement take, project switch, clear, other MIDI and malformed checks OK")


def large(host):
    fixtures()
    raw = bytearray()
    for i in range(8192):
        raw += struct.pack("<iBI3s", int(i != 0), 0, 3, b"\x93\x3c\x40")
        raw += struct.pack("<iBI3s", 1, 0, 3, b"\x83\x3c\x00")
    raw += struct.pack("<iBI3s", 6*4096-16383, 0, 3, b"\xb0\x7b\x00")
    g.seed(4096, raw.hex())
    page = server.invoke(host, "marine_timeline_get", dict(timeline, limit=128))
    note_refs = [n["note_ref"] for n in page["notes"]]
    update = operation(page, dict(note_refs=note_refs, velocity=76))
    batch = host.submit("big", update)
    assert host.check(batch)["check_counts"] == {"match": 1}
    raw[11:128*24:24] = bytes([76])*128
    raw[7800*24+11] = 105
    g.seed(4096, raw.hex())
    delta = host.check(batch, differences=dict(batch=1, operation=1))
    row, = delta["batches"][0]["checks"]
    assert row["note_count"] == 8192 and row["difference_count"] == 1, row
    detail, = row["differences"]
    assert detail["current"]["start_ppq"] == 15600 and detail["current"]["velocity"] == 105
    print("8192-note take, multi-note write, one changed velocity at PPQ 15600 OK")
    # A larger source can still be edited. Its comparison must not evict
    # the write receipt or cause another MIDI_SetAllEvts.
    padding = bytes([0xff, 1, 5]) + bytes(50000)
    g.seed(4096, (struct.pack("<iBI", 0, 0, len(padding)) + padding + raw).hex())
    page = server.invoke(host, "marine_timeline_get", dict(timeline, limit=1))
    too_big = host.submit("-", patch(page, velocity=66))
    assert host.check(too_big)["check_counts"] == {"unknown": 1}
    old = server.invoke(host, STATUS, dict(idempotency_key="-", full=True))
    assert old["state"] == "applied" and old["verified"][0]["notes_updated"] == 1
    assert old == server.invoke(host, APPLY, dict(too_big, full=True)) and g.sets == 1
    fixtures()
    requests = [host.submit("recent"+str(i), lane(i, i+1)) for i in range(17)]
    assert host.check(*requests[1:])["check_counts"] == {"match": 16}
    evicted, = host.check(requests[0])["batches"]
    assert evicted["checks"][0]["state"] == "unknown" and evicted["outcomes"] == {"applied": [1]}
    assert server.invoke(host, STATUS, dict(idempotency_key="recent0"))["state"] == "applied"
    print("Readback cap and eviction preserve replayable historical status OK")


async def stdio(exe, demand):
    entry = StdioServerParameters(command=sys.executable, args=["-B", "-X", "utf8", str(Path(__file__).resolve()),
                                                               "--model", str(exe), str(int(demand))])
    async with stdio_client(entry) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {t.name: t for t in (await client.list_tools()).tools}
        validator = Validator(tools[STATUS].inputSchema)
        assert len(tools) == 11 and tools[STATUS].annotations.readOnlyHint
        async def call(name, **args):
            reply = await client.call_tool(name, args)
            assert not reply.isError, reply.structuredContent
            return reply.structuredContent
        assert "changes.recheck" in (await call("marine_project_get", full=True))["features"]
        batches = []
        for velocity in (85, 75):
            page = await call("marine_timeline_get", **timeline)
            plan = await call(PREVIEW, project_ref=project, operations=[patch(page, velocity=velocity)])
            args = dict(plan_id=plan["plan_id"], idempotency_key="v"+str(velocity))
            batches.append(args)
            assert (await call(APPLY, **args))["state"] == "applied"
        query = dict(batches=batches, differences=dict(batch=1, operation=1))
        validator.validate(query)
        check = await call(STATUS, **query)
        assert check["check_counts"] == dict(match=1, different=1), check
        assert check["batches"][0]["checks"][0]["differences"][0]["current"]["velocity"] == 75
        for bad in (dict(query, wait_ms=0), dict(query, idempotency_key="v75"), dict(batches=[]),
                    dict(batches=batches*9), dict(batches=[{"idempotency_key": "v75"}]),
                    dict(query, differences=dict(batch=0, operation=1)),
                    dict(query, differences=dict(batch=1, operation=1, limit=65)),
                    dict(idempotency_key="v75", differences=query["differences"])):
            assert not validator.is_valid(bad)
            refused = await client.call_tool(STATUS, bad)
            assert refused.isError and refused.structuredContent["error"] == "INVALID_ARGUMENTS", refused
        assert (await call(STATUS, idempotency_key="v85", full=True))["state"] == "applied"
        print("stdio", "on demand" if demand else "full", "status, current values and incompatible inputs OK")


def compile_model(path):
    for name in ("review_win.inc", "replay_win.inc", "listen_cue_win.inc"):
        source = ROOT/"src/mcp"/name
        if source.exists():
            shutil.copyfile(source, path/name)
    for name in ("review_ui_win.inc", "render_win.inc"):
        (path/name).touch()
    (path/"driver.cpp").write_text(DRIVER, encoding="utf8")
    subprocess.run(["g++", "-std=c++17", "-static", "driver.cpp", "-o", "probe.exe"], cwd=path, check=True)
    return path/"probe.exe"


if __name__ == "__main__":
    assert __debug__
    if "--model" in sys.argv:
        with model(Path(sys.argv[-2])) as host:
            fixtures()
            server.Bridge = lambda profile: host
            asyncio.run(server.run(Path(), bool(int(sys.argv[-1]))))
    else:
        with tempfile.TemporaryDirectory() as folder:
            exe = compile_model(Path(folder))
            with model(exe) as host:
                check(host)
                conflicts(host)
                interference(host)
                large(host)
            for demand in (False, True):
                asyncio.run(stdio(exe, demand))
