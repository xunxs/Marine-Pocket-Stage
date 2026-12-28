"""AE01 离线回归。真实服务端契约、命令编码和 Read.lua，内存模拟宿主与源文件。"""
import json
from copy import deepcopy
from unittest.mock import Mock

from jsonschema import Draft202012Validator as Validator

from check_mcp_contract import Capture, project
from check_mcp_send import Scene, build_lab, server


ACTION = build_lab.assemble_action()
OPTIONS = dict(source_offset_ms=175.25, play_rate=1.5, fade_in_ms=3.125, fade_out_ms=30.5)
MODEL = r"""
local r=reaper
local proj,valid=r.EnumProjects(),r.ValidatePtr2
a.guid=("A"):rep(32)
local src={}
path="D:/AE/Media/Kit A/pulse.wav"
clips,takes={},{}
for i=1,total do
  clips[i]={id=i,GUID=("{%032X}"):format(i),D_LENGTH=.4,D_POSITION=1+(i-1)*.4,
    D_VOL=.875,D_FADEINLEN=.01,D_FADEOUTLEN=.02,C_FADEINSHAPE=2,C_FADEOUTSHAPE=4,
    D_FADEINDIR=.25,D_FADEOUTDIR=-.5,D_FADEINLEN_AUTO=-1,D_FADEOUTLEN_AUTO=-1}
  takes[i]={id=i,GUID=("{%032X}"):format(1000+i),P_NAME="pulse",D_VOL=.75,D_PAN=.25,
    D_STARTOFFS=i==1 and .1 or .2,D_PLAYRATE=i==1 and 1.25 or .75,B_PPITCH=i%2}
end
function r.EnumProjects() return proj,unsaved and "" or "D:/AE/fixture.rpp" end
function r.CountMediaItems() return #clips end
function r.CountTrackMediaItems(t) return t==a and #clips or 0 end
function r.GetTrackMediaItem(t,j) assert(t==a);return clips[j+1] end
function r.GetMediaItemTrack(it) assert(clips[it.id]==it);return a end
function r.ValidatePtr2(p,x,kind)
  if kind=="MediaItem*" then return p==proj and clips[x.id]==x end
  if kind=="MediaItem_Take*" then return p==proj and takes[x.id]==x end
  return valid(p,x,kind)
end
function r.GetSetMediaItemInfo_String(it,k,_,w) assert(not w);return true,assert(it[k]) end
r.GetSetMediaItemTakeInfo_String=r.GetSetMediaItemInfo_String
function r.GetMediaItemInfo_Value(it,k) assert(clips[it.id]==it);return it[k] or 0 end
function r.GetMediaItemTakeInfo_Value(t,k) assert(takes[t.id]==t);return t[k] or 0 end
function r.GetItemStateChunk(it)
  local bits={}
  for _,x in ipairs({it,takes[it.id]}) do
    for k,v in pairs(x) do bits[#bits+1]=k.." "..tostring(v) end
  end
  table.sort(bits)
  return true,table.concat(bits,"\n")
end
function r.GetActiveTake(it) return takes[it.id] end
function r.CountTakes(it) return it.count or 1 end
function r.TakeIsMIDI() return false end
function r.GetTakeNumStretchMarkers(t) return t.markers or 0 end
function r.GetMediaItemTake_Source() return src end
function r.GetMediaSourceType() return "WAVE" end
function r.GetMediaSourceParent() end
function r.GetMediaSourceLength() return 1,false end
function r.GetMediaSourceNumChannels() return 1 end
function r.GetMediaSourceSampleRate() return 48000 end
function r.GetMediaSourceFileName() return path end
function r.MarineRead_Sample(name)
  if name~="Kit A/pulse.wav" or absent then return "ERR SAMPLE_MISSING" end
  return "OK "..("a"):rep(64).." "..(replaced and "c" or "b"):rep(64).." 96044 1 48000 48000"
end
function r.UpdateItemInProject() end
local function set(x,k,v)
  mutations=mutations+1
  events[mutations]={id=x.id,key=k,value=v}
  if x.id==2 and fault then
    if fault=="handoff" then takes[1].D_PLAYRATE=.875 end
    return fault=="ignore"
  end
  x[k]=v
  return true
end
function r.SetMediaItemInfo_Value(it,k,v) assert(clips[it.id]==it);return set(it,k,v) end
function r.SetMediaItemTakeInfo_Value(t,k,v) assert(takes[t.id]==t);return set(t,k,v) end
"""


