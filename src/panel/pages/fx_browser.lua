-- Expanded FX Library. Keep a separate filter and scroll position so restoring
-- the three columns also restores the exact compact list the user left.
local label=focus.label
local function button(self,x,y,w,h,name,tip,style,off,sz)
  if name=="+ ADD" or name=="APPLY" then
    if style=="mint" and not off then return focus.button(self,x,y,w,h,name,tip,style,off,15) end
    return focus.flat(self,x,y,w,h,name,tip,"ghost",false,off,15)
  end
  return focus.flat(self,x,y,w,h,name,tip,y>=295 and name~="..." and "tab" or "ghost",
    style=="rose" or style=="gold",off,sz or 14)
end
local primary,soft,accent=focus.primary,focus.soft,focus.accent
local ns="MarinePocketStage4"
local defaultSize=3
local function init()
  local size=clamp(floor(tonumber(r.GetExtState(ns,"fxTextSize")) or defaultSize),1,4)
  return {size=size,offsets={[2]=0},query="",mode="ALL"}
end

local function selectTarget(self)
  if self.lock then return self:notice("UNPIN TO SWITCH") end
  local tracks,titles={},{}
  for i=1,r.CountTracks(0) do
    local tr=r.GetTrack(0,i-1)
    tracks[i],titles[i]=tr,string.format("%02d   %s",i,self:trackLabel(tr))
  end
  if #tracks==0 then return self:notice("NO TRACKS") end
  local ok,tr=self:pick("保持当前轨道 / Keep current",tracks,nil,self:target(),titles)
  if ok and tr then self:chooseTrack(tr,false) end
