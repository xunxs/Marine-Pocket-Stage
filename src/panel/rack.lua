local function trimmed(s) return (tostring(s):match("^%s*(.-)%s*$")) end
-- Navigation changes the view only. In particular, entering FX RACK must
-- never call fromTrack(), which can group FX or create a new container.
local tools={ROUTING="ROUTING",CHAIN="FX RACK",LIBRARY="FX RACK",SAMPLES="SAMPLES",TRACKS="TRACK FINDER"}
local function switchTool(self,from,to)
  if from==to or self.cargo or not self:same() then return end
  self:parkRack()
  self:searchStop()
  self.scrollGrab,self.rackNext=nil,nil
  if from=="SAMPLES" then
    self:cancelMix()
    self.sampleWide,self.keepSample=false,true
  elseif from=="ROUTING" then ui.hit(self,"ROUTING_WIDE","close")
  elseif from=="FX RACK" then ui.hit(self,"FX_BROWSER","close")
  elseif from=="TRACK FINDER" then ui.hit(self,"TRACK_FINDER","close") end

  if to and to~="SAMPLES" and self.fileOpen then self:showSamples(false) end
  if to=="SAMPLES" then
    self:showSamples(true)
    self.sampleWide,self.keepSample=true,true
  elseif to=="ROUTING" then
    self:showSamples(false)
    ui.hit(self,"ROUTING_WIDE","open")
  elseif to=="FX RACK" then
    ui.hit(self,"FX_BROWSER","open")
  elseif to=="TRACK FINDER" then ui.hit(self,"TRACK_FINDER","open") end
end

-- Only a visible library owns Back. Its filters and bookmarks outlive the
-- view, and a library behind another tab must never swallow that tab's Esc.
function work:leaveLibrary()
  local fx=self.pageStates.FX_BROWSER
  if self.catalogOpen and fx and fx.open and not self.finderOpen and not self.fileOpen
     and fit.rackH>=105 and not self.activeRack then
    self:searchStop()
    self:browseFX()
    return true
  end
end

-- Entering the expanded browser is an explicit, read-only navigation action.
-- A user opening ADD FX should never land on a previously viewed preset list.
function focus.openLibrary(self,full,presets)
  if self.cargo or not self:same() then return end
  self:searchStop()
  if not self.catalogOpen then self:browseFX() end
  if not self.catalogOpen then return end
  if not full then switchTool(self,nil,"FX RACK") end
  local s=self:pageState("FX_BROWSER")
  if (s.view=="CHAINS")~=presets then ui.hit(self,"FX_BROWSER","chains") end
  self.rackNext=nil
end

-- Navigation and primary actions have different visual roles.
local COMPACT=82
focus.compactSpace=COMPACT+5
local function sizeKey(self,edge,w,full,tip)
  local x,y,h=edge-w-5,full and 264 or 262,full and 27 or 23
  local hot=not self.cargo and self:hit(x,y,w,h,tip)
  local pressed=hot and self.down
  local muted=full and night.on
  local ink=muted and night.frost or DEEP
  local bg=full and (muted and night.key or CREAM_L) or (hot and PINK_L or PINK)
  local line=full and (muted and night.edge or BORDER_LAV) or PINK_D
  draw_keycap(x,y,w,h,bg,hot and PINK or line,full and line or PINK_LL,line,pressed,hot)
  self.rackText=self.rackText or {}
  local d=full and -1 or 1
  local u,cy=x+w-10,y+h//2-1+(pressed and 1 or 0)
  focus.label(self,full and "COMPACT" or "WIDE",x+1,y+(pressed and 1 or 0),w-16,h,
    full and 12 or w<65 and 13 or 15,ink,.5,true)
  for i=-3,3 do rect(u+i,cy-i,2,2,ink) end
  rect(u+(d<0 and -3 or -1),cy-3*d,6,2,ink)
  rect(u+3*d,cy+(d<0 and -1 or -3),2,6,ink)
  return hot and self.left
end

local tabs={"ROUTING","FX RACK","SAMPLES"}
function focus.toolLeft()
  return clamp(floor(fit.rackW*.265),fit.rectW<926 and 276 or 250,370)
end
-- One page per dock. The old embedded tools remain available to custom
-- page registries, which may have registered additional non-browser tools.
local sections={"TRACK FINDER","FX RACK","ROUTING","SAMPLES"}
local names={"TRACKS","FX RACK","ROUTING","SAMPLES"}
-- The dragged track can differ from both the selection and a pinned deck.
-- Page navigation must not select either endpoint in REAPER.
function work:openTrackRoute(src,dst)
  local fromTracks=self.singlePage and self.finderOpen
  if self.finderOpen then
    switchTool(self,sections[1],sections[3])
  elseif not self.singlePage then
    switchTool(self,nil,sections[3])
  end
  if not self:pageState("ROUTING_WIDE").open then return self:notice("DROP CANCELLED") end
  self:routeDropPreview("sidechain",src,dst,fromTracks)
