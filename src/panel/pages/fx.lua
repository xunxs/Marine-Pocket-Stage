local function draw(self,state,ctx)
  local x,w,tr=ctx.x,ctx.w,ctx.tr
  if not tr then px_c("SELECT A TRACK",x+floor(w/2),215,1,ICE);return end
  local count=r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  local per=w>=370 and 4 or 3
  local last=max(0,math.ceil(count/per)-1)
  state.page=clamp(state.page,0,last)
  if count==0 then px_c("NO FX  /  OPEN CHAIN TO ADD",x+floor(w/2),202,1,ICE) end
  for j=1,per do
    local i=state.page*per+j-1
    if i>=count then break end
    local bx,bw=cell(x,w+3,j,per)
    local _,s=r.TrackFX_GetFXName(tr,i,"")
    local off=r.TrackFX_GetOffline(tr,i)
    local enabled=r.TrackFX_GetEnabled(tr,i)
    local txt=s:gsub("^[%w ]+: *",""):gsub(" %([^()]+%)$","")
    local starred=false
    for _,v in ipairs(self.fxStars) do if v==s then starred=true end end
    local k=self:key(bx,194,bw,24,off and "OFFLINE" or (starred and "* " or "")..txt,
      off and "dim" or enabled and "mint" or "normal","L OPEN / R BYPASS / SH FAV")
    if k then self:fx(tr,i,k==2 and "bypass" or self.shift and "star" or "open") end
  end
  for j,v in ipairs({"<",">","CHAIN","FAV +","DRY"}) do
    local bx,bw=cell(x,w+3,j,5)
    local k=self:key(bx,222,bw,23,v,(v=="DRY" and self.dryState) and "rose" or v=="FAV +" and "gold" or "normal",
      v=="DRY" and "HOLD DRY / MAX 8 SEC" or v=="FAV +" and "FX FAVORITES" or nil,
      (j==1 and state.page==0) or (j==2 and state.page==last) or (j==5 and count==0))
    if k==1 then
      if j<=2 then state.page=clamp(state.page+(j==1 and -1 or 1),0,last)
      elseif j==3 then r.TrackFX_Show(tr,0,1)
      elseif j==4 then self:fxMenu(tr)
      else self:dry(tr) end
    end
  end
end

ui.register{
  id="FX",title="FX",order=40,hint="RIGHT: BYPASS / SHIFT: FAV",
  state=function() return {page=0} end,
  draw=draw,
}
