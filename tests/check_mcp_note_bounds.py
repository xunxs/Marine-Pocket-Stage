"""Guarded note edits on the repository's memory host and shared renderer. No DAW."""
import json
import struct

from check_mcp_note_audition import propose, setup_copy
from check_mcp_relative_notes import (Memory, g, lua, operation, prepare, project, query,
                                      rejected, rename, server, timeline, wire)

# At 3840 PPQ these three same-pitch notes all display with duration zero.
# Left and right sustains cross opposite edges. A simultaneous chord shares
# the middle onset with selected/muted notes, CC, Bezier metadata and text.
PPQ = 3840
SOURCE = [
    (100, 1, "933c50"), (101, 1, "833c21"), (101, 0, "91404e"),
    (103, 16, "b10b40"), (103, 0, "ff0f4343425a200000000000"),
    (103, 0, "ff0149"), (103, 0, "e13e40"), (103, 3, "933c55"), (103, 0, "924362"),
    (104, 3, "833c2a"), (104, 0, "814007"), (104, 2, "924465"),
    (105, 0, "824319"), (107, 2, "824422"), (108, 0, "933c56"), (109, 0, "833c3b"),
    (PPQ*6, 0, "b07b00"),
]


def packet(events):
    raw, last = bytearray(), 0
    for pos, flags, message in events:
        msg = bytes.fromhex(message)
        raw.extend(struct.pack("<iBI", pos-last, flags, len(msg)) + msg)
        last = pos
    return raw.hex()


def seed(events=SOURCE, ppq=PPQ):
    g.seed(ppq, packet(events))
    return server.invoke(Memory(), "marine_timeline_get", timeline)


def ref(page, pos=103, ch=4):
    row, = [n for n in page["notes"] if n["start_ppq"] == pos and n["channel"] == ch]
    return row["note_ref"]


def pair(a, b, ms=False):
    return ("m" if ms else "p") + struct.pack(">dd" if ms else ">QQ", a, b).hex()


def window(bounds=pair(102, 106), allow="-", keep=()):
    return f",within,{bounds},{allow}," + ("".join(n[-12:] for n in keep) or "-")


def change(page, target=None, **fields):
    return wire(operation(page, dict(note_ref=target or ref(page), **fields)))


def header(page):
    item = page["item"]
    return f"e,{item['item_ref']},{item['item_version']},notes,{item['note_snapshot']},"


def precise(page, at, pitch=60, target=None):
    # Time omission in the old payload is deliberate. The extra record
    # supplies both endpoints, with a 1-based expanded row index.
    row = target[-12:] + "ff"*11 + "00" if target else "0"*12 + "ff"*8 + f"{pitch:02x}4f0410"
    return header(page) + row + ",at,0001" + at


def applied(command, events):
    commit, preview = prepare(command)
    receipt = json.loads(query(commit))
    assert receipt["state"] == "applied" and g.sets == g.blocks == 1, receipt
    assert receipt["writes_performed"] == 1 and g.physical() == packet(events), (receipt, g.physical())
    for key in ("notes_inserted", "notes_removed", "notes_updated", "note_window", "timing_example"):
        assert receipt["verified"][0].get(key) == preview.get(key)
    return preview


