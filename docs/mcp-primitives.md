# MARINE MCP 1.1.0 · 操作与限制

请配套使用 1.1.0 的 DLL、Lua 和 Python 服务。无需给 MARINE 提供模型密钥。

## 默认回执和详情

同为 1.1.0 时，可调用 `marine_project_get({"full":true})` 检查 `features`。首次保存对应 `project.save_first`，可写档位对应 `fx.writable_enum`。所有工具都支持可选的 `"full":true`，只改变返回字段。旧客户端依赖原回执时在请求顶层传入，不放进单项操作。列表的筛选和分页仍生效。

- `marine_tracks_list` 默认或 `fields:[]` 只列轨号和名称。按 `name_contains` 搜索自动附带 `track_ref`，同名时按需加 `parent_name`。批量操作传 `"fields":["track_ref","gain_db"]` 等所需字段。需要全部属性时用 `full:true` 并省略 `fields`。不要用轨号代替引用。
- 精确查一对声道时，`marine_routing_get` 返回连接结论和匹配的发送。检查父轨、主发送和其他路由时用 `full:true`。
- 预览保留变更、非空警告和跳过项。较大的纯建轨批次默认返回 `changes_count` 与 `operation_counts`，文字清单按需读取。短写入会直接返回最终状态，较长写入仍按状态查询。写入成功从精简 `verified` 取新引用，并查看 `verified_count` 与 `operation_counts`。用原请求键调用 `marine_changes_status` 并传 `full:true` 查看完整回执，包括 `local_refs`。不要为查详情重提写入。错误保留原信息。

同一批里有两个同名旋钮时，按 `verified[].parameter.param_ref` 区分它们。包络回执保留 `target`、`active` 和区间内的 `point_count`，逐点结果可从完整回执读取。片段编辑保留起点、长度、静音与移调读数，速度图写入返回新的 `tempo_version`。

## 工程状态与分页

`marine_project_get` 的默认和完整回执都保留 `saved`，表示当前工程已有文件路径。本次修订另返回 `dirty`，表示 REAPER 当前是否把工程标为已修改。两项可以同时为真，例如打开已有工程后又编辑了片段。即使创建再删除一条轨道，宿主也可能保留修改标记。两个字段都不比较内存与磁盘内容，不能据此决定放弃修改。旧版缺少 `dirty` 时，修改状态未知。

`marine_project_get({"full":true})` 返回的 `limits` 按工具列出每页上限。兼容字段 `page=256` 和 `routes_or_fx=512` 仍保留。请以对应工具的 `limit` 定义为准。

| 查询 | 默认页长 | 上限 | 对应的 limits 字段 |
| --- | ---: | ---: | --- |
| `marine_tracks_list` | 64 | 256 | `tracks_page` |
| `marine_envelope_get` | 128 | 256 | `envelope_page` |
| `marine_timeline_get` | 64 | 128 | `timeline_page` |
| `marine_routing_get` | 仅传游标时 128 | 512 | `routing_page` |
| `marine_fx_list` 参数或已扫描插件 | 32 | 64 | `fx_param_page`、`fx_installed_page` |

路由查询省略 `limit` 和 `cursor` 时不分页。分页时指定一条轨道和单个方向，去掉目标筛选。使用 `track_refs` 读取 FX 树时不接受分页参数。

遇到过期引用时，先看错误回执里的 `state` 和 `next_step`。例如预览因 `ITEM_CHANGED` 被拒绝，用 `marine_timeline_get` 的 `view=items` 找到原 `item_ref`，核对变化后再决定是否用新的 `item_version` 重新预览。找不到原对象或有多个候选时停下核实。若写入状态为 `partial` 或 `unknown`，先核对回执和工程现场，不要重放原请求。

预览被拒绝且 `writes_performed=0` 时，可以按以下方式修正批次。

