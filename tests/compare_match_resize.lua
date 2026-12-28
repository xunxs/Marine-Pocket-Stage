-- Real changes inside one comparison. Keep reading the actual transport:
-- neither D_LENGTH nor the requested loop is evidence of a playback wrap.
do
  local trim
  function reaper.MarineDeck_CompareTrim(token,centi)
    local value=r.MarineDeck_CompareTrim(token,centi)
    trim=value/100
    return value
  end
  local function play(key,start,len,repeatOn,control)
    r.SetEditCurPos2(proj,start,false,false)
    r.OnPlayButtonEx(proj)
    local first,last,early,late=nil,nil,0,0
    -- The initial meter ramp can overlap the early band of a 0.5 s
    -- loop. Log the entire first pass and always measure the following
    -- pass at the same two fractions, with no stop or change of trim.
    local warm=repeatOn==1
    local deadline=r.time_precise()+2*len+4
    while true do
      coroutine.yield()
      assert(work:checkMix() and r.time_precise()<deadline,"transport timeout "..key)
      local pos=r.GetPlayPositionEx(proj)-start
      if pos>=0 then
        first=first or pos
        if last and pos<last-.4 then
          assert(repeatOn==1 and abs(last-len)<.12 and pos<.12,"wrong wrap "..key)
          if not warm then
            report("wrap",key,start+first,start+last,start+pos)
            break
          end
          assert(first<.2 and early>0 and late>0,"missing first pass "..key)
          report("firstPass",key,start+first,start+last,start+pos,early,late)
          first,early,late,warm=pos,0,0,false
        end
        if repeatOn==0 and pos>1.5 then
          report("linear",key,start+first,start+pos)
          break
        end
        local peak=r.Track_GetPeakInfo(track,0)
        -- Controls use only the voiced portion even when a loop includes silence.
        local fraction=pos/(control and .86 or len)
        if fraction>.24 and fraction<.37 then early=max(early,peak) end
        if fraction>.68 and fraction<.82 then late=max(late,peak) end
        last=pos
      end
    end
    r.OnStopButtonEx(proj)
    assert(first<.2 and early>0 and late>0,"missing stable samples "..key)
    report("peaks",key,early,late)
  end
  local function inspect(key,a,b,on,control)
    local m=assert(work.compare,key)
    assert(m.token and m.mode=="keep" and m.match.on and m.candidate.path==root.."extend.wav")
    local mm=m.match
    local x,y,z=work:range()
    assert(abs(x-a)<1e-7 and abs(y-b)<1e-7 and z==on,"loop overwritten "..key)
    assert(mm.appliedDb==trim and #calls>=4 and #calls%4==0)
    -- Both sides have the same rate here. After a loop shift, turning
    -- repeat off can reuse the original pair, not the last decoded pair.
    local i=#calls-3
    while i>0 and (calls[i]~=mm.startMs or calls[i+2]~=mm.candidateStartMs) do i=i-4 end
    assert(i>0,"no matching native calls")
    report("measure",key,r.GetProjectStateChangeCount(proj),r.GetMediaItemInfo_Value(item,"D_LENGTH"),
      r.GetMediaItemTakeInfo_Value(take,"D_PLAYRATE"),x,y,z,mm.windowMs,
      table.concat(calls," ",i,i+3),mm.originalDb,mm.candidateDb,mm.gainDb,mm.appliedDb,trim,#calls/2)
    local reads=#calls
    play(key,on==1 and x or 2,y-x,z,control)
    assert(#calls==reads and mm.appliedDb==trim,"unstable trial "..key)
  end
  local origX,origY
  local function start(rate,len)
    r.GetSet_LoopTimeRange2(proj,true,true,.33,.78,false)
    r.GetSetRepeatEx(proj,0)
    origX,origY=r.GetSet_LoopTimeRange2(proj,false,false,0,0,false)
    r.SetMediaItemInfo_Value(item,"D_LENGTH",len)
    r.SetMediaItemTakeInfo_Value(take,"D_PLAYRATE",rate)
    r.SetMediaItemTakeInfo_Value(take,"D_STARTOFFS",0)
    r.SetMediaItemTakeInfo_Value(take,"B_PPITCH",0)
    r.UpdateItemInProject(item)
    assert(r.GetMediaItemTakeInfo_Value(take,"D_STARTOFFS")==0)
    assert(r.GetMediaItemTakeInfo_Value(take,"B_PPITCH")==0)
    calls,trim={},nil
    coroutine.yield(function()
      work:stopSample(true)
      work:startMix()
      work:auditionMix({path=root.."extend.wav",name="extend.wav"})
    end)
    assert(#calls==4)
  end
  local function resize(len)
    local rev=r.GetProjectStateChangeCount(proj)
    local before=snapshot()
    r.Undo_BeginBlock2(proj)
    assert(r.SetMediaItemInfo_Value(item,"D_LENGTH",len))
    r.UpdateItemInProject(item)
    r.UpdateArrange()
    r.Undo_EndBlock2(proj,"G1_manual_resize",-1)
    coroutine.yield()
    local after=r.GetProjectStateChangeCount(proj)
    assert(rev~=after,"no project revision")
    report("revision",rev,after,before,snapshot())
    assert(work:checkMix())
  end
  local function restored(key,len,x,y,on)
    assert(not work.compare and r.GetMediaItemTake_Source(take)==src)
    assert(r.GetMediaItemInfo_Value(item,"D_LENGTH")==len)
    assert(r.GetMediaItemTakeInfo_Value(take,"D_VOL")==1 and r.GetMediaItemInfo_Value(item,"D_VOL")==1)
    assert(r.GetMediaTrackInfo_Value(track,"D_VOL")==1 and r.GetMediaTrackInfo_Value(neighbor,"D_VOL")==1)
    local u,v=r.GetSet_LoopTimeRange2(proj,false,false,0,0,false)
    local a,b,z=work:range()
    assert(a==x and b==y and on==z and u==origX and v==origY,"selection/loop "..key)
    assert(r.Undo_CanUndo2(proj)=="G1_manual_resize")
    report("restored",key,len,snapshot())
  end
  for _,rate in ipairs({1,.75,2}) do
    local len=1/rate
    local key="x"..rate
    start(rate,len)
    inspect(key.."-before",2,2+len,1)
    resize(4/rate)
    inspect(key.."-after",2,2+len,1)
    work:cancelMix()
    restored(key,4/rate,.33,.78,0)
  end
  -- Shorten within the same 2 s loop, then leave the page.
  start(1,2)
  inspect("long",2,4,1,true)
  resize(1)
  inspect("shorter",2,4,1,true)
  work.page="MIX"
  assert(not work:checkMix())
  work.page="FILES"
  restored("shorter",1,.33,.78,0)
  -- These user edits need not increment the project revision.
  start(1,2)
  report("userStart",r.GetProjectStateChangeCount(proj),snapshot())
  r.GetSet_LoopTimeRange2(proj,true,true,2.25,3.25,false)
  coroutine.yield()
  assert(work:checkMix())
  inspect("shift",2.25,3.25,1,true)
  r.GetSetRepeatEx(proj,0)
  coroutine.yield()
  assert(work:checkMix())
  inspect("off",2.25,3.25,0,true)
  origX,origY=r.GetSet_LoopTimeRange2(proj,false,false,0,0,false)
  local edited=snapshot()
  work:cancelMix()
  assert(snapshot()==edited,"user range lost")
  restored("off",2,2.25,3.25,0)
  return
end
