"""用真实服务契约、桥接校验和 Read.lua 核对物理 MIDI 摘要。仅内存模拟宿主。"""
import json
from pathlib import Path
import struct
import sys

from jsonschema import Draft202012Validator
from lupa import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/mcp"))
from bridge import Bridge, MAX_REPLY, MAX_REQUEST
from build_lab import assemble_action
from server import catalog_for, invoke


def raw(events):
    data = bytearray()
    previous = 0
    for ppq, flags, msg in events:
        data += struct.pack("<iBI", ppq-previous, flags, len(msg)) + msg
        previous = ppq
    return bytes(data)


def digest(events):
    # 从原始测试坐标独立复算，不解读 Lua 所用的增量缓冲。
    h = 14695981039346656037
    for ppq, flags, msg in events:
        for byte in struct.pack("<qBI", ppq, flags, len(msg)) + msg:
            h = ((h ^ byte) * 1099511628211) % (1 << 64)
    return f"{h:016x}"


lua = LuaRuntime(unpack_returned_tuples=True)
lua.execute("""
reaper=setmetatable({}, {__index=function(_,api) unexpected=api end})
local r=reaper
project,rev,clock,reads,deferred={},17,0,0,0
pool,blank={},{raw=""}
clips={}
for i=1,7 do
  local t={guid=string.format("{%032X}",100+i),source=i==2 and blank or pool}
  clips[i]={guid=string.format("{%032X}",math.min(i,6)),active=t,takes={t},
            D_POSITION=i/2,D_LENGTH=1.25,B_MUTE=0,B_LOOPSRC=0}
end
clips[1].takes[2]={guid=string.format("{%032X}",200),source=blank}
clips[3].B_LOOPSRC=1
clips[4].active,clips[4].takes=nil,{}
clips[5].active.audio=true
function r.set_action_options(n) assert(n==3) end
function r.defer() deferred=deferred+1 end
function r.MarineRead_Claim() return request end
function r.MarineRead_Reply(v) response=v end
function r.EnumProjects() return project end
function r.GetProjectStateChangeCount() return rev end
function r.time_precise() return clock end
function r.CountTracks() return 1 end
function r.GetTrack() return clips end
function r.GetTrackGUID() return string.rep("B",32) end
function r.CountTrackMediaItems() return #clips end
function r.GetTrackMediaItem(_,i) return clips[i+1] end
function r.GetSetMediaItemInfo_String(it,k,_,write)
  if write or k~="GUID" then unexpected=k end
  return true,it.guid
end
r.GetSetMediaItemTakeInfo_String=r.GetSetMediaItemInfo_String
function r.GetMediaItemInfo_Value(it,k) return it[k] end
function r.GetActiveTake(it) return it.active end
function r.CountTakes(it) return #it.takes end
function r.TakeIsMIDI(t) return not t.audio end
function r.MIDI_GetAllEvts(t)
  reads=reads+1
  if fault=="revision" then rev=rev+1
  elseif fault=="tab" then project={}
  elseif fault=="budget" then clock=clock+1 end
  return t.source.raw~=nil,t.source.raw
end
function r.GetProjectName() return "BC01" end
function r.GetAppVersion() return "mock" end
function r.get_config_var_string(k) assert(k=="miditicksperbeat"); return true,"960" end
function r.TimeMap_GetTimeSigAtTime() return 4,4,120 end
function r.GetPlayState() return 0 end
r.IsProjectDirty,r.GetCursorPosition,r.TimeMap2_timeToQN,r.GetProjectLength=
  r.GetPlayState,r.GetPlayState,r.GetPlayState,r.GetPlayState
""")
g = lua.globals()
read = lua.compile(assemble_action())
project = "p_" + "a"*32
track = "t_" + project[2:14] + "_" + "B"*32
refs = [f"{track}_i_{i:032X}" for i in range(1, 1026)]
tool = "marine_timeline_get"
base = dict(project_ref=project, view="midi_digest", item_refs=refs[:3])


class Memory(Bridge):
    reviewed = False
    session = project[2:]
    calls = 0
    corrupt = None

    def read_text(self, encoding):
        return f"1 {'0'*32} {'0'*32} {self.session} event"

    def _exchange(self, pid, addr, message):
        assert len(message) <= MAX_REQUEST
        cmd = message[33:].decode("ascii")
        assert cmd == "project" or cmd.startswith("timeline midi_digest ")
        if cmd == "project" and self.reviewed:
            cmd += " reviewed"
        self.calls += 1
        g.request, g.response = self.session + " 0 " + cmd, None
        read()
        assert g.unexpected is None and g.deferred == self.calls, g.unexpected
        assert len(g.response.encode()) <= MAX_REPLY
        if self.corrupt:
            reply = json.loads(g.response)
            self.corrupt(reply)
            return json.dumps(reply).encode()
        return g.response.encode()


