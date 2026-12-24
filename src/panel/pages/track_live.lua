-- Expanded Track Finder. Compact tracking and its scroll position are independent.
local function button(self,x,y,w,h,name,hint,style,off)
  if name=="GO" then return focus.button(self,x,y,w,h,name,hint,"mint",off,15) end
  return focus.flat(self,x,y,w,h,name,hint,y==295 and "tab" or "ghost",style=="rose",off,14)
end
local label=focus.label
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
      if s.query=="" and not s.trackMode and not s.folder then s.mode=self.singlePage and "ALL" or "LIVE" end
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
    -- Only this project's merged overload records and finder clip flags.
    activity.clearClips()
    for _,e in ipairs(s.tracks) do e.clip,e.clipL,e.clipR=nil,nil,nil end
    if s.mode~="CLIP" then return end
  elseif action=="seek" then
    -- Checked before activity.exists: a record whose track was removed may
    -- still seek to its project position, while selection stays untouched.
    return self:seekRecordedTime(v)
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
      local ok,key=self:pick("所有类型 / All roles",{"SOURCE","BUS","RETURN"},nil,s.role,
        {"普通轨 / Source","文件夹或总分轨 / Bus","接收返回轨 / Return"})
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
  elseif action=="window" then
    if right then
      activity.clear()
      self:notice("HISTORY CLEARED")
    else
      local w=activity.cycleWindow()
      self:notice(w>0 and ("HISTORY "..w.." S") or "HISTORY OFF")
    end
  elseif action=="clear" then
    activity.clear()
    self:notice("HISTORY CLEARED")
  else
    if not activity.exists(self,v) then return self:notice("TRACK CHANGED") end
    if action=="select" then
      local order={}
      if self.shift then
        for i,e in ipairs(s.rows) do order[i]=activity.exists(self,e) and e.index or -1 end
      end
      return self:selectRecordedTrack(v.id,self.shift,order)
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

local modes={"ALL","LIVE","HOLD","RECENT","HOT","CLIP","HIST"}
local hints={"ALL TRACKS","LIVE L/R / 3 SECOND TAIL","FREEZE ROWS / METERS STAY LIVE",
  "SNAPSHOT / MOST RECENT FIRST","SNAPSHOT / HIGHEST PEAK IN LAST 3 S",
  "PEAK AT OR ABOVE 0 DBFS","RECENT SIGNAL HISTORY / SET WINDOW IN HEADER"}
