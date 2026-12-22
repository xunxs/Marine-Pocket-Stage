-- Expanded Samples shares the same folder tree, scroll state and audition
-- as the small browser. Keep the artwork pixel-aligned and typeset names
-- at the destination resolution, including fractional scaling and Retina.
-- Give these helpers their own scope outside the panel chunk's local limit.
;(function()
local sampleSync=work.sampleSync
local ns="MarinePocketStage4"
local function accent() return night.on and PINK or RASPBERRY end
local function soft() return night.on and night.soft or C(99,81,118) end
local function primary() return night.on and night.frost or C(54,43,78) end
local function detailSize(self) return focus.sizes[self.sampleSize]-2 end
local function label(self,str,x,y,w,h,sz,c,align,bold)
  if not str or w<5 then return end
  local list=self.rackText
  list[#list+1]={str,x,y,w,h,sz,c,align,bold}
end
local function shorten(s,width)
  -- Keep both ends of a filename (especially pitch, extension, take number).
  local n=utf8.len(s)
  if not n then return "..." end
  local lo,hi,best=1,n-1,"..."
  while lo<=hi do
    local k=(lo+hi)//2
    local tail=min(k-1,28,max(5,floor(k*.4)))
    -- Only the start byte is wanted. Some Lua versions also return an end byte.
    local suffix=utf8.offset(s,n-tail+1)
    local part=s:sub(1,utf8.offset(s,k-tail+1)-1).."..."..s:sub(suffix)
    if GFX.measurestr(part)<=width then lo=k+1;best=part else hi=k-1 end
  end
  return best
end
function work:drawRackText()
  if not self.rackText then return end
  local fontSize=self.rackFontSize or focus.sizes[self.sampleSize]
  local p=fit.parts[#fit.parts]
  local sx,sy=p[7]/p[3],p[8]/p[4]
  local last
  for _,a in ipairs(self.rackText) do
    local s,x,y,w,h,sz,c,align,bold=table.unpack(a,1,9)
    if self.cargo and self.cargo.moved and y<285 then
      -- The drop target temporarily owns the top line.
    elseif sz==0 then
      -- Stamp the original 5x7 glyphs at an integer scale after the deck
      -- blit. Fractional dock zoom must never smear individual strokes.
      local d=max(1,floor(sy*1.6+.5))
      local cx=floor(p[5]+(x-p[1]+w/2)*sx+.5)
      local top=floor(p[6]+(y-p[2]+h/2)*sy-3.5*d+.5)
      px_c(s,cx,top,d,c)
    else
      local pxSize=floor(sz*sy+.5)
      local face=onMac and "PingFang SC" or unicode(s) and "Microsoft YaHei UI" or "Segoe UI"
      local slot=sz==fontSize and (bold and 7 or 6)
        or sz==fontSize-2 and (bold and 11 or 10) or (bold and 9 or 8)
      local key=face..pxSize.."/"..slot
      if key~=last then
        GFX.setfont(slot,face,pxSize,bold and string.byte("b") or 0)
        last=key
      end
      local tw,th=GFX.measurestr(s)
      if tw>w*sx then s=shorten(s,w*sx);tw=GFX.measurestr(s) end
      GFX.x=floor(p[5]+(x-p[1])*sx+(align or 0)*(w*sx-tw)+.5)
      GFX.y=floor(p[6]+(y-p[2]+h*.5)*sy-th*.5+.5)
      GFX.set(c[1],c[2],c[3],1)
      GFX.drawstr(s)
    end
  end
end

function focus.expandButton(self,x,y,full,hint)
  local w,h=full and 32 or 26,full and 25 or 20
  local hot=not self.cargo and self:hit(x,y,w,h,full and "RESTORE THREE COLUMNS" or hint)
  local fg=hot and DEEP or night.on and night.frost or INDIGO
  local bg=hot and PINK_L or night.on and night.key or CREAM_L
  local edge=hot and PINK_D or night.on and night.edge or BORDER_LAV
  draw_keycap(x,y,w,h,bg,edge,bg,edge,hot and self.down,hot)
  local cx,cy=x+w//2,y+h//2
  for dx=-1,1,2 do for dy=-1,1,2 do
    local u=cx+(dx<0 and -6 or 2)
    local v=cy+(dy<0 and -6 or 2)
    rect(u,v+((dy<0)==full and 3 or 0),4,1,fg)
    rect(u+((dx<0)==full and 3 or 0),v,1,4,fg)
  end end
  return hot and self.left
end
function focus.toggle(self,x,y,full)
  if not focus.expandButton(self,x,y,full,"EXPAND SAMPLE BROWSER") then return end
  if full then self:cancelMix() end
  self.sampleWide=not full
  self.rackNext=nil
  self.keepSample=true
  return true
end

local function button(self,x,y,w,h,name,hint,style,off)
  local hot=not off and not self.cargo and self:hit(x,y,w,h,hint)
  local a=colors[style or "light"]
  local key,edge,hi,shadow,ink=table.unpack(a)
  if night.on and a==colors.gold then key,edge,hi,shadow=YELLOW,YELLOW_D,YELLOW_L,YELLOW_D end
  if night.on and a==colors.light then
    key,edge,hi,shadow,ink=night.key,night.edge,night.edge,night.shade,night.frost
  end
  if off then key,ink=mix(key,edge,.24),mix(ink,key,.47)
  elseif hot then edge=accent();key=mix(key,night.on and night.soft or WHITE,.2) end
  local pressed=hot and self.down
  local bevel=night.on and night.bg or C(141,115,174)
  if not off and not pressed then rect(x+4,y+h,w-8,1,bevel,.48) end
  draw_keycap(x,y,w,h,key,edge,hi,shadow,pressed,hot)
  if not pressed then
    rect(x+4,y+2,w-8,1,WHITE,night.on and .12 or .55)
    rect(x+4,y+h-2,w-8,1,bevel,.38)
  end
  label(self,name,x,y+(pressed and 1 or -1),w,h,0,ink)
  if hot then return self.left and 1 or self.right and 2 or nil end
end
-- Wide browsers share the keycap, baseline, font and focus indication.
-- A page owns its filter and decides what an explicit Shift-click does.
function focus.searchField(self,target,value,placeholder,x,w,tip,off)
  local editing=self:searchEditing(target)
  local hot=not off and not self.cargo and self:hit(x,265,w,25,tip.." / RIGHT: CLEAR")
  local k=hot and (self.left and 1 or self.right and 2 or nil)
  local line=night.on and night.edge or BORDER_LAV
  local paper=night.on and night.key or CREAM_L
  local rim=editing and accent() or hot and mix(line,accent(),.48) or line
  -- A flat recessed field keeps the caret clear at every width.
  rect(x+2,265,w-4,25,rim)
  rect(x,267,w,21,rim)
  rect(x+2,266,w-4,23,paper)
  rect(x+1,267,w-2,21,paper)
  rect(x+2,266,w-4,1,line,.33)
  if editing then rect(x+1,288,w-2,1,rim,.75) end
  local ink=editing and primary() or value and value~="" and primary() or soft()
  local delta=target=="samples" and self.sampleSize-2 or target=="routing_wide" and 0
    or ((self.rackFontSize or 21)-21)//3
  label(self,self:searchDisplay(target,value,placeholder),x+10,265,w-20,25,17+2*delta,ink)
  return k
end
function focus.rackPager(c,self,at,last)
  local x=c.x+c.w
  if button(self,x-69,265,29,25,"<","PREVIOUS PAGE",nil,at==0)==1 then return -1 end
  if button(self,x-36,265,29,25,">","NEXT PAGE",nil,at==last)==1 then return 1 end
  return 0
end
local function gain(self,x,y,w)
  local m=self.compare
  if m then
    label(self,"A",x,y,22,24,0,m.token and soft() or accent())
    label(self,m.name,x+24,y,w-24,24,15,m.token and soft() or primary(),0,not m.token)
    return
  end
  local auto=self.listenAuto
  local sx,sw=x+40,w-158
  local hot=not self.cargo and self:hit(sx-4,y,sw+59,24,"PREVIEW LEVEL / RIGHT RESET")
  if hot and self.left and self.x<=sx+sw+2 then drag_mode="listen" end
  if drag_mode=="listen" and self.down then self:setListen(-49+37*clamp((self.x-sx)/sw,0,1),auto)
  elseif hot and self.wheel~=0 then self:setListen(self.listenDB+(self.wheel>0 and 1 or -1),auto)
  elseif hot and self.right then self:setListen(-18,auto) end
  local db=self.listenDB
  local fill=floor((db+49)*sw/37+.5)
  label(self,"VOL",x,y,36,24,14,soft(),0,true)
  rect(sx,y+9,sw,6,night.on and night.edge or BORDER_LAV)
  rect(sx,y+9,fill,6,night.on and MINT or INDIGO)
  rect(sx+fill-3,y+4,6,16,hot and accent() or primary())
  label(self,db<=-49 and "MUTE" or db.." dB",sx+sw+3,y,56,24,14,primary(),.5,true)
  if button(self,x+w-56,y,56,24,"AUTO","TAME LOUD SAMPLES",auto and "mint" or "light")==1 then
    self:setListen(db,not auto)
  end
end

-- Only show destination tracks when actually carrying audio. A wheel over
-- these rows never scrolls the sample list or alters the selected track.
local function destinations(self,x,y,w,h,tip)
  local count=r.CountTracks(0)
  local rows=max(1,h//26)
  local rh=min(34,h//rows)
  local at=self.dropAt
  if not at then
    local t=self:target()
    at=t and floor(get_tr_num(t,"IP_TRACKNUMBER",1))-1-rows//2 or 0
  end
  if self:hit(x,y,w,h) and self.wheel~=0 then at=at+(self.wheel>0 and -3 or 3) end
  at=clamp(at,0,max(0,count-rows));self.dropAt=at
  for j=1,min(rows,count-at) do
    local t=r.GetTrack(0,at+j-1)
    local top=y+(j-1)*rh
    local hot=self:hit(x,top,w,rh,tip or "INSERT AT EDIT CURSOR")
    if hot then self.dropRow=t end
    rect(x,top,w,rh-2,hot and MINT or night.on and night.key or CREAM)
    rect(x+4,top+4,4,rh-10,get_track_color_rgb(t) or accent())
    label(self,string.format("%02d   %s",at+j,self:trackLabel(t)),x+14,top,w-20,rh-2,16,hot and DEEP or primary())
  end
  if count==0 then label(self,"NO TRACKS",x,y,w,h,16,soft(),.5) end
end

-- MATCH reports the pre-FX source RMS used for the candidate trim and the
-- separate post-FX output meter. Only the pre-FX pair feeds the gain.
local function matchDb(v)
  if v==nil then return "--" end
  if v==-math.huge or v<-200 then return "-INF" end
  return string.format("%.1f",v)
end
local function matchSigned(v)
  if v==nil then return "--" end
  if v==0 then return "0.0" end
  return string.format("%+.1f",v)
end
local function matchLines(mm,full)
  local lines={}
  if not mm then return lines end
  if not mm.available then
    return {{"MATCH N/A / UPDATE DECK",soft()},
            {"RMS "..string.format("%g",(mm.windowMs or 0)/1000).."S PRE-FX / B ONLY",soft()},
            {"NO WRITE",soft()}}
  end
  local window=string.format("%g",(mm.windowMs or 0)/1000)
  local state=mm.state or "IDLE"
  if not full then
    return {{"RMS "..window.."S PRE-FX / "..state.." / NO WRITE",soft()}}
  end
  lines[#lines+1]={"RMS "..window.."S PRE-FX / GATE "..mm.gateDb,soft()}
  lines[#lines+1]={"SRC A "..matchDb(mm.originalDb).." B "..matchDb(mm.candidateDb).." DB",primary()}
  lines[#lines+1]={"OUT "..matchDb(mm.outputDb).." POST-FX",soft()}
  local gain=matchSigned(mm.gainDb)
  local stateLine
  if state=="OFF" then stateLine="MATCH OFF / NO WRITE"
  elseif state=="NO CANDIDATE" then stateLine="PICK B / NO WRITE"
  elseif state=="UNAVAILABLE" then stateLine="MATCH N/A / UPDATE DECK"
  elseif gain=="--" then stateLine=state.." / NO WRITE"
  else stateLine=state.." "..gain.." DB / NO WRITE" end
  lines[#lines+1]={stateLine,(mm.limited or state=="MEASURE FAILED" or state=="TRIM FAILED") and accent() or primary()}
  return lines
end

-- L03: SYNC / PITCH / LOOP / HALF / 2X plus the shared tempo summary. The
-- SRC button edits the per-machine manual source BPM (L02 tags) for files
-- whose tempo is unknown or wrong. Fallback always reads 原速 / ORIGINAL.
local function syncBar(self,x,y,w,m,s)
  local origin=x
  local function key(bw,name,tip,style)
    local k=button(self,x,y,bw,22,name,tip,style)
    x=x+bw+3
    return k
  end
  local k
  k=key(43,"SYNC","FOLLOW PROJECT TEMPO / BEAT-ALIGNED LOOP",self.syncOn and "rose" or "light")
  if k then self:syncToggle("sync",k==2);return true end
  k=key(47,"PITCH","PRESERVE PITCH WHEN SPEED CHANGES",self.syncPitch and "mint" or "light")
  if k then self:syncToggle("pitch",k==2);return true end
  k=key(42,"LOOP","LOOP THE PREVIEW",self.syncLoop and "mint" or "light")
  if k then self:syncToggle("loop",k==2);return true end
  k=key(40,"HALF","HALF SPEED 0.5x / RIGHT: 1x",self.syncRate==0.5 and "rose" or "light")
  if k then self:syncToggle("half",k==2);return true end
  k=key(28,"2X","DOUBLE SPEED 2x / RIGHT: 1x",self.syncRate==2 and "rose" or "light")
  if k then self:syncToggle("double",k==2);return true end
  local by=y+25
  local style=m and (m.manualBpm and "gold" or (not m.sourceBpm and "rose" or "light")) or "light"
  k=button(self,origin,by,34,22,"SRC","SOURCE BPM: CLICK TO ENTER MANUAL / RIGHT: CLEAR MANUAL",style)
  if k then
    if k==2 then self:clearSourceBpm(s) else self:editSourceBpm(s) end
    return true
  end
  local info,tag=sampleSync.describe(m)
  local tx=origin+38
  local tw=w-(tx-origin)-(tag and 64 or 0)
  local color=m and m.fallback and CORAL or (m and m.active and accent() or soft())
  label(self,info,tx,by,tw,22,12,color,0,m and m.active and true or nil)
  if tag then label(self,tag,tx+tw+2,by,62,22,11,soft(),1,true) end
end

local function monitor(self,width,height,ink,line,paper,stripe)
  local x,y,w,h=10,260,width-16,height-8
  rect(x,y,w,h,line);rect(x+1,y+1,w-2,h-2,paper)
  rect(x+2,y+2,w-4,30,stripe)
  local c=accent()
  if self.cargo and self.cargo.kind=="SAMPLE" and
    (self.cargo.moved or abs(self.x-self.cargo.x)+abs(self.y-self.cargo.y)>=6) then
    destinations(self,x+5,y+34,w-10,h-38)
    return
  end
  self.dropAt=nil
  if focus.toggle(self,x+7,y+4,true) then return true end
  for i,v in ipairs({5,11,17,9,13,5}) do rect(x+42+i*4,y+17-v//2,2,v,c) end
  px("SAMPLES",x+76,y+10,2,primary())
  local m=self.compare
  local s
  if m then
    s=m.token and m.candidate or m.original
    if not s then s={path=m.path,name=m.name,duration=0} end
  else s=self.sample end
  local view
  if s and not m then
    view=self:sampleSyncModel(s,self.sampleRow or {path=s.path,name=s.name})
  end
  self.syncView=view
  if s then
    local offS=s.path and r.file_exists and not r.file_exists(s.path)
    if offS then
      label(self,"OFFLINE",x+w-71,y+2,64,30,14,CORAL,1,true)
    else
      local duration=view and view.effectiveDuration or s.duration or 0
      if m and m.token and s==m.candidate and m.plan and m.plan.ok and m.plan.mode=="sync" then
        duration=m.plan.effective or duration
      end
      label(self,string.format("%.2f s",duration),x+w-71,y+2,64,30,15,soft(),1,true)
    end
  end
  local candOff=m and m.candidate and m.candidate.path and r.file_exists and not r.file_exists(m.candidate.path)
  local shownOff=s and s.path and r.file_exists and not r.file_exists(s.path)
  local bottom=y+h-5
  local mm=m and m.match
  local report,reportH
  if mm then
    if h>=250 then report,reportH=matchLines(mm,true),62
    elseif h>=215 then report,reportH=matchLines(mm,false),18 end
  end
  if reportH then bottom=bottom-reportH end
  local tags=h>=290 and not self.scan and self.directory and not mm
  if tags then
    local cols=w<280 and 3 or 4
    local bands=#self.soundCategories//cols
    local band=clamp((h-200)//bands,25,33)
    bottom=bottom-band*bands-8
    rect(x+8,bottom+4,w-16,1,line)
    for i,cat in ipairs(self.soundCategories) do
      local a,b=cell(x+6,w-9,(i-1)%cols+1,cols)
      local active=self.fileCategory==cat[1]
      local k=button(self,a,bottom+9+(i-1)//cols*band,b,band-3,cat[1],cat[2],active and "rose" or "light")
      if k then
        self.fileCategory=(k==1 and not active) and cat[1] or nil
        self:fileFilter(self.fileQuery)
        return true
      end
    end
  end
  gain(self,x+8,bottom-24,w-16)
  if report then
    local ry=bottom+(reportH==18 and 2 or 4)
    for i,row in ipairs(report) do
      label(self,row[1],x+12,ry+(i-1)*14,w-24,14,11,row[2],0,true)
    end
  end
  local top=y+36
  if bottom-top>=87 then
    if s then
      if sampleStar(self,s,x+5,top,26,soft()) and self.starSamples then return true end
      local isB=m and self:sameSample(m.candidate,s)
      if isB then label(self,"B",x+28,top,20,26,0,m.token and c or soft()) end
      local inset=isB and 51 or 30
      local folderTarget=m and (m.candidate or m.original) or self.sample
      local dirW=46
      local reserve=folderTarget and folderTarget.path and (dirW+6) or 0
      label(self,s.name,x+inset,top,w-inset-8-reserve,26,detailSize(self),primary(),0,true)
      if reserve>0 then
        local offTarget=folderTarget.path and r.file_exists and not r.file_exists(folderTarget.path)
        local tip=offTarget and "CANDIDATE OFFLINE / OPEN SAMPLE FOLDER" or
          (m and m.candidate and "GO TO B CANDIDATE FOLDER / BACK RETURNS" or
           "GO TO SAMPLE FOLDER / BACK RETURNS")
        local k=button(self,x+w-dirW-4,top+1,dirW,24,"DIR",tip,"light")
        if k==1 then self:returnSampleFolder(folderTarget);return true end
      end
    else label(self,"AUDITION",x+10,top,w-20,26,15,soft(),0,true) end
    top=top+28
  end
  local syncH=(view and h>=180) and 52 or 0
  local wh=bottom-top-28-syncH
  local start,sw=x+7,w-14
  self.waveY,self.waveHeight=top,wh
  self.syncY=syncH>0 and (top+wh+2) or nil
  local mid=top+wh//2
  rect(start,top,sw,wh,night.on and night.bg or C(235,231,247))
  local function offlineNotice()
    local msg=shownOff and "SAMPLE OFFLINE" or candOff and "B CANDIDATE OFFLINE"
    if not msg then return end
    local bw=min(sw-8,170)
    local by=wh>=40 and (top+wh-20) or top+2
    rect(start+2,by,bw,18,night.on and C(62,30,38) or C(255,232,232))
    label(self,msg,start+6,by,bw-8,18,12,CORAL,0,true)
  end
  if not s or not s.wave then
    if not shownOff then offlineNotice() end
    local msg=shownOff and "SAMPLE OFFLINE" or s and "No waveform" or
      not self.directory and "Choose a library" or "Click a file to listen"
    label(self,msg,start+4,top,sw-8,wh,16,shownOff and CORAL or soft(),.5)
    if syncH>0 then syncBar(self,start,self.syncY,sw,view,s) end
    return
  end
  local hot=not m and self:hit(start,top,sw,wh,"CLICK: SEEK / RIGHT OR ESC: STOP")
  if hot and self.left then self:listen(s,(self.x-start)/sw)
  elseif hot and self.right then self:stopSample() end
  local t=self:mixTime(s)
  local progress=clamp((t or (self.samplePos or 0)*.001)/s.duration,0,1)
  local bars=min(#s.wave,sw//2)
  local full=night.on and MINT or INDIGO
  local a=wh>=95 and 20 or 3
  rect(start,mid,sw,1,full,.38)
  for i=0,bars-1 do
    local peak=0
    for j=1+i*#s.wave//bars,(i+1)*#s.wave//bars do peak=max(peak,s.wave[j]) end
    local bh=max(1,floor(sqrt(peak)*(wh-2*a)+.5))
    local col=i*sw//bars
    rect(start+col,mid-bh//2,max(1,(i+1)*sw//bars-col-1),bh,i/bars<progress and c or full)
  end
  -- Source beat grid (quarter notes) for checking beat alignment by eye.
  local beats=view and view.sourceBeats
  if beats and beats>=1 and beats<=512 then
    local perBar=view.beatsPerBar
    for k=1,floor(beats+1e-6)-1 do
      local tx=start+floor(k/beats*(sw-1))
      local bar=perBar and perBar>0 and abs(k/perBar-floor(k/perBar+.5))<1e-6
      rect(tx,top,1,wh,(bar and ink or full),bar and .5 or .22)
    end
  end
  if self.playingFile or t then rect(start+floor(progress*(sw-1)),top,2,wh,ink) end
  if hot then rect(floor(self.x),top,1,wh,c) end
  offlineNotice()
  if wh>=95 then
    label(self,string.format("%.2f s",hot and (self.x-start)/sw*s.duration or progress*s.duration),start+6,top,sw-12,20,14,soft())
    local state=m and "TRACK LEVEL" or self.playingFile and (self.syncPlaying and self.syncPlaying.beatLoop and "SYNC LOOP" or "PLAYING") or "PREVIEW"
    label(self,state,start+6,top,sw-12,20,14,c,1,true)
  end
  if syncH>0 then syncBar(self,start,self.syncY,sw,view,s) end
end
focus.label,focus.accent,focus.primary,focus.soft=label,accent,primary,soft
focus.button,focus.destinations=button,destinations
function focus.shelfHeight(height) return clamp(height-140,48,66) end
local function metaBar(self,y,u)
  local bpmName,keyName,barsName,unkName=self:metaLabels()
  local mx=u
  local function item(bw,name,tip,style)
    local k=button(self,mx,y,bw,26,name,tip,style)
    mx=mx+bw+4
    return k
  end
  local k
  k=item(90,bpmName,"BPM FILTER: NEAR PROJECT TEMPO / RANGE / RIGHT CLEAR",self:metaBpmActive() and "rose" or "light")
  if k then self:metaButtonAction("bpm",k==2);return true,mx-4 end
  k=item(46,keyName,"KEY FILTER / RIGHT CLEAR",self.metaKey and "rose" or "light")
  if k then self:metaButtonAction("key",k==2);return true,mx-4 end
  k=item(58,barsName,"BAR COUNT FILTER / RIGHT CLEAR",self.metaBars and "rose" or "light")
  if k then self:metaButtonAction("bars",k==2);return true,mx-4 end
  k=item(54,unkName,"UNKNOWN TAGS: SHOWN WHEN FILTERING / RIGHT RESET",self.metaUnknown==false and "rose" or "light")
  if k then self:metaButtonAction("unknown",k==2);return true,mx-4 end
  return false,mx-4
end
local function matchReadout(m)
  local mm=m and m.match
  if not mm then return nil end
  if not mm.available then return "N/A",soft() end
  if not mm.on then return "OFF",soft() end
  if not m.candidate then return "PICK B",soft() end
  if mm.gainDb==nil then return "--",soft() end
  local gain=mm.gainDb
  local text=gain==0 and "0.0 DB" or string.format("%+.1f DB",gain)
  -- Emphasize only when that trim is actually riding the sounding B Trial.
  local riding=m.token and mm.appliedDb==gain
  return text,riding and accent() or primary()
end
local function compareBar(self,x,w,height,line,stripe)
  local m=self.compare
  local u=x+6
  local function key(bw,name,tip,style,off)
    local k=button(self,u,327,bw,26,name,tip,style,off)
    u=u+bw+4
    return k==1,k==2
  end
  local start=x+w-206
  if not m then
    if key(83,"LOCATE","FIND SELECTED ITEM SOURCE") then self:locateItem();return true end
    if key(86,"IN MIX","COMPARE ON SELECTED ITEM","normal") then
      self:startMix();return true
    end
    local metaEnd=u
    local hit
    hit,metaEnd=metaBar(self,327,u)
    if hit then return true end
    -- PROJECT MEDIA sits after the tag filters so existing controls keep their
    -- places in narrow docks and in the keyboard-free click flow.
    local projX=metaEnd+4
    if button(self,projX,327,46,26,"PROJ","PROJECT MEDIA: COLLECT / CHECK OFFLINE / RELINK","light")==1 then
      self:projectMediaMenu();return true
    end
    local selected=self:selectedAudioName()
    local labelX=projX+50
    if start-labelX-8>90 then
      label(self,selected and ("A   /   "..selected) or "Select one audio item to compare",
        labelX,327,start-labelX-6,26,15,soft())
    end
  else
    local mm=m.match
    local on=mm and mm.on and mm.available
    local tip=not (mm and mm.available) and "LOUDNESS MATCH / NEW DECK REQUIRED" or
      (on and "MATCH CANDIDATE LEVEL / CLICK: OFF" or "MATCH CANDIDATE LEVEL / CLICK: ON")
    if key(68,"MATCH",tip,on and "mint" or "light") then
      self:toggleMatch();return true
    end
    if key(84,"IN MIX","END COMPARISON ON SELECTED ITEM","mint") then self:cancelMix();return true end
    if key(38,"A","ORIGINAL ITEM",not m.token and "rose" or nil) then self:originalMix();return true end
    local bLeft,bRight=key(34,"B","LAST CANDIDATE / RIGHT: FOLDER",m.token and "mint" or nil,not m.candidate)
    if bLeft then self:auditionMix(m.candidate);return true end
    if bRight and m.candidate then self:returnSampleFolder(m.candidate);return true end
    if key(70,"APPLY","REPLACE THIS TAKE ONLY","gold",not m.token) then self:applyMix();return true end
    if key(78,"CANCEL","RESTORE ORIGINAL / ESC") then self:cancelMix();return true end
    local text,color=matchReadout(m)
    if text then
      local room=start-u-2
      if room>=26 then
        label(self,text,u+2,331,room,18,room>=30 and 11 or 10,color,0,true)
      end
    end
  end
  rect(x+4,356,w-8,1,line)
  u=start
  -- Number keys also work over the large waveform to the left of the shelf.
  return ui.draw(self,"BASKET",{x=x,w=w,height=height,line=line,stripe=stripe,key=key,
                                keyX=10,keyW=fit.rectW-14})
end
function focus.header(self,x,w,height,ink,dim,line,paper,stripe)
  self.rackText={}
  if monitor(self,x,height,ink,line,paper,stripe) then return true end
  rect(x+2,262,w-4,61,stripe)
  rect(x+4,323,w-8,1,line)
  if height>=188 and compareBar(self,x,w,height,line,stripe) then return true end
  local dir=self.directory
  local locked=not dir or self.scan~=nil
  local u=x+6
  local function key(y,bw,name,tip,style,off)
    local k=button(self,u,y,bw,26,name,tip,style,off)
    u=u+bw+4
    return k
  end
  local k=key(265,57,"OPEN","CHOOSE LIBRARY / RIGHT REFRESH","normal")
  if k then self:fileAction("pick",k==2);return true end
  if key(265,56,self.returnSearch and "BACK" or "UP","BACK TO RESULTS OR PARENT",nil,
    not self.returnSearch and (not dir or dir==self.libraryRoot))==1 then self:fileAction("up");return true end
  if key(265,57,"ROOT","LIBRARY ROOT",nil,not dir)==1 then self:fileAction("root");return true end
  local first=not self.fileDeep and self.fileRows[self.offsets[3]+1]
  local parentIndex=first and first.parentIndex
  local parent=parentIndex and self.fileRows[parentIndex]
  local path=parent and parent.path or dir
  local clear=self.fileQuery~="" or self.fileType or self.fileKind or self.fileCategory or self:metaFilterActive()
  local edge=x+w-6
  local compactMix=self.compare and w<920
  local search=min(floor(w*.46),edge-u-(compactMix and 229 or 122))
  local sx=edge-search
  local pw=sx-u-5
  if path then
    local hot=self:hit(u,265,pw,26,self.fileDeep and "JUMP TO FOLDER" or "FOLD / RIGHT: JUMP TO FOLDER")
    if hot then rect(u,265,pw,26,paper) end
    local trail=path:gsub("[/\\]$",""):gsub("[/\\]","  /  ")
    if self.rootClosed and not self.fileDeep then trail="+ "..trail end
    if compactMix and not hot then
      -- Hover restores the path and its folder actions in short headers.
      local _,_,status,kind=self:compareModeInfo(self.compare)
      label(self,status,u+4,265,pw-8,26,13,kind=="bad" and accent() or primary(),0,true)
    else
      folderIcon(u+6,275,night.on)
      label(self,trail,u+28,265,pw-32,26,detailSize(self),primary(),0,true)
    end
    if hot and self.left and not self.fileDeep then self:toggleFolder(parent,parentIndex);return true
    elseif hot and (self.left or self.right) then
      if parent then self:fileFolder(parent.path) else self:fileAction("path") end
      return true
    end
  else label(self,"Sample library",u+6,265,pw-8,26,detailSize(self),soft()) end
  local sw=search-(clear and 32 or 0)
  k=focus.searchField(self,"samples",self.fileQuery,"Find samples...",sx,sw,"SEARCH SUBFOLDERS / SHIFT: DIALOG",locked)
  if k then
    if k==2 then self:fileFilter("")
    elseif self.shift then self:fileAction("find")
    else
      self:searchStart("samples",self.fileQuery or "",{
        apply=function(v) self:fileFilter(v) end,
        move=function(dir) self:stepSampleDir(dir) end,
      })
    end
    return true
  end
  if clear and button(self,edge-28,265,28,26,"X","CLEAR SEARCH AND FILTERS","rose")==1 then
    self:fileAction("clear");return true
  end
  u=x+6
  k=key(295,54,"FAV","STARRED SAMPLES / RIGHT: FOLDERS",self.starSamples and "rose" or "light")
  if k then
    if k==1 and not locked then self:favoriteSamples() else self:sampleMenu(false) end
    self.rackNext=nil;return true
  end
  if key(295,84,"RECENT","RECENT FILES AND FOLDERS",nil,#self.recent==0)==1 then
    self:sampleMenu(true);self.rackNext=nil;return true
  end
  k=key(295,75,self.fileCategory or "SOUND","FILTER SOUND / RIGHT RESET",self.fileCategory and "rose" or "light",locked)
  if k then self:fileAction("category",k==2);return true end
  k=key(295,67,self.fileKind or self.fileType or "TYPE","LOOP / ONE SHOT / FORMAT",(self.fileKind or self.fileType) and "rose" or "light",locked)
  if k then self:fileAction("type",k==2);return true end
  if key(295,69,"MEDIA","OPEN MEDIA EXPLORER")==1 then self:media(self.sample and self.sample.path or dir) end
  u=u+6
  for i=-1,1,2 do
    local idx=self.sampleSize+i
    if key(295,33,i<0 and "A-" or "A+","TEXT SIZE / RIGHT RESET",nil,idx<1 or idx>#focus.sizes) then
      self.sampleSize=self.right and 2 or idx
      r.SetExtState(ns,"sampleSize",tostring(self.sampleSize),true)
      self.rackNext=nil;self.keepSample=true
      return true
    end
  end
  -- Keep IN MIX controls away from OPEN, the path and the editor.
  local m=self.compare
  if m then
    local name,tip,status,kind=self:compareModeInfo(m)
    k=key(295,74,name,tip,kind=="bad" and "rose" or m.mode~="keep" and "mint" or "light")
    if k then self:cycleCompareMode(k==2 and -1 or 1);return true end
    if not compactMix then label(self,status,u,295,x+w-208-u,26,13,kind=="bad" and accent() or soft(),0,true) end
  end
end
function focus.pages(self,edge,at,last,rows,n)
  if button(self,edge-68,295,29,26,"<","PREVIOUS ROWS",nil,at==0)==1 then return -1 end
  if button(self,edge-35,295,29,26,">","NEXT ROWS",nil,at==last)==1 then return 1 end
  return 0
end
function focus.range(self,edge,at,rows,n)
  if n<=rows then focus.pages(self,edge,0,0,rows,n) end
  local badge=self.sampleIndexBadge and self:sampleIndexBadge(n)
  local txt=badge or (self.searchBusy and "SCAN  "..n or n==0 and "0 / 0" or (at+1).."-"..min(at+rows,n).." / "..n)
  local bw=self.compare and min(125,edge-self.sampleLeft-620) or 125
  label(self,txt,edge-77-bw,295,bw,26,14,soft(),1)
end

function focus.list(self,x,w,top,available,at,rh,rows,ink,dim,line,stripe)
  local n=#self.fileRows
  local dark=night.on
  local sz=focus.sizes[self.sampleSize]
  if n==0 then
    local badge=self.sampleIndexBadge and self:sampleIndexBadge(0)
    local idx=self.sampleIdx and self.sampleIdx.idx
    local text=self.scan and "Reading folder..." or
        (idx and idx.limited and not self.searchBusy) and
          ("Index limited: "..tostring(idx.limitReason or "rows").." / partial results, right-click OPEN to refresh") or
        badge or self.searchBusy and "Searching subfolders..." or
        self.starSamples and #self.starPaths==0 and "Use the star beside a sample to save it here" or
        self.rootClosed and not self.fileDeep and "Click the folder path above to expand" or
        self.fileDeep and "No matches" or "No audio files in this folder"
    local cy=top+available//2
    if not self.directory then
      if button(self,x+w//2-88,cy-14,176,28,"OPEN LIBRARY","CHOOSE A FOLDER","rose")==1 then
        self:fileFolder();self.rackNext=nil
      end
    else label(self,text,x+10,cy-14,w-20,28,17,soft(),.5) end
    return
  end
  local right=x+w-(n>rows and 16 or 0)
  local metaW=min(118,max(92,floor(w*.17)))
  for i=at+1,min(n,at+rows) do
    local row=self.fileRows[i]
    local y=top+(i-at-1)*rh
    local cy=y+rh//2
    local active=self.sample and row.path==self.sample.path
    local playing=self.playingFile==row.path or self.compare and self.compare.token and self:sameSample(self.compare.candidate,row)
    local indent=self.fileDeep and 0 or min(8,row.depth or 0)*14
    local metaX=not row.dir and (right-153-metaW-4) or nil
    local overMeta=metaX and self.x>=metaX and self.x<metaX+metaW and self.y>=y and self.y<y+rh
    local tip=row.dir and "EXPAND / FOLD / RIGHT: OPEN FOLDER" or overMeta and "CLICK: EDIT TAGS / RIGHT: CLEAR OR UNDO" or
      self.fileDeep and "RIGHT: REVEAL IN FOLDER" or "CLICK: LISTEN / DRAG: INSERT"
    local hot=not self.scrollGrab and not self.cargo and self:hit(x+3,y,right-x-6,rh,tip)
    local bg
    if row.dir then
      bg=dark and (hot and C(83,66,72) or C(56,49,62)) or (hot and C(255,224,184) or C(255,241,219))
    elseif active then bg=dark and C(83,53,86) or C(255,216,230)
    elseif hot then bg=dark and night.key or C(231,225,253)
    elseif (i-at)%2==0 then bg=stripe end
    if bg then rect(x+3,y,right-x-6,rh-1,bg) end
    if indent>0 then rect(x+7+indent,y,1,rh,line) end
    local bx=x+10+indent
    if row.dir then
      local c=dark and YELLOW or C(134,76,39)
      for j=0,4 do
        if row.open then rect(bx+j,cy-2+j,9-2*j,1,c) else rect(bx+2+j,cy-4+j,1,9-2*j,c) end
      end
      folderIcon(bx+15,cy-3,dark)
      label(self,row.name,bx+39,y,right-bx-126,rh,sz,c,0,true)
      label(self,row.reading and "..." or row.open and tostring(#row.children) or "FOLDER",right-89,y,75,rh,14,c,1,true)
      if hot and self.right then self:fileFolder(row.path);return end
      if hot and self.left then self:toggleFolder(row,i);return end
    else
      if active then rect(x+3,y,3,rh-1,accent()) end
      if sampleStar(self,row,bx,y,rh,soft()) then return end
      local c=active and (dark and PINK_L or C(135,39,82)) or primary()
      local audio=dark and MINT or C(84,82,153)
      for j,v in ipairs(playing and {5,11,16,8,12} or {4,8,12,6,4}) do
        rect(bx+22+j*2,cy-v//2,1,v,playing and accent() or audio)
      end
      local cut=right-153
      label(self,row.category or "OTHER",cut,y,70,rh,14,active and c or audio,.5,true)
      label(self,row.kind or row.type,right-80,y,67,rh,14,soft(),1,true)
      if metaX then
        local meta=self:metaFor(row.path,row)
        local manual=meta.manual and (meta.manual.bpm or meta.manual.key or meta.manual.bars)
        local metaColor=manual and accent() or self:metaFilterActive() and audio or soft()
        label(self,self:metaTagText(row.path,row),metaX,y,metaW,rh,12,metaColor,.5,manual and true or nil)
        cut=metaX-4
      end
      if self.fileDeep and row.rel and row.rel~="" then
        local col=min(metaX and 110 or 360,floor(w*.25))
        label(self,row.rel:gsub("[/\\]$",""):gsub("[/\\]"," / "),cut-col,y,col-12,rh,detailSize(self),soft())
        cut=cut-col
      end
      label(self,row.name,bx+39,y,cut-bx-48,rh,sz,c,0,active)
      if overMeta and (self.left or self.right) and self:same() then
        if self.right then self:metaTagMenu(row) else self:editSampleMeta(row) end
        return
      end
      if hot and self.right and self.fileDeep then self:revealSample(row);return end
      if hot and self.left and self:same() then self:beginDrop("SAMPLE",nil,row,row.name) end
    end
  end
end
end)()
