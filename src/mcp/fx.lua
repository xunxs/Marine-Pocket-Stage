-- Session-scoped identifiers only. The installed path stays inside REAPER.
local catalog
local function installedFX()
  if catalog then return catalog end
  requireThat(r.EnumInstalledFX,"CATALOG_UNAVAILABLE")
  local list,byRef,byName={}, {}, {}
  for i=0,65535 do
    local ok,name,id=r.EnumInstalledFX(i)
    if not ok then break end
    local format,inst=name:match("^(VST3?)(i?): ")
    if format and id and id~="" and #name<=256 and utf8.len(name) and not name:find("%c")
        and label(name)==name and not name:find("\\",1,true) and not name:find(": /",1,true) then
      local token="v_"..string.format("%016x",fold(fold(fold(5381,key),name),id))
      local p={plugin_ref=token,name=name,format=format,instrument=inst=="i"}
      local other=byRef[token] or byName[name:lower()]
      if other then p.ambiguous=true;other.row.ambiguous=true end
      local entry={row=p,ident=id}
      byRef[token],byName[name:lower()]=entry,entry
      list[#list+1]=p
    end
  end
  catalog={list=list,byRef=byRef}
  return catalog
end
if op=="fx" and a[4]=="installed" then
  local term,fmt,inst=unpackName(a[5]),a[6],a[7]
  local offset,limit,version=tonumber(a[8]),tonumber(a[9]),a[10]
  requireThat(version and not a[11] and offset and offset>=0 and offset%1==0 and limit
    and limit%1==0 and limit>=1 and limit<=64 and (fmt=="-" or fmt=="VST" or fmt=="VST3")
    and (inst=="-" or inst=="0" or inst=="1"),"BAD_QUERY")
  local rows=array()
  local hash,total=5381,0
  for _,p in ipairs(installedFX().list) do
    if (not term or p.name:lower():find(term,1,true)) and (fmt=="-" or fmt==p.format)
        and (inst=="-" or (inst=="1")==p.instrument) then
      if total>=offset and #rows<limit then rows[#rows+1]=p end
      hash=fold(hash,p.plugin_ref)
      total=total+1
    end
  end
  local tag=string.format("f%016x",hash)
  requireThat(offset<=total and (version==tag or (offset==0 and version=="-")),"STALE_CURSOR")
  result.tracks,result.installed,result.total=nil,rows,total
  if offset+#rows<total then result.next_offset=offset+#rows;result.page_version=tag end
  return result
end

-- Strip the optional suffix before interpreting tree limits or parameter paging.
local latency=op=="fx" and a[#a]=="latency"
if latency then
  a[#a]=nil
  local rates={}
  local ok,hz=r.GetAudioDeviceInfo("SRATE")
  hz=ok and type(hz)=="string" and hz:match("^%d+%.?%d*$") and tonumber(hz)
  if hz and hz>0 and hz<math.huge then rates.device_sample_rate_hz=hz
  else rates.device_rate_unavailable=true end
  if r.GetSetProjectInfo(proj,"PROJECT_SRATE_USE",0,false)==1 then
    local setting=r.GetSetProjectInfo(proj,"PROJECT_SRATE",0,false)
    if type(setting)=="number" and setting>0 and setting<math.huge then rates.project_rate_setting_hz=setting end
  end
  result.latency=rates
end

-- Per-Action FX lookup. Never cache a host index across requests.
local trees,sampler={}
local function fxPrefix(id)
  return (id=="master" and "m_"..key:sub(1,12) or id).."_fx_"
end
local function fxTree(t,inspect,master)
  if trees[t] then
    if inspect then for _,node in ipairs(trees[t].order) do inspect(node,node.kids and #node.kids) end end
    return trees[t]
  end
  local s={tr=t,byRef={}}
  reader.readFx(s,budget,inspect)
  budget=budget-#s.order
  local prefix=fxPrefix(master and "master" or ref(t))
  for _,n in ipairs(s.order) do
    -- RS5k derives this title from the loaded filename and can even cut a
    -- UTF-8 character in half. Only the verified slot may report that name.
    if n.alias=="" and sampler.stock(n.ident) then
      n.sampleTitle,n.name=n.name,"ReaSamplOmatic5000"
    end
    n.ref=prefix..n.id:gsub("[{}%-]","")
    requireThat(not s.byRef[n.ref],"AMBIGUOUS_FX")
    s.byRef[n.ref]=n
  end
  trees[t]=s
  return s
end
local function resolveFx(t,id)
  local n=fxTree(t).byRef[id]
  requireThat(n and r.TrackFX_GetFXGUID(t,n.idx)==n.id,"STALE_FX")
  return n
end

local function fxInfo(t,n)
  local enabled=r.TrackFX_GetEnabled(t,n.idx)
  local offline=r.TrackFX_GetOffline(t,n.idx)
  local chain=number(t,"I_FXEN")~=0
  local ancestors=true
  local known=type(enabled)=="boolean" and type(offline)=="boolean"
  local p=n.parent
  while p and p.id~="" do
    local off=r.TrackFX_GetOffline(t,p.idx)
    local on=not off and r.TrackFX_GetEnabled(t,p.idx)
    if type(off)~="boolean" or type(on)~="boolean" then known=false end
    if not on then ancestors=false end
    p=p.parent
  end
  local original=reader.fxGet(t,n.idx,"fx_name")
  local info={fx_ref=n.ref,parent_fx_ref=n.parent.ref,name=label(n.name),kind=n.kind,
    plugin_name=original and original~="" and label(original) or nil,
    alias=n.alias~="" and label(n.alias) or nil,
    position=n.pos,container=n.kids~=nil,enabled=enabled,bypassed=not enabled,offline=offline,
    chain_enabled=chain,ancestors_enabled=ancestors,
    effective_enabled=enabled and not offline and chain and ancestors,
    param_count=not offline and r.TrackFX_GetNumParams(t,n.idx) or nil}
  if latency then
    -- On 7.86 bypass can give "0" for a delayed JSFX or retain a container's
    -- old report. Neither tells us what the inactive instance would report live.
    if not known then
      info.effective_enabled=nil
      info.pdc_unavailable="unknown"
    elseif not info.effective_enabled then
      info.pdc_unavailable="inactive"
    else
      local raw=reader.fxGet(t,n.idx,"pdc")
      local samples=type(raw)=="string" and raw:match("^%d+$") and math.tointeger(raw)
      if samples and samples<=0x7fffffff then info.pdc_samples=samples
      else info.pdc_unavailable="unknown" end
    end
    requireThat(r.TrackFX_GetFXGUID(t,n.idx)==n.id,"SNAPSHOT_CHANGED")
  end
  return info
end

local function fxOnline(t,n)
  requireThat(r.TrackFX_GetFXGUID(t,n.idx)==n.id,"STALE_FX")
  local offline=r.TrackFX_GetOffline(t,n.idx)
  requireThat(type(offline)=="boolean","FX_UNAVAILABLE")
  requireThat(not offline,"FX_OFFLINE")
end

-- A fixed slot carries its own identity. Only edits can follow an
-- approved address change, using the full tree below.
local function fxAtSlot(t,n)
  fxOnline(t,n)
  requireThat(n.ident and n.ident~="" and reader.fxGet(t,n.idx,"fx_ident")==n.ident,"FX_UNAVAILABLE")
  return n
end

-- For a nested edit, follow the approved positions even when the old
-- address still returns the right GUID. A move can mask an address change.
-- Only this track's own outstanding appends may change the encoding.
local function fxAvailable(t,n,appended)
  local parent=n.parent
  if parent.idx~=-1 then
    parent=fxAvailable(t,parent,appended)
    if appended~=nil then
      requireThat(tonumber(reader.fxGet(t,parent.idx,"container_count"))==#parent.kids,"STALE_FX")
      local idx=tonumber(reader.fxGet(t,parent.idx,"container_item."..(n.pos-1)))
      requireThat(idx and idx>=0 and idx%1==0 and (idx==n.idx or appended>0),"STALE_FX")
      if idx~=n.idx or parent~=n.parent then
        local copy={}
        for k,v in pairs(n) do copy[k]=v end
        copy.parent,copy.idx=parent,idx
        n=copy
      end
    end
  elseif appended~=nil then
    requireThat(n.idx==n.pos-1 and r.TrackFX_GetCount(t)==#parent.kids+appended,"STALE_FX")
  end
  return fxAtSlot(t,n)
end
local function valid(o)
  return r.EnumProjects(-1,"")==proj and r.ValidatePtr2(proj,o.t,"MediaTrack*")
    and ref(o.t)==o.actual
end
local function currentFx(o,n)
  requireThat(n,"STALE_FX")
  if o.actual then requireThat(valid(o),"STALE_TARGET") end
  -- Top-level copies maintain their own layout. Never rescan or edit the
  -- approved tree: compensation may visit it again after deleting an append.
  return fxAvailable(o.t,n,n.parent.idx~=-1 and (o.appended or 0) or nil)
end
local function setFxParam(step,n,k,value)
  local t=step.dst.t
  local ok,changed=pcall(r.TrackFX_SetParamNormalized,t,n.idx,k,value)
  -- End even a refused edit, but never close a gesture on a replacement.
  requireThat(currentFx(step.dst,step.node or step.added).idx==n.idx,"STALE_FX")
  local ended,closed=pcall(r.TrackFX_EndParamEdit,t,n.idx,k)
  return ok and changed and ended and closed
end

local function fxDisplay(t,n,k,v)
  if not r.TrackFX_FormatParamValueNormalized then return end
  local ok,text=r.TrackFX_FormatParamValueNormalized(t,n.idx,k,v)
  if ok and text and text~="" and #text<=256 then return label(text) end
end
-- Ask the plug-in about hypothetical values. Never move a live knob to probe it.
-- Match explicit unit labels only. A bare number doesn't establish a scale.
local displayUnits={
  [""]="",db="db",dbtp="dbtp",["分贝"]="db",["分貝"]="db",
  ms="ms",["毫秒"]="ms",s="s",sec="s",secs="s",["秒"]="s",
  hz="hz",["赫兹"]="hz",["赫茲"]="hz",khz="khz",["千赫兹"]="khz",["千赫茲"]="khz",
  ["%"]="%",["％"]="%",[":1"]="ratio",cents="cents",["8n"]="8n"}
local function numericDisplay(text)
  if not text then return end
  -- Match typographic spaces and the Unicode minus on both sides of numeric
  -- comparisons. Leave the original plug-in display and enum labels intact.
  if text:find("[\x80-\xFF]") then
    text=text:gsub("\u{202F}"," "):gsub("\u{00A0}"," "):gsub("\u{2009}"," "):gsub("\u{2212}","-")
  end
  text=text:lower()
  local value,unit=text:match("^%s*([+%-]?%d+%.?%d*)%s*(%S*)%s*$")
  local exponent
  unit=displayUnits[unit]
  if not unit then
    value,exponent,unit=text:match("^%s*([+%-]?%d+%.?%d*)e([+%-]?%d+)%s*(%S*)%s*$")
    -- A floor such as "-inf 分贝" names its unit but is never a numeric target.
    unit=displayUnits[unit or text:match("^%s*[+%-]?inf%s+(%S+)%s*$")]
    if not unit then return end
  end
  if unit=="s" or unit=="khz" then
    -- Shift decimal digits before conversion. Multiplying a binary float can
    -- put the same displayed value one ULP away from its ms or Hz equivalent.
    unit=unit=="s" and "ms" or "hz"
    exponent=exponent and tonumber(exponent)+3 or 3
  end
  if not value then return nil,unit end
  -- Beyond 15 significant digits, or below the normal double range, distinct
  -- displayed decimals can round to the same number and falsely match.
  if #value>15 and #(value:gsub("%D",""):gsub("^0+",""):gsub("0+$",""))>15 then return end
  local v=tonumber(exponent and value.."e"..exponent or value)
  local magnitude=v and math.abs(v)
  if not v or magnitude==math.huge or (magnitude<2^-1022 and value:find("[1-9]")) then return end
  return v+0.0,unit -- keep endpoint differences out of integer arithmetic
end
local function resolveNumeric(text,format,lo,hi)
  local goal,unit=numericDisplay(text)
  requireThat(goal and math.abs(goal)<1e12,"BAD_DISPLAY_VALUE")
  local function at(x,endpoint)
    local display=format(x)
    local v,u=numericDisplay(display)
    requireThat(u==unit and (v or endpoint),"DISPLAY_UNIT_UNAVAILABLE")
    return v,display
  end
  -- Plug-ins commonly show -inf/+inf at the exact endpoints. Walk inward
  -- until the host gives us a numeric display instead of guessing a fixed
  -- epsilon that may still land on the same sentinel label.
  local function finiteEndpoint(edge,other)
    local v,s=at(edge,true)
    if v then return edge,v,s end
    local span=other-edge
    for i=0,32 do
      local x=edge+span*2^(i-32)
      v,s=at(x,true)
      if v then return x,v,s end
    end
  end
  local a,left,lowText=finiteEndpoint(lo,hi)
  local b,right,highText=finiteEndpoint(hi,lo)
  requireThat(a and b,"DISPLAY_UNIT_UNAVAILABLE")
  requireThat(a<b and left~=right,"DISPLAY_NOT_MONOTONIC")
  local sign=right>left and 1 or -1
  local function between(v,first,last)
    requireThat((first<=v and v<=last) or (last<=v and v<=first),"DISPLAY_NOT_MONOTONIC")
  end
  local last=left
  for i=1,15 do
    local v=at(a+(b-a)*i/16)
    between(v,last,right)
    last=v
  end
  if (goal-left)*sign<0 or (goal-right)*sign>0 then
    error({error="DISPLAY_OUT_OF_RANGE",unit=unit,min=math.min(left,right),max=math.max(left,right),
           nearest=(goal-left)*sign<0 and lowText or highText},0)
  end
  -- Find one exact match before refining either edge of a rounded plateau.
  -- Share the initial probes, and keep searching past 27 for narrow displays.
  local function edge(hit,other,limit,depth)
    for _=depth+1,27 do
      local x=(hit+other)/2
      local v=at(x)
      between(v,goal,limit)
      if v==goal then hit=x else other,limit=x,v end
    end
    return hit
  end
  local function center()
    for i=1,64 do
      local x=(a+b)/2
      if x==a or x==b then break end
      local v,s=at(x)
      between(v,left,right)
      if v==goal then return (edge(x,a,left,i)+edge(x,b,right,i))/2 end
      if (v-goal)*sign<0 then a,left,lowText=x,v,s else b,right,highText=x,v,s end
    end
    local nearest=math.abs(left-goal)<=math.abs(right-goal) and lowText or highText
    error({error="DISPLAY_NOT_REPRESENTABLE",nearest=nearest},0)
  end
  local x=goal==left and a or goal==right and b or center()
  requireThat(at(x)==goal,"DISPLAY_NOT_MONOTONIC")
  return x
end
-- Automatable parameters can still be commands. Veto these in either
-- the control or its choices; never grant access based on an FX name.
local commands={internal=true,bypass=true,freeze=true,reset=true,learn=true,clear=true,
  trigger=true,randomize=true,record=true,load=true,save=true,preset=true,program=true,
  delete=true,undo=true,redo=true,store=true,initialize=true,init=true,panic=true}
local function commandLabel(s)
  for word in s:gsub("(%u)(%u%l)","%1 %2"):gsub("(%l)(%u)","%1 %2"):lower():gmatch("%a+") do
    if commands[word] then return true end
  end
end

-- Probe only advertised detents. A malformed map must not look writable
-- even on a compact page. No live parameter changes during discovery.
local function enumOptions(t,n,k,step,toggle)
  local intervals=toggle and 1 or math.floor(1/step+.5)
  if intervals<1 or intervals>=32 or (not toggle and math.abs(step*intervals-1)>1e-6) then return end
  local options,seen=array(),{}
  for i=0,intervals do
    local s=fxDisplay(t,n,k,i/intervals)
    if not safe(s) or #s>40 or not s:find("%S") or seen[s:lower()] then return end
    if commandLabel(s) then return end
    seen[s:lower()]=true
    options[i+1]=s
  end
  return options
end
local function inspectSteps(t,n,k,row,readback)
  if not r.TrackFX_GetParameterStepSizes then return end
  local known,step,_,_,toggle=r.TrackFX_GetParameterStepSizes(t,n.idx,k)
  if not known or not (toggle or step>0) then return end
  row.discrete=true
  if row.blocked_reason then return end
  if not safe(row.name) or commandLabel(row.name)
      or tonumber(reader.fxGet(t,n.idx,"param."..k..".automatable"))~=1 then
    row.blocked_reason="DISCRETE_PARAM"
    return
  end
  local ok,text=r.TrackFX_GetFormattedParamValue(t,n.idx,k,"")
  local actual=ok and safe(text) and text or nil
  if readback then
    -- A stale live label must not certify a write or its rollback. Allow
    -- rounding within a detent when both host displays still agree.
    if actual~=row.display then row.display=nil end
  else
    local options=actual and actual==row.display and enumOptions(t,n,k,step,toggle)
    if not options or options[1+math.floor(row.value_normalized*(#options-1)+.5)]~=actual then
      row.blocked_reason="ENUM_UNAVAILABLE"
      return
    end
    row.options=options
  end
  row.writable_enum=true
end
local function paramRef(n,k,binding)
  local h=fold(fold(fold(fold(5381,n.ref),n.ident),binding.key),binding.name)
  return "k"..k.."_"..string.format("%016x",h)
end
local function parameter(t,n,k,readback)
  local binding=reader.fxBinding(t,n,k)
  local _,name=r.TrackFX_GetParamName(t,n.idx,k,"")
  local row={index=k,name=label(name),unit="normalized"}
  local v=r.TrackFX_GetParamNormalized(t,n.idx,k)
  if type(v)~="number" or not (v>=0 and v<=1) then
    row.blocked_reason="PARAM_UNAVAILABLE"
    return row
  end
  row.value_normalized=v
  row.display=fxDisplay(t,n,k,v)
  if not row.display then
    local ok,text=r.TrackFX_GetFormattedParamValue(t,n.idx,k,"")
    if ok and text and text~="" and #text<=256 then row.display=label(text) end
  end
  local _,unit=numericDisplay(row.display)
  if unit then row.display_unit=unit=="" and "number" or unit end
  if not binding then
    row.blocked_reason="PARAM_ID_UNAVAILABLE"
  else
    row.param_ref=paramRef(n,k,binding)
    if k==r.TrackFX_GetParamFromIdent(t,n.idx,":bypass") then row.blocked_reason="USE_FX_BYPASS"
    elseif k==r.TrackFX_GetParamFromIdent(t,n.idx,":delta") or n.kind=="trim"
        or (n.kids and k~=r.TrackFX_GetParamFromIdent(t,n.idx,":wet")) then
      row.blocked_reason="PROTECTED_PARAM"
    elseif not reader.fxParamSafe(t,n,k) then row.blocked_reason="PARAM_CONTROLLED"
    end
    inspectSteps(t,n,k,row,readback)
  end
  return row
end

-- Split at ASCII separators and number boundaries. Keep UTF-8 words intact.
local function paramWords(text)
  local words={}
  for word in text:gsub("([0-9]+)"," %1 "):gmatch("[a-z0-9\128-\255]+") do
    words[#words+1]=word
  end
  return words
end
local function adjacentPrefixes(query,text)
  -- Reject unrelated labels without splitting them into words.
  if not text:find(query[#query],1,true) or not text:find(query[1],1,true) then return false end
  local words=paramWords(text)
  for start=0,#words-#query do
    for i,part in ipairs(query) do
      local word=words[start+i]
      if word~=part and (part:find("^[0-9]") or word:sub(1,#part)~=part) then break end
      if i==#query then return true end
    end
  end
end

-- The optional native scan returns the same stamp and ordered indices as
-- the Lua loop. Fall back for older hosts and names requiring redaction.
local function scanParams(t,n,count,offset,limit,term,hash)
  if term then hash=fold(hash,term) end
  local page={}
  local words=term and offset==0 and paramWords(term)
  -- A single plain word would already be a literal hit.
  local suggest=words and words[1] and words[1]~=term
  local nativeMiss
  if r.MarineRead_ParamPage and limit<=64 and not (term and term:find("\0",1,true)) then
    local total,encoded=r.MarineRead_ParamPage(t,n.idx,count,offset,limit,term or "",
                                              string.format("%016x",hash),"")
    if total>=0 then
      local stamp=encoded:sub(1,16)
      requireThat(#stamp==16 and stamp:match("^%x+$") and total<=count,"SNAPSHOT_CHANGED")
      for index in encoded:sub(17):gmatch(" (%d+)") do
        local k=tonumber(index)
        requireThat(k<count and k>(page[#page] or -1),"SNAPSHOT_CHANGED")
        page[#page+1]=k
      end
      requireThat(#page==math.max(0,math.min(limit,total-offset)),"SNAPSHOT_CHANGED")
      if total>0 or not suggest then return total,page,"f"..stamp end
      -- The native scan exposes no labels. Only a miss can need another pass.
      nativeMiss="f"..stamp
    end
  end
  local total,suggestions,found=0,array(),0
  local deadline=result.sampled_at_host_seconds+.25
  for k=0,count-1 do
    -- Leave room for projection and encoding. Never report a partial total.
    if suggest and k%32==0 and r.time_precise()>=deadline then
      suggest=false
      if nativeMiss then break end
    end
    local ok,name
    if nativeMiss then
      local read
      read,ok,name=pcall(r.TrackFX_GetParamName,t,n.idx,k,"")
      if not read or not ok or type(name)~="string" then return 0,page,nativeMiss end
    else
      ok,name=r.TrackFX_GetParamName(t,n.idx,k,"")
      if not ok or not name then suggest=false end
    end
    name=label(name)
    local lower=term and name:lower()
    if not term or lower:find(term,1,true) then
      if nativeMiss then error({error="SNAPSHOT_CHANGED"},0) end
      suggest=false
      if total>=offset and #page<limit then page[#page+1]=k end
      local ok,key=r.TrackFX_GetParamIdent(t,n.idx,k,"")
      hash=fold(fold(fold(hash,tostring(k)),name),ok and key or "")
      total=total+1
    elseif suggest and #name<=256 and adjacentPrefixes(words,lower) and safe(name) then
      found=found+1
      if found<=8 then suggestions[found]={index=k,name=name} end
    end
  end
  if suggest and found>0 and r.time_precise()<deadline then
    result.suggestions,result.suggestion_total=suggestions,found
  end
  return total,page,nativeMiss or string.format("f%016x",hash)
end

local tones=(function()
--@@FX_STATE@@
end)()
sampler=(function()
--@@SAMPLER@@
end)()

-- A page projection never changes the parameter identities bound by the cursor.
-- Read order from the request. No live value is a fallback for a hypothetical one.
local function paramProjection()
  local tail=a[#a]
  if #a<9 then return end
  if tail=="names" then a[#a]=nil;return true end
  local raw=tail:match("^at,(.*)$")
  if not raw then return end
  a[#a]=nil
  local values,seen={},{}
  for bits in raw:gmatch("[^,]+") do
    local v=unpackValue(bits)
    requireThat(v>=0 and v<=1 and not seen[v] and #values<8,"BAD_QUERY")
    values[#values+1]=v
    seen[v]=true
  end
  requireThat(#values>0 and #raw==17*#values-1,"BAD_QUERY")
  return false,values
end
local function probeDisplay(t,n,k,v)
  local ok,text=pcall(fxDisplay,t,n,k,v)
  if ok and type(text)=="string" and safe(text) and text:find("%S") then return text end
end
local function describeFx(row,t)
  local s=fxTree(t,nil,row.master)
  if not a[5] then
    row.fx=array()
    for i,n in ipairs(s.order) do row.fx[i]=fxInfo(t,n) end
    return
  end
  local n=resolveFx(t,a[5])
  fxAvailable(t,n)
  local offset,limit=tonumber(a[6]),tonumber(a[7])
  local count=r.TrackFX_GetNumParams(t,n.idx)
  local names,positions=paramProjection()
  local term=unpackName(a[10])
  requireThat(offset and offset>=0 and offset%1==0 and limit and limit%1==0 and limit>=1
    and limit<=(names and 512 or 64) and (not a[9] or a[9]=="options" or (a[9]=="-" and (term or a[11]))) and
    (not a[11] or (not names and a[11]=="state")) and not a[12],"BAD_QUERY")
  requireThat(offset<=count,"STALE_CURSOR")
  local total,page,token=count,{}
  if term or count>limit or a[8]~="-" then
    -- A preset may replace or reorder controls without changing the count.
    -- Read identity only for matching slots, values only for the current page.
    local hash=fold(fold(fold(5381,n.ref),n.ident),tostring(count))
    total,page,token=scanParams(t,n,count,offset,limit,term,hash)
  else
    for k=offset,math.min(count,offset+limit)-1 do page[#page+1]=k end
  end
  requireThat(offset<=total and ((offset==0 and a[8]=="-") or (token and a[8]==token)),"STALE_CURSOR")
  local info=fxInfo(t,n)
  if not names then
    tones.describe(t,n,info,a[11]=="state")
    local sample=sampler.inspect(t,n)
    if sample then info.sampler=sample.info end
  end
  row.fx=array()
  row.fx[1]=info
  info.parameters=array()
  for _,k in ipairs(page) do
    local p
    if names then
      local ok,name=r.TrackFX_GetParamName(t,n.idx,k,"")
      p={index=k,name=ok and safe(name) and name or "[hidden]"}
    else
      p=parameter(t,n,k)
      if a[9]~="options" then p.options=nil end
      if positions then
        p.display_at=array()
        for j,v in ipairs(positions) do
          local text=probeDisplay(t,n,k,v)
          p.display_at[j]={value_normalized=v,display=text,unavailable=not text or nil}
        end
      end
    end
    info.parameters[#info.parameters+1]=p
  end
  requireThat(count==r.TrackFX_GetNumParams(t,n.idx) and r.TrackFX_GetFXGUID(t,n.idx)==n.id,
              "SNAPSHOT_CHANGED")
  result.total=total
  if offset+limit<total then result.next_offset=offset+limit;result.page_version=token end
end
