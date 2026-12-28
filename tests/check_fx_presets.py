"""Saved FX chain presets: whole-chain save, preview, append/replace batch
apply with target list, PIN/multi-select, missing plug-ins, rollback and one
undo block. Drives the built panel through the real rack hit targets."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

MOCK = r"""
H.project,H.prefs,H.ext,H.version="A",{},{A={},B={}},0
H.ps,H.undos,H.undoOpen=0,0,nil
H.adds,H.deletes,H.setEnabled,H.paramWrites={},0,0,0
H.undoLog,H.undoDesc,H.menus={},{},{}
H.menu,H.choice,H.confirm,H.text=nil,0,7,nil
H.mbMsg,H.mbKind=nil,nil
H.failAddTrack,H.failAddName,H.failAddAll,H.failAddAfter=nil,nil,nil,nil
H.failDelete,H.deleteTries=nil,0
H.addOk,H.addTries=0,0
H.paramAlias=nil
local gid=0
local function newGuid() gid=gid+1;return "n"..gid end
function H.newGuid() return newGuid() end
local function P(...) return {...} end
local function fx(name,guid,enabled,params,offline)
  return {name=name,guid=guid,enabled=enabled~=false,offline=offline and true or false,params=params or {}}
end
local ECHO="VST: Echo (Acme)"
local GATE="VST: Gate (Acme)"
local VERB="VST: Verb (Acme)"
local NEWV="VST: NewVerb (Acme)"
local GHOST="VST: Ghost (Acme)"
H.installed={}
for _,n in ipairs({ECHO,GATE,VERB,NEWV}) do H.installed[n]=true end
H.installedList={ECHO,GATE,VERB,NEWV}
H.defaults={
  [ECHO]=P({name="Delay",value=0.1},{name="Feedback",value=0.2}),
  [GATE]=P({name="Threshold",value=0.5},{name="Attack",value=0.05}),
  [VERB]=P({name="Room",value=0.5},{name="Mix",value=0.3}),
  [NEWV]=P({name="Room",value=0.4},{name="Mix",value=0.2}),
  [GHOST]=P({name="Level",value=0.5}),
}
local function copyParams(list)
  local out={}
  for i,p in ipairs(list or {}) do out[i]={name=p.name,value=p.value} end
  return out
end
H.copyParams=copyParams
H.tracks={
  {ID="T1",name="Lead",IP_TRACKNUMBER=1,D_VOL=1,I_FXEN=1,fx={
    fx(ECHO,"gA",true,P({name="Delay",value=.25},{name="Feedback",value=.4})),
    fx(ECHO,"gB",false,P({name="Delay",value=.7},{name="Feedback",value=.1})),
    fx(GATE,"gC",false,P({name="Threshold",value=.3},{name="Attack",value=.02})),
  }},
  {ID="T2",name="Drums",IP_TRACKNUMBER=2,D_VOL=1,I_FXEN=1,fx={
    fx(VERB,"gD",false,P({name="Room",value=.6},{name="Mix",value=.35})),
  }},
  {ID="T3",name="Vox",IP_TRACKNUMBER=3,D_VOL=1,I_FXEN=1,fx={}},
  {ID="T4",name="Bus",IP_TRACKNUMBER=4,D_VOL=1,I_FXEN=1,fx={
    fx(ECHO,"gE",true,P({name="Delay",value=.15},{name="Feedback",value=.25})),
    fx(GHOST,"gF",true,P({name="Level",value=.8})),
  }},
  {ID="T5",name="Spare",IP_TRACKNUMBER=5,D_VOL=1,I_FXEN=1,fx={
    fx(GHOST,"gG",true,P({name="Level",value=.6})),
  }},
}
H.selection={[1]=true}
H.sel=1
function H.select(...)
  local a={...}
  H.selection={}
  for _,i in ipairs(a) do H.selection[i]=true end
  H.sel=a[1]
