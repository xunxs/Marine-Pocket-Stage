"""Exercise the real preview/verify/commit Action with in-memory WAVs and host faults."""
import json
from jsonschema import Draft202012Validator

from check_mcp_contract import Capture, project
from check_mcp_send import KEY, Scene, build_lab, server

ACTION = build_lab.assemble_action()
TRACK = f"t_{KEY[:12]}_" + "A"*32
A, B = "鼓组/Kit A/Kick 01.wav", "鼓组/Kit B/Kick 01.wav"
MODEL = r"""
local r=reaper
local proj,valid=r.EnumProjects(),r.ValidatePtr2
a.guid=("A"):rep(32)
local base="D:/工程/Media/"
local files={[first]={"a","1"},[second]={"b","2"},["Kick01.wav"]={"a","3"}}
local old={GUID="NEIGHBOR",D_POSITION=0,D_LENGTH=.1,D_VOL=.75}
items={old}
deletes,decoded,destroyed,attached=0,0,0,0
function r.EnumProjects(i)
  if i==nil then return proj end
  return proj,unsaved and "" or "D:/工程/Test.rpp"
end
function r.MarineRead_Sample(request)
  assert(request:sub(1,1)=="|" and not request:find("|",2,true))
  local name=request:sub(2)
  local v=files[name]
  if denied then return "ERR "..denied end
  if not v then return "ERR SAMPLE_MISSING" end
  return "CLIP "..(changed or v[1]):rep(64).." "..(replaced or v[2]):rep(64).." 19244"
end
function r.PCM_Source_CreateFromFile(path)
  decoded=decoded+1
  path=path:gsub("\\","/")
  assert(path:sub(1,#base)==base and files[path:sub(#base+1)])
  if #items==2 and fail=="swap_empty" then items[2].take.src={kind="EMPTY",path=""} end
  if #items==2 and fail=="late_empty" then swapOnRead=true end
  return {path=wrong or path,sr=rate or 48000}
end
function r.PCM_Source_Destroy(src)
  for _,it in ipairs(items) do assert(not it.take or it.take.src~=src) end
  destroyed=destroyed+1
end
function r.GetMediaSourceType(src) return src.kind or "WAVE" end
function r.GetMediaSourceParent(src) return src.parent or parent end
function r.GetMediaSourceFileName(src) return src.path end
function r.GetMediaSourceNumChannels() return 2 end
function r.GetMediaSourceLength() return .1,false end
function r.GetMediaSourceSampleRate(src) return src.sr end
function r.CountTrackMediaItems(t) return t==a and #items or 0 end
function r.GetTrackMediaItem(t,i) assert(t==a);return items[i+1] end
function r.ValidatePtr2(p,x,k)
  if k=="MediaItem*" or k=="MediaItem_Take*" then
    for _,it in ipairs(items) do if (k=="MediaItem*" and it or it.take)==x then return true end end
    return false
  end
  return valid(p,x,k)
end
function r.GetMediaItemTrack(it) return it.track or a end
function r.GetMediaItemInfo_Value(it,k) return it[k] or 0 end
r.GetMediaItemTakeInfo_Value=r.GetMediaItemInfo_Value
function r.GetActiveTake(it) return it.take end
function r.CountTakes(it) return it.count or (it.take and 1 or 0) end
function r.TakeIsMIDI() return false end
function r.GetTakeNumStretchMarkers(t) return t.stretch or 0 end
function r.GetMediaItemTake_Source(t) return t.src end
function r.GetSetMediaItemInfo_String(it,k,v,w)
  if w then assert(k=="P_NAME");it[k]=v end
  return true,it[k]
end
r.GetSetMediaItemTakeInfo_String=r.GetSetMediaItemInfo_String
function r.GetItemStateChunk(it)
  local t=it.take
  local source=t and t.src
  if swapOnRead then swapOnRead=nil;t.src={kind="EMPTY",path=""} end
  local content=t and ("\nNAME %s\nGUID %s\n<SOURCE %s%s\n>"):format(
    t.P_NAME,t.GUID,source and r.GetMediaSourceType(source) or "missing",
    source and source.path~="" and "\nFILE "..source.path or "") or ""
  return true,("<ITEM\nPOSITION %s\nLENGTH %s\nLOOP %s\nCOLOR %s%s\n>"):format(
    it.D_POSITION,it.D_LENGTH,it.B_LOOPSRC,it.color or 0,content)
end
function r.AddMediaItemToTrack(t)
  assert(t==a)
  if #items==2 then
    if takeover then takeover(items[2]) end
    if abort then return end
  end
  mutations=mutations+1
  local it={GUID=("%032X"):format(#items),D_POSITION=0,D_LENGTH=0,D_VOL=1,
            D_FADEINLEN=.01,D_FADEOUTLEN=.01,B_LOOPSRC=1}
  items[#items+1]=it
  return it
end
function r.AddTakeToMediaItem(it)
  if fail=="take" then return end
  -- REAPER 7.86 returns a real PCM_source*, even before a file is assigned.
  local empty={kind="EMPTY",path=""}
  if fail=="initial_wave" then empty.kind="WAVE" end
  if fail=="initial_path" then empty.path=base..first end
  if fail=="initial_parent" then empty.parent={} end
  if fail=="missing" then empty=nil end
  it.take={GUID="T"..it.GUID,P_NAME="",D_VOL=1,D_PLAYRATE=1,B_PPITCH=1,src=empty}
  return it.take
end
function r.SetMediaItemTake_Source(t,src)
  attached=attached+1
  if fail=="attach" then return false end
  if fail=="no_attach" then return true end
  if fail=="other_empty" then t.src={kind="EMPTY",path=""};return false end
  t.src=src
  if fail=="staged" then return false end
  return true
end
function r.SetMediaItemInfo_Value(it,k,v)
  if fail==k then return false end
  if fail=="handoff" then it.take.P_NAME="manual" end
  if fail=="ignored" then return true end
  it[k]=v
  return true
end
function r.UpdateItemInProject(it) if fail=="update" then it.take.D_PAN=.25 end end
function r.DeleteTrackMediaItem(t,it)
  assert(t==a and it~=old)
  for i,actual in ipairs(items) do if it==actual then
    deletes=deletes+1;table.remove(items,i);return true
  end end
  return false
end
"""


