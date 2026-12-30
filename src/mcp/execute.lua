-- A fixed, short main-thread transaction. The journal only owns objects
-- positively identified as ours. No global undo and no defer inside the block.
local title="MARINE MCP - "..(#a-first+1).." operation(s)"
local journal,verified,mapping={},array(),{}
local uncertain=false
local undoEntry
-- One cursor for the block. It is required before the first fader or
-- existing-send movement, optional when describing a failed recovery.
local function captureUndoEntry(required)
  if not renderCopy and not undoEntry and requiresGainHistory() then
    local ok,pos=pcall(r.Undo_GetCurEntry,proj)
    if ok and type(pos)=="number" and pos>=0 and pos%1==0 then undoEntry=pos end
    check(undoEntry or not required,"UNDO_UNAVAILABLE")
  end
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
local fxEdit={}
function fxEdit.display(step,row)
  if step.display then
    local v,u=numericDisplay(row.display)
    local want,unit=numericDisplay(step.display)
    check(want==v and unit==u,"DISPLAY_READBACK_FAILED")
  end
end
function fxEdit.guard(step,skipped)
  local before,row=fxValue(step)
  -- Precision tolerance belongs to the requested target, not ownership.
  check(before==step.before,"PLAN_CHANGED")
  if step.enumMap or (row and row.discrete) then
    check(step.enumMap and row.display==step.enumBefore and row.options and
      table.concat(row.options,"\n")==step.enumMap,"PLAN_CHANGED")
  end
  if skipped then fxEdit.display(step,row) end
end
function fxEdit.target(step,idx)
  local o=step.dst
  local n=currentFx(o,step.node or step.added)
  check(not idx or n.idx==idx,"STALE_FX")
  protect(o.t)
  return n
end
function fxEdit.write(step,restore)
  local t,n=step.dst.t,fxEdit.target(step)
  local function setFx(s,value)
    if s.kind=="bypass" then return writer.fxEnabled(t,n.idx,not value) end
    return setFxParam(s,n,s.k,value)
  end
  if restore then return setFx(step,step.before) end
  remember(step)
  local ok=setFx(step,step.after)
  check(ok,"FX_WRITE_FAILED")
end
function fxEdit.verify(step,acquire)
  local actual,row,n=fxValue(step,true)
  -- An ACK alone cannot turn somebody else's first readback into ours.
  if acquire and fxEqual(actual,step.after) then step.observed=actual end
  if not acquire and step.observed~=nil then check(actual==step.observed,"FX_READBACK_FAILED") end
  if step.enumAfter then
    check(row.writable_enum and row.display==step.enumAfter,"DISPLAY_READBACK_FAILED")
  else check(fxEqual(actual,step.after),"FX_READBACK_FAILED") end
  fxEdit.display(step,row)
  local meta=fxInfo(step.dst.t,n)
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
  step.dst.appended=(step.dst.appended or 0)+1
  return {op="fx.add",track_ref=step.dst.actual,plugin=step.plugin,
          plugin_ref=step.entry and step.entry.row.plugin_ref,
          fx_ref=step.dst.actual.."_fx_"..step.guid:gsub("[{}%-]","")}
end
-- Fresh GUIDs cannot match across projects. Bind the actual source timing,
-- take settings and complete event stream, including the source end marker.
local function takeImage(step,raw)
  local hash=noteIO.fnv(step.sourceTiming,step.initialValues..string.pack("d",step.playback))
  return string.format("%016x",noteIO.fnv(hash,raw))
end
local function fillMidi(take,step,verify)
  -- A replacement must use the exact destination prepared for this
  -- write. Only a newly created source first becomes available here.
  local raw,packet=step.raw,step.expected
  if step.creating then
    raw=noteIO.read(take)
    -- A newly returned source must still contain only its own end marker.
    -- Never treat another writer's initial notes as replaceable input.
    check(#raw==12,"ITEM_CHANGED")
    local ticks,flags,msg=string.unpack("i4Bs4",raw)
    check(ticks>0 and flags==0 and msg==string.char(176,123,0),"ITEM_CHANGED")
    local endPos=r.MIDI_GetPPQPosFromProjQN(take,step.qn+step.lengthTicks/960)
    if math.abs(ticks-endPos)>.50001 then
      -- REAPER can make a sixteenth-note source for a shorter visible
      -- item. Require both the measured source length and its own PPQ map.
      local length,qn=r.GetMediaSourceLength(r.GetMediaItemTake_Source(take))
      check(qn and ticks>endPos and length==.25 and
        math.abs(ticks-r.MIDI_GetPPQPosFromProjQN(take,step.qn+length))<1e-5,"ITEM_CHANGED")
    end
    step.expected=raw
    packet,step.sourceTiming=midiPacket(take,step,raw)
  end
  check(packet and raw,"PLAN_CHANGED")
  local expectedNotes={}
  for _,n in ipairs(step.notes) do
    expectedNotes[table.concat({n.a,n.b,n.ch,n.pitch,n.vel},",")]=true
  end
  -- Timing conversion may be expensive. A newly created take is still
  -- editable during those host calls, even if the event bytes did not move.
  if step.creating then
    if step.area then
      areaGuard.verify(true)
      live(step.dst)
    end
    pools=nil
    verify(step)
    if scope then
      local empty=takeImage(step,raw)
      if renderCopy then step.emptyImage=empty
      else check(step.emptyImage==empty,"MIDI_AUDITION_CHANGED") end
    end
  end
  check(noteIO.read(take)==raw,"ITEM_CHANGED")
  step.rawWritten=r.MIDI_SetAllEvts(take,packet)
  check(step.rawWritten,"MIDI_INSERT_FAILED")
  step.expected=packet
  check(noteIO.read(take)==step.expected,"MIDI_READBACK_FAILED")
  local ok,count=r.MIDI_CountEvts(take)
  check(ok and count==#step.notes,"MIDI_READBACK_FAILED")
  for i=0,count-1 do
    local found,selected,mute,a,b,ch,p,v=r.MIDI_GetNote(take,i)
    check(found and selected==false and mute==false and math.tointeger(a) and math.tointeger(b)
      and math.tointeger(ch) and math.tointeger(p) and math.tointeger(v),"MIDI_READBACK_FAILED")
    local key=string.format("%d,%d,%d,%d,%d",a,b,ch,p,v)
    check(expectedNotes[key],"MIDI_READBACK_FAILED")
    expectedNotes[key]=nil
  end
end
local function setMidiOptions(take,step,verify)
  if step.pitch then
    step.pitched=r.SetMediaItemTakeInfo_Value(take,"D_PITCH",step.pitch)
    check(step.pitched,"TRANSPOSE_FAILED")
    if step.creating then step.playback=step.pitch end
    check(r.GetMediaItemTakeInfo_Value(take,"D_PITCH")==step.pitch,"TRANSPOSE_FAILED")
    if step.cc then
      -- The pitch setter can hand over the take, including to a new
      -- non-active pool peer.
      pools=nil
      verify(step)
    end
  end
  if not step.cc then return end
  local info=itemInfo(r.GetMediaItemTake_Item(take))
  if step.before then
    check(noteIO.read(take)==step.raw,"ITEM_CHANGED")
    step.rawWritten=r.MIDI_SetAllEvts(take,step.expected)
    check(step.rawWritten,"CC_WRITE_FAILED")
    check(noteIO.read(take)==step.expected,"CC_READBACK_FAILED")
  elseif not step.bends then
    -- All new controllers, including their square flags, belong to one
    -- write. REAPER still determines the order at shared note boundaries.
    local packet=noteIO.controllers(take,step.qn,step.expected,step.cc)
    r.MIDI_DisableSort(take)
    local ok,written=pcall(function()
      pools=nil
      verify(step)
      return r.MIDI_SetAllEvts(take,packet)
    end)
    r.MIDI_Sort(take)
    if not ok then error(written,0) end
    check(written,"CC_WRITE_FAILED")
  end
  local found={}
  eachCC(take,info,function(e)
    local key=(e.tick*16+e.channel-1)*128+e.controller
    found[key]=found[key] and -1 or e.value
  end)
  for _,e in ipairs(step.cc) do
    check(found[(e.tick*16+e.channel-1)*128+e.controller]==e.value,"CC_READBACK_FAILED")
  end
end
-- Before a new clip has a final version, its original item/take settings
-- still belong to the host. Compare them throughout insertion, including
-- failure paths. The packed stream, pitch, loop and name are checked directly.
local function creationSettings(it)
  local version,s=itemVersion(it)
  local header,source=s:match("^(.-\n%s*POOLEDEVTS [^\n]+)(.*)$")
  check(header,"MIDI_UNAVAILABLE")
  if header:find("\n%s*<SOURCE MIDI%s") then
    -- A linear bend adds this row immediately after its three event
    -- bytes. Its exact shape and placement are verified in the raw stream.
    source=source:gsub("(\n[ \t]*E %d+ e%x %x%x %x%x)\n[ \t]*ENV 1 0 0%f[\r\n]","%1")
    header=header..source:gsub("\n[ \t]*E [^\n]*","")
  end
  return header:gsub("\n[ \t]*SEL [^\n]*",""):gsub("\n[ \t]*NAME [^\n]*","",1)
    :gsub("\n[ \t]*LOOP [^\n]*","",1):gsub("(\n[ \t]*PLAYRATE %S+ %S+ )%S+","%1",1),version
end
-- These live values can change independently of a serialized state chunk.
-- Capture the actual defaults, including the take's gain and pan.
local function creationValues(it,take)
  local function get(key) return r.GetMediaItemInfo_Value(it,key) end
  local volume,mute,snap=get("D_VOL"),get("B_MUTE"),get("D_SNAPOFFSET")
  local fadeIn,fadeOut=get("D_FADEINLEN"),get("D_FADEOUTLEN")
  local autoIn,autoOut=get("D_FADEINLEN_AUTO"),get("D_FADEOUTLEN_AUTO")
  local gain,pan=r.GetMediaItemTakeInfo_Value(take,"D_VOL"),r.GetMediaItemTakeInfo_Value(take,"D_PAN")
  local channel=r.GetMediaItemTakeInfo_Value(take,"I_CHANMODE")
  local values=string.pack("dddddddddddd",get("D_POSITION"),get("D_LENGTH"),
    volume,mute,snap,fadeIn,fadeOut,autoIn,autoOut,gain,pan,channel)
  -- A fresh item on a fixed-lane track can play a different lane in the
  -- disposable project. Its GUID is local, but its audible lane must match.
  local tr=r.GetMediaItemTrack(it)
  if r.GetMediaTrackInfo_Value(tr,"I_FREEMODE")==2 then
    values=values..string.pack("ddd",r.GetMediaTrackInfo_Value(tr,"I_NUMFIXEDLANES"),
      get("I_FIXEDLANE"),get("C_LANEPLAYS"))
  end
  -- Non-neutral first observations may be valid defaults or a handover
  -- before the create call returned. Keep them in either case on failure.
  return values,volume==1 and mute==0 and gain==1 and pan==0 and channel==0 and snap==0
    and fadeIn==0 and fadeOut==0 and autoIn<=0 and autoOut<=0
end
-- A pending field must still be the original value. Once written, even a
-- return to the old value can indicate a handover during a compound edit.
local function editSettings(step)
  for _,f in ipairs(step.fields) do
    local expected=f.written and f.value or f.old
    check(math.abs(r.GetMediaItemInfo_Value(step.it,f.key)-expected)<1e-8,"ITEM_READBACK_FAILED")
  end
  if step.name then
    local named,name=r.GetSetMediaItemTakeInfo_String(step.take,"P_NAME","",false)
    check(named and name==(step.named and step.name or step.before.name),"ITEM_READBACK_FAILED")
  end
  if step.pitch then
    local value=r.GetMediaItemTakeInfo_Value(step.take,"D_PITCH")
    check(value==(step.pitched and step.pitch or step.before.transpose_semitones),"TRANSPOSE_FAILED")
  end
end
local function midiOwner(step)
  local it,take=step.it or step.item,step.take
  if step.item then check(valid(step.dst),"STALE_TARGET") end
  check(r.ValidatePtr2(proj,it,"MediaItem*") and r.GetMediaItemTrack(it)==step.dst.t
    and itemRef(it)==step.itemId and r.CountTakes(it)==1 and r.GetActiveTake(it)==take
    and r.GetMediaItemInfo_Value(it,"C_LOCK")&1==0 and r.GetMediaItemInfo_Value(it,"I_GROUPID")==0
    and r.TakeIsMIDI(take),"ITEM_CHANGED")
  local ok,guid=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
  check(ok and guid==step.takeGuid,"ITEM_CHANGED")
  if step.pool then
    local loop=step.creating and step.creating.loop or 0
    check(r.GetMediaItemInfo_Value(it,"B_LOOPSRC")==loop and checkMidiSource(it,take)==step.pool,"ITEM_CHANGED")
  end
  if step.post then check(itemVersion(it)==step.post,"ITEM_CHANGED") end
  if step.before then editSettings(step) end
  if step.guarded then
    check(r.GetMediaItemInfo_Value(it,"D_POSITION")*1000==step.before.start_ms and
      r.GetMediaItemInfo_Value(it,"D_LENGTH")*1000==step.before.length_ms,"ITEM_CHANGED")
  end
  if step.checkTiming then step.checkTiming() end
  if step.item then protect(step.dst.t) end
end
-- Recheck the result of the previous setter before the next one, including
-- while unwinding a partially completed edit. Metadata alone has no pool.
local function checkEditStage(step,raw)
  if step.pool then pools=nil end
  midiOwner(step)
  if raw then check(noteIO.read(step.take)==raw,"CC_READBACK_FAILED") end
end
local function verifyMidi(step)
  midiOwner(step)
  check(r.GetMediaItemTakeInfo_Value(step.take,"D_PITCH")==step.playback,"TRANSPOSE_FAILED")
  if step.pool then
    -- A mixed source may differ in its notes even when it also carries CC.
    check(noteIO.read(step.take)==step.expected,step.item and scope and "MIDI_AUDITION_CHANGED"
      or step.cc and "CC_READBACK_FAILED" or "MIDI_READBACK_FAILED")
  end
  if step.initialValues then
    local ok,name=r.GetSetMediaItemTakeInfo_String(step.take,"P_NAME","",false)
    check(ok and name==(step.creating and step.creating.name or step.name)
      and creationValues(step.item,step.take)==step.initialValues,"ITEM_READBACK_FAILED")
    if step.creating then
      local settings,version=creationSettings(step.item)
      check(settings==step.creating.settings,"ITEM_READBACK_FAILED")
      return version
    end
  end
end
-- A clip is created in stages. Its empty item, take and attached source can
-- each survive a failed setter. Only advance the journal after reading back
-- the one expected change and checking all the fields that were left alone.
function audioEdit.ownClip(step,field,value)
  local it,c=step.item,step.clip
  check(c and r.EnumProjects(-1,"")==proj,"PROJECT_CHANGED")
  protect(nil)
  local take=c.take
  check(r.ValidatePtr2(proj,it,"MediaItem*") and r.GetMediaItemTrack(it)==live(step.dst)
    and itemRef(it)==c.id and r.CountTakes(it)==(take and 1 or 0) and r.GetActiveTake(it)==take
    and r.GetMediaItemInfo_Value(it,"C_LOCK")&1==0 and r.GetMediaItemInfo_Value(it,"I_GROUPID")==0,
    "ITEM_CHANGED")
  if take then
    check(r.ValidatePtr2(proj,take,"MediaItem_Take*") and not r.TakeIsMIDI(take)
      and r.GetTakeNumStretchMarkers(take)==0,"ITEM_CHANGED")
    local ok,guid=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
    check(ok and guid==c.guid,"ITEM_CHANGED")
    local source=r.GetMediaItemTake_Source(take)
    check(source and source==(c.source or c.empty),"ITEM_CHANGED")
    if not c.source then
      check(r.GetMediaSourceType(source,"")=="EMPTY" and r.GetMediaSourceFileName(source,"")==""
        and not r.GetMediaSourceParent(source),"ITEM_CHANGED")
    end
  end
  local file=c.source and audioEdit.clipSource(step,c.source)
  local now=audioEdit.facts(it,take)
  if field=="item" then
    check(now.D_POSITION==0 and now.D_LENGTH==0 and now.D_VOL==1 and now.B_MUTE==0 and now.D_SNAPOFFSET==0,
      "ITEM_CHANGED")
  elseif field=="take" then
    check(now.name=="" and now["take.D_STARTOFFS"]==0 and now["take.D_PLAYRATE"]==1 and now["take.D_PITCH"]==0
      and now["take.D_VOL"]==1 and now["take.D_PAN"]==0 and now["take.I_CHANMODE"]==0,"ITEM_CHANGED")
  elseif field=="source" then
    -- Some decoders supply a take name when the empty take acquires a source.
    if now.name==step.name then field,value="name",step.name end
  end
  for key,before in pairs(c.facts) do
    if key==field then
      check(now[key]==value or ((key=="D_POSITION" or key=="D_LENGTH") and
        math.abs(now[key]-value)<1e-7),"ITEM_READBACK_FAILED")
    else check(now[key]==before,"ITEM_CHANGED") end
  end
  local version,chunk=itemVersion(it)
  if c.empty then check(r.GetMediaItemTake_Source(take)==c.empty,"ITEM_CHANGED") end
  if field then
    if c.source then
      -- Retain settings not exposed by the live fields during compound writes.
      local settings=chunk:gsub("\n[ \t]*([A-Z]+) [^\n]*",function(key)
        if key=="SEL" or key=="POSITION" or key=="LENGTH" or key=="LOOP" or
           key=="FADEIN" or key=="FADEOUT" or key=="NAME" then return "" end
      end)
      check(not c.settings or c.settings==settings,"ITEM_CHANGED")
      c.settings=settings
    end
    c.version,c.facts=version,now
  else
    check(version==c.version,"ITEM_CHANGED")
  end
  return file
end
function audioEdit.insertClip(step)
  local it=step.item
  local c={id=itemRef(it),facts={}}
  step.clip=c
  audioEdit.ownClip(step,"item")
  local take=r.AddTakeToMediaItem(it)
  check(take and r.ValidatePtr2(proj,take,"MediaItem_Take*"),"TAKE_FAILED")
  local empty=r.GetMediaItemTake_Source(take)
  local ok,guid=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
  check(ok and guid and guid~="","TAKE_FAILED")
  -- REAPER supplies a real EMPTY source. Pin this take's placeholder until
  -- attachment, including while unwinding a decoder or setter failure.
  c.take,c.guid,c.empty=take,guid,empty
  audioEdit.ownClip(step,"take")
  local src=r.PCM_Source_CreateFromFile(step.media.path)
  check(src,"SOURCE_UNAVAILABLE")
  local ready,err=pcall(function()
    audioEdit.clipSource(step,src)
    if step.area then areaGuard.verify(true) end
    audioEdit.ownClip(step)
  end)
  if not ready then r.PCM_Source_Destroy(src);error(err,0) end
  if not r.SetMediaItemTake_Source(take,src) or r.GetMediaItemTake_Source(take)==c.empty then
    -- Only release a decoder that demonstrably never became the take source.
    if pcall(audioEdit.ownClip,step) then r.PCM_Source_Destroy(src) end
    check(false,"SOURCE_ATTACH_FAILED")
  end
  c.source,c.empty=src,nil
  audioEdit.ownClip(step,"source")
  local function set(key,value)
    if c.facts[key]==value then return end
    check(r.SetMediaItemInfo_Value(it,key,value),"ITEM_WRITE_FAILED")
    audioEdit.ownClip(step,key,value)
  end
  set("D_POSITION",step.start)
  set("D_LENGTH",step.length)
  set("D_FADEINLEN",0)
  set("D_FADEOUTLEN",0)
  set("B_LOOPSRC",0)
  if c.facts.name~=step.name then
    check(r.GetSetMediaItemTakeInfo_String(take,"P_NAME",step.name,true),"ITEM_WRITE_FAILED")
    audioEdit.ownClip(step,"name",step.name)
  end
  r.UpdateItemInProject(it)
  local file=audioEdit.ownClip(step)
  return {op="item.insert_audio",track_ref=step.dst.actual,area_ref=step.area and step.area.area_ref,
    item_ref=c.id,item_version=c.version,
    file=file,sha256=step.media.public.sha256,name=c.facts.name,start_seconds=c.facts.D_POSITION,
    length_seconds=c.facts.D_LENGTH}
end
local function insertClip(t,step)
  -- Resolve the area map before the final vacancy and permissions checks.
  if step.area and step.checkProject then step.checkProject() end
  local count=r.CountTrackMediaItems(t)
  local existing={}
  if not step.notes or scope or step.area then
    clipSpace(step.dst,step.start,step.start+step.length,nil,true,step.area)
    for i=0,count-1 do existing[r.GetTrackMediaItem(t,i)]=true end
  end
  if step.notes then
    if step.checkProject and not step.area then step.checkProject() end
    if scope then check(newMidiGrid()==newTakes.grid,"MIDI_AUDITION_CHANGED") end
    live(step.dst)
    uncertain=true
    step.item=r.CreateNewMIDIItemInProj(t,step.start,step.start+step.length,false)
  else
    if step.area then live(step.dst) end
    uncertain=true
    step.item=r.AddMediaItemToTrack(t)
  end
  local it=step.item
  check(not existing[it],"ITEM_INSERT_FAILED")
  if r.CountTrackMediaItems(t)==count then uncertain=false end
  check(it and r.CountTrackMediaItems(t)==count+1 and r.GetMediaItemTrack(it)==t,"ITEM_INSERT_FAILED")
  remember(step)
  uncertain=false
  local take
  if step.notes then
    take=r.GetActiveTake(it)
    check(take and r.TakeIsMIDI(take),"MIDI_INSERT_FAILED")
    step.take,step.itemId=take,itemRef(it)
    local ok,guid=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
    check(ok and guid~="","MIDI_UNAVAILABLE")
    step.takeGuid=guid
    step.playback=r.GetMediaItemTakeInfo_Value(take,"D_PITCH")
    pools=nil
    step.pool=checkMidiSource(it,take)
    local named,initial=r.GetSetMediaItemTakeInfo_String(take,"P_NAME","",false)
    check(named and initial=="" and math.abs(r.GetMediaItemInfo_Value(it,"D_POSITION")-step.start)<1e-7
      and math.abs(r.GetMediaItemInfo_Value(it,"D_LENGTH")-step.length)<1e-7,"ITEM_CHANGED")
    step.initialValues,step.neutral=creationValues(it,take)
    step.neutral=step.neutral and step.playback==0
    step.creating={settings=creationSettings(it),name=initial,loop=r.GetMediaItemInfo_Value(it,"B_LOOPSRC")}
    midiOwner(step)
    fillMidi(take,step,verifyMidi)
    -- The note setter may have pooled this source with an item on another
    -- track. Stop before touching pitch or disabling sort for a CC write.
    if step.pitch or step.cc and not step.bends then pools=nil end
    verifyMidi(step)
    if step.pitch or step.cc then
      setMidiOptions(take,step,verifyMidi)
      if step.cc and not step.bends then step.expected=noteIO.insertedCC(take,step.qn,step.expected,step.cc) end
      verifyMidi(step)
    end
  else return audioEdit.insertClip(step) end
  check(r.SetMediaItemInfo_Value(it,"B_LOOPSRC",0),"ITEM_WRITE_FAILED")
  if step.creating then
    step.creating.loop=0
    verifyMidi(step)
  end
  check(r.GetSetMediaItemTakeInfo_String(take,"P_NAME",step.name,true),"ITEM_WRITE_FAILED")
  if step.creating then step.creating.name=step.name end
  local ok,name=r.GetSetMediaItemTakeInfo_String(take,"P_NAME","",false)
  check(ok and name==step.name and math.abs(r.GetMediaItemInfo_Value(it,"D_POSITION")-step.start)<1e-7
    and math.abs(r.GetMediaItemInfo_Value(it,"D_LENGTH")-step.length)<1e-7,"ITEM_READBACK_FAILED")
  if step.notes then
    step.post=verifyMidi(step)
    step.creating=nil
  end
  r.UpdateItemInProject(it)
  if step.notes then verifyMidi(step) end
  if scope then
    local image=takeImage(step,step.expected)
    if renderCopy then
      renderCopy.takes=(renderCopy.takes or "")..step.emptyImage..image
    else
      check(step.heard==image,"MIDI_AUDITION_CHANGED")
    end
  end
  return {op="item.insert_midi",track_ref=step.dst.actual,area_ref=step.area and step.area.area_ref,
          item_ref=itemRef(it),item_version=itemVersion(it),name=name,start_seconds=step.start,length_seconds=step.length,
          note_count=step.notes and #step.notes,transpose_semitones=step.pitch,cc_changes=step.cc and #step.cc,
          bends_inserted=step.bends and #step.bends,event_summary=step.counts and step.counts.event_summary,
          timing_example=step.example}
end
function audioEdit.check(step,bounds)
  local it,take,audio=step.it,step.take,step.audio
  check(r.EnumProjects(-1,"")==proj,"PROJECT_CHANGED")
  protect(nil)
  check(r.ValidatePtr2(proj,it,"MediaItem*") and r.GetMediaItemTrack(it)==live(step.dst)
    and itemRef(it)==step.before.item_ref and r.CountTakes(it)==1 and r.GetActiveTake(it)==take
    and r.GetMediaItemInfo_Value(it,"C_LOCK")&1==0 and r.GetMediaItemInfo_Value(it,"I_GROUPID")==0
    and r.GetTakeNumStretchMarkers(take)==step.before.stretch_markers
    and not r.TakeIsMIDI(take) and r.GetMediaItemTake_Source(take)==audio.source,"ITEM_CHANGED")
  if audio.proof then
    check(audioEdit.source(step)==audio.proof,"SOURCE_CHANGED")
    if bounds then clipSpace(step.dst,audio.start,audio.finish,it,true) end
  end
  local ok,guid=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
  check(ok and guid==audio.guid and (not step.post or step.post==itemVersion(it)),"ITEM_CHANGED")
  local actual=audioEdit.facts(it,take)
  for _,f in ipairs(step.fields) do
    if f.written then
      local key=f.isTake and "take."..f.key or f.key
      if not f.observed and actual[key]==f.old then
        -- A reported success with no effect owns no value to undo.
        f.written=false
        check(false,"ITEM_READBACK_FAILED")
      end
      check(math.abs(actual[key]-f.value)<1e-8 and (not f.observed or actual[key]==f.observed),"ITEM_READBACK_FAILED")
      f.observed=actual[key]
      actual[key]=nil
    end
  end
  if step.named then
    if not step.nameObserved and actual.name==audio.facts.name then
      step.named=false
      check(false,"ITEM_READBACK_FAILED")
    end
    check(actual.name==step.name,"ITEM_READBACK_FAILED")
    step.nameObserved=true
    actual.name=nil
  end
  for k,v in pairs(actual) do check(v==audio.facts[k],"ITEM_CHANGED") end
end
function audioEdit.writeField(step,f,value)
  if f.isTake then return r.SetMediaItemTakeInfo_Value(step.take,f.key,value) end
  return r.SetMediaItemInfo_Value(step.it,f.key,value)
end
local function editItem(step)
  local it,take=step.it,step.take
  if step.audio then audioEdit.check(step,true) end
  if step.takeGuid then
    step.itemId=step.before.item_ref
    step.playback=step.pitch or step.before.transpose_semitones
    midiOwner(step)
    check(step.guarded or not step.raw or noteIO.read(take)==step.raw,"ITEM_CHANGED")
  end
  check(itemVersion(it)==step.before.item_version,"ITEM_CHANGED")
  if step.counts then
    protect(step.dst.t)
    checkSelection()
    -- Even a protection/selection read can expose a newer event stream
    -- while a serialized item chunk still describes the authorized one.
    if step.guarded then check(noteIO.read(take)==step.raw,"ITEM_CHANGED") end
  end
  remember(step)
  if step.notes then
    fillMidi(take,step)
  elseif step.counts then
    step.rawWritten=r.MIDI_SetAllEvts(take,step.expected)
    check(step.rawWritten,"MIDI_WRITE_FAILED")
    check(noteIO.read(take)==step.expected,"MIDI_READBACK_FAILED")
  else
    setMidiOptions(take,step,midiOwner)
    for _,f in ipairs(step.fields) do
      if step.takeGuid then checkEditStage(step,step.expected) end
      f.written=audioEdit.writeField(step,f,f.value)
      check(f.written,"ITEM_WRITE_FAILED")
      if step.audio then audioEdit.check(step)
      else check(math.abs(r.GetMediaItemInfo_Value(it,f.key)-f.value)<1e-8,"ITEM_WRITE_FAILED") end
    end
    if step.name then
      if step.takeGuid then checkEditStage(step,step.expected) end
      step.named=r.GetSetMediaItemTakeInfo_String(take,"P_NAME",step.name,true)
      check(step.named,"ITEM_WRITE_FAILED")
      if step.audio then audioEdit.check(step) end
    end
  end
  -- A refresh may expose a later edit. Never adopt its result as our own
  -- version, including when a redundant CC was filtered out at planning.
  if step.takeGuid or step.audio then step.post=itemVersion(it) end
  r.UpdateItemInProject(it)
  local row=itemInfo(it)
  if step.audio then audioEdit.check(step) end
  check(not step.name or step.name==row.name,"ITEM_READBACK_FAILED")
  if step.takeGuid then
    verifyMidi(step)
    check(row.note_count==(step.noteCount or step.notes and #step.notes or step.before.note_count)
      and row.transpose_semitones==(step.pitch or step.before.transpose_semitones),"MIDI_READBACK_FAILED")
  end
  row.cc_changes=step.cc and #step.cc
  row.op=step.notes and "item.replace_midi" or step.counts and
    (step.counts.bends_updated and "item.edit_pitch_bend" or "item.edit_notes") or "item.edit"
  if step.counts then for k,v in pairs(step.counts) do row[k]=v end end
  return row
end
local function revertItem(step)
  local it,take=step.it,step.take
  if not r.ValidatePtr2(proj,it,"MediaItem*") or r.GetActiveTake(it)~=take then return false end
  if step.audio then
    audioEdit.check(step)
    local initial=step.audio.facts
    if step.audio.proof and (initial.D_POSITION~=step.audio.start or
        math.abs(initial.D_LENGTH-(step.audio.finish-step.audio.start))>1e-10) then
      clipSpace(step.dst,initial.D_POSITION,initial.D_POSITION+initial.D_LENGTH,it,true)
    end
    step.post=nil
  end
  if step.takeGuid then
    midiOwner(step)
    local current=step.raw and noteIO.read(take)
    -- Identical bytes alone do not establish who wrote them. A rejected
    -- or interrupted setter can only vouch for the original event stream.
    if current~=(step.rawWritten and step.expected or step.raw) then return false end
    -- The saved post-edit version only describes the first rollback stage.
    step.post=nil
    if current~=step.raw then
      -- The original permission can change while a later step is failing.
      -- A readback of unchanged bytes above needs no recovery write.
      protect(step.dst.t)
      if not r.MIDI_SetAllEvts(take,step.raw) then return false end
    end
  end
  if step.pitch and step.pitched then
    checkEditStage(step,step.raw)
    if not r.SetMediaItemTakeInfo_Value(take,"D_PITCH",step.before.transpose_semitones) then return false end
    step.pitched=false
  end
  if step.name and (not (step.takeGuid or step.audio) or step.named) then
    if step.takeGuid then checkEditStage(step,step.raw) end
    if not r.GetSetMediaItemTakeInfo_String(take,"P_NAME",step.before.name,true) then return false end
    step.named=false
    if step.audio then audioEdit.check(step) end
  end
  for i=#step.fields,1,-1 do
    local f=step.fields[i]
    if not (step.takeGuid or step.audio) or f.written then
      if step.takeGuid then checkEditStage(step,step.raw) end
      if not audioEdit.writeField(step,f,f.old) then return false end
      f.written=false
      if step.audio then audioEdit.check(step) end
    end
  end
  r.UpdateItemInProject(it)
  if step.audio then audioEdit.check(step) end
  if step.takeGuid then
    if step.pool then pools=nil end
    midiOwner(step)
  end
  return itemVersion(it)==step.before.item_version and (not step.raw or noteIO.read(take)==step.raw)
    and (not step.pitch or r.GetMediaItemTakeInfo_Value(take,"D_PITCH")==step.before.transpose_semitones)
end
local function sendEnds(step)
  local src,dst=live(step.src),live(step.dst)
  check(number(src,"I_NCHAN")>=step.from+1 and number(dst,"I_NCHAN")>=step.to+1,"PLAN_CHANGED")
  return src,dst
end
local function locateSend(step)
  local src,dst=sendEnds(step)
  local reason,idx,n=reader.sendError(src,dst,{srcChan=step.from-1,dstChan=step.to-1,
                                               number=number,exactStereo=step.kind=="sendlevel"})
  check(reason~="FEEDBACK BLOCKED","FEEDBACK_BLOCKED")
  check(n==1,"SEND_IDENTITY_CHANGED")
  local values=existingSend(step.src,step.dst,idx,step.from,step.to,step.kind=="sendlevel")
  check(values.id==step.id,"SEND_IDENTITY_CHANGED")
  return idx,values.D_VOL
end
local function verifySend(step)
  local idx,level=locateSend(step)
  check(level==step.observed,"SEND_READBACK_FAILED")
  if step.kind=="sendlevel" then
    local item,actual=route(step.src.t,0,idx)
    check(actual==level,"SEND_READBACK_FAILED")
    return item
  end
  local ok,item=existingMatches(step.src.t,step.dst.t,idx,step.from,step.to,step.volume,step.mode,step.midi)
  check(ok,"SEND_READBACK_FAILED")
  return item
end
local function mainPath(o,t,enabled)
  -- B_MAINSEND alone does not identify the output. Moving the child can
  -- retarget the same switch to another folder or to the master.
  local id,parent=o.row.parent_ref,r.GetParentTrack(t)
  check((not id and not parent) or (id and parent and known[id]==parent
    and r.ValidatePtr2(proj,parent,"MediaTrack*") and ref(parent)==id),"PLAN_CHANGED")
  return enabled~=1 or not parent or not reader.feedbackPath(t,parent,number)
end
local function verifyMain(step)
  local t=live(step.dst)
  check(number(t,"B_MAINSEND")==step.after,"MAIN_SEND_READBACK_FAILED")
  check(mainPath(step.dst,t,step.after),"FEEDBACK_BLOCKED")
end
-- These strip settings are never changed by a planned operation on a new
-- track. Gain, name, channels and routing have their own journal entries.
local stripFields={"D_PAN","D_WIDTH","I_PANMODE","B_MUTE","I_SOLO","B_PHASE","I_FXEN",
                   "I_RECARM","I_AUTOMODE","B_SHOWINTCP","B_SHOWINMIXER"}
local function sameStrip(t,step)
  for i,key in ipairs(stripFields) do
    if number(t,key)~=step.strip[i] then return false end
  end
  return true
end
local function confirmColor(t,step,want)
  local actual=r.GetTrackColor(t)
  if actual~=want then
    -- A refused write can leave the observed default intact. Any other
    -- color is unacknowledged and must not be adopted during cleanup.
    if actual~=step.color then step.dst.takenOver=true end
    check(false,"COLOR_READBACK_FAILED")
  end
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
    o.createIndex=result.failed_step
    step.color=r.GetTrackColor(t)
    check(type(step.color)=="number" and step.color>=0,"COLOR_READBACK_FAILED")
    o.currentName=rawName(t)
    step.volume,step.strip=number(t,"D_VOL"),{}
    for i,key in ipairs(stripFields) do step.strip[i]=number(t,key) end
    check(not r.GetParentTrack(t) and number(t,"I_NCHAN")==2 and number(t,"B_MAINSEND")==1
      and number(t,"I_FOLDERDEPTH")==0,"UNEXPECTED_TRACK_DEFAULTS")
    if o.gain then
      check(gainLevel(t)==step.volume,"PLAN_CHANGED")
      resolveGain(o.gain,step.volume)
    end
    setName(o,step.name)
    if o.rgb then
      local x=tonumber(o.rgb,16)
      local color=r.ColorToNative(x>>16,(x>>8)&255,x&255)|0x1000000
      confirmColor(t,step,step.color)
      local ok=r.SetTrackColor(t,color)
      confirmColor(t,step,color)
      check(ok~=false,"COLOR_READBACK_FAILED")
      step.color=color
    end
    mapping[o.id]=o.actual
    return {op="track.create",track_ref=o.actual,local_ref=o.id,name=rawName(t),channels=2,
            color_rgb=o.rgb,parent_ref=o.folder and o.folder.actual or nil}
  end
  local t=live(o)
  if step.kind=="envelope" then
    envIO.guard(step)
    remember(step)
    return envIO.write(step)
  end
  if step.kind=="edit" then return editItem(step) end
  if step.kind=="clip" then return insertClip(t,step) end
  if step.kind=="preset" or step.kind=="copy" then
    live(step.src)
    return tones.apply(step,remember)
  end
  if step.kind=="append_fx" then
    local out=appendFx(t,step)
    step.added={id=step.guid,idx=step.index,ident=reader.fxGet(t,step.index,"fx_ident"),
                parent={id="",idx=-1},ref=out.fx_ref}
    tones.insert(o,step.added)
    sampler.capture(step)
    if step.sample then out.sample=sampler.apply(step,fxEdit.target) end
    return out
  elseif step.kind=="sample" then
    return {op="fx.set_sample",track_ref=o.actual,fx_ref=step.node.ref,sample=sampler.apply(step,fxEdit.target,remember)}
  end
  if step.kind=="main" then
    check(number(t,"B_MAINSEND")==step.before,"PLAN_CHANGED")
    check(mainPath(o,t,step.after),"FEEDBACK_BLOCKED")
    remember(step)
    check(r.SetMediaTrackInfo_Value(t,"B_MAINSEND",step.after) and
          number(t,"B_MAINSEND")==step.after,"MAIN_SEND_WRITE_FAILED")
    step.confirmed=true
    check(mainPath(o,live(o),step.after),"FEEDBACK_BLOCKED")
    return {op="routing.set_main_send",track_ref=o.actual,enabled=step.after==1}
  end
  if step.kind=="gain" then
    check(gainLevel(t)==step.before,"PLAN_CHANGED")
    if step.before==step.after then
      -- A new track's real initial value was unknowable at preview time.
      step.observed,step.unchanged=step.before,true
      skipped[#skipped+1]=step.operation
      return {op="track.set_gain",track_ref=o.actual,gain_db=db(step.before),unchanged=true,
              before_db=gainDb(step.before),target_db=step.goal,delta_db=0}
    end
    captureUndoEntry(true)
    remember(step)
    check(r.SetMediaTrackInfo_Value(t,"D_VOL",step.after),"GAIN_WRITE_FAILED")
    local actual=number(live(o),"D_VOL")
    check(actual==step.after,"GAIN_READBACK_FAILED")
    step.observed=actual
    return {op="track.set_gain",track_ref=o.actual,gain_db=db(actual),
            before_db=gainDb(step.before),target_db=step.goal,delta_db=gainDb(actual)-gainDb(step.before)}
  elseif step.node then
    fxEdit.guard(step)
    fxEdit.write(step)
    return fxEdit.verify(step,true)
  elseif step.kind=="rename" then
    check(o.currentName==step.before,"PLAN_CHANGED")
    remember(step)
    setName(o,step.name)
    step.confirmed=true
    return {op="track.rename",track_ref=o.actual,name=rawName(t)}
  elseif step.kind=="expand" then
    check(number(t,"I_NCHAN")==step.before,"PLAN_CHANGED")
    step.receives=r.GetTrackNumSends(t,-1)
    remember(step)
    check(writer.channels(t,step.after),"CHANNEL_WRITE_FAILED")
    step.confirmed=true
    return {field="channel_count",track_ref=o.actual,value=number(t,"I_NCHAN")}
  elseif step.kind=="sendlevel" then
    local idx,level=locateSend(step)
    check(level==step.before,"PLAN_CHANGED")
    captureUndoEntry(true)
    remember(step)
    check(r.SetTrackSendInfo_Value(step.src.t,0,idx,"D_VOL",step.after),"SEND_LEVEL_FAILED")
    local _,actual=locateSend(step)
    check(actual~=level and levelMatches(actual,step.after),"SEND_READBACK_FAILED")
    if actual~=step.after then routeWarning("SEND_SINGLE_PRECISION") end
    step.observed=actual
    return {op="routing.set_send",source_ref=step.src.actual,destination_ref=o.actual,send=verifySend(step)}
  end
  local src=sendEnds(step)
  check(not reader.sendError(src,t,{srcChan=step.from-1,dstChan=step.to-1,number=number}),"PLAN_CHANGED")
  step.count=r.GetTrackNumSends(src,0)
  uncertain=true
  step.idx,step.guard=writer.addSend(src,t,proj,function(configuring)
    local from,to=sendEnds(step)
    -- A new return path stops configuration. It must not prevent cleanup
    -- of a positively identified send that still belongs to this batch.
    if configuring then check(not reader.feedbackPath(from,to,number),"FEEDBACK_BLOCKED") end
  end)
  if not step.idx and r.GetTrackNumSends(src,0)==step.count then uncertain=false end
  if not step.idx and step.guard and step.guard.acknowledged then
    -- A new slot exists but ownership was not proved. Report the residue
    -- without changing or erasing any candidate, even a matching one.
    remember(step)
    uncertain=false
    check(false,"SEND_IDENTITY_CHANGED")
  end
  check(step.idx,"SEND_FAILED")
  remember(step)
  uncertain=false
  local err=writer.configure(src,step.idx,step.from-1,step.to-1,step.mode,not step.midi,true,step.guard)
  if err then error({error=(err:gsub(" ","_"))},0) end
  if step.midi then check(writer.setSend(src,step.idx,step.guard,"I_MIDIFLAGS",0),"SEND_MAPPING_FAILED") end
  if step.volume~=1 then
    check(writer.setSend(src,step.idx,step.guard,"D_VOL",step.volume),"SEND_LEVEL_FAILED")
  end
  step.id,step.observed=step.guard.expected.id,step.guard.expected.D_VOL
  return {op="routing.add_send",source_ref=step.src.actual,destination_ref=o.actual,
    destination_channel_count=number(t,"I_NCHAN"),send=verifySend(step),detector_input="not_checked"}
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
  if step.kind=="envelope" then
    if step.x.node then protect(t) end
    envIO.rebind(step)
    return envIO.restore(step.x)
  end
  if step.kind=="edit" then return revertItem(step) end
  if step.kind=="folder" then
    return r.SetMediaTrackInfo_Value(t,"I_FOLDERDEPTH",0) and number(t,"I_FOLDERDEPTH")==0
  elseif step.kind=="preset" or step.kind=="copy" then
    protect(t)
    local ok,restored=pcall(tones.reverse,step)
    if not ok or not restored then o.takenOver=true;return false end
    return true
  elseif step.kind=="append_fx" then
    -- An unreadable later instance must still be counted when restoring
    -- earlier, independently owned additions on this track.
    local safe,removedIndex=pcall(function()
      local k,count=tones.appendPosition(step)
      if r.TrackFX_GetCount(t)~=count or r.TrackFX_GetFXGUID(t,k)~=step.guid
        or not sampler.owns(step,true) or r.TrackFX_GetCount(t)~=count then return end
      fxEdit.target(step,k)
      if step.sample and step.sample.extra then sampler.guard() end
      if r.TrackFX_Delete(t,k) and r.TrackFX_GetCount(t)==count-1 then return k end
    end)
    if safe and removedIndex then
      o.appended=o.appended-1
      tones.remove(o,removedIndex)
      return true
    end
    o.takenOver=true
    o.retained=(o.retained or 0)+1
    return false
  elseif step.kind=="sample" then
    return sampler.reverse(step,fxEdit.target)
  elseif step.kind=="clip" then
    if step.notes then
      if not step.neutral or not step.expected or not (step.post or step.creating) then return false end
      verifyMidi(step)
      -- Another step may have started recording or writing automation.
      protect(t)
    else audioEdit.ownClip(step) end
    return r.ValidatePtr2(proj,step.item,"MediaItem*") and r.GetMediaItemTrack(step.item)==t
      and r.DeleteTrackMediaItem(t,step.item) and not r.ValidatePtr2(proj,step.item,"MediaItem*")
  elseif step.kind=="gain" then
    local now=number(t,"D_VOL")
    if step.observed and now~=step.observed then o.takenOver=true end
    if now==step.before then return true end
    if now~=step.observed or gainLevel(t)~=now then return false end
    return r.SetMediaTrackInfo_Value(t,"D_VOL",step.before) and valid(o) and number(t,"D_VOL")==step.before
  elseif step.node then
    local function restored(value,row)
      return value==step.before and (not step.enumBefore or row.writable_enum and row.display==step.enumBefore)
    end
    local now,row=fxValue(step,true)
    if restored(now,row) then return true end
    if now~=step.observed then return false end
    return fxEdit.write(step,true) and restored(fxValue(step,true))
  elseif step.kind=="main" then
    local now=number(t,"B_MAINSEND")
    if not mainPath(o,t,step.before) then return false end
    if now==step.before then return true end
    if not step.confirmed or now~=step.after or not r.SetMediaTrackInfo_Value(live(o),"B_MAINSEND",step.before)
      or number(live(o),"B_MAINSEND")~=step.before then return false end
    if mainPath(o,t,step.before) then return true end
    -- A return edge appeared inside the acknowledged re-enable. Withdraw
    -- only that switch, keep the other writer's edge and report the residue.
    check(r.SetMediaTrackInfo_Value(t,"B_MAINSEND",0) and number(live(o),"B_MAINSEND")==0,"MAIN_SEND_WRITE_FAILED")
    return false
  elseif step.kind=="sendlevel" then
    local idx,now=locateSend(step)
    if now==step.before then return true end
    if not step.observed or now~=step.observed then return false end
    if not r.SetTrackSendInfo_Value(step.src.t,0,idx,"D_VOL",step.before) then return false end
    local _,actual=locateSend(step)
    return actual==step.before
  elseif step.kind=="send" then
    return valid(step.src) and writer.removeCreatedSend(step.src.t,t,step.guard)
  elseif step.kind=="expand" then
    local now=number(t,"I_NCHAN")
    if r.GetTrackNumSends(t,-1)~=step.receives then return false end
    return now==step.before or (step.confirmed and now==step.after and reader.canShrink(t,step.before)
      and writer.channels(live(o),step.before))
  elseif step.kind=="rename" then
    local now=rawName(t)
    if step.confirmed and now~=step.name then o.takenOver=true end
    if now~=step.before and (not step.confirmed or now~=step.name or not writer.rename(t,step.before)
      or not valid(o) or rawName(t)~=step.before) then return false end
    o.currentName=step.before
    return true
  end
  if o.takenOver or r.CountTracks(proj)~=step.oldCount+1 or r.GetTrack(proj,step.oldCount)~=t
    or not step.strip or number(t,"D_VOL")~=step.volume or r.GetTrackColor(t)~=step.color
    or number(t,"B_MAINSEND")~=1 or number(t,"I_NCHAN")~=2 or r.GetParentTrack(t)
    or rawName(t)~=o.currentName or r.CountTrackMediaItems(t)>0 or r.TrackFX_GetCount(t)>0
    or r.TrackFX_GetRecCount(t)>0 or r.CountTrackEnvelopes(t)>0 or number(t,"I_FOLDERDEPTH")~=0
    or r.GetTrackNumSends(t,0)>0 or r.GetTrackNumSends(t,-1)>0 or r.GetTrackNumSends(t,1)>0 then return false end
  protect(t)
  if not sameStrip(t,step) or not valid(o) or r.GetTrackColor(t)~=step.color then return false end
  r.DeleteTrack(t)
  return r.CountTracks(proj)==step.oldCount and not r.ValidatePtr2(proj,t,"MediaTrack*")
end
local function writeBatch()
  for i,step in ipairs(steps) do
    result.failed_step=i
    if result.region and not renderCopy then markerIO.resolve(result.region.region_ref,true) end
    -- Rescanning native selection traverses other tracks. Always do it
    -- before checking this step's item, pool, lock and write permissions.
    areaGuard.verify(true)
    -- An earlier setter can add a dormant pooled take elsewhere without
    -- changing the target's chunk or the project revision.
    if step.pool and (i>1 or step.guarded or areaGuard.rows) then pools=nil end
    sampler.guard()
    checkSelection()
    verified[i]=mutate(step)
    sampler.guard()
  end
  if folders then
    for i,o in ipairs(newTracks) do
      local delta=(newTracks[i+1] and newTracks[i+1].depth or 0)-o.depth
      if delta~=0 then
        sampler.guard()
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
end
local function verifyBatch()
  areaGuard.verify(true)
  for _,o in pairs(objects) do
    if not o.removed then
      local t=live(o)
      if o.n then check(number(t,"I_NCHAN")==o.n,"CHANNEL_READBACK_FAILED") end
    end
  end
  -- REAPER may reorder earlier sends when another destination is added.
  -- Resolve by peer and mapping, then publish the final index and actual levels.
  pools=nil
  for i,step in ipairs(steps) do
    result.failed_step=i
    if step.area and step.item then
      local slack=math.max(1,step.area.end_seconds)*2^-48
      check(r.ValidatePtr2(proj,step.item,"MediaItem*")
        and math.abs(r.GetMediaItemInfo_Value(step.item,"D_POSITION")-step.start)<=slack
        and math.abs(r.GetMediaItemInfo_Value(step.item,"D_LENGTH")-step.length)<=slack,"ITEM_READBACK_FAILED")
    end
    if step.clip then
      clipSpace(step.dst,step.start,step.start+step.length,step.item,true,step.area)
      audioEdit.ownClip(step)
    elseif step.audio then
      audioEdit.check(step,true)
    elseif step.takeGuid then
      if (scope or step.area) and step.item then
        clipSpace(step.dst,step.start,step.start+step.length,step.item,true,step.area)
      end
      verifyMidi(step)
    elseif step.kind=="main" then
      verifyMain(step)
    elseif step.kind=="gain" then
      check(gainLevel(live(step.dst))==step.observed,"GAIN_READBACK_FAILED")
    elseif step.kind=="envelope" then
      if envIO.rebind(step) then verified[i]=envIO.verify(step) end
    elseif step.kind=="preset" or step.kind=="copy" then
      verified[i]=tones.verify(step)
    elseif step.kind=="append_fx" then
      local t=live(step.dst)
      fxAvailable(t,step.added)
      if step.guardState then
        check(sampler.owns(step),"FX_STATE_CHANGED")
        fxAvailable(t,step.added)
      end
      if step.sample then verified[i].sample=sampler.verify(step) end
    elseif step.kind=="sample" then
      verified[i].sample=sampler.verify(step)
    elseif step.node then
      verified[i]=fxEdit.verify(step)
    elseif step.kind=="send" or step.kind=="sendlevel" then
      verified[i].send=verifySend(step)
    end
  end
  result.failed_step=nil
  for _,step in ipairs(audioEdit.satisfied) do
    result.operation_index=step.operation
    audioEdit.check(step,true)
  end
  for _,step in ipairs(satisfiedNotes) do
    result.operation_index=step.operation
    live(step.dst)
    verifyMidi(step)
  end
  for _,step in ipairs(satisfiedFx) do
    result.operation_index=step.operation
    live(step.dst)
    if step.sample then sampler.verify(step) else fxEdit.guard(step,true) end
  end
  for _,step in ipairs(satisfiedGains) do
    result.operation_index=step.operation
    check(gainLevel(live(step.dst))==step.before,"GAIN_READBACK_FAILED")
  end
  for _,step in ipairs(satisfiedRoutes) do
    result.operation_index=step.operation
    if step.kind=="main" then verifyMain(step)
    else verifySend(step) end
  end
  for _,step in ipairs(satisfiedEnvelopes) do
    result.operation_index=step.operation
    envIO.guard(step)
  end
  result.operation_index=nil
  -- A later setter or its readback may have changed a carrier track.
  for _,o in ipairs(newTracks) do
    result.failed_step=o.createIndex
    local t,step=live(o),steps[o.createIndex]
    check(sameStrip(t,step),"TRACK_CHANGED")
    confirmColor(t,step,step.color)
  end
  sampler.guard()
  if result.region and not renderCopy then markerIO.resolve(result.region.region_ref,true) end
  checkSelection()
  result.failed_step=nil
end
check(r.Undo_BeginBlock2 and r.Undo_EndBlock2 and r.PreventUIRefresh,"UNDO_UNAVAILABLE")
sampler.guard()
if not renderCopy then writer.finishStripUndo(proj) end
r.Undo_BeginBlock2(proj)
local locked=pcall(r.PreventUIRefresh,1)
local ok,failure=false,nil
if locked then
  ok,failure=pcall(writeBatch)
  if ok then ok,failure=pcall(verifyBatch) end
end
local restored,remaining=array(),array()
if not ok then
  pools=nil
  for i=#journal,1,-1 do
    if journal[i].pool then pools=nil end
    local safe,done=pcall(reverse,journal[i])
    local list=safe and done and restored or remaining
    list[#list+1]=i
    local step=journal[i]
    if list==remaining and (step.kind=="copy" or step.kind=="preset") then
      result.fx_remaining=result.fx_remaining or array()
      local n=step.kind=="preset" and step.node or step.added
      result.fx_remaining[#result.fx_remaining+1]={journal_step=i,operation_index=step.operation,
        track_ref=step.dst.actual,fx_ref=n and n.ref,source_fx_ref=step.kind=="copy" and step.node.ref or nil,
        state_unverified=true}
    end
    if list==remaining and step.sample then
      result.sample_remaining=result.sample_remaining or array()
      result.sample_remaining[#result.sample_remaining+1]=sampler.residue(step,i)
    end
  end
  if #remaining>0 then captureUndoEntry(false) end
end
local released=not locked or pcall(r.PreventUIRefresh,-1)
local ended=pcall(r.Undo_EndBlock2,proj,title,-1)
pcall(r.TrackList_AdjustWindows,false)
pcall(r.UpdateArrange)
if ok and (newTakes or noteIO.verifyGuarded or areaGuard.rows) then
  -- Closing the undo block can trigger later edits. The block is closed:
  -- do not compensate over a new owner, and never publish stale audio.
  -- Check the entire selection, including co-requested gain and FX values
  -- that were already satisfied when this particular proposal was applied.
  ok,failure=pcall(verifyBatch)
  if not ok then
    for i=#journal,1,-1 do remaining[#remaining+1]=i end
  elseif renderCopy then
    renderCopy.verifyTakes=verifyBatch
  end
end
-- A channel expansion belongs to its send. Folder balancing belongs to
-- track creation. Retain the physical journal for recovery diagnostics.
local touched,operations={},0
for _,step in ipairs(ok and steps or journal) do
  if step.operation and not step.unchanged and not touched[step.operation] then
    touched[step.operation]=true
    operations=operations+1
  end
end
result.operations_requested=#a-first+1
result.writes_performed=operations
result.write_steps=#journal
result.verified=verified
result.revision="r"..r.GetProjectStateChangeCount(proj)
if undoEntry then
  -- Adjacent batches can have identical titles. Never claim the previous
  -- entry, including when history is truncated or cannot be read back.
  local named,label=pcall(r.Undo_CanUndo2,proj)
  local read,pos=pcall(r.Undo_GetCurEntry,proj)
  if ended and named and label==title and read and pos==undoEntry+1 then
    result.undo_label=title
  elseif ok then
    uncertain=true
  end
-- Compensation before the first cursor read can leave the old title on top.
elseif ok and ended and #journal>0 and r.Undo_CanUndo2(proj)==title then
  result.undo_label=title
end
if ok then
  result.state="applied"
  result.local_refs=mapping
else
  if #verified>0 then result.verified_before_failure=true end
  if result.failed_step and (#satisfiedEnvelopes>0 or #satisfiedFx>0) then
    result.operation_index=steps[result.failed_step].operation
  end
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
if readback and result.state~="unknown" then
  if not ok then
    -- Physical journal positions can diverge from request order, even
    -- without any skipped operations (e.g. a send expands its destination).
    result.journal_operations=array()
    for i,s in ipairs(journal) do result.journal_operations[i]=s.operation or 0 end
  end
  -- An optional comparison must never jeopardize an existing write receipt.
  local saved,data=pcall(receiptImage,ok,steps,satisfiedNotes,satisfiedEnvelopes,journal,restored)
  if saved then readback=data end
end
if renderCopy and newTakes and result.state~="applied" then renderCopy.takes=nil end
return result
