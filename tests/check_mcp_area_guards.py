"""Model host. Exercise actual native area references, both Actions and the write journal."""
import json
import struct

import check_mcp_audio_insert as wav
import check_mcp_insert_audition as clips
import check_mcp_note_bounds as notes
from build_lab import assembled_actions
from check_mcp_note_audition import propose
from check_mcp_relative_notes import g, lua, prepare, project, query, rename, track, wire


# Include a same-named track and MASTER. User gestures deliberately leave
# GetProjectStateChangeCount alone, including while an Action is executing.
GEOMETRY = r"""
local r=reaper
local prop,valid=r.GetSetMediaTrackInfo_String,r.ValidatePtr2
local master=r.GetMasterTrack()
function r.GetSetMediaTrackInfo_String(t,k,v,set)
  if k=="P_RAZOREDITS_EXT" then
    assert(not set)
    if onAreaRead then onAreaRead() end
    razorReads=razorReads+1
    return true,t.ext or ""
  end
  if k=="P_RAZOREDITS" then assert(not set);return true,t.raw or (t.ext or ""):gsub(","," ") end
  return prop(t,k,v,set)
end
function r.ValidatePtr2(p,t,k)
  if k=="MediaTrack*" and (t==master or t==secondTrack) then return true end
  return valid(p,t,k)
end
function r.GetSet_LoopTimeRange2(_,set,loop)
  assert(not set and not loop)
  return left,right
end
function r.IsTrackSelected(t) return t.chosen==true end
function r.CountSelectedTracks2(_,include)
  return (include and master.chosen and 1 or 0)+(firstTrack.chosen and 1 or 0)+(secondTrack.chosen and 1 or 0)
end
function r.GetSetTrackGroupMembership() return 0 end
r.GetSetTrackGroupMembershipHigh,r.GetToggleCommandState=r.GetSetTrackGroupMembership,r.GetSetTrackGroupMembership
function clearGeometry()
  left,right,gesture,razorReads=0,0,nil,0
  for _,t in ipairs({firstTrack,secondTrack,master}) do t.chosen,t.raw,t.ext=false,nil,nil end
end
clearGeometry()
"""

MIDI = r"""
local r=reaper
firstTrack,secondTrack=r.GetTrack(),{name="Keys"}
local guid,info=r.GetTrackGUID,r.GetMediaTrackInfo_Value
function r.CountTracks() return 2 end
function r.GetTrack(_,i) return i==1 and secondTrack or firstTrack end
function r.GetTrackGUID(t) return t==secondTrack and ("D"):rep(32) or guid(t) end
function r.GetMediaTrackInfo_Value(t,k)
  if k=="IP_TRACKNUMBER" and t==secondTrack then return 2 end
  if k=="I_FREEMODE" and t.mode then return t.mode end
  if k=="I_NUMFIXEDLANES" and t.mode==2 then return 2 end
  return info(t,k)
end
function r.GetMediaItemTrack(x) return x.owner or firstTrack end
function r.CountTrackMediaItems(t)
  local n=0
  for _,x in ipairs(items) do if r.GetMediaItemTrack(x)==t then n=n+1 end end
  return n
end
function r.GetTrackMediaItem(t,i)
  for _,x in ipairs(items) do
    if r.GetMediaItemTrack(x)==t then
      if i==0 then return x end
      i=i-1
    end
  end
end
local source,make=seed,r.CreateNewMIDIItemInProj
function seed(...)
  source(...)
  it.origin,it.tail,items=1,6*res,{it}
end
function r.CreateNewMIDIItemInProj(t,...)
  local x=make(t,...)
  x.owner=t
  if gesture=="create" then firstTrack.ext="" end
  return x
end
function r.DeleteTrackMediaItem(t,x)
  assert(t==x.owner)
  for i,v in ipairs(items) do
    if v==x then table.remove(items,i);it=items[#items];return true end
  end
  return false
end
local begin,finish,write,read=r.Undo_BeginBlock2,r.Undo_EndBlock2,r.MIDI_SetAllEvts,r.MIDI_GetNote
function r.Undo_BeginBlock2(...)
  begin(...)
  if fault=="occupied" then items[1].GUID=("8"):rep(32) end
  if gesture=="before" then firstTrack.ext="" end
  if gesture=="deselect" then secondTrack.chosen=false end
end
function r.Undo_EndBlock2(...)
  finish(...)
  if gesture=="closed" then firstTrack.ext="" end
end
function r.MIDI_SetAllEvts(t,s)
  local ok=write(t,s)
  if gesture=="after" then firstTrack.ext="" end
  if gesture=="other" then secondTrack.ext="" end
  if gesture=="takeover" then
    t.raw=t.raw:gsub("\x90\x24\x60","\x90\x24\x5f")
    firstTrack.ext,handed="",physical()
  end
  if gesture=="armed" then firstTrack.ext,automation="",3 end
  return ok
end
function r.MIDI_GetNote(...)
  if gesture=="page" then firstTrack.ext="" end
  return read(...)
end
function onAreaRead()
  if not handover or blocks==0 or not it then return end
  local kind=handover
  handover=nil
  if kind=="move" then it.owner=secondTrack
  elseif kind=="position" then it.D_POSITION=1
  elseif kind=="lock" then it.C_LOCK=1
  elseif kind=="group" then it.I_GROUPID=7
  elseif kind=="pool" then peer={source=it}
  elseif kind=="version" then version="user edit"
  elseif kind=="record" then recording=4
  elseif kind=="automation" then automation=3
  elseif kind=="name" then firstTrack.name="User" end
end
"""