- `ITEM_OVERLAP`　用 `marine_timeline_get` 的 `view=items` 查看目标轨已有片段，再检查同一批尚未写入的片段。按操作使用的毫秒或 tick 核对区间。若符合原编辑意图，可让后一片段从前一片段结束处开始，再重新预览。
- `DUPLICATE_OPERATION`　检查同批里是否对同一目标重复操作或提出了互斥的修改。例如同一参数写了两次，或既调轨道音量又写该轨音量包络。确认意图后再整理批次并预览。两个值冲突时不要自行选用最后一个。

## 第一轮调用前

调用 `marine_project_get({})`，核对工程和授权。普通批次最多 32 个操作，纯改名最多 80 个。桥接请求按编码后字节计，普通 16 KiB，含 MIDI 的大请求 256 KiB，响应上限 512 KiB。超过时按完整操作拆批。每批分别校验并产生自己的撤销点。

`marine_changes_preview` 返回的计划可在 600 秒内首次提交。申请提交后，ASK 确认窗口另计 120 秒。获准的试调任务沿用 `duration_seconds` 的 5 至 600 秒时限。延长预览时间不会跳过提交前的目标校验。遇到 `PLAN_CHANGED` 或 `PLAN_EXPIRED`，重新读取、预览和提交。ASK 每批只确认一次。AUTO 沿用用户在本次工程绑定上的授权。

每次工程绑定保留 256 个已受理的幂等键。遇到 `SESSION_LIMIT`，本次提交没有写入，旧键仍可查询。先保存需要的回执和进度，再请用户在 REAPER 中切到 MCP OFF，重新绑定同一工程并选择 ASK。重连客户端后用 `marine_project_get` 核对工程，重新获取轨道、FX 等引用，只预览尚未完成的操作。单独重启客户端不会清空额度。

翻页时保留原筛选条件。片段列表按轨道、片段顺序、位置和长度核对，单独调整推子不会打断翻页。音符和 CC 还会检查片段与速度图版本。参数列表会检查名称和标识。收到 `STALE_CURSOR` 时去掉游标，从第一页重新读取。各页显示的是本次读取的属性。

### 推子与测量位置

| 想知道什么 | 请求方式 |
| --- | --- |
| 轨上原始媒体的电平 | `marine_audio_measure` 仅接受 `pre_fx` |
| 某轨或总线的 FX 输出 | `scope.render.position="post_fx"` 和 `track_ref`，此处信号还没经过该轨推子 |
| 某轨推子改动后的声音 | `post_fader` 和 `track_ref` |
| 整体混音与母带处理 | `master`，省略 `track_ref`。Master FX 不开放写入 |

`track.set_gain` 的 `delta_db` 是加到当前推子位置的增量，不是绝对值。需要达到目标值时使用“目标值减当前值”。它与同轨 `post_fx` 放在一个试调任务中会收到 `POST_FX_EXCLUDES_FADER`。要测上游推子对下游总线的影响，可以选择下游总线。默认只回传指标。只有明确授权 `recipient="mcp_client"` 才能调用 `marine_audio_listen` 领取短片段。

渲染状态带有 `retry_after_ms` 时，至少等待该时间再查询 `marine_changes_status`。输出文件只创建不覆盖，收到 `OUTPUT_EXISTS` 就换一个 `stem` 并重新预览。连续参数的 `value_display` 如果遇到 `DISPLAY_UNIT_UNAVAILABLE`、非单调或不可表示，读取 `marine_fx_list` 的 `value_normalized` 后改用归一化值重试。

`max_rounds` 是上限。每轮比较 `audio.candidate` 与 `audio.baseline`，达到用户的目标即可 `select_round` 结束，不必跑满。比如目标为 RMS 增加 3 dB，第一轮测得差值已在容差内即可选第 1 轮。`compare_only` 保留原工程，`apply_selected` 才提交选中结果，`select_round=0` 保留基线。峰值和 RMS 不能代表听感。

### 按名称查找插件参数

当 `marine_project_get({"full":true})` 的 `features` 包含 `fx.param_search` 时，可以给 `marine_fx_list` 传入以下参数。用实际工程和实例引用替换示例值。

