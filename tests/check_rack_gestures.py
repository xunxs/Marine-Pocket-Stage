"""Exercise MIX faders, temporary isolation, A/B and macro writes offline."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_rack_focus import HOST, RACK, TREE, build_panel, gfx


GESTURES = r"""
H.params,H.ends=0,0
local r=reaper
local function node(idx) return H.node(r.TrackFX_GetFXGUID(nil,idx)) end
function r.GetTrackAutomationMode() return H.auto or 0 end
function r.GetGlobalAutomationOverride() return H.override or -1 end
function r.GetFXEnvelope(_,idx) if H.env==node(idx).id then return {} end end
function r.TrackFX_GetParamIdent(_,idx)
  if H.numbered==node(idx).id then return true,"42" end
  return true,H.stepped==node(idx).id and "gain" or ":wet"
end
function r.TrackFX_GetParamFromIdent(_,idx,key)
  if H.numbered==node(idx).id and key=="42" then return 0 end
  if H.stepped==node(idx).id then return key=="gain" and 0 or -1 end
  return key==":wet" and 0 or -1
end
function r.TrackFX_GetEnabled(_,idx)
  return not (r.TrackFX_GetFXGUID(nil,idx) and node(idx).off)
end
function r.TrackFX_SetEnabled(_,idx,on)
  if not H.deny then node(idx).off=not on;H.version=H.version+1 end
end
function r.MarkProjectDirty() H.saved=(H.saved or 0)+1 end
local command=r.Main_OnCommand
function r.Main_OnCommand(id,flags)
  H.observed={id=id,main=H.node("Main").wet,wet=H.node("Wet").wet}
  command(id,flags)
end
function reaper.TrackFX_SetParamNormalized(_,idx,key,v)
  local n=node(idx)
  assert(key==0 or n.id=="Post" and key==5)
  H.params=H.params+1
  if H.reject==n.id or H.rejectRestore==n.id and v==.7 then return false end
  if H.skip==n.id then return true end
  n.wet=H.stepped==n.id and math.floor(v*4+.5)/4 or v
  H.version=H.version+1
  return true
end
function reaper.TrackFX_EndParamEdit(_,idx,key)
  assert(key==0 or node(idx).id=="Post" and key==5)
  H.ends=H.ends+1
end
local get=reaper.TrackFX_GetNamedConfigParm
function reaper.TrackFX_GetNamedConfigParm(t,idx,key)
  if H.mix and key=="fx_ident" and (idx==H.node("Verb").idx or idx==H.node("Post").idx) then
    return true,"MarinePocketStage/RackOutput_v1.jsfx"
  end
  return get(t,idx,key)
end
function reaper.TrackFX_GetParam(_,idx,key)
  return H.state[key] or 0
