-- One source-coordinate predicate for the read page, the approved write and
-- every trial. Never infer permissions from the render window or page size.
local fields={{"onset","起音"},{"duration","时长"},{"pitch","音高"},{"velocity","力度"},{"channel","通道"},
              {"muted","静音"},{"selected","选中"},{"insert","插入"},{"remove","移除"}}
local bits={}
for i,field in ipairs(fields) do bits[field[1]]=1<<(i-1) end
local function splitNotes(data)
  local body,within=data:match("^(notes,.-),within,(.*)$")
  local prefix,at=(body or data):match("^(.-),at,(.*)$")
  check(not within or within~="-,-,-","INVALID_NOTE_WINDOW")
  return prefix or body or data,within,at
end
local function finite(value)
  check(type(value)=="number" and math.abs(value)<math.huge,"MIDI_UNAVAILABLE")
  return value
end
local function seconds(take,p)
  check(r.MIDI_GetProjTimeFromPPQPos,"MIDI_UNAVAILABLE")
  return finite(r.MIDI_GetProjTimeFromPPQPos(take,p))
end
local function pulse(take,time,mapped)
  check(r.MIDI_GetPPQPosFromProjTime,"MIDI_UNAVAILABLE")
  mapped=mapped or r.MIDI_GetPPQPosFromProjQN(take,r.TimeMap2_timeToQN(proj,time))
  local pos=finite(r.MIDI_GetPPQPosFromProjTime(take,time))
  check(math.abs(pos-finite(mapped))<1e-5 and math.abs(seconds(take,pos)-time)<1e-8,"MIDI_UNAVAILABLE")
  return pos
end
-- Unlike a destination, a window is never rounded to the nearest pulse.
-- Remove inverse-map noise only at the time of an exact physical pulse.
local function boundary(take,time,pos)
  pos=pos or pulse(take,time)
  local n=math.floor(pos+.5)
  return math.abs(seconds(take,n)-time)<=math.max(1,math.abs(time))*2^-48 and n or pos
end
-- Existing and newly created items use the same nearest-pulse rule. A
-- half pulse belongs to the later endpoint, including across a tempo step.
local function endpoint(take,time,mapped)
  local pos=pulse(take,time,mapped)
  check(pos>=-1e-5 and pos<=0x7fffffff,"MIDI_UNAVAILABLE")
  local lower=math.floor(pos)
  local mid=seconds(take,lower+.5)
  local at=time>=mid-math.max(1,math.abs(time))*2^-49 and lower+1 or lower
  local actual=seconds(take,at)
  check(math.abs(at-pos)<=.50001 and math.abs(finite(r.MIDI_GetPPQPosFromProjTime(take,actual))-at)<1e-5,
        "MIDI_UNAVAILABLE")
  return at,actual,string.pack("ddd",pos,mid,actual),pos
