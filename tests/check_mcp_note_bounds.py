"""Guarded note edits on the repository's memory host and shared renderer. No DAW."""
import json
import struct

from check_mcp_relative_notes import Memory, g, lua, operation, prepare, project, query, rejected, server, timeline, wire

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


if __name__ == "__main__":
    check_middle()
    check_replacement()
    check_time()
    check_region()
