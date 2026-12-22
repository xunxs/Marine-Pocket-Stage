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
end

local HANDLE_W,STATUS_W,INDEX_X,NAME_X=13,46,21,36

local function draw(self,state,c)
  local tr=c.tr
  local count=tr and r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  c.query,c.searchTitle,c.searchTip=state.query,"FIND IN CHAIN","输入效果链中的插件名"
  local n,indices=c:filtered(state,count,function(i,needle)
    if state.mode and state.mode~=status(tr,i) then return false end
    if needle=="" then return true end
    local _,name=r.TrackFX_GetFXName(tr,i,"")
    return true,name
  end)
  if not c:begin(n) then return end
  if c.wide then
    if c:filterChip("STATE","mode",min(99,c.room),"FILTER STATUS","全部插件 / ALL FX",
                    {"ON","BYPASS","OFFLINE"}) then return end
    -- Save the whole chain as a local preset. Right-click lists saved chains
    -- to preview and apply; the rack keeps the same row geometry.
    local rangeW=max(79,px_w(c.range or "",1))
    local saveW=38
    local saveX=c.x+c.w-9-rangeW-saveW-2
    local labelW=max(0,c.room-(c.cx-c.x)-4-saveW-60)
    if state.rackTrack~=tr then state.rackTrack,state.selected,state.start=tr,{},nil end
    local ids=state.selected or {}
    if tr and self.fxRack and self:key(saveX-58,286,55,19,#ids>0 and "GRP "..#ids or "RACK","normal",
      "SHIFT + CLICK FX: SELECT RANGE / RACK: GROUP OR CREATE / RIGHT: LOAD PRESET") then
      if self.right then self.fxRack.presets(self.fxRack.new(tr))
      else self.fxRack.fromTrack(tr,ids) end
      state.selected,state.start={},nil
      return
    end
    if tr then self:text(self:trackLabel(tr),c.cx+5,293,labelW,c.dim) end
    local k=tr and self:key(saveX,286,saveW,19,"SAVE","light","SAVE CHAIN AS PRESET / RIGHT: SAVED CHAINS")
    if k==1 then fxGroups.saveChain(self,tr);return end
    if k==2 then fxGroups.chainListMenu(self,tr);return end
  end
  local cargo=self.cargo
  local idle=not cargo
  -- Insertion gaps are resolved against this frame's chain, using the real
  -- (unfiltered) index of the row under the pointer.
  local fxDrag=c.wide and tr and cargo and cargo.moved and
    (cargo.kind=="ADD FX" or (cargo.kind=="MOVE FX" and cargo.src==tr))
  local function gapAt()
    if not idle and not fxDrag then return nil end
    if self.x<c.x or self.x>=c.right or self.y<c.top then return nil end
    if n==0 then return self.y<c.top+c.rows*c.rowH and 0 or nil end
    for i=c.at,c.finish do
      local top=c.top+(i-c.at)*c.rowH
      if self.y<top+c.rowH then
        local real=indices and indices[i+1] or i
        return self.y<top+floor(c.rowH/2) and real or real+1
      end
    end
    if self.y<c.top+c.rows*c.rowH then return count end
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
    return c:empty(indices and "NO MATCHES" or tr and "NO FX ON TRACK" or "SELECT A TRACK")
  end
  if not c.wide then
    -- Narrow docks keep the original single-click chain list.
    for i=c.at,c.finish do
      local real=indices and indices[i+1] or i
      local _,name=r.TrackFX_GetFXName(tr,real,"")
      local value=status(tr,real)
      local color=value=="OFFLINE" and CORAL or value=="ON" and c.accent or (night.on and YELLOW or PLUM)
      local hot,cy=c:row(i,"OPEN / HIDE FX")
      c:label(cy,string.format("%02d",real+1),name or "",color,value)
      if hot and self.left and self:same() and idle then
        ui.hit(self,"CHAIN",tr,real,name or "",false,nil,self:fxGUID(tr,real))
      end
    end
    return
  end
  local hx=c.x+5
  local sx=c.right-6-STATUS_W
  for i=c.at,c.finish do
    local real=indices and indices[i+1] or i
    local _,name=r.TrackFX_GetFXName(tr,real,"")
    name=name or ""
    local guid=self:fxGUID(tr,real)
    local value=status(tr,real)
    local color=value=="OFFLINE" and CORAL or value=="ON" and c.accent or (night.on and YELLOW or PLUM)
    local rowY=c.top+(i-c.at)*c.rowH
    local hot,cy=c:row(i,idle and "CLICK NAME: OPEN / DRAG: COPY" or nil)
    local rack=self.fxRack and self.fxRack.isRack(tr,real)
    if rack then name="[RACK] "..name:gsub("^MPS Rack %- ","") end
    for _,id in ipairs(state.selected or {}) do
      if id==guid then rect(c.x+5,rowY,c.right-c.x-9,c.rowH,accent,.26) end
    end
    local zone="name"
    if idle and tr then
      if self:hit(hx,rowY,HANDLE_W,c.rowH,"DRAG HANDLE: REORDER / OTHER TRACK: COPY") then
        zone="handle"
        self.hover="DRAG HANDLE: REORDER / OTHER TRACK: COPY"
      elseif self:hit(sx,rowY,STATUS_W,c.rowH,value=="OFFLINE" and "FX OFFLINE" or
             (value=="ON" and "CLICK: BYPASS" or "CLICK: ENABLE")) then
        zone="status"
      end
    end
    -- Status color bar, then the independent grip, real slot number, name and
    -- the clickable status chip with the actual chain index semantics.
    rect(c.x+4,cy-3,2,7,color)
    local grip=(zone=="handle" and hot) and accent or c.dim
    for row=0,2 do
      rect(hx+3,cy-4+row*3,2,2,grip)
      rect(hx+7,cy-4+row*3,2,2,grip)
    end
    px(string.format("%02d",real+1),c.x+INDEX_X,cy,1,c.dim)
    self:text(name,c.x+NAME_X,cy,max(0,sx-c.x-NAME_X-4),c.ink)
    local chip=color
    rect(sx,cy-4,STATUS_W,14,chip,0.12)
    frame(sx,cy-4,STATUS_W,14,chip,0.6,1)
    px_c(value,sx+floor(STATUS_W/2),cy,1,chip)
    if hot and self.left and self:same() and idle then
      if self.fxRack and zone=="name" and self.shift then
        local anchor=real
        for j=0,count-1 do if state.start==self:fxGUID(tr,j) then anchor=j;break end end
        state.start=state.start or guid
        state.selected={}
        for j=min(anchor,real),max(anchor,real) do table.insert(state.selected,self:fxGUID(tr,j)) end
        self.rackNext=nil
      else
        state.start,state.selected=nil,{}
        if rack and zone=="name" then self.fxRack.fromTrack(tr,{guid});return end
        ui.hit(self,"CHAIN",tr,real,name,true,zone,guid)
      end
    end
  end
  if dragGap then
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

ui.register{id="CHAIN",title="FX CHAIN",slot="embedded",state=function() return {query=""} end,draw=draw,hit=hit}
