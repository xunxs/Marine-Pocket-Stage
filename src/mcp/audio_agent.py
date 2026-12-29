"""Audio-capable agent adapter and bounded listen-adjust loop.

This module deliberately contains no model SDK and no provider credential.  An
agent can use :class:`OpenAICompatibleAudioClient`, provide its own callable,
or implement the small ``analyze(wav_bytes, context)`` interface.  The MCP
host remains responsible for authorization and for rendering the audio.
"""

from __future__ import annotations

import asyncio
import base64
from contextlib import contextmanager
from dataclasses import dataclass, field
import inspect
import json
import math
import os
import re
from statistics import median
import subprocess
from time import perf_counter
from typing import Any, Callable, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class AudioAgentError(RuntimeError):
    """A provider, response, or bounded-loop error."""

    # On a monitor error, retain only this round's previously verified metrics.
    measurements: dict[str, Any] | None = None
    # Local recovery information. Never include the request key in model input.
    recovery: dict[str, Any] | None = None


def assess_rms(baseline: Sequence[float], candidate: Sequence[float], *, target_db: float,
               tolerance_db: float, hysteresis_db: float = 0, previously_met: bool = False) -> dict:
    """Compare repeated float RMS dBFS from identical windows/settings. No rendering or selection.

    The observed extrema bound every pairing in these samples, not future renders.
    Keep peak safety checks separate. Never coerce a silent (null) reading to 0 dBFS.
    """
    if not baseline or not candidate or any(type(v) not in (float, int) or not math.isfinite(v)
            for v in (*baseline, *candidate, target_db, tolerance_db, hysteresis_db)):
        raise ValueError("Finite dB readings required")
    if min(tolerance_db, hysteresis_db) < 0:
        raise ValueError("Negative tolerance or hysteresis")

    def summary(values):
        center = median(values)
        return dict(count=len(values), median_dbfs=center, mad_db=median(abs(x-center) for x in values),
                    spread_db=max(values)-min(values))

    a, b = summary(baseline), summary(candidate)
    lo, hi = min(candidate)-max(baseline), max(candidate)-min(baseline)
    margin = tolerance_db + (hysteresis_db if previously_met else 0)
    if min(len(baseline), len(candidate)) < 3:
        status = "insufficient"
    elif lo >= target_db-margin and hi <= target_db+margin:
        status = "within"
    elif hi < target_db-margin:
        status = "below"
    elif lo > target_db+margin:
        status = "above"
    else:
        status = "uncertain"
    return dict(baseline=a, candidate=b, delta_db=b["median_dbfs"]-a["median_dbfs"],
                observed_delta_db=[lo, hi], status=status)


@dataclass(frozen=True)
class Feedback:
    """One model decision for the currently heard candidate.

    ``values`` are independent slot values for this proposal. Gain deltas
    use the task baseline and normalized parameters use absolute targets.
    Values cannot add operations or widen the authorized ranges.
    """

    decision: str
    values: tuple[float, ...] = ()
    select_round: int | None = None
    confidence: float | None = None
    reason: str = ""
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise AudioAgentError("AUDIO_MODEL_INVALID_JSON")
    return result


def _invalid_constant(_):
    # The standard decoder also accepts NaN and +/-Infinity by default.
    raise AudioAgentError("AUDIO_MODEL_INVALID_JSON")


def _json_object(text: str) -> dict[str, Any]:
    """Require one complete reply. Never extract a decision from prose."""
    text = text.strip()
    if text.startswith("```"):
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        tag = lines[0].lstrip("`")
        fence = lines[0].removesuffix(tag)
        if len(lines) < 3 or tag.strip().lower() not in ("", "json") or lines[-1].strip() != fence:
            raise AudioAgentError("AUDIO_MODEL_INVALID_JSON")
        text = "\n".join(lines[1:-1])
    try:
        value = json.loads(text, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    except (ValueError, RecursionError):
        raise AudioAgentError("AUDIO_MODEL_INVALID_JSON") from None
    if not isinstance(value, dict):
        raise AudioAgentError("AUDIO_MODEL_INVALID_JSON")
    return value


def _number(value: Any, error: str) -> float:
    if type(value) in (int, float):
        try:
            if math.isfinite(value):
                return float(value)
        except OverflowError:
            pass
    raise AudioAgentError(error)


def _values(values: Any) -> tuple[float, ...]:
    if values is None:
        return ()
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes, bytearray)):
        raise AudioAgentError("AUDIO_MODEL_INVALID_VALUES")
    return tuple(_number(item, "AUDIO_MODEL_INVALID_VALUES") for item in values)


