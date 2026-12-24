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
  local actual,row=fxValue(step,true)
  if step.enumAfter then
    check(row.writable_enum and row.display==step.enumAfter,"DISPLAY_READBACK_FAILED")
  else check(fxEqual(actual,step.after),"FX_READBACK_FAILED") end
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
-- EnumInstalledFX may return file<component while fx_ident also has
-- {classID. Plain VST entries often acquire a component ID only on load.
local function pluginIdentity(id)
  local normalized=id:lower():gsub("\\","/")
  local path,component,class=normalized:match("^([^<]+)<(%-?%d+)(.*)$")
  if not path then return normalized end
  return path,component,class
end
local function samePlugin(expected,actual)
  local path,component,class=pluginIdentity(expected)
  local file,loaded,uid=pluginIdentity(actual)
  return path~="" and file==path and (not component or
    (component==loaded and (class=="" or class==uid)))
end
local function appendFx(t,step)
  local k=step.index
  check(r.TrackFX_GetCount(t)==k,"PLAN_CHANGED")
  local plugin=step.entry and step.plugin or (step.plugin=="ReaSynth" and "VSTi: " or "VST: ")..step.plugin.." (Cockos)"
  uncertain=true
  local pos=r.TrackFX_AddByName(t,plugin,false,-1)
  if r.TrackFX_GetCount(t)==k then uncertain=false end
  check(pos==k and r.TrackFX_GetCount(t)==k+1,"FX_INSERT_FAILED")
  step.guid=r.TrackFX_GetFXGUID(t,k)
  check(step.guid and step.guid~="","FX_INSERT_FAILED")
  remember(step)
  uncertain=false
  local ident=reader.fxGet(t,k,"fx_ident") or ""
  local path=step.entry and step.entry.ident or r.GetExePath().."/Plugins/FX/"..step.plugin..".dll"
  check(samePlugin(path,ident)
    and not r.TrackFX_GetOffline(t,k),"UNEXPECTED_FX")
  return {op="fx.add",track_ref=step.dst.actual,plugin=step.plugin,
          plugin_ref=step.entry and step.entry.row.plugin_ref,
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
local function setMidiOptions(take,step)
  if step.pitch then
    check(r.SetMediaItemTakeInfo_Value(take,"D_PITCH",step.pitch)
      and r.GetMediaItemTakeInfo_Value(take,"D_PITCH")==step.pitch,"TRANSPOSE_FAILED")
  end
  if not step.cc then return end
  local info=itemInfo(r.GetMediaItemTake_Item(take))
  local startQN=r.TimeMap2_timeToQN(proj,info.start_ms/1000)
  -- Patch only exact CC slots. Changing values preserves selection, mute,
  -- curve shape and Bezier metadata. Delete backwards before inserting.
  local function patch()
    local remove={}
    for _,e in ipairs(step.cc) do
      if e.remove then remove[#remove+1]=e.existing
      elseif e.existing then
        check(r.MIDI_SetCC(take,e.existing,nil,nil,nil,nil,nil,nil,e.value,true),"CC_WRITE_FAILED")
      end
    end
    table.sort(remove)
    for i=#remove,1,-1 do check(r.MIDI_DeleteCC(take,remove[i]),"CC_WRITE_FAILED") end
    local _,_,nextIndex=r.MIDI_CountEvts(take)
    for _,e in ipairs(step.cc) do
      if not e.existing then
        local ppq=r.MIDI_GetPPQPosFromProjQN(take,startQN+e.tick/960)
        check(math.abs(ppq-math.floor(ppq+.5))<1e-5,"MIDI_RESOLUTION")
        check(r.MIDI_InsertCC(take,false,false,ppq,176,e.channel-1,e.controller,e.value,true)
          and r.MIDI_SetCCShape(take,nextIndex,0,0,true),"CC_WRITE_FAILED")
        nextIndex=nextIndex+1
      end
    end
  end
  r.MIDI_DisableSort(take)
  local ok,err=pcall(patch)
  r.MIDI_Sort(take)
  if not ok then error(err,0) end
  local found={}
  eachCC(take,info,function(e)
    local key=(e.tick*16+e.channel-1)*128+e.controller
    found[key]=found[key] and -1 or e.value
  end)
  for _,e in ipairs(step.cc) do
    check(found[(e.tick*16+e.channel-1)*128+e.controller]==e.value,"CC_READBACK_FAILED")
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
    setMidiOptions(take,step)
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
          item_ref=itemRef(it),item_version=itemVersion(it),name=name,start_seconds=step.start,length_seconds=step.length,
          note_count=step.notes and #step.notes,transpose_semitones=step.pitch,cc_changes=step.cc and #step.cc}
end
local function editItem(step)
  local it,take=step.it,step.take
  check(itemVersion(it)==step.before.item_version,"ITEM_CHANGED")
  if step.notes or step.cc then
    local ok,raw=r.MIDI_GetAllEvts(take,"")
    check(ok,"MIDI_UNAVAILABLE")
    step.raw=raw
  end
  remember(step)
  if step.notes then
    fillMidi(take,step)
  else
    setMidiOptions(take,step)
    for _,f in ipairs(step.fields) do
      check(r.SetMediaItemInfo_Value(it,f.key,f.value) and
        math.abs(r.GetMediaItemInfo_Value(it,f.key)-f.value)<1e-8,"ITEM_WRITE_FAILED")
    end
    if step.name then check(r.GetSetMediaItemTakeInfo_String(take,"P_NAME",step.name,true),"ITEM_WRITE_FAILED") end
  end
  r.UpdateItemInProject(it)
  local row=itemInfo(it)
  check(not step.name or step.name==row.name,"ITEM_READBACK_FAILED")
  row.cc_changes=step.cc and #step.cc
  row.op=step.notes and "item.replace_midi" or "item.edit"
  return row
end
local function revertItem(step)
  local it,take=step.it,step.take
  if not r.ValidatePtr2(proj,it,"MediaItem*") or r.GetActiveTake(it)~=take then return false end
  if step.pitch and not r.SetMediaItemTakeInfo_Value(take,"D_PITCH",step.before.transpose_semitones) then return false end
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
  if step.kind=="remove" then
    check(r.GetPlayState()==0,"STOP_REQUIRED")
    if o then live(o) end
    -- The host's undo point owns deleted objects. Never reconstruct them
    -- by editing chunks or blindly undoing another user's last action.
    uncertain=true
    local row=step.erase()
    check(row,"DELETE_READBACK_FAILED")
    remember(step)
    uncertain=false
    return row
  end
  if step.kind=="tempo" then
    tempoIO.snapshot(step)
    remember(step)
    return tempoIO.write(step)
  elseif step.kind=="init" then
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
  if step.kind=="main" then
    check(number(t,"B_MAINSEND")==step.before,"PLAN_CHANGED")
    local parent=r.GetParentTrack(t)
    if step.after==1 and parent then check(not reader.feedbackPath(t,parent,number),"FEEDBACK_BLOCKED") end
    remember(step)
    check(r.SetMediaTrackInfo_Value(t,"B_MAINSEND",step.after) and
          number(t,"B_MAINSEND")==step.after,"MAIN_SEND_WRITE_FAILED")
    return {op="routing.set_main_send",track_ref=o.actual,enabled=step.after==1}
  end
  if step.kind=="gain" then
    check(number(t,"D_VOL")==step.before,"PLAN_CHANGED")
    remember(step)
    check(r.SetMediaTrackInfo_Value(t,"D_VOL",step.after),"GAIN_WRITE_FAILED")
    local actual=number(t,"D_VOL")
    check(math.abs(actual-step.after)<=step.after*1e-7,"GAIN_READBACK_FAILED")
    step.observed=actual
    return {op="track.set_gain",track_ref=o.actual,gain_db=db(actual)}
  elseif step.node then
    local before,row=fxValue(step)
    check(fxEqual(before,step.before),"PLAN_CHANGED")
    if step.enumMap or (row and row.discrete) then
      check(step.enumMap and row.display==step.enumBefore and row.options and
        table.concat(row.options,"\n")==step.enumMap,"PLAN_CHANGED")
    end
    remember(step)
    local ok=setFx(step,step.after)
    step.observed=fxValue(step,true)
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
  local err=writer.configure(src,step.idx,step.from-1,step.to-1,step.mode,not step.midi,true)
  if err then error({error=(err:gsub(" ","_"))},0) end
  if step.midi then check(r.SetTrackSendInfo_Value(src,0,step.idx,"I_MIDIFLAGS",0),"SEND_MAPPING_FAILED") end
  if step.volume~=1 then
    check(r.SetTrackSendInfo_Value(src,0,step.idx,"D_VOL",step.volume),"SEND_LEVEL_FAILED")
  end
  local ok,item=existingMatches(src,t,step.idx,step.from,step.to,step.volume,step.mode,step.midi)
  check(ok,"SEND_READBACK_FAILED")
  return {op="routing.add_send",source_ref=step.src.actual,destination_ref=o.actual,
    destination_channel_count=number(t,"I_NCHAN"),send=item,detector_input="not_checked"}
end
local function reverse(step)
  if step.kind=="remove" then return false end
  if step.kind=="tempo" then return tempoIO.restore(step,setClock) end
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
    local function restored(value,row)
      if step.enumBefore then return row.writable_enum and row.display==step.enumBefore end
      return fxEqual(value,step.before)
    end
    local now,row=fxValue(step,true)
    if restored(now,row) then return true end
    if now~=step.observed then return false end
    return setFx(step,step.before) and restored(fxValue(step,true))
  elseif step.kind=="main" then
    local now=number(t,"B_MAINSEND")
    return now==step.before or (now==step.after and r.SetMediaTrackInfo_Value(t,"B_MAINSEND",step.before)
      and number(t,"B_MAINSEND")==step.before)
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
    if not o.removed then
      local t=live(o)
      if o.n then check(number(t,"I_NCHAN")==o.n,"CHANNEL_READBACK_FAILED") end
    end
  end
  -- REAPER may reorder earlier sends when another destination is added.
  -- Resolve by peer and mapping, then publish the final index and actual levels.
  for i,step in ipairs(steps) do
    if step.kind=="main" then
      check(number(step.dst.t,"B_MAINSEND")==step.after,"MAIN_SEND_READBACK_FAILED")
    elseif step.kind=="gain" then
      check(number(step.dst.t,"D_VOL")==step.observed,"GAIN_READBACK_FAILED")
    elseif step.node then
      verified[i]=verifyFx(step)
    elseif step.kind=="send" then
      local src,dst=step.src.t,step.dst.t
      local _,idx,n=reader.sendError(src,dst,{srcChan=step.from-1,dstChan=step.to-1,number=number})
      check(n==1,"SEND_IDENTITY_CHANGED")
      local matches,actual=existingMatches(src,dst,idx,step.from,step.to,step.volume,step.mode,step.midi)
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
-- A channel expansion belongs to its send. Folder balancing belongs to
-- track creation. Retain the physical journal for recovery diagnostics.
local touched,operations={},0
for _,step in ipairs(ok and steps or journal) do
  if step.operation and not touched[step.operation] then
    touched[step.operation]=true
    operations=operations+1
  end
end
result.operations_requested=#a-first+1
result.writes_performed=operations
result.write_steps=#journal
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
