"""Project context via the actual Lua Action and stdio SDK, with a read-only host model."""
import asyncio
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator
from lupa import LuaRuntime
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "src/mcp"))
import build_lab
import server
from probe import read

GET = "marine_project_get"
FIELDS = ["time_selection", "loop_range", "selected_tracks", "selected_items",
          "edit_cursor", "play_cursor", "focused_fx", "last_touched_param"]
SESSION = "ab" * 16
ACTION = build_lab.assemble_action()

MODEL = r"""
local r=reaper
local layout={1,1,5,512,513}
for i=1,260 do layout[#layout+1]=0 end
setup(layout,2,1,3,4,true,"none",0,4,"private_label","")
master,first,voice=r.GetMasterTrack(),r.GetTrack(nil,0),r.GetTrack(nil,1)
-- Top-level 1, first child of that container and two identically named grandchildren.
local nodes=voice.nodes
child,grand,sibling=0x2000005,0x200000b,0x2000011
nodes[child],nodes[grand],nodes[sibling]=nodes[2],nodes[3],nodes[4]
nodes[2],nodes[3],nodes[4]=nil,nil,nil
nodes[1]["container_item.0"]=child
nodes[child]["container_item.0"],nodes[child]["container_item.1"]=grand,sibling
nodes[sibling].fx_ident=nodes[grand].fx_ident
transport,edit,play,dial=0,1.25,6.5,.25
selection,loop={0,0},{2,3.5}
focus,touch={true,0,-1,-1,0,0},{true,1,-1,-1,grand,0}
local function item(t,i)
  return {track=t,token=string.format("{ABCD0000-1234-1234-1234-%012X}",i)}
end
selectedTracks,selectedItems={master,voice},{item(voice,1),item(first,2)}
function bulk(n,m)
  selectedTracks,selectedItems={},{}
  for i=1,n do selectedTracks[i]=r.GetTrack(nil,i-1) end
  for i=1,m do selectedItems[i]=item(voice,i) end
end
r.MarineRead_Sample=false
r.get_config_var_string=false  -- No default MIDI grid supplied by this read-only host.
function r.GetProjectName() return "Demo" end
function r.IsProjectDirty() return 0 end
function r.GetPlayState() return transport end
function r.GetAppVersion() return "model" end
function r.TimeMap2_timeToQN(_,s) return s*2 end
function r.GetCursorPosition() return edit end
function r.GetPlayPosition() return play end
function r.GetProjectLength() return 20 end
function r.GetSet_LoopTimeRange2(p,set,isloop,s,e,seek)
  assert(p==r.EnumProjects() and set==false and s==0 and e==0 and seek==false)
  return table.unpack(isloop and loop or selection)
end
function r.CountSelectedTracks2(_,include) assert(include);return #selectedTracks end
function r.GetSelectedTrack2(_,i,include) assert(include);return selectedTracks[i+1] end
function r.CountSelectedMediaItems() return #selectedItems end
function r.GetSelectedMediaItem(_,i) return selectedItems[i+1] end
function r.IsMediaItemSelected(it) return not it.removed end
function r.IsTrackSelected(t) return not t.removed end
local validate=r.ValidatePtr2
function r.ValidatePtr2(p,t,kind)
  if kind=="MediaItem*" then return t.token~=nil end
  return validate(p,t,kind)
end
function r.GetMediaItemTrack(it) return it.track end
function r.GetSetMediaItemInfo_String(it,k,v,set)
  assert(k=="GUID" and v=="" and set==false)
  return true,it.token
end
function r.CountTrackMediaItems(t) return t==voice and 1 or 0 end
function r.GetTrackMediaItem(t,j) assert(t==voice and j==0);return selectedItems[1] end
function r.GetMediaItemInfo_Value(it,k) return 1 end
function r.GetActiveTake() return nil end
function r.GetItemStateChunk(it,v,set) assert(not set);return true,"private_chunk" end
function r.GetTouchedOrFocusedFX(mode)
  assert(mode==0 or mode==1)
  return table.unpack(mode==1 and focus or touch)
end
function r.TrackFX_GetParamName(t,idx,k) return true,"C:/private_param" end
function r.TrackFX_GetParamNormalized(t,idx,k) return dial end
function r.TrackFX_GetFXGUID(t,i) return t.nodes[i] and t.nodes[i].guid end
calls={}
for _,name in ipairs({"GetCursorPosition","GetPlayPosition","GetSet_LoopTimeRange2","GetTouchedOrFocusedFX",
  "CountSelectedTracks2","CountSelectedMediaItems","GetSelectedTrack2","GetSelectedMediaItem",
  "GetTrack","GetItemStateChunk","TrackFX_GetCount","TrackFX_GetParamNormalized","TrackFX_GetParamName"}) do
  local fn=r[name]
  r[name]=function(...)
    calls[name]=(calls[name] or 0)+1
    return fn(...)
  end
end
"""


