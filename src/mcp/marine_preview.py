"""Encode reviewed changes and associate note references with their host-verified slots."""
import re
import struct
import threading

from bridge import MAX_REQUEST, MIDI_REQUEST
from marine_areas import area_track, valid_area_window
from marine_phrase import note_limits, note_pair, prepare_notes
from marine_schema import (
    AUDIO_OPTIONS, AUDITION_DEFAULTS, BATCH, BATCH_HELP, CANDIDATE_MS, CONTROL_AUDITIONS, LENGTH,
    LISTEN_RECIPIENTS, LOCAL_RENDER_MS,
    MAX_CC, MAX_NOTES, MAX_RENDER_MS, MAX_RENDER_TRACKS, MAX_TRIAL_VARIABLES, MIDI_MS, NAME_BYTES,
    NOTE_AUDITIONS, NOTE_FIELDS, NOTE_OFFSETS, PLAN, REGION_HELP, REGION_TOKEN, REGION_WINDOW,
    POSITIONS, RENDER, SEND_MODES, SHAPES, SOURCE, SOURCE_BUILD, SOURCE_CODES, SOURCE_HELP, START,
    TAP_HELP, TRIAL_UNITS,
)


class InvalidText(ValueError):
    """Locate a rejected field only on failure, without echoing project text."""
    def diagnostic(self, args):
        value, reason, size = self.args

        def path(node):
            if node is value:
                return []
            if isinstance(node, (dict, list)):
                for key, child in (node.items() if isinstance(node, dict) else enumerate(node)):
                    suffix = path(child)
                    if suffix is not None:
                        return [key, *suffix]

        error = dict(error="INVALID_ARGUMENTS", path=path(args), reason=reason, max_utf8_bytes=NAME_BYTES,
                     next_step=f"Use valid text without NUL, at most {NAME_BYTES} UTF-8 bytes. Keep exact labels intact.")
        if size is not None:
            error["utf8_bytes"] = size
        return error


def name_arg(value):
    try:
        data = value.encode("utf8")
    except UnicodeEncodeError:
        raise InvalidText(value, "Invalid Unicode", None) from None
    if len(data) > NAME_BYTES or b"\x00" in data:
        raise InvalidText(value, "NUL in text" if b"\x00" in data else "UTF-8 byte limit", len(data))
    return data.hex() or "-"


def packed(values):
    return ",".join(struct.pack(">d", v).hex() for v in values)


# Per stdio binding. Keep names, fingerprints and output options, never events, audio or approval state.
# No lookup grants authority. The host still verifies the original plan and every value.
_index_lock = threading.Lock()


def _remember(bridge, table, key, value):
    if not hasattr(bridge, "__dict__"):
        return
    with _index_lock:
        entries = vars(bridge).setdefault(table, {})
        entries.pop(key, None)
        entries[key] = value
        if len(entries) > 320:  # 64 pending previews plus 256 requests
            del entries[next(iter(entries))]


def _note_read(bridge, data):
    def observe(page):
        item = page.get("item", {})
        if "_note_stamp" not in item:
            return page
        item = dict(item)
        stamp = item.pop("_note_stamp")
        if isinstance(stamp, str) and re.fullmatch("[a-f0-9]{32}", stamp):
            key = (item["item_ref"], item["note_snapshot"])
            _remember(bridge, "_note_stamps", key, (item["item_version"], stamp))
        return {**page, "item": item}

    if "results" in data:
        return {**data, "results": [observe(page) for page in data["results"]]}
    return observe(data)


def _note_refusal(bridge, data, args):
    """Compare facts from the failing action, never a later query of a moving target."""
    stamps = getattr(bridge, "_note_stamps", {})
    proof = data.get("_note_check")
    if proof:
        data = dict(data)
        del data["_note_check"]
        original = stamps.get((data.get("item_ref"), proof["snapshot"]))
        if not original or original[0] != proof["version"]:
            return data
        before, after = original[1], proof["stamp"]
    elif "operations" in args and data.get("error") == "STALE_NOTE" and (data.get("path") or [])[4:5] in (["note_ref"], ["note_refs"]):
        # A client mixed two generations. This comparison covers those two reads only.
        _, i, _, j, field, *index = data["path"]
        op = args["operations"][i]
        target = op["edits"][j][field]
        if index:
            target = target[index[0]]
        original = stamps.get((op["item_ref"], op["note_snapshot"][:1] + target[1:17]))
        other = stamps.get((op["item_ref"], op["note_snapshot"]))
        if not original or not other or other[0] != op["item_version"]:
            return data
        before, after = original[1], other[1]
    else:
        return data
    if before == after or data.get("state") != "rejected" or data.get("writes_performed") != 0:
        return data
    same = before[:16] == after[:16]
    return {**data, "details": {**(data.get("details") or {}), "selection_only_changed": same,
                               "content_changed": not same, "compared": "item_at_refusal" if proof else "two_reads"}}


def _note_targets(op):
    # Expand every target for snapshot and edit checks. A shared range is
    # emitted only on the first target, with its exact span in this row.
    for j, edit in enumerate(op.get("edits", ())):
        if "note_refs" in edit:
            span = len(edit["note_refs"]) if edit.get("shared_ranges") else 1
            for index, note in enumerate(edit["note_refs"]):
                yield j, ("note_refs", index), edit, note, span
                if span > 1:
                    span = 0
        else:
            yield j, ("note_ref",), edit, edit.get("note_ref"), 1


def note_error_path(data, args):
    """Host indices address expanded notes. Return the caller's actual source row."""
    if "path" in data or not data.get("error") or not ("edit_index" in data or "keep_index" in data):
        return data
    if "proposal" in args:
        op, path = args["proposal"], ["proposal"]
    else:
        i = data.get("operation_index")
        if type(i) is not int or not 1 <= i <= len(args.get("operations", ())):
            return data
        op, path = args["operations"][i-1], ["operations", i-1]
        if op["op"] != "item.edit_notes":
            return data
    keep = data.get("keep_index")
    if type(keep) is int and 1 <= keep <= len(op.get("within", {}).get("keep_note_refs", ())):
        return dict(data, path=[*path, "within", "keep_note_refs", keep-1])
    index = data.get("edit_index")
    if type(index) is not int or index < 1:
        return data
    if "replace_within" in op:
        # Implicit removals have no row in the caller's replacement.
        path.append("replace_within")
        if index <= len(op["replace_within"]):
            path.append(index-1)
        return dict(data, path=path)
    for n, (j, target, edit, ref, _) in enumerate(_note_targets(op), 1):
        if n == index:
            suffix = target if ref else ()
            field = data.get("field")
            if field in edit and field not in ("note_ref", "note_refs"):
                suffix = (field,)
            return dict(data, path=[*path, "edits", j, *suffix])
    return data


