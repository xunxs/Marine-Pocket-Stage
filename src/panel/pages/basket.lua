-- Compact only the captions. Hide repeated pack/category words in the
-- same position, keeping numbers, keys and the full name in the monitor.
local function captions(slots,count,categories)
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
      local shared=count>1 and #word>2 and word:match("^%a+$")
      -- A lone candidate has no siblings to compare against. Only drop a
      -- leading category like Snare_ in Snare_Cloud.wav, never a take number.
      if count==1 and j==1 and #parts>1 and word:match("^%a+$") then
        for _,cat in ipairs(categories) do
          if word:upper()==cat[1] then shared=true;break end
        end
      end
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
  state.count,state.labels,state.version=total,captions(slots,total,self.soundCategories),self.index
  state.offline,state.offlineAt=nil,nil
  return state
end
local function load(self)
  return refresh(self,{slots={},open=false,offline={},labels={},count=0})
end
local function slotPath(s) return s and s.path or "" end
local function changed(self,state)
  refresh(self,state)
  self.rackNext=nil
  self:notice("BASKET CHANGED")
end
-- These writes are not part of REAPER's item undo. Check the live occupants
-- and retain the old paths and thumbnails until the full gesture succeeds.
local function editSlots(self,state,edits)
  if not self:same() or (r.GetPlayState()&4)~=0 then return self:notice("CANNOT EDIT BASKET") end
  local fields={}
  for _,e in ipairs(edits) do
    local i,s=e[1],e[2]
    local path,wave="basket."..i,"basket.wave."..i
    local old=self:projectValue(path)
    if old~=slotPath(state.slots[i]) then return changed(self,state) end
    fields[#fields+1]={key=path,old=old,want=slotPath(s)}
    fields[#fields+1]={key=wave,old=self:projectValue(wave),want=thumbnail(s)}
  end
  for k,f in ipairs(fields) do
    self:setProjectValue(f.key,f.want)
    if self:projectValue(f.key)~=f.want then
      local restored=true
      for j=k,1,-1 do
        local v=fields[j]
        if self:projectValue(v.key)==v.want then self:setProjectValue(v.key,v.old) end
        if self:projectValue(v.key)~=v.old then restored=false end
      end
      refresh(self,state)
      self.rackNext=nil
      return self:notice(restored and "BASKET WRITE FAILED" or "CHECK BASKET")
    end
  end
  for _,e in ipairs(edits) do state.slots[e[1]]=e[2] end
  refresh(self,state)
  state.open,self.keepSample,self.rackNext=true,true,nil
  return true
end
local function swapSlots(self,state,cargo,j)
  local i=cargo.basketSlot
  if i==j then return false end
  local a,b=state.slots[i],state.slots[j]
  if not self:sameSample(a,cargo.data) or slotPath(b)~=cargo.basketTargetPath then return changed(self,state) end
  if not editSlots(self,state,{{j,a},{i,b}}) then return false end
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
local function keep(self,state,slot,candidate)
  if not self:same() or (r.GetPlayState()&4)~=0 then return self:notice("CANNOT EDIT BASKET") end
  refresh(self,state)
  local s=candidate or self.sample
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
    if state.slots[slot] then return self:notice("SLOT IN USE") end
    if editSlots(self,state,{{slot,s}}) then self:notice("KEPT IN SLOT "..slot) end
    return
  end
  local empty
  for i=1,6 do if not state.slots[i] then empty=empty or i end end
  if empty then
    if editSlots(self,state,{{empty,s}}) then self:notice("KEPT IN SLOT "..empty) end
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
  for i=1,6 do
    if self:projectValue("basket."..i)==s.path then return changed(self,state) end
  end
  if editSlots(self,state,{{pick,s}}) then self:notice("REPLACED SLOT "..pick) end
end
local function hit(self,state,action,i)
  if action=="toggle" then
    state.open=not state.open
    if not state.open then state.geom=nil end
    self.keepSample,self.rackNext=true,nil
    return
  end
  if action=="remove" then return editSlots(self,state,{{i}}) end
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
function work:projectBasket()
  local state=self:pageState("BASKET")
  if state.version~=self.index then refresh(self,state) end
  return state
end
-- A dragged file can differ from the last preview. Never play a file to
-- store it and never fall back to the previous sample if decoding fails.
function work:keepFile(row,slot)
  if not self:same() or (r.GetPlayState()&4)~=0 then return self:notice("CANNOT EDIT BASKET") end
  if not row or not row.path or isOffline(row.path) then return self:notice("SAMPLE OFFLINE") end
  local audio=self:readSample(row)
  if audio then keep(self,self:projectBasket(),slot,audio) end
end
-- Clicking a slot only listens on release when the pointer never moved. The
-- slot is re-checked so an offline or replaced candidate can never fall
-- through to another file or clear the current selection.
function work:basketSampleClick(d)
  local state=self:pageState("BASKET")
  refresh(self,state)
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
-- Reuse the in-memory wave (including a restored slot's thumbnail). Take
-- the loudest peak in each bin so a short attack survives a narrow layout.
function focus.miniWave(wave,x,cy,w,h,color,ratio)
  if not wave or #wave==0 or w<3 then return end
  local n=min(#wave,w//3)
  for i=1,n do
    local peak=0
    for j=1+(i-1)*#wave//n,i*#wave//n do peak=max(peak,wave[j]) end
    local bh=max(1,floor(sqrt(min(1,peak))*h))
    rect(x+(i-1)*w//n,cy-bh//2,max(1,w//n-1),bh,ratio and (i-1)/n<ratio and MINT or color)
  end
  if ratio then rect(x+floor((w-2)*ratio),cy-h//2,2,h,PINK) end
end

-- The same recessed slots appear on the shelf and when dragging from
-- FIND ALL. Only a valid destination gets a mint edge.
function focus.sampleSlot(x,y,w,h,filled,hot,active,target,offline,bank)
  local edge=target and MINT or offline and CORAL or active and PINK or hot and PERI
  if filled then
    focus.display(x,y,w,h,bank and "strip")
    if edge then
      frame(x,y,w,h,edge)
      rect(x+1,y+1,w-2,h-2,edge,.09)
    end
  else
    if target or hot then focus.inlay(x,y,w,h,target and focus.signal() or focus.accent())
    elseif not bank then rect(x,y,w,h,night.on and night.bg or INDIGO,night.on and .54 or .06) end
    if target then rect(x+2,y+2,w-4,h-4,MINT,.22) end
  end
  if active or target then
    local mark=clamp(w//3,14,32)
    rect(x+(w-mark)//2,y+h-3,mark,2,edge)
  end
end

local function shelf(self,state,x,w,h,line,stripe)
  local label,accent,soft=focus.label,focus.accent,focus.soft
  local y=focus.shelfY(self,fit.rackH)
  -- The project poll can refresh slots on the press frame. For removal,
  -- compare the visible path and cell before checking the live project.
  local shown=state.geom
  local pressed=self.right and slotAt(self,state,self.x,self.y)
  state.geom={x=x,w=w,h=h,y=y}
  local off=offlineFor(self,state,false)
  local cargo=self.cargo
  local dragging=cargo and cargo.kind=="SAMPLE" and cargo.basketSlot and cargo.moved
  if dragging then
    if self.down and not self.right then
      local over=slotAt(self,state,self.x,self.y)
      cargo.basketTarget=over
      cargo.basketTargetPath=slotPath(state.slots[over])
      cargo.basketOver=over~=nil
    elseif not self.down and not self.right then
      local to=slotAt(self,state,self.x,self.y)
      if to and to~=cargo.basketSlot then
        if cargo.basketTarget==to then swapSlots(self,state,cargo,to)
        else self:notice("DROP CANCELLED") end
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
  local incoming=cargo and cargo.kind=="SAMPLE" and not cargo.basketSlot and cargo.moved
  if incoming and not self.right and not cargo.recording and self:same() then
    local to=slotAt(self,state,self.x,self.y)
    draggingTarget=to
    local slot=to and (state.slots[to] and 0 or to)
    if self.down then cargo.keepSlot=slot
    elseif to then
      self:clearDrop()
      if cargo.lastSlot~=slot then self:notice("DROP CANCELLED")
      elseif slot==0 then self:notice("SLOT IN USE")
      else self:keepFile(cargo.data,to) end
      return true
    end
  end
  -- One shallow recess for the six slots. Only loaded samples have glass.
  focus.bank(x+6,y,w-9,6,1,h-5)
  local idleInk=glass.enabled and not night.on and ICE or PERI
  for i=1,6 do
    local bx,bw=cell(x+6,w-9,i,6)
    local s=state.slots[i]
    state.geom[i]=slotPath(s)
    local offline=s and off[i] or false
    local active=s and self:sameSample(s,self.sample)
    local origin=dragging and draggingFrom==i
    local dropTarget=(dragging or incoming) and draggingTarget==i
    local dx,dy,dw,dh=bx+bw-21,y+2,20,18
    local hot=not self.cargo and self:hit(bx,y,bw,h-5)
    if hot then
      if s then
        self.hover=(offline and "OFFLINE" or "PLAY / DRAG TO TRACK OR SLOT").." / RIGHT: REMOVE / "..s.name
      else self.hover=self.sample and "KEEP SAMPLE" or "PICK A FILE FIRST" end
    end
    local dirHot=s and not self.cargo and self:hit(dx,dy,dw,dh,
      offline and ("SLOT "..i.." OFFLINE / OPEN SAMPLE FOLDER") or "OPEN SAMPLE FOLDER / BACK RETURNS")
    local occupied=dropTarget and incoming and s
    focus.sampleSlot(bx,y,bw,h-5,s,hot,active or origin,dropTarget and not origin and not occupied,offline or occupied,true)
    local playing=s and (self.playingFile==s.path or self.compare and self.compare.token and
      self:sameSample(self.compare.candidate,s))
    local color=offline and glass.alarmInk or playing and (self:previewStatus(s.path) and YELLOW or MINT)
      or active and PINK_L or idleInk
    local emptyInk=mix(soft(),night.on and night.bg or CREAM_L,.27)
    label(self,tostring(i),bx+3,y+1,23,22,0,s and color or hot and accent() or emptyInk)
    if s then
      local wave=s.wave or (active and self.sample and self.sample.wave)
      local narrow=bw<98 and h>=60
      local ax,aw=bx+25,dx-bx-27
      local ay,ah=y+2,h-29
      if narrow then ax,aw,ay,ah=bx+5,bw-10,y+18,h-43 end
      if dropTarget then
        -- On a narrow slot use the whole waveform band for the action.
        local action=occupied and "IN USE" or origin and "SAME SLOT" or "SWAP"
        local ink=occupied and glass.alarmInk or origin and PINK_L or MINT
        label(self,action,bx+3,ay,bw-6,ah,13,ink,.5,true,"lcd")
      elseif offline then
        label(self,"OFFLINE",ax,ay,aw,ah,13,glass.alarmInk,.5,true)
      elseif wave then
        focus.miniWave(wave,ax+2,ay+ah//2,aw-3,ah-2,color)
      else
        label(self,"LISTEN",ax,ay,aw,ah,14,night.soft,.5)
      end
      label(self,state.labels[i],bx+5,y+h-27,bw-10,20,15,
        offline and glass.alarmInk or active and PINK_L or night.frost,.5,active)
      if not dragging and not dropTarget then
        if dirHot then rect(dx,dy,dw,dh,PERI,.2) end
        folderIcon(dx+2,dy+5,true)
      end
      if hot and self.right then
        if pressed~=i or shown[i]~=s.path then changed(self,state)
        else ui.hit(self,"BASKET","remove",i) end
        return true
      end
      if dirHot and self.left then ui.hit(self,"BASKET","dir",i);return true end
      if hot and self.left then ui.hit(self,"BASKET","drag",i) end
    else
      if dropTarget then
        label(self,incoming and "+ KEEP" or "MOVE",bx,y,bw,h-5,13,focus.signal(),.5,true,"lcd")
      else
        label(self,"+",bx,y,bw,h-5,0,hot and accent() or emptyInk)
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
  if ctx.key(116,"BASKET "..state.count,"PROJECT PICKS / KEYS 1-6 / DRAG TO SWAP",state.open and "rose" or "light") then
    ui.hit(self,"BASKET","toggle");return true
  end
  if state.open then return shelf(self,state,ctx.x,ctx.w,focus.shelfHeight(ctx.height),ctx.line,ctx.stripe) end
  state.geom=nil
end
ui.register{id="BASKET",title="BASKET",slot="embedded",state=load,draw=draw,hit=hit,key=key}
