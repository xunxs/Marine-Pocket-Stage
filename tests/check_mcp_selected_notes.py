"""Selected MIDI notes from a synthetic project through the assembled Action, bridge and stdio."""
import asyncio
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator
from lupa import LuaRuntime
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/mcp"))
import server
from build_lab import assemble_action

TOOL, PROJECT = "marine_timeline_get", "p_" + "a" * 32
ARGS = dict(project_ref=PROJECT, view="selected_notes")
TRACKS = ["t_" + PROJECT[2:14] + "_" + letter * 32 for letter in "BC"]
REFS = [TRACKS[i % 2] + f"_i_{i+1:032X}" for i in range(21)]
A, B, C, D = REFS[:4]

MODEL = r"""
local r={}
reaper=r
local function zero() return 0 end
r.defer,r.set_action_options,r.CountTempoTimeSigMarkers,r.GetProjectTimeOffset=zero,zero,zero,zero
r.GetPlayState,r.IsProjectDirty,r.GetCursorPosition=zero,zero,zero
function r.MarineRead_Claim() return request end
function r.MarineRead_Reply(s) reply=s end
function r.EnumProjects() return project end
function r.GetProjectStateChangeCount() return rev end
function r.GetProjectName() return "Generated" end
function r.GetProjectLength() return 48 end
function r.GetAppVersion() return "model" end
function r.GetExtState() return "" end
function r.time_precise() return now end
function r.CountTracks() return 2 end
function r.GetTrack(_,j) return tracks[j+1] end
function r.GetTrackGUID(t) return t.guid end
function r.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function r.GetSetMediaTrackInfo_String(t,k,_,set) assert(not set);return true,"Keys" end
function r.GetParentTrack() end
function r.CountTrackMediaItems() return 10 end
function r.GetTrackMediaItem(t,j) return items[2*j+t.IP_TRACKNUMBER] end
function r.CountMediaItems() return #items end
function r.GetMediaItem(_,j) return items[j+1] end
function r.GetMediaItemTrack(it) return it.track end
function r.GetActiveTake(it) return it.take end
function r.GetTake(it,j) assert(j==0);return it.take end
function r.CountTakes(it) return it.take and 1 or 0 end
function r.GetMediaItemTake_Item(t) return t.it end
function r.TakeIsMIDI(t) return t.it.id~=19 end
function r.GetSetMediaItemInfo_String(it,k,_,set) assert(not set);return true,it.guid end
function r.GetSetMediaItemTakeInfo_String(t,k,_,set)
  assert(not set)
  return true,k=="P_NAME" and t.name or t.guid
end
function r.GetMediaItemInfo_Value(it,k) return it[k] or 0 end
r.GetMediaItemTakeInfo_Value=r.GetMediaItemInfo_Value
function r.GetItemStateChunk(it) return true,it.chunk end
function r.GetMediaItemTake_Source(t) return t end
function r.GetMediaSourceLength() return 4,true end
function r.GetMediaSourceType() return "MIDI" end
function r.GetMediaSourceFileName() return "" end
function r.TimeMap_GetTimeSigAtTime() return 4,4,bpm end
function r.TimeMap2_timeToQN(_,s) return 2*s end
function r.TimeMap2_timeToBeats(_,s) return s*2%4,math.floor(s/2) end
function r.MIDI_GetPPQPosFromProjQN(t,q) return (q-2*t.it.D_POSITION)*960 end
function r.MIDI_GetProjQNFromPPQPos(t,j) return 2*t.it.D_POSITION+j/960 end
function r.MIDI_GetProjTimeFromPPQPos(t,j)
  if j>0 and t==takes[1] and inject then inject();inject=nil end
  return t.it.D_POSITION+j/1920
end
function r.MIDI_CountEvts(t) return true,#t.notes,1 end
function r.MIDI_GetAllEvts(t)
  reads=reads+1
  if t.slow then now=now+t.slow end
  return t.it.id~=20,t.raw
end
function r.MIDI_GetNote(t,j)
  visits=visits+1
  return true,table.unpack(t.notes[j+1])
end
function r.MIDI_EnumSelNotes(t,j)
  for k=j+2,#t.notes do if t.notes[k][1] then return k-1 end end
  return -1
end
function r.MIDIEditor_GetActive() editors=editors+1;return editor end
function r.MIDIEditor_GetTake(e) assert(e==editor);return active or takes[order[1]] end
function r.MIDIEditor_GetMode(e) assert(e==editor);return mode end
function r.MIDIEditor_EnumTakes(e,i,editable)
  assert(e==editor and editable==true)
  return takes[order[i+1]]
end
function r.ValidatePtr2(p,x,kind) return p==project and x and x.kind==kind and not x.foreign end
function pack(t)
  local raw,at={},0
  for _,note in ipairs(t.notes) do
    local selected,muted,a,b,ch,p,v=table.unpack(note)
    local f=(selected and 1 or 0)+(muted and 2 or 0)
    raw[#raw+1]=string.pack("i4Bs4",a-at,f,string.char(144+ch,p,v))
    raw[#raw+1]=string.pack("i4Bs4",b-a,f,string.char(128+ch,p,0))
    at=b
  end
  t.raw=table.concat(raw)..string.pack("i4Bs4",3840-at,0,"\xb0\x7b\x00")
end
function fill(t,n)
  t.notes={}
  for j=1,n do t.notes[j]={true,false,j*5-2,j*5,(j-1)%16,51,75} end
  pack(t)
end
function reset()
  project,editor,active,order,mode,rev,bpm,now,inject={},{},nil,{1,2,3},0,1,120,0,nil
  items,takes,tracks={},{},{}
  for i=1,2 do tracks[i]={kind="MediaTrack*",IP_TRACKNUMBER=i,guid=string.rep(i==1 and "B" or "C",32)} end
  for i=1,20 do
    local it={kind="MediaItem*",id=i,track=tracks[(i-1)%2+1],guid=string.format("%032X",i),
      D_POSITION=i*2,D_LENGTH=2,D_VOL=1,chunk="<ITEM\n<SOURCE MIDI\nHASDATA 1 960 QN\nPOOLEDEVTS {"..i.."}\n>\n>"}
    local t={kind="MediaItem_Take*",it=it,guid=string.format("%032X",i+30),name="Pulse",D_PLAYRATE=1}
    items[i],takes[i],it.take=it,t,t
    fill(t,({141,3,0,2})[i] or 1)
  end
  items[18].take=nil
  for j,n in ipairs(takes[1].notes) do n[1]=j==3 or j==137 end
  takes[1].notes[137][2]=true
  pack(takes[1])
  -- Overlap with an unselected neighbour on the same channel and pitch.
  local t=takes[4]
  t.notes={{true,false,3,8,0,51,75},{false,false,4,9,0,51,75}}
  t.raw=string.pack("i4Bs4",3,1,"\x90\x33\x4b")..string.pack("i4Bs4",1,0,"\x90\x33\x4b")..
    string.pack("i4Bs4",4,1,"\x80\x33\x00")..string.pack("i4Bs4",1,0,"\x80\x33\x00")
end
reset()
"""