def validator(light):
    return Validator(next(t.inputSchema for t in server.catalog_for(True, light) if t.name == server.PREVIEW))


FULL, LIGHT = validator(False), validator(True)


def request(*ops):
    return dict(project_ref=project, operations=list(ops))


def edit(row, **fields):
    return dict(op="item.edit", item_ref=row["item_ref"], item_version=row["item_version"], **fields)


def wire(*ops):
    args = request(*ops)
    FULL.validate(args)
    LIGHT.validate(args)
    return server.invoke(Capture(True), server.PREVIEW, args)["command"].removeprefix("batch ")


class Lab(Scene):
    def __init__(self, count=2):
        super().__init__(ACTION)
        self.g.total = count
        self.vm.execute(MODEL)

    def snapshot(self):
        return [(dict(self.g.clips[i]), dict(self.g.takes[i])) for i in range(1, self.g.total+1)]

    def rows(self):
        data, _ = self.ask("timeline items - 0 2 -")
        return data["items"]


def timeline_projection():
    lab = Lab(4)
    lab.vm.execute("""
    local r,source=reaper,reaper.GetMediaItemTake_Source
    b.guid=("B"):rep(32)
    function r.CountTrackMediaItems(t) return (t==a or t==b) and 2 or 0 end
    function r.GetTrackMediaItem(t,j) return clips[(t==a and 1 or 3)+j] end
    function r.GetMediaItemTrack(it) return it.id<=2 and a or b end
    function r.TakeIsMIDI(t) return t.id==2 end
    function r.MIDI_CountEvts() return true,3,0,0 end
    function r.TimeMap2_timeToQN(_,s) return s*2 end
    function r.GetMediaItemTake_Source(t) if t.id~=3 then return source(t) end end
    function r.GetActiveTake(it) if it.id~=4 then return takes[it.id] end end
    """)
    host = Mock()
    key = project[2:]

    def page(**opts):
        return server.invoke(host, "marine_timeline_get", dict(project_ref=project, **opts))

    # 未分页响应没有需转换的游标。两次交回同一对象，检查精简没有原地删掉读数。
    raw, _ = lab.ask("timeline items - 0 64 -", key)
    host.query.return_value = raw
    saved = deepcopy(raw)
    short, full = page()["items"], page(full=True)
    assert full == saved == raw
    rows = full["items"]
    assert [it["kind"] for it in rows] == ["audio", "midi", "audio", "empty"]
    details = dict(source_offset_ms=100, play_rate=1.25, preserve_pitch=True, source_length_ms=1000,
                   fade_in_ms=10, fade_out_ms=20, fade_in_shape=2, fade_out_shape=4,
                   fade_in_curve=.25, fade_out_curve=-.5, auto_fade_in_ms=0, auto_fade_out_ms=0,
                   stretch_markers=0)
    assert details.items() <= rows[0].items() and rows[1]["note_count"] == 3
    assert "source_length_ms" not in rows[2] and rows[2]["play_rate"] == .75
    assert short == [{k: v for k, v in it.items() if it["kind"] != "audio" or k not in details} for it in rows]

    # 真正经过服务端游标和 Lua 过滤，中途切换 full 不能越轨、重复或漏项。
    host.query.side_effect = lambda cmd, ref: lab.ask(cmd, key)[0]
    first = page(limit=1)
    middle = page(full=True, cursor=first["next_cursor"], limit=2)
    tail = page(cursor=middle["next_cursor"], limit=1)
    assert first["items"] == short[:1] and middle["items"] == rows[1:3] and tail["items"] == short[3:]
    assert first["total"] == middle["total"] == tail["total"] == 4 and "next_cursor" not in tail
    track = rows[2]["track_ref"]
    assert page(track_ref=track)["items"] == short[2:]
    assert page(track_ref=track, full=True)["items"] == rows[2:]
    assert page(track_ref=track, cursor=first["next_cursor"])["error"] == "STALE_CURSOR"

    # 直接用精简列表的引用、版本编辑。预览旧值与原键回读不受列表投影影响。
    op = edit(first["items"][0], **OPTIONS)
    change, = server.invoke(host, server.PREVIEW, request(op))["changes"]
    assert change["before"] == rows[0] and OPTIONS.items() <= change.items()
    assert lab.g.mutations == lab.g.begun == 0
    batch = wire(op)
    _, proof = lab.ask("prepare " + batch, key)
    receipt = lab.commit(batch, proof, key=key)
    assert receipt["state"] == "applied"
    replay = Mock()
    replay.query.return_value = deepcopy(receipt)
    args = dict(idempotency_key="test")
    status = server.invoke(replay, "marine_changes_status", args)
    assert OPTIONS.items() <= status["verified"][0].items()
    assert server.invoke(replay, "marine_changes_status", dict(args, full=True)) == receipt
    replay.query.assert_called_with("status test")
    print("AE02 片段列表精简与完整投影、混排翻页、轨道过滤、直接编辑和回执通过。")


