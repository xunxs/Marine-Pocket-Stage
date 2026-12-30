"""Small stdio client for an installed profile or isolated lab. No network or API key."""
from collections.abc import Mapping
from contextlib import asynccontextmanager, contextmanager
import argparse
import array
import base64
import io
import math
import wave
import asyncio
import json
from pathlib import Path
import sys
from typing import NamedTuple
import uuid

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from setup_client import HERE, PROFILE, PYTHON, launch


@asynccontextmanager
async def connect(profile=None, *, show_version=False):
    """Standard local MCP session for agents without native tool registration."""
    if profile is None:
        if HERE.name != "MarineMCP" or HERE.parent.name != "Scripts" or not PYTHON.is_file():
            raise RuntimeError("Run installed Setup_MCP.cmd first or pass an explicit REAPER profile")
        profile = PROFILE
    profile = Path(profile).resolve(strict=True)
    installed = profile == PROFILE and HERE.name == "MarineMCP"
    server = HERE / "server.py"
    entry = launch(profile, PYTHON if installed else sys.executable, server)
    if installed:
        path = HERE / "client.json"
        try:
            configured = json.loads(path.read_text("utf8"))["mcpServers"]["marine"]
        except (OSError, ValueError, KeyError, TypeError):
            configured = None
        legacy = launch(profile, PYTHON, server, on_demand=False)
        if configured == legacy:
            entry = legacy
        elif configured != entry:
            raise RuntimeError("Missing or stale client.json. Re-run Setup_MCP.cmd in this profile.")
    async with stdio_client(StdioServerParameters(**entry)) as streams, ClientSession(*streams) as client:
        info = await client.initialize()
        if show_version:
            print("MARINE MCP", info.serverInfo.version, "· protocol", info.protocolVersion)
            mode = "按需 / on_demand" if "--on-demand" in entry["args"] else "完整 / full"
            print("本次检查的目录模式", mode, "· 客户端实际模式见 marine_project_get(full=true) 的 catalog_mode。")
        yield client


_PROJECT_HINT = ('Use the whole result of p = await read(client, "marine_project_get"). '
                 'Replace p["project_ref"] with p for read, pages or audition '
                 'so both project_ref and revision are available.')


def _check_project(project):
    if not isinstance(project, Mapping) or not all(
        isinstance(value, str) and value.strip() for value in (project.get("project_ref"), project.get("revision"))
    ):
        raise ValueError(_PROJECT_HINT)


def _result(reply):
    data = reply.structuredContent
    if reply.isError or not data or "error" in data:
        raise RuntimeError(data or reply.content or "INVALID_RESPONSE")
    return data


async def read(client, name, project=None, **args):
    """Read project facts or pass that result to check a related query's revision.

    Return structuredContent intact, including per-item failures. Tool errors
    raise RuntimeError with the original diagnostic.
    """
    if name.startswith("marine_changes_") or name in ("marine_audio_listen", "marine_deck_point"):
        raise ValueError("Use a project data query with the marine_project_get result")
    if "project_ref" in args or "revision" in args:
        raise ValueError("Omit project_ref= and revision=. " + _PROJECT_HINT)
    if name != "marine_project_get" or project is not None:
        _check_project(project)
    if name != "marine_project_get":
        args = dict(project_ref=project["project_ref"], **args)
    data = _result(await client.call_tool(name, args))
    # Compact replies omit an unchanged project_ref. A valid cursor can span edits.
    ref = data.get("project_ref", None if args.get("full") else args.get("project_ref"))
    revision = data.get("revision")
    if not isinstance(ref, str) or not ref or not isinstance(revision, str) or not revision:
        raise RuntimeError("INVALID_RESPONSE")
    if project is not None:
        if ref != project["project_ref"]:
            raise RuntimeError("PROJECT_CHANGED")
        if revision != project["revision"]:
            raise RuntimeError("SNAPSHOT_CHANGED")
    return data


async def pages(client, name, project=None, **args):
    """Yield intact pages on demand in the caller's session. No prefetch or retry."""
    seen = set()
    while True:
        page = await read(client, name, project, **args)
        if "next_cursor" not in page:
            yield page
            return
        seen.add(args.get("cursor"))
        cursor = page["next_cursor"]
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            raise RuntimeError("INVALID_RESPONSE", "Invalid or repeated next_cursor")
        args["cursor"] = cursor
        yield page


