-- Tabs never move when the active list is short, empty or being filtered.
-- The right side is reserved for the same search and paging controls on both pages.
local function trimmed(s) return (tostring(s):match("^%s*(.-)%s*$")) end
local function browserHeader(self,c)
  local k,x,w,library,files=c.k,c.x,c.w,c.library,c.files
  local fx=k==2
  local second=fx and library or not fx and files
  local left=ui.byId[fx and "CHAIN" or "ROUTING"].title
  local right=ui.byId[fx and "LIBRARY" or "SAMPLES"].title
  local a=fx and 73 or 64
  local b=fx and 85 or 64
  local tabX=x+6
  local function tab(tx,bw,name,on,tip)
    local action=self:key(tx,263,bw,20,name,on and "rose" or "normal",tip)
    if on then rect(tx+4,283,bw-8,1,night.on and PINK or RASPBERRY) end
    return action
  end
  local l=tab(tabX,a,left,not second,fx and "TRACK FX CHAIN" or "SENDS AND RECEIVES")
  local rtab=tab(tabX+a+3,b,right,second,fx and "INSTALLED FX / RIGHT REFRESH" or "BROWSE AND DRAG AUDIO")
  if l==1 and second or rtab==1 and not second or fx and rtab==2 then
    if fx then self:browseFX(rtab==2) else self:showSamples(not second) end
    return
  end
  local cursor=tabX+a+b+8
  if not fx and files then
    if focus.toggle(self,cursor,263,false) then return end
    cursor=cursor+30
  end
  if library and fx then
    if self:key(cursor,264,40,18,"INST",self.instruments and "gold" or "light","INSTRUMENTS ONLY")==1 then
      self.instruments=not self.instruments
      self:filterFX(self.fxQuery)
      return
    end
    cursor=cursor+44
    if focus.expandButton(self,cursor,263,false,"EXPAND FX LIBRARY") then
      ui.hit(self,"FX_BROWSER","open")
      return
    end
    cursor=cursor+30
  end
  if c.id=="ROUTING" then
    if focus.expandButton(self,cursor,263,false,"EXPAND ROUTING") then
      ui.hit(self,"ROUTING_WIDE","open")
      return
    end
    cursor=cursor+27
  end
  local target,samples
  if fx and library then target,q="fx",self.fxQuery or ""
  elseif not fx and files then target,q,samples="samples",self.fileQuery or "",true
  else target,q="col_"..tostring(c.id),c.query or "" end
  local editing=self:searchEditing(target)
  local edge=x+w-60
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
  rect(x+2,260,w-4,height-8,line)
  rect(x,262,w,height-12,line)
  rect(x+1,263,w-2,height-14,paper)
  rect(x+3,261,w-6,24,stripe)
  if not wide or k==1 and not expanded then rect(x+8,268,3,10,accent) end
  local edgeX=x+w-(last>0 and 59 or 3)
  local function tool(label,bw,hint,style)
    edgeX=edgeX-bw-3
    return self:key(edgeX,264,bw,18,label,style or "normal",hint)
  end
  if c.header then
    if c:header(self) then return end
  elseif expanded then
    if focus.header(self,x,w,height,ink,dim,line,paper,stripe) then return end
  elseif wide and k~=1 then
    browserHeader(self,c)
    if not self.rackNext and (self.left or self.right) and self.y<285 and self.x>=x and self.x<x+w then return end
  else
    local query=c.query or ""
    local labelX=x+16
    if wide then
      if last>0 and tool(page.."/"..pages,48,"GO TO PAGE")==1 then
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
      if c.id=="TRACKS" then
        if focus.expandButton(self,labelX,263,false,"EXPAND TRACK FINDER") then
          ui.hit(self,"TRACK_FINDER","open")
          return
        end
        labelX=labelX+30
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
    self:text(heading,labelX,270,space,ink)
  end
  if last==0 and wide and k~=1 and not expanded then
    self:key(x+w-56,264,24,18,"<","normal",nil,true)
    self:key(x+w-29,264,24,18,">","normal",nil,true)
  end
  if last>0 then
    if self:hit(x,top,w,rows*rowH) and self.wheel~=0 and not self.scrollGrab and (not self.cargo or k==1) then
      local stride=self.shift and rows or max(1,floor(abs(self.wheel)/120+.5))
      at=at+(self.wheel<0 and stride or -stride)
    end
    if c.pager then
      at=at+c:pager(self,at,last)*rows
    elseif expanded then
      at=at+focus.pages(self,x+w,at,last,rows,n)*rows
    else
      if self:key(x+w-56,264,24,18,"<","normal","PREVIOUS ROWS")==1 then at=(page-2)*rows end
      if self:key(x+w-29,264,24,18,">","normal","NEXT ROWS")==1 then at=page*rows end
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
    rect(bx,top,11,bh,dark and night.bg or CREAM_D)
    rect(bx+1,y,9,thumb,grab and PINK or hot and accent or (dark and C(116,128,174) or C(156,136,196)))
    for d=-2,2,2 do rect(bx+3,y+floor(thumb/2)+d,5,1,paper) end
  end
  offsets[k]=at

  c.at,c.finish=at,min(n,at+rows)-1
  c.right=x+w-(last>0 and 16 or 0)
  if wide and not expanded then
    c.range=n==0 and "0 / 0" or (at+1).."-"..min(n,at+rows).." / "..n
    c.cx=x+6
    c.room=w-22-max(79,px_w(c.range,1))
    if not (k==3 and c.files) then px_r(c.range,x+w-9,293,1,dim) end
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
  elseif hot or active then rect(x+3,y,right-x-6,rowH-1,dark and night.key or PINK_LL)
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
  self.work:text(label,x+pad,cy,self.right-x-pad-73,self.ink)
  if value then px_r(value,self.right-10,cy,1,self.k==2 and color or self.dim) end
  return x+pad
