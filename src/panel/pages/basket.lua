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
local function isOffline(path)
  return path~=nil and path~="" and r.file_exists~=nil and not r.file_exists(path)
end
-- Keep six tiny stat checks off the draw path unless needed. Explicit
-- actions always force a fresh answer.
local function offlineFor(self,state,force)
  local now=r.time_precise and r.time_precise() or 0
  if not force and state.offline and state.offlineAt and now-state.offlineAt<.5 then
    return state.offline
  end
  local off={}
  if r.file_exists then
    for i=1,6 do
      local row=state.slots[i]
      if row and isOffline(row.path) then off[i]=true end
    end
  end
  state.offline,state.offlineAt=off,now
  return off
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
  state.offline,state.offlineAt=nil,nil
  return state
end
local function load(self)
  return refresh(self,{slots={},open=false,offline={},labels={},count=0})
end
local function writeSlot(self,i,s)
  self:setProjectValue("basket."..i,s and s.path or "")
  self:setProjectValue("basket.wave."..i,thumbnail(s))
end
local function setSlot(self,state,i,s)
  if not self:same() or (r.GetPlayState()&4)~=0 then return self:notice("CANNOT EDIT BASKET") end
  writeSlot(self,i,s)
  state.slots[i]=s
  state.offline,state.offlineAt=nil,nil
  self.index=nil
  refresh(self,state)
  state.open,self.keepSample,self.rackNext=true,true,nil
end
local function swapSlots(self,state,i,j)
  if i==j then return false end
  if not self:same() or (r.GetPlayState()&4)~=0 then
    self:notice("CANNOT EDIT BASKET")
    return false
  end
  local a,b=state.slots[i],state.slots[j]
  if not a and not b then return false end
  -- Write the destination before clearing the origin: even an interrupted
  -- pair leaves both candidates recoverable.
  writeSlot(self,j,a)
  writeSlot(self,i,b)
  state.slots[i],state.slots[j]=b,a
  state.offline,state.offlineAt=nil,nil
  self.index=nil
  refresh(self,state)
  state.open=true
  self.keepSample,self.rackNext=true,nil
  if a and b then self:notice("SWAPPED SLOT "..i.." / "..j)
  elseif b then self:notice("MOVED TO SLOT "..i)
  else self:notice("MOVED TO SLOT "..j) end
  return true
end
local function returnToFolder(self,path)
  if type(path)=="table" then path=path.path end
  if not path or path=="" then return self:notice("NO SAMPLE") end
  local dir=path:match("^(.*[/\\])")
  if not dir or dir=="" then return self:notice("NO FOLDER") end
  local offline=isOffline(path)
  if self.compare then self:cancelMix() end
  -- revealSample keeps the previous browse/search state for BACK and centers
  -- the candidate once the folder scan finishes.
  self:revealSample({path=path})
  if offline then
    -- Do not try to decode the missing file or overwrite the offline notice
    -- when the folder scan completes; BACK still restores the prior view.
    if self.scan then self.scan.reveal=nil end
    self:notice("SAMPLE OFFLINE")
  end
  self.keepSample,self.rackNext=true,nil
end
function work:returnSampleFolder(row)
  return returnToFolder(self,row)
end
local function keep(self,state,slot)
  if not self:same() or (r.GetPlayState()&4)~=0 then return self:notice("CANNOT EDIT BASKET") end
  local s=self.sample
  if not s then return self:notice("CHOOSE A SAMPLE") end
  for i=1,6 do
    local row=state.slots[i]
    if row and self:sameSample(row,s) then
      state.open=true;self.rackNext=nil
      return self:notice("ALREADY IN SLOT "..i)
    end
  end
  if slot then
    if slot<1 or slot>6 then return end
    setSlot(self,state,slot,s)
    self:notice("KEPT IN SLOT "..slot)
    return
  end
  local empty
  for i=1,6 do if not state.slots[i] then empty=empty or i end end
  if empty then
    setSlot(self,state,empty,s)
    self:notice("KEPT IN SLOT "..empty)
    return
  end
  -- Full basket: never overwrite silently. The menu is the explicit choice;
  -- Esc, right click or CANCEL leave every old candidate untouched.
  local off=offlineFor(self,state,true)
  local choices={}
  for i=1,6 do
    local row=state.slots[i]
    choices[i]=i.."   "..(row and row.name or "")..(off[i] and "   OFFLINE" or "")
  end
  choices[7]="取消 / CANCEL"
  local pick=self:menu(choices)
  if not pick or pick<1 or pick>6 then return self:notice("BASKET UNCHANGED") end
  if not self:same() or (r.GetPlayState()&4)~=0 then return self:notice("CANNOT EDIT BASKET") end
  setSlot(self,state,pick,s)
  self:notice("REPLACED SLOT "..pick)
