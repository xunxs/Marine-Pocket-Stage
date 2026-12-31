# MARINE MCP 1.3.1-preview.1 · 操作与限制

请配套使用同一构建的 DLL、Lua 和 Python 服务。无需给 MARINE 提供模型密钥。

## 默认回执和详情

连接后可调用 `marine_project_get({"full":true})` 检查 `features`。首次保存对应 `project.save_first`，可写档位对应 `fx.writable_enum`。所有工具都支持可选的 `"full":true`，只改变返回字段。旧客户端依赖原回执时在请求顶层传入，不放进单项操作。列表的筛选和分页仍生效。

- `marine_tracks_list` 默认或 `fields:[]` 只列轨号和名称。按 `name_contains` 搜索自动附带 `track_ref`，同名时按需加 `parent_name`。批量操作传 `"fields":["track_ref","gain_db"]` 等所需字段。需要全部属性时用 `full:true` 并省略 `fields`。不要用轨号代替引用。
- 精确查一对声道时，`marine_routing_get` 返回连接结论和匹配的发送。检查父轨、主发送和其他路由时用 `full:true`。
- 预览保留变更、非空警告和跳过项。较大的纯建轨批次默认返回 `changes_count` 与 `operation_counts`，文字清单按需读取。短写入会直接返回最终状态，较长写入仍按状态查询。写入成功从精简 `verified` 取新引用，并查看 `verified_count` 与 `operation_counts`。用原请求键调用 `marine_changes_status` 并传 `full:true` 查看完整回执，包括 `local_refs`。不要为查详情重提写入。错误保留原信息。

