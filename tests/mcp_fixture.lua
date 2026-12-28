-- Isolated QA only. Never included in a user-facing build.
local r=reaper
local root=r.GetResourcePath():gsub("\\","/").."/"
if not root:match("/build/MCP%-qa%-[^/]+/Profile/$") then return end
local function log(s)
  local f=assert(io.open(root.."qa.log","a"));f:write(s.."\n");f:close()
end
local function action(id)
  local n=r.NamedCommandLookup("_MARINE_MCP_"..id)
  assert(n>0,"missing action "..id)
  r.Main_OnCommand(n,0)
end
local function state()
  return table.concat({r.GetProjectStateChangeCount(0),r.IsProjectDirty(0),
    r.Undo_CanUndo2(0) or "-",r.Undo_CanRedo2(0) or "-",r.GetPlayState(),
    r.GetTrackNumSends(r.GetTrack(0,1),0),r.GetMediaTrackInfo_Value(r.GetTrack(0,4),"I_NCHAN"),
    r.CountSelectedTracks(0),r.GetCursorPosition(),r.GetHZoomLevel()},"|")
end
-- Step the assembled deck at known input times. Only gfx input, layout and
-- scheduling are synthetic. Both Actions use the same real project/undo stack.
local stripFrame
local function strip(cmd)
  if not stripFrame then
    local tick,now=nil,r.time_precise()
    local g=setmetatable({w=926,h=260,mouse_x=-1,mouse_y=233,mouse_cap=0,mouse_wheel=0,
      getchar=function(k) return k==65537 and 7 or 0 end},{__index=gfx,__newindex=gfx})
    local host=setmetatable({time_precise=function() return now end,
      defer=function(f) tick=f end,ShowConsoleMsg=function(s) error(s) end},{__index=r})
    local env=setmetatable({gfx=g,reaper=host},{__index=_G})
    assert(loadfile(root.."Scripts/strip_qa.lua","t",env))()
    stripFrame=function(x,cap,wheel,ms)
      g.mouse_x,g.mouse_cap,g.mouse_wheel=x,cap,wheel
      now=now+ms/1000
      tick()
    end
    stripFrame(-1,0,0,50)
  end
  if cmd=="strip undo" then
    assert((r.Undo_CanUndo2(0) or ""):match("^MARINE %- "))
    assert(r.Undo_DoUndo2(0)~=0)
  elseif cmd~="strip read" then
    for x,cap,wheel,ms in cmd:gmatch("(%-?%d+),(%d+),(%-?%d+),(%d+)") do
      stripFrame(tonumber(x),tonumber(cap),tonumber(wheel),tonumber(ms))
    end
  end
  local t=r.GetTrack(0,6)
  return string.format("%.12f %.12f",r.GetMediaTrackInfo_Value(t,"D_VOL"),r.GetMediaTrackInfo_Value(t,"D_PAN"))