def _trial_ranges(operations):
    """Yield each host slot in wire order and the original unexpanded input paths."""
    for i, op in enumerate(operations, 1):
        path = ["operations", i-1]
        if op["op"] == "item.edit_notes":
            for j, (row, key, edit, target, span) in enumerate(_note_targets(op), 1):
                if not span:
                    continue
                if span > 1:
                    target, key = edit["note_refs"], ("note_refs",)
                for unit in TRIAL_UNITS:
                    field = unit + "_range"
                    if field in edit:
                        origin = [*path, "edits", row]
                        yield (i, j, target, unit, *edit[field]), [*origin, field], [*origin, *key]
        elif "delta_db_range" in op:
            yield (i, None, None, "delta_db", *op["delta_db_range"]), [*path, "delta_db_range"], None
        elif "range_normalized" in op:
            yield (i, None, None, "normalized", *op["range_normalized"]), [*path, "range_normalized"], None


def _trial_budget(counts, source):
    requested = sum(counts)
    return dict(limit=MAX_TRIAL_VARIABLES, requested=requested, by_operation=counts,
                remaining=max(0, MAX_TRIAL_VARIABLES - requested), source=source)


def _range_refusal(args, data):
    """Lua stops at the first excess. Totals describe the request, not validated edits."""
    counts = [0] * len(args["operations"])
    first = None
    for slot, (spec, path, target) in enumerate(_trial_ranges(args["operations"]), 1):
        i, j, _, unit = spec[:4]
        counts[i-1] += 1
        if slot == MAX_TRIAL_VARIABLES + 1:
            first = dict(slot=slot, operation_index=i, unit=unit)
            if j is not None:
                first["edit_index"] = j
            # Older Actions give only the code. Never override contradictory host evidence.
            if data.get("operation_index", i) != i or data.get("path", path) != path:
                return data
            if "trial_budget" in data and data["trial_budget"] != dict(limit=MAX_TRIAL_VARIABLES, first_excess=first):
                return data
            if target:
                first["target_path"] = target
            location = path
    if not first:
        return data
    budget = dict(_trial_budget(counts, "request"), first_excess=first)
    return dict(data, trial_budget=budget, path=location, operation_index=first["operation_index"])


def _index_note_plan(bridge, args, data):
    """Report only matched ranges. Only writable note plans can index named values."""
    scope = data.get("scope")
    if not isinstance(scope, dict):
        return
    ranges = scope.get("ranges")
    if (data.get("state") != "previewed" or data.get("writes_performed") != 0
            or not args.get("project_ref") or data.get("project_ref") != args["project_ref"]
            or not isinstance(ranges, list) or len(ranges) > MAX_TRIAL_VARIABLES
            or not (ranges or scope.get("fixed_candidate") is True)):
        return
    fields = ("operation_index", "edit_index", "unit", "min", "max")
    counts = [0] * len(args["operations"])
    keys = []
    for slot, (spec, _, _) in enumerate(_trial_ranges(args["operations"]), 1):
        if slot > len(ranges):
            return
        row = ranges[slot-1]
        op, index, target, unit, lo, hi = spec
        if (not isinstance(row, dict) or row.get("slot") != slot
                or tuple(row.get(k) for k in fields) != (op, index, unit, lo, hi)):
            return
        if isinstance(target, list):
            members = row.get("notes")
            if (not isinstance(members, list) or len(members) != len(target) or "note_ref" in row
                    or any(not isinstance(m, dict) or m.get("edit_index") != index+j or m.get("note_ref") != note
                           for j, (m, note) in enumerate(zip(members, target)))):
                return
            target = slot  # An integer group slot can never match a string note_ref.
        elif "notes" in row or row.get("note_ref") != target:
            return
        counts[op-1] += 1
        keys.append((target, unit) if target else ("slots", str(slot)))
    if len(keys) != len(ranges):
        return
    plan = data.get("plan_id")
    if (isinstance(plan, str) and re.fullmatch(PLAN["pattern"], plan)
            and len(set(keys)) == len(keys) and any(note != "slots" for note, _ in keys)):
        _remember(bridge, "_note_plans", plan, tuple(keys))
    return _trial_budget(counts, "scope.ranges")


def _named_values(bridge, plan, values):
    """A default is scoped to its own unit. No truncation, inference or silent unused keys."""
    keys = getattr(bridge, "_note_plans", {}).get(plan)

    def reject(reason, *path):
        return {"error": "BAD_VALUES", "state": "rejected", "writes_performed": 0, "proposal_only": True,
                "path": ["proposal", "values", *path], "reason": reason,
                "next_step": "This proposal was not sent. Use this client's note preview or supply the array "
                             "in scope.ranges order. Keep the plan and original key for an active task."}

    if not keys:
        return reject("No matching ranged note preview in this client.")
    by_note = values.get("notes", {})
    other = values.get("slots", {})
    for note, edits in by_note.items():
        for unit in edits:
            if (note, unit) not in keys or note == "slots":
                return reject("No independent range for this note and unit. Shared ranges take one value.", "notes", note, unit)
    shared = {str(note) for note, _ in keys if isinstance(note, int)}
    for slot in other:
        if ("slots", slot) not in keys and slot not in shared:
            return reject("Use slot numbers only for shared or non-note ranges.", "slots", slot)
    output, used = [], set()
    for note, unit in keys:
        if note == "slots":
            if unit not in other:
                return reject("Missing a non-note slot.", "slots", unit)
            value = other[unit]
        elif isinstance(note, int) and str(note) in other:
            value = other[str(note)]
        elif unit in by_note.get(note, {}):
            value = by_note[note][unit]
        elif unit in values:
            value = values[unit]
            used.add(unit)
        elif isinstance(note, int):
            return reject("Missing the shared value or its unit default.", "slots", str(note))
        else:
            return reject("Missing the group value or a note override for this range.", "notes", note, unit)
        output.append(value)
    for unit in values:
        if unit not in ("notes", "slots") and unit not in used:
            return reject("No remaining note range takes this group value.", unit)
    return output


