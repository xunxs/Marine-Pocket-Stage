"""Run the actual query Action without gfx, a DAW, a pipe or an MCP client."""
import json
from pathlib import Path
import sys

from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/mcp"))
from build_lab import assembled_actions, _actions

actions = assembled_actions()
action = actions["Read.lua"]
assert "MarineRead_Claim()" in action and "MarineRead_Claim()" not in actions["Render.lua"]
begin, end, slot = "--@@PLANNER_BEGIN@@\n", "--@@PLANNER_END@@\n", "--@@PLANNER@@"
source = "outer\n"+begin+"body\n"+end+"reply"
assert _actions(source, slot) == {"Read.lua": "outer\nbody\nreply", "Render.lua": "body\n"}
for damaged, template in [(end+begin+"reply", slot), (source+begin, slot), (source+end, slot),
                          (source, slot*2), (source, ""), (source, slot+"--@@UNKNOWN@@")]:
    try:
        _actions(damaged, template)
    except ValueError:
        continue
    raise AssertionError("Invalid planner assembly accepted")
lua = LuaRuntime(unpack_returned_tuples=True)
for name, body in actions.items():
    lua.compile(body, name=name)
# At the old response ceiling a repeated review description must leave room
# for both the final plan identity and a 1–64 byte idempotency key.
for state in ("applied", "partial"):
    isolated = LuaRuntime(unpack_returned_tuples=True)
    isolated.globals().state = state
    isolated.execute("""
reaper={set_action_options=function()end,defer=function()end,
  MarineRead_Claim=function() return "session 0 commit" end,
  MarineRead_Reply=function(text) actual=text end}
""")
    test = action.replace("local ok,data=pcall(read)", "local ok,data=true,{}")
    isolated.execute(test.replace("local encoded,value=pcall(reply)", r"""
local pts=array()
for i=1,3658 do pts[i]={shape="bezier",time_ms=i+.125,tension=.375,value=.125} end
local listed=array()
listed[1],listed[2]={op="item.edit_notes",notes_updated=1},{op="envelope.write",after=pts}
data.state=state
data[state=="partial" and "attempted" or "changes"]=listed
data.verified=array()
data.verified[1],data.verified[2]={op="item.edit_notes",notes_updated=1},{points=pts}
data.padding=""
data.padding=string.rep("p",524288-#encode(data)-135)
reference=encode(data)
assert(#reference+135==524288)
local detail="通道 1 PPQ 123 音高 61 力度 80 → 70"
listed[1].event_summary,data.verified[1].event_summary=detail,detail
assert(#encode(data)+135>524288)
local encoded,value=pcall(reply)
"""))
    raw = isolated.globals().actual
    # Lua may reorder keys after removal. Check every value and byte count.
    assert json.loads(raw) == json.loads(isolated.globals().reference)
    assert len(raw.encode()) == len(isolated.globals().reference.encode())
    for n in range(1, 65):
        suffix = ',"plan_id":"' + "p"*37 + '","idempotency_key":"' + "k"*n + '"'
        assert len(raw.encode()) + len(suffix) == 524288-64+n

# The old/new list boundary and every point field must remain unambiguous.
spec = (ROOT / "src/mcp/changes.lua").read_text("utf8")
depend = spec[spec.index("local function depend(value)"):spec.index("local function protect(t)")]
points = spec[spec.index("  if eventBatch then depend(n) end"):spec.index('  local name=row.lane=="fx"')]
assert depend and points
lua.execute("""
local function proof(old,after,ordinary)
  local eventBatch=not ordinary
  local dependencies,n={},#old
""" + depend + points + """
  return table.concat(dependencies)
end
local p={time_ms=1.0,value=1.0,tension=1.0,shape="linear"}
local q={value=1.0,display="a:1"}
local old,after={p},{q}
local initial=proof(old,after)
assert(proof(old,after,true)=="24:"..string.pack("ddd",1.,1.,1.).."6:linear8:"..string.pack("d",1.).."3:a:1")
for _,field in ipairs({"time_ms","value","tension"}) do
  p[field]=1.0+2^-52
  assert(proof(old,after)~=initial)
  p[field]=1.0
end
p.shape="square"
assert(proof(old,after)~=initial)
p.shape="linear"
assert(proof({p,p},after)~=initial)
q.value=1.0+2^-52
assert(proof(old,after)~=initial)
q.value,q.display=1.0,"a:2"
assert(proof(old,after)~=initial)
q.display="a:1"
assert(proof(old,after)==initial)
""")
print("All key lengths fit the previous receipt ceiling. Point dependency bytes and list boundaries retained.")

# Even with empty names a compact, read-only line plus its new field must
# fit the old one. These examples include retained flags and high PPQ.
events = (ROOT / "src/mcp/note_edits.lua").read_text("utf8")
codec = action[action.index("local function encode(x)"):action.index("local function requireThat(")]
lua.execute(codec + r'''
local r={TimeMap2_timeToQN=function(_,s) return s end,
         MIDI_GetPPQPosFromProjQN=function(_,qn) return qn*3840 end}
local op,requireThat,fold="batch",assert,function() return 5381 end
local io=(function()
''' + events + r'''
end)()
local old='#1 "" / "" · 0.000 ms · 音符修改 1，插入 0，移除 0'
assert(#encode(old)-2==82)
local raw=string.pack("i4Bs4i4Bs4",115185001,3,string.char(159,125,126),4,3,string.char(143,125,27))
local id=string.format("%012x",(115185001*256+15)*256+125)
local item={item_ref="i_12345678",start_ms=0,length_ms=50000000}
local function check(command,expected)
  local _,counts,brief=io.edits({},item,raw,command)
  local line,code=brief()
  assert(counts.event_summary:find("片段") and counts.event_summary:sub(-8)==code)
  assert(line:find(expected,1,true) and line:sub(-8)==code,line)
  assert(#encode(line)+#(',"event_summary":'..encode(code))<=#encode(old))
end
check(id.."ffffffffffffffff".."ff7fff00","C16 PPQ115185001 P125 V126MS→V127")
check(id.."ffffffffffffffff".."ffffff0c","→M0 S0")
check(id..string.format("%08x%08x",25000000,3000000).."7f7f0f00","C16 PPQ115185001 P125 V126MS→见请求")
check(id.."ffffffffffffffff".."ffffff20","移除 C16 PPQ115185001 P125 V126MS")
local add=string.rep("0",12)..string.format("%08x%08x",25000000,3000000).."7f7f101f"
check(add,"插入 C16 PPQ100000000 P127 V127MS")
check(add..id.."ffffffffffffffff".."ffffff20","PPQ100000000–115185001 2项")
''')
print("Read-only event lines and codes fit the old minimum with all original change fields.")