def check_middle():
    page = seed()
    first, middle, last = ref(page, 100), ref(page), ref(page, 108)
    assert all(n["duration"] == 0 for n in page["notes"] if n["pitch"] == 60)
    keep = (first, last)
    guarded = window(allow="008", keep=keep)
    updated = SOURCE.copy()
    updated[7] = (103, 3, "933c4e")
    result = applied(change(page, velocity=78)+guarded, updated)
    assert result["note_window"] == dict(start_ppq=102, end_ppq=106, keep_count=2, allow=["velocity"])
    for command, failure in [
        (change(page, ref(page, 101, 2), velocity=8)+guarded, "NOTE_OUTSIDE_WINDOW"),
        (change(page, ref(page, 104, 3), remove=True)+window(), "NOTE_OUTSIDE_WINDOW"),
        (change(page, tick=45)+window(), "NOTE_OUTSIDE_WINDOW"),
        (change(page, first, velocity=72)+guarded, "NOTE_PROTECTED"),
        (change(page, last, remove=True)+guarded, "NOTE_PROTECTED"),
        (change(page, remove=True)+guarded, "NOTE_FIELD_DENIED"),
        (change(page, pitch=70)+guarded, "NOTE_FIELD_DENIED"),
        (change(page, selected=False)+guarded, "NOTE_FIELD_DENIED"),
        (change(page, muted=False)+guarded, "NOTE_FIELD_DENIED"),
        (change(page, channel=3)+guarded, "NOTE_FIELD_DENIED"),
        (precise(page, pair(104, 105))+guarded, "NOTE_FIELD_DENIED"),
        (precise(page, pair(105, 107))+window(), "NOTE_OUTSIDE_WINDOW"),
        (precise(page, pair(103, 104))+window(), "NOTE_OVERLAP"),
        (precise(page, pair(104, 105), target=middle)+guarded, "NOTE_FIELD_DENIED"),
        (precise(page, pair(103, 105), target=middle)+guarded, "NOTE_FIELD_DENIED"),
    ]:
        seed()
        rejected("batch "+command, failure)
        assert g.blocks == 0
    seed()
    applied(change(page, remove=True)+window(allow="100"), [e for i, e in enumerate(SOURCE) if i not in (7, 9)])
    seed()
    after = SOURCE[:12]+[(104, 0, "933c4f"), (105, 0, "833c00")]+SOURCE[12:]
    result = applied(precise(page, pair(104, 105))+window(allow="080"), after)
    assert result["timing_example"] == dict(edit_index=1, start_ppq=104, end_ppq=105)
    seed()
    result = applied(precise(page, pair(104*500/PPQ, 500/PPQ, True))+window(allow="080"), after)
    assert result["timing_example"]["end_ppq"] == 105
    print("Short notes, crossing sustains, exact PPQ/ms edits, field permissions and retained bytes OK")


def check_gap():
    # All three audible, same-voice notes collapse to one display tick.
    # The original two use distinct note-off encodings and flag bytes.
    ppq = 46080
    sides = [(4801, 1, "933c50"), (4802, 0, "933c00"),
             (4803, 0x51, "b00b61"), (4803, 0, "ff0f4343425a200000000000"),
             (4805, 0, "933c57"), (4806, 1, "833c27"), (ppq*6, 0, "b07b00")]
    page = seed(sides, ppq)
    keep = [ref(page, 4801), ref(page, 4805)]
    fill = precise(page, pair(4803, 4804))+window(pair(4802, 4805), "080", keep)
    full = sides[:4]+[(4803, 0, "933c4f"), (4804, 0, "833c00")]+sides[4:]
    assert applied(fill, full)["notes_inserted"] == 1
    # Read back the actual result. A second edit must use new identities.
    page = server.invoke(Memory(), "marine_timeline_get", timeline)
    assert len(page["notes"]) == 3 and len({n["note_ref"] for n in page["notes"]}) == 3
    assert {(n["tick"], n["duration"], n["pitch"], n["channel"]) for n in page["notes"]} == {(100, 0, 60, 4)}
    assert ref(page, 4801) != keep[0]
    page = seed(full, ppq)
    rejected("batch "+fill, "STALE_NOTE")
    # Permission applies even when only the release flag would change.
    select = change(page, ref(page, 4801), selected=True)
    rejected("batch "+select+window("-", "008"), "NOTE_FIELD_DENIED")
    keep = [ref(page, 4801), ref(page, 4805)]
    rejected("batch "+select+window("-", keep=keep), "NOTE_PROTECTED")
    updated = full.copy()
    updated[4] = (4803, 0, "933c4c")
    applied(change(page, ref(page, 4803), velocity=76)+window("-", "008", keep), updated)
    print("Gap fill and fresh readback of three audible same-tick unisons, with independent release flags OK")