def contract(first):
    data = server.invoke(Capture(False), "marine_project_get", dict(definitions=["item.edit"]))
    assert not data["writes"] and list(data["definitions"]) == ["item.edit"]
    definition = Validator(data["definitions"]["item.edit"])
    for fields in [OPTIONS, dict(play_rate=.5), dict(fade_out_ms=0), dict(transpose_semitones=2)]:
        definition.validate(edit(first, **fields))
    for key in OPTIONS:
        for value in [None, True, "1", -.01, *([0, .009, 101] if key == "play_rate" else [])]:
            step = edit(first, **{key: value})
            assert not definition.is_valid(step) and not FULL.is_valid(request(step)), (key, value)
    for extra in [dict(transpose_semitones=0), dict(cc=[dict(tick=0, controller=11, value=0)])]:
        step = edit(first, **OPTIONS, **extra)
        args = request(edit(first, muted=True), step)
        assert not definition.is_valid(step)
        error = server._argument_error(server.PREVIEW, args, next(FULL.iter_errors(args)))
        assert error["path"] == ["operations", 1, next(iter(extra))] and not error["writes_performed"]
    assert ",audio," not in wire(edit(first, muted=True))


def edits():
    for fields in [{k: v} for k, v in OPTIONS.items()] + [
        dict(source_offset_ms=0, play_rate=.5, fade_in_ms=0, fade_out_ms=0),
        dict(source_offset_ms=200, play_rate=2, fade_in_ms=100, fade_out_ms=300),
        dict(OPTIONS, start_ms=1050, length_ms=300, muted=True),
    ]:
        lab = Lab()
        first, neighbor = lab.rows()
        assert first["preserve_pitch"] and not neighbor["preserve_pitch"]
        assert first["source_length_ms"] == 1000 and first["source_offset_ms"] == 100
        assert first["fade_in_shape"] == 2 and first["fade_out_curve"] == -.5
        want = lab.snapshot()
        item, take = want[0]
        for key, value in fields.items():
            if key == "source_offset_ms":
                take["D_STARTOFFS"] = value/1000
            elif key == "play_rate":
                take["D_PLAYRATE"] = value
            elif key == "muted":
                item["B_MUTE"] = int(value)
            else:
                native = dict(fade_in_ms="D_FADEINLEN", fade_out_ms="D_FADEOUTLEN",
                              start_ms="D_POSITION", length_ms="D_LENGTH")
                item[native[key]] = value/1000
        batch = wire(edit(first, **fields))
        before, proof = lab.preview(batch)
        assert proof and fields.items() <= before["changes"][0].items(), before
        checked, again = lab.ask(f"verify {proof} {batch}")
        assert proof == again and checked["changes"] == before["changes"]
        assert checked["writes_performed"] == lab.g.mutations == lab.g.begun == 0
        body = lab.commit(batch, proof)
        assert body["state"] == "applied" and lab.g.begun == 1, body
        assert lab.snapshot() == want and lab.g.mutations == len(fields)
        after, other = lab.rows()
        assert neighbor == other and first["item_version"] != after["item_version"]
        assert after == dict(first, **fields, item_version=after["item_version"])
        assert after.items() <= body["verified"][0].items()
        assert fields.items() <= server._compact_verified(body["verified"][0]).items()
        assert lab.preview(wire(edit(after, **fields)))[0]["state"] == "already_satisfied"


