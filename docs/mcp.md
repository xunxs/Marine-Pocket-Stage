# MARINE MCP 1.0.0 · Windows x64

把支持 stdio MCP 的客户端接入 REAPER。掌机顶栏的 MCP 按钮控制当前工程的访问权限，默认关闭。单独使用主题或掌机无需安装 Python 或连接 AI。

## 选一个下载包

[下载正式版](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/mcp-v1.0.0) · 每个 ZIP 都有独立的 SHA-256 校验文件。选用发布附件，GitHub 自动生成的源码包不含已编译扩展。

- **[Full 全家桶](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/mcp-v1.0.0/MARINE_MCP_1.0.0_Full_Win64.zip)** 适合从空白工作区开始。含 4.9.2 Preview 主题、掌机和 MCP 1.0.0，不含示例工程、模板或歌曲。完整解压到新目录，双击 `Start.cmd` 启动独立配置。
- **Standalone** 适合需要十轨示例的用户。自带 Pocket Stage 4.9.2 主题、MCP 掌机和十轨示例，使用独立配置。解压到新的可写目录，例如 `D:\MarineMCP`。双击根目录的 `Setup_MCP.cmd`，再用 `Start.cmd` 打开示例，或用 `Studio.cmd` 进入工作区。先将示例另存到自己的工程目录再编辑。
- **AddOn** 适合已有 4.9.2 的用户。先看下面的安装步骤。只用 REAPER 时也可通过动作列表控制 MCP。
- 请另装 Windows x64 版 REAPER 7。连接 MCP 还需要 64 位 Python，实测 REAPER 7.86、Python 3.12。未提供 macOS MCP 扩展。首次设置需要联网安装 Python 依赖，桥接本身不需要 API 密钥。

## Full 快速连接

1. 首次联网运行根目录的 `Setup_MCP.cmd`。看到 Ready 后，在目标工程的掌机顶栏选择 `MCP OFF → READ`。
2. 把解压目录路径交给能访问本地文件的 agent，附上这句话。

   > 请按这个目录里的 AGENTS.md 接入 MARINE，保留当前客户端的已有配置。连接后只读查询当前工程的速度、拍号和轨道数。

3. 如果需要手动添加，根目录的 `client.json` 已含本机 stdio 命令和参数。按下方的首次连接说明添加配置并重新加载。设置脚本不会擅自改动客户端。
4. `Check_MCP.cmd` 仅验证本机桥接。让 agent 实际调用 `marine_project_get` 并核对工程，确认客户端也已连接。空工程显示 0 条轨道是正常结果。

[查看 agent 连接说明](../src/mcp/full/connect.md) · [从已发布的独立包构建 Full](../build_full.py)

## AddOn 安装

1. 在目标 REAPER 的 Options 菜单选择 Show REAPER resource path，记下打开的资源目录。独立版使用自己的 `Profile`。保存工作并退出这个实例。
2. 备份原有的 `Scripts\MarineVSTAGE\MARINE_VSTAGE_Panel.lua`。如果已安装其他 MCP 试用版，把旧的 `Scripts\MarineMCP` 和 `UserPlugins\reaper_marine_read.dll` 也移到备份目录。
3. 复制包内 `Profile\UserPlugins\reaper_marine_read.dll` 到目标的 `UserPlugins`，复制整个 `Profile\Scripts\MarineMCP` 到目标的 `Scripts`。已有 4.9.2 掌机时再替换同路径的 `Scripts\MarineVSTAGE\MARINE_VSTAGE_Panel.lua`，保留原有 assets。不要覆盖整个资源目录。
4. 在**目标资源目录**内双击 `Scripts\MarineMCP\Setup_MCP.cmd`，完成后重启该实例。扩展不改键位。未装掌机时，在动作列表搜索 `MARINE MCP`，运行 `Bind current project read-only / disconnect` 或 `Bind current project for reviewed changes / disconnect`。再执行一次可断开。

## 第一次连接

