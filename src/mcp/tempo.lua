-- Positions are absolute musical ticks. No tempo chunk or file path crosses IPC.
local tempoIO=(function()
  local function read(guard)
    local n,d,b=r.TimeMap_GetTimeSigAtTime(proj,0)
    local initial={numerator=n,denominator=d,tempo_bpm=b}
    local hash=fold(5381,string.format("%d/%d:%.9f",n,d,b))
    local points=array()
    for i=0,r.CountTempoTimeSigMarkers(proj)-1 do
      if guard and i%256==0 then guard() end
      local ok,t,bar,_,bpm,num,den,linear=r.GetTempoTimeSigMarker(proj,i)
      requireThat(ok,"TEMPO_UNAVAILABLE")
      local tick=r.TimeMap2_timeToQN(proj,t)*960
      if math.abs(tick-math.floor(tick+.5))<1e-5 then tick=math.floor(tick+.5) end
      -- The host serializes times with finite precision. A restored map can
      -- differ by a fraction of a nanosecond, but must retain musical positions.
      hash=fold(hash,string.format("|%.9f:%.9f:%.6f:%d/%d:%d",t,bpm,tick,num,den,linear and 1 or 0))
      points[i+1]={tick=tick,start_ms=t*1000,bar=bar+1,tempo_bpm=bpm,linear=linear,
        numerator=num>0 and num or nil,denominator=den>0 and den or nil}
    end
    return string.format("%016x",hash),points,initial
  end
  local function same(a,b)
    return a and b and math.abs(a.tempo_bpm-b.tempo_bpm)<1e-7 and a.numerator==b.numerator
      and a.denominator==b.denominator and a.linear==b.linear and math.abs(a.tick-b.tick)<1e-5
  end
  local function prepare(version,raw)
    local stamp,points,initial=read()
    requireThat(stamp==version,"TEMPO_CHANGED")
    requireThat(#raw>0 and #raw%28==0 and #raw<=256*28,"INVALID_TEMPO")
    local edits,expected=array(),{}
    local last,i=-1,1
    local function keep()
      expected[#expected+1]=points[i];i=i+1
    end
    for j=1,#raw,28 do
      local data=raw:sub(j,j+27):gsub("%x%x",function(hex) return string.char(tonumber(hex,16)) end)
      local tick,bpm,n,d=string.unpack(">I4dBB",data)
      requireThat(tick>last and tick<=100000000 and bpm>=20 and bpm<=400,"INVALID_TEMPO")
      requireThat((n==0 and d==0) or (n>=1 and n<=32 and d>=1 and d<=32 and d&(d-1)==0),"INVALID_METER")
      -- REAPER anchors an empty map at zero on the first later marker.
      -- Show this implicit change in the preview and verify it like any other.
      if j==1 and #points==0 and tick>0 then
        local origin={tick=0,tempo_bpm=initial.tempo_bpm,linear=false,
          numerator=initial.numerator,denominator=initial.denominator}
        expected[1]=origin
        edits[1]={after=origin,index=0}
      end
      last=tick
      while points[i] and points[i].tick<tick do keep() end
      local old=points[i] and points[i].tick==tick and points[i] or nil
      if old then i=i+1 end
      local meter=old or (tick==0 and initial or {})
      local p={tick=tick,tempo_bpm=bpm,linear=old and old.linear or false,
        numerator=n>0 and n or meter.numerator,denominator=d>0 and d or meter.denominator}
      -- A point inserted into a ramp would require solving a different time map.
      requireThat(old or not expected[#expected] or not expected[#expected].linear,"TEMPO_RAMP_INSERT")
      if not same(old,p) then edits[#edits+1]={before=old,after=p,index=#expected} end
      expected[#expected+1]=p
    end
    while points[i] do keep() end
    return {edits=edits,expected=expected,version=stamp,initial=initial}
  end
  local function snapshot(step)
    requireThat(r.GetPlayState()==0 and read()==step.version,"TEMPO_CHANGED")
    local master=r.GetMasterTrack(proj)
    local env=r.GetTrackEnvelopeByChunkName(master,"<TEMPOENVEX") or r.GetTrackEnvelopeByName(master,"Tempo map")
    requireThat(env,"TEMPO_UNAVAILABLE")
    local ok,s=r.GetEnvelopeStateChunk(env,"",false)
    requireThat(ok and #s<=4*1024*1024,"TEMPO_UNAVAILABLE")
    step.env,step.chunk=env,s
  end
  local function write(step)
    for i,edit in ipairs(step.edits) do
      local p=edit.after
      local pos=r.TimeMap2_QNToTime(proj,p.tick/960)
      requireThat(r.SetTempoTimeSigMarker(proj,edit.before and edit.index or -1,pos,-1,-1,
        p.tempo_bpm,p.numerator or 0,p.denominator or 0,p.linear),"TEMPO_WRITE_FAILED")
      step.done=i
    end
    r.UpdateTimeline()
    local version,points=read()
    requireThat(#points==#step.expected,"TEMPO_READBACK_FAILED")
    for i,p in ipairs(step.expected) do requireThat(same(points[i],p),"TEMPO_READBACK_FAILED") end
    return {op="tempo.write",tempo_version=version,updated=#step.edits,total=#points}
  end
  local function restore(step,setClock)
    -- Reverse in native order so REAPER rebuilds the time map and retimes
    -- beat-attached items. A chunk restore alone can leave stale QN positions.
    for i=step.done or 0,1,-1 do
      local edit=step.edits[i]
      local old=edit.before
      if old then
        local _,pos=r.GetTempoTimeSigMarker(proj,edit.index)
        if not r.SetTempoTimeSigMarker(proj,edit.index,pos,-1,-1,old.tempo_bpm,
            old.numerator or 0,old.denominator or 0,old.linear) then break end
      else
        if edit.after.tick==0 and not setClock(step.initial) then break end
        if not r.DeleteTempoTimeSigMarker(proj,edit.index) then break end
      end
    end
    r.UpdateTimeline()
    if read()==step.version then return true end
    -- REAPER keeps a separate project base tempo even after the first point is removed.
    if step.edits[1].after.tick==0 and not setClock(step.initial) then return false end
    if not r.SetEnvelopeStateChunk(step.env,step.chunk,false) then return false end
    r.UpdateTimeline()
    return read()==step.version
  end
  return {read=read,prepare=prepare,snapshot=snapshot,write=write,restore=restore}
end)()