# 升级到 Pocket Stage 5.0.1 和 MARINE MCP 1.1.0

保存工程，确认工程和录音已在安装目录之外。先在 REAPER 的 Options 菜单选择 Show REAPER resource path，记下实际资源目录。退出 REAPER 后备份整个资源目录。保留旧安装包和旧配置，直到确认新版本可用。

## 从 5.0.0 更新掌机

如果已装 Pocket Stage 5.0.0，退出 REAPER 并备份后，从任一新版包的 `Profile/Scripts/MarineVSTAGE` 取出 `MARINE_VSTAGE_Panel.lua`，只替换资源目录下 `Scripts/MarineVSTAGE` 中的同名文件。全家桶和独立版的资源目录就是各自的 `Profile`。保留原素材、键位和工程。重开掌机，点顶栏双翼左边的小窗图标试用竖排布局。

已完成上次 MCP 1.1.0 更新的用户无需重装服务。更早的 MCP 安装可参照[更新清单](mcp.md#已安装用户更新)核对。

## 日常 REAPER

完整解压对应系统的 Theme 包。在原来的 REAPER 中通过动作列表运行新包根目录的 Install.lua。按提示选择是否开机启动掌机，保存工作后重启。确认日夜主题、掌机和原有键位。不要把包内 Profile 整个覆盖到资源目录。

## 独立配置和全家桶

解压到新的可写目录。双击 Start.cmd 或 Start.command 进入空白工作区，选择音频设备，核对插件路径，再打开自己的工程副本。全家桶已含主题和 MCP。需要迁移时，只导入自己保存的键位和预设，避免用旧版脚本、扩展或启动配置覆盖新版本。

## Windows MCP

全家桶首次联网运行根目录的 Setup_MCP.cmd。日常安装或只更新 MCP 请按扩展包内 MCP.txt 的 AddOn 步骤，配套替换 DLL、脚本和掌机入口。重新生成客户端连接配置，保留其他服务。重启并在目标工程选 READ，核对轨道数和速度后再按需授权。请勿同时连接新旧两个 MARINE 服务。

## 回退

独立配置可直接从旧目录启动。日常安装请先退出 REAPER，保留更新后新增的工程和设置，再恢复备份的资源目录。使用 MCP 时同步恢复原客户端服务路径。
