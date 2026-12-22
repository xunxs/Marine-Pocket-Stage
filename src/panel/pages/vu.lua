local function draw(self,state,ctx)
  local x,w,st,tr,master,muted=ctx.x,ctx.w,ctx.st,ctx.tr,ctx.master,ctx.muted
  local db=max(vuL,vuR)
  local sx=x+floor(w*.65)
  local n=floor((sx-x-26)/7)
  local bar=x+14
  px("MASTER",x,195,1,MIST)
  local s=muted and "MUTED" or db< -59.5 and "-INF DB" or fmt_db(db).." DB"
  px_r(s,sx-10,195,1,(muted or clipL or clipR) and CORAL or MINT)
  draw_true_vu(bar,n,6,7,208,vuL,pkL,clipL,"L",9)
  draw_true_vu(bar,n,6,7,221,vuR,pkR,clipR,"R",9)
  for _,v in ipairs(w<320 and {-48,-24,-12,0} or {-48,-36,-24,-12,-6,0,6}) do
    px_c(tostring(v),bar+floor(meter_db_norm(v)*(n*7-2)),235,1,v==0 and YELLOW_L or LAV)
  end
  if self:hit(x,192,sx-x,13,"MASTER MUTE") and self.left and master then
    set_tr_num(master,"B_MUTE",muted and 0 or 1)
  elseif self:hit(x,205,sx-x,41,"RESET MASTER PEAK") and self.left then
    clipL,clipR,pkL,pkR=false,false,-99,-99
  end
  rect(sx,194,1,50,PERI,.3)
  work.scope:draw(st,tr,sx+7,192,x+w-sx-10,54)

end

ui.register{
  id="VU",title="VU",order=10,hint="MASTER AND TRACK SCOPE",
  draw=draw,
}
