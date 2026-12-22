-- Browse open branches one level at a time. Only a search walks the whole
-- subtree and even then the scanner never decodes audio.
do
local r=reaper
local ns="MarinePocketStage4"
local audio={wav=true,wave=true,flac=true,aif=true,aiff=true,mp3=true,ogg=true,
             opus=true,m4a=true,wv=true,caf=true,mp2=true,w64=true}
local function folder(path)
  if not path or path=="" then return end
  local sep=path:find("\\",1,true) and "\\" or "/"
  return path:gsub("[/\\]+$","")..sep
end
local function parent(path)
  return path and path:gsub("[/\\]+$",""):match("^(.*[/\\])")
end
local function leaf(path)
  return path:match("([^/\\]+)[/\\]$") or path
end
local function natural(s)
  return s:lower():gsub("%d+",function(n) return string.rep("0",max(0,8-#n))..n end)
end
local function words(s)
  return s:lower():gsub("[_%s%-%./\\%(%)%[%],]+"," ")
end
local categories={
  {"KICK","底鼓","kick kicks kickdrum bassdrum bd"},
  {"SNARE","军鼓","snare snares clapsnare snareclap rim rimshot sd"},
  {"CLAP","拍手","clap clapshot claps handclap handclaps"},
  {"HATS","踩镲 / 镲片","hat hats hh hihats hihat chh ohh cymbal cymbals crash crashes ride rides shaker shakers"},
  {"PERC","打击乐 / 鼓组","perc percussion percs tom toms drum drums fill fills drumloop drumloops"},
  {"808","808","808 808s"},
  {"BASS","贝斯","bass basses sub subs reese growl growls wobble"},
  {"VOCAL","人声","vocal vocals vox voice voices chant chants adlib adlibs acapella"},
  {"FX","效果 / 过渡","fx sfx impact impacts riser risers sweep sweeps downlifter uplifter transition transitions whoosh noise atmosphere ambience reverse"},
  {"FOLEY","拟音 / 环境","foley field texture textures glitch glitches"},
  {"SYNTH","合成器 / 旋律","synth synths arp arps pluck plucks pad pads lead leads chord chords melody melodic keys piano brass strings guitar flute"},
  {"OTHER","未识别",""}
}
work.soundCategories=categories
local tags={}
for _,cat in ipairs(categories) do
  for word in cat[3]:gmatch("%S+") do tags[word]=cat[1] end
end
local function classify(s)
  local fallback
  for word in s:gmatch("%S+") do
    local tag=tags[word] or tags[word:gsub("%d+$","")]
    if tag=="PERC" and (word=="drum" or word=="drums") then fallback=tag
    elseif tag then return tag end
  end
  return fallback
end
local function kind(s)
  if s:find("one shot",1,true) or s:find("oneshot",1,true) then return "SHOT" end
  if s:find("loop",1,true) then return "LOOP" end
end
local function matches(work,row)
  if work.fileType and row.type~=work.fileType then return false end
  if work.fileCategory and row.category~=work.fileCategory then return false end
  if work.fileKind and row.kind~=work.fileKind then return false end
  if not work:rowMatchesMeta(row) then return false end
  for _,token in ipairs(work.fileWords) do
    if not row.search:find(token,1,true) then return false end
  end
  return true
end
local function readDirectory(path,base)
  return {dir=path,i=0,dirs=true,rows={},rel=path:sub(#base+1),base=base}
end
local function nextEntry(scan)
  if not scan.started then
    scan.started=true
    if scan.dir==scan.base then
      r.EnumerateFiles(scan.dir,-1)
      r.EnumerateSubdirectories(scan.dir,-1)
    end
    scan.prefix=words(scan.rel)
    local sub=scan.rel
    while sub and sub~="" do
      local group=words(leaf(sub))
      scan.category=scan.category or classify(group)
      scan.kind=scan.kind or kind(group)
      sub=parent(sub)
    end
  end
  local read=scan.dirs and r.EnumerateSubdirectories or r.EnumerateFiles
  local name=read(scan.dir,scan.i)
  if not name then
    if scan.dirs then scan.dirs=false;scan.i=0;return end
    table.sort(scan.rows,function(a,b)
      if a.dir~=b.dir then return a.dir end
      if a.sort==b.sort then return a.name<b.name end
      return a.sort<b.sort
    end)
    for _,row in ipairs(scan.rows) do row.sort=nil end
    return true
  end
  scan.i=scan.i+1
  -- Skip REAPER's cache folder in both the tree and the recursive index.
  -- Files called peaks.wav and similarly named sample packs stay visible.
  if name:sub(1,1)=="." or (scan.dirs and name:lower()=="peaks") then return end
  local ext=not scan.dirs and (name:match("%.([^.]+)$") or ""):lower()
  if not scan.dirs and not audio[ext] then return end
  local path=scan.dir..name
  local row={name=name,dir=scan.dirs,sort=natural(name),type=scan.dirs and "DIR" or ext:upper(),
             path=scan.dirs and path..scan.dir:sub(-1) or path,rel=scan.rel}
  if not scan.dirs then
    local s=words(name)
    row.category=classify(s) or scan.category or "OTHER"
    row.kind=kind(s) or scan.kind
    row.search=scan.prefix..s
  end
  scan.rows[#scan.rows+1]=row
end

-- Tree browsing and recursive search share the file metadata, never the
-- visible list. Otherwise an expanded folder would be indexed twice.
function work:flattenLibrary()
  local rows={}
  local function append(children,depth,parentIndex)
    for _,row in ipairs(children) do
      row.depth,row.parentIndex=depth,parentIndex
      rows[#rows+1]=row
      if row.open and row.children then append(row.children,depth+1,#rows) end
    end
  end
  if not self.rootClosed then append(self.files,0) end
  self.fileRows=rows
  self.hasAudio=false
  for _,row in ipairs(rows) do
    if not row.dir then self.hasAudio=true;break end
  end
  self.rackNext=nil
end

function work:toggleFolder(row,index)
  if self.fileDeep or self.scan then return end
  if not row then
    self.rootClosed=not self.rootClosed
    if self.rootClosed then
      self:stopSample(true)
      self.rootScroll=self.offsets[3]
    else self.offsets[3]=self.rootScroll or 0 end
  else
    row.open=not row.open
    if not row.open then
      self.offsets[3]=min(self.offsets[3],index-1)
      if self.sample and self.sample.path:sub(1,#row.path)==row.path then self:stopSample(true) end
    elseif not row.children and not row.reading then
      row.reading=true
      local scan=readDirectory(row.path,self.directory)
      scan.branch=row
      self.branchQueue[#self.branchQueue+1]=scan
    end
    self.folderAnchor=row.open and index or nil
  end
  self:flattenLibrary()
end

local function indexRows(tree,scan,depth)
  for _,row in ipairs(scan.rows) do
    if row.dir then
      if depth<16 and #tree.queue<16000 then tree.queue[#tree.queue+1]={row.path,depth+1}
      else tree.limited=true end
    else
      tree.rows[#tree.rows+1]=row
    end
  end
end
function work:fileFilter(s,keepPlaying)
  self.fileQuery=s:match("^%s*(.-)%s*$")
  self.fileWords={}
  for word in words(self.fileQuery):gmatch("%S+") do self.fileWords[#self.fileWords+1]=word end
  local deep=self.fileQuery~="" or self.fileType or self.fileCategory or self.fileKind or self.starSamples or self:metaFilterActive()
  if deep and not self.fileDeep then self.browseAt=self.offsets[3] end
  self.fileDeep=not not deep
  self.offsets[3],self.rackNext=deep and 0 or self.browseAt or 0,nil
  self.fileRows={}
  if not deep then self:flattenLibrary() end
  self.filterCursor=1
  self.fileReveal,self.folderAnchor,self.restoreOffset=nil,nil,nil
  if self.starSamples then
    for i=#self.starPaths,1,-1 do
      local path=self.starPaths[i]
      local dir,name=path:match("^(.*[/\\])([^/\\]+)$")
      if dir then
        local s=words(name)
        local rel=dir:sub(1,#self.directory)==self.directory and dir:sub(#self.directory+1) or dir
        local row={path=path,name=name,rel=rel,type=(name:match("%.([^.]+)$") or ""):upper(),
          search=words(dir)..s,category=classify(s) or classify(words(leaf(dir))) or "OTHER",
          kind=kind(s) or kind(words(dir))}
        if matches(self,row) then self.fileRows[#self.fileRows+1]=row end
      end
    end
  elseif deep and not self.tree and self.directory==self.libraryRoot then self.tree=self.rootIndex end
  if deep and not self.starSamples and not self.tree then
    self.tree={rows={},queue={},head=1}
    indexRows(self.tree,{rows=self.files},0)
    if self.directory==self.libraryRoot then self.rootIndex=self.tree end
  end
  if self.sample and not keepPlaying then
    local visible=false
    if deep and not self.starSamples then
      visible=self.sampleRow and self.sampleRow.search and matches(self,self.sampleRow)
    else
      for _,row in ipairs(self.fileRows) do if row.path==self.sample.path then visible=true;break end end
    end
    if not visible then self:stopSample(true) end
  end
  self.searchBusy=not not (deep and not self.starSamples)
end

function work:openLibrary()
  self:stopSample()
  local start=self.libraryRoot or r.GetExtState(ns,"sampleRoot") or ""
  local ok,path
  if r.GetUserFileName then
    ok,path=r.GetUserFileName(3,"MARINE  /  选择采样库文件夹 · Select sample library",start,"")
  elseif r.JS_Dialog_BrowseForFolder then
    ok,path=r.JS_Dialog_BrowseForFolder("MARINE  /  Select sample library",start)
    ok=ok==1 or ok==true
  else
    ok,path=r.GetUserInputs("MARINE  /  SAMPLES",1,"采样库目录路径,extrawidth=260,separator="..string.char(31),start)
  end
  if not ok or not path or path=="" or not self:same() then return end
  local oldRoot=self.libraryRoot
  self.libraryRoot,self.rootIndex=folder(path),nil
  if oldRoot~=self.libraryRoot then self.metaCache={} end
  r.SetExtState(ns,"sampleRoot",self.libraryRoot,true)
  self:fileFolder(self.libraryRoot)
end
function work:fileFolder(dir,refresh,reveal)
  dir=folder(dir)
  if not dir then return self:openLibrary() end
  self:stopSample(true)
  local oldRoot=self.libraryRoot
  if not self.libraryRoot or dir:sub(1,#self.libraryRoot)~=self.libraryRoot then
    self.libraryRoot,self.rootIndex=dir,nil
  end
  if oldRoot~=self.libraryRoot then self.metaCache={} end
  if refresh then self.rootIndex=nil end
  if not refresh then
    self.fileType,self.fileCategory,self.fileKind,self.fileQuery=nil,nil,nil,""
    self.returnSearch,self.starSamples,self.starReturn=nil,false,nil
    self:resetMetaFilter()
  end
  self.branchQueue,self.rootClosed,self.rootScroll,self.folderAnchor={},false,0,nil
  self.directory,self.files,self.fileRows,self.hasAudio=dir,{},{},false
  self.scan=readDirectory(dir,dir)
  self.scan.reveal=reveal
  self.fileReveal,self.tree,self.searchBusy,self.fileDeep=nil,nil,nil,false
  self.browseAt,self.offsets[3],self.rackNext=0,0,nil
end
function work:restoreLibrary()
  local dir=r.GetExtState(ns,"sampleRoot")
  if not self.directory and dir and dir~="" then self:fileFolder(dir) end
end
-- Arrow keys only belong to Samples while the pointer is over its rows.
-- Search editing uses the same stepping while the pointer sits on the field.
function work:stepSampleDir(dir)
  local rows,at=self.fileRows,self.offsets[3]
  if not rows or #rows==0 then return end
  local rowsN=max(1,self.sampleRows or 1)
  local target
  for i=at+1,min(#rows,at+rowsN) do
    if self.sample and self.sample.path==rows[i].path then target=i+dir;break end
  end
  if not target then target=at+1 end
  if rows[target] and rows[target].dir then
    while rows[target] and rows[target].dir do target=target+dir end
  end
  if self.sample and rows[target] and rows[target].path==self.sample.path then
    target=target+dir
    while rows[target] and rows[target].dir do target=target+dir end
  end
  if rows[target] then
    self.offsets[3]=clamp(at,max(0,target-rowsN),target-1)
    self:listen(rows[target],0)
    self.rackNext=nil
  end
end
function work:stepSample(key,x,y)
  if not self.fileOpen or not self.rackWide or not self.sampleLeft or self.cargo or
     x<self.sampleLeft or x>=self.sampleRight or y<self.sampleTop or
     y>=self.sampleTop+self.sampleRows*self.sampleH then return false end
  local rows,at=self.fileRows,self.offsets[3]
  local dir=key==30064 and -1 or 1
  local target=at+floor((y-self.sampleTop)/self.sampleH)+1
  for i=at+1,min(#rows,at+self.sampleRows) do
    if self.sample and self.sample.path==rows[i].path then target=i+dir;break end
  end
  while rows[target] and rows[target].dir do target=target+dir end
  if rows[target] then
    self.offsets[3]=clamp(at,max(0,target-self.sampleRows),target-1)
    self:listen(rows[target],0)
    self.rackNext=nil
  end
  return true
end
function work:scanFiles()
  if not self.scan and not self.searchBusy and (self.fileDeep or not self.branchQueue or #self.branchQueue==0) then return end
  self.rackNext=nil
  local untilTime=r.time_precise()+.0035
  for i=1,4096 do
    if i%16==0 and r.time_precise()>untilTime then return end
    local scan=self.scan
    if scan then
      if nextEntry(scan) then
        self.scan=nil
        self.files=scan.rows
        self.hasAudio=#self.files>0 and not self.files[#self.files].dir
        self:fileFilter(self.fileQuery or "")
        if #self.files>0 then self:rememberSample(scan.dir) end
        if scan.reveal then
          for j,row in ipairs(self.fileRows) do
            if row.path==scan.reveal then
              if not row.dir then self:selectSample(row) end
              self.fileReveal=j;break
            end
          end
          if not self.fileReveal then self:notice("NOT FOUND") end
        end
        if not self.searchBusy then return end
      end
    elseif not self.fileDeep then
      local pending=self.branchQueue[1]
      if not pending then return end
      local branch=pending.branch
      if not branch.open then
        branch.reading=nil
        table.remove(self.branchQueue,1)
      elseif nextEntry(pending) then
        table.remove(self.branchQueue,1)
        branch.children,branch.reading=pending.rows,nil
        self:flattenLibrary()
        if #branch.children==0 then self:notice("EMPTY FOLDER") end
      end
    else
      local tree=self.tree
      local row=tree.rows[self.filterCursor]
      if row then
        self.filterCursor=self.filterCursor+1
        if matches(self,row) then self.fileRows[#self.fileRows+1]=row end
      elseif tree.scan then
        if nextEntry(tree.scan) then
          indexRows(tree,tree.scan,tree.depth)
          tree.scan=nil
        end
      elseif tree.head<=#tree.queue and #tree.rows<150000 then
        local entry=tree.queue[tree.head]
        tree.head=tree.head+1
        tree.scan=readDirectory(entry[1],self.directory)
        tree.depth=entry[2]
      else
        self.searchBusy=false
        if tree.limited or tree.head<=#tree.queue then self:notice("LIMIT / SEARCH A SUBFOLDER") end
        return
      end
    end
  end
end
function work:revealSample(row)
  local dir=row.path:match("^(.*[/\\])")
  if not dir then return end
  local old={directory=self.directory,files=self.files,tree=self.tree,fileRows=self.fileRows,
    branchQueue=self.branchQueue,rootClosed=self.rootClosed,rootScroll=self.rootScroll,
    starSamples=self.starSamples,starReturn=self.starReturn,libraryRoot=self.libraryRoot,rootIndex=self.rootIndex,
    fileCategory=self.fileCategory,fileType=self.fileType,fileKind=self.fileKind,fileWords=self.fileWords,
    fileQuery=self.fileQuery,offset=self.offsets[3],browseAt=self.browseAt,meta=self:metaSnapshot(),
    searchBusy=self.searchBusy,filterCursor=self.filterCursor,fileDeep=self.fileDeep}
  self:fileFolder(dir,false,row.path)
  self.returnSearch=old
end
function work:fileAction(cmd,right)
  if cmd=="pick" then
    if right and self.directory then self:fileFolder(self.directory,true) else self:openLibrary() end
  elseif cmd=="root" then self:fileFolder(self.libraryRoot)
  elseif cmd=="up" then
    if self.returnSearch then
      local old=self.returnSearch
      self:stopSample(true)
      self.scan,self.returnSearch,self.fileReveal=nil,nil,nil
      local prevRoot=self.libraryRoot
      self.directory,self.tree,self.files,self.fileRows=old.directory,old.tree,old.files,old.fileRows
      self.branchQueue,self.rootClosed,self.rootScroll=old.branchQueue,old.rootClosed,old.rootScroll
      self.starSamples,self.starReturn,self.libraryRoot,self.rootIndex=old.starSamples,old.starReturn,old.libraryRoot,old.rootIndex
      self.hasAudio=#self.files>0 and not self.files[#self.files].dir
      self.fileCategory,self.fileType,self.fileKind=old.fileCategory,old.fileType,old.fileKind
      self.fileQuery,self.offsets[3],self.browseAt=old.fileQuery,old.offset,old.browseAt
      self.fileWords,self.fileDeep,self.searchBusy,self.filterCursor=old.fileWords,old.fileDeep,old.searchBusy,old.filterCursor
      self:metaRestore(old.meta)
      if self.libraryRoot~=prevRoot then self.metaCache={} end
      if old.starSamples then self:fileFilter(old.fileQuery);self.offsets[3]=old.offset end
    elseif self.directory~=self.libraryRoot then
      local dir=parent(self.directory)
      if dir then self:fileFolder(dir,false,self.directory) end
    end
  elseif cmd=="path" then
    local dirs,names={},{}
    local d=self.directory
    while d do
      table.insert(dirs,1,d)
      table.insert(names,1,d==self.libraryRoot and "ROOT   "..d or leaf(d))
      if d==self.libraryRoot then break end
      d=parent(d)
    end
    local i=self:menu(names)
    if dirs[i] and dirs[i]~=self.directory then self:fileFolder(dirs[i]) end
  elseif cmd=="find" then
    local ok,s=r.GetUserInputs("MARINE  /  SAMPLES",1,"含子目录 · 多词用空格隔开,extrawidth=240,separator="..string.char(31),self.fileQuery)
    if ok and self:same() then self:fileFilter(s) end
  elseif cmd=="clear" then
    self.fileType,self.fileCategory,self.fileKind=nil,nil,nil
    self:resetMetaFilter()
    self:fileFilter("")
  elseif cmd=="category" then
    local menu={"全部声音 / ALL"}
    for _,c in ipairs(categories) do menu[#menu+1]=c[1].."    "..c[2] end
    local i=right and 1 or self:menu(menu)
    if i>0 then self.fileCategory=i>1 and categories[i-1][1] or nil;self:fileFilter(self.fileQuery) end
  elseif cmd=="type" then
    local menu={"全部类型 / ANY","循环 / LOOP","单次 / ONE SHOT","WAV","FLAC","AIF","AIFF","MP3","OGG","M4A",
                "OPUS","WV","CAF","MP2","W64","WAVE"}
    local i=right and 1 or self:menu(menu)
    if i>0 then
      self.fileKind=i==2 and "LOOP" or i==3 and "SHOT" or nil
      self.fileType=i>3 and menu[i] or nil
      self:fileFilter(self.fileQuery)
    end
  end
  self.rackNext=nil
end
end
