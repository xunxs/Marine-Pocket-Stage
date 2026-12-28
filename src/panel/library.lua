-- Browse open branches one level at a time. Deep search (text, filters,
-- metadata) runs against one incremental, cached index per library root.
do
local r=reaper
local ns="MarinePocketStage4"
local sampleIndex=work.sampleIndex
local audio,categories=sampleIndex.audio,sampleIndex.categories
local natural,words,classify,kind=sampleIndex.natural,sampleIndex.words,sampleIndex.classify,sampleIndex.kind
work.soundCategories=categories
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
local function matches(work,row)
  if work.fileType and row.type~=work.fileType then return false end
  if work.fileCategory and row.category~=work.fileCategory then return false end
  if work.fileKind and row.kind~=work.fileKind then return false end
  if not work:rowMatchesMeta(row,work.projBpm) then return false end
  for _,token in ipairs(work.fileWords) do
    if not row.search:find(token,1,true) then return false end
  end
  return true
end
local readName=sampleIndex.reaperReader(r)
local indexDirectory
local readIndex=sampleIndex.reaperReader(r,function(path) indexDirectory=path end)
local function readDirectory(path,base,root)
  return {dir=path,i=0,dirs=true,rows={},rel=path:sub(#base+1),base=base,root=root or base}
end

-- Browsing a flat directory only needs filenames and sort keys up front.
-- Share folder context without retaining the scan or its other file rows.
local function browseFiles(dir,rel,scope)
  -- Display indentation is relative to the open folder. Search and
  -- audition use the same library-relative tokens as the index.
  local prefix=words(scope)
  local category,groupKind=sampleIndex.folderTags(scope)
  local mt={browse=true}
  function mt.__index(row,key)
    if key=="dir" then return false end
    if key=="type" then return row.name:match("%.([^.]+)$"):upper() end
    if key=="rel" then return rel end
    if key=="depth" then return mt.depth or 0 end
    if key=="parentIndex" then return mt.parentIndex end
    if key=="path" then
      row.path=dir..row.name
      return row.path
    end
    if key=="category" or key=="kind" or key=="search" then
      if not rawget(row,"search") then
        local s=words(row.name)
        row.category=classify(s) or category or "OTHER"
        row.kind=kind(s) or groupKind
        row.search=prefix..s
      end
      return rawget(row,key)
    end
  end
  return mt
end

-- Sort small blocks, then merge pairs across frames. The tree sees only
-- the finished array. No yield inside table.sort or any host API call.
local SORT_BLOCK=256
local LARGE_FOLDER=4096

-- A large, sorted folder can finish behind a search. Retain names until
-- they are actually shown. Cache the row in its own slot so anchors and
-- selections keep their identity across collapse/reopen.
local function folderRows(rows,mt)
  return setmetatable({},{
    __len=function() return #rows end,
    __pairs=ipairs,
    __index=function(_,i)
      local row=rows[i]
      if type(row)=="string" then
        row=setmetatable({name=row},mt)
        rows[i]=row
      end
      return row
    end,
  })
end
local function sortDirectory(scan)
  local rows,n=scan.rows,#scan.rows
  local keys=scan.keys
  local function before(a,b)
    local ad=type(a)=="table"
    if ad~=(type(b)=="table") then return ad end
    if ad then
      if a.sort==b.sort then return a.name<b.name end
      return a.sort<b.sort
    end
    local sa,sb=keys[a],keys[b]
    if sa==sb then return a<b end
    return sa<sb
  end
  if n<=SORT_BLOCK then
    table.sort(rows,before)
  else
    local block={}
    for a=1,n,SORT_BLOCK do
      local b=min(a+SORT_BLOCK-1,n)
      if b-a+1<SORT_BLOCK then block={} end
      table.move(rows,a,b,1,block)
      table.sort(block,before)
      table.move(block,1,b-a+1,a,rows)
      coroutine.yield()
    end
    local dst,width={},SORT_BLOCK
    while width<n do
      for a=1,n,width*2 do
        local mid,last=min(a+width-1,n),min(a+width*2-1,n)
        local i,j=a,mid+1
        for k=a,last do
          if i<=mid and (j>last or before(rows[i],rows[j])) then
            dst[k]=rows[i];i=i+1
          else
            dst[k]=rows[j];j=j+1
          end
          if k%SORT_BLOCK==0 then coroutine.yield() end
        end
      end
      rows,dst,width=dst,rows,width*2
    end
  end
  local reveal=scan.reveal and scan.reveal:gsub("[/\\]+$",""):match("([^/\\]+)$")
  -- Match flattenLibrary's threshold on the file run, not on the whole
  -- directory. A leading subfolder must not make table.move create rows.
  local compact=n>=LARGE_FOLDER and type(rows[n-LARGE_FOLDER+1])=="string"
  scan.keys,keys=nil,nil
  for i,row in ipairs(rows) do
    if type(row)=="string" then
      if row==reveal and scan.dir..row==scan.reveal then scan.revealIndex=i end
      if not compact then rows[i]=setmetatable({name=row},scan.fileMT) end
    else
      row.sort=nil
      if row.name==reveal and scan.reveal==row.path then scan.revealIndex=i end
    end
    if n>SORT_BLOCK and i%SORT_BLOCK==0 then coroutine.yield() end
  end
  scan.rows,scan.sorting=compact and folderRows(rows,scan.fileMT) or rows,nil
  return true
end
-- nil continues this slice, false yields until the next frame, true commits.
local function nextEntry(scan,deadline)
  if scan.sorting then return scan.sorting(scan) end
  if not scan.started then
    scan.started=true
    if scan.dir==scan.base then
      r.EnumerateFiles(scan.dir,-1)
      r.EnumerateSubdirectories(scan.dir,-1)
    end
    scan.fileMT=browseFiles(scan.dir,scan.rel,scan.dir:sub(#scan.root+1))
    if r.time_precise()>=deadline then return false end
  end
  local name,waiting=readName(scan.dir,scan.dirs,scan.i,scan,deadline)
  if waiting then return false end
  if not name then
    if scan.dirs then scan.dirs=false;scan.i=0;return end
    if #scan.rows<=SORT_BLOCK then return sortDirectory(scan) end
    scan.sorting=coroutine.wrap(sortDirectory)
    return scan.sorting(scan)
  end
  scan.i=scan.i+1
  -- Skip REAPER's cache folder in both the tree and the recursive index.
  -- Files called peaks.wav and similarly named sample packs stay visible.
  if name:sub(1,1)=="." or (scan.dirs and name:lower()=="peaks") then return end
  local ext=not scan.dirs and (name:match("%.([^.]+)$") or ""):lower()
  if not scan.dirs and not audio[ext] then return end
  local row
  if scan.dirs then
    row={name=name,dir=true,sort=natural(name),type="DIR",rel=scan.rel,
         path=scan.dir..name..scan.dir:sub(-1)}
  else
    -- No per-file table while collecting a directory in the background.
    scan.keys=scan.keys or {}
    scan.keys[name]=natural(name)
    row=name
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

-- Reuse row views while typing or toggling filters in the same library.
-- The cap holds at most 32k references for the active root. Replace a
-- collision rather than changing a row that might still be playing.
local VIEW_SLOTS=32768
local function indexRow(views,ri,slot)
  slot=slot or (ri-1)%VIEW_SLOTS+1
  local row=views[slot]
  if not row or row._i~=ri then
    row=setmetatable({_i=ri},views.mt)
    views[slot]=row
  end
  return row
end

-- A broad single-library search already has an ordered array of row IDs.
-- Keep only that snapshot and the visible prefix. A row is created when
-- the browser, keyboard or preview actually reads it. DIR/BACK can retain
-- this list after the engine has moved on to a different query or refresh.
local function resultView(rows,views,ids)
  -- A retained DIR/BACK list must not pin the entire shared view cache.
  -- Use display positions so even sparsely spaced matching IDs stay local.
  local window={mt=views.mt}
  local view={count=0,__pairs=ipairs}
  function view.__len() return view.count end
  function view.__index(_,i)
    if type(i)=="number" and i>=1 and i<=view.count then
      local ri=ids[i]
      if ri then return indexRow(window,ri,(i-1)%512+1) end
    end
  end
  setmetatable(rows,view)
  return view
end

-- Indexed tags use the relative folder, never the name of the library root.
-- Keep the full inspector and its per-path cache for files the user opens.
function work:sampleIndexMeta(name,dir,rel,folderCache)
  if not self.sampleMetadata then return end
  if not self.indexParser then
    self.indexParser,self.indexTags=self.sampleMetadata.indexParser(),{}
  end
  self.metaBuilds=(self.metaBuilds or 0)+1
  local ok,m=pcall(self.indexParser,name,rel,self.indexTags,folderCache)
  if ok then return m end
end

local function startIndexSave(st)
  local ok,err=st.idx:saveStart(st.cachePath)
  if ok then
    st.cacheState="saving"
    st.saveProgress=0
  else
    st.cacheState="error"
    st.cacheError=err
  end
end

local function releaseIndex(self,st)
  -- Release all cursors and temporary files. A registered library can
  -- keep its committed rows and restart just the interrupted task.
  local idx=st.idx
  if st.registered and idx.rows then
    if idx.build then st.onReturn="refresh"
    elseif idx.verifyOp then st.onReturn="verify"
    elseif idx.saveOp then st.onReturn,st.cacheState="save","pending" end
  elseif idx.build or idx.loadOp then
    local v=self:libraryFor(st.root)
    if v and v.index==st then v.index=nil end
  end
  idx:cancel()
end

function work:sampleIndexReset(root,reuse)
  local old=self.sampleIdx
  if old then
    self:sampleIndexDropResult()
    old.views=nil
    if not (reuse and self.allSearch and self.allSearch.resume==old) then releaseIndex(self,old) end
  end
  self.sampleIdx=nil
  self.searchBusy=false
  local mod=self.sampleIndex
  if not root or root=="" or type(mod)~="table" or type(mod.new)~="function" then return nil end
  local library=self:libraryFor(root)
  if library and library.path~=root then library=nil end
  if library and reuse and library.index then
    local st=library.index
    self.sampleIdx=st
    local task=st.onReturn
    st.onReturn=nil
    if task=="refresh" then st.idx:refresh()
    elseif task=="verify" then st.idx:verify()
    elseif task=="save" then startIndexSave(st) end
    return st
  end
  if library and library.index then library.index.idx:cancel() end
  local st={root=root,mod=mod,phase="cold",cacheState="none",cachePath=nil}
  local idx=mod.new(root,{
    read=readIndex,
    clock=function() return r.time_precise() end,
    metadata=function(name,dir,rel,cache) return self:sampleIndexMeta(name,dir,rel,cache) end,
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
  local resume=self.allSearch and self.allSearch.resume
  if resume and resume~=self.sampleIdx then releaseIndex(self,resume) end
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
  local views=st.views
  if not views or views.snap~=snap then
    views={mt=rowMetatable(root,idx.sep,snap),snap=snap}
    st.views=views
  end
  local rows=self.allSearch and self.fileRows or {}
  local res={base=self.allSearch and self.allSearch.offset or 0,q=q,gen=idx.generation,snap=snap,meta=metaOn and true or false,prefix=prefix,
             rows=rows,emitted=0,candPos=0,qdone=q.complete==true,candTotal=q.hits or 0,
             complete=false,probe=metaOn and setmetatable({},views.mt) or nil,
             tempo=self.projBpm}
  st.result=res
  st.settle=false
  self.fileRows=rows
  self.searchBusy=true
end

function work:sampleIndexBegin()
  local st=self.sampleIdx
  if not st or st.root~=self.libraryRoot then
    st=self:sampleIndexReset(self.libraryRoot,true)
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
  if self.returnSearch then
    self.returnSearch.dirty=true
    -- BACK reruns a dirty search. Retaining its rows would pin the
    -- previous index through the row metatable even after a refresh.
    if self.returnSearch.fileDeep then self.returnSearch.fileRows=nil end
  end
  local idx=st.idx
  self:sampleIndexDropResult()
  st.views=nil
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
  if st.views and st.views.snap~=idx.rows then st.views=nil end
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
    if idx.stale then
      self:notice("INDEX STALE / REFRESH")
    elseif wasRefresh and st.cachePath and idx:cacheCurrent(st.cachePath) then
      st.cacheState,st.saveProgress,st.cacheError="saved",1,nil
    elseif st.cachePath then
      -- Also replaces a corrupt/old cache file once the rebuild finished.
      startIndexSave(st)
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
  indexDirectory=nil
  local job=self.allSearch
  if job and not job.current then self:libraryAdvance();return end
  if not job and self.libraryProbe then self:libraryAdvance() end
  local st=self.sampleIdx
  if not st then return end
  local idx=st.idx
  local clock=r.time_precise
  now=now or clock()
  -- A just-opened root and its recursive index share the host's last
  -- listing. Give the browser one chance to open it before descending.
  -- The index must progress on the next tick even if no draw took place.
  if idx.build and self.fileDeep and self.fileOpen and self.scan and
      not self.scan.started and not self.scan.yielded then
    self.scan.yielded=true
    return
  end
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
  local background=idx.loadOp or idx.build or idx.verifyOp or idx.saveOp
  if not background and not st.result then return end
  local deadline=now+INDEX_BUDGET
  -- Leave room for the first results of a new edit. Keep the background
  -- task moving even when a key is held or the query changes every tick.
  local first=st.result and not st.result.complete and not st.result.qdone and st.result.q.scanned==0
  -- The loop may have spent part of this frame handling an input event.
  -- Give the engine the remaining time measured from the actual slice start.
  local started=background and clock() or now
  local remaining=(deadline-started)*1000
  -- 1. Index loading, building, verifying or saving (small slices).
  if idx.loadOp then
    local status,val=idx:loadProgress(started,min(3,max(0.2,remaining)))
    if status=="loading" then st.loadProgress=val
    elseif status=="done" then st.loadProgress=1; self:sampleIndexReady(st,"loaded")
    elseif status=="error" then self:sampleIndexCacheFailed(st,val) end
  elseif idx.build then
    local status,prog=idx:step(started,min(4.5,max(0.3,remaining)))
    if status=="scanning" then st.progress=prog or 0
    elseif status=="done" or status=="limited" then self:sampleIndexReady(st,"scan") end
  elseif idx.verifyOp then
    local status=idx:stepVerify(started,min(first and 0.5 or 2.5,max(0.2,remaining)))
    if status=="stale" then
      st.event="stale"
      st.eventUntil=clock()+INDEX_EVENT_SECONDS
      self:notice("INDEX STALE / REFRESH")
    end
  elseif idx.saveOp then
    local status,prog,err=idx:saveProgress(started,min(first and 0.5 or 2,max(0.2,remaining)))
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
  if not res or res.complete then return end
  -- Allow a long host read to finish without adding a query and row emission
  -- to the same frame. A foreground-only query must still make progress.
  local queryStart=clock()
  if queryStart>=deadline and background then return end
  local q=res.q
  if not res.qdone then
    local status=idx:stepQuery(q,queryStart,min(first and 4.5 or 2.5,max(0.2,(deadline-queryStart)*1000)))
    if status=="done" then res.qdone=true; res.candTotal=q.hits
    elseif status=="stale" then
      if res.gen~=idx.generation then
        if self.fileDeep and not self.starSamples and idx.rows and not idx.build and not idx.loadOp then
          self:sampleIndexRunQuery()
        end
        return
      end
    end
    -- A fresh, unscoped search appends ordered IDs. We can display its
    -- first full block while later matches are still being scanned.
    if status=="scanning" and not res.view and q.hits>INDEX_EMIT and not q.reused
        and not self.allSearch and not res.meta and res.prefix=="" then
      res.view=resultView(res.rows,st.views,q.cands)
      res.view.count,res.emitted=INDEX_EMIT,INDEX_EMIT
    end
    if clock()>=deadline then return end
  end
  if not res.qdone then return end
  local rows=res.rows
  local views=st.views
  if res.meta or res.prefix~="" then
    local cands=q.cands
    local total=res.candTotal
    local pos=res.candPos
    local limit=min(total,pos+INDEX_EMIT)
    local prefix,plen=res.prefix,#res.prefix
    local probe=res.probe
    -- Scope and metadata can reject arbitrary IDs. Build a compact list
    -- of accepted IDs without changing the engine's reusable candidates.
    if not self.allSearch and total>INDEX_EMIT and not res.view then
      res.filtered={}
      res.view=resultView(rows,views,res.filtered)
    end
    local accepted=res.filtered
    while pos<limit do
      local ri=cands[pos+1]
      pos=pos+1
      if res.snap.type[ri]~="DIR" and (plen==0 or res.snap.rel[ri]:sub(1,plen)==prefix) then
        -- A rejected BPM/key candidate needs no persistent row or path.
        if probe then probe._i,probe.path=ri,nil end
        if not probe or self:rowMatchesMeta(probe,res.tempo) then
          if accepted then accepted[#accepted+1]=ri
          else rows[#rows+1]=indexRow(views,ri) end
        end
      end
      if (pos&63)==0 and clock()>=deadline then break end
    end
    if accepted then res.view.count=#accepted end
    res.candPos=pos
    if pos>=total then self:sampleIndexFinish(st,res) end
  else
    local cands=q.cands
    local total=res.candTotal
    local emitted=res.emitted
    local limit=min(total,emitted+INDEX_EMIT)
    if not self.allSearch and total>INDEX_EMIT then
      res.view=res.view or resultView(rows,views,cands)
      limit=q.exact and total or min(total,max(limit,emitted*2))
      res.view.count,emitted=limit,limit
    else
      while emitted<limit do
        emitted=emitted+1
        rows[res.base+emitted]=indexRow(views,cands[emitted])
        if (emitted&127)==0 and clock()>=deadline then break end
      end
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

function work:sampleBuildBadge(b)
  -- The total is unknown while discovering subfolders. A directory
  -- percentage can run backwards, or sit at 50% for a single huge pack.
  if b.phase=="scan" then
    local label=b.refresh and "REFRESH" or "INDEX"
    local n=b.rawN
    if n==0 then return label.."..." end
    return label.." "..(n<10000 and tostring(n) or floor(n/1000).."K")
  end
  if b.phase=="prep" or b.phase=="diff" then return "REFRESH..." end
  return "INDEX "..min(99,floor(b.outN*100/max(1,b.rawN))).."%"
end

function work:sampleIndexBadge(count)
  if self.starSamples then return nil end
  if self.libraryHome then
    local job=self.allSearch
    if job and #self.libraries>0 then
      local current=job.current and job.next-1 or job.next
      return "SCAN "..min(#self.libraries,current).."/"..#self.libraries
    end
    return nil
  end
  local st=self.sampleIdx
  if not st then return nil end
  local idx=st.idx
  if idx.loadOp then
    return string.format("LOAD %d%%",floor((st.loadProgress or 0)*100+.5))
  end
  if idx.build then return self:sampleBuildBadge(idx.build) end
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
    if a.changed then return "STALE / REFRESH" end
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
  -- A flat root has no child links or indents to rebuild. Rows are already
  -- in display order and fileFilter replaces the view rather than editing it.
  if not self.rootClosed and self.files[1] and not self.files[1].dir then
    self.fileRows,self.hasAudio,self.rackNext=self.files,true,nil
    return
  end
  local rows,n,hasAudio,spans={},0,false,nil
  local function append(children,depth,parentIndex)
    for i,row in ipairs(children) do
      -- Each sorted directory ends with one run of files. They share the
      -- same parent, even when expanding a sibling moves it down the list.
      if not row.dir then
        hasAudio=true
        local mt=getmetatable(row)
        if mt and mt.browse then
          mt.depth,mt.parentIndex=depth,parentIndex
          local count=#children-i+1
          if count>=LARGE_FOLDER then
            -- No table.move of thousands of files on CLEAR or expansion.
            spans=spans or {}
            spans[#spans+1]={first=n+1,last=n+count,delta=i-n-1,rows=children}
          else
            table.move(children,i,#children,n+1,rows)
          end
          n=n+count
          return
        end
      end
      row.depth,row.parentIndex=depth,parentIndex
      n=n+1
      rows[n]=row
      if row.open and row.children then append(row.children,depth+1,n) end
    end
  end
  if not self.rootClosed then append(self.files,0) end
  if spans then
    setmetatable(rows,{
      __len=function() return n end,
      __pairs=ipairs,
      __index=function(_,i)
        if type(i)~="number" or i<1 or i>n then return nil end
        for _,span in ipairs(spans) do
          if i>=span.first and i<=span.last then return span.rows[i+span.delta] end
        end
      end,
    })
  end
  self.fileRows,self.hasAudio,self.rackNext=rows,hasAudio,nil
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
      local scan=readDirectory(row.path,self.directory,self.libraryRoot)
      scan.branch=row
      self.branchQueue[#self.branchQueue+1]=scan
    end
    self.folderAnchor=row.open and index or nil
  end
  self:flattenLibrary()
end

-- CLEAR can keep the current preview. Look down the open folders and
-- binary-search the sorted file run without materialising an entire pack.
local function treeContains(self,path)
  local dir,name=path:match("^(.*[/\\])([^/\\]+)$")
  if not dir or self.libraryHome or self.rootClosed then return false end
  local base,rows=self.directory,self.files
  while base~=dir do
    local child
    for _,row in ipairs(rows) do
      if not row.dir then break end
      if row.open and row.children and dir:sub(1,#row.path)==row.path then child=row;break end
    end
    if not child then return false end
    base,rows=child.path,child.children
  end
  local key,lo,hi=natural(name),1,#rows
  while lo<=hi do
    local mid=(lo+hi)//2
    local row=rows[mid]
    if not row.dir and row.name==name then return row.path==path end
    local sort=not row.dir and natural(row.name)
    if not sort or sort<key or sort==key and row.name<name then lo=mid+1 else hi=mid-1 end
  end
  return false
end

function work:fileFilter(s,keepPlaying)
  -- A delayed build and each root in FIND ALL must see the same target as
  -- the label. The next visible tempo change starts a fresh filter.
  if (self.metaNearTol or 0)>0 then self.projBpm=self:projectTempo() end
  self.fileQuery=s:match("^%s*(.-)%s*$")
  self.fileWords={}
  for word in words(self.fileQuery):gmatch("%S+") do self.fileWords[#self.fileWords+1]=word end
  -- Separators on their own contribute no tokens. Keep the tree until a
  -- real constraint exists so an arrow press never walks all indexed dirs.
  local deep=#self.fileWords>0 or self.fileType or self.fileCategory or self.fileKind or self.starSamples or self:metaFilterActive()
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
        local cat,k=sampleIndex.folderTags(self:sampleRelativePath(dir))
        local row={path=path,name=name,rel=rel,type=(name:match("%.([^.]+)$") or ""):upper(),
          search=words(dir)..s,category=classify(s) or cat or "OTHER",kind=kind(s) or k}
        if matches(self,row) then self.fileRows[#self.fileRows+1]=row end
      end
    end
  elseif deep and self.libraryHome then
    -- New words invalidate hits, not the directory cursor. Keep at most
    -- one unfinished registered index while replaying earlier warm roots.
    local resume=self.allSearch and self.allSearch.resume
    local st=self.sampleIdx
    if not resume and st and st.registered and (st.idx.build or st.idx.loadOp or st.idx.saveOp or st.idx.verifyOp) then
      resume=st
    end
    self:sampleIndexDropResult()
    self.libraryProbe=nil
    self.allSearch,self.searchBusy={next=1,offset=0,resume=resume},true
  elseif deep then
    self:sampleIndexBegin()
  else
    self:sampleIndexStop()
  end
  if self.sample and not keepPlaying then
    local visible=false
    if deep and not self.starSamples then
      visible=self.sampleRow and self.sampleRow.search and matches(self,self.sampleRow)
    elseif not deep and #self.fileRows>=LARGE_FOLDER then
      visible=treeContains(self,self.sample.path)
    else
      local target=self.sample.path
      local name=target:match("([^/\\]+)$")
      for _,row in ipairs(self.fileRows) do
        if row.name==name and row.path==target then visible=true;break end
      end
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
  if self.allSearch then self:sampleIndexStop() end
  self.libraryHome,self.libraryProbe=nil,nil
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
    if self.returnSearch then self.returnSearch.refreshed=dir end
    self:sampleIndexRequestRefresh()
  end
  if not refresh then
    self.fileType,self.fileCategory,self.fileKind,self.fileQuery=nil,nil,nil,""
    self.returnSearch,self.starSamples,self.starReturn=nil,false,nil
    self:resetMetaFilter()
  end
  self.branchQueue,self.rootClosed,self.rootScroll,self.folderAnchor={},false,0,nil
  self.directory,self.files,self.fileRows,self.hasAudio=dir,{},{},false
  self.scan=readDirectory(dir,dir,self.libraryRoot)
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
  local listed=indexDirectory
  indexDirectory=nil
  if not self.scan and (not self.branchQueue or #self.branchQueue==0) then return end
  self.rackNext=nil
  local untilTime=r.time_precise()+.0035
  for i=1,4096 do
    local scan=self.scan
    local active=scan or self.branchQueue[1]
    if (i==2 or i%16==0 or active and active.sorting) and r.time_precise()>untilTime then return end
    -- A registered root can still be opening when the user starts typing.
    -- Just like a hidden branch, it can consume buffered names and sort,
    -- but must not evict a different host listing on the same tick.
    if self.fileDeep and listed and active and active.dir~=listed and
        (scan or active.branch.open) and not active.sorting and
        not (active.page and active.page.ready) then return end
    if scan then
      local done=nextEntry(scan,untilTime)
      if done==false then return end
      if done then
        self.scan=nil
        self.files=scan.rows
        self.hasAudio=#self.files>0 and not self.files[#self.files].dir
        -- A search or favourites view may have taken over while the root
        -- was loading. Keep its rows and scroll position until it is cleared.
        if not self.fileDeep then self:fileFilter(self.fileQuery or "") end
        if #self.files>0 then self:rememberSample(scan.dir) end
        if scan.reveal and not self.fileDeep then
          local row=self.fileRows[scan.revealIndex]
          if row then
            if not row.dir then self:selectSample(row) end
            self.fileReveal=scan.revealIndex
          else self:notice("NOT FOUND") end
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
      else
        local done=nextEntry(pending,untilTime)
        if done==false then return end
        if done then
          table.remove(self.branchQueue,1)
          branch.children,branch.reading=pending.rows,nil
          -- Finish the tree in the background, never replace active results.
          if not self.fileDeep then
            self:flattenLibrary()
            if #branch.children==0 then self:notice("EMPTY FOLDER") end
          end
        end
      end
    end
  end
end
function work:revealSample(row)
  local dir=row.path:match("^(.*[/\\])")
  if not dir then return end
  local old={libraryHome=self.libraryHome,directory=self.directory,files=self.files,tree=self.tree,fileRows=self.fileRows,
    scan=self.scan,libraryProbe=self.libraryProbe,hasAudio=self.hasAudio,
    branchQueue=self.branchQueue,rootClosed=self.rootClosed,rootScroll=self.rootScroll,
    starSamples=self.starSamples,starReturn=self.starReturn,libraryRoot=self.libraryRoot,rootIndex=self.rootIndex,
    fileCategory=self.fileCategory,fileType=self.fileType,fileKind=self.fileKind,fileWords=self.fileWords,
    fileQuery=self.fileQuery,offset=self.offsets[3],browseAt=self.browseAt,meta=self:metaSnapshot(),
    searchBusy=self.searchBusy,filterCursor=self.filterCursor,fileDeep=self.fileDeep}
  self:fileFolder(dir,false,row.path)
  self.returnSearch=old
end
-- DIR / REFRESH can finish while the previous tree is suspended. Invalidate
-- just that branch, including its queued cursor. Keep other expanded folders.
local function refreshReturnTree(old,view)
  local path=old.refreshed
  if not path or old.libraryHome or not old.directory or path:sub(1,#old.directory)~=old.directory then return end
  if path==old.directory then
    old.files,old.scan,old.branchQueue,old.hasAudio=view.files,view.scan,view.branchQueue,view.hasAudio
    return true
  end
  local children=old.files
  while children do
    local parent
    for _,row in ipairs(children) do
      if not row.dir then break end
      if path:sub(1,#row.path)==row.path then parent=row;break end
    end
    if not parent then return end
    if parent.path==path then
      local queue=old.branchQueue
      for i=#queue,1,-1 do
        if queue[i].dir:sub(1,#path)==path then table.remove(queue,i) end
      end
      parent.children,parent.reading=nil,nil
      if parent.open then
        local scan=readDirectory(path,old.directory,old.libraryRoot)
        scan.branch,parent.reading=parent,true
        queue[#queue+1]=scan
      end
      return true
    end
    children=parent.children
  end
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
      self:sampleIndexStop()
      local treeChanged=refreshReturnTree(old,self)
      -- DIR from FIND ALL can interrupt the very first folder scan.
      self.scan,self.returnSearch,self.fileReveal=old.scan,nil,nil
      self.libraryProbe=old.libraryProbe
      local prevRoot=self.libraryRoot
      self.libraryHome=old.libraryHome
      self.directory,self.tree,self.files,self.fileRows=old.directory,old.tree,old.files or {},old.fileRows or {}
      self.branchQueue,self.rootClosed,self.rootScroll=old.branchQueue,old.rootClosed,old.rootScroll
      self.starSamples,self.starReturn,self.libraryRoot,self.rootIndex=old.starSamples,old.starReturn,old.libraryRoot,old.rootIndex
      self.hasAudio=old.hasAudio
      self.fileCategory,self.fileType,self.fileKind=old.fileCategory,old.fileType,old.fileKind
      self.fileQuery,self.offsets[3],self.browseAt=old.fileQuery,old.offset,old.browseAt
      self.fileWords,self.fileDeep,self.searchBusy,self.filterCursor=old.fileWords,old.fileDeep,old.searchBusy,old.filterCursor
      self:metaRestore(old.meta)
      if self.libraryRoot~=prevRoot then
        self.metaCache={}
        self:sampleIndexReset(self.libraryRoot,true)
      end
      -- DIR cancels the in-flight query, including one scoped to a single root.
      if old.fileDeep and (old.searchBusy or old.dirty) then self:fileFilter(old.fileQuery);self.restoreOffset=old.offset
      elseif old.starSamples then self:fileFilter(old.fileQuery);self.offsets[3]=old.offset
      elseif treeChanged and not old.fileDeep then self:flattenLibrary() end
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

-- On Lua 5.4 the temporary names of a large build can otherwise be swept
-- together on a later draw or edit. Pace one collection per large transfer,
-- using spare time after drawing. Never change collector mode, stop it, or
-- leave a changed rate in effect across defer callbacks.
do
local gc=collectgarbage
local enabled=_VERSION=="Lua 5.4" and type(gc)=="function"
local sweep={}
sweep.__index=sweep

local function tryGC(...)
  local ok,value=pcall(gc,...)
  if ok then return value end
  enabled=false
end

function sweep:begin()
  -- The caller registers the close guard before changing the rate. Avoid
  -- paying for a large automatic sweep while drawing this frame. We advance
  -- the cycle explicitly below, even on frames with little allocation.
  self.old=tryGC("setstepmul",0)
  if type(self.old)~="number" then self.old=nil;enabled=false end
end
function sweep:__close()
  if self.old then
    tryGC("setstepmul",self.old)
    self.old=nil
  end
end

local function transfer(w)
  if not enabled or not w.fileOpen or w.allSearch or w.activeRack or _G.__mv_err then return end
  if w.sample or w.playingFile or w.audition or w.compare or w.cargo or w.scrollGrab
      or w.sampleSplit or w.mixDrag or w.listenDrag or w.routingDrag then return end
  local st=w.sampleIdx
  local idx=st and st.idx
  if idx then return idx.loadOp or idx.saveOp end
end

function work:sampleIndexFrame()
  local op=transfer(self)
  if not op or op.sweep==false then return end
  if not op.sweep then
    local st=self.sampleIdx
    if op==st.idx.loadOp then
      -- Reopening over an existing heap, not a small first launch.
      if op.parsed~=0 or op.expect<16384 or not tryGC("isrunning") or (tryGC("count") or 0)<8192 then return end
    elseif st.idx.n<32768 or st.result and not st.result.complete then return end
  end
  if not tryGC("isrunning") then return end
  local pass=op.sweep or setmetatable({left=180},sweep)
  if pass.left<=0 then op.sweep=false;return end
  pass.left=pass.left-1
  op.sweep=pass
  return pass
end

function sweep:finish(now)
  local op=transfer(work)
  if not self.old or not op or op.sweep~=self or work.searchBusy or not tryGC("isrunning") then return end
  -- A step cannot be preempted. Check the clock before each one, and
  -- bound the loop even if the host's clock has not advanced.
  for _=1,256 do
    if reaper.time_precise()-now>=0.014 then break end
    if tryGC("step",0)~=false then op.sweep=false;break end
  end
end
end
