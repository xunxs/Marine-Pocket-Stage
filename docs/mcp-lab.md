# MARINE MCP · 接口与验证记录

普通用户请先看 [MCP 安装与权限](mcp.md)。本文面向开发者，记录 Windows 独立测试环境、接口示例和分阶段验证结果。涉及七轨样例、自动测试、开发机命令和历次限制的段落仅适用于对应的测试版本。

[接入、插件、速度与 MIDI](mcp-primitives.md) · [时间线编辑](#在已绑定工程中编排素材) · [区间包络](#区间包络) · [本地文件输出](#本地文件输出) · [FX](#阶段-4-的批量操作与-fx) · [音频与范围授权](#阶段-5-的测量候选与授权) · [架构](mcp-architecture.md)

## 先试只读查询

在生成的 `build/MCP-lab-*/` 文件夹内运行。每次构建会生成一个新文件夹。请使用本次构建的启动脚本与客户端，不要混用旧版 DLL 和脚本。可直接体验[轨道与发送](#阶段-3-的整批确认与写入)、[批量操作与 FX](#阶段-4-的批量操作与-fx) 、[两轮试听](#在七轨样例中试听) 或[母带反馈](#让客户端听到工程处理后的声音)。

1. 在 PowerShell 运行 `.\start.ps1`。它用 `-newinst -cfgfile` 启动独立 REAPER，打开七轨 `lab.rpp`（母带反馈样例开启主输出，其他样例默认静音）。无需运行掌机。
2. 在这个实例的动作列表里搜索 `MARINE MCP`，执行 **Bind current project read-only / disconnect** 一次。启动时默认关闭。**Show binding status / pending review** 显示工程名、当前实例 PID、权限和最近连接的本地桥接进程 PID。
3. 运行 `.\probe.ps1`。它用官方 Python SDK 走真实 stdio 握手和工具调用，无需模型、网络服务或 API 密钥。第一条结果的 `connection` 应为 `connected`，对应 Kick 1/2 → Bass 3/4。第二条应为 `AMBIGUOUS_TRACK`，候选是 Drums 和 Orchestra 下的两条 Snare。接着查询 Orchestra，分别预览 Kick → Bass 和 Kick → Orchestra。前者已满足，后者需要扩声道。两次结果都应显示 `writes_performed` 为 0。
4. 再次执行 **Bind** 立即撤销授权，或退出该 REAPER 实例。重新绑定后重启客户端进程，避免旧进程自动转向其他工程。

可选的 `client.json` 只包含本机 stdio 启动配置，可供支持该格式的客户端参考。路径随工作树和虚拟环境变化。未自动注册到任何客户端。接入外部模型前请考虑工程名、轨道名、插件名和路由等信息是否适合交给该客户端。授权粒度是本机 Windows 用户和独立配置，同一用户下能读到会话文件的程序也能发起查询，启用写入申请时也可以提交待核对的计划。PID 用于识别桥接进程，不能证明模型身份。

## 从掌机切换本次工程的权限

带 `--deck` 的实验包会启动掌机，默认 `MCP OFF`。点顶栏滚轮设置左侧的 **MCP** 按键选择模式。按键只在加载了实验扩展的实例里出现。可以先选模式，再连接客户端。

| 按键 | 当前工程的行为 |
| --- | --- |
| OFF | 断开绑定，取消未完成的任务并清除自动同意 |
| READ | 只读查询与预览，不允许提交修改 |
| ASK | 每批或每个任务范围由用户确认一次 |
| AUTO | 金色按键。完全授权，后续通过校验的请求自动执行，不弹确认窗 |
| LOST | 原工程已切换或重新加载。选择新模式，再让客户端重新连接 |

**完全授权适用于本次工程绑定下所有能接入的本机客户端。** 这些客户端可以提交现有工具支持的写入、离线渲染，并在显式指定 `recipient=mcp_client` 时取得 WAV。客户端可能继续将音频发送给云端模型。仅在信任当前接入环境时启用。只读和逐批确认用户无需开启此选项。

- `ASK` 和 `AUTO` 之间可直接切换。已经弹出的待确认请求仍由用户处理。切回 `ASK` 会终止正在运行的自动任务。切换读写工具集或重绑工程后需重新连接 MCP 客户端。
- 掌机中尚未应用的 B 需要[显式选取和本机确认](mcp-primitives.md#掌机正在比较-a-和-b)。取 B 的计划在 AUTO 下也需要本机确认。
- 收起掌机、切换日夜、保存工程和客户端重连都不会撤销授权。断开绑定、重新加载工程或重启 REAPER 后不会自动恢复授权。设置只存在于宿主内存中，不写入 RPP、主题或配置。重启默认未绑定，选择 `ASK` 可恢复逐批确认。
- 自动模式下可用 **MCP → 连接状态 / 查看当前任务** 找回 A/B 试听和终止按钮。只终止单个任务不会撤销本次工程的权限。正在执行的任务及其音频仍归原桥接进程，客户端重连可以启动新任务，不能接管旧任务。
- 主机仍会校验计划、目标、录音状态、时限和参数范围。通过 `marine_project_get` 读取 `auto_approve`、`confirmation_required`。预览的 `confirmation` 为 `automatic` 或 `required`，最终以提交时的宿主权限为准。模型没有设置权限的 MCP 工具。
- 没有启动掌机时，可用 REAPER 动作 **MARINE MCP: Toggle full access for this open project (writes, render and WAV)**。已绑定只读的实例需先断开。此动作与掌机共用同一份宿主状态。

## 预览掌机风格的确认窗

只看外观时，运行新实验目录的 `start.ps1`，在动作列表中执行 **MARINE MCP: Show simulated confirmation (no changes)**。无需先绑定，也无需启动掌机、MCP 客户端或音频服务。模拟窗显示一条固定的 Kick → Bass 侧链示例。再次执行可找回窗口。模拟同意、拒绝、关闭、切换工程、断连、开始录音或 30 秒超时均只结束演示。

新生成的交互实验配置自带 Hot Debut 和 Midnight 两份 REAPER 主题，默认使用 Midnight。在 REAPER 的选项菜单切换主题，打开的窗口也会更新配色。其他主题使用浅色。标题栏可拖动，关闭键位于右上角。连接状态窗只提供查看和关闭。模拟窗和状态窗都不能批准请求。

有真实请求时，**Show binding status / pending review** 会调出原有确认窗。确认前请核对工程、桥接进程和完整清单。清单过长可滚动，倒计时和按键保持可见。关闭待确认窗口即拒绝，关闭运行中的窗口会终止任务。

## 八个只读与预览工具

默认精简回执。所有工具可在请求顶层传 `"full":true` 获取原字段，下文完整示例按此方式读取。精确查目标声道时默认只列匹配的发送。

| 工具 | 使用约定 |
| --- | --- |
| `marine_project_get` | 默认返回工程引用、权限、轨道总数、播放录音状态、工程时长、当前位置（秒与四分音符）、该位置的速度和拍号。宿主版本、取样时刻、能力与限制见详情。`context=["areas"]` 按需读[剃刀框和选轨时间范围](mcp-primitives.md#框选一段) |
| `marine_tracks_list` | 必填 `project_ref`。可用 `name_contains` 做字面子串过滤，`fields` 指定需要的属性，`item_count` 可核对每轨片段数。默认或传 `[]` 只列轨名和轨号，按名查找附带引用。批量取引用传 `"fields":["track_ref"]`。默认 64 条，最多 256 条。带上原条件，将 `next_cursor` 作为下一页的 `cursor` |
| `marine_routing_get` | 可按精确轨名 `track_name` 直接查询，也可给出 `project_ref` 和 `track_refs`。方向为 `sends`、`receives` 或默认的 `both`。返回对端、父轨、发送位置、声道起点与宽度、增益、静音、MIDI 开关和主发送状态 |
| `marine_fx_list` | 给出 `project_ref` 和 `track_refs`。按先序列出轨道 FX、实例及父容器引用、容器内位置和启用状态。可选主控树与[实例报告延迟](#实例报告延迟)。`name` 沿用掌机显示名，另列可取得的用户别名 `alias` 和插件原名 `plugin_name`。也可传普通轨 `fx_ref` 分页读取单个实例的参数。还可传 `installed` 查询已扫描的 VST/VST3。不返回输入 FX、插件路径或声音 |
| `marine_audio_measure` | 读取指定轨道的 FX 前片段，返回采样峰值、RMS 和左右声道相关性。需要工程与轨道引用、信号位置和时间范围 |
| `marine_timeline_get` | `view` 默认 `items`，可传 `track_ref` 过滤。`markers` 同时列出标记和区域。`notes` 和 `cc` 可传一个 `item_ref` 或一组 1–16 个 `item_refs`。批量时核对 `failed_count` 和每项结果。`tempo` 读取工程的速度与拍号图。每页最多 128 项，按原条件传回 `next_cursor` |
| `marine_envelope_get` | 指定轨道音量、声像或 FX 参数，读取时间段内的基础包络点、实际单位、曲线和写保护原因。每页最多 256 点 |
| `marine_changes_preview` | 使用当前工程和目标引用，预览工程初始化、速度图、区域、轨道、片段、发送、FX（含旁通）、推子、包络、本地文件及任务范围。返回差异、潜在回路或已满足的状态 |

支持 `deck.point` 的 Windows 宿主还会列出 `marine_deck_point`。它会在掌机上显示一条可忽略的提示，所以标为有界面副作用。此时 READ 共 9 个工具，ASK 和 AUTO 共 12 个。框选复用现有工具。除 `marine_changes_apply` 外没有工具能提交工程写入。双向用法见[掌机双向指认](mcp-primitives.md#掌机双向指认)。

只查一条直接发送时可以先调用 `marine_routing_get`，无需先遍历工程。

```json
{
  "track_name": "Kick",
  "direction": "sends",
  "destination_name": "Bass",
  "destination_pair_first": 3
}
```

- `connected` 表示至少一条直连音频发送覆盖目标两个声道。声道从 1 开始，单声道和关闭音频的 MIDI 发送不会误报为双声道。发送即使已静音仍算建立，须单独看 `muted` 和 `silent_gain`。接通不代表压缩器已接收信号。
- `not_connected` 表示已定位两端，查不到覆盖该声道对的单条直连。没有推断文件夹回路、两路单声道组合或 FX 引脚。
- 遇到重名、缺失和过期引用时按 `unknown` 处理。检查错误码与候选，再按 `track_ref` 查询。重名目标可通过对端引用逐条比对。匹配忽略 ASCII 大小写，中文按原文匹配。名称一律视为数据。
- 路由查询最多 32 条轨道，FX 查询最多 80 条轨道，每次合计最多 512 条路由或 FX。普通请求上限 16 KiB，含 MIDI 或密集包络点列的批次最多 256 KiB，回包上限 512 KiB。过大时拆分请求。硬件输出仅返回数量。轨号和 FX 同级位置从 1 开始，发送索引从 0 开始且可能变化。
- 大量路由可按单轨、单方向翻页。传 `project_ref`、只含一个引用的 `track_refs`、`direction`（`sends` 或 `receives`）和 `limit`（1 至 512），后续带上 `cursor`。不混用目标过滤，避免拿一页数据断言没有连接。单轨 FX 超过上限时暂不支持翻页。
- 轨道游标跟踪匹配结果的引用、位置和文件夹关系。路由游标跟踪有序的对端和声道映射。推子或全局计数单独变化不会让游标失效。属性在每页读取时取样，不保证多页属于同一时刻。
- `READ_UNAVAILABLE` 的 `field` 标明未取得的轨道属性，不能将其当成静音、零增益或默认声道数。
- `NOT_BOUND` 表示未启用。`PROJECT_CHANGED` 或 `BINDING_CHANGED` 需要核对绑定。`STALE_CURSOR` 要从第一页重读。`STALE_TARGET` 要重新定位轨道。`HOST_BUSY` 或 `HOST_UNAVAILABLE` 时不能据此断言没有发送。

## 阶段 2 如何预览发送

先查两条轨道，使用同一次绑定返回的 `project_ref` 和 `track_ref`。下面用占位符表示这些引用。[演示客户端](../src/mcp/probe.py) 会自动取回真实引用。

```json
{
  "project_ref": "<project_ref>",
  "observed_revision": "r5",
  "operations": [{
    "op": "routing.add_send",
    "source_ref": "<Kick.track_ref>",
    "destination_ref": "<Orchestra.track_ref>",
    "source_channels": [1, 2],
    "destination_channels": [3, 4],
    "allow_channel_expansion": true
  }]
}
```

以下规则适用于每一条立体声发送。两端声道对均从奇数开始，范围为 1/2 到 127/128。源轨必须已有相应声道。默认发送位置为推子和声像后，MIDI 关闭。还支持[切换发送位置、开启 MIDI 与管理直通](mcp-primitives.md)。`gain_db` 默认为 0，允许 -60 到 0 dB。已有同映射但电平不同的发送仍返回 `SEND_CONFLICT`。目标声道不足时，默认返回 `CHANNEL_EXPANSION_REQUIRED`。传 `allow_channel_expansion: true` 只允许把扩展列入差异。主输出与 FX 保持原样。

| 返回状态 | 如何解读 |
| --- | --- |
| `previewed` | 查看 `changes`。示例里先列出目标从 2 扩到 4 声道，再列出音频发送。如果用户已经扩过声道，下一次预览只列出发送 |
| `already_satisfied` | 现有唯一映射的宽度、位置、增益、静音与 MIDI 等条件均符合本次要求，`changes` 为空。示例为 Kick → Bass 3/4 |
| `rejected` | 查看 `error`。同一映射配置不同为 `SEND_CONFLICT`，重复多条为 `AMBIGUOUS_SEND`。经其他发送或已开启的文件夹主发送形成回路时，`FEEDBACK_BLOCKED` 附带完整的 `conflict_path`。录音和自动化写入保护沿用掌机规则 |

`observed_revision` 可省略。提供时，`revision_changed` 只表示版本有无变化。每次预览都按本次绑定与 GUID 重新定位，重新读取声道、发送及返回路径。重名替换不会接管旧引用。对辅助声道，`DETECTOR_INPUT_NOT_VERIFIED` 提醒调用者仍需另行核对插件检测输入。

`preview_only` 为真，`writes_performed` 为 0。`confirmation_text` 是供人阅读的差异说明，纯建轨时见详情。只读绑定不签发计划。提交自填 `confirmed` 或未支持的选项会被拒绝。

## 阶段 3 的整批确认与写入

在七轨样例中运行 `.\start.ps1`，在该实例的动作列表执行 **MARINE MCP: Bind current project for reviewed changes / disconnect**，然后运行 `.\review.ps1`。如果已经处于只读绑定，先运行一次原 Bind 断开。保持脚本运行，核对 REAPER 窗口中的工程名、桥接进程和每项改动。批准一次后查看终端回读，使用 REAPER 的一次撤销即可恢复本批改动。关闭或拒绝窗口会结束这份计划。演示不会自动保存工程。

掌机可以收起或退出。运行 **Show binding status / pending review** 可找回原窗口。没有确认请求时显示连接状态。**Show simulated confirmation** 仅供界面测试，真实请求待处理时不会另外弹出模拟窗。

混合批次可提交 1 至 32 个操作，纯改名最多 80 个，含会话凭据的普通请求上限 16 KiB，含 MIDI 或密集包络点列的批次最多 256 KiB。名字最长 128 个字符且 UTF-8 不超过 256 字节，禁止空白名称、控制字符、换行及会被路径遮蔽的内容。以下为 `marine_changes_preview` 的输入示意，替换尖括号里的引用后调用。

```json
{
  "project_ref": "<project_ref>",
  "operations": [
    {"op": "track.create", "local_ref": "local_bus", "name": "Sidechain Bus"},
    {"op": "track.rename", "track_ref": "<Orchestra.track_ref>", "name": "Orchestra A"},
    {
      "op": "routing.add_send",
      "source_ref": "<Kick.track_ref>",
      "destination_ref": "local_bus",
      "source_channels": [1, 2],
      "destination_channels": [3, 4],
      "allow_channel_expansion": true
    }
  ]
}
```

- `track.create` 在工程末尾添加空白双声道轨。层级尚未闭合时拒绝追加。可指定在本批唯一的 `local_...` 引用，省略时按操作序号生成。后续操作可以引用它，禁止前向引用。
- `track.rename` 按绑定内的轨道引用改名。同一条轨每批最多改名一次。同名目标视为已满足。
- `routing.add_send` 复用上面的发送约束。预检把本批新增路径、扩声道和文件夹主发送一起计算，阻止批内反馈。四个步骤会在样例中列出，包括新增轨所需的 2 → 4 声道扩展。

| 调用 | 宿主行为 |
| --- | --- |
| `marine_changes_preview` | 不写工程，不弹窗。允许申请写入的绑定在有实际差异时返回 `plan_id` 和 600 秒有效期。提交后 ASK 审核另计 120 秒。无差异直接返回 `already_satisfied` |
| `marine_changes_apply` | 首次提交接收 `plan_id` 和 `idempotency_key`。键用 1 至 64 位字母、数字、下划线或短横线。逐批模式下每批只展示一个确认窗，完全授权模式可直接返回执行结果。返回 `awaiting_confirmation` 时尚未写入 |
| `marine_changes_status` | 用原 `idempotency_key` 查询。批准后宿主自行执行，客户端无需再次提交。成功返回 `applied`、`verified` 和实际修订，详情含 `local_refs`，宿主生成撤销记录时附 `undo_label` |

**确认与重试。** 确认只在 REAPER 内完成。窗口关闭、拒绝、过期、客户端进程退出、检测到工程切换或录音均阻止待确认批次执行。相同键和计划复用结果，同键换计划或同计划换键均被拒绝。其他请求遇到在途确认返回 `BUSY`，不占键。最多保留 64 份未提交预览和每次绑定 256 份已受理记录。重试不延长有效期。断开宿主绑定后清空内存记录。超时先查状态，`not_found` 表示当前绑定查无记录。遇到 `unknown` 先核实工程，避免重放。

**两次复核。** 首次应用前及用户批准后，按 GUID、当前名称、层级、相关声道和路由重新计算差异。无关的选轨、缩放、推子和单独的版本变化不会触发额外确认。若使用已选轨与时间选区生成的 `area_ref`，改选轨会使旧引用失效。目标全部已满足时不写入。部分完成或发生冲突时停止，返回 `PLAN_CHANGED` 或具体错误。只有重新预览才能提交变化后的方案。

**执行与恢复。** [宿主](../src/mcp/review_win.inc) 持有不可变操作和依赖事实。[批量预检](../src/mcp/changes.lua) 与[执行入口](../src/mcp/execute.lua) 运行在主线程。只有临写时才打开撤销块，按逆序补偿已确认归属的改动。整批失败时，`rolled_back` 表示受影响字段已恢复，`partial` 附 `restored_steps` 和 `remaining_steps`。步骤索引从 1 开始，含隐式的声道扩展。失败后的撤销栈和工程修改标记仍可能变化。没有全局撤销、删除用户轨道或通用执行脚本的 MCP 工具。

## 在已绑定工程中编排素材

复用 `marine_changes_preview`、`marine_changes_apply` 和 `marine_changes_status`。客户端仍使用原来的项目引用、预览计划和幂等键。编排只接收确定的操作，试听和参数迭代在后续的任务范围内完成。每批最多 32 项。含 MIDI 或密集包络点列的批次最多 256 KiB，其余最多 16 KiB。

- `build_lab.py --empty --reaper <exe>` 创建新的独立配置、空白 `lab.rpp` 和 `Media` 目录。可加 `--deck`。该目录的 `probe.ps1` 只查询工程和前五个片段。空白工作区启用 WaveOut 播放，未启用输入。不会替换当前工程，也不会自动绑定。
- `project.initialize` 须单独预览。仅允许停止且没有轨道、标记、区域或速度变更的空工程。设置 `tempo_bpm`（20 到 400）、`numerator` 和 `denominator`（默认 4/4）。`region.add` 接收 `name`、`start_ms`、`end_ms` 和可选的 `color_rgb`，可批量标注结构。

- `track.create` 可以传六位十六进制 `color_rgb`。配置 `parent_local_ref` 时，在同一个纯建轨批次中先建父轨，子树连续排列。宿主计算并闭合文件夹层级，回读实际父轨。不能借此重排工程原有轨道。
- 两种插入都可用 [`area_ref`](mcp-primitives.md#框选一段) 代替目标轨和片段时间。MIDI 占满一个空框，WAV 从框头开始且须完整放下。
- `item.insert_audio` 也可用 `track_ref` 和 `start_ms` 定位。先将可信的单声道或立体声 WAV 放在已保存工程旁的 `Media` 目录中。用 `file` 指定[相对路径](mcp-primitives.md#自带采样器的-wav-和键区)，例如 `鼓组/Kit A/Kick 01.wav`。不接受工程外文件和采样器额外目录。预览和执行核对文件身份、完整内容及音源信息，成功后核对 `verified` 中的文件名与 SHA-256。扫描预算为 500 ms（`limits.media_scan_ms`）。遇到 `MEDIA_SCAN_LIMIT` 可减少一批中不同文件的数量。单件过大也可能被拒绝。
- `item.insert_midi` 的 `start_tick` 从工程起点算，`notes[].tick` 从片段起点算。每四分音符 960 tick，单片段长度上限 100000000 tick，整批最多 8192 个音符。可逐音指定 `notes[].channel`，取值 1 到 16，省略为 1。逐音核验通道、音高、起止和力度。禁止越界或同通道同音高重叠。两类片段遇到已有片段或同批片段时间冲突会返回 `ITEM_OVERLAP`。
- 可用 [已扫描插件引用](mcp-primitives.md) 加载 VST 或 VST3。原有 `fx.add` 仍可用短名追加 REAPER 自带的 ReaEQ、ReaComp、ReaLimit、ReaDelay、ReaVerbate、ReaSynth 或 ReaGate。检查实际插件路径、实例 GUID 和在线状态。返回的 `fx_ref` 可用于 `marine_fx_list`，再用 `fx.set_param` 调节。确认对话框会列出轨道、插件或片段摘要。
- `marine_timeline_get` 的普通片段列表已含 `item_ref` 和 `item_version`，可直接预览 `item.edit`。需要核对音频源起点和源长、速率、保调、淡变及伸缩标记数时，传 `full=true`。可修改 `name`、`muted`、`gain_db`（−96 到 +12 dB）、`start_ms` 或从右边裁短 `length_ms`。执行后复用回读的新版本。锁定、分组、多 take 或已变更的片段会被拒绝。
- 音频可在同一条 `item.edit` 中任选 `source_offset_ms`（从源文件头算起）、`play_rate`（0.01 到 100 倍）、`fade_in_ms` 和 `fade_out_ms`。四项都可用小数。`start_ms`、`length_ms` 和手动淡变用工程毫秒。改速保留片长及 `preserve_pitch` 开关，关时音高会随速率变化。例：源起点 100 ms、2 倍、片长 200 ms 读取源的 [100, 500) ms。需满足 `source_offset_ms + length_ms × play_rate ≤ source_length_ms`，可明确右裁以适配。
- 两端淡变总长不得超过片长，设 0 清除，省略保持原值。`fade_in_shape`、`fade_out_shape` 是宿主形状编号，`fade_in_curve`、`fade_out_curve` 是曲线方向值，均保留。上述四项限已保存工程 Media 内经采样检查的 WAV，单文件最多 16 MiB，同批不同文件合计最多 32 MiB。片段不重叠、不开源循环（`looped`），无伸缩标记，且两端自动淡变（`auto_fade_in_ms`、`auto_fade_out_ms`）均未生效。可与其他片段和轨道操作同批预览，按原键查询执行结果。
- `item.replace_midi` 用同一对引用和 `notes` 替换片段内的**全部音符**，每个音符都可指定 `channel`，保留 CC、文本等非音符事件。省略通道按 1 重建，多通道原谱请明确提供各音符通道。共享池、循环、外部 MIDI、偏移或变速源不开放此操作。
- 所有工程编辑共用预览、临写核验、回读、逆序补偿与一次撤销。MCP 不接收任意文件路径、脚本或动作编号。

例如，在一次普通批次里新建合成器轨，放入一小节的 MIDI 片段。

```json
{
  "project_ref": "<project_ref>",
  "operations": [
    {"op":"track.create","name":"Keys","local_ref":"local_keys","color_rgb":"76A6F2"},
    {"op":"fx.add","track_ref":"local_keys","plugin":"ReaSynth"},
    {"op":"item.insert_midi","track_ref":"local_keys","name":"Glass","start_tick":0,"length_ticks":3840,
     "notes":[{"tick":0,"duration":360,"pitch":73,"velocity":90},{"tick":480,"duration":360,"pitch":77,"velocity":76}]}
  ]
}
```

## 区间包络

先用 `marine_envelope_get` 读取目标。把相同目标和时间段传给变更预览里的 `envelope.write` 或 `envelope.clear`。多条包络可以合在同一批，沿用 `marine_changes_apply`、`marine_changes_status` 和掌机权限。一次确认，一次撤销。

| lane | 目标 | 写入单位 | 回读 |
| --- | --- | --- | --- |
| `volume` | `track_ref` | `db`，−150 到 +12，−150 表示静音 | dB，按该包络的缩放模式换算 |
| `pan` | `track_ref` | `pan`，−1 到 1，0 为居中 | REAPER 原生声像包络值 |
| `fx` | `fx_ref` 与 `param_ref` | `fx_raw` 使用目标的 `min` 到 `max`，或 `display` 使用插件显示字符串 | 原始值，插件支持时另有 `display` |

`fx_raw` 与旋钮的 `value_normalized` 可能不同。优先按可核验的显示单位写入。已有普通包络的 FX 参数可能在 `marine_fx_list` 标为受控，点编辑以 `marine_envelope_get` 的 `target.blocked_reason` 为准。

例如用两个点做渐弱，再用一个点回到原电平。以下是 `marine_changes_preview` 入参。

```json
{
  "project_ref": "<project_ref>",
  "operations": [{
    "op": "envelope.write", "lane": "volume", "track_ref": "<track_ref>",
    "start_ms": 6400, "end_ms": 12801, "unit": "db",
    "points": [
      {"time_ms": 6400, "value": 0, "shape": "slow_start_end"},
      {"time_ms": 9600, "value": -6, "shape": "bezier", "tension": 0.35},
      {"time_ms": 12800, "value": 0, "shape": "linear"}
    ]
  }]
}
```

- 时间为工程起点起算的毫秒。区间为 `[start_ms, end_ms)`，两端用整数，点的 `time_ms` 可含小数且须严格递增。写入会**替换区间内全部旧点**。清除时将操作名改为 `envelope.clear`，省略 `points` 和 `unit`。右边界上的点保留。
- `shape` 指从当前点到下一点的曲线，支持 `linear`、`square`、`slow_start_end`、`fast_start`、`fast_end`、`bezier`。只有贝塞尔曲线可传非零 `tension`，范围 −1 到 1，默认 0。
- 每批同一条包络只编辑一次，区间内旧点和新点各最多 256 个。宿主 `features` 中有 `envelope.dense` 时，可在该项内加 `"dense": true`，旧、新点各最多 4096 个。用少量点替换密集区间或清空时也能用此选项。密集点列可占用额外的请求空间，其他内容仍按原预算。含会话信息总计最多 256 KiB，普通请求 16 KiB。整条基础包络编辑前后最多 65,536 点，状态块最多 4 MiB。
- 点按绝对时间严格递增。实际转成双精度秒后也须在半开区间内且互异。已启用的同值曲线保留选择，不重复写。未启用时会明确预览启用。临写复查目标和区间内原数据，写后逐点核对时间、值、形状、张力和窗外点。**区间外的点保持不动，邻段的插值仍可能变化**，需要固定过渡时请明确保留边界点。
- 确认文字包括时间窗、单位、旧新数量、极值、首尾时间和值以及全段比对码。写入时展示目标曲线，清空时展示旧曲线。码按时间顺序覆盖每点时间、实际单位下的数值、张力和形状，供核对相近曲线。授权仍依赖完整操作和原始证据。确认文字最多 64,000 个 UTF-8 字节，含审批证据或计划及原键的回包仍各受 512 KiB 限制。较长 FX 显示文本会占用更多空间。
- 普通预览返回 `before` 和 `after` 点列。密集项超过 256 点的列表改用 `before_curve` 或 `after_curve`。核验 `verified` 在长段或回包超出预算时以 `curve` 代替 `points`，必要时也用相同方式缩短变更行。摘要给出 `point_count`、`first`、`last`、`min_value`、`max_value` 和 `curve_id`。读回按实际值计算，浮点换算后可能与请求的比对码不同。需要全段时按目标的同一引用和时间窗调用 `marine_envelope_get`，沿用返回的游标，每页最多 256 点。游标失效后重新读取。分页读取的是当前工程。
- 故障时 `verified_before_failure` 表示核验行来自故障前，须另查现场和 `remaining_steps`。返回失败时若可见修改归属不明，保留该修改。结果未知只用原键查询和现场读回。
- 写入可创建或激活基础包络。清除只移除指定点。暂不编辑 Automation Items、离散参数、参数链接、调制及容器映射。不要把同一参数的直接调节和包络编辑放在一批。

## 本地文件输出

首次保存、副本和导出各自单独预览、确认和提交。一次可合成 1 至 8 个不同名的采样。用 `stem` 指定 1 至 64 个英文字母、数字、短横线或下划线，不含扩展名。除首次保存外，要求当前工程已保存。只生成新文件，同名返回 `OUTPUT_EXISTS`。工程标签不切换。文件不进工程撤销栈。

| 操作 | 参数和结果 |
| --- | --- |
| `project.save_first` | 仅用于走带停止的未保存工程。在 REAPER 的现有本地录音目录下独占新建 `<stem>/<stem>.rpp`，当前标签使用新路径。绝对路径仅在本机确认框显示。目录已存在即拒绝，核验失败返回 `FIRST_SAVE_UNVERIFIED`，先检查工程与文件，勿自动重试 |
| `project.save_copy` | 在工程目录生成 `<stem>.rpp`，继续引用原媒体，不打包素材 |
| `project.render` | 默认从零点导出完整母带到 `Media/<stem>.wav`。可传 `start_ms` 和 `duration_ms`（20 至 1800000），或传 `position` 为 `post_fx` 或 `post_fader` 并指定 `track_ref`。未指定时长时到工程末端，不自动追加混响尾音。同遍多文件改用 [targets](mcp-primitives.md)，共用区间、逐件选取点和短名 |
| `media.synthesize` | 在 `Media/<stem>.wav` 生成 20 至 4000 毫秒的短音色。传 `duration_ms` 和 1 至 8 层 `layers`，每层指定 `wave`（`sine`、`triangle`、`saw`、`square` 或 `noise`）和 `hz`（噪声为低通截止频率）。可设 `end_hz`、`sweep_ms`、`attack_ms`、`decay_ms`、`gain_db` 和 `pan`。随后以文件名调用 `item.insert_audio` |

WAV 为 48 kHz 立体声浮点 32 位。渲染复用独立 REAPER 副本，保持客户端连接，状态为 `rendering` 时轮询原幂等键，可用 `stop: true` 取消。成功时应见 `state: "exported"`、`files_created` 等于输出数量、`writes_performed: 0` 和 `changes[0].file`。整曲留在本地，短片段试听仍遵守原有的 `scope.render.recipient` 授权。

[编排回归](../tests/check_mcp_arrange.py)覆盖 8192 个音符批量写入与替换、片段修改和旧引用保护。[包络回归](../tests/check_mcp_envelopes.py)覆盖三条包络一起写入、局部与整段清除、边界、旧预览和第三步失败时的恢复。[文件回归](../tests/check_mcp_output.py)从空白工程验证批量生成、保存副本、导出电平、拒绝、取消与同名保护。另见[1.1.0 的总线、清理和回执验证](mcp-primitives.md#本地验证)。

## 阶段 4 的批量操作与 FX

用 `tests/check_mcp_fx.py --demo` 生成的七轨样例包含一个原生 Container。运行 `.\start.ps1`，在此实例的动作列表执行 **Bind current project for reviewed changes / disconnect**，再运行 `.\fx.ps1`。如果已经绑定只读，先执行原 Bind 断开。演示把同名 Lead 中的 ReaComp 阈值从 0.5 调至 0.4，并旁通同一容器里的 ReaEQ。两项在同一窗口确认，一次撤销。原工程未变时再次运行会直接返回 `already_satisfied`。演示只改设置，不保存工程。

### 查询和定位

1. 用 `marine_fx_list(project_ref, track_refs)` 读取最多 80 条轨道的 FX 树，容器和子项共用 512 个实例预算。沿 `parent_fx_ref` 了解层级。别名、原名、同级位置只用于辨认。写入使用 `fx_ref`，其中绑定当前会话、所属轨道和实例 GUID。
2. 用同一工具传 `project_ref` 和一个 `fx_ref`，从 `tracks[0].fx[0].parameters` 读参数。可选 `search` 按名称做字面子串匹配，忽略 ASCII 大小写。分页时扫描该实例的参数名和匹配项的标识，仅为当页命中项读取值和写入限制。`total` 为匹配数，`param_count` 保留完整数量。每页默认 32 个，最多 64 个。下一页保留搜索词，把 `next_cursor` 传给 `cursor`。切换实例、改词或遇到 `STALE_CURSOR` 时重读第一页。每次读取当前值，分页不冻结插件状态。
3. `bypassed` 只表示实例自己的旁通。结合 `offline`、`chain_enabled` 和 `ancestors_enabled` 判断轨道或容器是否让它失效。`effective_enabled` 只综合这些开关，无法说明是否有信号或声音发生了什么变化。

### 实例报告延迟

当 `marine_project_get(full=true)` 的 `features` 含 `fx.latency` 时，可向 `marine_fx_list` 提交以下查询。普通轨参数页也可加 `latency`，切换它不改变参数分页条件。默认不读取延迟，已安装插件目录不接受该选项。

```json
{"project_ref":"<project_ref>","track_refs":["master","<track_ref>"],"latency":true}
```

- 仅 FX 树接受 `"master"`，占一个轨道名额。结果按请求顺序排列，主控标为 `master:true`、`number:0`。主控的 `m_` 实例引用只用于在树内定位和重新查树时比对，不能取参数页或写入。
- `pdc_samples` 是该节点当前由 REAPER 的 `TrackFX_GetNamedConfigParm(...,"pdc")` 报告的样本数。保留有效的 0。实例离线、旁路、整链或上层容器禁用时返回 `pdc_unavailable:"inactive"`，状态或数值无法确认时返回 `"unknown"`，两者均省略样本数。离线实例的参数页仍返回 `FX_OFFLINE`。
- 顶层 `latency.device_sample_rate_hz` 取自 `GetAudioDeviceInfo("SRATE")`，取不到时标记 `device_rate_unavailable:true`。仅当工程明确启用采样率且设置有效时列出 `latency.project_rate_setting_hz`。两者都不能证明插件的内部过采样率或导出文件的采样率。
- 容器与子项、并行支路的读数不能直接相加。单个报告值无法确定整条路径的实际补偿、音符起音、乐器包络或设备往返延迟。查询不播放或渲染音频。

### 预览和应用

把下例中的引用换成查询结果后提交给原有的 `marine_changes_preview`。继续使用阶段 3 的提交、确认及结果查询。也可以将 FX 操作与轨道改名等放在同一批。

```json
{
  "project_ref": "<project_ref>",
  "operations": [
    {
      "op": "fx.set_param",
      "fx_ref": "<ReaComp.fx_ref>",
      "param_ref": "<Threshold.param_ref>",
      "value_normalized": 0.4
    },
    {"op": "fx.set_bypass", "fx_ref": "<ReaEQ.fx_ref>", "bypassed": true}
  ]
}
```

- `fx.set_param` 调连续参数可用 `value_normalized`（0 到 1），也可用 `value_display`，例如 `"-6 dB"`、`"2 kHz"`、`"18 ms"` 或 `"2.0 :1"`。由宿主查询插件格式化结果并反求，预览期间不移动旋钮。中文显示的分贝、毫秒、秒、赫兹、千赫兹与对应英文单位共用校验，`display` 保留原文，`display_unit` 归一为 `db`、`ms`、`hz`。裸数字不推测单位，dB 与 dBTP 分开校验。单位不匹配、格式无法解析、检测到非单调或目标无法显示时拒绝。遇到这些错误时读取同一参数的 `value_normalized` 后重试，不要猜测换算。`display` 和预览的 `display_before`、`display_after` 来自插件或宿主提供的格式化接口。格式化不可用时不猜测单位或曲线。样例中 ReaComp 的 0.4 显示为 `-1.9 dB`，其他参数不可套用这个换算。
- `param_ref` 绑定 FX 与参数身份。下标从 0 起，仅供展示。遇到 `blocked_reason` 时先查原因。已有包络、参数链接、调制、容器映射或不能可靠往返定位的参数受保护。旁通单独用 `fx.set_bypass`。不提供 Delta、内部混音控制或任意插件状态写入。
- 离散参数只允许给 `writable_enum:true` 的目标传完整 `value_display`。要求宿主明确标记可自动化，报告开关或归一化区间内 2 至 32 个等距档位。按实际步长查询每个位置，名称须非空、至多 40 字节、忽略 ASCII 大小写后唯一，当前档位还须与实时显示一致。默认省略候选，`full:true` 返回 `options`。遇到歧义或映射不可靠时返回 `ENUM_UNAVAILABLE`。名称或候选中的 Freeze、Reset 等常见命令会被拦截。这层检查无法识别第三方插件的所有私有副作用，陌生插件先用工程副本验证。
- 确认前和临写前都重新检查引用、原值、层级和相关开关。枚举的完整选项和顺序也参与复核。实例离线、同名替换、位置变化或用户手动调整会阻止旧方案覆盖新状态。全部目标已满足时直接结束。连续参数回读归一化值误差超过 `0.000001` 或枚举回读名称与目标不符时尝试逆序恢复。
- 一批纯改名最多 80 项，其他批次最多 32 项。普通请求仍受 16 KiB 限制，含 MIDI 或密集包络点列的批次最多 256 KiB，超出返回错误，宿主不会擅自拆成多次审批。参数分页与预检使用请求内的 FX 树，不新增逐插件后台扫描。

## 阶段 5 的测量、候选与授权

### 让客户端听到工程处理后的声音

在 `tests/check_mcp_render.py --demo` 生成的目录里运行 `.\start.ps1`。在这一个实例的动作列表执行 **MARINE MCP: Bind current project for reviewed changes / disconnect**，然后运行 `.\listen.ps1`。如已绑定只读，先用原 Bind 断开。演示用的七轨合成工程中，Kick、Drums 文件夹和母带各有一个内置 JS 效果。为了检查完整母带，这个样例开启主输出。启动脚本不会自动播放，试听按钮使用系统默认输出。

客户端收到母带 WAV 后自行解码，按测试音峰值决定下一轮的推子改变量。每轮有 15 秒可以在宿主按 A 或 B。最后结束比较，原工程写入次数为零。这个演示客户端仍然不绑定外部模型。

源码另外提供了一个可复用的音频 agent 适配层，代码在 [`src/mcp/audio_agent.py`](../src/mcp/audio_agent.py)。`OpenAICompatibleAudioClient` 使用标准 `chat/completions` 音频输入块，把 MCP 返回的原始 WAV 和任务上下文一起交给调用方指定的音频模型。`CommandAudioClient` 允许其他 agent 通过本地命令接收同一份 base64 WAV。两种适配都不预置端点、模型名或密钥，调用方可以使用本地服务、企业网关或自己的模型 SDK。

`run_listen_adjust` 复用现有的 `marine_changes_apply`、`marine_changes_status` 和 `marine_audio_listen`。它只在原任务授权的参数槽和范围内提交候选值，一次授权可以连续完成多轮试听。模型不能扩大范围、创建新操作或替代宿主确认。轨道 FX 后、推子后、总线和完整母带只通过 `context` 描述具体监听位置，保持同一套流程。

最小接入示例可以在 agent 内完成。先通过 `marine_changes_preview` 得到包含 `render.recipient = "mcp_client"` 的计划，再由宿主确认，然后把 MCP SDK 的 `call_tool` 包装成下面的 `call`。调用方应把每个可调槽的授权范围传给 `ranges`。

```python
from src.mcp.audio_agent import OpenAICompatibleAudioClient, run_listen_adjust

client = OpenAICompatibleAudioClient(
    "http://127.0.0.1:9000/v1", "your-audio-model", api_key=None
)
result = await run_listen_adjust(
    call,
    {"plan_id": plan_id, "idempotency_key": key},
    client,
    ranges=[[-6, 3]],
    context={"position": "master", "track_ref": None},
    max_rounds=3,
)
```

如果模型服务返回结构化 JSON 之外的内容，适配层会拒绝该轮。只有文本结果时只报告测得的指标，不能声称模型听过处理后的声音。测试 `tests/check_audio_agent.py` 会用真实 WAV 验证 HTTP 音频块、命令适配和 MCP WAV 到反馈再到候选的闭环，不需要任何 API 密钥。

只想听某个位置的短片段，可直接[预览单次试听](mcp-primitives.md#单次试听)。以下是多轮比较接口。

**授权与信号位置。** 通过 `marine_changes_preview` 创建比较任务，`scope.render.position` 决定测量位置。同一任务内使用同一份快照、时段和输出点。

| 请求 | 实际音频来源 |
| --- | --- |
| `marine_audio_measure` 的 `pre_fx` | 原工程的轨道 FX 前素材。只返回指标，无需渲染许可 |
| `render` 不带 `position` | 原有的素材乘推子求和，适合快速估算，只提供本地 A/B 与指标 |
| `render.position = post_fx` | `render.track_ref` 指定轨道或总线。用 `area_ref` 定位时默认取框所在轨。取整条 FX 链后、推子前的信号 |
| `render.position = post_fader` | 同上选轨。取该轨道或总线的推子后信号，未经过后续母带链 |
| `render.position = master` | 省略 `track_ref`。完整工程按实际路由汇入主输出，包含轨道、总线和母带 FX。硬件回路和监听 FX 不在此范围 |

以下请求允许调整 Kick 推子两次，按完整母带比较，不写回工程。

```json
{
  "project_ref": "<project_ref>",
  "operations": [
    {"op": "track.set_gain", "track_ref": "<kick>", "delta_db_range": [-6, 3]}
  ],
  "scope": {
    "max_rounds": 2,
    "duration_seconds": 90,
    "delivery": "compare_only",
    "render": {
      "position": "master",
      "start_ms": 0,
      "duration_ms": 4000,
      "recipient": "mcp_client"
    }
  }
}
```

1. 在受控绑定中首次调用 `marine_changes_apply`，携带计划和幂等键。逐批模式下宿主会在确认窗列出临时副本、范围、接收者、轮次、时限和写回权限。完全授权模式下使用本次工程的许可。没有有效授权时不会创建副本。
2. 通过 `marine_changes_status` 等待 `awaiting_confirmation`、`rendering` 结束。出现 `authorized` 后读取 `audio.baseline`。如已明确获准，调用 `marine_audio_listen`，传入同一个 `plan_id`、`idempotency_key` 和 `round: 0` 获取原始基线 WAV。
3. 同一计划提交 `proposal` 后等待 `candidate`，核对 `round`。用相应轮号读取新 WAV，模型决定下一组数值。激活的比较任务在内存暂存基线与已完成轮的音频。按[试听时长和轮次](mcp-primitives.md#试听时长和轮次)合计最多 80 秒候选、双声道、48 kHz 计，候选浮点缓存至多 30,720,000 字节。任务结束即清空。重试完成轮次复用结果，选择先前轮次可取回对应指标。渲染进行中取音频返回 `RENDER_PENDING`。
4. 使用 `select_round` 结束。只有预先获准 `apply_selected` 且明确选中已完成的候选，才会尝试写回。选第 0 轮始终保留原工程，返回 `compared`。只听基线可用空 `operations`、`max_rounds: 0` 和 `compare_only`。用 `stop` 取消会返回 `cancelled`。适配层按 `retry_after_ms` 等待，最后一个候选也会交给模型听评。如果此时仍要求继续，适配层取消任务，不代选。
5. 默认 `recipient` 为 `local`，只允许宿主 A/B 和结构化指标。只有预先指定 `mcp_client` 且用户在 REAPER 内批准的任务才能发送片段。该桥接进程需保持连接。发送的是 48 kHz 双声道 PCM16 WAV，去除工程元数据和路径。同一 `paired_round` 的 A/B 使用相同的 `monitor_gain_db`，指标按原浮点信号计算。客户端可能将收到的音频交给远程模型，任务结束不能撤回已经交付的音频。
6. 指定测量位置后，可用 `scope.render.pre_roll_ms` 在副本中提前渲染，默认 0，最多 4000 ms，不能超过起点。预热段从指标和试听中排除。比较时保持预热、测量位置与时间窗一致。见[测量与传输验收](mcp-quality.md)。

**实现和限制。** [宿主](../src/mcp/render_win.inc)用 [Main_SaveProjectEx](https://www.reaper.fm/sdk/reascript/reascripthelp.html#Main_SaveProjectEx) 保存临时工作副本，按任务启动一个独立的 REAPER 实例。原工程不插入测量插件，不更改走带或渲染设置。任务结束关闭该实例并清理专属目录。进程异常崩溃、断电或文件被占用可能留下临时文件。没有常驻服务。渲染时需要额外的 REAPER 和插件内存。

[渲染脚本](../src/mcp/render.lua)逐轮重新打开同一个快照，复用原预检、参数身份、写入和回读。通过 [REAPER 渲染设置](https://www.reaper.fm/sdk/reascript/reascripthelp.html#GetSetProjectInfo) 指定片段和位置，先核对实际目标，再调用动作 42230。读取 32 位浮点 WAV 前检查声道、采样率、帧数和格式。禁用归一化、额外尾音、后处理与抖动。出错、超时或目标不符即停止，不退回干声。重新加载副本时允许工程文件的推子精度舍入。原工程保留完整推子精度与轨道状态检查，选轨和缩放可以继续。

离线副本从当前 REAPER 配置读取 `vstpath64`，配合本机的插件扫描缓存。路径不可用时只使用自带 FX 目录。纯采样合成无需搜索第三方 VST。客户端和工程都不能指定额外的搜索目录。

打开快照时，`state: "rendering"` 附带 `phase: "loading_snapshot"`。若副本主线程上同一个标准模态确认框持续阻塞约 5 秒，任务返回 `RENDERER_DIALOG_BLOCKED`，关闭副本并释放写入权限。宿主不会代点确认。错误的 `details.phase` 为 `loading_snapshot`，识别出的宿主标题见 `window_title`。仅对阻塞的 `VST Plug-in Scan` 窗口尝试读取其只读模块栏，`suspected_plugin` 仅保留 DLL 或 VST3 文件名。此字段只作排查线索，不能证明插件需要激活。未知标题、正文、目录和不可靠的模块名不回传。插件单纯加载缓慢、只有取消按钮的进度框及正常渲染窗口不触发这个判断。自绘窗口和其他线程的提示可能无法识别。遇到 `BUSY` 时查询原任务，必要时由原客户端用同一计划和幂等键传 `stop: true` 终止。

已在 Windows REAPER 7.86 x64 的独立配置下验证内置效果和含 FabFilter Pro-L 2、Pro-C 3、Pro-R 2 的 VST3 工程。A/B 每轮渲染最多等待 30 秒，本地文件导出最多等待 600 秒。快照文件上限 16 MiB，轨道状态合计上限 8 MiB。采样率固定为 48 kHz。外部文件、采样库与硬件不会随工程复制。其他第三方插件、外部文件原地替换、随机效果、长混响尾音、实时输入与超大工程仍需单独验证。片段从指定位置开始，较早的效果器历史可能与从头连续播放不同。

### 在七轨样例中试听

用 `--audio-demo` 构建独立目录，运行 `.\start.ps1`，在该实例的动作列表执行 **MARINE MCP: Bind current project for reviewed changes / disconnect**，再运行 `.\mix.ps1`。只在 REAPER 内核对一次。示例中的 Kick 与 Bass 是两条 4 秒合成测试音，第一条 Snare 有全零音频。演示客户端按测得的 RMS 差生成两组候选，保持每组 15 秒，最后以 `compare_only` 结束。这个例子只用来验证读数、试听和授权。真实工程的音量目标交给使用者和模型决定。

- 停止走带后，按 **A 原始** 或 **B 候选** 才会播放。使用 Windows 默认音频输出，绕过 REAPER 的主控静音、监听处理及 ASIO 路由，请先留意设备音量。两者使用相同的防过载衰减，仅影响本机试听。读数使用衰减前的浮点样本。切换候选或结束任务会停止试听。
- A 和 B 都来自同一时间段的轨道 FX 前素材。每条轨道乘以原推子或候选推子的线性增益，再按左右声道分别相加。这个近似只用于比较所列素材的增益。**没有经过工程里的轨道 FX、声像、静音与独奏、发送、总线、推子自动化或母带链。** 写回会真实改变推子及推子后发送的电平。
- `mix.ps1` 的干声比较只返回指标和结构化变更。音频留在宿主内存，按请求取样，不持续采集。任务结束释放缓存。演示构建时生成测试 WAV，任务本身不生成临时文件，不保存、覆盖、重开或上传工程。

### 读数如何解释

`marine_audio_measure` 接收 `project_ref`、1 至 4 个不同的 `track_refs`、`position`、`start_ms` 与 `duration_ms`。当前支持 `pre_fx`。时间从工程零点算起，起点为 0 至 86400000 的整数毫秒，长度 20 至 4000 毫秒。每次同时返回 `sampled_at_host_seconds`、`window`、轨道身份和 `audio.stems`。

[Lua 层](../src/mcp/audio.lua)检查片段交集、活动 take 和媒体类型。[宿主](../src/mcp/audio_win.inc)在主线程对每条可读轨调用一次 [GetAudioAccessorSamples](https://www.reaper.fm/sdk/reascript/reascripthelp.html#GetAudioAccessorSamples)，取完整的 48 kHz 双声道窗口。逐轨独立计时 300 毫秒。一轮取样已用 8 毫秒时，在下一条可读轨前让出主线程。单次宿主调用不能中途抢占。录音期间拒绝测量，续读时复核请求、绑定、工程修订、走带状态和轨道身份。取消后在检查点停止，未完成的结果不交付。

`audio.stems` 保持请求顺序。`elapsed_ms` 记录从准备样本缓冲区到读取、校验和释放访问器的耗时，不含排队、Lua 预检和指标计算。未尝试读取时为 0。`read_error` 的 `failure_stage` 区分 `media`、`queue`、`accessor`、`samples`、`validate` 与 `cleanup`。请求仍受 2500 毫秒宿主等待和 512 KiB 回执上限约束。预留 50 毫秒后不足以开始一轨时报告 `BATCH_BUDGET_EXHAUSTED`，本轨读取超时报告 `READ_TIMEOUT`。整次等待超限可能只得到 `HOST_BUSY`。

`audio.failed_count` 只统计 `read_error`，有一条或更多时 `audio.partial` 为真，包括全部读取失败的情况。有读取错误时，MCP 在 `audio.failures` 中按 `track_ref` 列出每条失败轨的原始原因。没有错误时省略该表。原始轨序和完整读数仍见 `audio.stems`。`audio.retryable_track_refs` 只列出 `BATCH_BUDGET_EXHAUSTED`、`READ_TIMEOUT` 和 `READ_FAILED` 对应的轨道。不会自动重试。缺源、对象变化和非法样本需先核对原因。

| 每轨结果 | 含义 |
| --- | --- |
| `measured` | `sample_peak_dbfs` 取最大绝对采样值，`rms_dbfs` 按整个窗口内左右两路全部样本计算。`lr_correlation` 是归一化左右声道内积，分母为零时为 null。未计算真峰值或 LUFS |
| `silent` | 仅本次测量窗口内读到的样本全为零，分贝值为 null。抽样会漏掉稀疏音效，不能据此删轨 |
| `unavailable` | 如纯 MIDI、窗口内无媒体、全部 take 同时播放、无可读信号。听取处理后的声音请用 `scope.render`。查看 `reason` |
| `read_error` | 读取出错、超时、非有限样本或读取时信号源发生变化。与 `unavailable` 一样，`valid` 为 false，不能据此推断静音或调高推子 |

### 一份授权，多轮候选

仍用阶段 3 的三个变更入口。只给定固定值时沿用原流程。需要比较时，在 `marine_changes_preview` 的请求中加入 `scope`。以下引用需用当前绑定的真实引用替换。

```json
{
  "project_ref": "<project_ref>",
  "operations": [
    {"op": "track.set_gain", "track_ref": "<kick>", "delta_db_range": [-6, 3]},
    {"op": "track.set_gain", "track_ref": "<bass>", "delta_db_range": [-6, 3]}
  ],
  "scope": {
    "max_rounds": 2,
    "duration_seconds": 60,
    "delivery": "compare_only",
    "render": {"start_ms": 0, "duration_ms": 4000}
  }
}
```

- `track.set_gain` 三选一。固定目标用 `target_db`，固定增量用 `delta_db`，试调区间用 `delta_db_range`。实际变化限 −12 至 +6 dB，试调相对授权时的基准。原阶段的增量试验仍按当时输入解读。现行[推子契约](mcp-primitives.md#推子与测量位置)还要求初值和整个许可区间内的线性增益都大于 1.05×10⁻¹³ 且不超过 4。已有音量包络的启用状态、点和自动化项都会检查。
- 连续参数的 `fx.set_param` 可把固定 `value_normalized` 换成 `range_normalized`，边界在 0 到 1 之间。继续使用阶段 4 的引用、控制保护与回读。范围必须从小到大。固定改名等操作可以同批列入。
- 数值试调需要至少一个范围。省略 `render` 时只验证候选改动。未指定位置的干声比较限 1 至 4 条轨道的推子，可附固定改名。原生分轨和母带渲染可试调推子、已有 FX 参数和[局部音符编辑](mcp-primitives.md#先试听音符编辑)，可附固定的改名与 FX 旁通。暂不允许渲染任务增轨、创建发送或改变拓扑。
- 含 `item.edit_notes`、`item.replace_midi` 或 `item.insert_midi` 且指定 `scope.render.position` 的固定改动自动生成候选，无须提案。默认只比较，授权中明确允许写回并选定候选才提交。下表的提案示例用于带范围的任务。只取电平用 `listen.recipient="metrics_only"`，测完自动结束。
- 试调的 `max_rounds` 为 1 至 20，只听原生基线时为 0。`duration_seconds` 为 5 至 600。预览有效期为 600 秒。任务时限从获准开始计算。渲染状态返回 `retry_after_ms` 时，至少等待该时间再轮询。宿主绑定计划、申请进程和幂等键，禁止在后续轮次增加目标、扩大范围或变更交付方式。

| 调用 | 宿主行为 |
| --- | --- |
| 首次 `marine_changes_apply(plan_id, idempotency_key)` | 逐批模式显示范围、期限和交付方式。有试调范围时可在首次提交附第 1 轮 `proposal`，授权后自动试该轮。也可等 `authorized` 再提案。状态查询只需原键 |
| 相同计划和键，传 `"proposal": {"round": 1, "values": [-3, 0]}` | 推子示例按 `scope.ranges` 的顺序填写，跳过固定项。音符也可用[命名值](mcp-primitives.md#多颗音共用一组试调值)。等 `candidate` 后比较 `audio.baseline` 与 `audio.candidate`。候选均不写入原工程 |
| 另传 `"proposal": {"round": 2, "values": [-3, 3]}` | 按最初基线计算。重复同一轮和数值返回原结果。同轮不同值返回 `ROUND_CONFLICT`。越界返回 `SCOPE_EXCEEDED` 和允许区间，不消耗轮次，无需再确认 |
| 另传 `"select_round": 1` | 可以选回前一轮。复核当前依赖与原始样本。`compare_only` 返回 `compared` 并释放试听。`apply_selected` 才把选定值和固定项交给原批量执行器，回读并合入一次撤销。使用原生渲染时，返回的音频是选定轮的实际副本渲染结果 |
| 另传 `"stop": true` 或在宿主终止 | 撤销任务许可，关闭试听。客户端退出、超时、录音或检测到工程切换也会中止。手动改动已绑定推子或片段时，下一次复核终止任务，保留人工修改 |

每次续用 `marine_changes_apply` 时只传一种后续动作。结果不明先查询原键，不重放。已结束的计划不能重新激活。整个迭代复用批量预检、进程存活检查、确认窗口与写入日志。没有独立的混音授权器，也没有模型可调用的批准动作。

## 掌机与 MCP 共用的逻辑

[共享 Lua](../src/panel/read_model.lua) 统一轨道名称、GUID、属性、发送声道与位置、FX 容器树及 Rack 命名规则。掌机创建发送和 MCP 预览共用录音与自动化保护、声道扩展计算、重复发送判断和回路搜索。掌机的 FX Rack 与 [FX 查询](../src/mcp/fx.lua) 共用参数身份、包络、调制、链接和容器映射检查。[共享写入函数](../src/panel/write_model.lua) 负责追加轨道、设置名称和声道、创建和配置发送及切换 FX 旁通。各入口自行管理确认和撤销范围。[掌机构建器](../build_panel.py) 和 [实验构建器](../src/mcp/build_lab.py) 直接装配这份源码。界面状态和缓存各自独立。改布局、皮肤和手势无需改 MCP。改共享规则时重建两个入口并跑回归。新增对外字段仍需更新契约和测试。

[stdio 适配器](../src/mcp/server.py) 负责分派和分页。[工具定义](../src/mcp/marine_schema.py)、[预览编码](../src/mcp/marine_preview.py)和[错误提示](../src/mcp/marine_errors.py)由两种目录共用。[管道客户端](../src/mcp/bridge.py) 验证配置、管道服务进程和会话变化。[可选扩展](../src/mcp/host_win.cpp) 仅在手动绑定后创建限当前用户的本机消息管道和工作线程，一次只处理一个请求。消息窗口将工作投递到 REAPER 主线程，调用固定的 [Read.lua](../src/mcp/read.lua)。请求不能指定脚本、动作编号或宿主 API。只有测试构建提供定时对照动作。

工程标签切走并被观察到，或收到新建、重新载入工程通知后，旧绑定失效。加载其他标签也可能触发保守失效。静默切走又切回、期间没有查询或通知时，按原绑定核对。退出客户端会取消该进程等待中的确认，宿主绑定持续到手动断开或宿主退出。会话文件随正常断开清理。进程被强制结束时可能残留已失效的文件，重启并重新绑定即可。

## 复现

先按[构建说明](build.md#构建-windows-版)从待测提交编译本地 Windows 三包。以下命令在同一干净检出中运行，沿用创建好的 Python 3.12 环境。把 `$exe` 和 `$out` 改成实际位置。先验包，再从清单选取同一提交的 Theme。

```powershell
$exe = 'C:\Program Files\REAPER (x64)\reaper.exe'
$py = '.\build\venv\Scripts\python.exe'
$out = 'build/win-candidate'
& $py build_release.py --verify --out $out --platform Win64
if ($LASTEXITCODE -ne 0) { throw '请核对工作树、原生模块与发行目录' }
$build = Get-Content -Raw -LiteralPath (Join-Path $out 'BUILD.json') | ConvertFrom-Json
$theme = $build.packages.Theme_Win64
$deck = Join-Path $out $theme.zip
if ((Get-FileHash -LiteralPath $deck).Hash -ne $theme.sha256) { throw 'Theme ZIP 与清单不符' }
& $py src/mcp/build_lab.py --reaper $exe
& $py src/mcp/build_lab.py --reaper $exe --audio-demo
& $py src/mcp/build_lab.py --reaper $exe --audio-demo --deck $deck
& $py tests/check_mcp_deck.py
& $py tests/check_mcp_context.py
& $py tests/check_mcp_midi_batch.py
& $py tests/check_mcp_selected_notes.py
& $py tests/check_mcp_relative_notes.py
& $py tests/check_mcp_note_audition.py
& $py tests/check_mcp_listen_metrics.py
& $py tests/check_mcp_midi_time.py
& $py tests/check_mcp_fx_latency.py
& $py tests/check_mcp_probe.py
& $py tests/check_mcp_access.py --reaper $exe --deck $deck
& $py tests/check_mcp_audio.py --reaper $exe
& $py tests/check_mcp_render.py --reaper $exe --demo
& $py tests/check_mcp_render.py --reaper $exe
& $py tests/check_mcp_fx.py --reaper $exe --demo
& $py tests/check_mcp_fx.py --reaper $exe
# 可选，需已安装 Pro-Q 4，另传 --khs-dir 指向含 kHs Distortion 的目录可跨厂商验证
& $py tests/check_mcp_enum.py --reaper $exe
& $py tests/check_mcp_arrange.py --reaper $exe
& $py tests/check_mcp_envelopes.py --reaper $exe  # 可加 --langpack 指定本地中文语言包
& $py tests/check_mcp_output.py --reaper $exe  # 可加 --scan-warning 在隔离目录测试真实 VST 扫描弹窗
& $py src/mcp/build_lab.py --empty --reaper $exe
& $py tests/check_mcp_model.py
& $py tests/check_mcp_writes.py --reaper $exe --expire
& $py build_panel.py
& $py tests/check_mcp.py --reaper $exe --extended --deck $deck
```

`--deck` 只使用本地独立版包的掌机资源和扩展，面板 Lua 从本工作树源码组装。这里验证组合运行，交付物本身还要按[发行文件验证](build.md#验证发行文件)单独核对。交互实验包使用本地启动脚本打开掌机，QA 实例只使用测试入口。省略它可只测无掌机路径。新配置在 REAPER 7.86 x64 下将 VST 搜索路径限定到该实例的 `Plugins/FX`，默认不复制缓存。其他宿主版本请复核搜索路径。可选 `--scan-cache` 仅用于复用旧测试配置的插件扫描和设备缓存文件，包括可选的 `reaper-vstshells64.ini` 多插件类索引。测试用的 [启动脚本](../tests/mcp_fixture.lua) 只在新建的 `MCP-qa-*` 合成工程里增删测试状态，模拟项目编辑和退出。用户实验目录不包含此脚本。

## 工程状态与错误恢复实测

2026-12-26，Windows REAPER 7.86 x64，隔离配置、临时工程和本地 stdio 客户端。当时的测试版本保留原工具名、校验规则和 26 个操作。READ 模式可见 8 个工具，开启受控写入后可见 11 个。当前可用工具以连接时的目录为准。

| 场景 | 结果 |
| --- | --- |
| [首次保存与后续编辑](../tests/check_mcp_output.py) | 未命名工程修改后 `saved=false, dirty=true`，首次保存后为 `true, false`，再次编辑后为 `true, true`。编辑前后磁盘 RPP 字节相同 |
| [批量删轨与撤销](../tests/check_mcp_cleanup.py) | 删至零轨零片段，`saved` 与 `dirty` 仍均为真，原 RPP 字节不变。一次撤销恢复 20 轨、效果器、片段和发送 |
| [分页上限](../tests/check_mcp.py) | 轨道、包络、时间线、路由和插件目录的上限与工具定义一致。各上限均可用，超过 1 项时拒绝并给出范围 |
| [片段编辑](../tests/check_mcp_arrange.py) | 同批片段相交和撞上已有片段均拒绝，端点相接可预览。旧版本号被拒后，核对原片段并更新版本号，可再次预览。被拒请求均为零写入 |
| [重复操作](../tests/check_mcp_fx.py) | 同一参数重复写相同值或冲突值均拒绝，改为一次写入后可预览。重复删除同一轨道也在预览时被拦截 |
| 防止重放 | 隔离输出测试制造文件名冲突，`partial` 回执保留已生成文件数并提示不要重放。[离线契约测试](../tests/check_mcp_contract.py) 另验证 `partial` 和 `unknown` 的警告优先于普通重试提示 |

## 大型插件参数分页与搜索

**保留参数身份校验后，三款插件读完整张表都比上一版快。** 默认每页 32 项时，Serum 2 少用约 1.34 秒，Pro-Q 4 少用 80 毫秒，kHs Distortion 少用 639 毫秒。两种页长合计 36 组配对，全部快于上一版。与最早版相比，Pro-Q 4 的整表耗时相差不到 1%，另外两款仍多用 3.3% 至 5.6%。

| 插件版本 | 参数数 | 默认整表页数 | 本次整表中位数 | 较上一版 | 改用每页 64 项后的整表中位数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Serum 2（2.1.5） | 2,626 | 83 | 1908.84 ms | -41.2% | 1120.76 ms |
| FabFilter Pro-Q 4（4.13） | 740 | 24 | 544.76 ms | -12.8% | 307.67 ms |
| kHs Distortion（2.4.5） | 2,091 | 66 | 1419.27 ms | -31.0% | 791.04 ms |

知道关键词时优先用 `search`，需要完整遍历时用 `limit=64` 可减少往返。单项搜索的收益有差异。Serum 2 搜 `filter` 的中位数从 33.27 降到 20.89 毫秒。kHs 搜 `type` 只有 19/36 次更快，两版均值相差约 0.001 毫秒，无法判断有稳定提升。

### 同实例三版对照

2026-12-26 在同一台 Windows 电脑上，用隔离的 REAPER 7.86 x64 加载各款 VST3 的初始状态。每款插件各用一个实例，固定宿主扩展、其他 Lua 模块与本机 stdio 客户端，只在 QA 副本中切换 `fx.lua`。最早版 `6bc02c0` 的普通分页只核对实例与总数，上一版 `edd887f` 用 Lua 核对有序的参数名和标识，`e087ac0` 由原生扩展扫描。三版全表逐项一致，搜索结果符合全表筛选，两版带保护的普通分页和搜索续页游标也一致。 以下历史数据只比较三份读取脚本，发行包的实际耗时需另测。

[原生扫描](../src/mcp/param_page_win.inc)只在当前固定 Action 中同步运行。每次翻页重新读取当前实例的参数名和匹配项标识，按原来的索引、名称和标识顺序计算游标。只向 [Lua 读取器](../src/mcp/fx.lua) 传回命中数、校验值和本页索引，不保存跨请求缓存。Lua 复核游标、实例和参数总数，只为当页参数读取值及写入限制。旧扩展缺少此接口、名称可能需要隐藏或原生缓冲区不足时，走保留完整校验的 Lua 路径。

下表为 `marine_fx_list` 往返中位数，单位为毫秒。三版预热后按全部六种顺序轮换。每版每种页长完整读取 6 轮，逐页数据来自这些遍历，含末页。另对首页、第二页和各次搜索分别测 36 次。三款插件共计 8,460 次计时请求，排除加载、预热、切换脚本、枚举测试和模型推理。变化列按本次相对各基线的耗时计算，负数代表更快。结果仅适用于这台电脑与上述插件状态。

### Serum 2

| 场景 | 每版样本数 | 最早版 | 上一版 | 本次 | 较最早版 | 较上一版 | 快于上一版的配对数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 逐页浏览，每页 32 项 | 498 | 22.06 | 39.65 | 22.96 | +4.1% | -42.1% | 493/498 |
| 逐页浏览，每页 64 项 | 252 | 25.65 | 41.19 | 26.47 | +3.2% | -35.7% | 241/252 |
| 整表，每页 32 项 | 6 | 1815.78 | 3248.49 | 1908.84 | +5.1% | -41.2% | 6/6 |
| 整表，每页 64 项 | 6 | 1078.82 | 1709.51 | 1120.76 | +3.9% | -34.4% | 6/6 |
| 默认首页 | 36 | 19.54 | 37.04 | 20.69 | +5.9% | -44.1% | 35/36 |
| 默认第二页 | 36 | 21.54 | 38.42 | 21.98 | +2.1% | -42.8% | 36/36 |
| 64 项首页 | 36 | 28.02 | 39.46 | 28.23 | +0.8% | -28.4% | 30/36 |
| 64 项第二页 | 36 | 27.57 | 40.48 | 30.42 | +10.4% | -24.8% | 31/36 |
| 搜索 `cutoff`（1 项） | 36 | 29.43 | 31.86 | 19.92 | -32.3% | -37.5% | 36/36 |
| 搜索 `macro`（8 项） | 36 | 30.33 | 32.40 | 20.16 | -33.5% | -37.8% | 36/36 |
| 搜索 `filter`（31 项） | 36 | 31.80 | 33.27 | 20.89 | -34.3% | -37.2% | 36/36 |
| 搜索 `lfo`（50 项） | 36 | 30.85 | 31.39 | 20.64 | -33.1% | -34.3% | 36/36 |
| 搜索 `lfo`（50 项）第二页 | 36 | 30.61 | 32.46 | 20.37 | -33.5% | -37.2% | 35/36 |
| 搜索 `mix`（0 项） | 36 | 28.75 | 31.75 | 20.38 | -29.1% | -35.8% | 36/36 |
| 搜索 `a`（2,444 项） | 36 | 35.69 | 35.13 | 22.33 | -37.4% | -36.4% | 36/36 |
| 搜索 `a`（2,444 项）第二页 | 36 | 34.45 | 36.48 | 20.57 | -40.3% | -43.6% | 36/36 |

### Pro-Q 4

| 场景 | 每版样本数 | 最早版 | 上一版 | 本次 | 较最早版 | 较上一版 | 快于上一版的配对数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 逐页浏览，每页 32 项 | 144 | 23.25 | 26.53 | 22.94 | -1.3% | -13.5% | 98/144 |
| 逐页浏览，每页 64 项 | 72 | 26.68 | 28.84 | 24.84 | -6.9% | -13.9% | 59/72 |
| 整表，每页 32 项 | 6 | 548.15 | 624.77 | 544.76 | -0.6% | -12.8% | 6/6 |
| 整表，每页 64 项 | 6 | 309.56 | 349.66 | 307.67 | -0.6% | -12.0% | 6/6 |
| 默认首页 | 36 | 25.95 | 28.22 | 24.32 | -6.3% | -13.8% | 27/36 |
| 默认第二页 | 36 | 23.25 | 28.27 | 24.11 | +3.7% | -14.7% | 28/36 |
| 64 项首页 | 36 | 26.75 | 29.63 | 25.50 | -4.7% | -13.9% | 27/36 |
| 64 项第二页 | 36 | 27.95 | 31.30 | 27.36 | -2.1% | -12.6% | 24/36 |
| 搜索 `band 1 shape`（1 项） | 36 | 20.79 | 19.37 | 18.19 | -12.5% | -6.1% | 21/36 |
| 搜索 `shape`（24 项） | 36 | 26.70 | 26.35 | 22.53 | -15.6% | -14.5% | 26/36 |
| 搜索 `frequency`（72 项） | 36 | 21.32 | 25.45 | 19.75 | -7.4% | -22.4% | 31/36 |
| 搜索 `frequency`（72 项）第二页 | 36 | 21.91 | 26.27 | 20.25 | -7.6% | -22.9% | 28/36 |
| 搜索 `gain`（27 项） | 36 | 20.11 | 20.61 | 19.73 | -1.8% | -4.3% | 21/36 |
| 搜索 `band`（576 项） | 36 | 28.64 | 28.51 | 23.94 | -16.4% | -16.0% | 29/36 |
| 搜索 `band`（576 项）第二页 | 36 | 28.99 | 27.73 | 23.74 | -18.1% | -14.4% | 30/36 |
| 搜索 `a`（604 项） | 36 | 28.18 | 27.89 | 25.91 | -8.0% | -7.1% | 22/36 |
| 搜索 `a`（604 项）第二页 | 36 | 28.11 | 27.93 | 24.54 | -12.7% | -12.1% | 28/36 |

### kHs Distortion

| 场景 | 每版样本数 | 最早版 | 上一版 | 本次 | 较最早版 | 较上一版 | 快于上一版的配对数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 逐页浏览，每页 32 项 | 396 | 20.86 | 31.29 | 21.53 | +3.2% | -31.2% | 367/396 |
| 逐页浏览，每页 64 项 | 198 | 22.59 | 32.54 | 24.24 | +7.3% | -25.5% | 174/198 |
| 整表，每页 32 项 | 6 | 1373.74 | 2058.02 | 1419.27 | +3.3% | -31.0% | 6/6 |
| 整表，每页 64 项 | 6 | 749.38 | 1061.28 | 791.04 | +5.6% | -25.5% | 6/6 |
| 默认首页 | 36 | 19.80 | 33.41 | 20.88 | +5.4% | -37.5% | 36/36 |
| 默认第二页 | 36 | 19.41 | 33.53 | 17.74 | -8.6% | -47.1% | 36/36 |
| 64 项首页 | 36 | 25.86 | 32.56 | 24.41 | -5.6% | -25.0% | 34/36 |
| 64 项第二页 | 36 | 24.81 | 31.55 | 23.73 | -4.3% | -24.8% | 28/36 |
| 搜索 `type`（1 项） | 36 | 17.42 | 19.32 | 18.59 | +6.7% | -3.8% | 19/36 |
| 搜索 `drive`（1 项） | 36 | 19.62 | 20.16 | 18.75 | -4.5% | -7.0% | 24/36 |
| 搜索 `mix`（1 项） | 36 | 21.38 | 20.11 | 18.98 | -11.2% | -5.6% | 20/36 |
| 搜索 `bias`（1 项） | 36 | 19.37 | 20.00 | 18.82 | -2.9% | -5.9% | 19/36 |
| 搜索 `filter`（1 项） | 36 | 19.74 | 20.11 | 18.63 | -5.6% | -7.4% | 19/36 |
| 搜索 `a`（6 项） | 36 | 19.69 | 19.12 | 18.39 | -6.6% | -3.8% | 22/36 |

### 枚举参数读写与撤销

| 插件 | 本次识别的可写枚举参数数 | 逐档验证的参数 | 初始档位 | 每版实际切换并撤销 |
| --- | ---: | --- | --- | ---: |
| Pro-Q 4 | 244 | Band 1 Shape | Bell | 其余 9 档 |
| kHs Distortion | 2 | Type | Overdrive | 其余 5 档 |

三版均对初始档位做预览，结果为已满足。每切换一档，先核对提交回执，再按参数名搜索，核对 `param_ref` 和显示值，最后撤销一次并复核原档位。**42 次写入、42 次单步撤销均通过。** 各版结束后，含可选项的完整参数表都与初始表一致。逐档验证只覆盖表中两个参数。

新版另跑了[枚举回归](../tests/check_mcp_enum.py)。Pro-Q 4 同批写入 Low Cut、80 Hz、Used 并一次撤销，另用多频段批次测试其他形状。kHs 测试了 Saturate 和 Drive +3 dB。两款插件都拒绝了无效档名和用归一化数值写入枚举的请求。模拟显示回读不符时，两款均返回 `rolled_back`，整表恢复到写入前的状态。

### 复测

[计时脚本](../tests/bench_mcp_params.py) 需要本地 Git 历史包含两个基线提交。下例使用各插件的常见目录，请按实际安装位置调整。每次计时会在对应隔离目录生成 `fx-pages.json`。最后一条命令运行新版枚举回归，三版逐档切换是单独的验收步骤。

```powershell
$vst = Join-Path $env:CommonProgramFiles 'VST3'
$serum = Join-Path $vst 'Serum2.vst3\Contents\x86_64-win'
$ff = Join-Path $vst 'FabFilter'
$khs = Join-Path $vst 'kiloHearts'
& $py tests/bench_mcp_params.py --reaper $exe --vst-dir $serum --plugin 'VST3i: Serum 2' --search cutoff macro filter lfo mix a
& $py tests/bench_mcp_params.py --reaper $exe --vst-dir $ff --plugin 'VST3: Pro-Q 4' --search 'band 1 shape' shape frequency gain band a
& $py tests/bench_mcp_params.py --reaper $exe --vst-dir $khs --plugin 'VST3: kHs Distortion' --search type drive mix bias filter a
& $py tests/check_mcp_enum.py --reaper $exe --vst-dir $ff --khs-dir $khs
```

## 批量 MIDI 与路由回归

隔离 REAPER 7.86 x64，使用本机 stdio 客户端和同一个已绑定工程。用 [midiBatch 测试工程](../tests/mcp_fixture.lua) 在一轨上创建 1,000 个独立空白 MIDI 片段，对前 32 个片段各预览一次相同的 CC 11 写入，合并为一次 `marine_changes_preview` 请求。保持客户端与扩展不变，只在隔离副本中切换 `timeline.lua` 和 `insert.lua` 的实现。每组预热一次，交替改变先后顺序，各测 7 次。

| 观测项 | 两个模块取自 `6bc02c0` | 本次改动 |
| --- | ---: | ---: |
| 实机单批预览往返中位数 | 855.68 ms | 76.02 ms |
| [模拟宿主](../tests/check_mcp_model.py) 同规模一次预检调用 `GetItemStateChunk` 的次数 | 32,032 | 1,032 |

实机计时从客户端发起请求到收到预览，排除应用、确认、撤销和模型推理。空白片段只反映这一组工程的扫描开销。片段引用与共享 MIDI 源索引只在单次 Action 内复用，下一次预检重新读取。另用 [实机事务测试](../tests/check_mcp_primitives.py) 核对写入和撤销。

[同目标发送的故障注入](../tests/check_mcp_model.py) 模拟列表重排、用户改动、匹配歧义和宿主拒绝清理。只能在新增发送可唯一识别且原有同目标发送保持完整时移除，移除后再次回读。发送仍存在时，恢复父轨输出也须先检查反馈路径。[实机路由测试](../tests/check_mcp_cleanup.py) 覆盖父子轨的操作顺序与一次撤销。

## 阶段 0 和 1 的 Windows 基线

REAPER 7.86 x64，MCP Python SDK 1.30.0，协商协议 2025-11-25。使用已有扫描缓存、模拟音频设备和合成轨道。以下是一次本机回归，不能外推到大型采样工程和低延迟声卡。

| 项目 | 结果 |
| --- | --- |
| 启动 | 隔离宿主至测试就绪约 3.5–3.7 秒。启动 stdio 子进程、握手、工具发现至首次路由结果约 492 毫秒 |
| 空闲对照 | 按需方案的周期回调计数为 0。仅供对照的 REAPER timer 约 33 次每秒。计数范围仅含桥接定时回调 |
| 工程摘要 | 按需方案 60 次，中位数 8.27 毫秒。定时方案 30 次，中位数 31.54 毫秒 |
| 轨道查询 | 10 轨取 10 条、80 轨取 64 条、200 轨取 200 条各 10 次，中位数约 8.72、14.75、24.10 毫秒。时间包含本机管道往返和 Lua，不含模型和 stdio |
| 播放中查询 | 200 轨取 64 条连续 20 次，中位数 16.07 毫秒。播放位置向前，播放状态保持。未测真实音频掉样或界面帧时间 |
| 只读副作用 | 16 个并发读取任务全部取得同一工程。查询前后工程计数、修改标记、撤销与重做栈顶、选轨数、播放状态、光标和缩放一致 |
| 身份与撤销授权 | 重名候选、重排后引用、过期分页、换页签、原标签重载、错误凭据、缺脚本、空调用、重复领取、嵌套调用均已测。请求等待中撤销会取消读取。退出测试中最后一次读取在卸载前完成，宿主正常退出并清理会话 |
| 确认窗 | 掌机未启动、展开、隐藏时验证实例归属和再次调出，覆盖拒绝、关闭、模拟同意、断连及真实 30 秒超时。未启动真实写入或录音 |

**全局计数不能证明数据未变。** 在该测试的后台 Lua 中，选轨、缩放、无关推子、Bass 扩声道和发送 3/4 → 5/6 后全局计数仍为 `r4`，显式提交测试撤销点后变为 `r5`。因此查询与预览每次都重新读宿主，不跨请求缓存工程结果。

## 阶段 2 验证

- [Windows 实机](../tests/check_mcp.py) 在 REAPER 7.86 x64 的独立配置中跑过 10、80 和 200 轨合成工程。200 轨覆盖六个只读工具、两页直连发送、重名 FX、重复预览、声道扩展、已有发送、反馈路径、过期引用和无效输入。两款同名 Lead 插件仍能辨认出 ReaEQ 和 ReaComp。
- 本次 200 轨实测未复制扫描缓存。连续 30 次预览 Kick → Orchestra，中位数 9.69 毫秒，P95 为 12.91 毫秒。完整读取 200 轨和只取引用、轨名、轨号各 10 次，中位数分别为 24.37 和 15.31 毫秒。计时含本地管道往返和 Lua，不含模型与 stdio。数据仅代表本机本次合成工程。
- 预览与查询前后，工程计数、修改标记、撤销与重做栈顶、播放状态、发送数、目标声道数、选轨数、光标和缩放一致。另由测试脚本把 Bass 上的接收从 3/4 改到 5/6，全局计数未变，再次预览依然能识别新配置。
- [离线测试](../tests/check_mcp_model.py) 对真实 Lua 入口提供模拟宿主，覆盖相同计数下换序和同名替换、无关版本变化、已完成声道扩展、经第三轨与父轨回送、录音和自动化保护、属性读取失败、路径遮蔽及 513 条发送分为 512 + 1 条。513 条为模拟数据。
- 另测阶段 0 的独立模拟确认窗。掌机隐藏时，30 秒超时期间未观察到模拟窗成为前台窗口，超时前后系统前台窗口句柄有变化，原因未定。阶段 2 的预览不调用模拟窗。
- 尚未验证 macOS、用户真实大工程、音频掉样及其他客户端。阶段 2 未提供写入。

## 阶段 3 验证

[受控写入测试](../tests/check_mcp_writes.py) 仅对独立测试实例的确认窗模拟点击。在 10 轨和 24 轨工程中，批量新建一条轨、改名一条轨、配置两条 3/4 发送及两次扩声道，回读六项变化。24 轨工程还验证了 20 条轨道改名只确认一次，一次撤销恢复全部原名。REAPER 会因增加目标而重排发送，下标必须按对端和声道再次定位。一次撤销恢复初始轨数、轨名、声道和发送数，重试不会重复执行。

测试还覆盖只读入口拒写、批内闭环、目标已满足、申请前改变声道、等待时改名、并发竞争、拒绝、关闭、断连和状态重查。10 轨工程另测了 120 秒真实审核到期及预览后 126 秒提交。故障注入分别验证完整补偿和保留新媒体的部分补偿。仅在 Windows REAPER 7.86 x64 合成工程中验证。未接入真实制作工程或 macOS。阶段 5 的音频分析和辅助混音另有独立回归，不纳入这组阶段 3 写入测试。

## 阶段 4 验证

[200 轨实机回归](../tests/check_mcp_fx.py)使用 Windows REAPER 7.86 x64、空扫描缓存、内置 ReaComp、ReaEQ 和原生容器。以下为一次运行的本机管道和宿主处理时间，不含模型、stdio 或人工确认。P50 取 10 次计时从短到长的第 5 个。

| 场景 | 结果 |
| --- | --- |
| 前 80 轨 FX 树 | 逐轨 80 次共 999.90 毫秒，批量 1 次 23.70 毫秒，返回内容逐项一致 |
| 80 个中文轨名 | 请求 9,078 字节，超过原 8 KiB。10 次预览 P50 为 20.56 毫秒，最大 29.61 毫秒 |
| 32 个不同实例旁通 | 请求 2,854 字节。10 次预览 P50 为 24.27 毫秒，最大 31.21 毫秒 |

两批分别通过一次确认、一次撤销与回读。超过 80 个改名、32 个混合操作或报文上限的批次均拒绝。还验证了重名插件、旁通父容器、跨实例参数、旧游标、离线、替换、调序、已有包络及等待期间手动修改。注入第二个 FX 操作失败后，前面的改名和参数变化已恢复。

这些上限是内置插件和合成工程下验证过的实验范围。尚未验证第三方插件的特殊取整、异步参数、真实大工程的实时音频性能或 macOS。阶段 4 的回归单独验证 FX 控制。

在两个独立的 REAPER 7.86 x64 空工程里通过 stdio 验证了[文本枚举](../tests/check_mcp_enum.py)的批量写入、单次撤销和模拟回读错误后的整批恢复。另见[三版逐档验证与覆盖范围](#枚举参数读写与撤销)。

在同一个 Pro-Q 4 实例上交替读取默认的前 32 项参数，与 `87f9635` 各测 72 次。管道与宿主往返中位数从 17.07 ms 变为 18.64 ms。紧凑 JSON 从 6176 字节变为 5994 字节。该结果只描述本次本机测试，不含 stdio 或模型耗时。

## 阶段 5 验证

[实机用例](../tests/check_mcp_audio.py) 在 Windows REAPER 7.86 x64 独立配置中使用七轨样例、内置插件和本地 MCP stdio 客户端。验证范围如下。

| 检查 | 结果 |
| --- | --- |
| 4 秒、48 kHz 双声道 | 每轨 192000 帧。峰值为 0.25 的正弦波测得 −12.0412 dBFS，RMS 为 −15.0515 dBFS。切换压缩器及改变推子后 FX 前读数一致。全零文件、纯 MIDI、无媒体与不可用的测量位置可区分 |
| 只比较 | 一次确认、两轮候选。两路同时降 6 dB，求和 RMS 从 −14.0824 变为 −20.0824 dBFS，采样峰值也下降 6 dB。选回第一轮后，工程修订、撤销、选区与视图等检查值保持一致 |
| 允许写回 | 两轮后选第一轮，回读 −3 与 +2 dB，重复请求未重复写入，一次撤销恢复。范围内的 ReaComp 参数和固定改名也通过同一路径。第二项故障注入后第一项推子恢复 |
| 保护 | 越界、错误槽位数、轮次冲突、跨客户端、未批准、超时、断连、主动终止、音量包络、用户改动推子及素材变化都已覆盖 |
| 本机试听 | 用测试替身检查 PCM 头、A/B 共用衰减与停止逻辑，未从真实扬声器验证音频输出。完整的 `mix.ps1` 客户端流程在测试副本上走过两轮，写入为零。`listen.ps1` 还走过轨道、总线和母带 WAV 回传 |

### 原生渲染实机记录

MIX+ 实测中，由掌机引擎创建嵌套容器并启用 MIX+，输入峰值 0.25，Rack Output v1 衰减 6 dB。轨道 FX 后的离线试听和 WAV 导出均测得 −18.0412 dBFS。在隔离配置中修改该 JSFX 后，新预览和已预览计划的提交都被拒绝。

[端到端用例](../tests/check_mcp_render.py) 经真实 stdio 客户端解码 `audio/wav`，校验频率对应的样本、相位、幅度、双声道、起点与帧数。使用 100 Hz 正弦测试轨，输入幅度 0.25，轨道内置 JS 增益乘二，推子减半，文件夹与母带 JS 各减半。

| 测量点或操作 | 结果 |
| --- | --- |
| 轨道 FX 后、推子后、文件夹输出、完整母带 | 采样峰值依次约为 0.5、0.25、0.125、0.0625。开始于 125 ms 的 1275 ms 分轨片段包含 61200 帧。4 秒母带包含 192000 帧 |
| 两轮推子反馈 | 测试客户端按解码后的峰值将推子相对初始值调至 −2 和 −2.9 dB。WAV 峰值从约 −24.08 降至 −26.08、−26.98 dBFS。一次授权，原工程未变。−27 dBFS 仅为此样例的反馈目标 |
| 插件参数 | 比较 JS 效果器的两个 Wet 设置后选回第一轮，原工程只写一次，一次撤销恢复 |
| 保护与清理 | 默认只回指标、未批准、另一客户端、过期候选及任务结束后均取不到音频。用户改动素材、启动期间停止或断开客户端时停止任务，检查临时目录已清理 |
| 本机耗时 | 小型七轨合成工程上首轮约 4 至 5 秒，后续每轮约 1.4 至 2 秒。包含独立实例启动或快照重载与渲染，未计入模型推理。没有调用外部模型，未测试真实声卡监听 |
