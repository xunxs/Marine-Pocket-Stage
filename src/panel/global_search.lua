-- S03: one collapsible search across tracks, installed FX and indexed
-- samples. It reuses S02's inline editor, S01's FX matching and D01's cached
-- index rows. Preselecting (highlight, wheel, hover) never writes; only the
-- highlighted row's Enter / GO / LISTEN / + ADD button acts on the project.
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
    return string.format("%s%02d  %s",self.lock and "PIN  " or "",num,label),tr,num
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

local function rebuildLines(self,s)
  local lines,items={},{}
  s.lines,s.flat=lines,items
  if trim(s.query)=="" then return end
  local function group(key,rows,total,note)
    rows=rows or {}
    lines[#lines+1]={header=true,key=key,count=total or #rows,shown=#rows,note=note}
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
  if idx.build then
    return (st.phase=="refreshing" and "REFRESH " or "INDEX ")..floor((st.progress or 0)*100+.5).."%"
  end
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
  return self:sampleIndexReset(root)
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
  local note=indexNote(self)
  if not scan.complete then note=note or "SCANNING" end
  s.sampleNote=note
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
  if scan.complete then s.sampleNote=indexNote(self) or nil
  elseif indexNote(self) then s.sampleNote=indexNote(self) end
  return total~=beforeTotal or scan.complete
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
  -- TRACKS: every word must appear in the track name, number or #number.
  local tracks,total={},0
  local count=r.CountTracks and r.CountTracks(0) or 0
  for i=0,count-1 do
    local t=r.GetTrack(0,i)
    if t then
      local label=self:trackLabel(t)
      local num=floor(get_tr_num(t,"IP_TRACKNUMBER",i+1))
      if num<1 then num=i+1 end
      local hay=label:lower().." #"..num.." "..string.format("%02d",num)
      local ok=true
      for j=1,#words do
        local w=words[j]
        local pass=hay:find(w,1,true)~=nil
        if not pass then
          local nw=tonumber(w:match("^#(%d+)$"))
          if nw and nw==num then pass=true end
        end
        if not pass then ok=false;break end
      end
      if ok then
        total=total+1
        if #tracks<MAX_T then tracks[#tracks+1]={kind="TRACK",name=label,num=num,track=t} end
      end
    end
  end
  s.tracks,s.trackTotal=tracks,total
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
  if s.open and fit.rackH<=0 then self:globalCollapse(); return end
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
    if scanBad then s.scan=nil end
    ensureScan(self,s)
    rebuildLines(self,s)
    dirty=true
  end
  if stepScan(self,s,now) then
    rebuildLines(self,s)
    dirty=true
  elseif not s.scan then
    local note=s.sampleNote
    ensureScan(self,s)
    if s.sampleNote~=note then rebuildLines(self,s); dirty=true end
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
  if not self:validTrack(row.track) then return self:notice("TRACK CHANGED") end
  self:chooseTrack(row.track,false)
end

function work:globalAddFX(s,row)
  if not row or row.kind~="FX" then return end
  if recording() then return self:notice("RECORDING") end
  local tr=self:target()
  if not self:validTrack(tr) then return self:notice(self.lock and "PIN TRACK MISSING" or "SELECT A TRACK") end
  if not row.label or row.label=="" then return end
  self:insertFromLibrary(tr,row.label)
  if self.msg and tostring(self.msg):sub(1,8)=="FX ADDED" then
    -- One confirmed add per gesture: drop the highlight so a repeated Enter
    -- cannot insert a second copy by accident.
    s.pick=nil
    s.trackIndex=nil
    s.fxCatalog=nil
  end
  self.rackNext=nil
end

function work:globalListen(s,row)
  if not row or row.kind~="SAMPLE" or not row.path then return end
  if recording() then return self:notice("RECORDING") end
  if self.playingFile==row.path then
    -- LISTEN toggles: the row button becomes STOP while this file plays.
    self:stopSample()
    s.audition=nil
    self.rackNext=nil
    return
  end
  self:listen(row,0)
  if self.playingFile==row.path then s.audition=true end
  self.rackNext=nil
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
  if fit.rackH<=0 then self:notice("PULL DOCK TALLER FOR FIND ALL"); return nil end
  self:parkRack()
  self:stopSample()
  if self.compare then self:cancelMix() end
  if self.endTrackListen then self:endTrackListen() end
  s.open=true
  s.pick=nil
  s.offset=0
  s.scan=nil
  s.samples={}
  s.sampleTotal=0
  s.audition=nil
  s.fxTried=nil
  s.hits={}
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
    s.audition=nil
    s.open=false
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
  if fit.rackH<=0 or fit.rackW<926 then return false end
  local s=self.pageStates and self.pageStates.GLOBAL_SEARCH
  local open=s and s.open
  local t2x=28+px_w(night.on and "MIDNIGHT" or "HOT DEBUT !!!",2)+9
  local endX=t2x+px_w("MARINE // POCKET STAGE",1)
  if not fit.shortTitle then endX=endX+8+px_w("V5.0.1",1) end
  local bx,by,bw,bh=endX+14,4,80,19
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
  frame(bx+8,by+5,8,8,ink,1,2)
  for i=0,2 do rect(bx+14+i,by+12+i,2,2,ink) end
  px("FIND ALL",bx+23,by+6,1,ink)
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

local function hit(self,s,action,v)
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
    self:globalSearchApply("")
  elseif action=="scroll" then
    local vis=s.visRows or 6
    s.offset=clamp(floor(tonumber(v) or 0),0,max(0,#(s.lines or {})-vis))
  elseif action=="pick" then
    if v and v.index then s.pick=v.index; ensureVisible(s) end
  elseif action=="row" then
    activate(self,s,v,false)
  elseif action=="go" then
    activate(self,s,v,true)
  elseif action=="add" then
    self:globalAddFX(s,v)
  elseif action=="listen" then
    self:globalListen(s,v)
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
  local paper=dark and C(30,36,57) or CREAM_L
  local stripe=dark and C(35,43,66) or CREAM
  local accent=dark and PINK or RASPBERRY
  local accent2=dark and MINT or INDIGO
  local gold=dark and YELLOW or C(185,109,28)
  local selcolor=dark and PINK_L or C(135,39,82)
  local rec=recording()
  local target,track,targetNum=targetInfo(self)
  local proj=projectLabel()
  local q=s.query or ""
  local editing=self:searchEditing("global")
  local queryEmpty=trim(q)==""

  rect(x,260,w,height-8,line)
  rect(x+1,261,w-2,height-10,paper)
  rect(x+2,262,w-4,29,stripe)

  -- Row A: close, title, inline field, clear.
  local ay=265
  s.hits.close={x=x+6,y=ay+1,w=32,h=25}
  if focus.expandButton(self,x+6,ay+1,true,"CLOSE FIND ALL / ESC") then
    hit(self,s,"close")
    return
  end
  local titleX=x+44
  px("FIND ALL",titleX,ay+8,1,accent)
  local fieldX=titleX+58
  local edgeR=x+w-8
  local clearW=(q~="" or editing) and 24 or 0
  local fieldW=edgeR-fieldX-(clearW>0 and clearW+3 or 0)
  local fy=ay+1
  local fh=24
  if clearW>0 then
    s.hits.clear={x=edgeR-clearW,y=fy,w=clearW,h=fh}
    if self:key(edgeR-clearW,fy,clearW,fh,"X","rose","CLEAR QUERY")==1 then
      hit(self,s,"clear")
      return
    end
  end
  local hotField=self:hit(fieldX,fy,fieldW,fh,editing and "TYPE TO SEARCH / ENTER CONFIRM / ESC LEAVE INPUT" or
    "SEARCH TRACKS / FX / SAMPLES / SHIFT: DIALOG / RIGHT: CLEAR")
  rect(fieldX,fy,fieldW,fh,editing and accent or line)
  rect(fieldX+1,fy+1,fieldW-2,fh-2,dark and night.bg or WHITE)
  local placeholder="Search tracks, FX, samples..."
  local shown=editing and self:searchDisplay("global",q,placeholder) or (q~="" and q or placeholder)
  text(self,shown,fieldX+6,fy,fieldW-12,fh,(q~="" or editing) and ink or dim,0)
  s.hits.field={x=fieldX,y=fy,w=fieldW,h=fh}
  if hotField and self.left and self:same() then
    if self.shift then hit(self,s,"dialog") else hit(self,s,"edit") end
    return
  end
  if hotField and self.right and q~="" then
    hit(self,s,"clear")
    return
  end

  -- Row B: the project and target track are always visible.
  rect(x+2,293,w-4,1,line)
  local by,bh2=295,16
  local lx=x+10
  local innerW=w-20
  local projW=clamp(floor(innerW*0.30),108,280)
  local targW=clamp(floor(innerW*0.34),128,330)
  local tagY=by+floor((bh2-7)/2)
  px("PROJECT",lx,tagY,1,dim)
  local pw=px_w("PROJECT",1)
  text(self,proj,lx+pw+5,by,projW-pw-5,bh2,ink,0)
  local tx=lx+projW+6
  px("TARGET",tx,tagY,1,dim)
  local tw=px_w("TARGET",1)
  local tcolor=track and (self.lock and gold or accent2) or dim
  text(self,target,tx+tw+5,by,targW-tw-5,bh2,tcolor,0)
  local hintX=tx+targW+6
  local hintW=(x+w-8)-hintX
  local chosen=s.pick and s.flat and s.flat[s.pick]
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
  text(self,hint,hintX,by,hintW,bh2,rec and CORAL or dim,0)
  s.drawn={project=proj,target=target,hint=hint,editing=editing,recording=rec,groups={},
           query=q,open=s.open}

  -- Result list: TRACKS -> FX -> SAMPLES with one shared highlight.
  local listX=x+3
  local listW=w-6
  local listY=314
  local listBottom=260+height-11
  local listH=max(12,listBottom-listY)
  local lines=s.lines or {}
  local nlines=#lines
  local rowH=listH>=72 and 24 or clamp(floor(listH/2),14,24)
  local vis=max(1,floor(listH/rowH))
  s.visRows=vis
  local maxOff=max(0,nlines-vis)
  if s.offset<0 then s.offset=0 elseif s.offset>maxOff then s.offset=maxOff end
  local off=s.offset
  local needsBar=nlines>vis
  local barW=needsBar and 12 or 0
  local rowW=listW-barW-2
  s.hits.list={x=listX,y=listY,w=listW,h=listH,rowH=rowH,rows=vis}
  s.hits.rows={}
  s.view={x=x,w=w,width=width,height=height,wide=wide,listY=listY,listH=listH,rowH=rowH,rows=vis,lines=nlines,offset=off}
  for i=1,nlines do
    local hl=lines[i]
    if hl.header then s.drawn.groups[hl.key]=hl.count end
  end
  if self:hit(listX,listY,listW,listH) and self.wheel~=0 and nlines>vis then
    local stride=self.shift and vis or max(1,floor(abs(self.wheel)/120+.5))
    local target=clamp(off+(self.wheel<0 and stride or -stride),0,maxOff)
    if target~=off then
      hit(self,s,"scroll",target)
      off=s.offset
    end
  end

  if queryEmpty then
    local cy=listY+floor(listH/2)
    if listH>=44 then
      text(self,"FIND ALL",listX,cy-21,rowW,18,accent,1)
      text(self,"Search tracks, plug-ins and samples in one place.",listX,cy,rowW,16,ink,1)
    end
    if listH>=84 then
      text(self,"Type above. UP/DOWN preselects without writing; ENTER confirms the highlighted result. ESC returns.",listX,cy+21,rowW,16,dim,1)
    end
  elseif nlines==0 then
    text(self,"NO RESULTS",listX,listY+floor(listH/2)-8,rowW,16,dim,1)
  else
    local btnH=min(19,rowH-3)
    local ty=function(ry) return ry+floor((rowH-7)/2) end
    for ln=1,vis do
      local line=lines[off+ln]
      if not line then break end
      local ry=listY+(ln-1)*rowH
      if line.header then
        local gcol=line.key=="TRACKS" and accent or line.key=="FX" and gold or accent2
        rect(listX,ry,rowW,rowH-1,dark and C(42,49,73) or stripe)
        rect(listX,ry,3,rowH-1,gcol)
        local cxp=listX+10
        local title
        if line.count then
          title=line.key.."  "..tostring(line.count)
          if line.shown and line.count>line.shown then title=title.." (+"..(line.count-line.shown).." MORE)" end
          px(title,cxp,ty(ry),1,line.count>0 and gcol or dim)
          cxp=cxp+px_w(title,1)+10
        else
          px(line.key,cxp,ty(ry),1,gcol)
          cxp=cxp+px_w(line.key,1)+10
        end
        if line.note then px("- "..line.note,cxp,ty(ry),1,dim) end
      else
        local row=line.row
        local picked=s.pick==row.index
        local tip=row.kind=="TRACK" and "CLICK: SELECT TRACK / ENTER: SELECT" or
          row.kind=="FX" and ("CLICK: PRESELECT ONLY / + ADD OR ENTER WRITES  "..tostring(row.label)) or
          "CLICK: LISTEN / STOP / RIGHT: NO CHANGE"
        local hot=self:hit(listX+2,ry,rowW-2,rowH-1,tip)
        if picked then
          rect(listX,ry,rowW,rowH-1,dark and C(83,53,86) or PINK_LL)
          rect(listX,ry,3,rowH-1,accent)
        elseif hot then
          rect(listX,ry,rowW,rowH-1,dark and night.key or C(231,225,253))
        elseif ln%2==0 then
          rect(listX,ry,rowW,rowH-1,stripe)
        end
        local btnY=ry+floor((rowH-btnH)/2)
        if row.kind=="TRACK" then
          local btnW=42
          local btnX=listX+rowW-btnW-6
          local bsx=listX+10
          rect(bsx,ry+floor((rowH-9)/2),4,9,get_track_color_rgb(row.track) or accent)
          px(string.format("%02d",row.num),bsx+9,ty(ry),1,dim)
          local markX=btnX-6
          if track and row.track==track then
            local tag=self.lock and "PIN" or "TARGET"
            local mw=px_w(tag,1)
            px(tag,markX-mw,ty(ry),1,gold)
            markX=markX-mw-8
          end
          local nx=bsx+30
          text(self,row.name,nx,ry,max(10,markX-nx),rowH,picked and selcolor or ink,0)
          if self:key(btnX,btnY,btnW,btnH,"GO","light","SELECT TRACK "..string.format("%02d",row.num))==1 then
            hit(self,s,"go",row)
            return
          end
          s.hits.rows[row.index]={kind="TRACK",index=row.index,name=row.name,num=row.num,
            button={x=btnX,y=btnY,w=btnW,h=btnH,label="GO"},row={x=listX,y=ry,w=rowW,h=rowH-1}}
          if hot and self.left and self.x<btnX then
            hit(self,s,"row",row)
            return
          end
        elseif row.kind=="FX" then
          local btnW=54
          local btnX=listX+rowW-btnW-6
          local fmtW=44
          local fxr=listX+8
          rect(fxr,ry+floor((rowH-16)/2),fmtW,16,dark and C(47,46,61) or CREAM)
          px_c(row.format or "FX",fxr+fmtW//2,ty(ry),1,row.inst and gold or dim)
          local makerW=clamp(floor(rowW*0.20),52,150)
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
          local bk=self:key(btnX,btnY,btnW,btnH,"+ ADD",blocked and "dim" or "mint",btip,blocked)
          if bk==1 then
            hit(self,s,"add",row)
            return
          end
          s.hits.rows[row.index]={kind="FX",index=row.index,name=row.name,label=row.label,format=row.format,maker=row.maker,
            button={x=btnX,y=btnY,w=btnW,h=btnH,label="+ ADD",disabled=blocked},row={x=listX,y=ry,w=rowW,h=rowH-1}}
          if hot and self.left and self.x<btnX then
            hit(self,s,"row",row)
            return
          end
        else
          local btnW=60
          local btnX=listX+rowW-btnW-6
          local srow=listX+8
          local catW=rowW>=560 and 58 or 0
          if catW>0 then
            rect(srow,ry+floor((rowH-16)/2),catW,16,dark and C(47,46,61) or CREAM)
            text(self,row.category or "OTHER",srow,ry,catW,rowH,dim,1)
          end
          local nameX=srow+catW+(catW>0 and 6 or 0)
          local relW=clamp(floor(rowW*0.24),60,230)
          local relX=btnX-8-relW-44
          local kind=row.soundKind or row.ext or ""
          local rel=(row.rel and row.rel~="") and row.rel or "/"
          text(self,row.name,nameX,ry,max(10,relX-nameX-4),rowH,picked and selcolor or ink,0)
          text(self,rel,relX,ry,relW,rowH,dim,2)
          local kindX=relX+relW+6
          text(self,kind,kindX,ry,max(10,btnX-6-kindX),rowH,dim,0)
          local playing=self.playingFile==row.path
          local btip=playing and "STOP PREVIEW" or "AUDITION SAMPLE / PREVIEW ONLY"
          if rec then self:hit(btnX,btnY,btnW,btnH,"RECORDING / LISTEN LOCKED") end
          local bk=self:key(btnX,btnY,btnW,btnH,playing and "STOP" or "LISTEN",
            playing and "rose" or (rec and "dim" or "light"),btip,rec)
          if bk==1 then
            hit(self,s,"listen",row)
            return
          end
          s.hits.rows[row.index]={kind="SAMPLE",index=row.index,name=row.name,path=row.path,rel=row.rel,
            category=row.category,button={x=btnX,y=btnY,w=btnW,h=btnH,label=playing and "STOP" or "LISTEN",disabled=rec},
            row={x=listX,y=ry,w=rowW,h=rowH-1}}
          if hot and self.left and self.x<btnX then
            hit(self,s,"row",row)
            return
          end
        end
      end
    end
  end

  if needsBar then
    local bx=listX+rowW+1
    rect(bx,listY,barW-2,listH,dark and night.bg or CREAM_D)
    local thumbH=max(10,floor(listH*vis/nlines))
    local travel=listH-thumbH
    local bty=listY+(maxOff>0 and floor(off*travel/maxOff+.5) or 0)
    rect(bx+1,bty,barW-4,thumbH,dark and C(116,128,174) or C(156,136,196))
    if self:hit(bx,listY,barW,listH,"CLICK: JUMP IN RESULTS") and self.left and self.wheel==0 then
      local rel=clamp((self.y-listY-thumbH/2)/max(1,travel),0,1)
      hit(self,s,"scroll",floor(rel*maxOff+.5))
    end
  end
end

ui.register{id="GLOBAL_SEARCH",title="FIND ALL",slot="embedded",state=init,draw=draw,hit=hit}
end)()
