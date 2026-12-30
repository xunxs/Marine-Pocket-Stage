-- Project-scoped references to native geometry. The shared reader returns
-- host handles and native IDs. Only the explicit projection below crosses IPC.
local areaIO=(function()
  local spent=0
  local function check(ok)
    requireThat(ok,"AREA_UNAVAILABLE")
    return ok
  end
  local function finite(v)
    return type(v)=="number" and math.abs(v)<math.huge
  end
  local function position(row,prefix,time)
    local qn=r.TimeMap2_timeToQN(proj,time)
    local beat,bar,n,_,d=r.TimeMap2_timeToBeats(proj,time)
    if not n or not d then n,d=r.TimeMap_GetTimeSigAtTime(proj,time) end
    check(finite(qn) and finite(beat) and finite(bar) and math.tointeger(bar)
      and finite(n) and math.tointeger(n) and n>0 and finite(d) and math.tointeger(d) and d>0)
    row[prefix.."_seconds"],row[prefix.."_ms"],row[prefix.."_qn"]=time,time*1000.0,qn
    row[prefix.."_bar"],row[prefix.."_beat"],row[prefix.."_meter"]=bar+1,beat+1,string.format("%d/%d",n,d)
  end
  local prefix="t_"..key:sub(1,12).."_"
  local function project(source,x)
    local t=x.track
    check(t and r.ValidatePtr2(proj,t,"MediaTrack*"))
    local tr=prefix..x.guid
    if x.master then
      check(r.GetMasterTrack(proj)==t and not x.editable)
      tr="master"
    else
      check(r.GetTrack(proj,x.number-1)==t and ref(t)==tr)
    end
    local row={area_ref="az_"..key.."_"..source.."_"..x.guid.."_"..x.stamp,
      track_ref=tr,name=safe(x.name) and x.name or "[hidden]",number=x.number,master=x.master,
      kind=x.kind,envelope_guid=x.envelope_guid,editable=x.editable,reason=x.reason,top=x.top,bottom=x.bottom,
      track_mode=x.track_mode,lane_count=x.lane_count,lane_collapse=x.lane_collapse,
      folder=x.folder,folder_compact=x.folder_compact,media_group=x.media_group,
      parent_ref=x.parent_guid and prefix..x.parent_guid,parent_compact=x.parent_compact}
    position(row,"start",x.start_seconds)
    position(row,"end",x.end_seconds)
    check(row.start_qn<row.end_qn)
    return row
  end

  -- Time overlap is half-open. It says nothing about audible content,
  -- vertical lanes or permission to edit these items. Visit each track once.
  local function intersections(byTrack,itemRef,guard)
    local remaining=16384
    for t,rows in pairs(byTrack) do
      local total=r.CountTrackMediaItems(t)
      check(finite(total) and math.tointeger(total) and total>=0)
      remaining=remaining-total
      requireThat(remaining>=0,"AREA_ITEMS_LIMIT")
      local seen={}
      for i=0,total-1 do
        if i%32==0 then requireThat(guard(),"AREA_TIME_LIMIT") end
        local it=r.GetTrackMediaItem(t,i)
        check(it and r.ValidatePtr2(proj,it,"MediaItem*") and r.GetMediaItemTrack(it)==t)
        local a,len=r.GetMediaItemInfo_Value(it,"D_POSITION"),r.GetMediaItemInfo_Value(it,"D_LENGTH")
        check(finite(a) and finite(len) and len>=0)
        local b=a+len
        check(finite(b) and b>=a)
        local id=itemRef(it)
        local guid=id:match("^"..rows[1].track_ref.."_i_(%x+)$")
        check(guid and #guid==32 and guid:find("[^0]") and not seen[guid:lower()])
        seen[guid:lower()]=true
        for _,row in ipairs(rows) do
          if a<b and a<row.end_seconds and b>row.start_seconds then
            row.item_count=row.item_count+1
            if row.item_count<=4 then row.item_refs[row.item_count]=id
            else row.item_refs_truncated=true end
          end
        end
      end
      check(r.CountTrackMediaItems(t)==total)
    end
  end

  local function empty(state,reason,total,master)
    return {state=state,reason=reason,total=total,master_selected=master,rows=array()}
  end
  local function originalSelection()
    if type(renderCopy)~="table" or renderCopy.areaSelection==nil then return end
    check(type(renderCopy.areaSelection)=="table")
    local selected={}
    for id,v in pairs(renderCopy.areaSelection) do
      local guid=id=="master" and id or id:match("^"..prefix.."(%x+)$")
      check(v==true and guid and (guid=="master" or #guid==32))
      selected[guid]=true
    end
    return selected
  end
  local function sample(source,guard,itemRef,duringWrite)
    check(#key==32 and key:match("^[a-f0-9]+$"))
    requireThat(r.EnumProjects(-1,"")==proj,"STALE_AREA")
    local current="r"..r.GetProjectStateChangeCount(proj)
    requireThat(duringWrite==true or current==revision,"STALE_AREA")
    local original=source=="s" and originalSelection() or nil
    local snapshot=reader.readAreas(proj,source,guard,original)
    local out=empty(snapshot.state,snapshot.reason,snapshot.total,snapshot.master_selected)
    if out.state~="ok" and out.state~="none" then return out end
    local found,byTrack={},{}
    for i,x in ipairs(snapshot.rows) do
      local row=project(source,x)
      out.rows[i]=row
      check(not found[row.area_ref])
      found[row.area_ref]={row=row,track=x.track}
      if itemRef and row.kind=="media" and not row.master then
        local rows=byTrack[x.track] or {}
        byTrack[x.track]=rows
        rows[#rows+1]=row
        row.item_count,row.item_refs,row.item_refs_truncated=0,array(),false
        if row.track_mode~="normal" or row.top~=0 or row.bottom~=1 then row.item_scope="track_time" end
      end
    end
    if itemRef then intersections(byTrack,itemRef,guard) end
    -- A host can move a different block or deselect a track without a new
    -- revision. Check every member after the projections and item walk.
    local again=reader.readAreas(proj,source,guard,original)
    if again.state~="ok" and again.state~="none" then
      return empty(again.state,again.reason,again.total,again.master_selected)
    end
    requireThat(again.total==snapshot.total and again.master_selected==snapshot.master_selected,"STALE_AREA")
    for i,x in ipairs(again.rows) do
      local old=snapshot.rows[i]
      requireThat(x.track==old.track and x.stamp==old.stamp and x.guid==old.guid,"STALE_AREA")
    end
    requireThat(r.EnumProjects(-1,"")==proj and "r"..r.GetProjectStateChangeCount(proj)==current,"STALE_AREA")
    return out,found
  end
  -- Only time spent on areas counts against this Action's cumulative budget.
  -- The guard never depends on a previous Action or retains a snapshot.
  local function readSource(source,itemRef,duringWrite)
    local started=r.time_precise()
    local function guard()
      local elapsed=r.time_precise()-started
      return elapsed>=0 and elapsed<.125 and spent+elapsed<.300
    end
    if not guard() then return empty("limit","time") end
    local ok,out,found=pcall(sample,source,guard,itemRef,duringWrite)
    local enough=guard()
    spent=spent+r.time_precise()-started
    if not enough then return empty("limit","time") end
    if ok then return out,found end
    local reason=type(out)=="table" and out.error
    if reason=="AREA_ITEMS_LIMIT" then return empty("limit","items") end
    if reason=="AREA_TIME_LIMIT" then return empty("limit","time") end
    return empty("unavailable",reason=="STALE_AREA" and "changed" or "read")
  end
  local function read(itemRef)
    local razor=readSource("r",itemRef)
    local selection=readSource("s",itemRef)
    return {razor=razor,selection=selection}
  end
  local function resolveAll(tokens,duringWrite)
    local need,result,selected={},{},nil
    for _,token in ipairs(tokens) do
      requireThat(type(token)=="string","STALE_AREA")
      local project,source,guid,stamp=token:match("^az_([a-f0-9]+)_([rs])_(%x+)_([a-f0-9]+)$")
      requireThat(project==key and #guid==32 and #stamp==16,"STALE_AREA")
      need[source]=true
    end
    for _,source in ipairs({"r","s"}) do
      if need[source] then
        local out,found=readSource(source,nil,duringWrite)
        requireThat(out.reason~="changed" and out.reason~="master","STALE_AREA")
        check(found)
        if source=="s" then
          selected={}
          if out.master_selected then selected.master=true end
          for _,row in ipairs(out.rows) do selected[row.track_ref]=true end
        end
        for _,token in ipairs(tokens) do
          if found[token] then result[token]=found[token] end
        end
      end
    end
    for _,token in ipairs(tokens) do requireThat(result[token],"STALE_AREA") end
    return result,selected
  end
  local function resolve(token,duringWrite)
    requireThat(type(token)=="string","STALE_AREA")
    local match=resolveAll({token},duringWrite)[token]
    return match.row,match.track
  end
  return {read=read,resolve=resolve,resolveAll=resolveAll}
end)()
