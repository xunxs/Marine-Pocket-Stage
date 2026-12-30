"""Public phrase requests through the real schemas and assembled Actions, no installed profile."""
import re
from copy import deepcopy

from jsonschema import Draft202012Validator as Validator

from check_mcp_note_bounds import PPQ, SOURCE, packet, ref, seed
from check_mcp_relative_notes import Memory, g, item, lua, operation, prepare, project, query, server, wire
from marine_errors import _argument_error, _error_next_step
from marine_schema import DECK_POINT, PREVIEW, catalog_for, definition


READ = "marine_timeline_get"
APPLY = "marine_changes_apply"
STATUS = "marine_changes_status"
full, small = [{t.name: Validator(t.inputSchema) for t in catalog_for(True, compact, deck=True)}
               for compact in (False, True)]
W = dict(start_ppq=102, end_ppq=106)
LAB = dict(project_ref=project, view="notes", item_ref=item)
SETUP = """
local r=reaper
function r.GetProjectTimeOffset() return 0 end
function r.TimeMap2_timeToBeats(_,s) return 1,0 end
function r.TimeMap_GetTimeSigAtTime() return 4,4,120 end
function r.MIDI_EnumSelNotes(t,j)
  for i=j+1,#t.notes-1 do if t.notes[i+1][1] then return i end end
  return -1
end
cue={B_ISREGION=1,I_NUMBER=9,D_STARTPOS=.5+102/7680,D_ENDPOS=.5+106/7680,
     B_HIDDEN=0,B_VISIBLE=1,B_UISEL=1,P_NAME="Phrase",GUID=string.rep("A",32)}
function r.CountProjectMarkers() return 1 end
function r.GetRegionOrMarker(_,i) return i==0 and cue end
function r.GetRegionOrMarkerInfo_Value(_,x,k) return x[k] end
function r.GetSetRegionOrMarkerInfo_String(_,x,k,s,w) assert(not w);return true,x[k] end
"""


def request(bridge, name, args):
    before = deepcopy(args)
    full[name].validate(args)
    small[name].validate(args)
    result = _error_next_step(server.invoke(bridge, name, args))
    assert before == args, "argument mutated"
    return result


def refuse(name, args):
    error = next(full[name].iter_errors(args), None)
    assert error, args
    result = _argument_error(name, args, error)
    assert result["error"] == "INVALID_ARGUMENTS" and result["reason"], result
    return result


