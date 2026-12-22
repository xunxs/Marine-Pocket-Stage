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
end

ui.register{
  id="LOOP",title="LOOP",order=20,hint="BARS / SELECTED ITEMS",
  hit=function(self,_,action,st) self:loop(action,st) end,
  draw=draw,
}