end
local function pair(bits,code,placement)
  check(#bits==33 and bits:match(placement and "^[pmwq]%x+$" or "^[pm]%x+$"),code)
  local a,b=bits:sub(2,17),bits:sub(18)
  local tag=bits:sub(1,1)
  if tag~="p" then
    local x,y=unpackValue(a),unpackValue(b)
    if tag=="q" then
      x,y=math.tointeger(x),math.tointeger(y)
      check(x and y and x>=0 and x<100000000 and y>0 and y<=100000000,code)
      return x,y,true,tag
    end
    check(x>=0 and x<=86400000 and y>0 and y<=86400000,code)
    return x,y,true,tag=="w" and tag or nil
  end
  local x,y=tonumber(a,16),tonumber(b,16)
  check(x>=0 and y>x and y<=0xffffffff,code)
  return x,y,false
end
local function itemBounds(take,item)
  local start=r.TimeMap2_timeToQN(proj,item.start_ms/1000)
  local finish=r.TimeMap2_timeToQN(proj,(item.start_ms+item.length_ms)/1000)
  local origin,limit=r.MIDI_GetPPQPosFromProjQN(take,start),r.MIDI_GetPPQPosFromProjQN(take,finish)
  check(finite(limit)>finite(origin),"MIDI_UNAVAILABLE")
  return origin,limit,string.pack("dddd",start,finish,origin,limit)
end
local function noteWindow(take,within,snapshot,item)
  local window,allow,keep=(within or "-,-,-"):match("^([%w_%-]+),([%x%-]+),([%x%-]+)$")
  check(window and (allow=="-" or #allow==3 and allow:match("^%x+$")),"INVALID_NOTE_WINDOW")
  local mask=allow=="-" and 0x1ff or tonumber(allow,16)
  check(mask>0 and mask<=0x1ff,"INVALID_NOTE_WINDOW")
  local info={keep_count=0}
  local w={mask=mask,kept={},info=info}
  local text={}
  if window~="-" then
    local region=window:match("^rg_")
    local area=window:match("^az_")
    local first,last,ms
    if area then
      check(item and item.track_ref,"AREA_TRACK_MISMATCH")
      w.area,w.track=areaGuard.media(window,item.track_ref)
      first,last,ms=w.area.start_seconds*1000,w.area.end_seconds*1000,true
      info.area_ref=window
    elseif region then
      w.region=markerIO.resolve(window)
      first,last,ms=w.region.start_seconds*1000,w.region.end_seconds*1000,true
      info.region_ref=window
    else first,last,ms=pair(window,"INVALID_NOTE_WINDOW") end
    check(first<last,"INVALID_NOTE_WINDOW")
    if ms then
      info.start_ms,info.end_ms=first,last
      local function bounds()
        if area then return boundary(take,w.area.start_seconds),boundary(take,w.area.end_seconds) end
        return boundary(take,first/1000),boundary(take,last/1000)
      end
      w.start_ppq,w.end_ppq=bounds()
      check(w.start_ppq<w.end_ppq,"INVALID_NOTE_WINDOW")
      w.verify=function()
        if region then
          local current=markerIO.resolve(window,true)
          check(current.start_seconds==w.region.start_seconds and current.end_seconds==w.region.end_seconds,
                "REGION_CHANGED")
        end
        local lo,hi=bounds()
        check(lo==w.start_ppq and hi==w.end_ppq,"PLAN_CHANGED")
      end
      text[1]=string.format("%s工程 ms [%.15g, %.15g)",area and "框选 " or region and "区域 " or "",first,last)
    else
      w.start_ppq,w.end_ppq=first,last
      info.start_ppq,info.end_ppq=first,last
      text[1]=string.format("源 PPQ [%d, %d)",first,last)
    end
  end
  if allow~="-" then
    local names=array()
    local displayed={}
    for _,field in ipairs(fields) do
      if mask&bits[field[1]]~=0 then names[#names+1]=field[1];displayed[#names]=field[2] end
    end
    info.allow=names
    text[#text+1]="仅限"..table.concat(displayed,"、")
  end
  if keep~="-" then
    check(keep:match("^%x+$") and #keep%12==0 and #keep//12<=8192,"INVALID_NOTE_WINDOW")
    local preview={}
    for offset=1,#keep,12 do
      local id=keep:sub(offset,offset+11)
      local key=tonumber(id,16)
      check(key&0xffff<0x1000 and key&255<128,"INVALID_NOTE")
      check(not w.kept[key],"DUPLICATE_NOTE")
      info.keep_count=info.keep_count+1
      w.kept[key]={keep_index=info.keep_count,note_ref=snapshot and "n"..snapshot:sub(2).."_"..id}
      if #preview<4 then preview[#preview+1]=string.format("%d/%d/%d",((key>>8)&15)+1,key>>16,key&255) end
    end
    text[#text+1]=string.format("保护 %d 颗音（通道/PPQ/音高 %s%s）",info.keep_count,table.concat(preview," "),
      info.keep_count>#preview and " …" or "")
  end
  w.description=table.concat(text," · ")
  -- A read or approval can span several items. Keep its classification
  -- independent of this take's visible extent. Existing releases may be
  -- rounded up by half a pulse, as in edits() with untouched timing.
  local origin,limit
  if item then
    origin,limit,w.itemBounds=itemBounds(take,item)
    local verifyWindow=w.verify
    function w.verify()
      if verifyWindow then verifyWindow() end
      check(select(3,itemBounds(take,item))==w.itemBounds,"SOURCE_BOUNDS_CHANGED")
    end
  end
  function w.visible(a,b)
    return not origin or a>=origin-1e-5 and a<limit and (not b or b>a and b<=limit+roundedReleaseTolerance)
  end
  local function classify(a,b)
    if not w.start_ppq then return "inside" end
    if b<=w.start_ppq then return "before" end
    if a>=w.end_ppq then return "after" end
    if a<w.start_ppq or b>w.end_ppq then return "crossing" end
    return "inside"
  end
  function w.classify(a,b,ch,p,ambiguous)
    local kind=classify(a,b)
    local kept=w.kept[identity(a,ch-1,p)]~=nil
    local visible=w.visible(a,b)
    return kind,kind=="inside" and visible and not ambiguous and not kept and mask&~bits.insert~=0,kept,visible
  end
  return w
end

-- Local replacement is ordinary insertion plus explicit source removals.
-- Scan this snapshot, independent of pagination and UI selection. Keep
-- crossing notes, releases and retained neighbors on their original lanes.
local function replace(take,raw,edits,within,budget,item)
  check(item,"MIDI_UNAVAILABLE")
  local w=noteWindow(take,within,nil,item)
  check(w.start_ppq,"INVALID_NOTE_WINDOW")
  for i=1,#edits,36 do
    check(tonumber(edits:sub(i+34,i+35),16)&16~=0,"INVALID_NOTE")
  end
  local candidates={}
  locate(raw,{},w,function(at,key)
    if at<w.start_ppq or at>=w.end_ppq or not w.visible(at) or w.kept[key] then return end
    -- At most one unambiguous right-crossing note per MIDI lane.
    check(#candidates<budget+16*128,"MIDI_BATCH_TOO_LARGE")
    check(at<=0xffffffff,"UNSUPPORTED_MIDI_SOURCE")
    local e={key=key}
    candidates[#candidates+1]=e
    return e
  end)
  local rows={edits}
  for _,e in ipairs(candidates) do
    check(e.off and not e.ambiguous,"AMBIGUOUS_NOTE")
    if e.off.at<=w.end_ppq and w.visible(e.on.at,e.off.at) then
      check(#rows<=budget,"MIDI_BATCH_TOO_LARGE")
      rows[#rows+1]=string.format("%012x",e.key).."ffffffffffffffffffffff20"
    end
  end
  return table.concat(rows),#rows-1,w.verify
end

-- Only source note endpoints may change. The raw terminal record is checked
-- during the ordinary location pass. The host's source length is an
-- independent observation, including when the visible item is shorter.
local function guard(take,info,within,at,snapshot,count)
  local w=noteWindow(take,within,snapshot,info)
  local function source()
    local length,qn=r.GetMediaSourceLength(r.GetMediaItemTake_Source(take))
    check(finite(length)>0,"MIDI_UNAVAILABLE")
    return string.pack("dB",length,qn and 1 or 0)
  end
  local original=source()
  local hash=fnv(5381,original..w.itemBounds..string.pack("dd",w.start_ppq or 0,w.end_ppq or 0))
  local placements={}
  local function insideItem(index,from,to)
    local first,last=info.start_ms/1000,(info.start_ms+info.length_ms)/1000
    local tolerance=math.max(1,math.abs(last))*2^-48
    if from<first-tolerance or to>last+tolerance then
      error({error="NOTE_OUTSIDE_WINDOW",edit_index=index,field="within",outside_item=true},0)
    end
  end
  -- w and q apply only to new notes. Anchor them at the actual window,
  -- even if the visible item starts later. A beat offset uses two project
  -- QN endpoints, never a duration extrapolated from the initial tempo.
  local function position(offset,duration,anchor,index)
    local start=info.start_ms/1000
    local from,to,lo,hi,proof
    if anchor then
      check(w.start_ppq,"INVALID_NOTE_WINDOW")
      local row=w.area or w.region
      local origin=row and row.start_seconds or w.info.start_ms and w.info.start_ms/1000 or seconds(take,w.start_ppq)
      if anchor=="q" then
        local base=finite(r.TimeMap2_timeToQN(proj,origin))
        local function edge(tick)
          local qn=base+tick/960
          local ppq=finite(r.MIDI_GetPPQPosFromProjQN(take,qn))
          local time=tick==0 and origin or seconds(take,ppq)
          check(math.abs(finite(r.TimeMap2_timeToQN(proj,time))-qn)<1e-8,"MIDI_UNAVAILABLE")
          return time,ppq
        end
        from,lo=edge(offset)
        to,hi=edge(offset+duration)
      else from,to=origin+offset/1000,origin+(offset+duration)/1000 end
      insideItem(index,from,to)
      proof=string.pack("ddd",origin,from,to)
    else from,to=start+offset/1000,start+(offset+duration)/1000 end
    local a,first,left,x=endpoint(take,from,lo)
    local b,last,right,y=endpoint(take,to,hi)
    check(a<b,"MIDI_RESOLUTION")
    check(last>first,"MIDI_UNAVAILABLE")
    if anchor then insideItem(index,first,last) end
    return {a=a,b=b,x=boundary(take,from,x),y=boundary(take,to,y),
            anchor=anchor,offset=offset,length=duration,actual_start_ms=(first-start)*1000,
            actual_duration_ms=(last-first)*1000,proof=(proof or "")..left..right}
  end
  if at then
    check(#at>0 and #at%37==0,"INVALID_NOTE")
    local previous=0
    for pos=1,#at,37 do
      local id=at:sub(pos,pos+3)
      local index=id:match("^%x+$") and tonumber(id,16)
      check(index and index>previous and index<=count,"INVALID_NOTE")
      local a,b,timed,anchor=pair(at:sub(pos+4,pos+36),"INVALID_NOTE",true)
      local t
      if timed then
        check(anchor=="q" or a+b<=86400000 and (anchor or a+b<=info.length_ms+1e-7),"INVALID_NOTE")
        t=position(a,b,anchor,index)
        hash=fnv(hash,t.proof)
      else t={a=a,b=b} end
      if not w.example then
        w.example={edit_index=index,start_ppq=t.a,end_ppq=t.b,
                   actual_start_ms=t.actual_start_ms,actual_duration_ms=t.actual_duration_ms}
        if anchor=="q" then w.example.offset_tick,w.example.duration=a,b
        elseif timed then
          w.example[anchor and "offset_ms" or "start_ms"],w.example.duration_ms=a,b
        end
      end
      placements[index],previous=t,index
    end
  end
  w.placements,w.proof=placements,string.pack("j",hash)
  function w.checkTiming()
    check(source()==original,"SOURCE_BOUNDS_CHANGED")
    if w.verify then w.verify() end
    for index,t in pairs(placements) do
      if t.proof then check(position(t.offset,t.length,t.anchor,index).proof==t.proof,"PLAN_CHANGED") end
    end
  end
  function w.fail(e,code,field,outside)
    error({error=code,field=field,edit_index=e.index,keep_index=e.keep_index,outside_item=outside,
           note_ref=e.note_ref or (e.key and snapshot and "n"..snapshot:sub(2).."_"..string.format("%012x",e.key))},0)
  end
  function w.contains(e,a,b)
    if within and not w.visible(a,b) then w.fail(e,"NOTE_OUTSIDE_WINDOW","within",true) end
    if w.start_ppq and (a<w.start_ppq or b>w.end_ppq) then w.fail(e,"NOTE_OUTSIDE_WINDOW","within") end
    check(a>=0 and a<b and b<=w.tail,"INVALID_NOTE")
  end
  local function permit(e,name,changed)
    if changed and w.mask&bits[name]==0 then w.fail(e,"NOTE_FIELD_DENIED",name) end
  end
  function w.target(e)
    if e.on then w.contains(e,e.on.at,e.off.at) end
    if e.place and e.place.x then w.contains(e,e.place.x,e.place.y) end
    permit(e,"insert",not e.on)
    permit(e,"remove",e.remove)
  end
  function w.update(e,at,length,pitch,velocity,ch,params)
    local on,off=e.on,e.off
    permit(e,"onset",at~=on.at or e.offset)
    permit(e,"duration",length~=off.at-on.at)
    permit(e,"pitch",pitch~=on.msg:byte(2))
    permit(e,"velocity",velocity~=on.msg:byte(3) or params and (params.velocity or params.velocity_delta))
    permit(e,"channel",ch~=(on.msg:byte(1)&15))
    -- Selection and mute presence bits apply to both endpoints. A changed
    -- release flag also needs authorization when the onset already matches.
    local changed=((e.flags~on.flags)|(e.flags~off.flags))&(e.flags>>2)
    permit(e,"muted",changed&2~=0)
    permit(e,"selected",changed&1~=0)
  end
  return w
end
return {split=splitNotes,window=noteWindow,guard=guard,endpoint=endpoint,replace=replace,boundary=boundary}
