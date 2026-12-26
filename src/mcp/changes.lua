-- Inserted in the fixed host Action. Only the native confirmation handler
-- can supply the commit phase. Rebuild this plan from live facts each time.
local proposing=op=="trial" or op=="choose"
local checking=op=="verify" or op=="commit" or op=="begin" or proposing
local expected=checking and a[4]
local first=checking and 5 or 4
if op=="preview" then
  requireThat(a[4] and a[5] and a[6] and a[7] and not a[8],"BAD_QUERY")
  a[4]="s,"..a[4]..","..a[5]..","..a[6]..","..a[7]
  a[5],a[6],a[7]=nil,nil,nil
end
local values,scope,native={},nil,nil
if proposing then
  local packed=a[first] or ""
  for v in packed:gmatch("[^,]+") do values[#values+1]=v end
  requireThat(table.concat(values,",")==packed,"BAD_VALUES")
  first=first+1
end
if a[first] and a[first]:sub(1,2)=="q," then
  local rounds,seconds,write,start,length=a[first]:match("^q,(%d+),(%d+),([01]),(%d+),(%d+)$")
  rounds,seconds=tonumber(rounds),tonumber(seconds)
  requireThat(rounds and rounds>=0 and rounds<=20 and seconds>=5 and seconds<=600 and
    (op~="choose" or write=="1") and op~="commit","BAD_SCOPE")
  scope={max_rounds=rounds,duration_seconds=seconds,ranges=array(),
         delivery=write=="1" and "apply_selected" or "compare_only"}
  if length~="0" then
    scope.render=window(start,length)
    if a[first+1] and a[first+1]:sub(1,2)=="r," then
      first=first+1
      local pos,id,share=a[first]:match("^r,([%a_]+),([%w_%-]+),([01])$")
      requireThat((pos=="master" and id=="-") or
        ((pos=="post_fx" or pos=="post_fader") and id~="-"),"BAD_RENDER_TARGET")
      native=scope.render
      native.position=pos
      native.track_ref=id~="-" and id or nil
      native.recipient=share=="1" and "mcp_client" or "local"
      pcm=nil
    end
    result.window=scope.render
  end
  result.scope=scope
  first=first+1
end
requireThat(scope or not (proposing or op=="begin"),"BAD_SCOPE")
local listenOnly=native and scope.max_rounds==0 and scope.delivery=="compare_only" and #a==first-1
requireThat(listenOnly or ((not scope or scope.max_rounds>0) and #a>=first and #a-first<80),"BAD_BATCH_SIZE")
if #a-first>=32 then
  for i=first,#a do requireThat(a[i]:sub(1,2)=="n,","BAD_BATCH_SIZE") end
end
local objects,byTrack,known={},{},{}
local graph={edges={},virtual={},main={}}
local steps,notes,dependencies,seen={},{},{},{}
local changes,skipped=array(),array()
result.tracks=nil
result.changes,result.skipped,result.warnings=changes,skipped,array()
result.unchanged=array()
result.unchanged[1],result.unchanged[2]="main_outputs","fx_chain"
local function reject(code)
  result.changes=array()
  result.error=code
  result.state="rejected"
  result.writes_performed=0
  return result
end
local function check(ok,code) requireThat(ok,code) end
local function rawName(t)
  local ok,name=r.GetSetMediaTrackInfo_String(t,"P_NAME","",false)
  check(ok and type(name)=="string","READ_UNAVAILABLE")
  return name
end
local function decode(s)
  check(#s>0 and #s%2==0 and #s<=512 and s:match("^%x+$"),"BAD_NAME")
  local name=s:gsub("%x%x",function(x) return string.char(tonumber(x,16)) end)
  check(safe(name) and name:find("%S"),"BAD_NAME")
  return name
end
local function depend(value)
  local s=tostring(value)
  dependencies[#dependencies+1]=#s..":"..s
end
local function protect(t)
  local reason=reader.routeWriteBlocked(t,number)
  if reason then error({error=(reason:gsub(" ","_"))},0) end
end
protect(nil)
for i=0,count-1 do
  local t=r.GetTrack(proj,i)
  local id=ref(t)
  check(not known[id],"AMBIGUOUS_TRACK")
  known[id]=t
end
local function target(id)
  if objects[id] then return objects[id] end
  local t=known[id]
  check(t,"STALE_TARGET")
  protect(t)
  local name=rawName(t)
  check(safe(name),"UNSAFE_TRACK_NAME")
  local row=identity(t)
  local o={t=t,id=id,name=name,display=row.name,row=row}
  objects[id],byTrack[t]=o,o
  depend(id);depend(name);depend(row.parent_ref or "-")
  return o
end
local function capacity(o)
  if not o.n then
    local n=number(o.t,"I_NCHAN")
    check(n>=2 and n<=128 and n%2==0,"INVALID_CHANNEL_COUNT")
    o.n=n
    depend(o.id);depend(n);depend(number(o.t,"B_MAINSEND"))
  end
  return o.n
end
local function caption(o)
  local tag=o.new and o.id or string.format("#%d",o.row.number)
  return tag.." "..encode(o.display)
end
local needsRack=false
local function inspectRender(native)
  if native.track_ref then
    local source=target(native.track_ref)
    native.track_number=source.row.number
    native.name=source.row.name
  end
  -- Fail closed if the copy is missing a plug-in, media or a track.
  depend(count)
  for idx=-1,count-1 do
    local t=idx<0 and r.GetMasterTrack(proj) or r.GetTrack(proj,idx)
    depend(reader.guid(t));depend(r.TrackFX_GetCount(t))
    for _,node in ipairs(fxTree(t).order) do
      fxAvailable(t,node)
      if node.kind=="trim" then needsRack=true end
      depend(node.ident);depend(node.id);depend(r.TrackFX_GetEnabled(t,node.idx))
    end
    for j=0,r.CountTrackMediaItems(t)-1 do
      local it=r.GetTrackMediaItem(t,j)
      local take=r.GetActiveTake(it)
      if take and not r.TakeIsMIDI(take) then
        local source=r.GetMediaItemTake_Source(take)
        if not (source and r.GetMediaSourceSampleRate(source)>0 and r.GetMediaSourceNumChannels(source)>0) then
          -- No path, source filename or item chunk. A stale item may not
          -- have a usable GUID, so keep the track and position regardless.
          local ok,id=pcall(itemRef,it)
          local _,name=r.GetSetMediaItemTakeInfo_String(take,"P_NAME","",false)
          local trackName=reader.name(t)
          error({error="SOURCE_UNAVAILABLE",operation_index=result.operation_index,
            track_ref=ref(t),track_number=idx+1,track_name=safe(trackName) and trackName or nil,
            item_ref=ok and id or nil,item_name=safe(name) and name or nil,
            start_ms=r.GetMediaItemInfo_Value(it,"D_POSITION")*1000},0)
        end
      end
    end
  end
end
if native then inspectRender(native) end
local function add(kind,item,detail,step)
  step.kind,step.operation=kind,result.operation_index
  steps[#steps+1]=step
  changes[#changes+1]=item
  notes[#notes+1]=detail
end
local function existingMatches(src,dst,idx,from,to,volume,mode,midi)
  local item,level=route(src,0,idx)
  return item.peer.track_ref==ref(dst) and item.source_first==from and item.destination_first==to
    and item.source_count==2 and item.destination_count==2 and not item.muted and item.mode_id==(mode or 0)
    and item.midi_enabled==(midi or false) and (not midi or r.GetTrackSendInfo_Value(src,0,idx,"I_MIDIFLAGS")==0) and math.abs(level-(volume or 1))<=1e-9,item
end
-- A stable FX reference binds the owning track and the exact plug-in GUID.
-- Numeric indices are only used inside this synchronous Action.
local function fxValue(step,readback)
  local t,n=step.dst.t,step.node
  fxAvailable(t,n)
  if step.kind=="bypass" then
    check(n.kind~="trim","PROTECTED_FX")
    local k=r.TrackFX_GetParamFromIdent(t,n.idx,":bypass")
    check(k>=0 and reader.fxParamSafe(t,n,k),"BYPASS_CONTROLLED")
    return not r.TrackFX_GetEnabled(t,n.idx)
  end
  check(step.k<r.TrackFX_GetNumParams(t,n.idx),"STALE_PARAM")
  local row=parameter(t,n,step.k,readback)
  check(not row.blocked_reason,row.blocked_reason)
  check(row.param_ref==step.param,"STALE_PARAM")
  return row.value_normalized,row
end
local function fxEqual(x,y)
  return x==y or (type(x)=="number" and type(y)=="number" and math.abs(x-y)<=1e-6)
end
-- Each slot belongs to the immutable plan. A proposal supplies only numbers.
local function unpackValue(bits)
  check(bits and #bits==16 and bits:match("^%x+$"),"BAD_VALUES")
  local raw=bits:gsub("%x%x",function(x) return string.char(tonumber(x,16)) end)
  local v=string.unpack(">d",raw)
  check(v==v and math.abs(v)<math.huge,"BAD_VALUES")
  return v
end
local function bounded(i,bits,unit,min,max)
  local lo,hi=bits:match("^(%x+),(%x+)$")
  if not lo then return unpackValue(bits) end
  check(scope,"SCOPE_REQUIRED")
  lo,hi=unpackValue(lo),unpackValue(hi)
  check(min<=lo and lo<hi and hi<=max,"INVALID_RANGE")
  local slot=#scope.ranges+1
  local range={slot=slot,operation_index=i,unit=unit,min=lo,max=hi}
  scope.ranges[slot]=range
  local value=proposing and unpackValue(values[slot]) or lo
  if value<lo or value>hi then error({error="SCOPE_EXCEEDED",allowed=range},0) end
  return value,range
end
local function describeRange(range)
  local function fmt(v)
    local short=string.format("%.12g",v)
    return tonumber(short)==v and short or string.format("%.17g",v)
  end
  return string.format("变量 %d  [%s, %s]",range.slot,fmt(range.min),fmt(range.max))
end
local function planGain(i,id,delta,range)
  check(known[id],"STALE_TARGET")
  local o=target(id)
  check(not o.gain and not o.volumeEnvelope,"DUPLICATE_OPERATION")
  o.gain=true
  local t=o.t
  check(delta>=-12 and delta<=6,"INVALID_GAIN")
  for _,field in ipairs({"<VOLENV","<VOLENV2","<VOLENV3"}) do
    -- REAPER may return a dormant envelope handle even on an empty track.
    local env=r.GetTrackEnvelopeByChunkName(t,field)
    check(not env or (not envIO.active(env) and
      r.CountEnvelopePoints(env)==0 and r.CountAutomationItems(env)==0),"GAIN_AUTOMATED")
  end
  local before=number(t,"D_VOL")
  local after=before*10^(delta/20)
  check(before>0 and before*10^((range and range.max or delta)/20)<=4,"GAIN_UNAVAILABLE")
  -- RPP serialization rounds faders. Keep full precision in the live stamp.
  depend(string.format(native and "%.10g" or "%.17g",before))
  capacity(o)
  local sends=0
  for cat=0,1 do
    local n=r.GetTrackNumSends(t,cat)
    depend(n)
    for j=0,n-1 do
      local function get(k) return r.GetTrackSendInfo_Value(t,cat,j,k) end
      local mode=get("I_SENDMODE")
      depend(mode);depend(get("I_DSTCHAN"));depend(get("I_SRCCHAN"))
      if cat==0 then depend(ref(get("P_DESTTRACK"))) end
      if mode==0 then sends=sends+1 end
    end
  end
  if scope and scope.render and not native then
    if op=="begin" or op=="trial" then stem(t,scope.render,before,after)
    else
      local reason=mediaReason(t,scope.render)
      check(not reason,reason)
    end
  end
  if delta==0 and (not range or proposing) then skipped[#skipped+1]=i;return end
  local item={op="track.set_gain",track_ref=id,before_db=db(before),post_fader_sends=sends}
  if range and not proposing then item.range=range
  else item.delta_db,item.after_db=delta,db(after) end
  local detail=string.format("%s 推子 %.2f dB，推子后发送 %d 路，",caption(o),item.before_db,sends)
    ..(range and describeRange(range) or string.format("%+.9g",delta)).." dB（相对原值）"
  add("gain",item,detail,{dst=o,before=before,after=after})
end
local function planFx(i,id,param,value,range,display)
  local trackID=id:match("^([%w_]+)_fx_%x+$")
  check(trackID and known[trackID],"STALE_TARGET")
  local o=target(trackID)
  local t=o.t
  local n=resolveFx(t,id)
  fxAvailable(t,n)
  local key=id..":"..(param or "bypass")
  check(not seen[key],"DUPLICATE_OPERATION")
  seen[key]=true
  local kind=param and "param" or "bypass"
  local step={kind=kind,dst=o,node=n,param=param,after=value}
  if param then
    step.k=tonumber(param:match("^k(%d+)_"))
    check(step.k and (display or (value>=0 and value<=1)),"INVALID_PARAM")
  end
  local before,row=fxValue(step)
  step.before=before
  if row and row.writable_enum then
    local options=row.options
    local choice
    for j,s in ipairs(options) do
      if display and s:lower()==display:lower() then choice=j;break end
    end
    if not choice then
      error({error=display and "ENUM_VALUE_UNKNOWN" or "ENUM_DISPLAY_REQUIRED",
        operation_index=i,param_ref=param,options=options},0)
    end
    step.enumBefore,step.enumAfter=row.display,options[choice]
    step.enumMap=table.concat(options,"\n")
    depend(step.enumMap)
    value=(choice-1)/(#options-1)
    step.after=value
  elseif display then
    value=resolveNumeric(display,function(x) return fxDisplay(t,n,step.k,x) end,0,1)
    local want,unit=numericDisplay(display)
    local now,u=numericDisplay(row.display)
    if now==want and unit==u then value=before end
    step.after,step.display=value,display
  end
  local meta=fxInfo(t,n)
  check(safe(meta.name) and safe(meta.plugin_name),"FX_UNAVAILABLE")
  local path={}
  local p=n
  while p and p.id~="" do
    check(safe(p.name),"UNSAFE_FX_NAME")
    table.insert(path,1,tostring(p.pos).." "..encode(p.name))
    depend(p.id);depend(p.ident);depend(p.name);depend(p.pos);depend(r.TrackFX_GetEnabled(t,p.idx))
    p=p.parent
  end
  depend(meta.chain_enabled);depend(meta.plugin_name);depend(before)
  local item={fx_ref=id,track_ref=trackID,op=param and "fx.set_param" or "fx.set_bypass",
              before=before,after=value,plugin_name=meta.plugin_name,fx_name=meta.name}
  local summary=caption(o).." / "..table.concat(path," / ").." ("..meta.plugin_name..")"
  if param then
    check(safe(row.name),"UNSAFE_PARAM_NAME")
    local function fmt(v,display)
      local text=string.format("%.9g",v)
      return safe(display) and text.." ("..encode(display)..")" or text
    end
    item.param_ref=param
    item.name,item.unit=row.name,"normalized"
    item.display_before,item.display_after=row.display,step.enumAfter or fxDisplay(t,n,step.k,value)
    depend(row.name);depend(item.display_before or "")
    if not range then depend(item.display_after or "") end
    if range and not proposing then
      item.after,item.display_after,item.range=nil,nil,range
    end
    summary=summary.." / "..encode(row.name).." [0–1] "..fmt(before,item.display_before)
      .." → "..(range and describeRange(range) or fmt(value,item.display_after))
  else
    if n.kids then
      local total=0
      local function visit(node)
        for _,kid in ipairs(node.kids or {}) do
          total=total+1
          depend(kid.id);depend(kid.parent.id);depend(kid.ident)
          visit(kid)
        end
      end
      visit(n)
      item.descendants=total
      summary=summary..string.format("（容器内 %d 个 FX）",total)
    end
    summary=summary..(value and "  启用 → 旁通" or "  旁通 → 启用")
  end
  local same=fxEqual(before,value)
  if step.enumAfter then same=step.enumBefore==step.enumAfter end
  if same and (not range or proposing) then skipped[#skipped+1]=i;return end
  if result.unchanged[2] then result.unchanged[2]="fx_structure" end
  add(kind,item,summary,step)
end
local function planEnvelope(spec)
  local targetSpec,unit,data=spec:match("^a,(%a+,[%w_]+,[%w_%-]+,%d+,%d+),([%a_]+),([%w_%-]+)$")
  check(targetSpec and not scope,"BAD_ENVELOPE")
  local x=envIO.resolve(targetSpec)
  local row=x.row
  local o=target(row.track_ref)
  check(not row.blocked_reason,row.blocked_reason)
  local key=row.fx_ref and row.fx_ref..":"..row.param_ref or x.key
  check(not seen[key] and not (row.lane=="volume" and o.gain),"DUPLICATE_OPERATION")
  seen[key]=true
  if row.lane=="volume" then o.volumeEnvelope=true end
  if row.lane=="fx" then
    check(safe(row.name) and safe(row.parameter),"UNSAFE_PARAM_NAME")
    if result.unchanged[2] then result.unchanged[2]="fx_structure" end
  end
  local old,n
  old,n,x.outside,x.indices,x.total=envIO.points(x,0,256)
  check(n<=256,"ENVELOPE_RANGE_TOO_LARGE")
  local after=envIO.parse(x,unit,data,unpackValue,decode)
  if n==0 and #after==0 then skipped[#skipped+1]=result.operation_index;return end
  local action=unit=="clear" and "envelope.clear" or "envelope.write"
  -- Bind the affected interval, active/scaling state and target; keep edits
  -- elsewhere by taking the rollback snapshot anew at commit.
  depend(row.active);depend(x.mode);depend(row.name or "");depend(row.parameter or "")
  if not row.active then depend(x.base) end
  for _,p in ipairs(old) do depend(string.pack("ddd",p.time_ms,p.value,p.tension));depend(p.shape) end
  for _,p in ipairs(after) do depend(string.pack("d",p.value));depend(p.display or "") end
  local name=row.lane=="fx" and (encode(row.name).." / "..encode(row.parameter)) or row.lane
  local detail=string.format("%s · %s [%d, %d) ms · %s · %d → %d 点%s",
    caption(o),name,row.start_ms,row.end_ms,row.unit,n,#after,(row.active or #after==0) and "" or " · 启用包络")
  if #after>0 then
    local lo,hi=math.huge,-math.huge
    for _,p in ipairs(after) do lo=math.min(lo,p.value);hi=math.max(hi,p.value) end
    detail=detail..string.format(" [%.6g, %.6g]",lo,hi)
    if x.byDisplay then
      local a,b=x.format(lo),x.format(hi)
      check(safe(a) and safe(b),"DISPLAY_UNIT_UNAVAILABLE")
      detail=detail.." · "..encode(a).." 至 "..encode(b)
    end
  end
  add("envelope",{op=action,target=row,before=old,after=after},detail,
      {dst=o,x=x,action=action,after=after})
end
--@@PROJECT@@
--@@INSERT@@
--@@REMOVE@@
local creates,gains=0,0
local newTracks,folders={},false
for k=first,#a do
  local i=k-first+1
  result.operation_index=i
  local spec=a[k]
  local cid,cname=spec:match("^c,(local_[%w_]+),(%x+)$")
  local rgb,parent
  if not cid then
    cid,cname,rgb,parent=spec:match("^c,(local_[%w_]+),(%x+),([%x%-]+),([%w_%-]+)$")
    if rgb=="-" then rgb=nil end
    if parent=="-" then parent=nil end
    check(not rgb or (#rgb==6 and rgb:match("^%x+$")),"BAD_COLOR")
  end
  local nid,nname=spec:match("^n,([%w_]+),(%x+)$")
  local sid,did,f,d,expand=spec:match("^s,([%w_]+),([%w_]+),(%d+),(%d+),([01])$")
  local sendDb,mode,midi=0,0,false
  if not sid and spec:sub(1,2)=="s," then
    local bits
    sid,did,f,d,expand,bits=spec:match("^s,([%w_]+),([%w_]+),(%d+),(%d+),([01]),(%x+)$")
    if not sid then
      sid,did,f,d,expand,bits,mode,midi=spec:match("^s,([%w_]+),([%w_]+),(%d+),(%d+),([01]),(%x+),([013]),([01])$")
      mode,midi=tonumber(mode),midi=="1"
    end
    check(sid,"BAD_QUERY")
    sendDb=unpackValue(bits)
    check(sendDb>=-60 and sendDb<=0,"INVALID_GAIN")
  end
  local bid,flag=spec:match("^b,([%w_]+),([01])$")
  local fid,param,bits=spec:match("^p,([%w_]+),([%w_]+),([%x,]+)$")
  local uid,up,ud=spec:match("^u,([%w_]+),([%w_]+),(%x+)$")
  local gid,gain=spec:match("^g,([%w_]+),([%x,]+)$")
  if native then check(gid or fid or uid or bid or nid,"UNSUPPORTED_RENDER_OPERATION")
  elseif scope and scope.render then check(nid or (gid and gains<4),"RENDER_REQUIRES_GAINS") end
  if spec:match("^d,") then
    planRemoval(spec)
  elseif spec:match("^y,") then
    filePlan(spec)
  elseif spec:match("^[jzt],") then
    projectStep(spec)
  elseif spec:match("^a,") then
    planEnvelope(spec)
  elseif spec:match("^[eE],") then
    check(not scope,"UNSUPPORTED_SCOPE_OPERATION")
    planEdit(spec)
  elseif spec:match("^[xwM],") then
    check(not scope,"UNSUPPORTED_SCOPE_OPERATION")
    planInsert(spec)
  elseif gid then
    if native and native.position=="post_fx" and native.track_ref==gid then
      return reject("POST_FX_EXCLUDES_FADER")
    end
    gains=gains+1
    planGain(i,gid,bounded(i,gain,"delta_db",-12,6))
  elseif bid then
    planFx(i,bid,nil,flag=="1")
  elseif uid then
    planFx(i,uid,up,nil,nil,decode(ud))
  elseif fid then
    planFx(i,fid,param,bounded(i,bits,"normalized",0,1))
  elseif cid then
    check(#cid<=46 and not objects[cid],"DUPLICATE_LOCAL_REF")
    if creates==0 then
      local depth=0
      for j=0,count-1 do depth=depth+number(r.GetTrack(proj,j),"I_FOLDERDEPTH") end
      check(depth==0,"OPEN_FOLDER_AT_END")
    end
    creates=creates+1
    local name=decode(cname)
    local o={id=cid,t={},name=name,display=name,n=2,new=true,
             row={track_ref=cid,name=name,number=count+creates}}
    objects[cid],byTrack[o.t],graph.virtual[o.t]=o,o,true
    o.rgb=rgb
    if parent then
      folders=true
      local ancestor=newTracks[creates-1]
      while ancestor and ancestor.id~=parent do ancestor=ancestor.folder end
      check(ancestor,"INVALID_FOLDER_PARENT")
      o.folder=ancestor
    end
    o.depth=o.folder and o.folder.depth+1 or 0
    newTracks[creates]=o
    add("create",{op="track.create",local_ref=cid,name=name,position="end",channels=2,
      color_rgb=rgb,parent_local_ref=parent},
      "在工程末尾新增双声道轨道 "..caption(o)..(parent and " → "..parent or "")..
      (rgb and "  #"..rgb or ""),{dst=o,name=name})
  elseif nid then
    local o=target(nid)
    check(not o.renamed,"DUPLICATE_RENAME")
    local name=decode(nname)
    o.renamed=true
    depend(o.name==name)
    if o.name==name then
      skipped[#skipped+1]=i
    else
      add("rename",{op="track.rename",target=nid,before=o.name,after=name},
        "改名 "..caption(o).." → "..encode(name),{dst=o,before=o.name,name=name})
      o.name,o.display=name,name
    end
  elseif spec:match("^h,") then
    check(not scope,"UNSUPPORTED_SCOPE_OPERATION")
    local id,on=spec:match("^h,([%w_]+),([01])$")
    check(id,"BAD_QUERY")
    local src=target(id)
    check(not src.mainEdit,"DUPLICATE_OPERATION")
    src.mainEdit=true
    local before=src.new and 1 or number(src.t,"B_MAINSEND")
    local after=tonumber(on)
    depend(before)
    if before==after then skipped[#skipped+1]=i
    else
      local parent=not src.new and r.GetParentTrack(src.t)
      if parent and after==1 then
        check(not reader.feedbackPath(src.t,parent,number,graph),"FEEDBACK_BLOCKED")
      end
      -- Only subsequent steps see this change. A later disable cannot
      -- justify a feedback loop earlier in the same batch.
      graph.main[src.t]=after
      result.unchanged[1]="hardware_outputs"
      add("main",{op="routing.set_main_send",track_ref=id,parent_ref=src.row.parent_ref,
          before=before==1,enabled=after==1},
          caption(src)..(after==1 and " 开启" or " 关闭")..(parent and "直达父轨" or "直达 Master")..
          (after==0 and "（保留显式发送，可能静音）" or ""),{dst=src,before=before,after=after})
    end
  elseif sid then
    check(sid~=did,"SAME_TRACK")
    local src,dst=target(sid),target(did)
    local from,to=tonumber(f),tonumber(d)
    check(from>=1 and from<=127 and from%2==1 and to>=1 and to<=127 and to%2==1,"BAD_QUERY")
    local mapping=table.concat({sid,did,from,to},",")
    check(not seen[mapping],"DUPLICATE_OPERATION")
    seen[mapping]=true
    local before=capacity(dst)
    local required=reader.requiredChannels(before,to-1)
    if #a==first then
      result.source,result.destination=src.row,dst.row
      result.destination_channels={current=before,required=required}
    end
    if to>1 then result.warnings[1]="DETECTOR_INPUT_NOT_VERIFIED" end
    if from+1>capacity(src) then return reject("SOURCE_CHANNELS_UNAVAILABLE") end
    local reason,detail,matches=reader.sendError(src.t,dst.t,
      {srcChan=from-1,dstChan=to-1,number=number,graph=graph})
    if reason=="FEEDBACK BLOCKED" then
      result.conflict_path=array()
      for j,tr in ipairs(detail) do
        result.conflict_path[j]=byTrack[tr] and byTrack[tr].row or identity(tr)
      end
      return reject("FEEDBACK_BLOCKED")
    end
    depend(matches or 0)
    if reason then
      if not matches then return reject((reason:gsub(" ","_"))) end
      result.match_count=matches
      if matches>1 then return reject("AMBIGUOUS_SEND") end
      local ok,item=existingMatches(src.t,dst.t,detail,from,to,10^(sendDb/20),mode,midi)
      result.existing=item
      if not ok or required>before then return reject("SEND_CONFLICT") end
      skipped[#skipped+1]=i
    else
      if required>before then
        if expand~="1" then return reject("CHANNEL_EXPANSION_REQUIRED") end
        add("expand",{target=did,field="channel_count",before=before,after=required},
          string.format("目标轨从 %d 扩展到 %d 声道。%s",before,required,caption(dst)),
          {dst=dst,before=before,after=required})
        dst.n=required
      end
      local edges=graph.edges[src.t] or {}
      edges[#edges+1]=dst.t
      graph.edges[src.t]=edges
      local send={source_ref=sid,add_audio_send_to=did,from=array(),to=array(),
                  position=sendPositions[mode],gain_db=sendDb,send_midi=midi}
      send.from[1],send.from[2],send.to[1],send.to[2]=from,from+1,to,to+1
      add("send",send,string.format("发送 %s %s → %s %s，%s，%g dB，%s",
        caption(src),reader.pairName(from-1),caption(dst),reader.pairName(to-1),
        ({[0]="推子和声像后",[1]="FX 前",[3]="FX 后、推子前"})[mode],sendDb,midi and "音频及全部 MIDI" or "仅音频"),
        {src=src,dst=dst,from=from,to=to,volume=10^(sendDb/20),mode=mode,midi=midi})
    end
  else return reject("BAD_QUERY") end
end
if folders then check(creates==#a-first+1,"FOLDERS_REQUIRE_CREATE_BATCH") end
result.operation_index=nil
check(r.EnumProjects(-1,"")==proj and "r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
result.writes_performed=0
if scope then
  check(listenOnly or #scope.ranges>0,"EMPTY_SCOPE")
  check(not scope.render or native or gains>0,"RENDER_REQUIRES_GAINS")
  check(not proposing or #values==#scope.ranges,"BAD_VALUES")
  table.insert(notes,1,string.format("一次授权，最多 %d 轮，%d 秒。%s",scope.max_rounds,scope.duration_seconds,
    scope.delivery=="apply_selected" and "允许客户端选中一轮后一次写入全部改动（含固定项）。" or "仅比较，禁止写回。"))
  if native then
    local point=native.position=="master" and "完整母带（含总线及母带 FX）" or
      (caption(objects[native.track_ref])..(native.position=="post_fx" and "  FX 后、推子前" or "  推子后"))
    table.insert(notes,2,string.format("本机临时工程副本 · %s · %d 至 %d ms · 48 kHz 双声道。",point,native.start_ms,native.end_ms))
    table.insert(notes,3,native.recipient=="mcp_client" and
      "允许向本次 MCP 客户端发送此片段的原始与候选 WAV 用于听评。客户端可能转发给远程模型。" or
      "只返回指标，音频仅在本机试听。")
  elseif scope.render then
    table.insert(notes,2,string.format("从 %d ms 起取 %d ms，轨道 FX 前素材乘推子求和。忽略 FX、声像、路由、静音及推子自动化。停止走带后可用系统默认输出试听 A/B。",scope.render.start_ms,scope.render.duration_ms))
  else table.insert(notes,2,"仅校验参数与变更，不渲染音频。") end
elseif #steps==0 then result.state="already_satisfied";return result end
-- Length-prefixed facts, not a whole-project revision. Keep this private.
local evidence=table.concat(dependencies):gsub(".",function(c) return string.format("%02x",c:byte()) end)
if evidence=="" then evidence="-" end
if native then
  if renderCopy then
    expected=expected:match("^([^_]+)_")
  else
    local tag=renderStamp()
    if exporting then tag=string.format("%016x",fold(fold(5381,tag),exporting)) end
    -- Private dependency marker for the host, never a caller-provided path.
    if needsRack then tag=tag.."_rack" end
    if checking and expected:match("^([^_]+)_")==evidence and expected~=evidence.."_"..tag then
      return reject("SOURCE_CHANGED")
    end
    evidence=evidence.."_"..tag
  end
end
if steps[1] and steps[1].kind=="file" and changes[1].op=="media.synthesize" then
  if renderCopy then expected=expected:match("^([^_]+)_")
  else evidence=evidence.."_"..string.format("%016x",fold(5381,exporting)) end
end
if checking and evidence~=expected then return reject("PLAN_CHANGED") end
if op=="commit" and steps[1] and steps[1].kind=="file" then
  result.state="file_ready"
  return result
end
if op=="begin" or (op=="trial" and not renderCopy) then
  result.state=op=="begin" and "authorized" or "candidate"
  return result
end
if #steps==0 and not listenOnly then result.state="already_satisfied";return result end
if op~="commit" and op~="choose" and not renderCopy then
  result.state="previewed"
  if #skipped>0 then notes[#notes+1]=string.format("已满足 %d 项，跳过。",#skipped) end
  result.confirmation_text=table.concat(notes,"\n")
  if op=="prepare" or op=="verify" then proof=evidence end
  return result
end
--@@EXECUTE@@
