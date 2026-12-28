-- Host time map, half-open clip intervals, negative controls and existing protections.
do
  local cases={
    {"flat",2,0,true,{}},
    {"return",2,0,false,{{2.5,100},{3.3,150}}},
    {"extended",2,0,false,{{4.5,100}}},
    {"only_original",4,0,false,{{5.5,100}}},
    {"offset_excludes",2,.25,true,{{5.1,100}}},
    {"offset_includes",2,.25,false,{{4.99995,100}}},
    {"boundary",2,.25,true,{{5,100}}},
    {"outside",2,.25,true,{{5.00005,100}}},
    {"same_bpm",2,0,true,{{2.5,150},{3,150}}},
    {"ramp",2,0,false,{{2.25,150,true},{2.75,100,true},{3.25,150}}},
    {"ramp_across",2,0,false,{{1.75,150,true},{5.75,130}}},
    {"ramp_after",2,.25,true,{{5,150,true},{6,130}}},
    {"ramp_tail",2,.25,false,{{4.8,150,true},{6,130}}},
    {"new_start",2,0,true,{{2,120}}},
  }
  local function clearMap()
    for i=r.CountTempoTimeSigMarkers(proj)-1,0,-1 do assert(r.DeleteTempoTimeSigMarker(proj,i)) end
    r.SetCurrentBPM(proj,150,false)
  end
  local function choose()
    work:stopSample(true)
    work:startMix()
    work:auditionMix({path=root.."tone.wav",name="tone.wav"})
  end
  for _,c in ipairs(cases) do
    local id,len,offset,allow,points=table.unpack(c)
    r.Undo_BeginBlock2(proj)
    r.SetMediaItemInfo_Value(item,"C_BEATATTACHMODE",0)
    clearMap()
    for _,pt in ipairs(points) do
      assert(r.SetTempoTimeSigMarker(proj,-1,pt[1],-1,-1,pt[2],0,0,pt[3] or false),id)
    end
    r.UpdateTimeline()
    r.SetMediaItemInfo_Value(item,"D_POSITION",2)
    r.SetMediaItemInfo_Value(item,"D_LENGTH",len)
    r.SetMediaItemTakeInfo_Value(take,"D_STARTOFFS",offset)
    r.UpdateItemInProject(item)
    r.Undo_EndBlock2(proj,"B2 marker "..id,-1)
    coroutine.yield()
    for i=0,r.CountTempoTimeSigMarkers(proj)-1 do
      local ok,t,_,_,bpm,_,_,ramp=r.GetTempoTimeSigMarker(proj,i)
      assert(ok)
      report("marker",id,i,t,bpm,tostring(ramp))
    end
    local f,s,l,u=fields(id,"before")
    coroutine.yield(choose)
    local m=assert(work.compare)
    assert(m.token and m.mode=="keep" and m.plan.ok)
    local token=m.token
    work:setCompareMode("sync")
    local p=m.plan
    report("decision",id,allow and "sync" or "keep",m.mode,p.length,p.takeRate,
           (tostring(work.msg):gsub(" ","_")),work:tempoAt(2),work:tempoAt(2+len-.0001))
    local ok=m.token==token and ((allow and m.mode=="sync" and p.ok) or
      (not allow and m.mode=="keep" and work.msg=="TEMPO CHANGE"))
    work:cancelMix()
    local fa,sa,la,ua=fields(id,"cancel")
    assert(f==fa and s==sa and l==la and u==ua and r.GetMediaItemTake_Source(take)==src)
    report("verdict",id,ok and "OK" or "FAIL")
  end
  clearMap()
  for _,key in ipairs({"locked","stretch","track","global","record"}) do
    if key=="locked" then r.SetMediaItemInfo_Value(item,"C_LOCK",1)
    elseif key=="stretch" then assert(r.SetTakeStretchMarker(take,-1,.3)>=0)
    elseif key=="track" then r.SetTrackAutomationMode(track,3)
    elseif key=="global" then r.SetGlobalAutomationOverride(3)
    elseif key=="record" then
      assert(r.GetMediaTrackInfo_Value(track,"I_RECARM")==0)
      for k,v in pairs({I_RECINPUT=-1,I_RECMODE=2,I_RECMON=0,I_RECARM=1}) do
        assert(r.SetMediaTrackInfo_Value(neighbor,k,v) and r.GetMediaTrackInfo_Value(neighbor,k)==v)
      end
      r.CSurf_OnRecord()
      local timeout=r.time_precise()+3
      repeat coroutine.yield(); assert(r.time_precise()<timeout) until (r.GetPlayState()&4)~=0
    end
    local f,s,l,u=fields(key,"before")
    coroutine.yield(function() work:startMix() end)
    local fa,sa,la,ua=fields(key,"reject")
    local want=({locked="ITEM LOCKED",stretch="STRETCHED TAKE",record="RECORDING"})[key] or "AUTOMATION WRITE"
    report("protect",key,r.GetPlayState(),r.GetTakeNumStretchMarkers(take),r.GetMediaItemInfo_Value(item,"C_LOCK"),
      r.GetTrackAutomationMode(track),r.GetGlobalAutomationOverride(),work.msg)
    assert(not work.compare and f==fa and s==sa and l==la and u==ua and work.msg==want)
    if key=="record" then
      r.OnStopButtonEx(proj)
      r.SetMediaTrackInfo_Value(neighbor,"I_RECARM",0)
      assert(r.CountMediaItems(proj)==2)
    end
    r.SetMediaItemInfo_Value(item,"C_LOCK",0)
    r.DeleteTakeStretchMarkers(take,0,r.GetTakeNumStretchMarkers(take))
    r.SetTrackAutomationMode(track,0)
    r.SetGlobalAutomationOverride(-1)
    report("verdict",key,"OK")
  end
  return
end
