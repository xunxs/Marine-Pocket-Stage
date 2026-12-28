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

return {
  guid=guid, guidOf=guidOf, name=name, number=get_tr_num,
  pairName=pairName, sendOffset=sendOffset, sendSide=sendSide,
  modeName=modeName, channels=channels, canShrink=canShrink, fxSpec=R, fxGet=get, readFx=readFx,
  fxBinding=fxBinding, fxParamSafe=fxParamSafe,
  feedbackPath=feedbackPath,sendError=sendError, routeWriteBlocked=routeWriteBlocked, requiredChannels=requiredChannels
}
