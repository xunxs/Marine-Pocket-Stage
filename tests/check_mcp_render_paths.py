"""Read-only Action tests for root widths, empty containers and a live nested path."""
from check_mcp_render_scan import fx, model, preview, rejected


# Two same-named containers, one empty. Keep old addresses and GUIDs
# accessible when a slot is removed. A stale address alone proves nothing.
FIXTURE = """
local r=reaper
local t,empty,remote=r.GetTrack(nil,1),r.GetTrack(nil,6),r.GetTrack(nil,7)
local function add(track,i,n,offline)
  local f={guid=string.format("{%%032X}",10000000+track.IP_TRACKNUMBER*100000000+i),fx_name="Twin",params=4,
           fx_ident=n and "__builtin_container" or "A3",parallel=0,container_count=n,offline=offline}
  track.nodes[i]=f
  return f
end
local outer,decoy,inner=add(t,1,2),add(t,33554437,0),add(t,33554440,2)
local prev,last=33554449,33554458
add(t,prev);add(t,last)
t.count=2
outer["container_item.0"],outer["container_item.1"]=33554437,33554440
inner["container_item.0"],inner["container_item.1"]=prev,last
local function save(o)
  local copy={}
  for k,v in pairs(o) do copy[k]=v end
  return function()
    for k in pairs(o) do o[k]=nil end
    for k,v in pairs(copy) do o[k]=v end
  end
end
local reset={save(r),save(t),save(t.nodes),save(inner),save(outer),save(decoy),
             save(empty),save(empty.nodes),save(remote),save(remote.nodes)}
function restore() for _,f in ipairs(reset) do f() end end
local offline=r.TrackFX_GetOffline
local function change()
  hits=hits+1
  %s
end
local phase=%r
hits=0
local final=false
local count,guid,enabled=r.CountTrackMediaItems,r.TrackFX_GetFXGUID,r.TrackFX_GetEnabled
function r.CountTrackMediaItems(track)
  if track==remote then
    final=true
    if phase=="gap" then change() end
  end
  return count(track)
end
function r.TrackFX_GetFXGUID(track,i)
  if phase=="early" and final and track==t and i==0 and hits==0 then change() end
  return guid(track,i)
end
function r.TrackFX_GetEnabled(track,i)
  local value=enabled(track,i)
  if track==t and i==prev and phase==(final and "sibling" or "first") then change() end
  return value
end
if phase=="setup" then change() end
"""


def cases():
    changed = "SNAPSHOT_CHANGED"
    for name, edit in (
        ("tail", 'inner.container_count=3;inner["container_item.2"]=33554467;add(t,33554467,nil,true)'),
        ("decoy", 'decoy.container_count=1;decoy["container_item.0"]=33554446;add(t,33554446,nil,true)'),
        ("root", 'remote.count=2;add(remote,1,nil,true)'),
        ("empty", 'empty.count=1;add(empty,0,nil,true)'),
    ):
        yield name, "setup", edit, "FX_OFFLINE"
        yield name, "gap", edit, changed
        yield name+"-revision", "gap", edit+";r.GetProjectStateChangeCount=function() return 2 end", changed
        yield name+"-online", "gap", edit.replace("nil,true)", "nil,false)"), changed
        if name == "decoy":
            yield name, "early", edit, changed
            yield name+"-chunk", "early", edit+';t.chunk=t.chunk.."\\nFX"', changed
        if name == "tail":
            yield name, "sibling", edit, changed
    for name, edit in (
        ("remove-root", "remote.count=0"),
        ("remove-child", "inner.container_count=1"),
        ("count-nil", "decoy.container_count=nil"),
        ("count-bad", 'inner.container_count="broken"'),
        ("root-nil", "remote.count=nil"),
        ("swap-leaves", 'inner["container_item.0"],inner["container_item.1"]=last,prev'),
    ):
        yield name, "gap", edit, changed
    for name, edit, code in (
        ("inner-offline", "inner.offline=true", "FX_OFFLINE"),
        ("outer-guid", 'outer.guid="{NEW}"', "STALE_FX"),
        ("outer-guid-nil", "outer.guid=nil", "STALE_FX"),
        ("outer-ident", 'outer.fx_ident="other"', "FX_UNAVAILABLE"),
        ("outer-missing", "outer.fx_ident=nil", "FX_UNAVAILABLE"),
        ("offline-nil", "r.TrackFX_GetOffline=function(x,i) if i~=33554440 then return offline(x,i) end end", "FX_UNAVAILABLE"),
        ("offline-error", "r.TrackFX_GetOffline=function(x,i) if i==33554440 then error('read') end return offline(x,i) end", "READ_FAILED"),
    ):
        for phase in ("first", "sibling"):
            yield name, phase, edit, code
    for name, edit in (
        ("inner-swap", 'outer["container_item.0"],outer["container_item.1"]=33554440,33554437'),
        ("outer-shrink", "outer.container_count=1"),
        ("leaf-missing", 'inner["container_item.1"]=nil'),
    ):
        yield name, "sibling", edit, changed


def check():
    fx.emit = lambda **_: None
    failures = []
    for export in (False, True):
        for name, phase, edit, code in cases():
            h = model("remote", 2)
            h.lua.execute(FIXTURE % (edit, phase))
            data = preview(h, export=export)
            detail = data.get("details", {})
            actual = data.get("error", data["state"])
            print("export" if export else "listen", name, phase, code, actual, h.env.hits,
                  detail.get("fx_checked"), detail.get("fx_rechecked"), h.probe["chunks"], data["writes_performed"])
            assert h.env.hits == 1
            if actual != code:
                failures.append((export, name, phase, actual))
            else:
                rejected(data, code)
                assert h.probe["chunks"] == 0
                if phase == "sibling":
                    assert detail["fx_checked"] == 7 and detail["fx_rechecked"] == 5
                if phase == "first":
                    if name in ("outer-ident", "outer-missing"):
                        assert detail["fx_checked"] == 7 and detail["fx_rechecked"] == 1
                    else:
                        assert detail["fx_checked"] == 5
            h.env.restore()
            fresh = preview(h, export=export)
            assert fresh["state"] == "previewed" and fresh["writes_performed"] == 0
            assert h.probe["nodes"] == 7 and h.probe["indexed"] == 0 and h.probe["chunks"] == 9
    print("changed cases and stable retries", 2 * len(list(cases())), "mismatches", len(failures))
    assert not failures, failures


if __name__ == "__main__":
    assert __debug__
    check()
