-- Track and item GUIDs identify the object. A version protects its contents
-- between reading it and submitting an edit, independently of selection.
local function itemRef(it)
  local ok,g=r.GetSetMediaItemInfo_String(it,"GUID","",false)
  requireThat(ok and #g>0,"ITEM_UNAVAILABLE")
  return ref(r.GetMediaItemTrack(it)).."_i_"..g:gsub("[{}%-]","")
end
local function itemVersion(it)
  local ok,s=r.GetItemStateChunk(it,"",false)
  requireThat(ok and #s<=4*1024*1024,"ITEM_UNAVAILABLE")
  return string.format("%016x",fold(5381,(s:gsub("\n%s*SEL [^\n]*","")))),s
end
local function findItem(id)
  local tr=id:match("^(t_%x+_%x+)_i_%x+$")
  local found
  for i=0,count-1 do
    local t=r.GetTrack(proj,i)
    if ref(t)==tr then
      for j=0,r.CountTrackMediaItems(t)-1 do
        local it=r.GetTrackMediaItem(t,j)
        if itemRef(it)==id then
          requireThat(not found,"AMBIGUOUS_ITEM")
          found=it
        end
      end
    end
  end
  requireThat(found,"STALE_ITEM")
  return found
end
local function itemInfo(it)
  local take=r.GetActiveTake(it)
  local function get(k) return r.GetMediaItemInfo_Value(it,k) end
  local start,len=get("D_POSITION"),get("D_LENGTH")
  local midi=take and r.TakeIsMIDI(take)
  local _,name
  if take then _,name=r.GetSetMediaItemTakeInfo_String(take,"P_NAME","",false) end
  local v=get("D_VOL")
  local row={item_ref=itemRef(it),item_version=itemVersion(it),track_ref=ref(r.GetMediaItemTrack(it)),
    start_ms=start*1000,length_ms=len*1000,name=label(name or ""),muted=get("B_MUTE")~=0,
    gain_db=db(v),silent_gain=v==0,locked=get("C_LOCK")&1~=0,looped=get("B_LOOPSRC")~=0,
    kind=midi and "midi" or take and "audio" or "empty"}
  if midi then
    local ok,n=r.MIDI_CountEvts(take)
    requireThat(ok,"MIDI_UNAVAILABLE")
    row.note_count=n
    row.transpose_semitones=r.GetMediaItemTakeInfo_Value(take,"D_PITCH")
    local a=r.TimeMap2_timeToQN(proj,start)
    row.start_tick=math.floor(a*960+.5)
    row.length_ticks=math.floor((r.TimeMap2_timeToQN(proj,start+len)-a)*960+.5)
  end
  return row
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
if op=="timeline" then
  local view,id,offset,limit,token=a[4],a[5],tonumber(a[6]),tonumber(a[7]),a[8]
  requireThat(offset and offset>=0 and offset%1==0 and limit and limit%1==0 and limit>=1 and limit<=128
    and token and not a[9],"BAD_QUERY")
  local tag="i"..string.format("%016x",fold(fold(fold(5381,view),id),revision))
  requireThat(token==tag or (offset==0 and token=="-"),"STALE_CURSOR")
  local out,total=array(),0
  result.tracks=nil
  result[view]=out
  if view=="items" then
    local match=id=="-"
    for i=0,count-1 do
      local t=r.GetTrack(proj,i)
      if id=="-" or ref(t)==id then
        match=true
        local n=r.CountTrackMediaItems(t)
        for j=math.max(0,offset-total),math.min(n,offset+limit-total)-1 do
          out[#out+1]=itemInfo(r.GetTrackMediaItem(t,j))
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
  elseif view=="notes" then
    local it=findItem(id)
    local info=itemInfo(it)
    requireThat(info.kind=="midi","NOT_MIDI")
    result.item=info
    local take=r.GetActiveTake(it)
    local function tick(p) return math.floor(r.MIDI_GetProjQNFromPPQPos(take,p)*960+.5)-info.start_tick end
    total=info.note_count
    for j=offset,math.min(total,offset+limit)-1 do
      local ok,_,mute,s,e,ch,p,v=r.MIDI_GetNote(take,j)
      requireThat(ok,"MIDI_UNAVAILABLE")
      out[#out+1]={tick=tick(s),duration=tick(e)-tick(s),pitch=p,velocity=v,
                   channel=ch~=0 and ch+1 or nil,muted=mute or nil}
    end
  elseif view=="tempo" and id=="-" then
    local version,points,initial=tempoIO.read()
    result.tempo_version,result.initial=version,initial
    total=#points
    for j=offset+1,math.min(total,offset+limit) do out[#out+1]=points[j] end
  elseif view=="markers" and id=="-" then
    local _,m,n=r.CountProjectMarkers(proj)
    total=m+n
    for j=offset,math.min(total,offset+limit)-1 do
      local ok,region,s,e,name,index=r.EnumProjectMarkers3(proj,j)
      requireThat(ok~=0,"MARKER_UNAVAILABLE")
      out[#out+1]={number=index,name=label(name),kind=region and "region" or "marker",
                   start_ms=s*1000,end_ms=region and e*1000 or nil}
    end
  else requireThat(false,"BAD_QUERY") end
  requireThat(offset<=total,"BAD_OFFSET")
  requireThat("r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
  result.total=total
  if offset+#out<total then result.next_offset=offset+#out;result.page_version=tag end
  return result
end
