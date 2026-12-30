-- Bind the actual tempo and meter on both sides of a note audition.
-- Identical item boundaries do not imply identical event times inside it.
local function renderTempo(precise)
  local n,d,bpm=r.TimeMap_GetTimeSigAtTime(proj,0)
  local hash=fold(5381,string.pack("iid",n,d,bpm))
  for i=0,r.CountTempoTimeSigMarkers(proj)-1 do
    local ok,time,_,_,tempo,num,den,ramp=r.GetTempoTimeSigMarker(proj,i)
    requireThat(ok,"SNAPSHOT_UNAVAILABLE")
    hash=fold(hash,string.pack("ddiiB",time,tempo,num,den,ramp and 1 or 0))
    -- REAPER's PT lines keep 12 decimals of time and 10 of BPM. Preserve
    -- the missing digits for the disposable MIDI worker only. Neither the
    -- live stamp nor the shared tempo proof is rounded.
    if precise and (time~=tonumber(string.format("%.12f",time)) or tempo~=tonumber(string.format("%.10f",tempo))) then
      precise[#precise+1]=string.format("%d,%.17g,%.17g;",i,time,tempo)
    end
  end
  return hash
end
-- The offline worker reopens the frozen snapshot before each render. Compare
-- live audio state, excluding selection, before accepting another decision.
local function renderStamp(includeMarkers,previous,guard,precise)
  local clock
  if previous then
    clock=(function()
--@@STATE_CLOCK@@
    end)()(previous,revision,fold)
  end
  local hash,bytes=renderTempo(precise),0
  if includeMarkers then
    for i=0,r.CountProjectMarkers(proj)-1 do
      local ok,region,start,finish,name,id,color=r.EnumProjectMarkers3(proj,i)
      requireThat(ok and ok>0,"SNAPSHOT_UNAVAILABLE")
      hash=fold(fold(hash,string.pack("Bddii",region and 1 or 0,start,finish,id,color)),name)
    end
  end
  for i=-1,count-1 do
    local t=i<0 and r.GetMasterTrack(proj) or r.GetTrack(proj,i)
    local started=clock and os.time()
    local ok,chunk=r.GetTrackStateChunk(t,"",false)
    local finished=clock and os.time()
    if guard then guard() end
    requireThat(ok and chunk~="","SNAPSHOT_UNAVAILABLE")
    bytes=bytes+#chunk
    if bytes>8*1024*1024 then
      error({error="SNAPSHOT_TOO_LARGE",details=guard and {phase="render_preflight",
        resource="snapshot_bytes",track_number=i+1,observed=bytes,limit=8*1024*1024} or nil},0)
    end
    chunk=chunk:gsub("\n%s*SEL [^\n]*",""):gsub("\n%s*LASTSEL [^\n]*","")
    if clock then chunk=clock.map(i,chunk,started,finished) end
    hash=fold(fold(hash,chunk),string.format("%.17g",number(t,"D_VOL")))
  end
  local tag=string.format("%016x",hash)
  if clock then return clock.result(tag) end
  return tag
end

-- Resolve the actual media source inside the same Action as the track lookup.
-- No file paths, raw samples or native pointers cross the IPC boundary.
local localRenderMs=16000
local function window(start,length,limit)
  start,length=tonumber(start),tonumber(length)
  requireThat(start and start%1==0 and start>=0 and start<=86400000 and
    length and length%1==0 and length>=20 and length<=(limit or 4000),"BAD_WINDOW")
  requireThat((r.GetPlayState()&4)==0,"RECORDING")
  pcm={string.format("@pcm %d %d",start,length)}
  return {start_ms=start,end_ms=start+length,duration_ms=length,position="pre_fx",sample_rate_hz=48000,channels=2}
end
-- A selection can change without advancing REAPER's project revision. Share
-- one snapshot within a planning pass (including variants), then rescan the
-- entire set together at every decision and forward-write boundary. A moved
-- selection never prevents recovery of bytes we can still prove are ours.
local areaGuard={tokens={}}
function areaGuard.verify(duringWrite)
  if #areaGuard.tokens==0 then return end
  local current,selected=areaIO.resolveAll(areaGuard.tokens,duringWrite)
  for _,id in ipairs(areaGuard.tokens) do
    local entry=current[id]
    requireThat(entry and entry.track and entry.row and entry.row.area_ref==id,"AREA_CHANGED")
    local row=entry.row
    requireThat(row.editable and row.kind=="media","AREA_NOT_EDITABLE")
    if id:match("^az_%x+_s_") then
      requireThat(selected and selected[row.track_ref]==true,"AREA_CHANGED")
    end
    if areaGuard.rows then
      local prior=areaGuard.rows[id]
      requireThat(prior and prior.track==entry.track and prior.row.track_ref==row.track_ref
        and prior.row.start_seconds==row.start_seconds and prior.row.end_seconds==row.end_seconds
        and prior.row.start_qn==row.start_qn and prior.row.end_qn==row.end_qn,"AREA_CHANGED")
    end
  end
  areaGuard.rows=areaGuard.rows or current
  return selected
end
function areaGuard.plan(first)
  -- At most 32 media operations and the two scope headers. Larger requests
  -- can only rename tracks and are handled by the ordinary batch limits.
  if #a-first>33 or not request:find(",az_",1,true) then return end
  local seen={}
  for i=first,#a do
    local spec,id=a[i]
    if spec:match("^[Mw],") then id=spec:match("^[Mw],[%w_]+,area,(az_[%w_]+),")
    elseif spec:match("^e,") then id=spec:match(",within,(az_[%w_]+),")
    elseif i==first and spec:match("^q,") then id=spec:match(",region,(az_[%w_]+),") end
    if id and not seen[id] then
      areaGuard.tokens[#areaGuard.tokens+1]=id
      seen[id]=true
    end
  end
  areaGuard.verify()
  if renderCopy and areaGuard.rows then renderCopy.verifyAreas=areaGuard.verify end
end
function areaGuard.media(id,trackRef,track)
  if not areaGuard.rows then
    -- Standalone timeline queries use a single reference.
    areaGuard.tokens[1]=id
    areaGuard.verify()
  end
  local entry=areaGuard.rows[id]
  requireThat(entry,"AREA_CHANGED")
  requireThat((not trackRef or entry.row.track_ref==trackRef) and (not track or entry.track==track),
    "AREA_TRACK_MISMATCH")
  return entry.row,entry.track
end

-- The host resolves the reference before the client can ask for a plan.
-- Repeat the very same mapping inside prepare, approval, trial and choose.
-- Round both edges inward on the existing ms grid (ignore sub-ns RPP noise).
local function regionWindow(spec,limit)
  limit=limit or 4000
  local id,lo,hi,before,after=spec:match("^([%w_]+),([%d%-]+),([%d%-]+),(%d+),(%d+)$")
  requireThat(id and ((lo=="-" and hi=="-") or (lo:match("^%d+$") and hi:match("^%d+$"))),"BAD_QUERY")
  local area=id:match("^az_")
  local row=area and areaGuard.media(id) or markerIO.resolve(id)
  local origin,edge=row.start_seconds*1000,row.end_seconds*1000
  local left,right=tonumber(lo) or 0,tonumber(hi) or edge-origin
  -- Offsets are relative to the actual boundary, never to a rounded origin.
  local tolerance=5e-7
  local first=math.ceil(origin+left-tolerance)
  local last=math.floor((hi=="-" and edge or origin+right)+tolerance)
  before,after=tonumber(before),tonumber(after)
  local start,finish=first-before,last+after
  if last<=first or left<0 or right<=left or right>edge-origin+tolerance
      or (hi~="-" and right>86400000) or before>4000 or after>4000
      or start<0 or start>86400000 or finish-start<20 or finish-start>limit then
    local span=math.floor(edge+tolerance)-math.ceil(origin-tolerance)
    error({error=area and "BAD_AREA_WINDOW" or "BAD_REGION_WINDOW",
      details={[area and "area_usable_ms" or "region_usable_ms"]=math.max(0,span),
      start_ms=start,duration_ms=finish-start,min_duration_ms=20,max_duration_ms=limit}},0)
  end
  if area then
    row={area_ref=id,track_ref=row.track_ref,number=row.number,name=row.name,
      start_seconds=row.start_seconds,end_seconds=row.end_seconds}
  else row.start_seconds,row.end_seconds=nil,nil end
  row.start_ms,row.end_ms=origin,edge
  row.before_ms,row.after_ms=before,after
  if lo~="-" then
    local excerpt=array()
    excerpt[1],excerpt[2]=left,right
    row.within_ms=excerpt
  end
  return row,start,finish-start
end
if op=="timeline" and a[4]=="region_window" then
  requireThat(a[5] and (not a[6] or a[6]=="local") and not a[7],"BAD_QUERY")
  local row
  row,result.start_ms,result.duration_ms=regionWindow(a[5],a[6] and localRenderMs)
  result[row.area_ref and "area" or "region"]=row
  areaGuard.verify()
  return result
end
local function mediaReason(t,w)
  if w.position~="pre_fx" then return "POSITION_UNAVAILABLE" end
  local start,finish=w.start_ms/1000,(w.start_ms+w.duration_ms)/1000
  local midi,audio=false,false
  for j=0,r.CountTrackMediaItems(t)-1 do
    local item=r.GetTrackMediaItem(t,j)
    local pos=r.GetMediaItemInfo_Value(item,"D_POSITION")
    if pos<finish and pos+r.GetMediaItemInfo_Value(item,"D_LENGTH")>start
      and r.GetMediaItemInfo_Value(item,"B_MUTE")==0 then
      if r.GetMediaItemInfo_Value(item,"B_ALLTAKESPLAY")~=0 then return "MULTIPLE_TAKES" end
      local take=r.GetActiveTake(item)
      if take and r.TakeIsMIDI(take) then midi=true
      elseif take then
        local source=r.GetMediaItemTake_Source(take)
        if not source or r.GetMediaSourceNumChannels(source)<1 or
          r.GetMediaSourceSampleRate(source)<=0 then return "SOURCE_UNAVAILABLE" end
        audio=true
      end
    end
  end
  if audio then return end
  return midi and "MIDI_BEFORE_INSTRUMENT" or "NO_MEDIA_IN_WINDOW"
end
local function stem(t,w,before,after)
  requireThat(#pcm<=4,"BAD_TARGETS")
  local reason=mediaReason(t,w)
  pcm[#pcm+1]=string.format("%d %s %.17g %.17g %s",number(t,"IP_TRACKNUMBER"),ref(t),
                            before,after,reason or "ok")
end
