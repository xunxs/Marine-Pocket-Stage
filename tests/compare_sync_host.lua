-- Inserted into the C1 fixture after profile, project and PID verification.
do
  r.gmem_attach("@IDENT@")
  local master=r.GetMasterTrack(proj)
  assert(r.TrackFX_AddByName(master,"JS: B2Probe",false,-1)==0,"master observer")
  local trim
  function reaper.MarineDeck_CompareTrim(token,centi)
    local v=host.MarineDeck_CompareTrim(token,centi)
    trim=v/100
    return v
  end
  local function current()
    track,neighbor=r.GetTrack(proj,0),r.GetTrack(proj,1)
    item=r.GetTrackMediaItem(track,0)
    take=r.GetActiveTake(item)
    src=r.GetMediaItemTake_Source(take)
  end
  local function fields(key,stage)
    current()
    local neighborItem=r.GetTrackMediaItem(neighbor,0)
    local other=r.GetActiveTake(neighborItem)
    assert(r.TrackFX_GetCount(track)==0 and r.TakeFX_GetCount(take)==0)
    local function leaf(s) return path(r.GetMediaSourceFileName(s)):match("[^/]+$") end
    local function guid(t,read)
      local ok,id=read(t,"GUID","",false)
      assert(ok)
      return id
    end
    local function v(k) return r.GetMediaItemInfo_Value(item,k) end
    local function get(k) return r.GetMediaItemTakeInfo_Value(take,k) end
    local a,b,on=work:range()
    local x,y=r.GetSet_LoopTimeRange2(proj,false,false,0,0,false)
    local fixed=table.concat({guid(item,r.GetSetMediaItemInfo_String),guid(take,r.GetSetMediaItemTakeInfo_String),
      r.GetTrackGUID(track),r.GetTrackGUID(neighbor),guid(neighborItem,r.GetSetMediaItemInfo_String),
      guid(other,r.GetSetMediaItemTakeInfo_String),leaf(r.GetMediaItemTake_Source(other)),
      r.GetMediaItemInfo_Value(neighborItem,"D_POSITION"),r.GetMediaItemInfo_Value(neighborItem,"D_LENGTH"),
      r.GetMediaItemTakeInfo_Value(other,"D_VOL"),r.GetMediaTrackInfo_Value(neighbor,"D_VOL"),
      r.GetMediaTrackInfo_Value(track,"D_VOL"),v("D_VOL"),get("D_VOL"),v("D_POSITION"),v("B_LOOPSRC"),
      v("D_FADEINLEN"),v("D_FADEOUTLEN"),v("D_FADEINLEN_AUTO"),v("D_FADEOUTLEN_AUTO"),
      r.CountSelectedMediaItems(proj),r.CountTrackMediaItems(track),r.CountTrackMediaItems(neighbor),
      (r.GetTakeName(take):gsub(" ","_"))},"|")
    local mutable=table.concat({leaf(src),string.format("%.17g",get("D_STARTOFFS")),get("D_PLAYRATE"),get("D_PITCH"),
      get("B_PPITCH"),v("D_LENGTH")}," ")
    local loop=table.concat({a,b,on,x,y},"|")
    local undo=(r.Undo_CanUndo2(proj) or "-"):gsub(" ","_")
    report("read",key,stage,mutable,loop,undo,fixed)
    return fixed,mutable,loop,undo
  end
  local function record(key,stage,len,repeatOn)
    r.SetEditCurPos2(proj,2,false,false)
    local from=r.gmem_read(1)
    r.OnPlayButtonEx(proj)
    local last,laps=nil,0
    local timeout=r.time_precise()+len*2+5
    while true do
      coroutine.yield()
      assert(r.time_precise()<timeout,"playback timeout "..key.." "..stage)
      if stage~="apply" then assert(work:checkMix() and work.compare.token,"lost B") end
      local t=r.GetPlayPositionEx(proj)-2
      if t>=0 then
        if repeatOn and last and t<last-.3 then
          report("wrap",key,stage,last,t)
          assert(abs(last-len)<.14 and t<.14,"unexpected wrap")
          laps=laps+1
          if laps==2 then break end
        end
        if not repeatOn and t>len+.12 then
          report("linear",key,stage,t)
          break
        end
        last=t
      end
    end
    r.OnStopButtonEx(proj)
    local upto=r.gmem_read(1)
    assert(upto>from,"missing samples")
    for seq=from+1,upto do
      local base=16+seq*10
      local row={r.gmem_read(base)-2}
      for j=1,9 do row[#row+1]=r.gmem_read(base+j) end
      report("block",key,stage,table.unpack(row))
    end
    coroutine.yield()
  end
  r.SetExtState("MarinePocketStage4","auditionMatch","0",false)
  @CHECKS@
  for _,c in ipairs({@INPUT@}) do
    local key,file,mode,len,rate,off,pitch,pp,preserve,loop,match=table.unpack(c)
    current()
    r.GetSet_LoopTimeRange2(proj,true,true,.33,.78,false)
    r.GetSetRepeatEx(proj,0)
    r.Undo_BeginBlock2(proj)
    r.SetMediaItemInfo_Value(item,"B_LOOPSRC",loop)
    r.SetMediaItemInfo_Value(item,"D_LENGTH",len)
    r.SetMediaItemTakeInfo_Value(take,"D_PLAYRATE",rate)
    r.SetMediaItemTakeInfo_Value(take,"D_STARTOFFS",off)
    r.SetMediaItemTakeInfo_Value(take,"B_PPITCH",pp)
    r.SetMediaItemTakeInfo_Value(take,"D_PITCH",pitch)
    r.SetMediaTrackInfo_Value(neighbor,"D_VOL",.75)
    r.UpdateItemInProject(item)
    r.Undo_EndBlock2(proj,"B2 manual "..key,-1)
    coroutine.yield()
    local before,state,originalLoop,prev=fields(key,"before")
    calls={}
    work:sampleSyncSettings()
    work.syncPitch=preserve==1
    r.SetExtState("MarinePocketStage4","auditionMatch","0",false)
    coroutine.yield(function()
      work:stopSample(true)
      work:startMix()
      work:setCompareMode(mode)
      work:auditionMix({path=root..file..".wav",name=file..".wav"})
    end)
    finishTransient()
    local m=assert(work.compare,work.msg)
    assert(m.token and m.mode==mode and not m.match.on,tostring(work.msg))
    local p=m.plan
    report("plan",key,p.mode,string.format("%.17g",p.offset),p.takeRate,p.preserve,p.length,p.effective,p.rateQ,p.delta,
      (p.badge:gsub(" ","_")))
    local f,s,l,u=fields(key,"trial")
    assert(f==before and s==state and prev==u,"trial edits")
    local a,b,on=work:range()
    assert(a==2 and math.abs(b-2-len)<1e-7 and on==1,"project loop")
    record(key,"raw",len,true)
    if file=="zones" then
      r.GetSetRepeatEx(proj,0)
      assert(work:checkMix() and r.GetSetRepeatEx(proj,-1)==0)
      record(key,"linear",len,false)
      r.GetSetRepeatEx(proj,1)
      assert(work:checkMix() and r.GetSetRepeatEx(proj,-1)==1)
    end
    if match==1 then
      work:toggleMatch()
      local mm=m.match
      report("match",key,mm.originalDb,mm.candidateDb,mm.gainDb,mm.appliedDb,trim,
        mm.windowMs,table.concat(calls,","))
      record(key,"match",len,true)
    end
    coroutine.yield(function() work:applyMix() end)
    finishTransient()
    report("reply",key,(work.msg:gsub(" ","_")))
    assert(not work.compare and work.msg=="SAMPLE REPLACED",tostring(work.msg))
    local fa,sa,la,ua=fields(key,"after")
    assert(fa==before and la==originalLoop and ua~=prev,"apply changes outside target")
    record(key,"apply",r.GetMediaItemInfo_Value(item,"D_LENGTH"),false)
    assert(r.Undo_DoUndo2(proj)~=0,"undo")
    local fu,su,lu,uu=fields(key,"undo")
    assert(fu==before and su==state and lu==originalLoop and uu==prev,"undo mismatch")
  end
  return
end