end
function work:finishTrackRoute(plan,res)
  if not self.singlePage or not self:same() or plan.proj~=self.proj then return end
  if plan.fromTracks then switchTool(self,sections[3],sections[1]) end
  if res then
    local a,b=get_tr_num(res.src,"IP_TRACKNUMBER",0),get_tr_num(res.dst,"IP_TRACKNUMBER",0)
    self:showDropResult(string.format("%s %02d > %02d",res.newTrack and "RETURN" or "SENT",a,b),
      "CH "..res.dstPair.."    "..self:trackLabel(res.dst),true)
  elseif plan.fromTracks then self:showDropResult("CANCELLED","No send added",false) end
end
-- Search and the tab strip share navigation. Only a deliberate destination
-- change should end a pending route preview or leave the plug-in library.
function work:openSearchPage(i,row)
  local gs=self.pageStates.GLOBAL_SEARCH
  if not gs or not gs.open or not self.singlePage or self.cargo or not self:same() then return end
  local to=sections[i]
  local route=self.pageStates.ROUTING_WIDE
  local from=self.finderOpen and sections[1] or self.fileOpen and sections[4] or
    route and route.open and sections[3] or sections[2]
  if row and row.track then
    if not self:validTrack(row.track) or (r.GetTrackGUID and r.GetTrackGUID(row.track)~=row.guid) then
      return self:notice("TRACK CHANGED")
    end
    if self:target()~=row.track then
      if self.lock then return self:notice("UNPIN TO SWITCH") end
      self:chooseTrack(row.track,false)
      if self:target()~=row.track then return end
    end
    if route and route.plan then self:routingCancel() end
  end
  if gs.fromDeck then fit:setFocus(true) end
  self:globalCollapse()
  switchTool(self,from,to)
  if i==2 and row then
    if self.catalogOpen then self:browseFX() end
    self.parkedRack=nil
  elseif i==4 and row then
    self:returnSampleFolder(row)
  end
  self.rackNext=nil
end
local function singleNav(self,current)
  local bar=fit.sideTabs
  local left=bar and 8 or 13
  local w=bar and bar[3]-2*left+4 or (current=="SAMPLES" and self.sampleNavEnd or focus.toolLeft())-22
  local start,y,h,gap=left,263,29,1
  if bar then
    focus.backdrop(bar[2],bar[3],bar[4])
    local inset=bar[4]<38 and 1 or 3
    y,h,gap=bar[2]+inset,bar[4]-inset*2-1,4
  end
  local edges={.229,.486,.743,1}
  for i,id in ipairs(sections) do
    local x=start
    start=left+floor(w*edges[i])
    local selected=current==id
    local k=focus.flat(self,x,y,start-x-gap,h,names[i],"SHOW "..names[i],"tab",selected,
      false,w<274 and 12 or 15,i,w>=(bar and 472 or 326) and "icons")
    if k==1 and not selected then
      switchTool(self,current,id)
      return
    end
  end
end
focus.singleNav=singleNav

