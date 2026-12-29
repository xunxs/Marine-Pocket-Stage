"""Local callback contracts for a bounded, already planned listening task."""
import asyncio
from types import SimpleNamespace
from unittest.mock import patch

from anyio import ClosedResourceError
from mcp.shared.exceptions import McpError
from mcp.types import CallToolResult, ErrorData, TextContent

from check_audio_agent import FakeReply, wav_bytes
from audio_agent import AudioAgentError, Feedback, run_listen_adjust
from server import invoke


TASK = dict(plan_id="P", idempotency_key="K")
POINT = dict(project_ref="bound")
LIVE = dict(TASK, **POINT, state="authorized", scope=dict(max_rounds=1, delivery="apply_selected"))
END = dict(TASK, **POINT, state="applied", selected_round=1, writes_performed=1)
STOP = dict(TASK, **POINT, state="cancelled", error="CLIENT_STOPPED", writes_performed=0)
CANCELLED = dict(TASK, **POINT, state="cancelled", cancel_reason="CLIENT_STOPPED", writes_performed=0)


def rejected_proposals():
    class Bridge:
        def query(self, cmd):
            self.calls.append(cmd.split()[0])
            if cmd.startswith("status "):
                assert cmd == "status K"
                return self.status
            assert cmd.startswith("propose P K ")
            return self.refusal

    for full in (False, True):
        for code in ("SCOPE_EXCEEDED", "BAD_VALUES", "ROUND_SEQUENCE", "ROUND_CONFLICT", "ROUND_LIMIT"):
            for status, state, count, next_round in (
                (LIVE, "authorized", 0, 1),
                (dict(LIVE, state="candidate", round=1), "candidate", 1, None),
                (dict(LIVE, plan_id="Q"), "unknown", None, None),
                (dict(LIVE, idempotency_key="J"), "unknown", None, None),
                (dict(LIVE, state="candidate", round=True), "unknown", None, None),
                (dict(state="authorized"), "unknown", None, None),
                (dict(error="HOST_UNAVAILABLE"), "unknown", None, None),
                (STOP, "cancelled", None, None),
            ):
                bridge = Bridge()
                bridge.calls, bridge.status = [], status
                bridge.refusal = dict(state="rejected", error=code, writes_performed=0)
                reply = invoke(bridge, "marine_changes_apply", dict(TASK, proposal=dict(round=1, values=[2]), full=full))
                assert bridge.calls == ["propose", "status"], (bridge.calls, reply)
                assert bridge.refusal.items() <= reply.items() and reply["task_state"] == state and reply["next_step"]
                assert reply.get("completed_rounds") == count and reply.get("next_round") == next_round
                if count is not None:
                    assert reply["remaining_rounds"] == 1-count
        for refusal in (dict(state="partial", error="BAD_VALUES"), dict(state="unknown", error="SCOPE_EXCEEDED"),
                        dict(state="rejected", error="WRONG_CLIENT"), dict(state="rejected", error="PLAN_CHANGED")):
            bridge.calls, bridge.refusal = [], refusal
            out = invoke(bridge, "marine_changes_apply", dict(TASK, proposal=dict(round=1, values=[2]), full=full))
            assert bridge.calls == ["propose"] and out == refusal
    class Crossed:
        def query(self, cmd):
            return dict(END, idempotency_key="other")

    for name, args in (("marine_changes_apply", dict(TASK, select_round=1)),
                       ("marine_changes_status", dict(idempotency_key="K"))):
        assert invoke(Crossed(), name, args)["idempotency_key"] == "other"
    print("Original proposal error, verified task, full/compact, stale and terminal status OK")


class Trial:
    def __init__(self):
        self.events = []
        self.budget = []
        self.start = LIVE
        self.offer = dict(LIVE, state="candidate", round=1)
        self.finish = self.status = END
        self.decision = Feedback("select", select_round=1)

    def analyze(self, wav, ctx):
        assert wav == wav_bytes() and "idempotency_key" not in ctx
        self.budget.append(ctx["remaining_rounds"])
        return self.decision if ctx["round"] else Feedback("continue", (1.,))

    def __call__(self, name, **args):
        assert args["idempotency_key"] == "K"
        if name == "changes_status":
            self.events.append("status")
            reply = self.status
        else:
            assert args["plan_id"] == "P"
            if name == "audio_listen":
                self.events.append("wav"+str(args["round"]))
                return FakeReply({"round": args["round"]}, wav_bytes())
            if "proposal" in args:
                self.events.append("offer")
                reply = self.offer
            elif "select_round" in args or "stop" in args:
                self.events.append("stop" if args.get("stop") else "select")
                reply = self.finish
            else:
                self.events.append("begin")
                reply = self.start
        if isinstance(reply, BaseException):
            raise reply
        return reply

    async def run(self, **opts):
        return await run_listen_adjust(self, TASK, self, ranges=[[-3, 3]], **opts)

    async def uncertain(self, **opts):
        try:
            outcome = await self.run(**opts)
        except AudioAgentError as exc:
            outcome = exc.recovery
        assert outcome["task_state"] == "unknown" and outcome["next_step"]
        assert TASK.items() <= outcome.items() and "writes_performed" not in outcome
        assert self.events.count("select")+self.events.count("stop") == 1


