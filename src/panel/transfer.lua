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
local function placeAudio(tr,row,pos,lane)
  local source=r.PCM_Source_CreateFromFile(row.path)
  if not source then return "CANNOT OPEN AUDIO" end
  local length,qn=r.GetMediaSourceLength(source)
  if qn or not length or length<=0 then r.PCM_Source_Destroy(source);return "UNSUPPORTED AUDIO" end
  local item=r.AddMediaItemToTrack(tr)
  local take=item and r.AddTakeToMediaItem(item)
  if not take or not r.SetMediaItemTake_Source(take,source) then
    if item then r.DeleteTrackMediaItem(tr,item) end
    r.PCM_Source_Destroy(source)
    return "CANNOT ADD AUDIO"
  end
  r.SetMediaItemInfo_Value(item,"D_POSITION",pos)
  r.SetMediaItemInfo_Value(item,"D_LENGTH",length)
  if lane then r.SetMediaItemInfo_Value(item,"I_FIXEDLANE",lane) end
  r.GetSetMediaItemTakeInfo_String(take,"P_NAME",row.name,true)
  work:refreshPeaks(item,take)
  r.UpdateItemInProject(item)
  return nil,"Insert audio"
end

-- Check explicit sends and enabled folder/master paths before adding a send.
local function sendError(src,dst)
  if src==dst then return "SAME TRACK" end
  for i=0,r.GetTrackNumSends(src,0)-1 do
    if r.GetTrackSendInfo_Value(src,0,i,"P_DESTTRACK")==dst then return "SEND EXISTS" end
  end
  local queue,seen={dst},{}
  while #queue>0 do
    local t=table.remove(queue)
    if t==src then return "FEEDBACK BLOCKED" end
    if not seen[t] then
      seen[t]=true
      for j=0,r.GetTrackNumSends(t,0)-1 do
        queue[#queue+1]=r.GetTrackSendInfo_Value(t,0,j,"P_DESTTRACK")
      end
      if get_tr_num(t,"B_MAINSEND",0)>0 then queue[#queue+1]=r.GetParentTrack(t) end
    end
  end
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
    err,undo=placeAudio(tr,d.data,pos,lane)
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
local function showClip(self,d,tr,pos,lane)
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
  local right,bottom=max(left+3,edge(x+d.audio.duration*zoom)),edge(y+height)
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
    if not self.down and d.kind=="SAMPLE" then self:listen(d.data,0) end
    if not self.down and self:validTrack(d.src) then
      if d.kind=="SEND" then self:chooseTrack(d.src,d.shift)
      elseif d.kind=="COPY FX" and self:target()==d.src then
        local idx=self:fxResolve(d.src,d.guid,d.data)
        if idx then self:fx(d.src,idx,"show",d.guid) else self:notice("FX CHANGED") end
      end
    end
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
      local bars=r.format_timestr_pos and r.format_timestr_pos(pos,"",2)
      line=line.."   "..(bars and (bars.."  /  ") or "")..string.format("%.3f",pos).." S"
      if lane then line=line.."  /  LANE "..(lane+1) end
      showClip(self,d,tr,pos,lane)
    else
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
