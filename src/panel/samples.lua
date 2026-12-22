-- The two right-hand pages share pixels, not their selection or scroll state.
do
local r=reaper
local ns="MarinePocketStage4"
local function readList(key)
  local list={}
  for s in (r.GetExtState(ns,key) or ""):gmatch("[^\t\r\n]+") do list[#list+1]=s end
  return list
end
local function storeList(key,list)
  r.SetExtState(ns,key,table.concat(list,"\t"),true)
end
local function find(list,s)
  for i,v in ipairs(list) do if v==s then return i end end
end
function work:sampleHistory()
  if self.sampleFav then return end
  self.listenDB=clamp(floor(tonumber(r.GetExtState(ns,"auditionGain")) or -18),-49,-18)
  self.listenAuto=r.GetExtState(ns,"auditionAuto")~="0"
  self.sampleSize=clamp(floor(tonumber(r.GetExtState(ns,"sampleSize")) or 2),1,4)
  self.sampleFav=readList("sampleFolders")
  self.recent=readList("sampleHistory")
  self.starPaths,self.starSet={},{}
  self.starPages=tonumber(r.GetExtState(ns,"sampleStarPages")) or 0
  for i=1,self.starPages do
    for _,path in ipairs(readList("sampleStars"..i)) do
      if not self.starSet[path] then
        self.starSet[path]=true
        self.starPaths[#self.starPaths+1]=path
      end
    end
  end
end

-- Use short independent ExtState values so a big library of long filenames
-- doesn't overflow one ini entry. Only write changed pages on an actual click.
function work:starSample(row)
  local path=row.path
  if path:find("[\t\r\n]") then return self:notice("UNSUPPORTED PATH") end
  if self.starSet[path] then
    self.starSet[path]=nil
    table.remove(self.starPaths,find(self.starPaths,path))
  else
    self.starSet[path]=true
    self.starPaths[#self.starPaths+1]=path
  end
  local pages,bytes={},0
  for _,v in ipairs(self.starPaths) do
    if #pages==0 or bytes+1+#v>1800 then pages[#pages+1]={};bytes=0 end
    local page=pages[#pages]
    page[#page+1]=v
    bytes=bytes+#v+1
  end
  for i,page in ipairs(pages) do
    local key="sampleStars"..i
    local value=table.concat(page,"\t")
    if r.GetExtState(ns,key)~=value then r.SetExtState(ns,key,value,true) end
  end
  for i=#pages+1,self.starPages do r.DeleteExtState(ns,"sampleStars"..i,true) end
  if self.starPages~=#pages then
    self.starPages=#pages
    r.SetExtState(ns,"sampleStarPages",tostring(#pages),true)
  end
  if self.starSamples then
    local offset=self.offsets[3]
    self:fileFilter(self.fileQuery,true)
    self.offsets[3]=offset
  end
  self.rackNext=nil
end

function work:favoriteSamples()
  if self.starSamples then
    local old=self.starReturn
    self.starSamples,self.starReturn=false,nil
    self.fileType,self.fileKind,self.fileCategory=old.type,old.kind,old.category
    self:metaRestore(old.meta)
    self:fileFilter(old.query)
    self.restoreOffset=old.offset
  else
    self.starReturn={type=self.fileType,kind=self.fileKind,category=self.fileCategory,
      query=self.fileQuery,offset=self.offsets[3],meta=self:metaSnapshot()}
    self.fileType,self.fileKind,self.fileCategory=nil,nil,nil
    self:resetMetaFilter()
    self.starSamples=true
    self:fileFilter("")
  end
end
function work:rememberSample(path)
  if not path or path:find("[\t\r\n]") then return end
  self:sampleHistory()
  local list=self.recent
  local i=find(list,path)
  if i==1 then return end
  if i then table.remove(list,i) end
  table.insert(list,1,path)
  if #list>16 then table.remove(list) end
  storeList("sampleHistory",list)
end
function work:sampleMenu(recent,quick)
  self:sampleHistory()
  local dir=self.directory
  local list=recent and self.recent or self.sampleFav
  local inList=find(list,dir)
  local choices={}
  if recent then
    if #list==0 then return self:notice("NO RECENT SAMPLES") end
    for i,path in ipairs(list) do
      local file=path:match("([^/\\]+)$")
      choices[i]=(file and "♪  "..file.."    " or "▸  ")..path
    end
    choices[#choices+1]="清除最近使用 / CLEAR RECENT"
  else
    choices[1]=not dir and "选择采样库目录 / OPEN" or
      inList and "取消收藏当前目录 / REMOVE FOLDER" or "收藏当前目录 / SAVE FOLDER"
    for _,path in ipairs(list) do choices[#choices+1]=path end
  end
  local i=(quick and not recent and dir) and 1 or self:menu(choices)
  if not i or i==0 then return end
  if recent and i>#list then
    self.recent={};storeList("sampleHistory",self.recent);return
  end
  if not recent and i==1 then
    if not dir then self:fileFolder();return end
    if dir:find("[\t\r\n]") then return self:notice("UNSUPPORTED PATH") end
    if inList then table.remove(list,inList);self:notice("FOLDER REMOVED")
    elseif #list>=20 then return self:notice("FAVORITES FULL")
    else table.insert(list,1,dir);self:notice("FOLDER SAVED") end
    storeList("sampleFolders",list)
    return
  end
  local path=list[recent and i or i-1]
  if not path then return end
  local root=path:match("^(.*[/\\])")
  if root then self:fileFolder(root,false,root~=path and path or nil) end
end
function work:showSamples(show)
  if self.fileOpen==show then return end
  self:cancelMix()
  self:stopSample()
  if show then
    self.sampleWide=false
    self.bookmarks.routing,self.offsets[3]=self.offsets[3],self.bookmarks.samples
    self:sampleHistory()
    self.fileRows=self.fileRows or {}
    self.fileQuery=self.fileQuery or ""
    self:restoreLibrary()
  else
    self.bookmarks.samples,self.offsets[3]=self.offsets[3],self.bookmarks.routing
  end
  self.fileOpen=show
  self.rackNext=nil
end
function work:stopSample(clear)
  if self.playingFile and r.MarineDeck_Audition then r.MarineDeck_Audition("",0,-2,0) end
  self.playingFile,self.samplePos=nil,nil
  if clear then self.sample,self.sampleRow=nil,nil end
  self.rackNext=nil
end

-- Read only the chosen file. Store a small mono amplitude envelope, never the
-- audio itself. A failed peak read must not block drag-and-drop or audition.
local function readWave(src,s)
  local duration,beats=r.GetMediaSourceLength(src)
  if beats or not duration or duration<=0 then return end
  s.duration=duration
  local channels=clamp(r.GetMediaSourceNumChannels(src),1,2)
  local n=256
  local buf=r.new_array(2*n*channels)
  local count=r.PCM_Source_GetPeaks(src,n/duration,0,channels,n,0,buf)&0xfffff
  -- With no .reapeaks cache the host can still decode a denser set of
  -- peaks directly. Bound the read and reduce to 256 columns; never request
  -- an on-disk peak build just for browsing.
  if count==0 then
    local rate=r.GetMediaSourceSampleRate(src)
    n=min(65536,max(1024,math.ceil(duration*rate/96)))
    buf=r.new_array(2*n*channels)
    count=r.PCM_Source_GetPeaks(src,n/duration,0,channels,n,0,buf)&0xfffff
  end
  if count<=0 then return end
  count=min(count,n)
  local columns=min(256,count)
  local wave={}
  for i=0,count-1 do
    local peak=0
    for ch=1,channels do
      local idx=i*channels+ch
      peak=max(peak,abs(buf[idx]),abs(buf[n*channels+idx]))
    end
    local j=1+floor(i*columns/count)
    wave[j]=max(wave[j] or 0,min(1,peak))
  end
  s.wave=wave
end
function work:readSample(row,quiet)
  if not row or row.dir then return end
  if not quiet and self.sample and self.sample.path==row.path then return self.sample end
  local src=r.PCM_Source_CreateFromFile(row.path)
  if not src then
    if not quiet then self:notice("CANNOT OPEN AUDIO") end
    return
  end
  local s={path=row.path,name=row.name}
  local ok=pcall(readWave,src,s)
  r.PCM_Source_Destroy(src)
  if not s.duration then
    if not quiet then self:notice("UNSUPPORTED AUDIO") end
    return
  end
  if not ok then s.wave=nil end
  return s
end
-- Candidate identity is shared by the browser, the basket and IN MIX. The
-- same sample may be held by different tables (a project-loaded slot keeps
-- only its saved path and thumbnail), so compare by path and object alike.
function work:sameSample(a,b)
  if not a or not b then return false end
  return a==b or (a.path~=nil and a.path==b.path)
end
function work:selectSample(row)
  if not row or row.dir then return end
  if self.sample and self.sample.path==row.path then return self.sample end
  -- Keep the previous selection when the new file cannot be opened; a
  -- failed or offline click must never clear a valid candidate.
  self:stopSample()
  local s=self:readSample(row)
  if not s then return end
  self.sample,self.sampleRow=s,row
  self:rememberSample(s.path)
  if not s.wave then self:notice("NO WAVEFORM") end
  return s
end
-- Only this preview has a gain control. Never change track or device levels.
function work:setListen(db,automatic)
  db=clamp(floor(db+.5),-49,-12)
  if self.listenDB==db and self.listenAuto==automatic then return end
  self.listenDB,self.listenAuto=db,automatic
  if self.playingFile and r.MarineDeck_Audition then
    r.MarineDeck_Audition("",db,-3,automatic and 1 or 0)
  end
  self.saveListen=r.time_precise()+.35
  self.rackNext=nil
end
function work:saveListenSettings()
  if not self.saveListen then return end
  self.saveListen=nil
  r.SetExtState(ns,"auditionGain",tostring(min(self.listenDB,-18)),true)
  r.SetExtState(ns,"auditionAuto",self.listenAuto and "1" or "0",true)
end
function work:listen(row,ratio)
  if self.compare then return self:auditionMix(row) end
  local active=self.playingFile==row.path
  if active and not ratio then self:stopSample();return end
  if not self:same() or (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  local s=self:selectSample(row)
  if not s then return end
  if not r.MarineDeck_Audition then return self:notice("RESTART WITH NEW DECK") end
  if self.listenDB<=-49 then return self:notice("PREVIEW MUTED") end
  local ms=floor((ratio or 0)*max(0,s.duration*1000-1))
  local pos=r.MarineDeck_Audition(active and "" or s.path,self.listenDB,ms,self.listenAuto and 1 or 0)
  if pos<0 then self:stopSample();return self:notice("PREVIEW FAILED") end
  self.playingFile,self.samplePos=s.path,pos
  self.sampleChanged=r.time_precise()
end
function work:sampleTick(now,visible)
  if self.compare then
    if not visible or not self.sampleWide or fit.rackH<188 then self:cancelMix()
    else self:checkMix() end
  end
  if self.saveListen and now>=self.saveListen then self:saveListenSettings() end
  if not self.playingFile then return end
  if not visible or not self.sample or (r.GetPlayState()&4)~=0 then self:stopSample();return end
  local ms=r.MarineDeck_Audition("",0,-1,0)
  if ms<0 or ms>=self.sample.duration*1000 or (ms==self.samplePos and now-self.sampleChanged>1) then
    self:stopSample();return
  end
  if self.samplePos~=ms then self.sampleChanged=now;self.samplePos=ms;self.rackNext=nil end
end
end
