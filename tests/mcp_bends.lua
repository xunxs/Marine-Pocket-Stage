-- Invoked only from mcp_notes.lua's private QA profile with its checked MIDI take.
local cmd,it,take=...
local r=reaper
if cmd=="third" or cmd=="thirdstats" then
  it=assert(r.GetTrackMediaItem(r.GetTrack(0,5),2))
  take=assert(r.GetActiveTake(it))
  cmd=cmd=="third" and "native" or "stats"
end
if cmd=="stats" then
  local ok,n,c,t=r.MIDI_CountEvts(take)
  assert(ok)
  local b,plain,mode,final=0,0,0,"-"
  for i=0,c-1 do
    local found,_,_,pos,status,ch,lo,hi=r.MIDI_GetCC(take,i)
    assert(found)
    if status==224 then b=b+1
    elseif status==176 then
      if lo<120 then plain=plain+1 else mode=mode+1 end
    end
    if i==c-1 then final=table.concat({pos,status,ch,lo,hi},",") end
  end
  assert(not r.MIDI_GetCC(take,c))
  local loaded,chunk=r.GetItemStateChunk(it,"",false)
  local got,raw=r.MIDI_GetAllEvts(take,"")
  assert(got)
  local f=assert(io.open(r.GetResourcePath().."/bend.chunk","wb"))
  f:write(chunk or "")
  f:close()
  return table.concat({n,c,t,b,plain,mode,loaded and 1 or 0,#(chunk or ""),#raw,final},"|")
end
if cmd=="gain" then
  return string.format("%.17g",r.GetMediaTrackInfo_Value(r.GetTrack(0,5),"D_VOL"))
elseif cmd=="reset" then
  assert(r.SetMediaTrackInfo_Value(r.GetTrack(0,5),"D_VOL",1))
  return "ok"
elseif cmd=="many" or cmd=="aliases" or cmd=="long" then
  local t=r.GetTrack(0,6)
  assert(r.CountTrackMediaItems(t)==0)
  local aliases=cmd=="aliases"
  local escaped=aliases and "同名" or string.rep('"',158)
  local trackName=cmd=="long" and string.rep("轨",85) or "T"..escaped
  assert(r.GetSetMediaTrackInfo_String(t,"P_NAME",trackName,true))
  if cmd=="long" then escaped=string.rep("海",550) end
  local ok,raw=r.MIDI_GetAllEvts(take,"")
  assert(ok)
  for i=0,31 do
    local pos=aliases and 0 or 2*i
    local item=assert(r.CreateNewMIDIItemInProj(t,pos,pos+1,false))
    assert(r.SetMediaItemInfo_Value(item,"B_LOOPSRC",0))
    local target=assert(r.GetActiveTake(item))
    assert(r.GetSetMediaItemTakeInfo_String(target,"P_NAME",aliases and escaped or i..escaped,true))
    assert(r.MIDI_SetAllEvts(target,raw))
    r.UpdateItemInProject(item)
  end
  r.Undo_OnStateChangeEx2(0,"Batch fixture",-1,-1)
  return "ok"
elseif cmd=="read32" then
  local t=r.GetTrack(0,6)
  assert(r.CountTrackMediaItems(t)==32)
  local f=assert(io.open(r.GetResourcePath().."/batches.output","wb"))
  for i=0,31 do
    local target=assert(r.GetActiveTake(r.GetTrackMediaItem(t,i)))
    local ok,raw=r.MIDI_GetAllEvts(target,"")
    assert(ok)
    f:write(raw)
  end
  f:close()
  return "ok"
elseif cmd=="mapping" then
  local pos=r.TimeMap2_QNToTime(0,389.89/960)
  assert(r.SetMediaItemInfo_Value(it,"D_POSITION",pos))
  assert(r.SetMediaItemTakeInfo_Value(take,"D_STARTOFFS",7.25/3840/2))
  assert(r.SetMediaItemTakeInfo_Value(take,"D_PLAYRATE",1.25))
  r.UpdateItemInProject(it)
  return "ok"
elseif cmd=="manual" then
  assert(r.SetMediaTrackInfo_Value(r.GetTrack(0,4),"D_VOL",1))
  r.Undo_OnStateChangeEx2(0,"Notes fixture",-1,-1)
  assert(r.SetMediaTrackInfo_Value(r.GetTrack(0,4),"D_VOL",.625))
  r.Undo_OnStateChangeEx2(0,"Notes manual",-1,-1)
  return "ok"
elseif cmd=="native" then
  local ok,_,count=r.MIDI_CountEvts(take)
  assert(ok)
  local rows={}
  for i=0,count-1 do
    local found,s,m,ppq,status,ch,lo,hi=r.MIDI_GetCC(take,i)
    assert(found)
    if status==0xe0 then
      local exists,shape,tension=r.MIDI_GetCCShape(take,i)
      assert(exists)
      rows[#rows+1]=string.format("%d,%d,%d,%d,%d,%.17g",ppq,ch+1,lo+128*hi,(s and 1 or 0)+(m and 2 or 0),shape,tension)
    end
  end
  local f=assert(io.open(r.GetResourcePath().."/bend.output","wb"))
  f:write(table.concat(rows,"\n"))
  f:close()
  return tostring(#rows)
end
error("unknown bend fixture command")
