local function draw(self,state,ctx)
  local x,w,st=ctx.x,ctx.w,ctx.st
  local count=#self.marks
  local last=max(0,math.ceil(count/2)-1)
  if self:hit(x,192,w,55) and self.wheel~=0 then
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
      local hot=self:hit(x,y,col-x-4,23,"GO / SHIFT PLAY / R EDIT")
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
end

ui.register{
  id="MARK",title="MARK",order=50,hint="NATIVE PROJECT MARKERS",
  state=function() return {page=0} end,
  draw=draw,
}
