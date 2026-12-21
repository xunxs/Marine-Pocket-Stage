-- TRACKS, FX library and Media Explorer. Browsing only changes session state.
do
local r=reaper
local function ask(title,caption,value)
  local ok,s=r.GetUserInputs("MARINE  /  "..title,1,caption..",extrawidth=180,separator="..string.char(31),value or "")
  if ok and work:same() then return s:match("^%s*(.-)%s*$") end
end

function work:resetNavigator()
  self.navAnchor,self.navFocus,self.navFirst=nil,nil,nil
  self.query,self.matches,self.queryCount="",nil,nil
  self.catalogOpen,self.rackNext=false,nil
  self.offsets={0,0,0}
end

function work:validTrack(t)
  return t and (not r.ValidatePtr2 or r.ValidatePtr2(0,t,"MediaTrack*"))
end

function work:matchTracks(query)
  local list={}
  local needle=query:lower()
  for i=0,r.CountTracks(0)-1 do
    local t=r.GetTrack(0,i)
    if t and self:trackLabel(t):lower():find(needle,1,true) then list[#list+1]=i end
  end
  return list
end

function work:trackRows()
  local n=r.CountTracks(0)
  if self.query=="" then return n end
  if not self.matches or self.queryCount~=n then
    self.matches=self:matchTracks(self.query)
    self.queryCount=n
  end
  return #self.matches,self.matches
end

function work:setQuery(query)
  self.query,self.matches=query,nil
  self.offsets[1]=0
  self.rackTrack,self.rackNext=nil,nil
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
  self:setQuery("")
  self:chooseTrack(r.GetTrack(0,i-1),false)
end

function work:findTrack()
  local s=ask("FIND TRACK","输入轨名或 #轨号",self.query)
  if not s then return end
  if s:match("^#%d+$") then return self:jumpTrack(s) end
  self:setQuery(s)
end

-- Only use the type shown by REAPER. Instruments without a type tag
-- remain available in the full library.
local instruments={vsti=true,vst3i=true,clapi=true,aui=true,lv2i=true,dxi=true}
function work:filterFX(s)
  self.fxQuery=s
  local matches={}
  local needle=s:lower()
  for _,label in ipairs(self.catalog or {}) do
    local name=label:lower()
    if (not self.instruments or instruments[name:match("^([%w]+)%s*:")]) and
       name:find(needle,1,true) then matches[#matches+1]=label end
  end
  self.fxResults=matches
  self.offsets[2]=0
  self.rackNext=nil
end

function work:browseFX(refresh)
  if not r.EnumInstalledFX then return self:notice("FX LIBRARY UNAVAILABLE") end
  if self.catalogOpen and not refresh then
    self.catalogOpen=false
  else
    -- Read the host's existing index on demand. No disk or plugin scanning.
    if not self.catalog or refresh then
      local catalog={}
      while true do
        local ok,name=r.EnumInstalledFX(#catalog)
        if not ok then break end
        catalog[#catalog+1]=name
      end
      self.catalog=catalog
      self:filterFX(self.fxQuery or "")
    end
    self.catalogOpen=true
  end
  self.offsets[2]=0
  self.rackNext=nil
end

function work:findFX()
  local s=ask("FIND FX","输入插件名称或类型",self.fxQuery)
  if s then self:filterFX(s) end
end

function work:insertFromLibrary(tr,name)
  if not self:same() or not self:validTrack(tr) or self:target()~=tr then return self:notice("SELECT TRACK") end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if not name or name=="" then return end
  local idx=r.TrackFX_AddByName(tr,name,false,-1)
  if idx<0 then return self:notice("FX NOT FOUND") end
  if r.Undo_OnStateChangeEx2 then r.Undo_OnStateChangeEx2(0,"MARINE - Add "..name,-1,-1) end
  self:notice("FX ADDED")
  self.rackNext=nil
  r.TrackFX_Show(tr,idx,3)
end

function work:media()
  if not r.OpenMediaExplorer or not r.OpenMediaExplorer("",false) then
    self:notice("MEDIA EXPLORER UNAVAILABLE")
  end
end
end
