do
local r=reaper
-- Only request peaks for a committed take. A long source may need several
-- defer cycles. Never keep using a source after undo, replacement or close.
local pending={}
local function current(job)
  return r.ValidatePtr(job.proj,"ReaProject*") and
         r.ValidatePtr2(job.proj,job.take,"MediaItem_Take*") and
         r.GetMediaItemTake_Source(job.take)==job.source
end
local function finish(job)
  r.PCM_Source_BuildPeaks(job.source,2)
  r.UpdateItemInProject(job.item)
  r.UpdateArrange()
end
function work:peakTick(closing)
  if #pending==0 then return end
  local untilTime=r.time_precise()+.002
  for _=1,closing and #pending or 12 do
    local job=pending[1]
    if current(job) then
      if not closing and r.PCM_Source_BuildPeaks(job.source,1)~=0 then
        if r.time_precise()>=untilTime then return end
      else
        finish(job)
        table.remove(pending,1)
      end
    else table.remove(pending,1) end
    if #pending==0 or (not closing and r.time_precise()>=untilTime) then return end
  end
end
function work:refreshPeaks(item,take)
  if not r.PCM_Source_BuildPeaks then return end
  local source=r.GetMediaItemTake_Source(take)
  if source and r.PCM_Source_BuildPeaks(source,0)~=0 then
    pending[#pending+1]={source=source,take=take,item=item,proj=r.EnumProjects(-1,"")}
    work:peakTick()
  end
end
-- Dropping is explicit. No temporary changes to selection, edit cursor, clipboard
-- or transport. Never create an item until the source and destination are valid.
local function placeAudio(self,tr,row,pos,lane)
  local source=r.PCM_Source_CreateFromFile(row.path)
  if not source then return "CANNOT OPEN AUDIO" end
  local length,qn=r.GetMediaSourceLength(source)
  if qn or not length or length<=0 then r.PCM_Source_Destroy(source);return "UNSUPPORTED AUDIO" end
  -- The inserted take and the drag ghost share the audition model: tempo at
  -- the landing point, rate (including HALF/2X), pitch preservation and loop.
  local m=self:sampleSyncModel({path=row.path,name=row.name,duration=length},row,{pos=pos,placement=true})
  local item=r.AddMediaItemToTrack(tr)
  local take=item and r.AddTakeToMediaItem(item)
  if not take or not r.SetMediaItemTake_Source(take,source) then
    if item then r.DeleteTrackMediaItem(tr,item) end
    r.PCM_Source_Destroy(source)
    return "CANNOT ADD AUDIO"
  end
  r.SetMediaItemInfo_Value(item,"D_POSITION",pos)
  r.SetMediaItemInfo_Value(item,"D_LENGTH",m.effectiveDuration or length)
  r.SetMediaItemInfo_Value(item,"B_LOOPSRC",m.loop and 1 or 0)
  if lane then r.SetMediaItemInfo_Value(item,"I_FIXEDLANE",lane) end
  if r.SetMediaItemTakeInfo_Value then
    -- REAPER take properties: D_PLAYRATE is the playback rate, B_PPITCH keeps
    -- pitch while the rate changes, D_PITCH stays at 0 semitones.
    r.SetMediaItemTakeInfo_Value(take,"D_PLAYRATE",m.rate)
    r.SetMediaItemTakeInfo_Value(take,"B_PPITCH",m.preserve and 1 or 0)
    r.SetMediaItemTakeInfo_Value(take,"D_PITCH",0)
  end
  r.GetSetMediaItemTakeInfo_String(take,"P_NAME",row.name,true)
  work:refreshPeaks(item,take)
  r.UpdateItemInProject(item)
  return nil,"Insert audio"
end

-- Sends are addressed by mapping as well as destination: an ordinary 1/2 send
-- and a sidechain send to channels 3/4 are different routes even when they
-- share a source and a destination. REAPER stores channel offsets 0-based in
-- the low 10 bits of I_DSTCHAN / I_SRCCHAN: 0=1/2, 2=3/4, 4=5/6.
local guidOf,pairName=work.readModel.guidOf,work.readModel.pairName
local sendError=work.readModel.sendError

function work:routeWriteBlocked(tr)
  return work.readModel.routeWriteBlocked(tr)
end

function work:routeTrackName(base)
  base=base or "FX RETURN"
  if not r.CountTracks or not r.GetTrack or not r.GetSetMediaTrackInfo_String then return base end
  local used={}
  for i=0,r.CountTracks(0)-1 do
    local t=r.GetTrack(0,i)
    if t and (not r.ValidatePtr2 or r.ValidatePtr2(0,t,"MediaTrack*")) then
      local ok,_,name=pcall(r.GetSetMediaTrackInfo_String,t,"P_NAME","",false)
      if ok and type(name)=="string" and name~="" then used[name:lower()]=true end
    end
  end
  if not used[base:lower()] then return base end
  for n=2,999 do
    local candidate=base.." "..n
    if not used[candidate:lower()] then return candidate end
  end
  return base
end

-- A route plan is a preview only. Nothing is written until the user confirms
-- and work:confirmRoutePlan re-validates every identity and guard.
function work:newRoutePlan(kind,src,dst,opts)
  opts=opts or {}
  local plan={kind=kind,proj=self.proj,src=src,srcId=guidOf(src),
    newTrack=opts.newTrack and true or false,
    dst=dst,dstId=(not opts.newTrack and dst) and guidOf(dst) or nil,
    name=opts.name,
    dstChan=opts.dstChan or (kind=="sidechain" and 2 or 0),
    srcChan=opts.srcChan or 0,mode=opts.mode or 0}
  if plan.newTrack then plan.dst,plan.dstId=nil,nil end
  if kind=="sidechain" and (not plan.dstChan or plan.dstChan<2) then plan.dstChan=2 end
  return plan
end

local function planChannels(self,plan)
  if plan.newTrack then return 0,2 end
  local current=2
  if plan.dst and self:validTrack(plan.dst) then
    current=floor(tonumber(get_tr_num(plan.dst,"I_NCHAN",2)) or 2)
    if current<2 then current=2 end
  end
  local d=plan.kind=="sidechain" and (plan.dstChan or 2) or 0
  if plan.kind=="sidechain" then d=math.max(2,d) end
  return current,work.readModel.requiredChannels(current,d)
end

function work:routePlanInfo(plan)
  local kind=plan.kind or "send"
  local side=kind=="sidechain"
  local src,dst=plan.src,plan.dst
  local srcValid=self:validTrack(src)
  local dstValid=not plan.newTrack and self:validTrack(dst) or false
  local srcChan=plan.srcChan or 0
  local dstChan=side and (plan.dstChan or 2) or 0
  local current,required=planChannels(self,plan)
  local addChannels=(not plan.newTrack) and math.max(0,required-current) or 0
  local srcIndex=srcValid and floor(tonumber(get_tr_num(src,"IP_TRACKNUMBER",0)) or 0) or 0
  local dstIndex=0
  if plan.newTrack then
    dstIndex=(r.CountTracks and r.CountTracks(0) or 0)+1
  elseif dstValid then
    dstIndex=floor(tonumber(get_tr_num(dst,"IP_TRACKNUMBER",0)) or 0)
  end
  local info={
    kind=kind,sidechain=side,
    src=src,srcValid=srcValid,srcName=srcValid and self:trackLabel(src) or "TRACK REMOVED",
    srcIndex=srcIndex,srcId=srcValid and guidOf(src) or nil,
    dst=(not plan.newTrack) and dst or nil,dstValid=dstValid,
    dstName=plan.newTrack and (plan.name or "FX RETURN") or
      (dstValid and self:trackLabel(dst) or "TRACK REMOVED"),
    dstIndex=dstIndex,dstId=dstValid and guidOf(dst) or nil,
    newTrack=plan.newTrack==true,newName=plan.newTrack and (plan.name or "FX RETURN") or nil,
    srcChan=srcChan,dstChan=dstChan,srcPair=pairName(srcChan),dstPair=pairName(dstChan),
    mainPair="1/2",mainKeep=true,
    mode=plan.mode or 0,
    currentChannels=current,requiredChannels=required,addChannels=addChannels,
    newTrackChannels=plan.newTrack and 2 or nil,
    addTracks=plan.newTrack and 1 or 0,addSends=1,
    sidechainPair=pairName(dstChan),
  }
  if side then
    info.routeText="SRC "..info.srcPair.." -> SIDECHAIN "..info.dstPair.."   /   MAIN 1/2 KEEP"
    info.addText="+0 TRACK / +1 SEND POST-FADER / "..
      (addChannels>0 and ("TARGET CH "..current.." -> "..required) or ("TARGET CH "..required.." READY"))
    info.pluginHint="TARGET FX RACK / RIGHT-CLICK FX NAME / CHECK TRACK CH "..info.dstPair
  elseif plan.newTrack then
    info.routeText="SRC 1/2 -> DST 1/2   /   MAIN 1/2 KEEP"
    info.addText="+1 TRACK ("..info.newName.." / 2 CH / MAIN SEND ON) / +1 SEND POST-FADER"
    info.pluginHint="NEW FX RETURN TRACK RECEIVES THE SEND AND FEEDS MASTER ON 1/2"
  elseif kind=="return" then
    info.routeText="SRC 1/2 -> DST 1/2   /   MAIN 1/2 KEEP"
    info.addText="+0 TRACK / +1 SEND POST-FADER / EXISTING RETURN OR BUS"
    info.pluginHint="SEND TO EXISTING FX RETURN / BUS TRACK / TARGET MAIN STAYS 1/2"
  else
    info.routeText="SRC 1/2 -> DST 1/2   /   MAIN 1/2 KEEP"
    info.addText="+0 TRACK / +1 SEND POST-FADER"
    info.pluginHint="ORDINARY POST-FADER SEND / TARGET MAIN STAYS 1/2"
  end
  return info
end

function work:routePlanCheck(plan)
  if type(plan)~="table" then return "NO PLAN" end
  if not self:same() or (plan.proj~=nil and plan.proj~=self.proj) then return "PROJECT CHANGED" end
  local src=plan.src
  if not self:validTrack(src) or (plan.srcId and guidOf(src)~=plan.srcId) then return "TRACK CHANGED" end
  local side=plan.kind=="sidechain"
  local dst=plan.dst
  if not plan.newTrack then
    if not self:validTrack(dst) or (plan.dstId and guidOf(dst)~=plan.dstId) then return "TRACK CHANGED" end
    if src==dst then return "SAME TRACK" end
  end
  local blocked=self:routeWriteBlocked(src)
  if blocked then return blocked end
  if not plan.newTrack then
    blocked=self:routeWriteBlocked(dst)
    if blocked then return blocked end
  end
  if not (r.GetTrackNumSends and r.GetTrackSendInfo_Value and r.SetTrackSendInfo_Value and
          r.CreateTrackSend and r.RemoveTrackSend) then return "ROUTING WRITE UNAVAILABLE" end
  if plan.newTrack then
    if not (r.InsertTrackAtIndex or r.InsertTrackInProject) or not r.DeleteTrack or
       not r.CountTracks or not r.GetTrack or not r.GetSetMediaTrackInfo_String or
       not r.CountTrackMediaItems or not r.CountTrackEnvelopes or not r.TrackFX_GetCount or
       not r.TrackFX_GetRecCount then
      return "TRACK WRITE UNAVAILABLE"
    end
  end
  local dstChan=side and (plan.dstChan or 2) or 0
  local srcChan=side and (plan.srcChan or 0) or 0
  if side and dstChan<2 then return "CHANNEL MAPPING INVALID" end
  if side and not plan.newTrack then
    local current,required=planChannels(self,plan)
    if required>current and not r.SetMediaTrackInfo_Value then return "CHANNEL WRITE UNAVAILABLE" end
  end
  if not plan.newTrack then
    local err=sendError(src,dst,{dstChan=dstChan,srcChan=srcChan,sidechain=side})
    if err then return err end
  end
  return nil
end

-- Deleting an empty return also deletes other tracks' sends to it.
-- Capture only the controls this plan must leave alone or restore.
local function returnState(t)
  local ok,name=r.GetSetMediaTrackInfo_String(t,"P_NAME","",false)
  local id=guidOf(t)
  if not ok or not id or id=="" then return end
  local state={name=name,id=id}
  for _,k in ipairs({"D_VOL","D_PAN","D_WIDTH","B_MUTE","B_PHASE","I_SOLO",
      "I_RECARM","I_AUTOMODE","I_NCHAN","B_MAINSEND","I_FOLDERDEPTH","I_CUSTOMCOLOR"}) do
    local value=r.GetMediaTrackInfo_Value(t,k)
    if type(value)~="number" then return end
    state[k]=value
  end
  return state
end
local function emptyReturn(t,expected)
  local actual=returnState(t)
  if not expected or not actual then return false end
  for k,v in pairs(expected) do if actual[k]~=v then return false end end
  return actual.I_FOLDERDEPTH==0 and r.GetTrackNumSends(t,-1)==0
    and r.GetTrackNumSends(t,0)==0 and r.GetTrackNumSends(t,1)==0
    and r.CountTrackMediaItems(t)==0 and r.CountTrackEnvelopes(t)==0
    and r.TrackFX_GetCount(t)==0 and r.TrackFX_GetRecCount(t)==0
end

function work:confirmRoutePlan(plan)
  local err=self:routePlanCheck(plan)
  if err then return nil,err end
  local src=plan.src
  local side=plan.kind=="sidechain"
  local dst=plan.dst
  local newTr,createdSend,guard,oldNchan
  local changedChan=false
  local fail
  local info=self:routePlanInfo(plan)
  local current,required=info.currentChannels,info.requiredChannels
  local before=plan.newTrack and r.CountTracks(0)
  -- Calls into the host can hand this route to another writer. A return
  -- path blocks setup, but still allows removing our own verified send.
  local dstId,initial=plan.dstId
  local blocked,cycle
  local function ready(configuring)
    if not self:same() or (plan.proj and plan.proj~=self.proj) then
      blocked="PROJECT CHANGED"
    elseif not self:validTrack(src) or not self:validTrack(dst)
      or (plan.srcId and guidOf(src)~=plan.srcId) or (dstId and guidOf(dst)~=dstId) then
      blocked="TRACK CHANGED"
    else
      blocked=blocked or self:routeWriteBlocked(src) or self:routeWriteBlocked(dst)
    end
    if blocked then return false end
    if configuring and work.readModel.feedbackPath(src,dst) then
      cycle="FEEDBACK BLOCKED"
      return false
    end
    return true
  end
  if plan.newTrack then
    newTr=work.writeModel.append(0)
    if not newTr or not self:same() or not self:validTrack(newTr) then
      fail="TRACK CREATE FAILED"
    else
      dst,dstId=newTr,guidOf(newTr)
      initial=returnState(newTr)
      local name=plan.name or "FX RETURN"
      if not ready(true) then fail=blocked or cycle
      elseif not initial or not emptyReturn(newTr,initial) then fail="TRACK CHANGED"
      elseif not work.writeModel.rename(newTr,name) then fail="TRACK NAME FAILED"
      else
        initial.name=name
        if not ready(true) then fail=blocked or cycle
        elseif not emptyReturn(newTr,initial) then fail="TRACK CHANGED"
        elseif initial.B_MAINSEND~=1 then
          if not set_tr_num(newTr,"B_MAINSEND",1) or get_tr_num(newTr,"B_MAINSEND")~=1 then
            fail="RETURN OUTPUT FAILED"
          else initial.B_MAINSEND=1 end
        end
      end
    end
  end
  if not fail and not plan.newTrack and required>current then
    oldNchan=get_tr_num(dst,"I_NCHAN",2)
    changedChan=true
    if not work.writeModel.channels(dst,required) then fail="CHANNEL WRITE FAILED" end
  end
  if not fail and (changedChan or newTr) then
    if not ready(true) then fail=blocked or cycle
    else fail=sendError(src,dst,plan) end
  end
  if not fail then
    createdSend,guard=work.writeModel.addSend(src,dst,nil,ready)
    if not createdSend then fail=blocked or "SEND FAILED" end
  end
  if not fail then
    local dstChan=side and (plan.dstChan or 2) or 0
    local srcChan=side and (plan.srcChan or 0) or 0
    fail=work.writeModel.configure(src,createdSend,srcChan,dstChan,plan.mode or 0,side,false,guard)
    if not fail then ready(true) end
    fail=blocked or cycle or fail
    if not fail and side and floor(tonumber(get_tr_num(dst,"I_NCHAN",2)) or 0)<dstChan+2 then
      fail="CHANNEL WRITE FAILED"
    end
  end
  if fail then
    local function incomplete()
      if not self:same() or (plan.proj and plan.proj~=self.proj) then return nil,"PROJECT CHANGED" end
      if r.Undo_OnStateChangeEx2 then r.Undo_OnStateChangeEx2(0,"MARINE - Incomplete send",-1,-1) end
      if r.UpdateArrange then pcall(r.UpdateArrange) end
      return nil,"SEND CLEANUP INCOMPLETE"
    end
    if (guard or changedChan or newTr and dst==newTr) and not ready(false) then return incomplete() end
    if guard then
      local ok,removed=pcall(work.writeModel.removeCreatedSend,src,dst,guard)
      if not ok or not removed then return incomplete() end
    end
    -- Only shrink a channel count we actually raised. Verify both
    -- rollbacks, including a host which accepts a setter without acting.
    if (changedChan or newTr) and not ready(false) then return incomplete() end
    if changedChan and get_tr_num(dst,"I_NCHAN")~=oldNchan then
      if get_tr_num(dst,"I_NCHAN")~=required or not work.readModel.canShrink(dst,oldNchan) then return incomplete() end
      set_tr_num(dst,"I_NCHAN",oldNchan)
      if get_tr_num(dst,"I_NCHAN")~=oldNchan then return incomplete() end
    end
    if newTr and r.CountTracks(0)==before+1 and r.GetTrack(0,before)==newTr and self:validTrack(newTr) then
      if not emptyReturn(newTr,initial) then return incomplete() end
      pcall(r.DeleteTrack,newTr)
    end
    if before and r.CountTracks(0)~=before then return incomplete() end
    if r.UpdateArrange then pcall(r.UpdateArrange) end
    return nil,fail
  end
  local desc=side and "Create sidechain" or plan.kind=="return" and "Create FX return" or "Create send"
  if r.Undo_OnStateChangeEx2 then
    r.Undo_OnStateChangeEx2(0,"MARINE - "..desc,-1,-1)
  elseif r.Undo_BeginBlock2 and r.Undo_EndBlock2 then
    r.Undo_EndBlock2(0,"MARINE - "..desc,-1)
  end
  if r.UpdateArrange then r.UpdateArrange() end
  -- A host callback can move or replace the row between setup and reveal.
  -- The undo entry is already complete. Recheck only, never write it back.
  if not ready(false) then createdSend=nil
  elseif guard.proj then createdSend=work.writeModel.created(src,guard) end
  return {src=src,dst=dst,newTrack=newTr,index=createdSend,sendId=guard.expected.id,kind=plan.kind,plan=plan,
    srcPair=info.srcPair,dstPair=info.dstPair,
    requiredChannels=required,currentChannels=current,addChannels=info.addChannels}
end

-- A direct send observes the same write guards as the routing preview.
-- Automation override can change without a project version change.
local function directSendBlock(self,src,dst)
  if not r.CreateTrackSend then return "ROUTING WRITE UNAVAILABLE" end
  return self:routeWriteBlocked(src) or self:routeWriteBlocked(dst)
end
local function commit(self,d,tr,pos,lane)
  if not self:same() or not self:validTrack(tr) or not self:validTrack(d.src or tr) then
    return self:notice("DROP CANCELLED")
  end
  if (r.GetPlayState()&4)~=0 or d.recording then return self:notice("RECORDING") end
  local err,undo,done,landed,grouped
  if d.kind=="ADD FX" then
    local at
    if d.fxAt then
      local gap
      gap,err=self:fxResolveGap(tr,d.fxAt)
      if not gap then return self:notice(err or "FX CHANGED") end
      at=gap
    end
    return self:insertFromLibrary(tr,d.data,true,at)
  elseif d.kind=="SAMPLE" then
    self:stopSample()
    err,undo=placeAudio(self,tr,d.data,pos,lane)
    if undo then self:rememberSample(d.data.path) end
  elseif d.kind=="COPY FX" or d.kind=="MOVE FX" then
    if tr==d.src and d.kind~="MOVE FX" then return self:notice("SAME TRACK") end
    -- Re-locate the dragged instance by GUID after any chain edits during the drag.
    local srcIdx=self:fxResolve(d.src,d.guid,d.data)
    if not srcIdx then return self:notice("FX CHANGED") end
    if tr==d.src then
      if not d.fxAt then return self:notice("DROP CANCELLED") end
      local gap
      gap,err=self:fxResolveGap(d.src,d.fxAt)
      if not gap then return self:notice(err or "FX CHANGED") end
      if gap==srcIdx or gap==srcIdx+1 then return self:notice("NO CHANGE") end
      local final=gap>srcIdx and gap-1 or gap
      -- Same-track TrackFX_CopyToTrack records "Reorder FX" itself.
      -- Enclose that native record instead of pushing a second undo.
      grouped=r.Undo_BeginBlock2 and r.Undo_EndBlock2
      if grouped then r.Undo_BeginBlock2(0) end
      local called,ok,msg=pcall(self.fxMove,self,d.src,srcIdx,final)
      if grouped then r.Undo_EndBlock2(0,"MARINE - Move FX",-1) end
      if not called then return self:notice("MOVE FAILED") end
      if ok then undo,landed="Move FX",final else err=msg end
      done="MOVE FX"
    else
      local ok,msg=self:fxCopy(d.src,srcIdx,tr)
      if ok then undo="Copy FX" else err=msg end
      done="COPY FX"
    end
  elseif d.kind=="SEND" then
    if d.project~=self.proj then return self:notice("PROJECT CHANGED") end
    if not d.trackId or d.trackId=="" or guidOf(d.src)~=d.trackId or
       not d.dstId or d.dstId=="" or guidOf(tr)~=d.dstId then
      return self:notice("TRACK CHANGED")
    end
    err=directSendBlock(self,d.src,tr) or sendError(d.src,tr)
    if not err then
      -- Keep the user's send defaults. A returned index alone does not
      -- prove a route appeared or that its destination matches the preview.
      local index,guard=work.writeModel.addSend(d.src,tr)
      if index then undo="Create send"
      elseif guard then
        r.Undo_OnStateChangeEx2(0,"MARINE - Incomplete send",-1,-1)
        r.UpdateArrange()
        self.rackNext,self.index=nil,nil
        err="CHECK SEND / UNDO"
      else err="SEND FAILED" end
    end
  else
    return
  end
  if undo then
    if not grouped then r.Undo_OnStateChangeEx2(0,"MARINE - "..undo,-1,-1) end
    r.UpdateArrange()
    self.rackNext,self.index=nil,nil
  end
  self:notice(err or ((done or d.kind).." OK"))
  return undo~=nil,landed
end
-- A frame has four signed arrange-client edges and one theme flag. The
-- optional waveform is sent just once per drag. The canvas never handles
-- input or gets a project pointer, path, or mutable audio object.
local function dropRenderer()
  if r.MarineCanvas_Drop then return r.MarineCanvas_Drop end
  if not canvas.modulePath then return false end
  -- The Windows canvas has zero-argument Lua exports, so send bounded
  -- hex digits without linking against the host's private Lua runtime.
  local function load(sym) return package.loadlib(canvas.modulePath,"Drop"..sym) end
  local start,paint,hide=load("Begin"),load("Paint"),load("Hide")
  if not (start and paint and hide) then return false end
  local digits={}
  for i=0,15 do
    local digit=string.format("%X",i)
    digits[digit:byte()]=load(digit)
    if not digits[digit:byte()] then return false end
  end
  return function(x,y,right,bottom,dark,wave)
    if right<=x or bottom<=y then hide();return end
    local packet=string.format("%08X%08X%08X%08X%X",x&0xffffffff,y&0xffffffff,
      right&0xffffffff,bottom&0xffffffff,dark)..wave
    start()
    for i=1,#packet do digits[packet:byte(i)]() end
    paint()
  end
end
local function encode(wave)
  if not wave or #wave==0 then return "0" end
  local out={}
  for i=1,192 do
    local peak=0
    local first=floor((i-1)*#wave/192)+1
    for j=first,max(first,floor(i*#wave/192)) do peak=max(peak,wave[j]) end
    out[i]=string.format("%X",floor(math.sqrt(peak)*15+.5))
  end
  return table.concat(out)
end
function work:hideClip()
  if self.clipShown then
    self.clipShown=nil
    self.renderDrop(0,0,0,0,0,"")
  end
end
local function restoreScroll(d)
  if d and d.scrollOrigin and d.project==work.proj then d.scrollOrigin[d.column]=d.startRow end
end
function work:clearDrop(released)
  if self.cargo and self.cargo.moved then self.rackNext=nil end
  local d=self.cargo
  if not released then
    restoreScroll(d)
    if d and d.cancelSweep then d.cancelSweep() end
  end
  self.cargo,self.dropAt=nil,nil
  self:hideClip()
  if self.ghostActive then
    self.ghostActive=nil
    if r.TrackCtl_SetToolTip then r.TrackCtl_SetToolTip("",0,0,false) end
  end
end
local function showClip(self,d,tr,pos,lane,m)
  if self.renderDrop==nil then self.renderDrop=dropRenderer() end
  if not self.renderDrop or not r.GetHZoomLevel then return end
  local y=get_tr_num(tr,"I_TCPY",0)
  local height=get_tr_num(tr,"I_TCPH",0)
  local zoom=r.GetHZoomLevel()
  if height<=0 or zoom<=0 then return self:hideClip() end
  if lane and get_tr_num(tr,"C_LANESCOLLAPSED",0)==0 then
    local count=max(1,get_tr_num(tr,"I_NUMFIXEDLANES",1))
    if lane>=count then return self:hideClip() end
    height=height/count
    y=y+height*lane
  end
  local start=r.GetSet_ArrangeView2(0,false,0,0)
  local x=(pos-start)*zoom
  local function edge(v) return floor(max(-1e9,min(1e9,v))+.5) end
  local left,top=edge(x),edge(y)
  -- The ghost width is the effective length (source length / shared rate).
  local length=(m and m.effectiveDuration) or d.audio.duration
  local right,bottom=max(left+3,edge(x+length*zoom)),edge(y+height)
  local dark=night.on and 1 or 0
  local key=table.concat({left,top,right,bottom,dark},":")
  if self.clipShown==key then return end
  self.renderDrop(left,top,right,bottom,dark,self.clipShown and "" or d.peaks)
  self.clipShown=key
end
function work:beginDrop(kind,src,data,label,guid)
  local id=guid
  if id==nil and (kind=="COPY FX" or kind=="MOVE FX") and src and type(data)=="number" and r.TrackFX_GetFXGUID then
    local ok,value=pcall(r.TrackFX_GetFXGUID,src,data)
    if ok and type(value)=="string" and value~="" then id=value end
  end
  self.dropResult=nil
  local distance=kind=="ROUTE" and 7 or 5
  self.cargo={kind=kind,src=src,data=data,label=label,x=self.x,y=self.y,shift=self.shift,
      screenX=GFX.mouse_x,screenY=GFX.mouse_y,radius=distance*(fit.ratio or 1),
      guid=id,trackId=guidOf(src),project=self.proj,recording=(r.GetPlayState()&4)~=0,
      version=r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0),
      focused=(GFX.getchar(65537)&2)~=0,
      sidechain=kind=="SEND" and (GFX.mouse_cap&4)~=0}
  local d=self.cargo
  if self.singlePage then
    if kind=="SEND" and self.finderOpen then
      d.scrollOrigin,d.column=self:pageState("TRACK_FINDER").offsets,1
    elseif kind=="FX RANGE" or kind=="MOVE FX" or kind=="ADD FX" then
      d.scrollOrigin,d.column=self.offsets,2
    end
    if d.scrollOrigin then d.startRow=d.scrollOrigin[d.column] end
  end
  drag_mode="transfer"
end
-- A five-point motion has the same meaning regardless of list compression,
-- backing scale or a change of viewport when the destination list opens.
-- Check the release as well: a fast flick must not become a click.
function work:dropMotion(d)
  local dx,dy=GFX.mouse_x-d.screenX,GFX.mouse_y-d.screenY
  local distance=dx*dx+dy*dy
  if distance>=d.radius*d.radius then d.moved=true end
  -- The new hit map can put an unrelated track, slot or insert under
  -- the original press. Leave a small inert area for slips and returns.
  local overlay=d.findRow or self.singlePage and (d.kind=="ADD FX" or d.kind=="COPY FX" or d.kind=="ROUTE")
  d.nearOrigin=overlay and distance<(12*(fit.ratio or 1))^2
end
-- Short lists still need a one-handed path to distant destinations. A
-- deliberate dwell scrolls one row at a time. Crossing a list boundary
-- or turning the wheel resets the dwell, even between adjacent lists.
function work:dragScroll(tag,x,y,w,h,at,last)
  local d=self.cargo
  if not d or not d.moved or not self.down or d.nearOrigin or d.recording then return at end
  local edge
  if last>0 and self.wheel==0 and self:hit(x,y,w,h) then
    if self.y<y+8 and at>0 then edge=-1
    elseif self.y>=y+h-8 and at<last then edge=1 end
  end
  if edge then
    local now=r.time_precise()
    if d.edgeList~=tag or d.edge~=edge then
      d.edgeList,d.edge,d.edgeTime=tag,edge,now+.48
    elseif now>=d.edgeTime then
      d.edgeTime=now+.19
      return at+edge
    end
  elseif d.edgeList==tag then d.edgeList=nil end
  return at
end
local function external()
  if not r.GetThingFromPoint or not r.GetTrackFromPoint then return end
  local x,y=r.GetMousePosition()
  local t,what=r.GetThingFromPoint(x,y)
  local track,flags=r.GetTrackFromPoint(x,y)
  if not track or t and t~=track or not what then return end
  if what=="arrange" and (flags&1)==0 then
    local pos=r.GetSet_ArrangeView2(0,false,x,x+1)
    if r.GetToggleCommandState(1157)==1 then pos=r.SnapToGrid(0,pos) end
    local lane=get_tr_num(track,"I_FREEMODE",0)==2 and ((flags>>8)&255) or nil
    return track,max(0,pos),lane
  end
  if what:match("^tcp") or what:match("^mcp") then return track end
end
-- A sidechain previews 3/4 independently of an existing 1/2 route.
-- A warning for a preview gesture still allows target or channel edits.
-- Only the graph walk is cached, never the decision to write.
function work:sendHoverBlock(d,tr)
  if not d or (d.kind~="SEND" and d.kind~="ROUTE") or not self:validTrack(d.src) or not self:validTrack(tr) then return end
  if d.recording then return "RECORDING" end
  local blocked=directSendBlock(self,d.src,tr)
  if blocked then return blocked end
  local now=r.time_precise()
  local version=r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0)
  local prev=d.sendHover
  if prev and prev.tr==tr and prev.version==version and now<prev.expires then return prev.reason end
  local side=d.sidechain or d.data=="sidechain"
  local reason=sendError(d.src,tr,side and {sidechain=true,dstChan=2} or nil)
  d.sendHover={tr=tr,version=version,expires=now+.2,reason=reason}
  return reason
end

local function number(tr)
  return string.format("%02d",floor(get_tr_num(tr,"IP_TRACKNUMBER",0)))
end
local function pair(src,dst)
  return number(src).." > "..number(dst)
end
local function slots(first,n)
  if n==1 then return string.format("%02d",first+1) end
  return string.format("%02d-%02d",first+1,first+n)
end
local function result(self,d,tr,ok,at)
  if not self.singlePage or self.activeRack then return end
  if not ok then
    local tag=self.msg or "DROP CANCELLED"
    self:showDropResult(tag,d.kind=="SEND" and pair(d.src,tr) or d.label,false)
  elseif d.kind=="SEND" then
    self:showDropResult("SENT "..pair(d.src,tr),self:trackLabel(tr),true)
  elseif d.kind=="SAMPLE" then
    self:showDropResult("INSERTED  TR "..number(tr),d.label,true)
  elseif d.groupAt then
    self:showDropResult(d.kind=="ADD FX" and "ADDED TO RACK" or "MOVED INTO RACK",
      (self.msg or ""):gsub("^%u+ TO ",""),true)
  elseif d.kind=="ADD FX" then
    self:showDropResult(string.format("ADDED  TR %s  FX %02d",number(tr),at+1),d.label,true)
  elseif tr~=d.src then
    self:showDropResult("COPIED "..pair(d.src,tr),self:trackLabel(tr),true)
  elseif at then
    local n=d.block and #d.block.ids or 1
    self:showDropResult("MOVED TO "..slots(at,n),n>1 and n.." FX" or d.label,true)
    if n==1 and d.guid then self:landChain(tr,{d.guid}) end
  end
end
local function preview(self,d,tr,title,detail)
  if not self.singlePage or d.kind=="SAMPLE" then
    if tr and d.shownBlock and (d.kind=="SEND" or d.kind=="ROUTE") then
      return d.shownBlock,pair(d.src,tr),false
    end
    return title,detail,tr~=nil
  end
  if d.recording then return "RECORDING","Drop disabled",false end
  if d.groupAt then
    local g=d.groupAt
    if g.reason then return g.reason,"Group unchanged","warn" end
    if g.id=="" then return g.title,detail,true end
    return g.action,g.name,true
  end
  if not tr then
    if d.kind=="MOVE FX" or d.kind=="ADD FX" then return d.kind,"Drop on a gap or a rack","quiet" end
    return d.sidechain and "SIDECHAIN" or d.kind=="ROUTE" and d.label or d.kind,"Drop on a track","quiet"
  end
  if d.kind=="SEND" or d.kind=="ROUTE" then
    if d.shownBlock then
      local review=(d.sidechain or d.kind=="ROUTE") and "    Release to review" or ""
      return d.shownBlock,pair(d.src,tr)..review,"warn"
    end
    local op=d.sidechain and "SIDECHAIN" or d.kind=="ROUTE" and d.label or "SEND"
    return op.." "..pair(d.src,tr),self:trackLabel(tr),true
  end
  if d.kind=="ADD FX" then
    local where=d.fxAt and string.format("  FX %02d",d.fxAt.index+1) or "  END"
    return "ADD  TR "..number(tr)..where,d.fxAt and d.label or self:trackLabel(tr),true
  end
  if d.src~=tr then return "COPY "..pair(d.src,tr),self:trackLabel(tr),true end
  if d.fxAt then
    local first=d.block and d.block.first or d.data
    local n=d.block and #d.block.ids or 1
    local gap=d.fxAt.index
    if d.fxAt.reason then return d.fxAt.reason,"FX "..slots(first,n),"warn" end
    if gap>=first and gap<=first+n then return "NO CHANGE","FX "..slots(first,n),"quiet" end
    local to=gap>first and gap-n or gap
    return "MOVE "..slots(first,n).." > "..slots(to,n),
      n>1 and self:fxGapText(tr,gap) or d.label,true
  end
  return title,detail,true
end

-- Let the actual destination carry the bright highlight. The header is
-- context for the drop, not another full-width destination.
function work:dropFrame()
  local d=self.cargo
  if not d then self.dropLine=nil;return end
  -- A chain reorder inside the deck grid does not need the rack to be visible.
  if self.right or not self:same() or d.project~=self.proj or (not self.rackWide and d.kind~="MOVE FX") or
     (d.focused and d.kind~="SAMPLE" and (GFX.getchar(65537)&2)==0) then
    self:clearDrop();drag_mode=nil;return
  end
  self:dropMotion(d)
  if d.src and (not self:validTrack(d.src) or d.trackId~=guidOf(d.src) or
      d.kind=="ROUTE" and self:target()~=d.src) then
    self:clearDrop();drag_mode=nil
    return self:notice("TRACK CHANGED")
  end
  if not self.down then
    self:clearDrop(true)
  end
  if not d.moved then
    if not self.down and d.kind=="SAMPLE" then
      if d.basketSlot and self.basketSampleClick then self:basketSampleClick(d)
      else self:listen(d.data,0) end
    end
    if not self.down and self:validTrack(d.src) then
      if d.kind=="ROUTE" then self:routeDropPreview(d.data,d.src)
      elseif d.kind=="SEND" then
        if d.selectTrack then d.selectTrack() else self:chooseTrack(d.src,d.shift) end
      elseif d.kind=="COPY FX" and self:target()==d.src then
        local idx=self:fxResolve(d.src,d.guid,d.data)
        if idx then self:fx(d.src,idx,"show",d.guid) else self:notice("FX CHANGED") end
      end
    end
    return
  end
  -- A basket slot carried over another slot stays in the tray; the shelf
  -- draws the swap target and commits the exchange on release.
  if d.kind=="SAMPLE" and d.basketSlot and d.basketOver and self.down then
    self:hideClip()
    local from,to=d.basketSlot,d.basketTarget
    local line=from==to and "SAME SLOT / CANCEL" or
      (self:projectBasket().slots[to] and string.format("SWAP SLOT %d <> %d",from,to)
        or string.format("MOVE SLOT %d > %d",from,to))
    self:dropBanner(line,d.label,from~=to)
    return
  end
  -- Losing the previewed row must not silently pick up its replacement.
  if d.shownDest and (not self:validTrack(d.shownDest) or guidOf(d.shownDest)~=d.shownDestId) then
    self:clearDrop();drag_mode=nil
    return self:notice("TRACK CHANGED")
  end
  local tr,pos,lane=self.dropRow
  local outside=GFX.mouse_x<0 or GFX.mouse_x>=GFX.w or GFX.mouse_y<0 or GFX.mouse_y>=GFX.h
  if outside then
    tr=nil
    if d.kind~="ROUTE" and d.kind~="FX RANGE" and not d.sidechain then tr,pos,lane=external() end
  end
  local multi=d.block and #d.block.ids>1
  if d.kind=="FX RANGE" and not d.groupAt then
    if self.down then
      d.shownTrack,d.shownGroup=nil,nil
      self:dropBanner("SELECT "..#d.block.ids.." FX","Drop on GROUP to make a rack",true)
    end
    return
  end
  if not self:validTrack(tr) or get_tr_num(tr,"IP_TRACKNUMBER",0)<=0 or
     (multi and tr~=d.src) or (d.src==tr and not d.groupAt and
      (d.kind~="MOVE FX" or not d.fxAt)) then tr=nil end
  local blocked=d.recording or (r.GetPlayState()&4)~=0
  if blocked then tr=nil end
  -- Releasing over a different row (or a different gap after a refresh)
  -- must not apply the gesture to an unpreviewed destination. Native
  -- drops outside the deck have their own point-in-time hit test.
  local changed
  if not outside and (self.singlePage or d.kind~="SAMPLE") then
    local id=tr and (guidOf(tr) or tr)
    -- In the column layout a single insertion follows the visible gap
    -- through a chain refresh. A change of destination track never does.
    local gap=(self.singlePage or multi or d.groupAt) and d.fxAt and d.fxAt.anchor or nil
    local group=d.groupAt and d.groupAt.id
    if self.down then
      -- The deck clears its drawing fields before each full repaint.
      if d.kind=="SEND" then d.shownDest,d.shownDestId=tr,guidOf(tr) end
      d.shownTrack,d.shownGap,d.shownGroup=id,gap,group
      d.shownBlock=d.groupAt and d.groupAt.reason or d.fxAt and d.fxAt.reason or self:sendHoverBlock(d,tr)
    elseif d.shownTrack~=id or d.shownGap~=gap or d.shownGroup~=group or
        d.kind=="SEND" and d.shownDest~=tr then
      changed=tr and d.shownTrack~=nil
      tr=nil
    end
  elseif self.down then
    d.shownTrack,d.shownGap,d.shownGroup,d.shownBlock=nil,nil,nil,nil
    d.shownDest,d.shownDestId=nil,nil
  end
  pos=pos or r.GetCursorPosition()
  if not self.down then
    if tr and d.shownBlock and d.kind~="ROUTE" and not d.sidechain and not outside then
      restoreScroll(d)
      self:notice(d.shownBlock)
      self:showDropResult(d.shownBlock,d.kind=="SEND" and pair(d.src,tr) or d.label,"warn")
    elseif tr and d.kind=="ROUTE" then self:routeDropPreview(d.data,d.src,tr)
    elseif tr and d.sidechain then self:openTrackRoute(d.src,tr)
    elseif tr and (d.groupAt or multi) then result(self,d,tr,self:finishChainDrop(d,tr))
    elseif tr then
      -- Native drops bind the track under the cursor. Internal drops keep
      -- the GUID displayed while held. Recheck both after ending audition.
      if d.kind=="SEND" then d.dstId=outside and guidOf(tr) or d.shownTrack end
      if self:cancelMix()==false then
        restoreScroll(d)
        self:showDropResult(self.msg or "CHECK AUDIO SOURCE",d.label,"warn")
        return
      end
      if outside and d.kind=="SAMPLE" then commit(self,d,tr,pos,lane)
      else result(self,d,tr,commit(self,d,tr,pos,lane)) end
    else
      restoreScroll(d)
      self:notice(blocked and "RECORDING" or changed and "TARGET CHANGED" or "DROP CANCELLED")
      self:showDropResult(self.msg,"",false)
    end
    return
  end
  local title=d.sidechain and "SIDECHAIN" or d.kind=="ROUTE" and d.label or d.kind
  if d.kind=="MOVE FX" and tr and tr~=d.src then title="COPY FX"
  elseif multi then title="MOVE "..#d.block.ids.." FX" end
  local line=title.."   "..(tr and (">  "..floor(get_tr_num(tr,"IP_TRACKNUMBER",0)).."  "..self:trackLabel(tr)) or
    (d.kind=="MOVE FX" and " / DRAG TO A GAP OR ANOTHER TRACK" or " / DRAG TO TRACK"))
  if tr and d.fxAt and (d.kind=="ADD FX" or d.kind=="MOVE FX") then
    if d.kind=="ADD FX" or tr==d.src then
      line=line.."   "..self:fxGapText(tr,d.fxAt.index)
    end
  end
  local label=multi and string.format("SLOTS %02d-%02d",d.block.first+1,d.block.first+#d.block.ids) or d.label
  if d.groupAt then
    line=blocked and "RECORDING" or d.groupAt.reason or d.groupAt.title
    if d.groupAt.reason then tr=nil end
  end
  if d.kind=="ROUTE" or d.sidechain then
    label=string.format("FROM %02d  %s",get_tr_num(d.src,"IP_TRACKNUMBER",0),self:trackLabel(d.src))
    if blocked then line="RECORDING" end
  end
  self.dropLine=line
  if d.kind=="SAMPLE" then
    if d.audio==nil and not blocked then
      d.audio=self:readSample(d.data) or false
      if d.audio then d.peaks=encode(d.audio.wave) end
    end
    if tr and d.audio then
      local m=self:sampleSyncModel(d.audio,d.data,{pos=pos,placement=true})
      d.syncModel=m
      local bars=r.format_timestr_pos and r.format_timestr_pos(pos,"",2)
      line=line.."  /  "..(bars and (bars.."  /  ") or "")..string.format("%.3f",pos).." S"
      if lane then line=line.."  /  LANE "..(lane+1) end
      line=line.."  /  "..self:sampleDropLabel(m)
      showClip(self,d,tr,pos,lane,m)
    else
      d.syncModel=nil
      self:hideClip()
      if blocked then line="RECORDING"
      elseif not d.audio then line="CANNOT OPEN AUDIO"
      elseif outside then line="NO TARGET  /  RELEASE TO CANCEL" end
    end
    self.dropLine=line
    if self.singlePage and not outside then
      -- A native floating tooltip here obscures two or three destinations
      -- in a short window. Retire it when crossing back from Arrange.
      if self.ghostActive and r.TrackCtl_SetToolTip then
        r.TrackCtl_SetToolTip("",0,0,false)
        self.ghostActive,d.tip=nil,nil
      end
    elseif r.TrackCtl_SetToolTip and r.GetMousePosition then
      local x,y=r.GetMousePosition()
      -- The destination label already includes the tempo-adjusted length.
      local duration=d.audio and not d.syncModel and string.format("  [%.2f s]",d.audio.duration) or ""
      local tip=line..duration.."\n"..d.label
      if x~=d.tipX or y~=d.tipY or tip~=d.tip then
        r.TrackCtl_SetToolTip(tip,x+16,y+(onMac and 26 or 22),false)
        d.tipX,d.tipY,d.tip=x,y,tip
        self.ghostActive=true
      end
    end
  end
  if d.kind=="SAMPLE" and self.singlePage and not outside then
    -- The native tooltip carries full position and tempo details. In the
    -- pocket strip give the track and the effective length first priority.
    local m=d.syncModel
    if tr and m then
      local duration=string.format("%.2f s",m.effectiveDuration or d.audio.duration)
      local detail=(m.fallback or m.active or m.changed) and self:sampleDropLabel(m) or duration.."    "..label
      self:dropBanner("INSERT  TR "..number(tr),detail,true)
    elseif blocked or not d.audio then self:dropBanner(line,label,false)
    else self:dropBanner("SAMPLE","Drop on a track or in Arrange","quiet") end
  elseif d.kind=="SAMPLE" then self:dropBanner(line,label,tr and d.audio)
  else self:dropBanner(preview(self,d,tr,line,label)) end
end
end
