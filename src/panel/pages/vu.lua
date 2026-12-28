local function draw(self,state,ctx)
  local x,w,st,tr,master,muted=ctx.x,ctx.w,ctx.st,ctx.tr,ctx.master,ctx.muted
  local sx=x+floor(w*.65)
  if fit.legends then sx=min(sx,x+w-10-min(108,fit.scopeMin)) end
  local step=sx-x<166 and 6 or 7
  local n=floor((sx-x-(step==6 and 22 or 26))/step)
  local bar=x+14
  -- Only the MASTER label switches the output. A click on the peak
  -- number does the same as a click on its meter, even during a take.
  local hot=self:hit(x,192,61,13,muted and "UNMUTE MASTER" or "MUTE MASTER")
  if hot and self.left and master then
    local value=self:mixButton(master,"B_MUTE",muted and 0 or 1)
    if value then muted=value>=.5 end
  elseif not hot and self:hit(x,192,sx-x,54,"RESET MASTER PEAK") and self.left then
    self:resetMasterPeak()
  end
  local s=muted and "MUTED" or fmt_db(max(pkL,pkR)).." DB"
  local ink=(muted or clipL or clipR) and glass.alarmInk or MINT
  local label=hot and YELLOW_L or muted and glass.alarmInk or MIST
  if fit.legends then
    fit:letter("MASTER",x,192,61,13,9,label,0)
    fit:letter(s,x+63,192,sx-x-68,13,9,ink,1)
  else
    px("MASTER",x,195,1,label)
    px_r(s,sx-10,195,1,ink)
  end
  draw_true_vu(bar,n,step-1,step,208,vuL,pkL,clipL,"L",9)
  draw_true_vu(bar,n,step-1,step,fit.legends and 222 or 221,vuR,pkR,clipR,"R",9)
  for _,v in ipairs(w<320 and {-48,-24,-12,0} or {-48,-36,-24,-12,-6,0,6}) do
    local tick=bar+floor(meter_db_norm(v)*(n*step-2))
    -- At the smallest width the two minus signs almost touch the
    -- preceding digits. Use the spare room inside each label box.
    local align=step==6 and (v==-24 and .25 or v==-12 and .75) or .5
    if not fit:letter(tostring(v),tick-15,232,30,13,7,v==0 and YELLOW_L or LAV,align) then
      px_c(tostring(v),tick,235,1,v==0 and YELLOW_L or LAV)
    end
  end
  rect(sx,194,1,50,PERI,.3)
  work.scope:draw(st,tr,sx+7,192,x+w-sx-10,54)

end

ui.register{
  id="VU",title="VU",order=10,hint="MASTER AND TRACK SCOPE",
  draw=draw,
}