def _checked_feedback(feedback: Feedback) -> Feedback:
    """Check typed clients as well as the JSON adapters before taking action."""
    decision = feedback.decision
    if not isinstance(decision, str) or decision not in ("continue", "select", "stop"):
        raise AudioAgentError("AUDIO_MODEL_INVALID_DECISION")
    values = _values(feedback.values)
    if decision == "continue" and not values:
        raise AudioAgentError("AUDIO_MODEL_VALUE_COUNT_MISMATCH")
    choice = feedback.select_round
    if choice is not None and (type(choice) is not int or choice < 0):
        raise AudioAgentError("AUDIO_MODEL_INVALID_ROUND")
    if decision == "select" and choice is None:
        raise AudioAgentError("AUDIO_MODEL_ROUND_OUT_OF_RANGE")
    confidence = feedback.confidence
    if confidence is not None:
        confidence = _number(confidence, "AUDIO_MODEL_INVALID_CONFIDENCE")
        if not 0 <= confidence <= 1:
            raise AudioAgentError("AUDIO_MODEL_INVALID_CONFIDENCE")
    return Feedback(decision, values, choice, confidence, str(feedback.reason), feedback.raw)


def parse_feedback(value: Any) -> Feedback:
    """Validate the small provider-independent feedback contract."""
    if isinstance(value, str):
        value = _json_object(value)
    if not isinstance(value, Mapping):
        raise AudioAgentError("AUDIO_MODEL_INVALID_FEEDBACK")
    decision = value.get("decision", value.get("action"))
    if "action" in value and value["action"] != decision:
        raise AudioAgentError("AUDIO_MODEL_INVALID_DECISION")
    feedback = _checked_feedback(Feedback(
        decision=decision, values=value.get("values", value.get("next_values", ())),
        select_round=value.get("select_round"), confidence=value.get("confidence"),
        reason=value.get("reason", value.get("assessment", "")), raw=dict(value)))
    if "values" in value and "next_values" in value and _values(value["next_values"]) != feedback.values:
        raise AudioAgentError("AUDIO_MODEL_INVALID_VALUES")
    return feedback


def validate_values(values: Sequence[float], ranges: Sequence[Sequence[float]]) -> tuple[float, ...]:
    """Keep model output inside the already approved parameter slots."""
    if len(values) != len(ranges):
        raise AudioAgentError("AUDIO_MODEL_VALUE_COUNT_MISMATCH")
    checked: list[float] = []
    for value, bounds in zip(values, ranges):
        if len(bounds) != 2:
            raise AudioAgentError("AUDIO_TASK_INVALID_RANGE")
        low, high = float(bounds[0]), float(bounds[1])
        if low > high:
            low, high = high, low
        value = _number(value, "AUDIO_MODEL_INVALID_VALUES")
        if not all(map(math.isfinite, (low, high))) or value < low or value > high:
            raise AudioAgentError("AUDIO_MODEL_VALUE_OUT_OF_RANGE")
        checked.append(value)
    return tuple(checked)


SYSTEM_PROMPT = """You are an audio mixing assistant inside a reviewed REAPER task.
Listen to the current monitor WAV before deciding. A second WAV is present only
with paired_baseline (round 0 under the current monitor gain). history and earlier
index presented rounds. Previous clips may no longer be available. float contains
original sample peak and RMS in dBFS. Missing values are unknown. For level
comparisons subtract each known monitor_gain_db from that clip's measured dB
level. PCM16 is quantized. Do not infer original peak safety from PCM16.
Each slot's delta_db is relative to the task's initial before_db (rounded).
normalized values are absolute. planned lists targets without copy readbacks.
Slot min/max report host bounds. Stay inside the client's authorized_ranges,
which can be narrower or listed high to low. Do not invent operations, widen
ranges, claim to have heard an unavailable signal, or request a new permission.

Return exactly one JSON object without surrounding text. Set "decision" to
one of the following and include only the fields needed for that decision:
- "continue": give "values", one finite JSON number per slot in order, for
  another bounded candidate. Give absolute slot values for this proposal,
  independently of previous proposals.
- "select": give "select_round", the integer number of a round you already
  heard. Round 0 keeps the original.
- "stop": cancel without changes if the WAV is unusable or no choice can be made.
When remaining_rounds is 0, select or stop. You may include a brief listening
assessment in "reason" and a number from 0 to 1 in "confidence".
"""


def _check_refusal(value: Any) -> None:
    if _field(value, "type") == "refusal" or _field(value, "refusal"):
        raise AudioAgentError("AUDIO_MODEL_INVALID_RESPONSE")


