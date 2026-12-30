"""Two explicit reads in the real panel/Action modules, no DAW or profile."""
import json
import sys

from check_mcp_point_object import Pair, PROJECT, ROOT

sys.path.insert(0, str(ROOT))
from build_panel import assemble
from build_lab import assembled_actions

ACTIONS = assembled_actions()
ACTION = ACTIONS["Read.lua"]
PANEL = assemble()
MODULE = ACTION.split("local reader=(function()\n", 1)[1].split("\nlocal function array()", 1)[0].rsplit("\nend)()", 1)[0]
CORE = (ROOT / "src/panel/point_changes.lua").read_text("utf8").rstrip()
assert CORE in MODULE and CORE in PANEL
CODEC = ACTION[ACTION.index("local compactJSON"):ACTION.index("local function requireThat(")]
SESSION = "ab" * 16

MODEL = r"""
local r=reaper
for _,s in ipairs(voice.sends) do
  s.I_SENDMODE,s.D_VOL,s.I_MIDIFLAGS,s.B_MUTE=0,1,31,0
  s.D_PAN,s.D_PANLAW,s.B_PHASE,s.B_MONO,s.I_AUTOMODE=0,-1,0,0,-1
end
rev,clock=1,10
function r.GetProjectStateChangeCount() return rev end
function r.time_precise() return clock end
function r.TrackFX_GetEnabled(t,i) return not t.nodes[i].bypass end
function r.TrackFX_GetParamName(t,i,k)
  local n=t.nodes[i]
  return true,n.label or "Control "..k
end
function r.TrackFX_GetParamNormalized(t,i,k)
  local n=t.nodes[i]
  return n[k] or .5
end
function r.TrackFX_FormatParamValueNormalized(t,i,k,v)
  return true,t.nodes[i].display or tostring(v*100).." %"
end
function r.GetItemStateChunk() error("no chunks") end
function r.GetTrackStateChunk() error("no chunks") end
function r.CountTrackMediaItems(t) return #(t.items or {}) end
function r.GetTrackMediaItem(t,i) return t.items[i+1] end
function r.GetMediaItemInfo_Value(it,k) return it[k] or 0 end
function r.GetActiveTake(it) return it.take end
function r.GetMediaItemTakeInfo_Value(t,k) return t[k] or 0 end
function r.GetSetMediaItemTakeInfo_String(t,k,v,set)
  assert(k=="GUID" and v=="" and not set)
  return true,t.token
end
function r.TakeIsMIDI(t) return t.midi==true end
function r.MIDI_CountEvts(t) return 1,#t.notes,#t.cc,0 end
function r.MIDI_GetNote(t,i) return true,table.unpack(t.notes[i+1]) end
function r.MIDI_GetCC(t,i) return true,table.unpack(t.cc[i+1]) end
function r.CountTrackEnvelopes(t) return #(t.envs or {}) end
function r.GetTrackEnvelope(t,i) return t.envs[i+1] end
function r.GetEnvelopeName(e) return true,e.name end
function r.CountEnvelopePoints(e) return #e end
function r.CountAutomationItems(e) return e.automation or 0 end
function r.GetEnvelopePoint(e,i) return true,table.unpack(e[i+1]) end
item=selectedItems[1]
item.D_POSITION,item.D_LENGTH,item.D_VOL=2,3,1
take={midi=true,token=string.rep("A",32),D_PLAYRATE=1,notes={{false,false,0,480,0,60,81},
  {false,false,240,480,1,61,82}},cc={{false,false,0,176,0,1,3}}}
item.take=take
voice.items={item}
env={id=51,name="Volume",{0,1,0,0,false},{1,.2,5,.25,true}}
voice.envs={env}
leaf=voice.nodes[grand]
-- Only acyclic values. Simulate the caller's private round trip, including NULs.
function copy(x,seen)
  if type(x)~="table" then
    assert(type(x)=="boolean" or type(x)=="string" or type(x)=="number")
    return x
  end
  seen=seen or {}
  assert(not seen[x] and x~=proj and x~=item and x~=take and x~=voice and x~=first)
  seen[x]=true
  local y={}
  for k,v in pairs(x) do
    assert(type(k)=="string" or math.tointeger(k))
    y[k]=copy(v,seen)
  end
  return y
end
function sample(previous)
  local x,why=deck.observePoint(proj,payload,previous)
  if x then x=copy(x) end
  return x,why
end
"""


