-- S03: one collapsible search across tracks, installed FX and indexed
-- samples. It reuses S02's inline editor, S01's FX matching and D01's cached
-- index rows. Preselecting (highlight, wheel, hover) never writes.
;(function()
local r=reaper
local ns="MarinePocketStage4"
local MAX_T,MAX_F,MAX_S=200,200,200
local STEP_ROWS,STEP_BUDGET=4096,0.004

-- Normalize full-width/NBSP separators and trim, so a query of only spaces
-- behaves like an empty field for all three groups.
local function trim(s)
  s=tostring(s or "")
  if s:find("\227\128\128",1,true) then s=s:gsub("\227\128\128"," ") end
  if s:find("\194\160",1,true) then s=s:gsub("\194\160"," ") end
  return (s:match("^%s*(.-)%s*$"))
end
local function recording() return (r.GetPlayState()&4)~=0 end

local function projectLabel()
  local ok,a,b=pcall(r.EnumProjects,-1,"")
  if not ok then return "PROJECT" end
  local path=type(b)=="string" and b or nil
  if (not path or path=="") and type(a)=="string" then path=a end
  if path and path~="" then return path:match("([^/\\]+)[/\\]*$") or path end
  return "UNSAVED"
end

local function targetInfo(self)
  local tr=self:target()
  if tr then
    local num=floor(get_tr_num(tr,"IP_TRACKNUMBER",0))
    local label=self:trackLabel(tr)
    return string.format("%s%02d  %s",self.lock and "PIN  " or "",num,label),tr,num,label
  end
  if self.lock then return "PIN MISSING",nil,0 end
  return "NO TRACK",nil,0
end

-- Draw one text line centered vertically in (x,y,w,h). ASCII keeps the 5x7
-- pixel face; any UTF-8 (Chinese names, paths) uses the shared CJK fallback.
local function text(self,txt,x,y,w,h,color,align)
  if not txt or w<4 then return end
  txt=tostring(txt)
  if txt=="" then return end
  if self.singlePage then
    -- Preserve case, non-Latin names and file suffixes at device resolution.
    return focus.label(self,txt,x,y,w,h,min(16,h-2),color,
      align==1 and .5 or align==2 and 1 or 0,false)
  end
  local t=self:truncate(txt,w)
  local tw=size(t)
  local tx=x
  if align==1 then tx=x+floor((w-tw)/2) elseif align==2 then tx=x+w-tw end
  if tx<x then tx=x end
  if t:find("[\128-\255]") then
    self:text(t,tx,y+floor((h-12)/2)+3,w+4,color)
  else
    px(t,tx,y+floor((h-7)/2),1,color)
  end
end

local function init()
  return {open=false,query="",pick=nil,offset=0,lines={},flat={},hits={},drawn={groups={}}}
end

local function ensureVisible(s)
  local row=s.pick and s.flat and s.flat[s.pick]
  local line=row and row.line
  if not line then return end
  local vis=s.visRows or 8
  if line<=s.offset then s.offset=line-1
  elseif line>s.offset+vis then s.offset=line-vis end
  if s.offset<0 then s.offset=0 end
  local maxOff=max(0,#(s.lines or {})-vis)
  if s.offset>maxOff then s.offset=maxOff end
end

local function countedScope(s)
  local tab=s.group and s.hits.groups and s.hits.groups[s.group]
  return tab and tab.counted
end

local function rebuildLines(self,s)
  local hadHeader=s.lines[1] and s.lines[1].header
  local lines,items={},{}
  s.lines,s.flat,s.counts=lines,items,{}
  if trim(s.query)=="" then return end
  local function group(key,rows,total,note)
    if s.group and s.group~=key then return end
    rows=rows or {}
    -- Scope keys already show zero counts. Keep scarce rows for matches
    -- and live indexing notices, especially on two-row mixer docks.
    if self.singlePage and #rows==0 and not note then return end
    total=total or #rows
    s.counts[key]=total
    -- A selected scope already names and counts these results. Keep the
    -- heading for ALL, hidden tabs, live index notices and capped lists.
    if not countedScope(s) or note or total>#rows then
      lines[#lines+1]={header=true,key=key,count=total,shown=#rows,note=note}
    end
    for i=1,#rows do
      local row=rows[i]
      items[#items+1]=row
      row.index=#items
      lines[#lines+1]={row=row}
      row.line=#lines
    end
  end
  group("TRACKS",s.tracks,s.trackTotal,s.trackNote)
  group("FX",s.fxRows,s.fxTotal,s.fxNote)
  group("SAMPLES",s.samples,s.sampleTotal,s.sampleNote)
  -- Preserve the first visible result when a status line appears or clears.
  if s.group and s.offset>0 and lines[1] and hadHeader~=lines[1].header then
    s.offset=s.offset+(hadHeader and -1 or 1)
  end
  if s.pick and s.pick>#items then s.pick=nil end
  ensureVisible(s)
  local maxOff=max(0,#lines-(s.visRows or 8))
  if s.offset>maxOff then s.offset=maxOff end
end

-- Compact progress label for the shared index. Mirrors the badges used by
-- the expanded sample browser without touching its own query state.
local function indexNote(self)
  local st=self.sampleIdx
  if not st or not st.idx then return nil end
  local idx=st.idx
  if idx.loadOp then return string.format("LOAD %d%%",floor((st.loadProgress or 0)*100+.5)) end
  if idx.build then return self:sampleBuildBadge(idx.build) end
  if idx.saveOp then return string.format("SAVE %d%%",floor((st.saveProgress or 0)*100+.5)) end
  if idx.verifyOp then return "CHECK" end
  if idx.stale then return "STALE" end
  if idx.limited then return "LIMITED "..string.upper(tostring(idx.limitReason or "ROWS")) end
  return nil
end

-- The index may not exist yet when SAMPLES was never opened. Reuse the
-- persisted library root and the existing D01 state machine; never rescan
-- directories from here.
local function ensureIndex(self)
  local st=self.sampleIdx
  if st and st.idx and st.root==self.libraryRoot then return st end
  local root=self.libraryRoot
  if not root or root=="" then
    local saved=r.GetExtState and r.GetExtState(ns,"sampleRoot") or ""
    if type(saved)=="string" and saved~="" then
      local sep=saved:find("\\",1,true) and "\\" or "/"
      root=saved:gsub("[/\\]+$","")..sep
      self.libraryRoot=root
    end
  end
  if not root or root=="" then return nil end
  if st and st.idx and st.root==root then return st end
  return self:sampleIndexReset(root,true)
end

local function scanNote(self,scan)
  local note=indexNote(self)
  if not scan.complete then note=note or "SCANNING" end
  return note
end

local function ensureScan(self,s)
  local st=ensureIndex(self)
  s.engine=st and st.idx or nil
  if not st then s.sampleNote="NO LIBRARY - OPEN SAMPLES"; s.scan=nil; return nil end
  local idx=st.idx
  if not idx.rows then
    if st.phase=="cold" and not idx.build and not idx.loadOp then
      st.phase="scanning"
      idx:start()
    end
    s.scan=nil
    s.sampleNote=indexNote(self) or "LOADING"
    return nil
  end
  if idx.build or idx.loadOp then
    s.scan=nil
    s.sampleNote=indexNote(self) or "LOADING"
    return nil
  end
  local words=s.sampleWords or {}
  if #words==0 then return nil end
  local scan=s.scan
  if scan and (scan.idx~=idx or scan.gen~=idx.generation or scan.dv~=idx.dataVersion or scan.key~=s.query) then scan=nil end
  if not scan then
    scan={idx=idx,gen=idx.generation,dv=idx.dataVersion,key=s.query,tokens=words,
          pos=(idx.dirs or 0)+1,limit=idx.n or 0,rows={},total=0,complete=false}
    s.scan=scan
  end
  s.samples=scan.rows
  s.sampleTotal=scan.total
  s.sampleNote=scanNote(self,scan)
  return scan
end

-- Scan cached index rows in small slices. Every word must be present, in any
-- order, exactly like D01's own text filter. Old scans are discarded whole,
-- so a slower earlier word can never overwrite a newer query.
local function stepScan(self,s,now)
  local scan=s.scan
  if not scan or scan.complete then return false end
  local idx=scan.idx
  if idx~=s.engine or not idx.rows or idx.generation~=scan.gen or idx.dataVersion~=scan.dv or idx.build or idx.loadOp then
    s.scan=nil
    return false
  end
  local rows=idx.rows
  local searches=rows.search
  local names=rows.name
  local n=min(scan.limit or 0,idx.n or 0)
  local pos=scan.pos
  local toks,nt=scan.tokens,#scan.tokens
  local stored,total=scan.rows,scan.total
  local beforeTotal=total
  local deadline=(now or r.time_precise())+STEP_BUDGET
  local steps=0
  while pos<=n do
    local sr=searches[pos]
    local ok=sr~=nil
    if ok then
      for j=1,nt do
        if not sr:find(toks[j],1,true) then ok=false;break end
      end
    end
    if ok then
      total=total+1
      if #stored<MAX_S then
        local rel=rows.rel[pos] or ""
        stored[#stored+1]={kind="SAMPLE",path=(idx.root or "")..rel..(names[pos] or ""),
          name=names[pos] or "",rel=rel,ext=rows.type[pos],category=rows.cat[pos],
          soundKind=rows.kind[pos]}
      end
    end
    pos=pos+1
    steps=steps+1
    if steps>=STEP_ROWS then break end
    if (steps&511)==0 and r.time_precise()>=deadline then break end
  end
  scan.pos,scan.total=pos,total
  if pos>n then scan.complete=true end
  s.sampleTotal=total
  return total~=beforeTotal or scan.complete
end

-- Also used by the routing preview. #2 must not match #20 or a track
-- named "#2". Never depend on a displayed number when accepting a row.
function work:searchTrackRows(words,exclude,limit)
  local tracks,total={},0
  local count=r.CountTracks and r.CountTracks(0) or 0
  for i=0,count-1 do
    local t=r.GetTrack(0,i)
    if t and t~=exclude then
      local label=self:trackLabel(t)
      local num=floor(get_tr_num(t,"IP_TRACKNUMBER",i+1))
      if num<1 then num=i+1 end
      local hay=label:lower().." #"..num.." "..string.format("%02d",num)
      local ok=true
      for j=1,#words do
        local w=words[j]
        local nw=tonumber(w:match("^#(%d+)$"))
        local pass=nw and nw==num or not nw and hay:find(w,1,true)~=nil
        if not pass then ok=false;break end
      end
      if ok then
        total=total+1
        if not limit or #tracks<limit then tracks[#tracks+1]={kind="TRACK",name=label,num=num,track=t,
          guid=r.GetTrackGUID and r.GetTrackGUID(t)} end
      end
    end
  end
  return tracks,total
end

local function buildCore(self,s)
  local q=s.query or ""
  local words=self:fxWords(q)
  s.words=words
  local sampleWords=words
  local mod=self.sampleIndex
  if type(mod)=="table" and type(mod.words)=="function" then
    local list={}
    for w in mod.words(q):gmatch("%S+") do list[#list+1]=w end
    sampleWords=list
  end
  s.sampleWords=sampleWords
  s.tracks,s.trackTotal=self:searchTrackRows(words,nil,MAX_T)
  -- FX: the installed catalog is read once and kept like FX LIBRARY does.
  local catalog=self.catalog
  if not catalog and not s.fxTried then
    s.fxTried=true
    if r.EnumInstalledFX and self.loadFXCatalog then catalog=self:loadFXCatalog(false) end
  end
  local fxRows,fxTotal,note={},0,nil
  if catalog then
    local tags=self:fxTags()
    for _,item in ipairs(catalog) do
      if self:fxMatch(item,words,tags) then
        fxTotal=fxTotal+1
        if #fxRows<MAX_F then
          fxRows[#fxRows+1]={kind="FX",label=item.label,name=item.display or item.name,
            format=item.format,maker=item.maker,category=item.kind,inst=item.inst,item=item}
        end
      end
    end
    s.fxCatalog=catalog
  else
    note=s.fxTried and "LIBRARY UNAVAILABLE" or "LOADING"
    s.fxCatalog=nil
  end
  s.fxRows,s.fxTotal,s.fxNote=fxRows,fxTotal,note
  s.trackIndex=self.index
end

local function rebuild(self,s)
  if trim(s.query)=="" then
    s.tracks,s.fxRows,s.samples={},{},{}
    s.trackTotal,s.fxTotal,s.sampleTotal=0,0,0
    s.trackNote,s.fxNote,s.sampleNote=nil,nil,nil
    s.scan=nil
    rebuildLines(self,s)
    return
  end
  buildCore(self,s)
  ensureScan(self,s)
  rebuildLines(self,s)
end

function work:globalSearchApply(text)
  local s=self:pageState("GLOBAL_SEARCH")
  if self.singlePage and s.audition then self:stopSample();s.audition=nil end
  s.query=trim(text)
  s.pick=nil
  s.offset=0
  s.scan=nil
  s.samples={}
  s.sampleTotal=0
  s.sampleNote=nil
  s.trackIndex=nil
  if s.open then
    rebuild(self,s)
  else
    s.lines,s.flat,s.tracks,s.fxRows={},{},{},{}
    s.trackTotal,s.fxTotal,s.sampleTotal=0,0,0
  end
  self.rackNext=nil
end

function work:globalSearchTick(now)
  local s=self.pageStates and self.pageStates.GLOBAL_SEARCH
  if not s then return end
  if s.open and fit.rackH<=0 and not self.singlePage then self:globalCollapse(); return end
  if not s.open or trim(s.query)=="" then return end
  local dirty=false
  local coreDirty=s.trackIndex~=self.index or (self.catalog~=nil and s.fxCatalog~=self.catalog)
  local scan=s.scan
  local scanBad=scan and (scan.idx~=s.engine or scan.key~=s.query or
    scan.gen~=(scan.idx and scan.idx.generation) or scan.dv~=(scan.idx and scan.idx.dataVersion))
  if coreDirty then
    s.pick=nil
    buildCore(self,s)
  end
  if coreDirty or not scan or scanBad then
    if scanBad and self.syncPlaying and self.syncPlaying.series then self:stopSample() end
    if scanBad then s.scan,s.pick=nil,nil end
    ensureScan(self,s)
    rebuildLines(self,s)
    dirty=true
  end
  local oldNote=s.sampleNote
  local changed=stepScan(self,s,now)
  -- Cache verification/saving can outlast this query's scan.
  if s.scan then s.sampleNote=scanNote(self,s.scan)
  elseif scan then ensureScan(self,s) end
  if changed or s.sampleNote~=oldNote then
    rebuildLines(self,s)
    dirty=true
  end
  if dirty then self.rackNext=nil end
end

function work:globalMovePick(s,dir)
  local n=#(s.flat or {})
  if n==0 then return end
  s.pick=clamp((s.pick or 0)+dir,1,n)
  ensureVisible(s)
  self.rackNext=nil
end

function work:globalChooseTrack(row)
  if not row or not row.track then return end
  if not self:validTrack(row.track) or (r.GetTrackGUID and r.GetTrackGUID(row.track)~=row.guid) then
    return self:notice("TRACK CHANGED")
  end
  self:chooseTrack(row.track,false)
end

local function changed(self,s,message)
  s.pick=nil
  self.rackNext=nil
  self:notice(message)
  self:showDropResult(message,"CHECK SELECTION","warn")
end

local function sameTarget(self,seen,target,tr)
  return seen.proj==self.proj and seen.track==tr and seen.target==target and
    (not tr or not r.GetTrackGUID or seen.guid==r.GetTrackGUID(tr))
end

function work:globalAddFX(s,row,pressed)
  if not row or row.kind~="FX" then return end
  if recording() then return self:notice("RECORDING") end
  -- Enter runs before paint. A mouse press runs during paint, after the
  -- heading already changed. Both must refer to the last visible target.
  local seen=pressed or s.drawn
  local target,tr=targetInfo(self)
  if not self:validTrack(tr) then return self:notice(self.lock and "PIN TRACK MISSING" or "SELECT A TRACK") end
  if not self:same() or not sameTarget(self,seen,target,tr) then
    return changed(self,s,"TARGET CHANGED")
  end
  if seen.recording or (not pressed and seen.fx~=row.label) then return changed(self,s,"RESULTS CHANGED") end
  if not row.label or row.label=="" then return end
  if self:insertFromLibrary(tr,row.label) then
    -- One confirmed add per gesture: drop the highlight so a repeated Enter
    -- cannot insert a second copy by accident.
    s.pick=nil
    s.trackIndex=nil
    s.fxCatalog=nil
    self:showDropResult("FX ADDED",target,true)
  end
  self.rackNext=nil
end

function work:globalListen(s,row,series)
  if not row or row.kind~="SAMPLE" or not row.path then return end
  if recording() then return self:notice("RECORDING") end
  if not self:same() then return end
  if not series and self.playingFile==row.path then
    -- LISTEN toggles: the row button becomes STOP while this file plays.
    self:stopSample()
    s.audition=nil
    self.rackNext=nil
    return
  end
  if series then
    self:stopSample()
    self:startSamplePreview(row,0,series)
  else self:listen(row,0) end
  if self.playingFile==row.path then
    s.audition=true
    if self.singlePage then
      s.pick,s.listened=row.index,row
      ensureVisible(s)
    end
  end
  self.rackNext=nil
end

-- Only the end of an actual preview advances the queue. A stop, a stalled
-- stream, a rescan or an entirely new list must not restart playback.
function work:nextSearchSample(sp)
  local s=self.pageStates and self.pageStates.GLOBAL_SEARCH
  local seq=sp.series
  if not s or not s.open or s.samples~=seq.rows or self.cargo or not self:same() or recording() then return end
  local row=seq.rows[seq.at]
  if not row or row.path~=sp.path then return end
  seq.at=seq.at+1
  if seq.at<=seq.last then self:globalListen(s,seq.rows[seq.at],seq) end
end

local function activate(self,s,row,explicit)
  if not row then return end
  s.pick=row.index
  ensureVisible(s)
  if row.kind=="TRACK" then
    self:globalChooseTrack(row)
  elseif row.kind=="FX" then
    if explicit then self:globalAddFX(s,row) end
  elseif row.kind=="SAMPLE" then
    self:globalListen(s,row)
  end
  self.rackNext=nil
end

function work:globalCommit(s,value)
  s.query=trim(value)
  if s.pick then
    local row=s.flat and s.flat[s.pick]
    if row then activate(self,s,row,true) end
  end
  self.rackNext=nil
end

function work:globalEnter(s)
  if s.pick then
    local row=s.flat and s.flat[s.pick]
    if row then activate(self,s,row,true) end
  else
    self:globalEdit()
  end
end

function work:globalOpen()
  local s=self:pageState("GLOBAL_SEARCH")
  if s.open then return s end
  if self.cargo then return nil end
  if fit.canDock and #fit.parts==0 then return nil end
  s.fromDeck=fit.rackH<=0 and self.singlePage and fit.dock
  if fit.rackH<=0 and not s.fromDeck then self:notice("PULL DOCK TALLER FOR FIND ALL"); return nil end
  self:parkRack()
  self:stopSample()
  if self.compare then self:cancelMix() end
  if self.endTrackListen then self:endTrackListen() end
  s.open=true
  s.group=nil
  s.pick=nil
  s.offset=0
  s.scan=nil
  s.samples={}
  s.sampleTotal=0
  s.audition,s.listened=nil,nil
  s.fxTried=nil
  s.hits={}
  s.drawn={}
  s.trackIndex=nil
  if trim(s.query or "")~="" then
    rebuild(self,s)
  else
    s.lines,s.flat,s.tracks,s.fxRows={},{},{},{}
    s.trackTotal,s.fxTotal,s.sampleTotal=0,0,0
  end
  self.rackNext=nil
  return s
end

function work:globalCollapse()
  local s=self.pageStates and self.pageStates.GLOBAL_SEARCH
  if s then
    if s.audition and self.playingFile then self:stopSample() end
    s.audition,s.listened=nil,nil
    s.open=false
    s.fromDeck=nil
    s.scan=nil
    s.samples={}
    s.sampleTotal=0
    s.hits={}
    s.pick=nil
  end
  if self:searchEditing("global") then self:searchStop() end
  self.rackNext=nil
end

function work:globalEdit()
  local s=self:pageState("GLOBAL_SEARCH")
  if not s.open then return end
  if self:searchEditing("global") then return end
  if self.syncPlaying and self.syncPlaying.series then self:stopSample() end
  self:searchStart("global",s.query or "",{
    apply=function(v) self:globalSearchApply(v) end,
    move=function(dir) self:globalMovePick(s,dir) end,
    commit=function(v) self:globalCommit(s,v) end,
  })
  self.rackNext=nil
end

function work:globalEntryClick()
  local s=self:pageState("GLOBAL_SEARCH")
  if s.open then self:globalCollapse() else
    if self:globalOpen() then self:globalEdit() end
  end
end

-- The FIND ALL keycap in the wide deck's title bar. Returns true on the click
-- edge; draw_compact runs the action after work:input so the new editor is
-- not mistaken for a click outside the field.
function work:globalEntryButton(mx,my,clicked,down)
  if not self.singlePage and (fit.rackH<=0 or fit.rackW<926) then return false end
  local s=self.pageStates and self.pageStates.GLOBAL_SEARCH
  local open=s and s.open
  local t2x=28+px_w(night.on and "MIDNIGHT" or "HOT DEBUT !!!",2)+9
  local endX=t2x+px_w("MARINE // POCKET STAGE",1)
  if not fit.shortTitle then endX=endX+8+px_w("V5.3.0",1) end
  local bx,by,bw,bh=endX+14,4,80,19
  if self.singlePage then
    bw=min(bw,fit.bw//2-105-endX-8)
    bx=min(bx,fit.bw//2-105-bw)
    if fit.pocket then
      bw=fit.focused and fit.thinBar and 88 or fit.classicPortrait and 114 or 103
      bx=fit.bw//2-108-bw
    end
  end
  self.globalEntryBox={x=bx,y=by,w=bw,h=bh}
  local hot=mx>=bx and mx<bx+bw and my>=by and my<by+bh
  if hot then self.hover=open and "CLOSE FIND ALL / ESC" or "FIND ALL: TRACKS / FX / SAMPLES  (/)" end
  local base,bd,hi,sh,ink
  if night.on then
    base=open and C(83,53,86) or night.key
    bd=open and PINK or (hot and PINK or night.edge)
    hi=open and PINK or night.edge
    sh=night.shade
    ink=open and WHITE or (hot and WHITE or night.frost)
  else
    base=open and PINK or (hot and WHITE or CREAM_L)
    bd=open and PINK_D or (hot and PINK_D or BORDER_LAV)
    hi=open and PINK_LL or WHITE
    sh=open and PINK_D or CREAM_D
    ink=open and DEEP or RASPBERRY
  end
  draw_keycap(bx,by,bw,bh,base,bd,hi,sh,hot and down or false,hot)
  if fit.thinBar and fit.focused then
    fit:letter("FIND",bx+2,by,bw-4,bh,10,ink)
  else
    frame(bx+8,by+5,8,8,ink,1,2)
    for i=0,2 do rect(bx+14+i,by+12+i,2,2,ink) end
    if not fit:letter(fit.thinBar and "FIND" or "FIND ALL",bx+20,by,bw-24,bh,10,ink) then px("FIND ALL",bx+21,by+6,1,ink) end
  end
  return hot and clicked
end

-- Keyboard for FIND ALL while it is expanded but not editing text. Editing
-- keys are owned by S02's searchKey before this is ever called.
function work:globalSearchKey(ch,cp)
  if type(ch)~="number" or ch<=0 then return false end
  local s=self.pageStates and self.pageStates.GLOBAL_SEARCH
  if not (s and s.open) then
    if self.edit then return false end
    if ch==47 then
      if self.cargo then return false end
      if not self:globalOpen() then return true end
      self:globalEdit()
      return true
    end
    return false
  end
  if self:searchEditing("global") then return false end
  if self.cargo then return ch~=27 end
  if ch==27 and self.syncPlaying and self.syncPlaying.series then self:stopSample();return true end
  if ch==27 then self:globalCollapse(); return true end
  if ch==30064 then self:globalMovePick(s,-1); return true end
  if ch==1685026670 then self:globalMovePick(s,1); return true end
  if ch==13 or ch==10 then self:globalEnter(s); return true end
  if ch==47 then self:globalEdit(); return true end
  if ch==8 then
    self:globalEdit()
    local ed=self.search
    if ed then ed.sel=false; ed.pos=#ed.text; self:searchKey(8,cp) end
    return true
  end
  -- Typing a visible character replaces the selected query like clicking the
  -- field. Space is swallowed instead of reaching transport shortcuts.
  if (ch>=33 and ch<=126) or ch>=128 then
    self:globalEdit()
    if self.search then self:searchKey(ch,cp) end
    return true
  end
  return true
end

local function hit(self,s,action,v,seen)
  self.rackNext=nil
  if action=="open" then
    if not s.open then self:globalOpen() end
    if s.open then self:globalEdit() end
  elseif action=="close" then
    self:globalCollapse()
  elseif action=="edit" then
    self:globalEdit()
  elseif action=="dialog" then
    local a=self:ask("FIND ALL","搜索轨道、插件与采样 · Tracks, FX, samples",s.query or "")
    if a then self:globalSearchApply(a) end
  elseif action=="clear" then
    if self:searchEditing("global") then self:searchStop() end
    s.group=nil
    self:globalSearchApply("")
  elseif action=="scroll" then
    local vis=s.visRows or 6
    s.offset=clamp(floor(tonumber(v) or 0),0,max(0,#(s.lines or {})-vis))
    local row=s.pick and s.flat[s.pick]
    if row and (row.line<=s.offset or row.line>s.offset+vis) then s.pick=nil end
  elseif action=="pick" then
    if v and v.index then s.pick=v.index; ensureVisible(s) end
  elseif action=="row" then
    if self.singlePage and v.kind~="TRACK" and not recording() then
      local audio=v.kind=="SAMPLE"
      self:beginDrop(audio and "SAMPLE" or "ADD FX",nil,audio and v or v.label,v.name)
      self.cargo.findRow=v
      -- A filename toggles on release. Remember what its STOP referred to
      -- on press, in case this preview expires while the mouse is held.
      if audio and self.playingFile==v.path then self.cargo.stopPreview=self.syncPlaying end
      s.pick=nil
    else
      activate(self,s,v,false)
    end
  elseif action=="go" then
    activate(self,s,v,true)
  elseif action=="add" then
    self:globalAddFX(s,v,seen)
  elseif action=="listen" then
    self:globalListen(s,v)
  end
end

-- Four small instruments on the idle search page. These are destinations,
-- not commands: opening one never adds an effect, plays a file or patches a send.
local shortcuts={
  {"TRACKS",PINK,PINK_DD},{"FX RACK",PERI,INDIGO},
  {"ROUTING",YELLOW_L,C(170,119,46)},{"SAMPLES",MINT,C(48,138,137)}
}
local function instrument(i,x,y,col,ink)
  if i==1 then
    for j=0,2 do
      local u=x+j*10
      local v=y+({6,13,3})[j+1]
      rect(u+3,y,2,22,ink,.65)
      rect(u,v,8,6,col)
      rect(u+1,v+2,6,1,LCDBG)
    end
  elseif i==2 then
    for v=y,y+12,12 do
      frame(x-1,v,30,10,col,1,2)
      rect(x+3,v+4,10,2,ink)
      rect(x+19,v+4,2,2,ink);rect(x+23,v+4,2,2,ink)
    end
  elseif i==3 then
    rect(x+4,y+10,10,2,ink)
    rect(x+13,y+3,2,16,ink)
    rect(x-1,y+8,7,6,col)
    for v=y,y+16,16 do
      rect(x+14,v+2,10,2,ink)
      rect(x+23,v,6,6,col)
    end
  else
    for j,h in ipairs({4,10,18,8,22,14,6,12,4}) do
      rect(x-3+j*3,y+11-h//2,2,h,col)
    end
  end
end
local function launch(self,s,x,y,w,h)
  local cols=w<680 and h>=90 and 2 or 4
  local rows=4//cols
  local bw=min(146,(w-24)//cols)
  local bh=min(76,(h-12)//rows)
  local left=x+(w-cols*bw)//2
  local top=y+(h-rows*bh)//2
  s.hits.pages={}
  -- One recessed keyboard. Keep the four icon centres on the same grid
  -- when the two pairs stack in a side docker.
  if bh>=28 then
    focus.inlay(left-5,top-5,cols*bw+10,rows*bh+10)
    if not night.on then rect(left-4,top-4,cols*bw+8,rows*bh+8,INDIGO,.14) end
  end
  for i,item in ipairs(shortcuts) do
    local gap=bh>=28 and 3 or 1
    local u,v=left+((i-1)%cols)*bw+2,top+(i-1)//cols*bh+gap
    local a,b=bw-4,bh-2*gap
    local hot=self:hit(u,v,a,b,"OPEN "..item[1])
    s.hits.pages[i]={x=u,y=v,w=a,h=b}
    local down=hot and self.down
    focus.cap(u,v,a,b,nil,down,hot)
    local cy=v+b//2+(down and 1 or 0)
    local ink=hot and focus.accent() or focus.primary()
    if b>=56 then
      instrument(i,u+a//2-14,cy-22,night.on and item[2] or item[3],ink)
      cy=cy+15
    end
    focus.label(self,item[1],u+4,cy-11,a-8,22,16,ink,.5,true,"key")
    if hot and self.left then return self:openSearchPage(i) end
  end
end

-- Changing the visible group reuses the existing catalog/index scan and
-- drops the previous selection. Enter must never activate a newly shifted row.
local function filters(self,s,x,y,w)
  s.hits.groups={}
  local edge=x
  local totals={0,s.trackTotal,s.fxTotal,s.sampleTotal}
  local keys={"ALL","TRACKS","FX","SAMPLES"}
  for i,key in ipairs(keys) do
    local u=edge
    edge=x+floor(w*({.16,.46,.66,1})[i])
    local bw=edge-u-3
    local on=s.group==key or not s.group and i==1
    local caption=key
    local counted=i>1 and s.query~="" and bw>=68
    if counted then
      local n=totals[i] or 0
      caption=key.." "..(n>999 and "999+" or n)
    end
    s.hits.groups[key]={x=u,y=y,w=bw,h=25,counted=counted}
    if focus.flat(self,u,y,bw,25,caption,"SHOW "..key,"tab",on,false,14)==1 then
      if s.audition and self.playingFile then self:stopSample() end
      s.group=i~=1 and key or nil
      s.offset,s.pick,self.rackNext=0,nil,nil
      rebuildLines(self,s)
      self:globalEdit()
      return true
    end
  end
end

local function keptIn(state,path)
  for i=1,6 do
    local slot=state.slots[i]
    if slot and slot.path==path then return i end
  end
end

local function slotBadge(self,b,slot,inline)
  if inline then
    local mid=b.x+b.w//2
    spr("heart",mid-9,b.y+b.h//2-3,1,focus.accent())
    focus.label(self,tostring(slot),mid,b.y,12,b.h,14,focus.accent(),.5,true,"lcd")
    return
  end
  focus.display(b.x,b.y,b.w,b.h)
  focus.label(self,(b.w<48 and "#" or "SLOT ")..slot,b.x+1,b.y,b.w-2,b.h,14,MINT,.5,true,"lcd")
end

-- At rest use small legends as on the transport. The full, unchanged
-- hit areas reveal the written actions on hover or keyboard selection.
local function idleAction(self,b,caption,blocked)
  local x,y=b.x+b.w//2,b.y+b.h//2
  local ink=blocked and (night.on and night.edge or LAV) or focus.soft()
  if caption=="+ KEEP" or caption=="+" then
    spr("heart_o",x-3,y-3,1,ink)
  elseif caption=="DIR" then
    frame(x-5,y-3,11,7,ink)
    rect(x-4,y-5,4,2,ink)
    rect(x-4,y-1,9,1,ink,.55)
  elseif caption=="LISTEN" then
    for i=0,4 do rect(x-2+i,y-4+i,1,9-i*2,ink) end
  elseif caption=="GO" then
    rect(x-5,y,10,1,ink)
    for j=0,3 do rect(x+1+j,y-3+j,1,1,ink);rect(x+1+j,y+3-j,1,1,ink) end
  else
    focus.label(self,caption,b.x+1,b.y,b.w-2,b.h,13,ink,.5,true,"lcd")
  end
end

local function player(self,s,state,x,y,w,seen)
  local rows=s.samples
  local selected=s.pick and s.flat[s.pick]
  local at,heard
  for i,row in ipairs(rows) do
    if row==selected then at=i end
    if row==s.listened then heard=i end
  end
  local playing=heard and self.playingFile==rows[heard].path
  local seq=self.syncPlaying and self.syncPlaying.series
  local ix=playing and heard or at or heard or 1
  local row=rows[ix]
  s.drawn.player=row.path
  local slot=keptIn(state,row.path)
  local small=w<620
  local right=x+w
  local buttons={}
  s.hits.player=buttons
  local function key(id,bw,caption,tip,style,off)
    local b={x=right-bw,y=y+1,w=bw,h=28}
    buttons[id]=b
    right=b.x-4
    if id=="keep" and slot then return slotBadge(self,b,slot) end
    return focus.button(self,b.x,b.y,b.w,b.h,caption,tip,style,off,14)==1
  end
  local rec=recording()
  if key("basket",small and 64 or 102,small and "TRAY "..state.count or "BASKET  "..state.count.."/6",
      "REVIEW PROJECT BASKET","light") then
    state.open=true
    self:openSearchPage(4)
    return true
  end
  if key("keep",small and 40 or 72,small and "+" or "+ KEEP",
      "KEEP DISPLAYED SAMPLE IN PROJECT BASKET","light",rec) then
    if seen.proj~=self.proj or seen.player~=row.path then
      changed(self,s,"RESULTS CHANGED")
      return true
    end
    self:keepFile(row)
    return true
  end
  local replay=not playing and ix==#rows and heard==ix and #rows>1
  local run=playing and "STOP" or replay and (small and "ALL" or "REPLAY ALL") or small and "RUN" or "PLAY LIST"
  if key("run",small and 54 or 91,run,playing and "STOP PREVIEW" or replay and "PLAY FROM START" or "PLAY ONCE FROM HERE TO LAST RESULT",
      playing and "rose" or "mint",rec) then
    if playing then self:stopSample()
    else
      local first=replay and 1 or ix
      self:globalListen(s,rows[first],{rows=rows,at=first,last=#rows})
    end
    return true
  end
  local function skip(id,d,caption,tip)
    local n=ix+d
    if key(id,small and 28 or 39,caption,tip,"light",rec or not rows[n]) then
      self:globalListen(s,rows[n],seq and {rows=rows,at=n,last=#rows})
      return true
    end
  end
  if skip("next",1,">","PREVIEW NEXT") or skip("prev",-1,"<","PREVIEW PREVIOUS") then return true end

  local lcd=right-x-3
  if lcd<24 then return end
  focus.display(x,y,lcd,30)
  local status=self:previewStatus(row.path)
  local tag=lcd>160 and 65 or 0
  if status then
    focus.label(self,status,x+3,y,tag>0 and tag or lcd-6,30,14,status=="WAIT" and YELLOW or PINK_L,.5,true,"lcd")
    if tag==0 then return end
  elseif tag>0 then
    focus.label(self,ix.."/"..#rows,x+3,y,tag,30,14,MINT,.5,true,"lcd")
  end
  local sample=self.sample and self.sample.path==row.path and self.sample
  local wave=sample and sample.wave
  local ww=wave and lcd>=290 and min(190,lcd//3) or 0
  focus.label(self,row.name,x+tag+6,y,lcd-tag-ww-14,30,15,night.frost,0,true)
  if ww>0 then
    local start=x+lcd-ww-7
    local ratio=clamp((self.samplePos or 0)/max(1,sample.duration*1000),0,1)
    focus.miniWave(wave,start,y+15,ww,22,PERI,playing and ratio)
  end
end

local function draw(self,s,c)
  local width,height=(c and c.w and (c.w+20)) or fit.rackW,(c and c.height) or fit.rackH
  local x,w=10,width-20
  local wide=width>=926 and height>=105
  local dark=night.on
  local ink=dark and night.frost or DEEP
  local dim=dark and night.soft or PLUM
  local line=dark and night.edge or BORDER_LAV
  local paper=night.blue and C(16,34,62) or dark and C(31,34,52) or CREAM_L
  local stripe=night.blue and C(20,41,72) or dark and C(37,40,60) or C(245,239,247)
  local accent=dark and PINK or RASPBERRY
  local accent2=dark and MINT or INDIGO
  local gold=dark and YELLOW or C(185,109,28)
  local selcolor=dark and PINK_L or C(135,39,82)
  local rec=recording()
  local target,track,targetNum,targetName=targetInfo(self)
  local proj=projectLabel()
  local q=s.query or ""
  local editing=self:searchEditing("global")
  local queryEmpty=trim(q)==""

  local modern=self.singlePage
  local wrap=modern and w<770 and height>=144
  if modern then
    self.rackText={}
    self.rackFontSize=17
    focus.pane(x,260,w,height-8)
    focus.marquee(x+2,w-4)
    local d=self.cargo
    if d and d.findRow then
      if d.moved then
        if self.syncPlaying and self.syncPlaying.series then self:stopSample() end
        return ui.draw(self,"FIND_DROP",c)
      elseif not self.down and not self.right then
        self:clearDrop()
        if self:same() and s.flat[d.findRow.index]==d.findRow and
           (not d.stopPreview or self.syncPlaying==d.stopPreview) then
          activate(self,s,d.findRow,false)
        end
      end
    end
  else
    rect(x,260,w,height-8,line)
    rect(x+1,261,w-2,height-10,paper)
    rect(x+2,262,w-4,29,stripe)
  end

  -- The single-page ribbon already names the active search. Give its
  -- duplicate title space to the query, particularly in portrait.
  local ay=265
  s.hits.close={x=x+6,y=ay+1,w=32,h=25}
  if focus.expandButton(self,x+6,ay+1,true,"CLOSE FIND ALL / ESC") then
    hit(self,s,"close")
    return
  end
  local titleX=x+44
  if not modern then px("FIND ALL",titleX,ay+8,1,accent) end
  local fieldX=titleX+(modern and 0 or 58)
  local edgeR=x+w-8
  local counted=countedScope(s)
  if modern and (wrap or w>=770) then
    local fw=wrap and w-16 or min(440,w//2)
    if filters(self,s,edgeR-fw,wrap and 295 or ay,fw) then return end
    if not wrap then edgeR=edgeR-fw-9 end
  else s.hits.groups=nil end
  if counted~=countedScope(s) then rebuildLines(self,s) end
  local clearW=(modern or q~="" or editing or s.group) and 24 or 0
  local fieldW=edgeR-fieldX-(clearW>0 and clearW+3 or 0)
  local fy=modern and ay or ay+1
  local fh=modern and 25 or 24
  if clearW>0 then
    s.hits.clear={x=edgeR-clearW,y=fy,w=clearW,h=fh}
    local clear
    if modern then
      clear=focus.flat(self,edgeR-clearW,fy,clearW,fh,"X","CLEAR QUERY","ghost",false,q=="" and not editing and not s.group,14)
    else clear=self:key(edgeR-clearW,fy,clearW,fh,"X","rose","CLEAR QUERY") end
    if clear==1 then
      hit(self,s,"clear")
      return
    end
  end
  local hotField=self:hit(fieldX,fy,fieldW,fh,editing and "TYPE TO SEARCH / ENTER CONFIRM / ESC LEAVE INPUT" or
    "SEARCH TRACKS / FX / SAMPLES / SHIFT: DIALOG / RIGHT: CLEAR")
  local placeholder=s.group and ("Search "..s.group:lower().."...") or "Search tracks, FX, samples..."
  if modern then
    focus.searchField(self,"global",q,placeholder,fieldX,fieldW,"SEARCH / SHIFT: DIALOG")
  else
    rect(fieldX,fy,fieldW,fh,editing and accent or line)
    rect(fieldX+1,fy+1,fieldW-2,fh-2,dark and night.bg or WHITE)
    local shown=editing and self:searchDisplay("global",q,placeholder) or (q~="" and q or placeholder)
    text(self,shown,fieldX+6,fy,fieldW-12,fh,(q~="" or editing) and ink or dim,0)
  end
  s.hits.field={x=fieldX,y=fy,w=fieldW,h=fh}
  if hotField and self.left and self:same() then
    if self.shift then hit(self,s,"dialog") else hit(self,s,"edit") end
    return
  end
  if hotField and self.right and (q~="" or s.group) then
    hit(self,s,"clear")
    return
  end

  -- Row B: the project and target track are always visible.
  if not modern then rect(x+2,293,w-4,1,line) end
  local by,bh2=wrap and 323 or 295,modern and height>155 and 22 or 16
  local listY,listBottom=by+bh2+3,260+height-11
  local roomForPlayer=listBottom-listY>=114
  -- The player may be hidden, or already showing the next selection.
  -- Keep the previous clip's timeout off the newly selected filename.
  local chosen=s.pick and s.flat and s.flat[s.pick]
  if chosen and chosen.kind=="FX" and s.drawn.fx and not sameTarget(self,s.drawn,target,track) then
    -- Preselection belongs to the destination visible when it was made.
    s.pick,chosen=nil,nil
  end
  local other=not self.playingFile and chosen and chosen.kind=="SAMPLE" and chosen~=s.listened
  local status=modern and (not roomForPlayer or other) and s.listened and self:previewStatus(s.listened.path)
  local lx=x+10
  local innerW=w-20
  local projW=clamp(floor(innerW*0.30),108,280)
  if modern then projW=w<770 and floor(innerW*.42) or min(218,innerW//4) end
  local targW=modern and w<770 and innerW-projW-6 or clamp(floor(innerW*0.34),128,330)
  if status then targW=min(targW,innerW-projW-80) end
  local tagY=by+floor((bh2-7)/2)
  local function tag(name,at)
    if not modern then px(name,at,tagY,1,dim);return px_w(name,1) end
    local span=name=="PROJECT" and 65 or name=="PIN" and 32 or 56
    focus.label(self,name,at,by,span,bh2,13,dim,0,true,"lcd")
    return span
  end
  local pw=tag("PROJECT",lx)
  text(self,proj,lx+pw+5,by,projW-pw-5,bh2,ink,0)
  local tx=lx+projW+6
  -- Base the columns on the viewport so the scrollbar appearing while
  -- scanning cannot change how the current track is identified.
  local narrow=modern and w<560
  local compact=narrow and track
  local tw=tag(compact and self.lock and "PIN" or "TARGET",tx)
  local tcolor=track and (self.lock and gold or modern and focus.signal() or accent2) or dim
  -- WAIT and TIMEOUT share this line in a short dock. Keep the number
  -- outside the name so middle truncation never drops a digit of the target.
  if compact then
    local num=string.format("%02d",targetNum)
    local nw=#num*11
    focus.label(self,num,tx+tw+5,by,nw,bh2,14,tcolor,0,true,"lcd")
    tw=tw+nw+4
  end
  text(self,compact and targetName or target,tx+tw+5,by,targW-tw-5,bh2,tcolor,0)
  local hintX=tx+targW+6
  local hintW=(x+w-8)-hintX
  local hint
  if rec then
    hint="RECORDING - ADD AND LISTEN LOCKED"
  elseif queryEmpty then
    hint="TYPE TO SEARCH - UP/DOWN CHOOSE - ESC BACK"
  elseif not chosen then
    hint="UP/DOWN PRESELECT - ENTER CONFIRMS - ESC BACK"
  elseif chosen.kind=="TRACK" then
    hint="ENTER / GO: SELECT TRACK "..string.format("%02d",chosen.num)
  elseif chosen.kind=="FX" then
    if not track then hint="ENTER: NO TARGET TRACK"
    else hint="ENTER / + ADD: ADD FX TO TARGET TRACK "..string.format("%02d",targetNum) end
  else
    hint=(self.playingFile==chosen.path) and "ENTER / LISTEN: STOP PREVIEW" or "ENTER / LISTEN: AUDITION SAMPLE"
  end
  if status then
    focus.label(self,status,hintX,by,hintW,bh2,13,status=="WAIT" and focus.amber() or accent,1,true,"lcd")
  elseif modern and hintW>60 then
    local prompt=rec and "Recording  /  Preview locked" or
      queryEmpty and "Type to search     Esc  Back" or
      not chosen and "↑↓  Select     Enter  Confirm     Esc  Back" or
      chosen.kind=="TRACK" and "Enter  Select track" or
      chosen.kind=="FX" and (track and "Enter  Add to track "..targetNum or "Select a track to add FX") or
      self.playingFile==chosen.path and "Enter  Stop preview" or "Enter  Listen"
    focus.label(self,prompt,hintX,by,hintW,bh2,13,rec and CORAL or dim,1)
  elseif not modern then
    text(self,hint,hintX,by,hintW,bh2,rec and CORAL or dim,0)
  end
  local seen,previousRows=s.drawn,s.hits.rows
  s.drawn={project=proj,target=target,hint=hint,editing=editing,recording=rec,groups=queryEmpty and {} or s.counts,
           query=q,open=s.open,proj=self.proj,track=track,guid=track and r.GetTrackGUID and r.GetTrackGUID(track),
           fx=chosen and chosen.kind=="FX" and chosen.label}

  -- Result list: TRACKS -> FX -> SAMPLES with one shared highlight.
  local listX=x+3
  local listW=w-6
  s.hits.player=nil
  local basket
  if modern and not queryEmpty and (not s.group or s.group=="SAMPLES") and #s.samples>0 then
    basket=self:projectBasket()
    if roomForPlayer then
      listBottom=listBottom-35
      if player(self,s,basket,listX+3,listBottom+3,listW-6,seen) then return end
    end
  end
  local listH=max(12,listBottom-listY)
  local lines=s.lines or {}
  local nlines=#lines
  local rowH=listH>=72 and 24 or clamp(floor(listH/2),14,24)
  if modern and listH>=84 then rowH=clamp(listH//7,s.hits.player and 18 or 23,34) end
  local vis=max(1,floor(listH/rowH))
  if vis~=s.visRows then
    s.visRows=vis
    ensureVisible(s)
  end
  local maxOff=max(0,nlines-vis)
  if s.offset<0 then s.offset=0 elseif s.offset>maxOff then s.offset=maxOff end
  local off=s.offset
  local needsBar=nlines>vis
  local barW=needsBar and 12 or 0
  local rowW=listW-barW-2
  s.hits.list={x=listX,y=listY,w=listW,h=listH,rowH=rowH,rows=vis}
  s.hits.rows={}
  s.view={x=x,w=w,width=width,height=height,wide=wide,listY=listY,listH=listH,rowH=rowH,rows=vis,lines=nlines,offset=off}
  if self:hit(listX,listY,listW,listH) and self.wheel~=0 and nlines>vis then
    local stride=self.shift and vis or max(1,floor(abs(self.wheel)/120+.5))
    local target=clamp(off+(self.wheel<0 and stride or -stride),0,maxOff)
    if target~=off then
      hit(self,s,"scroll",target)
      off=s.offset
      s.view.offset=off
    end
  end

  if queryEmpty then
    if modern then return launch(self,s,listX,listY,rowW,listH) end
    local cy=listY+floor(listH/2)
    if listH>=44 then
      text(self,"FIND ALL",listX,cy-21,rowW,18,accent,1)
      text(self,"Search tracks, plug-ins and samples in one place.",listX,cy,rowW,16,ink,1)
    end
    if listH>=84 then
      text(self,"Type above. UP/DOWN preselects without writing; ENTER confirms the highlighted result. ESC returns.",listX,cy+21,rowW,16,dim,1)
    end
  elseif nlines==0 then
    if modern and listH>=92 then
      local total=(s.trackTotal or 0)+(s.fxTotal or 0)+(s.sampleTotal or 0)
      local other=s.group and total>0
      local cy=listY+listH//2
      local msg=s.group and "No matches in "..s.group or "No matches"
      focus.label(self,msg,listX,cy-33,rowW,24,17,ink,.5,true)
      local caption=other and "SHOW ALL  "..total or "EDIT SEARCH"
      if focus.button(self,listX+(rowW-140)//2,cy+1,140,29,caption,caption,"light",false,14)==1 then
        if other then
          s.group,s.offset,s.pick=nil,0,nil
          rebuildLines(self,s)
        end
        self:globalEdit()
      end
      return
    end
    local msg=s.group and ("No matches in "..s.group.."   /   Try ALL") or "NO RESULTS"
    text(self,msg,listX,listY+floor(listH/2)-8,rowW,16,dim,1)
  else
    local btnH=min(modern and 26 or 19,rowH-3)
    local showKeys
    local function key(b,caption,tip,style,blocked)
      if modern and not showKeys then return idleAction(self,b,caption,blocked) end
      if modern then
        -- Keep row actions flat as the pointer crosses results. The
        -- transport at the bottom owns the raised play/stop key.
        return focus.flat(self,b.x,b.y,b.w,b.h,caption,tip,"ghost",caption=="STOP",blocked,14)
      end
      return self:key(b.x,b.y,b.w,b.h,caption,style,tip,blocked)
    end
    local ty=function(ry) return ry+floor((rowH-7)/2) end
    for ln=1,vis do
      local line=lines[off+ln]
      if not line then break end
      local ry=listY+(ln-1)*rowH
      if line.header then
        local gcol=line.key=="TRACKS" and accent or line.key=="FX" and gold or modern and focus.signal() or accent2
        rect(listX,ry,rowW,rowH-1,night.blue and C(26,53,91) or dark and C(44,45,74) or CREAM,modern and .64 or 1)
        if not modern then rect(listX,ry,3,rowH-1,gcol) end
        local cxp=listX+10
        local title
        if line.count then
          title=line.key.."  "..tostring(line.count)
          if line.shown and line.count>line.shown then title=title.." (+"..(line.count-line.shown).." MORE)" end
          if modern then
            local tw=min(rowW-14,px_w(title,1)*1.55+8)
            focus.label(self,title,cxp,ry,tw,rowH,14,line.count>0 and gcol or dim,0,true,"lcd")
            cxp=cxp+tw+5
          else
            px(title,cxp,ty(ry),1,line.count>0 and gcol or dim)
            cxp=cxp+px_w(title,1)+10
          end
        else
          px(line.key,cxp,ty(ry),1,gcol)
          cxp=cxp+px_w(line.key,1)+10
        end
        if line.note then
          if modern then focus.label(self,line.note,cxp,ry,listX+rowW-cxp-6,rowH,13,dim,0)
          else px("- "..line.note,cxp,ty(ry),1,dim) end
        end
      else
        local row=line.row
        local picked=s.pick==row.index
        local tip=row.kind=="TRACK" and (self.lock and row.track~=track and "UNPIN TO SWITCH" or "SELECT TRACK") or
          modern and row.kind=="FX" and (rec and "RECORDING / ADD LOCKED" or "SELECT FX / DRAG TO TRACK OR CHAIN GAP") or
          modern and row.kind=="SAMPLE" and (rec and "RECORDING / LISTEN LOCKED" or
            (self.playingFile==row.path and "STOP" or "PLAY").." / DRAG TO TRACK, ARRANGE OR BASKET") or
          row.kind=="FX" and ("CLICK: PRESELECT ONLY / + ADD OR ENTER WRITES  "..tostring(row.label)) or
          "CLICK: LISTEN / STOP / RIGHT: NO CHANGE"
        local hot=self:hit(listX+2,ry,rowW-2,rowH-1,tip)
        -- A scan can finish or the list can scroll under the pointer on
        -- this same frame. A different row must never inherit that click.
        if hot and self.left then
          local old=previousRows and previousRows[row.index]
          if not old or seen.proj~=self.proj or old.kind~=row.kind or old.row.y~=ry or
             old.row.w~=rowW or old.row.h~=rowH-1 or
             (row.kind=="TRACK" and (old.guid~=row.guid or old.num~=row.num)) or
             (row.kind=="FX" and old.label~=row.label) or
             (row.kind=="SAMPLE" and old.path~=row.path) then
            return changed(self,s,"RESULTS CHANGED")
          end
        end
        showKeys=picked or hot or (row.kind=="SAMPLE" and self.playingFile==row.path)
        if picked or hot then
          focus.rowTint(listX,ry,rowW,rowH-1,picked,hot)
        elseif ln%2==0 then
          rect(listX,ry,rowW,rowH-1,stripe)
        end
        local btnY=ry+floor((rowH-btnH)/2)
        if row.kind=="TRACK" then
          local btnW=modern and 49 or 42
          local btnX=listX+rowW-btnW-6
          local go={x=btnX,y=btnY,w=btnW,h=btnH,label="GO"}
          local fx,route
          local bsx=listX+10
          local color=self:validTrack(row.track) and get_track_color_rgb(row.track)
          if color then rect(bsx,ry+5,4,rowH-11,color) end
          local number=string.format("%02d",row.num)
          local current=track and row.track==track
          local nx=bsx+max(30,13+(narrow and #number*10 or px_w(number,1)))
          if narrow then
            if current then rect(listX,ry,4,rowH-1,gold) end
            focus.label(self,number,bsx+9,ry,nx-bsx-12,rowH,14,current and gold or dim,0,true,"lcd")
          else px(number,bsx+9,ty(ry),1,dim) end
          local markX=btnX-6
          if modern then
            route={x=btnX-72,y=btnY,w=68,h=btnH}
            fx={x=route.x-46,y=btnY,w=42,h=btnH}
            markX=fx.x-6
            local blocked=self.lock and row.track~=track
            if key(fx,"FX","OPEN TRACK FX CHAIN","light",blocked)==1 then
              return self:openSearchPage(2,row)
            end
            if key(route,"ROUTE","OPEN TRACK ROUTING","light",blocked)==1 then
              return self:openSearchPage(3,row)
            end
          end
          if current and not narrow then
            local tag=self.lock and "PIN" or "TARGET"
            local mw=px_w(tag,1)
            px(tag,markX-mw,ty(ry),1,gold)
            markX=markX-mw-8
          end
          text(self,row.name,nx,ry,max(10,markX-nx),rowH,picked and selcolor or ink,0)
          if key(go,"GO","SELECT TRACK "..string.format("%02d",row.num),"light")==1 then
            hit(self,s,"go",row)
            return
          end
          s.hits.rows[row.index]={kind="TRACK",index=row.index,name=row.name,num=row.num,guid=row.guid,
            button=go,fx=fx,route=route,row={x=listX,y=ry,w=rowW,h=rowH-1}}
          if hot and self.left and self.x<(fx and fx.x or btnX) then
            hit(self,s,"row",row)
            return
          end
        elseif row.kind=="FX" then
          local btnW=modern and 72 or 54
          local btnX=listX+rowW-btnW-6
          local fmtW=44
          local fxr=listX+8
          local badgeH=min(16,rowH-1)
          rect(fxr,ry+(rowH-badgeH)//2,fmtW,badgeH,night.blue and C(31,52,80) or dark and C(47,46,61) or CREAM)
          if narrow then
            focus.label(self,row.format or "FX",fxr,ry,fmtW,rowH,13,row.inst and gold or dim,.5,true,"lcd")
          else px_c(row.format or "FX",fxr+fmtW//2,ty(ry),1,row.inst and gold or dim) end
          local unnamed=not row.maker or row.maker=="" or row.maker=="OTHER"
          local makerW=narrow and unnamed and 0 or clamp(floor(rowW*0.20),52,150)
          local makerX=btnX-8-makerW
          local kindW=rowW>=720 and 64 or 0
          local kindX=makerX-4-kindW
          local nameX=fxr+fmtW+8
          local nameW=(kindW>0 and kindX or makerX)-nameX-6
          text(self,row.name,nameX,ry,nameW,rowH,picked and selcolor or ink,0)
          text(self,row.maker or "",makerX,ry,makerW,rowH,dim,2)
          if kindW>0 then text(self,row.category or "",kindX,ry,kindW,rowH,dim,2) end
          local blocked=rec or not track
          local btip=blocked and (rec and "RECORDING / ADD LOCKED" or "NO TARGET TRACK / ADD LOCKED") or
            ("ADD TO TARGET TRACK: "..tostring(row.label))
          if blocked then self:hit(btnX,btnY,btnW,btnH,btip) end
          local add={x=btnX,y=btnY,w=btnW,h=btnH,label="+ ADD",disabled=blocked}
          local bk=key(add,"+ ADD",btip,blocked and "dim" or modern and not hot and not picked and "light" or "mint",blocked)
          if bk==1 then
            hit(self,s,"add",row,seen)
            return
          end
          s.hits.rows[row.index]={kind="FX",index=row.index,name=row.name,label=row.label,format=row.format,maker=row.maker,
            button=add,row={x=listX,y=ry,w=rowW,h=rowH-1}}
          if hot and self.left and self.x<btnX then
            hit(self,s,"row",row)
            return
          end
        else
          local btnW=modern and 72 or 60
          local btnX=listX+rowW-btnW-6
          local dir,keep
          if modern then
            dir={x=btnX-55,y=btnY,w=51,h=btnH}
            local kw=rowW<520 and 31 or 66
            keep={x=dir.x-kw-4,y=btnY,w=kw,h=btnH}
            local slot=keptIn(basket,row.path)
            if slot then
              slotBadge(self,keep,slot,true)
              self:hit(keep.x,keep.y,keep.w,keep.h,"IN BASKET / SLOT "..slot)
            elseif key(keep,kw==31 and "+" or "+ KEEP","SAVE IN PROJECT BASKET WITHOUT PLAYING","light",rec)==1 then
              return self:keepFile(row)
            end
            if key(dir,"DIR","REVEAL IN SAMPLES / BACK RETURNS","light")==1 then
              return self:openSearchPage(4,row)
            end
          end
          local srow=listX+8
          local catW=rowW>=560 and 58 or 0
          if catW>0 then
            if modern then
              focus.label(self,row.category or "OTHER",srow,ry,catW,rowH,13,dim,.5,true,"lcd")
            else
              rect(srow,ry+floor((rowH-16)/2),catW,16,night.blue and C(31,52,80) or dark and C(47,46,61) or CREAM)
              text(self,row.category or "OTHER",srow,ry,catW,rowH,dim,1)
            end
          end
          local nameX=srow+catW+(catW>0 and 6 or 0)
          local endX=keep and keep.x or btnX
          local relW=clamp(floor(rowW*0.24),60,230)
          -- On a narrow screen a root slash used a quarter of the row,
          -- enough to hide the take number. Keep real subfolders legible.
          if narrow then
            relW=row.rel and row.rel~="" and min(relW,max(56,endX-nameX-140)) or 0
          end
          local showKind=not modern or rowW>=650
          local relX=endX-8-relW-(showKind and 49 or 0)
          local kind=row.soundKind or row.ext or ""
          local rel=(row.rel and row.rel~="") and row.rel or "/"
          text(self,row.name,nameX,ry,max(10,relX-nameX-4),rowH,picked and selcolor or ink,0)
          text(self,rel,relX,ry,relW,rowH,dim,2)
          local kindX=relX+relW+6
          if showKind then text(self,kind,kindX,ry,max(10,endX-6-kindX),rowH,dim,0) end
          local playing=self.playingFile==row.path
          if playing and modern then rect(listX,ry,4,rowH-1,self:previewStatus(row.path) and focus.amber() or accent2) end
          local btip=playing and "STOP PREVIEW" or "AUDITION SAMPLE / PREVIEW ONLY"
          if rec then self:hit(btnX,btnY,btnW,btnH,"RECORDING / LISTEN LOCKED") end
          local listen={x=btnX,y=btnY,w=btnW,h=btnH,label=playing and "STOP" or "LISTEN",disabled=rec}
          local bk=key(listen,listen.label,btip,playing and "rose" or rec and "dim" or "light",rec)
          if bk==1 then
            hit(self,s,"listen",row)
            return
          end
          s.hits.rows[row.index]={kind="SAMPLE",index=row.index,name=row.name,path=row.path,rel=row.rel,
            category=row.category,button=listen,dir=dir,keep=keep,
            row={x=listX,y=ry,w=rowW,h=rowH-1}}
          if hot and self.left and self.x<endX then
            hit(self,s,"row",row)
            return
          end
        end
      end
    end
  end

  if needsBar then
    local bx=listX+rowW+1
    local thumbH=max(10,floor(listH*vis/nlines))
    local travel=listH-thumbH
    local bty=listY+(maxOff>0 and floor(off*travel/maxOff+.5) or 0)
    focus.scroll(bx,listY,barW-2,listH,bty,thumbH)
    if self:hit(bx,listY,barW,listH,"CLICK: JUMP IN RESULTS") and self.left and self.wheel==0 then
      local rel=clamp((self.y-listY-thumbH/2)/max(1,travel),0,1)
      hit(self,s,"scroll",floor(rel*maxOff+.5))
    end
  end
end

ui.register{id="GLOBAL_SEARCH",title="FIND ALL",slot="embedded",state=init,draw=draw,hit=hit}
end)()
