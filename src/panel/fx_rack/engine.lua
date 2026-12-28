-- A rack is a REAPER container. Its children are parallel containers with
-- ordinary serial inserts. By default the only mix parameter is REAPER Wet.
-- MIX+ is an explicit per-container choice (also used by older projects).
-- Derive it from the actual last FX in each lane, never from panel metadata.
local R=work.readModel.fxSpec
work.fxRack=R
R.source=[=[desc:MARINE Rack Output v1
slider1:0<-60,12,0.1>Level (dB)
slider2:0<-100,100,1>Balance
slider3:0<0,1,1{Pass,Mute}>Mute
slider4:0<0,1,1{Normal,Solo}>Solo
slider5:0<0,1,1{Audible,Suppressed}>Solo gate
slider6:0<0,1,0.0001>Macro 1
slider7:0<0,1,0.0001>Macro 2
slider8:0<0,1,0.0001>Macro 3
slider9:0<0,1,0.0001>Macro 4
slider10:0<0,1,0.0001>Macro 5
slider11:0<0,1,0.0001>Macro 6
slider12:0<0,1,0.0001>Macro 7
slider13:0<0,1,0.0001>Macro 8
in_pin:Left
in_pin:Right
out_pin:Left
out_pin:Right
@init
first=1;
@slider
g=(slider3 || slider5 || slider1<=-60) ? 0 : 10^(slider1/20);
targetL=g*(1-max(0,slider2*.01));
targetR=g*(1+min(0,slider2*.01));
n=first ? 1 : max(1,floor(srate*.005));
first=0;
dL=(targetL-L)/n; dR=(targetR-R)/n;
@sample
n>0 ? ( L+=dL; R+=dR; n-=1; n==0 ? (L=targetL; R=targetR;); );
spl0*=L; spl1*=R;
]=]
function R.install()
  local base=r.GetResourcePath().."/Effects/"
  local path=base..R.file
  if r.file_exists(path) then return true end
  r.RecursiveCreateDirectory(base.."MarinePocketStage",0)
  local f=io.open(path,"wb")
  if not f then return false end
  local ok=f:write(R.source)
  return f:close() and ok
end
function R.note(s,msg)
  s.message=msg;s.untilTime=r.time_precise()+3
  work:notice(msg)
end
function R.valid(s)
  return s and work.proj==s.project and work:same() and work:validTrack(s.tr)
    and r.GetTrackGUID(s.tr)==s.track
end
function R.live(s,n)
  return n and R.valid(s) and r.TrackFX_GetFXGUID(s.tr,n.idx)==n.id