def reset(ppq=960):
    g.reset(ppq)
    g.clearGeometry()
    g.firstTrack.mode = g.secondTrack.mode = None


def read(command):
    return json.loads(query(command))


def areas(source="razor"):
    result = read("project read pcm context areas")["context"]["areas"][source]
    assert result["state"] == "ok", result
    return result["rows"]


def reject(command, code):
    before = g.sets, g.creates, g.blocks
    result = read(command)
    assert result["error"] == code and result.get("writes_performed", 0) == 0, result
    assert before == (g.sets, g.creates, g.blocks)
    return result


def midi(row, data="00000000000000782460"):
    return f"M,{row['track_ref']},area,{row['area_ref']},4d494449,{data}"


def split():
    reset()
    g.firstTrack.ext = '0 0.5 "",1 3 ""'
    g.secondTrack.ext = '0.25 0.75 ""'
    return areas()


def check_insert():
    rows = split()
    assert [row["number"] for row in rows] == [1, 1, 2]
    assert rows[0]["track_ref"] == track and all(row["editable"] for row in rows)
    cmd = " ".join(map(midi, rows))
    reject("batch "+cmd+" "+midi(rows[0]), "ITEM_OVERLAP")
    reject("batch "+midi(rows[2]).replace(rows[2]["track_ref"], track), "AREA_TRACK_MISMATCH")
    reject("batch "+midi(rows[0], "00000000000003c12460"), "INVALID_NOTE")
    reject("batch "+midi(rows[0]).replace(project[2:], "f"*32), "STALE_AREA")
    reject("batch "+midi(rows[0]).replace(",4d49", ",ms,0,960,4d49"), "INVALID_MIDI")
    commit, first = prepare(cmd)
    assert first["area_ref"] == rows[0]["area_ref"] and first["length_seconds"] == .5
    g.secondTrack.ext = '0.25 0.76 ""'
    reject(commit, "STALE_AREA")
    g.secondTrack.ext = '0.25 0.75 ""'
    done = read(commit)
    assert done["state"] == "applied" and done["writes_performed"] == 3 and g.blocks == 1, done
    assert [x["area_ref"] for x in done["verified"]] == [x["area_ref"] for x in rows]
    for i, row in enumerate(rows, 1):
        x = g["items"][i]
        assert (x.D_POSITION, x.D_POSITION+x.D_LENGTH) == (row["start_seconds"], row["end_seconds"])
        assert (x.notes[1][3], x.notes[1][4], x.notes[1][6], x.notes[1][7]) == (0, 120, 36, 96)
    assert areas()[0]["item_count"] == 1
    reject("batch "+cmd, "ITEM_OVERLAP")
    assert g.firstTrack.ext == '0 0.5 "",1 3 ""' and g.secondTrack.ext == '0.25 0.75 ""'
    for mode in (1, 2):
        split()
        g.firstTrack.mode = mode
        reject("batch "+midi(areas()[0]), "AREA_NOT_EDITABLE")
    split()
    g.firstTrack.ext = '0 1 "'+"E"*32+'"'
    reject("batch "+midi(areas()[0]), "AREA_NOT_EDITABLE")
    split()
    g.firstTrack.ext, g.firstTrack.raw = '0 1 "" 0 0.5', '0 1 ""'
    reject("batch "+midi(areas()[0]), "AREA_NOT_EDITABLE")
    reset()
    g.firstTrack.ext = ",".join(f'{i} {i+.25} ""' for i in range(32))
    blocks = areas()
    g.razorReads = 0
    assert read("batch "+midi(blocks[0]))["state"] == "previewed"
    single, g.razorReads = g.razorReads, 0
    all_blocks = " ".join(map(midi, blocks))
    assert len(read("batch "+all_blocks)["changes"]) == 32 and g.razorReads == single > 0
    commit, _ = prepare(all_blocks)
    assert read(commit)["state"] == "applied" and g.creates == 32 and g.blocks == 1
    print("Razor blocks on two tracks, independent gaps, occupied and non-media refusal OK")