def check_replacement():
    page = seed()
    chord = ref(page, 103, 3)
    guarded = window(allow="180", keep=(chord,))
    replace = precise(page, pair(104, 105))+guarded+",replace"
    new = SOURCE[:7]+[SOURCE[8]]+SOURCE[10:12]+[(104, 0, "933c4f"), (105, 0, "833c00")]+SOURCE[12:]
    result = applied(replace, new)
    assert result["replace_within"] and result["notes_removed"] == result["notes_inserted"] == 1
    seed()
    clear = header(page)+"-"+window(allow="100")+",replace"
    new = [e for i, e in enumerate(SOURCE) if i not in (7, 8, 9, 12)]
    result = applied(clear, new)
    assert result["notes_removed"] == 2 and result["notes_inserted"] == result["notes_updated"] == 0
    page = seed()
    no_op = header(page)+"-"+window(pair(500, 550))+",replace"
    assert json.loads(query("batch "+no_op))["state"] == "already_satisfied" and g.sets == 0
    for command, code in [
        (replace.replace(",180,", ",080,"), "NOTE_FIELD_DENIED"),
        (replace.replace(",180,", ",100,"), "NOTE_FIELD_DENIED"),
        (clear.replace(",100,", ",080,"), "NOTE_FIELD_DENIED"),
        (replace.replace(guarded, ""), "INVALID_NOTE_WINDOW"),
        (replace.replace(guarded, window("-", "180")), "INVALID_NOTE_WINDOW"),
        (change(page, velocity=71)+guarded+",replace", "INVALID_NOTE"),
        (replace+",vary,0001v"+struct.pack(">dd", 70, 100).hex(), "INVALID_RANGE"),
        (replace.replace(guarded, window(allow="180", keep=(chord, chord))), "DUPLICATE_NOTE"),
    ]:
        rejected("batch "+command, code)
    collision = SOURCE[:8]+[(103, 0, "933c52")]+SOURCE[8:10]+[(104, 0, "833c01")]+SOURCE[10:]
    page = seed(collision)
    rejected("batch "+header(page)+"-"+window()+",replace", "AMBIGUOUS_NOTE")
    # A replacement cannot clear only the visible read page or bypass the
    # expanded 8192-note batch limit with a short request.
    for n in (8192, 8193):
        many = [e for i in range(n) for e in ((2*i, 0, "903c4c"), (2*i+1, 0, "803c2a"))]
        page = seed(many+[SOURCE[-1]])
        command = header(page)+"-"+window(pair(0, 2*n))+",replace"
        if n == 8192:
            result = applied(command, [SOURCE[-1]])
            assert result["notes_removed"] == n
        else:
            rejected("batch "+command, "MIDI_BATCH_TOO_LARGE")
    print("Native replacement, explicit clear, ambiguity and whole-batch note ceiling OK")


