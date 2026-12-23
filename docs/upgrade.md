# MARINE 4.9.2 Preview 升级说明

**看图操作**　解压后双击同目录的 Guide.html，可离线查看各页面的入口、快捷键和用法。先看“从这里开始”，点目录可直接跳到采样对比、插件编组或路由。

4.9.2 更新了日夜钢琴窗和 Windows 播放线。升级独立版前，请先保存工程并完整退出 REAPER。同步合并 Profile/ColorThemes 和 Profile/Scripts，保留 Scripts/MarineVSTAGE/assets/arrange 里的新版 MarineCanvas.dll（仅 Windows）。重启后，掌机上方的 WHEEL / PRECISE / FLOW 菜单可独立开关“钢琴窗平滑播放线”。

4.9.1 增加文件夹折叠按钮和小窗视图。请同时合并 Profile/ColorThemes 和 Profile/Scripts，旧版日夜主题缺少折叠按钮。覆盖前备份个人修改。

4.9 新增原位试听、工程候选托盘和原文件定位。请同时合并 Profile/Scripts 和 Profile/UserPlugins，完整退出并重新启动 REAPER。拉高掌机所在的停靠区，点 SAMPLES → OPEN 选择采样文件夹。点四角图标展开采样库即可看到 LOCATE、IN MIX 和 BASKET。IN MIX 跟随工程电平，请先调低监听音量。

## 收起掌机，留住壁纸

Windows 按 **Ctrl + Shift + P**，Mac 按 **⌘ + Shift + P**。按一次收起掌机，再按一次唤回。关闭停靠标签、点掌机右上角的 × 或在掌机获得焦点时按 Esc，也会收起窗口。输入 BPM 时，Esc 先取消编辑。试听或拖放采样时，Esc 先停止试听或取消拖放。

收起后，动画、示波器和掌机控件停止刷新，编排区壁纸仍跟随日夜主题。想彻底退出时，先唤回掌机，按住 Shift 点击掌机画面内右上角的 ×。只想关壁纸时，在 **BG** 菜单关闭背景。

快捷键随 REAPER 启动时加载。已有同键绑定时，打开主动作列表搜索 `MARINE: Show/hide Pocket Stage`，可自行改键。若找不到此动作，请确认已合并 UserPlugins 并重启。也可运行 `MARINE_VSTAGE_Panel.lua` 重新打开掌机。

Windows 更新包适用于本项目的 3.1.3、4.0、4.1、4.2、4.3、4.4、4.5、4.6、4.7、4.8、4.9 和 4.9.1 Preview 独立版。Mac 更新包适用于 4.0、4.1、4.2、4.3、4.4、4.5、4.6、4.7、4.8、4.9 和 4.9.1 Preview 独立版。日常 REAPER 已经装过 Native 版的用户，请退出掌机后运行新版 Native 包中的 Install.lua。首次试用、单独安装主题、改过启动脚本，或希望直接体验预设深色菜单的 Windows 用户，请将新独立版解压到新目录。

1. 保存自己的工作，正常退出对应独立版。在原位置外备份整个旧目录。若改过 Profile/Scripts/__startup.lua，请先保留自己的启动逻辑。
2. 解压对应平台的 Update 包。把包内的 Profile 合并到旧独立版同名目录，仅覆盖同名文件。两平台都要合并 Profile/UserPlugins 才能使用快捷键。Windows 还可以同步 Source 中的配套源码。在 Mac 上请按住 Option 拖动 Profile 并选“合并”。如果只有“替换”，请取消并逐项复制包内文件，保留其他文件。
3. 从原目录运行 Studio.cmd 或 Studio.command。默认沿用原有主题和设备设置。点掌机右上角 NIGHT 进入夜场，点 DAY 返回日版。原来的独立版配置、工程和媒体文件不在补丁中。
4. Windows 菜单若仍为浅色，可在 REAPER 首选项的“常规 → 高级界面与系统设置”里打开实验性深色模式，保存工作后重启一次 REAPER。之后日夜换肤不必重启，原生菜单会维持系统设置。第三方插件界面可能保持原色。
5. 如需回退，先另存升级后改过的工程及录音，退出独立版并将备份还原到原路径。

本包仅适用于对应平台的 MARINE 独立目录。请勿用它覆盖日常 REAPER 资源目录。

Windows 和 Mac 版都可在掌机的 BG 菜单开启编排区壁纸。若曾替换过 `Profile/Scripts/MarineVSTAGE/assets/arrange` 中的同名图片，合并前请单独备份。Mac 版需一并合并 Profile/UserPlugins 下的实验性壁纸扩展，适用于 macOS 11 及以上。重启对应配置后，运行掌机并查看 BG。若仍显示 GLOW 或 ART，说明扩展未加载，请核对当前资源路径和系统提示。

升级后，掌机标题栏应显示 V4.9.2。将混音台拉高并给右侧留出足够宽度，中栏顶部常驻 FX CHAIN 和 FX LIBRARY，右栏顶部常驻 ROUTING 和 SAMPLES，MEDIA 在 SAMPLES 页内。缩回紧凑布局后，这些按钮会自动收起。

掌机内试听需要同步更新 UserPlugins 中的扩展。Windows 使用 reaper_marine_deck.dll，Mac 使用 reaper_marine_canvas.dylib。看到 RESTART FOR PREVIEW 时，保存手头工作后正常退出并重新打开 REAPER。试听前先调低设备音量。
