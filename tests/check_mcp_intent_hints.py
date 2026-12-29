"""Public intent, audition defaults and refusal hints. No live bridge or DAW."""
from copy import deepcopy

from jsonschema import Draft202012Validator as Validator

from check_mcp_contract import Capture, fx, project, track
from check_mcp_discovery import op, plan
import server

PREVIEW, APPLY, FX = server.PREVIEW, "marine_changes_apply", "marine_fx_list"
WINDOW = dict(start_ms=0, duration_ms=2550)
TAP = dict(WINDOW, position="master")
DEFAULTS = dict(max_rounds=1, duration_seconds=120, delivery="compare_only")
PARAM = op("fx.set_param")
TARGET = dict(fx_ref=fx, param_ref=PARAM["param_ref"], op="fx.set_param")


def listings():
    names = ["item.edit_notes", "scope", "fx.set_param", "listen"]
    for writable in (False, True):
        defs = server.invoke(Capture(writable), "marine_project_get", dict(definitions=names))["definitions"]
        assert list(defs) == names
        for compact in (False, True):
            tools = {t.name: t for t in server.catalog_for(writable, compact)}
            assert len(tools) == (11 if writable else 8)
            assert tools[FX].annotations.readOnlyHint and tools[PREVIEW].annotations.readOnlyHint
            assert (APPLY in tools) == writable
            timeline = tools["marine_timeline_get"].description.split("view=selected_notes", 1)[1]
            assert 'marine_project_get definitions=["item.edit_notes","scope"]' in timeline[:240]
            for help_text in [tools[PREVIEW].description, defs["scope"]["description"]] + (
                    [tools[APPLY].description] if writable else []):
                for word in ("apply", "proposal", "candidate", "select_round=0", "original", "completed",
                             "compare_only", "apply_selected", "listen"):
                    assert word in help_text, word
            for help_text in (tools[PREVIEW].description, defs["scope"]["description"]):
                for word in ("scope.render", "position", "fx.set_param", "metrics_only", "recipient=mcp_client"):
                    assert word in help_text
            assert "without a proposal" in defs["fx.set_param"]["description"]
            assert "authorization" in defs["listen"]["description"]
            for args in (plan(PARAM), plan(PARAM, scope=dict(render=TAP)), dict(project_ref=project, listen=TAP)):
                Validator(tools[PREVIEW].inputSchema).validate(args)
    print("READ and write catalogs, compact and full, optional joint lookup and write boundaries OK")


def auditions():
    schema = Validator(next(t.inputSchema for t in server.catalog_for(True) if t.name == PREVIEW))
    rename, gain, note = op("track.rename"), op("track.set_gain"), op("item.edit_notes")
    choices = [PARAM, dict(TARGET, value_display="0.003 secs"), dict(TARGET, range_normalized=[.1, .2]),
               op("fx.set_bypass"), gain, dict(op="track.set_gain", track_ref=track, delta_db_range=[-2, 1]),
               note, op("item.replace_midi"), op("item.insert_midi")]

    def wire(steps, scope):
        args = plan(*steps, scope=scope)
        saved = deepcopy(args)
        schema.validate(args)
        out = server.invoke(Capture(True), PREVIEW, args)
        assert args == saved
        return out["command"]

    for steps in [[s] for s in choices] + [[rename, PARAM], [gain, PARAM, note]]:
        short = wire(steps, dict(render=TAP))
        assert short.startswith("batch q,1,120,0,0,2550 r,master,-,0 ")
        assert short == wire(steps, dict(DEFAULTS, render=TAP))
        other = dict(WINDOW, position="post_fader", track_ref=track, recipient="mcp_client")
        assert wire(steps, dict(render=other, max_rounds=3, delivery="apply_selected")).startswith(
            f"batch q,3,120,1,0,2550 r,post_fader,{track},1 ")
        rejected = server.invoke(None, PREVIEW, plan(*steps, scope=dict(render=TAP, max_rounds=0)))
        assert rejected["path"] == ["scope", "max_rounds"] and rejected["writes_performed"] == 0
    assert wire([gain], dict(DEFAULTS, render=WINDOW)).startswith("batch q,1,120,0,0,2550 g,")
    assert wire([PARAM], DEFAULTS).startswith("batch q,1,120,0,0,0 p,")
    assert server.invoke(Capture(True), PREVIEW, plan(PARAM))["command"].startswith("batch p,")
    for steps in ([], [rename], [op("fx.add")], [op("fx.add"), PARAM], [op("item.edit_pitch_bend")]):
        assert not schema.is_valid(plan(*steps, scope=dict(render=TAP)))
    for invalid in (WINDOW, dict(TAP, recipient="metrics_only"), dict(TAP, track_ref=track),
                    dict(TAP, position="post_fx"), dict(TAP, position="pre_fx")):
        assert not schema.is_valid(plan(PARAM, scope=dict(render=invalid)))
    assert not schema.is_valid(plan(PARAM, scope=dict(render=TAP, delivery="write")))
    assert not schema.is_valid(plan(PARAM, listen=TAP))
    print("Fixed and variable controls, MIDI, mixed plans, local and shared taps, legacy and invalid forms OK")


