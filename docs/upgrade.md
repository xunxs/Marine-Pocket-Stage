# MARINE 4.4 Preview 升级说明

Windows 更新包适用于本项目的 3.1.3、4.0、4.1、4.2 和 4.3 Preview 独立版。Mac 更新包适用于 4.0、4.1、4.2 和 4.3 Preview 独立版。日常 REAPER 已经装过 Native 版的用户，请关闭掌机后运行新版 Native 包中的 Install.lua。首次试用、单独安装主题、改过启动脚本，或希望直接体验预设深色菜单的 Windows 用户，请将新独立版解压到新目录。

1. 保存自己的工作，正常退出对应独立版。在原位置外备份整个旧目录。若改过 Profile/Scripts/__startup.lua，请先保留自己的启动逻辑。
2. 解压对应平台的 Update 包。把包内的 Profile 合并到旧独立版同名目录，仅覆盖同名文件。Windows 还可以同步 Source 中的配套源码。在 Mac 上请按住 Option 拖动 Profile 并选“合并”。如果只有“替换”，请取消并逐项复制包内文件，保留其他文件。
3. 从原目录运行 Studio.cmd 或 Studio.command。默认沿用原有主题和设备设置。点掌机右上角 NIGHT 进入夜场，点 DAY 返回日版。原来的独立版配置、工程和媒体文件不在补丁中。
4. Windows 菜单若仍为浅色，可在 REAPER 首选项的“常规 → 高级界面与系统设置”里打开实验性深色模式，保存工作后重启一次 REAPER。之后日夜换肤不必重启，原生菜单会维持系统设置。第三方插件界面可能保持原色。
5. 如需回退，先另存升级后改过的工程及录音，退出独立版并将备份还原到原路径。

本包仅适用于对应平台的 MARINE 独立目录。请勿用它覆盖日常 REAPER 资源目录。

Windows 和 Mac 版都可在掌机的 BG 菜单开启编排区壁纸。若曾替换过 `Profile/Scripts/MarineVSTAGE/assets/arrange` 中的同名图片，合并前请单独备份。Mac 版需一并合并 Profile/UserPlugins 下的实验性壁纸扩展，适用于 macOS 11 及以上。重启对应配置后，运行掌机并查看 BG。若仍显示 GLOW 或 ART，说明扩展未加载，请核对当前资源路径和系统提示。

升级后，掌机标题栏应显示 V4.4。将混音台拉高并给右侧留出足够宽度，三列列表上方会出现 FIND、BROWSE 和 MEDIA。缩回紧凑布局后，这些按钮会自动收起。