```json
{"project_ref":"…","fx_ref":"…","search":"cutoff"}
```

`search` 按 REAPER 显示的参数名做字面子串匹配，忽略英文字母大小写，支持中文。插件目录仍用 `installed.name_contains`。不知道参数名时可省略 `search` 浏览原列表。

参数列表按插件原顺序排列，搜索和浏览都默认每页 32 项，`limit` 最大为 64。`total` 是命中数，`param_count` 是实例的参数总数。翻页时保留原搜索词，将 `next_cursor` 传给 `cursor`。搜索无匹配时返回空列表和 `next_step`，可以缩短关键词或省略 `search` 查看当前预设提供的参数。遇到同名参数时请核对原始 `index` 和当前值，写入仍须使用 `param_ref` 并遵守 `blocked_reason`。

连续参数的 `value_display` 可以直接写成 `-3 dB`、`50 ms` 或 `45%`。数值解析兼容插件显示的窄不换行空格、不换行空格、细空格和数学减号 `−`。`display` 保留插件原文，`dB` 和 `dBTP` 仍严格区分。

### 按插件显示的名称选择档位

在 `marine_fx_list` 的参数页看到 `writable_enum:true` 就能直接用原有的 `fx.set_param`。例如要选低切，传 `"value_display":"Low Cut"`。英文大小写可不同，需写全名。可用 `fx_ref` 加 `full:true` 读取本页的 `options`。

拼错时返回 `ENUM_VALUE_UNKNOWN`，传浮点值或范围时返回 `ENUM_DISPLAY_REQUIRED`。两者都会附带可选名称，改好后重新预览即可。带 `blocked_reason` 的档位仍只读。档位暂不支持包络编辑或连续范围试调。

### 让子轨只通过 Mix Bus 出声

以下是 `operations` 的例子。把 `<源轨>` 替换为真实的 `track_ref`。先核对源轨的父轨、现有发送和接收，避免重复送出。

```json
[
  {"op":"track.create","local_ref":"local_bus","name":"Mix Bus"},
  {"op":"routing.add_send","source_ref":"<源轨>","destination_ref":"local_bus","source_channels":[1,2],"destination_channels":[1,2]},
  {"op":"routing.set_main_send","track_ref":"<源轨>","enabled":false}
]
```

`routing.set_main_send` 控制 `B_MAINSEND`。普通轨直达 Master，文件夹内子轨直达父轨。关闭它可能造成静音，先确认替代路径能出声。`routing.add_send` 的 `position` 默认 `post_fader_post_pan`，也接受 `pre_fx`、`post_fx`。默认 `send_midi=false`，传 `true` 时开启 MIDI。源轨必须已有对应声道，目标要扩声道时显式传 `allow_channel_expansion=true`。相同映射与现状不符时报 `SEND_CONFLICT`，需要先核对。完成后回读 `main_send` 和发送列表。

预览按操作顺序判断反馈。例如要从文件夹父轨发送给子轨，先关闭子轨直达父轨的输出，再添加发送。顺序颠倒会在第一步触发 `FEEDBACK_BLOCKED`。如果执行失败且无法唯一确认新增的发送，MARINE 会保留现场并报告 `partial`。此时检查 `remaining_steps`，再用 `marine_routing_get` 核对主发送和具体声道。

### 清理试搭内容

停止播放后，在 `operations` 里提交同一种删除，最多 32 项。与其他写入分批。预览会列出影响范围，执行成功后可在 REAPER 里一次撤销。本操作保留磁盘媒体。

