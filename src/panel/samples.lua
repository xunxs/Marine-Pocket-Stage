-- The two right-hand pages share pixels, not their selection or scroll state.
do
local r=reaper
local ns="MarinePocketStage4"
local sampleSync=work.sampleSync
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
  self:sampleSyncSettings()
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
  local dir=self.directory~="" and self.directory or nil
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
  self.playingFile,self.samplePos,self.syncPlaying=nil,nil,nil
  if clear then self.sample,self.sampleRow=nil,nil end
  self.rackNext=nil
end

-- L03 shared tempo / rate model. Defaults keep the original click-to-listen
-- behaviour: SYNC off, LOOP off, PITCH on, 1x. Preferences are per machine.
function work:sampleSyncSettings()
  if self.syncPrefs then return end
  self.syncPrefs=true
  self.syncOn=r.GetExtState(ns,"auditionSync")=="1"
  self.syncPitch=r.GetExtState(ns,"auditionPitch")~="0"
  self.syncLoop=r.GetExtState(ns,"auditionLoop")=="1"
  local rate=tonumber(r.GetExtState(ns,"auditionRate"))
  self.syncRate=(rate==0.5 or rate==2) and rate or 1
end
function work:saveSampleSyncSettings()
  self:sampleSyncSettings()
  r.SetExtState(ns,"auditionSync",self.syncOn and "1" or "0",true)
  r.SetExtState(ns,"auditionPitch",self.syncPitch and "1" or "0",true)
  r.SetExtState(ns,"auditionLoop",self.syncLoop and "1" or "0",true)
  r.SetExtState(ns,"auditionRate",tostring(self.syncRate),true)
end
-- hasEx: new extension with rate / loop arguments. stretch: the host exposes
-- ReaperGetPitchShiftAPI (bit 0 of MarineDeck_AuditionInfo), so a speed change
-- can really be rendered. Anything else must fall back to the original speed.
function work:sampleNativeSync()
  if not r.MarineDeck_Audition or not r.MarineDeck_AuditionEx then return false,false end
  local flags=0
  if r.MarineDeck_AuditionInfo then
    local ok,v=pcall(r.MarineDeck_AuditionInfo,0)
    if ok then flags=tonumber(v) or 0 end
  end
  return true,(flags&1)~=0
end
function work:sampleProjectQN(pos)
  pos=max(0,tonumber(pos) or 0)
  if r.TimeMap2_timeToQN then
    local ok,v=pcall(r.TimeMap2_timeToQN,0,pos)
    if ok and tonumber(v) then return tonumber(v) end
  end
  return pos*self:projectTempo()/60
end
function work:sampleMeter(pos)
  local n,d=4,4
  if r.TimeMap_GetTimeSigAtTime then
    local ok,a,b=pcall(r.TimeMap_GetTimeSigAtTime,0,pos or 0)
    if ok then n=tonumber(a) or 4;d=tonumber(b) or 4 end
  end
  if not n or n<1 then n=4 end
  if not d or d<1 then d=4 end
  return n,d
end
-- Tempo at a project time position. Placement follows the tempo map at the
-- landing point, not the edit cursor, so a tempo change under the ghost changes
-- the preview and the inserted take together.
function work:tempoAt(pos)
  pos=max(0,tonumber(pos) or 0)
  if r.TimeMap_GetTimeSigAtTime then
    local ok,_,_,tp=pcall(r.TimeMap_GetTimeSigAtTime,0,pos)
    if ok then local v=tonumber(tp);if v and v>0 then return v end end
  end
  if r.TimeMap2_GetDividedBpmAtTime then
    local ok,v=pcall(r.TimeMap2_GetDividedBpmAtTime,0,pos)
    if ok then v=tonumber(v);if v and v>0 then return v end end
  end
  if r.Master_GetTempo then
    local ok,v=pcall(r.Master_GetTempo)
    if ok then v=tonumber(v);if v and v>0 then return v end end
  end
  return self:projectTempo()
