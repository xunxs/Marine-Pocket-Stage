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

local button,label=focus.button,focus.label

-- Navigation never groups FX. This is the only toolbar path that can do so.
local function rackAction(self,state,tr,load)
  if not self:same() or not tr or self:target()~=tr or not self.fxRack then return end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if load then return self.fxRack.presets(self.fxRack.new(tr)) end
  self.fxRack.fromTrack(tr,state.selected)
  state.selected,state.start={},nil
  self.rackNext=nil
end

local function selectRange(self,state,tr,real,guid,toggle)
  if not guid then return self:notice("FX CHANGED") end
  self.rackNext=nil
  if toggle then
    for _,id in ipairs(state.selected) do
      if id==guid then state.selected,state.start={},nil;return end
    end
  end
  local first=self:fxFind(tr,state.start) or real
  local ids={}
  for j=min(first,real),max(first,real) do
    local id=self:fxGUID(tr,j)
    if not id then return self:notice("FX CHANGED") end
    ids[#ids+1]=id
  end
  state.start,state.selected=self:fxGUID(tr,first),ids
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
  local h=side and 38 or c.top-301
  local fs=h>=32 and 16 or 14
  local selected=#state.selected
  local filtered=state.mode or state.query~=""
  local readOnly=(r.GetPlayState()&4)~=0
  rect(c.x+2,262,c.w-4,c.top-265,c.stripe)
  focus.marquee(x-4,right-x+2)
  spr("heart",x,272,1,PINK)
  label(self,"FX CHAIN",x+15,265,98,25,17,c.ink,0,true,"key")
  label(self,tostring(c.total),x+115,265,42,25,15,c.dim,0,true,"lcd")
  local edge=right-focus.compactSpace-76
  local field=min(300,edge-x-265)
  local target="col_CHAIN"
  local k=focus.searchField(self,target,state.query,"Find in chain...",edge-field,field,"SEARCH CURRENT CHAIN / SHIFT: DIALOG")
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
  if c.total<=c.rows then c:pager(self,0,0) end
  local y=296
  local title=tr and string.format("%02d  %s",get_tr_num(tr,"IP_TRACKNUMBER",0),self:trackLabel(tr)) or "Choose a track..."
  if side then x=clamp(floor(right*.42),182,302) end
  local destW=x-26
  if focus.flat(self,16,y,destW,h,"","CHOOSE TARGET TRACK","switch")==1 then
    ui.hit(self,"FX_BROWSER","target");return true
  end
  rect(23,y+6,4,h-12,tr and get_track_color_rgb(tr) or PINK)
  local nameX=35
  if not side or self.lock then
    label(self,self.lock and "PIN" or "TARGET",34,y,56,h,12,c.dim,0,true,"lcd")
    nameX=90
  end
  label(self,title,nameX,y,destW-nameX+4,h,fs,c.ink,0,true)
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
  local rack=selected>0 and ("GROUP "..selected) or "+ NEW RACK"
  if selected==1 then
    local i=self:fxFind(tr,state.selected[1])
    if i and self.fxRack.isRack(tr,i) then rack="OPEN RACK" end
  end
  if action(rack,125,"GROUP SELECTED FX OR CREATE AN EMPTY RACK",selected>0 and "mint" or "indigo",blocked,true) then
    rackAction(self,state,tr,false);return true
  end
  if side then
    x,y,h=16,y+h+4,31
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
    label(self,selected>0 and (selected.." SELECTED") or "FILTERED",x+10,y,right-x-20,h,13,c.dim,0,true)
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
  if c.available>h+56 then
    label(self,detail,c.x+6,y-31,c.w-12,24,wide and 18 or 14,c.dim,.5,true)
  end
  if tr and not filtered then
    local span=min(wide and 160 or 56,(c.w-w)//2-15)
    for _,d in ipairs({-1,1}) do
      local u=cx+d*(w//2+9)
      rect(d<0 and u-span or u,cy,span,1,c.line)
      rect(u+d*span-2,cy-2,5,5,c.dim)
      if wide and span>80 then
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
  if state.rackTrack~=tr or state.rackCount~=count or not state.selected then
    state.rackTrack,state.rackCount,state.selected,state.start=tr,count,{},nil
  end
  if c.fxWide then
    c.expanded,c.state,c.header,c.pager=true,state,wideHeader,focus.rackPager
    c.total,c.count=n,count
    c.top=fit.sideTabs and 374 or c.height>=145 and 337 or 326
    c.available=c.height-(c.top-260)-10
    c.rows=clamp(c.available//36,1,48)
    c.rowH=min(44,c.available//c.rows)
    self.rackText,self.rackFontSize={},17
    if indices then state.selected,state.start={},nil end
    -- Reveal the actual container, never the row formerly at that index.
    -- A return highlight is not a selection for the next GROUP operation.
    if state.returnTo then
      local i=self:fxFind(tr,state.returnTo)
      if i and indices then
        local real=i
        i=nil
        for j,id in ipairs(indices) do if id==real then i=j-1;break end end
        if not i then self:notice("RACK HIDDEN BY FILTER") end
      end
      if i then
        self.offsets[2]=clamp(self.offsets[2],max(0,i-c.rows+1),i)
        state.highlight,state.untilTime=state.returnTo,r.time_precise()+1.8
      end
      state.returnTo=nil
    end
  end
  if not c:begin(n) then return end
  local placing=self.singlePage and self.cargo and self.cargo.kind=="ADD FX" and c.wide and not c.fxWide
  if placing then
    local caption=self.dropRow and "APPEND TO" or "INSERT IN"
    label(self,caption.."    /    "..self:trackLabel(tr),c.x+12,286,c.w-115,21,15,c.ink,0,true)
  elseif c.wide and not c.fxWide then
    if c:filterChip("STATE","mode",min(74,c.room),"FILTER STATUS","全部插件 / ALL FX",
                    {"ON","BYPASS","OFFLINE"}) then return end
    local start=c.cx
    local big=c.w>=405
    local a,b=big and 104 or 74,big and 98 or 52
    local ids=state.selected
    if tr and self.fxRack then
      local name=#ids>0 and "GROUP "..#ids or big and "+ NEW RACK" or "+ RACK"
      local k=button(self,start,286,a,20,name,"GROUP OR CREATE / RIGHT: RACK PRESETS",
        #ids>0 and "mint" or "indigo",false,big and 14 or 12)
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
      local hot,cy=c:row(i,"OPEN / HIDE FX")
      c:label(cy,string.format("%02d",real+1),name or "",color,value)
      if hot and self.left and self:same() and idle then
        ui.hit(self,"CHAIN",tr,real,name or "",false,nil,self:fxGUID(tr,real))
      end
    end
    return
  end
  local hx=c.x+5
  local statusW=c.fxWide and 90 or STATUS_W
  local sx=c.fxWide and (hx+(indices and 31 or 110)) or c.right-6-statusW
  for i=c.at,c.finish do
    local real=indices and indices[i+1] or i
    local _,name=r.TrackFX_GetFXName(tr,real,"")
    name=name or ""
    local guid=self:fxGUID(tr,real)
    local value=status(tr,real)
    local color=value=="OFFLINE" and CORAL or value=="ON" and c.accent or (night.on and YELLOW or PLUM)
    local rowY=c.top+(i-c.at)*c.rowH
    local hot,cy=c:row(i,idle and "CLICK NAME: OPEN / DRAG: COPY" or nil)
    if c.fxWide and guid and guid==state.highlight and c.now<state.untilTime then
      rect(c.x+4,rowY,c.right-c.x-8,c.rowH,accent,.15)
      rect(c.x+3,rowY,3,c.rowH,accent)
    end
    if c.fxWide then cy=rowY+c.rowH//2 end
    local rack=self.fxRack and self.fxRack.isRack(tr,real)
    if rack then name="[RACK] "..name:gsub("^MPS Rack %- ","") end
    local selected=false
    for _,id in ipairs(state.selected) do
      if id==guid then selected=true;rect(c.x+5,rowY,c.right-c.x-9,c.rowH,accent,.26);break end
    end
    if c.fxWide and not indices and guid then
      local bh=min(26,c.rowH-6)
      if focus.flat(self,hx+22,rowY+(c.rowH-bh)//2,72,bh,selected and "CLEAR" or "SELECT",
          "SELECT FIRST AND LAST SERIAL FX / CLEAR RANGE","tab",selected,false,13)==1 then
        selectRange(self,state,tr,real,guid,true);return
      end
    end
    local zone="name"
    if idle and tr then
      if self:hit(hx,rowY,HANDLE_W,c.rowH,"DRAG HANDLE: REORDER / OTHER TRACK: COPY") then
        zone="handle"
        self.hover="DRAG HANDLE: REORDER / OTHER TRACK: COPY"
      elseif self:hit(sx,rowY,statusW,c.rowH,value=="OFFLINE" and "FX OFFLINE" or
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
    if c.fxWide then
      local xpos=sx+statusW+18
      if self.singlePage and cargo and cargo.kind=="COPY FX" and cargo.moved then
        xpos=max(xpos,focus.toolLeft()+6)
      end
      label(self,string.format("%02d",real+1),xpos,rowY,40,c.rowH,15,c.dim,0,true,"lcd")
      label(self,name,xpos+40,rowY,c.right-xpos-50,c.rowH,19,c.ink,0,selected or rack)
      local bh=min(28,c.rowH-4)
      local by=rowY+(c.rowH-bh)//2
      rect(sx,by,statusW,bh,night.on and night.bg or CREAM,.45)
      rect(sx,by,statusW,bh,color,zone=="status" and .28 or .08)
      if not indices then
        local node=sx+10
        if i>c.at then rect(node,rowY,1,cy-rowY-4,c.line) end
        if i<c.finish then rect(node,cy+4,1,rowY+c.rowH-cy-4,c.line) end
        spr(value=="ON" and "heart" or "heart_o",node-3,cy-3,1,color)
      else rect(sx+6,cy-2,4,4,color) end
      label(self,value,sx+13,by,statusW-16,bh,14,color,.5,true,"lcd")
    else
      px(string.format("%02d",real+1),c.x+INDEX_X,cy,1,c.dim)
      self.rackText=self.rackText or {}
      label(self,name,c.x+NAME_X,rowY,max(0,sx-c.x-NAME_X-4),c.rowH,14,c.ink)
      rect(sx,cy-4,statusW,14,color,0.12)
      frame(sx,cy-4,statusW,14,color,0.6,1)
      px_c(value,sx+floor(STATUS_W/2),cy,1,color)
    end
    if hot and self.left and self:same() and idle then
      if self.fxRack and zone=="name" and self.shift then
        if indices then self:notice("CLEAR FILTERS TO GROUP")
        else selectRange(self,state,tr,real,guid,false) end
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
