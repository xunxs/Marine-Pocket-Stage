-- Browse open branches one level at a time. Deep search (text, filters,
-- metadata) runs against one incremental, cached index per library root.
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

-- ---------------------------------------------------------------------------
-- D01 incremental sample index (one versioned cache per library root)
-- ---------------------------------------------------------------------------
local INDEX_BUDGET=0.0065         -- seconds of index/query work per frame
local INDEX_EMIT=6000             -- row views materialised per frame at most
local INDEX_EVENT_SECONDS=4       -- how long a rebuild/refresh badge stays up

local function indexCacheDir()
  if not r.GetResourcePath then return nil end
  local res=r.GetResourcePath()
  if type(res)~="string" or res=="" then return nil end
  return (res:gsub("[/\\]+$","")).."/Scripts/MarineVSTAGE/"
end

-- Result rows are light views over the index snapshot: only the fields the
-- browser reads are computed, and paths are built once when a row is shown.
local function rowMetatable(root,sep,snap)
  return {__index=function(row,k)
    local i=rawget(row,"_i")
    if not i then return nil end
    if k=="root" then return root
    elseif k=="name" then return snap.name[i]
    elseif k=="rel" then return snap.rel[i]
    elseif k=="type" then return snap.type[i]
    elseif k=="dir" then return snap.type[i]=="DIR"
    elseif k=="category" then return snap.cat[i]
    elseif k=="kind" then return snap.kind[i]
    elseif k=="search" then return snap.search[i]
    elseif k=="bpm" then return snap.bpm[i]
    elseif k=="key" then return snap.key[i]
    elseif k=="bars" then return snap.bars[i]
    elseif k=="conf" then return snap.conf[i]
    elseif k=="src" then return snap.src[i]
    elseif k=="index" then return i
    elseif k=="path" then
      local p=root..(snap.rel[i] or "")..snap.name[i]
      if snap.type[i]=="DIR" then p=p..sep end
      rawset(row,"path",p)
      return p
    end
  end}
end

local function resultView(root,sep,snap)
  local mt=rowMetatable(root,sep,snap)
  local cache=setmetatable({},{__mode="v"})
  return function(ri)
    local row=cache[ri]
    if not row then
      row=setmetatable({_i=ri},mt)
      cache[ri]=row
    end
    return row
  end
end

-- Called by the index when a brand-new file needs automatic tags. Parses via
-- the L01 module without filling metaCache for the whole library.
function work:sampleIndexMeta(name,dir,rel)
  if type(self.metaIndexMeta)~="function" then return nil end
  local ok,m=pcall(self.metaIndexMeta,self,dir..name)
  if ok and type(m)=="table" then return m end
end

function work:sampleIndexReset(root,reuse)
  local old=self.sampleIdx
  if old then
    self:sampleIndexDropResult()
    -- No suspended file handles. Keep a complete in-memory snapshot, but
    -- discard a partial build/load so a later visit can start it cleanly.
    if old.idx.build or old.idx.loadOp then
      local v=self:libraryFor(old.root)
      if v and v.index==old then v.index=nil end
    end
    old.idx:cancel()
  end
  self.sampleIdx=nil
  self.searchBusy=false
  local mod=self.sampleIndex
  if not root or root=="" or type(mod)~="table" or type(mod.new)~="function" then return nil end
  local library=self:libraryFor(root)
  if library and library.path~=root then library=nil end
  if library and reuse and library.index then
    self.sampleIdx=library.index
    return self.sampleIdx
  end
  if library and library.index then library.index.idx:cancel() end
  local st={root=root,mod=mod,phase="cold",cacheState="none",cachePath=nil}
  local idx=mod.new(root,{
    list=mod.reaperLister(r),
    clock=function() return r.time_precise() end,
    metadata=function(name,dir,rel) return self:sampleIndexMeta(name,dir,rel) end,
  })
  st.idx=idx
  local dir=indexCacheDir()
  if dir then st.cachePath=dir..mod.cacheName(root) else st.cacheState="unavailable" end
  self.sampleIdx=st
  if library then library.index=st;st.registered=true end
  if st.cachePath then
    local ok,err=idx:loadStart(st.cachePath)
    if ok then
      st.phase="loading"
      st.cacheState="loading"
      st.loadProgress=0
    elseif err=="missing" then
      st.cacheState="missing"
    else
      -- Unreadable, corrupt or older cache: rebuild in the background.
      st.cacheState="error"
      st.cacheError=err
      st.event="cache"
      st.eventUntil=r.time_precise()+INDEX_EVENT_SECONDS
      st.rebuilt=true
      st.phase="scanning"
      self:notice("INDEX CACHE REBUILT")
      idx:start()
    end
  end
  return st
