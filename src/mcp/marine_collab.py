"""Validate explicit co-creation reads. Nothing here polls or grants write access."""
import re

from jsonschema import Draft202012Validator

from marine_point import _finite, _match, _revision, target_command
from marine_schema import (DEFS, FX, LISTEN_CUE, LOCAL_RENDER_MS, MAX_TRIAL_VARIABLES, NOTE_REF, OBSERVATION_REF, PARAM, PLAN,
                           POINT_TARGETS, PROJECT, ROUND, START, TRACK)

_TARGETS = {k: v for k, v in POINT_TARGETS.items() if k not in ("marker", "region", "area")}
_TARGETS["item"] = ("item_ref",)
_STATUS = {"listen_feedback", "listen_moments", "listen_cue", "local_trials"}
_CUE = Draft202012Validator(LISTEN_CUE)


def _integer(x, first=0, last=2**53 - 1):
    return type(x) is int and first <= x <= last


def _target(fields, project=None):
    if not isinstance(fields, dict):
        return None
    kind = next((k for k, keys in _TARGETS.items() if fields.keys() == set(keys)), None)
    if kind == "item":
        item = fields["item_ref"]
        if _match(DEFS["item"], item) and (not project or item[2:14] == project[2:14]):
            return "item " + item
        return None
    return target_command(kind, fields, project)


def project_command(args):
    fields = ",".join(args.get("context", ()))
    if "since" in args and "observe" not in args and _match(OBSERVATION_REF, args["since"]):
        return f'observe {fields or "-"} since {args["since"]}'
    if "observe" in args and "since" not in args:
        target = args["observe"]
        encoded = "deck_point" if target == "deck_point" else _target(target)
        if encoded:
            return f'observe {fields or "-"} observe {encoded}'
    if "since" in args or "observe" in args:
        return None
    return "project " + fields if fields else "project"


# The surface may share public facts, never the private sample or its wire form.
_PUBLIC = {
    "track": "name pan width pan_mode dual_pan_l dual_pan_r pan_law muted solo_mode fx_enabled channels "
             "main_send parent_ref main_send_offset main_send_channels hardware_output_count",
    "param": "name value_normalized display",
    "fx": "name position parallel enabled offline param_count parent_fx_ref fx_slots",
    "send": "source_first source_count destination_first destination_count source_channel_flags "
            "destination_channel_flags mode_id midi_flags muted pan pan_law mono phase_inverted automation_mode",
    "item": "start_ms length_ms muted looped take_kind transpose_semitones play_rate source_offset_ms "
            "note_count control_count notes controls",
    "note": "index start_ppq end_ppq muted channel pitch velocity",
    "envelope": "name point_count automation_item_count points",
}
_PUBLIC = {k: set(v.split()) for k, v in _PUBLIC.items()}
_BOOL = {"muted", "silent_gain", "fx_enabled", "main_send", "offline", "enabled", "mono", "phase_inverted", "looped"}
for _kind in ("track", "send", "item"):
    _PUBLIC[_kind].update(("gain_db", "gain_linear", "silent_gain"))


def _bound(ref, project, spec=TRACK):
    return _match(spec, ref) and ref[2:14] == project[2:14]


def _value(kind, value, project):
    if not isinstance(value, dict) or not value or value.keys() - _PUBLIC[kind]:
        return False
    for field, v in value.items():
        if field in ("name", "display"):
            if (not isinstance(v, str) or len(v.encode()) > 160 or
                    re.search(r"[/\\\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]|[a-zA-Z]:[^ ]", v)):
                return False
        elif field in ("notes", "controls", "points"):
            unit = "seconds" if field == "points" else "ppq"
            if (not isinstance(v, dict) or v.keys() != {"first_index", "last_index", "first_"+unit, "last_"+unit}
                    or not all(_finite(n) for n in v.values())):
                return False
        elif field == "parent_ref":
            if not _bound(v, project):
                return False
        elif field == "parent_fx_ref":
            if not _bound(v, project, FX):
                return False
        elif field == "take_kind":
            if v not in ("empty", "audio", "midi"):
                return False
        elif field == "fx_slots":
            if not isinstance(v, str) or not re.fullmatch(r"[0-9./ >-]{1,256}", v):
                return False
        elif field in _BOOL:
            if type(v) is not bool:
                return False
        elif not _finite(v):
            return False
    if kind == "param":
        n = value.get("value_normalized")
        return "name" in value and _finite(n) and 0 <= n <= 1
    if kind == "note":
        return (value.keys() == _PUBLIC[kind] and type(value.get("muted")) is bool
                and _integer(value["channel"], 1, 16) and _integer(value["pitch"], 0, 127)
                and _integer(value["velocity"], 0, 127) and _integer(value["index"]))
    return True


