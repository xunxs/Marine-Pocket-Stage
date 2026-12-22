-- Expanded Track Finder. Compact tracking and its scroll position are independent.
local button,label=focus.button,focus.label
local primary,soft,accent=focus.primary,focus.soft,focus.accent
local ns="MarinePocketStage4"
local function init()
  local size=tonumber(r.GetExtState(ns,"trackTextSize")) or 3
  return {size=clamp(floor(size),1,4),mode="LIVE",query="",rows={},offsets={0},gate=-48}
end
local function clear(s)
  s.query,s.role,s.folder,s.folderName,s.trackMode="",nil,nil,nil,nil
  s.mode="ALL"
end
local function locate(self,s,t)
  if self.lock then return self:notice("UNPIN TO SWITCH") end
  if not self:validTrack(t) or not self:same() then return self:notice("TRACK NOT FOUND") end
  clear(s)
  s.locate=r.GetTrackGUID(t)
  self:chooseTrack(t,false)
end
local function hit(self,s,action,v,right)
  if action=="open" then
    self:stopSample()
    local small=self:pageState("TRACKS")
    local seed=table.concat({small.query,small.folder or "",small.trackMode or ""},"\t")
    self.finderOpen=true
    if seed~=s.seed then
      clear(s)
      s.query,s.folder,s.folderName,s.trackMode=small.query,small.folder,small.folderName,small.trackMode
      if s.query=="" and not s.trackMode and not s.folder then s.mode="LIVE" end
      s.seed=seed
    else s.nextSample=nil;return end
  elseif action=="close" then
    self:endTrackListen()
    self.finderOpen=false
    return
  elseif action=="size" then
    s.size=right and 3 or clamp(s.size+v,1,#focus.sizes)
    r.SetExtState(ns,"trackTextSize",tostring(s.size),true)
    return
  elseif action=="hold" then
    if not s.hold and #s.rows==0 then return self:notice("NO TRACKS TO HOLD") end
    s.hold=not s.hold
    if not s.hold then
      if s.mode=="HOT" or s.mode=="RECENT" then s.mode="LIVE" end
      s.lockUntil,s.nextSample,s.pruneAt=nil,nil,nil
    end
    return
  elseif action=="mode" then s.mode=v
  elseif action=="reset" then clear(s)
  elseif action=="clips" then
    for _,e in ipairs(s.tracks) do e.clip,e.clipL,e.clipR=nil,nil,nil end
    if s.mode~="CLIP" then return end
  elseif action=="search" or action=="go" then
    local go=action=="go"
    local answer=right and "" or self:ask(go and "GO TO TRACK" or "FIND TRACK",
      go and "轨号 / Track number" or "轨名或 #轨号 / Name or #number",go and "" or s.query)
    if not answer then return end
    local num=answer:match(go and "^#?(%d+)$" or "^#(%d+)$")
    if num then
      local i=tonumber(num)
      if i<1 or i>r.CountTracks(0) then return self:notice("TRACK NOT FOUND") end
      locate(self,s,r.GetTrack(0,i-1))
    elseif go then return self:notice("TRACK NOT FOUND")
    else s.query=answer end
  elseif action=="edit" then
    self:searchStart("finder",s.query or "",{
      apply=function(v)
        s.query,s.pick=(tostring(v):match("^%s*(.-)%s*$")),nil
        self.rackNext=nil
        activity.reset(s)
      end,
      commit=function(v,ed)
        local num=v:match("^#(%d+)$")
        if not num then return end
        local i=tonumber(num)
        if i and i>=1 and i<=r.CountTracks(0) then
          locate(self,s,r.GetTrack(0,i-1))
        else
          s.query=ed.seed or ""
          self:notice("TRACK NOT FOUND")
          activity.reset(s)
        end
      end,
      move=function(dir)
        local n=#s.rows
        if n==0 then return end
        local k=clamp((s.pick or 0)+dir,1,n)
        s.pick=k
        local rows=max(1,self.rackRows or 1)
        s.offsets[1]=clamp(floor((k-1)/rows)*rows,0,max(0,n-rows))
        self.rackNext=nil
      end,
    })
    return
  elseif action=="role" then
    if not v and not right then
      local ok,key=self:pick("所有类型 / All roles",{"SOURCE","BUS"},nil,s.role,
        {"普通轨 / Source","文件夹或接收轨 / Bus"})
      if not ok then return end
      v=key
    end
    s.role=v~=s.role and v or nil
  elseif action=="gate" then
    local gate=-48
    if not right then
      local i=self:menu({"-60 dB","-48 dB","-36 dB","-24 dB"})
      if i==0 then return end
      gate=({-60,-48,-36,-24})[i]
    end
    if s.gate==gate then return end
    s.gate=gate
    for _,e in ipairs(s.tracks) do e.last,e.window=-math.huge,{} end
  elseif action=="filter" then
    if not self:trackFilter(v,right,s) then return end
  elseif action=="state" then s.trackMode=v~=s.trackMode and v or nil
  else
    if not activity.exists(self,v) then return self:notice("TRACK CHANGED") end
    if action=="select" then
      local order={}
      if self.shift then
        for i,e in ipairs(s.rows) do order[i]=activity.exists(self,e) and e.index or -1 end
      end
      return self:chooseTrack(v.tr,self.shift,order)
    elseif action=="listen" then return activity.listen(self,s,v)
    elseif action=="fx" then return r.TrackFX_Show(v.tr,0,1)
    elseif action=="route" then
      local t=activity.routes(self,s,v)
      if not t then return end
      locate(self,s,t)
    end
  end
  activity.reset(s)
end
local function act(self,...)
  self.rackNext=nil
  ui.hit(self,"TRACK_FINDER",...)
  return true
end

local modes={"ALL","LIVE","HOLD","RECENT","HOT","CLIP"}
local hints={"ALL TRACKS","LIVE L/R / 3 SECOND TAIL","FREEZE ROWS / METERS STAY LIVE",
  "SNAPSHOT / MOST RECENT FIRST","SNAPSHOT / HIGHEST PEAK IN LAST 3 S","PEAK AT OR ABOVE 0 DBFS"}
local filters={"SOURCE","BUS","WITH FX","ARMED","FAV","MUTED","SELECTED","FOLDERS"}
local function sidebar(self,s,c)
  local x,w,h=10,c.x-16,c.height-8
  rect(x,260,w,h,c.line)
  rect(x+1,261,w-2,h-2,c.paper)
  rect(x+2,262,w-4,30,c.stripe)
  if focus.expandButton(self,x+7,264,true) then return act(self,"close") end
  for i,height in ipairs({8,16,12,6}) do rect(x+44+i*4,284-height,2,height,i==2 and accent() or soft()) end
  px("TRACK FINDER",x+69,270,2,primary())
  local cols=h>=129 and 2 or 3
  local four=h>=245
  local rowH=min(44,(h-(four and 62 or 40))//(four and 7 or 6//cols))
  local top=296
  for i,v in ipairs(modes) do
    local a,b=cell(x+6,w-9,(i-1)%cols+1,cols)
    local y=top+((i-1)//cols)*rowH
    local hold=v=="HOLD"
    local style=hold and s.hold and "gold" or s.mode==v and "rose" or
      hold and s.protect and "mint" or v=="CLIP" and s.clips>0 and "gold" or "normal"
    local text=cols==3 and v=="RECENT" and "LAST" or v
    if button(self,a,y,b,rowH-5,text,hints[i],style)==1 then return act(self,hold and "hold" or "mode",v) end
  end
  top=top+(6//cols)*rowH
  if four then
    local len=w//2-62
    rect(x+8,top+8,len,1,c.line)
    rect(x+w-len-8,top+8,len,1,c.line)
    label(self,"FILTERS",x+4,top-2,w-8,21,0,soft())
    top=top+22
    for i,v in ipairs(filters) do
      local a,b=cell(x+6,w-9,(i-1)%2+1,2)
      local y=top+((i-1)//2)*rowH
      local active=s.role==v or s.trackMode==v
      if button(self,a,y,b,rowH-5,v,"FILTER / "..v,active and "rose" or "light")==1 then
        return act(self,i<=2 and "role" or "state",v)
      end
    end
    top=top+4*rowH
  end
  if h+260-top>=29 then
    label(self,string.format("%d live    /    %d tracks    /    %d clip",s.live,s.count,s.clips),
      x+6,top,w-12,24,16,soft(),.5,true)
  end
end

local function header(c,self)
  local s,x,w=c.state,c.x,c.w
  rect(x+2,262,w-4,62,c.stripe)
  local field=w-294
  local editing=self:searchEditing("finder")
  local k=button(self,x+6,265,field,25,"","FIND TRACK / SHIFT: DIALOG / RIGHT: CLEAR",editing and "mint" or "light")
  label(self,self:searchDisplay("finder",s.query,"Find tracks or #number..."),x+16,265,field-20,25,17,
        s.query=="" and soft() or primary())
  if k then
    if k==2 or self.shift then return act(self,"search",nil,k==2) end
    return act(self,"edit")
  end
  local u=x+field+11
  if button(self,u,265,58,25,"GO","JUMP TO TRACK","normal")==1 then return act(self,"go") end
  if button(self,u+63,265,72,25,"RESET","CLEAR FILTERS / SHOW ALL")==1 then return act(self,"reset") end
  for i=-1,1,2 do
    k=button(self,u+(i<0 and 141 or 178),265,33,25,i<0 and "A-" or "A+","FONT SIZE / RIGHT RESET")
    if k then return act(self,"size",i,k==2) end
  end
  if #s.rows<=c.rows then c:pager(self,0,0) end
  u=x+6
  local function chip(title,val,bw,tip,action,arg)
    local key=button(self,u,295,bw,25,val and "" or title,tip,val and "rose" or "light")
    if val then label(self,val,u+5,295,bw-10,25,16,DEEP,.5,true) end
    u=u+bw+5
    if key then return act(self,action,arg,key==2) end
  end
  if chip("ROLE",s.role,86,"SOURCE / BUS / RIGHT RESET","role") or
     chip("STATE",s.trackMode,102,"FILTER TRACKS / RIGHT RESET","filter",false) or
     chip("FOLDER",s.folderName,min(w-510,330),"FILTER FOLDER / RIGHT RESET","filter",true) then return true end
  k=button(self,u,295,89,25,s.gate.." DB","LIVE THRESHOLD / RIGHT RESET")
  if k then return act(self,"gate",nil,k==2) end
  if button(self,u+94,295,85,25,"CLR PK","RESET FINDER CLIPS ONLY","light",s.clips==0)==1 then
    return act(self,"clips")
  end
end

local function phones(x,y,color)
  rect(x-4,y-7,8,2,color)
  rect(x-6,y-5,2,2,color);rect(x+4,y-5,2,2,color)
  rect(x-8,y-3,2,8,color);rect(x+6,y-3,2,8,color)
  rect(x-6,y,4,7,color);rect(x+2,y,4,7,color)
end
local function meter(e,x,y,n,h)
  local step=6
  rect(x-3,y-h-3,n*step+10,2*h+6,LCDBG)
  draw_true_vu(x,n,step-1,step,y-h-1,amp_to_db(e.l),-99,e.clipL,"",h)
  draw_true_vu(x,n,step-1,step,y+1,amp_to_db(e.r),-99,e.clipR,"",h)
end

local function draw(self,s,c)
  self.rackText={}
  self.rackNext=min(self.rackNext,c.now+.06)
  local sz=focus.sizes[s.size]
  self.rackFontSize=sz
  activity.update(self,s,c)
  if sidebar(self,s,c) then return end
  c.top,c.available=326,c.height-76
  c.rows=clamp(c.available//(sz+15),1,60)
  c.rowH=min(45,c.available//c.rows)
  c.expanded,c.offsets,c.state,c.header,c.pager=true,s.offsets,s,header,focus.rackPager
  local n=#s.rows
  if s.locate then
    for i,e in ipairs(s.rows) do
      if e.id==s.locate then s.offsets[1]=(i-1)//c.rows*c.rows;break end
    end
    s.locate=nil
  end
  if not c:begin(n) then return end
  local x,w=c.x,c.w
  local range=n==0 and "0 / 0" or (c.at+1).."-"..(c.finish+1).." / "..n
  if w>=950 then
    local mode=s.hold and "HOLD" or s.protect and "LOCK" or "L / R"
    label(self,mode,x+w-221,295,103,25,0,soft())
  end
  label(self,range,x+w-113,295,104,25,15,soft(),1,true)
  if n==0 then
    local msg=s.mode=="CLIP" and "No clips detected" or s.mode=="ALL" and "No matching tracks"
      or s.hold and "No recent signals. Click LIVE to resume." or "Listening for signal...    /    ALL shows every track"
    label(self,msg,x+8,c.top,w-16,c.available,17,soft(),.5)
    return
  end
  local right=x+w-22
  local rh=c.rowH
  local meterN=clamp((w-370)//24,12,46)
  local meterX=right-230-meterN*6
  local roleW=w>=810 and 88 or 0
  local recording=(r.GetPlayState()&4)~=0
  local hoveringSolo=false
  for i=c.at,c.finish do
    local e=s.rows[i+1]
    local y=c.top+(i-c.at)*rh
    local cy=y+rh//2
    local valid=not e.missing and self:validTrack(e.tr)
    local selected=valid and (e.tr==c.tr or r.IsTrackSelected(e.tr))
    local picked=s.pick==i+1
    local hot=valid and not self.scrollGrab and self:hit(x+4,y,right-x-4,rh,"SELECT TRACK / SHIFT RANGE")
    local listening=self.audition and self.audition.track==e
    if selected or hot or listening or picked then
      rect(x+3,y,right-x,rh-1,selected and (night.on and C(83,53,86) or PINK_LL) or picked and (night.on and night.key or PINK_LL) or night.on and night.key or C(231,225,253))
      rect(x+3,y,3,rh-1,accent())
    elseif i%2==0 then rect(x+3,y,right-x,rh-1,c.stripe) end
    if not valid then
      label(self,"Track removed",x+20,y,w-50,rh,16,soft())
    else
      local live=c.now-e.last<=.35
      rect(x+10,y+6,4,rh-12,e.color or accent())
      label(self,string.format("%02d",e.index+1),x+20,y,44,rh,16,soft(),0,true)
      local start=x+64+min(e.depth,4)*7
      local name=(e.folder and "> " or "")..e.name
      local fading=s.mode=="LIVE" and not live and not selected
      label(self,name,start,y,meterX-roleW-12-start,rh,sz,fading and soft() or primary(),0,selected)
      if roleW>0 then
        local role=e.mute and "MUTE" or e.armed and "ARM" or e.folder and "FOLDER" or e.bus and "BUS" or "SOURCE"
        label(self,role,meterX-roleW-9,y,roleW,rh,0,e.mute and accent() or soft())
      end
      meter(e,meterX,cy,meterN,min(8,(rh-10)//2))
      local peak=(s.mode=="HOT" or s.mode=="RECENT") and e.snap or s.mode=="CLIP" and e.clip or e.peak
      local value=peak and peak>0.00001 and string.format("%.1f",amp_to_db(peak)) or "-inf"
      label(self,value,right-215,y,56,rh,16,e.clip and accent() or soft(),1,true)
      local bh=min(rh-6,26)
      local by=cy-bh//2
      local listen=button(self,right-147,by,41,bh,"","HOLD TO SOLO / RELEASE TO RESTORE",
        listening and "mint" or "light",recording or e.mute)
      phones(right-127,cy,listening and DEEP or recording and soft() or primary())
      if listening and self:hit(right-147,by,41,bh) then hoveringSolo=true end
      if listen==1 then return act(self,"listen",e) end
      local fx=e.fx==0 and "FX" or e.fx>99 and "FX+" or "FX"..e.fx
      if button(self,right-101,by,50,bh,fx,"OPEN TRACK FX",e.fx>0 and "normal" or "light")==1 then
        return act(self,"fx",e)
      end
      if button(self,right-46,by,46,bh,"I/O","JUMP TO SEND / RECEIVE / FOLDER","light")==1 then
        return act(self,"route",e)
      end
      if hot and self.left and self.x<right-150 then return act(self,"select",e) end
    end
  end
  if self.audition and not hoveringSolo then self:endTrackListen() end
end

ui.register{id="TRACK_FINDER",title="TRACK FINDER",slot="embedded",state=init,draw=draw,hit=hit}
