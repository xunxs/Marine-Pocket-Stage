"""On-demand FX latency using the real encoder and read Action, without a host."""
from contextlib import redirect_stdout
from io import StringIO

from check_mcp_fx_budget import Model, Scene, SCHEMAS, invoke


def check():
    api = Model()
    listing = SCHEMAS["marine_fx_list"]

    def stage(layout, n):
        with redirect_stdout(StringIO()):
            api.stage(Scene(layout, n))
        return api.ids[2]

    def query(**options):
        args = dict(project_ref=api.project, **options)
        listing.validate(args)
        return invoke(api, "marine_fx_list", args)

    def tree(*tracks):
        return query(track_refs=list(tracks), latency=True)

    voice = stage("master", 2)
    listing.validate(dict(project_ref=api.project, track_refs=["master", voice], latency=True))
    for invalid in (dict(installed={}, latency=True), dict(track_refs=[voice], latency="true"),
                    dict(track_refs=["master", "master"]), dict(track_refs=["master"], limit=1)):
        assert not listing.is_valid(dict(project_ref=api.project, **invalid))
    for tool, extra in (("marine_routing_get", {}),
                        ("marine_audio_measure", dict(start_ms=0, duration_ms=20, position="pre_fx"))):
        args = dict(project_ref=api.project, track_refs=[voice], **extra)
        SCHEMAS[tool].validate(args)
        assert not SCHEMAS[tool].is_valid(dict(args, track_refs=["master"]))

    api.lua.execute("""
        local r=reaper
        local cfg=r.TrackFX_GetNamedConfigParm
        reads,rates=0,0
        hz,raw="48000","0"
        function r.GetAudioDeviceInfo(k)
          assert(k=="SRATE")
          rates=rates+1
          return not failRate,hz
        end
        function r.GetSetProjectInfo(p,k,v,set)
          assert(not set)
          if k=="PROJECT_SRATE_USE" then return auto and 0 or 1 end
          assert(k=="PROJECT_SRATE" and not auto)
          return 44100
        end
        function r.TrackFX_GetNamedConfigParm(t,i,k)
          if k~="pdc" then return cfg(t,i,k) end
          reads=reads+1
          if replaceFx then t.nodes[i].guid="changed" end
          if t.identity==0 then return true,"3138" end
          return not fail,raw
        end
        function r.TrackFX_GetEnabled(t,i) return not (bypass==i) end
        local offline=r.TrackFX_GetOffline
        function r.TrackFX_GetOffline(t,i)
          if missing~=i then return offline(t,i) end
        end
    """)
    env = api.env
    default = query(track_refs=[voice])
    assert query(track_refs=[voice], latency=False) == default
    assert "pdc_samples" not in default["tracks"][0]["fx"][0] and "latency" not in default
    assert env.reads == env.rates == 0 and api.probe["master"] == 0
    result = tree("master", voice)
    assert env.reads == 2 and env.rates == 1
    assert result["latency"] == dict(device_sample_rate_hz=48000, project_rate_setting_hz=44100)
    master, track = result["tracks"]
    assert master["master"] and master["number"] == 0 and track["track_ref"] == voice
    main, fx = master["fx"][0], track["fx"][0]
    assert main["pdc_samples"] == 3138 and fx["pdc_samples"] == 0
    assert tree(voice, "master")["tracks"] == [track, master]
    assert not listing.is_valid(dict(project_ref=api.project, fx_ref=main["fx_ref"]))
    edit = dict(op="fx.set_bypass", fx_ref=main["fx_ref"], bypassed=True)
    SCHEMAS["marine_changes_preview"].validate(dict(project_ref=api.project, operations=[dict(edit, fx_ref=api.fx)]))
    assert not SCHEMAS["marine_changes_preview"].is_valid(dict(project_ref=api.project, operations=[edit]))
    env.auto = True
    assert tree("master")["latency"] == dict(device_sample_rate_hz=48000)
    assert api.probe["tracks"] == 0
    env.auto = False

    for env.fail, env.raw in ((True, "0"), (False, ""), (False, "-5"), (False, "2.4"),
                              (False, "1e8"), (False, "9"*21), (False, "NaN")):
        row = tree(voice)["tracks"][0]["fx"][0]
        assert "pdc_samples" not in row and row["pdc_unavailable"] == "unknown"
    env.raw = "82"
    for env.failRate, env.hz in ((True, "48000"), (False, "0"), (False, "-1"), (False, "nan"), (False, "1e6")):
        result = tree(voice)
        assert "device_sample_rate_hz" not in result["latency"]
        assert result["latency"]["device_rate_unavailable"] and result["tracks"][0]["fx"][0]["pdc_samples"] == 82
    env.hz = "48000"
    voice = stage("nested", 4)
    rows = tree(voice)["tracks"][0]["fx"]
    assert [f["pdc_samples"] for f in rows] == [82]*4
    assert rows[-1]["parent_fx_ref"] == rows[-2]["fx_ref"]
    env.bypass = 1
    children = tree(voice)["tracks"][0]["fx"][1:]
    assert children[0]["bypassed"] and not children[-1]["ancestors_enabled"]
    assert all("pdc_samples" not in f and f["pdc_unavailable"] == "inactive" for f in children)
    env.bypass = None
    env.missing = 1
    children = tree(voice)["tracks"][0]["fx"][1:]
    assert all("pdc_samples" not in f and f["pdc_unavailable"] == "unknown" for f in children)
    env.missing = None
    t = env.reaper.GetTrack(None, 1)
    t.nodes[0].offline = True
    assert tree(voice)["tracks"][0]["fx"][0]["pdc_unavailable"] == "inactive"
    assert query(fx_ref=api.fx, latency=True)["error"] == "FX_OFFLINE"
    t.nodes[0].offline = False
    t.I_FXEN = 0
    assert all(f["pdc_unavailable"] == "inactive" for f in tree(voice)["tracks"][0]["fx"])
    t.I_FXEN = 1
    args = dict(fx_ref=api.fx, limit=1, search="Control")
    cursor = query(**args)["next_cursor"]
    before = env.reads
    env.raw = "108"
    page = query(**args, cursor=cursor, latency=True, full=True, state=True)
    row = page["tracks"][0]["fx"][0]
    assert row["pdc_samples"] == 108 and env.reads == before+1 and len(row["parameters"]) == 1
    assert query(fx_ref=api.fx, cursor=cursor, latency=True)["error"] == "STALE_CURSOR"
    env.replaceFx = True
    assert tree(voice)["error"] == "SNAPSHOT_CHANGED"
    env.replaceFx = False
    stage("wide", 1)
    assert len(tree("master", *list(api.ids.values())[:79])["tracks"]) == 80
    voice = stage("master", 513)
    assert len(tree("master")["tracks"][0]["fx"]) == 512
    assert tree("master", voice)["error"] == "RESULT_TOO_LARGE"
    print("FX latency: defaults, READ scope, master, status, invalid reports, cursor, identity and shared limits OK")


if __name__ == "__main__":
    check()
