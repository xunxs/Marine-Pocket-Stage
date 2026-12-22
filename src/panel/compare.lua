-- Compare is scoped to one selected item. The host stays in charge of
-- transport, repeat, fades, take rate, gain, track FX and send routing.
-- MATCH compensates only candidate B's audition level: it measures the
-- pre-FX source RMS of both sides over one declared window and sends the
-- trim to the temporary audition Trial. No take, track or project
-- gain is written, and restoring A drops the trim with the Trial.
do
local r=reaper
local ns="MarinePocketStage4"
local MATCH_WINDOW_MS=5000
local MATCH_GATE_DB=-70
local MATCH_CUT_DB=-48
local MATCH_BOOST_DB=12
local MATCH_ERROR=-32768
local MATCH_SILENT=-32767
local function matchApi()
  return r.MarineDeck_CompareLevel~=nil and r.MarineDeck_CompareTrim~=nil
end
local function newMatch()
  local on=true
  if r.GetExtState then on=r.GetExtState(ns,"auditionMatch")~="0" end
  return {
    available=matchApi(), on=on, write=false, state="IDLE",
    algorithm="RMS", windowMs=MATCH_WINDOW_MS, usedMs=0, startMs=0,
    gateDb=MATCH_GATE_DB, cutDb=MATCH_CUT_DB, boostDb=MATCH_BOOST_DB,
    measured="pre-fx", outputStage="post-fx", outputMethod="Track_GetPeakInfo",
    gainDb=nil, appliedDb=0, originalDb=nil, candidateDb=nil, outputDb=nil,
    needDb=nil, residualDb=nil, limited=false,
  }
end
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
-- Observed post-FX track peak, for display only. Never fed into the trim.
local function trackOutputDb(item)
  if not (r.GetMediaItem_Track and r.Track_GetPeakInfo) then return nil end
  local ok,tr=pcall(r.GetMediaItem_Track,item)
  if not ok or not tr then return nil end
  local okL,l=pcall(r.Track_GetPeakInfo,tr,0)
  local okR,rr=pcall(r.Track_GetPeakInfo,tr,1)
  if not okL then return nil end
  local peak=max(abs(l or 0),abs((okR and rr) or 0))
  if peak<=1e-9 then return -math.huge end
  return 20*log(peak)/LN10
end
function work:matchOutput(m)
  local mm=m and m.match
  if mm then mm.outputDb=trackOutputDb(m.item) end
end
function work:matchMeasure(m)
  local mm=m and m.match
  if not mm then return end
  mm.gainDb,mm.needDb,mm.residualDb,mm.limited=nil,nil,nil,false
  if not mm.available then mm.state="UNAVAILABLE"; return end
  local cand=m.candidate
  if not cand then mm.state="NO CANDIDATE"; return end
  local offset=r.GetMediaItemTakeInfo_Value(m.take,"D_STARTOFFS") or 0
  if offset<0 then offset=0 end
  local od=(m.original and m.original.duration) or 0
  local cd=cand.duration or 0
  -- One shared window: from the take start offset, capped at 5 s and at
  -- the shorter remaining source length so both sides measure alike.
  local span=min(MATCH_WINDOW_MS/1000,od-offset,cd-offset)
  if not (span>0) or span*1000<1 then mm.state="NO WINDOW";mm.usedMs=0;return end
  local startMs=floor(offset*1000+.5)
  local usedMs=max(1,floor(span*1000+.5))
  mm.startMs,mm.usedMs=startMs,usedMs
  m.levels=m.levels or {}
  local cache=m.levels
  local function level(path)
    if not path then return nil end
    local key=path.."|"..startMs.."|"..usedMs
    local hit=cache[key]
    if hit~=nil then if hit==false then return nil end return hit end
    local ok,rv=pcall(r.MarineDeck_CompareLevel,path,startMs,usedMs)
    if not ok or type(rv)~="number" then cache[key]=false;return nil end
    rv=floor(rv)
    if rv==MATCH_ERROR then cache[key]=false;return nil end
    local db=rv==MATCH_SILENT and -math.huge or rv/100
    cache[key]=db
    return db
  end
  local a,b=level(m.path),level(cand.path)
  mm.originalDb,mm.candidateDb=a,b
  -- Pre-FX source RMS is now known for both sides. Post-FX meter values
  -- are deliberately not consulted for the gain.
  if a==nil or b==nil then mm.state="MEASURE FAILED";return end
  local aSilent,bSilent=a<=MATCH_GATE_DB,b<=MATCH_GATE_DB
  if aSilent and bSilent then
    mm.gainDb,mm.state=0,"SILENT"
  elseif aSilent then
    mm.gainDb,mm.state=0,"A SILENT"
  elseif bSilent then
    mm.gainDb,mm.state=0,"B SILENT"
  else
    local need=a-b
    local gain=floor(clamp(need,MATCH_CUT_DB,MATCH_BOOST_DB)*100+.5)/100
    mm.needDb=need
    mm.gainDb=gain
    mm.residualDb=(b+gain)-a
    mm.limited=abs(need-gain)>0.01
    mm.state=not mm.limited and "MATCHED" or
      (need>MATCH_BOOST_DB and "BOOST LIMITED" or "CUT LIMITED")
  end
  self:matchOutput(m)