def check_failures():
    rows = split()
    commit, _ = prepare(" ".join(map(midi, rows)))
    for gesture, state, writes in (("before", "rejected", 0), ("create", "rolled_back", 0),
                                   ("after", "rolled_back", 1), ("other", "rolled_back", 1),
                                   ("closed", "partial", 3)):
        split()
        g.gesture = gesture
        result = read(commit)
        assert (result["state"], result["error"], g.sets) == (state, "STALE_AREA", writes), result
        assert len(g["items"]) == (3 if state == "partial" else 0)
        assert result["remaining_steps"] == ([3, 2, 1] if state == "partial" else [])
        assert result["restored_steps"] == ([1] if state == "rolled_back" else [])
    for gesture in ("takeover", "armed"):
        split()
        g.gesture = gesture
        result = read(commit)
        assert result["state"] == "partial" and result["remaining_steps"] == [1], result
        assert g.creates == g.sets == len(g["items"]) == 1
        if gesture == "takeover":
            assert g.physical() == g.handed and "90245f" in g.handed
    split()
    g.fault = "occupied"
    result = read(commit)
    assert result["state"] == "rolled_back" and result["error"] == "ITEM_OVERLAP", result
    assert len(g["items"]) == 1 and g["items"][1].D_POSITION == 1
    # At 480 PPQ the requested 237 ticks end exactly on the window's
    # fractional edge. The nearest source release (119) would fall outside.
    reset(480)
    g.firstTrack.ext = '0.5 0.6234375 ""'
    commit, _ = prepare(midi(areas()[0], "00000000000000ed2460"))
    result = read(commit)
    assert result["state"] == "rolled_back" and result["error"] == "NOTE_OUTSIDE_WINDOW", result
    assert not len(g["items"]) and g.sets == 0
    print("No revision: drift before creation, after setters and at block close, occupancy and rounding OK")


def phrase():
    reset(notes.PPQ)
    page = notes.seed()
    g.firstTrack.ext = f'{.5+102/notes.PPQ/2:.17f} {.5+106/notes.PPQ/2:.17f} ""'
    g.secondTrack.ext = g.firstTrack.ext
    first, second = areas()
    return page, first["area_ref"], second["area_ref"]


def check_ownership():
    # Even a read-only geometry scan can hand over a take. The last lock,
    # stream, item and pool checks must all follow that scan.
    for new in (False, True):
        for fault in ("move", "position", "lock", "group", "pool", "version", "record", "automation", "name"):
            if new:
                cmd = midi(split()[0])
            else:
                page, token, _ = phrase()
                cmd = notes.change(page, velocity=74)+notes.window(token, "008")
            commit, _ = prepare(cmd)
            g.handover = fault
            result = read(commit)
            assert g.handover is None and g.sets == 0, (fault, result)
            assert result["state"] in (("partial", "rolled_back") if new else ("rejected",)), (fault, result)
            if not new:
                assert g.physical() == notes.packet(notes.SOURCE)
            elif result["state"] == "partial":
                assert result["remaining_steps"] == [1] and not len(g.it.notes)
    print("Track, item, pool and transport handover during the area scan prevented all 18 MIDI setters")


