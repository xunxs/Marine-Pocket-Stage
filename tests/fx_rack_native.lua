-- REAPER host regression. Only run in a disposable test profile with
-- marine_test_only.flag, Dummy Audio, stopped transport and a muted master.
-- MIX+ installs its JSFX in this profile, just as the confirmed UI action does.
local r=reaper
local project=r.EnumProjects(-1,"")
local resource=r.GetResourcePath()
assert(r.file_exists(resource.."/marine_test_only.flag"),"Test profile required")
assert(r.GetPlayState()==0 and select(2,r.GetAudioDeviceInfo("MODE"))=="Dummy Audio")
assert(r.GetMediaTrackInfo_Value(r.GetMasterTrack(0),"B_MUTE")>0)
local folder=assert(debug.getinfo(1,"S").source:match("^@(.+[/\\])")).."../src/panel/fx_rack/"
local function noop() end
local work={proj=project,searchStop=noop,clearDrop=noop,stopSample=noop,clearTempo=noop,
  scope={close=noop},notice=noop,same=function() return r.EnumProjects(-1,"")==project end,
  validTrack=function(_,tr) return r.ValidatePtr2(project,tr,"MediaTrack*") end}
work.readModel=assert(loadfile(folder.."../read_model.lua"))()
work.writeModel=assert(loadfile(folder.."../write_model.lua"))()
local env=setmetatable({r=r,work=work,min=math.min,max=math.max,floor=math.floor,abs=math.abs,
  clamp=function(v,a,b) return math.max(a,math.min(b,v)) end},{__index=_G})
for _,name in ipairs({"engine","controls","links","design","presets"}) do
  assert(loadfile(folder..name..".lua","t",env))()
