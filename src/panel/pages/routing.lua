-- Compact routing list and the expanded mixer for ordinary sends. Sends are
-- addressed by their exact send index, never by destination name: a source
-- may feed the same destination track more than once. Receives and hardware
-- outputs stay read-only until their write rules are specified separately.
local function route(self,tr,i,ns,nr)
  local kind=i<ns and 0 or i<ns+nr and -1 or 1
  local idx=i-(kind==0 and 0 or kind==-1 and ns or ns+nr)
  local dest=kind~=1 and r.GetTrackSendInfo_Value(tr,kind,idx,kind==0 and "P_DESTTRACK" or "P_SRCTRACK")
  local tag=kind==0 and "TO" or kind==-1 and "IN" or "HW"
  local label=dest and self:trackLabel(dest) or ("HARDWARE SEND "..(idx+1))
  if kind==1 and r.GetTrackSendName then
    local ok,s=r.GetTrackSendName(tr,idx)
    if ok and s and s~="" then label=s end
  end
  local mute=r.GetTrackSendInfo_Value(tr,kind,idx,"B_MUTE")==1
  return tag,label,mute,dest,kind,idx
end

local function hit(self,_,target)
  if not self.lock and self:validTrack(target) then self:jumpTrack(tostring(floor(get_tr_num(target,"IP_TRACKNUMBER",0))))
  else self:notice("UNPIN TO SWITCH") end
end

local function draw(self,state,c)
  local tr=c.tr
  local ns=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,0) or 0
  local nr=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,-1) or 0
  local nh=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,1) or 0
  c.query,c.searchTitle,c.searchTip=state.query,"FIND ROUTE","输入源轨、目标轨或输出名"
  local n,indices=c:filtered(state,ns+nr+nh,function(i)
    local tag,label,mute=route(self,tr,i,ns,nr)
    return (not state.kind or state.kind==tag) and
           (not state.mode or state.mode==(mute and "MUTED" or "ACTIVE")),label
  end)
  if not c:begin(n) then return end
  if c.wide then
    local bw=min(94,floor(c.room*.46))
    if c:filterChip("ROUTES","kind",bw,"SEND / RECEIVE / HARDWARE","所有路由 / ALL ROUTES",
                    {"TO","IN","HW"},{"发送 / SEND","接收 / RECEIVE","硬件输出 / HARDWARE"}) then return end
    if c:filterChip("STATE","mode",min(99,c.room-bw-4),"FILTER STATUS","所有状态 / ALL STATES",
                    {"ACTIVE","MUTED"}) then return end
  end
  if n==0 then return c:empty(indices and "NO MATCHES" or tr and "NO SENDS OR RECEIVES" or "SELECT A TRACK") end
  for i=c.at,c.finish do
    local real=indices and indices[i+1] or i
    local index,label,mute,target,kind,idx=route(self,tr,real,ns,nr)
    local value=mute and "MUTE" or db(r.GetTrackSendInfo_Value(tr,kind,idx,"D_VOL"))
    local color=mute and CORAL or kind==0 and c.accents[2] or kind==-1 and c.accents[1] or c.accent
    local hot,cy=c:row(i,c.wide and target and "GO TO CONNECTED TRACK",nil,index)
    c:label(cy,index,label,color,value)
    if hot and self.left and self:same() then ui.hit(self,"ROUTING",target) end
  end
end

-- Expanded ROUTING ---------------------------------------------------------
local button,label=focus.button,focus.label
local primary,soft,accent=focus.primary,focus.soft,focus.accent
local WRITE_MODES={[2]=true,[3]=true,[4]=true}
local MODE_W,MUTE_W,VOL_W,PAN_W,GAP=62,44,126,86,6
local VOL_BAR,PAN_BAR=78,56
local WHEEL_VOL_DB,WHEEL_PAN=0.5,0.05

local function trimmed(v) return (tostring(v or ""):match("^%s*(.-)%s*$")) end
local function modeName(mode)
  if mode==0 then return "POST" end
  if mode==3 then return "PRE" end
  if mode==1 then return "PRE-FX" end
  if mode==2 then return "POST-FX" end
  if mode==8 then return "PRE-RCV" end
  return "MODE "..tostring(mode)
end
local function dbText(vol)
  if not vol or vol<=0.00001 then return "-INF" end
  return string.format("%+.1f",amp_to_db(vol))