def check_notes():
    page, token, other = phrase()
    item = page["item"]["item_ref"]
    read_window = f"timeline timed_note_refs {item} 0 32 - w_{token} 1,1 -"
    result = read(read_window)
    assert result["note_window"]["area_ref"] == token
    assert [n["within"] for n in result["notes"]] == ["before", "crossing", "inside", "inside", "crossing", "after"]
    reject(read_window.replace(token, other), "AREA_TRACK_MISMATCH")
    g.gesture = "page"
    reject(read_window, "STALE_AREA")
    page, token, other = phrase()
    chord = notes.ref(page, 103, 3)
    guard = notes.window(token, "008", (chord,))
    change = notes.change(page, velocity=74)+guard
    reject("batch "+change.replace(token, other), "AREA_TRACK_MISMATCH")
    reject("batch "+notes.change(page, pitch=36)+guard, "NOTE_FIELD_DENIED")
    reject("batch "+notes.change(page, chord, velocity=68)+guard, "NOTE_PROTECTED")
    for edge in (notes.ref(page, 101, 2), notes.ref(page, 104, 3)):
        reject("batch "+notes.change(page, edge, velocity=68)+guard, "NOTE_OUTSIDE_WINDOW")
    updated = notes.SOURCE.copy()
    updated[7] = (103, 3, "933c4a")
    commit, preview = prepare(change)
    assert preview["note_window"]["area_ref"] == token
    assert read(commit)["state"] == "applied" and g.physical() == notes.packet(updated)
    for gesture, state in (("before", "rejected"), ("after", "rolled_back"), ("closed", "partial")):
        phrase()
        g.gesture = gesture
        result = read(commit)
        assert (result["state"], result["error"]) == (state, "STALE_AREA"), result
        assert g.physical() == notes.packet(updated if state == "partial" else notes.SOURCE)
    phrase()
    command = notes.change(page, velocity=85)+guard+" "+wire(rename)
    commit, _ = prepare(command)
    g.gesture = "before"
    result = read(commit)
    assert result["skipped"] == [1] and result["error"] == "STALE_AREA" and not g.sets
    assert g.firstTrack.name == "Keys"
    phrase()
    command = notes.precise(page, notes.pair(104, 105))+notes.window(token, "180", (chord,))+",replace"
    src = notes.SOURCE
    after = src[:7]+[src[8]]+src[10:12]+[(104, 0, "933c4f"), (105, 0, "833c00")]+src[12:]
    result = notes.applied(command, after)
    assert result["replace_within"] and result["notes_removed"] == result["notes_inserted"] == 1
    print("Exact context, crossing notes, permissions, local replacement, retained bytes and skipped edit OK")


def offset(unit, start, duration):
    return unit+struct.pack(">dd", start, duration).hex()


