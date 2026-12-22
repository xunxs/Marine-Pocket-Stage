-- Compare is scoped to one selected item. The host stays in charge of
-- transport, repeat, fades, take rate, gain, track FX and send routing.
do
local r=reaper
local function target(self)
  if not self:same() or not r.CountSelectedMediaItems or r.CountSelectedMediaItems(0)~=1 then return end
  local item=r.GetSelectedMediaItem(0,0)
  local take=item and r.GetActiveTake(item)
  if not take or r.TakeIsMIDI(take) then return end
  local source=r.GetMediaItemTake_Source(take)
  if source then return item,take,source end
end
local function locked(item)
  return (math.floor(r.GetMediaItemInfo_Value(item,"C_LOCK"))&1)~=0
end
local function filename(path) return path:match("[^/\\]+$") or path end
function work:selectedAudioName()
  local _,take=target(self)
  return take and r.GetTakeName(take)
end
function work:mixTime(s)
  local m=self.compare
  if not m or not s or (r.GetPlayState()&1)==0 then return end
  local active
  if m.token then active=m.candidate else active=m.original end
  if not active or active.path~=s.path then return end
  if r.GetTakeNumStretchMarkers and r.GetTakeNumStretchMarkers(m.take)>0 then return end
  local t=r.GetPlayPosition()-r.GetMediaItemInfo_Value(m.item,"D_POSITION")
  if t<0 or t>=r.GetMediaItemInfo_Value(m.item,"D_LENGTH") then return end
  t=t*r.GetMediaItemTakeInfo_Value(m.take,"D_PLAYRATE")+r.GetMediaItemTakeInfo_Value(m.take,"D_STARTOFFS")
  local duration=s.duration
  if not duration or duration<=0 then return end
  if r.GetMediaItemInfo_Value(m.item,"B_LOOPSRC")==1 then t=t%duration end
  if t<duration then return t end
end
function work:locateItem()
  local _,_,source=target(self)
  if not source then return self:notice("SELECT ONE AUDIO ITEM") end
  for i=1,16 do
    local parent=r.GetMediaSourceParent(source)
    if not parent then break end
    source=parent
  end
  local path=r.GetMediaSourceFileName(source)
  if not path or not path:find("[/\\]") or not r.file_exists(path) then return self:notice("SOURCE OFFLINE") end
  if self.scan then return self:notice("READING FOLDER") end
  self:cancelMix()
  if self.directory then self:revealSample({path=path})
  else self:fileFolder(path:match("^(.*[/\\])"),false,path) end
end
function work:startMix()
  if not r.MarineDeck_Compare then return self:notice("RESTART WITH NEW DECK") end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  local item,take,source=target(self)
  if not source then return self:notice("SELECT ONE AUDIO ITEM") end
  if locked(item) then return self:notice("ITEM LOCKED") end
  if r.GetMediaSourceParent(source) or r.GetMediaSourceNumChannels(source)>2 then
    return self:notice("USE PLAIN MONO / STEREO")
  end
  local path=r.GetMediaSourceFileName(source)
  if not path or path=="" or not r.file_exists(path) then return self:notice("SOURCE OFFLINE") end
  self:stopSample()
  local name=filename(path)
  -- Keep the original's own name, duration and envelope. It must remain
  -- available while B is auditioned and when switching back to A.
  local original=self:readSample({path=path,name=name},true)
  if not original then original={path=path,name=name} end
  if not original.duration then
    local length,beats=r.GetMediaSourceLength(source)
    if length and not beats and length>0 then original.duration=length end
  end
  original.duration=original.duration or 0
  self.compare={item=item,take=take,source=source,path=path,name=name,original=original,
    candidate=self.sample and self.sample.path~=path and self.sample or nil}
  self:notice("PLAY PROJECT / PICK B")
end
function work:originalMix()
  local m=self.compare
  if m and m.token then
    if r.MarineDeck_Compare("",m.token,0)~=0 then return false end
    m.token=nil
    self.rackNext=nil
  end
  return true
end
function work:cancelMix()
  if not self.compare then return end
  local ok=self:originalMix()
  self.compare,self.rackNext=nil,nil
  if not ok then self:notice("CHECK AUDIO SOURCE") end
end
function work:checkMix()
  local m=self.compare
  if not m then return false end
  local item,take,source=target(self)
  if item==m.item and take==m.take and (r.GetPlayState()&4)==0 and not locked(item) and
    ((m.token and r.MarineDeck_Compare("",m.token,2)==m.token) or (not m.token and source==m.source)) then
    return true
  end
  self:cancelMix()
  self:notice("COMPARISON ENDED")
  return false
end
function work:auditionMix(row)
  if not self:checkMix() then return end
  local m=self.compare
  local s=self:selectSample(row)
  if not s then self:originalMix();return end
  if s.path==m.path then self:originalMix();self:notice("ORIGINAL SAMPLE");return end
  if s.duration<=r.GetMediaItemTakeInfo_Value(m.take,"D_STARTOFFS") then
    self:originalMix();self:notice("SHORTER THAN OFFSET");return
  end
  local token=r.MarineDeck_Compare(s.path,m.token or 0,1)
  if token<=0 then self:originalMix();self:notice("CANNOT COMPARE FILE");return end
  m.token,m.candidate=token,s
  self.msg=nil
  self.rackNext=nil
end
function work:applyMix()
  if not self:checkMix() or not self.compare.token then return end
  local m=self.compare
  local row=m.candidate
  -- End the transient comparison before beginning an undo snapshot.
  if not self:originalMix() or not self:checkMix() then return end
  local source=r.PCM_Source_CreateFromFile(row.path)
  if not source then return self:notice("SOURCE OFFLINE") end
  local length,beats=r.GetMediaSourceLength(source)
  if beats or length~=row.duration or r.GetMediaSourceNumChannels(source)>2 or
    length<=r.GetMediaItemTakeInfo_Value(m.take,"D_STARTOFFS") then
    r.PCM_Source_Destroy(source);return self:notice("CHECK SOURCE / OFFSET")
  end
  local _,name=r.GetSetMediaItemTakeInfo_String(m.take,"P_NAME","",false)
  r.Undo_BeginBlock2(0)
  local ok=r.SetMediaItemTake_Source(m.take,source)
  if ok then
    r.PCM_Source_Destroy(m.source)
    if name==m.name or name=="" then r.GetSetMediaItemTakeInfo_String(m.take,"P_NAME",row.name,true) end
    r.UpdateItemInProject(m.item)
  else r.PCM_Source_Destroy(source) end
  r.Undo_EndBlock2(0,"MARINE: Replace selected sample",4)
  self.compare,self.rackNext=nil,nil
  if not ok then return self:notice("REPLACE FAILED") end
  self:refreshPeaks(m.item,m.take)
  r.UpdateArrange()
  self:notice("SAMPLE REPLACED")
end

end
