-- Standalone startup for check_b1_host.py. Only in a fresh build/MCP-qa-*/Profile.
local r=reaper
local root=r.GetResourcePath():gsub("\\","/").."/"
local project=root:gsub("/Profile/$","/lab.rpp")
if not root:match("/build/MCP%-qa%-[^/]+/Profile/$") then return end
local function bound()
  return select(2,r.EnumProjects(-1,"")):gsub("\\","/")==project
    and r.get_ini_file():gsub("\\","/")==root.."reaper.ini"
end
local function log(s)
  local f=assert(io.open(root.."qa.log","a"));f:write(s.."\n");f:close()
end
local panel,frame,plan,serial={},nil,nil,0
local input
local function deck()
  r.SetExtState("MarinePocketStage4","rackLayout","columns",false)
  local tick,now=nil,r.time_precise()
  local g=setmetatable({
    mouse_x=-1,mouse_y=-1,mouse_wheel=0,
    init=function() gfx.init("B1 TRACKS",1280,791,0,-5100,-3300) end,
    dock=function() return 513 end,
    showmenu=function() error("unexpected menu") end,
    getchar=function(k) return k==65537 and 7 or 0 end
  },{__index=gfx,__newindex=gfx})
  input=g
  local host=setmetatable({time_precise=function() return now end,
    defer=function(f) tick=f end,ShowConsoleMsg=function(s) error(s) end},{__index=r})
  local env=setmetatable({gfx=g,reaper=host,B1=panel},{__index=_G})
  assert(loadfile(root.."Scripts/b1_panel.lua","t",env))()
  frame=function()
    now=now+.1
    tick()
  end
  frame();frame()
  assert(panel.work.rackWide and not panel.work.singlePage,"wide rack required")
  local x,y=panel.fit:point(32,panel.work.rackTop+9)
  local _,z=panel.fit:point(32,panel.work.rackTop+31)
  return table.concat({x,y,z}," ")
