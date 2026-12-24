local R=work.fxRack
local fmt=string.format
local function enc(v) return (tostring(v):gsub("[%%|;]",function(c) return fmt("%%%02x",c:byte()) end):gsub("[\r\n]"," ")) end
local function pack(...)
  local a={...}
  for i,v in ipairs(a) do a[i]=enc(v) end
  return table.concat(a,"|")
end
local function entries(line)
  local a={}
  for part in (line.."|"):gmatch("(.-)|") do a[#a+1]=part:gsub("%%(%x%x)",function(h) return string.char(tonumber(h,16)) end) end
  return a
end
local function idMap(s)
  local root=R.at(s,s.root)
  local ids,num={},{}
  for _,n in ipairs(s.order) do
    if R.inside(n,root) then ids[#ids+1]=n.id;num[n.id]=#ids end
  end
  return ids,num
end
function R.encode(s,portable)
  local ids,numbers=idMap(s)
  local rows={"M1"}
  local function bind(index,b)
    if not numbers[b.id] then return end
    rows[#rows+1]=pack("B",index,portable and numbers[b.id] or b.id,b.key,b.name,b.lo,b.hi,b.fx,b.curve or "linear",b.role or "")
  end
  for _,id in ipairs(ids) do
    local ref=portable and numbers[id] or id
    local note=s.notes[id]
    if note then rows[#rows+1]=pack("N",ref,note.layout,note.design) end
    if s.roles[id] then rows[#rows+1]=pack("R",ref,s.roles[id]) end
    for _,b in ipairs(s.pins[id] or {}) do bind(0,b) end
  end
  for j,m in ipairs(s.macros) do
    rows[#rows+1]=pack("M",j,m.name,m.val,m.link and 1 or 0)
    for _,b in ipairs(m.targets) do bind(j,b) end
  end
  return table.concat(rows,";")
end
function R.decode(s,data,portable)
  local ids=idMap(s)
  s.pins,s.macros,s.roles,s.notes={},{},{},{}
  for j=1,8 do s.macros[j]={name="Macro "..j,val=0,targets={}} end
  for row in data:gmatch("[^;]+") do
    local a=entries(row)
    local j=tonumber(a[2])
    local m=s.macros[j]
    if a[1]=="N" or a[1]=="R" then
      local id=portable and ids[j] or a[2]
      local n=s.nodes[id]
      if n and R.inside(n,s.nodes[s.root]) then
        if a[1]=="N" and n.kind=="rack" then s.notes[id]={layout=a[3] or "",design=a[4] or ""}
        elseif a[1]=="R" and n.kind=="chain" then s.roles[id]=a[3] end
      end
    elseif a[1]=="M" and m and tonumber(a[4]) then
      m.name,m.val,m.link=a[3],clamp(tonumber(a[4]),0,1),a[5]=="1"
    elseif a[1]=="B" and (j==0 or m) and a[8] and tonumber(a[6]) and tonumber(a[7]) then
      local id=portable and ids[tonumber(a[3])] or a[3]
      local b={id=id,key=a[4],name=a[5],lo=tonumber(a[6]),hi=tonumber(a[7]),fx=a[8],curve=a[9] or "linear",role=a[10] or ""}
      if m then m.targets[#m.targets+1]=b
      else s.pins[id]=s.pins[id] or {};table.insert(s.pins[id],b) end
    end
  end
end
local function ext(s)
  return "P_EXT:MARINE_FXRACK_"..s.root:gsub("[{}%-]","")
end
function R.load(s)
  local _,data=r.GetSetMediaTrackInfo_String(s.tr,ext(s),"",false)
  if s.saved~=data or not s.pins then
    R.decode(s,data or "")
    s.saved=data
  end
end
function R.persist(s)
  if not R.valid(s) or not s.root then return end
  s.saved=R.encode(s)
  r.GetSetMediaTrackInfo_String(s.tr,ext(s),s.saved,true)
  r.MarkProjectDirty(0)
end
function R.binding(s,n,k)
  if R.live(s,n) then return work.readModel.fxBinding(s.tr,n,k) end
end
function R.resolve(s,b)
  local n=s.nodes[b.id]
  if not n or not R.inside(n,s.nodes[s.root]) or not R.live(s,n) or n.ident~=b.fx or r.TrackFX_GetOffline(s.tr,n.idx) then return end
  local k=r.TrackFX_GetParamFromIdent(s.tr,n.idx,b.key)
  if k<0 then return end
  local _,name=r.TrackFX_GetParamName(s.tr,n.idx,k,"")
  if name==b.name then return n,k end
end
function R.getValue(s,b)
  local n,k=R.resolve(s,b)
  if not n then return nil,"Missing" end
  local v=r.TrackFX_GetParamNormalized(s.tr,n.idx,k)
  local _,str=r.TrackFX_GetFormattedParamValue(s.tr,n.idx,k,"")
  if not str or str=="" then str=fmt("%.1f%%",100*v) end
  return v,str
end
local function same(a,b) return a.id==b.id and a.key==b.key end
function R.pin(s,b)
  local list=s.pins[b.id] or {}
  for j,v in ipairs(list) do if same(v,b) then table.remove(list,j);break end end
  table.insert(list,1,b)
  s.pins[b.id]=list
  s.scroll["pins"..b.id]=0
  R.persist(s)
  R.note(s,b.name.." pinned")
end
function R.mapParam(s,b,i,lo,hi)
  local m=s.macros[i]
  if m.link or R.owner(s,b) then return R.note(s,"Unlink native macro first") end
  local n,k=R.resolve(s,b)
  if not n then return R.note(s,"Missing target") end
  if not lo then
    local v=r.TrackFX_GetParamNormalized(s.tr,n.idx,k)
    local range=work:ask("MACRO "..i,"Start / end (%)  e.g. 80 20",fmt("%.3g 100",v*100))
    if not range then return end
    local a,h=range:match("^%s*([%d%.]+)%s*[, /]+%s*([%d%.]+)%s*$")
    if not tonumber(a) or not tonumber(h) or tonumber(a)>100 or tonumber(h)>100 then
      return R.note(s,"Use two numbers 0 - 100")
    end
    lo,hi=tonumber(a)/100,tonumber(h)/100
  end
  local index,prev=#m.targets+1,b
  for j,t in ipairs(m.targets) do if same(t,b) then index,prev=j,t;break end end
  m.targets[index]={id=b.id,key=b.key,name=b.name,fx=b.fx,lo=lo,hi=hi,curve=prev.curve,role=prev.role}
  R.persist(s);R.note(s,"Mapped to "..m.name)
end
function R.editParam(s,b)
  local titles={"固定到顶部 / Pin first","取消固定 / Unpin"}
  for i,m in ipairs(s.macros) do titles[#titles+1]="映射 / Map to "..i.."   "..m.name end
  local k=work:menu(titles)
  if k==1 then R.pin(s,b)
  elseif k==2 then
    local list=s.pins[b.id] or {}
    for j,p in ipairs(list) do if same(p,b) then table.remove(list,j);break end end
    R.persist(s)
  elseif k>2 then R.mapParam(s,b,k-2) end
end
local function touched(s)
  local ok,t,item,_,idx,k=r.GetTouchedOrFocusedFX(0)
  if not ok or item~=-1 or t<0 or r.GetTrack(0,t)~=s.tr or idx<0 then return end
  local n=s.nodes[r.TrackFX_GetFXGUID(s.tr,idx)]
  if not n or n.id~=s.sel or n.idx~=idx then return end
  return R.binding(s,n,k)
end
function R.arm(s)
  if s.learn then s.learn=nil;return end
  local b=touched(s)
  s.learn={id=s.sel,prev=b,value=b and R.getValue(s,b)}
  R.note(s,"Move a control in the plug-in")
end
function R.listen(s)
  if not s.learn then return end
  if s.learn.id~=s.sel then s.learn=nil;return end
  local b=touched(s)
  if b and (not s.learn.prev or not same(b,s.learn.prev) or R.getValue(s,b)~=s.learn.value) then
    s.learn=nil
    R.pin(s,b)
  end
end
function R.editor(s,n)
  if not R.live(s,n) then return end
  if r.TrackFX_GetOffline(s.tr,n.idx) then return R.note(s,"FX offline") end
  r.TrackFX_Show(s.tr,n.idx,3)
end
function R.endDrag(s)
  local d=s and s.drag
  if not d then return end
  s.drag=nil
  if d.edits then
    if R.valid(s) then
      for _,e in pairs(d.edits) do
        if R.live(s,e.n) then r.TrackFX_EndParamEdit(s.tr,e.n.idx,e.k) end
      end
      -- Capture the release as its own native undo point. OnStateChangeEx2
      -- alone can coalesce this edit with the next Container operation.
      -- Never leave an undo block open across deferred frames.
      if next(d.edits) then
        r.Undo_BeginBlock2(0)
        if d.macro then R.persist(s) end
        r.Undo_EndBlock2(0,"MARINE Rack / "..d.label,-1)
      end
    end
  end
end
function R.apply(s,d,v)
  if not R.valid(s) or r.GetPlayState()&4~=0 then return end
  v=clamp(v,0,1)
  local changes={}
  local function schedule(b,x)
    local n,k=R.resolve(s,b)
    if not n then return false end
    changes[#changes+1]={n=n,k=k,value=x}
    return true
  end
  if d.macro then
    local m=s.macros[d.macro]
    if m.link then
      local control=R.sourcePin(s,d.macro)
      if not control or not pcall(R.checkLinks,s) or not schedule(control,v) then
        return R.note(s,"Native link changed")
      end
    else
    for _,b in ipairs(m.targets) do
      local x=b.curve=="slow" and v*v or b.curve=="fast" and v*(2-v)
        or b.curve=="smooth" and v*v*(3-2*v) or v
      if not schedule(b,b.lo+(b.hi-b.lo)*x) then return R.note(s,"Missing target / check mapping") end
    end
    end
    m.val=v
  elseif R.owner(s,d.bind) then return R.note(s,"Use the linked macro")
  elseif not schedule(d.bind,v) then return R.note(s,"Missing target") end
  d.edits=d.edits or {}
  for _,e in ipairs(changes) do
    if r.TrackFX_SetParamNormalized(s.tr,e.n.idx,e.k,e.value) then
      d.edits[e.n.id.."/"..e.k]=e
    end
  end
end
function R.switch(s,lane,k)
  R.change(s,k==2 and "Mute" or "Solo",function()
    local l=R.at(s,lane.id)
    local i=l.trim.idx
    local on=r.TrackFX_GetParam(s.tr,i,k)>.5
    R.beginWrite(s)
    assert(r.TrackFX_SetParam(s.tr,i,k,on and 0 or 1))
    if k==3 then R.gates(s,l.parent.id) end
  end)
end
function R.bypass(s,n)
  if R.live(s,n) and r.GetPlayState()&4==0 then
    r.Undo_BeginBlock2(0)
    work.writeModel.fxEnabled(s.tr,n.idx,not r.TrackFX_GetEnabled(s.tr,n.idx))
    r.Undo_EndBlock2(0,"MARINE Rack / Bypass",2)
  end
end
function R.close(s)
  R.unlisten(s)
  R.endDrag(s);work.activeRack=nil;work.rackNext=nil;work.rackText=nil
  work:searchStop()
end

-- Leaving the FX tab, resizing or visiting Find All suspends only the view.
-- Never leave a monitor, learn arm or parameter gesture running off-screen.
function work:parkRack()
  local s=self.activeRack
  if not s then return end
  R.close(s)
  s.learn,s.viewGrab,s.input=nil,nil,nil
  if self.singlePage and R.valid(s) then self.parkedRack=s end
end
function work:resumeRack()
  local s=self.parkedRack
  local fx,gs=self.pageStates.FX_BROWSER,self.pageStates.GLOBAL_SEARCH
  if not s or not fx or not fx.open or self.fileOpen or self.finderOpen or self.catalogOpen
     or gs and gs.open or fit.rackH<105 then return end
  self.parkedRack=nil
  if self:target()==s.tr and R.valid(s) and self:fxFind(s.tr,s.root) then
    s.version=nil -- re-read by GUID before handling any input
    self.activeRack=s
    self.rackNext=nil
  end
end
function R.parent(s)
  return (s.pick or s.rid~=s.root) and "RACK" or "CHAIN"
end
function R.back(s)
  if s.monitor then R.unlisten(s)
  elseif s.drag then R.endDrag(s)
  elseif s.learn then s.learn=nil
  elseif s.pick then s.pick=nil;work:searchStop()
  elseif s.rid~=s.root and s.nodes[s.rid] then R.focus(s,s.rid)
  else
    if work.singlePage and R.valid(s) then
      local chain=work:pageState("CHAIN")
      chain.returnTo=s.root
    end
    R.close(s)
  end
end