def check_offsets():
    # The item starts at .5 s, the window at 1.5 s. At 2 s the tempo
    # changes from 120 to 60. Half a beat, then one beat, spans 1.75–2.5 s.
    page, _, _ = phrase()
    g.firstTrack.ext = '1.5 3 ""'
    token = areas()[0]["area_ref"]
    g.left, g.right, g.firstTrack.chosen = 1.5, 3, True
    selected = areas("selection")[0]["area_ref"]

    def new(unit, start, duration, target=None):
        return notes.precise(page, offset(unit, start, duration), pitch=36, target=target)

    ms, ticks = new("w", 250, 750), new("q", 480, 960)
    guard = notes.window(token, "080")
    reject("batch "+ms, "INVALID_NOTE_WINDOW")
    reject("batch "+ticks+notes.window("-", "080"), "INVALID_NOTE_WINDOW")
    reject("batch "+new("q", 480, 960, notes.ref(page))+notes.window(token), "INVALID_NOTE")
    reject("batch "+ticks+notes.window(token, "008"), "NOTE_FIELD_DENIED")
    reject("batch "+ticks+notes.window(offset("q", 0, 960)), "INVALID_NOTE_WINDOW")
    for bad in (new("w", -1, 10), new("q", .25, 4), new("q", 1, 0), new("q", 2, .125),
                new("q", 100000000, 1), new("w", 0, 86400001)):
        reject("batch "+bad+guard, "INVALID_NOTE")
    # Requested release is outside but would round back in. Conversely, an
    # in-window offset may round its onset before a fractional left edge.
    reject("batch "+new("w", 1250.00001, 250)+guard, "NOTE_OUTSIDE_WINDOW")
    reject("batch "+new("q", 961, 960)+guard, "NOTE_OUTSIDE_WINDOW")
    reject("batch "+new("w", 0, 20)+notes.window(notes.pair(1500.01, 1800, True)), "NOTE_OUTSIDE_WINDOW")
    reject("batch "+new("q", 0, 48)+notes.window(notes.pair(250, 1800, True)), "NOTE_OUTSIDE_WINDOW")
    results = []
    for span in (token, selected, notes.pair(1500, 3000, True), notes.pair(7680, 15360)):
        for command, field, value in ((ms, "offset_ms", 250), (ticks, "offset_tick", 480)):
            notes.seed()
            commit, preview = prepare(command+notes.window(span, "080"))
            example = preview["timing_example"]
            assert example[field] == value and example["actual_start_ms"] == 1250
            assert (example["start_ppq"], example["end_ppq"], example["actual_duration_ms"]) == (9600, 13440, 750)
            done = read(commit)
            assert done["state"] == "applied" and done["verified"][0]["timing_example"] == example
            results.append(g.physical())
    assert len(set(results)) == 1
    notes.seed()
    commit, _ = prepare(ticks+guard)
    g.remap = True
    reject(commit, "PLAN_CHANGED")
    notes.seed()
    cmd = "q,4,120,1,0,4000 r,master,-,0 "+new("q", 0, 240)+notes.window(token, "180")+",replace,variants"
    proof, data = freeze(cmd)
    assert data["changes"][0]["replace_within"]
    root = "V"+"2"*32
    pinned, _ = propose(f"{proof} {root}|1 {cmd}")
    stamp = pinned.split(" ", 1)[0].split("_midi")[1]
    prefix = f"{proof} {root}|1~{stamp}|2:v1_-_"
    payload = ms.removeprefix(notes.header(page))
    chosen, candidate = propose(prefix+payload+" "+cmd)
    assert candidate["changes"][0]["notes_inserted"] == 2
    assert read("choose "+chosen)["state"] == "applied"
    assert [(g.it.notes[i][3], g.it.notes[i][4]) for i in (7, 8)] == [(7680, 8640), (9600, 13440)]
    print("Window-relative ms and ticks, tempo step, both sides of rounding, units and insert-only intent OK")


def freeze(cmd):
    proof, data, title = query("prepare "+cmd).split("\n", 2)
    assert query(f"verify {proof} {cmd}").split("\n", 2)[2] == title
    assert read(f"begin {proof} {cmd}")["state"] == "authorized"
    assert g.blocks == g.sets == g.creates == 0
    return proof, json.loads(data)


def check_variants(worker):
    page, token, _ = phrase()
    guard = notes.window(token, "008", (notes.ref(page, 103, 3),))
    cmd = "q,4,120,1,0,2000 r,master,-,0 "+notes.change(page, velocity=74)+guard+",variants"
    proof, data = freeze(cmd)
    assert data["scope"]["note_variants"]
    root = "V"+"1"*32
    pinned, _ = propose(f"{proof} {root}|1 {cmd}")
    first = pinned.split(" ", 1)[0]
    request = f"variant {first} {root}|1 0 10 {cmd}"
    one = read(request)
    assert one["notes"][2]["velocity"] == 74 and one["notes"][3]["kept"]
    prefix = f"{proof} {root}|1~{first.split('_midi')[1]}|2:v1_{one['note_snapshot']}_"
    reject("trial "+prefix+notes.change(page, pitch=36).split(",")[-1]+" "+cmd, "NOTE_FIELD_DENIED")
    proposal = prefix+notes.change(page, velocity=68).split(",")[-1]+" "+cmd
    chosen, candidate = propose(proposal)
    assert candidate["changes"][0]["note_window"]["area_ref"] == token
    side = lua.table(controls=lua.table())
    result = worker(project[2:]+" 0 trial "+chosen, side)
    assert result.state == "applied" and g.it.notes[3][7] == 68
    heard = g.physical()
    side.verifyTakes()
    g.secondTrack.ext = ""
    assert not g.pcall(side.verifyTakes)[0]
    phrase()
    g.firstTrack.ext = ""
    for command in (request, "trial "+proposal, "choose "+chosen):
        reject(command, "STALE_AREA")
    phrase()
    assert read("choose "+chosen)["state"] == "applied" and g.physical() == heard
    print("Two MIDI variants, per-round authority and exact copy/choice bytes with moved selection OK")