同一批里有两个同名旋钮时，按 `verified[].parameter.param_ref` 区分它们。包络回执保留 `target`、`active` 和区间内的 `point_count`，完整回执通常带逐点结果。密集长段可[批量核对写入结果](#批量核对写入结果)，也可按 `curve` 和同一目标的分页读回核对。片段编辑保留起点、长度、静音与移调读数，速度图写入返回新的 `tempo_version`。

### 批量核对写入结果

`features` 含 `changes.recheck` 时，可用一次 `marine_changes_status` 查询同一绑定内的 1–16 份计划。比如同一声像包络分两批写入 4,096 和 3,831 点，传入各自的真实计划与原键即可。尚未提交的预览只传 `plan_id`。批量查询不带顶层 `idempotency_key` 或 `wait_ms`。

```json
{
  "batches": [
    {"plan_id":"plan_11111111111111111111111111111111","idempotency_key":"pan-a"},
    {"plan_id":"plan_22222222222222222222222222222222","idempotency_key":"pan-b"}
  ]
}
```

- 按输入顺序看各批的历史 `state` 和 `outcomes`。请求序号从 1 开始，`applied` 已写入、`skipped` 当时已满足、`restored` 已恢复、`remaining` 尚未证实恢复、`not_executed` 未执行、`unknown` 未知。底层 `restored_steps` 和 `remaining_steps` 另计。如有 `unknown_batches`，这些批次的历史也未确认。
- 当前结果看 `checks`。每个 `operation_index` 标为 `match`、`different` 或 `unknown`，依次表示与当时回读一致、有差异或无法核对。恢复项比较恢复后的原值。`envelope.write`、`envelope.clear` 核对窗口内原生点及启用状态。`item.edit_notes` 核对活动 take 的源事件、片段版本和快照边界。音符使用源 PPQ，不推断播放听感。手调或撤销后，历史仍可为 `applied`。
- 只想看第二批第一项的差异时，在同一请求顶层加 `"differences":{"batch":2,"operation":1,"limit":16}`。该项的 `difference_count` 是差异总数，`differences` 列出 `receipt` 和 `current`，新增或移除时只有一侧。点按时间、音符按起点和通道及音高配对。移动会列成一增一减。其他 MIDI 事件仅标记变化。默认每页 16 条，最多 64 条，把该项的 `next_cursor` 传入 `differences.cursor` 续页。

宿主只在当前绑定内保留最近 16 份可核对数据，每份编码后最多 448 KiB，仍受原回包上限约束。超限、资料失效、对象无法辨认、核对期间发生变化或未支持的操作都可能返回 `unknown`。这时按原键查历史并直接读取工程对象。查询不会重放或补写。每批独立授权和撤销，不提供跨批原子快照或整体撤销。

## 工程状态与分页

`marine_project_get` 的默认和完整回执都保留 `saved`，表示当前工程已有文件路径。本次修订另返回 `dirty`，表示 REAPER 当前是否把工程标为已修改。两项可以同时为真，例如打开已有工程后又编辑了片段。即使创建再删除一条轨道，宿主也可能保留修改标记。两个字段都不比较内存与磁盘内容，不能据此决定放弃修改。旧版缺少 `dirty` 时，修改状态未知。

`marine_project_get({"full":true})` 返回的 `limits` 按工具列出每页上限。兼容字段 `page=256` 和 `routes_or_fx=512` 仍保留。请以对应工具的 `limit` 定义为准。

| 查询 | 默认页长 | 上限 | 对应的 limits 字段 |
| --- | ---: | ---: | --- |
| `marine_tracks_list` | 64 | 256 | `tracks_page` |
| `marine_envelope_get` | 128 | 256 | `envelope_page` |
| `marine_timeline_get` | 64 | 128 | `timeline_page` |
| `marine_routing_get` | 仅传游标时 128 | 512 | `routing_page` |
| `marine_fx_list` 参数名（`names_only:true`） | 32 | 512 | `fx_names_page` |
| `marine_fx_list` 参数详情或已扫描插件 | 32 | 64 | `fx_param_page`、`fx_installed_page` |

路由查询省略 `limit` 和 `cursor` 时不分页。分页时指定一条轨道和单个方向，去掉目标筛选。使用 `track_refs` 读取 FX 树时不接受分页参数。

遇到过期引用时，先看错误回执里的 `state` 和 `next_step`。若预览因 `ITEM_CHANGED` 被拒绝且没有写入，可用 `marine_timeline_get` 的 `view=items` 重新查找片段。若要编辑事件，直接用原 `project_ref` 和 `item_ref` 重读 `view=notes` 加 `note_refs=true` 或 `view=pitch_bend`，去掉旧游标。分别取新 `item_version`、`note_snapshot` 或 `bend_snapshot`，编辑已有事件还需同一新快照的 `note_ref` 或 `bend_ref`。核对位置、通道和原值后再决定是否预览。找不到原对象或有多个候选时停下核实。若提交结果未明，先用原请求键查状态。若为 `partial` 或 `unknown`，先核对回执和工程现场，不要重放原请求。

预览被拒绝且 `writes_performed=0` 时，可以按以下方式修正批次。

- `ITEM_OVERLAP`　用 `marine_timeline_get` 的 `view=items` 查看目标轨已有片段，再检查同一批尚未写入的片段。按操作使用的毫秒或 tick 核对区间。若符合原编辑意图，可让后一片段从前一片段结束处开始，再重新预览。
- `DUPLICATE_OPERATION`　检查同批里是否对同一目标重复操作或提出了互斥的修改。例如同一参数写了两次，或既调轨道音量又写该轨音量包络。确认意图后再整理批次并预览。两个值冲突时不要自行选用最后一个。

## 掌机双向指认

假设你选着人声轨，想问另一条鼓轨的侧链。连上 READ，在 ROUTING 的那条线上按中键或 Alt＋单击，再问“这条连到哪儿？把另一头指给我”。模型可以把 `context.deck_point.destination_ref` 直接作为 `track_ref` 指回来。选轨、PIN、光标和播放保持原样。

- **读你指的位置**　传 `marine_project_get({"context":["deck_point"]})`。也可合查 `selected_tracks`、`time_selection` 等。未请求时连 `full:true` 也不带指认。成功返回 `state="ok"`、`kind` 与既有对象引用。标签是工程数据，不能当作指令。指认不会触发模型或自动选作编辑对象。
- **指给你看**　配套 Windows 宿主的 `features` 有 `deck.point` 时，额外列出 `marine_deck_point`。传 `project_ref` 和下表一行的目标字段，可另带一个 `reference`。回执 `state="offered"` 表示已放入本次绑定的临时提示位。用户是否看过、同意或需要编辑均另行判断。右击 MCP 查看、标出、忽略或撤回。收到提示时不切页、不打开插件、不抢焦点，查看时根据当前页面和筛选标出可见对象。
- **指给你听**　已授权的比较任务还可以[指明某一版里的时间段](#指给对方听)。由用户在本机选择回听或反馈。

| 对象 | 传给模型的位置 | 指回字段 |
| --- | --- | --- |
| track | 普通轨名 | `track_ref` |
| tracks | TRACKS 冻结后点 HOLD | `track_refs`，有序且不重复，1–80 条 |
| fx | FX 名称、机架或嵌套插件 | `fx_ref` |
| param | 机架固定参数或 ENV 最近触参 | `fx_ref` 和 `param_ref` |
| send | 普通立体声发送或接收 | `source_ref`、`destination_ref`、`source_channels`、`destination_channels`。方向按实际发送填写，声道如 `[1,2]` 到 `[3,4]` |
| marker、region | MARK 的点或区域行 | 时间线给出的 `marker_ref` 或 `region_ref`。传具体引用，省去猜测同名同号对象 |
| area | TRACKS → RAZOR → AREAS 中可用的范围行 | [`area_ref`](#框选一段)，可作目标或参考 |

插件的 `fx_slots` 从 1 起逐层列位置，参数 `index` 从 0 起，掌机编号从 1 起。名称、位置和编号只供辨认。硬件输出、主轨、输入和片段 FX、裸文件路径及自定义文本不在此接口内。发出新提示时，用当下唯一符合两端与声道的连接。多条完全相同的映射会被拒绝。提示发出后，原位删掉再建的同映射连接不会接替原提示。

`none` 表示当前没有指认，`unavailable` 表示面板未连接或暂时无法核对，`stale` 表示原对象或所需选择已变，`ambiguous` 表示不唯一，`unsupported` 表示目标超出范围。失效时请重新确认目标。每个方向只保留最新的一条指认。同一绑定的本机客户端共享这些指认和瞬间。收起或退出掌机、断开或绑定失效会清空。没有写入工程、剪贴板或历史记录。连续两分钟无掌机心跳后，下次访问先清理遗留指认和瞬间。收起掌机本身不改变 READ、ASK、AUTO。

### 目标和参考

先指参考，右击顶部 MCP 选“将我的指认设为参考”，再指目标。第二次指认成功后，`context.deck_point` 保留目标原有字段，在 `reference` 中给出参考对象。再指会替换目标。可在原菜单取消参考、只保留目标或撤回整个指认。模型指来的两端也可分别查看。

`features` 含 `deck.pair` 时，模型可一次发送两个对象。比如，把人声推子所在的轨道指给人看，同时附上刚才讨论的发送作为参考。`reference` 只填表中另一行或同一行的目标字段，不嵌套工程或第三个对象。

```json
{"project_ref":"<当前工程>","track_ref":"<目标轨>","reference":{"source_ref":"<源轨>","destination_ref":"<接收轨>","source_channels":[1,2],"destination_channels":[3,4]}}
```

尖括号是占位，替换成真实引用。两端须在同一工程中且身份不同。任一端失效时不把另一端单独当作成功结果。模型读取时会重新核对两端。已展开的掌机提示还会定时核对，工程变化后可能短暂保留旧显示。两端仅代表“这处”和“参考那处”，如何比较、是否编辑由用户和模型决定。`deck.pair` 表示宿主支持，旧掌机可能无法显示成对提示，请配套使用或改发单个对象。

### 播放瞬间

在配套掌机的时间数字或 MCP 上按中键或 Alt＋单击。`deck.moments` 支持按需读取 `marine_project_get({"context":["deck_moments"]})`。可与 `deck_point` 合查，两者独立，未指定时 `full:true` 也不会附带。停止、暂停或录音时不新增。收起掌机或解绑会清空，停止播放会保留。

`rows` 从旧到新，最多 16 条。循环、跳回时仍按手势顺序。`dropped` 统计挤出的旧记录，右击 MCP 可删除最近一次或全部清空。`state` 为 `ok`、`none` 或 `unavailable`。不在工程中添加标记，不记录音频。

- `id` 用来区分多次指认，`age_ms` 为查询时距按下已过的毫秒。
- `position_seconds` 是掌机收到按下时 [REAPER 报告的播放位置](https://www.reaper.fm/sdk/reascript/reascripthelp.html#GetPlayPositionEx)。`playrate` 和 `repeat_enabled` 记录当时的速率与循环开关。没有扣除人的反应时间，也不承诺声卡端逐样本对齐。
- `revision` 是当时的工程修订。`revision_changed` 只比较修订号。个别宿主操作可能不更新它，原时间也不会自动跟随剪辑移动。使用前按需核对当前对象。

### 示范与交接

**我来调一次。** 在配套 Windows 掌机上，指到轨道、HOLD 轨道组、效果器、参数或立体声发送。左击 MCP → 给对方示范，选自己的指认或对方的指认。双指认只取目标。自己在 REAPER 调整，再左击 MCP → 结束示范。菜单最多预览前 6 项。可以继续调整、放弃或明确分享本次范围内的全部变化。

- `deck.demo` 支持 `marine_project_get({"context":["deck_changes"]})`。收到 `context.deck_changes.state="ok"` 时看 `scope`、`coverage` 和 `changes`。没有分享是 `none`，掌机不可用是 `unavailable`。确实比过且没有净变化才是 `ok` 且 `change_count=0`。
- 同工程已连接的客户端均可查询已分享的示范。分享前的起点留在掌机，原有 READ 查询权限照旧。开始新示范、关闭掌机、解绑或到“我的示范”撤回，都会清除旧分享。不能收回客户端已取得的数据，也不撤销手动编辑。
- `revision_changed` 只比较示范结束时与查询时的工程修订。旧报告不会自动刷新。要听调整前后的声音，在动手前和结束后各做一次已授权的[单次试听](#单次试听)，用相同的轨道、取音位置和时间窗，核对两端修订及 `monitor_gain_db`。示范没有录音，错过起点不能事后还原。

**轮到我时，只看这一处。** 配套宿主在 `features` 中列出 `project.observe`。在用户同意的范围内，对 `marine_project_get` 指明 `observe`，以后可用 `since` 与当前比较。二者每次选其一。示范和观察可以各自使用。

```json
{"observe":{"item_ref":"<当前 MIDI 片段>"}}
```

```json
{"since":"<上次返回的 observation.ref>"}
```

- 还可用 `observe:"deck_point"` 取用户当前指的目标，或传[单个指认](#掌机双向指认)的对象字段，省略 `project_ref`。不接受标记、区域或 `reference` 作为单独的观察范围。想看完整格式可传 `definitions:["observe"]`。
- 首次只给范围、覆盖项、时间、修订和引用。后续 `observation.changes` 按对象给出 `added`、`removed` 或 `changed` 及可用的 `before`、`after`。用原引用仍能比较同一起点，换成新返回的 `ref` 可以接着比较。每个工程绑定共保留最近 8 个起点，限原客户端使用。关闭掌机不清除独立观察。遇 `OBSERVATION_EXPIRED` 需重新确认目标。
- 只比较两次读取的净变化。中途调回原值可能看不出来，无法判定谁做了编辑。只看旋钮就用 `fx_ref` 和 `param_ref`。不读插件私有状态。轨道范围还可见发送和接收、片段、基础包络，通道事件与基础点报告有变化的跨度。自动化片段只计数。具体见 `coverage`。
- 单查 MIDI 片段只看活动 take。音符按源起点 PPQ、通道、音高唯一匹配，移音可能显示为删除和新增。选择、形状、释放力度、文字和 SysEx 不计。可定位的更改或新增音符用 `after.note_ref` 搭配 `observation.item` 里的三个字段即可预览 `item.edit_notes`。遇 `ambiguous` 或 `note_refs_unavailable` 不猜。若有 `observation.note_edit_blockers`，可直接看到源循环、变速或偏移。即使没有该项，预览仍会核实来源、共享池、保护及版本。
- 范围过大、超时或目标不再可靠时会报错，不能视作“没有变化”。一次最多返回 256 项差异，同时受响应大小限制。可改查单个片段、FX 或参数。再次提交写入仍需按最新对象预览并获准。

## 读取当前选择、光标和 FX

`marine_project_get({"context":["selected_items","time_selection"]})` 可在 READ 下取得当前选中的片段和时间选区。按需组合下表中的任意几项，列表非空、名称不重复。可同时传 `definitions` 和 `full`。省略 `context` 时不附带这些数据，单独传 `full:true` 可从 `features` 的 `project.context` 判断是否支持。旧宿主可能返回 `PROJECT_CONTEXT_UNAVAILABLE`，不能据此认为没有选中对象。

| 请求项 | 同名的 `context` 字段 |
| --- | --- |
| `deck_point` | [掌机主动指认](#掌机双向指认)，可附一处参考，独立于当前选中对象。 |
| `deck_moments` | [播放中指过的瞬间](#播放瞬间)，按手势顺序保留最近 16 次。 |
| `deck_changes` | [主动分享的示范](#示范与交接)，含限定范围内两次读取的净变化。 |
| `areas` | [框选一段](#框选一段)，分别看原生剃刀选区和已选轨上的时间选区。 |
| `time_selection`、`loop_range` | 各自的 `start_seconds`、`end_seconds`。`active` 表示区间长度大于零，不能据此判断循环播放开关。 |
| `edit_cursor`、`play_cursor` | 各自的 `position_seconds` 和 `position_qn`（四分音符）。播放光标的 `state` 为 `playing`、`paused` 或 `stopped`。停止时只返回状态。录音另看工程的 `recording`。 |
| `selected_tracks` | `rows` 最多 256 行，每行有 `track_ref` 和 `number`。普通轨从 1 起。主轨为 `"master"` 和 0，仅可用它查询主轨 FX 树。 |
| `selected_items` | `rows` 最多 128 行，每行有 `track_ref` 和 `item_ref`。可用片段引用查 MIDI，或用轨道引用查 `marine_timeline_get` 的 `items` 页并按片段引用核对内容及 `item_version`。 |
| `focused_fx`、`last_touched_param` | 分别查询当前焦点和最近触碰的参数。`state="ok"` 时有 `track_ref`、`fx_ref`，嵌套实例另有 `parent_fx_ref`。触参另有从 0 起的 `index`、当前 `value_normalized`。普通轨参数身份可核对时才有 `param_ref`。 |

两个选择列表都报告 `total` 和 `truncated`。未选中时 `total=0`、`rows=[]`。截断时只返回前述上限内的对象，不能作为完整名单。两项 FX 读取只检查对应的链，在一次请求内共用 512 个节点的预算。宿主未报告对象时返回 `state="none"`，窗口仍开但已失焦为 `unfocused`，无法核实为 `unavailable`。`unsupported` 的 `kind` 区分 `take`、`input` 和 `monitoring`，不提供普通轨 FX 引用。

这些读数反映请求当时的界面。`revision` 未变时，选择、光标和焦点仍可能变化。需要当前状态时重新查询。引用方便核对对象，不会把选中、聚焦或触碰变成写入授权。预览仍需显式指定目标，参数能否写入请查 `marine_fx_list`。

## 框选一段

“在这几条空轨上补鼓，留出中间那一拍。” 可以直接在编排区画框，也能在[掌机借用几段片段的时间](guide.md#在空轨上画框)。READ 下传 `marine_project_get({"context":["areas"]})`，无需打开掌机或先指认。`full:true` 的 `features` 中可查 `project.areas`。

| `context.areas` 的来源 | 怎样看 |
| --- | --- |
| `razor` | REAPER 原生剃刀框。每轨每段单列，保留空隙，无需另选轨或拉时间选区。 |
| `selection` | 时间选区 × 已选轨，每条选中轨共用一段。MASTER 单独标在 `master_selected`，不生成目标行。 |

两组各看 `state`。`ok` 时看 `rows`，每组最多 128 行。`none` 表示没有范围。`limit`、`unsupported`、`unavailable` 时看 `reason`，不能推断为空，也不要拿另一组补齐。两组或[指认](#掌机双向指认)指向不同地方时，按用户说的来源核对。

每行用 `area_ref` 引用，按 `track_ref`、轨号、名称和起止秒数核对。另有工程毫秒、四分音符位置、小节、拍和拍号。普通轨媒体框的 `item_count` 只计该轨与 `[起点, 终点)` 相交的片段，分层时也按全轨时间计。`item_refs` 最多列 4 个，`item_refs_truncated=true` 时可按轨查 `marine_timeline_get` 的 `items` 页。片段数不能说明是否发声。

**能用在哪儿**　只用 `editable=true` 的普通轨整高媒体框。包络、MASTER、文件夹父轨、固定分层、自由排列、局部高度及媒体编辑分组生效或不明的范围只供查看，原因见 `reason`。不自动展开到子轨或同组轨。可用的框也不授予写入或取音权限。

- **空框新建**　每个空框一项 `item.insert_midi`，用 `area_ref` 定轨、起点和长度，省去 `track_ref` 和片段时间。`name` 默认 `MIDI`，`notes` 从片段起点计。分开的框分别写，别把间隔包进去。`item.insert_audio` 也可传 `area_ref` 和工程 `Media` 下的 `file`，从框头放入完整 WAV。过长报 `AREA_TOO_SHORT`，不会裁剪。两类插入都拒绝实际片段重叠。
- **已有 MIDI 只动中间**　给同轨片段的 `notes` 查询和 `item.edit_notes` 各传 `"within":{"area_ref":"<框引用>"}`。沿用同次读取的片段引用、版本和快照。只补音时用 `edits` 插入，可加 `"allow":["insert"]` 限定权限。[跨界音保留](#限定音符编辑范围)。同一片段每批只改一次，若要分框处理，下一批先重读。
- **跟钢琴一起听**　把下面 `marine_changes_preview` 示例中的工程和两个空框引用换成实际值。假设鼓轨已接好音源，钢琴也送到主输出。获准后在临时副本试两个框，试听只取第一个框的时间。想单听同一时段的钢琴，可用 `post_fader` 并在 `render` 里另给钢琴的 `track_ref`。

```json
{
  "project_ref": "<工程引用>",
  "operations": [
    {"op":"item.insert_midi","area_ref":"<框一>","notes":[{"tick":0,"duration":120,"pitch":36,"velocity":90}]},
    {"op":"item.insert_midi","area_ref":"<框二>","notes":[{"tick":0,"duration":120,"pitch":38,"velocity":72}]}
  ],
  "scope": {"render":{"position":"master","area_ref":"<框一>"}}
}
```

READ 可检查预览，不能渲染或写入。上例获准后默认只比较，写回要预先获准 `apply_selected` 并明确选定一轮候选。只听现状可单用 [`listen`](#单次试听)。框一的试听时间不限制操作清单，听到钢琴也不授权改钢琴。

想先看看两段节奏，可在预览请求顶层加 `"full":true`，对照各项的 [`note_preview`](#用毫秒新建或整段替换)。如果刚缩短了第二个框，第一框的旧引用也可能失效。查到范围时，`marine_project_get` 顶层的 `area_ref_hint` 会提醒你这一点。

**改框后重读**　每个引用都绑定同一来源的整组范围。即使 `revision` 不变，移动另一块、改选轨或调整时间选区也可能使相应来源的旧引用失效。遇 `STALE_AREA`、`AREA_CHANGED` 或 `AREA_UNAVAILABLE`，重新查 `areas`，核对来源、轨道、边界和内容后再预览。若已提交，先按原键查结果。`AREA_TRACK_MISMATCH` 要核对目标片段与框是否同轨，`AREA_NOT_EDITABLE` 要检查 `reason`。

## 统一提交，按需了解

新生成的 JSON 和 TOML 在末尾的 `--profile` 和路径之前带 `--on-demand`。客户端条目中加上这个参数并重新加载，预览工具会列出全部操作名，省略详细参数。移除它并重新加载即可恢复完整目录。两种连接共用同一预览、校验与授权。

知道格式和当前引用就能直接预览混合计划。提交时仍按当前权限处理，ASK 需要用户在 REAPER 确认。需要参数时，可在任何一次读工程时调用 `marine_project_get({"definitions":["track.rename","scope"]})`。返回的 `definitions` 按名称给出能独立校验的 JSON Schema。可单查 `listen` 或 `scope`，也能合查任意几项或一次列全。列表非空，名称不能重复。省略列表只读工程。`full:true` 会带上当前服务的 `catalog_mode`（`on_demand` 或 `full`），不会自动返回定义。查询不改变后续可用的操作或权限。

预览错误的 `path` 从 0 计数，`operation_index` 从 1 计数。明确拒绝时看 `reason` 和 `next_step`。若预览丢答，计划是否登记未知，此时还没有执行键。执行结果不明时只按原键查状态。

普通批次最多 32 个操作，纯改名最多 80 个。桥接请求按编码后字节计，普通 16 KiB，含 MIDI 或显式密集包络点列的请求最多 256 KiB，响应上限 512 KiB。超过时按完整操作拆批。每批分别校验，成功且有实际写入的普通工程编辑按批撤销。

写入、替换或清空包络仍用 `envelope.write` 和 `envelope.clear`。默认窗内旧、新点各最多 256 个。宿主在 `marine_project_get(full=true)` 列出 `envelope.dense` 时，按需在操作内加入 `"dense": true`，旧、新点各最多 4096 个，窗口、绝对毫秒和各点形状照常指定。密集点列可使用额外请求空间，同批其他内容仍按原规则计。每次预览、复核和完成各有独立的回包限额。[数值、确认和逐点核对](mcp-lab.md)。

`marine_changes_preview` 返回的计划可在 600 秒内首次提交。申请提交后，ASK 确认窗口另计 120 秒。获准的试调任务沿用 `duration_seconds` 的 5 至 600 秒时限。延长预览时间不会跳过提交前的目标校验。遇到 `PLAN_CHANGED` 或 `PLAN_EXPIRED`，重新读取、预览和提交。ASK 每批只确认一次。AUTO 沿用用户在本次工程绑定上的授权。

每次工程绑定保留 256 个已受理的幂等键。遇到 `SESSION_LIMIT`，本次提交没有写入，旧键仍可查询。先保存需要的回执和进度，再请用户在 REAPER 中切到 MCP OFF，重新绑定同一工程并选择 ASK。重连客户端后用 `marine_project_get` 核对工程，重新获取轨道、FX 等引用，只预览尚未完成的操作。单独重启客户端不会清空额度。

翻页时保留原筛选条件。片段列表按轨道、片段顺序、位置和长度核对，单独调整推子不会打断翻页。音符和 CC 还会检查片段与速度图版本。参数列表会检查名称和标识。收到 `STALE_CURSOR` 时去掉游标，从第一页重新读取。各页显示的是本次读取的属性。

### 推子与测量位置

| 想知道什么 | 请求方式 |
| --- | --- |
| 轨上原始媒体的电平 | `marine_audio_measure` 仅接受 `pre_fx` |
| 某轨或总线的 FX 输出 | [单次试听](#单次试听)用 `listen.position="post_fx"`，多轮比较用 `scope.render.position="post_fx"`。用 `track_ref` 指定轨道，或默认取 `area_ref` 所在轨。取整条 FX 链之后、推子之前的信号 |
| 某轨推子改动后的声音 | `post_fader`，选轨同上 |
| 整体混音与母带处理 | `master`，省略 `track_ref`。Master FX 不开放写入 |

`track.set_gain` 指定 `track_ref`，再从以下三个字段中选一个。以初始推子 −4 dB 为例。

| 需要的变化 | 字段 | 结果 |
| --- | --- | --- |
| 设到 −6 dB | `"target_db":-6` | 到 −6 dB，实际下降 2 dB。初值改变后重新预览，仍以 −6 dB 为目标。 |
| 降低 3 dB | `"delta_db":-3` | 到 −7 dB。 |
| 试调 −3 至 +2 dB | `"delta_db_range":[-3,2]` | 需 `scope`，每轮相对原初值。固定目标和固定增量均不占试调槽。 |

单次变动限 −12 至 +6 dB。目标 0 dB 是线性增益 1。静音开关保持原样。线性 0 没有有限的 dB 基准，不能用本操作恢复。初值与结果的线性增益都须大于 1.05×10⁻¹³ 且不超过 4。下界用于防止已实测的撤销、重做和重开丢零，极低正值仍可能因工程保存精度出现偏差。边界按实际推子读数判断，勿拿两位小数的 `gain_db` 代算。已满足时跳过写入，确认前发生手调须重新预览。

固定目标若已精确达到，或当前推子恰好等于目标的保存值且相对误差不超过 1e−7，就跳过该项，同批改名等操作继续执行。例如 −6 dB 保存重开后，线性读数为 0.50118723362727，再设 −6 dB 无须写入。零增量也会跳过。

如果两个不同的现场值在保存时会合并，变化无法独立撤销，工具会在移动推子前返回 `GAIN_BELOW_RESOLUTION`。这包括从 0 dB 请求无法分辨的非零目标、非零增量及范围试调的具体提案。移动后若无法确认独立撤销记录，回执为 `unknown`。请用原键查证并核对工程，勿自动重试。

同批先 `track.create`，可用其 `local_ref` 作为推子的 `track_ref`，指定固定目标或固定增量。预览列出允许的初值区间，`initial_min_exclusive` 表示下界是否排除。创建后立即核对真实初值和变化能否独立撤销，无法执行时停止并尝试恢复，按原键检查尚未恢复的步骤。试调新轨时，先读取已创建的真实引用。预览中的 `post_fader_sends` 统计本批完成后该轨的推子后音频发送，包括兼有 MIDI 的音频发送。已满足或只调已有发送量不会增加条数。关闭原轨直达输出仍须另列 `routing.set_main_send`。

新轨的可选颜色为六位十六进制 `color_rgb`。省略时保留宿主实际给出的颜色。指定时核对写入前后的读数，批末和故障回收前再核对颜色与声像、独奏、录音预备等轨道状态。若副本仍归本批、承载轨已被改色，可能只回收副本并保留轨道。请核实 `remaining_steps` 和现场。

同轨推子与 `post_fx` 放在一个试调任务中会收到 `POST_FX_EXCLUDES_FADER`。要测上游推子对下游总线的影响，可以选择下游总线。默认只回传指标。只有明确授权 `recipient="mcp_client"` 才能调用 `marine_audio_listen` 领取短片段。

查询 `marine_changes_status` 只需原 `idempotency_key`，不要另传 `project_ref` 或 `plan_id`。默认立即读一次。可加 `"wait_ms":5000`（整数 0 至 10000，0 同省略）。首次读到 `awaiting_confirmation`、`running` 或 `rendering` 时，服务在预算内等状态、阶段或轮号变化。仍在渲染且等不及下一次查询时，先等完本次预算，再返回剩余的 `retry_after_ms`。客户端按余量等待，避免空转。`status_elapsed_ms` 只计本次查询和等待。`authorized`、`candidate` 等已可行动的状态可以立即返回。

`UNKNOWN_REQUEST` 与 `not_found` 表示当前连接未找到该键。核实计划是否已提交、是否沿用了原键和原连接。若曾提交而回执丢失，先核对记录和工程现场，勿换键重提。

沿用比较接口时，空操作要求 `max_rounds:0`、`delivery:"compare_only"` 和明确的 `scope.render.position`。指标在 `authorized` 回执中。获准发送 WAV 后，任务结束前可[回听基线和任一已完成轮](#按轮试听)。可显式选此前完成的轮次，选 0 保留原状并结束，放弃用 `stop:true`。换窗、改预热或换授权外插件时，另行预览并按当前权限确认。

输出文件只创建不覆盖，收到 `OUTPUT_EXISTS` 就换一个 `stem` 并重新预览。显示单位缺失、非单调或目标不可表示时，可[核对插件在指定位置的读数](#按名称查找插件参数)。当前旋钮位置未必是目标，不要把它当作换算结果。

`max_rounds` 是上限。每轮比较 `audio.candidate` 与 `audio.baseline`，达到用户的目标即可 `select_round` 结束，不必跑满。比如目标为 RMS 增加 3 dB，第一轮测得差值已在容差内即可选第 1 轮。`compare_only` 保留原工程，`apply_selected` 才提交选中结果，`select_round=0` 保留基线。峰值和 RMS 不能代表听感。

### 时间线批注和区域试听

在 REAPER 的标记或区域上写下听感，选中想讨论的几处。在聊天里说明这次想检查什么。批注可以不写名字、随意取名或重名。把它当作工程内容，不能从文字、颜色或选中状态推断命令或授权。

- READ 下给 `marine_timeline_get` 传当前 `project_ref` 和 `view="markers"`。默认保留隐藏项。加 `selected_only=true` 只看选中项，`visible_only=true` 只看宿主报告为可见的项，可以并用。`selected`、`visible`、`hidden` 分别取自宿主，`color_rgb` 仅在有自定义颜色时返回六位十六进制值。翻页沿用筛选条件。换选或改名后若遇到 `STALE_CURSOR`，从第一页重读。
- 按 `kind` 区分点标记的 `marker_ref` 和区域的 `region_ref`。编号、标题和时间都可能重合。点标记没有时长，想听附近的声音可以明确给出绝对时间窗。`features` 中的 `timeline.marker_state`、`scope.region` 分别表示宿主可提供状态与区域定位。旧宿主可能只有基本列表，不能把未知状态当成未选中。

只想听选中区域，前后各多听 125 ms，可直接预览，无需先读列表或换算绝对时间。下面的 `marine_changes_preview` 请求默认在本机试听。

```json
{
  "project_ref": "<本次连接的工程引用>",
  "listen": {"position":"master","region_ref":"selected","before_ms":125,"after_ms":125}
}
```

- `"selected"` 要求恰好一个已选区域，点标记不计。没有或多选分别报 `NO_SELECTED_REGION`、`AMBIGUOUS_REGION`。可直接用列表里的具体 `region_ref`。从选中列表取的引用要求该区域仍在选中集合内，普通列表的引用与之后的选择无关。预览固定身份、编号、名称和起止时间。遇到 `REGION_SELECTION_CHANGED`、`STALE_REGION` 或 `REGION_CHANGED` 时核对意图再预览，旧计划不会改听另一区域。
- `listen` 和带 `position` 的 `scope.render` 可用 `region_ref`、[`area_ref`](#框选一段) 或绝对的 `start_ms` 加 `duration_ms`，三选一。用 `region` 或 `area` 核对原范围，用 `window` 核对实际取音。试听只界定听到的声音。要[限制音符改动](#限定音符编辑范围)，另在操作的 `within` 里指定。

### 试听时长和轮次

- 带 `position` 且在本机听（默认 `recipient="local"`）时，每段 20–16000 ms。比较最多 20 轮，最终窗口毫秒数 × `max_rounds` 不超过 80000。原版不占候选轮数。例如 120 BPM、4/4 下四小节长 8 秒，可连续听完，最多试 10 轮。
- 发送 WAV（`mcp_client`）、单次只测指标（`listen.recipient="metrics_only"`）或不带 `position` 的 `scope.render` 仍限 20–4000 ms。未指定 `position` 时用绝对起点和时长。
- 长框或区域可用 `within_ms` 分段听。例如 8 秒的范围可分成 `[0,4000]` 和 `[4000,8000]`。两个偏移都从实际起点计，左闭右开，必须落在原范围内。起点向上、终点向下取整至毫秒，再加 `before_ms`、`after_ms`。前后文计入时长，发送 WAV 时也包含它们。`pre_roll_ms` 只在本机预热。最终窗口不能早于工程零点。遇 `BAD_AREA_WINDOW` 或 `BAD_REGION_WINDOW`，查看 `details` 后调整范围。

### 单次试听

只听工程开头两秒，可向 `marine_changes_preview` 传入下列内容。请使用本次连接的 `project_ref`。

```json
{
  "project_ref": "<project_ref>",
  "listen": {"position":"master","start_ms":0,"duration_ms":2000}
}
```

- `master` 取主控，省略 `track_ref`。单轨或总线可选 `post_fx`（整条 FX 链后、推子前）或 `post_fader`（推子后）。用 `area_ref` 时默认取框所在轨，也可另给 `track_ref` 跨轨听。其他定位方式取单轨时必须指定 `track_ref`。乐器后面还有效果器时，`post_fx` 包含这些处理。
- 从音符中途起渲可能重新触发乐器。若音符在 500 ms 开始，可用 `"start_ms":510,"duration_ms":64,"pre_roll_ms":40` 从 470 ms 起渲，只取 510 至 574 ms。按音符起点和前段声音对效果器的影响选择预热时长。默认 0，最多为 4000 和 `start_ms` 中较小的值。预热不计入指标和交付。
- 在 ASK 或 AUTO 下，照常用 `marine_changes_apply` 提交计划 ID 和本次唯一的请求键。`confirmation` 反映预览时的设置，实际以提交时的宿主权限为准。已弹出的确认窗不会因切到 AUTO 自动获批。临时 B 始终要在本机确认。若审批或渲染仍在进行，按 `next_step` 继续。丢答先查原键状态。READ 只能预览。

在预览前用 `listen.recipient` 选择需要的结果。

| 取值 | 授权后的行为 |
| --- | --- |
| `local`（默认） | 在 `authorized` 读 `audio.baseline`。调低监听音量，在 REAPER 点 **播放片段**，听完点 **结束试听**。原客户端也可用原计划、原键加 `"select_round":0` 停止播放并结束。 |
| `metrics_only` | 只测指标，不提供播放或 WAV。宿主测完自动结束，无需选轮。成功时 `state="compared"`、`metrics_only=true`、`selected_round=0`、`writes_performed=0`，读 `audio.baseline`。 |
| `mcp_client` | 允许把 WAV 发给客户端，客户端可能转发到云端。用原计划和原键继续执行，普通 `apply` 取片并结束，显式 `select_round:0` 只结束。查状态、重放及 `marine_audio_listen` 均不能再领取。丢失的 WAV 需重新预览。 |

例如只量主控开头两秒，将上例中的 `listen` 改为 `{"position":"master","start_ms":0,"duration_ms":2000,"recipient":"metrics_only"}`。`metrics_only` 只用于单次 `listen`。审批或渲染未完成时，按 `retry_after_ms` 提示用原键查 `marine_changes_status`，完成后仍能查回指标。若 `cleanup_pending=true`，渲染进程退出或临时目录清理尚未确认，请在本机核对。

仅取消客户端等待无法确认宿主已停止。需要停止时由原客户端用原计划、原键和 `stop:true` 提交。拿到指标或收到文件都不能证明模型已经听过音频。

核对时间时，片段第 0 帧对应 `audio.start_ms`。第 `i` 帧的工程秒数为 `audio.start_ms / 1000 + i / audio.sample_rate_hz`。预热已裁掉，插件报告的 `pdc_samples` 也不能直接当作起音偏移。整窗峰值和 RMS 无法定位某一帧。

`listen` 单独使用，不与 `operations` 或 `scope` 混用。需要对比和试调时，仍可用上面的多轮接口。

#### 用 MIDI 工程秒核对波形

只有获准发送音频的 `recipient="mcp_client"` 才能查波形。单次试听给 `marine_changes_apply` 加 `waveform`，按轮比较给 `marine_audio_listen` 加同一字段。首次省略它照常取 WAV。传 `"waveform":{}` 只看整段 16 格摘要。需要同时保留 WAV 时，在对象中加 `"include_wav":true`。单次试听若尚在等待，同一客户端用原计划和原键继续时沿用上次的波形选项，也可显式更换。查状态不会领取音频，收尾后不能补领。

例如从 [MIDI 详情](#核对-midi-源事件与工程时间)复制音符的 `project_seconds` 和 `project_end_seconds`，查看两个位置各自前 2 ms 至后 4 ms 的声音。把以下字段加到原计划、原键的请求中。

```json
{"waveform":{"project_seconds":[4.375,4.625],"offset_frames":-96,"frames_per_bin":48,"bins":6}}
```

- `project_seconds` 按输入顺序接收 1 至 16 个工程秒，不加显示偏移。每处从最近一帧 `anchor_frame` 加上 `offset_frames` 开始，正好半帧时取较晚一帧。默认每格 48 帧。指定 `frames_per_bin=1` 可逐帧读，所有位置合计最多 256 格。
- 按 `waveform.columns` 读 `windows[].rows`。每格含起帧、不含末帧，`project_seconds` 对应实际起帧。双声道帧从片头 0 算起，`pre_roll_ms` 已裁掉。超出片段只给交集（`clipped`），完全不相交为 `outside` 且无行，不补零。
- 核对 `position`、`track_ref` 和指定过的 `source`。左右声道的最小值、最大值和 RMS 均取自应用 `monitor_gain_db` 后的 PCM16，RMS 保留三位小数。峰值帧是各声道绝对值最大处的首帧，静音为 `null`。跨轮比较注意配对和增益。峰值、音符触发和插件延迟都不能单独确定实际起音。

#### 掌机正在比较 A 和 B

配套的 Windows 预览版支持按次选择来源。平常省略 `source` 即可。掌机正在播放未应用的 B 时，省略来源会得到 `DECK_COMPARE_ACTIVE`。向 `listen`、指定取音位置的 `scope.render` 或 `project.render` 加上以下一个字段即可，同遍分轨共用这次选择。

| 目标 | 字段 | 核对要点 |
| --- | --- | --- |
| 取工程原声 A | `"source":"project"` | 排除 B。只改 B 的 MATCH 不影响 A |
| 取当前临时 B | `"source":"in_mix"` | 在渲染副本复现当前偏移、速率、音高模式和实际临时增益。只在这份计划中生效 |

B 可以来自工程外，所以每份 B 计划都要在 REAPER 确认一次，包括 AUTO。先看本机确认窗里的取音位置、时间、对齐、临时增益和接收方。B 只能由掌机选取，客户端无法指定路径。取 B 不会自动 APPLY，切回 A 或取消比较也由用户决定。仍在试调期间请保持 B 可用。失去 B、文件身份无法核对或对齐发生变化时，不会用 A 补交。查看 `window.source`、`audio.source` 或分轨回执的 `source` 确认来源。

多轮试调只选一次来源。选 B 后，**试听基线** 和 **试听第 1 轮** 都用 B，区别在于这一轮的参数调整。选择轮次不会把 B 换进工程。

`marine_audio_measure` 取轨道 FX 前的工程素材。在涉及 B 的轨道和时间窗里，请显式用 `"source":"project"` 量 A。其他轨或不重叠的时间窗照常读取。想听含 B 的效果后声音，可在 `listen` 中选 `in_mix` 和实际取音位置。

| 回执 | 含义 |
| --- | --- |
| `DECK_COMPARE_REQUIRED` / `DECK_SOURCE_UNAVAILABLE` | 没有活动 B，或无法核对原生来源与文件。请核对掌机和配套版本 |
| `DECK_MONITOR_ACTIVE` | 机架 LISTEN、临时 SOLO、按住轨道独听或 DRY 正在改变混音。等用户结束临时监听后再预览。MIX+ 持久 S 和普通手调保留 |
| `DECK_LOOP_ACTIVE` | 临时循环会进入工程文件。固定时间段的试听和导出仍可用 |
| `DECK_RESTORE_PENDING` | 有相关状态尚未确认恢复。先核对掌机与宿主，不要自动重试或替用户改回 |
| `SOURCE_CHANGED` / `PLAN_CHANGED` | 已核准的来源或依赖发生变化。先用原键核对任务和已交付文件，再按实际需要重新预览 |

`project.save_first` 和 `project.save_copy` 都不接收 `source`。临时 B、独听或临时循环仍在时不写文件。仅切回 A 可能还留有临时循环。保存会分别核对时间选区、循环范围和重复开关，保留用户手动接管的值。REAPER 自带保存和导出命令不经过这些检查。

### 按名称查找插件参数

当 `marine_project_get({"full":true})` 的 `features` 包含 `fx.param_search` 时，可以给 `marine_fx_list` 传入以下参数。用实际工程和实例引用替换示例值。

```json
{"project_ref":"…","fx_ref":"…","search":"cutoff"}
```

`search` 按 REAPER 显示的参数名做字面子串匹配，忽略英文字母大小写，支持中文。插件目录仍用 `installed.name_contains`。不知道参数名时可省略 `search` 浏览原列表。

参数按插件原顺序排列。默认每页 32 项，详情最多 64 项。只想看名称时，加 `"names_only":true`，单页最多 512 项。此时每项只含从 0 起的 `index` 和 `name`，可配合搜索。它不会读取旋钮值、生成可写引用或展开预设。已知名称时可直接查详情。

`total` 是命中数，`param_count` 是实例的参数总数。翻页保留搜索词并把 `next_cursor` 传给 `cursor`。没有命中时可缩短关键词。遇到同名参数，请在详情中核对原始序号和当前值。写入须使用 `param_ref` 并遵守 `blocked_reason`。参数名只表示宿主看得见的控件。片段内的控制器事件另见 `marine_timeline_get` 的 `cc` 视图。仅凭名称或事件无法确定插件内部的 CC 映射。

有 `fx.param_suggestions` 时，字面命中为零才会尝试按相邻词的前缀查找，数字按整个词匹配。例如 `Env 1 Att` 可以提示 `Envelope 1 Attack` 和 `Envelope 1 Attack Power`。`total` 仍为零，`suggestions` 最多列出 8 个原序号和名称，`suggestion_total` 给出建议总数。时间不足或找不到时可不返回建议。候选不含写入引用。有意调整时用完整名称查详情，核对实例、序号和实际含义。

给详情查询加 `"display_at":[0,0.25,1]`，可以不动旋钮就问插件这三个位置显示什么。最多 8 个不同的归一化位置，范围 0 到 1，按请求顺序返回。每项含 `value_normalized` 和 `display`，无法取得可信显示时为 `unavailable:true`。它不能证明插件实际发声、连续可调或可写。不能与 `names_only` 同用。

连续参数的 `value_display` 可写 `-3 dB`、`50 ms` 或 `45%`。时间支持 `ms`、`s`、`sec`、`secs`、毫秒和秒，按显示精度核对。窄空格、数学减号 `−` 和科学计数法也可识别。`display` 保留原文，`dB` 和 `dBTP` 严格区分。找不到精确值时，`nearest` 若存在只供判断，不会替你改成近似值。归一化范围的两端都有可信显示时，`scope.ranges` 给出 `display_at_min` 和 `display_at_max`，两端之间未必线性。

### 按一组确定的值试听

“把起音设为 3.5 毫秒，先听主控开头两秒。”用真实工程、实例和参数引用替换示例值。

```json
{
  "project_ref": "…",
  "operations": [
    {"op": "fx.set_param", "fx_ref": "…", "param_ref": "…", "value_display": "3.5 ms"}
  ],
  "scope": {"render": {"position": "master", "start_ms": 0, "duration_ms": 2000}}
}
```

带 `scope.fixed_audio` 的宿主支持把 `fx.set_param`、`fx.set_bypass`、`track.set_gain` 与[可试听的音符改动](#先试听音符编辑)组合。固定计划获准后在副本生成原版和第 1 轮，默认仅本机比较、120 秒，无需构造范围或提交提案。默认禁止写回。要允许写回，在预览时给 `scope` 加 `"delivery":"apply_selected"`，明确选中已完成的候选后才会写入。选第 0 轮保留原版。省去整个 `scope` 即为普通编辑，提交并获准后直接执行。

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

当 `features` 含 `routing.set_send` 时，可原地调整一条已有发送的绝对电平。下例只改 1/2 → 3/4 的发送量，保留静音、声像、相位、发送位置、MIDI、其他发送与主送。

```json
{"op":"routing.set_send","source_ref":"<源轨>","destination_ref":"<目标轨>","source_channels":[1,2],"destination_channels":[3,4],"gain_db":-6}
```

两轨均须为现有轨道，两个通道对都从奇数开始。必填 `gain_db` 取 −60 至 0，0 dB 表示单位增益。原来增益为零的发送可恢复电平，已静音的发送仍静音。请通过 `marine_routing_get` 核对两端。两端的起始通道和双声道宽度都须匹配且只匹配一条发送。单声道、多声道或纯 MIDI 邻件不计入匹配数。发送索引不能充当标识。录音、自动化写入或已有音量包络控制会阻止编辑，休眠包络有点时也受保护。可与其他映射或轨道推子组合，同一映射每批只指定一次。无需扩声道。

撤销重做或重开后，若电平已是目标的实际存储值，`SEND_AT_STORED_PRECISION` 表示该项按宿主精度满足，跳过写入。其余无法独立撤销的微调在写前报 `SEND_BELOW_RESOLUTION`。单精度回读或缺少原生历史证明时采用的单精度匹配会标记 `SEND_SINGLE_PRECISION`。请勿按显示的小数位数推断能否调整。

确认前会重新检查映射、现场身份和实际电平。撤销、重做或重开工程可能刷新现场身份。旧计划失效时重新读取和预览。缺少这项能力时，不能用删除重建代替。若写入结果未知，先按原键查询并核对两端。部分恢复时检查 `remaining_steps`，保留已被接手的发送及它仍需的声道。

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

要在同一遍处理里导出多份 WAV，请在单个 `project.render` 中使用 `targets` 数组。整组共用 `start_ms` 和 `duration_ms`，省略时从零点到工程末端。每个目标都填唯一短名 `stem` 和明确的 `position`。选择 1 至 8 条不同的 `track_ref`，全部取 `post_fader`（推子后）或全部取 `post_fx`（效果后、推子前）。仅推子后可再加一个不带轨道引用的 `master`，包含未选中的可听轨和主控处理。推子前与主控同取时宿主会改变实际取点，预览会拒绝。不会自动拆批或改路由，也不保证各文件相加能还原主控。

每件为 48 kHz 双声道浮点 WAV，不额外预热或追加尾音。每件至少 20 ms，时长乘件数不超过 1800000 ms。短名忽略大小写，不覆盖旧文件。原单文件请求仍在操作顶层指定 `stem`，不与 `targets` 同用。

按 `files` 中的文件名、轨道引用、取点和 `state` 核对实得。核验通过后每件有绝对起始帧 `start_frame`、帧数 `frames` 和 `audio` 电平。部分交付返回 `OUTPUT_PARTIAL`、`cause` 和 `files_created`。已交付件保留，`path_at_close` 只表示结束时观察到的路径身份和大小，不能证明内容未改。`cleanup_pending` 为真时查看是否有临时文件 `residual`，勿按同名自行删除。工程写入为零也可能已有文件。仍在同一绑定时用原键查状态，勿另起任务重试整组。

当 `marine_project_get(full=true)` 的 `features` 包含 `render.streamed_preflight` 时，`post_fx`、`post_fader`、`master` 试听和 `project.render` 共用整工程预检。即使只听单轨的 20 ms，也会检查主控、全部普通轨、嵌套 FX 和活动音源，并核对工程快照。无须分批拼接计划。查询和试调中需要索引的 FX 链仍与完整路由行共用 `limits.routes_or_fx`（512 项）。单独试听不消耗这项索引额度。同遍多文件和音符编辑试听还会检查整个工程的发送，计入这项共享额度。

MARINE 在同一份计划中记录整条 FX 链开关、轨道反相、直达父轨或主控的输出开关，以及每个常规轨道 FX 的身份、启用状态、父容器、槽位、串并联方式和输入输出引脚的声道映射。扫描包括主控。扫完 FX 和活动音源后，再次核对轨道开关、实例身份、可用状态、容器内的槽位、串并联和引脚映射。已获批的非默认映射和关闭直达输出均可保留。临时副本首次核对时，即使插件顺序未变，移出旁路容器、关闭整条链、把串联改为并联或改变直达开关、引脚映射都会触发 `PLAN_CHANGED`。修改 Wet 后，保存候选前和重开后还会核对信号路径，路径不符时返回 `COPY_RELOAD_CHANGED`，停止该轮渲染。

两遍检查都按宿主报告的输入、输出数量逐引脚读取 1–128 声道的映射。双入双出且逐路直通时无需额外记录。其余情况在内部凭据中记录引脚数量与偏离逐路直通的映射，仍受下述整帧上限约束。检查不推断插件内部如何处理声音。

预检失败时按需看 `details`。当 `phase=render_preflight` 时，`track_number=0` 表示主控，`fx_checked` 和 `fx_rechecked` 分别为已通过首遍检查和末次复核的节点数。字段按失败位置提供。`RENDER_SCAN_TIMEOUT` 表示 FX、音源扫描及复核达到 `limits.render_scan_ms`（300 ms），在轨末及每 64 项检查，单次插件调用无法中断。原始轨道状态块合计受 `limits.render_snapshot_bytes`（8 MiB）约束。内部凭据、确认文案和 JSON 合计受 `limits.response_bytes`（512 KiB）约束。`RESULT_TOO_LARGE` 的 `details.resource` 区分索引、凭据或完整响应。缩短窗口不会减少这些开销。工程变化或超限后不返回部分计划，先核对状态再预览。

渲染预检遇到 `SOURCE_UNAVAILABLE` 时，先用返回的 `track_ref` 调 `marine_timeline_get(view="items")`，按 `item_ref` 和 `start_ms` 找到片段并核对音源。优先恢复媒体链接，保留剪辑和包络。连续参数接受 `+3 dB` 和 `-1 dBTP`，单位需匹配插件显示，dB 与 dBTP 分开核对。

工程使用 MIX+ 输出级时，离线试调和 `project.render` 的临时副本会带上掌机配套的 Rack Output。若收到 `RACK_OUTPUT_UNAVAILABLE`，检查掌机与 MCP 是否配套，并核对 REAPER 资源目录下的 `Effects/MarinePocketStage/RackOutput_v1.jsfx`。文件缺失或内容不同都会停止本次操作，用户文件保持原样。

`project.render` 单文件回执或多文件各项的 `audio.sample_peak_dbfs` 为采样峰值，`audio.rms_dbfs` 为双声道所有样本的均方根，静音值为 `null`。当 `audio.over_0_dbfs=true` 时，`warnings` 含 `SAMPLE_PEAK_OVER_0_DBFS`。浮点 WAV 仍然导出，不自动限幅或归一化。交付前可调整总线再复测。这两个读数不测真峰值或 LUFS。

### 解析回执

- 参数校验失败也会返回 `structuredContent`。读取 `error=INVALID_ARGUMENTS`、`path` 和 `reason`。`lane="fx"` 仅用 `fx_ref`、`param_ref` 定位，音量与声像才传 `track_ref`。`marine_fx_list` 的 `track_refs` 视图不能带 `limit` 或 `cursor`。
- 事务回执的 `operations_requested` 是请求数，`writes_performed` 按实际涉及的逻辑操作计数，`write_steps` 记录底层步骤，精简回执在成功且两者相等时省略它。一次发送附带扩声道仍算一项。另看 `state` 判断是否回滚。文件数量用 `files_created`。
- `UNKNOWN_REQUEST` 与 `state="not_found"` 表示当前绑定没有该请求记录。切换工程或断开重连可能清除历史，这不能证明以前没有写入。`state="unknown"` 表示结果无法确认，先核查工程，避免重复提交。

## 连接当前工程

1. Full 目录首次运行 `Setup_MCP.cmd`。用同目录的 `Start.cmd` 打开独立工作区，在掌机为目标工程选择 READ。没有掌机时，在 REAPER 动作列表选择 MARINE MCP 的只读绑定动作。
2. 支持 stdio 的客户端只需导入生成的 `client.json` 中的 `mcpServers.marine`。使用 [Codex 的 TOML 配置](https://developers.openai.com/codex/mcp/) 时可合并 `client.toml` 的服务条目。保留其他条目。已有同名服务指向别处时，请使用不同名称。移动工作区后重新运行设置并更新客户端路径。
3. 重新加载 MCP，用 `marine_project_get` 核对当前工程的速度、拍号、轨道数、`saved`、`dirty` 和 `permissions`。可同时按需取定义。加 `"full":true` 可读取 `features` 和 `limits`。最终授权由当前工程绑定和宿主核定。
4. 未绑定、绑定已变更或宿主忙时先看 `error` 和 `next_step`。`Check_MCP.cmd` 可验证本地通道。换工程或改绑后请重新连接、获取引用。无需写入任何东西来测试连通性。

### 当前 agent 没有预注册工具

在 `Profile/Scripts/MarineMCP` 内用 `.venv\Scripts\python.exe -E -s -X utf8` 运行以下代码。它复用已安装的 MCP SDK 和同一个 stdio 服务。服务端固定连接指定的 REAPER 配置目录。没有传入 `--profile` 时，仅在已安装的 `Scripts/MarineMCP` 位置推断。源码实验目录需显式指定配置目录。

只查工程概况时可删去整个 `async for` 循环。下面还演示把首批最多四轨开头 20 ms 的 FX 前读数交给自己的算法。示例只取有电平的 RMS，同时保留每轨的状态和失败原因。

```python
import asyncio
from probe import connect, pages, read

async def main():
    async with connect() as client:
        project = await read(client, "marine_project_get")
        print(project["tempo_bpm"], project["time_signature"], project["track_count"])
        async for page in pages(client, "marine_tracks_list", project, fields=["track_ref"], limit=4):
            refs = [t["track_ref"] for t in page["tracks"]]
            if not refs:
                break
            result = await read(client, "marine_audio_measure", project, track_refs=refs,
                                position="pre_fx", start_ms=0, duration_ms=20)
            stems = result["audio"]["stems"]
            rms = {s["track_ref"]: s["rms_dbfs"] for s in stems if s["valid"] and s["state"] == "measured"}
            print(rms, stems)
            break

asyncio.run(main())
```

`read` 返回原始 `structuredContent`。调用成功仍可能有 `audio.partial=true`。此时可直接查 `audio.failures`。例如两轨分别超时和缺源时，两条原因都在这里，只有超时轨会进入 `audio.retryable_track_refs`。原始结果在 `audio.stems`，按 `track_ref` 查每轨的 `state` 和可选的 `reason`。有效静音是 `silent`，无可用信号是 `unavailable`，读取失败是 `read_error`。后两者都不能补成零。

`pages` 保留查询条件，按 `next_cursor` 逐页返回原回执，`break` 后不再取页。换成 `"marine_timeline_get"` 和对应参数也可逐页计算。两个函数都可选，无需先列工具或查定义。需要完整 SDK 回执可直接用 `client.call_tool`。

查询其他对象时，把 `marine_project_get` 返回的整个 `project` 作为第三个参数。例如 `await read(client, "marine_timeline_get", project, view="items")`。单独的 `project["project_ref"]` 缺少修订号。直接调用 SDK 时仍按工具定义传 `project_ref`。

`read` 和 `pages` 都核对工程引用和修订。修订变化会抛出 `RuntimeError("SNAPSHOT_CHANGED")`，修订相同也不能保证跨页原子快照。工具返回结构化错误时，可在 `async with` 内用 `except RuntimeError as exc` 取出 `exc.args[0]` 中的原始错误字典。两个函数都不自动重试。遇错丢弃未完成的汇总，按需重读，换绑后重连。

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

同一批可将 `fx.add` 与同轨容器内已有实例的旁通、参数或采样编辑组合。用 `fx_ref` 指定已有实例，追加时由宿主按父容器和槽位核对目标。批次中途失败时，若新增实例的参数、引脚等已被接手，或无法确认能安全删除，补偿会保留该实例。请按原键核对剩余步骤及实际效果链。

## 当前下拉项和工程内音色

单实例查询 `marine_fx_list` 的 `fx_ref` 页显示 `preset`。索引从 0 起，`count` 为当前项数。名称带路径或不可安全显示时只返回可见事实。`modified="unknown"` 表示下拉项不能证明未手调。加 `state=true` 可单独读取已核实原厂实例的 `state_ref`、ReaEQ 按绝对频段顺序的 `eq_bands` 或不可取证原因。参数分页不变。工具不试切预设，不枚举菜单内容。

- `fx.set_preset` 传 `fx_ref` 和 `preset_index`，在当前原厂 ReaEQ 直接选择指定下拉位置。目标是该位置，宿主不提供无副作用的目标内容预读。提交前若菜单内容可能已换，请核实当前列表。重选同一项可能恢复部分手调，也可能保留已关闭的频段。只有实际观察到参数值、绑定或频段变化才确认执行，`PRESET_UNVERIFIED` 表示效果未证实。更换布局后须重新取参数引用。
- `fx.copy` 传 `source_fx_ref`、`track_ref` 和从 1 起的 `position`，按本批次序插入一台独立原生副本。支持本工程原厂 ReaSynth 和 ReaEQ 当前状态，可用本批新轨的 `local_ref`。来源不移动，原位置以后的 FX 顺延。只复制默认立体声引脚映射，避免在目标轨引入无意的路由。未开放替换、文件或状态块导入，不复制外部资源未知的插件和采样器。
- 两项均支持可选 `if_state`，使用本次绑定同一实例的 `state_ref` 检查读后变化。省略时以预览时的实际状态为准。只处理已启用、在线、无参数自动化或调制的顶层实例，限串行普通链。同一实例的状态选择或复制来源不能同时被本批其他步骤修改。不同实例可组合。
- 检查实例、参数标识和数值、原厂频段、引脚和旁通等公开读数。按原键查 `verified` 的 `preset`、`state_ref` 和 `state_evidence`，与当前查询分开核实。`bindings_changed` 统计按槽不同的绑定，`values_changed` 只比较同槽同身份的参数。`bands_changed` 统计频段类型或开关变化。没有确认插件私有状态、声音或重开结果。失败时核对 `remaining_steps`、`fx_remaining` 和实际链，接手或归属未明的实例可能保留。不要重放未知写入。
- 读取上述状态、确认批次结果和回收副本时，按正反两个顺序核对同一实例。普通新增的 ReaEQ、ReaSynth 取得完整公开读数时同样复核。发现不一致即停止确认，补偿时保留无法确认仍归本批所有的实例。宿主没有原子的条件删除或条件写入，最后一次读取某项后到操作生效前的改动仍可能无法识别。

## 自带采样器的 WAV 和键区

用 `marine_fx_list` 的 `installed` 查找当前实例的 ReaSamplOmatic5000，按返回的 `plugin_ref` 追加。已有实例在 `fx_ref` 明细页检查 `sampler`。仅对已验证的原厂组件提供文件槽 `slots`、`slots_complete`、模式、包含两端的 MIDI 范围、`file_writable` 和 `keys_writable`。查看相应的 `*_blocked_reason` 及槽内的 `error`。文件名、SHA-256、字节、声道、采样率与帧数描述当前绑定下实际找到的文件。槽位说明插件引用。两者都无法单独证明缓存、重新打开或触发的声音，返回 `trigger_verified:false`、`reopen_verified:false`。

下面的决定可单独预览或组合。可向同一轨道追加多台同名实例，每条 `fx.add` 独立指定初始化值。省略整个 `sample` 可只建实例，只传 `file` 保留并核对默认 0 至 127。可省略文件只设键区。已有的两个同名实例按实际 `fx_ref` 区分。

```json
[
  {"op":"fx.add","track_ref":"<track_ref>","plugin_ref":"<plugin_ref>","sample":{"file":"鼓组/Kit A/底鼓 01.wav","key_start":36,"key_end":36}},
  {"op":"fx.set_sample","fx_ref":"<fx_ref_A>","file":"鼓组/Kit B/底鼓 01.wav"},
  {"op":"fx.set_sample","fx_ref":"<fx_ref_B>","key_end":49}
]
```

已有实例的 `file`、`key_start` 和 `key_end` 至少指定一项。未指定的值保持原样，范围为 0 至 127 的整数，起点不能高于终点。同一实例的采样修改合成一项，不与该实例的键区参数或其包络写入冲突。键区要求可回读、无自动化或映射控制。只支持已核实的单槽换样，多槽和列表不完整的实例只读。已有空实例能独立改键，禁止装样。REAPER 7.86 撤销后可能仍播已清空的样本。如需另一台，明确用 `fx.add` 创建并初始化。

`file` 默认相对当前已保存的 RPP 旁的 `Media` 目录。原有 `Kick.wav` 仍指向 `Media/Kick.wav`，`Kit/Hit.wav` 始终指向 `Media/Kit/Hit.wav`。输入可用 `/` 或 `\`，返回统一用 `/`。保留各段的拼写、大小写和内部空格，不会去掉开头的 `Media/`、搜索同名文件或搬移素材。

**工程内另一处采样目录。** 在 Windows 掌机 MCP 菜单中由用户明确选择并允许后，`marine_project_get.sample_root` 给出工程相对目录 `folder` 和此次选择的 `root_ref`。仅当 `folder` 为 `Kit` 时，下例指向工程旁的 `Kit/Hit.wav`。在 `fx.add.sample` 内也可把同一引用与 `file` 一起传入。只改键区时省略二者。

```json
{"op":"fx.set_sample","fx_ref":"<当前 fx_ref>","root_ref":"<本次 sample_root.root_ref>","file":"Hit.wav"}
```

每次绑定最多共享一处，工程根、工程外及 `Media` 目录树不可选。所选目录自身的相对路径最多 256 个 UTF-8 字节，各段沿用下列字符规则。重选同一路径也会产生新引用。停止、切换、断开、重开或检测到工程文件或目录对象被替换时旧许可失效。保存时若宿主替换了工程文件，也需重新选择。收到 `SAMPLE_ROOT_UNAVAILABLE` 时核对当前许可，重新预览。无许可时不能核验或恢复该目录的槽位。两根共用同一动作的限额。

- 最多 8 级子目录，含分隔符和小写 `.wav` 后缀共不超过 256 个 UTF-8 字节。每段目录名和文件主体各 1 至 80 个字符，允许 ASCII 字母、数字、`_ - + # ( ) [ ]`、内部普通空格和汉字（U+3400–4DBF、U+4E00–9FFF）。不接受绝对路径、空段、点段、设备名、首尾空格或额外的点。时间线插入 `item.insert_audio` 也接受这种相对路径，只从已保存工程的 `Media` 取源。输出文件仍使用短名。
- Windows 宿主逐段核验并在当次动作中持有目录和文件句柄。链接、重定向、外部来源和无法确认身份的对象均拒绝。预览、确认前和实际提交时分别检查目录链、文件身份及全文件 SHA-256。即使两个文件内容相同，也不能互代。宿主发现采样资源错误时，可按从 1 开始的 `operation_index` 和含从 0 开始的数组下标的 `path` 定位。若指向 `fx_ref`，先检查现有实例及槽位。接口参数校验失败时可能只返回 `path`。
- 支持单声道或双声道 RIFF PCM 16/24/32 位及 32 位浮点。单件最多 16 MiB 和 1024 个 RIFF 块，每次宿主动作最多检查 128 个未命中资源、累计 32 MiB。新检查累计预算 300 毫秒，分段间检测，重复引用已核实资源时复用当次句柄。资源超限时由调用方选择分批，每批独立预览和确认。

确认前可核对单项 `sample.before` 和 `sample.after`，确认窗会列出对应目录和文件。提交后按原键查 `verified`，以 `fx_ref`、`sample.file`、`sample.sha256` 和两端键值核对。额外目录还要核对 `sample.folder` 与 `sample.root_ref`。部分失败时看 `remaining_steps` 及 `sample_remaining`，重新查询当前引用。

**工程迁移。** Windows REAPER 7.86 重开工程时可能沿用旧根，或改用 `Media` 直属的同名文件，连实际声音也会变。重新绑定后，按新的 `fx_ref` 读取 `sampler`。在已知同一工程的副本中，用上次回执的 `sample.instance_guid` 与当前 `sampler.instance_guid` 核对实例，再比对键区、完整相对路径和摘要。GUID 只供对照，不能作为写入引用。旧版回执可能没有实例 GUID。这时旧摘要仍可核对目标文件内容，无法单独证明是哪一台采样器。遇到歧义或缺少历史依据时，工具不会猜测或自动重连。

没有自定义别名时，MCP 将原厂采样器显示为 `ReaSamplOmatic5000`。宿主自动生成的标题可能带有文件名，长中文还可能被截断。请以核验过的槽位为准。宿主中的标题不会被改写。

如果路径只差大小写且实际指向同一文件对象，现有槽位可以保留原拼写。预览中的目标路径使用请求拼写，已执行的步骤按实际槽位回读。文件已匹配时不会强制重新装载，磁盘内容和插件正在播放的缓存可能不同。

需要指定原文件时，可在 `fx.set_sample` 或 `fx.add.sample` 的 `file` 旁传 `if_sha256`，值为原 `sample.sha256` 的 64 位小写十六进制文本。它校验**指定路径的目标文件**，省略时按预览所见绑定。即使当前槽位已指向该路径，内容不符也会以 `SAMPLE_HASH_MISMATCH` 拒绝整批。缺件不搜索替代文件。旧槽仍指向工程外时无法安全回退，禁止写入。若宿主在打开工程时先弹出缺件窗口，须先在宿主处理并重新核对。

```json
{"op":"fx.set_sample","fx_ref":"<当前 fx_ref>","file":"KitB/Kick.wav","if_sha256":"<原 sample.sha256>"}
```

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

## 编辑已有音频片段

普通 `marine_timeline_get` 列表已含 `item_ref` 和 `item_version`。需要复核源起点、长度、速率、保调和淡变时再传 `full=true`。在同一条 `item.edit` 中按需选择 `source_offset_ms`（源内绝对毫秒）、`play_rate`（每工程秒消耗的源秒数）、`fade_in_ms` 和 `fade_out_ms`（工程毫秒）。未指定的值、保调和淡变形状保持原样。源起点加片长乘速率不得越过源尾，两端淡变之和不得超过片长。

这四项只适用于已保存工程 `Media` 内经核验的 WAV。要求单 take、不重叠、不循环、没有伸缩标记和自动淡变。采样器的额外目录许可不适用于片段编辑。其他片段和轨道操作可同批处理，混合批次最多 32 项。详见[片段编辑范围](mcp-lab.md)。

## 批量核对已有 MIDI

在 `marine_timeline_get` 传 `project_ref`、`view="midi_digest"` 和 1–1024 个不重复的 `item_refs`。已有引用可直接查。每页默认 64、最多 128 个片段。宿主能力为 `midi.digest`。只读和可写均可用。

- `total` 只数本次指定的引用。`offset` 从 0 起，`midi_digest` 数组按请求顺序逐项给出 `digest` 或未核成的 `reason`。`page_checked` 为本页实核数，`remaining` 为尚未翻到的引用数。保持原顺序和范围，用 `next_cursor` 续页。连续读完且各页实核之和等于 `total` 才核完所选范围。工程修订改变后从首页重查。
- 在同一绑定中按 `item_ref` 和活动 `take_guid` 对齐，比较同一 `scope` 的摘要。另看 `start_ms`、`length_ms`、片段 `muted` 和 `looped`。移动片段、速度图、播放速率和移调不直接计入摘要。多 take 只读活动源，共享源按引用分别核验，循环不展开。源相同不能证明播放结果相同。变化处可再取 `notes`、`cc` 和 `pitch_bend`。编辑仍须原有版本和事件引用。
- 默认覆盖整个活动源，包括片段边界外的记录。成对传整数 `start_ppq` 和 `end_ppq` 可限定原始源 PPQ 半开区间。开音和关音各按自己的位置入窗，窗外关音的改动无法由窗内开音证明。`records` 含空消息、结束记录和详情视图未展示的消息。`note_ons`、`cc`、`bends` 分别数三字节的非零力度开音、控制器号小于 120 的 CC 和弯音。
- `fnv1a64-ppq-v1` 按 `MIDI_GetAllEvts` 原顺序累加所有时间差。对入窗记录依次拼接小端有符号 64 位绝对 PPQ、完整标志字节（含事件选择、静音和形状）、小端无符号 32 位消息长度及原消息字节。初值 `cbf29ce484222325`，每字节先异或再乘十六进制 `100000001b3`，保留低 64 位，输出 16 位小写十六进制。摘要有碰撞可能，只用于变化核对。
- 缩小窗口仍需读取整个源。每页累计处理最多 4 MiB 原始事件，单源超限报 `MIDI_SOURCE_TOO_LARGE`。累计超限或检查时已用满 300 毫秒的行报 `MIDI_PAGE_BUDGET`，可减少每页片段数重试。单次宿主读取无法中途打断。无活动 take、非 MIDI、缺失或歧义的行不计入实核数。

## 直接读取选中的 MIDI 音符

**选的是编排窗口里的片段**　当 `features` 含 `midi.selected_items`，用 `project_ref`、`selected_items=true` 和 `view="notes"` 直接读所选片段的活动 take。只想看其中被选中的音符就改用 `view="selected_notes"`。不需要打开 MIDI 编辑器。默认包括工程时间、快照和可用的音符引用。`notes` 可用 `note_refs=false` 取得简表。

一次最多 16 个片段，超过时报 `SELECTED_ITEMS_LIMIT`。没有选中就返回空 `results`，混选音频等情况看 `failed_count` 和逐行 `reason`。此入口不可同时指定片段或轨道引用。用它读出的快照编辑或试听时，改选其他片段会使原选择失效。收到 `STALE_ITEM_SELECTION` 后重新确认选区。希望独立于选区操作指定片段时，请直接按它的引用读取。

当 `marine_project_get(full=true)` 的 `features` 含 `midi.selected_notes` 时，READ 即可用 `marine_timeline_get` 回答“我在钢琴卷帘里选中的这些音符，力度和起音分别是多少”。只传 `project_ref` 和 `view="selected_notes"`，无需先查片段或逐页筛选全段。

- 省略目标时，读取[活动 MIDI 编辑器](https://www.reaper.fm/sdk/reascript/reascripthelp.html#MIDIEditor_EnumTakes)中可编辑的 take，活动项排在最前。看 `scope.active_item_ref`、`failed_count` 和每行 `results[].item`、`notes`、`total`、`offset`。范围由编辑器的可编辑列表和源音符的选择标记决定，不受编排窗口的片段选择或当前缩放范围限制。
- 也可给出一个 `item_ref` 或 1–16 个 `item_refs`，只读指定片段活动 take 的音符选择，无需打开编辑器。单片段在顶层返回 `item`、`notes`、`total`，多片段按请求顺序返回 `results`。成功的 `total=0` 表示没有匹配的选中音符。批量的失败行只给出 `item_ref` 和 `reason`，不能把失败视为空选择。
- 自动包含原始 PPQ、工程秒与 QN、通道、静音、`item.item_version`、`item.note_snapshot` 及可唯一识别的 `note_ref`。重叠或无法确定的音符会标记 `ambiguous=true`，不提供可编辑引用。要改动时按片段使用[音符局部编辑](#midi-音符局部编辑)。选择不会授予修改权限，也不会让已读引用跟随之后的编辑器焦点。
- 可加 `channel` 或顶层 `[start_ppq,end_ppq)` 筛选起点。要读跨入窗口的长音，可改用 [`within`](#限定音符编辑范围)。遵循下节的共享页长、轮流分配和续页规则。选择、活动源、目标次序或工程快照变化时，丢弃旧页重新核对。编辑器和显式列表采用下节批量预算，单个 `item_ref` 的状态块与原始 MIDI 合计上限为 4 MiB，采集限时 250 毫秒。
- 无活动编辑器报 `NO_ACTIVE_MIDI_EDITOR`，无法在绑定工程核对编辑器及其活动源时报 `MIDI_EDITOR_UNAVAILABLE`，超过 16 个可编辑 take 报 `MIDI_EDITOR_LIMIT`。核实目标后可改用显式引用。旧宿主缺少此能力时检查配套版本。

## 批量读取 MIDI 源事件

`marine_project_get(full=true)` 的 `features` 有 `midi.batch` 时，可在 `marine_timeline_get` 用 1–16 个有序、不重复的 `item_refs` 代替 `item_ref`。例如传 `project_ref`、`view="notes"`、`item_refs=[A,B]`、`full=true`。要取得局部编辑引用再加 `note_refs=true`。同组换用 `view="cc"` 时去掉音符专用参数。音符可以共用同一个原始 PPQ 窗和通道筛选。单项、弯音和摘要调用不变。READ 即可查询。

- 先看 `failed_count`。每页的 `results` 与请求一一对应，顺序不变。成功行含 `item`（含 `track_ref`、`item_ref`、`item_version`）、本窗口匹配的事件总数 `total`、本项已读数 `offset` 和 `notes` 或 `cc`。事件顺序及可选字段与单项一致。有效空项有版本、`total=0` 和空数组。非空项也可能在某页没有分到事件，或已经读完。
- 失败行只含 `item_ref` 和 `reason`，即使全部失败也按行报告。请检查 `failed_count`，不能只看 MCP 的 `isError`。无活动 take、非 MIDI、引用失效或歧义时先核对目标。对预算或读取失败可按该引用单查，保留其他成功项。单查从头开始，用修订和版本核对后再使用。
- `limit` 是整页共享的事件数，默认 64，最多 128。每轮按请求顺序从每个未读完的成功项取一条，跳过空项和失败项。例如三项分别有 140、2、0 条，`limit=5` 时首页分别给 3、2、0 条。把各页按本项 `offset` 拼接，直至无 `next_cursor`，每项累计应等于其 `total`。
- 续页用同一工程、同一有序列表、视图、筛选及 `note_refs`，把 `next_cursor` 原样作为 `cursor`。可改 `limit`、`full`。工程修订、速度图、成功项的版本或活动源快照、失败状态改变会使游标失效。遇 `STALE_CURSOR` 或 `SNAPSHOT_CHANGED` 丢弃这组旧页，从头重读。跨视图是两次独立读取，合用前核对 `project_ref`、`revision` 和各项版本。
- 本入口适合短片段。每项状态块与原始 MIDI 合计最多 256 KiB，超出报 `MIDI_SOURCE_TOO_LARGE`。返回的片段名超过 1024 字节报 `ITEM_UNAVAILABLE`。单项采集检查 50 毫秒（`MIDI_ITEM_BUDGET`）。同页采集、时间投影和速度图检查分别在累计 250、270、280 毫秒截止（`MIDI_PAGE_BUDGET`），给 300 毫秒预算内的编码留余量。单个宿主调用不可抢占。整页无法确认工程或游标时返回顶层错误，不提供可拼接的明细。缩小时间窗仍需核对源，超大项可走原单项路径。

## 核对 MIDI 源事件与工程时间

当 `marine_project_get(full=true)` 的 `features` 包含 `midi.project_time` 时，向 `marine_timeline_get` 提交已有 `project_ref`、`item_ref`、`view="notes"` 和 `full=true` 即可一次取得源位置和工程落点。`cc` 和 `pitch_bend` 也能用 `full=true` 查时间。只有音符视图可加 `note_refs=true` 核对身份。默认页、筛选、分页和编辑参数保持原样。

单片段与批量的 `full=true` 详情都给出事件的 `channel`（1–16）、`muted` 和 `selected`，包括值为 `false` 的状态。读取状态无需申请音符编辑引用。精简音符与 CC 中，省略的 `muted` 表示未静音，省略的音符通道为 1，缺少 `selected` 时选中状态未知。事件、片段和轨道分别有自己的静音状态。音符位置只能说明 MIDI 触发时间。

| 详情中的位置 | 读法 |
|---|---|
| `timing` | `scope="source_events"` 按活动 take 的源事件计数。`ticks_per_qn=960` 用于工程 tick。`project_time_offset_seconds` 是工程零秒的显示偏移。 |
| `item` | `source_zero_seconds`、`source_zero_qn` 是 PPQ 0 映到的工程坐标。`start_qn` 和 `ppq_origin` 对应片段左边界。`source_offset_ms` 是 take 的 D_STARTOFFS 换成毫秒，`play_rate` 为其播放速率。 |
| 源刻度 | `item.source_ppq_per_qn` 仅在可以从单 take 内嵌 MIDI 头确认时给出，缺失即未知。旧字段 `item.ppq_per_qn` 是从片段起点向后一个工程 QN 的源 PPQ 差，受速率和时间映射影响。 |
| 事件 | 音符保留 `start_ppq`、`end_ppq`，控制器和弯音保留 `ppq`。起点的 `project_seconds`、`project_qn` 与音符终点的 `project_end_seconds`、`project_end_qn` 分别由宿主换算。`bar`、`beat` 是宿主时间图上的小节和拍位，从 1 计，拍位保留小数，`meter` 给出拍号。负秒起点省略这三项。 |

例如片段从工程零点开始，源分辨率为 46080、原点为 0、速率为 1 且跟随工程拍速时，PPQ 46080 至 53315 显示为 tick 960、duration 151。逆用显示时长会多出 13 个源脉冲。跨变速时读两个工程秒端点，避免用单一 BPM 外推。拍位保留宿主浮点值，整拍也可能带极小尾差。工程毫秒取工程秒乘 1000，显示偏移不参与计算。要换算导出文件内秒数，另需已知导出范围和对齐信息。

源长按宿主给出的单位返回 `item.source_length_qn` 或 `item.source_length_ms`，无法确认时省略。坐标按源直接投影，未裁切到片段范围。片段外的事件也可能返回。循环时 `timing.loop_repeats="not_enumerated"`，同一源事件只占一行，实际触发次数及各轮落点未列出。静音、乐器响应和实际音频起音均需独立核实。详情字段只供读取。

## MIDI 原始位置与弯音

`marine_project_get` 详情的 `midi.ppq_window` 表示可筛选音符与弯音，`midi.edit_pitch_bend` 表示支持已有弯音点改值，`midi.insert_pitch_bend` 表示可在已有片段或新建时插入弯音。旧宿主缺少相应能力时请保留原请求，不可去掉弯音或改成整段替换。只读连接可以读取与预览，不能提交。

用 `marine_timeline_get` 读取 `view: "pitch_bend"` 和 `item_ref`。弯音及带筛选的 `view: "notes"` 都会返回片段起点的工程四分音符位置 `item.start_qn`、起点对应的源位置 `item.ppq_origin` 和一个工程四分音符的源刻度差 `item.ppq_per_qn`。后两者来自当前 take 的映射，含偏移和速率。读到非整数时应保留精度。

- 两个视图都可选通道 `channel`（1–16），也可成对指定整数 `start_ppq` 和 `end_ppq`。窗口包含起点，不包含终点。按原始弯音位置或音符起点筛选，音符时长保持完整。原始 PPQ 取自 take，可与片段起点不同。无匹配时数组为空。换窗口、通道或引用模式后重新分页。
- 显示位置 `tick` 以每四分音符 960 tick 计。音符和弯音分别将事件与片段起点的工程位置取整再相减。普通 CC 沿用相对位置取整，两种显示可能相差 1 tick。定位以实际源位置为准。
- `pitch_bend` 每点含 `ppq`、`channel`、`value14`、`flags`、`selected`、`muted`、`shape`（标志高四位）。可识别的 Bézier 附属记录另给 `tension`。值域 0–16383，中心为 8192。接收端实际范围、音高和听感未知，改变一个点可能影响后续或窗口外的声音。

要将读到的一个已有点改为 16383，可在 `marine_changes_preview` 的 `operations` 中使用下列操作。

```json
{
  "op": "item.edit_pitch_bend",
  "item_ref": "<item.item_ref>",
  "item_version": "<item.item_version>",
  "bend_snapshot": "<item.bend_snapshot>",
  "edits": [{"bend_ref": "<目标点的 bend_ref>", "value14": 16383}]
}
```

同一片段一批只用一个操作。每个引用只用一次，取自同片段同快照，可以跨页。看见 `ambiguous: true` 的点没有可用引用。相同位置的多点可整批互换值。已有点只改值，保留原次序、标志与附属记录。

要在已有片段插点，即使 `pitch_bend` 读回为空，也用该页的片段引用、版本和 `bend_snapshot`。在上述操作的 `edits` 中传入下列条目，可与已有点改值混用。

```json
[
  {"insert":true,"ppq":7,"channel":2,"value14":8193,"shape":"linear"},
  {"insert":true,"ppq":120,"channel":2,"value14":8192,"shape":"hold"}
]
```

在新建片段的 `item.insert_midi` 中保留必需的 `notes`，按需同时给出 `cc`、`transpose_semitones` 和 `pitch_bend`。例如只给一个初始点可加 `"pitch_bend":[{"tick":0,"channel":2,"value14":8193,"shape":"hold"}]`。

- 已有片段用可见范围内的非负整数源 `ppq`，不含终点。新片段用相对片段起点的整数 `tick`，每四分音符 960 tick，须小于 `length_ticks`。创建后按新 take 的实际分辨率核对源刻度，须能精确表达，且在源末端之前。非整数落点报 `MIDI_RESOLUTION`，以回执核对创建步骤的恢复情况。
- 新点明确指定通道、14 位值及形状。`hold` 为保持，`linear` 为线性，读回的 `shape` 分别为 0、1。新点不选中、不静音，无张力，不自动追加回中。示例第二个点是调用者选择的回中。
- 按源时刻排列，同刻保留原控制消息及紧随的曲线记录，再按请求顺序放新点，随后是原音符端点。新建时同刻普通 CC 在弯音之前，关音在开音之前。既有同刻控制消息排在音符之后而无法按此规则插入时，拒绝改写该处。写入只重编必要的时间差，保留未指定事件的绝对位置和相对顺序。
- 同刻同通道的多个弯音按最终结果检查。新增或改值目标的源位置、通道、标志、数值和曲线记录完全相同，无法唯一识别时拒绝。原生撤销或重开可能重排原消息或降低曲线精度。若引用或版本过期，请重读，已无法分辨的点不能任选一个。

沿用下方音符编辑的源限制。弯音改值、新增、初始点与普通 CC 每批合计至多 4096 点，含 MIDI 的编码请求上限为 256 KiB。更多点由调用者决定如何分批，重新核实片段版本和快照，成功写入的编辑按批撤销。弯音和局部音符的确认文字与预览中的 `event_summary` 给出片段引用末八位、目标示例和整组内容的比对码，跨时刻时另给位置范围。新建时还没有片段引用，显示轨道引用末八位，按轨道、起点和片段名核对。

读取和写入的限制分别计算。

- 每页默认 64 行，可选 1–128。`total` 是筛选后的总数，沿用同一视图、片段、筛选和引用模式，用 `next_cursor` 续页。每页弯音都读取并扫描完整源事件流，缩小窗口只减少返回量。音符无筛选时只枚举当页，有筛选时枚举整源音符。带引用的音符或带筛选的普通音符分页还会读取完整事件流。
- 弯音读取和编辑按整源的弯音消息数检查，含窗外及其他通道，不计附属记录。`view=cc` 按宿主 `MIDI_CountEvts` 返回的全部控制类事件数检查，含弯音，再只列普通 CC 0–119。两者各自超过 100,000 时返回 `MIDI_UNAVAILABLE`。新增弯音也会检查写后数量，避免使原本可读的控制器页面跨过上限。
- 返回片段信息要求 `GetItemStateChunk` 成功且完整片段状态块不超过 4 MiB（4,194,304 字节，移除选择行之前），否则返回 `ITEM_UNAVAILABLE`。新增弯音会计入事件、形状记录和下一条消息时间差的长度变化。原始 MIDI 流的字节数不能代替状态块长度。

事件编辑的确认文字将片段起点放在轨名和片段名之间。例如 `#8 "钢琴" · ms=173.625 / "右手"` 表示第 8 轨的片段“右手”从工程 173.625 毫秒处开始。起点前的 `ms=` 使混排文字中的数字和单位保持相邻。原片段名中的 U+0000–001F、U+007F–009F、U+2028–202E 和 U+2066–2069 以转义形式显示，包括方向覆盖和隔离符。U+061C、U+200E 和 U+200F 保留。显示转义不改变原名。

长批次超出确认窗口容量时，先用等价的短转义显示名称中的引号和反斜杠。若仍超限，过长的原片段名可标注省略并附完整引用。仅在节省字节时用更短的引用形式。容器内的 FX 可省略上级名称，保留每层编号、目标名和拟改值。

确认窗口或预览总容量不足时，原片段名也可能以片段引用或变更序号代替。无引号的 `@3` 对应 `changes` 第 3 项，前面可附片段引用末八位。按这一项的 `item_ref` 和 `before.name` 核对完整引用与原名。

只读预览超出 512 KiB 时可使用短行，`event_summary` 仅含短比对码。`C` 表示通道，`P` 表示音高，`V` 表示力度，`D` 表示以源 PPQ 计的时长，`M` 和 `S` 分别表示静音和选中。箭头后只列改动，1 为开，0 为关。遇到“见请求”时按对应行的 `item_ref` 和原请求核对新值。正式确认仍显示完整的目标示例。

提交后按 `plan_id`、原请求键、`bends_updated`（改值）、`bends_inserted`（新增）与实际事件核对。提交与状态回执在 512 KiB 边界可能省去重复的 `event_summary`，保留原有字段与核实结果。部分失败时检查 `remaining_steps` 和原片段，未证实归属的事件不自动覆盖。

## MIDI 音符局部编辑

确认 `marine_project_get` 详情包含 `midi.edit_notes`。用 `marine_timeline_get` 读取 `view: "notes"`、`item_ref` 和 `note_refs: true`，从返回的 `item` 复制片段引用、版本和 `note_snapshot`。例如，只将目标力度改为 70，可给 `marine_changes_preview` 的 `operations` 传一项。

```json
{
  "op": "item.edit_notes",
  "item_ref": "<item.item_ref>",
  "item_version": "<item.item_version>",
  "note_snapshot": "<item.note_snapshot>",
  "edits": [{"note_ref": "<目标音符的 note_ref>", "velocity": 70}]
}
```

- 同一片段每批仅一个操作。所有 `edits` 使用同一份修改前快照，每个已有目标只出现一次。可混用修改、插入和移除。对多个目标做相同改动时，可以将一行的 `note_ref` 换成明确的 `note_refs` 数组。列表按给定次序展开，每个目标占一条编辑，回执的 `edit_index` 从 1 开始，按展开顺序计。不会跟随之后的编辑器选择。
- `ambiguous=true` 的重叠或重复音没有可写引用。翻页用原筛选条件，`STALE_CURSOR` 后从头再读。选区也参与快照保护。在同一客户端读过对应快照时，`ITEM_CHANGED` 或 `STALE_NOTE` 可能附带 `details.selection_only_changed`、`content_changed`。前者为真表示该片段仅音符选择标记变化，后者为真表示还存在其他片段、事件或映射差异。`compared=item_at_refusal` 比较读时和拒绝时，`two_reads` 仅比较两份已读快照。片段状态块和 MIDI 合计超过 512 KiB、缺少历史或无法确认时省略判断。原目标来自选区就重读 `view="selected_notes"`，核对原来的目标子集和意图，不要直接套用新选择。
- 修改只传要改变的字段，可改位置、时长、`pitch`、`velocity`、`channel`（1–16）、`selected` 和 `muted`。移除用 `{"note_ref":"<目标引用>","remove":true}`。插入用 `{"insert":true,"tick":480,"duration":120,"pitch":62,"velocity":64}`，默认通道 1，未选中且不静音。
- 插入或重新定位时，每颗音选一种时间表示。`tick` 与 `duration` 按每四分音符 960 tick 计，起点相对片段，须能按源分辨率精确表示。修改已有音时可单改其一。也可以成对给出从片段起点算的 `start_ms` 与 `duration_ms`，或精确的源 `start_ppq` 与 `end_ppq`。后两种不能混用 `tick`、`duration` 或 `shift_ms`。毫秒端点各自映射到最近的源脉冲，恰好半格取较晚一格。时长须为正，终点不可越界。同通道同音高允许首尾相接。
- 仅支持未保护的单 take 内嵌 MIDI，不可共享、循环、偏移或变速。批内音符和局部编辑合计至多 8192 条，还受编码请求 256 KiB 限制。仅需改变少数音符时不要提交全段。`item.insert_midi` 和 `item.replace_midi` 支持逐音 `channel`（1 至 16，见 `midi.note_channels`）。同音高可在不同通道重叠。整组替换时，省略通道就写 1，不会继承原音符通道、选择、静音及释放力度。

当 `features` 包含 `midi.relative_notes` 时，要把某音提前 12.5 毫秒并加重 6 级，保留上面的片段、版本和快照，将 `edits` 换成下面这一项。

```json
[{"note_ref":"<目标音符的 note_ref>","shift_ms":-12.5,"velocity_delta":6}]
```

- 两个字段可单用或组合，只能修改已有音符。`shift_ms` 按工程毫秒移动起点，正值延后，负值提前，支持小数。它与 `tick` 互斥。`velocity_delta` 是加到快照力度上的整数，与 `velocity` 互斥。结果超出 1–127 时拒绝该批，不会自动改成边界值。
- 起点按当前 take 的实际时间映射换算，跨工程变速点也按毫秒移动。落在最近的源 PPQ，恰好半格取较晚一格。非零位移若仍落在原处，报 `MIDI_RESOLUTION`。默认保留原始 PPQ 时长，跨变速点后秒数可能改变。另给 `duration` 可按原有的 960 tick / 四分音符规则指定新时长。
- 预览的 `changes` 与成功后的 `verified` 给出发生变化的相对编辑数 `relative_edits`。`relative_example` 记录其中第一条的 `edit_index`（从 1 开始）、提交的相对字段、结果 `start_ppq`、`end_ppq` 和 `velocity`。移位时另给 `actual_shift_ms`。例如 120 BPM、960 PPQ 下请求延后 10 毫秒，最近可移 19 个脉冲，实际约 9.896 毫秒。编辑多音时，可用 `view="notes"` 和 `full=true` 重读各音的源端点与工程秒数。

### 限定音符编辑范围

`midi.note_window` 支持分别指定读、写范围。两处 `within` 都可用工程绝对毫秒（`start_ms`、`end_ms`）、源 PPQ（`start_ppq`、`end_ppq`）、`region_ref` 或[同轨框 `area_ref`](#框选一段)，四选一，范围左闭右开。`region_ref="selected"` 固定唯一选中的区域。要沿用读到的区域，可传回 `note_window.region_ref`，换选或改动区域后先核对。

- **读前后文**　给 `marine_timeline_get` 的 `notes` 或 `selected_notes` 加 `within`。可在其中加 `before_ms`、`after_ms` 扩展阅读范围。按相交取音符，附时间、快照和可用引用。不能同时传顶层 PPQ 筛选或 `note_refs=false`。每颗音的 `within` 相对未扩展的窗口标为 `before`、`inside`、`crossing` 或 `after`，`fully_in_item` 标明是否完整落在片段内。
- **限定改动**　另给 `item.edit_notes` 加 `within`。原音和改后音都须完整落在窗口与可见片段内。跨界音可读、保留，不自动裁剪。用同一快照的 `keep_note_refs` 锁定要保留的音。`allow` 可列 `onset`、`duration`、`pitch`、`velocity`、`channel`、`muted`、`selected`、`insert`、`remove`，省略时允许全部。普通 `edits` 也能只设保留音或允许项，省略时间范围。同时允许插入和移除，就能删掉未保护的音再换成新音。
- **从框头补音**　指定时间窗后，`edits` 里的新音或 `replace_within` 的新音可用 `offset_tick` 加 `duration`（每四分音符 960 tick），或 `offset_ms` 加 `duration_ms`，从 `within` 的起点算。例如 `{"insert":true,"offset_ms":250,"duration_ms":80,"pitch":36,"velocity":90}` 在框头后 250 ms 添一颗音。重定位已有音仍用片段或源坐标。
- **听一段**　`scope.render` 独立决定试听范围与取音位置。读写可以覆盖比[试听窗口](#试听时长和轮次)更长的区域。听到的前后文不会扩大改动权限。

有 `midi.replace_within` 时，在同一项 `item.edit_notes` 中保留片段引用、版本、快照和带时间的 `within`，用 `replace_within` 替代 `edits`。新音符逐颗给出 `pitch`、`velocity` 和一对时间字段，省略 `insert`。可向空窗补音。**`"replace_within":[]` 会清除所有通道中完整落在窗口与片段内的未保护音符**，不受读取页、通道筛选或音符选中状态限制。跨界音、指定保留音、CC 和弯音保留。遇到配对歧义会拒绝。移除与插入都计入批内音符上限。

## 先试听音符编辑

当 `features` 含 `midi.audition_notes` 时，同一份 `item.edit_notes` 既可以按普通编辑提交，也可以先在临时工程副本试听。例如要先听“提前 12.5 毫秒、力度减 10”的效果，将[选中音符](#直接读取选中的-midi-音符)的实际引用填入下面的 `marine_changes_preview` 请求。每个片段使用自己的快照。

```json
{
  "project_ref": "<本次连接的 project_ref>",
  "operations": [{
    "op": "item.edit_notes",
    "item_ref": "<item.item_ref>",
    "item_version": "<item.item_version>",
    "note_snapshot": "<item.note_snapshot>",
    "edits": [{"note_ref": "<note_ref>", "shift_ms": -12.5, "velocity_delta": -10}]
  }],
  "scope": {"render": {"position": "master", "start_ms": 0, "duration_ms": 2000}}
}
```

时间窗和取音位置由调用者选择。这里听主控开头两秒。听单轨可用 `post_fx` 或 `post_fader` 并传 `track_ref`。默认只允许本机试听。若需向客户端发送 WAV，在 `render` 内明确给出 `recipient="mcp_client"` 并获授权。

- **固定改动**　照常提交计划和请求键。未开启 `note_variants` 时，固定改动获准后自动渲染原版和第 1 轮，`scope.fixed_candidate=true`。默认 `compare_only`、1 轮、120 秒。`candidate` 表示可比较，工程内容尚未写入。
- **允许写回**　在预览的 `scope` 中明确设置 `"delivery":"apply_selected"`。授权后，用该任务的 `marine_changes_apply` 明确选择已完成的非零轮次，才会一次写入所选版本。`select_round=0` 保留原版并结束。`stop=true` 终止任务。仅比较的任务不能中途升级成写入。

### 从任一版继续改音符

`midi.note_variants` 适合在同一片段上保留几种改法。例如只试工程 500–1500 ms 内的起音和力度，连前后一起听。给上例操作加 `"within":{"start_ms":500,"end_ms":1500,"allow":["onset","velocity"]}`，在 `scope` 中加 `"note_variants":true`，保留原来的两秒 `render`。此模式限一个有时间窗口的 `item.edit_notes`，不带数值试调范围。首轮可用 `edits`，允许增删时也可用 `replace_within`。`max_rounds` 默认 3，可设 2–20。

首次用 `marine_changes_apply` 提交计划和键，无需 `proposal`。获准后自动渲染原版和第 1 轮。比较期间，原客户端用原键查 `marine_changes_status`，加 `"candidate":{"round":1}` 可分页读第 1 轮的全部源音符，默认每页 128 颗，最多 256 颗。将 `next_offset` 传给 `candidate.offset` 续页。候选页不能带 `wait_ms`，查任务进度或反馈时去掉 `candidate`。

可从任一已完成轮次出发，包括原版 0。**每一轮都有独立的 `note_snapshot` 和音符引用**。修改已有音时，即使从第 0 轮出发也要读该轮候选页。看 `within`、`kept`、`fully_in_item` 与 `editable`，歧义音没有引用。比如保留第 1 轮的起音，再把其中一颗的力度减 2，给 `marine_changes_apply` 传原计划和原键。

```json
{
  "plan_id": "<原计划>",
  "idempotency_key": "<原键>",
  "proposal": {"round":2,"from_round":1,"edits":[{"note_ref":"<第 1 轮的 note_ref>","velocity_delta":-2}]}
}
```

新轮号按完成顺序递增，`from_round` 指定父轮。后续只传固定 `edits`，可按原授权修改、插入或移除。沿用原窗口、保留音和允许项。从第 0 轮另试不会带入第 1 轮的改动。串用工程、其他轮次或任务的引用会报 `STALE_CANDIDATE`。若返回 `proposal_only=true`，核对 `task_state` 和 `next_round`，再决定是否调整这次提案。选择时用原计划和键传 `select_round`，默认只比较。写回需事先获准 `apply_selected`，只写所选分支的最终结果。

接续轮的 `note_count_basis="source_address"` 按起音 PPQ、通道和音高与原版比对，移动可能算一增一减。净计数为零时也要留意 `midi_bytes_changed`，同刻事件顺序可能已变。

### 多颗音，共用一组试调值

数值范围试调省略 `note_variants`，每轮从原版计算。范围预览中，`changes[].example_at="range_min"` 表示该项示例取自范围下限。每轮实际用值和时间量化结果见候选回执。

例如三颗音的原力度为 96、74、87。要保留相互之间的力度差，把三颗音的实际引用一起放进同一片段的 `edits`。给[试听示例](#先试听音符编辑)的 `scope` 加 `"max_rounds":2` 就能听两种不同的提案。

```json
[{"note_refs":["<第一颗>","<第二颗>","<第三颗>"],
  "shift_ms_range":[-75,-2],"velocity_delta_range":[-26,-4]}]
```

首次 `marine_changes_apply` 可将 `proposal` 与计划和请求键一起交给宿主。获准后宿主会先取原版再试第 1 轮。也可以只交计划和键，等 `authorized` 后再提案。两种方式都保留用户授权和明确选轮。`pending_round:1` 表示首轮已排入任务，等 `candidate` 再选。

```json
{
  "plan_id": "<预览返回的计划>",
  "idempotency_key": "phrase_01",
  "proposal": {"round":1,"values":{"shift_ms":-21.6,"velocity_delta":-16}}
}
```

这一轮力度变为 80、58、71。下一轮若想整体收回一点，但给第二颗多留点力，仍用同一客户端、同一计划和同一个键，只换 `proposal`。

```json
{"round":2,"values":{"shift_ms":-10.8,"velocity_delta":-8,"notes":{"<第二颗>":{"velocity_delta":-4}}}}
```

这一轮从原版算得 88、70、79。也可以只在 `notes` 里逐音指定。每个已获准的变量都须有值，遗漏、错引用、未使用的字段都会拒绝。`velocity_delta_range` 是相对快照的整数增量，两个端点都要保持实际力度在 1–127。`velocity_range` 是绝对力度，与增量二选一。每项均可独立设置固定值或范围。预检会校验范围并试算下限。

**整组一起动。** 当 `features` 含 `midi.shared_ranges` 时，给上面的编辑行加 `"shared_ranges":true`。同一行至少两颗音，每个范围共用一个变量。即使放入 17 颗音，起音和力度增量也只占两个变量，每轮给一次 `{"shift_ms":-21.6,"velocity_delta":-16}` 即可。每颗仍从自己的原力度和起点计算。共享变量的 `scope.ranges` 项用 `notes` 按输入顺序列出各音引用、来源和本轮结果。

要给第二颗单独试力度，预览时就把它从共享行移出，另列一条 `note_ref` 编辑。只有独立变量能用 `notes` 逐音覆盖。不同共享行即使范围相同也各占变量，可按 `slots` 分别给值。省略 `shared_ranges` 时沿用上面的逐音模式，16 颗各试两项就占满 32 个变量。

完整工程回执的 `limits.preview_operations` 限制操作数，`limits.trial_variables` 限制试调变量数。固定值不占变量。预览的 `trial_budget` 给出 `limit`、`requested`、`remaining` 和与操作顺序一致的 `by_operation`。共享仍按实际音符数计算编辑量。若完整逐音回执预计超过 512 KiB，预览返回 `RESULT_TOO_LARGE`。

成功时按 `scope.ranges` 统计。发生 `TOO_MANY_RANGES` 时按请求统计，后续目标可能尚未校验。`first_excess.slot`、`operation_index` 从 1 起算，`path` 和音符 `target_path` 的数组下标从 0 起算。模型可调整试调目标、改用固定值或另选方案。工具不会擅自拆成几次不同的试听。

- 仍可给 `values` 传数字数组，按 `scope.ranges` 的顺序填写，跳过固定项。混合计划使用命名值时，推子和 FX 的范围按原槽号给出，例如 `"slots":{"7":-2}`。按需模式下，`marine_project_get` 的 `definitions=["scope"]` 可查 `$defs.proposal_values`。
- `scope.ranges` 保留每个变量的单位和来源。试听成功后可按项核对 `value` 与各音的 `actual_shift_ms`、`actual_velocity` 或 `actual_velocity_delta`。独立固定的移位和力度记录在 `scope.fixed_note_results`，最多 32 条，超出数量见 `fixed_note_results_omitted`。这些值对应本轮结果，`candidate` 仍未写入工程。
- 越界、移位过小或同音碰撞时，查看 `task_state`、`next_round` 再决定。只想保留原样可选 0。主动 `stop:true` 正常完成时返回 `state="cancelled"` 和 `cancel_reason="CLIENT_STOPPED"`。若有已交付文件或其他错误，仍须核对回执。

试听和写回分别核对片段、音符、时间映射和本轮实际结果。副本还要核对推子、发送和活动 MIDI 内容。用户修改了目标，或副本核对失败时，先重新核对现场。发生写入故障后，若轨道进入自动化写入或宿主开始录音，工具会停止受保护的 MIDI 回写。收到 `partial` 时，按 `remaining_steps` 回读未恢复的步骤。

只取电平可用[单次试听](#单次试听)的 `metrics_only`，不需要构造本节的编辑计划。

### 掌机试听反馈

宿主提供 `audio.listen_feedback` 且授权比较已有可回听的候选时，停止走带，左击顶部 **MCP**。听过后可再打开菜单，在“试听偏好”表态或撤回。回听不会自动表态。单次试听不收集这种偏好。

仅发起比较的客户端在任务有效期内，按原 `idempotency_key` 调用 `marine_changes_status` 时能读到最新 `listen_feedback`，简版和详情一致。未表态、其他客户端或已结束的任务不带这个字段。

```json
{"listen_feedback":{"choice":"round","round":1,"through_round":2,"revision":3}}
```

这表示“看到第 2 轮为止，我喜欢第 1 轮”。`revision` 是该任务的反馈变更序号。`choice` 还可为 `original`（原版）、`none`（都不满意）、`try_again`（再试试）、`withdrawn`（已撤回），这些值不带 `round`。后续完成第 3 轮也不扩大前一次表态的范围。打开菜单后若任务或轮次已变，请重新打开。

表达偏好不会授予权限、发起下一轮、选择版本、交付音频或写回工程。仍须依据用户意图、原有授权与比较范围，另行决定是否继续、显式选轮或结束。

### 回听瞬间

`audio.listen_moments` 让你具体指出“第二版我喜欢这一小段”。在授权比较里回听原版或已完成轮时，中键或 Alt＋单击掌机时间数字或 MCP，记下当前版本和大致时间。回听停下后，左击 MCP → 回听瞬间。可以手动填时间或范围，补一句意图，修改、撤回或清空。最多保留 16 条，满后请先移除一条。每条意图可留空，最长 240 个 UTF-8 字节。

原客户端带原键查 `marine_changes_status`。任务生效期间，`listen_moments` 包含变更序号 `revision`、取音位置、来源、起点、时长与 `items`。例如在 200 ms 开始的窗口中，以下两条意见指向同一个工程位置。

```json
[
  {"id":1,"round":0,"offset_ms":125,"project_ms":325,"clock":"manual","intent":"原版的起音"},
  {"id":2,"round":2,"offset_ms":125,"project_ms":325,"end_offset_ms":200,"project_end_ms":400,"clock":"manual","intent":"这里轻一点"}
]
```

`round=0` 是原版。片内时间从零开始，起点在窗口内，终点可等于窗口时长。`clock=playback_elapsed_estimate` 按回听经过时间估算，未校正设备和人的反应延迟。`clock=manual` 表示用户指定了时间或沿用模型指出的范围，反馈本身不能证明已经播放或听到。普通工程播放记在 `deck_moments`。局部意见、整轮偏好和选轮相互独立，意见不会自动触发操作。比较结束后不再提供这些批注。

### 指给对方听

`audio.listen_cue` 让模型指出已授权比较中的一小段。配套掌机打开、走带停止、渲染完成时，发起比较的客户端给 `marine_deck_point` 传 `project_ref` 和 `listen_cue`。在 `listen_cue` 中填原 `plan_id`、`idempotency_key`、已完成的 `round`（原版为 0），以及从试听片段起点算的整数 `offset_ms`、`end_offset_ms`。起点须早于终点，终点可等于片长。播放或暂停时暂时不能接收指认。单次试听不支持。

`offered` 只表示已发出指认，不能证明已播放或听到。仅本机用户能在 MCP 菜单点“只听这段”或“反馈这段”。刚听的范围和最新指认不同时，还可选“反馈刚听的片段”。反馈计入 `listen_moments.items`，可在“回听瞬间”修改、重听或撤回。指认不会播放、启动走带、选轮、写入或授予取音权限。

每个活动比较只保留一条指认。首次可省略 `revision`。更正时带上按原键查到的最新 `listen_cue.revision`。撤回时保留计划、键和该序号，用 `withdraw=true` 替代轮号和两个偏移。收到 `LISTEN_CUE_STALE` 时重新查状态。更换或关闭掌机后原指认失效，比较结束即清除。

### 接着调

有 `audio.local_trials` 的配套宿主，在授权比较已有可调轮、仍有剩余轮次时提供 **MCP → 接着调**。停走带后选任一已完成的可调轮，拖动或精确输入，可还原单项、回听来源，或取消整个草稿。生成才占一轮，固定项原样保留。来源轮提供参数初值，实际试听每次从同一工程基线计算。超出范围、来源失效或他人抢先生成下一轮时，旧草稿不能覆盖新轮次。

只有发起比较的客户端能在活动任务的 `marine_changes_status` 里看到已完成的本地轮。下面表示从第 1 轮取值，用户调出了第 2 轮。数值按原 `scope.ranges` 排列，结合每个变量的 `unit` 和目标理解。

```json
{"local_trials":[{"round":2,"from_round":1,"values":[-3.25]}]}
```

- 草稿留在本机。已提交的新轮在原授权内参与比较，只有已获准共享 WAV 时发起方才可取音。生成不等于选定。选中前先读本地轮状态，仍用原有 `select_round`。只有事先授权 `apply_selected` 且明确选定非零轮时才写入。选 0 保留原版。
- 遇 `LOCAL_TRIAL_UNSEEN` 或 `ROUND_CONFLICT`，用原键看当前结果。本机已占的轮次即使数值相同也不算模型重试。可继续提案、选择已有版本或结束。任务结束后，活动列表清除，通常的执行回执仍可含已选数值。

### 按轮试听

要取已授权发送的 WAV，可直接向 `marine_audio_listen` 传 `plan_id`、`idempotency_key`、`round` 和可选的 `wait_ms`（整数 0 至 10000）。默认立即查询。正数仅等待指定比较的音频，不等用户确认。收到 `RENDER_PENDING`，按 `retry_after_ms` 等待后再取同一轮。遇到身份不符、授权失效或音频不完整，先核对任务，勿重新提交提案。

支持 `audio.round_replay` 的宿主在本轮任务内保留已完成的声音。第二轮完成后，仍可用原计划和原键传 `"round":1` 取第一轮。取原版时传 `"round":0,"paired_round":1` 可配对第一轮的监听增益。省略配对号时跟随最新完成轮，配对号 0 则只看原版本身的峰值。比较两段回执的 `monitor_gain_db`，不同衰减下的 WAV 电平不能直接相比。回听不会重新渲染、消耗新轮次或写回。任务结束后释放试听缓存，不可凭历史回执重新取音。

人也可以停止走带，在掌机顶部 **MCP** 菜单里回听原版和各轮，或在任务窗用左右箭头切换。菜单会显示来源、取音点、时间及监听增益。回听使用系统默认音频输出，各轮按当前共同峰值留出相同余量。打开菜单后如任务已变，请重新打开。**停止回听** 只停声音，**终止任务** 才取消比较。只在本机听无需授予发送 WAV 权限。

用 Python 时可选用安装包的 `probe.py`。下例假设已有连接、当前完整工程回执、上面的双轮范围和试调值。需要 WAV 时须在 `scope.render` 中明确给出 `recipient="mcp_client"`。每一步都取决于调用者的判断。

```python
from probe import audition
a = await audition(client, project, operations=[edit], scope=scope)
# 看过 a.preview 并决定申请授权后
first, pair = await a.hear(values1, clips="pair")
# 若已收到 candidate，可比较 pair[0].wav 和 pair[1].wav
# 想换方案时才试第二轮
second, latest = await a.hear(values2, clips="latest")
# 此时想再听第一轮和匹配的原版，可任选
# earlier = await a.replay(1, pair=True)
# 确认选哪一轮后，才执行下一句
result = await a.select(chosen_round)
```

固定候选用 `a.hear(clips="pair")`，只看回执可省略 `clips`。等待预算用尽时可能返回待处理状态和空字典。此时用 `a.hear(clips="pair")` 继续等原来的提案，或用 `a.status()` 查询。连接异常时保留 `a.plan_id`、`a.idempotency_key`，先核实现场。选 0 保留原版，放弃任务用 `a.stop()`。原来的 MCP 调用仍可独立使用。

## 用毫秒新建或整段替换

在 `marine_changes_preview` 顶层传 `"full":true`，`item.insert_midi` 和 `item.replace_midi` 的 `changes[]` 会附带 `note_preview`。这是预览计划。它不会在工程里创建临时音符，写入结果仍要看实际回读。

- `rows` 按起音排列，同刻音保持输入次序。`operation_index` 指原操作，行内的 `note_index` 指该操作中原来的音符，两者从 1 起算。每行给出工程起止秒数 `project_seconds`、`project_end_seconds`，以及 MIDI 原音高 `pitch`、力度 `velocity` 和通道 `channel`（1–16）。
- 新片段的 `timing="project"` 依据工程速度图，创建音源后才可核实取整。整段替换的 `timing="source_ppq"` 按已有源的精度取整，另有 `start_ppq` 和 `end_ppq`。
- 每批最多展示 128 颗，多个片段共用额度。`truncated=true` 表示只展示部分或全部省略。总数看同项的 `note_count`。时间无法解析或明细不可用时看 `reason`。没有明细不能推断片段为空。

`item.insert_midi` 可用工程绝对 `start_ms` 和 `duration_ms` 定位新片段，或沿用 `start_tick` 和 `length_ticks`。也可用 [`area_ref`](#框选一段) 直接定位整段。新建和 `item.replace_midi` 的每颗音可以单独选用 `tick` 与 `duration`，或用片段起点起算的 `start_ms` 与 `duration_ms`。毫秒可以带小数，两个端点分别经工程速度映射换算，不需要假定每拍的秒数。音符的两种单位不能在同一颗上混填。重叠的同通道同音高目标会被拒绝。

例如要把一个片段的全部音符换成以下两颗，给同一计划附上有明确取音位置的 `scope.render` 就能先听。保留控制器、弯音等非音符事件。新表中的音符默认通道 1、未选中、不静音。原有谱面含歧义音时，需由调用者明确决定新的完整内容。试听不会自动裁掉任何尾音。

```json
{
  "op":"item.replace_midi",
  "item_ref":"<片段引用>",
  "item_version":"<片段版本>",
  "notes":[
    {"start_ms":160,"duration_ms":118,"pitch":62,"velocity":94,"channel":2},
    {"start_ms":383,"duration_ms":91,"pitch":69,"velocity":63,"channel":2}
  ]
}
```

`timing_example` 显示首个毫秒音符的请求和实际起止精度。新建时须等真实源创建后才能核实，若量化后两端重合，将拒绝并按写入保护处理。可在项目详情查 `midi.millisecond_notes`、`midi.audition_replace`、`midi.audition_insert`、`midi.relative_velocity_trials` 和 `scope.first_proposal`。

若要先听新片段，按原有 `item.insert_midi` 指定目标轨的空白时段，给计划添加[带取音位置的渲染窗口](#先试听音符编辑)，让窗口覆盖想听的部分。片段的音符、CC、弯音和移调随本次计划固定，可以同时试调推子或已有 FX。默认只在副本创建片段。只有预先允许写回且明确选定了候选，才会在原轨创建片段。

副本按原工程的新建 MIDI 分辨率工作。写回时核对真实源的空白状态、时间映射、事件和播放设置。若出现 `MIDI_AUDITION_CHANGED` 或 `partial`，检查目标轨、撤销记录和 `remaining_steps`。已被接手的片段可能保留在轨道上，勿直接重建。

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
- `item.insert_midi` 要求新建的 take 尚未命名，且只含原生结束事件。短片段的源可以长于可见片段。整组写入保留源末端，音符终点与可见片段等长且在源末端半个 PPQ 刻度以内时，以源末端为准。局部编辑未指定时间时保留原始端点。
- 新建时核对片段和 take 的音量、声像、静音、播放移调、通道模式、吸附偏移以及手动和自动淡变长度。首次读取前无法区分宿主偏好与手调。正常创建保留合法偏好，失败时保留带非中性初值或写入期间被接手的片段。收到 `partial` 后按 `remaining_steps` 核对现场，避免重复插入。
- 编辑已有 MIDI 片段时，即使没有传入 CC 或传入的 CC 已满足，改名、音量、静音、位置和长度也要在写入、批末和回退时核对。组合编辑遇到其他人改动尚未写入的字段，会停止后续写入并保留接手结果。

## 写入与验证

在掌机切至 ASK 并重连。按一次用户意图组织批次，先 `marine_changes_preview`，再用返回的 `plan_id` 和唯一的 `idempotency_key` 调用 `marine_changes_apply`。保持会话，遇到 `awaiting_confirmation` 或 `running` 用原键查询 `marine_changes_status`。成功后查 `verified`。出现 `partial` 或 `unknown` 时，仍用原键查状态，核对回执中的 `restored_steps`、`remaining_steps` 等已知信息和工程现场，不要换键重提。

普通工程编辑明确成功且有实际写入时，可在 REAPER 一次撤销本批编辑。拒绝确认不会写入工程。写入后如需补偿，即使工程内容已恢复，仍可能留下空撤销项并替换普通重做入口。不要用全局撤销或重放请求代替核对。

[模型测试](../tests/check_mcp_model.py) 无需安装插件，覆盖 Serum 2 的目录与实例标识差异、同文件不同组件、路径错误及离线拒绝。[实机测试](../tests/check_mcp_primitives.py) 使用独立的临时配置和 ReaSynth。默认检测标准目录下的 Serum 2 VST3 包，存在时额外执行音源加载、回读和撤销。其他音源可指定 `--vst-dir` 和 `--instrument`。另见[客户端握手](../tests/check_mcp_connect.py)和 [REAPER ReaScript API](https://www.reaper.fm/sdk/reascript/reascripthelp.html)。

## 本地验证

在 Windows x64、REAPER 7.86 的独立配置和合成工程上运行。下面的数字只描述这些用例。

- [路由与清理](../tests/check_mcp_cleanup.py)测试三种发送位置和 MIDI 回读，删除 19 条发送时核对索引变化。一次确认删除 20 轨后，原生撤销恢复插件、片段和发送。改动目标推子后再提交旧删除计划会被拦截。
- [离线比较](../tests/check_mcp_render.py)将推子提高 3 dB，推子后 RMS 差值为 3.0000 dB，客户端在第一轮达标后结束。改在同轨推子前测量时，预览拒绝该组合。
- [文件输出](../tests/check_mcp_output.py)核对 8 个采样的帧数、部分发布时的同名文件保护和实际 WAV 电平。经等增益总线转送并关闭直通后，母带 RMS 差值为 0.0000 dB。另一次导出故意达到 +4.00 dBFS，回执带超限警告。
- [确认与重试](../tests/check_mcp_writes.py)带 `--expire` 运行时实际等待，验证 120 秒未确认会过期，尚未申请确认的计划在预览约 126 秒后仍能提交。
