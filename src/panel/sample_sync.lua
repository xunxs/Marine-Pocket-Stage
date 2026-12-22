-- Shared tempo / playback-rate model for sample audition and placement.
-- Pure Lua: no REAPER API, no audio decoding, no UI state. Audition, the
-- expanded sample browser and L04 placement all call compute() so the source
-- tempo, target tempo, playback rate and effective duration agree.
--
-- Tempo math: a loop of D seconds at S BPM covers D*S/60 quarter notes.
-- Played at rate r (source seconds per output second) it lasts D/r seconds
-- and spans (D/r)*T/60 quarter notes of a project running at T BPM.
-- 120 BPM, 4 s, 2 bars of 4/4 at 150 BPM -> rate 1.25, effective 3.2 s.
local sampleSync={}
local MIN_BPM,MAX_BPM=20,400
local MIN_RATE,MAX_RATE=0.25,4.0
sampleSync.MIN_BPM,sampleSync.MAX_BPM=MIN_BPM,MAX_BPM
sampleSync.MIN_RATE,sampleSync.MAX_RATE=MIN_RATE,MAX_RATE

local floor,abs=math.floor,math.abs
local function num(v)
  v=tonumber(v)
  if not v or v~=v then return nil end
  return v
end
local function validBpm(v)
  v=num(v)
  if v and v>=MIN_BPM and v<=MAX_BPM then return v end
end
local function positive(v)
  v=num(v)
  if v and v>0 then return v end
end
sampleSync.validBpm=validBpm

local function fmtNum(v)
  if not v then return "?" end
  if abs(v-floor(v+.5))<1e-6 then return tostring(floor(v+.5)) end
  local s=string.format("%.2f",v):gsub("0+$",""):gsub("%.$","")
  return s
end
local function fmtRate(r)
  if abs(r-1)<1e-6 then return "1.00" end
  local s=string.format("%.3f",r):gsub("0+$",""):gsub("%.$","")
  local whole,dec=s:match("^(%d+)%.?(%d*)$")
  if not whole then return string.format("%.2f",r) end
  if #dec<2 then dec=dec..string.rep("0",2-#dec) end
  return whole.."."..dec
end
sampleSync.fmtNum=fmtNum
sampleSync.fmtRate=fmtRate

-- opts:
--   duration    source length in seconds
--   sourceBpm   file / folder / manual tag BPM, nil when unknown
--   targetBpm   project tempo
--   bars        explicit bar count tag (optional)
--   tsNum,tsDen project meter, default 4/4
--   sync        SYNC enabled by the user
--   preserve    keep pitch when the rate changes (default true)
--   loop        LOOP enabled by the user
--   playing     project transport is playing
--   userRate    0.5 / 1 / 2 (or any rate inside MIN_RATE..MAX_RATE)
--   native      host and extension can change playback speed (default true)
function sampleSync.compute(o)
  o=o or {}
  local duration=positive(o.duration)
  local sourceBpm=validBpm(o.sourceBpm)
  local targetBpm=validBpm(o.targetBpm)
  local tsNum=num(o.tsNum) or 4
  local tsDen=num(o.tsDen) or 4
  if tsNum<1 or tsDen<1 then tsNum,tsDen=4,4 end
  local userRate=num(o.userRate) or 1
  if userRate<MIN_RATE-1e-9 or userRate>MAX_RATE+1e-9 then userRate=1 end
  local sync=o.sync and true or false
  local preserve=o.preserve~=false
  local loop=o.loop and true or false
  local playing=o.playing and true or false
  local native=o.native~=false
  local beatsPerBar=tsNum*4/tsDen
  local sourceBeats=(duration and sourceBpm) and duration*sourceBpm/60 or nil
  local bars=num(o.bars)
  if not bars and sourceBeats then bars=sourceBeats/beatsPerBar end

  local tempoRate=1
  local requestedRate=userRate
  if sync and sourceBpm and targetBpm then
    tempoRate=targetBpm/sourceBpm
    requestedRate=tempoRate*userRate
  end
  local fallback,reason=false,nil
  if sync then
    if not sourceBpm then fallback,reason=true,"NO BPM"
    elseif not targetBpm then fallback,reason=true,"NO TARGET"
    elseif not native then fallback,reason=true,"NO STRETCH"
    elseif requestedRate<MIN_RATE-1e-9 or requestedRate>MAX_RATE+1e-9 then fallback,reason=true,"RATE RANGE"
    end
  else
    if not native and abs(requestedRate-1)>1e-9 then fallback,reason=true,"NO STRETCH"
    elseif requestedRate<MIN_RATE-1e-9 or requestedRate>MAX_RATE+1e-9 then fallback,reason=true,"RATE RANGE"
    end
  end
  local rate=fallback and 1 or requestedRate
  local active=sync and not fallback and sourceBpm~=nil and targetBpm~=nil
  local effectiveDuration=duration and duration/rate or nil
  local loopQN=(active and effectiveDuration and targetBpm) and effectiveDuration*targetBpm/60 or nil
  local beatLoop=active and playing
  local beatSeconds=sourceBpm and 60/sourceBpm or nil
  return {
    duration=duration,
    sourceBpm=sourceBpm, targetBpm=targetBpm, bars=bars,
    tsNum=tsNum, tsDen=tsDen, beatsPerBar=beatsPerBar,
    sourceBeats=sourceBeats, beatSeconds=beatSeconds, loopQN=loopQN,
    sync=sync, preserve=preserve, loop=loop or beatLoop, userLoop=loop,
    playing=playing, userRate=userRate, tempoRate=tempoRate,
    requestedRate=requestedRate, rate=rate, effectiveDuration=effectiveDuration,
    active=active, beatLoop=beatLoop, fallback=fallback and true or false,
    reason=reason, changed=abs(rate-1)>1e-9,
    pitch=(abs(rate-1)>1e-9) and preserve or false,
    native=native,
  }
