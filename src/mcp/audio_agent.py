"""Audio-capable agent adapter and bounded listen-adjust loop.

This module deliberately contains no model SDK and no provider credential.  An
agent can use :class:`OpenAICompatibleAudioClient`, provide its own callable,
or implement the small ``analyze(wav_bytes, context)`` interface.  The MCP
host remains responsible for authorization and for rendering the audio.
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field
import inspect
import json
import os
import subprocess
from typing import Any, Callable, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class AudioAgentError(RuntimeError):
    """A provider, response, or bounded-loop error."""


@dataclass(frozen=True)
class Feedback:
    """One model decision for the currently heard candidate.

    ``values`` are absolute values in the slots declared by the task.  They
    are never interpreted as new operations and never widen the authorized
    ranges.
    """

    decision: str
    values: tuple[float, ...] = ()
    select_round: int | None = None
    confidence: float | None = None
    reason: str = ""
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)


def _json_object(text: str) -> dict[str, Any]:
    """Extract the first JSON object from a provider's text response."""
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].lstrip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise AudioAgentError("AUDIO_MODEL_INVALID_JSON") from None
        try:
            value = json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            raise AudioAgentError("AUDIO_MODEL_INVALID_JSON") from None
    if not isinstance(value, dict):
        raise AudioAgentError("AUDIO_MODEL_INVALID_JSON")
    return value


def parse_feedback(value: Any) -> Feedback:
    """Validate the small provider-independent feedback contract."""
    if isinstance(value, str):
        value = _json_object(value)
    if not isinstance(value, Mapping):
        raise AudioAgentError("AUDIO_MODEL_INVALID_FEEDBACK")
    decision = value.get("decision", value.get("action"))
    if decision not in {"continue", "select", "stop"}:
        raise AudioAgentError("AUDIO_MODEL_INVALID_DECISION")
    raw_values = value.get("values", value.get("next_values", []))
    if raw_values is None:
        raw_values = []
    if not isinstance(raw_values, Sequence) or isinstance(raw_values, (str, bytes, bytearray)):
        raise AudioAgentError("AUDIO_MODEL_INVALID_VALUES")
    try:
        values = tuple(float(item) for item in raw_values)
    except (TypeError, ValueError):
        raise AudioAgentError("AUDIO_MODEL_INVALID_VALUES") from None
    select_round = value.get("select_round")
    if select_round is not None:
        if isinstance(select_round, bool) or not isinstance(select_round, int) or select_round < 0:
            raise AudioAgentError("AUDIO_MODEL_INVALID_ROUND")
    confidence = value.get("confidence")
    if confidence is not None:
        try:
            confidence = float(confidence)
        except (TypeError, ValueError):
            raise AudioAgentError("AUDIO_MODEL_INVALID_CONFIDENCE") from None
        if not 0 <= confidence <= 1:
            raise AudioAgentError("AUDIO_MODEL_INVALID_CONFIDENCE")
    reason = value.get("reason", value.get("assessment", ""))
    if not isinstance(reason, str):
        reason = str(reason)
    return Feedback(decision, values, select_round, confidence, reason, dict(value))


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
        value = float(value)
        if value < low or value > high:
            raise AudioAgentError("AUDIO_MODEL_VALUE_OUT_OF_RANGE")
        checked.append(value)
    return tuple(checked)


SYSTEM_PROMPT = """You are an audio mixing assistant inside a reviewed REAPER task.
The attached WAV is the exact rendered signal at the stated position. Listen to
it before deciding. The task already authorizes only the listed parameter
slots and ranges. Do not invent operations, widen ranges, claim to have heard
an unavailable signal, or request a new permission.

Return exactly one JSON object with this shape:
{"decision":"continue|select|stop","values":[number,...],
 "select_round":0,"confidence":0.0,"reason":"brief listening assessment"}

Use "continue" when another bounded candidate should be rendered. Values are
absolute values for the slots, not deltas. Use "select" when a previously
rendered round is the best one and set select_round. Use "stop" when the
current result is good enough or the WAV is unusable. Keep the reason short.
"""


