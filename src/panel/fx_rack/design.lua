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
  local base="param."..k.."."
  return not r.GetFXEnvelope(s.tr,n.idx,k,false)
     and R.get(s.tr,n.idx,base.."mod.active")~="1"
     and R.get(s.tr,n.idx,base.."plink.active")~="1"
     and not R.get(s.tr,n.parent.idx,"container_map.get."..n.idx.."."..k)
end
local function allowEdit(s)
  local mode=r.GetGlobalAutomationOverride()
  if mode<0 then mode=r.GetTrackAutomationMode(s.tr) end
  assert(mode<2,"Switch automation to Trim/Read or Read first")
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
      end
    end
  end) then return false end
  -- Retain values and identity strings only, not old copies of the tree.
  for _,p in ipairs(current.values) do p.n=nil end
  if not old then bank[slot]=current end
  s.ab[id]=bank
  R.note(s,(old and "Recalled " or "Captured ")..slot.."  /  "..#current.values.." params"..
    (current.skipped>0 and "  /  "..current.skipped.." skipped" or ""))
  return true
end

-- A monitor is a temporary exclusive solo. Restore only values we still own.
-- A track tab change can invalidate all addresses without deleting the track.
local function locate(tr,p,id)
  local total=p and tonumber(R.get(tr,p,"container_count")) or (not p and r.TrackFX_GetCount(tr)) or 0
  for i=0,total-1 do
    local idx=i
    if p then idx=tonumber(R.get(tr,p,"container_item."..i));if not idx then return end end
    if r.TrackFX_GetFXGUID(tr,idx)==id then return idx end
    local found=locate(tr,idx,id)
    if found then return found end
  end
end
function R.unlisten(s)
  local m=s.monitor
  if not m then return end
  s.monitor=nil
  if not r.ValidatePtr2(s.project,s.tr,"MediaTrack*") or r.GetTrackGUID(s.tr)~=s.track then return end
  for i=#m,1,-1 do
    local v=m[i]
    local idx=locate(s.tr,nil,v.id)
    if idx then
      local k=v.wet and r.TrackFX_GetParamFromIdent(s.tr,idx,":wet") or v.k
      if k>=0 and abs(r.TrackFX_GetParamNormalized(s.tr,idx,k)-v.set)<1e-6 then
        r.TrackFX_SetParamNormalized(s.tr,idx,k,v.was)
        r.TrackFX_EndParamEdit(s.tr,idx,k)
      end
    end
  end
  s.version=nil
end
function R.monitor(s,id,hold,focus)
  local was=s.monitor
  if was then
    R.unlisten(s)
    if was.id==id and not hold then return true end
  end
  if not R.valid(s) or r.GetPlayState()&4~=0 then return false end
  local plan={id=id,hold=hold,start=r.time_precise(),focus=focus}
  local function stage(n,k,x,wet)
    local v=r.TrackFX_GetParamNormalized(s.tr,n.idx,k)
    if v==x then return end
    assert(safe(s,n,k),"Cannot isolate automated or mapped levels")
    plan[#plan+1]={id=n.id,k=k,was=v,set=x,wet=wet}
  end
  local ok,err=pcall(function()
    R.read(s);R.verify(s);allowEdit(s)
    local lane=R.at(s,id)
    local lanes=lane.parent.kids
    assert(#lanes>1,"Only one chain")
    for _,l in ipairs(lanes) do
      assert(r.TrackFX_GetEnabled(s.tr,l.idx) and not r.TrackFX_GetOffline(s.tr,l.idx),"Check bypassed or offline chain")
      if l~=lane then
        local _,k=R.wet(s,l)
        stage(l,k,0,true)
      end
    end
    local level,k=R.wet(s,lane)
    local muted=lane.trim and (r.TrackFX_GetParam(s.tr,lane.trim.idx,2)>.5
        or r.TrackFX_GetParam(s.tr,lane.trim.idx,4)>.5)
    -- A silent return may have a very hot insert chain. Start it at -12 dB.
    if level==0 or muted and level>.25 then stage(lane,k,.25,true) end
    if lane.trim then stage(lane.trim,2,0);stage(lane.trim,4,0) end
    s.monitor=plan
    for _,v in ipairs(plan) do setValue(s,R.at(s,v.id),v.k,v.set) end
  end)
  if not ok then R.unlisten(s);R.note(s,tostring(err):match(":%d+: (.*)") or tostring(err)) end
  return ok
end
function R.monitorTick(s,ch,cap,focus,now)
  local m=s.monitor
  if m and (ch~=0 or (m.hold and (cap&3~=1 or now-m.start>=15)) or
     (m.focus and focus&m.focus~=m.focus) or not R.valid(s) or r.GetPlayState()&4~=0
     or s.mode~="mix" or s.lid~=m.id) then
    R.unlisten(s)
    return ch==27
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
          s.macroTarget=to
        else b.role=role end
        R.persist(s)
        return
      end
    end
    error("Target changed")
  end)
end