end

-- The wide browser lives entirely below the deck. Narrow docks retain the
-- original chain and routing views without any hidden filter actions.
function work:rack(tr,now)
  if self.routingTick then self:routingTick(tr) end
  local width,height=fit.rectW,fit.rackH
  local over=self.y>=260
  if not self.down or drag_mode~="rack" then self.scrollGrab=nil end
  local gs=self.pageStates and self.pageStates.GLOBAL_SEARCH
  local gsr=nil
  if gs and gs.open then gsr=((r.GetPlayState()&4)~=0) and true or false end
  if not over and not self.scrollGrab and not self.cargo and not self.rackOver and self.rackGsRec==gsr and
     self.rackNext and now<self.rackNext and
     self.rackTrack==tr and self.rackProject==self.proj and self.rackDark==night.on and
     self.rackWidth==width and self.rackHeight==height then return end
  self.rackGsRec=gsr
  self.rackWidth,self.rackHeight,self.rackDark=width,height,night.on
  self.rackText,self.rackFontSize=nil,nil
  ui.keys={}
  self.rackOver,self.rackNext=over,now+.15
  local wide=width>=926 and height>=105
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
  local fxWide=catalog and self:pageState("FX_BROWSER").open
  local library=catalog and not addDrag
  local finder=wide and self.finderOpen
  local routeWide=wide and not expanded and not files and not finder and not fxWide and
    self:pageState("ROUTING_WIDE").open
  local dark=night.on
  local ink=night:ink(DEEP)
  local dim=dark and night.soft or PLUM
  local line=dark and night.edge or BORDER_LAV
  local paper=dark and C(30,36,57) or CREAM_L
  local stripe=dark and C(35,43,66) or CREAM
  local bg=dark and night.bg or CREAM_D
  rect(0,260,width,height,bg)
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
  local cols=width>=880 and 3 or 2
  local edge=cols==3 and {10,floor(.30*width),floor(.68*width),width-4}
                         or {10,floor(.53*width),width-4}
  if expanded then edge[3]=clamp(floor(width*.265),258,390) end
  if fxWide then edge[2],edge[3]=clamp(floor(width*.265),250,370),width-4 end
  if finder then edge[1],edge[2]=clamp(floor(width*.265),250,370),width-4 end
  if routeWide then edge[2],edge[3]=clamp(floor(width*.265),250,370),width-4 end
  local accents={dark and PINK or RASPBERRY,dark and MINT or INDIGO,dark and YELLOW or PLUM}
  local function column(k,id)
    local j=k-3+cols
    local c=setmetatable({
      work=self,k=k,now=now,title=ui.byId[id].title,tr=tr,wide=wide,expanded=expanded,library=library,files=files,
      x=edge[j],w=edge[j+1]-edge[j]-6,height=height,top=top,available=available,rows=rows,rowH=rowH,
      ink=ink,dim=dim,line=line,paper=paper,stripe=stripe,accent=accents[k],accents=accents,
      changed=changed,id=id,
    },view)
    ui.draw(self,id,c)
  end
  if gs and gs.open then
    -- FIND ALL temporarily owns the whole rack. Closing it restores the
    -- columns with their own filters and offsets untouched.
    local c=setmetatable({
      work=self,k=2,now=now,title="FIND ALL",tr=tr,wide=wide,expanded=false,library=false,files=false,
      x=10,w=width-20,height=height,top=314,available=height-64,rows=rows,rowH=rowH,
      ink=ink,dim=dim,line=line,paper=paper,stripe=stripe,accent=accents[2],accents=accents,
      changed=changed,id="GLOBAL_SEARCH",
    },view)
    ui.draw(self,"GLOBAL_SEARCH",c)
  elseif finder then
    column(1,"TRACK_FINDER")
  elseif fxWide then
    column(2,"FX_BROWSER")
  elseif addDrag then
    -- Expanded FX library keeps its destination list in the sidebar and draws
    -- the chain inside that page; compact library swaps its column for CHAIN.
    if cols==3 and not expanded then
      column(1,wide and (self.tool or ui.tools[1].id) or "TRACKS")
    end
    column(2,"CHAIN")
    column(3,files and "SAMPLES" or "ROUTING")
  elseif routeWide then
    column(2,"ROUTING_WIDE")
  else
    if cols==3 and not expanded then
      column(1,wide and (self.tool or ui.tools[1].id) or "TRACKS")
    end
    if not expanded then column(2,library and "LIBRARY" or "CHAIN") end
    column(3,files and "SAMPLES" or "ROUTING")
  end
  -- Repaint after a gesture changes an index or a tab. Do not present an
  -- intermediate blank column or process the same mouse edge twice.
  if not self.rackNext and (self.left or self.right) and self.y>=260 and self:same() then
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
    paper=dark and C(30,36,57) or CREAM_L,stripe=dark and C(35,43,66) or CREAM,
    accent=accents[1],accents=accents,changed=false,id=id or "CHAIN",
    header=function() return false end,
  },view)
  ui.draw(self,"CHAIN",c)
  return c
end
