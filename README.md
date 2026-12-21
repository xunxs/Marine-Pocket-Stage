# MARINE // POCKET STAGE

**REAPER 7 · Windows x64 / macOS · 4.1 Preview**　｜　DJMAX RESPECT V 非官方同人主题

把播放、变速、循环、标记和常用插件放进右下角的像素掌机。4.1 加入 **Midnight Stage 夜场版**。点掌机上沿的 **DAY / NIGHT** 就能切换两套配色，工程保持打开，录音期间暂时锁定换肤。

![4.1 夜场掌机，右上角 DAY 可切回日版](docs/images/midnight.png)

## 下载

请先安装 [REAPER 7](https://www.reaper.fm/download.php)。Mac 请选择 macOS Universal，Windows 请选择 x64。包内不含 REAPER 程序和许可证。

**已经导入皮肤却没有掌机？** 选 **Native**，可直接补齐主题、脚本和素材，保留自己的插件、语言和工作区。Windows 版还包含编排背景和标尺模块。

| 系统 | 装进日常 REAPER | 单独试用预设布局 | 升级旧独立版 |
| --- | --- | --- | --- |
| Windows x64 | [Native 完整安装](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.1-preview/MARINE_4.1_Preview_Native_Win64.zip) | [Standalone 独立版](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.1-preview/MARINE_4.1_Preview_Standalone_Win64.zip) | [Update · 3.1.3 或 4.0](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.1-preview/MARINE_4.1_Preview_Update_Win64.zip) |
| macOS · Apple 芯片和 Intel | [Native 完整安装](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.1-preview/MARINE_4.1_Preview_Native_macOS.zip) | [Standalone 独立版](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.1-preview/MARINE_4.1_Preview_Standalone_macOS.zip) | [Update · 4.0](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.1-preview/MARINE_4.1_Preview_Update_macOS.zip) |

**Native 安装**　完整解压 ZIP，保留 `Install.lua` 旁边的 `REAPER` 文件夹。停止播放，关闭已打开的掌机。在动作列表点 **新建动作 → 加载 ReaScript**，选择 `Install.lua` 后点 **运行**。选“是”可让掌机随 MARINE 主题启动。具体步骤和回退方法见[安装到日常 REAPER](docs/native.md)。

**4.1 夜场主题更新**　[下载 MarinePocketStage_Night.ReaperThemeZip](https://raw.githubusercontent.com/xunxs/Marine-Pocket-Stage/main/themes/MarinePocketStage_Night.ReaperThemeZip) · [查看轨道卡片](docs/images/night-tracks.png)

单个主题文件只更新外观，不含掌机脚本。**Native 已包含这次更新。** 使用原版 4.1 Standalone 或 Update 的用户可切到 **DAY**，备份并替换独立版 `Profile/ColorThemes/` 中的同名文件，再点 **NIGHT**。保留文件原名，无需解压。新版加强轨道色辨识度，居中显示轨名和按钮文字，并提亮爱心推子下的音量滑槽和 0 dB 刻度。

**独立版**　完整解压到新目录。从 Start 打开十轨示例，日常工作用 Studio。Windows 双击 .cmd 文件，Mac 双击 .command 文件。首次打开默认夜场，原有 REAPER 配置独立保留。

**升级包**　先保存工作，退出对应独立版并备份。按[升级说明](docs/upgrade.md)合并文件，保留原配置。打开后若仍是日版，点 **NIGHT**。请勿整目录替换 Profile，或覆盖自己定制的启动脚本。

[Windows 说明](docs/windows.md) · [Mac 说明](docs/macos.md) · [掌机操作](docs/guide.md) · [发行说明与校验文件](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/v4.1-preview) · [旧版 4.0](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/v4.0-preview)

## 两套配色，同一套操作

![Windows 夜场实机，深靛工具栏、马林编排背景、轨道卡片和底部混音台](docs/images/midnight-workspace.png)

| DAY · 奶油日版 | NIGHT · Midnight Stage |
| --- | --- |
| ![日版总线与选中轨道](docs/images/day-portraits.png) | ![夜版总线与选中轨道共用持麦侧脸](docs/images/midnight-portraits.png) |

- 保留左屏动画与 HERO 图库。取消跟拍闪黄的外框，夜场羽翼中间的心保持灰紫色，播放键稳定显示薄荷色。BEAT 拍点仅在悬停时高亮，当前拍位看 BAR 数字。
- Windows 夜场底图默认 10%。点 **BG** 可选 6%、10%、15% 或关闭。独立版预设深色原生菜单，菜单不随日夜按钮切换。原生深色选项改变后需重启一次 REAPER。自绘插件的配色取决于插件自身。
- Mac 使用原生编排区和标尺，手动拖动混音台分隔线。夜版点 **GLOW** 开关静态玻璃高光，日版点 **ART** 换图。若首次启动询问是否安装 ReWire，无需使用时可取消。
- Windows 版已在 REAPER 7.86 中实测。Mac 版的日夜切换、六页交互与 Retina 布局已通过模拟测试，4.1 尚未在 Mac 版 REAPER 中实测。

## 试着改一段鼓

1. 双击黄色 **BPM** 数字，输入 `155.37`，按回车。按住小数点左侧上下拖，每步调整 1 BPM。按住右侧拖，每步调整 0.01 BPM。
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

[构建与测试](docs/build.md) · [Lua 掌机](src/panel) · [主题生成器](src/theme) · [Windows 背景模块](src/canvas) · [反馈问题](https://github.com/xunxs/Marine-Pocket-Stage/issues)

GitHub 的 Source code 压缩包供开发使用。完整运行素材、语言包、编译好的模块和示例工程随 Standalone 发布。反馈显示问题时，请提供 REAPER 版本、屏幕分辨率、系统缩放比例和局部截图，避免上传个人配置或未发布的工程。

## 致谢

灵感来自 DJMAX RESPECT V · V STAGE · MARINE，曲目为 Miiro 的《To. Jealousy (feat. uyu)》。相关角色、画面与动画归 NEOWIZ、DJMAX Entertainment 及相应创作者所有。简体中文语言包由王洛木制作，保留原署名和说明，请勿售卖语言包。本项目为同人作品，与官方无隶属关系。