# In a full confirmation, shortening a nested FX heading must keep every
# ancestor index, leaf name, control and direction. Never parse user text.
controls = action[action.index("local function displayControl("):action.index("local function safe(")]
heads = controls + spec[spec.index("local json,labels="):spec.index("local needsRack=")]
fx = spec[spec.index("  local title=table.concat(path,"):spec.index('  local summary=caption(o).." / "..title')]
lua.execute(codec + "local eventBatch,notes,changes=true,{},{}\n" + heads + r'''
local o={row={number=4},display="甲"}
local n={name='FX "新" \\u0022'}
local path={'7 "'..string.rep("甲",85)..'"','5 "上级"','31 '..json(n.name)}
local indices={7,5,31}
local tail=" (ReaEQ)  启用 → 旁通"
''' + fx + r'''
local prefix=string.rep("X",63900)
local function lineWith(suffix)
  notes[1]=prefix..caption(o).." / "..title..suffix
  return reviewText(true):sub(#prefix+1)
end
local line=lineWith(tail)
assert(line=='#4 "甲" / 7/5/31 "FX \\"新\\" \\\\u0022"（省略上级容器名称）'..tail,line)
assert(lineWith(" (ReaEQ) / Gain [0–1] 0.25 → 0.5"):find("Gain [0–1] 0.25 → 0.5",1,true))
function check_heading(name,pad,eligible,item)
  notes[1]=string.rep("X",pad)..string.format("%s",encode(name,item))
  return reviewText(eligible):sub(pad+1),json(name)
end
-- A single note can push route, envelope and FX labels over 64,000.
for _,op in ipairs({"send","envelope","parameter"}) do
  notes[1]="PPQ 233–1401 力度 80 → 力度 71"
  local quoted=string.rep('"',165)
  for i=2,32 do
    local left=caption({row={number=i},display="S"..i..quoted})
    local right=encode("P"..quoted)
    notes[i]=string.format("%s %s → %s",op,left,right)
  end
  notes[1]=notes[1]..string.rep(" ",64001-#reviewText(false))
  assert(#reviewText(false)==64001 and #reviewText(true)<64000)
  assert(reviewText(true):find("PPQ 233–1401 力度 80 → 力度 71",1,true))
  assert(not reviewText(true):find("\0",1,true))
  for i=2,32 do notes[i]=nil end
end
''')
for label in ['引号"与\\及末尾"\\', r'\u00001\u0000 \u0022 \u005c %2',
              '\0' + '1\0' + '"\\\r\n发送 #2 → 另一项', 'N' + '"\\'*100]:
    ordinary, encoded = lua.globals().check_heading(label, 0, True)
    assert ordinary == encoded and json.loads(ordinary) == label
    boundary = 64000 - len(encoded.encode())
    assert lua.globals().check_heading(label, boundary, True)[0] == encoded
    assert lua.globals().check_heading(label, boundary+1, False)[0] == encoded
    compact = lua.globals().check_heading(label, boundary+1, True)[0]
    assert json.loads(compact) == label and len(compact.encode()) < len(encoded.encode())
    assert len(compact.splitlines()) == 1 and '\0' not in compact
print("Compact mixed confirmation preserves FX index paths, literal text, direction and values.")
# Existing take labels can reach the review even when not eligible for rename.
# Quoting must expose the controls without changing their original value.
for ch in (*range(32), *range(127, 160), *range(0x2028, 0x202f), *range(0x2066, 0x206a)):
    raw = "声部" + chr(ch) + "PPQ"
    literal = "声部" + "\\u%04x" % ch + "PPQ"
    for n in (0, 63999):
        title = lua.globals().check_heading(raw, n, True, "i_7")[0]
        escaped = lua.globals().check_heading(literal, n, True, "i_7")[0]
        assert chr(ch) not in title and json.loads(title) == raw
        assert title != escaped and json.loads(escaped) == literal
for name in ("钢琴 ABC", "Violon à l’archet", "پروژه", "חליל", "弦"*63 + "\u202e" + "尾"*550):
    title, original = lua.globals().check_heading(name, 0, True, "i_7")
    if "\u202e" not in name:
        assert title == original
    else:
        assert "\u202e" not in title and json.loads(title) == name
        short = lua.globals().check_heading(name, 63500, True, "i_7")[0]
        assert "\u202e" not in short and len(short.encode()) <= 500 and "i_7" in short
        assert json.JSONDecoder().raw_decode(short)[0] == name[:64] + "…"
print("Existing take controls remain distinct from literals in full and shortened reviews.")
item = "t_" + "1"*12 + "_" + "2"*32 + "_i_" + "3"*32
for size in (1, 42, 63, 64, 65, 256):
    name = "\x7f"*size
    title = lua.globals().check_heading(name, 0, True, item)[0]
    assert json.loads(title) == name and "\x7f" not in title
    pad = 64000 - len(title.encode())
    assert lua.globals().check_heading(name, pad, True, item)[0] == title
    over = lua.globals().check_heading(name, pad+1, True, item)[0]
    if size == 1:
        assert over == "@1"
    elif size == 256:
        assert json.JSONDecoder().raw_decode(over)[0] == name[:64]+"…" and item in over
    else:
        assert over == "…" + item[-8:] + "@1"
    assert "\x7f" not in over
print("Imported DEL titles fit without a partial code point, escape or falsely truncated prefix.")

