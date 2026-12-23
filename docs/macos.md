# MARINE // POCKET STAGE 4.9.1 · macOS 预览版

**看图操作**　解压后双击同目录的 Guide.html，可离线查看各页面的入口、快捷键和用法。先看“从这里开始”，点目录可直接跳到采样对比、插件编组或路由。

## 收起掌机，留住壁纸

Windows 按 **Ctrl + Shift + P**，Mac 按 **⌘ + Shift + P**。按一次收起掌机，再按一次唤回。关闭停靠标签、点掌机右上角的 × 或在掌机获得焦点时按 Esc，也会收起窗口。输入 BPM 时，Esc 先取消编辑。试听或拖放采样时，Esc 先停止试听或取消拖放。

收起后，动画、示波器和掌机控件停止刷新，编排区壁纸仍跟随日夜主题。想彻底退出时，先唤回掌机，按住 Shift 点击掌机画面内右上角的 ×。只想关壁纸时，在 **BG** 菜单关闭背景。

快捷键随 REAPER 启动时加载。已有同键绑定时，打开主动作列表搜索 `MARINE: Show/hide Pocket Stage`，可自行改键。若找不到此动作，请确认已合并 UserPlugins 并重启。也可运行 `MARINE_VSTAGE_Panel.lua` 重新打开掌机。

适用于 Apple 芯片与 Intel Mac。请先从 https://www.reaper.fm/download.php 安装 REAPER 7 的 macOS Universal 版。包中不含 REAPER 程序、许可证或 Windows 插件。

## 从旧版升级

4.9.1 的掌机快捷键、采样试听、拖放预览和编排壁纸共用一个扩展，升级时请同步更新 UserPlugins。适用于 macOS 11 及以上的 Apple 芯片和 Intel 64 位设备。自带 4 张日间图和 1 张夜间图。4.9.1 的原位试听尚未在 Mac 版 REAPER 中实测。扩展为本地临时签名，未经过 Apple 公证。系统可能要求用户确认是否允许加载。

- 使用日常 REAPER 时，请运行 4.9.1 Native 的 Install.lua。保存工作后完整退出并重新打开 REAPER。安装时没选自动启动的用户请从动作列表运行 MARINE_VSTAGE_Panel.lua。
- 旧独立版请先保存工作并退出，备份后按升级说明将 4.9.1 Update 的 Profile 合并到旧目录，保留原有设置。从原目录的 Studio.command 运行。首次试用可直接使用 4.9.1 Standalone。
- 选择 MARINE 主题。掌机上沿应显示 BG，夜间选择 10% 或 15%。切回日间可选其他图片。彻底退出掌机或切换到其他主题时，壁纸会自动隐藏。插件只读取当前工程布局，不创建轨道或媒体项。
- 若仍显示 ART 或 GLOW，说明扩展没有加载。检查当前 REAPER 资源目录中的 UserPlugins/reaper_marine_canvas.dylib，再检查系统提示。BG FILE? 表示缺图，请核对 Scripts/MarineVSTAGE/assets/arrange 下的文件。BG WAIT 表示暂未找到可用的编排视图。请反馈 Mac 芯片、系统版本、REAPER 版本和掌机按钮文字。
- 只需关闭壁纸时请在 BG 菜单选择关闭。要移除模块，退出 REAPER 后移出上述 dylib 文件即可。原生标尺、混音台和其他掌机功能可以独立使用。

## 昼夜切换

新独立版从 Midnight Stage 启动。点掌机上沿 DAY 切到日版，点 NIGHT 返回夜场。录音时暂时锁定换肤。原生菜单由 macOS 管理。

## 启动

1. 下载 `MARINE_4.9.1_Preview_Standalone_macOS.zip`。用系统归档实用工具完整解压，将得到的文件夹放在可写的固定位置，例如个人目录的“音乐”文件夹。
2. 确保 REAPER.app 已安装到“应用程序”中。双击 `Start.command` 打开十轨示例。若安装在其他位置，可以在弹窗中选择 REAPER。启动器会打开终端，使用期间请保留该窗口，正常退出 REAPER 后再关闭。
3. 等待首次插件扫描和掌机加载。第一次使用请在 REAPER 偏好设置中选择自己的音频设备。示例请另存，不要直接覆盖。
4. 退出示例后，双击 `Studio.command` 打开同一套独立配置。直接从“应用程序”打开 REAPER 仍使用原配置。

独立配置在本文件夹的 Profile 目录内。首次启动会写入当时所在路径。若要移动或更新，先另存工程和录音，再将新包解压到新位置。不要把运行过的 Profile 公开分享。

掌机不需要 ReWire。Mac 独立配置默认关闭 ReWire 混音和启动检查。若 Intel Mac 首次启动 REAPER 时询问是否安装 ReWire，可以取消该安装。需要 ReWire 的用户可在 REAPER 偏好设置中自行启用。这不会改动原有 REAPER 配置。

## 系统不允许执行启动器时

请遵循 macOS 和设备管理策略。也可以直接使用 REAPER 的原生导入方式。以下步骤会改变当前 REAPER 使用的主题并添加一个动作，建议先记下原来使用的主题。

- 把 Profile/ColorThemes 中两份主题复制到 REAPER 资源目录的 ColorThemes，在主题菜单中选择 MarinePocketStage_Night。
- 把 Profile/Scripts/MarineVSTAGE 连同 assets 复制到资源目录的 Scripts 下，保留自己已有的 `__startup.lua`。在动作列表中选择加载 ReaScript，运行资源目录下的 `Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua`。
- 若需要壁纸和快捷键，再把 Profile/UserPlugins 里的扩展复制到资源目录的 UserPlugins，保存工作并重启。打开 `Demo/MARINE_PocketStage_10Track_Template.rpp` 即可预览。手动加载时，原来的偏好设置和启动脚本保持不变。需要时切回原主题。

## Mac 操作

- 使用鼠标右键、触控板辅助点按，或按住 Control 点按。BPM 小数点左右分别对应整数和百分位，按住上下拖动。每 4 个逻辑点调一步。
- BG 菜单可以调整壁纸和静态玻璃高光。日间还可选掌机走带插画，辅助点按切到下一张。夜间辅助点按 BG 切换透明度。
- 点 MARK 的 ALL 浏览标记，辅助点按 ALL 搜索。标记与时间线共用，删除会影响工程。
- 掌机自动适配自己的停靠宽度。若要给混音台留更多空间，请直接拖动两栏间的分隔线。建议掌机宽 680 到 960 点，高约 260 点。
- 星空标尺和自动移动混音台分隔线仍为 Windows 功能。
- 若误关掌机，从动作列表再次运行 MARINE_VSTAGE_Panel.lua。若仍未出现，确认完整解压且使用的是独立版启动器。

## 致谢

本项目为 DJMAX RESPECT V 非官方同人主题。曲目为 Miiro 的《To. Jealousy (feat. uyu)》。角色、画面与动画归 NEOWIZ、DJMAX Entertainment 及相应创作者所有。