def check_trimmed_item():
    # The requested window covers twice the visible item and the embedded
    # source extends well past both. One long note crosses the item edge,
    # one starts exactly on it and another is entirely beyond it.
    protected = [(80, 0, "903450"), (133, 16, "b10b40"), (133, 0, "ff0f4343425a200000000000"),
                 (134, 0, "e13e40"), (135, 0, "ff0149"), (240, 0, "903650"),
                 (260, 0, "803425"), (260, 0, "803625"), (288, 0, "903750"),
                 (312, 0, "803725"), (5760, 0, "b07b00")]
    visible = [(48, 0, "903350"), (72, 0, "803325"), (90, 0, "903550"), (120, 0, "903c50"),
               (120, 0, "803525"), (160, 0, "913c50"), (220, 0, "813c25"), (240, 0, "803c25")]
    source = sorted(protected+visible, key=lambda e: e[0])

    def trimmed(limit=240):
        g.seed(960, packet(source))
        g.it.D_LENGTH = limit/1920
        return server.invoke(Memory(), "marine_timeline_get", timeline)

    broad = window(pair(500, 750, True))
    for wide in (window(pair(0, 480)), broad):
        page = trimmed()
        assert page["item"]["length_ms"] == 125 and len(page["notes"]) == 7
        for pos in (80, 240, 288):
            target = ref(page, pos, 1)
            for edit in (change(page, target, remove=True), change(page, target, velocity=77),
                         precise(page, pair(12, 24), target=target)):
                refusal = json.loads(query("batch "+edit+wide))
                assert refusal["error"] == "NOTE_OUTSIDE_WINDOW" and refusal["outside_item"]
                assert refusal["note_ref"] == target and refusal["edit_index"] == 1
                assert g.physical() == packet(source) and g.sets == g.blocks == 0
        rejected("batch "+change(page, ref(page, 80, 1), duration=30)+wide, "NOTE_OUTSIDE_WINDOW")
        rejected("batch "+change(page, ref(page, 288, 1), remove=True)+window("-", "100"), "NOTE_OUTSIDE_WINDOW")
        result = applied(header(page)+"-"+wide+",replace", protected)
        assert result["notes_removed"] == 4 and result["note_count"] == 3

    # Preserve an old rounded release when updating velocity. The allowance
    # never extends an explicit user window or authorizes new timing.
    for limit in (239.5, 239.75, 240):
        page = trimmed(limit)
        target = ref(page, 120, 1)
        velocity = change(page, target, velocity=77)
        rejected("batch "+velocity+window(pair(0, 239)), "NOTE_OUTSIDE_WINDOW")
        if limit < 240:
            rejected("batch "+precise(page, pair(120, 240), target=target)+broad, "INVALID_NOTE")
        after = source.copy()
        after[after.index((120, 0, "903c50"))] = (120, 0, "903c4d")
        applied(velocity+broad, after)
    page = trimmed(239.499)
    velocity = change(page, ref(page, 120, 1), velocity=77)
    rejected("batch "+velocity, "INVALID_NOTE")
    rejected("batch "+velocity+broad, "NOTE_OUTSIDE_WINDOW")
    print("Wide windows intersect the visible item, protecting crossing and hidden notes and rounded releases OK")


def check_time():
    page = seed()
    middle = ref(page)
    start, end = (500+p*500/PPQ for p in (103, 104))
    update = change(page, velocity=74)
    want = SOURCE.copy()
    want[7] = (103, 3, "933c4a")
    original = window(pair(start, end, True))
    applied(update+original, want)
    seed()
    for a, b in ((start+.0001, end), (start, end-.0001)):
        rejected("batch "+update+window(pair(a, b, True)), "NOTE_OUTSIDE_WINDOW")
    # Even if the destination rounds back inside, the requested time itself
    # cannot exceed the authorized interval by a fraction of one pulse.
    outside = pair(104*500/PPQ, 1.25*500/PPQ, True)
    rejected("batch "+precise(page, outside)+window(pair(104, 105)), "NOTE_OUTSIDE_WINDOW")
    # Width and onset are orthogonal even when the caller supplies both
    # endpoints. The old nonzero release velocity and flags must survive.
    only_width = precise(page, pair(103, 105), target=middle)+window(allow="002")
    only_onset = precise(page, pair(104, 105), target=middle)+window(allow="001")
    moved_off = (105, 3, "833c2a")
    applied(only_width, SOURCE[:9]+SOURCE[10:12]+[moved_off]+SOURCE[12:])
    seed()
    applied(only_onset, SOURCE[:7]+[SOURCE[8]]+SOURCE[10:12]+[(104, 3, "933c55"), moved_off]+SOURCE[12:])
    seed()
    # Old-style tick and shift plans obey the very same native boundaries.
    rejected("batch "+change(page, duration=1)+window(), "NOTE_OUTSIDE_WINDOW")
    rejected("batch "+change(page, shift_ms=1)+window(), "NOTE_OUTSIDE_WINDOW")
    # Change only the permission, leaving exactly the same destination bytes.
    commit, _ = prepare(update+original)
    rejected(commit.replace(original, window(pair(100, 200))), "PLAN_CHANGED")
    g.remap = True
    rejected(commit, "NOTE_OUTSIDE_WINDOW")
    print("Absolute millisecond windows, paired times, independent duration and onset, stale mapping OK")


