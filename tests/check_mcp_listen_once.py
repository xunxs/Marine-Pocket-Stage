"""Exercise one-shot listening through the real stdio SDK and an in-memory bridge."""
import asyncio
import base64
import io
import json
from pathlib import Path
import sys
import wave
from unittest.mock import patch

from jsonschema import Draft202012Validator as Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from check_mcp_contract import project, track
import server

PLAN = "plan_" + "a"*32
REQUEST = dict(plan_id=PLAN, idempotency_key="listen1")
TAP = dict(position="master", start_ms=300, duration_ms=2250, pre_roll_ms=100)
POINT = dict(**TAP, sample_rate_hz=48000, channels=2)
AUDIO = dict(model="reaper_offline", baseline={"state": "measured"}, **POINT)
IDENTITY = dict(**REQUEST, listen_once=True, project_ref=project, writes_performed=0)
READY = dict(**IDENTITY, state="authorized", audio=AUDIO, scope=dict(
    delivery="compare_only", max_rounds=0, render=dict(**POINT, recipient="mcp_client")))
DONE = dict(**IDENTITY, state="compared", selected_round=0, audio=AUDIO)


class TestHost:
    def __init__(self, profile=None):
        self.calls = []
        self.done = False

    def query(self, cmd, ref=None):
        self.calls.append(cmd)
        if cmd == "project":
            return dict(project_ref=project, revision="r1", read_only=False)
        if cmd.startswith("audition "):
            assert cmd == "audition q,0,120,0,300,2250 r,master,-,100,1" and ref == project
            return dict(plan_id=PLAN, listen_once=True, state="previewed", writes_performed=0)
        if cmd.startswith("apply "):
            assert cmd == f"apply {PLAN} listen1"
            return DONE.copy() if self.done else dict(**IDENTITY, state="awaiting_confirmation")
        if cmd == "status listen1":
            return (DONE if self.done else READY).copy()
        if cmd.startswith(("clipbin ", "clip ")):
            return {"error": "AUDIO_NOT_AUTHORIZED"}
        if cmd.startswith("cliponce "):
            assert not self.done
            i = int(cmd.split()[-1])
            assert cmd == f"cliponce {PLAN} listen1 0 {i}" and i in (0, 1)
            n = 96000 if not i else 12000
            return dict(**POINT, project_ref=project, round=0, paired_round=0, frames=108000,
                        monitor_gain_db=-1.0, offset_frames=96000*i, pcm16=b"\x07\x00"*2*n)
        assert cmd == f"select {PLAN} listen1 0" and not self.done
        self.done = True
        return dict(DONE, closed_now=True)


async def sdk(light):
    params = StdioServerParameters(command=sys.executable,
        args=["-B", str(Path(__file__).resolve()), "serve"] + (["light"] if light else []))
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(name, params, error=None, audio=False):
            reply = await client.call_tool("marine_" + name, params)
            data = reply.structuredContent
            assert reply.isError == bool(error) and data.get("error") == error, data
            assert data == json.loads(reply.content[0].text)
            assert len(reply.content) == 1 + int(audio)
            if audio:
                with wave.open(io.BytesIO(base64.b64decode(reply.content[1].data))) as wav:
                    assert (wav.getframerate(), wav.getnchannels(), wav.getnframes()) == (48000, 2, 108000)
                    assert wav.readframes(108000) == b"\x07\x00"*216000
            return data

        # Direct use never requires listing or a prior lookup.
        intent = dict(project_ref=project, listen=dict(TAP, recipient="mcp_client"))
        approved = await call("changes_preview", intent)
        assert approved["plan_id"] == PLAN and approved["writes_performed"] == 0
        res = await call("changes_apply", REQUEST, audio=True)
        assert res == dict(DONE, frames=108000, monitor_gain_db=-1.0, format="PCM16")
        for name, args in [("changes_apply", REQUEST), ("changes_status", {"idempotency_key": "listen1"})]:
            history = await call(name, args)
            assert history["state"] == "compared" and "closed_now" not in history

        catalog = {t.name: t for t in (await client.list_tools()).tools}
        assert len(catalog) == 11 and [k for k, t in catalog.items() if not t.annotations.readOnlyHint] == ["marine_changes_apply"]
        schema = Validator(catalog[server.PREVIEW].inputSchema)
        schema.validate(intent)
        assert "catalog_mode" not in await call("project_get", {})
        info = await call("project_get", {"full": True})
        assert info["catalog_mode"] == ("on_demand" if light else "full") and "definitions" not in info
        defs = (await call("project_get", dict(definitions=["listen", "scope"])))["definitions"]
        assert set(defs) == {"listen", "scope"} and "position" in defs["scope"]["description"]
        Validator(defs["listen"]).validate(intent["listen"])
        measure = catalog["marine_audio_measure"]
        assert measure.inputSchema["properties"]["position"]["enum"] == ["pre_fx"]
        window = dict(project_ref=project, track_refs=[track], position="post_fx", start_ms=510, duration_ms=64)
        refused = await call("audio_measure", window, "INVALID_ARGUMENTS")
        assert refused["path"] == ["position"]
        for hint in (measure.description, refused["reason"]):
            assert all(k in hint for k in ("pre_fx", "listen", "scope.render", "post_fx"))
        props = defs["listen"]["properties"]
        assert "post_fx" in props["position"]["description"]
        assert "start_ms" in props["pre_roll_ms"]["description"]
        for tap in ("post_fx", "post_fader"):
            Validator(defs["listen"]).validate(dict(TAP, position=tap, track_ref=track))
        old = dict(delivery="compare_only", max_rounds=0, duration_seconds=30)
        window = dict(start_ms=0, duration_ms=2000)
        for extra, path in [
            (dict(operations=[], scope=old), ["scope", "render"]),
            (dict(operations=[], scope=dict(old, render=window)), ["scope", "render", "position"]),
            (dict(listen=window), ["listen", "position"]),
            (dict(listen=dict(TAP, track_ref=track)), ["listen"]),
            (dict(listen=dict(TAP, position="post_fx")), ["listen"]),
            (dict(listen=dict(TAP, recipient="cloud")), ["listen", "recipient"]),
            (dict(listen=dict(TAP, pre_roll_ms=301)), ["listen", "pre_roll_ms"]),
            (dict(listen=TAP, operations=[]), ["listen"]),
            (dict(listen=TAP, scope=old), ["listen"]),
        ]:
            data = await call("changes_preview", dict(project_ref=project, **extra), "INVALID_ARGUMENTS")
            assert data["state"] == "rejected" and data["writes_performed"] == 0 and data["path"] == path, data
            assert f'definitions=["{path[0]}"]' in data["next_step"]
            if path[-1] in ("render", "position"):
                assert all(t in data["reason"] for t in ("master", "track_ref", "post_fader", "post_fx"))


