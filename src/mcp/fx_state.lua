-- Only host-visible facts. Never enumerate a dropdown by switching a live FX,
-- read a plug-in chunk, or interpret the current label as a clean preset.
local T={}
local check=requireThat
local function component(id)
  if not id or not id:match("<19192%d+$") then return end
  local file=id:lower():gsub("\\","/")
  local root=r.GetExePath():lower():gsub("\\","/").."/plugins/fx/"
  if file==root.."reaeq.dll<1919247729" then return "ReaEQ" end
  if file==root.."reasynth.dll<1919251321" then return "ReaSynth" end
end
local function selected(t,k)
  local p={status="unknown",modified="unknown"}
  if not r.TrackFX_GetPreset or not r.TrackFX_GetPresetIndex then return p end
  local index,count=r.TrackFX_GetPresetIndex(t,k)
  if not count or count<0 or count%1~=0 then return p end
  p.count=count
  local ok,name=r.TrackFX_GetPreset(t,k,"")
  if ok and safe(name) and name~="" and not name:find("[/\\:]") then p.name=name end
  if index and index>=0 and index<count and index%1==0 then
    p.index=index
    p.status=p.name and "observed" or "index_only"
  elseif index==-1 and ok and name=="" then p.status="none" end
  return p
end

-- Preserve the exact map, including both words of channels 65..128.
-- Compare in a fixed order even when re-reading the pins in reverse.
local function pinMap(t,k,ins,outs,reverse)
  local pins,standard={},true
  local size=2*(ins+outs)
  for offset=0,size-1 do
    local i=reverse and size-1-offset or offset
    local d=i<2*ins and 0 or 1
    local pin=i//2-d*ins
    local lo,hi=r.TrackFX_GetPinMappings(t,k,d,pin+(i%2)*0x1000000)
    check(lo and hi and lo>=-0x80000000 and lo<=0xffffffff and hi>=-0x80000000 and hi<=0xffffffff,
          "FX_STATE_UNAVAILABLE")
    if hi~=0 or lo~=(i%2==0 and 1<<pin or 0) then standard=false end
    pins[i+1]=string.pack("II",lo&0xffffffff,hi&0xffffffff)
  end
  return table.concat(pins),standard
end

-- Private to one append journal entry. A public preset description can
-- omit its label or hide a path. Never use that redaction as an identity.
function T.appendHost(t,k,reverse)
  local fmt,ins,outs=r.TrackFX_GetIOSize(t,k)
  check(fmt and fmt>=0 and ins>=0 and ins<=128 and outs>=0 and outs<=128
    and ins%1==0 and outs%1==0,"FX_STATE_UNAVAILABLE")
  local pins=pinMap(t,k,ins,outs,reverse)
  local mode=reader.fxGet(t,k,"parallel")
  local index,count=r.TrackFX_GetPresetIndex(t,k)
  local ok,name=r.TrackFX_GetPreset(t,k,"")
  check((mode=="0" or mode=="1" or mode=="2") and ok==true and type(name)=="string"
    and count>=0 and index>=-1 and index<count,"FX_STATE_UNAVAILABLE")
  return string.pack("iiiiis4s4",fmt,ins,outs,index,count,mode,name)..pins
end

local function extra(t,k,kind,count)
  local p=selected(t,k)
  check(p.status~="unknown","FX_STATE_UNAVAILABLE")
  local fmt,ins,outs=r.TrackFX_GetIOSize(t,k)
  check(fmt and fmt>=0 and ins==(kind=="ReaEQ" and 2 or 0) and outs==2,"FX_STATE_UNAVAILABLE")
  local pinKey,standard=pinMap(t,k,ins,outs)
  local bands,flags=array(),{}
  if kind=="ReaEQ" then
    check(count>=7 and (count-4)%3==0,"FX_STATE_UNAVAILABLE")
    for i=0,(count-4)//3-1 do
      local typ=tonumber(reader.fxGet(t,k,"BANDTYPE"..i) or "")
      local on=reader.fxGet(t,k,"BANDENABLED"..i)
      check(typ and typ>=0 and typ%1==0 and (on=="0" or on=="1"),"FX_STATE_UNAVAILABLE")
      bands[i+1]={type=typ,enabled=on=="1"}
      flags[i+1]=string.pack("iB",typ,tonumber(on))
    end
  else check(count==18,"FX_STATE_UNAVAILABLE") end
  local mode=reader.fxGet(t,k,"parallel") or "0"
  local key=string.pack("iis4s4s4s4",p.index or -1,p.count,p.status,p.name or "",mode,pinKey)..table.concat(flags)
  return key,p,pinKey,kind=="ReaEQ" and bands or nil,mode,standard