def lane_spec(args):
    fx = args["lane"] == "fx"
    if (("track_ref" in args) == fx or ("fx_ref" in args) != fx or ("param_ref" in args) != fx
            or args["start_ms"] >= args["end_ms"]):
        raise ValueError()
    return f"{args['lane']},{args.get('track_ref') or args['fx_ref']},{args.get('param_ref','-')}," \
           f"{int(args['start_ms'])},{int(args['end_ms'])}"


def midi_fields(op):
    cc = "".join(struct.pack(">IBBB", int(p["tick"]), int(p.get("channel", 1)) - 1, int(p["controller"]),
                             255 if p["value"] is None else int(p["value"])).hex() for p in op.get("cc", []))
    return f",cc,{int(op['transpose_semitones']) if 'transpose_semitones' in op else '-'},{cc or '-'}" if cc or "transpose_semitones" in op else ""


def bend_data(points, unit):
    return "".join(struct.pack(">QBBH" if unit == "ppq" else ">IBBH", int(p[unit]), int(p["channel"]),
                               ("hold", "linear").index(p["shape"]), int(p["value14"])).hex() for p in points)


def note_data(notes):
    if any("start_ms" in n for n in notes):
        # One tag per row lets a list mix both units. Preserve binary64 ms
        # through the bridge, including either side of a half-pulse boundary.
        data = bytearray()
        for n in notes:
            ms = "start_ms" in n
            keys = MIDI_MS if ms else ("tick", "duration")
            data.extend(struct.pack(">ddBBB", *(n[k] for k in keys), int(n["pitch"]), int(n["velocity"]),
                                    int(n.get("channel", 1)) | (128 if ms else 0)))
        return "nm," + data.hex()
    # Keep the original records for channel 1. The separate non-hex token
    # makes older Actions reject even ten extended records (a multiple of 20 hex digits).
    extended = any(n.get("channel", 1) != 1 for n in notes)
    data = bytearray()
    for n in notes:
        data.extend(struct.pack(">IIBB", *(int(n[k]) for k in NOTE_FIELDS)))
        if extended:
            data.append(int(n.get("channel", 1)))
    return ("nc," if extended else "") + data.hex()


def _midi_command(op):
    notes = note_data(op["notes"])
    if op["op"] == "item.replace_midi":
        return f"E,{op['item_ref']},{op['item_version']},{notes}"
    # A separate non-hex token forces older Actions to reject the
    # whole clip, including with a trailing CC/transpose extension.
    extra = "pb," + bend_data(op["pitch_bend"], "tick") + "," if "pitch_bend" in op else ""
    bounds = ("area," + op["area_ref"] if "area_ref" in op else
              "ms," + packed([op["start_ms"], op["duration_ms"]]) if "start_ms" in op else
              f"{int(op['start_tick'])},{int(op['length_ticks'])}")
    return (f"M,{op['track_ref']},{bounds},"
            f"{extra}{name_arg(op['name'])},{notes}" + midi_fields(op))


def _note_payload(i, op, scoped):
    """The original and a continuation share the same patch representation."""
    snapshot = op["note_snapshot"]
    edits, slots, timings = [], [], []
    replacing = "replace_within" in op
    if replacing:
        op = dict(op, edits=[dict(e, insert=True) for e in op["replace_within"]])
    relative = any("shift_ms" in e or "velocity_delta" in e for e in op["edits"])
    grouped = any(e.get("shared_ranges") for e in op["edits"])
    for j, path, edit, target, span in _note_targets(op):
        if target and target[1:17] != snapshot[1:]:
            return _step_error(i, "STALE_NOTE", "edits", j, *path)
        for field, code in (("shift_ms_range", "s"), ("velocity_range", "v"), ("velocity_delta_range", "d")):
            if not span or field not in edit:
                continue
            if not scoped:
                return _step_error(i, "SCOPE_REQUIRED", "edits", j, field,
                                   reason="Note trial slots need a positioned scope.render. " + TAP_HELP)
            lo, hi = edit[field]
            if lo >= hi:
                return _step_error(i, "INVALID_RANGE", "edits", j, field,
                                   reason="Supply a strictly increasing [min, max] pair.")
            count = f"{span:04x}" if grouped else ""
            slots.append(f"{len(edits)+1:04x}{count}{code}" + struct.pack(">dd", lo, hi).hex())
        offset = NOTE_OFFSETS.keys() & edit.keys()
        if "start_ppq" in edit or "start_ms" in edit or offset:
            if "start_ppq" in edit and edit["start_ppq"] >= edit["end_ppq"]:
                return _step_error(i, "INVALID_NOTE", "replace_within" if replacing else "edits", j, "end_ppq",
                                   reason="end_ppq must exceed start_ppq.")
            timings.append(f"{len(edits)+1:04x}" + note_pair(edit, placement=True))
        # Two value bits, two presence bits, then insert and remove.
        flags = (edit.get("selected", False) + 2 * edit.get("muted", False)
                 + 4 * ("selected" in edit) + 8 * ("muted" in edit)
                 + 16 * ("insert" in edit) + 32 * ("remove" in edit))
        values = [int(edit.get(k, 0xffffffff if k in ("tick", "duration") else 255))
                  for k in (*NOTE_FIELDS, "channel")]
        if offset:
            values[1] = 0xffffffff  # A window-relative duration travels in the tagged pair.
        extra = ""
        if relative:
            flags |= 64 * ("shift_ms" in edit) | 128 * ("velocity_delta" in edit)
            extra = struct.pack(">db", edit.get("shift_ms", 0), int(edit.get("velocity_delta", 0))).hex()
        edits.append((target[18:] if target else "0"*12) + struct.pack(">IIBBBB", *values, flags).hex() + extra)
    # Each extension has its own non-hex tag. Old hosts cannot reinterpret a
    # wider note record as several operations or drop a protection boundary.
    return (("rel," if relative else "") + ("".join(edits) or "-")
            + (",at," + "".join(timings) if timings else "")
            + (",within," + note_limits(op["within"]) if "within" in op else "")
            + (",replace" if replacing else "")
            + (",vary," + ("g" if grouped else "") + "".join(slots) if slots else ""))


def _note_command(i, op, scoped):
    patch = _note_payload(i, op, scoped)
    if isinstance(patch, dict):
        return patch
    return f"e,{op['item_ref']},{op['item_version']},notes,{op['note_snapshot']}," + patch


