"""Arrange selection through the assembled Action, mock host, copy planner and local stdio."""
import asyncio
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator as Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from check_mcp_contract import Capture
from check_mcp_selected_notes import A, B, ARGS, PROJECT, REFS, ROOT, TOOL, TRACKS, Host, patch, server

PICK = dict(ARGS, selected_items=True)
NOTES = dict(PICK, view="notes")
MODEL = """
local r=reaper
editor,selection=nil,{1,2,3,18,19,20}
blocks,sets=0,0
function r.CountSelectedMediaItems(p) assert(p==project);return #selection end
function r.GetSelectedMediaItem(p,j) assert(p==project);return items[selection[j+1]] end
function r.IsMediaItemSelected(it)
  for _,j in ipairs(selection) do if items[j]==it then return true end end
  return false
end
function r.Undo_BeginBlock2() blocks=blocks+1;if before then before() end end
function r.Undo_EndBlock2(_,s) title=s end
function r.Undo_CanUndo2() return title end
function r.PreventUIRefresh() end
function r.UpdateItemInProject() if refresh then refresh() end end
function r.MIDI_SetAllEvts(t,raw)
  sets=sets+1
  t.raw=raw
  if sets==1 and after then after() end
  return true
end
"""


class ArrangeHost(Host):
    def __init__(self, profile=ROOT):
        super().__init__(profile)
        self.lua.execute(MODEL)

    def raw(self, command):
        self.env.request = self.session + " 0 " + command
        self.env.reply = None
        self.action()
        return self.env.reply

    def prepare(self, *ops):
        result = server.preview(Capture(True), PROJECT, dict(operations=list(ops)))
        body = result["command"].removeprefix("batch ")
        proof, preview, title = self.raw("prepare " + body).split("\n", 2)
        assert self.raw(f"verify {proof} {body}").split("\n", 2)[2] == json.loads(preview)["confirmation_text"] == title
        assert self.env.blocks == self.env.sets == 0
        return f"commit {proof} {body}"


def read_pages():
    h = ArrangeHost()
    assert h.call() == {"error": "NO_ACTIVE_MIDI_EDITOR"}
    ctx = h.query("project read - context selected_items")["context"]["selected_items"]
    selected = h.page(**PICK)
    assert h.env.editors == 0 and selected["scope"] == dict(source="selected_items", total=6)
    rows = selected["results"]
    assert [row.get("item", row)["item_ref"] for row in rows] == [row["item_ref"] for row in ctx["rows"]]
    assert selected["failed_count"] == 3
    assert [row["reason"] for row in rows[3:]] == ["NO_ACTIVE_TAKE", "NOT_MIDI", "MIDI_UNAVAILABLE"]
    assert [row["total"] for row in rows[:3]] == [2, 3, 0]
    # Lua 5.4 serializes a shorter decimal than Lua 5.5.
    assert abs(rows[0]["notes"][0]["project_seconds"] - (2 + 13/1920)) < 1e-12
    assert abs(rows[0]["notes"][1]["project_end_qn"] - (4 + 685/960)) < 1e-12
    assert all(row["item"]["note_snapshot"].startswith("s") and "_note_stamp" not in row["item"] for row in rows[:3])
    assert h.page(**PICK, start_ppq=13, end_ppq=683, channel=3)["results"][0]["notes"] == rows[0]["notes"][:1]
    assert h.page(**NOTES, start_ppq=13, end_ppq=683, channel=3)["results"][0]["total"] == 9
    collected = [[], [], []]
    args = NOTES.copy()
    for limit in (1, 2, 13, 128):
        page = h.page(**args, limit=limit, full=limit == 2)
        assert h.env.editors == 0 and page["results"][3:] == rows[3:]
        for target, row in zip(collected, page["results"][:3], strict=True):
            assert row["offset"] == len(target)
            target.extend(row["notes"])
        if "next_cursor" not in page:
            break
        args["cursor"] = page["next_cursor"]
    assert "next_cursor" not in page and list(map(len, collected)) == [141, 3, 0]
    for notes, row in zip(collected, rows[:3], strict=True):
        assert [note for note in notes if note["selected"]] == row["notes"]
    assert h.page(**PICK, note_refs=True, full=True)["results"] == rows
    for full in (False, True):
        compact = h.page(**NOTES, note_refs=False, full=full)["results"][0]
        event = compact["notes"][0]
        assert "note_snapshot" not in compact["item"] and "note_ref" not in event
        assert ("project_seconds" in event) == full and ("selected" in event) == full
    h.lua.execute("selection={4};editor={};order={2}")
    assert h.page()["scope"]["active_item_ref"] == B
    ambiguous, = h.page(**PICK)["results"][0]["notes"]
    assert ambiguous["ambiguous"] and "note_ref" not in ambiguous and h.env.editors == 0
    h.lua.execute("selection={}")
    for args in (PICK, NOTES):
        empty = h.page(**args)
        assert empty["results"] == [] and empty["scope"]["total"] == empty["failed_count"] == 0
        assert h.env.reads == h.env.editors == 0 and "next_cursor" not in empty
    h.lua.execute("selection={1,2};items[3].guid=items[1].guid")
    duplicate = h.page(**NOTES)
    assert duplicate["failed_count"] == 1 and duplicate["results"][0] == dict(item_ref=A, reason="AMBIGUOUS_ITEM")
    assert duplicate["results"][1]["item"]["item_ref"] == B
    print("Ordered active takes, mixed failures, editor independence, zero selection, filters, time, compact and interleaved pages OK")


