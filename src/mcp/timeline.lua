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
local function itemVersion(it,guard)
  local ok,s=r.GetItemStateChunk(it,"",false)
  if ok and guard then guard(#s) end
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
local function itemInfo(it,timed,guard)
  local take=r.GetActiveTake(it)
  local function get(k) return r.GetMediaItemInfo_Value(it,k) end
  local start,len=get("D_POSITION"),get("D_LENGTH")
  local midi=take and r.TakeIsMIDI(take)
  local _,name
  if take then _,name=r.GetSetMediaItemTakeInfo_String(take,"P_NAME","",false) end
  local v=get("D_VOL")
  local version,chunk=itemVersion(it,guard)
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
    if timed then
      row.play_rate=r.GetMediaItemTakeInfo_Value(take,"D_PLAYRATE")
      row.source_offset_ms=r.GetMediaItemTakeInfo_Value(take,"D_STARTOFFS")*1000
      row.source_zero_seconds=r.MIDI_GetProjTimeFromPPQPos(take,0)
      row.source_zero_qn=r.MIDI_GetProjQNFromPPQPos(take,0)
      local source=r.GetMediaItemTake_Source(take)
      if source then
        local length,inQN=r.GetMediaSourceLength(source)
        if length>0 then
          if inQN then row.source_length_qn=length else row.source_length_ms=length*1000 end
        end
      end
      -- Only a single inline source can be identified by this header. The
      -- slope over one project QN below can include rate and tempo changes.
      if source and r.CountTakes(it)==1 and r.GetMediaSourceType(source,"")=="MIDI" then
        local ppq=tonumber(chunk:match("\n[ \t]*<SOURCE MIDI[ \t]*\r?\n[ \t]*HASDATA 1 (%d+) QN%s"))
        if ppq and ppq>0 then row.source_ppq_per_qn=ppq end
      end
    end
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
  return row,#chunk,controls,chunk
end
-- Channel mode (120..127), pitch bend and aftertouch are not CC lanes.
local function eachCC(take,info,visit,guard)
  local startQN=r.TimeMap2_timeToQN(proj,info.start_ms/1000)
  local ok,_,n=r.MIDI_CountEvts(take)
  requireThat(ok and n<=100000,"MIDI_UNAVAILABLE")
  for j=0,n-1 do
    if guard and j%256==0 then guard() end
    local found,selected,mute,ppq,typ,ch,cc,value=r.MIDI_GetCC(take,j)
    requireThat(found,"MIDI_UNAVAILABLE")
    if typ==176 and cc<120 then
      local original=(r.MIDI_GetProjQNFromPPQPos(take,ppq)-startQN)*960
      visit({tick=math.floor(original+.5),channel=ch+1,controller=cc,value=value,muted=mute or nil},
            j,original,ppq,selected,mute)
    end
  end
end
local noteIO=(function()
--@@NOTE_EDITS@@
end)()
-- Project context and MIDI reads share the same validated arrange identities.
-- Only a MIDI request depends on the whole selection. Never truncate it.
local function checked(id,prefix)
  requireThat(id:sub(1,#prefix)==prefix and #id==#prefix+32 and id:sub(#prefix+1):match("^%x+$"),
              "READ_UNAVAILABLE")
  return id
end
local arrange={}
function arrange.item(i)
  local it=r.GetSelectedMediaItem(proj,i)
  requireThat(it and r.ValidatePtr2(proj,it,"MediaItem*") and r.IsMediaItemSelected(it)==true,"SNAPSHOT_CHANGED")
  local t=r.GetMediaItemTrack(it)
  requireThat(t and r.ValidatePtr2(proj,t,"MediaTrack*"),"SNAPSHOT_CHANGED")
  local tr=checked(ref(t),"t_"..key:sub(1,12).."_")
  return {track_ref=tr,item_ref=checked(itemRef(it),tr.."_i_")},it
end
local function readSelectedItems()
  requireThat(r.CountSelectedMediaItems and r.GetSelectedMediaItem and r.IsMediaItemSelected
    and r.ValidatePtr2,"SELECTED_ITEMS_UNAVAILABLE")
  local n=r.CountSelectedMediaItems(proj)
  requireThat(type(n)=="number" and n>=0 and n%1==0,"SELECTED_ITEMS_UNAVAILABLE")
  requireThat(n<=16,"SELECTED_ITEMS_LIMIT")
  local refs,items=array(),{}
  for i=1,n do
    local row,it=arrange.item(i-1)
    requireThat(not items[row.item_ref],"AMBIGUOUS_ITEM")
    refs[i],items[row.item_ref]=row.item_ref,it
  end
  return {refs=refs,items=items,key=table.concat(refs,",")}
end
function arrange.read(failure)
  local ok,current=pcall(readSelectedItems)
  requireThat(ok,failure or type(current)=="table" and current.error or "SELECTED_ITEMS_UNAVAILABLE")
  return current
end
function arrange.check(previous,code)
  local current=arrange.read(code)
  requireThat(current.key==previous.key,code)
  for id,it in pairs(previous.items) do requireThat(current.items[id]==it,code) end
end
function arrange.snapshot(stamp,selection)
  return string.format("s%016x",noteIO.fnv(5381,stamp..selection.key))
end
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
if op=="timeline" and a[4]=="note_region" then
  requireThat(a[5]=="selected" and not a[6],"BAD_QUERY")
  result.region_ref=markerIO.resolve("selected").region_ref
  requireThat("r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
  return result
end
if op=="timeline" then
  local view,id,offset,limit,token=a[4],a[5],tonumber(a[6]),tonumber(a[7]),a[8]
  requireThat(offset and offset>=0 and offset%1==0 and limit and limit%1==0 and limit>=1 and limit<=128
    and token and not a[12],"BAD_QUERY")
  local timed=view:match("^timed_(.+)$")
  if timed then
    requireThat(timed=="notes" or timed=="note_refs" or timed=="cc" or timed=="pitch_bend","BAD_QUERY")
    view=timed
  end
  local selection=view=="selected_notes"
  if selection then timed=true end
  local expand=view=="note_refs" or selection
  local field=expand and "notes" or view
  local arranged
  local hash=fold(fold(5381,view),id)
  local filtered=a[9]~=nil
  local lo,hi,channel
  local phrase,lead,tail
  if filtered then
    requireThat((field=="notes" or view=="pitch_bend") and a[11],"BAD_QUERY")
    local function integer(value,max)
      if value=="-" then return nil end
      local x=tonumber(value)
      requireThat(x and x%1==0 and math.abs(x)<=max,"BAD_QUERY")
      return x
    end
    channel=integer(a[11],16)
    requireThat(not channel or channel>=1,"BAD_QUERY")
    phrase=a[9]:match("^w_([%w_]+)$")
    if phrase then
      requireThat(expand and timed,"BAD_QUERY")
      if phrase:match("^az_") then areaGuard.media(phrase) end
      lead,tail=a[10]:match("^(%d+),(%d+)$")
      lead,tail=tonumber(lead),tonumber(tail)
      requireThat(lead and lead<=86400000 and tail and tail<=86400000,"BAD_QUERY")
    else
      lo,hi=integer(a[9],9007199254740991),integer(a[10],9007199254740991)
      requireThat(lo and hi and lo<hi or not lo and not hi and channel,"BAD_QUERY")
    end
    hash=fold(hash,table.concat(a," ",9,11))
  end
  -- The focused editor can belong to another project. Resolve only editable
  -- takes, active first. Never substitute arrange selection or the last editor.
  local function editorItems()
    requireThat(r.MIDIEditor_GetActive and r.MIDIEditor_GetTake and r.MIDIEditor_EnumTakes
      and r.MIDIEditor_GetMode and r.ValidatePtr2,"MIDI_EDITOR_UNAVAILABLE")
    local editor=r.MIDIEditor_GetActive()
    requireThat(editor,"NO_ACTIVE_MIDI_EDITOR")
    local mode=r.MIDIEditor_GetMode(editor)
    requireThat(mode==0 or mode==1,"MIDI_EDITOR_UNAVAILABLE")
    local active=r.MIDIEditor_GetTake(editor)
    local targets,takes=array(),{}
    for i=0,16 do
      local take=r.MIDIEditor_EnumTakes(editor,i,true)
      if not take then break end
      requireThat(i<16,"MIDI_EDITOR_LIMIT")
      requireThat((i>0 or take==active) and r.ValidatePtr2(proj,take,"MediaItem_Take*")
        and r.TakeIsMIDI(take),"MIDI_EDITOR_UNAVAILABLE")
      local it=r.GetMediaItemTake_Item(take)
      requireThat(it and r.ValidatePtr2(proj,it,"MediaItem*") and r.GetActiveTake(it)==take
        and r.ValidatePtr2(proj,r.GetMediaItemTrack(it),"MediaTrack*"),"MIDI_EDITOR_UNAVAILABLE")
      local target=itemRef(it)
      requireThat(not takes[target],"AMBIGUOUS_ITEM")
      targets[i+1],takes[target]=target,take
    end
    requireThat(#targets>0,"MIDI_EDITOR_UNAVAILABLE")
    return editor,targets,takes
  end
  -- Selection and editor membership can change without a project revision.
  -- Walk selected indices only, including those outside the requested page.
  local function selectedIndices(take,count,guard,visit)
    requireThat(r.MIDI_EnumSelNotes and type(count)=="number" and count>=0 and count%1==0,"MIDI_UNAVAILABLE")
    local index,n,stamp=-1,0,5381
    while true do
      if n%256==0 then guard() end
      local j=r.MIDI_EnumSelNotes(take,index)
      if j==-1 then break end
      requireThat(type(j)=="number" and j%1==0 and j>index and j<count,"MIDI_UNAVAILABLE")
      if visit then visit(j) end
      index,n,stamp=j,n+1,fold(stamp,string.pack("j",j))
    end
    return string.format("%016x",stamp)
  end
  -- Project only the endpoints that will be returned. Never walk loop repeats.
  local function projectEvent(take,row)
    local p=row.start_ppq or row.ppq
    local s=r.MIDI_GetProjTimeFromPPQPos(take,p)
    row.project_seconds,row.project_qn=s,r.MIDI_GetProjQNFromPPQPos(take,p)
    if s>=0 then
      local beat,bar=r.TimeMap2_timeToBeats(proj,s)
      local n,d=r.TimeMap_GetTimeSigAtTime(proj,s)
      row.bar,row.beat,row.meter=bar+1,beat+1,n.."/"..d
    end
    if row.end_ppq then
      row.project_end_seconds=r.MIDI_GetProjTimeFromPPQPos(take,row.end_ppq)
      row.project_end_qn=r.MIDI_GetProjQNFromPPQPos(take,row.end_ppq)
    end
  end
  -- The same time predicate classifies a sustained note for reading and
  -- protects it on write. Context affects visibility, never permission.
  local function context(take,page)
    local w=noteIO.noteWindow(take,phrase..",-,-",nil,page.item)
    local first,last=w.start_ppq,w.end_ppq
    local start=w.info.start_ms or r.MIDI_GetProjTimeFromPPQPos(take,first)*1000
    local finish=w.info.end_ms or r.MIDI_GetProjTimeFromPPQPos(take,last)*1000
    local left=lead==0 and first or noteIO.boundary(take,(start-lead)/1000)
    local right=tail==0 and last or noteIO.boundary(take,(finish+tail)/1000)
    requireThat(start<finish and left<=first and last<=right and left>-math.huge and right<math.huge,"MIDI_UNAVAILABLE")
    page.note_window={start_ppq=first,end_ppq=last,start_ms=start,end_ms=finish,
      before_ms=lead,after_ms=tail,region_ref=w.info.region_ref,area_ref=w.info.area_ref}
    w.left,w.right=left,right
    return w
  end
  local function midiPage(page,target,offset,limit,guard)
    local it=findItem(target,guard)
    requireThat(not arranged or arranged.items[target]==it,"SNAPSHOT_CHANGED")
    local take=r.GetActiveTake(it)
    if guard then
      requireThat(take,"NO_ACTIVE_TAKE")
      requireThat(not arranged or r.ValidatePtr2(proj,take,"MediaItem_Take*"),"MIDI_UNAVAILABLE")
      requireThat(r.TakeIsMIDI(take),"NOT_MIDI")
    end
    local info,_,_,chunk=itemInfo(it,timed,guard)
    requireThat(info.kind=="midi","NOT_MIDI")
    if guard then
      guard()
      requireThat(#info.name<=1024,"ITEM_UNAVAILABLE")
    end
    local out,total,snapshot,recheck,source=array(),0
    -- Bind the source before a long scan. Arrange reads also retain it
    -- through projection to check for changes without a new revision.
    if guard and (not expand or arranged or selection or phrase) then
      source={noteIO.capture(take,info,false,guard)}
      if arranged and expand then source[2]=arrange.snapshot(source[2],arranged) end
      snapshot=source[2]
    end
    page.item,page[field]=info,out
    local within=phrase and context(take,page)
    if view=="cc" then
      eachCC(take,info,function(event,_,_,ppq,selected,mute)
        if total>=offset and #out<limit then
          if timed then event.ppq,event.selected,event.muted=ppq,selected,mute end
          out[#out+1]=event
        end
        total=total+1
      end,guard)
    else
      local function tick(p) return math.floor(r.MIDI_GetProjQNFromPPQPos(take,p)*960+.5)-info.start_tick end
      local function include(ppq,ch)
        if channel and channel~=ch or lo and (ppq<lo or ppq>=hi) then return nil end
        total=total+1
        return total>offset and total<=offset+limit
      end
      if view=="pitch_bend" then
        noteIO.bends(take,info,out,include,tick)
        snapshot=info.bend_snapshot
      else
        local function visit(j)
          if selection and not filtered then
            total=total+1
            if total<=offset or total>offset+limit then return end
          end
          local ok,selected,mute,s,e,ch,p,v=r.MIDI_GetNote(take,j)
          requireThat(ok,"MIDI_UNAVAILABLE")
          requireThat(not selection or selected==true,"SNAPSHOT_CHANGED")
          if within and (e<=within.left or s>=within.right) then return end
          if not filtered or include(s,ch+1) then
            local row={tick=tick(s),duration=tick(e)-tick(s),pitch=p,velocity=v,
                       channel=ch~=0 and ch+1 or nil,muted=mute or nil}
            if expand or timed then
              row.channel,row.muted,row.selected=ch+1,mute,selected
              row.start_ppq,row.end_ppq=s,e
            end
            if within then
              local relation,_,_,visible=within.classify(s,e,ch+1,p)
              row.within,row.fully_in_item=relation,visible
            end
            out[#out+1]=row
          end
        end
        local indices
        if selection then
          indices=selectedIndices(take,info.note_count,guard,visit)
        else
          local last=filtered and info.note_count or math.min(info.note_count,offset+limit)
          for j=filtered and 0 or offset,last-1 do
            if guard and j%256==0 then guard() end
            visit(j)
          end
          if not filtered then total=info.note_count end
        end
        if expand then
          source=source or {noteIO.capture(take,info,false,guard)}
          noteIO.references(take,info,out,guard,source)
          info._note_stamp=noteIO.evidence(info,chunk,source)
          snapshot=info.note_snapshot
          if selection then snapshot=snapshot..indices end
        end
        if selection or arranged or within then
          recheck=function(checkTime)
            checkTime()
            requireThat(r.ValidatePtr2(proj,it,"MediaItem*") and r.ValidatePtr2(proj,take,"MediaItem_Take*")
              and r.GetActiveTake(it)==take and itemRef(it)==target,"SNAPSHOT_CHANGED")
            if within and within.track then requireThat(r.GetMediaItemTrack(it)==within.track,"AREA_TRACK_MISMATCH") end
            if within and within.verify then within.verify() end
            local ok,current=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
            requireThat(ok and current==source[3]
              and (not selection or selectedIndices(take,info.note_count,checkTime)==indices)
              and noteIO.read(take)==source[1] and itemVersion(it)==info.item_version,"SNAPSHOT_CHANGED")
          end
        end
      end
    end
    if not snapshot and filtered and (total>limit or token~="-") then
      snapshot=select(2,noteIO.capture(take,info,false,guard))
    end
    if timed or filtered or view=="pitch_bend" then
      local qn=r.TimeMap2_timeToQN(proj,info.start_ms/1000)
      local origin=r.MIDI_GetPPQPosFromProjQN(take,qn)
      info.start_qn,info.ppq_origin,info.ppq_per_qn=qn,origin,r.MIDI_GetPPQPosFromProjQN(take,qn+1)-origin
      if timed then
        page.timing={ticks_per_qn=960,project_time_offset_seconds=r.GetProjectTimeOffset(proj,false),
                     scope="source_events",loop_repeats=info.looped and "not_enumerated" or nil}
      end
    end
    if within then
      snapshot=snapshot..string.pack("dddd",within.start_ppq,within.end_ppq,within.left,within.right)
    end
    page.total=total
    return snapshot,take,recheck
  end
  result.tracks=nil
  local list=id:sub(1,5)=="list,"
  if list or selection or id=="selected_items" then
    requireThat(field=="notes" or field=="cc","BAD_QUERY")
    local targets,editor,editable
    if list then
      local seen={}
      targets={}
      for target in id:sub(6):gmatch("[^,]+") do
        requireThat(not seen[target] and #targets<16,"BAD_TARGETS")
        targets[#targets+1],seen[target]=target,true
      end
      requireThat(#targets>0 and table.concat(targets,",")==id:sub(6),"BAD_TARGETS")
    elseif id=="selected_items" then
      requireThat(field=="notes","BAD_QUERY")
      arranged=arrange.read()
      targets=arranged.refs
      hash=fold(hash,arranged.key)
      result.selected_item_refs=targets
    elseif id=="editor" then
      local ok
      ok,editor,targets,editable=pcall(editorItems)
      requireThat(ok,type(editor)=="table" and editor.error or "MIDI_EDITOR_UNAVAILABLE")
      hash=fold(hash,table.concat(targets,","))
      result.editor_item_refs=targets
    else
      requireThat(id:match("^t_%x+_%x+_i_%x+$"),"BAD_TARGETS")
      targets={id}
    end
    local n=#targets
    local single=not list and not editor and not arranged
    -- Leave time for projection, tempo validation and encoding under the 300 ms budget.
    local function pageGuard(seconds)
      local now=r.time_precise()
      requireThat(now-result.sampled_at_host_seconds<(seconds or .28),"MIDI_PAGE_BUDGET")
      return now
    end
    -- Reserve each target's share before folding chunks or scanning raw events.
    -- A rejected large source cannot consume another target's allowance.
    local function inspect(row,target,skip)
      local start,bytes=pageGuard(.25),0
      local function guard(size)
        bytes=bytes+(size or 0)
        requireThat(bytes<=(single and 4*1024*1024 or 256*1024),"MIDI_SOURCE_TOO_LARGE")
        requireThat(pageGuard(.25)-start<(single and .25 or .05),"MIDI_ITEM_BUDGET")
      end
      local stamp,take,recheck=midiPage(row,target,skip,limit,guard)
      requireThat(not editor or editable[target]==take,"SNAPSHOT_CHANGED")
      guard()
      row.offset=math.min(skip,row.total)
      return stamp,take,recheck
    end
    -- Logical slot j*n+i holds event j of item i (both zero based). Empty
    -- slots cost nothing. Keep the original item order even halfway through a round.
    local rows,takes,stamps,checks=array(),{},{},{}
    local function failed(i,err)
      local reason=type(err)=="table" and err.error or "MIDI_UNAVAILABLE"
      requireThat(not (selection or arranged or phrase) or reason~="SNAPSHOT_CHANGED",reason)
      rows[i]={item_ref=targets[i],reason=reason}
    end
    local function project(take,event)
      pageGuard(.27)
      projectEvent(take,event)
    end
    for i,target in ipairs(targets) do
      rows[i]={}
      local ok,stamp,take,check=pcall(inspect,rows[i],target,(offset+n-i)//n)
      if ok then stamps[i],takes[i],checks[i]=stamp,take,check else failed(i,stamp) end
    end
    local used,remaining={},limit
    for j=1,limit do
      local found=false
      for k=0,n-1 do
        local i=(offset+k)%n+1
        local event=rows[i].item and rows[i][field][j]
        if event then
          found=true
          local ok,err=true
          if timed then ok,err=pcall(project,takes[i],event) end
          if ok then
            used[i],remaining=j,remaining-1
            if remaining==0 then break end
          else
            -- Release the entire failed item's share, including earlier rounds.
            remaining=remaining+j-1
            failed(i,err)
          end
        end
      end
      if remaining==0 or not found then break end
    end
    local more=false
    hash=fold(hash,revision)
    for i,row in ipairs(rows) do
      hash=fold(fold(hash,row.reason or stamps[i]),tostring(row.total))
      if row.item then
        local events=row[field]
        for j=#events,(used[i] or 0)+1,-1 do events[j]=nil end
        if row.offset+#events<row.total then more=true end
      end
    end
    if more or token~="-" then hash=fold(hash,tempoIO.read(pageGuard)) end
    if selection or arranged or phrase then
      areaGuard.verify()
      for i,row in ipairs(rows) do
        if row.item then checks[i](pageGuard) end
      end
      if arranged then arrange.check(arranged,"SNAPSHOT_CHANGED") end
      if editor then
        local ok,current,refs,takes=pcall(editorItems)
        requireThat(ok and current==editor and #refs==n,"SNAPSHOT_CHANGED")
        for i,target in ipairs(targets) do
          requireThat(refs[i]==target and takes[target]==editable[target],"SNAPSHOT_CHANGED")
        end
      end
      pageGuard()
    end
    requireThat(r.EnumProjects(-1,"")==proj and "r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
    local tag="i"..string.format("%016x",hash)
    requireThat(token==tag or (offset==0 and token=="-"),"STALE_CURSOR")
    result.results,result.page_version=rows,tag
    return result
  end
  local out,total=array(),0
  local areaPageCheck
  result[field]=out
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
  elseif field=="notes" or field=="cc" or view=="pitch_bend" then
    local function budget()
      requireThat(r.time_precise()-result.sampled_at_host_seconds<.28,"MIDI_PAGE_BUDGET")
    end
    local snapshot,take,verify=midiPage(result,id,offset,limit,phrase and budget or nil)
    out,total=result[field],result.total
    if timed then for _,row in ipairs(out) do projectEvent(take,row) end end
    if verify then
      if areaGuard.rows then areaPageCheck=function() areaGuard.verify();verify(budget);budget() end
      else verify(budget);budget() end
    end
    if snapshot then hash=fold(hash,snapshot) end
  elseif view=="tempo" and id=="-" then
    local version,points,initial=tempoIO.read()
    hash=fold(hash,version)
    result.tempo_version,result.initial=version,initial
    total=#points
    for j=offset+1,math.min(total,offset+limit) do out[#out+1]=points[j] end
  elseif view=="markers" then
    total,hash=markerIO.page(id,offset,limit,out,hash)
  else requireThat(false,"BAD_QUERY") end
  if result.item and (total>limit or token~="-") then
    hash=fold(fold(hash,result.item.item_version),tempoIO.read())
  end
  if areaPageCheck then areaPageCheck() end
  local tag="i"..string.format("%016x",hash)
  requireThat(token==tag or (offset==0 and token=="-"),"STALE_CURSOR")
  requireThat(offset<=total,"BAD_OFFSET")
  requireThat("r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
  result.total=total
  if offset+#out<total then result.next_offset=offset+#out;result.page_version=tag end
  return result
end