end
function T.addedStamp(t,k)
  local kind=component(reader.fxGet(t,k,"fx_ident"))
  if not kind then return "" end
  local ok,value=pcall(extra,t,k,kind,r.TrackFX_GetNumParams(t,k))
  if ok then return value end
end

local function trackSafe(t)
  check(number(t,"I_FXEN")~=0 and number(t,"I_RECARM")==0,"PROTECTED_FX")
end
function T.uncontrolled(t,n,i)
  local prefix="param."..i.."."
  local function setting(s) return reader.fxGet(t,n.idx,prefix..s) end
  return reader.fxParamSafe(t,n,i) and setting("lfo.active")~="1" and setting("acs.active")~="1"
    and tonumber(setting("learn.midi1") or "0")==0 and (setting("learn.osc") or "")==""
end
local function observe(t,n,reverse)
  local k=n.idx
  fxAvailable(t,n)
  local kind=component(n.ident)
  check(kind and reader.fxGet(t,k,"fx_type")==(kind=="ReaEQ" and "VST" or "VSTi"),"FX_STATE_UNSUPPORTED")
  check(n.parent.idx==-1 and not n.kids and r.TrackFX_GetEnabled(t,k),"PROTECTED_FX")
  trackSafe(t)
  local count=r.TrackFX_GetNumParams(t,k)
  check(count and count>0 and count<=256,"FX_STATE_UNAVAILABLE")
  local ext,p,pins,bands,mode,standard=extra(t,k,kind,count)
  check(mode=="0","PROTECTED_FX")
  local alias=reader.fxGet(t,k,"renamed_name") or ""
  check(safe(alias),"UNSAFE_FX_NAME")
  local base=string.pack("s4s4s4s4",n.ident,alias,reader.fxGet(t,k,"fx_name") or "",pins)
  local parts,ids,values={base,ext},{},{}
  for offset=0,count-1 do
    local i=reverse and count-1-offset or offset
    local b=reader.fxBinding(t,n,i)
    check(b,"PARAM_ID_UNAVAILABLE")
    check(T.uncontrolled(t,n,i),"PARAM_CONTROLLED")
    local v=r.TrackFX_GetParamNormalized(t,k,i)
    check(v and v>=0 and v<=1,"FX_STATE_UNAVAILABLE")
    ids[i+1],values[i+1]=string.pack("s4s4",b.key,b.name),v
    parts[i+3]=ids[i+1]..string.pack("d",v)
  end
  -- The host controls move when the band count changes. Resolve by actual
  -- identity on both sides, even when the two layouts have the same size.
  for j,id in ipairs({":bypass",":wet",":delta"}) do
    check(r.TrackFX_GetParamFromIdent(t,k,id)==count-4+j,"PARAM_ID_UNAVAILABLE")
  end
  check(values[count-2]==0 and values[count]==0,"PROTECTED_FX")
  check(extra(t,k,kind,count)==ext,"FX_STATE_CHANGED")
  fxAvailable(t,n)
  check(r.TrackFX_GetNumParams(t,k)==count and r.TrackFX_GetEnabled(t,k),"FX_STATE_CHANGED")
  local stamp=table.concat(parts)
  return {kind=kind,preset=p,base=base,stamp=stamp,bands=bands,ids=ids,values=values,standard=standard,
    state_ref=string.format("s%016x",fold(fold(5381,n.ref),stamp))}
