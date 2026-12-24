# 构建与测试

在仓库根目录执行以下命令。示例环境为 Windows x64、Python 3.13 和 MinGW-w64。构建只写入工作目录，不会自动安装到 REAPER。包校验和接口检查无需打开 REAPER。实机回归另启隔离实例。

## 离线图解

在仓库根目录运行 `python build_guide.py` 预览 `build/Guide.html`。主题包和全家桶在打包时都会从 `docs/guide.md` 重新生成单文件图解，无需联网或额外安装依赖。手册支持一至三级标题、段落、普通列表、简单表格、粗体、行内代码和页内链接。截图用单行 `![说明](images/文件名.png)`，图片放在 `docs/images/` 下。改完后运行 `python tests/check_distribution.py <发行目录>`，核对安装包内的图解。

## 构建 MARINE MCP

Windows 安装 64 位 Python 3.12、MinGW-w64、Visual Studio 2022 的 x64 C++ 工具和 Windows SDK。美术输入在 `src/theme/assets/pocket-art.zip`，构建时检查固定摘要。日夜主题和两张界面图从 `themes/` 直接读取。无需下载往期发行包。

```powershell
py -3.12 -m venv build/venv
$py = '.\build\venv\Scripts\python.exe'
& $py -m pip install -r requirements-dev.txt -r src/mcp/requirements.txt
.\src\canvas\Build.ps1
& $py tests/check_mcp_contract.py
& $py tests/check_mcp_model.py
& $py tests/check_mcp_bridge.py
& $py build_release.py --platform Win64
& $py tests/check_mcp_release.py build/release
```

