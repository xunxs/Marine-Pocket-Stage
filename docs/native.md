# MARINE 5.3.0 · 安装到正在使用的 REAPER 7

**只试主题和掌机**　把对应平台的主题包完整解压到新的可写目录。Windows 双击 `Start.cmd`，Mac 双击 `Start.command`。这会打开独立配置，不用运行 `Install.lua`。

**要安装到当前 REAPER**　下方的 `Install.lua` 会写入当前资源目录。选“是”和“否”都会安装，选“取消”才会退出。

安装后可在资源目录的 Scripts/MarineVSTAGE/MARINE_BUILD.json 查到产品版本、构建号、平台和完整源码提交。档案标注的是随包交付的版本。手工改动后请另与可信原包比对。

**看图操作**　解压后双击同目录的 Guide.html，可离线查看各页面的入口、快捷键和用法。先看“从这里开始”，点目录可直接跳到采样对比、插件编组或路由。

## 安装

1. 完整解压 ZIP，让 Install.lua 和 Profile 文件夹保持相邻。不要把 ZIP 拖进 REAPER 或导入为配置预设。
2. 打开你平时用的 REAPER，停止播放或录音。旧掌机正在运行时，先按住 Shift 点掌机画面内的 × 彻底退出。
3. 选择“动作 → 显示动作列表 → 新建动作 → 加载 ReaScript”（Actions → Show action list → New action → Load ReaScript），选中解压后的 Install.lua。在动作列表中选中它，点击“运行”（Run）。
4. 选“是”启用随 MARINE 主题启动掌机，选“否”保留现有启动方式。这两项都会安装并打开掌机，沿用当前 MARINE 配色，首次安装默认午夜。选“取消”不安装。
5. 安装后保存工作并重启一次 REAPER，加载掌机快捷键扩展。看到 MARINE // POCKET STAGE 标签后，右击掌机顶栏的 DAY / NIGHT / BLUE 选择晴空日、午夜或澄澈午夜蓝。左击在晴空日和上次使用的深色之间切换。如掌机只有一条细带，请向上拖动停靠区的分隔线。若误关掌机，点击原生走带栏右侧带向上箭头的翼心掌机图标。安装完成后可从动作列表移除 Install.lua。

Windows 快捷键和采样试听由 UserPlugins/reaper_marine_deck.dll 提供。Mac 快捷键、采样试听、拖放预览和壁纸共用 UserPlugins/reaper_marine_canvas.dylib。安装器不会覆盖 reaper-kb.ini。旧版扩展可能仍在运行，安装后请保存工作并完整重启一次 REAPER。

## 收起掌机，留住壁纸

点「收起掌机」保留壁纸。若调音台和原生走带都隐藏了，先在「视图」里显示其中一个。也可用快捷键，Windows 按 **Ctrl + Shift + P**，Mac 按 **⌘ + Shift + P**。按一次收起掌机，再按一次唤回。关闭停靠标签、点掌机右上角的 × 或在掌机获得焦点时按 Esc，也会收起窗口。输入 BPM 时，Esc 先取消编辑。试听或拖放采样时，Esc 先停止试听或取消拖放。

收起后，动画、示波器和掌机控件停止刷新，编排区壁纸仍跟随当前配色。想彻底退出时，先唤回掌机，按住 Shift 点击掌机画面内右上角的 ×。只想关壁纸时，在 **BG** 菜单关闭背景。

快捷键随 REAPER 启动时加载。已有同键绑定时，打开主动作列表搜索 `MARINE: Show/hide Pocket Stage`，可自行改键。若找不到此动作，请确认已合并 UserPlugins 并重启。也可运行 `MARINE_VSTAGE_Panel.lua` 重新打开掌机。

已经拖入夜间主题，却只看到轨道卡片？直接运行本包的 Install.lua 即可补齐组件，无需先卸载主题。请按平台选择 `Theme_Win64` 或 `Theme_macOS`。

## 保留自己的工作区

安装器使用当前 REAPER 的资源目录，保留声卡、插件、快捷键和已有工具栏。不会重排现有采样器、总线和混音台。希望掌机在右下角时，请将 MARINE 标签拖到混音台右侧。原生走带可按需从“视图”菜单隐藏。需要启动图时，在首选项中选择资源目录下的 Data/MARINE_PocketStage_Splash.bmp。

Windows x64 包含编排背景、标尺横幅和混音台分栏模块。检查掌机上沿 BG 菜单，开启星空标尺并选择 10% 底图。安装器保留已有的 BG 设置。工程有标记或变速点时，标尺装饰会简化。若 BG 菜单缺失，请检查资源目录的 Scripts/MarineVSTAGE/assets/arrange/MarineCanvas.dll 是否完整。含非英文字符的路径加载失败时，掌机会调用系统 Windows PowerShell 转换本机文件路径后重试。若仍无法加载，可在纯英文路径下启动独立配置。

Mac 版包含实验性壁纸扩展 UserPlugins/reaper_marine_canvas.dylib，适用于 macOS 11 及以上。保存工作后重启 REAPER 一次，运行掌机并点上沿 BG 选择透明度。若显示 GLOW 或 ART，说明扩展尚未加载。扩展未经过 Apple 公证，请查看系统提示和当前资源目录。BG FILE? 表示缺图，BG WAIT 表示未找到可用的编排视图。独立配置的启动与排查见 Mac 主题包内的 Portable.txt。

若要更换独立配置的存放位置，请在新位置重新解压原包，再单独迁移需要的个人设置。

## 备份与回退

安装器在写入前检查文件。更改同名文件时，旧文件备份在资源目录 MARINE_Backups 对应时间的子目录。可从“选项 → 显示 REAPER 资源路径”找到它。安装器无法恢复之前手工覆盖的个人文件。

回退时彻底退出掌机，切回原主题，从动作列表移除掌机动作。正常退出 REAPER 后，仅恢复对应的备份，新增文件按 ZIP 中 Profile 文件夹的相对路径逐项处理。在 Scripts/__startup.lua 中只移除 BEGIN MARINE POCKET STAGE 到 END MARINE POCKET STAGE 之间的内容（包含两行标记）。保留自己的其他脚本。

非官方同人主题。角色、画面与动画归 NEOWIZ、DJMAX Entertainment 及相应创作者所有。
