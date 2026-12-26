-- Small, synchronous primitives shared by the deck and reviewed batches.
-- The caller owns preflight, undo scope, journaling and failure recovery.
local r=reaper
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
  r.SetMediaTrackInfo_Value(t,"I_NCHAN",n)
  return r.GetMediaTrackInfo_Value(t,"I_NCHAN")==n
end

-- Send indices can move, even among sends to the same track. Keep the
-- original peer routes and the verified writes to our own send separately.
local fields={"I_SRCCHAN","I_DSTCHAN","I_SENDMODE","I_MIDIFLAGS","D_VOL","B_MUTE",
              "D_PAN","D_PANLAW","B_PHASE","B_MONO","I_AUTOMODE"}
local function sendValues(src,i)
  local values={}
  for _,key in ipairs(fields) do values[key]=r.GetTrackSendInfo_Value(src,0,i,key) end
  return values
end
local function signature(values)
  local parts={}
  for j,key in ipairs(fields) do
    if type(values[key])~="number" then return nil end
    parts[j]=string.pack("d",values[key])
  end
  return table.concat(parts)
end
local function peerRoutes(src,dst,skip)
  local routes,match={}
  for i=0,r.GetTrackNumSends(src,0)-1 do
    if r.GetTrackSendInfo_Value(src,0,i,"P_DESTTRACK")==dst then
      local key=signature(sendValues(src,i))
      if not key then return nil end
      if key==skip then
        if match then return nil end
        match=i
      else routes[#routes+1]=key end
    end
  end
  table.sort(routes)
  return table.concat(routes),match
end
local function addSend(src,dst)
  local guard={count=r.GetTrackNumSends(src,0),before=peerRoutes(src,dst)}
  if not guard.before then return end
  local idx=r.CreateTrackSend(src,dst)
  if type(idx)=="number" and idx>=0 and r.GetTrackNumSends(src,0)==guard.count+1
    and r.GetTrackSendInfo_Value(src,0,idx,"P_DESTTRACK")==dst then
    guard.expected=sendValues(src,idx)
    return idx,guard
  end
  if r.GetTrackNumSends(src,0)~=guard.count then return nil,guard end
end
local function removeCreatedSend(src,dst,guard)
  if not guard.expected or r.GetTrackNumSends(src,0)~=guard.count+1 then return false end
  local key=signature(guard.expected)
  if not key then return false end
  local other,idx=peerRoutes(src,dst,key)
  return idx~=nil and other==guard.before and r.RemoveTrackSend(src,0,idx)
    and r.GetTrackNumSends(src,0)==guard.count and peerRoutes(src,dst)==guard.before
end
local function setSend(src,idx,guard,key,value)
  if not r.SetTrackSendInfo_Value(src,0,idx,key,value) then return false end
  local actual=r.GetTrackSendInfo_Value(src,0,idx,key)
  if actual~=value and not (key=="D_VOL" and actual and math.abs(actual-value)<=1e-9) then return false end
  guard.expected[key]=actual
  return true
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
        setSend=setSend,removeCreatedSend=removeCreatedSend,fxEnabled=fxEnabled}