class Delta(Pair):
    def __init__(self):
        super().__init__()
        self.env.deck = self.vm.execute(MODULE)
        self.env.key = SESSION
        self.run(CODEC + "\nwire=encode\n" + MODEL)

    def begin(self, expr, reason=None):
        if expr == "item":
            self.run("""payload="p1 item "..voice.guid:gsub("[{}%-]","").." "..item.token:gsub("[{}%-]","")""")
        elif expr:
            self.share("{" + expr + "}")
        self.env.start, why = self.env.sample()
        assert reason == why and bool(self.env.start) == (why is None), (expr, why)
        if self.env.start:
            assert self.env.start.payload == self.env.payload
        return self

    def diff(self, change="", reason=None):
        self.run("clock=clock+1;rev=rev+1;" + change)
        text, why = self.run("""
            local last,err=sample(start)
            if not last then return nil,err end
            local diff,reason=deck.pointChanges(start,last,key)
            return diff and wire(diff),reason
        """)
        assert reason == why, (why, change, text)
        if reason:
            assert not text
            return
        assert "private" not in text.replace("private_state", "") and "C:" not in text and "<VOLENV" not in text, text
        result = json.loads(text)
        assert result["change_count"] == len(result["changes"])
        assert result["before_revision"] == self.env.start.revision
        assert result["after_revision"] == "r" + str(self.env.rev)
        assert result["scope"]["kind"] == self.env.start.kind
        return result


TRACK = 'kind="track",tr=voice'
GROUP = 'kind="tracks",tracks={first,voice}'
FX = 'kind="fx",tr=voice,idx=grand'
PARAM = 'kind="param",tr=voice,idx=grand,param=0'
SEND = 'kind="send",tr=first,cat=-1,idx=2,peer=voice'


def mix():
    h = Delta().begin(GROUP)
    refs = h.read_point()["track_refs"]
    assert h.diff("selectedTracks={third};third.D_VOL=.1;env[2][5]=false;take.notes[1][1]=true")["changes"] == []
    data = h.diff("""
      first.name="Double";voice.name="和声";voice.D_VOL=.5;voice.B_MAINSEND=0
      voice.I_SOLO=2;voice.B_MUTE=1;voice.D_PAN=.3;voice.parent=first
      leaf.bypass=true;leaf[1]=.75;aux.D_VOL=.25
      env[2][2]=.5;take.notes[2][7]=42;take.cc[1][7]=9
    """)
    assert data["scope"]["track_refs"] == refs
    rows = data["changes"]
    assert [x["kind"] for x in rows] == ["track", "send", "track", "param", "fx", "item", "envelope"], rows
    left, send, right, param, fx, it, env = rows
    assert right["after"]["parent_ref"] == left["track_ref"] == refs[0]
    assert right["after"]["name"] == "和声" and right["after"]["gain_linear"] == .5
    assert right["after"]["solo_mode"] == 2 and right["after"]["muted"] and not right["after"]["main_send"]
    assert send["source_ref"] == refs[1] and send["destination_ref"] == refs[0]
    assert send["before"]["destination_first"] == 3 and send["after"]["gain_linear"] == .25
    assert param["index"] == 1 and fx["fx_ref"] == param["fx_ref"] and not fx["after"]["enabled"]
    assert it["after"]["notes"]["first_ppq"] == 240 and it["before"]["controls"]["last_ppq"] == 0
    assert env["before"]["points"]["last_seconds"] == 1
    assert h.diff() == dict(data, after_revision="r4", after_host_seconds=13)
    h.diff("first.guid=voice.guid", "ambiguous")
    h.diff("first.guid=string.rep('B',32)", "stale")
    print("Frozen group, ordered refs, deduped route, visible mix/FX, active MIDI, base envelope, removal OK")