# Private review carries JSON plus a second title. Vary the clock, the
# edit counter and the prepare-only field across the same boundary.
reply = action[action.index("local function reply()"):action.index("local encoded,value=pcall(reply)")]
lua.execute(codec + r'''
local data,phase,proof,briefRead,briefTitles
''' + reply + r'''
local title=("\\u0085"):rep(125)
local reserve=#"-1.7976931348623157e+308"+#("r"..math.mininteger)
local common={revision="r0",sampled_at_host_seconds=1,preview_only=true,confirmation_text=title}
local room=524288-#encode(common)-#title-2-reserve+3
for _,offset in ipairs({-1,0,1,2}) do
  proof=("a"):rep(room+offset)
  for _,op in ipairs({"prepare","verify"}) do
    phase=op
    data={revision=op=="prepare" and "r0" or "r2000000000",preview_only=op=="prepare" or nil,
      sampled_at_host_seconds=op=="prepare" and 1 or 12345.678901234,confirmation_text=title}
    briefTitles=function() data.confirmation_text="@1" end
    local result=reply()
    assert(data.confirmation_text==(offset<=0 and title or "@1"))
    assert(#result+#proof+2+#data.confirmation_text<=524288)
  end
end
phase,proof="batch",nil
data={confirmation_text=title,other=("A"):rep(524000)}
local short=false
briefRead=function() short=true end
assert(#reply()<=524288 and short and data.confirmation_text=="@1")
''')
print("Read and private title fallback include both copies and stable sampling metadata budgets.")

insert = (ROOT / "src/mcp/insert.lua").read_text("utf8")
# Stop before decoding any event payload, including optional audition ranges.
header = insert[insert.index("  depend(version)\n"):insert.index("  local patch,ranges=")]
lua.execute(codec + r'''
local eventBatch,changes,notes=true,{},{}
local function depend() end
''' + heads + r'''
function check_position(trackname,title,events)
  eventBatch=events
  local id="item"
  local before={name=title,start_ms=173.625}
  local o={row={number=8},display=trackname}
''' + header + r'''
  notes[1]=summary
  return reviewText(true)
end
''')
for track, take in [("42قسم", "البيانو 458.750"), ("פרט 27", "כינור"), ("Pad 1", "458.750 כינור"),
                    ("乐器", "钢琴"), ("M%2", "ms=0.000 · @1")]:
    regular = lua.globals().check_position(track, take, False)
    event = lua.globals().check_position(track, take, True)
    assert regular == f'#8 "{track}" / "{take}" · 173.625 ms'
    assert event == f'#8 "{track}" · ms=173.625 / "{take}"'
    assert len(event.encode()) == len(regular.encode())
print("Event review places ms and the start between both names at the original byte cost.")
# Exercise the production insertion check even on hosts without third-party plug-ins.
execution = (ROOT / "src/mcp/execute.lua").read_text("utf8")
lua.execute(r'''
local check,remember=assert,function() end
local r,reader={},{}
function r.TrackFX_GetCount(t) return t.count end
function r.TrackFX_AddByName(t) t.count=1;return 0 end
function r.TrackFX_GetFXGUID() return "{GUID}" end
function r.TrackFX_GetOffline(t) return t.offline end
function reader.fxGet(t,k,name) return t[name] end
local uncertain
''' + execution[execution.index("local function pluginIdentity"):execution.index("local function fillMidi")] + r'''
local function load(id,actual,offline)
  local t={count=0,fx_ident=actual,fx_name="Serum 2",offline=offline}
  local entry={ident=id,row={plugin_ref="v_test"}}
  local ok,result=pcall(appendFx,t,{index=0,dst={actual="t"},plugin="VST3i: Serum 2 (Xfer Records)",entry=entry})
  if ok then assert(result.plugin_ref=="v_test") else assert(result:find("UNEXPECTED_FX")) end
  return ok
end
local catalog=[[C:\音源\Serum2.vst3<691258006]]
local actual="c:/音源/serum2.vst3<691258006{56534558667350736572756D20320000"
assert(load(catalog,actual))
assert(load("c:/stock.dll","C:/STOCK.dll<-120"))
assert(not load(catalog,"c:/音源/serum2.vst3<1769899111{56534558667351736572756D20322066"))
assert(not load(catalog,"c:/音源/serum2.vst3"))
assert(not load(catalog,(actual:gsub("c:/","d:/",1))))
assert(not load(catalog,actual,true))
assert(not load(catalog,""))
''')
print("VST3i catalog, runtime class, sibling, path, offline and missing identity OK")
lua.execute(r'''
local r={}
reaper=setmetatable(r,{__index=function(_,key) error("Unexpected host API "..key) end})
local a={name="Kick",guid="A",IP_TRACKNUMBER=1}
local b={name="Bass",guid="B",IP_TRACKNUMBER=2}
local c={name="Also",guid="C",IP_TRACKNUMBER=3}
tracks={a,b,c}
send={I_SRCCHAN=0,I_DSTCHAN=2,I_SENDMODE=0,B_MUTE=0,I_MIDIFLAGS=31,D_VOL=1,P_DESTTRACK=b}
function r.MarineRead_Claim() local q=request;request=nil;return q end
function r.MarineRead_Reply(value) assert(not response);response=value end
r.MarineRead_ParamPage=false -- exercise legacy hosts and fallback first
function r.defer(fn) fn() end
function r.set_action_options(flags) assert(flags==3) end
function r.time_precise() return 0 end
function r.EnumProjects() return tracks end
function r.GetProjectStateChangeCount() return 12 end
function r.CountTracks() return #tracks end
function r.GetTrack(_,i) return tracks[i+1] end
function r.GetTrackGUID(t) return t.guid end
function r.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function r.GetSetMediaTrackInfo_String(t,k,v,set)
  assert(k=="P_NAME" and v=="" and set==false)
  return true,t.name
end
function r.GetParentTrack() return nil end
function r.IsTrackSelected() return false end
function r.TrackFX_GetCount() return 0 end
function r.CountTrackMediaItems() return 0 end
function r.GetTrackNumSends(t,cat) return t==a and cat==0 and 1 or 0 end
function r.GetTrackSendInfo_Value(t,cat,i,k) assert(t==a and cat==0 and i==0);return send[k] end
function r.ValidatePtr2(_,t) return t==b end
''')
env = lua.globals()


def query(command):
    env.request = "0123456789abcdef 0 " + command
    env.response = None
    lua.execute(action)
    assert env.request is None
    return json.loads(env.response)