同一次构建在 `build/release` 输出 Theme、Full 和 MCP AddOn。Full 复用 Theme 的独立配置及 AddOn 的服务和扩展。Full 的启动目录含接入说明，原生安装入口仅在 Theme 中提供。参见[使用说明](mcp.md)及[隔离工程回归](mcp-lab.md#复现)。

## 生成掌机

```powershell
python build_panel.py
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
python tests/check_registry.py
python tests/check_fx_browser.py
python tests/check_track_finder.py
python tests/check_folders.py
python tests/check_search_field.py
python tests/check_global_search.py
python tests/check_compare.py
python tests/check_compare_match.py
python tests/check_compare_apply.py
python tests/check.py
python tests/check_sample_metadata.py
python tests/check_sample_filters.py
python tests/check_sample_sync.py
python tests/check_piano.py
python tests/check_items.py
python src/theme/build_theme.py
```

测试用 Lua 和模拟的 REAPER 接口运行实际面板逻辑，检查紧凑、宽屏和高停靠区的操作、跨页筛选与多选、乐器筛选、录音保护、采样目录展开、缓存过滤、字号与文件后缀、拖放取消、缩放后的点击位置及 Retina 坐标映射。实际音频、窗口停靠及原生绘制需要在 REAPER 中复核。

check_folders.py 核对 themes 目录中日夜主题的折叠控件和图标。check_track_finder.py 同时验证嵌套、跨级闭合、搜索和 LIVE 监看。实机检查时建立两层文件夹，逐次点击父轨箭头，检查三档高度、内层状态、相邻录音键及调音台独立收放。

基础主题输出到 `build/theme/MarinePocketStage.ReaperThemeZip`。素材预览输出到 `build/previews`。比较不同构建时请核对压缩包内各文件的内容，ZIP 时间戳可能变化。

## 构建 Windows 版

Windows 钢琴窗走带由 MarineCanvas.dll 的 PianoPlay 和 PianoStop 控制。更改播放线色值后同时核对 piano.py、arrange_canvas.cpp 和 piano_cursor.h。运行以下测试检查原生线识别、背景还原、跳转和停止。实机复核时在两种主题下播放、循环回跳、暂停、缩放和切换编辑器，比较 WHEEL 菜单中平滑播放线的开关效果。

播放期间按住钢琴窗底部的横向滑块几秒，再左右拖动、反向、停住并松手。确认播放线在可见范围内持续显示，网格和音符没有残影。随后拖动音符、切换窗口并停止播放，检查原生编辑操作和播放线清理。

```powershell
g++.exe -std=c++17 -O2 -static tests/piano_cursor.cpp -o build/test_cursor.exe -lcomctl32 -lgdiplus -lgdi32 -luser32 -ldcomp -ld3d11 -ldwmapi
./build/test_cursor.exe
python tests/check_wheel.py
```

```powershell
.\src\canvas\Build.ps1
python build_release.py --platform Win64
```

Build.ps1 通过 MinGW-w64 生成 MarineCanvas.dll。请同时安装 Visual Studio 2022 的 x64 C++ 生成工具和 Windows SDK，脚本会用 MSVC 生成 reaper_marine_deck.dll，以兼容 REAPER 的 PCM_source 接口。仅重编试听和快捷键扩展可加 `-DeckOnly`。Mac 壁纸扩展使用同一份 deck_action.h。试听源接口节选自 Cockos 的公开 REAPER SDK，声明和许可见 preview_source_api.h。

在 x64 开发人员命令行中运行 `cl /std:c++17 /EHsc /O2 /Fobuild/preview_guard.obj /Fe:build/preview_guard.exe tests/preview_guard.cpp`，再执行生成的测试程序。离线测试覆盖试听限幅、循环、定位、ReaScript 参数和变速回退。另跑 `python tests/check_sample_sync.py` 检查速度模型、拍点、手填 BPM 与拖入结果。

`MarineDeck_AuditionEx` 的第 5 个参数是整数，1.25 倍速传 `125000`。进入 REAPER 的 `IReaperPitchShift` 时，`tempo` 使用实际倍率，保调时 `shift` 为 1，变调时等于倍率，`formant_shift` 为 1。旧扩展仅支持原速。打包前重新编译 Windows 扩展和 macOS 两个架构，打包脚本会检查同步试听的参数声明和 IN MIX 接口。

实机回归可用 4 秒、120 BPM 的 440 Hz 断续音，每拍一次，共八拍。在 150 BPM 工程核对原速每拍 500 ms，同步每拍 400 ms，保调约 440 Hz，关闭保调约 550 Hz。另查 IN MIX 取消后恢复原始源，落地时长分别为 4 秒和 3.2 秒。用实际输出核对，界面读数可能与声音不一致。

用同一条命令将三处 `preview_guard` 改为 `compare_source`，运行 `build/compare_source.exe` 可测试 IN MIX 的 A/B 切换、项目保存、过期请求、开始录音或渲染、异常退出和删除片段。该测试同时核对 MATCH 的 FX 前源电平测量窗口（同源相差 12 dB、静音、短瞬态和窗口截断）以及只作用于临时试听的候选补偿（限幅、不写入、恢复与异常退出后清除），并核对 M03 的对齐映射 `MarineDeck_CompareAlign`（保留原偏移的透传、瞬态偏移的源时间映射、SYNC 倍率下的有效长度与限幅、无音高变速接口时的拒绝及 Trial 专属、不序列化）。`check_compare_match.py` 用模拟宿主覆盖比较栏的 MATCH 开关、补偿读数、FX 前后区分、非线性效果和目标变化后的清理，以及旧版扩展缺少测量接口时的回退。`check_compare_apply.py` 覆盖 M03 的 KEEP/TRANS/SYNC 选择与状态显示、前导静音瞬态对齐与钳位、候选短于偏移、120→150 的 ×1.25 / 3.2 秒有效长度与保调、淡入淡出与锁定、MATCH 不写增益、APPLY 与撤销恢复 A、临时循环在取消/页签/换工程/退出及录音后的恢复，以及自动化写入和拉伸标记的拒绝。

投影示波器与掌机动作一起编译。音频回调的接口定义参见 [REAPER SDK](https://github.com/justinfrankel/reaper-sdk/blob/main/sdk/reaper_plugin.h)，许可见 `preview_source_api.h`。OUT 只在投影请求时注册输出回调。回调写入固定容量的立体声缓冲，主线程处理触发、绘制和窗口跟随。PRE 使用独立的轨道音频读取器。扩展通过 MarineDeck_ScopeView 声明多视图支持，旧扩展仍可运行 SCOPE。FFT 和 VEC 在主线程复用一次双声道打包变换，使用 Hann 窗，44.1/48 kHz 时为 4096 点。只在当前视图需要新数据时计算，定格后使用已保存的双声道片段。运行以下测试核对波形、布局、鼠标穿透和掌机控制。

```powershell
python tests/check_scope.py
g++.exe -std=c++17 -O2 -static tests/scope_signal.cpp -o build/testscope.exe
g++.exe -std=c++17 -O2 -static tests/scope_analysis.cpp -o build/testanalysis.exe
./build/testanalysis.exe
.\build\testscope.exe
g++.exe -std=c++17 -O2 -static tests/scope_windows.cpp -o build/testscopewin.exe -luser32 -lgdi32
.\build\testscopewin.exe
```

平滑滚轮仅在 Windows 掌机扩展中按需开启。用以下测试检查滚动距离、反向刹停、窗口焦点、计时器退出和菜单状态。实机检查时，请在编排区和钢琴窗分别快滚、反向、按住鼠标拖动，再对照原生模式确认音高行和轨道高度的步长。

```powershell
python tests/check_wheel.py
g++.exe -std=c++17 -O2 -static tests/wheel_motion.cpp -o build/testwheel.exe
.\build\testwheel.exe
g++.exe -std=c++17 -O2 -static tests/wheel_windows.cpp -o build/testwheelwin.exe -luser32
.\build\testwheelwin.exe
```

构建器检查输入 ZIP 的 SHA-256，使用当前仓库的脚本、Windows 模块和主题生成器，在 build 目录生成独立版、升级版、五张原图的独立壁纸包和对应校验文件。夜版颜色与静态底板见 src/theme/midnight_theme.py。独立版与升级包均按明确的文件清单构建，运行后的个人目录不参与打包。

日夜钢琴窗由 `src/theme/piano.py` 生成。同步主题包后，运行 `python tests/check_piano.py` 检查两套主题的 MIDI 色图、音符与底色对比度、网格层次及重复构建结果。

运行 `python tests/check_items.py` 检查两套主题的片段选中底色、波形、内外标签和两种分辨率的片段音量旋钮。在 REAPER 中用同一轨的相邻片段比较默认音量、衰减和增益，再压低轨道高度检查短切片多选。Windows 版另需拖动底部水平滚动条，检查上方横幅是否稳定、刻度是否跟随。加入标记、区域和时间选区后重复一次。

日夜混音台共用 `src/theme/mixer.py`。修改主题后，将经过检查的两份主题和 midnight.png、midnight_full.png 同步到 `themes/`。两平台的主题包和全家桶共用这些文件。

## 构建 macOS 版

在装有 Xcode Command Line Tools 的 Mac 上运行以下命令。脚本生成含 arm64、x86_64 的临时签名扩展，检查两个架构。

```sh
bash src/macos/build_canvas.sh
python3 build_release.py --platform macOS
```

Mac 工作流默认检查 Cocoa 绘制、点击穿透、签名、启动参数与配置复用。可选的宿主测试需在分派时确认接受 REAPER 的许可协议。

## 验证发行文件

将相同源码的 Mac 构建产物 `reaper_marine_canvas.dylib` 放到 Windows 的 `build/` 目录，准备好 Windows 原生模块。在仓库根目录使用已安装上述依赖的 Python 执行以下命令。

```powershell
python build_release.py
python tests/check_native.py build/release
python tests/check_distribution.py build/release
python tests/check_mcp_release.py build/release
```

公开附件仅选 `build/release/SHA256SUMS.txt` 和其中列出的四个 ZIP。单独生成的 .sha256 供本地检查。Full 和 AddOn 不包含任何本机客户端配置、个人密钥或示例工程。