def effects():
    h = Delta().begin(PARAM)
    refs = h.read_point()
    assert h.diff("leaf[1]=.75;leaf.bypass=true;voice.D_VOL=.1;voice.nodes[sibling][0]=.2")["changes"] == []
    row, = h.diff("leaf[0]=.9;local n=voice.nodes;n[grand],n[sibling]=n[sibling],n[grand]")["changes"]
    assert row["kind"] == "param" and row["before"]["value_normalized"] == .5
    for key in ("track_ref", "fx_ref", "param_ref", "index"):
        assert row[key] == refs[key], (key, row, refs)
    h.diff('leaf.label="rebound"', "stale")
    h.diff('leaf.label=nil;voice.nodes[child].guid=string.rep("A",32)', "stale")
    h = Delta().begin(FX)
    row, = h.diff('leaf.params=5')["changes"]
    assert row["parameter_layout_changed"] and row["after"]["param_count"] == 5
    h.diff('leaf.guid=voice.nodes[sibling].guid', "ambiguous")
    h = Delta().begin(TRACK)
    rows = h.diff("local n=voice.nodes;n[grand],n[sibling]=n[sibling],n[grand]")["changes"]
    assert len(rows) == 2 and all(x["kind"] == "fx" for x in rows)
    rows = h.diff('voice.nodes[child].container_count=1')["changes"]
    assert sum(x["change"] == "removed" for x in rows) == 1
    h.diff('voice.nodes[grand].fx_ident="different"', "stale")
    print("Nested FX, exact single-param scope, existing parameter refs, same-name siblings, topology OK")


def routes():
    h = Delta().begin(SEND)
    v = h.diff("main.D_VOL=.4;voice.sends={aux,main,mono};aux.D_PAN=-.25")
    row, = v["changes"]
    assert v["scope"]["source_channels"] == [1, 2] and v["scope"]["destination_channels"] == [3, 4]
    assert row["after"]["pan"] == -.25 and row["before"]["pan"] == 0
    h.diff("aux.I_DSTCHAN=4", "stale")
    h.diff("aux.I_DSTCHAN=2;connect(4,0,2)", "ambiguous")
    h.diff("voice.sends={voice.sends[4]};first.receives={first.receives[4]}", "stale")
    h = Delta().begin(TRACK)
    row, = h.diff("aux.I_DSTCHAN=4")["changes"]
    assert row["after"]["destination_first"] == 5
    row, = h.diff("voice.sends={main,mono}")["changes"]
    assert row["change"] == "removed" and "after" not in row
    print("Send identity, gain/pan, channel mapping, reordering, ambiguity and same-slot replacement OK")


def midi():
    h = Delta().begin("item")
    ref = h.raw(PROJECT + " selected_items")["context"]["selected_items"]["rows"][0]["item_ref"]
    assert not h.diff("take.notes[1][1]=true;voice.D_VOL=.7;leaf[1]=.1")["changes"]
    data = h.diff("take.notes[1][7]=70;take.notes[2][4]=960")
    rows = data["changes"]
    assert data["scope"]["item_ref"] == ref and all(x["item_ref"] == ref for x in rows)
    one, two = rows
    assert one["before"]["velocity"] == 81 and one["after"]["velocity"] == 70 and one["after"]["channel"] == 1
    assert two["before"]["end_ppq"] == 480 and two["after"]["end_ppq"] == 960
    data = h.diff("take.notes[1][3]=120;take.notes[2][6]=64")
    assert [x["change"] for x in data["changes"]] == ["removed", "removed", "added", "added"]
    h.diff("take.token=string.rep('F',32)", "stale")
    h.diff("voice.items={}", "stale")
    h = Delta()
    h.run("take.notes[2]=copy(take.notes[1])")
    h.begin("item")
    data = h.diff("take.notes[2][7]=1")
    assert [x["change"] for x in data["changes"]] == ["removed", "added"]
    data = h.diff("take.notes[1],take.notes[2]=take.notes[2],take.notes[1]")
    assert [x["change"] for x in data["changes"]] == ["removed", "added"]
    data = h.diff("take.notes[2]=nil")
    assert data["changes"][-1]["after"]["note_count"] == 1
    h.diff("voice.items[2]=item", "ambiguous")
    h = Delta().begin(TRACK)
    row, = h.diff('take.token=string.rep("E",32)')["changes"]
    assert row["active_take_changed"]
    print("Single MIDI item, duration/velocity, event disambiguation, pitch/time, take replacement OK")


