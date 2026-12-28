-- Small, synchronous primitives shared by the deck and reviewed batches.
-- The caller owns preflight, undo scope, journaling and failure recovery.
local r=reaper

-- The deck and a live batch run in separate Lua states on the main thread.
-- Either can close the gesture once, without holding an undo block over defer.
-- This session-only marker never goes into the project or an offline copy.
local function stripKey(proj) return "stripUndo:"..tostring(proj) end
local function stripPending(proj,mark)
  return not mark or r.GetExtState("MarinePocketStage",stripKey(proj))==mark
end

-- A send has no public GUID of its own. Even with no visible automation,
-- REAPER exposes its volume and pan envelopes read-only. Pointers alone
-- can be reused after a deletion, including at the original send index.
local envKeys={D_VOL="P_ENV:<VOLENV",D_PAN="P_ENV:<PANENV"}
local function sendEnvelope(proj,t,cat,i,field)
  if not r.GetSetEnvelopeInfo_String or not r.ValidatePtr2 then return end
  local env=r.GetTrackSendInfo_Value(t,cat,i,envKeys[field])
  if not env or env==0 or not r.ValidatePtr2(proj,env,"TrackEnvelope*") then return end
  local ok,id=r.GetSetEnvelopeInfo_String(env,"GUID","",false)
  if ok and type(id)=="string" and #id==38 and id:find("[1-9A-Fa-f]")
    and id:match("^{%x%x%x%x%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x+}$") then return id,env end
end
local function sendState(proj,tr,i,field)
  local get=r.GetTrackSendInfo_Value
  if not envKeys[field] or not get or not r.GetTrackNumSends or not r.GetSetEnvelopeInfo_String or not r.GetTrackGUID
    or not r.ValidatePtr2 or not tr or not r.ValidatePtr2(proj,tr,"MediaTrack*") then return end
  local n=r.GetTrackNumSends(tr,0)
  if i<0 or i>=n then return end
  local dst=get(tr,0,i,"P_DESTTRACK")
  if not dst or not r.ValidatePtr2(proj,dst,"MediaTrack*") then return end
  local a,b=r.GetTrackGUID(tr),r.GetTrackGUID(dst)
  if not a or not b or a=="" or b=="" then return end
  local id,env=sendEnvelope(proj,tr,0,i,field)
  if not id then return end
  local from,to=get(tr,0,i,"I_SRCCHAN"),get(tr,0,i,"I_DSTCHAN")
  local midi,mode=get(tr,0,i,"I_MIDIFLAGS"),get(tr,0,i,"I_SENDMODE")
  if not from or not to or not midi or not mode then return end
  -- Only indistinguishable mappings need a second envelope lookup.
  if n>1 and r.GetTrackNumSends(dst,-1)>1 then
    for j=0,n-1 do
      if j~=i and get(tr,0,j,"P_DESTTRACK")==dst and get(tr,0,j,"I_SRCCHAN")==from
        and get(tr,0,j,"I_DSTCHAN")==to and get(tr,0,j,"I_SENDMODE")==mode and get(tr,0,j,"I_MIDIFLAGS")==midi then
        local peer=sendEnvelope(proj,tr,0,j,field)
        if not peer or peer==id then return end
      end
    end
  end
  local value=get(tr,0,i,field)
  if type(value)~="number" or not (math.abs(value)<math.huge) then return end
  return table.concat({tostring(tr),a,tostring(dst),b,n,from,to,midi,mode,
    get(tr,0,i,"I_SLOT_HINT") or "-",tostring(env),id},"/"),value
end

-- The live Action may start while the mouse is still down. Keep just the
-- last verified state in memory, separate from a pending main-strip wheel.
local function sendKey(proj) return "sendUndo:"..tostring(proj) end
-- Selecting another track advances the project counter without taking a
-- snapshot. Check the undo history alongside the send identity and value.
local function undoHistory(proj)
  if r.Undo_GetCurEntry and r.Undo_GetNumEntries and r.Undo_GetEntryTime and r.Undo_IsEntryAltTree then
    local pos,n=r.Undo_GetCurEntry(proj),r.Undo_GetNumEntries(proj)
    if pos and n and pos>=0 and pos<n then
      local time,branches=r.Undo_GetEntryTime(proj,pos),r.Undo_IsEntryAltTree(proj,pos)
      if time and time>0 and branches and branches>=0 then
        return string.format("u%d/%d/%.17g/%d",pos,n,time,branches)
      end
    end
  end
  return r.GetProjectStateChangeCount(proj)
