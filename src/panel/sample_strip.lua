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
  local badge=self.sampleIndexBadge and self:sampleIndexBadge(#self.fileRows)
  if badge then range=badge elseif self.searchBusy then range="SCAN "..#self.fileRows end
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
  local duration=not self.compare and self:sampleEffectiveDuration(s,self.sampleRow or {path=s.path,name=s.name}) or s.duration
  local time=string.format("%.2f S",duration)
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
