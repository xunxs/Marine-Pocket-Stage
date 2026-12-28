-- Runs only inside check_mcp_notes.py's disposable, seven-track profile.
local mode=...
local n=reaper
local dir=n.GetResourcePath():gsub("\\","/").."/"
assert(dir:match("/build/MCP%-qa%-[^/]+/Profile/$") and n.CountTracks(0)==7)
local track=n.GetTrack(0,6)
local function save(stage,it,take)
  local _,name=n.GetSetMediaItemTakeInfo_String(take,"P_NAME","",false)
  local _,guid=n.GetSetMediaItemInfo_String(it,"GUID","",false)
  local _,tg=n.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
  local ok,raw=n.MIDI_GetAllEvts(take,"")
  assert(ok)
  local function get(k) return n.GetMediaItemInfo_Value(it,k) end
  local function prop(k) return n.GetMediaItemTakeInfo_Value(take,k) end
  local row={guid,tg,name,get("D_POSITION"),get("D_LENGTH"),prop("D_VOL"),get("B_MUTE"),
    prop("D_PAN"),get("D_VOL"),get("D_SNAPOFFSET"),prop("D_PITCH"),get("B_LOOPSRC"),
    (raw:gsub(".",function(byte) return string.format("%02x",byte:byte()) end))}
  local f=assert(io.open(dir.."owner."..stage,"wb"))
  f:write(table.concat(row,"|"))
  f:close()
  local fields={get("D_FADEINLEN"),get("D_FADEOUTLEN"),get("D_FADEINLEN_AUTO"),get("D_FADEOUTLEN_AUTO"),
    prop("I_CHANMODE")}
  f=assert(io.open(dir.."owner."..stage..".settings","wb"))
  f:write(table.concat(fields,"|"))
  f:close()
  local got,chunk=n.GetItemStateChunk(it,"",false)
  assert(got)
  f=assert(io.open(dir.."owner."..stage..".chunk","wb"))
  f:write(chunk)
  f:close()
  return chunk
end
if mode=="read" then
  if n.CountTrackMediaItems(track)==0 then return "missing" end
  assert(n.CountTrackMediaItems(track)==1)
  local it=n.GetTrackMediaItem(track,0)
  save("final",it,n.GetActiveTake(it))
  return "kept"
end
local proxy=setmetatable({},{__index=n})
local hit,frozen,failRead=false
local function intervene(phase,take)
  if hit or mode:match("^([^_]+)_")~=phase then return end
  hit=true
  local it=assert(n.GetTrackMediaItem(track,0))
  assert(take==n.GetActiveTake(it))
  local initial=save("initial",it,take)
  local action=mode:match("_(.+)$")
  if action=="name" or action=="failname" then assert(n.GetSetMediaItemTakeInfo_String(take,"P_NAME","Outside",true))
  elseif action=="cleared" then assert(n.GetSetMediaItemTakeInfo_String(take,"P_NAME","",true))
  elseif action=="position" then assert(n.SetMediaItemInfo_Value(it,"D_POSITION",1.03125))
  elseif action=="volume" or action=="gain" then assert(n.SetMediaItemTakeInfo_Value(take,"D_VOL",.5))
  elseif action=="frozen" then
    assert(n.SetMediaItemTakeInfo_Value(take,"D_VOL",.5))
    frozen=initial
  elseif action=="mute" then assert(n.SetMediaItemInfo_Value(it,"B_MUTE",1))
  elseif action=="pan" then assert(n.SetMediaItemTakeInfo_Value(take,"D_PAN",.25))
  elseif action=="itemgain" then assert(n.SetMediaItemInfo_Value(it,"D_VOL",.75))
  elseif action=="snap" then assert(n.SetMediaItemInfo_Value(it,"D_SNAPOFFSET",.125))
  elseif action=="fadein" then assert(n.SetMediaItemInfo_Value(it,"D_FADEINLEN",.125))
  elseif action=="fadeout" then assert(n.SetMediaItemInfo_Value(it,"D_FADEOUTLEN",.125))
  elseif action=="autoin" then assert(n.SetMediaItemInfo_Value(it,"D_FADEINLEN_AUTO",.125))
  elseif action=="autoout" then assert(n.SetMediaItemInfo_Value(it,"D_FADEOUTLEN_AUTO",.125))
  elseif action=="channel" then assert(n.SetMediaItemTakeInfo_Value(take,"I_CHANMODE",3))
  elseif action=="note" or action=="laternote" then
    assert(n.MIDI_InsertNote(take,false,false,480,540,5,71,69,false))
  elseif action=="cc" or action=="latercc" then
    assert(n.MIDI_InsertCC(take,false,false,480,176,5,11,88,false))
  elseif action=="tail" then
    assert(n.MIDI_SetAllEvts(take,string.pack("i4Bs4",965,0,string.char(176,123,0))))
  elseif action=="release" then
    local ok,raw=n.MIDI_GetAllEvts(take,"")
    assert(ok and raw:byte(24)==0)
    assert(n.MIDI_SetAllEvts(take,raw:sub(1,23)..string.char(98)..raw:sub(25)))
  elseif action=="events" then
    local ok,raw=n.MIDI_GetAllEvts(take,"")
    assert(ok and raw:byte(12)==80)
    assert(n.MIDI_SetAllEvts(take,raw:sub(1,11)..string.char(101)..raw:sub(13)))
  else assert(action=="clean" or action=="success" or action=="skip"
              or action=="unknown" or action=="user") end
  n.UpdateItemInProject(it)
  save("foreign",it,take)
  -- Preserve the original "native wrote, caller received false" injection
  -- as unknown. A clean recovery needs a positive acknowledgement first.
  failRead=action=="clean" and phase~="gain"
  return action=="unknown" or action=="user" or action=="volume" or action=="failname" or action=="skip"