end
local function sendMark(proj,tr,i,field,id,value)
  return string.format("%d:%d:%s:%s:%s:%.17g",r.GetMediaTrackInfo_Value(tr,"IP_TRACKNUMBER")-1,
    i,field,undoHistory(proj),id,value)
end
local function stageSendUndo(g)
  if g.value~=g.original then
    g.mark=sendMark(g.proj,g.tr,g.idx,g.key,g.id,g.value)
    r.SetExtState("MarinePocketStage",sendKey(g.proj),g.mark,false)
  elseif g.mark then
    r.DeleteExtState("MarinePocketStage",sendKey(g.proj),false)
    g.mark=nil
  end
end
local function sendPending(g)
  return not g.mark or r.GetExtState("MarinePocketStage",sendKey(g.proj))==g.mark
end
local function undoProject(proj,expected)
  if r.EnumProjects(-1,"")==proj then return true end
  -- Only finish our own gesture on another open tab. Never activate it.
  if not expected or not r.ValidatePtr2 or not r.ValidatePtr2(0,proj,"ReaProject*") then return false end
  local index,previous=0,nil
  while true do
    local tab=r.EnumProjects(index,"")
    if not tab or tab==previous then return false end
    if tab==proj then return true end
    index,previous=index+1,tab
  end
end
local function finishSendUndo(proj,expected)
  local key=sendKey(proj)
  local pending=r.GetExtState("MarinePocketStage",key)
  if not pending or pending=="" or expected and pending~=expected then return end
  r.DeleteExtState("MarinePocketStage",key,false)
  if not undoProject(proj,expected) then return end
  local t,i,field=pending:match("^(%d+):(%d+):(D_%u+):")
  if not t or not envKeys[field] or tonumber(t)>=r.CountTracks(proj) then return end
  local tr=r.GetTrack(proj,tonumber(t))
  i=tonumber(i)
  local id,value=sendState(proj,tr,i,field)
  if id and pending==sendMark(proj,tr,i,field,id,value) then
    r.Undo_OnStateChangeEx2(proj,field=="D_VOL" and "MARINE - Send volume" or "MARINE - Send pan",1,-1)
  end
end
-- The live action cannot see the deck's Lua gesture. Reconstruct the
-- complete marker on its side before recording an undo entry.
local function stripMark(num,field,tr,id,value,history)
  return string.format("%d:%s:%s:%s:%s:%.17g",num,field,history,tostring(tr),id,value)
end
local function stageStripUndo(g,changed)
  local key=stripKey(g.proj)
  if changed then
    g.mark=stripMark(g.num,g.key,g.tr,g.id,g.value,g.history)
    r.SetExtState("MarinePocketStage",key,g.mark,false)
  elseif g.mark and stripPending(g.proj,g.mark) then
    r.DeleteExtState("MarinePocketStage",key,false)
    g.mark=nil
  end
end
local function finishStripUndo(proj,expected)
  if not expected then finishSendUndo(proj) end
  local key=stripKey(proj)
  local pending=r.GetExtState("MarinePocketStage",key)
  if not pending or pending=="" or expected and pending~=expected then return end
  r.DeleteExtState("MarinePocketStage",key,false)
  if not undoProject(proj,expected) then return end
  local n,field=pending:match("^(%-?%d+):(D_%u+):")
  local label=field=="D_VOL" and "Track volume" or field=="D_PAN" and "Track pan"
  if not label then return end
  n=tonumber(n)
  local tr
  if n==-1 and r.GetMasterTrack then tr=r.GetMasterTrack(proj)
  elseif n>0 and n<=r.CountTracks(proj) then tr=r.GetTrack(proj,n-1) end
  if not tr or not r.ValidatePtr2(proj,tr,"MediaTrack*") then return end
  local id,value=r.GetTrackGUID(tr),r.GetMediaTrackInfo_Value(tr,field)
  if not id or id=="" or type(value)~="number" then return end
  if pending==stripMark(n,field,tr,id,value,undoHistory(proj)) then
    r.Undo_OnStateChangeEx2(proj,"MARINE - "..label,1,-1)
  end
end