def _identity(row, kind, project):
    track = row.get("track_ref")
    if kind == "tracks":
        return bool(target_command(kind, row, project))
    if kind == "send":
        return (all(_bound(row.get(k), project) for k in ("source_ref", "destination_ref"))
                and _match(DEFS_ID, row.get("send_id")))
    if not _bound(track, project):
        return False
    if kind in ("fx", "param", "item", "note"):
        fx = kind in ("fx", "param")
        child = row.get("fx_ref" if fx else "item_ref")
        if not _bound(child, project, FX if fx else DEFS["item"]) or not child.startswith(track + "_"):
            return False
    if kind == "param":
        return (_integer(row.get("index")) and _match(PARAM, row.get("param_ref"))
                and row["param_ref"].startswith("k" + str(row["index"]) + "_"))
    if kind == "envelope":
        return _match(ENV_ID, row.get("envelope_id"))
    return True


DEFS_ID = {"pattern": "[0-9a-f]{16}"}
ENV_ID = {"pattern": "[A-Fa-f0-9]{32}"}
_LINK = {"track": {"track_ref"}, "tracks": {"track_refs"}, "send": {"source_ref", "destination_ref", "send_id"},
         "fx": {"track_ref", "fx_ref"}, "param": {"track_ref", "fx_ref", "index", "param_ref"},
         "item": {"track_ref", "item_ref"}, "note": {"track_ref", "item_ref"},
         "envelope": {"track_ref", "envelope_id"}}


def _change(row, scope, project, item):
    if not isinstance(row, dict) or not isinstance(row.get("kind"), str) or row["kind"] not in _PUBLIC:
        return False
    kind = row["kind"]
    extra = {"fx": {"parameter_layout_changed"}, "item": {"active_take_changed"}}.get(kind, set())
    if (row.keys() - _LINK[kind] - extra - {"kind", "before", "after", "change"}
            or any(type(row[k]) is not bool for k in extra & row.keys())
            or not _identity(row, kind, project)):
        return False
    side = ("changed" if "after" in row else "removed") if "before" in row else "added"
    if not ({"before", "after"} & row.keys()) or row.get("change") != side:
        return False
    for key in ("before", "after"):
        if key not in row:
            continue
        value = row[key]
        if item and kind == "note" and key == "after":
            value = dict(value)
            if "note_ref" in value:
                ref = value.pop("note_ref")
                if not _match(NOTE_REF, ref) or ref[1:17] != item["note_snapshot"][1:]:
                    return False
            elif value.pop("ambiguous", None) is not True:
                return False
        if not _value(kind, value, project):
            return False
    if scope["kind"] in ("track", "tracks"):
        tracks = scope.get("track_refs", [scope.get("track_ref")])
        return any(row.get(k) in tracks for k in ("track_ref", "source_ref", "destination_ref"))
    return (all(row.get(k) == scope[k] for k in _LINK[scope["kind"]]) and
            (kind == scope["kind"] or (scope["kind"], kind) in (("fx", "param"), ("item", "note"))))


