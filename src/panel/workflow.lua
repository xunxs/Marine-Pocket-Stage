-- Project writes are explicit gestures. Refresh, page switches and playback are read-only.
do
local r,ns=reaper,"MarinePocketStage4"
-- Read by the local Action in this REAPER process only. Publish confirmed
-- changes, never infer a gesture from ordinary solo / bypass / loop values.
do
local section="MarinePocketStage"
local groups,checks={},{}
local fields={audio=1,rack=4,loop=5}
local empty={"none","0","0","none","none","0","0","0","0","none","0","0"}
local function projectKey(proj)
  local key="tempV1:"..tostring(proj)
  if r.GetMasterTrack and r.GetTrackGUID then
    local master=r.GetMasterTrack(proj)
    local id=master and r.GetTrackGUID(master)
    if id and id~="" then key=key..":"..id end
  end
  return key
end
local function group(proj)
  local key=projectKey(proj)
  if groups[key] then return groups[key] end
  local value=r.GetExtState(section,key) or ""
  local base=empty
  if value~="" then
    -- A previous deck may have quit mid-gesture. Never erase its warning
    -- when a different gesture in this project comes and goes.
    if value:find("[^a-z0-9|+%.%-]") then return end
    base={}
    for v in value:gmatch("[^|]+") do base[#base+1]=v end
    if #base~=12 then return end
    for _,i in ipairs({1,4,5}) do if base[i]~="none" then base[i]="check" end end
  end
  local g={key=key,sent=value,base=base,owners={}}
  groups[key]=g
  return g
end
local function publish(g)
  local f={table.unpack(g.base)}
  g.latest={}
  for o,t in pairs(g.owners) do
    local i=t.index
    if not g.latest[i] or t.order>g.latest[i].order then g.latest[i]=t end
    if f[i]~="check" and (f[i]~="pending" or t.state=="check") then
      f[i]=t.state
      if i==1 then
        f[2],f[3],f[9]=t.matched,t.trim,t.token
        f[10],f[11],f[12]=t.mode,t.delta,t.rate
      elseif i==5 then
        f[6],f[7],f[8]=string.format("%.17g",o.a),string.format("%.17g",o.b),o.on or 1
      end
    end
  end
  local value=(f[1]=="none" and f[4]=="none" and f[5]=="none") and "" or table.concat(f,"|")
  if value~=g.sent and r.GetExtState(section,g.key)==g.sent then
    if value=="" then r.DeleteExtState(section,g.key,false)
    else r.SetExtState(section,g.key,value,false) end
    g.sent=value
  end
  if not next(g.owners) then groups[g.key]=nil end
end
function work:temporary(o,field,state,verify)
  if not o or not r.GetExtState or not r.SetExtState or not r.DeleteExtState then return end
  local g=o.tempGroup
  if not g then
    if not state then return end
    g=group(o.proj)
    if not g then return end
    o.tempGroup=g
  end
  local t=g.owners[o]
  if not t then
    g.order=(g.order or 0)+1
    t={index=fields[field],order=g.order}
  end
  if state=="pending" and t.state==state then return end
  checks[o]=verify
  if state then
    g.owners[o]=t
    t.state=state
    if field=="audio" and state=="b" then
      local p,mm=o.plan,o.match
      t.token=math.floor(o.token)
      t.matched=mm.available and mm.on and 1 or 0
      t.trim=math.floor((mm.appliedDb or 0)*100+.5)
      t.mode=p.mode=="transient" and "trans" or p.mode=="sync" and "sync" or "raw"
      t.delta,t.rate=math.floor((p.delta or 0)*1e6+.5),math.floor(p.rateQ or 100000)
    elseif field=="audio" and t.token~=o.token then
      -- A fresh Trial failed before its map / gain was confirmed.
      t.token,t.matched,t.trim=math.floor(o.token),0,0
      t.mode,t.delta,t.rate="none",0,0
    end
  else
    g.owners[o],o.tempGroup=nil,nil
  end
  publish(g)
end
function work:tempProject(o)
  if r.ValidatePtr then
    if not r.ValidatePtr(o.proj,"ReaProject*") then return false end
  elseif r.ValidatePtr2 and not r.ValidatePtr2(0,o.proj,"ReaProject*") then return false end
  return not o.tempGroup or o.tempGroup.key==projectKey(o.proj)
end
-- Re-read only an outstanding refusal. Elapsed time is never proof of
-- recovery. No writes to the project and no refresh of the Trial watchdog.
local nextCheck,nextPark=0,0
function canvas.tempTick(now)
  if work.parkedLoops and now>=nextPark then
    nextPark=now+.08
    local loops=work.parkedLoops
    work.parkedLoops=nil
    for _,t in pairs(loops) do work:restoreProjectLoop(t) end
  end
  if not next(checks) or now<nextCheck then return end
  nextCheck=now+.25
  for o,verify in pairs(checks) do
    -- A newer audition may be borrowing the unresolved value and will
    -- put it back on release. Only then can we test the previous owner.
    -- B has an independent native token, so it can be checked directly.
    local g=o.tempGroup
    local t=g.owners[o]
    if t.index==fields.audio or g.latest[t.index]==t then
      local ok,gone=pcall(verify,o)
      if ok and gone then work:temporary(o) end
    end
  end
end
function canvas.tempExit()
  for _,g in pairs(groups) do
    for _,t in pairs(g.owners) do t.state="check" end
    publish(g)
  end
end
end
local function get(key)
  if not r.GetProjExtState then return "" end
  local _,v=r.GetProjExtState(0,ns,key)
  return v or ""
end
local function put(key,value)
  if value==get(key) then return end
  r.SetProjExtState(0,ns,key,value)
  work.index=nil -- refresh immediately after a user gesture
  if r.MarkProjectDirty then r.MarkProjectDirty(0) end
end
local function pref(k,v)
  if v~=nil then r.SetExtState(ns,k,v,true) end
  return r.GetExtState and r.GetExtState(ns,k) or ""
end
local guid,name=work.readModel.guid,work.readModel.name
function work:notice(s)
  self.dropResult=nil
  self.msg=s
  self.untilTime=r.time_precise()+1.8
end
function work:hint(base,tempo,now)
  local t=self.hover
  self.hover=nil
  if self.fxRack.pendingSolo and self.fxRack.pendingSolo.s.project==self.proj then return "SOLO PENDING" end
  -- The current drop strip supersedes the previous slot/FX confirmation.
  local grip=self.activeRack and self.activeRack.drag
  if self.singlePage and (self.cargo and self.cargo.moved or grip and grip.id and grip.moved or
      self.dropResult and now<self.dropResult.expires) then return end
  if self.msg and now<self.untilTime then return self.msg end
  if self.picker then return "PICK AN ACTION..." end
  if self.preview and tempo then return "APPLY / RIGHT CANCEL" end
  return t or base or self.point and self.point.hint
end
function work:cancelTap()
  self.preview=nil
  tap_times={};tap_msg=nil;tap_msg_t=0
end
function work:measure(t)
  if r.TimeMap2_timeToBeats then
    local _,i=r.TimeMap2_timeToBeats(0,max(0,t)+1e-8)
    if i then return max(0,floor(i)) end
  end
  return 0
end
function work:bar(i)
  if not r.TimeMap_GetMeasureInfo then return nil end
  local t=r.TimeMap_GetMeasureInfo(0,max(0,floor(i)))
  return t
end
function work:range(proj)
  if not r.GetSet_LoopTimeRange2 or not r.GetSetRepeatEx then return 0,0,0 end
  local a,b=r.GetSet_LoopTimeRange2(proj or 0,false,true,0,0,false)
  return a,b,r.GetSetRepeatEx(proj or 0,-1)
end
-- Half-open loop boundaries. Only label whole bars when both endpoints
-- match the tempo map. A cut partway into a bar is a duration instead.
function work:barSpan(a,b)
  if b<=a then return end
  local i,j=self:measure(a),self:measure(b)
  if j<=i then return end
  local x,y=self:bar(i),self:bar(j)
  if x and y and abs(x-a)<1e-6 and abs(y-b)<1e-6 then return i,j end
end
local function matches(a,b,x,y)
  return abs(a-x)<1e-7 and abs(b-y)<1e-7
end
local function loopGone(t)
  if not work:tempProject(t) then return true end
  local x,y,on=work:range(t.proj)
  if not x or not y or x~=x or y~=y or (on~=0 and on~=1) then return end
  return not matches(x,y,t.a,t.b) or on~=(t.on or 1)
end
function work:takeLoop(t)
  if not t then return end
  t.taken=true
  self:temporary(t)
end
function work:ownsLoop(t)
  if not t or t.taken then return false end
  local ok,gone=pcall(loopGone,t)
  if not ok or gone==nil then
    if t.tempGroup then self:temporary(t,"loop","check",loopGone) end
    return false
  end
  if gone then self:takeLoop(t);return false end
  return true
end
function work:loopReadback(t,a,b,on)
  if matches(a,b,t.origA,t.origB) and on==t.origOn then
    self:temporary(t)
    return true
  end
  t.a,t.b,t.on,t.failed=a,b,on,true
  self:temporary(t,"loop","check",loopGone)
  self:notice("CHECK LOOP")
  return false
end
function work:setRange(a,b,on,label,temporary)
  if not a or not b or a<0 or b<a or b==a and b~=0 then return self:notice("NO RANGE") end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if not self:same() or not r.GetSet_LoopTimeRange2 or not r.GetSetRepeatEx then return end
  local x,y,repeatOn=self:range()
  local t=self.loopTemp
  if matches(x,y,a,b) and repeatOn==on then
    if not temporary and t and matches(t.a,t.b,x,y) and repeatOn==1 then
      put("loop.prev",string.format("%.15g %.15g %d",t.origA,t.origB,t.origOn))
      self:takeLoop(t)
      self.loopTemp=nil
      self:notice(label)
    end
    if not temporary then self:takeLoop(self.compareLoop) end
    return true
  end
  if r.Undo_BeginBlock2 then r.Undo_BeginBlock2(0) end
  pcall(r.GetSet_LoopTimeRange2,0,true,true,a,b,false)
  local nx,ny,non=self:range()
  if matches(nx,ny,a,b) and non~=on then
    pcall(r.GetSetRepeatEx,0,on)
    nx,ny,non=self:range()
  end
  local ok=matches(nx,ny,a,b) and non==on
  local changed=ok
  if not ok then
    if not matches(nx,ny,x,y) then pcall(r.GetSet_LoopTimeRange2,0,true,true,x,y,false) end
    if non~=repeatOn then pcall(r.GetSetRepeatEx,0,repeatOn) end
    nx,ny,non=self:range()
    changed=not matches(nx,ny,x,y) or non~=repeatOn
  elseif not temporary then
    -- SEG/ORIG has its own return address. Auditioning a section must
    -- never replace the previous manual range stored for BACK.
    if t and matches(t.a,t.b,x,y) and repeatOn==1 then x,y,repeatOn=t.origA,t.origB,t.origOn end
    put("loop.prev",string.format("%.15g %.15g %d",x,y,repeatOn))
    self:takeLoop(t)
    self:takeLoop(self.compareLoop)
    self.loopTemp=nil
  end
  if r.Undo_EndBlock2 then r.Undo_EndBlock2(0,"MARINE - "..(ok and label or "Check loop"),changed and -1 or 0) end
  if not ok then return self:notice(changed and "CHECK LOOP / UNDO" or "LOOP UNCHANGED") end
  self:notice(label)
  return true
end
function work:loop(cmd,st)
  if cmd=="SEG" then return self:loopSection(nil,st) end
  if cmd=="ORIG" then return self:restoreSectionLoop() end
  self:checkSectionLoop()
  local a,b=self:range()
  local i=self:measure(st.pos)
  if type(cmd)=="number" then
    return self:setRange(self:bar(i),self:bar(i+cmd),1,"LOOP "..cmd.." BARS")
  elseif cmd=="SEL" then
    local x,y=math.huge,-math.huge
    for j=0,r.CountSelectedMediaItems(0)-1 do
      local item=r.GetSelectedMediaItem(0,j)
      local start=r.GetMediaItemInfo_Value(item,"D_POSITION")
      x=min(x,start);y=max(y,start+r.GetMediaItemInfo_Value(item,"D_LENGTH"))
    end
    if x>=y then return self:notice("SELECT MEDIA FIRST") end
    return self:setRange(x,y,1,"ITEM LOOP")
  elseif cmd=="CLEAR" then return self:setRange(0,0,0,"LOOP CLEARED")
  elseif cmd=="BACK" then
    local x,y,prev=get("loop.prev"):match("^(%S+) (%S+) ([01])$")
    if not prev then return self:notice("NO PREVIOUS LOOP") end
    return self:setRange(tonumber(x),tonumber(y),tonumber(prev),"RESTORE LOOP")
  end
  if b<=a then return self:notice("SET A LOOP FIRST") end
  local sign=cmd=="PREV" and -1 or 1
  local f,l=self:barSpan(a,b)
  if f then
    local j=max(0,f+sign*(l-f))
    return self:setRange(self:bar(j),self:bar(j+l-f),1,"MOVE LOOP")
  end
  local x=max(0,a+sign*(b-a))
  self:setRange(x,x+(b-a),1,"MOVE LOOP")
end

function work:lookup(id)
  if not id or id=="" then return nil end
  local t=self.tracks[id]
  if t and (not r.ValidatePtr2 or r.ValidatePtr2(0,t,"MediaTrack*")) and guid(t)==id then return t end
end
function work:target()
  if self.lock then return self:lookup(self.lock) end
  local first=r.GetSelectedTrack(0,0)
  if self.navFocus then
    if self.navFirst==first and self:validTrack(self.navFocus) and r.IsTrackSelected(self.navFocus) then
      return self.navFocus
    end
    self.navFocus,self.navAnchor=nil,nil
  end
  return first
end
function work:pin(tr)
  local id=not self.lock and guid(tr) or ""
  put("lock",id)
  self.lock=id~="" and id or nil
  -- The project rescan is throttled. A newly pinned Rack still owns its
  -- track in this frame, even if the cache contained only favourites.
  if self.lock then self.tracks[self.lock]=tr end
  self:notice(self.lock and "TRACK PINNED" or "FOLLOW SELECTION")
end
function work:trackLabel(tr) return name(tr) end
function work:favorite(i,edit)
  local tr=self:lookup(self.pins[i])
  local current=r.GetSelectedTrack(0,0)
  if not self.lock then current=self:target() end
  if edit or not tr then
    local original=current and guid(current)
    if not current and not self.pins[i] then return self:notice("SELECT A TRACK") end
    local ans=self:menu({"收藏所选轨道  "..name(current),"清空此槽"})
    if ans==1 and not current then return self:notice("SELECT A TRACK") end
    if ans~=1 and ans~=2 then return end
    if ans==1 and (not self:validTrack(current) or guid(current)~=original) then return self:notice("TRACK CHANGED") end
    if get("fav."..i)~=(self.pins[i] or "") then return self:notice("FAVORITE CHANGED") end
    local id=ans==1 and original or ""
    put("fav."..i,id)
    self.pins[i]=id~="" and id or nil
    self:notice(id=="" and "SLOT CLEARED" or "FAVORITE SAVED")
  else
    r.SetOnlyTrackSelected(tr)
    if r.SetMixerScroll then r.SetMixerScroll(tr) end
    self:notice(self.lock and "SELECTED / PIN HELD" or "TRACK SELECTED")
  end
end
function work:projectValue(key) return get(key) end
function work:setProjectValue(key,value) put(key,value) end
function work:loadProject()
  local id=get("lock")
  self.lock=id~="" and id or nil
  self.pins={}
  for i=1,5 do
    local v=get("fav."..i)
    if v~="" then self.pins[i]=v end
  end
end

-- Native markers only. Index addresses the combined marker/region list; displayed
-- IDs may repeat, so re-check the entry before any delayed menu operation.
local function stillHere(m)
  local ok,region,t,_,name,num,col=r.EnumProjectMarkers3(0,m.index)
  return ok and ok~=0 and not region and m.num==num and t==m.a and m.label==name and m.rawColor==col
end
local function markerText(m)
  return "M"..m.num.."   "..fmt_time(m.a).."   "..(m.label~="" and m.label or "（未命名）")
end
local function editName(s)
  return r.GetUserInputs("MARINE  /  MARK",1,"标记名称,extrawidth=230,separator="..string.char(31),s)
end
function work:markerChanged(what)
  if r.Undo_OnStateChangeEx2 then r.Undo_OnStateChangeEx2(0,"MARINE - "..what,-1,-1) end
  if r.UpdateTimeline then r.UpdateTimeline() end
  self:scanMap()
end
function work:addMarker(pos,ask)
  local label=""
  if ask then
    local ok,s=editName("")
    if not ok or not self:same() then return end
    label=s
  end
  self:scanMap()
  for i,m in ipairs(self.marks) do
    if abs(m.a-pos)<1e-6 then
      self:pageState("MARK").page=floor((i-1)/2)
      return self:notice("HERE / M"..m.num)
    end
  end
  local id=r.AddProjectMarker2(0,false,pos,0,label,-1,0)
  if not id or id<0 then return self:notice("MARK FAILED") end
  self:markerChanged("Add marker")
  for i,m in ipairs(self.marks) do if abs(m.a-pos)<1e-6 then self:pageState("MARK").page=floor((i-1)/2);break end end
  self:notice("MARK "..fmt_time(pos))
end
function work:mark(m,action)
  if action=="menu" then
    local k=self:menu({"编辑名称","提前两小节试听","查看完整标记","删除工程标记"})
    action=({"edit","preroll","read","delete"})[k]
  end
  if not action or not self:same() then return end
  if action=="edit" then
    local ok,s=editName(m.label)
    if not ok or s==m.label then return end
    if not self:same() or not stillHere(m) then return self:notice("MARKER CHANGED") end
    if r.SetProjectMarkerByIndex2(0,m.index,false,m.a,0,m.num,s,m.rawColor,s=="" and 1 or 0) then
      self:markerChanged("Rename marker")
    else self:notice("RENAME FAILED") end
  elseif action=="delete" then
    if r.MB("将同时删除 REAPER 时间线上的标记。确认删除？\n\n"..markerText(m),"MARINE  /  MARK",4)~=6 then return end
    if not self:same() or not stillHere(m) then return self:notice("MARKER CHANGED") end
    if r.DeleteProjectMarkerByIndex(0,m.index) then self:markerChanged("Delete marker") end
  elseif action=="read" then
    r.MB(markerText(m),"MARINE  /  MARK",0)
  elseif (action=="seek" or action=="preroll") and (r.GetPlayState()&4)==0 then
    if not stillHere(m) then self:scanMap();return self:notice("MARKER CHANGED") end
    seek_to(action=="seek" and m.a or self:bar(self:measure(m.a)-2))
    if action=="preroll" and (r.GetPlayState()&1)==0 then r.OnPlayButton() end
  end
end
function work:allMarkers(search)
  local needle=""
  if search then
    local ok,s=r.GetUserInputs("MARINE  /  MARK",1,"查找名称或编号","")
    if not ok or not self:same() then return end
    needle=s:lower()
  end
  local labels,ids={},{}
  for i,m in ipairs(self.marks) do
    if needle=="" or m.label:lower():find(needle,1,true) or tostring(m.num)==needle then
      labels[#labels+1]=markerText(m)
      ids[#ids+1]=i
    end
  end
  if #ids==0 then return self:notice("NO MARKERS FOUND") end
  local i=ids[self:menu(labels)]
  if i then
    self:pageState("MARK").page=floor((i-1)/2)
    self:mark(self.marks[i],"seek")
  end
end

function work:scanMap()
  self.regions={};self.marks={};self.mapEnd=0
  if not r.EnumProjectMarkers3 then return end
  local i=0
  while true do
    local ok,isRegion,start,stop,label,num,color=r.EnumProjectMarkers3(0,i)
    if not ok or ok==0 then break end
    local list=isRegion and self.regions or self.marks
    local rgb
    if color and color~=0 and r.ColorFromNative then rgb=mix(C(r.ColorFromNative(color)),WHITE,.36) end
    local endpos=isRegion and stop or start
    list[#list+1]={a=start,b=endpos,text=label~="" and label or (isRegion and "REGION " or "M")..num,
      index=i,label=label,rawColor=color,color=rgb or ({PINK,PERI,MINT,YELLOW_L,ICE})[#list%5+1],num=num}
    self.mapEnd=max(self.mapEnd,endpos)
    i=i+1
  end
  -- Display order is deterministic: start time, then longer regions first so
  -- an inner region sharing the same start wins as the current section.
  table.sort(self.regions,function(x,y)
    if abs(x.a-y.a)>1e-9 then return x.a<y.a end
    if abs(x.b-y.b)>1e-9 then return x.b>y.b end
    return x.index<y.index
  end)
  for i,v in ipairs(self.regions) do v.ord=i;v.bars=self:sectionBars(v) end
  self.mapCache=nil
end
function work:hasMap() return #self.regions+#self.marks>0 end

-- K01: region sections. Bars follow the project TimeMap, including tempo and
-- time-signature changes. All reads are side-effect free; only explicit loop
-- gestures call setRange.
function work:sectionBars(v)
  if not v or not v.b or v.b<=v.a then return 0 end
  local first=self:measure(v.a)
  local last=self:measure(v.b-1e-6)
  if last<first then last=first end
  return last-first+1
end
function work:findRegion(v)
  if not v then return nil end
  for i,item in ipairs(self.regions) do
    if item.num==v.num and abs(item.a-v.a)<1e-7 and abs(item.b-v.b)<1e-7 then return item,i end
  end
end
function work:sectionOrd(v)
  for i,item in ipairs(self.regions) do
    if item==v or (item.num==v.num and abs(item.a-v.a)<1e-7 and abs(item.b-v.b)<1e-7) then return i end
  end
end
-- Latest start wins inside overlaps; equal starts keep the inner (shorter)
-- region because it sorts later. Gaps return nil.
function work:currentSection(pos)
  local best
  for _,v in ipairs(self.regions) do
    if v.a<=pos and pos<v.b then best=v end
  end
  return best
end
-- Previous/next section by start time. Both skip blank gaps and never touch
-- the loop range or project state.
function work:sectionNeighbor(dir,pos)
  local best
  for _,v in ipairs(self.regions) do
    if dir>0 then
      if v.a>pos+1e-6 and (not best or v.a<=best.a+1e-9) then best=v end
    else
      if v.a<pos-1e-6 and (not best or v.a>=best.a-1e-9) then best=v end
    end
  end
  return best
end
function work:sectionGo(dir,st)
  if not self:same() then return end
  if (st and st.recing) or (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if #self.regions==0 then return self:notice("NO REGIONS") end
  local pos=st and st.pos or (r.GetCursorPosition and r.GetCursorPosition() or 0)
  local v=self:sectionNeighbor(dir,pos)
  if not v then return self:notice(dir<0 and "NO PREV SECTION" or "NO NEXT SECTION") end
  self:gotoSection(v,st)
end
-- A menu can outlive its region. Resolve against live markers before
-- moving the transport or replacing a range, including a renamed row.
function work:liveRegion(region)
  self:scanMap()
  local v,ord=self:findRegion(region)
  if v and (region.label==nil or v.label==region.label) then return v,ord end
end
function work:gotoSection(region,st)
  if not self:same() then return end
  if (st and st.recing) or (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  local v,ord=self:liveRegion(region)
  if not v then return self:notice("SECTION CHANGED") end
  seek_to(v.a)
  self:pageState("MARK").rpage=floor((ord-1)/2)
  self:notice("SECTION "..ord.."/"..#self.regions)
end
-- Temporary section loop keeps the user's own range and repeat state. Pressing
-- the same section again, ORIG, leaving MARK/LOOP, deleting the region, closing
-- the deck or switching projects restores it. A manual loop edit simply ends
-- the temporary state, and a new project is never written on switch.
function work:checkSectionLoop()
  local t=self.loopTemp
  if not t then return end
  if not self:same() or t.proj~=self.proj then self:restoreProjectLoop(t);self.loopTemp=nil;return end
  if not self:ownsLoop(t) then self.loopTemp=nil;return end
  if self:findRegion(t) then return end
  self:restoreSectionLoop(true)
end
function work:restoreSectionLoop(quiet)
  local t=self.loopTemp
  if not t then if not quiet then self:notice("NO ORIGINAL LOOP") end;return end
  if quiet and t.failed then return end
  if not self:same() or t.proj~=self.proj then
    self:restoreProjectLoop(t)
    self.loopTemp=nil
    if not quiet then self:notice("NO ORIGINAL LOOP") end
    return
  end
  if (r.GetPlayState()&4)~=0 then
    if quiet and t.tempGroup then self:temporary(t,"loop","pending") end
    if not quiet then self:notice("RECORDING") end
    return
  end
  if not self:ownsLoop(t) then
    self.loopTemp=nil
    if not quiet then self:notice("LOOP CHANGED") end
    return
  end
  local oa,ob,oo=t.origA,t.origB,t.origOn
  if matches(t.a,t.b,oa,ob) and oo==(t.on or 1) then
    self:notice("RESTORE LOOP")
  elseif not self:setRange(oa,ob,oo,"RESTORE LOOP",true) then
    self:loopReadback(t,self:range())
    return
  end
  self:temporary(t)
  self.loopTemp=nil
end
-- A project switch still restores the old project's own range when that
-- project is valid and untouched; the newly active project is never written.
function work:restoreProjectLoop(t)
  if not t or t.taken or t.failed or matches(t.a,t.b,t.origA,t.origB) and t.origOn==1 then return end
  if not r.ValidatePtr and not r.ValidatePtr2 then self:temporary(t,"loop","check");return end
  if not self:ownsLoop(t) then return end
  if (r.GetPlayStateEx and r.GetPlayStateEx(t.proj) or r.GetPlayState())&4~=0 then
    self:temporary(t,"loop","pending")
    self.parkedLoops=self.parkedLoops or {}
    self.parkedLoops[t.proj]=t
    return
  end
  local function write()
    r.GetSet_LoopTimeRange2(t.proj,true,true,t.origA,t.origB,false)
    if t.origOn~=1 then r.GetSetRepeatEx(t.proj,t.origOn) end
  end
  if r.Undo_BeginBlock2 then pcall(r.Undo_BeginBlock2,t.proj) end
  pcall(write)
  if r.Undo_EndBlock2 then pcall(r.Undo_EndBlock2,t.proj,"MARINE - RESTORE LOOP",-1) end
  self:loopReadback(t,self:range(t.proj))
end
-- A press just after recording stops may arrive before the next hidden
-- deck poll. Resolve this project's parked loop before capturing a new one.
function work:resumeLoop()
  if self.compareLoop then self:compareLoopTick() end
  local parked=self.parkedLoops
  local t=parked and parked[self.proj]
  if t then
    parked[self.proj]=nil
    if not next(parked) then self.parkedLoops=nil end
    self:restoreProjectLoop(t)
  end
end
function work:loopSection(region,st)
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if not self:same() then return end
  self:resumeLoop()
  self:checkSectionLoop()
  local v=region
  if v then
    local found=self:liveRegion(v)
    if not found then return self:notice("SECTION CHANGED") end
    v=found
  else
    local pos=st and st.pos or (r.GetCursorPosition and r.GetCursorPosition() or 0)
    self:scanMap()
    v=self:currentSection(pos)
  end
  if not v then
    if #self.regions==0 then return self:notice("NO REGIONS") end
    return self:notice("NO SECTION HERE")
  end
  if v.a<0 or v.b<=v.a then return self:notice("EMPTY SECTION") end
  local t=self.loopTemp
  if t and t.num==v.num and abs(t.a-v.a)<1e-7 and abs(t.b-v.b)<1e-7 then
    return self:restoreSectionLoop()
  end
  local oa,ob,oo
  if t then oa,ob,oo=t.origA,t.origB,t.origOn else oa,ob,oo=self:range() end
  local x,y,on=self:range()
  local already=abs(x-v.a)<1e-7 and abs(y-v.b)<1e-7 and on==1
  if already then self:notice("SECTION LOOP")
  elseif not self:setRange(v.a,v.b,1,"SECTION LOOP",true) then
    local a,b,o=self:range()
    if not matches(x,y,a,b) or on~=o then
      self:loopReadback(t or {proj=self.proj,origA=oa,origB=ob,origOn=oo},a,b,o)
    end
    return
  end
  t=t or {proj=self.proj,origA=oa,origB=ob,origOn=oo}
  t.num,t.a,t.b,t.failed,t.on=v.num,v.a,v.b,nil,1
  self.loopTemp=t
  if not matches(v.a,v.b,oa,ob) or oo~=1 then self:temporary(t,"loop","seg")
  else self:temporary(t) end
end

-- Main-section actions are chosen explicitly on this machine. No action IDs are read from RPP files.
function work:command(i)
  local key=self.slots[i].key
  if key=="" then return nil end
  local id=tonumber(key) or r.NamedCommandLookup(key)
  if not id or id<1 then return nil end
  local label=r.kbd_getTextFromCmd(id,0)
  if label and label~="" then return id,label end
end
function work:saveSlot(i,key,title)
  self.slots[i]={key=key,label=title}
  pref("user."..i,key);pref("label."..i,title)
end
function work:stopPicker()
  if self.picker then r.PromptForAction(-1,0,0);self.picker=nil end
end
function work:poll()
  if not self.picker then return end
  local id=r.PromptForAction(0,0,0)
  if id==0 then return end
  local i=self.picker
  self:stopPicker()
  if id<1 then return end
  local label=r.kbd_getTextFromCmd(id,0)
  if not label or label=="" then return self:notice("MAIN ACTIONS ONLY") end
  local named=r.ReverseNamedCommandLookup(id)
  local key=(named and named~="") and "_"..named or tostring(id)
  local suggested=(label:match("^[^|]+") or label):gsub(","," "):gsub("%s+$","")
  local ok,short=r.GetUserInputs("MARINE  /  USER "..i,1,"按键名称,extrawidth=130",suggested)
  if ok then self:saveSlot(i,key,short~="" and short or label) end
end
function work:user(i,edit)
  if self.picker then return end
  local id,label=self:command(i)
  local slot=self.slots[i]
  if edit and slot.key~="" then
    local op=self:menu({"重新绑定  "..(label or "动作不可用"),"修改按键名称","清空按键"})
    if op==2 then
      local ok,s=r.GetUserInputs("MARINE  /  USER "..i,1,"按键名称",slot.label)
      if ok and s~="" then self:saveSlot(i,slot.key,s) end
      return
    elseif op==3 then return self:saveSlot(i,"","")
    elseif op~=1 then return
    else id=nil end
  elseif not id and slot.key~="" then return self:notice("ACTION MISSING") end
  if not id then
    self.picker=i;r.PromptForAction(1,0,0)
  elseif (r.GetPlayState()&4)==0 then
    self.pending=id
  else self:notice("RECORDING") end
end
function work:dispatch()
  local cmd=self.pending;self.pending=nil
  if cmd and self:same() then r.Main_OnCommand(cmd,0) end
end

-- Temporary dry audition only changes the track chain's on/off switch.
-- It never enables individual bypassed or offline plugins.
local function chainState(d)
  if r.ValidatePtr and not r.ValidatePtr(d.proj,"ReaProject*") then return 1 end
  if r.ValidatePtr2 and not r.ValidatePtr2(d.proj,d.tr,"MediaTrack*") or guid(d.tr)~=d.id then return 1 end
  return get_tr_num(d.tr,"I_FXEN")
end
local function dryGone(d) return chainState(d)==1 end
function work:dry(tr)
  if self.dryState or (GFX.mouse_cap&3)~=1 then return end
  if not self:same() or not self:validTrack(tr) or self:target()~=tr then return end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if get_tr_num(tr,"I_FXEN",0)~=1 then return self:notice("CHAIN BYPASSED") end
  local d={proj=self.proj,tr=tr,id=guid(tr),start=r.time_precise(),focus=GFX.getchar(65537)&6}
  set_tr_num(tr,"I_FXEN",0)
  self.dryState=d
  if chainState(d)~=0 then self:wet();return self:notice("CHECK FX CHAIN") end
  self:temporary(d,"rack","dry")
end
function work:wet()
  local d=self.dryState
  self.dryState=nil
  if not d then return true end
  for attempt=1,2 do
    if chainState(d)~=0 then break end
    set_tr_num(d.tr,"I_FXEN",1)
  end
  if not dryGone(d) then
    self:temporary(d,"rack","check",dryGone)
    self:notice("CHECK FX CHAIN");return false
  end
  self:temporary(d)
  return true
end
function work:dryTick(ch,now)
  local d=self.dryState
  local x,y=GFX.mouse_x,GFX.mouse_y
  if ch~=0 or (GFX.mouse_cap&3)~=1 or now-d.start>=8 or self.page~="FX" or
     x<0 or x>=GFX.w or y<0 or y>=GFX.h or GFX.getchar(65537)&d.focus~=d.focus or
     not self:same() or (r.GetPlayState()&4)~=0 or not self:validTrack(d.tr) or
     self:target()~=d.tr or guid(d.tr)~=d.id or get_tr_num(d.tr,"I_FXEN",1)~=0 then
    self:wet()
  end
end
function work:fxStar(label)
  if not label or label=="" then return end
  for i,v in ipairs(self.fxStars) do
    if v==label then table.remove(self.fxStars,i);pref("fx",table.concat(self.fxStars,"\t"));self:notice("FX UNSTARRED");return end
  end
  self.fxStars[#self.fxStars+1]=label
  pref("fx",table.concat(self.fxStars,"\t"))
  self:notice("FX FAVORITE")
end
function work:fxMenu(tr)
  local labels={"打开轨道 FX 链"}
  for _,v in ipairs(self.fxStars) do labels[#labels+1]="添加  "..v end
  for _,v in ipairs(self.fxStars) do labels[#labels+1]="取消收藏  "..v end
  local idx=self:menu(labels)
  if idx<1 then return end
  if not self:validTrack(tr) or self:target()~=tr then return self:notice("TRACK CHANGED") end
  if idx==1 then return r.TrackFX_Show(tr,0,1) end
  if idx>#self.fxStars+1 then return self:fxStar(self.fxStars[idx-1-#self.fxStars]) end
  self:insertFromLibrary(tr,self.fxStars[idx-1])
end
-- Native plug-in instances are addressed by FX GUID. Track names and plug-in
-- names may repeat, and indices move whenever the chain changes, so every
-- drag, bypass, reorder and copy re-checks the GUID before writing.
local function fxUndo(label)
  if r.Undo_OnStateChangeEx2 then r.Undo_OnStateChangeEx2(0,"MARINE - "..label,-1,-1) end
end
function work:fxGUID(tr,i)
  if not tr or not r.TrackFX_GetCount or not r.TrackFX_GetFXGUID then return nil end
  local count=r.TrackFX_GetCount(tr)
  if type(i)~="number" or i<0 or i>=count then return nil end
  local ok,id=pcall(r.TrackFX_GetFXGUID,tr,i)
  if ok and type(id)=="string" and id~="" then return id end
  return nil
end
-- Returns the single index holding this GUID; nil when missing or ambiguous.
function work:fxFind(tr,id)
  if not tr or type(id)~="string" or id=="" or not r.TrackFX_GetFXGUID then return nil end
  local count=r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  local found
  for i=0,count-1 do
    local ok,g=pcall(r.TrackFX_GetFXGUID,tr,i)
    if ok and g==id then
      if found then return nil end
      found=i
    end
  end
  return found
end
-- Resolve a remembered instance. Hosts without GUIDs fall back to the index.
function work:fxResolve(tr,id,fallback)
  if type(id)=="string" and id~="" and r.TrackFX_GetFXGUID then return self:fxFind(tr,id) end
  local count=r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  if type(fallback)=="number" and fallback>=0 and fallback<count then return fallback end
end
-- Remember an insertion gap by the GUID that follows it. An empty anchor means
-- end of chain; "?" is only used when the host exposes no GUID for that slot.
function work:fxSetAt(tr,gap)
  local c=self.cargo
  if not c or not tr or not r.TrackFX_GetCount then return end
  local count=r.TrackFX_GetCount(tr)
  if type(gap)~="number" or gap<0 or gap>count then return end
  local anchor=""
  if gap<count then anchor=self:fxGUID(tr,gap) or "?" end
  c.fxAt={trackGuid=r.GetTrackGUID and r.GetTrackGUID(tr) or "",index=gap,anchor=anchor,count=count}
  self.dropRow=tr
end
function work:fxResolveGap(tr,fxAt)
  if not tr or type(fxAt)~="table" or not r.TrackFX_GetCount then return nil,"FX CHANGED" end
  if fxAt.trackGuid~=(r.GetTrackGUID and r.GetTrackGUID(tr) or "") then return nil,"FX CHANGED" end
  local count=r.TrackFX_GetCount(tr)
  local anchor=fxAt.anchor
  if anchor=="" then return count end
  if type(anchor)=="string" and anchor~="?" and r.TrackFX_GetFXGUID then
    local idx=self:fxFind(tr,anchor)
    if idx then return idx end
    return nil,"FX CHANGED"
  end
  if fxAt.count==count and type(fxAt.index)=="number" and fxAt.index>=0 and fxAt.index<=count then
    return fxAt.index
  end
  return nil,"FX CHANGED"
end
-- Target tracks for a whole-chain preset write. PIN holds the deck to one
-- track; otherwise every selected track (multi-select in TRACKS) is a target
-- in project order, and a single selection is simply the current track.
function work:fxTargets()
  local list,seen={},{}
  local function add(t)
    if not t or not self:validTrack(t) or get_tr_num(t,"IP_TRACKNUMBER",0)<=0 then return end
    local id=guid(t)
    if id~="" then
      if seen[id] then return end
      seen[id]=true
    end
    list[#list+1]=t
  end
  if self.lock then
    add(self:lookup(self.lock))
  else
    if r.CountSelectedTracks and r.GetSelectedTrack then
      local n=r.CountSelectedTracks(0) or 0
      for i=0,n-1 do add(r.GetSelectedTrack(0,i)) end
    end
    if #list==0 then add(self:target()) end
  end
  table.sort(list,function(a,b) return get_tr_num(a,"IP_TRACKNUMBER",0)<get_tr_num(b,"IP_TRACKNUMBER",0) end)
  return list
end
function work:fxGapText(tr,gap)
  local count=tr and r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  if type(gap)~="number" or gap>=count then return "APPEND AT END" end
  return string.format("INSERT BEFORE #%02d",gap+1)
end
-- Move the instance at srcIdx so that it ends up at dest. dest is the final
-- index in the resulting chain, matching TrackFX_CopyToTrack's move behavior.
function work:fxMove(tr,srcIdx,dest)
  local count=r.TrackFX_GetCount(tr)
  if type(srcIdx)~="number" or srcIdx<0 or srcIdx>=count or
     type(dest)~="number" or dest<0 or dest>=count then return false,"FX CHANGED" end
  if srcIdx==dest then return false,"NO CHANGE" end
  local id=self:fxGUID(tr,srcIdx)
  r.TrackFX_CopyToTrack(tr,srcIdx,tr,dest,true)
  if id and self:fxFind(tr,id)~=dest then return false,"MOVE FAILED" end
  return true
end
-- Copy keeps the source instance untouched, including its parameters.
function work:fxCopy(srcTr,srcIdx,dstTr)
  local count=r.TrackFX_GetCount(srcTr)
  if type(srcIdx)~="number" or srcIdx<0 or srcIdx>=count then return false,"FX CHANGED" end
  local before=r.TrackFX_GetCount(dstTr)
  r.TrackFX_CopyToTrack(srcTr,srcIdx,dstTr,before,false)
  if r.TrackFX_GetCount(dstTr)<=before then return false,"COPY FAILED" end
  return true
end
function work:fx(tr,i,op,guid)
  if not self:same() or not self:validTrack(tr) or not r.TrackFX_GetCount then return end
  local count=r.TrackFX_GetCount(tr)
  local idx=i
  if type(guid)=="string" and guid~="" and r.TrackFX_GetFXGUID then
    idx=self:fxFind(tr,guid)
    if not idx then return self:notice("FX CHANGED") end
  end
  if type(idx)~="number" or idx<0 or idx>=count then return self:notice("FX CHANGED") end
  if op=="star" then
    local _,label=r.TrackFX_GetFXName(tr,idx,"")
    return self:fxStar(label)
  end
  if r.TrackFX_GetOffline and r.TrackFX_GetOffline(tr,idx) then return self:notice("FX OFFLINE") end
  if op=="bypass" then
    local why=self:routeWriteBlocked(tr)
    if why then return self:notice(why) end
    local on=not r.TrackFX_GetEnabled(tr,idx)
    if not self.writeModel.fxEnabled(tr,idx,on) then return self:notice("CHECK FX BYPASS") end
    fxUndo("Toggle FX")
    self:notice(on and "FX ON" or "FX BYPASS")
    return true
  else
    local floating=r.TrackFX_GetFloatingWindow and r.TrackFX_GetFloatingWindow(tr,idx)
    r.TrackFX_Show(tr,idx,floating and 2 or 3)
  end
end
function work:same()
  return not r.EnumProjects or self.proj==r.EnumProjects(-1,"")
end

function work:sync(now,compact)
  local proj=r.EnumProjects and r.EnumProjects(-1,"") or 0
  local changed=self.proj~=proj
  if not self.loaded then
    self.loaded=true
    self.fxStars={}
    for fx in pref("fx"):gmatch("[^\t]+") do self.fxStars[#self.fxStars+1]=fx end
    for i=1,8 do self.slots[i]={key=pref("user."..i),label=pref("label."..i)} end
  end
  if self.dryState and (changed or not compact or fit.focused or fit.noMeter) then self:wet() end
  if changed then
    -- Leaving a project with a temporary section loop restores that project's
    -- own range (when still open); the newly active project is never written.
    self:interruptMix()
    if self.loopTemp then self:restoreProjectLoop(self.loopTemp) end
    self.loopTemp=nil
    self:cancelMix()
    self:resetPages()
    self:stopPicker();self:clearTempo()
    self:resetNavigator()
    self.proj=proj;self.mapHit=nil
    self:cancelTap();self.msg=nil;self.hover=nil;self.pending=nil;self.undoPreview=nil
    drag_mode=nil;fit.drag=nil
    clipL,clipR,pkL,pkR,vuL,vuR=false,false,-99,-99,-99,-99
    if self.sampleIndexProjectChanged then self:sampleIndexProjectChanged() end
  end
  self:poll()
  local index=r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0) or 0
  -- Coalesce bursts from continuous native edits (fader, automation, item drag).
  if changed or self.index==nil or (self.index~=index and now>=self.nextScan) then
    self.nextScan=now+.22
    self.index=index;self:loadProject();self:scanMap()
    self.tracks={}
    if self.lock or next(self.pins) then
      local wanted={}
      local n=0
      for _,id in pairs(self.pins) do
        if not wanted[id] then wanted[id]=true;n=n+1 end
      end
      if self.lock and not wanted[self.lock] then wanted[self.lock]=true;n=n+1 end
      for j=0,r.CountTracks(0)-1 do
        local t=r.GetTrack(0,j)
        local id=guid(t)
        if wanted[id] then
          self.tracks[id]=t;n=n-1
          if n==0 then break end
        end
      end
    end
  end
  if not changed and self.loopTemp then
    self:checkSectionLoop()
    -- Temporary section loops belong to MARK and LOOP. Leaving them restores
    -- the user's range unless recording is still active.
    if self.loopTemp and self.page~="MARK" and self.page~="LOOP" then
      self:restoreSectionLoop(true)
    end
  end
  -- A comparison loop deferred by recording is restored as soon as recording
  -- stops; an active comparison owns its own temporary loop.
  if not changed and self.compareLoop then self:compareLoopTick() end
  local target=self:target()
  if self.mixDrag then self:mixTick(target) end
  if self.routingDrag and self.routingTick then self:routingTick(target) end
  if self.lastTarget~=target or changed then
    self:flushMixTap();self.lastTarget=target
    self:pageState("FX").page=0
  end
  if changed or (compact and self.page~="VU") then self.scope:close() end
end
canvas.cleanup=function(exiting)
  if fit.pointDeck then fit.pointDeck:close() end
  work:interruptMix()
  if work.listenDrag then work:cancelListenDrag() end
  if work.activeRack then work.fxRack.interrupt(work.activeRack) end
  if exiting and work.fxRack.pendingSolo then work.fxRack.resumeSolo(r.time_precise()) end
  if work.loopTemp then
    if work:same() and (r.GetPlayState()&4)==0 then work:restoreSectionLoop(true)
    else work:restoreProjectLoop(work.loopTemp) end
    work.loopTemp=nil
  end
  work.scope:close()
  work:endTrackListen()
  if work.routingCancel then work:routingCancel() end
  work:clearDrop()
  work:cancelMix()
  if work.compareLoop then work:restoreProjectLoop(work.compareLoop);work.compareLoop=nil end
  if exiting or not running then work:peakTick(true) end
  work:stopSample()
  work:saveListenSettings()
  -- Hide pauses the sample index; a real close cancels its slice work.
  if (exiting or not running) and work.sampleIndexClose then work:sampleIndexClose() end
  work:wet();work:stopPicker();work:clearTempo()
end
end
