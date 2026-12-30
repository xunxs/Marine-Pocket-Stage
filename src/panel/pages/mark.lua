-- Bottom strip shared by both views: switch between native markers and
-- project regions without touching either. Region view also pages regions and
-- names the section under the playhead.
local function viewBar(self,state,ctx)
  local x,w,st=ctx.x,ctx.w,ctx.st
  local y,h=235,13
  local tabW=w>=360 and 80 or 62
  local regionView=state.view=="region"
  local markers=(fit.legends and "MRK " or "MARKS ")..#self.marks
  local regions=(fit.legends and "RGN " or "REGIONS ")..#self.regions
  local k=self:key(x,y,tabW,h,markers,not regionView and "gold" or "normal","SHOW MARKERS",false,24)
  if k==1 and regionView then state.view="mark" end
  k=self:key(x+tabW+3,y,tabW,h,regions,regionView and "gold" or "normal","SHOW REGIONS",false,24)
  if k==1 and not regionView then
    state.view="region"
    local cur=self:currentSection(st.pos)
    if cur then state.rpage=floor((self:sectionOrd(cur)-1)/2) end
  end
  local cur=self:currentSection(st.pos)
  local ord=cur and self:sectionOrd(cur)
  local mx=x+2*tabW+9
  if not regionView then
    if fit.legends then
      local now=cur and ("NOW "..ord.."/"..#self.regions.."  "..cur.text) or #self.regions>0 and "GAP" or ""
      return self:text(now,mx,y+4,x+w-mx,cur and YELLOW_L or LAV)
    end
    if x+w-mx>24 then
      if cur then
        local tag="NOW "..ord.."/"..#self.regions
        px(tag,mx,y+4,1,YELLOW_L)
        local room=x+w-mx-px_w(tag,1)-6
        if room>10 then self:text(cur.text,mx+px_w(tag,1)+6,y+4,room,IVORY) end
      elseif #self.regions>0 then
        px("GAP",mx,y+4,1,LAV)
      end
    end
    return
  end
  local pgX=x+w-92
  local room=pgX-mx-4
  -- In a small window the highlighted region already marks the current
  -- section. Leave the page indicator as the only counter by the arrows.
  if room>24 and not fit.legends then
    if #self.regions==0 then px("NO REGIONS",mx,y+4,1,LAV)
    elseif cur then
      local tag="NOW "..ord.."/"..#self.regions
      px(tag,mx,y+4,1,YELLOW_L)
      local left=room-px_w(tag,1)-6
      if left>10 then self:text(cur.text,mx+px_w(tag,1)+6,y+4,left,IVORY) end
    else px("GAP",mx,y+4,1,LAV) end
  end
  local count=#self.regions
  local last=max(0,math.ceil(count/2)-1)
  state.rpage=clamp(state.rpage,0,last)
  local q=self:key(pgX,y,24,h,"<","normal",nil,state.rpage==0,24)
  if q==1 then state.rpage=clamp(state.rpage-1,0,last) end
  q=self:key(pgX+26,y,40,h,(state.rpage+1).."/"..(last+1),"normal","PAGE AT PLAYHEAD",false,24)
  if q==1 and cur then state.rpage=floor((ord-1)/2) end
  q=self:key(pgX+68,y,24,h,">","normal",nil,state.rpage>=last,24)
  if q==1 then state.rpage=clamp(state.rpage+1,0,last) end
end

local function drawRegions(self,state,ctx)
  local x,w,st=ctx.x,ctx.w,ctx.st
  local count=#self.regions
  local last=max(0,math.ceil(count/2)-1)
  if self:hit(x,192,w,43) and self.wheel~=0 then
    state.rpage=state.rpage+(self.wheel>0 and -1 or 1)
  end
  state.rpage=clamp(state.rpage,0,last)
  local ctrl=w<320 and 91 or 112
  local col=x+w-ctrl
  local cur=self:currentSection(st.pos)
  for j=1,2 do
    local i=2*state.rpage+j
    local v=self.regions[i]
    local y=194+(j-1)*21
    if v then
      local isCur=v==cur
      local tag=fit.legends and (v.text.." / ") or ""
      local tip="R"..v.num.."  "..tag..fmt_time(v.a).."-"..fmt_time(v.b).."  "..v.bars.." BARS / CLICK GO / RIGHT MENU"
      local hot=self:hit(x,y,col-x-5,19,tip)
      if self.point then self.point:mark(x,y,col-x-5,19,"region",v) end
      glass:cue(x,y,col-x-5,isCur,hot)
      rect(x,y,3,19,isCur and YELLOW or v.color)
      local tx=x+7
      local bars=v.bars.."B"
      if fit.legends then
        -- Keep a readable name beside the start time. Hover or the native
        -- context menu still gives both exact endpoints and the bar count.
        local start=fmt_time(v.a):match("^[^.]+")
        local timeW=max(50,px_w(start,1)*2)
        self:text(start,tx,y+6,timeW,isCur and YELLOW_L or ICE)
        self:text(v.text,tx+timeW+3,y+6,col-tx-timeW-16,isCur and YELLOW_L or IVORY)
      else
        local span=fmt_time(v.a).."-"..fmt_time(v.b)
        px(span,tx,y+6,1,isCur and YELLOW_L or ICE)
        local bx=tx+px_w(span,1)+6
        px(bars,bx,y+6,1,isCur and YELLOW_L or PERI)
        local nx=bx+px_w(bars,1)+7
        self:text(v.text,nx,y+6,col-nx-8,isCur and YELLOW_L or IVORY)
      end
      if isCur then rect(col-10,y+4,5,11,YELLOW) end
      if hot and self.wheel==0 and (self.left or self.right) then
        if self.right then
          local k=self:menu({"跳转到起点","循环整段","查看完整段落"})
          if k==1 then self:gotoSection(v,st)
          elseif k==2 then self:loopSection(v,st)
          elseif k==3 then
            r.MB("段落 "..v.text.."\n\n"..fmt_time(v.a).." - "..fmt_time(v.b).."\n"..v.bars.." 小节  ·  第 "..i.." / "..count.." 段","MARINE  /  REGION",0)
          end
        else self:gotoSection(v,st) end
      end
    else
      if count==0 then self:text(j==1 and "NO REGIONS" or "ADD REGIONS IN REAPER",x+5,y+6,col-x-10,j==1 and ICE or LAV) end
    end
  end
  local half=floor(ctrl/2)-1
  local lock=st.recing and "recording"
  local k=self:key(col,194,half,19,"PREV","normal","PREV SECTION",lock)
  if k==1 then self:sectionGo(-1,st) end
  k=self:key(col+half+3,194,ctrl-half-3,19,"NEXT","normal","NEXT SECTION",lock)
  if k==1 then self:sectionGo(1,st) end
  local temp=self.loopTemp
  local here=temp and cur and temp.num==cur.num and abs(temp.a-cur.a)<1e-7 and abs(temp.b-cur.b)<1e-7
  k=self:key(col,215,half,19,"LOOP",here and "gold" or "normal","LOOP CURRENT SECTION / AGAIN: RESTORE",lock)
  if k==1 then self:loopSection(nil,st) end
  k=self:key(col+half+3,215,ctrl-half-3,19,"ORIG",temp and "gold" or "normal","RESTORE YOUR LOOP",lock)
  if k==1 then self:restoreSectionLoop() end
  viewBar(self,state,ctx)
end

local function drawMarks(self,state,ctx)
  local x,w,st=ctx.x,ctx.w,ctx.st
  local count=#self.marks
  local last=max(0,math.ceil(count/2)-1)
  if self:hit(x,192,w,43) and self.wheel~=0 then
    state.page=state.page+(self.wheel>0 and -1 or 1)
  end
  state.page=clamp(state.page,0,last)
  local ctrl=w<320 and 91 or 112
  local col=x+w-ctrl
  local current
  for i,m in ipairs(self.marks) do if m.a>st.pos+.0001 then break end;current=i end
  -- Size both rows together. On the smallest LCD keep the time and the
  -- name in exactly the same columns as REGIONS. The full ID is in the hint.
  local room=keyRoom(x,col-x-5)
  local tiny=fit.legends and room<128
  local times,idw,timeW={},0,tiny and 50 or 0
  for j=1,2 do
    local m=self.marks[2*state.page+j]
    if m then
      local time=fmt_time(m.a)
      if tiny or (fit.legends and fit.slim) then time=time:match("^[^.]+") end
      times[j]=time
      local factor=fit.legends and (tiny and 2 or 1.15) or 1
      if not tiny then idw=max(idw,math.ceil(px_w(tostring(m.num),1)*factor)+7) end
      timeW=max(timeW,math.ceil(px_w(time,1)*factor))
    end
  end
  if idw+timeW+68>col-x then idw=0 end
  for j=1,2 do
    local i=2*state.page+j
    local m=self.marks[i]
    local y=194+(j-1)*21
    if m then
      local tip="M"..m.num.."  "..fmt_time(m.a)..(m.label~="" and "  "..m.label or "").." / GO / SHIFT PLAY / RIGHT MENU"
      local hot=self:hit(x,y,col-x-5,19,tip)
      if self.point then self.point:mark(x,y,col-x-5,19,"marker",m) end
      local active=i==current
      glass:cue(x,y,col-x-5,active,hot)
      rect(x,y,3,19,m.color)
      local hue=active and YELLOW_L or ICE
      if idw>0 and not fit:letter(tostring(m.num),x+5,y,idw-5,19,8,hue,1) then
        px_r(tostring(m.num),x+idw,y+6,1,hue)
      end
      local tx=x+idw+7
      self:text(times[j],tx,y+6,timeW,active and YELLOW_L or ICE)
      local start=tx+timeW+(tiny and 3 or 7)
      self:text(m.text,start,y+6,col-start-13,active and YELLOW_L or m.label~="" and IVORY or LAV)
      if active then rect(col-10,y+4,5,11,YELLOW) end
      if hot and self.wheel==0 and (self.left or self.right) then
        self:mark(m,self.right and "menu" or self.shift and "preroll" or "seek")
      end
    elseif count==0 and j==1 then
      self:text("NO MARKERS",x+5,y+6,col-x-10,ICE)
    end
  end
  local half=fit.legends and 53 or floor(ctrl/2)-1
  local k=self:key(col,194,half,19,fit.legends and "+MARK" or "+ MARK","rose","ADD / RIGHT NAME")
  if k then self:addMarker(st.pos,k==2 or self.shift) end
  k=self:key(col+half+3,194,ctrl-half-3,19,fit.legends and "ALL" or "ALL "..count,"normal","LIST / RIGHT SEARCH",count==0)
  if k then self:allMarkers(k==2) end
  if self:key(col,215,24,19,"<","normal",nil,state.page==0)==1 then state.page=state.page-1 end
  if self:key(x+w-24,215,24,19,">","normal",nil,state.page>=last)==1 then state.page=state.page+1 end
  if self:key(col+26,215,ctrl-52,19,(state.page+1).."/"..(last+1),"normal","PAGE AT PLAYHEAD")==1 then
    state.page=floor(((current or 1)-1)/2)
  end
  viewBar(self,state,ctx)
end

local function draw(self,state,ctx)
  if state.view=="region" then return drawRegions(self,state,ctx) end
  drawMarks(self,state,ctx)
end

ui.register{
  id="MARK",title="MARK",order=50,hint="MARKS / REGION SECTIONS",
  state=function() return {page=0,rpage=0,view="mark"} end,
  draw=draw,
}