end
-- Single source of truth for audition, the waveform display and L04 placement.
-- opts.pos: evaluate the target tempo at this project time (placement).
-- opts.placement: one-shot placement; never forces the audition beat loop.
function work:sampleSyncModel(s,row,opts)
  self:sampleSyncSettings()
  opts=opts or {}
  local path=(s and s.path) or (row and row.path)
  local meta=path and self:metaFor(path,row or s) or nil
  local pos=opts.pos
  if pos==nil then pos=r.GetPlayPosition and r.GetPlayPosition() or 0 end
  local playing=not opts.placement and ((r.GetPlayState() or 0)&1)~=0
  local target=opts.targetBpm
  if not target then
    if opts.pos~=nil or playing then target=self:tempoAt(pos) else target=self:projectTempo() end
  end
  local tsNum,tsDen=self:sampleMeter(pos)
  local hasEx,stretch=self:sampleNativeSync()
  local native=opts.native
  if native==nil then native=stretch and not self.syncDenied end
  local sync=opts.sync
  if sync==nil then sync=self.syncOn end
  local m=sampleSync.compute{
    duration=s and s.duration,sourceBpm=meta and meta.bpm,targetBpm=target,
    bars=meta and meta.bars,tsNum=tsNum,tsDen=tsDen,
    sync=sync,preserve=self.syncPitch,loop=native and self.syncLoop or false,
    userRate=self.syncRate,playing=playing,native=native,
  }
  m.path=path
  m.manualBpm=meta and meta.manual and meta.manual.bpm and true or false
  m.extension=hasEx
  m.stretch=stretch
  m.pos=pos
  m.placement=opts.placement and true or false
  m.projectQN=self:sampleProjectQN(pos)
  m.startFraction=sampleSync.startFraction(m,m.projectQN)
  return m
end
-- L04 drop preview: explicit placement mode plus a warning when the arrival
-- point sits in a different tempo region than the edit cursor.
function work:sampleDropLabel(m)
  local txt=sampleSync.placeLabel(m)
  local cur=self:projectTempo()
  if m and m.targetBpm and abs(m.targetBpm-cur)>0.005 then
    txt=txt.."  /  TEMPO "..sampleSync.fmtNum(cur).."→"..sampleSync.fmtNum(m.targetBpm)
  end
  return txt
end
function work:sampleEffectiveDuration(s,row)
  if not s then return 0 end
  local m=self:sampleSyncModel(s,row)
  return m.effectiveDuration or s.duration or 0
end
function work:clearSourceBpm(s,row)
  if not s or not s.path then return end
  local fixes=self:metaEnsureFixes()
  local existing=fixes[s.path]
  if not existing or not existing.bpm then return end
  local fix={}
  if existing.keyRoot and existing.keyMode then fix.keyRoot,fix.keyMode=existing.keyRoot,existing.keyMode end
  if existing.bars then fix.bars=existing.bars end
  self:metaSetFix(s.path,(fix.keyRoot or fix.bars) and fix or nil,"BPM AUTO")
  self:syncApply()
end
function work:syncApply()
  if self.playingFile and self.sample and self:same() then
    local row=self.sampleRow or {path=self.sample.path,name=self.sample.name}
    self:startSamplePreview(row,nil)
  else self.rackNext=nil end
end
function work:syncToggle(which,right)
  self:sampleSyncSettings()
  self.syncDenied=nil
  if which=="sync" then self.syncOn=not self.syncOn
  elseif which=="pitch" then self.syncPitch=not self.syncPitch
  elseif which=="loop" then self.syncLoop=not self.syncLoop
  elseif which=="half" then self.syncRate=(not right and self.syncRate~=0.5) and 0.5 or 1
  elseif which=="double" then self.syncRate=(not right and self.syncRate~=2) and 2 or 1
  end
  self:saveSampleSyncSettings()
  self.rackNext=nil
  if which=="sync" and self.syncOn and self.sample then
    local m=self:sampleSyncModel(self.sample,self.sampleRow)
    if m.fallback and m.reason=="NO BPM" then
      self:notice("SOURCE BPM UNKNOWN / ENTER BPM")
      self:editSourceBpm(self.sample,self.sampleRow,true)
      return true
    end
  end
  self:syncApply()
  return true