async def transport():
    for problem in (ClosedResourceError(), McpError(ErrorData(code=408, message="timeout")),
                    McpError(ErrorData(code=-32000, message="closed"))):
        f = Trial()
        f.finish = problem
        assert (await f.run())["state"] == "applied"
        assert f.events[-2:] == ["select", "status"]
        f.status = problem
        f.events.clear()
        await f.uncertain()
        assert f.events[-2:] == ["select", "status"]
    for waiting in ("running", "rendering"):
        f = Trial()
        f.finish = dict(TASK, state=waiting, retry_after_ms=1)
        f.status = dict(state="applied", selected_round=1)
        await f.uncertain(poll_seconds=.001)
    f = Trial()
    f.finish = asyncio.CancelledError()
    try:
        await f.run()
    except asyncio.CancelledError:
        assert f.events[-1] == "select"
    else:
        raise AssertionError("Cancellation hidden")
    print("SDK transport loss, pending without plan, cancellation OK")


async def interrupted_rounds():
    for missing in (True, None):
        f = Trial()
        f.status = dict(f.offer, round=missing)
        if missing is None:
            del f.status["round"]
        f.offer = TimeoutError()
        try:
            await f.run()
        except AudioAgentError as exc:
            assert TASK.items() <= exc.recovery.items()
            assert f.events == ["begin", "wav0", "offer", "status"]
        else:
            raise AssertionError("Unverified candidate")
    f = Trial()
    f.offer = dict(state="rejected", error="BAD_VALUES", task_state="authorized",
                   remaining_rounds=1, completed_rounds=0, next_round=1, next_step="Correct or stop.")
    try:
        await f.run()
    except AudioAgentError as exc:
        assert f.offer.items()-exc.recovery.items() == {("state", "rejected")}
        assert f.events == ["begin", "wav0", "offer"]
    else:
        raise AssertionError("Lost recoverable refusal")
    f = Trial()
    f.finish = dict(TASK, error="COMMIT_FAILED", state="partial", writes_performed=1, selected_round=1)
    assert (await f.run())["result"] == f.finish and f.events[-1] == "select"
    print("Unverified round, recoverable refusal and partial result OK")


async def regression():
    f = Trial()
    assert (await f.run())["state"] == "applied"
    assert f.budget == [1, 0] and f.events == ["begin", "wav0", "offer", "wav1", "select"]
    for loss in (TimeoutError(), None, {}, CallToolResult(isError=True, content=[TextContent(type="text", text="lost")]),
                 {"error": "HOST_BUSY", "state": "unknown"},
                 SimpleNamespace(isError=True, structuredContent={"error": "HOST_UNAVAILABLE"}),
                 {"error": "NOT_BOUND"}, {"error": "BINDING_CHANGED"}):
        for finish in (END, STOP, CANCELLED, dict(END, state="already_satisfied", writes_performed=0),
                       dict(END, state="compared", selected_round=0, writes_performed=0)):
            f = Trial()
            f.finish = loss
            f.status = finish
            if finish in (STOP, CANCELLED):
                f.decision = Feedback("stop")
            elif finish["selected_round"] == 0:
                f.decision = Feedback("select", select_round=0)
            result = await f.run()
            assert f.events[-2:] == ["stop" if finish in (STOP, CANCELLED) else "select", "status"]
            assert result["result"] == finish and result["state"] == finish["state"]
    print("Host vs caller budget, direct and recovered success including zero writes OK")

    for wrong in (dict(END, plan_id="Q"), dict(END, idempotency_key="J"), dict(END, project_ref="other"),
                  dict(END, selected_round=True), dict(END, selected_round=0), dict(END, error="PLAN_CHANGED"),
                  SimpleNamespace(isError=True, structuredContent=END), dict(END, writes_performed=0),
                  dict(END, state="compared"), dict(END, state="already_satisfied")):
        for lost in (True, False):
            f = Trial()
            f.finish, f.status = (TimeoutError(), wrong) if lost else (wrong, END)
            await f.uncertain()
            assert f.events.count("status") == int(lost)

    for status in ({"state":"applied", "selected_round":1}, dict(TASK, state="applied"),
                   dict(state="not_found", writes_performed=0), dict(error="HOST_BUSY"), TimeoutError()):
        f = Trial()
        f.finish, f.status = TimeoutError(), status
        await f.uncertain()
        assert f.events[-2:] == ["select", "status"]
    f = Trial()
    f.decision = Feedback("stop")
    await f.uncertain()
    assert f.events[-1] == "stop"
    for wrong in (dict(CANCELLED, cancel_reason="USER_STOPPED"), dict(CANCELLED, error="CLIENT_DISCONNECTED"),
                  dict(CANCELLED, writes_performed=1), dict(CANCELLED, selected_round=1)):
        f = Trial()
        f.decision = Feedback("stop")
        f.finish, f.status = TimeoutError(), wrong
        await f.uncertain()
        assert f.events[-2:] == ["stop", "status"]
    print("Contradictions, missing identity, absent record, unconfirmed write or stop OK")

    for part in ("start", "offer"):
        f = Trial()
        setattr(f, part, SimpleNamespace(isError=True, structuredContent=getattr(f, part)))
        try:
            await f.run()
        except AudioAgentError:
            assert f.events[-1] == ("begin" if part == "start" else "offer")
        else:
            raise AssertionError(part)

    for bad in (dict(wait_seconds=float("inf")), dict(wait_seconds=float("nan")),
                dict(poll_seconds=-1), dict(poll_seconds=0)):
        f = Trial()
        try:
            await f.run(**bad)
        except AudioAgentError:
            assert not f.events
        else:
            raise AssertionError(bad)
    print("No action on denial or unbounded timing input OK")


