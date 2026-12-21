-- A session-only audio directory. Read one level in small batches, only while
-- visible. The native Media Explorer remains available for audition and import.
do
local r=reaper
local audio={wav=true,wave=true,flac=true,aif=true,aiff=true,mp3=true,ogg=true,
             opus=true,m4a=true,wv=true,caf=true,mp2=true,w64=true}
local function parent(path)
  local up=path:gsub("[/\\]+$",""):match("^(.*[/\\])")
  return up and up~=path and up or nil
end
function work:fileFilter(s)
  self.fileQuery=s
  local result={}
  local needle=s:lower()
  for _,row in ipairs(self.files or {}) do
    if (not self.fileType or self.fileType==row.type) and
       row.name:lower():find(needle,1,true) then result[#result+1]=row end
  end
  self.fileRows=result
  self.offsets[3],self.rackNext=0,nil
end
function work:fileFolder(dir,refresh)
  if not dir then
    local ok,path=r.GetUserFileNameForRead(self.directory or "","选择任意音频文件以浏览所在文件夹","")
    if not ok or not self:same() then return end
    dir=path:match("^(.*[/\\])")
  end
  if not dir then return end
  if not refresh then self.fileType,self.fileQuery=nil,"" end
  self.directory,self.files,self.fileTypes=dir,{},{}
  self.scan={dir=dir,i=0,dirs=true}
  r.EnumerateFiles(dir,-1)
  r.EnumerateSubdirectories(dir,-1)
  self:fileFilter(self.fileQuery or "")
end
function work:scanFiles()
  local scan=self.scan
  if not scan then return end
  self.rackNext=nil
  for j=1,128 do
    local read=scan.dirs and r.EnumerateSubdirectories or r.EnumerateFiles
    local name=read(scan.dir,scan.i)
    if not name then
      if scan.dirs then scan.dirs=false;scan.i=0
      else
        self.scan=nil
        table.sort(self.files,function(a,b)
          if a.dir~=b.dir then return a.dir end
          return a.sort<b.sort
        end)
        self:fileFilter(self.fileQuery)
        break
      end
    else
      scan.i=scan.i+1
      local ext=(name:match("%.([^.]+)$") or ""):lower()
      if not name:match("^%.") and (scan.dirs or audio[ext]) then
        local tag=scan.dirs and "DIR" or ext:upper()
        self.fileTypes[tag]=(self.fileTypes[tag] or 0)+1
        self.files[#self.files+1]={name=name,sort=name:lower(),type=tag,dir=scan.dirs,
          path=scan.dir..name..(scan.dirs and scan.dir:sub(-1) or "")}
      end
    end
  end
end
function work:fileAction(cmd,right)
  if cmd=="open" then
    if self.fileOpen then self.fileOffset=self.offsets[3];self.offsets[3]=self.routeOffset
    else self.routeOffset=self.offsets[3];self.offsets[3]=self.fileOffset end
    self.fileOpen=not self.fileOpen
    self.fileRows=self.fileRows or {}
    self.fileQuery=self.fileQuery or ""
  elseif cmd=="pick" then self:fileFolder(right and self.directory or nil,right)
  elseif cmd=="up" then
    local dir=self.directory and parent(self.directory)
    if dir then self:fileFolder(dir) end
  elseif cmd=="find" then
    local ok,s=r.GetUserInputs("MARINE  /  FILES",1,"在当前目录查找,extrawidth=180",self.fileQuery)
    if ok and self:same() then self:fileFilter(s) end
  elseif cmd=="clear" then self:fileFilter("")
  elseif cmd=="type" and self.fileTypes then
    local keys,menu={},{"全部格式 / ALL"}
    for key in pairs(self.fileTypes) do keys[#keys+1]=key end
    table.sort(keys)
    for _,key in ipairs(keys) do menu[#menu+1]=key.."   "..self.fileTypes[key] end
    local i=right and 1 or self:menu(menu)
    if i>0 then self.fileType=keys[i-1];self:fileFilter(self.fileQuery) end
  end
  self.rackNext=nil
end

-- Dropping is explicit. No temporary changes to selection, edit cursor, clipboard
-- or transport. Never create an item until the source and destination are valid.
local function placeAudio(tr,row,pos,lane)
  local source=r.PCM_Source_CreateFromFile(row.path)
  if not source then return "CANNOT OPEN AUDIO" end
  local length,qn=r.GetMediaSourceLength(source)
  if qn or not length or length<=0 then r.PCM_Source_Destroy(source);return "UNSUPPORTED AUDIO" end
  local item=r.AddMediaItemToTrack(tr)
  local take=item and r.AddTakeToMediaItem(item)
  if not take or not r.SetMediaItemTake_Source(take,source) then
    if item then r.DeleteTrackMediaItem(tr,item) end
    r.PCM_Source_Destroy(source)
    return "CANNOT ADD AUDIO"
  end
  r.SetMediaItemInfo_Value(item,"D_POSITION",pos)
  r.SetMediaItemInfo_Value(item,"D_LENGTH",length)
  if lane then r.SetMediaItemInfo_Value(item,"I_FIXEDLANE",lane) end
  r.GetSetMediaItemTakeInfo_String(take,"P_NAME",row.name,true)
  r.UpdateItemInProject(item)
  return nil,"Insert audio"
end

-- Check explicit sends and enabled folder/master paths before adding a send.
local function sendError(src,dst)
  if src==dst then return "SAME TRACK" end
  for i=0,r.GetTrackNumSends(src,0)-1 do
    if r.GetTrackSendInfo_Value(src,0,i,"P_DESTTRACK")==dst then return "SEND EXISTS" end
  end
  local queue,seen={dst},{}
  while #queue>0 do
    local t=table.remove(queue)
    if t==src then return "FEEDBACK BLOCKED" end
    if not seen[t] then
      seen[t]=true
      for j=0,r.GetTrackNumSends(t,0)-1 do
        queue[#queue+1]=r.GetTrackSendInfo_Value(t,0,j,"P_DESTTRACK")
      end
      if get_tr_num(t,"B_MAINSEND",0)>0 then queue[#queue+1]=r.GetParentTrack(t) end
    end
  end
end
local function commit(self,d,tr,pos,lane)
  if not self:same() or not self:validTrack(tr) or not self:validTrack(d.src or tr) then return end
  if (r.GetPlayState()&4)~=0 or d.recording then return self:notice("RECORDING") end
  local err,undo
  if d.kind=="ADD FX" then return self:insertFromLibrary(tr,d.data,true)
  elseif d.kind=="SAMPLE" then err,undo=placeAudio(tr,d.data,pos,lane)
  elseif d.kind=="COPY FX" then
    if d.src==tr then return self:notice("SAME TRACK") end
    if not d.guid or r.TrackFX_GetFXGUID(d.src,d.data)~=d.guid then return self:notice("FX CHANGED") end
    local count=r.TrackFX_GetCount(tr)
    r.TrackFX_CopyToTrack(d.src,d.data,tr,count,false)
    if r.TrackFX_GetCount(tr)>count then undo="Copy FX" else err="COPY FAILED" end
  elseif d.kind=="SEND" then
    err=sendError(d.src,tr)
    if not err then
      if r.CreateTrackSend(d.src,tr)>=0 then undo="Create send" else err="SEND FAILED" end
    end
  end
  if undo then
    r.Undo_OnStateChangeEx2(0,"MARINE - "..undo,-1,-1)
    r.UpdateArrange()
    self.rackNext,self.index=nil,nil
  end
  self:notice(err or (d.kind.." OK"))
end
function work:beginDrop(kind,src,data,label)
  self.cargo={kind=kind,src=src,data=data,label=label,x=self.x,y=self.y,shift=self.shift,
      guid=kind=="COPY FX" and r.TrackFX_GetFXGUID and r.TrackFX_GetFXGUID(src,data),
      recording=(r.GetPlayState()&4)~=0}
  drag_mode="transfer"
end
local function external()
  if not r.GetThingFromPoint or not r.GetTrackFromPoint then return end
  local x,y=r.GetMousePosition()
  local t,what=r.GetThingFromPoint(x,y)
  local track,flags=r.GetTrackFromPoint(x,y)
  if not track or t and t~=track or not what then return end
  if what=="arrange" and (flags&1)==0 then
    local pos=r.GetSet_ArrangeView2(0,false,x,x+1)
    if r.GetToggleCommandState(1157)==1 then pos=r.SnapToGrid(0,pos) end
    local lane=get_tr_num(track,"I_FREEMODE",0)==2 and ((flags>>8)&255) or nil
    return track,max(0,pos),lane
  end
  if what:match("^tcp") or what:match("^mcp") then return track end
end
function work:dropFrame()
  local d=self.cargo
  if not d then return end
  if self.right or not self:same() or not self.rackWide then
    self.cargo=nil;drag_mode=nil;return
  end
  if abs(self.x-d.x)+abs(self.y-d.y)>=6 then d.moved=true end
  if not self.down then self.cargo=nil end
  if not d.moved then
    if not self.down and self:validTrack(d.src) then
      if d.kind=="SEND" then self:chooseTrack(d.src,d.shift)
      elseif d.kind=="COPY FX" and self:target()==d.src and
             (not d.guid or r.TrackFX_GetFXGUID(d.src,d.data)==d.guid) then self:fx(d.src,d.data,"show") end
    end
    return
  end
  local tr,pos,lane=self.dropRow
  local outside=GFX.mouse_x<0 or GFX.mouse_x>=GFX.w or GFX.mouse_y<0 or GFX.mouse_y>=GFX.h
  if outside then tr,pos,lane=external() end
  if not self:validTrack(tr) or get_tr_num(tr,"IP_TRACKNUMBER",0)<=0 or d.src==tr then tr=nil end
  pos=pos or r.GetCursorPosition()
  if not self.down then
    if tr then commit(self,d,tr,pos,lane) else self:notice("DROP CANCELLED") end
    return
  end
  local line=d.kind.."   "..(tr and (">  "..floor(get_tr_num(tr,"IP_TRACKNUMBER",0)).."  "..self:trackLabel(tr)) or " / DRAG TO TRACK")
  if tr and d.kind=="SAMPLE" then line=line.."   AT "..string.format("%.3f",pos).." S" end
  local w=fit.rectW
  rect(10,260,w-20,25,tr and MINT or PINK_LL)
  self:text(line.."    /    "..d.label,19,269,w-38,DEEP)
end
end
