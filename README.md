# MARINE // POCKET STAGE

**REAPER 7 · Windows x64 / macOS · 4.0 Preview**　｜　DJMAX RESPECT V 非官方同人主题

把播放、变速、循环、标记和常用插件放进右下角的像素掌机。左边留给混音台，掌机根据右侧的可用宽度重排按键。

![4.0 实机画面，掌机显示 155.37 BPM、6/8 拍和 REAPER 原生标记](docs/images/mark.png)

[**macOS 独立版**](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.0-preview/MARINE_4.0_Preview_Standalone_macOS.zip)　·　[**Windows 独立版**](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.0-preview/MARINE_4.0_Preview_Standalone_Win64.zip)　·　[Windows 3.1.3 升级](https://github.com/xunxs/Marine-Pocket-Stage/releases/download/v4.0-preview/MARINE_4.0_Preview_Update_3.1.3.zip)　·　[操作指南](docs/guide.md)　·　[校验文件](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/v4.0-preview)

## 选一个包就能开始

请先安装 [REAPER 7](https://www.reaper.fm/download.php)。Mac 请选择 macOS Universal，Windows 请选择 x64。包内不含 REAPER 程序及许可证。

| 使用场景 | 选择 | 怎么打开 |
| --- | --- | --- |
| Mac · Apple 芯片或 Intel | **Standalone macOS** | 完整解压，双击 `Start.command` 打开十轨示例，平时用 `Studio.command`。[Mac 使用说明](docs/macos.md) |
| Windows · 初次使用或旧版试用 | **Standalone Win64** | 完整解压到新的可写目录。双击 `Start.cmd` 打开十轨示例，平时用 `Studio.cmd` |
| Windows · 已在使用 **3.1.3** | **Update 3.1.3** | 先关闭掌机并备份原脚本。将 `Scripts` 合并到独立版的 `Profile` 或当前 REAPER 资源目录，再运行同名动作 |

两个独立版都包含简体中文菜单、启动画面、主题、掌机和示例工程。直接打开原来的 REAPER 即可回到原配置。Windows 升级包附有 `Rollback_3.1.3`，里面的同名 Lua 可用于回退。

**Mac 的显示差异**　掌机支持 Retina、Control 点按与四张走带图，右上角的 ART 菜单可切图和开关播放流光。Mac 使用 REAPER 原生编排区和标尺，可手动拖动混音台分隔线。整幅编排底图、星空标尺与自动移动分隔线由 Windows 专用模块提供。

**Intel Mac 首次启动**　若 REAPER 提示安装 ReWire，掌机本身不依赖这个组件。无需使用 ReWire 时，可以取消该安装。

在 [REAPER 7.86 启动测试](https://github.com/xunxs/Marine-Pocket-Stage/actions/runs/50769926967) 中，macOS 15 的 Apple 芯片和 Intel 测试机均加载了十轨示例与掌机六页。macOS 26 Intel 测试机通过启动器和文件校验，停在 ReWire 安装授权窗口，尚未验证进入工程后的表现。

<details>
<summary>查看 Windows 版编排区、轨道卡片和混音台全景</summary>

![粉紫标尺、半透明编排背景和底部混音台](docs/images/theme-3.1.3.png)

上图展示沿用的 3.1.3 主题布局。4.0 的掌机以本页顶部截图为准。
</details>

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