def _content_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray, str)):
        parts: list[str] = []
        for item in value:
            if isinstance(item, str):
                text = item
            else:
                _check_refusal(item)
                text = _field(item, "text")
            # Dropping even one part could turn an example into an instruction.
            if not isinstance(text, str):
                raise AudioAgentError("AUDIO_MODEL_INVALID_RESPONSE")
            parts.append(text)
        return "\n".join(parts)
    return ""


class OpenAICompatibleAudioClient:
    """Provider-neutral HTTP client for audio-capable chat endpoints.

    No endpoint is assumed.  Pass ``base_url`` and ``model`` explicitly, or
    set ``MARINE_AUDIO_BASE_URL`` and ``MARINE_AUDIO_MODEL`` in the invoking
    agent's environment.  A key is optional for local endpoints.
    """

    def __init__(self, base_url: str, model: str, *, api_key: str | None = None,
                 timeout: float = 120.0, extra_headers: Mapping[str, str] | None = None,
                 paired_audio: bool = False):
        if not base_url or not model:
            raise AudioAgentError("AUDIO_CLIENT_NOT_CONFIGURED")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key or None
        self.timeout = timeout
        self.extra_headers = dict(extra_headers or {})
        self.paired_audio = paired_audio

    @classmethod
    def from_env(cls, *, timeout: float = 120.0) -> "OpenAICompatibleAudioClient":
        base_url = (os.environ.get("MARINE_AUDIO_BASE_URL") or
                    os.environ.get("AI_AUDIO_BASE_URL") or
                    os.environ.get("OPENAI_BASE_URL"))
        model = (os.environ.get("MARINE_AUDIO_MODEL") or
                 os.environ.get("AI_AUDIO_MODEL") or
                 os.environ.get("OPENAI_AUDIO_MODEL"))
        key = (os.environ.get("MARINE_AUDIO_API_KEY") or
               os.environ.get("AI_AUDIO_API_KEY") or
               os.environ.get("OPENAI_API_KEY"))
        return cls(base_url or "", model or "", api_key=key, timeout=timeout)

    def _url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    def _request_body(self, wav_bytes: bytes, context: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "model": self.model,
            "temperature": 0,
            "max_tokens": 600,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": [
                    {"type": "text", "text": json.dumps(dict(context), ensure_ascii=False, separators=(",", ":"))},
                    {"type": "input_audio", "input_audio": {
                        "data": base64.b64encode(wav_bytes).decode("ascii"), "format": "wav"
                    }},
                ]},
            ],
        }

    def analyze(self, wav_bytes: bytes, context: Mapping[str, Any], *, baseline_wav: bytes | None = None) -> Feedback:
        if not wav_bytes:
            raise AudioAgentError("AUDIO_MODEL_EMPTY_WAV")
        request_body = self._request_body(wav_bytes, context)
        if baseline_wav:
            request_body["messages"][1]["content"].append({"type": "input_audio", "input_audio": {
                "data": base64.b64encode(baseline_wav).decode("ascii"), "format": "wav"}})
        body = json.dumps(request_body, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json", **self.extra_headers}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        request = Request(self._url(), data=body, headers=headers, method="POST")
        try:
            with urlopen(request, timeout=self.timeout) as response:
                response_body = response.read()
        except HTTPError as exc:
            raise AudioAgentError(f"AUDIO_MODEL_HTTP_{exc.code}") from None
        except (URLError, TimeoutError, OSError):
            raise AudioAgentError("AUDIO_MODEL_UNREACHABLE") from None
        try:
            data = json.loads(response_body.decode("utf-8"), object_pairs_hook=_unique_object,
                              parse_constant=_invalid_constant)
            message = data["choices"][0]["message"]
            _check_refusal(message)
            text = _content_text(message["content"])
        except (KeyError, IndexError, TypeError, ValueError, RecursionError):
            raise AudioAgentError("AUDIO_MODEL_INVALID_RESPONSE") from None
        return parse_feedback(text)


class CommandAudioClient:
    """Adapter for an agent command that reads one JSON request from stdin.

    The request contains the WAV as base64, so the command never needs to know
    about REAPER or the MCP transport. It must print the same feedback JSON.
    """

    def __init__(self, command: Sequence[str], *, timeout: float = 180.0,
                 cwd: str | os.PathLike[str] | None = None):
        if not command:
            raise AudioAgentError("AUDIO_CLIENT_NOT_CONFIGURED")
        self.command = list(command)
        self.timeout = timeout
        self.cwd = os.fspath(cwd) if cwd else None

    def analyze(self, wav_bytes: bytes, context: Mapping[str, Any]) -> Feedback:
        payload = json.dumps({"context": dict(context),
                              "wav_base64": base64.b64encode(wav_bytes).decode("ascii")},
                             ensure_ascii=False)
        try:
            result = subprocess.run(self.command, input=payload, text=True, capture_output=True,
                                    timeout=self.timeout, cwd=self.cwd, check=False)
        except (OSError, subprocess.TimeoutExpired):
            raise AudioAgentError("AUDIO_MODEL_COMMAND_FAILED") from None
        if result.returncode:
            raise AudioAgentError("AUDIO_MODEL_COMMAND_FAILED")
        return parse_feedback(result.stdout)


def _field(reply: Any, name: str, default: Any = None) -> Any:
    if isinstance(reply, Mapping):
        return reply.get(name, default)
    return getattr(reply, name, default)


def _reply_data(reply: Any) -> Mapping[str, Any]:
    if isinstance(reply, Mapping) and "structuredContent" not in reply and "structured_content" not in reply:
        data = reply
    else:
        data = _field(reply, "structuredContent")
        if data is None:
            data = _field(reply, "structured_content")
    if not isinstance(data, Mapping):
        raise AudioAgentError("MCP_INVALID_AUDIO_REPLY")
    if (_field(reply, "isError") or _field(reply, "is_error")) and "error" not in data:
        return dict(data, error="MCP_INVALID_AUDIO_REPLY")
    return data


def _reply_wav(reply: Any) -> bytes:
    content = _field(reply, "content", [])
    for item in content or []:
        kind = _field(item, "type")
        if kind != "audio":
            continue
        encoded = _field(item, "data")
        mime = _field(item, "mimeType", _field(item, "mime_type", ""))
        if isinstance(encoded, str) and (not mime or mime == "audio/wav"):
            try:
                wav = base64.b64decode(encoded, validate=True)
                if wav:
                    return wav
            except (ValueError, TypeError):
                break
    raise AudioAgentError("MCP_AUDIO_CONTENT_MISSING")


async def _maybe_call(call: Callable[..., Any], name: str, **args: Any) -> Any:
    if name == "audio_listen":
        # The official SDK keeps audio blocks on the raw CallToolResult. Small
        # wrappers often expose only structuredContent, so request the raw
        # reply when the wrapper supports that optional keyword.
        try:
            inspect.signature(call).bind(name, full_reply=True, **args)
        except (TypeError, ValueError):
            pass
        else:
            args["full_reply"] = True
    # A TypeError inside the transport may come after a successful read.
    result = call(name, **args)
    if inspect.isawaitable(result):
        result = await result
    return result


_RECHECK = ("Do not replay. Query marine_changes_status with this key on the original binding, "
            "match plan_id and any selected round, then check affected objects.")
_TRANSPORT = ("HOST_BUSY", "HOST_UNAVAILABLE", "BRIDGE_BUSY", "INVALID_RESPONSE", "BINDING_CHANGED",
              "INVALID_BINDING", "NOT_BOUND")
_PENDING = ("awaiting_confirmation", "rendering", "running")


def _interrupted(code, common, data=None):
    exc = AudioAgentError(code)
    info = dict(common, task_state="unknown", next_step=_RECHECK)
    if data:
        info.update(_pick(data, ("error", "task_state", "next_step", "completed_rounds",
                                 "remaining_rounds", "next_round", "retry_after_ms")))
        state = data.get("state")
        if state in (*_PENDING, "cancelled", "expired", "partial", "rolled_back"):
            info["task_state"] = state
        elif state == "rejected" and code == "AUDIO_TASK_NOT_AUTHORIZED" and data.get("plan_id") == common["plan_id"]:
            info["task_state"] = state
        elif state in ("authorized", "candidate") and "error" not in data and data.get("plan_id") == common["plan_id"]:
            info["task_state"] = state
    exc.recovery = info
    return exc


async def _task_call(call, common, poll, wait, timeout_code, binding, **action):
    """Issue one action. After a lost reply only read by the original key."""
    query = lost = False
    terminal = "stop" in action or "select_round" in action
    while True:
        try:
            if query:
                reply = await _maybe_call(call, "changes_status", idempotency_key=common["idempotency_key"])
            else:
                reply = await _maybe_call(call, "changes_apply", **common, **action)
            data = _reply_data(reply)
        except Exception as exc:
            # Different clients raise different transport exceptions. Failure
            # to receive a reply says nothing about dispatch. Never repeat it.
            if query:
                raise _interrupted("AUDIO_TASK_UNCONFIRMED", common) from exc
            data = {"state": "unknown"}
        if not query:
            deadline = perf_counter() + wait
        expected = {**common, **binding}
        if any(k in data and data[k] != v for k, v in expected.items()):
            raise _interrupted("AUDIO_EVIDENCE_MISMATCH", common)
        binding.update(_pick(data, ("project_ref",)))
        state = data.get("state")
        uncertain = (state in (None, "unknown") and
                     data.get("error") in (*_TRANSPORT, None, "COMPLETION_UNVERIFIED", "MCP_INVALID_AUDIO_REPLY"))
        if uncertain:
            if query:
                raise _interrupted("AUDIO_TASK_UNCONFIRMED", common, data)
            lost = True
        elif query and (lost or terminal) and data.get("plan_id") != common["plan_id"]:
            raise _interrupted("AUDIO_TASK_UNCONFIRMED", common)
        elif state not in _PENDING or "error" in data:
            if state == "candidate" and "proposal" in action:
                number = action["proposal"]["round"]
                received = data.get("round", None if lost else number)
                if type(received) is not int or received != number:
                    raise _interrupted("AUDIO_EVIDENCE_MISMATCH", common)
            return data, query
        # A transport failure has no implicit retry interval. A pending host
        # reply does. Never shorten a supplied interval to fit the deadline.
        delay = 0 if uncertain else poll
        if "retry_after_ms" in data:
            hint = _number(data["retry_after_ms"], "MCP_INVALID_AUDIO_REPLY")
            delay = max(delay, hint / 1000)
        # A coarse event-loop clock can wake early. Measure both limits
        # on the same high-resolution clock and sleep only the remainder.
        now = perf_counter()
        due = now + delay
        if due >= deadline:
            raise _interrupted(timeout_code, common, data)
        while delay > 0:
            await asyncio.sleep(delay)
            now = perf_counter()
            delay = due - now
        if now >= deadline:
            raise _interrupted(timeout_code, common, data)
        query = True


def _check_finish(data, queried, common, choice, delivery):
    """Distinguish the requested decision from a previous or incompatible result."""
    state = data.get("state")
    writes = data.get("writes_performed", 1 if state == "applied" else 0)
    valid = type(writes) is int
    if choice is None:
        reason = data.get("cancel_reason", data.get("error"))
        valid = (valid and state == "cancelled" and writes == 0 and "selected_round" not in data
                 and data.get("error", "CLIENT_STOPPED") == "CLIENT_STOPPED"
                 and (reason == "CLIENT_STOPPED" or (not queried and "cancel_reason" not in data and "error" not in data)))
    else:
        # Keep distinct host failures, especially partial writes and rollback
        # details. This is never a reason to select or stop again.
        if state in ("rejected", "expired", "cancelled", "rolled_back", "partial"):
            return
        # Narrow legacy direct responses can omit plan, key or round. A
        # recovered history record must establish both the plan and choice.
        selected = data.get("selected_round", None if queried else choice)
        valid = valid and "error" not in data and type(selected) is int and selected == choice
        if state == "compared":
            valid = valid and writes == 0 and (choice == 0 or delivery != "apply_selected")
        else:
            valid = (valid and choice > 0 and delivery != "compare_only" and
                     ((state == "applied" and writes > 0) or (state == "already_satisfied" and writes == 0)))
    if not valid:
        raise _interrupted("AUDIO_TASK_UNCONFIRMED", common)


_POINT = ("position", "track_ref", "start_ms", "duration_ms", "sample_rate_hz", "channels", "pre_roll_ms")
_TARGET = ("op", "track_ref", "fx_ref", "param_ref")
_LOCAL_FIELDS = {"path", "project_file", "idempotency_key", "api_key", "password", "secret",
                 "authorization", "headers", "token", "access_token", "wav", "wav_base64"}
# Also catch roots after punctuation and directory chains embedded in
# prose. Components can contain spaces. Keep short labels (A/B/C), spaced
# separators and beats such as 1/4 or 1/8. A project suffix can abut CJK.
_LOCAL_PATH = re.compile(
    r"[a-z]:[/\\]|^[/\\]|[/\\]{2}|(?<!\w)[/\\](?=\S)"
    r"|(?<!\d)/(?:[^/\s][^/\r\n]*/){2}|\.rpp(?![a-z0-9_])", re.I
)


def _review_context(value):
    """Keep custom listening cues separate from local paths and control data."""
    if isinstance(value, Mapping):
        return {k: _review_context(v) for k, v in value.items()
                if isinstance(k, str) and k.lower() not in _LOCAL_FIELDS
                and not k.lower().endswith("_path") and not _LOCAL_PATH.search(k)}
    if isinstance(value, (list, tuple)):
        return [_review_context(v) for v in value]
    if isinstance(value, (bytes, bytearray, memoryview, os.PathLike)):
        return "[hidden]"
    if isinstance(value, str) and _LOCAL_PATH.search(value):
        return "[hidden]"
    return value


def _pick(row, keys):
    return {key: row[key] for key in keys if key in row}


def _match(expected, received):
    # Older replies may omit fields. Never join two contradictory observations.
    if (("round" in expected and "round" in received and type(received["round"]) is not int) or
            any(received[k] != v for k, v in expected.items() if k in received)):
        raise AudioAgentError("AUDIO_EVIDENCE_MISMATCH")


def _local_only(state):
    for data in ((state.get("scope") or {}).get("render"), state.get("window"), state.get("audio")):
        if data and "recipient" in data and data["recipient"] != "mcp_client":
            return True
    return False


def _slots(state, ranges):
    """Join by the authorization's slot, not the position of a change in a diff."""
    declared = (state.get("scope") or {}).get("ranges")
    if declared is None:
        declared = [{} for _ in ranges]
    if len(declared) != len(ranges):
        raise AudioAgentError("AUDIO_TASK_INVALID_RANGE")
    slots = {}
    for index, row in enumerate(declared, 1):
        if not isinstance(row, Mapping):
            row = {"min": min(row), "max": max(row)}
        n = row.get("slot", index)
        if type(n) is not int or n in slots or not 1 <= n <= len(ranges):
            raise AudioAgentError("AUDIO_TASK_INVALID_RANGE")
        slots[n] = dict(slot=n, unit=None) | _pick(row, ("min", "max", "unit", "operation_index"))
    for change in state.get("changes", []):
        descriptor = change.get("range")
        if not isinstance(descriptor, Mapping) or "slot" not in descriptor:
            continue
        slot = slots.get(descriptor["slot"])
        if slot is None or "op" in slot:
            raise AudioAgentError("AUDIO_TASK_INVALID_RANGE")
        _match({k: v for k, v in slot.items() if v is not None}, descriptor)
        slot.update(_pick(descriptor, ("min", "max", "unit", "operation_index")))
        if slot["unit"] is None:
            slot["unit"] = change.get("unit")
        _match(_pick(slot, ("unit", "operation_index")), change)
        slot.update(_pick(change, (*_TARGET, "name", "before_db", "before")))
    for n, slot in slots.items():
        bounds = ranges[n-1]
        if len(bounds) != 2:
            raise AudioAgentError("AUDIO_TASK_INVALID_RANGE")
        low, high = sorted(_number(v, "AUDIO_TASK_INVALID_RANGE") for v in bounds)
        # Lua serializes the host's range to 14 significant digits. Compare
        # that representation only for identifying the same endpoint. Keep
        # exact client limits for validate_values and the host checks its own.
        if ("min" in slot and low < slot["min"] and float(format(low, ".14g")) != slot["min"] or
                "max" in slot and high > slot["max"] and float(format(high, ".14g")) != slot["max"]):
            raise AudioAgentError("AUDIO_TASK_INVALID_RANGE")
    return [slots[i+1] for i in range(len(slots))]


def _planned(candidate, slots):
    # The trial receipt describes the plan. Only the final verified write
    # contains the live readback. An unchanged operation has no change row.
    planned = []
    for slot in slots:
        before, after = ("before_db", "after_db") if slot["unit"] == "delta_db" else ("before", "after")
        if slot.get("operation_index") in candidate.get("skipped", []):
            planned.append({after: slot.get(before), "skipped": True})
            continue
        target = _pick(slot, _TARGET)
        matches = [c for c in candidate.get("changes", []) if _pick(c, _TARGET) == target]
        change = matches[0] if target and len(matches) == 1 else {}
        _match(_pick(slot, (before, "unit", "operation_index")), change)
        planned.append({after: change[after]} if after in change else None)
    return planned


def _measurements(state, n, signal, common):
    _match(dict(common, round=n), state)
    _match(signal, (state.get("scope") or {}).get("render") or {})
    audio = state.get("audio") or {}
    _match(signal, audio)
    raw = audio.get("candidate" if n else "baseline") or {}
    return {"state": "unknown", "sample_peak_dbfs": None, "rms_dbfs": None,
            **_pick(raw, ("valid", "state", "frames", "sample_peak_dbfs", "rms_dbfs", "lr_correlation"))}


async def _monitor(call, common, n, signal, binding):
    reply = await _maybe_call(call, "audio_listen", **common, round=n)
    audio = _reply_data(reply)
    if "error" in audio:
        raise AudioAgentError(audio.get("error") or "MCP_INVALID_AUDIO_REPLY")
    _match(dict(signal, **common, **binding, round=n, recipient="mcp_client"), audio)
    fields = (*_POINT, "format", "frames", "round", "paired_round", "monitor_gain_db")
    meta = {"paired_round": None, "monitor_gain_db": None, **_pick(audio, fields)}
    pair, gain = meta["paired_round"], meta["monitor_gain_db"]
    if pair is not None and (type(pair) is not int or pair < 0 or (n and pair != n)):
        raise AudioAgentError("AUDIO_EVIDENCE_MISMATCH")
    if gain is not None and _number(gain, "MCP_INVALID_AUDIO_REPLY") > 0:
        raise AudioAgentError("MCP_INVALID_AUDIO_REPLY")
    return _reply_wav(reply), meta


async def run_listen_adjust(
    call: Callable[..., Any],
    task: Mapping[str, str],
    feedback_client: Any,
    *,
    ranges: Sequence[Sequence[float]],
    context: Mapping[str, Any] | None = None,
    max_rounds: int = 3,
    poll_seconds: float = 0.25,
    wait_seconds: float = 120.0,
    review_baseline: bool = False,
) -> dict[str, Any]:
    """Run a bounded audio feedback loop under one existing authorization.

    ``call`` is the agent's MCP ``call_tool`` wrapper. It must accept a tool
    short name such as ``audio_listen`` and return either the raw MCP result or
    its structured data. The caller decides how the initial host confirmation
    is presented. This function never approves a plan and never asks for a new
    confirmation when a proposal stays inside the original ranges.

    For zero candidates the default still collects the WAV without a review.
    Pass None as the client for measurements only, or review_baseline=True for
    one review. A client opting into paired_audio accepts baseline_wav=bytes
    alongside the current candidate when the host confirms the same pair.
    The smaller of the client and host proposal limits applies. Keep this
    client open after an interruption and inspect the exception's recovery
    details before deciding whether to continue or stop an active task.
    """
    if type(max_rounds) is not int or not 0 <= max_rounds <= 20 or type(review_baseline) is not bool:
        raise AudioAgentError("AUDIO_TASK_INVALID_ROUND_LIMIT")
    plan_id, key = task.get("plan_id"), task.get("idempotency_key")
    if not plan_id or not key:
        raise AudioAgentError("AUDIO_TASK_INVALID_ID")
    poll_seconds = _number(poll_seconds, "AUDIO_TASK_INVALID_WAIT")
    wait_seconds = _number(wait_seconds, "AUDIO_TASK_INVALID_WAIT")
    if poll_seconds <= 0 or wait_seconds < 0:
        raise AudioAgentError("AUDIO_TASK_INVALID_WAIT")
    common = {"plan_id": plan_id, "idempotency_key": key}
    binding = _pick(task, ("project_ref",))

    @contextmanager
    def checking_receipt():
        # A local evidence failure cannot tell us whether the host released
        # the task. Keep the original error and any more specific recovery.
        try:
            yield
        except AudioAgentError as exc:
            if exc.recovery is None:
                exc.recovery = dict(common, task_state="unknown", next_step=_RECHECK)
            raise

    async def request(timeout_code, **action):
        with checking_receipt():
            return await _task_call(call, common, poll_seconds, wait_seconds, timeout_code, binding, **action)

    state, _ = await request("AUDIO_CONFIRMATION_PENDING")
    if "error" in state or state.get("state") != "authorized":
        raise _interrupted("AUDIO_TASK_NOT_AUTHORIZED", common, state)
    scope = state.get("scope") or {}
    limit = scope.get("max_rounds", max_rounds)
    if type(limit) is not int or not 0 <= limit <= 20:
        raise _interrupted("AUDIO_TASK_INVALID_ROUND_LIMIT", common)
    max_rounds = min(limit, max_rounds)
    render = scope.get("render") or state.get("window") or {}
    signal = _pick(render, _POINT)
    with checking_receipt():
        baseline = _measurements(state, 0, signal, common)
        slots = _slots(state, ranges)
    signal.update(_pick(state.get("audio") or {}, ("model", *_POINT)))
    if "recipient" in render:
        signal.setdefault("pre_roll_ms", 0)
    rounds = [{"round": 0, "float": baseline}]

    async def monitor(n):
        try:
            return await _monitor(call, common, n, signal, binding)
        except Exception as exc:
            exc.measurements = _pick(rounds[n], ("round", "float"))
            exc.recovery = dict(common, task_state="unknown", next_step=_RECHECK)
            raise

    async def finish(choice):
        action = {"stop": True} if choice is None else {"select_round": choice}
        try:
            data, queried = await request("AUDIO_TASK_UNCONFIRMED", **action)
            _check_finish(data, queried, common, choice, scope.get("delivery"))
        except AudioAgentError as exc:
            exc.recovery.update(requested_round=choice, requested_action="stop" if choice is None else "select")
            raise
        return data

    metrics_only = feedback_client is None and not max_rounds and not review_baseline
    local = (_local_only(state) or signal.get("position") == "pre_fx"
             or signal.get("model") == "pre_fx_media_times_fader_sum")
    if metrics_only:
        audio_status = "metrics_only"
    elif (local or not callable(getattr(feedback_client, "analyze", None))
          or getattr(feedback_client, "supports_audio", True) is False):
        # No listening choice was made. Keep the active authorization visible
        # to the caller for queries or an explicit finish under its original key.
        return {"state": state["state"], "selected_round": None, "rounds": rounds,
                "feedback": None, "result": dict(state), "signal": signal, "slots": slots,
                "audio_status": "local_only" if local else "no_audio_client",
                "next_step": "No audio review. Keep the original client, plan and key. "
                             "Select round 0 to finish with measurements or stop to cancel."}
    else:
        wav, rounds[0]["audio"] = await monitor(0)
        signal.update(_pick(rounds[0]["audio"], _POINT))
        audio_status = "wav_only"
    selected_round = None if max_rounds or review_baseline else 0
    base_context = dict(context or {})
    base_context.pop("paired_baseline", None)
    base_context.pop("earlier", None)
    base_context.update(_pick(signal, base_context.keys()))
    base_context.update({"plan_id": plan_id, "slots": slots, "signal": signal,
                         "authorized_ranges": [list(r) for r in ranges]})
    last_feedback: Feedback | None = None

    # The budget counts proposals, not reviews. Always review the last rendered candidate.
    for heard in range(max_rounds + 1 if max_rounds or review_baseline else 0):
        prompt_context = dict(base_context)
        prompt_context.update({"round": heard, "remaining_rounds": max_rounds - heard, "history": rounds[-4:]})
        if len(rounds) > 4:
            prompt_context["earlier"] = [
                dict(_pick(row, ("round", "values", "float")),
                     audio=_pick(row["audio"], ("monitor_gain_db", "paired_round")))
                for row in rounds[:-4]]
        extra = {}
        current = rounds[-1]["audio"]
        if (heard and getattr(feedback_client, "paired_audio", False) is True
                and render.get("recipient") == "mcp_client" and current["paired_round"] == heard
                and current["monitor_gain_db"] is not None):
            # B is still the latest candidate. Re-fetch A before any next proposal.
            reference, meta = await monitor(0)
            with checking_receipt():
                _match(_pick(current, (*_POINT, "frames", "format")), meta)
            if meta["paired_round"] == heard and meta["monitor_gain_db"] == current["monitor_gain_db"]:
                prompt_context["paired_baseline"] = meta
                extra["baseline_wav"] = reference
        try:
            answer = await asyncio.to_thread(feedback_client.analyze, wav, _review_context(prompt_context), **extra)
            feedback = _checked_feedback(answer)
            if feedback.decision == "select" and feedback.select_round > heard:
                raise AudioAgentError("AUDIO_MODEL_ROUND_OUT_OF_RANGE")
            if feedback.decision == "continue":
                values = validate_values(feedback.values, ranges)
        except Exception as exc:
            # An invalid local decision abandons the loop. Preserve its error
            # even when the single stop attempt cannot be confirmed.
            try:
                await finish(None)
            except Exception:
                exc.recovery = dict(common, task_state="unknown", next_step=_RECHECK)
            else:
                exc.recovery = dict(common, task_state="cancelled", next_step="Task stopped.")
            raise
        last_feedback = feedback
        audio_status = "reviewed"
        rounds[-1]["feedback"] = {"decision": feedback.decision, "confidence": feedback.confidence,
                                  "reason": feedback.reason}
        if feedback.decision == "select":
            selected_round = feedback.select_round
            break
        if feedback.decision == "stop" or heard == max_rounds:
            break
        round_no = heard + 1
        candidate, _ = await request("AUDIO_RENDER_PENDING", proposal={"round": round_no, "values": list(values)})
        if "error" in candidate or candidate.get("state") != "candidate":
            raise _interrupted("AUDIO_CANDIDATE_UNAVAILABLE", common, candidate)
        with checking_receipt():
            measured = _measurements(candidate, round_no, signal, common)
            if _local_only(candidate):
                raise _interrupted("AUDIO_NOT_AUTHORIZED", common, candidate)
            if baseline["state"] != "unknown":
                _match(baseline, (candidate.get("audio") or {}).get("baseline") or {})
            rounds.append({"round": round_no, "float": measured,
                           "values": list(values), "planned": _planned(candidate, slots)})
        wav, rounds[-1]["audio"] = await monitor(round_no)

    result_data = await finish(selected_round)
    return {"state": result_data.get("state"), "selected_round": result_data.get("selected_round"),
            "rounds": rounds, "feedback": last_feedback.raw if last_feedback else None,
            "result": dict(result_data), "signal": signal, "slots": slots, "audio_status": audio_status}
