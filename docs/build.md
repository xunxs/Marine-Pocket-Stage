# 构建与测试

在仓库根目录执行以下命令。示例环境为 Windows x64、Python 3.12 和 MinGW-w64。构建只写入工作目录，不会自动安装到 REAPER。包校验和接口检查无需打开 REAPER。实机回归另启隔离实例。

## 离线图解

在仓库根目录运行 `python build_guide.py` 预览 `build/Guide.html`。主题包和全家桶在打包时都会从 `docs/guide.md` 重新生成单文件图解，无需联网或额外安装依赖。手册支持一至三级标题、段落、普通列表、简单表格、粗体、行内代码和页内链接。截图用单行 `![说明](images/文件名.png)`，图片放在 `docs/images/` 下。改完后运行 [对应平台的验包命令](#验证发行文件)。本地 Windows 三包用 `& $py tests/check_distribution.py $out --platform Win64` 核对图解。

## 构建 MARINE MCP

Windows 安装 Git、PowerShell 7、64 位 Python 3.12、MinGW-w64、Visual Studio 2022 的 x64 C++ 工具和 Windows SDK。美术输入在 `src/theme/assets/pocket-art.zip`，构建时检查固定摘要。晴空日、午夜、澄澈午夜蓝三套主题和四张界面图从 `themes/` 直接读取。无需下载往期发行包。

```powershell
py -3.12 -m venv build/venv
$py = '.\build\venv\Scripts\python.exe'
& $py -m pip install -r requirements-dev.txt -r src/mcp/requirements.txt
& $py tests/check_mcp_contract.py
& $py tests/check_mcp_model.py
& $py tests/check_mcp_bridge.py
```

以上命令只准备环境并运行接口测试。后文的 Windows 命令沿用同一个 PowerShell 窗口里的 `$py`。准备好提交后，按[构建 Windows 版](#构建-windows-版)生成 Theme、Full 和 MCP AddOn。Full 复用 Theme 的独立配置及 AddOn 的服务和扩展。Full 的启动目录含接入说明，原生安装入口仅在 Theme 中提供。见[验证发行文件](#验证发行文件)、[使用说明](mcp.md)及[隔离工程回归](mcp-lab.md#复现)。

`src/mcp/read.lua` 的 `PLANNER_BEGIN` 和 `PLANNER_END` 标出实时宿主和离线副本共享的 Lua 代码。`build_lab.py` 检查每个标记只出现一次，将相同的代码插入 `Render.lua`。新增模块时检查它是否需要在副本中执行，宿主领取请求和回传结果的入口应留在共享范围外。`check_mcp_model.py` 验证两份脚本均可编译，以及缺失、重复、顺序颠倒和未解析标记会让构建失败。

## 生成掌机

```powershell
& $py build_panel.py
```

脚本通过 Python 标准库把 `src/panel` 中的像素字表、工作流、宽屏导航、采样目录、试听、拖放、展开视图、分页和速度模块合并到 `panel_src.lua`。输出为 `build/Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua`。要试用改动，请在解压后的独立版副本中关闭掌机，将生成的脚本放入 `Profile/Scripts/MarineVSTAGE`，保留旁边的 `assets` 目录。

## 新增掌机页面

在 `src/panel/pages/` 下新建一个 Lua 文件，在文件末尾调用一次 `ui.register`。构建器按文件名排序，把每个文件包进独立的局部作用域，最终仍只分发一份掌机脚本。每个页面的 `id` 必须唯一，以大写字母开头，其余字符可用大写字母、数字和下划线。显示顺序由 `order` 决定，默认值为 100，同序按 `id` 排列。

| 放置方式 | 入口 | 示例 |
| --- | --- | --- |
| `slot="deck"`（默认） | 掌机标签，超过六页时末格变为 `MORE` 菜单 | `pages/loop.lua` |
| `slot="tools"` | 宽屏下方第一栏，注册第二个工具后出现 `...` 切换菜单，分别保留滚动位置 | `pages/track_finder.lua` |
| `slot="embedded"` | 由父视图在自己的区域调用 `ui.draw(self,id,ctx)`，不单独占用标签 | `pages/basket.lua`、`pages/routing.lua` |

下面的例子只在宽屏工具栏出现。点击列表行或把鼠标放在该栏按 `A`，都可以切换选中状态。示例只改变本页状态。

```lua
local function draw(self,state,c)
  if not c:begin(1) then return end
  local hot,cy=c:row(0,"SELECT",state.selected)
  c:label(cy,"01","EXAMPLE",c.accent,state.selected and "ON" or "OFF")
  if hot and self.left then ui.hit(self,"EXAMPLE","toggle") end
end

ui.register{
  id="EXAMPLE", title="EXAMPLE", slot="tools",
  state=function() return {selected=false} end,
  draw=draw,
  hit=function(self,state,action)
    if action=="toggle" then state.selected=not state.selected end
  end,
  key=function(self,state,ch,x,y)
    if ch~=65 and ch~=97 then return false end
    ui.hit(self,"EXAMPLE","toggle")
    return true
  end,
}
```

- `id`、`title`、`draw(self,state,ctx)` 必填。标签页的 `ctx` 提供 `x/w/st/tr/master/muted`。宽屏工具先调用 `c:begin(总行数)` 绘制标题和滚动条，返回假值时结束本次绘制。只遍历从零开始的可见区间 `c.at` 到 `c.finish`。
- `state(self)` 可选，首次访问时创建表，缺省为空表。切换工程会清空页面临时状态。有意跨会话保存的内容由页面自行读写，例如采样篮沿用原工程的槽位和缩略图。
- `hit(self,state,...)` 可选。控件命中时调用 `ui.hit` 分派动作。只在用户明确操作时写入工程，绘制、切页和浏览不应触发工程修改。
- `key(self,state,ch,x,y)` 可选。鼠标所在栏内可见的子页面优先，其次是父页面、当前掌机标签和掌机通用快捷键。只在处理了按键时返回 `true`。这里不修改 REAPER 键位文件。

## 运行模拟测试及构建主题

```powershell
python -m pip install -r requirements-dev.txt
& $py tests/check_registry.py
& $py tests/check_fx_browser.py
& $py tests/check_fx_chain.py
& $py tests/check_chain_group.py
& $py tests/check_fx_inputs.py
& $py tests/check_rack_focus.py
& $py tests/check_rack_gestures.py
& $py tests/check_fx_presets.py
& $py tests/check_routing.py
& $py tests/check_sidechain.py
& $py tests/check_focus.py
& $py tests/check_pocket_top.py
& $py tests/check_pocket_resize.py
& $py tests/check_track_finder.py
& $py tests/check_folders.py
& $py tests/check_search_field.py
& $py tests/check_global_search.py
& $py tests/check_compare.py
& $py tests/check_compare_match.py
& $py tests/check_compare_apply.py
& $py tests/check_compare_transient.py
& $py tests/check.py
& $py tests/check_sample_index.py
& $py tests/check_sample_browse.py
& $py tests/check_sample_cache.py
& $py tests/check_sample_frames.py
& $py tests/check_sample_index_ui.py
& $py tests/check_sample_metadata.py
& $py tests/check_sample_filters.py
& $py tests/check_sample_sync.py
& $py tests/check_piano.py
& $py tests/check_items.py
& $py tests/check_track_gradient.py
& $py tests/check_materials.py
& $py tests/check_strip_controls.py themes
& $py tests/check_deck_materials.py
& $py tests/check_deck_context.py
& $py tests/check_fx_identity.py
& $py tests/check_sample_controls.py
& $py tests/check_sample_size.py
& $py tests/check_palette_switch.py
& $py src/theme/build_theme.py
& $py tests/check_theme_type.py build/theme
& $py tests/check_quiet_layout.py build/theme
& $py tests/check_mixer_readability.py build/theme
& $py tests/check_portrait_readability.py
```

`build/theme` 里生成的是晴空日和深色基础稿。发行版的午夜、澄澈午夜蓝另有精调的配色、装饰和 WALTER 布局。请保留 `themes/` 中的正式输入，不要用生成的基础稿覆盖。实机用短轨与展开轨混排，检查中英文轨名、静音与独奏的点击边界。分别切换全局和单面板的 **Quiet - 静海**，确认短轨文字没有压线，切回后原布局恢复。竖屏在有、无 MCP 的情况下都要检查顶栏。模拟缩放与实机结果分开记录。

```powershell
& $py tests/check_theme_type.py themes
& $py tests/check_quiet_layout.py themes
& $py tests/check_mixer_readability.py themes
```

测试用 Lua 和模拟的 REAPER 接口运行实际面板逻辑，检查紧凑、宽屏和高停靠区的操作、跨页筛选与多选、乐器筛选、录音保护、采样目录展开、缓存过滤、字号与文件后缀、拖放取消、缩放后的点击位置及 Retina 坐标映射。实际音频、窗口停靠及原生绘制需要在 REAPER 中复核。

`check_sample_browse.py` 让目录读取与搜索按不同顺序完成，检查空结果、星标、试听、DIR 返回后清除筛选、跨库改词和刷新期间的选择。大目录先分批读文件名，再分段排序。树的后台更新只能改变目录数据，当前筛选负责发布自己的结果。

单库的大批命中按需生成行。浏览器通过 Lua 的 `#rows`、`rows[i]` 和 `ipairs(rows)` 读取当前可见的连续结果，别用 Python 代理的 `len` 或 `values()` 代替。索引列在第 32,768 行后分块，发布后的列和候选编号只读。测试会在 SAVE 期间连续改词，核对首批结果、取消后的旧列表和写入进度，也会检查两个大目录里同名文件的试听选择。

`check_sample_cache.py` 独立构造 v1 缓存，逐字节校验跨页读取、删除首条并新增尾条后的保存结果，以及 UTF-8、转义、截断和写入失败。CRC 每次处理 8 字节，测试用 Python 的 zlib 核对从 0 到 7 字节的所有尾段。写入先落到同目录的 `.tmp`，Windows 替换时保留上一份 `.prev`，主文件缺失时可从备份校验读取。手动刷新发现索引没变时，只在本次已确认的同一快照、路径、文件头、长度和尾记录仍一致时省去重写。每次从磁盘载入都重新校验行数和正文 CRC。

`check_sample_frames.py` 走面板实际的延迟回调。Lua 5.4 在大库保存或已有较多内存占用时重读大缓存，允许 SAMPLES 在绘制后分步回收一轮临时对象。只借用当前回调前 14 毫秒内的余量，单步不能中断。每次传输最多使用 180 帧，每帧最多 256 步。回调返回或异常退出时立即还原原有的回收速率。测试覆盖中途换词、暂停回收、窗口宽度归零、索引异常和回收接口失败。在 Lua 5.5、接口不可用或回收已暂停时跳过这段处理。

在两个已注册的采样库间切换，分别打断 SAVE、CHECK 和手动刷新。离开时检查旧句柄已关闭、临时文件已释放。返回时复用已提交的索引，只重新执行被打断的任务。校验期间在测试目录里新增文件，返回应提示 STALE，刷新后应命中新文件。完成后再切换一次，确认没有重复读缓存。

用含 65,000 个以上文件的单层目录做两轮对照。第一轮在 SAVE 结束后立即切词并刷新，第二轮清空筛选、返回目录后先静置 240 帧再刷新。分开记录完整面板回调、索引处理和 Lua 堆大小，检查耗时是否转移到了下一次绘制或静置阶段。

`check_sample_index.py` 会跨越两页文件名，检查游标取消与恢复、同名文件、变化中的目录和旧缓存，并逐列比较增量刷新与重新建库。UI 脚本默认使用本地 Lupa 的 Lua 版本。运行 `python tests/check_sample_index_ui.py --lua54` 可单独复核 Lua 5.4。

`check_sample_index_ui.py` 会打印 Lua 版本，以及索引更新耗时最高时的起止阶段、进度和 Lua 堆变化。每轮出现 40 毫秒及以上的更新会输出一条 `[slow tick]` 峰值记录。15 万档冷建的 40 毫秒断言覆盖首批结果、剩余查询和保存。刷新、缓存校验和普通目录浏览应单独核对。堆变化只能辅助定位回收压力。

实机排查可在独立配置中，分别用单层 24,000 个文件和 40 个子目录各 600 个文件，比较打开目录的第一帧、排序结束、首次搜索、重复搜索、缓存恢复和切换工程后的校验。两组用相同文件名，交换测试顺序。记录单次回调与其中的索引耗时，避免把等待下一帧的时间算入处理时间。

分别在 snare 第一屏刚出现和 SAVE 结束后改搜 kick，再切回 snare。分开记录按键到新结果可见的时间、最慢回调和完成保存所需时间。重载要区分重新启动后读取 v1、切回已注册库、测试中丢弃内存索引再强制读盘。正常切回已建好的注册库应直接复用快照。

另测在 65,542 个文件的子目录刚开始展开时，从上级目录搜索，读过第 32,768 项后换词。观察是否连续多帧来回枚举两个不同目录，核对命中数、清空后相邻目录的位置和重载缓存后的结果。用日志跟踪时，在换词后及时释放测试代码对旧构建对象的引用，以免干扰内存测量。

小窗测试从成品脚本取得实际绘制与命中区域，覆盖折叠、浮窗、跨页拖动和分数缩放。原生机架测试 `tests/fx_rack_native.lua` 仅在可丢弃的隔离配置中运行。它要求资源目录有 `marine_test_only.flag`，使用 Dummy Audio，走带停止且主输出静音。测试会在隔离目录创建 JSFX 和临时预设，核对分频引脚、嵌套和自定义总线回滚，以及 ReaComp 辅助输入改接后的撤销和重做。

check_folders.py 核对 themes 目录中三套主题的折叠控件和图标。check_track_finder.py 同时验证嵌套、跨级闭合、搜索和 LIVE 监看。实机检查时建立两层文件夹，逐次点击父轨箭头，检查三档高度、内层状态、相邻录音键及调音台独立收放。

日间和夜间主题分别输出到 `build/theme/MarinePocketStage.ReaperThemeZip` 和 `build/theme/MarinePocketStage_Night.ReaperThemeZip`。两者共用初始布局，分别生成一次混音台和电平表。素材预览输出到 `build/previews`。比较不同构建时请核对压缩包内各文件的内容，ZIP 时间戳可能变化。发行包直接读取 `themes/` 下的三份主题。

两张原生小头像位于 `src/theme/assets/marine_cards/Marine_Day.png` 和 `Marine_Night.png`，只用于选中轨道和总线。两套基础稿的轨道、电平表和工具栏由同一套脚本生成。`check_materials.py` 校验三档缩放资源、三种按键状态、双声道分隔、蓝粉渐变、峰值保持和刻度字色。检查发送名称时会模拟音量条叠色，实际效果还需在宿主里核对。混音台实测时可用隔离工程分别检查左右过载、弱信号、静音及停止后的保持与复位。

`check_strip_controls.py` 检查滚动条的拉伸标记和媒体片段按键。`check_deck_materials.py` 加载组装后的掌机脚本，检查高光开关、按下反馈、滚动条滑块、双色电平和左右独立过载灯。三套配色均需用宿主复核单行包络的负号、插件参数、发送静音和 MIDI 编辑器当前模式。

Windows 可在编译背景模块后用隐藏的测试窗口检查时间尺。程序在日夜两版下分别切换横幅、标记模式及关闭状态，检查标题、选区和刻度像素。

```powershell
g++.exe -std=c++17 -O2 -static -municode tests/ruler_windows.cpp -o build/ruler-qa.exe -luser32 -lgdi32
.\build\ruler-qa.exe (Resolve-Path .\src\canvas\MarineCanvas.dll)
```

## 构建 Windows 版

Windows 钢琴窗走带由 MarineCanvas.dll 的 PianoPlay 和 PianoStop 控制。更改播放线色值后同时核对 piano.py、arrange_canvas.cpp 和 piano_cursor.h。运行以下测试检查原生线识别、背景还原、跳转和停止。实机复核时在两种主题下播放、循环回跳、暂停、缩放和切换编辑器，比较 WHEEL 菜单中平滑播放线的开关效果。

播放期间按住钢琴窗底部的横向滑块几秒，再左右拖动、反向、停住并松手。确认播放线在可见范围内持续显示，网格和音符没有残影。随后拖动音符、切换窗口并停止播放，检查原生编辑操作和播放线清理。

```powershell
g++.exe -std=c++17 -O2 -static tests/piano_cursor.cpp -o build/test_cursor.exe -lcomctl32 -lgdiplus -lgdi32 -luser32 -ldcomp -ld3d11 -ldwmapi
./build/test_cursor.exe
& $py tests/check_wheel.py
```

```powershell
$out = 'build/win-candidate'
& $py build_release.py --platform Win64 --out $out
```

Build.ps1 通过 MinGW-w64 生成 MarineCanvas.dll。请同时安装 Visual Studio 2022 的 x64 C++ 生成工具和 Windows SDK，脚本会用 MSVC 生成 reaper_marine_deck.dll，以兼容 REAPER 的 PCM_source 接口。仅重编试听和快捷键扩展可加 `-DeckOnly`。Mac 壁纸扩展使用同一份 deck_action.h。试听源接口节选自 Cockos 的公开 REAPER SDK，声明和许可见 preview_source_api.h。

在 x64 开发人员命令行中运行 `cl /std:c++17 /EHsc /O2 /Fobuild/preview_guard.obj /Fe:build/preview_guard.exe tests/preview_guard.cpp`，再执行生成的测试程序。离线测试覆盖试听限幅、循环、定位、ReaScript 参数和变速回退。另跑 `python tests/check_sample_sync.py` 检查速度模型、拍点、手填 BPM 与拖入结果。

`MarineDeck_AuditionEx` 的第 5 个参数是整数，1.25 倍速传 `125000`。进入 REAPER 的 `IReaperPitchShift` 时，`tempo` 使用实际倍率，保调时 `shift` 为 1，变调时等于倍率，`formant_shift` 为 1。旧扩展仅支持原速。打包前重新编译 Windows 扩展和 macOS 两个架构，打包脚本会检查同步试听的参数声明和 IN MIX 接口。

实机回归可用 4 秒、120 BPM 的 440 Hz 断续音，每拍一次，共八拍。在 150 BPM 工程核对原速每拍 500 ms，同步每拍 400 ms，保调约 440 Hz，关闭保调约 550 Hz。另查 IN MIX 取消后恢复原始源，落地时长分别为 4 秒和 3.2 秒。用实际输出核对，界面读数可能与声音不一致。

用同一条命令将三处 `preview_guard` 改为 `compare_source`，运行 `build/compare_source.exe` 可测试 IN MIX 的 A/B 切换、项目保存、过期请求、开始录音或渲染、异常退出和删除片段。该测试同时核对 MATCH 的 FX 前源电平测量窗口（同源相差 12 dB、静音、短瞬态和窗口截断）以及只作用于临时试听的候选补偿（限幅、不写入、恢复与异常退出后清除），并核对 M03 的对齐映射 `MarineDeck_CompareAlign`（保留原偏移的透传、瞬态偏移的源时间映射、SYNC 倍率下的有效长度与限幅、无音高变速接口时的拒绝及 Trial 专属、不序列化）。`check_compare_match.py` 用模拟宿主覆盖比较栏的 MATCH 开关、补偿读数、FX 前后区分、非线性效果和目标变化后的清理，以及旧版扩展缺少测量接口时的回退。`check_compare_apply.py` 覆盖 M03 的 KEEP/TRANS/SYNC 选择与状态显示、前导静音瞬态对齐与钳位、候选短于偏移、120→150 的 ×1.25 / 3.2 秒有效长度与保调、淡入淡出与锁定、MATCH 不写增益、APPLY 与撤销恢复 A、临时循环在取消/页签/换工程/退出及录音后的恢复，以及自动化写入和拉伸标记的拒绝。

投影示波器与掌机动作一起编译。音频回调的接口定义参见 [REAPER SDK](https://github.com/justinfrankel/reaper-sdk/blob/main/sdk/reaper_plugin.h)，许可见 `preview_source_api.h`。OUT 只在投影请求时注册输出回调。回调写入固定容量的立体声缓冲，主线程处理触发、绘制和窗口跟随。PRE 使用独立的轨道音频读取器。扩展通过 MarineDeck_ScopeView 声明多视图支持，旧扩展仍可运行 SCOPE。FFT 和 VEC 在主线程复用一次双声道打包变换，使用 Hann 窗，44.1/48 kHz 时为 4096 点。只在当前视图需要新数据时计算，定格后使用已保存的双声道片段。运行以下测试核对波形、布局、鼠标穿透和掌机控制。

```powershell
& $py tests/check_scope.py
g++.exe -std=c++17 -O2 -static tests/scope_signal.cpp -o build/testscope.exe
g++.exe -std=c++17 -O2 -static tests/scope_analysis.cpp -o build/testanalysis.exe
./build/testanalysis.exe
.\build\testscope.exe
g++.exe -std=c++17 -O2 -static tests/scope_windows.cpp -o build/testscopewin.exe -luser32 -lgdi32
.\build\testscopewin.exe
```

平滑滚轮仅在 Windows 掌机扩展中按需开启。用以下测试检查滚动距离、反向刹停、窗口焦点、计时器退出和菜单状态。实机检查时，请在编排区和钢琴窗分别快滚、反向、按住鼠标拖动，再对照原生模式确认音高行和轨道高度的步长。

```powershell
& $py tests/check_wheel.py
g++.exe -std=c++17 -O2 -static tests/wheel_motion.cpp -o build/testwheel.exe
.\build\testwheel.exe
g++.exe -std=c++17 -O2 -static tests/wheel_windows.cpp -o build/testwheelwin.exe -luser32
.\build\testwheelwin.exe
```

交付构建器检查输入 ZIP 的 SHA-256，使用当前仓库的脚本、Windows 模块和已保存的主题。深色基础稿见 `src/theme/midnight_theme.py`。各包按明确的文件清单构建，运行后的个人目录不参与打包。

基础钢琴窗由 `src/theme/piano.py` 生成。调整配色后，运行 `python tests/check_piano.py` 检查三套主题的 MIDI 色图、音符与底色对比度、网格层次及重复构建结果。

运行 `python tests/check_items.py` 检查三套主题的片段选中底色、波形、内外标签和两种分辨率的片段音量旋钮。在 REAPER 中用同一轨的相邻片段比较默认音量、衰减和增益，再压低轨道高度检查短切片多选。Windows 版另需拖动底部水平滚动条，检查上方横幅是否稳定、刻度是否跟随。加入标记、区域和时间选区后重复一次。

混音台的基础布局见 `src/theme/mixer.py`。两平台共用 `themes/` 的三份主题、`midnight.png`、`midnight_full.png`、`blue.png` 和 `blue_full.png`。午夜蓝的 `mcp_sends_muted` 使用 #FFBED7，在音量填充叠加后仍能保持 4.5∶1 以上的文字对比度。

`tests/theme_art.py` 按归档内路径排序，逐项核对深色定稿的内容摘要，不计压缩方式和时间戳。调整定稿时先逐项检查实际差异，再更新对应的摘要。几何、文字对比度、按键状态和控制范围仍需独立验证。

Windows 的 `tests/check_mcp_fx_budget.py` 默认使用离线模型。实机和计时模式要由隔离测试入口持有共享的 `REAPER.lock`，设置 `MARINE_TEST_LOCK` 绝对路径和对应的 `MARINE_TEST_ROOT`、`MARINE_TEST_OWNER`、`MARINE_TEST_PID`。实机默认查找 `%ProgramFiles%\REAPER (x64)\reaper.exe`，可用 `MARINE_TEST_EXE` 指定其他绝对路径。

## 构建 macOS 版

在装有 Xcode Command Line Tools 的 Mac 上运行以下命令。脚本生成含 arm64、x86_64 的临时签名扩展，检查两个架构。

```sh
python3 build_release.py --platform macOS --out build/mac-candidate
python3 build_release.py --platform macOS --out build/mac-candidate --verify
```

手动运行 [四包构建与 Mac 测试](../.github/workflows/macos.yml) 时，Mac 先编译一份通用模块，Windows 用同一提交生成完整四包。各台 Mac 重新核对整套文件，再从同一个 Theme_macOS ZIP 检查 Cocoa 绘制、点击穿透、签名、启动参数与配置复用。可选的宿主测试需在分派时确认接受 REAPER 的许可协议。它只在临时副本中运行，记录空白工程、六页绘制、三色切换和测试音的电平。工作流只生成测试产物，不会发布版本。

宿主测试仅在 GitHub 提供的一次性 Mac 上运行。若 REAPER 启动时询问是否选择音频设备，脚本只在确认本次实例停在音频初始化、前台有唯一聚焦的模态窗，且两次核对英文问句和按钮均通过时，才会选择 No 或 Cancel。它不会授予系统权限或更改设备设置。测试音只检查离线读数，不验证外放或声卡延迟。

默认仅尝试取消 Intel 上可选的 ReWire 安装。若 macOS 26 Intel 测试机没有可操作的对话框，可在分派时另行勾选 `setup_rewire`。此选项只在该机型的宿主测试中生效。测试先将已校验的官方镜像所带的两个 ReWire 组件复制到空的用户目录。若该实例启动时仍在请求安装，脚本才会退出该实例并用管理员权限将相同组件复制到空的系统目录，复核签名与内容后重试。已有目录不会被覆盖。组件和测试脚本均不进入分发包。

## 验证发行文件

**先查修订。** 反馈问题时，请把 ZIP 文件名或解压顶层目录名中的 `R` 和后面 16 位字符一起发来，同时注明 Theme、Full 或 AddOn。应用版本、服务版本和构建号见[版本与来历](versions.md)。客户端在 `initialize` 协商 MCP 协议版本。

**用干净提交构建。** 开发时可以单独生成掌机或编译模块。交付入口要求干净的 Git 工作树，每次选新输出目录。它按该提交导出源码，在临时目录运行完整的 `src/canvas/Build.ps1` 和 `src/mcp/build_lab.py` 的 `compile_host()`，或在 Mac 上运行 `src/macos/build_canvas.sh`。如本地已有不同的原生输出，请保留现场，改用干净工作树。校验通过只能说明这次本地构建的范围。

输出目录的 `BUILD.json` 记录完整提交、源码树、原生构建入口、架构、模块与生成头文件摘要、包型、组件版本和 ZIP 摘要。`files_sha256` 对应包内的逐文件 `SHA256SUMS.txt`。先按不含版本记录的原始载荷得到 `input_files_sha256`，据此和源码、原生记录等信息取 SHA-256 前 16 位生成全套共用的修订号。然后写入配套的 `MARINE_BUILD.json`，重新生成安装清单和 CRC，再核最终的 `files_sha256`。这样不会让修订号参与计算自身。集成提交即使文件树相同也要重新构建。总表 `SHA256SUMS.txt` 和每包的 `.sha256` 用于校验 ZIP。来源记录必须来自可信编译现场，文件摘要本身不能证明编译者身份。

核对上面生成的 Windows 三包时，沿用同一工作树、目录和平台。将 `$out` 换成你实际使用的输出目录。

```powershell
$out = 'build/win-candidate'
& $py build_release.py --verify --out $out --platform Win64
& $py tests/check_native.py $out --platform Win64
& $py tests/check_distribution.py $out --platform Win64
& $py tests/check_mcp_release.py $out --platform Win64
& $py tests/check_release.py $out --platform Win64
```

完整四包需从同一提交的可信 Mac 构建现场取得 `build/reaper_marine_canvas.dylib`、`build/native-macOS-<完整提交>.json` 和构建日志。核对源码、双架构、签名及摘要后，将模块与记录放到同提交 Windows 树的 `build/` 目录。只有 dylib 时仍缺同源证据。默认完整模式不会降级成三包，包内容校验不覆盖 Mac 实机。

```powershell
$out = 'build/all-candidate'
& $py build_release.py --out $out
& $py build_release.py --verify --out $out
& $py tests/check_native.py $out
& $py tests/check_distribution.py $out
& $py tests/check_mcp_release.py $out
& $py tests/check_release.py $out
```

## 离线核对解包或安装副本

使用可信的原始 ZIP 和独立保存的总表。以下命令只读文件，在源码目录执行。把示例路径换成实际副本路径。`--extracted` 校验首次启动前的完整解包目录，`--profile` 只按原相对路径检查对应包的受管文件，保留个人配置、其他脚本、可选合并的自启动和运行时状态。仅安装 MCP 且未使用掌机时，核对 AddOn 的 `--profile` 命令可加 `--mcp-only`。

```powershell
$zip = '包的完整路径.zip'
$hash = '可信总表中对应该包的64位SHA256'
& $py release_zip.py $zip --sha256 $hash --extracted '首次解压的顶层目录'
& $py release_zip.py $zip --sha256 $hash --profile '资源目录或独立版的Profile目录'
```

出现 `changed`、`missing` 或 `extra` 时先保存差异，断开客户端并正常退出对应实例，备份现有组件。独立版可重新解压同一修订的整包到新目录。原生安装按[主题说明](native.md)和[扩展说明](mcp.md)恢复匹配的整组组件，保留个人设置，再次核对。换回旧版时同样使用配套备份，避免只替换单个脚本或 DLL。
