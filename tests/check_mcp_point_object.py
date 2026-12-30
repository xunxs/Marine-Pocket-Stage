"""Both directions through the real read model and Action, with a read-only host."""
from pathlib import Path
import re

from check_mcp_context import Host, server

ROOT = Path(__file__).resolve().parents[1]
READER = (ROOT / "src/panel/read_model.lua").read_text("utf8")
PROJECT = "project read pcm context"
MODEL = r"""
local r=reaper
proj=r.EnumProjects()
third=r.GetTrack(proj,2)
voice.name,first.name="Twin","Twin"
voice.nodes[grand].renamed_name,voice.nodes[sibling].renamed_name="Twin","Twin"
function address(input)
  local row,err=deck.point(proj,input)
  return row,err
end
offers=0
function r.MarineRead_Point(command)
  if command=="features" then return "unavailable" end
  calls.point=(calls.point or 0)+1
  if command=="read" then return payload or "none" end
  assert(command:sub(1,6)=="offer ")
  if answer then return answer end
  offers=offers+1
  payload=command:sub(7)
  return "ok"
end
function connect(serial,from,to)
  local s={P_SRCTRACK=voice,P_DESTTRACK=first,I_SRCCHAN=from,I_DSTCHAN=to,
    ["P_ENV:<VOLENV"]={id=2*serial},["P_ENV:<PANENV"]={id=2*serial+1}}
  table.insert(voice.sends,s)
  table.insert(first.receives,s)
  return s
end
main,aux,mono=connect(1,0,0),connect(2,0,2),connect(3,1024,2)
first.receives={mono,main,aux}
function mark(id,region)
  return {GUID=string.format("{12345678-ABCD-ABCD-ABCD-%012X}",id),I_NUMBER=1,
    B_ISREGION=region and 1 or 0,D_STARTPOS=.5,D_ENDPOS=region and 2 or 0,
    P_NAME="片段",B_UISEL=1,B_HIDDEN=0,B_VISIBLE=1,I_CUSTOMCOLOR=0}
end
marks={mark(1),mark(2,true)}
function r.CountProjectMarkers() return #marks end
function r.GetRegionOrMarker(_,i,id) assert(id=="");return marks[i+1] end
function r.GetRegionOrMarkerInfo_Value(_,x,k) return x[k] end
function r.GetSetRegionOrMarkerInfo_String(_,x,k,s,set)
  assert(s=="" and set==false)
  return true,x[k]
end
"""


class Pair(Host):
    def __init__(self):
        super().__init__()
        self.env.deck = self.vm.execute(READER)
        self.vm.execute(MODEL)
        self.run = self.vm.execute

    def share(self, expr, error=None):
        row, state = self.run("return address(" + expr + ")")
        assert state == error, (expr, state)
        if not error:
            self.env.payload = row.payload
        return row

    def read_point(self, state="ok"):
        obj = self.raw(PROJECT + " deck_point")["context"]["deck_point"]
        assert obj["state"] == state, obj
        if state != "ok":
            assert obj == {"state": state}
        return obj

    def offer(self, cmd, state="ok"):
        before = self.env.offers
        response = self.raw("point " + cmd)
        assert set(response) == {"deck_point", "project_ref", "revision", "sampled_at_host_seconds"}, response
        item = response["deck_point"]
        assert item["state"] == state, response
        if state == "ok":
            assert self.env.offers == before + 1
            assert re.fullmatch(r"p1 [a-z]+(?: [a-fA-F0-9]+)+(?: [su])?", self.env.payload)
            assert len(self.env.payload) <= 4096
            row, err = self.env.address(self.env.payload)
            assert row and not err
            return item, row
        assert item == {"state": state} and self.env.offers == before


def track_set():
    p = Pair()
    for cmd in (PROJECT, PROJECT + " edit_cursor", PROJECT + " selected_tracks"):
        assert "deck.point" in p.raw(cmd)["features"] and "point" not in p.calls
    p.read_point("none")
    assert "GetTrack" not in p.calls
    p.share('{kind="track",tr=voice}')
    row = p.read_point()
    assert row["track_name"] == "Twin" and row["track_number"] == 2
    t = row["track_ref"]
    tokens = p.env.payload
    assert p.offer("track " + t)[0] == dict(kind="track", state="ok", track_ref=t)
    assert p.env.payload == tokens
    p.share('{kind="tracks",tracks={voice,first}}')
    refs = p.read_point()["track_refs"]
    assert refs[0] == t and t != refs[1]
    other, _ = p.offer("tracks " + " ".join(reversed(refs)))
    assert other["track_refs"] == refs[::-1]
    p.offer(f"tracks {t} {t}", "ambiguous")
    p.offer("track " + t.replace("abab", "1234"), "stale")
    p.share('{kind="track",tr=master}', "stale")
    p.run("first.guid=voice.guid")
    p.offer("track " + t, "ambiguous")
    p.read_point("ambiguous")
    p.run("voice.guid=third.guid")
    p.read_point("stale")
    p.run('first.guid="C:/private_path"')
    p.read_point("unavailable")
    p.run("proj={}")
    p.share('{kind="track",tr=voice}', "stale")
    print("Explicit reads, duplicate names and identities, ordered sets, other tabs and invalidation OK")