def contexts():
    seed()
    lua.execute(SETUP)

    class ReadBridge(Memory):
        def query(self, command, ref=None):
            # Same wire alphabet as ask() in host_win.cpp. A command the
            # Lua parser understands must also reach it on Win64.
            assert re.fullmatch(r"[0-9A-Za-z_ ,-]+", command), command
            return super().query(command, ref)

    mem = ReadBridge()

    def page(**kw):
        return request(mem, READ, {**LAB, "within": W, **kw})

    middle = page()
    assert [r["within"] for r in middle["notes"]] == ["crossing", "inside", "inside", "crossing"]
    assert "_note_stamp" not in middle["item"] and all("note_ref" in n for n in middle["notes"])
    assert page(view="selected_notes")["notes"] == middle["notes"][1:2]
    assert page(channel=4)["notes"] == middle["notes"][1:2]
    batch = request(mem, READ, dict(project_ref=project, item_refs=[item], within=W, view="notes"))
    assert batch["failed_count"] == 0 and batch["results"][0]["notes"] == middle["notes"]
    assert batch["results"][0]["note_window"] == middle["note_window"]
    assert page(within=dict(start_ms=500+102*500/PPQ, end_ms=500+106*500/PPQ))["notes"] == middle["notes"]
    context = dict(W, before_ms=1, after_ms=1)
    first = page(within=context, limit=2)
    second = page(within=context, limit=4, cursor=first["next_cursor"])
    assert [e["within"] for e in first["notes"] + second["notes"]] == [
        "before", "crossing", "inside", "inside", "crossing", "after"]
    assert first["total"] == 6 and "next_cursor" not in second
    assert page(within=W, cursor=first["next_cursor"])["error"] == "STALE_CURSOR"
    assert page(within=dict(start_ms=0, end_ms=21000))["total"] == 6
    assert page(within=dict(start_ms=5600, end_ms=9000))["total"] == 0
    for bad in (dict(start_ms=0, end_ms=0), dict(start_ppq=104, end_ppq=102)):
        assert page(within=bad)["error"] == "INVALID_NOTE_WINDOW"
    for bad in (dict(start_ms=10), dict(start_ppq=50), dict(W, region_ref="selected"),
                dict(W, end_ms=30), {}, dict(W, keep_note_refs=[ref(middle)])):
        refuse(READ, dict(LAB, within=bad))
    for bad in (dict(note_refs=False), W, dict(view="items")):
        refuse(READ, dict(LAB, within=W) | bad)

    selected = page(within=dict(region_ref="selected"), limit=1)
    region = selected["note_window"]["region_ref"]
    assert "_u_" in region and page(within=dict(region_ref=region))["notes"] == middle["notes"]
    g.cue.B_UISEL = 0
    assert page(within=dict(region_ref=region))["error"] == "REGION_SELECTION_CHANGED"
    assert page(within=dict(region_ref="selected"))["error"] == "NO_SELECTED_REGION"
    g.cue.B_UISEL = 1
    g.cue.D_ENDPOS = 11
    assert page(within=dict(region_ref=region))["error"] == "REGION_CHANGED"
    assert page(within=dict(region_ref="selected"))["total"] == 5
    assert page(within=dict(region_ref="selected"), cursor=selected["next_cursor"])["error"] == "STALE_CURSOR"
    # A silent raw change during projection cannot yield a stale successful read.
    lua.execute("""local old=reaper.TimeMap_GetTimeSigAtTime
    reaper.TimeMap_GetTimeSigAtTime=function(...)
      takeGuid="changed";reaper.TimeMap_GetTimeSigAtTime=old;return old(...)
    end""")
    assert page()["error"] == "SNAPSHOT_CHANGED"
    assert g.sets == g.blocks == 0
    # At 120 BPM the inverse host map gives 71.99999999999996 and
    # 288.00000000000006. Touching these edges is not intersection.
    seed([(48, 0, "903350"), (72, 0, "803300"), (120, 0, "903c4b"), (240, 0, "803c00"),
          (288, 0, "903740"), (312, 0, "803700"), (5760, 0, "b07b00")], 960)
    for window in (dict(start_ppq=120, end_ppq=240), dict(start_ms=562.5, end_ms=625)):
        assert page(within=dict(window, before_ms=25, after_ms=25))["total"] == 1
        assert page(within=dict(window, before_ms=26, after_ms=26))["total"] == 3
    print("Source overlap vs onset, timed context, batch, selection, cursors, region drift and late take change OK")


def window_protections():
    # Context, editability and visibility are independent. A trimmed item
    # can still have the complete source, including notes after its end.
    seed()
    g.it.D_LENGTH = 104.9 * .5 / PPQ
    page = request(Memory(), READ, dict(LAB, within=dict(start_ppq=0, end_ppq=200)))
    assert all(n["within"] == "inside" for n in page["notes"])
    assert [n["fully_in_item"] for n in page["notes"]] == [True, True, True, True, False, False]
    # The empty replacement has no new notes but can carry many protected
    # references. It must use the MIDI size allowance, just like a patch.
    count = 1401
    events = [event for i in range(count) for event in ((i*2, 0, "903c50"), (i*2+1, 0, "803c00"))]
    seed([*events, (PPQ*6, 0, "b07b00")])
    read = dict(LAB, within=dict(start_ppq=0, end_ppq=2*count))
    page = request(Memory(), READ, read)
    refs = [note["note_ref"] for note in page["notes"]]
    while "next_cursor" in page:
        page = request(Memory(), READ, dict(read, cursor=page["next_cursor"]))
        refs.extend(note["note_ref"] for note in page["notes"])
    assert len(refs) == len(set(refs)) == count
    clear = operation(page)
    del clear["edits"]
    clear.update(within=dict(read["within"], keep_note_refs=refs[:-1]), replace_within=[])
    plan = request(Memory(), PREVIEW, dict(project_ref=project, operations=[clear]))
    assert plan["changes"][0]["notes_removed"] == 1 and g.sets == g.blocks == 0, plan
    print("Trimmed item visibility and large protected list with empty replacement OK")


