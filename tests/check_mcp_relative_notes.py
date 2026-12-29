"""Relative MIDI updates through MCP stdio, the server and the assembled Action. No DAW."""
import asyncio
import json
from math import isclose
from pathlib import Path
import struct
import sys

from jsonschema import Draft202012Validator as Validator
from lupa import LuaRuntime
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from check_mcp_contract import Capture, project
from build_lab import assemble_action
import server


track = "t_" + project[2:14] + "_" + "B"*32
item = track + "_i_" + "C"*32
timeline = dict(project_ref=project, view="notes", item_ref=item, note_refs=True)
rename = dict(op="track.rename", track_ref=track, name="Later")
schema = Validator(next(t.inputSchema for t in server.catalog_for(True) if t.name == server.PREVIEW))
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
r.GetCursorPosition,r.IsProjectDirty,r.CountTempoTimeSigMarkers=zero,zero,zero
function r.GetExtState() return "" end
function r.GetParentTrack() end
function r.EnumProjects() return track,"" end
function r.GetTrack() return track end
function r.GetProjectName() return "Fixture" end
function r.GetAppVersion() return "Model" end
function r.GetProjectLength() return 5 end
function r.GetTrackGUID() return string.rep("B",32) end
function r.GetMediaTrackInfo_Value(t,k)
  if k=="I_AUTOMODE" then return automation or 0 end
  return k=="IP_TRACKNUMBER" and 1 or 0
end
function r.GetSetMediaTrackInfo_String(t,k,v,set)
  if not set then return true,t.name end
  if fault=="armed" then automation=3;return false end
  if fault=="global" then override=4;return false end
  if fault=="record" then recording=4;return false end
  if fault=="rename" then return false end
  if fault=="takeover" and v=="Later" then
    it.raw=it.raw:gsub("\x93\x3c.","\x93\x3c\x17")
    handed=physical()
  end
  t.name=v
  return true
end
function r.ValidatePtr2(_,p) return p==track or p==it end
function r.CountMediaItems() return fault=="pool" and 2 or 1 end
function r.GetMediaItem(_,i) return i==1 and {} or it end
function r.GetTrackMediaItem() return it end
r.CountTracks,r.CountTrackMediaItems,r.TakeIsMIDI=one,one,one
function r.CountTakes() return fault=="takes" and 2 or 1 end
function r.GetActiveTake(t) return t end
r.GetMediaItemTrack,r.GetTake,r.GetMediaItemTake_Source=r.GetTrack,r.GetActiveTake,r.GetActiveTake
function r.GetMediaSourceFileName() return fault=="file" and "source.mid" or "" end
function r.GetMediaSourceType() return "MIDI" end
function r.GetMediaSourceLength() return 6,true end
function r.GetItemStateChunk()
  -- Deliberately freeze the chunk and revision when just the raw stream or map changes.
  return true,"<ITEM\n<SOURCE MIDI\nHASDATA 1 "..res.." QN\nPOOLEDEVTS {ABC}\n>\n>\n"..(version or "")
end
function r.GetSetMediaItemInfo_String(t,k) return true,t[k] end
function r.GetSetMediaItemTakeInfo_String(t,k) return true,k=="GUID" and takeGuid or t[k] end
function r.GetMediaItemInfo_Value(t,k) return t[k] or 0 end
r.GetMediaItemTakeInfo_Value=r.GetMediaItemInfo_Value
-- Same QN at both item edges under either map. The first tempo step is at 2 s.
function r.TimeMap2_timeToQN(_,s)
  if remap then return s<2.5 and 1+(s-.5)*1.5 or 4+(s-2.5)*1.2 end
  if ramp then return 1+(s-.5)+1.5*((s-.5)/4.5)^2 end
  return s<2 and 2*s or s+2
end
function r.TimeMap_GetTimeSigAtTime(_,s) return 4,4,s<2 and 120 or 60 end
function r.TimeMap2_timeToBeats(_,s) return 2*s,0 end
function r.GetProjectTimeOffset() return -13.25 end
function r.MIDI_GetPPQPosFromProjQN(_,q) return (q-1)*res end
function r.MIDI_GetProjQNFromPPQPos(_,p) return 1+p/res end
function r.MIDI_GetPPQPosFromProjTime(t,s)
  if fault=="nan" then return 0/0 end
  return r.MIDI_GetPPQPosFromProjQN(t,r.TimeMap2_timeToQN(track,s))+(fault=="map" and 4 or 0)
