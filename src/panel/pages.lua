-- Shared controls and the seek/marker strip. Page modules are assembled
-- into this scope, but each has a private set of locals.
;(function()
local r=reaper
local colors={
  normal={C(69,62,113),C(126,120,171),C(93,86,139),C(53,45,89),ICE},
  light={CREAM_L,BORDER_LAV,WHITE,CREAM_D,PLUM},
  rose={PINK,PINK_D,PINK_LL,PINK_D,DEEP},
  gold={YELLOW,YELLOW_D,YELLOW_L,YELLOW_D,DEEP},
  mint={MINT,TEAL,IVORY,TEAL,DEEP},
  dim={LCDBG,C(96,89,138),LCDDIM,LCDBG,LAV_D},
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
  local short=s
  if size(s)>w then
    local a,b=s:match("^(.-) / (.+)$")
    if a and size(a)<=w then
      if fit.focused and size(b)<=w then
        self:text(a,x,5,w,ink)
        return self:text(b,x,16,w,ink)
      end
      if size(a.."...")<=w then short=a.."..." end
    end
    local mx,my=GFX.mouse_x,GFX.mouse_y
    if mx>=0 and my>=0 and mx<fit.ww and my<fit.hh and not drag_mode and not self.cargo and (GFX.mouse_cap&3)==0 then
      if prev and prev.s==s and abs(mx-prev.x)+abs(my-prev.y)<=4 then self.hintDetail=prev
      else self.hintDetail={s=s,x=mx,y=my,show=now+.4} end
    end
  end
  self:text(short,x,y,w,ink)
end
function work:drawHintDetail(now)
  local t=self.hintDetail
  if not t or now<t.show or self.touchTip or self.cargo or self.search then return end
  local font=clamp(floor(fit.ww/105),14*fit.ratio,20*fit.ratio)
  GFX.setfont(12,onMac and "PingFang SC" or "Microsoft YaHei UI",font)
  -- Measure once per stationary hover, including after a resize.
  if t.width~=fit.ww or t.font~=font then
    local limit=max(1,fit.ww-34)
    t.width,t.font,t.lines=fit.ww,font,{t.s}
    t.w,t.h=GFX.measurestr(t.s)
    if t.w>limit then
      local line=""
      t.lines,t.w={},0
      for word in t.s:gmatch("%S+") do
        local nextLine=line=="" and word or line.." "..word
        if line~="" and GFX.measurestr(nextLine)>limit then t.lines[#t.lines+1]=line;line=word
        else line=nextLine end
        t.w=max(t.w,(GFX.measurestr(line)))
      end
      t.lines[#t.lines+1]=line
    end
  end
  local bw,bh=t.w+22,#t.lines*t.h+10
  local x=clamp(t.x+12,6,fit.ww-bw-6)
  local y=t.y+font+9
  if y+bh>fit.hh-5 then y=max(4,t.y-bh-12) end
  rect(x,y,bw,bh,night.on and LCDBG or INDIGO,.98)
  frame(x,y,bw,bh,PERI,.7,1)
  rect(x+1,y+1,3,bh-2,MINT)
  GFX.set(1,1,1,1)
  for i,line in ipairs(t.lines) do
    GFX.x,GFX.y=x+12,y+5+(i-1)*t.h
    GFX.drawstr(line)
  end
end
function work:input(x,y,l,b,d,shift,wheel)
  self.x,self.y,self.left,self.right,self.down,self.shift,self.wheel=x,y,l,b,d,shift,wheel
  -- Drop targets belong to this frame's pointer position only. The pending
  -- insertion gap is re-derived by the page that draws the chain under the mouse.
  self.dropRow=nil
  if self.cargo then self.cargo.fxAt=nil else self.dropLine=nil end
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
    if tip then self.hover=tip end
    return true
  end
end
function work:key(x,y,w,h,s,style,tip,off)
  local hot=not off and self:hit(x,y,w,h,tip)
  local active=hot and self.down
  local a=colors[off and "dim" or style or "normal"]
  if night.on and a==colors.gold then a={YELLOW,YELLOW_D,YELLOW_L,YELLOW_D,DEEP} end
  if night.on and a==colors.light then a={night.key,night.edge,night.edge,night.shade,night.frost} end
  if hot and (not style or style=="normal") then a=colors.indigo end
  draw_keycap(x,y,w,h,a[1],a[2],a[3],a[4],active,hot)
  self:text(s,x+3+(active and 1 or 0),y+floor((h-7)/2)+(active and 1 or 0),w-6,a[5],true)
  if hot then
    if self.left then return 1 end
    if self.right then return 2 end
  end
end
local function cell(x,width,i,n)
  local a=floor(width*(i-1)/n)
  return x+a,floor(width*i/n)-a-3
end
function work:sectionTitle(st,hot)
  local label="SEEK / PROGRESS"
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
  self:text(label,C_SEEK.x,126,C_SEEK.w-63,hot and (night.on and PINK or RASPBERRY) or night:ink(DEEP))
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
  local hot=self:hit(x,151,w,12,"RIGHT: SECTIONS")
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
    if (self.left or self.right) and not st.recing then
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