def check_region():
    page = seed()
    lua.execute("""
    local r=reaper
    cue={B_ISREGION=1,I_NUMBER=9,D_STARTPOS=.5+102/7680,D_ENDPOS=.5+106/7680,
         B_HIDDEN=0,B_VISIBLE=1,B_UISEL=1,P_NAME="Notes",GUID=string.rep("A",32)}
    function r.CountProjectMarkers() return 1 end
    function r.GetRegionOrMarker(_,i) return i==0 and cue end
    function r.GetRegionOrMarkerInfo_Value(_,x,k) return x[k] end
    function r.GetSetRegionOrMarkerInfo_String(_,x,k,s,w) assert(not w);return true,x[k] end
    """)
    markers = dict(project_ref=project, view="markers", selected_only=True)
    marker, = server.invoke(Memory(), "marine_timeline_get", markers)["markers"]
    region = marker["region_ref"]
    update = change(page, velocity=74)
    command = update+window(region)
    commit, _ = prepare(command)
    rejected("batch "+update+window("selected"), "INVALID_NOTE_WINDOW")
    rejected("batch "+change(page, ref(page, 101, 2), remove=True)+window(region), "NOTE_OUTSIDE_WINDOW")
    g.cue.B_UISEL = 0
    rejected(commit, "REGION_SELECTION_CHANGED")
    g.cue.B_UISEL, g.cue.P_NAME = 1, "Other"
    rejected(commit, "REGION_CHANGED")
    g.cue.P_NAME = "Notes"
    want = SOURCE.copy()
    want[7] = (103, 3, "933c4a")
    assert applied(command, want)["note_window"]["region_ref"] == region
    print("Frozen region identity and selected-region membership OK")


def check_resolutions():
    # The synthetic map changes from 120 to 60 BPM at project time 2s.
    # A 200ms interval starting 1490ms into this item straddles the change.
    for ppq in (96, 480, 960, 3840, 46080):
        tail = (6*ppq, 0, "b07b00")
        page = seed([tail], ppq)
        command = precise(page, pair(1490, 200, True))+window(pair(1900, 2250, True))
        a, b = int(2.98*ppq+.5), int(3.19*ppq+.5)
        result = applied(command, [(a, 0, "933c4f"), (b, 0, "833c00"), tail])
        sample = result["timing_example"]
        assert sample["start_ppq"] == a and sample["end_ppq"] == b
        assert abs(sample["actual_start_ms"]-500*a/ppq) < 1e-9
        assert abs(sample["actual_duration_ms"]-(1500+1000*(b/ppq-3)-500*a/ppq)) < 1e-9
        seed([tail], ppq)
        commit, _ = prepare(command)
        g.fault = "before"
        result = json.loads(query(commit))
        assert result["state"] == "rejected" and result["error"] == "PLAN_CHANGED", result
        assert g.sets == 0 and g.physical() == packet([tail])
    # A half-pulse tie resolves later. A narrower window cannot authorize
    # the resulting endpoint merely by containing the continuous request.
    page = seed([SOURCE[-1]])
    half = precise(page, pair(100.5*500/PPQ, 1*500/PPQ, True))
    hi = pair(500+100*500/PPQ, 500+101.75*500/PPQ, True)
    rejected("batch "+half+window(hi), "NOTE_OUTSIDE_WINDOW")
    applied(half, [(101, 0, "933c4f"), (102, 0, "833c00"), SOURCE[-1]])
    print("Native resolution 96–46080, split tempo, half-pulse ties and prewrite drift OK")


