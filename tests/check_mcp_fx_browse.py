"""Discover and format controls through the public encoder and assembled Action. No DAW."""
from contextlib import redirect_stdout
from io import StringIO
import json
import re
from math import inf, nan

from check_mcp_fx_budget import Model, Scene, SCHEMAS, invoke
from marine_preview import packed


def browse():
    api = Model()
    with redirect_stdout(StringIO()):
        api.stage(Scene("wide", 1, params=2986))
    base = dict(project_ref=api.project, fx_ref=api.fx)
    schema = SCHEMAS["marine_fx_list"]
    api.lua.execute(r"""
        local r=reaper
        writes,formats=0,0
        function r.TrackFX_SetParamNormalized() writes=writes+1; error("never turn a knob") end
        function r.TrackFX_GetParamName(t,i,k)
          if k==0 or k==1 then return true,"Twin" end
          if k==2 then return true,"D:\\private\\path" end
          if k==300 and replaced then return true,"New" end
          return true,"Control "..k
        end
        function r.TrackFX_GetFormattedParamValue() return true,"live only" end
        function r.TrackFX_FormatParamValueNormalized(t,i,k,x)
          formats=formats+1
          if k==0 then return true,("%.3f secs"):format(x*x) end
          if k==1 and x==0 then error("unsupported") end
          if k==1 and x==1 then return true,"D:\\private\\path" end
          if k==1 and x==.25 then return true,"abc\nxyz" end
          return false,""
        end
        function r.GetAudioDeviceInfo() return true,"48000" end
        function r.GetSetProjectInfo() return 0 end
    """)

    def get(**opts):
        args = dict(base, **opts)
        schema.validate(args)
        data = invoke(api, "marine_fx_list", args)
        # The native transport rejects punctuation outside this command alphabet.
        assert re.fullmatch(r"[0-9A-Za-z_ ,\-]+", api.env.request)
        return data

    def rows(data):
        return data["tracks"][0]["fx"][0]["parameters"]

    plain = get(names_only=True, limit=64, full=True, latency=True)
    assert plain["total"] == 2986 and plain["latency"]["device_sample_rate_hz"] == 48000
    assert rows(plain)[:3] == [dict(index=0, name="Twin"), dict(index=1, name="Twin"),
                               dict(index=2, name="[hidden]")]
    assert all(set(r) == {"index", "name"} for r in rows(plain))
    assert not api.probe["values"] and not api.env.formats
    cursor, indices = {}, []
    for _ in range(6):
        names = get(names_only=True, limit=512, **cursor)
        assert not api.probe["values"] and not api.env.formats
        indices += [r["index"] for r in rows(names)]
        cursor = {"cursor": names["next_cursor"]} if "next_cursor" in names else {}
    assert not cursor and indices == list(range(2986))
    assert rows(get(cursor=plain["next_cursor"], limit=1))[0]["index"] == 64
    assert get(cursor=plain["next_cursor"], search="other")["error"] == "STALE_CURSOR"
    api.env.replaced = True
    assert get(cursor=plain["next_cursor"], names_only=True)["error"] == "STALE_CURSOR"
    api.env.replaced = False
    assert "names_only" in get(search="absent")["next_step"]
    assert rows(get(names_only=True, search="twiN")) == rows(plain)[:2]
    detail = rows(get(search="Twin"))
    assert detail[0]["param_ref"] != detail[1]["param_ref"] and detail[1]["display"] == "live only"
    positions = [.25, 0, 1., .08408964152537146]
    a, b = rows(get(search="Twin", state=True, latency=True, display_at=positions))
    assert [a.pop("display_at"), b.pop("display_at")] == [
        [dict(value_normalized=x, display=f"{x*x:.3f} secs") for x in positions],
        [dict(value_normalized=x, unavailable=True) for x in positions]]
    assert [a, b] == detail and api.env.writes == 0
    protected = rows(get(search="Control 2983", display_at=[0, 1]))[0]
    assert protected["blocked_reason"] == "USE_FX_BYPASS"
    assert "display_at" not in rows(get(limit=1))[0]

    class NoRequest:
        def query(self, *args):
            raise AssertionError("invalid display request reached host")

    for bad in ([], [-.01], [1.01], [True], [0, -0.0], [None], [inf], [nan], [i/8 for i in range(9)]):
        assert invoke(NoRequest(), "marine_fx_list", dict(base, display_at=bad))["error"] == "BAD_QUERY"
    prefix = f"fx {api.fx.split('_fx_')[0]} {api.fx} 0 1 - "
    for bad in (prefix.replace(" 0 1 - ", " 0 65 - "), prefix.replace(" 0 1 - ", " 0 513 - ") + "names"):
        assert api.query(bad, api.project)["error"] == "BAD_QUERY"
    for bad in ["names names", "at,", "at,00", "at,," + packed([0]), "at," + packed([0, 0]),
                "at," + packed([nan]), "at," + packed([inf]), "at," + packed([1.1]),
                "at," + packed([i/8 for i in range(9)]), "- - state names"]:
        assert api.query(prefix + bad, api.project)["error"] in ("BAD_QUERY", "BAD_VALUES"), bad
    assert not api.env.writes


def intent():
    from check_mcp_fixed_fx import fixture, reset, edits, plan, write, query, patch, preview, g, lua
    fixture()
    page = reset()
    ops = edits()
    lua.execute("""
        function reaper.TrackFX_FormatParamValueNormalized(t,i,k,v)
          return true,("%.3f secs"):format(v*v)
        end
    """)
    _, _, fixed = plan(*ops[:2], options=write)
    first = fixed["confirmation_text"].splitlines()[0]
    assert "选原版不改工程" in first and "选定已完成" in first
    _, _, listen = plan(*ops[:2])
    assert "禁止写回" in listen["confirmation_text"].splitlines()[0]
    r = dict(ops[0])
    del r["value_normalized"]
    r["range_normalized"] = [.25, .75]
    cmd, proof, ranged = plan(r, options=write)
    slot, = ranged["scope"]["ranges"]
    assert (slot["display_at_min"], slot["display_at_max"]) == ("0.062 secs", "0.562 secs")
    assert "两端显示" in ranged["confirmation_text"]
    bad = dict(ops[1])
    del bad["value_normalized"]
    bad["value_display"] = "2000 ms"
    body = preview([ops[0], bad])["command"].removeprefix("batch ")
    err = json.loads(query("prepare " + body))
    assert err["error"] == "DISPLAY_OUT_OF_RANGE" and err["operation_index"] == 2
    assert err["param_ref"] == bad["param_ref"] and err["fx_ref"] == bad["fx_ref"]
    assert err["display_before"] == "0.040 secs" and err["nearest"] == "1.000 secs"
    lua.execute("""
        local fmt=reaper.TrackFX_FormatParamValueNormalized
        function reaper.TrackFX_FormatParamValueNormalized(t,i,k,v)
          if v==.75 then return true,"1.232 secs" end
          return fmt(t,i,k,v)
        end
    """)
    assert json.loads(query(f"verify {proof} {cmd}"))["error"] == "PLAN_CHANGED"
    note = patch(page, shift_ms_range=[-30, 40], velocity_delta_range=[-5, 2])
    _, _, data = plan(note, options=write)
    assert data["changes"][0]["example_at"] == "range_min"
    assert "范围下限示例" in data["confirmation_text"] and g.setsFx == 0


if __name__ == "__main__":
    browse()
    intent()
    print("FX name pages, read-only probes, scope, refusal, approval evidence and range examples OK")