end
local function run(cmd)
  if cmd=="state" then return state()
  elseif cmd=="a1Paths" then return r.GetResourcePath().."|"..select(2,r.EnumProjects(-1,""))
  elseif cmd:match("^a1 ") then
    return assert(loadfile(root.."../../../tests/mcp_envelope_identity.lua"))(cmd:sub(4))
  elseif cmd=="firstDir" then
    assert(select(2,r.EnumProjects(-1,""))=="")
    local dir=r.GetResourcePath()
    assert(r.GetSetProjectInfo_String(0,"RECORD_PATH",dir,true))
    assert(r.GetProjectPathEx(0)==dir)
  elseif cmd=="badSource" then
    assert(r.CountTracks(0)==1)
    r.InsertTrackAtIndex(1,false)
    local t=r.GetTrack(0,1)
    r.GetSetMediaTrackInfo_String(t,"P_NAME","Low strings",true)
    r.CreateNewMIDIItemInProj(t,0,1,false)
    local it=r.AddMediaItemToTrack(t)
    r.SetMediaItemPosition(it,1.5,false)
    r.SetMediaItemLength(it,1,false)
    local take=r.AddTakeToMediaItem(it)
    r.GetSetMediaItemTakeInfo_String(take,"P_NAME","Cellos",true)
  elseif cmd=="bind" then action("READ")
  elseif cmd=="review" then action("REVIEW")
  elseif cmd=="auto" then action("AUTO")
  elseif cmd=="autoState" then return tostring(r.GetToggleCommandState(r.NamedCommandLookup("_MARINE_MCP_AUTO")))
  elseif cmd=="midiBatch" then
    assert(r.CountTracks(0)==0)
    r.InsertTrackAtIndex(0,false)
    local t=r.GetTrack(0,0)
    for i=0,999 do
      local it=assert(r.CreateNewMIDIItemInProj(t,i,i+.5,false))
      assert(r.SetMediaItemInfo_Value(it,"B_LOOPSRC",0))
    end
    assert(r.CountMediaItems(0)==1000)
    r.Undo_OnStateChangeEx2(0,"Fixture: 1000 independent MIDI items",-1,-1)
  elseif cmd=="mixPlus" then
    -- Use the deck's own nested containers and installer in this QA profile.
    local panel=root.."../../../src/panel/"
    local proj=r.EnumProjects(-1,"")
    local work={proj=proj,readModel=assert(loadfile(panel.."read_model.lua"))(),
      same=function() return r.EnumProjects(-1,"")==proj end,
      validTrack=function(_,t) return r.ValidatePtr2(proj,t,"MediaTrack*") end,
      notice=function(_,msg) error(msg) end}
    local env=setmetatable({r=r,work=work},{__index=_G})
    assert(loadfile(panel.."fx_rack/engine.lua","t",env))()
    local kick=r.GetTrack(0,1)
    local R=work.fxRack
    local s=R.new(kick)
    assert(R.change(s,"QA",function() s.root=R.group(s,"",{},"Test") end))
    assert(R.enableMixer(s,s.root))
    local i=R.at(s,s.root).kids[1].trim.idx
    assert(r.TrackFX_SetParam(kick,i,0,-6))
    r.TrackFX_EndParamEdit(kick,i,0)
    local ok,id=r.TrackFX_GetNamedConfigParm(kick,i,"fx_ident")
    assert(ok)
    return id
  elseif cmd=="renderSetup" then
    local kick,folder,master=r.GetTrack(0,1),r.GetTrack(0,0),r.GetMasterTrack(0)
    r.SetMediaTrackInfo_Value(master,"B_MUTE",0)
    r.SetMediaTrackInfo_Value(kick,"D_VOL",.5)
    r.SetMediaTrackInfo_Value(r.GetTrack(0,3),"B_MUTE",1)
    for _,t in ipairs({kick,folder,master}) do
      assert(r.TrackFX_AddByName(t,"JS: utility/volume",false,-1)==0)
      assert(r.TrackFX_SetParam(t,0,0,t==kick and 6 or -6))
      r.TrackFX_EndParamEdit(t,0,0)
    end
    r.Main_SaveProject(0,false)
  elseif cmd=="addCC" or cmd=="checkCC" then
    local take=r.GetActiveTake(r.GetTrackMediaItem(r.GetTrack(0,r.CountTracks(0)-1),0))
    assert(r.TakeIsMIDI(take))
    if cmd=="addCC" then
      assert(r.MIDI_InsertCC(take,false,false,120,176,0,11,83))
      assert(r.MIDI_InsertTextSysexEvt(take,false,false,240,1,"retain"))
      r.MIDI_Sort(take)
      r.Undo_OnStateChangeEx("Fixture CC",4,-1)
    end
    local ok,_,_,pos,msg,chan,cc,value=r.MIDI_GetCC(take,0)
    assert(ok and pos==120 and msg==176 and chan==0 and cc==11 and value==83)
    local valid,_,_,time,kind,text=r.MIDI_GetTextSysexEvt(take,0)
    assert(valid and time==240 and kind==1 and text=="retain")
  elseif cmd=="midi" then
    assert(r.CreateNewMIDIItemInProj(r.GetTrack(0,6),0,4,false))
    r.Main_SaveProject(0,false)
  elseif cmd=="fader" or cmd=="resetFader" then
    local t=r.GetTrack(0,3)
    r.SetMediaTrackInfo_Value(t,"D_VOL",cmd=="fader" and .5 or 1)
    r.TrackFX_SetEnabled(t,1,cmd=="resetFader")
  elseif cmd:match("^labParam %d+$") or cmd:match("^moveLabParam %d+$") then
    local t=r.GetTrack(0,r.CountTracks(0)-1)
    local j=tonumber(cmd:match("(%d+)$"))
    assert(r.TrackFX_GetCount(t)==1 and j<r.TrackFX_GetNumParams(t,0))
    if cmd:match("^move") then
      local v=r.TrackFX_GetParamNormalized(t,0,j)
      assert(r.TrackFX_SetParamNormalized(t,0,j,v>.5 and .2 or .8))
      r.TrackFX_EndParamEdit(t,0,j)
      assert(math.abs(r.TrackFX_GetParamNormalized(t,0,j)-v)>.1)
    end
    return string.format("%.17g %.17g",r.GetMediaTrackInfo_Value(t,"D_VOL"),r.TrackFX_GetParamNormalized(t,0,j))
  elseif cmd=="gainEnvelope" then
    r.SetOnlyTrackSelected(r.GetTrack(0,1))
    r.Main_OnCommand(40406,0)
  elseif cmd=="fraction" then
    r.SetMediaTrackInfo_Value(r.GetTrack(0,1),"D_VOL",10^(-2.9/20))
  elseif cmd=="loudSource" then
    local item=r.GetTrackMediaItem(r.GetTrack(0,1),0)
    r.SetMediaItemInfo_Value(item,"D_VOL",3.5)
    r.UpdateItemInProject(item)
  elseif cmd=="changeSource" then
    local item=r.GetTrackMediaItem(r.GetTrack(0,1),0)
    r.SetMediaItemInfo_Value(item,"D_VOL",.5)
    r.UpdateItemInProject(item)
  elseif cmd=="fxSetup" then
    local t=r.GetTrack(0,4)
    assert(r.TrackFX_AddByName(t,"Container",false,-1)==0)
    for j,name in ipairs({"ReaComp","ReaEQ"}) do
      local index=0x2000000+1+2*j
      assert(r.TrackFX_AddByName(t,name,false,-1000-index)>=0)
      assert(r.TrackFX_SetNamedConfigParm(t,index,"renamed_name","Lead"))
    end
    for i=7,math.min(38,r.CountTracks(0)-1) do assert(r.TrackFX_AddByName(r.GetTrack(0,i),"ReaEQ",false,-1)>=0) end
    r.Main_SaveProject(0,false)
  elseif cmd=="nativeRack" then
    return dofile(root.."../../../tests/fx_rack_native.lua")
  elseif cmd=="fxManual" or cmd=="fxRestore" then
    assert(r.TrackFX_SetParamNormalized(r.GetTrack(0,4),0x2000003,0,cmd=="fxManual" and .3 or .5))
    r.TrackFX_EndParamEdit(r.GetTrack(0,4),0x2000003,0)
  elseif cmd=="fxParent" then
    local t=r.GetTrack(0,4)
    r.TrackFX_SetEnabled(t,0,not r.TrackFX_GetEnabled(t,0))
  elseif cmd=="fxOffline" or cmd=="fxOnline" then
    r.TrackFX_SetOffline(r.GetTrack(0,3),1,cmd=="fxOffline")
  elseif cmd=="fxEnvelope" then
    assert(r.GetFXEnvelope(r.GetTrack(0,4),0x2000003,0,true))
  elseif cmd=="fxMove" then
    local t=r.GetTrack(0,4)
    r.TrackFX_CopyToTrack(t,0x2000005,t,0x2000003,true)
  elseif cmd=="fxReplace" then
    local t=r.GetTrack(0,3)
    assert(r.TrackFX_Delete(t,1))
    assert(r.TrackFX_AddByName(t,"ReaComp",false,-1)==1)
    assert(r.TrackFX_SetNamedConfigParm(t,1,"renamed_name","Lead"))
  elseif cmd=="undoBatch" then
    assert((r.Undo_CanUndo2(0) or ""):match("^MARINE MCP"))
    assert(r.Undo_DoUndo2(0)~=0)
  elseif cmd=="orch4" then r.SetMediaTrackInfo_Value(r.GetTrack(0,4),"I_NCHAN",4)
  elseif cmd=="orch2" then r.SetMediaTrackInfo_Value(r.GetTrack(0,4),"I_NCHAN",2)
  elseif cmd=="rename" then r.GetSetMediaTrackInfo_String(r.GetTrack(0,4),"P_NAME","Manual",true)
  elseif cmd=="restore" then r.GetSetMediaTrackInfo_String(r.GetTrack(0,4),"P_NAME","Orchestra",true)
  elseif cmd=="facts" then
    local t=r.GetTrack(0,4)
    local _,s=r.GetSetMediaTrackInfo_String(t,"P_NAME","",false)
    return table.concat({r.CountTracks(0),s,r.GetTrackNumSends(r.GetTrack(0,1),0),
      math.floor(r.GetMediaTrackInfo_Value(t,"I_NCHAN"))},"|")
  elseif cmd=="timer" then action("TIMER")
  elseif cmd=="example" then action("EXAMPLE")
  elseif cmd=="status" then action("STATUS")
  elseif cmd=="deck" then
    local id=r.NamedCommandLookup("_MARINEPOCKETSTAGE")
    assert(id>0,"missing deck")
    r.Main_OnCommand(id,0)
  elseif cmd=="deckstate" then
    return "running="..r.GetExtState("MarinePocketStage","deckRunning").." hidden="..r.GetExtState("MarinePocketStage","deckHidden")
  elseif cmd=="select" then r.SetOnlyTrackSelected(r.GetTrack(0,6))
  elseif cmd=="zoom" then r.adjustZoom(1,0,true,-1)
  elseif cmd=="level" then r.SetMediaTrackInfo_Value(r.GetTrack(0,6),"D_VOL",.61)
  elseif cmd:match("^strip ") then return strip(cmd)
  elseif cmd=="channels" then r.SetMediaTrackInfo_Value(r.GetTrack(0,3),"I_NCHAN",6)
  elseif cmd=="send" then r.SetTrackSendInfo_Value(r.GetTrack(0,1),0,0,"I_DSTCHAN",4)
  elseif cmd=="play" then r.OnPlayButton()
  elseif cmd=="stop" then r.OnStopButton()
  elseif cmd=="tab" then r.Main_OnCommand(40859,0)
  elseif cmd=="back" then r.SelectProjectInstance(r.EnumProjects(0,""))
  elseif cmd=="save" then r.Main_SaveProject(0,false)
  elseif cmd=="mark" then r.Undo_OnStateChangeEx("Fixture routing edit",1,-1)
  elseif cmd=="reorder" then
    r.SetOnlyTrackSelected(r.GetTrack(0,7))
    r.ReorderSelectedTracks(0,0)
  elseif cmd=="load" then r.Main_openProject((root:gsub("Profile/$","lab.rpp")))
  elseif cmd=="stall" or cmd=="stallExit" then
    local untilTime=r.time_precise()+.5
    log("stalling "..cmd)
    while r.time_precise()<untilTime do end
    if cmd=="stall" then action("READ") else r.Main_OnCommand(40004,0) end
  elseif cmd=="empty" then
    local n=r.AddRemoveReaScript(true,0,root.."Scripts/MarineMCP/Read.lua",true)
    r.Main_OnCommand(n,0)
  elseif cmd=="exit" then r.defer(function()r.Main_OnCommand(40004,0)end)
  else error("bad test request") end
  return "ok"