end
function r.MIDI_GetProjTimeFromPPQPos(t,p)
  local q=r.MIDI_GetProjQNFromPPQPos(t,p)
  if remap then return q<4 and .5+(q-1)/1.5 or 2.5+(q-4)/1.2 end
  if ramp then return .5+1.5*(math.sqrt(20.25+6*(q-1))-4.5) end
  return q<4 and q/2 or q-2
end
function r.MIDI_GetAllEvts(t) return true,t.raw end
function r.MIDI_SetAllEvts(t,s)
  sets=sets+1
  if fault=="refuse" then return false end
  if fault=="after" then remap=true end
  t.raw,t.notes=s,{}
  local pos,at,active=1,0,{}
  while pos<=#s do
    local delta,f,msg,nextPos=string.unpack("i4Bs4",s,pos)
    pos,at=nextPos,at+delta
    local st,p,v=msg:byte(1,3)
    local ch=st%16
    local key=ch*128+p
    if st//16==9 and v>0 then
      active[key]={f&1~=0,f&2~=0,at,0,ch,p,v}
      table.insert(t.notes,active[key])
    elseif st//16==8 or st//16==9 then active[key][4]=at end
  end
  return true
end
function r.MIDI_CountEvts(t) return true,#t.notes,2 end
function r.MIDI_GetNote(t,i) return true,table.unpack(t.notes[i+1]) end
function physical() return (it.raw:gsub(".",function(c) return string.format("%02x",c:byte()) end)) end
function r.GetPlayState() return recording or 0 end
function r.GetGlobalAutomationOverride() return override or -1 end
function seed(ppq,hex)
  automation,recording,override=nil,nil,nil
  res,takeGuid,fault,remap,version,ramp=ppq,"take",nil,nil,nil,nil
  it={D_POSITION=.5,D_LENGTH=4.5,D_VOL=1,D_PLAYRATE=1,GUID=string.rep("C",32),P_NAME="Grid"}
  track.name,sets="Keys",0
  r.MIDI_SetAllEvts(it,(hex:gsub("%x%x",function(b) return string.char(tonumber(b,16)) end)))
  sets,blocks=0,0
end
function r.Undo_BeginBlock2()
  blocks=blocks+1
  if fault=="before" then remap=true end
