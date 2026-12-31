-- MARINE 5.3.0 • install from the extracted Native package.
local r, title = reaper, "MARINE // POCKET STAGE 5.3.0"
local platform = "@PLATFORM@"
local files = {
--@FILES@
}
local stock = [==[
--@START@
]==]
local beginTag = "-- BEGIN MARINE POCKET STAGE"
local endTag = "-- END MARINE POCKET STAGE"
local panel = "Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua"
local startup = "Scripts/__startup.lua"
local ns = "MarinePocketStage"

local function read(path)
  local f, err, code = io.open(path, "rb")
  if not f then
    if code == 2 and not r.file_exists(path) then return nil end
    error(err or path, 0)
  end
  local data, msg = f:read("*a")
  f:close()
  if not data then error(msg or path, 0) end
  return data
end

local function write(path, data)
  r.RecursiveCreateDirectory(path:match("^(.*)/[^/]+$"), 0)
  -- An older image may still be mapped by a running Mac host.
  local target = path
  if platform == "macOS" and path:match("/reaper_marine_canvas%.dylib$") then
    target = path .. ".marine-" .. os.time() .. ".tmp"
    if r.file_exists(target) then error("临时文件已存在，请稍后重试。", 0) end
  end
  local f, err = io.open(target, "wb")
  if not f then error(err or path, 0) end
  local ok, msg = f:write(data)
  local closed, reason = f:close()
  if not ok or not closed or read(target) ~= data then
    if target ~= path then os.remove(target) end
    error(msg or reason or path, 0)
  end
  if target ~= path then
    local moved, why = os.rename(target, path)
    if not moved then os.remove(target); error(why or path, 0) end
  end
end

-- Compare the decompressed bytes as well as their length before writing anything.
local crcTable = {}
for i = 0, 255 do
  local c = i
  for _ = 1, 8 do c = (c >> 1) ~ ((c & 1) * 0xedb88320) end
  crcTable[i] = c
end
local function crc32(data)
  local c = 0xffffffff
  for i = 1, #data do c = (c >> 8) ~ crcTable[(c ~ data:byte(i)) & 255] end
  return c ~ 0xffffffff
end

