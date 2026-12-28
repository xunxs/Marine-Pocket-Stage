-- A stock RS5k exposes a public slot list and two identifiable key controls.
-- Keep native paths and the file object token inside this synchronous Action.
local S={}
local function norm(path) return (path:gsub("\\","/")) end
local function stock(id,installed)
  if type(id)~="string" or not id:lower():find("reasamplomatic.dll",1,true) then return false end
  local expected=norm(r.GetExePath()):lower().."/plugins/fx/reasamplomatic.dll"
  id=norm(id):lower()
  return id==expected.."<1920167789" or (installed and id==expected)
end
S.stock=stock
-- State lives for one synchronous Action only. Never resolve a revoked
-- reference against a fresh selection while unwinding a failed step.
local unavailable="SAMPLE_ROOT_UNAVAILABLE"
local selected,used,lost
local function permitted()
  if used and not lost and r.MarineRead_Sample("!")~="OK" then lost=true end
  return not lost
end
function S.guard()
  requireThat(permitted(),unavailable)
end
local function extra()
  if not permitted() then return end
  if selected==nil then selected=sampleRoot() or false end
  return selected
end
local function projectDir()
  local current,path=r.EnumProjects(-1,"")
  if current~=proj then return nil,"PROJECT_CHANGED" end
  local base=path and path:match("^(.*[/\\])[^/\\]+$")
  if not base then return nil,"SAVE_PROJECT_FIRST" end
  return norm(base)
end
local function asset(name,ref,clip)
  local base,err=projectDir()
  if not base then return nil,err end
  -- Keep control commands and the root delimiter out of legacy filenames.
  if name:find("|",1,true) or name=="?" or name=="!" then return nil,"INVALID_MEDIA_NAME" end
  local folder
  if ref then
    local v=extra()
    if not v or v.root_ref~=ref then return nil,unavailable end
    folder,used=v.folder,true
  end
  if not r.MarineRead_Sample then return nil,"SAMPLE_UNAVAILABLE" end
  local reply=r.MarineRead_Sample(clip and "|"..name or ref and ref.."|"..name or name) or ""
  if ref and (reply=="ERR "..unavailable or not permitted()) then
    lost=true
    return nil,unavailable
  end
  local sha,id,size,channels,sr,frames
  if clip then
    sha,id,size=reply:match("^CLIP (%x+) (%x+) (%d+)$")
  else
    sha,id,size,channels,sr,frames=reply:match("^OK (%x+) (%x+) (%d+) ([12]) (%d+) (%d+)$")
  end
  if not sha or #sha~=64 or #id~=64 then
    return nil,reply:match("^ERR ([A-Z_]+)$") or "SAMPLE_UNAVAILABLE"
  end
  return {path=(base..(folder or "Media").."/"..name):gsub("/","\\"),token=id,
          public={file=name,root_ref=ref,folder=folder,sha256=sha,bytes=tonumber(size),
          channels=tonumber(channels),sample_rate_hz=tonumber(sr),frames=tonumber(frames)}}