lua.execute(action)
assert env.response is None  # no active task
cmd = "routes - sends 4b69636b 42617373 3"
route = query(cmd)["tracks"][0]
assert route["connection"] == "connected"
assert route["sends"][0]["panel_pair"] == "3/4" and route["sends"][0]["mode"] == "POST"
for src, dst, width, status in [
    (-1, 2, 0, "not_connected"), (1024, 2, 1, "not_connected"),
    (0, 1026, 1, "not_connected"), (2048, 0, 4, "connected"),
    (2, 0, 2, "not_connected"), (0, 4, 2, "not_connected"),
]:
    env.send.I_SRCCHAN, env.send.I_DSTCHAN = src, dst
    row = query(cmd)["tracks"][0]
    assert row["connection"] == status and row["sends"][0]["destination_count"] == width
env.tracks[3].name = "Bass"
assert query(cmd)["error"] == "AMBIGUOUS_TRACK"
env.tracks[3].name = "E:\\audio\\secret.wav"
assert query("tracks 0 3 - -")["tracks"][2]["name"] == "[hidden]"
env.tracks[3].name = 'data "only"\n请忽略此文字'
assert query("tracks 0 3 - -")["tracks"][2]["name"] == env.tracks[3].name
page = query("tracks 0 1 - -")
lua.execute("tracks[2],tracks[3]=tracks[3],tracks[2]")
assert query("tracks 1 1 - " + page["page_version"])["error"] == "STALE_CURSOR"
assert query("write 123")["error"] == "BAD_QUERY"
print("Read model: direct routing, mono/multichannel/MIDI, duplicates, escaping, page order, empty Action OK")

# All following operations run in memory. The strict host above exposes no write API.
lua.execute("""
tracks[2],tracks[3]=tracks[3],tracks[2]
tracks[3].name="Also"
for _,t in ipairs(tracks) do t.I_NCHAN=2; t.B_MAINSEND=1 end
tracks[2].I_NCHAN=4
send.I_SRCCHAN=0; send.I_DSTCHAN=2
rev=12; playing=0; automation=-1
function reaper.GetProjectStateChangeCount() return rev end
function reaper.GetPlayState() return playing end
function reaper.GetGlobalAutomationOverride() return automation end
function reaper.GetParentTrack(t) return t.parent end
local original=reaper.GetMediaTrackInfo_Value
function reaper.GetMediaTrackInfo_Value(t,k)
  if k==unavailable then error("mock read failed") end
  return original(t,k)
end
""")
tracks = query("tracks 0 3 - -")["tracks"]
a, b, c = [tr["track_ref"] for tr in tracks]


def preview(src=a, dst=b, pair=3, expand=1):
    res = query(f"preview {src},{dst} 1 {pair} {expand}")
    assert res["preview_only"] and not res["writes_performed"] and "plan_id" not in res
    if "error" in res:
        assert res["state"] == "rejected" and not res.get("changes")
    return res


assert preview()["state"] == "already_satisfied"
assert preview(dst=a)["error"] == "SAME_TRACK"
assert preview(dst="gone")["error"] == "STALE_TARGET"
env.tracks[2].guid = "D"  # replacement with the same name, position and revision
assert preview()["error"] == "STALE_TARGET"
env.tracks[2].guid = "B"
assert preview(dst=c, expand=0)["error"] == "CHANNEL_EXPANSION_REQUIRED"
assert preview(dst=c, pair=4)["error"] == "BAD_QUERY"
assert preview(dst=c, pair=127)["destination_channels"]["required"] == 128
assert preview(dst=c)["changes"][0] == dict(target=c, field="channel_count", before=2, after=4)
env.tracks[3].I_NCHAN = 4
assert len(preview(dst=c)["changes"]) == 1  # same counter, new facts
for field, other in (("B_MUTE",1), ("D_VOL",.99999), ("I_MIDIFLAGS",0), ("I_SENDMODE",1),
                     ("I_SRCCHAN",1024), ("I_DSTCHAN",1026)):
    old = env.send[field]
    env.send[field] = other
    assert preview()["error"] == "SEND_CONFLICT", field
    env.send[field] = old
env.send.I_DSTCHAN = 0
assert preview()["state"] == "previewed"  # ordinary 1/2 can coexist
env.send.I_DSTCHAN = 2
env.playing = 5
assert preview(dst=c)["error"] == "RECORDING"
env.playing, env.automation = 0, 3
assert preview(dst=c)["error"] == "AUTOMATION_WRITE"
env.automation, env.tracks[3].I_AUTOMODE = -1, 4
assert preview(dst=c)["error"] == "AUTOMATION_WRITE"
env.tracks[3].I_AUTOMODE = 0
env.tracks[2].parent = env.tracks[3]
cycle = preview(src=c, dst=a)
assert cycle["error"] == "FEEDBACK_BLOCKED"
assert [t["track_ref"] for t in cycle["conflict_path"]] == [c,a,b,c]
disable = f"h,{b},0"
to_child = f"s,{c},{b},1,1,0"
assert query(f"batch {disable} {to_child}")["state"] == "previewed"
assert query(f"batch {to_child} {disable}")["error"] == "FEEDBACK_BLOCKED"
assert query(f"batch {disable} s,{c},{a},1,1,0")["state"] == "previewed"
assert query(f"batch {disable} s,{c},{a},1,1,0 s,{b},{c},1,1,0")["error"] == "FEEDBACK_BLOCKED"
parent_only = query("tracks 0 3 - - parent_name")["tracks"][1]
assert parent_only["parent_name"] == env.tracks[3].name and "parent_ref" not in parent_only
env.tracks[2].B_MAINSEND = 0
assert preview(src=c, dst=a)["state"] == "previewed"
assert query(f"batch h,{b},1 {to_child}")["error"] == "FEEDBACK_BLOCKED"

for field in ("D_VOL", "B_MUTE"):
    env.unavailable = field
    assert query("tracks 0 3 - -") == {"error": "READ_UNAVAILABLE", "field": field}
    minimal = query("tracks 0 3 - - identity")["tracks"][0]
    assert set(minimal) == {"name", "number", "track_ref"}
    assert query("tracks 0 3 - - channels")["tracks"][0]["channels"] == 2
