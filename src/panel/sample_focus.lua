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
local function label(self,str,x,y,w,h,sz,c,align,bold,role)
  if not str or w<5 then return end
  local list=self.rackText or {}
  self.rackText=list
  list[#list+1]={str,x,y,w,h,sz,c,align,bold,role}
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
-- Front-panel legends share the deck font. Stamp at device resolution,
-- fitting whole glyphs only. Names and editable text keep the OS font.
-- Cache only the fixed glyph geometry at the current dock scale. No
-- project names, search strings or off-screen surfaces are retained.
local stamps={}
local function stamp(font,g,d)
  local runs={}
  for _,v in ipairs(g.runs) do
    local a,b=(v[1]*d+3)//7,(v[2]*d+3)//7
    runs[#runs+1]={a,b,((v[1]+v[3])*d+3)//7-a,((v[2]+1)*d+3)//7-b}
  end
  font[g]=runs
  return runs
end
local function legend(s,x,y,width,height,want,c,align)
  if #s==0 or #s>23 then return false end
  local n=-1
  for i=1,#s do
    local g=GR[s:sub(i,i)]
    if not g then return false end
    n=n+g.w+1
  end
  local d=min(want,floor(height-3),floor(width*7/n))
  -- At narrow dock widths the native 5x7 stamp stays legible where
  -- rounding a larger system font would truncate even a short tab name.
  if d<7 then return false end
  if d<9 then d=7 end
  local left=floor(x+(width-n*d/7)*(align or .5)+.5)
  local top=floor(y-d/2+.5)
  local font=stamps[d]
  if not font then font={};stamps[d]=font end
  GFX.set(c[1],c[2],c[3],1)
  local advance=0
  local box=GFX.rect
  for i=1,#s do
    local g=GR[s:sub(i,i)]
    local gx=left+(advance*d+3)//7
    local runs=font[g] or stamp(font,g,d)
    for k=1,#runs do
      local v=runs[k]
      box(gx+v[1],top+v[2],v[3],v[4])
    end
    advance=advance+g.w+1
  end
  return true
end
function work:drawRackText()
  if not self.rackText then return end
  local fontSize=self.rackFontSize or focus.sizes[self.sampleSize or 2]
  local viewport=fit.parts[#fit.parts]
  local zoom=viewport[8]/viewport[4]
  local mainH,smallH=floor(10.2*zoom+.5),max(9,floor(8.6*zoom+.5))
  if fit.sideTabs then mainH,smallH=floor(12*zoom+.5),floor(10*zoom+.5) end
  if stamps.scale~=mainH then stamps={scale=mainH} end
  local last
  for _,a in ipairs(self.rackText) do
    local s,x,y,w,h,sz,c,align,bold=table.unpack(a,1,9)
    local bar=fit.sideTabs and y>=fit.sideTabs[2] and fit.sideTabs
    local p=bar or fit.navPart and y<296 and fit.navPart or viewport
    local sx,sy=p[7]/p[3],p[8]/p[4]
    local role=a[10]
    local nav=role=="tab" and y<265
    local main=role=="pad" or role=="key" or nav
    local lcd=sz==0 or role and self.singlePage
    local height=main and mainH or smallH
    if bar then height=floor(14*sy+.5)
    elseif nav and fit.rackW<1120 then height=smallH end
    if fit.navPart and p==viewport and (y<p[2]-1 or y+h>p[2]+p[4]+1) then
      -- Text is drawn in physical coordinates, after the clipped blit.
    elseif self.cargo and self.cargo.moved and y<285 then
      -- The drop target temporarily owns the top line.
    elseif not (lcd and legend(s,p[5]+(x-p[1])*sx,p[6]+(y-p[2]+h*.5)*sy,
        w*sx,h*sy,max(9,height),c,sz==0 and .5 or align)) then
      if sz==0 then sz=14;align=.5 end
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
      local minSize=sx<.85 and 9 or 11
      if role and tw>w*sx and pxSize>minSize then
        local adjusted=max(minSize,floor(pxSize*w*sx/tw))
        GFX.setfont(slot,face,adjusted,bold and string.byte("b") or 0)
        last=nil
        tw,th=GFX.measurestr(s)
      end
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
  local hot=not self.cargo and self:hit(x,y,w,h,hint)
  local fg=hot and DEEP or night.on and night.frost or INDIGO
  focus.cap(x,y,w,h,hot and PINK_L or nil,hot and self.down,hot)
  local cx,cy=x+w//2,y+h//2
  for dx=-1,1,2 do for dy=-1,1,2 do
    local u=cx+(dx<0 and -6 or 2)
    local v=cy+(dy<0 and -6 or 2)
    rect(u,v+((dy<0)==full and 3 or 0),4,1,fg)
    rect(u+((dx<0)==full and 3 or 0),v,1,4,fg)
  end end
  return hot and self.left
end
local function button(self,x,y,w,h,name,hint,style,off,sz)
  local hot=not off and not self.cargo and self:hit(x,y,w,h,hint)
  local a=colors[style or "light"]
  local clear=a==colors.light or off
  local key=not clear and a[1] or nil
  local ink=clear and primary() or a==colors.normal and WHITE or a[5]
  if off then ink=mix(soft(),night.on and night.bg or CREAM_D,.33) end
  local pressed=hot and self.down
  focus.cap(x,y,w,h,key,pressed,hot)
  if sz then
    label(self,name,x+3,y+(pressed and 1 or 0),w-6,h,sz,ink,.5,true,"key")
  else label(self,name,x,y+(pressed and 1 or -1),w,h,0,ink) end
  if hot then return self.left and 1 or self.right and 2 or nil end
end
-- Four engraved icons on the cartridge selector. Small docks keep the
-- same hit boxes and omit the icon before sacrificing the label.
local function navIcon(id,x,y,c)
  if id==1 then
    for i=0,2 do
      rect(x+1+i*4,y,1,11,c)
      rect(x+i*4,y+({2,6,3})[i+1],3,3,c)
    end
  elseif id==2 then
    for k=0,6,6 do
      frame(x,y+k,12,5,c)
      rect(x+2,y+k+2,4,1,c);rect(x+9,y+k+2,1,1,c)
    end
  elseif id==3 then
    rect(x,y+4,3,3,c);rect(x+2,y+5,4,1,c)
    rect(x+5,y+1,1,9,c)
    for k=0,8,8 do rect(x+5,y+k+1,5,1,c);rect(x+9,y+k,3,3,c) end
  else
    for i,v in ipairs({3,7,11,5,9,3}) do rect(x+i*2-2,y+(11-v)//2,1,v,c) end
  end
end

-- Keep the hardware bevel for the next action. Nav links, filters and
-- switches have their own silhouettes, with a full rectangular hit area.
local function flat(self,x,y,w,h,text,tip,role,on,off,sz,icon,style)
  local hot=not off and not self.cargo and self:hit(x,y,w,h,tip)
  local active=on and not off
  local dim,ink=soft(),primary()
  local mark=night.on and MINT or INDIGO
  local bg=night.on and night.bg or CREAM_D
  local fg=active and mark or hot and ink or dim
  local pressed=hot and self.down
  local nav=type(icon)=="number"
  if nav then
    focus.cap(x,y+1,w-1,h-2,active and PINK or nil,pressed,hot)
    fg=active and DEEP or primary()
    if style=="icons" then
      local pad=fit.sideTabs and clamp((w-95)//3,6,26) or 6
      navIcon(icon,x+pad,y+h//2-5+(pressed and 1 or 0),active and DEEP or night.on and ICE or INDIGO)
      x,w=x+pad+14,w-pad*2-14
    else x,w=x+2,w-5 end
    icon=nil
  elseif role=="pad" or role=="switch" or role=="warn" then
    local pad=role=="pad"
    local led=(role=="warn" or style=="gold") and (night.on and night.gold or YELLOW)
      or style=="mint" and MINT or pad and PINK or MINT
    if active then
      fg=DEEP
      focus.cap(x,y,w,h,led,pressed,hot)
    else
      focus.cap(x,y,w,h,nil,pressed,hot)
      if pad then fg=hot and ink or night.on and ICE or PLUM end
    end
  elseif hot or active then
    rect(x,y,w,h,active and mark or ink,hot and .14 or .07)
  end
  if not nav and role=="tab" and active then rect(x+3,y+h-2,w-6,2,mark) end
  if icon=="pick" then
    local cx=x+w-10
    local cy=y+h//2
    for dy=0,3 do rect(cx+dy-3,cy+dy-1,7-dy*2,1,fg,.9) end
    w,icon=w-13,nil
  elseif icon=="lamp" then
    local lit=active and mark or hot and ink or night.on and night.edge or BORDER_LAV
    local cy=y+h//2
    frame(x+7,cy-4,8,8,lit)
    if active then rect(x+9,cy-2,4,4,lit) end
    x,w,icon=x+16,w-16,nil
  end
  if off then fg=mix(dim,bg,.38) end
  local cy=y+h//2
  if icon=="up" then
    local cx=x+w//2
    for i=0,5 do rect(cx-i-1,cy-6+i,2,2,fg);rect(cx+i,cy-6+i,2,2,fg) end
    rect(cx-1,cy-4,2,11,fg)
  else
    if icon=="star" then
      for _,v in ipairs(starRuns[active and true or false]) do rect(x-2+v[1],cy-5+v[2],v[3],1,fg) end
    elseif icon=="clock" then
      local a=x+10
      rect(a-3,cy-5,7,1,fg);rect(a-3,cy+5,7,1,fg)
      rect(a-5,cy-3,1,7,fg);rect(a+5,cy-3,1,7,fg)
      for i=-1,1,2 do rect(a+i*4,cy-4,1,1,fg);rect(a+i*4,cy+4,1,1,fg) end
      rect(a,cy-3,1,4,fg);rect(a,cy,3,1,fg)
    elseif icon=="folder" then folderIcon(x+5,cy-4,night.on) end
    local inset=icon and (icon=="folder" and 22 or 17) or 0
    local pad=role=="tab" and 0 or 2
    label(self,text,x+inset+pad,y+(hot and self.down and 1 or 0),w-inset-pad*2,h,sz or 14,fg,.5,true,role)
  end
  if hot then return self.left and 1 or self.right and 2 or nil end
end
focus.flat=flat

-- Wide browsers share the keycap, baseline, font and focus indication.
-- A page owns its filter and decides what an explicit Shift-click does.
function focus.searchField(self,target,value,placeholder,x,w,tip,off)
  local editing=self:searchEditing(target)
  local hot=not off and not self.cargo and self:hit(x,265,w,25,tip.." / RIGHT: CLEAR")
  local k=hot and (self.left and 1 or self.right and 2 or nil)
  focus.inlay(x,265,w,25,editing and accent() or hot and (night.on and ICE or INDIGO_L) or nil)
  local ink=editing and primary() or value and value~="" and primary() or soft()
  local delta=target=="samples" and self.sampleSize-2 or target=="routing_wide" and 0
    or ((self.rackFontSize or 21)-21)//3
  local inset=w>=116 and 27 or 10
  if inset>10 then
    local lamp=editing and accent() or soft()
    frame(x+8,271,9,9,lamp,1,2)
    for i=0,4 do rect(x+15+i,278+i,2,2,lamp) end
  end
  label(self,self:searchDisplay(target,value,placeholder),x+inset,265,w-inset-10,25,17+2*delta,ink)
  return k
end
function focus.rackPager(c,self,at,last)
  local x=c.x+c.w-focus.compactSpace
  if flat(self,x-69,265,29,25,"<","PREVIOUS PAGE","ghost",false,at==0,18)==1 then return -1 end
  if flat(self,x-36,265,29,25,">","NEXT PAGE","ghost",false,at==last,18)==1 then return 1 end
  return 0
end
-- The track strip, audition level and sends use the same thumb / rail
-- visual grammar. This is paint only, mouse coordinates stay in the caller.
function focus.rail(x,cy,w,value,color,hot,center)
  local half=w//2
  local t=clamp(value,0,w)
  local start=center and half or 0
  local rim=night.on and night.edge or BORDER_LAV
  rect(x,cy-4,w,8,rim)
  rect(x+1,cy-3,w-2,6,night.on and night.bg or CREAM_D)
  local a,b=min(start,t),max(start,t)
  if b>a then
    rect(x+a,cy-2,b-a,4,color)
    rect(x+a,cy-2,b-a,1,WHITE,.38)
  end
  local u=x+clamp(t,3,w-3)
  local knob=hot and (night.on and WHITE or DEEP) or color
  rect(u-2,cy-6,4,12,knob);rect(u-3,cy-5,6,10,knob)
  rect(u-2,cy-5,4,1,WHITE,.7)
  rect(u-2,cy+4,4,1,DEEP,.3)
  rect(u-1,cy-2,2,4,DEEP,.48)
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
  label(self,"VOL",x,y,36,24,14,soft(),0,true,"lcd")
  focus.rail(sx,y+12,sw,fill,PINK,hot)
  label(self,db<=-49 and "MUTE" or db.." dB",sx+sw+3,y,56,24,14,primary(),.5,true)
  if flat(self,x+w-56,y,56,24,"AUTO","TAME LOUD SAMPLES","switch",auto)==1 then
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
    local k=flat(self,x,y,bw,22,name,tip,"switch",style~="light",false,12)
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
  k=flat(self,origin,by,34,22,"SRC","SOURCE BPM: CLICK TO ENTER MANUAL / RIGHT: CLEAR MANUAL","tab",style=="gold",false,12)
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

-- A quiet monitor, not a simulated signal. The winged headphone only
-- occupies the idle display. The first actual sample replaces it entirely.
local function standby(cx,cy)
  local edge=PERI
  for _,d in ipairs({-1,1}) do
    local x=cx+d*15
    for i=0,2 do
      local len=13-i*3
      local y=cy-4+i*4
      rect(d<0 and x-len or x,y,len,2,edge)
      rect(d<0 and x-len+2 or x,y+2,len-2,2,edge,.68)
    end
    spr("spark",cx+d*38-3,cy-4,1,night.on and night.gold or PINK_D)
    rect(cx+d*9-1,cy-9,3,3,edge)
    rect(cx+d*11-1,cy-6,3,10,edge)
    rect(cx+d*10-2,cy+1,5,8,PINK)
  end
  rect(cx-7,cy-11,15,2,edge)
  spr("heart",cx-7,cy-3,2,PINK)
  rect(cx-5,cy-2,2,2,PINK_LL)
end

-- The browser fits the existing dock. In a tall side dock give the tree
-- the full width, with the same audition controls below it. The blit, text
-- pass and hit tests all consume this viewport in logical pixels.
local panePrefs={}
function focus.sampleLayout(self,p,width,height)
  local points=floor(p[7]/fit.ratio+.5)
  local narrow=max(480,points)
  local tall=fit.sideTabs and height or min(height,floor(p[8]*narrow/p[7]+.5))
  local stack=self.singlePage and (points<720 or fit.sideTabs) and tall>=fit.stackMin
  local key,base,lo,hi,pos
  if stack then
    width,height=narrow,tall
    p[3],p[4]=width,height
    key,base,lo,hi,pos="samplePaneHeight",190,164,min(436,height-266),260+height-3-self.y
  else
    key="samplePaneWidth"
    base=self.singlePage and focus.toolLeft() or clamp(floor(width*.265),258,390)
    -- Short docks need both filter groups on the same line.
    local listMin=self.singlePage and height>=245 and 550 or 640
    lo,hi,pos=self.singlePage and 250 or 258,min(640,width-listMin-10),self.x+3
  end
  -- A temporary clamp when docking in a smaller area never replaces the
  -- preferred size. Store a preference only once on a deliberate release.
  if panePrefs[key]==nil then panePrefs[key]=tonumber(r.GetExtState(ns,key)) or false end
  local size=clamp(floor(panePrefs[key] or base),lo,hi)
  local d=self.sampleSplit
  if d and (d.key~=key or self.down and drag_mode~="sample_split") then
    self.sampleSplit,d=nil,nil
  end
  local cross=stack and self.x or self.y-260
  local hot=not self.cargo and not drag_mode and abs(pos-size)<=5
    and cross>=10 and cross<(stack and width-10 or height-8)
  if hot and self.right then
    panePrefs[key],size=false,clamp(base,lo,hi)
    r.SetExtState(ns,key,"",true)
  elseif hot and self.left then
    d={key=key,start=pos,base=size}
    self.sampleSplit,drag_mode=d,"sample_split"
  end
  if d then
    size=clamp(floor(d.base+pos-d.start+.5),lo,hi)
    if not self.down then
      if size~=d.base then
        panePrefs[key]=size
        r.SetExtState(ns,key,tostring(size),true)
      end
      self.sampleSplit=nil
    end
  end
  if d or hot then
    self.left,self.right,self.wheel=false,false,0
    if GFX.setcursor then GFX.setcursor(stack and 32645 or 32644) end
  end
  self.sampleGripHot=d~=nil or hot
  self.sampleStack=stack and size or nil
  self.sampleWrap=stack or width-size-10<640
  self.sampleNavEnd=stack and min(370,floor(width*.57)) or size
  return stack and 10 or size,width,stack and height-size or height
end

function focus.sampleGrip(self,line)
  if self.cargo then return end
  local hot=self.sampleGripHot
  if hot then self.hover="DRAG TO RESIZE / RIGHT RESET" end
  local p=fit.parts[#fit.parts]
  local stack=self.sampleStack
  local edge=stack and (260+p[4]-stack-3) or self.sampleLeft-3
  local center=stack and p[3]//2 or 260+(p[4]-8)//2
  local ink=self.sampleSplit and accent() or (night.on and MINT or INDIGO)
  local function stroke(a,b,w,h,c,alpha)
    if stack then rect(center+b,edge+a,h,w,c,alpha)
    else rect(edge+a,center+b,w,h,c,alpha) end
  end
  local span=(stack and p[3] or p[4]-8)//2-10
  if hot then stroke(-1,-span,2,span*2,ink,.55) end
  stroke(-2,-23,4,46,hot and ink or line,.8)
  for i=-1,1 do stroke(-1,i*6-1,2,2,hot and DEEP or ink,1) end
end

local function monitor(self,width,height,line)
  local x,y,w,h=10,260,width-16,height-8
  local inset=self.sampleStack and 4 or 36
  if self.sampleStack then y,w,h=y+height,fit.parts[#fit.parts][3]-20,self.sampleStack-8 end
  focus.pane(x,y,w,h,true)
  local c=accent()
  if self.cargo and self.cargo.kind=="SAMPLE" and
    (self.cargo.moved or abs(self.x-self.cargo.x)+abs(self.y-self.cargo.y)>=6) then
    destinations(self,x+5,y+inset-2,w-10,h-inset-2)
    return
  end
  self.dropAt=nil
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
  -- The tab strip owns the entire sidebar. Keep clip length with the clip.
  local durationText,durationInk
  if s then
    local offS=s.path and r.file_exists and not r.file_exists(s.path)
    if offS then
      durationText,durationInk="OFFLINE",CORAL
    else
      local duration=view and view.effectiveDuration or s.duration or 0
      if m and m.token and s==m.candidate and m.plan and m.plan.ok and m.plan.mode=="sync" then
        duration=m.plan.effective or duration
      end
      durationText,durationInk=string.format("%.2f s",duration),soft()
    end
  end
  local candOff=m and m.candidate and m.candidate.path and r.file_exists and not r.file_exists(m.candidate.path)
  local shownOff=s and s.path and r.file_exists and not r.file_exists(s.path)
  -- The list can use every extra row, but the monitor should stay landscape.
  -- The narrow layout scales the two axes independently, so budget height
  -- in screen pixels and convert back to the same units as our hit boxes.
  local start,sw=x+7,w-14
  local p=fit.parts[#fit.parts]
  local waveMax=max(34,floor(sw*.56*p[7]*p[4]/(p[3]*p[8])+.5))
  local syncH=(view and (self.sampleStack or h>=180)) and 52 or 0
  local bottom=y+h-5
  local mm=m and m.match
  local report,reportH
  if mm then
    if h>=250 then report,reportH=matchLines(mm,true),62
    elseif h>=215 then report,reportH=matchLines(mm,false),18 end
  end
  if reportH then bottom=bottom-reportH end
  local tags=h>=290 and not self.scan and self.directory and not mm
  local maxBottom=y+inset+28+waveMax+28
  if tags then
    -- Reserve the sync row even before auditioning the first file. Choosing
    -- a sample must not rearrange the bank underneath the pointer.
    local space=bottom-maxBottom-52-8
    local cols=space>=6*42 and 2 or 4
    local bands=#self.soundCategories//cols
    local band=max(clamp((h-200)//bands,25,33),min(space//bands,cols==2 and 68 or 52))
    bottom=min(bottom-band*bands-8,maxBottom+52)
    rect(x+8,bottom+4,w-16,1,line)
    for i,cat in ipairs(self.soundCategories) do
      local a,b=cell(x+6,w-9,(i-1)%cols+1,cols)
      local active=self.fileCategory==cat[1]
      local k=flat(self,a,bottom+9+(i-1)//cols*band,b,band-3,cat[1],cat[2],"pad",active,false,14)
      if k then
        self.fileCategory=(k==1 and not active) and cat[1] or nil
        self:fileFilter(self.fileQuery)
        return true
      end
    end
  else bottom=min(bottom,maxBottom+syncH) end
  gain(self,x+8,bottom-24,w-16)
  if report then
    local ry=bottom+(reportH==18 and 2 or 4)
    for i,row in ipairs(report) do
      label(self,row[1],x+12,ry+(i-1)*14,w-24,14,11,row[2],0,true)
    end
  end
  local top=y+inset
  if bottom-top>=87 then
    if s then
      if sampleStar(self,s,x+5,top,26,soft()) and self.starSamples then return true end
      local isB=m and self:sameSample(m.candidate,s)
      if isB then label(self,"B",x+28,top,20,26,0,m.token and c or soft()) end
      local inset=isB and 51 or 30
      local folderTarget=m and (m.candidate or m.original) or self.sample
      local dirW=w<280 and 30 or 46
      local reserve=folderTarget and folderTarget.path and (dirW+6) or 0
      local lenW=durationText and (w<280 and 51 or 65) or 0
      label(self,s.name,x+inset,top,w-inset-8-reserve-lenW,26,w<280 and 13 or detailSize(self),primary(),0,true)
      label(self,durationText,x+w-reserve-lenW-6,top,lenW-3,26,w<280 and 12 or 14,durationInk,1,true)
      if reserve>0 then
        local offTarget=folderTarget.path and r.file_exists and not r.file_exists(folderTarget.path)
        local tip=offTarget and "CANDIDATE OFFLINE / OPEN SAMPLE FOLDER" or
          (m and m.candidate and "GO TO B CANDIDATE FOLDER / BACK RETURNS" or
           "GO TO SAMPLE FOLDER / BACK RETURNS")
        local k=flat(self,x+w-dirW-4,top+1,dirW,24,"DIR",tip,"ghost")
        if k==1 then self:returnSampleFolder(folderTarget);return true end
      end
    else
      spr("heart_o",x+10,top+10,1,c)
      label(self,"AUDITION",x+23,top,w-32,26,15,primary(),0,true,"lcd")
      for i=0,2 do rect(x+w-13-i*6,top+11,3,4,line) end
    end
    top=top+28
  end
  local wh=min(waveMax,bottom-top-28-syncH)
  self.waveY,self.waveHeight=top,wh
  self.syncY=syncH>0 and (top+wh+2) or nil
  local mid=top+wh//2
  focus.display(start,top,sw,wh)
  if wh>=34 then
    local grid=PERI
    for i=1,7 do
      local gx=start+i*sw//8
      rect(gx,top+2,1,wh-4,grid,.08)
      rect(gx,top+wh-5,1,4,grid,.33)
    end
    for i=1,3 do rect(start+2,top+i*wh//4,sw-4,1,grid,.08) end
    for _,u in ipairs({start,start+sw-1}) do
      for _,v in ipairs({top,top+wh-1}) do
        rect(u==start and u or u-6,v,7,1,grid,.7)
        rect(u,v==top and v or v-6,1,7,grid,.7)
      end
    end
  end
  local function offlineNotice()
    local msg=shownOff and "SAMPLE OFFLINE" or candOff and "B CANDIDATE OFFLINE"
    if not msg then return end
    local bw=min(sw-8,170)
    local by=wh>=40 and (top+wh-20) or top+2
    rect(start+2,by,bw,18,night.on and C(62,30,38) or C(255,232,232))
    label(self,msg,start+6,by,bw-8,18,12,CORAL,0,true)
  end
  if not s or not s.wave or #s.wave==0 then
    if not shownOff then offlineNotice() end
    local msg=shownOff and "SAMPLE OFFLINE" or s and "No waveform" or
      not self.directory and "Choose a library" or "Click a file to listen"
    local idle=not s and not m and wh>=65
    if idle then
      standby(start+sw//2,mid-12)
      for i=10,sw//2-49,5 do
        rect(start+i,mid-12,2,1,line)
        rect(start+sw-i,mid-12,2,1,line)
      end
    end
    label(self,msg,start+4,top+(idle and 15 or 0),sw-8,wh,16,shownOff and PINK_L or ICE,.5)
    if syncH>0 then syncBar(self,start,self.syncY,sw,view,s) end
    return
  end
  local hot=not m and self:hit(start,top,sw,wh,"SEEK / RIGHT OR ESC: STOP")
  if hot and self.left then self:listen(s,(self.x-start)/sw)
  elseif hot and self.right then self:stopSample() end
  local t=self:mixTime(s)
  local progress=clamp((t or (self.samplePos or 0)*.001)/s.duration,0,1)
  -- Contiguous peak bins keep the silhouette readable at fractional zoom.
  -- Keep the maximum of every interval, including short transients.
  local bars=min(#s.wave,sw)
  local full=MINT
  -- Reserve the two readout margins progressively so the signal doesn't
  -- suddenly shrink when the time and preview labels come into view.
  local amplitude=max(wh-40,min(wh-6,55))
  rect(start,mid,sw,1,full,.38)
  local col,bh,ink=0
  for i=0,bars do
    local peak=0
    if i<bars then
      for j=1+i*#s.wave//bars,(i+1)*#s.wave//bars do peak=max(peak,s.wave[j]) end
    end
    local nextH=i<bars and max(1,floor(sqrt(peak)*amplitude+.5))
    local nextInk=i<bars*progress and PINK or full
    -- Adjacent bins of equal height share a fill and two one-pixel edges.
    if nextH~=bh or nextInk~=ink then
      local edge=i*sw//bars
      if bh then
        local y0=mid-bh//2
        rect(start+col,y0,edge-col,bh,ink,.69)
        if bh>2 then
          rect(start+col,y0,edge-col,1,ink)
          rect(start+col,y0+bh-1,edge-col,1,ink)
        end
      end
      col,bh,ink=edge,nextH,nextInk
    end
  end
  -- Source beat grid (quarter notes) for checking beat alignment by eye.
  local beats=view and view.sourceBeats
  if beats and beats>=1 and beats<=512 then
    local perBar=view.beatsPerBar
    for k=1,floor(beats+1e-6)-1 do
      local tx=start+floor(k/beats*(sw-1))
      local bar=perBar and perBar>0 and abs(k/perBar-floor(k/perBar+.5))<1e-6
      rect(tx,top,1,wh,(bar and WHITE or full),bar and .5 or .22)
    end
  end
  if self.playingFile or t then rect(start+floor(progress*(sw-1)),top,2,wh,WHITE) end
  if hot then rect(floor(self.x),top,1,wh,PINK) end
  offlineNotice()
  if wh>=95 then
    label(self,string.format("%.2f s",hot and (self.x-start)/sw*s.duration or progress*s.duration),start+6,top,sw-12,20,14,ICE)
    local state=m and "TRACK LEVEL" or self.playingFile and (self.syncPlaying and self.syncPlaying.beatLoop and "SYNC LOOP" or "PLAYING") or "PREVIEW"
    label(self,state,start+6,top,sw-12,20,14,PINK_L,1,true)
  end
  if syncH>0 then syncBar(self,start,self.syncY,sw,view,s) end
end
focus.label,focus.accent,focus.primary,focus.soft=label,accent,primary,soft
focus.button,focus.destinations=button,destinations
function focus.shelfHeight(height) return clamp(height-140,48,66) end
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
-- The shelf and the list use the same origin, including drag hit testing.
function focus.shelfY(self,height)
  local top=self.sampleStack and 386 or self.sampleWrap and 356 or 326
  return top+(height>=188 and (self.compare or self.sampleTools) and 33 or 0)
end
local function compareBar(self,x,w,y)
  local m=self.compare
  local u=x+6
  local function key(bw,name,tip,on,off)
    local k=flat(self,u,y,bw,26,name,tip,"switch",on,off,14)
    u=u+bw+4
    return k
  end
  local mm=m.match
  if key(w<560 and 58 or 72,"MATCH","MATCH CANDIDATE LEVEL",mm and mm.on and mm.available)==1 then self:toggleMatch();return true end
  if key(w<560 and 32 or 43,"A","ORIGINAL ITEM",not m.token)==1 then self:originalMix();return true end
  local b=key(w<560 and 32 or 43,"B","LAST CANDIDATE / RIGHT: FOLDER",m.token,not m.candidate)
  if b==1 then self:auditionMix(m.candidate);return true end
  if b==2 then self:returnSampleFolder(m.candidate);return true end
  local text,color=matchReadout(m)
  local meter=w<560 and 55 or 80
  if text then label(self,text,u,y,meter-2,26,13,color,.5,true) end
  u=u+meter
  local name,tip,status,kind=self:compareModeInfo(m)
  local k=key(w<560 and 62 or 88,name,tip,m.mode~="keep")
  if k then self:cycleCompareMode(k==2 and -1 or 1);return true end
  local sx,sy,sw=u,y,x+w-u-186
  if self.sampleStack then sx,sy,sw=x+268,y-32,w-276 end
  label(self,status,sx,sy,sw,26,13,kind=="bad" and accent() or soft(),0,true)
  if button(self,x+w-177,y,88,26,"APPLY","REPLACE THIS TAKE ONLY","gold",not m.token,15)==1 then
    self:applyMix();return true
  end
  if flat(self,x+w-86,y,80,26,"CANCEL","RESTORE ORIGINAL / ESC","ghost")==1 then self:cancelMix();return true end
end
local function tools(self,x,w,y)
  local u=x+6
  local function item(bw,text,tip,on)
    if w<490 then bw=bw-4 end
    local k=flat(self,u,y,bw,26,text,tip,"tab",on,false,14)
    u=u+bw+6
    return k
  end
  if item(76,"LOCATE","FIND SELECTED ITEM SOURCE")==1 then self:locateItem();return true end
  if item(65,"MEDIA","OPEN MEDIA EXPLORER")==1 then self:media(self.sample and self.sample.path or self.directory);return true end
  if item(69,"PROJ","PROJECT MEDIA / COLLECT, CHECK OR RELINK")==1 then self:projectMediaMenu();return true end
  local _,_,_,unk=self:metaLabels()
  local k=item(64,unk,"INCLUDE UNKNOWN TAGS / RIGHT RESET",self.metaUnknown==false)
  if k then self:metaButtonAction("unknown",k==2);return true end
  for i=-1,1,2 do
    k=item(38,i<0 and "A-" or "A+","TEXT SIZE / RIGHT RESET")
    if k then
      self.sampleSize=k==2 and 2 or clamp(self.sampleSize+i,1,#focus.sizes)
      r.SetExtState(ns,"sampleSize",tostring(self.sampleSize),true)
      self.rackNext=nil;self.keepSample=true
      return true
    end
  end
  if item(84,"REFRESH","REFRESH CURRENT LIBRARY")==1 then self:fileAction("pick",true);return true end
end

local function breadcrumbs(self,x,space,dir,y)
  local home=self.libraryHome
  local k=flat(self,x,y,108,26,"LIBRARIES","BROWSE ALL LIBRARIES / RIGHT: REFRESH","tab",home,false,14,"folder")
  if k then self:fileAction(k==2 and "pick" or "libraries",k==2);return true end
  if flat(self,x+111,y,31,26,"+","REGISTER A SAMPLE FOLDER","switch",false,false,21)==1 then
    self:openLibrary();return true
  end
  if not dir or home and not self.returnSearch then return end
  local back=self.returnSearch
  if flat(self,x+146,y,back and 51 or 27,26,back and "BACK" or "UP","BACK TO RESULTS OR PARENT","ghost",false,false,13,not back and "up")==1 then
    self:fileAction("up");return true
  end
  local first=not self.fileDeep and self.fileRows[self.offsets[3]+1]
  local pi=first and first.parentIndex
  local parent=pi and self.fileRows[pi]
  local path=parent and parent.path or dir
  local root=self.libraryRoot or dir
  local entry=self:libraryFor(root)
  local title=entry and entry.name or root:match("([^/\\]+)[/\\]$") or root
  local crumbs={{name=title,path=root}}
  local leaf=root
  for segment,sep in path:sub(#root+1):gmatch("([^/\\]+)([/\\])") do
    leaf=leaf..segment..sep
    crumbs[#crumbs+1]={name=segment,path=leaf}
  end
  local u=x+(back and 199 or 175)
  local room=x+space-u
  local count=#crumbs
  local visible=min(count,max(1,room//76))
  for i=count-visible+1,count do
    local v=crumbs[i]
    local bw=(x+space-u)//(count-i+1)
    local last=i==count
    local title=(i==count-visible+1 and i>1 and "... / " or "")..v.name
    if last and self.rootClosed and not self.fileDeep then title="+ "..title end
    local hot=not self.cargo and self:hit(u,y,bw-2,26,v.path.." / RIGHT: CHOOSE PATH")
    if hot then rect(u,y,bw-2,26,soft(),.13) end
    label(self,title,u+3,y,bw-(last and 6 or 15),26,15,last and primary() or soft(),0,last)
    if not last then label(self,"/",u+bw-11,y,11,26,15,soft()) end
    if hot and self.right then self:fileAction("path");return true end
    if hot and self.left then
      if not last or parent and self.fileDeep then self:fileFolder(v.path)
      elseif self.fileDeep then self:fileAction("path")
      else self:toggleFolder(parent,pi) end
      return true
    end
    u=u+bw
  end
end
function focus.header(self,x,w,height,ink,dim,line,stripe)
  self.rackText={}
  if monitor(self,x,height,line) then return true end
  local dir=self.directory
  local locked=not dir or self.scan~=nil
  local stack=self.sampleStack
  local tight=w<830
  local pathY=stack and 295 or 265
  local rowY=stack and 325 or 295
  local mixY=self.sampleWrap and rowY+30 or rowY
  local tall=height>=188
  local m=self.compare
  local tray=focus.shelfY(self,height)
  rect(x+2,262,w-4,31,stripe)
  focus.marquee(x+2,w-4)
  rect(x+4,tray-3,w-8,1,line)
  if tall and (m or self.sampleTools) then
    rect(x+4,tray-36,w-8,1,line)
    if m then
      if compareBar(self,x,w,tray-32) then return true end
    elseif tools(self,x,w,tray-32) then return true end
  end
  local clear=self.fileQuery~="" or self.fileType or self.fileKind or self.fileCategory or self:metaFilterActive()
  local edge=x+w-6-focus.compactSpace
  local below=self.sampleWrap and not stack
  local search=min(floor(w*.4),edge-x-(below and 270 or tight and 416 or 515))
  local sx=stack and (fit.sideTabs and x+6 or self.sampleNavEnd) or edge-search
  search=edge-sx
  -- The page controls sit by the range counter, outside the search editor.
  self.samplePageEdge,self.samplePageY=(self.sampleWrap and edge or sx)-4,below and mixY or pathY
  local statusW=tight and 82 or 113
  self.sampleStatusW=statusW
  local room=below and sx-x or self.samplePageEdge-x-72-statusW
  if breadcrumbs(self,x+5,room-7,dir,pathY) then return true end
  local sw=search-(clear and 32 or 0)
  local k=focus.searchField(self,"samples",self.fileQuery,self.libraryHome and "Search all libraries..." or "Find samples...",sx,sw,"SEARCH / SHIFT: DIALOG",locked)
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
  if clear and flat(self,edge-28,265,28,26,"X","CLEAR SEARCH AND FILTERS","switch",true)==1 then
    self:fileAction("clear");return true
  end
  local u=x+5
  local function tab(bw,text,tip,on,icon,off)
    if fit.rectW<926 and icon then icon=nil end
    if self.sampleWrap then bw=bw+12 end
    local key=flat(self,u,rowY,bw,26,text,tip,"tab",on,off,tight and 12 or 14,icon)
    u=u+bw+2
    return key
  end
  k=tab(tight and 45 or 61,"FAV","STARRED SAMPLES / RIGHT: FOLDERS",self.starSamples,"star")
  if k then
    if k==1 and not locked then self:favoriteSamples() else self:sampleMenu(false) end
    self.rackNext=nil;return true
  end
  if tab(tight and 64 or 85,"RECENT","RECENT FILES AND FOLDERS",false,"clock",#self.recent==0)==1 then
    self:sampleMenu(true);self.rackNext=nil;return true
  end
  k=tab(tight and 52 or 74,self.fileCategory or "SOUND","FILTER SOUND / RIGHT RESET",self.fileCategory,not tight and "pick" or nil,locked)
  if k then self:fileAction("category",k==2);return true end
  k=tab(tight and 41 or 60,self.fileKind or self.fileType or "TYPE","LOOP / ONE SHOT / FORMAT / RIGHT RESET",self.fileKind or self.fileType,not tight and "pick" or nil,locked)
  if k then self:fileAction("type",k==2);return true end
  if self.sampleWrap then u=x+5 else rect(u+4,299,1,18,line);u=u+10 end
  local function toggle(bw,name,tip,on)
    if self.sampleWrap then bw=bw+10 end
    local k=flat(self,u,mixY,bw,26,name,tip,"switch",on,false,tight and 12 or 14)
    u=u+bw+3
    return k
  end
  if tall and toggle(tight and 52 or 79,"IN MIX",m and "END COMPARISON" or "COMPARE ON SELECTED ITEM",m)==1 then
    if m then self:cancelMix() else self.sampleTools=nil;self:startMix() end
    return true
  end
  local bpm,key,bars=self:metaLabels()
  local function meta(bw,name,field,on)
    local k=toggle(bw,name,field:upper().." FILTER / RIGHT CLEAR",on)
    if k then self:metaButtonAction(field,k==2);return true end
  end
  if meta(tight and 65 or 87,bpm,"bpm",self:metaBpmActive()) or
     meta(tight and 37 or 51,key,"key",self.metaKey) or
     meta(tight and 43 or 59,bars,"bars",self.metaBars) then return true end
  if tall and not m then
    k=flat(self,u,mixY,32,26,"...","MORE / MEDIA, TEXT SIZE, UNKNOWN TAGS, REFRESH","tab",self.sampleTools or self.metaUnknown==false,false,18)
    if k then self.sampleTools=not self.sampleTools;self.rackNext=nil;return true end
  end
  if not tall then return end
  -- Preserve one stable pair of basket targets in every audition mode.
  local start=x+w-(tight and 173 or 206)
  if not self.sampleWrap and start-u>206 then
    local selected=self:selectedAudioName()
    if selected then label(self,"A   /   "..selected,u+40,295,start-u-48,26,14,soft()) end
  end
  u=start
  local function basket(bw,name,tip,style,off)
    local keep=name=="+ KEEP"
    if tight then bw=keep and 68 or 95 end
    local k=button(self,u,rowY,bw,26,name,tip,keep and not off and "mint" or style,off,tight and 13 or 15)
    u=u+bw+4
    return k==1
  end
  return ui.draw(self,"BASKET",{x=x,w=w,height=height,line=line,stripe=stripe,key=basket,
                                keyX=10,keyW=fit.rackW-14})
end
function focus.pages(self,edge,at,last,rows,n)
  edge=self.samplePageEdge
  if flat(self,edge-68,self.samplePageY,29,26,"<","PREVIOUS ROWS","ghost",false,at==0,18)==1 then return -1 end
  if flat(self,edge-35,self.samplePageY,29,26,">","NEXT ROWS","ghost",false,at==last,18)==1 then return 1 end
  return 0
end
function focus.range(self,edge,at,rows,n)
  if n<=rows then focus.pages(self,edge,0,0,rows,n) end
  local badge=self:sampleIndexBadge(n)
  local txt=badge or (self.searchBusy and "SCAN  "..n or n==0 and "0 / 0" or (at+1).."-"..min(at+rows,n).." / "..n)
  local bw=self.sampleStatusW
  label(self,txt,self.samplePageEdge-72-bw,self.samplePageY,bw,26,13,soft(),1)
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
          ("Index limited: "..tostring(idx.limitReason or "rows").." / partial results, right-click LIBRARIES to refresh") or
        badge or self.searchBusy and "Searching subfolders..." or
        self.starSamples and #self.starPaths==0 and "Use the star beside a sample to save it here" or
        self.rootClosed and not self.fileDeep and "Click the folder path above to expand" or
        self.fileDeep and "No matches" or "No audio files in this folder"
    local cy=top+available//2
    if not self.directory or self.libraryHome and #self.libraries==0 then
      local bh=min(36,available)
      if button(self,x+w//2-97,cy-bh//2,194,bh,"+ ADD LIBRARY","CHOOSE A FOLDER","mint",false,17)==1 then
        self:fileFolder();self.rackNext=nil
      end
    else label(self,text,x+10,cy-14,w-20,28,17,soft(),.5) end
    return
  end
  local right=x+w-(n>rows and 16 or 0)
  local metaW=min(118,max(92,floor(w*.17)))
  local infoWidth=self.sampleWrap and 10 or 153
  for i=at+1,min(n,at+rows) do
    local row=self.fileRows[i]
    local y=top+(i-at-1)*rh
    local cy=y+rh//2
    local active=self.sample and row.path==self.sample.path
    local playing=self.playingFile==row.path or self.compare and self.compare.token and self:sameSample(self.compare.candidate,row)
    local indent=self.fileDeep and 0 or min(8,row.depth or 0)*14
    local metaX=not row.dir and (right-infoWidth-metaW-4) or nil
    local overMeta=metaX and self.x>=metaX and self.x<metaX+metaW and self.y>=y and self.y<y+rh
    local tip=row.dir and "EXPAND / FOLD / RIGHT: OPEN FOLDER" or overMeta and "CLICK: EDIT TAGS / RIGHT: CLEAR OR UNDO" or
      self.fileDeep and "RIGHT: REVEAL IN FOLDER" or "CLICK: PLAY / DRAG: INSERT"
    local hot=not self.scrollGrab and not self.cargo and self:hit(x+3,y,right-x-6,rh,tip)
    if active and not row.dir then
      rect(x+3,y,right-x-6,rh-1,dark and C(83,53,86) or C(255,216,230),.55)
    elseif hot then
      rect(x+3,y,right-x-6,rh-1,dark and night.key or C(231,225,253),.7)
    elseif (i-at)%2==0 then
      rect(x+3,y,right-x-6,rh-1,stripe)
    end
    if indent>0 then rect(x+7+indent,y,1,rh,line) end
    local bx=x+10+indent
    if row.dir then
      local c=dark and YELLOW or C(134,76,39)
      for j=0,4 do
        if row.open then rect(bx+j,cy-2+j,9-2*j,1,c) else rect(bx+2+j,cy-4+j,1,9-2*j,c) end
      end
      folderIcon(bx+15,cy-3,dark)
      if row.library then
        local state=row.disabled and "DISABLED" or row.offline and "EMPTY / OFFLINE" or "BROWSE"
        local tw=min(245,(w-200)//2)
        label(self,row.name,bx+39,y,tw,rh,sz,c,0,true)
        label(self,row.path,bx+tw+50,y,right-bx-tw-242,rh,14,soft())
        label(self,state,right-185,y,130,rh,14,row.offline and CORAL or soft(),1,true)
        if flat(self,right-46,y+1,40,rh-3,"...","RENAME / DISABLE / REFRESH / REMOVE","ghost",false,false,18) or hot and self.right then
          self:libraryPick(row,true);return
        end
        if hot and self.left then self:libraryPick(row);return end
      else
        label(self,row.name,bx+39,y,right-bx-126,rh,sz,c,0,true)
        label(self,row.reading and "..." or row.open and tostring(#row.children) or "FOLDER",right-89,y,75,rh,14,c,1,true)
        if hot and self.right then self:fileFolder(row.path);return end
        if hot and self.left then self:toggleFolder(row,i);return end
      end
    else
      if active then rect(x+3,y,3,rh-1,accent()) end
      if sampleStar(self,row,bx,y,rh,soft()) then return end
      local c=active and (dark and PINK_L or C(135,39,82)) or primary()
      local audio=dark and MINT or C(84,82,153)
      for j,v in ipairs(playing and {5,11,16,8,12} or {4,8,12,6,4}) do
        rect(bx+22+j*2,cy-v//2,1,v,playing and accent() or audio)
      end
      local cut=right-infoWidth
      if not self.sampleWrap then
        label(self,row.category or "OTHER",cut,y,70,rh,14,active and c or audio,.5,true,"lcd")
        label(self,row.kind or row.type,right-80,y,67,rh,14,soft(),1,true,"lcd")
      end
      if metaX then
        local meta=self:metaFor(row.path,row)
        local manual=meta.manual and (meta.manual.bpm or meta.manual.key or meta.manual.bars)
        local metaColor=manual and accent() or self:metaFilterActive() and audio or soft()
        local tag=self:metaTagText(row.path,row)
        if not tag:match("^[%?%s]+$") or overMeta then
          label(self,tag,metaX,y,metaW,rh,12,metaColor,.5,manual and true or nil)
        elseif self.sampleWrap then
          label(self,row.category or row.type,metaX,y,metaW,rh,14,audio,.5,true,"lcd")
        end
        cut=metaX-4
      end
      if self.libraryHome and row.root then
        local source=self:libraryFor(row.root)
        local col=min(151,w//5)
        label(self,source and source.name or row.root,cut-col,y,col-10,rh,14,soft(),0,true)
        cut=cut-col
      elseif self.fileDeep and row.rel and row.rel~="" then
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