end
-- During an undo block the project counter can stand still while reading
-- slot B changes an earlier slot A. Cross-check in the opposite order and
-- fail on drift. REAPER provides no atomic compare-and-delete operation.
local function capture(t,n)
  local x=observe(t,n,false)
  check(observe(t,n,true).stamp==x.stamp,"FX_STATE_CHANGED")
  return x
end
function T.describe(t,n,info,detail)
  local available,p=pcall(selected,t,n.idx)
  info.preset=available and p or {status="unknown",modified="unknown"}
  if not detail then return end
  info.private_state_verified,info.audio_verified=false,false
  info.external_dependencies="unknown"
  local ok,x=pcall(capture,t,n)
  if not ok then
    info.state_blocked_reason=type(x)=="table" and x.error or "FX_STATE_UNAVAILABLE"
    return
  end
  info.preset,info.state_ref,info.eq_bands=x.preset,x.state_ref,x.bands
  info.state_component,info.external_dependencies=x.kind,"stock_self_contained"
end

-- Mirror only the top-level order of touched chains in this Action.
-- Update the existing node objects so later FX steps still address the
-- original GUID even if an earlier insertion moved its slot.
local function bind(o,depend)
  if o.layout then return end
  local list={}
  if not o.new then
    trackSafe(o.t)
    depend(number(o.t,"I_NCHAN"))
    for i,n in ipairs(fxTree(o.t).tree.kids) do
      check(not n.kids and n.parallel==0,"PROTECTED_FX")
      list[i]=n
      depend(n.id);depend(n.ident);depend(n.alias)
      depend(r.TrackFX_GetEnabled(o.t,n.idx));depend(r.TrackFX_GetOffline(o.t,n.idx))
    end
  end
  o.layout=list
  o.fxCount=o.fxCount or #list
