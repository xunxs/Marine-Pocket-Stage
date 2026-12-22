-- The compact and floating panels share one scope and one projection.
do
local r=reaper
local scope={source=1,channel=0,span=20,zoom=0}
work.scope=scope
local function release()
  if acc then pcall(r.DestroyAudioAccessor,acc) end
  acc,acc_tr=nil,nil
end
function scope:close()
  if self.open and r.MarineDeck_Scope then pcall(r.MarineDeck_Scope,0,0,0,0,0) end
  self.open,self.hold,self.result=false,false,nil
  self.wasPlaying,self.autoHold=false,false
  release()
end

-- Collapsed view: a single pre-FX trace. Retain short transients when
-- sub-sampling, rather than turning the whole envelope into solid columns.
local function mini(x,y,w,h,st,tr)
  local cy=y+h//2
  for i=x,x+w-1,6 do rect(i,cy,2,1,ICE,.35) end
  local sr=st.srate
  local length=floor(sr*.02)
  local count=length*2
  if tr~=acc_tr then release() end
  if st.active and tr and count>=w and count<=16384 then
    if not acc then
      local ok,a=pcall(r.CreateTrackAudioAccessor,tr)
      if ok and a then acc,acc_tr=a,tr end
    end
    if acc then
      if not osc_buf or scope.count~=count then
        osc_buf=r.new_array(count)
        scope.count=count
      end
      if r.AudioAccessorValidateState then r.AudioAccessorValidateState(acc) end
      local ok,rv=pcall(r.GetAudioAccessorSamples,acc,sr,1,max(0,st.pos-.03),count,osc_buf)
      if ok and rv and rv>0 then
        local start,armed=length+1,false
        for i=2,length+1 do
          if osc_buf[i-1]<-.001 then armed=true end
          if armed and osc_buf[i]>=0 then start,armed=i,false end
        end
        local last=cy
        local k=h*.43
        for j=0,w-1 do
          local a,b=start+j*length//w,start+(j+1)*length//w-1
          local value=osc_buf[a]
          for i=a+1,b do
            local v=osc_buf[i]
            if math.abs(v)>math.abs(value) then value=v end
          end
          local yy=cy-floor(clamp(value,-1,1)*k+.5)
          GFX.set(MINT[1],MINT[2],MINT[3],.96)
          if j>0 then GFX.line(x+j-1,last,x+j,yy,1) end
          if math.abs(value)>=1 then rect(x+j,y,1,2,CORAL) end
          last=yy
        end
        return
      end
    end
  end
  local hint=tr and (st.active and "NO AUDIO" or "IDLE") or (w>=74 and "SELECT TRACK" or "SELECT")
  px_c(hint,x+w//2,cy+4,1,LAV,.9)
end

local function corners(x,y,open,hot)
  local c=hot and WHITE or open and MINT or PINK_LL
  for dx=-1,1,2 do for dy=-1,1,2 do
    local u,v=x+(dx<0 and -6 or 2),y+(dy<0 and -6 or 2)
    rect(u,v+((dy<0)==open and 3 or 0),4,1,c)
    rect(u+((dx<0)==open and 3 or 0),v,1,4,c)
  end end
end

function scope:draw(st,tr,x,y,w,h)
  local num=tr and floor(get_tr_num(tr,"IP_TRACKNUMBER",0)) or 0
  local has=r.MarineDeck_Scope~=nil
  local hot=work:hit(x,y,w,h,has and (self.open and "RETRACT / RIGHT CLICK OPTIONS" or "PROJECT SCOPE") or "PRE-FX / UPDATE EXTENSION")
  if has and hot and work.left and (not self.open or work.y<y+18) then
    if self.open then self:close() else self.open=true;release() end
  end
  if not self.open then
    local title=w>=116 and "SCOPE " or ""
    local tag=num>0 and "TR "..num or "PRE"
    px(title..tag,x+1,y+3,1,ICE)
    if has then corners(x+w-10,y+8,false,hot) end
    mini(x,y+17,w,h-17,st,tr)
    return
  end

  -- Only latch on a transport edge. Opening OUT while stopped must still
  -- allow live monitoring, and pressing RUN can release the latch early.
  if st.active and self.autoHold then
    self.hold,self.autoHold=false,false
  elseif not st.active and self.wasPlaying and not self.hold and self.result==1 then
    self.hold,self.autoHold=true,true
  end
  self.wasPlaying=st.active
  local compact=w<126
  local label=self.source==1 and "OUT 1/2" or num>0 and "PRE "..num or "PRE"
  local ch=({"LR","L","R"})[self.channel+1]
  px((w>=164 and "SCOPE / " or "")..label.."  "..ch,x+1,y+4,1,MINT)
  corners(x+w-10,y+8,true,hot and work.y<y+18)
  local cw=(w-6)//3
  local by=y+21
  local bh=h-25
  if work:key(x,by,cw,bh,self.source==1 and "OUT" or "PRE","normal","OUTPUT / TRACK PRE-FX")==1 then
    self.source=3-self.source;self.hold=false
  end
  if work:key(x+cw+3,by,cw,bh,self.span..(compact and "" or "MS"),"normal","TIME WINDOW / MS")==1 then
    self.span=({[5]=10,[10]=20,[20]=50,[50]=5})[self.span];self.hold=false
  end
  if work:key(x+2*cw+6,by,w-2*cw-6,bh,self.hold and "RUN" or compact and "HLD" or "HOLD",
              self.hold and "gold" or "normal","FREEZE / RESUME TRACE")==1 then
    self.hold=not self.hold
  end
  if hot and work.right then
    local selection=work:menu({"左右声道叠加","只看左声道","只看右声道",
      "垂直显示 1x","垂直显示 2x","垂直显示 4x","收回投影"})
    if selection==7 then self:close();return end
    if selection>=4 then self.zoom=selection-4
    elseif selection>0 then self.channel=selection-1;self.hold=false end
  end
  if self.source==2 and tr~=self.last then self.hold=false end
  self.last=tr
  local flags=(night.on and 1 or 0)+(self.hold and 2 or 0)+4*self.channel+16*self.zoom
  local ok,result=pcall(r.MarineDeck_Scope,self.source,num,self.span,flags,st.srate)
  if not ok or not result or result<1 then
    self:close();work:notice("SCOPE UNAVAILABLE")
  else
    -- A click on the projection updates the same gain as the panel menu.
    if result>=16 then self.zoom=(result>>4)-1;result=result&15 end
    if result~=2 then self.hold=result==3 end
    if not self.hold then self.autoHold=false end
    if result==2 and self.result~=2 then work:notice("SCOPE / CHECK ARRANGE VIEW") end
    self.result=result
  end
end
end
