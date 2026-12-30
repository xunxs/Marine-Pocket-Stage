"""Explicit MIDI windows shared by timeline reads, previews and trial continuations."""
import math
import re
import struct

from marine_areas import area_track, same_area_track
from marine_schema import (DEFS, NOTE_GRANTS, NOTE_OFFSETS, NOTE_STARTS, NOTE_VARIANT_ROUNDS, PLAN, PROJECT,
                           REGION_TOKEN, VERSION)


def note_pair(w, *, placement=False):
    """Two source endpoints or two doubles. No tempo math on the client."""
    if placement:
        if "offset_tick" in w:
            return "q" + struct.pack(">dd", w["offset_tick"], w["duration"]).hex()
        if "offset_ms" in w:
            return "w" + struct.pack(">dd", w["offset_ms"], w["duration_ms"]).hex()
    if "start_ppq" in w:
        return "p" + struct.pack(">QQ", int(w["start_ppq"]), int(w["end_ppq"])).hex()
    if "start_ms" in w:
        return "m" + struct.pack(">dd", w["start_ms"], w["duration_ms" if placement else "end_ms"]).hex()
    return w.get("area_ref", w.get("region_ref", "-"))


def note_limits(w):
    mask = sum(1 << NOTE_GRANTS.index(name) for name in w.get("allow", ()))
    keep = "".join(n[18:] for n in w.get("keep_note_refs", ()))
    return ",".join((note_pair(w), f"{mask:03x}" if mask else "-", keep or "-"))


def _pin(bridge, project, w, path, selected=None):
    """Resolve a live selection once. The host rechecks the resulting token.

    Deliberately independent of listen duration and pre-roll restrictions.
    """
    for unit in ("ppq", "ms"):
        a, b = "start_" + unit, "end_" + unit
        if a in w and not w[a] < w[b]:
            return dict(error="INVALID_NOTE_WINDOW", path=[*path, b], reason=f"{b} must exceed {a}.")
    if "area_ref" in w:
        if not area_track(w["area_ref"], project):
            return dict(error="STALE_AREA", path=[*path, "area_ref"])
        return w
    if (token := w.get("region_ref")) is None:
        return w
    if token == "selected":
        if selected is None:
            data = bridge.query("timeline note_region selected", project)
            if "error" in data:
                code = data["error"]
                return dict(error="MARKER_STATE_UNAVAILABLE" if code == "BAD_QUERY" else code,
                            path=[*path, "region_ref"])
            selected = data.get("region_ref")
            if (data.get("project_ref") != project or not isinstance(selected, str)
                    or not re.fullmatch(REGION_TOKEN, selected) or "_u_" not in selected
                    or not selected.startswith("rg_" + project[2:] + "_")):
                return {"error": "INVALID_RESPONSE"}
        token = selected
    if not token.startswith("rg_" + project[2:] + "_"):
        return dict(error="STALE_REGION", path=[*path, "region_ref"])
    return dict(w, region_ref=token)


def context_filter(bridge, project, args):
    w = _pin(bridge, project, args["within"], ["within"])
    if "error" in w:
        return w
    sides = ",".join(str(int(w.get(k, 0))) for k in ("before_ms", "after_ms"))
    channel = str(int(args["channel"])) if "channel" in args else "-"
    # Old Actions reject the non-numeric prefix instead of returning an unfiltered page.
    return w, f" w_{note_pair(w)} {sides} {channel}"


def prepare_notes(bridge, project, args, selected=None):
    """Bind a time boundary before encoding. Do not infer it from a render or from fetched notes."""
    operations = list(args["operations"])
    q = args.get("scope", {})
    variants = q.get("note_variants")
    if variants:
        if (len(operations) != 1 or operations[0]["op"] != "item.edit_notes"
                or not q.get("render", {}).get("position") or q.get("max_rounds", NOTE_VARIANT_ROUNDS) < 2):
            return dict(error="BAD_SCOPE", path=["scope", "note_variants"],
                        reason="Use one bounded item.edit_notes with positioned scope.render and at least two rounds.")
        for j, e in enumerate(operations[0].get("edits", ())):
            for key in e:
                if key.endswith("_range"):
                    return dict(error="BAD_SCOPE", path=["operations", 0, "edits", j, key],
                                reason="note_variants takes fixed edits. For numeric ranges omit note_variants.")
        args = dict(args, scope={"max_rounds": NOTE_VARIANT_ROUNDS, **q})
    for i, op in enumerate(operations):
        if op["op"] != "item.edit_notes":
            continue
        path = ["operations", i, "within"]
        window = op.get("within", {})
        if not window.keys() & set(NOTE_STARTS) and any(
                NOTE_OFFSETS.keys() & row.keys() for row in op.get("edits", ())):
            return dict(error="INVALID_NOTE_WINDOW", path=path,
                        reason="An offset starts at within. Supply area_ref, region_ref or explicit window bounds.")
        if ("replace_within" in op or variants) and not window.keys() & set(NOTE_STARTS):
            return dict(error="INVALID_NOTE_WINDOW", path=path,
                        reason="Use start_ppq + end_ppq, absolute start_ms + end_ms, region_ref or area_ref.")
        if "within" not in op:
            continue
        for k, ref in enumerate(window.get("keep_note_refs", ())):
            if ref[1:17] != op["note_snapshot"][1:]:
                return dict(error="STALE_NOTE", operation_index=i+1, path=[*path, "keep_note_refs", k])
        resolved = _pin(bridge, project, window, path, selected)
        if "error" in resolved:
            return dict(resolved, operation_index=i+1)
        if window.get("region_ref") == "selected":
            selected = resolved["region_ref"]
        operations[i] = dict(op, within=resolved)
    return dict(args, operations=operations)