class Clip(NamedTuple):
    info: dict
    wav: bytes


def _window(render):
    return tuple(render.get(k) for k in ("position", "track_ref", "start_ms", "duration_ms", "source")) + (
        render.get("pre_roll_ms", 0),)


async def audition(client, project, *, operations, scope):
    """Preview a comparison. No approval, playback or submission until hear().

    Pass the project from read(), the usual operations and scope.render.
    Inspect a.preview, then await a.hear(values) or a.hear() for the
    baseline or a fixed trial. Only a.select(number) chooses a version.
    On interruption check a.status() on the original session, not a new plan.
    """
    _check_project(project)
    if not isinstance(scope, Mapping) or not isinstance(scope.get("render"), Mapping):
        raise ValueError("Supply scope.render for a comparison, or use listen for a single clip.")
    target = dict(scope["render"])
    delivery = scope.get("delivery", "compare_only")
    project_ref, revision = project["project_ref"], project["revision"]
    preview = _result(await client.call_tool("marine_changes_preview", dict(
        project_ref=project_ref, observed_revision=revision, operations=operations, scope=scope, full=True)))
    if preview.get("state") != "previewed" or not preview.get("plan_id"):
        raise RuntimeError(preview)
    if preview.get("project_ref") != project_ref or preview.get("revision") != revision or preview.get("revision_changed"):
        raise RuntimeError("SNAPSHOT_CHANGED", preview)
    trial = preview.get("scope") or {}
    render = trial.get("render") or {}
    if (preview.get("preview_only") is not True or preview.get("writes_performed") != 0 or preview.get("listen_once")
            or trial.get("delivery") != delivery or _window(render) != _window(target)
            or render.get("recipient", "local") != target.get("recipient", "local")):
        raise RuntimeError("INVALID_RESPONSE", preview)
    return _Audition(client, preview, render)


