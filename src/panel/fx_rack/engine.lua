-- A rack is a REAPER container. Its children are parallel containers with
-- ordinary serial inserts and one stereo output stage each. No background
-- Lua is needed for the saved mix, including a muted single chain.
--
-- Architectural boundary: this file is an inspector/controller for REAPER's
-- native FX graph. It does not host plug-ins, render audio, or keep a second
-- routing graph. The small Rack Output JSFX is only a transparent stereo
-- gain/balance/mute/solo stage needed for native parallel-chain controls.
-- Every structural edit below is written to the track's native Container
-- state and remains editable in REAPER's own FX window after MARINE closes.
local R={prefix="MPS Rack - ",branch="MPS Chain - ",file="MarinePocketStage/RackOutput_v1.jsfx"}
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
local function get(t,i,k)
  local ok,v=r.TrackFX_GetNamedConfigParm(t,i,k)
  if ok then return v end
  return nil
end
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
  local t=s.tr
  local root={idx=-1,id="",name="",path="",kids={},base=0x2000000,step=1}
  s.tree,s.nodes,s.order=root,{},{}
  local function visit(parent,level)
    local n=parent==root and r.TrackFX_GetCount(t) or tonumber(get(t,parent.idx,"container_count"))
    if not n then return end
    assert(level<48 and n<8192,"FX hierarchy too large")
    parent.kids={}
    for j=1,n do
      local i=parent==root and j-1 or tonumber(get(t,parent.idx,"container_item."..(j-1)))
      assert(i,"FX hierarchy changed")
      local id=r.TrackFX_GetFXGUID(t,i)
      assert(id and id~="" and not s.nodes[id],"FX identity unavailable")
      local _,title=r.TrackFX_GetFXName(t,i,"")
      local alias=get(t,i,"renamed_name") or ""
      local name=alias~="" and alias or title or "FX"
      local kind=alias:sub(1,#R.prefix)==R.prefix and "rack" or
                 alias:sub(1,#R.branch)==R.branch and "chain" or "fx"
      if kind=="rack" then name=name:sub(#R.prefix+1)
      elseif kind=="chain" then name=name:sub(#R.branch+1)
      else name=name:gsub("^[%w]+:%s*",""):gsub("%s+%([^()]+%)$","") end
      local ident=get(t,i,"fx_ident") or ""
      if ident:gsub("\\","/"):find(R.file,1,true) then kind="trim" end
      local base=parent.base+j*parent.step
      local node={idx=i,id=id,pos=j,parent=parent,name=name,kind=kind,title=title or name,ident=ident,
        path=parent.path=="" and name or parent.path.." / "..name,base=base,step=parent.step*(n+1),
        parallel=tonumber(get(t,i,"parallel")) or 0}
      parent.kids[j]=node;s.nodes[id]=node;s.order[#s.order+1]=node
      visit(node,level+1)
      if not node.kids and (kind=="rack" or kind=="chain") then node.kind="fx" end
      if kind=="chain" and node.kids then
        local last=node.kids[#node.kids]
        if last and last.kind=="trim" then node.trim=last end
      end
    end
  end
  visit(root,1)
  s.version=r.GetProjectStateChangeCount(0)
  s.nextCheck=r.time_precise()+.35
  return root
end
function R.at(s,id)
  return assert(id=="" and s.tree or s.nodes[id],"FX changed")
end
function R.inside(n,parent)
  while n do if n==parent then return true end;n=n.parent end
end
function R.size(lane) return #lane.kids-(lane.trim and 1 or 0) end
function R.verify(s)
  local rack=R.at(s,s.root)
  assert(rack.kind=="rack" and #rack.kids>0,"Rack unavailable")
  for _,n in ipairs(s.order) do
    if R.inside(n,rack) then
      if n.kind=="rack" then
        for j,l in ipairs(n.kids) do
          assert(l.kind=="chain" and l.trim and l.parallel==(j==1 and 0 or 1),"Check parallel routing in REAPER")
          assert(r.TrackFX_GetEnabled(s.tr,l.trim.idx) and not r.TrackFX_GetOffline(s.tr,l.trim.idx),"Check Rack Output")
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
function R.insert(s,pid,pos,name)
  local p=R.at(s,pid)
  local n=#p.kids
  local idx=address(p,pos)
  assert(r.TrackFX_AddByName(s.tr,name,false,-1000-idx)>=0,"Cannot load "..name)
  R.read(s)
  local after=R.at(s,pid)
  assert(#after.kids==n+1,"Insert failed")
  return after.kids[pos]
end
function R.move(s,id,pid,pos,copy)
  local p,n=R.at(s,pid),R.at(s,id)
  assert(not R.inside(p,n),"Cannot move into itself")
  local same=p==n.parent
  local count=#p.kids
  if same and not copy and (pos==n.pos or pos==n.pos+1) then return id end
  if same and not copy and pos>n.pos then pos=pos-1 end
  local addr=address(p,pos)
  r.TrackFX_CopyToTrack(s.tr,n.idx,s.tr,addr,not copy)
  R.read(s)
  local list=R.at(s,pid).kids
  assert(#list==count+((copy or not same) and 1 or 0),"Move failed")
  assert(list[pos] and (copy and list[pos].id~=id or not copy and list[pos].id==id),"Check FX order")
  return list[pos].id
end
function R.change(s,what,fn)
  if not R.valid(s) or r.GetPlayState()&4~=0 then R.note(s,"Track changed or recording");return false end
  local label="MARINE Rack / "..what
  local version=r.GetProjectStateChangeCount(0)
  local old=s.root
  r.Undo_BeginBlock2(0)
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
  local changed=r.GetProjectStateChangeCount(0)~=version
  local action=ok and label or label.." (incomplete)"
  r.Undo_EndBlock2(0,action,-1)
  if not ok then
    if changed and r.Undo_CanUndo2(0)==action then r.Undo_DoUndo2(0) end
    s.root=old;s.version=nil;s.saved=nil
    R.note(s,tostring(reason):match(":%d+: (.*)") or tostring(reason))
    return false
  end
  work.rackNext=nil
  return true
end
function R.rename(s,n,name)
  assert(name and name~="" and not name:find("[%c]"),"Invalid name")
  set(s.tr,n.idx,"renamed_name",(n.kind=="chain" and R.branch or n.kind=="rack" and R.prefix or "")..name)
end
function R.lane(s,rid,name,muted)
  local parent=R.at(s,rid)
  local j=#parent.kids+1
  local lane=R.insert(s,rid,j,"Container")
  lane.kind="chain"
  R.rename(s,lane,name)
  local trim=R.insert(s,lane.id,1,"JS: "..R.file)
  assert(trim.kind=="trim","Rack Output not found")
  if muted then assert(r.TrackFX_SetParam(s.tr,trim.idx,2,1)) end
  local solo=false
  for _,l in ipairs(R.at(s,rid).kids) do
    if l.trim and r.TrackFX_GetParam(s.tr,l.trim.idx,3)>.5 then solo=true end
  end
  if solo then assert(r.TrackFX_SetParam(s.tr,trim.idx,4,1)) end
  if j>1 then
    set(s.tr,R.at(s,lane.id).idx,"parallel",1)
    assert(r.TrackFX_SetParam(s.tr,trim.idx,0,-6),"Safe parallel gain")
  end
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
  local made={}
  if not R.change(s,"Create structure",function()
    local rid=R.at(s,s.rid or s.root).id
    for _,name in ipairs(names) do made[#made+1]=R.lane(s,rid,name,false) end
  end) then return false end
  if made[#made] then R.focus(s,made[#made]) end
  R.note(s,table.concat(names," / ").." structure ready")
  return true
end
function R.group(s,pid,items,name)
  local p=R.at(s,pid)
  local pos=items[1] and R.at(s,items[1]).pos or R.size(p)+1
  for k,id in ipairs(items) do
    local n=R.at(s,id)
    assert(n.parent==p and n.pos==pos+k-1 and n.parallel==0 and n.kind~="trim","Select adjacent serial FX")
    local after=p.kids[n.pos+1]
    assert(not after or after.parallel==0,"Parallel boundary")
    assert(not r.TrackFX_GetOffline(s.tr,n.idx),"Offline FX")
    if n.kids then assert(n.kind=="rack","Use native controls for custom containers") end
    if r.TrackFX_GetIOSize then
      local _,ins,outs=r.TrackFX_GetIOSize(s.tr,n.idx)
      assert(outs<=2 and (ins<=2 or r.GetMediaTrackInfo_Value(s.tr,"I_NCHAN")==2),"Check multichannel pins before grouping")
    end
  end
  assert(R.install(),"Cannot install Rack Output")
  local group=R.insert(s,pid,pos,"Container")
  group.kind="rack"
  R.rename(s,group,name)
  local lid=R.lane(s,group.id,"Main",false)
  for i,id in ipairs(items) do R.move(s,id,lid,i,false) end
  return group.id,lid
end
function R.remove(s,id)
  local n=R.at(s,id)
  assert(n.kind~="trim" and r.TrackFX_Delete(s.tr,n.idx),"Cannot remove FX")
  R.read(s)
end
function R.gates(s,rid)
  local lanes=R.at(s,rid).kids
  local any=false
  for _,l in ipairs(lanes) do if r.TrackFX_GetParam(s.tr,l.trim.idx,3)>.5 then any=true end end
  for j,l in ipairs(lanes) do
    set(s.tr,l.idx,"parallel",j>1 and 1 or 0)
    local solo=r.TrackFX_GetParam(s.tr,l.trim.idx,3)>.5
    assert(r.TrackFX_SetParam(s.tr,l.trim.idx,4,any and not solo and 1 or 0))
  end
end
function R.dissolve(s,id)
  local n=R.at(s,id)
  assert(n.kind=="rack" and #n.kids==1,"Only single-chain racks can be ungrouped")
  local lane=n.kids[1]
  local pid,pos=n.parent.id,n.pos
  for j=R.size(lane),1,-1 do
    R.move(s,lane.kids[j].id,pid,pos+1,false)
  end
  R.remove(s,id)
  if s.root==id then s.root=nil end
end
function R.new(t)
  return {tr=t,track=r.GetTrackGUID(t),project=work.proj,mode="mix",zoom=1,trace=true,scroll={},collapsed={},
    meta={},params={},query="",macro=1,touched={},time=0}
end
function R.focus(s,id)
  local node=s.nodes[id]
  if not node then return end
  local lane=node.kind=="chain" and node or node.parent
  if node.id==s.root then lane=node.kids[1] end
  if not lane or lane.kind~="chain" then return end
  s.rid,s.lid=lane.parent.id,lane.id
  s.sel=node.parent==lane and node.id or R.size(lane)>0 and lane.kids[1].id or nil
  s.scroll.mix=max(0,(s.sel and s.nodes[s.sel].pos or 1)-3)
  s.scroll.lanes=max(0,lane.pos-3)
  s.reveal=true;s.learn=nil;s.pick=nil
  local up=lane
  while up do s.collapsed[up.id]=nil;up=up.parent end
end
function R.enter(s,id)
  local n=s.nodes[id]
  if n and n.kind=="rack" and n.kids[1] then R.focus(s,n.kids[1].id) end
end
function R.open(s,id)
  s.root=id
  local ok=pcall(function() R.read(s);R.verify(s) end)
  if not ok then return R.note(s,"Check rack routing / Rack Output in REAPER") end
  R.load(s);R.enter(s,id)
  work:searchStop();work:clearDrop();work:stopSample();work:clearTempo()
  work.scope:close();work.rackNext=nil
  work.activeRack=s
end
function R.fromTrack(t,ids)
  local s=R.new(t)
  if #ids==1 and pcall(R.read,s) and s.nodes[ids[1]] and s.nodes[ids[1]].kind=="rack" then
    R.open(s,ids[1]);return
  end
  if R.change(s,"Group",function() s.root=R.group(s,"",ids,"FX Rack") end) then R.open(s,s.root) end
end
