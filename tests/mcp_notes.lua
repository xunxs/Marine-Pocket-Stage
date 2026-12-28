-- Loaded only from the QA profile by check_mcp_notes.py.
local cmd=...
local r=reaper
local root=r.GetResourcePath():gsub("\\","/").."/"
assert(root:match("/build/MCP%-qa%-[^/]+/Profile/$"))
assert(select(2,r.EnumProjects(-1,"")):gsub("\\","/")==root:gsub("Profile/$","lab.rpp"))
assert(r.GetPlayState()==0 and r.CountTracks(0)==7)
if cmd=="paths" then
  return table.concat({root,r.get_ini_file(),select(2,r.EnumProjects(-1,"")),tostring(r.GetMainHwnd())},"|")
end
local t,other,manual=r.GetTrack(0,5),r.GetTrack(0,6),r.GetTrack(0,4)
local function get()
  local it=assert(r.GetTrackMediaItem(t,0))
  return it,assert(r.GetActiveTake(it))
end
local function chunk(it)
  local ok,raw=r.GetItemStateChunk(it,"",false)
  assert(ok)
  return raw
end
local function input()
  local f=assert(io.open(root.."notes.input","rb"))
  local raw=f:read("a")
  f:close()
  return raw
end
local function output(name,take)
  local ok,raw=r.MIDI_GetAllEvts(take,"")
  assert(ok)
  local f=assert(io.open(root..name,"wb"))
  f:write(raw)
  f:close()
end
local function event(delta,flags,...)
  return string.pack("i4Bs4",delta,flags,string.char(...))
end
local function seed(ppq,finish)
  for _,track in ipairs({t,other}) do
    for i=r.CountTrackMediaItems(track)-1,0,-1 do
      assert(r.DeleteTrackMediaItem(track,r.GetTrackMediaItem(track,i)))
    end
  end
  local length=r.TimeMap2_QNToTime(0,finish/ppq)
  local it=assert(r.CreateNewMIDIItemInProj(t,0,length,false))
  assert(r.SetMediaItemInfo_Value(it,"B_LOOPSRC",0))
  if ppq~=960 then
    local raw,hits=chunk(it):gsub("HASDATA 1 %d+ QN","HASDATA 1 "..ppq.." QN")
    assert(hits==1 and r.SetItemStateChunk(it,raw,false))
  end
  local take=assert(r.GetActiveTake(it))
  assert(math.abs(r.MIDI_GetPPQPosFromProjQN(take,1)-ppq)<1e-6)
  assert(r.MIDI_SetAllEvts(take,input()))
  assert(r.SetMediaItemTakeInfo_Value(take,"D_PITCH",2))
  assert(r.GetSetMediaItemTakeInfo_String(take,"P_NAME","E1",true))
  r.UpdateItemInProject(it)
  local adj=assert(r.CreateNewMIDIItemInProj(t,length,length+1,false))
  assert(r.SetMediaItemInfo_Value(adj,"B_LOOPSRC",0))
  local peer=assert(r.GetActiveTake(adj))
  assert(r.MIDI_SetAllEvts(peer,event(0,3,0x9f,70,83)..event(137,3,0x8f,70,43)..event(1783,0,0xb0,123,0)))
  r.UpdateItemInProject(adj)
  assert(r.SetMediaTrackInfo_Value(manual,"D_VOL",1))
  r.Undo_OnStateChangeEx2(0,"Notes fixture",-1,-1)
  assert(r.SetMediaTrackInfo_Value(manual,"D_VOL",.625))
  r.Undo_OnStateChangeEx2(0,"Notes manual",-1,-1)