def selection():
    reset()
    g.left, g.right = .5, 5
    g.firstTrack.chosen = g.secondTrack.chosen = True
    return areas("selection")


def check_listen(worker):
    target, companion = selection()
    token = target["area_ref"]
    lookup = "timeline region_window "+token+","
    error = reject(lookup+"-,-,0,0", "BAD_AREA_WINDOW")
    assert error["details"]["area_usable_ms"] == 4500
    for spec in ("0,4001,0,0", "0,19,0,0", "0,4000,1,0", "2500,4501,0,0", "0,400,501,0"):
        reject(lookup+spec, "BAD_AREA_WINDOW")
    assert read(lookup+"0,4000,0,0")["duration_ms"] == 4000
    assert read(lookup+"0,20,0,0")["duration_ms"] == 20
    assert read(lookup+"-,-,0,0 local")["duration_ms"] == 4500
    q = f"q,0,120,0,500,4500,region,{token},-,-,0,0 r,master,-,0"
    assert freeze(q)[1]["window"]["duration_ms"] == 4500
    for share in ("m", "1"):
        reject("batch "+q[:-1]+share, "BAD_WINDOW")
    reject("batch q,0,120,0,500,4500", "BAD_WINDOW")
    reject("batch q,6,120,0,500,16000 r,master,-,0", "LOCAL_AUDITION_BUDGET")
    reject("batch q,1,120,0,500,16001 r,master,-,0", "BAD_WINDOW")
    spec = "125,3625,100,100"
    window = read(lookup+spec)
    assert (window["start_ms"], window["duration_ms"]) == (525, 3700)
    assert window["area"]["within_ms"] == [125, 3625]
    assert (window["area"]["start_seconds"], window["area"]["end_seconds"]) == (.5, 5)
    q = f"q,0,120,0,525,3700,region,{token},{spec} r,post_fader,{companion['track_ref']},0"
    proof, body = freeze(q)
    assert body["area"] == window["area"] and body["window"]["track_number"] == 2
    reject("batch "+q.replace(",525,", ",524,"), "AREA_CHANGED")
    g.secondTrack.chosen = False
    for phase in ("verify", "begin"):
        reject(f"{phase} {proof} {q}", "STALE_AREA")
    g.secondTrack.chosen = True
    g.right = 5.25
    reject(f"verify {proof} {q}", "STALE_AREA")

    selection()
    mixed = wire(clips.clip).split(",", 5)[5]
    op = f"M,{track},area,{token},{mixed}"
    cmd = q.replace("q,0,120,0", "q,3,120,1")+" "+op
    proof, body = freeze(cmd)
    assert body["changes"][0]["length_seconds"] == 4.5 and body["window"]["duration_ms"] == 3700
    head, data = query(f"trial {proof} - {cmd}").split("\n")
    assert head.startswith("@midi ") and json.loads(data)["state"] == "candidate"
    pinned = f"{proof}_midi{head[6:]} - {cmd}"
    g.firstTrack.chosen = False
    reject(f"trial {proof} - {cmd}", "STALE_AREA")
    ok, error = g.pcall(worker, project[2:]+" 0 trial "+pinned, lua.table(controls=lua.table()))
    assert not ok and error.error == "STALE_AREA" and not g.creates
    selection()
    selected = clips.worker_request(worker, pinned)
    heard = g.physical()
    assert g.it.D_POSITION == .5 and g.it.D_LENGTH == 4.5 and g.it.D_PITCH == 1
    selection()
    g.left = .25
    reject("choose "+selected, "STALE_AREA")
    selection()
    g.gesture = "deselect"
    assert read("choose "+selected)["error"] == "STALE_AREA" and g.creates == 0
    selection()
    done = read("choose "+selected)
    assert done["state"] == "applied" and g.physical() == heard
    assert done["verified"][0]["track_ref"] == track and done["area"]["area_ref"] == token
    assert g.firstTrack.chosen and g.secondTrack.chosen and g.left == .5 and g.right == 5
    g.firstTrack.ext = '0.50025 1.00075 ""'
    razor = areas()[0]["area_ref"]
    rounded = read(f"timeline region_window {razor},-,-,10,10")
    assert (rounded["start_ms"], rounded["duration_ms"]) == (491, 519)
    print("Listen/choose, cross-track monitoring, mixed-unit clip, inward ms and independent edit bounds OK")
    return q