async def guards():
    b = TestHost()
    local = dict(READY, scope=dict(READY["scope"], render=dict(POINT, recipient="local")))
    data = await server._deliver_listen(b, REQUEST, local)
    assert data["state"] == "authorized" and "播放片段" in data["next_step"] and not b.calls
    assert all(k in data["next_step"] for k in ("audio.baseline", "select_round", "结束试听"))
    with patch.object(b, "query", return_value=local.copy()) as lookup:
        status = server.invoke(b, "marine_changes_status", {"idempotency_key": "listen1"})
        lookup.assert_called_once_with("status listen1")
        assert status["next_step"] == data["next_step"]
    pending = dict(IDENTITY, state="rendering", retry_after_ms=10000)
    assert (await server._deliver_listen(b, REQUEST, pending))["state"] == "rendering" and not b.calls
    for bad in (dict(READY, plan_id="plan_"+"e"*32), dict(READY, idempotency_key="other"),
                dict(READY, scope=dict(READY["scope"], max_rounds=1)),
                dict(READY, scope=dict(READY["scope"], delivery="apply_selected")),
                dict(READY, audio=dict(AUDIO, duration_ms=2251)), dict(READY, listen_once=False)):
        assert (await server._deliver_listen(b, REQUEST, bad))["error"] == "INVALID_RESPONSE"
    assert not b.calls
    manual = TestHost()
    closed = server.invoke(manual, "marine_changes_apply", dict(REQUEST, select_round=0))
    assert closed == DONE and manual.calls == [f"select {PLAN} listen1 0"]
    assert server.listen(b, dict(REQUEST, round=0))["error"] == "AUDIO_NOT_AUTHORIZED"
    assert b.calls.pop() == f"clipbin {PLAN} listen1 0 0"
    with patch.object(b, "query", return_value={"error": "BAD_QUERY"}) as probe:
        assert (await server._deliver_listen(b, REQUEST, READY))["error"] == "BAD_QUERY"
        probe.assert_called_once_with(f"cliponce {PLAN} listen1 0 0")
    blocked = dict(IDENTITY, state="rejected", error="RENDERER_DIALOG_BLOCKED",
                   details={"window_title": "VST Plug-in Scan"})
    with patch.object(server, "invoke", return_value=blocked):
        res = await server._deliver_listen(b, REQUEST, dict(IDENTITY, state="rendering"))
        assert "VST scan" in res["next_step"] and res["error"] == blocked["error"]
    for failed in ("cliponce", "select", "changed", "race"):
        host = TestHost()
        original = host.query

        def interrupt(cmd, ref=None):
            if cmd.startswith(failed):
                return {"error": "HOST_BUSY"}
            data = original(cmd, ref)
            if failed == "changed" and cmd.startswith("cliponce"):
                data["position"] = "post_fx"
            if failed == "race" and cmd.startswith("select"):
                data.pop("closed_now")
            return data

        host.query = interrupt
        res = await server._deliver_listen(host, REQUEST, READY)
        assert isinstance(res, dict) and ((res.get("error") is not None) if failed != "race" else res["state"] == "compared")
        assert host.done == (failed == "race")
    with patch.object(server, "checkpoint_if_cancelled", side_effect=[None, asyncio.CancelledError()]):
        try:
            await server._deliver_listen(b, REQUEST, READY)
            raise AssertionError("missed cancellation")
        except asyncio.CancelledError:
            assert len(b.calls) == 2 and not b.done


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        server.Bridge = TestHost
        asyncio.run(server.run(Path.cwd(), on_demand="light" in sys.argv))
    else:
        for flag in (False, True):
            asyncio.run(sdk(flag))
        asyncio.run(guards())
        print("PASS one-shot listen, both catalogs, explicit targets, identity, replays and cancellation")