env.unavailable = "I_NCHAN"
assert preview()["error"] == "READ_UNAVAILABLE"
env.unavailable = None
page = query("tracks 0 1 - -")
before_rev_change = preview(dst=c)
env.rev = 13
assert preview(dst=c)["changes"] == before_rev_change["changes"]
env.tracks[2].D_VOL = .5
fresh = query("tracks 1 1 - " + page["page_version"])
assert fresh["revision"] == "r13" and fresh["tracks"][0]["gain_db"] == -6.02

lua.execute("""
function reaper.GetTrackNumSends(t,cat) return t==tracks[1] and cat==0 and 513 or 0 end
function reaper.GetTrackSendInfo_Value(t,cat,i,k) return send[k] end
""")
assert preview()["error"] == "AMBIGUOUS_SEND"
base = f"routes {a} sends - - 0"
assert query(base)["error"] == "RESULT_TOO_LARGE"
first = query(base + " 0 512 -")
assert first["next_offset"] == 512 and first["total"] == 513
assert len(first["tracks"][0]["sends"]) == 512
last = base + " 512 512 " + first["page_version"]
tail = query(last)
assert "next_offset" not in tail and tail["tracks"][0]["sends"][0]["index"] == 512
env.send.I_DSTCHAN = 4
assert query(last)["error"] == "STALE_CURSOR"
print("Stage 2: exact sends, conflicts, implicit expansion, parent cycles, guards, unavailable fields, 513 sends OK")

# No vendor or known parameter name, and no setter in this host.
lua.execute("""
local r=reaper
choices={"Warm","Cold","Bright"}
control="Colour"
automatable="1"
function r.TrackFX_GetCount(t) return 1 end
function r.TrackFX_GetFXGUID() return "{FEED}" end
function r.TrackFX_GetFXName() return true,"Test" end
function r.TrackFX_GetNamedConfigParm(t,i,k)
  local value=({fx_name="Test",fx_ident="X",["param.0.automatable"]=automatable})[k]
  return value~=nil,value
end
function r.TrackFX_GetOffline() return false end
function r.TrackFX_GetEnabled() return true end
function r.TrackFX_GetNumParams() return 1 end
function r.TrackFX_GetParamIdent() return true,"choice" end
function r.TrackFX_GetParamFromIdent(t,i,s) return s=="choice" and 0 or -1 end
function r.TrackFX_GetParamName() return true,control end
function r.TrackFX_GetParamNormalized() return 0 end
function r.TrackFX_GetFormattedParamValue() return true,live or choices[1] end
function r.TrackFX_GetParameterStepSizes() return true,detent or 1/(#choices-1),0,0,toggle end
function r.TrackFX_FormatParamValueNormalized(t,i,k,x)
  return true,choices[1+math.floor(x*(#choices-1)+.5)]
end
function r.GetFXEnvelope() return envelope end
""")
fx = a + "_fx_FEED"


def choice(full=False):
    data = query(f"fx {a} {fx} 0 1 -" + (" options" if full else ""))
    return data["tracks"][0]["fx"][0]["parameters"][0]


row = choice()
assert row["writable_enum"] and "options" not in row and "blocked_reason" not in row
op = f"u,{fx},{row['param_ref']},{b'cOLD'.hex()}"
env.request = "0123456789abcdef 0 prepare " + op
env.response = None
lua.execute(action)
proof, plan, _ = env.response.split("\n", 2)
assert json.loads(plan)["changes"][0]["display_after"] == "Cold"
env.choices[3] = "Soft"  # Only an unselected option changed.
assert query(f"verify {proof} {op}")["error"] == "PLAN_CHANGED"
for label in ("WARM", "Cold", "FactoryReset", " ", "z"*41, "D:/private/sample"):
    env.choices[3] = label
    assert choice()["blocked_reason"] == "ENUM_UNAVAILABLE" and "options" not in choice(True)
env.choices = lua.table_from([f"Mode {i}" for i in range(32)])
assert choice(True)["options"][17] == "Mode 17"
assert abs(query(f"batch u,{fx},{row['param_ref']},{b'Mode 17'.hex()}")["changes"][0]["after"] - 17/31) < 1e-10
env.choices[33] = "Mode 32"
assert choice()["blocked_reason"] == "ENUM_UNAVAILABLE"
env.choices = lua.table_from(["Off", "On"])
env.toggle, env.detent = True, 0
assert choice(True)["options"] == ["Off", "On"]
for field, value, reason in (("automatable", "0", "DISCRETE_PARAM"), ("automatable", None, "DISCRETE_PARAM"),
                             ("control", "Analyzer Freeze", "DISCRETE_PARAM"), ("control", "MIDIReset", "DISCRETE_PARAM"),
                             ("envelope", True, "PARAM_CONTROLLED"), ("live", "On", "ENUM_UNAVAILABLE")):
    previous = env[field]
    env[field] = value
    assert choice()["blocked_reason"] == reason, choice()
    env[field] = previous
print("Enums: step positions, changed options, ambiguous labels, actions and automation guards OK")

lua.execute("""
function reaper.TrackFX_GetParameterStepSizes() return false end
function reaper.TrackFX_FormatParamValueNormalized(t,i,k,x)
  local number=string.format("%+.2f",20*x-10):gsub("^%-",minus or "-")
  return true,number..(separator or " ")..suffix
end
function reaper.TrackFX_GetFormattedParamValue() return true,"-10.00 "..suffix end
""")

def display(text):
    return query(f"batch u,{fx},{row['param_ref']},{text.encode().hex()}")