local function append(proj)
  local n=r.CountTracks(proj)
  if r.InsertTrackInProject and (proj~=0 or not r.InsertTrackAtIndex) then r.InsertTrackInProject(proj,n,0)
  else r.InsertTrackAtIndex(n,false) end
  if r.CountTracks(proj)==n+1 then return r.GetTrack(proj,n) end
end

local function rename(t,name)
  if not r.GetSetMediaTrackInfo_String(t,"P_NAME",name,true) then return false end
  local ok,actual=r.GetSetMediaTrackInfo_String(t,"P_NAME","",false)
  return ok and actual==name
end

local function channels(t,n)
  return r.SetMediaTrackInfo_Value(t,"I_NCHAN",n) and r.GetMediaTrackInfo_Value(t,"I_NCHAN")==n
end

-- Send indices can move, even among sends to the same track. Keep the
-- original peer routes and the verified writes to our own send separately.
local fields={"I_SRCCHAN","I_DSTCHAN","I_SENDMODE","I_MIDIFLAGS","D_VOL","B_MUTE",
              "D_PAN","D_PANLAW","B_PHASE","B_MONO","I_AUTOMODE"}
local function sendValues(t,cat,i)
  local values={}
  for _,key in ipairs(fields) do
    local v=r.GetTrackSendInfo_Value(t,cat,i,key)
    if type(v)~="number" or not (math.abs(v)<math.huge) then return end
    values[key]=v
  end
  return values
end
local function signature(values)
  local parts={}
  for j,key in ipairs(fields) do
    parts[j]=string.pack("d",values[key])
  end
  return table.concat(parts)
end
-- The two indices are independent. Match the actual instance, then require
-- the receive to agree on all fields, even for dormant envelopes.
local function readSend(proj,src,dst,i)
  local get=r.GetTrackSendInfo_Value
  if get(src,0,i,"P_DESTTRACK")~=dst or get(src,0,i,"P_SRCTRACK")~=src then return end
  local vol,v=sendEnvelope(proj,src,0,i,"D_VOL")
  local pan,p=sendEnvelope(proj,src,0,i,"D_PAN")
  local values=sendValues(src,0,i)
  if not vol or not pan or vol==pan or not values then return end
  local found=false
  for j=0,r.GetTrackNumSends(dst,-1)-1 do
    if get(dst,-1,j,"P_SRCTRACK")==src then
      local other=sendEnvelope(proj,dst,-1,j,"D_VOL")
      local side=sendEnvelope(proj,dst,-1,j,"D_PAN")
      if other==vol or side==pan then
        if found or other~=vol or side~=pan or get(dst,-1,j,"P_DESTTRACK")~=dst then return end
        local receive=sendValues(dst,-1,j)
        if not receive or signature(receive)~=signature(values) then return end
        found=true
      end
    end
  end
  if not found then return end
  values.id,values.volume,values.pan=vol..pan,v,p
  return values
end
local function dormant(env)
  if r.CountEnvelopePoints(env)~=0 or r.CountAutomationItems(env)~=0 then return false end
  local ok,s=r.GetEnvelopeStateChunk(env,"",false)
  if not ok then return false end
  local arm=s:match("[\r\n]%s*ARM%s+(%S+)")
  return s:match("[\r\n]%s*ACT%s+(%S+)")=="0" and (not arm or arm=="0")
end
local function sendWritable(values,both)
  local override=r.GetGlobalAutomationOverride()
  local mode=override>=0 and override or values.I_AUTOMODE
  return mode~=2 and mode~=3 and mode~=4 and dormant(values.volume) and (not both or dormant(values.pan))
