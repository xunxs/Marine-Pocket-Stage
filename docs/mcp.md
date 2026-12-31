# MARINE MCP 1.3.1-preview.1 · Windows x64

配合 REAPER 7 x64 和外接 agent 使用。首次设置需要联网和 64 位 Python 3.11 或更高版本，推荐 3.12。脚本先尝试 `py -3.12`，找不到时使用 `python`。无需给 MARINE 提供模型密钥。只用主题和掌机无需安装 Python。

- **Full 全家桶** 含日夜主题、掌机与 MCP。完整解压到新的可写目录，双击 `Start.cmd`，从空白工作区开始。
- **AddOn 扩展** 为已有的 Windows x64 配置接入 MCP。没有掌机时可从动作列表选择权限。要配合掌机，先确认同一构建的主题模块齐全。
- ZIP 文件名和解压目录名中都有 `R` 加 16 位构建号。安装后可用记事本打开资源目录下 `Scripts/MarineMCP/MARINE_BUILD.json`，查看 `revision` 和完整提交。主题的同名记录在 `Scripts/MarineVSTAGE`。它们说明组件来源，是否被后来替换还需核对文件摘要。

包根目录的 `LICENSE` 适用于 MARINE 自有代码。素材、内嵌字形和第三方组件的范围见同目录 `NOTICE.md`。

## 已安装用户更新

新旧版本包含不同的原生模块、Lua 动作和服务文件。建议把 Full 解压到新目录，保留旧目录和客户端配置以便回退。如果工程详情显示 `project.context`，但客户端拒绝 `context` 参数，请检查是否仍在运行旧的 Python 服务或使用旧工具目录。要更新现有配置，请按以下步骤操作。

1. 等待当前任务结束，记录原路径，退出目标 REAPER 和 MCP 服务，备份资源目录与客户端配置。
2. 按下方 AddOn 步骤安装同一次构建的 DLL 和完整 `Scripts\MarineMCP` 目录。无需掌机时跳过掌机脚本。要配合掌机，请使用同一构建的 Theme。逐项核对旧客户端路径、启动参数和 Python 环境。
3. 重启 REAPER，选择 READ。双击 `Check_MCP.cmd` 可看服务报告的版本、协商协议和完整工程查询中的 `features`、`limits`。核对实际客户端使用的 `server.py` 路径。若信息不符，先停在只读状态并确认加载的 DLL、脚本和服务是否来自同一份包。

`saved` 表示已有工程文件路径，`dirty` 表示 REAPER 标记了修改。两者可以同时为真。

## Full 快速连接

1. 首次联网运行根目录的 `Setup_MCP.cmd`。看到 Ready 后，在目标工程的掌机顶栏选择 `MCP OFF → READ`。
2. 把解压目录路径交给能访问本地文件的 agent，附上这句话。

   > 请按这个目录里的 AGENTS.md 接入 MARINE，保留当前客户端的已有配置。连接后只读查询当前工程的速度、拍号和轨道数。

3. 设置脚本还会生成 `client.toml`，可按需合并其中的服务条目。若客户端使用 JSON，根目录的 `client.json` 已含本机 stdio 命令和参数。按下方的首次连接说明添加配置并重新加载。设置脚本不会擅自改动客户端。
4. `Check_MCP.cmd` 仅验证本机桥接。让 agent 实际调用 `marine_project_get` 并核对工程，确认客户端也已连接。空工程显示 0 条轨道是正常结果。

全家桶的 AGENTS.md 附有连接示例。自行构建请查同一提交源码仓库中的「构建 MARINE MCP」说明。

## AddOn 安装

