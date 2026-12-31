"""Whole-note auditions and project-ms insert/replace. Model host only, no REAPER."""
import json
from math import isclose
import struct

from jsonschema import Draft202012Validator as Validator

from check_mcp_note_audition import (g, lua, plan, preview, project, propose, query,
                                     rejected, rename, schema, scope, seed, server, setup_copy, write)
from check_mcp_relative_notes import Memory, prepare, timeline, track, wire
from build_lab import assemble_action


def stream(*events):
    raw, prior = bytearray(), 0
    for at, flags, msg in sorted(events, key=lambda e: e[0]):
        raw.extend(struct.pack("<iBI", at-prior, flags, len(msg)//2))
        raw.extend(bytes.fromhex(msg))
        prior = at
    return raw.hex()


def ms(start=1375, duration=250, pitch=60, velocity=70, channel=4):
    return dict(start_ms=start, duration_ms=duration, pitch=pitch, velocity=velocity, channel=channel)


def tick(start=2640, duration=360):
    return dict(tick=start, duration=duration, pitch=60, velocity=70, channel=4)


def replace(page, *notes):
    return dict(op="item.replace_midi", notes=list(notes),
                **{k: page["item"][k] for k in ("item_ref", "item_version")})


def insert(*notes, **fields):
    return dict(op="item.insert_midi", name="Clip", track_ref=track, notes=list(notes),
                **(fields or dict(start_ms=500, duration_ms=4500)))


def overlap_hint(change):
    overlap = json.loads(query("batch " + wire(change)))
    assert overlap["error"] == "NOTE_OVERLAP", overlap
    hint = server._preview_guidance(server._error_next_step(overlap), {"operations": [change]})["next_step"]
    assert "start_ms" in hint and "duration_ms" in hint and "PPQ" not in hint, hint


def contract():
    page = seed()
    op = replace(page, ms(), tick(3000))
    clip = insert(ms(), tick(3000))
    legacy = insert(tick(), start_tick=960, length_ticks=5760)
    assert ",nc,00000a50000001683c4604" in wire(legacy)
    assert ",nm," not in wire(legacy)
    assert ",ms," in wire(clip) and ",nm," in wire(op)
    assert preview([op])["command"].startswith("batch q,1,120,0,0,4000 r,master,-,0 E,")
    assert preview([op], dict(scope, max_rounds=0))["path"] == ["scope", "max_rounds"]
    for step in (op, clip, legacy, insert(ms(), start_tick=960, length_ticks=5760), insert(tick())):
        Validator(server.definition(step["op"])).validate(step)
        schema.validate(dict(project_ref=project, operations=[step]))
    invalid = [dict(legacy, start_ms=1), dict(clip, start_tick=1, length_ticks=2),
               insert(ms(), start_ms=0), insert(ms(), duration_ms=1), insert(ms(), start_tick=0, duration_ms=1)]
    for step in (op, clip):
        for bad in (dict(ms(), tick=0), dict(ms(), duration=1), dict(ms(), tick=0, duration=1),
                    dict(tick(), start_ms=0), dict(tick(), duration_ms=10), ms(-1), ms(0, 0),
                    ms(True), ms(0, False), ms("32"), ms(0, 86400001), ms(86400001),
                    dict(pitch=60, velocity=80), dict(pitch=60, velocity=80, start_ms=1),
                    dict(pitch=60, velocity=80, start_ms=1, duration=10)):
            invalid.append(dict(step, notes=[bad]))
    for step in invalid:
        args = dict(project_ref=project, operations=[step])
        assert not Validator(server.definition(step["op"])).is_valid(step), step
        failure = server._argument_error(server.PREVIEW, args, next(schema.iter_errors(args)))
        assert failure["path"][:2] == ["operations", 0] and failure["writes_performed"] == 0, failure
        assert failure["path"][-1] in ("start_ms", "duration_ms", "tick", "duration"), failure
    bad = wire(op).split(",nm,")[0] + ",nm,"
    for suffix, code in (("", "INVALID_MIDI"), ("01", "INVALID_MIDI"),
                         (struct.pack(">ddBBB", 0, 5, 60, 70, 128).hex(), "INVALID_NOTE"),
                         (struct.pack(">ddBBB", 0, 1.5, 60, 70, 1).hex(), "INVALID_NOTE"),
                         (struct.pack(">ddBBB", float("nan"), 100, 60, 70, 129).hex(), "BAD_VALUES")):
        rejected("batch " + bad + suffix, code)
    for notes in ((ms(), ms(1600)), (ms(), tick(2999)), (tick(), ms(1624.99))):
        rejected("batch " + wire(replace(page, *notes)), "NOTE_OVERLAP")
    overlap_hint(replace(page, ms(), ms(1600)))
    rejected("batch " + wire(replace(page, ms(4250.1, 250))), "INVALID_NOTE")
    rejected("batch " + wire(replace(page, ms(0, .01))), "MIDI_RESOLUTION")
    tiny = replace(page, ms(0, .01))
    error = json.loads(query("batch " + wire(tiny)))
    assert "distinct source pulses" in server._preview_guidance(error, {"operations": [tiny]})["next_step"]
    rejected("batch " + wire(insert(ms(), start_ms=86400000, duration_ms=1)), "INVALID_ITEM_BOUNDS")
    rejected("batch " + wire(insert(ms(0, 11), start_ms=500, duration_ms=10)), "INVALID_NOTE")
    dry = dict(write, duration_seconds=120, render=dict(start_ms=0, duration_ms=1000))
    assert preview([op], dry)["path"] == ["scope", "render", "position"]
    print("Insert/replace schemas, complete mutually exclusive time pairs, legacy bytes and wire refusals OK")


# Keep controllers, flags, attached CCBZ, text, bend, sysex and marker in
# their original physical order. The ambiguous lane has no writable refs.
OTHER = [(0, 16, "b10b40"), (0, 0, "ff0f4343425a200000000000"), (32, 0, "ff014142"),
         (2640, 17, "e10140"), (2640, 0, "f00102f7"), (3000, 0, "b20a30"), (5760, 0, "b07b00")]
ORIGINAL = stream(*OTHER, (480, 1, "933c54"), (960, 1, "933c58"), (1101, 1, "833c2a"), (1101, 1, "933c00"))
DESTINATION = stream((3000, 0, "833c00"), *OTHER, (2640, 0, "933c46"), (2640, 0, "9f3c48"),
                     (2760, 0, "8f3c00"), (3000, 0, "933c46"), (3120, 0, "833c00"))


def ambiguous():
    g.seed(960, ORIGINAL)
    # Match the host's visible shared release without deciding which
    # individual off belongs to which on.
    g.it.notes[1][4] = 1101
    page = server.invoke(Memory(), "marine_timeline_get", timeline)
    assert len(page["notes"]) == 2
    assert all(n["ambiguous"] and "note_ref" not in n and n["selected"] for n in page["notes"])
    return replace(page, ms(), ms(1375, 62.5, channel=16, velocity=72), tick(3000, 120))


def audition():
    worker = setup_copy()

    def render(command):
        return worker(project[2:] + " 0 " + command, lua.table(controls=lua.table()))

    operation = ambiguous()
    cmd, proof, previewed = plan(operation)
    assert "禁止写回" in previewed["confirmation_text"]
    assert render(f"begin {proof} {cmd}").state == "authorized" and g.physical() == ORIGINAL
    pinned, _ = propose(f"{proof} - {cmd}")
    rejected("choose " + pinned, "BAD_SCOPE")
    assert not g.blocks
    legacy = dict(operation, notes=[tick(), dict(tick(2640, 120), channel=16, velocity=72), tick(3000, 120)])
    cmd, proof, _ = plan(legacy, options=write)
    tick_body, _ = propose(f"{proof} - {cmd}")
    assert render("trial " + tick_body).state == "applied" and g.physical() == DESTINATION
    ambiguous()
    assert json.loads(query("choose " + tick_body))["state"] == "applied" and g.physical() == DESTINATION
    ambiguous()
    cmd, proof, data = plan(operation, options=write)
    assert data["scope"]["fixed_candidate"] and data["scope"]["max_rounds"] == 1
    assert "替换全部音符 2 → 3" in data["confirmation_text"] and "保留 CC" in data["confirmation_text"]
    bare = f"{proof} - {cmd}"
    pinned, candidate = propose(bare)
    assert candidate["state"] == "candidate" and candidate["writes_performed"] == 0
    assert data["changes"] == candidate["changes"] and g.physical() == ORIGINAL
    rejected("choose " + bare, "PLAN_CHANGED")
    assert render("trial " + bare).error == "PLAN_CHANGED"
    changed = pinned.replace("3c4690", "3c4790").replace("3c4684", "3c4784")
    assert changed != pinned
    rejected("choose " + changed, "PLAN_CHANGED")
    assert render("trial " + changed).error == "PLAN_CHANGED" and not g.sets
    assert render("trial " + pinned).state == "applied"
    assert g.physical() == DESTINATION and g.sets == g.blocks == 1
    ambiguous()
    result = json.loads(query("choose " + pinned))
    assert result["state"] == "applied" and result["writes_performed"] == 1
    assert g.physical() == DESTINATION and g.sets == g.blocks == 1
    row = server._brief(result, "marine_changes_apply", {})["verified"][0]
    assert row["timing_example"] == data["changes"][0]["timing_example"]
    assert row["timing_example"] == dict(note_index=1, start_ms=1375, duration_ms=250,
                                         actual_start_ms=1375, actual_duration_ms=250, start_ppq=2640, end_ppq=3000)
    print("Ambiguous source, mixed-unit replacement, compare-only, exact CC/bend/metadata and copy/choice equality OK")
    for attr, value, code in (("takeGuid", "replaced", "PLAN_CHANGED"), ("version", "new", "ITEM_CHANGED"),
                              ("remap", True, "PLAN_CHANGED"), ("fault", "pool", "SHARED_MIDI_SOURCE"),
                              ("fault", "takes", "PROTECTED_ITEM"), ("fault", "file", "UNSUPPORTED_MIDI_SOURCE")):
        ambiguous()
        setattr(g, attr, value)
        rejected("choose " + pinned, code)
    for changed in (ORIGINAL.replace("933c54", "933c33"), ORIGINAL.replace("b10b40", "b10b41"),
                    ORIGINAL.replace("0103000000933c54", "0003000000933c54")):
        assert changed != ORIGINAL
        g.seed(960, changed)
        rejected("choose " + pinned, "PLAN_CHANGED")
        assert g.physical() == changed and not g.blocks
    ambiguous()
    g.copy_muted = True
    assert render("trial " + pinned).error == "PLAN_CHANGED" and g.physical() == ORIGINAL
    g.copy_muted = False
    cmd, proof, _ = plan(operation, rename, options=write)
    pinned, _ = propose(f"{proof} - {cmd}")
    for fault, state in (("rename", "rolled_back"), ("takeover", "partial"), ("armed", "partial")):
        ambiguous()
        g.fault = fault
        result = json.loads(query("choose " + pinned))
        assert result["state"] == state and g.blocks == 1, result
        if state == "rolled_back":
            assert result["restored_steps"] == [2, 1] and g.sets == 2 and g.physical() == ORIGINAL
        else:
            assert result["remaining_steps"] == [1] and g.sets == 1, result
            assert g.physical() == (g.handed if fault == "takeover" else DESTINATION)
    print("Handover, dormant pool, changed selection/raw bytes, map drift, rollback and automation protection OK")


def touching_notes():
    # 123.4375 ms at 120 BPM equals 237/960 QN, or 118.5 source pulses at 480.
    return ((ms(0, 123.4375), tick(237, 240)), (tick(0, 237), ms(123.4375, 125)),
            (ms(0, 123.4375), ms(123.4375, 125)))


def grids():
    worker = setup_copy()
    for notes in touching_notes():
        page = seed(480, start=10)
        cmd, proof, _ = plan(replace(page, *notes), options=write)
        body, _ = propose(f"{proof} - {cmd}")
        assert worker(project[2:] + " 0 trial " + body, lua.table(controls=lua.table())).state == "applied"
        rendered = g.physical()
        assert g.it.notes[1][4] == g.it.notes[2][3] == 119
        seed(480, start=10)
        assert json.loads(query("choose " + body))["state"] == "applied" and g.physical() == rendered
        page = seed(480, start=10)
        commit, _ = prepare(wire(replace(page, *notes)))
        assert json.loads(query(commit))["state"] == "applied" and g.physical() == rendered
    for ppq in (480, 960, 3840):
        for delta, expect in ((-1e-6, 0), (0, 1), (1e-6, 1)):
            page = seed(ppq, start=10)
            start = (ppq + .5) / (2 * ppq) * 1000 + delta
            commit, change = prepare(wire(replace(page, ms(start, 250))))
            example = change["timing_example"]
            assert (example["start_ppq"], example["end_ppq"]) == (ppq + expect, ppq * 3//2 + expect)
            assert json.loads(query(commit))["state"] == "applied"
        page = seed(ppq, start=10)
        g.ramp = True
        commit, change = prepare(wire(replace(page, ms(500, 2000))))
        fn = lambda s: round((s + 1.5*(s/4.5)**2)*ppq)
        ex = change["timing_example"]
        assert (ex["start_ppq"], ex["end_ppq"]) == (fn(.5), fn(2.5)), ex
        assert abs(ex["actual_start_ms"] - 500) < 1.1
        assert json.loads(query(commit))["state"] == "applied"
    for fault in ("map", "nan"):
        page = seed()
        g.fault = fault
        rejected("batch " + wire(replace(page, ms())), "MIDI_UNAVAILABLE")
    page = seed()
    commit, _ = prepare(wire(replace(page, ms())))
    g.remap = True
    rejected(commit, "PLAN_CHANGED")
    page = seed()
    commit, _ = prepare(wire(replace(page, ms())))
    g.fault = "after"
    result = json.loads(query(commit))
    assert result["state"] == "partial" and result["remaining_steps"] == [1] and g.sets == 1
    print("PPQ 480/960/3840, ties later and both sides, step and ramp tempo, stale/inconsistent maps OK")


def setup_new_sources():
    # Extend the same tempo map to a freshly allocated take at an arbitrary
    # project position. Its native resolution is known only after creation.
    lua.execute(r"""
    local r=reaper
    local getNote,setAll=r.MIDI_GetNote,r.MIDI_SetAllEvts
    function empty(ppq)
      takeGuid="new"
      it,res,sets,blocks,creates=nil,ppq,0,0,0
      fault,remap,ramp,automation,version=nil,nil,nil,nil,nil
    end
    function r.CountMediaItems() return it and 1 or 0 end
    r.CountTrackMediaItems=r.CountMediaItems
    function r.TimeMap2_QNToTime(_,q)
      if remap then return q<4 and .5+(q-1)/1.5 or 2.5+(q-4)/1.2 end
      return q<4 and q/2 or q-2
    end
    function r.CreateNewMIDIItemInProj(_,a,b,qn)
      assert(not qn and not it)
      creates=creates+1
      local origin=r.TimeMap2_timeToQN(nil,a)
      local length=(r.TimeMap2_timeToQN(nil,b)-origin)*res
      local tail=math.floor(math.max(length,res/4)+.5)
      it={D_POSITION=a,D_LENGTH=b-a,D_PLAYRATE=1,D_VOL=1,P_NAME="",GUID=string.rep("C",32),
          origin=origin,tail=tail,notes={},cc={},raw=string.pack("i4Bs4",tail,0,"\xb0\x7b\x00")}
      return it
    end
    function r.GetMediaSourceLength(t) return t.tail/res,true end
    function r.MIDI_GetPPQPosFromProjQN(t,q) return (q-t.origin)*res end
    function r.MIDI_GetProjQNFromPPQPos(t,p) return t.origin+p/res end
    function r.GetMediaItemTake_Item(t) return t end
    function r.SetMediaItemInfo_Value(t,k,v) t[k]=v;return true end
    r.SetMediaItemTakeInfo_Value=r.SetMediaItemInfo_Value
    function r.GetSetMediaItemTakeInfo_String(t,k,v,set)
      if set then t[k]=v end
      return true,k=="GUID" and takeGuid or t[k]
    end
    function r.DeleteTrackMediaItem(_,t) assert(it==t);it=nil;return true end
    function r.MIDI_SetAllEvts(t,s)
      if not setAll(t,s) then return false end
      local pos,at=1,0
      t.cc={}
      while pos<=#s do
        local d,_,msg,nextPos=string.unpack("i4Bs4",s,pos)
        at,pos=at+d,nextPos
        local status,p,v=msg:byte(1,3)
        if status>=160 then t.cc[#t.cc+1]={at,status&240,status&15,p,v} end
      end
      return true
    end
    function r.MIDI_CountEvts(t) return true,#t.notes,#t.cc end
    function r.MIDI_GetCC(t,i) return true,false,false,table.unpack(t.cc[i+1]) end
    function r.MIDI_GetNote(t,i)
      if fault=="unreadable" then return false end
      return getNote(t,i)
    end
    """)


def ask(*ops, full=True):
    result = server.invoke(Memory(), "marine_changes_preview", dict(project_ref=project, operations=ops, full=full))
    assert "_note_previews" not in result and result["writes_performed"] == 0
    return result


def replacement_details():
    # A replacement uses the existing source grid. The request itself says
    # 45.35 ms, the destination is pulse 44 (45.833... ms) in this take.
    page = seed(480, start=10)
    before = g.physical()
    op = replace(page, ms(45.35, 201.73, 65, 55, 3))
    change, = ask(op)["changes"]
    view = change["note_preview"]
    note, = view["rows"]
    assert view["timing"] == "source_ppq" and not view["truncated"]
    assert (note["start_ppq"], note["end_ppq"]) == (44, 237)
    assert isclose(note["project_seconds"], .5 + 44/960) and isclose(note["project_end_seconds"], .5 + 237/960)
    assert g.physical() == before and not g.sets and not g.blocks


def insertion_details():
    g.empty(960)
    skip = dict(rename, name="Keys")
    clip = insert(ms(2400, 125, velocity=64, channel=16), tick(2640, 480), dict(tick(2640, 480), channel=1))
    brief = ask(skip, clip, full=False)
    full = ask(skip, clip)
    assert full["skipped"] == [1] and brief["confirmation_text"] == full["confirmation_text"]
    item = full["changes"][0].copy()
    detail = item.pop("note_preview")
    assert [item] == brief["changes"]
    assert detail["operation_index"] == 2 and detail["timing"] == "project" and not detail["truncated"]
    # A tempo change falls inside a tick note. Simultaneous notes keep input order.
    a, b, c = detail["rows"]
    assert a == dict(note_index=2, project_seconds=1.875, project_end_seconds=2.25, pitch=60, velocity=70, channel=4)
    assert b == dict(a, note_index=3, channel=1)
    assert c == dict(note_index=1, project_seconds=2.9, project_end_seconds=3.025, pitch=60, velocity=64, channel=16)
    bad = ask(clip, clip)
    assert bad["error"] == "ITEM_OVERLAP" and "note_preview" not in json.dumps(bad)

    long = insert(*(tick(i, 1) for i in range(129)), start_tick=0, length_ticks=240)
    short = insert(tick(0, 12), start_tick=240, length_ticks=240)
    big, small = [x["note_preview"] for x in ask(long, short)["changes"]]
    assert len(big["rows"]) == 127 and big["truncated"]
    assert len(small["rows"]) == 1 and not small["truncated"]
    # Force the byte ceiling without a huge project. Evidence and review must
    # match verify even when the optional projection cannot fit.
    bounded = lua.compile(assemble_action().replace("replyLimit=300,512*1024", "replyLimit=300,4096"))
    command = wire(long)
    g.request = project[2:] + " 0 prepare " + command
    bounded()
    assert len(g.reply.encode()) <= 4096
    stamp, body, title = g.reply.split("\n", 2)
    assert "_note_previews" not in json.loads(body)
    assert query("verify " + stamp + " " + command).split("\n", 2)[2] == title
    assert g.creates == g.blocks == g.sets == 0
    print("Whole-note detail, skipped step, tempo change, native timing, bounded replies and identical review OK")


def new_sources():
    setup_new_sources()
    insertion_details()
    for ppq in (480, 960, 3840):
        g.empty(ppq)
        op = insert(ms(1250.125, 250.125), tick(0, 120), start_ms=625.125, duration_ms=2345.875,
                    cc=[dict(tick=0, channel=2, controller=11, value=64)], transpose_semitones=1,
                    pitch_bend=[dict(tick=0, channel=2, value14=8193, shape="hold")])
        commit, change = prepare(wire(op))
        assert g.creates == 0 and change["start_seconds"] == .625125 and change["length_seconds"] == 2.345875
        assert "timing_example" not in change
        result = json.loads(query(commit))
        assert result["state"] == "applied" and g.blocks == g.sets == g.creates == 1, result
        row = server._brief(result, "marine_changes_apply", {})["verified"][0]
        assert row["bends_inserted"] == row["cc_changes"] == row["transpose_semitones"] == 1
        a, b, tail = round(2.50025*ppq), round(2.875125*ppq), round(3.72075*ppq)
        assert g.physical() == stream((0, 0, "b10b40"), (0, 0, "e10140"), (0, 0, "933c46"),
                                      (ppq//8, 0, "833c00"), (a, 0, "933c46"), (b, 0, "833c00"),
                                      (tail, 0, "b07b00"))
        ex = row["timing_example"]
        assert ex["note_index"] == 1 and (ex["start_ppq"], ex["end_ppq"]) == (a, b)
        assert isclose(ex["actual_start_ms"], a*500/ppq)
        assert isclose(ex["actual_duration_ms"], (1.25025+b/ppq-2- (.625125+a/(2*ppq)))*1000)
    for notes in touching_notes():
        g.empty(480)
        commit, _ = prepare(wire(insert(*notes)))
        assert json.loads(query(commit))["state"] == "applied"
        assert g.physical() == stream((0, 0, "933c46"), (119, 0, "833c00"), (119, 0, "933c46"),
                                      (239, 0, "833c00"), (2880, 0, "b07b00"))
    g.empty(960)
    overlap_hint(insert(ms(), ms(1600)))
    for clip in (insert(ms()), insert(tick()), insert(ms(), start_tick=960, length_ticks=5760),
                 insert(tick(), start_tick=960, length_ticks=5760)):
        g.empty(960)
        commit, _ = prepare(wire(clip))
        result = json.loads(query(commit))
        assert result["state"] == "applied" and g.physical() == stream(
            (2640, 0, "933c46"), (3000, 0, "833c00"), (5760, 0, "b07b00"))
    for fault, duration, expected in (("unreadable", 20, "MIDI_READBACK_FAILED"),
                                      (None, .01, "MIDI_RESOLUTION"), ("map", 20, "MIDI_UNAVAILABLE")):
        g.empty(960)
        commit, _ = prepare(wire(insert(ms(0, duration), start_ms=500, duration_ms=50)))
        g.fault = fault
        result = json.loads(query(commit))
        assert result["state"] == "rolled_back" and result["error"] == expected, result
        assert g.creates == 1 and g.it is None
    g.empty(960)
    commit, _ = prepare(wire(insert(ms())))
    g.remap = True
    result = json.loads(query(commit))
    assert result["error"] == "PLAN_CHANGED" and not g.creates and not g.blocks, result
    g.empty(960)
    commit, _ = prepare(wire(insert(ms())))
    g.fault = "before"
    result = json.loads(query(commit))
    assert result["state"] == "rejected" and not g.creates and not g.sets, result
    g.empty(960)
    commit, _ = prepare(wire(insert(ms(0, 50), start_ms=500, duration_ms=50)))
    assert json.loads(query(commit))["state"] == "applied"
    assert g.physical() == stream((0, 0, "933c46"), (96, 0, "833c00"), (240, 0, "b07b00"))
    print("New items on both clocks, fractional ms, native grids, CC and bend, short tails and failed readback OK")


if __name__ == "__main__":
    contract()
    audition()
    grids()
    replacement_details()
    new_sources()