end
-- Manual source tempo for files without a reliable tag. Stored with the L02
-- manual tags (ExtState, per machine); manual values win over parsed ones.
function work:editSourceBpm(s,row,syncChanged)
  if not s or not s.path then return end
  local path=s.path
  if path:find("[\t\r\n]") then return self:notice("UNSUPPORTED PATH") end
  local meta=self:metaFor(path,row or s)
  local current=meta.bpm and sampleSync.fmtNum(meta.bpm) or ""
  local ok,v=r.GetUserInputs("MARINE  /  SOURCE BPM",1,
    "源速度 BPM（20-400；留空恢复自动解析）,extrawidth=260,separator="..string.char(31),current)
  if not self:same() then return end
  -- Dismissing the editor alone must never seek a waiting preview.
  local function unchanged()
    if syncChanged then self:syncApply() end
  end
  if not ok then return unchanged() end
  v=tostring(v or ""):match("^%s*(.-)%s*$")
  local fixes=self:metaEnsureFixes()
  local existing=fixes[path]
  local fix={}
  if existing then
    if existing.keyRoot and existing.keyMode then fix.keyRoot,fix.keyMode=existing.keyRoot,existing.keyMode end
    if existing.bars then fix.bars=existing.bars end
  end
  if v=="" then
    if not existing or not existing.bpm then return unchanged() end
    self:metaSetFix(path,(fix.keyRoot or fix.bars) and fix or nil,"BPM AUTO")
  else
    local bpm=tonumber(v)
    if not bpm or bpm<20 or bpm>400 then self:notice("INVALID BPM 20-400");return unchanged() end
    if existing and existing.bpm==bpm then return unchanged() end
    fix.bpm=bpm
    self:metaSetFix(path,fix,"BPM SAVED")
  end
  self:syncApply()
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
  if self.msg=="AUDIO TIMEOUT" then self.msg=nil end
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
  if not self.saveListen or self.listenDrag then return end
  self.saveListen=nil
  r.SetExtState(ns,"auditionGain",tostring(min(self.listenDB,-18)),true)
  r.SetExtState(ns,"auditionAuto",self.listenAuto and "1" or "0",true)
end

-- Both start and seek acknowledge a source offset before REAPER has mixed
-- a block. Give each explicit cue its own clock, even on a reused stream.
local function cuePreview(self,path,m,fraction,series,pos)
  local now=r.time_precise()
  self.syncPlaying={path=path,model=m,fraction=fraction,loop=m.loop,beatLoop=m.beatLoop,
    series=series,targetBpm=m.targetBpm,rate=m.rate,started=now,startPos=not series and pos or nil}
  self.syncView,self.playingFile=m,path
  self.samplePos,self.sampleChanged=pos,now
  self.rackNext=nil
end

-- fraction nil: automatic start (beat phase when following a playing project,
-- otherwise the beginning); a number seeks to that source fraction (waveform).
function work:startSamplePreview(row,fraction,series)
  local s=self:selectSample(row)
  if not s then return end
  if not r.MarineDeck_Audition then return self:notice("RESTART WITH NEW DECK") end
  if self.listenDB<=-49 then return self:notice("PREVIEW MUTED") end
  -- One pass through search results uses the same gain, rate and pitch,
  -- but always starts at the attack and never changes the saved loop mode.
  local function model()
    local m=self:sampleSyncModel(s,row)
    if series then m.loop,m.beatLoop,m.startFraction=false,false,0 end
    return m
  end
  local m=model()
  -- Clicks from lists and the keyboard pass 0 (start); waveform clicks pass a
  -- source fraction. When following a playing project, 0 means "on the beat".
  local srcFraction=tonumber(fraction)
  if not srcFraction or srcFraction<=0 then srcFraction=m.startFraction or 0 end
  srcFraction=clamp(srcFraction,0,1)
  local ms=floor(srcFraction*max(0,s.duration*1000-1))
  -- Seeking inside the same playing preview keeps the stream (no reopen).
  -- Looping previews restart instead so the shifter and loop phase are fresh.
  local prev=self.syncPlaying
  if prev and not series and not prev.series and prev.path==s.path and self.playingFile==s.path and prev.model and
     not prev.loop and not m.loop and abs(prev.rate-m.rate)<1e-9 and
     prev.model.preserve==m.preserve and prev.loop==m.loop and prev.beatLoop==m.beatLoop then
    local pos=r.MarineDeck_Audition("",self.listenDB,ms,self.listenAuto and 1 or 0)
    if pos>=0 then return cuePreview(self,s.path,m,srcFraction,nil,pos) end
  end
  local ex=r.MarineDeck_AuditionEx
  local function call(model)
    if ex then
      local rateQ=floor(model.rate*100000+.5)
      return ex(s.path,self.listenDB,ms,self.listenAuto and 1 or 0,rateQ,
        model.preserve and 1 or 0,model.loop and 1 or 0),model
    end
    return r.MarineDeck_Audition(s.path,self.listenDB,ms,self.listenAuto and 1 or 0),model
  end
  local pos
  pos,m=call(m)
  if pos<0 and ex and m.rate~=1 and not self.syncDenied then
    -- The host refused the speed change: retry at original speed, never fake it.
    self.syncDenied=true
    m=model()
    pos,m=call(m)
    if pos>=0 then self:notice("ORIGINAL / 原速") end
  end
  if pos<0 then self:stopSample();return self:notice("PREVIEW FAILED") end
  cuePreview(self,s.path,m,srcFraction,series,pos)
