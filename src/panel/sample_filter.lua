-- Sample metadata filters, per-path tag cache and per-machine manual tags.
-- Tree browsing, deep search and the starred list all resolve tags through
-- metaFor(path), so one file always shows the same BPM, key and bar count.
-- Manual tags are stored in ExtState (chunked pages); missing or corrupt
-- entries fall back to the parsed value without touching the library.
do
local r=reaper
local ns="MarinePocketStage4"
local floor,abs,min,max=math.floor,math.abs,math.min,math.max
local metaFields={"metaNearTol","metaBpmMin","metaBpmMax","metaBpmText","metaKey","metaKeyText",
                  "metaBars","metaBarsText","metaUnknown"}

local function trim(s)
  if type(s)~="string" then return "" end
  return (s:match("^%s*(.-)%s*$"))
end
local function normAcc(s)
  if type(s)~="string" then return nil end
  return (s:gsub("♯","#"):gsub("♭","b"))
end
local function fmtNum(v)
  if not v then return "" end
  if abs(v-floor(v+.5))<1e-9 then return tostring(floor(v+.5)) end
  local s=string.format("%.2f",v):gsub("0+$",""):gsub("%.$","")
  return s
end
local function keyLabel(root,mode)
  if not root then return nil end
  return root..(mode=="minor" and "m" or "")
end
local function clipChars(s,n)
  if #s>n then return s:sub(1,n-2)..".." end
  return s
end

-- Accept F#m, F# min, Db minor, D小调, Dbmaj, Am, C. Root-only inputs return
-- mode=nil; manual tags treat them as major, key filters as any mode.
local function parseKeyText(text)
  local s=trim(text)
  if s=="" then return nil end
  s=normAcc(s)
  local letter,acc,rest=s:match("^([A-Ga-g])([#b]?)(.*)$")
  if not letter then return nil end
  rest=trim(rest):lower()
  local mode
  if rest=="" then mode=nil
  elseif rest=="m" or rest=="min" or rest=="minor" or rest=="小调" then mode="minor"
  elseif rest=="maj" or rest=="major" or rest=="大调" then mode="major"
  else return nil end
  return letter:upper()..acc,mode
end
local function manualKey(text)
  local root,mode=parseKeyText(text)
  if not root then return nil end
  mode=mode or "major"
  return {root=root,mode=mode,label=keyLabel(root,mode)}
end
local function parseKeyFilter(text)
  local s=trim(text)
  if s=="" then return {clear=true} end
  local lower=s:lower()
  if lower=="m" or lower=="min" or lower=="minor" or s=="小调" then
    return {mode="minor",text="m"}
  elseif lower=="maj" or lower=="major" or s=="大调" then
    return {mode="major",text="maj"}
  end
  local root,mode=parseKeyText(s)
  if not root then return nil end
  return {root=root,mode=mode,text=keyLabel(root,mode) or root}
end

local function parseBpmRange(text)
  local s=trim(text)
  if s=="" then return {clear=true} end
  s=s:gsub("～","~"):gsub("—","-"):gsub("–","-"):gsub("%.%.-","-")
  s=s:gsub("%s+","")
  local function valid(v) return v and v>=20 and v<=400 end
  local a,b=s:match("^(%d+%.?%d*)%-(%d+%.?%d*)$")
  if a then
    a,b=tonumber(a),tonumber(b)
    if not valid(a) or not valid(b) or a>b then return nil end
    return {min=a,max=b}
  end
  a=s:match("^(%d+%.?%d*)%-$")
  if a then
    a=tonumber(a)
    if not valid(a) then return nil end
    return {min=a}
  end
  b=s:match("^%-(%d+%.?%d*)$")
  if b then
    b=tonumber(b)
    if not valid(b) then return nil end
    return {max=b}
  end
  a=s:match("^=(%d+%.?%d*)$") or s:match("^(%d+%.?%d*)$")
  if a then
    a=tonumber(a)
    if not valid(a) then return nil end
    return {min=a,max=a}
  end
  return nil
