"""Single measurements over stdio, the assembled Lua planner and a simulated worker. No REAPER."""
import asyncio
import json
from pathlib import Path
import sys
from unittest.mock import Mock, patch

from jsonschema import Draft202012Validator as Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from check_mcp_contract import project
from check_mcp_listen_once import IDENTITY, PLAN, POINT, READY, REQUEST, TAP
from check_mcp_temporary import event, fixture, request, transient
import check_mcp_stems_worker as worker
import server

LISTEN = dict(TAP, recipient="metrics_only", source="in_mix")
INTENT = dict(project_ref=project, listen=LISTEN)
WINDOW = dict(LISTEN, channels=2, sample_rate_hz=48000, end_ms=2550)
SCOPE = dict(render=WINDOW, max_rounds=0, duration_seconds=120, delivery="compare_only")
PREVIEW = dict(state="previewed", writes_performed=0, scope=SCOPE, window=WINDOW)
PENDING = dict(IDENTITY, state="awaiting_confirmation", metrics_only=True)
BASE = dict(valid=True, state="measured", frames=108000, rms_dbfs=-15, sample_peak_dbfs=-12, lr_correlation=1)
AUDIO = dict(POINT, model="reaper_offline", source="in_mix", baseline=BASE)
DONE = dict(PENDING, state="compared", selected_round=0, audio=AUDIO, cleanup_pending=False)
WIRE = "measureonce q,0,120,0,300,2250,b r,master,-,100,m"


class Host:
    def __init__(self, profile):
        self.done = False

    def query(self, cmd, ref=None, **kwargs):
        if cmd == "project":
            return dict(project_ref=project, read_only=False, auto_approve=True)
        if cmd == WIRE and ref == project:
            return dict(PREVIEW, plan_id=PLAN, confirmation="required", listen_once=True)
        if cmd == f"apply {PLAN} listen1":
            return (DONE if self.done else PENDING).copy()
        if cmd == "status listen1":
            self.done = True
            return DONE.copy()
        if cmd == f"clipbin {PLAN} listen1 0 0":
            return {"error": "AUDIO_NOT_AUTHORIZED"}
        raise AssertionError(cmd)  # no select, sharing or fallback commands


async def sdk(light):
    params = StdioServerParameters(command=sys.executable, args=[
        "-B", "-X", "utf8", str(Path(__file__).resolve()), "serve"] + (["light"] if light else []))
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(name, args, error=None):
            response = await client.call_tool("marine_" + name, args)
            data = response.structuredContent
            assert response.isError == bool(error) and data.get("error") == error, data
            assert len(response.content) == 1 and json.loads(response.content[0].text) == data
            return data

        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert len(tools) == 11 and "metrics_only" in tools[server.PREVIEW].description
        definitions = (await call("project_get", dict(definitions=["scope", "listen"])))["definitions"]
        Validator(definitions["listen"]).validate(LISTEN)
        assert definitions["listen"]["properties"]["recipient"]["default"] == "local"
        invalid = dict(SCOPE, render=LISTEN)
        assert not Validator(definitions["scope"]).is_valid(invalid)
        bad = await call("changes_preview", dict(project_ref=project, operations=[], scope=invalid), "INVALID_ARGUMENTS")
        assert bad["path"] == ["scope", "render", "recipient"] and "metrics_only" in bad["reason"]
        preview = await call("changes_preview", INTENT)
        assert preview["window"] == WINDOW and preview["confirmation"] == "required"
        assert await call("changes_apply", REQUEST) == DONE
        for full in (False, True):
            assert await call("changes_apply", dict(REQUEST, full=full)) == DONE
            lookup = dict(idempotency_key="listen1", full=full, wait_ms=1000)
            result = await call("changes_status", lookup)
            assert result.pop("status_elapsed_ms") >= 0 and result == DONE
        await call("audio_listen", dict(REQUEST, round=0), "AUDIO_NOT_AUTHORIZED")


