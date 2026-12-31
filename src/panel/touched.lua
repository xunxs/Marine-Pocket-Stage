-- The last control touched in a plug-in can belong to a different track
-- from the selected (or pinned) strip. Never fall back to either of them.
do
local r=reaper
local idle="在插件里拧一下参数，再点这里显示包络"
local stale="目标已变化，请重新触碰插件参数"

-- Show a unique slot even when two copies of the same plug-in are in the
-- same container. This is display-only. Writes always use the host address.
local function location(api,owner,f)
  if (f & 0x2000000)==0 then return tostring(f+1) end
  local get=r[api.."GetNamedConfigParm"]
  local stride=r[api.."GetCount"](owner)+1
  local path=f & 0x1ffffff
  local slot=path%stride
  if slot==0 then return "?" end
  local name=tostring(slot)
  while path>=stride do
    local parent=0x2000000+(path%stride)
    local ok,count=get(owner,parent,"container_count")
    count=ok and tonumber(count)
    if not count or count<1 then return name..".?" end
    slot=(path//stride)%(count+1)
    name=name.."."..slot
    stride=stride*(count+1)
  end
  return name
end

local function read(cache)
  local ok,t,i,k,f,p=r.GetTouchedOrFocusedFX(0)
  if not ok then return nil,idle end
  if t < -1 or i < -1 or f<0 or p<0 then return nil,stale end
  if (f & 0x1000000)~=0 then return nil,"输入或监听 FX 不支持工程包络" end
  local proj=r.EnumProjects(-1,"")
  local version=r.GetProjectStateChangeCount(proj)
  local slot=table.concat({t,i,k,f,p},":")
  if cache and cache.proj==proj and cache.slot==slot and cache.version==version then return cache end
  local track=t==-1 and r.GetMasterTrack(0) or r.GetTrack(0,t)
  if not track then return nil,stale end
  local owner,api,envelope=track,"TrackFX_",r.GetFXEnvelope
  local where=t==-1 and "MASTER" or ("轨道 %d  %s"):format(t+1,work.readModel.name(track))
  local item
  if i>=0 then
    item=k>=0 and r.GetTrackMediaItem(track,i)
    owner=item and r.GetTake(item,k)
    if not owner then return nil,stale end
    api,envelope="TakeFX_",r.TakeFX_GetEnvelope
    where=where..("\n片段 %d  /  Take %d  %s"):format(i+1,k+1,r.GetTakeName(owner) or "")
  end
  -- Pass the full encoded FX address through, even in nested containers.
  local function fx(op,...) return r[api..op](owner,f,...) end
  local id=fx("GetFXGUID")
  if not id or id=="" or p>=fx("GetNumParams") then return nil,stale end
  local named,name=fx("GetFXName","")
  local valid,param=fx("GetParamName",p,"")
  if not named or not valid then return nil,stale end
  local hasIdent,ident=fx("GetParamIdent",p,"")
  if param=="" then param="Param "..(p+1) end
  local place="FX "..location(api,owner,f).."  /  "
  local tip=where.."\n"..place..name..("\n参数 %d  /  %s"):format(p+1,param)
  return {proj=proj,version=version,track=track,guid=r.GetTrackGUID(track),item=item,owner=owner,
          index=f,id=id,p=p,ident=hasIdent and ident or "",get=envelope,param=param,tip=tip,
          slot=slot}
end

local function same(a,b)
  return a and b and a.proj==b.proj and a.track==b.track and a.guid==b.guid and a.item==b.item
     and a.owner==b.owner and a.id==b.id and a.slot==b.slot and a.ident==b.ident and a.param==b.param
end

local function visibility(env)
  local ok,chunk=r.GetEnvelopeStateChunk(env,"",false)
  if not ok then return end
  local v=chunk:match("\nVIS (%d+)")
  if v=="1" then return true end
  if v=="0" then return false,(chunk:gsub("\nVIS 0","\nVIS 1",1)) end
end

-- A visible lane can still be below a short arrange viewport. Scroll to
-- it without moving the playhead or selecting tracks. Take lanes live on
-- the item, so also bring an entirely off-screen item into the current zoom.
local function focus(b,env)
  r.SetCursorContext(2,env)
  local y=r.GetMediaTrackInfo_Value(b.track,"I_TCPY")
  if b.item then
    local pos=r.GetMediaItemInfo_Value(b.item,"D_POSITION")
    local left,right=r.GetSet_ArrangeView2(b.proj,false,0,0)
    if right>left and (pos>=right or pos+r.GetMediaItemInfo_Value(b.item,"D_LENGTH")<=left) then
      local start=max(0,pos-(right-left)*.1)
      r.GetSet_ArrangeView2(b.proj,true,0,0,start,start+(right-left))
    end
  else
    y=y+r.GetEnvelopeInfo_Value(env,"I_TCPY")
  end
  -- CSurf scrolls in eight-pixel steps. Leave a little of the parent visible.
  if y<0 or y>32 then r.CSurf_OnScroll(0,floor((y-12)/8)) end
  r.UpdateArrange()
end

local function reveal(a)
  local b=read()
  if not same(a,b) then return false,stale end
  if (r.GetPlayState()&4)~=0 then return false,"录音中，请停止录音后再显示包络" end
  if b.item and r.GetActiveTake(b.item)~=b.owner then return false,"请先激活对应的 Take" end
  if b.item and (math.floor(r.GetMediaItemInfo_Value(b.item,"C_LOCK"))&1)~=0 then return false,"片段已锁定" end
  if (b.track==r.GetMasterTrack(0) and (r.GetMasterTrackVisibility()&1)==0)
     or r.GetMediaTrackInfo_Value(b.track,"B_SHOWINTCP")==0 then
    return false,"请先在编排区显示目标轨道"
  end
  local function get(create) return b.get(b.owner,b.index,b.p,create) end
  local env=get(false)
  local shown,patch
  if env then
    shown,patch=visibility(env)
    if shown==nil then return false,"无法读取包络状态" end
  end
  if not shown then
    -- create=true can re-enable a bypassed envelope. Use it only if absent.
    -- A hidden existing lane keeps ACT, ARM, lane flags, curves and points.
    local function change()
      if not env then
        env=get(true)
        if not env then return false end
        shown,patch=visibility(env)
      end
      if patch and not r.SetEnvelopeStateChunk(env,patch,false) then return false end
      env=get(false)
      return env and visibility(env)==true
    end
    r.Undo_BeginBlock2(b.proj)
    local ok,done=pcall(change)
    r.Undo_EndBlock2(b.proj,"MARINE / 显示 FX 参数包络 · "..b.param,-1)
    if not ok or not done then return false,"未能显示此参数的包络，请检查插件" end
    r.TrackList_AdjustWindows(false)
  end
  focus(b,env)
  return true,"已显示包络"
end

function work:clearTouchTip()
  if self.touchTip then r.TrackCtl_SetToolTip("",0,0,false);self.touchTip=nil end
end

function work:envelopeKey(x,y,width,mx,my,clicked,down,now)
  if not r.GetTouchedOrFocusedFX then return end
  local hot=mx>=x and mx<x+width and my>=y and my<y+21
  if hot and clicked then
    -- Validate against the last *painted* label before polling the host again.
    local ok,message=false,self.touchReason or idle
    if self.touch then ok,message=reveal(self.touch) end
    self:notice(ok and "FX ENVELOPE SHOWN" or "CHECK FX PARAMETER")
    self.touchNote,self.touchUntil=message,now+1.6
    self.touchNext=nil
  end
  local pointing=self.point and self.point.press and hot
  if pointing or not self.touchNext or now>=self.touchNext or (hot and not self.touchHot) then
    self.touchNext=now+.12
    local a,reason=read(not clicked and not pointing and self.touch)
    if not (hot and clicked) and (a or self.touch) and not same(a,self.touch) then self.touchUntil=nil end
    self.touch,self.touchReason=a,reason
  end
  self.touchHot=hot
  local a=self.touch
  if self.point and a and not a.item then
    self.point:box(x,y,width,21,{kind="param",tr=a.track,idx=a.index,id=a.id,param=a.p,paramName=a.param,paramIdent=a.ident})
  end
  if hot and r.TrackCtl_SetToolTip and r.GetMousePosition then
    local msg=a and a.tip or self.touchReason
    if self.touchUntil and now<self.touchUntil then msg=self.touchNote.."\n"..msg
    elseif a then
      local gesture=self.point and not a.item and "   ·   中键指给对方看" or ""
      msg="显示参数包络"..gesture.."\n"..msg
    end
    if self.touchTip~=msg then
      local sx,sy=r.GetMousePosition()
      r.TrackCtl_SetToolTip(msg,sx+14,sy+21,false)
      self.touchTip=msg
    end
  else self:clearTouchTip() end
  local fill=a and MINT or (night.on and night.key or CREAM_L)
  local edge=a and TEAL or (night.on and night.edge or BORDER_LAV)
  local ink=a and DEEP or night:ink(PLUM)
  draw_keycap(x,y,width,21,fill,edge,a and IVORY or fill,edge,hot and down,hot)
  local d=hot and down and 1 or 0
  if fit.pocket and width<56 then
    if fit.classicPortrait and fit:letter("ENV",x+1+d,y+d,width-2,21,9,ink) then return end
    self:text("ENV",x+2+d,y+7+d,width-4,ink,true)
    return
  end
  local left=x+6+d
  for j=0,10 do rect(left+j,y+14+d-floor(j*.8),1,1,ink) end
  rect(left-1,y+13+d,3,3,ink);rect(left+9,y+5+d,3,3,ink)
  local title=a and width>=106 and ("ENV  "..a.param) or "ENV"
  self:text(title,left+16,y+7+d,width-25,ink,width<106 or not a)
end
end