end
local function panText(pan)
  pan=pan or 0
  local pct=floor(abs(pan)*100+.5)
  if pct<1 then return "C" end
  return (pan<0 and "L" or "R")..pct
end
local function trackGuid(t)
  return t and r.GetTrackGUID and r.GetTrackGUID(t) or nil
end

-- REAPER track automation modes: 2=touch, 3=write, 4=latch. A global override
-- replaces the track mode; -1 means the track or send mode is active.
local function automationWrite(tr,idx)
  if r.GetGlobalAutomationOverride then
    local g=r.GetGlobalAutomationOverride()
    if WRITE_MODES[g] then return true end
    if g>=0 then return false end
  end
  if idx and r.GetTrackSendInfo_Value then
    local m=r.GetTrackSendInfo_Value(tr,0,idx,"I_AUTOMODE")
    if type(m)=="number" and m==floor(m) and m>=0 and m<=4 then
      return WRITE_MODES[m]==true
    end
  end
  return WRITE_MODES[get_tr_num(tr,"I_AUTOMODE",0)]==true
end

local function recordUndo(desc)
  if r.Undo_OnStateChangeEx2 then r.Undo_OnStateChangeEx2(0,"MARINE - "..desc,-1,-1) end
end

local function sendIdentity(tr,idx)
  if not tr or not r.GetTrackNumSends or not r.GetTrackSendInfo_Value then return end
  local n=r.GetTrackNumSends(tr,0)
  if idx<0 or idx>=n then return end
  local dest=r.GetTrackSendInfo_Value(tr,0,idx,"P_DESTTRACK")
  if not dest then return end
  local finger={}
  for _,k in ipairs({"I_SRCCHAN","I_DSTCHAN","I_MIDIFLAGS","I_SLOT_HINT"}) do
    finger[k]=r.GetTrackSendInfo_Value(tr,0,idx,k)
  end
  return {tr=tr,trId=trackGuid(tr),idx=idx,dest=dest,destId=trackGuid(dest),count=n,finger=finger}
end

local function identitySame(self,g)
  if not self:same() or g.proj~=self.proj then return false,"PROJECT CHANGED" end
  if not self:validTrack(g.tr) or g.trId and trackGuid(g.tr)~=g.trId then return false,"TRACK CHANGED" end
  if not self:validTrack(g.dest) or g.destId and trackGuid(g.dest)~=g.destId then return false,"TRACK CHANGED" end
  if not r.GetTrackNumSends or r.GetTrackNumSends(g.tr,0)~=g.count then return false,"SEND CHANGED" end
  if g.idx<0 or g.idx>=g.count then return false,"SEND CHANGED" end
  if r.GetTrackSendInfo_Value(g.tr,0,g.idx,"P_DESTTRACK")~=g.dest then return false,"SEND CHANGED" end
  for k,v in pairs(g.finger or {}) do
    if r.GetTrackSendInfo_Value(g.tr,0,g.idx,k)~=v then return false,"SEND CHANGED" end
  end
  return true
end

local function canWrite(self,tr,idx,dest)
  if not self:same() then return false,"PROJECT CHANGED" end
  if not self:validTrack(tr) then return false,"TRACK CHANGED" end
  if self:target()~=tr then return false,"TRACK CHANGED" end
  if not r.GetTrackNumSends or not r.GetTrackSendInfo_Value or not r.SetTrackSendInfo_Value then
    return false,"SEND EDIT UNAVAILABLE"
  end
  local n=r.GetTrackNumSends(tr,0)
  if idx<0 or idx>=n or r.GetTrackSendInfo_Value(tr,0,idx,"P_DESTTRACK")~=dest then
    return false,"SEND CHANGED"
  end
  if (r.GetPlayState()&4)~=0 then return false,"RECORDING" end
  if automationWrite(tr,idx) then return false,"AUTOMATION WRITE" end
  return true
end

local function restoreGesture(self,g)
  if not g or abs((g.value or g.original)-g.original)<1e-9 then return end
  if r.SetTrackSendInfo_Value then
    r.SetTrackSendInfo_Value(g.tr,0,g.idx,g.key,g.original)
  end
  g.value=g.original
end

local function setGestureValue(self,g,value)
  if abs(value-g.value)<1e-9 then return true end
  if not r.SetTrackSendInfo_Value then return false end
  if not r.SetTrackSendInfo_Value(g.tr,0,g.idx,g.key,value) then return false end
  g.value=value
  return true