class Host:
    """Stand in for the native envelope only. No live REAPER process or profile."""
    project = "p_" + SESSION

    def __init__(self, profile=None):
        self.vm = LuaRuntime(unpack_returned_tuples=True)
        self.vm.execute((TESTS / "fx_budget_model.lua").read_text("utf8"))
        self.vm.execute(MODEL)
        self.action = self.vm.compile(ACTION)
        self.env = self.vm.globals()
        self.reviewed, self.pcm, self.old = False, True, False

    def raw(self, cmd):
        self.vm.execute("calls={};reply=nil")
        self.env.request = SESSION + " 1 " + cmd
        self.action()
        self.calls = dict(self.env.calls)
        assert len(self.env.reply.encode()) < server.MAX_REPLY
        return json.loads(self.env.reply)

    def query(self, command, project=None):
        verb, _, args = command.partition(" ")
        assert verb in ("project", "fx", "tracks", "timeline")
        if verb == "project":
            assert not project and " " not in args
            command = "project " + ("reviewed" if self.reviewed else "read")
            if self.old:
                return self.raw(command + (" pcm" if self.pcm else ""))
            command += (" pcm" if self.pcm else " -") + " context"
            if args:
                command += " " + args
        else:
            assert project == self.project
        return self.raw(command)

    def get(self, *names, **kw):
        return server.invoke(self, GET, dict(context=list(names), **kw) if names else kw)

    def context(self, *names):
        data = self.get(*names)
        assert "context" in data and "tracks" not in data and "private" not in str(data), data
        assert set(data["context"]) == set(names)
        return data["context"] if len(names) != 1 else data["context"][names[0]]


def defaults():
    h = Host()
    for reviewed in (False, True):
        for pcm in (False, True):
            h.reviewed, h.pcm = reviewed, pcm
            plain = h.get()
            assert h.calls == {"GetCursorPosition": 1}
            assert "features" not in plain and "context" not in plain
            assert plain["writes"] == reviewed and plain["audio_measurement"] == pcm
            full = h.get(full=True)
            assert h.calls == {"GetCursorPosition": 1}
            assert "project.context" in full["features"] and "context" not in full
            data = h.get(*reversed(FIELDS), full=True, definitions=["track.rename", "scope"])
            assert list(data["definitions"]) == ["track.rename", "scope"]
            assert set(data["context"]) == set(FIELDS)
            assert {k: v for k, v in data.items() if k not in ("definitions", "context")} == full
            h.old = True
            assert "project.context" not in h.get(full=True)["features"] and h.get() == plain
            assert h.get("edit_cursor")["error"] == "PROJECT_CONTEXT_UNAVAILABLE"
            h.old = False
    for bad in ("unknown", "time_selection,,loop_range", "focused_fx,", "selected_tracks,selected_tracks",
                "time_selection play_cursor"):
        assert h.raw("project read pcm context " + bad) == {"error": "BAD_QUERY"}
    print("Context capability, old host, strict native payload, full/definitions and permissions OK")