end
local function hit(self,s,action,value,right)
  local at=0
  if action=="open" then
    self:stopSample()
    local seed=table.concat({self.fxQuery or "",self.format or "",self.maker or "",
      self.instruments and "1" or "0",self.starOnly and "1" or "0"},"\t")
    if s.seed~=seed then
      s.query,s.format,s.maker=self.fxQuery or "",self.format,self.maker
      s.kind,s.mode,s.group=self.instruments and "INST" or nil,self.starOnly and "FAV" or "ALL",nil
      s.seed=seed
    else at=s.offsets[2] end
    s.open=true
  elseif action=="close" then
    s.open,self.rackNext,self.dropAt=false,nil,nil
    return
  elseif action=="target" then return selectTarget(self)
  elseif action=="add" then
    return self:insertFromLibrary(value.track,value.item.label)
  elseif action=="drag" then
    s.selected=value.label
    return self:beginDrop("ADD FX",nil,value.label,value.name)
  elseif action=="star" then
    self:fxStar(value.label)
    at=s.offsets[2]
  elseif action=="group" then
    fxGroups.menu(self,s,value and value.label)
    if not value then s.view=nil end
    if value then at=s.offsets[2] end
  elseif action=="chains" then
    if s.view=="CHAINS" then s.view=nil else s.view="CHAINS" end
    s.selected,s.offsets[2]=nil,0
    at=0
  elseif action=="saveChain" then
    local tr=self:target()
    if not tr then return self:notice(self.lock and "PIN TRACK MISSING" or "SELECT A TRACK") end
    local idx=fxGroups.saveChain(self,tr)
    if idx then s.selected=fxGroups.chains(self)[idx] end
    return
  elseif action=="chainApply" then
    return fxGroups.applyChain(self,value)
  elseif action=="chainMenu" then
    return fxGroups.chainMenu(self,s,value)
  elseif action=="search" then
    local q=right and "" or self:ask("FIND FX","名称、类型、格式或厂商 / Search",s.query)
    if not q then return end
    s.query=q
  elseif action=="edit" then
    self:searchStart("fx_browser",s.query or "",{
      apply=function(v)
        s.query,s.results,s.selected=(tostring(v):match("^%s*(.-)%s*$")),nil,nil
        s.offsets[2],self.rackNext=0,nil
      end,
      move=function(dir)
        local list=s.results or {}
        local n=#list
        if n==0 then return end
        local at=0
        if s.selected then
          for i,v in ipairs(list) do if v.label==s.selected then at=i;break end end
        end
        local k=clamp(at+dir,1,n)
        s.selected=list[k].label
        local rows=max(1,s.visibleRows or self.rackRows or 1)
        s.offsets[2]=clamp(floor((k-1)/rows)*rows,0,max(0,n-rows))
        self.rackNext=nil
      end,
    })
    return
  elseif action=="clear" then
    s.query,s.format,s.maker,s.kind,s.group,s.mode,s.view="",nil,nil,nil,nil,"ALL",nil
  elseif action=="size" then
    s.size=right and defaultSize or clamp(s.size+value,1,#focus.sizes)
    r.SetExtState(ns,"fxTextSize",tostring(s.size),true)
    self.rackNext=nil
    return
  elseif action=="refresh" then
    self:browseFX(true)
    at=s.offsets[2]
  elseif action=="mode" then
    s.mode,s.group,s.view=value,nil,nil
  elseif action=="selectGroup" then
    s.mode,s.group,s.view="ALL",s.group~=value and value or nil,nil
  elseif action=="kind" then
    s.kind,s.view=value~=s.kind and value or nil,nil
  elseif action=="format" or action=="maker" then
    local counts=action=="format" and s.formats or s.makers
    local ok,key=true
    if not right then
      ok,key=self:pick(action=="format" and "全部格式 / All formats" or "全部厂商 / All makers",
        self:sortedCounts(counts),counts,s[action])
    end
    if not ok then return end
    s[action]=key
  elseif action=="types" then
    local names={"全部类型 / All types"}
    for _,rule in ipairs(fxGroups.rules) do names[#names+1]=rule[1] end
    local i=right and 1 or self:menu(names)
    if i==0 then return end
    s.kind=i>1 and names[i] or nil
  end
  s.results,s.selected,s.offsets[2],self.rackNext=nil,nil,at,nil
end
local function action(self,...)
  self.rackNext=nil
  ui.hit(self,"FX_BROWSER",...)
  return true
end

local function sidebar(self,s,c,carrying)
  local x,y,w,h=10,260,c.x-16,c.height-8
  focus.pane(x,y,w,h,true)
  if carrying then
    focus.destinations(self,x+5,y+34,w-10,h-38,"ADD FX TO TRACK")
    return
  end
  self.dropAt=nil
  for i,v in ipairs({"ALL","FAV","RECENT"}) do
    local a,b=cell(x+6,w-9,i,3)
    if button(self,a,296,b,25,v,i==3 and "LAST 24 ADDED FROM THE DECK" or "SHOW "..v,
       not s.group and s.mode==v and "rose" or "light")==1 then return action(self,"mode",v) end
  end
  local tall=h>=224
  local space=h-101
  local rows=clamp((space-(tall and 124 or 0))//30,0,2)
  local visible=min(#s.names,rows*2)
  local bw=tall and floor((w-9)*.58) or (w-104)
  local title=visible==0 and s.names[s.group]
  local k=button(self,x+6,326,bw,25,title and "" or "MY GROUPS  +","CHOOSE / NEW / RENAME / DELETE",title and "gold" or "normal")
  if title then label(self,title,x+11,326,bw-10,25,16,primary(),.5,true) end
  if k then return action(self,"group") end
  if tall then
    local ck=button(self,x+6+bw+3,326,w-9-bw-3,25,"CHAINS","SAVED FX CHAIN PRESETS",s.view=="CHAINS" and "gold" or "light")
    if ck then return action(self,"chains") end
  else
    k=button(self,x+w-94,326,88,25,s.kind or "TYPE","CATEGORY / RIGHT RESET",s.kind and "rose" or "light")
    if k then return action(self,"types",nil,k==2) end
  end
  -- Keep the first groups in creation order. Reserve the last shortcut for
  -- the active group when the user chooses a later one from the menu.
  local top=356
  for i=1,visible do
    local idx=(i==visible and (s.group or 0)>visible) and s.group or i
    local a,b=cell(x+6,w-9,(i-1)%2+1,2)
    local by=top+((i-1)//2)*30
    local active=s.group==idx
    local key=button(self,a,by,b,25,"",s.names[idx],active and "gold" or "light")
    label(self,s.names[idx],a+5,by,b-10,25,16,active and accent() or primary(),.5,true)
    if key then return action(self,"selectGroup",idx) end
  end
  if not tall then return end
  local used=((visible+1)//2)*30
  top,space=top+used,space-used
  local gap=space>=175 and 5 or 3
  local rowH=min(44,space//6)
  if space>=204 then
    focus.section(self,"CATEGORY",x+8,top,w-16)
    rowH=min(44,(space-22)//6)
    top=top+22
  end
  focus.bank(x+6,top,w-9,2,6,rowH)
  for i,rule in ipairs(fxGroups.rules) do
    local a,b=cell(x+6,w-9,(i-1)%2+1,2)
    local v=rule[1]
    local by=top+((i-1)//2)*rowH
    local n=s.counts[v] or 0
    local key=focus.flat(self,a,by,b,rowH-gap,v,v.."  /  "..n.." FX","tab",s.kind==v,false,14)
    if key then return action(self,"kind",v) end
  end
end

local pager=focus.rackPager
local function chainKey(self,x)
  if focus.backKey(self,x,"CHAIN") then return self:leaveLibrary() end
end
-- In a side dock the filter bank becomes a row. TYPE and MY GROUPS
-- still open the full menus, including groups beyond the first shortcuts.
local function sourceRow(self,c)
  local s,x,w=c.state,c.x+6,c.w-12
  if c.short then w=w-132 end
  local modes=c.short and w*45//100 or w//2
  local chains=c.short and 60 or 77
  for i,v in ipairs({"ALL","FAV","RECENT"}) do
    local a,b=cell(x,modes,i,3)
    if c.short then
      local unit=modes*27//100
      a,b=x+unit*(i-1),(i==3 and modes-2*unit or unit)-3
    end
    if button(self,a,295,b,25,v,"SHOW "..v,not s.view and not s.group and s.mode==v and "rose" or "light")==1 then
      return action(self,"mode",v)
    end
  end
  local name=s.group and s.names[s.group]
  local x2=x+modes
  local gw=w-modes-chains-3
  if button(self,x2,295,gw,25,name and "" or "MY GROUPS  +","CHOOSE / NEW / RENAME / DELETE",name and "rose" or "light")==1 then
    return action(self,"group")
  end
  if name then label(self,name,x2+4,295,gw-8,25,15,primary(),.5,true) end
  if button(self,x2+gw+3,295,chains,25,"CHAINS","SAVED FX CHAIN PRESETS",s.view and "rose" or "light")==1 then
    return action(self,"chains")
  end
end

local function header(c,self)
  local s,side=c.state,c.portrait
  local x,w=c.x,c.w
  rect(x+2,262,w-4,c.top-264,c.stripe)
  focus.marquee(x+2,w-4)
  if chainKey(self,x) or side and sourceRow(self,c) then return true end
  local inset=side and floor(focus.toolLeft()*(w+16)/fit.rackW) or 95
  local pages=#s.results>c.rows
  local search=w-(side and (pages and 76 or 8) or 294)-inset-focus.compactSpace
  if c.short then search=search-74 end
  local k=focus.searchField(self,"fx_browser",s.query,"Find plug-ins...",x+inset,search,"SEARCH / SHIFT: DIALOG")
  if k then
    if k==2 or self.shift then return action(self,"search",nil,k==2) end
    return action(self,"edit")
  end
  local u=side and x+w-151 or x+inset+search+5
  local y=side and 325 or 265
  local reset,refresh=62,77
  if c.short then
    u,y,reset,refresh=x+w-129,295,53,66
    rect(u-6,y+4,1,17,c.line)
  end
  local clean=s.query=="" and s.mode=="ALL" and not (s.format or s.maker or s.kind or s.group or s.selected)
    and s.offsets[2]==0
  if button(self,u,y,reset,25,"RESET","CLEAR ALL FILTERS",nil,clean)==1 then return action(self,"clear") end
  if button(self,u+reset+4,y,refresh,25,"REFRESH","RELOAD REAPER FX INDEX","normal")==1 then return action(self,"refresh") end
  local sizeX=c.short and x+inset+search+3 or side and x+w-186 or u+148
  for i=-1,1,2 do
    local key=button(self,sizeX+(i<0 and 0 or 37),side and not c.short and 355 or 265,33,25,i<0 and "A-" or "A+","FONT SIZE / RIGHT RESET","light")
    if key then return action(self,"size",i,key==2) end
  end
  u,y=x+6,side and 325 or 295
  for _,field in ipairs({"format","maker"}) do
    local bw=field=="format" and 88 or (side and min(186,w-354) or min(194,floor(w*.208)))
    if c.short then bw=field=="format" and 66 or clamp(w//5-19,65,128) end
    local val=s[field]
    local key=focus.flat(self,u,y,bw,25,val and "" or field:upper(),"FILTER / RIGHT RESET","tab",val,false,14,"pick")
    if val then label(self,val,u+6,y,bw-25,25,15,primary(),.5,true) end
    if key then return action(self,field,nil,key==2) end
    u=u+bw+5
  end
  if side then
    local bw=c.short and clamp(w//7,58,88) or x+w-156-u
    local k=focus.flat(self,u,y,bw,25,s.kind or "TYPE","CATEGORY / RIGHT RESET","tab",s.kind,false,14,"pick")
    if k then return action(self,"types",nil,k==2) end
    if c.short then u=u+bw+5 else u,y=x+6,355 end
  end
  local targetW=c.short and x+w-u-95 or side and w-199 or x+w-u-max(136,w//6)
  local tr=c.tr
  local title=tr and (string.format(c.short and "%02d " or "%02d   ",get_tr_num(tr,"IP_TRACKNUMBER",0))..self:trackLabel(tr)) or "Choose a track..."
  local key=fxGroups.targetField(self,tr,u,y,targetW,25,title,c.short and 14 or 16,not c.short and "TO",true)
  if key then return action(self,"target") end
end

-- Saved whole-chain presets share the expanded browser list. The header keeps
-- SAVE TARGET and the pager; rows open the preview/confirm flow before writing.
local function presetHeader(c,self)
  local names=fxGroups.chains(self)
  local x,w=c.x,c.w
  rect(x+2,262,w-4,62,c.stripe)
  focus.marquee(x+2,w-4)
  if chainKey(self,x) or c.portrait and sourceRow(self,c) then return true end
  local inset=c.portrait and floor(focus.toolLeft()*(w+16)/fit.rackW) or 96
  label(self,(c.portrait and "PRESETS  /  " or "FX CHAIN PRESETS  /  ")..#names,x+inset,265,w-180-inset-focus.compactSpace,25,17,primary(),0,true)
  if button(self,x+w-171-focus.compactSpace,265,96,25,"SAVE TARGET","SAVE TARGET TRACK CHAIN AS PRESET","normal")==1 then
    return action(self,"saveChain")
  end
end

local function drawChains(self,s,c)
  local names,items=fxGroups.chains(self)
  local sz=focus.sizes[s.size]
  c.top,c.available=326,c.height-76
  c.rows=clamp(c.available//(sz+13),1,60)
  c.rowH=min(43,c.available//c.rows)
  c.state,c.header,c.pager,c.expanded,c.offsets=s,presetHeader,pager,true,s.offsets
  local n=#names
  if not c:begin(n) then return end
  local x,w=c.x,c.w
  if n==0 then
    if c.portrait then
      local cy=c.top+c.available//2
      label(self,"No saved chains",x+8,cy-23,w-16,23,17,primary(),.5,true)
      label(self,"Use SAVE TARGET to save this chain",x+8,cy+1,w-16,21,15,soft(),.5)
    else
      label(self,"No saved chains. Use SAVE in FX CHAIN or SAVE TARGET here.",x+8,c.top,w-16,c.available,17,soft(),.5)
    end
    return
  end
  local rh=c.rowH
  local targets=self:fxTargets()
  local blocked=(r.GetPlayState()&4)~=0 and "RECORDING" or
    #targets==0 and (self.lock and "PIN TRACK MISSING" or "SELECT A TRACK")
  for i=c.at,c.finish do
    local idx=i+1
    local name=names[idx]
    local list=items[idx] or {}
    local active=s.selected==name
    local y=c.top+(i-c.at)*rh
    local cy=y+rh//2
    local edge=c.right-7
    local hot=not self.cargo and not self.scrollGrab and self:hit(x+4,y,edge-x-4,rh,blocked or "PREVIEW / APPLY CHAIN")
    if (i-c.at)%2==0 then rect(x+3,y,edge-x,rh-1,c.stripe) end
    focus.rowTint(x+3,y,edge-x,rh-1,active,hot and not blocked)
    label(self,string.format("%02d",idx),x+8,y,24,rh,14,soft(),0,true,"lcd")
    label(self,name,x+32,y,edge-x-32-150,rh,sz,primary(),0,active)
    label(self,string.format("%d FX",#list),edge-150,y,40,rh,max(14,sz-3),soft(),1)
    local bh=min(rh-5,26)
    if button(self,edge-100,cy-bh//2,30,bh,"...","APPLY / RENAME / DELETE","light")==1 then
      return action(self,"chainMenu",idx)
    end
    if button(self,edge-65,cy-bh//2,65,bh,"APPLY","PREVIEW AND APPLY TO TARGET TRACKS",hot and "mint" or "normal",blocked)==1 then
      return action(self,"chainApply",idx)
    end
    if hot and self.x<edge-100 and self.left then
      if blocked then self:notice(blocked);return true end
      return action(self,"chainApply",idx)
    end
  end
end

local function draw(self,s,c)
  self.rackText={}
  local sz=focus.sizes[s.size]
  self.rackFontSize=sz
  fxGroups.results(self,s)
  focus.listViewport(c)
  if fxGroups.targetChanged(self,s,c) then return end
  local d=self.cargo
  local carrying=d and d.kind=="ADD FX" and d.moved
  if c.portrait and carrying then
    local split=(c.w+16)*2//5
    c.x,c.w=split,c.w+8-split
  end
  if (not c.portrait or carrying) and sidebar(self,s,c,carrying) then return end
  if s.view=="CHAINS" then return drawChains(self,s,c) end
  -- Carrying a plug-in from the expanded library: the sidebar lists destination
  -- tracks (append on drop) while this area shows the target chain so a drop
  -- between rows inserts at an explicit real position.
  if carrying then
    -- Hovering an append destination must not silently replace the
    -- chain just as the pointer crosses back to an insertion gap.
    local tr=self:target()
    if tr then
      -- Align the two lists while carrying. The banner owns the top row.
      local simple=self.singlePage or c.portrait
      local top=simple and 294 or 309
      local available=c.height-(top-260)-(simple and 12 or 10)
      local rows=max(1,min(48,available//(simple and 26 or 21)))
      local rowH=min(simple and 34 or 32,floor(available/rows))
      self:chainPane(c.x,c.w,top,available,rows,rowH,c.height,tr,true,"CHAIN")
    end
    return
  end
  -- Short windows use three tool rows, with the target and count beside
  -- the filters. Taller windows give the maker its own line under the name.
  c.short=c.portrait and c.height<320
  local stacked=c.portrait and not c.short and c.w<615
  c.top=c.short and 354 or c.portrait and 385 or 326
  c.available=c.height-(c.top-260)-10
  c.rows=clamp(c.available//(sz+(c.short and 9 or stacked and 18 or 13)),1,60)
  c.rowH=min(stacked and 50 or 43,c.available//c.rows)
  if s.selected and s.visibleRows and c.rows<s.visibleRows then
    local at=s.offsets[2]
    for i=at+1,min(#s.results,at+s.visibleRows) do
      if s.results[i].label==s.selected then s.offsets[2]=max(at,i-c.rows);break end
    end
  end
  s.visibleRows=c.rows
  c.state,c.header,c.pager,c.expanded,c.offsets=s,header,pager,true,s.offsets
  local n=#s.results
  if not c:begin(n) then return end
  local x,w=c.x,c.w
  if n==0 then
    local title,hint="No matching plug-ins","Clear the search or choose RESET"
    if s.mode=="RECENT" and #s.recent==0 then
      title,hint="No recent plug-ins","Add a plug-in from ALL to see it here"
    elseif s.mode=="FAV" and #self.fxStars==0 then
      title,hint="No favorites yet","Choose ALL and star a plug-in"
    elseif s.emptyGroup then
      title,hint="Empty group","In ALL, use ... beside a plug-in to add it"
    end
    local cy=c.top+c.available//2
    if c.available>=52 then
      label(self,title,x+8,cy-24,w-16,23,17,primary(),.5,true)
      label(self,hint,x+8,cy+1,w-16,21,15,soft(),.5)
    else label(self,hint,x+8,c.top,w-16,c.available,15,soft(),.5) end
    return
  end
  local span=focus.listCount(c.at,c.rows,n,"FX")
  if c.short then span=span:gsub(" / ","/") end
  local countW=c.short and 85 or 104
  label(self,span,x+w-countW-9,c.short and 325 or c.portrait and 355 or 295,countW,25,15,soft(),1,true,"lcd")
  local rh=c.rowH
  local blocked=not c.tr or (r.GetPlayState()&4)~=0
  local edge=c.right-7
  local addW,menuW=c.portrait and 74 or 65,c.portrait and 38 or 30
  local menuX=edge-addW-menuW-5
  local nameWidth=menuX-x-47
  if c.short and nameWidth<305 and not s.variants then s.variants=fxGroups.variants(self,self.catalog) end
  for i=c.at,c.finish do
    local item=s.results[i+1]
    local active=s.selected==item.label
    local y=c.top+(i-c.at)*rh
    local cy=y+rh//2
    local hot=not self.cargo and not self.scrollGrab and self:hit(x+4,y,edge-x-4,rh)
    if hot then self.hover="DRAG TO INSERT / RIGHT TO STAR / "..item.label end
    if active or hot then
      focus.rowTint(x+3,y,edge-x,rh-1,active,hot)
    elseif (i-c.at)%2==0 then rect(x+3,y,edge-x,rh-1,c.stripe) end
    local star=s.starred[item.label] or false
    local starHot=hot and self:hit(x+5,y,27,rh,"STAR / UNSTAR")
    local color=starHot and accent() or star and (night.on and YELLOW or C(185,109,28)) or soft()
    for _,run in ipairs(starRuns[star]) do rect(x+7+run[1],cy-5+run[2],run[3],1,color) end
    fxGroups.row(self,item,x+35,y,nameWidth,rh,sz,primary(),active,stacked,w>=810 and item.kind,c.short,s.variants)
    local bh=min(rh-4,30)
    if button(self,menuX,cy-bh//2,menuW,bh,"...","ADD TO / REMOVE FROM GROUP","light")==1 then
      return action(self,"group",item)
    end
    -- Keyboard focus belongs to the name. Only raise the actual add key
    -- under the pointer, never the neighbouring menu or favourite star.
    local addHot=hot and self:hit(edge-addW,cy-bh//2,addW,bh)
    if addHot and blocked then self.hover=c.tr and "RECORDING" or "SELECT A TRACK" end
    if button(self,edge-addW,cy-bh//2,addW,bh,"+ ADD","ADD TO TARGET TRACK",addHot and "mint" or "normal",blocked,15)==1 then
      return action(self,"add",{track=c.tr,item=item})
    end
    if hot and self.x<menuX then
      if self.right or starHot and self.left then return action(self,"star",item) end
      if self.left then action(self,"drag",item) end
    end
  end
end

ui.register{id="FX_BROWSER",title="FX LIBRARY",slot="embedded",state=init,draw=draw,hit=hit}