end
local function shared(same)
  local it=get()
  local first=chunk(it)
  local saved=assert(io.open(root.."target.chunk","wb"))
  saved:write(first)
  saved:close()
  local pool=assert(first:match("POOLEDEVTS ({[%x%-]+})"))
  local audio=assert(r.AddMediaItemToTrack(other))
  assert(r.SetMediaItemInfo_Value(audio,"D_LENGTH",1))
  local active=r.AddTakeToMediaItem(audio)
  local wav=assert(r.PCM_Source_CreateFromFile(root.."../zero.wav"))
  assert(r.SetMediaItemTake_Source(active,wav))
  local donor=assert(r.CreateNewMIDIItemInProj(other,2,3,false))
  local source=assert((same and first or chunk(donor)):match("(<SOURCE MIDI.*\n%s*>)%s*\n%s*>%s*$"))
  local original=assert(chunk(audio):match("^(.*)\n%s*>")).."\nTAKE\nNAME E1\n"..source.."\n>\n"
  assert(r.DeleteTrackMediaItem(other,donor))
  local raw,n=original:gsub("POOLEDEVTS {[%x%-]+}","POOLEDEVTS "..pool)
  assert(n==1)
  assert(r.SetItemStateChunk(audio,same and raw or original,false))
  r.UpdateItemInProject(audio)
  local got=chunk(audio):match("POOLEDEVTS ({[%x%-]+})")
  assert(got and (got==pool)==same)
  assert(r.CountTakes(audio)==2 and r.GetActiveTake(audio)==r.GetTake(audio,0))
  assert(not r.TakeIsMIDI(r.GetTake(audio,0)) and r.TakeIsMIDI(r.GetTake(audio,1)))
  local current=chunk(it)
  if cmd=="during" then
    assert(same and current:match("POOLEDEVTS ({[%x%-]+})")==pool)
  else
    assert(same and current:find("POOLCOLOR") and current:find("<SOURCE MIDIPOOL") or not same and current==first)
  end
  return "active=audio inactive=midi same_pool="..tostring(got==pool).." target_chunk_exact="..tostring(current==first)
end
if cmd:match("^bend ") then
  return assert(loadfile(root.."../../../tests/mcp_bends.lua"))(cmd:sub(6),get())
elseif cmd:match("^seed ") then
  local ppq,finish=cmd:match("^seed (%d+) (%d+)$")
  seed(tonumber(ppq),tonumber(finish))
elseif cmd=="during" then
  return shared(true)
elseif cmd=="shared" or cmd=="separate" then
  return shared(cmd=="shared")
elseif cmd=="owned" then
  return assert(loadfile(root.."../../../tests/mcp_notes_owner.lua"))("read")
elseif cmd=="level" then
  local it=get()
  return string.format("%.17g",r.GetMediaItemInfo_Value(it,"D_VOL"))
elseif cmd=="third" then
  output("third.output",r.GetActiveTake(r.GetTrackMediaItem(t,2)))
elseif cmd=="facts" or cmd=="facts3" then
  local it,take=get()
  assert(r.CountTrackMediaItems(t)==(cmd=="facts3" and 3 or 2))
  output("notes.output",take)
  output("peer.output",r.GetActiveTake(r.GetTrackMediaItem(t,1)))
  local ok,n=r.MIDI_CountEvts(take)
  assert(ok)
  local details={}
  if n<=6 then
    for i=0,n-1 do
      local found,sel,mute,a,b,ch,p,v=r.MIDI_GetNote(take,i)
      assert(found)
      details[#details+1]=string.format("%d,%d,%d,%d,%d,%d,%d",a,b,ch+1,p,v,sel and 1 or 0,mute and 1 or 0)
    end
  end
  return table.concat({n,r.GetMediaItemTakeInfo_Value(take,"D_PITCH"),r.GetMediaItemInfo_Value(it,"D_LENGTH"),
    r.GetMediaTrackInfo_Value(manual,"D_VOL"),r.Undo_CanUndo2(0) or "-",r.Undo_CanRedo2(0) or "-",
    select(2,r.GetSetMediaItemInfo_String(it,"GUID","",false)),
    select(2,r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)),table.concat(details,";")},"|")
elseif cmd=="external" then
  local it,take=get()
  assert(r.MIDI_SetAllEvts(take,input()))
  r.UpdateItemInProject(it)
  r.Undo_OnStateChangeEx2(0,"Notes external",-1,-1)
elseif cmd=="undo" then
  assert(r.Undo_DoUndo2(0)~=0)
elseif cmd=="redo" then
  assert(r.Undo_DoRedo2(0)~=0)
elseif cmd=="lock" or cmd=="group" or cmd=="loop" then
  local it=get()
  assert(r.SetMediaItemInfo_Value(it,({lock="C_LOCK",group="I_GROUPID",loop="B_LOOPSRC"})[cmd],1))
elseif cmd=="offset" or cmd=="rate" then
  local _,take=get()
  assert(r.SetMediaItemTakeInfo_Value(take,cmd=="offset" and "D_STARTOFFS" or "D_PLAYRATE",.5))
elseif cmd=="file" then
  local it,take=get()
  local path=root.."synthetic.mid"
  local src=assert(r.PCM_Source_CreateFromFileEx(path,true))
  assert(r.SetMediaItemTake_Source(take,src))
  r.UpdateItemInProject(it)
  assert(r.TakeIsMIDI(take))
  local file=r.GetMediaSourceFileName(r.GetMediaItemTake_Source(take),""):gsub("\\","/")
  assert(file==path,"source path was "..file)
else error("bad notes fixture command") end
return "ok"
