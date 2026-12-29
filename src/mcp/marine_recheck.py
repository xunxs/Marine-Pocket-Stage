"""Compare per-plan execution history with fresh, read-only checks in this binding."""
import hashlib
import re

from marine_schema import RENAMES


def _batch_outcomes(data, count):
    """Preserve request indices. A physical write step is not an operation."""
    indices = set(range(1, count+1))
    state, writes = data.get("state"), data.get("writes_performed")
    skipped = set(data.get("skipped", []))
    if (not skipped <= indices or len(skipped) != len(data.get("skipped", []))
            or data.get("operations_requested", count) != count):
        return {"unknown": sorted(indices)}
    groups = {}
    if state == "applied" and type(writes) is int and writes == count-len(skipped) and "error" not in data:
        groups = {"applied": indices-skipped, "skipped": skipped}
    elif state == "already_satisfied" and not writes:
        groups = {"skipped": indices}
    elif state in ("not_submitted", "rejected", "expired", "cancelled") and writes == 0:
        groups = {"not_executed": indices}
    elif state in ("partial", "rolled_back"):
        journal = data.get("journal_operations", [])
        restored, remaining = (set(data.get(k, [])) for k in ("restored_steps", "remaining_steps"))
        if (journal and len(journal) == data.get("write_steps") and set(journal) <= indices-skipped and
                len(set(journal)) == writes and bool(remaining) == (state == "partial") and
                not restored & remaining and restored | remaining == set(range(1, len(journal)+1))):
            residual = {journal[i-1] for i in remaining}
            groups = {"remaining": residual, "restored": set(journal)-residual,
                      "not_executed": indices-skipped-set(journal), "skipped": skipped}
    if not groups:
        groups = {"unknown": indices}
    return {k: sorted(v) for k, v in groups.items() if v}


def _readback_rows(image, row, operation, offset, limit):
    """Accept only fresh checks of verified results, never an intermediate or missing write."""
    eligible = {i for state in ("applied", "restored", "skipped") for i in row["outcomes"].get(state, [])}
    checks = {}
    if not isinstance(image.get("checks"), list):
        return {}
    for item in image["checks"]:
        if not isinstance(item, dict):
            return {}
        index, state = item.get("operation_index"), item.get("state")
        if (type(index) is not int or index not in eligible or index in checks or
                item.get("op") not in ("envelope.write", "envelope.clear", "item.edit_notes")):
            return {}
        if state == "unknown" and item.get("reason"):
            checks[index] = item.copy()
            continue
        count = item.get("difference_count")
        if (type(count) is not int or count < 0 or state != ("different" if count else "match")
                or (index == operation) != ("differences" in item)):
            return {}
        if index == operation:
            if not isinstance(item["differences"], list):
                return {}
            size = len(item["differences"])
            if (size != min(limit, count-offset) or item.get("next_offset") !=
                    (offset+size if offset+size < count else None) or
                    ("next_offset" in item and not re.fullmatch(r"i[0-9a-f]{16}", item.get("page_version", "")))):
                return {}
        checks[index] = item.copy()
    return checks


def recheck_batches(bridge, args):
    """A bounded set of read-only lookups. Never wait on, submit or retry a plan."""
    batches, expand = args["batches"], args.get("differences")
    if (not 1 <= len(batches) <= 16 or len({b["plan_id"] for b in batches}) != len(batches)
            or "idempotency_key" in args or "wait_ms" in args or expand and expand["batch"] > len(batches)):
        return {"error": "BAD_TARGETS"}
    output = []
    project = revision = None
    changed = False
    for number, batch in enumerate(batches, 1):
        plan = batch["plan_id"]
        key = "k"+batch["idempotency_key"] if "idempotency_key" in batch else "-"
        detail = expand if expand and expand["batch"] == number else {}
        operation, limit = int(detail.get("operation", 0)), int(detail.get("limit", 16))

        def cursor(stamp, pos):
            tag = hashlib.sha256(f"{plan} {key} {operation} {stamp} {pos}".encode()).hexdigest()[:16]
            return f"{stamp}_{pos}_{tag}"

        version, offset = "-", 0
        if "cursor" in detail:
            version, index, _ = detail["cursor"].split("_")
            offset = int(index)
            if not offset or detail["cursor"] != cursor(version, offset):
                return {"error": "STALE_CURSOR"}
        data = bridge.query(f"recheck {plan} {key} {operation} {offset} {limit} {version}")
        ref, count = data.get("project_ref"), data.get("_requested", data.get("operations_requested"))
        if project and ref and ref != project or data.get("error") in ("PROJECT_CHANGED", "BINDING_CHANGED"):
            changed = True
        if (data.get("plan_id") != plan or data.get("idempotency_key") != batch.get("idempotency_key")
                or not ref or project and ref != project or type(count) is not int or not 0 <= count <= RENAMES):
            output.append(dict(batch, state="unknown", reason=data.get("error", "RECEIPT_MISMATCH")))
            continue
        project = ref
        row = {k: data[k] for k in ("state", "error", "operations_requested", "writes_performed", "write_steps",
               "failed_step", "operation_index", "restored_steps", "remaining_steps", "journal_operations",
               "undo_label", "selected_round", "files_created") if k in data}
        row.update(batch, operations_requested=count, outcomes=_batch_outcomes(data, count), checks=[])
        output.append(row)
        current = data.get("_check") if isinstance(data.get("_check"), dict) else {}
        checks = {}
        if current.get("error") in ("SNAPSHOT_CHANGED", "PROJECT_CHANGED"):
            changed = True
        if current.get("project_ref") == ref and current.get("revision") and "error" not in current:
            row["checked_revision"] = current["revision"]
            if revision and revision != current["revision"]:
                changed = True
            revision = current["revision"]
            checks = _readback_rows(current, row, operation, offset, limit)
        if detail and operation > count:
            return {"error": "BAD_TARGETS"}
        for index in range(1, count+1):
            check = checks.get(index)
            if not check:
                check = dict(operation_index=index, state="unknown",
                             reason=current.get("error", "NO_VERIFIED_READBACK"))
            if "next_offset" in check:
                check["next_cursor"] = cursor(check.pop("page_version"), check.pop("next_offset"))
            row["checks"].append(check)
    counts = {}
    for row in output:
        for check in row.get("checks", []):
            if changed and check["state"] != "unknown":
                index = check["operation_index"]
                check.clear()
                check.update(operation_index=index, state="unknown", reason="SNAPSHOT_CHANGED")
            state = check["state"]
            counts[state] = counts.get(state, 0)+1
    result = {"batches": output, "check_counts": counts}
    unknown = [i for i, row in enumerate(output, 1) if row.get("state") == "unknown"]
    if unknown:
        result["unknown_batches"] = unknown
    return result