def guards():
    h = ArrangeHost()
    h.lua.execute("selection={1,2}")
    explicit = h.page(item_refs=[A, B], limit=1)["next_cursor"]
    cur = h.page(**PICK, limit=1)["next_cursor"]
    all_notes = h.page(**NOTES, limit=1)["next_cursor"]
    calls = h.calls
    for args in (dict(item_ref=A), dict(item_refs=[A]), dict(track_ref=TRACKS[0]), dict(note_refs=False),
                 dict(selected_items=False), dict(selected_items=1), dict(view="markers"), dict(view="cc"),
                 dict(view="items"), dict(view="midi_digest"), dict(view="pitch_bend")):
        assert h.call(**dict(PICK, **args)) == {"error": "BAD_TARGETS"}
    for args in (dict(PICK, cursor=explicit), dict(PICK, cursor=all_notes), dict(PICK, cursor=cur, channel=2),
                 dict(NOTES, cursor=all_notes, note_refs=False), dict(ARGS, cursor=cur)):
        assert h.call(**args) == {"error": "STALE_CURSOR"}
    assert h.calls == calls
    for change in ("selection={2,1}", "selection={1,3}", "selection={1}", "selection={}", "selection={1,2,19}"):
        h.lua.execute(change)
        for args, cursor in ((PICK, cur), (NOTES, all_notes)):
            assert h.call(**args, cursor=cursor) == {"error": "STALE_CURSOR"}
        assert h.page(item_refs=[A, B], cursor=explicit)["results"][0]["offset"] == 1
    for args in (PICK, NOTES, dict(NOTES, note_refs=False, full=True)):
        for edit in ("selection={1,3}", "items[1].take=takes[2]", "takes[1].guid='changed'",
                     "takes[2].raw='changed'", "items[1].chunk='changed'"):
            h.lua.execute("reset();selection={1,2};inject=function() " + edit + " end")
            assert h.call(**args, limit=1) == {"error": "SNAPSHOT_CHANGED"}, (args, edit)
    for state, code in (("selection={1,1}", "AMBIGUOUS_ITEM"), ("items[1].foreign=true", "SNAPSHOT_CHANGED"),
                        ("for j=1,17 do selection[j]=j end", "SELECTED_ITEMS_LIMIT"),
                        ("reaper.CountSelectedMediaItems=nil", "SELECTED_ITEMS_UNAVAILABLE"),
                        ("selection={};reaper.IsMediaItemSelected=nil", "SELECTED_ITEMS_UNAVAILABLE"),
                        ("function reaper.IsMediaItemSelected() return 0 end", "SNAPSHOT_CHANGED"),
                        ("function reaper.CountSelectedMediaItems() return 0.5 end", "SELECTED_ITEMS_UNAVAILABLE")):
        h = ArrangeHost()
        h.lua.execute(state)
        assert h.call(**NOTES) == {"error": code} and h.env.reads == 0
    h = ArrangeHost()
    h.lua.execute("for j=1,16 do selection[j]=j end")
    assert h.page(**NOTES, limit=128)["scope"]["total"] == 16
    h.lua.execute("reaper.MIDI_EnumSelNotes=nil")
    assert h.page(**PICK)["failed_count"] == 16 and h.page(**NOTES)["failed_count"] == 0
    for change in (lambda d: d.pop("selected_item_refs"), lambda d: d["selected_item_refs"].reverse(),
                   lambda d: d["selected_item_refs"].append(A), lambda d: d["results"][0]["item"].pop("note_snapshot"),
                   lambda d: d["results"][0]["item"].update(note_snapshot="m"+"0"*16),
                   lambda d: d["results"][0]["notes"][0].pop("project_seconds"),
                   lambda d: d["results"][0]["notes"][0].pop("note_ref")):
        h.corrupt = change
        assert h.call(**NOTES) == {"error": "INVALID_RESPONSE"}
    for code in ("BAD_QUERY", "BAD_TARGETS", "STALE_ITEM"):
        h.corrupt = lambda d: d.update(error=code)
        assert h.call(**NOTES) == {"error": "SELECTED_ITEMS_UNAVAILABLE"}
    print("Mixed targets, cursor sources, UI/source drift, unsupported APIs, selection limit and malformed responses OK")