def wire(*names):
    ops = [dict(op="item.insert_audio", file=file, track_ref=TRACK, start_ms=1000*i)
           for i, file in enumerate(names, 1)]
    args = dict(project_ref=project, operations=ops)
    for light in (False, True):
        tool = next(t for t in server.catalog_for(True, light) if t.name == server.PREVIEW)
        Draft202012Validator(tool.inputSchema).validate(args)
    return server.invoke(Capture(True), server.PREVIEW, args)["command"].removeprefix("batch ")


def lab():
    s = Scene(ACTION)
    s.g.first, s.g.second = A, B
    s.vm.execute(MODEL)
    return s


def run():
    mixed, pair, one = wire(A, B.replace("/", "\\"), "Kick01.wav", A), wire(A, B), wire(A)
    s = lab()
    neighbor = dict(s.g["items"][1])
    preview, proof = s.preview(mixed)
    assert all(f"Media/{n}" in preview["confirmation_text"] for n in (A, B, "Kick01.wav")), preview
    assert s.ask("verify "+proof+" "+mixed)[1] == proof and s.g.decoded == s.g.destroyed
    done = s.commit(mixed, proof)
    assert done["state"] == "applied" and done["writes_performed"] == 4, done
    assert len(s.g["items"]) == 5 and dict(s.g["items"][1]) == neighbor and "D:/" not in json.dumps(done)
    for i, (file, digest) in enumerate(zip([A, B, "Kick01.wav", A], "abaa"), 1):
        it, receipt = s.g["items"][i+1], server._compact_verified(done["verified"][i-1])
        assert receipt["file"] == file and receipt["sha256"] == digest*64
        assert it.take.src.path == "D:/工程/Media/"+file and it.take.P_NAME == file.split("/")[-1]
        assert it.D_POSITION == i and it.D_LENGTH == .1 and it.B_LOOPSRC == it.D_FADEINLEN == it.D_FADEOUTLEN == 0
    assert s.preview(one)[0]["error"] == "ITEM_OVERLAP"
    for config, why in (("unsaved=true", "SAVE_PROJECT_FIRST"), ("denied='SAMPLE_UNSAFE'", "SAMPLE_UNSAFE"),
                        ("denied='MEDIA_SCAN_LIMIT'", "MEDIA_SCAN_LIMIT"),
                        ("wrong='D:/工程/Media/Kick01.wav'", "SOURCE_CHANGED"),
                        ("wrong='D:/工程/Other/'..first", "SOURCE_CHANGED"), ("parent={}", "UNSUPPORTED_AUDIO_SOURCE")):
        s = lab()
        s.vm.execute(config)
        assert s.preview(one)[0]["error"] == why and s.g.decoded == s.g.destroyed
    for config in ("changed='c'", "replaced='9'", "rate=44100"):
        s = lab()
        proof = s.plan(one)
        s.vm.execute(config)
        assert s.reject_commit(one, proof) == "PLAN_CHANGED"
    for failure in ("take", "attach", "no_attach", "D_POSITION", "D_LENGTH", "D_FADEOUTLEN", "B_LOOPSRC", "ignored",
                    "staged", "handoff", "update"):
        s = lab()
        s.g.fail = failure
        failed = s.commit(one, s.plan(one))
        retained = failure in ("staged", "handoff", "update")
        assert failed["state"] == ("partial" if retained else "rolled_back"), (failure, failed)
        assert s.g.deletes == (0 if retained else 1) and dict(s.g["items"][1]) == neighbor
        if failure in ("attach", "no_attach"):
            assert s.g.decoded == s.g.destroyed
    for failure in ("initial_wave", "initial_path", "initial_parent", "missing", "swap_empty", "late_empty", "other_empty"):
        s = lab()
        s.g.fail = failure
        failed = s.commit(one, s.plan(one))
        assert failed["state"] == "partial" and failed["remaining_steps"] == [1], (failure, failed)
        assert s.g.attached == int(failure == "other_empty") and not s.g.deletes
        assert len(s.g["items"]) == 2 and dict(s.g["items"][1]) == neighbor
    print("Native EMPTY retained by identity, refused or ignored attachment and same-type takeover OK")
    for hand in ("", "x.take.P_NAME='manual'", "x.take.D_PAN=.5", "x.D_POSITION=3", "x.color=1",
                 "x.GUID='B'", "x.take.GUID='C'", "x.count=2", "x.track=b", "x.take.stretch=1",
                 "x.take.src.sr=96000", "x.take.src.path='D:/工程/Media/'..second",
                 "x.take.src={sr=48000,path=x.take.src.path}"):
        for abort in (True, False):
            s = lab()
            s.g.abort = abort
            s.vm.execute("function takeover(x) "+hand+" end")
            result = s.commit(pair, s.plan(pair))
            assert dict(s.g["items"][1]) == neighbor
            if hand:
                assert result["state"] == "partial" and result["remaining_steps"] == [1], (hand, result)
                assert result["restored_steps"] == ([] if abort else [2]) and len(s.g["items"]) == 2
            else:
                assert result["state"] == ("rolled_back" if abort else "applied"), result
    print("WAV Media names, source identity, stale plan, staged rollback and batch-end takeover guards OK")


if __name__ == "__main__":
    run()
