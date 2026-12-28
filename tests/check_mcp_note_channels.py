"""In-memory MIDI channel checks across the server, assembled Action and receipts."""
import json
import struct

from jsonschema import Draft202012Validator as Validator
from lupa import LuaRuntime

from check_mcp_contract import Capture, project
from build_lab import assemble_action
import server


lua = LuaRuntime(unpack_returned_tuples=True)
lua.execute(r"""
local r,track={},{}
reaper=r
local function zero() return 0 end
local function one() return 1 end
function r.MarineRead_Claim() return request end
function r.MarineRead_Reply(s) reply=s end
r.defer,r.set_action_options,r.PreventUIRefresh,r.UpdateItemInProject=zero,zero,zero,zero
r.GetProjectStateChangeCount,r.time_precise,r.GetPlayState=zero,zero,zero
function r.GetExtState() return "" end
function r.GetParentTrack() end
function r.EnumProjects() return track end
function r.GetTrack() return track end
function r.GetTrackGUID() return string.rep("B",32) end
function r.GetMediaTrackInfo_Value(t,k) return k=="IP_TRACKNUMBER" and 1 or 0 end
function r.GetSetMediaTrackInfo_String(t,k,v,set)
  if not set then return true,"Keys" end
  -- A later failed rename may also hand off the existing MIDI.
  if takeover then r.MIDI_SetAllEvts(it,(it.raw:gsub("\x9f\x3c","\x9e\x3c"):gsub("\x8f\x3c","\x8e\x3c"))) end
  return false
end
function r.ValidatePtr2(_,p) return p==track or p==it end
function r.CountMediaItems() return it and 1 or 0 end
function r.GetMediaItem() return it end
r.CountTrackMediaItems,r.GetTrackMediaItem=r.CountMediaItems,r.GetMediaItem
r.CountTracks,r.CountTakes,r.TakeIsMIDI=one,one,one
r.GetMediaItemTrack,r.GetActiveTake,r.GetTake=r.GetTrack,r.GetMediaItem,r.GetMediaItem
r.GetMediaItemTake_Source,r.GetMediaItemTake_Item=r.GetMediaItem,r.GetMediaItem
r.GetMediaSourceFileName=r.GetExtState
function r.GetItemStateChunk() return true,"<ITEM\nPOOLEDEVTS {ABC}\n>\n" end -- frozen version
function r.GetSetMediaItemInfo_String(t,k,v,set)
  if set then t[k]=v end
  return true,t[k]
end
function r.GetMediaItemInfo_Value(t,k) return t[k] or 0 end
function r.SetMediaItemInfo_Value(t,k,v) t[k]=v;return true end
r.GetSetMediaItemTakeInfo_String=r.GetSetMediaItemInfo_String
r.GetMediaItemTakeInfo_Value,r.SetMediaItemTakeInfo_Value=r.GetMediaItemInfo_Value,r.SetMediaItemInfo_Value
function r.TimeMap2_timeToQN(_,v) return v end
r.TimeMap2_QNToTime=r.TimeMap2_timeToQN
function r.MIDI_GetPPQPosFromProjQN(_,q) return q*960 end
function r.MIDI_GetProjQNFromPPQPos(_,p) return p/960 end
function r.CreateNewMIDIItemInProj(_,a,b)
  it={D_POSITION=a,D_LENGTH=b-a,D_VOL=1,D_PLAYRATE=1,GUID=string.rep("C",32),P_NAME="",notes={},cc={},
      raw=string.pack("i4Bs4",960,0,"\xb0\x7b\x00")}
  return it
end
function r.DeleteTrackMediaItem() it=nil;return true end
function r.MIDI_GetAllEvts(t) return true,t.raw end
function r.MIDI_SetAllEvts(t,s)
  t.raw,t.notes,t.cc=s,{},{}
  local pos,at,active=1,0,{}
  while pos<=#s do
    local delta,_,msg,nextPos=string.unpack("i4Bs4",s,pos)
    pos,at=nextPos,at+delta
    local st,p,v=msg:byte(1,3)
    local ch=st%16
    local key=ch*128+p
    if st//16==9 then
      active[key]={at,0,ch,p,v}
      table.insert(t.notes,active[key])
    elseif st//16==8 then active[key][2]=at
    else table.insert(t.cc,{at,st-ch,ch,p,v}) end
  end
  return true
end
function r.MIDI_CountEvts(t) return true,#t.notes,#t.cc end
function r.MIDI_GetCC(t,i) return true,false,false,table.unpack(t.cc[i+1]) end
function r.MIDI_GetNote(t,i)
  local a,b,ch,p,v=table.unpack(t.notes[i+1])
  return true,false,false,a,b,wrong and 0 or ch,p,v
end
function physical()
  return it and (it.raw:gsub(".",function(c) return string.format("%02x",c:byte()) end))
end
blocks=0
function r.Undo_BeginBlock2() blocks=blocks+1 end
function r.Undo_EndBlock2(_,s) title=s end
function r.Undo_CanUndo2() return title end
""")
g = lua.globals()
read = lua.compile(assemble_action())
track = "t_" + project[2:14] + "_" + "B"*32
item = track + "_i_" + "C"*32
validator = Validator(next(t.inputSchema for t in server.catalog_for(True) if t.name == server.PREVIEW))


def wire(*ops):
    args = dict(operations=list(ops), project_ref=project)
    validator.validate(args)
    return server.preview(Capture(True), project, args)["command"].removeprefix("batch ")


def query(command):
    g.request, g.reply = project[2:] + " 0 " + command, None
    read()
    return g.reply


