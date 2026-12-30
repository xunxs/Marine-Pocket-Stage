-- Read only. A displayed number or an enumeration index is never an identity.
local markerIO=(function()
  local check=requireThat
  local function supported()
    return type(rawget(r,"GetRegionOrMarker"))=="function"
      and type(rawget(r,"GetRegionOrMarkerInfo_Value"))=="function"
      and type(rawget(r,"GetSetRegionOrMarkerInfo_String"))=="function"
  end
  local function flag(x,field)
    local value=r.GetRegionOrMarkerInfo_Value(proj,x,field)
    check(value==0 or value==1,"MARKER_STATE_UNAVAILABLE")
    return value==1
  end
  local function text(x,field)
    local ok,s=r.GetSetRegionOrMarkerInfo_String(proj,x,field,"",false)
    check(ok and type(s)=="string","MARKER_UNAVAILABLE")
    return s
  end
  local function identity(x)
    local guid=text(x,"GUID")
    if guid:match("^{........%-....%-....%-....%-............}$") then
      guid=guid:sub(2,-2):gsub("%-","")
    end
    check(#guid==32 and guid:match("^%x+$") and guid:find("[^0]"),"MARKER_STATE_UNAVAILABLE")
    return guid:lower()
  end
  local function facts(x,region,i)
    local number,start,finish,name,color
    if x then
      local get=r.GetRegionOrMarkerInfo_Value
      number,start=get(proj,x,"I_NUMBER"),get(proj,x,"D_STARTPOS")
      if region then finish=get(proj,x,"D_ENDPOS") end
      name=text(x,"P_NAME")
      if i~=nil then color=get(proj,x,"I_CUSTOMCOLOR") end
    else
      local ok
      ok,region,start,finish,name,number,color=r.EnumProjectMarkers3(proj,i)
      check(ok and ok>0 and type(region)=="boolean" and type(name)=="string","MARKER_UNAVAILABLE")
    end
    number=math.tointeger(number)
    check(number and utf8.len(name) and type(start)=="number" and math.abs(start*1000)<math.huge
      and (not region or (type(finish)=="number" and finish>=start and finish*1000<math.huge)),"MARKER_UNAVAILABLE")
    return region,number,start,region and finish or 0,name,math.tointeger(color) or 0
  end
  -- A writer can have advanced the edit counter itself. It must still scan
  -- the original tab in one uninterrupted revision, within the same budget.
  local function scan(native,visit,duringWrite)
    local started=r.time_precise()
    check(r.EnumProjects(-1,"")==proj,"SNAPSHOT_CHANGED")
    local current="r"..r.GetProjectStateChangeCount(proj)
    check(duringWrite==true or current==revision,"SNAPSHOT_CHANGED")
    local n=r.CountProjectMarkers(proj)
    check(math.tointeger(n) and n>=0,"MARKER_UNAVAILABLE")
    for i=0,n-1 do
      if i%64==0 then check(r.time_precise()-started<.25,"MARKER_UNAVAILABLE") end
      local x=native and r.GetRegionOrMarker(proj,i,"")
      check(not native or x,"MARKER_STATE_UNAVAILABLE")
      visit(x,i)
    end
    check(r.EnumProjects(-1,"")==proj and r.CountProjectMarkers(proj)==n
      and "r"..r.GetProjectStateChangeCount(proj)==current,"SNAPSHOT_CHANGED")
    check(r.time_precise()-started<.25,"MARKER_UNAVAILABLE")
  end
  local function digest(hash,data)
    for i=1,#data do hash=(hash~data:byte(i))*0x100000001b3 end
    return hash
  end
  -- The copy is reopened from RPP. Bind times at nanosecond precision, as
  -- for tempo maps, and bind the unredacted name even when label() hides it.
  local function reference(region,guid,mode,number,start,finish,name)
    local prefix=(region and "rg_" or "mk_")..key.."_"..guid.."_"..mode.."_"
    local value=string.format("%s%d|%.9f|%.9f|",prefix,number,start,finish)..name
    return prefix..string.format("%016x",digest(0xcbf29ce484222325,value))
  end
  local function page(id,offset,limit,out,hash)
    local selected=id=="selected" or id=="selected,visible"
    local visible=id=="visible" or id=="selected,visible"
    check(id=="-" or selected or visible,"BAD_QUERY")
    local native=supported()
    check(native or id=="-","MARKER_STATE_UNAVAILABLE")
    local seen,total,bytes={},0,256 -- reserve the page header
    hash=fold(hash,key)
    scan(native,function(x,i)
      local region,guid,chosen,hidden,shown
      if x then
        region,guid=flag(x,"B_ISREGION"),identity(x)
        local object=(region and "r" or "m")..guid
        check(not seen[object],"MARKER_STATE_UNAVAILABLE")
        seen[object]=true
        chosen,hidden,shown=flag(x,"B_UISEL"),flag(x,"B_HIDDEN"),flag(x,"B_VISIBLE")
        if (selected and not chosen) or (visible and not shown) then return end
      end
      local kind,number,start,finish,name,color=facts(x,region,i)
      local flags=(chosen and 1 or 0)+(hidden and 2 or 0)+(shown and 4 or 0)
      hash=digest(hash,string.pack("B j d d j B s1 s4",kind and 1 or 0,number,start,finish,
                                    color,flags,guid or "",name))
      if total>=offset and #out<limit then
        local row={number=number,name=label(name),kind=kind and "region" or "marker",
          start_ms=start*1000,end_ms=kind and finish*1000 or nil,selected=chosen,hidden=hidden,visible=shown}
        if guid then
          row[row.kind.."_ref"]=reference(kind,guid,selected and "s" or "e",number,start,finish,name)
        end
        if color&0x1000000~=0 and rawget(r,"ColorFromNative") then
          row.color_rgb=string.format("%02X%02X%02X",r.ColorFromNative(color&0xffffff))
        end
        bytes=bytes+#encode(row)+1
        check(bytes<=replyLimit,"RESULT_TOO_LARGE")
        out[#out+1]=row
      end
      total=total+1
    end)
    return total,hash
  end
  -- e = explicit, s = a particular selected member, u = the only selected
  -- region. A renderer receives a frozen reference, never a fresh selection.
  local function resolve(id,duringWrite)
    check(type(id)=="string","BAD_QUERY")
    local direct=id=="selected"
    local project,guid,mode,stamp
    if direct then
      check(not renderCopy,"BAD_QUERY")
      mode="u"
    else
      project,guid,mode,stamp=id:match("^rg_([a-f0-9]+)_([a-f0-9]+)_([esu])_([a-f0-9]+)$")
      check(project==key and #guid==32 and #stamp==16,"STALE_REGION")
    end
    check(supported(),"MARKER_STATE_UNAVAILABLE")
    local unique=mode=="u" and not renderCopy
    local found,chosen,seen=nil,0,{}
    scan(true,function(x)
      if not flag(x,"B_ISREGION") then return end
      local object=identity(x)
      if not unique and object~=guid then return end
      check(not seen[object],"AMBIGUOUS_REGION")
      seen[object]=true
      if unique then
        if not flag(x,"B_UISEL") then return end
        chosen=chosen+1
      end
      if not direct and object~=guid then return end
      if mode=="s" and not renderCopy then check(flag(x,"B_UISEL"),"REGION_SELECTION_CHANGED") end
      local _,number,start,finish,name=facts(x,true)
      local token=reference(true,object,mode,number,start,finish,name)
      check(direct or token==id,"REGION_CHANGED")
      check(start<finish,"MARKER_UNAVAILABLE")
      found={region_ref=token,name=label(name),number=number,start_seconds=start,end_seconds=finish}
    end,duringWrite)
    if direct then
      check(chosen>0,"NO_SELECTED_REGION")
      check(chosen==1,"AMBIGUOUS_REGION")
    elseif unique then check(chosen==1 and found,"REGION_SELECTION_CHANGED") end
    check(found,"STALE_REGION")
    return found
  end
  return {supported=supported,page=page,resolve=resolve,reference=reference}
end)()
