"""Offline MIDI source vs project time. Real MCP routing and assembled read Action."""
import json
from math import isclose
from pathlib import Path
import sys

from lupa import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
from bridge import MAX_REPLY
from build_lab import assemble_action
from server import invoke


lua = LuaRuntime(unpack_returned_tuples=True)
lua.execute(r"""
local r,t={},{}
reaper=r
local function zero() return 0 end
local function one() return 1 end
r.defer,r.set_action_options,r.time_precise,r.GetProjectStateChangeCount=zero,zero,zero,zero
r.CountTracks,r.CountTrackMediaItems,r.CountTakes,r.TakeIsMIDI=one,one,one,one
function r.MarineRead_Claim() return request end
function r.MarineRead_Reply(s) reply=s end
function r.EnumProjects() return t end
r.GetTrack,r.GetMediaItemTrack,r.GetTrackMediaItem,r.GetActiveTake,r.GetMediaItemTake_Source=r.EnumProjects,
  r.EnumProjects,r.EnumProjects,r.EnumProjects,r.EnumProjects
function r.GetTrackGUID() return string.rep("B",32) end
function r.GetSetMediaItemInfo_String(_,k,v,set)
  assert(not set)
  return true,k=="P_NAME" and "Pulse" or string.rep("C",32)
end
r.GetSetMediaItemTakeInfo_String=r.GetSetMediaItemInfo_String
function r.GetMediaItemInfo_Value(_,k) return t[k] or 0 end
r.GetMediaItemTakeInfo_Value=r.GetMediaItemInfo_Value
function r.GetItemStateChunk() return true,"<ITEM\n<SOURCE MIDI\nHASDATA 1 "..resolution.." QN\n>\n>\n" end
function r.GetMediaSourceType() return "MIDI" end
function r.GetMediaSourceLength() return 4,true end
function r.GetProjectTimeOffset(_,round) assert(round==false);return -9.25 end
function r.TimeMap_GetTimeSigAtTime(_,s)
  if s<2 then return 4,4,120 end
  return 3,8,60
end
r.CountTempoTimeSigMarkers=zero
function r.TimeMap2_timeToQN(_,s) return s<2 and 2*s or 4+(s-2) end
function r.TimeMap2_QNToTime(_,q) return q<4 and q/2 or 2+(q-4) end
function r.TimeMap2_timeToBeats(_,s)
  if s<2 then return 2*s,0,4,2*s,4 end
  return (2*s-4)%3,1+(2*s-4)//3,3,2*s,8
end
function r.MIDI_GetPPQPosFromProjQN(_,q) return origin+(q-start)*scale end
function r.MIDI_GetProjQNFromPPQPos(_,p) return start+(p-origin)/scale end
function r.MIDI_GetProjTimeFromPPQPos(_,p)
  conversions=conversions+1
  return r.TimeMap2_QNToTime(t,r.MIDI_GetProjQNFromPPQPos(t,p))
end
function r.MIDI_GetAllEvts() return true,t.raw end
function r.MIDI_CountEvts() return true,#t.notes,2 end
function r.MIDI_GetNote(_,i) return true,false,false,table.unpack(t.notes[i+1]) end
function r.MIDI_GetCC(_,i) return true,false,false,first,i==0 and 176 or 224,0,11,64 end
function seed(ppq,qn,rate,trim,p,length,n,loop)
  resolution,start,scale,origin,first=ppq,qn,ppq*rate,trim,p
  t.D_PLAYRATE,t.D_STARTOFFS,t.D_POSITION=rate,trim/(2*ppq),qn/2
  t.D_LENGTH,t.D_VOL,t.B_LOOPSRC=loop==1 and 25 or 2,1,loop
  t.notes,t.raw={},string.pack("i4Bs4",p,0,"\xb0\x0b\x40")..string.pack("i4Bs4",0,0,"\xe0\x0b\x40")
  for i=1,n do
    local pos=p+(i-1)*(length+1)
    t.notes[i]={pos,pos+length,0,60,80}
    t.raw=t.raw..string.pack("i4Bs4",i==1 and 0 or 1,0,"\x90\x3c\x50")..string.pack("i4Bs4",length,0,"\x80\x3c\x00")
  end
  t.raw=t.raw..string.pack("i4Bs4",ppq*4-t.notes[n][2],0,"\xb0\x7b\x00")
end
""")
g = lua.globals()
read = lua.compile(assemble_action())
project = "p_" + "a"*32
item = "t_" + project[2:14] + "_" + "B"*32 + "_i_" + "C"*32