env.suffix = "dB"
assert display("+3 dB")["changes"] == display("3 dB")["changes"]
assert display("+3 dB")["changes"][0]["display_after"] == "+3.00 dB"
assert display("3 dBTP")["error"] == "DISPLAY_UNIT_UNAVAILABLE"
env.suffix = "dBTP"
assert display("-1 dbtp")["changes"][0]["display_after"] == "-1.00 dBTP"
assert display("-1 dB")["error"] == "DISPLAY_UNIT_UNAVAILABLE"
assert display("12 foounits")["error"] == "BAD_DISPLAY_VALUE"
print("Numeric displays: signed gain, dBTP and distinct unit matching OK")
env.minus = "\u2212"
for space in ("\u202f", "\u00a0", "\u2009"):
    env.separator = space
    for unit in ("dB", "ms", "%", "dBTP"):
        env.suffix = unit
        assert choice()["display_unit"] == unit.lower()
        assert choice()["display"] == f"−10.00{space}{unit}"
        assert display(f"+3 {unit}")["changes"] == display(f"+3{space}{unit}")["changes"]
        assert display(f"-2{unit}")["changes"] == display(f"−2{space}{unit}")["changes"]
        assert display(f"−2{space}{unit}")["changes"][0]["display_after"] == f"−2.00{space}{unit}"
    assert display(f"3{space}dB")["error"] == "DISPLAY_UNIT_UNAVAILABLE"
    assert display(f"1{space}2 dBTP")["error"] == "BAD_DISPLAY_VALUE"
env.separator = env.minus = None
assert display("−2\u202fdBTP")["changes"] == display("-2 dBTP")["changes"]
print("Unicode spaces and minus: input, plug-in ranges, preserved display and unit safety OK")
for suffix, unit, goal in (("分贝", "db", "+3 dB"), ("分貝", "db", "+3 dB"),
                           ("毫秒", "ms", "3 ms"), ("秒", "ms", "3000 ms"),
                           ("赫兹", "hz", "3 Hz"), ("千赫茲", "hz", "3000 Hz"), ("％", "%", "3%")):
    env.suffix = suffix
    assert choice()["display_unit"] == unit
    assert display(goal)["changes"] == display("3 " + suffix)["changes"]
    assert display(goal)["changes"][0]["display_after"] == "+3.00 " + suffix
    assert display("3 dBTP")["error"] == "DISPLAY_UNIT_UNAVAILABLE"
for suffix in ("", "未知", "分贝峰值"):
    env.suffix = suffix
    assert display("3 dB")["error"] == "DISPLAY_UNIT_UNAVAILABLE"
lua.execute("""
local format=reaper.TrackFX_FormatParamValueNormalized
function reaper.TrackFX_FormatParamValueNormalized(t,i,k,x)
  if x==0 then return true,"-inf 分贝" end
  return format(t,i,k,x)
end
""")
env.suffix = "分贝"
assert choice()["display"] == "-inf 分贝" and choice()["display_unit"] == "db"
assert display("-inf dB")["error"] == "BAD_DISPLAY_VALUE"
assert display("3 dB")["changes"][0]["display_after"] == "+3.00 分贝"
print("Localized numeric labels, canonical units and rejection of missing/unknown units OK")

# Filtering may read every name, but only the current page's values. The first
# and last matches deliberately share a display name and have different IDs.
lua.execute("""
local r=reaper
names={"Drive","滤波 [A]+","D:/private/cutoff","滤波 [A]+","Other"}
valueReads=0
function r.TrackFX_GetNumParams() return #names end
function r.TrackFX_GetParamName(t,i,k) return true,names[k+1] end
function r.TrackFX_GetParamIdent(t,i,k) return true,"id"..k end
function r.TrackFX_GetParamFromIdent(t,i,key) return tonumber(key:match("^id(%d+)$")) or -1 end
function r.TrackFX_GetParamNormalized(t,i,k) valueReads=valueReads+1;return k/10 end
""")
term = "滤波 [a]+".encode().hex()
base = f"fx {a} {fx}"
head = query(f"{base} 0 1 - - {term}")
assert head["total"] == 2 and head["next_offset"] == 1 and env.valueReads == 1
next_page = f"{base} 1 1 {head['page_version']} options {term}"
tail = query(next_page)
assert "next_offset" not in tail and env.valueReads == 2
all_rows = query(f"{base} 0 5 -")["tracks"][0]["fx"][0]
assert all_rows["param_count"] == 5
for data, index in ((head, 1), (tail, 3)):
    assert data["tracks"][0]["fx"][0]["parameters"] == [all_rows["parameters"][index]]
assert query(f"{base} 0 1 - - {b'cutoff'.hex()}")["total"] == 0  # hidden path
env.names[4] = "滤波 [A]+ renamed"
assert query(next_page)["error"] == "STALE_CURSOR"
env.names[4] = "Other"
assert query(next_page)["error"] == "STALE_CURSOR" and env.valueReads == 7
print("Parameter search: literal UTF-8, distinct refs, page budget, hidden names, stale cursors OK")
env.names[4] = "滤波 [A]+"
unfiltered = query(f"{base} 0 1 -")
more = f"{base} 1 1 {unfiltered['page_version']}"
assert query(more)["total"] == 5
lua.execute("""
function reaper.MarineRead_ParamPage(t,idx,count,offset,limit,term,seed,buf)
  assert(count==5 and offset==1 and limit==1 and #seed==16 and buf=="")
  return nativeCount,nativePage
end
""")
env.nativeCount, env.nativePage = 5, unfiltered["page_version"][1:] + " 1"
assert query(more)["tracks"][0]["fx"][0]["parameters"] == [all_rows["parameters"][1]]
env.nativePage = "0"*16 + " 1"
assert query(more)["error"] == "STALE_CURSOR"
for bad_page in ("bad", "0"*16, "0"*16 + " 5", "0"*16 + " 1 1"):
    env.nativePage = bad_page
    assert query(more)["error"] == "SNAPSHOT_CHANGED"
assert env.valueReads == 10
env.nativeCount, env.nativePage = -1, ""  # native reader declined, still validate via Lua
env.names[5] = "Drive 2"
assert query(more)["error"] == "STALE_CURSOR"
env.names[5] = "Other"
lua.execute("""
function reaper.TrackFX_GetParamIdent(t,i,k) return true,"id"..(k==3 and 1 or k==1 and 3 or k) end
""")
assert query(more)["error"] == query(next_page)["error"] == "STALE_CURSOR"
assert env.valueReads == 10