end

function work:sampleIndexClose()
  for _,v in ipairs(self.libraries or {}) do
    if v.index and v.index~=self.sampleIdx then v.index.idx:cancel() end
  end
  local st=self.sampleIdx
  if st and st.idx then pcall(st.idx.cancel,st.idx) end
  self.searchBusy=false
end

function work:sampleIndexDropResult()
  local st=self.sampleIdx
  if not st then return end
  local r0=st.result
  if r0 and r0.q and r0.q.state=="scanning" and st.idx.cancelQuery then
    pcall(st.idx.cancelQuery,st.idx,r0.q)
  end
  st.result=nil
  st.settle=false
  st.pending=false
end

function work:sampleIndexStop()
  self.allSearch=nil
  local st=self.sampleIdx
  self.searchBusy=false
  if not st then return end
  self:sampleIndexDropResult()
  st.pending=false
end

-- One engine-only snapshot view per query result; old snapshots stay valid
-- while a refresh is building a new generation.
function work:sampleIndexRunQuery()
  local st=self.sampleIdx
  if not st then return end
  local idx=st.idx
  if not idx.rows then return end
  st.pending=false
  local metaOn=(type(self.metaFilterActive)=="function") and self:metaFilterActive() or false
  local prefix=""
  local root=idx.root
  if self.directory and self.directory~=root and #self.directory>#root and self.directory:sub(1,#root)==root then
    prefix=self.directory:sub(#root+1)
  end
  local filter={text=self.fileQuery or "",type=self.fileType,category=self.fileCategory,kind=self.fileKind}
  local q=idx:query(filter)
  local snap=idx.rows
  local rows=self.allSearch and self.fileRows or {}
  local res={base=self.allSearch and self.allSearch.offset or 0,q=q,gen=idx.generation,snap=snap,meta=metaOn and true or false,prefix=prefix,
             rows=rows,emitted=0,candPos=0,qdone=q.complete==true,candTotal=q.hits or 0,
             complete=false,view=resultView(root,idx.sep,snap)}
  st.result=res
  st.settle=false
  self.fileRows=rows
  self.searchBusy=true
end

function work:sampleIndexBegin()
  local st=self.sampleIdx
  if not st or st.root~=self.libraryRoot then
    st=self:sampleIndexReset(self.libraryRoot)
    if not st then return end
  end
  local idx=st.idx
  st.settle=false
  self:sampleIndexDropResult()
  if idx.rows and not idx.build and not idx.loadOp then
    st.phase="ready"
    self:sampleIndexRunQuery()
    return
  end
  st.pending=true
  self.searchBusy=true
  if st.phase=="cold" and not idx.build and not idx.loadOp then
    st.phase="scanning"
    idx:start()
  end
end

function work:sampleIndexRequestRefresh()
  local st=self.sampleIdx
  if not st then return end
  local idx=st.idx
  self:sampleIndexDropResult()
  if idx.loadOp then idx:cancel() end
  if st.cacheState=="loading" then st.cacheState="missing" end
  if idx.rows then
    idx:refresh()
    st.phase="refreshing"
  else
    idx:start()
    st.phase="scanning"
  end
  st.refreshRequested=true
  st.pending=false
  if self.fileDeep and not self.starSamples then
    st.pending=true
    self.searchBusy=true
  end
end

function work:sampleIndexProjectChanged()
  local st=self.sampleIdx
  if not st then return end
  local idx=st.idx
  if idx.rows and not idx.build and not idx.loadOp and not idx.saveOp and not idx.verifyOp and not idx.stale then
    pcall(idx.verify,idx)
  end
end

function work:sampleIndexReady(st,how)
  local idx=st.idx
  st.phase="ready"
  st.progress=1
  st.limited=idx.limited==true
  st.reason=idx.limitReason
  st.scanMs=idx.scanMs
  st.gen=idx.generation
  local now=r.time_precise()
  if how=="loaded" then
    st.cacheState="loaded"
    st.loadedFromCache=true
    st.event="loaded"
    -- Check the restored rows against the disk in the background so added,
    -- removed or renamed files become visible instead of silently stale.
    if not idx.verifyOp then pcall(idx.verify,idx) end
  else
    local wasRefresh=st.refreshRequested
    local keepCache=st.rebuilt==true and st.event=="cache"
    st.refreshRequested=false
    st.loadedFromCache=false
    if wasRefresh then
      st.event="refresh"
      st.eventUntil=now+INDEX_EVENT_SECONDS
      st.lastDiff=idx.lastDiff
      local d=st.lastDiff
      if d then
        local changed=(d.added or 0)+(d.removed or 0)+(d.renamed or 0)+(d.moved or 0)+(d.dirsAdded or 0)+(d.dirsRemoved or 0)
        if changed>0 then
          self:notice(string.format("INDEX +%d -%d R%d M%d",d.added or 0,d.removed or 0,d.renamed or 0,d.moved or 0))
        else
          self:notice("INDEX UP TO DATE")
        end
      end
    else
      st.event=keepCache and "cache" or "scan"
      st.eventUntil=now+INDEX_EVENT_SECONDS
      st.lastDiff=nil
    end
    if st.cachePath and st.cacheState~="unavailable" then
      -- Also replaces a corrupt/old cache file once the rebuild finished.
      local ok,err=idx:saveStart(st.cachePath)
      if ok then
        st.cacheState="saving"
        st.saveProgress=0
      else
        st.cacheState="unavailable"
        st.cacheError=err
      end
    end
    if st.limited then
      self:notice("INDEX LIMIT / "..string.upper(tostring(st.reason or "ROWS")))
    end
  end
  if self.fileDeep and not self.starSamples and (not self.libraryHome or self.allSearch) then self:sampleIndexRunQuery() end
end

function work:sampleIndexCacheFailed(st,code)
  st.cacheState="error"
  st.cacheError=code
  st.loadedFromCache=false
  st.event="cache"
  st.eventUntil=r.time_precise()+INDEX_EVENT_SECONDS
  st.rebuilt=true
  self:notice("INDEX CACHE REBUILT")
  st.phase="scanning"
  st.pending=false
  st.idx:start()
  if self.fileDeep and not self.starSamples then
    st.pending=true
    self.searchBusy=true
  end
end

function work:sampleIndexFinish(st,res)
  if res.complete then return end
  res.complete=true
  st.settle=true
end

-- Advance the index state machine and the active query within one frame
-- budget. Runs from the main loop so a hidden SAMPLES page still finishes,
-- and the work pauses while the deck itself is hidden.
function work:sampleIndexTick(now)
  local job=self.allSearch
  if job and not job.current then self:libraryAdvance();return end
  if not job and self.libraryProbe then self:libraryAdvance() end
  local st=self.sampleIdx
  if not st then return end
  local idx=st.idx
  local clock=r.time_precise
  now=now or clock()
  if st.settle and not (job and (idx.saveOp or idx.verifyOp)) then
    st.settle=false
    if st.result and st.result.complete then
      if job then
        self:sampleIndexDropResult()
        job.current=nil
        self.rackNext=nil
      else self.searchBusy=false end
    end
  end
  local deadline=now+INDEX_BUDGET
  local function left()
    local t=clock()
    if t>=deadline then return 0 end
    return (deadline-t)*1000
  end
  -- 1. Index loading, building, verifying or saving (small slices).
  if idx.loadOp then
    local status,val=idx:loadProgress(now,min(3,max(0.2,left())))
    if status=="loading" then st.loadProgress=val
    elseif status=="done" then st.loadProgress=1; self:sampleIndexReady(st,"loaded")
    elseif status=="error" then self:sampleIndexCacheFailed(st,val) end
  elseif idx.build then
    local status,prog=idx:step(now,min(4.5,max(0.3,left())))
    if status=="scanning" then st.progress=prog or 0
    elseif status=="done" or status=="limited" then self:sampleIndexReady(st,"scan") end
  elseif idx.verifyOp then
    local status=idx:stepVerify(now,min(2.5,max(0.2,left())))
    if status=="stale" then
      st.event="stale"
      st.eventUntil=clock()+INDEX_EVENT_SECONDS
      self:notice("INDEX STALE / REFRESH")
    end
  elseif idx.saveOp then
    local status,prog,err=idx:saveProgress(now,min(2,max(0.2,left())))
    if status=="writing" then st.saveProgress=prog
    elseif status=="done" then st.cacheState="saved"; st.saveProgress=1; st.cacheError=nil
    elseif status=="error" then st.cacheState="error"; st.cacheError=err end
  end
  -- 2. Active query. Results are appended in index display order, so partial
  -- hits are always a prefix and late generation changes restart the query.
  local res=st.result
  if res and (res.gen~=idx.generation or res.q.stale) then
    if self.fileDeep and not self.starSamples and idx.rows and not idx.build and not idx.loadOp then
      self:sampleIndexRunQuery()
      res=st.result
    else
      self:sampleIndexDropResult()
      res=nil
      if not self.fileDeep or self.starSamples then self.searchBusy=false end
    end
  end
  if not res then return end
  local q=res.q
  if not res.qdone then
    local status=idx:stepQuery(q,now,min(2.5,max(0.2,left())))
    if status=="done" then res.qdone=true; res.candTotal=q.hits
    elseif status=="stale" then
      if res.gen~=idx.generation then
        if self.fileDeep and not self.starSamples and idx.rows and not idx.build and not idx.loadOp then
          self:sampleIndexRunQuery()
        end
        return
      end
    end
  end
  if not res.qdone then return end
  local rows=res.rows
  local emitDeadline=now+INDEX_BUDGET
  local function over() return clock()>=emitDeadline end
  if res.meta or res.prefix~="" then
    local cands=q.cands
    local total=res.candTotal
    local pos=res.candPos
    local limit=min(total,pos+INDEX_EMIT)
    local prefix,plen=res.prefix,#res.prefix
    local meta=res.meta
    while pos<limit do
      local ri=cands[pos+1]
      pos=pos+1
      local row=res.view(ri)
      local ok=not row.dir
      if ok and plen>0 then
        local rel=row.rel or ""
        ok=rel:sub(1,plen)==prefix
      end
      if ok and meta then ok=self:rowMatchesMeta(row) end
      if ok then rows[#rows+1]=row end
      if (pos&127)==0 and over() then break end
    end
    res.candPos=pos
    if pos>=total then self:sampleIndexFinish(st,res) end
  else
    local cands=q.cands
    local total=res.candTotal
    local emitted=res.emitted
    local limit=min(total,emitted+INDEX_EMIT)
    while emitted<limit do
      emitted=emitted+1
      rows[res.base+emitted]=res.view(cands[emitted])
      if (emitted&255)==0 and over() then break end
    end
    res.emitted=emitted
    if emitted>=total then self:sampleIndexFinish(st,res) end
  end
end

-- Short persistent status for the sample header and empty states.
function work:sampleIndexStatus()
  local st=self.sampleIdx
  if not st then return "idle" end
  local idx=st.idx
  if idx.loadOp then return "loading" end
  if idx.build then return st.phase=="refreshing" and "refreshing" or "scanning" end
  if self.searchBusy then return "querying" end
  if idx.verifyOp then return "verifying" end
  if idx.stale then return "stale" end
  if idx.limited then return "limited:"..tostring(idx.limitReason or "?") end
  if idx.saveOp then return "saving" end
  if st.loadedFromCache then return "cached" end
  if idx.rows then return "ready" end
  return "idle"
end

function work:sampleIndexBadge(count)
  if self.libraryHome then
    if self.allSearch then return "SCAN "..min(#self.libraries,self.allSearch.next).."/"..#self.libraries end
    return nil
  end
  local st=self.sampleIdx
  if not st then return nil end
  local idx=st.idx
  if idx.loadOp then
    return string.format("LOAD %d%%",floor((st.loadProgress or 0)*100+.5))
  end
  if idx.build then
    local stats=idx:stats()
    local pct=floor((st.progress or stats.progress or 0)*100+.5)
    return (st.phase=="refreshing" and "REFRESH " or "INDEX ")..pct.."%"
  end
  if self.searchBusy and st.result then
    local res=st.result
    if not res.complete then
      if not res.qdone then
        local q=res.q
        local base=q.reused and q.baseSize or idx.n
        local pct=base>0 and floor((q.scanned or 0)/base*100+.5) or 0
        if pct>99 then pct=99 end
        return "SCAN "..pct.."%"
      elseif res.meta or res.prefix~="" then
        local pct=res.candTotal>0 and floor(res.candPos/res.candTotal*100+.5) or 0
        return string.format("FILTER %d%%",pct)
      else
        return "SCAN "..tostring(count or #self.fileRows)..(idx.limited and " LIMIT" or "")
      end
    end
  end
  if idx.verifyOp then return "CHECK..." end
  if idx.stale then
    local a=idx.staleInfo or {}
    return "STALE +"..tostring(a.added or 0).." -"..tostring(a.removed or 0)
  end
  if idx.limited then
    local n=count or #self.fileRows
    return "LIMIT "..string.upper(tostring(idx.limitReason or ""))..(n>0 and (" "..n) or "")
  end
  if st.event and st.eventUntil and r.time_precise()<=st.eventUntil then
    if st.event=="cache" then return "CACHE REBUILT" end
    if st.event=="refresh" then return "REFRESH OK" end
  end
  if idx.saveOp then
    return string.format("SAVE %d%%",floor((st.saveProgress or 0)*100+.5))
  end
  return nil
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
  if row and row.library then self:libraryPick(row);return end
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

function work:fileFilter(s,keepPlaying)
  self.fileQuery=s:match("^%s*(.-)%s*$")
  self.fileWords={}
  for word in words(self.fileQuery):gmatch("%S+") do self.fileWords[#self.fileWords+1]=word end
  local deep=self.fileQuery~="" or self.fileType or self.fileCategory or self.fileKind or self.starSamples or self:metaFilterActive()
  if deep and not self.fileDeep then self.browseAt=self.offsets[3] end
  self.fileDeep=not not deep
  self.offsets[3],self.rackNext=deep and 0 or self.browseAt or 0,nil
  self.fileFilterGen=(self.fileFilterGen or 0)+1
  self.fileRows={}
  if not deep then self:flattenLibrary() end
  self.filterCursor=1
  self.fileReveal,self.folderAnchor,self.restoreOffset=nil,nil,nil
  if self.starSamples then
    self:sampleIndexStop()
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
  elseif deep and self.libraryHome then
    self:sampleIndexStop()
    self.libraryProbe=nil
    self.allSearch,self.searchBusy={next=1,offset=0},true
  elseif deep then
    self:sampleIndexBegin()
  else
    self:sampleIndexStop()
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
  local v=self:addLibrary(path)
  if not v then return end
  if self.libraryHome then self:libraryHomeView()
  else self:libraryPick(v) end
end
function work:fileFolder(dir,refresh,reveal)
  dir=folder(dir)
  if not dir then return self:openLibrary() end
  self:stopSample(true)
  self.libraryHome,self.libraryProbe,self.allSearch=nil,nil,nil
  local oldRoot=self.libraryRoot
  local v=self:libraryFor(dir)
  if v and dir:sub(1,#v.path)==v.path then self.libraryRoot=v.path end
  if not self.libraryRoot or dir:sub(1,#self.libraryRoot)~=self.libraryRoot then
    self.libraryRoot,self.rootIndex=dir,nil
  end
  local rootChanged=oldRoot~=self.libraryRoot
  if rootChanged then
    self.metaCache={}
    self:sampleIndexReset(self.libraryRoot,true)
  end
  if refresh then
    self.rootIndex=nil
    self:sampleIndexRequestRefresh()
  end
  if not refresh then
    self.fileType,self.fileCategory,self.fileKind,self.fileQuery=nil,nil,nil,""
    self.returnSearch,self.starSamples,self.starReturn=nil,false,nil
    self:resetMetaFilter()
  end
  self.branchQueue,self.rootClosed,self.rootScroll,self.folderAnchor={},false,0,nil
  self.directory,self.files,self.fileRows,self.hasAudio=dir,{},{},false
  self.scan=readDirectory(dir,dir)
  self.scan.reveal=reveal
  self.fileReveal,self.tree,self.searchBusy,self.fileDeep=nil,nil,false,false
  if not refresh then self:sampleIndexDropResult() end
  self.browseAt,self.offsets[3],self.rackNext=0,0,nil
end
function work:restoreLibrary()
  local dir=r.GetExtState(ns,"sampleRoot")
  if self.directory then return end
  local list=self:libraryList()
  if #list>1 or list[1] and list[1].disabled then self:libraryHomeView()
  elseif list[1] then
    self:libraryPick(list[1])
    if list[1].offline then self:libraryHomeView() end
  elseif dir and dir~="" then self:fileFolder(dir) end
end
-- The full page and search field follow the selection. Only the legacy
-- three-column browser supplies a hovered row as the initial position.
function work:stepSampleDir(dir,start)
  local rows,at=self.fileRows,self.offsets[3]
  if self.cargo or not rows or #rows==0 then return end
  local rowsN=max(1,self.sampleRows or 1)
  local last=min(#rows,at+rowsN)
  local target=start or (dir<0 and last or at+1)
  for i=at+1,last do
    if self.sample and self.sample.path==rows[i].path then target=i+dir;break end
  end
  while rows[target] and rows[target].dir do target=target+dir end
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
  self:stepSampleDir(key==30064 and -1 or 1,self.offsets[3]+floor((y-self.sampleTop)/self.sampleH)+1)
  return true
end
function work:scanFiles()
  if not self.scan and (not self.branchQueue or #self.branchQueue==0) then return end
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
    else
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
    end
  end
end
function work:revealSample(row)
  local dir=row.path:match("^(.*[/\\])")
  if not dir then return end
  local old={libraryHome=self.libraryHome,directory=self.directory,files=self.files,tree=self.tree,fileRows=self.fileRows,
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
    if right and self.libraryHome then self:libraryHomeView()
    elseif right and self.directory then self:fileFolder(self.directory,true) else self:openLibrary() end
  elseif cmd=="libraries" then self:libraryHomeView()
  elseif cmd=="root" then self:fileFolder(self.libraryRoot)
  elseif cmd=="up" then
    if self.returnSearch then
      local old=self.returnSearch
      self:stopSample(true)
      self.scan,self.returnSearch,self.fileReveal=nil,nil,nil
      local prevRoot=self.libraryRoot
      self.libraryHome=old.libraryHome
      self.directory,self.tree,self.files,self.fileRows=old.directory,old.tree,old.files,old.fileRows
      self.branchQueue,self.rootClosed,self.rootScroll=old.branchQueue,old.rootClosed,old.rootScroll
      self.starSamples,self.starReturn,self.libraryRoot,self.rootIndex=old.starSamples,old.starReturn,old.libraryRoot,old.rootIndex
      self.hasAudio=#self.files>0 and not self.files[#self.files].dir
      self.fileCategory,self.fileType,self.fileKind=old.fileCategory,old.fileType,old.fileKind
      self.fileQuery,self.offsets[3],self.browseAt=old.fileQuery,old.offset,old.browseAt
      self.fileWords,self.fileDeep,self.searchBusy,self.filterCursor=old.fileWords,old.fileDeep,old.searchBusy,old.filterCursor
      self:metaRestore(old.meta)
      if self.libraryRoot~=prevRoot then
        self.metaCache={}
        self:sampleIndexReset(self.libraryRoot,true)
      end
      if old.libraryHome and old.searchBusy then self:fileFilter(old.fileQuery);self.restoreOffset=old.offset
      elseif old.starSamples then self:fileFilter(old.fileQuery);self.offsets[3]=old.offset end
    elseif self.libraryHome then self:libraryHomeView()
    elseif self.directory==self.libraryRoot then self:libraryHomeView()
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
