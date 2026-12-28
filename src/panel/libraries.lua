-- Registered sample folders. Only the current root advances per frame.
-- A library entry owns a lazily acquired index, never another file database.
do
local r=reaper
local ns="MarinePocketStage4"
local function key(path)
  local s=path:gsub("\\","/"):gsub("/+$","").."/"
  s=(s:match("^//") and "/" or "")..s:gsub("/+","/")
  if s:match("^%a:/") or s:match("^//") then s=s:lower() end
  return s
end
local function entry(path,name,off)
  local slash=path:find("\\",1,true) and "\\" or "/"
  path=path:gsub("[/\\]+$","")..slash
  local base=path:match("([^/\\]+)[/\\]$") or path
  return {dir=true,library=true,path=path,id=key(path),disabled=off,
          name=name and name~="" and name or base,alias=name or ""}
end
function work:libraryList()
  if self.libraries then return self.libraries end
  local list={}
  local n=tonumber(r.GetExtState(ns,"libraryCount"))
  if not n then
    local path=r.GetExtState(ns,"sampleRoot")
    if path and path~="" then list[1]=entry(path) end
  else
    for i=1,n do
      local off,name,path=r.GetExtState(ns,"library"..i):match("^([01])\t([^\t]*)\t(.+)$")
      if path then list[#list+1]=entry(path,name,off=="1") end
    end
  end
  self.libraries=list
  return list
end
local function save(self)
  local list=self:libraryList()
  for i,v in ipairs(list) do
    r.SetExtState(ns,"library"..i,(v.disabled and "1" or "0").."\t"..v.alias.."\t"..v.path,true)
  end
  r.SetExtState(ns,"libraryCount",tostring(#list),true)
  local root=""
  for _,v in ipairs(list) do if not v.disabled then root=v.path;break end end
  r.SetExtState(ns,"sampleRoot",root,true)
end
function work:libraryFor(path)
  if not path then return end
  local id=key(path)
  for _,v in ipairs(self:libraryList()) do
    if id:sub(1,#v.id)==v.id then return v end
  end
end
function work:addLibrary(path)
  if not path or path=="" or path:find("[%c]") then self:notice("INVALID PATH");return end
  local e=entry(path)
  if not (e.id:match("^%a:/") or e.id:match("^/")) or e.id:find("/%.%./") or e.id:find("/%./") then
    self:notice("USE AN ABSOLUTE FOLDER PATH");return
  end
  local list=self:libraryList()
  for _,v in ipairs(list) do
    if e.id:sub(1,#v.id)==v.id or v.id:sub(1,#e.id)==e.id then
      self:notice("OVERLAPS LIBRARY / "..v.name);return
    end
  end
  list[#list+1]=e
  self.metaCache={}
  save(self)
  return e
end
-- The native lister returns nil for both an empty and a disconnected drive.
-- Never replace an index with an empty tree on the strength of that signal.
local function online(v,search)
  if v.disabled then return false end
  -- Don't invalidate REAPER's directory cache on every typed character.
  local now=r.time_precise()
  if search and v.checked and now-v.checked<1 and not v.offline then return true end
  v.checked=now
  r.EnumerateFiles(v.path,-1)
  r.EnumerateSubdirectories(v.path,-1)
  v.offline=not (r.EnumerateFiles(v.path,0) or r.EnumerateSubdirectories(v.path,0))
  return not v.offline
end
function work:libraryHomeView()
  self:stopSample(true)
  self:sampleIndexStop()
  self.libraryHome,self.directory=true,""
  self.scan,self.files,self.tree,self.branchQueue=nil,self:libraryList(),nil,{}
  self.returnSearch,self.starSamples,self.starReturn=nil,false,nil
  self.fileCategory,self.fileType,self.fileKind,self.fileQuery=nil,nil,nil,""
  self.rootClosed,self.browseAt,self.offsets[3]=false,0,0
  self:resetMetaFilter()
  self:fileFilter("")
  self.libraryProbe=1
end
function work:libraryPick(v,manage)
  if not manage then
    if v.disabled then self:notice("LIBRARY DISABLED / USE ...");return end
    if not online(v) then self:notice("EMPTY OR OFFLINE / "..v.name);return end
    self:fileFolder(v.path)
    r.SetExtState(ns,"sampleRoot",v.path,true)
    return
  end
  local pick=self:menu({"短名称 / RENAME ...",v.disabled and "启用 / ENABLE" or "停用 / DISABLE",
    "刷新此库 / REFRESH INDEX","移出列表（保留文件） / REMOVE FROM LIST"})
  if pick==1 then
    local ok,name=r.GetUserInputs("MARINE  /  "..v.name,1,"短名称 / Alias,extrawidth=170,separator="..string.char(31),v.alias)
    if not ok or not self:same() or name:find("[%c]") then return end
    v.alias=name:match("^%s*(.-)%s*$")
    v.name=entry(v.path,v.alias).name
  elseif pick==2 then v.disabled=not v.disabled
  elseif pick==3 then
    if not online(v) then self:notice("LIBRARY UNAVAILABLE");return end
    self:fileFolder(v.path,true);return
  elseif pick==4 then
    for i,row in ipairs(self.libraries) do if row==v then table.remove(self.libraries,i);break end end
    self.metaCache={}
    r.SetExtState(ns,"library"..(#self.libraries+1),"",true)
  else return end
  if pick==4 or v.disabled then
    if v.index then v.index.idx:cancel();v.index=nil end
    if self.libraryRoot==v.path then self.libraryRoot,self.sampleIdx=nil,nil end
  end
  save(self)
  self:libraryHomeView()
end

-- Merge by registration order. A new query always starts with a fresh list;
-- each root appends to the same array, retaining its own snapshot and paths.
function work:libraryAdvance()
  local job=self.allSearch
  if not job then
    if self.libraryProbe then
      local v=self.libraries[self.libraryProbe]
      if v then online(v);self.libraryProbe=self.libraryProbe+1;self.rackNext=nil
      else self.libraryProbe=nil end
    end
    return
  end
  local v=self.libraries[job.next]
  if not v then
    self:sampleIndexStop()
    self.rackNext=nil
    return
  end
  job.next=job.next+1
  if online(v,true) then
    self.libraryRoot=v.path
    if not self.sampleIdx or self.sampleIdx.root~=v.path then self:sampleIndexReset(v.path,true) end
    if self.sampleIdx==job.resume then job.resume=nil end
    job.offset,job.current=#self.fileRows,v
    self:sampleIndexBegin()
  end
  self.searchBusy=true
end
end
