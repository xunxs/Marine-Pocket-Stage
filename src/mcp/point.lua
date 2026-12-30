-- Model -> deck takes the same explicit references as the existing tools.
-- Deck -> model gets no free text from the panel. Rebuild even the labels
-- from the host and expose them only on an explicit context read.
local offer=op=="point"
local unavailable={state="unavailable"}
local unsupported={state="unsupported"}
local stale={state="stale"}
if renderCopy or type(deckBridge)~="function" then return unavailable end
local prefix="t_"..key:sub(1,12).."_"
local function input(first,last)
  local kind,id,extra=a[first],a[first+1],a[first+2]
  local n=last-first
  local s={kind=kind,ids={}}
  local function track(ref)
    local token=ref:match("^"..prefix.."(%x+)$")
    if token and #token==32 then
      s.ids[#s.ids+1]=token
      return true
    end
  end
  requireThat(n>=1,"BAD_QUERY")
  if kind=="track" or kind=="tracks" then
    requireThat(n<=(kind=="track" and 1 or 80),"BAD_QUERY")
    for i=first+1,last do if not track(a[i]) then return end end
  elseif kind=="fx" or kind=="param" then
    requireThat(n==(kind=="fx" and 1 or 2),"BAD_QUERY")
    local tr,token=id:match("^(t_%x+_%x+)_fx_(%x+)$")
    if not token or #token~=32 or not track(tr) then return end
    s.fxId=token
    if kind=="param" then
      local k,hash=extra:match("^k(%d+)_([a-f0-9]+)$")
      if not k or #k>9 or #hash~=16 then return end
      s.param,s.paramRef=tonumber(k),extra
    end
  elseif kind=="send" then
    local from,to=a[first+3],a[first+4]
    requireThat(n==4 and from:match("^[1-9]%d?%d?$") and to:match("^[1-9]%d?%d?$"),"BAD_QUERY")
    if not track(id) or not track(extra) then return end
    s.from,s.to=tonumber(from),tonumber(to)
  elseif kind=="area" then
    requireThat(n==1,"BAD_QUERY")
    local mode,token,stamp=id:match("^az_"..key.."_([rs])_(%x+)_([a-f0-9]+)$")
    if not mode or #token~=32 or #stamp~=16 then return end
    s.mode,s.ids[1],s.areaStamp=mode,token,stamp
  elseif kind=="marker" or kind=="region" then
    requireThat(n==1,"BAD_QUERY")
    local tag=kind=="region" and "rg_" or "mk_"
    s.markId,s.mode=id:match("^"..tag..key.."_([a-f0-9]+)_([esu])_[a-f0-9]+$")
    if not s.markId or kind=="marker" and s.mode=="u" then return end
    s.markRef=id
  else requireThat(false,"BAD_QUERY") end
  return s
end
local function resolve(target)
  local obj,state=reader.point(proj,target,fxTree)
  if not obj then return {state=state} end
  local kind=obj.kind
  local out={state="ok",kind=kind}
  local function visible(name)
    if safe(name) and not name:find("\\",1,true) and not name:find("[ :]/") then return name end
    return "[hidden]"
  end
  local function describe(role,t,i)
    if not offer and role then
      local num=number(t,"IP_TRACKNUMBER")
      requireThat(num>=1 and num<=count and num%1==0 and r.GetTrack(proj,num-1)==t,"SNAPSHOT_CHANGED")
      out[role.."_number"],out[role.."_name"]=num,visible(reader.name(t))
    end
    local id=ref(t)
    requireThat(id==prefix..obj.tokens[i],"SNAPSHOT_CHANGED")
    if role then out[role.."_ref"]=id end
    return id
  end
  if obj.mark then
    local m=obj.mark
    local region=kind=="region"
    local id=markerIO.reference(region,m.guid,offer and target.mode or "e",m.num,m.a,region and m.b or 0,m.label)
    if offer and id~=target.markRef then return stale end
    out[kind.."_ref"]=id
    if not offer then
      out.name,out.number,out.start_ms=visible(m.label),m.num,m.a*1000
      if region then out.end_ms=m.b*1000 end
    end
  elseif obj.area then
    if observing then return unsupported end
    local area=obj.area
    local id=table.concat({"az",key,area.mode,obj.tokens[1],area.stamp},"_")
    local row,t=areaIO.resolve(id)
    if t~=obj.tr or row.start_seconds~=area.a or row.end_seconds~=area.b then return stale end
    if not row.editable then return unsupported end
    describe("track",obj.tr,1)
    out.area_ref,out.start_ms,out.end_ms=id,row.start_ms,row.end_ms
  elseif kind=="tracks" then
    out.track_refs=array()
    for i,t in ipairs(obj.tracks) do out.track_refs[i]=describe(nil,t,i) end
  elseif kind=="send" then
    describe("source",obj.src,1)
    describe("destination",obj.dst,2)
    out.source_channels,out.destination_channels=array(),array()
    out.source_channels[1],out.source_channels[2]=obj.from,obj.from+1
    out.destination_channels[1],out.destination_channels[2]=obj.to,obj.to+1
  else
    describe("track",obj.tr,1)
    local n=obj.node
    if n then
      out.fx_ref,out.parent_fx_ref=n.ref,n.parent.ref
      if not offer then out.fx_name,out.fx_position,out.fx_slots=visible(n.name),n.pos,obj.slots end
      if kind=="param" then
        out.index=obj.param
        out.param_ref=paramRef(n,obj.param,{key=obj.paramIdent,name=obj.paramName})
        if target.paramRef and out.param_ref~=target.paramRef then return stale end
        if not offer then out.param_name=visible(obj.paramName) end
      end
      if r.TrackFX_GetFXGUID(obj.tr,n.idx)~=n.id then return stale end
    end
  end
  return out,obj
end

local target,reference
if observing and a[9]~="deck_point" then
  target=input(9,#a)
  if not target then return stale end
elseif offer then
  requireThat(request==table.concat(a," "),"BAD_QUERY")
  -- A distinct prefix makes older Actions reject even a variable-length
  -- tracks target. A pair must never become an ordinary single offer.
  if a[4]=="pair" then
    if not deckPair then return unsupported end
    local split
    for i=5,#a do
      if a[i]=="with" then requireThat(not split,"BAD_QUERY");split=i end
    end
    requireThat(split,"BAD_QUERY")
    target,reference=input(5,split-1),input(split+1,#a)
    if not reference then return stale end
  else
    target=input(4,#a)
  end
  if not target then return stale end
else
  requireThat(not observing or #a==9,"BAD_QUERY")
  local ok,data=pcall(deckBridge,"read")
  if not ok or type(data)~="string" or data=="unavailable" then return unavailable end
  if data=="none" then return {state="none"} end
  target,reference=reader.pointParts(data)
  if not target then return stale end
  if reference and not deckPair then return unsupported end
end

local out,obj=resolve(target)
if not obj then return out end
local command="offer "..obj.payload
if reference then
  local row,other=resolve(reference)
  if not other then return row end
  if reader.samePoint(obj,other) then return {state="ambiguous"} end
  out.reference=row
  command="offer_pair "..obj.payload.." with "..other.payload
end
local function snapshot()
  requireThat(r.EnumProjects(-1,"")==proj and "r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
end
snapshot()
if not offer then return out,obj.payload end
if offer then
  local ok,answer=pcall(deckBridge,command)
  if not ok or answer~="ok" then return unavailable end
  snapshot()
end
return out