def edits():
    def start():
        h = ArrangeHost()
        h.lua.execute("selection={1,2};a,b=takes[1].raw,takes[2].raw")
        return h, *map(patch, h.page(**PICK)["results"])

    h, first, second = start()
    explicit = patch(h.page(item_ref=A))
    assert explicit["item_version"] == first["item_version"] and explicit["note_snapshot"].startswith("m")
    assert explicit["edits"][0]["note_ref"] != first["edits"][0]["note_ref"]

    def preview(*ops):
        return server.invoke(h, server.PREVIEW, dict(project_ref=PROJECT, operations=list(ops)))

    assert preview(first, second)["state"] == "previewed"
    assert preview(dict(first, edits=explicit["edits"]))["error"] == "STALE_NOTE"
    h.lua.execute("selection={1,3}")
    assert preview(first)["error"] == "STALE_NOTE" and preview(second)["error"] == "STALE_ITEM_SELECTION"
    assert preview(explicit)["state"] == "previewed"
    h.lua.execute("selection={1,2};takes[1].notes[137][1]=false;pack(takes[1])")
    stale = preview(first)
    assert stale["error"] == "STALE_NOTE" and stale["details"]["selection_only_changed"] and not h.env.sets
    fresh = patch(h.page(**PICK)["results"][0])
    stale = preview(dict(fresh, edits=first["edits"]))
    assert stale["details"]["selection_only_changed"] and stale["details"]["compared"] == "two_reads"

    for change, reason in (("selection={1,3}", "STALE_NOTE"), ("selection={2}", "STALE_ITEM_SELECTION"),
                           ("function reaper.CountSelectedMediaItems() error('unavailable') end", "SELECTED_ITEMS_UNAVAILABLE"),
                           ("before=function() selection={1} end", "STALE_ITEM_SELECTION")):
        h, first, second = start()
        command = h.prepare(first, second)
        h.lua.execute(change)
        refused = json.loads(h.raw(command))
        assert refused["state"] == "rejected" and refused["error"] == reason
        assert refused["writes_performed"] == h.env.sets == 0

    h, first, second = start()
    command = h.prepare(first, second)
    receipt = json.loads(h.raw(command))
    assert receipt["state"] == "applied" and receipt["writes_performed"] == h.env.sets == 2
    assert h.lua.eval("takes[1].raw~=a and takes[2].raw~=b")

    h, first, _ = start()
    unselected = patch(h.page(item_ref=REFS[4]))
    h.lua.execute("original=takes[5].raw")
    receipt = json.loads(h.raw(h.prepare(unselected, first)))
    assert [row["item_ref"] for row in receipt["verified"]] == [REFS[4], A]
    assert h.lua.eval("takes[5].raw~=original and takes[1].raw~=a and takes[2].raw==b")

    h, first, second = start()
    explicit = patch(h.page(item_refs=[B])["results"][0])
    command = h.prepare(explicit)
    h.lua.execute("selection={3};reaper.CountSelectedMediaItems=nil")
    assert json.loads(h.raw(command))["state"] == "applied" and h.env.sets == 1

    # Reading an explicit second target can invalidate an earlier, satisfied
    # selection-bound edit even though neither target requires a write.
    h, first, _ = start()
    explicit = patch(h.page(item_ref=REFS[4]))
    first["edits"][0]["velocity"] = explicit["edits"][0]["velocity"] = 75
    plan = dict(project_ref=PROJECT, operations=[first, explicit])
    assert server.invoke(h, server.PREVIEW, plan)["state"] == "already_satisfied"
    h.lua.execute("""
        local get=reaper.MIDI_GetAllEvts
        function reaper.MIDI_GetAllEvts(t,...)
          if t==takes[5] then selection={2} end
          return get(t,...)
        end
    """)
    refused = server.invoke(h, server.PREVIEW, plan)
    assert refused["error"] == "STALE_ITEM_SELECTION" and refused["writes_performed"] == h.env.sets == 0

    for mode in ("during", "satisfied", "final"):
        h, first, second = start()
        if mode == "satisfied":
            first["edits"][0]["velocity"] = 75
            second = patch(h.page(item_ref=B))
        command = h.prepare(first) if mode == "final" else h.prepare(first, second)
        h.lua.execute("after=function() selection={1,3} end")
        refused = json.loads(h.raw(command))
        assert refused["state"] == "rolled_back" and refused["error"] == "STALE_ITEM_SELECTION", refused
        assert refused["restored_steps"] == [1] and refused["remaining_steps"] == [] and h.env.sets == 2
        assert h.lua.eval("takes[1].raw==a and takes[2].raw==b and selection[2]==3")
    h, first, second = start()
    command = h.prepare(first, second)
    h.lua.execute("refresh=function() selection={3};takes[1].raw='third party' end")
    partial = json.loads(h.raw(command))
    assert partial["state"] == "partial" and partial["remaining_steps"] == [1] and h.env.sets == 1
    assert h.lua.eval("takes[1].raw=='third party' and takes[2].raw==b")
    print("Selection-bound and explicit edits, mixed identities, precommit, satisfied edits, rollback and takeover OK")


