-- The native review dispatcher keeps these private images with their keys.
-- Use only bytes already compared by the transaction, never a new sample
-- taken after closing its undo block. No handle survives the Action.
local function receiptImage(applied,steps,satisfiedNotes,satisfiedEnvelopes,journal,restored)
  local pieces,left={},224*1024
  local function keep(s,original)
    local bytes
    if s.x and s.action then
      local x,t=s.x,s.x.row
      local target=table.concat({t.lane,t.fx_ref or t.track_ref,t.param_ref or "-",t.start_ms,t.end_ms},",")
      local state=original and x.state or x.observed
      local guid=state:match("\nEGUID ([^\n]+)") or ""
      local active=state:find("\nACT 1",1,true) and "1" or "0"
      bytes=string.pack("<Bs1s2s2s2s2s4",s.operation,s.action,target,guid,tostring(x.mode),active,
                        table.concat(original and x.inside or x.current))
    elseif s.noteBounds then
      local raw=original and s.raw or s.expected
      if #raw>left then return end
      bytes=string.pack("<Bs1s2s2s2s2s4",s.operation,"item.edit_notes",s.itemId,s.takeGuid,
                        original and s.before.item_version or s.post,s.noteBounds,raw)
    end
    if bytes and #bytes<=left then
      pieces[#pieces+1],left=bytes,left-#bytes
    end
  end
  if applied then
    for _,s in ipairs(steps) do keep(s,false) end
    for _,s in ipairs(satisfiedNotes) do keep(s,true) end
    for _,s in ipairs(satisfiedEnvelopes) do keep(s,true) end
  else
    for _,i in ipairs(restored) do keep(journal[i],true) end
  end
  if #pieces>0 then
    local hex={}
    for b=0,255 do hex[string.char(b)]=string.format("%02x",b) end
    return (table.concat(pieces):gsub(".",hex))
  end
end

if op=="recheck" then
  return (function()
    local wanted,offset,limit,version=tonumber(a[4]),tonumber(a[5]),tonumber(a[6]),a[7]
    requireThat(wanted and offset and limit and limit<=64 and a[8] and #a[8]<=448*1024 and not a[9],"BAD_QUERY")
    local function guard(bytes)
      requireThat(not bytes or bytes<=4*1024*1024,"RECHECK_BUDGET")
      requireThat(r.time_precise()-result.sampled_at_host_seconds<.3,"RECHECK_BUDGET")
    end
    -- Pair endpoints only when channel, pitch and onset are unambiguous.
    -- Changes to a note's address are removal + insertion, never a guessed move.
    local function notes(raw)
      local rows,open,other={},{},{}
      local at,pos=0,1
      while pos<=#raw do
        local delta,flags,msg,nextPos=string.unpack("i4Bs4",raw,pos)
        at,pos=at+delta,nextPos
        local status,p,v=msg:byte(1,3)
        if status and status>=128 and status<160 then
          requireThat(#msg==3 and p<128 and v<128 and math.abs(at)<=0xffffffff,"MIDI_UNAVAILABLE")
          local lane=(status&15)*128+p
          local n=open[lane]
          if status>=144 and v>0 then
            requireThat(not n,"AMBIGUOUS_NOTE")
            n={start_ppq=at,channel=(status&15)+1,pitch=p,velocity=v,muted=flags&2~=0,selected=flags&1~=0,
               onset_flags=flags}
            open[lane],rows[#rows+1]=n,n
          else
            requireThat(n and at>n.start_ppq,"AMBIGUOUS_NOTE")
            n.end_ppq,n.release_velocity,open[lane]=at,v,nil
            n.release_flags,n.release_as_note_on=flags,status>=144
          end
        else
          other[#other+1]=string.pack("<i8Bs4",at,flags,msg)
        end
      end
      requireThat(not next(open),"AMBIGUOUS_NOTE")
      local function before(x,y)
        if x.start_ppq~=y.start_ppq then return x.start_ppq<y.start_ppq end
        if x.channel~=y.channel then return x.channel<y.channel end
        return x.pitch<y.pitch
      end
      table.sort(rows,before)
      return rows,table.concat(other),before
    end
    -- Equal addresses are compared in order. An insertion near the start of
    -- a long lane should not turn every later point into a difference.
    local function merge(old,now,before,same,emit)
      local i,j=1,1
      while i<=#old or j<=#now do
        local x,y=old[i],now[j]
        if not y or x and before(x,y) then emit(x,nil);i=i+1
        elseif not x or before(y,x) then emit(nil,y);j=j+1
        else
          if not same(x,y) then emit(x,y) end
          i,j=i+1,j+1
        end
      end
    end
    local function compare(index,kind,target,guid,mode,extra,raw)
      guard()
      local info={operation_index=index,op=kind,difference_count=0}
      local expand=index==wanted
      if expand then info.differences=array() end
      local function difference(field,x,y,present)
        local n=info.difference_count
        info.difference_count=n+1
        if expand and n>=offset and n<offset+limit then
          if present then
            if x then x=present(x) end
            if y then y=present(y) end
          end
          info.differences[#info.differences+1]={field=field,receipt=x,current=y}
        end
      end
      local stamp
      if kind=="item.edit_notes" then
        local it=findItem(target,guard)
        local row=itemInfo(it,false,guard)
        local take=r.GetActiveTake(it)
        requireThat(take and row.kind=="midi","NOT_MIDI")
        local current,snapshot,takeGuid,_,_,bounds=noteIO.capture(take,row,false,guard)
        requireThat(guid==takeGuid and r.CountTakes(it)==1,"STALE_TAKE")
        requireThat(extra==bounds,"SOURCE_BOUNDS_CHANGED")
        requireThat(#current<=1024*1024,"RECHECK_BUDGET")
        info.item_ref,info.note_snapshot,info.note_count=target,snapshot,row.note_count
        stamp="i"..snapshot:sub(2)
        if raw~=current then
          local old,other,before=notes(raw)
          local now,events=notes(current)
          requireThat(#now==row.note_count,"MIDI_UNAVAILABLE")
          merge(old,now,before,function(x,y)
            return x.end_ppq==y.end_ppq and x.velocity==y.velocity and x.muted==y.muted and
              x.onset_flags==y.onset_flags and x.release_velocity==y.release_velocity and
              x.release_flags==y.release_flags and x.release_as_note_on==y.release_as_note_on
          end,function(x,y) difference("note",x,y) end)
          if events~=other then difference("other_midi_events") end
          if info.difference_count==0 then difference("event_order_or_flags") end
        elseif mode~=row.item_version then
          difference("item_version",mode,row.item_version)
        end
        requireThat(r.GetActiveTake(it)==take and itemRef(it)==target and itemVersion(it)==row.item_version,
                    "SNAPSHOT_CHANGED")
        local after,_,identity,_,_,span=noteIO.capture(take,row,false,guard)
        requireThat(identity==guid and span==bounds and after==current,"SNAPSHOT_CHANGED")
      else
        local x=envIO.resolve(target)
        local t=x.row
        requireThat(guid==(x.state:match("\nEGUID ([^\n]+)") or "") and tonumber(mode)==x.mode,
                    "ENVELOPE_CHANGED")
        requireThat(t.automation_items==0,"AUTOMATION_ITEMS_PRESENT")
        local _,n=envIO.points(x,0,0)
        local now=table.concat(x.inside)
        local width=string.packsize("ddBdb")
        info.target={lane=t.lane,track_ref=t.track_ref,fx_ref=t.fx_ref,param_ref=t.param_ref,
                     start_ms=t.start_ms,end_ms=t.end_ms,unit=t.unit}
        info.point_count,info.receipt_point_count=n,#raw//width
        if (extra=="1")~=t.active then difference("active",extra=="1",t.active) end
        if expand then
          stamp="i"..string.format("%016x",fold(fold(fold(5381,target),x.state),now))
        end
        if raw~=now then
          local old={}
          for i=1,#raw,width do old[#old+1]=raw:sub(i,i+width-1) end
          local function present(bytes)
            local time,v,shape,b,sel=string.unpack("ddBdb",bytes)
            local point=envIO.present(x,time,v,shape,b)
            point.selected=sel==1
            return point
          end
          merge(old,x.inside,function(a,b) return string.unpack("d",a)<string.unpack("d",b) end,
            function(a,b) return a==b end,function(a,b) difference("point",a,b,present) end)
        end
        -- Project revisions can remain unchanged across a script edit.
        -- A changed source during this inspection cannot yield a match.
        guard()
        local after=envIO.resolve(target)
        requireThat(after.env==x.env and after.mode==x.mode and after.state==x.state,"SNAPSHOT_CHANGED")
        envIO.points(after,0,0)
        requireThat(table.concat(after.inside)==now,"SNAPSHOT_CHANGED")
      end
      if expand then
        requireThat((offset==0 and version=="-") or (version==stamp and offset>0 and offset<info.difference_count),
                    "STALE_CURSOR")
        if offset+limit<info.difference_count then
          info.next_offset,info.page_version=offset+limit,stamp
        end
      end
      guard()
      info.state=info.difference_count==0 and "match" or "different"
      return info
    end
    local bytes={}
    for b=0,255 do bytes[string.format("%02x",b)]=string.char(b) end
    local data=(a[8]:gsub("..",bytes))
    result.tracks,result.checks=nil,array()
    local pos=1
    while pos<=#data do
      local index,kind,target,guid,mode,extra,raw,nextPos=string.unpack("<Bs1s2s2s2s2s4",data,pos)
      local ok,row=pcall(compare,index,kind,target,guid,mode,extra,raw)
      if not ok then
        row={operation_index=index,op=kind,state="unknown",reason=type(row)=="table" and row.error or "READ_FAILED"}
      end
      result.checks[#result.checks+1]=row
      pos=nextPos
    end
    requireThat(r.EnumProjects(-1,"")==proj and "r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
    return result
  end)()
end