end

local function updateDrag(self,g)
  if not g then return end
  local n=clamp((self.x-g.barX)/g.barW,0,1)
  local value
  if g.kind=="vol" then
    value=fader_norm_to_vol(n)
  else
    value=n*2-1
    if abs(value)<0.06 then value=0 end
  end
  if not setGestureValue(self,g,value) then
    local ok=identitySame(self,g)
    if ok then restoreGesture(self,g) end
    self.routingDrag=nil
    self:notice("SEND EDIT FAILED")
    self.rackNext=nil
  end
end

local function beginDrag(self,tr,idx,dest,which,barX,barW)
  local ok,why=canWrite(self,tr,idx,dest)
  if not ok then return false,why end
  local id=sendIdentity(tr,idx)
  if not id then return false,"SEND CHANGED" end
  local key=which=="vol" and "D_VOL" or "D_PAN"
  local original=r.GetTrackSendInfo_Value(tr,0,idx,key)
  if original==nil then return false,"SEND EDIT FAILED" end
  local g={proj=self.proj,tr=id.tr,trId=id.trId,dest=id.dest,destId=id.destId,
    idx=id.idx,count=id.count,finger=id.finger,kind=which,key=key,
    barX=barX,barW=barW,original=original,value=original}
  self.routingDrag=g
  return true
end

local function commitGesture(self,g)
  self.routingDrag=nil
  local ok,why=identitySame(self,g)
  if not ok then self:notice(why);self.rackNext=nil;return end
  if self:target()~=g.tr then
    restoreGesture(self,g);self:notice("TRACK CHANGED");self.rackNext=nil;return
  end
  if (r.GetPlayState()&4)~=0 then
    restoreGesture(self,g);self:notice("RECORDING");self.rackNext=nil;return
  end
  if automationWrite(g.tr,g.idx) then
    restoreGesture(self,g);self:notice("AUTOMATION WRITE");self.rackNext=nil;return
  end
  if abs(g.value-g.original)>1e-9 then
    if g.kind=="vol" then
      recordUndo("Send volume")
      self:notice("SEND VOL "..dbText(g.value))
    else
      recordUndo("Send pan")
      self:notice("SEND PAN "..panText(g.value))
    end
  end
  self.rackNext=nil
end

function work:routingTick(tr)
  local g=self.routingDrag
  if not g then return end
  if not self:same() or g.proj~=self.proj then
    self.routingDrag=nil;self.rackNext=nil;return
  end
  local ok,why=identitySame(self,g)
  if not ok then
    self.routingDrag=nil;self:notice(why);self.rackNext=nil;return
  end
  if g.tr~=tr or self:target()~=g.tr then
    restoreGesture(self,g);self.routingDrag=nil;self:notice("TRACK CHANGED");self.rackNext=nil;return
  end
  if (r.GetPlayState()&4)~=0 then
    restoreGesture(self,g);self.routingDrag=nil;self:notice("RECORDING");self.rackNext=nil;return
  end
  if automationWrite(g.tr,g.idx) then
    restoreGesture(self,g);self.routingDrag=nil;self:notice("AUTOMATION WRITE");self.rackNext=nil;return
  end
  if not self.down then commitGesture(self,g);return end
  updateDrag(self,g)
end

function work:routingCancel()
  local g=self.routingDrag
  if not g then return false end
  self.routingDrag=nil
  local ok,why=identitySame(self,g)
  if ok then
    restoreGesture(self,g)
    self:notice("SEND EDIT CANCELLED")
  else
    self:notice(why)
  end
  self.rackNext=nil
  return true
end

local function writeImmediate(self,tr,idx,dest,key,value,desc,msg)
  local ok,why=canWrite(self,tr,idx,dest)
  if not ok then self:notice(why);return false end
  local old=r.GetTrackSendInfo_Value(tr,0,idx,key)
  if type(old)=="number" and abs(old-value)<1e-9 then return false end
  if not r.SetTrackSendInfo_Value(tr,0,idx,key,value) then
    self:notice("SEND EDIT FAILED");return false
  end
  recordUndo(desc)
  self:notice(msg)
  self.rackNext=nil
  return true
end

local function closeWide(self,s)
  if self.routingDrag then self:routingCancel() end
  if self:searchEditing("routing_wide") then self:searchStop() end
  s.open=false
  self.rackNext=nil
