-- The compact and floating panels share one scope and one projection.
do
local r=reaper
local scope={source=1,channel=0,span=20,zoom=0,view=0,ms=false,tilt=0,vecZoom=0}
work.scope=scope
-- The mini view is a panel preference. Projection zoom, channels, source
-- and HOLD remain independent, and no view choice writes to the project.
local miniModes={"SCOPE","FFT","VEC","PEAK","VU"}
local miniLabels={"SCOPE  单线波形（默认）","FFT  频谱（音频素材）","VEC  立体声向量（音频素材）",
                  "PEAK  峰值走势","VU  左右声道电平"}
local miniMode="SCOPE"
local history
local signalFloor=.000001
local function release()
  if acc then pcall(r.DestroyAudioAccessor,acc) end
  acc,acc_tr,history=nil,nil,nil
end
function scope:close()
  if self.open and r.MarineDeck_Scope then pcall(r.MarineDeck_Scope,0,0,0,0,0) end
  self.open,self.hold,self.result,self.view=false,false,nil,0
  self.wasPlaying,self.autoHold=false,false
  release()
end

-- Media accessors see pre-FX items. An active folder, receive or instrument
-- can have a perfectly healthy meter with no samples (or a silent buffer).
local function readSamples(st,tr,sr,channels,count,lookback)
  if r.CountTrackMediaItems and r.CountTrackMediaItems(tr)==0 then
    if acc then release() end
    return
  end
  if not acc then
    local ok,a=pcall(r.CreateTrackAudioAccessor,tr)
    if ok and a then acc,acc_tr=a,tr end
  end
  if not acc then return end
  local size=count*channels
  if not osc_buf or scope.count~=size then
    osc_buf=r.new_array(size)
    scope.count=size
  end
  if r.AudioAccessorValidateState then r.AudioAccessorValidateState(acc) end
  local ok,rv=pcall(r.GetAudioAccessorSamples,acc,sr,channels,max(0,st.pos-lookback),count,osc_buf)
  return ok and rv==1
end

local function readTrace(st,tr,w)
  local length=floor(st.srate*.02)
  local count=length*2
  if count<w or count>16384 or not readSamples(st,tr,st.srate,1,count,.03) then return end
  local start,armed=length+1,false
  for i=2,length+1 do
    if osc_buf[i-1]<-.001 then armed=true end
    if armed and osc_buf[i]>=0 then start,armed=i,false end
  end
  for i=start,start+length-1 do
    if abs(osc_buf[i])>=signalFloor then return start,length end
  end
end

-- Retain short transients when sub-sampling the triggered 20 ms trace.
local function drawTrace(x,y,w,h,start,length)
  local cy=y+h//2
  local last=cy
  local k=h*.43
  for j=0,w-1 do
    local a,b=start+j*length//w,start+(j+1)*length//w-1
    local value=osc_buf[a]
    for i=a+1,b do
      local v=osc_buf[i]
      if abs(v)>abs(value) then value=v end
    end
    local yy=cy-floor(clamp(value,-1,1)*k+.5)
    GFX.set(MINT[1],MINT[2],MINT[3],.96)
    if j>0 then GFX.line(x+j-1,last,x+j,yy,1) end
    if abs(value)>=1 then rect(x+j,y,1,2,CORAL) end
    last=yy
  end
end

-- A single native FFT of L+iR. Sum the power in each mirrored pair so
-- opposite-polarity stereo material cannot cancel out in the mini spectrum.
local analysisSize=2048
local window
local spectrum={}
local function binPower(k)
  local a,b=2*k+1,2*(analysisSize-k)+1
  local u,v,s,t=osc_buf[a],osc_buf[a+1],osc_buf[b],osc_buf[b+1]
  return u*u+v*v+s*s+t*t
