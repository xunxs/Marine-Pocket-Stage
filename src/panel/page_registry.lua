-- Shared only inside the assembled action. Definitions live for the action's
-- lifetime. Mutable state is created lazily and discarded on project change.
local ui={byId={},tabs={},tools={},keys={}}
local function ordered(a,b)
  local x,y=a.order or 100,b.order or 100
  return x==y and a.id<b.id or x<y
end
function ui.register(p)
  assert(type(p)=="table","Expected page definition")
  assert(type(p.id)=="string" and p.id:match("^[A-Z][A-Z0-9_]*$"),"Invalid page id")
  assert(not ui.byId[p.id],"Duplicate page: "..p.id)
  assert(type(p.title)=="string" and p.title~="" and type(p.draw)=="function","Invalid page: "..p.id)
  assert(p.order==nil or type(p.order)=="number","Invalid page order: "..p.id)
  p.slot=p.slot or "deck"
  assert(p.slot=="deck" or p.slot=="tools" or p.slot=="embedded","Invalid page slot: "..p.id)
  for _,field in ipairs({"state","hit","key"}) do
    assert(p[field]==nil or type(p[field])=="function",p.id.."."..field.." must be a function")
  end
  ui.byId[p.id]=p
  if p.slot~="embedded" then
    local tabs=p.slot=="tools" and ui.tools or ui.tabs
    tabs[#tabs+1]=p
    table.sort(tabs,ordered)
  end
end

function work:resetPages()
  self.pageStates={}
  self.parkedRack=nil
  self.tool,self.toolOffsets=nil,{}
  ui.keys={}
end
function work:pageState(id)
  local states=self.pageStates
  if not states[id] then
    local p=assert(ui.byId[id],"Unknown page: "..id)
    local value={}
    if p.state then value=p.state(self) end
    assert(type(value)=="table",id..".state must return a table")
    states[id]=value
  end
  return states[id]
end
function ui.draw(self,id,ctx)
  local p=assert(ui.byId[id],"Unknown page: "..id)
  if p.slot~="deck" and p.key then
    ui.keys[#ui.keys+1]={page=p,x=ctx.keyX or ctx.x,w=ctx.keyW or ctx.w}
  end
  return p.draw(self,self:pageState(id),ctx)
end
-- Logical gestures are dispatched only by the control that was hit.
-- An immediate-mode page never needs a second pass over its rectangles.
function ui.hit(self,id,...)
  local p=assert(ui.byId[id],"Unknown page: "..id)
  if p.hit then return p.hit(self,self:pageState(id),...) end
end
function work:pageKey(ch,x,y)
  if not ch or ch<=0 then return false end
  -- An expanded sampler owns navigation across the whole panel. Consume
  -- even at an empty result or a list boundary so we never step a track.
  if (ch==30064 or ch==1685026670) and self.fileOpen and not self.finderOpen and
     (self.singlePage or self.sampleWide) and fit.rackW>=926 and fit.rackH>=105 then
    self:stepSampleDir(ch==30064 and -1 or 1)
    return true
  end
  if fit.rackH>0 and self.rackWidth==fit.rackW and self.rackHeight==fit.rackH then
    -- Children (e.g. Basket) get first refusal, then their parent page.
    for i=#ui.keys,1,-1 do
      local entry=ui.keys[i]
      local p=entry.page
      local over=y>=260 and y<260+fit.rackH and x>=entry.x and x<entry.x+entry.w
      -- A full-page chain owns its selection regardless of pointer position.
      -- Compact columns stay pointer-scoped. Hidden pages have no entry.
      if (over or p.id=="CHAIN" and self.pageStates.CHAIN.full) and
         p.key(self,self:pageState(p.id),ch,x,y) then return true end
    end
  end
  if fit.focused or fit.noMeter then return false end
  local p=ui.byId[self.page]
  return p and p.key and p.key(self,self:pageState(p.id),ch,x,y) or false
end
work:resetPages()

function work:paint(st,tr,master,muted)
  local x,w=229,fit.meter-21
  local tabs=ui.tabs
  local n=min(6,#tabs)
  -- Reserve the last tab for overflow only when more than six exist.
  for j=1,n do
    local bx,bw=cell(x,w+3,j,n)
    local by,bh=172,18
    if fit.classicPortrait then
      by,bh=168,22
      local edges=fit.lcdTabs
      if n==6 then bx,bw=edges[j],edges[j+1]-edges[j]-3 end
    end
    local more=j==n and #tabs>n
    local p=tabs[j]
    if more then
      for i=n,#tabs do if tabs[i].id==self.page then p=tabs[i];break end end
    end
    local active=self.page==p.id
    local title=more and not active and "MORE" or p.title
    if fit.portrait then fit.portrait.caps[j]={s=title,id=p.id} end
    local k=self:key(bx,by,bw,bh,title,active and "rose" or "tab",more and "MORE PAGES" or p.hint)
    if p.id=="VU" and (clipL or clipR) then
      if fit.classicPortrait then rect(bx+3,by+1,bw-6,2,CORAL)
      else rect(bx+bw-8,175,4,4,CORAL) end
    end
    if k==1 then
      if more then
        local options={}
        for i=n,#tabs do options[#options+1]=tabs[i].title end
        local choice=self:menu(options)
        if choice and choice>0 and options[choice] then self.page=tabs[n+choice-1].id end
      else self.page=p.id end
    end
  end
  if self.scope.open and self.page~="VU" then self.scope:close() end
  glass:readout(x-3,191,w+6,57,self.page=="VU")
  ui.draw(self,self.page,{x=x,w=w,st=st,tr=tr,master=master,muted=muted})
end
