-- Shared navigation, FX library and Media Explorer. Browsing only changes session state.
do
local r=reaper
function work:ask(title,caption,value)
  local ok,s=r.GetUserInputs("MARINE  /  "..title,1,caption..",extrawidth=180,separator="..string.char(31),value or "")
  if ok and self:same() then return s:match("^%s*(.-)%s*$") end
end

function work:resetNavigator()
  self:stopSample(true)
  self.navAnchor,self.navFocus,self.navFirst=nil,nil,nil
  self.catalogOpen,self.rackNext,self.finderOpen=false,nil,false
  self.offsets={0,0,0}
  self.scrollGrab=nil
  self.wideOffsets,self.rackTrack=nil,nil
  self:clearDrop()
  self.fileOpen=false
  self.search,self.fxPick=nil,nil
  self.bookmarks={chain=0,library=0,routing=0,samples=0}
end

function work:validTrack(t)
  return t and (not r.ValidatePtr2 or r.ValidatePtr2(0,t,"MediaTrack*"))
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

-- A renamed instance may contain arbitrary colons or parentheses. Only
-- split native plug-in prefixes for the read-only chain presentation.
local hostTags={VST=true,VST3=true,AU=true,CLAP=true,DX=true,LV2=true,JS=true,REWIRE=true}
function work:chainInfo(label)
  local tag=label:match("^([%w]+):%s+")
  if tag and (hostTags[tag] or instruments[tag:lower()]) then
    local item=fxInfo(label)
    item.format=tag
    return item
  end
end

function work:sortedCounts(counts)
  local list={}
  for key in pairs(counts) do list[#list+1]=key end
  table.sort(list,function(a,b) return a:lower()<b:lower() end)
  return list
end

-- Batch long menus so a table with hundreds of vendors never runs offscreen.
function work:pick(all,keys,counts,current,titles)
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

function work:filterFX(s)
  self.fxQuery=s
  local matches,formats,makers,stars={},{},{},{}
  for _,v in ipairs(self.fxStars) do stars[v]=true end
  local words=self:fxWords(s)
  local tags=self.catalog and self:fxTags()
  for _,item in ipairs(self.catalog or {}) do
    if (not self.instruments or item.inst) and (not self.starOnly or stars[item.label]) and
       (not tags or self:fxMatch(item,words,tags)) then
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
  self.fxPick=nil
  self.rackNext=nil
end

function work:libraryFilter(which,reset)
  local counts=which=="format" and self.formats or self.makers
  local ok,key=true
  if not reset then
    ok,key=self:pick(which=="format" and "全部格式 / ALL FORMATS" or "全部厂商 / ALL MAKERS",
                self:sortedCounts(counts),counts,self[which])
  end
  if ok then self[which]=key;self:filterFX(self.fxQuery) end
end

-- Read the host's installed FX index only when needed. The sorted catalog is
-- shared by the compact Library, the expanded FX Library and FIND ALL; none
-- of those filters reload it on ordinary keystrokes.
function work:loadFXCatalog(refresh)
  if self.catalog and not refresh then return self.catalog end
  if not r.EnumInstalledFX then return nil end
  local catalog,lookup={},{}
  while true do
    local ok,name,ident=r.EnumInstalledFX(#catalog)
    if not ok then break end
    local item=fxInfo(name)
    item.ident=ident
    catalog[#catalog+1]=item
    lookup[name]=item
  end
  table.sort(catalog,function(a,b)
    if a.format~=b.format then return a.format<b.format end
    if a.maker~=b.maker then return a.maker<b.maker end
    return a.sort<b.sort
  end)
  self.catalog,self.fxLookup=catalog,lookup
  return catalog
end

function work:browseFX(refresh)
  if not r.EnumInstalledFX then return self:notice("FX LIBRARY UNAVAILABLE") end
  self.bookmarks[self.catalogOpen and "library" or "chain"]=self.offsets[2]
  if self.catalogOpen and not refresh then
    self.catalogOpen=false
  else
    -- Read the host's index only on first use or explicit refresh.
    if not self.catalog or refresh then
      self:loadFXCatalog(refresh)
      self:filterFX(self.fxQuery or "")
    end
    self.catalogOpen=true
  end
  self.offsets[2]=self.bookmarks[self.catalogOpen and "library" or "chain"]
  self.rackNext=nil
end

function work:findFX()
  local s=self:ask("FIND FX","输入插件名称、厂商或格式",self.fxQuery)
  if s then self:filterFX(s) end
end

-- Insert a library plug-in. `at` is an optional 0-based chain position; when
-- omitted the instance is appended. Recording never writes the chain.
function work:insertFromLibrary(tr,name,drop,at)
  if not self:same() or not self:validTrack(tr) or (not drop and self:target()~=tr) then return self:notice("SELECT TRACK") end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if not name or name=="" then return end
  local count=r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  if at~=nil and (type(at)~="number" or at~=floor(at) or at<0 or at>count) then return self:notice("FX CHANGED") end
  -- REAPER records append and reorder separately unless the block starts
  -- before the first write. Close it even if a plug-in cannot be loaded.
  local group=at~=nil and at<count and r.Undo_BeginBlock2 and r.Undo_EndBlock2
  if group then r.Undo_BeginBlock2(0) end
  local idx=r.TrackFX_AddByName(tr,name,false,-1)
  if idx<0 then
    if group then r.Undo_EndBlock2(0,"",0) end
    return self:notice("FX NOT FOUND")
  end
  local shown=idx
  local note="FX ADDED"
  if at~=nil and at<idx then
    -- Append first, then move the new instance by GUID so older hosts do not
    -- depend on positive fxposition behavior. One undo covers both writes.
    local id=self:fxGUID(tr,idx)
    r.TrackFX_CopyToTrack(tr,idx,tr,at,true)
    -- If the host refused the reorder, never open the unrelated effect
    -- that happens to occupy the requested slot.
    if id then shown=self:fxFind(tr,id) else shown=at end
    if shown~=at then note="FX ADDED / CHECK POSITION" end
  end
  if group then r.Undo_EndBlock2(0,"MARINE - Add "..name,-1)
  elseif r.Undo_OnStateChangeEx2 then r.Undo_OnStateChangeEx2(0,"MARINE - Add "..name,-1,-1) end
  self:rememberFX(name)
  self:notice(at~=nil and shown and (note.."  #"..string.format("%02d",shown+1)) or note)
  self.rackNext=nil
  if shown then r.TrackFX_Show(tr,shown,3) end
  if at~=nil and shown~=at then return false end
  return true,shown
end

function work:media(path)
  self:stopSample()
  if not r.OpenMediaExplorer or not r.OpenMediaExplorer(path or "",false) then
    self:notice("MEDIA EXPLORER UNAVAILABLE")
  end
end
end