end
local function hit(self,state,action,i)
  if action=="toggle" then
    state.open=not state.open
    if not state.open then state.geom=nil end
    self.keepSample,self.rackNext=true,nil
    return
  end
  if action=="remove" then return setSlot(self,state,i,nil) end
  if action=="listen" then
    if state.version~=self.index then refresh(self,state) end
    local row=state.slots[i]
    if not row then return self:notice("EMPTY SLOT") end
    offlineFor(self,state,true)
    if state.offline[i] then return self:notice("SLOT "..i.." OFFLINE") end
    return self:listen(row,0)
  end
  if action=="dir" then
    local row=state.slots[i]
    if row then return returnToFolder(self,row.path) end
    return
  end
  if action=="drag" then
    local row=state.slots[i]
    if not row then return end
    offlineFor(self,state,true)
    if state.offline[i] then return self:notice("SLOT "..i.." OFFLINE") end
    self:beginDrop("SAMPLE",nil,row,row.name)
    if self.cargo then self.cargo.basketSlot=i end
    self.rackNext=nil
    return
  end
  if action~="keep" then return end
  keep(self,state,i)
end
function work:keepSampleInBasket(slot)
  return ui.hit(self,"BASKET","keep",slot)
end
-- Clicking a slot only listens on release when the pointer never moved. The
-- slot is re-checked so an offline or replaced candidate can never fall
-- through to another file or clear the current selection.
function work:basketSampleClick(d)
  local state=self:pageState("BASKET")
  if state.version~=self.index then refresh(self,state) end
  local i=d and d.basketSlot
  local row=i and state.slots[i]
  if not row or not d.data or row.path~=d.data.path then return self:notice("BASKET CHANGED") end
  offlineFor(self,state,true)
  if state.offline[i] then return self:notice("SLOT "..i.." OFFLINE") end
  self:listen(row,0)
end
local function key(self,state,ch)
  if not ch or ch<49 or ch>54 then return false end
  -- Inline search and tempo editing own the whole keyboard while active.
  if self.search or self.edit then return false end
  if not state.open or not self.sampleWide or not self.fileOpen or
    not self.rackWide or fit.rackH<188 or fit.rackW<926 or self.cargo or (GFX.mouse_cap&60)~=0 then return false end
  if state.version~=self.index then refresh(self,state) end
  local i=ch-48
  local row=state.slots[i]
  if not row then self:notice("EMPTY SLOT"); return true end
  offlineFor(self,state,true)
  if state.offline[i] then self:notice("SLOT "..i.." OFFLINE"); return true end
  self:listen(row,0)
  return true
end
local function slotAt(self,state,px,py)
  local g=state.geom
  if not g or not state.open then return nil end
  local y=g.y
  for i=1,6 do
    local bx,bw=cell(g.x+6,g.w-9,i,6)
    if px>=bx and px<bx+bw and py>=y and py<y+g.h-5 then return i end
  end
