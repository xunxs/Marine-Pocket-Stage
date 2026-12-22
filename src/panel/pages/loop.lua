local function draw(self,state,ctx)
  local x,w,st=ctx.x,ctx.w,ctx.st
  local a,b,on=self:range()
  local span=0
  if b>a and on==1 then
    local i,j=self:measure(a),self:measure(b)
    if abs(self:bar(i)-a)<1e-6 and abs(self:bar(j)-b)<1e-6 then span=j-i end
  end
  for i,v in ipairs({1,2,4,8,16,"SEL","PREV","NEXT","BACK","CLEAR"}) do
    local row=i<=6
    local bx,bw=cell(x,w+3,row and i or i-6,row and 6 or 4)
    local active=span==v
    local tip=type(v)=="number" and ("LOOP "..v.." BARS") or
      ({SEL="LOOP SELECTED ITEMS",PREV="MOVE LOOP BACK",NEXT="MOVE LOOP FORWARD",BACK="RESTORE LAST LOOP",CLEAR="REMOVE LOOP"})[v]
    local k=self:key(bx,row and 194 or 222,bw,23,tostring(v),active and "gold" or v=="SEL" and "mint" or v=="CLEAR" and "rose" or "normal",tip,st.recing)
    if k then ui.hit(self,"LOOP",k==2 and "BACK" or v,st) end
  end
  -- K01: region section strip. It never moves the existing bar buttons.
  local y,h=245,14
  local temp=self.loopTemp
  local cur=self:currentSection(st.pos)
  local narrow=w<330
  local origW,segW=narrow and 36 or 44,narrow and 42 or 54
  local origX=x+w-origW
  local segX=origX-segW-3
  local room=segX-x-4
  if room>20 then
    if temp then
      px(fit_px("SEG "..fmt_time(temp.a).."-"..fmt_time(temp.b),room,1),x,y+4,1,YELLOW_L)
    elseif cur then
      local tag="NOW "..self:sectionOrd(cur).."/"..#self.regions
      px(tag,x,y+4,1,MINT)
      local left=room-px_w(tag,1)-6
      if left>10 then self:text(cur.text,x+px_w(tag,1)+6,y+7,left,IVORY) end
    elseif #self.regions>0 then
      px("GAP",x,y+4,1,LAV)
    end
  end
  local here=temp and cur and temp.num==cur.num and abs(temp.a-cur.a)<1e-7 and abs(temp.b-cur.b)<1e-7
  local k=self:key(segX,y,segW,h,"SEG",here and "gold" or "mint","LOOP CURRENT SECTION")
  if k==1 then ui.hit(self,"LOOP","SEG",st) end
  k=self:key(origX,y,origW,h,"ORIG",temp and "gold" or "normal","RESTORE YOUR LOOP")
  if k==1 then ui.hit(self,"LOOP","ORIG",st) end
end

ui.register{
  id="LOOP",title="LOOP",order=20,hint="BARS / SELECTED ITEMS / REGION SECTIONS",
  hit=function(self,_,action,st) self:loop(action,st) end,
  draw=draw,
}
