-- Bind the actual tempo and meter on both sides of a note audition.
-- Identical item boundaries do not imply identical event times inside it.
local function renderTempo()
  local n,d,bpm=r.TimeMap_GetTimeSigAtTime(proj,0)
  local hash=fold(5381,string.pack("iid",n,d,bpm))
  for i=0,r.CountTempoTimeSigMarkers(proj)-1 do
    local ok,time,_,_,tempo,num,den,ramp=r.GetTempoTimeSigMarker(proj,i)
    requireThat(ok,"SNAPSHOT_UNAVAILABLE")
    hash=fold(hash,string.pack("ddiiB",time,tempo,num,den,ramp and 1 or 0))
  end
  return hash
end
-- The offline worker reopens the frozen snapshot before each render. Compare
-- live audio state, excluding selection, before accepting another decision.
local function renderStamp(includeMarkers,previous,guard)
  local clock
  if previous then
    clock=(function()
--@@STATE_CLOCK@@
    end)()(previous,revision,fold)
  end
  local hash,bytes=renderTempo(),0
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
local function window(start,length)
  start,length=tonumber(start),tonumber(length)
  requireThat(start and start%1==0 and start>=0 and start<=86400000 and
    length and length%1==0 and length>=20 and length<=4000,"BAD_WINDOW")
  requireThat((r.GetPlayState()&4)==0,"RECORDING")
  pcm={string.format("@pcm %d %d",start,length)}
  return {start_ms=start,end_ms=start+length,duration_ms=length,position="pre_fx",sample_rate_hz=48000,channels=2}
end
-- The host resolves the reference before the client can ask for a plan.
-- Repeat the very same mapping inside prepare, approval, trial and choose.
-- Round both edges inward on the existing ms grid (ignore sub-ns RPP noise).
local function regionWindow(spec)
  local id,lo,hi,before,after=spec:match("^([%w_]+),([%d%-]+),([%d%-]+),(%d+),(%d+)$")
  requireThat(id and ((lo=="-" and hi=="-") or (lo:match("^%d+$") and hi:match("^%d+$"))),"BAD_QUERY")
  local row=markerIO.resolve(id)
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
      or start<0 or start>86400000 or finish-start<20 or finish-start>4000 then
    local span=math.floor(edge+tolerance)-math.ceil(origin-tolerance)
    error({error="BAD_REGION_WINDOW",details={region_usable_ms=math.max(0,span),
      start_ms=start,duration_ms=finish-start,min_duration_ms=20,max_duration_ms=4000}},0)
  end
  row.start_ms,row.end_ms=origin,edge
  row.start_seconds,row.end_seconds=nil,nil
  row.before_ms,row.after_ms=before,after
  if lo~="-" then
    local excerpt=array()
    excerpt[1],excerpt[2]=left,right
    row.within_ms=excerpt
  end
  return row,start,finish-start
end
if op=="timeline" and a[4]=="region_window" then
  requireThat(a[5] and not a[6],"BAD_QUERY")
  result.region,result.start_ms,result.duration_ms=regionWindow(a[5])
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
