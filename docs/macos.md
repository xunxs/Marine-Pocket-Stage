# MARINE // POCKET STAGE 4.1 · macOS 预览版

适用于 Apple 芯片与 Intel Mac。请先从 https://www.reaper.fm/download.php 安装 REAPER 7 的 macOS Universal 版。包中不含 REAPER 程序、许可证或 Windows 插件。

## 昼夜切换

新独立版从 Midnight Stage 启动。点掌机上沿 DAY 切到日版，点 NIGHT 返回夜场。录音时暂时锁定换肤。原生菜单由 macOS 管理。

## 启动

1. 下载 `MARINE_4.1_Preview_Standalone_macOS.zip`。用系统归档实用工具完整解压，将得到的文件夹放在可写的固定位置，例如个人目录的“音乐”文件夹。
2. 确保 REAPER.app 已安装到“应用程序”中。双击 `Start.command` 打开十轨示例。若安装在其他位置，可以在弹窗中选择 REAPER。启动器会打开终端，使用期间请保留该窗口，正常退出 REAPER 后再关闭。
3. 等待首次插件扫描和掌机加载。第一次使用请在 REAPER 偏好设置中选择自己的音频设备。示例请另存，不要直接覆盖。
4. 退出示例后，双击 `Studio.command` 打开同一套独立配置。直接从“应用程序”打开 REAPER 仍使用原配置。

独立配置在本文件夹的 Profile 目录内。首次启动会写入当时所在路径。若要移动或更新，先另存工程和录音，再将新包解压到新位置。不要把运行过的 Profile 公开分享。

掌机不需要 ReWire。Mac 独立配置默认关闭 ReWire 混音和启动检查。若 Intel Mac 首次启动 REAPER 时询问是否安装 ReWire，可以取消该安装。需要 ReWire 的用户可在 REAPER 偏好设置中自行启用。这不会改动原有 REAPER 配置。

## 系统不允许执行启动器时

请遵循 macOS 和设备管理策略。也可以直接使用 REAPER 的原生导入方式。以下步骤会改变当前 REAPER 使用的主题并添加一个动作，建议先记下原来使用的主题。

- 把 Profile/ColorThemes 中两份主题复制到 REAPER 资源目录的 ColorThemes，在主题菜单中选择 MarinePocketStage_Night。
- 在动作列表中选择加载 ReaScript，选择 `Profile/Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua` 并运行。保留旁边的 `assets` 目录。请不要覆盖自己已有的 `__startup.lua`。
- 打开 `Demo/MARINE_PocketStage_10Track_Template.rpp` 即可预览。手动加载时，原来的偏好设置、语言和启动脚本保持不变。需要时切回原主题。

## Mac 操作

- 使用鼠标右键、触控板辅助点按，或按住 Control 点按。BPM 小数点左右分别对应整数和百分位，按住上下拖动。每 4 个逻辑点调一步。
- 夜版点 GLOW 开关静态玻璃高光，点中间肖像换图。日版点 ART 选择走带插画和静态玻璃高光，辅助点按切到下一张。走带插画在底部停靠模式中显示。
- 点 MARK 的 ALL 浏览标记，辅助点按 ALL 搜索。标记与时间线共用，删除会影响工程。
- 掌机自动适配自己的停靠宽度。若要给混音台留更多空间，请直接拖动两栏间的分隔线。建议掌机宽 680 到 960 点，高约 260 点。
- Windows 的编排区整幅底图、星空标尺、自动移动混音台分隔线依赖 MarineCanvas.dll。本版使用原生编排区与标尺，保留日夜双主题、掌机动画、六页工作流和四张走带图。
- 若误关掌机，从动作列表再次运行 MARINE_VSTAGE_Panel.lua。若仍未出现，确认完整解压且使用的是独立版启动器。

## 致谢

本项目为 DJMAX RESPECT V 非官方同人主题。曲目为 Miiro 的《To. Jealousy (feat. uyu)》。角色、画面与动画归 NEOWIZ、DJMAX Entertainment 及相应创作者所有。简体中文语言包由王洛木制作，保留原署名与说明，请勿售卖语言包。
