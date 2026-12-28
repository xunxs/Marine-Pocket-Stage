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
function R.mapping(m,b)
  for i,t in ipairs(m.targets) do if same(t,b) then return t,i end end
end
-- Keep the selected mapping and the MIX/MAP destination together even
-- when the list above it changes. A pin may belong to several macros.
function R.selectTarget(s,i)
  local b=s.macros[s.macro].targets[i]
  s.macroTarget=b and i or nil
  if b then R.focus(s,b.id) end
  s.reveal=true
end
function R.removeTarget(s,i)
  local m=s.macros[s.macro]
  if m.link or not m.targets[i] then return end
  local current=s.macroTarget or 1
  table.remove(m.targets,i)
  R.selectTarget(s,min(#m.targets,i<current and current-1 or current))
  R.persist(s)
end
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
  local prev,index=R.mapping(m,b)
  if not lo then
    -- RANGE and PINNED can both revisit the same mapping. Never infer
    -- either endpoint of an existing range from the current knob value.
    local function pct(v) return (fmt(prev and "%.9f" or "%.3f",100*v):gsub("%.?0+$","")) end
    local value=prev and pct(prev.lo).." "..pct(prev.hi) or pct(r.TrackFX_GetParamNormalized(s.tr,n.idx,k)).." 100"
    local range=work:ask("MACRO "..i,"Start / end (%)  e.g. 80 20",value)
    if not range then return end
    local a,h=range:match("^%s*([%d%.]+)%s*[, /]+%s*([%d%.]+)%s*$")
    if not tonumber(a) or not tonumber(h) or tonumber(a)>100 or tonumber(h)>100 then
      return R.note(s,"Use two numbers 0 - 100")
    end
    lo,hi=tonumber(a)/100,tonumber(h)/100
    if prev and range==value then lo,hi=prev.lo,prev.hi end
  end
  index=index or #m.targets+1
  if not prev or prev.lo~=lo or prev.hi~=hi or prev.name~=b.name or prev.fx~=b.fx then
    local source=prev or b
    m.targets[index]={id=b.id,key=b.key,name=b.name,fx=b.fx,lo=lo,hi=hi,curve=source.curve,role=source.role}
    R.persist(s);R.note(s,"Mapped to "..m.name)
  end
  if i==s.macro then
    s.macroTarget=index
    if s.mode=="macro" then R.selectTarget(s,index);s.viewY=0 end
  end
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
function R.readMode(s)
  local mode=r.GetGlobalAutomationOverride()
  if mode<0 then mode=r.GetTrackAutomationMode(s.tr) end
  return mode==0 or mode==1
end
-- A native macro is intentionally mapped up to its outer Container.
-- Never treat an ordinary mapped target as that source, or write through
-- automation on any alias while cancelling a native gesture.
local function editable(s,n,k,native)
  if not R.readMode(s) then return false end
  while native and n.id~=s.root do
    local base="param."..k.."."
    if r.GetFXEnvelope(s.tr,n.idx,k,false) or R.get(s.tr,n.idx,base.."mod.active")=="1"
      or R.get(s.tr,n.idx,base.."plink.active")=="1" then return false end
    k=tonumber(R.get(s.tr,n.parent.idx,"container_map.get."..n.idx.."."..k))
    if not k or k<0 then return false end
    n=n.parent
  end
  return work.readModel.fxParamSafe(s.tr,n,k)
end
-- Return whether the original value is back, and whether a setter ran.
-- The caller owns EndParamEdit for the complete gesture.
function R.restoreValue(s,n,k,last,original,native)
  if not n or not k or k<0 or r.TrackFX_GetFXGUID(s.tr,n.idx)~=n.id or r.TrackFX_GetOffline(s.tr,n.idx) then return false end
  local current=r.TrackFX_GetParamNormalized(s.tr,n.idx,k)
  if abs(current-original)<1e-7 then return true end
  if abs(current-last)>1e-7 or r.GetPlayStateEx(s.project)&4~=0 or not editable(s,n,k,native) then return false end
  local ok=r.TrackFX_SetParamNormalized(s.tr,n.idx,k,original)
  return ok and abs(r.TrackFX_GetParamNormalized(s.tr,n.idx,k)-original)<1e-6,true
end
function R.endDrag(s,cancel)
  local d=s and s.drag
  if not d then return end
  s.drag=nil
  if d.id or d.target then s.message,s.untilTime=nil,nil end
  if not d.edits or not R.valid(s) then return end
  -- Recording can start in another window. Finish the last edit without
  -- touching a live parameter or its automation again.
  local changed,partial=false,d.incomplete or false
  local recording=r.GetPlayState()&4~=0
  -- A final host edit may arrive between our last move and mouse-up.
  -- Do not stamp a misleading macro position over that newer state.
  for _,e in pairs(d.edits) do
    local n,k=R.resolve(s,e.bind)
    e.live=n and n.idx==e.n.idx and k==e.k
    if not e.live or (e.safe and abs(r.TrackFX_GetParamNormalized(s.tr,n.idx,k)-e.last)>1e-7) then
      cancel,partial=true,true
    end
  end
  cancel=(cancel or partial) and not recording
  for _,e in pairs(d.edits) do
    if e.live then
      if cancel then
        local restored,attempted
        if e.safe and (not e.native or pcall(R.checkLinks,s)) then
          restored,attempted=R.restoreValue(s,e.n,e.k,e.last,e.original,e.native)
        end
        if not restored then
          partial=true
          -- A rejected restore can leave our edit on the track. Only
          -- record a residual we still own, never an external change.
          if attempted and R.live(s,e.n) and abs(e.original-e.last)>1e-7
              and abs(r.TrackFX_GetParamNormalized(s.tr,e.n.idx,e.k)-e.last)<1e-7 then
            changed=true
          end
        end
      elseif abs(e.original-e.last)>1e-7 then changed=true end
      r.TrackFX_EndParamEdit(s.tr,e.n.idx,e.k)
    end
  end
  if cancel and d.macro and d.original then s.macros[d.macro].val=d.original end
  if partial then R.note(s,"Check FX values") end
  -- Capture the release as its own native undo point. OnStateChangeEx2
  -- alone can coalesce this edit with the next Container operation.
  -- Never leave an undo block open across deferred frames.
  if changed then
    r.Undo_BeginBlock2(0)
    if d.macro and not partial and not recording then R.persist(s) end
    r.Undo_EndBlock2(0,"MARINE Rack / "..d.label..(partial and " (incomplete)" or ""),-1)
  end
end
function R.interrupt(s)
  R.unlisten(s)
  R.endDrag(s,true)
  s.viewGrab,s.input=nil,nil
end
local function rememberEdit(d,e)
  e.original=e.prev and e.prev.original or e.before
  e.prev=nil
  d.edits=d.edits or {}
  d.edits[e.key]=e
end
function R.apply(s,d,v)
  if d.failed or not R.valid(s) or r.GetPlayState()&4~=0 then return end
  v=clamp(v,0,1)
  local changes={}
  local m=d.macro and s.macros[d.macro]
  local function fail(msg)
    d.failed=true
    R.note(s,msg)
  end
  local function schedule(b,x)
    local n,k=R.resolve(s,b)
    if not n then return "Missing target" end
    local key=n.id.."/"..k
    local prev=d.edits and d.edits[key]
    local before=r.TrackFX_GetParamNormalized(s.tr,n.idx,k)
    -- Rack Output has an asymmetric native taper. Its normalized midpoint
    -- is 0 dB. Keep the painted scale linear in dB and send the physical
    -- value, including an exact 0 for reset. Macros, snapshots and undo
    -- continue to speak the host's normalized units.
    local db
    if d.axis=="gain" then
      if n.kind~="trim" or k~=0 then return "Check output gain" end
      db=math.floor((x*72-60)*10+.5)/10
    end
    if prev and abs(before-prev.last)>1e-7 then return "Control changed" end
    local safe=editable(s,n,k,m and m.link)
    if prev and prev.safe and not safe then return "Automation changed" end
    if not safe and not (m and m.link) then
      return m and "Check macro automation" or "Check FX automation"
    end
    local delta=db and abs(r.TrackFX_GetParam(s.tr,n.idx,k)-db) or abs(before-x)
    if delta>1e-7 then
      changes[#changes+1]={n=n,k=k,key=key,bind=b,value=x,db=db,before=before,prev=prev,
        safe=safe and (not prev or prev.safe),native=m and m.link}
    end
  end
  if m then
    if m.link then
      local control=R.sourcePin(s,d.macro)
      if not control or not pcall(R.checkLinks,s) or schedule(control,v) then
        return fail("Native link changed")
      end
    else
      for _,b in ipairs(m.targets) do
        local x=b.curve=="slow" and v*v or b.curve=="fast" and v*(2-v)
          or b.curve=="smooth" and v*v*(3-2*v) or v
        local reason=schedule(b,b.lo+(b.hi-b.lo)*x)
        if reason then return fail(reason) end
      end
    end
  else
    if R.owner(s,d.bind) then return fail("Use the linked macro") end
    local reason=schedule(d.bind,v)
    if reason then return fail(reason) end
  end
  if #changes==0 then return end
  -- Keep the last complete frame. A rejected target must not leave a
  -- half-applied blend or persist the position of a failed macro.
  for i,e in ipairs(changes) do
    local accepted
    if e.db then
      accepted=r.TrackFX_SetParam(s.tr,e.n.idx,e.k,e.db)
        and abs(r.TrackFX_GetParam(s.tr,e.n.idx,e.k)-e.db)<1e-5
    else
      accepted=r.TrackFX_SetParamNormalized(s.tr,e.n.idx,e.k,e.value)
    end
    e.last=r.TrackFX_GetParamNormalized(s.tr,e.n.idx,e.k)
    -- The host Wet control is continuous on plug-ins and containers alike.
    -- GetParamIdent may return a number instead of the :wet alias. Leave
    -- quantization of the plug-in's own stepped parameters to the plug-in.
    local wet=e.k==r.TrackFX_GetParamFromIdent(s.tr,e.n.idx,":wet")
    if not accepted or wet and abs(e.last-e.value)>1e-6 then
      for j=i,1,-1 do
        local p=changes[j]
        local moved=abs(p.last-p.before)>1e-7
        if moved and not R.restoreValue(s,p.n,p.k,p.last,p.before,p.native) then
          -- The last complete blend could not be restored. Keep this
          -- edit alive until release for a guarded cancel and one undo.
          d.incomplete=true
          rememberEdit(d,p)
        elseif not p.prev and (j<i or accepted or moved) then
          r.TrackFX_EndParamEdit(s.tr,p.n.idx,p.k)
        end
      end
      return fail(d.incomplete and "Check macro levels" or "Parameter rejected")
    end
  end
  s.lastRecall=nil
  for _,e in ipairs(changes) do rememberEdit(d,e) end
  if m then d.original=d.original or m.val;m.val=v end
end
function R.switch(s,lane,k)
  R.change(s,k==2 and "Mute" or "Solo",function()
    local l=R.at(s,lane.id)
    assert(l.trim and editable(s,l.trim,k),"Check switch automation")
    -- Solo also drives the other branches' output gates. Preflight the
    -- complete set before changing the first switch.
    if k==3 then
      for _,other in ipairs(l.parent.kids) do
        assert(other.trim and editable(s,other.trim,4),"Check gate automation")
      end
    end
    local i=l.trim.idx
    local value=r.TrackFX_GetParam(s.tr,i,k)>.5 and 0 or 1
    R.beginWrite(s)
    assert(r.TrackFX_SetParam(s.tr,i,k,value) and r.TrackFX_GetParam(s.tr,i,k)==value,
      "Check mixer switch")
    if k==3 then R.gates(s,l.parent.id) end
  end)
end
function R.bypass(s,n)
  if R.live(s,n) and r.GetPlayState()&4==0 then
    if not work.writeModel.fxEnabled(s.tr,n.idx,not r.TrackFX_GetEnabled(s.tr,n.idx)) then
      return R.note(s,"Bypass failed")
    end
    s.lastRecall=nil
    r.Undo_BeginBlock2(0)
    r.Undo_EndBlock2(0,"MARINE Rack / Bypass",2)
  end
end
function R.close(s)
  R.interrupt(s)
  work.activeRack=nil;work.rackNext=nil;work.rackText=nil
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
  elseif s.drag then R.endDrag(s,true)
  elseif s.learn then s.learn=nil
  elseif s.pick then s.pick=nil;work:searchStop()
  elseif s.rid~=s.root and s.nodes[s.rid] then R.focus(s,s.rid);s.viewY=0
  else
    if work.singlePage and R.valid(s) and work:target()==s.tr then
      local chain=work:pageState("CHAIN")
      chain.returnTo=s.root
    end
    R.close(s)
  end
end
