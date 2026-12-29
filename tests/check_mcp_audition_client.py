"""Multi-round client, real tool schemas and SDK envelopes. Offline, no profile."""
import asyncio
import base64
import io
import unittest
from unittest.mock import AsyncMock, patch
import wave

from jsonschema import Draft202012Validator
from mcp.types import AudioContent, CallToolResult

from check_mcp_contract import catalog_for, examples, project, track
from probe import audition

PREVIEW, APPLY, STATUS, LISTEN = ("marine_changes_preview", "marine_changes_apply",
                                  "marine_changes_status", "marine_audio_listen")
PROJECT = dict(project_ref=project, revision="r7")
PLAN = "plan_" + "a"*32
WINDOW = dict(position="post_fx", track_ref=track, source="project", start_ms=50, duration_ms=20)
EDIT = dict(op="item.edit_notes", **examples["item.edit_notes"])
STREAM = io.BytesIO()
with wave.open(STREAM, "wb") as writer:
    writer.setparams((2, 2, 48000, 0, "NONE", ""))
    writer.writeframes(bytes(960*4))
WAV = STREAM.getvalue()


def result(data, *content):
    return CallToolResult(content=list(content), structuredContent=data, isError="error" in data)


class Audition(unittest.IsolatedAsyncioTestCase):
    async def start(self, delivery="apply_selected", share=True, fixed=False, **override):
        self.client = AsyncMock()
        self.call = self.client.call_tool
        self.scope = dict(render=dict(WINDOW, recipient="mcp_client" if share else "local"),
                          delivery=delivery, max_rounds=1 if fixed else 2, duration_seconds=120)
        operation = EDIT if fixed else dict(EDIT, edits=[dict(
            note_ref=EDIT["edits"][0]["note_ref"], velocity_delta_range=[-12, -1])])
        plan = dict(PROJECT, plan_id=PLAN, state="previewed", preview_only=True, writes_performed=0,
                    scope=dict(self.scope, fixed_candidate=fixed))
        plan.update(override)
        self.call.return_value = result(plan)
        self.a = await audition(self.client, PROJECT, operations=[operation], scope=self.scope)
        self.call.assert_awaited_once_with(PREVIEW, dict(project_ref=project, observed_revision="r7",
                                                       full=True, operations=[operation], scope=self.scope))
        self.ids = dict(project_ref=project, plan_id=PLAN, idempotency_key=self.a.idempotency_key)
        self.assertEqual(self.a.preview, plan)
        self.assertEqual(self.a.plan_id, PLAN)

    def reply(self, state, **details):
        data = dict(self.ids, state=state, writes_performed=0)
        if state in ("candidate", "authorized"):
            data.update(scope=self.scope)
        return result(dict(data, **details))

    def clip(self, number, paired, **options):
        info = dict(WINDOW, project_ref=project, plan_id=PLAN, monitor_gain_db=-1.5,
                    paired_round=paired, round=number, frames=960, format="PCM16")
        return result(dict(info, **options), AudioContent(type="audio", mimeType="audio/wav",
                                                         data=base64.b64encode(WAV).decode("ascii")))

    def trace(self, *names):
        calls = [c.args for c in self.call.await_args_list]
        self.assertEqual([name for name, _ in calls], list(names))
        for compact in (False, True):
            schemas = {t.name: Draft202012Validator(t.inputSchema) for t in catalog_for(True, compact)}
            for name, args in calls:
                schemas[name].validate(args)
                if name != PREVIEW:
                    self.assertEqual(args["idempotency_key"], self.a.idempotency_key)
                    self.assertEqual(args.get("plan_id"), None if name == STATUS else PLAN)
        return [args for _, args in calls]

    async def test_two_rounds(self):
        await self.start()
        self.call.side_effect = [
            self.reply("awaiting_confirmation", pending_round=1, retry_after_ms=1),
            self.reply("rendering", retry_after_ms=1), self.reply("candidate", round=1),
            self.clip(0, 1), self.clip(1, 1),
            self.reply("rendering", retry_after_ms=1), self.reply("candidate", round=2), self.clip(2, 2),
            self.reply("applied", writes_performed=1, selected_round=1)]
        first = dict(velocity_delta=-6)
        pending, clips = await self.a.hear(first, clips="pair", timeout=0)
        self.assertTrue(pending["pending_round"] == 1 and not clips and self.call.await_count == 2)
        with self.assertRaises(RuntimeError):
            await self.a.hear([-3])
        received, clips = await self.a.hear(clips="pair")
        self.assertEqual(set(clips), {0, 1})
        self.assertEqual(clips[0].wav, WAV)
        self.assertEqual(clips[1].info["monitor_gain_db"], -1.5)
        received["round"] = 9  # user edits of a returned dict cannot steer the next round
        second, latest = await self.a.hear([-3], clips="latest")
        self.assertEqual((second["round"], set(latest)), (2, {2}))
        self.assertEqual((await self.a.select(1))["selected_round"], 1)
        reqs = self.trace(PREVIEW, APPLY, STATUS, STATUS, LISTEN, LISTEN, APPLY, STATUS, LISTEN, APPLY)
        self.assertEqual(reqs[1]["proposal"], dict(round=1, values=first))
        self.assertEqual(reqs[6]["proposal"], dict(round=2, values=[-3]))
        self.assertTrue(all(0 < reqs[i]["wait_ms"] <= 10000 for i in (2, 3, 7)))

    async def test_replay_previous_pair_does_not_move_latest_or_write(self):
        await self.start()
        self.call.side_effect = [self.reply("candidate", round=1), self.reply("candidate", round=2),
                                 self.clip(1, 1), self.clip(0, 1), self.reply("compared", selected_round=2)]
        await self.a.hear([-4])
        await self.a.hear([-2])
        self.assertEqual(set(await self.a.replay(1, pair=True)), {0, 1})
        for unavailable in (True, -1, 3):
            with self.assertRaises(ValueError):
                await self.a.replay(unavailable)
        await self.a.select(2)
        with self.assertRaises(ValueError):
            await self.a.replay(1)
        steps = self.trace(PREVIEW, APPLY, APPLY, LISTEN, LISTEN, APPLY)
        self.assertEqual((steps[3]["round"], steps[4]["round"], steps[4]["paired_round"]), (1, 0, 1))
        self.assertNotIn("paired_round", steps[3])

    async def test_retry_after_is_a_deadline(self):
        # A Windows event loop may resume a timer just before its due time.
        await self.start()
        self.call.side_effect = [self.reply("rendering", retry_after_ms=2000),
                                 self.reply("candidate", round=1)]
        clock, requested = 0, []

        async def early(delay):
            nonlocal clock
            requested.append(delay)
            clock += delay - (0.01 if len(requested) == 1 else 0)

        with patch("probe.asyncio") as loop:
            loop.get_running_loop.return_value.time.side_effect = lambda: clock
            loop.sleep = early
            await self.a.hear([-4])
        self.assertGreaterEqual(clock, 2)
        self.assertEqual(len(requested), 2)
        self.trace(PREVIEW, APPLY, STATUS)

    async def test_baseline_and_fixed(self):
        await self.start(delivery="compare_only")
        self.call.side_effect = [self.reply("authorized"), self.clip(0, 0), self.reply("candidate", round=1),
                                 self.reply("compared", selected_round=1)]
        data, clips = await self.a.hear(clips="original")
        self.assertEqual((data["state"], set(clips)), ("authorized", {0}))
        await self.a.hear([-6])
        self.assertEqual((await self.a.select(1))["writes_performed"], 0)
        self.trace(PREVIEW, APPLY, LISTEN, APPLY, APPLY)
        await self.start(fixed=True, share=False)
        self.call.side_effect = [self.reply("candidate", round=1), self.reply("compared", selected_round=0)]
        self.a.preview["scope"]["render"]["recipient"] = "mcp_client"
        with self.assertRaises(ValueError):
            await self.a.hear(clips="latest")
        self.scope["render"]["recipient"] = "local"
        data, clips = await self.a.hear()
        self.assertEqual((data["round"], clips), (1, {}))
        self.assertEqual((await self.a.select(0))["state"], "compared")
        self.assertNotIn("proposal", self.trace(PREVIEW, APPLY, APPLY)[1])

    async def test_no_spurious_approval(self):
        await self.start()
        for request in (self.a.hear(clips="pair"), self.a.hear(clips="both"),
                        self.a.hear(timeout=-1), self.a.select(0), self.a.status()):
            with self.assertRaises(ValueError):
                await request
        self.trace(PREVIEW)
        await self.start(fixed=True)
        with self.assertRaises(ValueError):
            await self.a.hear([-5])
        self.call.side_effect = [self.reply("candidate", round=1), self.clip(0, 1), self.clip(1, 1),
                                 self.reply("applied", writes_performed=1, selected_round=1)]
        received, pair = await self.a.hear(clips="pair")
        self.assertEqual(set(pair), {0, 1})
        self.assertEqual((await self.a.select(received["round"]))["writes_performed"], 1)
        self.trace(PREVIEW, APPLY, LISTEN, LISTEN, APPLY)

    async def test_correction_and_stop(self):
        await self.start()
        self.call.side_effect = [
            result(dict(error="BAD_VALUES", state="rejected", proposal_only=True, writes_performed=0)),
            result(dict(error="SCOPE_EXCEEDED", state="rejected", task_state="previewed", writes_performed=0)),
            self.reply("candidate", round=1),
            result(dict(error="NOTE_OVERLAP", state="rejected", task_state="candidate", writes_performed=0,
                        completed_rounds=1, next_round=2)),
            self.reply("candidate", round=2), self.reply("cancelled", cancel_reason="CLIENT_STOPPED")]
        for bad in ({"velocity": 44}, [-20]):
            with self.assertRaises(RuntimeError):
                await self.a.hear(bad)
        await self.a.hear([-5])
        with self.assertRaisesRegex(RuntimeError, "NOTE_OVERLAP"):
            await self.a.hear([-7])
        await self.a.hear([-8])
        self.assertEqual((await self.a.stop())["cancel_reason"], "CLIENT_STOPPED")
        reqs = self.trace(PREVIEW, *[APPLY]*6)
        self.assertEqual([req["proposal"]["round"] for req in reqs[1:-1]], [1, 1, 1, 2, 2])

    async def test_prompt_cancel_and_failed_choice(self):
        await self.start()
        self.call.side_effect = [self.reply("awaiting_confirmation", pending_round=1),
                                 self.reply("cancelled", cancel_reason="CLIENT_STOPPED")]
        data, clips = await self.a.hear([-3], clips="pair", timeout=0)
        self.assertEqual((data["state"], clips), ("awaiting_confirmation", {}))
        self.assertEqual((await self.a.stop())["state"], "cancelled")
        self.assertTrue(self.trace(PREVIEW, APPLY, APPLY)[2]["stop"])
        for failure in [dict(state="rejected", error="ITEM_CHANGED"),
                        dict(state="partial", writes_performed=1, error="PARTIAL"),
                        dict(state="applied", selected_round=2)]:
            await self.start()
            self.call.side_effect = [self.reply("candidate", round=1), self.reply(**failure)]
            await self.a.hear([-5])
            with self.assertRaises(RuntimeError) as caught:
                await self.a.select(1)
            self.assertEqual(caught.exception.args[-1]["state"], failure["state"])
            with self.assertRaises(ValueError):
                await self.a.select(1)
            self.trace(PREVIEW, APPLY, APPLY)

    async def test_uncertain_submission_and_selection(self):
        await self.start()
        self.call.side_effect = [
            OSError("lost reply"), self.reply("candidate", round=1), TimeoutError(),
            self.reply("applied", writes_performed=1, selected_round=1)]
        with self.assertRaises(OSError):
            await self.a.hear([-3])
        with self.assertRaises(RuntimeError):
            await self.a.hear([-3])
        self.assertEqual((await self.a.hear())[0]["round"], 1)
        with self.assertRaises(TimeoutError):
            await self.a.select(1)
        with self.assertRaises(ValueError):
            await self.a.select(1)
        self.assertEqual((await self.a.status())["state"], "applied")
        self.trace(PREVIEW, APPLY, STATUS, APPLY, STATUS)

    async def test_cancelled_rpc_and_concurrent_choice(self):
        await self.start()
        sent = asyncio.Event()

        async def lost(*args):
            sent.set()
            await asyncio.Future()

        self.call.side_effect = lost
        task = asyncio.create_task(self.a.hear([-4]))
        await asyncio.wait_for(sent.wait(), 1)
        with self.assertRaises(RuntimeError):
            await self.a.select(1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.call.side_effect = [self.reply("not_found", error="UNKNOWN_REQUEST")]
        with self.assertRaisesRegex(RuntimeError, "UNKNOWN_REQUEST"):
            await self.a.hear()
        with self.assertRaises(RuntimeError):
            await self.a.hear([-4])
        self.trace(PREVIEW, APPLY, STATUS)

    async def test_wrong_identity_and_failed_decisions(self):
        for bad in [dict(revision="r8"), dict(plan_id=None), dict(project_ref="other"),
                    dict(scope=dict(delivery="apply_selected", render=dict(WINDOW, recipient="local")))]:
            with self.assertRaises(RuntimeError):
                await self.start(**bad)
            self.assertEqual(self.call.await_count, 1)
        for rejected in [
            dict(state="candidate", round=1, plan_id="other"), dict(state="candidate", round=1, idempotency_key="other"),
            dict(state="candidate", round=1, project_ref="other"), dict(state="candidate", round=2),
            dict(state="expired", error="PLAN_EXPIRED"), dict(state="partial", error="CONFLICT"),
            dict(state="rejected", error="USER_DECLINED")]:
            await self.start()
            self.call.return_value = self.reply(**rejected)
            with self.assertRaises(RuntimeError):
                await self.a.hear([-4], clips="pair")
            self.trace(PREVIEW, APPLY)
        await self.start()
        self.call.side_effect = [self.reply("candidate", round=1,
                                 scope=dict(self.scope, render=dict(WINDOW, recipient="local")))]
        with self.assertRaises(RuntimeError):
            await self.a.hear([-3], clips="latest")
        self.trace(PREVIEW, APPLY)

    async def test_clip_provenance(self):
        for wrong in [dict(paired_round=0), dict(round=0), dict(project_ref="other"),
                      dict(plan_id="other"), dict(source="in_mix"), dict(track_ref="different"),
                      dict(monitor_gain_db=-3.5), dict(monitor_gain_db=None)]:
            await self.start()
            self.call.side_effect = [self.reply("candidate", round=1), self.clip(0, 1), self.clip(1, 1, **wrong)]
            with self.assertRaises(RuntimeError):
                await self.a.hear([-4], clips="pair")
            self.trace(PREVIEW, APPLY, LISTEN, LISTEN)


if __name__ == "__main__":
    unittest.main()