end

local function setQuery(self,s,v)
  s.query=trimmed(v)
  s.index=nil
  s.offsets[2]=0
  self.rackNext=nil
end

-- One shared layout for drawing, hit testing and wheel focus.
local function controls(right)
  local panX=right-2-(MODE_W+MUTE_W+VOL_W+PAN_W+GAP*3)
  local volX=panX+PAN_W+GAP
  local muteX=volX+VOL_W+GAP
  local modeX=muteX+MUTE_W+GAP
  return panX,volX,muteX,modeX
end

local function sidebarWide(self,s,c)
  local x,y,w,h=10,260,c.x-16,c.height-8
  if w<30 or h<24 then return false end
  rect(x,y,w,h,c.line)
  rect(x+1,y+1,w-2,h-2,c.paper)
  rect(x+2,y+2,w-4,30,c.stripe)
  if focus.expandButton(self,x+7,y+4,true) then closeWide(self,s);return true end
  for i,v in ipairs({8,16,12,6}) do rect(x+44+i*4,y+24-v,2,v,i==2 and accent() or soft()) end
  px("ROUTING",x+69,y+10,2,primary())
  local tr=c.tr
  local top=y+40
  if tr then
    label(self,string.format("%02d   %s",floor(get_tr_num(tr,"IP_TRACKNUMBER",0)),self:trackLabel(tr)),
      x+8,top,w-16,26,16,primary(),0,true)
    top=top+28
    label(self,string.format("%d SEND / %d RECEIVE / %d HW",c.ns or 0,c.nr or 0,c.nh or 0),
      x+8,top,w-16,22,14,soft(),0,true)
    top=top+28
  else
    label(self,"SELECT A TRACK",x+8,top,w-16,26,16,soft(),.5)
    top=top+28
  end
  if h>=206 then
    rect(x+8,top,w-16,1,c.line)
    top=top+10
    local lines={"CLICK TRACK NAME: JUMP","DRAG / WHEEL: SEND VOLUME AND PAN",
      "CLICK: MUTE / SEND MODE","RIGHT CLICK BAR: RESET","RECEIVE AND HW: VIEW ONLY"}
    for i,line in ipairs(lines) do
      label(self,line,x+8,top+(i-1)*20,w-16,20,14,soft())
    end
  end
  return false
end

local function headerWide(c,self)
  local s=c.state
  local x,w=c.x,c.w
  rect(x+2,262,w-4,62,c.stripe)
  local search=w-300
  local editing=self:searchEditing("routing_wide")
  local k=button(self,x+6,265,search,25,"","SEARCH ROUTES / RIGHT: CLEAR","light")
  label(self,self:searchDisplay("routing_wide",s.query,"Find routes..."),x+15,265,search-19,25,17,
    s.query~="" and primary() or soft())
  if k then
    if k==2 then setQuery(self,s,"")
    else
      self:searchStart("routing_wide",s.query or "",{
        apply=function(v) setQuery(self,s,v) end,
      })
    end
    return true
  end
  local u=x+search+11
  if button(self,u,265,62,25,"RESET","CLEAR SEARCH AND FILTERS")==1 then
    s.query,s.kind,s.mode="",nil,nil
    s.index=nil
    s.offsets[2]=0
    self.rackNext=nil
    return true
  end
  if (c.total or 0)<=c.rows then c:pager(self,0,0) end
  u=x+6
  local bw=min(94,floor((w-20)*.28))
  local routeName=s.kind=="TO" and "SEND" or s.kind=="IN" and "RECEIVE" or s.kind=="HW" and "HARDWARE"
  k=button(self,u,295,bw,25,routeName or "ROUTES","FILTER ROUTES / RIGHT RESET",routeName and "rose" or "light")
  if k then
    if k==2 then s.kind=nil
    else
      local ok,v=self:pick("所有路由 / ALL ROUTES",{"TO","IN","HW"},nil,s.kind,
        {"发送 / SEND","接收 / RECEIVE","硬件输出 / HARDWARE"})
      if ok then s.kind=v end
    end
    s.index=nil;s.offsets[2]=0;self.rackNext=nil
    return true
  end
  u=u+bw+5
  local stateName=s.mode=="ACTIVE" and "ACTIVE" or s.mode=="MUTED" and "MUTED"
  k=button(self,u,295,84,25,stateName or "STATE","FILTER STATUS / RIGHT RESET",stateName and "rose" or "light")
  if k then
    if k==2 then s.mode=nil
    else
      local ok,v=self:pick("所有状态 / ALL STATES",{"ACTIVE","MUTED"},nil,s.mode,
        {"未静音 / ACTIVE","已静音 / MUTED"})
      if ok then s.mode=v end
    end
    s.index=nil;s.offsets[2]=0;self.rackNext=nil
    return true
  end
  if w>=560 then
    label(self,string.format("%d SEND  /  %d RECEIVE  /  %d HW",c.ns or 0,c.nr or 0,c.nh or 0),
      u+90,295,w-(u-x)-104,25,14,soft(),1,true)
  end