def guards():
    lab = Lab()
    first, other = lab.rows()
    for fields, code in [
        (dict(play_rate=2, source_offset_ms=200.125), "INVALID_SOURCE_BOUNDS"),
        (dict(source_offset_ms=500.125), "INVALID_SOURCE_BOUNDS"),
        (dict(fade_in_ms=380.125), "INVALID_FADE_BOUNDS"),
        (dict(length_ms=25, play_rate=.5), "INVALID_FADE_BOUNDS"),
        (dict(start_ms=1001, play_rate=.5), "ITEM_OVERLAP"),
    ]:
        data, proof = lab.preview(wire(edit(other, fade_out_ms=0), edit(first, **fields)))
        assert not proof and data["error"] == code and data["state"] == "rejected", data
        assert data["operation_index"] == 2, data
    for change, code in [
        ("clips[1].C_LOCK=1", "PROTECTED_ITEM"), ("clips[1].I_GROUPID=8", "PROTECTED_ITEM"),
        ("clips[1].count=2", "PROTECTED_ITEM"), ("clips[1].B_LOOPSRC=1", "UNSUPPORTED_AUDIO_SOURCE"),
        ("clips[1].D_FADEOUTLEN_AUTO=.1", "UNSUPPORTED_AUDIO_SOURCE"),
        ("takes[1].markers=1", "UNSUPPORTED_AUDIO_SOURCE"),
        ("unsaved=true", "SAVE_PROJECT_FIRST"), ("absent=true", "SAMPLE_MISSING"),
        ("path='D:/AE/Other/Kit A/pulse.wav'", "SAMPLE_OUTSIDE_PROJECT"),
    ]:
        lab = Lab()
        lab.vm.execute(change)
        data, proof = lab.preview(wire(edit(lab.rows()[0], play_rate=.5)))
        assert not proof and data["error"] == code, data
    for change, code in [("replaced=true", "PLAN_CHANGED"), ("clips[1].D_POSITION=.5", "ITEM_CHANGED"),
                         ("clips[1].GUID='{F}'", "STALE_ITEM")]:
        lab = Lab()
        batch = wire(edit(lab.rows()[0], play_rate=.5))
        proof = lab.plan(batch)
        lab.vm.execute(change)
        assert lab.reject_commit(batch, proof) == code