async def active_validation():
    class Paired(Trial):
        paired_audio = True

        def __call__(self, name, **args):
            reply = super().__call__(name, **args)
            if name == "audio_listen":
                reply.structuredContent.update(frames=48 + args["round"], paired_round=1, monitor_gain_db=0)
            return reply

    for stage in ("bounds", "window", "plan", "pair"):
        f = Paired() if stage == "pair" else Trial()
        scope = dict(LIVE["scope"], render=dict(recipient="mcp_client", start_ms=125))
        f.start = dict(LIVE, scope=scope)
        expected = ["begin"]
        if stage == "bounds":
            scope["ranges"] = [[-2, 2]]
        else:
            expected += ["wav0", "offer"]
            if stage == "window":
                f.offer["audio"] = dict(start_ms=100)
            elif stage == "plan":
                target = dict(op="track.set_gain", track_ref="T", unit="delta_db")
                f.start["changes"] = [dict(target, before_db=-6, range=dict(slot=1))]
                f.offer["changes"] = [dict(target, before_db=-5)]
            else:
                expected += ["wav1", "wav0"]
        try:
            await f.run()
        except AudioAgentError as exc:
            assert str(exc) == ("AUDIO_TASK_INVALID_RANGE" if stage == "bounds" else "AUDIO_EVIDENCE_MISMATCH")
            assert f.events == expected and exc.recovery and TASK.items() <= exc.recovery.items()
            assert exc.recovery["next_step"] and exc.recovery["task_state"] == "unknown"
        else:
            raise AssertionError(stage)
    print("Active evidence errors keep the key without a new action OK")


async def scheduling():
    # The event loop clock can hide both sides of a scheduling error.
    for actual in (1.9988, 2.004):
        trial = Trial()
        trial.start = dict(TASK, state="rendering", retry_after_ms=2000)
        trial.status = LIVE
        elapsed, requests = [], []

        async def sleep(delay):
            assert delay > 0 and len(requests) < 2
            requests.append(delay)
            elapsed.append(actual if len(requests) == 1 else delay)

        timer = SimpleNamespace(sleep=sleep, to_thread=asyncio.to_thread, get_running_loop=lambda: timer,
                                time=lambda: int(sum(elapsed)*64)/64)
        with (patch("audio_agent.asyncio", timer),
              patch("audio_agent.perf_counter", lambda: sum(elapsed), create=True)):
            if actual < 2:
                assert (await trial.run(wait_seconds=2.002))["state"] == "applied"
                assert trial.events[:2] == ["begin", "status"] and trial.events.count("status") == 1
                assert requests == [2., 2. - actual] and sum(elapsed) == 2.
            else:
                try:
                    await trial.run(wait_seconds=2.002)
                except AudioAgentError as exc:
                    assert str(exc) == "AUDIO_CONFIRMATION_PENDING"
                    assert exc.recovery["task_state"] == "rendering"
                    assert trial.events == ["begin"] and requests == [2.]
                else:
                    raise AssertionError("Looked up status outside wait budget")
    print("Early wake observes retry interval, late wake honors deadline OK")


if __name__ == "__main__":
    rejected_proposals()
    asyncio.run(regression())
    asyncio.run(transport())
    asyncio.run(interrupted_rounds())
    asyncio.run(scheduling())
    asyncio.run(active_validation())