def variant_proposal(task, proposal):
    """An untrusted patch cannot specify a target, permission, ancestor path or render."""
    n, parent = int(proposal["round"]), int(proposal["from_round"])

    def refusal(code, path, **info):
        return dict(error=code, path=["proposal", *path], state="rejected", writes_performed=0,
                    proposal_only=True, **info)

    if n < 2 or parent >= n:
        return refusal("ROUND_SEQUENCE", ["from_round"],
                       reason="Round 1 is automatic. Continue from a completed earlier round, including 0.")
    count, stamp = 0, "-"
    for j, path, edit, target, _ in _note_targets(proposal):
        count += 1
        if count > MAX_NOTES:
            return refusal("MIDI_BATCH_TOO_LARGE", ["edits", j], max_notes=MAX_NOTES)
        if target:
            current = "v" + target[1:17]
            if stamp not in ("-", current):
                return refusal("STALE_CANDIDATE", ["edits", j, *path])
            stamp = current
    patch = _note_payload(1, dict(edits=proposal["edits"], note_snapshot=stamp), False)
    if isinstance(patch, dict):
        return refusal(patch["error"], patch["path"][2:], reason=patch.get("reason"))
    command = f"propose {task} {n} v{parent}_{stamp}_{patch}"
    if len(command) + 33 > MIDI_REQUEST:
        return refusal("BATCH_TOO_LARGE", ["edits"], request_bytes=len(command)+33, max_request_bytes=MIDI_REQUEST)
    return command


def sample_fields(sample):
    file = name_arg(sample["file"]) if "file" in sample else "-"
    keys = [str(int(sample[k])) if k in sample else "-" for k in ("key_start", "key_end")]
    return ",".join([file, *keys, *(sample[k] for k in ("if_sha256", "root_ref") if k in sample)])


def _step_error(index, code, *fields, reason=None):
    data = {"error": code, "state": "rejected", "writes_performed": 0,
            "operation_index": index, "path": ["operations", index - 1, *fields]}
    if reason:
        data["reason"] = reason
    return data


def _render_window_reason(count):
    return (f"For these targets use {LENGTH['minimum']}–{MAX_RENDER_MS // count} ms per file, ending by {START['maximum']} ms. "
            "Omitting duration_ms uses the remaining project length.")


def _render_targets_error(index, op):
    targets = op["targets"]
    positions = {t["position"] for t in targets}
    if {"post_fx", "post_fader"} <= positions:
        return _step_error(index, "MIXED_RENDER_POSITIONS", "targets",
                           reason="All tracks in one pass must use the same position, post_fx or post_fader.")
    if {"post_fx", "master"} <= positions:
        return _step_error(index, "POST_FX_WITH_MASTER", "targets",
                           reason="REAPER would render post_fader instead of post_fx with master. "
                                  "Only post_fader tracks can share a pass with master.")
    refs, stems = set(), set()
    for j, target in enumerate(targets):
        if "source" in target:
            return _step_error(index, "INVALID_ARGUMENTS", "targets", j, "source",
                               reason="Choose one source on project.render for the entire group.")
        track = target.get("track_ref", "-").lower()
        stem = target["stem"].lower()
        if track in refs:
            return _step_error(index, "DUPLICATE_RENDER_TARGET", "targets", j,
                               "position" if track == "-" else "track_ref",
                               reason="Each track and master can appear only once in targets.")
        if stem in stems:
            return _step_error(index, "DUPLICATE_OUTPUT", "targets", j, "stem",
                               reason="Give every file a different stem, ignoring case.")
        refs.add(track)
        stems.add(stem)
    if not 1 <= len(refs - {"-"}) <= MAX_RENDER_TRACKS:
        return _step_error(index, "BAD_RENDER_TARGET", "targets",
                           reason=f"Choose 1–{MAX_RENDER_TRACKS} tracks. For master alone use a single stem.")
    duration = op.get("duration_ms", 0)  # An omitted duration is resolved and checked by REAPER.
    if duration * len(targets) > MAX_RENDER_MS or op.get("start_ms", 0) + duration > START["maximum"]:
        return _step_error(index, "BAD_WINDOW", "duration_ms", reason=_render_window_reason(len(targets)))


def _source_receipt(data, requested, kind):
    """Check the host's own evidence before projecting a reply. Never infer a source from the request."""
    if "error" in data:
        if data["error"] in ("BAD_SCOPE", "BAD_RENDER_TARGET", "BAD_QUERY"):
            data.setdefault("next_step", SOURCE_BUILD)
        return data
    window = data.get("window")
    if kind == "measure":
        evidence = [window, data.get("audio")]
    elif kind == "scope":
        scope = data.get("scope")
        evidence = [window, scope.get("render") if isinstance(scope, dict) else None]
    else:
        changes = data.get("changes")
        change = changes[0] if isinstance(changes, list) and changes else None
        evidence = [row for row in (window, change) if isinstance(row, dict) and "source" in row]
    if (not evidence or any(not isinstance(row, dict) or row.get("source") != requested for row in evidence)
            or (requested == "in_mix" and "plan_id" in data and data.get("confirmation") != "required")):
        return {"error": "INVALID_RESPONSE", "next_step": SOURCE_BUILD}
    return data


def _region_spec(w):
    bounds = ",".join(str(int(x)) for x in w["within_ms"]) if "within_ms" in w else "-,-"
    token = w.get("area_ref") or w["region_ref"]
    return f"{token},{bounds},{int(w.get('before_ms', 0))},{int(w.get('after_ms', 0))}"


