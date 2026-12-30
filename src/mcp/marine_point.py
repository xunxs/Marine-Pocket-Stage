"""Pocket Stage pointing. Exchange existing object references, never UI commands or text."""

import math
import re

from marine_areas import area_track
from marine_schema import POINT_FIELDS, POINT_TARGETS, PROJECT

_MAX_SAFE = 2**53 - 1
_MOMENT_FIELDS = {"id", "position_seconds", "revision", "playrate", "repeat_enabled", "age_ms", "revision_changed"}


def _match(spec, value):
    return isinstance(value, str) and re.fullmatch(spec["pattern"], value) is not None


def target_command(kind, fields, project=None):
    """The same closed vocabulary goes to the Action and comes back in its receipt."""
    if kind not in POINT_TARGETS or project is not None and not _match(PROJECT, project):
        return None
    out = []
    for key in POINT_TARGETS[kind]:
        spec, value = POINT_FIELDS[key], fields.get(key)
        if key.endswith("_channels"):
            if (not isinstance(value, list) or len(value) != 2
                    or not all(type(v) in (int, float) and 1 <= v <= 128 and v % 1 == 0 for v in value)
                    or value[0] % 2 != 1 or value[1] != value[0] + 1):
                return None
            out.append(str(int(value[0])))
        elif key == "track_refs":
            if (not isinstance(value, list) or not 1 <= len(value) <= spec["maxItems"]
                    or not all(_match(spec["items"], ref) for ref in value)
                    or len({ref.lower() for ref in value}) != len(value)):
                return None
            out.extend(value)
        elif _match(spec, value):
            out.append(value)
        else:
            return None
    prefix = project[2:14] if project else out[0][2:14]
    for ref in out:
        if ref.startswith("t_") and ref[2:14] != prefix:
            return None
        if ref.startswith(("mk_", "rg_", "az_")) and (not project or ref[3:35] != project[2:]):
            return None
    if kind == "send" and out[0].lower() == out[1].lower():
        return None
    return " ".join([kind, *out])


def _identity(kind, row):
    """Compare the objects independently of list order and selection qualifiers."""
    if kind in ("track", "tracks"):
        refs = [row["track_ref"]] if kind == "track" else row["track_refs"]
        return "tracks", frozenset(ref.lower() for ref in refs)
    if kind in ("fx", "param"):
        index = int(row["param_ref"][1:].split("_")[0]) if kind == "param" else None
        return kind, row["fx_ref"].lower(), index
    if kind == "area":
        return kind, row["area_ref"]
    if kind in ("marker", "region"):
        return kind, row[kind + "_ref"].rsplit("_", 2)[0]
    return (kind, row["source_ref"].lower(), row["destination_ref"].lower(),
            row["source_channels"][0], row["destination_channels"][0])


def _finite(v):
    return type(v) is int and abs(v) <= _MAX_SAFE or type(v) is float and math.isfinite(v)


def _revision(value):
    return (isinstance(value, str) and re.fullmatch(r"r(?:0|[1-9][0-9]{0,9})", value) is not None
            and int(value[1:]) <= 2147483647)


def _valid_object(row, project):
    if not isinstance(row, dict) or row.get("state") != "ok":
        return False
    kind = row.get("kind")
    if not isinstance(kind, str) or not target_command(kind, row, project):
        return False
    keys = {"kind", "state", *POINT_TARGETS[kind]}
    roles = ("source", "destination") if kind == "send" else ("track",) if kind in ("track", "fx", "param", "area") else ()
    for role in roles:
        keys.update((role + "_number", role + "_name"))
        n = row.get(role + "_number", 1)
        if not _finite(n) or n < 1 or n % 1 or not isinstance(row.get(role + "_name", ""), str):
            return False
    if kind in ("fx", "param"):
        keys.update(("track_ref", "parent_fx_ref", "fx_name", "fx_position", "fx_slots"))
        if row.get("track_ref") != row["fx_ref"].split("_fx_")[0]:
            return False
        parent = row.get("parent_fx_ref")
        if "parent_fx_ref" in row and not (_match(POINT_FIELDS["fx_ref"], parent)
                                          and parent.startswith(row["track_ref"] + "_fx_")
                                          and parent.lower() != row["fx_ref"].lower()):
            return False
        pos = row.get("fx_position", 1)
        if not isinstance(row.get("fx_name", ""), str) or not _finite(pos) or not 1 <= pos <= 512 or pos % 1:
            return False
        if "fx_slots" in row:
            slots = row["fx_slots"]
            if (not isinstance(slots, str) or "fx_position" not in row
                    or not re.fullmatch(r"[1-9][0-9]{0,2}(?:\.[1-9][0-9]{0,2})*", slots)
                    or any(int(i) > 512 for i in slots.split(".")) or int(slots.rsplit(".", 1)[-1]) != pos):
                return False
        if kind == "param":
            keys.update(("index", "param_name"))
            if (type(row.get("index")) is not int or row["index"] != int(row["param_ref"][1:].split("_")[0])
                    or not isinstance(row.get("param_name", ""), str)):
                return False
    if kind == "area":
        keys.update(("track_ref", "start_ms", "end_ms"))
        if (row.get("track_ref") != area_track(row["area_ref"], project)
                or not _finite(row.get("start_ms")) or not _finite(row.get("end_ms"))
                or row["start_ms"] >= row["end_ms"]):
            return False
    if kind in ("marker", "region"):
        keys.update(("name", "number", "start_ms"))
        if kind == "region":
            keys.add("end_ms")
        if (not isinstance(row.get("name", ""), str) or type(row.get("number", 0)) is not int
                or not _finite(row.get("start_ms", 0)) or not _finite(row.get("end_ms", 0))
                or "end_ms" in row and ("start_ms" not in row or row["end_ms"] < row["start_ms"])):
            return False
    return row.keys() <= keys


