-- Faults at the API boundary. Writes not intercepted here go to the real host.
do
  local rows={{"control","none","sync"}}
  for _,target in ipairs({"SOURCE","D_STARTOFFS","D_PLAYRATE","B_PPITCH","D_PITCH","D_LENGTH"}) do
    for _,how in ipairs({"false","noop"}) do
      rows[#rows+1]={target,how,target=="D_STARTOFFS" and "transient" or "sync"}
    end
  end
  for _,how in ipairs({"external","late","rollback","permission","throw"}) do
    rows[#rows+1]={"D_LENGTH",how,"sync"}
  end
  for i,c in ipairs(rows) do
    local target,how,mode=table.unpack(c)
    local key=target.."-"..how
    current()
    assert(path(r.GetMediaSourceFileName(src))==root.."A.wav")
    r.GetSet_LoopTimeRange2(proj,true,true,.33,.78,false)
    r.GetSetRepeatEx(proj,0)
    r.Undo_BeginBlock2(proj)
    r.SetMediaItemInfo_Value(item,"D_LENGTH",1.6)
    r.SetMediaItemInfo_Value(item,"D_FADEINLEN",.03)
    r.SetMediaItemInfo_Value(item,"D_FADEOUTLEN",.075)
    r.SetMediaItemTakeInfo_Value(take,"D_PLAYRATE",.625)
    r.SetMediaItemTakeInfo_Value(take,"D_STARTOFFS",.25)
    r.SetMediaItemTakeInfo_Value(take,"B_PPITCH",0)
    r.SetMediaItemTakeInfo_Value(take,"D_PITCH",12)
    r.SetMediaTrackInfo_Value(neighbor,"D_VOL",.70+i*.001)
    r.UpdateItemInProject(item)
    r.Undo_EndBlock2(proj,"B2 manual "..i,-1)
    coroutine.yield()
    local f,s,l,u=fields(key,"before")
    local original=src
    local file=mode=="transient" and "trans.wav" or "tone.wav"
    coroutine.yield(function()
      work:stopSample(true)
      work:startMix()
      work:setCompareMode(mode)
      work:auditionMix({path=root..file,name=file})
    end)
    finishTransient()
    local m=assert(work.compare)
    assert(m.token and m.mode==mode and m.plan.ok,work.msg)
    if mode=="transient" then assert(m.plan.offset~=.25) end
    report("target",key,mode,m.plan.offset,m.plan.takeRate,m.plan.preserve,m.plan.length)
    local hit,badFree=false,false
    local function set(fn,obj,k,value)
      local function write()
        if k=="SOURCE" then return fn(obj,value) end
        return fn(obj,k,value)
      end
      local text=k=="SOURCE" and (value==original and "original" or "candidate") or tostring(value)
      report("call",key,k,text,r.GetTrackAutomationMode(track))
      if hit and how=="rollback" and k=="SOURCE" and value==original then return false end
      if not hit and target==k then
        hit=true
        if how=="external" or how=="late" then
          assert(r.SetMediaItemTakeInfo_Value(take,"D_PITCH",5))
          report("user",key,"D_PITCH",r.GetMediaItemTakeInfo_Value(take,"D_PITCH"))
          if how=="late" then return write() end
        elseif how=="permission" then
          r.SetTrackAutomationMode(track,3)
          report("protect",key,r.GetTrackAutomationMode(track))
        elseif how=="throw" then
          assert(write())
          error("simulated post-write failure")
        end
        return how=="noop"
      end
      return write()
    end
    function reaper.SetMediaItemTake_Source(obj,v) return set(host.SetMediaItemTake_Source,obj,"SOURCE",v) end
    function reaper.SetMediaItemTakeInfo_Value(obj,k,v) return set(host.SetMediaItemTakeInfo_Value,obj,k,v) end
    function reaper.SetMediaItemInfo_Value(obj,k,v) return set(host.SetMediaItemInfo_Value,obj,k,v) end
    function reaper.PCM_Source_Destroy(candidate)
      -- A lying swap can leave the original attached. Refuse an unsafe free in the old build.
      if candidate==r.GetMediaItemTake_Source(take) then badFree=true;return end
      host.PCM_Source_Destroy(candidate)
    end
    local completed,exception
    coroutine.yield(function() completed,exception=pcall(function() work:applyMix() end) end)
    if completed then finishTransient() end
    reaper.SetMediaItemTake_Source=nil
    reaper.SetMediaItemTakeInfo_Value=nil
    reaper.SetMediaItemInfo_Value=nil
    reaper.PCM_Source_Destroy=nil
    if not completed then
      report("exception",key,tostring(exception))
      -- Close only the deliberately broken baseline fixture's own undo block.
      r.Undo_EndBlock2(proj,"B2 interrupted write",-1)
      work.compare=nil
    end
    local fa,sa,la,ua=fields(key,"after")
    local msg=tostring(work.msg)
    report("reply",key,(msg:gsub(" ","_")),tostring(hit),tostring(badFree))
    local ok=completed and not badFree and not work.compare and f==fa and l==la
    if how=="none" then
      ok=ok and msg=="SAMPLE REPLACED" and sa=="tone.wav 0.25 1.25 0.0 1.0 3.0"
    else
      ok=ok and hit and msg~="SAMPLE REPLACED"
      if how=="external" or how=="late" then
        ok=ok and sa=="A.wav 0.25 0.625 5.0 0.0 1.6" and msg:find("PITCH") and msg:find("UNDO")
      elseif how=="permission" then
        ok=ok and sa=="tone.wav 0.25 1.25 0.0 1.0 1.6" and msg:find("UNDO")
        r.SetTrackAutomationMode(track,0)
      elseif how=="rollback" then
        ok=ok and sa=="tone.wav 0.25 0.625 12.0 0.0 1.6" and msg:find("SOURCE") and msg:find("UNDO")
      else
        ok=ok and sa==s and msg:find("FAILED")
      end
    end
    report("verdict",key,ok and "OK" or "FAIL")
    if ua~=u then
      assert(r.Undo_DoUndo2(proj)~=0)
      local fu,su,lu,uu=fields(key,"undo")
      assert(fu==f and su==s and lu==l and uu==u,"unexpected undo "..key)
    else
      assert(s==sa,"missing undo "..key)
    end
  end
  return
end