def _coverage(row):
    if not isinstance(row, dict) or row.get("endpoint_only") is not True:
        return False
    counts = {"fx", "params", "routes", "items", "events", "envelopes", "points", "offline_fx"}
    for side in ("before", "after"):
        totals = row.get(side)
        if not isinstance(totals, dict) or totals.keys() != counts or not all(_integer(v) for v in totals.values()):
            return False
    flags = {"routes", "envelopes", "midi", "midi_excludes", "note_match", "parameters"}
    return (not row.keys() - flags - {"before", "after", "endpoint_only", "private_state"}
            and row.get("private_state", False) is False
            and all(isinstance(row[k], str) and re.fullmatch("[a-z_]{1,90}", row[k]) for k in flags & row.keys()))


def _report(row, reply, args, *, demo=False):
    if not isinstance(row, dict):
        return False
    if demo and row.get("state") in ("none", "unavailable"):
        return len(row) == 1 and (row["state"] == "unavailable" or "deck.demo" in reply["features"])
    project = reply["project_ref"]
    revision = reply["revision"]
    scope, kind = row.get("scope"), row.get("kind")
    if (not isinstance(kind, str) or kind not in _TARGETS or not isinstance(scope, dict) or scope.get("kind") != kind
            or scope.keys() != _LINK[kind] | {"kind", *_TARGETS[kind]} or not _identity(scope, kind, project)
            or not _target({k: scope[k] for k in _TARGETS[kind]}, project) or not _coverage(row.get("coverage"))
            or not _revision(row.get("after_revision")) or not _finite(row.get("after_host_seconds"))):
        return False
    fields = {"kind", "scope", "coverage", "after_revision", "after_host_seconds"}
    if demo:
        if ("deck.demo" not in reply["features"] or row.get("state") != "ok"
                or row.get("revision_changed") is not (revision != row["after_revision"])):
            return False
        fields.update(("state", "revision_changed"))
    else:
        if ("project.observe" not in reply["features"] or not _match(OBSERVATION_REF, row.get("ref"))
                or row["after_revision"] != revision):
            return False
        fields.add("ref")
        if "observe" in args:
            target = args["observe"]
            if target == "deck_point":
                deck = reply.get("context", {}).get("deck_point")
                return (row.keys() == fields and (not deck or
                        deck.get("kind") == kind and all(scope[k] == deck[k] for k in _TARGETS[kind])))
            return row.keys() == fields and all(scope.get(k) == v for k, v in target.items())
        if row.get("since") != args.get("since"):
            return False
        fields.add("since")
    item = row.get("item")
    if kind == "item" and not demo:
        if "note_edit_blockers" in row:
            reasons = row["note_edit_blockers"]
            if (not _value("item", reasons, project) or reasons.keys() - {"looped", "play_rate", "source_offset_ms"}
                    or reasons.get("looped") is False or reasons.get("play_rate") == 1
                    or reasons.get("source_offset_ms") == 0):
                return False
            fields.add("note_edit_blockers")
        if "item" in row:
            if (not isinstance(item, dict) or item.keys() - {"item_ref", "item_version", "note_snapshot", "_note_stamp"}
                    or item.get("item_ref") != scope["item_ref"] or not _match(DEFS_ID, item.get("item_version"))
                    or not re.fullmatch("m[a-f0-9]{16}", item["note_snapshot"])
                    or "_note_stamp" in item and not re.fullmatch("[a-f0-9]{32}", item["_note_stamp"])):
                return False
            fields.add("item")
        elif row.get("note_refs_unavailable") is True:
            fields.add("note_refs_unavailable")
    fields.update(("before_revision", "before_host_seconds", "changes", "change_count"))
    changes = row.get("changes")
    return (row.keys() == fields and _revision(row["before_revision"])
            and _finite(row["before_host_seconds"]) and row["before_host_seconds"] <= row["after_host_seconds"]
            and isinstance(changes, list) and _integer(row["change_count"], 0, 256)
            and len(changes) == row["change_count"] and all(_change(c, scope, project, item) for c in changes))


