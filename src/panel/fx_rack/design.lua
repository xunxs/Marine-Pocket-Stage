-- Recipes and audition are just edits of inspectable REAPER parameters.
local R=work.fxRack
local recipes={
  {"Low protect", "Sub", "Body", 1, 1},
  {"Parallel drive", "Dry", "Drive", .75, .25},
  {"Dry + Wet", "Dry", "Wet", .5, .5},
  {"Mid + Side", "Mid", "Side", 1, 1}
}
local function stock(s,id,path)
  local f=R.insert(s,id,1,"JS: "..path)
  assert(f.ident:gsub("\\","/")==path and not r.TrackFX_GetOffline(s.tr,f.idx),"Missing stock JS: "..path)
  return f.idx
end
local function param(s,idx,k,v)
  assert(r.TrackFX_SetParam(s.tr,idx,k,v) and abs(r.TrackFX_GetParam(s.tr,idx,k)-v)<.0001,"Check stock FX version")
end
function R.recipe(s,kind)
  local spec=recipes[kind]
  if not spec then return false end
  local selected
  if not R.change(s,spec[1],function()
    assert(r.GetMediaTrackInfo_Value(s.tr,"I_NCHAN")==2,"Stereo only / check track pins")
    local p=R.at(s,s.rid)
    local target=R.at(s,s.lid)
    assert(target.parent==p and R.inside(p,s.nodes[s.root]),"Chain changed")
    local reason=R.busBlock(s.tr,target)
    assert(not reason,reason)
    local a=p.kids[1]
    local rid,first=p.id,a.id
    -- Never turn a populated layer into a second copy of the input.
    if #p.kids~=1 or R.size(a)>0 or a.trim or a.name~="Main" or R.wet(s,a)~=1 then
      rid,first=R.group(s,s.lid,{},spec[1])
    end
    R.rename(s,R.at(s,first),spec[2])
    selected=R.lane(s,rid,spec[3],true)
    for j,id in ipairs({first,selected}) do
      if kind==1 then
        -- Coincident crossovers make band 2 empty. Band 3 is the
        -- exact residual of the low pass, even during a transient.
        local idx=stock(s,id,"loser/3BandSplitter")
        param(s,idx,0,120);param(s,idx,1,120)
        for pin=0,5 do
          local mask=pin//2==(j==1 and 0 or 2) and (1<<(pin%2)) or 0
          assert(r.TrackFX_SetPinMappings(s.tr,idx,1,pin,mask,0))
          assert(r.TrackFX_GetPinMappings(s.tr,idx,1,pin)==mask,"Check output pins")
        end
      elseif kind==2 and j==2 then
        param(s,stock(s,id,"loser/Saturation"),0,80)
      elseif kind==4 then
        -- At -100% center this stock FX doubles side, hence width 50%.
        local idx=stock(s,id,"loser/StereoField")
        param(s,idx,1,j==1 and 0 or 50)
        param(s,idx,2,j==1 and 0 or -100)
      end
      local lane=R.at(s,id)
      local _,k=R.wet(s,lane)
      assert(r.TrackFX_SetParamNormalized(s.tr,lane.idx,k,spec[j+3]))
    end
  end) then return false end
  R.focus(s,selected)
  R.note(s,({"120 Hz  /  Add FX after the Body split","75% dry  /  25% saturation",
    "50 / 50  /  Add FX on Wet","Mid + Side  /  Insert after Stereo Field"})[kind])
  return true
end
-- Short-lived snapshots only. Never deserialize a plug-in, duplicate an
-- instrument or write automation while comparing a chain.
local function safe(s,n,k)
  return work.readModel.fxParamSafe(s.tr,n,k)
end
local function allowEdit(s)
  assert(R.readMode(s),"Use Trim/Read or Read")