end
"""


def exercise(root):
    script = root / build_panel.SCRIPT
    entry = "last_draw = reaper.time_precise()\nloop()"
    code = build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry)
    script.write_text(code, encoding="utf8")
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + HOST + RACK + TREE + GESTURES):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1580, 880), auto_dock=False)
    h, work, fit = p.H, p.H.work, p.H.fit
    h.root = str(root)
    rack = work.fxRack

    def step(x=-10, y=-10, cap=0, ch=0):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(.09)
        assert not h.err, h.err

    def start(serial=False, size=(1580, 880)):
        if work.activeRack:
            rack.close(work.activeRack)
        h.reset(serial)
        h.flags = 7
        h.params, h.ends, h.saved = 0, 0, 0
        h.override, h.auto, h.env, h.deny, h.reject = None, None, None, None, None
        h.skip, h.observed = None, None
        h.numbered, h.stepped, h.rejectRestore = None, None, None
        p.dock_size = size
        p.resize(*size)
        s = rack.new(h.tracks[1])
        rack.open(s, "Root")
        rack.focus(s, "Pre")
        step()
        step()
        return s

    def point(name, dx, dy):
        key = next(a for a in work.rackText.values() if a[1] == name)
        return fit.point(fit, key[2]+dx, key[3]+dy)

    def check(*words, absent=None):
        step()
        values = [v[1] for v in work.rackText.values()]
        assert set(words) <= set(values) and absent not in values, values

    step()
    for trigger in ("blur", "escape", "resize", "outside", "release", "record"):
        s = start()
        before = h.params, h.ends
        step(*point("LEVEL", 103, 10), 1)
        v = h.node("Main").wet
        assert s.drag and .18 < v < .82, (trigger, v)
        end = point("LEVEL", 160, 10)
        if trigger == "blur":
            h.flags = 5
            step(*end, 1)
        elif trigger == "escape":
            step(*end, 1, 27)
        elif trigger == "resize":
            p.resize(1460, 815)
            step(*end, 1)
        elif trigger == "outside":
            step(-1, end[1], 1)
        elif trigger == "record":
            h.ps = 5
            step(*end, 1)
            h.ps = 0
        else:
            step(*end)
        assert not s.drag, trigger
        step()
        if trigger in ("release", "record"):
            assert (h.params, h.ends) == (before[0]+1, before[1]+1), trigger
            assert h.undos == 1 and h.node("Main").wet == v
        else:
            assert (h.params, h.ends) == (before[0]+2, before[1]+1), trigger
            assert h.undos == 0 and h.node("Main").wet == 1, trigger

    def tap(key):
        xy = point(key, 4, 10)
        step(*xy, 1)
        step(*xy)
        step()

    s = start(size=(380, 720))
    x, y = point("LEVEL", 47 + 79, 11)
    for cap in (1, 1, 9, 9, 1, 0):
        step(x, y, cap)
    assert h.params == h.ends == h.undos == 0, (h.params, h.ends, h.undos)
    step(x, y, 1)
    step(x-12, y, 1)
    normal = 1-h.node("Main").wet
    assert .15 < normal < .25
    step(x-12, y, 9)
    assert h.params == 1
    step(x-24, y, 9)
    assert abs(1-h.node("Main").wet-1.1*normal) < 1e-6
    assert any(row[1] == "FINE" for row in work.rackText.values())
    expected = f'100.0% > {100*h.node("Main").wet:.1f}%'
    assert any(row[1] == expected for row in work.rackText.values()), expected
    step(x-24, y, 1)
    step(x-12, y, 1)
    step(x-12, y)
    assert (h.params, h.ends, h.undos) == (3, 1, 1)
    assert abs(1-h.node("Main").wet-.1*normal) < 1e-6
    for _ in range(2):
        step(x-24, y, 2)
        step(x-24, y)
    assert h.node("Main").wet == 0 and not h.menu
    assert (h.params, h.ends, h.undos) == (4, 2, 2)

    s = start(size=(380, 720))
    step(x, y, 9)
    step(x-12, y)
    assert abs(1-h.node("Main").wet-.1*normal) < 1e-6 and h.undos == 1

    for external in ("manual", "envelope", "write", "right"):
        s = start(size=(380, 720))
        step(x-24, y, 1)
        assert s.drag
        expected = h.node("Main").wet
        if external == "manual":
            h.node("Main").wet = expected = .37
        elif external == "envelope":
            h.env = "Main"
        elif external == "write":
            h.override = 3
        else:
            expected = 1
        step(x-24, y, 3 if external == "right" else 1, 0 if external == "right" else 27)
        step()
        assert not s.drag and h.node("Main").wet == expected, external
        assert h.params == (2 if external == "right" else 1) and h.ends == 1

    # A silent automated return can become audible without a project edit.
    for issue in ("envelope", "bypass", "auto", "override"):
        s = start()
        if issue == "envelope":
            h.node("Wet").wet, h.env = 0, "Wet"
        elif issue == "bypass":
            h.node("Root").off = True
        elif issue == "auto":
            h.auto = 3
        else:
            h.override = 2
        tap("SOLO")
        assert not s.monitor and h.params == 0 and s.message, issue

    for issue in ("external", "rejected", "automated", "root", "escape", "listen"):
        s = start()
        h.node("Main").wet, h.node("Wet").wet = 0, .82
        step(*point("LISTEN" if issue == "listen" else "SOLO", 6, 8), 1)
        assert s.monitor and h.node("Wet").wet == 0 and h.node("Main").wet == .25
        if issue == "external":
            h.node("Wet").wet = .51
        elif issue == "rejected":
            h.reject = "Wet"
        elif issue == "automated":
            h.env = "Wet"
        elif issue == "root":
            h.node("Root").off = True
        step(ch=27 if issue in ("escape", "rejected") else 0)
        assert not s.monitor and h.node("Main").wet == 0, issue
        assert h.node("Wet").wet == {"external": .51, "rejected": 0, "automated": 0}.get(issue, .82)
        if issue not in ("escape", "listen"):
            assert s.message and "restore" != s.message.split()[-1], (issue, s.message)
        assert h.undos == 0

    s = start()
    h.deny = True
    rack.bypass(s, s.nodes.Pre)
    assert not h.node("Pre").off and s.message and h.undos == 0
    h.deny = False
    rack.bypass(s, s.nodes.Pre)
    assert h.node("Pre").off and h.undos == 1

    s = start(size=(380, 720))
    for key, value in (("A", .8), ("B", .35)):
        h.node("Main").wet = value
        tap(key)
    assert h.undos == 0
    ax, ay = point("A", 3, 10)

    def lamps():
        step()
        return p.snap().crop((ax-9, ay-10, ax+49, ay+11)).tobytes()

    stored = lamps()
    tap("A")
    assert h.node("Main").wet == .8
    first = lamps()
    tap("B")
    assert h.node("Main").wet == .35
    assert len({stored, first, lamps()}) == 3
    h.version += 1
    assert lamps() == stored and h.undos == 2
    tap("A")
    assert lamps() == first
    h.node("Main").wet = .62
    assert lamps() == stored

    # Top deck actions must never see the temporary exclusive blend.
    for fail in (False, True):
        s = start(size=(380, 720))
        h.node("Wet").wet = .82
        tap("SOLO")
        assert s.monitor and h.node("Wet").wet == 0
        h.reject = "Wet" if fail else None
        x, y = fit.point(fit, 866+fit.extra, 90)
        step(x, y, 1)
        step(x, y)
        assert not s.monitor
        if fail:
            assert h.observed is None and "check" in s.message.lower()
        else:
            assert h.observed and h.observed.id == 40026 and h.observed.wet == .82

    for issue in ("reject", "noop", "auto", "envelope", "cancel", "external", "success", "second"):
        s = start()
        h.node("Main").wet, h.node("Wet").wet = .7, .25
        if issue == "reject":
            h.reject = "Wet"
        elif issue == "noop":
            h.skip = "Wet"
        elif issue == "auto":
            h.auto = 3
        elif issue == "envelope":
            h.env = "Wet"
        p.rt.execute("""
        local s=H.work.activeRack
        local R=H.work.fxRack
        local a,b=R.binding(s,s.nodes.Main,0),R.binding(s,s.nodes.Wet,0)
        a.lo,a.hi=1,0
        s.macros[1].targets={a,b}
        s.drag={macro=1,label="Blend"}
        R.apply(s,s.drag,.8)
        """)
        if issue in ("cancel", "external"):
            h.node("Main").wet = .41
            rack.endDrag(s, issue == "cancel")
        else:
            if issue == "second":
                h.reject = "Wet"
                rack.apply(s, s.drag, .5)
                assert s.message
            rack.endDrag(s)
        if issue in ("success", "second"):
            assert abs(h.node("Main").wet-.2) < 1e-6 and h.node("Wet").wet == .8
            assert h.undos == h.saved == 1 and s.macros[1].val == .8
            assert h.ends == 2
        else:
            assert h.node("Main").wet == (.41 if issue in ("cancel", "external") else .7)
            assert h.node("Wet").wet == .25 and s.macros[1].val == 0
            assert h.undos == h.saved == 0 and s.message, issue
            if issue in ("envelope", "auto"):
                assert h.params == 0

    # A single direct slider or macro cannot safely revert a parameter
    # already owned by a host envelope or a write override.
    for unsafe in ("level", "override", "one-target"):
        s = start()
        if unsafe == "override":
            h.override = 3
        else:
            h.env = "Main"
        if unsafe != "one-target":
            xy = point("LEVEL", 103, 10)
            step(*xy, 1)
            step(*xy)
        else:
            p.rt.execute("""
            local s,R=H.work.activeRack,H.work.fxRack
            s.macros[1].targets={R.binding(s,s.nodes.Main,0)}
            s.drag={macro=1,label="One"}
            R.apply(s,s.drag,.3)
            R.endDrag(s)
            """)
        assert h.params == h.undos == h.saved == 0 and s.message

    # Plug-in and container Wet can be addressed through a numbered alias.
    # A failed blend is never persisted. A failed rollback gets one undo
    # only when the remaining value is still the one written by the deck.
    for issue in ("plugin", "numbered", "stepped", "esc", "rollback", "record"):
        s = start()
        h.node("Main").wet, h.node("Pre").wet = .7, .25
        if issue == "numbered":
            h.numbered = "Wet"
            h.node("Wet").wet = .25
        if issue in ("plugin", "numbered"):
            h.skip = h.numbered or "Pre"
        elif issue == "stepped":
            h.stepped = "Pre"
        elif issue == "rollback":
            h.reject, h.rejectRestore = "Pre", "Main"
        p.rt.execute("""
        local s,R=H.work.activeRack,H.work.fxRack
        local a=R.binding(s,s.nodes.Main,0)
        local b=R.binding(s,s.nodes[H.numbered or "Pre"],0)
        a.lo,a.hi=1,0
        s.macros[1].targets={a,b}
        s.drag={macro=1,label="Blend"}
        R.apply(s,s.drag,.8)
        """)
        if issue == "esc":
            h.reject = "Pre"
        elif issue == "record":
            h.ps = 5
        rack.endDrag(s, issue in ("esc", "record"))
        h.ps = 0
        levels = (round(h.node("Main").wet, 3), h.node(h.numbered or "Pre").wet)
        if issue in ("plugin", "numbered"):
            assert levels == (.7, .25) and h.saved == h.undos == 0
            assert h.ends == 2 and s.macros[1].val == 0 and s.message
        elif issue == "stepped":
            assert levels == (.2, .75) and h.saved == h.undos == 1
        elif issue == "record":
            assert levels == (.2, .8) and h.params == 2 and h.saved == 0 and h.undos == 1
        else:
            assert levels == ((.7, .8) if issue == "esc" else (.2, .25))
            assert h.undos == 1 and h.saved == 0 and s.macros[1].val == 0
            assert "incomplete" in h.history[1].label and s.message

    for trigger in ("blur", "resize", "outside"):
        s = start()
        step(*point("Pre", -41, 15), 1)
        dest = point("Post", 5, 28)
        step(*dest, 1)
        assert s.drag and s.message.startswith("MOVE")
        if trigger == "blur":
            h.flags = 5
        elif trigger == "resize":
            p.resize(1570, 880)
        else:
            step(-20, dest[1], 1)
        step(*dest)
        step()
        assert h.list("Main") == "Pre,Sub,Post" and not s.drag and h.undos == 0, trigger

    s = start(True)
    s.mode = "map"
    h.node("Main").wet = 0
    check("WET 0%", "Dry only  /  raise WET", absent="LEVEL 0%")
    s = start()
    s.mode = "map"
    h.node("Wet").wet = 0
    rack.focus(s, "Verb")
    check("LEVEL 0%", "Raise LEVEL in MIX", absent="Dry path")
    h.node("Wet").wet = .0005
    check("LEVEL <1%", absent="Raise LEVEL in MIX")
    # Treat the final FX on both chains as the optional Rack Output stage.
    p.rt.execute("H.state={[2]=1};H.mix=true")
    s = start()
    s.mode = "map"
    assert s.nodes.Main.trim and s.nodes.Wet.trim
    rack.focus(s, "Wet")
    check("EMPTY", "MUTE", "Press M in MIX", absent="DRY")
    p.rt.execute("H.state={[4]=1}")
    check("GATED", "Clear solo in MIX", absent="MUTE")
    p.rt.execute("H.state={[0]=-60}")
    check("-INF dB", "Raise gain in MIX", absent="GATED")
    p.rt.execute("H.state={}")
    check("DRY", "Dry path", absent="EMPTY")

    # MIX+ Solo operates a switch on this output and gates on its peers.
    # Every write must agree with the host before the transaction closes.
    p.rt.execute("""
    local r=reaper
    local function output(idx) return H.node(r.TrackFX_GetFXGUID(nil,idx)) end
    function r.TrackFX_GetParam(_,idx,k)
      local n=output(idx)
      return n.levels and n.levels[k] or 0
    end
    function r.TrackFX_SetParam(_,idx,k,value)
      local n=output(idx)
      H.params=H.params+1
      if n.id~=H.skip then
        n.levels=n.levels or {}
        n.levels[k]=value
        H.version=H.version+1
      end
      return true
    end
    function H.value(id,k) return r.TrackFX_GetParam(nil,H.node(id).idx,k) end
    """)
    for issue in ("write", "envelope", "gate", "switch", "noop", "ok"):
        s = start()
        if issue == "write":
            h.auto = 3
        elif issue in ("envelope", "gate"):
            h.env = "Post" if issue == "envelope" else "Verb"
        elif issue in ("switch", "noop"):
            h.skip = "Post" if issue == "switch" else "Verb"
        rack.switch(s, s.nodes.Main, 2 if issue in ("envelope", "switch") else 3)
        if issue == "ok":
            assert h.value("Post", 3) == h.value("Verb", 4) == 1
            assert h.undos == 1 and h.rollbacks == 0
            p.rt.execute("reaper.Undo_DoUndo2(0)")
            assert h.value("Post", 3) == h.value("Verb", 4) == 0
        else:
            assert h.value("Post", 2) == h.value("Post", 3) == h.value("Verb", 4) == 0
            assert s.message
            if issue == "noop":
                assert h.rollbacks == 1
            elif issue != "switch":
                assert h.params == h.undos == 0

    # The JSFX slider spans -60..+12 dB but REAPER puts 0 dB at .50,
    # not 60/72 (+8 dB). Exercise the actual rail and the numeric grip.
    s = start(size=(380, 720))
    p.rt.execute("""
    local r=reaper
    H.stepped="Post"
    H.node("Post").levels={[0]=-6}
    local get,set=r.TrackFX_GetParamNormalized,r.TrackFX_SetParamNormalized
    function r.TrackFX_GetParamNormalized(t,i,k)
      if i==H.node("Post").idx and k==0 then
        local db=H.value("Post",0)
        return .5+db/(db>0 and 24 or 120)
      end
      return get(t,i,k)
    end
    function r.TrackFX_SetParamNormalized(t,i,k,x)
      if i==H.node("Post").idx and k==0 then
        return r.TrackFX_SetParam(t,i,k,(x-.5)*(x>.5 and 24 or 120))
      end
      return set(t,i,k,x)
    end
    H.restoreLinear=function()
      r.TrackFX_GetParamNormalized,r.TrackFX_SetParamNormalized=get,set
    end
    """)
    step()
    step()
    x, y = point("-6.0", 19, 10)
    step(x, y, 1)
    assert s.drag.axis == "gain" and h.params == 0
    step(x-8, y, 9)
    assert -8 < h.value("Post", 0) < -6
    step(x-8, y, 1, 27)
    step()
    assert abs(h.value("Post", 0)+6) < 1e-6 and h.undos == 0
    step(x-23, y, 2)
    step()
    assert h.value("Post", 0) == 0 and h.undos == 1
    step(x, y, 2)
    step()
    assert h.value("Post", 0) == 0 and h.undos == 1
    p.rt.execute("H.restoreLinear()")

    # A linked macro writes only its Rack Output source. Its two mapped
    # aliases are expected, but automation on the outer alias owns the value.
    p.rt.execute("""
    local r=reaper
    function r.TrackFX_GetNumParams(_,idx) return idx==H.node("Post").idx and 6 or 1 end
    function r.TrackFX_GetParamName(_,idx,k) return true,k==5 and "Macro 1" or "Wet" end
    function r.TrackFX_GetParamIdent(_,idx,k) return true,k==5 and "source" or ":wet" end
    function r.TrackFX_GetParamFromIdent(_,idx,key) return key=="source" and 5 or key==":wet" and 0 or -1 end
    local get=r.TrackFX_GetNamedConfigParm
    function r.TrackFX_GetNamedConfigParm(t,idx,key)
      local main,root=H.node("Main").idx,H.node("Root").idx
      local function map(parent,id,k)
        return parent==idx and key=="container_map.get."..H.node(id).idx.."."..k
      end
      if map(main,"Post",5) then return true,"60" end
      if map(main,"Pre",0) then return true,"61" end
      if map(root,"Main",60) then return true,"70" end
      if map(root,"Main",61) then return true,"71" end
      if idx==root and key=="param.71.plink.active" then return true,"1" end
      if idx==root and key=="param.71.plink.effect" then return true,tostring(root) end
      if idx==root and key=="param.71.plink.param" then return true,"70" end
      return get(t,idx,key)
    end
    """)
    for action in ("release", "escape", "envelope"):
        s = start()
        p.rt.execute("""
        local s,R=H.work.activeRack,H.work.fxRack
        s.macros[1]={name="Native",val=1,link=true,targets={R.binding(s,s.nodes.Pre,0)}}
        s.drag={macro=1,label="Native"}
        R.apply(s,s.drag,.33)
        """)
        assert h.node("Post").wet == .33 and h.params == 1
        if action == "envelope":
            h.env = "Root"
        rack.endDrag(s, action != "release")
        assert h.node("Post").wet == (1 if action == "escape" else .33)
        assert h.undos == h.saved == int(action == "release") and h.ends == 1
    work.sampleIndexClose(work)
    print("OK Rack gestures, cancellation, Shift, SOLO, A/B, bypass, MIX+ and direct/native macros")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        exercise(Path(tmp))