def edits():
    src = seed()
    k1, k2, k3 = ref(src, 100), ref(src), ref(src, 108)
    def preview(step, **extra):
        return request(Memory(), PREVIEW, dict(project_ref=project, operations=[step], **extra))

    def update(*entries, within=W):
        return dict(operation(src, *entries), within=within)

    def invalid(step):
        return refuse(PREVIEW, dict(project_ref=project, operations=[step]))

    edit = dict(note_ref=k2, velocity=73)
    target = update(edit, within=dict(W, allow=["velocity"], keep_note_refs=[k1, k3]))
    assert preview(target)["changes"][0]["note_window"]["keep_count"] == 2
    assert preview(update(dict(note_refs=[k2, k3], pitch=69)))["path"] == ["operations", 0, "edits", 0, "note_refs", 1]
    assert preview(update(edit, within=dict(keep_note_refs=[k2])))["error"] == "NOTE_PROTECTED"
    stale = "n" + "f"*16 + k1[17:]
    assert preview(update(edit, within=dict(keep_note_refs=[k1, stale])))["path"] == [
        "operations", 0, "within", "keep_note_refs", 1]
    assert preview(update(edit, within=dict(allow=["onset"])))["path"] == ["operations", 0, "edits", 0, "velocity"]
    for bad in (dict(W, keep_note_refs=[k2, k2]), dict(W, allow=["remove", "remove"]), dict(W, allow=[]),
                dict(W, allow=["chord"]), dict(W, start_ms=50), {}, dict(before_ms=2)):
        invalid(update(edit, within=bad))
    for bad in (dict(start_ppq=100), dict(duration_ms=10), dict(start_ms=500, end_ppq=104),
                dict(start_ppq=103, end_ppq=104, shift_ms=1), dict(start_ms=1, duration_ms=1, tick=3),
                dict(start_ms=103, duration_ms=1, start_ppq=102)):
        invalid(update(dict(edit, **bad)))
    assert preview(update(dict(edit, start_ppq=103, end_ppq=102)))["error"] == "INVALID_NOTE"
    assert g.blocks == g.sets == 0
    commit, _ = prepare(wire(target))
    import json
    actual = json.loads(query(commit))
    expected = SOURCE.copy()
    expected[7] = (103, 3, "933c49")
    assert g.physical() == packet(expected) and g.blocks == g.sets == 1
    assert server._brief(actual, APPLY, {})["verified"][0]["note_window"]["keep_count"] == 2

    src = seed()
    op = operation(src)
    del op["edits"]
    new = dict(start_ms=102*500/PPQ, duration_ms=500/PPQ, channel=4, pitch=60, velocity=97)
    fill = dict(op, within=dict(W, keep_note_refs=[ref(src, 103, 3)]), replace_within=[new])
    assert Validator(definition("item.edit_notes")).is_valid(fill)
    invalid(dict(fill, edits=[edit]))
    invalid(dict(fill, within={"allow": ["remove"]}))
    invalid(dict(fill, replace_within=[dict(new, insert=True)]))
    assert preview(dict(fill, replace_within=[]))["changes"][0]["notes_removed"] == 1
    assert preview(dict(fill, within=dict(W, allow=["insert"])))["path"] == ["operations", 0, "replace_within"]
    result = preview(fill)["changes"][0]
    assert result["notes_inserted"] == result["notes_removed"] == 1 and result["replace_within"] is True
    commit, _ = prepare(wire(fill))
    receipt = server._brief(json.loads(query(commit)), APPLY, {})
    assert receipt["state"] == "applied" and receipt["verified"][0]["replace_within"]
    after = request(Memory(), READ, dict(LAB, within=W))
    assert [(r["start_ppq"], r["velocity"]) for r in after["notes"]] == [(101,78),(102,97),(103,98),(104,101)]
    print("Exact boundaries, field denials, grouped error locations, byte equality, empty and populated replacement OK")


