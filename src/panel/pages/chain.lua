-- Track FX chain: name opens the plug-in window, the status chip toggles
-- bypass, and the dedicated grip reorders the chain (or copies across tracks).
-- Every gesture carries the plug-in's FX GUID so same-named siblings and
-- chain edits during a drag can never act on the wrong instance.
local function status(tr,i)
  return r.TrackFX_GetOffline and r.TrackFX_GetOffline(tr,i) and "OFFLINE" or
         (r.TrackFX_GetEnabled and r.TrackFX_GetEnabled(tr,i)) and "ON" or "BYPASS"
end

local function hit(self,_,tr,index,label,wide,zone,guid)
  if not wide then return self:fx(tr,index,"show",guid) end
  if zone=="status" then return self:fx(tr,index,"bypass",guid) end
  if zone=="handle" then return self:beginDrop("MOVE FX",tr,index,label,guid) end
  self:beginDrop("COPY FX",tr,index,label,guid)
  if self.singlePage then
    local info=self:chainInfo(label)
    self.cargo.sourceLabel=string.format("FX %02d   %s",index+1,info and fxGroups.displayName(info) or label)
  end
end

local HANDLE_W,STATUS_W,INDEX_X,NAME_X=13,46,21,36

local button,label=focus.button,focus.label

local shortcut=onMac and "CMD+G" or "CTRL+G"

local function clearRange(state)
  state.selected,state.start,state.first,state.trackID={},nil,nil,nil
  state.groupPreview=nil
end

-- Selection belongs to these exact slots on this track. A same-length
-- reorder or replacement between the last paint and a key is still an edit.
local function sameRange(self,state,tr,count)
  if not tr or state.rackTrack~=tr or state.rackCount~=count or
     state.trackID~=r.GetTrackGUID(tr) or not state.first then return false end
  for j,id in ipairs(state.selected) do
    if self:fxGUID(tr,state.first+j-1)~=id then return false end
  end
  return true
end

local function opensRack(self,state,tr)
  return #state.selected==1 and self.fxRack and self.fxRack.isRack(tr,state.first)
end

