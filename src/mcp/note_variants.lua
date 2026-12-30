-- One active comparison, one source take. The host supplies the approved
-- path, not a project or a replacement MIDI stream. Replay in memory in the
-- planner, the disposable renderer and the final choice alike.
local function scan(raw,onset,release)
  local pos,at,total,open=1,0,0,{}
  while pos<=#raw do
    local delta,flags,msg,nextPos=string.unpack("i4Bs4",raw,pos)
    pos,at=nextPos,at+delta
    local lane,on=noteIO.note(msg)
    if lane then
      local pending=open[lane]
      if on then
        total=total+1
        local row=onset(total,at,lane,msg:byte(3),flags)
        if pending then
          -- No invented release for overlapping notes of the same pitch.
          -- Keep tracking depth even when both onsets are off this page.
          pending.depth=pending.depth+1
          pending.row=nil
        else open[lane]={depth=1,row=row} end
      elseif pending then
        pending.depth=pending.depth-1
        if pending.depth==0 then
          local row=pending.row
          if row and at>row.start_ppq then release(row,at,msg,flags) end
          open[lane]=nil
        end
      end
    end
  end
  return total
end

-- As in recheck, compare by source address. Editing one note five times
-- is a single net difference. A new address is a removal and an insertion.
local function differences(raw,final,counts)
  local old={}
  local function collect(stream,before)
    scan(stream,function(_,at,lane,velocity,flags)
      return {key=at*2048+lane,start_ppq=at,velocity=velocity,flags=flags}
    end,function(row,at,msg,flags)
      local bytes=string.pack("i8BBB",at,row.velocity,row.flags,flags)..msg
      local k=row.key
      if before then old[k]=bytes
      elseif not old[k] then counts.notes_inserted=counts.notes_inserted+1
      else
        if old[k]~=bytes then counts.notes_updated=counts.notes_updated+1 end
        old[k]=nil
      end
    end)
  end
  counts.notes_updated,counts.notes_inserted,counts.notes_removed=0,0,0
  collect(raw,true)
  collect(final,false)
  for _ in pairs(old) do counts.notes_removed=counts.notes_removed+1 end
  counts.note_count_basis="source_address"
end