1. 在目标 REAPER 的 Options 菜单选择 Show REAPER resource path，记下打开的资源目录。独立版使用自己的 `Profile`。保存工作并退出这个实例。
2. 已装掌机时，先备份原有的 `Scripts\MarineVSTAGE\MARINE_VSTAGE_Panel.lua`。如果已安装旧版 MARINE MCP，把旧的 `Scripts\MarineMCP` 和 `UserPlugins\reaper_marine_read.dll` 也移到备份目录。
3. 目标资源目录缺少 `UserPlugins` 或 `Scripts` 时，请先创建对应文件夹。复制包内 `Profile\UserPlugins\reaper_marine_read.dll` 到目标的 `UserPlugins`，复制整个 `Profile\Scripts\MarineMCP` 到目标的 `Scripts`。没有掌机时继续第 4 步。已装同一构建的主题和掌机时核对同路径的 `Scripts\MarineVSTAGE\MARINE_VSTAGE_Panel.lua`，保留原有 assets。其他版本的掌机须先用配套主题包升级。不要覆盖整个资源目录。
4. 在**目标资源目录**内双击 `Scripts\MarineMCP\Setup_MCP.cmd`，完成后重启该实例。请从这里运行设置和检查脚本，直接运行解压目录中的副本会把客户端指向解压目录。扩展不改键位。

## 第一次连接

1. 选择目标工程。点击掌机顶栏的 `MCP OFF`，先选 `READ`。没有掌机时，在动作列表搜索 `MARINE MCP`，执行 `Bind current project read-only / disconnect`。如需验证，在 Setup 同目录双击 `Check_MCP.cmd`，它只查询工程和前五个片段，结果只显示在本机终端。
2. 设置脚本在目标资源目录 `Scripts\MarineMCP` 下创建独立的 `.venv` 和 `client.json`。独立版从 `Profile` 下找。按客户端的 MCP 设置方式合并 `mcpServers` 中的 `marine` 项，保留其他服务器。支持逐项填写时，选择 stdio，照抄生成的 `command` 和 `args`，每个参数单独一项。
3. 让客户端重新加载 MCP，先试一句“只读查看当前工程的速度、拍号和轨道数，不修改工程”。需要写入时，在掌机上切到 `ASK`。没有掌机时，先再次执行当前绑定动作断开，再执行 `Bind current project for reviewed changes / disconnect`。切换后让客户端重连。试着说“预览新建两条轨道，分别叫 Kick 和 Bass”。核对预览后让客户端提交，在 REAPER 的 ASK 窗口确认。这两条轨道成功建好后，可用一次撤销移除。

新生成的配置在 `--profile` 前带 `--on-demand`，保留所有操作名。详细参数可随工程查询单查或合查。例如给 `marine_project_get` 传 `{"definitions":["track.rename","scope"]}` 取得改名操作与公共范围的定义。已知格式时直接预览。没有该开关的旧配置仍显示完整目录。给工程查询加 `full:true` 可看当前服务的 `catalog_mode`，不会载入全部操作定义。若要恢复完整目录，去掉该开关后重新连接。

## 工程权限

| 模式 | 效果 |
| --- | --- |
| OFF | 关闭连接，取消待确认及运行中的任务 |
| READ | 查询与预览，不能写入 |
| ASK | 每批或每个授权范围只确认一次，可拒绝或终止 |
| AUTO | 本次打开的工程完全授权。通过校验后自动执行，含写入、生成文件、渲染和请求短 WAV。使用临时 B 仍需本机确认。切回 ASK 可终止自动任务 |
| LOST | 绑定已失效，请重新选择工程和模式，并让客户端重连 |

权限属于当前工程绑定，适用于同一 Windows 用户下能访问会话的本机程序。只在信任这些程序时开启 AUTO。收起掌机或重启客户端不会撤销授权。断开、重载工程或退出 REAPER 后需重新授权。切换读写工具集或重新绑定后请重连。掌机菜单的“连接状态 / 查看当前任务”可找回待确认窗口。

客户端可以把工具结果转交云端模型。默认在本机回听，客户端可读指标。只有明确指定接收方为 MCP 客户端并获得授权后，才允许取回每段最长 4 秒的音频。能否听到 WAV 取决于客户端及模型支持。请勿把会话文件或整个个人配置目录发给他人。

