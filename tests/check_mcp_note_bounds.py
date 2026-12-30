"""Guarded note edits on the repository's memory host and shared renderer. No DAW."""
import json
import struct

from check_mcp_relative_notes import Memory, g, lua, operation, prepare, query, rejected, server, timeline, wire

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


def precise(page, at, pitch=60, target=None):
    # Time omission in the old payload is deliberate. The extra record
    # supplies both endpoints, with a 1-based expanded row index.
    header = change(page, velocity=80)[:-36]
    row = target[-12:] + "ff"*11 + "00" if target else "0"*12 + "ff"*8 + f"{pitch:02x}4f0410"
    return header + row + ",at,0001" + at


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


if __name__ == "__main__":
    check_middle()