def transport():
    h = Host()
    assert h.context("time_selection") == dict(active=False, start_seconds=0, end_seconds=0)
    assert h.calls == {"GetCursorPosition": 1, "GetSet_LoopTimeRange2": 1}
    assert h.context("loop_range") == dict(active=True, start_seconds=2, end_seconds=3.5)
    h.vm.execute("selection,loop={-2,4.125},{3,3}")
    both = h.context("loop_range", "time_selection")
    assert both["time_selection"] == dict(active=True, start_seconds=-2, end_seconds=4.125)
    assert both["loop_range"] == dict(active=False, start_seconds=3, end_seconds=3)
    for state, role in ((0, "stopped"), (1, "playing"), (2, "paused"), (5, "playing"), (6, "paused")):
        h.env.transport = state
        reply = h.get("edit_cursor", "play_cursor")
        assert reply["recording"] == bool(state & 4) and reply["revision"] == "r1"
        assert reply["position_seconds"] == (6.5 if state & 1 else 1.25)
        assert reply["context"]["edit_cursor"] == dict(position_seconds=1.25, position_qn=2.5)
        assert reply["context"]["play_cursor"] == (dict(state=role, position_seconds=6.5, position_qn=13)
                                                   if state else dict(state=role))
        assert h.calls == ({"GetCursorPosition": 1, "GetPlayPosition": 1} if state else {"GetCursorPosition": 1})
    h.vm.execute("transport=1;edit=8;play=10")
    assert h.context("play_cursor")["position_seconds"] == 10 and h.calls == {"GetPlayPosition": 1}
    assert h.context("edit_cursor")["position_seconds"] == 8
    h.vm.execute('selection={"C:/private_range",0}')
    assert h.get("time_selection") == {"error": "READ_UNAVAILABLE"}
    h.vm.execute("play=nil")
    assert h.get("play_cursor") == {"error": "READ_UNAVAILABLE"} and "GetCursorPosition" not in h.calls
    print("Independent time/loop reads and stopped, paused, playing and recording cursors OK")


def selected():
    h = Host()
    a = h.context("selected_tracks", "selected_items")
    assert not ({"GetTrack", "GetItemStateChunk", "TrackFX_GetCount"} & h.calls.keys())
    master, tr = a["selected_tracks"]["rows"]
    assert master == dict(number=0, track_ref="master") and tr["number"] == 2
    assert a["selected_items"]["total"] == 2
    it = a["selected_items"]["rows"][0]
    assert set(it) == {"track_ref", "item_ref"} and it["track_ref"] == tr["track_ref"]
    tracks = server.invoke(h, "marine_tracks_list", dict(project_ref=h.project, fields=["track_ref"]))
    assert tracks["tracks"][1]["track_ref"] == tr["track_ref"]
    page = server.invoke(h, "marine_timeline_get", dict(project_ref=h.project, view="items", track_ref=tr["track_ref"]))
    assert page["items"][0]["item_ref"] == it["item_ref"]
    h.vm.execute("selectedTracks={first};selectedItems={selectedItems[2]}")
    assert h.context("selected_tracks")["rows"][0]["number"] == 1
    assert h.context("selected_items")["rows"] == a["selected_items"]["rows"][1:]
    for n, m in ((0, 0), (256, 128), (257, 129)):
        h.env.bulk(n, m)
        for field, total, cap, api in (("selected_tracks", n, 256, "GetSelectedTrack2"),
                                        ("selected_items", m, 128, "GetSelectedMediaItem")):
            data = h.context(field)
            assert isinstance(data["rows"], list) and len(data["rows"]) == min(cap, total)
            assert data["total"] == total and data["truncated"] == (total > cap)
            assert h.calls.get(api, 0) == min(cap, total) and "GetTrack" not in h.calls and "GetItemStateChunk" not in h.calls
    for code, field, err in (
        ("selectedTracks[1]=selectedTracks[2]", "selected_tracks", "AMBIGUOUS_TRACK"),
        ("selectedItems[1]=selectedItems[2]", "selected_items", "AMBIGUOUS_ITEM"),
        ("selectedItems[1].removed=true", "selected_items", "SNAPSHOT_CHANGED"),
        ('selectedItems[1].token="C:/private_item"', "selected_items", "READ_UNAVAILABLE"),
        ('first.guid="C:/private_track"', "selected_tracks", "READ_UNAVAILABLE"),
    ):
        h.env.bulk(2, 2)
        h.vm.execute(code)
        assert h.get(field) == {"error": err}
    print("Selected object refs, master, empty arrays, caps, restricted reads, stale and unsafe identities OK")