end
function proxy.GetItemStateChunk(it,...)
  if frozen and it==n.GetTrackMediaItem(track,0) then return true,frozen end
  return n.GetItemStateChunk(it,...)
end
function proxy.CreateNewMIDIItemInProj(...)
  local it=n.CreateNewMIDIItemInProj(...)
  save("birth",it,n.GetActiveTake(it))
  intervene("create",n.GetActiveTake(it))
  return it
end
function proxy.MIDI_SetAllEvts(take,raw)
  if mode:match("^create_") then
    local f=assert(io.open(dir.."owner.unexpected","wb"))
    f:write("overwrote initial stream")
    f:close()
  end
  if mode=="events_skip" and intervene("events",take) then return false end
  if mode=="events_user" then
    assert(n.MIDI_InsertNote(take,false,false,40,140,0,56,80,false))
    assert(n.MIDI_InsertNote(take,false,false,220,370,0,64,60,false))
    assert(intervene("events",take))
    return false
  end
  local ok=n.MIDI_SetAllEvts(take,raw)
  if intervene("events",take) then return false end
  return ok
end
function proxy.SetMediaItemTakeInfo_Value(take,key,value)
  if key=="D_PITCH" then
    if mode=="pitch_skip" and intervene("pitch",take) then return false end
    if mode=="pitch_user" then
      assert(n.SetMediaItemTakeInfo_Value(take,"D_PITCH",3) and intervene("pitch",take))
      return false
    end
  end
  local ok=n.SetMediaItemTakeInfo_Value(take,key,value)
  if key=="D_PITCH" and intervene("pitch",take) then return false end
  return ok
end
function proxy.SetMediaItemInfo_Value(it,key,value)
  if key=="B_LOOPSRC" then
    if mode=="loop_skip" and intervene("loop",n.GetActiveTake(it)) then return false end
    if mode=="loop_user" then
      assert(n.SetMediaItemInfo_Value(it,"B_LOOPSRC",0) and intervene("loop",n.GetActiveTake(it)))
      return false
    end
  end
  local ok=n.SetMediaItemInfo_Value(it,key,value)
  if key=="B_LOOPSRC" and intervene("loop",n.GetActiveTake(it)) then return false end
  return ok
end
function proxy.GetSetMediaItemTakeInfo_String(take,key,value,set)
  if set and key=="P_NAME" then
    if mode=="name_skip" and intervene("name",take) then return false,"" end
    if mode=="name_user" then
      assert(n.GetSetMediaItemTakeInfo_String(take,"P_NAME","NewStage",true) and intervene("name",take))
      return false,"NewStage"
    end
  end
  local ok,s=n.GetSetMediaItemTakeInfo_String(take,key,value,set)
  if set and key=="P_NAME" and value=="NewStage" and intervene("name",take) then return false,s end
  return ok,s
end
function proxy.UpdateItemInProject(it)
  n.UpdateItemInProject(it)
  intervene("update",n.GetActiveTake(it))
end
function proxy.SetMediaTrackInfo_Value(t,key,value)
  if key=="D_VOL" and t==n.GetTrack(0,5) then
    intervene("gain",n.GetActiveTake(n.GetTrackMediaItem(track,0)))
    return false
  end
  return n.SetMediaTrackInfo_Value(t,key,value)
end
for _,key in ipairs({"MIDI_GetAllEvts","GetMediaItemTakeInfo_Value","GetMediaItemInfo_Value",
                     "GetSetMediaItemTakeInfo_String"}) do
  local getter=proxy[key]
  proxy[key]=function(...)
    if failRead then
      failRead=false
      local f=assert(io.open(dir.."owner.readfail","wb"))
      f:write(key)
      f:close()
      error("injected read failure after acknowledged write")
    end
    return getter(...)
  end
end
return proxy