## 这里补鼓，中间留空

在编排区跨几条空轨画框，或只框住已有 MIDI 的中段。Windows 默认按住 Alt 拖右键画剃刀选区，按住 Shift＋Alt 再拖右键追加。自定义手势见偏好设置里的鼠标修饰键。[REAPER 7.86 手册](https://dlx.reaper.fm/userguide/ReaperUserGuide786c.pdf#page=126)

也可用掌机 **TRACKS → RAZOR**。**TIME** 借标尺时间选区，**ITEMS** 借所选片段的起止并保留空隙，**CURSOR** 从编辑光标起数小节。点目标轨的 **+ ADD**，或用上方加号给已选轨一起画。**UNDO** 只撤回上次添加且仍可核实的框。点 **AREAS** 查看每段，想单指一段就中键或 Alt＋单击可用行。

在 READ 下可以直接问“我画的框里，哪几段还是空的？” `marine_project_get({"context":["areas"]})` 分开返回剃刀框和“时间选区 × 已选轨”。无需先指认。两组不同时说清要用哪组。改框或改选后重读，不能确认范围就停下核对。

“只补这两段，跟钢琴一起听，钢琴别动。” 空处可逐框新建 MIDI，已有 MIDI 用 `within` 限定改动，跨界音保留。鼓轨接好音源后，可听主输出，也可借框的时间单听钢琴。READ 可看预览。渲染与写入仍需授权。详见[框选一段](mcp-primitives.md#框选一段)。

明确指定取音位置 `position` 时，本机试听（默认 `recipient="local"`）每段 20–16000 ms。比较最多 20 轮，单段时长乘 `max_rounds` 不超过 80000 ms。发送 WAV、`listen` 只测指标（`metrics_only`）及未指定取音位置的比较仍限 20–4000 ms。长框或区域可用 `within_ms` 分段听。

## 指给对方看

配套 Windows 掌机打开时，READ、ASK、AUTO 均可用。在轨名、效果器、固定或最近触碰的参数、普通立体声发送与接收、MARK 的标记和区域行上按中键或 Alt＋单击。TRACKS 里先用 HOLD 冻结名单，再用同一手势点 HOLD 可指一组轨道。指认不跟随选轨。切回对话可以说“看看我刚指的这个”。默认没有后台推送。

- **刚才这里**　播放时，中键或 Alt＋单击掌机时间数字或 MCP。停下后可一次读出最近 16 个瞬间，循环经过同一处也分别保留。右击 MCP 可删上一个或清空。没有录音，也不会新增工程标记。
- **照这边，看看那边**　先指参考，右击 MCP 选“将我的指认设为参考”，再指目标。此后再指只换目标。右击可解除配对、撤回，或分别查看模型指回来的两处。选轨和 PIN 保持原样。
- **按需取用**　`marine_project_get({"context":["deck_moments","deck_point"]})` 可以一起取，也能只取一项。`marine_deck_point` 可附带 `reference` 指回参考。每个方向保留最新的一条指认，同一绑定的本机客户端共享。收起、关闭、失联清理或重新绑定后，位置和瞬间清空。[指认和瞬间](mcp-primitives.md#掌机双向指认)不授予编辑或取音权限。

想说“就像我刚才这样调”，可在顶部 MCP 菜单选“给对方示范”，从自己或模型的指认开始。看过终点和变化后再分享。共享的是可核验的参数和对象变化，音频另行授权。也可以只在模型需要接手的范围，按需对照两次读取。见[示范与交接](mcp-primitives.md#示范与交接)。

## 可以做什么

- 选中几个片段后，可以问“这几段的起音对齐了吗”。READ 下用 `marine_project_get({"context":["selected_items","time_selection"]})` 获取片段引用和时间选区。把其中的 MIDI 片段引用传给 `marine_timeline_get` 的 `item_refs` 即可合查。还可以单查[循环范围、光标、聚焦插件或最近动过的参数](mcp-primitives.md#读取当前选择光标和-fx)。选择不会授予修改权限。
- **掌机正在试听 B 时**，请说明要用工程原声（`source="project"`）还是当前候选（`source="in_mix"`）。B 经本机确认后才会在临时副本中使用，保留当时的对齐与实际 MATCH 增益。不会自动 APPLY 或取消。机架临时独听、按住独听或 DRY 时暂停音频交付与保存。临时循环只拦工程保存。恢复后重新预览。详见[试听与快照](mcp-primitives.md#单次试听)。
- 在 READ 下，`marine_audio_measure` 只测轨道效果器和推子前的媒体。每批最多四轨，每轨独立计时 300 毫秒。按原顺序查看 `audio.stems` 中的 `valid`、`state` 和 `reason`。当 `audio.partial` 为真时，`audio.failed_count` 给出错误轨数，`audio.failures` 把每条失败轨的引用对应到具体原因。`audio.retryable_track_refs` 只列出可重试的轨道。无媒体和乐器前的 MIDI 不计入错误。只有 `silent` 表示本窗样本全为零。要听乐器或效果器的输出，可授权[单次试听](mcp-primitives.md#单次试听)或使用 `scope.render` 比较多个版本。
- 查询轨道、文件夹、路由、FX、参数、时间线、MIDI 和基础包络。可批量建轨、改名、建立发送、添加内置 FX、设置旁通和调整参数。
- `track.set_gain` 可用 `target_db` 设定最终电平，也可用 `delta_db` 增减当前电平。单次实际变化限 −12 至 +6 dB。要单独改已有发送的电平，用 `routing.set_send`，保留连接和其他设置。
- 初始化空工程的速度与拍号，添加区域，生成短音色，编排或编辑 WAV 与 MIDI 片段。新建和整段替换的每个音符都能指定通道 1 到 16，省略按通道 1 写入。可[按毫秒移动已有音符并增减力度](mcp-primitives.md#midi-音符局部编辑)，也可读取和修改 14 位弯音、添加弯音点。弯音中心值为 8192，不自动回中。实际音高由接收音源决定。整段替换音符另用 `item.replace_midi`。
- 询问“我选中的音符各自多大力度”时，给 `marine_timeline_get` 传 `project_ref` 和 `view="selected_notes"` 即可[直接读取选中音符](mcp-primitives.md#直接读取选中的-midi-音符)。默认取活动 MIDI 编辑器中可编辑的片段，也可用 `item_ref` 或 `item_refs` 指明范围。

- 在编排窗口选中 MIDI 片段时，用 `selected_items=true` 配合 `view="notes"` 读全部音符，配合 `view="selected_notes"` 只读其中选中的音符。即使没有打开钢琴卷帘也能读。
- 要看时间线批注，用 `view="markers"`，可加 `selected_only=true`。要听选中的唯一一个区域，可在预览里给出 `"listen":{"position":"master","region_ref":"selected"}`。支持[片段、前后音频与授权](mcp-primitives.md#时间线批注和区域试听)。批注文字只供理解工程。
- “把这几下提前 12.5 毫秒，力度各减 10，先听听”可以用一项 `item.edit_notes` 表达。把同一片段的目标列在 `note_refs`，共用 `shift_ms` 和 `velocity_delta`。给预览加上 `scope.render`，写明时段和取音位置，就能[先听再决定](mcp-primitives.md#先试听音符编辑)，默认只比较。如需在数值范围内逐轮试调，首次提交可带第 1 轮试调值。多颗音可用 [`shared_ranges=true`](mcp-primitives.md#多颗音共用一组试调值) 共用变量。预览的 `trial_budget` 列出用量和余量。
- **只改一句，连前后一起听**　用 `marine_timeline_get` 的 `within` 读相交的音符，可加 `before_ms`、`after_ms` 看前后文。另用 [`item.edit_notes` 的 `within`](mcp-primitives.md#限定音符编辑范围) 限定改动，用 `keep_note_refs` 保留指定音，用 `allow` 限定可改的属性。窗口用工程绝对毫秒、源 PPQ、区域或同轨框，音符自身的 `start_ms` 从片段起点算。试听范围由 `scope.render` 单独指定。
- **只换窗内音符**　用 `replace_within` 代替 `edits`，提供要填入的音符。`"replace_within":[]` 会清除所有通道中完整落在窗口和片段内、未受保护的音符，即使只读过选中的几颗。跨界音保留。想替换全部音符可用 `item.replace_midi`。[新建与整段替换](mcp-primitives.md#用毫秒新建或整段替换)都支持毫秒。要听新片段放进编曲后的效果，给 `item.insert_midi` 加上 `scope.render`。
- **从喜欢的一版接着改**　给一个带时间窗口的 `item.edit_notes` 配好试听位置，开启 [`scope.note_variants=true`](mcp-primitives.md#从任一版继续改音符)，即可从原版或已完成的任一轮另试一版。原保护继续有效。修改已有音要用所选版本的音符引用。只有预先获准 `apply_selected` 并明确选定已完成的非零轮次，才会写回所选版本。
- 把音符的工程秒交给 [`waveform`](mcp-primitives.md#用-midi-工程秒核对波形)，可以查看获准发送的试听片段中该时刻附近的双声道峰值和逐帧数值。
- 核对几批写过的包络和音符时，给 `marine_changes_status` 传 [`batches`](mcp-primitives.md#批量核对写入结果)。`state` 是执行记录，`checks` 是与当前工程对照的结果。需要查看具体差异再加 `differences`。
- 批量核对 MIDI 时，给 `marine_timeline_get` 传 `view="midi_digest"` 和有序的 `item_refs`。逐段比对活动源摘要，未核成时看 `reason`。同刻事件调序也可能改变摘要。
- [批量读取源事件](mcp-primitives.md#批量读取-midi-源事件)时，`view="notes"` 或 `"cc"` 可以传 1–16 个 `item_refs`。加 `full=true` 查看原始 PPQ、工程秒、QN、通道及事件的静音和选中状态。先看 `failed_count`，再按 `results` 中的片段归属读事件或核对失败原因。
- 用 `item.insert_audio` 直接放入已保存工程 `Media` 下的 WAV，例如 `鼓组/Kit A/Kick 01.wav`。路径从 `Media` 里面算。额外授权的采样器目录不能用于时间线插入。
- 普通列表的 `item_ref` 和 `item_version` 可直接用于 `item.edit`。设置源起点、播放速率或手动淡入淡出，限已保存工程 `Media` 内的单 take、未循环 WAV，无伸缩标记或自动淡变。需要核对详情时，用 `marine_timeline_get` 的 `full=true`。
- 在指定时间段写入或清除轨道音量、声像和 FX 参数的基础包络点。保留结束边界与区间外的点，邻段插值仍可能变化。暂不编辑 Automation Items。曲线较密时可显式传 `"dense":true`。区间内原有和新写入的点各最多 4096 个，整条包络与整批请求仍受容量限制。
- 原厂 ReaSamplOmatic5000 支持新建并装样，或为已有单槽换样，`fx.set_sample` 也能只改键区的一端。`file` 默认从已保存工程的 `Media` 目录算起，例如 `Kick.wav` 或 `鼓组/Kit A/底鼓 01.wav`。单个文件最多 16 MiB，路径最多 8 级子目录、共 256 个 UTF-8 字节。实测给空槽装样再撤销仍可能发声，因此已有空槽只开放改键。多槽只读。
- 素材在工程旁的 `Kit` 时，先绑定已保存的工程，在掌机 **MCP → 选择额外采样目录** 中单击目录，核对工程和“待允许”后再允许。双击仅进入下一级。所有接入本次绑定的客户端都能按相对名核验该目录和子目录的 WAV，装样沿用原有写入权限。可从同一菜单查看、更换或停止共享。取消保留原许可。重选、停止、断开、切换或重开工程后旧许可失效，已载入的槽位仍由 REAPER 保留。带 `file` 时用当前 `sample_root.root_ref` 选用额外目录，省略仍指向 `Media`。旧扩展只支持 `Media`。此许可仅供采样器使用，不扩大已有片段编辑、插入或输出范围。
- 迁移后 REAPER 可能沿用旧位置或改用同名文件。用 `marine_fx_list` 的新 `fx_ref` 明细核对 `sampler.instance_guid`、键区、完整相对路径和 SHA-256。可将上次回执的 `sample.sha256` 作为 `file` 旁的 `if_sha256`，让内容不符的目标文件在预览时被拒绝。旧回执若没有实例 GUID，摘要只能核对文件内容。采样器可能仍播放缓存，实际发声需另行确认。
- 给 `marine_fx_list` 传 `fx_ref` 可查当前预设，按需加 `"state":true` 核对状态。`fx.set_preset` 按从 0 起的下拉列表序号切换原厂 ReaEQ 预设。`fx.copy` 能在工程内复制默认立体声引脚的原厂 ReaEQ 或 ReaSynth，插入位置从 1 起。未开放外部预设文件导入。
- [单次试听](mcp-primitives.md#单次试听)可以只指定时段和取音位置。默认在本机点击播放。只需指标时选 `listen.recipient="metrics_only"`，授权后测完自动结束，从 `audio.baseline` 读结果。要把 WAV 发给客户端，需明确选择接收方并获授权。
- 在独立副本中比较轨道、总线或母带候选。整曲导出为工程旁 `Media` 里的 48 kHz 立体声浮点 WAV，最长 30 分钟。另存工程副本时共享原媒体。文件只新建，不覆盖，也不随工程撤销。
- 单独提交一个 `project.render`，用 `targets` 让 1 至 8 条轨在同一遍导出，起点与时长相同。所有轨统一取 `post_fx`（效果后、推子前）或统一取 `post_fader`（推子后）。仅推子后可加一次完整 `master`，包含未选可听轨。各件短名须互异，忽略大小写。每件至少 20 毫秒，时长乘文件数不超过 30 分钟。若中途停止或部分交付，按原键检查 `files_created` 和各文件状态，已交件保留。
- 可在同一批里向轨道追加 FX，并用原有的 `fx_ref` 调整这条轨道容器内已有的插件。切换绑定或重开工程后，先重新获取引用。同名插件请核对父容器和槽位。
- 单轨效果后、总线、主控试听和文件导出都预检整个工程。支持 `render.streamed_preflight` 时，预检可覆盖超过 512 个 FX。渲染前会核对副本的整轨 FX 开关、反相、主发送、插件身份与开关、父容器与槽位、串并联和引脚映射。重要输出请与工程中的实际播放核对。
- 查询或显式控制需要定位的 FX 链与完整路由行仍共用 512 项额度。缩短试听片段不会减少预检的扫描量、快照或回执占用。扫描还受单次 300 毫秒和状态块合计 8 MiB 等限制。
- 主要验证了内置插件和独立测试工程。大型工程、第三方插件、外部音源及硬件路由请先用副本验证。自动混音的判断由接入的客户端和模型完成。

REAPER 可能没有把单独切换 ReaEQ 低架开关记入撤销历史。重要手调请先保存工程副本，撤销后复查频段和实际声音。仅凭预设名和参数值无法判断声音相同。

还支持按引用加载已扫描的 VST/VST3、批量更新速度与拍号、编辑 MIDI CC 和播放移调、分批删除、设置父轨或主输出直通、批量生成采样，以及在导出后读取峰值、RMS 和超限警告。连接后检查 `marine_project_get({"full":true})` 的 `features` 判断当前服务支持哪些增量能力。

默认回执会精简部分字段。纯建轨超过 8 轨时，精简预览用数量代替逐条变更。写入成功的精简回执仍保留各项关键引用、回读值、`verified_count` 和 `operation_counts`。用原 `idempotency_key` 调用 `marine_changes_status` 并传 `"full":true`，可查看原始 `verified`、`changes` 和 `local_refs`。密集包络超过 256 点时，原始回执也只给 `curve` 摘要，逐点核对请分页读取包络。切勿为了查看结果重复提交。

遇到 `partial` 或 `unknown` 时，先按原键查状态，核对 `remaining_steps` 和工程现场，不要换键重提。拒绝确认不会写入工程。实际写入后即使补偿恢复了内容，REAPER 仍可能新增空撤销项，原来的普通重做入口也可能被替换。

比较任务从首次 `marine_changes_apply` 到提案、选轮、停止都共用同一客户端、计划和 `idempotency_key`。`marine_changes_status` 只需原键，可加 `full` 和整数 `wait_ms`（0 至 10000）。默认 0 只查一次。状态、阶段或轮号有变化时可提前返回。仍在渲染就按剩余 `retry_after_ms` 等待。`not_found` 只说明当前连接查不到该键，不能证明之前是否写过。

在掌机顶部 **MCP** 菜单里可以回听当前比较任务的原版和各轮。请先停止走带，回听走系统默认输出。点击回听不会写入工程。

**只想表达偏好**　授权比较完成一轮后，停走带，左击掌机 MCP，可以回听，也可以在“试听偏好”里选原版、某轮、都不满意或再试试。需要时可改选或撤回。只有发起比较的客户端查询该任务时才会看到[最新偏好](mcp-primitives.md#掌机试听反馈)。下一步由你们决定。

**喜欢其中一小段**　回听时，中键或 Alt＋单击掌机时间数字或 MCP。停下后在“回听瞬间”校准位置、补一句意图，或手动加范围。模型可以从不同轮次分别取回你的意见。见[回听瞬间](mcp-primitives.md#回听瞬间)。

**对方也能指一小段**　比较期间，模型可用 [`listen_cue`](mcp-primitives.md#指给对方听) 标出某一版里的片段。请先停止走带，播放或暂停时无法接收新指认。左击掌机 MCP，由你点“只听这段”或“反馈这段”。反馈中的 `clock=manual` 可指自己填的时间或沿用的指认范围。`offered` 和反馈都不能证明已经试听。指认不会播放、选版、写入或授权取音。

**自己试出下一版**　比较授权里有可调范围和余下轮次时，点 MCP → [接着调](mcp-primitives.md#接着调)。可以从任一已完成的可调版本起步，原来的各轮都保留。模型不用代你重输参数。要保留原工程，可只授权比较。

只想拿到已授权的比较 WAV，可直接给 `marine_audio_listen` 传原计划、原键、任一已完成的轮号及可选 `wait_ms`，它只等渲染。取原版时可用 `paired_round` 指定要比较的轮次。也可以用[可选 Python 辅助](mcp-primitives.md#按轮试听)保管计划和键，自己决定试什么、留哪一版。

客户端取消请求后，桥会在交接命令前检查取消状态。收到取消响应仍可能已有写入，断线也不保证发出取消通知。请用原键查状态、核对 `plan_id` 并回读目标，查不到也不要自动重交。取消查询不会停止原任务或撤销修改。

浏览轨道默认只列轨号和名称。按名查找会带回 `track_ref`，批量编辑可指定 `"fields":["track_ref"]`。

渲染中的状态会给出 `retry_after_ms`，按提示间隔轮询。文件只新建不覆盖，遇到 `OUTPUT_EXISTS` 时换 `stem` 重新预览。连续旋钮显示“分贝”“毫秒”“赫兹”时，可直接传 `-18 dB`、`18 ms`、`12 kHz`。单位不明时，请先核实目标对应的 `value_normalized`，不要猜换算。

给 `marine_fx_list` 传 `project_ref` 和 `fx_ref`，可用 `"names_only":true` 浏览名称，或用 `"search":"freq"` 直接找旋钮。默认每页 32 项，纯名称最多 512 项，详情最多 64 项。详情可加 `"display_at":[0,0.5,1]` 只读查看三个位置的显示值。写入须核对 `param_ref` 和保护条件。档位看 `writable_enum` 和 `full:true` 的选项。

像 `Env 1 Att` 这样的简写没有字面命中时，留意 `suggestions`。最多提示八个候选名称和序号，核对详情后再决定是否调整。

“起音改成 3.5 毫秒，先听一下”可直接用 `value_display="3.5 ms"` 和带取音位置的 `scope.render`。[固定参数试听](mcp-primitives.md#按一组确定的值试听)默认只比较，获准后自动生成原版和第 1 轮。允许写回时要在预览中声明 `apply_selected`，明确选中完成的候选才会改工程。省去 `scope` 的普通编辑获准后直接执行。

要查宿主报告的延迟，可给 FX 树或普通轨参数页加 `"latency":true`。用 `"track_refs":["master"]` 单查主控，或把 `"master"` 和普通轨引用放在同一列表。只读的主控树不提供参数页。实例的 `pdc_samples` 可以是 0，缺失时查 `pdc_unavailable`。设备采样率和工程设置可能不同。容器和子项可能报告同一段延迟，不能相加或据此移动 MIDI。见[读数含义](mcp-lab.md#实例报告延迟)。

换工程或重新绑定后遇到 `STALE_PLUGIN`，用 `marine_project_get` 刷新工程引用，再用 `marine_fx_list` 传当前 `project_ref` 和 `installed={"name_contains":"插件名"}` 获取新的 `plugin_ref`，核对目标轨再预览。遇到 `SESSION_LIMIT` 时先保存需要的回执，再切到 OFF，重新绑定同一工程并选择 ASK。重连后重新查询工程和对象引用，仅预览未完成的工作。

## 排查与卸载

- 找不到 Python 时安装 64 位 Python 3.12 并启用 Python Launcher。设置失败时检查写权限、路径长度和软件包下载连接。要迁移全家桶，请把原包重新解压到新的可写目录，再运行根目录的 `Setup_MCP.cmd` 并更新客户端路径。旧配置中的主题路径和虚拟环境可能仍指向原目录。
- `NOT_BOUND` 时先在正确实例选 READ 或 ASK。`BINDING_CHANGED` 或工具列表未更新时重启该客户端的 MCP 进程。超时或回复不确定时先查询原请求状态，避免重复写入。
- 遇到 `BUSY` 时查询正在执行的任务，原客户端可以用该任务的 `plan_id`、`idempotency_key` 和 `stop: true` 停止它。遇到 `RENDERER_DIALOG_BLOCKED` 时，离线副本已关闭，未导出音频。先看 `details.window_title`。若为 `VST Plug-in Scan`，`details.suspected_plugin` 可能给出正在扫描的插件文件名。请在 REAPER 检查扫描进度、授权提示和缺失媒体，处理后重新预览。
- 停用时选 OFF，并在客户端移除 marine 项。独立版在备份自己的工程和媒体后即可移走。AddOn 退出目标 REAPER 后移除安装的 DLL 和 MarineMCP 目录，恢复原掌机脚本及先前备份。

**开始前**　未保存工程可在停止走带后单独提交 `project.save_first`。当前标签将保存到本机录音目录下全新的 `<stem>/<stem>.rpp`。要指定位置，请先在 REAPER 中手动保存。Master FX 不开放写入。可以使用普通 Mix Bus 轨集中处理，添加发送后检查源轨直通，防止声音叠加。比较推子调整请用 `post_fader` 或 `master`。同轨 `post_fx` 位于推子前。

连接后可按需向 `marine_project_get` 索取操作定义。反馈时附上包型、构建号与最小复现，保留个人配置和工程内容在本机。