async def guards():
    host = Mock()
    for row in (dict(error="BAD_QUERY"), dict(PREVIEW, scope=dict(SCOPE, delivery="apply_selected")),
                dict(PREVIEW, window=dict(WINDOW, recipient="local")), dict(PREVIEW, plan_id=PLAN, confirmation="automatic")):
        host.query.reset_mock()
        host.query.return_value = row
        failed = server.invoke(host, server.PREVIEW, INTENT)
        assert "error" in failed and "plan_id" not in failed
        host.query.assert_called_once_with(WIRE, project)
    host.query.return_value = PREVIEW.copy()  # READ still gets no plan
    assert server.invoke(host, server.PREVIEW, INTENT) == PREVIEW
    host.query.reset_mock()
    slow = dict(PENDING, state="rendering", retry_after_ms=10000)
    waiting = await server._deliver_listen(host, REQUEST, slow)
    assert "marine_changes_status" in waiting["next_step"] and not host.query.called
    asked = await server._deliver_listen(host, REQUEST, dict(PENDING, retry_after_ms=10000))
    assert "approval in REAPER" in asked["next_step"] and not host.query.called
    with patch.object(server, "checkpoint_if_cancelled", side_effect=asyncio.CancelledError()):
        try:
            await server._deliver_listen(host, REQUEST, PENDING)
            raise AssertionError("poll after cancellation")
        except asyncio.CancelledError:
            assert not host.query.called
    for replacement in (READY, dict(DONE, metrics_only=False), dict(DONE, project_ref="p_"+"0"*32),
                        dict(DONE, idempotency_key="other"), dict(error="HOST_BUSY")):
        host.query.reset_mock()
        host.query.return_value = replacement.copy()
        data = await server._deliver_listen(host, REQUEST, PENDING)
        assert data["state"] == "unknown" and "audio" not in data
        host.query.assert_called_once_with("status listen1")
    invalid_audio = [dict(AUDIO, **fields) for fields in (
        dict(position="post_fx"), dict(pre_roll_ms=301), dict(source="other"), dict(pcm16="secret"),
        dict(baseline=dict(BASE, frames=1)), dict(baseline=dict(BASE, rms_dbfs=None)),
        dict(baseline=dict(BASE, state="silent")), dict(baseline=dict(BASE, sample_peak_dbfs=float("inf"))))]
    for row in (dict(DONE, writes_performed=1), dict(DONE, selected_round=1), dict(DONE, cleanup_pending=None),
                dict(DONE, writes_performed=False), dict(DONE, selected_round=False), dict(PENDING, selected_round=0),
                dict(READY, metrics_only=True), *(dict(DONE, audio=a) for a in invalid_audio)):
        host.query.return_value = row
        status = server.invoke(host, "marine_changes_status", dict(idempotency_key="listen1"))
        assert status["error"] == "INVALID_RESPONSE" and "audio" not in status
    for state, error in (("cancelled", "CLIENT_STOPPED"), ("rejected", "SOURCE_CHANGED"), ("expired", "PLAN_EXPIRED")):
        host.query.return_value = dict(PENDING, state=state, error=error)
        result = await server._deliver_listen(host, REQUEST, PENDING)
        assert result["state"] == state and "audio" not in result
        if state == "cancelled":
            assert result["cancel_reason"] == error and "error" not in result
            assert server.invoke(host, "marine_changes_apply", dict(REQUEST, stop=True)) == result
        else:
            assert result["error"] == error
    pending = await server._deliver_listen(host, REQUEST, dict(DONE, cleanup_pending=True))
    assert "cleanup" in pending["next_step"] and pending["audio"] == AUDIO
    failed = dict(PENDING, state="rejected", error="SOURCE_CHANGED", cleanup_pending=True)
    assert "cleanup" in server._error_next_step(failed)["next_step"]
    for row in (dict(failed, audio=AUDIO), dict(failed, idempotency_key="another"), dict(failed, state="compared")):
        host.query.return_value = row.copy()
        status = server.invoke(host, "marine_changes_status", dict(idempotency_key="listen1"))
        assert status["error"] == "INVALID_RESPONSE" and "audio" not in status


def action():
    h = fixture()
    for position in ("master", "post_fx", "post_fader"):
        target = "-" if position == "master" else h.ids[2]
        args = dict(position=position, start_ms=125, duration_ms=97, recipient="metrics_only")
        if target != "-":
            args["track_ref"] = target
        spec = f"q,0,120,0,125,97 r,{position},{target},m"
        pre, proof = request(h, spec)
        assert "自动结束" in pre["confirmation_text"] and "不播放、不发送音频" in pre["confirmation_text"]
        host = Mock()
        host.query.return_value = pre
        assert server.invoke(host, server.PREVIEW, dict(project_ref=project, listen=args))["window"] == pre["window"]
        host.query.assert_called_once_with("measureonce " + spec, project)
        assert request(h, spec, "verify", proof)[1] == proof
        assert event(h, f"begin {proof} {spec}")["state"] == "authorized"
    for bad in (spec.replace("q,0,", "q,1,"), spec.replace("120,0,", "120,1,"), spec+" g,ignored"):
        request(h, bad, error="BAD_SCOPE")
    transient(h)
    request(h, spec, error="DECK_COMPARE_ACTIVE")
    for source in ("b", "p"):
        transient(h)
        explicit = spec.replace(" r,", f",{source} r,")
        _, proof = request(h, explicit)
        transient(h, gain=101)
        event(h, f"begin {proof} {explicit}", "SOURCE_CHANGED" if source == "b" else None)
        h.env.live = h.env.marker = ""
        request(h, explicit, "verify", proof, error="DECK_COMPARE_REQUIRED" if source == "b" else None)
    model = worker.Model()
    e = model.prepare(b"q,0,120,0,125,20 r,master,-,25,m", phase=b"begin")
    e.planned = worker.path(0, worker.ROOT)
    pcm = worker.samples(0, 2160)
    e.generated[e.planned] = worker.riff(worker.FMT, worker.chunk(b"data", pcm))
    assert model.run() == pcm[1200*8:] and e.commands == 1 and e.files[e.planned] is None


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        server.Bridge = Host
        asyncio.run(server.run(Path.cwd(), on_demand="light" in sys.argv))
    else:
        action()
        asyncio.run(guards())
        for mode in (False, True):
            asyncio.run(sdk(mode))
        print("PASS single measurements, both catalogs, planner, temporary sources, worker, errors and replays")