end
local function snapshot(s,id)
  local lane=R.at(s,id)
  local snap={layout={},values={},skipped=0}
  local count=0
  local function visit(n)
    assert(not r.TrackFX_GetOffline(s.tr,n.idx),"Offline FX")
    local num=r.TrackFX_GetNumParams(s.tr,n.idx)
    count=count+num
    assert(count<=4096,"A/B limited to 4096 parameters per chain")
    local topology={n.id,n.parent.id,n.ident,num}
    for k=0,num-1 do
      local _,key=r.TrackFX_GetParamIdent(s.tr,n.idx,k,"")
      local _,name=r.TrackFX_GetParamName(s.tr,n.idx,k,"")
      local v=r.TrackFX_GetParamNormalized(s.tr,n.idx,k)
      -- Leave the solo bus and linked macro sources out of comparisons.
      if (n.kind=="trim" and k>=3) or (n.kids and k~=r.TrackFX_GetParamFromIdent(s.tr,n.idx,":wet"))
          or k==r.TrackFX_GetParamFromIdent(s.tr,n.idx,":delta") then
        -- Container maps alias parameters already present below.
      elseif v>=0 and v<=1 and name~="" and safe(s,n,k) then
        topology[#topology+1]=k.."/"..key.."/"..name
        snap.values[#snap.values+1]={n=n,k=k,v=v}
      else snap.skipped=snap.skipped+1 end
    end
    snap.layout[#snap.layout+1]=table.concat(topology,"\31")
    for _,child in ipairs(n.kids or {}) do visit(child) end
  end
  visit(lane)
  snap.layout=table.concat(snap.layout,"\30")
  return snap
end
local function setValue(s,n,k,v)
  local ok=r.TrackFX_SetParamNormalized(s.tr,n.idx,k,v)
  r.TrackFX_EndParamEdit(s.tr,n.idx,k)
  assert(ok,"Parameter is read-only")
end
function R.compare(s,id,slot,replace)
  s.ab=s.ab or {}
  s.lastRecall=nil
  local bank=s.ab[id] or {}
  local old=not replace and bank[slot]
  local current
  if not R.change(s,"Recall "..slot,function()
    current=snapshot(s,id)
    if not old then return end
    allowEdit(s)
    assert(old.layout==current.layout,"Chain changed / right click to capture again")
    for i,p in ipairs(current.values) do
      local v=old.values[i].v
      if abs(v-p.v)>1e-7 then
        R.beginWrite(s)
        setValue(s,p.n,p.k,v)
        assert(abs(r.TrackFX_GetParamNormalized(s.tr,p.n.idx,p.k)-v)<1e-5,"Check recalled parameters")
      end
    end
  end) then return false end
  -- Retain values and identity strings only, not old copies of the tree.
  for _,p in ipairs(current.values) do p.n=nil end
  if not old then bank[slot]=current end
  s.ab[id]=bank
  if old then
    s.lastRecall={id=id,slot=slot,version=r.GetProjectStateChangeCount(0),wet=R.wet(s,s.nodes[id])}
  end
  R.note(s,(old and "Recalled " or "Captured ")..slot.."  /  "..#current.values.." params"..
    (current.skipped>0 and "  /  "..current.skipped.." skipped" or ""))
  return true
end

-- A monitor is a temporary exclusive solo. Restore only values we still own.
local function enabled(s,n)
  return r.TrackFX_GetFXGUID(s.tr,n.idx)==n.id and r.TrackFX_GetEnabled(s.tr,n.idx)
    and not r.TrackFX_GetOffline(s.tr,n.idx)
end
local function openPath(s,group)
  local n=group
  while n and n.idx>=0 do
    if not enabled(s,n) or (R.wet(s,n) or 0)<=0 then return false end
    if n.trim and (not enabled(s,n.trim) or r.TrackFX_GetParam(s.tr,n.trim.idx,0)<=-60
      or r.TrackFX_GetParam(s.tr,n.trim.idx,2)>.5 or r.TrackFX_GetParam(s.tr,n.trim.idx,4)>.5) then return false end
    n=n.parent
  end
  return true
end
-- Re-resolve both the address and the parent used for automation checks.
-- A parked view may belong to another, still open, project tab.
local function sameTrack(s)
  return (not r.ValidatePtr or r.ValidatePtr(s.project,"ReaProject*"))
    and r.ValidatePtr2(s.project,s.tr,"MediaTrack*") and r.GetTrackGUID(s.tr)==s.track
end
-- Recheck only the known addresses. A moved node or an unreadable
-- parameter is not evidence that the old level was restored.
local function soloGone(m)
  local s=m.owner
  if not sameTrack(s) then return true end
  local gone=true
  for _,v in ipairs(m) do
    if v.written and not v.taken then
      local i=v.n.idx
      if v.k>=0 and r.TrackFX_GetFXGUID(s.tr,i)==v.n.id and not r.TrackFX_GetOffline(s.tr,i)
          and (not v.wet or r.TrackFX_GetParamFromIdent(s.tr,i,":wet")==v.k) then
        local value=r.TrackFX_GetParamNormalized(s.tr,i,v.k)
        if value and value>=0 and value<=1 and abs(value-v.set)>1e-7 then v.taken=true end
      end
      if not v.taken then gone=false end
    end
  end
  return gone
end
local function monitorState(m,state)
  if not work.temporary or not m.changed then return end
  if state=="check" then
    local ok,gone=pcall(soloGone,m)
    if ok and gone then state=nil end
  end
  work:temporary(m,"rack",state,state=="check" and soloGone or nil)
end
local function restoreSolo(s,m)
  local live={tr=s.tr}
  if not sameTrack(s) or not pcall(work.readModel.readFx,live) then
    monitorState(m,"check")
    R.note(s,"SOLO / check levels");return false
  end
  local restored=true
  for i=#m,1,-1 do
    local v=m[i]
    if v.written then
      local n=live.nodes[v.n.id]
      local k=n and v.wet and r.TrackFX_GetParamFromIdent(s.tr,n.idx,":wet") or v.k
      local ok,edited=false,false
      if not v.taken and n and n.ident==v.n.ident and n.parent.id==v.n.parent.id then
        local read
        read,ok,edited=pcall(R.restoreValue,s,n,k,v.set,v.was)
        if not read then ok=false end
        v.n,v.k=n,k
      end
      if ok then v.written=false end
      if edited then pcall(r.TrackFX_EndParamEdit,s.tr,n.idx,k) end
      if not ok then restored=false end
    end
  end
  s.version=nil
  if restored then monitorState(m) else monitorState(m,"check") end
  if not restored then R.note(s,"SOLO / check levels") end
  return restored
end
local function writing(s)
  return r.GetPlayStateEx(s.project)&4~=0 or not R.readMode(s)
end
-- A transport or controller outside the deck may start writing before
-- release. Never write during the pass or forget our temporary mix.
function R.unlisten(s)
  local m=s.monitor
  if not m then return true end
  s.monitor,s.version=nil,nil
  if sameTrack(s) and writing(s) then
    for _,v in ipairs(m) do
      if v.written then
        R.pendingSolo={s=s,plan=m}
        monitorState(m,"pending")
        R.note(s,"SOLO / restore pending")
        return false
      end
    end
    return true
  end
  return restoreSolo(s,m)
end
function R.resumeSolo(now)
  local p=R.pendingSolo
  if not p then return true end
  local s=p.s
  if sameTrack(s) and writing(s) then
    -- Remember a takeover even if the controller later returns to zero.
    -- No FX tree scan, setters or undo blocks while recording.
    if now>=(p.nextCheck or 0) then
      p.nextCheck=now+.08
      local ok,gone=pcall(soloGone,p.plan)
      if ok and gone then
        R.pendingSolo=nil
        monitorState(p.plan)
        R.note(s,"SOLO / path changed")
        return true
      end
    end
    return false
  end
  R.pendingSolo=nil
  if not restoreSolo(s,p.plan) then return false end
  R.note(s,"SOLO restored")
  return true
end
function R.monitor(s,id,hold,focus)
  if R.pendingSolo then R.note(s,"SOLO / restore pending");return false end
  local was=s.monitor
  if was then
    if not R.unlisten(s) then return false end
    if was.id==id and not hold then return true end
  end
  if not R.valid(s) or r.GetPlayState()&4~=0 then return false end
  local plan={proj=s.project,owner=s,id=id,hold=hold,start=r.time_precise(),focus=focus}
  local function stage(n,k,x,wet)
    local v=r.TrackFX_GetParamNormalized(s.tr,n.idx,k)
    -- A silent automated return may open on the very next beat.
    assert(safe(s,n,k),"Level mapped or automated")
    plan[#plan+1]={n=n,k=k,was=v,set=x,wet=wet}
  end
  local ok,err=pcall(function()
    R.read(s);R.verify(s);allowEdit(s)
    local lane=R.at(s,id)
    plan.group=lane.parent
    assert(openPath(s,plan.group),"Check rack signal")
    local lanes=lane.parent.kids
    assert(#lanes>1,"Only one chain")
    for _,l in ipairs(lanes) do
      assert(enabled(s,l),"Check chain bypass")
      if l~=lane then
        local _,k=R.wet(s,l)
        stage(l,k,0,true)
      end
    end
    local level,k=R.wet(s,lane)
    if lane.trim then assert(r.TrackFX_GetParam(s.tr,lane.trim.idx,0)>-60,"Raise gain in MIX") end
    local muted=lane.trim and (r.TrackFX_GetParam(s.tr,lane.trim.idx,2)>.5
        or r.TrackFX_GetParam(s.tr,lane.trim.idx,4)>.5)
    -- A silent return may have a very hot insert chain. Start it at -12 dB.
    stage(lane,k,(level==0 or muted and level>.25) and .25 or level,true)
    if lane.trim then stage(lane.trim,2,0);stage(lane.trim,4,0) end
    s.monitor,s.lastRecall=plan,nil
    for _,v in ipairs(plan) do
      if v.was~=v.set then
        -- A failed or throwing setter may already have changed the level.
        -- RestoreValue verifies the exact live value before compensation.
        plan.changed,v.written=true,true
        setValue(s,v.n,v.k,v.set)
        assert(abs(r.TrackFX_GetParamNormalized(s.tr,v.n.idx,v.k)-v.set)<1e-7,"Check chain levels")
      end
    end
  end)
  if ok then monitorState(plan,hold and "listen" or "solo") end
  if not ok and R.unlisten(s) then R.note(s,tostring(err):match(":%d+: (.*)") or tostring(err)) end
  return ok
end
local function isolated(s,m)
  if not R.readMode(s) or not openPath(s,m.group)
     or tonumber(R.get(s.tr,m.group.idx,"container_count"))~=#m.group.kids then return false end
  for _,v in ipairs(m) do
    local n=v.n
    if not enabled(s,n) or (v.wet and (r.TrackFX_GetParamFromIdent(s.tr,n.idx,":wet")~=v.k
      or (tonumber(R.get(s.tr,n.idx,"parallel")) or 0)~=n.parallel))
      or (n.kind=="trim" and r.TrackFX_GetParam(s.tr,n.idx,0)<=-60)
      or abs(r.TrackFX_GetParamNormalized(s.tr,n.idx,v.k)-v.set)>1e-7
      or not safe(s,n,v.k) then return false end
  end
  return true
end
function R.monitorTick(s,ch,cap,focus,now)
  local m=s.monitor
  if m and (ch~=0 or (m.hold and (cap&3~=1 or now-m.start>=15)) or
     (m.focus and focus&m.focus~=m.focus) or not R.valid(s) or r.GetPlayState()&4~=0
     or s.mode~="mix" or s.lid~=m.id) then
    local restored=R.unlisten(s)
    return ch==27 or not restored and ch~=-1
  end
  -- External level and automation edits do not always advance the project
  -- counter. Check the monitored branches themselves, never the full rack.
  if m and now>=(m.nextCheck or 0) then
    m.nextCheck=now+.08
    if not isolated(s,m) and R.unlisten(s) then R.note(s,"SOLO / path changed") end
  end
end
function R.annotate(s,n)
  if n.kind=="chain" then
    local role=work:ask("CHAIN ROLE","Purpose / Sub · Punch · Air · Space",s.roles[n.id])
    if not role then return end
    return R.change(s,"Chain purpose",function()
      R.at(s,n.id)
      R.beginWrite(s);s.roles[n.id]=role~="" and role or nil;R.persist(s)
    end)
  end
  local prev=s.notes[n.id] or {layout="",design=""}
  local sep=string.char(31)
  local ok,fields=r.GetUserInputs("MARINE  /  "..n.name,2,
    "Structure / 结构说明,Design notes / 音色备注,extrawidth=320,separator="..sep,prev.layout..sep..prev.design)
  if not ok then return end
  local layout,design=fields:match("^(.-)"..sep.."(.*)$")
  if not layout then return end
  return R.change(s,"Rack notes",function()
    R.at(s,n.id);R.beginWrite(s)
    s.notes[n.id]=(layout~="" or design~="") and {layout=layout,design=design} or nil
    R.persist(s)
  end)
end
function R.targetEdit(s,i,b,to)
  local m=s.macros[i]
  local role
  if not to then
    role=work:ask("TARGET ROLE","Role / "..b.name,b.role)
    if not role then return end
  end
  return R.change(s,to and "Order targets" or "Target role",function()
    assert(s.macros[i]==m,"Macro changed")
    for j,v in ipairs(m.targets) do
      if v==b then
        R.beginWrite(s)
        if to then
          table.remove(m.targets,j)
          table.insert(m.targets,to,b)
        else b.role=role end
        if i==s.macro then R.selectTarget(s,to or j) end
        R.persist(s)
        return
      end
    end
    error("Target changed")
  end)
end