local function page(take,info,stream,window,round,parent,stamp)
  local out=variants.page
  local offset,limit=out.offset,out.limit
  check(math.tointeger(offset) and offset>=0 and math.tointeger(limit) and limit>=1 and limit<=256,"BAD_QUERY")
  out.state,out.project_ref,out.writes_performed="candidate",result.project_ref,0
  out.item_ref,out.item_version,out.note_snapshot=info.item_ref,info.item_version,stamp
  out.round,out.from_round,out.notes=round,parent,array()
  local function time(ppq)
    local s=r.MIDI_GetProjTimeFromPPQPos(take,ppq)
    check(type(s)=="number" and math.abs(s*1000)<math.huge,"MIDI_UNAVAILABLE")
    return s*1000
  end
  out.total=scan(stream,function(i,at,lane,velocity,flags)
    if i<=offset or i>offset+limit then return end
    local row={start_ppq=at,project_ms=time(at),channel=lane//128+1,pitch=lane%128,velocity=velocity,
               muted=flags&2~=0,selected=flags&1~=0,ambiguous=true,editable=false}
    out.notes[#out.notes+1]=row
    return row
  end,function(row,at)
    local a,ch,p=row.start_ppq,row.channel,row.pitch
    if a<0 or a>0xffffffff then return end
    row.end_ppq,row.project_end_ms=at,time(at)
    check(row.project_end_ms>row.project_ms,"MIDI_UNAVAILABLE")
    row.ambiguous=nil
    row.within,row.editable,row.kept,row.fully_in_item=window.classify(a,at,ch,p,false)
    row.note_ref="n"..stamp:sub(2).."_"..string.format("%08x%02x%02x",a,ch-1,p)
  end)
  if offset+limit<out.total then out.next_offset=offset+limit end
  return out
end

function variants.edit(take,info,raw,edits,relative,slots,report,within,at,snapshot)
  check(within and not slots,"BAD_SCOPE")
  local window=noteIO.noteWindow(take,within,snapshot,info)
  check(window.start_ppq and window.end_ppq,"BAD_SCOPE")
  variants.notice=window.mask&0x180==0x180 and "允许插入和移除，范围内未保护的音符可删后换成新音。" or ""
  if not window.info.allow then
    variants.notice="可调整起音、时长、音高、力度、通道、静音和选中状态。"..variants.notice
  end
  -- Always revalidate the reviewed first patch, even on a path from zero.
  -- Only this original plan contributes immutable timing to the scope.
  local first,counts,brief,timing,verify,chosen=
    noteIO.edits(take,info,raw,edits,relative,nil,nil,within,at,snapshot)
  -- Check the source captured *before* resolving the window. A reread
  -- after the time conversion must never silently adopt a different take.
  local function unchanged()
    local it=findItem(info.item_ref)
    check(r.ValidatePtr2(proj,it,"MediaItem*") and itemRef(it)==info.item_ref and
          r.CountTakes(it)==1 and r.GetActiveTake(it)==take and itemVersion(it)==info.item_version and
          r.GetMediaItemInfo_Value(it,"D_POSITION")*1000==info.start_ms and
          r.GetMediaItemInfo_Value(it,"D_LENGTH")*1000==info.length_ms,"SNAPSHOT_CHANGED")
    local source,stamp=noteIO.capture(take,info)
    check(source==raw and stamp==variants.original,"SNAPSHOT_CHANGED")
  end
  -- The normal transaction installs verifyTakes for edits. A baseline
  -- or satisfied round needs the same check before rendering.
  if not variants.path then
    variants.recheck=function() verify();unchanged() end
    if renderCopy then renderCopy.verifyTakes=variants.recheck end
    return first,counts,brief,timing,verify,chosen
  end
  local path=variants.path
  local root=path:match("^V%x+")
  check(root and #root==33 and #path<=256*1024,"BAD_VALUES")
  variants.skipFirst=true
  local current,round,parent,clock,checks=raw,0,nil,0,{}
  -- Each checked parent pin already includes the complete resolved MIDI
  -- and timing. Round zero uses the original source snapshot directly.
  local image=""
  local function stamp()
    return string.format("v%016x",noteIO.fnv(5381,snapshot..root..":"..round..":"..image))
  end
  local bytes=#raw
  local function apply(patch,identity)
    bytes=bytes+#current
    check(bytes<=8*1024*1024,"ROUND_HISTORY_TOO_LARGE")
    local body,other,extra=noteIO.splitNotes("notes,"..patch)
    local rel,data=body:match("^notes,(rel),(%x+)$")
    data=data or body:match("^notes,(%x+)$")
    local width=rel and 54 or 36
    check(not other and data and #data%width==0 and #data//width<=8192,"BAD_VALUES")
    local source=stamp()
    if identity=="-" then
      for i=1,#data,width do
        check(tonumber(data:sub(i+34,i+35),16)&16~=0,"STALE_CANDIDATE")
      end
    else check(identity==source,"STALE_CANDIDATE") end
    -- 'within' is the immutable, complete authority, never a field in
    -- a continuation. The low-level editor checks both old and new ends.
    local nextImage,details,_,map,guard,resolved=
      noteIO.edits(take,info,current,data,rel,nil,nil,within,extra,source)
    checks[#checks+1]=guard
    current,counts=nextImage,details
    clock=fold(fold(clock,map or "-"),string.pack("i8",resolved or 0))
  end
  for start,part in path:gmatch("()|([^|]+)") do
    local stage,pinned=part:match("^(.-)~(%x+)$")
    stage=stage or part
    if stage=="1" then
      check(round==0,"BAD_VALUES")
      variants.skipFirst=false
      current,round,parent,clock=first,1,0,chosen or 0
      checks[#checks+1]=verify
    else
      local n,base,identity,patch=stage:match("^(%d+):v(%d+)_([%w%-]+)_(.+)$")
      n=tonumber(n)
      check(n and n>math.max(round,1) and n<=scope.max_rounds and tonumber(base)==round,"BAD_VALUES")
      local ok,reason=pcall(apply,patch,identity)
      if not ok then
        if type(reason)=="table" and not pinned and not renderCopy and op=="trial" and
           not expected:find("_midi",1,true) then reason.proposal_only=true end
        error(reason,0)
      end
      parent,round=round,n
    end
    if pinned then
      -- The same single-take pinCandidate + MIDI proposal proof as the
      -- outer planner. A pure insertion also has to prove its parent.
      local hash=noteIO.fnv(fold(5381,string.pack("i8I8",clock,#current)),current)
      check(string.format("%016x",noteIO.fnv(hash,path:sub(1,start+#stage)))==pinned,"PLAN_CHANGED")
      image=pinned
    end
  end
  check((proposing and round>0) or (variants.page and round==0 and path==root),"BAD_VALUES")
  result.from_round=parent
  local function checkTiming()
    for _,guard in ipairs(checks) do guard() end
  end
  variants.recheck=function()
    if round==0 then verify() else checkTiming() end
    unchanged()
  end
  if variants.page then
    if round>0 then
      image=expected:match("_midi(%x+)$")
      check(image and #image==16,"PLAN_CHANGED")
    end
    variants.read=function() return page(take,info,current,window,round,parent,stamp()) end
  elseif renderCopy and current==raw then
    renderCopy.verifyTakes=variants.recheck
  elseif round>1 then
    differences(raw,current,counts)
    counts.event_summary=string.format("第 %d 轮，接续第 %d 轮 · 按起音 PPQ、通道和音高与原版比对",round,parent)
    -- Address counts do not capture event order or byte encoding.
    if raw~=current and counts.notes_updated+counts.notes_inserted+counts.notes_removed==0 then
      counts.midi_bytes_changed=true
      counts.event_summary=counts.event_summary.." · 音符净计数为 0，原始 MIDI 字节已变化，可能涉及事件顺序或编码。"
    end
  end
  return current,counts,nil,timing,checkTiming,clock
end
