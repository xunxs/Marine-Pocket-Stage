local function draw(self,state,ctx)
  local x,w,tr=ctx.x,ctx.w,ctx.tr
  for i=1,5 do
    local bx,bw=cell(x,w+3,i,5)
    local t=self:lookup(self.pins[i])
    local key=self:key(bx,194,bw,25,t and self:trackLabel(t) or self.pins[i] and "LOST" or "+ "..i,
      (t and t==tr) and "gold" or t and "light" or "normal","CLICK SELECT / RIGHT SET")
    if t then rect(bx+5,215,bw-10,2,get_track_color_rgb(t) or PINK) end
    if key then ui.hit(self,"FAV",i,key==2) end
  end
  local label=self.lock and "PINNED" or "FOLLOW"
  px(label,x+2,229,1,self.lock and YELLOW_L or MINT)
  self:text(tr and self:trackLabel(tr) or "NO TRACK",x+51,229,w-126,ICE)
  if self:key(x+w-65,223,65,21,self.lock and "UNPIN" or "PIN",self.lock and "gold" or "mint","LOCK TRACK",not tr and not self.lock)==1 then self:pin(tr) end
end

ui.register{
  id="FAV",title="FAV",order=30,hint="RIGHT: SET FAVORITE",
  hit=function(self,_,i,right) self:favorite(i,right) end,
  draw=draw,
}