end

-- L04 placement summary. Always names the mode (SYNC / ORIGINAL), the tempo
-- and rate, the effective length and the pitch mode so the drag ghost and the
-- inserted item can be checked against the audition model.
function sampleSync.placeLabel(m)
  if not m then return "" end
  local len=string.format("%.2f s",m.effectiveDuration or m.duration or 0)
  if m.fallback then
    local reason=m.reason
    if reason=="NO STRETCH" and m.extension==false then reason="OLD DECK" end
    return "原速 / ORIGINAL  "..len..(reason and ("  "..reason) or "")
  end
  local tag=m.changed and (m.preserve and "PITCH" or "VARISPEED") or nil
  if m.active then
    return "SYNC  "..fmtNum(m.sourceBpm).."→"..fmtNum(m.targetBpm)..
      "  ×"..fmtRate(m.rate).."  "..len..(tag and ("  "..tag) or "")
  end
  return "ORIGINAL  "..fmtRate(m.rate).."x  "..len..(tag and ("  "..tag) or "")
end

-- Fraction of the loop [0,1) that matches a project quarter-note position.
-- Starting the source at that fraction keeps the loop on the project beat.
function sampleSync.phase(qn,loopQN)
  qn,loopQN=num(qn),num(loopQN)
  if not qn or not loopQN or loopQN<=0 then return 0 end
  local p=(qn%loopQN)/loopQN
  if p<0 or p>=1 then p=0 end
  return p
end

function sampleSync.startFraction(m,qn)
  if m and m.beatLoop and m.loopQN and m.loopQN>0 then return sampleSync.phase(qn,m.loopQN) end
  return 0
end

-- Short UI text: returns info and an optional right-hand tag. Fallback always
-- says 原速 / ORIGINAL so a refused speed change is never mistaken for sync.
function sampleSync.describe(m)
  if not m then return "",nil end
  if m.fallback then
    local reason=m.reason
    if reason=="NO STRETCH" and m.extension==false then reason="OLD DECK" end
    return "原速 / ORIGINAL",reason
  end
  if m.active then
    local tag=m.changed and (m.preserve and "PITCH" or "VARISPEED") or nil
    return fmtNum(m.sourceBpm).."→"..fmtNum(m.targetBpm).."  ×"..fmtRate(m.rate),tag
  end
  local bpm=m.sourceBpm and fmtNum(m.sourceBpm) or "?"
  local tag=m.changed and (m.preserve and "PITCH" or "VARISPEED") or "ORIGINAL"
  return bpm.." BPM "..fmtRate(m.rate).."x",tag
end

return sampleSync
