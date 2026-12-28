"""Timeline lists through the real bridge, service and assembled Action, with generated sources only."""
import json
from pathlib import Path
import re
import sys

from jsonschema import Draft202012Validator
from lupa import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
from bridge import Bridge, MAX_REPLY, MAX_REQUEST
from build_lab import assemble_action
from server import catalog_for, invoke

lua = LuaRuntime(unpack_returned_tuples=True)
lua.execute(r"""
local r,p={},{}
reaper=r
rev,time,bpm,conversions=1,0,120,0
local function zero() return 0 end
r.defer,r.set_action_options,r.CountTempoTimeSigMarkers,r.GetProjectTimeOffset=zero,zero,zero,zero
function r.MarineRead_Claim() return request end
function r.MarineRead_Reply(s) reply=s end
function r.EnumProjects() return p end
function r.GetProjectStateChangeCount() return rev end
function r.time_precise() return time end
clips={}
for i=1,19 do
  local n=({141,3,0,5})[i] or 10
  local t={i=i, n=n, D_POSITION=i, D_LENGTH=2, D_PLAYRATE=1, D_VOL=1, name="Pulse", chunk="item "..i}
  local on=string.pack("i4Bs4",3,0,"\x90\x33\x40")
  local off=string.pack("i4Bs4",2,0,"\x80\x33\x00")
  t.raw=string.rep(on..off,n)
  clips[i]=t
end
function r.CountTracks() return 2 end
function r.GetTrack(_,i) return i+1 end
function r.GetTrackGUID(t) return string.rep(t==1 and "B" or "C",32) end
function r.CountTrackMediaItems(t) return t==1 and 10 or 9 end
function r.GetTrackMediaItem(t,j) return clips[2*j+t] end
function r.GetMediaItemTrack(t) return (t.i-1)%2+1 end
function r.GetSetMediaItemInfo_String(t,k,_,set)
  assert(not set)
  return true,k=="P_NAME" and t.name or string.format("%032X",t.i)
end
r.GetSetMediaItemTakeInfo_String=r.GetSetMediaItemInfo_String
function r.GetActiveTake(t) if t.i~=17 then return t end end
function r.TakeIsMIDI(t) return t.i~=18 end
function r.GetMediaItemInfo_Value(t,k) return t[k] or 0 end
r.GetMediaItemTakeInfo_Value=r.GetMediaItemInfo_Value
function r.GetItemStateChunk(t) return true,t.chunk end
function r.GetMediaItemTake_Source() end
function r.TimeMap_GetTimeSigAtTime() return 4,4,bpm end
function r.TimeMap2_timeToQN(_,s) return 2*s end
function r.TimeMap2_timeToBeats(_,s) return (s*2)%4,math.floor(s/2) end
function r.MIDI_GetPPQPosFromProjQN(t,q) return (q-2*t.i)*960 end
function r.MIDI_GetProjQNFromPPQPos(t,j) return 2*t.i+j/960 end
function r.MIDI_GetProjTimeFromPPQPos(t,j)
  conversions=conversions+1
  if fault=="mapping" and t.i==1 and j==8 then error("unavailable endpoint") end
  return t.i+j/1920
end
function r.MIDI_GetAllEvts(t)
  if t.i==1 then
    if fault=="edit" then rev=rev+1
    elseif fault=="tab" then p={}
    elseif fault=="slow" then time=time+.06
    elseif fault=="exhaust" then time=time+.31 end
  end
  return t.i~=19,t.raw
end
function r.MIDI_CountEvts(t) return true,t.n,t.n+1 end
function r.MIDI_GetNote(t,j)
  assert(j<t.n)
  return true,false,false,j*5+3,j*5+5,0,51,64
end
function r.MIDI_GetCC(t,j)
  return true,false,false,j*7,176,0,j<t.n and 11 or 123,j%128
end
""")
g = lua.globals()
read = lua.compile(assemble_action())
project = "p_" + "a"*32
refs = ["t_" + project[2:14] + "_" + ("BC"[i % 2]*32) + f"_i_{i+1:032X}" for i in range(20)]
tool = "marine_timeline_get"