class _Audition:
    """One client, one plan and one key. REAPER owns authorization and round history."""
    _pending = ("awaiting_confirmation", "running", "rendering")
    _ready = ("authorized", "candidate")

    def __init__(self, client, preview, render):
        self._client, self.preview = client, preview
        self._task = dict(plan_id=preview["plan_id"], idempotency_key=uuid.uuid4().hex)
        self._project = preview["project_ref"]
        self._render = render.copy()
        self._delivery = preview["scope"]["delivery"]
        self._fixed = preview["scope"].get("fixed_candidate") is True
        self._last, self._busy, self._due = preview.copy(), False, 0

    @property
    def plan_id(self):
        return self._task["plan_id"]

    @property
    def idempotency_key(self):
        return self._task["idempotency_key"]

    @contextmanager
    def _exclusive(self):
        if self._busy:
            raise RuntimeError("Audition in progress on this client.")
        self._busy = True
        try:
            yield
        finally:
            self._busy = False

    def _proposal_refused(self, data, previous):
        # Correctable input errors can occur before the host even consumes a key.
        if "state" not in data:
            return data.get("error") == "INVALID_ARGUMENTS" and data.get("path", [])[:1] == ["proposal"]
        if (data["state"] != "rejected" or data.get("writes_performed") != 0
                or any(data.get(k, v) != v for k, v in self._task.items())):
            return False
        return data.get("proposal_only") is True or (
            data.get("task_state") == previous.get("state")
            and data.get("completed_rounds", 0) == previous.get("round", 0))

    async def _call(self, action=None, wait_ms=0):
        # Mark the receipt unknown *before* a possibly cancelled call. A missing
        # reply can only be resolved by status, never by a second submission.
        previous, self._last = self._last, {}
        if action is None:
            reply = await self._client.call_tool("marine_changes_status", dict(
                idempotency_key=self.idempotency_key, wait_ms=wait_ms, full=True))
        else:
            reply = await self._client.call_tool("marine_changes_apply", dict(self._task, **action, full=True))
        data = reply.structuredContent or {}
        if action and "proposal" in action and "error" in data and self._proposal_refused(data, previous):
            self._last = previous
        data = _result(reply)
        state = data.get("state")
        if (data.get("project_ref") != self._project or any(data.get(k) != v for k, v in self._task.items())
                or state not in (*self._pending, *self._ready, "applied", "compared", "cancelled")
                or state == "applied" and self._delivery != "apply_selected"):
            raise RuntimeError("Check status with the original key.", data)
        if state in self._ready:
            scope = data.get("scope") or {}
            render = scope.get("render") or {}
            number = data.get("round", 0)
            if (data.get("writes_performed") != 0 or type(number) is not int or number < 0
                    or (state == "authorized") != (number == 0)
                    or scope.get("delivery") != self._delivery or _window(render) != _window(self._render)
                    or render.get("recipient") != self._render.get("recipient")):
                raise RuntimeError("INVALID_RESPONSE", data)
        delay = data.get("retry_after_ms", 250) if state in self._pending else 0
        if type(delay) is not int or delay < 0:
            raise RuntimeError("INVALID_RESPONSE", data)
        self._due = asyncio.get_running_loop().time() + delay / 1000
        self._last = data.copy()
        return data

    async def _backoff(self):
        # Event loop timers can resume early by up to one clock tick.
        now = asyncio.get_running_loop().time
        while (remaining := self._due - now()) > 0:
            await asyncio.sleep(remaining)

    async def _finish(self, action, timeout):
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout < 0:
            raise ValueError("Use a finite, non-negative wait budget in seconds.")
        now = asyncio.get_running_loop().time
        data = self._last.copy()
        if action is not None or data.get("state") not in self._pending:
            data = await self._call(action)
        end = now() + timeout
        while data.get("state") in self._pending:
            if end < self._due:
                return data
            await self._backoff()
            wait_ms = min(10000, int((end - now()) * 1000))
            if wait_ms <= 0:
                return data
            data = await self._call(wait_ms=wait_ms)
        return data

    async def _clip(self, number, paired, *, pin=False):
        request = dict(self._task, round=number)
        if pin:
            request["paired_round"] = paired
        reply = await self._client.call_tool("marine_audio_listen", request)
        info = _result(reply)
        wav = [item.data for item in reply.content if item.type == "audio" and item.mimeType == "audio/wav"]
        gain = info.get("monitor_gain_db")
        if (info.get("project_ref") != self._project or info.get("plan_id") != self.plan_id
                or info.get("idempotency_key", self.idempotency_key) != self.idempotency_key
                or info.get("round") != number or info.get("paired_round") != paired
                or _window(info) != _window(self._render) or len(wav) != 1 or not wav[0]
                or type(gain) not in (int, float) or not math.isfinite(gain) or gain > 0):
            raise RuntimeError("INVALID_RESPONSE", info)
        try:
            return Clip(info, base64.b64decode(wav[0], validate=True))
        except ValueError as error:
            raise RuntimeError("INVALID_RESPONSE", info) from error

    async def hear(self, values=None, *, clips=None, timeout=150):
        """Request a trial or listen again. Return (receipt, {round: Clip}).

        With no values, start the baseline (or fixed trial), then only query
        status on later calls. Choose clips='original', 'latest' or 'pair'
        to fetch approved WAVs. timeout sets the budget for status polls only.
        A pending receipt (e.g. timeout=0) can be followed by hear() or stop().
        """
        with self._exclusive():
            if clips not in (None, "original", "latest", "pair"):
                raise ValueError("Use original, latest, pair or omit clips.")
            if clips and self._render.get("recipient") != "mcp_client":
                raise ValueError("WAVs require explicit recipient=mcp_client and approval.")
            state = self._last.get("state")
            if clips == "pair" and values is None and not self._fixed and state in ("previewed", "authorized"):
                raise ValueError("Supply trial values for a pair or use clips='original' to hear the baseline.")
            action = {} if state == "previewed" else None
            if values is not None:
                if self._fixed:
                    raise ValueError("This trial is fixed. Call hear() without values.")
                if state not in ("previewed", *self._ready):
                    raise RuntimeError("Check status before proposing another round.")
                action = dict(proposal=dict(round=self._last.get("round", 0) + 1, values=values))
            data = await self._finish(action, timeout)
            if (values is not None and data["state"] == "candidate"
                    and data["round"] != action["proposal"]["round"]):
                self._last = {}
                raise RuntimeError("Check the latest round with status().", data)
            if not clips or data["state"] not in self._ready:
                return data, {}
            latest = data.get("round", 0)
            if clips == "pair" and not latest:
                raise ValueError("Only the original is available. Use clips='original' or propose values.")
            rounds = (0, latest) if clips == "pair" else (0 if clips == "original" else latest,)
            result = {n: await self._clip(n, latest) for n in rounds}
            if clips == "pair" and result[0].info["monitor_gain_db"] != result[latest].info["monitor_gain_db"]:
                raise RuntimeError("Mismatched monitor gain.")
            return data, result

    async def replay(self, number, *, pair=False):
        """Fetch {round: Clip} again without proposing, selecting or changing the latest round.

        pair=True includes the baseline at this candidate's original monitor gain.
        """
        with self._exclusive():
            if self._render.get("recipient") != "mcp_client":
                raise ValueError("WAVs require explicit recipient=mcp_client and approval.")
            latest = self._last.get("round", 0)
            if (self._last.get("state") not in self._ready or type(number) is not int
                    or not 0 <= number <= latest or type(pair) is not bool or (pair and not number)):
                raise ValueError("Use a completed round, or 0 for the baseline alone.")
            clips = {number: await self._clip(number, number or latest)}
            if pair:
                clips[0] = await self._clip(0, number, pin=True)
                if clips[0].info["monitor_gain_db"] != clips[number].info["monitor_gain_db"]:
                    raise RuntimeError("Mismatched monitor gain.")
            return clips

    async def status(self):
        """Read the original key without fetching audio or submitting any action."""
        with self._exclusive():
            if self._last.get("state") == "previewed":
                raise ValueError("Only a preview exists. Inspect preview or request a trial with hear().")
            await self._backoff()
            return await self._call()

    async def select(self, number, *, timeout=30):
        """End the comparison. A positive choice writes only under apply_selected."""
        with self._exclusive():
            if (self._last.get("state") not in self._ready or type(number) is not int
                    or not 0 <= number <= self._last.get("round", 0)):
                raise ValueError("Check status and choose a completed round, or 0 for the original.")
            data = await self._finish(dict(select_round=number), timeout)
            if data["state"] in ("applied", "compared") and data.get("selected_round") != number:
                raise RuntimeError("Check the actual selected round.", data)
            return data

    async def stop(self):
        """Explicitly cancel, retaining the original host receipt."""
        with self._exclusive():
            if self._last.get("state") not in (*self._ready, *self._pending):
                raise RuntimeError("Check status before stopping an active comparison.")
            return await self._call(dict(stop=True))


