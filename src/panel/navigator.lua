-- TRACKS, FX library and Media Explorer. Browsing only changes session state.
do
local r=reaper
local function ask(title,caption,value)
  local ok,s=r.GetUserInputs("MARINE  /  "..title,1,caption..",extrawidth=180,separator="..string.char(31),value or "")
  if ok and work:same() then return s:match("^%s*(.-)%s*$") end
end

function work:resetNavigator()
  self:stopSample(true)
  self.navAnchor,self.navFocus,self.navFirst=nil,nil,nil
  self.query,self.matches,self.queryCount="",nil,nil
  self.catalogOpen,self.rackNext=false,nil
  self.offsets={0,0,0}
  self.trackMode,self.folder,self.folderName=nil,nil,nil
  self.chainMode,self.routeKind,self.routeMode=nil,nil,nil
  self.chainQuery,self.routeQuery="",""
  self.chainIndex,self.routeIndex,self.scrollGrab=nil,nil,nil
  self.wideOffsets,self.rackTrack=nil,nil
  self:clearDrop()
  self.fileOpen=false
  self.fileOffset,self.routeOffset=0,0
  self.bookmarks={chain=0,library=0}
end

function work:validTrack(t)
  return t and (not r.ValidatePtr2 or r.ValidatePtr2(0,t,"MediaTrack*"))
end

