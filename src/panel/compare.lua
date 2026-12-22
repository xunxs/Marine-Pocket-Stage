-- Compare is scoped to one selected item. The host stays in charge of
-- transport, fades, take rate, gain, track FX and send routing.
-- MATCH compensates only candidate B's audition level: it measures the
-- pre-FX source RMS of both sides over one declared window and sends the
-- trim to the temporary audition Trial. No take, track or project
-- gain is written, and restoring A drops the trim with the Trial.
--
-- M03: APPLY follows one explicit replacement strategy:
--   KEEP      keep the original take offset, rate, length and fades
--   TRANSIENT align the candidate's first valid transient to the original's
--             (pre-fade 256-column peak envelope, -40 dBFS gate)
--   SYNC      follow the project tempo with the shared L03/L04 sync model
-- While a comparison is open the selected item span is looped temporarily;
-- cancel/apply/page change/project switch/close restore the user's range and
-- repeat state. Recording and automation-write modes protect every write.
do
local r=reaper
local ns="MarinePocketStage4"
local sampleSync=work.sampleSync
local MATCH_WINDOW_MS=5000
local MATCH_GATE_DB=-70
local MATCH_CUT_DB=-48
local MATCH_BOOST_DB=12
local MATCH_ERROR=-32768
local MATCH_SILENT=-32767
local TRANSIENT_DB=-40
local TRANSIENT_AMP=10^(TRANSIENT_DB/20)
local MODES={"keep","transient","sync"}
local MODE_LABEL={keep="KEEP",transient="TRANS",sync="SYNC"}
local MODE_NAME={keep="KEEP OFFSET",transient="ALIGN TRANSIENT",sync="SYNC TEMPO"}
local MODE_TIP={
  keep="REPLACE STRATEGY: KEEP ORIGINAL OFFSET / CLICK: NEXT",
  transient="REPLACE STRATEGY: ALIGN FIRST TRANSIENT (-40 dBFS 256-COLUMN PEAKS) / CLICK: NEXT",
  sync="REPLACE STRATEGY: SYNC TO PROJECT TEMPO (L03/L04 MODEL, PITCH OPTION) / CLICK: NEXT",
}
local function matchApi()
  return r.MarineDeck_CompareLevel~=nil and r.MarineDeck_CompareTrim~=nil