end

local function wideHit(self,s,action,value,right)
  if action=="open" then
    self:stopSample()
    s.open=true
    self.catalogOpen=false
    if self:searchEditing("routing_wide") then self:searchStop() end
    self.rackNext=nil
    return
  elseif action=="close" then
    closeWide(self,s)
    return
  elseif action=="jump" then
    if self.lock then return self:notice("UNPIN TO SWITCH") end
    if self:validTrack(value) then
      self:jumpTrack(tostring(floor(get_tr_num(value,"IP_TRACKNUMBER",0))))
    else self:notice("TRACK NOT FOUND") end
    return
  elseif action=="start" then
    local v=value
    local ok,why=beginDrag(self,v.tr,v.idx,v.dest,v.which,v.barX,v.barW)
    if not ok then return self:notice(why) end
    updateDrag(self,self.routingDrag)
    return
  elseif action=="mute" then
    local v=value
    local nv=v.mute and 0 or 1
    writeImmediate(self,v.tr,v.idx,v.dest,"B_MUTE",nv,"Send mute",nv==1 and "SEND MUTED" or "SEND UNMUTED")
    return
  elseif action=="mode" or action=="modeMenu" then
    local v=value
    local mode=v.mode
    if action=="modeMenu" then
      local keys,names={0,3,1},{"推子后（Post-Fader）","推子前（Pre-Fader）","FX 前（Pre-FX）"}
      for i,k in ipairs(keys) do if k==mode then names[i]="• "..names[i] end end
      local i=self:menu(names)
      if not i or i<1 or not keys[i] then return end
      mode=keys[i]
    else
      mode=mode==0 and 3 or 0
    end
    if mode==v.mode then return end
    writeImmediate(self,v.tr,v.idx,v.dest,"I_SENDMODE",mode,"Send mode","SEND MODE "..modeName(mode))
    return
  elseif action=="volReset" or action=="panReset" then
    local v=value
    local ok,why=canWrite(self,v.tr,v.idx,v.dest)
    if not ok then return self:notice(why) end
    if action=="volReset" then
      writeImmediate(self,v.tr,v.idx,v.dest,"D_VOL",1,"Send volume","SEND VOL "..dbText(1))
    else
      writeImmediate(self,v.tr,v.idx,v.dest,"D_PAN",0,"Send pan","SEND PAN C")
    end
    return
  elseif action=="wheelVol" or action=="wheelPan" then
    local v=value
    local ok,why=canWrite(self,v.tr,v.idx,v.dest)
    if not ok then return self:notice(why) end
    if action=="wheelVol" then
      local cur=r.GetTrackSendInfo_Value(v.tr,0,v.idx,"D_VOL") or 1
      local curdb=cur>0.00001 and amp_to_db(cur) or FADER_MIN
      if curdb<FADER_MIN then curdb=FADER_MIN end
      local ndb=clamp(curdb+v.dir*WHEEL_VOL_DB,FADER_MIN,FADER_MAX)
      local nv=ndb<=FADER_MIN+1e-6 and 0 or db_to_amp(ndb)
      writeImmediate(self,v.tr,v.idx,v.dest,"D_VOL",nv,"Send volume","SEND VOL "..dbText(nv))
    else
      local cur=r.GetTrackSendInfo_Value(v.tr,0,v.idx,"D_PAN") or 0
      local np=clamp(cur+v.dir*WHEEL_PAN,-1,1)
      if abs(np)<0.03 then np=0 end
      writeImmediate(self,v.tr,v.idx,v.dest,"D_PAN",np,"Send pan","SEND PAN "..panText(np))
    end
    return
  end
end