host = Memory(Path())
host.file = host  # 仅提供模拟绑定，禁用真实会话文件和命名管道。
schema = next(t.inputSchema for t in catalog_for(True) if t.name == tool)
validator = Draft202012Validator(schema)


def page(targets=refs[:3], **opts):
    args = dict(base, item_refs=targets, **opts)
    validator.validate(args)
    data = invoke(host, tool, args)
    assert "error" not in data, data
    return data


events = [(-5, 3, b"\x9f\x01\x02"), (2, 0, b"\x9f\x01\x00"), (7, 0, b""),
          (8, 0, b"\xe0\x01\x40"), (8, 0, b"\xe1\x02\x40"), (9, 0x51, b"\xb1\x77\x05"),
          (9, 0, b"\xff\x0fCCBZ \0"), (8, 0, b"\xf0\x00\xf7"), (12, 0, b"\xb0\x7b\x00")]
g.pool.raw = raw(events)
for reviewed in (False, True):
    host.reviewed = reviewed
    info = invoke(host, "marine_project_get", {"full": True})
    assert info["read_only"] is not reviewed and "midi.digest" in info["features"]
    for demand in (False, True):
        entry = next(t for t in catalog_for(reviewed, demand) if t.name == tool)
        assert entry.inputSchema == schema and entry.annotations.readOnlyHint
        rows = page(full=demand)["midi_digest"]
        assert [r["digest"] for r in rows] == [digest(events), digest([]), digest(events)]
        assert rows[0] == dict(item_ref=refs[0], digest=digest(events), take_count=2, take_guid=g.clips[1].active.guid,
                               start_ms=500, length_ms=1250, muted=False, looped=False,
                               records=9, note_ons=1, cc=1, bends=2)
        assert rows[2]["looped"] and rows[2]["take_guid"] != rows[0]["take_guid"]
assert page(refs[2::-1])["midi_digest"] == rows[::-1]
# 只改非活动 take 不影响活动源。切换后能读到跨越 32 位的绝对坐标。
far = [(2**31-1, 0, b""), (2**32-2, 0, b""), (2**32+1, 0, b"\x80\x01\x00")]
g.blank.raw = raw(far)
clip = g.clips[1]
assert page(refs[:1])["midi_digest"] == rows[:1]
clip.active = clip.takes[2]
switched = page(refs[:1], start_ppq=2**32, end_ppq=2**32+2)["midi_digest"][0]
assert switched["take_guid"] == clip.active.guid and switched["digest"] == digest(far[-1:])
clip.active, g.blank.raw = clip.takes[1], b""
print("只读与可写、完整与按需目录一致。多 take、空源、循环、反排、64 位 PPQ 独立复算通过。")

window = dict(start_ppq=8, end_ppq=9)
part = page(refs[:1], **window)
assert part["scope"] == dict(source="active_take", algorithm="fnv1a64-ppq-v1", **window)
selected = [e for e in events if e[0] == 8]
assert part["midi_digest"] == [dict(rows[0], records=3, note_ons=0, cc=0, digest=digest(selected))]
for i, event in [(0, (-5, 3, b"\x9f\x01\x03")), (2, (6, 0, b"")), (3, (8, 0, b"\xe0\x00\x40")),
                 (5, (9, 0x51, b"\xb1\x77\x04")), (5, (9, 0x11, events[5][2]))]:
    changed = [*events[:i], event, *events[i+1:]]
    g.pool.raw = raw(changed)
    expected = digest(changed)
    assert expected != digest(events)
    assert page()["midi_digest"] == [dict(rows[0], digest=expected), rows[1], dict(rows[2], digest=expected)]
    assert (page(refs[:1], **window) == part) == (i != 3)
g.pool.raw = raw(events[:3] + events[4:5] + events[3:4] + events[5:])
assert page(refs[:1], **window)["midi_digest"][0]["digest"] != digest(selected)
g.pool.raw = raw(events)
g.clips[1].D_POSITION, g.clips[1].B_MUTE = 2, 1
assert page()["midi_digest"] == [dict(rows[0], start_ms=2000, muted=True), *rows[1:]]
print("力度、同刻弯音低位、CC 与标志位均定位到共享的两项。窗口、同刻换序、位置和静音通过。")

before = host.calls
for bad in (dict(limit=0), dict(limit=129), dict(cursor="bad"), dict(start_ppq=2**53),
            *(dict(item_refs=v) for v in ([], refs, [refs[0]]*2, ["bad"]))):
    assert not validator.is_valid({**base, **bad})
assert not validator.is_valid(dict(view="midi_digest", item_refs=refs[:1]))
for bad in (dict(channel=1), dict(note_refs=False), dict(track_ref=track), dict(item_ref=refs[0]), dict(view="items")):
    assert invoke(host, tool, {**base, **bad}) == {"error": "BAD_TARGETS"}