def parameter_pages():
    page = dict(project_ref=project, fx_ref=fx, limit=64, search="time")
    for compact in (False, True):
        schema = Validator(next(t.inputSchema for t in server.catalog_for(True, compact) if t.name == FX))
        for extra in ({}, dict(state=True), dict(names_only=True), dict(names_only=True, state=False),
                      dict(display_at=[0]), dict(display_at=[0, .5, 1], state=True),
                      dict(display_at=[n/7 for n in range(8)])):
            schema.validate(dict(page, **extra))
        for values in ([], [0, 0.0], [True], ["0"], [-.1], [1.01], [n/8 for n in range(9)]):
            args = dict(page, display_at=values)
            rejected = server._argument_error(FX, args, next(schema.iter_errors(args)))
            assert rejected["path"][0] == "display_at" and "normalized" in rejected["reason"]
        for args in (dict(page, names_only=False), dict(page, names_only=True, state=True),
                     dict(page, names_only=True, display_at=[0]), dict(project_ref=project, installed={}, names_only=True),
                     dict(project_ref=project, track_refs=[track], display_at=[.5])):
            rejected = server._argument_error(FX, args, next(schema.iter_errors(args)))
            assert rejected["path"][0] in ("names_only", "display_at") and "fx_ref" in rejected["reason"]
        assert schema.is_valid(dict(page, names_only=True, limit=512))
        assert not schema.is_valid(dict(page, names_only=True, limit=513))
        assert not schema.is_valid(dict(page, limit=65))
        assert not schema.is_valid(dict(page, display_at=[.5], limit=65))
        assert not schema.is_valid(dict(project_ref=project, installed={}, limit=65))
    print("Optional FX page fields, bounds, exclusivity, absent flags and paging OK")


def hints():
    def refused(code, args, **details):
        reply = dict(error=code, state="rejected", writes_performed=0, **details)
        out = server._preview_guidance(server._error_next_step(reply), args)
        assert out == {**reply, "next_step": out["next_step"]}
        return out["next_step"]

    positioned = plan(PARAM, scope=dict(render=TAP))
    for code in ("EMPTY_SCOPE", "RENDER_REQUIRES_GAINS"):
        hint = refused(code, plan(PARAM, scope=DEFAULTS))
        assert "scope.render" in hint and "position" in hint and "range_normalized" not in hint
    assert "builds" in refused("EMPTY_SCOPE", positioned)
    assert "rename alone" in refused("EMPTY_SCOPE", plan(op("track.rename"), scope=DEFAULTS))
    for code in ("BAD_DISPLAY_VALUE", "DISPLAY_UNIT_UNAVAILABLE", "DISPLAY_NOT_MONOTONIC",
                 "DISPLAY_NOT_REPRESENTABLE", "DISPLAY_OUT_OF_RANGE"):
        hint = refused(code, positioned, nearest="private", unit="ms", min=0, max=1)
        assert "value_normalized" in hint and "display_at" in hint and "private" not in hint
        envelope = dict(op="envelope.write", lane="fx", unit="display", start_ms=0, end_ms=300,
                        fx_ref=fx, param_ref=TARGET["param_ref"], points=[dict(time_ms=0, value="3 ms", shape="linear")])
        env = refused(code, plan(PARAM, envelope), operation_index=2)
        assert "fx_raw" in env and "value_normalized" not in env
        assert refused(code, positioned, next_step="host") == "host"
        for state in ("unknown", "partial"):
            assert "Do not replay" in server._error_next_step(dict(error=code, state=state))["next_step"]
    print("Display and scope refusals, envelope units, retained host evidence and recovery precedence OK")


if __name__ == "__main__":
    listings()
    auditions()
    parameter_pages()
    hints()