class Host(server.Bridge):
    """Use the real Bridge session checks. Only transport and the REAPER API are synthetic."""
    calls = 0
    corrupt = None
    session = PROJECT[2:]

    def __init__(self, profile=ROOT):
        super().__init__(profile)
        self.file = self
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(MODEL)
        self.action = self.lua.compile(assemble_action())
        self.env = self.lua.globals()

    def read_text(self, encoding):
        return f"1 {'0'*32} {'0'*32} {self.session} event"

    def _exchange(self, pid, addr, message):
        self.calls += 1
        command = message[33:].decode("ascii")
        assert command.startswith(("timeline ", "batch ", "project")) and len(message) <= server.MAX_REQUEST
        self.lua.execute("visits,editors,reads,reply=0,0,0,nil")
        self.env.request = self.session + " 0 " + command
        self.action()
        raw = self.env.reply.encode()
        assert len(raw) < server.MAX_REPLY
        if self.corrupt:
            data = json.loads(raw)
            self.corrupt(data)
            return json.dumps(data).encode()
        return raw

    def call(self, **args):
        return server.invoke(self, TOOL, {**ARGS, **args})

    def page(self, **args):
        before = self.calls
        result = self.call(**args)
        assert self.calls == before + 1 and "error" not in result, result
        return result


