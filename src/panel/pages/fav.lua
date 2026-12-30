local function draw(self,state,ctx)
  local x,w,tr=ctx.x,ctx.w,ctx.tr
  local peek,ordinal
  local names,used,tracks={},{},{}
  for i=1,5 do
    local t=self:lookup(self.pins[i])
    if t then
      local title=self:trackLabel(t)
      tracks[i]=t
      names[i]=title
      used[title]=(used[title] or 0)+1
    end
  end
  for i=1,5 do
    local bx,bw=cell(x,w+3,i,5)
    local t=tracks[i]
    local title=names[i]
    local tag=self.pins[i] and "LOST" or "+ "..i
    local tip="BIND FAVORITE"
    if t then
      if self.point then self.point:track(bx,194,bw,25,t) end
      local num=get_tr_num(t,"IP_TRACKNUMBER",0)
      local id=num>0 and string.format("#%02d",num) or "TR "..i
      local room=keyRoom(bx,bw)
      if used[title]>1 or size(title)>room then
        tag=room>=57 and keyName(id.." "..title,room) or id
      else tag=title end
      if self:hit(bx,194,bw,25) then peek,ordinal=title,id end
      tip=id.." "..title.." / SELECT / RIGHT SET"
    elseif self.pins[i] then tip="TRACK MISSING / RIGHT SET" end
    local key=self:key(bx,194,bw,25,tag,
      (t and t==tr) and "gold" or self.pins[i] and "normal" or "slot",tip)
    if t then rect(bx+5,215,bw-10,2,get_track_color_rgb(t) or PINK) end
    if key then ui.hit(self,"FAV",i,key==2) end
  end
  local label=ordinal or (self.lock and "PINNED" or "FOLLOW")
  local offset=ordinal and (fit.legends and 46 or 36) or (fit.legends and 64 or 51)
  self:text(label,x+2,230,offset-6,ordinal and PINK_LL or self.lock and YELLOW_L or MINT)
  self:text(peek or (tr and self:trackLabel(tr) or self.lock and "PIN MISSING" or "NO TRACK"),x+offset,230,w-offset-75,ICE)
  if self:key(x+w-65,223,65,21,self.lock and "UNPIN" or "PIN",self.lock and "gold" or "mint","LOCK TRACK",not tr and not self.lock)==1 then self:pin(tr) end
end

ui.register{
  id="FAV",title="FAV",order=30,hint="RIGHT: SET FAVORITE",
  hit=function(self,_,i,right) self:favorite(i,right) end,
  draw=draw,
}