end
function work:matchApply(m)
  local mm=m and m.match
  if not mm then return end
  mm.appliedDb=0
  if not mm.available or not m.token then return end
  local want=(mm.on and mm.gainDb) and mm.gainDb or 0
  local centi=floor(want*100+.5)
  local ok,rv=pcall(r.MarineDeck_CompareTrim,m.token,centi)
  if not ok or type(rv)~="number" or floor(rv)==MATCH_ERROR then
    mm.state="TRIM FAILED"
    return
  end
  mm.appliedDb=floor(rv)/100
end
function work:matchRefresh(m)
  local mm=m and m.match
  if not mm then return end
  if not mm.available then
    mm.state,mm.appliedDb="UNAVAILABLE",0
    self:matchOutput(m)
    return
  end
  if not mm.on then
    mm.state="OFF"
    self:matchApply(m)
    self:matchOutput(m)
    return
  end
  self:matchMeasure(m)
  self:matchApply(m)
  self:matchOutput(m)
end
function work:toggleMatch()
  local m=self.compare
  if not m or not m.match then return end
  local mm=m.match
  if not mm.available then return self:notice("MATCH NEEDS NEW DECK") end
  mm.on=not mm.on
  if r.SetExtState then r.SetExtState(ns,"auditionMatch",mm.on and "1" or "0",true) end
  self:matchRefresh(m)
  self.rackNext=nil
end
function work:matchReport()
  local m=self.compare
  return m and m.match or nil
end
function work:selectedAudioName()
  local _,take=target(self)
  return take and r.GetTakeName(take)
end
function work:mixTime(s)
  local m=self.compare
  if not m or not s or (r.GetPlayState()&1)==0 then return end
  local active
  if m.token then active=m.candidate else active=m.original end
  if not self:sameSample(active,s) then return end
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
  local m=self.compare
  self.compare={item=item,take=take,source=source,path=path,name=name,original=original,
    candidate=self.sample and not self:sameSample(self.sample,{path=path}) and self.sample or nil,
    match=newMatch()}
  self:matchRefresh(self.compare)
  self:notice("PLAY PROJECT / PICK B")
end
function work:originalMix()
  local m=self.compare
  if m and m.token then
    if r.MarineDeck_Compare("",m.token,0)~=0 then return false end
    m.token=nil
    if m.match then m.match.appliedDb=0 end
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
    self:matchOutput(m)
    return true
  end
  self:cancelMix()
  self:notice("COMPARISON ENDED")
  return false
end
function work:auditionMix(row)
  if not self:checkMix() then return end
  local m=self.compare
  -- Choosing the original source again returns to A; it is not a new B
  -- candidate and must not replace the last candidate identity.
  if row and row.path and self:sameSample(row,{path=m.path}) then
    self:originalMix();self:notice("ORIGINAL SAMPLE");return
  end
  local s=self:selectSample(row)
  if not s then self:originalMix();return end
  if self:sameSample(s,{path=m.path}) then self:originalMix();self:notice("ORIGINAL SAMPLE");return end
  if s.duration<=r.GetMediaItemTakeInfo_Value(m.take,"D_STARTOFFS") then
    self:originalMix();self:notice("SHORTER THAN OFFSET");return
  end
  local token=r.MarineDeck_Compare(s.path,m.token or 0,1)
  if token<=0 then self:originalMix();self:notice("CANNOT COMPARE FILE");return end
  m.token,m.candidate=token,s
  self:matchRefresh(m)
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