def valid_observations(reply, args):
    observing = "observe" in args or "since" in args
    if observing != ("observation" in reply):
        return False
    context = reply.get("context", {})
    if not observing and "deck_changes" not in context:
        return True
    if (not _match(PROJECT, reply.get("project_ref")) or not _revision(reply.get("revision"))
            or not isinstance(reply.get("features"), list)):
        return False
    try:
        return ((not observing or _report(reply["observation"], reply, args))
                and ("deck_changes" not in context or _report(context["deck_changes"], reply, args, demo=True)))
    except (ValueError, KeyError, TypeError, OverflowError):
        return False


def _clip(data, block, fields):
    """Human annotations and silent model cues share one approved playback clock."""
    if not isinstance(block, dict) or not _integer(block.get("revision"), 1):
        return False
    start, length = block.get("start_ms"), block.get("duration_ms")
    position = block.get("position")
    keys = {"position", "source", "start_ms", "duration_ms"}
    if (not _integer(start, 0, START["maximum"]) or not _integer(length, 20, 4000 if position == "pre_fx" else LOCAL_RENDER_MS)
            or position not in ("pre_fx", "master", "post_fx", "post_fader")
            or block.get("source") not in ("project", "in_mix")):
        return False
    if position in ("post_fx", "post_fader"):
        if not _bound(block.get("track_ref"), data["project_ref"]):
            return False
        keys.add("track_ref")
    if block.keys() != keys | fields | {"revision"}:
        return False
    # A rendering status can be much shorter than the eventual candidate.
    for window in (data.get("window"), data.get("scope", {}).get("render")):
        if window is not None and (not isinstance(window, dict)
                or any(k in window and window[k] != block[k] for k in keys)):
            return False
    return True


def _cue_valid(data, completed):
    cue = data["listen_cue"]
    if not isinstance(cue, dict) or not _integer(cue.get("revision"), 1):
        return False
    if cue.get("state") == "withdrawn":
        return cue.keys() == {"revision", "state"}
    fields = {"round", "state", "offset_ms", "end_offset_ms", "project_ms", "project_end_ms"}
    if cue.get("state") != "offered" or not _clip(data, cue, fields):
        return False
    start, length = cue["start_ms"], cue["duration_ms"]
    return (_integer(cue["round"], 0, completed)
            and _integer(cue["offset_ms"], 0, length-1)
            and _integer(cue["end_offset_ms"], cue["offset_ms"]+1, length)
            and _integer(cue["project_ms"]) and cue["project_ms"] == start + cue["offset_ms"]
            and _integer(cue["project_end_ms"]) and cue["project_end_ms"] == start + cue["end_offset_ms"])


def _cue_range_error():
    return dict(error="INVALID_RANGE", path=["listen_cue", "end_offset_ms"],
                next_step="Use 0 <= offset_ms < end_offset_ms <= duration_ms, measured from the start of the approved clip.")


def suggest_clip(bridge, args):
    """Offer a reference. There is no play command or path from a cue to a write."""
    project, cue = args.get("project_ref"), args.get("listen_cue")
    if (args.keys() != {"project_ref", "listen_cue"} or not _match(PROJECT, project)
            or not _CUE.is_valid(cue)):
        return {"error": "INVALID_ARGUMENTS", "path": ["listen_cue"]}
    if cue.get("withdraw"):
        suffix = "withdraw"
    else:
        if cue["offset_ms"] >= cue["end_offset_ms"]:
            return _cue_range_error()
        suffix = " ".join(str(int(cue[k])) for k in ("round", "offset_ms", "end_offset_ms"))
    expected = int(cue.get("revision", 0))
    plan, key = cue["plan_id"], cue["idempotency_key"]
    data = bridge.query(f"cue {project} {plan} {key} {expected} {suffix}")
    invalid = {"error": "INVALID_RESPONSE"}
    if not isinstance(data, dict):
        return invalid
    if "error" in data:
        if data.keys() != {"error"}:
            return invalid
        if data["error"] == "INVALID_RANGE":
            return _cue_range_error()
        if data["error"] == "BAD_QUERY":
            return {"error": "LISTEN_CUE_UNAVAILABLE"}
        return data
    if (data.keys() != {"plan_id", "project_ref", "idempotency_key", "listen_cue"}
            or data["project_ref"] != project or data["plan_id"] != plan or data["idempotency_key"] != key
            or not _cue_valid(data, ROUND["maximum"])):
        return invalid
    out = data["listen_cue"]
    if (out["revision"] != expected+1 or (out["state"] == "withdrawn") != bool(cue.get("withdraw"))
            or any(out.get(k) != cue.get(k) for k in ("round", "offset_ms", "end_offset_ms"))):
        return invalid
    return {**data, "state": out["state"]}


