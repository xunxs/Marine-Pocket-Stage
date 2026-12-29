-- Disposable test copy only. Count actual insertions in the retained order
-- separately from parallel reads (now needed on streamed nodes too).
local real=reaper
local reaper=setmetatable({},{__index=real})
do
  local c={nodes=0,indexed=0,parallel=0,fx_counts=0,tracks=0,master=0,ident=0,values=0,names=0,
           native_names=0,routes=0,peers=0,chunks=0,chunk_bytes=0,media=0,io_sizes=0,pins=0}
  local order,counts,rootReads,last={},{},{}
  local function counter(fn,key)
    reaper[fn]=function(...)
      c[key]=c[key]+1
      return real[fn](...)
    end
  end
  counter("GetTrack","tracks")
  counter("GetMasterTrack","master")
  c.source_guards=0
  function reaper.GetExtState(section,key)
    if section=="MarinePocketStage" and key:match("^tempV1:") then c.source_guards=c.source_guards+1 end
    return real.GetExtState(section,key)
  end
  counter("GetTrackMediaItem","media")
  counter("TrackFX_GetParamName","names")
  counter("TrackFX_GetParamNormalized","values")
  counter("TrackFX_GetIOSize","io_sizes")
  counter("TrackFX_GetPinMappings","pins")
  function reaper.TrackFX_GetCount(t)
    c.fx_counts=c.fx_counts+1
    if t~=last then
      last=t
      order[#order+1]=math.floor(real.GetMediaTrackInfo_Value(t,"IP_TRACKNUMBER"))
      counts[#order],rootReads[#order]=0,0
    end
    rootReads[#order]=rootReads[#order]+1
    return real.TrackFX_GetCount(t)
  end
  function reaper.TrackFX_GetFXName(...)
    c.nodes=c.nodes+1
    counts[#order]=counts[#order]+1
    return real.TrackFX_GetFXName(...)
  end
  function reaper.A3_indexed() c.indexed=c.indexed+1 end
  function reaper.TrackFX_GetNamedConfigParm(t,i,k)
    if k=="fx_ident" then c.ident=c.ident+1 end
    if k=="parallel" then c.parallel=c.parallel+1 end
    return real.TrackFX_GetNamedConfigParm(t,i,k)
  end
  if real.MarineRead_ParamPage then
    function reaper.MarineRead_ParamPage(t,i,n,...)
      local total,page=real.MarineRead_ParamPage(t,i,n,...)
      if total>=0 then c.native_names=c.native_names+n end
      return total,page
    end
  end
  -- A complete route() reads B_MUTE then I_MIDIFLAGS. The uncharged
  -- sendValues() witness reads B_MUTE then D_PAN on either endpoint.
  local pending
  c.mute_reads,c.identity_reads=0,0
  function reaper.GetTrackSendInfo_Value(t,cat,i,k)
    if pending then
      assert(t==pending[1] and cat==pending[2] and i==pending[3],"unexpected send row")
      if k=="I_MIDIFLAGS" then c.routes=c.routes+1
      elseif k=="D_PAN" then c.identity_reads=c.identity_reads+1
      else error("unexpected read after B_MUTE: "..k) end
      pending=nil
    end
    if k=="B_MUTE" then
      c.mute_reads=c.mute_reads+1
      pending={t,cat,i}
    end
    if k=="P_DESTTRACK" or k=="P_SRCTRACK" then c.peers=c.peers+1 end
    return real.GetTrackSendInfo_Value(t,cat,i,k)
  end
  function reaper.GetTrackStateChunk(...)
    local ok,chunk=real.GetTrackStateChunk(...)
    c.chunks=c.chunks+1
    c.chunk_bytes=c.chunk_bytes+#chunk
    return ok,chunk
  end
  local start=real.time_precise()
  function reaper.MarineRead_Reply(value)
    c.action_us=math.floor(1e6*(real.time_precise()-start)+.5)
    assert(not pending and c.mute_reads==c.routes+c.identity_reads,"unclassified send reads")
    c.reply_bytes=#value
    local data={}
    for k,v in pairs(c) do data[#data+1]=string.format('"%s":%d',k,v) end
    data[#data+1]='"order":['..table.concat(order,",")..']'
    data[#data+1]='"counts":['..table.concat(counts,",")..']'
    data[#data+1]='"root_reads":['..table.concat(rootReads,",")..']'
    local line="{"..table.concat(data,",").."}"
    if A3_capture then A3_capture(line)
    else
      local root=real.GetResourcePath():gsub("\\","/")
      assert(root:match("/build/MCP%-qa%-[^/]+/Profile$"))
      local f=assert(io.open(root.."/a3.metrics","wb"))
      assert(f:write(line) and f:close())
    end
    return real.MarineRead_Reply(value)
  end
end