-- The shortest folded window is a page selector. Only an explicit press
-- opens the existing portrait window. Resizing alone never moves the dock.
function work:pageKeys(tr)
  self.rackText,self.rackNext,self.rackFontSize={},nil,nil
  ui.keys={}
  local active=self.finderOpen and "TRACK FINDER" or self.fileOpen and "SAMPLES"
    or self:pageState("ROUTING_WIDE").open and "ROUTING" or "FX RACK"
  local p=fit.parts[#fit.parts]
  local w,h=p[3],p[4]
  local y=260+(h-28)//2
  focus.backdrop(260,w,h)
  focus.pane(8,260,w-16,h-3)
  local title=tr and string.format("%02d   %s",get_tr_num(tr,"IP_TRACKNUMBER",0),self:trackLabel(tr))
    or (self.lock and "PIN MISSING" or "NO TRACK")
  rect(18,y+5,4,18,tr and get_track_color_rgb(tr) or PINK)
  focus.label(self,title,30,y,w-171,28,17,focus.primary(),0,true)
  if focus.button(self,w-134,y,118,28,"PORTRAIT >","OPEN PAGE IN PORTRAIT WINDOW","mint",false,15)==1 then
    fit.dockRequest=fit.returnDock and (fit.returnSide==1 and "left" or "right") or "toggle"
  end
  singleNav(self,active)
end

-- One destination key in the same slot on the library, editor and pickers.
function focus.backKey(self,x,parent)
  if fit.sideTabs then
    local scale=fit.parts[#fit.parts][3]/fit.rackW
    local left=floor(16*scale+.5)
    local half=floor(focus.toolLeft()*scale*.5)
    return focus.button(self,left,263,2*(half-left),29,"< "..parent,"RETURN TO "..parent,"light",false,16)==1
  end
  return focus.button(self,x+6,264,84,27,"< "..parent,"RETURN TO "..parent,"light",false,15)==1
end
local function toolNav(self,current)
  if self.singlePage then return singleNav(self,current) end
  local pane=current=="SAMPLES" and self.sampleNavEnd or focus.toolLeft()
  local bw=min(105,(pane-36)//3)
  for i,name in ipairs(tabs) do
    local x=16+(i-1)*(bw+4)
    local active=name==current
    local key=focus.button(self,x,264,bw,27,name,"SHOW "..name,active and "rose" or "light",false,bw<85 and 13 or 15)
    if active then rect(x+6,290,bw-12,2,PINK_D) end
    if key==1 and not active then switchTool(self,current,name) end
  end
  if sizeKey(self,fit.rackW-10,COMPACT,true,"RESTORE THREE COLUMNS") then switchTool(self,current,nil) end
end

local function browserHeader(self,c,edge)
  local k,x,w,library,files=c.k,c.x,c.w,c.library,c.files
  local fx=k==2
  local second=fx and library or not fx and files
  local left=ui.byId[fx and "CHAIN" or "ROUTING"].title
  local right=ui.byId[fx and "LIBRARY" or "SAMPLES"].title
  local tight=w<(fx and 410 or 350)
  local a=tight and (fx and 60 or 61) or (fx and 84 or 76)
  local b=tight and (fx and 72 or 61) or (fx and 98 or 76)
  local tabX=x+6
  local function tab(tx,bw,name,on,tip)
    local action=focus.button(self,tx,262,bw,23,name,tip,on and "normal" or "light",false,tight and 11 or 14)
    if on then rect(tx+4,283,bw-8,2,PINK) end
    return action
  end
  local l=tab(tabX,a,left,not second,fx and "TRACK FX CHAIN" or "SENDS AND RECEIVES")
  local rtab=tab(tabX+a+3,b,right,second,fx and "INSTALLED FX / RIGHT REFRESH" or "BROWSE AND DRAG AUDIO")
  if l==1 and second or rtab==1 and not second or fx and rtab==2 then
    if fx then self:browseFX(rtab==2) else self:showSamples(not second) end
    return
  end
  local cursor=tabX+a+b+8
  if library and fx then
    local iw=tight and 33 or 40
    if self:key(cursor,264,iw,18,"INST",self.instruments and "gold" or "light","INSTRUMENTS ONLY")==1 then
      self.instruments=not self.instruments
      self:filterFX(self.fxQuery)
      return
    end
    cursor=cursor+iw+4
  end
  local target,q,samples
  if fx and library then target,q="fx",self.fxQuery or ""
  elseif not fx and files then target,q,samples="samples",self.fileQuery or "",true
  else target,q="col_"..tostring(c.id),c.query or "" end
  local editing=self:searchEditing(target)
  if q~="" or editing or (not fx and files and (self.fileType or self.fileCategory or self.fileKind or self:metaFilterActive())) then
    if self:key(edge-19,264,19,18,"X","rose","CLEAR SEARCH")==1 then
      if target=="fx" then self:filterFX("")
      elseif target=="samples" then self:fileAction("clear")
      else c:filter("query","") end
      return
    end
    edge=edge-22
  end
  local bw=min(146,edge-cursor)
  local needsFolder=samples and (not self.directory or self.scan)
  -- Left click edits inline. Shift+click opens the native text dialog, which
  -- also acts as the fallback when an IME cannot type into gfx.getchar.
  local tip=samples and "SEARCH SUBFOLDERS / SHIFT: DIALOG" or
    (fx and library) and "SEARCH FX / SHIFT: DIALOG" or "SEARCH CURRENT LIST / SHIFT: DIALOG"
  local shown=editing and self:searchDisplay(target,q,"FIND") or (q~="" and q or "FIND")
  local pressed
  if editing and not needsFolder then
    rect(edge-bw,264,bw,18,focus.accent())
    rect(edge-bw+1,265,bw-2,16,night.on and night.key or CREAM_L)
    self:text(shown,edge-bw+4,269,bw-8,focus.primary())
    pressed=self:hit(edge-bw,264,bw,18,tip) and self.left
  else
    pressed=self:key(edge-bw,264,bw,18,shown,q~="" and "indigo" or "light",tip,needsFolder)==1
  end
  if pressed then
    if self.shift then
      if target=="fx" then self:findFX()
      elseif samples then self:fileAction("find")
      else c:filter("query",self:ask(c.searchTitle,c.searchTip,q)) end
    elseif target=="fx" then
      self:searchStart("fx",self.fxQuery or "",{
        apply=function(v) self:filterFX(trimmed(v)) end,
        move=function(dir)
          local n=#(self.fxResults or {})
          if n==0 then return end
          local rows=max(1,self.rackRows or 1)
          local k=clamp((self.fxPick or 0)+dir,1,n)
          self.fxPick=k
          self.offsets[2]=clamp(floor((k-1)/rows)*rows,0,max(0,n-rows))
          self.rackNext=nil
        end,
      })
    elseif samples then
      self:searchStart("samples",self.fileQuery or "",{
        apply=function(v) self:fileFilter(v) end,
        move=function(dir) self:stepSampleDir(dir) end,
      })
    else
      self:searchStart(target,q,{
        apply=function(v) c:filter("query",trimmed(v)) end,
      })
    end
  end
end


local view={}
view.__index=view
local function db(v)
  return v and v>.00001 and string.format("%.1f DB",amp_to_db(v)) or "-INF DB"
end

-- All list tools use the same offsets, scrollbar gutter and page stride.
function view.begin(c,n,controls)
  local self=c.work
  local k,x,w,height,wide,expanded=c.k,c.x,c.w,c.height,c.wide,c.expanded
  local dark,accent,ink,dim,line,paper,stripe=night.on,c.accent,c.ink,c.dim,c.line,c.paper,c.stripe
  local top,rows,rowH,offsets,title=c.top,c.rows,c.rowH,c.offsets or self.offsets,c.title
  local last=max(0,n-rows)
  local at=clamp(offsets[k],0,last)
  local pages=max(1,math.ceil(n/rows))
  local page=at==last and pages or at//rows+1
  if self.singlePage and wide and expanded then
    focus.pane(x,260,w,height-8)
  else
    rect(x+2,260,w-4,height-8,line)
    rect(x,262,w,height-12,line)
    rect(x+1,263,w-2,height-14,paper)
    rect(x+3,261,w-6,24,stripe)
  end
  if not wide or k==1 and not expanded then rect(x+8,268,3,10,accent) end
  local toolName=not self.singlePage and wide and not expanded and not c.header and not c.fxWide and tools[c.id]
  local wideW=fit.rackW>=1100 and 76 or 56
  if toolName and sizeKey(self,x+w,wideW,false,"EXPAND "..toolName) then
    switchTool(self,nil,toolName)
    return
  end
  local pagerEdge=x+w-(toolName and wideW+5 or 0)
  local pw=toolName and 19 or 24
  local prevX,nextX=pagerEdge-2*pw-8,pagerEdge-pw-5
  local edgeX=last>0 and prevX-2 or pagerEdge-3
  local function tool(label,bw,hint,style)
    edgeX=edgeX-bw-3
    if toolName then return focus.button(self,edgeX,263,bw,21,label,hint,style or "normal",false,12) end
    return self:key(edgeX,264,bw,18,label,style or "normal",hint)
  end
  if c.header then
    if c:header(self) then return end
  elseif expanded then
    if focus.header(self,x,w,height,ink,dim,line,stripe) then return end
  elseif wide and k~=1 then
    browserHeader(self,c,prevX-4)
    if not self.rackNext and (self.left or self.right) and self.y<285 and self.x>=x and self.x<x+w then return end
  else
    local query=c.query or ""
    local labelX=x+16
    if wide then
      local go
      if last>0 then
        local text=page.."/"..pages
        if toolName then go=self:key(x+w-84,286,78,19,text,"light","GO TO PAGE")
        else go=tool(text,48,"GO TO PAGE") end
      end
      if go==1 then
        local ok,p=r.GetUserInputs("MARINE  /  "..title,1,"页码  1-"..pages,tostring(page))
        if ok and self:same() then
          local v=tonumber(p)
          if v and v>=1 and v<=pages and v==floor(v) then at=(v-1)*rows
          else self:notice("INVALID PAGE") end
        end
      end
      if controls and controls(self,tool,query) then return end
      if #ui.tools>1 then
        if self:key(labelX,264,23,18,"...","normal","CHOOSE TOOL")==1 then
          local choices={}
          for i,p in ipairs(ui.tools) do choices[i]=p.title end
          local p=ui.tools[self:menu(choices)]
          if p and p.id~=c.id then
            self.toolOffsets[c.id]=offsets[k]
            self.tool,offsets[k]=p.id,self.toolOffsets[p.id] or 0
            self.rackNext,self.scrollGrab=nil,nil
            return
          end
        end
        labelX=labelX+26
      end
    end
    if not wide and c.k==2 then
      -- Narrow docks keep the first column header; FIND ALL lives there.
      local bx=edgeX-58-3
      if tool("FIND ALL",58,"FIND ALL: TRACKS / FX / SAMPLES  (/)","gold")==1 then
        ui.hit(self,"GLOBAL_SEARCH","open")
        return
      end
      self.globalEntryBox={x=bx,y=264,w=58,h=18}
    end
    local space=edgeX-labelX-4
    local editingTracks=c.id=="TRACKS" and self:searchEditing("tracks")
    local heading=editingTracks and self:searchDisplay("tracks",query,title.." / "..n)
      or (query~="" and query or title.." / "..n)
    if not editingTracks and wide and size(heading)>space and size(title)<=space and query=="" then heading=title end
    if not editingTracks and size(heading)>space and query=="" then
      heading=(c.id=="TRACKS" and "TR " or k==3 and "IO " or k==2 and "FX " or "")..n
    end
    if not editingTracks and c.id=="TRACKS" and query=="" and size(heading)>space then heading="TR" end
    if toolName and not editingTracks and query=="" and space>=53 then
      focus.label(self,space>=100 and heading or title,labelX,262,space,23,space>=88 and 15 or 12,ink,0,true)
    else self:text(heading,labelX,270,space,ink) end
  end
  if last==0 and wide and k~=1 and not expanded then
    self:key(prevX,264,pw,18,"<","normal",nil,true)
    self:key(nextX,264,pw,18,">","normal",nil,true)
  end
  if last>0 then
    local carrying=self.cargo and self.cargo.kind
    local fxScroll=c.id=="CHAIN" and (carrying=="MOVE FX" or carrying=="FX RANGE" or carrying=="ADD FX")
    if fxScroll or k==1 and carrying=="SEND" then
      at=self:dragScroll(c.id,x,top,w-16,rows*rowH,at,last)
    end
    if self:hit(x,top,w,rows*rowH) and self.wheel~=0 and not self.scrollGrab and (not carrying or k==1 or fxScroll) then
      local stride=self.shift and rows or max(1,floor(abs(self.wheel)/120+.5))
      at=at+(self.wheel<0 and stride or -stride)
    end
    if c.pager then
      at=at+c:pager(self,at,last)*rows
    elseif expanded then
      at=at+focus.pages(self,x+w,at,last,rows,n)*rows
    else
      if self:key(prevX,264,pw,18,"<","normal","PREVIOUS ROWS")==1 then at=(page-2)*rows end
      if self:key(nextX,264,pw,18,">","normal","NEXT ROWS")==1 then at=page*rows end
    end
    at=clamp(at,0,last)
    -- This gutter is never part of a row, even at the last page.
    local bx,bh=x+w-15,rows*rowH-2
    local thumb=max(16,floor(bh*rows/n+.5))
    local travel=bh-thumb
    local y=top+floor(at*travel/last+.5)
    local hot=self:hit(bx-2,top,16,bh,"DRAG / CLICK TO JUMP")
    if hot and self.left then
      self.scrollGrab={col=k,dy=self.y>=y and self.y<y+thumb and self.y-y or thumb/2,start=self.y}
      drag_mode="rack"
    end
    local grab=self.scrollGrab and self.scrollGrab.col==k and self.scrollGrab
    if grab and (self.y~=grab.start or self.left and (self.y<y or self.y>=y+thumb)) then
      at=clamp(floor((self.y-top-grab.dy)*last/travel+.5),0,last)
      y=top+floor(at*travel/last+.5)
      grab.start=nil
    end
    focus.scroll(bx,top,11,bh,y,thumb,grab and PINK or hot and accent)
    for d=-2,2,2 do rect(bx+3,y+floor(thumb/2)+d,5,1,paper) end
  end
  offsets[k]=at

  c.at,c.finish=at,min(n,at+rows)-1
  c.right=x+w-(last>0 and 16 or 0)
  if wide and not expanded then
    c.range=n==0 and "0 / 0" or (at+1).."-"..min(n,at+rows).." / "..n
    c.cx=x+6
    c.room=w-22-max(79,px_w(c.range,1))
    if not (k==3 and c.files or k==1 and toolName and last>0) then px_r(c.range,x+w-9,293,1,dim) end
  end
  return true
end

function view:filter(field,value)
  if field=="query" and value==nil then return end
  local state=self.work:pageState(self.id)
  state[field],state.index=value,nil
  self.work.offsets[self.k],self.work.rackNext=0,nil
end

-- Cache original zero-based indices. Filtering never changes signal order.
function view:filtered(state,n,match)
  if not self.wide or not self.tr or n==0 or
     (not state.mode and not state.kind and state.query=="") then return n end
  local idx=state.index
  if not idx or idx.tr~=self.tr or idx.count~=n or idx.version~=self.work.index then
    idx={tr=self.tr,count=n,version=self.work.index}
    local needle=state.query:lower()
    for i=0,n-1 do
      local pass,label=match(i,needle)
      if pass and (needle=="" or (label or ""):lower():find(needle,1,true)) then idx[#idx+1]=i end
    end
    state.index=idx
  end
  return #idx,idx
end

function view:filterChip(name,field,bw,hint,all,keys,titles)
  local selected=self.work:pageState(self.id)[field]
  local action=self:chip(name,selected,bw,hint)
  if not action then return end
  local ok,value=true
  if action~=2 then ok,value=self.work:pick(all,keys,nil,selected,titles) end
  if ok then self:filter(field,value) end
  return true
end

function view:empty(text)
  self.work:text(text,self.x+4,self.top+floor(self.available/2)-4,self.w-8,self.dim,true)
end
function view:chip(name,selected,bw,hint)
  local cx=self.cx
  local action=self.work:key(cx,286,bw,19,selected or name,selected and "rose" or "light",hint.." / RIGHT RESET")
  if not selected then
    for u=0,2 do rect(cx+bw-9+u,294+u,5-2*u,1,self.dim) end
  end
  self.cx=cx+bw+4
  return action
end

function view:row(i,tip,active,group,targetTrack,folder)
  local x,right,rowH=self.x,self.right,self.rowH
  local y=self.top+(i-self.at)*rowH
  local dark,owner=night.on,self.work
  local hot=tip and not owner.scrollGrab and owner:hit(x+3,y,right-x-6,rowH,tip)
  if folder then
    rect(x+3,y,right-x-6,rowH-1,dark and (hot and C(78,69,74) or C(47,46,61)) or
         (hot and C(251,223,191) or C(252,241,228)))
  elseif active or hot and not (self.fxWide and self.id=="CHAIN") then
    rect(x+3,y,right-x-6,rowH-1,dark and night.key or PINK_LL,.7)
  elseif (i-self.at)%2==1 then rect(x+3,y,right-x-6,rowH-1,self.stripe) end
  if targetTrack and hot and owner.cargo and targetTrack~=owner.cargo.src then
    owner.dropRow=targetTrack
    local accent=self.accent
    rect(x+3,y,right-x-6,1,accent)
    rect(x+3,y+rowH-2,right-x-6,1,accent)
    rect(x+3,y,1,rowH-1,accent)
    rect(right-4,y,1,rowH-1,accent)
  end
  if group and group~=self.previous and i>self.at then rect(x+7,y-1,right-x-15,1,self.line) end
  self.previous=group
  return hot,y+floor((rowH-7)/2),y
end
function view:label(cy,index,label,color,value,indent)
  local x=self.x
  rect(x+7,cy-2,3,11,color)
  px(index,x+16,cy,1,self.dim)
  local pad=max(39,23+px_w(index,1))+(indent or 0)
  if self.wide then
    local y=cy-floor((self.rowH-7)/2)
    focus.label(self.work,label,x+pad,y,self.right-x-pad-73,self.rowH,14,self.ink)
    if value then focus.label(self.work,value,self.right-77,y,67,self.rowH,13,self.dim,1) end
  else
    self.work:text(label,x+pad,cy,self.right-x-pad-73,self.ink)
    if value then px_r(value,self.right-10,cy,1,self.k==2 and color or self.dim) end
  end
  return x+pad
end

-- The wide browser lives entirely below the deck. Narrow docks retain the
-- original chain and routing views without any hidden filter actions.
function work:rack(tr,now)
  if self.routingTick then self:routingTick(tr) end
  local width,height=fit.rackW,fit.rackH
  local over=self.y>=260
  if not self.down or drag_mode~="rack" then self.scrollGrab=nil end
  local gs=self.pageStates and self.pageStates.GLOBAL_SEARCH
  local gsr=nil
  if gs and gs.open then gsr=((r.GetPlayState()&4)~=0) and true or false end
  if not over and not self.scrollGrab and not self.sampleSplit and not self.cargo and not self.rackOver and self.rackGsRec==gsr and
     self.rackNext and now<self.rackNext and
     self.rackTrack==tr and self.rackProject==self.proj and self.rackDark==night.on and
     self.rackWidth==width and self.rackHeight==height then
    if self.point then self.point:rack(true) end
    return
  end
  if self.point then self.point:rack(false) end
  self.rackGsRec=gsr
  self.rackWidth,self.rackHeight,self.rackDark=width,height,night.on
  self.rackText,self.rackFontSize=nil,nil
  ui.keys={}
  self.rackOver,self.rackNext=over,now+.15
  local wide=width>=926 and height>=105
  focus.compactSpace=self.singlePage and 3 or COMPACT+5
  -- Enter the chain without scanning plug-ins or writing a container.
  if self.singlePage and wide and not (gs and gs.open) and not self.finderOpen then
    if self.fileOpen then self.sampleWide=true
    elseif not self:pageState("ROUTING_WIDE").open and not self:pageState("FX_BROWSER").open then
      ui.hit(self,"FX_BROWSER","open")
    end
  end
  local top=wide and 309 or 286
  local available=height-(top-260)-10
  local rows=max(1,min(48,floor(available/(wide and 21 or 23))))
  local rowH=min(32,floor(available/rows))
  local files=wide and self.fileOpen
  local expanded=files and self.sampleWide
  -- While a library plug-in is carried, the library column gives way to the
  -- target chain so the insertion gap can be chosen on real chain rows.
  local addDrag=wide and self.cargo and self.cargo.kind=="ADD FX" and self.cargo.moved
  local catalog=wide and not expanded and self.catalogOpen
  local fxState=self.pageStates.FX_BROWSER
  local fxWide=wide and not expanded and fxState and fxState.open
  local library=catalog and not addDrag
  local finder=wide and self.finderOpen
  local routeWide=wide and not expanded and not files and not finder and not fxWide and
    self:pageState("ROUTING_WIDE").open
  local dark=night.on
  local ink=night:ink(DEEP)
  local dim=dark and night.soft or PLUM
  local line=dark and night.edge or BORDER_LAV
  local paper=night.blue and C(16,34,62) or dark and C(31,34,52) or CREAM_L
  local stripe=night.blue and C(20,41,72) or dark and C(37,40,60) or CREAM
  local bg=dark and night.bg or CREAM_D
  local offsets=self.offsets
  if self.rackWide~=wide then
    if self.rackWide then self.wideOffsets=offsets;self.offsets={0,0,0}
    elseif wide and self.wideOffsets then self.offsets=self.wideOffsets;self.wideOffsets=nil end
    offsets=self.offsets
  end
  local changed=not expanded and self.rackTrack~=tr
  if changed then
    self.rackTrack=tr
    self.bookmarks.chain=0
    if not library then offsets[2]=0 end
    self.bookmarks.routing=0
    if not files then offsets[3]=0 end
  end
  self.rackProject,self.rackRows,self.rackWide,self.rackTop=self.proj,rows,wide,top
  local cols=(wide or width>=880 and not self.singlePage) and 3 or 2
  local edge=cols==3 and {10,floor(.30*width),floor(.68*width),width-4}
                         or {10,floor(.53*width),width-4}
  -- Only the visible sampler owns a splitter. Restore the shared viewport
  -- before another page (including FIND ALL) uses the same dock.
  local viewport=fit.parts[#fit.parts]
  if wide and self.singlePage then viewport[3],viewport[4]=width,height end
  self.sampleStack,self.sampleWrap,self.sampleMini=nil,nil,nil
  if expanded and not (gs and gs.open or finder or addDrag) then
    edge[3],width,height=focus.sampleLayout(self,viewport,width,height)
    edge[4]=width-4
  elseif fit.sideTabs and fxWide and not catalog and not finder and not (gs and gs.open) then
    width=max(480,fit.sideTabs[3])
    viewport[3]=width
    self.sampleSplit=nil
  else self.sampleSplit=nil end
  if wide and self.singlePage then
    stripe=dark and C(166,190,250,11) or C(125,97,195,12)
    focus.backdrop(260,fit.rackW,max(fit.rackH,viewport[4]))
  else rect(0,260,width,height,bg) end
  if fxWide then edge[2],edge[3]=catalog and focus.toolLeft() or 10,width-4 end
  if finder then edge[1],edge[2]=focus.toolLeft(),width-4 end
  if routeWide then edge[2],edge[3]=focus.toolLeft(),width-4 end
  local accents={dark and PINK or RASPBERRY,dark and MINT or INDIGO,dark and YELLOW or PLUM}
  local function column(k,id)
    local j=k-3+cols
    local c=setmetatable({
      work=self,k=k,now=now,title=ui.byId[id].title,tr=tr,wide=wide,expanded=expanded,library=library,files=files,
      x=edge[j],w=edge[j+1]-edge[j]-6,height=height,top=top,available=available,rows=rows,rowH=rowH,
      ink=ink,dim=dim,line=line,paper=paper,stripe=stripe,accent=accents[k],accents=accents,
      changed=changed,id=id,fxWide=fxWide,
    },view)
    ui.draw(self,id,c)
  end
  local current
  if gs and gs.open then
    -- FIND ALL temporarily owns the whole rack. Closing it restores the
    -- columns with their own filters and offsets untouched.
    if self.singlePage and viewport[7]/fit.ratio<800 then
      -- Use the actual available width in the portrait window. The next
      -- panel restores its own mapping at the start of the rack pass.
      width=max(410,floor(viewport[7]/fit.ratio+.5))
      height=min(height,max(105,floor(viewport[8]/fit.ratio+.5)))
      viewport[3],viewport[4]=width,height
    end
    local c=setmetatable({
      work=self,k=2,now=now,title="FIND ALL",tr=tr,wide=wide,expanded=false,library=false,files=false,
      x=10,w=width-20,height=height,top=314,available=height-64,rows=rows,rowH=rowH,
      ink=ink,dim=dim,line=line,paper=paper,stripe=stripe,accent=accents[2],accents=accents,
      changed=changed,id="GLOBAL_SEARCH",
    },view)
    ui.draw(self,"GLOBAL_SEARCH",c)
  elseif finder then
    current="TRACK FINDER"
    column(1,"TRACK_FINDER")
  elseif fxWide then
    current="FX RACK"
    -- A vertical drag on the grip must always stay a reorder, even at
    -- the far left. Only a name drag is a request to copy to a track.
    local copying=self.singlePage and not catalog and self.cargo and self.cargo.kind=="COPY FX" and self.cargo.moved
    if copying and fit.sideTabs then
      -- Leave the source side inert. A slight slip while opening an FX must
      -- never create a new instance where the pointer started.
      self.rackText={}
      focus.pane(8,260,width-16,height-8)
      local endX=clamp(floor(self.cargo.x)-22,140,width//2)
      focus.destinations(self,14,294,endX-20,height-46,"COPY FX TO TRACK",self.cargo.src)
      rect(endX,300,1,height-58,line,.6)
      -- The list covers the chain. Keep its source visible in the same
      -- inert area as the channel pair when dragging a route.
      local d=self.cargo
      focus.dropCancel(self,endX+4,294,width-endX-12,height-46,d.src,d.sourceLabel or d.label,"readout")
    else column(2,catalog and "FX_BROWSER" or "CHAIN") end
    if copying and not fit.sideTabs then
      local w=focus.toolLeft()
      -- Text is painted in a separate pass. Hide chain labels covered by
      -- the temporary track list, but keep the rest of the chain sortable.
      local labels=self.rackText or {}
      for i=#labels,1,-1 do
        if labels[i][2]<w-6 and labels[i][3]>=294 then table.remove(labels,i) end
      end
      rect(10,294,w-16,height-42,paper)
      focus.destinations(self,15,300,w-27,height-52,"COPY FX TO TRACK",self.cargo.src)
    end
  elseif addDrag then
    -- Expanded FX library keeps its destination list in the sidebar and draws
    -- the chain inside that page; compact library swaps its column for CHAIN.
    if cols==3 and not expanded then
      column(1,wide and (self.tool or ui.tools[1].id) or "TRACKS")
    end
    column(2,"CHAIN")
    column(3,files and "SAMPLES" or "ROUTING")
  elseif routeWide then
    current="ROUTING"
    column(2,"ROUTING_WIDE")
  else
    if cols==3 and not expanded then
      column(1,wide and (self.tool or ui.tools[1].id) or "TRACKS")
    end
    if not expanded then column(2,library and "LIBRARY" or "CHAIN") else current="SAMPLES" end
    column(3,files and "SAMPLES" or "ROUTING")
  end
  if current=="SAMPLES" then focus.sampleGrip(self,line) end
  if current and (fit.sideTabs or not (self.cargo and self.cargo.moved)) then
    toolNav(self,current)
  end
  -- Repaint after a gesture changes an index or a tab. Do not present an
  -- intermediate blank column or process the same mouse edge twice.
  if not self.activeRack and not self.rackNext and (self.left or self.right or self.wheel~=0) and self.y>=260 and self:same() then
    self.left,self.right,self.wheel=false,false,0
    self:rack(tr,now)
  end
end

-- Draw the current track's chain inside another rack page (expanded FX library
-- keeps its destination sidebar while a plug-in is dragged onto chain gaps).
function work:chainPane(x,w,top,available,rows,rowH,height,tr,wide,id)
  local dark=night.on
  local accents={dark and PINK or RASPBERRY,dark and MINT or INDIGO,dark and YELLOW or PLUM}
  local c=setmetatable({
    work=self,k=2,now=self.rackNext or 0,title=ui.byId.CHAIN.title,tr=tr,wide=wide,expanded=false,
    library=false,files=false,x=x,w=w,height=height,top=top,available=available,rows=rows,rowH=rowH,
    ink=night:ink(DEEP),dim=dark and night.soft or PLUM,line=dark and night.edge or BORDER_LAV,
    paper=night.blue and C(15,35,64) or dark and C(30,36,57) or CREAM_L,stripe=night.blue and C(21,45,77) or dark and C(35,43,66) or CREAM,
    accent=accents[1],accents=accents,changed=false,id=id or "CHAIN",
    header=function() return false end,
    dropList=self.singlePage or fit.sideTabs~=nil,
  },view)
  ui.draw(self,"CHAIN",c)
  return c
end
