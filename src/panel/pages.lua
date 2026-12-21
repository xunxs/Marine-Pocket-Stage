-- Two action rows fit under the 18 px tabs on the same LCD.
do
local r=reaper
local pages={"VU","LOOP","FAV","FX","MARK","USER"}
local hints={"MASTER AND TRACK SCOPE","BARS / SELECTED ITEMS","RIGHT: SET FAVORITE","RIGHT: BYPASS / SHIFT: FAV","NATIVE PROJECT MARKERS","RIGHT: BIND ACTION"}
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
function work:input(x,y,l,b,d,shift,wheel)
  self.x,self.y,self.left,self.right,self.down,self.shift,self.wheel=x,y,l,b,d,shift,wheel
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
function work:vu(x,w,st,tr,master,muted)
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
  local wid=x+w-sx-10
  local col=sx+7
  local tag=tr and ("TR "..floor(get_tr_num(tr,"IP_TRACKNUMBER",1))) or ""
  px("SCOPE "..tag,col,195,1,ICE)
  if wid>99 then px_r(scope_gain==1 and "1X" or "2.8X",x+w-3,195,1,PINK_LL) end
  if self:hit(sx,192,x+w-sx,54,"PRE-FX AUDIO / ZOOM") and self.left then scope_gain=scope_gain==1 and 2.8 or 1 end
  for j=0,wid-1,6 do rect(col+j,224,2,1,ICE,.45) end
  local buf=read_osc(st.pos,st.active,tr,st.srate)
  if not buf then
    local hint=tr and (st.active and "NO AUDIO" or "IDLE") or (wid>=74 and "SELECT TRACK" or "SELECT")
    px_c(hint,col+floor(wid/2),231,1,LAV,.85)
    return
  end
  local columns=min(floor(wid/2),180)
  for j=0,columns-1 do
    local a,b=1e9,-1e9
    for k=floor(j*OSC_N/columns)+1,floor((j+1)*OSC_N/columns) do
      local v=buf[k] or 0;a=min(a,v);b=max(b,v)
    end
    local y=224-floor(clamp(b*scope_gain*17,-17,17))
    rect(col+floor(j*wid/columns),y,2,max(1,225-floor(clamp(a*scope_gain*17,-17,17))-y),MINT)
  end
end
function work:loopPage(x,w,st)
  local a,b,on=self:range()
  local span=0
  if b>a and on==1 then
    local i,j=self:measure(a),self:measure(b)
    if abs(self:bar(i)-a)<1e-6 and abs(self:bar(j)-b)<1e-6 then span=j-i end
  end
  for i,v in ipairs({1,2,4,8,16,"SEL","PREV","NEXT","BACK","CLEAR"}) do
    local row=i<=6
    local bx,bw=cell(x,w+3,row and i or i-6,row and 6 or 4)
    local active=span==v
    local tip=type(v)=="number" and ("LOOP "..v.." BARS") or
      ({SEL="LOOP SELECTED ITEMS",PREV="MOVE LOOP BACK",NEXT="MOVE LOOP FORWARD",BACK="RESTORE LAST LOOP",CLEAR="REMOVE LOOP"})[v]
    local k=self:key(bx,row and 194 or 222,bw,23,tostring(v),active and "gold" or v=="SEL" and "mint" or v=="CLEAR" and "rose" or "normal",tip,st.recing)
    if k then self:loop(k==2 and "BACK" or v,st) end
  end
end
function work:favPage(x,w,tr)
  for i=1,5 do
    local bx,bw=cell(x,w+3,i,5)
    local t=self:lookup(self.pins[i])
    local key=self:key(bx,194,bw,25,t and self:trackLabel(t) or self.pins[i] and "LOST" or "+ "..i,
      (t and t==tr) and "gold" or t and "light" or "normal","CLICK SELECT / RIGHT SET")
    if t then rect(bx+5,215,bw-10,2,get_track_color_rgb(t) or PINK) end
    if key then self:favorite(i,key==2) end
  end
  local label=self.lock and "PINNED" or "FOLLOW"
  px(label,x+2,229,1,self.lock and YELLOW_L or MINT)
  self:text(tr and self:trackLabel(tr) or "NO TRACK",x+51,229,w-126,ICE)
  if self:key(x+w-65,223,65,21,self.lock and "UNPIN" or "PIN",self.lock and "gold" or "mint","LOCK TRACK",not tr and not self.lock)==1 then self:pin(tr) end