async def mix_demo(client, project, kick, master=False):
    """Example client policy only. The host has no mix recipe or loudness target."""
    async def query(name, **args):
        reply = await client.call_tool("marine_"+name, args)
        data = reply.structuredContent or {}
        if reply.isError:
            raise ValueError(data.get("error", "INVALID_RESULT"))
        if name == "audio_listen":
            clip = next(c for c in reply.content if c.type == "audio")
            with wave.open(io.BytesIO(base64.b64decode(clip.data))) as wav:
                pcm = array.array("h", wav.readframes(wav.getnframes()))
            peak = max(map(abs, pcm))
            if not peak:
                raise ValueError("SILENT_OUTPUT")
            return 20*math.log10(peak/32767)-data["monitor_gain_db"]
        return data

    refs = [kick["track_ref"], kick["destination"]["track_ref"]]
    segment = dict(start_ms=0, duration_ms=4000)
    try:
        if master:
            refs = refs[:1]
            segment.update(position="master", recipient="mcp_client")
            print("本机客户端将解码 4 秒母带 WAV，用测试音验证反馈流程。不会上传。")
        else:
            data = await query("audio_measure", project_ref=project, track_refs=refs, position="pre_fx", **segment)
            stems = data["audio"]["stems"]
            if any(s["state"] != "measured" for s in stems):
                print("需要包含两条测试音频的阶段 5 样例。")
                return 1
            gap = stems[0]["rms_dbfs"] - stems[1]["rms_dbfs"]
            delta = max(-3, min(3, gap/2))
            print(f"4 秒 FX 前测试音。Kick 和 Bass 的 RMS 相差 {gap:.2f} dB。")
        plan = await query("changes_preview", project_ref=project,
                           operations=[dict(op="track.set_gain", track_ref=t, delta_db_range=[-6,3]) for t in refs],
                           scope=dict(render=segment, delivery="compare_only", max_rounds=2, duration_seconds=90))
        key = "ab_" + uuid.uuid4().hex
        task = dict(plan_id=plan["plan_id"], idempotency_key=key)
        data = await query("changes_apply", **task)
        if data["state"] == "awaiting_confirmation":
            print("请在隔离实例核对试听范围。只比较，不写回。", flush=True)
        async def wait_for_render(data):
            while data["state"] in ("awaiting_confirmation", "rendering"):
                await asyncio.sleep(.4)
                data = await query("changes_status", idempotency_key=key)
            return data

        if (await wait_for_render(data))["state"] != "authorized":
            return 1
        if master:
            peak = await query("audio_listen", **task, round=0)
            print(f"原始母带 WAV 峰值 {peak:.2f} dBFS。样例目标 −27 dBFS。", flush=True)
            delta = 0
        for n in (1, 2):
            if master:
                delta = max(-6, min(3, round(delta + max(-2, min(2, -27-peak)), 1)))
                values = [delta]
            else:
                values = [-delta,0] if n==1 else [-delta,delta]
            result = await wait_for_render(await query("changes_apply", **task, proposal=dict(round=n, values=values)))
            if result["state"] != "candidate":
                return 1
            if master:
                peak = await query("audio_listen", **task, round=n)
                print(f"第 {n} 轮  Kick {delta:+.2f} dB，母带 WAV 峰值 {peak:.2f} dBFS。", flush=True)
            else:
                audio = result["audio"]
                print(f"第 {n} 轮  Kick {values[0]:+.2f} dB，Bass {values[1]:+.2f} dB。"
                      f"求和 RMS 从 {audio['baseline']['rms_dbfs']:.2f} 到 "
                      f"{audio['candidate']['rms_dbfs']:.2f} dBFS。", flush=True)
            print("停止走带后可点击 A 和 B 试听。若已完全授权，从掌机 MCP 菜单调出当前任务。15 秒后自动继续。", flush=True)
            for _ in range(15):
                await asyncio.sleep(1)
                await query("changes_status", idempotency_key=key)
        done = await query("changes_apply", **task, select_round=2)
        print("比较结束，工程写入次数", done["writes_performed"])
        return 0 if done["state"] == "compared" else 1
    except ValueError as exc:
        print("试听结束", exc)
        return 1