def check_failures():
    page = seed()
    update = change(page, velocity=74)
    guard = window(allow="008", keep=(ref(page, 100),))
    request = update+guard
    for bad in ("-", "", "p0000000000000001", pair(102, 102), pair(102, 99), pair(0, 2**32)):
        rejected("batch "+update+window(bad), "INVALID_NOTE_WINDOW")
    for mask in ("000", "200", "fff", "ff", "0-1"):
        rejected("batch "+update+window(allow=mask), "INVALID_NOTE_WINDOW")
    for command in [update+",at,0000"+pair(102, 103), update+",at,0002"+pair(102, 103),
                    update+",at,0001"+pair(102, 103)+"0001"+pair(104, 105),
                    update+",at,0001"+pair(105, 105), update+",at,0001"+pair(102, 0, True),
                    change(page, tick=45)+",at,0001"+pair(102, 103),
                    change(page, remove=True)+",at,0001"+pair(102, 103),
                    change(page, shift_ms=10)+",at,0001"+pair(102, 103)]:
        rejected("batch "+command, "INVALID_NOTE")
    failure = json.loads(query("batch "+change(page, pitch=90)+guard))
    assert failure["operation_index"] == failure["edit_index"] == 1
    assert failure["field"] == "pitch" and failure["note_ref"] == ref(page)
    stale = guard[:-12]+"00000064033d"
    failure = json.loads(query("batch "+update+stale))
    assert failure["error"] == "STALE_NOTE" and failure["keep_index"] == 1
    assert g.sets == g.blocks == 0
    for fault, code in (("takes", "PROTECTED_ITEM"), ("pool", "SHARED_MIDI_SOURCE"), ("file", "UNSUPPORTED_MIDI_SOURCE")):
        seed()
        g.fault = fault
        rejected("batch "+request, code)
    for field, value in (("B_LOOPSRC", 1), ("D_STARTOFFS", .5), ("D_PLAYRATE", 2)):
        seed()
        g.it[field] = value
        rejected("batch "+request, "UNSUPPORTED_MIDI_SOURCE")
    bad = seed(SOURCE[:-1])
    rejected("batch "+change(bad, velocity=74)+guard, "UNSUPPORTED_MIDI_SOURCE")
    # Changing only an unrelated controller or release invalidates the snapshot.
    for n, msg in ((3, "b10b41"), (15, "833c3c")):
        seed()
        commit, _ = prepare(request)
        altered = SOURCE.copy()
        altered[n] = (*altered[n][:2], msg)
        seed(altered)
        rejected(commit, "STALE_NOTE")
    print("Malformed wire, actionable errors, source protections, stale release and CC OK")


def check_ownership():
    page = seed()
    request = change(page, velocity=74)+window()
    mixed = request+" "+wire(rename)
    for fault, state in (("rename", "rolled_back"), ("takeover", "partial"), ("armed", "partial"),
                         ("record", "partial"), ("global", "partial")):
        seed()
        commit, _ = prepare(mixed)
        g.fault = fault
        result = json.loads(query(commit))
        assert result["state"] == state, result
        if state == "rolled_back":
            assert g.physical() == packet(SOURCE) and g.sets == 2
        else:
            assert 1 in result["remaining_steps"] and g.sets == 1
            if fault == "takeover":
                assert g.physical() == g.handed
    seed()
    command = change(page, velocity=85)+window()+" "+wire(rename)
    commit, _ = prepare(command)
    g.fault = "takeover"
    result = json.loads(query(commit))
    assert result["state"] == "rolled_back" and result["skipped"] == [1]
    assert g.sets == 0 and g.physical() == g.handed
    restore = lua.execute(r"""
      local r=reaper
      local close,source,begin=r.Undo_EndBlock2,r.GetMediaSourceLength,r.Undo_BeginBlock2
      function r.Undo_BeginBlock2(...)
        begin(...)
        if fault=="newpool" then fault="pool" end
      end
      function r.Undo_EndBlock2(...)
        close(...)
        if fault=="late" then
          it.raw=it.raw:gsub("\x93\x3c\x50","\x93\x3c\x17")
          handed=physical()
        end
      end
      function r.GetMediaSourceLength(...)
        if fault=="source" and sets>0 then return 7,true end
        return source(...)
      end
      return function() r.Undo_EndBlock2,r.GetMediaSourceLength,r.Undo_BeginBlock2=close,source,begin end
    """)
    for fault, code in (("late", "MIDI_READBACK_FAILED"), ("source", "SOURCE_BOUNDS_CHANGED"),
                        ("newpool", "SHARED_MIDI_SOURCE")):
        seed()
        commit, _ = prepare(request)
        g.fault = fault
        result = json.loads(query(commit))
        assert result["error"] == code, result
        if fault == "newpool":
            assert result["state"] == "rejected" and g.sets == 0 and g.physical() == packet(SOURCE)
        else:
            assert result["state"] == "partial" and result["remaining_steps"] == [1] and g.sets == 1
            if fault == "late":
                assert g.physical() == g.handed
    restore()
    print("Rollback, automation, new pool, satisfied target, source length and post-undo handover OK")


