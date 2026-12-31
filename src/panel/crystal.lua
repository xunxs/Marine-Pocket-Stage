-- Keep the surface behind names neutral; light belongs
-- on the bevels and on the small displays, at a fixed logical pixel pitch.
;(function()
local function wash(x,y,w,h,a,b,opacity,finish,horizontal)
  if w<=0 or h<=0 then return end
  if not GFX.gradrect then return rect(x,y,w,h,a,opacity) end
  local n=horizontal and w or h
  local r,g,l,t=(b[1]-a[1])/n,(b[2]-a[2])/n,(b[3]-a[3])/n,((finish or opacity)-opacity)/n
  if horizontal then GFX.gradrect(x,y,w,h,a[1],a[2],a[3],opacity,r,g,l,t)
  else GFX.gradrect(x,y,w,h,a[1],a[2],a[3],opacity,0,0,0,0,r,g,l,t) end
end

local day={bed=C(217,226,246),panel=C(249,251,255),side=C(238,245,255),
  trim=C(165,181,219),lip=PINK_L,rail=C(194,226,255),lcdTop=C(68,70,123),lcdBase=LCDBG}
local midnight={bed=night.bg,panel=C(30,33,51),side=C(35,38,57),
  trim=C(69,74,97),lip=C(134,102,121),rail=C(46,50,72),lcdTop=C(39,43,65),lcdBase=C(24,26,43)}
night:bindBlue(midnight.panel,C(15,32,59))
night:bindBlue(midnight.side,C(19,40,72))
night:bindBlue(midnight.trim,C(49,82,123))
night:bindBlue(midnight.lip,C(115,98,136))
night:bindBlue(midnight.rail,C(27,51,86))
night:bindBlue(midnight.lcdTop,C(22,49,86))
night:bindBlue(midnight.lcdBase,C(10,24,49))

-- Bright lamps sit on dark keycaps. Text and fine lines need darker ink
-- on the cream faceplate. Shape carries state even without colour.
local tealInk,amberInk=C(26,108,105),C(142,82,18)
function focus.signal() return night.on and MINT or tealInk end
function focus.amber() return night.on and night.gold or amberInk end
function focus.lamp(x,cy,on,offline,dark)
  local ink=offline and (night.on and CORAL or RASPBERRY)
    or on and focus.signal() or focus.amber()
  if offline then
    rect(x,cy-4,8,8,CORAL)
    rect(x+1,cy-1,6,2,DEEP)
  elseif on then
    rect(x,cy-4,8,8,dark and MINT or ink)
    rect(x+1,cy-3,6,2,WHITE,.42)
  else frame(x,cy-4,8,8,dark and PERI or ink,1,1) end
  return ink
end

-- On an open chain the continuous line is the signal path. Only a break
-- in the path or a pointer over the switch needs a patch of colour.
function focus.fxSwitch(self,x,y,w,h,value,hot)
  local on,offline=value=="ON",value=="OFFLINE"
  local cy=y+h//2
  if not on or hot then
    local tint=on and MINT or offline and PINK or night.gold
    local height=min(h,hot and 26 or 21)
    wash(x,cy-height//2,w,height,tint,tint,hot and .26 or .16,hot and .13 or .01,true)
  end
  local ink=focus.lamp(x+5,cy,on,offline)
  if offline then ink=night.on and glass.alarmInk or focus.accent() end
  focus.label(self,value,x+19,y,w-19,h,14,ink,0,true,"lcd")
end

local selectTail=C(141,192,252)
-- The FX destination and the current rack lane share a cool wash. Keep
-- the reflection at the leading edge, away from the controls on the right.
local fxNight=C(76,83,111)
night:bindBlue(fxNight,C(52,99,153))
function focus.fxTint(x,y,w,h)
  if not glass.enabled or w<8 or h<6 then return end
  local dark=night.on
  wash(x,y,w,h,dark and fxNight or selectTail,PERI,dark and .5 or .38,.045,true)
  blit(glass.slot,217,51,222,46,x,y,min(w,165),h-1,dark and .46 or .74)
end

function focus.rowTint(x,y,w,h,selected,hot)
  if selected then
    -- Keep focus at the name. Cool the tint behind the value columns so
    -- it doesn't compete with live levels, clipping and routing colours.
    local a=night.on and .24 or .32
    wash(x,y,w,h,night.on and night.tint or PINK,night.on and night.tail or selectTail,hot and a+.06 or a,night.on and .14 or .22,true)
    rect(x,y,3,h,night.on and night.gold or focus.accent())
  elseif hot then
    local ink=night.on and ICE or INDIGO
    wash(x,y,w,h,ink,ink,.105,.045,true)
  end
end

-- The inert side of a drag is also a safe cancellation surface. Only
-- the actual destination rows should invite a drop in signal green.
function focus.dropCancel(self,x,y,w,h,src,detail,role)
  local over=self:hit(x,y,w,h)
  local ink=over and focus.accent() or focus.soft()
  if over then focus.rowTint(x+4,y+4,w-8,h-8,false,true) end
  local header=0
  if h>=86 then
    if h>=130 and self:validTrack(src) then
      local source=string.format("%02d  %s",get_tr_num(src,"IP_TRACKNUMBER",0),self:trackLabel(src))
      focus.label(self,source,x+8,y+5,w-16,24,16,focus.soft(),.5,true)
      header=30
    end
    focus.label(self,detail,x+6,y+5+header,w-12,24,16,focus.primary(),.5,true,role)
    header=header+30
  end
  local room=h-header
  local cy=y+header+room//2
  if room>=52 then
    local center=x+w//2
    for i=-4,4 do
      rect(center+i-1,cy-12+i,2,2,ink)
      rect(center+i-1,cy-12-i,2,2,ink)
    end
  else cy=cy-12 end
  focus.label(self,"Drop here to cancel",x+6,cy,w-12,24,16,ink,.5,true,"readout")
end

function focus.backdrop(y,w,h)
  rect(0,y,w,h,(night.on and midnight or day).bed)
end

function focus.pane(x,y,w,h,side)
  if w<9 or h<9 then return end
  local dark=night.on
  local p=dark and midnight or day
  local body=side and p.side or p.panel
  local edge=dark and PERI or WHITE
  local rim=side and (night.blue and C(77,118,173) or dark and C(91,101,148) or C(144,170,221)) or p.trim
  rect(x+1,y+1,w-2,h-2,body)
  rect(x+4,y,w-8,1,rim)
  rect(x,y+4,1,h-8,rim)
  rect(x+w-1,y+4,1,h-8,rim)
  rect(x+4,y+h-1,w-8,1,rim)
  rect(x+4,y+h-3,w-8,2,rim,.32)
  rect(x+w-2,y+4,1,h-8,rim,.3)
  for i=1,3 do
    rect(x+i,y+4-i,1,1,rim);rect(x+w-1-i,y+4-i,1,1,rim)
    rect(x+i,y+h-5+i,1,1,rim);rect(x+w-1-i,y+h-5+i,1,1,rim)
  end
  if side then wash(x+2,y+2,w-4,min(35,h-4),p.rail,body,.82) end
  if glass.enabled then
    wash(x+3,y+1,w-6,1,edge,edge,dark and .35 or 1,.04,true)
    wash(x+1,y+3,1,h-6,edge,edge,dark and .18 or .9,0)
    wash(x+2,y+2,w-4,min(32,h-4),edge,edge,dark and .034 or .55,0)
  end
end

function focus.marquee(x,width)
  local p=night.on and midnight or day
  wash(x,262,width,30,p.rail,p.panel,.95,.1,true)
  rect(x+1,292,width-2,1,p.trim,.62)
  rect(x+1,292,min(59,width-2),1,p.lip)
end

-- The portrait tab strip already has its own viewport. Stack the controls
-- above the list and let hit testing and labels use the very same width.
function focus.listViewport(c)
  if not fit.sideTabs then return end
  local p=fit.parts[#fit.parts]
  p[3]=max(440,fit.sideTabs[3])
  c.x,c.w,c.portrait=8,p[3]-16,true
end

function focus.section(self,title,x,y,w)
  local line=night.on and midnight.trim or day.trim
  focus.label(self,title,x,y,w,16,13,focus.soft(),0,true,"lcd")
  local start=x+px_w(title,1)*2+8
  rect(start,y+8,max(0,x+w-start),1,line,.7)
end

-- One shallow bank for a set of filters. Only the selected filter marks
-- the surface, so category labels never compete with the page keys.
function focus.bank(x,y,w,cols,rows,step)
  local rim=night.on and midnight.trim or day.trim
  local h=step*rows
  rect(x,y,w,h,night.on and night.bg or CREAM_L,.48)
  for i=1,cols-1 do
    rect(x+w*i//cols-2,y+5,1,h-10,rim,.50)
  end
  for i=1,rows-1 do
    rect(x+5,y+step*i-2,w-10,1,rim,.26)
  end
end

local signalSky,signalNight=C(27,50,92),C(41,45,68)
night:bindBlue(signalNight,C(20,50,87))

-- The upper LCD is already part of the painted skin. Tint it in place
-- without enclosing every readout in another frame. The full reflection
-- belongs to the clock; the meter glass only catches light at the edge.
function glass:clock(x,y,w,h)
  if self.enabled then blit(self.slot,216,50,224,48,x,y,w,h,night.on and .65 or .84) end
end
function glass:readout(x,y,w,h,signal)
  if not self.enabled then return end
  local dark=night.on
  wash(x,y,w,h,dark and signalNight or signalSky,dark and midnight.lcdBase or LCDBG,
    dark and .72 or .79,.38,true)
  wash(x,y,w,h,day.rail,PINK,dark and .056 or .078,.015)
  wash(x,y,w,1,ICE,PERI,dark and .14 or .22,.018,true)
  if signal then
    blit(self.slot,217,51,222,46,x,y,min(w//2,184),min(h-1,36),dark and .26 or .36)
  end
end

-- Keep white times and yellow section names readable under the pointer.
-- The colour strip and end marker are painted separately at full opacity.
local cueHover=C(68,79,131)
function glass:cue(x,y,w,current,hot)
  if hot then
    rect(x,y,w,19,cueHover)
    rect(x,y,w,1,ICE,.5)
  elseif not self.enabled then
    rect(x,y,w,19,current and mix(LCDDIM,YELLOW_D,.22) or LCDDIM,.93)
  else
    wash(x,y,w,19,LCDDIM,night.on and night.key or LCDDIM,.66,.28,true)
    if current then wash(x,y,w,19,YELLOW_D,YELLOW_D,.23,.08,true) end
  end
end

-- One continuous fill and a solid, high-contrast playhead at every size.
-- The marker lane below the trough is reserved for project colours.
local seekBlue,seekNight=C(81,155,236),C(144,167,198)
night:bindBlue(seekNight,C(114,181,237))
function glass:progress(x,y,w,h,f,headH,hover)
  local n=floor(w*f+.5)
  if self.enabled then
    local rail=night.on and night.edge or day.trim
    wash(x,y,w,h,rail,PERI,.23,.08,true)
    wash(x,y,n,h,night.on and seekNight or seekBlue,PINK,.97,.97,true)
    wash(x,y,n,1,WHITE,PINK_LL,.42,.64,true)
    wash(x,y+h-1,n,1,INDIGO,PINK_DD,.52,.65,true)
  elseif n>0 then rect(x,y,n,h,PINK) end
  local head=x+clamp(n,1,w-2)-1
  local top=y+(h-headH)//2
  if hover then
    local target=x+min(w-2,floor(hover*w))
    rect(target,top,2,headH,night.on and MINT or INDIGO)
  end
  rect(head,top,3,headH,night.on and DEEP or PINK_DD)
  rect(head+1,top,1,headH,WHITE)
end
-- For repeated meters and small slots, "strip" keeps just the tint and lip.
function focus.display(x,y,w,h,signal)
  if w<5 or h<5 then return end
  local p=night.on and midnight or day
  local lit=signal and glass.enabled
  if lit then
    -- Only the faceplate transmits the panel colour. Borrow the clock's
    -- static reflection before painting any bars, ports or digits.
    wash(x,y,w,h,night.on and signalNight or signalSky,p.lcdBase,night.on and .74 or .88,.96)
    wash(x+1,y+1,w-2,h-2,day.rail,PINK,.055,.025,true)
    if signal=="strip" then
      wash(x+1,y+1,w-2,1,ICE,PERI,night.on and .08 or .12,.025,true)
    else
      blit(glass.slot,217,51,222,46,x+1,y+1,w-2,(h-2)*2//3,night.on and .46 or .60)
    end
  else wash(x,y,w,h,p.lcdTop,p.lcdBase,1) end
  if glass.enabled and signal~="strip" then
    for v=y+3,y+h-2,3 do
      rect(x+1,v,w-2,1,ICE,lit and .012 or night.on and .02 or .033)
    end
    if not lit then wash(x+1,y+1,w-2,min(h-2,12),ICE,ICE,night.on and .054 or .078,0) end
  end
  rect(x,y,w,1,night.bg,.62)
  rect(x,y+1,1,h-2,night.bg,.56)
  rect(x+w-1,y+1,1,h-2,PERI,.35)
  rect(x,y+h-1,w,1,PERI,.5)
end

-- Keep the two sample states distinct even in a short waveform. A single
-- vertical wash per run preserves the silhouette of individual transients.
local waveBase,playedBase=C(117,192,249),C(211,150,237)
function focus.waveSpan(x,y,w,h,ink)
  if h<=2 then rect(x,y,w,h,ink,.76);return end
  local base=night.on and (ink==PINK and night.played or night.wave) or ink==PINK and playedBase or waveBase
  wash(x,y,w,h,ink,base,.87,.72)
  rect(x,y,w,1,ink)
  rect(x,y+h-1,w,1,base)
end

-- Light recess for editable text and routing details.
function focus.inlay(x,y,w,h,lit)
  if w<8 or h<6 then return end
  local dark=night.on
  local shade=dark and C(13,15,30) or C(85,117,179)
  local tint=dark and C(16,18,33) or C(225,239,255)
  rect(x+2,y,w-4,1,lit or shade,lit and 1 or .52)
  wash(x+1,y+1,w-2,h-2,tint,tint,dark and .76 or .9,dark and .45 or .44)
  rect(x,y+2,1,h-4,lit or shade,lit and 1 or .4)
  rect(x+w-1,y+2,1,h-4,lit or ICE,lit and 1 or dark and .29 or .78)
  rect(x+2,y+h-1,w-4,1,lit or ICE,lit and 1 or dark and .34 or .92)
  wash(x+2,y+1,w-4,min(3,h-2),shade,shade,dark and .24 or .1,0)
end

-- Keep the grip in the same place as its drag target in every view.
local handleDay,handleNight=C(100,126,182),C(125,132,160)
function focus.scroll(x,y,w,h,top,thumb,tint)
  if w<3 or h<1 then return end
  rect(x,y,w,h,night.on and night.bg or glass.dayRail)
  if thumb<1 then return end
  rect(x+1,top,w-2,thumb,tint or (night.on and handleNight or handleDay))
  if thumb>=5 and w>=5 then
    rect(x+2,top,w-4,1,ICE,.53)
    rect(x+1,top+thumb-1,w-2,1,DEEP,.33)
  end
end

-- Match the stepped edges and top light of the transport keys. Use a
-- quieter version for the secondary switches inside a display.
function focus.cap(x,y,w,h,color,pressed,hot)
  if w<9 or h<8 then return end
  if color or hot then
    local fill=color or (night.blue and C(42,83,130) or night.on and C(64,68,91) or WHITE)
    local rim=hot and (night.on and night.gold or PINK_D) or mix(fill,DEEP,.33)
    local shadow=mix(fill,DEEP,night.on and not color and .65 or .2)
    if night.on and fill==night.key then rim=hot and night.gold or night.edge;shadow=night.shade end
    draw_keycap(x,y,w,h,fill,rim,mix(fill,WHITE,.51),shadow,pressed,false,hot and .72 or .45)
    return
  end
  local dark=night.on
  local base=dark and night.key or glass.dayKey
  draw_keycap(x,y,w,h,base,dark and night.edge or glass.dayEdge,
    night.blue and C(109,147,189) or dark and C(125,130,151) or WHITE,dark and glass.nightLip or glass.dayLip,pressed,false,.66)
end
end)()