def _resolve_region(bridge, ref, w, single):
    """One internal read. Pin the exact region *and* the transport's absolute ms window.

    Selection is live UI state, not a project revision. An old or incomplete
    reader must never turn this into an unguarded absolute audition.
    """
    area = "area_ref" in w
    label = "area" if area else "region"
    field = label + "_ref"
    target = w.get(field)
    path = ["listen"] if single else ["scope", "render"]

    def fail(reason, where=field):
        return dict(error="INVALID_ARGUMENTS", reason=reason, path=path+[where])

    if area:
        if "region_ref" in w:
            return fail(REGION_HELP)
        if not area_track(target, ref):
            return dict(error="STALE_AREA", path=path+[field])
    elif not isinstance(target, str) or target != "selected" and not re.fullmatch(REGION_TOKEN, target):
        return fail(REGION_HELP)
    if "start_ms" in w or "duration_ms" in w:
        return fail(REGION_HELP)
    if w.get("position") not in POSITIONS:
        return fail(TAP_HELP, "position")
    if "within_ms" in w and w["within_ms"][0] >= w["within_ms"][1]:
        return fail("Use [from,to) relative to this range with from < to.", "within_ms")
    local = w.get("recipient", "local") == "local"
    limit = LOCAL_RENDER_MS if local else LENGTH["maximum"]
    d = bridge.query("timeline region_window " + _region_spec(w) + (" local" if local else ""), ref)
    if d.get("error") == "BAD_QUERY":
        return {"error": "AREA_UNAVAILABLE" if area else "MARKER_STATE_UNAVAILABLE"}
    if "error" in d:
        where = "within_ms" if d["error"] in ("BAD_REGION_WINDOW", "BAD_AREA_WINDOW") else field
        return {**d, "path": path + [where]}
    resolved = d.get(label)
    if not isinstance(resolved, dict) or ("region" if area else "area") in d:
        return {"error": "INVALID_RESPONSE"}
    token = resolved.get(field)
    start, length = d.get("start_ms"), d.get("duration_ms")
    if area:
        if token != target or not valid_area_window(resolved, ref):
            return {"error": "INVALID_RESPONSE"}
    elif (not isinstance(token, str) or not re.fullmatch(REGION_TOKEN, token)
          or not token.startswith("rg_" + ref[2:] + "_")
          or ("_u_" not in token if target == "selected" else token != target)):
        return {"error": "INVALID_RESPONSE"}
    if (d.get("project_ref") != ref
            or type(start) is not int or not 0 <= start <= START["maximum"]
            or type(length) is not int or not LENGTH["minimum"] <= length <= limit
            or resolved.get("within_ms") != w.get("within_ms")
            or any(resolved.get(k) != w.get(k, 0) for k in ("before_ms", "after_ms"))):
        return {"error": "INVALID_RESPONSE"}
    return d


def _matches_render(window, scope, requested):
    """Match both copies of the approved, absolute transport window."""
    return (isinstance(window, dict) and isinstance(scope, dict) and scope.get("render") == window
            and all(window.get(k) == requested.get(k) for k in ("position", "track_ref", "start_ms", "duration_ms", "source"))
            and window.get("recipient") == requested.get("recipient", "local")
            and window.get("pre_roll_ms", 0) == requested.get("pre_roll_ms", 0))