def limits():
    h = Delta()
    h.run("group={};for i=1,80 do group[i]=reaper.GetTrack(proj,i+3) end")
    h.begin('kind="tracks",tracks=group')
    data = h.diff("group[80].D_VOL=0")
    assert data["changes"][0]["track_ref"] == data["scope"]["track_refs"][79]
    assert data["changes"][0]["after"]["silent_gain"]
    h.run('payload=payload.." "..string.rep("A",32)')
    h.begin(None, "unsupported")
    h = Delta()
    h.run("leaf.params=8192")
    h.begin(FX)
    row, = h.diff("leaf[8191]=.25")["changes"]
    assert row["index"] == 8191 and row["after"]["display"] == "25.0 %"
    assert len(h.diff("for i=0,254 do leaf[i]=.25 end")["changes"]) == 256
    h.diff("leaf[255]=.25", "limit")
    h.diff("leaf.params=8193", "limit")
    h = Delta().begin(TRACK)
    h.diff("for i=1,8193 do env[i]=env[1] end", "limit")
    h.diff("voice.envs={};for i=1,8192 do take.notes[i]=take.notes[1] end", "limit")
    h.diff("voice.items={};for i=1,1025 do voice.sends[i]=main end", "limit")
    h = Delta().begin(TRACK)
    h.diff("voice.count=513", "limit")
    h = Delta().begin(TRACK)
    h.diff("function reaper.time_precise() clock=clock+.04;return clock end", "timeout")
    print("80 tracks, 8192 parameters, last control, 256 changes, larger replies, points, events, routes, FX and timeout OK")


def privacy_and_drift():
    h = Delta()
    h.run(r"""
      leaf.fx_ident="C:/private_path/effect.dll";leaf.display="C:/private_value.wav"
      leaf.label="prefix "..string.char(0xe2,0x80,0xae).."private_control"
      leaf.renamed_name="/private/fx";env.name="C:\\private"
    """)
    h.begin(TRACK)
    rows = h.diff('leaf[0]=.4;leaf.bypass=true;env[1][2]=.2;voice.name="C:/private"')["changes"]
    assert len(rows) == 4
    assert all(row["after"]["name"] == "[hidden]" for row in rows)
    assert rows[1]["after"]["display"] == "[hidden]"
    h.env.key = None
    data = h.diff()
    assert len(data["scope"]["track_id"]) == 32 and "param_id" in data["changes"][1]
    h.diff("leaf[0]=0/0", "unavailable")
    h.diff("leaf[0]=.5;function reaper.TrackFX_GetParamFromIdent() return -1 end", "unavailable")
    h = Delta().begin(FX)
    h.diff("""
      local get=reaper.TrackFX_GetParamNormalized
      function reaper.TrackFX_GetParamNormalized(t,i,k)
        if k==3 then leaf[0]=.6 end
        return get(t,i,k)
      end
    """, "stale")
    h.diff("function reaper.TrackFX_GetParamNormalized() rev=rev+1;return .4 end", "stale")
    h = Delta().begin(FX)
    h.diff("proj={}", "stale")
    h = Delta().begin(FX)
    h.share("{" + PARAM + "}")
    h.diff("", "stale")
    h.run('payload=payload.." with "..payload')
    h.begin(None, "unsupported")
    h = Delta().begin(TRACK)
    h.diff('third.guid=first.guid', "ambiguous")
    h = Delta().begin(TRACK)
    h.diff('function reaper.GetEnvelopePoint() error({point="C:/private/path"}) end', "unavailable")
    print("Path/bidi filtering, nonfinite and unsafe bindings, drift with and without revision, wrong scopes OK")


def static_read_only():
    import re
    apis = set(re.findall(r"\br\.([a-zA-Z0-9_]+)", CORE))
    allowed = ("Count", "Get", "TrackFX_Get", "TrackFX_Format", "MIDI_Count", "MIDI_Get")
    assert not {k for k in apis if not k.startswith(allowed)} - {
        "EnumProjects", "ValidatePtr2", "time_precise", "TakeIsMIDI"}
    assert "Chunk" not in CORE and "StateChunk" not in CORE and "ExtState" not in CORE
    assert "defer" not in CORE and "Show" not in CORE and "Undo" not in CORE
    print("Assembled panel/Action use identical core, no setters, chunks, deferred polling or undo API OK")


if __name__ == "__main__":
    vm = Delta().vm
    for source in [PANEL, *ACTIONS.values()]:
        vm.compile(source)
    for case in (static_read_only, mix, effects, routes, midi, limits, privacy_and_drift):
        case()