end
local R=work.fxRack
local tracks=r.CountTracks(0)
r.InsertTrackAtIndex(tracks,true)
local tr=assert(r.GetTrack(0,tracks))
local function check()
  local s=R.new(tr)
  local install=R.install
  R.install=function() error("Unexpected custom FX dependency") end
  assert(R.change(s,"Test group",function() s.root=R.group(s,"",{},"Bass") end))
  R.open(s,s.root)
  local function lanes()
    R.read(s)
    R.verify(s)
    assert(r.CountTracks(0)==tracks+1)
    return s.nodes[s.root].kids
  end
  local main=lanes()[1]
  local _,wet=R.wet(s,main)
  assert(r.TrackFX_SetParamNormalized(tr,main.idx,wet,.5))
  local prev=r.Undo_CanUndo2(0)
  assert(not R.structure(s,1))
  assert(#lanes()==1 and R.wet(s,main)==.5 and r.Undo_CanUndo2(0)==prev)
  assert(r.TrackFX_SetParamNormalized(tr,main.idx,wet,1))
  assert(R.structure(s,2))
  local list=lanes()
  assert(#list==3 and list[1].id==main.id)
  for i,name in ipairs({"Sub","Punch","Air"}) do
    local lane=list[i]
    assert(lane.name==name and not lane.trim and #lane.kids==0)
    assert(R.wet(s,lane)==(i==1 and 1 or 0))
  end
  assert(not R.change(s,"Simulate interruption",function()
    R.lane(s,s.root,"Incomplete",true)
    error("Expected failure")
  end))
  assert(#lanes()==3)
  s.drag={bind=assert(R.binding(s,lanes()[2],wet)),label="Set branch level"}
  R.apply(s,s.drag,.25)
  R.endDrag(s)
  assert(R.wet(s,lanes()[2])==.25)
  R.close(s)
  R.open(s,s.root)
  R.install=install
  assert(R.enableMixer(s,s.root))
  local mixed=lanes()
  assert(mixed[1].trim and R.wet(s,mixed[2])==.25)
  assert(r.TrackFX_GetParam(tr,mixed[3].trim.idx,2)==1)
  assert(r.Undo_CanUndo2(0)=="MARINE Rack / Add Rack Output JSFX")
  r.Undo_DoUndo2(0)
  local restored=lanes()
  assert(not restored[1].trim,"MIX+ instance survived undo")
  assert(R.wet(s,restored[2])==.25,"Edited branch level lost on undo")
  assert(R.wet(s,restored[3])==0,"Silent branch enabled on undo")
  assert(r.Undo_CanUndo2(0)=="MARINE Rack / Set branch level")
  r.Undo_DoUndo2(0)
  assert(R.wet(s,lanes()[2])==0,"Level change has no independent undo step")
  local quiet=lanes()[2]
  assert(R.monitor(s,quiet.id,true) and R.wet(s,quiet)==.25)
  R.unlisten(s)
  assert(R.wet(s,quiet)==0)
  local mode=r.GetTrackAutomationMode(tr)
  r.SetTrackAutomationMode(tr,3)
  assert(not R.monitor(s,quiet.id,true) and R.wet(s,quiet)==0)
  r.SetTrackAutomationMode(tr,mode)
  R.close(s)

  -- All four working recipes are native Containers, never MIX+ installs.
  R.install=function() error("Unexpected mixer install") end
  for kind,wetPair in ipairs({{1,1},{.75,.25},{.5,.5},{1,1}}) do
    s=R.new(tr)
    assert(R.change(s,"New test",function() s.root=R.group(s,"",{},"Design") end))
    R.open(s,s.root)
    assert(R.recipe(s,kind))
    local a,b=table.unpack(lanes())
    assert(not a.trim and not b.trim and R.wet(s,a)==wetPair[1] and R.wet(s,b)==wetPair[2])
    if kind==1 then
      for _,node in ipairs({a.kids[1],b.kids[1]}) do
        assert(r.TrackFX_GetParam(tr,node.idx,0)==120 and r.TrackFX_GetParam(tr,node.idx,1)==120)
      end
      assert(r.TrackFX_GetPinMappings(tr,b.kids[1].idx,1,4)==1)
    end
    assert(R.monitor(s,b.id,true,3))
    assert(R.wet(s,a)==0)
    R.monitorTick(s,0,1,1,r.time_precise())
    assert(not s.monitor and R.wet(s,a)==wetPair[1])
    assert(R.monitor(s,a.id,false))
    assert(R.wet(s,b)==0)
    R.back(s)
    assert(R.wet(s,b)==wetPair[2])
    if kind==2 then
      local sat=b.kids[1]
      assert(R.compare(s,b.id,"A") and R.compare(s,a.id,"A"))
      assert(r.TrackFX_SetParam(tr,sat.idx,0,21))
      assert(R.compare(s,b.id,"B") and R.compare(s,b.id,"A"))
      assert(r.TrackFX_GetParam(tr,sat.idx,0)==80 and R.compare(s,b.id,"B"))
      assert(r.TrackFX_GetParam(tr,sat.idx,0)==21)
      work.ask=function() return "Punch | 空间; 50%" end
      assert(R.annotate(s,b))
      s.notes[s.root]={layout="Dry | Drive",design="鼓; bass"}
      local _,k=R.wet(s,b)
      R.mapParam(s,assert(R.binding(s,sat,0)),1,0,1)
      R.mapParam(s,assert(R.binding(s,b,k)),1,1,0)
      local target=s.macros[1].targets[1]
      assert(R.targetEdit(s,1,target) and R.targetEdit(s,1,target,2))
      R.mapParam(s,target,1,.5,.8)
      local sub={root=s.root,nodes=s.nodes,order=s.order}
      R.decode(sub,R.encode(s,true),true)
      assert(sub.notes[s.root].design=="鼓; bass" and sub.roles[b.id]==work.ask())
      assert(sub.macros[1].targets[2].role==work.ask() and sub.macros[1].targets[2].lo==.5)
      assert(R.recipe(s,4) and s.rid~=s.root)
      assert(not R.compare(s,b.id,"B"),"Must reject stale snapshots")
    end
    R.close(s)
  end
end
local ok,err=xpcall(check,debug.traceback)
if work:validTrack(tr) then r.DeleteTrack(tr) end
assert(ok,err)
assert(r.CountTracks(0)==tracks)
return "PASS: native rack, templates, refusal, audio recipes, monitor, A/B, metadata, MIX+ and undo"
