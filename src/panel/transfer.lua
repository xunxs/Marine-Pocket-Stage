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
local WRITE_MODES={[2]=true,[3]=true,[4]=true}
local function guidOf(t) return t and r.GetTrackGUID and r.GetTrackGUID(t) or nil end
local function channelOffset(v)
  if type(v)~="number" or v~=v or v<0 or v~=floor(v) then return 0 end
  v=v%1024
  if v>=2 then return v end
  return 0
end
local function sendOffset(tr,cat,idx,key)
  if not r.GetTrackSendInfo_Value then return 0 end
  local ok,v=pcall(r.GetTrackSendInfo_Value,tr,cat,idx,key)
  if not ok then return 0 end
  return channelOffset(v)
end
local function pairName(off) return (off+1).."/"..(off+2) end

-- Check explicit sends and enabled folder/master paths before adding a send.
local function sendError(src,dst,opts)
  if not src or not dst then return "TRACK NOT FOUND" end
  if src==dst then return "SAME TRACK" end
  if not r.GetTrackNumSends or not r.GetTrackSendInfo_Value then return "ROUTING WRITE UNAVAILABLE" end
  opts=opts or {}
  local dstChan=opts.dstChan or 0
  local srcChan=opts.srcChan or 0
  local side=opts.sidechain or dstChan>=2 or srcChan>=2
  for i=0,r.GetTrackNumSends(src,0)-1 do
    if r.GetTrackSendInfo_Value(src,0,i,"P_DESTTRACK")==dst and
       sendOffset(src,0,i,"I_DSTCHAN")==dstChan and sendOffset(src,0,i,"I_SRCCHAN")==srcChan then
      return side and "SIDECHAIN EXISTS" or "SEND EXISTS"
    end
  end
  local queue,seen={dst},{}
  while #queue>0 do
    local t=table.remove(queue)
    if t==src then return "FEEDBACK BLOCKED" end
    if t and not seen[t] then
      seen[t]=true
      for j=0,r.GetTrackNumSends(t,0)-1 do
        local d=r.GetTrackSendInfo_Value(t,0,j,"P_DESTTRACK")
        if d then queue[#queue+1]=d end
      end
      if r.GetParentTrack and get_tr_num(t,"B_MAINSEND",0)>0 then
        local p=r.GetParentTrack(t)
        if p then queue[#queue+1]=p end
      end
    end
  end
end

-- Creation follows the same recording and automation-write guards as R01.
function work:routeWriteBlocked(tr)
  if (r.GetPlayState()&4)~=0 then return "RECORDING" end
  if r.GetGlobalAutomationOverride then
    local g=r.GetGlobalAutomationOverride()
    if WRITE_MODES[g] then return "AUTOMATION WRITE" end
    if g>=0 then return nil end
  end
  if tr and WRITE_MODES[get_tr_num(tr,"I_AUTOMODE",0)] then return "AUTOMATION WRITE" end
  return nil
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
  local required=math.max(current,d+2)
  if plan.kind=="sidechain" then required=math.max(required,4) end
  if required%2==1 then required=required+1 end
  return current,required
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
    srcIndex=srcIndex,srcId=guidOf(src),
    dst=(not plan.newTrack) and dst or nil,dstValid=dstValid,
    dstName=plan.newTrack and (plan.name or "FX RETURN") or
      (dstValid and self:trackLabel(dst) or "TRACK REMOVED"),
    dstIndex=dstIndex,dstId=(not plan.newTrack and dst) and guidOf(dst) or nil,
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
    info.pluginHint="TARGET PLUGIN: SET AUX / KEY INPUT TO "..info.dstPair.."   /   MAIN OUTPUT STAYS 1/2"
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
       not r.CountTracks or not r.GetTrack or not r.GetSetMediaTrackInfo_String then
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

function work:confirmRoutePlan(plan)
  local err=self:routePlanCheck(plan)
  if err then return nil,err end
  local src=plan.src
  local side=plan.kind=="sidechain"
  local dst=plan.dst
  local newTr,createdSend,oldNchan
  local changedChan=false
  local fail
  local current,required=planChannels(self,plan)
  if plan.newTrack then
    local oldCount=r.CountTracks(0)
    if r.InsertTrackAtIndex then
      r.InsertTrackAtIndex(oldCount,false)
    else
      r.InsertTrackInProject(0,oldCount,0)
    end
    if r.CountTracks(0)~=oldCount+1 then fail="TRACK CREATE FAILED"
    else
      newTr=r.GetTrack(0,oldCount)
      if not newTr or not self:validTrack(newTr) then fail="TRACK CREATE FAILED" end
    end
    if not fail then
      local name=plan.name or "FX RETURN"
      if not r.GetSetMediaTrackInfo_String(newTr,"P_NAME",name,true) then
        fail="TRACK NAME FAILED"
      elseif tonumber(get_tr_num(newTr,"B_MAINSEND",1))~=1 and r.SetMediaTrackInfo_Value then
        r.SetMediaTrackInfo_Value(newTr,"B_MAINSEND",1)
      end
    end
    if not fail then dst=newTr end
  end
  if not fail and not plan.newTrack and required>current then
    oldNchan=get_tr_num(dst,"I_NCHAN",2)
    changedChan=true
    r.SetMediaTrackInfo_Value(dst,"I_NCHAN",required)
    if floor(tonumber(get_tr_num(dst,"I_NCHAN",2)) or 0)~=required then
      fail="CHANNEL WRITE FAILED"
    end
  end
  if not fail then
    local before=r.GetTrackNumSends(src,0)
    local idx=r.CreateTrackSend(src,dst)
    if type(idx)~="number" or idx<0 or r.GetTrackNumSends(src,0)~=before+1 then
      fail="SEND FAILED"
    else
      createdSend=idx
      if r.GetTrackSendInfo_Value(src,0,idx,"P_DESTTRACK")~=dst then
        fail="SEND FAILED"
      end
    end
  end
  if not fail then
    local dstChan=side and (plan.dstChan or 2) or 0
    local srcChan=side and (plan.srcChan or 0) or 0
    local mode=plan.mode or 0
    local function set(key,value)
      if not r.SetTrackSendInfo_Value(src,0,createdSend,key,value) then return false end
      local v=r.GetTrackSendInfo_Value(src,0,createdSend,key)
      if type(v)~="number" or v~=floor(v) or floor(v)~=value then return false end
      return true
    end
    if not set("I_SRCCHAN",srcChan) then fail="SEND MAPPING FAILED"
    elseif not set("I_DSTCHAN",dstChan) then fail="SEND MAPPING FAILED"
    elseif not set("I_SENDMODE",mode) then fail="SEND MODE FAILED"
    elseif side and not set("I_MIDIFLAGS",31) then fail="SEND MAPPING FAILED"
    elseif side and floor(tonumber(get_tr_num(dst,"I_NCHAN",2)) or 0)<(plan.dstChan or 2)+2 then
      fail="CHANNEL WRITE FAILED"
    end
  end
  if fail then
    if createdSend and r.RemoveTrackSend then pcall(r.RemoveTrackSend,src,0,createdSend) end
    if changedChan and oldNchan and r.SetMediaTrackInfo_Value then
      pcall(r.SetMediaTrackInfo_Value,dst,"I_NCHAN",oldNchan)
    end
    if newTr and r.DeleteTrack then pcall(r.DeleteTrack,newTr) end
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
  local info=self:routePlanInfo(plan)
  if newTr then dst=newTr end
  return {src=src,dst=dst,newTrack=newTr,index=createdSend,kind=plan.kind,plan=plan,
    srcPair=info.srcPair,dstPair=info.dstPair,
    requiredChannels=required,currentChannels=current,addChannels=info.addChannels}
end

local function commit(self,d,tr,pos,lane)
  if not self:same() or not self:validTrack(tr) or not self:validTrack(d.src or tr) then
    return self:notice("DROP CANCELLED")
  end
  if (r.GetPlayState()&4)~=0 or d.recording then return self:notice("RECORDING") end
  local err,undo,done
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
      local ok,msg=self:fxMove(d.src,srcIdx,final)
      if ok then undo="Move FX" else err=msg end
      done="MOVE FX"
    else
      local ok,msg=self:fxCopy(d.src,srcIdx,tr)
      if ok then undo="Copy FX" else err=msg end
      done="COPY FX"
    end
  elseif d.kind=="SEND" then
    err=sendError(d.src,tr)
    if not err then
      if r.CreateTrackSend(d.src,tr)>=0 then undo="Create send" else err="SEND FAILED" end
    end
  else
    return
  end
  if undo then
    r.Undo_OnStateChangeEx2(0,"MARINE - "..undo,-1,-1)
    r.UpdateArrange()
    self.rackNext,self.index=nil,nil
  end
  self:notice(err or ((done or d.kind).." OK"))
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
function work:clearDrop()
  self.cargo=nil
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
  self.cargo={kind=kind,src=src,data=data,label=label,x=self.x,y=self.y,shift=self.shift,
      guid=id,recording=(r.GetPlayState()&4)~=0}
  drag_mode="transfer"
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
function work:dropFrame()
  local d=self.cargo
  if not d then self.dropLine=nil;return end
  -- A chain reorder inside the deck grid does not need the rack to be visible.
  if self.right or not self:same() or (not self.rackWide and d.kind~="MOVE FX") then
    self:clearDrop();drag_mode=nil;return
  end
  if abs(self.x-d.x)+abs(self.y-d.y)>=6 then d.moved=true end
  if not self.down then self:clearDrop() end
  if not d.moved then
    if not self.down and d.kind=="SAMPLE" then
      if d.basketSlot and self.basketSampleClick then self:basketSampleClick(d)
      else self:listen(d.data,0) end
    end
    if not self.down and self:validTrack(d.src) then
      if d.kind=="SEND" then self:chooseTrack(d.src,d.shift)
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
    local line=from==to and "BASKET   SAME SLOT / RELEASE CANCEL" or
      string.format("BASKET   SWAP SLOT %d <> SLOT %d",from,to or from)
    local w=fit.rectW
    rect(10,260,w-20,25,MINT)
    self:text(line.."    /    "..d.label,19,269,w-38,DEEP)
    return
  end
  local tr,pos,lane=self.dropRow
  local outside=GFX.mouse_x<0 or GFX.mouse_x>=GFX.w or GFX.mouse_y<0 or GFX.mouse_y>=GFX.h
  if outside then tr,pos,lane=external() end
  if not self:validTrack(tr) or get_tr_num(tr,"IP_TRACKNUMBER",0)<=0 or
     (d.src==tr and (d.kind~="MOVE FX" or not d.fxAt)) then tr=nil end
  local blocked=d.recording or (r.GetPlayState()&4)~=0
  if blocked then tr=nil end
  pos=pos or r.GetCursorPosition()
  if not self.down then
    if tr then self:cancelMix();commit(self,d,tr,pos,lane)
    else self:notice(blocked and "RECORDING" or "DROP CANCELLED") end
    return
  end
  local line=d.kind.."   "..(tr and (">  "..floor(get_tr_num(tr,"IP_TRACKNUMBER",0)).."  "..self:trackLabel(tr)) or
    (d.kind=="MOVE FX" and " / DRAG TO A GAP OR ANOTHER TRACK" or " / DRAG TO TRACK"))
  if tr and d.fxAt and (d.kind=="ADD FX" or d.kind=="MOVE FX") then
    if d.kind=="ADD FX" or tr==d.src then
      line=line.."   "..self:fxGapText(tr,d.fxAt.index)
    else
      line=line.."   COPY"
    end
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
    if r.TrackCtl_SetToolTip and r.GetMousePosition then
      local x,y=r.GetMousePosition()
      local duration=d.audio and string.format("  [%.2f s]",d.audio.duration) or ""
      local tip=line..duration.."\n"..d.label
      if x~=d.tipX or y~=d.tipY or tip~=d.tip then
        r.TrackCtl_SetToolTip(tip,x+16,y+(onMac and 26 or 22),false)
        d.tipX,d.tipY,d.tip=x,y,tip
        self.ghostActive=true
      end
    end
  end
  local w=fit.rectW
  rect(10,260,w-20,25,tr and MINT or PINK_LL)
  self:text(line.."    /    "..d.label,19,269,w-38,DEEP)
end
end