| 操作 | 必填定位信息与限制 |
| --- | --- |
| `track.delete` | `track_ref`。可含媒体、插件和路由。保护文件夹及其子轨、录音准备轨、硬件发送、输入 FX 和含锁定或分组片段的轨道 |
| `fx.delete` | `fx_ref`。仅普通顶层插件，相关自动化也会移除 |
| `item.delete` | `item_ref` 与最新 `item_version`。仅未锁定、未分组的单 take 片段 |
| `region.delete` | `number` 和实际 `start_ms`。仅区域，保留时间范围内的媒体 |
| `routing.remove_send` | `source_ref`、`destination_ref`、`source_channels`、`destination_channels`。仅唯一匹配的立体声发送 |

删除和外部文件发布可能部分完成。遇到 `partial`，先检查剩余操作或已创建文件。不要盲目重放或执行全局撤销。

### 合成及导出

`saved=false` 时，停止走带，单独预览并提交 `[{"op":"project.save_first","stem":"Session01"}]`。REAPER 在本机录音目录下新建 `Session01/Session01.rpp` 并将当前标签绑定到它。再次读取 `marine_project_get.saved`，确认后再预览后续操作。目录已存在时换一个名字。需要指定位置或使用已有的 Media 文件夹时，请用户在 REAPER 中选择保存位置。首次保存不搬移任何媒体。

`project.save_copy` 只保存副本。把 1 至 8 条 `media.synthesize` 放进同一批，每条的 `stem` 必须互异，忽略大小写。一次确认后由同一后台实例生成。成功后用下一批 `item.insert_audio` 放置到轨道。`project.render` 和 `project.save_copy` 仍各自单独提交。输出不覆盖已有文件，也不进入工程撤销栈。若返回 `OUTPUT_PARTIAL`，按 `files_created` 核对已发布的前几项。

渲染预检遇到 `SOURCE_UNAVAILABLE` 时，先用返回的 `track_ref` 调 `marine_timeline_get(view="items")`，按 `item_ref` 和 `start_ms` 找到片段并核对音源。优先恢复媒体链接，保留剪辑和包络。连续参数接受 `+3 dB` 和 `-1 dBTP`，单位需匹配插件显示，dB 与 dBTP 分开核对。

工程使用 MIX+ 输出级时，离线试调和 `project.render` 的临时副本会带上掌机配套的 Rack Output。若收到 `RACK_OUTPUT_UNAVAILABLE`，检查掌机与 MCP 是否配套，并核对 REAPER 资源目录下的 `Effects/MarinePocketStage/RackOutput_v1.jsfx`。文件缺失或内容不同都会停止本次操作，用户文件保持原样。

`project.render` 回执的 `audio.sample_peak_dbfs` 为采样峰值，`audio.rms_dbfs` 为双声道所有样本的均方根，静音值为 `null`。当 `audio.over_0_dbfs=true` 时，`warnings` 含 `SAMPLE_PEAK_OVER_0_DBFS`。浮点 WAV 仍然导出，不自动限幅或归一化。交付前可调整总线再复测。这两个读数不测真峰值或 LUFS。

### 解析回执

- 参数校验失败也会返回 `structuredContent`。读取 `error=INVALID_ARGUMENTS`、`path` 和 `reason`。`lane="fx"` 仅用 `fx_ref`、`param_ref` 定位，音量与声像才传 `track_ref`。`marine_fx_list` 的 `track_refs` 视图不能带 `limit` 或 `cursor`。
- 事务回执的 `operations_requested` 是请求数，`writes_performed` 按实际涉及的逻辑操作计数，`write_steps` 记录底层步骤，精简回执在成功且两者相等时省略它。一次发送附带扩声道仍算一项。另看 `state` 判断是否回滚。文件数量用 `files_created`。
- `UNKNOWN_REQUEST` 与 `state="not_found"` 表示当前绑定没有该请求记录。切换工程或断开重连可能清除历史，这不能证明以前没有写入。`state="unknown"` 表示结果无法确认，先核查工程，避免重复提交。

## 连接当前工程

