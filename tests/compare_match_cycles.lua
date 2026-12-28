-- In one comparison move the transport range between source passes. A and
-- B may wrap at different times. Log both full laps, including actual silence.
do
  local trim
  local function levelText(db)
    return db==-math.huge and "-inf" or tostring(db)
  end
  function reaper.MarineDeck_CompareTrim(token,centi)
    local v=host.MarineDeck_CompareTrim(token,centi)
    trim=v/100
    return v
  end
  local function laps(key,start,len)
    r.SetEditCurPos2(proj,start,false,false)
    r.OnPlayButtonEx(proj)
    local last,early,late,n=nil,nil,nil,0
    local limit=r.time_precise()+2*len+4
    while true do
      coroutine.yield()
      assert(work:checkMix() and r.time_precise()<limit,key)
      local t=r.GetPlayPositionEx(proj)-start
      if t>=0 then
        if last and t<last-.4 then
          assert(abs(last-len)<.12 and t<.12 and early and late,key)
          n=n+1
          report("lap",key,n,start+last,start+t,early,late)
          if n==2 then break end
          early,late=nil,nil
        end
        local peak=r.Track_GetPeakInfo(track,0)
        if t>len*.22 and t<len*.37 then early=max(early or 0,peak) end
        if t>len*.66 and t<len*.81 then late=max(late or 0,peak) end
        last=t
      end
    end
    r.OnStopButtonEx(proj)
    return early,late
  end
  local function session(file,span,rate,offset,tests)
    r.GetSet_LoopTimeRange2(proj,true,true,.33,.78,false)
    r.GetSetRepeatEx(proj,0)
    r.SetMediaItemInfo_Value(item,"B_LOOPSRC",1)
    r.SetMediaItemInfo_Value(item,"D_LENGTH",span)
    r.SetMediaItemTakeInfo_Value(take,"D_PLAYRATE",rate)
    r.SetMediaItemTakeInfo_Value(take,"D_STARTOFFS",offset)
    r.SetMediaItemTakeInfo_Value(take,"B_PPITCH",0)
    r.UpdateItemInProject(item)
    calls={}
    coroutine.yield(function() work:stopSample(true);work:startMix() end)
    local m=assert(work.compare)
    for i,test in ipairs(tests) do
      local key,start,len,change=table.unpack(test)
      local count=#calls
      coroutine.yield(function() work:auditionMix({path=root..file..".wav",name=file..".wav"}) end)
      assert(m.token and m.match.on and m.mode=="keep")
      if i==1 then
        report("initial",file,table.concat(calls,","))
      else
        assert(#calls==count,"redecoded on A/B switch")
      end
      count=#calls
      if change then
        local rev=r.GetProjectStateChangeCount(proj)
        r.Undo_BeginBlock2(proj)
        assert(r.SetMediaItemInfo_Value(item,"B_LOOPSRC",change))
        r.UpdateItemInProject(item)
        r.UpdateArrange()
        r.Undo_EndBlock2(proj,"C1 source loop "..change,-1)
        coroutine.yield()
        assert(r.GetProjectStateChangeCount(proj)~=rev)
      else
        r.GetSet_LoopTimeRange2(proj,true,true,start,start+len,false)
        coroutine.yield()
      end
      assert(work:checkMix() and m.match.on and m.token)
      local x,y,on=work:range()
      assert(abs(x-start)<1e-7 and abs(y-start-len)<1e-7 and on==1)
      local loop=r.GetMediaItemInfo_Value(item,"B_LOOPSRC")
      assert(loop==(change or 1) and r.GetMediaItemInfo_Value(item,"D_LENGTH")==span)
      assert(r.GetMediaItemTakeInfo_Value(take,"D_PLAYRATE")==rate)
      assert(abs(r.GetMediaItemTakeInfo_Value(take,"D_STARTOFFS")-offset)<1e-9)
      local mm=m.match
      assert(mm.appliedDb==trim and mm.windowMs==mm.usedMs)
      report("cycle",key,r.GetProjectStateChangeCount(proj),span,rate,offset,loop,x,y,
        (mm.state:gsub(" ","_")),mm.windowMs,mm.startMs,mm.candidateStartMs,
        levelText(mm.originalDb),levelText(mm.candidateDb),tostring(mm.gainDb),mm.appliedDb,trim,
        #calls/2,#calls==count and "-" or table.concat(calls,",",count+1))
      local reads,g=#calls,trim
      local p,q=laps(key.."-on",x,len)
      work:toggleMatch()
      assert(trim==0)
      local u,v=laps(key.."-off",x,len)
      work:toggleMatch()
      assert(trim==g and m.match.on)
      assert(work:originalMix() and r.GetMediaItemTake_Source(take)==src)
      local a,b=laps(key.."-A",x,len)
      assert(#calls==reads,"extra decode")
      report("peaks",key,p,q,u,v,a,b)
    end
    local edited=snapshot()
    work:cancelMix()
    assert(not work.compare and snapshot()==edited and r.GetMediaItemTake_Source(take)==src)
    assert(r.GetMediaItemInfo_Value(item,"D_LENGTH")==span and r.GetMediaItemInfo_Value(item,"B_LOOPSRC")==1)
    assert(r.GetMediaItemInfo_Value(item,"D_VOL")==1 and r.GetMediaItemTakeInfo_Value(take,"D_VOL")==1)
    assert(r.GetMediaTrackInfo_Value(track,"D_VOL")==1 and r.GetMediaTrackInfo_Value(neighbor,"D_VOL")==1)
    report("restored",file,snapshot())
  end
  session("half",6,1,0,{{"first",2.4,1},{"second",5.4,1},{"disabled",5.4,1,0},{"resumed",5.4,1,1}})
  assert(r.Undo_CanUndo2(proj)=="C1 source loop 1")
  session("zones",5.2,1.25,.12,{{"early",2.4,.8},{"late",3.2,.8},{"secondFast",4.8,.8},{"secondHot",5.6,.8}})
  session("other",7,1,0,{{"different",5.2,.7},{"cross",5.6,.8},{"third",6.2,.7},{"edge",8,.8}})
  session("gap",6,1,0,{{"silent",5.4,1}})
  return
end