def patch(row):
    item = {key: row["item"][key] for key in ("item_ref", "item_version", "note_snapshot")}
    return dict(op="item.edit_notes", **item, edits=[dict(note_ref=row["notes"][0]["note_ref"], velocity=70)])


def preview_args(row):
    return dict(project_ref=PROJECT, operations=[patch(row)])


def check_pages():
    h = Host()
    first = h.page()
    assert h.env.visits == 5 and first["failed_count"] == 0
    assert first["scope"] == dict(source="active_midi_editor", editable_only=True, active_item_ref=A)
    a, b, c = first["results"]
    assert [r["total"] for r in (a, b, c)] == [2, 3, 0] and not c["notes"] and c["item"]["note_snapshot"]
    assert [(n["start_ppq"], n["channel"], n["muted"]) for n in a["notes"]] == [(13, 3, False), (683, 9, True)]
    assert a["item"]["note_count"] == 141
    assert a["notes"][0]["project_seconds"] == 2 + 13/1920
    assert a["notes"][1]["project_end_qn"] == 4 + 685/960
    for target, expected in zip((A, B, C), (a, b, c)):
        single = h.page(item_ref=target, full=True, note_refs=True)
        assert single["scope"] == dict(source="active_take") and "results" not in single and not h.env.editors
        old = dict(view="notes", item_ref=target, full=True, note_refs=True)
        original = h.page(**old)
        notes = original["notes"][:]
        while "next_cursor" in original:
            original = h.page(**old, cursor=original["next_cursor"])
            notes.extend(original["notes"])
        assert single["notes"] == expected["notes"] == [note for note in notes if note["selected"]]
        for key in ("item", "timing"):
            assert single[key] == expected[key] == original[key]
    assert h.page(item_refs=[C, A, B])["results"] == [c, a, b] and not h.env.editors
    h.lua.execute("mode=1;order={3,2,1}")
    assert h.page()["results"] == [c, b, a]
    h.lua.execute("order={3}")
    empty = h.page()
    assert empty["results"] == [c] and not empty["failed_count"] and "next_cursor" not in empty
    h.lua.execute("reset()")
    assert h.page(start_ppq=13, end_ppq=683, channel=3)["results"][0]["notes"] == a["notes"][:1]
    assert h.page(item_ref=A, channel=1)["total"] == 0
    assert h.page(item_ref=A, start_ppq=683, end_ppq=684)["notes"] == a["notes"][1:]
    ambiguous, = h.page(item_ref=D)["notes"]
    assert ambiguous["selected"] and ambiguous["ambiguous"] and "note_ref" not in ambiguous
    for args, sizes in [({}, [2, 3, 0]), (dict(item_refs=[C, B, A]), [0, 3, 2]), (dict(item_ref=B), [3])]:
        rows = [[] for _ in sizes]
        for limit in (1, 2, 1, 128):
            page = h.page(**args, limit=limit, full=limit == 2)
            for group, row in zip(rows, page.get("results", [page]), strict=True):
                assert row.get("offset", len(group)) == len(group)
                group.extend(row["notes"])
            if "next_cursor" not in page:
                break
            args["cursor"] = page["next_cursor"]
        assert list(map(len, rows)) == sizes and "next_cursor" not in page
        assert all(group == {2: a["notes"], 3: b["notes"], 0: []}[size] for group, size in zip(rows, sizes))
    print("Active, explicit, empty, ambiguous, filters and interleaved pages match legacy detail and edit refs")

    preview = preview_args(a)
    def check():
        return server.invoke(h, server.PREVIEW, preview)

    ready = check()
    assert ready["state"] == "previewed" and ready["writes_performed"] == 0 and "plan_id" not in ready
    assert ready["changes"][0]["notes_updated"] == 1
    h.lua.execute("items[1].C_LOCK=1")
    assert h.page(item_ref=A)["item"]["locked"] and check()["error"] == "PROTECTED_ITEM"
    h.lua.execute("items[1].C_LOCK=0;items[1].B_LOOPSRC=1")
    assert h.page(item_ref=A)["timing"]["loop_repeats"] == "not_enumerated"
    assert check()["error"] == "UNSUPPORTED_MIDI_SOURCE"
    h.lua.execute("reset();takes[1].notes[137][1]=false;pack(takes[1])")
    assert a["item"]["item_version"] == h.page(item_ref=A)["item"]["item_version"]
    assert check()["error"] == "STALE_NOTE" and check()["writes_performed"] == 0
    print("Fresh preview accepted, protected/looped source and stale selection refused without writes")