1. Full 目录首次运行 `Setup_MCP.cmd`。用同目录的 `Start.cmd` 打开独立工作区，在掌机为目标工程选择 READ。没有掌机时，在 REAPER 动作列表选择 MARINE MCP 的只读绑定动作。
2. 支持 stdio 的客户端只需导入生成的 `client.json` 中的 `mcpServers.marine`。使用 [Codex 的 TOML 配置](https://developers.openai.com/codex/mcp/) 时可合并 `client.toml` 的服务条目。保留其他条目。已有同名服务指向别处时，请使用不同名称。移动工作区后重新运行设置并更新客户端路径。
3. 重新加载 MCP，调用 `marine_project_get({})`。核对当前工程的速度、拍号、轨道数、`saved`、`dirty` 和 `permissions`。需要详情时加 `"full":true` 读取 `features` 和 `limits`，按本次绑定判断可用能力。权限仍以当前会话的工具列表为准。
4. 未绑定、绑定已变更或宿主忙时先看 `error` 和 `next_step`。`Check_MCP.cmd` 可验证本地通道。换工程或改绑后请重新连接、获取引用。无需写入任何东西来测试连通性。

### 当前 agent 没有预注册工具

在 `Profile/Scripts/MarineMCP` 内用 `.venv\Scripts\python.exe -E -s -X utf8` 运行以下代码。它复用已安装的 MCP SDK 和同一个 stdio 服务。服务端固定连接指定的 REAPER 配置目录。没有传入 `--profile` 时，仅在已安装的 `Scripts/MarineMCP` 位置推断。源码实验目录需显式指定配置目录。

```python
import asyncio
from probe import connect

async def main():
    async with connect() as client:
        result = await client.call_tool("marine_project_get", {})
        print(result.structuredContent)

asyncio.run(main())
```

该方式验证的是 SDK 会话。原生客户端能否调用仍需在其会话内验证。设置脚本只生成配置片段，不修改其他软件的设置。模型宿主可能会把工具结果转发到云端。

## 已安装的音源和效果器

向 `marine_fx_list` 传入以下参数，替换其中的工程引用。查询使用 REAPER 已扫描的索引，不打开插件。可省略任意筛选条件，`installed: {}` 列出全部支持的条目。

```json
{"project_ref":"<project_ref>","installed":{"name_contains":"MODO BASS","format":"VST3","instrument":true}}
```

加载后核对插件文件、目录提供的组件编号和在线状态。显示名差异不影响核对。即使 Serum 2 与 Serum 2 FX 共用同一个文件，也会拒绝错误组件并回滚。

从 `installed` 选出唯一匹配，传给 `fx.add`。下例为 `marine_changes_preview` 的 `operations` 数组。既有轨道直接使用 `track_ref` 即可。

```json
[
  {"op":"track.create","local_ref":"local_bass","name":"Bass"},
  {"op":"fx.add","track_ref":"local_bass","plugin_ref":"<plugin_ref>"}
]
```

支持 VST 和 VST3。保留原有内置插件短名，`plugin` 与 `plugin_ref` 二选一。拒绝路径、失效引用和标记为 `ambiguous` 的条目。找不到新装音源时，检查当前实例的 VST 目录并在 REAPER 中重新扫描。只加载信任的插件。插件可能弹出授权窗口或加载采样，工程撤销不能撤回插件自己的外部行为。读回会核对实际插件身份和在线状态。

## 速度和拍号

调用 `marine_timeline_get`，传 `project_ref` 和 `view: "tempo"`。读取 `initial`、`tempo` 和 `tempo_version`。返回的 `tick` 从工程起点开始，四分音符为 960 tick，`start_ms` 以毫秒计。停止播放后，单独预览这一项。

```json
[
  {"op":"tempo.write","tempo_version":"<tempo_version>","points":[
    {"tick":0,"tempo_bpm":94.637,"numerator":6,"denominator":8},
    {"tick":2880,"tempo_bpm":96.463},
    {"tick":23040,"tempo_bpm":110,"numerator":4,"denominator":4}
  ]}
]
```

每批最多 256 点，按整数 tick 严格递增。BPM 取 20 到 400。拍号需成对传入，省略时沿用原拍号。同位置更新，其他点保留。空图首次在非零位置写入时，预览会显示起点。新增点为阶梯变化，暂不在渐变段中间插点。宿主按工程时基调整已有素材，变速后请重新查询片段位置。若收到 `TEMPO_CHANGED`，重新读取和预览。

## MIDI 控制器和片段移调

用 `marine_timeline_get` 的 `items` 找到 `item_ref`，再用 `view: "cc"` 和该引用读取事件及 `item.item_version`。用 `item.edit` 修改已有片段，或在 `item.insert_midi` 中随音符一起传入 `cc` 和 `transpose_semitones`。

```json
[
  {"op":"item.edit","item_ref":"<item_ref>","item_version":"<item_version>",
   "transpose_semitones":-12,
   "cc":[{"tick":0,"channel":1,"controller":64,"value":127},
         {"tick":960,"channel":1,"controller":64,"value":0}]}
]
```

- CC 从片段起点算，单位同为 960 tick / 四分音符，位置须在片段内。通道 1 到 16，默认 1。控制器 0 到 119，数值 0 到 127。每批最多 4096 个事件。
- 同一 tick、通道和控制器定位一个事件。已有事件改值时保留原曲线，新增事件使用阶梯形状。编辑时用 `value: null` 删除该位置的事件。遇到重复或无法精确定位的事件会拒绝写入。暂不修改共享池、循环、外部、偏移或变速 MIDI 源。移动或裁短片段与编辑 CC 分批处理。
- 移调使用当前 MIDI take 的绝对播放偏移，单位为整数半音，设为 0 可复原。原始音符不改写。`item.replace_midi` 仍只替换音符，保留控制器。

## 写入与验证

在掌机切至 ASK 并重连。按一次用户意图组织批次，先 `marine_changes_preview`，再用返回的 `plan_id` 和唯一的 `idempotency_key` 调用 `marine_changes_apply`。保持会话，遇到 `awaiting_confirmation` 或 `running` 用原键查询 `marine_changes_status`。不要换键重发。成功后查 `verified`，每批可在 REAPER 一次撤销。若发生 `partial` 或 `unknown`，先检查实际工程状态。

[模型测试](../tests/check_mcp_model.py) 无需安装插件，覆盖 Serum 2 的目录与实例标识差异、同文件不同组件、路径错误及离线拒绝。[实机测试](../tests/check_mcp_primitives.py) 使用独立的临时配置和 ReaSynth。默认检测标准目录下的 Serum 2 VST3 包，存在时额外执行音源加载、回读和撤销。其他音源可指定 `--vst-dir` 和 `--instrument`。另见[客户端握手](../tests/check_mcp_connect.py)和 [REAPER ReaScript API](https://www.reaper.fm/sdk/reascript/reascripthelp.html)。

## 本地验证

在 Windows x64、REAPER 7.86 的独立配置和合成工程上运行。下面的数字只描述这些用例。

- [路由与清理](../tests/check_mcp_cleanup.py)测试三种发送位置和 MIDI 回读，删除 19 条发送时核对索引变化。一次确认删除 20 轨后，原生撤销恢复插件、片段和发送。改动目标推子后再提交旧删除计划会被拦截。
- [离线比较](../tests/check_mcp_render.py)将推子提高 3 dB，推子后 RMS 差值为 3.0000 dB，客户端在第一轮达标后结束。改在同轨推子前测量时，预览拒绝该组合。
- [文件输出](../tests/check_mcp_output.py)核对 8 个采样的帧数、部分发布时的同名文件保护和实际 WAV 电平。经等增益总线转送并关闭直通后，母带 RMS 差值为 0.0000 dB。另一次导出故意达到 +4.00 dBFS，回执带超限警告。
- [确认与重试](../tests/check_mcp_writes.py)带 `--expire` 运行时实际等待，验证 120 秒未确认会过期，尚未申请确认的计划在预览约 126 秒后仍能提交。
