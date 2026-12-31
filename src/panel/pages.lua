-- Shared controls and the seek/marker strip. Page modules are assembled
-- into this scope, but each has a private set of locals.
;(function()
local r=reaper
local colors={
  normal={C(69,62,113),C(126,120,171),C(93,86,139),C(53,45,89),ICE},
  dayTab={C(58,63,108),C(120,130,183),C(105,117,166),C(43,41,83),MIST},
  nightTab={night.key,night.edge,C(87,105,149),night.shade,ICE},
  light={CREAM_L,BORDER_LAV,WHITE,CREAM_D,PLUM},
  rose={PINK,PINK_D,PINK_LL,PINK_D,DEEP},
  gold={YELLOW,YELLOW_D,YELLOW_L,YELLOW_D,DEEP},
  mint={MINT,TEAL,IVORY,TEAL,DEEP},
  dim={LCDBG,C(96,89,138),LCDDIM,LCDBG,LAV_D},
  missing={LCDBG,C(96,89,138),LCDDIM,LCDBG,LAV},
  indigo={PERI,INDIGO_L,ICE,INDIGO_L,DEEP}
}
local textFace=onMac and "PingFang SC" or "SimSun"
local function unicode(s) return s:find("[\128-\255]")~=nil end
local function size(s)
  if unicode(s) then
    GFX.setfont(4,textFace,12)
    return GFX.measurestr(s)
  end
  return px_w(s,1)
end
function work:truncate(s,w)
  if not unicode(s) then return fit_px(s:sub(1,math.ceil(w/3)+5),w,1) end
  local n=utf8.len(s)
  if not n then return "..." end
  if size(s)<=w then return s end
  local lo,hi=0,min(n,math.ceil(w/3))
  while lo<hi do
    local m=math.ceil((lo+hi)/2)
    if size(s:sub(1,utf8.offset(s,m+1)-1).."...")<=w then lo=m else hi=m-1 end
  end
  return s:sub(1,utf8.offset(s,lo+1)-1).."..."
end
function work:text(s,x,y,w,c,center)
  if fit.legends and y<260 and fit:letter(s,x,y-4,w,15,9,c,center and .5 or 0,unicode(s)) then return end
  s=self:truncate(s,w)
  if center then x=x+floor((w-size(s))/2) end
  if unicode(s) then
    -- Only literal multilingual user data uses the 12-pixel CJK system face.
    GFX.setfont(4,textFace,12)
    GFX.set(c[1],c[2],c[3],1)
    GFX.x,GFX.y=x,y-3;GFX.drawstr(s)
  else px(s,x,y,1,c) end
end
-- Use both lines of the folded ribbon for paired gestures. Only overflow
-- needs a delayed detail, drawn inside the existing surface after scaling.
function work:deckHint(s,x,y,w,ink,now)
  local prev=self.hintDetail
  self.hintDetail=nil
  if not s then return end
  local room=fit:hintWidth(x,y,w)
  if fit.nano and s=="AUTOMATION WRITE" and size(s)>room then s="AUTO WRITE" end
  if fit.nano and s=="DUAL PAN / USE REAPER" and size(s)>room then s="DUAL / REAPER" end
  if fit.focused and s=="AUDIO TIMEOUT" and size(s)>room then s="AUDIO / TIMEOUT" end
  local short=s
  if size(s)>room then
    local a,b=s:match("^(.-) / (.+)$")
    local second=b and b:match("^(.-) / ")
    local pair=fit.focused and a and second and size(a)<=room and size(second)<=room
    if a and size(a)<=room then
      if fit.focused and size(b)<=room then
        self:text(a,x,5,w,ink)
        return self:text(b,x,16,w,ink)
      end
      if a:sub(1,5)=="DUAL " then short=a
      elseif size(a.."...")<=room then short=a.."..." end
    end
    local mx,my=GFX.mouse_x,GFX.mouse_y
    if mx>=0 and my>=0 and mx<fit.ww and my<fit.hh and not drag_mode and not self.cargo
        and not self.search and not self.scrollGrab and not self.sampleSplit
        and (GFX.mouse_cap&3)==0 and (self.wheel or 0)==0 then
      if prev and prev.s==s and abs(mx-prev.x)+abs(my-prev.y)<=4*fit.ratio then self.hintDetail=prev
      else self.hintDetail={s=s,x=mx,y=my,show=now+.4} end
    end
    if pair then
      self:text(a,x,5,w,ink)
      return self:text(second,x,16,w,ink)
    end
  end
  if not (fit.focused and fit.legends and room<36 and size(short)>room) then
    self:text(short,x,y,w,ink)
  end
end
function work:drawHintDetail(now)
  local t=self.hintDetail
  if not t then return end
  if self.touchTip or self.cargo or self.search or self.scrollGrab or self.sampleSplit or
      (self.wheel or 0)~=0 or (self.activeRack and self.activeRack.drag) then
    self.hintDetail=nil
    return
  end
  if now<t.show then return end
  local scale=fit.ratio
  local font=floor(clamp(fit.ww/105,16*scale,20*scale)+.5)
  local pad,margin=floor(9*scale+.5),floor(6*scale+.5)
  GFX.setfont(12,onMac and "PingFang SC" or "Microsoft YaHei UI",font)
  -- Measure once per stationary hover, including after a resize.
  if t.width~=fit.ww or t.font~=font then
    local limit=max(1,min(29*font,fit.ww-2*(pad+margin)))
    t.width,t.font,t.lines=fit.ww,font,{t.s}
    t.w,t.h=GFX.measurestr(t.s)
    if t.w>limit then
      local line=""
      t.lines,t.w={},0
      for word in t.s:gmatch("%S+") do
        -- A plug-in label or JS path can be one unbroken UTF-8 word.
        if GFX.measurestr(word)>limit and utf8.len(word) then
          if line~="" then t.lines[#t.lines+1]=line;line="" end
          for _,code in utf8.codes(word) do
            local ch=utf8.char(code)
            if line~="" and GFX.measurestr(line..ch)>limit then
              t.lines[#t.lines+1]=line;line=""
            end
            line=line..ch
          end
          t.w=limit
        else
          local nextLine=line=="" and word or line.." "..word
          if line~="" and GFX.measurestr(nextLine)>limit then t.lines[#t.lines+1]=line;line=word
          else line=nextLine end
          t.w=max(t.w,(GFX.measurestr(line)))
        end
      end
      t.lines[#t.lines+1]=line
    end
  end
  -- Anchor to the visible row instead of the mouse hotspot. In particular
  -- the upper and lower edges of a MAP node must both stay visible.
  local p=fit.parts[#fit.parts]
  local top,bottom=t.y-22*scale,t.y+22*scale
  local roof=margin
  if p and p[2]>=260 and t.y>=p[6] then
    roof=p[6]+margin
    if self.hintY then
      local y=p[6]+(self.hintY-p[2])*p[8]/p[4]
      local last=y+self.hintH*p[8]/p[4]
      if y<=t.y and t.y<=last then top,bottom=min(top,y),max(bottom,last) end
    end
  end
  top,bottom=floor(top)-margin,math.ceil(bottom)+margin
  local below,above=fit.hh-bottom-margin,top-roof
  local step=t.h+floor(2*scale)
  local count=min(#t.lines,4,floor((max(below,above)-2*margin)/step))
  if count<1 or t.w+2*(pad+margin)>fit.ww then return end
  local bw,bh=t.w+2*pad,count*step+2*margin
  local x=clamp(floor(t.x-bw*.35),margin,fit.ww-bw-margin)
  local y=above>=bh and top-bh or bottom
  local ink=night.on and ICE or DEEP
  rect(x,y,bw,bh,night.on and LCDBG or CREAM_L)
  frame(x,y,bw,bh,night.on and PERI or BORDER_LAV,.9,max(1,floor(scale)))
  GFX.set(ink[1],ink[2],ink[3],1)
  for i=1,count do
    GFX.x,GFX.y=x+pad,y+margin+(i-1)*step
    local line=t.lines[i]
    if count<#t.lines and count>=3 then
      if i==count-1 then line="..." elseif i==count then line=t.lines[#t.lines] end
    end
    GFX.drawstr(line)
  end
end
function work:input(x,y,l,b,d,shift,wheel)
  self.hintY,self.hintH=nil,nil
  self.resultLeft=nil
  if l or b or wheel~=0 then self.dropResult=nil end
  self.x,self.y,self.left,self.right,self.down,self.shift,self.wheel=x,y,l,b,d,shift,wheel
  -- Drop targets belong to this frame's pointer position only. The pending
  -- insertion gap is re-derived by the page that draws the chain under the mouse.
  self.dropRow=nil
  if self.cargo then self.cargo.fxAt,self.cargo.groupAt=nil,nil else self.dropLine=nil end
  -- Any click outside the field being edited ends inline search; a click that
  -- lands on a field starts that field's own editor after this frame's hit map.
  if (l or b) and self.search then self.search=nil;self.rackNext=nil end
end
function work:menu(labels)
  local list={}
  for i,title in ipairs(labels) do list[i]=title:gsub("[|<>!#\r\n]"," ") end
  GFX.x,GFX.y=fit:point(self.x,self.y)
  local n=GFX.showmenu(table.concat(list,"|"))
  if self:same() then return n end
  return 0
end
function work:hit(x,y,w,h,tip)
  if self.x>=x and self.y>=y and self.x<x+w and self.y<y+h then
    if y>=260 and h<=100 then self.hintY,self.hintH=y,h end
    if tip then self.hover=tip end
    return true
  end
end
-- The small footer sits inside the LCD. Its hit area extends to the old
-- bottom edge so an existing pointer gesture still lands on the same key.
function work:key(x,y,w,h,s,style,tip,off,hitH)
  if off=="recording" and self:hit(x,y,w,hitH or h,"REC LOCK") and self.left then
    self:notice("RECORDING")
  end
  local hot=not off and self:hit(x,y,w,hitH or h,tip)
  if style=="slot" then
    if not hot then
      rect(x,y,w,h,LCDDIM,.5)
      frame(x,y,w,h,PERI,.32)
      self:text(s,x+3,y+(h-7)//2,w-6,LAV,true)
      return
    end
    style="normal"
  end
  local active=hot and self.down
  if style=="tab" then
    style=glass.enabled and not hot and (night.on and "nightTab" or "dayTab") or "normal"
  end
  local a=colors[off and "dim" or style or "normal"]
  if night.on and not off and style=="rose" and y==172 then
    a=night.selected
    night:paintTab(x,y,w,h,active,hot)
  else
    if night.on and style~="missing" then a=night:keys(style,hot,off)
    elseif hot and (not style or style=="normal") then a=colors.indigo end
    draw_keycap(x,y,w,h,a[1],a[2],a[3],a[4],active,hot)
  end
  local press=active and 1 or 0
  if not (fit.legends and y<260 and fit:letter(s,x+1+press,y+press,w-2,h,9,a[5])) then
    self:text(s,x+3+press,y+floor((h-7)/2)+press,w-6,a[5],true)
  end
  if hot then
    if self.left then return 1 end
    if self.right then return 2 end
  end
end
local function cell(x,width,i,n)
  local a=floor(width*(i-1)/n)
  return x+a,floor(width*i/n)-a-3
end
-- Estimate capacity on the actual LCD, not on the source bitmap. Keep
-- a distinguishing suffix (L/R, A/B, take number) when a legend is short.
local function keyRoom(x,w)
  if not fit.legends then return w-6 end
  local a=fit:point(x+1,205)
  local b=fit:point(x+w-2,205)
  return max(0,floor((b-a)/fit.ratio)-2)
end
local function keyName(s,w)
  if size(s)<=w then return s end
  local n=utf8.len(s)
  if not n then return "..." end
  local last=min(3,n-1,max(1,floor(w/21)))
  local suffix=s:sub(utf8.offset(s,1-last+n))
  local dots=unicode(s) and "…" or ".."
  for i=min(n-last-1,math.ceil(w/3)),1,-1 do
    local text=s:sub(1,utf8.offset(s,i+1)-1):gsub("%s+$","")..dots..suffix
    if size(text)<=w then return text end
  end
  return s
end
function work:sectionTitle(st,hot)
  local label=fit.legends and "SEEK" or "SEEK / PROGRESS"
  if self:hasMap() then
    local current
    for _,v in ipairs(self.regions) do
      if v.a>st.pos then break end
      if st.pos<v.b then current=v end
    end
    if current then
      local total=self:measure(current.b-1e-6)-self:measure(current.a)+1
      local n=self:measure(st.pos)-self:measure(current.a)+1
      label=self:truncate(current.text,C_SEEK.w-130).."  "..n.."/"..max(1,total)
    else
      label="SECTIONS"
      for _,m in ipairs(self.marks) do if m.a>st.pos then break end;label=m.text end
    end
  end
  self:text(label,C_SEEK.x,126,C_SEEK.w-(fit.legends and hot and 103 or 63),hot and (night.on and PINK or RASPBERRY) or night:ink(DEEP))
end
function work:map(st)
  if not self:hasMap() then return end
  local w,x=SEEK_W,SEEK_X
  local length=max(.001,self.mapEnd,st.projlen)
  local cache=self.mapCache
  if not cache or cache.width~=w or cache.length~=length then
    local function pos(t) return clamp(floor(w*t/length+.5),0,w-1) end
    cache={width=w,length=length,points={},bands={},all={}}
    for _,v in ipairs(self.regions) do
      local a,b=pos(v.a),pos(v.b)
      cache.bands[#cache.bands+1]={a=a,w=max(1,b-a-1),region=v}
      cache.all[#cache.all+1]=v
    end
    for _,v in ipairs(self.marks) do
      cache.points[#cache.points+1]={a=pos(v.a),region=v}
      cache.all[#cache.all+1]=v
    end
    self.mapCache=cache
  end
  local hot=self:hit(x,151,w,12,st.recing and "REC LOCK" or "RIGHT: SECTIONS") and not st.recing
  local selected,dist=nil,5
  for _,b in ipairs(cache.bands) do
    local v=b.region
    rect(x+b.a,153,b.w,8,v.color)
    if st.pos>=v.a and st.pos<v.b then rect(x+b.a,159,b.w,2,INDIGO) end
    if hot and self.x-x>=b.a and self.x-x<=b.a+b.w then selected=v end
  end
  for _,p in ipairs(cache.points) do
    local dx=abs(self.x-x-p.a)
    rect(x+p.a,152,1,10,DEEP)
    rect(x+p.a-1,152,3,3,INDIGO)
    if hot and dx<dist then dist=dx;selected=p.region end
  end
  if hot and self.right then
    local names={}
    for j,v in ipairs(cache.all) do
      names[j]=(v.b>v.a and "R " or "M ")..v.num.."   "..fmt_time(v.a).."  "..v.text
    end
    selected=cache.all[self:menu(names)]
  end
  if selected then
    self.hover=unicode(selected.text) and fmt_time(selected.a).." / DBL LOOP" or selected.text.." / DBL LOOP"
    if (self.left or self.right) and (r.GetPlayState()&4)==0 then
      local t=r.time_precise()
      local id=selected.num.."@"..selected.a.."/"..selected.b
      if selected.b>selected.a and (self.shift or (self.mapHit==id and t-self.hitTime<.36)) then
        self:setRange(selected.a,selected.b,1,"REGION LOOP")
        self.mapHit=nil
      else
        seek_to(selected.a)
        self.mapHit=id;self.hitTime=t
      end
    end
  end
end

--@@REGISTRY@@
local focus={sizes={15,18,21,24}}
--@@STRIP@@
--@@CRYSTAL@@
--@@FOCUS@@
--@@RACK@@
--@@FX_GROUPS@@
--@@TRACK_ACTIVITY@@
--@@GLOBAL_SEARCH@@
--@@FX_RACK@@
--@@PAGE_MODULES@@
-- Host extensions with additional tool columns keep their registered slots.
work.singlePage=#ui.tools==1 and r.GetExtState("MarinePocketStage4","rackLayout")~="columns"
fit.singlePage=work.singlePage
end)()
