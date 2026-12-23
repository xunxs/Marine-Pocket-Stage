-- A fixed, short main-thread transaction. The journal only owns objects
-- positively identified as ours. No global undo and no defer inside the block.
local writer=(function()
--@@WRITE_MODEL@@
end)()
local title="MARINE MCP - "..(#a-first+1).." operation(s)"
local journal,verified,mapping={},array(),{}
local uncertain=false
local function valid(o)
  return r.EnumProjects(-1,"")==proj and r.ValidatePtr2(proj,o.t,"MediaTrack*")
    and ref(o.t)==o.actual
end
local function live(o)
  check(valid(o),"STALE_TARGET")
  check(rawName(o.t)==o.currentName,"PLAN_CHANGED")
  protect(o.t)
  return o.t
end
for id,o in pairs(objects) do
  if not o.new then o.actual,o.currentName=id,rawName(o.t) end
end
local function remember(step)
  journal[#journal+1]=step
end
local function setName(o,name)
  local ok=writer.rename(o.t,name)
  check(ok and valid(o) and rawName(o.t)==name,"TRACK_NAME_FAILED")
  o.currentName=name
end
local function setFx(step,value)
  local t,n=step.dst.t,step.node
  if step.kind=="bypass" then return writer.fxEnabled(t,n.idx,not value) end
  local ok,changed=pcall(r.TrackFX_SetParamNormalized,t,n.idx,step.k,value)
  local ended,closed=pcall(r.TrackFX_EndParamEdit,t,n.idx,step.k)
  return ok and changed and ended and closed
end
local function verifyFx(step)
  local actual,row=fxValue(step)
  check(fxEqual(actual,step.after),"FX_READBACK_FAILED")
  if step.display then
    local v,u=numericDisplay(row.display)
    local want,unit=numericDisplay(step.display)
    check(want==v and unit==u,"DISPLAY_READBACK_FAILED")
  end
  local meta=fxInfo(step.dst.t,step.node)
  return {op=step.param and "fx.set_param" or "fx.set_bypass",
          fx_ref=step.node.ref,track_ref=step.dst.actual,bypassed=meta.bypassed,
          effective_enabled=meta.effective_enabled,parameter=row}
end
local function appendFx(t,step)
  local k=step.index
  check(r.TrackFX_GetCount(t)==k,"PLAN_CHANGED")
  local plugin=(step.plugin=="ReaSynth" and "VSTi: " or "VST: ")..step.plugin.." (Cockos)"
  uncertain=true
  local pos=r.TrackFX_AddByName(t,plugin,false,-1)
  if r.TrackFX_GetCount(t)==k then uncertain=false end
  check(pos==k and r.TrackFX_GetCount(t)==k+1,"FX_INSERT_FAILED")
  step.guid=r.TrackFX_GetFXGUID(t,k)
  check(step.guid and step.guid~="","FX_INSERT_FAILED")
  remember(step)
  uncertain=false
  local ident=reader.fxGet(t,k,"fx_ident") or ""
  local path=r.GetExePath().."/Plugins/FX/"..step.plugin..".dll"
  check(ident:lower():gsub("\\","/"):match("^(.-)<%d+$")==path:lower():gsub("\\","/")
    and not r.TrackFX_GetOffline(t,k),"UNEXPECTED_FX")
  return {op="fx.add",track_ref=step.dst.actual,plugin=step.plugin,
          fx_ref=step.dst.actual.."_fx_"..step.guid:gsub("[{}%-]","")}
end
local function fillMidi(take,step)
  local function ppq(tick) return r.MIDI_GetPPQPosFromProjQN(take,step.qn+tick/960) end
  -- One packed write, including the item's original end marker. Preserve
  -- controllers, text, sysex and their relative order when replacing notes.
  local ok,raw=r.MIDI_GetAllEvts(take,"")
  check(ok,"MIDI_UNAVAILABLE")
  local events,expectedNotes={},{}
  local function push(time,rank,flags,msg)
    events[#events+1]={time,rank,flags,msg,#events}
  end
  local at,pos=0,1
  while pos<=#raw do
    local delta,flags,msg
    delta,flags,msg,pos=string.unpack("i4Bs4",raw,pos)
    at=at+delta
    local typ=(msg:byte() or 0)>>4
    if typ~=8 and typ~=9 then push(at,1,flags,msg) end
  end
  for _,n in ipairs(step.notes) do
    local a,b=math.floor(ppq(n.pos)+.5),math.floor(ppq(n.finish)+.5)
    check(b>a,"MIDI_RESOLUTION")
    push(a,2,0,string.char(0x90,n.pitch,n.vel))
    push(b,0,0,string.char(0x80,n.pitch,0))
    expectedNotes[table.concat({a,b,n.pitch,n.vel},",")]=true
  end
  table.sort(events,function(x,y)
    if x[1]~=y[1] then return x[1]<y[1] end
    if x[2]~=y[2] then return x[2]<y[2] end
    return x[5]<y[5]
  end)
  at=0
  for i,event in ipairs(events) do
    events[i]=string.pack("i4Bs4",event[1]-at,event[3],event[4])
    at=event[1]
  end
  check(r.MIDI_SetAllEvts(take,table.concat(events)),"MIDI_INSERT_FAILED")
  local ok,count=r.MIDI_CountEvts(take)
  check(ok and count==#step.notes,"MIDI_READBACK_FAILED")
  for i=0,count-1 do
    local found,_,mute,a,b,ch,p,v=r.MIDI_GetNote(take,i)
    local key=string.format("%d,%d,%d,%d",a,b,p,v)
    check(found and not mute and ch==0 and expectedNotes[key],"MIDI_READBACK_FAILED")
    expectedNotes[key]=nil
  end
end
local function insertClip(t,step)
  local count=r.CountTrackMediaItems(t)
  uncertain=true
  if step.notes then
    step.item=r.CreateNewMIDIItemInProj(t,step.start,step.start+step.length,false)
  else
    step.item=r.AddMediaItemToTrack(t)
  end
  local it=step.item
  if r.CountTrackMediaItems(t)==count then uncertain=false end
  check(it and r.CountTrackMediaItems(t)==count+1 and r.GetMediaItemTrack(it)==t,"ITEM_INSERT_FAILED")
  remember(step)
  uncertain=false
  local take
  if step.notes then
    take=r.GetActiveTake(it)
    check(take and r.TakeIsMIDI(take),"MIDI_INSERT_FAILED")
    fillMidi(take,step)
  else
    take=r.AddTakeToMediaItem(it)
    check(take,"TAKE_FAILED")
    local src=r.PCM_Source_CreateFromFile(step.path)
    check(src,"SOURCE_UNAVAILABLE")
    if not r.SetMediaItemTake_Source(take,src) then
      r.PCM_Source_Destroy(src)
      check(false,"SOURCE_ATTACH_FAILED")
    end
    check(r.GetMediaItemTake_Source(take)==src and r.GetMediaSourceLength(src)==step.length,
          "SOURCE_CHANGED")
    for k,v in pairs({D_POSITION=step.start,D_LENGTH=step.length,D_FADEINLEN=0,D_FADEOUTLEN=0}) do
      check(r.SetMediaItemInfo_Value(it,k,v),"ITEM_WRITE_FAILED")
    end
  end
  check(r.SetMediaItemInfo_Value(it,"B_LOOPSRC",0) and
    r.GetSetMediaItemTakeInfo_String(take,"P_NAME",step.name,true),"ITEM_WRITE_FAILED")
  local ok,name=r.GetSetMediaItemTakeInfo_String(take,"P_NAME","",false)
  check(ok and name==step.name and math.abs(r.GetMediaItemInfo_Value(it,"D_POSITION")-step.start)<1e-7
    and math.abs(r.GetMediaItemInfo_Value(it,"D_LENGTH")-step.length)<1e-7,"ITEM_READBACK_FAILED")
  r.UpdateItemInProject(it)
  return {op=step.notes and "item.insert_midi" or "item.insert_audio",track_ref=step.dst.actual,
          item_ref=itemRef(it),item_version=itemVersion(it),name=name,start_seconds=step.start,length_seconds=step.length,note_count=step.notes and #step.notes}
end
local function editItem(step)
  local it,take=step.it,step.take
  check(itemVersion(it)==step.before.item_version,"ITEM_CHANGED")
  if step.notes then
    local ok,raw=r.MIDI_GetAllEvts(take,"")
    check(ok,"MIDI_UNAVAILABLE")
    step.raw=raw
    remember(step)
    fillMidi(take,step)
  else
    remember(step)
    for _,f in ipairs(step.fields) do
      check(r.SetMediaItemInfo_Value(it,f.key,f.value) and
        math.abs(r.GetMediaItemInfo_Value(it,f.key)-f.value)<1e-8,"ITEM_WRITE_FAILED")
    end
    if step.name then check(r.GetSetMediaItemTakeInfo_String(take,"P_NAME",step.name,true),"ITEM_WRITE_FAILED") end
  end
  r.UpdateItemInProject(it)
  local row=itemInfo(it)
  check(not step.name or step.name==row.name,"ITEM_READBACK_FAILED")
  row.op=step.notes and "item.replace_midi" or "item.edit"
  return row
end
local function revertItem(step)
  local it,take=step.it,step.take
  if not r.ValidatePtr2(proj,it,"MediaItem*") or r.GetActiveTake(it)~=take then return false end
  if step.raw and not r.MIDI_SetAllEvts(take,step.raw) then return false end
  if step.name and not r.GetSetMediaItemTakeInfo_String(take,"P_NAME",step.before.name,true) then return false end
  for i=#step.fields,1,-1 do
    local f=step.fields[i]
    if not r.SetMediaItemInfo_Value(it,f.key,f.old) then return false end
  end
  r.UpdateItemInProject(it)
  return itemVersion(it)==step.before.item_version
end
local function mutate(step)
  local o=step.dst
  check(r.EnumProjects(-1,"")==proj,"PROJECT_CHANGED")
  protect(nil)
  if step.kind=="init" then
    remember(step)
    check(setClock(step.row),"CLOCK_WRITE_FAILED")
    return step.row
  elseif step.kind=="region" then
    local row=step.row
    row.number=r.AddProjectMarker2(proj,true,row.start_ms/1000,row.end_ms/1000,row.name,-1,step.color)
    check(row.number>=0,"REGION_WRITE_FAILED")
    remember(step)
    check(regionExists(step),"REGION_READBACK_FAILED")
    return row
  elseif step.kind=="create" then
    step.oldCount=r.CountTracks(proj)
    uncertain=true
    local t=writer.append(proj)
    if not t and r.CountTracks(proj)==step.oldCount then uncertain=false end
    check(t and r.ValidatePtr2(proj,t,"MediaTrack*"),"TRACK_CREATE_FAILED")
    o.t,o.actual=t,ref(t)
    check(not known[o.actual],"AMBIGUOUS_TRACK")
    known[o.actual]=t
    remember(step)
    uncertain=false
    o.currentName=rawName(t)
    check(not r.GetParentTrack(t) and number(t,"I_NCHAN")==2 and number(t,"B_MAINSEND")==1
      and number(t,"I_FOLDERDEPTH")==0,"UNEXPECTED_TRACK_DEFAULTS")
    setName(o,step.name)
    if o.rgb then
      local x=tonumber(o.rgb,16)
      local color=r.ColorToNative(x>>16,(x>>8)&255,x&255)|0x1000000
      r.SetTrackColor(t,color)
      check(r.GetTrackColor(t)==color,"COLOR_READBACK_FAILED")
    end
    mapping[o.id]=o.actual
    return {op="track.create",track_ref=o.actual,local_ref=o.id,name=rawName(t),channels=2,
            color_rgb=o.rgb,parent_ref=o.folder and o.folder.actual or nil}
  end
  local t=live(o)
  if step.kind=="envelope" then remember(step);return envIO.write(step) end
  if step.kind=="edit" then return editItem(step) end
  if step.kind=="clip" then return insertClip(t,step) end
  if step.kind=="append_fx" then return appendFx(t,step) end
  if step.kind=="gain" then
    check(number(t,"D_VOL")==step.before,"PLAN_CHANGED")
    remember(step)
    check(r.SetMediaTrackInfo_Value(t,"D_VOL",step.after),"GAIN_WRITE_FAILED")
    local actual=number(t,"D_VOL")
    check(math.abs(actual-step.after)<=step.after*1e-7,"GAIN_READBACK_FAILED")
    step.observed=actual
    return {op="track.set_gain",track_ref=o.actual,gain_db=db(actual)}
  elseif step.node then
    check(fxEqual(fxValue(step),step.before),"PLAN_CHANGED")
    remember(step)
    local ok=setFx(step,step.after)
    step.observed=fxValue(step)
    check(ok,"FX_WRITE_FAILED")
    return verifyFx(step)
  elseif step.kind=="rename" then
    check(o.currentName==step.before,"PLAN_CHANGED")
    remember(step)
    setName(o,step.name)
    return {op="track.rename",track_ref=o.actual,name=rawName(t)}
  elseif step.kind=="expand" then
    check(number(t,"I_NCHAN")==step.before,"PLAN_CHANGED")
    step.receives=r.GetTrackNumSends(t,-1)
    remember(step)
    check(writer.channels(t,step.after),"CHANNEL_WRITE_FAILED")
    return {field="channel_count",track_ref=o.actual,value=number(t,"I_NCHAN")}
  end
  local src=live(step.src)
  check(number(src,"I_NCHAN")>=step.from+1 and number(t,"I_NCHAN")>=step.to+1,"PLAN_CHANGED")
  check(not reader.sendError(src,t,{srcChan=step.from-1,dstChan=step.to-1,number=number}),"PLAN_CHANGED")
  step.count=r.GetTrackNumSends(src,0)
  uncertain=true
  step.idx=writer.addSend(src,t)
  if not step.idx and r.GetTrackNumSends(src,0)==step.count then uncertain=false end
  check(step.idx,"SEND_FAILED")
  remember(step)
  uncertain=false
  local err=writer.configure(src,step.idx,step.from-1,step.to-1,0,true,true)
  if err then error({error=(err:gsub(" ","_"))},0) end
  if step.volume~=1 then
    check(r.SetTrackSendInfo_Value(src,0,step.idx,"D_VOL",step.volume),"SEND_LEVEL_FAILED")
  end
  local ok,item=existingMatches(src,t,step.idx,step.from,step.to,step.volume)
  check(ok,"SEND_READBACK_FAILED")
  return {op="routing.add_send",source_ref=step.src.actual,destination_ref=o.actual,
    destination_channel_count=number(t,"I_NCHAN"),send=item,detector_input="not_checked"}
end
local function reverse(step)
  if step.kind=="init" then
    return setClock(step.old) and r.DeleteTempoTimeSigMarker(proj,0) and r.CountTempoTimeSigMarkers(proj)==0
  elseif step.kind=="region" then
    return regionExists(step) and r.DeleteProjectMarker(proj,step.row.number,true)
  end
  local o=step.dst
  if not valid(o) then return false end
  local t=o.t
  if step.kind=="envelope" then return envIO.restore(step.x) end
  if step.kind=="edit" then return revertItem(step) end
  if step.kind=="folder" then
    return r.SetMediaTrackInfo_Value(t,"I_FOLDERDEPTH",0) and number(t,"I_FOLDERDEPTH")==0
  elseif step.kind=="append_fx" then
    return r.TrackFX_GetCount(t)==step.index+1 and r.TrackFX_GetFXGUID(t,step.index)==step.guid
      and r.TrackFX_Delete(t,step.index) and r.TrackFX_GetCount(t)==step.index
  elseif step.kind=="clip" then
    return r.ValidatePtr2(proj,step.item,"MediaItem*") and r.GetMediaItemTrack(step.item)==t
      and r.DeleteTrackMediaItem(t,step.item) and not r.ValidatePtr2(proj,step.item,"MediaItem*")
  elseif step.kind=="gain" then
    local now=number(t,"D_VOL")
    return now==step.before or (now==(step.observed or step.after) and
      r.SetMediaTrackInfo_Value(t,"D_VOL",step.before) and number(t,"D_VOL")==step.before)
  elseif step.node then
    local now=fxValue(step)
    if fxEqual(now,step.before) then return true end
    if now~=step.observed then return false end
    return setFx(step,step.before) and fxEqual(fxValue(step),step.before)
  elseif step.kind=="send" then
    if not valid(step.src) then return false end
    local src=step.src.t
    if r.GetTrackNumSends(src,0)~=step.count+1
      or r.GetTrackSendInfo_Value(src,0,step.idx,"P_DESTTRACK")~=t then return false end
    return r.RemoveTrackSend(src,0,step.idx) and r.GetTrackNumSends(src,0)==step.count
  elseif step.kind=="expand" then
    local now=number(t,"I_NCHAN")
    if r.GetTrackNumSends(t,-1)~=step.receives then return false end
    return now==step.before or (now==step.after and writer.channels(t,step.before))
  elseif step.kind=="rename" then
    local now=rawName(t)
    if now~=step.before and (now~=step.name or not writer.rename(t,step.before)) then return false end
    o.currentName=step.before
    return true
  end
  if r.CountTracks(proj)~=step.oldCount+1 or r.GetTrack(proj,step.oldCount)~=t
    or rawName(t)~=o.currentName or r.CountTrackMediaItems(t)>0 or r.TrackFX_GetCount(t)>0
    or r.TrackFX_GetRecCount(t)>0 or r.CountTrackEnvelopes(t)>0 or number(t,"I_FOLDERDEPTH")~=0
    or r.GetTrackNumSends(t,0)>0 or r.GetTrackNumSends(t,-1)>0 or r.GetTrackNumSends(t,1)>0 then return false end
  r.DeleteTrack(t)
  return r.CountTracks(proj)==step.oldCount and not r.ValidatePtr2(proj,t,"MediaTrack*")
end
local function run()
  for i,step in ipairs(steps) do
    result.failed_step=i
    verified[i]=mutate(step)
  end
  if folders then
    for i,o in ipairs(newTracks) do
      local delta=(newTracks[i+1] and newTracks[i+1].depth or 0)-o.depth
      if delta~=0 then
        remember({kind="folder",dst=o})
        check(r.SetMediaTrackInfo_Value(live(o),"I_FOLDERDEPTH",delta)
          and number(o.t,"I_FOLDERDEPTH")==delta,"FOLDER_WRITE_FAILED")
      end
    end
    r.TrackList_AdjustWindows(false)
    for _,o in ipairs(newTracks) do
      check(r.GetParentTrack(o.t)==(o.folder and o.folder.t or nil),"FOLDER_READBACK_FAILED")
    end
  end
  for _,o in pairs(objects) do
    local t=live(o)
    if o.n then check(number(t,"I_NCHAN")==o.n,"CHANNEL_READBACK_FAILED") end
  end
  -- REAPER may reorder earlier sends when another destination is added.
  -- Resolve by peer and mapping, then publish the final index and actual levels.
  for i,step in ipairs(steps) do
    if step.kind=="gain" then
      check(number(step.dst.t,"D_VOL")==step.observed,"GAIN_READBACK_FAILED")
    elseif step.node then
      verified[i]=verifyFx(step)
    elseif step.kind=="send" then
      local src,dst=step.src.t,step.dst.t
      local _,idx,n=reader.sendError(src,dst,{srcChan=step.from-1,dstChan=step.to-1,number=number})
      check(n==1,"SEND_IDENTITY_CHANGED")
      local matches,actual=existingMatches(src,dst,idx,step.from,step.to,step.volume)
      check(matches,"SEND_READBACK_FAILED")
      verified[i].send=actual
    end
  end
  result.failed_step=nil
end
check(r.Undo_BeginBlock2 and r.Undo_EndBlock2 and r.PreventUIRefresh,"UNDO_UNAVAILABLE")
r.Undo_BeginBlock2(proj)
local locked=pcall(r.PreventUIRefresh,1)
local ok,failure=false,nil
if locked then ok,failure=pcall(run) end
local restored,remaining=array(),array()
if not ok then
  for i=#journal,1,-1 do
    local safe,done=pcall(reverse,journal[i])
    local list=safe and done and restored or remaining
    list[#list+1]=i
  end
end
local released=not locked or pcall(r.PreventUIRefresh,-1)
local ended=pcall(r.Undo_EndBlock2,proj,title,-1)
pcall(r.TrackList_AdjustWindows,false)
pcall(r.UpdateArrange)
result.writes_performed=ok and #steps or #journal
result.verified=verified
result.revision="r"..r.GetProjectStateChangeCount(proj)
if r.Undo_CanUndo2(proj)==title then result.undo_label=title end
if ok then
  result.state="applied"
  result.local_refs=mapping
else
  result.attempted=result.changes
  result.changes=nil
  result.state=#remaining>0 and "partial" or (#journal>0 and "rolled_back" or "rejected")
  result.restored_steps,result.remaining_steps=restored,remaining
  result.error=type(failure)=="table" and failure.error or "WRITE_FAILED"
end
if not released or not ended or uncertain then
  result.state="unknown"
  result.error=result.error or "COMPLETION_UNVERIFIED"
  result.writes_performed=nil
end
return result
