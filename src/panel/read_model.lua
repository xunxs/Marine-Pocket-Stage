-- Read-only REAPER helpers. Built into both the deck and the optional query Action.
-- No gfx, project writes, service state, or module-level host access.
local r=reaper
local floor=math.floor
local function get_tr_num(tr, key, def)
  if not tr or not reaper.GetMediaTrackInfo_Value then return def end
  local ok, v = pcall(reaper.GetMediaTrackInfo_Value, tr, key)
  if ok and v ~= nil then return v end
  return def
end

local function guidOf(t) return t and r.GetTrackGUID and r.GetTrackGUID(t) or nil end
local function channelOffset(v)
  if type(v)~="number" or v~=v or v<0 or v~=floor(v) then return 0 end
  v=floor(v%1024)
  if v>=2 then return v end
  return 0
end
local function sendOffset(tr,cat,idx,key)
  if not r.GetTrackSendInfo_Value then return 0 end
  local ok,v=pcall(r.GetTrackSendInfo_Value,tr,cat,idx,key)
  if not ok then return 0 end
  return channelOffset(v)
end
local function pairName(off) return (off+1).."/"..(off+2) end

local function guid(tr) return guidOf(tr) or "" end
local function name(tr)
  if not tr then return "" end
  local _,s=r.GetSetMediaTrackInfo_String(tr,"P_NAME","",false)
  return s~="" and s or ("TR "..floor(get_tr_num(tr,"IP_TRACKNUMBER",0)))
end
local function sendSide(tr,kind,idx)
  if kind~=0 and kind~=-1 then return 0 end
  local off=sendOffset(tr,kind,idx,"I_DSTCHAN")
  if off>=2 then return off end
  return sendOffset(tr,kind,idx,"I_SRCCHAN")
end

local function modeName(mode)
  if mode==0 then return "POST" end
  if mode==3 then return "PRE" end
  if mode==1 then return "PRE-FX" end
  if mode==2 then return "POST-FX" end
  if mode==8 then return "PRE-RCV" end
  return "MODE "..tostring(mode)
end
-- Used by both the panel and the non-writing preview. The panel translates
-- these findings into its existing notices. No action or UI state is needed.
local WRITE_MODES={[2]=true,[3]=true,[4]=true}
local function routeWriteBlocked(tr,number)
  if (r.GetPlayState()&4)~=0 then return "RECORDING" end
  if r.GetGlobalAutomationOverride then
    local g=r.GetGlobalAutomationOverride()
    if WRITE_MODES[g] then return "AUTOMATION WRITE" end
    if g>=0 then return nil end
  end
  if tr and WRITE_MODES[(number or get_tr_num)(tr,"I_AUTOMODE",0)] then return "AUTOMATION WRITE" end
  return nil
end

local function requiredChannels(current,dstChan)
  local n=math.max(current,dstChan+2)
  return n+n%2
end