end
function work:fxPageView(x,w,tr)
  if not tr then px_c("SELECT A TRACK",x+floor(w/2),215,1,ICE);return end
  local count=r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  local per=w>=370 and 4 or 3
  local last=max(0,math.ceil(count/per)-1)
  self.fxPage=clamp(self.fxPage,0,last)
  if count==0 then px_c("NO FX  /  OPEN CHAIN TO ADD",x+floor(w/2),202,1,ICE) end
  for j=1,per do
    local i=self.fxPage*per+j-1
    if i>=count then break end
    local bx,bw=cell(x,w+3,j,per)
    local _,s=r.TrackFX_GetFXName(tr,i,"")
    local off=r.TrackFX_GetOffline(tr,i)
    local enabled=r.TrackFX_GetEnabled(tr,i)
    local txt=s:gsub("^[%w ]+: *",""):gsub(" %([^()]+%)$","")
    local starred=false
    for _,v in ipairs(self.fxStars) do if v==s then starred=true end end
    local k=self:key(bx,194,bw,24,off and "OFFLINE" or (starred and "* " or "")..txt,
      off and "dim" or enabled and "mint" or "normal","L OPEN / R BYPASS / SH FAV")
    if k then self:fx(tr,i,k==2 and "bypass" or self.shift and "star" or "open") end
  end
  for j,v in ipairs({"<",">","CHAIN","FAV +","DRY"}) do
    local bx,bw=cell(x,w+3,j,5)
    local k=self:key(bx,222,bw,23,v,(v=="DRY" and self.dryState) and "rose" or v=="FAV +" and "gold" or "normal",
      v=="DRY" and "HOLD DRY / MAX 8 SEC" or v=="FAV +" and "FX FAVORITES" or nil,
      (j==1 and self.fxPage==0) or (j==2 and self.fxPage==last) or (j==5 and count==0))
    if k==1 then
      if j<=2 then self.fxPage=clamp(self.fxPage+(j==1 and -1 or 1),0,last)
      elseif j==3 then r.TrackFX_Show(tr,0,1)
      elseif j==4 then self:fxMenu(tr)
      else self:dry(tr) end
    end
  end
end
function work:markerPage(x,w,st)
  local count=#self.marks
  local last=max(0,math.ceil(count/2)-1)
  if self:hit(x,192,w,55) and self.wheel~=0 then
    self.markPage=self.markPage+(self.wheel>0 and -1 or 1)
  end
  self.markPage=clamp(self.markPage,0,last)
  local ctrl=w<320 and 91 or 112
  local col=x+w-ctrl
  local current
  for i,m in ipairs(self.marks) do if m.a>st.pos+.0001 then break end;current=i end
  for j=1,2 do
    local i=2*self.markPage+j
    local m=self.marks[i]
    local y=194+(j-1)*28
    if m then
      local hot=self:hit(x,y,col-x-4,23,"GO / SHIFT PLAY / R EDIT")
      rect(x,y,col-x-5,23,hot and INDIGO or LCDDIM,.93)
      rect(x,y,3,23,m.color)
      local idw=clamp(px_w(tostring(m.num),1)+9,22,46)
      px_r(fit_px(tostring(m.num),idw-3,1),x+idw,y+8,1,i==current and YELLOW_L or m.color)
      px(fmt_time(m.a),x+idw+6,y+8,1,i==current and YELLOW_L or ICE)
      local start=x+idw+61
      self:text(m.label~="" and m.label or "MARK "..m.num,start,y+8,col-start-9,m.label~="" and IVORY or LAV)
      if hot and (self.left or self.right) then
        self:mark(m,self.right and "menu" or self.shift and "preroll" or "seek")
      end
    else
      px(j==1 and "NO MARKERS" or "+ MARK AT CURSOR",x+5,y+8,1,j==1 and ICE or LAV)
    end
  end
  local half=floor(ctrl/2)-1
  local k=self:key(col,194,half,23,"+ MARK","rose","ADD / RIGHT NAME")
  if k then self:addMarker(st.pos,k==2 or self.shift) end
  k=self:key(col+half+3,194,ctrl-half-3,23,"ALL "..count,"mint","LIST / RIGHT SEARCH",count==0)
  if k then self:allMarkers(k==2) end
  if self:key(col,222,24,23,"<","normal",nil,self.markPage==0)==1 then self.markPage=self.markPage-1 end
  if self:key(x+w-24,222,24,23,">","normal",nil,self.markPage>=last)==1 then self.markPage=self.markPage+1 end
  if self:key(col+26,222,ctrl-52,23,(self.markPage+1).."/"..(last+1),"normal","PAGE AT PLAYHEAD")==1 then
    self.markPage=floor(((current or 1)-1)/2)
  end
end
local focus={sizes={15,18,21,24}}
-- Tabs never move when the active list is short, empty or being filtered.
-- The right side is reserved for the same search and paging controls on both pages.
local function browserHeader(self,k,x,w,library,files)
  local fx=k==2
  local second=fx and library or not fx and files
  local left=fx and "FX CHAIN" or "ROUTING"
  local right=fx and "FX LIBRARY" or "SAMPLES"
  local a=fx and 73 or 64
  local b=fx and 85 or 64
  local tabX=x+6
  local function tab(tx,bw,name,on,tip)
    local action=self:key(tx,263,bw,20,name,on and "rose" or "normal",tip)
    if on then rect(tx+4,283,bw-8,1,night.on and PINK or RASPBERRY) end
    return action
  end
  local l=tab(tabX,a,left,not second,fx and "TRACK FX CHAIN" or "SENDS AND RECEIVES")
  local rtab=tab(tabX+a+3,b,right,second,fx and "INSTALLED FX / RIGHT REFRESH" or "BROWSE AND DRAG AUDIO")
  if l==1 and second or rtab==1 and not second or fx and rtab==2 then
    if fx then self:browseFX(rtab==2) else self:showSamples(not second) end
    return
  end
  local cursor=tabX+a+b+8
  if not fx and files then
    if focus.toggle(self,cursor,263,false) then return end
    cursor=cursor+30
  end
  if library and fx then
    if self:key(cursor,264,40,18,"INST",self.instruments and "gold" or "light","INSTRUMENTS ONLY")==1 then
      self.instruments=not self.instruments
      self:filterFX(self.fxQuery)
      return
    end
    cursor=cursor+44
  end
  local q=fx and (library and self.fxQuery or self.chainQuery) or (files and self.fileQuery or self.routeQuery)
  local edge=x+w-60
  if q~="" or (not fx and files and (self.fileType or self.fileCategory or self.fileKind)) then
    if self:key(edge-19,264,19,18,"X","rose","CLEAR SEARCH")==1 then
      if fx and library then self:filterFX("")
      elseif not fx and files then self:fileAction("clear")
      else self:filterRows(k,nil,true) end
      return
    end
    edge=edge-22
  end
  local bw=min(146,edge-cursor)
  local samples=not fx and files
  local needsFolder=samples and (not self.directory or self.scan)
  if self:key(edge-bw,264,bw,18,q~="" and q or "FIND",q~="" and "indigo" or "light",
      samples and "SEARCH SUBFOLDERS" or "SEARCH CURRENT LIST",needsFolder)==1 then
    if fx and library then self:findFX()
    elseif not fx and files then self:fileAction("find")
    else self:filterRows(k) end
  end