function work:matchTracks(query)
  local list={}
  local needle=query:lower()
  local mode=self.trackMode
  local stars={}
  if mode=="FAV" then for _,id in pairs(self.pins) do stars[id]=true end end
  local depth,root=0,nil
  for i=0,r.CountTracks(0)-1 do
    local t=r.GetTrack(0,i)
    if t then
      local delta=get_tr_num(t,"I_FOLDERDEPTH",0)
      if self.folder and not root and r.GetTrackGUID(t)==self.folder then root=depth end
      if (not self.folder or root) and
         (not mode or mode=="FAV" and stars[r.GetTrackGUID(t)] or
          mode=="SELECTED" and r.IsTrackSelected(t) or
          mode=="FOLDERS" and delta>0 or
          mode=="WITH FX" and r.TrackFX_GetCount(t)>0 or
          mode=="ARMED" and get_tr_num(t,"I_RECARM",0)>0 or
          mode=="MUTED" and get_tr_num(t,"B_MUTE",0)>0) and
         (needle=="" or self:trackLabel(t):lower():find(needle,1,true)) then list[#list+1]=i end
      depth=depth+delta
      if root and depth<=root then break end
    end
  end
  return list
end

function work:trackRows()
  local n=r.CountTracks(0)
  if self.query=="" and not self.trackMode and not self.folder then return n end
  if not self.matches or self.queryCount~=n then
    self.matches=self:matchTracks(self.query)
    self.queryCount=n
  end
  return #self.matches,self.matches
end

function work:setQuery(query)
  self.query,self.matches=query,nil
  self.offsets[1]=0
  self.rackNext=nil
end

function work:chooseTrack(t,extend)
  if self.lock then return self:notice("UNPIN TO SWITCH") end
  if not self:same() or not self:validTrack(t) then return end
  local prev=self.navAnchor
  if not self:validTrack(prev) or not r.IsTrackSelected or not r.IsTrackSelected(prev) then
    prev=r.GetSelectedTrack(0,0)
  end
  local range=extend and self:validTrack(prev) and r.SetTrackSelected and r.IsTrackSelected
  if range then
    local a=floor(get_tr_num(prev,"IP_TRACKNUMBER",0))-1
    local b=floor(get_tr_num(t,"IP_TRACKNUMBER",0))-1
    local lo,hi=min(a,b),max(a,b)
    if lo<0 then return end
    local _,matched=self:trackRows()
    if matched then
      local found=false
      for _,i in ipairs(matched) do if i==a then found=true;break end end
      if not found then range=false end
    end
    if range then
      -- Ranges are in the filtered order, even across pages. Do not select
      -- intervening tracks that are invisible to the user in the results.
      if r.PreventUIRefresh then r.PreventUIRefresh(1) end
      local ok=pcall(function()
        r.SetOnlyTrackSelected(prev)
        for k=1,matched and #matched or hi-lo+1 do
          local i=matched and matched[k] or lo+k-1
          if i>hi then break end
          if i>=lo and i~=a then
            local u=r.GetTrack(0,i)
            if u then r.SetTrackSelected(u,true) end
          end
        end
      end)
      if r.PreventUIRefresh then r.PreventUIRefresh(-1) end
      if not ok then return self:notice("SELECTION CHANGED") end
      self.navAnchor,self.navFocus,self.navFirst=prev,t,r.GetSelectedTrack(0,0)
      if r.UpdateArrange then r.UpdateArrange() end
    end
  end
  if not range then
    r.SetOnlyTrackSelected(t)
    self.navAnchor,self.navFocus,self.navFirst=t,nil,nil
  end
  if r.SetMixerScroll then r.SetMixerScroll(t) end
  self.rackNext=nil
end

function work:jumpTrack(s)
  if self.lock then return self:notice("UNPIN TO SWITCH") end
  local n=r.CountTracks(0)
  if n<1 then return self:notice("NO TRACKS") end
  local answer=s or ask("GO TO TRACK","输入轨号  1-"..n,"")
  if not answer then return end
  local i=tonumber(answer:match("^#?(%d+)$"))
  if not i or i<1 or i>n then return self:notice("TRACK NOT FOUND") end
  self.trackMode,self.folder,self.folderName=nil,nil,nil
  self:setQuery("")
  self.rackTrack=nil
  self:chooseTrack(r.GetTrack(0,i-1),false)
end

function work:findTrack()
  local s=ask("FIND TRACK","输入轨名或 #轨号",self.query)
  if not s then return end
  if s:match("^#%d+$") then return self:jumpTrack(s) end
  self:setQuery(s)
end

-- Native labels are kept verbatim for insertion. Only use explicit host type tags.
local instruments={vsti=true,vst3i=true,clapi=true,aui=true,lv2i=true,dxi=true}
local function fxInfo(label)
  local tag=label:match("^([%w]+)%s*:") or ""
  local inst=instruments[tag:lower()]
  local format=inst and tag:sub(1,-2):upper() or tag:upper()
  local name=label:gsub("^[%w]+%s*:%s*","")
  local maker
  -- Skip reported channel layouts after a vendor, e.g. (Cockos) (2->8ch).
  for suffix in name:gmatch("%(([^()]*)%)") do
    if not suffix:match("^%d") and not suffix:lower():match("^mono") and
       not suffix:lower():match("^stereo") then maker=suffix end
  end
  if format=="AU" then maker=name:match("^([^:]+):") or maker end
  return {format=format~="" and format or "OTHER",maker=maker or "OTHER",
          inst=inst,name=name,sort=name:lower(),label=label}
end

local function sortedCounts(counts)
  local list={}
  for key in pairs(counts) do list[#list+1]=key end
  table.sort(list,function(a,b) return a:lower()<b:lower() end)
  return list
end

-- Batch long menus so a table with hundreds of vendors never runs offscreen.
local function pick(self,all,keys,counts,current,titles)
  local labels={all}
  for i,key in ipairs(keys) do
    local name=titles and titles[i] or key
    labels[i+1]=(current==key and "• " or "")..name..(counts and "  ("..counts[key]..")" or "")
  end
  local offset=0
  if #keys>24 then
    local groups={all}
    for j=2,#labels,24 do
      groups[#groups+1]=labels[j].."  …  "..labels[min(#labels,j+23)]
    end
    local group=self:menu(groups)
    if group==0 then return false end
    if group==1 then return true end
    offset=(group-2)*24
    labels={all,table.unpack(labels,offset+2,min(#labels,offset+25))}
  end
  local i=self:menu(labels)
  if i==0 then return false end
  if i==1 then return true end
  return true,keys[offset+i-1],titles and titles[offset+i-1]
end

function work:trackFilter(folder,reset)
  local ok,key,title=true
  if folder then
    if not reset then
      local keys,names={},{}
      for i=0,r.CountTracks(0)-1 do
        local t=r.GetTrack(0,i)
        if t and get_tr_num(t,"I_FOLDERDEPTH",0)>0 then
          keys[#keys+1]=r.GetTrackGUID(t)
          names[#names+1]=string.rep("   ",r.GetTrackDepth and r.GetTrackDepth(t) or 0)..(i+1).."  "..self:trackLabel(t)
        end
      end
      if #keys==0 and not self.folder then return self:notice("NO TRACK FOLDERS") end
      ok,key,title=pick(self,"全部文件夹 / ALL FOLDERS",keys,nil,self.folder,names)
    end
    if ok then self.folder,self.folderName=key,title and title:match("^%s*(.*)") end
  else
    if not reset then
      ok,key=pick(self,"全部轨道 / ALL TRACKS",{"FOLDERS","FAV","SELECTED","WITH FX","ARMED","MUTED"},nil,self.trackMode,
        {"文件夹轨 / FOLDERS","收藏 / FAV","已选 / SELECTED","有插件 / WITH FX","录音准备 / ARMED","静音 / MUTED"})
    end
    if ok then self.trackMode=key end
  end
  if ok then self:setQuery(self.query) end
end

function work:filterFX(s)
  self.fxQuery=s
  local matches,formats,makers,stars={},{},{},{}
  for _,v in ipairs(self.fxStars) do stars[v]=true end
  local needle=s:lower()
  for _,item in ipairs(self.catalog or {}) do
    if (not self.instruments or item.inst) and (not self.starOnly or stars[item.label]) and
       item.label:lower():find(needle,1,true) then
      local format=not self.format or self.format==item.format
      local maker=not self.maker or self.maker==item.maker
      if maker then formats[item.format]=(formats[item.format] or 0)+1 end
      if format then makers[item.maker]=(makers[item.maker] or 0)+1 end
      if format and maker then matches[#matches+1]=item.label end
    end
  end
  self.fxResults,self.formats,self.makers=matches,formats,makers
  self.starKey,self.fxStarred=table.concat(self.fxStars,"\t"),stars
  self.offsets[2]=0
  self.rackNext=nil
end

function work:libraryFilter(which,reset)
  local counts=which=="format" and self.formats or self.makers
  local ok,key=true
  if not reset then
    ok,key=pick(self,which=="format" and "全部格式 / ALL FORMATS" or "全部厂商 / ALL MAKERS",
                sortedCounts(counts),counts,self[which])
  end
  if ok then self[which]=key;self:filterFX(self.fxQuery) end
end

function work:browseFX(refresh)
  if not r.EnumInstalledFX then return self:notice("FX LIBRARY UNAVAILABLE") end
  self.bookmarks[self.catalogOpen and "library" or "chain"]=self.offsets[2]
  if self.catalogOpen and not refresh then
    self.catalogOpen=false
  else
    -- Read the host's index only on first use or explicit refresh.
    if not self.catalog or refresh then
      local catalog,lookup={},{}
      while true do
        local ok,name=r.EnumInstalledFX(#catalog)
        if not ok then break end
        local item=fxInfo(name)
        catalog[#catalog+1]=item
        lookup[name]=item
      end
      table.sort(catalog,function(a,b)
        if a.format~=b.format then return a.format<b.format end
        if a.maker~=b.maker then return a.maker<b.maker end
        return a.sort<b.sort
      end)
      self.catalog,self.fxLookup=catalog,lookup
      self:filterFX(self.fxQuery or "")
    end
    self.catalogOpen=true
  end
  self.offsets[2]=self.bookmarks[self.catalogOpen and "library" or "chain"]
  self.rackNext=nil
end

function work:findFX()
  local s=ask("FIND FX","输入插件名称、厂商或格式",self.fxQuery)
  if s then self:filterFX(s) end
end

-- Use original zero-based positions after filtering. Never reorder a signal chain.
function work:filterRows(k,field,reset)
  local chain=k==2
  local ok,key=true
  if not field then
    key=reset and "" or ask(chain and "FIND IN CHAIN" or "FIND ROUTE",
        chain and "输入效果链中的插件名" or "输入源轨、目标轨或输出名",chain and self.chainQuery or self.routeQuery)
    if not key then return end
    field=chain and "chainQuery" or "routeQuery"
  elseif not reset then
    if chain then ok,key=pick(self,"全部插件 / ALL FX",{"ON","BYPASS","OFFLINE"},nil,self[field])
    elseif field=="routeKind" then
      ok,key=pick(self,"所有路由 / ALL ROUTES",{"TO","IN","HW"},nil,self[field],
                  {"发送 / SEND","接收 / RECEIVE","硬件输出 / HARDWARE"})
    else ok,key=pick(self,"所有状态 / ALL STATES",{"ACTIVE","MUTED"},nil,self[field]) end
  end
  if ok then
    self[field]=key
    if chain then self.chainIndex=nil else self.routeIndex=nil end
    self.offsets[k],self.rackNext=0,nil
  end
end

function work:route(tr,i,ns,nr)
  local kind=i<ns and 0 or i<ns+nr and -1 or 1
  local idx=i-(kind==0 and 0 or kind==-1 and ns or ns+nr)
  local dest=kind~=1 and r.GetTrackSendInfo_Value(tr,kind,idx,kind==0 and "P_DESTTRACK" or "P_SRCTRACK")
  local tag=kind==0 and "TO" or kind==-1 and "IN" or "HW"
  local label=dest and self:trackLabel(dest) or ("HARDWARE SEND "..(idx+1))
  if kind==1 and r.GetTrackSendName then
    local ok,s=r.GetTrackSendName(tr,idx)
    if ok and s and s~="" then label=s end
  end
  local mute=r.GetTrackSendInfo_Value(tr,kind,idx,"B_MUTE")==1
  return tag,label,mute,dest,kind,idx
end

function work:chainState(tr,i)
  return r.TrackFX_GetOffline(tr,i) and "OFFLINE" or r.TrackFX_GetEnabled(tr,i) and "ON" or "BYPASS"
end

function work:rowIndex(k,tr,n,ns,nr)
  local chain=k==2
  if not tr or n==0 then return n end
  if chain then
    if not self.chainMode and self.chainQuery=="" then return n end
  elseif not self.routeKind and not self.routeMode and self.routeQuery=="" then return n end
  local key=chain and "chainIndex" or "routeIndex"
  local idx=self[key]
  if not idx or idx.tr~=tr or idx.count~=n or idx.version~=self.index then
    idx={tr=tr,count=n,version=self.index}
    local needle=(chain and self.chainQuery or self.routeQuery):lower()
    for i=0,n-1 do
      local pass,label
      if chain then
        pass=not self.chainMode or self.chainMode==self:chainState(tr,i)
        if pass and needle~="" then local _,s=r.TrackFX_GetFXName(tr,i,"");label=s end
      else
        local tag,s,mute=self:route(tr,i,ns,nr)
        label=s
        pass=(not self.routeKind or self.routeKind==tag) and
             (not self.routeMode or self.routeMode==(mute and "MUTED" or "ACTIVE"))
      end
      if pass and (needle=="" or (label or ""):lower():find(needle,1,true)) then idx[#idx+1]=i end
    end
    self[key]=idx
  end
  return #idx,idx
end

function work:insertFromLibrary(tr,name,drop)
  if not self:same() or not self:validTrack(tr) or (not drop and self:target()~=tr) then return self:notice("SELECT TRACK") end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if not name or name=="" then return end
  local idx=r.TrackFX_AddByName(tr,name,false,-1)
  if idx<0 then return self:notice("FX NOT FOUND") end
  if r.Undo_OnStateChangeEx2 then r.Undo_OnStateChangeEx2(0,"MARINE - Add "..name,-1,-1) end
  self:notice("FX ADDED")
  self.rackNext=nil
  r.TrackFX_Show(tr,idx,3)
end

function work:media(path)
  self:stopSample()
  if not r.OpenMediaExplorer or not r.OpenMediaExplorer(path or "",false) then
    self:notice("MEDIA EXPLORER UNAVAILABLE")
  end
end
end