def audition():
    from check_mcp_relative_notes import g, lua, Memory, packet, patch, project, query, rejected, seed
    from check_mcp_note_audition import plan, propose, setup_copy, write
    copy = setup_copy()
    lua.execute("""
        selected=true
        function reaper.CountSelectedMediaItems() return selected and 1 or 0 end
        function reaper.GetSelectedMediaItem(_,i) assert(selected and i==0);return it end
        function reaper.IsMediaItemSelected(x) return selected and x==it end
    """)
    for relative in (False, True):
        seed()
        row, = server.invoke(Memory(), TOOL, dict(NOTES, project_ref=project))["results"]
        op = patch(row, velocity_delta_range=[-12, 0]) if relative else patch(row, velocity=70)
        cmd, proof, _ = plan(op, options=write)
        values = server.packed([-10]) if relative else "-"
        body, trial = propose(f"{proof} {values} {cmd}")
        results = trial["scope"]["ranges" if relative else "fixed_note_results"]
        assert results[0]["note_ref"] == op["edits"][0]["note_ref"]
        request = project[2:] + " 0 trial " + body
        g.selected = False
        rejected("trial " + body, "STALE_ITEM_SELECTION")
        rejected("choose " + body, "STALE_ITEM_SELECTION")
        # Same requested destination, different physical source: the copy must reject even a fixed edit.
        g.takeGuid = "other"
        assert copy(request, lua.table()).error == "PLAN_CHANGED" and not g.sets
        if not relative:
            seed(velocity=81)
            assert copy(request, lua.table()).error == "PLAN_CHANGED" and not g.sets
        seed()
        assert copy(request, lua.table()).state == "applied" and g.physical() == packet(960, 2640, 120, 70)
        seed()
        g.selected = True
        assert json.loads(query("choose " + body))["state"] == "applied"
        assert g.physical() == packet(960, 2640, 120, 70)
    print("Fixed and ranged auditions, live selection rechecks, worker without UI and changed source proof OK")


async def stdio(light):
    args = ["-B", "-X", "utf8", str(Path(__file__).resolve()), "serve"]
    params = StdioServerParameters(command=sys.executable, args=args + (["--on-demand"] if light else []))
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(args, error=None, name=TOOL):
            reply = await client.call_tool(name, args)
            data = reply.structuredContent
            assert reply.isError == bool(error) and data.get("error") == error, (args, data)
            assert data == json.loads(reply.content[0].text)
            return data

        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert len(tools) == 8 and tools[TOOL].annotations.readOnlyHint
        schema = Validator(tools[TOOL].inputSchema)
        for args in (PICK, NOTES, dict(NOTES, note_refs=False)):
            schema.validate(args)
        for args in (dict(PICK, item_ref=A), dict(PICK, item_refs=[B]), dict(PICK, note_refs=False),
                     dict(NOTES, view="cc"), dict(NOTES, selected_items=False), dict(project_ref=PROJECT, selected_items=True)):
            assert not schema.is_valid(args)
            bad = await call(args, "INVALID_ARGUMENTS")
            assert "selected_items" in bad["reason"]
        assert "selected_items=true" in (await call(ARGS, "NO_ACTIVE_MIDI_EDITOR"))["next_step"]
        for args in (NOTES, PICK):
            page = await call(dict(args, limit=1))
            more = await call(dict(args, limit=1, cursor=page["next_cursor"]))
            assert more["results"][1]["notes"][0]["selected"]
            edit = patch(page["results"][0])
            plan = await call(dict(project_ref=PROJECT, operations=[edit]), name=server.PREVIEW)
            assert plan["state"] == "previewed" and plan["writes_performed"] == 0 and "plan_id" not in plan
    print("Read-only SDK catalog, schema, errors, read -> preview:", "on demand" if light else "full")


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        server.Bridge = ArrangeHost
        asyncio.run(server.run(ROOT, "--on-demand" in sys.argv))
    else:
        read_pages()
        guards()
        edits()
        audition()
        for light in (False, True):
            asyncio.run(stdio(light))
