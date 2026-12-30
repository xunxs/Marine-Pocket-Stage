-- Native area geometry shared by the deck and the two headless Actions.
-- No item reads, writes, transport changes or handles retained across calls.
local readAreas,readAreaTrack
do
  local failure={}
  local function check(ok,reason,state,total)
    if not ok then error({tag=failure,state=state or "unavailable",reason=reason,total=total},0) end
    return ok
  end
  local function protected(fn,...)
    local ok,data=pcall(fn,...)
    if ok then return data end
    if type(data)=="table" and data.tag==failure then
      return {state=data.state,reason=data.reason,total=data.total,rows={}}
    end
    return {state="unavailable",reason="read",rows={}}
  end
  local function integer(v)
    return type(v)=="number" and math.tointeger(v)
  end
  local function finite(v)
    return type(v)=="number" and math.abs(v*1000.0)<math.huge
  end
  local function text(t,field)
    local ok,v=r.GetSetMediaTrackInfo_String(t,field,"",false)
    check(ok==true and type(v)=="string","track_string")
    return v
  end
  local modes={[0]="normal","free","fixed"}
  local function membership(t,folder,parent)
    local low,high=rawget(r,"GetSetTrackGroupMembership"),rawget(r,"GetSetTrackGroupMembershipHigh")
    local toggle=rawget(r,"GetToggleCommandState")
    if not low or not high or not toggle then return "unknown" end
    for _,name in ipairs({"MEDIA_EDIT_LEAD","MEDIA_EDIT_FOLLOW"}) do
      local a,b=integer(low(t,name,0,0)),integer(high(t,name,0,0))
      check(a and b,"group")
      if a~=0 or b~=0 then return "member" end
    end
    -- A group can also be implicit. Do not expand the scope to its peers.
    -- The selected-track option can engage as soon as selection changes.
    for _,id in ipairs({42580,42581,43725,43734}) do
      local enabled=toggle(id)
      if enabled==-1 then return "unknown" end
      check(enabled==0 or enabled==1,"group")
      if enabled==1 and (id==42580 or id==42581 or parent or id==43725 and folder) then return "automatic" end
    end
    return "none"
  end
  local function metadata(proj,t,guid,i)
    local v={track=t,guid=guid,number=i}
    if i==0 then
      v.name,v.master,v.track_mode,v.reason="MASTER",true,"normal","master"
    else
      check(integer(r.GetMediaTrackInfo_Value(t,"IP_TRACKNUMBER"))==i,"track_number")
      local name=text(t,"P_NAME")
      check(utf8.len(name),"name")
      v.name=name~="" and name or ("TR "..i)
      local function field(k)
        return check(integer(r.GetMediaTrackInfo_Value(t,k)),"track_mode")
      end
      v.track_mode=check(modes[field("I_FREEMODE")],"track_mode","unsupported")
      local collapse=field("C_LANESCOLLAPSED")
      check(collapse>=0 and collapse<=2,"lanes")
      if v.track_mode=="fixed" or collapse~=0 then
        v.track_mode,v.lane_count,v.lane_collapse="fixed",field("I_NUMFIXEDLANES"),collapse
        check(v.lane_count>=1,"lanes")
      end
      v.folder=field("I_FOLDERDEPTH")>0
      if v.folder then
        v.folder_compact=field("I_FOLDERCOMPACT")
        check(v.folder_compact>=0 and v.folder_compact<=2,"folder")
      end
      local parent=r.GetParentTrack(t)
      if parent then
        check(r.ValidatePtr2(proj,parent,"MediaTrack*") and parent~=t,"parent")
        v.parent_guid=check(pointId(r.GetTrackGUID(parent)),"parent")
        v.parent_compact=check(integer(r.GetMediaTrackInfo_Value(parent,"I_FOLDERCOMPACT")),"parent")
        check(v.parent_compact>=0 and v.parent_compact<=2,"parent")
      end
      v.media_group=membership(t,v.folder,parent)
      if v.track_mode~="normal" then v.reason=v.track_mode
      elseif v.folder then v.reason="folder"
      elseif v.media_group=="unknown" then v.reason="group_unknown"
      elseif v.media_group~="none" then v.reason="media_group" end
    end
    v.editable=not v.reason
    return v
  end
  -- A complete EXT tuple has two, three or five fields. Never silently
  -- interpret malformed trailing fields as an ordinary full-height span.
  local function decimal(s)
    check(#s<=40 and (s:match("^%-?%d+$") or s:match("^%-?%d*%.%d+$")),"razor_format")
    local v=tonumber(s)
    check(finite(v),"razor_format")
    return v+0.0
  end
  local function add(rows,track,a,b,env,top,bottom)
    check(finite(a) and finite(b) and a<b and top>=0 and bottom<=1 and top<bottom,"bounds")
    check(#rows<128,"rows","limit")
    local row={}
    for k,v in pairs(track) do row[k]=v end
    row.start_seconds,row.end_seconds=a,b
    row.kind,row.envelope_guid=env and "envelope" or "media",env
    row.top,row.bottom=top,bottom
    if env then row.reason="envelope"
    elseif top~=0 or bottom~=1 then row.reason="vertical" end
    row.editable=not row.reason
    rows[#rows+1]=row
  end
  local function parse(rows,track,ext,raw)
    if ext=="" then return end
    local start=#rows
    for part in (ext..","):gmatch("([^,]*),") do
      local v={}
      for field in part:gmatch("%S+") do
        check(#v<5,"razor_format")
        v[#v+1]=field
      end
      check(#v==2 or #v==3 or #v==5,"razor_format")
      local env
      if v[3] and v[3]~='""' then
        env=check(pointId(v[3]:match('^"(.*)"$')),"envelope_guid")
      end
      add(rows,track,decimal(v[1]),decimal(v[2]),env,
          v[4] and decimal(v[4]) or 0,v[5] and decimal(v[5]) or 1)
    end
    -- The legacy view has no vertical coordinates. Only ordinary tracks
    -- have a one-to-one projection. Never infer a missing EXT row from it.
    if track.track_mode=="normal" then
      local nextField=raw:gmatch("%S+")
      for j=start+1,#rows do
        local a,b,e=nextField(),nextField(),nextField()
        local row=rows[j]
        check(e and decimal(a)==row.start_seconds and decimal(b)==row.end_seconds
          and (e=='""' and not row.envelope_guid
            or row.envelope_guid and pointId(e:match('^"(.*)"$'))==row.envelope_guid),"razor_mismatch")
      end
      check(not nextField(),"razor_mismatch")
    end
  end
  local function razor(t)
    local ext=text(t,"P_RAZOREDITS_EXT")
    local raw=text(t,"P_RAZOREDITS")
    check((raw=="")==(ext==""),"razor_mismatch")
    return ext,raw
  end
  local function single(proj,t)
    local current=r.EnumProjects(-1,"")
    check(current and (proj==0 or proj==current),"project")
    check(t and r.ValidatePtr2(proj,t,"MediaTrack*"),"track")
    local i=integer(r.GetMediaTrackInfo_Value(t,"IP_TRACKNUMBER"))
    if t==r.GetMasterTrack(proj) then i=0
    else check(i and i>=1 and r.GetTrack(proj,i-1)==t,"track") end
    local track=metadata(proj,t,check(pointId(r.GetTrackGUID(t)),"track_guid"),i)
    local rows={}
    local ext,raw=razor(t)
    check(#ext+#raw<=65536,"razor_bytes","limit")
    parse(rows,track,ext,raw)
    check(current==r.EnumProjects(-1,"") and r.ValidatePtr2(proj,t,"MediaTrack*")
      and pointId(r.GetTrackGUID(t))==track.guid,"changed")
    track.raw,track.ext,track.rows=raw,ext,rows
    track.state,track.total=#rows>0 and "ok" or "none",#rows
    return track
  end
  function readAreaTrack(proj,t)
    return protected(single,proj,t)
  end

  -- The renderer can take over the track selection to isolate one output.
  -- Only after verification may it supply the original set of track GUIDs.
  local function scan(proj,source,guard,original)
    check(source=="r" or source=="s","source","unsupported")
    local selection=source=="s"
    local started=r.time_precise()
    local current=r.EnumProjects(-1,"")
    check(current and (proj==0 or proj==current),"project")
    local version=r.GetProjectStateChangeCount(proj)
    local n=integer(r.CountTracks(proj))
    check(n and n>=0,"tracks")
    check(n<=4096,"tracks","limit")
    local function budget()
      check(r.time_precise()-started<.125,"time","limit")
      if guard then check(guard()~=false,"time","limit") end
    end
    local first,last,total,masterSelected
    if selection then
      check(rawget(r,"GetSet_LoopTimeRange2") and rawget(r,"IsTrackSelected")
        and rawget(r,"CountSelectedTracks2"),"selection_api","unsupported")
      first,last=r.GetSet_LoopTimeRange2(proj,false,false,0,0,false)
      check(finite(first) and finite(last) and last>=first,"time_selection")
      if original then
        total=0
        for _,value in pairs(original) do
          check(value==true,"selection")
          total=total+1
        end
      else total=integer(r.CountSelectedTracks2(proj,true)) end
      check(total and total>=0 and total<=n+1,"selection")
    else
      check(rawget(r,"GetSetMediaTrackInfo_String"),"razor_api","unsupported")
    end
    local master=check(r.GetMasterTrack(proj),"master_track")
    local rows,seen,selected,bytes={},{},0,0
    for i=0,n do
      if i%32==0 then budget() end
      local t=i==0 and master or r.GetTrack(proj,i-1)
      check(t and r.ValidatePtr2(proj,t,"MediaTrack*"),"track")
      local guid=check(pointId(r.GetTrackGUID(t)),"track_guid")
      local id=guid:lower()
      check(not seen[id],"duplicate_track")
      seen[id]=true
      if selection then
        local chosen
        if original then chosen=original[i==0 and "master" or guid]==true
        else chosen=r.IsTrackSelected(t) end
        check(type(chosen)=="boolean","selection")
        if i==0 then
          masterSelected=chosen
          local ordinary=total-(chosen and 1 or 0)
          check(ordinary>=0 and ordinary<=n,"selection")
          check(first==last or ordinary<=128,"rows","limit",ordinary)
        end
        if chosen then
          selected=selected+1
          if i>0 and first<last then
            budget()
            add(rows,metadata(proj,t,guid,i),first,last,nil,0,1)
          end
        end
      else
        local ext,raw=razor(t)
        bytes=bytes+#ext+#raw
        check(bytes<=65536,"razor_bytes","limit")
        if ext~="" then
          budget()
          parse(rows,metadata(proj,t,guid,i),ext,raw)
        end
      end
    end
    if selection then
      check(selected==total,"selection")
      local a,b=r.GetSet_LoopTimeRange2(proj,false,false,0,0,false)
      check(a==first and b==last,"changed")
    end
    -- Bind the entire source and then the individual member. No edit counter,
    -- item count, track names or handles enter the saved geometric identity.
    local parts={source,masterSelected and "1" or "0"}
    for _,row in ipairs(rows) do
      parts[#parts+1]=string.pack("<c32i4dddds1s1s1i4i4s1i4i4",row.guid,row.number,
        row.start_seconds,row.end_seconds,row.top,row.bottom,row.envelope_guid or "",
        row.track_mode,row.media_group or "",row.lane_count or 0,row.lane_collapse or 0,
        row.parent_guid or "",row.parent_compact or -1,row.folder_compact or -1)
    end
    local scope=stamp(table.concat(parts))
    for i,row in ipairs(rows) do row.stamp=stamp(scope..string.pack("<I4",i)) end
    budget()
    check(current==r.EnumProjects(-1,"") and r.CountTracks(proj)==n
      and r.GetProjectStateChangeCount(proj)==version,"changed")
    if selection and masterSelected and total==1 and first<last then
      return {state="unsupported",reason="master",master_selected=true,rows={}}
    end
    return {state=#rows>0 and "ok" or "none",rows=rows,total=#rows,master_selected=masterSelected}
  end
  function readAreas(proj,source,guard,original)
    return protected(scan,proj,source,guard,original)
  end
end