def check_audition():
    render = setup_copy()
    page = seed()
    middle = ref(page)
    base = "q,3,120,1,0,4000 r,master,-,0 "+header(page)+middle[-12:]+"ff"*11+"00"
    span = lambda tag, a, b: ",vary,0001"+tag+struct.pack(">dd", a, b).hex()
    # The reviewed minimum leaves the note in range. An unsafe upper
    # endpoint must fail before approval, even for the zero-shift example.
    rejected("batch "+base+window()+span("s", 0, 1), "NOTE_OUTSIDE_WINDOW")
    rejected("batch "+base+window(allow="008")+span("s", 0, 500/PPQ), "NOTE_FIELD_DENIED")
    rejected("batch "+base+window(allow="001")+span("v", 85, 89), "NOTE_FIELD_DENIED")
    command = base+window(allow="008")+span("v", 71, 89)
    data = query("prepare "+command)
    proof, body, title = data.split("\n", 2)
    assert "源 PPQ [102, 106)" in title and "仅限力度" in title
    assert json.loads(body)["scope"]["render"]["duration_ms"] == 4000
    assert json.loads(query(f"begin {proof} {command}"))["state"] == "authorized"
    pinned, trial = propose(f"{proof} {server.packed([78])} {command}")
    assert trial["state"] == "candidate" and g.sets == 0
    expected = SOURCE.copy()
    expected[7] = (103, 3, "933c4e")
    copy = lua.table(controls=lua.table())
    assert render(project[2:]+" 0 trial "+pinned, copy).state == "applied"
    assert g.physical() == packet(expected)
    copy.verifyTakes()
    lua.execute(r'it.raw=it.raw:gsub("\x93\x3c\x50","\x93\x3c\x17")')
    assert not lua.eval("function(f) return (pcall(f)) end")(copy.verifyTakes)
    seed()
    rejected("choose "+pinned.replace(window(allow="008"), window(allow="108")), "PLAN_CHANGED")
    captured = query("choose "+pinned+" @capture")
    data, receipt = captured.split("\n", 1)
    assert data.startswith("@readback ") and json.loads(receipt)["state"] == "applied"
    assert g.physical() == packet(expected)
    check = "recheck 1 0 64 - "+data.split(" ", 1)[1]
    assert json.loads(query(check))["checks"][0]["state"] == "match"
    seed()
    row = json.loads(query(check))["checks"][0]
    assert row["state"] == "different" and row["difference_count"] == 1
    change_row, = row["differences"]
    assert change_row["field"] == "note" and change_row["current"]["start_ppq"] == 103
    assert change_row["receipt"]["velocity"] == 78 and change_row["current"]["velocity"] == 85
    print("Wide render, permission/range binding, selected bytes, copy verification and receipt recheck OK")


if __name__ == "__main__":
    check_middle()
    check_gap()
    check_replacement()
    check_trimmed_item()
    check_time()
    check_region()
    check_resolutions()
    check_failures()
    check_ownership()
    check_audition()