def check_conflicts():
    h = Host()
    cursor = h.page(limit=1)["next_cursor"]
    singles = h.page(limit=1, item_ref=A)["next_cursor"]
    many = h.page(limit=1, item_refs=[A, B, C])["next_cursor"]
    count = h.calls
    for args in (dict(track_ref=TRACKS[0]), dict(item_ref=A, item_refs=[B]), dict(item_refs=[]),
                 dict(item_refs=[A, A]), dict(item_refs=REFS[:17]), dict(note_refs=False), dict(view="notes")):
        assert h.call(**args) == {"error": "BAD_TARGETS"}, args
    for args in (dict(start_ppq=1), dict(end_ppq=8), dict(start_ppq=2, end_ppq=2)):
        assert h.call(**args) == {"error": "INVALID_PPQ_WINDOW"}
    for args in (dict(item_ref=A), dict(item_refs=[A, B, C]), dict(channel=1), dict(start_ppq=0, end_ppq=1),
                 dict(project_ref="p_" + "d"*32), dict(cursor=many), dict(cursor=singles, item_refs=[A]),
                 dict(cursor=cursor.split("_")[0] + "_9_" + cursor.split("_")[2])):
        assert h.call(**{"cursor": cursor, **args}) == {"error": "STALE_CURSOR"}
    h.session = "d"*32
    assert h.call() == {"error": "BINDING_CHANGED"}
    h.session = PROJECT[2:]
    assert h.calls == count
    for edit in ("rev=2", "bpm=90", "items[1].chunk='changed'", "takes[1].guid='new'",
                 "takes[1].notes[137][1]=false;takes[1].notes[138][1]=true;pack(takes[1])",
                 "takes[1].notes[16][7]=49;pack(takes[1])"):
        h.lua.execute(edit)
        for args in (dict(cursor=cursor), dict(cursor=many, item_refs=[A, B, C]), dict(cursor=singles, item_ref=A)):
            assert h.call(**args) == {"error": "STALE_CURSOR"}, (edit, args)
        h.lua.execute("reset()")
    for edit in ("order={2,1,3}", "order={1,3,2}", "order={1,2}", "order={1,2,3,4}"):
        h.lua.execute(edit)
        assert h.call(cursor=cursor) == {"error": "STALE_CURSOR"}
        assert h.page(cursor=singles, item_ref=A)["notes"][0]["start_ppq"] == 683
        h.lua.execute("reset()")
    for edit in ("project={}", "rev=2", "order={1,3,2}", "editor={}", "editor=nil", "takes[1].guid='other'",
                 "items[1].take=takes[3]", "takes[1].notes[137][1]=false", "takes[2].raw='changed'"):
        h.lua.execute("inject=function() " + edit + " end")
        assert h.call(limit=1) == {"error": "SNAPSHOT_CHANGED"}, edit
        h.lua.execute("reset()")
    # Keep the selected index but move its event during the first read.
    h.lua.execute("""saved_all=reaper.MIDI_GetAllEvts
        function reaper.MIDI_GetAllEvts(t)
          local ok,raw=saved_all(t)
          if t==takes[1] then
            reaper.MIDI_GetAllEvts=saved_all
            t.notes[137][7]=111
            pack(t)
          end
          return ok,raw
        end""")
    assert h.call(item_ref=A) == {"error": "SNAPSHOT_CHANGED"}
    h.lua.execute("reset()")
    h.lua.execute("inject=function() items[1].chunk='different item contents' end")
    assert h.call(item_ref=A) == {"error": "SNAPSHOT_CHANGED"}
    h.lua.execute("reset()")
    print("No IPC on invalid targets. Binding, session, cursor, source, editor, take and selection drift guarded")