end
function H.order(ti)
  local o={}
  for _,f in ipairs(H.tracks[ti].fx) do o[#o+1]=f.name..":"..(f.enabled and "1" or "0") end
  return table.concat(o,"|")
end
function H.guids(ti)
  local o={}
  for _,f in ipairs(H.tracks[ti].fx) do o[#o+1]=f.guid end
  return table.concat(o,",")
end
function H.param(ti,index,name)
  local f=H.tracks[ti].fx[index+1]
  if not f then return nil end
  for _,p in ipairs(f.params) do if p.name==name then return p.value end end
end
function H.snapshot()
  local snap={}
  for i,t in ipairs(H.tracks) do
    local list={}
    for j,f in ipairs(t.fx) do
      list[j]={name=f.name,guid=f.guid,enabled=f.enabled,offline=f.offline,params=copyParams(f.params)}
    end
    snap[i]=list
  end
  return snap
end
function H.restore(snap)
  for i,t in ipairs(H.tracks) do
    local list={}
    for j,f in ipairs(snap[i] or {}) do
      list[j]={name=f.name,guid=f.guid,enabled=f.enabled,offline=f.offline,params=copyParams(f.params)}
    end
    t.fx=list
  end
  H.version=H.version+1
end
function H.undo()
  local snap=table.remove(H.undoLog)
  if snap then H.restore(snap);return true end
  return false
end
function reaper.GetResourcePath() return H.root or "." end
function reaper.GetExtState(ns,k) if k=="rackLayout" then return "columns" end;return H.prefs[k] or "" end
function reaper.SetExtState(ns,k,v) H.prefs[k]=v end
function reaper.DeleteExtState(ns,k) H.prefs[k]=nil end
function reaper.EnumInstalledFX(i)
  local n=H.installedList[i+1]
  if not n then return false end
  return true,n,"id"..i
end
function reaper.EnumProjects() return H.project end
function gfx.showmenu(s)
  H.menu=s
  H.menus[#H.menus+1]=s
  local v=H.menuHook and H.menuHook(s)
  if v~=nil then return v end
  return H.choice or 0
end
function reaper.MB(msg,title,kind)
  H.mbMsg,H.mbTitle,H.mbKind=msg,title,kind
  return H.confirm or 7
end
function reaper.GetUserInputs() return H.text~=nil,H.text or "" end
function reaper.CountTracks() return #H.tracks end
function reaper.GetTrack(_,i) return H.tracks[i+1] end
function reaper.GetTrackGUID(t) return t and t.ID or "" end
function reaper.ValidatePtr2(_,t) return t~=nil and t.ID~=nil end
function reaper.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function reaper.SetMediaTrackInfo_Value(t,k,v) t[k]=v;H.version=H.version+1 end
function reaper.GetSetMediaTrackInfo_String(t,k,s,b) return true,t.name end
function reaper.GetTrackColor() return 0 end
function reaper.GetTrackDepth() return 0 end
function reaper.CountSelectedTracks()
  local n=0
  for i=1,#H.tracks do if H.selection[i] then n=n+1 end end
  return n
end
function reaper.GetSelectedTrack(_,i)
  local k=0
  for j=1,#H.tracks do
    if H.selection[j] then
      if k==i then return H.tracks[j] end
      k=k+1
    end
  end
end
function reaper.IsTrackSelected(t) return H.selection[t.IP_TRACKNUMBER] or false end
function reaper.SetOnlyTrackSelected(t)
  H.selection={}
  if t then H.selection[t.IP_TRACKNUMBER]=true;H.sel=t.IP_TRACKNUMBER end
end
function reaper.SetTrackSelected(t,v)
  if v then H.selection[t.IP_TRACKNUMBER]=true else H.selection[t.IP_TRACKNUMBER]=nil end
end
function reaper.SetMixerScroll(t) H.scroll=t.IP_TRACKNUMBER end
function reaper.GetProjectStateChangeCount() return H.version end
function reaper.SetProjExtState(p,ns,k,v)
  H.ext[H.project][k]=(v~="" and v or nil);H.version=H.version+1
end
function reaper.GetProjExtState(p,ns,k)
  local v=H.ext[H.project][k]
  return v and 1 or 0,v or ""
end
function reaper.GetTrackNumSends() return 0 end
function reaper.GetTrackSendName() return true,"" end
function reaper.GetTrackSendInfo_Value() return 0 end
function reaper.GetCursorPosition() return 0 end
function reaper.GetToggleCommandState() return 0 end
function reaper.GetLastColorThemeFile() return "" end
function reaper.file_exists() return false end
function reaper.UpdateArrange() end
function reaper.PreventUIRefresh() end
function reaper.Undo_BeginBlock2(p)
  if not H.undoOpen then H.undoOpen=H.snapshot() end
end
function reaper.Undo_EndBlock2(p,desc,flag)
  if H.undoOpen then
    H.undoLog[#H.undoLog+1]=H.undoOpen
    H.undoOpen=nil
    H.undos=H.undos+1
    H.undoDesc[#H.undoDesc+1]=desc
  end
end
function reaper.Undo_OnStateChangeEx2(p,desc,which,flags)
  H.undos=H.undos+1
  H.undoDesc[#H.undoDesc+1]=desc
end
function reaper.TrackFX_GetCount(t) return #(t.fx or {}) end
function reaper.TrackFX_GetFXName(t,i)
  local f=t.fx[i+1]
  if not f then return false,"" end
  return true,f.name
end
function reaper.TrackFX_GetFXGUID(t,i)
  local f=t.fx[i+1]
  return f and f.guid or ""
end
function reaper.TrackFX_GetEnabled(t,i)
  local f=t.fx[i+1]
  return f and f.enabled and true or false
end
function reaper.TrackFX_SetEnabled(t,i,v)
  local f=t.fx[i+1]
  assert(f,"TrackFX_SetEnabled bad index")
  H.setEnabled=H.setEnabled+1
  f.enabled=v and true or false
  H.version=H.version+1
end
function reaper.TrackFX_GetOffline(t,i)
  local f=t.fx[i+1]
  return f and f.offline and true or false
end
function reaper.TrackFX_GetFloatingWindow(t,i) return nil end
function reaper.TrackFX_Show(t,i,mode) H.show={track=t.IP_TRACKNUMBER,index=i,mode=mode} end
function reaper.TrackFX_GetNumParams(t,i)
  local f=t.fx[i+1]
  return f and #(f.params or {}) or 0
end
function reaper.TrackFX_GetParamName(t,i,p,buf)
  local f=t.fx[i+1]
  local v=f and f.params and f.params[p+1]
  return v and v.name or ""
end
function reaper.TrackFX_GetParamNormalized(t,i,p)
  local f=t.fx[i+1]
  local v=f and f.params and f.params[p+1]
  return v and v.value or 0
end
function reaper.TrackFX_SetParamNormalized(t,i,p,v)
  local f=t.fx[i+1]
  local q=f and f.params and f.params[p+1]
  assert(q,"TrackFX_SetParamNormalized bad param")
  q.value=v
  H.paramWrites=H.paramWrites+1
  H.version=H.version+1
end
function reaper.TrackFX_AddByName(t,name,rec,mode)
  assert(rec==false and (mode==-1 or mode==0),"unexpected AddByName mode")
  if mode==0 then
    for i,f in ipairs(t.fx or {}) do
      if f.name==name then return i-1 end
    end
    return -1
  end
  H.addTries=H.addTries+1
  if H.failAddAll then return -1 end
  if H.failAddName==name then return -1 end
  if H.failAddTrack==t.IP_TRACKNUMBER then return -1 end
  if H.failAddAfter and H.addOk>=H.failAddAfter then return -1 end
  if not H.installed[name] then return -1 end
  local f={name=name,guid=newGuid(),enabled=true,offline=false,
           params=copyParams(H.defaults[name] or {})}
  if H.paramAlias and H.paramAlias[name] then f.params=copyParams(H.paramAlias[name]) end
  t.fx[#t.fx+1]=f
  H.addOk=H.addOk+1
  H.adds[#H.adds+1]={track=t.IP_TRACKNUMBER,name=name,guid=f.guid}
  H.version=H.version+1
  return #t.fx-1
end
function reaper.TrackFX_Delete(t,i)
  H.deleteTries=H.deleteTries+1
  if H.failDelete==H.deleteTries then return end
  local f=table.remove(t.fx,i+1)
  if f then H.deletes=H.deletes+1;H.version=H.version+1 end
end
function reaper.TrackFX_CopyToTrack() end
"""


def run():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        code = build_panel.assemble()
        entry = "last_draw = reaper.time_precise()\nloop()"
        assert entry in code
        script = root / build_panel.SCRIPT
        script.write_text(code.replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry), encoding="utf-8")
        with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
            p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
        h = p.H
        h.root = tmp
        work, fit = h.work, h.fit

        def step(x=-100, y=-100, cap=0, ch=0, dt=.06):
            p.set_state(mx=x, my=y, cap=cap, ch=ch)
            p.step(dt)
            assert not h.err, h.err

        def point(x, y):
            return fit.point(fit, x, y)

        def items(menu):
            return [s for s in menu.split("|") if s != ""]

        def idx(menu, keyword):
            for i, s in enumerate(items(menu), 1):
                if keyword in s:
                    return i
            raise AssertionError((keyword, menu))

        def hook_for(*rules):
            def hook(s):
                for marker, action in rules:
                    if marker in s:
                        if callable(action):
                            return action(s)
                        if isinstance(action, str):
                            return idx(s, action)
                        return action
                raise AssertionError(s)
            return hook

        append_lead = hook_for(("保存当前效果链", "Lead Chain"), ("PRESET: Lead Chain", "APPEND"))
        replace_lead = hook_for(("保存当前效果链", "Lead Chain"), ("PRESET: Lead Chain", "REPLACE"))

        def click(x, y, right=False, choice=0, text=None, confirm=None, hook=None):
            h.choice = choice
            h.text = text
            h.confirm = 7 if confirm is None else confirm
            h.menuHook = hook
            a, b = point(x, y)
            step(a, b, 2 if right else 1)
            step(a, b, 0)
            h.menuHook = None

        def settle(n=3):
            for _ in range(n):
                step()

        def orders():
            return [h.order(i) for i in range(1, 6)]

        def guids():
            return [h.guids(i) for i in range(1, 6)]

        def params(ti, i):
            f = h.tracks[ti].fx[i + 1]
            return {q.name: q.value for q in f.params.values()}

        step()
        step()
        assert work.rackWide and fit.rackH > 0 and work.rackTop == 309
        width, height = fit.rectW, fit.rackH
        e2, e3 = int(.30 * width), int(.68 * width)
        cx, cw = e2, e3 - e2 - 6
        # SAVE sits directly after the create/group action.
        save_x = cx + 84 + (104 + 4 + 49 if cw >= 405 else 74 + 4 + 26)
        save_y = 295
        base_orders, base_guids = orders(), guids()

        # ---- 1. Save the whole chain (same-named plug-ins + bypass + params) ----
        click(save_x, save_y, text="Lead Chain")
        assert work.msg == "CHAIN SAVED  3 FX", work.msg
        assert h.prefs["fxChains"] == "1" and h.prefs["fxChains.1"] == ":Lead Chain"
        names, lists = work.fxChainLib["names"], work.fxChainLib["items"]
        assert list(names.values()) == ["Lead Chain"]
        its = list(lists[1].values())
        assert [x.name for x in its] == ["VST: Echo (Acme)", "VST: Echo (Acme)", "VST: Gate (Acme)"]
        assert [x.enabled for x in its] == [True, False, False]
        assert [q.name for q in its[0].params.values()] == ["Delay", "Feedback"]
        assert abs(its[0].params[1].value - .25) < 1e-9 and abs(its[1].params[1].value - .7) < 1e-9
        assert [q.name for q in its[2].params.values()] == ["Threshold", "Attack"]
        assert len(h.ext["A"]) == 0, "presets must not be written into the project"
        # Duplicate (case-insensitive) and invalid names are rejected.
        click(save_x, save_y, text="lead chain")
        assert work.msg == "CHAIN EXISTS" and len(list(work.fxChainLib["names"].values())) == 1
        click(save_x, save_y, text="   ")
        assert work.msg == "INVALID CHAIN NAME" and len(list(work.fxChainLib["names"].values())) == 1
        # Cancelled name dialog saves nothing.
        click(save_x, save_y)
        assert len(list(work.fxChainLib["names"].values())) == 1
        # Empty chain cannot be saved.
        p.rt.execute("H.select(3)")
        settle(2)
        click(save_x, save_y, text="Empty")
        assert work.msg == "NO FX TO SAVE" and len(list(work.fxChainLib["names"].values())) == 1
        # Missing-plugin chain from Bus (Echo + Ghost) and Ghost-only from Spare.
        p.rt.execute("H.select(4)")
        settle(2)
        click(save_x, save_y, text="Ghost Chain")
        assert work.msg == "CHAIN SAVED  2 FX"
        p.rt.execute("H.select(5)")
        settle(2)
        click(save_x, save_y, text="Only Ghost")
        assert work.msg == "CHAIN SAVED  1 FX"
        # Reload from ExtState: clear all local caches, then list via right-click.
        p.rt.execute("H.work.fxChainLib=nil H.work.fxCollections=nil H.work.fxInstalledSet=nil")
        p.rt.execute("H.select(1)")
        settle(2)
        menus = []
        click(save_x, save_y, right=True, choice=0,
              hook=lambda s: (menus.append(s), 0)[1])
        assert len(menus) == 1 and "保存当前效果链" in menus[0]
        rel = items(menus[0])
        assert rel[0].startswith("保存当前效果链")
        assert rel[1].startswith("Lead Chain") and "(3 FX)" in rel[1]
        assert rel[2].startswith("Ghost Chain") and "(2 FX)" in rel[2]
        assert rel[3].startswith("Only Ghost") and "(1 FX)" in rel[3]
        # Reloaded entries keep order, bypass state and parameter identifiers.
        its = list(work.fxChainLib["items"][1].values())
        assert [x.name for x in its] == ["VST: Echo (Acme)", "VST: Echo (Acme)", "VST: Gate (Acme)"]
        assert [x.enabled for x in its] == [True, False, False]
        assert [q.name for q in its[1].params.values()] == ["Delay", "Feedback"]

        # ---- 2. Preview lists template, targets, states and conflicts; cancel writes nothing ----
        p.rt.execute("H.select(2)")
        settle(2)
        before_orders, before_guids = orders(), guids()
        u0, adds0, dels0 = h.undos, len(h.adds), h.deletes
        previews = []

        def preview_cancel(s):
            if "保存当前效果链" in s:
                return idx(s, "Lead Chain")
            if "PRESET: Lead Chain" in s:
                previews.append(s)
                return 0  # Esc
            raise AssertionError(s)

        click(save_x, save_y, right=True, hook=preview_cancel)
        assert len(previews) == 1
        pv = items(previews[0])
        assert pv[0] == "PRESET: Lead Chain   3 FX"
        assert "VST: Echo (Acme)" in pv[1] and "[ON]" in pv[1]
        assert "VST: Echo (Acme)" in pv[2] and "[BYPASS]" in pv[2]
        assert "VST: Gate (Acme)" in pv[3] and "[BYPASS]" in pv[3]
        assert any("TARGETS / 1 TRACK(S)" in s for s in pv)
        assert any("02  Drums   +3 FX   (1 EXISTING FX)" in s for s in pv)
        assert any("APPEND" in s for s in pv) and any("REPLACE" in s for s in pv)
        assert any("取消 / CANCEL" in s for s in pv)
        assert orders() == before_orders and guids() == before_guids
        assert (h.undos, len(h.adds), h.deletes, h.setEnabled, h.paramWrites) == (u0, adds0, dels0, 0, 0)
        assert work.msg == "CANCEL"
        # Explicit CANCEL entry and a click on an info row both cancel safely.
        for target in ("取消 / CANCEL", "PRESET: Lead Chain"):
            def hook(s, target=target):
                if "保存当前效果链" in s:
                    return idx(s, "Lead Chain")
                if "PRESET: Lead Chain" in s:
                    return idx(s, target)
                raise AssertionError(s)
            click(save_x, save_y, right=True, hook=hook)
            assert orders() == before_orders and h.undos == u0 and len(h.adds) == adds0
            assert work.msg == "CANCEL"

        # ---- 3. Single-track APPEND keeps existing chain and its bypass state ----
        u0 = h.undos
        click(save_x, save_y, right=True, hook=append_lead)
        assert h.order(2) == "VST: Verb (Acme):0|VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0", h.order(2)
        assert h.undos == u0 + 1 and h.undoDesc[len(h.undoDesc)] == "MARINE - Append FX Chain"
        assert len(h.tracks[2].fx) == 4 and h.deletes == 0
        verb = h.tracks[2].fx[1]
        assert verb.guid == "gD" and verb.enabled is False and params(2, 0) == {"Room": .6, "Mix": .35}
        assert params(2, 1) == {"Delay": .25, "Feedback": .4}
        assert params(2, 2) == {"Delay": .7, "Feedback": .1}
        assert params(2, 3) == {"Threshold": .3, "Attack": .02}
        # Only the two newly added bypassed instances got SetEnabled; existing Verb was untouched.
        assert h.setEnabled == 2, h.setEnabled
        assert h.paramWrites == 6, h.paramWrites
        assert "APPEND OK  1 TR" in work.msg, work.msg
        r = work.fxChainResult
        assert r.ok is True and r.mode == "APPEND" and r.missing == 0 and len(r.tracks) == 1
        # One undo restores plugins, order, bypass and parameter state.
        assert h.undo() is True
        assert h.order(2) == "VST: Verb (Acme):0" and h.guids(2) == "gD"
        assert h.tracks[2].fx[1].enabled is False and params(2, 0) == {"Room": .6, "Mix": .35}
        assert orders() == before_orders and guids() == before_guids

        # Append to a track that already has mixed enabled/bypassed plug-ins:
        # existing instances keep their own states, new ones follow the template.
        p.rt.execute("H.select(1)")
        settle(2)
        set_before = h.setEnabled
        click(save_x, save_y, right=True, hook=append_lead)
        assert h.order(1) == ("VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0|"
                              "VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0"), h.order(1)
        assert h.guids(1).startswith("gA,gB,gC,")
        assert h.setEnabled - set_before == 2
        assert h.tracks[1].fx[1].enabled is True and h.tracks[1].fx[2].enabled is False
        assert params(1, 0) == {"Delay": .25, "Feedback": .4}
        assert h.undo() is True
        assert h.order(1) == "VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0" and h.guids(1) == "gA,gB,gC"
        assert params(1, 1) == {"Delay": .7, "Feedback": .1} and params(1, 2) == {"Threshold": .3, "Attack": .02}

        # ---- 4. REPLACE needs a second explicit confirmation; never silent ----
        p.rt.execute("H.select(2)")
        settle(2)
        before_orders, before_guids = orders(), guids()
        u0, adds0, dels0 = h.undos, len(h.adds), h.deletes
        h.confirm = 7  # No
        click(save_x, save_y, right=True, confirm=7, hook=replace_lead)
        assert orders() == before_orders and guids() == before_guids
        assert (h.undos, len(h.adds), h.deletes) == (u0, adds0, dels0)
        assert work.msg == "CANCEL"
        assert h.mbKind == 4 and "将移除" in h.mbMsg and "02 Drums: 1 -> 3 FX" in h.mbMsg
        # Yes: original chain is replaced only after all new instances are added.
        u0 = h.undos
        click(save_x, save_y, right=True, confirm=6, hook=replace_lead)
        assert h.order(2) == "VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0", h.order(2)
        assert len(h.tracks[2].fx) == 3 and h.deletes == 1
        assert h.tracks[2].fx[1].guid.startswith("n") and h.tracks[2].fx[1].guid != "gD"
        assert params(2, 0) == {"Delay": .25, "Feedback": .4} and params(2, 2) == {"Threshold": .3, "Attack": .02}
        assert h.undos == u0 + 1 and h.undoDesc[len(h.undoDesc)] == "MARINE - Replace FX Chain"
        assert "REPLACE OK  1 TR" in work.msg and work.fxChainResult.mode == "REPLACE"
        # Undo restores the original Verb (bypass + params) exactly.
        assert h.undo() is True
        assert h.order(2) == "VST: Verb (Acme):0" and h.guids(2) == "gD"
        assert h.tracks[2].fx[1].enabled is False and params(2, 0) == {"Room": .6, "Mix": .35}
        assert orders() == before_orders and guids() == before_guids

        # ---- 5. Multi-select targets: listed up front, one undo for the batch ----
        p.rt.execute("H.select(2,3,4)")
        settle(2)
        before_orders, before_guids = orders(), guids()
        u0, adds0 = h.undos, len(h.adds)
        multi = []

        def multi_append(s):
            if "保存当前效果链" in s:
                return idx(s, "Lead Chain")
            if "PRESET: Lead Chain" in s:
                multi.append(s)
                return idx(s, "APPEND")
            raise AssertionError(s)

        click(save_x, save_y, right=True, hook=multi_append)
        mv = items(multi[0])
        assert any("TARGETS / 3 TRACK(S)" in s for s in mv)
        assert any("02  Drums   +3 FX   (1 EXISTING FX)" in s for s in mv)
        assert any("03  Vox   +3 FX   (EMPTY)" in s for s in mv)
        assert any("04  Bus   +3 FX   (2 EXISTING FX)" in s for s in mv)
        assert h.undos == u0 + 1 and len(h.adds) == adds0 + 9
        assert h.order(2) == "VST: Verb (Acme):0|VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0"
        assert h.order(3) == "VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0"
        assert h.order(4).startswith("VST: Echo (Acme):1|VST: Ghost (Acme):1|VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0")
        # Existing plug-ins on every target kept their bypass state.
        assert h.tracks[2].fx[1].enabled is False and h.tracks[4].fx[1].enabled is True and h.tracks[4].fx[2].enabled is True
        assert "APPEND OK  3 TR" in work.msg and len(work.fxChainResult.tracks) == 3
        assert all(t.status == "OK" for t in work.fxChainResult.tracks.values())
        # One undo restores all three tracks together.
        assert h.undo() is True
        assert orders() == before_orders and guids() == before_guids

        # Multi-select replace: only tracks with existing FX lose them; still one undo.
        p.rt.execute("H.select(2,3)")
        settle(2)
        before_orders, before_guids = orders(), guids()
        u0, dels0 = h.undos, h.deletes
        click(save_x, save_y, right=True, confirm=6, hook=replace_lead)
        assert h.order(2) == "VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0"
        assert h.order(3) == "VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0"
        assert h.deletes == dels0 + 1 and h.undos == u0 + 1
        assert "REPLACE OK  2 TR" in work.msg
        assert h.undo() is True
        assert orders() == before_orders and guids() == before_guids

        # ---- 6. Selection changes between preview and confirm cancel safely ----
        p.rt.execute("H.select(2)")
        settle(2)
        before_orders, before_guids = orders(), guids()
        u0, adds0 = h.undos, len(h.adds)

        def shift_target(s):
            if "保存当前效果链" in s:
                return idx(s, "Lead Chain")
            if "PRESET: Lead Chain" in s:
                p.rt.execute("H.select(4)")
                return idx(s, "APPEND")
            raise AssertionError(s)

        click(save_x, save_y, right=True, hook=shift_target)
        assert work.msg == "TRACK CHANGED" and orders() == before_orders and guids() == before_guids
        assert h.undos == u0 and len(h.adds) == adds0
        p.rt.execute("H.select(2)")
        settle(2)

        # ---- 7. PIN restricts batch targets to the pinned track ----
        p.rt.execute("H.work:pin(H.tracks[1])")
        assert work.lock == "T1"
        p.rt.execute("H.select(2,3)")
        settle(2)
        before_orders, before_guids = orders(), guids()
        pinned = []

        def pin_append(s):
            if "保存当前效果链" in s:
                return idx(s, "Lead Chain")
            if "PRESET: Lead Chain" in s:
                pinned.append(s)
                return idx(s, "APPEND")
            raise AssertionError(s)

        click(save_x, save_y, right=True, hook=pin_append)
        pv = items(pinned[0])
        assert any("TARGETS / 1 TRACK(S)" in s for s in pv)
        assert any("01  Lead" in s for s in pv)
        assert not any("02  Drums" in s or "03  Vox" in s for s in pv)
        assert h.order(1).startswith("VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0|VST: Echo (Acme):1")
        assert h.order(2) == before_orders[1] and h.order(3) == before_orders[2]
        assert h.selection[2] is True and h.selection[3] is True  # selection not changed
        assert h.undo() is True
        assert orders() == before_orders and guids() == before_guids
        # A missing pinned track refuses the write instead of falling back to selection.
        p.rt.execute('H.tracks[1].ID="T1x"')
        settle(2)
        u0, adds0 = h.undos, len(h.adds)
        p.rt.execute("H.work:fxApplyChain(1)")
        assert work.msg == "PIN TRACK MISSING", work.msg
        assert h.undos == u0 and len(h.adds) == adds0 and orders() == before_orders
        p.rt.execute('H.tracks[1].ID="T1" H.work:pin(H.tracks[1])')
        assert work.lock is None
        p.rt.execute("H.select(2)")
        settle(2)

        # ---- 8. Missing plug-ins are shown in the preview and skipped, never guessed ----
        ghost = []

        def ghost_append(s):
            if "保存当前效果链" in s:
                return idx(s, "Ghost Chain")
            if "PRESET: Ghost Chain" in s:
                ghost.append(s)
                return idx(s, "APPEND")
            raise AssertionError(s)

        p.rt.execute("H.select(3)")
        settle(2)
        u0, adds0 = h.undos, len(h.adds)
        click(save_x, save_y, right=True, hook=ghost_append)
        gv = items(ghost[0])
        assert any("VST: Ghost (Acme)" in s and "MISSING / SKIP" in s for s in gv)
        assert any("VST: Echo (Acme)" in s and "[ON]" in s for s in gv)
        assert any("03  Vox   +1 FX   (EMPTY)" in s for s in gv)
        assert any("APPEND" in s and "1 SKIPPED" in s for s in gv)
        assert h.order(3) == "VST: Echo (Acme):1", h.order(3)
        assert len(h.adds) == adds0 + 1 and h.undos == u0 + 1
        assert params(3, 0) == {"Delay": .15, "Feedback": .25}
        assert "APPEND OK  1 TR  /  1 MISSING" in work.msg, work.msg
        assert work.fxChainResult.missing == 1
        assert list(work.fxChainResult.skipped.values()) == ["VST: Ghost (Acme)"]
        assert h.undo() is True and h.order(3) == ""
        # A chain whose every plug-in is missing aborts before any write.
        u0, adds0, dels0 = h.undos, len(h.adds), h.deletes
        menus_before = len(h.menus)
        p.rt.execute("H.work:fxApplyChain(3)")
        assert work.msg == "PLUGINS MISSING"
        assert h.undos == u0 and len(h.adds) == adds0 and h.deletes == dels0 and h.order(3) == ""
        assert len(h.menus) == menus_before, "all-missing chain must abort before the menu"
        # No selected track refuses cleanly.
        p.rt.execute("H.selection={}")
        p.rt.execute("H.work:fxApplyChain(1)")
        assert work.msg == "SELECT A TRACK" and h.undos == u0 and len(h.adds) == adds0
        p.rt.execute("H.select(2)")
        settle(2)

        # ---- 9. Parameter identifiers guard writes when a plug-in version differs ----
        p.rt.execute("H.select(3) H.paramAlias={} H.paramAlias[%r]={{name='Delay',value=.1},{name='Wet',value=.2}}" % "VST: Echo (Acme)")
        settle(2)
        pw0 = h.paramWrites
        click(save_x, save_y, right=True, hook=append_lead)
        assert h.order(3) == "VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0"
        # Delay matches and is restored; the renamed second parameter is left alone.
        assert params(3, 0) == {"Delay": .25, "Wet": .2}, params(3, 0)
        assert params(3, 1) == {"Delay": .7, "Wet": .2}
        assert params(3, 2) == {"Threshold": .3, "Attack": .02}
        assert h.paramWrites - pw0 == 4, h.paramWrites - pw0
        assert h.undo() is True and h.order(3) == ""
        p.rt.execute("H.paramAlias=nil")
        settle(2)

        # ---- 10. Recording guard and partial failure rollback/report ----
        p.rt.execute("H.select(2)")
        settle(2)
        before_orders, before_guids = orders(), guids()
        u0, adds0, dels0 = h.undos, len(h.adds), h.deletes
        h.ps = 4
        step()
        click(save_x, save_y, right=True, hook=hook_for(("保存当前效果链", "Lead Chain")))
        assert work.msg == "RECORDING"
        assert h.undos == u0 and len(h.adds) == adds0 and h.deletes == dels0
        assert orders() == before_orders and guids() == before_guids
        # Recording starting while the preview menu is open also cancels.
        h.ps = 0
        step()

        def start_rec(s):
            if "保存当前效果链" in s:
                return idx(s, "Lead Chain")
            if "PRESET: Lead Chain" in s:
                h.ps = 4
                return idx(s, "APPEND")
            raise AssertionError(s)

        click(save_x, save_y, right=True, hook=start_rec)
        assert work.msg == "RECORDING"
        assert h.undos == u0 and len(h.adds) == adds0 and h.deletes == dels0
        h.ps = 0
        step()

        # Batch add failure on the second track rolls back the first track.
        p.rt.execute("H.select(2,3) H.failAddTrack=3 H.addOk=0")
        settle(2)
        before_orders, before_guids = orders(), guids()
        u0, adds0 = h.undos, len(h.adds)
        click(save_x, save_y, right=True, hook=append_lead)
        assert orders() == before_orders and guids() == before_guids, (orders(), before_orders)
        assert work.msg == "APPEND FAILED / ROLLED BACK", work.msg
        r = work.fxChainResult
        assert r.ok is False and "ADD FAILED" in r.reason and r.rolledBack is True
        assert r.tracks[1].status == "ROLLED BACK" and r.tracks[2].status == "FAILED"
        assert "ADD FAILED: VST: Echo (Acme)" in r.tracks[2].error
        # The attempted write was inside one undo block; undo restores the same state.
        assert h.undos == u0 + 1 and h.undo() is True
        assert orders() == before_orders and guids() == before_guids
        p.rt.execute("H.failAddTrack=nil H.addOk=0")

        # Replace: an add failure leaves the original chain untouched.
        p.rt.execute("H.select(2) H.failAddTrack=2 H.addOk=0")
        settle(2)
        before_orders, before_guids = orders(), guids()
        dels0 = h.deletes
        click(save_x, save_y, right=True, confirm=6, hook=replace_lead)
        assert work.msg == "REPLACE FAILED / ROLLED BACK", work.msg
        assert orders() == before_orders and guids() == before_guids and h.deletes == dels0
        assert work.fxChainResult.ok is False and work.fxChainResult.mode == "REPLACE"
        assert h.undo() is True and orders() == before_orders and guids() == before_guids
        p.rt.execute("H.failAddTrack=nil H.addOk=0")

        # Replace: deletion failure after adds removes the new instances again.
        p.rt.execute("H.select(2) H.failDelete=1 H.deleteTries=0")
        settle(2)
        before_orders, before_guids = orders(), guids()
        u0 = h.undos
        click(save_x, save_y, right=True, confirm=6, hook=replace_lead)
        assert work.msg == "REPLACE FAILED / ROLLED BACK", work.msg
        assert orders() == before_orders and guids() == before_guids
        r = work.fxChainResult
        assert r.ok is False and r.reason == "DELETE FAILED" and r.rolledBack is True
        assert r.tracks[1].status == "FAILED" and r.tracks[1].removed == 0
        assert h.undos == u0 + 1 and h.undo() is True
        assert orders() == before_orders and guids() == before_guids
        p.rt.execute("H.failDelete=nil H.deleteTries=0")

        # Replace: a deletion failure after some originals were removed is reported
        # as PARTIAL with per-track detail, and one undo restores everything.
        p.rt.execute("H.select(1) H.failDelete=2 H.deleteTries=0")
        settle(2)
        before_orders, before_guids = orders(), guids()
        u0 = h.undos
        click(save_x, save_y, right=True, confirm=6, hook=replace_lead)
        assert work.msg == "PARTIAL / SEE REPORT", work.msg
        r = work.fxChainResult
        assert r.ok is False and r.rolledBack is False and r.tracks[1].status == "FAILED"
        assert r.tracks[1].removed == 1 and r.tracks[1].error == "DELETE FAILED"
        assert h.guids(1) == "gB,gC", h.guids(1)
        assert h.undos == u0 + 1 and h.undo() is True
        assert orders() == before_orders and guids() == before_guids
        assert params(1, 0) == {"Delay": .25, "Feedback": .4}
        assert params(1, 2) == {"Threshold": .3, "Attack": .02}
        assert h.tracks[1].fx[1].enabled is True and h.tracks[1].fx[2].enabled is False
        p.rt.execute("H.failDelete=nil H.deleteTries=0")

        # ---- 11. Expanded FX Library preset list: SAVE TARGET, APPLY, rename/delete ----
        p.rt.execute("H.select(2)")
        settle(2)
        tab_x = cx + 6
        click(tab_x + 116, 272)                  # FX LIBRARY tab
        assert work.catalogOpen
        settle(2)
        click(cx + cw - 32, 273)                     # expand
        s = work.pageState(work, "FX_BROWSER")
        assert s.open
        settle(1)
        # Sidebar CHAINS button sits beside MY GROUPS (tall sidebar).
        click(195, 338)
        assert s.view == "CHAINS"
        settle(1)
        # Rows: c.top=326, default text size 21 -> rowH=34; APPLY at the right.
        p_avail = height - 76
        p_rows = max(1, min(60, p_avail // (21 + 13)))
        p_rh = min(43, p_avail // p_rows)
        row0 = 326 + p_rh // 2
        # APPLY on the first row opens the same preview and appends.
        u0, adds0 = h.undos, len(h.adds)
        before_orders, before_guids = orders(), guids()
        click(width - 4 - 7 - 65 + 32, row0, hook=hook_for(("PRESET: Lead Chain", "APPEND")))
        assert h.order(2) == "VST: Verb (Acme):0|VST: Echo (Acme):1|VST: Echo (Acme):0|VST: Gate (Acme):0"
        assert h.undos == u0 + 1 and len(h.adds) == adds0 + 3
        assert "APPEND OK  1 TR" in work.msg
        assert h.undo() is True
        assert orders() == before_orders and guids() == before_guids
        # Recording disables APPLY in the preset list.
        h.ps = 4
        settle(1)
        u0, adds0 = h.undos, len(h.adds)
        step(*point(width - 4 - 7 - 65 + 32, row0))
        assert work.hover == "RECORDING"
        step(*point(cx + 55, row0))
        assert work.hover == "RECORDING"
        click(cx + 55, row0)
        assert work.msg == "RECORDING"
        click(width - 4 - 7 - 65 + 32, row0)
        assert h.undos == u0 and len(h.adds) == adds0
        h.ps = 0
        settle(1)
        # SAVE TARGET saves the current target track's chain.
        click(width - 171 - 81 + 48, 277, text="Drum Chain")
        assert work.msg == "CHAIN SAVED  1 FX"
        names = list(work.fxChainLib["names"].values())
        assert names == ["Lead Chain", "Ghost Chain", "Only Ghost", "Drum Chain"], names
        assert list(work.fxChainLib["items"][4].values())[0].name == "VST: Verb (Acme)"
        assert list(work.fxChainLib["items"][4].values())[0].enabled is False
        # Row "..." menu: rename (including duplicate guard), then delete with confirm.
        row3 = 326 + 3 * p_rh + p_rh // 2
        dots_x = width - 4 - 7 - 100 + 15
        click(dots_x, row3, text="Drum Chain 2", hook=hook_for(("重命名", 2)))
        assert work.msg == "CHAIN RENAMED"
        assert list(work.fxChainLib["names"].values())[3] == "Drum Chain 2"
        assert h.prefs["fxChains.1"].endswith("Drum Chain 2") or "Drum Chain 2" in h.prefs["fxChains.1"]
        click(dots_x, row3, text="ghost chain", hook=hook_for(("重命名", 2)))
        assert work.msg == "CHAIN EXISTS" and list(work.fxChainLib["names"].values())[3] == "Drum Chain 2"
        click(dots_x, row3, confirm=7, hook=hook_for(("删除", 3)))
        assert len(list(work.fxChainLib["names"].values())) == 4
        click(dots_x, row3, confirm=6, hook=hook_for(("删除", 3)))
        assert work.msg == "CHAIN DELETED"
        names = list(work.fxChainLib["names"].values())
        assert names == ["Lead Chain", "Ghost Chain", "Only Ghost"], names
        assert h.prefs["fxChain4"] == "0"
        # Reload after delete: remaining presets and their items are intact.
        p.rt.execute("H.work.fxChainLib=nil")
        step()
        names, lists = work.fxChainLib["names"], work.fxChainLib["items"]
        assert list(names.values()) == ["Lead Chain", "Ghost Chain", "Only Ghost"]
        assert [x.name for x in lists[1].values()] == ["VST: Echo (Acme)", "VST: Echo (Acme)", "VST: Gate (Acme)"]
        assert [x.name for x in lists[2].values()] == ["VST: Echo (Acme)", "VST: Ghost (Acme)"]
        assert [x.name for x in lists[3].values()] == ["VST: Ghost (Acme)"]
        # The CHAINS button toggles back to the plug-in list.
        click(195, 338)
        assert s.view is None
        settle(1)
        # Presets are local (machine) data: project switch never drops or writes them.
        h.project = "B"
        step()
        step()
        assert len(h.ext["B"]) == 0
        assert len(list(work.fxChainLib["names"].values())) == 3
        h.project = "A"
        step()
        step()
        assert orders() == base_orders and guids() == base_guids

        # ---- 12. Multi-page ExtState round-trip with a long chain ----
        p.rt.execute("""
local list={}
for i=1,40 do
  local name=i==40 and "VST: 100% Wet | 延迟 (Acme)" or "VST: Echo (Acme)"
  list[i]={name=name,guid="L"..i,enabled=(i%2==0),offline=false,
           params={{name="Delay",value=i/40},{name="Feedback",value=i/100}}}
end
H.tracks[5].fx=list
H.version=H.version+1
H.select(5)
""")
        settle(2)
        click(save_x, save_y, text="Long Chain")
        assert work.msg == "CHAIN SAVED  40 FX", work.msg
        assert int(h.prefs["fxChain4"]) >= 2, h.prefs["fxChain4"]
        p.rt.execute("H.work.fxChainLib=nil")
        step()
        p.rt.execute("H.work:fxChains()")
        long_items = list(work.fxChainLib["items"][4].values())
        assert len(long_items) == 40
        assert long_items[0].name == "VST: Echo (Acme)" and long_items[0].enabled is False
        assert long_items[39].name == "VST: 100% Wet | 延迟 (Acme)" and long_items[39].enabled is True
        p39 = list(long_items[39].params.values())
        assert abs(p39[0].value - 1.0) < 1e-9
        assert p39[1].name == "Feedback"
        assert list(work.fxChainLib["names"].values())[3] == "Long Chain"

    print("OK: FX chain presets save/preview/append/replace, multi-select, PIN, missing, rollback, undo and reload")


if __name__ == "__main__":
    run()
