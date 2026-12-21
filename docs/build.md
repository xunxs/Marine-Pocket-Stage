# 构建与测试

在仓库根目录执行以下命令。示例环境为 Windows x64、Python 3.13 和 MinGW-w64。构建只写入工作目录，不会自动安装到 REAPER。测试不需要打开 REAPER。

## 生成掌机

```powershell
python build_panel.py
```

脚本通过 Python 标准库把 `src/panel` 中的像素字表、工作流、宽屏导航、采样目录、试听、拖放、展开视图、分页和速度模块合并到 `panel_src.lua`。输出为 `build/Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua`。要试用改动，请在解压后的独立版副本中关闭掌机，将生成的脚本放入 `Profile/Scripts/MarineVSTAGE`，保留旁边的 `assets` 目录。

## 运行模拟测试及构建主题

```powershell
python -m pip install -r requirements-dev.txt
python tests/check.py
python tests/check_piano.py
python tests/check_items.py
python src/theme/build_theme.py
```

测试用 Lua 和模拟的 REAPER 接口运行实际面板逻辑，检查紧凑、宽屏和高停靠区的操作、跨页筛选与多选、乐器筛选、录音保护、采样目录展开、缓存过滤、字号与文件后缀、拖放取消、缩放后的点击位置及 Retina 坐标映射。实际音频、窗口停靠及原生绘制需要在 REAPER 中复核。

主题输出到 `build/theme/MarinePocketStage.ReaperThemeZip`。素材预览输出到 `build/previews`。比较不同构建时请核对压缩包内各文件的内容，ZIP 时间戳可能变化。

## 构建 4.8 Windows 版

安装支持 C++17 的 64 位 MinGW-w64 工具链。下载 [4.0 Preview Windows 独立包](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.0-preview/MARINE_4.0_Preview_Standalone_Win64.zip) 作为已校验的日版美术和示例素材来源。保留 ZIP 格式。各平台构建只提取需要的资源，打包前会检查是否混入个人配置。

```powershell
.\src\canvas\Build.ps1
python build_windows.py MARINE_4.0_Preview_Standalone_Win64.zip
```

Build.ps1 通过 MinGW-w64 生成 MarineCanvas.dll。请同时安装 Visual Studio 2022 的 x64 C++ 生成工具和 Windows SDK，脚本会用 MSVC 生成 reaper_marine_deck.dll，以兼容 REAPER 的 PCM_source 接口。仅重编试听和快捷键扩展可加 `-DeckOnly`。Mac 壁纸扩展使用同一份 deck_action.h。试听源接口节选自 Cockos 的公开 REAPER SDK，声明和许可见 preview_source_api.h。

在 x64 开发人员命令行中运行 `cl /std:c++17 /EHsc /O2 /Fobuild/preview_guard.obj /Fe:build/preview_guard.exe tests/preview_guard.cpp` 并执行生成的测试程序。离线测试覆盖瞬态峰值、持续强信号、立体声比例、静音和定位淡入，不访问音频设备。

构建器检查输入 ZIP 的 SHA-256，使用当前仓库的脚本、Windows 模块和主题生成器，在 build 目录生成独立版、升级版、五张原图的独立壁纸包和对应校验文件。夜版颜色与静态底板见 src/theme/midnight_theme.py。独立版与升级包均按明确的文件清单构建，运行后的个人目录不参与打包。

日夜钢琴窗由 `src/theme/piano.py` 生成。同步主题包后，运行 `python tests/check_piano.py` 检查两套主题的 MIDI 色图、音符与底色对比度、网格层次及重复构建结果。

运行 `python tests/check_items.py` 检查两套主题的片段选中底色、波形、内外标签和两种分辨率的片段音量旋钮。在 REAPER 中用同一轨的相邻片段比较默认音量、衰减和增益，再压低轨道高度检查短切片多选。Windows 版另需拖动底部水平滚动条，检查上方横幅是否稳定、刻度是否跟随。加入标记、区域和时间选区后重复一次。

日夜混音台共用 `src/theme/mixer.py`。修改主题后，将 Windows 独立包里的两个 ColorThemes 主题包和 `Profile/Scripts/MarineVSTAGE/assets/ui` 下的 midnight.png、midnight_full.png 按原文件名同步至 `themes/`，供 Mac 和 Native 构建使用。

## 构建 4.8 macOS 版

下载 [4.1 Preview Windows 独立包](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.1-preview/MARINE_4.1_Preview_Standalone_Win64.zip) 作为已校验的完整美术输入。使用原始发行 ZIP，本地重新打包的压缩包可能具有不同摘要。

```sh
bash src/macos/build_canvas.sh
python3 build_macos.py MARINE_4.1_Preview_Standalone_Win64.zip
```

请用装有 Xcode Command Line Tools 的 Mac 编译双架构扩展，或从匹配提交的 macOS 工作流下载 canvas-macos-15 产物。将 reaper_marine_canvas.dylib 放入 build 目录后，打包只需 Python 标准库。两款 Mac ZIP 的输出位于 build 目录，保留 Unix 启动权限，排除 Windows DLL 和批处理脚本。GitHub Actions 的 macOS 测试默认验证 Cocoa 壁纸绘制、点击穿透、签名、打包、解压、启动参数与配置复用。额外的宿主测试需要在分派时确认接受 REAPER 的许可协议。

## 构建 Native 安装包

使用上面的 4.1 Windows 原始发行 ZIP 、编译好的 Mac 扩展和 Win64 掌机动作模块。构建器从已校验的包中读取素材，使用本次编译的 Windows 背景和试听模块，加入仓库中的日夜主题、夜场底板和掌机脚本。生成的安装清单包含主题、掌机、启动图、轨道图标和对应系统的壁纸模块。运行 `Install.lua` 时可以选择将掌机启动逻辑合并到已有脚本。

```sh
python build_native.py MARINE_4.1_Preview_Standalone_Win64.zip
python tests/check_native.py build
```

模拟测试在临时目录执行 ZIP 内的安装器，检查素材完整性、取消、回退、已有启动脚本和重复安装。实际窗口绘制需在 REAPER 内验证。

## 验证发行文件

两平台的独立版、升级包和 Native 都构建完成后，运行 `python tests/check_distribution.py build`，检查六个安装包中是否混入外部资源或个人键位。Native 测试还会验证用户已有配置保持原样。

解压一个独立版，把其中包含 Profile 的目录传给屏幕测试，验证播放、暂停与停止时边框保持静止，马林动画仍会换帧。

```powershell
python tests/check_rim.py build/MARINE_4.8_Preview_Standalone_Win64
Get-FileHash -Algorithm SHA256 .\build\MARINE_4.8_Preview_Standalone_Win64.zip
```

将文件摘要与发行页同名 .sha256 文件对照。每个 ZIP 内还包含 SHA256SUMS.txt，供核对首次解压的文件。