def _fits(value, spec):
    return isinstance(value, str) and re.fullmatch(spec["pattern"], value) is not None


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _count(value, lo, hi):
    return type(value) is int and lo <= value <= hi


_PAGE_KEYS = {"plan_id", "project_ref", "idempotency_key", "state", "item_ref", "item_version", "note_snapshot",
              "round", "from_round", "writes_performed", "notes", "offset", "limit", "next_offset", "total"}
_ONSET = {"start_ppq", "project_ms", "pitch", "velocity", "channel", "muted", "selected", "editable"}
_COMPLETE = _ONSET | {"end_ppq", "project_end_ms", "note_ref", "within", "kept", "fully_in_item"}


def candidate_page(bridge, key, spec):
    """Read one immutable round. This never accepts, acknowledges or applies it."""
    n, offset, limit = (int(spec.get(k, d)) for k, d in (("round", 0), ("offset", 0), ("limit", 128)))
    data = bridge.query(f"candidate {key} {n} {offset} {limit}")
    invalid = {"error": "INVALID_RESPONSE"}
    if "error" in data:
        # A refusal is not a page. Never expose a cached candidate or an
        # unrelated selection if a mismatched bridge mixes the two shapes.
        if (data.keys() - {"error", "state", "writes_performed"} or not isinstance(data["error"], str)
                or not _count(data.get("writes_performed", 0), 0, 0)
                or data.get("state", "rejected") not in ("rejected", "not_found")):
            return invalid
        return data
    items, total, stamp = data.get("notes"), data.get("total"), data.get("note_snapshot")
    parent = data.get("from_round")
    if (data.keys() - _PAGE_KEYS or data.get("state") != "candidate" or data.get("idempotency_key") != key
            or not _fits(data.get("plan_id"), PLAN) or not _fits(data.get("project_ref"), PROJECT)
            or not _fits(data.get("item_ref"), DEFS["item"]) or not _fits(data.get("item_version"), VERSION)
            or not data["item_ref"].startswith("t_" + data["project_ref"][2:14] + "_")
            or not isinstance(stamp, str) or not re.fullmatch("v[0-9a-f]{16}", stamp)
            or any(not _count(data.get(k), v, v) for k, v in
                   (("round", n), ("offset", offset), ("limit", limit), ("writes_performed", 0)))
            or (not _count(parent, 0, n-1) if n else "from_round" in data)
            or not _count(total, 0, 999999999) or not isinstance(items, list)
            or len(items) != min(limit, max(0, total - offset))
            or ("next_offset" in data if offset + limit >= total
                else not _count(data.get("next_offset"), offset + limit, offset + limit))):
        return invalid
    seen = set()
    for note in items:
        if (not isinstance(note, dict) or not _count(note.get("channel"), 1, 16)
                or not _count(note.get("pitch"), 0, 127) or not _count(note.get("velocity"), 1, 127)
                or not _finite(note.get("project_ms")) or type(note.get("start_ppq")) is not int
                or any(type(note.get(k)) is not bool for k in ("selected", "muted", "editable"))):
            return invalid
        if note.get("ambiguous") is True:
            if note["editable"] or note.keys() != _ONSET | {"ambiguous"}:
                return invalid
            continue
        start, end = note["start_ppq"], note.get("end_ppq")
        if (note.keys() != _COMPLETE or not 0 <= start <= 0xffffffff or type(end) is not int or end <= start
                or not _finite(note.get("project_end_ms")) or note["project_end_ms"] <= note["project_ms"]
                or note.get("within") not in ("before", "after", "crossing", "inside")
                or type(note.get("kept")) is not bool or type(note.get("fully_in_item")) is not bool
                or note["editable"] and (not note["fully_in_item"] or note["kept"] or note["within"] != "inside")):
            return invalid
        expected = f"n{stamp[1:]}_{start:08x}{note['channel']-1:02x}{note['pitch']:02x}"
        if expected in seen or expected != note.get("note_ref"):
            return invalid
        seen.add(expected)
    return data


def valid_context_page(page, window, target, selected, arranged, validate_notes):
    """Reject a host that ignored the filter or detached the returned notes from it."""
    w, info, notes = page.get("note_window"), page.get("item"), page.get("notes")
    if (not isinstance(w, dict) or not isinstance(info, dict) or info.get("item_ref") != target
            or not isinstance(notes, list) or not all(isinstance(note, dict) for note in notes)
            or not _fits(info.get("item_version"), VERSION) or not validate_notes(info, notes, selected, arranged)
            or not _count(page.get("total"), len(notes), 999999999)
            or any(not _finite(w.get(k)) for k in ("start_ms", "end_ms", "start_ppq", "end_ppq"))
            or not w["start_ms"] < w["end_ms"] or not w["start_ppq"] < w["end_ppq"]
            or any(w.get(k) != v for k, v in window.items())
            or any(w.get(k) != window.get(k, 0) for k in ("before_ms", "after_ms"))
            or any(w.get(k) != window.get(k) for k in ("region_ref", "area_ref"))
            or "area_ref" in window and not same_area_track(window["area_ref"], target)):
        return False
    lo, hi = w["start_ppq"], w["end_ppq"]
    for row in notes:
        a, b = row["start_ppq"], row["end_ppq"]
        relation = ("before" if b <= lo else "after" if a >= hi else
                    "inside" if lo <= a and b <= hi else "crossing")
        if (type(row.get("fully_in_item")) is not bool or row.get("within") != relation
                or relation == "before" and not w["before_ms"]
                or relation == "after" and not w["after_ms"]):
            return False
    return True