def fx():
    h = Host()
    focus, touch = "focused_fx", "last_touched_param"
    data = h.context(focus, touch)
    assert h.calls == {"GetCursorPosition": 1, "GetTouchedOrFocusedFX": 2, "GetTrack": 2, "TrackFX_GetCount": 2,
                       "TrackFX_GetParamNormalized": 1, "TrackFX_GetParamName": 1}
    a, b = data[focus], data[touch]
    assert a["state"] == b["state"] == "ok" and "index" not in a and "param_ref" not in a
    assert a["track_ref"] != b["track_ref"] and b["index"] == 0 and b["value_normalized"] == .25
    targets = [a["track_ref"], b["track_ref"], "master"]
    tree = server.invoke(h, "marine_fx_list", dict(project_ref=h.project, track_refs=targets, full=True))
    first, second, master = [row["fx"] for row in tree["tracks"]]
    assert a["fx_ref"] == first[0]["fx_ref"]
    assert b["fx_ref"] == second[3]["fx_ref"] and b["parent_fx_ref"] == second[2]["fx_ref"]
    params = server.invoke(h, "marine_fx_list", dict(project_ref=h.project, fx_ref=b["fx_ref"], full=True))
    control = params["tracks"][0]["fx"][0]["parameters"][0]
    assert control["param_ref"] == b["param_ref"] and control["value_normalized"] == b["value_normalized"]
    h.vm.execute("focus={true,1,-1,0,sibling,0};touch[6]=1;dial=.625")
    changed = h.context(touch, focus)
    assert h.calls["TrackFX_GetCount"] == 1
    assert changed[focus]["fx_ref"] == second[4]["fx_ref"] != changed[touch]["fx_ref"]
    assert changed[focus]["parent_fx_ref"] == changed[touch]["parent_fx_ref"]
    assert changed[touch]["index"] == 1 and changed[touch]["value_normalized"] == .625
    h.vm.execute("focus={true,-1,-1,0,0,0};touch={true,-1,-1,0,0,0}")
    current = h.context(touch, focus)
    assert current[focus] == dict(track_ref="master", state="ok", fx_ref=master[0]["fx_ref"])
    assert current[touch] == dict(**current[focus], index=0, value_normalized=.625)
    for value, expected in (
        ("{false}", {"state": "none"}),
        ("{true,1,-1,0,sibling,1}", {"state": "unfocused"}),
        ("{true,1,-1,0,sibling,3}", {"state": "unfocused"}),
        ("{true,0,0,0,0,0}", {"state": "unsupported", "kind": "take"}),
        ("{true,0,-1,0,0x3000005,0}", {"state": "unsupported", "kind": "input"}),
        ("{true,-1,-1,0,0x1000000,0}", {"state": "unsupported", "kind": "monitoring"}),
        ("{true,-2,-1,0,0,0}", {"state": "unavailable"}),
        ("{true,0,-1,0,7,0}", {"state": "unavailable"}),
    ):
        h.vm.execute("focus=" + value)
        assert h.context(focus) == expected
        assert "TrackFX_GetParamName" not in h.calls
        if expected["state"] != "unavailable":
            assert "TrackFX_GetCount" not in h.calls
    h.vm.execute("touch={true,1,-1,0,grand,4}")
    assert h.context(touch) == {"state": "unavailable"} and "TrackFX_GetParamNormalized" not in h.calls
    h.vm.execute("touch[6]=0;voice.nodes[grand].offline=true")
    assert h.context(touch) == {"state": "unavailable"}
    h.vm.execute("voice.nodes[grand].offline=false;dial=0/0")
    assert h.context(touch) == {"state": "unavailable"}
    h.vm.execute("dial=.3;reaper.TrackFX_GetParamFromIdent=function() return -1 end")
    assert "param_ref" not in h.context(touch)
    h.vm.execute('voice.nodes[grand].guid="C:/private_fx"')
    assert h.get(touch) == {"error": "READ_UNAVAILABLE"}
    h.vm.execute("reaper.GetTouchedOrFocusedFX=false")
    assert h.context(focus) == h.context(touch) == {"state": "unavailable"}
    print("Focused vs open, track/master, nested and same-name FX, parameter readback and unsupported chains OK")