def apply(*ops, state="applied"):
    cmd = wire(*ops)
    start = g.blocks
    proof, body, title = query("prepare " + cmd).split("\n", 2)
    assert json.loads(body)["confirmation_text"] == title
    assert query("verify " + proof + " " + cmd).split("\n", 2)[2] == title
    assert g.blocks == start
    result = json.loads(query("commit " + proof + " " + cmd))
    assert result["state"] == state and g.blocks == start + 1, result
    if state == "applied":
        assert result["verified"][0]["event_summary"] in title and result["undo_label"] == g.title
    return result


base = dict(tick=0, duration=120, pitch=60, velocity=70)
notes = [base, dict(base, channel=2), dict(base, channel=16), dict(base, channel=2, tick=120)]
clip = dict(op="item.insert_midi", track_ref=track, name="A", start_tick=0, length_ticks=960, notes=notes,
            pitch_bend=[dict(channel=2, tick=0, shape="hold", value14=8193)],
            cc=[dict(channel=2, tick=0, controller=11, value=64)], transpose_semitones=1)
rename = dict(op="track.rename", track_ref=track, name="Fail")
g.wrong = True
assert apply(clip, state="rolled_back")["error"] == "MIDI_READBACK_FAILED" and not g.physical()
g.wrong = False
assert apply(clip, rename, state="rolled_back")["restored_steps"] == [2, 1] and not g.physical()
created = apply(clip)["verified"][0]
assert "音符通道 1,2,16" in created["event_summary"] and created["transpose_semitones"] == 1
prefix = [(0, "b10b40"), (0, "e10140")]
events = [(0, "903c46"), (0, "913c46"), (0, "9f3c46"), (120, "803c00"), (0, "813c00"),
          (0, "8f3c00"), (0, "913c46"), (120, "813c00"), (720, "b07b00")]


def check_bytes(rows):
    assert g.physical() == b"".join(struct.pack("<iBI", d, 0, 3) + bytes.fromhex(m) for d, m in prefix + rows).hex()


check_bytes(events)
plain = json.loads(query(f"timeline notes {item} 0 128 -"))["notes"]
assert "channel" not in plain[0] and [n.get("channel", 1) for n in plain] == [1, 2, 16, 2]
page = json.loads(query(f"timeline note_refs {item} 0 128 -"))
assert [n["channel"] for n in page["notes"]] == [1, 2, 16, 2]
assert len({n["note_ref"] for n in page["notes"]}) == 4
identity = dict(item_ref=item, item_version=created["item_version"])
patch = dict(op="item.edit_notes", **identity, note_snapshot=page["item"]["note_snapshot"],
             edits=[dict(note_ref=page["notes"][1]["note_ref"], velocity=71)])
apply(patch)
events[1] = (0, "913c47")
check_bytes(events)
assert json.loads(query("batch " + wire(patch)))["error"] == "STALE_NOTE"
replacement = dict(op="item.replace_midi", **identity, notes=notes[1:3])
assert "音符通道 1,2,16 → 2,16" in apply(replacement)["verified"][0]["event_summary"]
check_bytes([(0, "913c46"), (0, "9f3c46"), (120, "813c00"), (0, "8f3c00"), (840, "b07b00")])
legacy = dict(replacement, notes=[base])
assert "音符通道 2,16 → 1" in apply(legacy)["verified"][0]["event_summary"]
default = [(0, "903c46"), (120, "803c00"), (840, "b07b00")]
check_bytes(default)
assert apply(replacement, rename, state="rolled_back")["restored_steps"] == [2, 1]
check_bytes(default)
g.takeover = True
assert apply(replacement, rename, state="partial")["remaining_steps"] == [1]
check_bytes([(0, "913c46"), (0, "9e3c46"), (120, "813c00"), (0, "8e3c00"), (840, "b07b00")])
print("MIDI 1/2/16, CC, bends, adjacent releases, local edit, replacement, rollback and takeover OK")

for op in (clip, replacement):
    schema = Validator(server.definition(op["op"]))
    schema.validate(op)
    for bad in (0, 17, False, 2.5, "2", None):
        assert not schema.is_valid(dict(op, notes=[dict(base, channel=bad)]))
    assert not schema.is_valid(dict(op, notes=[dict(base, duration=0)]))
    assert not schema.is_valid(dict(op, notes=[]))
    old = wire(dict(op, notes=[base]))
    assert old == wire(dict(op, notes=[dict(base, channel=1)])) and ",nc," not in old
    mixed = wire(dict(op, notes=[dict(base, channel=2, tick=j*10, duration=10) for j in range(10)]))
    assert ",nc," in mixed and len(mixed.split(",nc,")[1].split(",")[0]) == 220
    for conflict in ([notes[1]]*2, [base, dict(base, channel=1)]):
        assert json.loads(query("batch " + wire(dict(op, notes=conflict))))["error"] == "NOTE_OVERLAP"
    for suffix in ("00", "11", "", "0102", "zz"):
        malformed = old.replace("00000000000000783c46", "nc,00000000000000783c46"+suffix)
        error = json.loads(query("batch " + malformed))
        assert error["error"] in ("INVALID_NOTE", "INVALID_MIDI") and error["writes_performed"] == 0, error
    # The same channel set with different assignments must be distinguishable at approval.
    target = dict(op, start_tick=960) if op is clip else op
    plans = [json.loads(query("batch " + wire(dict(target, notes=[
        dict(base, channel=a), dict(base, channel=b, pitch=61)])))) for a, b in ((2, 16), (16, 2))]
    assert plans[0]["confirmation_text"] != plans[1]["confirmation_text"]
print("Full and on-demand schemas, old records, non-hex discriminator and malformed wire refusals OK")