end
function r.Undo_EndBlock2(_,s) title=s end
function r.Undo_CanUndo2() return title end
""")
g = lua.globals()
read = lua.compile(assemble_action())


def packet(ppq, start, length, velocity=80, neighbor=None):
    events = [(0, 16, "b10b40"), (0, 0, "ff0f4343425a200000000000"),
              (start, 3, f"933c{velocity:02x}"), (start+length, 3, "833c2a"),
              (6*ppq, 0, "b07b00")]
    if neighbor is not None:
        events += [(neighbor, 0, "933c51"), (neighbor+60, 0, "833c00")]
    raw = b""
    previous = 0
    for at, flags, msg in sorted(events, key=lambda e: e[0]):
        raw += struct.pack("<iBI", at-previous, flags, len(msg)//2) + bytes.fromhex(msg)
        previous = at
    return raw.hex()


def query(command):
    g.request, g.reply = project[2:] + " 0 " + command, None
    read()
    return g.reply


class Memory:
    def query(self, command, ref=None):
        assert command == "project" or ref == project
        return json.loads(query(command))


def seed(ppq=960, start=2640, length=120, velocity=80, neighbor=None):
    g.seed(ppq, packet(ppq, start, length, velocity, neighbor))
    return server.invoke(Memory(), "marine_timeline_get", timeline)


def operation(page, *edits):
    return dict(op="item.edit_notes", edits=list(edits),
                **{k: page["item"][k] for k in ("item_ref", "item_version", "note_snapshot")})


def patch(page, **values):
    return operation(page, dict(note_ref=page["notes"][0]["note_ref"], **values))


def wire(*ops):
    args = dict(operations=list(ops), project_ref=project)
    schema.validate(args)
    return server.preview(Capture(True), project, args)["command"].removeprefix("batch ")


def prepare(cmd):
    raw = query("prepare " + cmd)
    assert "\n" in raw, raw
    proof, body, title = raw.split("\n", 2)
    assert json.loads(body)["confirmation_text"] == title
    assert query("verify " + proof + " " + cmd).split("\n", 2)[2] == title
    assert g.blocks == g.sets == 0
    return "commit " + proof + " " + cmd, json.loads(body)["changes"][0]


def apply(op, *others):
    cmd, plan = prepare(wire(op, *others))
    result = json.loads(query(cmd))
    assert result["state"] == "applied" and result["undo_label"] == g.title and g.blocks == g.sets == 1, result
    verified = server._brief(result, "marine_changes_apply", {})["verified"][0]
    for key in ("relative_example", "relative_edits", "event_summary"):
        assert verified[key] == plan[key]
    return verified


def rejected(command, code):
    before = g.physical()
    result = json.loads(query(command))
    assert result["state"] == "rejected" and result["error"] == code, result
    assert result["writes_performed"] == 0 and g.physical() == before and g.sets == 0


def check_model():
    for start, delta, expected in ((2640, 250, 3000), (3000, -250, 2640)):
        page = seed(start=start)
        result = apply(patch(page, shift_ms=delta, velocity_delta=-7))
        assert result["relative_example"] == dict(edit_index=1, shift_ms=delta, actual_shift_ms=delta,
                                                   velocity_delta=-7, start_ppq=expected,
                                                   end_ppq=expected+120, velocity=73)
        assert g.physical() == packet(960, expected, 120, 73)
        assert "实际" in result["event_summary"]
    page = seed(start=2520)
    g.ramp = True
    # Linear BPM ramp. Time 2.75 -> 3.875 s spans 1530 pulses, unlike a fixed initial BPM.
    apply(patch(page, shift_ms=1125))
    assert g.physical() == packet(960, 4050, 120)
    for ppq, length in ((46080, 7235), (46080, 1), (960, 120), (96, 7)):
        start = ppq+3
        page = seed(ppq, start, length)
        actual = apply(patch(page, shift_ms=10, velocity_delta=3))["relative_example"]
        expected = round(start+.02*ppq)
        assert g.physical() == packet(ppq, expected, length, 83)
        assert isclose(actual["actual_shift_ms"], (expected-start)*500/ppq)
        assert actual["start_ppq"] == expected and actual["end_ppq"] == expected+length
        print("source_ppq_per_qn", ppq, "native length", length, "result", actual)
    page = seed()
    apply(patch(page, shift_ms=250, duration=60, velocity=1))
    assert g.physical() == packet(960, 3000, 60, 1)
    page = seed(128, 128, 4)
    rejected("batch " + wire(patch(page, shift_ms=-1.953125)), "MIDI_RESOLUTION")
    apply(patch(page, shift_ms=1.953125))
    assert g.physical() == packet(128, 129, 4)
    # A slightly early inverse should not round exact half pulses down.
    lua.execute("""inverse=reaper.MIDI_GetPPQPosFromProjTime
        reaper.MIDI_GetPPQPosFromProjTime=function(t,s) return inverse(t,s)-2^-42 end""")
    try:
        page = seed(128, 128, 4)
        rejected("batch " + wire(patch(page, shift_ms=-1.953125)), "MIDI_RESOLUTION")
        for delta, expected in ((-1.953126, 127), (1.953124, 128), (1.953125, 129), (1.953126, 129)):
            page = seed(128, 128, 4)
            if expected == 128:
                rejected("batch " + wire(patch(page, shift_ms=delta)), "MIDI_RESOLUTION")
            else:
                apply(patch(page, shift_ms=delta))
            assert g.physical() == packet(128, expected, 4)
        # Still inside the 10 ns inverse tolerance at 960 PPQ.
        lua.execute("reaper.MIDI_GetPPQPosFromProjTime=function(t,s) return inverse(t,s)-2^-16 end")
        page = seed(960, 960, 4)
        apply(patch(page, shift_ms=250/960))
        assert g.physical() == packet(960, 961, 4)
    finally:
        lua.execute("reaper.MIDI_GetPPQPosFromProjTime=inverse")
    for old, delta in ((1, 126), (127, -126)):
        page = seed(velocity=old)
        apply(patch(page, velocity_delta=delta))
        assert g.physical() == packet(960, 2640, 120, old+delta)
    page = seed()
    no_change = patch(page, shift_ms=0, velocity_delta=0)
    assert json.loads(query("batch " + wire(no_change)))["state"] == "already_satisfied"
    assert g.sets == g.blocks == 0
    for mode in ("held", "takeover"):
        seed()
        commit, _ = prepare(wire(no_change, rename))
        g.fault = mode
        result = json.loads(query(commit))
        assert result["skipped"] == [1] and g.sets == 0
        if mode == "held":
            assert result["state"] == "applied" and result["writes_performed"] == 1
        else:
            assert result["state"] == "rolled_back" and result["operation_index"] == 1
            assert result["restored_steps"] == [1] and g.physical() == g.handed
    seed()
    for edit, code in ((dict(velocity_delta=-80), "INVALID_VELOCITY"), (dict(velocity_delta=48), "INVALID_VELOCITY"),
                       (dict(shift_ms=.01), "MIDI_RESOLUTION"), (dict(shift_ms=-.01), "MIDI_RESOLUTION"),
                       (dict(shift_ms=-1375.001), "INVALID_NOTE"), (dict(shift_ms=3100), "INVALID_NOTE")):
        rejected("batch " + wire(patch(page, **edit)), code)
    page = seed(96, 96, 20)
    rejected("batch " + wire(patch(page, shift_ms=50, duration=1)), "MIDI_RESOLUTION")
    page = seed(neighbor=3120)
    a, b = [dict(note_ref=e["note_ref"]) for e in page["notes"]]
    rejected("batch " + wire(operation(page, dict(a, shift_ms=251))), "NOTE_OVERLAP")
    rejected("batch " + wire(operation(page, dict(a, shift_ms=200), dict(a, velocity_delta=1))), "DUPLICATE_NOTE")
    apply(operation(page, dict(a, shift_ms=250)))
    assert g.physical() == packet(960, 3000, 120, neighbor=3120)
    page = seed(neighbor=3120)
    mixed = operation(page, dict(a, shift_ms=250), dict(b, remove=True),
                      dict(insert=True, tick=3600, duration=60, pitch=60, velocity=81, channel=4))
    result = apply(mixed)
    assert g.physical() == packet(960, 3000, 120, neighbor=3600)
    assert result["notes_updated"] == result["notes_inserted"] == result["notes_removed"] == 1
    print("Both directions across tempo, sub-tick lengths, velocities, boundaries, overlap and mixed edits OK")

    page = seed()
    op = patch(page, shift_ms=250.125, velocity_delta=-5)
    cmd = wire(op)
    old = wire(patch(page, velocity=75))
    assert ",rel," not in old and old.endswith("ffffffffffffffffff4bff00")
    header, record = cmd.split(",rel,")
    assert len(record) == 54 and record[34:36] == "c0"
    assert struct.unpack(">db", bytes.fromhex(record[36:])) == (250.125, -5)
    for bad in (record[:-2], record + "00", record[:12]+"00000001"+record[20:],
                record[:30]+"4b"+record[32:], record[:34]+"e0"+record[36:],
                record[:34]+"d0"+record[36:], record[:34]+"80"+record[36:],
                record[:34]+"40"+record[36:], record[:-2]+"7f", record[:-2]+"80",
                record[:36]+struct.pack(">db", float("nan"), 1).hex(),
                record[:36]+struct.pack(">db", float("inf"), 1).hex()):
        rejected("batch " + header + ",rel," + bad, "INVALID_NOTE")
    rejected("batch " + header + "," + record[:36], "INVALID_NOTE")
    assert server.preview(Capture(True), project, dict(operations=[dict(op, edits=op["edits"]*5000)]))[
        "error"] == "BATCH_TOO_LARGE"
    for field in ("B_LOOPSRC", "C_LOCK", "I_GROUPID", "D_STARTOFFS", "D_PLAYRATE"):
        g.it[field] = 2 if field == "D_PLAYRATE" else 1
        rejected("batch " + cmd, "PROTECTED_ITEM" if field in ("C_LOCK", "I_GROUPID") else "UNSUPPORTED_MIDI_SOURCE")
        g.it[field] = 1 if field == "D_PLAYRATE" else 0
    for mode, code in (("takes", "PROTECTED_ITEM"), ("pool", "SHARED_MIDI_SOURCE"),
                       ("file", "UNSUPPORTED_MIDI_SOURCE"), ("nan", "MIDI_UNAVAILABLE"), ("map", "MIDI_UNAVAILABLE")):
        g.fault = mode
        rejected("batch " + cmd, code)
    print("Legacy bytes, malformed extension, budget, locked/grouped/shared/looped/rate/offset/file/NaN refusals OK")

    for attr, value, code in (("version", "changed", "ITEM_CHANGED"), ("takeGuid", "other", "STALE_NOTE"),
                              ("remap", True, "PLAN_CHANGED")):
        seed()
        commit, _ = prepare(cmd)
        setattr(g, attr, value)
        rejected(commit, code)
    seed()
    commit, _ = prepare(cmd)
    seed(velocity=70)
    rejected(commit, "STALE_NOTE")
    for mode, state in (("before", "rejected"), ("after", "partial"), ("refuse", "rolled_back"),
                        ("rename", "rolled_back"), ("takeover", "partial")):
        seed()
        original = g.physical()
        commit, _ = prepare(wire(op, rename) if mode in ("rename", "takeover") else cmd)
        g.fault = mode
        result = json.loads(query(commit))
        assert result["state"] == state, result
        if state == "partial":
            assert result["remaining_steps"] == [1] and g.sets == 1
            if mode == "takeover":
                assert g.physical() == g.handed
        else:
            assert g.physical() == original and g.sets == {"before": 0, "rename": 2, "refuse": 1}[mode]
        print(mode, state, result["error"], "restored", result["restored_steps"], "remaining", result["remaining_steps"])
    for mode in ("armed", "global", "record"):
        seed()
        commit, _ = prepare(wire(op, rename))
        g.fault = mode
        result = json.loads(query(commit))
        assert result["state"] == "partial" and 1 in result["remaining_steps"] and g.sets == 1, (mode, result)
    print("No raw MIDI restorer after track or global automation takeover or recording")
    seed()


async def stdio(demand):
    entry = StdioServerParameters(command=sys.executable, args=["-B", "-X", "utf8", str(Path(__file__).resolve()),
                                                               "--model", str(int(demand))])
    async with stdio_client(entry) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert "marine_changes_apply" not in tools
        intro = (await client.call_tool("marine_project_get", dict(
            full=True, definitions=["item.edit_notes"]))).structuredContent
        assert "midi.relative_notes" in intro["features"]
        page = (await client.call_tool("marine_timeline_get", timeline)).structuredContent
        op = patch(page, shift_ms=250, velocity_delta=-5)
        definition = Validator(intro["definitions"]["item.edit_notes"])
        definition.validate(op)
        good = await client.call_tool(server.PREVIEW, dict(project_ref=project, operations=[op]))
        assert not good.isError and good.structuredContent["writes_performed"] == 0, good
        sample = good.structuredContent["changes"][0]["relative_example"]
        assert sample["start_ppq"] == 3000 and sample["velocity"] == 75
        for value, field in ((dict(tick=10, shift_ms=1), "shift_ms"), (dict(velocity=80, velocity_delta=1), "velocity_delta"),
                             (dict(shift_ms=0, remove=True), "shift_ms"), (dict(velocity_delta=-127), "velocity_delta"),
                             (dict(shift_ms=True), "shift_ms"), (dict(velocity_delta=1.5), "velocity_delta"),
                             (dict(velocity_delta=False), "velocity_delta"), (dict(shift_ms=None), "shift_ms"),
                             (dict(insert=True, tick=0, duration=4, pitch=61, velocity=70, shift_ms=1), "shift_ms")):
            bad = operation(page, value) if "insert" in value else patch(page, **value)
            assert not definition.is_valid(bad)
            reply = await client.call_tool(server.PREVIEW, dict(project_ref=project, operations=[bad]))
            data = reply.structuredContent
            assert reply.isError and data["error"] == "INVALID_ARGUMENTS" and data["writes_performed"] == 0, data
            assert data["path"] == ["operations", 0, "edits", 0, field], data
        for value, error in ((dict(velocity_delta=50), "INVALID_VELOCITY"), (dict(shift_ms=.01), "MIDI_RESOLUTION"),
                             (dict(shift_ms=-5000), "INVALID_NOTE")):
            reply = await client.call_tool(server.PREVIEW, dict(project_ref=project, operations=[patch(page, **value)]))
            assert reply.isError and reply.structuredContent["error"] == error and reply.structuredContent["next_step"]
        assert (await client.call_tool("marine_timeline_get", timeline)).structuredContent == page
        print("MCP stdio READ", intro["catalog_mode"], "schemas, paths, host errors, preview without writes OK")


if __name__ == "__main__":
    if "--model" in sys.argv:
        seed()
        server.Bridge = lambda profile: Memory()
        asyncio.run(server.run(Path(), bool(int(sys.argv[-1]))))
    else:
        check_model()
        for mode in (False, True):
            asyncio.run(stdio(mode))
