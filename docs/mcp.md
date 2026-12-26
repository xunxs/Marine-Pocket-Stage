# MARINE MCP 1.1.0 · Windows x64

配合 REAPER 7 x64 和外接 agent 使用。首次设置需要联网和 64 位 Python，推荐 3.12。无需给 MARINE 提供模型密钥。

- [全家桶 · Windows x64](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v5.0.1/MARINE_5.0.1_Full_Win64.zip) 已含 5.0.1 日夜主题、掌机和 MCP。完整解压到新目录，双击 `Start.cmd` 进入独立空白工作区。没有示例工程或歌曲。
- [MCP 扩展 · Windows x64](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v5.0.1/MARINE_MCP_1.1.0_AddOn_Win64.zip) 适合在日常 REAPER 里接入或更新 MCP。请按下方 AddOn 步骤安装。无需掌机也可用动作列表管理授权。

[操作与限制](mcp-primitives.md) · [SHA-256 校验表](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v5.0.1/SHA256SUMS.txt)

## 已安装用户更新

**只更新掌机**　退出 REAPER 并备份后，将扩展包 `Profile/Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua` 替换到现有资源目录的 `Scripts/MarineVSTAGE` 中。包含发送恢复保护、混音台最低高度布局和左侧停靠修复。

**更新 MCP 1.1.0**　本次修订增加了工程修改标记、各工具的分页上限和错误恢复提示。如果已安装上一轮三款插件分页优化版（`75f8513`），只需从同一份最新 **MCP 扩展** 更新 `Scripts\MarineMCP` 下的 `Read.lua`、`Render.lua` 和 `server.py`。更早版本或不确定当前修订时，请更新下表的 4 个 MCP 文件，使用掌机时一并替换掌机脚本。

1. 等当前操作完成，退出 REAPER 并断开客户端的 MARINE 连接。
2. 找到正在使用的 REAPER 资源目录。独立版和全家桶使用各自的 `Profile`。先备份下表中的文件，再从扩展包的 `Profile` 按相同相对路径逐个替换。保留原有 `.venv`、客户端配置和掌机素材。

   | 资源目录下的位置 | 更新内容 |
   | --- | --- |
   | `UserPlugins` | `reaper_marine_read.dll` |
   | `Scripts\MarineMCP` | `Read.lua`、`Render.lua`、`server.py` |
   | `Scripts\MarineVSTAGE`（使用掌机时） | `MARINE_VSTAGE_Panel.lua` |

3. 重启 REAPER，选择 READ，重新加载 MCP 服务。调用 `marine_project_get({"full":true})`，确认返回布尔字段 `dirty` 且 `limits.timeline_page` 为 128。若缺少其中一项，请核对客户端使用的 `server.py` 与 `--profile` 路径并刷新工具列表。已正常连接的用户无需重新安装依赖。

`saved` 表示已有工程文件路径，`dirty` 表示 REAPER 标记了修改，两者可以同时为真。本次沿用版本号，核对修订时请比对安装文件和最新包中对应文件的 SHA-256。更早的 1.1.0 用户若还没有 `fx.writable_enum`，请同时替换 `Scripts\MarineMCP\probe.py`。

## Full 快速连接

1. 首次联网运行根目录的 `Setup_MCP.cmd`。看到 Ready 后，在目标工程的掌机顶栏选择 `MCP OFF → READ`。
2. 把解压目录路径交给能访问本地文件的 agent，附上这句话。

   > 请按这个目录里的 AGENTS.md 接入 MARINE，保留当前客户端的已有配置。连接后只读查询当前工程的速度、拍号和轨道数。

3. 设置脚本还会生成 `client.toml`，可按需合并其中的服务条目。若客户端使用 JSON，根目录的 `client.json` 已含本机 stdio 命令和参数。按下方的首次连接说明添加配置并重新加载。设置脚本不会擅自改动客户端。
4. `Check_MCP.cmd` 仅验证本机桥接。让 agent 实际调用 `marine_project_get` 并核对工程，确认客户端也已连接。空工程显示 0 条轨道是正常结果。