end
local function bpmRangeLabel(d)
  if not d then return "BPM" end
  if d.min and d.max then
    if abs(d.min-d.max)<1e-9 then return "="..fmtNum(d.min) end
    return fmtNum(d.min).."-"..fmtNum(d.max)
  elseif d.min then return fmtNum(d.min).."-"
  else return "-"..fmtNum(d.max) end
end

local function parseBarsFilter(text)
  local s=trim(text)
  if s=="" then return {clear=true} end
  s=s:gsub("，",","):gsub("；",","):gsub(";",","):gsub("/",","):gsub("%s+","")
  local function valid(v) return v and v>=1 and v<=1024 end
  local op,v=s:match("^([<>]=?)(%d+)$")
  if op then
    v=tonumber(v)
    if not valid(v) then return nil end
    return {op=op,v=v,text=op..v}
  end
  local a,b=s:match("^(%d+)%-(%d+)$")
  if a then
    a,b=tonumber(a),tonumber(b)
    if not valid(a) or not valid(b) or a>b then return nil end
    return {lo=a,hi=b,text=a.."-"..b}
  end
  if s:match("^%d+$") then
    local v=tonumber(s)
    if not valid(v) then return nil end
    return {lo=v,hi=v,text=tostring(v)}
  end
  if s:match("^%d+,%d+") then
    local set={}
    for part in s:gmatch("%d+") do
      local v=tonumber(part)
      if not valid(v) then return nil end
      set[v]=true
    end
    return {set=set,text=s}
  end
  return nil
end

function work:projectTempo()
  local bpm
  if r.TimeMap_GetTimeSigAtTime then
    local pos=r.GetCursorPosition and r.GetCursorPosition() or 0
    local ok,_,_,tp=pcall(r.TimeMap_GetTimeSigAtTime,0,pos)
    if ok then bpm=tonumber(tp) end
  end
  if not bpm or bpm<=0 then
    if r.Master_GetTempo then
      local ok,v=pcall(r.Master_GetTempo)
      if ok then bpm=tonumber(v) end
    end
  end
  if not bpm or bpm<=0 then bpm=120 end
  return bpm
end

-- Local manual tags, persisted per user (never in the project or library).
function work:metaEnsureFixes()
  if self.metaFix then return self.metaFix end
  local fixes={}
  local pages=tonumber(r.GetExtState(ns,"sampleMetaPages")) or 0
  if pages<0 then pages=0 end
  if pages>4096 then pages=4096 end
  self.metaFixPages=pages
  for i=1,pages do
    local data=r.GetExtState(ns,"sampleMetaFix"..i)
    if type(data)=="string" then
      for line in data:gmatch("[^\r\n]+") do
        local path,b,k,ba=line:match("^([^\t]+)\t([^\t]*)\t([^\t]*)\t([^\t]*)$")
        if path and path~="" and not path:find("[\t\r\n]") then
          local fix={}
          local bv=tonumber(b)
          if bv and bv>=20 and bv<=400 then fix.bpm=bv end
          if k~="" then
            local mk=manualKey(k)
            if mk then fix.keyRoot,fix.keyMode=mk.root,mk.mode end
          end
          local bav=tonumber(ba)
          if bav and bav>=1 and bav<=1024 and bav==floor(bav) then fix.bars=bav end
          if fix.bpm or fix.keyRoot or fix.bars then fixes[path]=fix end
        end
      end
    end
  end
  self.metaFix=fixes
  return fixes
end

