-- No write API. Model only the bits of REAPER touched by the read Action.
local r={MarineRead_ParamPage=false,MarineDeck_CompareState=false,MarineRead_InMix=false}
function r.GetExtState(section,key)
  assert(section=="MarinePocketStage" and key:match("^tempV1:"))
  return ""
end
reaper=setmetatable(r,{__index=function(_,k) error("unexpected API "..k) end})
local project,tracks,master,voice,fault
local function guid(n) return string.format("{%032X}",n) end
local function node(t,i,n)
  local id=t.identity
  local fx={guid=guid(100000*id+i),fx_ident="A3",fx_name="A3",params=4,parallel=0}
  t.nodes[i]=fx
  if t==voice and i==0 then fx.params=n end
  return fx
end
function setup(per,voice_id,bus,via,remote,nested,route,sends,params,alias,problem)
  fault=problem
  project,tracks={},{}
  for i=0,#per-1 do
    local id=i
    if remote==1 and i>0 then id=i==1 and 8 or i-1 end
    local t={identity=id,guid=guid(200000000+id),IP_TRACKNUMBER=i>0 and i or -1,name="T"..id,
             I_NCHAN=4,D_VOL=1,B_MAINSEND=1,I_FXEN=1,nodes={},sends={},receives={},count=per[i+1]}
    if i==0 then master=t else tracks[i]=t end
    if i==voice_id then voice=t end
    for j=0,t.count-1 do
      local f=node(t,j,params)
      f.renamed_name=alias
    end
  end
  voice.name="Voice"
  tracks[bus].name="Bus"
  if nested then
    local a,b=voice.nodes[1],voice.nodes[2]
    a.renamed_name,b.renamed_name="MPS Rack - A","MPS Chain - B"
    a.container_count,a["container_item.0"]=1,2
    b.container_count=voice.count-3
    for j=0,b.container_count-1 do b["container_item."..j]=3+j end
    voice.nodes[voice.count-1].fx_ident="MarinePocketStage/RackOutput_v1.jsfx"
    voice.count=2
  end
  if problem=="offline" then tracks[remote].nodes[0].offline=true end
  if problem=="missing" then tracks[remote].nodes[0].fx_ident="" end
  local serial=0
  local function send(from,to,d)
    serial=serial+1
    local s={I_SRCCHAN=0,I_DSTCHAN=d or 0,I_SENDMODE=0,D_VOL=1,I_MIDIFLAGS=31,B_MUTE=0,
             P_DESTTRACK=to,P_SRCTRACK=from,D_PAN=0,D_PANLAW=-1,B_PHASE=0,B_MONO=0,I_AUTOMODE=-1,
             ["P_ENV:<VOLENV"]={id=2*serial},["P_ENV:<PANENV"]={id=2*serial+1}}
    from.sends[#from.sends+1]=s
    to.receives[#to.receives+1]=s
  end
  if route=="parent" then voice.parent=tracks[bus]
  elseif route=="indirect" then send(voice,tracks[via]);send(tracks[via],tracks[bus])
  elseif route=="sidechain" then send(voice,tracks[bus]);send(tracks[remote],tracks[via]);send(tracks[via],tracks[bus],2)
  else for i=1,sends do send(voice,tracks[bus]) end end
  for i=0,#tracks do
    local t=i==0 and master or tracks[i]
    t.chunk=("<TRACK\n"..t.name.."\n"..("FX\n"):rep(per[i+1])..("AUX\n"):rep(#t.sends)..">\n")
    if problem=="8MiB" or problem=="8MiB+1" then
      t.chunk=("a"):rep((8*1024*1024)//#per+(i==0 and ((8*1024*1024)%#per+(problem=="8MiB+1" and 1 or 0)) or 0))
    end
  end
  return voice.nodes[0].guid
end
function r.set_action_options(flags) assert(flags==3) end
function r.defer(f) f() end
function r.time_precise() return 0 end
function r.EnumProjects() return project,"D:/model/lab.rpp" end
function r.GetProjectStateChangeCount() return 1 end
function r.GetPlayState() return 0 end
function r.GetGlobalAutomationOverride() return -1 end
function r.CountTracks() return #tracks end
function r.GetTrack(_,i) return tracks[i+1] end
function r.GetMasterTrack() return master end
function r.GetTrackGUID(t) return t.guid end
function r.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function r.GetSetMediaTrackInfo_String(t,k,v,set) assert(k=="P_NAME" and not set);return true,t.name end
function r.GetParentTrack(t) return t.parent end
function r.GetTrackNumSends(t,cat)
  assert(cat==0 or cat==-1 or cat==1)
  return cat==0 and #t.sends or cat==-1 and #t.receives or 0
end
function r.GetTrackSendInfo_Value(t,cat,i,k)
  assert(cat==0 or cat==-1)
  -- Keep the visible mapping intact while one witness points to a different track.
  if fault=="wrong_source" and cat==0 and k=="P_SRCTRACK" then return master end
  if fault=="wrong_receive" and cat==-1 and k=="P_DESTTRACK" then return master end
  return assert((cat==0 and t.sends or t.receives)[i+1])[k]
end
function r.ValidatePtr2(p,t,kind)
  return p==project and t and ((kind=="MediaTrack*" and t.guid~=nil) or
    (kind=="TrackEnvelope*" and t.id~=nil))
end
function r.GetSetEnvelopeInfo_String(e,k,v,set)
  assert(k=="GUID" and v=="" and not set)
  return true,string.format("{A0000000-0011-4000-B000-%012X}",e.id)
end
function r.TrackFX_GetCount(t) return t.count end
function r.TrackFX_GetIOSize(t,i)
  local fx=t.nodes[i]
  return 2,fx.inputs or 2,fx.outputs or 2
end
function r.TrackFX_GetPinMappings(t,i,d,p)
  local fx=t.nodes[i]
  if fx.missing then return nil,nil end
  local lo=p<2 and 1<<p or 0
  if p==1 then
    if d==0 then return fx.rightIn or lo,fx.inHigh or 0 end
    return fx.rightOut or lo,fx.outHigh or 0
  end
  if p==0x1000001 then return fx.bankLow or 0,fx.bankHigh or 0 end
  return lo,0
end
function r.TrackFX_GetFXName(t,i) return true,t.nodes[i].fx_name end
function r.TrackFX_GetFXGUID(t,i) return t.nodes[i].guid end
function r.TrackFX_GetNamedConfigParm(t,i,k)
  local v=t.nodes[i][k]
  return v~=nil,v~=nil and tostring(v) or ""
end
function r.TrackFX_GetEnabled() return true end
function r.TrackFX_GetOffline(t,i) return t.nodes[i].offline or false end
function r.TrackFX_GetNumParams(t,i) return t.nodes[i].params end
function r.TrackFX_GetParamIdent(t,i,k) return true,"id"..k end
function r.TrackFX_GetParamFromIdent(t,i,s)
  return s==":bypass" and t.nodes[i].params-3 or tonumber(s:match("^id(%d+)$")) or -1
end
function r.TrackFX_GetParamName(t,i,k) return true,k==0 and "Target" or "Control "..k end
function r.TrackFX_GetParamNormalized() return .5 end
function r.TrackFX_FormatParamValueNormalized() return true,"0 dB" end
function r.TrackFX_GetParameterStepSizes() return false end
function r.GetFXEnvelope(t,i,k,create) assert(not create) end
function r.GetTrackEnvelopeByChunkName() end
function r.CountTrackMediaItems(t) return t==voice and 1 or 0 end
function r.GetTrackMediaItem(t,j) assert(t==voice and j==0);return voice end
function r.GetActiveTake(it) return it end
function r.TakeIsMIDI() return false end
function r.GetMediaItemTake_Source(it) return it end
function r.GetMediaSourceSampleRate() return 48000 end
function r.GetMediaSourceNumChannels() return 2 end
function r.CountTempoTimeSigMarkers() return 0 end
function r.TimeMap_GetTimeSigAtTime() return 4,4,120 end
function r.GetTrackStateChunk(t) return true,t.chunk end
function r.file_exists() return false end
function r.MarineRead_Claim() return request end
function r.MarineRead_Reply(s) assert(not reply);reply=s end
function A3_capture(s) assert(not metrics);metrics=s end