def effects():
    p = Pair()
    control = p.raw(PROJECT + " last_touched_param")["context"]["last_touched_param"]
    fx = control["fx_ref"]
    cmd = "param " + fx + " " + control["param_ref"]
    spec = '{kind="param",tr=voice,idx=grand,id=voice.nodes[grand].guid,param=0,paramIdent="id0"}'
    row = p.share(spec)
    assert row.slots == "2.1.1" and row.paramIdent == "id0"
    sent = p.env.payload
    page = server.invoke(p, "marine_fx_list", dict(project_ref=p.project, fx_ref=fx, full=True))
    actual = page["tracks"][0]["fx"][0]
    assert actual["parameters"][0]["param_ref"] == control["param_ref"]
    for fields in ("deck_point,last_touched_param", "last_touched_param,deck_point"):
        result = p.raw(PROJECT + " " + fields)["context"]["deck_point"]
        assert result["param_name"] == "[hidden]" and result["fx_name"] == "Twin"
        assert result["fx_position"] == actual["position"] and result["fx_slots"] == row.slots
        assert p.calls["TrackFX_GetCount"] == 1
        for field in ("fx_ref", "param_ref", "track_ref", "parent_fx_ref", "index"):
            assert result[field] == control[field]
    assert p.offer(cmd)[1].idx == p.env.grand and p.env.payload == sent
    p.share(spec.replace("id0", "id1"), "stale")
    p.share(spec.replace("idx=grand", "idx=sibling"), "stale")
    p.offer(cmd.replace("k0_", "k1_"), "stale")
    p.run("voice.nodes[grand].params=6")
    p.read_point("stale")
    p.run("voice.nodes[grand].params=0")
    p.offer(cmd, "stale")
    p.run("voice.nodes[grand].params=4")
    p.run("local a=voice.nodes;a[grand],a[sibling]=a[sibling],a[grand]")
    assert p.read_point()["fx_position"] == 2 and p.read_point()["fx_ref"] == fx
    assert p.offer(cmd)[1].slots == "2.1.2"
    p.run('function reaper.TrackFX_GetParamName() return true,"Another control" end')
    p.read_point("stale")
    p.offer(cmd, "stale")
    _, row = p.offer("fx " + fx)
    assert row.idx == p.env.sibling
    p.run('voice.nodes[child].guid="{10000000-0000-0000-0000-000000000001}"')
    p.read_point("stale")
    p.offer("fx " + fx)
    p.run("voice.nodes[grand].guid=voice.nodes[sibling].guid")
    p.read_point("ambiguous")
    p.run("voice.nodes[child].container_count=0")
    p.read_point("stale")
    p.offer("fx " + fx, "stale")
    print("Two containers, same-name siblings, existing param refs, reorder, parent and binding checks OK")


def containers():
    p = Pair()
    p.run("""
        local n=voice.nodes
        other=0x2000017
        n[other]={}
        for k,v in pairs(n[child]) do n[other][k]=v end
        n[1].container_count,n[1]["container_item.1"]=2,other
        n[other].guid="{10000000-0000-0000-0000-000000000002}"
        n[other].container_count,n[child].container_count=1,1
        n[other]["container_item.0"]=sibling
    """)
    p.share('{kind="fx",tr=voice,idx=grand}')
    before = p.read_point()
    p.run("""
        local n=voice.nodes
        n[child],n[other]=n[other],n[child]
        n[child]["container_item.0"],n[other]["container_item.0"]=grand,sibling
        n[grand],n[sibling]=n[sibling],n[grand]
    """)
    after = p.read_point()
    assert before["fx_slots"] == "2.1.1" and after["fx_slots"] == "2.2.1"
    assert dict(before, fx_slots=after["fx_slots"]) == after
    assert p.offer("fx " + before["fx_ref"])[1].idx == p.env.sibling
    p.run("local n=voice.nodes;n[grand],n[sibling]=n[sibling],n[grand]")
    p.read_point("stale")
    print("Same-name parents exchange slots, child follows its parent, reparent invalidates the point OK")


def routes():
    p = Pair()
    row = p.share('{kind="send",tr=first,cat=-1,idx=2,peer=voice}')
    assert row.idx == 1 and row.receive == 2
    incoming = p.env.payload
    p.share('{kind="send",tr=voice,cat=0,idx=1,peer=first}')
    assert incoming == p.env.payload
    data = p.read_point()
    assert data["source_channels"] == [1, 2] and data["destination_channels"] == [3, 4]
    assert (data["source_number"], data["destination_number"]) == (2, 1)
    cmd = "send " + data["source_ref"] + " " + data["destination_ref"]
    assert p.offer(cmd + " 1 3")[1].idx == 1 and incoming == p.env.payload
    p.offer(cmd + " 2 3", "unsupported")
    p.share('{kind="send",tr=voice,cat=0,idx=2}', "unsupported")
    p.share('{kind="send",tr=voice,cat=1,idx=0}', "unsupported")
    p.run("voice.sends={aux,mono,main}")
    assert p.read_point() == data
    assert p.offer(cmd + " 1 3")[1].idx == 0
    p.run("other=connect(4,0,2)")
    p.read_point("ambiguous")
    p.offer(cmd + " 1 3", "ambiguous")
    p.run("voice.sends={other,mono,main};first.receives={mono,main,other}")
    p.read_point("stale")
    p.offer(cmd + " 1 3")
    p.run("first.receives[3]=aux")
    p.read_point("stale")
    p.offer(cmd + " 1 3", "stale")
    print("Send/receive, mono, sidechain, reordering, duplicates, deletion and same-slot replacement OK")


