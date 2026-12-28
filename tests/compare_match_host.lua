-- C1 only. This fixed fixture runs from a fresh profile after its parent verifies ownership.
local host = reaper
local root = [=[@ROOT@/]=]
local profile = root.."Profile/"
local function path(s) return s:gsub("\\","/") end
local function send(name, text)
  local f=assert(io.open(profile..name..".tmp","wb"))
  f:write(text)
  f:close()
  assert(os.rename(profile..name..".tmp",profile..name))
end
local lines={}
local function report(...) lines[#lines+1]=table.concat({...}," ") end
local function exercise(proj)
  local reaper=setmetatable({}, {__index=host})
  local calls={}
  function reaper.MarineDeck_CompareLevel(file,start,ms)
    if #calls==0 then
      local a,b=host.GetSet_LoopTimeRange2(proj,false,true,0,0,false)
      report("range",host.GetProjectStateChangeCount(proj),a,b,host.GetSetRepeatEx(proj,-1))
    end
    calls[#calls+1]=start
    calls[#calls+1]=ms
    return host.MarineDeck_CompareLevel(file,start,ms)
  end
  local min,max,floor,abs=math.min,math.max,math.floor,math.abs
  local log,LN10=math.log,math.log(10)
  local function clamp(x,a,b) return min(b,max(a,x)) end
  local canvas,work={},{proj=proj,page="FILES"}
  work.readModel=(function()
@read_model@
  end)()
  work.sampleSync=(function()
@sample_sync@
  end)()
@workflow@
@samples@
@compare@
  function work:metaFor() return {bpm=120} end
  function work:rememberSample() end
  function work:routeWriteBlocked(tr) return self.readModel.routeWriteBlocked(tr) end
  function work:refreshPeaks() end -- no UI refresh queue in this headless fixture
  local r=host
  local item=r.GetSelectedMediaItem(proj,0)
  assert(item and r.CountSelectedMediaItems(proj)==1,"selected item")
  local take=r.GetActiveTake(item)
  local src=r.GetMediaItemTake_Source(take)
  -- Exercise browsing with a warm thumbnail cache in this disposable
  -- fixture. TRANS reads native-rate frames independently of these peaks.
  for _,file in ipairs({"A.wav","trans.wav"}) do
    local s=assert(r.PCM_Source_CreateFromFile(root..file))
    if r.PCM_Source_BuildPeaks(s,0)~=0 then
      while r.PCM_Source_BuildPeaks(s,1)~=0 do coroutine.yield() end
      r.PCM_Source_BuildPeaks(s,2)
    end
    r.PCM_Source_Destroy(s)
  end
  local track,neighbor=r.GetTrack(proj,0),r.GetTrack(proj,1)
  assert(path(r.GetMediaSourceFileName(src))==root.."A.wav","source")
  assert(r.TrackFX_GetCount(track)==0 and r.TakeFX_GetCount(take)==0)
  for _,k in ipairs({"D_FADEINLEN","D_FADEOUTLEN","B_LOOPSRC"}) do
    assert(r.GetMediaItemInfo_Value(item,k)==0,k)
  end
  local function snapshot()
    local a,b,on=work:range()
    local x,y=r.GetSet_LoopTimeRange2(proj,false,false,0,0,false)
    return table.concat({a,b,on,x,y,r.GetMediaItemInfo_Value(item,"D_VOL"),
      r.GetMediaItemTakeInfo_Value(take,"D_VOL"),r.GetMediaTrackInfo_Value(track,"D_VOL"),
      r.GetMediaTrackInfo_Value(neighbor,"D_VOL"),r.CountTrackMediaItems(neighbor),
      r.Undo_CanUndo2(proj) or "-",r.Undo_CanRedo2(proj) or "-"},"|")
  end
  local function play(loopSeconds)
    r.SetEditCurPos2(proj,2,false,false)
    r.OnPlayButtonEx(proj)
    local peak,first,last,wrap,tail=0,nil,nil,false,0
    local untilTime=r.time_precise()+loopSeconds+4
    repeat
      coroutine.yield()
      assert(r.time_precise()<untilTime and work:checkMix(),"transport")
      local pos=r.GetPlayPositionEx(proj)-2
      if pos>=0 then
        first=first or pos
        if last and pos<last-.5 then wrap=true end
        if pos>.10 and pos<.8 then peak=max(peak,r.Track_GetPeakInfo(track,0)) end
        if pos>4 and pos<4.8 then tail=max(tail,r.Track_GetPeakInfo(track,0)) end
        last=pos
        assert(pos<=loopSeconds+.05,"past item")
      end
    until wrap
    r.OnStopButtonEx(proj)
    assert(peak>0 and first<.20,"missing peak")
    report("transport",loopSeconds,"first",first,"wrapTo",last,"peak",peak,"tail",tail)
    if loopSeconds==5 then
      if work.compare.token then assert(tail<peak*.01,"B tail")
      else assert(tail>peak*.99,"A tail") end
    end
    return peak
  end
  local function finishTransient()
    local deadline=r.time_precise()+10
    while work.compare and work.compare.transientJob do
      assert(r.time_precise()<deadline,"TRANS scan timed out")
      coroutine.yield()
      coroutine.yield(function() work:checkMix() end)
    end
  end
@RESIZE@
  r.GetSet_LoopTimeRange2(proj,true,true,.25,.75,false)
  r.GetSetRepeatEx(proj,0)
  for _,c in ipairs({@CASES@}) do
    local key,len,rate,offset,name,mode=table.unpack(c)
    r.SetMediaItemInfo_Value(item,"D_LENGTH",len)
    r.SetMediaItemTakeInfo_Value(take,"D_PLAYRATE",rate)
    r.SetMediaItemTakeInfo_Value(take,"D_STARTOFFS",offset)
    r.UpdateItemInProject(item)
    assert(r.GetMediaItemInfo_Value(item,"D_LENGTH")==len)
    assert(r.GetMediaItemTakeInfo_Value(take,"D_PLAYRATE")==rate)
    assert(r.GetMediaItemTakeInfo_Value(take,"D_STARTOFFS")==offset)
    local before=snapshot()
    calls={}
    work:stopSample(true)
    coroutine.yield(function() work:startMix() end)
    local m=assert(work.compare,work.msg)
    assert(m.match.on and m.match.available,"default MATCH")
    local a,b,on=work:range()
    assert(a==2 and b==2+len and on==1,"loop")
    local live=key=="one" or key=="five"
    local aPeak=live and play(len)
    if mode~="keep" then work:setCompareMode(mode) end
    coroutine.yield(function() work:auditionMix({path=root..name..".wav",name=name..".wav"}) end)
    finishTransient()
    assert(m.token and m.plan.mode==mode,key.." "..tostring(work.msg))
    report("geometry",key,r.GetProjectStateChangeCount(proj),a,b,on,rate,m.plan.takeRate,offset,m.plan.offset)
    local mm=m.match
    assert(#calls==4,"level count")
    local change=live and 20*math.log(play(len)/aPeak,10) or "nan"
    report(key,table.concat(calls," "),mm.originalDb,mm.candidateDb==-math.huge and "-inf" or mm.candidateDb,mm.gainDb,
        mm.appliedDb,mm.windowMs,change)
    if key=="sync" then
      -- A is selected. Changing the plan must update the suggestion,
      -- not the gain. Only B's new 500 ms window needs decoding.
      assert(work:originalMix())
      work:setCompareMode("keep")
      assert(mm.appliedDb==0 and mm.gainDb==0 and #calls==6 and calls[6]==500)
      work:setCompareMode("sync")
      assert(mm.appliedDb==0 and mm.gainDb==2.22 and #calls==6)
      work:auditionMix(m.candidate)
      assert(mm.appliedDb==2.22 and #calls==6)
      report("cache","SYNC -> A -> KEEP -> SYNC -> B: 3 total native reads")
    end
    if key=="five" then work.page="MIX"; work:checkMix(); work.page="FILES"
    else work:cancelMix() end
    assert(not work.compare and r.GetMediaItemTake_Source(take)==src,"restore")
    assert(snapshot()==before,key.." changed "..before.." to "..snapshot())
  end
  report("restored","source, volumes, neighbor, time selection, loop, repeat, undo/redo")
  -- Verify the boundary between a loud temporary trim and an explicit KEEP.
  -- A rejected start must not disturb the previous undo state.
  r.SetMediaItemInfo_Value(item,"C_LOCK",1)
  local locked=snapshot()
  work:startMix()
  assert(work.msg=="ITEM LOCKED" and not work.compare and snapshot()==locked)
  assert(r.GetMediaItemTake_Source(take)==src)
  r.Undo_BeginBlock2(proj)
  r.SetMediaItemInfo_Value(item,"C_LOCK",0)
  r.SetMediaTrackInfo_Value(neighbor,"D_VOL",.75)
  r.Undo_EndBlock2(proj,"C1 manual neighbor",-1)
  local function verify(file,undo)
    local t=r.GetActiveTake(r.GetTrackMediaItem(r.GetTrack(proj,0),0))
    assert(path(r.GetMediaSourceFileName(r.GetMediaItemTake_Source(t)))==root..file,file)
    assert(r.GetMediaItemTakeInfo_Value(t,"D_VOL")==1)
    assert(r.GetMediaTrackInfo_Value(r.GetTrack(proj,0),"D_VOL")==1)
    assert(r.GetMediaTrackInfo_Value(r.GetTrack(proj,1),"D_VOL")==.75)
    assert(r.Undo_CanUndo2(proj)==undo,tostring(r.Undo_CanUndo2(proj)))
    local a,b,on=work:range()
    assert(a==.25 and b==.75 and on==0)
  end
  verify("A.wav","C1 manual neighbor")
  coroutine.yield(function()
    work:startMix()
    work:auditionMix({path=root.."quiet.wav",name="quiet.wav"})
    assert(work.compare.match.appliedDb==12)
    work:applyMix()
  end)
  assert(work.msg=="SAMPLE REPLACED",work.msg)
  verify("quiet.wav","MARINE: Replace selected sample")
  assert(r.Undo_DoUndo2(proj)~=0)
  verify("A.wav","C1 manual neighbor")
  report("KEEP","locked rejection clean, +12 dB trim absent, one undo restores A, neighbor 0.75 retained")
end

local bound
local job=coroutine.create(function()
  assert(path(host.GetResourcePath()).."/"==profile and path(host.get_ini_file())==profile.."reaper.ini")
  local project,rpp
  repeat
    coroutine.yield()
    project,rpp=host.EnumProjects(-1,"")
  until path(rpp)==root.."lab.rpp"
  local hwnd=tostring(host.GetMainHwnd())
  send("ready",table.concat({hwnd,host.GetAppVersion(),host.GetResourcePath(),host.get_ini_file(),rpp},"\n"))
  repeat coroutine.yield() until host.file_exists(profile.."go")
  local current,file=host.EnumProjects(-1,"")
  assert(current==project and file==rpp,"lost binding before start")
  bound=project
  exercise(project)
end)
local function step()
  if bound and host.EnumProjects(-1,"")~=bound then return send("done","ERROR lost binding") end
  local ok,err=coroutine.resume(job)
  -- Like the real panel, call the host's array-based peak reader from the main Lua state.
  while ok and type(err)=="function" do
    ok,err=pcall(err)
    if ok then ok,err=coroutine.resume(job) end
  end
  if not ok then report("ERROR",tostring(err)) end
  if coroutine.status(job)=="dead" then send("done",table.concat(lines,"\n"))
  else host.defer(step) end
end
host.defer(step)
