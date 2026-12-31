# MARINE // POCKET STAGE · macOS

Mac 提供 `Theme_macOS`，包含三套主题和掌机。请先安装 REAPER 7 Universal，完整解压后双击 `Start.command`。Full 和 MCP AddOn 仅适用于 Windows x64。

**看图操作**　解压后双击同目录的 Guide.html，可离线查看各页面的入口、快捷键和用法。先看“从这里开始”，点目录可直接跳到采样对比、插件编组或路由。

## 收起掌机，留住壁纸

Windows 按 **Ctrl + Shift + P**，Mac 按 **⌘ + Shift + P**。按一次收起掌机，再按一次唤回。关闭停靠标签、点掌机右上角的 × 或在掌机获得焦点时按 Esc，也会收起窗口。输入 BPM 时，Esc 先取消编辑。试听或拖放采样时，Esc 先停止试听或取消拖放。

收起后，动画、示波器和掌机控件停止刷新，编排区壁纸仍跟随当前配色。想彻底退出时，先唤回掌机，按住 Shift 点击掌机画面内右上角的 ×。只想关壁纸时，在 **BG** 菜单关闭背景。

快捷键随 REAPER 启动时加载。已有同键绑定时，打开主动作列表搜索 `MARINE: Show/hide Pocket Stage`，可自行改键。若找不到此动作，请确认已合并 UserPlugins 并重启。也可运行 `MARINE_VSTAGE_Panel.lua` 重新打开掌机。

REAPER 7 Universal 可从 https://www.reaper.fm/download.php 获取。包中不含 REAPER 程序、许可证或 Windows 插件。

## 从旧版升级

日常 REAPER 请先备份资源目录，再运行主题包的 Install.lua，保存工作后重启。未选择自动启动时，请从动作列表运行 MARINE_VSTAGE_Panel.lua。独立配置请解压到新目录，保留旧配置与工程。

掌机快捷键、试听、拖放预览和编排壁纸共用一个扩展。该扩展面向 macOS 11 及以上版本，包含 Apple 芯片和 Intel 64 位两种架构，使用临时签名，未经 Apple 公证。壁纸仍为实验功能。

在 Apple 芯片和 Intel Mac 上，用 REAPER 7.86 独立配置检查启动、六页绘制、三色切换、掌机收放和测试音电平。未测试实体声卡和中文输入法。

## 昼夜切换

新独立版从 Midnight Stage 启动。右击掌机顶栏的 DAY / NIGHT / BLUE 选择晴空日、午夜或澄澈午夜蓝。左击在晴空日和上次使用的深色之间切换。录音时暂时锁定换肤。原生菜单由 macOS 管理。

## 启动

1. 将对应构建的 Theme_macOS 包解压到个人目录内可写的固定位置。
2. 安装 REAPER.app。双击 Start.command 进入空白工作区。使用时请保留启动终端。
3. 等待插件扫描和掌机加载，在偏好设置中选择音频设备。直接从“应用程序”启动 REAPER 仍使用原配置。

独立配置在本文件夹的 Profile 目录内。首次启动会写入当时所在路径。若要移动或更新，先另存工程和录音，再将新包解压到新位置。不要把运行过的 Profile 公开分享。

掌机不需要 ReWire。Mac 独立配置默认关闭 ReWire 混音和启动检查。若 Intel Mac 首次启动 REAPER 时询问是否安装 ReWire，可以取消该安装。需要 ReWire 的用户可在 REAPER 偏好设置中自行启用。这不会改动原有 REAPER 配置。

## 系统不允许执行启动器时

请遵循 macOS 和设备管理策略。也可以直接使用 REAPER 的原生导入方式。以下步骤会改变当前 REAPER 使用的主题并添加一个动作，建议先记下原来使用的主题。

- 把 Profile/ColorThemes 中两份主题复制到 REAPER 资源目录的 ColorThemes，在主题菜单中选择 MarinePocketStage_Night。
- 把 Profile/Scripts/MarineVSTAGE 连同 assets 复制到资源目录的 Scripts 下，保留自己已有的 `__startup.lua`。在动作列表中选择加载 ReaScript，运行资源目录下的 `Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua`。
- 若需要壁纸和快捷键，再把 Profile/UserPlugins 里的扩展复制到资源目录的 UserPlugins，保存工作并重启。手动加载时，原来的偏好设置和启动脚本保持不变。需要时切回原主题。

## Mac 操作

- 使用鼠标右键、触控板辅助点按，或按住 Control 点按。BPM 小数点左右分别对应整数和百分位，按住上下拖动。每 4 个逻辑点调一步。
- BG 菜单可以调整壁纸和静态玻璃高光。日间还可选掌机走带插画，辅助点按切到下一张。夜间辅助点按 BG 切换透明度。
- 点 MARK 的 ALL 浏览标记，辅助点按 ALL 搜索。标记与时间线共用，删除会影响工程。
- 掌机自动适配自己的停靠宽度。若要给混音台留更多空间，请直接拖动两栏间的分隔线。建议掌机宽 680 到 960 点，高约 260 点。
- 星空标尺和自动移动混音台分隔线仍为 Windows 功能。
- 若误关掌机，从动作列表再次运行 MARINE_VSTAGE_Panel.lua。若仍未出现，确认完整解压且使用的是独立版启动器。

## 致谢

本项目为 DJMAX RESPECT V 非官方同人主题。曲目为 Miiro 的《To. Jealousy (feat. uyu)》。角色、画面与动画归 NEOWIZ、DJMAX Entertainment 及相应创作者所有。
