-- Source coordinates are never inferred from rounded 960-tick display values.
local check=requireThat
local function rawEvents(take)
  local ok,raw=r.MIDI_GetAllEvts(take,"")
  check(ok and type(raw)=="string","MIDI_UNAVAILABLE")
  return raw
end
local function fnv(hash,data)
  for i=1,#data do hash=(hash~data:byte(i))*0x100000001b3 end
  return hash
end
local function digest(hash,data)
  return string.format("%016x",fnv(hash,data))
end
local function capture(take,info,bend,guard)
  local ok,guid=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
  check(ok and guid~="","MIDI_UNAVAILABLE")
  local raw=rawEvents(take)
  if guard then guard(#raw) end
  local qn=r.TimeMap2_timeToQN(proj,info.start_ms/1000)
  local finish=r.TimeMap2_timeToQN(proj,(info.start_ms+info.length_ms)/1000)
  local origin,limit=r.MIDI_GetPPQPosFromProjQN(take,qn),r.MIDI_GetPPQPosFromProjQN(take,finish)
  local bound=string.pack("dddd",qn,finish,origin,limit)
  local hash=fold(fold(fold(fold(5381,info.item_ref),info.item_version),guid),bound)
  if bend then hash=fold(hash,result.project_ref) end
  return raw,"m"..digest(hash,raw),guid,origin,limit,bound
end
-- Diagnostics only. Never use these fingerprints to accept an old reference.
-- Keep the whole item, source mapping, CC selection and all other MIDI flags.
-- A selected inline note has a lowercase 'e' in the chunk and bit 0 in the stream.
local function noteEvidence(info,chunk,source)
  local raw,guid,bound=source[1],source[3],source[6]
  if #chunk+#raw>512*1024 then return end
  local normalized=chunk:gsub("\n%s*SEL [^\n]*",""):gsub("\n([ \t]*)e(m? %-?%d+ [89]%x )","\n%1E%2")
  local content=fnv(fold(fold(fold(5381,info.item_ref),guid),bound),normalized)
  local selection,start,pos=5381,1,1
  while pos<=#raw do
    local _,flags,msg,nextPos=string.unpack("i4Bs4",raw,pos)
    if flags&1~=0 and #msg==3 and msg:byte()>=128 and msg:byte()<160 then
      content=fnv(content,raw:sub(start,pos+3))
      content=fnv(content,string.char(flags&0xfe))
      selection=fold(selection,string.pack("I4",pos))
      start=pos+5
    end
    pos=nextPos
  end
  return digest(content,raw:sub(start))..string.format("%016x",selection)
end
local function staleNote(code,it,info,chunk,version,snapshot)
  local failure={error=code,item_ref=info.item_ref}
  -- A failed optional observation must not change the refusal or its meaning.
  if snapshot and info.kind=="midi" and #chunk<=512*1024 then
    local ok,stamp=pcall(function()
      local take=r.GetActiveTake(it)
      return noteEvidence(info,chunk,{capture(take,info,false)})
    end)
    if ok and stamp then
      failure._note_check={snapshot=snapshot,version=version,stamp=stamp}
    end
  end
  error(failure,0)
end
-- Keep confirmation and both receipts bounded. The comparison code covers
-- every requested target and value, including changes between the examples.
local function describe(info,data)
  local id=info.item_ref or info.track_ref
  local unit=info.item_ref and "PPQ" or "tick"
  local first,last,example,count=nil,nil,nil,0
  return function(at,render)
    if not at then
      if not first then return end
      local span=first==last and "" or string.format("%s %d–%d · ",unit,first,last)
      local code=digest(fold(5381,id),data)
      local function brief()
        local line=count==1 and example(true) or string.format("%s%d–%d %d项",unit,first,last,count)
        -- The shortest E1 note line occupied 82 JSON bytes. Keep 27 for
        -- event_summary and 9 for the space and comparison code here.
        if #line>46 then line=string.format("%s%d… %d项",unit,first,count) end
        if #line<=37 then line=id:sub(-8).." "..line end
        return line.." "..code:sub(-8),code:sub(-8)
      end
      local target=info.item_ref and "片段 …" or "轨道 …"
      return target..id:sub(-8).." · "..span..example(false).." · "..code,op=="batch" and brief or nil
    end
    first=math.min(at,first or at)
    last=math.max(at,last or at)
    example,count=example or render,count+1
  end
end
local function noteLabel(on,off,short)
  local status,p,v=on.msg:byte(1,3)
  if short then
    return string.format("C%d PPQ%d P%d V%d%s%s",(status&15)+1,on.at,p,v,
      on.flags&2~=0 and "M" or "",on.flags&1~=0 and "S" or "")
  end
  return string.format("通道 %d PPQ %d–%d 音高 %d 力度 %d%s%s",(status&15)+1,on.at,off.at,p,v,
    on.flags&2~=0 and " 静音" or "",on.flags&1~=0 and " 选中" or "")
end
-- This is only a READ preview. Its ordered changes retain the item and
-- operation, and the request contains the full destination for each ref.
local function briefMove(on,off,a,b)
  local from=noteLabel(on,off,true).."→"
  local changes={}
  local function delta(tag,x,y)
    if x~=y then changes[#changes+1]=tag..y end
  end
  delta("C",(on.msg:byte(1)&15)+1,(a.msg:byte(1)&15)+1)
  delta("PPQ",on.at,a.at)
  delta("D",off.at-on.at,b.at-a.at)
  delta("P",on.msg:byte(2),a.msg:byte(2))
  delta("V",on.msg:byte(3),a.msg:byte(3))
  delta("M",(on.flags>>1)&1,(a.flags>>1)&1)
  delta("S",on.flags&1,a.flags&1)
  local line=from..table.concat(changes," ")
  if #changes==0 or #line>46 then return from.."见请求" end
  return line
end
local function identity(at,ch,p)
  return (at*256+ch)*256+p
end
local function note(msg)
  local status,p,v=msg:byte(1,3)
  if status and status>=128 and status<160 then
    check(#msg==3 and p<128 and v<128,"UNSUPPORTED_MIDI_SOURCE")
    return (status&15)*128+p,status>=144 and v>0
  end
end
-- Retain endpoints only for requested rows. Ambiguity lasts until *this*
-- channel/pitch is closed. A chord on another channel cannot obscure a note.
local function locate(raw,wanted,guard,collect)
  local depth,pending={},{}
  local pos,at=1,0
  while pos<=#raw do
    local d,f,msg,nextPos=string.unpack("i4Bs4",raw,pos)
    at=at+d
    if guard then
      check(d>=0,"UNSUPPORTED_MIDI_SOURCE")
      if nextPos>#raw then
        check(msg==string.char(176,123,0) and at>0,"UNSUPPORTED_MIDI_SOURCE")
        guard.tail=at
      end
    end
    local lane,on=note(msg)
    if lane then
      local active,prior=depth[lane] or 0,pending[lane]
      if on then
        local key=identity(at,lane//128,lane%128)
        local target=collect and collect(at,key) or wanted[key]
        if prior then prior.ambiguous=true end
        if target then
          if active~=0 or target.on then target.ambiguous=true end
          target.on={pos=pos,at=at,flags=f,msg=msg}
        end
        depth[lane],pending[lane]=active+1,target
      elseif active>0 then
        if prior then
          prior.off={pos=pos,at=at,flags=f,msg=msg}
          if at<=prior.on.at then prior.ambiguous=true end
        end
        depth[lane],pending[lane]=active-1,nil
      elseif collect and at>=guard.start_ppq and at<guard.end_ppq and guard.visible(at) then
        check(false,"AMBIGUOUS_NOTE")
      end
    end
    pos=nextPos
  end
  check(not guard or guard.tail,"UNSUPPORTED_MIDI_SOURCE")
end
-- Existing releases can have rounded up by half a source pulse at the
-- visible edge. Keep classification and in-place writes on the same rule.
local roundedReleaseTolerance=.50001
local bounds=(function()
--@@NOTE_BOUNDS@@
end)() or {}
local function references(take,info,rows,guard,source)
  local raw,snapshot,guid
  if source then raw,snapshot,guid=table.unpack(source)
  else raw,snapshot,guid=capture(take,info,false,guard) end
  info.note_snapshot=snapshot
  local wanted={}
  for _,row in ipairs(rows) do
    local key=identity(row.start_ppq,row.channel-1,row.pitch)
    wanted[key]={}
  end
  locate(raw,wanted)
  for _,row in ipairs(rows) do
    local key=identity(row.start_ppq,row.channel-1,row.pitch)
    local hit=wanted[key]
    if hit.on and hit.off and not hit.ambiguous and row.start_ppq>=0 and row.start_ppq<=0xffffffff
      and row.end_ppq==hit.off.at and row.velocity==hit.on.msg:byte(3)
      and row.selected==(hit.on.flags&1~=0) and row.muted==(hit.on.flags&2~=0) then
      row.note_ref="n"..snapshot:sub(2).."_"..string.format("%012x",key)
    else row.ambiguous=true end
  end
  return raw,guid
end
-- Splice by physical byte position. Leave contiguous unmodified runs intact,
-- including equal-time neighbors and any following CCBZ. Only new/moved
-- endpoints are sorted. Releases precede onsets at a shared boundary.
local function compose(raw,patch,added,chunkSize)
  table.sort(added,function(a,b)
    if a.at~=b.at then return a.at<b.at end
    if a.before~=b.before then return a.before end
    return a.order<b.order
  end)
  local out,depth,edited={},{},{}
  local base,prior,nextAdd=1,0,1
  local function flush(to)
    if to>base then out[#out+1]=raw:sub(base,to-1) end
    base=to
  end
  local function emit(at,flags,msg,changed,write)
    local lane,on=note(msg)
    if lane then
      local n=depth[lane] or 0
      if on then
        check(not edited[lane] and (not changed or n==0),"NOTE_OVERLAP")
        depth[lane],edited[lane]=n+1,changed
      elseif n>0 then
        check((not edited[lane])==(not changed),"NOTE_OVERLAP")
        depth[lane],edited[lane]=n-1,nil
      end
    end
    if write then
      check(at-prior>=-0x80000000 and at-prior<=0x7fffffff,"UNSUPPORTED_MIDI_SOURCE")
      out[#out+1]=string.pack("i4Bs4",at-prior,flags,msg)
    end
    prior=at
  end
  local at,pos,placed=0,1
  while pos<=#raw do
    local delta,flags,msg,nextPos=string.unpack("i4Bs4",raw,pos)
    at=at+delta
    if #added>0 then check(delta>=0,"UNSUPPORTED_MIDI_SOURCE") end
    if chunkSize then
      -- Insert after existing controllers and their CCBZ, before the
      -- first note endpoint. Never normalize a contrary order for them.
      local status=msg:byte(1) or 0
      check(placed~=at or status<160 or status>=240,"UNSUPPORTED_MIDI_SOURCE")
      if nextPos>#raw then
        check(msg==string.char(176,123,0),"UNSUPPORTED_MIDI_SOURCE")
        check(added[#added].at<at,"INVALID_BEND")
      end
    end
    local add=added[nextAdd]
    while add and (add.at<at or add.at==at and (add.before or chunkSize and note(msg))) do
      flush(pos)
      if chunkSize then
        placed=add.at
        -- REAPER stores E <delta> eN ll hh and optional ENV 1 0 0,
        -- each followed by LF. Account for the split successor below.
        chunkSize=chunkSize+12+#tostring(add.at-prior)+(add.flags==16 and 10 or 0)
      end
      emit(add.at,add.flags,add.msg,true,true)
      nextAdd=nextAdd+1
      add=added[nextAdd]
    end
    local event=patch[pos]
    local rewrite=event~=nil or delta~=at-prior
    if chunkSize and rewrite then chunkSize=chunkSize+#tostring(at-prior)-#tostring(delta) end
    if rewrite then flush(pos);base=nextPos end
    if event~=false then
      emit(at,event and event.flags or flags,event and event.msg or msg,event~=nil,rewrite)
    end
    pos=nextPos
  end
  if chunkSize then check(chunkSize<=4*1024*1024,"ITEM_UNAVAILABLE") end
  check(nextAdd>#added,chunkSize and "INVALID_BEND" or "INVALID_NOTE")
  flush(pos)
  return table.concat(out)
end
local function exact(take,qn)
  local value=r.MIDI_GetPPQPosFromProjQN(take,qn)
  local at=math.floor(value+.5)
  check(math.abs(value-at)<1e-5,"MIDI_RESOLUTION")
  return at
end
-- Resolve an onset against the take's actual project-time map. Moving a
-- note preserves its native PPQ length, including sub-display-tick lengths.
local function shift(take,info,pos,ms,length)
  local function finite(v)
    check(type(v)=="number" and math.abs(v)<math.huge,"MIDI_UNAVAILABLE")
    return v
  end
  check(r.MIDI_GetProjTimeFromPPQPos and r.MIDI_GetPPQPosFromProjTime,"MIDI_UNAVAILABLE")
  local old=finite(r.MIDI_GetProjTimeFromPPQPos(take,pos))
  local target=old+ms/1000
  check(target>=info.start_ms/1000-1e-10 and target<(info.start_ms+info.length_ms)/1000,"INVALID_NOTE")
  local ppq=finite(r.MIDI_GetPPQPosFromProjTime(take,target))
  check(ppq>=-1e-5 and ppq<0xffffffff+.5,"INVALID_NOTE")
  -- Validate the inverse before quantizing. A stale but monotonic map
  -- can give a plausible PPQ in the right direction on the wrong beat.
  check(math.abs(finite(r.MIDI_GetProjTimeFromPPQPos(take,ppq))-target)<1e-8,"MIDI_UNAVAILABLE")
  -- A tempo conversion followed by the inverse can put an exact half
  -- pulse a few ulps too early. Resolve that boundary in project time.
  -- Keep genuinely distinct positions on their respective sides.
  local lower=math.floor(ppq)
  local middle=finite(r.MIDI_GetProjTimeFromPPQPos(take,lower+.5))
  local epsilon=math.max(1,math.abs(old),math.abs(target))*2^-49
  local at=target>=middle-epsilon and lower+1 or lower
  check(at>=0 and at<=0xffffffff,"INVALID_NOTE")
  check(ms>0 and at>pos or ms<0 and at<pos,"MIDI_RESOLUTION")
  local actual=finite(r.MIDI_GetProjTimeFromPPQPos(take,at))
  local finish=finite(r.MIDI_GetProjTimeFromPPQPos(take,at+length))
  check((ms>0 and actual>old or ms<0 and actual<old) and finish>actual,"MIDI_UNAVAILABLE")
  return at,(actual-old)*1000,string.pack("ddI4dd",old,ppq,at,actual,finish),target,ppq
end
local function edits(take,info,raw,data,relative,slots,report,within,at,snapshot)
  local list,wanted={},{}
  local width,hasRelative=relative and 54 or 36,false
  local guard=(within or at) and bounds.guard(take,info,within,at,snapshot,#data//width)
  if guard then
    for key,kept in pairs(guard.kept) do wanted[key]=kept end
  end
  for i=1,#data,width do
    local function value(k,n) return tonumber(data:sub(i+k,i+k+n-1),16) end
    local key,tick,duration=value(0,12),value(12,8),value(20,8)
    local pitch,vel,ch,flags=value(28,2),value(30,2),value(32,2),value(34,2)
    local insert,remove=flags&16~=0,flags&32~=0
    check((flags<64 or relative and not insert and not remove) and flags&3&~(flags>>2)==0 and
      (tick<100000000 or tick==0xffffffff) and (duration>0 and duration<=100000000 or duration==0xffffffff)
      and (pitch<128 or pitch==255) and (vel>0 and vel<128 or vel==255)
      and (ch>=1 and ch<=16 or ch==255),"INVALID_NOTE")
    local e={flags=flags,remove=remove,index=#list+1}
    if tick~=0xffffffff then e.tick=tick end
    if duration~=0xffffffff then e.duration=duration end
    if pitch~=255 then e.pitch=pitch end
    if vel~=255 then e.vel=vel end
    if ch~=255 then e.ch=ch-1 end
    if relative then
      local bytes=data:sub(i+36,i+53):gsub("%x%x",function(x) return string.char(tonumber(x,16)) end)
      local ms,delta=string.unpack(">db",bytes)
      if flags&64~=0 then
        check(not e.tick and math.abs(ms)<=86400000,"INVALID_NOTE")
        e.shift=ms
      else check(ms==0,"INVALID_NOTE") end
      if flags&128~=0 then
        check(not e.vel and math.abs(delta)<=126,"INVALID_NOTE")
        e.delta=delta
      else check(delta==0,"INVALID_NOTE") end
      if flags>=64 then hasRelative=true end
    end
    local params=slots and slots[#list+1]
    if params then
      check(not insert and not remove,"INVALID_RANGE")
      if params.velocity or params.velocity_delta then
        check(not e.vel and not e.delta,"INVALID_RANGE")
        if params.velocity_delta then
          e.deltaRange=params.velocity_delta
          e.delta=e.deltaRange.value or e.deltaRange.min
        else e.vel=params.velocity.value or params.velocity.min end
      end
      if params.shift_ms then
        check(not e.tick and not e.shift,"INVALID_RANGE")
        e.offset=params.shift_ms
        e.shift=e.offset.value or e.offset.min
      end
    end
    if guard then
      e.place=guard.placements[e.index]
      check(not e.place or not (e.tick or e.duration or e.shift or remove),"INVALID_NOTE")
      check(insert or not (e.place and e.place.anchor),"INVALID_NOTE")
      if not insert then
        e.key=key
        if guard.kept[key] then guard.fail(e,"NOTE_PROTECTED","keep_note_refs") end
      end
    end
    if insert then
      check(not remove and key==0 and (e.place or e.tick and e.duration) and e.pitch and e.vel,"INVALID_NOTE")
    else
      local change=e.place or e.tick or e.duration or e.pitch or e.vel or e.ch or e.shift or e.delta or flags&15~=0
      check((remove and not change or not remove and change) and key&0xffff<0x1000 and key&255<128,"INVALID_NOTE")
      check(not wanted[key],"DUPLICATE_NOTE")
      wanted[key]=e
    end
    list[#list+1]=e
  end
  check(not relative or hasRelative,"INVALID_NOTE")
  if guard or next(wanted) then locate(raw,wanted,guard) end
  for _,e in pairs(wanted) do
    if guard and not e.on then guard.fail(e,"STALE_NOTE") end
    if guard and (not e.off or e.ambiguous) then guard.fail(e,"AMBIGUOUS_NOTE") end
    check(e.on,"STALE_NOTE")
    check(e.off and not e.ambiguous,"AMBIGUOUS_NOTE")
  end
  local start=r.TimeMap2_timeToQN(proj,info.start_ms/1000)
  local finish=r.TimeMap2_timeToQN(proj,(info.start_ms+info.length_ms)/1000)
  local endPPQ=r.MIDI_GetPPQPosFromProjQN(take,finish)
  local patch,added,switched={},{},{}
  local counts={notes_inserted=0,notes_updated=0,notes_removed=0}
  local summary=describe(info,guard and data..","..(at or "")..","..(within or "") or data)
  local timing,hash,chosen={},5381,5381
  if guard then
    hash=fnv(hash,guard.proof)
    if within then counts.note_window,counts._within=guard.info,guard.description end
    counts.timing_example=guard.example
  end
  for index,e in ipairs(list) do
    local on,off=e.on,e.off
    if guard then guard.target(e) end
    if e.remove then
      patch[on.pos],patch[off.pos]=false,false
      counts.notes_removed=counts.notes_removed+1
      summary(on.at,function(short) return "移除 "..noteLabel(on,off,short) end)
    else
      local a=e.place and e.place.a or e.tick and exact(take,start+e.tick/960) or on.at
      local length=e.place and e.place.b-a or e.duration and exact(take,start+e.duration/960)-exact(take,start) or off.at-on.at
      local actual=e.shift
      local function shifted(ms)
        local p,delta,proof,time,ppq=shift(take,info,on.at,ms,length)
        if guard then
          local requested=bounds.boundary(take,time,ppq)
          guard.contains(e,requested,requested+length)
          guard.contains(e,p,p+length)
        end
        timing[#timing+1]={pos=on.at,ms=ms,length=length,proof=proof}
        return p,delta,proof
      end
      -- The plan binds both ends of each timing range and the tempo map.
      -- Recheck the chosen value itself at each write, including rollback.
      if e.offset then
        for _,ms in ipairs({e.offset.min,e.offset.max}) do
          if ms==0 then
            if guard then guard.contains(e,on.at,on.at+length) end
          else
            local at,_,proof=shifted(ms)
            check(at+length<=endPPQ+1e-5,"INVALID_NOTE")
            hash=fnv(hash,proof)
          end
        end
      end
      if e.shift and e.shift~=0 then
        local proof
        a,actual,proof=shifted(e.shift)
        if e.offset then chosen=fnv(chosen,proof)
        else hash=fnv(hash,proof) end
      end
      local b=a+length
      if guard then guard.contains(e,a,b) end
      -- An existing release may have rounded up at the visible edge.
      -- Accept that physical endpoint only when timing is left intact.
      local retained=not e.place and not e.tick and not e.duration and (not e.shift or e.shift==0)
      local tolerance=retained and roundedReleaseTolerance or 1e-5
      check(a>=0 and b>a and b<=endPPQ+tolerance,"INVALID_NOTE")
      local ch=e.ch or on and on.msg:byte(1)&15 or 0
      local pitch=e.pitch or on.msg:byte(2)
      -- Every trial starts from this snapshot's note-on byte. Approval
      -- covers the entire interval, even if the reviewed minimum is safe.
      local source=on and on.msg:byte(3)
      if e.deltaRange and (source+e.deltaRange.min<1 or source+e.deltaRange.max>127) then
        error({error="INVALID_VELOCITY",edit_index=index,note_ref=e.deltaRange.note_ref,source_velocity=source},0)
      end
      local velocity=e.vel or source+(e.delta or 0)
      check(velocity>=1 and velocity<=127,"INVALID_VELOCITY")
      if guard and on then guard.update(e,a,length,pitch,velocity,ch,slots and slots[index]) end
      if report and on and (e.shift or e.delta or e.vel) then report(index,e,a,b,actual,source,velocity) end
      local changed=false
      local function endpoint(old,at,status,v,before)
        local flags=((old and old.flags or 0)&~((e.flags>>2)&3))|(e.flags&3)
        local msg=string.char(status|ch,pitch,v)
        local new={at=at,msg=msg,flags=flags,order=#added,before=before}
        if old and old.at==at then
          patch[old.pos]=new
          if msg:sub(1,2)~=old.msg:sub(1,2) then
            local key=identity(at,ch,pitch)
            switched[key]=switched[key] or {}
            switched[key][before]=old.pos
          end
          if msg~=old.msg or flags~=old.flags then changed=true end
        else
          if old then patch[old.pos]=false end
          added[#added+1]=new;changed=true
        end
        return new
      end
      local startEvent=endpoint(on,a,0x90,velocity,false)
      local endEvent=endpoint(off,b,off and off.msg:byte(1)&0xf0 or 0x80,off and off.msg:byte(3) or 0,true)
      if changed then
        if e.shift or e.delta then
          counts.relative_edits=(counts.relative_edits or 0)+1
          counts.relative_example=counts.relative_example or {edit_index=index,shift_ms=e.shift,actual_shift_ms=actual,
            velocity_delta=e.delta,start_ppq=a,end_ppq=b,velocity=velocity}
        end
        summary(on and on.at or a,function(short)
          if short and on then return briefMove(on,off,startEvent,endEvent) end
          if on and on.at==a and off.at==b and on.msg:sub(1,2)==startEvent.msg:sub(1,2)
            and on.flags==startEvent.flags and off.flags==endEvent.flags then
            return noteLabel(on,off).." → 力度 "..velocity
          end
          local from=on and noteLabel(on,off,short).." → " or "插入 "
          local offset=e.shift and string.format(" · 移位 %+.9g ms，实际 %+.9g ms",e.shift,actual) or ""
          return from..noteLabel(startEvent,endEvent,short)..offset
        end)
      end
      if not on then counts.notes_inserted=counts.notes_inserted+1
      elseif changed then counts.notes_updated=counts.notes_updated+1 end
    end
  end
  -- Revoicing can turn a legal same-time On,Off pair on distinct lanes
  -- into a hand-off on one lane. Move only the changed endpoint if needed.
  if next(switched) then
    local at,pos=0,1
    while pos<=#raw do
      local d,_,msg,nextPos=string.unpack("i4Bs4",raw,pos)
      at=at+d
      if patch[pos]~=false then
        local lane,on=note(patch[pos] and patch[pos].msg or msg)
        local ends=lane and switched[identity(at,lane//128,lane%128)]
        local other=ends and ends[on]
        if other and patch[other] and (on and other>pos or not on and other<pos) then
          local move=patch[other]
          move.order=#added
          added[#added+1],patch[other]=move,false
        end
      end
      pos=nextPos
    end
  end
  local brief
  counts.event_summary,brief=summary()
  local expected=compose(raw,patch,added)
  if #timing==0 and not guard then return expected,counts,brief end
  -- The source snapshot binds item boundaries, but a tempo edit inside
  -- the clip can preserve both boundaries while moving these onsets.
  local function checkTiming()
    if guard then guard.checkTiming() end
    for _,t in ipairs(timing) do
      local _,_,proof=shift(take,info,t.pos,t.ms,t.length)
      check(proof==t.proof,"PLAN_CHANGED")
    end
  end
  return expected,counts,brief,string.format("%016x",hash),checkTiming,chosen
end
-- Build the expected CC image from independently enumerated source slots.
-- A deletion owns the immediately attached Bezier record, never its neighbor.
local function controllers(take,start,raw,changes)
  local slots,added,patch,remaining={},{},{},0
  for _,e in ipairs(changes) do
    local at=exact(take,start+e.tick/960)
    local status=0xb0+e.channel-1
    if e.existing then
      slots[identity(at,status,e.controller)]=e
      remaining=remaining+1
    else
      added[#added+1]={at=at,flags=0,msg=string.char(status,e.controller,e.value),order=#added,before=false}
    end
  end
  local at,pos=0,1
  while pos<=#raw and remaining>0 do
    local d,f,msg,nextPos=string.unpack("i4Bs4",raw,pos)
    at=at+d
    local status,cc,v=msg:byte(1,3)
    if status and status>=176 and status<192 and cc then
      local key=identity(at,status,cc)
      local change=slots[key]
      if change then
        check(#msg==3 and v==change.old,"AMBIGUOUS_CC")
        if change.remove then
          patch[pos]=false
          if nextPos<=#raw then
            local delta,_,meta=string.unpack("i4Bs4",raw,nextPos)
            if delta==0 and meta:sub(1,7)=="\xff\x0fCCBZ " then patch[nextPos]=false end
          end
        else
          patch[pos]={flags=f,msg=string.char(status,cc,change.value)}
        end
        slots[key],remaining=nil,remaining-1
      end
    end
    pos=nextPos
  end
  check(remaining==0,"AMBIGUOUS_CC")
  return compose(raw,patch,added)
end
-- On a new clip REAPER sorts CC relative to same-time note endpoints.
-- Prove each new CC, then remove only those rows from the observation.
-- Every pre-existing event and its original order must still be present.
local function insertedCC(take,qn,before,changes)
  local raw=rawEvents(take)
  local wanted,drop={},{}
  for _,e in ipairs(changes) do
    wanted[identity(exact(take,qn+e.tick/960),0xb0+e.channel-1,e.controller)]=e.value
  end
  local at,pos=0,1
  while pos<=#raw do
    local d,f,msg,nextPos=string.unpack("i4Bs4",raw,pos)
    at=at+d
    local status,cc,v=msg:byte(1,3)
    if status and status>=176 and status<192 and cc then
      local key=identity(at,status,cc)
      if wanted[key] then
        check(f==0 and #msg==3 and wanted[key]==v,"CC_READBACK_FAILED")
        if nextPos<=#raw then
          local delta,_,meta=string.unpack("i4Bs4",raw,nextPos)
          check(delta~=0 or meta:sub(1,7)~="\xff\x0fCCBZ ","CC_READBACK_FAILED")
        end
        wanted[key],drop[pos]=nil,false
      end
    end
    pos=nextPos
  end
  check(not next(wanted) and compose(raw,drop,{})==before,"CC_READBACK_FAILED")
  return raw
end
-- A stable identity uses the exact source time, flags, channel, both value
-- bytes and the presence and original float bytes of an adjacent CCBZ.
-- No page position, display tick or occurrence number participates.
local function bendKey(at,flags,channel,value,curve)
  return string.pack(">i8BBB",at,flags,channel,curve and 1 or 0)..(curve or "\0\0\0\0")..string.pack(">I2",value)
end
local function bendPoints(data,len)
  local width=len and 16 or 24
  check(#data>0 and #data%width==0,"INVALID_BEND")
  check(#data//width<=4096,"CC_BATCH_TOO_LARGE")
  local rows,keys={},{}
  for i=1,#data,width do
    local j=i+width-8
    local at=tonumber(data:sub(i,j-1),16)
    local ch=tonumber(data:sub(j,j+1),16)
    local shape=tonumber(data:sub(j+2,j+3),16)
    local value=tonumber(data:sub(j+4,j+7),16)
    check(at>=0 and at<=9007199254740991 and (not len or at<len) and ch>=1 and ch<=16
      and shape<=1 and value<16384,"INVALID_BEND")
    local flags=shape<<4
    local key=bendKey(at,flags,ch,value)
    check(not keys[key],"DUPLICATE_BEND")
    keys[key]=true
    rows[#rows+1]={at=at,order=#rows,flags=flags,msg=string.char(223+ch,value&127,value>>7),key=key}
  end
  return rows
end
local function describeBends(summary,rows,unit)
  for _,point in ipairs(rows) do
    local status,lo,hi=point.msg:byte(1,3)
    local ch,value,shape=status-223,lo+128*hi,point.flags==16 and "线性" or "保持"
    summary(point.at,function(short)
      if short then return string.format("C%d %s%d +弯音%d %s",ch,unit,point.at,value,shape) end
      return string.format("插入通道 %d %s %d 弯音 %d %s",ch,unit,point.at,value,shape)
    end)
  end
end
-- Whole replacements remove every old note endpoint, including channels
-- omitted from the request. Show both sets even for a legacy channel-1 write.
local function wholeNotes(info,spec,notes,raw,bends)
  local function channels(used)
    local list={}
    for ch=0,15 do if used[ch] then list[#list+1]=ch+1 end end
    return #list>0 and table.concat(list,",") or "无"
  end
  local used={}
  for _,n in ipairs(notes) do used[n.ch]=true end
  local text=channels(used)
  if raw then
    local prior,pos={},1
    while pos<=#raw do
      local _,_,msg,nextPos=string.unpack("i4Bs4",raw,pos)
      local lane=note(msg)
      if lane then prior[lane//128]=true end
      pos=nextPos
    end
    text=channels(prior).." → "..text
  end
  text="音符通道 "..text
  if bends then
    local summary=describe(info,spec)
    describeBends(summary,bends,"tick")
    local detail,shortBends=summary()
    local function brief()
      local line,code=shortBends()
      return text.." · "..line,code
    end
    return text.." · "..detail,shortBends and brief or nil
  end
  local code=digest(fold(5381,info.item_ref or info.track_ref),spec)
  local function brief() return text.." "..code:sub(-8),code:sub(-8) end
  return text.." · "..code,op=="batch" and brief or nil
end
local function eachBend(raw,visit,include)
  local pos,at,count=1,0,0
  while pos<=#raw do
    local d,flags,msg,nextPos=string.unpack("i4Bs4",raw,pos)
    at=at+d
    local status,lo,hi=msg:byte(1,3)
    if status and status>>4==14 then
      count=count+1
      check(count<=100000 and at>=-9007199254740991 and at<=9007199254740991,"MIDI_UNAVAILABLE")
      check(#msg==3 and lo<128 and hi<128,"UNSUPPORTED_MIDI_SOURCE")
      local channel,value,curve,tension=status-223,lo+128*hi
      if raw:byte(nextPos+9)==0xff then
        local delta,f,meta=string.unpack("i4Bs4",raw,nextPos)
        if delta==0 and meta:sub(1,7)=="\xff\x0fCCBZ " then
          check(f==0 and #meta==12 and meta:byte(8)==0,"UNSUPPORTED_MIDI_SOURCE")
          curve=meta:sub(9)
          tension=string.unpack("f",curve)
          check(math.abs(tension)<math.huge,"UNSUPPORTED_MIDI_SOURCE")
        end
      end
      -- A duplicate has the same exact PPQ and channel. Keep keys across
      -- the page boundary, never for unrelated lanes or times.
      local show
      if include then show=include(at,channel) end
      if not include or show~=nil then
        local key=bendKey(at,flags,channel,value,curve)
        visit(key,at,flags,channel,value,tension,nextPos-2,show)
      end
    end
    pos=nextPos
  end
  return count
end
local function bends(take,info,out,include,tick)
  local raw,snapshot=capture(take,info,true)
  info.bend_snapshot=snapshot
  local seen={}
  eachBend(raw,function(key,ppq,flags,ch,value,tension,_,show)
    local previous=seen[key]
    local row
    if show then
      row={ppq=ppq,tick=tick(ppq),channel=ch,value14=value,flags=flags,shape=flags>>4,
           selected=flags&1~=0,muted=flags&2~=0,tension=tension}
      if previous then row.ambiguous=true
      else
        row.bend_ref="b"..snapshot:sub(2).."_"..key:gsub(".",function(c) return string.format("%02x",c:byte()) end)
      end
      out[#out+1]=row
    end
    if type(previous)=="table" then previous.ambiguous,previous.bend_ref=true,nil end
    seen[key]=row or true
  end,include)
end
local function editBends(info,raw,data,insert,origin,limit,chunkSize,controls)
  local wanted,final={},{}
  for i=1,#data,38 do
    local key=data:sub(i,i+33):gsub("%x%x",function(h) return string.char(tonumber(h,16)) end)
    local value=tonumber(data:sub(i+34,i+37),16)
    check(value<16384,"INVALID_BEND")
    check(not wanted[key],"DUPLICATE_BEND")
    wanted[key]={value=value}
  end
  local out,base,changed={},1,0
  local summary=describe(info,insert and data..",pb,"..insert or data)
  local include
  if insert and data=="" then
    -- planEdit checked the wire length. Index only PPQs here so source
    -- validation still precedes checking the new points for conflicts.
    local positions={}
    for i=1,#insert,24 do positions[tonumber(insert:sub(i,i+15),16)]=true end
    include=function(at) return positions[at] end
  end
  local count=eachBend(raw,function(key,at,flags,ch,value,tension,pos)
    local edit=wanted[key]
    if edit then
      check(not edit.destination,"AMBIGUOUS_BEND")
      if edit.value~=value then
        local v=edit.value
        key=key:sub(1,15)..string.pack(">I2",v)
        -- Only the two data bytes can change. Do not sort or rebuild events.
        out[#out+1]=raw:sub(base,pos-1)
        out[#out+1]=string.char(v&127,v>>7)
        base,changed=pos+2,changed+1
        local curve=tension and string.format(" 张力 %.9g",tension) or ""
        summary(at,function(short)
          if short then return string.format("C%d PPQ%d 弯音%d→%d",ch,at,value,v) end
          return string.format("通道 %d PPQ %d 标志 0x%02x%s 弯音 %d → %d",ch,at,flags,curve,value,v)
        end)
      end
      edit.destination=key
    end
    final[key]=(final[key] or 0)+1
  end,include)
  -- Evaluate simultaneous swaps in the final stream, never an edit prefix.
  for _,edit in pairs(wanted) do
    check(edit.destination,"STALE_BEND")
    check(final[edit.destination]==1,"AMBIGUOUS_BEND")
  end
  if changed==0 and not insert then return raw end
  if changed>0 then
    out[#out+1]=raw:sub(base)
    raw=table.concat(out)
  end
  local added
  if insert then
    local points=bendPoints(insert)
    added=#points
    -- The bend scan and REAPER's broader CC enumeration have separate
    -- ceilings. Preserve existing CC readability even for an empty page.
    check(count+added<=100000 and controls and (controls>100000 or controls+added<=100000),"MIDI_UNAVAILABLE")
    for _,point in ipairs(points) do
      check(point.at>=origin-1e-5 and point.at<limit-1e-5,"INVALID_BEND")
      check(not final[point.key],"AMBIGUOUS_BEND")
    end
    describeBends(summary,points,"PPQ")
    raw=compose(raw,{},points,chunkSize)
  end
  local text,brief=summary()
  return raw,{bends_updated=changed,bends_inserted=added,event_summary=text},brief
end
return {capture=capture,read=rawEvents,fnv=fnv,references=references,edits=edits,controllers=controllers,
        note=note,splitNotes=bounds.split,noteWindow=bounds.window,boundary=bounds.boundary,endpoint=bounds.endpoint,replaceNotes=bounds.replace,
        evidence=noteEvidence,stale=staleNote,
        bendPoints=bendPoints,wholeNotes=wholeNotes,exact=exact,
        insertedCC=insertedCC,bends=bends,editBends=editBends}