def check_host():
    h = Host()
    for state, expected in (
        ("editor=nil", "NO_ACTIVE_MIDI_EDITOR"),
        ("mode=-1", "MIDI_EDITOR_UNAVAILABLE"),
        ("order={}", "MIDI_EDITOR_UNAVAILABLE"),
        ("active=takes[2]", "MIDI_EDITOR_UNAVAILABLE"),
        ("takes[2].foreign=true", "MIDI_EDITOR_UNAVAILABLE"),
        ("items[2].foreign=true", "MIDI_EDITOR_UNAVAILABLE"),
        ("tracks[2].foreign=true", "MIDI_EDITOR_UNAVAILABLE"),
        ("items[1].take=takes[3]", "MIDI_EDITOR_UNAVAILABLE"),
        ("order={19}", "MIDI_EDITOR_UNAVAILABLE"),
        ("order={1,1}", "AMBIGUOUS_ITEM"),
        ("for i=1,17 do order[i]=i end", "MIDI_EDITOR_LIMIT"),
    ):
        h.lua.execute(state)
        assert h.call() == {"error": expected}, state
        h.lua.execute("reset()")
    h.lua.execute("reaper.MIDIEditor_EnumTakes=nil")
    assert h.call() == {"error": "MIDI_EDITOR_UNAVAILABLE"}
    assert h.page(item_ref=A)["total"] == 2 and not h.env.editors
    assert h.page(item_refs=[A, B])["failed_count"] == 0 and not h.env.editors
    missing = h.page(item_refs=[*REFS[17:21], B])
    assert missing["failed_count"] == 4
    assert [row["reason"] for row in missing["results"][:4]] == [
        "NO_ACTIVE_TAKE", "NOT_MIDI", "MIDI_UNAVAILABLE", "STALE_ITEM"]
    for item, row in zip(REFS[17:21], missing["results"][:4]):
        assert h.call(item_ref=item) == {"error": row["reason"]}
    h.lua.execute("items[3].guid=items[1].guid")
    assert h.call(item_ref=A) == {"error": "AMBIGUOUS_ITEM"}
    h.lua.execute("reset()")
    for invalid in ("nil", "0.5", "-2", "500", "j<0 and 2 or j"):
        h.lua.execute("function reaper.MIDI_EnumSelNotes(t,j) return " + invalid + " end")
        assert h.call(item_ref=A) == {"error": "MIDI_UNAVAILABLE"}
    h.lua.execute("function reaper.MIDI_EnumSelNotes() return 0 end")
    assert h.call(item_ref=A) == {"error": "SNAPSHOT_CHANGED"}
    h.lua.execute("reaper.MIDI_EnumSelNotes=nil")
    assert h.call(item_ref=A) == {"error": "MIDI_UNAVAILABLE"}
    assert h.page(view="notes", item_ref=A)["total"] == 141
    print("Unfocused or unavailable editor, foreign objects, bad enumeration, duplicates and partial failures guarded")

    h = Host()
    h.lua.execute("items[1].chunk=string.rep('x',256*1024)")
    assert h.page()["results"][0] == dict(item_ref=A, reason="MIDI_SOURCE_TOO_LARGE")
    assert h.page(item_ref=A)["total"] == 2
    h.lua.execute("items[1].chunk=string.rep('x',4*1024*1024)")
    assert h.call(item_ref=A) == {"error": "MIDI_SOURCE_TOO_LARGE"}
    h.lua.execute("reset();takes[1].slow=.06")
    assert h.page()["results"][0] == dict(item_ref=A, reason="MIDI_ITEM_BUDGET")
    h.lua.execute("reset();takes[1].slow=.31")
    assert h.call() == {"error": "MIDI_PAGE_BUDGET"}
    h.lua.execute("reset();for i=1,16 do order[i]=i;fill(takes[i],160);takes[i].name=string.rep(string.char(1),1024) end")
    assert len(h.page(item_ref=A, limit=2)["notes"]) == 2 and h.env.visits == 2
    wide = h.page(limit=128)
    assert wide["failed_count"] == 0 and all(len(row["notes"]) == 8 for row in wide["results"])
    print("Time and size limits guarded. 16 takes / 128 selected notes / escaped names:", len(h.env.reply.encode()), "bytes")
    h.lua.execute("reset()")
    def old_action(data):
        data.clear()
        data.update(error="BAD_QUERY")

    h.corrupt = old_action
    assert h.call()["error"] == "MIDI_SELECTION_UNAVAILABLE"
    assert h.call(item_ref=A, view="notes") == {"error": "BAD_QUERY"}
    for corrupt in (lambda data: data.pop("editor_item_refs"),
                    lambda data: data["editor_item_refs"].reverse(),
                    lambda data: data["editor_item_refs"].append(A),
                    lambda data: data["results"].pop(),
                    lambda data: data["results"][0]["item"].pop("note_snapshot"),
                    lambda data: data["results"][0]["notes"][0].update(selected=False),
                    lambda data: data["results"][0]["notes"][0].update(ambiguous=True),
                    lambda data: data["results"][0]["notes"][0].update(note_ref="n"+"0"*16+"_000000000000"),
                    lambda data: data["results"][0]["notes"][0].pop("project_end_qn")):
        h.corrupt = corrupt
        assert h.call() == {"error": "INVALID_RESPONSE"}
    print("Missing or corrupt host targets, selection, timing and edit identities rejected")