class Memory:
    def query(self, command, ref):
        assert ref == project and command.startswith("timeline ")
        g.request, g.reply, g.conversions = project[2:]+" 0 "+command, None, 0
        read()
        assert len(g.reply.encode()) < MAX_REPLY
        return json.loads(g.reply)


def page(view="notes", refs=True, full=True, **kwargs):
    if view == "notes":
        kwargs["note_refs"] = refs
    data = invoke(Memory(), "marine_timeline_get",
                  dict(project_ref=project, item_ref=item, view=view, full=full, **kwargs))
    assert "error" not in data, data
    return data


g.seed(46080, 0, 1, 0, 46080, 7235, 1, 0)
brief = page(full=False)
assert g.conversions == 0 and "ppq_origin" not in brief["item"]
detail = page()
print("source", brief["notes"][0], "extra item fields", sorted(detail["item"].keys() - brief["item"].keys()))
assert brief["item"].items() <= detail["item"].items()
note = detail["notes"][0]
assert brief["notes"][0].items() <= note.items()
assert (note["tick"], note["duration"], note["start_ppq"], note["end_ppq"]) == (960, 151, 46080, 53315)
assert detail["item"]["ppq_origin"] == 0
assert detail["item"]["source_ppq_per_qn"] == detail["item"]["ppq_per_qn"] == 46080
assert detail["timing"] == dict(ticks_per_qn=960, project_time_offset_seconds=-9.25, scope="source_events")
assert (note["project_seconds"], note["project_qn"]) == (.5, 1)
assert isclose(note["project_end_seconds"], 53315/92160, rel_tol=0, abs_tol=1e-12)
assert isclose(note["project_end_qn"], 53315/46080, rel_tol=0, abs_tol=1e-12)
assert page(end_ppq=46081, start_ppq=46080)["notes"] == [note]
assert page(end_ppq=46080, start_ppq=0)["notes"] == [] and g.conversions == 1
assert "start_ppq" not in page(refs=False, full=False)["notes"][0]
plain = page(refs=False)
assert plain["notes"][0]["start_ppq"] == 46080 and "note_ref" not in plain["notes"][0]
assert "note_snapshot" not in plain["item"]

# All three event types have the same source onset. CC rounds relative to the
# clip. Notes and bends round the two absolute positions independently.
g.seed(3840, 389.89/960, 1.25, 7.25, 100, 1, 1, 0)
for view, tick in (("notes", 18), ("pitch_bend", 18), ("cc", 19)):
    brief = page(view, full=False)
    detail = page(view)
    info, row = detail["item"], detail[view][0]
    assert brief[view][0].items() <= row.items()
    assert info["source_ppq_per_qn"] == 3840 and info["play_rate"] == 1.25
    assert isclose(info["ppq_origin"], 7.25) and isclose(info["ppq_per_qn"], 4800)
    assert isclose(info["source_zero_qn"], 389.89/960-7.25/4800)
    assert isclose(info["source_offset_ms"], 7.25/7680*1000)
    assert row["tick"] == tick and row.get("ppq", row.get("start_ppq")) == 100
    assert isclose(row["project_qn"], 389.89/960+92.75/4800)
    if view == "notes":
        assert row["duration"] == 1 and row["project_end_seconds"] > row["project_seconds"]

