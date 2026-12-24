-- Transport key for the first session, before REAPER loads the native extension.
local r,ns=reaper,"MarinePocketStage"
if r.GetExtState(ns,"deckRunning")=="1" then
  r.SetExtState(ns,"deckRequest","toggle",false)
else
  local script=r.GetResourcePath().."/Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua"
  local id=r.AddRemoveReaScript(true,0,script,true)
  if id and id>0 then r.Main_OnCommand(id,0) end
end
r.defer(function() end)