end
local function info(a,b)
  local function val(t,k) return r.GetMediaTrackInfo_Value(t,k) end
  local function num(t,c) return r.GetTrackNumSends(t,c) end
  local g=r.GetGlobalAutomationOverride()
  local x,y=val(a,"I_AUTOMODE"),val(b,"I_AUTOMODE")
  local facts={r.GetTrackGUID(a),r.GetTrackGUID(b),x,y,g,g>=0 and g or x,g>=0 and g or y,
    r.GetPlayState()&4,num(a,0),num(b,-1),num(b,0),num(a,-1),val(a,"I_NCHAN"),val(b,"I_NCHAN")}
  if num(a,0)>0 then
    local function send(k) return r.GetTrackSendInfo_Value(a,0,0,k) end
    facts[#facts+1]=r.GetTrackGUID(send("P_DESTTRACK"))
    facts[#facts+1]=r.GetTrackGUID(r.GetTrackSendInfo_Value(b,-1,0,"P_SRCTRACK"))
    for _,k in ipairs({"I_SRCCHAN","I_DSTCHAN","D_VOL","D_PAN","I_SENDMODE","I_MIDIFLAGS","B_MUTE"}) do
      facts[#facts+1]=send(k)
    end
  else
    for i=1,9 do facts[#facts+1]="-" end
  end
  for i=2,3 do
    local t=r.GetTrack(0,i)
    facts[#facts+1]=table.concat({r.GetTrackGUID(t),val(t,"D_VOL"),val(t,"I_NCHAN"),
      num(t,0),num(t,-1),r.CountTrackMediaItems(t)},",")
  end
  facts[#facts+1]=r.Undo_CanUndo2(0) or "-"
  facts[#facts+1]=r.GetProjectStateChangeCount(0)
  return table.concat(facts,"|")
end
local function run(cmd)
  assert(bound() and r.CountTracks(0)==4)
  local a,b=r.GetTrack(0,0),r.GetTrack(0,1)
  local w=panel.work
  if cmd=="bind" or cmd=="review" then
    local id=r.NamedCommandLookup("_MARINE_MCP_"..(cmd=="bind" and "READ" or "REVIEW"))
    assert(id>0)
    r.Main_OnCommand(id,0)
  elseif cmd=="deck" then return deck()
  elseif cmd=="native" then
    assert(r.CreateTrackSend(a,b)==0)
    local facts=info(a,b)
    assert(r.RemoveTrackSend(a,0,0))
    return facts
  elseif cmd=="facts" then return info(a,b)
  elseif cmd:match("^set ") then
    local x,y,g=cmd:match("^set ([0-4]) ([0-4]) (%-?%d)$")
    r.SetTrackAutomationMode(a,tonumber(x))
    r.SetTrackAutomationMode(b,tonumber(y))
    r.SetGlobalAutomationOverride(tonumber(g))
    w.msg=nil
    serial=serial+1
    assert(r.SetMediaTrackInfo_Value(r.GetTrack(0,2),"D_VOL",.6+serial/1000))
    r.Undo_OnStateChangeEx2(0,"B1 manual "..serial,-1,-1)
    frame()
  elseif cmd=="record" then
    local t=r.GetTrack(0,3)
    -- No external input, no recorded media. Only the fourth, monitor-only track is armed.
    for i=0,3 do assert(r.GetMediaTrackInfo_Value(r.GetTrack(0,i),"I_RECARM")==0) end
    for k,v in pairs({I_RECINPUT=-1,I_RECMODE=2,I_RECMON=0}) do
      assert(r.SetMediaTrackInfo_Value(t,k,v) and r.GetMediaTrackInfo_Value(t,k)==v)
    end
    r.SetMediaTrackInfo_Value(t,"I_RECARM",1)
    assert(r.GetMediaTrackInfo_Value(t,"I_RECARM")==1)
    r.CSurf_OnRecord()
  elseif cmd=="stop" then
    r.OnStopButton()
    r.SetMediaTrackInfo_Value(r.GetTrack(0,3),"I_RECARM",0)
    assert(r.CountMediaItems(0)==0)
  elseif cmd=="source" or cmd=="target" or cmd=="hover" or cmd=="press" then
    -- gfx polls the desktop position, even after a targeted WM_MOUSEMOVE.
    -- Supply only test-local coordinates. Never move the system pointer.
    local y=w.rackTop+((cmd=="source" or cmd=="press") and 9 or 31)
    rawset(input,"mouse_x",select(1,panel.fit:point(32,y)))
    rawset(input,"mouse_y",select(2,panel.fit:point(32,y)))
    gfx.update()
    if cmd=="press" and gfx.mouse_cap==0 and not w.cargo then return "no press" end
    -- WM_MOUSEMOVE may clear the synthetic press when no physical key is held.
    -- Keep the preceding button state only on the intermediate hover frame.
    rawset(input,"mouse_cap",cmd=="hover" and w.down and 1 or nil)
    frame()
    return table.concat({input.mouse_x,input.mouse_y,input.mouse_cap,
      w.cargo and w.cargo.kind or "-",w.cargo and w.cargo.src==a and "src" or "-",
      w.dropRow==b and "dst" or "-",w.msg or "-",w.x,w.y,tostring(w.down),tostring(w.left)},"|")
  elseif cmd=="plan" then
    plan=w:newRoutePlan("send",a,b)
    return w:routePlanCheck(plan) or "ok"
  elseif cmd=="confirm" then
    local result,err=w:confirmRoutePlan(plan)
    plan=nil
    return result and "ok" or err
  elseif cmd=="undo" then
    assert((r.Undo_CanUndo2(0) or ""):match("^MARINE "))
    assert(r.Undo_DoUndo2(0)~=0)
  elseif cmd=="exit" then
    r.Main_SaveProject(0,false)
    r.defer(function() r.Main_OnCommand(40004,0) end)
  else error("unknown B1 command") end
  return "ok"
end
local last
local function tick()
  local f=io.open(root.."qa.cmd","r")
  if f then
    local s=f:read("*l");f:close()
    if s and s~=last then
      last=s
      local ok,result=pcall(run,s:match("^%d+ (.*)"))
      log(s.." "..(ok and result or "ERR "..tostring(result)))
    end
  end
  r.defer(tick)
end
local function start()
  if not bound() then return r.defer(start) end
  log("ready "..r.GetAppVersion().." cfg+project OK")
  tick()
end
r.defer(start)