function work:metaSaveFixes()
  local fixes=self:metaEnsureFixes()
  local paths={}
  for path,fix in pairs(fixes) do
    if fix.bpm or fix.keyRoot or fix.bars then paths[#paths+1]=path end
  end
  table.sort(paths)
  local pages,bytes,n={},0,0
  for _,path in ipairs(paths) do
    local fix=fixes[path]
    local line=path.."\t"..(fix.bpm and fmtNum(fix.bpm) or "").."\t"..
               (fix.keyRoot and keyLabel(fix.keyRoot,fix.keyMode) or "").."\t"..
               (fix.bars and tostring(fix.bars) or "")
    if #line<=1800 and not line:find("[\r\n]") then
      if n==0 or bytes+1+#line>1800 then pages[#pages+1]={};n=n+1;bytes=0 end
      local page=pages[n]
      page[#page+1]=line
      bytes=bytes+#line+1
    end
  end
  local oldPages=self.metaFixPages or tonumber(r.GetExtState(ns,"sampleMetaPages")) or 0
  for i,page in ipairs(pages) do
    local key="sampleMetaFix"..i
    local value=table.concat(page,"\n")
    if r.GetExtState(ns,key)~=value then r.SetExtState(ns,key,value,true) end
  end
  for i=#pages+1,oldPages do r.DeleteExtState(ns,"sampleMetaFix"..i,true) end
  if #pages==0 then
    if oldPages>0 then r.DeleteExtState(ns,"sampleMetaPages",true) end
  else
    r.SetExtState(ns,"sampleMetaPages",tostring(#pages),true)
  end
  self.metaFixPages=#pages
end

local function autoKeyLabel(auto)
  local root=normAcc(auto and auto.keyRoot)
  if auto and auto.key and root and auto.keyMode then return keyLabel(root,auto.keyMode) end
end

-- Parse the automatic tags once for the D01 sample index. The index cache
-- keeps these values instead of the full parser tables, so indexing a large
-- library never grows metaCache file by file. metaBuilds still counts every
-- parse so the L02 acceptance check can compare cached re-filtering.
function work:metaParseAuto(path)
  local rel=path
  local root=self.libraryRoot
  if root and #root>0 and #path>#root and path:sub(1,#root)==root then rel=path:sub(#root+1) end
  local auto={}
  local mod=work.sampleMetadata
  if mod and mod.parse then
    local ok,res=pcall(mod.parse,rel)
    if ok and type(res)=="table" then auto=res end
  end
  self.metaBuilds=(self.metaBuilds or 0)+1
  return auto
end

function work:metaIndexMeta(path)
  local auto=self:metaParseAuto(path)
  if auto.bpm==nil and auto.key==nil and auto.bars==nil then return nil end
  local function conf(v) if v=="high" then return 1 elseif v=="medium" then return 2 elseif v=="low" then return 3 end end
  local function src(v) if v=="filename" then return 1 elseif v=="directory" then return 2 end end
  local c=auto.confidence or {}
  local s=auto.source or {}
  return {bpm=auto.bpm,key=autoKeyLabel(auto),bars=auto.bars,
          conf=conf(c.bpm) or conf(c.key) or conf(c.bars),
          src=src(s.bpm) or src(s.key) or src(s.bars)}
end

-- Index rows carry automatic tags only. Rebuild the same auto shape that the
-- parser returns so display, filters and manual edits stay identical when the
-- index was restored from its cache.
local function autoFromHint(row)
  local auto={source={},confidence={}}
  auto.bpm=tonumber(row.bpm)
  auto.bars=tonumber(row.bars)
  local key=row.key
  if type(key)=="string" and key~="" then
    local k=key:gsub("♯","#"):gsub("♭","b")
    local root,suffix=k:match("^([A-G][#b]?)(m?)$")
    if root then
      auto.keyRoot,auto.keyMode=root,suffix=="m" and "minor" or "major"
      auto.key=keyLabel(root,auto.keyMode)
    end
  end
  return auto
end

local function metaResolve(self,path,auto)
  self:metaEnsureFixes()
  local m={auto=auto,bpm=auto.bpm,bars=auto.bars,source={},confidence={},manual={}}
  if type(auto.source)=="table" then for k,v in pairs(auto.source) do m.source[k]=v end end
  if type(auto.confidence)=="table" then for k,v in pairs(auto.confidence) do m.confidence[k]=v end end
  local keyRoot=normAcc(auto.keyRoot)
  if auto.key and keyRoot and auto.keyMode then
    m.keyRoot,m.keyMode=keyRoot,auto.keyMode
    m.key=keyLabel(keyRoot,auto.keyMode)
    m.keyText=m.key
  end
  local fix=self.metaFix and self.metaFix[path]
  if fix then
    if fix.bpm then
      m.bpm=fix.bpm;m.manual.bpm=true;m.source.bpm="manual";m.confidence.bpm="manual"
    end
    if fix.keyRoot and fix.keyMode then
      m.keyRoot,m.keyMode=fix.keyRoot,fix.keyMode
      m.key=keyLabel(fix.keyRoot,fix.keyMode);m.keyText=m.key
      m.manual.key=true;m.source.key="manual";m.confidence.key="manual"
    end
    if fix.bars then
      m.bars=fix.bars;m.manual.bars=true;m.source.bars="manual";m.confidence.bars="manual"
    end
  end
  return m
end

function work:metaFor(path,hint)
  if type(path)~="string" or path=="" then return {source={},confidence={},manual={},auto={}} end
  self:metaEnsureFixes()
  self.metaCache=self.metaCache or {}
  local cached=self.metaCache[path]
  if cached then return cached end
  local auto
  if hint and rawget(hint,"_i")~=nil then auto=autoFromHint(hint)
  else auto=self:metaParseAuto(path) end
  local m=metaResolve(self,path,auto)
  self.metaCache[path]=m
  return m
end

-- Filters use the index row's automatic tags directly instead of caching a
-- full table for every candidate. Manual ExtState overrides still win.
function work:rowMeta(row)
  if not row then return nil end
  if rawget(row,"_i")~=nil then
    local path=row.path
    local cached=self.metaCache and self.metaCache[path]
    if cached then return cached end
    return metaResolve(self,path,autoFromHint(row))
  end
  return self:metaFor(row.path)
end

function work:metaTagText(path,row)
  local m=self:metaFor(path,row)
  local b=m.bpm and fmtNum(m.bpm) or "?"
  local k=m.keyText or "?"
  local ba=m.bars and (tostring(m.bars).."b") or "?"
  return b.." "..k.." "..ba
end
function work:metaTagManual(path,row)
  local m=self:metaFor(path,row)
  local f=m.manual or {}
  return (f.bpm or f.key or f.bars) and true or false
end

function work:metaBpmActive()
  return (self.metaNearTol or 0)>0 or self.metaBpmMin~=nil or self.metaBpmMax~=nil
end
function work:metaFilterActive()
  return self:metaBpmActive() or self.metaKey~=nil or self.metaBars~=nil
end

function work:keyMatchesFilter(m)
  local f=self.metaKey
  if not f then return true end
  if not m.keyRoot or not m.keyMode then return nil end
  if f.root and m.keyRoot~=f.root then return false end
  if f.mode and m.keyMode~=f.mode then return false end
  return true
end
function work:barsMatchesFilter(m)
  local f=self.metaBars
  if not f then return true end
  local b=m.bars
  if not b then return nil end
  b=floor(b+.5)
  if f.set then return f.set[b]==true end
  if f.op=="<=" then return b<=f.v elseif f.op=="<" then return b<f.v
  elseif f.op==">=" then return b>=f.v elseif f.op==">" then return b>f.v end
  if f.lo and b>=f.lo and b<=f.hi then return true end
  return false
end

function work:rowMatchesMeta(row)
  if not self:metaFilterActive() then return true end
  if not row or row.dir or not row.path then return true end
  local m=self:rowMeta(row)
  local unknownAllowed=self.metaUnknown~=false
  local tol=self.metaNearTol or 0
  if tol>0 then
    if m.bpm==nil then
      if not unknownAllowed then return false end
    else
      local target=self:projectTempo()
      if abs(m.bpm-target)>target*tol/100+1e-9 then return false end
    end
  end
  if self.metaBpmMin or self.metaBpmMax then
    if m.bpm==nil then
      if not unknownAllowed then return false end
    else
      if self.metaBpmMin and m.bpm<self.metaBpmMin-1e-9 then return false end
      if self.metaBpmMax and m.bpm>self.metaBpmMax+1e-9 then return false end
    end
  end
  if self.metaKey then
    local ok=self:keyMatchesFilter(m)
    if ok==nil then
      if not unknownAllowed then return false end
    elseif not ok then return false end
  end
  if self.metaBars then
    local ok=self:barsMatchesFilter(m)
    if ok==nil then
      if not unknownAllowed then return false end
    elseif not ok then return false end
  end
  return true
end

function work:metaApplyChange(keepOffset)
  self.rackNext=nil
  if not self.directory then return end
  local at=keepOffset and self.offsets[3] or nil
  self:fileFilter(self.fileQuery,true)
  if at then self.restoreOffset=at end
end

function work:resetMetaFilter()
  self.metaNearTol=0
  self.metaBpmMin,self.metaBpmMax,self.metaBpmText=nil,nil,nil
  self.metaKey,self.metaKeyText=nil,nil
  self.metaBars,self.metaBarsText=nil,nil
  self.metaUnknown=true
  self.projBpm=nil
end

function work:setMetaNear(tol)
  tol=tonumber(tol) or 0
  if tol~=0 and tol~=2 and tol~=5 then tol=0 end
  self.metaNearTol=tol
  if tol>0 then
    self.metaBpmMin,self.metaBpmMax,self.metaBpmText=nil,nil,nil
    self.projBpm=self:projectTempo()
  end
  self:metaApplyChange(false)
  return tol
end
function work:cycleMetaNear()
  local cur=self.metaNearTol or 0
  return self:setMetaNear(cur==0 and 2 or cur==2 and 5 or 0)
end
function work:clearMetaBpm()
  self.metaNearTol=0
  self.metaBpmMin,self.metaBpmMax,self.metaBpmText=nil,nil,nil
  self.projBpm=nil
  self:metaApplyChange(false)
end
function work:setMetaBpmRange(text)
  local parsed=parseBpmRange(text)
  if not parsed then self:notice("BPM RANGE 20-400");return false end
  if parsed.clear then
    self.metaNearTol=0
    self.metaBpmMin,self.metaBpmMax,self.metaBpmText=nil,nil,nil
    self.projBpm=nil
  else
    self.metaNearTol=0
    self.metaBpmMin,self.metaBpmMax,self.metaBpmText=parsed.min,parsed.max,bpmRangeLabel(parsed)
  end
  self:metaApplyChange(false)
  return true
end
function work:setMetaKeyFilter(text)
  local f=parseKeyFilter(text)
  if not f then self:notice("INVALID KEY");return false end
  if f.clear then self.metaKey,self.metaKeyText=nil,nil
  else self.metaKey,self.metaKeyText=f,f.text end
  self:metaApplyChange(false)
  return true
end
function work:setMetaBarsFilter(text)
  local f=parseBarsFilter(text)
  if not f then self:notice("BARS 1-1024");return false end
  if f.clear then self.metaBars,self.metaBarsText=nil,nil
  else self.metaBars,self.metaBarsText=f,f.text end
  self:metaApplyChange(false)
  return true
end
function work:setMetaUnknown(show)
  show=show and true or false
  if (self.metaUnknown~=false)==show then return show end
  self.metaUnknown=show
  if self:metaFilterActive() then self:metaApplyChange(false) else self.rackNext=nil end
  return show
end
function work:toggleMetaUnknown()
  return self:setMetaUnknown(not (self.metaUnknown~=false))
end
function work:clearMetaFilter()
  self:resetMetaFilter()
  if self.directory then self:metaApplyChange(false) end
end

function work:metaSnapshot()
  local t={}
  for _,k in ipairs(metaFields) do t[k]=self[k] end
  t.projBpm=self.projBpm
  return t
end
function work:metaRestore(t)
  if type(t)~="table" then return end
  for _,k in ipairs(metaFields) do self[k]=t[k] end
  self.projBpm=t.projBpm
end

-- Refresh only when the project tempo used by NEAR actually changed. Rows
-- come from the cached tree, so no folder is enumerated again.
function work:syncMetaTempo()
  if (self.metaNearTol or 0)<=0 then return end
  local bpm=self:projectTempo()
  local old=self.projBpm
  self.projBpm=bpm
  if old and abs(old-bpm)>0.005 then self:metaApplyChange(true) end
end

function work:metaLabels()
  local bpmText
  if (self.metaNearTol or 0)>0 then
    local bpm=self.projBpm or self:projectTempo()
    bpmText="~"..floor(bpm+.5).." "..self.metaNearTol.."%"
  elseif self.metaBpmMin or self.metaBpmMax then
    bpmText=clipChars(self.metaBpmText or "BPM",8)
  else bpmText="BPM" end
  local keyText=clipChars(self.metaKeyText or "KEY",4)
  local barsText=clipChars(self.metaBarsText or "BARS",5)
  local unkText="UNK"..((self.metaUnknown~=false) and "+" or "-")
  return bpmText,keyText,barsText,unkText
end

-- Manual tag edit: one compact line "BPM KEY BARS"; "-" means auto.
-- Cancel/Esc in the native dialog leaves the stored tags untouched.
function work:metaEditValue(path,row)
  local m=self:metaFor(path,row)
  local b=m.bpm and fmtNum(m.bpm) or "-"
  local k=m.keyText or "-"
  local ba=m.bars and tostring(m.bars) or "-"
  return b.." "..k.." "..ba
end
function work:metaSetFix(path,fix,label)
  local fixes=self:metaEnsureFixes()
  local prev=fixes[path]
  local copy
  if prev then copy={bpm=prev.bpm,keyRoot=prev.keyRoot,keyMode=prev.keyMode,bars=prev.bars} end
  self.metaUndo={path=path,prev=copy}
  if fix and (fix.bpm or fix.keyRoot or fix.bars) then fixes[path]=fix else fixes[path]=nil end
  self:metaSaveFixes()
  self.metaCache[path]=nil
  self:metaAfterEdit(true)
  if label then self:notice(label) end
end
function work:metaAfterEdit(keepOffset)
  self.rackNext=nil
  if self.fileDeep or self.starSamples then
    local at=keepOffset and self.offsets[3] or nil
    self:fileFilter(self.fileQuery,true)
    if at then self.restoreOffset=at end
  end
end
function work:editSampleMeta(row)
  if not row or row.dir or not row.path then return false end
  local path=row.path
  if path:find("[\t\r\n]") then self:notice("UNSUPPORTED PATH");return false end
  local ok,s=r.GetUserInputs("MARINE  /  SAMPLE TAGS",1,
    "BPM KEY BARS（空格分隔；- 表示自动；留空清除手工标签）,extrawidth=320,separator="..string.char(31),
    self:metaEditValue(path,row))
  if not ok or not self:same() then return false end
  s=trim(s or "")
  local fixes=self:metaEnsureFixes()
  local existing=fixes[path]
  if s=="" then
    if not existing then return true end
    self:metaSetFix(path,nil,"TAGS AUTO")
    return true
  end
  local toks={}
  for w in s:gmatch("%S+") do toks[#toks+1]=w end
  local bpmTok,keyTok,barsTok
  if #toks==1 then bpmTok,keyTok,barsTok=toks[1],"-","-"
  elseif #toks==2 then bpmTok,keyTok,barsTok=toks[1],toks[2],"-"
  else bpmTok,keyTok,barsTok=toks[1],table.concat(toks," ",2,#toks-1),toks[#toks] end
  local function blank(t) return t=="-" or t=="_" or t=="?" or t=="" end
  local auto=self:metaFor(path,row).auto or {}
  local fix={}
  if not blank(bpmTok) then
    local v=tonumber(bpmTok)
    if not v or v<20 or v>400 then self:notice("INVALID BPM 20-400");return false end
    if abs(v-(auto.bpm or -999))>1e-9 then fix.bpm=v end
  end
  if not blank(keyTok) then
    local k=manualKey(keyTok)
    if not k then self:notice("INVALID KEY");return false end
    local aroot=normAcc(auto.keyRoot)
    if not (aroot==k.root and auto.keyMode==k.mode) then fix.keyRoot,fix.keyMode=k.root,k.mode end
  end
  if not blank(barsTok) then
    local v=tonumber(barsTok)
    if not v or v<1 or v>1024 or v~=floor(v) then self:notice("BARS 1-1024");return false end
    if v~=(auto.bars or -1) then fix.bars=v end
  end
  if not (fix.bpm or fix.keyRoot or fix.bars) then
    if not existing then return true end
    self:metaSetFix(path,nil,"TAGS AUTO")
    return true
  end
  self:metaSetFix(path,fix,"TAGS SAVED")
  return true
end
function work:clearSampleMeta(path)
  local fixes=self:metaEnsureFixes()
  if not fixes[path] then self:notice("NO MANUAL TAGS");return false end
  self:metaSetFix(path,nil,"MANUAL TAGS CLEARED")
  return true
end
function work:undoMetaFix()
  local u=self.metaUndo
  if not u then self:notice("NO TAG UNDO");return false end
  local fixes=self:metaEnsureFixes()
  fixes[u.path]=u.prev
  self.metaUndo=nil
  self:metaSaveFixes()
  self.metaCache[u.path]=nil
  self:metaAfterEdit(true)
  self:notice("TAGS UNDONE")
  return true
end

function work:metaButtonAction(id,right)
  if id=="bpm" then
    if right then self:clearMetaBpm();return true end
    local bpm=floor(self:projectTempo()+.5)
    local i=self:menu({
      "关闭 BPM 筛选 / OFF",
      "工程速度附近 ±2%  /  NEAR "..bpm.." BPM",
      "工程速度附近 ±5%  /  NEAR "..bpm.." BPM",
      "指定 BPM 范围… / RANGE",
    })
    if i==1 then self:clearMetaBpm()
    elseif i==2 then self:setMetaNear(2)
    elseif i==3 then self:setMetaNear(5)
    elseif i==4 then
      local ok,s=r.GetUserInputs("MARINE  /  BPM RANGE",1,
        "BPM 范围（如 120-140 / 120- / -140 / 128）,extrawidth=240,separator="..string.char(31),
        self.metaBpmText or "")
      if ok and self:same() then self:setMetaBpmRange(s) end
    end
    return true
  elseif id=="key" then
    if right then self:setMetaKeyFilter("");return true end
    local ok,s=r.GetUserInputs("MARINE  /  KEY FILTER",1,
      "调性（如 F#m / Db minor / C；留空清除）,extrawidth=240,separator="..string.char(31),
      self.metaKeyText or "")
    if ok and self:same() then self:setMetaKeyFilter(s) end
    return true
  elseif id=="bars" then
    if right then self:setMetaBarsFilter("");return true end
    local ok,s=r.GetUserInputs("MARINE  /  BAR COUNT",1,
      "小节数（如 2 / 2-4 / <=8 / 2,4,8；留空清除）,extrawidth=240,separator="..string.char(31),
      self.metaBarsText or "")
    if ok and self:same() then self:setMetaBarsFilter(s) end
    return true
  elseif id=="unknown" then
    if right then self:setMetaUnknown(true) else self:toggleMetaUnknown() end
    return true
  end
  return false
end

function work:metaTagMenu(row)
  if not row or row.dir or not row.path then return end
  local fixes=self:metaEnsureFixes()
  local has=fixes[row.path]~=nil
  local labels={"编辑标签 / EDIT TAGS"}
  if has then labels[#labels+1]="清除手工标签 / CLEAR MANUAL" end
  if self.metaUndo then labels[#labels+1]="撤销上次标签修改 / UNDO LAST" end
  local i=self:menu(labels)
  if not i or i<1 then return end
  if i==1 then self:editSampleMeta(row)
  elseif labels[i] and labels[i]:find("CLEAR",1,true) then self:clearSampleMeta(row.path)
  elseif labels[i] and labels[i]:find("UNDO",1,true) then self:undoMetaFix() end
end
end