async def check_stdio(light):
    args = ["-B", "-X", "utf8", str(Path(__file__).resolve()), "serve"]
    params = StdioServerParameters(command=sys.executable, args=args + (["--on-demand"] if light else []))
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(payload, error=None, name=TOOL):
            reply = await client.call_tool(name, payload)
            data = reply.structuredContent
            assert reply.isError == bool(error) and data.get("error") == error, (payload, data)
            assert data == json.loads(reply.content[0].text)
            return data

        catalog = {t.name: t for t in (await client.list_tools()).tools}
        assert len(catalog) == 8 and "marine_changes_apply" not in catalog and catalog[TOOL].annotations.readOnlyHint
        assert "selected_notes" in catalog[TOOL].description
        info = await call(dict(full=True), name="marine_project_get")
        assert info["permissions"] == ["read"] and "midi.selected_notes" in info["features"]
        selected = await call(ARGS)
        ready = await call(preview_args(selected["results"][0]), name=server.PREVIEW)
        assert ready["writes_performed"] == 0 and ready["state"] == "previewed" and "plan_id" not in ready
        assert (await call(dict(ARGS, item_ref=A)))["notes"] == selected["results"][0]["notes"]
        assert (await call(dict(ARGS, item_refs=[A, B, C])))["results"] == selected["results"]
        cursor = (await call(dict(ARGS, limit=1)))["next_cursor"]
        assert (await call(dict(ARGS, cursor=cursor, full=True)))["results"][0]["offset"] == 1
        await call(dict(ARGS, cursor=cursor, channel=3), "STALE_CURSOR")
        await call(dict(ARGS, item_ref=A, item_refs=[B]), "BAD_TARGETS")
        await call(dict(ARGS, channel=17), "INVALID_ARGUMENTS")
        await call(dict(ARGS, start_ppq=12), "INVALID_PPQ_WINDOW")
        await call(dict(ARGS, item_refs=REFS[:17]), "INVALID_ARGUMENTS")
        await call(dict(ARGS, track_ref=TRACKS[0]), "BAD_TARGETS")
        await call(dict(ARGS, view="notes"), "BAD_TARGETS")
    print("Read-only stdio discovery, selected -> preview, paging and diagnostics:", "on demand" if light else "full")


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        server.Bridge = Host
        asyncio.run(server.run(ROOT, "--on-demand" in sys.argv))
    else:
        for enabled in (False, True):
            for light in (False, True):
                tool = next(t for t in server.catalog_for(enabled, light) if t.name == TOOL)
                schema = Draft202012Validator(tool.inputSchema)
                schema.validate(ARGS)
                schema.validate(dict(ARGS, item_ref=A, full=True))
                schema.validate(dict(ARGS, item_refs=REFS[:16], channel=16, limit=128))
                for bad in (dict(item_refs=[]), dict(item_refs=REFS[:17]), dict(item_refs=[A, A]),
                            dict(channel=17), dict(limit=129), dict(limit=0), dict(item_ref="invalid")):
                    assert not schema.is_valid(dict(ARGS, **bad))
        check_pages()
        check_conflicts()
        check_host()
        for light in (False, True):
            asyncio.run(check_stdio(light))
