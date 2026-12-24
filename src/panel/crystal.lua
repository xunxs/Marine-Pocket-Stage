-- Lower deck only. Keep the surface behind names neutral; light belongs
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

local day={bed=C(229,225,237),panel=C(250,248,252),side=C(244,241,250),
  trim=C(179,169,203),lcdTop=C(68,61,118),lcdBase=C(52,47,94)}
local midnight={bed=night.bg,panel=C(29,34,55),side=C(34,40,62),
  trim=night.edge,lcdTop=C(31,37,61),lcdBase=C(24,29,50)}

function focus.backdrop(y,w,h)
  rect(0,y,w,h,(night.on and midnight or day).bed)
end

function focus.pane(x,y,w,h,side)
  if w<9 or h<9 then return end
  local dark=night.on
  local p=dark and midnight or day
  local body=side and p.side or p.panel
  local edge=dark and ICE or WHITE
  rect(x+1,y+1,w-2,h-2,body)
  rect(x+4,y,w-8,1,p.trim)
  rect(x,y+4,1,h-8,p.trim)
  rect(x+w-1,y+4,1,h-8,p.trim,.78)
  rect(x+4,y+h-1,w-8,1,p.trim,.84)
  for i=1,3 do
    rect(x+i,y+4-i,1,1,p.trim);rect(x+w-1-i,y+4-i,1,1,p.trim)
    rect(x+i,y+h-5+i,1,1,p.trim);rect(x+w-1-i,y+h-5+i,1,1,p.trim)
  end
  if glass.enabled then
    wash(x+3,y+1,w-6,1,edge,edge,dark and .35 or 1,.04,true)
    wash(x+1,y+3,1,h-6,edge,edge,dark and .18 or .9,0)
    wash(x+2,y+2,w-4,min(32,h-4),edge,edge,dark and .034 or .55,0)
  end
end

function focus.marquee(x,width)
  local p=night.on and midnight or day
  wash(x,262,width,31,p.trim,p.trim,night.on and .14 or .09,.03)
  rect(x+1,292,width-2,1,p.trim,.48)
end

-- The waveform sits behind the same indigo display glass as the clock,
-- even in daylight. Keep texture underneath the signal and its markers.
function focus.display(x,y,w,h)
  if w<5 or h<5 then return end
  local p=night.on and midnight or day
  wash(x,y,w,h,p.lcdTop,p.lcdBase,1)
  if glass.enabled then
    for v=y+3,y+h-2,3 do
      rect(x+1,v,w-2,1,ICE,night.on and .02 or .033)
    end
    wash(x+1,y+1,w-2,min(h-2,12),ICE,ICE,night.on and .054 or .078,0)
  end
  rect(x,y,w,1,night.bg,.62)
  rect(x,y+1,1,h-2,night.bg,.56)
  rect(x+w-1,y+1,1,h-2,PERI,.35)
  rect(x,y+h-1,w,1,PERI,.5)
end

-- Light recess for editable text and routing details.
function focus.inlay(x,y,w,h,lit)
  if w<8 or h<6 then return end
  local dark=night.on
  local shade=dark and C(10,17,38) or INDIGO
  local tint=dark and C(20,30,55) or WHITE
  rect(x+2,y,w-4,1,lit or shade,lit and 1 or .52)
  wash(x+1,y+1,w-2,h-2,tint,tint,dark and .76 or .9,dark and .45 or .44)
  rect(x,y+2,1,h-4,lit or shade,lit and 1 or .4)
  rect(x+w-1,y+2,1,h-4,lit or WHITE,lit and 1 or dark and .32 or .9)
  rect(x+2,y+h-1,w-4,1,lit or WHITE,lit and 1 or dark and .34 or .98)
  wash(x+2,y+1,w-4,min(3,h-2),shade,shade,dark and .24 or .1,0)
end

-- Idle keys share the panel tint. Reserve the brighter lip for latched keys.
function focus.cap(x,y,w,h,color,pressed,hot)
  if w<9 or h<8 then return end
  local dark=night.on
  local fill=color or (dark and ICE or WHITE)
  local shade=dark and night.bg or INDIGO
  local rim=hot and (dark and MINT or INDIGO_L) or WHITE
  local alpha=color and .97 or dark and .062 or .31
  local deep=color==colors.normal[1]
  local hi=color and mix(color,WHITE,deep and .06 or .12) or fill
  local lo=color and mix(color,DEEP,.045) or PERI
  if hot and not color then alpha=alpha+.13 end
  if color and not pressed then rect(x+4,y+h-1,w-8,1,shade,.26) end
  local dy=pressed and 1 or 0
  y=y+dy
  wash(x+2,y+2,w-4,h-5,pressed and lo or hi,pressed and hi or lo,alpha,alpha*(color and .98 or .67))
  for d=0,1 do
    local u=d==0 and x+1 or x+w-2
    rect(u,y+3,1,h-7,fill,alpha)
    rect(u,y+2,1,1,rim,color and .42 or dark and .14 or .74)
    rect(u,y+h-4,1,1,shade,.32)
  end
  rect(x+3,y,w-6,1,pressed and shade or rim,color and .58 or dark and .14 or .88)
  rect(x+2,y+1,w-4,1,hi,color and .87 or alpha)
  rect(x,y+3,1,h-7,rim,dark and .13 or .62)
  rect(x+w-1,y+3,1,h-7,shade,.22)
  rect(x+3,y+h-3,w-6,1,fill,color and .8 or .16)
  rect(x+3,y+h-2,w-6,1,shade,color and .32 or .16)
  if not pressed and glass.enabled then
    wash(x+3,y+2,w-6,min(4,h//4),WHITE,WHITE,deep and .06 or color and .14 or dark and .035 or .22,0)
  end
end
end)()