async def probe(profile, review=False, fx=False, mix=False, listen=False, inspect=False):
    review = review or fx or mix or listen
    async with connect(profile, show_version=True) as client:
        print("MCP", [t.name for t in (await client.list_tools()).tools])

        async def call(name, expected_error=None, **arguments):
            response = await client.call_tool("marine_" + name, arguments)
            data = response.structuredContent or {}
            if data.get("error") == "NOT_BOUND":
                mode = "for reviewed changes" if review else "read-only"
                print(f"可在掌机选择 {'ASK' if review else 'READ'}，或在目标实例的动作列表运行 MARINE MCP: Bind current project {mode} / disconnect。")
                return None
            print(json.dumps(data, ensure_ascii=False, indent=2))
            if not data or response.isError and data.get("error") != expected_error:
                return None
            return data

        if inspect:
            info = await call("project_get", full=True)
            if not info:
                return 1
            page = await call("timeline_get", project_ref=info["project_ref"], view="items", limit=5)
            return 0 if page else 1
        route = await call("routing_get", full=True, track_name="Kick", destination_name="Bass",
                           destination_pair_first=3, direction="sends")
        if not route:
            return 1
        if not await call("routing_get", "AMBIGUOUS_TRACK", track_name="Snare"):
            return 1
        # Resolve fresh references in the same binding. Never pick the first fuzzy match.
        project = route["project_ref"]
        targets = await call("tracks_list", project_ref=project, name_contains="Orchestra",
                             fields=["channels"])
        if not targets:
            return 1
        matches = [tr for tr in targets["tracks"] if tr["name"] == "Orchestra"]
        if len(matches) != 1 or "next_cursor" in targets:
            print("演示需要唯一的 Orchestra 轨。请在隔离配置中使用开发测试工程 lab.rpp。")
            return 1
        kick = route["tracks"][0]
        if review:
            info = await call("project_get")
            if not info or not info.get("writes"):
                print("请先断开只读绑定，再执行 Bind current project for reviewed changes。")
                return 1
            if info["name"] != "lab.rpp" or info["track_count"] != 7 or info["project_ref"] != project:
                print("此演示只用于原始七轨 lab.rpp。")
                return 1
            if mix or listen:
                return await mix_demo(client, project, kick, listen)
            operations = [
                dict(op="track.create", name="Sidechain Bus", local_ref="local_bus"),
                dict(op="track.rename", track_ref=matches[0]["track_ref"], name="Orchestra A"),
                dict(op="routing.add_send", source_ref=kick["track_ref"], destination_ref="local_bus",
                     source_channels=[1, 2], destination_channels=[3, 4], allow_channel_expansion=True),
            ]
            if fx:
                tree = await call("fx_list", project_ref=project, track_refs=[matches[0]["track_ref"]])
                nodes = tree["tracks"][0]["fx"] if tree else []
                if len(nodes) != 3 or not nodes[0]["container"] or not all(
                    n.get("parent_fx_ref")==nodes[0]["fx_ref"] and tag in n.get("plugin_name","")
                    for tag,n in zip(("ReaComp","ReaEQ"),nodes[1:])
                ):
                    print("此演示需要开发测试用的七轨 FX 样例。")
                    return 1
                comp,eq = nodes[1:]
                page = await call("fx_list", project_ref=project, fx_ref=comp["fx_ref"], limit=1)
                if not page:
                    return 1
                p = page["tracks"][0]["fx"][0]["parameters"][0]
                if p["name"] != "Threshold" or "blocked_reason" in p:
                    return 1
                operations = [
                    dict(op="fx.set_param", fx_ref=comp["fx_ref"], param_ref=p["param_ref"], value_normalized=.4),
                    dict(op="fx.set_bypass", fx_ref=eq["fx_ref"], bypassed=True),
                ]
            preview = await call("changes_preview", project_ref=project, operations=operations)
            if preview and preview.get("state") == "already_satisfied":
                return 0
            if not preview or "plan_id" not in preview:
                return 1
            key = "lab_" + uuid.uuid4().hex
            data = await call("changes_apply", plan_id=preview["plan_id"], idempotency_key=key)
            if data and data.get("state") == "awaiting_confirmation":
                print("请在隔离版 REAPER 中核对整批改动。关闭此客户端将取消待确认的计划。", flush=True)
                while True:
                    await asyncio.sleep(.6)
                    response = await client.call_tool("marine_changes_status", {"idempotency_key": key})
                    data = response.structuredContent or {}
                    if data.get("state") not in ("awaiting_confirmation", "running", "queued"):
                        print(json.dumps(data, ensure_ascii=False, indent=2))
                        break
            return 0 if data and data.get("state") in ("applied", "already_satisfied") else 1
        for target in (kick["destination"], matches[0]):
            plan = dict(op="routing.add_send", source_ref=kick["track_ref"],
                        destination_ref=target["track_ref"], source_channels=[1, 2],
                        destination_channels=[3, 4], allow_channel_expansion=True)
            data = await call("changes_preview", project_ref=project, operations=[plan],
                              observed_revision=route["revision"])
            if not data or not data.get("preview_only") or data.get("writes_performed") != 0:
                return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--review", action="store_true", help="Request one host-reviewed demo batch")
    parser.add_argument("--fx", action="store_true", help="Review nested ReaComp and ReaEQ changes")
    parser.add_argument("--mix", action="store_true", help="Two local dry A/B comparisons, never writes")
    parser.add_argument("--listen", action="store_true", help="Iterate from real master WAV feedback")
    parser.add_argument("--inspect", action="store_true", help="Only query the project and first five items")
    args = parser.parse_args()
    try:
        sys.exit(asyncio.run(probe(args.profile, args.review, args.fx, args.mix, args.listen, args.inspect)))
    except RuntimeError as error:
        sys.exit(str(error))