def valid_point(row, project):
    if not isinstance(row, dict) or not _match(PROJECT, project):
        return False
    if row.get("state") != "ok":
        return set(row) == {"state"} and row["state"] in ("none", "unavailable", "stale", "ambiguous", "unsupported")
    if "reference" not in row:
        return _valid_object(row, project)
    target = row.copy()
    reference = target.pop("reference")
    return (_valid_object(target, project) and _valid_object(reference, project)
            and _identity(target["kind"], target) != _identity(reference["kind"], reference))


def _valid_moments(value, revision):
    if not isinstance(value, dict) or value.keys() != {"state", "dropped", "rows"}:
        return False
    rows, dropped = value["rows"], value["dropped"]
    if not isinstance(rows, list) or len(rows) > 16 or type(dropped) is not int or not 0 <= dropped <= _MAX_SAFE:
        return False
    if not rows:
        return value["state"] in ("none", "unavailable") and not dropped
    last_id, last_age = 0, _MAX_SAFE
    for row in rows:
        if not isinstance(row, dict) or row.keys() != _MOMENT_FIELDS:
            return False
        pos, rate = row["position_seconds"], row["playrate"]
        if (type(row["id"]) is not int or not last_id < row["id"] <= _MAX_SAFE
                or type(row["age_ms"]) is not int or not 0 <= row["age_ms"] <= last_age
                or not _finite(pos) or abs(pos) > _MAX_SAFE / 1e6 or not _finite(rate) or not 0 < rate <= _MAX_SAFE / 1e6
                or type(row["repeat_enabled"]) is not bool or not _revision(row["revision"])
                or row["revision_changed"] is not (row["revision"] != revision)):
            return False
        last_id, last_age = row["id"], row["age_ms"]
    return value["state"] == "ok"


def valid_deck_context(reply):
    context, project, revision = reply["context"], reply.get("project_ref"), reply.get("revision")
    if not _match(PROJECT, project) or not _revision(revision):
        return False
    features = reply["features"]
    if "deck_point" in context:
        point = context["deck_point"]
        if (not valid_point(point, project) or "reference" in point and "deck.pair" not in features
                or point["state"] != "unavailable" and "deck.point" not in features):
            return False
    if "deck_moments" in context:
        moments = context["deck_moments"]
        if (not _valid_moments(moments, revision)
                or moments["state"] != "unavailable" and "deck.moments" not in features):
            return False
    return True


def point_at(bridge, args):
    project = args.get("project_ref")
    targets = [{k: v for k, v in args.items() if k not in ("project_ref", "reference")}]
    if "reference" in args:
        targets.append(args["reference"])
    encoded, identities = [], []
    for i, fields in enumerate(targets):
        keys = fields.keys() if isinstance(fields, dict) else set()
        kind = next((k for k, names in POINT_TARGETS.items() if keys == set(names)), None)
        target = target_command(kind, fields, project) if _match(PROJECT, project) else None
        if not target:
            reason = "Use one target with references from this project binding."
            if kind == "send":
                reason += " Use different tracks and odd/even stereo pairs, e.g. [1,2] to [3,4]."
            return {"error": "INVALID_ARGUMENTS", "path": ["reference"] if i else [], "reason": reason}
        identity = _identity(kind, fields)
        if identity in identities:
            return {"error": "INVALID_ARGUMENTS", "path": ["reference"], "reason": "Use a distinct reference."}
        encoded.append(target)
        identities.append(identity)
    pair = len(targets) == 2
    reply = bridge.query(("point pair " if pair else "point ") + " with ".join(encoded), project)
    if not isinstance(reply, dict) or "error" in reply and ("deck_point" in reply or "context" in reply):
        return {"error": "INVALID_RESPONSE"}
    if reply.get("error") == "BAD_QUERY":
        return {"error": "DECK_POINT_UNSUPPORTED"}
    if "error" in reply:
        return reply
    row = reply.get("deck_point")
    if (reply.keys() - {"project_ref", "revision", "sampled_at_host_seconds", "deck_point"}
            or reply.get("project_ref") != project or not _revision(reply.get("revision"))
            or not _finite(reply.get("sampled_at_host_seconds", 0)) or not valid_point(row, project)):
        return {"error": "INVALID_RESPONSE"}
    if row["state"] != "ok":
        state = row["state"] if row["state"] != "none" else "unavailable"
        return {"error": "DECK_POINT_" + state.upper()}
    if pair != ("reference" in row):
        return {"error": "INVALID_RESPONSE"}
    for i, fields in enumerate(targets):
        received = row["reference"] if i else row
        if {key: received[key] for key in POINT_TARGETS[received["kind"]]} != fields:
            return {"error": "INVALID_RESPONSE"}
    # Receipt of a suggestion, not a claim that the human saw, approved or selected it.
    return {**reply, "state": "offered"}
