-- Compact only the captions. Hide repeated pack/category words in the
-- same position, keeping numbers, keys and the full name in the monitor.
local function captions(slots)
  local words,labels={},{}
  for i=1,6 do
    if slots[i] then
      local stem=slots[i].name:gsub("%.[^%.]+$","")
      words[i]={}
      for part in stem:gmatch("[^%s_]+") do table.insert(words[i],part) end
    end
  end
  for i,parts in pairs(words) do
    local list={}
    for j,word in ipairs(parts) do
      local shared=#word>2 and word:match("^%a+$")
      for _,other in pairs(words) do
        if other[j]~=word then shared=false;break end
      end
      if not shared then list[#list+1]=word end
    end
    labels[i]=table.concat(list," ")
  end
  local result={}
  for i,label in pairs(labels) do
    local unique=label~=""
    for j,other in pairs(labels) do if j~=i and other==label then unique=false end end
    result[i]=unique and label or slots[i].name
  end
  return result
end
-- Persist a 64-byte thumbnail with a slot. No decoding files when reopening
-- a project, even if the library is offline or on a network volume.
local function thumbnail(s)
  if not s or not s.wave then return "" end
  local out={}
  for i=1,64 do
    local peak=0
    local first=1+(i-1)*#s.wave//64
    for j=first,max(first,i*#s.wave//64) do peak=max(peak,s.wave[j]) end
    out[i]=string.format("%x",floor(15*sqrt(peak)+.5))
  end
  return table.concat(out)
end
local function refresh(self,state)
  local function get(key) return self:projectValue(key) end
  local slots=state.slots
  local total=0
  for i=1,6 do
    local path=get("basket."..i)
    if path=="" then slots[i]=nil
    else
      total=total+1
      if not slots[i] or slots[i].path~=path then
        local row={path=path,name=path:match("[^/\\]+$") or path}
        local thumb=get("basket.wave."..i)
        if #thumb==64 and thumb:match("^%x+$") then
          row.wave={}
          for k=1,64 do row.wave[k]=(tonumber(thumb:sub(k,k),16)/15)^2 end
        end
        slots[i]=row
      end
    end
  end
  state.count,state.labels,state.version=total,captions(slots),self.index
  return state
end
local function load(self)
  return refresh(self,{slots={},open=false})
end
local function setSlot(self,state,i,s)
  if not self:same() or (r.GetPlayState()&4)~=0 then return self:notice("CANNOT EDIT BASKET") end
  self:setProjectValue("basket."..i,s and s.path or "")
  self:setProjectValue("basket.wave."..i,thumbnail(s))
  state.slots[i]=s
  refresh(self,state)
  state.open,self.keepSample,self.rackNext=true,true,nil
end

local function hit(self,state,action,i)
  if action=="toggle" then
    state.open=not state.open
    self.keepSample,self.rackNext=true,nil
    return
  end
  if action=="remove" then return setSlot(self,state,i,nil) end
  if action=="listen" then return self:listen(state.slots[i],0) end
  if action=="drag" then
    local row=state.slots[i]
    return self:beginDrop("SAMPLE",nil,row,row.name)
  end
  if action~="keep" then return end
  local slot=i
  if not self.sample then return self:notice("CHOOSE A SAMPLE") end
  local empty
  for i=1,6 do
    local row=state.slots[i]
    if not row then empty=empty or i
    elseif row.path==self.sample.path then
      state.open=true;self.rackNext=nil
      return self:notice("ALREADY IN SLOT "..i)
    end
  end
  if not empty then return self:notice("RIGHT CLICK TO REMOVE") end
  setSlot(self,state,slot or empty,self.sample)
end
function work:keepSampleInBasket(slot)
  return ui.hit(self,"BASKET","keep",slot)
end
local function key(self,state,ch)
  if not ch or ch<49 or ch>54 or not state.open or not self.sampleWide or not self.fileOpen or
    not self.rackWide or fit.rackH<188 or fit.rectW<926 or self.cargo or (GFX.mouse_cap&60)~=0 then return false end
  if state.version~=self.index then refresh(self,state) end
  local row=state.slots[ch-48]
  if row then hit(self,state,"listen",ch-48) else self:notice("EMPTY SLOT") end
  return true
end

local function shelf(self,state,x,w,h,line,stripe)
  local label,accent,primary,soft=focus.label,focus.accent,focus.primary,focus.soft
  local y=359
  for i=1,6 do
    local bx,bw=cell(x+6,w-9,i,6)
    local s=state.slots[i]
    local hot=not self.cargo and self:hit(bx,y,bw,h-5,
      s and "LISTEN / DRAG / RIGHT REMOVE" or "KEEP CURRENT SAMPLE")
    local active=s and self.sample and s.path==self.sample.path
    if active and self.sample.wave then state.slots[i],s=self.sample,self.sample end
    local key=active and accent() or hot and INDIGO or line
    local bg=active and (night.on and C(83,53,86) or C(255,216,230)) or stripe
    rect(bx,y,bw,h-5,key)
    rect(bx+1,y+1,bw-2,h-7,bg)
    local color=active and accent() or night.on and MINT or INDIGO
    label(self,tostring(i),bx+3,y+1,23,22,0,s and color or soft())
    if s then
      local mid=y+(h-25)//2
      local wave=s.wave
      if wave then
        local bars=min(#wave,(bw-34)//3)
        for j=1,bars do
          local peak=0
          for k=1+(j-1)*#wave//bars,j*#wave//bars do peak=max(peak,wave[k]) end
          local bh=max(1,floor(sqrt(peak)*(h-33)))
          rect(bx+27+(j-1)*3,mid-bh//2,2,bh,color)
        end
      else
        label(self,"LISTEN",bx+25,y+2,bw-30,h-29,14,soft(),.5)
      end
      label(self,state.labels[i],bx+7,y+h-27,bw-14,21,15,primary(),0,active)
      if hot and self.right then ui.hit(self,"BASKET","remove",i);return true end
      if hot and self.left then ui.hit(self,"BASKET","drag",i) end
    else
      label(self,"+",bx,y,bw,h-5,0,hot and accent() or soft())
      if hot and self.left then self:keepSampleInBasket(i);return true end
    end
  end
end

local function draw(self,state,ctx)
  if state.version~=self.index then refresh(self,state) end
  if ctx.key(80,"+ KEEP","SAVE IN PROJECT BASKET","light",not self.sample) then
    self:keepSampleInBasket();return true
  end
  if ctx.key(116,"BASKET "..state.count,"PROJECT PICKS / KEYS 1-6",state.open and "rose" or "normal") then
    ui.hit(self,"BASKET","toggle");return true
  end
  if state.open then return shelf(self,state,ctx.x,ctx.w,focus.shelfHeight(ctx.height),ctx.line,ctx.stripe) end
end
ui.register{id="BASKET",title="BASKET",slot="embedded",state=load,draw=draw,hit=hit,key=key}
