-- Parse tempo, key and bar count from sample filenames and folder tags.
-- Pure Lua: no REAPER API, no audio decoding, no UI state. Explicit tags
-- win; bare numbers stay candidates, so 808, Kick_125 and track numbers are
-- never mistaken for BPM. Separators and LOOP / SHOT follow library.lua's
-- words() and kind(). Original spelling (including # and b accidentals) is
-- preserved in key and candidates. Load standalone with dofile() or require.
local sampleMetadata={}
local MIN_BPM,MAX_BPM=20,400
local MIN_BARS,MAX_BARS=1,1024
local SHARP,FLAT="♯","♭"
local audioExt={wav=true,wave=true,flac=true,aif=true,aiff=true,mp3=true,ogg=true,
                opus=true,m4a=true,wv=true,caf=true,mp2=true,w64=true}

local separators={}
for c in (" \t\r\n_-./\\()[]{},;:!?@&|~=*+<>\"'`^$%"):gmatch(".") do separators[c:byte()]=true end

local function words(s)
  if type(s)~="string" then return "" end
  return (s:lower():gsub("[_%s%-%./\\%(%)%[%],]+"," "))
end
local function kind(s)
  if type(s)~="string" then return nil end
  local t=words(s)
  if t:find("one shot",1,true) or t:find("oneshot",1,true) then return "SHOT" end
  if t:find("loop",1,true) then return "LOOP" end
end
sampleMetadata.words=words
sampleMetadata.kind=kind
sampleMetadata.MIN_BPM,sampleMetadata.MAX_BPM=MIN_BPM,MAX_BPM
sampleMetadata.MIN_BARS,sampleMetadata.MAX_BARS=MIN_BARS,MAX_BARS

local function tokenize(s,out)
  out=out or {}
  local i,n,count=1,#s,0
  while i<=n do
    local c=s:byte(i)
    if separators[c] then i=i+1
    else
      local j=i+1
      while j<=n do
        local cj=s:byte(j)
        if not separators[cj] then j=j+1
        elseif cj==46 and j<n and s:sub(j-1,j-1):match("%d") and s:sub(j+1,j+1):match("%d") then
          j=j+1
        else break end
      end
      count=count+1
      out[count]=s:sub(i,j-1)
      i=j
    end
  end
  for j=count+1,#out do out[j]=nil end
  return out
end

local function isNumber(tok)
  return tok:match("^%d+$")~=nil or tok:match("^%d+%.%d+$")~=nil
end

local function normAcc(acc)
  if acc==SHARP then return "#" end
  if acc==FLAT then return "b" end
  return acc
end

local function rootPart(tok)
  if #tok==0 then return end
  local first=tok:sub(1,1)
  local upper=first:match("^[A-G]$")~=nil
  local lower=first:match("^[a-g]$")~=nil
  if not upper and not lower then return end
  local rest=tok:sub(2)
  local acc=""
  if rest:sub(1,1)=="#" then acc,rest="#",rest:sub(2)
  elseif rest:sub(1,1)=="b" then acc,rest="b",rest:sub(2)
  elseif rest:sub(1,#SHARP)==SHARP then acc,rest=SHARP,rest:sub(#SHARP+1)
  elseif rest:sub(1,#FLAT)==FLAT then acc,rest=FLAT,rest:sub(#FLAT+1)
  end
  return first:upper(),acc,rest,upper,acc~=""
end

local function modeWord(tok)
  local lt=tok:lower()
  if lt=="minor" or lt=="min" or tok=="小调" then return "minor" end
  if lt=="major" or lt=="maj" or tok=="大调" then return "major" end
end

local function singleKey(tok)
  local letter,acc,rest,upper,hasAcc=rootPart(tok)
  if not letter or rest=="" then return end
  -- Lowercase plain roots like "am" / "fm" are words, not key shorthand.
  if not upper and not hasAcc then return end
  local lt=rest:lower()
  local mode
  if rest=="m" or lt=="min" or lt=="minor" or rest=="小调" then mode="minor"
  elseif lt=="maj" or lt=="major" or rest=="大调" then mode="major"
  else return end
  return tok,letter..acc,mode,letter..normAcc(acc)
end

local function pairKey(tok,nextTok)
  local letter,acc,rest=rootPart(tok)
  if not letter or rest~="" then return end
  local mode=modeWord(nextTok)
  if not mode then return end
  return tok.." "..nextTok,letter..acc,mode,letter..normAcc(acc)
end

local function explicit(result,scope,field,value,raw,valid,root,mode,canonRoot)
  -- The index needs only the accepted value per field. nil permits fallback
  -- to a parent, false marks a same-scope conflict and blocks that fallback.
  if not result then
    if not valid then return end
    if canonRoot then value=canonRoot..(mode=="minor" and "m" or "") end
    local prev=scope[field]
    if prev==nil then scope[field]=value
    elseif prev~=value then scope[field]=false end
    return
  end
  local confidence="low"
  if valid then confidence=scope.label=="filename" and "high" or "medium" end
  local o={value=value,raw=raw,source=scope.label,kind="explicit",confidence=confidence}
  if canonRoot then o.root,o.mode,o.canonical=root,mode,canonRoot..mode end
  scope[field][#scope[field]+1]=o
  result.candidates[field][#result.candidates[field]+1]=o
end

local function bare(result,scope,value,raw)
  result.candidates.bpm[#result.candidates.bpm+1]=
    {value=value,raw=raw,source=scope.label,kind="bare",confidence="low"}
end

local function extract(result,scope)
  local t=scope.tokens
  local i,n=1,#t
  while i<=n do
    local tok,nextTok=t[i],t[i+1]
    local lt=tok:lower()
    local lnext=nextTok and nextTok:lower()
    local step,done=1,false

    -- Explicit BPM: 128BPM, 128.5 bpm, BPM140, bpm 140.
    local unit,num=lt:match("^(bpm)(%d+%.?%d*)$")
    if not unit then num,unit=lt:match("^(%d+%.?%d*)(bpm)$") end
    if unit then
      local value=tonumber(num)
      explicit(result,scope,"bpm",value,tok,value>=MIN_BPM and value<=MAX_BPM)
      done=true
    elseif lnext=="bpm" and isNumber(tok) then
      local value=tonumber(tok)
      explicit(result,scope,"bpm",value,tok.." "..nextTok,value>=MIN_BPM and value<=MAX_BPM)
      step,done=2,true
    elseif lt=="bpm" and nextTok and isNumber(nextTok) then
      local value=tonumber(nextTok)
      explicit(result,scope,"bpm",value,tok.." "..nextTok,value>=MIN_BPM and value<=MAX_BPM)
      step,done=2,true
    end

    -- Explicit bars: 2bars, 2 bars, bar 4, 4小节.
    if not done then
      local bnum=lt:match("^(%d+)(bars?)$") or tok:match("^(%d+)(小节)$")
      if bnum then
        local value=tonumber(bnum)
        explicit(result,scope,"bars",value,tok,value>=MIN_BARS and value<=MAX_BARS)
        done=true
      elseif tok:match("^%d+$") and nextTok and (lnext=="bar" or lnext=="bars" or nextTok=="小节") then
        local value=tonumber(tok)
        explicit(result,scope,"bars",value,tok.." "..nextTok,value>=MIN_BARS and value<=MAX_BARS)
        step,done=2,true
      elseif nextTok and nextTok:match("^%d+$") and (lt=="bar" or lt=="bars" or tok=="小节") then
        local value=tonumber(nextTok)
        explicit(result,scope,"bars",value,tok.." "..nextTok,value>=MIN_BARS and value<=MAX_BARS)
        step,done=2,true
      end
    end

    -- Explicit key: F#m, Db minor, Ebmaj, D小调, F#m + minor.
    if not done then
      local raw,root,mode,canonRoot=singleKey(tok)
      if raw then
        explicit(result,scope,"key",raw,raw,true,root,mode,canonRoot)
        done=true
      elseif nextTok then
        raw,root,mode,canonRoot=pairKey(tok,nextTok)
        if raw then
          explicit(result,scope,"key",raw,raw,true,root,mode,canonRoot)
          step,done=2,true
        end
      end
    end

    -- Any remaining number is only a low-confidence BPM candidate.
    if result and not done and isNumber(tok) then
      local value=tonumber(tok)
      if value>=MIN_BPM and value<=MAX_BPM then bare(result,scope,value,tok) end
    end
    i=i+step
  end
end

local function newResult()
  return {bpm=nil,key=nil,bars=nil,keyRoot=nil,keyMode=nil,kind=nil,
          source={},confidence={},conflicts={},
          candidates={bpm={},key={},bars={}}}
end

local function resolve(result,field,scopes,canon)
  for _,scope in ipairs(scopes) do
    local seen,distinct={},{}
    for _,o in ipairs(scope[field]) do
      if o.kind=="explicit" and o.confidence~="low" then
        local k=canon(o)
        if not seen[k] then
          seen[k]=o
          distinct[#distinct+1]=o
        end
      end
    end
    if #distinct==1 then
      local o=distinct[1]
      result[field]=o.value
      result.source[field]=o.source
      result.confidence[field]=o.confidence
      if field=="key" then result.keyRoot,result.keyMode=o.root,o.mode end
      return
    elseif #distinct>1 then
      local values={}
      for i,o in ipairs(distinct) do values[i]=o.value end
      result.conflicts[field]=values
      return
    end
  end
end

local function splitPath(path)
  local segs={}
  if type(path)~="string" then return segs end
  local s=path:gsub("\\","/")
  for seg in (s.."/"):gmatch("([^/]*)/") do
    if seg~="" and seg~="." and seg~=".." and not seg:match("^%a:$") then segs[#segs+1]=seg end
  end
  return segs
end

local function stripAudioExt(name)
  local stem,ext=name:match("^(.*)%.([^.]+)$")
  if stem and ext and audioExt[ext:lower()] then return stem end
  return name
end

-- parse(name, dir): name is a file name or a full path; dir is an optional
-- folder path string or a root-to-leaf array of folder names. Returns:
--   bpm, key, bars        accepted values or nil when unknown
--   keyRoot, keyMode      original root (e.g. "F#") and "minor" / "major"
--   kind                  "LOOP" / "SHOT" / nil, like library.lua
--   source[field]         "filename" or "directory"
--   confidence[field]     "high" (file tag) or "medium" (folder tag)
--   candidates[field]     every explicit/bare occurrence, never auto-accepted
--   conflicts[field]      distinct explicit values in the deciding scope;
--                         the field stays nil when that list is non-empty
-- A file tag outranks folders and the nearest folder outranks outer ones.
local function parse(name,dir)
  local result=newResult()
  local base,dirSegs="",{}
  if type(dir)=="table" then
    for _,part in ipairs(dir) do
      for _,seg in ipairs(splitPath(part)) do dirSegs[#dirSegs+1]=seg end
    end
  elseif type(dir)=="string" then
    dirSegs=splitPath(dir)
  end
  if type(name)=="string" then
    local d,b=name:match("^(.*)[/\\]([^/\\]*)$")
    base=d and b or name
    if d then
      for _,seg in ipairs(splitPath(d)) do dirSegs[#dirSegs+1]=seg end
    end
  end
  base=stripAudioExt(base)
  local scopes={}
  local function addScope(label,text)
    local scope={label=label,text=text,tokens=tokenize(text),bpm={},key={},bars={}}
    extract(result,scope)
    scopes[#scopes+1]=scope
  end
  addScope("filename",base)
  for i=#dirSegs,1,-1 do addScope("directory",dirSegs[i]) end
  resolve(result,"bpm",scopes,function(o) return o.value end)
  resolve(result,"key",scopes,function(o) return o.canonical end)
  resolve(result,"bars",scopes,function(o) return o.value end)
  for _,scope in ipairs(scopes) do
    local k=kind(scope.text)
    if k then result.kind=k;break end
  end
  return result
end

-- Sorted neighbours can be in different folders. A build owns one small
-- set of inherited tags per folder and shares the scratch token buffer.
function sampleMetadata.indexParser()
  local scope,previous={tokens={}},{}
  local function read(text)
    scope.bpm,scope.key,scope.bars=nil,nil,nil
    tokenize(text,scope.tokens)
    extract(nil,scope)
  end
  return function(name,rel,out,cache)
    cache=cache or previous
    if cache.rel~=rel then
      cache.bpm,cache.key,cache.bars=nil,nil,nil
      for _,part in ipairs(splitPath(rel)) do
        read(part)
        if scope.bpm~=nil then cache.bpm=scope.bpm end
        if scope.key~=nil then cache.key=scope.key end
        if scope.bars~=nil then cache.bars=scope.bars end
      end
      cache.rel=rel
    end
    read(stripAudioExt(name))
    local bpm,key,bars=scope.bpm,scope.key,scope.bars
    if bpm==nil then bpm=cache.bpm end
    if key==nil then key=cache.key end
    if bars==nil then bars=cache.bars end
    -- TSV v1 carries the source and confidence of the first resolved field.
    local source
    if bpm then source=scope.bpm and 1 or 2
    elseif key then source=scope.key and 1 or 2
    elseif bars then source=scope.bars and 1 or 2
    else return nil end
    -- The index builder immediately copies all five scalars into columns.
    -- Other callers can omit the buffer to retain independent results.
    out=out or {}
    out.bpm,out.key,out.bars=bpm or nil,key or nil,bars or nil
    out.conf,out.src=source,source
    return out
  end
end

sampleMetadata.parse=parse
sampleMetadata.parsePath=function(path) return parse(path) end
return sampleMetadata