local function merge(old)
  local bom = old:sub(1,3) == "\239\187\191" and old:sub(1,3) or ""
  local body = old:sub(#bom + 1)
  local normalized = body:gsub("\r\n", "\n"):match("^%s*(.-)%s*$")
  local template = stock:match("^%s*(.-)%s*$")
  if normalized == template then return old end
  -- Older portable profiles contain exactly one unmarked stock launcher.
  -- Upgrade only that exact script. A custom startup still uses the marked block.
  local legacy = template:gsub(' and theme~="marinepocketstage_blue%.reaperthemezip"%s+and', ' and')
  if normalized == legacy then return bom .. stock end
  local hook = beginTag .. "\n" .. stock:gsub("^%-%-[^\n]*\n", "") .. endTag
  local start = body:find(beginTag, 1, true)
  local last, finish = body:find(endTag, 1, true)
  -- A local profile can already launch the deck for all three palettes.
  -- Leave that hook (including its registration ID) alone.
  if not start and not last
      and normalized:find("-- MARINE Pocket Stage · local install.", 1, true) == 1
      and normalized:find(panel, 1, true)
      and normalized:find('theme~="marinepocketstage_blue.reaperthemezip"', 1, true)
      and normalized:find("r.defer(open_pocket_stage)", 1, true) then
    return old
  end
  if start or last then
    if not (start and last and start < last) or body:find(beginTag, start+1, true)
        or body:find(endTag, last+1, true) then
      error("启动脚本中的 MARINE 标记不完整。请检查脚本，或重试并选“否”。", 0)
    end
    body = body:sub(1, start-1) .. hook .. body:sub(finish+1)
  else
    body = hook .. "\n" .. body
  end
  local ok, err = load(body, "__startup.lua", "t", {})
  if not ok then error("无法合并启动脚本。可重试并选“否”。\n" .. tostring(err), 0) end
  return bom .. body
end

local function install()
  local osname = r.GetOS()
  local mac = osname == "macOS-arm64" or osname:sub(1,3) == "OSX"
  if not ((platform == "Win64" and osname == "Win64") or (platform == "macOS" and mac)) then
    error("请下载对应系统的 主题安装包。当前包适用于 " .. platform, 0)
  end
  if r.GetPlayState() ~= 0 or r.GetExtState(ns, "deckRunning") == "1" then
    error("请先停止播放或录音，并退出掌机再运行 Install.lua。4.5 及以上版本若已隐藏，请先唤回，再按住 Shift 点击掌机画面右上角的 ×。", 0)
  end
  local src = assert(debug.getinfo(1,"S").source:match("^@(.*)[/\\]")) .. "/Profile/"
  local root = r.GetResourcePath() .. "/"
  local tasks = {}
  local function queue(path, data)
    local old = read(root .. path)
    if old ~= data then tasks[#tasks+1] = {path=path, old=old, data=data} end
  end
  for _, entry in ipairs(files) do
    local path, size, crc = table.unpack(entry)
    local data = read(src .. path)
    if not data or #data ~= size or crc32(data) ~= crc then
      error("安装包缺失或损坏，请完整解压 主题安装包后重试。\n" .. path, 0)
    end
    queue(path, data)
  end
  local leaf = (r.GetLastColorThemeFile() or ""):lower():match("[^/\\]+$") or ""
  local choice = "MarinePocketStage_Night"
  for _,name in ipairs({"MarinePocketStage", "MarinePocketStage_Blue"}) do
    if leaf == name:lower() .. ".reaperthemezip" then choice = name end
  end
  local answer = r.MB("将安装三套主题和掌机。沿用当前 MARINE 配色，首次安装默认午夜。保留原有语言、设备和工具栏。\n"
    .. root .. "\n含掌机快捷键和采样试听扩展。请在安装后保存工作并重启一次 REAPER。"
    .. "\n\n是否同时启用掌机自启动？\n是  ·  合并启动脚本，仅使用 MARINE 主题时启动\n"
    .. "否  ·  安装并打开掌机，不改自启动设置\n取消  ·  不安装\n\n同名旧文件会备份到 MARINE_Backups。", title, 3)
  if answer ~= 6 and answer ~= 7 then return end
  if answer == 6 then queue(startup, merge(read(root .. startup) or "")) end

  local backup = root .. "MARINE_Backups/" .. os.date("%Y%m%d_%H%M%S") .. "/"
  local saved = false
  for _, t in ipairs(tasks) do
    if t.old then
      if r.file_exists(backup .. t.path) then error("备份已存在，请稍后重试。", 0) end
      -- REAPER keeps the old Windows modules mapped even after the deck
      -- closes. Move them to their backup names before writing new files.
      if not mac and (t.path == "UserPlugins/reaper_marine_deck.dll" or
          t.path == "Scripts/MarineVSTAGE/assets/arrange/MarineCanvas.dll") then
        t.moveTo = backup .. t.path
        r.RecursiveCreateDirectory(t.moveTo:match("^(.*)/[^/]+$"), 0)
      else
        write(backup .. t.path, t.old)
      end
      saved = true
    end
  end
  local count = 0
  local ok, cmd = pcall(function()
    for i, t in ipairs(tasks) do
      if t.moveTo then
        local moved, why = os.rename(root .. t.path, t.moveTo)
        if not moved then error(why or t.path, 0) end
      end
      count = i
      write(root .. t.path, t.data)
    end
    local id = r.AddRemoveReaScript(true, 0, root .. panel, true)
    if not id or id <= 0 then error("无法注册掌机动作。", 0) end
    if not r.MarineDeck_Scope and r.ReverseNamedCommandLookup then
      -- WALTER needs a registered command before the new theme opens.
      local toggle=r.AddRemoveReaScript(true,0,root.."Scripts/MarineVSTAGE/MARINE_Toggle.lua",true)
      if toggle and toggle>0 and r.ReverseNamedCommandLookup(toggle)=="RS2e825edbb413618c46bd0558c524ef427eb99411" then
        r.SetExtState(ns,"firstSessionKey","1",false)
      end
    end
    return id
  end)
  if not ok then
    local failed = {}
    for i = count, 1, -1 do
      local t = tasks[i]
      local restored = pcall(function()
        local path = root .. t.path
        if t.old then
          if read(path) ~= t.old then write(path, t.old) end
        elseif r.file_exists(path) then assert(os.remove(path)) end
      end)
      if not restored then failed[#failed+1] = t.path end
    end
    error("安装未完成。\n" .. tostring(cmd) .. (#failed > 0 and
      "\n请检查备份 " .. backup .. "\n" .. table.concat(failed, "\n") or "\n已回退文件更改。"), 0)
  end

  local theme = root .. "ColorThemes/" .. choice .. ".ReaperThemeZip"
  r.OpenColorThemeFile(theme)
  if r.GetExtState(ns,"firstSessionKey")=="1" and r.ThemeLayout_GetParameter and
      r.ThemeLayout_GetParameter(0)=="marineDeckVisible" then
    r.ThemeLayout_SetParameter(0,2,false)
    r.ThemeLayout_RefreshAll()
  end
  for k,v in pairs({deckArt="3", canvasArt="1", canvasLevel="2", moonlight="2", skyRuler="1", glassSweep="1"}) do
    if r.GetExtState(ns, k) == "" then r.SetExtState(ns, k, v, true) end
  end
  if r.GetExtState(ns, "deckRunning") ~= "1" then r.Main_OnCommand(cmd, 0) end
  local start = r.time_precise()
  local function verify()
    if r.time_precise() - start < 0.8 then return r.defer(verify) end
    local key = mac and "⌘ + Shift + P" or "Ctrl + Shift + P"
    local notes = {"已安装三套主题和掌机文件。点击走带栏右侧的翼心掌机图标即可展开或收起。", "保存工作并重启一次 REAPER 后，按 " .. key ..
        " 显示或隐藏掌机。原键位优先，可在动作列表搜索 MARINE: Show/hide。隐藏掌机仍保留壁纸。"}
    if (r.GetLastColorThemeFile() or ""):lower():match("[^/\\]+$") ~= choice:lower() .. ".reaperthemezip" then
      notes[#notes+1] = "请在主题菜单选择 " .. choice .. "。"
    end
    if r.GetExtState(ns, "deckRunning") ~= "1" then
      notes[#notes+1] = "掌机尚未启动。请从动作列表运行 MARINE_VSTAGE_Panel.lua。"
    else
      notes[#notes+1] = "掌机已启动。如只看到一条细带，请向上拖动停靠区分隔线。"
      if not mac then
        if r.GetExtState(ns, "canvasLoaded") == "1" then
          notes[#notes+1] = "背景和标尺模块已加载。可在 BG 菜单调整显示。"
        else
          notes[#notes+1] = "背景和标尺模块未加载。请按 README.txt 检查 MarineCanvas.dll。"
        end
      end
    end
    if mac then
      notes[#notes+1] = "五张壁纸已安装。重启后从掌机上沿 BG 选择壁纸。"
    end
    if saved then notes[#notes+1] = "备份在 " .. backup end
    r.MB(table.concat(notes, "\n"), title, 0)
  end
  r.defer(verify)
end

local ok, err = pcall(install)
if not ok then r.MB(tostring(err), title, 0) end
r.defer(function() end)
