-- Used only by mcp_fixture.lua in a fresh no-fixture lab. No code supplied
-- by the client; the commands below prepare and independently audit the lab.
local r=reaper
local root=r.GetResourcePath():gsub("\\","/")
assert(root:match("/build/MCP%-qa%-[^/]+/Profile$"))
local function track(i) return i==0 and r.GetMasterTrack(0) or assert(r.GetTrack(0,i-1)) end
local function cfg(t,i,k)
  local ok,v=r.TrackFX_GetNamedConfigParm(t,i,k)
  if ok then return v end
  return nil
end
local function set(t,i,k,v) assert(r.TrackFX_SetNamedConfigParm(t,i,k,v)) end
local function name(t) return select(2,r.GetSetMediaTrackInfo_String(t,"P_NAME","",false)) end
local voice,bus,via,remote,inner,baseline
local function inventory()
  local count,total,containers,trim,params,offline,bytes,edges=0,0,0,0,0,0,0,0
  local actual,counts={},{}
  local function keep(v) actual[#actual+1]=assert(v) end
  local function visit(t,i)
    count,total=count+1,total+1
    keep(r.TrackFX_GetFXGUID(t,i))
    keep(tostring(r.TrackFX_GetEnabled(t,i)))
    if r.TrackFX_GetOffline(t,i) then offline=offline+1 end
    params=params+r.TrackFX_GetNumParams(t,i)
    local n=tonumber(cfg(t,i,"container_count"))
    if n then
      containers=containers+1
      for j=0,n-1 do visit(t,assert(tonumber(cfg(t,i,"container_item."..j)))) end
    elseif (cfg(t,i,"fx_ident") or ""):find("RackOutput_v1.jsfx",1,true) then
      trim=trim+1
    end
  end
  for j=0,r.CountTracks(0) do
    local t=track(j)
    count=0
    keep(r.GetTrackGUID(t))
    for i=0,r.TrackFX_GetCount(t)-1 do visit(t,i) end
    counts[#counts+1]=count
    local ok,chunk=r.GetTrackStateChunk(t,"",false)
    assert(ok and #chunk>0)
    bytes=bytes+#chunk
    keep(chunk)
    edges=edges+r.GetTrackNumSends(t,0)
  end
  local parent=r.GetParentTrack(voice)
  local u=r.Undo_CanUndo2(0) or "-"
  local redo=r.Undo_CanRedo2(0) or "-"
  keep(u);keep(redo)
  local value=string.format("%.17g",r.TrackFX_GetParamNormalized(voice,0,0))
  local facts=table.concat({total,containers,trim,params,offline,bytes,edges,parent==bus and 1 or 0,
    r.GetProjectStateChangeCount(0),r.IsProjectDirty(0),r.GetPlayState(),
    r.TrackFX_GetNumParams(voice,0),value,r.TrackFX_GetFXGUID(voice,0),
    table.concat(counts,","),r.GetTrackGUID(voice),r.GetTrackGUID(remote),
    r.GetMediaTrackInfo_Value(voice,"D_VOL"),r.GetMediaTrackInfo_Value(remote,"D_VOL"),
    r.GetTrackNumSends(bus,-1),u,redo},"|")
  keep(facts)
  return facts,actual
end
local function send(src,dst,ch)
  local i=r.CreateTrackSend(src,dst)
  assert(i>=0)
  for k,v in pairs({I_SRCCHAN=0,I_DSTCHAN=ch,I_SENDMODE=0,I_MIDIFLAGS=31,D_VOL=1,B_MUTE=0}) do
    assert(r.SetTrackSendInfo_Value(src,0,i,k,v))
    assert(r.GetTrackSendInfo_Value(src,0,i,k)==v)
  end
  assert(r.GetTrackSendInfo_Value(src,0,i,"P_DESTTRACK")==dst)
end
local function setup(cmd)
  if cmd=="start" then
    assert(not voice)
    bus,voice,via,remote=track(1),track(2),track(3),track(8)
    assert(name(voice)=="Voice" and name(remote)=="Remote" and name(bus)=="Bus")
    assert(r.CountTrackMediaItems(voice)==1 and r.GetProjectLength(0)==4)
    assert(r.TrackFX_AddByName(voice,"ReaComp",false,-1)==0)
  elseif cmd=="rack" then
    assert(r.TrackFX_AddByName(voice,"Container",false,-1)==1)
    local lane=0x2000000+2+3
    assert(r.TrackFX_AddByName(voice,"Container",false,-1000-lane)>=0)
    inner=tonumber(cfg(voice,1,"container_item.0"))
    assert(inner==lane)
    set(voice,1,"renamed_name","MPS Rack - A")
    set(voice,inner,"renamed_name","MPS Chain - B")
    assert(r.TrackFX_AddByName(voice,"JS: MarinePocketStage/RackOutput_v1.jsfx",false,-1000-inner-6)>=0)
  elseif cmd:match("^grow [%d,]+$") then
    local added=0
    for index in cmd:gmatch("%d+") do
      local t=track(tonumber(index))
      added=added+1
      assert(added<=24)
      local where=-1
      if inner then
        assert(t==voice)
        -- Insert before the trim. Ask the host for the last slot every time.
        where=-1000-inner-6*tonumber(cfg(voice,inner,"container_count"))
      end
      assert(r.TrackFX_AddByName(t,"JS: utility/volume_pan",false,where)>=0)
    end
  elseif cmd=="reverse" then
    r.SetOnlyTrackSelected(remote)
    assert(r.ReorderSelectedTracks(0,0) and track(1)==remote and track(3)==voice)
  elseif cmd=="restore" then
    r.SetOnlyTrackSelected(remote)
    assert(r.ReorderSelectedTracks(8,0) and track(8)==remote and track(2)==voice)
  elseif cmd=="offline" or cmd=="online" then
    r.TrackFX_SetOffline(remote,0,cmd=="offline")
    assert(r.TrackFX_GetOffline(remote,0)==(cmd=="offline"))
  elseif cmd:match("^alias ") then
    local kind,first,last=cmd:match("^alias (%a+) (%d+) (%d+)$")
    local text=assert(({plain="a",escape='"',clear=""})[kind]):rep(90)
    for i=tonumber(first),tonumber(last) do
      set(voice,i,"renamed_name",text)
      assert((cfg(voice,i,"renamed_name") or "")==text)
    end
  elseif cmd:match("^send %d+$") then
    local n=tonumber(cmd:match("%d+$"))
    assert(n<=24)
    for i=1,n do send(voice,bus,0) end
  elseif cmd:match("^route ") then
    for _,t in ipairs({voice,via,remote}) do
      for i=r.GetTrackNumSends(t,0)-1,0,-1 do assert(r.RemoveTrackSend(t,0,i)) end
    end
    local kind=cmd:sub(7)
    local folder=kind=="parent"
    assert(r.SetMediaTrackInfo_Value(bus,"I_FOLDERDEPTH",folder and 1 or 0))
    assert(r.SetMediaTrackInfo_Value(voice,"I_FOLDERDEPTH",folder and -1 or 0))
    r.TrackList_AdjustWindows(false)
    if kind=="direct" then send(voice,bus,0)
    elseif kind=="indirect" then send(voice,via,0);send(via,bus,0)
    elseif kind=="sidechain" then send(voice,bus,0);send(remote,via,0);send(via,bus,2)
    else assert(folder or kind=="none") end
  else error("Unknown fixture command") end
end
return function(cmd)
  local _,file=r.EnumProjects(-1,"")
  assert(file:gsub("\\","/")==root:gsub("/Profile$","/lab.rpp") and r.GetPlayState()==0)
  if cmd=="paths" then
    return table.concat({root,r.get_ini_file(),file,tostring(r.GetMainHwnd()),r.GetAppVersion()},"|")
  end
  if cmd=="snapshot" then
    local facts
    facts,baseline=inventory()
    return facts
  elseif cmd=="same" then
    local _,now=inventory()
    assert(#baseline==#now,"field count changed")
    for i,v in ipairs(now) do assert(v==baseline[i],"field changed "..i) end
    return "same"
  end
  local start=r.time_precise()
  r.PreventUIRefresh(1)
  r.Undo_BeginBlock2(0)
  local ok,err=pcall(setup,cmd)
  r.Undo_EndBlock2(0,"A3 fixture only",-1)
  r.PreventUIRefresh(-1)
  assert(ok,err)
  return string.format("%.3f",(r.time_precise()-start)*1000)
end
