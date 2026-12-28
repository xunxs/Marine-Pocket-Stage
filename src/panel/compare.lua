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
--             (pre-fade source frames, -40 dBFS gate)
--   SYNC      follow the project tempo with the shared L03/L04 sync model
-- While a comparison is open the selected item span is looped temporarily;
-- cancel/apply/page change/project switch/close restore the user's range and
-- repeat state. Recording and automation-write modes protect every write.
;(function()
local r=reaper
local ns="MarinePocketStage4"
local sampleSync=work.sampleSync
local MATCH_WINDOW_MS=5000
local MATCH_GATE_DB=-70
local MATCH_CUT_DB=-48
local MATCH_BOOST_DB=12
local MATCH_ERROR=-32768
local MATCH_SILENT=-32767
local TRANSIENT_AMP=10^(-40/20)
local ALIGN_SYNC=256 -- CompareAlign opt-in, in addition to the PITCH bit
local ALIGN_TRANS=512 -- map the shifted source boundary, keeping take pitch
local MODES={"keep","transient","sync"}
local MODE_LABEL={keep="KEEP",transient="TRANS",sync="SYNC"}
local MODE_TIP={
  keep="REPLACE STRATEGY: KEEP ORIGINAL OFFSET / CLICK: NEXT",
  transient="FIRST FRAME AT -40 dBFS / SHIFT+WHEEL: B EARLIER OR LATER BY 1 MS / CLICK: NEXT",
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
    algorithm="RMS", windowMs=0, usedMs=0, startMs=0, candidateStartMs=0,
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

-- The thumbnail never proves where a transient starts. Only an explicit
-- TRANS request reads source frames. One cancellable scan belongs to the
-- current comparison. No audio buffer, handle or result enters the library.
local function closeScan(j)
  if j and j.src then
    local src=j.src
    j.src=nil
    r.PCM_Source_Destroy(src)
  end
end
local function stopScan(m)
  closeScan(m.transientJob)
  m.transientJob=nil
end
local function sameWindow(m,s,t)
  return t and t.a==m.original and t.b==s and t.path==s.path and t.duration==s.duration and
    t.offset==takeOffset(m.take) and t.rate==takeRate(m.take) and t.length==itemLength(m.item) and
    t.loop==(r.GetMediaItemInfo_Value(m.item,"B_LOOPSRC")==1)
end
local function beginSpan(j,first,last,base)
  j.pos=math.ceil(max(0,first)*j.rate-1e-7)
  j.limit=math.ceil(min(j.dur,last)*j.rate-1e-7)
  j.base=base
end
local function beginSource(j)
  local t=j.result
  local s=j.original and t.a or t.b
  local src=j.src or r.PCM_Source_CreateFromFile(s.path)
  if not src then error("SOURCE OFFLINE",0) end
  j.src=src
  local dur,beats=r.GetMediaSourceLength(src)
  local rate,ch=r.GetMediaSourceSampleRate(src),r.GetMediaSourceNumChannels(src)
  if beats or dur~=s.duration or not (dur>0 and dur<math.huge and rate>0 and rate<math.huge) then
    error("CHECK AUDIO SOURCE",0)
  end
  if ch~=1 and ch~=2 then error("USE PLAIN MONO / STEREO",0) end
  j.dur,j.rate,j.ch,j.remaining,j.sample=dur,rate,ch,4194304,s
  if not j.original then beginSpan(j,0,dur,0)
  elseif not t.loop then beginSpan(j,t.offset,t.offset+t.length*t.rate,0)
  else
    local phase=t.offset%dur
    local finish=phase+min(dur,t.length*t.rate)
    if finish>dur then j.wrap=finish-dur end
    beginSpan(j,phase,finish,t.offset-phase)
  end
end
local function readBlock(j)
  if j.remaining<=0 then error("TRANS SCAN LIMIT",0) end
  local ch,n=j.ch,min(8192,j.limit-j.pos,j.remaining)
  -- At native rate 7.86 can omit the last frame or report one empty
  -- bin there. If only that frame remains, request two half-frame bins
  -- from its exact position and inspect the first (on-grid) bin only.
  local eof=j.pos+n>=j.dur*j.rate-1e-7
  local tail=eof and n==1
  local bins=tail and 2 or n
  local buf=r.new_array(2*bins*ch)
  local count=r.PCM_Source_GetPeaks(j.src,tail and j.rate*2 or j.rate,j.pos/j.rate,ch,bins,0,buf)&0xfffff
  if count<=0 or count>bins then error(j.sample.wave and "TRANS READ FAILED" or "NO WAVEFORM",0) end
  if tail then
    if count~=2 then error("TRANS READ INCOMPLETE",0) end
    count=1
  end
  for i=1,count*ch do
    local hi,lo=abs(buf[i]),abs(buf[bins*ch+i])
    if not (hi<math.huge and lo<math.huge) then error("TRANS READ FAILED",0) end
    if hi>=TRANSIENT_AMP or lo>=TRANSIENT_AMP then return j.base+(j.pos+(i-1)//ch)/j.rate end
  end
  if count~=n and not (eof and count==n-1) then error("TRANS READ INCOMPLETE",0) end
  j.pos,j.remaining=j.pos+count,j.remaining-count
end
-- REAPER's array decoder runs on the main Lua state. Yield to the next
-- panel tick between blocks instead of decoding a long file in one call.
local function readSlice(j)
  local deadline=r.time_precise()+.003
  for i=1,8 do
    if not j.pos then beginSource(j) end
    local hit
    if j.pos<j.limit then hit=readBlock(j) end
    if hit or j.pos>=j.limit then
      if not hit and j.wrap then
        beginSpan(j,0,j.wrap,j.base+j.dur)
        j.wrap=nil
      elseif j.original then
        j.result.timeA=hit
        closeScan(j)
        return true
      else
        if not hit then error("NO TRANSIENT",0) end
        j.result.timeB=hit
        -- APPLY verifies B on the handle that will be attached.
        if j.heard then return true end
        closeScan(j)
        j.original,j.pos=true,nil
      end
    end
    if r.time_precise()>=deadline then break end
  end
end
local function scanStep(self,m)
  local j=m.transientJob
  if not j then return end
  local reason=writeBlocked(self,m)
  if reason or not sameWindow(m,j.s,j.result) or stretchCount(m.take)>0 or
    (j.heard and m.plan~=j.heard) then
    stopScan(m)
    self:notice(reason or "ITEM CHANGED / CHECK B")
    return
  end
  local ok,err=pcall(readSlice,j)
  if ok and not err then return end
  m.transientJob=nil
  self.rackNext=nil
  if not ok then
    closeScan(j)
    local msg=type(err)=="string" and err:match("^[A-Z /]+$") and err or "TRANS READ FAILED"
    if j.row then self:originalMix(msg) else self:notice(msg) end
    return
  end
  j.finish(j.result,j.src)
end
local function scanTransient(self,m,s,row,finish,source)
  local t={a=m.original,b=s,path=s.path,duration=s.duration,offset=takeOffset(m.take),
    rate=takeRate(m.take),length=itemLength(m.item),loop=r.GetMediaItemInfo_Value(m.item,"B_LOOPSRC")==1}
  local j={result=t,s=s,row=row,finish=finish,src=source,heard=source and m.plan}
  m.transientJob=j
  self.rackNext=nil
  scanStep(self,m)
end
do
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
end
-- CompareLevel accepts whole source milliseconds. Round both boundaries
-- inward so a loud transient just outside the item cannot affect the trim.
local function sourceWindow(offset,rate,first,last)
  local start=math.ceil((offset+first*rate)*1000-1e-7)
  return start,floor((offset+last*rate)*1000+1e-7)-start
end
-- m.loop is the restore guard. The user can move the actual repeat
-- boundaries or turn repeat off without changing the project revision.
local function matchLoop(self,m)
  if m.loop and self.range then
    local a,b,on=self:range()
    if not a or not b or a~=a or b~=b or (on~=0 and on~=1) then return end
    if not m.loop.taken and (on~=1 or abs(a-m.loop.a)>1e-7 or abs(b-m.loop.b)>1e-7) then
      self:takeLoop(m.loop)
    end
    if on==1 and b>a then return a,b end
  end
end
local function clearMeasurement(mm)
  mm.gainDb,mm.needDb,mm.residualDb,mm.limited=nil,nil,nil,false
  mm.originalDb,mm.candidateDb=nil,nil
  mm.startMs,mm.candidateStartMs,mm.usedMs,mm.windowMs=0,0,0,0
end
function work:matchMeasure(m)
  local mm=m and m.match
  if not mm then return end
  clearMeasurement(mm)
  if not mm.available then mm.state="UNAVAILABLE"; return end
  local cand=m.candidate
  if not cand then mm.state="NO CANDIDATE"; return end
  -- Follow the live Trial's quantized mapping, not the future APPLY length.
  local p=m.plan and m.plan.ok and m.plan
  local offset,rate=takeOffset(m.take),takeRate(m.take)
  mm.itemStart,mm.itemLength,mm.itemRate=itemPosition(m.item),itemLength(m.item),rate
  mm.loopSource=r.GetMediaItemInfo_Value(m.item,"B_LOOPSRC")==1
  mm.loopA,mm.loopB=matchLoop(self,m)
  local mult=p and p.rateQ/100000 or 1
  local delta=p and floor(p.delta*1e6+.5)/1e6 or 0
  local candOffset,candRate=(offset+delta)*mult,rate*mult
  local od=(m.original and m.original.duration) or 0
  local cd=cand.duration or 0
  -- Use only the first common pass. Bound both project time and each
  -- source read to five seconds, including when SYNC runs faster than A.
  local first,last=0,mm.itemLength
  if mm.loopA then
    first=max(first,mm.loopA-mm.itemStart)
    last=min(last,mm.loopB-mm.itemStart)
  end
  if mm.loopSource and od>0 and cd>0 then
    local function sourcePhase(t,period)
      local phase=t%period
      -- Treat a rounded-down cycle boundary as the next pass.
      return period-phase<1e-10 and 0 or phase
    end
    -- REAPER wraps the take at Trial::GetLength() before Trial applies
    -- its alignment. Skip any leading padding, then rebase both sides
    -- at the same project instant and stop at the first discontinuity.
    if p and (p.alignSync or p.alignTrans) then
      -- These Trials wrap the aligned phase, so only the actual
      -- candidate boundary (below) ends this common source pass.
      candOffset=sourcePhase(candOffset+first*candRate,cd)
    else
      local period=cd/mult
      local phase=sourcePhase(offset+first*rate,period)
      if phase+delta>=period then
        first=first+(period-phase)/rate
        phase=0
      elseif phase+delta<0 then
        first=first-(phase+delta)/rate
        phase=-delta
      end
      candOffset=(phase+delta)*mult
      last=min(last,first+(period-phase)/rate)
    end
    offset=sourcePhase(offset+first*rate,od)
    last=last-first
    first=0
  end
  first=max(first,-offset/rate,-candOffset/candRate)
  local cap=MATCH_WINDOW_MS/1000
  last=min(last,(od-offset)/rate,(cd-candOffset)/candRate,
    first+cap,first+cap/rate,first+cap/candRate)
  local startMs,aMs=sourceWindow(offset,rate,first,last)
  local candStartMs,bMs=sourceWindow(candOffset,candRate,first,last)
  local usedMs=floor((last-first)*1000+1e-7)
  if usedMs<1 or aMs<1 or bMs<1 then mm.state="NO WINDOW";return end
  mm.startMs,mm.candidateStartMs,mm.usedMs,mm.windowMs=startMs,candStartMs,usedMs,usedMs
  m.levels=m.levels or {}
  local cache=m.levels
  local function level(path,atMs,windowMs)
    if not path then return nil end
    local key=path.."|"..atMs.."|"..windowMs
    local hit=cache[key]
    if hit~=nil then if hit==false then return nil end return hit end
    local ok,rv=pcall(r.MarineDeck_CompareLevel,path,atMs,windowMs)
    if not ok or type(rv)~="number" then cache[key]=false;return nil end
    rv=floor(rv)
    if rv==MATCH_ERROR then cache[key]=false;return nil end
    local db=rv==MATCH_SILENT and -math.huge or rv/100
    cache[key]=db
    return db
  end
  local a,b=level(m.path,startMs,aMs),level(cand.path,candStartMs,bMs)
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
  if not ok or rv~=centi then
    mm.state="TRIM FAILED"
    -- Do not leave an unattenuated B playing as if it were matched.
    self:originalMix(mm.state)
    return false
  end
  mm.appliedDb=floor(rv)/100
end
function work:matchRefresh(m)
  local mm=m and m.match
  if not mm then return end
  if not mm.available then
    mm.state,mm.appliedDb="UNAVAILABLE",0
  elseif not mm.on then
    mm.state="OFF"
    clearMeasurement(mm)
    if self:matchApply(m)==false then return false end
  else
    self:matchMeasure(m)
    if self:matchApply(m)==false then return false end
  end
  if m.token and not m.restorePending then self:temporary(m,"audio","b") end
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

do
-- Check the union of the original item and the proposed replacement.
-- The right edge is exclusive. A ramp can enter from before the item or
-- end beyond it, even when no marker is strictly inside either span.
local function tempoChanges(self,start,finish,bpm)
  local n=r.CountTempoTimeSigMarkers and r.CountTempoTimeSigMarkers(0) or 0
  if n==0 then
    local last=self:tempoAt(finish-min(1e-7,(finish-start)/2))
    return not last or abs(last-bpm)>1e-7
  end
  if not r.GetTempoTimeSigMarker then return true end
  local index=r.FindTempoTimeSigMarker and r.FindTempoTimeSigMarker(0,start) or 0
  local previous,ramp
  for i=max(index,0),n-1 do
    local ok,t,_,_,value,_,_,linear=r.GetTempoTimeSigMarker(0,i)
    if not ok then return true end
    if t>start and ramp and abs(previous-value)>1e-7 then return true end
    if t>=finish-1e-9 then break end
    if t>start and abs(value-bpm)>1e-7 then return true end
    previous,ramp=value,linear
  end
  return false
end

-- M03 strategy plan. Returns {ok=true,...} or {ok=false,reason=...}.
-- Nothing here writes the project or take.
function work:comparePlan(m,cand,mode,t,nudge)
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
    if not t and m.plan then t=m.plan.analysis end
    if not sameWindow(m,cand,t) then
      return {ok=false,mode=mode,scan=true,pending=true,reason="TRANS UPDATED / CHECK B"}
    end
    local tA,tB=t.timeA,t.timeB
    local xA=tA and (tA-O0)/R0 or 0
    local newOffset=tB-(tA and tA-O0 or 0)
    local clamped=false
    if newOffset<0 then newOffset=0;clamped=true end
    nudge=nudge or (m.plan and m.plan.analysis==t and m.plan.nudgeMs) or 0
    if nudge~=0 then
      newOffset=newOffset+nudge*R0/1000
      if newOffset<0 or newOffset>tB or tB-newOffset>=L*R0 then
        return {ok=false,mode=mode,reason="TRANS OUTSIDE ITEM"}
      end
    end
    if newOffset>=cd-1e-9 then return {ok=false,mode=mode,reason="OFFSET BEYOND SOURCE"} end
    local delta=newOffset-O0
    if abs(floor(delta*1e6+.5))>2000000000 then return {ok=false,mode=mode,reason="OFFSET RANGE"} end
    local probe,flags=pcall(r.MarineDeck_CompareAlign,0,0,0,ALIGN_TRANS)
    local alignTrans=probe and flags==1
    -- The older Trial stops or wraps at B's unshifted boundary.
    if not alignTrans and abs(delta)>1e-9 and (t.loop or delta<0) and
      max(O0,newOffset)+L*R0>cd+1e-9 then
      return {ok=false,mode=mode,reason="UPDATE DECK"}
    end
    local wholeMs=abs(newOffset-floor(newOffset*1000+.5)/1000)<1e-9
    local badge=string.format(wholeMs and "TRANS O%.3f" or "TRANS O%.6f",newOffset)
    if clamped then badge=badge.." CLAMP" end
    if nudge~=0 then badge=badge..string.format(" %+.0fMS",nudge) end
    return {ok=true,mode="transient",offset=newOffset,delta=delta,mult=1,
      rateQ=100000,preserve=1,takeRate=R0,length=L,effective=cd,badge=badge,
      originalTransient=tA,candidateTransient=tB,anchor=xA,clamped=clamped,
      analysis=t,nudgeMs=nudge,alignTrans=alignTrans,loopSource=t.loop,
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
    local R=model.rate
    local mult=R/R0
    if mult<0.125-1e-9 or mult>8+1e-9 then
      return {ok=false,mode=mode,reason="RATE RANGE"}
    end
    -- Anchor the actual integer-rate Trial at APPLY's source offset.
    -- Otherwise even a small rounding error scales with the entire lead-in.
    local rateQ=floor(mult*100000+.5)
    mult=rateQ/100000
    local delta=O0*(1/mult-1)
    if abs(floor(delta*1e6+.5))>2000000000 then
      return {ok=false,mode=mode,reason="OFFSET RANGE"}
    end
    local itemLengthAfter=(cd-O0)/R
    if itemLengthAfter<=0 then return {ok=false,mode=mode,reason="SHORTER THAN OFFSET"} end
    if tempoChanges(self,P,P+max(L,itemLengthAfter),model.targetBpm) then
      return {ok=false,mode=mode,reason="TEMPO CHANGE"}
    end
    local preserve=model.preserve and 1 or 0
    local pitch=r.GetMediaItemTakeInfo_Value(take,"D_PITCH")
    local oldPreserve=r.GetMediaItemTakeInfo_Value(take,"B_PPITCH")==1
    local loopSource=r.GetMediaItemInfo_Value(m.item,"B_LOOPSRC")==1
    local probe,flags=pcall(r.MarineDeck_CompareAlign,0,0,0,ALIGN_SYNC)
    local alignSync=probe and flags==1
    if not alignSync then
      -- Older decks can still preview ordinary sync. Refuse only if the
      -- take would change pitch or cut/wrap B before the relevant end.
      local outer=2^(pitch/12)*(oldPreserve and 1 or R0)
      local firstWrap=(cd/mult-O0)/R0
      if abs(outer-(model.preserve and 1 or R0))>1e-9 or
        (abs(delta)>1e-9 and L>min(firstWrap,itemLengthAfter)+1e-9 and
          (loopSource or firstWrap<itemLengthAfter)) then
        return {ok=false,mode=mode,reason="UPDATE DECK"}
      end
    end
    local badge=string.format("SYNC %s>%s x%s %.2fS",
      sampleSync.fmtNum(model.sourceBpm),sampleSync.fmtNum(model.targetBpm),
      sampleSync.fmtRate(R),itemLengthAfter)
    return {ok=true,mode="sync",offset=O0,delta=delta,mult=mult,
      rateQ=rateQ,preserve=preserve,takeRate=R,length=itemLengthAfter,oldRate=R0,
      effective=itemLengthAfter,badge=badge,model=model,alignSync=alignSync,
      pitch=pitch,oldPreserve=oldPreserve,loopSource=loopSource,
      changed=model.changed,state=model.changed and "SYNCED" or "SYNC 1.00X"}
  end
  return {ok=true,mode="keep",offset=O0,delta=0,mult=1,rateQ=100000,preserve=1,
    takeRate=R0,length=L,effective=cd,badge=string.format("KEEP O%.3f",O0),
    state="KEEP OFFSET"}
end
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
  local flags=(p.preserve or 1)+(p.alignSync and ALIGN_SYNC or p.alignTrans and ALIGN_TRANS or 0)
  local ok,ret=pcall(r.MarineDeck_CompareAlign,m.token,deltaUs,p.rateQ or 100000,flags)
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
  if m and m.transientJob then
    return "TRANS","READING SOURCE FRAMES / A: STOP","READING TRANS","dim","transient"
  end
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
function work:setCompareMode(mode,t)
  local m=self.compare
  if not m then return end
  if m.transientJob and mode=="transient" then return end
  stopScan(m)
  if mode==m.mode then return end
  if mode~="keep" and not alignApi() then return self:notice("UPDATE DECK") end
  local plan=self:comparePlan(m,m.candidate,mode,t)
  if plan.scan and not t then
    return scanTransient(self,m,m.candidate,nil,function(result) self:setCompareMode(mode,result) end)
  end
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
  end
  if plan.ok and self:matchRefresh(m)==false then return end
  if plan.ok and plan.state and plan.state~="KEEP OFFSET" then self:notice(plan.state) end
  self.rackNext=nil
end
function work:cycleCompareMode(dir)
  local m=self.compare
  if not m then return end
  local i=1
  local mode=m.transientJob and "transient" or m.mode or "keep"
  for k,v in ipairs(MODES) do if v==mode then i=k end end
  local step=dir and dir<0 and -1 or 1
  local try=((i-1+step)%#MODES)+1
  self:setCompareMode(MODES[try])
end
function work:nudgeTransient(step)
  local m=self.compare
  if not m or m.transientJob or m.mode~="transient" or not m.plan.ok or not self:checkMix() then return end
  local blocked=writeBlocked(self,m)
  if blocked then return self:notice(blocked) end
  local old=m.plan
  local plan=self:comparePlan(m,m.candidate,m.mode,old.analysis,(old.nudgeMs or 0)+step)
  if not plan.ok then return self:notice(plan.reason) end
  m.plan=plan
  if m.token and not self:alignTrial(m) then
    m.plan=old
    if not self:alignTrial(m) then self:originalMix() end
    return self:notice("CANNOT ALIGN")
  end
  if self:matchRefresh(m)==false then return end
  self:notice(plan.badge)
  self.rackNext=nil
end

-- Temporary loop around the compared item's span. The user's own range and
-- repeat switch are captured in memory (never written to the project) and
-- restored on every exit path. Recording and automation-write modes never
-- receive a temporary write; a restore deferred by recording runs once the
-- transport stops recording.
local function trialRange(self,a,b,on)
  pcall(r.GetSet_LoopTimeRange2,0,true,true,a,b,false)
  local x,y,actual=self:range()
  if abs(x-a)<1e-7 and abs(y-b)<1e-7 and actual~=on then
    pcall(r.GetSetRepeatEx,0,on)
    x,y,actual=self:range()
  end
  return x,y,actual
end
function work:beginCompareLoop(m)
  if not m or not r.GetSet_LoopTimeRange2 or not r.GetSetRepeatEx then return end
  local P,L=itemPosition(m.item),itemLength(m.item)
  if not (L>0) then return end
  self:resumeLoop()
  if self.loopTemp and self.restoreSectionLoop then self:restoreSectionLoop(true) end
  if self.loopTemp then m.loopBlocked=true;return end
  local a,b,on=0,0,0
  if self.range then a,b,on=self:range() end
  local blocked=writeBlocked(self,m)
  if blocked then m.loopBlocked=true;return end
  local t={proj=self.proj,a=P,b=P+L,origA=a,origB=b,origOn=on}
  m.loop=t
  self.compareLoop=t
  if abs(a-P)>1e-7 or abs(b-(P+L))>1e-7 or on~=1 then
    local x,y,repeatOn=trialRange(self,P,P+L,1)
    local ours=abs(x-P)<1e-7 and abs(y-P-L)<1e-7
    if not ours or repeatOn~=1 then
      -- Roll back our range if repeat was refused. Leave unfamiliar
      -- values alone and mark any unresolved change for review.
      if ours and repeatOn==on and (r.GetPlayState()&4)==0 then x,y,repeatOn=trialRange(self,a,b,on) end
      self:loopReadback(t,x,y,repeatOn)
      m.loop,self.compareLoop,m.loopBlocked=nil,nil,true
      return
    end
    self:temporary(t,"loop","mix")
  else t.taken=true end
end
function work:endCompareLoop(t)
  t=t or self.compareLoop
  if self.compare and self.compare.loop==t then self.compare.loop=nil end
  self.compareLoop=nil
  if not t or t.taken then return end
  local sameProj=self:same() and t.proj==self.proj
  if not sameProj then
    if self.restoreProjectLoop then self:restoreProjectLoop(t) end
    return
  end
  if not self:ownsLoop(t) then return end
  if (r.GetPlayState()&4)~=0 then
    self.compareLoop=t
    if t.tempGroup then self:temporary(t,"loop","pending") end
    return
  end
  self:loopReadback(t,trialRange(self,t.origA,t.origB,t.origOn))
end
function work:compareLoopTick()
  local t=self.compareLoop
  if not t then return end
  if self.compare and self.compare.loop==t then return end
  if self:same() and t.proj==self.proj and (r.GetPlayState()&4)~=0 and self:ownsLoop(t) then return end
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
  local m={proj=self.proj,item=item,take=take,source=source,path=path,name=name,original=original,
    candidate=self.sample and not self:sameSample(self.sample,{path=path}) and self.sample or nil,
    match=newMatch(),mode="keep",page=self.page,
    planStamp=r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0) or 0}
  self.compare=m
  self:beginCompareLoop(m)
  self:refreshPlan(m)
  self:matchRefresh(m)
  self:notice("PLAY PROJECT / PICK B")
end
local function trialGone(m)
  if not r.MarineDeck_CompareState or r.EnumProjects(-1,"")~=m.proj then return end
  local state=r.MarineDeck_CompareState()
  local token=type(state)=="string" and state:match("^([1-9]%d*)|")
  return state=="" or token and tonumber(token)~=m.token
end
function work:originalMix(message)
  local m=self.compare
  if m then stopScan(m) end
  if m and m.token then
    local ok,result=pcall(r.MarineDeck_Compare,"",m.token,0)
    if not ok or result~=0 then
      m.restorePending=true
      self:temporary(m,"audio","check",trialGone)
      self:notice("CHECK AUDIO SOURCE")
      return false
    end
    m.token,m.restorePending=nil,nil
    self:temporary(m)
    if m.match then m.match.appliedDb=0 end
    self.rackNext=nil
  end
  if message then self:notice(message) end
  return true
end
function work:cancelMix(message)
  if not self.compare then return end
  local ok=self:originalMix()
  self:endCompareLoop()
  self.compare,self.rackNext=nil,nil
  if ok and message then self:notice(message) end
  return ok
end
local function mappingChanged(old,plan)
  return not old or not old.ok or old.mode~=plan.mode or
    abs(plan.delta-old.delta)>1e-9 or plan.rateQ~=old.rateQ or
    plan.preserve~=old.preserve or plan.pitch~=old.pitch or plan.oldRate~=old.oldRate or
    plan.oldPreserve~=old.oldPreserve or plan.loopSource~=old.loopSource or plan.alignSync~=old.alignSync or
    plan.alignTrans~=old.alignTrans
end
function work:checkMix()
  local m=self.compare
  if not m then return false end
  -- Retry a refused restore once, without renewing the native Trial heartbeat.
  if m.restorePending then self:cancelMix();return false end
  local item,take,source=target(self)
  if item==m.item and take==m.take and (r.GetPlayState()&4)==0 and not locked(item) and
    ((m.token and r.MarineDeck_Compare("",m.token,2)==m.token) or (not m.token and source==m.source)) then
    if m.page and self.page~=m.page then
      self:cancelMix("COMPARISON ENDED");return false
    end
    local stamp=r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0) or 0
    local mm,refresh=m.match,false
    -- Manual tags and playback preferences live outside the project.
    -- Tag edits invalidate this candidate's existing metadata cache entry.
    local model=m.plan and m.plan.model
    local changed=model and (model.userRate~=self.syncRate or model.preserve~=self.syncPitch or
      (self.metaCache and (not self.metaCache[m.candidate.path] or
        self.metaCache[m.candidate.path].bpm~=model.sourceBpm)))
    if (m.planStamp~=stamp or changed) and m.candidate then
      m.planStamp=stamp
      local oldPlan=m.plan
      local plan=self:comparePlan(m,m.candidate,m.mode)
      if plan.ok then
        local remap=mappingChanged(oldPlan,plan)
        m.plan=plan
        if m.token and remap and not self:alignTrial(m) then
          self:cancelMix("CANNOT ALIGN");return false
        end
        if m.token and remap and not (mm.on and mm.available) then self:temporary(m,"audio","b") end
        -- Item edits can change both windows without changing the mode badge.
        refresh=remap or oldPlan.offset~=plan.offset or mm.itemStart~=itemPosition(item) or
          mm.itemLength~=itemLength(item) or mm.itemRate~=takeRate(take) or
          mm.loopSource~=(r.GetMediaItemInfo_Value(item,"B_LOOPSRC")==1)
      else
        m.plan=plan
        if m.token and not plan.pending then
          self:cancelMix(plan.reason or "COMPARISON ENDED");return false
        end
        if m.token and not self:originalMix() then return false end
      end
    end
    local a,b=matchLoop(self,m)
    if m.candidate and mm.on and mm.available then
      if (refresh or a~=mm.loopA or b~=mm.loopB) and self:matchRefresh(m)==false then return false end
    end
    self:matchOutput(m)
    if m.transientJob then scanStep(self,m) end
    return self.compare==m
  end
  self:cancelMix("COMPARISON ENDED")
  return false
end
function work:auditionMix(row,t)
  local m=self.compare
  if not m then return end
  local job=m.transientJob
  local mode=(t or job) and "transient" or m.mode
  local function play(result) self:auditionMix(row,result) end
  if job and not job.heard and self:sameSample(job.s,row) then
    -- Pressing B while the strategy key is still reading the same file
    -- adds the audition to that request. Never restart the decoder.
    job.row,job.finish=row,play
    return
  end
  stopScan(m)
  if not self:checkMix() then return end
  -- Choosing the original source again returns to A; it is not a new B
  -- candidate and must not replace the last candidate identity.
  if row and row.path and self:sameSample(row,{path=m.path}) then
    self:originalMix("ORIGINAL SAMPLE");return
  end
  -- A rejected click must not silently redirect +KEEP or the selection
  -- away from the candidate that B can actually recall.
  -- A refreshed library can supply a new row at the same path. Read its
  -- current duration and waveform instead of reviving the old thumbnail.
  local fresh=mode=="transient" and row~=m.candidate and row~=self.sampleRow and
    self:sameSample(row,self.sample)
  local s=t and t.b or self:readSample(row,fresh)
  if not s then self:originalMix(fresh and "CANNOT OPEN AUDIO" or nil);return end
  if self:sameSample(s,{path=m.path}) then self:originalMix("ORIGINAL SAMPLE");return end
  local plan=self:comparePlan(m,s,mode,t)
  if not t and plan.scan then
    return scanTransient(self,m,s,row,play)
  end
  if not plan.ok then
    self:originalMix(plan.reason or "CANNOT ALIGN");return
  end
  local token=r.MarineDeck_Compare(s.path,m.token or 0,1)
  if token<=0 then self:originalMix("CANNOT COMPARE FILE");return end
  local previous,previousPlan,previousMode=m.candidate,m.plan,m.mode
  m.token,m.candidate,m.plan,m.mode=token,s,plan,mode
  if not self:alignTrial(m) then
    self:originalMix(alignApi() and "ALIGN FAILED" or "UPDATE DECK")
    m.candidate,m.plan,m.mode=previous,previousPlan,previousMode
    return
  end
  if fresh then m.levels=nil end
  if self.sample~=s then
    self.sample,self.sampleRow=s,row
    self:rememberSample(s.path)
  end
  if self:matchRefresh(m)==false then return end
  self.msg=nil
  self.rackNext=nil
end
-- Keep both PCM sources alive until the last readback. A setter returning
-- false may have changed its field, and a true result may be a no-op.
local function replaceSource(self,m,plan,source,desc)
  local item,take=m.item,m.take
  local function read(k)
    if k=="SOURCE" then return r.GetMediaItemTake_Source(take) end
    if k=="P_NAME" then
      local ok,v=r.GetSetMediaItemTakeInfo_String(take,k,"",false)
      if ok then return v end
    elseif k=="D_LENGTH" then return r.GetMediaItemInfo_Value(item,k)
    else return r.GetMediaItemTakeInfo_Value(take,k) end
  end
  local function write(k,v)
    if k=="SOURCE" then return r.SetMediaItemTake_Source(take,v) end
    if k=="P_NAME" then return r.GetSetMediaItemTakeInfo_String(take,k,v,true) end
    if k=="D_LENGTH" then return r.SetMediaItemInfo_Value(item,k,v) end
    return r.SetMediaItemTakeInfo_Value(take,k,v)
  end
  local function allowed(expected)
    local i,t,s=target(self)
    return i==item and t==take and s==expected and not locked(i) and
      not writeBlocked(self,m) and stretchCount(t)==0
  end
  local function same(a,b)
    return a==b or (type(a)=="number" and type(b)=="number" and abs(a-b)<1e-9)
  end
  local edits={{key="SOURCE",old=m.source,new=source}}
  local function add(k,v,old)
    if old==nil then old=read(k) end
    assert(old~=nil and v~=nil)
    edits[#edits+1]={key=k,old=old,new=v}
  end
  local function prepare()
    if not allowed(m.source) then return false end
    -- Snapshot once before changing ownership. Preserve custom labels.
    local name=read("P_NAME")
    if name==nil then return false end
    if name==m.name or name=="" then add("P_NAME",m.candidate.name,name) end
    if plan.mode~="keep" then add("D_STARTOFFS",plan.offset) end
    if plan.mode=="sync" then
      add("D_PLAYRATE",plan.takeRate)
      add("B_PPITCH",plan.preserve)
      add("D_PITCH",0)
      add("D_LENGTH",plan.length)
    end
    return true
  end
  local ready,valid=pcall(prepare)
  if not ready or not valid then r.PCM_Source_Destroy(source);return nil,"CANNOT APPLY" end
  self:endCompareLoop()
  local refreshed
  local function apply()
    for i,e in ipairs(edits) do
      if not allowed(i==1 and m.source or source) or not same(read(e.key),e.old) then return false end
      e.attempted=true
      local result=write(e.key,e.new)
      if not result or not same(read(e.key),e.new) then return false end
    end
    -- A redraw failure is independent of the required final readback.
    refreshed=pcall(r.UpdateItemInProject,item)
    if not allowed(source) then return false end
    for _,e in ipairs(edits) do
      if not same(read(e.key),e.new) then return false end
    end
    return true
  end
  local function restore(e)
    if e.attempted and e.old~=e.new and allowed(source) and same(read(e.key),e.new) then
      write(e.key,e.old)
    end
  end
  local proj=self.proj
  local function update()
    if self:same() and (not r.ValidatePtr2 or r.ValidatePtr2(proj,item,"MediaItem*")) then
      r.UpdateItemInProject(item)
    end
  end
  r.Undo_BeginBlock2(proj)
  local ran,done=pcall(apply)
  local success=ran and done
  local left={}
  if not success then
    -- Never overwrite a later edit or continue writing after losing the
    -- item, its source or permission. Restore the source last.
    for i=#edits,1,-1 do pcall(restore,edits[i]) end
    pcall(update)
    for _,e in ipairs(edits) do
      local ok,v=pcall(read,e.key)
      if not ok or not same(v,e.old) then left[#left+1]=e.key end
    end
  end
  -- An undo block may refresh the take. Release only a handle proven
  -- detached on both sides of that boundary, never a guessed owner.
  local known,attached=pcall(read,"SOURCE")
  local restored=not success and #left==0 and known and attached==m.source
  if not success then desc=desc..(restored and " (cancelled)" or " (incomplete)") end
  r.Undo_EndBlock2(proj,desc,restored and 0 or 4)
  local confirmed,current=pcall(read,"SOURCE")
  local sameOwner=known and confirmed and current==attached
  if sameOwner and attached==source then r.PCM_Source_Destroy(m.source)
  elseif sameOwner and attached==m.source then r.PCM_Source_Destroy(source) end
  local expected=success and source or m.source
  if (not sameOwner or attached~=expected) and left[1]~="SOURCE" then table.insert(left,1,"SOURCE") end
  if #left>0 then return false,"PARTIAL / UNDO / "..table.concat(left,",") end
  return success,nil,refreshed
end

local function planChanged(old,plan)
  return not plan.ok or mappingChanged(old,plan) or old.takeRate~=plan.takeRate or
    old.offset~=plan.offset or old.length~=plan.length
end
local function commitMix(self,m,source,plan)
  local mode=m.mode
  local updated=mode=="transient" and "TRANS UPDATED / CHECK B" or "SYNC UPDATED / CHECK B"
  -- End the transient comparison before beginning an undo snapshot.
  if not self:originalMix() then r.PCM_Source_Destroy(source);return end
  -- Returning to A can expose changed take fields. Recheck the exact
  -- mapping before snapshotting them, even without a project revision.
  if mode~="keep" then m.planStamp=nil end
  if not self:checkMix() then r.PCM_Source_Destroy(source);return end
  if mode~="keep" and planChanged(plan,m.plan) then
    r.PCM_Source_Destroy(source);return self:notice(m.plan.reason or updated)
  end
  local desc=mode=="transient" and "MARINE: Replace sample at transient" or
    (mode=="sync" and "MARINE: Replace sample synced to tempo" or
     "MARINE: Replace selected sample")
  local ok,reason,refreshed=replaceSource(self,m,plan,source,desc)
  if ok==nil then return self:notice(reason) end
  self.compare,self.rackNext,self.compareLoop=nil,nil,nil
  if ok then refreshed=pcall(self.refreshPeaks,self,m.item,m.take) and refreshed end
  refreshed=pcall(r.UpdateArrange) and refreshed
  if not ok then return self:notice(reason or "REPLACE FAILED") end
  self:notice(refreshed and "SAMPLE REPLACED" or "SAMPLE REPLACED / CHECK VIEW")
end
function work:applyMix()
  if self.compare and self.compare.transientJob then return self:notice("READING TRANS") end
  local heard=self.compare and self.compare.plan
  if not self:checkMix() or not self.compare.token then return end
  local m=self.compare
  local row=m.candidate
  local blocked=writeBlocked(self,m)
  if blocked then return self:notice(blocked) end
  if locked(m.item) then return self:notice("ITEM LOCKED") end
  if stretchCount(m.take)>0 then return self:notice("STRETCHED TAKE") end
  local plan=self:comparePlan(m,row,m.mode)
  if not plan.ok then return self:notice(plan.reason or "CANNOT APPLY") end
  if m.mode~="keep" and planChanged(heard,plan) then
    -- A change first observed on APPLY has not been auditioned yet.
    m.planStamp=nil
    if self:checkMix() then self:notice(m.mode=="transient" and "TRANS UPDATED / CHECK B" or "SYNC UPDATED / CHECK B") end
    return
  end
  if not r.SetMediaItemTake_Source or not r.GetSetMediaItemTakeInfo_String or
    (m.mode~="keep" and not r.SetMediaItemTakeInfo_Value) or
    (m.mode=="sync" and not r.SetMediaItemInfo_Value) then return self:notice("CANNOT APPLY") end
  -- Validate the candidate before ending the temporary comparison.
  local source=r.PCM_Source_CreateFromFile(row.path)
  if not source then return self:notice("SOURCE OFFLINE") end
  local length,beats=r.GetMediaSourceLength(source)
  if beats or not length or length~=row.duration or r.GetMediaSourceNumChannels(source)>2 or
    length<=plan.offset or length<=takeOffset(m.take) then
    r.PCM_Source_Destroy(source);return self:notice("CHECK SOURCE / OFFSET")
  end
  if m.mode=="transient" then
    return scanTransient(self,m,row,nil,function(result,src)
      if result.timeB~=plan.candidateTransient then
        r.PCM_Source_Destroy(src)
        m.plan={ok=false,pending=true,mode="transient",reason="TRANS UPDATED / CHECK B"}
        self:originalMix(m.plan.reason)
        return
      end
      commitMix(self,m,src,plan)
    end,source)
  end
  commitMix(self,m,source,plan)
end

end)()