def _content_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray, str)):
        parts: list[str] = []
        for item in value:
            if isinstance(item, Mapping):
                text = item.get("text")
            else:
                text = getattr(item, "text", None)
            if isinstance(text, str):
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
                 timeout: float = 120.0, extra_headers: Mapping[str, str] | None = None):
        if not base_url or not model:
            raise AudioAgentError("AUDIO_CLIENT_NOT_CONFIGURED")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key or None
        self.timeout = timeout
        self.extra_headers = dict(extra_headers or {})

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
                    {"type": "text", "text": json.dumps(dict(context), ensure_ascii=False)},
                    {"type": "input_audio", "input_audio": {
                        "data": base64.b64encode(wav_bytes).decode("ascii"), "format": "wav"
                    }},
                ]},
            ],
        }

    def analyze(self, wav_bytes: bytes, context: Mapping[str, Any]) -> Feedback:
        if not wav_bytes:
            raise AudioAgentError("AUDIO_MODEL_EMPTY_WAV")
        body = json.dumps(self._request_body(wav_bytes, context), ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json", **self.extra_headers}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        request = Request(self._url(), data=body, headers=headers, method="POST")
        try:
            with urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise AudioAgentError(f"AUDIO_MODEL_HTTP_{exc.code}") from None
        except (URLError, TimeoutError, OSError):
            raise AudioAgentError("AUDIO_MODEL_UNREACHABLE") from None
        try:
            text = _content_text(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError):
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
    data = _field(reply, "structuredContent")
    if data is None:
        data = _field(reply, "structured_content")
    if not isinstance(data, Mapping):
        raise AudioAgentError("MCP_INVALID_AUDIO_REPLY")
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
                return base64.b64decode(encoded, validate=True)
            except (ValueError, TypeError):
                break
    raise AudioAgentError("MCP_AUDIO_CONTENT_MISSING")


async def _maybe_call(call: Callable[..., Any], name: str, **args: Any) -> Any:
    if name == "audio_listen":
        # The official SDK keeps audio blocks on the raw CallToolResult. Small
        # wrappers often expose only structuredContent, so request the raw
        # reply when the wrapper supports that optional keyword.
        try:
            result = call(name, full_reply=True, **args)
        except TypeError:
            result = call(name, **args)
    else:
        result = call(name, **args)
    if inspect.isawaitable(result):
        result = await result
    return result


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
) -> dict[str, Any]:
    """Run a bounded audio feedback loop under one existing authorization.

    ``call`` is the agent's MCP ``call_tool`` wrapper. It must accept a tool
    short name such as ``audio_listen`` and return either the raw MCP result or
    its structured data. The caller decides how the initial host confirmation
    is presented. This function never approves a plan and never asks for a new
    confirmation when a proposal stays inside the original ranges.
    """
    if max_rounds < 0 or max_rounds > 20:
        raise AudioAgentError("AUDIO_TASK_INVALID_ROUND_LIMIT")
    plan_id, key = task.get("plan_id"), task.get("idempotency_key")
    if not plan_id or not key:
        raise AudioAgentError("AUDIO_TASK_INVALID_ID")
    common = {"plan_id": plan_id, "idempotency_key": key}
    result = await _maybe_call(call, "changes_apply", **common)
    state = _reply_data(result) if _field(result, "structuredContent") is not None else result
    deadline = asyncio.get_running_loop().time() + wait_seconds
    while isinstance(state, Mapping) and state.get("state") in {"awaiting_confirmation", "rendering"}:
        if asyncio.get_running_loop().time() >= deadline:
            raise AudioAgentError("AUDIO_CONFIRMATION_PENDING")
        await asyncio.sleep(poll_seconds)
        result = await _maybe_call(call, "changes_status", idempotency_key=key)
        state = _reply_data(result) if _field(result, "structuredContent") is not None else result
    if not isinstance(state, Mapping) or state.get("state") != "authorized":
        raise AudioAgentError("AUDIO_TASK_NOT_AUTHORIZED")

    reply = await _maybe_call(call, "audio_listen", **common, round=0)
    wav = _reply_wav(reply)
    audio = _reply_data(reply)
    rounds: list[dict[str, Any]] = [{"round": 0, "audio": dict(audio)}]
    selected_round = 0
    base_context = dict(context or {})
    base_context.update({"plan_id": plan_id, "round": 0, "authorized_ranges": [list(r) for r in ranges]})
    last_feedback: Feedback | None = None

    for round_no in range(1, max_rounds + 1):
        prompt_context = dict(base_context)
        prompt_context.update({"round": round_no - 1, "history": rounds[-4:]})
        feedback = await asyncio.to_thread(feedback_client.analyze, wav, prompt_context)
        last_feedback = feedback
        if feedback.decision in {"stop", "select"}:
            if feedback.select_round is not None:
                if feedback.select_round < 0 or feedback.select_round > selected_round:
                    raise AudioAgentError("AUDIO_MODEL_ROUND_OUT_OF_RANGE")
                selected_round = feedback.select_round
            break
        values = validate_values(feedback.values, ranges)
        proposal = await _maybe_call(call, "changes_apply", **common,
                                     proposal={"round": round_no, "values": list(values)})
        candidate = _reply_data(proposal) if _field(proposal, "structuredContent") is not None else proposal
        deadline = asyncio.get_running_loop().time() + wait_seconds
        while isinstance(candidate, Mapping) and candidate.get("state") == "rendering":
            if asyncio.get_running_loop().time() >= deadline:
                raise AudioAgentError("AUDIO_RENDER_PENDING")
            await asyncio.sleep(poll_seconds)
            status = await _maybe_call(call, "changes_status", idempotency_key=key)
            candidate = _reply_data(status) if _field(status, "structuredContent") is not None else status
        if not isinstance(candidate, Mapping) or candidate.get("state") != "candidate":
            raise AudioAgentError("AUDIO_CANDIDATE_UNAVAILABLE")
        selected_round = round_no
        reply = await _maybe_call(call, "audio_listen", **common, round=round_no)
        wav = _reply_wav(reply)
        audio = _reply_data(reply)
        rounds.append({"round": round_no, "audio": dict(audio), "values": list(values),
                       "feedback": {"decision": feedback.decision, "confidence": feedback.confidence,
                                    "reason": feedback.reason}})

    done = await _maybe_call(call, "changes_apply", **common, select_round=selected_round)
    result_data = _reply_data(done) if _field(done, "structuredContent") is not None else done
    return {"state": result_data.get("state"), "selected_round": selected_round,
            "rounds": rounds, "feedback": last_feedback.raw if last_feedback else None,
            "result": dict(result_data)}