# Project time doubles per QN at the new 3/8 measure. One source note
# still occupies one row in an arbitrarily long loop.
g.seed(960, 3, 1, 0, 480, 960, 1, 1)
loop = page()
row, = loop["notes"]
assert loop["total"] == 1 and loop["timing"]["loop_repeats"] == "not_enumerated" and g.conversions == 3
assert loop["item"]["source_length_qn"] == 4 and "source_length_ms" not in loop["item"]
assert (row["project_seconds"], row["project_end_seconds"]) == (1.75, 2.5)
assert (row["project_qn"], row["project_end_qn"]) == (3.5, 4.5)
g.seed(960, 3, 1, 0, 1440, 120, 1, 0)
row, = page()["notes"]
assert (row["bar"], row["beat"], row["meter"]) == (2, 2, "3/8")

# A trimmed source can project before the clip. A second take makes the
# first inline header insufficient evidence of the active source grid.
g.seed(960, 1, 1, 240, 120, 120, 1, 0)
lua.execute("function reaper.CountTakes() return 2 end")
trimmed = page()
assert trimmed["notes"][0]["project_seconds"] == .4375
assert trimmed["notes"][0]["tick"] == -120
assert "source_ppq_per_qn" not in trimmed["item"]
g.seed(960, 0, 1, 240, 120, 120, 1, 0)
lua.execute("function reaper.GetMediaSourceLength() return 2,false end")
negative = page()
assert negative["item"]["source_length_ms"] == 2000 and "source_length_qn" not in negative["item"]
assert negative["notes"][0]["project_seconds"] == -.0625 and "bar" not in negative["notes"][0]
lua.execute("function reaper.CountTakes() return 1 end; function reaper.GetMediaSourceType() return 'MIDIPOOL' end")
assert "source_ppq_per_qn" not in page()["item"]
lua.execute("function reaper.GetMediaSourceType() return 'MIDI' end; function reaper.GetMediaSourceLength() return 4,true end")

# Only the requested rows get time conversions. Changing the projection
# during pagination preserves identity, filtering and original membership.
g.seed(46080, 0, 1, 0, 1, 6, 129, 0)
first = page(limit=128, full=False)
assert g.conversions == 0
wide = page(limit=128)
assert g.conversions == 257
assert wide["next_cursor"] == first["next_cursor"] and wide["total"] == 129
micro = wide["notes"][0]
assert micro["duration"] == 0 and micro["project_end_seconds"] > micro["project_seconds"]
assert all(a.items() <= b.items() for a, b in zip(first["notes"], wide["notes"], strict=True))
size = len(g.reply.encode())
tail = page(cursor=first["next_cursor"])
assert len(tail["notes"]) == 1 and g.conversions == 3 and "next_cursor" not in tail
assert tail["notes"][0]["start_ppq"] == 1+7*128
assert page(channel=1, limit=1)["notes"] == wide["notes"][:1] and g.conversions == 3
print("MIDI time, identity, filters and loop scope OK. 128-note host reply:", size, "bytes")

# These are event flags. The parent item is unmuted. No editable snapshot is needed.
lua.execute("""
function reaper.MIDI_GetNote(_,i) return true,i==0,i==1,i*8,i*8+4,15,60,80 end
function reaper.MIDI_GetCC(_,i) return true,i==0,i==1,i*8,176,15,11,64 end
""")
for view in ("notes", "cc"):
    compact = page(view, refs=False, full=False, limit=2)[view]
    detailed = page(view, refs=False, limit=2)
    assert not detailed["item"]["muted"] and "note_snapshot" not in detailed["item"]
    assert "muted" not in compact[0] and compact[1]["muted"] is True
    assert all(n["channel"] == 16 and "selected" not in n for n in compact)
    a, b = detailed[view]
    assert a["selected"] is True and a["muted"] is False
    assert b["selected"] is False and b["muted"] is True
    assert a["channel"] == b["channel"] == 16
