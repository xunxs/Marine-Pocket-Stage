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

local function addSend(src,dst)
  local before=r.GetTrackNumSends(src,0)
  local idx=r.CreateTrackSend(src,dst)
  if type(idx)=="number" and idx>=0 and r.GetTrackNumSends(src,0)==before+1
    and r.GetTrackSendInfo_Value(src,0,idx,"P_DESTTRACK")==dst then return idx end
end

local function configure(src,idx,from,to,mode,audioOnly,unity)
  local function set(key,value)
    return r.SetTrackSendInfo_Value(src,0,idx,key,value)
      and r.GetTrackSendInfo_Value(src,0,idx,key)==value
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
        fxEnabled=fxEnabled}