end
local function alignApi() return r.MarineDeck_CompareAlign~=nil end
local function newMatch()
  local on=true
  if r.GetExtState then on=r.GetExtState(ns,"auditionMatch")~="0" end
  return {
    available=matchApi(), on=on, write=false, state="IDLE",
    algorithm="RMS", windowMs=MATCH_WINDOW_MS, usedMs=0, startMs=0, candidateStartMs=0,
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
-- Item geometry. Offset/rate are the take's own fields; the strategy only
-- ever changes them through the explicit APPLY undo block.
local function itemPosition(item) return r.GetMediaItemInfo_Value(item,"D_POSITION") or 0 end
local function itemLength(item) return r.GetMediaItemInfo_Value(item,"D_LENGTH") or 0 end
local function takeOffset(take)
  local v=r.GetMediaItemTakeInfo_Value(take,"D_STARTOFFS")
  if type(v)~="number" or v~=v then return 0 end
  return v
end
local function takeRate(take)
  local v=r.GetMediaItemTakeInfo_Value(take,"D_PLAYRATE")
  if type(v)~="number" or v~=v or v<=0 then return 1 end
  return v
end
local function stretchCount(take)
  if not (r.GetTakeNumStretchMarkers and take) then return 0 end
  local ok,n=pcall(r.GetTakeNumStretchMarkers,take)
  if ok and type(n)=="number" and n>0 then return n end
  return 0
end
local function itemTrack(item)
  if not (r.GetMediaItem_Track and item) then return nil end
  local ok,tr=pcall(r.GetMediaItem_Track,item)
  if ok then return tr end
end
local function writeBlocked(self,m)
  if self.routeWriteBlocked then return self:routeWriteBlocked(m and itemTrack(m.item) or nil) end
  if (r.GetPlayState()&4)~=0 then return "RECORDING" end
end

-- First valid transient: the first of the declared 256-column mono peak
-- envelope above -40 dBFS (linear 0.01). The same 256-column peaks already
-- drawn as the waveform are used, so detection is deterministic, never
-- decodes more audio and needs no new host call. Item fade-in/out are not
-- baked into source peaks: both sides keep their item fades unchanged, so
-- aligning the source transient aligns what the fade then shapes.
local function firstTransient(s)
  local wave=s and s.wave
  local duration=s and s.duration
  if not wave or not duration or duration<=0 then return nil end
  local n=#wave
  if n<=0 then return nil end
  for i=1,n do
    local v=wave[i]
    if type(v)=="number" and v>=TRANSIENT_AMP then
      return (i-1)/n*duration,(i-1)/n,i,n
    end
  end
  return nil
end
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
-- Candidate source offset at the item start for the current replacement
-- strategy. KEEP/SYNC start at the take's own offset; TRANSIENT uses the
-- aligned offset. Match windows and the B playhead use the same value.
local function planOffset(m)
  local p=m and m.plan
  if p and p.ok and p.offset then return p.offset end
  return m and m.take and takeOffset(m.take) or 0
end
function work:matchMeasure(m)
  local mm=m and m.match
  if not mm then return end
  mm.gainDb,mm.needDb,mm.residualDb,mm.limited=nil,nil,nil,false
  if not mm.available then mm.state="UNAVAILABLE"; return end
  local cand=m.candidate
  if not cand then mm.state="NO CANDIDATE"; return end
  local offset=takeOffset(m.take) or 0
  if offset<0 then offset=0 end
  local candOffset=offset
  if m.plan and m.plan.ok and m.plan.mode~="keep" then
    candOffset=m.plan.offset or offset
    if candOffset<0 then candOffset=0 end
  end
  local od=(m.original and m.original.duration) or 0
  local cd=cand.duration or 0
  -- One shared window: from each side's item-start offset, capped at 5 s and
  -- at the shorter remaining source length. The two sides may start at
  -- different source offsets (TRANSIENT), but measure the same duration.
  local span=min(MATCH_WINDOW_MS/1000,od-offset,cd-candOffset)
  if not (span>0) or span*1000<1 then mm.state="NO WINDOW";mm.usedMs=0;return end
  local startMs=floor(offset*1000+.5)
  local candStartMs=floor(candOffset*1000+.5)
  local usedMs=max(1,floor(span*1000+.5))
  mm.startMs,mm.candidateStartMs,mm.usedMs=startMs,candStartMs,usedMs
  m.levels=m.levels or {}
  local cache=m.levels
  local function level(path,atMs)
    if not path then return nil end
    local key=path.."|"..atMs.."|"..usedMs
    local hit=cache[key]
    if hit~=nil then if hit==false then return nil end return hit end
    local ok,rv=pcall(r.MarineDeck_CompareLevel,path,atMs,usedMs)
    if not ok or type(rv)~="number" then cache[key]=false;return nil end
    rv=floor(rv)
    if rv==MATCH_ERROR then cache[key]=false;return nil end
    local db=rv==MATCH_SILENT and -math.huge or rv/100
    cache[key]=db
    return db
  end
  local a,b=level(m.path,startMs),level(cand.path,candStartMs)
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

-- M03 strategy plan. Returns {ok=true,...} or {ok=false,reason=...}.
-- Nothing here writes the project or take.
function work:comparePlan(m,cand,mode)
  mode=mode or (m and m.mode) or "keep"
  if not m then return {ok=false,mode=mode,reason="NO ITEM"} end
  local take=m.take
  local O0=takeOffset(take)
  local R0=takeRate(take)
  local L=itemLength(m.item)
  local P=itemPosition(m.item)
  if not take then return {ok=false,mode=mode,reason="NO TAKE"} end
  if mode~="keep" and stretchCount(take)>0 then
    return {ok=false,mode=mode,reason="STRETCHED TAKE"}
  end
  if not cand or not cand.path or not cand.duration or cand.duration<=0 then
    return {ok=false,mode=mode,pending=true,reason="PICK B"}
  end
  local cd=cand.duration
  if cd<=O0 then return {ok=false,mode=mode,reason="SHORTER THAN OFFSET"} end
  if mode=="transient" then
    if not alignApi() then return {ok=false,mode=mode,reason="UPDATE DECK"} end
    local original=m.original
    if not original or not original.wave or not cand.wave then
      return {ok=false,mode=mode,reason="NO WAVEFORM"}
    end
    local tB=firstTransient(cand)
    if not tB then return {ok=false,mode=mode,reason="NO TRANSIENT"} end
    local tA=firstTransient(original)
    local xA=0
    -- Only a transient inside the original item's audible source span can
    -- anchor the alignment; otherwise the item start is the anchor.
    if tA and tA>=O0 and tA<O0+L*R0-1e-9 then xA=(tA-O0)/R0 end
    local newOffset=tB-xA*R0
    local clamped=false
    if newOffset<0 then newOffset=0;clamped=true end
    if newOffset>=cd-1e-9 then return {ok=false,mode=mode,reason="OFFSET BEYOND SOURCE"} end
    if cd<=newOffset then return {ok=false,mode=mode,reason="SHORTER THAN OFFSET"} end
    local badge=string.format("TRANS O%.3f",newOffset)
    if clamped then badge=badge.." CLAMP" end
    return {ok=true,mode="transient",offset=newOffset,delta=newOffset-O0,mult=1,
      rateQ=100000,preserve=1,takeRate=R0,length=L,effective=cd,badge=badge,
      originalTransient=tA,candidateTransient=tB,anchor=xA,clamped=clamped,
      state="TRANSIENT ALIGNED"}
  elseif mode=="sync" then
    if not alignApi() then return {ok=false,mode=mode,reason="UPDATE DECK"} end
    if not (self.sampleSyncModel and self.sampleNativeSync) then
      return {ok=false,mode=mode,reason="NO STRETCH"}
    end
    local hasEx,stretch=self:sampleNativeSync()
    if not hasEx or not stretch then return {ok=false,mode=mode,reason="NO STRETCH"} end
    local row={path=cand.path,name=cand.name}
    local model=self:sampleSyncModel(cand,row,{sync=true,pos=P,native=stretch,placement=true})
    if not model then return {ok=false,mode=mode,reason="NO STRETCH"} end
    if model.fallback then return {ok=false,mode=mode,reason=model.reason or "NO STRETCH"} end
    if not model.active or not model.rate or model.rate<=0 then
      return {ok=false,mode=mode,reason=model.reason or "NO SYNC"}
    end
    -- A tempo change inside the item means one take rate cannot follow the
    -- project; refuse explicitly instead of silently syncing only the start.
    if self.tempoAt and L>1e-6 then
      local ta=self:tempoAt(P)
      local tb=self:tempoAt(P+L-1e-4)
      if ta and tb and abs(ta-tb)>0.01 then
        return {ok=false,mode=mode,reason="TEMPO CHANGE"}
      end
    end
    local R=model.rate
    local mult=R/R0
    if mult<0.125-1e-9 or mult>8+1e-9 then
      return {ok=false,mode=mode,reason="RATE RANGE"}
    end
    local delta=O0*(1/mult-1)
    local itemLengthAfter=(cd-O0)/R
    if itemLengthAfter<=0 then return {ok=false,mode=mode,reason="SHORTER THAN OFFSET"} end
    local preserve=model.preserve and 1 or 0
    local badge=string.format("SYNC %s>%s x%s %.2fS",
      sampleSync.fmtNum(model.sourceBpm),sampleSync.fmtNum(model.targetBpm),
      sampleSync.fmtRate(R),model.effectiveDuration or (cd/R))
    return {ok=true,mode="sync",offset=O0,delta=delta,mult=mult,
      rateQ=floor(mult*100000+.5),preserve=preserve,takeRate=R,length=itemLengthAfter,
      effective=model.effectiveDuration or (cd/R),badge=badge,model=model,
      changed=model.changed,state=model.changed and "SYNCED" or "SYNC 1.00X"}
  end
  return {ok=true,mode="keep",offset=O0,delta=0,mult=1,rateQ=100000,preserve=1,
    takeRate=R0,length=L,effective=cd,badge=string.format("KEEP O%.3f",O0),
    state="KEEP OFFSET"}
end
-- Apply the live plan to the native Trial. KEEP still resets an older
-- TRANSIENT/SYNC mapping when the user switches back while B is sounding.
function work:alignTrial(m)
  local p=m and m.plan
  if not m or not m.token then return true end
  if not p or not p.ok then return false end
  if not r.MarineDeck_CompareAlign then return p.mode=="keep" end
  local delta=p.delta or 0
  local deltaUs=math.floor(delta*1e6+0.5)
  local ok,ret=pcall(r.MarineDeck_CompareAlign,m.token,deltaUs,p.rateQ or 100000,p.preserve or 1)
  if not ok then return false end
  return ret==0 or ret==nil
end
function work:refreshPlan(m,reapply)
  if not m then return end
  m.mode=m.mode or "keep"
  local plan=self:comparePlan(m,m.candidate,m.mode)
  m.plan=plan
  if reapply and m.token and plan.ok then
    if not self:alignTrial(m) then
      self:originalMix()
      m.plan={ok=false,mode=m.mode,reason="ALIGN FAILED"}
    end
  end
  return plan
end
function work:compareModeInfo(m)
  local mode=(m and m.mode) or "keep"
  local label=MODE_LABEL[mode] or "KEEP"
  local tip=MODE_TIP[mode] or MODE_TIP.keep
  local plan=m and m.plan
  local status,kind
  if not m then status,kind="","dim"
  elseif not m.candidate then status,kind="PICK B","dim"
  elseif plan and plan.ok then status,kind=plan.badge,"ok"
  elseif plan then status,kind=plan.reason or "UNAVAILABLE","bad"
  else status,kind="--","dim" end
  if m and m.loop then status=status.." / LOOP"
  elseif m and m.loopBlocked then status=status.." / LOOP HELD" end
  return label,tip,status,kind,mode
end
function work:setCompareMode(mode)
  local m=self.compare
  if not m then return end
  if mode==m.mode then return end
  if mode~="keep" and not alignApi() then return self:notice("UPDATE DECK") end
  local plan=self:comparePlan(m,m.candidate,mode)
  if not plan.ok and not plan.pending then
    return self:notice(plan.reason or "UNAVAILABLE")
  end
  local oldMode,oldPlan=m.mode,m.plan
  m.mode,m.plan=mode,plan
  if m.token then
    if not self:alignTrial(m) then
      m.mode,m.plan=oldMode,oldPlan
      self:alignTrial(m)
      return self:notice("CANNOT ALIGN")
    end
    self:matchRefresh(m)
  end
  if plan.ok and plan.state and plan.state~="KEEP OFFSET" then self:notice(plan.state) end
  self.rackNext=nil
end
function work:cycleCompareMode(dir)
  local m=self.compare
  if not m then return end
  local i=1
  for k,v in ipairs(MODES) do if v==(m.mode or "keep") then i=k end end
  local step=dir and dir<0 and -1 or 1
  local try=((i-1+step)%#MODES)+1
  self:setCompareMode(MODES[try])
end

-- Temporary loop around the compared item's span. The user's own range and
-- repeat switch are captured in memory (never written to the project) and
-- restored on every exit path. Recording and automation-write modes never
-- receive a temporary write; a restore deferred by recording runs once the
-- transport stops recording.
function work:beginCompareLoop(m)
  if not m or not r.GetSet_LoopTimeRange2 then return end
  local P,L=itemPosition(m.item),itemLength(m.item)
  if not (L>0) then return end
  if self.loopTemp and self.restoreSectionLoop then self:restoreSectionLoop(true) end
  local a,b,on=0,0,0
  if self.range then a,b,on=self:range() end
  local blocked=writeBlocked(self,m)
  if blocked then m.loopBlocked=true;return end
  local t={proj=self.proj,a=P,b=P+L,origA=a,origB=b,origOn=on}
  m.loop=t
  self.compareLoop=t
  if abs(a-P)>1e-7 or abs(b-(P+L))>1e-7 or on~=1 then
    r.GetSet_LoopTimeRange2(0,true,true,P,P+L,false)
    if r.GetSetRepeatEx then r.GetSetRepeatEx(0,1) end
  end
end
function work:endCompareLoop(t)
  t=t or self.compareLoop
  if self.compare and self.compare.loop==t then self.compare.loop=nil end
  self.compareLoop=nil
  if not t then return end
  local sameProj=self:same() and t.proj==self.proj
  if not sameProj then
    if self.restoreProjectLoop then self:restoreProjectLoop(t) end
    return
  end
  if (r.GetPlayState()&4)~=0 then self.compareLoop=t;return end
  if not self.range then return end
  local x,y,on=self:range()
  if abs(x-t.a)>1e-7 or abs(y-t.b)>1e-7 or on~=1 then return end -- user moved the loop
  if not (abs(t.a-t.origA)<1e-7 and abs(t.b-t.origB)<1e-7 and t.origOn==1) then
    r.GetSet_LoopTimeRange2(0,true,true,t.origA,t.origB,false)
    if r.GetSetRepeatEx then r.GetSetRepeatEx(0,t.origOn) end
  end
end
function work:compareLoopTick()
  local t=self.compareLoop
  if not t then return end
  if self.compare and self.compare.loop==t then return end
  if self:same() and t.proj==self.proj and (r.GetPlayState()&4)~=0 then return end
  self:endCompareLoop(t)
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
  -- The sounding B side follows its strategy mapping: transient alignment
  -- shifts the candidate offset, SYNC scales time by the tempo multiplier.
  local p=m.plan
  if m.token and p and p.ok and p.mode~="keep" then
    local mult=p.mult or 1
    t=(t+(p.delta or 0))*mult
    if t<0 then return end
  end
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
  local blocked=writeBlocked(self,{item=item})
  if blocked then return self:notice(blocked) end
  if stretchCount(take)>0 then return self:notice("STRETCHED TAKE") end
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
  local m={item=item,take=take,source=source,path=path,name=name,original=original,
    candidate=self.sample and not self:sameSample(self.sample,{path=path}) and self.sample or nil,
    match=newMatch(),mode="keep",page=self.page,
    planStamp=r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0) or 0}
  self.compare=m
  self:beginCompareLoop(m)
  self:refreshPlan(m)
  self:matchRefresh(m)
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
  self:endCompareLoop()
  self.compare,self.rackNext=nil,nil
  if not ok then self:notice("CHECK AUDIO SOURCE") end
end
function work:checkMix()
  local m=self.compare
  if not m then return false end
  local item,take,source=target(self)
  if item==m.item and take==m.take and (r.GetPlayState()&4)==0 and not locked(item) and
    ((m.token and r.MarineDeck_Compare("",m.token,2)==m.token) or (not m.token and source==m.source)) then
    if m.page and self.page~=m.page then
      self:cancelMix();self:notice("COMPARISON ENDED");return false
    end
    local stamp=r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0) or 0
    if m.planStamp~=stamp and m.candidate then
      m.planStamp=stamp
      local oldPlan=m.plan
      local plan=self:comparePlan(m,m.candidate,m.mode)
      if plan.ok then
        local oldMode=oldPlan and oldPlan.mode
        local oldDelta=oldPlan and oldPlan.delta or 0
        local oldRate=oldPlan and oldPlan.rateQ or 100000
        local oldPreserve=oldPlan and oldPlan.preserve or 1
        local remap=(not oldPlan) or not oldPlan.ok or oldMode~=plan.mode or
          abs((plan.delta or 0)-oldDelta)>1e-9 or (plan.rateQ or 100000)~=oldRate or
          (plan.preserve or 1)~=oldPreserve
        m.plan=plan
        if m.token and remap and not self:alignTrial(m) then
          self:cancelMix();self:notice("CANNOT ALIGN");return false
        end
        if oldPlan and (oldPlan.badge~=plan.badge or oldPlan.mode~=plan.mode) then self:matchRefresh(m) end
      else
        m.plan=plan
        if m.token and not plan.pending then
          self:cancelMix();self:notice(plan.reason or "COMPARISON ENDED");return false
        end
        if m.token then self:originalMix() end
      end
    end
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
  local plan=self:comparePlan(m,s,m.mode)
  if not plan.ok then
    self:originalMix();self:notice(plan.reason or "CANNOT ALIGN");return
  end
  local token=r.MarineDeck_Compare(s.path,m.token or 0,1)
  if token<=0 then self:originalMix();self:notice("CANNOT COMPARE FILE");return end
  m.token,m.candidate,m.plan=token,s,plan
  if not self:alignTrial(m) then
    self:originalMix()
    m.plan={ok=false,mode=m.mode,reason=alignApi() and "ALIGN FAILED" or "UPDATE DECK"}
    self:notice(m.plan.reason)
    return
  end
  self:matchRefresh(m)
  self.msg=nil
  self.rackNext=nil