[查看 agent 连接说明](../src/mcp/full/connect.md) · [从当前源码构建两种 MCP 安装包](build.md#构建-marine-mcp)

## AddOn 安装

1. 在目标 REAPER 的 Options 菜单选择 Show REAPER resource path，记下打开的资源目录。独立版使用自己的 `Profile`。保存工作并退出这个实例。
2. 备份原有的 `Scripts\MarineVSTAGE\MARINE_VSTAGE_Panel.lua`。如果已安装其他 MCP 试用版，把旧的 `Scripts\MarineMCP` 和 `UserPlugins\reaper_marine_read.dll` 也移到备份目录。
3. 复制包内 `Profile\UserPlugins\reaper_marine_read.dll` 到目标的 `UserPlugins`，复制整个 `Profile\Scripts\MarineMCP` 到目标的 `Scripts`。已有 5.0.0 掌机时替换同路径的 `Scripts\MarineVSTAGE\MARINE_VSTAGE_Panel.lua`，保留原有 assets。更早的掌机请先用主题包升级。不要覆盖整个资源目录。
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

- 查询轨道、文件夹、路由、FX、参数、时间线、MIDI 和基础包络。可批量建轨、改名、建立发送、添加内置 FX、设置旁通和调整参数。
- 初始化空工程的速度与拍号，添加区域，生成短音色，编排或编辑 WAV 与 MIDI 片段。MIDI 音符替换会替换片段的全部音符，新音符写入通道 1。
- 在指定时间段写入或清除轨道音量、声像和 FX 参数的基础包络点。保留结束边界与区间外的点，邻段插值仍可能变化。暂不编辑 Automation Items。
- 在独立副本中比较轨道、总线或母带候选。整曲导出为工程旁 `Media` 里的 48 kHz 立体声浮点 WAV，最长 30 分钟。另存工程副本时共享原媒体。文件只新建，不覆盖，也不随工程撤销。
- 主要验证了内置插件和独立测试工程。大型工程、第三方插件、外部音源及硬件路由请先用副本验证。自动混音的判断由接入的客户端和模型完成。

1.1.0 还支持按引用加载已扫描的 VST/VST3、批量更新速度与拍号、编辑 MIDI CC 和播放移调、分批删除、设置父轨或主输出直通、批量生成采样，以及在导出后读取峰值、RMS 和超限警告。连接后检查 `marine_project_get({"full":true})` 的 `features` 判断当前服务支持哪些增量能力。

本次更新默认精简回执，所有工具可加 `"full":true` 读取原字段。写入成功的默认回执保留关键引用、回读值，并给出 `verified_count` 与 `operation_counts`，省略重复计划和完整参数集合。纯建轨批次较大时只返回数量汇总，仍可用原 `idempotency_key` 调用 `marine_changes_status`，再传 `full:true` 读取完整 `verified`、`changes` 和 `local_refs`。浏览轨道默认只列轨号和名称。按名查找会带回 `track_ref`，批量编辑可指定 `"fields":["track_ref"]`。切勿为了查看结果重复提交。

`track.set_gain.delta_db` 会加到当前推子位置。渲染中的状态会给出 `retry_after_ms`，按提示间隔轮询。文件只新建不覆盖，遇到 `OUTPUT_EXISTS` 时换 `stem` 重新预览。连续旋钮显示“分贝”“毫秒”“赫兹”时，可直接传 `-18 dB`、`18 ms`、`12 kHz`。单位不明时，请先核实目标对应的 `value_normalized`，不要猜换算。

给 `marine_fx_list` 传 `project_ref` 和 `fx_ref` 时可加 `"search":"freq"` [按名称查找插件参数](mcp-primitives.md#按名称查找插件参数)。默认每页 32 项，最多 64 项。核对返回的名称和当前值后再使用 `param_ref`。标有 `writable_enum:true` 的档位可直接用 `value_display` 指定，传 `full:true` 可查看选项。

换工程或重新绑定后遇到 `STALE_PLUGIN`，用 `marine_project_get` 刷新工程引用，再用 `marine_fx_list` 传当前 `project_ref` 和 `installed={"name_contains":"插件名"}` 获取新的 `plugin_ref`，核对目标轨再预览。遇到 `SESSION_LIMIT` 时先保存需要的回执，再切到 OFF，重新绑定同一工程并选择 ASK。重连后重新查询工程和对象引用，仅预览未完成的工作。

## 排查与卸载

- 找不到 Python 时安装 64 位 Python 3.12 并启用 Python Launcher。设置失败时检查写权限、路径长度和软件包下载连接。移动目录后请重新创建该目录内的 .venv，再运行 Setup 并更新客户端路径。
- `NOT_BOUND` 时先在正确实例选 READ 或 ASK。`BINDING_CHANGED` 或工具列表未更新时重启该客户端的 MCP 进程。超时或回复不确定时先查询原请求状态，避免重复写入。
- 遇到 `BUSY` 时查询正在执行的任务，原客户端可以用该任务的 `plan_id`、`idempotency_key` 和 `stop: true` 停止它。遇到 `RENDERER_DIALOG_BLOCKED` 时，离线副本已关闭，未导出音频。先看 `details.window_title`。若为 `VST Plug-in Scan`，`details.suspected_plugin` 可能给出正在扫描的插件文件名。请在 REAPER 检查扫描进度、授权提示和缺失媒体，处理后重新预览。
- 停用时选 OFF，并在客户端移除 marine 项。独立版在备份自己的工程和媒体后即可移走。AddOn 退出目标 REAPER 后移除安装的 DLL 和 MarineMCP 目录，恢复原掌机脚本及先前备份。

**开始前**　未保存工程可在停止走带后单独提交 `project.save_first`。当前标签将保存到本机录音目录下全新的 `<stem>/<stem>.rpp`。要指定位置，请先在 REAPER 中手动保存。Master FX 不开放写入。可以使用普通 Mix Bus 轨集中处理，添加发送后检查源轨直通，防止声音叠加。比较推子调整请用 `post_fader` 或 `master`。同轨 `post_fx` 位于推子前。

[工具与限制](https://github.com/xunxs/Marine-Pocket-Stage/blob/main/docs/mcp-lab.md) · [问题反馈](https://github.com/xunxs/Marine-Pocket-Stage/issues)