local filters={"SOURCE","BUS","WITH FX","ARMED","FAV","MUTED","SELECTED","FOLDERS"}
-- Tiny transport-style symbols for signal modes, never over the legend.
local function modeIcon(i,x,cy,lit)
  local c=lit and DEEP or night.on and PERI or INDIGO
  if i==1 then
    for j=0,3 do rect(x+j%2*6,cy-5+j//2*6,4,4,c) end
  elseif i==2 then
    for j=0,4 do rect(x+j*2,cy-4+j,2,10-2*j,lit and c or night.on and MINT or TEAL) end
  elseif i==3 then
    rect(x,cy-4,3,10,c);rect(x+6,cy-4,3,10,c)
  elseif i==4 then
    frame(x,cy-5,11,11,c)
    rect(x+5,cy-3,1,4,c);rect(x+5,cy,4,1,c)
  elseif i==5 then spr("spark",x,cy-6,2,lit and c or night.on and night.gold or RASPBERRY)
  elseif i==6 then
    for j=0,2 do rect(x,cy+3-j*4,10,2,j==2 and not lit and accent() or c) end
  else
    for j,b in ipairs({4,7,10,6}) do rect(x+j*3-3,cy+5-b,2,b,c) end
  end
end
local function sidebar(self,s,c)
  local x,w,h=10,c.x-16,c.height-8
  focus.pane(x,260,w,h,true)
  local cols=h>=129 and 2 or 3
  local four=h>=245
  local items,mrows=#modes+1,0
  mrows=math.ceil(items/cols)
  local rowH=four and clamp((h-50)//8,16,44) or min(44,(h-40)//mrows)
  local top=296
  for i,v in ipairs(modes) do
    local a,b=cell(x+6,w-9,(i-1)%cols+1,cols)
    local y=top+((i-1)//cols)*rowH
    local hold=v=="HOLD"
    local style=hold and s.hold and "gold" or s.mode==v and "rose" or
      hold and s.protect and "mint" or v=="CLIP" and s.clips>0 and "gold" or "normal"
    local text=cols==3 and v=="RECENT" and "LAST" or v
    local lit=style~="normal"
    if focus.flat(self,a,y,b,rowH-5,text,hints[i],"pad",lit,false,14,nil,style)==1 then return act(self,hold and "hold" or "mode",v) end
    if rowH>=21 and b>=96 and (not fit.sideTabs or fit.sideTabs[3]>=480 and #text<=4) then
      modeIcon(i,a+8,y+(rowH-5)//2,lit)
    end
  end
  do
    local i=items
    local a,b=cell(x+6,w-9,(i-1)%cols+1,cols)
    local y=top+((i-1)//cols)*rowH
    if focus.flat(self,a,y,b,rowH-5,"CLEAR","CLEAR SIGNAL HISTORY","ghost")==1 then return act(self,"clear") end
  end
  top=top+mrows*rowH
  if four then
    local len=w//2-62
    rect(x+8,top+4,len,1,c.line)
    rect(x+w-len-8,top+4,len,1,c.line)
    spr("heart5",x+w//2-40,top+2,1,accent())
    spr("heart5",x+w//2+35,top+2,1,accent())
    label(self,"FILTERS",x+4,top-2,w-8,14,0,soft())
    top=top+14
    for i,v in ipairs(filters) do
      local a,b=cell(x+6,w-9,(i-1)%2+1,2)
      local y=top+((i-1)//2)*rowH
      local active=s.role==v or s.trackMode==v
      if focus.flat(self,a,y,b,rowH-5,v,"FILTER / "..v,"tab",active,false,14,"lamp")==1 then
        return act(self,i<=2 and "role" or "state",v)
      end
    end
    top=top+4*rowH
  end
  if h+260-top>=29 then
    local status=s.mode=="HIST" and "OBSERVED PEAK / 10 HZ POLL"
      or string.format("%d live    /    %d tracks    /    %d clip",s.live,s.count,s.clips)
    if fit.sideTabs and s.mode~="HIST" then status=string.format("%d live / %d clip",s.live,s.clips) end
    label(self,status,x+6,top,w-12,24,s.mode=="HIST" and 14 or 16,soft(),.5,true)
  end
end

local function header(c,self)
  local s,x,w=c.state,c.x,c.w
  rect(x+2,262,w-4,62,c.stripe)
  focus.marquee(x+2,w-4)
  -- Reserve the same right margin as the pager for COMPACT.
  local field=w-(fit.sideTabs and 296 or 372)-focus.compactSpace
  local k=focus.searchField(self,"finder",s.query,"Find tracks or #number...",x+6,field,"FIND TRACK / SHIFT: DIALOG")
  if k then
    if k==2 or self.shift then return act(self,"search",nil,k==2) end
    return act(self,"edit")
  end
  local hw=activity.window()
  k=button(self,fit.sideTabs and 16 or x+field+12,265,fit.sideTabs and x-32 or 66,25,hw>0 and ("HIST "..hw.."S") or "HIST OFF",
    hw>0 and "HISTORY WINDOW / CLICK: 5 15 30 OFF / RIGHT: CLEAR" or "SIGNAL HISTORY OFF / CLICK: 5 15 30 SECONDS",
    hw>0 and "rose" or "light")
  if k then return act(self,"window",nil,k==2) end
  local u=x+w-283-focus.compactSpace
  if button(self,u,265,58,25,"GO","JUMP TO TRACK","normal")==1 then return act(self,"go") end
  if button(self,u+63,265,72,25,"RESET","CLEAR FILTERS / SHOW ALL")==1 then return act(self,"reset") end
  for i=-1,1,2 do
    k=button(self,u+(i<0 and 141 or 178),265,33,25,i<0 and "A-" or "A+","FONT SIZE / RIGHT RESET")
    if k then return act(self,"size",i,k==2) end
  end
  if #s.rows<=c.rows then c:pager(self,0,0) end
  u=x+6
  local function chip(title,val,bw,tip,action,arg)
    local key=focus.flat(self,u,295,bw,25,val and "" or title,tip,"tab",val,false,14,"pick")
    if val then label(self,val,u+5,295,bw-23,25,16,primary(),.5,true) end
    u=u+bw+5
    if key then return act(self,action,arg,key==2) end
  end
  if chip("ROLE",s.role,86,"SOURCE / BUS / RETURN / RIGHT RESET","role") or
     chip("STATE",s.trackMode,102,"FILTER TRACKS / RIGHT RESET","filter",false) or
     chip("FOLDER",s.folderName,min(w-510,330),"FILTER FOLDER / RIGHT RESET","filter",true) then return true end
  k=button(self,u,295,89,25,s.gate.." DB","LIVE THRESHOLD / RIGHT RESET")
  if k then return act(self,"gate",nil,k==2) end
  if button(self,u+94,295,85,25,"CLR PK","CLEAR CLIPS AND THIS PROJECT'S OVERLOAD RECORDS","light",s.clips==0)==1 then
    return act(self,"clips")
  end
end

local function phones(x,y,color)
  rect(x-4,y-7,8,2,color)
  rect(x-6,y-5,2,2,color);rect(x+4,y-5,2,2,color)
  rect(x-8,y-3,2,8,color);rect(x+6,y-3,2,8,color)
  rect(x-6,y,4,7,color);rect(x+2,y,4,7,color)
end
local function meter(e,x,y,n,h,lvL,lvR)
  local step=6
  local l,r=lvL or e.l,lvR or e.r
  rect(x-3,y-h-3,n*step+10,2*h+6,LCDBG)
  draw_true_vu(x,n,step-1,step,y-h-1,amp_to_db(l),-99,e.clipL,"",h)
  draw_true_vu(x,n,step-1,step,y+1,amp_to_db(r),-99,e.clipR,"",h)
end

local function draw(self,s,c)
  self.rackText={}
  self.rackNext=min(self.rackNext,c.now+.06)
  local sz=focus.sizes[s.size]
  self.rackFontSize=sz
  activity.update(self,s,c)
  if sidebar(self,s,c) then return end
  local isHist=s.mode=="HIST"
  c.top,c.available=326,c.height-76-(isHist and 24 or 0)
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
    local mode=s.hold and "HOLD" or s.protect and "LOCK" or s.mode=="HIST" and "HIST 10HZ" or "L / R"
    label(self,mode,x+w-221,295,103,25,0,soft())
  end
  label(self,range,x+w-113,295,104,25,15,soft(),1,true,"lcd")
  if isHist then
    -- Peaks are observations from a 10 Hz poll, never a per-sample true peak.
    label(self,"OBSERVED PEAK / 10 HZ POLL / NOT TRUE PEAK",
      x+10,c.top+c.rows*c.rowH+2,w-20,18,13,soft(),0,true)
  end
  if n==0 then
    local msg
    if s.mode=="CLIP" then msg="No clips detected"
    elseif s.mode=="ALL" then msg="No matching tracks"
    elseif s.mode=="HIST" then
      local hw=activity.window()
      if hw<=0 then msg="History off. Click HIST OFF to enable."
      elseif not activity.cursor() then msg="No history yet. Play with history on."
      else msg="No tracks in the last "..hw.." seconds" end
    elseif s.hold then msg="No recent signals. Click LIVE to resume."
    else msg="Listening for signal...    /    ALL shows every track" end
    label(self,msg,x+8,c.top,w-16,c.available,17,soft(),.5)
    return
  end
  local right=x+w-22
  local rh=c.rowH
  local ageShift=isHist and 46 or 0
  local meterN=clamp((w-370-ageShift)//24,12,46)
  local meterX=right-230-ageShift-meterN*6
  local roleW=w>=540 and (not fit.sideTabs or fit.sideTabs[3]>=540) and 72 or 0
  local timeX,timeW=right-218,68
  local selectX=isHist and (right-268) or (right-150)
  local recording=(r.GetPlayState()&4)~=0
  local hoveringSolo=false
  for i=c.at,c.finish do
    local e=s.rows[i+1]
    local y=c.top+(i-c.at)*rh
    local cy=y+rh//2
    local valid=not e.missing and self:validTrack(e.tr)
    local selected=valid and (e.tr==c.tr or r.IsTrackSelected(e.tr))
    local picked=s.pick==i+1
    local rowHot=not self.scrollGrab and self:hit(x+4,y,right-x-4,rh,"SELECT TRACK / SHIFT RANGE")
    local hot=valid and rowHot
    if hot and self.cargo and self.cargo.kind=="SEND" and self.cargo.src~=e.tr then
      self.dropRow=e.tr
    end
    local listening=self.audition and self.audition.track==e
    if selected or hot or listening or picked then
      rect(x+3,y,right-x,rh-1,selected and PINK or picked and MINT or night.on and ICE or INDIGO,selected and .32 or picked and .21 or .14)
      rect(x+3,y,3,rh-1,accent())
    elseif i%2==0 then rect(x+3,y,right-x,rh-1,c.stripe) end
    if not valid then
      label(self,"Track removed",x+20,y,w-50,rh,16,soft())
      if isHist then
        local bh=min(rh-6,26)
        local by=cy-bh//2
        if e.hPos and button(self,timeX,by,timeW,bh,fmt_time(e.hPos),
            "SEEK TO RECORDED TIME / TRACK REMOVED","light")==1 then
          return act(self,"seek",e)
        end
      end
      if rowHot and self.left and self.x<selectX then return act(self,"select",e) end
    else
      local live=c.now-e.last<=.35
      rect(x+10,y+6,4,rh-12,e.color or accent())
      label(self,string.format("%02d",e.index+1),x+20,y,44,rh,16,soft(),0,true,"lcd")
      if hot and self.singlePage and self.x<x+63 and not self.cargo and not recording then
        self.hover="DRAG TRACK NUMBER TO SEND / CLICK TO SELECT"
        if self.left then return self:beginDrop("SEND",e.tr,nil,e.name) end
      end
      local start=x+64+min(e.depth,4)*7
      if e.folder then
        if self:folderButton(e.tr,start,cy,hot) and (self.left or self.right) then
          s.nextSample,s.pick=nil,nil
          return
        end
        start=start+18
      end
      local overload=(e.hOverload or 0)>0
      local name=(isHist and overload and "OVL " or "")..e.name
      local fading=s.mode=="LIVE" and not live and not selected
      label(self,name,start,y,meterX-roleW-12-start,rh,sz,
        (isHist and overload) and accent() or (fading and soft() or primary()),0,selected)
      if roleW>0 then
        local role=e.role or "SOURCE"
        label(self,role,meterX-roleW-9,y,roleW,rh,0,e.mute and accent() or soft())
      end
      meter(e,meterX,cy,meterN,min(8,(rh-10)//2),isHist and e.hL or nil,isHist and e.hR or nil)
      local bh=min(rh-6,26)
      local by=cy-bh//2
      if isHist then
        local color=overload and accent() or soft()
        label(self,e.hAge and string.format("%.1fs",e.hAge) or "-",right-260,y,40,rh,14,color,1,true)
        if button(self,timeX,by,timeW,bh,e.hPos and fmt_time(e.hPos) or "--:--",
            "SEEK TO OBSERVED PEAK TIME / NOT TRUE PEAK / "..(e.role or "SOURCE"),
            overload and "rose" or "light")==1 then
          return act(self,"seek",e)
        end
      else
        local value,color
        local peak=(s.mode=="HOT" or s.mode=="RECENT") and e.snap or s.mode=="CLIP" and e.clip or e.peak
        value=peak and peak>0.00001 and string.format("%.1f",amp_to_db(peak)) or "-inf"
        color=e.clip and accent() or soft()
        label(self,value,right-215,y,56,rh,16,color,1,true)
      end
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
      if hot and self.left and self.x<selectX then return act(self,"select",e) end
    end
  end
  if self.audition and not hoveringSolo then self:endTrackListen() end
end

ui.register{id="TRACK_FINDER",title="TRACK FINDER",slot="embedded",state=init,draw=draw,hit=hit}