end
function work:listen(row,ratio)
  if self.compare then return self:auditionMix(row) end
  local active=self.playingFile==row.path
  if active and ratio==nil then self:stopSample();return end
  if not self:same() or (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  return self:startSamplePreview(row,ratio)
end

-- REAPER can close the device on deactivation and resume the same preview
-- later. Keep the deadline on this pass only. Never reopen or seek a file.
local deviceGrace,focusGrace,waitDelay=3,.12,.2
local function audioTimeout(self)
  self:stopSample()
  self:notice("AUDIO TIMEOUT")
  return false
end

-- Keep feedback on the clip when the dock is too short for the hint bar.
function work:previewStatus(path)
  if self.compare or not self.sample or self.sample.path~=path then return end
  if self.syncPlaying and self.syncPlaying.audioWait then return "WAIT" end
  if self.msg=="AUDIO TIMEOUT" and r.time_precise()<self.untilTime then return "TIMEOUT" end
end

local function firstBlock(self,sp,now,ms)
  -- Converting a nonzero cue through the playback rate can truncate 1 ms.
  -- Any other change counts, including a loop wrapping back to the start.
  if ms~=sp.startPos and ms~=sp.startPos-1 then
    sp.startPos,sp.audioWait=nil,nil
    return true
  end
  local elapsed=now-sp.started
  if elapsed>=deviceGrace then return audioTimeout(self) end
  if elapsed>=waitDelay and not sp.audioWait then
    sp.audioWait=sp.started
    self.rackNext=nil
  end
  return false
end

local function seriesReady(self,sp,now,ms,ended)
  local running=r.Audio_IsRunning and r.Audio_IsRunning()
  local offline=running==0 or running==false
  -- Keyboard focus can drop a few frames before the device closes. Don't
  -- let a blurred deck start another file, even during that short gap.
  if not offline and (GFX.getchar(65537)&3)==1 then
    sp.blurAt=sp.blurAt or now
    if ended or running==nil or now-sp.blurAt>=focusGrace then
      self:stopSample();return false
    end
  else sp.blurAt=nil end
  if offline and not sp.audioWait then
    sp.audioWait=now
    self.rackNext=nil
  end
  if sp.audioWait then
    if now-sp.audioWait>=deviceGrace then return audioTimeout(self) end
    -- The running flag can come back before the first audio block.
    if offline or (not ended and ms==self.samplePos) then return false end
    sp.audioWait=nil
    self.rackNext=nil
  end
  return true
end

function work:sampleTick(now,visible)
  if self.compare then
    if not visible or not self.sampleWide or fit.rackH<188 then self:cancelMix()
    else self:checkMix() end
  end
  if self.saveListen and now>=self.saveListen then self:saveListenSettings() end
  if not self.playingFile then return end
  local state=r.GetPlayState()
  if not visible or not self.sample or (state&4)~=0 then self:stopSample();return end
  local sp=self.syncPlaying
  -- Dispatch a press against the displayed file before an EOF or timeout
  -- can turn KEEP into the next file's action, or STOP into PLAY.
  if sp and (GFX.mouse_cap&1)~=0 and not self.down then return end
  local playing=(state&1)~=0
  if sp and sp.beatLoop and not playing then self:stopSample();return end
  local ms=r.MarineDeck_Audition("",0,-1,0)
  if ms<0 then self:stopSample();return end
  -- Transport and tempo changes cannot extend a cold start indefinitely.
  -- Wait for a block before realigning once to the current grid.
  if sp and sp.startPos and not firstBlock(self,sp,now,ms) then return end
  if sp and not sp.series and self.playingFile==sp.path and sp.model and sp.model.active then
    local row=self.sampleRow or {path=self.sample.path,name=self.sample.name}
    if sp.beatLoop then
      -- A tempo change while beat-looping restarts on the new grid.
      local tempo=r.GetPlayPosition and self:tempoAt(r.GetPlayPosition()) or self:projectTempo()
      if sp.targetBpm and abs(tempo-sp.targetBpm)>0.005 then
        self:startSamplePreview(row,nil);return
      end
    elseif playing then
      -- Transport started during a stopped SYNC preview: follow it aligned.
      self:startSamplePreview(row,nil);return
    end
  end
  local loop=sp and sp.loop
  if sp and sp.series then
    local ended=not loop and ms>=floor(self.sample.duration*1000)
    if not seriesReady(self,sp,now,ms,ended) then return end
    if ended then
      self:stopSample()
      return self:nextSearchSample(sp)
    end
  end
  if (not loop and ms>=self.sample.duration*1000) or (ms==self.samplePos and now-self.sampleChanged>1) then
    self:stopSample();return
  end
  if self.samplePos~=ms then self.sampleChanged=now;self.samplePos=ms;self.rackNext=nil end
end
end