def check_render_selection(cmd):
    # Run the worker up to the actual render command. No file or DAW access.
    selection()
    proof, _ = freeze(cmd)
    source = assembled_actions()["Render.lua"].split("local round,last", 1)[0]
    run = lua.execute("local os={remove=function() return true end}\n"+source+"\nreturn run")
    lua.execute(r"""
local r=reaper
local prior=r.EnumProjects
function r.EnumProjects(...) return prior(...),"X:/MarineMCP/Render-ffff/snapshot.rpp" end
function r.SetOnlyTrackSelected(t)
  assert(t==secondTrack)
  firstTrack.chosen,secondTrack.chosen=false,true
end
function r.CountSelectedTracks() return r.CountSelectedTracks2(nil,false) end
function r.GetSelectedTrack() return firstTrack.chosen and firstTrack or secondTrack end
local values={}
function r.GetSetProjectInfo(_,k,v,set)
  if set then values[k]=v end
  return values[k]
end
function r.GetSetProjectInfo_String(_,k,v,set)
  if k=="RENDER_TARGETS" then
    if gesture=="redirect" then firstTrack.chosen,secondTrack.chosen=true,false end
    if gesture=="retime" then right=6 end
    return true,"X:/MarineMCP/Render-ffff/round0_2.wav"
  end
  return true,v
end
function r.file_exists() return false end
function r.Main_OnCommand() error("REACHED_RENDER",0) end
""")
    for gesture, expected in ((None, "REACHED_RENDER"), ("redirect", "TRACK_CHANGED"), ("retime", "STALE_AREA")):
        selection()
        g.gesture = gesture
        ok, err = g.pcall(run, 0, project[2:]+f" 0 begin {proof} {cmd}")
        assert not ok and (err if isinstance(err, str) else err.error) == expected, err
    print("Disposable worker may select its own stem only, with original membership and time rechecked OK")


def check_audio():
    scene = wav.lab()
    scene.vm.execute(r"""
local r=reaper
firstTrack,secondTrack=a,b
b.guid,c.guid=("B"):rep(32),("C"):rep(32)
items[1].GUID=("2"):rep(32)
local master={guid=("D"):rep(32)}
function r.GetMasterTrack() return master end
local sample=r.MarineRead_Sample
function r.MarineRead_Sample(s)
  if s=="?" then return "" end
  return sample(s)
end
r.get_config_var_string=false
r.IsProjectDirty,r.GetCursorPosition,r.GetProjectLength=r.time_precise,r.time_precise,r.time_precise
function r.GetAppVersion() return "Model" end
function r.GetProjectName() return "Model" end
function r.TimeMap2_timeToQN(_,t) return t*2 end
function r.TimeMap2_timeToBeats(_,t) return t*2,0 end
function r.TimeMap_GetTimeSigAtTime() return 4,4,120 end
""")
    scene.vm.execute(GEOMETRY)
    scene.g.firstTrack.ext = '1 1.1 "",1.5 1.55 "",2 3 ""'

    def ask(cmd):
        return scene.ask(cmd, key=project[2:])

    result, _ = ask("project read pcm context areas")
    exact, short, long = result["context"]["areas"]["razor"]["rows"]

    def operation(row):
        return f"w,{row['track_ref']},area,{row['area_ref']},{wav.A.encode().hex()}"

    assert ask("batch "+operation(short))[0]["error"] == "AREA_TOO_SHORT"
    cmd = operation(exact)+" "+operation(long)
    body, proof = ask("prepare "+cmd)
    assert body["state"] == "previewed" and proof
    assert ask(f"verify {proof} {cmd}")[1] == proof
    scene.vm.execute(r"""
local r=reaper
local begin=r.Undo_BeginBlock2
function r.Undo_BeginBlock2(...) watching=true;return begin(...) end
function onAreaRead()
  if not watching then return end
  watching=false
  if change=="name" then a.name="User" else playing=change end
end
function r.GetPlayState() return playing=="record" and 4 or 0 end
function r.GetGlobalAutomationOverride() return playing=="automation" and 3 or -1 end
""")
    for fault, code in (("record", "RECORDING"), ("automation", "AUTOMATION_WRITE"), ("name", "PLAN_CHANGED")):
        scene.g.change = fault
        denied, _ = ask(f"commit {proof} {cmd}")
        assert denied["state"] == "rejected" and denied["error"] == code, denied
        assert scene.g.mutations == scene.g.attached == 0 and len(scene.g["items"]) == 1
        scene.g.change, scene.g.playing, scene.g.a.name = None, None, "Twin"
    done, _ = ask(f"commit {proof} {cmd}")
    assert done["state"] == "applied" and [r["area_ref"] for r in done["verified"]] == [
        exact["area_ref"], long["area_ref"]]
    assert [(r["start_seconds"], r["length_seconds"]) for r in done["verified"]] == [(1, .1), (2, .1)]
    assert ask("batch "+cmd)[0]["error"] == "ITEM_OVERLAP"
    print("WAV at exact and longer area heads, short-window refusal and no overlap OK")


