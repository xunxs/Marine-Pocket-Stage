"""Check live REAPER area references. No cache, selection commands or track fallback."""
import math
import re

from marine_schema import AREA_TOKEN, DEFS, PROJECT


AREA_REF_HINT = ("Changing one area can invalidate all area_refs from its source even at the same revision. "
                 "Refresh marine_project_get context=['areas'] after a change and match source, track and bounds.")


def _finite(value):
    return type(value) in (int, float) and abs(value) < math.inf


def _track(token):
    _, key, _, guid, _ = token.split("_")
    return f"t_{key[:12]}_{guid}"


def same_area_track(token, item):
    return (isinstance(token, str) and re.fullmatch(AREA_TOKEN, token) is not None
            and isinstance(item, str) and item.startswith(_track(token) + "_"))


def area_track(token, project):
    """Recover the implicit track only from a well-formed reference in this binding.

    A track is not a substitute for the reference. The Action always receives
    the entire token and checks it against the live geometry too.
    """
    if (isinstance(project, str) and re.fullmatch(PROJECT["pattern"], project)
            and isinstance(token, str) and re.fullmatch(AREA_TOKEN, token)):
        if token.startswith("az_" + project[2:] + "_"):
            return _track(token)
    return None


def _interval(row):
    for a, b in (("start_seconds", "end_seconds"), ("start_ms", "end_ms")):
        if not _finite(row.get(a)) or not _finite(row.get(b)) or row[b] <= row[a]:
            return False
    return all(math.isclose(row[end + "_seconds"] * 1000, row[end + "_ms"], abs_tol=1e-6, rel_tol=1e-12)
               for end in ("start", "end"))


def valid_area_window(row, project):
    """An audition resolves a media area into a time span, independent of its tap."""
    track = area_track(row.get("area_ref"), project)
    return (track is not None and row.get("track_ref") == track and _interval(row)
            and type(row.get("number")) is int and row["number"] > 0 and isinstance(row.get("name"), str))


def _valid_row(row, project, origin, seen):
    if not isinstance(row, dict):
        return False
    key = row.get("area_ref")
    track = area_track(key, project)
    if not track or key.split("_")[2] != origin or key in seen:
        return False
    seen.add(key)
    master = row.get("master", False)
    kind, mode = row.get("kind"), row.get("track_mode")
    editable, number = row.get("editable"), row.get("number")
    if (type(master) is not bool or row.get("track_ref") != ("master" if master else track)
            or type(number) is not int or number < 0 or (number == 0) != master
            or not isinstance(row.get("name"), str) or type(editable) is not bool
            or kind not in ("media", "envelope") or mode not in ("normal", "free", "fixed")
            or not _interval(row) or not _finite(row.get("start_qn")) or not _finite(row.get("end_qn"))
            or row["end_qn"] <= row["start_qn"] or not _finite(row.get("top")) or not _finite(row.get("bottom"))
            or not 0 <= row["top"] < row["bottom"] <= 1
            or origin == "s" and (kind != "media" or master)
            or editable and (kind != "media" or master or mode != "normal" or row["top"] or row["bottom"] != 1
                             or row.get("reason") or row.get("folder"))):
        return False
    if kind == "media" and not master:
        count, items = row.get("item_count"), row.get("item_refs", [])
        if (type(count) is not int or count < 0 or not isinstance(items, list) or len(items) > min(count, 4)
                or not all(isinstance(item, str) and item.startswith(track + "_")
                           and re.fullmatch(DEFS["item"]["pattern"], item) for item in items)
                or len(set(items)) != len(items) or row.get("item_refs_truncated", False) is not (count > len(items))):
            return False
    return True


def valid_areas(reply):
    areas, project = reply["context"]["areas"], reply.get("project_ref")
    if (not isinstance(project, str) or not re.fullmatch(PROJECT["pattern"], project)
            or not isinstance(areas, dict) or areas.keys() != {"razor", "selection"}):
        return False
    seen = set()
    for source, origin in (("razor", "r"), ("selection", "s")):
        part = areas[source]
        if not isinstance(part, dict) or not isinstance(part.get("rows"), list):
            return False
        state, rows = part.get("state"), part["rows"]
        if state in ("limit", "unavailable", "unsupported"):
            if rows or not isinstance(part.get("reason"), str) or not part["reason"]:
                return False
        elif (state != ("ok" if rows else "none") or len(rows) > 128
              or type(part.get("total")) is not int or part["total"] != len(rows)
              or not all(_valid_row(row, project, origin, seen) for row in rows)):
            return False
    return True