def recovery():
    for fault in [None, "refuse", "ignore", "handoff"]:
        lab = Lab()
        first, second = lab.rows()
        initial = lab.snapshot()
        batch = wire(edit(first, play_rate=.5), edit(second, fade_in_ms=5))
        lab.g.fault = fault
        result = lab.commit(batch, lab.plan(batch))
        assert lab.g.begun == 1
        calls = [dict(id=1, key="D_PLAYRATE", value=.5), dict(id=2, key="D_FADEINLEN", value=.005)]
        if fault is None:
            assert result["state"] == "applied", result
            initial[0][1]["D_PLAYRATE"] = .5
            initial[1][0]["D_FADEINLEN"] = .005
        elif fault == "handoff":
            initial[0][1]["D_PLAYRATE"] = .875
            assert result["state"] == "partial" and result["remaining_steps"] == [1], result
        else:
            # 拒写或谎报成功而仍是原值，均只应补偿第一项，不能重写第二项。
            calls.append(dict(id=1, key="D_PLAYRATE", value=1.25))
            assert result["state"] == "rolled_back" and result["remaining_steps"] == [], result
            assert result["error"] == ("ITEM_WRITE_FAILED" if fault == "refuse" else "ITEM_READBACK_FAILED")
        assert lab.events == calls and lab.snapshot() == initial
        if fault:
            replay = Mock()
            replay.query.return_value = deepcopy(result)
            assert server.invoke(replay, "marine_changes_status", dict(idempotency_key="test")) == result

    # 第一项只使用原有右裁。第二项写入时用户接手第一项，补偿不得覆盖新值。
    lab = Lab()
    lab.vm.execute("""
    local set=reaper.SetMediaItemInfo_Value
    function reaper.SetMediaItemInfo_Value(it,k,v)
      if it.id==2 then clips[1].D_LENGTH=.2;return false end
      return set(it,k,v)
    end
    """)
    first, second = lab.rows()
    batch = wire(edit(first, length_ms=300), edit(second, fade_in_ms=5))
    result = lab.commit(batch, lab.plan(batch))
    assert result["state"] == "partial" and result["remaining_steps"] == [1]
    assert lab.g.clips[1].D_LENGTH == .2

    for mutation, expected in [
        ("clips[2].D_POSITION=1.1", "ITEM_OVERLAP"),
        ("reaper.GetMediaSourceLength=function() return .1,false end", "SOURCE_CHANGED"),
        ("replaced=true", "SOURCE_CHANGED"),
        ("local p=reaper.EnumProjects();reaper.EnumProjects=function() return p,'D:/XX/other.rpp' end",
         "SAMPLE_OUTSIDE_PROJECT"),
    ]:
        lab = Lab()
        lab.vm.execute("function reaper.UpdateItemInProject() " + mutation + " end")
        batch = wire(edit(lab.rows()[0], play_rate=.5))
        result = lab.commit(batch, lab.plan(batch))
        assert result["error"] == expected and result["state"] in ("partial", "rolled_back"), result


def costs():
    # 仅计预览参数的紧凑 JSON 和本地请求（含 33 字节前缀），不计回复、往返延迟或令牌。
    lab = Lab(598)
    ops, cursor = [], "-"
    while len(ops) < lab.g.total:
        data, _ = lab.ask(f"timeline items - {len(ops)} {server.MAX_TIMELINE} {cursor}")
        assert data["items"]
        ops.extend(edit(row, **OPTIONS) for row in data["items"])
        cursor = data.get("page_version")
    assert len({op["item_ref"] for op in ops}) == len(ops) == 598
    limit = server.BATCH
    refused = server.preview(Capture(True), project, request(*ops[:limit+1]))
    assert refused["error"] == "BAD_BATCH_SIZE" and refused["writes_performed"] == 0
    sizes, total = [], 0
    for i in range(0, len(ops), limit):
        group = ops[i:i+limit]
        cmd = "batch " + wire(*group)
        sizes.append(33 + len(cmd.encode("ascii")))
        total += len(json.dumps(request(*group), separators=(",", ":")).encode("utf8"))
        data, _ = lab.ask(cmd)
        assert data["state"] == "previewed" and len(data["changes"]) == len(group), data.get("error")
    assert max(sizes) <= server.MAX_REQUEST and lab.g.mutations == lab.g.begun == 0
    print(f"598 项各改四字段，每批上限 {limit} 项，共 {len(sizes)} 次预览。参数 JSON 共 {total} 字节，"
          f"本地请求共 {sum(sizes)} 字节，最大 {max(sizes)} / {server.MAX_REQUEST} 字节。")


if __name__ == "__main__":
    timeline_projection()
    contract(Lab().rows()[0])
    edits()
    guards()
    recovery()
    costs()
    print("AE01 离线契约、单项与组合、同源邻居、拒绝零写、回读和补偿通过。")