end
local get=work.readModel.fxGet
R.get=get
function R.isRack(t,i)
  if not r.TrackFX_GetNamedConfigParm then return false end
  local nm=get(t,i,"renamed_name") or ""
  return nm:sub(1,#R.prefix)==R.prefix and get(t,i,"container_count")~=nil
end
local function set(t,i,k,v)
  assert(r.TrackFX_SetNamedConfigParm(t,i,k,tostring(v)),"Unsupported "..k)
end
function R.read(s)
  assert(R.valid(s),"Track changed")
  return work.readModel.readFx(s)
end
function R.at(s,id)
  return assert(id=="" and s.tree or s.nodes[id],"FX changed")
end
function R.inside(n,parent)
  while n do if n==parent then return true end;n=n.parent end
end
function R.size(lane) return #lane.kids-(lane.trim and 1 or 0) end
-- A rack name is a precise destination only when it has one branch.
-- Keep the node ID across the popup. The caller checks it again inside
-- the edit, after REAPER has returned control to the deck.
function R.pickLane(s,rack)
  if not R.live(s,rack) or rack.kind~="rack" or #rack.kids==0 then return end
  local names={}
  for i,l in ipairs(rack.kids) do
    if l.kind~="chain" then return end
    names[i]=string.format("%02d   %s   /   %d FX",i,l.name,R.size(l))
  end
  if #names==1 then return rack.kids[1] end
  return rack.kids[work:menu(names)]
end
function R.wet(s,l)
  local k=r.TrackFX_GetParamFromIdent(s.tr,l.idx,":wet")
  if k<0 then return end
  return r.TrackFX_GetParamNormalized(s.tr,l.idx,k),k
end
function R.verify(s)
  local rack=R.at(s,s.root)
  assert(rack.kind=="rack" and #rack.kids>0,"Rack unavailable")
  for _,n in ipairs(s.order) do
    if R.inside(n,rack) then
      if n.kind=="rack" then
        assert(#n.kids>0,"Empty rack / check Container")
        local mixer=n.kids[1].trim~=nil
        for j,l in ipairs(n.kids) do
          assert(l.kind=="chain" and l.parallel==(j==1 and 0 or 1),"Check parallel routing in REAPER")
          assert((l.trim~=nil)==mixer,"Mixed output stages / check Rack Output")
          if mixer then
            assert(r.TrackFX_GetEnabled(s.tr,l.trim.idx) and not r.TrackFX_GetOffline(s.tr,l.trim.idx),"Check Rack Output")
          end
          assert(R.wet(s,l),"Missing Container Wet")
          for k,f in ipairs(l.kids) do
            assert(f.parallel==0 and (k==#l.kids or f.kind~="trim"),"Check serial routing in REAPER")
          end
        end
      end
    end
  end
end
-- Re-read after each insertion or move. Encoded child addresses depend on
-- the count at every ancestor, even when the source is on this same track.
local function address(p,j)
  if p.idx==-1 then return j-1 end
  assert(p.step>0 and p.step<0x2000000 and j>=1 and j<=#p.kids+1,"Unsupported container depth")
  local a=p.base+p.step*j
  assert(a>=0x2000000 and a<0x4000000,"Container address limit")
  return a
end
-- Start a native undo block only after validation, immediately before the
-- first write. A rejected request must not undo the user's last Wet edit.
function R.beginWrite(s)
  if s.writing==false then
    r.Undo_BeginBlock2(0)
    s.writing=true
  end
end
function R.insert(s,pid,pos,name)
  local p=R.at(s,pid)
  local n=#p.kids
  local idx=address(p,pos)
  R.beginWrite(s)
  assert(r.TrackFX_AddByName(s.tr,name,false,-1000-idx)>=0,"Cannot load "..name)
  R.read(s)
  local after=R.at(s,pid)
  assert(#after.kids==n+1,"Insert failed")
  return after.kids[pos]
end
-- A two-pin effect need not be using 1/2. Moving it into a fresh stereo
-- Container changes the meaning of its pins, even on the same track.
local PINS,BUS="CHECK FX PINS","CHECK RACK BUS"
local function straightPin(tr,i,out,pin,stereo)
  local direct=pin<2 or stereo
  if work.fxPinChannel then
    local ch=work:fxPinChannel(tr,i,out,pin)
    return direct and ch==pin+1 or pin>=2 and ch=="未接"
  end
  -- The standalone rack harness can load the engine without the I/O menu.
  local a,b=r.TrackFX_GetPinMappings(tr,i,out,pin)
  local c,d=r.TrackFX_GetPinMappings(tr,i,out,0x1000000+pin)
  if pin>=2 and a==0 and b==0 and c==0 and d==0 then return true end
  if not direct then return false end
  local words={a,b,c,d}
  for j=1,4 do
    local bits=math.tointeger(words[j])
    if not bits or bits&0xffffffff~=(j==pin//32+1 and 1<<(pin%32) or 0) then return false end
  end
  return true
end
local busKeys={container_nch=2,container_nch_in=2,container_nch_out=2,container_nch_feedback=0}
local function pinBlock(tr,i,bus,stereo)
  if bus and r.TrackFX_GetNamedConfigParm then
    for key,expected in pairs(busKeys) do
      local v=get(tr,i,key)
      if v and tonumber(v)~=expected then return BUS end
    end
  end
  if not r.TrackFX_GetIOSize then return r.TrackFX_GetPinMappings and PINS or nil end
  local kind,ins,outs=r.TrackFX_GetIOSize(tr,i)
  if not kind or kind<0 or not ins or ins<0 or ins>128 or not outs or outs<0 then return PINS end
  if bus and (ins~=2 or outs~=2) then return BUS end
  if outs>2 then return PINS end
  if not r.TrackFX_GetPinMappings then
    if ins>2 and not stereo then return PINS end
    return
  end
  -- ReaComp exposes 3/4 even on a two-channel bus. Allow those default
  -- dormant inputs only when neither endpoint can feed them.
  for out=0,1 do
    for pin=0,(out==0 and ins or outs)-1 do
      if not straightPin(tr,i,out,pin,stereo) then return bus and BUS or PINS end
    end
  end
end
local function pathBlock(tr,p)
  while p and p.parent do
    if p.kind~="chain" and p.kind~="rack" then return "NATIVE CONTAINER" end
    local reason=pinBlock(tr,p.idx,true,true)
    if reason then return reason end
    p=p.parent
  end
end
-- When restoring a complete rack, inspect its Container buses, not the
-- routing inside each effect. Low protect intentionally taps outputs 5/6.
local function busTree(tr,n)
  local reason=pinBlock(tr,n.idx,true,true)
  if reason then return reason end
  for _,child in ipairs(n.kids) do
    if child.kids then
      reason=busTree(tr,child)
      if reason then return reason end
    end
  end
end
function R.busBlock(tr,n,subtree)
  if subtree then return pathBlock(tr,n.parent) or busTree(tr,n) end
  return pathBlock(tr,n)
end
local function fxBlock(tr,i,stereo)
  if r.TrackFX_GetOffline and r.TrackFX_GetOffline(tr,i) then return "OFFLINE FX" end
  local bus=r.TrackFX_GetNamedConfigParm and get(tr,i,"container_count")
  if bus and not R.isRack(tr,i) then return "NATIVE CONTAINER" end
  return pinBlock(tr,i,bus,stereo)
end
local function stereoBus(tr,p)
  return p and p.parent~=nil or r.GetMediaTrackInfo_Value and r.GetMediaTrackInfo_Value(tr,"I_NCHAN")==2
end
-- The CHAIN preview passes a zero-based range. The transaction repeats
-- the same preflight after resolving the GUIDs, also for a nested parent.
function R.groupBlock(tr,first,count,parent)
  if count==0 then return end
  local total=parent and #parent.kids or r.TrackFX_GetCount(tr)
  if not first or first<0 or first+count>total then return "FX CHANGED / RESELECT" end
  local reason=pathBlock(tr,parent)
  if reason then return reason end
  local stereo=stereoBus(tr,parent)
  local function index(j) return parent and parent.kids[j+1].idx or j end
  local function parallel(j)
    return r.TrackFX_GetNamedConfigParm and (tonumber(get(tr,index(j),"parallel")) or 0)~=0
  end
  local last=first+count
  for j=first,last-1 do
    if parallel(j) then return "SELECT SERIAL FX" end
    reason=fxBlock(tr,index(j),stereo)
    if reason then return reason end
  end
  if last<total and parallel(last) then return "PARALLEL BOUNDARY" end
end
function R.move(s,id,pid,pos,copy)
  local p,n=R.at(s,pid),R.at(s,id)
  assert(not R.inside(p,n),"Cannot move into itself")
  local same=p==n.parent
  local count=#p.kids
  if same and not copy and (pos==n.pos or pos==n.pos+1) then return id end
  local stereo
  if not same then
    local nextFX,at=n.parent.kids[n.pos+1],p.kids[pos]
    assert(n.parallel==0 and (not nextFX or nextFX.parallel==0) and (not at or at.parallel==0),
      "PARALLEL BOUNDARY")
    stereo=stereoBus(s.tr,n.parent) and stereoBus(s.tr,p)
    local reason=pathBlock(s.tr,n.parent) or pathBlock(s.tr,p) or fxBlock(s.tr,n.idx,stereo)
    assert(not reason,reason)
  end
  if same and not copy and pos>n.pos then pos=pos-1 end
  local addr=address(p,pos)
  R.beginWrite(s)
  r.TrackFX_CopyToTrack(s.tr,n.idx,s.tr,addr,not copy)
  R.read(s)
  local list=R.at(s,pid).kids
  assert(#list==count+((copy or not same) and 1 or 0),"Move failed")
  assert(list[pos] and (copy and list[pos].id~=id or not copy and list[pos].id==id),"Check FX order")
  if not same then
    assert(list[pos].parallel==0,"PARALLEL BOUNDARY")
    local reason=pathBlock(s.tr,list[pos].parent) or fxBlock(s.tr,list[pos].idx,stereo)
    assert(not reason,reason)
  end
  return list[pos].id
end
function R.change(s,what,fn)
  if R.pendingSolo and R.pendingSolo.s.tr==s.tr then R.note(s,"SOLO / restore pending");return false end
  if not R.valid(s) or r.GetPlayState()&4~=0 then R.note(s,"Track changed or recording");return false end
  local label="MARINE Rack / "..what
  local version=r.GetProjectStateChangeCount(0)
  local old=s.root
  local previous=R.cursor(s)
  s.writing=false
  r.PreventUIRefresh(1)
  local ok,reason=pcall(function()
    R.read(s)
    if old then R.verify(s) end
    fn()
    R.read(s)
    if s.root then
      R.verify(s)
      if s.macros and R.checkLinks then R.checkLinks(s) end
    end
  end)
  r.PreventUIRefresh(-1)
  local action=ok and label or label.." (incomplete)"
  local writing=s.writing
  s.writing=nil
  if writing then r.Undo_EndBlock2(0,action,-1) end
  if not ok then
    -- REAPER can defer the state counter increment until EndBlock2.
    local changed=r.GetProjectStateChangeCount(0)~=version
    if writing and changed and r.Undo_CanUndo2(0)==action then r.Undo_DoUndo2(0) end
    s.root=old;s.version=nil;s.saved=nil
    R.note(s,tostring(reason):match(":%d+: (.*)") or tostring(reason))
    return false
  end
  if previous and s.root==old then R.reconcile(s,previous) end
  work.rackNext=nil
  return true
end
function R.rename(s,n,name)
  assert(name and name~="" and not name:find("[%c]"),"Invalid name")
  R.beginWrite(s)
  set(s.tr,n.idx,"renamed_name",(n.kind=="chain" and R.branch or n.kind=="rack" and R.prefix or "")..name)
end
local function output(s,lane,muted,solo)
  local trim=R.insert(s,lane.id,#lane.kids+1,"JS: "..R.file)
  assert(trim.kind=="trim","Rack Output not found")
  if muted then
    assert(r.TrackFX_SetParam(s.tr,trim.idx,0,-6))
    assert(r.TrackFX_SetParam(s.tr,trim.idx,2,1))
  end
  if solo then assert(r.TrackFX_SetParam(s.tr,trim.idx,4,1)) end
end
-- Wet is a crossfade on a lone serial Container and a multiplier in a
-- parallel group. Do not silently change the meaning of a user's blend.
local function staticWet(s,l)
  local v,k=R.wet(s,l)
  assert(not r.GetFXEnvelope(s.tr,l.idx,k,false) and get(s.tr,l.idx,"param."..k..".mod.active")~="1"
    and not get(s.tr,l.parent.idx,"container_map.get."..l.idx.."."..k),"Check Wet automation or mapping in REAPER")
  return v,k
end
function R.enableMixer(s,rid)
  return R.change(s,"Add Rack Output JSFX",function()
    local lanes=R.at(s,rid).kids
    assert(#lanes>0 and not lanes[1].trim,"Check mixer mode")
    local plan={}
    for i,l in ipairs(lanes) do
      local wet,k=staticWet(s,l)
      assert(#lanes>1 or wet==1,"Set serial Wet to 100% before MIX+")
      -- Leave fractional levels on REAPER Wet. Rack Output quantizes dB.
      plan[i]={id=l.id,mute=wet==0,k=k}
    end
    assert(R.install(),"Cannot install Rack Output")
    for _,p in ipairs(plan) do
      output(s,R.at(s,p.id),p.mute,false)
      if p.mute then assert(r.TrackFX_SetParamNormalized(s.tr,R.at(s,p.id).idx,p.k,1)) end
    end
  end)
end
local function splitBlock(tr,rack)
  local reason=pathBlock(tr,rack)
  if reason then return reason end
  -- Only the sibling buses participate in this split. A nested rack may
  -- legitimately route other channels internally.
  for _,lane in ipairs(rack.kids) do
    reason=pinBlock(tr,lane.idx,true,true)
    if reason then return reason end
  end
end
function R.lane(s,rid,name,muted)
  local parent=R.at(s,rid)
  local j=#parent.kids+1
  local reason=splitBlock(s.tr,parent)
  assert(not reason,reason)
  local mixer=j>1 and parent.kids[1].trim
  if j==2 then assert(staticWet(s,parent.kids[1])==1,"Set serial Wet to 100% before splitting") end
  local lane=R.insert(s,rid,j,"Container")
  lane.kind="chain"
  reason=pinBlock(s.tr,lane.idx,true,true)
  assert(not reason,reason)
  R.rename(s,lane,name)
  if mixer then
    local solo=false
    for _,l in ipairs(R.at(s,rid).kids) do
      if l.trim and r.TrackFX_GetParam(s.tr,l.trim.idx,3)>.5 then solo=true end
    end
    output(s,lane,muted,solo)
  elseif j>1 then
    local _,k=R.wet(s,lane)
    assert(r.TrackFX_SetParamNormalized(s.tr,lane.idx,k,0),"Cannot silence new branch")
  end
  if j>1 then set(s.tr,R.at(s,lane.id).idx,"parallel",1) end
  return lane.id
end
-- Create an empty, editable signal skeleton. Templates deliberately contain
-- no third-party FX and no hidden track. They only call the same native
-- Container operations used by +CHAIN and +DRY, so the user can inspect,
-- rename, reorder, bypass, or delete every part in REAPER itself.
function R.structure(s,kind)
  local names
  if kind==1 then names={"Dry","Wet"}
  elseif kind==2 then names={"Sub","Punch","Air"}
  elseif kind==3 then names={"Dry","Punch","Space","Air"}
  else return false end
  local first
  if not R.change(s,"Create structure",function()
    local rack=R.at(s,s.rid or s.root)
    local main=rack.kids[1]
    assert(R.inside(rack,s.nodes[s.root]),"Rack changed")
    local reason=splitBlock(s.tr,rack)
    assert(not reason,reason)
    if #rack.kids==1 then assert(staticWet(s,main)==1,"Set serial Wet to 100% before splitting") end
    local reuse=#rack.kids==1 and main.name=="Main" and R.size(main)==0
    for i,name in ipairs(names) do
      if i==1 and reuse then R.rename(s,main,name)
      else
        local id=R.lane(s,rack.id,name,true)
        first=first or id
      end
    end
  end) then return false end
  R.focus(s,first)
  R.note(s,s.nodes[first].trim and "New branches muted / M to enable" or "New branches at 0% / raise LEVEL")
  return true
end
function R.group(s,pid,items,name)
  local p=R.at(s,pid)
  local pos=items[1] and R.at(s,items[1]).pos or R.size(p)+1
  for k,id in ipairs(items) do
    local n=R.at(s,id)
    assert(n.parent==p and n.pos==pos+k-1 and n.kind~="trim","Select adjacent serial FX")
  end
  local reason=R.groupBlock(s.tr,pos-1,#items,p)
  assert(not reason,reason)
  local group=R.insert(s,pid,pos,"Container")
  group.kind="rack"
  R.rename(s,group,name)
  local lid=R.lane(s,group.id,"Main",false)
  for i,id in ipairs(items) do R.move(s,id,lid,i,false) end
  return group.id,lid
end
function R.remove(s,id)
  local n=R.at(s,id)
  assert(n.kind~="trim","Cannot remove Rack Output")
  R.beginWrite(s)
  assert(r.TrackFX_Delete(s.tr,n.idx),"Cannot remove FX")
  R.read(s)
  assert(not s.nodes[id],"FX still present")
end
function R.gates(s,rid)
  local lanes=R.at(s,rid).kids
  local any=false
  for _,l in ipairs(lanes) do if l.trim and r.TrackFX_GetParam(s.tr,l.trim.idx,3)>.5 then any=true end end
  for j,l in ipairs(lanes) do
    local mode=j>1 and 1 or 0
    if l.parallel~=mode then set(s.tr,l.idx,"parallel",mode) end
    if l.trim then
      local solo=r.TrackFX_GetParam(s.tr,l.trim.idx,3)>.5
      local gate=any and not solo and 1 or 0
      if r.TrackFX_GetParam(s.tr,l.trim.idx,4)~=gate then
        assert(r.TrackFX_SetParam(s.tr,l.trim.idx,4,gate) and
          r.TrackFX_GetParam(s.tr,l.trim.idx,4)==gate,"Check solo gates")
      end
    end
  end
end
function R.ungroupBlock(s,n)
  if n.kind~="rack" or #n.kids~=1 then return "Ungroup needs one chain" end
  local after=n.parent.kids[n.pos+1]
  if n.parallel~=0 or after and after.parallel~=0 then return "Check parallel routing in REAPER" end
  local lane=n.kids[1]
  local reason=pathBlock(s.tr,lane)
  if reason then return reason end
  local stereo=stereoBus(s.tr,n.parent)
  for j=1,#lane.kids do
    reason=fxBlock(s.tr,lane.kids[j].idx,stereo)
    if reason then return reason end
  end
  for _,m in ipairs(s.macros or {}) do
    if m.link then
      if n.id==s.root then return "Unlink native macro first" end
      for _,b in ipairs(m.targets) do
        if R.inside(s.nodes[b.id],n) then return "Unlink native macro first" end
      end
    end
  end
end
function R.dissolve(s,id)
  local n=R.at(s,id)
  local block=R.ungroupBlock(s,n)
  assert(not block,block)
  local lane=n.kids[1]
  local pid,pos=n.parent.id,n.pos
  for j=R.size(lane),1,-1 do
    R.move(s,lane.kids[j].id,pid,pos+1,false)
  end
  assert(R.size(R.at(s,lane.id))==0,"FX still in chain")
  R.remove(s,id)
  local dest=R.at(s,pid).kids
  for j=1,R.size(lane) do
    local fx=dest[pos+j-1]
    assert(fx and fx.id==lane.kids[j].id and fx.parallel==0,"Check ungrouped FX order")
  end
  if s.root==id then s.root=nil end
end
function R.new(t)
  return {tr=t,track=r.GetTrackGUID(t),project=work.proj,mode="mix",zoom=1,trace=true,scroll={},collapsed={},
    meta={},params={},query="",macro=1,touched={},time=0}
end
function R.focus(s,id)
  local node=s.nodes[id]
  if not node or node.kind=="trim" or not R.inside(node,s.nodes[s.root]) then return end
  local lane=node.kind=="chain" and node or node.parent
  if node.id==s.root then lane=node.kids[1] end
  if not lane or lane.kind~="chain" or lane.parent.kind~="rack" then return end
  s.rid,s.lid=lane.parent.id,lane.id
  s.sel=node.parent==lane and node.id or R.size(lane)>0 and lane.kids[1].id or nil
  -- Only the view knows how many lanes and inserts fit in this dock.
  s.reveal=true;s.learn=nil;s.pick=nil
  local up=lane
  while up do s.collapsed[up.id]=nil;up=up.parent end
end
function R.enter(s,id)
  local n=s.nodes[id]
  if n and n.kind=="rack" and n.kids[1] then R.focus(s,n.kids[1].id);s.viewY=0 end
end
-- Keep the old path only through a refresh. Encoded addresses and sibling
-- positions change on every insert, undo or drag, even in other branches.
function R.cursor(s)
  return s.nodes and (s.nodes[s.sel] or s.nodes[s.lid])
end
function R.reconcile(s,previous)
  local root=s.nodes[s.root]
  if not root then return end
  local node=R.cursor(s)
  local lane=s.nodes[s.lid]
  if lane and lane.kind=="chain" and lane.parent==s.nodes[s.rid] and R.inside(lane,root)
      and ((not s.sel and R.size(lane)==0) or (node and node.parent==lane and node.kind~="trim")) then
    if previous and (previous.pos~=node.pos or previous.parent.pos~=node.parent.pos) then s.reveal=true end
    return
  end
  if s.pick then work:searchStop() end
  -- A moved insert follows its GUID, even when undo takes it out of a
  -- nested group. A deleted insert gives its place to its next neighbour.
  if node and node.kind~="chain" and node.kind~="trim" and node.parent.kind=="chain"
      and R.inside(node,root) then return R.focus(s,node.id) end
  while previous and previous.parent do
    local p=s.nodes[previous.parent.id]
    if p and R.inside(p,root) and (p.kind=="chain" or p.kind=="rack") then
      local sibling=p.kids[min(previous.pos,R.size(p))]
      return R.focus(s,sibling and sibling.id or p.id)
    end
    previous=previous.parent
  end
  R.enter(s,root.id)
end
function R.open(s,id)
  s.root=id
  local ok=pcall(function() R.read(s);R.verify(s) end)
  if not ok then
    if s.nodes and s.nodes[id] then R.editor(s,s.nodes[id]) end
    return R.note(s,"Check routing or Rack Output in REAPER")
  end
  R.load(s);R.enter(s,id)
  work:searchStop();work:clearDrop();work:stopSample();work:clearTempo()
  work.scope:close();work.rackNext=nil
  work.parkedRack=nil
  work.activeRack=s
end
function R.fromTrack(t,ids)
  local s=R.new(t)
  if #ids==1 and pcall(R.read,s) and s.nodes[ids[1]] and s.nodes[ids[1]].kind=="rack" then
    R.open(s,ids[1]);return
  end
  if R.change(s,"Group",function() s.root=R.group(s,"",ids,"FX Rack") end) then R.open(s,s.root) end
end

-- A range stays in signal order. Check the original slots and all the
-- serial boundaries that will be crossed before the first native write.
local function checkBlock(s,block,first,last)
  for j,id in ipairs(block.ids) do
    local n=R.at(s,id)
    assert(n.parent==s.tree and n.pos==block.first+j,"FX CHANGED / RESELECT")
  end
  local reason=R.groupBlock(s.tr,first,last-first)
  assert(not reason,reason)
end
function R.shiftBlock(t,block,gap)
  local first,last=block.first,block.first+#block.ids
  if gap>=first and gap<=last then return work:notice("NO CHANGE") end
  local s=R.new(t)
  return R.change(s,"Move FX range",function()
    checkBlock(s,block,min(first,gap),max(last,gap))
    for j,id in ipairs(block.ids) do
      R.move(s,id,"",gap>last and gap+1 or gap+j,false)
    end
  end)
end

-- A drop on the body of a rack has no fallback to an adjacent serial
-- gap. Resolve the branch before opening an undo block. Re-read all
-- encoded addresses inside the edit, including after each native move.
function R.dropInto(t,id,block,plugin)
  local s=R.new(t)
  s.root=id
  local version=r.GetProjectStateChangeCount(0)
  if not pcall(function() R.read(s);R.verify(s) end) then
    return R.note(s,"CHECK RACK ROUTING")
  end
  local rack=s.nodes[id]
  local lane=R.pickLane(s,rack)
  if not lane then return R.note(s,"DROP CANCELLED") end
  if not R.valid(s) or work:target()~=t or version~=r.GetProjectStateChangeCount(0) then
    return R.note(s,"FX CHANGED / DRAG AGAIN")
  end
  local ok=R.change(s,plugin and "Add FX to rack" or "Move FX into rack",function()
    local root,dest=R.at(s,id),R.at(s,lane.id)
    assert(root.parent==s.tree and dest.parent==root and dest.kind=="chain","CHECK RACK ROUTING")
    local reason=R.busBlock(t,dest)
    assert(not reason,reason)
    R.load(s)
    if plugin then
      R.insert(s,lane.id,R.size(dest)+1,plugin)
    else
      checkBlock(s,block,min(block.first,root.pos-1),max(block.first+#block.ids,root.pos))
      -- A plug-in preceding the group belongs before its current inserts.
      -- An append on MIX+ always lands before the output utility.
      local at=block.first<root.pos-1 and 0 or R.size(dest)
      for j,fx in ipairs(block.ids) do R.move(s,fx,lane.id,at+j,false) end
    end
  end)
  if ok then
    if plugin then work:rememberFX(plugin) end
    work:notice((plugin and "ADDED TO " or "MOVED TO ")..rack.name.." / "..lane.name)
    return true
  end
end