def check_worker_clock():
    """Use the actual worker with private memory files. No clock setter in the project."""
    source = assembled_actions()["Render.lua"]
    code = source[source.index("local function exactTempo("):source.index("local function reloadMix(")]
    lua.execute(r"""
local files,writes,r,io={},0,{},{}
local function requireOK(ok,code) if not ok then error(code,0) end return ok end
function io.open(path,mode)
  assert(files[path] and (mode=="rb" or mode=="wb"))
  return setmetatable({
    read=function(_,size) assert(mode=="rb");return files[path]:sub(1,size) end,
    write=function(_,...)
      assert(mode=="wb")
      writes=writes+1;files[path]=table.concat({...})
      return true
    end,
    flush=function() return true end}, {__close=function() end})
end
""" + code + r"""
local pins="1,3.9024390243902443,105;2,5,113.12345678901234;"
local first="    PT 0.000000000000 123.0000000000 1 262148 0 1 0"
local a="3.902439024390 105.0000000000"
local b="5.000000000000 113.1234567890"
for _,nl in ipairs({"\n","\r\n"}) do
  local function body(x,y)
    return table.concat({"<REAPER_PROJECT", "  <TEMPOENVEX",first,
      "    PT "..x.." 1 262147 0 1 0", "    PT "..y.." 0 0", "  >",
      "  <TRACK", "    PT "..a.." 1 0", "  >", ">", ""},nl)
  end
  for _,name in ipairs({"snapshot","candidate"}) do
    local old=writes
    files[name]=body(a,b)
    exactTempo(name,nil)
    assert(writes==old)
    exactTempo(name,pins)
    assert(writes==old+1 and files[name]==body("3.9024390243902443 105",string.format("5 %.17g",113.12345678901234)))
    for _,bad in ipairs({body("3.902439024391 105.0000000000",b),body(a,"5.000000000000 113.1234567891"),
                         body(a,b)..nl.."  <TEMPOENVEX","<REAPER_PROJECT"..nl..">"}) do
      files[name]=bad
      local ok,why=pcall(exactTempo,name,pins)
      assert(not ok and why=="PLAN_CHANGED" and files[name]==bad and writes==old+1)
    end
  end
end
local a,b,written=.12345678901234562,12.123456789012346,0
local x,y=tonumber(string.format("%.14f",a)),tonumber(string.format("%.14f",b))
function r.GetSet_LoopTimeRange2(p,set,loop,l,h)
  assert(p==0 and not loop)
  if set then written=written+1;x,y=l,h end
  return x,y
end
local proof=string.format("hash_times%.17g,%.17g_exact%s",a,b,pins)
restoreSelection(proof)
assert(written==1 and x==a and y==b)
restoreSelection(proof)
assert(written==1)
x=x+.001
local ok,why=pcall(restoreSelection,proof)
assert(not ok and why=="STALE_AREA" and written==1)
""")
    print("Preserved private snapshot and wet reload clocks, exact PT and selection guards OK")


def run():
    worker = clips.fixture()
    check_worker_clock()
    lua.execute(MIDI)
    lua.execute(GEOMETRY)
    check_insert()
    check_failures()
    check_ownership()
    check_notes()
    check_offsets()
    check_variants(worker)
    check_render_selection(check_listen(worker))
    check_audio()


if __name__ == "__main__":
    run()
