# 版本与来历

## 我手里是哪一份

先看 ZIP 文件名或解压后的顶层目录。中间的 `R` 加 16 位字符标记**一组构建**，最后的 `Full_Win64`、`Theme_Win64`、`AddOn_Win64` 或 `Theme_macOS` 说明平台与用途。把完整文件名和出现问题的具体步骤一起记下来即可。同一版本也可能有不同构建，请同时记下构建号。

已经改过文件夹名字或只保留安装文件时，在目标 REAPER 资源目录的 `Scripts/MarineVSTAGE` 与 `Scripts/MarineMCP` 查找 `MARINE_BUILD.json`。前者随主题安装，后者随扩展安装。全家桶两份都有，`revision` 标记相同构建。用 `Check_MCP.cmd` 时还可以直接读到该次启动的服务版本和协商协议。记录本身不能证明文件之后没有被替换。

| 想知道什么 | 从哪里读 |
|---|---|
| 主题与掌机的产品版本 | Theme 或 Full 的文件名、安装器或 Full 的「从这里开始」。正式版顶栏显示完整版本号。预览版顶栏用 P 标记，省略末尾的零补丁号 |
| MCP 服务的版本 | AddOn 文件名或服务在 `initialize` 中返回的 `serverInfo.version` |
| 此次协商的协议 | 同一次初始化响应的 `protocolVersion`。它与服务版本、Python SDK 版本分别记录 |
| 包是否来自同一套 | 对照同一个 `BUILD.json` 的 `revision`、`packages`、平台和外层 `SHA256SUMS.txt` |
| 某个文件有没有变化 | 按包内 `SHA256SUMS.txt` 比较相对路径和摘要。由包外可信记录确认整包来源 |
| 对应哪一份源码 | 看 `BUILD.json` 的 `source.commit` 和 `source.tree`。不同提交即使树相同也分别留档 |

在 PowerShell 里，`Get-FileHash -LiteralPath '实际的ZIP路径' -Algorithm SHA256` 可查整包摘要。在 Mac 终端输入 `shasum -a 256`，加一个空格，把 ZIP 拖入终端后按回车。需要反馈问题时只提供版本号、构建号、包型和必要的错误信息。连接配置、会话文件和个人工程留在本机。

## 维护下一次更新

1. 在独立工作树中修改 [release_versions.py](../release_versions.py) 顶端的两个常量。按实际变化决定是否分别更新。预览使用 `主.次.补丁-preview.序号`。每次对外交付更新版本号，预览也递增序号。不要把新文件覆盖到已经交付的同名版本上。相同输入重打可得到相同构建号，仍要核对外层摘要。
2. 运行 `python -B release_versions.py --sync`，用 `git diff` 核对预期的标题、服务声明和掌机短号。手工更新面向使用者的变动说明和升级范围。历史文案无需批量替换。单独运行 `python -B release_versions.py` 只检查。遇到文案结构变化，先核对对应位置。
3. 跑 `python -B tests/check_release_versions.py`，检查掌机完整标题与紧凑标题、服务和安装说明。完成实际功能及回归验证后提交。按[构建说明](build.md#验证发行文件)从待交付的干净提交重建。构建与验包都会拒绝版本不一致。生成物及其构建号保留在源码之外。
4. 每次使用全新的输出目录，和整批验收结果一起保存清单。部分平台的本地预览明确标注范围。缺少同源组件时不补进旧模块。工作区 `dist` 只放本次通过验收的交付物。临时构建留在被 Git 忽略的 `build` 下。