def _moment_list(data, completed):
    block = data["listen_moments"]
    if not _clip(data, block, {"items"}):
        return False
    start, length, items = block["start_ms"], block["duration_ms"], block["items"]
    if not isinstance(items, list) or len(items) > 16:
        return False
    last = 0
    for m in items:
        required = {"id", "round", "offset_ms", "project_ms", "clock"}
        if (not isinstance(m, dict) or not required <= m.keys()
                or m.keys() - required - {"intent", "end_offset_ms", "project_end_ms"}
                or not _integer(m["id"], last+1, block["revision"]) or not _integer(m["round"], 0, completed)
                or m["clock"] not in ("manual", "playback_elapsed_estimate")
                or not _integer(m["offset_ms"], 0, length-1) or not _integer(m["project_ms"])
                or m["project_ms"] != start + m["offset_ms"]):
            return False
        last = m["id"]
        if "end_offset_ms" in m or "project_end_ms" in m:
            if (m["clock"] != "manual" or not _integer(m.get("end_offset_ms"), m["offset_ms"]+1, length)
                    or not _integer(m.get("project_end_ms")) or m["project_end_ms"] != start + m["end_offset_ms"]):
                return False
        if "intent" in m:
            s = m["intent"]
            if not isinstance(s, str) or not 0 < len(s.encode()) <= 240 or re.search(r"[\0-\x1f\x7f]", s):
                return False
    return True


def _trials(data, completed):
    rows = data["local_trials"]
    ranges = data.get("scope", {}).get("ranges")
    if not isinstance(rows, list) or not rows or not ranges and data["state"] != "rendering":
        return False
    size = len(ranges) if ranges else None
    last = 1
    for row in rows:
        if (not isinstance(row, dict) or row.keys() != {"round", "from_round", "values"}
                or not _integer(row["round"], last+1, completed)
                or not _integer(row["from_round"], 1, row["round"]-1)):
            return False
        values = row["values"]
        if (not isinstance(values, list) or not 1 <= len(values) <= MAX_TRIAL_VARIABLES
                or size is not None and len(values) != size or not all(_finite(v) for v in values)):
            return False
        if ranges:
            for slot, value in zip(ranges, values):
                if (not slot["min"] <= value <= slot["max"]
                        or slot["unit"] in ("velocity", "velocity_delta") and value % 1):
                    return False
        size, last = len(values), row["round"]
    return True


def valid_local_status(data, key):
    if not ("listen_moments" in data or "local_trials" in data or "listen_cue" in data):
        return True
    state = data.get("state")
    number = data.get("round", 0)
    if (not _match(PROJECT, data.get("project_ref")) or not _match(PLAN, data.get("plan_id"))
            or data.get("idempotency_key") != key or not _integer(data.get("writes_performed"), 0, 0)
            or state not in ("authorized", "candidate", "rendering") or "error" in data
            or data.get("listen_once") or data.get("metrics_only") or "selected_round" in data
            or not _integer(number, 0, ROUND["maximum"]) or (state == "authorized") != (number == 0)
            or not isinstance(data.get("scope", {}), dict)):
        return False
    completed = number - (state == "rendering")
    try:
        return (("listen_moments" not in data or _moment_list(data, completed))
                and ("listen_cue" not in data or _cue_valid(data, completed))
                and ("local_trials" not in data or _trials(data, completed)))
    except (ValueError, KeyError, TypeError, OverflowError):
        return False


def without_shared_status(data):
    if not _STATUS.isdisjoint(data):
        return {k: v for k, v in data.items() if k not in _STATUS}
    return data