end
function work:applyMix()
  if not self:checkMix() or not self.compare.token then return end
  local m=self.compare
  local row=m.candidate
  local blocked=writeBlocked(self,m)
  if blocked then return self:notice(blocked) end
  if locked(m.item) then return self:notice("ITEM LOCKED") end
  if stretchCount(m.take)>0 then return self:notice("STRETCHED TAKE") end
  local plan=self:comparePlan(m,row,m.mode)
  if not plan.ok then return self:notice(plan.reason or "CANNOT APPLY") end
  -- Validate the candidate before ending the temporary comparison.
  local source=r.PCM_Source_CreateFromFile(row.path)
  if not source then return self:notice("SOURCE OFFLINE") end
  local length,beats=r.GetMediaSourceLength(source)
  if beats or not length or length~=row.duration or r.GetMediaSourceNumChannels(source)>2 or
    length<=plan.offset or length<=takeOffset(m.take) then
    r.PCM_Source_Destroy(source);return self:notice("CHECK SOURCE / OFFSET")
  end
  local mode=m.mode
  -- End the transient comparison before beginning an undo snapshot.
  if not self:originalMix() or not self:checkMix() then
    r.PCM_Source_Destroy(source);return
  end
  self:endCompareLoop()
  local _,name=r.GetSetMediaItemTakeInfo_String(m.take,"P_NAME","",false)
  local desc=mode=="transient" and "MARINE: Replace sample at transient" or
    (mode=="sync" and "MARINE: Replace sample synced to tempo" or
     "MARINE: Replace selected sample")
  r.Undo_BeginBlock2(0)
  local ok=r.SetMediaItemTake_Source(m.take,source)
  if ok then
    r.PCM_Source_Destroy(m.source)
    if name==m.name or name=="" then r.GetSetMediaItemTakeInfo_String(m.take,"P_NAME",row.name,true) end
    if mode=="transient" and r.SetMediaItemTakeInfo_Value then
      r.SetMediaItemTakeInfo_Value(m.take,"D_STARTOFFS",plan.offset)
    elseif mode=="sync" then
      if r.SetMediaItemTakeInfo_Value then
        -- L04 compatible take properties: same offset, shared rate model,
        -- PITCH preference and no extra semitone pitch offset.
        r.SetMediaItemTakeInfo_Value(m.take,"D_STARTOFFS",plan.offset)
        r.SetMediaItemTakeInfo_Value(m.take,"D_PLAYRATE",plan.takeRate)
        r.SetMediaItemTakeInfo_Value(m.take,"B_PPITCH",(plan.preserve==1 or plan.preserve==true) and 1 or 0)
        r.SetMediaItemTakeInfo_Value(m.take,"D_PITCH",0)
      end
      if r.SetMediaItemInfo_Value and plan.length and plan.length>0 then
        r.SetMediaItemInfo_Value(m.item,"D_LENGTH",plan.length)
      end
    end
    r.UpdateItemInProject(m.item)
  else r.PCM_Source_Destroy(source) end
  r.Undo_EndBlock2(0,desc,4)
  self.compare,self.rackNext,self.compareLoop=nil,nil,nil
  if not ok then return self:notice("REPLACE FAILED") end
  self:refreshPeaks(m.item,m.take)
  r.UpdateArrange()
  self:notice("SAMPLE REPLACED")
end

end
