-- Pocket Stage's transient state is neither project data nor a write lease.
-- Only the bound, current project can contribute a local marker. Never read
-- one from another tab or from the renderer, and never clear it here.
do
  local function current(proj)
    local t={b="none",rack="none",loop="none"}
    if renderCopy then return t end
    local marker=""
    if r.GetExtState then
      local key="tempV1:"..tostring(proj)
      if r.GetMasterTrack and r.GetTrackGUID then
        local master=r.GetMasterTrack(proj)
        local guid=master and r.GetTrackGUID(master)
        if guid and guid~="" then key=key..":"..guid end
      end
      marker=r.GetExtState("MarinePocketStage",key)
    end
    if marker~="" then
      if type(marker)~="string" or #marker>256 then return end
      local b,m,g,rack,loop,x,y,on,token,mode,offset,rate=marker:match(
        "^(%a+)|([01])|(%-?%d+)|(%a+)|(%a+)|([^|]+)|([^|]+)|([01])|(%d+)|(%a+)|(%-?%d+)|(%d+)$")
      if not b or not ({none=true,b=true,check=true})[b] or
        not ({none=true,listen=true,solo=true,track=true,dry=true,pending=true,check=true})[rack] or
        not ({none=true,mix=true,seg=true,pending=true,check=true})[loop] or
        not ({none=true,raw=true,trans=true,sync=true})[mode] then return end
      t.b,t.rack,t.loop=b,rack,loop
      t.token,t.match,t.mode,t.gain,t.offset,t.rate=token,m=="1",mode,tonumber(g),tonumber(offset),tonumber(rate)
      if loop=="mix" or loop=="seg" then
        -- A user may have taken over between panel frames. Use precisely
        -- the same range ownership test as the panel; never set the range.
        local ok,a,z,repeatOn=pcall(function()
          local s,e=r.GetSet_LoopTimeRange2(proj,false,true,0,0,false)
          return s,e,r.GetSetRepeatEx(proj,-1)
        end)
        x,y,on=tonumber(x),tonumber(y),tonumber(on)
        if not (ok and x and y and x> -math.huge and x<=y and y<math.huge and type(a)=="number" and type(z)=="number" and
          a<=z and a> -math.huge and z<math.huge and (repeatOn==0 or repeatOn==1)) then t.loop="check"
        elseif math.abs(x-a)>1e-7 or math.abs(y-z)>1e-7 or on~=repeatOn then t.loop="none" end
      end
    end
    if r.MarineDeck_CompareState then
      local live=r.MarineDeck_CompareState()
      if live=="" then
        if t.b~="none" then t.b="check" end
      else
        local token,gain,offset,rate,flags,hz,ch,take=live:match(
          "^([1-9]%d*)|(%-?%d+)|(%-?%d+)|(%d+)|(%-?%d+)|([%d.]+)|(%d+)|({[%x%-]+})$")
        if not token or #take~=38 or not tonumber(hz) or tonumber(hz)<=0 or tonumber(ch)<1 then
          t.b="check"
        else
          if t.b=="none" then t.b="b"
          elseif t.token~=token or t.gain~=tonumber(gain) or t.offset~=tonumber(offset)
              or t.rate~=tonumber(rate) then t.b="check" end
          t.state,t.take,t.hz,t.channels=live,take,tonumber(hz),tonumber(ch)
          t.gain,t.offset,t.rate,t.flags=tonumber(gain),tonumber(offset),tonumber(rate),tonumber(flags)
        end
      end
    end
    return t
  end
  function reader.temporary(proj)
    local ok,t=pcall(current,proj)
    if ok and t then return t end
    return {b="check",rack="check",loop="check"}
  end
  function reader.audioSource(proj,choice,offline)
    requireThat(not choice or r.MarineRead_InMix,"DECK_SOURCE_UNAVAILABLE")
    local t=reader.temporary(proj)
    requireThat(t.b~="check" and (not offline or t.rack~="check" and t.rack~="pending"),"DECK_RESTORE_PENDING")
    requireThat(not offline or t.rack=="none","DECK_MONITOR_ACTIVE")
    requireThat(t.b=="none" or choice,"DECK_COMPARE_ACTIVE")
    requireThat(choice~="b" or t.b=="b","DECK_COMPARE_REQUIRED")
    requireThat(t.b=="none" or t.state,"DECK_SOURCE_UNAVAILABLE")
    if choice=="b" then requireThat(r.MarineRead_InMix(),"DECK_SOURCE_UNAVAILABLE") end
    return t
  end
  function reader.output(proj,choice,w)
    if choice then w.source=choice=="b" and "in_mix" or "project" end
    if renderCopy then return {} end
    local t=reader.audioSource(proj,choice,true)
    if choice=="b" then
      t.note=string.format("IN MIX · 临时 B，偏移 %+.3f ms，速率 %.6g，临时增益 %+.2f dB。可能来自工程外，仅本次副本使用，不替换工程素材。",
        t.offset/1000,t.rate/100000,t.gain/100)
    elseif choice=="p" then
      t.note="取工程原声 A，排除 IN MIX 临时 B 及其对齐和增益。"
    end
    return t
  end
  function reader.measureSource(proj,w,choice,targets,ref)
    -- A track accessor duplicates the *original* media. It cannot audition B.
    -- An unrelated track's pre-FX signal does not depend on this item.
    local t=reader.temporary(proj)
    if choice then
      requireThat(r.MarineRead_InMix,"DECK_SOURCE_UNAVAILABLE")
      w.source="project"
    end
    if t.b=="none" then return end
    if t.b=="b" and t.take and r.GetSelectedMediaItem and r.GetMediaItemTrack then
      local it=r.GetSelectedMediaItem(proj,0)
      local take=it and r.GetActiveTake(it)
      if take then
        local ok,guid=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
        if ok and guid==t.take then
          if not targets[ref(r.GetMediaItemTrack(it))] then return end
          local a=r.GetMediaItemInfo_Value(it,"D_POSITION")
          local z=a+r.GetMediaItemInfo_Value(it,"D_LENGTH")
          if z<=w.start_ms/1000 or a>=w.end_ms/1000 then return end
        end
      end
    end
    reader.audioSource(proj,choice,false)
  end
end
