-- Sample exactly once per explicit project query. Endpoint internals never
-- enter result, transcript, project chunks or a continuously running script.
local wire=(function()
--@@OBSERVATION_WIRE@@
end)()
local function call(command)
  if collaboration then
    local ok,data=pcall(deckBridge,command)
    if ok and type(data)=="string" then return data end
  end
  return "unavailable"
end
if context.deck_changes then
  local data=call("demo_read")
  if data=="none" or data=="unavailable" then context.deck_changes={state=data}
  else
    local demo=wire.read(data,wire.shared)
    requireThat(demo and demo.state=="ok" and demo.revision_changed==nil,"INVALID_RESPONSE")
    demo.revision_changed=demo.after_revision~=revision
    context.deck_changes=demo
  end
end
if not a[8] then return end
requireThat(collaboration,"OBSERVATION_UNSUPPORTED")
local function checked(value,reason)
  requireThat(value,"OBSERVATION_"..(reason or "unavailable"):upper())
  return value
end
local previous,payload
if a[8]=="since" then
  requireThat(#a==9 and #a[9]==35 and a[9]:match("^ob_[0-9a-f]+$"),"BAD_QUERY")
  local data=call("recall "..a[9])
  requireThat(data~="expired","OBSERVATION_EXPIRED")
  previous=checked(wire.read(data,wire.private))
  payload=previous.payload
elseif a[8]=="observe" then
  if a[9]=="item" then
    requireThat(#a==10,"BAD_QUERY")
    local tr,id=a[10]:match("^t_"..key:sub(1,12).."_(%x+)_i_(%x+)$")
    requireThat(tr and #tr==32 and #id==32,"OBSERVATION_STALE")
    payload="p1 item "..tr.." "..id
  else
    local row,target
    if context.deck_point and a[9]=="deck_point" then
      requireThat(#a==9,"BAD_QUERY")
      row,target=context.deck_point,deckPayload
    else row,target=deckPoint(true) end
    requireThat(target and row.state=="ok","OBSERVATION_"..row.state:upper())
    payload=target
  end
else requireThat(false,"BAD_QUERY") end

local current=checked(reader.observePoint(proj,payload,previous))
local diff=checked(reader.pointChanges(previous or current,current,key))
local report=previous and diff or {kind=diff.kind,scope=diff.scope,coverage=diff.coverage,
  after_revision=diff.after_revision,after_host_seconds=diff.after_host_seconds}
-- Return current edit handles only for unambiguous after-notes. Use
-- exactly the timeline reader's witnesses. A deleted note gets no handle.
local function handoffNotes()
  local id=report.scope.item_ref
  local changed={}
  for _,row in ipairs(report.changes) do
    if row.kind=="note" and row.after then changed[#changed+1]=row.after end
  end
  if #changed==0 then return end
  -- A reliable note identity does not imply a directly editable source.
  -- Surface only known blockers at this endpoint. Preview still checks the
  -- complete edit, including pools, locks, grouping and intervening edits.
  local src=current.rows[current.order[1]].data
  local blockers={}
  if src.looped then blockers.looped=true end
  if src.play_rate~=1 then blockers.play_rate=src.play_rate end
  if src.source_offset_ms~=0 then blockers.source_offset_ms=src.source_offset_ms end
  if next(blockers) then report.note_edit_blockers=blockers end
  if type(rawget(r,"MIDI_GetAllEvts"))~="function" then
    report.note_refs_unavailable=true
    return
  end
  local function budget(bytes)
    requireThat(not bytes or bytes<=4*1024*1024,"OBSERVATION_LIMIT")
    requireThat(r.time_precise()-result.sampled_at_host_seconds<.4,"OBSERVATION_TIMEOUT")
  end
  local it=findItem(id,budget)
  local info,_,_,chunk=itemInfo(it,false,budget)
  local take=r.GetActiveTake(it)
  requireThat(info.kind=="midi" and info.item_ref==id and take,"SNAPSHOT_CHANGED")
  local source={noteIO.capture(take,info,false,budget)}
  local identity=source[3]:gsub("[{}%-]","")
  requireThat(identity==current.rows[current.order[1]].take,"SNAPSHOT_CHANGED")
  for _,n in ipairs(changed) do
    local ok,sel,muted,start,finish,ch,pitch,vel=r.MIDI_GetNote(take,n.index)
    requireThat(ok and start==n.start_ppq and finish==n.end_ppq and ch+1==n.channel
      and pitch==n.pitch and vel==n.velocity and muted==n.muted,"SNAPSHOT_CHANGED")
    n.selected=sel
  end
  noteIO.references(take,info,changed,budget,source)
  for _,n in ipairs(changed) do n.selected=nil end
  budget()
  requireThat(r.GetActiveTake(it)==take and itemRef(it)==id and itemVersion(it,budget)==info.item_version
    and noteIO.read(take)==source[1],"SNAPSHOT_CHANGED")
  report.item={item_ref=id,item_version=info.item_version,note_snapshot=info.note_snapshot,
    _note_stamp=noteIO.evidence(info,chunk,source)}
end
if previous and current.kind=="item" then handoffNotes() end
requireThat(#encode(report,true)<=wire.shared,"OBSERVATION_LIMIT")
requireThat(r.EnumProjects(-1,"")==proj and current.revision==revision
  and "r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
-- Do not roll the client's baseline forward just because it read twice.
if previous then report.since=a[9] end
if previous and diff.change_count==0 and current.revision==previous.revision then
  report.ref=report.since
else
  local data=wire.pack(current,wire.private)
  requireThat(data,"OBSERVATION_LIMIT")
  local ref=call("remember "..data)
  requireThat(#ref==35 and ref:match("^ob_[0-9a-f]+$"),"OBSERVATION_UNAVAILABLE")
  report.ref=ref
end
result.observation=report
