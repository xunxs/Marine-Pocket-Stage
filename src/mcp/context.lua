-- UI state can change without advancing the project revision. Sample only the
-- requested fields in this Action. No handles or selection survive the read.
local function deckPoint(observing)
--@@POINT@@
end
if op=="point" then
  result.tracks,result.deck_point=nil,deckPoint()
  return result
end
requireThat(a[6]=="context" and (not a[8] or a[8]=="observe" or a[8]=="since"),"BAD_QUERY")
local context={}
local function finite(v)
  return type(v)=="number" and math.abs(v)<math.huge
end
local function integer(v)
  return finite(v) and v%1==0
end
-- The native queue is a snapshot, not a stream or a transport command.
-- Keep gesture order across repeats. Never expose a partial or malformed row.
local function deckMoments()
  local unavailable={state="unavailable",dropped=0,rows=array()}
  if not deckPair then return unavailable end
  local ok,data=pcall(deckBridge,"moments")
  if not ok or type(data)~="string" or #data>2048 or not data:match("^m1 [0-9 %-]+$")
    or data:find("  ",1,true) or data:sub(-1)==" " then return unavailable end
  local values={}
  for token in data:sub(4):gmatch("%S+") do
    local v=tonumber(token)
    if math.type(v)~="integer" or v< -9007199254740991 or v>9007199254740991
      or tostring(v)~=token then return unavailable end
    values[#values+1]=v
  end
  local dropped=values[1]
  if #values%6~=1 or #values>1+16*6 or dropped<0 or #values==1 and dropped~=0 then return unavailable end
  local rows=array()
  local lastId,lastAge=0,math.huge
  for i=2,#values,6 do
    local id,pos,version,rate,loop,age=table.unpack(values,i,i+5)
    if id<=lastId or age<0 or age>lastAge or version<0 or version>2147483647
      or rate<=0 or (loop~=0 and loop~=1) then return unavailable end
    local rev="r"..version
    rows[#rows+1]={id=id,position_seconds=pos/1000000,revision=rev,playrate=rate/1000000,
      repeat_enabled=loop==1,age_ms=age,revision_changed=rev~=revision}
    lastId,lastAge=id,age
  end
  return {state=#rows==0 and "none" or "ok",dropped=dropped,rows=rows}
end
local function range(loop)
  local first,last=r.GetSet_LoopTimeRange2(proj,false,loop,0,0,false)
  requireThat(finite(first) and finite(last) and first<=last,"READ_UNAVAILABLE")
  return {active=last>first,start_seconds=first,end_seconds=last}
end
local function cursor(play)
  local state
  if play then
    if result.paused then state="paused"
    elseif result.playing then state="playing"
    else return {state="stopped"} end
  end
  -- Reuse the exact position behind the project's tempo and meter.
  local s,qn=result.position_seconds,result.position_qn
  if play~=result.playing then
    if play then s=r.GetPlayPosition() else s=r.GetCursorPosition() end
    requireThat(finite(s),"READ_UNAVAILABLE")
    qn=r.TimeMap2_timeToQN(proj,s)
  end
  requireThat(finite(s) and finite(qn),"READ_UNAVAILABLE")
  return {state=state,position_seconds=s,position_qn=qn}
end
local function trackRef(t)
  return checked(ref(t),"t_"..key:sub(1,12).."_")
end
local function selection(items)
  local total,limit
  if items then total,limit=r.CountSelectedMediaItems(proj),128
  else total,limit=r.CountSelectedTracks2(proj,true),256 end
  requireThat(integer(total) and total>=0,"READ_UNAVAILABLE")
  local rows,seen=array(),{}
  local master=not items and r.GetMasterTrack(proj)
  for i=0,math.min(total,limit)-1 do
    local row
    if items then
      row=arrange.item(i)
    else
      local t=r.GetSelectedTrack2(proj,i,true)
      requireThat(t and r.ValidatePtr2(proj,t,"MediaTrack*") and r.IsTrackSelected(t),"SNAPSHOT_CHANGED")
      if t==master then row={track_ref="master",number=0}
      else
        local num=number(t,"IP_TRACKNUMBER")
        requireThat(num>=1 and num<=count and num%1==0,"SNAPSHOT_CHANGED")
        row={track_ref=trackRef(t),number=num}
      end
    end
    local id=row.item_ref or row.track_ref
    requireThat(not seen[id],items and "AMBIGUOUS_ITEM" or "AMBIGUOUS_TRACK")
    seen[id],rows[i+1]=true,row
  end
  return {total=total,truncated=total>limit,rows=rows}
end
local function fxContext(mode)
  local unavailable={state="unavailable"}
  if not r.GetTouchedOrFocusedFX then return unavailable end
  local ok,tr,item,_,idx,parm=r.GetTouchedOrFocusedFX(mode)
  if ok==false then return {state="none"} end
  if ok~=true or not integer(parm) or parm<0 then return unavailable end
  -- In focus mode parm is a flag, never a parameter number.
  if mode==1 and parm&1~=0 then return {state="unfocused"} end
  if not integer(tr) or tr< -1 or tr>=count or not integer(item) or item< -1
    or not integer(idx) or idx<0 then return unavailable end
  local master=tr==-1
  if item>=0 then return {state="unsupported",kind="take"} end
  if idx&0x1000000~=0 then return {state="unsupported",kind=master and "monitoring" or "input"} end
  local t
  if master then t=r.GetMasterTrack(proj) else t=r.GetTrack(proj,tr) end
  if not t or not r.ValidatePtr2(proj,t,"MediaTrack*") then return unavailable end
  local id=master and "master" or trackRef(t)
  local prefix=fxPrefix(id)
  -- Match the full container address and GUID in the same budgeted tree as fx_list.
  local tree=fxTree(t,nil,master)
  local n=tree.nodes[r.TrackFX_GetFXGUID(t,idx)]
  if not n or n.idx~=idx then return unavailable end
  local row={state="ok",track_ref=id,fx_ref=checked(n.ref,prefix)}
  if n.parent.ref then row.parent_fx_ref=checked(n.parent.ref,prefix) end
  if mode==0 then
    if r.TrackFX_GetOffline(t,idx)~=false then return unavailable end
    local params=r.TrackFX_GetNumParams(t,idx)
    if not integer(params) or parm>=params then return unavailable end
    local value=r.TrackFX_GetParamNormalized(t,idx,parm)
    if not finite(value) or value<0 or value>1 then return unavailable end
    row.index,row.value_normalized=parm,value
    if not master and n.ident~="" then
      local binding=reader.fxBinding(t,n,parm)
      if binding then row.param_ref=paramRef(n,parm,binding) end
    end
    requireThat(r.TrackFX_GetFXGUID(t,idx)==n.id,"SNAPSHOT_CHANGED")
  end
  return row
end
for field in (a[8] and a[7]=="-" and "" or a[7]..","):gmatch("(.-),") do
  requireThat(not context[field],"BAD_QUERY")
  if field=="time_selection" or field=="loop_range" then context[field]=range(field=="loop_range")
  elseif field=="selected_tracks" or field=="selected_items" then context[field]=selection(field=="selected_items")
  elseif field=="edit_cursor" or field=="play_cursor" then context[field]=cursor(field=="play_cursor")
  elseif field=="focused_fx" then context[field]=fxContext(1)
  elseif field=="last_touched_param" then context[field]=fxContext(0)
  elseif field=="deck_point" or field=="deck_moments" or field=="deck_changes" or field=="areas" then context[field]=true
  else requireThat(false,"BAD_QUERY") end
end
-- Resolve last so that a point cannot take the FX budget away from the
-- existing context fields. Reuse only the tree read in this same Action.
local deckPayload
if context.deck_point then context.deck_point,deckPayload=deckPoint() end
if context.deck_moments then context.deck_moments=deckMoments() end
if a[8] or context.deck_changes then
  ;(function()
--@@OBSERVATION@@
  end)()
end
if context.areas then context.areas=areaIO.read(itemRef) end
requireThat(r.EnumProjects(-1,"")==proj and "r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
result.tracks,result.context=nil,next(context) and context or nil
return result