end
local function order(o)
  local t=o.t
  check(r.TrackFX_GetCount(t)==#o.layout,"FX_STATE_CHANGED")
  for i,n in ipairs(o.layout) do
    check(r.TrackFX_GetFXGUID(t,i-1)==n.id,"FX_STATE_CHANGED")
  end
end
-- A later copy may have been taken over and kept. Only the exact layout
-- already maintained for copy/preset plans can explain a shifted append.
function T.appendPosition(step)
  local o,n=step.dst,step.added
  if not o.layout then return step.index,step.index+1+(o.retained or 0) end
  order(o)
  check(n and o.layout[n.idx+1]==n,"FX_STATE_CHANGED")
  return n.idx,#o.layout
end
function T.insert(o,n)
  if not o.layout then return end
  table.insert(o.layout,n.idx+1,n)
  for i=n.idx+1,#o.layout do o.layout[i].idx,o.layout[i].pos=i-1,i end
  order(o)
end
local function remove(o,k)
  if not o.layout then return end
  table.remove(o.layout,k+1)
  for i=k+1,#o.layout do o.layout[i].idx,o.layout[i].pos=i-1,i end
  order(o)
end
T.remove=remove

function T.plan(src,n,dst,value,guard,depend)
  check(value and value%1==0 and (guard=="-" or (#guard==17 and guard:match("^s%x+$"))),"BAD_QUERY")
  bind(src,depend)
  if dst then bind(dst,depend) end
  local x=capture(src.t,n)
  check(guard=="-" or guard==x.state_ref,"FX_STATE_CHANGED")
  depend(n.id);depend(x.stamp)
  local step={dst=dst or src,src=src,node=n,before=x}
  local item={track_ref=step.dst.id,plugin=x.kind}
  if dst then
    check(x.standard,"FX_PIN_MAPPING")
    check(value>=1 and value<=dst.fxCount+1,"INVALID_FX_POSITION")
    step.index=value-1
    item.op,item.source_fx_ref,item.source_state_ref,item.position="fx.copy",n.ref,x.state_ref,value
    dst.fxCount=dst.fxCount+1
  else
    check(x.kind=="ReaEQ","FX_STATE_UNSUPPORTED")
    check(value>=0 and value<x.preset.count,"INVALID_PRESET")
    step.wanted=value
    item.op,item.fx_ref,item.preset_index,item.before,item.state_ref="fx.set_preset",n.ref,value,x.preset,x.state_ref
  end
  return step,item
end

local function sameHost(a,b)
  return a.base==b.base and a.preset.count==b.preset.count and
    a.values[#a.values-1]==b.values[#b.values-1]
end
local function difference(a,b)
  local d={bindings_changed=0,values_changed=0,bands_changed=0,private_state_verified=false,
           audio_verified=false,parameters_before=#a.ids,parameters_after=#b.ids}
  for i=1,math.max(#a.ids,#b.ids) do
    if a.ids[i]~=b.ids[i] then d.bindings_changed=d.bindings_changed+1
    elseif a.values[i]~=b.values[i] then
      d.values_changed=d.values_changed+1
      d.first_value_change=d.first_value_change or {index=i-1,before=a.values[i],after=b.values[i]}
    end
  end
  for i=1,math.max(#a.bands,#b.bands) do
    local x,y=a.bands[i],b.bands[i]
    if not x or not y or x.type~=y.type or x.enabled~=y.enabled then
      d.bands_changed=d.bands_changed+1
      d.first_band_change=d.first_band_change or {index=i-1,before=x,after=y}
    end
  end
  return d
end
local function readSource(step)
  local src=step.src
  order(src)
  local x=capture(src.t,step.node)
  check(x.stamp==step.before.stamp,"FX_STATE_CHANGED")
end
function T.verify(step)
  local o,n=step.dst,step.added or step.node
  if step.added then readSource(step) end
  order(o)
  local x=capture(o.t,n)
  check(step.confirmed and x.stamp==step.confirmed.stamp,"FX_STATE_CHANGED")
  local row={op=step.added and "fx.copy" or "fx.set_preset",track_ref=o.actual,fx_ref=n.ref,
             plugin=x.kind,position=n.idx+1,preset=x.preset,state_ref=x.state_ref,state_evidence=step.evidence}
  if step.added then row.source_fx_ref,row.source_state_ref=step.node.ref,step.before.state_ref end
  return row
end
local function routes(t)
  local info={number(t,"I_NCHAN"),number(t,"B_MAINSEND")}
  for cat=-1,1 do
    local count=r.GetTrackNumSends(t,cat)
    check(count<=512,"RESULT_TOO_LARGE")
    info[#info+1]=count
    for j=0,count-1 do
      for _,field in ipairs({"I_SRCCHAN","I_DSTCHAN","I_MIDIFLAGS","I_SENDMODE","B_MUTE","D_VOL","D_PAN"}) do
        info[#info+1]=string.pack("d",r.GetTrackSendInfo_Value(t,cat,j,field))
      end
    end
  end
  return table.concat(info,":")
end
function T.apply(step,remember)
  local src,o,n,b=step.src,step.dst,step.node,step.before
  local t=o.t
  trackSafe(t)
  order(o)
  local prior=routes(t)
  readSource(step)
  remember(step)
  if step.wanted then
    check(r.TrackFX_SetPresetByIndex(t,n.idx,step.wanted),"PRESET_WRITE_FAILED")
    local x=capture(t,n)
    check(x.preset.index==step.wanted and sameHost(b,x),"PRESET_UNVERIFIED")
    local d=difference(b,x)
    step.evidence=d
    if d.bindings_changed+d.values_changed+d.bands_changed==0 then
      step.unchanged=x.stamp==b.stamp
      check(false,"PRESET_UNVERIFIED")
    end
    step.confirmed=x
  else
    local k=step.index
    -- CopyToTrack returns void. Check the sole insertion and capture the
    -- first observable GUID before querying any other plug-in property.
    r.TrackFX_CopyToTrack(src.t,n.idx,t,k,false)
    local id=r.TrackFX_GetFXGUID(t,k)
    check(id and id~="" and id~=n.id and r.TrackFX_GetCount(t)==#o.layout+1,"FX_COPY_FAILED")
    for _,old in ipairs(src.layout) do check(old.id~=id,"FX_COPY_FAILED") end
    for _,old in ipairs(o.layout) do check(old.id~=id,"FX_COPY_FAILED") end
    step.added={id=id,idx=k,ident=n.ident,parent={idx=-1,id=""},ref=o.actual.."_fx_"..id:gsub("[{}%-]","")}
    T.insert(o,step.added)
    local x=capture(t,step.added)
    check(x.stamp==b.stamp,"FX_COPY_FAILED")
    step.confirmed=x
    step.evidence={parameters_checked=#x.ids,bands_checked=x.bands and #x.bands or nil,
                   private_state_verified=false,audio_verified=false}
  end
  check(prior==routes(t),"FX_ROUTING_CHANGED")
  return T.verify(step)
end

-- Restore only an acknowledged selection still in the exact observed state.
-- Reapplying the previous slot alone would discard hand adjustments.
local function restore(step)
  local t,n,b=step.dst.t,step.node,step.before
  local x=capture(t,n)
  if x.stamp==b.stamp then return true end
  if not step.confirmed or x.stamp~=step.confirmed.stamp then return false end
  if x.preset.index~=b.preset.index then
    -- In the stock ReaEQ, -2 restores the unselected factory layout.
    -- Never forward a negative caller index or the read error sentinel.
    if not b.preset.index then
      if b.preset.status~="none" or #b.ids~=19 then return false end
      for i,typ in ipairs({0,8,8,1,4}) do
        if b.bands[i].type~=typ then return false end
      end
    end
    if not r.TrackFX_SetPresetByIndex(t,n.idx,b.preset.index or -2) then return false end
    x=capture(t,n)
  end
  local diff=difference(b,x)
  if x.preset.index~=b.preset.index or x.preset.name~=b.preset.name or not sameHost(b,x)
    or diff.bindings_changed~=0 then return false end
  -- Absolute band slots are not interchangeable with the type-relative
  -- indices used by the EQ helper. Never guess the latter during recovery.
  for i,band in ipairs(b.bands) do
    if x.bands[i].type~=band.type then return false end
  end
  -- Restore acknowledged dials before the absolute band switch. The
  -- switch can take effect while returning false, which must end writes.
  for i=1,#b.values-3 do
    if x.values[i]~=b.values[i] then
      if capture(t,n).stamp~=x.stamp then return false end
      local ok=r.TrackFX_SetParamNormalized(t,n.idx,i-1,b.values[i])
      if not r.TrackFX_EndParamEdit(t,n.idx,i-1) or not ok then return false end
      local after=capture(t,n)
      local delta=difference(x,after)
      if after.values[i]~=b.values[i] or delta.values_changed~=1 or delta.bindings_changed~=0
        or delta.bands_changed~=0 or not sameHost(x,after) or x.preset.index~=after.preset.index then return false end
      x=after
    end
  end
  for i,band in ipairs(b.bands) do
    if x.bands[i].enabled~=band.enabled then
      if capture(t,n).stamp~=x.stamp then return false end
      -- The documented absolute switch can return false after taking effect.
      -- Verify the exact one-field difference before doing anything further.
      local ack=r.TrackFX_SetNamedConfigParm(t,n.idx,"BANDENABLED"..(i-1),band.enabled and "1" or "0")
      local after=capture(t,n)
      local delta=difference(x,after)
      if not ack then return after.stamp==b.stamp end
      if after.bands[i].enabled~=band.enabled or after.bands[i].type~=band.type
        or delta.bands_changed~=1 or delta.values_changed~=0 or delta.bindings_changed~=0
        or not sameHost(x,after) or x.preset.index~=after.preset.index then return false end
      x=after
    end
  end
  return capture(t,n).stamp==b.stamp
end
function T.reverse(step)
  local o=step.dst
  if step.wanted then return restore(step) end
  local n,t=step.added,o.t
  if not n then order(o);return true end
  order(o)
  if not step.confirmed or capture(t,n).stamp~=step.confirmed.stamp then return false end
  fxAvailable(t,n)
  if not r.TrackFX_Delete(t,n.idx) then return false end
  remove(o,n.idx)
  return true
end
return T
