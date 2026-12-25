# 升级到 Pocket Stage 5.0.1 和 MARINE MCP 1.1.0

保存工程，确认工程和录音已在安装目录之外。先在 REAPER 的 Options 菜单选择 Show REAPER resource path，记下实际资源目录。退出 REAPER 后备份整个资源目录。保留旧安装包和旧配置，直到确认新版本可用。

## 更新 5.0.1 掌机布局

从任一最新安装包的 `Profile/Scripts/MarineVSTAGE` 取出 `MARINE_VSTAGE_Panel.lua`。退出 REAPER 并备份后，只替换资源目录下 `Scripts/MarineVSTAGE` 中的同名文件。独立版和全家桶的资源目录是各自的 `Profile`。保留现有配置、素材和 MCP 文件。

把掌机停靠在混音台旁边，拉低停靠区即可检查效果。掌机顶栏应贴齐上沿，拉高后下方工作区仍会在原来的高度出现。此脚本也包含左侧停靠修复。

## 修复 5.0.1 左侧停靠

按上方步骤更新脚本后，重新打开掌机，点顶栏双翼左边小窗图标旁的三角，选择「停靠到左侧」。如果弹出首次设置提示，确认后会先使用靠左浮窗，下次启动 REAPER 时自动停靠。若预留位置已有其他标签，可按提示把掌机标签拖到主窗口最左边缘。

## 从 5.0.0 更新掌机

如果已装 Pocket Stage 5.0.0，退出 REAPER 并备份后，从任一新版包的 `Profile/Scripts/MarineVSTAGE` 取出 `MARINE_VSTAGE_Panel.lua`，只替换资源目录下 `Scripts/MarineVSTAGE` 中的同名文件。全家桶和独立版的资源目录就是各自的 `Profile`。保留原素材、键位和工程。重开掌机，点顶栏双翼左边的小窗图标试用竖排布局。

只用 5.0.1 主题和掌机时，无需为 MCP 小更新重新安装。已安装 MCP 或全家桶的用户按下方 Windows MCP 步骤更新。

## 日常 REAPER

完整解压对应系统的 Theme 包。在原来的 REAPER 中通过动作列表运行新包根目录的 Install.lua。按提示选择是否开机启动掌机，保存工作后重启。确认日夜主题、掌机和原有键位。不要把包内 Profile 整个覆盖到资源目录。

## 独立配置和全家桶

解压到新的可写目录。双击 Start.cmd 或 Start.command 进入空白工作区，选择音频设备，核对插件路径，再打开自己的工程副本。全家桶已含主题和 MCP。需要迁移时，只导入自己保存的键位和预设，避免用旧版脚本、扩展或启动配置覆盖新版本。

## Windows MCP

全家桶首次联网运行根目录的 Setup_MCP.cmd。日常安装请按扩展包内 MCP.txt 的 AddOn 步骤操作。

如果只更新原 5.0.1 全家桶或 MCP 1.1.0，请下载最新版 Windows MCP 扩展。等任务结束，关闭 REAPER 和 MCP 服务并备份后，从同一包的 Profile 按原路径替换 `UserPlugins\reaper_marine_read.dll` 和 `Scripts\MarineMCP` 里的 `Read.lua`、`Render.lua`、`server.py`。保留 Python 环境和连接配置。重启并选 READ，重连后用 `marine_project_get({"full":true})` 核对 `features` 包含 `fx.param_search`，且 `marine_fx_list` 提供 `search` 参数。更早版本见扩展包内 MCP.txt。

## 回退

独立配置可直接从旧目录启动。日常安装请先退出 REAPER，保留更新后新增的工程和设置，再恢复备份的资源目录。使用 MCP 时同步恢复原客户端服务路径。