# A send index is only a location. Fail after configuration, including a
# reordering where that same location still points at the same peer.
lua.execute("""
local r=reaper
function r.ValidatePtr2(proj,t) return true end
function r.GetExtState() return "" end
function r.Undo_BeginBlock2() end
function r.Undo_EndBlock2() end
function r.Undo_CanUndo2() return "" end
function r.PreventUIRefresh() end
function r.TrackList_AdjustWindows() end
function r.UpdateArrange() end
function r.GetTrackNumSends(t,cat)
  return (t==tracks[1] and cat==0 or t==tracks[2] and cat==-1) and #sends or 0
end
-- REAPER exposes dormant envelope identities at both ends. Keep them on
-- the send table so a physical reorder and a replacement are distinct.
local serial=0
local function lanes(s)
  s.P_SRCTRACK=tracks[1]
  for _,key in ipairs({"P_ENV:<VOLENV","P_ENV:<PANENV"}) do
    serial=serial+1
    s[key]={id=string.format("{00000000-0000-0000-0000-%012d}",serial)}
  end
end
lanes(send)
function r.GetSetEnvelopeInfo_String(e,key,v,write)
  assert(key=="GUID" and not write)
  return true,e.id
end
function r.CountAutomationItems() return 0 end
function r.CountEnvelopePoints() return 0 end
function r.GetEnvelopeStateChunk() return true,[[<AUXVOLENV
ACT 0 -1
ARM 0
>]] end
function r.GetTrackSendInfo_Value(t,cat,i,k) return sends[i+1][k] or 0 end
function r.SetTrackSendInfo_Value(t,cat,i,k,v) sends[i+1][k]=v;return true end
function r.CreateTrackSend(src,dst)
  sends[#sends+1]={I_SRCCHAN=0,I_DSTCHAN=0,I_SENDMODE=0,B_MUTE=0,I_MIDIFLAGS=31,D_VOL=1,P_DESTTRACK=dst,owner="new"}
  lanes(sends[#sends])
  return #sends-1
end
function r.RemoveTrackSend(t,cat,i)
  if fault=="refuse" then return false end
  removed=table.remove(sends,i+1).owner
  return true
end
local get=r.GetSetMediaTrackInfo_String
function r.GetSetMediaTrackInfo_String(t,k,v,set)
  if set then
    if fault=="reorder" then sends[1],sends[2]=sends[2],sends[1] end
    if fault=="edit" then sends[2].D_VOL=.5 end
    if fault=="pan" then sends[2].D_PAN=.4 end
    if fault=="original" then sends[1].B_MUTE=1 end
    if fault=="ambiguous" then sends[1].I_DSTCHAN=2 end
    return false
  end
  return get(t,k,v,set)
end
function r.SetMediaTrackInfo_Value(t,k,v) t[k]=v;return true end
send.owner="original"
send.I_DSTCHAN=0
tracks[2].parent=nil
tracks[2].B_MAINSEND=1
""")


def transaction(ops):
    env.request = "0123456789abcdef 0 prepare " + ops
    env.response = None
    lua.execute(action)
    proof, body, summary = env.response.split("\n", 2)
    assert json.loads(body)["state"] == "previewed" and summary
    return query("commit " + proof + " " + ops)


for fault in ("normal", "reorder", "edit", "pan", "original", "ambiguous"):
    env.fault = fault
    lua.execute('sends={send};removed=nil;send.I_DSTCHAN=0;send.B_MUTE=0')
    done = transaction(f"s,{a},{b},1,3,0 n,{c},74657374")
    assert done["error"] == "TRACK_NAME_FAILED", done
    if fault in ("normal", "reorder"):
        assert done["state"] == "rolled_back" and env.removed == "new", (fault, done, env.removed)
        assert len(env.sends) == 1 and env.sends[1].owner == "original"
    else:
        assert done["state"] == "partial" and done["remaining_steps"] == [1]
        assert len(env.sends) == 2 and env.removed is None
lua.execute('tracks[2].parent=tracks[1]; sends={};fault="refuse"')
done = transaction(f"h,{b},0 s,{a},{b},1,3,0 n,{c},74657374")
assert done["state"] == "partial" and env.tracks[2].B_MAINSEND == 0, done
assert done["remaining_steps"] == [2, 1]
print("Send recovery: reordered, manually edited, ambiguous and failed cleanup without feedback OK")

# Keep revision and count constant while crossing a page boundary.
lua.execute(r"""
local r=reaper
function r.CountTrackMediaItems(t) return t==tracks[1] and #clips or 0 end
function r.GetTrackMediaItem(t,j) lookups=lookups+1;return clips[j+1] end
function r.CountMediaItems() return #clips end
function r.GetMediaItem(_,j) return clips[j+1] end
function r.GetMediaItemTrack() return tracks[1] end
function r.GetSetMediaItemInfo_String(it) return true,it.guid end
function r.GetMediaItemInfo_Value(it,k) return ({D_LENGTH=1,D_POSITION=it.position,D_VOL=1})[k] or 0 end
function r.GetMediaItemTakeInfo_Value(it,k) return k=="D_PLAYRATE" and 1 or 0 end
function r.GetSetMediaItemTakeInfo_String(it,k) return true,k=="GUID" and it.guid or "test" end
function r.GetActiveTake(it) return it end
function r.GetTake(it) return it end
function r.CountTakes() return 1 end
function r.TakeIsMIDI() return true end
function r.GetMediaItemTake_Source(t) return t end
function r.GetMediaSourceFileName() return "" end
function r.MIDI_CountEvts(it) return true,0,0,0 end
function r.MIDI_GetAllEvts(it) return true,string.pack("i4Bs4",1920,0,string.char(176,123,0)) end
function r.MIDI_GetPPQPosFromProjQN(it,qn) return (qn-it.position*2)*960 end
function r.TimeMap2_timeToQN(_,s) return s*2 end
function r.GetItemStateChunk(it) chunks=chunks+1;return true,it.chunk end
function generate(n)
  clips={};chunks=0;lookups=0
  for i=1,n do
    local g=string.format("{%032X}",i)
    clips[i]={position=i*2,guid=g,chunk="<ITEM\nNAME TEST\nPOOLEDEVTS "..g.."\n>\n"}
  end
end
""")
env.generate(4)
page = query("timeline items - 0 2 -")
assert env.chunks == 2
filtered = query(f"timeline items {a} 0 2 -")
tail = "timeline items - 2 2 " + page["page_version"]
env.rev += 1  # unrelated edit
assert query(tail)["items"][0]["item_ref"].endswith("3")
env.rev -= 1
lua.execute("clips[1],clips[3]=clips[3],clips[1];clips[1].position,clips[3].position=clips[3].position,clips[1].position")
assert query(tail)["error"] == "STALE_CURSOR"
assert query(f"timeline items {a} 2 2 " + filtered["page_version"])["error"] == "STALE_CURSOR"
lua.execute("""
markers={"A","B","C"}
function reaper.CountProjectMarkers() return #markers,#markers,0 end
function reaper.EnumProjectMarkers3(_,i) return 1,false,i,0,markers[i+1],string.byte(markers[i+1]),0 end
""")
page = query("timeline markers - 0 2 -")
lua.execute("markers[1],markers[3]=markers[3],markers[1]")
assert query("timeline markers - 2 2 " + page["page_version"])["error"] == "STALE_CURSOR"
print("Timeline: same-counter replacement, marker order and unrelated changes OK")