end

local function listenStrip(self,x,y,w,ink,dim)
  local db=self.listenDB
  local auto=self.listenAuto
  local width=math.min(w-106,260)
  local sx=x+2
  if w>=210 then
    px("VOL",sx,y+6,1,dim);sx=sx+23
    width=math.min(w-129,260)
  end
  local c=night.on and MINT or INDIGO
  local hot=self:hit(sx-2,y,width+51,19,"PREVIEW VOL / WHEEL 1 DB / RIGHT RESET")
  if hot and self.left and self.x<=sx+width+2 then drag_mode="listen" end
  if drag_mode=="listen" and self.down then
    self:setListen(-49+37*clamp((self.x-sx)/width,0,1),auto)
  elseif hot and self.wheel~=0 then
    self:setListen(db+(self.wheel>0 and 1 or -1),auto)
  elseif hot and self.right then self:setListen(-18,auto) end
  db=self.listenDB
  local fill=floor(width*(db+49)/37+.5)
  rect(sx,y+7,width,5,night.on and night.edge or BORDER_LAV)
  if fill>0 then rect(sx,y+7,fill,5,c) end
  rect(sx+fill-2,y+3,5,13,hot and ink or c)
  px_r(db<=-49 and "MUTE" or db.." DB",sx+width+47,y+6,1,db<=-49 and CORAL or ink)
  if self:key(x+w-49,y,49,19,"AUTO",auto and "mint" or "light","TAME LOUD SAMPLES / PEAK LIMIT ALWAYS ON")==1 then
    self:setListen(db,not auto)
  end
end

