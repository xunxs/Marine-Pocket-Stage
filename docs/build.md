# 构建与测试

在仓库根目录执行以下命令。示例环境为 Windows x64、Python 3.13 和 MinGW-w64。构建只写入工作目录，不会自动安装到 REAPER。测试不需要打开 REAPER。

## 生成掌机

```powershell
python build_panel.py
```

脚本通过 Python 标准库把 `src/panel` 中的像素字表、工作流、分页和速度模块合并到 `panel_src.lua`。输出为 `build/Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua`。要试用改动，请在解压后的独立版副本中关闭掌机，将生成的脚本放入 `Profile/Scripts/MarineVSTAGE`，保留旁边的 `assets` 目录。

## 运行模拟测试及构建主题

```powershell
python -m pip install -r requirements-dev.txt
python tests/check.py
python src/theme/build_theme.py
```

测试用 Lua 和模拟的 REAPER 接口运行实际面板逻辑，检查八种尺寸下的操作区域与状态变化。实际音频、窗口停靠及原生绘制需要在 REAPER 中复核。

主题输出到 `build/theme/MarinePocketStage.ReaperThemeZip`。素材预览输出到 `build/previews`。比较不同构建时请核对压缩包内各文件的内容，ZIP 时间戳可能变化。

## 构建 macOS 版

从 [4.0 预览版](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/v4.0-preview) 下载原始 Windows 独立包作为素材来源，保留 ZIP 格式。在存放该 ZIP 的仓库根目录运行以下命令。

```sh
python3 build_macos.py MARINE_4.0_Preview_Standalone_Win64.zip
```

脚本校验素材来源的 SHA-256，选取主题、掌机贴图、语言包及示例，再加入当前 Lua、Mac 配置与启动器。输出在 `build/`。构建只用 Python 标准库，支持从其他系统打包，ZIP 内保留 Unix 执行权限。

手动运行 GitHub Actions 的 macOS 测试时，默认只验证打包、解压、启动参数与配置复用。接受 REAPER 7.86 的许可协议后，可在分派时勾选额外的宿主测试，在临时 Mac 中打开示例并检查掌机六个页面。

## 编译 Windows 背景模块

安装支持 C++17 的 64 位 MinGW-w64 工具链，确保在 PowerShell 中能执行 `g++.exe`。

```powershell
.\src\canvas\Build.ps1
```

输出为 `src/canvas/MarineCanvas.dll`。测试前先关闭独立版，再替换测试副本中 `Profile/Scripts/MarineVSTAGE/assets/arrange` 下的同名文件。该模块负责背景、标尺和底栏分配。

## 启动配置与发布校验

`src/launcher` 保留了独立版使用的启动器、配置模板和启动脚本。请结合完整发行包中的资源使用。运行过的 Profile 会产生本机路径、历史记录和配置，不要提交到仓库。

每个发行包旁边都有同名的 `.sha256` 文件。在下载目录运行以下命令，将输出与对应文件中的摘要对照。

```powershell
Get-FileHash -Algorithm SHA256 .\MARINE_4.0_Preview_Standalone_Win64.zip
Get-FileHash -Algorithm SHA256 .\MARINE_4.0_Preview_Update_3.1.3.zip
```
