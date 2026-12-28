-- Track and item GUIDs identify the object. A version protects its contents
-- between reading it and submitting an edit, independently of selection.
local function itemGuid(it)
  local ok,g=r.GetSetMediaItemInfo_String(it,"GUID","",false)
  requireThat(ok and #g>0,"ITEM_UNAVAILABLE")
  return (g:gsub("[{}%-]",""))
end
local function itemRef(it)
  return ref(r.GetMediaItemTrack(it)).."_i_"..itemGuid(it)
end
local function itemVersion(it)
  local ok,s=r.GetItemStateChunk(it,"",false)
  requireThat(ok and #s<=4*1024*1024,"ITEM_UNAVAILABLE")
  return string.format("%016x",fold(5381,(s:gsub("\n%s*SEL [^\n]*","")))),s
end
-- Used only by this Action's read/preflight. Never reuse a handle at commit.
local itemsByTrack={}
local function findItem(id,guard)
  local tr=id:match("^(t_%x+_%x+)_i_%x+$")
  requireThat(tr,"STALE_ITEM")
  local items=itemsByTrack[tr]
  if not items then
    items={}
    for i=0,count-1 do
      if guard and i%256==0 then guard() end
      local t=r.GetTrack(proj,i)
      if ref(t)==tr then
        for j=0,r.CountTrackMediaItems(t)-1 do
          if guard and j%256==0 then guard() end
          local it=r.GetTrackMediaItem(t,j)
          local key=tr.."_i_"..itemGuid(it)
          items[key]=items[key]==nil and it or false
        end
      end
    end
    itemsByTrack[tr]=items
  end
  requireThat(items[id]~=false,"AMBIGUOUS_ITEM")
  requireThat(items[id],"STALE_ITEM")
  return items[id]
end
local function itemInfo(it)
  local take=r.GetActiveTake(it)
  local function get(k) return r.GetMediaItemInfo_Value(it,k) end
  local start,len=get("D_POSITION"),get("D_LENGTH")
  local midi=take and r.TakeIsMIDI(take)
  local _,name
  if take then _,name=r.GetSetMediaItemTakeInfo_String(take,"P_NAME","",false) end
  local v=get("D_VOL")
  local version,chunk=itemVersion(it)
  local controls
  local row={item_ref=itemRef(it),item_version=version,track_ref=ref(r.GetMediaItemTrack(it)),
    start_ms=start*1000,length_ms=len*1000,name=label(name or ""),muted=get("B_MUTE")~=0,
    gain_db=db(v),silent_gain=v==0,locked=get("C_LOCK")&1~=0,looped=get("B_LOOPSRC")~=0,
    kind=midi and "midi" or take and "audio" or "empty"}
  if midi then
    local ok,n,c=r.MIDI_CountEvts(take)
    requireThat(ok,"MIDI_UNAVAILABLE")
    controls=c
    row.note_count=n
    row.transpose_semitones=r.GetMediaItemTakeInfo_Value(take,"D_PITCH")
    local a=r.TimeMap2_timeToQN(proj,start)
    row.start_tick=math.floor(a*960+.5)
    row.length_ticks=math.floor((r.TimeMap2_timeToQN(proj,start+len)-a)*960+.5)
  elseif take then
    local function prop(k) return r.GetMediaItemTakeInfo_Value(take,k) end
    row.source_offset_ms=prop("D_STARTOFFS")*1000
    row.play_rate=prop("D_PLAYRATE")
    row.preserve_pitch=prop("B_PPITCH")~=0
    row.fade_in_ms,row.fade_out_ms=get("D_FADEINLEN")*1000,get("D_FADEOUTLEN")*1000
    row.fade_in_shape,row.fade_out_shape=get("C_FADEINSHAPE"),get("C_FADEOUTSHAPE")
    row.fade_in_curve,row.fade_out_curve=get("D_FADEINDIR"),get("D_FADEOUTDIR")
    row.auto_fade_in_ms=math.max(0,get("D_FADEINLEN_AUTO")*1000)
    row.auto_fade_out_ms=math.max(0,get("D_FADEOUTLEN_AUTO")*1000)
    row.stretch_markers=r.GetTakeNumStretchMarkers(take)
    local source=r.GetMediaItemTake_Source(take)
    if source then
      local duration,qn=r.GetMediaSourceLength(source)
      if not qn and duration>0 then row.source_length_ms=duration*1000 end
    end
  end
  return row,#chunk,controls
end
-- Channel mode (120..127), pitch bend and aftertouch are not CC lanes.
local function eachCC(take,info,visit)
  local startQN=r.TimeMap2_timeToQN(proj,info.start_ms/1000)
  local ok,_,n=r.MIDI_CountEvts(take)
  requireThat(ok and n<=100000,"MIDI_UNAVAILABLE")
  for j=0,n-1 do
    local found,_,mute,ppq,typ,ch,cc,value=r.MIDI_GetCC(take,j)
    requireThat(found,"MIDI_UNAVAILABLE")
    if typ==176 and cc<120 then
      local original=(r.MIDI_GetProjQNFromPPQPos(take,ppq)-startQN)*960
      visit({tick=math.floor(original+.5),channel=ch+1,controller=cc,value=value,muted=mute or nil},j,original)
    end
  end
end
local noteIO=(function()
--@@NOTE_EDITS@@
end)()
if op=="timeline" and a[4]=="midi_digest" then
  local tag="i"..string.format("%016x",fold(5381,revision))
  requireThat(#a>=8 and #a<=7+128,"BAD_QUERY")
  requireThat(a[5]=="-" or a[5]==tag,"STALE_CURSOR")
  local lo,hi=tonumber(a[6]),tonumber(a[7])
  requireThat((a[6]=="-" and a[7]=="-") or
    (lo and hi and lo%1==0 and hi%1==0 and lo<hi and lo>=-9007199254740991 and hi<=9007199254740991),
    "INVALID_PPQ_WINDOW")
  local budget=4*1024*1024
  local function guard()
    requireThat(budget>=0 and r.time_precise()-result.sampled_at_host_seconds<.3,"MIDI_PAGE_BUDGET")
  end
  local function inspect(id)
    guard()
    local it=findItem(id,guard)
    local take=r.GetActiveTake(it)
    requireThat(take,"NO_ACTIVE_TAKE")
    requireThat(r.TakeIsMIDI(take),"NOT_MIDI")
    local ok,guid=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
    requireThat(ok and guid~="" and #guid<=38,"MIDI_UNAVAILABLE")
    local raw=noteIO.read(take)
    budget=budget-#raw
    requireThat(#raw<=4*1024*1024,"MIDI_SOURCE_TOO_LARGE")
    guard()
    -- Absolute positions keep changes before a window out of its digest.
    -- Note ends, CCBZ, text, padding and source terminators are separate records.
    local hash,at,pos=0xcbf29ce484222325,0,1
    local n,notes,cc,bends=0,0,0,0
    local scanned=0
    while pos<=#raw do
      local delta,flags,msg,nextPos=string.unpack("<i4Bs4",raw,pos)
      pos,at=nextPos,at+delta
      scanned=scanned+1
      if scanned%1024==0 then guard() end
      if not lo or (at>=lo and at<hi) then
        hash=noteIO.fnv(hash,string.pack("<i8Bs4",at,flags,msg))
        n=n+1
        if #msg==3 then
          local status,x,y=msg:byte(1,3)
          if status>>4==9 and y>0 then notes=notes+1
          elseif status>>4==11 and x<120 then cc=cc+1
          elseif status>>4==14 then bends=bends+1 end
        end
      end
    end
    guard()
    local function get(k) return r.GetMediaItemInfo_Value(it,k) end
    return {item_ref=id,take_guid=guid,take_count=r.CountTakes(it),
      start_ms=get("D_POSITION")*1000,length_ms=get("D_LENGTH")*1000,
      muted=get("B_MUTE")~=0,looped=get("B_LOOPSRC")~=0,
      records=n,note_ons=notes,cc=cc,bends=bends,digest=string.format("%016x",hash)}
  end
  local out,seen=array(),{}
  for i=8,#a do
    local id=a[i]
    requireThat(not seen[id],"BAD_TARGETS")
    seen[id]=true
    local ok,row=pcall(inspect,id)
    out[#out+1]=ok and row or {item_ref=id,reason=type(row)=="table" and row.error or "MIDI_UNAVAILABLE"}
  end
  requireThat(r.EnumProjects(-1,"")==proj and "r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
  result.tracks=nil
  result.page_version,result.midi_digest=tag,out
  result.scope={source="active_take",start_ppq=lo,end_ppq=hi,algorithm="fnv1a64-ppq-v1"}
  return result
end
if op=="timeline" then
  local view,id,offset,limit,token=a[4],a[5],tonumber(a[6]),tonumber(a[7]),a[8]
  requireThat(offset and offset>=0 and offset%1==0 and limit and limit%1==0 and limit>=1 and limit<=128
    and token and not a[12],"BAD_QUERY")
  local hash=fold(fold(5381,view),id)
  local filtered=a[9]~=nil
  local lo,hi,channel
  if filtered then
    requireThat((view=="notes" or view=="note_refs" or view=="pitch_bend") and a[11],"BAD_QUERY")
    local function integer(value,max)
      if value=="-" then return nil end
      local x=tonumber(value)
      requireThat(x and x%1==0 and math.abs(x)<=max,"BAD_QUERY")
      return x
    end
    lo,hi,channel=integer(a[9],9007199254740991),integer(a[10],9007199254740991),integer(a[11],16)
    requireThat((not channel or channel>=1) and (lo and hi and lo<hi or not lo and not hi and channel),"BAD_QUERY")
    hash=fold(hash,table.concat(a," ",9,11))
  end
  local out,total=array(),0
  result.tracks=nil
  result[view]=out
  if view=="items" then
    local match=id=="-"
    local paged=token~="-" or (id=="-" and r.CountMediaItems(proj)>limit)
    for i=0,count-1 do
      local t=r.GetTrack(proj,i)
      if id=="-" or ref(t)==id then
        match=true
        local n=r.CountTrackMediaItems(t)
        -- Only membership, order and bounds affect the item cursor. Read
        -- chunks, take metadata and note counts only for the requested rows.
        local stamp=paged or n>limit
        if stamp and n>0 then hash=fold(hash,ref(t)) end
        for j=0,n-1 do
          local it=r.GetTrackMediaItem(t,j)
          if stamp then
            hash=fold(fold(hash,itemGuid(it)),string.pack("dd",
              r.GetMediaItemInfo_Value(it,"D_POSITION"),r.GetMediaItemInfo_Value(it,"D_LENGTH")))
          end
          if total+j>=offset and #out<limit then out[#out+1]=itemInfo(it) end
        end
        total=total+n
      end
    end
    requireThat(match,"STALE_TARGET")
  elseif view=="cc" then
    local it=findItem(id)
    result.item=itemInfo(it)
    requireThat(result.item.kind=="midi","NOT_MIDI")
    eachCC(r.GetActiveTake(it),result.item,function(event)
      if total>=offset and #out<limit then out[#out+1]=event end
      total=total+1
    end)
  elseif view=="notes" or view=="note_refs" or view=="pitch_bend" then
    local it=findItem(id)
    local info=itemInfo(it)
    requireThat(info.kind=="midi","NOT_MIDI")
    result.item=info
    local take=r.GetActiveTake(it)
    local function tick(p) return math.floor(r.MIDI_GetProjQNFromPPQPos(take,p)*960+.5)-info.start_tick end
    if filtered or view=="pitch_bend" then
      local qn=r.TimeMap2_timeToQN(proj,info.start_ms/1000)
      local origin=r.MIDI_GetPPQPosFromProjQN(take,qn)
      info.start_qn,info.ppq_origin,info.ppq_per_qn=qn,origin,r.MIDI_GetPPQPosFromProjQN(take,qn+1)-origin
    end
    local function include(ppq,ch)
      if channel and channel~=ch or lo and (ppq<lo or ppq>=hi) then return nil end
      total=total+1
      return total>offset and total<=offset+limit
    end
    if view=="pitch_bend" then
      noteIO.bends(take,info,out,include,tick)
      hash=fold(hash,info.bend_snapshot)
    else
      local expand=view=="note_refs"
      local last=filtered and info.note_count or math.min(info.note_count,offset+limit)
      for j=filtered and 0 or offset,last-1 do
        local ok,selected,mute,s,e,ch,p,v=r.MIDI_GetNote(take,j)
        requireThat(ok,"MIDI_UNAVAILABLE")
        if not filtered or include(s,ch+1) then
          local row={tick=tick(s),duration=tick(e)-tick(s),pitch=p,velocity=v,
                     channel=ch~=0 and ch+1 or nil,muted=mute or nil}
          if expand then
            row.channel,row.muted,row.selected=ch+1,mute,selected
            row.start_ppq,row.end_ppq=s,e
          end
          out[#out+1]=row
        end
      end
      if not filtered then total=info.note_count end
      if expand then
        result.notes,result.note_refs=out,nil
        noteIO.references(take,info,out)
        hash=fold(hash,info.note_snapshot)
      elseif filtered and (total>limit or token~="-") then
        hash=fold(hash,select(2,noteIO.capture(take,info)))
      end
    end
  elseif view=="tempo" and id=="-" then
    local version,points,initial=tempoIO.read()
    hash=fold(hash,version)
    result.tempo_version,result.initial=version,initial
    total=#points
    for j=offset+1,math.min(total,offset+limit) do out[#out+1]=points[j] end
  elseif view=="markers" and id=="-" then
    local _,m,n=r.CountProjectMarkers(proj)
    total=m+n
    for j=0,total-1 do
      local ok,region,s,e,name,index=r.EnumProjectMarkers3(proj,j)
      requireThat(ok~=0,"MARKER_UNAVAILABLE")
      if total>limit or token~="-" then
        hash=fold(fold(hash,string.pack("jBdd",index,region and 1 or 0,s,region and e or 0)),name)
      end
      if j>=offset and #out<limit then
        out[#out+1]={number=index,name=label(name),kind=region and "region" or "marker",
                     start_ms=s*1000,end_ms=region and e*1000 or nil}
      end
    end
  else requireThat(false,"BAD_QUERY") end
  if result.item and (total>limit or token~="-") then
    hash=fold(fold(hash,result.item.item_version),tempoIO.read())
  end
  local tag="i"..string.format("%016x",hash)
  requireThat(token==tag or (offset==0 and token=="-"),"STALE_CURSOR")
  requireThat(offset<=total,"BAD_OFFSET")
  requireThat("r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
  result.total=total
  if offset+#out<total then result.next_offset=offset+#out;result.page_version=tag end
  return result
end
