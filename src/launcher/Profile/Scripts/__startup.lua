-- This file belongs to the isolated MARINE profile.
-- Resolve registration on this machine. IDs are installation-specific.
do
  local r = reaper
  local root = r.GetResourcePath()
  local start = r.time_precise()
  local function launch()
    if r.time_precise()-start < 1.2 then return r.defer(launch) end
    if r.GetExtState("MarinePocketStage","deckRunning")=="1" then return end
    local theme=(r.GetLastColorThemeFile() or ""):lower():match("[^/\\]+$") or ""
    if theme~="marinepocketstage_night.reaperthemezip" and theme~="marinepocketstage_blue.reaperthemezip"
        and theme~="marinepocketstage.reaperthemezip" then return end
    local panel=root.."/Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua"
    if not r.file_exists(panel) then
      r.MB("找不到掌机脚本，请完整解压 MARINE 压缩包。","MARINE // Pocket Stage",0)
      return
    end
    local cmd=r.AddRemoveReaScript(true,0,panel,true)
    if cmd and cmd>0 then r.Main_OnCommand(cmd,0) end
  end
  r.defer(launch)
end