end
local function drawSpectrum(x,y,w,h,st,tr)
  local sr=min(st.srate,48000)
  local n=analysisSize
  if not readSamples(st,tr,sr,2,n,n/sr) or not (osc_buf.fft and osc_buf.convolve) then return end
  if not window then
    window=r.new_array(2*n)
    for i=0,n-1 do
      window[2*i+1]=.5-.5*cos(2*pi*i/n)
      window[2*i+2]=0
    end
  end
  -- Complex multiplication by the real Hann coefficients windows both channels.
  osc_buf.convolve(window)
  osc_buf.fft(n,true)
  local top=min(n//2-1,floor(20000*n/sr))
  local bars=clamp(w//5,12,56)
  local peak,bin,first=0,0,math.ceil(20*n/sr)
  for j=1,bars do
    local last=max(first,floor((top+1)^(j/bars)+.5)-1)
    local power=0
    for k=first,last do
      local p=binPower(k)
      if p>peak then peak,bin=p,k end
      power=max(power,p)
    end
    spectrum[j]=power
    first=last+1
  end
  local norm=4/(n*n)
  if peak*norm<signalFloor*signalFloor then return end
  for j=1,bars do
    local a,b=x+(j-1)*w//bars,x+j*w//bars
    local width=b-a-1
    local db=10*log(max(1e-12,spectrum[j]*norm))/LN10
    local height=floor(clamp(1+db/84,0,1)*(h-2)+.5)
    rect(a,y+h-2,width,1,ICE,.27)
    if height>0 then
      rect(a,y+h-1-height,width,height,MINT,.8)
      rect(a,y+h-1-height,width,1,db>=0 and CORAL or PINK_LL)
    end
  end
  -- Interpolate between bins as in the projection. Only show the strongest
  -- frequency, without an extra axis or note labels.
  if bin>1 and bin<top then
    local l=log(max(1e-24,binPower(bin-1)/peak))
    local right=log(max(1e-24,binPower(bin+1)/peak))
    if l+right < -1e-9 then bin=bin+.5*(l-right)/(l+right) end
  end
  return string.format("%d HZ",floor(bin*sr/n+.5))
end

-- Fit a stereo diamond and one broadband correlation meter in 37 pixels.
-- Scale only the point cloud. Correlation uses all unscaled sample pairs.
local function drawVector(x,y,w,h,st,tr)
  local sr=min(st.srate,48000)
  local n=analysisSize
  if not readSamples(st,tr,sr,2,n,n/sr) then return end
  local ll,rr,lr,peak=0,0,0,0
  for i=1,n*2,2 do
    local l,rgt=osc_buf[i],osc_buf[i+1]
    ll,rr,lr=ll+l*l,rr+rgt*rgt,lr+l*rgt
    peak=max(peak,abs(l),abs(rgt))
  end
  if peak<signalFloor then return end
  local radius=h//2-1
  local cx,cy=x+radius+1,y+h//2
  GFX.set(ICE[1],ICE[2],ICE[3],.35)
  for d=-1,1,2 do
    GFX.line(cx+d*radius,cy,cx,cy-radius,1)
    GFX.line(cx+d*radius,cy,cx,cy+radius,1)
  end
  rect(cx-radius,cy,2*radius+1,1,PINK,.38)
  rect(cx,cy-radius,1,2*radius+1,MINT,.38)
  local scale=radius/(2*peak)
  for i=1,n*2,10 do
    local l,rgt=osc_buf[i],osc_buf[i+1]
    local dx=floor((rgt-l)*scale+.5)
    local dy=floor((l+rgt)*scale+.5)
    rect(cx+dx,cy-dy,1,1,dx>0 and PINK_LL or MINT,.64)
  end
  local left,right=x+h+5,x+w-2
  local mid=(left+right)//2
  local corr=min(ll,rr)>max(1e-12,(ll+rr)*1e-6) and clamp(lr/sqrt(ll*rr),-1,1) or nil
  if corr and abs(corr)<.005 then corr=0 end
  local value=corr and string.format("%+.2f",corr) or "--"
  local ink=not corr and LAV or corr<0 and PINK or MINT
  px_c(value,mid,cy-12,1,ink)
  if right-left>=70 then
    px("-1",left,cy-12,1,PINK)
    px_r("+1",right,cy-12,1,MINT)
  end
  rect(left,cy+2,right-left,6,LCDDIM)
  if corr then
    local dx=floor(corr*(right-mid-1)+.5)
    if dx~=0 then rect(mid+min(0,dx),cy+2,abs(dx),6,ink) end
  end
  rect(mid,cy,1,10,WHITE,.85)
  return true
end

-- Two seconds of observed L/R track peaks, newest at right. Keep the
-- channels separate and leave missed polls blank. These are not PCM samples.
local bins,hz=40,20
local function peaks(st,tr)
  local tick=floor(r.time_precise()*hz+.000001)
  if not history or history.tr~=tr or st.pos<history.pos-.02 or st.pos>history.pos+.5
      or tick-history.tick>hz/2 then
    history={tr=tr}
  end
  history.pos,history.tick=st.pos,tick
  local i=tick%bins
  local p=history[i]
  if not p then p={};history[i]=p end
  if p.tick~=tick then p.tick,p.l,p.r=tick,0,0 end
  p.l=max(p.l,r.Track_GetPeakInfo(tr,0) or 0)
  p.r=max(p.r,r.Track_GetPeakInfo(tr,1) or 0)
  local level=max(p.l,p.r)
  if level>=signalFloor then history.signal=tick end
  if history.signal and tick-history.signal<bins then return level end
end

local function drawPeaks(x,y,w,h)
  local cy=y+h//2
  px("L",x+1,y+3,1,MINT)
  px("R",x+1,y+h-11,1,LAV)
  x,w=x+10,w-10
  local function bar(v,at,width,left)
    if v<signalFloor then return end
    local height=max(1,floor(sqrt(min(1,v))*(h//2-2)+.5))
    rect(at,left and cy-height or cy+1,width,height,left and MINT or LAV,.93)
    if v>=1 then rect(at,left and y or y+h-2,width,2,CORAL) end
  end
  for j=0,bins-1 do
    local tick=history.tick-j
    local p=history[tick%bins]
    if p and p.tick==tick then
      local a,b=x+w-(j+1)*w//bins,x+w-j*w//bins
      local width=b-a-(b-a>=4 and 1 or 0)
      bar(p.l,a,width,true)
      bar(p.r,a,width,false)
    end
  end
end

-- Keep the original single trace on a bus too. Plot the observed peak
-- envelope above zero, without inventing a signal polarity or sample phase.
local function drawPeakLine(x,y,w,h)
  local cy=y+h//2
  local lastX,lastY,lastTick
  GFX.set(MINT[1],MINT[2],MINT[3],.96)
  for j=bins-1,0,-1 do
    local tick=history.tick-j
    local p=history[tick%bins]
    if p and p.tick==tick then
      local xx=x+w-1-j*(w-1)//(bins-1)
      local yy=cy-floor(sqrt(min(1,max(p.l,p.r)))*h*.43+.5)
      if lastTick and tick-lastTick<=3 then
        GFX.line(lastX,lastY,xx,yy,1)
      else
        GFX.rect(max(x,xx-1),yy,2,1)
      end
      lastX,lastY,lastTick=xx,yy,tick
    end
  end
end

local function drawMeter(x,y,w,h,tr)
  local l=max(0,r.Track_GetPeakInfo(tr,0) or 0)
  local right=max(0,r.Track_GetPeakInfo(tr,1) or 0)
  local step=w>=120 and 6 or 4
  local n=(w-20)//step
  local top=y+h//2-13
  draw_true_vu(x+14,n,step-1,step,top,amp_to_db(l),-99,l>=1,"L",10)
  draw_true_vu(x+14,n,step-1,step,top+15,amp_to_db(right),-99,right>=1,"R",10)
  return max(l,right)
end

local function baseline(x,y,w,h)
  for i=x,x+w-1,6 do rect(i,y+h//2,2,1,ICE,.35) end
end

local function mini(x,y,w,h,st,tr)
  if (acc_tr and tr~=acc_tr) or not st.active or not tr then release() end
  if st.active and tr then
    if miniMode=="VU" then
      return "VU",drawMeter(x,y,w,h,tr)
    elseif miniMode=="FFT" then
      local freq=drawSpectrum(x,y,w,h,st,tr)
      if freq then history=nil;return "FFT",nil,freq end
    elseif miniMode=="VEC" then
      if drawVector(x,y,w,h,st,tr) then history=nil;return "VEC" end
    elseif miniMode=="SCOPE" then
      local start,length=readTrace(st,tr,w)
      if start then
        history=nil
        baseline(x,y,w,h)
        drawTrace(x,y,w,h,start,length)
        return "PRE"
      end
    end
    local level=peaks(st,tr)
    if level then
      baseline(x,y,w,h)
      if miniMode=="SCOPE" then
        drawPeakLine(x,y,w,h)
        return "TREND"
      end
      drawPeaks(x,y,w,h)
      return "PEAK",level
    end
  end
  baseline(x,y,w,h)
  local hint=tr and (st.active and "NO SIGNAL" or "IDLE") or (w>=74 and "SELECT TRACK" or "SELECT")
  px_c(hint,x+w//2,y+h//2+4,1,LAV,.9)
end

local function chooseMini()
  local options={}
  for i,label in ipairs(miniLabels) do
    options[i]=miniModes[i]==miniMode and label.."  (当前)" or label
  end
  local selected=miniModes[work:menu(options)]
  if selected and selected~=miniMode then
    release()
    miniMode=selected
  end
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
  local hot=work:hit(x,y,w,h,self.open and "RETRACT / RIGHT CLICK OPTIONS"
    or has and "PROJECT / RIGHT CLICK VIEW" or "RIGHT CLICK VIEW")
  local modes=r.MarineDeck_ScopeView~=nil
  local modeW=min(48,w-23)
  local cycle=self.open and modes and hot and work.y<y+18 and work.x<x+modeW
  local opening=false
  if not self.open and hot and work.right then
    chooseMini()
    if not work:same() then return end
  elseif cycle and work.left then self.view=(self.view+1)%3
  elseif has and hot and work.left and (not self.open or work.y<y+18) then
    if self.open then self:close() else
      self.view=modes and (miniMode=="FFT" and 1 or miniMode=="VEC" and 2 or 0) or 0
      self.open,opening=true,true
      release()
    end
  end
  if not self.open then
    local mode,level,freq=mini(x,y+17,w,h-17,st,tr)
    if has then corners(x+w-10,y+8,false,hot) end
    if miniMode=="SCOPE" then
      local tag=num>0 and "TR "..num or "PRE"
      px((w>=116 and "SCOPE " or "")..tag,x+1,y+3,1,ICE)
      if hot and mode=="TREND" then work.hover="TRACK PEAK TREND / RIGHT CLICK VIEW" end
      return
    end
    local view=mode or miniMode
    local analysis=view=="FFT" or view=="VEC"
    local label=analysis and view or "SCOPE"
    local tag=analysis and "PRE" or view
    local title=num>0 and "TR "..num or view
    if num>0 then
      local full=label.." "..title.."  "..tag
      title=px_w(full,1)<=w-22 and full or title.."  "..view
      if px_w(title,1)>w-20 then title="T"..num.." "..view end
    end
    px(title,x+1,y+3,1,ICE)
    if mode=="PEAK" and (miniMode=="FFT" or miniMode=="VEC") and hot then
      work.hover=miniMode.." NEEDS PRE / RIGHT CLICK VIEW"
    end
    if freq and px_w(title,1)+px_w("20000 HZ",1)<=w-30 then
      px_r(freq,x+w-23,y+3,1,YELLOW_L)
    elseif level then
      local db=level>=signalFloor and string.format("%+.1f DB",20*log(level)/LN10) or "-INF DB"
      if px_w(title,1)+px_w("-120.0 DB",1)<=w-30 then px_r(db,x+w-23,y+3,1,level>=1 and CORAL or MINT) end
    end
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
  local fft,vec=self.view==1,self.view==2
  if modes then
    local name=fft and "FFT" or vec and "VEC" or "SCOPE"
    work:key(x,y,modeW,16,name.." >","indigo","SCOPE / FFT / VEC")
    local tag=fft and (self.ms and "MS" or "LR") or vec and "LR" or ch
    local room=w-modeW-24
    if room>=6*(#label+#tag+1) then label=label.." "..tag
    elseif room<6*#label then label=self.source==1 and "OUT" or "PRE" end
    if room>=6*#label then px(label,x+modeW+4,y+4,1,MINT) end
  else
    px((w>=164 and "SCOPE / " or "")..label.."  "..ch,x+1,y+4,1,MINT)
  end
  corners(x+w-10,y+8,true,hot and work.y<y+18 and not cycle)
  local cw=(w-6)//3
  local by=y+21
  local bh=h-25
  -- The expanding click can land where a projection key is drawn this frame.
  if work:key(x,by,cw,bh,self.source==1 and "OUT" or "PRE","normal","OUTPUT / TRACK PRE-FX")==1 and not opening then
    self.source=3-self.source;self.hold=false
  end
  local center=fft and (self.ms and "M/S" or "L/R") or vec and ((1<<self.vecZoom).."X") or self.span..(compact and "" or "MS")
  local tip=fft and "LEFT + RIGHT / MID + SIDE" or vec and "VECTOR ZOOM" or "TIME WINDOW / MS"
  if work:key(x+cw+3,by,cw,bh,center,"normal",tip)==1 and not opening then
    if fft then self.ms=not self.ms
    elseif vec then self.vecZoom=(self.vecZoom+1)%3
    else self.span=({[5]=10,[10]=20,[20]=50,[50]=5})[self.span];self.hold=false end
  end
  if work:key(x+2*cw+6,by,w-2*cw-6,bh,self.hold and "RUN" or compact and "HLD" or "HOLD",
              self.hold and "gold" or "normal","FREEZE / RESUME TRACE")==1 and not opening then
    self.hold=not self.hold
  end
  if hot and work.right and fft then
    local k=work:menu({"L / R","Mid / Side","平直  0 dB/oct","+3 dB/oct","+4.5 dB/oct","收回投影"})
    if k==6 then self:close();return end
    if k>=3 then self.tilt=k-3 elseif k>0 then self.ms=k==2 end
  elseif hot and work.right and vec then
    local k=work:menu({"向量 1x","向量 2x","向量 4x","收回投影"})
    if k==4 then self:close();return end
    if k>0 then self.vecZoom=k-1 end
  elseif hot and work.right then
    local selection=work:menu({"左右声道叠加","只看左声道","只看右声道",
      "垂直显示 1x","垂直显示 2x","垂直显示 4x","收回投影"})
    if selection==7 then self:close();return end
    if selection>=4 then self.zoom=selection-4
    elseif selection>0 then self.channel=selection-1;self.hold=false end
  end
  if self.source==2 and tr~=self.last then self.hold=false end
  self.last=tr
  local setting=fft and "tilt" or vec and "vecZoom" or "zoom"
  local channel=fft and (self.ms and 1 or 0) or vec and 0 or self.channel
  local flags=(night.on and 1 or 0)+(self.hold and 2 or 0)+4*channel+16*self[setting]+64*self.view
  local ok,result=pcall(r.MarineDeck_ScopeView or r.MarineDeck_Scope,self.source,num,self.span,flags,st.srate)
  if not ok or not result or result<1 then
    self:close();work:notice("SCOPE UNAVAILABLE")
  else
    -- Each view keeps its own scale or tilt, including during HOLD.
    if result>=16 then self[setting]=(result>>4)-1;result=result&15 end
    if result~=2 then self.hold=result==3 end
    if not self.hold then self.autoHold=false end
    if result==2 and self.result~=2 then work:notice("SCOPE / CHECK ARRANGE VIEW") end
    self.result=result
  end
end
end
