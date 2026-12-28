"""Exercise both preflight passes with the real Action and a fixed revision."""
from check_mcp_render_scan import fx, model, preview, rejected


def check():
    fx.emit = lambda **_: None
    for layout, count in (("single", 1), ("nested", 4), ("single", 513)):
        h = model(layout, count)
        for export in (False, True):
            result = preview(h, export=export)
            print(layout, count, "export" if export else "listen", result.get("error", result["state"]))
            assert result["state"] == "previewed" and result["writes_performed"] == 0
            assert h.probe["indexed"] == 0 and h.probe["nodes"] == count
            ancestors = 3 if layout == "nested" else 0
            assert h.probe["ident"] == 3 * count + ancestors and h.probe["io_sizes"] == 2 * count

    # After the first pass on the source, move the last leaf up one level.
    # Its address, GUID, preorder, switch and pins still match the old slot.
    for export in (False, True):
        h = model("nested", 4)
        h.lua.execute("""
local r=reaper
local count=r.TrackFX_GetCount
local nodes=r.GetTrack(nil,1).nodes
function r.TrackFX_GetCount(t)
  if t.IP_TRACKNUMBER==8 then
    nodes[1].container_count,nodes[1]["container_item.1"]=2,3
    nodes[2].container_count,nodes[2]["container_item.0"]=0,nil
  end
  return count(t)
end""")
        result = preview(h, export=export)
        rejected(result, "SNAPSHOT_CHANGED")
        # The first changed width is visible at the outer container.
        assert result["details"]["fx_checked"] == 4 and result["details"]["fx_rechecked"] == 1
        assert h.probe["chunks"] == 0
        assert preview(h, export=export)["state"] == "previewed"

        # With both widths unchanged, an actual edge swap still fails at
        # the original first child, even if both old addresses remain live.
        h = model("nested", 5)
        h.lua.execute("""
local r=reaper
local count=r.TrackFX_GetCount
local nodes=r.GetTrack(nil,1).nodes
function r.TrackFX_GetCount(t)
  if t.IP_TRACKNUMBER==8 then
    nodes[2]["container_item.0"],nodes[2]["container_item.1"]=4,3
  end
  return count(t)
end""")
        result = preview(h, export=export)
        rejected(result, "SNAPSHOT_CHANGED")
        assert result["details"]["fx_checked"] == 5 and result["details"]["fx_rechecked"] == 3
        assert h.probe["chunks"] == 0
        assert preview(h, export=export)["state"] == "previewed"
    print("Changed parent slot rejected on recheck, stable new hierarchy accepted")


if __name__ == "__main__":
    assert __debug__
    check()