local function sampleBar(self,x,w,range,ink,dim,small)
  local dir=self.directory
  local spare=min(w-32,460)
  local unit=floor((spare-238)/6)
  local cx=x+6
  local function button(name,width,tip,style,off)
    local key=self:key(cx,286,width,19,name,style or "light",tip,off)
    cx=cx+width+4
    return key
  end
  local key=button("OPEN",42+unit,"CHOOSE LIBRARY / RIGHT REFRESH","normal")
  if key then self:fileAction("pick",key==2) end
  if button(self.returnSearch and "BACK" or "UP",36+unit,"BACK TO RESULTS OR PARENT",nil,
      not self.returnSearch and (not dir or dir==self.libraryRoot))==1 then self:fileAction("up") end
  if button("ROOT",38+unit,"LIBRARY ROOT",nil,not dir)==1 then self:fileAction("root") end
  key=button("FAV",33+unit,"STARRED SAMPLES / RIGHT: FOLDERS",self.starSamples and "gold" or "light")
  if key==1 and dir and not self.scan then self:favoriteSamples();return
  elseif key==2 or (key==1 and not dir) then self:sampleMenu(false);return end
  if button("RECENT",48+unit,"RECENT FILES AND FOLDERS","light",#self.recent==0)==1 then self:sampleMenu(true) end
  if button("MEDIA",min(84,x+w-6-cx),"OPEN MEDIA EXPLORER","normal")==1 then
    self:media(self.sample and self.sample.path or dir)
  end
  if x+w-cx>=92 and dir then self:text(self.starSamples and "STARRED" or self.fileDeep and "SUBFOLDERS" or "LIBRARY",cx+7,292,x+w-cx-16,dim) end
  local bw=min(74,floor(w*.2))
  local locked=not dir or self.scan~=nil
  key=self:key(x+6,308,bw,18,self.fileCategory or "SOUND",self.fileCategory and "rose" or "normal","SOUND / RIGHT RESET",locked)
  if key then self:fileAction("category",key==2);return end
  key=self:key(x+10+bw,308,47,18,self.fileKind or self.fileType or "TYPE",(self.fileType or self.fileKind) and "rose" or "light","LOOP / ONE SHOT / FORMAT",locked)
  if key then self:fileAction("type",key==2) end
  -- Once the parent scrolls out of view its fold control stays in the path bar.
  local first=not self.fileDeep and self.fileRows[self.offsets[3]+1]
  local parentIndex=first and first.parentIndex
  local parent=parentIndex and self.fileRows[parentIndex]
  local folder=parent and parent.name or dir and dir:match("([^/\\]+)[/\\]$") or dir or "NO FOLDER"
  if self.searchBusy then range="SCAN "..#self.fileRows end
  local start=x+bw+61
  local space=x+w-start-16-px_w(range,1)
  if small and dir then
    if space<143 then
      listenStrip(self,start,308,x+w-start-7,ink,dim)
      return
    end
    listenStrip(self,start,308,space,ink,dim)
  elseif dir then
    local title=self.starSamples and "STARRED" or self.fileDeep and folder or (self.rootClosed and "+ " or "- ")..folder
    key=self:key(start,308,max(18,space),18,title,"light",self.fileDeep and "JUMP TO FOLDER" or "FOLD / RIGHT: JUMP TO FOLDER")
    if key==1 and not self.fileDeep then self:toggleFolder(parent,parentIndex)
    elseif key and parent then self:fileFolder(parent.path)
    elseif key then self:fileAction("path") end
  else self:text(folder,start,314,space,dim) end
  px_r(range,x+w-9,314,1,dim)
end

-- Keep identifying suffixes (numbers, key and variation) visible in long names.
local function fileLabel(self,label,w)
  if w<74 or size(label)<=w or not utf8.len(label) then return label end
  local n=utf8.len(label)
  local lo,hi,best=1,n-1,"..."
  while lo<=hi do
    local k=(lo+hi)//2
    local tail=min(22,floor(k*.43))
    local head=label:sub(1,utf8.offset(label,k-tail+1)-1)
    local suffix=label:sub((utf8.offset(label,n-tail+1)))
    local short=head.."..."..suffix
    if size(short)<=w then best=short;lo=k+1 else hi=k-1 end
  end
  return best
end
local function folderIcon(x,y,dark)
  local edge=dark and C(178,124,69) or C(166,100,54)
  local gold=dark and C(234,189,125) or C(240,179,95)
  rect(x,y-2,7,3,edge)
  rect(x,y,15,10,edge)
  rect(x+1,y-1,5,3,gold)
  rect(x+1,y+1,13,8,gold)
  rect(x+2,y+2,11,2,CREAM_L)
  rect(x+1,y+4,13,1,edge)
end
local starRuns=(function()
  local shapes={[false]={},[true]={}}
  for j,line in ipairs({"     #     ","    #+#    ","    #+#    ","####+++####"," #+++++++# ",
                         "  #+++++#  ","  #+++++#  ","  #++#++#  "," #+## ##+# "," ##     ## "}) do
    for filled,runs in pairs(shapes) do
      for start,run in line:gmatch(filled and "()([#+]+)" or "()(#+)") do
        runs[#runs+1]={5+start,j-1,#run}
      end
    end
  end
  return shapes
end)()
local function sampleStar(self,row,x,y,h,dim)
  local saved=self.starSet[row.path]
  local hot=not self.cargo and not self.scrollGrab and self:hit(x,y,23,h,saved and "REMOVE FROM FAVORITES" or "STAR SAMPLE")
  local gold=night.on and YELLOW or C(188,109,30)
  local color=hot and (night.on and PINK or RASPBERRY) or saved and gold or dim
  local sy=y+floor((h-10)/2)
  for _,run in ipairs(starRuns[saved or false]) do rect(x+run[1],sy+run[2],run[3],1,color) end
  if hot and self.left then self:starSample(row);return true end
end
local function waveform(self,x,y,w,h,ink,dim,stripe)
  if h<20 then return end
  rect(x,y,w,h,stripe)
  if h>=64 then
    listenStrip(self,x+5,y+h-20,w-10,ink,dim)
    h=h-22
  end
  local s=self.sample
  if not s then
    self:text("SELECT A SAMPLE TO PREVIEW",x+3,y+floor((h-7)/2),w-6,dim,true)
    return
  end
  local playing=self.playingFile==s.path
  local full=h>=40
  local by=y+floor((h-19)/2)
  local start=x+6
  local time=string.format("%.2f S",s.duration)
  local tw=px_w(time,1)
  local extent=w-12
  if full then
    sampleStar(self,s,x+1,y,17,dim)
    self:text(r.MarineDeck_Audition and fileLabel(self,s.name,extent-tw-27) or "RESTART FOR PREVIEW",start+20,y+5,extent-tw-27,ink)
  end
  px_r(time,x+w-5,full and y+5 or by+6,1,dim)
  local sy,wh=y+(full and 17 or 3),h-(full and 21 or 6)
  local sw=extent-(full and 0 or tw+7)
  local mid=sy+floor(wh/2)
  local wave=s.wave
  if not wave then self:text("NO WAVEFORM",start,mid-3,sw,dim);return end
  local hover=not self.cargo and self:hit(start,sy,sw,wh,"PLAY FROM HERE / RIGHT OR ESC: STOP")
  if hover and self.left then self:listen(s,(self.x-start)/sw)
  elseif hover and self.right then self:stopSample() end
  local progress=clamp((self.samplePos or 0)/(s.duration*1000),0,1)
  local bars=max(1,min(#wave,floor(sw/3)))
  for i=0,bars-1 do
    local peak=0
    for j=1+floor(i*#wave/bars),floor((i+1)*#wave/bars) do peak=max(peak,wave[j]) end
    local bh=min(wh,max(1,floor(sqrt(peak)*wh+.5)))
    local u=floor(i*sw/bars)
    rect(start+u,mid-floor(bh/2),max(1,floor((i+1)*sw/bars)-u-1),bh,
        i/bars<progress and (night.on and PINK or RASPBERRY) or (night.on and MINT or INDIGO))
  end
  if playing then rect(start+floor(progress*(sw-1)),sy,1,wh,ink) end
  if hover then rect(floor(self.x),sy,1,wh,night.on and YELLOW or RASPBERRY) end
end

--@@FOCUS@@
-- The wide browser lives entirely below the deck. Narrow docks retain the
-- original chain and routing views without any hidden filter actions.
function work:rack(tr,now)
  local width,height=fit.rectW,fit.rackH
  local over=self.y>=260
  if not self.down or drag_mode~="rack" then self.scrollGrab=nil end
  self.dropRow=nil
  if not over and not self.scrollGrab and not self.cargo and not self.rackOver and self.rackNext and now<self.rackNext and
     self.rackTrack==tr and self.rackProject==self.proj and self.rackDark==night.on and
     self.rackWidth==width and self.rackHeight==height then return end
  self.rackWidth,self.rackHeight,self.rackDark=width,height,night.on
  self.rackText=nil
  self.rackOver,self.rackNext=over,now+.15
  local wide=width>=926 and height>=105
  local top=wide and 309 or 286
  local available=height-(top-260)-10
  local rows=max(1,min(48,floor(available/(wide and 21 or 23))))
  local rowH=min(32,floor(available/rows))
  local files=wide and self.fileOpen
  local expanded=files and self.sampleWide
  local library=wide and not expanded and self.catalogOpen
  local count,matches
  if expanded then count=0
  elseif wide then count,matches=self:trackRows() else count=r.CountTracks(0) end
  local dark=night.on
  local ink=night:ink(DEEP)
  local dim=dark and night.soft or PLUM
  local line=dark and night.edge or BORDER_LAV
  local paper=dark and C(30,36,57) or CREAM_L
  local stripe=dark and C(35,43,66) or CREAM
  local bg=dark and night.bg or CREAM_D
  rect(0,260,width,height,bg)
  local offsets=self.offsets
  if self.rackWide~=wide then
    if self.rackWide then self.wideOffsets=offsets;self.offsets={0,0,0}
    elseif wide and self.wideOffsets then self.offsets=self.wideOffsets;self.wideOffsets=nil end
    offsets=self.offsets
  end
  if not expanded and self.rackTrack~=tr then
    self.rackTrack=tr
    self.bookmarks.chain=0
    if not library then offsets[2]=0 end
    if not files then offsets[3]=0 else self.routeOffset=0 end
    local i=tr and floor(get_tr_num(tr,"IP_TRACKNUMBER",1)) or 1
    if matches then
      local idx=i-1
      i=0
      for j,v in ipairs(matches) do if v==idx then i=j;break end end
    end
    if i>0 and (i<=offsets[1] or i>offsets[1]+rows) then offsets[1]=(i-1)//rows*rows end
  end
  self.rackProject,self.rackRows,self.rackWide,self.rackTop=self.proj,rows,wide,top
  if files then self:scanFiles() end
  if library and self.starKey~=table.concat(self.fxStars,"\t") then self:filterFX(self.fxQuery) end
  local function db(v)
    return v and v>.00001 and string.format("%.1f DB",amp_to_db(v)) or "-INF DB"
  end
  local nf=tr and r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  local ns=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,0) or 0
  local nr=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,-1) or 0
  local nh=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,1) or 0
  local cols=width>=880 and 3 or 2
  local edge=cols==3 and {10,floor(.30*width),floor(.68*width),width-4}
                         or {10,floor(.53*width),width-4}
  if expanded then edge[3]=clamp(floor(width*.265),258,390) end
  local accents={dark and PINK or RASPBERRY,dark and MINT or INDIGO,dark and YELLOW or PLUM}
  local function column(k,title,full,empty,indices)
    local j=k-3+cols
    local x,w=edge[j],edge[j+1]-edge[j]-6
    local accent=accents[k]
    local samples=k==3 and files
    local top,available,rows,rowH=top,available,rows,rowH
    local footer=0
    if samples then
      top=expanded and 326 or 331
      available=height-(top-260)-10
      if not expanded and available>=66 and self.directory and (self.fileDeep or self.hasAudio) then
        footer=available>=112 and min(84,max(64,floor(available*.41))) or 25
        available=available-footer-3
      end
      rows=max(1,min(64,floor(available/(expanded and focus.sizes[self.sampleSize]+(available<90 and 8 or 10) or 21))))
      rowH=min(expanded and 38 or 32,floor(available/rows))
      if self.keepSample and self.sample then
        for i=offsets[k]+1,min(full,offsets[k]+(self.sampleRows or 0)) do
          if self.fileRows[i].path==self.sample.path then offsets[k]=max(offsets[k],i-rows);break end
        end
      end
      self.keepSample=nil
      self.sampleTop,self.sampleRows,self.sampleH=top,rows,rowH
      self.sampleLeft,self.sampleRight=x,x+w-16
      self.waveY,self.waveHeight=top+available+3,footer
      if self.restoreOffset and (not self.searchBusy or full>=self.restoreOffset+rows) then
        offsets[k],self.restoreOffset=self.restoreOffset,nil
      end
      if self.folderAnchor and not self.fileDeep then
        local i=self.folderAnchor
        offsets[k]=max(offsets[k],i+1-rows)
        if not (self.fileRows[i] and self.fileRows[i].reading) then self.folderAnchor=nil end
      end
      if self.fileReveal then
        offsets[k]=max(0,self.fileReveal-1-rows//2)
        self.fileReveal=nil
      end
    end
    local n=full
    if wide and (k==3 and not files or k==2 and not library) then n,indices=self:rowIndex(k,tr,full,ns,nr) end
    local last=max(0,n-rows)
    local at=clamp(offsets[k],0,last)
    local pages=max(1,math.ceil(n/rows))
    local page=at==last and pages or at//rows+1
    rect(x+2,260,w-4,height-8,line)
    rect(x,262,w,height-12,line)
    rect(x+1,263,w-2,height-14,paper)
    rect(x+3,261,w-6,24,stripe)
    if not wide or k==1 then rect(x+8,268,3,10,accent) end
    local edgeX=x+w-(last>0 and 59 or 3)
    local function tool(label,bw,hint,style)
      edgeX=edgeX-bw-3
      return self:key(edgeX,264,bw,18,label,style or "normal",hint)
    end
    if expanded then
      if focus.header(self,x,w,height,ink,dim,line,paper,stripe) then return end
    elseif wide and k~=1 then
      browserHeader(self,k,x,w,library,files)
      if not self.rackNext and (self.left or self.right) and self.y<285 and self.x>=x and self.x<x+w then return end
    else
      local query=wide and self.query or ""
      if wide then
        if last>0 and tool(page.."/"..pages,48,"GO TO PAGE")==1 then
          local ok,p=r.GetUserInputs("MARINE  /  TRACKS",1,"页码  1-"..pages,tostring(page))
          if ok and self:same() then
            local v=tonumber(p)
            if v and v>=1 and v<=pages and v==floor(v) then at=(v-1)*rows
            else self:notice("INVALID PAGE") end
          end
        end
        if tool("GO",30,"GO TO TRACK NUMBER")==1 then self:jumpTrack();return end
        if query~="" and tool("X",18,"CLEAR SEARCH","rose")==1 then self:setQuery("");return end
        if tool("FIND",40,"FIND TRACK / #NUMBER","light")==1 then self:findTrack();return end
      end
      local space=edgeX-x-20
      local heading=query~="" and query or title.." / "..n
      if wide and size(heading)>space and size(title)<=space and query=="" then heading=title end
      if size(heading)>space and query=="" then
        heading=(k==1 and "TR " or k==3 and "IO " or "FX ")..n
      end
      self:text(heading,x+16,270,space,ink)
    end
    if last==0 and wide and k~=1 and not expanded then
      self:key(x+w-56,264,24,18,"<","normal",nil,true)
      self:key(x+w-29,264,24,18,">","normal",nil,true)
    end
    if last>0 then
      if self:hit(x,top,w,rows*rowH) and self.wheel~=0 and not self.scrollGrab and (not self.cargo or k==1) then
        local stride=self.shift and rows or max(1,floor(abs(self.wheel)/120+.5))
        at=at+(self.wheel<0 and stride or -stride)
      end
      if expanded then
        at=at+focus.pages(self,x+w,at,last,rows,n)*rows
      else
        if self:key(x+w-56,264,24,18,"<","normal","PREVIOUS ROWS")==1 then at=(page-2)*rows end
        if self:key(x+w-29,264,24,18,">","normal","NEXT ROWS")==1 then at=page*rows end
      end
      at=clamp(at,0,last)
      -- This gutter is never part of a row, even at the last page.
      local bx,bh=x+w-15,rows*rowH-2
      local thumb=max(16,floor(bh*rows/n+.5))
      local travel=bh-thumb
      local y=top+floor(at*travel/last+.5)
      local hot=self:hit(bx-2,top,16,bh,"DRAG / CLICK TO JUMP")
      if hot and self.left then
        self.scrollGrab={col=k,dy=self.y>=y and self.y<y+thumb and self.y-y or thumb/2,start=self.y}
        drag_mode="rack"
      end
      local grab=self.scrollGrab and self.scrollGrab.col==k and self.scrollGrab
      if grab and (self.y~=grab.start or self.left and (self.y<y or self.y>=y+thumb)) then
        at=clamp(floor((self.y-top-grab.dy)*last/travel+.5),0,last)
        y=top+floor(at*travel/last+.5)
        grab.start=nil
      end
      rect(bx,top,11,bh,dark and night.bg or CREAM_D)
      rect(bx+1,y,9,thumb,grab and PINK or hot and accent or (dark and C(116,128,174) or C(156,136,196)))
      for d=-2,2,2 do rect(bx+3,y+floor(thumb/2)+d,5,1,paper) end
    end
    offsets[k]=at
    if expanded then
      focus.range(self,x+w,at,rows,n)
      focus.list(self,x,w,top,available,at,rowH,rows,ink,dim,line,stripe)
      return
    elseif wide then
      local range=n==0 and "0 / 0" or (at+1).."-"..min(n,at+rows).." / "..n
      if not samples then px_r(range,x+w-9,293,1,dim) end
      local cx=x+6
      local room=w-22-max(79,px_w(range,1))
      local function chip(name,selected,bw,hint)
        local label=selected or name
        local action=self:key(cx,286,bw,19,label,selected and "rose" or "light",hint.." / RIGHT RESET")
        if not selected then
          local tx=cx+bw-9
          for u=0,2 do rect(tx+u,294+u,5-2*u,1,dim) end
        end
        cx=cx+bw+4
        return action
      end
      if k==1 then
        local bw=min(94,floor(room*.46))
        local key=chip("ALL",self.trackMode,bw,"FILTER TRACKS")
        if key then self:trackFilter(false,key==2);return end
        key=chip("FOLDER",self.folderName,min(171,room-bw-4),"FILTER FOLDER")
        if key then self:trackFilter(true,key==2);return end
      elseif k==2 and library then
        local bw=min(90,floor((room-53)*.44))
        local key=chip("FORMAT",self.format,bw,"FILTER FORMAT")
        if key then self:libraryFilter("format",key==2);return end
        key=chip("MAKER",self.maker,min(171,room-bw-53),"FILTER MAKER")
        if key then self:libraryFilter("maker",key==2);return end
        if self:key(cx,286,45,19,"FAV",self.starOnly and "gold" or "light","FAVORITES / RIGHT CLICK A ROW TO STAR")==1 then
          self.starOnly=not self.starOnly;self:filterFX(self.fxQuery);return
        end
      elseif samples then
        sampleBar(self,x,w,range,ink,dim,footer<64 and (self.fileDeep or self.hasAudio))
        if #self.fileRows~=n then return end
        waveform(self,x+4,top+available+3,w-8,footer,ink,dim,stripe)
        if #self.fileRows~=n then return end
      else
        if k==3 then
          local key=chip("ROUTES",self.routeKind,min(94,floor(room*.46)),"SEND / RECEIVE / HARDWARE")
          if key then self:filterRows(k,"routeKind",key==2);return end
        end
        local key=chip("STATE",k==3 and self.routeMode or k==2 and self.chainMode or nil,
                       min(99,room-(cx-x-6)),"FILTER STATUS")
        if key then self:filterRows(k,k==2 and "chainMode" or "routeMode",key==2);return end
        if k==2 and tr then self:text(self:trackLabel(tr),cx+5,293,room-(cx-x)-4,dim) end
      end
    end
    if n==0 then
      if samples and not self.directory then
        local cy=top+floor(available/2)
        if self:key(x+floor((w-146)/2),cy-10,146,20,"OPEN LIBRARY","rose","CHOOSE A FOLDER")==1 then
          self:fileFolder()
        end
        if available>=66 then
          self:text("CHOOSE A SAMPLE FOLDER",x+6,cy+17,w-12,dim,true)
        end
        return
      end
      self:text((indices or k==2 and library) and "NO MATCHES" or empty,x+4,top+floor(available/2)-4,w-8,dim,true)
      return
    end
    local right=x+w-(last>0 and 16 or 0)
    local previous
    for i=at,min(n,at+rows)-1 do
      local real=indices and indices[i+1] or i
      local y=top+(i-at)*rowH
      local cy=y+floor((rowH-7)/2)
      local label,value,color,object,active,group,indent
      local index=string.format("%02d",real+1)
      local tip
      if k==1 then
        object=r.GetTrack(0,real)
        if not object then break end
        label=self:trackLabel(object)
        value=db(get_tr_num(object,"D_VOL",1))
        color=get_track_color_rgb(object) or accent
        active=object==tr or (wide and r.IsTrackSelected and r.IsTrackSelected(object))
        tip=wide and "DRAG NUMBER: SEND / SHIFT: RANGE" or "SELECT TRACK"
        if wide then
          indent=min(4,r.GetTrackDepth and r.GetTrackDepth(object) or 0)*8
          if get_tr_num(object,"I_FOLDERDEPTH",0)>0 then label="> "..label;group=real end
        end
      elseif k==2 and library then
        object=self.fxResults[i+1]
        local item=self.fxLookup[object]
        label=item.name
        index=item.format
        group=item.format.."\t"..item.maker
        color=self.fxStarred[object] and (dark and YELLOW or RASPBERRY) or item.inst and accents[1] or accent
        tip="DRAG TO TRACK / RIGHT: FAVORITE"
      elseif k==2 then
        local _,name=r.TrackFX_GetFXName(tr,real,"")
        label=name or ""
        value=self:chainState(tr,real)
        color=value=="OFFLINE" and CORAL or value=="ON" and accent or (dark and YELLOW or PLUM)
        tip=wide and "CLICK: OPEN / DRAG: COPY" or "OPEN / HIDE FX"
      elseif files then
        object=self.fileRows[i+1]
        index=object.type
        label=object.name
        active=self.sample and object.path==self.sample.path
        indent=self.fileDeep and 0 or min(8,object.depth or 0)*(w>=400 and 13 or 10)
        value=object.dir and (object.reading and "..." or object.open and tostring(#object.children) or "")
          or object.category~="OTHER" and object.category or object.type
        color=object.dir and accent or accents[2]
        tip=object.dir and "EXPAND / FOLD / RIGHT: OPEN FOLDER" or self.fileDeep and "RIGHT: REVEAL IN FOLDER" or "CLICK: AUDITION / DRAG: INSERT"
      else
        local mute,kind,idx
        index,label,mute,object,kind,idx=self:route(tr,real,ns,nr)
        value=mute and "MUTE" or db(r.GetTrackSendInfo_Value(tr,kind,idx,"D_VOL"))
        color=mute and CORAL or kind==0 and accents[2] or kind==-1 and accents[1] or accent
        group=index
        if wide and object then tip="GO TO CONNECTED TRACK" end
      end
      local hot=tip and not self.scrollGrab and self:hit(x+3,y,right-x-6,rowH,tip)
      local target=k==1 and hot and self.cargo and object~=self.cargo.src
      if target then
        self.dropRow=object
      end
      if samples and object.dir then
        rect(x+3,y,right-x-6,rowH-1,dark and (hot and C(78,69,74) or C(47,46,61)) or
             (hot and C(251,223,191) or C(252,241,228)))
      elseif hot or active then rect(x+3,y,right-x-6,rowH-1,dark and night.key or PINK_LL)
      elseif (i-at)%2==1 then rect(x+3,y,right-x-6,rowH-1,stripe) end
      if target then
        rect(x+3,y,right-x-6,1,accent)
        rect(x+3,y+rowH-2,right-x-6,1,accent)
        rect(x+3,y,1,rowH-1,accent)
        rect(right-4,y,1,rowH-1,accent)
      end
      if group and group~=previous and i>at then rect(x+7,y-1,right-x-15,1,line) end
      previous=group
      if not samples then rect(x+7,cy-2,3,11,color)
      elseif indent>0 then rect(x+11+indent-8,y,1,rowH,line) end
      if samples and active then rect(x+3,y,2,rowH-1,dark and PINK or RASPBERRY) end
      if samples and object.dir then
        local dx=x+8+indent
        for j=0,3 do
          if object.open then rect(dx+j,cy+2+j,7-2*j,1,dim)
          else rect(dx+1+j,cy+j,1,7-2*j,dim) end
        end
        folderIcon(dx+10,cy,dark)
        if hot and self.right then self:fileFolder(object.path);return end
      elseif samples then
        if sampleStar(self,object,x+10+indent,y,rowH,dim) then return end
        if self.playingFile==object.path then rect(x+6,cy-2,2,11,color) end
      else px(index,x+16,cy,1,dim) end
      local pad=(samples and 38 or max(39,23+px_w(index,1)))+(indent or 0)
      if samples then
        local room=right-x-pad-(object.dir and max(24,15+px_w(value,1)) or 57)
        self:text(fileLabel(self,label,room),x+pad,cy,room,object.dir and (dark and YELLOW or PLUM) or ink)
        if hot and self.right and not object.dir and self.fileDeep then self:revealSample(object);return end
      else self:text(label,x+pad,cy,right-x-pad-73,ink) end
      if k==2 and library then
        if self:key(right-58,cy-6,50,19,"+ ADD",hot and "mint" or "light","ADD TO CURRENT TRACK",not tr or (r.GetPlayState()&4)~=0)==1 then
          self:insertFromLibrary(tr,object)
        elseif hot and self.left and self.x<right-58 then
          self:beginDrop("ADD FX",nil,object,label)
        elseif hot and self.right and self.x<right-58 and not self.cargo then
          self:fxStar(object);self:filterFX(self.fxQuery);self.offsets[2]=at;return
        end
      else px_r(value,right-10,cy,1,(k==2 or samples and not object.dir) and color or dim) end
      if hot and self.left and self:same() and not (k==2 and library) then
        if k==2 and wide then self:beginDrop("COPY FX",tr,real,label)
        elseif k==2 then self:fx(tr,real,"show")
        elseif k==3 and files then
          if object.dir then self:toggleFolder(object,i+1);return end
          self:beginDrop("SAMPLE",nil,object,label)
        elseif k==1 and wide and self.x<x+pad then self:beginDrop("SEND",object,nil,label)
        elseif k==3 then
          if not self.lock and self:validTrack(object) then self:jumpTrack(tostring(floor(get_tr_num(object,"IP_TRACKNUMBER",0))))
          else self:notice("UNPIN TO SWITCH") end
        else self:chooseTrack(object,wide and self.shift) end
      end
    end
  end
  if cols==3 and not expanded then column(1,"TRACKS",count,"NO TRACKS",matches) end
  if not expanded then
    if library then column(2,"FX LIBRARY",#self.fxResults,"NO MATCHES")
    else column(2,"FX CHAIN",nf,tr and "NO FX ON TRACK" or "SELECT A TRACK") end
  end
  if files then
    column(3,"SAMPLES",#self.fileRows,self.scan and "READING FOLDER" or self.searchBusy and "SEARCHING SUBFOLDERS" or
      self.starSamples and #self.starPaths==0 and "STAR A SAMPLE TO SAVE IT" or
      self.rootClosed and not self.fileDeep and "CLICK FOLDER NAME TO EXPAND" or
      self.files and #self.files>0 and "NO MATCHES" or "NO AUDIO / CHECK FOLDER")
  else column(3,"ROUTING",ns+nr+nh,tr and "NO SENDS OR RECEIVES" or "SELECT A TRACK") end
  -- Repaint after a gesture changes an index or a tab. Do not present an
  -- intermediate blank column or process the same mouse edge twice.
  if not self.rackNext and (self.left or self.right) and self.y>=260 and self:same() then
    self.left,self.right,self.wheel=false,false,0
    self:rack(tr,now)
  end
end
function work:paint(st,tr,master,muted)
  local x,w=229,fit.meter-21
  for j,v in ipairs(pages) do
    local bx,bw=cell(x,w+3,j,6)
    local active=self.page==v
    local k=self:key(bx,172,bw,18,v,active and "rose" or "normal",hints[j])
    if clipL or clipR then if j==1 then rect(bx+bw-8,175,4,4,CORAL) end end
    if k==1 then self.page=v end
  end
  if self.page=="VU" then self:vu(x,w,st,tr,master,muted)
  elseif self.page=="LOOP" then self:loopPage(x,w,st)
  elseif self.page=="FAV" then self:favPage(x,w,tr)
  elseif self.page=="FX" then self:fxPageView(x,w,tr)
  elseif self.page=="MARK" then self:markerPage(x,w,st)
  elseif self.page=="USER" then
    for i=1,8 do
      local bx,bw=cell(x,w+3,(i-1)%4+1,4)
      local s=self.slots[i]
      local k=self:key(bx,i<=4 and 194 or 222,bw,23,self.picker==i and "..." or s.key=="" and "+ "..i or s.label,
        self.picker==i and "gold" or s.key~="" and "light" or "normal","RUN / RIGHT BIND")
      if k then self:user(i,k==2) end
    end
  end
end
end