class Memory(Bridge):
    session, calls, corrupt = project[2:], 0, None

    def read_text(self, encoding):
        return f"1 {'0'*32} {'0'*32} {self.session} event"

    def _exchange(self, pid, addr, message):
        assert len(message) <= MAX_REQUEST and re.fullmatch(rb"timeline [A-Za-z0-9_, -]+", message[33:])
        self.calls += 1
        g.request, g.reply, g.conversions = self.session+" 0 "+message[33:].decode(), None, 0
        read()
        assert len(g.reply.encode()) <= MAX_REPLY
        if self.corrupt:
            obj = json.loads(g.reply)
            self.corrupt(obj["results"])
            return json.dumps(obj).encode()
        return g.reply.encode()


host = Memory(Path())
host.file = host
base = dict(project_ref=project, view="notes", item_refs=refs[:4])
for writable in (False, True):
    for demand in (False, True):
        schema = next(t.inputSchema for t in catalog_for(writable, demand) if t.name == tool)
        check = Draft202012Validator(schema)
        check.validate(dict(base, note_refs=True, full=True))
        check.validate(dict(base, view="cc"))
        assert not check.is_valid(dict(base, item_refs=refs[:17]))
        check.validate(dict(base, view="midi_digest", item_refs=refs[:17]))
        assert not check.is_valid(dict(base, item_refs=[refs[0]]*2))


def page(**opts):
    before = host.calls
    data = invoke(host, tool, {**base, **opts})
    assert "error" not in data and host.calls == before+1, data.get("error")
    return data


def sizes(data):
    return [len(row["notes"]) for row in data["results"]]


first = page(limit=10, note_refs=True)
assert sizes(first) == [4, 3, 0, 3] and g.conversions == 0
assert first["results"][2]["total"] == 0 and first["results"][2]["item"]["note_snapshot"]
cursor = first["next_cursor"]
assert page(limit=10, note_refs=True, full=True)["next_cursor"] == cursor and g.conversions == 4 + 2*10
mid = page(limit=1, note_refs=True, cursor=cursor, full=True)
assert sizes(mid) == [0, 0, 0, 1]
assert [r["offset"] for r in mid["results"]] == [4, 3, 0, 3]
assert mid["results"][3]["notes"][0]["start_ppq"] == 18
tail = page(limit=128, note_refs=True, cursor=mid["next_cursor"])
assert sizes(tail) == [127, 0, 0, 1]
last = page(note_refs=True, cursor=tail["next_cursor"])
assert sizes(last) == [10, 0, 0, 0] and "next_cursor" not in last
for opts in (dict(view="cc"), dict(note_refs=True, channel=1, start_ppq=8, end_ppq=18), dict(channel=2)):
    targets = refs[3::-1]
    group = page(item_refs=targets, full=True, limit=128, **opts)
    for target, row in zip(targets, group["results"], strict=True):
        single = invoke(host, tool, dict(project_ref=project, item_ref=target, full=True, limit=128,
                                        **{"view": "notes", **opts}))
        assert "note_refs" not in single
        assert row["offset"] == 0
        for key in ("item", "timing", "total"):
            assert row[key] == single[key]
        field = opts.get("view", "notes")
        assert row[field] == single[field][:len(row[field])]
print("Round-robin, partial round, changed limit/projection, filters and single-item shape OK")

# Query event state without requesting edit identities. Compact pages still omit defaults.
for view in ("notes", "cc"):
    opts = dict(view=view, limit=3, item_refs=refs[:2])
    short = page(**opts)
    detail = page(**opts, full=True)
    assert short["next_cursor"] == detail["next_cursor"]
    for a, b in zip(short["results"], detail["results"], strict=True):
        assert "note_snapshot" not in b["item"]
        for tiny, row in zip(a[view], b[view], strict=True):
            assert tiny.items() <= row.items() and not {"muted", "selected"} & tiny.keys()
            assert ("channel" in tiny) == (view == "cc")
            assert row["muted"] is False and row["selected"] is False and row["channel"] == 1
            assert "note_ref" not in row
    rest = page(**opts, full=True, cursor=short["next_cursor"])
    assert rest["results"][1][view][0]["muted"] is False
print("Explicit channel, mute and selection on full pages without edit refs OK")