def _append_scope(parts, args, single, metrics_only):
    """Return the requested window, or a refusal before any bridge query."""
    suffix = ""
    q = args["scope"]
    w = q.get("render", {})
    tags = {step["op"] for step in args["operations"]} - {"track.rename"}
    if not tags.isdisjoint(NOTE_AUDITIONS) or ("position" in w and tags and tags.issubset(CONTROL_AUDITIONS)):
        if "position" not in w or q.get("max_rounds") == 0:
            return {"error": "INVALID_ARGUMENTS", "state": "rejected", "writes_performed": 0,
                    "path": ["scope", "render", "position"] if "position" not in w else ["scope", "max_rounds"],
                    "reason": "Auditions need a positioned render and at least one candidate. " + TAP_HELP}
        q = {**AUDITION_DEFAULTS, **q}
    recipient = w.get("recipient", "local")
    if not metrics_only and recipient not in RENDER["properties"]["recipient"]["enum"]:
        return {"error": "INVALID_ARGUMENTS", "state": "rejected", "writes_performed": 0,
                "path": ["listen", "recipient"] if single else ["scope", "render", "recipient"]}
    duration = w.get("duration_ms", 0)
    if duration * q["max_rounds"] > CANDIDATE_MS:
        return {"error": "LOCAL_AUDITION_BUDGET", "state": "rejected", "writes_performed": 0,
                "path": ["scope", "max_rounds"],
                "details": {"duration_ms": duration, "max_rounds": CANDIDATE_MS // duration},
                "next_step": f"Use up to {CANDIDATE_MS // duration} rounds for this window or shorten the audition."}
    if "source" in q or ("source" in w and (w["source"] not in SOURCE["enum"] or w.get("position") not in POSITIONS)):
        return {"error": "INVALID_ARGUMENTS", "state": "rejected", "writes_performed": 0,
                "path": ["listen", "source"] if single else ["scope", "render", "source"],
                "reason": "Set source on a render with position. " + SOURCE_HELP}
    if "source" in w:
        suffix = "," + SOURCE_CODES[w["source"]]
    if not args["operations"] and q["delivery"] == "compare_only" and q["max_rounds"] == 0 and "position" not in w:
        missing = "position" if w else "render with start_ms, duration_ms and position"
        return {"error": "INVALID_ARGUMENTS", "state": "rejected", "writes_performed": 0,
                "path": ["scope", "render", "position"] if w else ["scope", "render"],
                "reason": "Missing " + missing + ". " + TAP_HELP}
    if "region_ref" in w or "area_ref" in w:
        suffix = ",region," + _region_spec(w) + suffix
    parts.append(f"q,{int(q['max_rounds'])},{int(q['duration_seconds'])},"
                 f"{int(q['delivery'] == 'apply_selected')},{int(w.get('start_ms', 0))},{int(w.get('duration_ms', 0))}{suffix}")
    if "position" in w:
        lead = int(w.get("pre_roll_ms", 0))
        if lead > w["start_ms"]:
            return {"error": "INVALID_ARGUMENTS", "state": "rejected", "writes_performed": 0,
                    "path": ["listen", "pre_roll_ms"] if single else ["scope", "render", "pre_roll_ms"],
                    "reason": "Cannot start before project time zero",
                    "next_step": "Reduce pre_roll_ms to at most start_ms, or omit it."}
        warm = f"{lead}," if lead else ""
        parts.append(f"r,{w['position']},{w.get('track_ref', '-')},{warm}{LISTEN_RECIPIENTS[recipient]}")
    return w


def _encode_plan(args, single, metrics_only):
    """Encode once, or refuse locally before any host interaction."""
    if len(args["operations"]) > BATCH and any(op["op"] != "track.rename" for op in args["operations"]):
        return {"error": "BAD_BATCH_SIZE", "state": "rejected", "writes_performed": 0,
                "requested_operations": len(args["operations"]), "max_operations": BATCH,
                "next_step": BATCH_HELP}
    variants = args.get("scope", {}).get("note_variants") is True
    parts = ["measureonce" if metrics_only else "audition" if single else "variants" if variants else "batch"]
    requested_source = None
    suffix = ""
    dense_bytes = 0
    note_count = sum(len(op.get("notes", [])) + len(op.get("replace_within", [])) + sum(len(e["note_refs"]) if "note_refs" in e else 1
                                                   for e in op.get("edits", [])) for op in args["operations"]
                     if op["op"] != "item.edit_pitch_bend")
    cc_count = sum(len(op.get("cc", [])) + len(op.get("pitch_bend", [])) +
                   (len(op["edits"]) if op["op"] == "item.edit_pitch_bend" else 0)
                   for op in args["operations"])
    if cc_count > MAX_CC:
        return {"error": "CC_BATCH_TOO_LARGE", "max_cc": MAX_CC, "state": "rejected", "writes_performed": 0}
    if note_count > MAX_NOTES:
        return {"error": "MIDI_BATCH_TOO_LARGE", "max_notes": MAX_NOTES, "state": "rejected", "writes_performed": 0}
    if "scope" in args:
        w = _append_scope(parts, args, single, metrics_only)
        if "error" in w:
            return w
        requested_source = w.get("source")
    for i, op in enumerate(args["operations"], 1):
        if (op["op"] == "project.render" and ("source" in op or requested_source is not None)
                and (len(args["operations"]) != 1 or "scope" in args)):
            return _step_error(i, "STANDALONE_OUTPUT_REQUIRED", "source")
        if "source" in op:
            if op["op"] != "project.render" or op["source"] not in SOURCE["enum"]:
                return _step_error(i, "INVALID_ARGUMENTS", "source", reason="Only project.render takes source. " + SOURCE_HELP)
            requested_source = op["source"]
            suffix = "," + SOURCE_CODES[requested_source]
        if op["op"] == "track.create":
            local = op.get("local_ref", f"local_{i}")
            extra = ""
            if "color_rgb" in op or "parent_local_ref" in op:
                extra = f",{op.get('color_rgb', '-')},{op.get('parent_local_ref', '-')}"
            parts.append(f"c,{local},{name_arg(op['name'])}{extra}")
        elif op["op"] == "track.rename":
            parts.append(f"n,{op['track_ref']},{name_arg(op['name'])}")
        elif op["op"] == "project.initialize":
            parts.append(f"j,{packed([op['tempo_bpm']])},{int(op.get('numerator',4))},{int(op.get('denominator',4))}")
        elif op["op"] == "tempo.write":
            if any(("numerator" in p) != ("denominator" in p) for p in op["points"]):
                raise ValueError()
            data = "".join(struct.pack(">IdBB", int(p["tick"]), p["tempo_bpm"],
                                       int(p.get("numerator", 0)), int(p.get("denominator", 0))).hex()
                           for p in op["points"])
            parts.append(f"t,{op['tempo_version']},{data}")
        elif op["op"] == "region.add":
            parts.append(f"z,{int(op['start_ms'])},{int(op['end_ms'])},{op.get('color_rgb','-')},{name_arg(op['name'])}")
        elif op["op"] in ("project.save_copy", "project.save_first"):
            kind = "first" if op["op"] == "project.save_first" else "save"
            parts.append(f"y,{kind},{op['stem']}")
        elif op["op"] == "project.render" and "targets" in op:
            if len(args["operations"]) != 1 or "scope" in args:
                return _step_error(i, "STANDALONE_OUTPUT_REQUIRED", "targets",
                                   reason="Use one project.render step without scope for a same-pass export.")
            error = _render_targets_error(i, op)
            if error:
                return error
            targets = ",".join(f"{t['stem']},{t['position']},{t.get('track_ref','-')}" for t in op["targets"])
            parts.append(f"y,stems,{int(op.get('start_ms',0))},{int(op.get('duration_ms',0))},{targets}{suffix}")
        elif op["op"] == "project.render":
            parts.append(f"y,render,{op['stem']},{op.get('position','master')},{op.get('track_ref','-')},"
                         f"{int(op.get('start_ms',0))},{int(op.get('duration_ms',0))}{suffix}")
        elif op["op"] == "media.synthesize":
            duration = int(op["duration_ms"])
            layers = []
            for layer in op["layers"]:
                defaults = [layer["hz"], layer.get("end_hz", layer["hz"]), layer.get("sweep_ms", 40),
                            layer.get("attack_ms", 2), layer.get("decay_ms", duration/2),
                            layer.get("gain_db", -9), layer.get("pan", 0)]
                layers.append(layer["wave"] + "_" + packed(defaults).replace(",", ""))
            parts.append(f"y,tone,{op['stem']},{duration}," + ",".join(layers))
        elif op["op"] in ("envelope.write", "envelope.clear"):
            unit = op.get("unit", "clear")
            if op["start_ms"] >= op["end_ms"]:
                return _step_error(i, "BAD_QUERY", "end_ms", reason="end_ms must be after start_ms.")
            entries = []
            for j, pt in enumerate(op.get("points", [])):
                v = pt["value"]
                if (unit == "display") != isinstance(v, str):
                    return _step_error(i, "BAD_QUERY", "points", j, "value",
                                       reason="Use text for display and a number for other units.")
                bits = name_arg(v) if unit == "display" else packed([v])
                entries.append(f"{packed([pt['time_ms']])}{SHAPES.index(pt['shape'])}{packed([pt.get('tension', 0)])}{bits}")
            data = "_".join(entries) or "-"
            code = "a"
            if op.get("dense") is True:
                parts[0], code = "batch_env", "A"
                if entries:
                    dense_bytes += len(data)
            parts.append(f"{code},{lane_spec(op)},{unit},{data}")
        elif op["op"] == "fx.add":
            init = ",sample," + sample_fields(op["sample"]) if "sample" in op else ""
            parts.append(f"x,{op['track_ref']},{op.get('plugin_ref') or op['plugin']}{init}")
        elif op["op"] == "fx.set_preset":
            parts.append(f"preset,{op['fx_ref']},{int(op['preset_index'])},{op.get('if_state','-')}")
        elif op["op"] == "fx.copy":
            parts.append(f"copy,{op['source_fx_ref']},{op['track_ref']},{int(op['position'])},{op.get('if_state','-')}")
        elif op["op"] == "fx.set_sample":
            parts.append(f"sample,{op['fx_ref']},{sample_fields(op)}")
        elif op["op"] == "item.insert_audio":
            bounds = "area," + op["area_ref"] if "area_ref" in op else int(op["start_ms"])
            parts.append(f"w,{op['track_ref']},{bounds},{name_arg(op['file'])}")
        elif op["op"] in ("item.insert_midi", "item.replace_midi"):
            parts.append(_midi_command(op))
        elif op["op"] == "item.edit_pitch_bend":
            snapshot = op["bend_snapshot"]
            edits, additions = [], []
            for j, edit in enumerate(op["edits"]):
                if "insert" in edit:
                    additions.append(edit)
                    continue
                target = edit["bend_ref"]
                if target[1:17] != snapshot[1:]:
                    return _step_error(i, "STALE_BEND", "edits", j, "bend_ref")
                edits.append(target[18:] + f"{int(edit['value14']):04x}")
            extra = "pb," + bend_data(additions, "ppq") + "," if additions else ""
            parts.append(f"e,{op['item_ref']},{op['item_version']},bend,{snapshot},{extra}" + ("".join(edits) or "-"))
        elif op["op"] == "item.edit_notes":
            command = _note_command(i, op, "scope" in args)
            if isinstance(command, dict):
                return command
            parts.append(command + (",variants" if variants else ""))
        elif op["op"] == "item.edit":
            changes = [str(int(op[k])) if k in op else "-" for k in ("start_ms", "length_ms", "muted")]
            changes.extend([packed([op["gain_db"]]) if "gain_db" in op else "-", name_arg(op.get("name", ""))])
            if op.keys() & AUDIO_OPTIONS.keys():
                changes.append("audio")
                changes.extend(packed([op[k]]) if k in op else "-" for k in AUDIO_OPTIONS)
            parts.append(f"e,{op['item_ref']},{op['item_version']}," + ",".join(changes) + midi_fields(op))
        elif op["op"] == "fx.set_bypass":
            parts.append(f"b,{op['fx_ref']},{int(op['bypassed'])}")
        elif op["op"] == "track.set_gain":
            if "target_db" in op:
                parts.append(f"G,{op['track_ref']},{packed([op['target_db']])}")
            else:
                value = packed(op.get("delta_db_range") or [op["delta_db"]])
                parts.append(f"g,{op['track_ref']},{value}")
        elif op["op"] == "fx.set_param":
            if "value_display" in op:
                parts.append(f"u,{op['fx_ref']},{op['param_ref']},{name_arg(op['value_display'])}")
            else:
                value = packed(op.get("range_normalized") or [op["value_normalized"]])
                parts.append(f"p,{op['fx_ref']},{op['param_ref']},{value}")
        elif op["op"] == "track.delete":
            parts.append(f"d,track,{op['track_ref']}")
        elif op["op"] == "fx.delete":
            parts.append(f"d,fx,{op['fx_ref']}")
        elif op["op"] == "region.delete":
            parts.append(f"d,region,{int(op['number'])},{packed([op['start_ms']])}")
        elif op["op"] == "item.delete":
            parts.append(f"d,item,{op['item_ref']},{op['item_version']}")
        elif op["op"] == "routing.set_main_send":
            parts.append(f"h,{op['track_ref']},{int(op['enabled'])}")
        elif op["op"] in ("routing.add_send", "routing.remove_send", "routing.set_send"):
            source, dest = op["source_channels"], op["destination_channels"]
            for field in ("source_channels", "destination_channels"):
                a, b = op[field]
                if a % 2 != 1 or b != a + 1:
                    return dict(_step_error(i, "INVALID_CHANNEL_PAIR", field,
                                            reason="Use consecutive channels starting on an odd number."), preview_only=True)
            refs = op["source_ref"] + "," + op["destination_ref"]
            if op["op"] == "routing.remove_send":
                parts.append(f"d,send,{refs},{int(source[0])},{int(dest[0])}")
                continue
            if op["op"] == "routing.set_send":
                parts.append(f"S,{refs},{int(source[0])},{int(dest[0])},{packed([op['gain_db']])}")
                continue
            expand = int(op.get("allow_channel_expansion", False))
            mode = SEND_MODES[op.get("position", "post_fader_post_pan")]
            midi = int(op.get("send_midi", False))
            level = "," + packed([op.get("gain_db", 0)]) if op.get("gain_db") or mode or midi else ""
            if mode or midi:
                level += f",{mode},{midi}"
            parts.append(f"s,{refs},{int(source[0])},{int(dest[0])},{expand}{level}")
        else:
            return {"error": "UNSUPPORTED_OPERATION"}
    command = " ".join(parts)
    size = len(command) + 33  # ASCII wire command, session prefix and space
    # A dense list pays only for its own payload. Other bytes still have
    # their ordinary budget, including when clearing a large interval.
    # Clearing a whole window carries no new notes. Its explicit keep list
    # still belongs to a MIDI operation and has the same bounded frame.
    midi = note_count or cc_count or any("replace_within" in op for op in args["operations"])
    limit = MIDI_REQUEST if midi else min(MIDI_REQUEST, MAX_REQUEST + dense_bytes)
    if size > limit:
        return {"error": "BATCH_TOO_LARGE", "state": "rejected", "writes_performed": 0,
                "request_bytes": size, "max_request_bytes": limit,
                "next_step": "Shorten text or preview independent edits separately. Keep dependent operations and local_refs together."}
    return command, requested_source


def _note_details(data, full):
    """Project optional planner rows without changing the command or a stored plan."""
    if not full and "_note_previews" not in data:
        return data
    result = data.copy()
    views = result.pop("_note_previews", {})
    if not full or "error" in result or result.get("state") != "previewed" or not result.get("changes"):
        return result
    # The host keys by the emitted change, not the request index: satisfied
    # operations have no change row. operation_index keeps the original link.
    changes = result["changes"] = list(result["changes"])
    for i, change in enumerate(changes):
        if change.get("op") not in ("item.insert_midi", "item.replace_midi"):
            continue
        # Older hosts and replies at the frame limit may have no supplement.
        # Never reconstruct a planned note from the caller's input.
        view = views.get(str(i + 1)) if isinstance(views, dict) else None
        if not (isinstance(view, dict) and isinstance(view.get("rows"), list)
                and type(change.get("note_count")) is int and len(view["rows"]) <= change["note_count"]
                and view.get("truncated") is (len(view["rows"]) < change["note_count"])):
            view = {"rows": [], "truncated": True, "reason": "unavailable"}
        changes[i] = dict(change, note_preview=view)
    return result


def preview(bridge, ref, args, *, full=False):
    if "source" in args:
        return {"error": "INVALID_ARGUMENTS", "state": "rejected", "writes_performed": 0, "path": ["source"],
                "reason": "Set source on listen, scope.render with position or project.render."}
    single = "listen" in args
    if single:
        if "operations" in args or "scope" in args:
            return {"state": "rejected", "error": "INVALID_ARGUMENTS", "path": ["listen"],
                    "reason": "Supply listen alone, without operations or scope.", "writes_performed": 0}
        args = dict(args, operations=[], scope=dict(render=args["listen"], delivery="compare_only",
                                                   max_rounds=0, duration_seconds=120))
    metrics_only = single and args["listen"].get("recipient") == "metrics_only"
    w = args.get("scope", {}).get("render", {})
    resolved = None
    selected = w.get("region_ref") == "selected"
    if REGION_WINDOW.keys() & w.keys():
        resolved = _resolve_region(bridge, ref, w, single)
        if "error" in resolved:
            return {**resolved, "preview_only": True, "state": "rejected", "writes_performed": 0}
        w = dict(w, start_ms=resolved["start_ms"], duration_ms=resolved["duration_ms"])
        if "area" in resolved:
            if w["position"] != "master":
                w.setdefault("track_ref", resolved["area"]["track_ref"])
        else:
            w["region_ref"] = resolved["region"]["region_ref"]
        args = dict(args, scope=dict(args["scope"], render=w))
    if not single:
        if any("area_ref" in step for step in args["operations"]):
            operations = list(args["operations"])
            for index, op in enumerate(operations):
                if "area_ref" not in op:
                    continue
                track = area_track(op["area_ref"], ref)
                if not track:
                    return _step_error(index + 1, "STALE_AREA", "area_ref")
                operations[index] = dict(op, track_ref=track)
                if op["op"] == "item.insert_midi":
                    operations[index].setdefault("name", "MIDI")
            args = dict(args, operations=operations)
        prepared = prepare_notes(bridge, ref, args, w.get("region_ref") if selected else None)
        if "error" in prepared:
            return {**prepared, "preview_only": True, "state": "rejected", "writes_performed": 0}
        args = prepared
    encoded = _encode_plan(args, single, metrics_only)
    if isinstance(encoded, dict):
        return encoded
    command, requested_source = encoded
    data = _note_details(bridge.query(command, ref), full)
    if args.get("scope", {}).get("note_variants") and "error" not in data:
        scope = data.get("scope")
        if (not isinstance(scope, dict) or scope.get("note_variants") is not True
                or scope.get("delivery") != args["scope"].get("delivery", "compare_only")
                or scope.get("max_rounds") != args["scope"]["max_rounds"]):
            data = {"error": "INVALID_RESPONSE"}
    if resolved and "error" not in data:
        output, scope = data.get("window"), data.get("scope")
        if (not _matches_render(output, scope, w)
                or any(data.get(k) != resolved.get(k) for k in ("region", "area"))
                or output.get("end_ms") != w["start_ms"] + w["duration_ms"]
                or scope.get("delivery") != args["scope"].get("delivery", AUDITION_DEFAULTS["delivery"])
                or (single and (scope.get("max_rounds") != 0 or data.get("changes")))):
            data = {"error": "INVALID_RESPONSE"}
    if requested_source:
        data = _source_receipt(data, requested_source, "scope" if "scope" in args else "export")
    elif single and (data.get("error") == "BAD_QUERY" or
                     (metrics_only and data.get("error") in ("BAD_SCOPE", "BAD_RENDER_TARGET"))):
        data["next_step"] = "Check that the MARINE extension and MCP service are from the same build."
    elif data.get("error") == "DECK_COMPARE_ACTIVE" and any(op["op"] in ("project.save_first", "project.save_copy")
                                                            for op in args["operations"]):
        data.setdefault("next_step", "Temporary B is active. Saves do not accept source. Wait for the user to finish comparing.")
    if metrics_only and "error" not in data:
        window, scope = data.get("window"), data.get("scope")
        if (data.get("state") != "previewed" or data.get("writes_performed") != 0 or data.get("changes")
                or ("plan_id" in data and data.get("listen_once") is not True)
                or not _matches_render(window, scope, w) or scope.get("max_rounds") != 0 or scope.get("delivery") != "compare_only"):
            data = {"error": "INVALID_RESPONSE", "next_step": "Verify the measurement preview with matching MARINE builds."}
    if "error" in data:
        # The binding is checked again after exchange. Even NOT_BOUND may mean a lost reply.
        uncertain = data["error"] in ("NOT_BOUND", "BINDING_CHANGED", "HOST_BUSY", "HOST_UNAVAILABLE",
                                      "INVALID_RESPONSE", "INVALID_RESULT")
        data["preview_only"] = True
        state = data.setdefault("state", "unknown" if uncertain else "rejected")
        if state == "unknown":
            data.setdefault("next_step", "Preview result unknown. Check the connection before requesting a fresh preview.")
        elif state == "rejected":
            data.setdefault("writes_performed", 0)
            if data["error"] == "BAD_WINDOW" and len(args["operations"]) == 1 and "targets" in args["operations"][0]:
                data.setdefault("path", ["operations", 0, "duration_ms"])
                data.setdefault("reason", _render_window_reason(len(args["operations"][0]["targets"])))
            if data["error"] == "BAD_ENVELOPE_UNIT" and data.get("operation_index"):
                data["path"] = ["operations", data["operation_index"] - 1, "unit"]
                data["reason"] = "Use db for volume, pan for pan, and fx_raw or display for FX."
    if "observed_revision" in args and "revision" in data:
        data["revision_changed"] = args["observed_revision"] != data["revision"]
    if "scope" in args:
        if "error" not in data:
            budget = _index_note_plan(bridge, args, data)
            if budget:
                data = dict(data, trial_budget=budget)
        elif data["error"] == "TOO_MANY_RANGES" and data["state"] == "rejected" and data["writes_performed"] == 0:
            data = _range_refusal(args, data)
    return data