local function drawWide(self,s,c)
  self.rackText={}
  self.rackFontSize=focus.sizes[2]
  local tr=c.tr
  if c.changed then s.offsets[2]=0 end
  local ns=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,0) or 0
  local nr=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,-1) or 0
  local nh=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,1) or 0
  c.ns,c.nr,c.nh=ns,nr,nh
  local total=ns+nr+nh
  local n,indices=c:filtered(s,total,function(i)
    local tag,labelStr,mute=route(self,tr,i,ns,nr)
    return (not s.kind or s.kind==tag) and
           (not s.mode or s.mode==(mute and "MUTED" or "ACTIVE")),labelStr
  end)
  c.total=n
  if sidebarWide(self,s,c) then return end
  c.top,c.available=326,c.height-76
  c.rows=clamp(c.available//38,1,60)
  c.rowH=min(42,c.available//c.rows)
  c.state,c.header,c.pager,c.expanded,c.offsets=s,headerWide,focus.rackPager,true,s.offsets
  local last=max(0,n-c.rows)
  local right=c.x+c.w-(last>0 and 16 or 0)
  local wheel=self.wheel
  local suppress=false
  if wheel~=0 and tr and n>0 and self.y>=c.top and self.y<c.top+c.rows*c.rowH and
     self.x>=c.x and self.x<c.x+c.w then
    local at=clamp(s.offsets[2] or 0,0,last)
    local rw=floor((self.y-c.top)/c.rowH)
    local i=at+rw
    if i>=0 and i<n then
      local real=indices and indices[i+1] or i
      local _,_,_,_,kind=route(self,tr,real,ns,nr)
      if kind==0 then
        local panX,volX=controls(right)
        suppress=(self.x>=volX and self.x<volX+VOL_BAR) or (self.x>=panX and self.x<panX+PAN_BAR)
      end
    end
  end
  if suppress then self.wheel=0 end
  local ok=c:begin(n)
  if suppress then self.wheel=wheel end
  if not ok then return end
  if n==0 then
    local msg=not tr and "SELECT A TRACK" or total==0 and "NO SENDS OR RECEIVES" or "NO MATCHES"
    label(self,msg,c.x+8,c.top,c.w-16,c.available,17,soft(),.5)
    return
  end
  local rh=c.rowH
  right=c.right
  local panX,volX,muteX,modeX=controls(right)
  local ctrlX=panX
  local bh=min(24,rh-6)
  local nameX=c.x+42
  local nameW=ctrlX-8-nameX
  local busy=self.routingDrag~=nil
  for i=c.at,c.finish do
    local real=indices and indices[i+1] or i
    local tag,labelStr,mute,dest,kind,idx=route(self,tr,real,ns,nr)
    local y=c.top+(i-c.at)*rh
    local cy=y+rh//2
    local by=cy-bh//2
    local color=mute and CORAL or kind==0 and c.accents[2] or kind==-1 and c.accents[1] or c.accent
    local nameHot=dest and nameW>12 and self:hit(nameX,y,nameW,rh,
      self.lock and "UNPIN TO SWITCH" or "GO TO CONNECTED TRACK")
    if nameHot then
      rect(c.x+3,y,right-c.x-2,rh-1,night.on and night.key or PINK_LL)
    elseif i%2==0 then
      rect(c.x+3,y,right-c.x-2,rh-1,c.stripe)
    end
    rect(c.x+7,cy-5,3,11,color)
    label(self,tag,c.x+14,y,26,rh,0,kind==0 and (night.on and MINT or INDIGO) or
      kind==-1 and (night.on and PINK or RASPBERRY) or c.accent)
    label(self,labelStr,nameX,y,nameW,rh,16,dest and primary() or soft())
    if nameHot and self.left and self:same() and not busy then
      ui.hit(self,"ROUTING_WIDE","jump",dest)
      return
    end
    if kind==0 then
      local vol=r.GetTrackSendInfo_Value(tr,0,idx,"D_VOL") or 1
      local pan=r.GetTrackSendInfo_Value(tr,0,idx,"D_PAN") or 0
      local mode=r.GetTrackSendInfo_Value(tr,0,idx,"I_SENDMODE") or 0
      local k=button(self,muteX,by,MUTE_W,bh,"MUTE","MUTE / UNMUTE SEND",mute and "rose" or "light")
      if k==1 and not busy then
        ui.hit(self,"ROUTING_WIDE","mute",{tr=tr,idx=idx,dest=dest,mute=mute})
        return
      end
      k=button(self,modeX,by,MODE_W,bh,modeName(mode),
        "CLICK: POST / PRE FADER / RIGHT: CHOOSE MODE",mode==0 and "light" or "indigo")
      if not busy and k==1 then
        ui.hit(self,"ROUTING_WIDE","mode",{tr=tr,idx=idx,dest=dest,mode=mode})
        return
      elseif not busy and k==2 then
        ui.hit(self,"ROUTING_WIDE","modeMenu",{tr=tr,idx=idx,dest=dest,mode=mode})
        return
      end
      local nVol=fader_vol_to_norm(vol)
      local hotVol=self:hit(volX,y+2,VOL_BAR,rh-4,"SEND VOLUME / DRAG OR WHEEL / RIGHT: 0 DB")
      rect(volX,cy-3,VOL_BAR,6,night.on and night.edge or BORDER_LAV)
      local fill=floor(nVol*VOL_BAR+.5)
      if fill>0 then rect(volX,cy-3,fill,6,night.on and MINT or INDIGO) end
      rect(volX+clamp(fill-2,0,VOL_BAR-4),cy-6,4,12,hotVol and accent() or primary())
      label(self,dbText(vol),volX+VOL_BAR+4,y,VOL_W-VOL_BAR-4,rh,14,primary(),1,true)
      local nPan=(clamp(pan,-1,1)+1)/2
      local hotPan=self:hit(panX,y+2,PAN_BAR,rh-4,"SEND PAN / DRAG OR WHEEL / RIGHT: CENTER")
      rect(panX,cy-3,PAN_BAR,6,night.on and night.edge or BORDER_LAV)
      local pfill=floor(nPan*PAN_BAR+.5)
      rect(panX+pfill-1,cy-5,2,10,primary())
      rect(panX+PAN_BAR//2,cy-4,1,8,soft(),.6)
      label(self,panText(pan),panX+PAN_BAR+2,y,PAN_W-PAN_BAR-2,rh,14,primary(),1,true)
      if not busy and hotVol then
        if self.right then
          ui.hit(self,"ROUTING_WIDE","volReset",{tr=tr,idx=idx,dest=dest})
          return
        elseif self.left then
          ui.hit(self,"ROUTING_WIDE","start",{tr=tr,idx=idx,dest=dest,which="vol",barX=volX,barW=VOL_BAR})
          return
        elseif wheel~=0 then
          ui.hit(self,"ROUTING_WIDE","wheelVol",{tr=tr,idx=idx,dest=dest,dir=wheel>0 and 1 or -1})
          return
        end
      end
      if not busy and hotPan then
        if self.right then
          ui.hit(self,"ROUTING_WIDE","panReset",{tr=tr,idx=idx,dest=dest})
          return
        elseif self.left then
          ui.hit(self,"ROUTING_WIDE","start",{tr=tr,idx=idx,dest=dest,which="pan",barX=panX,barW=PAN_BAR})
          return
        elseif wheel~=0 then
          ui.hit(self,"ROUTING_WIDE","wheelPan",{tr=tr,idx=idx,dest=dest,dir=wheel>0 and 1 or -1})
          return
        end
      end
    else
      local vol=r.GetTrackSendInfo_Value(tr,kind,idx,"D_VOL") or 1
      local pan=r.GetTrackSendInfo_Value(tr,kind,idx,"D_PAN") or 0
      local mode=kind==-1 and r.GetTrackSendInfo_Value(tr,kind,idx,"I_SENDMODE") or nil
      local txt="VOL "..dbText(vol).."  PAN "..panText(pan)
      if mode then txt=txt.."  "..modeName(mode) end
      if mute then txt="MUTE  "..txt end
      self:hit(ctrlX,y+2,right-ctrlX-2,rh-4,"READ ONLY / VIEW")
      label(self,txt,ctrlX,y,right-ctrlX-2,rh,14,soft(),1,true)
    end
  end
end

local function initWide()
  return {open=false,offsets={[2]=0},query="",kind=nil,mode=nil}
end

ui.register{id="ROUTING",title="ROUTING",slot="embedded",state=function() return {query=""} end,draw=draw,hit=hit}
ui.register{id="ROUTING_WIDE",title="ROUTING",slot="embedded",state=initWide,draw=drawWide,hit=wideHit}
