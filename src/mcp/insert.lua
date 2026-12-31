-- Approved additions only. No arbitrary plug-in names, absolute paths or RPP chunks.
local stock={ReaEQ=true,ReaComp=true,ReaLimit=true,ReaDelay=true,
             ReaVerbate=true,ReaSynth=true,ReaGate=true}
local function clipSpace(o,start,finish,ignore,liveOnly,area)
  check(start>=0 and finish>start and finish<=86400,"INVALID_ITEM_BOUNDS")
  local function free(pos,len,anchored)
    local tolerance=(area or anchored) and math.max(1,finish)*2^-48 or 1e-8
    check(pos+len<=start+tolerance or pos>=finish-tolerance,"ITEM_OVERLAP")
  end
  if not o.new or liveOnly then
    for i=0,r.CountTrackMediaItems(o.t)-1 do
      local it=r.GetTrackMediaItem(o.t,i)
      if it~=ignore then free(r.GetMediaItemInfo_Value(it,"D_POSITION"),r.GetMediaItemInfo_Value(it,"D_LENGTH")) end
    end
  end
  if liveOnly then return end
  o.clips=o.clips or {}
  for _,bounds in ipairs(o.clips) do free(bounds[1],bounds[2],bounds[3]) end
  o.clips[#o.clips+1]={start,finish-start,area}
  depend(string.format("%.17g,%.17g",start,finish))
end
local audioEdit={satisfied={}}
function audioEdit.clipSource(step,src)
  check(r.GetMediaSourceType(src,"")=="WAVE" and not r.GetMediaSourceParent(src),"UNSUPPORTED_AUDIO_SOURCE")
  local path=r.GetMediaSourceFileName(src,"")
  check(type(path)=="string","SOURCE_CHANGED")
  local actual,reason=sampler.mediaSource(path,true)
  local file=step.media
  check(actual and actual.token==file.token and actual.public.sha256==file.public.sha256
    and actual.public.file:lower()==file.public.file:lower(),reason=="MEDIA_SCAN_LIMIT" and reason or "SOURCE_CHANGED")
  local len,qn=r.GetMediaSourceLength(src)
  local sr,n=r.GetMediaSourceSampleRate(src),r.GetMediaSourceNumChannels(src)
  check(not qn and len and len>0 and len<math.huge and sr and sr>0 and sr<math.huge and (n==1 or n==2),"INVALID_WAV")
  if step.length then
    check(len==step.length and sr==step.rate and n==step.channels,"SOURCE_CHANGED")
  else
    step.length,step.rate,step.channels=len,sr,n
  end
  return actual.public.file
end
local function inspectWav(step,name)
  local file,why=sampler.clipFile(name)
  if not file then
    local path=array()
    path[1],path[2],path[3]="operations",result.operation_index-1,"file"
    error({error=why=="SAMPLE_MISSING" and "SOURCE_UNAVAILABLE" or why,
      operation_index=result.operation_index,path=path},0)
  end
  step.media,step.name=file,file.public.file:match("[^/]+$")
  local src=r.PCM_Source_CreateFromFile(file.path)
  check(src,"SOURCE_UNAVAILABLE")
  local ok,err=pcall(audioEdit.clipSource,step,src)
  r.PCM_Source_Destroy(src)
  if not ok then error(err,0) end
  depend(file.public.file);depend(file.token);depend(file.public.sha256)
  depend(string.pack("ddd",step.length,step.rate,step.channels))
end
local noteCount,satisfiedNotes=0,{}
-- One selection per live Action, even for mixed plans and satisfied edits.
-- A changed selection stops forward writes, never recovery of proven bytes.
local requiredSelection
local function checkSelection()
  if requiredSelection then arrange.check(requiredSelection,"STALE_ITEM_SELECTION") end
end
local function parseNotes(data,step)
  local extended,timed=data:sub(1,3)=="nc,",data:sub(1,3)=="nm,"
  local width=timed and 38 or extended and 22 or 20
  if extended or timed then data=data:sub(4) end
  local len=step.lengthTicks
  check(data:match("^%x+$") and #data%width==0 and (len>0 or timed and len==0) and len<=100000000,"INVALID_MIDI")
  if timed then check(r.MIDI_GetPPQPosFromProjTime and r.MIDI_GetProjTimeFromPPQPos,"MIDI_UNAVAILABLE") end
  noteCount=noteCount+#data//width
  check(noteCount<=8192,"MIDI_BATCH_TOO_LARGE")
  local notes,ends={},{}
  local function ticks(ms)
    local time=step.start+ms/1000
    local qn=r.TimeMap2_timeToQN(proj,time)
    if not step.it then
      check(math.abs(r.TimeMap2_QNToTime(proj,qn)-time)<1e-8,"MIDI_UNAVAILABLE")
    end
    return (qn-step.qn)*960
  end
  for j=1,#data,width do
    local function val(k,n) return tonumber(data:sub(j+k,j+k+n-1),16) end
    local n={order=j,index=#notes+1}
    local pos,dur,ch,ms
    if timed then
      pos,dur=unpackValue(data:sub(j,j+15)),unpackValue(data:sub(j+16,j+31))
      n.pitch,n.vel,ch=val(32,2),val(34,2),val(36,2)
      ms,ch=ch>=128,ch&127
    else
      pos,dur,n.pitch,n.vel=val(0,8),val(8,8),val(16,2),val(18,2)
      ch=extended and val(20,2) or 1
    end
    check(pos>=0 and dur>0 and n.pitch<128 and n.vel>0 and n.vel<128 and ch>=1 and ch<=16,"INVALID_NOTE")
    n.ch=ch-1
    if ms then
      check(pos+dur<=step.length*1000+1e-7 and pos+dur<=86400000,"INVALID_NOTE")
      n.ms,n.duration=pos,dur
      n.pos,n.finish=ticks(pos),ticks(pos+dur)
      check(n.pos>=-1e-5 and n.finish>n.pos,"MIDI_RESOLUTION")
      step.timed=true
    else
      check(math.tointeger(pos) and math.tointeger(dur) and pos+dur<=len+(step.msBounds and 1e-7 or 0),"INVALID_NOTE")
      n.pos,n.finish=pos,pos+dur
    end
    notes[#notes+1]=n
  end
  table.sort(notes,function(x,y) return x.pos<y.pos or x.pos==y.pos and x.order<y.order end)
  for _,n in ipairs(notes) do
    local lane=n.ch*128+n.pitch
    check(n.pos>=(ends[lane] or 0)-(timed and 1e-7 or 0),"NOTE_OVERLAP")
    ends[lane]=n.finish
  end
  -- Before insertion there is no take. Bind the project mapping of both
  -- edges and every requested ms endpoint, including interior tempo edits.
  if (step.timed or scope) and not step.it then
    local function mapping()
      local start=r.TimeMap2_timeToQN(proj,step.start)
      local stop=r.TimeMap2_timeToQN(proj,step.start+step.length)
      check(math.abs(start-step.qn)<1e-8 and math.abs((stop-start)*960-len)<1e-5 and
        math.abs(r.TimeMap2_QNToTime(proj,start)-step.start)<1e-8 and
        math.abs(r.TimeMap2_QNToTime(proj,stop)-step.start-step.length)<1e-8,"MIDI_UNAVAILABLE")
      local hash=noteIO.fnv(5381,string.pack("dd",start,stop))
      for _,n in ipairs(notes) do
        if n.ms then hash=noteIO.fnv(hash,string.pack("dd",ticks(n.ms),ticks(n.ms+n.duration)))
        elseif scope or step.area then
          hash=noteIO.fnv(hash,string.pack("dd",r.TimeMap2_QNToTime(proj,start+n.pos/960),
            r.TimeMap2_QNToTime(proj,start+n.finish/960)))
        end
      end
      return hash
    end
    local proof=mapping()
    depend(proof)
    step.checkProject=function() check(mapping()==proof,"PLAN_CHANGED") end
  end
  return notes
end

-- Project a bounded view of the parsed destination, never the input JSON.
-- A new item has no take yet. An existing take already has rounded endpoints.
local function plannedNote(step,n)
  local a,b
  if step.take then
    a=r.MIDI_GetProjTimeFromPPQPos(step.take,n.a)
    b=r.MIDI_GetProjTimeFromPPQPos(step.take,n.b)
  elseif n.ms then
    a,b=step.start+n.ms/1000,step.start+(n.ms+n.duration)/1000
  else
    a=r.TimeMap2_QNToTime(proj,step.qn+n.pos/960)
    b=r.TimeMap2_QNToTime(proj,step.qn+n.finish/960)
  end
  if not (type(a)=="number" and type(b)=="number" and -math.huge<a and a<b and b<math.huge) then return end
  return {note_index=n.index,pitch=n.pitch,channel=n.ch+1,velocity=n.vel,
    project_seconds=a,project_end_seconds=b,start_ppq=n.a,end_ppq=n.b}
end

local function notePreviews()
  -- Share one timeline page across the whole batch. Give small clips their
  -- full share even when a much longer clip comes first.
  local clips={}
  for i,step in ipairs(steps) do
    if step.notes then clips[#clips+1]=i end
  end
  if #clips==0 then return end
  table.sort(clips,function(a,b)
    local x,y=#steps[a].notes,#steps[b].notes
    return x<y or x==y and a<b
  end)
  local left,views=128,{}
  for j,i in ipairs(clips) do
    local step,rows=steps[i],array()
    local view={operation_index=step.operation,timing=step.take and "source_ppq" or "project",rows=rows}
    for k=1,math.min(#step.notes,left//(#clips-j+1)) do
      local ok,row=pcall(plannedNote,step,step.notes[k])
      if not ok or not row then view.reason="timing_unavailable";break end
      rows[k]=row
    end
    left=left-#rows
    view.truncated=#rows<#step.notes
    views[tostring(i)]=view
  end
  return views
end

-- Resolve each absolute project-time endpoint independently. A tempo
-- transition can change the source length of a note with fixed duration.
local function sourceTiming(take,step,tail,verify)
  local function ppq(tick) return r.MIDI_GetPPQPosFromProjQN(take,step.qn+tick/960) end
  local function seconds(at)
    check(r.MIDI_GetProjTimeFromPPQPos,"MIDI_UNAVAILABLE")
    local time=r.MIDI_GetProjTimeFromPPQPos(take,at)
    check(type(time)=="number" and math.abs(time)<math.huge,"MIDI_UNAVAILABLE")
    return time
  end
  local hash,ends=5381,{}
  local function endpoint(ms,tick)
    local mapped=ppq(tick)
    local time=ms and step.start+ms/1000 or seconds(mapped)
    local at,actual,proof=noteIO.endpoint(take,time,mapped)
    hash=noteIO.fnv(hash,proof)
    return at,actual
  end
  if step.checkProject then step.checkProject() end
  local left,right
  if step.area then
    left=noteIO.boundary(take,step.area.start_seconds)
    right=noteIO.boundary(take,step.area.end_seconds)
    check(left<right,"MIDI_RESOLUTION")
  end
  if step.it then
    check(r.GetMediaItemInfo_Value(step.it,"D_POSITION")*1000==step.before.start_ms and
      r.GetMediaItemInfo_Value(step.it,"D_LENGTH")*1000==step.before.length_ms,"ITEM_CHANGED")
  elseif scope then
    -- Configured resolution and actual source mapping must agree, including
    -- when a short item's native end marker is beyond the visible edge.
    check(math.abs(ppq(0))<1e-5 and math.abs(ppq(960)-newTakes.grid)<1e-5,"MIDI_AUDITION_CHANGED")
  end
  if not step.it and (scope or step.area) then
    local function at(tick)
      local p=noteIO.exact(take,step.qn+tick/960)
      check(not left or p>=left and p<right,"MIDI_RESOLUTION")
      hash=noteIO.fnv(hash,string.pack("i8d",p,seconds(p)))
    end
    for _,e in ipairs(step.cc or {}) do at(e.tick) end
    for _,e in ipairs(step.bends or {}) do at(e.at) end
  end
  for _,n in ipairs(step.notes) do
    local a,b
    if n.ms then
      local first,last
      a,first=endpoint(n.ms,n.pos)
      b,last=endpoint(n.ms+n.duration,n.finish)
      check(b>a,"MIDI_RESOLUTION")
      check(last>first,"MIDI_UNAVAILABLE")
      if not verify and not step.example then
        step.example={note_index=n.index,start_ms=n.ms,duration_ms=n.duration,
          actual_start_ms=(first-step.start)*1000,actual_duration_ms=(last-first)*1000,start_ppq=a,end_ppq=b}
      end
    else
      local finish=ppq(n.finish)
      -- Adjacent ms and tick endpoints may represent the same half pulse.
      -- Resolve them with one tie rule. Retain the tick-only wire's rounding.
      if step.timed then
        a,b=endpoint(nil,n.pos),endpoint(nil,n.finish)
      else
        a,b=math.floor(ppq(n.pos)+.5),math.floor(finish+.5)
      end
      -- Preserve the legacy source-end convention for tick requests.
      if tail and n.finish==step.lengthTicks and math.abs(tail-finish)<=.50001 then b=tail end
      if scope then hash=noteIO.fnv(hash,string.pack("dd",seconds(a),seconds(b))) end
    end
    check(a>=0 and b>a and b<=0x7fffffff and (not tail or b<=tail),"MIDI_RESOLUTION")
    -- A legal request on a fractional edge can still round outside the
    -- actual selection at this take's resolution. Never shorten it silently.
    check(not left or a>=left and b<=right,"NOTE_OUTSIDE_WINDOW")
    local lane=n.ch*128+n.pitch
    check(a>=(ends[lane] or 0),"NOTE_OVERLAP")
    ends[lane]=b
    if verify then check(n.a==a and n.b==b,"PLAN_CHANGED")
    else n.a,n.b=a,b end
  end
  return hash
end

-- The same packed destination is checked on the original, in the
-- disposable renderer and on selection. Remove all old note endpoints,
-- without pairing ambiguous notes or reordering retained controllers.
local function midiPacket(take,step,raw)
  local events={}
  local function push(time,rank,flags,msg)
    events[#events+1]={time,rank,flags,msg,#events}
  end
  local at,pos,tail=0,1
  while pos<=#raw do
    local delta,flags,msg
    delta,flags,msg,pos=string.unpack("i4Bs4",raw,pos)
    if step.timed or scope then check(delta>=0,"UNSUPPORTED_MIDI_SOURCE") end
    at=at+delta
    if pos>#raw and msg==string.char(176,123,0) then tail=at end
    local typ=(msg:byte() or 0)>>4
    if typ~=8 and typ~=9 then push(at,1,flags,msg) end
  end
  if step.bends then
    -- The new take supplies the PPQ map. Build one complete, ordered
    -- image, so a successful return cannot hide coalesced or moved points.
    local function point(tick,rank,flags,msg)
      local pos=noteIO.exact(take,step.qn+tick/960)
      check(pos>=0 and tail and pos<tail,"MIDI_RESOLUTION")
      push(pos,rank,flags,msg)
    end
    for _,cc in ipairs(step.cc or {}) do
      point(cc.tick,-2,0,string.char(175+cc.channel,cc.controller,cc.value))
    end
    for _,bend in ipairs(step.bends) do point(bend.at,-1,bend.flags,bend.msg) end
  end
  if step.timed or scope then check(tail,"UNSUPPORTED_MIDI_SOURCE") end
  local timing=sourceTiming(take,step,tail)
  if step.it or step.timed or scope then
    step.checkTiming=function()
      check(sourceTiming(take,step,tail,true)==timing,"PLAN_CHANGED")
    end
  end
  for _,n in ipairs(step.notes) do
    push(n.a,2,0,string.char(0x90+n.ch,n.pitch,n.vel))
    push(n.b,0,0,string.char(0x80+n.ch,n.pitch,0))
  end
  table.sort(events,function(x,y)
    if x[1]~=y[1] then return x[1]<y[1] end
    if x[2]~=y[2] then return x[2]<y[2] end
    return x[5]<y[5]
  end)
  at=0
  for i,event in ipairs(events) do
    events[i]=string.pack("i4Bs4",event[1]-at,event[3],event[4])
    at=event[1]
  end
  return table.concat(events),timing
end

-- One scan per preflight, including inactive takes. Retain only pool IDs
-- and their owners, never event chunks or a cache across Actions.
local pools,owners
local function indexMidiPools()
  pools,owners={},{}
  for i=0,r.CountMediaItems(proj)-1 do
    local other=r.GetMediaItem(proj,i)
    for j=0,r.CountTakes(other)-1 do
      if r.TakeIsMIDI(r.GetTake(other,j)) then
        local ok,s=r.GetItemStateChunk(other,"",false)
        check(ok,"SHARED_MIDI_SOURCE")
        for guid in s:gmatch("\n%s*POOLEDEVTS%s+({[%x%-]+})") do
          local pool=guid:upper()
          pools[other]=pools[other]==nil and pool or false
          owners[pool]=owners[pool]==nil and other or false
        end
        break
      end
    end
  end
end
local function checkMidiSource(it,take)
  check(r.TakeIsMIDI(take) and r.GetMediaSourceFileName(r.GetMediaItemTake_Source(take),"")=="" and
    r.GetMediaItemTakeInfo_Value(take,"D_STARTOFFS")==0 and
    r.GetMediaItemTakeInfo_Value(take,"D_PLAYRATE")==1,"UNSUPPORTED_MIDI_SOURCE")
  if not pools then indexMidiPools() end
  local pool=pools[it]
  check(pool,"UNSUPPORTED_MIDI_SOURCE")
  check(owners[pool]==it,"SHARED_MIDI_SOURCE")
  return pool
end
local ccCount=0
local function midiOptions(body,step,item,len)
  local rest,pitch,raw=body:match("^(.*),cc,([%d%-]+),([%x%-]+)$")
  if not rest then return body,"" end
  local before=step.before
  check(not before or before.kind=="midi","NOT_MIDI")
  local detail=""
  if pitch~="-" then
    pitch=tonumber(pitch)
    check(pitch and pitch>=-127 and pitch<=127,"INVALID_TRANSPOSE")
    if not before or pitch~=before.transpose_semitones then
      step.pitch,item.transpose_semitones=pitch,pitch
      detail=string.format(" · 片段移调 %+d 半音",pitch)
    end
  end
  if raw=="-" then return rest,detail end
  check(raw:match("^%x+$") and #raw%14==0,"INVALID_CC")
  ccCount=ccCount+#raw//14
  check(ccCount<=4096,"CC_BATCH_TOO_LARGE")
  local events,byKey=array(),{}
  for i=1,#raw,14 do
    local tick,ch,cc,v=string.unpack(">I4BBB",(raw:sub(i,i+13):gsub("%x%x",function(h)
      return string.char(tonumber(h,16)) end)))
    check(tick<len and ch<16 and cc<120 and (v<128 or (before and v==255)),"INVALID_CC")
    local key=(tick*16+ch)*128+cc
    check(not byKey[key],"DUPLICATE_CC")
    local event={tick=tick,channel=ch+1,controller=cc}
    if v==255 then event.remove=true else event.value=v end
    byKey[key]=event;events[#events+1]=event
  end
  if before then
    check(not before.looped,"UNSUPPORTED_MIDI_SOURCE")
    checkMidiSource(step.it,step.take)
    depend(before.start_tick);depend(len)
    eachCC(step.take,before,function(e,j,original)
      local change=byKey[(e.tick*16+e.channel-1)*128+e.controller]
      if change then
        check(not change.existing and math.abs(original-e.tick)<1e-5,"AMBIGUOUS_CC")
        change.existing=j;change.old=e.value
      end
    end)
  end
  local changed=array()
  local removed,lanes=0,{}
  for _,e in ipairs(events) do
    if e.old~=e.value then
      if e.remove then removed=removed+1 end
      changed[#changed+1]=e
      lanes[e.controller]=true
    end
  end
  if #changed>0 then
    step.cc=changed;item.cc_changes=#changed;item.cc_removed=removed
    local controllers=array()
    for c=0,119 do if lanes[c] then controllers[#controllers+1]=c end end
    item.controllers=controllers
    local list=table.concat(controllers,",",1,math.min(#controllers,6))..(#controllers>6 and "…" or "")
    detail=detail..string.format(" · CC %s 写入 %d，删除 %d",list,#changed-removed,removed)
  end
  return rest,detail
end
-- Keep live values as well as the serialized version. A later setter must
-- not adopt a user's change to either a pending field or a retained one.
function audioEdit.facts(it,take)
  local facts={}
  for _,key in ipairs({"D_POSITION","D_LENGTH","D_VOL","B_MUTE","D_SNAPOFFSET","B_LOOPSRC",
      "D_FADEINLEN","D_FADEOUTLEN","D_FADEINLEN_AUTO","D_FADEOUTLEN_AUTO",
      "C_FADEINSHAPE","C_FADEOUTSHAPE","D_FADEINDIR","D_FADEOUTDIR"}) do
    facts[key]=r.GetMediaItemInfo_Value(it,key)
  end
  if not take then return facts end
  for _,key in ipairs({"D_STARTOFFS","D_PLAYRATE","B_PPITCH","D_PITCH","I_PITCHMODE","I_CHANMODE","D_PAN","D_VOL"}) do
    facts["take."..key]=r.GetMediaItemTakeInfo_Value(take,key)
  end
  local ok,name=r.GetSetMediaItemTakeInfo_String(take,"P_NAME","",false)
  check(ok,"ITEM_UNAVAILABLE")
  facts.name=name
  return facts
end
function audioEdit.source(step)
  local src=step.audio.source
  check(src,"SOURCE_UNAVAILABLE")
  check(r.GetMediaSourceType(src,"")=="WAVE","UNSUPPORTED_AUDIO_SOURCE")
  local path=r.GetMediaSourceFileName(src,"")
  local wav,why=sampler.mediaSource(path)
  check(wav,why)
  local info=wav.public
  local len,qn=r.GetMediaSourceLength(src)
  check(not qn and len*1000==step.before.source_length_ms and math.abs(len-info.frames/info.sample_rate_hz)<1e-10
    and r.GetMediaSourceSampleRate(src)==info.sample_rate_hz and r.GetMediaSourceNumChannels(src)==info.channels,
    "SOURCE_CHANGED")
  return wav.token..info.sha256
end
function audioEdit.plan(step,item,field,offset,rate,fadeIn,fadeOut)
  local before=step.before
  check(not before.looped and before.stretch_markers==0 and
    before.auto_fade_in_ms==0 and before.auto_fade_out_ms==0,"UNSUPPORTED_AUDIO_SOURCE")
  step.audio.proof=audioEdit.source(step)
  depend(step.audio.proof)
  depend(string.pack("dddd",before.source_offset_ms,before.play_rate,before.fade_in_ms,before.fade_out_ms))
  local function option(bits,key,host,label,unit,isTake)
    if bits=="-" then return before[key] end
    local value=unpackValue(bits)
    item[key]=value
    field(host,unit=="ms" and value/1000 or value,label..string.format("%.15g",value)..unit,isTake)
    return value
  end
  local length=item.length_ms or before.length_ms
  offset=option(offset,"source_offset_ms","D_STARTOFFS","源起点 ","ms",true)
  rate=option(rate,"play_rate","D_PLAYRATE",before.preserve_pitch and "保调速率 " or "不保调速率 ","×",true)
  fadeIn=option(fadeIn,"fade_in_ms","D_FADEINLEN","淡入 ","ms")
  fadeOut=option(fadeOut,"fade_out_ms","D_FADEOUTLEN","淡出 ","ms")
  check(offset>=0 and rate>=.01 and rate<=100 and offset+length*rate<=before.source_length_ms+1e-7,
    "INVALID_SOURCE_BOUNDS")
  check(fadeIn>=0 and fadeOut>=0 and fadeIn+fadeOut<=length+1e-7,"INVALID_FADE_BOUNDS")
end
local function planEdit(spec)
  local kind,id,version,data=spec:match("^([eE]),([%w_]+),(%x+),(.+)$")
  check(kind and not seen[id],"DUPLICATE_OPERATION")
  seen[id]=true
  local it=findItem(id)
  local before,chunkSize,controls,chunk=itemInfo(it)
  if before.item_version~=version then
    local stale=data:match("^notes,([ms]%x+),")
    if stale then noteIO.stale("ITEM_CHANGED",it,before,chunk,version,stale) end
    check(false,"ITEM_CHANGED")
  end
  check(not before.locked and r.CountTakes(it)==1 and r.GetMediaItemInfo_Value(it,"I_GROUPID")==0,
        "PROTECTED_ITEM")
  local take=r.GetActiveTake(it)
  local o=target(before.track_ref)
  local step={dst=o,it=it,take=take,before=before,fields={}}
  local item={item_ref=id,before=before}
  depend(version)
  local track,title=caption(o),encode(before.name,id)
  -- A strong left-to-right unit separates both labels and anchors the
  -- timestamp even when both names read right-to-left and contain digits.
  local summary=eventBatch and track..string.format(" · ms=%.3f / ",before.start_ms)..title
    or track.." / "..title..string.format(" · %.3f ms",before.start_ms)
  -- 'd' (velocity delta) is already a hex character. noteRanges validates
  -- all three tags at their fixed positions.
  local patch,ranges=data:match("^(notes,.-),vary,(g?[%xsv]+)$")
  if patch then data=patch end
  local replace=data:match("^(notes,.-),replace$")
  if replace then
    check(not ranges,"INVALID_RANGE")
    data=replace
  end
  local within,at
  if data:match("^notes,") then data,within,at=noteIO.splitNotes(data) end
  local area=within and within:match("^(az_[%w_]+),")
  if area then step.area=areaGuard.media(area,before.track_ref,o.t) end
  local event,snapshot,edits=data:match("^(%a+),([ms]%x+),(%x+)$")
  if replace then
    check(within,"INVALID_NOTE_WINDOW")
    if not event then
      event,snapshot=data:match("^(notes),([ms]%x+),%-$")
      check(event,"INVALID_NOTE")
      edits=""
    end
  end
  local insert,relative
  if not event then
    event,snapshot,relative,edits=data:match("^(notes),([ms]%x+),(rel),(%x+)$")
  end
  if not event then
    event,snapshot,insert,edits=data:match("^(bend),(m%x+),pb,(%x+),([%x%-]+)$")
    if edits=="-" then edits="" end
  end
  check(not (ranges or scope) or native and scope and
    (kind=="e" and event=="notes" and snapshot or kind=="E" and not ranges),
    "UNSUPPORTED_SCOPE_OPERATION")
  if kind=="e" and snapshot then
    if event=="bend" then
      check(snapshot:sub(1,1)=="m" and #snapshot==17 and #edits%38==0 and not edits:find("-",1,true)
        and (not insert or #insert%24==0),"INVALID_BEND")
      ccCount=ccCount+#edits//38+(insert and #insert//24 or 0)
      check(ccCount<=4096,"CC_BATCH_TOO_LARGE")
      item.op="item.edit_pitch_bend"
    else
      local width=relative and 54 or 36
      check(event=="notes" and #snapshot==17 and #edits%width==0,"INVALID_NOTE")
      noteCount=noteCount+#edits//width
      check(noteCount<=8192,"MIDI_BATCH_TOO_LARGE")
      item.op="item.edit_notes"
    end
    check(before.kind=="midi" and not before.looped,"UNSUPPORTED_MIDI_SOURCE")
  elseif kind=="E" then
    check(before.kind=="midi" and not before.looped and before.note_count<=8192,
          "UNSUPPORTED_MIDI_SOURCE")
    step.start,step.length=before.start_ms/1000,before.length_ms/1000
    step.qn,step.lengthTicks=r.TimeMap2_timeToQN(proj,step.start),before.length_ticks
    step.notes=parseNotes(data,step)
    depend(step.qn);depend(before.length_ticks)
    item.op,item.note_count="item.replace_midi",#step.notes
    summary=summary..string.format(" · 替换全部音符 %d → %d，保留 CC",before.note_count,#step.notes)
  else
    local options
    local basic,offset,rate,fadeIn,fadeOut=data:match("^(.-),audio,([%x%-]+),([%x%-]+),([%x%-]+),([%x%-]+)$")
    if basic then
      check(before.kind=="audio" and not basic:find(",cc,",1,true),"UNSUPPORTED_AUDIO_SOURCE")
      data=basic
    end
    data,options=midiOptions(data,step,item,before.length_ticks)
    summary=summary..options
    local pos,len,mute,level,name=data:match("^([%d%-]+),([%d%-]+),([01%-]),([%x%-]+),([%x%-]+)$")
    check(pos,"BAD_QUERY")
    local function field(key,value,label,isTake)
      local old=isTake and r.GetMediaItemTakeInfo_Value(take,key) or r.GetMediaItemInfo_Value(it,key)
      if math.abs(old-value)>1e-10 then
        step.fields[#step.fields+1]={key=key,old=old,value=value,isTake=isTake}
        summary=summary.." · "..label
      end
    end
    item.op="item.edit"
    if pos~="-" or len~="-" then
      check(not step.cc,"CC_REQUIRES_FIXED_BOUNDS")
      local start=pos=="-" and before.start_ms or tonumber(pos)
      local duration=len=="-" and before.length_ms or tonumber(len)
      check(start and start>=0 and duration and duration>0 and duration<=before.length_ms+1e-7,"INVALID_ITEM_BOUNDS")
      clipSpace(o,start/1000,(start+duration)/1000,it)
      field("D_POSITION",start/1000,"移动至 "..start.." ms")
      field("D_LENGTH",duration/1000,"裁短至 "..duration.." ms")
      item.start_ms,item.length_ms=start,duration
    end
    if mute~="-" then
      item.muted=mute=="1"
      field("B_MUTE",tonumber(mute),item.muted and "静音" or "解除静音")
    end
    if level~="-" then
      item.gain_db=unpackValue(level)
      check(item.gain_db>=-96 and item.gain_db<=12,"INVALID_GAIN")
      field("D_VOL",10^(item.gain_db/20),string.format("%.3f dB",item.gain_db))
    end
    if name~="-" then
      item.name=decode(name)
      check(safe(before.name) and before.name~="[hidden]","BAD_NAME")
      if item.name~=before.name then step.name=item.name;summary=summary.." · 改名 "..encode(item.name) end
    end
    if before.kind=="audio" then
      local ok,guid=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
      check(ok and guid~="","ITEM_UNAVAILABLE")
      step.audio={guid=guid,source=r.GetMediaItemTake_Source(take),facts=audioEdit.facts(it,take)}
      depend(guid)
    end
    if basic then
      if not item.start_ms then
        clipSpace(o,before.start_ms/1000,(before.start_ms+before.length_ms)/1000,it)
      end
      step.audio.start=(item.start_ms or before.start_ms)/1000
      step.audio.finish=step.audio.start+(item.length_ms or before.length_ms)/1000
      audioEdit.plan(step,item,field,offset,rate,fadeIn,fadeOut)
      if #step.fields==0 and not step.name then
        step.post,step.operation=version,result.operation_index
        audioEdit.satisfied[#audioEdit.satisfied+1]=step
      end
    end
    if #step.fields==0 and not step.name and not step.cc and not step.pitch then skipped[#skipped+1]=result.operation_index;return end
  end
  if edits or step.notes or step.cc then
    step.pool=checkMidiSource(it,take)
    local raw,stamp,guid,origin,limit,bounds=noteIO.capture(take,before,event=="bend")
    if noteIO.variants then noteIO.variants.original=stamp end
    if readback and event=="notes" then step.noteBounds=bounds end
    depend(stamp)
    step.takeGuid=guid
    -- Keep buffers only for the current write. A trial may edit its own
    -- disposable copy, never the source project.
    local writing=op=="commit" or (event=="notes" or step.notes) and (op=="choose" or renderCopy and op=="trial")
    local function pinCandidate(expected,timing)
      if noteImage and proposing then
        -- Include even an unchanged destination. The host and its worker
        -- must agree on the resolved timing and every byte before writing.
        noteImage=noteIO.fnv(fold(noteImage,string.pack("i8I8",timing or 0,#expected)),expected)
      end
    end
    local expected
    if edits then
      local arranged=snapshot:sub(1,1)=="s"
      if event=="bend" then
        check(stamp==snapshot,"STALE_BEND")
        expected,step.counts,step.briefEvent=noteIO.editBends(before,raw,edits,insert,origin,limit,chunkSize,controls)
      else
        if arranged then
          -- The disposable copy may have no UI selection. Its proof must
          -- still match both the live source stamp above and this exact
          -- selection-bound snapshot, as well as the requested edit below.
          depend(snapshot)
          if not renderCopy then
            requiredSelection=requiredSelection or arrange.read()
            check(requiredSelection.items[id]==it,"STALE_ITEM_SELECTION")
            stamp=arrange.snapshot(stamp,requiredSelection)
          end
        end
        if stamp~=snapshot and not (arranged and renderCopy and native and checking) then
          noteIO.stale("STALE_NOTE",it,before,chunk,version,snapshot)
        end
        local verifyWindow
        if replace then
          local removed
          edits,removed,verifyWindow=noteIO.replaceNotes(take,raw,edits,within,8192-noteCount,before)
          noteCount=noteCount+removed
          summary=summary..string.format(" · 替换窗内音符，移除 %d 颗，保留跨界音与指定音符",removed)
        end
        local width=relative and 54 or 36
        local slots,description=noteRanges(ranges,edits,width,snapshot)
        -- Bind the ordered note identities, fixed fields and range units
        -- even when a different request could yield the same MIDI bytes.
        if scope or within or at then depend(noteIO.fnv(5381,spec)) end
        local timing,chosen
        local report=noteReport(slots,edits,width,snapshot)
        local compile=noteIO.variants and noteIO.variants.edit or noteIO.edits
        expected,step.counts,step.briefEvent,timing,step.checkTiming,chosen=
          compile(take,before,raw,edits,relative,slots,report,within,at,snapshot)
        if within or at then
          step.guarded=true
          if writing then noteIO.verifyGuarded=true end
          if verifyWindow then verifyWindow() end
          if replace and (not noteIO.variants or not noteIO.variants.skipFirst) then step.counts.replace_within=true end
          if step.counts._within then
            summary=summary.." · "..step.counts._within
            step.counts._within=nil
          end
        end
        pinCandidate(expected,chosen)
        if slots and not proposing then
          item.example_at="range_min"
          summary=summary.."\n"..description.."\n范围下限示例（实际值逐轮核验）"
        end
        if timing then depend(timing) end
      end
      if raw==expected and (not ranges and not noteIO.variants or proposing) then
        -- Even a zero delta refers to a particular source. A later step
        -- must not silently replace an already-satisfied target.
        if (relative or scope or arranged or step.guarded) and writing then
          step.raw,step.expected,step.post,step.itemId=raw,raw,version,id
          step.playback,step.operation=before.transpose_semitones,result.operation_index
          satisfiedNotes[#satisfiedNotes+1]=step
        end
        skipped[#skipped+1]=result.operation_index
        return
      end
      for k,v in pairs(step.counts) do item[k]=v end
      if event=="bend" then
        summary=summary..string.format(" · 弯音修改 %d",item.bends_updated)
        if insert then summary=summary..string.format("，插入 %d",item.bends_inserted) end
      else
        item.note_count=before.note_count+item.notes_inserted-item.notes_removed
        step.noteCount=item.note_count
        summary=summary..string.format(" · 音符修改 %d，插入 %d，移除 %d",
          item.notes_updated,item.notes_inserted,item.notes_removed)
      end
      summary=summary.." · "..(item.event_summary or (noteIO.variants and "当前音符与原值相同" or "区间下限与原值相同"))
    elseif step.notes then
      local timing
      expected,timing=midiPacket(take,step,raw)
      if step.timed or scope then depend(timing) end
      pinCandidate(expected,timing)
      item.event_summary,step.briefEvent=noteIO.wholeNotes(item,spec,step.notes,raw)
      if step.example then
        local ex=step.example
        item.timing_example=ex
        item.event_summary=item.event_summary..string.format(" · 第 %d 音起点和时长 %.9g + %.9g ms，实际 %.9g + %.9g ms",
          ex.note_index,ex.start_ms,ex.duration_ms,ex.actual_start_ms,ex.actual_duration_ms)
      end
      step.counts={event_summary=item.event_summary,timing_example=step.example}
      summary=summary.." · "..item.event_summary
    elseif step.cc then
      local start=r.TimeMap2_timeToQN(proj,before.start_ms/1000)
      expected=noteIO.controllers(take,start,raw,step.cc)
    end
    if writing then step.raw,step.expected=raw,expected end
  elseif before.kind=="midi" then
    -- Take-local settings do not require permission to rewrite events.
    -- Keep their identity guard even when all supplied CCs were unchanged.
    local ok,guid=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
    check(ok and guid~="","MIDI_UNAVAILABLE")
    step.takeGuid=guid
    depend(guid)
  end
  add("edit",item,summary,step)
end
local function planInsert(spec)
  local kind,id,body=spec:match("^([xwM]),([%w_]+),(.+)$")
  check(kind,"BAD_QUERY")
  local o=target(id)
  if kind=="x" then
    local token,spec=body:match("^(v_%x+),sample,(.+)$")
    body=token or body
    local entry
    if not stock[body] then
      check(body:match("^v_%x+$"),"UNSUPPORTED_FX")
      entry=installedFX().byRef[body]
      check(entry,"STALE_PLUGIN")
      check(not entry.row.ambiguous,"AMBIGUOUS_PLUGIN")
      check(safe(entry.row.name),"UNSAFE_PLUGIN_NAME")
      depend(entry.row.name);depend(entry.ident)
    end
    if not o.fxCount then
      o.fxCount=o.new and 0 or r.TrackFX_GetCount(o.t)
      depend(o.fxCount)
      for j=0,o.fxCount-1 do depend(r.TrackFX_GetFXGUID(o.t,j)) end
    end
    result.unchanged[2]=nil
    local name=entry and entry.row.name or body
    local item={op="fx.add",track_ref=id,plugin=name,plugin_ref=entry and body,position=o.fxCount+1}
    local step={dst=o,plugin=name,entry=entry,index=o.fxCount}
    local detail="追加 "..encode(name).." 至 "..caption(o)
    if spec then
      local text
      step.sample,item.sample,text=sampler.plan(nil,nil,entry,spec,decode,depend)
      detail=detail.." / "..text
    end
    add("append_fx",item,detail,step)
    o.fxCount=o.fxCount+1
    return
  end
  local step={dst=o}
  local item={track_ref=id}
  local detail
  if body:match("^area,") then
    local token,rest=body:match("^area,(az_[%w_]+),(.+)$")
    check(token,"BAD_QUERY")
    check(not o.new,"AREA_TRACK_MISMATCH")
    step.area=areaGuard.media(token,id,o.t)
    step.start,item.area_ref,body=step.area.start_seconds,token,rest
    depend(token)
  end
  if kind=="w" then
    local hex
    if step.area then hex=body:match("^(%x+)$")
    else
      local ms
      ms,hex=body:match("^(%d+),(%x+)$")
      if ms then step.start=tonumber(ms)/1000 end
    end
    check(hex,"BAD_QUERY")
    inspectWav(step,decode(hex))
    if step.area then
      check(step.start+step.length<=step.area.end_seconds+math.max(1,step.area.end_seconds)*2^-48,"AREA_TOO_SHORT")
    end
    item.op,item.file,item.sha256="item.insert_audio",step.media.public.file,step.media.public.sha256
    detail="插入 Media/"..item.file.." [SHA-256 "..item.sha256.."]"
  else
    local options
    local tick,len,rest
    if not step.area then tick,len,rest=body:match("^(%d+),(%d+),(.+)$") end
    if rest then
      tick,len=tonumber(tick),tonumber(len)
      check(tick<=100000000 and len>0 and len<=100000000,"INVALID_MIDI")
      step.qn=tick/960
      step.start=r.TimeMap2_QNToTime(proj,step.qn)
      step.length=r.TimeMap2_QNToTime(proj,(tick+len)/960)-step.start
    else
      if step.area then
        step.length,rest=step.area.end_seconds-step.start,body
        check(step.start>=0 and step.length>0 and step.area.end_seconds<=86400,"INVALID_ITEM_BOUNDS")
      else
        local start,duration
        start,duration,rest=body:match("^ms,(%x+),(%x+),(.+)$")
        check(rest,"INVALID_MIDI")
        start,duration=unpackValue(start),unpackValue(duration)
        check(start>=0 and duration>0 and start+duration<=86400000,"INVALID_ITEM_BOUNDS")
        step.start,step.length=start/1000,duration/1000
      end
      step.timed,step.msBounds=true,true
      step.qn=r.TimeMap2_timeToQN(proj,step.start)
      len=(r.TimeMap2_timeToQN(proj,step.start+step.length)-step.qn)*960
      check(len>0 and len<=100000000,"INVALID_MIDI")
    end
    step.lengthTicks=len
    rest,options=midiOptions(rest,step,item,len)
    local hex,data=rest:match("^(%x+),(.+)$")
    local insert
    if not hex then insert,hex,data=rest:match("^pb,(%x+),(%x+),(.+)$") end
    check(hex,"INVALID_MIDI")
    step.name=decode(hex)
    step.notes=parseNotes(data,step)
    if step.area and not scope then depend(noteIO.fnv(5381,spec)) end
    if scope then
      if not newTakes then
        newTakes={grid=newMidiGrid()}
        check(newTakes.grid,"MIDI_UNAVAILABLE")
        depend(newTakes.grid)
      end
      newTakes[#newTakes+1]=step
      -- Bind the complete request, not merely the item's visible edges.
      depend(noteIO.fnv(5381,spec))
      if proposing then noteImage=noteIO.fnv(noteImage,spec) end
    end
    item.op,item.name,item.note_count="item.insert_midi",step.name,#step.notes
    detail=string.format("插入 MIDI %s · %d 音符",encode(step.name),#step.notes)..options
    if scope then detail=detail..string.format(" · 新片段 %d PPQ",newTakes.grid) end
    if step.timed then detail=detail.." · 新片段按源精度核对音符起止" end
    if insert then
      step.bends=noteIO.bendPoints(insert,len)
      ccCount=ccCount+#step.bends
      check(ccCount<=4096,"CC_BATCH_TOO_LARGE")
      item.bends_inserted=#step.bends
      detail=detail..string.format(" · 插入弯音 %d",item.bends_inserted)
    end
    item.event_summary,step.briefEvent=noteIO.wholeNotes(item,spec,step.notes,nil,step.bends)
    step.counts={bends_inserted=item.bends_inserted,event_summary=item.event_summary}
    detail=detail.." · "..item.event_summary
  end
  if step.area then
    detail=detail..string.format(" · 框选 [%.15g, %.15g) s",step.start,step.area.end_seconds)
  end
  clipSpace(o,step.start,step.start+step.length,nil,nil,step.area)
  item.start_seconds,item.length_seconds=step.start,step.length
  add("clip",item,string.format("%s · %.3f s + %.3f s → %s",detail,step.start,step.length,caption(o)),step)
end