-- Preview the blockers on the existing GROUP key. The engine still owns
-- structural validation and the native transaction.
local function groupBlock(self,state,tr,preview)
  if not tr then return "CHOOSE A TRACK" end
  if (r.GetPlayState()&4)~=0 then return "RECORDING" end
  if state.mode or state.query~="" then return "CLEAR FILTERS TO GROUP" end
  if #state.selected==0 or opensRack(self,state,tr) then return end
  -- A large range reads both 64-channel banks of every pin. Share that
  -- work only across paints of this selection, never with a commit.
  local ids=state.selected
  if not preview or #ids<8 or not r.GetProjectStateChangeCount then
    return self.fxRack.groupBlock(tr,state.first,#ids)
  end
  local old,now,version=state.groupPreview,r.time_precise(),r.GetProjectStateChangeCount(0)
  if old and old.ids==ids and old.version==version and now<old.expires then return old.reason end
  local reason=self.fxRack.groupBlock(tr,state.first,#ids)
  state.groupPreview={ids=ids,version=version,expires=now+.20,reason=reason}
  return reason
end

-- Navigation never groups FX. Only the explicit toolbar action may create
-- an empty rack. The shortcut always requires a live non-empty selection.
local function rackAction(self,state,tr,load)
  if not self:same() or self:target()~=tr or not self:validTrack(tr) or not self.fxRack then return end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if load then return self.fxRack.presets(self.fxRack.new(tr)) end
  if #state.selected>0 and not sameRange(self,state,tr,r.TrackFX_GetCount(tr)) then
    clearRange(state)
    self.rackNext=nil
    return self:notice("FX CHANGED / RESELECT")
  end
  local reason=groupBlock(self,state,tr)
  if reason then return self:notice(reason) end
  self.fxRack.fromTrack(tr,state.selected)
  clearRange(state)
  self.rackNext=nil
end

local function key(self,state,ch)
  local cap=GFX.mouse_cap or 0
  -- gfx reports either the control character or a key with Ctrl/Cmd held.
  -- Ignore modified chords (especially Shift+G), drag and focus-loss events.
  if ch~=7 and not ((ch==71 or ch==103) and cap&4~=0) then return false end
  if (cap~=0 and cap~=4) or GFX.getchar(65537)&2==0 or not self.rackWide or not self.rackNext or
     self.search or self.edit or self.cargo or self.scrollGrab or self.activeRack or
     self.finderOpen or self.catalogOpen or (self.fileOpen and self.sampleWide) or
     self.pageStates.GLOBAL_SEARCH and self.pageStates.GLOBAL_SEARCH.open or
     self.pageStates.ROUTING_WIDE and self.pageStates.ROUTING_WIDE.open or
     state.returnTo or state.mode or state.query~="" or #state.selected==0 then return false end
  rackAction(self,state,state.rackTrack,false)
  return true
end

local function selectRange(self,state,tr,real,guid,toggle)
  self.rackNext=nil
  if not guid or self:target()~=tr then clearRange(state);return self:notice("FX CHANGED") end
  if toggle and state.first and real>=state.first and real<state.first+#state.selected then
    clearRange(state);return
  end
  local first=state.start or real
  local ids,seen={},{}
  for j=min(first,real),max(first,real) do
    local id=self:fxGUID(tr,j)
    if not id or seen[id] then clearRange(state);return self:notice("FX CHANGED") end
    seen[id]=true
    ids[#ids+1]=id
  end
  state.start,state.selected,state.first,state.trackID=first,ids,min(first,real),r.GetTrackGUID(tr)
end

-- A sweep of slot numbers only selects. Dropping on the existing GROUP
-- key is a separate, deliberate destination, including for a single FX.
local function takeBlock(state,real,guid)
  if state.first and real>=state.first and real<state.first+#state.selected then
    return {first=state.first,ids=state.selected}
  end
  return {first=real,ids={guid}}
end
local function beginSweep(self,state,tr,real,guid)
  local old,anchor,first,track=state.selected,state.start,state.first,state.trackID
  selectRange(self,state,tr,real,guid,true)
  self:beginDrop("FX RANGE",tr,real,"FX",guid)
  local d=self.cargo
  d.block=takeBlock(state,real,guid)
  d.cancelSweep=function()
    state.selected,state.start,state.first,state.trackID=old,anchor,first,track
    state.groupPreview,self.rackNext=nil,nil
  end
end
local function groupTarget(self,tr,id,title,reason)
  local d=self.cargo
  d.groupAt={id=id,title=title,reason=reason}
  d.fxAt,self.dropRow=nil,tr
end
-- A range move and a move into a rack cross the serial insert boundaries
-- between the source and destination, not just the selected plug-ins.
-- Reuse a stationary hover briefly. The engine repeats this check on drop.
local function pathBlock(self,tr,d,lo,hi)
  if d.version~=r.GetProjectStateChangeCount(0) then return "FX CHANGED / DRAG AGAIN" end
  local p,now=d.pathPreview,r.time_precise()
  if p and p.lo==lo and p.hi==hi and now<p.expires then return p.reason end
  local reason=self.fxRack.groupBlock(tr,lo,hi-lo)
  d.pathPreview={lo=lo,hi=hi,reason=reason,expires=now+.20}
  return reason
end
-- A move can scroll the last slot just out of view. Keep the whole
-- landed block together and identify it by GUID, never by display name.
function work:landChain(tr,ids)
  local state=self:pageState("CHAIN")
  state.returnTo=ids[1]
  state.landing={track=tr,ids=ids}
  self.rackNext=nil
end
function work:finishChainDrop(d,tr)
  local state=self:pageState("CHAIN")
  local at,block=d.groupAt,d.block
  if self:target()~=tr or not self:same() or d.version~=r.GetProjectStateChangeCount(0) then
    return self:notice("FX CHANGED / DRAG AGAIN")
  end
  if at and at.reason then return self:notice(at.reason) end
  if block then
    for j,id in ipairs(block.ids) do
      if self:fxGUID(tr,block.first+j-1)~=id then return self:notice("FX CHANGED / RESELECT") end
    end
  end
  local landed
  if not at then
    local gap,err=self:fxResolveGap(tr,d.fxAt)
    if not gap then return self:notice(err or "FX CHANGED") end
    if not self.fxRack.shiftBlock(tr,block,gap) then return end
    landed=gap>block.first and gap-#block.ids or gap
    self:landChain(tr,block.ids)
    self:notice("MOVED "..#block.ids.." FX")
  elseif at.id=="" then
    if not block or not block.ids[1] or state.mode or state.query~="" then return self:notice("DROP CANCELLED") end
    self.fxRack.fromTrack(tr,block.ids)
    if not self.activeRack then return end
  else
    if not self.fxRack.dropInto(tr,at.id,block,d.kind=="ADD FX" and d.data or nil) then return end
    self:landChain(tr,{at.id})
  end
  clearRange(state)
  self.index,self.rackNext=nil,nil
  return true,landed
end

local function groupKey(self,state,tr,small)
  local n=#state.selected
  local name,tip=small and "+ RACK" or "+ NEW RACK","CREATE EMPTY RACK / SHIFT+CLICK FX TO SELECT"
  if opensRack(self,state,tr) then
    name,tip="OPEN RACK","OPEN SELECTED RACK / "..shortcut
  elseif n>0 then
    name="GROUP "..n
    local slots=n==1 and string.format("%02d",state.first+1) or string.format("%02d-%02d",state.first+1,state.first+n)
    tip="GROUP "..slots.." IN ONE CHAIN / "..shortcut
  end
  local reason=groupBlock(self,state,tr,true)
  return name,reason or tip,reason
end

local function clearFilter(self,state,c)
  self:searchStop()
  state.mode=nil
  c:filter("query","")
end

-- Side docks give presets a line of their own below the two primary actions.
-- A blank chain gives the primary accent to the signal path instead.
local function wideHeader(c,self)
  local state,tr=c.state,c.tr
  local side=fit.sideTabs
  local x,right=side and c.x+7 or focus.toolLeft()+6,c.x+c.w
  local h=c.short and 27 or side and 38 or c.top-301
  local fs=h>=32 and 16 or 14
  local selected=#state.selected
  local filtered=state.mode or state.query~=""
  local readOnly=(r.GetPlayState()&4)~=0
  rect(c.x+2,262,c.w-4,c.top-265,c.stripe)
  focus.marquee(x-4,right-x+2)
  local compact=side and c.w<610
  label(self,(compact and "CHAIN " or "FX CHAIN  /  ")..c.total,x+4,265,compact and 98 or 156,25,16,c.ink,0,true,"key")
  local edge=right-focus.compactSpace-76
  local field=min(300,edge-x-(compact and 205 or 265))
  local target="col_CHAIN"
  -- Keep the field's left edge stable when a filter removes the last page.
  local fieldW=field+(c.total<=c.rows and 68 or 0)
  local k=focus.searchField(self,target,state.query,compact and "Find FX..." or "Find in chain...",edge-field,fieldW,"SEARCH CURRENT CHAIN / SHIFT: DIALOG")
  if k then
    if k==2 then c:filter("query","")
    elseif self.shift then c:filter("query",self:ask(c.searchTitle,c.searchTip,state.query))
    else self:searchStart(target,state.query,{apply=function(v) c:filter("query",v:match("^%s*(.-)%s*$")) end}) end
    return true
  end
  local modeX=edge-field-104
  if focus.flat(self,modeX,265,98,25,state.mode or "STATE","FILTER BY STATE / RIGHT RESET","tab",state.mode,false,14,"pick") then
    if self.right then c:filter("mode",nil)
    else
      local ok,value=self:pick("全部插件 / ALL FX",{"ON","BYPASS","OFFLINE"},nil,state.mode)
      if ok then c:filter("mode",value) end
    end
    return true
  end
  local y=296
  local title=tr and string.format("%02d  %s",get_tr_num(tr,"IP_TRACKNUMBER",0),self:trackLabel(tr)) or "Choose a track..."
  if side then x=clamp(floor(right*.42),182,302) end
  local destW=x-26
  if fxGroups.targetField(self,tr,16,y,destW,h,title,fs,not side and "TARGET") then
    ui.hit(self,"FX_BROWSER","target");return true
  end
  local scale=side and (right-x-18)/250 or min(1.20,(right-x-44)/616)
  local function action(name,bw,tip,color,off,primary)
    local width=floor(bw*scale)
    local bh=(primary or side) and h or min(h,28)
    local textSize=primary and fs or (scale<1.07 and 13 or 14)
    local key
    if (color=="mint" or color=="indigo") and not off then key=button(self,x,y,width,bh,name,tip,color,false,textSize)
    else key=focus.flat(self,x,y+(h-bh)//2,width,bh,name,tip,primary and "switch" or "ghost",false,off,textSize) end
    x=x+width+6
    return key==1
  end
  local add=c.count>0 and not filtered and selected==0
  if action(c.count>0 and "ADD FX >" or "FX LIBRARY",125,"BROWSE EFFECTS",add and "mint" or "normal",false,true) then
    focus.openLibrary(self,true,false);return true
  end
  x=x+6
  local blocked=not tr or readOnly or not self.fxRack
  local rack,tip,reason=groupKey(self,state,tr)
  local d=self.cargo
  if d and d.block and d.moved and tr==d.src and not filtered then
    local block=d.block
    local n=#block.ids
    if n>1 or not self.fxRack.isRack(tr,block.first) then
      rack="GROUP "..n
      if self:hit(x,y,floor(125*scale),h) then
        reason=reason or pathBlock(self,tr,d,block.first,block.first+n)
        groupTarget(self,tr,"","GROUP "..n.." FX",reason)
        selected=n
      end
    end
  end
  if reason and not self.cargo and self:hit(x,y,floor(125*scale),h,reason) and self.left then
    self:notice(reason)
  end
  if action(rack,125,tip,selected>0 and "mint" or "normal",blocked or reason or c.lostRange,true) then
    rackAction(self,state,tr,false);return true
  end
  if side then
    x,y,h=16,y+h+4,c.short and 24 or 31
    scale=(right-x-28)/366
  end
  if action("RACK PRESETS",122,"LOAD A SAVED RACK","light",blocked) then
    rackAction(self,state,tr,true);return true
  end
  rect(x+2,y+4,1,h-8,c.line)
  x=x+10
  if action("SAVE CHAIN",110,"SAVE THE ENTIRE TRACK CHAIN","light",not tr or c.count==0) then
    fxGroups.saveChain(self,tr);return true
  end
  if action("CHAIN PRESETS",134,"BROWSE SAVED FX CHAINS","light") then
    focus.openLibrary(self,true,true);return true
  end
  if x+130<right and (selected>0 or filtered) then
    label(self,selected>0 and (reason or shortcut) or "FILTERED",x+10,y,right-x-20,h,13,c.dim,0,true)
  end
end

local function emptyChain(self,c,state,tr,filtered)
  local wide=c.fxWide
  local cy=c.top+c.available//2
  if fit.sideTabs then cy=min(cy,c.top+154) end
  local cx=c.x+c.w//2
  local h=min(c.available-3,wide and 42 or 32)
  if h<21 then return c:empty(filtered and "NO MATCHES" or tr and "NO FX ON TRACK" or "SELECT A TRACK") end
  local w=wide and 184 or 132
  local x,y=cx-w//2,cy-h//2
  local text=filtered and "CLEAR FILTERS" or tr and "ADD FX >" or "SELECT TRACK"
  local detail=filtered and "No matching effects" or tr and self:trackLabel(tr) or "Choose a destination"
  if c.available>h+56 and (not wide or filtered or not tr) then
    label(self,detail,c.x+6,y-31,c.w-12,24,wide and 18 or 14,c.dim,.5,true)
  end
  if tr and not filtered then
    local room=(c.w-w)//2
    local ends=wide and room>=106
    local span=min(wide and 160 or 56,room-(ends and 68 or 15))
    for _,d in ipairs({-1,1}) do
      local u=cx+d*(w//2+9)
      rect(d<0 and u-span or u,cy,span,1,c.line)
      rect(u+d*span-2,cy-2,5,5,c.dim)
      if ends then
        label(self,d<0 and "IN" or "OUT",u+d*(span+34)-20,cy-11,40,22,14,c.dim,.5,true,"lcd")
      end
    end
  end
  if button(self,x,y,w,h,text,detail,"mint",false,wide and 19 or 15)==1 then
    if filtered then clearFilter(self,state,c)
    elseif not tr then ui.hit(self,"FX_BROWSER","target")
    else focus.openLibrary(self,wide,false) end
  end
end

-- The numbered range selector is independent of both the reorder grip and
-- bypass switch. Keep the true slot number, even in a filtered chain.
local function slot(self,x,y,h,index,selected,selectable,hot)
  local over=selectable and hot and not self.cargo and self:hit(x,y,60,h,
    selected and "CLEAR RANGE / DRAG TO RESELECT" or "CLICK FIRST AND LAST FX / DRAG TO SELECT")
  local ink=selected and (night.on and night.gold or focus.accent()) or over and focus.primary() or focus.soft()
  if selectable then
    local cy=y+h//2
    if over then rect(x,y+4,60,h-8,ink,.12) end
    if selected then
      rect(x+5,cy-6,13,13,ink)
      local tick=night.on and DEEP or WHITE
      for i=0,2 do rect(x+7+i,cy+i,2,2,tick) end
      for i=0,5 do rect(x+9+i,cy+2-i,2,2,tick) end
    else frame(x+5,cy-6,13,13,ink,over and 1 or .7,1) end
  end
  label(self,string.format("%02d",index+1),x+21,y,38,h,15,ink,.5,true,selectable and "range" or "lcd")
  return over and self.left
end

local function identity(self,raw,rack,x,y,w,h,bold,ink,short,variants)
  if rack then
    label(self,raw,x,y,w-72,h,19,ink,0,true)
    return label(self,"RACK",x+w-64,y,64,h,14,focus.soft(),1,true,"lcd")
  end
  local info=self:chainInfo(raw)
  if not info then return label(self,raw,x,y,w,h,19,ink,0,bold) end
  fxGroups.row(self,info,x,y,w,h,19,ink,bold,w<385,nil,short,variants)
end

local function chainRows(self,state,c,tr,count)
  -- Keep the filtered positions for repeated A/B clicks. Every row still
  -- reads its live name and status, including changes from a controller.
  local hold=state.statusHold
  if hold and (self.cargo or self.scrollGrab or self.wheel~=0 or hold.tr~=tr or
      hold.mode~=state.mode or hold.query~=state.query or hold.width~=c.w or hold.height~=c.height or
      not self:hit(hold.x,hold.y,hold.w,hold.h) or GFX.getchar(65537)&2==0) then
    state.statusHold,state.index,hold=nil,nil,nil
  end
  if hold then
    if hold.rows and (hold.count~=count or self:fxGUID(tr,hold.index)~=hold.guid) then
      -- Repaint the changed chain immediately, but do not pass the next
      -- press to a replacement until the pointer leaves this switch.
      hold.rows,state.index=nil,nil
    end
    if hold.rows then return #hold.rows,hold.rows end
    if self.left or self.right then
      self.rackNext=nil
      self:notice("FX CHANGED / MOVE AWAY")
      return
    end
  end
  if c.dropList then
    -- The Library borrows the chain for placement. A hidden filter can
    -- otherwise make two distant gaps look like a single insertion line.
    local d=self.cargo
    if d then
      if not d.chainOffsets or d.chainTrack~=tr then
        local at,idx=self.bookmarks.chain or 0,state.index
        if idx and idx.tr==tr then at=idx[at+1] or 0 end
        d.chainTrack,d.chainOffsets=tr,{[2]=at}
      end
      c.offsets=d.chainOffsets
    end
    return count
  end
  return c:filtered(state,count,function(i,needle)
    if state.mode and state.mode~=status(tr,i) then return false end
    if needle=="" then return true end
    local _,name=r.TrackFX_GetFXName(tr,i,"")
    return true,name
  end)
end

-- Compare the row the user saw, not the index now occupying its position.
local function changedSlot(self,state,c,i,guid,hot)
  -- A range sweep still paints the actual chain, including the mouse-up
  -- frame. Only a borrowed placement list belongs to a different view.
  if c.dropList or self.cargo and self.cargo.kind=="ADD FX" then return end
  local j=i-c.at
  local prior=state.slots[j]
  state.slots[j]=guid
  if hot and not self.cargo and (self.left or self.right) and prior and prior~=guid then
    if self.left then clearRange(state) end
    self.rackNext=nil
    self:notice("FX CHANGED")
    return true
  end
end

local function draw(self,state,c)
  if fxGroups.targetChanged(self,state,c) then return end
  local tr=c.tr
  local count=tr and r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  c.query,c.searchTitle,c.searchTip=state.query,"FIND IN CHAIN","输入效果链中的插件名"
  local n,indices=chainRows(self,state,c,tr,count)
  if not n then return end
  if #state.selected>0 and (not c.wide or indices or state.returnTo or not sameRange(self,state,tr,count)) then
    -- Never turn a click aimed at a previously drawn GROUP into + NEW RACK.
    c.lostRange=true
    clearRange(state)
    if not indices and not state.returnTo and c.wide then self:notice("FX CHANGED / RESELECT") end
  end
  state.rackTrack,state.rackCount,state.full=tr,count,c.fxWide
  if c.fxWide then
    c.expanded,c.state,c.header,c.pager=true,state,wideHeader,focus.rackPager
    c.total,c.count=n,count
    c.short=fit.sideTabs and c.height<320
    c.top=c.short and 354 or fit.sideTabs and 374 or c.height>=145 and 337 or 326
    c.available=c.height-(c.top-260)-10
    c.rows=clamp(c.available//(c.short and 30 or 36),1,48)
    c.rowH=min(44,c.available//c.rows)
    self.rackText,self.rackFontSize={},17
    -- Keep a visible range anchor within reach on resize. An intentional
    -- scroll away from it must not pull the list back.
    local first,at=state.first,self.offsets[2]
    if first and state.visibleRows and c.rows<state.visibleRows and first>=at and first<at+state.visibleRows then
      self.offsets[2]=max(at,min(first+#state.selected-c.rows,first))
    end
    state.visibleRows=c.rows
    -- Reveal the actual container, never the row formerly at that index.
    -- A return highlight is not a selection for the next GROUP operation.
    if state.returnTo then
      local landing=state.landing
      state.flash,state.landing=nil,nil
      local i=self:fxFind(tr,state.returnTo)
      if i and indices then
        local real=i
        i=nil
        for j,id in ipairs(indices) do if id==real then i=j-1;break end end
        if not i then self:notice("RACK HIDDEN BY FILTER") end
      end
      if i then
        local span=1
        if landing and landing.track==tr and landing.ids[1]==state.returnTo then
          state.flash={}
          for _,id in ipairs(landing.ids) do state.flash[id]=true end
          if not indices then span=min(c.rows,#landing.ids) end
        end
        self.offsets[2]=clamp(self.offsets[2],max(0,i-c.rows+span),i)
        state.highlight,state.untilTime=state.returnTo,r.time_precise()+1.8
      end
      state.returnTo=nil
    end
  end
  if c.dropList then
    c.expanded,c.pager=true,function() return 0 end
  end
  if self.point then self.point:scroll(c,indices) end
  if not c:begin(n) then return end
  local placing=self.singlePage and self.cargo and self.cargo.kind=="ADD FX" and c.wide and not c.fxWide
  if placing and not c.dropList then
    label(self,"INSERT IN    /    "..self:trackLabel(tr),c.x+12,286,c.w-115,21,15,c.ink,0,true)
  elseif not placing and c.wide and not c.fxWide then
    if c:filterChip("STATE","mode",min(74,c.room),"FILTER STATUS","全部插件 / ALL FX",
                    {"ON","BYPASS","OFFLINE"}) then return end
    local start=c.cx
    local big=c.w>=405
    local a,b=big and 104 or 74,big and 98 or 52
    local ids=state.selected
    if tr and self.fxRack then
      local name,tip,reason=groupKey(self,state,tr,not big)
      local k=button(self,start,286,a,20,name,tip.." / RIGHT: RACK PRESETS",
        #ids>0 and "mint" or "indigo",reason or c.lostRange,big and 14 or 12)
      if reason and not self.cargo and self:hit(start,286,a,20,tip.." / RIGHT: RACK PRESETS") then
        if self.left then self:notice(reason) elseif self.right then k=2 end
      end
      if k then rackAction(self,state,tr,k==2);return end
      k=button(self,start+a+4,286,b,20,big and "SAVE CHAIN" or "SAVE","SAVE CHAIN / RIGHT: CHAIN PRESETS","light",false,big and 13 or 12)
      if k==1 then fxGroups.saveChain(self,tr);return end
      if k==2 then fxGroups.chainListMenu(self,tr);return end
      local labelX=start+a+b+16
      self:text(self:trackLabel(tr),labelX,293,max(0,c.x+c.w-labelX-16-px_w(c.range,1)),c.dim)
    end
  end
  local cargo=self.cargo
  local idle=not cargo
  if cargo and cargo.kind=="FX RANGE" and cargo.moved and self.down and not indices and
     cargo.src==tr and self.x>=c.x and self.x<c.right and self.y>=c.top then
    local real=c.at+(self.y-c.top)//c.rowH
    if real<=c.finish and cargo.last~=real then
      state.start=cargo.data
      selectRange(self,state,tr,real,self:fxGUID(tr,real),false)
      cargo.last=real
      cargo.block=takeBlock(state,real,self:fxGUID(tr,real))
    end
  end
  -- Insertion gaps are resolved against this frame's chain, using the real
  -- (unfiltered) index of the row under the pointer.
  local fxDrag=c.wide and tr and cargo and cargo.moved and not (cargo.nearOrigin or cargo.recording) and
    (cargo.kind=="ADD FX" or (cargo.kind=="MOVE FX" and cargo.src==tr))
  local function gapAt()
    if not idle and not fxDrag then return nil end
    if self.x<c.x or self.x>=c.right or self.y<c.top then return nil end
    if n==0 then return count==0 and self.y<c.top+c.rows*c.rowH and 0 or nil end
    for i=c.at,c.finish do
      local top=c.top+(i-c.at)*c.rowH
      if self.y<top+c.rowH then
        local real=indices and indices[i+1] or i
        return self.y<top+floor(c.rowH/2) and real or real+1
      end
    end
    if self.y<c.top+c.rows*c.rowH and (not indices or indices[n]==count-1) then return count end
  end
  local dragGap
  if fxDrag then
    dragGap=gapAt()
    if dragGap then
      self:fxSetAt(tr,dragGap)
      self.hover=self:fxGapText(tr,dragGap)
    end
  end
  local accent=night.on and PINK or RASPBERRY
  if n==0 then
    if dragGap then rect(c.x+4,c.top-1,c.right-c.x-8,2,accent) end
    if c.wide and not cargo and not self.scrollGrab then return emptyChain(self,c,state,tr,indices) end
    if placing and not indices then
      label(self,"First effect on this track",c.x+8,c.top,c.w-16,c.available,17,c.dim,.5)
      return
    end
    return c:empty(indices and "NO MATCHES" or tr and "NO FX ON TRACK" or "SELECT A TRACK")
  end
  if not c.wide then
    -- Narrow docks keep the original single-click chain list.
    for i=c.at,c.finish do
      local real=indices and indices[i+1] or i
      local _,name=r.TrackFX_GetFXName(tr,real,"")
      local value=status(tr,real)
      local color=value=="OFFLINE" and CORAL or value=="ON" and c.accent or (night.on and YELLOW or PLUM)
      local hot,cy,y=c:row(i,"OPEN / HIDE FX")
      local guid=self:fxGUID(tr,real)
      if self.point then self.point:fx(c.x+3,y,c.right-c.x-6,c.rowH,tr,real,guid) end
      if changedSlot(self,state,c,i,guid,hot) then return end
      c:label(cy,string.format("%02d",real+1),name or "",color,value)
      if hot and self.left and self:same() and idle then
        ui.hit(self,"CHAIN",tr,real,name or "",false,nil,guid)
      end
    end
    return
  end
  local hx=c.x+5
  local gripW=c.fxWide and fit.sideTabs and 23 or HANDLE_W
  -- Let the full OFFLINE legend belong to the switch, including its last
  -- pixels in a scaled dock. Keep the start of the name/drag target fixed.
  local statusW=c.fxWide and 89 or STATUS_W
  local sx=c.fxWide and hx+gripW+68 or c.right-6-statusW
  local nameX=sx+statusW+(c.fxWide and 3 or 10)
  local nameWidth=c.right-(c.dropList and hx+59 or nameX+12)
  if (c.short or c.dropList) and nameWidth<305 and count>1 then
    local cache=state.identity
    if not cache or cache.tr~=tr or cache.count~=count or cache.version~=self.index then
      state.identity={tr=tr,count=count,version=self.index,variants=fxGroups.variants(self,nil,tr)}
    end
    c.variants=state.identity.variants
  end
  for i=c.at,c.finish do
    local real=indices and indices[i+1] or i
    local _,name=r.TrackFX_GetFXName(tr,real,"")
    name=name or ""
    local guid=self:fxGUID(tr,real)
    local value=status(tr,real)
    local color=value=="OFFLINE" and CORAL or value=="ON" and c.accent or (night.on and YELLOW or PLUM)
    local rowY=c.top+(i-c.at)*c.rowH
    local hot,cy=c:row(i,idle and "CLICK NAME: OPEN / DRAG: COPY" or nil)
    if self.point then self.point:fx(c.x+3,rowY,c.right-c.x-6,c.rowH,tr,real,guid) end
    if changedSlot(self,state,c,i,guid,hot) then return end
    local rack=self.fxRack and self.fxRack.isRack(tr,real)
    if hot and c.fxWide and idle then self.hover=(rack and "ENTER RACK / GRIP TO MOVE" or "OPEN FX / DRAG TO COPY").." / "..name end
    if c.fxWide and guid and (guid==state.highlight or state.flash and state.flash[guid]) and
       c.now<state.untilTime and not cargo then
      local glow=state.flash and focus.signal() or accent
      rect(c.x+4,rowY,c.right-c.x-8,c.rowH,glow,.15)
      rect(c.x+3,rowY,3,c.rowH,glow)
    end
    if c.fxWide then cy=rowY+c.rowH//2 end
    if rack then name=((c.fxWide or c.dropList) and "" or "[RACK] ")..name:gsub("^MPS Rack %- ","") end
    -- The library borrows this view for placement. A selection in the
    -- original chain is not part of the new effect being carried.
    local selected=not placing and state.first and real>=state.first and real<state.first+#state.selected
    if selected or (c.fxWide and hot) then
      local joined=selected and i<c.finish and real<state.first+#state.selected-1
      focus.rowTint(c.x+4,rowY,c.right-c.x-8,joined and c.rowH or c.rowH-1,selected,hot)
    end
    if c.fxWide and slot(self,hx+gripW+4,rowY,c.rowH,real,selected,not indices and guid,hot) then
      if self:same() then beginSweep(self,state,tr,real,guid) end
      return
    end
    -- The left edge always reorders. Only the middle of a rack name
    -- takes a drop inside the group. Keep the upper/lower gaps intact.
    if fxDrag and dragGap and rack and guid and not indices and (cargo.block or cargo.kind=="ADD FX") then
      local left=c.dropList and hx+52 or c.fxWide and nameX or c.x+NAME_X
      local inset=max(4,c.rowH//5)
      if self:hit(left,rowY+inset,c.right-left-6,c.rowH-2*inset) then
        local reason
        if cargo.block then
          local b=cargo.block
          if real>=b.first and real<b.first+#b.ids then reason="SAME RACK"
          else reason=pathBlock(self,tr,cargo,min(real,b.first),max(real+1,b.first+#b.ids)) end
        end
        local verb=cargo.kind=="ADD FX" and "ADD TO " or "INTO "
        local paths=tonumber(self.fxRack.get(tr,real,"container_count")) or 0
        local where=paths>1 and "  /  CHOOSE CHAIN" or
          cargo.block and cargo.block.first<real and "  /  FIRST" or "  /  END"
        local groupName=name:gsub("^%[RACK%] ","")
        groupTarget(self,tr,guid,verb..groupName..where,reason)
        cargo.groupAt.name=string.format("%02d   %s",real+1,groupName)
        cargo.groupAt.action=paths>1 and "CHOOSE CHAIN" or
          (cargo.kind=="ADD FX" and "ADD" or "MOVE").."  /  "..(cargo.block and cargo.block.first<real and "FIRST" or "END")
        dragGap=nil
        local ink=reason and focus.amber() or focus.signal()
        rect(left-5,rowY+1,c.right-left-2,c.rowH-3,ink,.17)
        frame(left-5,rowY+1,c.right-left-2,c.rowH-3,ink,.94,1)
      end
    end
    local zone="name"
    if idle and tr then
      if self:hit(hx,rowY,gripW,c.rowH,c.fxWide and not indices and "DRAG TO MOVE / DROP ON GROUP OR RACK NAME" or "DRAG TO MOVE / COPY TO TRACK") then
        zone="handle"
      elseif self:hit(sx,rowY,statusW,c.rowH,value=="OFFLINE" and "FX OFFLINE" or
             (value=="ON" and "CLICK: BYPASS" or "CLICK: ENABLE")) then
        zone="status"
      end
    end
    -- Status color bar, then the independent grip, real slot number, name and
    -- the clickable status chip with the actual chain index semantics.
    if not c.dropList then
      if not c.fxWide then rect(c.x+4,cy-3,2,7,color) end
      local grip=(zone=="handle" and hot) and accent or c.dim
      for row=0,2 do
        rect(hx+gripW//2-3,cy-4+row*3,2,2,grip)
        rect(hx+gripW//2+1,cy-4+row*3,2,2,grip)
      end
    end
    -- The first label is the plug-in name in both layouts. The maker,
    -- format, range, bypass switch and grip have no pin-menu gesture.
    local nameLabel=hot and zone=="name" and not rack and self.fxInputMenu and #(self.rackText or {})+1
    if c.dropList then
      -- A drop selects a gap, never a bypass switch or another grip.
      focus.lamp(hx+3,rowY+c.rowH//2,value=="ON",value=="OFFLINE")
      label(self,string.format("%02d",real+1),hx+16,rowY,32,c.rowH,14,c.dim,.5,true,"lcd")
      identity(self,name,rack,hx+52,rowY,nameWidth,c.rowH,false,
        value=="ON" and focus.primary() or focus.soft(),true,c.variants)
    elseif c.fxWide then
      local xpos=nameX
      if self.singlePage and cargo and cargo.kind=="COPY FX" and cargo.moved then
        xpos=max(xpos,focus.toolLeft()+6)
      end
      identity(self,name,rack,xpos,rowY,c.right-xpos-12,c.rowH,selected or rack,
        value=="ON" and focus.primary() or focus.soft(),c.short,c.variants)
      local bh=min(28,c.rowH-4)
      local by=rowY+(c.rowH-bh)//2
      local node=sx+9
      if not indices then
        if i>c.at then rect(node,rowY,1,cy-rowY-6,c.line) end
        if i<c.finish then rect(node,cy+6,1,rowY+c.rowH-cy-6,c.line) end
      end
      focus.fxSwitch(self,sx,by,statusW,bh,value,zone=="status")
    else
      px(string.format("%02d",real+1),c.x+INDEX_X,cy,1,c.dim)
      self.rackText=self.rackText or {}
      label(self,name,c.x+NAME_X,rowY,max(0,sx-c.x-NAME_X-4),c.rowH,14,c.ink)
      rect(sx,cy-4,statusW,14,color,0.12)
      frame(sx,cy-4,statusW,14,color,0.6,1)
      px_c(value,sx+floor(STATUS_W/2),cy,1,color)
    end
    local box=nameLabel and self.rackText[nameLabel]
    if box and self:hit(box[2],box[3],box[4],box[5],"OPEN / RIGHT: PINS / DRAG COPY / SHIFT RANGE / "..name) and
       self.right and not self.down and self:same() and self:target()==tr then
      if not guid or self:fxFind(tr,guid)~=real then return self:notice("FX CHANGED") end
      self.rackNext=nil
      return self:fxInputMenu(tr,guid)
    end
    -- Gaps around a small grip, slot or lamp are not a plug-in name.
    local gutter=fit.sideTabs and c.fxWide and zone=="name" and self.x<sx+statusW
    if hot and self.left and self:same() and idle and not gutter then
      if self.fxRack and zone=="name" and self.shift then
        if indices then self:notice("CLEAR FILTERS TO GROUP")
        else selectRange(self,state,tr,real,guid,false) end
      else
        local block=c.fxWide and not indices and zone=="handle" and guid and takeBlock(state,real,guid)
        -- A/B the sound without losing the chosen slots. sameRange still
        -- revalidates their track, order and identities before grouping.
        if zone~="status" and not (block and selected) then clearRange(state) end
        if rack and zone=="name" then
          if not guid or self:fxFind(tr,guid)~=real or self:target()~=tr then return self:notice("FX CHANGED") end
          return self.fxRack.fromTrack(tr,{guid})
        end
        local changed=ui.hit(self,"CHAIN",tr,real,name,true,zone,guid)
        if zone=="status" and changed and state.mode and indices and guid then
          state.statusHold={tr=tr,count=count,index=real,guid=guid,mode=state.mode,query=state.query,
            width=c.w,height=c.height,x=sx,y=rowY,w=statusW,h=c.rowH,rows=indices}
          state.index,self.rackNext=nil,nil
        end
        if block and self.cargo then self.cargo.block=block end
      end
    end
  end
  if dragGap then
    local b=cargo.block
    if b then
      local last=b.first+#b.ids
      if dragGap>=b.first and dragGap<=last then
        accent=c.dim
      elseif #b.ids>1 and cargo.fxAt then
        cargo.fxAt.reason=pathBlock(self,tr,cargo,min(b.first,dragGap),max(last,dragGap))
        if cargo.fxAt.reason then accent=focus.amber() end
      end
    end
    local lineY=c.top+max(1,(c.finish-c.at+1))*c.rowH
    for i=c.at,c.finish do
      local real=indices and indices[i+1] or i
      if real>=dragGap then lineY=c.top+(i-c.at)*c.rowH;break end
    end
    rect(c.x+4,lineY-1,c.right-c.x-8,2,accent)
    rect(c.x+4,lineY-4,2,8,accent)
    rect(c.right-8,lineY-4,2,8,accent)
  end
end

ui.register{id="CHAIN",title="FX CHAIN",slot="embedded",state=function() return {query="",selected={},slots={}} end,draw=draw,hit=hit,key=key}