assert invoke(host, tool, dict(project_ref=project, view="midi_digest")) == {"error": "BAD_TARGETS"}
for bad in (dict(start_ppq=0), dict(end_ppq=9), dict(start_ppq=9, end_ppq=9), dict(start_ppq=9, end_ppq=8)):
    assert invoke(host, tool, {**base, **bad}) == {"error": "INVALID_PPQ_WINDOW"}
assert host.calls == before

before = g.reads
first = page(limit=1)
cursor = first["next_cursor"]
assert g.reads == before+1
assert (first["total"], first["offset"], first["page_checked"], first["remaining"]) == (3, 0, 1, 2)
last = page(limit=2, cursor=cursor)
assert g.reads == before+3
assert (last["total"], last["offset"], last["page_checked"], last["remaining"]) == (3, 1, 2, 0)
assert last["midi_digest"] == rows[1:] and "next_cursor" not in last
for bad in (window, dict(item_refs=[refs[0], refs[2], refs[1]]), dict(item_refs=refs[:2]),
            dict(project_ref="p_"+"c"*32), dict(cursor=cursor.replace("_1_", "_2_"))):
    assert invoke(host, tool, {**base, "cursor": cursor, **bad}) == {"error": "STALE_CURSOR"}
host.session = "d"*32
assert invoke(host, tool, base) == {"error": "BINDING_CHANGED"}
host.binding = None
assert invoke(host, tool, base) == {"error": "PROJECT_CHANGED"}
foreign = page(project_ref="p_"+host.session)
assert foreign["page_checked"] == 0 and all(r["reason"] == "STALE_ITEM" for r in foreign["midi_digest"])
host.session, host.binding = project[2:], None
g.rev += 1
assert invoke(host, tool, dict(base, cursor=cursor)) == {"error": "STALE_CURSOR"}
for fault in ("tab", "revision"):
    g.fault = fault
    assert invoke(host, tool, base) == {"error": "SNAPSHOT_CHANGED"}
g.fault = None
print("无效参数不进宿主。分页、换序、改范围、重绑、换工程及读取中的变化均拒绝。")

wide = page(refs[:1024], limit=128, start_ppq=1-2**53, end_ppq=2**53-1)
assert (wide["total"], wide["remaining"], wide["page_checked"]) == (1024, 896, 3)
assert [r["reason"] for r in wide["midi_digest"][3:7]] == [
    "NO_ACTIVE_TAKE", "NOT_MIDI", "AMBIGUOUS_ITEM", "STALE_ITEM"]
for broken in (None, b"\0", raw(events)[:-1]):
    g.pool.raw = broken
    failed = page()
    assert failed["page_checked"] == 1 and failed["midi_digest"][1] == rows[1]
    assert failed["midi_digest"][0] == dict(item_ref=refs[0], reason="MIDI_UNAVAILABLE")
g.pool.raw = bytes(4*1024*1024+1)
assert [r["reason"] for r in page()["midi_digest"]] == ["MIDI_SOURCE_TOO_LARGE"] + ["MIDI_PAGE_BUDGET"]*2
g.pool.raw = raw([(1, 0, bytes(2*1024*1024))])
partial = page(**window)
assert partial["page_checked"] == 2 and partial["midi_digest"][2]["reason"] == "MIDI_PAGE_BUDGET"
g.pool.raw, g.fault = raw(events), "budget"
before = g.reads
exhausted = page()
assert g.reads == before+1 and exhausted["page_checked"] == 0
assert all(r["reason"] == "MIDI_PAGE_BUDGET" for r in exhausted["midi_digest"])
g.fault = None
for corrupt in (lambda d: d.pop("revision"), lambda d: d.pop("page_version"), lambda d: d.pop("scope"),
                lambda d: d["midi_digest"].reverse(), lambda d: d["midi_digest"].pop(),
                lambda d: d["midi_digest"].__setitem__(0, None),
                lambda d: d["midi_digest"][0].update(digest=""),
                lambda d: d["midi_digest"][0].update(reason="STALE_ITEM"),
                lambda d: d["midi_digest"].__setitem__(0, dict(item_ref=refs[0], reason=""))):
    host.corrupt = corrupt
    assert invoke(host, tool, base) == {"error": "INVALID_RESPONSE"}
for code in ("RESULT_TOO_LARGE", "HOST_BUSY", "PROJECT_CHANGED"):
    host.corrupt = lambda d: (d.clear(), d.update(error=code))
    assert invoke(host, tool, base) == {"error": code}
print("上限页、缺失与歧义、非 MIDI、坏源、字节及模拟时钟预算、残缺或矛盾回执通过。无写 API。")