1. 选择目标工程。点击掌机顶栏的 `MCP OFF`，先选 `READ`。如需验证，可在 Setup 同目录双击 `Check_MCP.cmd`，它只查询工程和前五个片段，结果只显示在本机终端。
2. 设置脚本在目标资源目录 `Scripts\MarineMCP` 下创建独立的 `.venv` 和 `client.json`。独立版从 `Profile` 下找。按客户端的 MCP 设置方式合并 `mcpServers` 中的 `marine` 项，保留其他服务器。支持逐项填写时，选择 stdio，照抄生成的 `command` 和 `args`，每个参数单独一项。
3. 让客户端重新加载 MCP，先试一句“只读查看当前工程的速度、拍号和轨道数，不修改工程”。需要写入时切到 `ASK`，再重连。试着说“预览新建两条轨道，分别叫 Kick 和 Bass”。确认预览后让客户端提交，在 REAPER 中核对。整批工程改动可以一次撤销。

## 工程权限

| 模式 | 效果 |
| --- | --- |
| OFF | 关闭连接，取消待确认及运行中的任务 |
| READ | 查询与预览，不能写入 |
| ASK | 每批或每个授权范围只确认一次，可拒绝或终止 |
| AUTO | 本次打开的工程完全授权。通过校验后自动执行，含写入、生成文件、渲染和请求短 WAV。切回 ASK 可终止自动任务 |
| LOST | 绑定已失效，请重新选择工程和模式，并让客户端重连 |

权限属于当前工程绑定，适用于同一 Windows 用户下能访问会话的本机程序。只在信任这些程序时开启 AUTO。收起掌机或重启客户端不会撤销授权。断开、重载工程或退出 REAPER 后需重新授权。切换读写工具集或重新绑定后请重连。掌机菜单的“连接状态 / 查看当前任务”可找回待确认窗口。

客户端可以把工具结果转交云端模型。默认只返回测量指标。只有明确指定接收方为 MCP 客户端并获得授权后，才允许取回最长 4 秒的音频。能否听到 WAV 取决于客户端及模型支持。请勿把会话文件或整个个人配置目录发给他人。

## 可以做什么

- 查询轨道、文件夹、路由、FX、参数、时间线、MIDI 和基础包络。可批量建轨、改名、建立发送、添加内置 FX 和调整参数。
- 初始化空工程的速度与拍号，添加区域，生成短音色，编排或编辑 WAV 与 MIDI 片段。MIDI 音符替换会替换片段的全部音符，新音符写入通道 1。
- 在指定时间段写入或清除轨道音量、声像和 FX 参数的基础包络点。保留结束边界与区间外的点，邻段插值仍可能变化。暂不编辑 Automation Items。
- 在独立副本中比较轨道、总线或母带候选。整曲导出为工程旁 `Media` 里的 48 kHz 立体声浮点 WAV，最长 30 分钟。另存工程副本时共享原媒体。文件只新建，不覆盖，也不随工程撤销。生成文件前请先保存工程。
- 主要验证了内置插件和独立测试工程。大型工程、第三方插件、外部音源及硬件路由请先用副本验证。自动混音的判断由接入的客户端和模型完成。

## 排查与卸载

- 找不到 Python 时安装 64 位 Python 3.12 并启用 Python Launcher。设置失败时检查写权限、路径长度和软件包下载连接。移动目录后请重新创建该目录内的 .venv，再运行 Setup 并更新客户端路径。
- `NOT_BOUND` 时先在正确实例选 READ 或 ASK。`BINDING_CHANGED` 或工具列表未更新时重启该客户端的 MCP 进程。超时或回复不确定时先查询原请求状态，避免重复写入。
- 停用时选 OFF，并在客户端移除 marine 项。独立版在备份自己的工程和媒体后即可移走。AddOn 退出目标 REAPER 后移除安装的 DLL 和 MarineMCP 目录，恢复原掌机脚本及先前备份。

[工具与限制](https://github.com/xunxs/Marine-Pocket-Stage/blob/mcp-v1.0.0/docs/mcp-lab.md) · [问题反馈](https://github.com/xunxs/Marine-Pocket-Stage/issues)
