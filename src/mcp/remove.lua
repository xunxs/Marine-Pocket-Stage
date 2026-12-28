-- Removal has the same review, proof and native undo boundary as creation.
-- A homogeneous batch avoids hidden cascades (e.g. a track and its own FX).
local function planRemoval(spec)
  check(not scope and not renderCopy and r.GetPlayState()==0,"STOP_REQUIRED")
  local kind,id,tail=spec:match("^d,(%a+),([%w_]+)(.*)$")
  check(kind,"BAD_QUERY")
  if not seen.removal then
    for j=first,#a do
      check(a[j]:match("^d,(%a+),")==kind,"SEPARATE_DELETE_BATCH")
    end
    seen.removal=true
    notes[#notes+1]="删除操作 · 共 "..(#a-first+1).." 项 · 可在 REAPER 中一次撤销，不删除磁盘文件。"
    result.unchanged=array()
  end
  local function unique(k)
    check(not seen[k],"DUPLICATE_OPERATION")
    seen[k]=true
  end
  local function stamp(o)
    if o.stamped then return end
    local ok,s=r.GetTrackStateChunk(o.t,"",false)
    check(ok and #s>0 and #s<=4*1024*1024,"SNAPSHOT_UNAVAILABLE")
    s=s:gsub("\n%s*SEL [^\n]*",""):gsub("\n%s*LASTSEL [^\n]*","")
    depend(string.format("%016x",fold(5381,s)))
    o.stamped=true
  end
  local o,row,detail,erase
  if kind=="region" then
    local num,ms=tonumber(id),unpackValue(tail:match("^,(%x+)$"))
    check(num and num>=0 and num%1==0,"BAD_QUERY")
    unique("region:"..num)
    local function locate()
      local found
      for j=0,r.CountProjectMarkers(proj)-1 do
        local ok,isRegion,s,e,name,index,color=r.EnumProjectMarkers3(proj,j)
        check(ok>0,"MARKER_UNAVAILABLE")
        if isRegion and index==num then
          check(not found,"AMBIGUOUS_REGION")
          check(safe(name) and math.abs(s*1000-ms)<.00001,"REGION_CHANGED")
          found={op="region.delete",number=num,start_ms=s*1000,end_ms=e*1000,name=name,color=color}
        end
      end
      return found
    end
    row=locate()
    check(row,"STALE_REGION")
    depend(row.name);depend(row.start_ms);depend(row.end_ms);depend(row.color)
    detail=string.format("区域 #%d %s · %.3f 至 %.3f 秒",num,encode(row.name),ms/1000,row.end_ms/1000)
    erase=function()
      local current=locate()
      check(current and current.name==row.name and current.end_ms==row.end_ms,"REGION_CHANGED")
      return r.DeleteProjectMarker(proj,num,true) and not locate() and row
    end
  elseif kind=="item" then
    unique(id)
    local it=findItem(id)
    row=itemInfo(it)
    check(row.item_version==tail:match("^,(%x+)$"),"ITEM_CHANGED")
    check(not row.locked and r.CountTakes(it)==1 and r.GetMediaItemInfo_Value(it,"I_GROUPID")==0,
          "PROTECTED_ITEM")
    check(safe(row.name),"UNSAFE_ITEM_NAME")
    o=target(row.track_ref)
    row.op="item.delete"
    depend(id);depend(row.item_version)
    detail=string.format("片段 %s · %.3f 秒 · %s",encode(row.name),row.start_ms/1000,caption(o))
    erase=function()
      check(r.ValidatePtr2(proj,it,"MediaItem*") and itemRef(it)==id and itemVersion(it)==row.item_version,
            "ITEM_CHANGED")
      return r.DeleteTrackMediaItem(o.t,it) and not r.ValidatePtr2(proj,it,"MediaItem*") and row
    end
  elseif kind=="fx" and tail=="" then
    unique(id)
    o=target(id:match("^(t_%x+_%x+)_fx_%x+$"))
    local n=resolveFx(o.t,id)
    check(n.parent.idx==-1 and not n.kids and n.kind=="fx" and safe(n.sampleTitle or n.name),"PROTECTED_FX")
    stamp(o)
    row={op="fx.delete",fx_ref=id,name=n.name,track_ref=o.id}
    detail="插件 "..encode(n.name).." 及其自动化 · "..caption(o)
    local function locate()
      for j=0,r.TrackFX_GetCount(o.t)-1 do
        if r.TrackFX_GetFXGUID(o.t,j)==n.id then return j end
      end
    end
    erase=function()
      local index=locate()
      return index and r.TrackFX_Delete(o.t,index) and not locate() and row
    end
  elseif kind=="track" and tail=="" then
    unique(id)
    o=target(id)
    local t=o.t
    check(not r.GetParentTrack(t) and number(t,"I_FOLDERDEPTH")==0,"FOLDER_TRACK_PROTECTED")
    stamp(o)
    row={op="track.delete",track_ref=id,name=o.display,items=r.CountTrackMediaItems(t),
         fx=r.TrackFX_GetCount(t),sends=r.GetTrackNumSends(t,0),receives=r.GetTrackNumSends(t,-1)}
    check(r.GetTrackNumSends(t,1)==0 and r.TrackFX_GetRecCount(t)==0 and number(t,"I_RECARM")==0,
          "PROTECTED_TRACK")
    for j=0,row.items-1 do
      local it=r.GetTrackMediaItem(t,j)
      check(r.GetMediaItemInfo_Value(it,"C_LOCK")&1==0 and r.GetMediaItemInfo_Value(it,"I_GROUPID")==0,
            "PROTECTED_ITEM")
    end
    -- REAPER stores outgoing sends in the receiving track's state.
    for j=0,row.sends-1 do
      local dest=r.GetTrackSendInfo_Value(t,0,j,"P_DESTTRACK")
      check(dest and r.ValidatePtr2(proj,dest,"MediaTrack*"),"ROUTE_UNAVAILABLE")
      stamp(target(ref(dest)))
    end
    detail=string.format("轨道 %s 及全部内容 · %d 片段 / %d FX / %d 发送 / %d 接收",
                         caption(o),row.items,row.fx,row.sends,row.receives)
    erase=function()
      local before=r.CountTracks(proj)
      r.DeleteTrack(t)
      o.removed=not r.ValidatePtr2(proj,t,"MediaTrack*")
      return o.removed and r.CountTracks(proj)==before-1 and row
    end
  elseif kind=="send" then
    local did,a,b=tail:match("^,([%w_]+),(%d+),(%d+)$")
    a,b=tonumber(a),tonumber(b)
    check(a and a<=127 and b<=127 and a%2==1 and b%2==1,"BAD_QUERY")
    unique(id..":"..did..":"..a..":"..b)
    o=target(id)
    local dst=target(did)
    stamp(dst)
    -- Re-resolve after every erase. Only the returned row counts against
    -- the reply budget, never the internal scans or read-back checks.
    local function locate()
      local index
      for j=0,r.GetTrackNumSends(o.t,0)-1 do
        local peer=r.GetTrackSendInfo_Value(o.t,0,j,"P_DESTTRACK")
        check(peer,"ROUTE_UNAVAILABLE")
        if peer==dst.t then
          local from,n,to,m=reader.channels(r.GetTrackSendInfo_Value(o.t,0,j,"I_SRCCHAN"),
                                            r.GetTrackSendInfo_Value(o.t,0,j,"I_DSTCHAN"))
          if from==a and to==b then
            check(not index and n==2 and m==2,"AMBIGUOUS_SEND")
            index=j
          end
        end
      end
      return index
    end
    local idx=locate()
    check(idx,"STALE_SEND")
    local send=route(o.t,0,idx)
    row={op="routing.remove_send",source_ref=id,destination_ref=did,send=send}
    detail=string.format("发送 %s %s → %s %s · %s%s",caption(o),reader.pairName(a-1),
      caption(dst),reader.pairName(b-1),send.mode,send.midi_enabled and " 含 MIDI" or "")
    erase=function()
      local index=locate()
      return index and r.RemoveTrackSend(o.t,0,index) and not locate() and row
    end
  else check(false,"BAD_QUERY") end
  add("remove",row,"删除"..detail,{dst=o,erase=erase})
end
