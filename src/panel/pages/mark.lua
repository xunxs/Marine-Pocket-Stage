-- Bottom strip shared by both views: switch between native markers and
-- project regions without touching either. Region view also pages regions and
-- names the section under the playhead.
local function viewBar(self,state,ctx)
  local x,w,st=ctx.x,ctx.w,ctx.st
  local y,h=245,14
  local tabW=w>=360 and 80 or 62
  local regionView=state.view=="region"
  local k=self:key(x,y,tabW,h,"MARKS "..#self.marks,not regionView and "gold" or "normal","SHOW MARKERS")
  if k==1 and regionView then state.view="mark" end
  k=self:key(x+tabW+3,y,tabW,h,"REGIONS "..#self.regions,regionView and "gold" or "normal","SHOW REGIONS")
  if k==1 and not regionView then
    state.view="region"
    local cur=self:currentSection(st.pos)
    if cur then state.rpage=floor((self:sectionOrd(cur)-1)/2) end
  end
  local cur=self:currentSection(st.pos)
  local ord=cur and self:sectionOrd(cur)
  local mx=x+2*tabW+9
  if not regionView then
    if x+w-mx>24 then
      if cur then
        local tag="NOW "..ord.."/"..#self.regions
        px(tag,mx,y+4,1,YELLOW_L)
        local room=x+w-mx-px_w(tag,1)-6
        if room>10 then self:text(cur.text,mx+px_w(tag,1)+6,y+7,room,IVORY) end
      elseif #self.regions>0 then
        px("GAP",mx,y+4,1,LAV)
      end
    end
    return
  end
  local pgX=x+w-92
  local room=pgX-mx-4
  if room>24 then
    if #self.regions==0 then px("NO REGIONS",mx,y+4,1,LAV)
    elseif cur then
      local tag="NOW "..ord.."/"..#self.regions
      px(tag,mx,y+4,1,YELLOW_L)
      local left=room-px_w(tag,1)-6
      if left>10 then self:text(cur.text,mx+px_w(tag,1)+6,y+7,left,IVORY) end
    else px("GAP",mx,y+4,1,LAV) end
  end
  local count=#self.regions
  local last=max(0,math.ceil(count/2)-1)
  state.rpage=clamp(state.rpage,0,last)
  local q=self:key(pgX,y,24,h,"<","normal",nil,state.rpage==0)
  if q==1 then state.rpage=clamp(state.rpage-1,0,last) end
  q=self:key(pgX+26,y,40,h,(state.rpage+1).."/"..(last+1),"normal","PAGE AT PLAYHEAD")
  if q==1 and cur then state.rpage=floor((ord-1)/2) end
  q=self:key(pgX+68,y,24,h,">","normal",nil,state.rpage>=last)
  if q==1 then state.rpage=clamp(state.rpage+1,0,last) end
end

local function drawRegions(self,state,ctx)
  local x,w,st=ctx.x,ctx.w,ctx.st
  local count=#self.regions
  local last=max(0,math.ceil(count/2)-1)
  if self:hit(x,192,w,54) and self.wheel~=0 then
    state.rpage=state.rpage+(self.wheel>0 and -1 or 1)
  end
  state.rpage=clamp(state.rpage,0,last)
  local ctrl=w<320 and 91 or 112
  local col=x+w-ctrl
  local cur=self:currentSection(st.pos)
  for j=1,2 do
    local i=2*state.rpage+j
    local v=self.regions[i]
    local y=194+(j-1)*28
    if v then
      local isCur=v==cur
      local tip="R"..v.num.."  "..fmt_time(v.a).."-"..fmt_time(v.b).."  "..v.bars.." BARS / CLICK GO / RIGHT MENU"
      local hot=self:hit(x,y,col-x-5,23,tip)
      rect(x,y,col-x-5,23,hot and INDIGO or (isCur and mix(LCDDIM,YELLOW_D,.22) or LCDDIM),.93)
      rect(x,y,3,23,isCur and YELLOW or v.color)
      local tx=x+7
      local span=fmt_time(v.a).."-"..fmt_time(v.b)
      px(span,tx,y+8,1,isCur and YELLOW_L or ICE)
      local bx=tx+px_w(span,1)+6
      local bars=v.bars.."B"
      px(bars,bx,y+8,1,isCur and YELLOW_L or PERI)
      local nx=bx+px_w(bars,1)+7
      self:text(v.text,nx,y+8,col-nx-8,isCur and YELLOW_L or IVORY)
      if isCur then rect(col-10,y+6,5,11,YELLOW) end
      if hot and (self.left or self.right) then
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
      local msg=count==0 and (j==1 and "NO REGIONS" or "ADD REGIONS IN REAPER") or "END OF REGIONS"
      if j==2 and count>0 and i>count+1 then msg="" end
      px(msg,x+5,y+8,1,j==1 and ICE or LAV)
    end
  end
  local half=floor(ctrl/2)-1
  local k=self:key(col,194,half,23,"PREV","normal","PREV SECTION")
  if k==1 then self:sectionGo(-1,st) end
  k=self:key(col+half+3,194,ctrl-half-3,23,"NEXT","normal","NEXT SECTION")
  if k==1 then self:sectionGo(1,st) end
  local temp=self.loopTemp
  local here=temp and cur and temp.num==cur.num and abs(temp.a-cur.a)<1e-7 and abs(temp.b-cur.b)<1e-7
  k=self:key(col,222,half,23,"LOOP",here and "gold" or "mint","LOOP CURRENT SECTION / AGAIN: RESTORE")
  if k==1 then self:loopSection(nil,st) end
  k=self:key(col+half+3,222,ctrl-half-3,23,"ORIG",temp and "gold" or "normal","RESTORE YOUR LOOP")
  if k==1 then self:restoreSectionLoop() end
  viewBar(self,state,ctx)
end

local function drawMarks(self,state,ctx)
  local x,w,st=ctx.x,ctx.w,ctx.st
  local count=#self.marks
  local last=max(0,math.ceil(count/2)-1)
  if self:hit(x,192,w,54) and self.wheel~=0 then
    state.page=state.page+(self.wheel>0 and -1 or 1)
  end
  state.page=clamp(state.page,0,last)
  local ctrl=w<320 and 91 or 112
  local col=x+w-ctrl
  local current
  for i,m in ipairs(self.marks) do if m.a>st.pos+.0001 then break end;current=i end
  for j=1,2 do
    local i=2*state.page+j
    local m=self.marks[i]
    local y=194+(j-1)*28
    if m then
      local hot=self:hit(x,y,col-x-5,23,"GO / SHIFT PLAY / R EDIT")
      rect(x,y,col-x-5,23,hot and INDIGO or LCDDIM,.93)
      rect(x,y,3,23,m.color)
      local idw=clamp(px_w(tostring(m.num),1)+9,22,46)
      px_r(fit_px(tostring(m.num),idw-3,1),x+idw,y+8,1,i==current and YELLOW_L or m.color)
      px(fmt_time(m.a),x+idw+6,y+8,1,i==current and YELLOW_L or ICE)
      local start=x+idw+61
      self:text(m.label~="" and m.label or "MARK "..m.num,start,y+8,col-start-9,m.label~="" and IVORY or LAV)
      if hot and (self.left or self.right) then
        self:mark(m,self.right and "menu" or self.shift and "preroll" or "seek")
      end
    else
      px(j==1 and "NO MARKERS" or "+ MARK AT CURSOR",x+5,y+8,1,j==1 and ICE or LAV)
    end
  end
  local half=floor(ctrl/2)-1
  local k=self:key(col,194,half,23,"+ MARK","rose","ADD / RIGHT NAME")
  if k then self:addMarker(st.pos,k==2 or self.shift) end
  k=self:key(col+half+3,194,ctrl-half-3,23,"ALL "..count,"mint","LIST / RIGHT SEARCH",count==0)
  if k then self:allMarkers(k==2) end
  if self:key(col,222,24,23,"<","normal",nil,state.page==0)==1 then state.page=state.page-1 end
  if self:key(x+w-24,222,24,23,">","normal",nil,state.page>=last)==1 then state.page=state.page+1 end
  if self:key(col+26,222,ctrl-52,23,(state.page+1).."/"..(last+1),"normal","PAGE AT PLAYHEAD")==1 then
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
