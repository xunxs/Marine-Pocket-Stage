-- D02: collect project media into the project folder, detect offline sources
-- and preview batch relinking. Links keep their original paths unless the
-- user explicitly collects or confirms a relink. An existing file with the
-- same name is never overwritten without a second confirmation, and a failed
-- copy or take rewrite leaves the original reference untouched. Copies and
-- user files are never deleted by undo.
-- Keep this module's helpers off the panel chunk's local budget.
;(function()
local r=reaper
local FPNS="MarineMedia"
local COPY_CHUNK=1048576          -- streamed copy chunk
local MAX_FULL=4194304            -- whole-file digest up to 4 MiB
local MAX_SAMPLE=65536            -- otherwise first / middle / last sample
local MAX_TREE_ENTRIES=8000       -- bounded relink search under the new root
local MAX_TREE_DEPTH=6
local MAX_NAME_MATCHES=8
local MAX_CONTENT_FILES=3000
local AUDIO_EXT={wav=true,wave=true,flac=true,aif=true,aiff=true,mp3=true,ogg=true,
                 opus=true,m4a=true,wv=true,caf=true,mp2=true,w64=true}

-- ---------------------------------------------------------------------------
--  Path helpers (all comparisons stay case-insensitive on Windows / macOS)
-- ---------------------------------------------------------------------------
local function osName() return r.GetOS and r.GetOS() or "" end
local function icase()
  local s=osName()
  return s:sub(1,3)=="Win" or s:sub(1,3)=="OSX"
end
local function norm(p)
  if type(p)~="string" then return "" end
  return (p:gsub("\\","/"))
end
local function trimPath(p)
  p=norm(p):gsub("%s+$","")
  return p
end
local function baseName(p) return norm(p):match("([^/]+)/?$") or norm(p) end
local function dirName(p)
  local d=norm(p):match("^(.*/)")
  return d or ""
end
local function join(dir,name)
  dir=norm(dir)
  if dir=="" then return norm(name) end
  if dir:sub(-1)~="/" then dir=dir.."/" end
  return dir..norm(name)
end
local function pathKey(p)
  p=norm(p)
  if icase() then return p:lower() end
  return p
end
local function driveOf(p) return norm(p):match("^(%a:)/") or "" end
local function lowerExt(p)
  local e=norm(p):match("%.([^./]+)$")
  return e and e:lower() or ""
end
local function inside(dir,path)
  local d,e=pathKey(dir),pathKey(path)
  if d=="" then return false end
  if d:sub(-1)~="/" then d=d.."/" end
  return e:sub(1,#d)==d
end
local function leafNoExt(name)
  local stem,ext=norm(name):match("^(.*)(%.[^%.]+)$")
  if not stem then return norm(name),"" end
  return stem,ext
end

local function utf8Codes(s)
  local out={}
  local i=1
  while i<=#s do
    local c=s:byte(i)
    local cp,n
    if c<0x80 then cp,n=c,1
    elseif c>=0xF0 then cp,n=c&0x07,4
    elseif c>=0xE0 then cp,n=c&0x0F,3
    elseif c>=0xC0 then cp,n=c&0x1F,2
    else cp,n=c,1 end
    for k=1,n-1 do
      local b=s:byte(i+k)
      if b then cp=(cp<<6)|(b&0x3F) end
    end
    out[#out+1]=cp
    i=i+n
  end
  return out
end
local function utf16le(s)
  local bytes={}
  for _,cp in ipairs(utf8Codes(s)) do
    if cp>=0x10000 then
      cp=cp-0x10000
      local hi=0xD800|(cp>>10)
      local lo=0xDC00|(cp&0x3FF)
      bytes[#bytes+1]=string.char(hi&0xFF,hi>>8,lo&0xFF,lo>>8)
    else
      bytes[#bytes+1]=string.char(cp&0xFF,cp>>8)
    end
  end
  return table.concat(bytes)
end
local B64="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
local function base64(s)
  local out={}
  local i=1
  while i<=#s do
    local a,b,c=s:byte(i),s:byte(i+1),s:byte(i+2)
    local v=(a<<16)|((b or 0)<<8)|(c or 0)
    local function ch(x) return B64:sub(x+1,x+1) end
    out[#out+1]=ch(v>>18)..ch((v>>12)&63)..(b and ch((v>>6)&63) or "=")..(c and ch(v&63) or "=")
    i=i+3
  end
  return table.concat(out)
end
local function psQuote(s) return "'"..tostring(s):gsub("'","''").."'" end

-- ---------------------------------------------------------------------------
--  Default filesystem backend: Lua io/os, REAPER directory helpers, and a
--  PowerShell fallback when Windows cannot open a non-ASCII path with io.
--  Tests may inject their own backend through work.mediaFSBackend.
-- ---------------------------------------------------------------------------
local function ioSize(path)
  local f=io.open(path,"rb")
  if not f then return nil end
  local n=f:seek("end")
  if n==nil then f:close();return nil end
  -- POSIX can open a directory with fopen; a regular file must be readable.
  f:seek("set",0)
  local probe=f:read(0)
  f:close()
  return probe~=nil and n or nil
end
local function fnv64(data,h)
  for i=1,#data do
    h=h~data:byte(i)
    h=h*1099511628211
  end
  return h
end
local function sampleDigest(fs,path)
  local n=fs.size and fs.size(path)
  if type(n)~="number" then return nil end
  local h=0xcbf29ce484222325
  local function feed(off,len)
    if len<=0 then return true end
    local d=fs.read(path,off,len)
    if not d then return false end
    h=fnv64(d,h)
    return #d>=len
  end
  if n<=MAX_FULL then
    if not feed(0,n) then return nil end
  else
    local part=MAX_SAMPLE
    if not feed(0,part) then return nil end
    if not feed(math.floor((n-part)/2),part) then return nil end
    if not feed(n-part,part) then return nil end
  end
  return "S"..string.format("%d",n)..":"..string.format("%016x",h)
end
local defFS,psBroken
local function psReady()
  return r.ExecProcess~=nil and (osName():sub(1,3)=="Win") and not psBroken
end
local function psRun(script,timeout)
  if not psReady() then return nil end
  local cmd="powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand "..base64(utf16le(script))
  local ok,out=pcall(r.ExecProcess,cmd,timeout or 30000)
  if not ok or type(out)~="string" then psBroken=true;return nil end
  return out
end
local function defaultFS()
  if defFS then return defFS end
  local fs={}
  fs.read=function(path,off,len)
    local f=io.open(path,"rb")
    if not f then return nil end
    if off and off>0 then
      if f:seek("set",off)~=off then f:close();return nil end
    end
    local d=f:read(len)
    f:close()
    return d
  end
  fs.write=function(path,off,data)
    local f
    if off and off>0 then f=io.open(path,"r+b") else f=io.open(path,"wb") end
    if not f then return nil,"CANNOT WRITE" end
    if off and off>0 then f:seek("set",off) end
    local ok=f:write(data)
    f:close()
    if not ok then return nil,"CANNOT WRITE" end
    return true
  end
  fs.size=function(path) return ioSize(path) end
  fs.isfile=function(path)
    if r.file_exists and not r.file_exists(path) then return false end
    if ioSize(path)~=nil then return true end
    if psReady() then
      local out=psRun("if(Test-Path -LiteralPath "..psQuote(path).." -PathType Leaf){'1'}else{'0'}",15000)
      if out then return out:find("1",1,true)~=nil end
    end
    return false
  end
  fs.isdir=function(path)
    if not r.file_exists then return false end
    if not r.file_exists(path) then return false end
    local f=io.open(path,"rb")
    if not f then
      -- Exists but cannot be opened as a file: normally a directory.
      if psReady() then
        local out=psRun("if(Test-Path -LiteralPath "..psQuote(path).." -PathType Container){'1'}else{'0'}",15000)
        if out then return out:find("1",1,true)~=nil end
      end
      return true
    end
    local probe=f:read(0)
    local pos=f:seek("end")
    f:close()
    return probe==nil or pos==nil
  end
  fs.digest=function(path)
    if ioSize(path)~=nil then return sampleDigest(fs,path) end
    if psReady() then
      local out=psRun("$p="..psQuote(path)..";$f=Get-Item -LiteralPath $p -ErrorAction Stop;"..
        "$h=(Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToLower();"..
        "Write-Output \"$($f.Length) $h\"",60000)
      local sz,hex=out and out:match("(%d+)%s+(%x+)")
      if sz then return "P"..sz..":"..hex end
    end
    return nil
  end
  fs.copy=function(src,dst)
    local n=ioSize(src)
    if n~=nil then
      local inp=io.open(src,"rb")
      if not inp then return nil,"CANNOT READ" end
      local out=io.open(dst,"wb")
      if not out then inp:close();return nil,"CANNOT WRITE" end
      local ok=true
      while true do
        local d=inp:read(COPY_CHUNK)
        if not d then break end
        if #d>0 and not out:write(d) then ok=false;break end
      end
      inp:close();out:close()
      if not ok then os.remove(dst);return nil,"COPY FAILED" end
      return true
    end
    if psReady() then
      local out=psRun("Copy-Item -LiteralPath "..psQuote(src).." -Destination "..psQuote(dst)..
        " -ErrorAction Stop; Write-Output 'OK'",120000)
      if out and out:find("OK",1,true) then return true end
    end
    return nil,"CANNOT READ"
  end
  fs.mkdir=function(path)
    if r.RecursiveCreateDirectory then
      r.RecursiveCreateDirectory(path,0)
      if fs.isdir(path) then return true end
      -- Windows may refuse io.open for a non-ASCII directory; file_exists is enough.
      if r.file_exists and r.file_exists(path) then return true end
      return nil,"MKDIR FAILED"
    end
    if psReady() then
      local out=psRun("New-Item -ItemType Directory -Path "..psQuote(path)..
        " -Force -ErrorAction Stop | Out-Null; Write-Output 'OK'",15000)
      if out and out:find("OK",1,true) then return true end
    end
    return nil,"MKDIR UNAVAILABLE"
  end
  fs.rename=function(src,dst)
    local ok,err=os.rename(src,dst)
    if ok then return true end
    return nil,err or "RENAME FAILED"
  end
  fs.remove=function(path)
    local ok,err=os.remove(path)
    if ok then return true end
    return nil,err or "REMOVE FAILED"
  end
  defFS=fs
  return fs
end
local function fsOf(self)
  return self.mediaFSBackend or defaultFS()
end
local function projectVersion()
  return r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0)
end
local function digestOf(self,fs,path)
  if fs.digest then return fs.digest(path) end
  return sampleDigest(fs,path)
end
local function sameSize(a,b)
  local sa=a and a:match("^[%a](%d+):")
  local sb=b and b:match("^[%a](%d+):")
  return sa~=nil and sa==sb
end
-- True / false, or nil when the two records cannot be compared directly.
local function digestEq(a,b)
  if not a or not b then return nil end
  if a==b then return true end
  if not sameSize(a,b) then return false end
  if a:sub(1,1)~=b:sub(1,1) then return nil end
  return false
end

-- ---------------------------------------------------------------------------
--  Project media scan (read-only)
-- ---------------------------------------------------------------------------
local function sourcePath(take)
  local source=r.GetMediaItemTake_Source(take)
  if not source then return nil end
  for _=1,16 do
    local parent=r.GetMediaSourceParent and r.GetMediaSourceParent(source)
    if not parent then break end
    source=parent
  end
  local path=r.GetMediaSourceFileName(source)
  if type(path)~="string" or path=="" or path:sub(1,1)=="<" then return nil end
  return path,source
end

function work:mediaScan()
  local tracks=r.CountTracks and r.CountTracks(0) or 0
  local byKey,list={}, {}
  local takeCount=0
  for ti=0,tracks-1 do
    local tr=r.GetTrack(0,ti)
    local n=(tr and r.CountTrackMediaItems) and r.CountTrackMediaItems(tr) or 0
    for ii=0,n-1 do
      local item=r.GetTrackMediaItem(tr,ii)
      if item then
        local nt=(r.CountTakes and r.GetTake) and r.CountTakes(item) or 1
        for k=0,nt-1 do
          local take=r.GetTake and r.GetTake(item,k) or k==0 and r.GetActiveTake and r.GetActiveTake(item)
          if take and not (r.TakeIsMIDI and r.TakeIsMIDI(take)) then
            local path,source=sourcePath(take)
            if path then
              takeCount=takeCount+1
              local kk=pathKey(path)
              local row=byKey[kk]
              if not row then
                local len,ch=nil,nil
                if source then
                  if r.GetMediaSourceLength then
                    local a,b=r.GetMediaSourceLength(source)
                    if type(a)=="number" and not b and a>0 then len=a end
                  end
                  ch=r.GetMediaSourceNumChannels and r.GetMediaSourceNumChannels(source) or nil
                end
                row={path=path,key=kk,name=baseName(path),takes={},length=len,channels=ch}
                byKey[kk]=row
                list[#list+1]=row
              end
              row.takes[#row.takes+1]={item=item,take=take,source=source,track=tr,trackNumber=ti+1}
            end
          end
        end
      end
    end
  end
  local fs=fsOf(self)
  local offline={}
  for _,row in ipairs(list) do
    local online
    if r.file_exists then online=r.file_exists(row.path) and true or false
    else online=fs.isfile(row.path) and true or false end
    row.online=online
    row.count=#row.takes
    if not online then offline[#offline+1]=row end
  end
  local rep={rows=list,offline=offline,paths=#list,takes=takeCount,proj=self.proj}
  self.mediaScanResult=rep
  return rep
end

-- ---------------------------------------------------------------------------
--  Fingerprints travel with the project so a moved library can still be
--  verified by content even after the original is offline.
-- ---------------------------------------------------------------------------
local function fpKey(path) return "fp|"..norm(path) end
function work:mediaFingerprint(path)
  if type(path)~="string" or path=="" or not r.GetProjExtState then return nil end
  local ok,v=r.GetProjExtState(0,FPNS,fpKey(path))
  if type(v)=="string" and v~="" then return v end
end
function work:mediaRememberFingerprint(path,digest)
  if type(path)~="string" or path=="" or not digest then return end
  if path:find("[\r\n\t]") or not r.SetProjExtState then return end
  local k=fpKey(path)
  local _,old=r.GetProjExtState(0,FPNS,k)
  if old~=digest then r.SetProjExtState(0,FPNS,k,digest) end
end
function work:mediaForgetFingerprint(path)
  if type(path)~="string" or path=="" or not r.SetProjExtState then return end
  local k=fpKey(path)
  local _,old=r.GetProjExtState(0,FPNS,k)
  if old and old~="" then r.SetProjExtState(0,FPNS,k,"") end
end

-- ---------------------------------------------------------------------------
--  Filesystem helpers shared by collect and relink
-- ---------------------------------------------------------------------------
local function copyFile(self,src,dst)
  local fs=fsOf(self)
  if fs.copy then return fs.copy(src,dst) end
  local n=fs.size and fs.size(src)
  if type(n)~="number" then return nil,"CANNOT READ" end
  if n==0 then
    local ok,e=fs.write(dst,0,"")
    if not ok then return nil,e or "CANNOT WRITE" end
    return true
  end
  local off=0
  while off<n do
    local len=min(COPY_CHUNK,n-off)
    local d=fs.read(src,off,len)
    if not d then pcall(fs.remove,dst);return nil,"CANNOT READ" end
    local ok,e=fs.write(dst,off,d)
    if not ok then pcall(fs.remove,dst);return nil,e or "CANNOT WRITE" end
    off=off+#d
    if #d==0 then break end
  end
  local m=fs.size and fs.size(dst)
  if type(m)~="number" or m~=n then pcall(fs.remove,dst);return nil,"COPY INCOMPLETE" end
  return true
end
local function uniquePath(fs,dir,prefix,name)
  local p=join(dir,prefix..name)
  if not fs.isfile(p) and not fs.isdir(p) then return p end
  for i=1,999 do
    p=join(dir,prefix..i.."-"..name)
    if not fs.isfile(p) and not fs.isdir(p) then return p end
  end
  return join(dir,prefix.."999-"..name)
end
local function altName(fs,dir,base,taken)
  local stem,ext=leafNoExt(base)
  for i=2,999 do
    local name=stem.." ("..i..")"..ext
    local p=join(dir,name)
    if not (taken and taken[pathKey(p)]) and not fs.isfile(p) and not fs.isdir(p) then
      return name,p
    end
  end
end
local function listNames(dir)
  if not (r.EnumerateFiles and r.EnumerateSubdirectories) then return nil,nil end
  dir=norm(dir)
  if dir:sub(-1)~="/" then dir=dir.."/" end
  local files,dirs={},{}
  for i=0,8191 do
    local n=r.EnumerateFiles(dir,i)
    if not n then break end
    n=norm(n)
    if n~="" then
      if n:find("/") then files[#files+1]=n else files[#files+1]=dir..n end
    end
  end
  for i=0,2047 do
    local n=r.EnumerateSubdirectories(dir,i)
    if not n then break end
    n=norm(n):gsub("/+$","")
    if n~="" then
      local p=n
      if not n:find("/") then p=dir..n end
      dirs[#dirs+1]={name=baseName(p),path=p.."/"}
    end
  end
  return files,dirs
end
local function scanTree(root,visit)
  local files,dirs=listNames(root)
  if not files then return 0 end
  local count=0
  local queue={{files=files,dirs=dirs,depth=0}}
  local head=1
  while head<=#queue do
    local cur=queue[head]
    head=head+1
    for _,full in ipairs(cur.files) do
      count=count+1
      if count>MAX_TREE_ENTRIES then return count end
      if visit(full,baseName(full))==true then return count end
    end
    if cur.depth<MAX_TREE_DEPTH then
      for _,d in ipairs(cur.dirs) do
        local nm=pathKey(d.name)
        if nm~="peaks" and nm:sub(1,1)~="." then
          local f2,d2=listNames(d.path)
          if f2 then queue[#queue+1]={files=f2,dirs=d2,depth=cur.depth+1} end
        end
      end
    end
  end
  return count
end
local function findByName(root,name)
  local want=pathKey(name)
  local out={}
  scanTree(root,function(full,base)
    if pathKey(base)==want then
      out[#out+1]=full
      if #out>=MAX_NAME_MATCHES then return true end
    end
  end)
  return out
end
local function contentFind(self,fs,root,old,fp)
  if not fp or not root or root=="" then return nil end
  local ext=lowerExt(old)
  local found,seen
  scanTree(root,function(full,base)
    if lowerExt(base)==ext then
      seen=(seen or 0)+1
      if seen>MAX_CONTENT_FILES then return true end
      if digestOf(self,fs,full)==fp then found=full;return true end
    end
  end)
  return found
end

-- Verify one relink candidate against what the project knows about the old
-- source: recorded digest first, then the source length and channel count.
local function verifyCandidate(self,fs,entry,cand)
  if not fs.isfile(cand) then return "MISSING","NOT A FILE" end
  local cd=digestOf(self,fs,cand)
  local fp=entry.fp
  if fp and cd then
    local same=digestEq(fp,cd)
    if same==true then return "READY","CONTENT OK",cd end
    if same==false then return "CONFLICT","CONTENT DIFFERS",cd end
    return "READY","SIZE MATCH",cd
  end
  if entry.length and entry.length>0 and r.PCM_Source_CreateFromFile then
    local src=r.PCM_Source_CreateFromFile(cand)
    if src then
      local cl,beats=r.GetMediaSourceLength(src)
      local cc=r.GetMediaSourceNumChannels and r.GetMediaSourceNumChannels(src) or nil
      r.PCM_Source_Destroy(src)
      if type(cl)=="number" and not beats and cl>0 then
        if abs(cl-entry.length)>1e-3 then
          return "CONFLICT","LENGTH DIFFERS "..string.format("%.2f",cl).."S / "..
            string.format("%.2f",entry.length).."S",cd
        end
        if entry.channels and cc and cc~=entry.channels then return "CONFLICT","CHANNELS DIFFER",cd end
        return "READY","LENGTH MATCH",cd
      end
    end
  end
  if cd then return "READY","UNVERIFIED",cd end
  return "READY","NAME ONLY"
end

-- ---------------------------------------------------------------------------
--  Collect: explicit copy into <project>/Media (or a temporary stage when the
--  project has no folder yet). Copies are made under temporary names and
--  renamed into place; takes are switched afterwards in one undo block.
-- ---------------------------------------------------------------------------
local function projectDir()
  local d
  if r.GetProjectPath then
    local ok,v=pcall(r.GetProjectPath,"",0)
    if ok then d=v end
  elseif r.GetProjectPathEx then
    local ok,v=pcall(r.GetProjectPathEx,0,"")
    if ok then d=v end
  end
  if type(d)~="string" or d=="" then return "" end
  d=norm(d)
  if d:sub(-1)~="/" then d=d.."/" end
  return d
end
function work:mediaStageRoot()
  if type(self.mediaStageOverride)=="string" and self.mediaStageOverride~="" then
    return norm(self.mediaStageOverride)
  end
  local base="/tmp"
  if os and os.getenv then
    base=os.getenv("MARINE_STAGE_DIR") or os.getenv("TEMP") or os.getenv("TMPDIR") or
      os.getenv("HOME") or "/tmp"
  end
  return join(norm(base),"MARINE_Stage","Unsaved","Media")
end
local function targetDirFor(self,opts)
  if opts and type(opts.targetDir)=="string" and opts.targetDir~="" then
    return trimPath(opts.targetDir)
  end
  local pd=projectDir()
  if pd~="" then return join(pd,"Media") end
end
local function askConflict(self,opts,base,alt,existing,canReplace)
  if not alt then return "skip" end
  local mode=opts.onConflict
  if type(mode)=="function" then
    local pick=mode(base,alt,existing)
    if pick then return pick end
  elseif type(mode)=="string" and mode~="ask" then
    return mode
  end
  local choices={
    "保留两者 / KEEP BOTH  →  "..alt,
    "跳过 / SKIP   "..base,
  }
  if canReplace then choices[#choices+1]="替换 / REPLACE  "..base.."（需再次确认）" end
  choices[#choices+1]="取消全部 / CANCEL ALL"
  local pick=self:menu(choices)
  if pick==1 then return "rename" end
  if pick==2 then return "skip" end
  if pick==3 and canReplace then
    local ok=self:menu({"确认替换同名文件 / REPLACE "..base.."（原文件将被覆盖，磁盘操作不可撤销）","取消 / CANCEL"})
    if ok==1 then return "replace" end
    return "skip"
  end
  return "cancel"
end

-- Switch every take of one entry to a new file. The old sources stay alive
-- until all takes succeed, so a failure restores the original reference
-- without leaving an empty item or a half-switched take.
local function rewireEntry(self,entry,txn)
  local destroyed={}
  local function destroy(src)
    if src and not destroyed[src] then
      destroyed[src]=true
      r.PCM_Source_Destroy(src)
    end
  end
  local installed={}
  local failed
  for _,tk in ipairs(entry.takes) do
    local take,old=tk.take,tk.source
    local valid=true
    if r.ValidatePtr2 and take then
      local ok,rv=pcall(r.ValidatePtr2,self.proj or 0,take,"MediaItem_Take*")
      valid=(ok and rv~=nil and rv~=false)
    end
    if not valid or not take then failed="TAKE CHANGED" break end
    if r.GetMediaItemTake_Source(take)~=old then failed="TAKE CHANGED" break end
    local src=r.PCM_Source_CreateFromFile(entry.new)
    if not src then failed="CANNOT OPEN "..baseName(entry.new) break end
    if not txn.began then
      if r.Undo_BeginBlock2 then r.Undo_BeginBlock2(0) end
      txn.began=true
    end
    local okSet=r.SetMediaItemTake_Source(take,src)
    if not okSet then
      r.PCM_Source_Destroy(src)
      failed="SET SOURCE FAILED"
      break
    end
    installed[#installed+1]={take=take,old=old,new=src,item=tk.item}
  end
  if failed then
    for i=#installed,1,-1 do
      local it=installed[i]
      local restored=r.SetMediaItemTake_Source(it.take,it.old)
      -- Keep the new source alive when the restore itself was refused so the
      -- take can never point at a destroyed source.
      if restored then destroy(it.new) else failed=failed.." / RESTORE FAILED" end
      if it.item and r.UpdateItemInProject then pcall(r.UpdateItemInProject,it.item) end
    end
    return nil,failed
  end
  for _,it in ipairs(installed) do
    destroy(it.old)
    if it.item and self.refreshPeaks then self:refreshPeaks(it.item,it.take) end
    if it.item and r.UpdateItemInProject then pcall(r.UpdateItemInProject,it.item) end
  end
  return #installed
end

local function reportNotice(report)
  local parts={"COLLECT "..(report.copied+report.replaced).." NEW"}
  if report.renamed>0 then parts[#parts+1]="RENAMED "..report.renamed end
  if report.replaced>0 then parts[#parts+1]="REPLACED "..report.replaced end
  if report.reused>0 then parts[#parts+1]="REUSED "..report.reused end
  if report.already>0 then parts[#parts+1]="IN MEDIA "..report.already end
  if report.skipped>0 then parts[#parts+1]="SKIP "..report.skipped end
  if report.failed>0 then parts[#parts+1]="FAIL "..report.failed end
  return table.concat(parts," / ")
end

function work:collectMediaStart(opts)
  opts=opts or {}
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if not self:same() then return self:notice("PROJECT CHANGED") end
  local fs=fsOf(self)
  self.relink=nil  -- a collect changes sources; an older preview is stale
  local version=projectVersion()
  local scan=self:mediaScan()
  if #scan.rows==0 then
    self:notice("NO PROJECT MEDIA")
    return nil
  end
  local report={target=nil,staged=false,copied=0,replaced=0,renamed=0,reused=0,
    skipped=0,offline=0,already=0,failed=0,relinked=0,rows={},errors={}}
  local target=targetDirFor(self,opts)
  local staged=false
  if not target then
    local pick=opts.unsaved
    if not pick then
      pick=self:menu({
        "先保存工程再收集 / SAVE PROJECT FIRST",
        "暂存到临时目录 / STAGE IN TEMP",
        "取消 / CANCEL",
      })
    end
    if pick=="save" or pick==1 then
      if not r.Main_SaveProject then return self:notice("SAVE PROJECT FIRST") end
      pcall(r.Main_SaveProject,0,false)
      if not self:same() then return self:notice("PROJECT CHANGED") end
      target=targetDirFor(self,opts)
      if not target then return self:notice("PROJECT NOT SAVED") end
      -- Save As can move the project and update existing source paths.
      version=projectVersion()
      scan=self:mediaScan()
    elseif pick=="stage" or pick==2 then
      target=trimPath(opts.stageDir or self:mediaStageRoot())
      staged=true
    else
      return self:notice("COLLECT CANCELLED")
    end
  end
  report.target,report.staged=target,staged
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end

  -- Already referenced names are unavailable even when a file is offline.
  -- Filling its empty path would also change what those other takes play.
  local plan,taken={},{}
  local function reserve(path)
    if path and inside(target,path) then taken[pathKey(path)]={dest=path,reserved=true} end
  end
  for _,row in ipairs(scan.rows) do reserve(row.path) end
  if self.projectValue then
    for i=1,6 do reserve(self:projectValue("basket."..i)) end
  end
  local cancelled=false
  for _,row in ipairs(scan.rows) do
    if inside(target,row.path) then
      report.already=report.already+1
      report.rows[#report.rows+1]={path=row.path,dest=row.path,status="IN MEDIA"}
    elseif not row.online then
      report.offline=report.offline+1
      report.skipped=report.skipped+1
      report.rows[#report.rows+1]={path=row.path,name=row.name,status="OFFLINE"}
    else
      local base=row.name
      local dest=join(target,base)
      local digest=digestOf(self,fs,row.path)
      local action,status,renamed="copy","COPY",false
      local planned=taken[pathKey(dest)]
      local previous
      if planned then
        if planned.reserved and not planned.digest and fs.isfile(planned.dest) then
          planned.digest=digestOf(self,fs,planned.dest)
        end
        if digestEq(planned.digest,digest)==true then
          action,dest,status="reuse",planned.dest,"REUSED"
        else
          -- Two different sources with the same file name.
          local alt,altPath=altName(fs,target,base,taken)
          local pick=askConflict(self,opts,base,alt,nil,false)
          if pick=="rename" then
            dest=altPath;status="RENAMED";renamed=true
          elseif pick=="skip" then
            action,status="skip","SKIP"
          else
            cancelled=true
          end
        end
      elseif not cancelled then
        local existing=(fs.isfile(dest) or fs.isdir(dest)) and dest or nil
        if existing then
          if fs.isfile(existing) then previous=digestOf(self,fs,existing) end
          if digestEq(previous,digest)==true then
            action,status="reuse","REUSED"
          else
            local alt,altPath=altName(fs,target,base,taken)
            local canReplace=previous~=nil and digest~=nil
            local pick=askConflict(self,opts,base,alt,existing,canReplace)
            if pick=="rename" then
              dest=altPath;status="RENAMED";renamed=true
            elseif pick=="replace" and canReplace then
              action,status="replace","REPLACE"
            elseif pick=="skip" then
              action,status="skip","SKIP"
            else
              cancelled=true
            end
          end
        end
      end
      if cancelled then break end
      if action~="skip" then
        local entry={src=row.path,name=baseName(dest),dest=dest,action=action,status=status,
          renamed=renamed,digest=digest,previous=previous,row=row}
        plan[#plan+1]=entry
        if not taken[pathKey(dest)] then taken[pathKey(dest)]=entry end
      else
        report.skipped=report.skipped+1
        report.rows[#report.rows+1]={path=row.path,name=row.name,status="SKIP"}
      end
    end
  end
  if cancelled then
    self:notice("COLLECT CANCELLED")
    return nil
  end
  if #plan==0 then
    report.notice=reportNotice(report)
    self.collectReportData=report
    self:notice(report.failed>0 and ("COLLECT FAILED / "..report.errors[1]) or
      (report.offline>0 and ("OFFLINE "..report.offline.." / NOTHING COPIED") or report.notice))
    return report
  end

  if opts.confirm then
    local nt,overwrites=0,0
    for _,p in ipairs(plan) do
      nt=nt+#p.row.takes
      if p.action=="replace" then overwrites=overwrites+1 end
    end
    local warning=overwrites>0 and ("，覆盖 "..overwrites.." 个文件不可撤销") or ""
    local pick=self:menu({"确认收集并更新工程引用 / COLLECT  "..nt.." TAKES"..warning.."  →  "..target,
      "取消 / CANCEL"})
    if pick~=1 then return self:notice("COLLECT CANCELLED") end
  end
  -- Menus can be open for a long time. Never start a write after a switch,
  -- a Save As to another destination, an edit or the start of recording.
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if not self:same() or version~=projectVersion() or targetDirFor(self,opts)~=(not staged and target or nil) then
    return self:notice("PROJECT CHANGED")
  end
  -- The destination must exist and be writable before anything is linked.
  if not fs.isdir(target) then
    local ok,e=fs.mkdir(target)
    if not ok and not fs.isdir(target) then
      report.failed=#plan
      report.errors[#report.errors+1]="MEDIA FOLDER FAILED: "..tostring(e or target)
      report.notice=reportNotice(report)
      self.collectReportData=report
      self:notice("MEDIA FOLDER FAILED")
      return report
    end
  end
  local probe=join(target,".marine-write-probe")
  if fs.isfile(probe) or fs.isdir(probe) then probe=uniquePath(fs,target,".marine-write-probe-","") end
  local wrote,werr=fs.write(probe,0,"")
  if not wrote then
    report.failed=#plan
    report.errors[#report.errors+1]="MEDIA FOLDER READ-ONLY: "..tostring(werr or target)
    report.notice=reportNotice(report)
    self.collectReportData=report
    self:notice("MEDIA FOLDER READ-ONLY")
    return report
  end
  pcall(fs.remove,probe)

  -- Copy phase: temporary name then rename; never overwrite an existing file.
  local committed={}
  local function failEntry(p,status,msg)
    p.status=status
    p.error=msg
    report.failed=report.failed+1
    report.errors[#report.errors+1]=p.name..": "..tostring(msg)
    report.rows[#report.rows+1]={path=p.src,dest=p.dest,name=p.name,status=status,error=msg}
  end
  local function copyMatches(p,tmp)
    if not p.digest then return true end
    p.destDigest=digestOf(self,fs,tmp)
    if not p.destDigest then return false end
    local same=digestEq(p.destDigest,p.digest)
    if same~=nil then return same end
    -- Non-ASCII paths on Windows can switch fingerprint formats. In that
    -- case compare the source to its own original digest after copying.
    return digestEq(digestOf(self,fs,p.src),p.digest)==true
  end
  for _,p in ipairs(plan) do
    if p.action=="copy" then
      local tmp=uniquePath(fs,target,".marine-tmp-",p.name)
      local ok,e=copyFile(self,p.src,tmp)
      if not ok then
        failEntry(p,"FAILED",e or "COPY FAILED")
      elseif fs.isfile(p.dest) or fs.isdir(p.dest) then
        pcall(fs.remove,tmp)
        failEntry(p,"CONFLICT","TARGET EXISTS")
      elseif not copyMatches(p,tmp) then
        pcall(fs.remove,tmp)
        failEntry(p,"CONFLICT","FILE CHANGED")
      else
        local moved,me=fs.rename(tmp,p.dest)
        if not moved or not fs.isfile(p.dest) then
          pcall(fs.remove,tmp)
          failEntry(p,"FAILED",me or "RENAME FAILED")
        else
          p.status="COPIED"
          report.copied=report.copied+1
          if p.renamed then report.renamed=report.renamed+1 end
          committed[#committed+1]=p
          report.rows[#report.rows+1]={path=p.src,dest=p.dest,name=p.name,status="COPIED"}
        end
      end
    elseif p.action=="reuse" then
      -- The earlier planned copy of an identical source could have failed.
      if not fs.isfile(p.dest) or digestEq(digestOf(self,fs,p.dest),p.digest)~=true then
        failEntry(p,"CONFLICT","TARGET CHANGED")
      else
        p.status="REUSED"
        report.reused=report.reused+1
        committed[#committed+1]=p
        report.rows[#report.rows+1]={path=p.src,dest=p.dest,name=p.name,status="REUSED"}
      end
    elseif p.action=="replace" then
      local tmp=uniquePath(fs,target,".marine-new-",p.name)
      local ok,e=copyFile(self,p.src,tmp)
      if not ok then
        failEntry(p,"FAILED",e or "COPY FAILED")
      elseif not fs.isfile(p.dest) or digestEq(digestOf(self,fs,p.dest),p.previous)~=true or
          not copyMatches(p,tmp) then
        pcall(fs.remove,tmp)
        failEntry(p,"CONFLICT","FILE CHANGED")
      else
        local bak=uniquePath(fs,target,".marine-old-",p.name)
        local moved,me=fs.rename(p.dest,bak)
        if not moved then
          pcall(fs.remove,tmp)
          failEntry(p,"FAILED",me or "BACKUP FAILED")
        else
          local swapped,se=fs.rename(tmp,p.dest)
          if not swapped then
            fs.rename(bak,p.dest)
            pcall(fs.remove,tmp)
            failEntry(p,"FAILED",se or "REPLACE FAILED")
          else
            local removed=fs.remove(bak)
            p.status="REPLACED"
            report.replaced=report.replaced+1
            if p.renamed then report.renamed=report.renamed+1 end
            committed[#committed+1]=p
            if not removed then report.errors[#report.errors+1]=p.name..": OLD COPY KEPT AS "..baseName(bak) end
            report.rows[#report.rows+1]={path=p.src,dest=p.dest,name=p.name,status="REPLACED"}
          end
        end
      end
    end
  end

  -- Link phase: one undo block covers every switched take.
  if self.compare then self:cancelMix() end
  local txn={began=false}
  for _,p in ipairs(committed) do
    local n,err=rewireEntry(self,{new=p.dest,takes=p.row.takes},txn)
    if n then
      p.relinked=n
      report.relinked=report.relinked+n
    else
      p.status="LINK FAILED"
      p.error=err
      report.failed=report.failed+1
      report.errors[#report.errors+1]=p.name..": "..tostring(err)
      report.rows[#report.rows+1]={path=p.src,dest=p.dest,name=p.name,status="LINK FAILED",error=err}
    end
  end
  if txn.began then
    r.Undo_EndBlock2(0,"MARINE - Collect media to project",-1)
  end
  if report.relinked>0 then
    if r.UpdateArrange then r.UpdateArrange() end
    self.rackNext=nil
  end

  -- Remember what each file looked like so later relinks can verify content.
  for _,row in ipairs(scan.rows) do
    if row.online then
      local d=nil
      for _,p in ipairs(plan) do
        if p.row==row then d=p.digest break end
      end
      d=d or digestOf(self,fs,row.path)
      if d then self:mediaRememberFingerprint(row.path,d) end
    end
  end
  for _,p in ipairs(committed) do
    if p.status=="COPIED" or p.status=="REPLACED" or p.status=="REUSED" then
      local d=p.destDigest or p.digest or digestOf(self,fs,p.dest)
      if d then self:mediaRememberFingerprint(p.dest,d) end
    end
  end

  report.notice=reportNotice(report)
  self.collectReportData=report
  if staged then
    self:notice("STAGED IN TEMP / "..report.notice)
  elseif report.failed>0 then
    self:notice(report.notice.." / "..report.errors[1])
  else
    self:notice(report.notice)
  end
  return report
end

-- ---------------------------------------------------------------------------
--  Relink: preview offline sources against a new root, then apply on confirm
-- ---------------------------------------------------------------------------
local function commonRoot(paths)
  if #paths==0 then return nil end
  local root=dirName(paths[1])
  if root=="" then return nil end
  for _,p in ipairs(paths) do
    while root~="" and not inside(root,p) do
      local up=dirName(root:sub(1,-2))
      if up==root then root="" break end
      root=up
    end
    if root=="" then return nil end
  end
  return root
end

local function setCandidate(self,fs,entry,cand,method,note)
  entry.new=cand
  entry.method=method
  if not cand then
    entry.status,entry.action="MISSING","skip"
    entry.note=note or "NO TARGET"
    return
  end
  if note then entry.note=note else entry.note=nil end
  local st,why,digest=verifyCandidate(self,fs,entry,cand)
  entry.previewDigest=digest
  entry.status=st
  entry.action=st=="READY" and "apply" or "skip"
  if why then entry.note=entry.note and (entry.note.." / "..why) or why end
end
local function driveNote(entry)
  if entry.new and not entry.driveChange then
    local a,b=driveOf(entry.old),driveOf(entry.new)
    if a~="" and b~="" and a:lower()~=b:lower() then
      entry.driveChange="DRIVE "..a:upper().."->"..b:upper()
      entry.note=entry.note and (entry.note.." / "..entry.driveChange) or entry.driveChange
    end
  end
end

function work:relinkStart(opts)
  opts=opts or {}
  if not self:same() then return self:notice("PROJECT CHANGED") end
  self.relink=nil
  local version=projectVersion()
  local fs=fsOf(self)
  local scan=self:mediaScan()
  -- Basket candidates are persisted in the project too. Include the ones that
  -- are offline so the tray can be relocated together with project takes.
  local basketOffline,projectKeys={},{}
  for _,row in ipairs(scan.offline) do projectKeys[pathKey(row.path)]=true end
  if self.projectValue then
    for i=1,6 do
      local p=self:projectValue("basket."..i)
      if type(p)=="string" and p~="" then
        local online
        if r.file_exists then online=r.file_exists(p) and true or false
        else online=fs.isfile(p) and true or false end
        if not online and not projectKeys[pathKey(p)] then
          local dup=false
          for _,q in ipairs(basketOffline) do if pathKey(q.path)==pathKey(p) then dup=true break end end
          if not dup then basketOffline[#basketOffline+1]={path=p,slot=i} end
        end
      end
    end
  end
  if #scan.offline==0 and #basketOffline==0 then
    self.relink=nil
    self:notice("NO OFFLINE MEDIA")
    return nil
  end
  local newRoot=opts.root
  if newRoot==nil then
    local defaultRoot=trimPath((self.directory or ""):gsub("[/\\]+$",""))
    if not r.GetUserInputs then return self:notice("NO NEW ROOT") end
    local ok,v=r.GetUserInputs("MARINE  /  RELINK MEDIA",1,
      "新库根目录 / NEW ROOT,extrawidth=420,separator="..string.char(31),defaultRoot)
    if not ok or not self:same() then return nil end
    newRoot=v
  end
  newRoot=trimPath(newRoot)
  local manual=opts.manual or {}
  local manualOnly=newRoot=="" and next(manual)~=nil
  if newRoot=="" and not manualOnly then return self:notice("NO NEW ROOT") end
  if newRoot~="" then
    if newRoot:sub(-1)~="/" then newRoot=newRoot.."/" end
    if not fs.isdir(newRoot) then return self:notice("NEW ROOT NOT FOUND") end
  end
  local offlinePaths={}
  for _,row in ipairs(scan.offline) do offlinePaths[#offlinePaths+1]=row.path end
  for _,row in ipairs(basketOffline) do offlinePaths[#offlinePaths+1]=row.path end
  local oldRoot=opts.oldRoot
  if oldRoot~=nil then
    oldRoot=trimPath(oldRoot)
    if oldRoot~="" and oldRoot:sub(-1)~="/" then oldRoot=oldRoot.."/" end
  else
    oldRoot=commonRoot(offlinePaths)
  end
  local plan={proj=self.proj,newRoot=newRoot,oldRoot=oldRoot,rows={},version=version}

  -- One preview row: locate by root, unique name, fingerprint or manual path,
  -- then verify identity before it may be written.
  local function build(entry)
    local old=entry.old
    if newRoot~="" then
      -- Directory relocation first: old root -> new root, relative layout kept.
      local cand
      if oldRoot and oldRoot~="" and inside(oldRoot,old) then
        local rel=norm(old):sub(#oldRoot+1)
        local c=newRoot..rel
        if c~=old and fs.isfile(c) then cand=c end
      end
      if cand then
        setCandidate(self,fs,entry,cand,"ROOT")
      else
        local matches=findByName(newRoot,entry.name)
        if #matches==1 then
          setCandidate(self,fs,entry,matches[1],"NAME")
        elseif #matches>1 then
          local hit
          if entry.fp then
            local hits={}
            for _,m in ipairs(matches) do
              if digestOf(self,fs,m)==entry.fp then hits[#hits+1]=m end
            end
            if #hits==1 then hit=hits[1] end
          end
          if hit then
            setCandidate(self,fs,entry,hit,"CONTENT")
          else
            entry.status,entry.action="AMBIGUOUS","skip"
            entry.candidates=matches
            entry.note=#matches.." SAME NAME / PICK ONE"
            if entry.fp then entry.note=entry.note.." / CONTENT NOT UNIQUE" end
          end
        else
          local hit=contentFind(self,fs,newRoot,old,entry.fp)
          if hit then
            entry.status,entry.new,entry.method="READY",hit,"CONTENT"
            entry.action="apply"
            entry.note="RENAMED / CONTENT MATCH"
          else
            entry.status,entry.note="MISSING","NOT FOUND UNDER NEW ROOT"
          end
        end
      end
    end
    if manual[old] then
      entry.manual=true
      setCandidate(self,fs,entry,trimPath(manual[old]),"MANUAL","MANUAL LOCATE")
    end
    driveNote(entry)
    plan.rows[#plan.rows+1]=entry
  end

  for _,row in ipairs(scan.offline) do
    build({old=row.path,name=row.name,takes=row.takes,count=#row.takes,
      length=row.length,channels=row.channels,fp=self:mediaFingerprint(row.path),
      status="MISSING",action="skip"})
  end
  for _,b in ipairs(basketOffline) do
    build({old=b.path,name=baseName(b.path),takes={},count=0,basketSlot=b.slot,
      fp=self:mediaFingerprint(b.path),status="MISSING",action="skip"})
  end
  self.relink=plan
  plan.summary=self:relinkSummary(plan)
  self:notice(plan.summary)
  return plan
end

function work:relinkSummary(plan)
  plan=plan or self.relink
  if not plan then return "NO RELINK PREVIEW" end
  local n={READY=0,CONFLICT=0,AMBIGUOUS=0,MISSING=0}
  for _,e in ipairs(plan.rows) do n[e.status]=(n[e.status] or 0)+1 end
  return string.format("RELINK PREVIEW  READY %d / CONFLICT %d / AMBIG %d / MISSING %d",
    n.READY,n.CONFLICT,n.AMBIGUOUS,n.MISSING)
end

function work:relinkManual(old,new)
  local plan=self.relink
  if not plan or plan.proj~=self.proj then return self:notice("NO RELINK PREVIEW") end
  local entry
  for _,e in ipairs(plan.rows) do
    if pathKey(e.old)==pathKey(old) then entry=e break end
  end
  if not entry then return self:notice("NOT AN OFFLINE ITEM") end
  new=trimPath(new)
  if new=="" then return self:notice("NO TARGET FILE") end
  local fs=fsOf(self)
  if not fs.isfile(new) then
    entry.new,entry.method,entry.manual=nil,nil,nil
    entry.status,entry.action="MISSING","skip"
    entry.note="MANUAL TARGET MISSING"
    self:notice("TARGET NOT FOUND")
    return entry
  end
  entry.manual=true
  entry.driveChange=nil
  setCandidate(self,fs,entry,new,"MANUAL","MANUAL LOCATE")
  driveNote(entry)
  plan.summary=self:relinkSummary(plan)
  self:notice("LOCATED / "..entry.status)
  return entry
end

function work:relinkLocate(entry)
  local plan=self.relink
  if not plan or plan.proj~=self.proj then return self:notice("NO RELINK PREVIEW") end
  if not entry then return end
  if not r.GetUserInputs then return self:notice("NO FILE DIALOG") end
  local ok,v=r.GetUserInputs("MARINE  /  LOCATE OFFLINE MEDIA",1,
    "文件路径 / FILE,extrawidth=460,separator="..string.char(31),entry.new or entry.old)
  if not ok or not self:same() then return end
  return self:relinkManual(entry.old,v)
end

function work:relinkCancel()
  local had=self.relink~=nil
  self.relink=nil
  self:notice(had and "RELINK CANCELLED" or "NO RELINK PREVIEW")
end

function work:relinkApply(plan,opts)
  opts=opts or {}
  plan=plan or self.relink
  if not plan or plan.proj~=self.proj or not self:same() then return self:notice("NO RELINK PREVIEW") end
  if plan.done then return self:notice("RELINK ALREADY APPLIED") end
  if plan~=self.relink then return self:notice("NO RELINK PREVIEW") end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if plan.version~=projectVersion() then
    self.relink=nil
    return self:notice("PROJECT CHANGED")
  end
  if self.compare then self:cancelMix() end
  local fs=fsOf(self)
  local report={applied=0,takes=0,skipped=0,conflicts=0,failed=0,errors={},rows={}}
  local txn,applied={},{}
  for _,e in ipairs(plan.rows) do
    local approved=opts.replaceConflicts and e.status=="CONFLICT" and e.new
    local want=e.action=="apply" or approved
    if not want then
      report.skipped=report.skipped+1
      if e.status=="CONFLICT" then report.conflicts=report.conflicts+1 end
      e.lastResult=(e.status=="CONFLICT") and "SKIP CONFLICT" or "SKIPPED"
    elseif not e.new or not fs.isfile(e.new) then
      e.lastResult="MISSING"
      report.failed=report.failed+1
      report.errors[#report.errors+1]=e.name..": TARGET MISSING"
      report.rows[#report.rows+1]={old=e.old,new=e.new,status="MISSING",name=e.name}
    else
      -- Re-check content right before writing; the plan may be stale.
      local st,_,digest=verifyCandidate(self,fs,e,e.new)
      if st=="MISSING" then
        e.lastResult="MISSING"
        report.failed=report.failed+1
        report.errors[#report.errors+1]=e.name..": TARGET MISSING"
      elseif fs.isfile(e.old) or (e.previewDigest and e.previewDigest~=digest) then
        -- A confirmation names only the files in the original preview.
        e.status,e.action,e.lastResult="CHANGED","skip","FILE CHANGED"
        report.failed=report.failed+1
        report.errors[#report.errors+1]=e.name..": FILE CHANGED"
      elseif st=="CONFLICT" and not approved then
        e.status,e.action="CONFLICT","skip"
        e.lastResult="SKIP CONFLICT"
        report.conflicts=report.conflicts+1
        report.skipped=report.skipped+1
      else
        local entry={new=e.new,takes=e.takes,old=e.old}
        local n,err=rewireEntry(self,entry,txn)
        if n then
          e.status,e.lastResult="RELINKED","RELINKED"
          e.relinked=n
          report.applied=report.applied+1
          report.takes=report.takes+n
          applied[#applied+1]=e
          report.rows[#report.rows+1]={old=e.old,new=e.new,status="RELINKED",name=e.name,takes=n}
        else
          e.lastResult="FAILED: "..tostring(err)
          report.failed=report.failed+1
          report.errors[#report.errors+1]=e.name..": "..tostring(err)
          report.rows[#report.rows+1]={old=e.old,new=e.new,status="FAILED",name=e.name,error=err}
        end
      end
    end
  end
  if txn.began then
    r.Undo_EndBlock2(0,"MARINE - Relink offline media",-1)
    if r.UpdateArrange then r.UpdateArrange() end
    self.rackNext=nil
  end
  for _,e in ipairs(applied) do
    local fp=e.fp or self:mediaFingerprint(e.old)
    local nd=digestOf(self,fs,e.new)
    if nd and (not fp or digestEq(fp,nd)~=false) then self:mediaRememberFingerprint(e.new,nd) end
    self:mediaForgetFingerprint(e.old)
  end
  -- Basket candidates that pointed at a relocated file follow the new path so
  -- the tray does not keep a stale OFFLINE marker. Other slots stay untouched.
  if #applied>0 and self.setProjectValue and self.projectValue then
    local moved,touched={},false
    for _,e in ipairs(applied) do moved[pathKey(e.old)]=e.new end
    for i=1,6 do
      local pth=self:projectValue("basket."..i)
      if type(pth)=="string" and pth~="" then
        local np=moved[pathKey(pth)]
        if np and np~=pth then
          self:setProjectValue("basket."..i,np)
          touched=true
        end
      end
    end
    if touched then
      local states=self.pageStates
      local st=states and states.BASKET
      if st then st.version=nil;st.offline=nil;st.offlineAt=nil end
    end
  end
  plan.done=report.applied>0 or nil
  plan.report=report
  if report.applied>0 then plan.summary=self:relinkSummary(plan) end
  if self.relink==plan and plan.done then self.relink=nil end
  local post=self:mediaScan()
  report.offline=#post.offline
  report.notice=string.format("RELINK %d / TAKES %d / SKIP %d / FAIL %d / OFFLINE %d",
    report.applied,report.takes,report.skipped,report.failed,report.offline)
  local shown=report.notice
  if report.failed>0 and report.errors[1] then shown=shown.." / "..report.errors[1] end
  self.relinkReport=report
  if report.applied>0 then
    self:notice(shown)
  elseif report.conflicts>0 and report.failed==0 then
    self:notice("CONFIRM REPLACE CONFLICTS / "..report.notice)
  elseif report.failed>0 then
    self:notice("RELINK FAILED / "..report.errors[1])
  else
    self:notice("RELINK NOTHING APPLIED")
  end
  return report
end

function work:relinkConfirmReplace(plan)
  plan=plan or self.relink
  if not plan or plan~=self.relink or plan.proj~=self.proj or not self:same() then return self:notice("NO RELINK PREVIEW") end
  local n,ready=0,0
  for _,e in ipairs(plan.rows) do
    if e.status=="CONFLICT" and e.new then n=n+1 end
    if e.action=="apply" then ready=ready+1 end
  end
  if n==0 then return self:relinkApply(plan) end
  local extra=ready>0 and ("，同时应用 "..ready.." 个就绪项") or ""
  local pick=self:menu({"确认替换 "..n.." 个同名异内容项"..extra.." / REPLACE CONFLICTS（只改工程引用，不改文件）","取消 / CANCEL"})
  if pick~=1 then
    if self.relink==plan then self.relink=nil end
    self:notice("RELINK UNCHANGED")
    return nil
  end
  return self:relinkApply(plan,{replaceConflicts=true})
end

local function relinkRowText(i,e)
  local tag=e.status
  if e.method then tag=e.method.." "..tag end
  if e.driveChange then tag=tag.."  "..e.driveChange end
  return i.."  "..e.old.."  →  "..(e.new or "-").."  ["..tag.."]"
end

function work:relinkPreviewMenu(plan)
  plan=plan or self.relink
  if not plan or plan~=self.relink or plan.proj~=self.proj or not self:same() then return self:notice("NO RELINK PREVIEW") end
  local ready,conflicts=0,0
  for _,e in ipairs(plan.rows) do
    if e.status=="READY" or e.status=="RELINKED" then ready=ready+1 end
    if e.status=="CONFLICT" and e.new then conflicts=conflicts+1 end
  end
  local choices={}
  for i,e in ipairs(plan.rows) do choices[#choices+1]=relinkRowText(i,e) end
  local rowCount=#choices
  choices[#choices+1]="APPLY  "..ready.." READY  /  确认写入工程（一次撤销）"
  if conflicts>0 then
    choices[#choices+1]="REPLACE  "..conflicts.."  CONFLICT  /  同名异内容替换（需确认）"
  end
  choices[#choices+1]="CANCEL  /  取消预览（不改工程）"
  local pick=self:menu(choices)
  if not pick or pick==0 then
    if self.relink==plan then self.relink=nil end
    return self:notice("RELINK UNCHANGED")
  end
  if pick<=rowCount then
    self:relinkLocate(plan.rows[pick])
    if not self:same() or self.relink~=plan then return end
    -- Keep the preview open after locating so the next confirm is explicit.
    return self:relinkPreviewMenu(plan)
  elseif pick==rowCount+1 then
    return self:relinkApply(plan)
  elseif conflicts>0 and pick==rowCount+2 then
    return self:relinkConfirmReplace(plan)
  end
  self:relinkCancel()
end

-- Entry from the PROJ button. Scanning is read-only; every 写入 asks again.
function work:projectMediaMenu()
  if not self:same() then return end
  local scan=self:mediaScan()
  local offline=#scan.offline
  local pick=self:menu({
    "收集到工程 Media（复制并更新引用）/ COLLECT  "..scan.paths.." FILES / "..scan.takes.." TAKES",
    "检测离线 / CHECK OFFLINE  "..(offline>0 and (offline.." OFFLINE") or "ALL ONLINE"),
    "批量重定位预览… / RELINK OFFLINE MEDIA…",
    "取消 / CANCEL",
  })
  if pick==1 then return self:collectMediaStart({confirm=true})
  elseif pick==2 then
    local after=self:mediaScan()
    local n=#after.offline
    local msg=n==0 and ("MEDIA ONLINE  "..after.paths.." FILES / "..after.takes.." TAKES")
      or ("OFFLINE "..n.." / "..after.paths.." FILES")
    self:notice(msg)
    return after
  elseif pick==3 then
    local plan=self:relinkStart()
    if plan then return self:relinkPreviewMenu(plan) end
  end
end

-- The PowerShell command encoder is pure Lua; exposed for the test suite.
function work:mediaPSEncode(script)
  return base64(utf16le(tostring(script)))
end
end)()
