local function draw(self,state,ctx)
  local x,w=ctx.x,ctx.w
  for i=1,8 do
    local bx,bw=cell(x,w+3,(i-1)%4+1,4)
    local s=self.slots[i]
    local k=self:key(bx,i<=4 and 194 or 222,bw,23,self.picker==i and "..." or s.key=="" and "+ "..i or s.label,
      self.picker==i and "gold" or s.key~="" and "light" or "normal","RUN / RIGHT BIND")
    if k then ui.hit(self,"USER",i,k==2) end
  end
end

ui.register{
  id="USER",title="USER",order=60,hint="RIGHT: BIND ACTION",
  hit=function(self,_,i,right) self:user(i,right) end,
  draw=draw,
}