def annotations():
    p = Pair()
    rows = p.raw("timeline markers - 0 10 -")["markers"]
    selected = p.raw("timeline markers selected 0 10 -")["markers"]
    for i, kind in enumerate(("marker", "region")):
        field = kind + "_ref"
        ref = rows[i][field]
        spec = ('{kind="%s",mark={guid=deck.markGuid(proj,%d),label="片段",a=.5,b=%s,num=1}}'
                % (kind, i, "2" if i else ".5"))
        assert p.share(spec).mark.index == i
        assert p.read_point()[field] == ref
        assert p.offer(kind + " " + ref)[1].mark.index == i
        p.offer(kind + " " + selected[i][field])
        p.env.marks[i+1].B_UISEL = 0
        assert p.env.address(p.env.payload) == (None, "stale")
        p.offer(kind + " " + selected[i][field], "stale")
        p.offer(kind + " " + ref)
        p.env.marks[i+1].P_NAME = "renamed"
        p.read_point("stale")
        p.offer(kind + " " + ref, "stale")
        p.env.marks[i+1].P_NAME = "片段"
    p.run("marks[1],marks[2]=marks[2],marks[1]")
    assert p.read_point()["region_ref"] == ref
    p.run("marks[1]=mark(9,true)")
    p.read_point("stale")
    p.run("reaper.GetRegionOrMarker=false")
    assert p.env.deck.markGuid(p.env.proj, 0) is None
    p.read_point("unavailable")
    print("Existing marker/region refs, selected-member validation and identical replacement OK")


def bounds():
    p = Pair()
    p.run("bulk(80,0)")
    row = p.share('{kind="tracks",tracks=selectedTracks}')
    refs = p.read_point()["track_refs"]
    assert len(refs) == 80 and len(row.payload) <= 4096
    p.offer("tracks " + " ".join(refs))
    for cmd in ("track", "unknown xxx", "track " + refs[0] + " extra", "tracks " + " ".join(refs + refs[:1])):
        assert p.raw("point " + cmd) == {"error": "BAD_QUERY"} and not p.calls
    p.run("bulk(81,0)")
    p.share('{kind="tracks",tracks=selectedTracks}', "unsupported")
    p.run("focus={true,2,-1,0,0,0}")
    p.share('{kind="fx",tr=voice,idx=grand}')
    for fields in ("deck_point,focused_fx", "focused_fx,deck_point"):
        ctx = p.raw(PROJECT + " " + fields)["context"]
        assert ctx["focused_fx"]["state"] == "ok" and ctx["deck_point"] == {"state": "unavailable"}
    p.share('{kind="fx",tr=third,idx=511}')
    assert p.read_point()["fx_position"] == 512
    p.share('{kind="fx",tr=reaper.GetTrack(proj,3),idx=0}', "unavailable")
    p.env.payload += " 0"
    p.read_point("stale")
    p.env.payload = "x" * 4097
    p.read_point("stale")
    assert "GetTrack" not in p.calls
    p.run("reaper.MarineRead_Point=nil")
    assert "deck.point" not in p.raw(PROJECT)["features"]
    p.read_point("unavailable")
    p.offer("track " + refs[0], "unavailable")
    assert not p.calls
    print("80 track and 512 FX limits, shared budget, strict wire and old extension OK")


def faults():
    p = Pair()
    p.share('{kind="param",tr=voice,idx=grand,param=0}')
    row = p.read_point()
    cmd = "param " + row["fx_ref"] + " " + row["param_ref"]
    p.run('answer="unavailable"')
    p.offer(cmd, "unavailable")
    p.run('answer=nil; function reaper.time_precise() elapsed=(elapsed or 0)+.26;return elapsed end')
    p.offer(cmd, "unavailable")
    p.run("""
        function reaper.time_precise() return 0 end
        local get=reaper.TrackFX_GetParamName
        function reaper.TrackFX_GetParamName(t,i,k)
          if calls.TrackFX_GetParamName then return true,"replacement" end
          return get(t,i,k)
        end
    """)
    p.offer(cmd, "stale")
    p.run("function reaper.GetProjectStateChangeCount() revision=(revision or 0)+1;return revision end")
    p.offer("track " + row["track_ref"], "stale")
    assert p.raw(PROJECT + " deck_point") == {"error": "SNAPSHOT_CHANGED"}
    print("Unavailable deck, time limit, unstable parameter and revision interrupt delivery OK")


if __name__ == "__main__":
    track_set()
    effects()
    containers()
    routes()
    annotations()
    bounds()
    faults()