end
-- Match a whole directory prefix. Never infer a root from the leaf name.
local function localSlot(path,mediaOnly)
  local base,err=projectDir()
  if not base then return nil,err end
  path=norm(path)
  local prefix,ref=base.."Media/"
  if path:sub(1,#prefix)~=prefix then
    if mediaOnly then return nil,"SAMPLE_OUTSIDE_PROJECT" end
    local v=extra()
    if not v then return nil,"SAMPLE_OUTSIDE_PROJECT" end
    prefix,ref=base..v.folder.."/",v.root_ref
  end
  local name=path:sub(#prefix+1)
  if path:sub(1,#prefix)~=prefix or not safe(name) or not name:match("^[^.:|]+%.wav$") or name:find("//",1,true) then
    return nil,"SAMPLE_OUTSIDE_PROJECT"
  end
  return name,nil,ref
end

-- Only sampler slots may use a selected folder. Both the requested relative
-- name and the actual source reported by REAPER must resolve under Media.
function S.clipFile(name)
  return asset(norm(name),nil,true)
end
function S.mediaSource(path,clip)
  local name,err=localSlot(path,true)
  if not name then return nil,err end
  return asset(name,nil,clip)
end

-- A missing reply and an empty string can both be observed on an empty
-- instance. Neither one proves the sampler's playback cache has been cleared.
local function slots(t,k,detail)
  local function get(key) return reader.fxGet(t,k,key) end
  local first=get("FILE")
  local list,paths,complete,gap=array(),{},true,false
  local primary
  for i=0,128 do
    local path=get("FILE"..i)
    if i==0 and first~=path then complete=false end
    if not path or path=="" then
      if path=="" and i>0 then complete=false end
      gap=true
    elseif i==128 then complete=false
    else
      if gap then complete=false end
      paths[#paths+1]=string.pack("I4s4",i,path)
      local name,why,ref=localSlot(path)
      local item={slot=i,file=name,error=why,root_ref=ref,folder=ref and selected.folder}
      if name and detail then
        local a,err=asset(name,ref)
        if a then
          -- Preserve the exact, already validated spelling for recovery.
          a.path=path
          item=a.public
          item.slot=i
          if i==0 then primary=a end
        elseif err=="INVALID_MEDIA_NAME" or err==unavailable then
          item={slot=i,error=err==unavailable and unavailable or "SAMPLE_OUTSIDE_PROJECT"}
        else item.error=err end
      end
      list[#list+1]=item
    end
  end
  if not gap or first~=get("FILE0") then complete=false end
  return list,complete,primary,table.concat(paths)
end
local keys={key_start={id="3:_Note_range_start",name="Note range start"},
            key_end={id="4:_Note_range_end",name="Note range end"}}
local function endpoint(t,n,field)
  local pin=keys[field]
  local i=r.TrackFX_GetParamFromIdent(t,n.idx,pin.id)
  local b=i and reader.fxBinding(t,n,i)
  if not b or b.key~=pin.id or b.name~=pin.name then return nil,"SAMPLE_KEYS_UNAVAILABLE" end
  local value=r.TrackFX_GetParamNormalized(t,n.idx,i)
  if type(value)~="number" or not (value>=0 and value<=1) then return nil,"SAMPLE_KEYS_UNAVAILABLE" end
  local key=math.floor(value*127+.5)
  local ok,text=r.TrackFX_GetFormattedParamValue(t,n.idx,i,"")
  if math.abs(value-key/127)>1e-7 or not ok or text~=tostring(key)
    or fxDisplay(t,n,i,key/127)~=text then return nil,"SAMPLE_KEYS_UNAVAILABLE" end
  if not reader.fxParamSafe(t,n,i) then return key,"PARAM_CONTROLLED" end
  return key
end
function S.inspect(t,n)
  if not stock(n.ident) or reader.fxGet(t,n.idx,"fx_type")~="VSTi" then return end
  local mode=reader.fxGet(t,n.idx,"MODE")
  local list,complete,active,pathKey=slots(t,n.idx,true)
  local low,why=endpoint(t,n,"key_start")
  local high,why2=endpoint(t,n,"key_end")
  local keyError=why or why2
  local slotError
  if not complete then slotError="SAMPLE_LIST_INCOMPLETE"
  elseif #list>1 then slotError="SAMPLE_MULTIPLE" end
  if not mode or not mode:match("^%d+$") then mode=nil;slotError="SAMPLE_UNSUPPORTED" end
  keyError=slotError or keyError
  local fileError=slotError or (#list==0 and "SAMPLE_EMPTY") or (list[1] and list[1].error)
  if not fileError and not active then fileError="SAMPLE_UNAVAILABLE" end
  if #list>0 and not active then keyError=keyError or fileError end
  if not fileError and not (low and high) then fileError="SAMPLE_KEYS_UNAVAILABLE" end
  local info={instance_guid=n.id,mode=mode,slots=list,slots_complete=complete,key_start=low,key_end=high,
    file_writable=not fileError,file_blocked_reason=fileError,
    keys_writable=not keyError,keys_blocked_reason=keyError,trigger_verified=false,reopen_verified=false}
  return {info=info,active=active,pathKey=pathKey,low=low,high=high,mode=mode}
end

-- Capture only public state, never plug-in chunks. A chain position or a
-- surviving GUID alone is not evidence that a failed batch still owns an FX.
local function surface(t,k,skipKeys,guardControls,reverse,deleting)
  local count=r.TrackFX_GetNumParams(t,k)
  if not count or count<0 or count>4096 then return end
  local n=guardControls and {idx=k,parent={idx=-1}}
  local parts={string.pack("s4s4s4BBI4",reader.fxGet(t,k,"fx_ident") or "",
    reader.fxGet(t,k,"renamed_name") or "",reader.fxGet(t,k,"fx_name") or "",
    r.TrackFX_GetOffline(t,k) and 1 or 0,r.TrackFX_GetEnabled(t,k) and 1 or 0,count)}
  for offset=0,count-1 do
    local i=reverse and count-1-offset or offset
    local ok,id=r.TrackFX_GetParamIdent(t,k,i,"")
    local x=r.TrackFX_GetParamNormalized(t,k,i)
    if type(x)~="number" or not (x>=0 and x<=1) then return end
    -- An envelope, modulation or parameter link need not move the dial.
    if deleting then
      if not tones.uncontrolled(t,n,i) then return end
    elseif n and not reader.fxParamSafe(t,n,i) then return end
    local skip=skipKeys and ok and (id==keys.key_start.id or id==keys.key_end.id)
    parts[i+2]=skip and "" or string.pack("s4d",ok and id or "",x)
  end
  return table.concat(parts)
end
local function stamp(step,reverse,deleting)
  local t,k,initializing=step.dst.t,step.added.idx,step.sample
  local state=surface(t,k,initializing,true,reverse,deleting)
  -- Initialized slots and keys have their own acknowledged history. Never
  -- refresh the other controls from a later, possibly unrelated read.
  if initializing then return state end
  if not state then return end
  local extra=tones.addedStamp(t,k)
  if not extra then return end
  state=state..extra
  if stock(reader.fxGet(t,k,"fx_ident")) then
    local _,ok,_,paths=slots(t,k,false)
    if not ok then return end
    for _,pin in pairs(keys) do
      local i=r.TrackFX_GetParamFromIdent(t,k,pin.id)
      if not i or i<0 then return end
    end
    state=state..string.pack("s4s4",reader.fxGet(t,k,"MODE") or "",paths)
  end
  return state,extra~=""
end
-- Missing or unstable host evidence disallows deletion, not insertion.
-- Keep it separate from the sampler's acknowledged slot and key changes.
local function hostState(step,reverse)
  local ok,value=pcall(tones.appendHost,step.dst.t,step.added.idx,reverse)
  if ok then return value end
end
function S.capture(step)
  local host=hostState(step,false)
  local state,guard=stamp(step,false)
  -- Only stock tones with an observed preset and pin map promise this
  -- extra check on success. Unknown additions keep their prior contract.
  if guard then requireThat(stamp(step,true)==state,"FX_STATE_CHANGED") end
  if host and hostState(step,true)==host then step.appendHost=host end
  step.snapshot,step.guardState=state,guard
end

local function equalAsset(x,y)
  return x==y or x and y and x.public.root_ref==y.public.root_ref
    and x.token==y.token and x.public.sha256==y.public.sha256
end
local function summary(a,low,high)
  local x={key_start=low,key_end=high,slot_empty=not a}
  if a then for k,v in pairs(a.public) do x[k]=v end end
  return x
end
local function decodeSpec(spec,decode)
  local fields,ref=spec:match("^(.*),(sr_[0-9a-f]+)$")
  if ref then
    requireThat(#ref==35 and fields:sub(1,1)~="-","BAD_QUERY")
    spec=fields
  end
  local file,start,finish,hash=spec:match("^([%x%-]+),([%d%-]+),([%d%-]+)(.*)$")
  requireThat(file and spec~="-,-,-","BAD_QUERY")
  if hash=="" then hash=nil
  else
    hash=hash:match("^,([0-9a-f]+)$")
    requireThat(file~="-" and hash and #hash==64,"BAD_QUERY")
  end
  local function key(s)
    if s=="-" then return end
    local n=tonumber(s)
    requireThat(n and n%1==0 and n>=0 and n<=127,"INVALID_KEY_RANGE")
    return n
  end
  return file~="-" and norm(decode(file)) or nil,key(start),key(finish),hash,ref
end
local function describe(x)
  local prefix=x.root_ref and ("["..x.root_ref.."] "..x.folder.."/") or "Media/"
  local f=x.file and (prefix..x.file.." [SHA-256 "..x.sha256.."]") or "空文件槽"
  return f.." · MIDI "..x.key_start.."–"..x.key_end
end
function S.plan(t,n,entry,spec,decode,depend)
  local name,start,finish,hash,ref=decodeSpec(spec,decode)
  local s={keys=start~=nil or finish~=nil}
  local function available(ok,reason,field)
    if ok then return end
    local path=array()
    path[1],path[2]="operations",result.operation_index-1
    if not n then path[3]="sample" end
    path[#path+1]=field
    error({error=reason,operation_index=result.operation_index,path=path},0)
  end
  if ref then
    local v=extra()
    available(v and v.root_ref==ref,unavailable,"root_ref")
    s.extra=true
  end
  local old
  if n then
    old=S.inspect(t,n)
    requireThat(old,"SAMPLE_UNSUPPORTED")
    local info=old.info
    if name then available(info.file_writable,info.file_blocked_reason,"fx_ref") end
    if s.keys then available(info.keys_writable,info.keys_blocked_reason,"fx_ref") end
    depend(old.mode);depend(old.low);depend(old.high)
    depend(old.pathKey);depend(old.active and old.active.token or "-")
    depend(old.active and old.active.public.sha256 or "-")
    if old.active and old.active.public.root_ref then
      depend(old.active.public.root_ref)
      s.extra=true
    end
    s.before=old
  else
    requireThat(entry and entry.row.instrument and stock(entry.ident,true),"SAMPLE_UNSUPPORTED")
  end
  local low,high=old and old.low or 0,old and old.high or 127
  s.low,s.high=start or low,finish or high
  requireThat(s.low<=s.high,"INVALID_KEY_RANGE")
  if name then
    local a,reason=asset(name,ref)
    available(a,reason,reason==unavailable and "root_ref" or "file")
    -- A matching slot name after a project move does not attest its content.
    -- Check the caller's prior digest before considering an operation a no-op.
    available(not hash or a.public.sha256==hash,"SAMPLE_HASH_MISMATCH","if_sha256")
    depend(a.token);depend(a.public.sha256)
    if ref then depend(ref) end
    a.public.slot=0
    s.file=a
  end
  local before=summary(old and old.active,low,high)
  local after=summary(s.file or old and old.active,s.low,s.high)
  local text=(old and describe(before) or "新建空实例").." → "..describe(after).."（未试听、未重开）"
  local same=old and (not s.file or equalAsset(s.file,old.active)) and s.low==low and s.high==high
  return s,{before=before,after=after,trigger_verified=false,reopen_verified=false},text,same
end

local function currentNode(step)
  return currentFx(step.dst,step.node or step.added)
end
local function read(step)
  if step.sample.extra then S.guard() end
  local t,n=step.dst.t,currentNode(step)
  local x=S.inspect(t,n)
  if step.sample.extra then S.guard() end
  requireThat(x and x.mode and x.info.slots_complete and #x.info.slots<=1 and
    (#x.info.slots==0 or x.active) and x.low and x.high,"SAMPLE_READBACK_FAILED")
  requireThat(currentNode(step).idx==n.idx,"STALE_FX")
  return x
end
local function matches(x,file,low,high,mode)
  return equalAsset(x.active,file) and x.low==low and x.high==high and x.mode==mode
end
local function sameState(x,y)
  return matches(x,y.active,y.low,y.high,y.mode) and x.pathKey==y.pathKey
end
local function matchesNow(step,reverse,deleting)
  local s=step.sample
  if not step.snapshot or (s and (s.pending or not s.confirmed)) then return false end
  if stamp(step,reverse,deleting)~=step.snapshot then return false end
  if not s then return true end
  local ok,x=pcall(read,step)
  return ok and sameState(x,s.confirmed)
end
function S.owns(step,deleting)
  local host=step.appendHost
  if deleting and (not host or hostState(step,false)~=host) then return false end
  return matchesNow(step,false,deleting) and matchesNow(step,true,deleting)
    and (not deleting or hostState(step,true)==host)
end
local function writable(x,s)
  if s.keys then requireThat(x.info.keys_writable,x.info.keys_blocked_reason) end
end
local function write(step,x,field,target,writeTarget,remember)
  local t,n=step.dst.t,currentNode(step)
  local s=step.sample
  local function begin()
    writeTarget(step,n.idx)
    if s.extra then S.guard() end
    if remember and #s.owned==0 then remember(step) end
  end
  local a,lo,hi=x.active,x.low,x.high
  local other=surface(t,n.idx,true,step.added)
  requireThat(other,"SAMPLE_UNSUPPORTED")
  -- A previous field's successful readback cannot authorize overwriting
  -- a later edit, even when the instance predates this plan.
  local current=read(step)
  requireThat((not step.added or other==step.snapshot) and sameState(current,x),"SAMPLE_READBACK_FAILED")
  if field=="file" then
    local checked,err=asset(target.public.file,target.public.root_ref)
    requireThat(equalAsset(checked,target),err==unavailable and unavailable or "SAMPLE_CHANGED")
    -- FILE0 may take effect before DONE. Do not claim an unacknowledged
    -- assignment as our own, even if the slot currently names the target.
    begin()
    s.pending=true
    requireThat(r.TrackFX_SetNamedConfigParm(t,n.idx,"FILE0",target.path),"SAMPLE_WRITE_FAILED")
    a=target
    local staged=read(step)
    requireThat(matches(staged,a,lo,hi,x.mode) and surface(t,n.idx,true)==other,"SAMPLE_READBACK_FAILED")
    writeTarget(step,n.idx)
    if s.extra then S.guard() end
    requireThat(r.TrackFX_SetNamedConfigParm(t,n.idx,"DONE",""),"SAMPLE_WRITE_FAILED")
  else
    requireThat(current.info.keys_writable,current.info.keys_blocked_reason)
    local k=r.TrackFX_GetParamFromIdent(t,n.idx,keys[field].id)
    if field=="key_start" then lo=target else hi=target end
    requireThat(lo<=hi and fxDisplay(t,n,k,target/127)==tostring(target),"INVALID_KEY_RANGE")
    begin()
    requireThat(setFxParam(step,n,k,target/127),"SAMPLE_WRITE_FAILED")
  end
  local after=read(step)
  requireThat(matches(after,a,lo,hi,x.mode) and surface(t,n.idx,true)==other,"SAMPLE_READBACK_FAILED")
  if field=="file" then s.pending=nil end
  return after
end

function S.verify(step)
  local s=step.sample
  local now=read(step)
  writable(now,s)
  requireThat(matches(now,s.file or s.before.active,s.low,s.high,s.before.mode),"SAMPLE_READBACK_FAILED")
  local result=summary(now.active,now.low,now.high)
  result.instance_guid=now.info.instance_guid
  result.slots_verified,result.keys_verified=true,true
  result.trigger_verified,result.reopen_verified=false,false
  return result
end
function S.apply(step,writeTarget,remember)
  local s=step.sample
  local x=read(step)
  if step.added then
    requireThat(not x.active and x.low==0 and x.high==127,"SAMPLE_DEFAULT_CHANGED")
    s.before,s.confirmed=x,x
  else
    requireThat(sameState(x,s.before),"PLAN_CHANGED")
  end
  writable(x,s)
  s.owned={}
  local function change(field,old,want)
    if old==want then return end
    x=write(step,x,field,want,writeTarget,remember)
    s.owned[#s.owned+1]={field=field,old=old,value=want}
    if step.added then
      s.confirmed=x
      requireThat(matchesNow(step,false),"SAMPLE_READBACK_FAILED")
    end
  end
  if s.file and not equalAsset(x.active,s.file) then change("file",x.active,s.file) end
  -- Moving a range above its previous top must raise the top first. In
  -- every other case the new bottom is already legal. Reverse in LIFO order.
  if s.low>x.high then change("key_end",x.high,s.high) end
  change("key_start",x.low,s.low)
  change("key_end",x.high,s.high)
  return S.verify(step)
end
function S.reverse(step,writeTarget)
  local s=step.sample
  local function undo(a)
    local x=read(step)
    if a.field=="file" then
      if equalAsset(x.active,a.value) then write(step,x,a.field,a.old,writeTarget) end
    elseif x.info[a.field]==a.value then
      write(step,x,a.field,a.old,writeTarget)
    end
  end
  for i=#s.owned,1,-1 do pcall(undo,s.owned[i]) end
  local x,b=read(step),s.before
  return not s.pending and sameState(x,b)
end
function S.residue(step,index)
  local s=step.sample
  local n=step.node or step.added
  local row={journal_step=index,operation_index=step.operation,fx_ref=n and n.ref,track_ref=step.dst.actual,
             trigger_verified=false,reopen_verified=false}
  local ok,x=pcall(read,step)
  if not ok then row.error=s.extra and lost and unavailable or "SAMPLE_UNVERIFIED";return row end
  row.instance_retained=step.added and true or nil
  row.observed=summary(x.active,x.low,x.high)
  local b=s.before
  row.slot_unrestored=s.pending or not b or not equalAsset(x.active,b.active) or x.pathKey~=b.pathKey
  row.key_start_unrestored=not b or x.low~=b.low
  row.key_end_unrestored=not b or x.high~=b.high
  return row
end
return S