-- Find a path back to the proposed source, including enabled parent sends.
-- Record predecessors so a headless caller can explain the exact cycle.
local function feedbackPath(src,dst,number,graph)
  local queue,prev={dst},{[dst]=false}
  local head=1
  local function visit(t,d)
    if d and prev[d]==nil then
      prev[d]=t
      queue[#queue+1]=d
    end
  end
  while head<=#queue do
    local t=queue[head]
    head=head+1
    if t==src then
      local path={}
      while t do path[#path+1]=t; t=prev[t] end
      local cycle={src}
      for i=#path,1,-1 do cycle[#cycle+1]=path[i] end
      return cycle
    end
    local virtual=graph and graph.virtual[t]
    if graph and graph.edges[t] then
      for _,d in ipairs(graph.edges[t]) do visit(t,d) end
    end
    for j=0,(virtual and 0 or r.GetTrackNumSends(t,0))-1 do
      local d=r.GetTrackSendInfo_Value(t,0,j,"P_DESTTRACK")
      if not d and number then error({error="ROUTE_UNAVAILABLE"},0) end
      visit(t,d)
    end
    if not virtual and r.GetParentTrack then
      local main=graph and graph.main and graph.main[t]
      if main==nil then main=(number or get_tr_num)(t,"B_MAINSEND",0) end
      if main>0 then visit(t,r.GetParentTrack(t)) end
    end
  end
end

-- UI uses the compact pair label. The query API also needs exact widths,
-- disabled audio and mono destinations. Preserve encoded flags separately.
local function channels(src,dst)
  if src<0 then return 0,0,0,0 end
  local width=src>>10
  width=width==0 and 2 or width==1 and 1 or 2*width
  return (src&1023)+1,width,(dst&1023)+1,(dst&1024)~=0 and 1 or width
end

-- A new connection may already use the channels we just enabled.
local function canShrink(t,limit)
  for cat=-1,1 do
    for i=0,r.GetTrackNumSends(t,cat)-1 do
      local a=r.GetTrackSendInfo_Value(t,cat,i,"I_SRCCHAN")
      local b=r.GetTrackSendInfo_Value(t,cat,i,"I_DSTCHAN")
      if type(a)~="number" or type(b)~="number" or not math.tointeger(a) or not math.tointeger(b) then return false end
      local src,n,dst,m=channels(a,b)
      if (cat==-1 and dst+m-1 or src+n-1)>limit then return false end
    end
  end
  return true
end

-- A matching mapping needs a closer look before a preview can call it a no-op.
-- Return the first match and its count, never a track chosen by name.
local function sendError(src,dst,opts)
  if not src or not dst then return "TRACK NOT FOUND" end
  if src==dst then return "SAME TRACK" end
  if not r.GetTrackNumSends or not r.GetTrackSendInfo_Value then return "ROUTING WRITE UNAVAILABLE" end
  opts=opts or {}
  local first,count=nil,0
  local to,from=opts.dstChan or 0,opts.srcChan or 0
  local virtual=opts.graph and opts.graph.virtual[src]
  for i=0,(virtual and 0 or r.GetTrackNumSends(src,0))-1 do
    local peer=r.GetTrackSendInfo_Value(src,0,i,"P_DESTTRACK")
    if not peer and opts.number then error({error="ROUTE_UNAVAILABLE"},0) end
    if peer==dst then
      local a=r.GetTrackSendInfo_Value(src,0,i,"I_SRCCHAN")
      local b=r.GetTrackSendInfo_Value(src,0,i,"I_DSTCHAN")
      if opts.number and (type(a)~="number" or type(b)~="number") then
        error({error="ROUTE_UNAVAILABLE"},0)
      end
      local match
      if opts.exactStereo then
        -- Only the in-place level editor specifies both widths. A panel
        -- pair label also groups mono, disabled and offset sends.
        if not math.tointeger(a) or not math.tointeger(b) or a < -1 or b<0 or b>=2048 or (b&1023)>=128 then
          error({error="ROUTE_UNAVAILABLE"},0)
        end
        local s,n,d,m=channels(a,b)
        if s+n-1>128 or d+m-1>128 then error({error="ROUTE_UNAVAILABLE"},0) end
        match=s==from+1 and n==2 and d==to+1 and m==2
      else
        match=channelOffset(a)==from and channelOffset(b)==to
      end
      if match then
        first,count=first or i,count+1
      end
    end
  end
  local cycle=(not first or opts.number) and feedbackPath(src,dst,opts.number,opts.graph)
  if cycle then return "FEEDBACK BLOCKED",cycle end
  if first then
    return (opts.sidechain or to>=2 or from>=2) and "SIDECHAIN EXISTS" or "SEND EXISTS",first,count
  end
end

local R={prefix="MPS Rack - ",branch="MPS Chain - ",file="MarinePocketStage/RackOutput_v1.jsfx"}
local function get(t,i,k)
  local ok,v=r.TrackFX_GetNamedConfigParm(t,i,k)
  if ok then return v end
  return nil
end

-- The Rack and headless callers both require a round trip through the
-- plug-in's parameter identifier. Never bind by display label alone.
local function fxBinding(t,n,k)
  if k<0 or k>=r.TrackFX_GetNumParams(t,n.idx) then return end
  local ok,key=r.TrackFX_GetParamIdent(t,n.idx,k,"")
  local _,name=r.TrackFX_GetParamName(t,n.idx,k,"")
  if not ok or not key or key=="" or r.TrackFX_GetParamFromIdent(t,n.idx,key)~=k
    or not name or name=="" then return end
  return {id=n.id,key=key,name=name,fx=n.ident,lo=0,hi=1}
end

local function fxParamSafe(t,n,k,editingEnvelope)
  local base="param."..k.."."
  local env=r.GetFXEnvelope(t,n.idx,k,false)
  -- REAPER sets mod.active on a plain FX envelope too. Only the dedicated
  -- point editor can operate there, with every actual modulation source off.
  return (editingEnvelope or not env)
     and (get(t,n.idx,base.."mod.active")~="1" or (editingEnvelope and env
          and get(t,n.idx,base.."lfo.active")=="0" and get(t,n.idx,base.."acs.active")=="0"))
     and get(t,n.idx,base.."plink.active")~="1"
     and (n.parent.idx==-1 or not get(t,n.parent.idx,"container_map.get."..n.idx.."."..k))
end

-- Render preflight uses the same order and ancestors as the Rack. Only
-- tracks needed for later control lookup retain a budgeted tree as well.
local function readFx(s,limit,consume)
  local t=s.tr
  local stream=consume and not limit
  local root={idx=-1,id="",name="",path="",kids={},base=0x2000000,step=1}
  s.tree,s.nodes,s.order=root,{},{}
  local function visit(parent,level)
    local raw
    if parent==root then raw=r.TrackFX_GetCount(t) else raw=get(t,parent.idx,"container_count") end
    local n=tonumber(raw)
    if consume and (parent==root or raw~=nil or parent.ident=="__builtin_container") and (not n or n<0 or n%1~=0) then
      error({error="SNAPSHOT_CHANGED"},0)
    end
    -- Report the actual width, including zero, before streaming the children.
    if consume and parent~=root then consume(parent,n) end
    if not n then return end
    assert(level<48 and n<8192,"FX hierarchy too large")
    parent.kids={}
    for j=1,n do
      if limit and #s.order>=limit then error({error="RESULT_TOO_LARGE"},0) end
      local i=parent==root and j-1 or tonumber(get(t,parent.idx,"container_item."..(j-1)))
      if consume and (not i or i<0 or i%1~=0) then error({error="SNAPSHOT_CHANGED"},0) end
      assert(i,"FX hierarchy changed")
      local id=r.TrackFX_GetFXGUID(t,i)
      assert(id and id~="","FX identity unavailable")
      local key=stream and id:gsub("[{}%-]","") or id
      if s.nodes[key] then
        if consume then error({error="AMBIGUOUS_FX"},0) end
        error("FX identity unavailable")
      end
      local _,title=r.TrackFX_GetFXName(t,i,"")
      local alias=get(t,i,"renamed_name") or ""
      local name=alias~="" and alias or title or "FX"
      local kind=alias:sub(1,#R.prefix)==R.prefix and "rack" or
                 alias:sub(1,#R.branch)==R.branch and "chain" or "fx"
      if kind=="rack" then name=name:sub(#R.prefix+1)
      elseif kind=="chain" then name=name:sub(#R.branch+1)
      else name=name:gsub("^[%w]+:%s*",""):gsub("%s+%([^()]+%)$","") end
      local ident=get(t,i,"fx_ident") or ""
      if ident:gsub("\\","/"):sub(-#R.file)==R.file then kind="trim" end
      local base=parent.base+j*parent.step
      -- A missing mode is not evidence of serial routing for a render.
      local parallel=tonumber(get(t,i,"parallel"))
      if not consume then parallel=parallel or 0 end
      local node={idx=i,id=id,pos=j,parent=parent,name=name,kind=kind,alias=alias,title=title or name,ident=ident,
        path=stream and "" or (parent.path=="" and name or parent.path.." / "..name),base=base,step=parent.step*(n+1),
        parallel=parallel}
      if stream then
        s.nodes[key]=true
      else
        parent.kids[j]=node;s.nodes[id]=node;s.order[#s.order+1]=node
      end
      visit(node,level+1)
      if not node.kids and (kind=="rack" or kind=="chain") then node.kind="fx" end
      if kind=="chain" and node.kids then
        local last=node.kids[#node.kids]
        if last and last.kind=="trim" then node.trim=last end
      end
    end
    if consume and parent~=root and tonumber(get(t,parent.idx,"container_count"))~=n then
      error({error="SNAPSHOT_CHANGED"},0)
    end
  end
  visit(root,1)
  if stream then return end
  s.version=r.GetProjectStateChangeCount(0)
  s.nextCheck=r.time_precise()+.35
  return root
end

-- A point contains identities only. Both Lua states resolve it against the
-- current project on use. Native binds the short-lived payload to that tab.
-- No host index, name or path is carried between the two states.
local function pointCheck(ok,state)
  if not ok then error({point=state or "stale"},0) end
end
local function pointId(raw)
  if type(raw)~="string" then return end
  if raw:sub(1,1)=="{" and raw:sub(-1)=="}" then raw=raw:sub(2,-2) end
  if raw:match("^........%-....%-....%-....%-............$") then raw=raw:gsub("%-","") end
  if #raw==32 and raw:match("^%x+$") and raw:find("[^0]") then return raw end
end
local function stamp(s)
  local h=0xcbf29ce484222325
  for i=1,#s do h=(h~s:byte(i))*0x100000001b3 end
  return string.format("%016x",h)
end
--@@AREA_READ@@

-- A Razor edit has no persistent GUID. Resolve the track *and* the
-- geometry witness, including the other areas in this source. Neither
-- moving a Razor edge nor changing a time selection has to bump revision.
local function pointArea(proj,s,row,check)
  local mode,id=s.mode,s.areaStamp
  pointCheck((mode=="r" or mode=="s") and type(id)=="string" and #id==16 and id:match("^[0-9a-f]+$"))
  pointCheck(readAreas,"unavailable")
  local areas=readAreas(proj,mode,check)
  check()
  pointCheck(areas.state=="ok" or areas.state=="none",areas.state=="unsupported" and "unsupported" or "unavailable")
  for _,v in ipairs(areas.rows) do
    if v.stamp==id and v.guid==row.tokens[1] then
      pointCheck(v.track==row.tr)
      pointCheck(v.editable and v.kind=="media" and v.track_mode=="normal","unsupported")
      pointCheck(not row.area,"ambiguous")
      row.area={mode=mode,stamp=id,a=v.start_seconds,b=v.end_seconds}
    end
  end
  pointCheck(row.area)
  return mode.." "..id
end

local function markIdentity(proj,index)
  if not rawget(r,"GetRegionOrMarker") or not rawget(r,"GetSetRegionOrMarkerInfo_String") then return end
  local x=r.GetRegionOrMarker(proj,index,"")
  if not x then return end
  local ok,id=r.GetSetRegionOrMarkerInfo_String(proj,x,"GUID","",false)
  id=ok and pointId(id)
  if id then return id:lower(),x end
end
local function markGuid(proj,index)
  local ok,id=pcall(markIdentity,proj,index)
  if ok then return id end
end
local function pointMark(proj,s,row,check)
  local region=s.kind=="region"
  local mark=s.mark
  local id=s.markId or mark and mark.guid
  local mode=s.mode or "e"
  pointCheck(mode=="e" or mode=="s" or region and mode=="u")
  pointCheck(id and pointId(id)==id,"unavailable")
  local total=r.CountProjectMarkers(proj)
  local selected=0
  local info=r.GetRegionOrMarkerInfo_Value
  local function facts(x,index,expected)
    local ok,label=r.GetSetRegionOrMarkerInfo_String(proj,x,"P_NAME","",false)
    local n=math.tointeger(info(proj,x,"I_NUMBER"))
    local a=info(proj,x,"D_STARTPOS")
    local b=region and info(proj,x,"D_ENDPOS") or a
    pointCheck(n and ok and type(label)=="string" and utf8.len(label) and b>=a
      and math.abs(a*1000)<math.huge and math.abs(b*1000)<math.huge,"unavailable")
    pointCheck(not expected or expected.a==a and expected.b==b and expected.label==label and expected.num==n)
    return {guid=id,index=index,num=n,a=a,b=b,label=label,
      text=label~="" and label or (region and "REGION " or "M")..n}
  end
  for i=0,total-1 do
    if i%64==0 then check() end
    local guid,x=markIdentity(proj,i)
    pointCheck(guid,"unavailable")
    local flag=info(proj,x,"B_ISREGION")
    pointCheck(flag==0 or flag==1,"unavailable")
    if (flag==1)==region then
      if mode~="e" then
        local chosen=info(proj,x,"B_UISEL")
        pointCheck(chosen==0 or chosen==1,"unavailable")
        if chosen==1 then selected=selected+1 elseif guid==id then pointCheck(false) end
      end
      if guid==id then
        pointCheck(not row.mark,"ambiguous")
        row.mark=facts(x,i,mark)
      end
    end
  end
  local v=row.mark
  pointCheck(v and total==r.CountProjectMarkers(proj))
  local guid,x=markIdentity(proj,v.index)
  pointCheck(guid==id and info(proj,x,"B_ISREGION")==(region and 1 or 0))
  pointCheck(mode~="u" or selected==1)
  pointCheck(mode=="e" or info(proj,x,"B_UISEL")==1)
  facts(x,v.index,v)
  return id.." "..stamp(string.pack("jdd",v.num,v.a,v.b)..v.label)..(mode=="e" and "" or " "..mode)
end

local function pointNode(tr,f)
  local idx=f.parent.idx==-1 and f.pos-1 or tonumber(get(tr,f.parent.idx,"container_item."..(f.pos-1)))
  return idx==f.idx and (get(tr,idx,"fx_ident") or "")==f.ident and r.TrackFX_GetFXGUID(tr,idx)==f.id
end

-- A cheap hint for an already resolved view. A miss can be a move, so
-- the caller must return to point() before following another slot.
local function pointSlots(proj,row)
  for i,t in ipairs(row.members) do
    if r.GetTrack(proj,row.positions[i])~=t or pointId(guid(t))~=row.tokens[i] then return false end
  end
  local f=row.node
  while f and f.id~="" do
    if not pointNode(row.tr,f) then return false end
    f=f.parent
  end
  return true
end

local function pointFx(s,row,tree,check)
  local tr=row.tr
  local fx
  if tree then fx=tree(tr,check)
  else fx={tr=tr};readFx(fx,512,check) end
  local id=s.fxId or pointId(s.id)
  if not id and not s.id and s.idx then
    for _,node in ipairs(fx.order) do if node.idx==s.idx then id=pointId(node.id) end end
  end
  pointCheck(id and pointId(id)==id)
  local n
  for _,node in ipairs(fx.order) do
    local token=pointId(node.id)
    pointCheck(token,"unavailable")
    if token:lower()==id:lower() then
      pointCheck(not n,"ambiguous")
      n=node
    end
  end
  pointCheck(n and (not s.idx or n.idx==s.idx) and pointId(n.id)==id)
  row.id,row.idx,row.node,row.name=n.id,n.idx,n,n.name
  local k,paramCount
  local facts,slots={},{}
  if s.kind=="param" then
    k=math.tointeger(s.param)
    pointCheck(k and k>=0 and k<=999999999)
    pointCheck(r.TrackFX_GetOffline(tr,n.idx)==false and n.ident~="","unavailable")
    paramCount=math.tointeger(r.TrackFX_GetNumParams(tr,n.idx))
    pointCheck(paramCount and k<paramCount)
    local b=fxBinding(tr,n,k)
    pointCheck(b and (not s.paramIdent or b.key==s.paramIdent) and (not s.paramName or b.name==s.paramName))
    row.param,row.paramIdent,row.paramName=k,b.key,b.name
    facts[1]=string.pack("js4s4",paramCount,b.key,b.name)
  end
  -- Positions are for display. Moving a slot within its container follows
  -- the same GUID. Moving across a parent boundary invalidates the point.
  local f=n
  while f.id~="" do
    pointCheck(pointNode(tr,f))
    facts[#facts+1]=string.pack("s4s4",f.id,f.ident)
    table.insert(slots,1,f.pos)
    f=f.parent
  end
  if k then
    local ok,label=r.TrackFX_GetParamName(tr,n.idx,k,"")
    local found,key=r.TrackFX_GetParamIdent(tr,n.idx,k,"")
    pointCheck(ok and label==row.paramName and found and key==row.paramIdent
      and r.TrackFX_GetNumParams(tr,n.idx)==paramCount and r.TrackFX_GetOffline(tr,n.idx)==false
      and r.TrackFX_GetParamFromIdent(tr,n.idx,key)==k and r.TrackFX_GetFXGUID(tr,n.idx)==n.id)
  end
  row.slots=table.concat(slots,".")
  return pointId(n.id).." "..stamp(table.concat(facts))..(k and " "..k or "")
end

-- Sends have no GUID. Resolve the same two native envelope IDs in both
-- directions, including when REAPER reuses the slot and project revision.
local function sendIds(proj,t,cat,i)
  local get=r.GetTrackSendInfo_Value
  local function envelope(field)
    local env=get(t,cat,i,field)
    pointCheck(env and r.ValidatePtr2(proj,env,"TrackEnvelope*"),"unavailable")
    local ok,id=r.GetSetEnvelopeInfo_String(env,"GUID","",false)
    id=ok and pointId(id)
    pointCheck(id,"unavailable")
    return id
  end
  local vol,pan=envelope("P_ENV:<VOLENV"),envelope("P_ENV:<PANENV")
  pointCheck(vol~=pan)
  return vol.." "..pan
end

local function pointSend(proj,row,check)
  local src,dst,from,to=row.src,row.dst,row.from,row.to
  local function pair(k) return k and k>=1 and k<=127 and k%2==1 end
  pointCheck(src~=dst and pair(from) and pair(to),"unsupported")
  local get=r.GetTrackSendInfo_Value
  local function unique(t,cat,other,key)
    local n=r.GetTrackNumSends(t,cat)
    pointCheck(n>=0 and n<=512,"unavailable")
    local idx
    for i=0,n-1 do
      if check and i%64==0 then check() end
      local peer=get(t,cat,i,key)
      pointCheck(peer and r.ValidatePtr2(proj,peer,"MediaTrack*"),"unavailable")
      if peer==other then
        local a,b=get(t,cat,i,"I_SRCCHAN"),get(t,cat,i,"I_DSTCHAN")
        pointCheck(math.tointeger(a) and math.tointeger(b),"unavailable")
        if a==from-1 and b==to-1 then
          pointCheck(not idx,"ambiguous")
          idx=i
        end
      end
    end
    pointCheck(idx and n==r.GetTrackNumSends(t,cat))
    return idx
  end
  local function witness(t,cat,i)
    local id=sendIds(proj,t,cat,i)
    pointCheck(get(t,cat,i,"P_SRCTRACK")==src and get(t,cat,i,"P_DESTTRACK")==dst
      and get(t,cat,i,"I_SRCCHAN")==from-1 and get(t,cat,i,"I_DSTCHAN")==to-1)
    return id
  end
  row.idx=unique(src,0,dst,"P_DESTTRACK")
  row.receive=unique(dst,-1,src,"P_SRCTRACK")
  local id=witness(src,0,row.idx)
  pointCheck(id==witness(dst,-1,row.receive))
  row.witness=id
  return string.format("%d %d %s",from,to,id)
end

local function decodePoint(payload)
  pointCheck(#payload<=4096)
  local p={}
  for k in payload:gmatch("%S+") do p[#p+1]=k end
  local s={kind=p[2],ids={p[3]}}
  if s.kind=="tracks" then s.ids={table.unpack(p,3)}
  elseif s.kind=="area" then s.mode,s.areaStamp=p[4],p[5]
  elseif s.kind=="fx" or s.kind=="param" then
    s.fxId=p[4]
    if s.kind=="param" then s.param=tonumber(p[6]) end
  elseif s.kind=="send" then s.ids[2],s.from,s.to=p[4],tonumber(p[5]),tonumber(p[6])
  elseif s.kind=="marker" or s.kind=="region" then s.markId,s.mode=p[3],p[5] end
  -- Compare the entire canonical payload after resolving all witnesses.
  return s
end

local function resolvePoint(proj,input,tree)
  local payload=type(input)=="string" and input
  local s=payload and decodePoint(payload) or input
  local kind=s.kind
  local row={kind=kind}
  local start=r.time_precise()
  pointCheck(proj and proj==r.EnumProjects(-1,""))
  local version=r.GetProjectStateChangeCount(proj)
  local function check()
    pointCheck(r.time_precise()-start<.25,"unavailable")
    pointCheck(proj==r.EnumProjects(-1,"") and version==r.GetProjectStateChangeCount(proj))
  end
  local body
  if kind=="marker" or kind=="region" then
    body=pointMark(proj,s,row,check)
  else
    pointCheck(kind=="track" or kind=="tracks" or kind=="area" or kind=="fx" or kind=="param" or kind=="send","unsupported")
    local function trackId(t)
      pointCheck(t and r.ValidatePtr2(proj,t,"MediaTrack*"))
      local id=pointId(guid(t))
      pointCheck(id,"unavailable")
      return id
    end
    local ids,handles=s.ids,s.tracks or {s.tr}
    if kind=="send" then
      if not ids then
        local tr,cat,i=s.tr,s.cat,s.idx
        trackId(tr)
        pointCheck(cat==0 or cat==-1,"unsupported")
        pointCheck(i>=0 and i<r.GetTrackNumSends(tr,cat))
        local function field(k) return r.GetTrackSendInfo_Value(tr,cat,i,k) end
        handles={field("P_SRCTRACK"),field("P_DESTTRACK")}
        pointCheck(handles[cat==0 and 1 or 2]==tr and (not s.peer or handles[cat==0 and 2 or 1]==s.peer))
        row.from,row.to=field("I_SRCCHAN")+1,field("I_DSTCHAN")+1
      else row.from,row.to=s.from,s.to end
    end
    local n=#(ids or handles)
    pointCheck(n>=1 and n<=80 and (kind=="tracks" or n==(kind=="send" and 2 or 1)),"unsupported")
    local tracks,tokens,want={},{},{}
    for i=1,n do
      local id=ids and ids[i] or trackId(handles[i])
      pointCheck(id and pointId(id)==id)
      pointCheck(not want[id:lower()],"ambiguous")
      tokens[i],want[id:lower()]=id,i
    end
    local count=r.CountTracks(proj)
    local positions={}
    for i=0,count-1 do
      if i%64==0 then check() end
      local t=r.GetTrack(proj,i)
      local id=pointId(guid(t))
      pointCheck(id,"unavailable")
      local j=want[id:lower()]
      if j then
        pointCheck(not tracks[j],"ambiguous")
        tracks[j],positions[j]=t,i
      end
    end
    for i=1,n do
      pointCheck((ids or tracks[i]==handles[i]) and trackId(tracks[i])==tokens[i])
    end
    pointCheck(kind~="track" or not s.id or pointId(s.id)==tokens[1])
    body=table.concat(tokens," ")
    row.tr,row.tokens,row.members,row.positions=tracks[1],tokens,tracks,positions
    if kind=="tracks" then row.tracks=tracks
    elseif kind=="area" then body=body.." "..pointArea(proj,s,row,check)
    elseif kind=="fx" or kind=="param" then body=body.." "..pointFx(s,row,tree,check)
    elseif kind=="send" then
      row.src,row.dst=tracks[1],tracks[2]
      body=body.." "..pointSend(proj,row,check)
      pointCheck(not s.idx or s.idx==(s.cat==0 and row.idx or row.receive))
    end
    for i=1,n do
      pointCheck(r.GetTrack(proj,positions[i])==tracks[i] and trackId(tracks[i])==tokens[i])
    end
    pointCheck(count==r.CountTracks(proj))
  end
  check()
  row.payload="p1 "..kind.." "..body
  pointCheck(not payload or payload==row.payload)
  return row
end
local function point(...)
  local ok,v=pcall(resolvePoint,...)
  if ok then return v end
  if type(v)=="table" then
    if v.point then return nil,v.point end
    if v.error=="AMBIGUOUS_FX" then return nil,"ambiguous" end
    if v.error=="SNAPSHOT_CHANGED" then return nil,"stale" end
  end
  return nil,"unavailable"
end

-- Split only the envelope. Both halves still need point() in one snapshot.
local function pointParts(payload)
  if type(payload)~="string" or #payload>4096*2+6 then return end
  local i=payload:find(" with ",1,true)
  local target=i and payload:sub(1,i-1) or payload
  local reference=i and payload:sub(i+6)
  local function part(s)
    return #s<=4096 and s:sub(1,3)=="p1 " and not s:find(" with ",1,true)
  end
  if part(target) and (not reference or part(reference)) then return target,reference end
end

-- Compare resolved identities without changing the order of a HOLD list.
-- A selection qualifier or a new witness does not name another object.
local function samePoint(a,b)
  local function tracks(row) return row.kind=="track" or row.kind=="tracks" end
  if tracks(a) and tracks(b) then
    if #a.tokens~=#b.tokens then return false end
    local seen={}
    for _,id in ipairs(a.tokens) do seen[id]=true end
    for _,id in ipairs(b.tokens) do if not seen[id] then return false end end
    return true
  end
  if a.kind~=b.kind then return false end
  if a.mark then return a.mark.guid==b.mark.guid end
  if a.area then return a.tr==b.tr and a.area.a==b.area.a and a.area.b==b.area.b end
  if a.kind=="send" then
    return a.src==b.src and a.dst==b.dst and a.from==b.from and a.to==b.to
  end
  return a.tr==b.tr and a.id==b.id and a.param==b.param
end

local observePoint,pointChanges
--@@POINT_CHANGES@@

return {
  readAreas=readAreas, readAreaTrack=readAreaTrack,
  observePoint=observePoint, pointChanges=pointChanges,
  point=point, pointParts=pointParts, samePoint=samePoint,
  markGuid=markGuid, sendIds=sendIds, pointSend=pointSend,
  guid=guid, guidOf=guidOf, name=name, number=get_tr_num,
  pairName=pairName, sendOffset=sendOffset, sendSide=sendSide,
  modeName=modeName, channels=channels, canShrink=canShrink, fxSpec=R, fxGet=get, readFx=readFx,
  fxBinding=fxBinding, fxParamSafe=fxParamSafe,
  pointSlots=pointSlots,
  feedbackPath=feedbackPath,sendError=sendError, routeWriteBlocked=routeWriteBlocked, requiredChannels=requiredChannels
}
