"""Pocket Stage pointing. Exchange existing object references, never UI commands or text."""

import re

from marine_schema import POINT_FIELDS, POINT_TARGETS, PROJECT


def _match(spec, value):
    return isinstance(value, str) and re.fullmatch(spec["pattern"], value) is not None


def _target(kind, fields, project):
    """The same closed vocabulary goes to the Action and comes back in its receipt."""
    if kind not in POINT_TARGETS or not _match(PROJECT, project):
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
                    or not all(_match(spec["items"], ref) for ref in value) or len(set(value)) != len(value)):
                return None
            out.extend(value)
        elif _match(spec, value):
            out.append(value)
        else:
            return None
    for ref in out:
        if ref.startswith("t_") and ref[2:14] != project[2:14]:
            return None
        if ref.startswith(("mk_", "rg_")) and ref[3:35] != project[2:]:
            return None
    return " ".join([kind, *out])


def valid_point(row, project):
    if not isinstance(row, dict):
        return False
    if row.get("state") != "ok":
        return set(row) == {"state"} and row["state"] in ("none", "unavailable", "stale", "ambiguous", "unsupported")
    kind = row.get("kind")
    if not isinstance(kind, str) or not _target(kind, row, project):
        return False
    keys = set(POINT_TARGETS[kind])
    if kind in ("fx", "param"):
        keys.add("track_ref")
        if row.get("track_ref") != row["fx_ref"].split("_fx_")[0]:
            return False
        parent = row.get("parent_fx_ref")
        if parent is not None and not (_match(POINT_FIELDS["fx_ref"], parent)
                                       and parent.startswith(row["track_ref"] + "_fx_") and parent != row["fx_ref"]):
            return False
        if kind == "param" and (type(row.get("index")) is not int or row["index"] != int(row["param_ref"][1:].split("_")[0])):
            return False
    return row.keys() & POINT_FIELDS.keys() == keys


def point_at(bridge, args):
    project = args.get("project_ref")
    keys = args.keys() - {"project_ref"}
    kind = next((k for k, names in POINT_TARGETS.items() if keys == set(names)), None)
    target = _target(kind, args, project)
    if not target:
        reason = "Use one target with references from this project binding."
        if kind == "send":
            reason += " Use odd/even stereo pairs, e.g. [1,2] to [3,4]."
        return {"error": "INVALID_ARGUMENTS", "reason": reason}
    reply = bridge.query("point " + target, project)
    if reply.get("error") == "BAD_QUERY":
        return {"error": "DECK_POINT_UNSUPPORTED"}
    if "error" in reply:
        return reply
    row = reply.get("deck_point")
    if (reply.get("project_ref") != project or not isinstance(reply.get("revision"), str)
            or not valid_point(row, project)):
        return {"error": "INVALID_RESPONSE"}
    if row["state"] != "ok":
        state = row["state"] if row["state"] != "none" else "unavailable"
        return {"error": "DECK_POINT_" + state.upper()}
    if row["kind"] != kind or any(row.get(k) != args[k] for k in keys):
        return {"error": "INVALID_RESPONSE"}
    # Receipt of a suggestion, not a claim that the human saw, approved or selected it.
    return {**reply, "state": "offered"}