end
local function shelf(self,state,x,w,h,line,stripe)
  local label,accent,primary,soft=focus.label,focus.accent,focus.primary,focus.soft
  local y=focus.shelfY(self,fit.rackH)
  state.geom={x=x,w=w,h=h,y=y}
  local off=offlineFor(self,state,false)
  local cargo=self.cargo
  local dragging=cargo and cargo.kind=="SAMPLE" and cargo.basketSlot and cargo.moved
  if dragging then
    if self.down and not self.right then
      local over=slotAt(self,state,self.x,self.y)
      cargo.basketTarget=over
      cargo.basketOver=over~=nil
    elseif not self.down and not self.right then
      local to=slotAt(self,state,self.x,self.y)
      if to and to~=cargo.basketSlot then
        swapSlots(self,state,cargo.basketSlot,to)
        self:clearDrop();drag_mode=nil
        cargo,dragging=nil,nil
        off=offlineFor(self,state,false)
      else
        cargo.basketTarget,cargo.basketOver=nil,nil
      end
    else
      cargo.basketTarget,cargo.basketOver=nil,nil
    end
  elseif cargo and cargo.kind=="SAMPLE" and cargo.basketSlot then
    cargo.basketTarget,cargo.basketOver=nil,nil
  end
  local draggingFrom=dragging and cargo and cargo.basketSlot
  local draggingTarget=dragging and cargo and cargo.basketTarget
  for i=1,6 do
    local bx,bw=cell(x+6,w-9,i,6)
    local s=state.slots[i]
    local offline=s and off[i] or false
    local active=s and self:sameSample(s,self.sample)
    local origin=dragging and draggingFrom==i
    local dropTarget=dragging and draggingTarget==i
    local dx,dy,dw,dh=bx+bw-21,y+2,20,18
    local tip=s and (offline and ("SLOT "..i.." OFFLINE / RIGHT REMOVE / FOLDER") or
      "LISTEN / DRAG TO TRACK OR SLOT / RIGHT REMOVE") or "KEEP CURRENT SAMPLE"
    local hot=not self.cargo and self:hit(bx,y,bw,h-5,tip)
    local dirHot=s and not self.cargo and self:hit(dx,dy,dw,dh,
      offline and ("SLOT "..i.." OFFLINE / OPEN SAMPLE FOLDER") or "OPEN SAMPLE FOLDER / BACK RETURNS")
    local keyColor=active and accent() or (dropTarget or origin) and accent() or
      (hot and INDIGO) or (offline and CORAL) or line
    local bg=active and (night.on and C(83,53,86) or C(255,216,230)) or
      dropTarget and (night.on and C(36,84,74) or C(214,250,240)) or
      origin and (night.on and C(55,62,96) or C(238,236,255)) or stripe
    rect(bx,y,bw,h-5,keyColor)
    rect(bx+1,y+1,bw-2,h-7,bg)
    local color=active and accent() or offline and CORAL or night.on and MINT or INDIGO
    label(self,tostring(i),bx+3,y+1,23,22,0,s and color or soft())
    if s then
      local wave=(active and self.sample and self.sample.wave) or s.wave
      if dropTarget then
        label(self,origin and "SAME SLOT" or "SWAP",bx+24,y+2,max(10,dx-bx-27),h-29,13,accent(),.5,true)
      elseif offline then
        label(self,"OFFLINE",bx+25,y+2,max(10,dx-bx-27),h-29,13,CORAL,.5,true)
      elseif wave then
        local mid=y+(h-25)//2
        local bars=min(#wave,max(1,(dx-bx-30)//3))
        for j=1,bars do
          local peak=0
          for k=1+(j-1)*#wave//bars,j*#wave//bars do peak=max(peak,wave[k]) end
          local bh=max(1,floor(sqrt(peak)*(h-33)))
          rect(bx+27+(j-1)*3,mid-bh//2,2,bh,color)
        end
      else
        label(self,"LISTEN",bx+25,y+2,max(10,dx-bx-27),h-29,14,soft(),.5)
      end
      label(self,state.labels[i],bx+7,y+h-27,bw-14,21,15,
        active and accent() or offline and CORAL or primary(),0,active)
      if not dragging then
        local dcol=dirHot and accent() or line
        rect(dx,dy,dw,dh,dcol)
        rect(dx+1,dy+1,dw-2,dh-2,dirHot and (night.on and night.key or CREAM_L) or
          (night.on and C(30,36,57) or CREAM_L))
        folderIcon(dx+2,dy+5,night.on)
      end
      if hot and self.right then ui.hit(self,"BASKET","remove",i);return true end
      if dirHot and self.left then ui.hit(self,"BASKET","dir",i);return true end
      if hot and self.left then ui.hit(self,"BASKET","drag",i) end
    else
      if dropTarget then
        label(self,"MOVE",bx,y,bw,h-5,13,accent(),.5,true)
      else
        label(self,"+",bx,y,bw,h-5,0,hot and accent() or soft())
      end
      if hot and self.left then self:keepSampleInBasket(i);return true end
    end
  end
end
local function draw(self,state,ctx)
  if state.version~=self.index then refresh(self,state) end
  if ctx.key(80,"+ KEEP","SAVE IN PROJECT BASKET","light",not self.sample) then
    self:keepSampleInBasket();return true
  end
  if ctx.key(116,"BASKET "..state.count,"PROJECT PICKS / KEYS 1-6 / DRAG TO SWAP",state.open and "rose" or "normal") then
    ui.hit(self,"BASKET","toggle");return true
  end
  if state.open then return shelf(self,state,ctx.x,ctx.w,focus.shelfHeight(ctx.height),ctx.line,ctx.stripe) end
  state.geom=nil
end
ui.register{id="BASKET",title="BASKET",slot="embedded",state=load,draw=draw,hit=hit,key=key}