def limits():
    h = Host()
    h.vm.execute("focus={true,2,-1,0,511,0};touch={true,2,-1,0,0,0}")
    assert h.context("focused_fx", "last_touched_param")["focused_fx"]["state"] == "ok"
    assert h.calls["TrackFX_GetCount"] == 1
    h.vm.execute("touch[2]=0")
    assert h.get("last_touched_param", "focused_fx") == {"error": "RESULT_TOO_LARGE"}
    assert h.get("focused_fx", "last_touched_param") == {"error": "RESULT_TOO_LARGE"}
    h.vm.execute("focus[2]=3")
    assert h.get("focused_fx") == {"error": "RESULT_TOO_LARGE"}
    assert h.context("last_touched_param")["state"] == "ok"
    h.vm.execute('reaper.TrackFX_GetParamNormalized=function() first.nodes[0].guid="changed";return .1 end')
    assert h.get("last_touched_param") == {"error": "SNAPSHOT_CHANGED"}
    h.vm.execute("local n=0;reaper.GetProjectStateChangeCount=function() n=n+1;return n end")
    assert h.get("loop_range") == {"error": "SNAPSHOT_CHANGED"}
    print("Shared 512 FX limit, action-local tree reuse and mid-read object/project changes OK")


async def sdk(light):
    args = ["-B", "-X", "utf8", str(Path(__file__).resolve()), "serve"]
    params = StdioServerParameters(command=sys.executable, args=args + (["--on-demand"] if light else []))
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert len(tools) == 8 and tools[GET].annotations.readOnlyHint
        schema = Draft202012Validator(tools[GET].inputSchema)
        schema.validate(dict(context=FIELDS, definitions=["track.rename"], full=True))
        project = await read(client, GET, full=True, context=FIELDS, definitions=["track.rename"])
        assert project["catalog_mode"] == ("on_demand" if light else "full")
        assert project["permissions"] == ["read"] and "track.rename" in project["definitions"]
        assert set(project["context"]) == set(FIELDS) and "private" not in str(project)
        assert "context" not in await read(client, GET, full=True)
        for name in FIELDS:
            result = await read(client, GET, project, context=[name])
            assert result["context"] == {name: project["context"][name]} and "features" not in result
        for value in ([], None, False, "time_selection", [None], [42], ["C:/private_input"],
                      [FIELDS[1]] * 2, FIELDS + ["extra"]):
            assert not schema.is_valid(dict(context=value))
            bad = await client.call_tool(GET, dict(context=value))
            assert bad.isError and bad.structuredContent["error"] == "INVALID_ARGUMENTS"
            assert "private" not in str(bad) and "project_ref" not in bad.structuredContent
        bad = await client.call_tool("marine_changes_preview",
                                     dict(project_ref=project["project_ref"], operations=[dict(op="track.rename", name="X")]))
        assert bad.isError and bad.structuredContent["writes_performed"] == 0
        print("stdio SDK, explicit targets, independent fields, errors and catalog", project["catalog_mode"], "OK")


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        server.Bridge = Host
        asyncio.run(server.run(TESTS, "--on-demand" in sys.argv))
    else:
        defaults()
        transport()
        selected()
        fx()
        limits()
        for light in (False, True):
            asyncio.run(sdk(light))