before = host.calls
for bad in (dict(item_ref=refs[0]), dict(item_refs=refs[:17]), dict(item_refs=[]), dict(item_refs=[refs[0]]*2),
            dict(view="pitch_bend"), dict(track_ref=refs[0].split("_i_")[0]), dict(view="cc", channel=1)):
    assert invoke(host, tool, {**base, **bad}) == {"error": "BAD_TARGETS"}
continued = dict(base, note_refs=True, cursor=cursor)
for wrong in (dict(item_refs=refs[3::-1]), dict(item_refs=refs[:2]), dict(channel=1), dict(note_refs=False),
              dict(project_ref="p_"+"d"*32), dict(cursor=cursor.split("_")[0]+"_1_"+cursor.split("_")[2])):
    assert invoke(host, tool, {**continued, **wrong}) == {"error": "STALE_CURSOR"}
host.session = "b"*32
assert invoke(host, tool, base) == {"error": "BINDING_CHANGED"}
host.session = project[2:]
assert before == host.calls
cc_cursor = page(view="cc", limit=1)["next_cursor"]
assert invoke(host, tool, dict(base, cursor=cc_cursor)) == {"error": "STALE_CURSOR"}
for change, undo in (("rev=2", "rev=1"), ("bpm=99", "bpm=120"), ("clips[2].raw=''", "clips[2].raw=clips[1].raw:sub(1,72)"),
                     ("clips[3].chunk='new'", "clips[3].chunk='item 3'")):
    lua.execute(change)
    assert invoke(host, tool, continued) == {"error": "STALE_CURSOR"}
    assert invoke(host, tool, dict(base, view="cc", cursor=cc_cursor)) == {"error": "STALE_CURSOR"}
    lua.execute(undo)
for g.fault in ("edit", "tab"):
    assert invoke(host, tool, base) == {"error": "SNAPSHOT_CHANGED"}
g.fault = None
print("No IPC on bad targets, changed binding or request. Revision, source, item, tempo and active tab guarded")

mixed = page(item_refs=refs[16:]+refs[1:3])
assert mixed["failed_count"] == 4
assert [r["reason"] for r in mixed["results"][:4]] == ["NO_ACTIVE_TAKE", "NOT_MIDI", "MIDI_UNAVAILABLE", "STALE_ITEM"]
assert [r["total"] for r in mixed["results"][4:]] == [3, 0]
for g.fault in ("slow", "exhaust"):
    data = page()
    if g.fault == "slow":
        assert data["results"][0] == dict(item_ref=refs[0], reason="MIDI_ITEM_BUDGET")
        assert data["failed_count"] == 1 and len(data["results"][3]["notes"]) == 5
    else:
        assert data["failed_count"] == 4 and all(r["reason"] == "MIDI_PAGE_BUDGET" for r in data["results"])
g.fault = None
g.clips[1].chunk = "x"*(256*1024+1)
large = page()
assert large["results"][0]["reason"] == "MIDI_SOURCE_TOO_LARGE" and large["failed_count"] == 1
g.clips[1].chunk = "item 1"
g.fault = "mapping"
partial = page(full=True, limit=6)
assert partial["results"][0]["reason"] == "MIDI_UNAVAILABLE" and partial["failed_count"] == 1
assert [len(r["notes"]) for r in partial["results"][1:]] == [3, 0, 3]
g.fault = None
for host.corrupt in (lambda rows: rows.reverse(), lambda rows: rows.pop(), lambda rows: rows[0].update(reason="bad"),
                     lambda rows: rows[1]["notes"].pop(), lambda rows: rows[1]["item"].update(track_ref="other")):
    assert invoke(host, tool, base) == {"error": "INVALID_RESPONSE"}
host.corrupt = None
lua.execute("for i=1,16 do clips[i].name=string.rep(string.char(1),1024) end")
wide = page(item_refs=refs[:16], full=True, note_refs=True, limit=128)
assert sum(sizes(wide)) == 128 and wide["failed_count"] == 0 and g.conversions == 16 + 2*128
print("Partial results, bounded reads, corrupt response. Host bytes at 16 items, 128 events, escaped names:", len(g.reply.encode()))