end
local function peerRoutes(src,dst,skip,proj)
  local routes={}
  for i=0,r.GetTrackNumSends(src,0)-1 do
    if i~=skip and r.GetTrackSendInfo_Value(src,0,i,"P_DESTTRACK")==dst then
      local values=sendValues(src,0,i)
      local id=not proj and "" or sendEnvelope(proj,src,0,i,"D_VOL")
      if not values or not id then return end
      routes[#routes+1]=id..signature(values)
    end
  end
  table.sort(routes)
  return table.concat(routes)
end
local function addSend(src,dst,proj,verify)
  -- Older panel hosts may only expose the route fields. A reviewed batch
  -- always supplies its project and requires native envelope identity.
  proj=proj or (r.GetSetEnvelopeInfo_String and r.EnumProjects(-1,""))
  local guard={count=r.GetTrackNumSends(src,0),before=peerRoutes(src,dst,nil,proj),
               dst=dst,proj=proj,verify=verify}
  if not guard.before then return end
  local idx=r.CreateTrackSend(src,dst)
  if type(idx)=="number" and math.tointeger(idx) and idx>=0 and idx<=guard.count
    and r.GetTrackNumSends(src,0)==guard.count+1
    and r.GetTrackSendInfo_Value(src,0,idx,"P_DESTTRACK")==dst then
    guard.acknowledged=true
    if verify and verify()==false then return nil,guard end
    if peerRoutes(src,dst,idx,proj)~=guard.before then return nil,guard end
    if proj then
      local values=readSend(proj,src,dst,idx)
      if not values or not sendWritable(values,true) then return nil,guard end
      guard.expected=values
    else guard.expected=sendValues(src,0,idx) end
    if not guard.expected then return nil,guard end
    return idx,guard
  end
  if r.GetTrackNumSends(src,0)~=guard.count then return nil,guard end
end
-- Re-resolve after every host call. Never carry a slot across a setter.
local function created(src,guard,configuring)
  local dst,proj,want=guard.dst,guard.proj,guard.expected
  if guard.verify and guard.verify(configuring)==false then return end
  if not want then return end
  local idx
  for j=0,r.GetTrackNumSends(src,0)-1 do
    if r.GetTrackSendInfo_Value(src,0,j,"P_DESTTRACK")==dst then
      local same
      if proj then
        same=sendEnvelope(proj,src,0,j,"D_VOL")==want.id:sub(1,38)
      else
        local values=sendValues(src,0,j)
        same=values and signature(values)==signature(want)
      end
      if same then
        if idx then return end
        idx=j
      end
    end
  end
  -- A neighbor may have disappeared and a second copy may now occupy the
  -- vacated slot. Even the right GUID is no longer a unique requested edge.
  -- Sorted peer signatures still permit pure reorderings.
  if idx and peerRoutes(src,dst,idx,proj)~=guard.before then return end
  if idx and proj then
    local actual=readSend(proj,src,dst,idx)
    if not actual or actual.id~=want.id or signature(actual)~=signature(want)
      or not sendWritable(actual,true) then return end
  end
  return idx
end
local function removeCreatedSend(src,dst,guard)
  if not guard.expected or r.GetTrackNumSends(src,0)~=guard.count+1 then return false end
  local idx=created(src,guard)
  return idx~=nil and r.RemoveTrackSend(src,0,idx)
    and r.GetTrackNumSends(src,0)==guard.count and peerRoutes(src,dst,nil,guard.proj)==guard.before
end
local function setSend(src,idx,guard,key,value)
  if guard.proj then idx=created(src,guard,true)
  elseif guard.verify and guard.verify(true)==false then return false end
  if not idx or not r.SetTrackSendInfo_Value(src,0,idx,key,value) then return false end
  local old=guard.expected[key]
  guard.expected[key]=value
  if guard.proj then
    if created(src,guard) then return true end
  elseif r.GetTrackSendInfo_Value(src,0,idx,key)==value then return true end
  guard.expected[key]=old
  return false
end

local function configure(src,idx,from,to,mode,audioOnly,unity,guard)
  local function set(key,value)
    return setSend(src,idx,guard,key,value)
  end
  if not set("I_SRCCHAN",from) or not set("I_DSTCHAN",to) then return "SEND MAPPING FAILED" end
  if not set("I_SENDMODE",mode) then return "SEND MODE FAILED" end
  if audioOnly and not set("I_MIDIFLAGS",31) then return "SEND MAPPING FAILED" end
  if unity and (not set("D_VOL",1) or not set("B_MUTE",0)) then return "SEND LEVEL FAILED" end
end

local function fxEnabled(t,idx,enabled)
  r.TrackFX_SetEnabled(t,idx,enabled)
  return r.TrackFX_GetEnabled(t,idx)==enabled
end

return {append=append,rename=rename,channels=channels,addSend=addSend,configure=configure,
        readSend=readSend,sendWritable=sendWritable,created=created,
        undoHistory=undoHistory,stageStripUndo=stageStripUndo,stripPending=stripPending,finishStripUndo=finishStripUndo,
        sendState=sendState,sendEnvelope=sendEnvelope,stageSendUndo=stageSendUndo,sendPending=sendPending,finishSendUndo=finishSendUndo,
        setSend=setSend,removeCreatedSend=removeCreatedSend,fxEnabled=fxEnabled}
