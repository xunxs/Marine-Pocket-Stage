-- Inserted in the fixed host Action. Only the native confirmation handler
-- can supply the commit phase. Rebuild this plan from live facts each time.
-- A first proposal must pass the same slot and note checks before the
-- host takes a key or opens ASK. Stay in verify: no PCM, proof or write.
local variants=a[#a]:sub(-9)==",variants" and {} or nil
if op=="variant" then
  -- A private page reuses the original proof, including the selected
  -- round's MIDI stamp. It never enters the renderer or the writer.
  requireThat(variants and not renderCopy and a[8],"BAD_QUERY")
  variants.path=a[5]
  variants.page={offset=tonumber(table.remove(a,6)),limit=tonumber(table.remove(a,6))}
  op=variants.path:find("|",1,true) and "trial" or "begin"
  if op=="begin" then table.remove(a,5) end
end
local initial=op=="verify" and a[5] and a[5]:match("^first,(.*)$")
local proposing=initial or op=="trial" or op=="choose"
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
  local packed=initial or a[first] or ""
  requireThat(not initial or packed~="-","BAD_VALUES")
  -- Only the host's automatic fixed candidate has no variable values.
  if variants then
    requireThat(not initial and packed:sub(1,1)=="V","BAD_VALUES")
    variants.path=packed
  elseif packed~="-" then
    for v in packed:gmatch("[^,]+") do values[#values+1]=v end
    requireThat(#values>0 and table.concat(values,",")==packed,"BAD_VALUES")
  end
  first=first+1
end
-- Only explicit source choices carry a suffix. Older Actions reject them.
local choice,monitor
areaGuard.plan(first)
if a[first] and (a[first]:find("^q,") or a[first]:find("^y,render,") or a[first]:find("^y,stems,")) then
  choice=a[first]:match(",([pb])$")
  if choice then a[first]=a[first]:sub(1,-3) end
end
if a[first] and a[first]:sub(1,2)=="q," then
  local header,range=a[first]:match("^(q,[%d,]+),region,(.+)$")
  local rounds,seconds,write,start,length=(header or a[first]):match("^q,(%d+),(%d+),([01]),(%d+),(%d+)$")
  rounds,seconds=tonumber(rounds),tonumber(seconds)
  requireThat(rounds and rounds>=0 and rounds<=20 and seconds>=5 and seconds<=600 and
    (op~="choose" or write=="1") and op~="commit","BAD_SCOPE")
  scope={max_rounds=rounds,duration_seconds=seconds,ranges=array(),
         delivery=write=="1" and "apply_selected" or "compare_only"}
  if length~="0" then
    local private=a[first+1] and a[first+1]:match("^r,.*,0$")
    scope.render=window(start,length,private and localRenderMs)
    requireThat(scope.render.duration_ms*rounds<=80000,"LOCAL_AUDITION_BUDGET")
    if a[first+1] and a[first+1]:sub(1,2)=="r," then
      first=first+1
      local pos,id,share=a[first]:match("^r,([%a_]+),([%w_%-]+),([01m])$")
      if not pos then
        local lead
        pos,id,lead,share=a[first]:match("^r,([%a_]+),([%w_%-]+),(%d+),([01m])$")
        if pos then
          lead=tonumber(lead)
          requireThat(lead>0 and lead<=4000 and lead<=scope.render.start_ms,"BAD_WINDOW")
          scope.render.pre_roll_ms=lead
        end
      end
      requireThat((pos=="master" and id=="-") or
        ((pos=="post_fx" or pos=="post_fader") and id~="-"),"BAD_RENDER_TARGET")
      native=scope.render
      native.position=pos
      native.track_ref=id~="-" and id or nil
      native.recipient=share=="1" and "mcp_client" or share=="m" and "metrics_only" or "local"
      pcm=nil
    end
    result.window=scope.render
  end
  result.scope=scope
  requireThat(not (choice or range) or native,"BAD_SCOPE")
  if range then
    -- Never let a later phase resolve the word "selected" to another object.
    requireThat(range:match("^rg_") or range:match("^az_"),"BAD_SCOPE")
    local region,at,ms=regionWindow(range,native.recipient=="local" and localRenderMs)
    requireThat(at==native.start_ms and ms==native.duration_ms,region.area_ref and "AREA_CHANGED" or "REGION_CHANGED")
    if region.area_ref then result.area,areaGuard.render=region,range
    else result.region=region end
  end
  if scope.render and not native then reader.audioSource(proj,nil,false) end
  first=first+1
end
requireThat(scope or not (proposing or op=="begin"),"BAD_SCOPE")
local listenOnly=native and scope.max_rounds==0 and scope.delivery=="compare_only" and #a==first-1
if variants then
  requireThat(native and scope.max_rounds>=2 and #a==first and
    a[first]:match("^e,[%w_]+,%x+,notes,[ms]%x+,") and a[first]:find(",within,",1,true) and
    not a[first]:find(",vary,",1,true),"BAD_SCOPE")
  a[first]=a[first]:sub(1,-10)
  scope.note_variants=true
  noteIO.variants=variants
end
requireThat(not native or native.recipient~="metrics_only" or listenOnly,"BAD_SCOPE")
requireThat(listenOnly or ((not scope or scope.max_rounds>0) and #a>=first and #a-first<80),"BAD_BATCH_SIZE")
local operationLimit=32
if #a-first>=operationLimit then
  for i=first,#a do requireThat(a[i]:sub(1,2)=="n,","BAD_BATCH_SIZE") end
end
-- Envelope steps may precede the event steps in the same request.
local eventBatch,envelopeBatch=false,false
local noteImage,newTakes
local satisfiedEnvelopes={}
for i=first,#a do
  if a[i]:match("^[aA],") then envelopeBatch=true end
  local event=a[i]:match("^e,[%w_]+,%x+,(%a+),")
  if native and scope and (event=="notes" or a[i]:match("^[ME],")) then noteImage=5381 end
  if event=="notes" or event=="bend" or a[i]:match("^[ME],") then eventBatch=true end
end
local objects,byTrack,known={},{},{}
local graph={edges={},virtual={},main={}}
local writer=(function()
--@@WRITE_MODEL@@
end)()
local steps,notes,dependencies,seen={},{},{},{}
local satisfiedRoutes={}
local satisfiedFx={}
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
-- Native renders bind the complete project on both sides of the copy.
-- Charge the actual length-prefixed, hex-encoded facts as we collect them.
-- The host still checks the entire frame including review text and JSON.
local evidenceBytes=0
local function depend(value)
  local s=tostring(value)
  local fact=#s..":"..s
  -- The private wet reload check compares raw facts locally, with no frame.
  if native and not (renderCopy and renderCopy.recheck) then
    evidenceBytes=evidenceBytes+2*#fact
    if evidenceBytes>replyLimit then
      error({error="RESULT_TOO_LARGE",details={phase="render_preflight",
        resource="evidence_bytes",observed=evidenceBytes,limit=replyLimit}},0)
    end
  end
  dependencies[#dependencies+1]=fact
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
-- The planner quotes display labels only. Its local encode does not affect
-- the response encoder, values, or proof. NUL cannot occur in a JSON label
-- or other validated heading text. Never parse names out of finished lines.
local json,labels=encode,{}
local function shortQuote(quoted)
  return (quoted:gsub('\\u0022','\\"'):gsub('\\u005c','\\\\'))
end
local function heading(full,compact,abbreviated,reference)
  if abbreviated and #abbreviated>=#compact then abbreviated=nil end
  if reference and #reference>=#compact then reference=nil end
  if full==compact and not abbreviated and not reference then return full end
  if reference then labels.hasReference=true end
  labels[#labels+1]={full,compact,abbreviated,reference}
  return "\0"..#labels.."\0"
end
-- Existing take names can contain directional overrides. Escape them
-- after quoting, so literal backslashes remain distinguishable.
local function visibleTitle(quoted)
  return (quoted:gsub(utf8.charpattern,function(c)
    local ch=utf8.codepoint(c)
    if displayControl(ch) then return string.format("\\u%04x",ch) end
  end))
end
local function encode(name,item)
  local full=json(name)
  if not eventBatch and not envelopeBatch then return full end
  local abbreviated,reference
  if item and utf8.len(name) then
    local original=full
    full=visibleTitle(full)
    if full~=original or #name>256 then
      reference="（原名已省略，"..item.."）"
      local cut=#full>258 and utf8.offset(name,65)
      if cut and cut<=#name then
        abbreviated=shortQuote(visibleTitle(json(name:sub(1,cut-1).."…")))..reference
      end
      -- The full item_ref and original title remain in the ordered changes.
      -- For a small title use the same suffix as event_summary and its row.
      if #reference>=#original then
        local row="@"..(#changes+1)
        reference="…"..item:sub(-8)..row
        if #reference>#original then reference=row end
      end
    end
  end
  return heading(full,shortQuote(full),abbreviated,reference)
end
local function reviewText(compact,references)
  local template=table.concat(notes,"\n")
  if #labels==0 then return template end
  for i=1,3 do
    local text=template:gsub("%z(%d+)%z",function(index)
      local entry=labels[tonumber(index)]
      if references and entry[4] then return entry[4] end
      return entry[i] or entry[2]
    end)
    if not compact or #text<=64000 then return text end
    if i==3 then
      if not references and labels.hasReference then
        local shorter=reviewText(true,true)
        if #shorter<=64000 then return shorter end
      end
      return text
    end
  end
end
local function caption(o)
  local tag=o.new and o.id or string.format("#%d",o.row.number)
  return tag.." "..encode(o.display)
end
local needsRack=false
local function renderCurrent()
  check(r.EnumProjects(-1,"")==proj and "r"..r.GetProjectStateChangeCount(proj)==revision
    and r.CountTracks(proj)==count,"SNAPSHOT_CHANGED")
  protect(nil)
end
local function inspectRender(native)
  monitor=reader.output(proj,choice,native)
  for _,point in ipairs(native.targets or {native}) do
    if point.track_ref then
      local source=target(point.track_ref)
      point.track_number=source.row.number
      point.name=source.row.name
      if native.targets then
        check(source.row.track_ref==point.track_ref and math.tointeger(point.track_number)
          and point.track_number>=1 and point.track_number<=count
          and r.GetTrack(proj,point.track_number-1)==source.t,"TRACK_CHANGED")
        depend(point.track_number)
      end
    end
  end
  -- Only actual control targets need indexed trees. These retain the same
  -- shared budget as non-render edits. Keep just the facts needed for
  -- one final availability check, never a second lookup tree.
  local indexed={}
  for i=first,#a do
    local id=a[i]:match("^[bpu],([%w_]+)_fx_%x+,")
    if id then indexed[id]=true end
  end
  local progress={phase="render_preflight",fx_checked=0,media_checked=0}
  local started,remaining=r.time_precise(),64
  local function checkpoint(force)
    remaining=remaining-1
    if not force and remaining>0 then return end
    remaining=64
    renderCurrent()
    local ms=(r.time_precise()-started)*1000
    if ms>=renderScanMs then
      progress.resource,progress.observed,progress.limit="scan_ms",math.floor(ms),renderScanMs
      error({error="RENDER_SCAN_TIMEOUT"},0)
    end
  end
  -- These switches can change the audio without changing the revision,
  -- an individual FX's enabled bit, or the shape of its container.
  local function switches(t)
    local chain,phase=number(t,"I_FXEN"),number(t,"B_PHASE")
    local main=number(t,"B_MAINSEND")
    check((chain==0 or chain==1) and (phase==0 or phase==1) and (main==0 or main==1),"READ_UNAVAILABLE")
    return math.tointeger(chain+2*phase+4*main)
  end
  -- Store dimensions and exceptions to one-to-one routing. The empty
  -- suffix denotes a verified stereo identity, never a missing read.
  local function pinMap(t,idx)
    local kind,ins,outs=r.TrackFX_GetIOSize(t,idx)
    check(kind and kind>=0 and math.tointeger(ins) and math.tointeger(outs)
      and ins>=0 and outs>=0 and ins<=0x1000000 and outs<=0x1000000,"FX_UNAVAILABLE")
    local changes
    for d=0,1 do
      for pin=0,(d==0 and ins or outs)-1 do
        -- REAPER exposes channels 65-128 via a second bank on each pin.
        for bank=0,1 do
          local key=pin+bank*0x1000000
          local lo,hi=r.TrackFX_GetPinMappings(t,idx,d,key)
          check(math.tointeger(lo) and math.tointeger(hi),"FX_UNAVAILABLE")
          lo,hi=lo&0xffffffff,hi&0xffffffff
          local channel=pin-bank*64
          if lo~=((1<<channel)&0xffffffff) or hi~=((1<<(channel-32))&0xffffffff) then
            changes=changes or {}
            changes[#changes+1]=string.pack("<I4I4I4",key+d*0x2000000,lo,hi)
          end
        end
        if pin%64==63 then checkpoint(true) end
      end
    end
    if not changes and ins==2 and outs==2 then return "" end
    return "/"..string.pack("<I4I4",ins,outs)..(changes and table.concat(changes) or "")
  end
  -- A Wet trial must not adopt a changed signal path as the reference
  -- for both sides of its reload. Keep the approved facts up to the
  -- pre-save pass. The existing reload comparison then covers the reopen.
  local route
  if renderCopy and proposing and next(indexed) then
    route=renderCopy.beforeWet
    if not renderCopy.recheck then route={} end
  end
  local cursor=0
  local function bind(value)
    depend(value)
    if not route then return end
    cursor=cursor+1
    if renderCopy.recheck then
      check(route[cursor]==value,"COPY_RELOAD_CHANGED")
    else
      route[cursor]=value
    end
  end
  -- Bind the original mix for stem groups and MIDI auditions, including
  -- unselected tracks. Fold MIDI audition facts into one compact value.
  -- Unlike the FX topology above, these facts can intentionally differ
  -- after the worker edits a note or fader. reloadMix checks that new mix.
  local mixHash,midiBytes=noteImage,0
  local function mixFact(v)
    if not mixHash then bind(v);return end
    local s=tostring(v)
    mixHash=fold(mixHash,#s..":"..s)
  end
  local function mixValue(v)
    check(type(v)=="number" and math.abs(v)<math.huge,"READ_UNAVAILABLE")
    mixFact(string.format("%.10g",v))
  end
  local function mixTrack(t)
    local parent=r.GetParentTrack(t)
    mixFact(parent and reader.guid(parent) or "-")
    for _,k in ipairs({"D_VOL","D_PAN","D_WIDTH","D_DUALPANL","D_DUALPANR","D_PANLAW","I_PANMODE",
      "B_MUTE","I_SOLO","B_SOLO_DEFEAT","I_NCHAN","I_FOLDERDEPTH","C_MAINSEND_OFFS","C_MAINSEND_NCH"}) do
      mixValue(number(t,k))
    end
    local sends=math.tointeger(r.GetTrackNumSends(t,0))
    check(sends and sends>=0,"ROUTE_UNAVAILABLE")
    budget=budget-sends
    check(budget>=0,"RESULT_TOO_LARGE")
    mixFact(sends)
    for j=0,sends-1 do
      local function get(k) return r.GetTrackSendInfo_Value(t,0,j,k) end
      local dst=get("P_DESTTRACK")
      check(get("P_SRCTRACK")==t and dst and r.ValidatePtr2(proj,dst,"MediaTrack*")
        and known[ref(dst)]==dst,"ROUTE_UNAVAILABLE")
      mixFact(reader.guid(dst))
      for _,k in ipairs({"I_SENDMODE","I_SRCCHAN","I_DSTCHAN","I_MIDIFLAGS","D_VOL","B_MUTE",
        "D_PAN","D_PANLAW","B_PHASE","B_MONO","I_AUTOMODE"}) do mixValue(get(k)) end
      checkpoint()
    end
  end
  local function mixItem(it,take,src,rate,channels)
    for _,k in ipairs({"D_POSITION","D_LENGTH","D_VOL","B_MUTE","B_LOOPSRC"}) do
      mixValue(r.GetMediaItemInfo_Value(it,k))
    end
    mixFact(not take and "empty" or src and "audio" or "midi")
    if not take then return end
    for _,k in ipairs({"D_STARTOFFS","D_VOL","D_PAN","D_PLAYRATE","D_PITCH","I_CHANMODE"}) do
      mixValue(r.GetMediaItemTakeInfo_Value(take,k))
    end
    if src then
      mixValue(rate)
      mixValue(channels)
      -- Never forward a media path in the private evidence or in errors.
      local path=r.GetMediaSourceFileName(src,"")
      check(type(path)=="string","SOURCE_UNAVAILABLE")
      mixFact(fold(5381,path))
    elseif mixHash then
      local raw=noteIO.read(take)
      midiBytes=midiBytes+#raw
      if midiBytes>8*1024*1024 then
        error({error="RESULT_TOO_LARGE",details={phase="render_preflight",resource="snapshot_bytes",
          track_number=progress.track_number,observed=midiBytes,limit=8*1024*1024}},0)
      end
      mixFact(itemGuid(it));mixFact(#raw)
      mixHash=noteIO.fnv(mixHash,raw)
    end
  end
  local observed,tracks={},{}
  bind(count)
  local function inspectTrack(idx)
    progress.track_number=idx+1 -- 0 is the master
    local t=idx<0 and r.GetMasterTrack(proj) or r.GetTrack(proj,idx)
    local id=ref(t)
    check(idx<0 or known[id]==t,"SNAPSHOT_CHANGED")
    local total,top=r.TrackFX_GetCount(t),0
    local flags=switches(t)
    bind(reader.guid(t));bind(total..":"..flags)
    local function inspect(node,children)
      -- Each ancestor has its own identity check in both passes.
      local parent=node.parent
      while parent.idx~=-1 do
        fxOnline(t,parent)
        parent=parent.parent
      end
      fxAtSlot(t,node)
      if node.kind=="trim" then needsRack=true end
      local enabled=r.TrackFX_GetEnabled(t,node.idx)
      local parallel=math.tointeger(node.parallel)
      check(type(enabled)=="boolean" and parallel and parallel>=0,"FX_UNAVAILABLE")
      local pins=pinMap(t,node.idx)
      bind(node.ident);bind(node.id)
      bind(enabled and 1 or 0)
      if route and indexed[id] then node.enabledFact=cursor end
      -- A preorder alone cannot distinguish A[B[C]] from A[B,C]. Every
      -- parent precedes its children, so its ordinal identifies its exact
      -- GUID in this proof without copying the GUID into every child.
      node.renderOrder=#observed+1
      if node.parent.idx==-1 then
        top=top+1
        bind(parallel..pins) -- top-level slots are implicit in the ordered track
      else
        bind(parallel..":"..node.parent.renderOrder..":"..node.pos..pins)
      end
      observed[node.renderOrder]={idx=node.idx,id=node.id,ident=node.ident,enabled=enabled,parallel=parallel,
        pins=pins,parent=observed[node.parent.renderOrder],pos=node.pos,children=children}
      if renderCopy and renderCopy.recheck then
        depend(node.parent.id);depend(node.pos);depend(node.sampleTitle or node.name);depend(r.TrackFX_GetNumParams(t,node.idx))
      end
      progress.fx_checked=progress.fx_checked+1
      checkpoint()
    end
    if indexed[id] then
      fxTree(t,inspect)
    else
      reader.readFx({tr=t},nil,inspect)
    end
    check(top==total,"SNAPSHOT_CHANGED")
    tracks[#tracks+1]={tr=t,total=total,flags=flags,last=#observed}
    local items=r.CountTrackMediaItems(t)
    if native.targets or mixHash then mixFact(items) end
    for j=0,items-1 do
      local it=r.GetTrackMediaItem(t,j)
      local take=r.GetActiveTake(it)
      local source,rate,channels
      if take and not r.TakeIsMIDI(take) then
        source=r.GetMediaItemTake_Source(take)
        rate=source and r.GetMediaSourceSampleRate(source)
        channels=rate and rate>0 and r.GetMediaSourceNumChannels(source)
        if not (channels and channels>0) then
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
      if native.targets or mixHash then
        -- A Trial reports B's format, but SaveState always writes A. Verify
        -- the real A snapshot before replaying any local B in the worker.
        if source and monitor.take then
          local ok,id=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
          check(ok,"SOURCE_UNAVAILABLE")
          if id==monitor.take then rate,channels=monitor.hz,monitor.channels end
        end
        mixItem(it,take,source,rate,channels)
      end
      progress.media_checked=progress.media_checked+1
      checkpoint()
    end
    checkpoint(true)
  end
  -- An earlier sibling can outlive its parent's identity or placement.
  -- Follow the original slots from the root and check for new edges too.
  local function recheckPath(t,slot)
    if slot.parent then
      recheckPath(t,slot.parent)
      check(tonumber(reader.fxGet(t,slot.parent.idx,"container_item."..(slot.pos-1)))==slot.idx,"SNAPSHOT_CHANGED")
    end
    fxAtSlot(t,slot)
    local raw=reader.fxGet(t,slot.idx,"container_count")
    check((raw==nil and slot.children==nil) or (slot.children~=nil and tonumber(raw)==slot.children),"SNAPSHOT_CHANGED")
  end
  local function scan()
    if native.targets or mixHash then
      mixFact(string.pack("d",r.GetProjectTimeOffset(proj,false)))
      mixFact(string.pack("iid",r.TimeMap_GetTimeSigAtTime(proj,0)))
    end
    for idx=-1,count-1 do inspectTrack(idx) end
    -- Do not rely solely on a revision bump for changes to earlier slots.
    -- Recheck them once under the original scan deadline.
    progress.fx_rechecked=0
    for i,track in ipairs(tracks) do
      local t=track.tr
      progress.track_number=i-1
      for j=progress.fx_rechecked+1,track.last do
        local slot=observed[j]
        recheckPath(t,slot)
        check(r.TrackFX_GetEnabled(t,slot.idx)==slot.enabled
          and tonumber(reader.fxGet(t,slot.idx,"parallel"))==slot.parallel
          and pinMap(t,slot.idx)==slot.pins,"SNAPSHOT_CHANGED")
        progress.fx_rechecked=j
        checkpoint()
      end
      check(r.TrackFX_GetCount(t)==track.total and switches(t)==track.flags,"SNAPSHOT_CHANGED")
      -- A late plug-in read can affect an earlier fader or send. Capture
      -- the mix once here, after the full FX traversal, under its deadline.
      if native.targets or mixHash then mixTrack(t) end
      checkpoint(true)
    end
    if mixHash then depend(mixHash) end
    if route then
      check(cursor==#route,"COPY_RELOAD_CHANGED")
      renderCopy.beforeWet=not renderCopy.recheck and route or nil
    end
  end
  local ok,err=pcall(scan)
  if not ok then
    if type(err)~="table" then err={error="READ_FAILED"} end
    if err.error=="RESULT_TOO_LARGE" and not err.details then
      progress.resource,progress.observed,progress.limit="routes_or_fx",512,512
    end
    err.details=err.details or progress
    error(err,0)
  end
end
if result.region then depend(result.region.region_ref) end
if result.area then depend(areaGuard.render) end
if native then inspectRender(native) end
if native and eventBatch then depend(renderTempo()) end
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
-- REAPER 7.86/x64: AUXRECV, VOLPAN and native Undo split the fraction into
-- 9 + 5 digits. The last 10 ticks above and 11 below a boundary merge.
local function storedGain(v)
  local whole=math.floor(v)
  local part=(v-whole)*1e9
  local high=math.floor(part)
  local low=math.floor((part-high)*1e5+.5)
  if low<=10 then low=0 elseif low>=99989 then low=100000 end
  return (whole*1e9+high)*1e5+low
end
local function gainDistinct(a,b)
  return math.abs(a-b)>2.3e-13 or storedGain(a)~=storedGain(b)
end
local function requiresGainHistory()
  return type(proj)=="userdata" or rawget(r,"Undo_GetCurEntry")~=nil
end
local function routeWarning(code)
  for _,v in ipairs(result.warnings) do if v==code then return end end
  result.warnings[#result.warnings+1]=code
end
-- A setter may round its result to a single. That is not evidence that
-- a live double already at that approximation cannot move independently.
local function levelMatches(level,target)
  return level==target or level==string.unpack("f",string.pack("f",target))
end
local function existingSend(src,dst,idx,from,to,edit)
  local values=writer.readSend(proj,src.t,dst.t,idx)
  check(values and values.I_SRCCHAN==from-1 and values.I_DSTCHAN==to-1 and values.D_VOL>=0,"STALE_SEND")
  if edit then check(writer.sendWritable(values),"SEND_CONTROLLED") end
  return values
end
local function planSendLevel(i,src,dst,from,to,idx,bits,dbValue)
  local values=existingSend(src,dst,idx,from,to,true)
  local level=values.D_VOL
  local step={src=src,dst=dst,from=from,to=to,id=values.id,before=level,after=10^(dbValue/20),
              operation=i,kind="sendlevel"}
  depend(values.id);depend(string.pack("d",level));depend(bits)
  -- Two live doubles can share a tick without being the restored target.
  -- Keep the single approximation only for callers without undo evidence.
  local exact=level==step.after and (level~=1 or dbValue==0)
  local restored=level~=1 and level==storedGain(step.after)/1e14
  local single=not requiresGainHistory() and level~=step.after and levelMatches(level,step.after)
  if exact or restored or single then
    if not exact then routeWarning(restored and "SEND_AT_STORED_PRECISION" or "SEND_SINGLE_PRECISION") end
    step.observed=level
    skipped[#skipped+1]=i
    satisfiedRoutes[#satisfiedRoutes+1]=step
    return
  end
  check(gainDistinct(level,step.after),"SEND_BELOW_RESOLUTION")
  if not renderCopy and type(proj)=="userdata" then check(r.Undo_GetCurEntry,"UNDO_UNAVAILABLE") end
  local function endpoint(o,start)
    local title=visibleTitle(json(o.display))
    if #title>384 then title=o.id end
    return string.format("#%d %s %s",o.row.number,title,reader.pairName(start-1))
  end
  local item={op="routing.set_send",source_ref=src.id,destination_ref=dst.id,source_first=from,
    destination_first=to,before_db=db(level),before_silent=level==0,gain_db=dbValue,muted=values.B_MUTE~=0}
  add("sendlevel",item,string.format("发送量 %s → %s，设为 %.17g dB%s",endpoint(src,from),endpoint(dst,to),
    dbValue,item.muted and "（保留静音）" or ""),step)
end
-- A stable FX reference binds the owning track and the exact plug-in GUID.
-- Numeric indices are only used inside this synchronous Action.
local function fxValue(step,readback)
  local t,n=step.dst.t,currentFx(step.dst,step.node)
  if step.kind=="bypass" then
    check(n.kind~="trim","PROTECTED_FX")
    local k=r.TrackFX_GetParamFromIdent(t,n.idx,":bypass")
    check(k>=0 and reader.fxParamSafe(t,n,k),"BYPASS_CONTROLLED")
    return not r.TrackFX_GetEnabled(t,n.idx),nil,n
  end
  check(step.k<r.TrackFX_GetNumParams(t,n.idx),"STALE_PARAM")
  local row=parameter(t,n,step.k,readback)
  check(not row.blocked_reason,row.blocked_reason)
  check(row.param_ref==step.param,"STALE_PARAM")
  return row.value_normalized,row,n
end
local function fxEqual(x,y)
  return x==y or (type(x)=="number" and type(y)=="number" and math.abs(x-y)<=1e-6)
end
-- Re-resolve the original targets on either side of a disposable copy reload.
-- This read-only pass ends here, before planning deltas or invoking the writer.
if renderCopy and renderCopy.recheck then
  check(native and op=="trial","BAD_JOB")
  for _,x in ipairs(renderCopy.controls) do
    local o=target(x.track)
    local value,row=fxValue({dst=o,node=resolveFx(o.t,x.id),kind=x.kind,param=x.param,k=x.k},true)
    if x.enum then
      check(row.writable_enum and row.display==x.enum,"COPY_PARAM_CHANGED")
    else
      check(fxEqual(value,x.value),"COPY_PARAM_CHANGED")
    end
    if x.display then
      local v,u=numericDisplay(row.display)
      local want,unit=numericDisplay(x.display)
      check(v==want and u==unit,"COPY_PARAM_CHANGED")
    end
  end
  renderCopy.recheck(depend,number,fold)
  check(r.EnumProjects(-1,"")==proj and "r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
  areaGuard.verify()
  return table.concat(dependencies)
end
-- Each slot belongs to the immutable plan. A proposal supplies only numbers.
local function bounded(i,bits,unit,min,max,editIndex,noteRef)
  local lo,hi=bits:match("^(%x+),(%x+)$")
  if not lo then return unpackValue(bits) end
  check(scope,"SCOPE_REQUIRED")
  lo,hi=unpackValue(lo),unpackValue(hi)
  check(min<=lo and lo<hi and hi<=max,"INVALID_RANGE")
  local slot=#scope.ranges+1
  -- Independent of operation count. Stop at the first excess without
  -- validating or making claims about the remainder of the request.
  local trialLimit=32
  if slot>trialLimit then
    error({error="TOO_MANY_RANGES",operation_index=i,trial_budget={limit=trialLimit,
      first_excess={slot=slot,operation_index=i,unit=unit,edit_index=editIndex}}},0)
  end
  local range={slot=slot,operation_index=i,unit=unit,min=lo,max=hi,edit_index=editIndex,note_ref=noteRef}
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
-- Ranges address existing edits, never free-form operations. The local
-- approval binds each slot to the original item, onset, channel and pitch.
local function noteRanges(raw,edits,width,snapshot)
  if not raw then return end
  local function groupLabel(first,last)
    local targets={}
    for j=first,math.min(last,first+31) do
      local off=(j-1)*width+1
      local key=tonumber(edits:sub(off,off+11),16)
      targets[#targets+1]=string.format("%d/%d/%d",((key>>8)&15)+1,key>>16,key&255)
    end
    local count=last-first+1
    local more=count>32 and string.format(" … 另 %d 颗 · %016x",count-32,
      noteIO.fnv(5381,edits:sub((first-1)*width+1,last*width))) or ""
    return string.format("第 %d–%d 项 · %d 颗音（通道/PPQ/音高）%s%s",first,last,count,table.concat(targets," "),more)
  end
  -- The non-hex prefix adds an explicit edit count to each range record.
  -- Older actions cannot mistake a group for independent permissions.
  local grouped=raw:sub(1,1)=="g"
  local header=grouped and 8 or 4
  local size=header+33 -- one unit tag and two binary64 endpoints in hex
  if grouped then raw=raw:sub(2) end
  check(native and scope and #raw%size==0,"INVALID_RANGE")
  local prefix="n"..snapshot:sub(2).."_"
  local rows,lines,first,last,wasShift,shared={},{},0,0,false,false
  for pos=1,#raw,size do
    local index=tonumber(raw:sub(pos,pos+3),16)
    local span=1
    if grouped then span=tonumber(raw:sub(pos+4,pos+7),16) end
    local at=pos+header
    local kind=raw:sub(at,at)
    local shift,delta=kind=="s",kind=="d"
    check(index and index>0 and span and span>0 and (index+span-1)*width<=#edits and
      (shift or delta or kind=="v"),"INVALID_RANGE")
    -- Only a velocity after a shift may revisit the exact same span.
    check(index>last or index==first and index+span-1==last and wasShift and not shift,"INVALID_RANGE")
    first,last,wasShift=index,index+span-1,shift
    local bits=raw:sub(at+1,at+16)..","..raw:sub(at+17,at+32)
    local start=(index-1)*width+1
    local id=edits:sub(start,start+11)
    local unit=shift and "shift_ms" or delta and "velocity_delta" or "velocity"
    local value,range=bounded(result.operation_index,bits,unit,shift and -86400000 or delta and -126 or 1,
      shift and 86400000 or delta and 126 or 127,index,span==1 and prefix..id or nil)
    if not shift then
      range.min,range.max=math.tointeger(range.min),math.tointeger(range.max)
      check(range.min and range.max,"INVALID_RANGE")
      value=math.tointeger(value)
      if not value then error({error="BAD_VALUES",allowed=range},0) end
    end
    if proposing then range.value=value end
    local label=shift and "相对起音 ms" or delta and "力度增量（相对原值）" or "目标力度"
    if span>1 then
      shared=true
      range.notes=array()
      sharedReplyBytes=sharedReplyBytes+34 -- ,"value": plus a round-trip double
      if not proposing and not rows[first] then lines[#lines+1]=groupLabel(first,last) end
      lines[#lines+1]=string.format("第 %d–%d 项共用 %s %s",first,last,label,describeRange(range))
    else
      local key=tonumber(id,16)
      lines[#lines+1]=string.format("第 %d 项 · 通道 %d PPQ %d 音高 %d · %s %s",
        index,((key>>8)&15)+1,key>>16,key&255,label,describeRange(range))
    end
    for j=first,last do
      local param=range
      if range.notes then
        local off=(j-1)*width+1
        local member={edit_index=j,note_ref=prefix..edits:sub(off,off+11)}
        range.notes[#range.notes+1]=member
        param={min=range.min,max=range.max,value=range.value,note_ref=member.note_ref,report=member}
      end
      rows[j]=rows[j] or {}
      rows[j][unit]=param
    end
  end
  check(not grouped or shared,"INVALID_RANGE")
  return rows,table.concat(lines,"\n")
end
-- Keep one source and one resolved result per authorized target, including
-- no-ops. A fixed companion shares the same note's slot. Standalone fixed
-- note edits have no slots, so cap their extra detail across the whole task.
local function noteReport(slots,edits,width,snapshot)
  if not scope then return end
  return function(index,e,a,b,actual,source,velocity)
    local params=slots and slots[index]
    local shift=params and params.shift_ms
    local level=params and (params.velocity_delta or params.velocity)
    -- Reserve complete per-note results before approval. Include JSON keys,
    -- 24-byte doubles, PPQ endpoints and any fixed companion absent at preview.
    if not proposing and params and (shift or level).report then
      if e.shift then sharedReplyBytes=sharedReplyBytes+(shift and 100 or 168) end
      if e.delta or e.vel then sharedReplyBytes=sharedReplyBytes+(level and 52 or 96) end
    end
    if shift then shift=shift.report or shift end
    if level then level=level.report or level end
    local row=shift or level
    if not proposing then
      if shift then shift.source_start_ppq=e.on.at end
      if level then level.source_velocity=source end
      return
    end
    if not row then
      local rows=scope.fixed_note_results or array()
      if #rows>=32 then
        scope.fixed_note_results_omitted=(scope.fixed_note_results_omitted or 0)+1
        return
      end
      scope.fixed_note_results=rows
      local start=(index-1)*width+1
      row={operation_index=result.operation_index,edit_index=index,
           note_ref="n"..snapshot:sub(2).."_"..edits:sub(start,start+11)}
      rows[#rows+1]=row
    end
    if e.shift then
      local out=shift or row
      if not shift then out.shift_ms=e.shift end
      out.source_start_ppq,out.start_ppq,out.end_ppq=e.on.at,a,b
      out.actual_shift_ms=actual
    end
    if e.delta or e.vel then
      local out=level or row
      if not level then out.velocity_delta,out.velocity=e.delta,e.vel end
      out.source_velocity,out.actual_velocity=source,velocity
      if e.delta then out.actual_velocity_delta=velocity-source end
    end
  end
end
-- REAPER 7.86 writes small faders with 14 decimal places. At or below
-- this observed boundary the restored value is zero, even after native Undo.
local gainFloor=1.05e-13
local satisfiedGains={}
local function gainLevel(t)
  protect(t)
  for _,field in ipairs({"<VOLENV","<VOLENV2","<VOLENV3"}) do
    -- REAPER may return a dormant envelope handle even on an empty track.
    local env=r.GetTrackEnvelopeByChunkName(t,field)
    check(not env or (not envIO.active(env) and
      r.CountEnvelopePoints(env)==0 and r.CountAutomationItems(env)==0),"GAIN_AUTOMATED")
  end
  return number(t,"D_VOL")
end
local function gainDb(v) return 20*math.log(v,10) end
local function resolveGain(step,before,range)
  check(before>gainFloor and before<=4,"GAIN_UNAVAILABLE")
  local delta=step.delta
  if step.goal then
    delta=step.goal-gainDb(before)
    -- Subtraction of two log values can cross a nominal endpoint by a
    -- few ulps. Unity needs no log conversion. Explicit deltas and ranges
    -- are checked on the wire with no allowance either.
    local epsilon=before==1 and 0 or 1e-12
    check(delta>=-12-epsilon and delta<=6+epsilon,"INVALID_GAIN_CHANGE")
    delta=math.max(-12,math.min(6,delta))
    -- Match a restored target only at its exact stored value, within the
    -- original relative tolerance. Two live values sharing a tick differ.
    local wanted=step.wanted
    if (before~=1 or step.goal==0) and (before==wanted or
        (math.abs(before-wanted)<=wanted*1e-7 and before==storedGain(wanted)/1e14)) then
      delta=0
    end
  end
  local after=delta==0 and before or (step.wanted or before*10^(delta/20))
  check(after>gainFloor and after<=4,"GAIN_UNAVAILABLE")
  if range then
    local lo,hi=before*10^(range.min/20),before*10^(range.max/20)
    check(lo>gainFloor and hi<=4,"GAIN_UNAVAILABLE")
    -- Authorization covers a range. Test the chosen value separately.
    check(gainDistinct(before,lo) or gainDistinct(before,hi),"GAIN_BELOW_RESOLUTION")
  end
  if delta~=0 and (not range or proposing) and not gainDistinct(before,after) then
    -- The disposable render copy may already hold the serialized target.
    check(renderCopy and step.goal,"GAIN_BELOW_RESOLUTION")
    delta,after=0,before
  end
  step.before,step.after,step.delta=before,after,delta
end
local function planGain(i,id,goal,delta,range)
  local o=target(id)
  check(not o.gain and not o.volumeEnvelope,"DUPLICATE_OPERATION")
  local step={dst=o,operation=i,goal=goal,delta=delta,post=0}
  o.gain=step
  if goal then
    step.wanted=10^(goal/20)
    check(step.wanted>gainFloor and step.wanted<=4,"GAIN_UNAVAILABLE")
  else check(delta>=-12 and delta<=6,"INVALID_GAIN") end
  local item={op="track.set_gain",track_ref=id,target_db=goal}
  local detail=caption(o).." 推子 "
  if o.new then
    check(not range,"NEW_GAIN_RANGE")
    -- The review authorizes a bounded change, never a guessed default.
    local lo,hi=gainDb(gainFloor),gainDb(4)
    local min=goal and goal-6 or lo-delta
    local max=goal and goal+12 or hi-delta
    item.initial_min_db,item.initial_max_db=math.max(lo,min),math.min(hi,max)
    item.initial_min_exclusive=not goal or min<=lo
    item.delta_db=delta
    detail=detail..string.format("建轨后核实初值 %s%.17g, %.17g] dB，超界或变化无法独立撤销时中止并尝试恢复。%s",
      item.initial_min_exclusive and "(" or "[",item.initial_min_db,item.initial_max_db,
      goal and string.format("设为 %.17g dB（变化 −12 至 +6 dB）",goal)
        or string.format("相对实测值 %+.17g dB",delta))
    add("gain",item,detail,step)
    return
  end
  local t=o.t
  local before=gainLevel(t)
  resolveGain(step,before,range)
  local after=step.after
  -- RPP serialization rounds faders. Keep full precision in the live stamp.
  depend(string.format(native and "%.10g" or "%.17g",before))
  capacity(o)
  for cat=0,1 do
    local n=r.GetTrackNumSends(t,cat)
    depend(n)
    for j=0,n-1 do
      local function get(k) return r.GetTrackSendInfo_Value(t,cat,j,k) end
      local mode=get("I_SENDMODE")
      local src=get("I_SRCCHAN")
      depend(mode);depend(get("I_DSTCHAN"));depend(src)
      if cat==0 then depend(ref(get("P_DESTTRACK"))) end
      if mode==0 and src>=0 then step.post=step.post+1 end
    end
  end
  if scope and scope.render and not native then
    if op=="begin" or op=="trial" then stem(t,scope.render,before,after)
    else
      local reason=mediaReason(t,scope.render)
      check(not reason,reason)
    end
  end
  if step.delta==0 and (not range or proposing) then
    skipped[#skipped+1]=i
    satisfiedGains[#satisfiedGains+1]=step
    return
  end
  if not renderCopy and type(proj)=="userdata" then check(r.Undo_GetCurEntry,"UNDO_UNAVAILABLE") end
  item.before_db=goal and gainDb(before) or db(before)
  if range and not proposing then item.range=range
  else item.delta_db,item.after_db=step.delta,goal or db(after) end
  detail=detail..string.format("%.15g dB，",gainDb(before))..
    (range and describeRange(range).." dB（相对原值）" or
      string.format("设为 %.15g dB（%+.15g dB）",goal or gainDb(after),step.delta))
  add("gain",item,detail,step)
end
-- A sample edit preserves omitted endpoints. Do not plan another writer to
-- either endpoint in the same batch, including through the envelope editor.
local function keyWriter(id,param)
  check(not seen[id..":state"],"DUPLICATE_OPERATION")
  seen[id..":parameter"]=true
  if param and param:match("^k[34]_") then
    check(not seen[id..":sample"],"DUPLICATE_OPERATION")
    seen[id..":keys"]=true
  end
end
local function planState(spec)
  local id,dst,position,guard=spec:match("^copy,([%w_]+),([%w_]+),(%d+),([%w%-]+)$")
  if not id then id,position,guard=spec:match("^preset,([%w_]+),(%d+),([%w%-]+)$") end
  local trackID=id and id:match("^([%w_]+)_fx_%x+$")
  check(trackID and known[trackID],"STALE_TARGET")
  check(not seen[id..":parameter"] and not seen[id..":sample"] and
    (not seen[id..":state"] or (dst and seen[id..":state"]=="copy")),"DUPLICATE_OPERATION")
  seen[id..":state"]=dst and "copy" or "preset"
  local src=target(trackID)
  local n=resolveFx(src.t,id)
  check(safe(n.sampleTitle or n.name),"UNSAFE_FX_NAME")
  if n.sampleTitle then depend(n.sampleTitle) end
  local step,item=tones.plan(src,n,dst and target(dst),tonumber(position),guard,depend)
  local from=caption(src).." / "..n.pos.." "..encode(n.name).." ["..id:sub(-8).."]"
  if dst then
    result.unchanged[2]=nil
    add("copy",item,"复制 "..from.." 当前状态至 "..caption(step.dst).." 第 "..item.position..
      " 位，新增独立实例（未试听）",step)
  else
    if result.unchanged[2] then result.unchanged[2]="fx_structure" end
    add("preset",item,from.." 选择下拉索引 "..item.preset_index..
      "（从 0 计，可能改变参数布局，重选未必恢复手调）",step)
  end
end
local function planSample(i,spec)
  local id,fields=spec:match("^sample,([%w_]+),(.+)$")
  local trackID=id and id:match("^([%w_]+)_fx_%x+$")
  check(trackID and known[trackID],"STALE_TARGET")
  check(not seen[id..":sample"] and not seen[id..":keys"] and not seen[id..":state"],"DUPLICATE_OPERATION")
  seen[id..":sample"]=true
  local o=target(trackID)
  local n=resolveFx(o.t,id)
  fxAvailable(o.t,n)
  local meta=fxInfo(o.t,n)
  local path,p={},n
  while p and p.id~="" do
    check(safe(p.name),"UNSAFE_FX_NAME")
    table.insert(path,1,tostring(p.pos).." "..json(p.name))
    if p.sampleTitle then depend(p.sampleTitle) end
    depend(p.id);depend(p.ident);depend(p.name);depend(p.pos);depend(r.TrackFX_GetEnabled(o.t,p.idx))
    p=p.parent
  end
  depend(meta.chain_enabled)
  local s,summary,text,same=sampler.plan(o.t,n,nil,fields,decode,depend)
  local step={dst=o,node=n,sample=s,operation=i}
  if same then
    skipped[#skipped+1]=i
    satisfiedFx[#satisfiedFx+1]=step
  else
    if result.unchanged[2] then result.unchanged[2]="fx_structure" end
    add("sample",{op="fx.set_sample",fx_ref=id,track_ref=trackID,fx_name=meta.name,sample=summary},
        caption(o).." / "..table.concat(path," / ").." / "..text,step)
  end
end
local function planFx(i,id,param,value,range,display)
  local trackID=id:match("^([%w_]+)_fx_%x+$")
  check(trackID and known[trackID],"STALE_TARGET")
  local o=target(trackID)
  local t=o.t
  local n=resolveFx(t,id)
  fxAvailable(t,n)
  local key=id..":"..(param or "bypass")
  keyWriter(id,param)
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
  local same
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
    same=step.enumBefore==step.enumAfter
    step.enumMap=table.concat(options,"\n")
    depend(step.enumMap)
    value=(choice-1)/(#options-1)
    step.after=value
  elseif display then
    local ok,v=pcall(resolveNumeric,display,function(x) return fxDisplay(t,n,step.k,x) end,0,1)
    if not ok then
      if type(v)=="table" then
        v.operation_index,v.fx_ref,v.param_ref=i,id,param
        v.display_before=safe(row.display) and row.display or nil
        v.display_unit=row.display_unit
      end
      error(v,0)
    end
    value=v
    local want,unit=numericDisplay(display)
    local now,u=numericDisplay(row.display)
    same=now==want and unit==u
    if same then value=before end
    step.after,step.display=value,display
  else
    same=fxEqual(before,value)
  end
  local meta=fxInfo(t,n)
  check(safe(meta.name) and safe(meta.plugin_name),"FX_UNAVAILABLE")
  local path,indices={},{}
  local p=n
  while p and p.id~="" do
    check(safe(p.sampleTitle or p.name),"UNSAFE_FX_NAME")
    table.insert(path,1,tostring(p.pos).." "..json(p.name))
    if eventBatch or envelopeBatch then table.insert(indices,1,p.pos) end
    if p.sampleTitle then depend(p.sampleTitle) end
    depend(p.id);depend(p.ident);depend(p.name);depend(p.pos);depend(r.TrackFX_GetEnabled(t,p.idx))
    p=p.parent
  end
  depend(meta.chain_enabled);depend(meta.plugin_name);depend(before)
  local item={fx_ref=id,track_ref=trackID,op=param and "fx.set_param" or "fx.set_bypass",
              before=before,after=value,plugin_name=meta.plugin_name,fx_name=meta.name}
  local title=table.concat(path," / ")
  if eventBatch or envelopeBatch then
    local short=#indices>1 and table.concat(indices,"/").." "..shortQuote(json(n.name)).."（省略上级容器名称）" or nil
    title=heading(title,shortQuote(title),short)
  end
  local summary=caption(o).." / "..title.." ("..meta.plugin_name..")"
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
    local targetText
    if range then
      -- Labels describe two positions, not a promise of linearity or even monotonicity.
      local low=probeDisplay(t,n,step.k,range.min)
      local high=probeDisplay(t,n,step.k,range.max)
      depend(low or "");depend(high or "")
      targetText=describeRange(range)
      if low and high then
        range.display_at_min,range.display_at_max=low,high
        targetText=targetText.." · 两端显示 "..encode(low).." / "..encode(high)
      end
      if not proposing then item.after,item.display_after,item.range=nil,nil,range end
    else
      depend(item.display_after or "")
      targetText=fmt(value,item.display_after)
    end
    summary=summary.." / "..encode(row.name).." [0–1] "..fmt(before,item.display_before).." → "..targetText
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
  if renderCopy and proposing then
    local controls=renderCopy.controls
    controls[#controls+1]={track=trackID,id=id,kind=kind,param=param,k=step.k,value=value,
      enum=step.enumAfter,display=step.display}
    -- A fixed bypass operation may accompany a Wet proposal. Only its
    -- own enabled bit is expected to change before the pre-save pass.
    if not param then renderCopy.beforeWet[n.enabledFact]=value and 0 or 1 end
    if not same and param and step.k==r.TrackFX_GetParamFromIdent(t,n.idx,":wet") then renderCopy.wet=true end
  end
  if same and (not range or proposing) then
    skipped[#skipped+1]=i
    step.operation=i
    satisfiedFx[#satisfiedFx+1]=step
    return
  end
  if result.unchanged[2] then result.unchanged[2]="fx_structure" end
  add(kind,item,summary,step)
end
if envelopeBatch then
  trimEnvelopes=function(mode)
    local function summarize(row,field,key)
      local pts=row[field]
      if not pts or #pts<3 then return end
      local c=envIO.curve(pts)
      if #json(c)+#key<#json(pts)+#field then row[key],row[field]=c,nil end
    end
    for i,v in ipairs(result.verified or {}) do
      local c=changes[i]
      if mode=="items" and c and c.item_ref and v.item_ref==c.item_ref and c.op==v.op and c.before
          and c.before.item_ref==c.item_ref and v.track_ref==c.before.track_ref
          and v.name and v.name==c.before.name and v.kind==c.before.kind
          and v.locked==c.before.locked and v.looped==c.before.looped then
        -- Escaped take names may dominate a batch even for short names.
        -- Only share verified, identical fields when the full frame is too large.
        v.name,v.kind,v.locked,v.looped=nil,nil,nil,nil
        v.same_item_fields=true
      elseif c and (c.op=="envelope.write" or c.op=="envelope.clear") then
        if mode=="targets" and v.target==c.target then
          -- Keep exact addressing in both rows. Other target metadata is
          -- already present verbatim on the matching change.
          local t=v.target
          v.target={lane=t.lane,track_ref=t.track_ref,fx_ref=t.fx_ref,param_ref=t.param_ref,
                    start_ms=t.start_ms,end_ms=t.end_ms,unit=t.unit}
        elseif mode=="curves" then
          summarize(v,"points","curve")
        end
      end
    end
    if mode=="curves" then
      for _,c in ipairs(changes) do
        if c.op=="envelope.write" or c.op=="envelope.clear" then
          summarize(c,"before","before_curve")
          summarize(c,"after","after_curve")
        end
      end
    end
  end
end
local function planEnvelope(spec)
  local targetSpec,unit,data=spec:match("^[aA],(%a+,[%w_]+,[%w_%-]+,%d+,%d+),([%a_]+),([%w_%-]+)$")
  check(targetSpec and not scope,"BAD_ENVELOPE")
  local x=envIO.resolve(targetSpec)
  local row=x.row
  local o=target(row.track_ref)
  check(not row.blocked_reason,row.blocked_reason)
  local key=row.fx_ref and row.fx_ref..":"..row.param_ref or x.key
  if row.fx_ref then keyWriter(row.fx_ref,row.param_ref) end
  check(not seen[key] and not (row.lane=="volume" and o.gain),"DUPLICATE_OPERATION")
  seen[key]=true
  if row.lane=="volume" then o.volumeEnvelope=true end
  if row.lane=="fx" then
    check(safe(row.name) and safe(row.parameter),"UNSAFE_PARAM_NAME")
    depend(string.pack("dd",row.min,row.max))
    if result.unchanged[2] then result.unchanged[2]="fx_structure" end
  end
  local old,n
  x.dense=spec:sub(1,1)=="A"
  x.limit=x.dense and 4096 or 256
  old,n,x.outside,x.indices,x.total=envIO.points(x,0,x.limit)
  check(n<=x.limit,x.dense and "DENSE_RANGE_TOO_LARGE" or "ENVELOPE_RANGE_TOO_LARGE")
  local after=envIO.parse(x,unit,data,unpackValue,decode)
  check(x.total-n+#after<=65536,"ENVELOPE_TOO_LARGE")
  x.same=envIO.same(x,old,after)
  local action=unit=="clear" and "envelope.clear" or "envelope.write"
  -- Bind the affected interval, active/scaling state and target; keep edits
  -- elsewhere by taking the rollback snapshot anew at commit.
  depend(row.active);depend(x.mode);depend(row.name or "");depend(row.parameter or "")
  if not row.active then depend(string.pack("d",x.base)) end
  depend(x.state:match("\nEGUID ([^\n]+)") or "-")
  -- One length prefix per point. The old-point count separates the lists,
  -- then each fixed-size numeric prefix leaves exactly its own text suffix.
  if eventBatch then depend(n) end
  local function point(bytes,label)
    if eventBatch then depend(bytes..label) else depend(bytes);depend(label) end
  end
  for i,p in ipairs(old) do
    local raw=x and x.inside[i]
    point(raw or string.pack("ddd",p.time_ms,p.value,p.tension),raw and "" or p.shape)
  end
  for _,p in ipairs(after) do point(string.pack("d",p.value),p.display or "") end
  local name=row.lane=="fx" and (encode(row.name).." / "..encode(row.parameter)) or row.lane
  local step={dst=o,x=x,action=action,after=after}
  if x.node then
    local node,path=x.node,{}
    while node and node.id~="" do
      table.insert(path,1,node.pos)
      depend(node.id);depend(node.ident);depend(node.pos)
      node=node.parent
    end
    name="FX "..table.concat(path,"/").." "..name.." #"..x.k
  end
  if x.same and (row.active or #after==0) then
    skipped[#skipped+1]=result.operation_index
    step.operation=result.operation_index
    satisfiedEnvelopes[#satisfiedEnvelopes+1]=step
    return
  end
  local detail=string.format("%s · %s [%d, %d) ms · %s · %d → %d 点%s",
    caption(o),name,row.start_ms,row.end_ms,row.unit,n,#after,(row.active or #after==0) and "" or " · 启用包络")
  local item={op=action,target=row,before=old,after=after}
  local c=envIO.curve(#after>0 and after or old)
  local function timeText(ms)
    -- Keep ordinary labels short without rounding a point onto its neighbour or the excluded end.
    for digits=12,16 do
      local text=string.format("%."..digits.."g",ms)
      if tonumber(text)==ms then return text end
    end
    return string.format("%.17g",ms)
  end
  detail=detail..string.format(" [%.9g, %.9g] · %s ms=%.9g → %s ms=%.9g · %s",
    c.min_value,c.max_value,timeText(c.first.time_ms),c.first.value,timeText(c.last.time_ms),c.last.value,c.curve_id)
  if x.byDisplay then
    local a,b=x.format(c.min_value),x.format(c.max_value)
    check(safe(a) and safe(b),"DISPLAY_UNIT_UNAVAILABLE")
    detail=detail.." · "..encode(a).." 至 "..encode(b)
  end
  if x.dense then
    item.dense=true
    if n>256 then item.before,item.before_curve=nil,envIO.curve(old) end
    if #after>256 then item.after,item.after_curve=nil,c end
  end
  add("envelope",item,detail,step)
end
--@@PROJECT@@
if variants then
  depend("note_variants")
--@@NOTE_VARIANTS@@
end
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
  local editBits
  local sendDb,mode,midi=0,0,false
  if spec:sub(1,2)=="S," then
    check(not scope,"UNSUPPORTED_SCOPE_OPERATION")
    sid,did,f,d,editBits=spec:match("^S,([%w_]+),([%w_]+),(%d+),(%d+),(%x+)$")
    check(sid,"BAD_QUERY")
    sendDb=unpackValue(editBits)
    check(sendDb>=-60 and sendDb<=0,"INVALID_GAIN")
  elseif not sid and spec:sub(1,2)=="s," then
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
  local gid,gain=spec:match("^[gG],([%w_]+),([%x,]+)$")
  if native then
    check(gid or fid or uid or bid or nid or spec:match("^e,[%w_]+,%x+,notes,[ms]%x+,") or spec:match("^[ME],"),
      "UNSUPPORTED_RENDER_OPERATION")
  elseif scope and scope.render then check(nid or (gid and gains<4),"RENDER_REQUIRES_GAINS") end
  if spec:match("^d,") then
    planRemoval(spec)
  elseif spec:match("^y,") then
    filePlan(spec)
  elseif spec:match("^[jzt],") then
    projectStep(spec)
  elseif spec:match("^[aA],") then
    local ok,why=pcall(planEnvelope,spec)
    if not ok then
      if type(why)=="table" then why.operation_index=i end
      error(why,0)
    end
  elseif spec:match("^[eE],") then
    check(not scope or native,"UNSUPPORTED_SCOPE_OPERATION")
    local ok,why=pcall(planEdit,spec)
    if not ok then
      if type(why)=="table" then why.operation_index=i end
      error(why,0)
    end
  elseif spec:match("^copy,") or spec:match("^preset,") then
    check(not scope,"UNSUPPORTED_SCOPE_OPERATION")
    planState(spec)
  elseif spec:match("^sample,") then
    check(not scope,"UNSUPPORTED_SCOPE_OPERATION")
    planSample(i,spec)
  elseif spec:match("^[xwM],") then
    check(not scope or native and spec:match("^M,"),"UNSUPPORTED_SCOPE_OPERATION")
    planInsert(spec)
  elseif gid then
    if native and native.position=="post_fx" and native.track_ref==gid then
      return reject("POST_FX_EXCLUDES_FADER")
    end
    gains=gains+1
    if spec:sub(1,1)=="G" then planGain(i,gid,unpackValue(gain))
    else planGain(i,gid,nil,bounded(i,gain,"delta_db",-12,6)) end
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
    local parent=not src.new and r.GetParentTrack(src.t)
    if parent and after==1 then
      check(not reader.feedbackPath(src.t,parent,number,graph),"FEEDBACK_BLOCKED")
    end
    if before==after then
      skipped[#skipped+1]=i
      satisfiedRoutes[#satisfiedRoutes+1]={kind="main",operation=i,dst=src,after=after}
    else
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
    check(not editBits or not (src.new or dst.new),"STALE_SEND")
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
    if to>1 and not editBits then routeWarning("DETECTOR_INPUT_NOT_VERIFIED") end
    if from+1>capacity(src) then return reject("SOURCE_CHANNELS_UNAVAILABLE") end
    local reason,detail,matches=reader.sendError(src.t,dst.t,
      {srcChan=from-1,dstChan=to-1,number=number,graph=graph,exactStereo=editBits~=nil})
    if reason=="FEEDBACK BLOCKED" then
      result.conflict_path=array()
      for j,tr in ipairs(detail) do
        result.conflict_path[j]=byTrack[tr] and byTrack[tr].row or identity(tr)
      end
      return reject("FEEDBACK_BLOCKED")
    end
    depend(matches or 0)
    if editBits then
      if not matches or required>before then return reject("STALE_SEND") end
      if matches~=1 then return reject("AMBIGUOUS_SEND") end
      planSendLevel(i,src,dst,from,to,detail,editBits,sendDb)
    elseif reason then
      if not matches then return reject((reason:gsub(" ","_"))) end
      result.match_count=matches
      if matches>1 then return reject("AMBIGUOUS_SEND") end
      local ok,item=existingMatches(src.t,dst.t,detail,from,to,10^(sendDb/20),mode,midi)
      result.existing=item
      if not ok or required>before then return reject("SEND_CONFLICT") end
      skipped[#skipped+1]=i
      if #a>first then
        local values=existingSend(src,dst,detail,from,to,false)
        depend(values.id);depend(string.pack("d",values.D_VOL))
        satisfiedRoutes[#satisfiedRoutes+1]={kind="send",operation=i,src=src,dst=dst,from=from,to=to,
          id=values.id,observed=values.D_VOL,mode=mode,midi=midi,volume=10^(sendDb/20)}
      end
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
-- Only a new audio send adds an edge. Existing level edits, satisfied
-- requests and channel expansion must not count it a second time.
for _,step in ipairs(steps) do
  if step.kind=="send" and step.mode==0 and step.src.gain then
    step.src.gain.post=step.src.gain.post+1
  end
end
for i,step in ipairs(steps) do
  if step.kind=="gain" then
    changes[i].post_fader_sends=step.post
    notes[i]=notes[i]..string.format("，推子后发送 %d 路",step.post)
  end
end
result.operation_index=nil
-- Keep optional display data out of the operation, approval and replay.
if noteCount>0 and (op=="batch" or op=="prepare") then
  result._note_previews=notePreviews()
end
check(r.EnumProjects(-1,"")==proj and "r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
result.writes_performed=0
if scope then
  -- A positioned render can compare a fixed patch without any trial slots.
  -- Of the allowed native steps only a rename cannot change the sound.
  -- Fully satisfied patches still pass through the evidence check below.
  if native and not listenOnly and not variants and #scope.ranges==0 then
    local satisfied=#steps==0 and (eventBatch or gains>0 or #satisfiedFx>0)
    local audible=false
    for _,step in ipairs(steps) do
      if step.kind~="rename" then audible=true;break end
    end
    check(audible or satisfied,checking and "PLAN_CHANGED" or "EMPTY_SCOPE")
    scope.fixed_candidate=true
    scope.max_rounds=1
  end
  check(listenOnly or variants or scope.fixed_candidate or #scope.ranges>0,"EMPTY_SCOPE")
  check(not scope.render or native or gains>0,"RENDER_REQUIRES_GAINS")
  check(not initial or #scope.ranges>0,"NO_PROPOSAL_SLOTS")
  check(not proposing or #values==#scope.ranges,"BAD_VALUES")
  if listenOnly and native.recipient=="metrics_only" then
    table.insert(notes,1,string.format("单次测量，授权后有效 %d 秒。测完自动结束，禁止写回。",scope.duration_seconds))
  elseif listenOnly then
    table.insert(notes,1,string.format("单次试听，授权后有效 %d 秒。仅比较，禁止写回。",scope.duration_seconds))
  else
    local purpose=scope.fixed_candidate and "授权后在副本中各渲染一次原版和固定候选。"
      or "授权后可试不同取值，本步不写入工程。"
    if variants then
      purpose="先在副本试听原版和下列第 1 轮。客户端可读取各版音符，在原版或已完成轮次上继续修改。"
        .."每轮沿用下列音符范围、保留项与权限。"..variants.notice
    end
    local decision=scope.delivery=="apply_selected" and
      "选原版不改工程。允许客户端选定已完成的一轮后一次写入全部改动（含固定项）。" or "仅比较，禁止写回。"
    table.insert(notes,1,purpose..decision..string.format("一次授权，最多 %d 轮，%d 秒。",scope.max_rounds,scope.duration_seconds))
  end
  if scope.render and scope.max_rounds>1 then
    notes[1]=notes[1].." 任务中可回听原版与各轮，结束即释放本机试听缓存。"
  end
  if native then
    local point=native.position=="master" and "完整母带（含总线及母带 FX）" or
      (caption(objects[native.track_ref])..(native.position=="post_fx" and "  FX 后、推子前" or "  推子后"))
    table.insert(notes,2,string.format("本机临时工程副本 · %s · %d 至 %d ms · 48 kHz 双声道。",point,native.start_ms,native.end_ms))
    if result.region then
      local region=result.region
      notes[2]=notes[2]..string.format("区域 %d%s，包含前 %d ms、后 %d ms 的实际音频。",region.number,
        region.within_ms and " 片段" or "",region.before_ms,region.after_ms)
      if scope.delivery=="apply_selected" then notes[2]=notes[2].."区域仅限试听，写入对象见改动清单。" end
    elseif result.area then
      local area=result.area
      notes[2]=notes[2]..string.format("试听时段来自第 %d 轨框选%s，包含前 %d ms、后 %d ms 的实际音频。",
        area.number,area.within_ms and "的一部分" or "",area.before_ms,area.after_ms)
      if scope.delivery=="apply_selected" then notes[2]=notes[2].."此处仅指定试听时间，写入对象见改动清单。" end
    end
    if native.pre_roll_ms then
      notes[2]=notes[2]..string.format("本机提前渲染 %d ms 预热，预热段不计入指标、不试听、不发送。",native.pre_roll_ms)
    end
    table.insert(notes,3,native.recipient=="metrics_only" and "只返回指标，不播放、不发送音频。" or
      native.recipient=="mcp_client" and
      (listenOnly and "允许向本次 MCP 客户端发送此片段的 WAV。客户端可能转发给远程模型。" or
       "允许向本次 MCP 客户端发送此片段的基线与候选 WAV 用于听评。客户端可能转发给远程模型。") or
      "只返回指标，音频仅在本机试听。")
  elseif scope.render then
    table.insert(notes,2,string.format("从 %d ms 起取 %d ms，轨道 FX 前素材乘推子求和。忽略 FX、声像、路由、静音及推子自动化。停止走带后可用系统默认输出试听基线和候选。",scope.render.start_ms,scope.render.duration_ms))
  else table.insert(notes,2,"仅校验参数与变更，不渲染音频。") end
elseif #steps==0 and not (checking and (#satisfiedRoutes>0 or #satisfiedGains>0 or #satisfiedFx>0
    or #satisfiedEnvelopes>0 or #audioEdit.satisfied>0)) then
  checkSelection()
  areaGuard.verify()
  result.state="already_satisfied";return result
end
-- Length-prefixed facts, not a whole-project revision. Keep this private.
if monitor and monitor.note then table.insert(notes,scope and 2 or 1,monitor.note) end
if not scope and (op=="prepare" or op=="verify") and steps[1] and steps[1].kind~="file" then
  table.insert(notes,1,"提交并获准后直接写入工程，不先生成试听版。")
end
-- The plan binds ranges. A trial additionally binds its resolved timing and
-- exact expected MIDI on the original, the renderer and the final selection.
if noteImage and proposing and not initial then
  -- A new take only exists after insertion in the disposable renderer.
  -- Its private readback travels with the selected round, never with the
  -- proposal. A missing or truncated result cannot authorize a write.
  if newTakes and not renderCopy and (op=="choose" or expected:find("_midi",1,true)) then
    local pinned,actual=expected:match("^(.+_midi%x+)_takes(%x+)$")
    if not pinned or #actual~=32*#newTakes then return reject("PLAN_CHANGED") end
    expected=pinned
    for i,step in ipairs(newTakes) do
      step.emptyImage=actual:sub(32*i-31,32*i-16)
      step.heard=actual:sub(32*i-15,32*i)
    end
  end
  -- Different requests may quantize to identical source bytes.
  local image=string.format("%016x",noteIO.fnv(noteImage,variants and variants.path or table.concat(values,",")))
  local original,stamp=expected:match("^(.-)_midi(%x+)$")
  if op=="trial" and not renderCopy and not stamp then
    proof=image
  else
    if image~=stamp then return reject("PLAN_CHANGED") end
    expected=original
  end
end
local evidence=table.concat(dependencies)
if native and #evidence>=4096 then
  -- Same byte-for-byte proof without a Lua formatter call for every byte.
  local hex={}
  for byte=0,255 do hex[string.char(byte)]=string.format("%02x",byte) end
  evidence=evidence:gsub(".",hex)
else
  evidence=evidence:gsub(".",function(c) return string.format("%02x",c:byte()) end)
end
if evidence=="" then evidence="-" end
if native then
  if renderCopy then
    expected=expected:match("^([^_]+)_")
  else
    -- Only a bounded audition may carry a serialization clock in its private
    -- proof. Ordinary file exports and project saves keep the raw guard.
    local previous=scope and (expected and expected:match("^[^_]+_([^_]+)") or "")
    local precise=noteImage and {} or nil
    local tag=renderStamp(false,previous,renderCurrent,precise)
    -- A time selection can also lose digits on save. Do not round its
    -- identity or retarget to whatever is selected in the worker.
    for id,entry in pairs(areaGuard.rows or {}) do
      if id:match("^az_%x+_s_") then
        local l,h=entry.row.start_seconds,entry.row.end_seconds
        if l~=tonumber(string.format("%.14f",l)) or h~=tonumber(string.format("%.14f",h)) then
          tag=tag..string.format("_times%.17g,%.17g",l,h)
        end
        break
      end
    end
    if precise and #precise>0 then tag=tag.."_exact"..table.concat(precise) end
    renderCurrent()
    if exporting then tag=string.format("%016x",fold(fold(5381,tag),exporting)) end
    local now=reader.audioSource(proj,choice,true)
    -- An explicit request for project A depends only on A. Changing an
    -- excluded B's trim must not invalidate it.
    if choice=="b" then
      check(now.state==monitor.state and now.match==monitor.match,"SOURCE_CHANGED")
      tag=tag.."_deckb"..now.state..(now.match and "_matched" or "")
    elseif choice=="p" then tag=tag.."_deckp" end
    if newTakes then tag=tag.."_ppq"..newTakes.grid end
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
checkSelection()
if checking and evidence~=expected then return reject("PLAN_CHANGED") end
-- Selection and annotations may change while reading plug-ins without a
-- project revision. Verify again before delivering a plan or starting work.
if result.region then markerIO.resolve(result.region.region_ref) end
if variants then
  local page=variants.page and variants.read()
  areaGuard.verify()
  variants.recheck()
  renderCurrent()
  checkSelection()
  if page then return page end
else areaGuard.verify() end
if initial then return {state="proposal_checked",writes_performed=0} end
if op=="commit" and steps[1] and steps[1].kind=="file" then
  result.state="file_ready"
  return result
end
if op=="begin" or (op=="trial" and not renderCopy) then
  -- Local display only. Send the verified slot order on this one Action,
  -- outside the public reply and proof. The host still submits just values.
  if op=="begin" and not renderCopy and scope.render and #scope.ranges>0 and r.MarineRead_TrialAdjust then
    local lines,byOp={},{}
    local function quote(s) return shortQuote(visibleTitle(json(s))) end
    for i,step in ipairs(steps) do byOp[step.operation]=i end
    for i,slot in ipairs(scope.ranges) do
      local n=byOp[slot.operation_index]
      local step,row=steps[n],changes[n]
      local label=string.format("操作 %d · #%d %s",slot.operation_index,step.dst.row.number,quote(step.dst.row.name))
      if slot.unit=="normalized" then
        local path,node={},step.node
        while node and node.id~="" do table.insert(path,1,node.pos);node=node.parent end
        label=label..string.format(" / FX %s %s / 参数 %d %s · 原值 %.12g",
          table.concat(path,"/"),quote(row.fx_name),step.k+1,quote(row.name),row.before)
        if slot.display_at_min then
          label=label.." · 两端显示 "..quote(slot.display_at_min).." / "..quote(slot.display_at_max)
        end
      elseif slot.unit=="delta_db" then
        label=label..string.format(" / 推子原值 %.12g dB",row.before_db)
      else
        local first=slot.notes and slot.notes[1] or slot
        local key=tonumber(first.note_ref:sub(-12),16)
        local group=slot.notes and string.format("共 %d 颗音，从第 %d 项开始 · 首音",#slot.notes,slot.edit_index)
          or string.format("第 %d 项",slot.edit_index)
        label=label..string.format(" / 片段 …%s · %s · 通道 %d PPQ %d 音高 %d",
          row.item_ref:sub(-8),group,((key>>8)&15)+1,key>>16,key&255)
        if first.source_velocity then label=label.." · 原力度 "..first.source_velocity end
      end
      lines[i]=string.format("%s %.17g %.17g %s",slot.unit,slot.min,slot.max,label)
    end
    r.MarineRead_TrialAdjust("ranges "..table.concat(lines,"\n"))
    areaGuard.verify()
  end
  result.state=op=="begin" and "authorized" or "candidate"
  return result
end
if #steps==0 and not listenOnly then result.state="already_satisfied";return result end
if op~="commit" and op~="choose" and not renderCopy then
  result.state="previewed"
  if #skipped>0 then notes[#notes+1]=string.format("已满足 %d 项，跳过。",#skipped) end
  local hasEvents=false
  for _,step in ipairs(steps) do if step.counts then hasEvents=true;break end end
  result.confirmation_text=reviewText(hasEvents or envelopeBatch)
  if (hasEvents or envelopeBatch) and labels.hasReference then
    briefTitles=function() result.confirmation_text=reviewText(op~="batch",true) end
  end
  -- A read-only preview has no plan or review window. At the response
  -- limit keep every change and point, and abbreviate duplicate prose.
  if op=="batch" and hasEvents then
    briefRead=function()
      local headers=#notes-#steps-(#skipped>0 and 1 or 0)
      for i,entry in ipairs(steps) do
        if entry.briefEvent then
          notes[headers+i],changes[i].event_summary=entry.briefEvent()
          if changes[i].example_at then notes[headers+i]="范围下限示例 · "..notes[headers+i] end
        elseif entry.kind=="envelope" then
          local lane=changes[i].target
          local c=envIO.curve(#entry.after>0 and entry.after or changes[i].before or {})
          notes[headers+i]=string.format("#%d %s [%d,%d) ms %d→%d %s",entry.dst.row.number,lane.lane,
            lane.start_ms,lane.end_ms,#entry.x.indices,#entry.after,c.curve_id or changes[i].before_curve.curve_id)
        end
      end
      -- Compact escapes cost more once escaped again inside JSON.
      result.confirmation_text=reviewText(false)
    end
  end
  if op=="prepare" or op=="verify" then proof=evidence end
  return result
end
--@@EXECUTE@@