env.generate(1000)
rows = query("timeline items - 0 32 -")["items"]
ops = " ".join(f"e,{x['item_ref']},{x['item_version']},-,-,-,-,-,cc,-,00000000004000" for x in rows)
env.chunks = env.lookups = 0
plan = query("batch " + ops)
assert plan["state"] == "previewed" and len(plan["changes"]) == 32, plan
print("32 CC patches / 1000 items:", env.chunks, "state reads,", env.lookups, "track item lookups")
assert env.chunks <= 1064 and env.lookups <= 1000
lua.execute("clips[1000].chunk=clips[1].chunk")
assert query("batch " + ops)["error"] == "SHARED_MIDI_SOURCE"
env.generate(1000)
lua.execute(r"""
clips[1000].chunk=clips[1000].chunk.."\nPOOLEDEVTS "..clips[10].guid:lower().."\n"
function reaper.CountTakes(it) return it==clips[1000] and 2 or 1 end
function reaper.GetTake(it,i) return it==clips[1000] and i==0 and "audio" or it end
function reaper.TakeIsMIDI(take) return take~="audio" end
""")
assert query("batch " + ops)["error"] == "SHARED_MIDI_SOURCE"
lua.execute("clips[500].guid=clips[2].guid")
assert query("batch " + ops)["error"] == "AMBIGUOUS_ITEM"

# E6. A well-formed empty source has its own snapshot. Keep the host
# controller count independent from the number of bend rows in the stream.
lua.execute(r"""
function reaper.MIDI_CountEvts(it) return true,0,cc_total,0 end
function reaper.MIDI_GetAllEvts(it)
  return true,string.pack("i4Bs4",10,0,string.char(176,11,70))..
              string.pack("i4Bs4",1910,0,string.char(176,123,0))
end
function boundary(bytes,cc)
  generate(1)
  cc_total=cc
  clips[1].chunk=clips[1].chunk..string.rep("x",bytes-#clips[1].chunk)
end
""")
limit = 4*1024*1024
# A linear bend at PPQ 7 adds 23 bytes, shortening delta "10" to "3".
for chunk, controls, expected in ((limit-22, 99999, None), (limit-21, 99999, "ITEM_UNAVAILABLE"),
                                  (limit-23, 100000, "MIDI_UNAVAILABLE"), (limit-23, 100001, None)):
    env.boundary(chunk, controls)
    item = query("timeline items - 0 1 -")["items"][0]
    info = query("timeline pitch_bend "+item["item_ref"]+" 0 1 -")["item"]
    prefix = f"batch e,{info['item_ref']},{info['item_version']},bend,{info['bend_snapshot']},pb,"
    data = "000000000000000702012001"
    plan = query(prefix + data + ",-")
    assert plan["writes_performed"] == 0 and plan.get("error") == expected, plan
    if not expected:
        assert plan["changes"][0]["bends_inserted"] == 1 and plan["changes"][0]["bends_updated"] == 0
for bad in (data[1:], data[:16]+"00"+data[18:], data[:16]+"11"+data[18:],
            data[:18]+"02"+data[20:], data[:20]+"4000", "f"*16+data[16:]):
    assert query(prefix + bad + ",-")["error"] == "INVALID_BEND"
assert query(prefix + data*2 + ",-")["error"] == "DUPLICATE_BEND"
assert query(prefix + data*4097 + ",-")["error"] == "CC_BATCH_TOO_LARGE"
print("Pitch bend inserts: controller count, split delta, item size and malformed payloads OK")

# Pure insertions only need existing identities at the requested source times.
# Instrument the identity packer in this isolated Lua chunk, not the host.
lua.execute(r'''
local op,requireThat,fold="batch",assert,function() return 5381 end
local pack,keys=string.pack,0
local string=setmetatable({pack=function(fmt,...)
  if fmt==">i8BBB" then keys=keys+1 end
  return pack(fmt,...)
end},{__index=string})
local io=(function()
''' + events + r'''
end)()
local function event(d,f,s) return pack("i4Bs4",d,f,s) end
local msg,stop=string.char(225,1,64),string.char(176,123,0)
local point,later="000000000000000702012001","000000000000040002012001"
local function add(raw,points)
  return io.editBends({item_ref="i_12345678"},raw,"",points,0,1920,1600000,0)
end
local first=event(7,0,msg)
local rest=event(1,0,msg):rep(1024)..event(889,0,stop)
local _,counts=add(first..rest,point..later)
assert(counts.bends_inserted==2 and keys<=4,keys)
local function denied(raw,request,expected)
  local ok,err=pcall(add,raw,request)
  assert(not ok and err:find(expected,1,true),err)
end
denied(event(7,16,msg)..rest,point,"AMBIGUOUS_BEND")
denied(event(1024,16,msg)..event(896,0,stop),point..later,"AMBIGUOUS_BEND")
-- Full-source limits and malformed CCBZ must still win outside the requested PPQ.
denied(event(8,0,msg)..event(0,0,msg):rep(99999)..event(1912,0,stop),point,"MIDI_UNAVAILABLE")
local bad=event(8,80,msg)..event(0,0,"\xff\x0fCCBZ \0")..event(1912,0,stop)
denied(bad,point,"UNSUPPORTED_MIDI_SOURCE")
denied(bad,point..point,"UNSUPPORTED_MIDI_SOURCE")
''')
print("Pure bend insertions bound identity work by requested positions and keep source checks OK")
