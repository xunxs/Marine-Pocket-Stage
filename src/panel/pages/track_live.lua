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
  return true
end
-- A range follows the displayed order, including HOT snapshots and filters.
-- Missing history rows keep their positions but cannot select a replacement.
local function selectionOrder(self,s,ids)
  if ids and #ids~=#s.rows then return end
  local order={}
  for i,e in ipairs(s.rows) do
    local live=activity.exists(self,e)
    if ids and ids[i]~=(live and e.id or false) then return end
    order[i]=live and e.index or -1
  end
  return order
end

local function numberPress(self,s,e,index)
  self:beginDrop("SEND",e.tr,nil,e.name)
  local d=self.cargo
  local at=s.offsets[1]
  local anchor,ids
  if d.shift then
    anchor,ids=self:trackAnchor(),{}
    for i,row in ipairs(s.rows) do ids[i]=activity.exists(self,row) and row.id or false end
  end
  -- Only used for a click. An actual drag still uses SEND / sidechain.
  d.selectTrack=function()
    local row=s.rows[index]
    if not self.finderOpen or at~=s.offsets[1] or not activity.exists(self,row) or row.tr~=d.src then
      return self:notice("TRACK CHANGED")
    end
    local order=ids and selectionOrder(self,s,ids)
    if ids and (not order or anchor~=self:trackAnchor()) then
      return self:notice("SELECTION CHANGED")
    end
    self:chooseTrack(row.tr,d.shift,order)
  end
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
    s.areas=nil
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
      if not locate(self,s,r.GetTrack(0,i-1)) then return end
    elseif go then return self:notice("TRACK NOT FOUND")
    else s.query=answer end
  elseif action=="edit" then
    s.pick,s.pickId=nil,nil
    self:searchStart("finder",s.query or "",{
      apply=function(v)
        s.query,s.pick,s.pickId=(tostring(v):match("^%s*(.-)%s*$")),nil,nil
        self.rackNext=nil
        activity.reset(s)
      end,
      commit=function(v,ed)
        local num=v:match("^#(%d+)$")
        if not num then
          if s.pick then
            local row=s.rows[s.pick]
            if activity.exists(self,row) and row.id==s.pickId then self:chooseTrack(row.tr,false)
            else self:notice("TRACK CHANGED") end
          end
          return
        end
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
        s.pick,s.pickId=k,s.rows[k].id
        local rows=max(1,s.visibleRows or self.rackRows or 1)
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
      return self:selectRecordedTrack(v.id,self.shift,self.shift and selectionOrder(self,s))
    elseif action=="listen" then return activity.listen(self,s,v)
    elseif action=="fx" then return r.TrackFX_Show(v.tr,0,1)
    elseif action=="route" then
      local t=activity.routes(self,s,v)
      if not t then return end
      if not locate(self,s,t) then return end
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
local function modeIcon(i,x,cy,lit,hold)
  local c=lit and ((night.on or hold) and focus.amber() or accent()) or soft()
  if i==1 then
    for j=0,3 do rect(x+j%2*6,cy-5+j//2*6,4,4,c) end
  elseif i==2 then
    for j=0,4 do rect(x+j*2,cy-4+j,2,10-2*j,lit and c or focus.signal()) end
  elseif i==3 then
    rect(x,cy-4,3,10,c);rect(x+6,cy-4,3,10,c)
  elseif i==4 then
    frame(x,cy-5,11,11,c)
    rect(x+5,cy-3,1,4,c);rect(x+5,cy,4,1,c)
  elseif i==5 then spr("spark",x,cy-6,2,lit and c or focus.amber())
  elseif i==6 then
    for j=0,2 do rect(x,cy+3-j*4,10,2,c) end
  else
    for j,b in ipairs({4,7,10,6}) do rect(x+j*3-3,cy+5-b,2,b,c) end
  end
end
local function modeKeys(self,s,x,w,top,cols,rowH,strip)
  for i,v in ipairs(modes) do
    local a,b=cell(x+6,w-9,(i-1)%cols+1,cols)
    local y=top+((i-1)//cols)*rowH
    local hold=v=="HOLD"
    local style=hold and s.hold and "gold" or s.mode==v and "rose" or "normal"
    local text=b<61 and v=="RECENT" and "LAST" or v
    local lit=style~="normal"
    local icon=not strip and rowH>=21 and b>=96
    local hint=hold and s.hold and "RESUME ROWS" or hints[i]
    if hold and s.hold and self.point then self.point:hold(a,y,b,rowH-5,s.rows) end
    if focus.flat(self,a,y,b,rowH-5,text,hint,"tab",lit,false,14,icon and "mode",style)==1 then
      return act(self,hold and "hold" or "mode",v)
    end
    -- A clip or a temporary row lock is independent of the selected view.
    if not lit and (v=="CLIP" and s.clips>0 or hold and s.protect) then
      rect(a+b-6,y+3,4,4,hold and focus.signal() or CORAL)
    end
    if icon then modeIcon(i,a+9,y+(rowH-5)//2,lit,hold) end
  end
  do
    local i=#modes+1
    local a,b=cell(x+6,w-9,(i-1)%cols+1,cols)
    local y=top+((i-1)//cols)*rowH
    if focus.flat(self,a,y,b,rowH-5,"CLEAR","CLEAR SIGNAL HISTORY","ghost")==1 then return act(self,"clear") end
  end
end

local function sidebar(self,s,c)
  local x,w,h=10,c.x-16,c.height-8
  focus.pane(x,260,w,h,true)
  local cols=h>=129 and 2 or 3
  local four=h>=245
  local mrows=math.ceil((#modes+1)/cols)
  local rowH=four and clamp((h-58)//8,16,44) or min(44,(h-40)//mrows)
  local top=296
  if cols==2 then focus.bank(x+6,top,w-9,cols,mrows,rowH) end
  if modeKeys(self,s,x,w,top,cols,rowH) then return true end
  top=top+mrows*rowH
  if four then
    focus.section(self,"FILTERS",x+8,top+2,w-16)
    top=top+19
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
    label(self,status,x+6,top,w-12,24,s.mode=="HIST" and 14 or 16,soft(),.5,true)
  end
end

local function header(c,self)
  local s,x,w=c.state,c.x,c.w
  local side,packed=c.portrait,c.packed
  local tools=side and c.top-c.pitch or 265
  rect(x+2,262,w-4,c.top-264,c.stripe)
  focus.marquee(x+2,w-4)
  local field=w-(packed and 381 or side and 213 or 372)-focus.compactSpace
  local tight=packed and w<610
  local room=field-(tight and 48 or 70)
  local k=focus.searchField(self,"finder",s.query,side and "Find tracks or #..." or "Find tracks or #number...",x+6,room,"FIND TRACK / SHIFT: DIALOG")
  if k then
    if k==2 or self.shift then return act(self,"search",nil,k==2) end
    return act(self,"edit")
  end
  if focus.areaKey(self,x+room+10,265,64,25) then return true end
  local hw=activity.window()
  local hx=packed and x+w-234 or side and x+6 or x+field+12
  k=button(self,hx,tools,side and 85 or 66,25,hw>0 and ("HIST "..hw.."S") or "HIST OFF",
    hw>0 and "HISTORY WINDOW / CLICK: 5 15 30 OFF / RIGHT: CLEAR" or "SIGNAL HISTORY OFF / CLICK: 5 15 30 SECONDS",
    hw>0 and "rose" or "light")
  if k then return act(self,"window",nil,k==2) end
  local u=side and x+field+8 or x+w-283-focus.compactSpace
  if button(self,u+(tight and 22 or 0),265,tight and 44 or 58,25,"GO","JUMP TO TRACK","normal")==1 then return act(self,"go") end
  if button(self,u+(tight and 71 or 63),265,tight and 59 or side and 67 or 72,25,"RESET","CLEAR FILTERS / SHOW ALL")==1 then return act(self,"reset") end
  local ax=packed and u+135 or side and x+94 or u+141
  for i=-1,1,2 do
    k=button(self,ax+(i<0 and 0 or side and 36 or 37),packed and 265 or tools,33,25,i<0 and "A-" or "A+","FONT SIZE / RIGHT RESET")
    if k then return act(self,"size",i,k==2) end
  end
  if side and modeKeys(self,s,x,w,265+c.pitch,8,30,true) then return true end
  local y=side and 265+2*c.pitch or 295
  u=x+6
  local function chip(title,val,bw,tip,action,arg)
    local key=focus.flat(self,u,y,bw,25,val and "" or title,tip,"tab",val,false,14,"pick")
    if val then label(self,val,u+5,y,bw-23,25,16,primary(),.5,true) end
    u=u+bw+5
    if key then return act(self,action,arg,key==2) end
  end
  if chip("ROLE",s.role,86,"SOURCE / BUS / RETURN / RIGHT RESET","role") or
     chip("STATE",s.trackMode,102,"FILTER TRACKS / RIGHT RESET","filter",false) then return true end
  local folderW=packed and hx-u-5 or side and x+w-u-7 or min(w-510,330)
  if chip("FOLDER",s.folderName,folderW,"FILTER FOLDER / RIGHT RESET","filter",true) then return true end
  if side then u,y=packed and hx+88 or x+166,tools end
  k=button(self,u,y,side and 69 or 89,25,s.gate.." DB","LIVE THRESHOLD / RIGHT RESET")
  if k then return act(self,"gate",nil,k==2) end
  if button(self,u+(side and 72 or 94),y,side and 67 or 85,25,"CLR PK","CLEAR CLIPS AND THIS PROJECT'S OVERLOAD RECORDS","light",s.clips==0)==1 then
    return act(self,"clips")
  end
end

local function phones(x,y,color)
  rect(x-4,y-7,8,2,color)
  rect(x-6,y-5,2,2,color);rect(x+4,y-5,2,2,color)
  rect(x-8,y-3,2,8,color);rect(x+6,y-3,2,8,color)
  rect(x-6,y,4,7,color);rect(x+2,y,4,7,color)
end
local function meter(e,x,y,n,step,h,lvL,lvR)
  local l,r=lvL or e.l,lvR or e.r
  -- Reclaim one pixel of padding per channel in the eight-pixel strip.
  local half=h+(h==2 and 2 or 3)
  focus.display(x-3,y-half,n*step+10,2*half,"strip")
  draw_true_vu(x,n,step-1,step,y-h-1,amp_to_db(l),-99,e.clipL,"",h)
  draw_true_vu(x,n,step-1,step,y+1,amp_to_db(r),-99,e.clipR,"",h)
end

local function draw(self,s,c)
  self.rackText={}
  self.rackNext=min(self.rackNext,c.now+.06)
  local sz=focus.sizes[s.size]
  self.rackFontSize=sz
  if self.point and self.point.seek and self.point.view.area then self:showAreaPoint(self.point.view) end
  if s.areas then return focus.areaView(self,s,c) end
  activity.update(self,s,c)
  if self.audition then activity.checkListen(self) end
  local pick=s.pick and s.rows[s.pick]
  if s.pick and (not self:searchEditing("finder") or not pick or pick.id~=s.pickId) then
    s.pick,s.pickId=nil,nil
  end
  focus.listViewport(c)
  if not c.portrait and sidebar(self,s,c) then return end
  local isHist=s.mode=="HIST"
  local stacked=c.portrait and c.w<610
  local short=c.portrait and c.height<320
  -- Close the gaps between filters in a shallow dock. The keys themselves
  -- keep the same 25 px hit areas as the portrait view.
  local compact=stacked and not short and not isHist and sz<=21
  c.pitch=short and 27 or compact and 29 or 30
  -- A wide, shallow dock can fit history beside the filters and the
  -- type keys beside Reset. Spend the recovered line on another track.
  c.packed=c.portrait and c.w>=(short and 520 or 540)
  c.top=c.portrait and 265+(c.packed and 3 or 4)*c.pitch or 326
  c.available=c.height-(c.top-260)-10-(isHist and 24 or 0)
  local extra=stacked and ((short or compact) and 19 or 22) or 15
  c.rows=clamp(c.available//(sz+extra),1,60)
  -- If the full second line costs the third row, tuck the stereo meter
  -- under the name and align the actions with the full height of the row.
  -- History always needs the separate line for the time and seek key.
  local slimRows=c.available//(sz+10)
  local slim=short and stacked and not isHist and c.rows<3 and slimRows>c.rows
  if slim then c.rows=slimRows end
  c.rowH=min(stacked and 62 or 45,c.available//c.rows)
  c.expanded,c.offsets,c.state,c.header,c.pager=true,s.offsets,s,header,focus.rackPager
  local n=#s.rows
  if self.point and self.point.seek then
    s.locate=r.GetTrackGUID(self.point.view.tr)
    self.point.seek=nil
  end
  if s.locate then
    for i,e in ipairs(s.rows) do
      if e.id==s.locate then s.offsets[1]=(i-1)//c.rows*c.rows;break end
    end
    s.locate=nil
  elseif s.visibleRows and c.rows<s.visibleRows then
    -- Unfolding the deck or enlarging type can hide the end of the page.
    -- Only follow a track that was on screen before the change.
    local at=s.offsets[1]
    local pick=self:searchEditing("finder") and s.pick
    for i=at+c.rows+1,min(n,at+s.visibleRows) do
      if pick==i or (not pick and c.tr and s.rows[i].tr==c.tr) then
        s.offsets[1]=i-c.rows
        break
      end
    end
  end
  s.visibleRows=c.rows
  if not c:begin(n) then return end
  local guard=self:trackPressGuard(s,c)
  if s.pick and (s.pick<=c.at or s.pick>c.finish+1) then s.pick,s.pickId=nil,nil end
  local x,w=c.x,c.w
  local range=focus.listCount(c.at,c.rows,n,"TRACK")
  if w>=950 then
    local mode=s.hold and "HOLD" or s.protect and "LOCK" or s.mode=="HIST" and "HIST 10HZ" or "L / R"
    label(self,mode,x+w-221,295,103,25,0,soft())
  end
  if c.packed then
    label(self,range,x+w-168,265,90,25,15,soft(),1,true,"lcd")
  else
    label(self,range,x+w-113,c.portrait and c.top-c.pitch or 295,104,25,15,soft(),1,true,"lcd")
  end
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
  local twoLines=stacked and not slim
  local infoH=twoLines and min(22,rh//2+1) or rh
  -- In a compact two-line strip keep the name at the chosen text size.
  -- The headphones, FX and I/O share the same baseline and hit area.
  if compact then infoH=min(22,rh-sz) end
  local nameH=slim and rh-10 or twoLines and rh-infoH-1 or rh
  local bh=twoLines and infoH or min(26,rh-6)
  local ageShift=isHist and 46 or 0
  -- In the side dock the number owns the full height. Line up the display
  -- bezel with the name and keep its LED resolution on the shorter strip.
  local nameX=x+(slim and 49 or 64)
  local meterStep=stacked and 4 or 6
  local meterN=stacked and clamp((right-226-ageShift-nameX)//meterStep,12,46)
    or clamp((w-370-ageShift)//24,12,46)
  local meterX=stacked and nameX+3 or right-230-ageShift-meterN*meterStep
  local meterH=slim and 2 or stacked and 4 or min(8,(rh-10)//2)
  local roleW=not slim and (stacked or w>=540) and 72 or 0
  local timeX,timeW=right-218,68
  local selectX=isHist and (right-268) or (right-150)
  local recording=(r.GetPlayState()&4)~=0
  local hoveringSolo=false
  for i=c.at,c.finish do
    local e=s.rows[i+1]
    local y=c.top+(i-c.at)*rh
    local byline=twoLines and y+nameH or y
    local cy=byline+infoH//2
    local by=cy-bh//2
    local valid=not e.missing and self:validTrack(e.tr)
    if valid and self.point then self.point:track(x+4,y,right-x-4,rh-1,e.tr,e.id) end
    local selected=valid and (e.tr==c.tr or r.IsTrackSelected(e.tr))
    local picked=s.pick==i+1
    local rowHot=not self.scrollGrab and self:hit(x+4,y,right-x-4,rh,
      not valid and "TRACK REMOVED" or self.lock and "UNPIN TO SWITCH" or "SELECT / SHIFT RANGE")
    local allowed=guard(i,e.id,rowHot)
    rowHot=rowHot and allowed
    local hot=valid and rowHot
    local receiving=hot and self.cargo and self.cargo.kind=="SEND" and self.cargo.src~=e.tr
    if receiving then
      self.dropRow=e.tr
    end
    local listening=self.audition and self.audition.track==e
    if selected or hot or listening or picked then
      focus.rowTint(x+3,y,right-x,rh-1,selected,hot)
      if picked then frame(x+3,y,right-x,rh-1,night.on and night.gold or accent(),.85,1) end
    elseif i%2==0 then rect(x+3,y,right-x,rh-1,c.stripe) end
    if not valid then
      label(self,"Track removed",x+20,y,w-50,rh,16,soft())
      if isHist then
        if e.hPos and button(self,timeX,by,timeW,bh,fmt_time(e.hPos),
            "SEEK TO RECORDED TIME / TRACK REMOVED","light")==1 and allowed then
          return act(self,"seek",e)
        end
      end
      if rowHot and self.left and self.x<selectX then return act(self,"select",e) end
    else
      local live=c.now-e.last<=.35
      local numberHot=hot and self.singlePage and self.x<nameX-1 and not self.cargo and not recording
      local sendColor=receiving and (self:sendHoverBlock(self.cargo,e.tr) and focus.amber() or focus.signal())
      if receiving then frame(x+4,y,right-x-5,rh-1,sendColor,.92,1) end
      if e.color then rect(x+10,y+6,4,rh-12,e.color) end
      label(self,string.format("%02d",e.index+1),x+20,y,nameX-x-20,rh,16,
        sendColor or numberHot and accent() or soft(),0,true,"lcd")
      if numberHot then
        self.hover="SELECT / DRAG TO SEND / "..(onMac and "CMD" or "CTRL").."+DRAG: SIDECHAIN"
        if self.left then return numberPress(self,s,e,i+1) end
      end
      local start=nameX+min(e.depth,4)*7
      if e.folder then
        if self:folderButton(e.tr,start,y+nameH//2,hot) and (self.left or self.right) then
          s.nextSample,s.pick=nil,nil
          return
        end
        start=start+18
      end
      local overload=(e.hOverload or 0)>0
      local name=(isHist and overload and "OVL " or "")..e.name
      local fading=s.mode=="LIVE" and not live and not selected
      local roleX=slim and right-220 or stacked and right-roleW or meterX-roleW-9
      label(self,name,start,y,roleX-3-start,nameH,sz,
        (isHist and overload) and accent() or (fading and soft() or primary()),0,selected)
      if roleW>0 then
        local role=e.role or "SOURCE"
        label(self,role,roleX,y,roleW,nameH,0,e.mute and accent() or soft())
      end
      meter(e,meterX,slim and y+rh-6 or cy,meterN,meterStep,meterH,isHist and e.hL or nil,isHist and e.hR or nil)
      if isHist then
        local color=overload and accent() or soft()
        label(self,e.hAge and string.format("%.1fs",e.hAge) or "-",right-260,byline,40,infoH,14,color,1,true,fit.sideTabs and "readout" or nil)
        if button(self,timeX,by,timeW,bh,e.hPos and fmt_time(e.hPos) or "--:--",
            "SEEK TO OBSERVED PEAK TIME / NOT TRUE PEAK / "..(e.role or "SOURCE"),
            overload and "rose" or "light")==1 and allowed then
          return act(self,"seek",e)
        end
      else
        local value,color
        local peak=(s.mode=="HOT" or s.mode=="RECENT") and e.snap or s.mode=="CLIP" and e.clip or e.peak
        value=peak and peak>0.00001 and work.mixDb(peak) or "-inf"
        color=e.clip and accent() or soft()
        label(self,value,right-215,byline,56,infoH,16,color,1,true,fit.sideTabs and "readout" or nil)
      end
      local reason=recording and "RECORDING" or e.mute and "TRACK MUTED" or self:routeWriteBlocked(e.tr)
      local listen=button(self,right-147,by,41,bh,"","HOLD TO SOLO / RELEASE TO END",
        "light",reason~=nil)
      if listening then rect(right-147,by,41,bh,MINT,.12) end
      phones(right-127,cy,listening and focus.signal() or reason and soft() or primary())
      if self:hit(right-147,by,41,bh) then
        if listening then hoveringSolo=true;self.hover="SOLO / RELEASE TO END"
        elseif reason then self.hover=reason end
      end
      if listen==1 and allowed then return act(self,"listen",e) end
      local fx=e.fx==0 and "FX" or e.fx>99 and "FX+" or "FX"..e.fx
      if button(self,right-101,by,50,bh,fx,"OPEN TRACK FX",e.fx>0 and "normal" or "light")==1 and allowed then
        return act(self,"fx",e)
      end
      if button(self,right-46,by,46,bh,"I/O","JUMP TO SEND / RECEIVE / FOLDER","light")==1 and allowed then
        return act(self,"route",e)
      end
      if hot and self.left and (self.x<selectX or self.y<byline) then return act(self,"select",e) end
    end
  end
  if self.audition and not hoveringSolo then self:endTrackListen() end
end

ui.register{id="TRACK_FINDER",title="TRACK FINDER",slot="embedded",state=init,draw=draw,hit=hit}
