# MARINE // POCKET STAGE

**REAPER 7 · Windows x64 / macOS · 4.6 Preview**　｜　DJMAX RESPECT V 非官方同人主题

把播放、变速、循环、标记和常用插件放进右下角的像素掌机。4.6 重新设计了日夜钢琴窗，让选中音符、量化落点和 CC 曲线更容易辨认。点掌机上沿的 **DAY / NIGHT** 就能切换两套配色，工程保持打开，录音期间暂时锁定换肤。

![4.3 夜场掌机，48 轨工程的轨道列表、插件链和发送](docs/images/deck-43.png)

[下载安装包](#下载) · [日间钢琴窗](docs/images/piano-46-day.png) · [夜间钢琴窗](docs/images/piano-46-night.png)

## 钢琴窗与量化网格

| 日间 · 莓红选中 | 夜间 · 香槟色选中 |
| --- | --- |
| ![日间钢琴窗与 CC 曲线](docs/images/piano-46-day.png) | ![夜间钢琴窗与 CC 曲线](docs/images/piano-46-night.png) |

在 MIDI 编辑器底部选择**颜色映射 → 力度**，即可看到上图的配色。小节、拍和细分线分成三档，力度、调制轮和弯音通道与音符对齐。以 4/4 拍为例，网格选 `1/16` 时每拍 4 格，十六分三连音每拍 6 格，`1/32` 每拍 8 格。若当前网格为 `1`，每小节只有一格。横向放大可以看清密集的细分线。

[钢琴窗设置与自定义色图](docs/guide.md#钢琴窗与量化网格)

## 收起掌机，留住壁纸

Windows 按 **Ctrl + Shift + P**，Mac 按 **⌘ + Shift + P**。按一次收起掌机，再按一次唤回。关闭停靠标签、点掌机右上角的 × 或在掌机获得焦点时按 Esc，也会收起窗口。输入 BPM 时，Esc 先取消编辑。

收起后，动画、示波器和掌机控件停止刷新，编排区壁纸仍跟随日夜主题。想彻底退出时，先唤回掌机，按住 Shift 点击掌机画面内右上角的 ×。只想关壁纸时，在 **BG** 菜单关闭背景。

快捷键随 REAPER 启动时加载。已有同键绑定时，打开主动作列表搜索 `MARINE: Show/hide Pocket Stage`，可自行改键。若找不到此动作，请确认已合并 UserPlugins 并重启。也可运行 `MARINE_VSTAGE_Panel.lua` 重新打开掌机。

## 下载

请先安装 [REAPER 7](https://www.reaper.fm/download.php)。Mac 请选择 macOS Universal，Windows 请选择 x64。包内不含 REAPER 程序和许可证。

**已经导入皮肤却没有掌机？** 选 **Native**，可直接补齐主题、脚本和素材，保留自己的插件、语言和工作区。

**编排区壁纸**　两平台的三个安装包均带 4 张日间图和 1 张夜景图。使用 MARINE 主题时，打开掌机，点上沿 **BG** 选择底图和透明度。单独导入主题文件不会加载壁纸。

**从 4.5 升级**　日常 REAPER 请重跑 4.6 Native 的 `Install.lua`，保存工作并重启 REAPER 一次。旧独立版请退出后备份并合并 4.6 Update 的 `Profile`，从原目录启动。Mac 壁纸扩展目前为实验功能，详见 [Mac 说明](docs/macos.md)。

[另存五张原尺寸壁纸](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.6-preview/MARINE_4.6_Preview_Wallpapers.zip) · [缺图时如何恢复](docs/wallpapers.md)

| 系统 | 装进日常 REAPER | 单独试用预设布局 | 升级旧独立版 |
| --- | --- | --- | --- |
| Windows x64 | [Native 完整安装](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.6-preview/MARINE_4.6_Preview_Native_Win64.zip) | [Standalone 独立版](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.6-preview/MARINE_4.6_Preview_Standalone_Win64.zip) | [Update · 3.1.3 / 4.0 / 4.1 / 4.2 / 4.3 / 4.4 / 4.5](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.6-preview/MARINE_4.6_Preview_Update_Win64.zip) |
| macOS · Apple 芯片和 Intel | [Native 完整安装](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.6-preview/MARINE_4.6_Preview_Native_macOS.zip) | [Standalone 独立版](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.6-preview/MARINE_4.6_Preview_Standalone_macOS.zip) | [Update · 4.0 / 4.1 / 4.2 / 4.3 / 4.4 / 4.5](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.6-preview/MARINE_4.6_Preview_Update_macOS.zip) |

**Native 安装**　完整解压 ZIP，保留 `Install.lua` 旁边的 `REAPER` 文件夹。停止播放，退出已打开的掌机（4.5 起按住 Shift 点掌机画面内的 ×）。在动作列表点 **新建动作 → 加载 ReaScript**，选择 `Install.lua` 后点 **运行**。选“是”可让掌机随 MARINE 主题启动。具体步骤和回退方法见[安装到日常 REAPER](docs/native.md)。

**只换外观**　[日间主题](https://raw.githubusercontent.com/xunxs/Marine-Pocket-Stage/main/themes/MarinePocketStage.ReaperThemeZip) · [夜间主题](https://raw.githubusercontent.com/xunxs/Marine-Pocket-Stage/main/themes/MarinePocketStage_Night.ReaperThemeZip) · [轨道卡片](docs/images/night-tracks.png)

两份主题文件含分段电平、相互错开的插件状态色块与插件名。夜版还包含自适应的原生走带插画。需要新版掌机的用户请下载上表的完整安装包或独立版升级包。已有 Native 版可退出掌机后再次运行新版 Native 的 `Install.lua`。

**独立版**　完整解压到新目录。从 Start 打开十轨示例，日常工作用 Studio。Windows 双击 .cmd 文件，Mac 双击 .command 文件。首次打开默认夜场，原有 REAPER 配置独立保留。

**升级包**　先保存工作，退出对应独立版并备份。按[升级说明](docs/upgrade.md)合并文件，保留原配置。打开后若仍是日版，点 **NIGHT**。请勿整目录替换 Profile，或覆盖自己定制的启动脚本。

[Windows 说明](docs/windows.md) · [Mac 说明](docs/macos.md) · [掌机操作](docs/guide.md) · [发行说明与校验文件](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/v4.6-preview) · [旧版 4.5](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/v4.5-preview) · [旧版 4.4](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/v4.4-preview) · [旧版 4.3](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/v4.3-preview) · [旧版 4.2](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/v4.2-preview) · [旧版 4.1](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/v4.1-preview) · [旧版 4.0](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/v4.0-preview)

## 把混音台拉高

轨名、总线头像和按钮留在卡片顶部。拉高混音台后，插件和发送列表出现在声像旋钮与推子之间。列表高度有上限，长链可以滚动。空间不足时收起列表，仍能通过 FX 和 I/O 按钮打开。

左右声道各有一列 24 格灯条，薄荷青逐渐过渡到香槟金。顶部粉色表示削波，电平和峰值保持由 REAPER 控制。总线的 RMS 条保留连续色带。

![4.4 夜场电平与总线刻度](docs/images/meters-44.png)

[日版电平与插件名](docs/images/meters-44-day.png) · [夜场长插件链](docs/images/mixer-44.png)

原生走带的右侧会根据可用宽度显示星轨、徽标和马林侧脸。空间不足时先收起装饰，给播放控件留位置。

![4.4 夜场走带](docs/images/transport-44.png)

## 在宽调音台里找轨道、乐器和采样

右侧掌机足够宽，且下方能放下至少三行时，列表上沿会显示以下操作。紧凑布局保留原来的走带和六个页签。

- **TRACKS** 点 **FIND** 搜索轨名，输入 `#32` 或用 **GO** 跳到第 32 轨。点页码跳页。按住 Shift 点另一轨即可跨页多选，筛选时只选中结果里的轨道。
- **FX CHAIN** 点 **BROWSE** 打开已安装插件列表。**INST** 筛选标记为乐器的插件，**FIND** 按名称搜索，**+ ADD** 只加到掌机显示的那一轨。录音期间禁止添加。**CHAIN** 返回效果链。
- **ROUTING** 点 **MEDIA** 打开 REAPER 媒体资源管理器，搜索、试听或拖入采样。

[查看日间掌机筛选人声轨道的效果](docs/images/deck-43-day.png) · [完整操作说明](docs/guide.md)

截图用 48 轨测试工程演示翻页和筛选，插件名为布局示例。独立版仍附十轨工程。

## 两套配色，同一套操作

![Windows 夜场实机，深靛工具栏、马林编排背景、轨道卡片和底部混音台](docs/images/midnight-workspace.png)

| DAY · 奶油日版 | NIGHT · Midnight Stage |
| --- | --- |
| ![日版总线与选中轨道](docs/images/day-portraits.png) | ![夜版总线与选中轨道共用持麦侧脸](docs/images/midnight-portraits.png) |

- 保留左屏动画与 HERO 图库。取消跟拍闪黄的外框，夜场羽翼中间的心保持灰紫色，播放键稳定显示薄荷色。BEAT 拍点仅在悬停时高亮，当前拍位看 BAR 数字。
- Windows 夜场底图默认 10%。点 **BG** 可选 6%、10%、15% 或关闭。独立版预设深色原生菜单，菜单不随日夜按钮切换。原生深色选项改变后需重启一次 REAPER。自绘插件的配色取决于插件自身。
- Mac 版保留原生标尺，手动拖动混音台分隔线。扩展未加载时仍可使用 **GLOW** 和 **ART**。首次启动询问是否安装 ReWire 时可按需选择。
- Windows 版已在 REAPER 7.86 中实测。Mac 壁纸扩展在 Apple 芯片和 Intel 的 Cocoa 测试窗口通过了绘制、遮挡、点击穿透和尺寸变化测试。4.6 尚未在 Mac 版 REAPER 中实测。

## 试着改一段鼓

1. 双击 **BPM** 数字，输入 `155.37`，按回车。按住小数点左侧上下拖，每步调整 1 BPM。按住右侧拖，每步调整 0.01 BPM。
2. 点 **BEAT** 选择拍号，点拍灯跳到对应位置。切到 **LOOP**，选 `4` 循环四小节，点 `NEXT` 向后移动四小节。
3. 听到需要处理的地方，右击 **+ MARK** 写下标记名。点击 **ALL** 浏览时间线标记，按住 Shift 点击某一行，提前两小节开始试听。

![窄屏下的 LOOP 四小节循环](docs/images/loop.png)

| 掌机页签 | 常用操作 |
| --- | --- |
| VU | 查看总线峰值和当前轨波形，复位削波提示 |
| LOOP | 循环 1、2、4、8、16 小节或选中对象，恢复上次范围 |
| FAV | 收藏五条常用轨道，锁定掌机控制对象 |
| FX | 打开、旁通或收藏效果器，按住 DRY 试听干声 |
| MARK | 按名称或编号搜索标记，定位、改名、删除 |
| USER | 把八个 REAPER 主区动作绑定到快捷键位 |

![FX 页面，当前轨已加载 ReaEQ 和 ReaComp](docs/images/fx.png)

**编辑提示**　MARK 与工程共用原生标记，删除会同步到时间线。DRY 会临时旁通当前轨的效果链，保存或渲染前请先松开。试用时建议将示例另存为新工程。

## 源码与反馈

[构建与测试](docs/build.md) · [Lua 掌机](src/panel) · [主题生成器](src/theme) · [Windows 背景模块](src/canvas) · [Mac 壁纸扩展](src/macos/MarineCanvas.mm) · [反馈问题](https://github.com/xunxs/Marine-Pocket-Stage/issues)

GitHub 的 Source code 压缩包供开发使用。完整运行素材、语言包、编译好的模块和示例工程随 Standalone 发布。反馈显示问题时，请提供 REAPER 版本、屏幕分辨率、系统缩放比例和局部截图，避免上传个人配置或未发布的工程。

## 致谢

灵感来自 DJMAX RESPECT V · V STAGE · MARINE，曲目为 Miiro 的《To. Jealousy (feat. uyu)》。相关角色、画面与动画归 NEOWIZ、DJMAX Entertainment 及相应创作者所有。简体中文语言包由王洛木制作，保留原署名和说明，请勿售卖语言包。本项目为同人作品，与官方无隶属关系。