def cues():
    key = "test_clip"
    plan = "plan_" + "3"*32
    link = dict(plan_id=plan, idempotency_key=key)
    wanted = dict(link, round=1, offset_ms=20, end_offset_ms=210)
    args = dict(project_ref=project, listen_cue=wanted)
    row = dict(state="offered", revision=1, position="master", source="project", round=1,
               start_ms=520, duration_ms=250, offset_ms=20, end_offset_ms=210, project_ms=540, project_end_ms=730)
    sent = []

    class Stub:
        def query(self, cmd):
            sent.append(cmd)
            if cmd.startswith("status "):
                return dict(link, project_ref=project, state="candidate", writes_performed=0, round=1, listen_cue=row)
            return dict(link, project_ref=project, listen_cue=row)

    host = Stub()
    assert request(host, DECK_POINT, args)["state"] == "offered"
    assert sent == [f"cue {project} {plan} {key} 0 1 20 210"]
    assert request(host, STATUS, dict(idempotency_key=key))["listen_cue"] == row
    for bad in (dict(track_ref=item.split("_i_")[0]), dict(reference={}), dict(listen_cue=dict(wanted, withdraw=True)),
                dict(listen_cue=dict(link, withdraw=True))):
        refuse(DECK_POINT, dict(args, **bad))
    short = request(host, DECK_POINT, dict(args, listen_cue=dict(wanted, end_offset_ms=20)))
    assert short["error"] == "INVALID_RANGE" and "duration_ms" in short["next_step"]
    # An offset can pass the schema yet exceed this particular audio file.
    # Return an actionable refusal, never retry or fetch it as a side effect.
    for code, hint in (("INVALID_RANGE", "duration_ms"), ("NOT_AUTHORIZED", "active comparison"),
                       ("WRONG_CLIENT", "original client")):
        sent.clear()

        class Denied:
            def query(self, cmd):
                sent.append(cmd)
                return {"error": code}

        error = request(Denied(), DECK_POINT, args)
        assert error["error"] == code and hint in error["next_step"] and len(sent) == 1, error
        if code == "INVALID_RANGE":
            assert error["path"] == ["listen_cue", "end_offset_ms"]
    assert "mcp_client" in _error_next_step({"error": "AUDIO_NOT_AUTHORIZED"})["next_step"]
    for change in ({"position":"unknown"}, {"extra": 1}, {"round": 2}, {"revision": True},
                   {"project_ms": 1040}, {"duration_ms": 209}, {"end_offset_ms": 0}):
        saved = row
        row = dict(row, **change)
        assert request(host, DECK_POINT, args)["error"] == "INVALID_RESPONSE"
        assert request(host, STATUS, dict(idempotency_key=key))["error"] == "INVALID_RESPONSE"
        row = saved
    row = dict(state="withdrawn", revision=2)
    result = request(host, DECK_POINT, dict(args, listen_cue=dict(link, withdraw=True, revision=1)))
    assert sent[-1] == f"cue {project} {plan} {key} 1 withdraw" and result["listen_cue"] == row
    print("Offer vs approval, exact version and window checks, malformed status and withdrawal OK")


if __name__ == "__main__":
    assert __debug__
    contexts()
    window_protections()
    edits()
    cues()