end
local last=""
local function tick()
  local f=io.open(root.."qa.cmd","r")
  if f then
    local line=f:read("*l");f:close()
    if line and line~=last then
      last=line
      local ok,s=pcall(run,line:match("^%d+ (.*)"))
      log(line.." "..(ok and s or "ERR "..tostring(s)))
    end
  end
  r.defer(tick)
end
local function start()
  local _,path=r.EnumProjects(-1,"")
  if not (path=="" and r.file_exists(root.."unsaved-fixture")) and
      path:gsub("\\","/")~=root:gsub("/Profile/$","/lab.rpp") then
    r.defer(start);return
  end
  if r.CountTracks(0)==0 or r.file_exists(root.."no-fixture") then
    log("ready "..r.GetAppVersion().." clean")
    tick()
    return
  end
  if r.CountTracks(0)<7 then
    r.defer(start);return
  end
  -- Two distinct peers for a multi-page stdio query in the QA project only.
  local woodwinds=r.GetTrack(0,6)
  assert(r.CreateTrackSend(woodwinds,r.GetTrack(0,0))>=0)
  assert(r.CreateTrackSend(woodwinds,r.GetTrack(0,1))>=0)
  local t=r.GetTrack(0,3)
  local fx=r.TrackFX_AddByName(t,"ReaEQ",false,-1)
  if fx>=0 then
    r.TrackFX_SetEnabled(t,fx,false)
    r.TrackFX_SetNamedConfigParm(t,fx,"renamed_name","Lead")
    local compressor=r.TrackFX_AddByName(t,"ReaComp",false,-1)
    if compressor>=0 then r.TrackFX_SetNamedConfigParm(t,compressor,"renamed_name","Lead") end
  end
  r.Main_SaveProject(0,false)
  log("ready "..r.GetAppVersion().." fx="..fx.." id="..r.NamedCommandLookup("_MARINE_MCP_READ"))
  tick()
end
r.defer(start)
