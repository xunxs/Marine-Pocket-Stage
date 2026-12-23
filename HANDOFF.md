# 接手 MARINE // Pocket Stage

4.9.2 预览版对应标签 `v4.9.2-preview`。[操作图解](docs/guide.md) · [构建和验证](docs/build.md)

Windows 独立扩展 MARINE MCP 1.0.0 对应标签 `mcp-v1.0.0`。见[安装与权限](docs/mcp.md)、[接口与回归记录](docs/mcp-lab.md)、[开发方向](docs/mcp-architecture.md)及[打包](docs/build.md#构建-marine-mcp)。主题与扩展分开发版，基础主题不依赖 MCP。

先看 [TODO](TODO.md) 的验收记录。复制下面一段给接手的模型，把首行的任务编号换成待处理的一项。

```text
只处理 TODO.md 的 <任务编号>，完成后停在该任务。
仓库 https://github.com/xunxs/Marine-Pocket-Stage.git
主分支 main，4.9 开发版源码基线 6709b1f86ab2e60d050b92c38d6724fb7ce62076。基线用于核对历史，开发从包含 TODO 的最新 main 开始。

没有工作副本就克隆上面的仓库。先用 git remote -v 和 git status -sb 核对现状，再 git fetch origin。已有对应任务分支就接着做，新任务从 origin/main 建 work/<小写编号> 分支。并行工作用独立 worktree，保留所有已有改动。
读 TODO.md 开头的通用约定，用 rg -A 3 '^### 任务编号 ' TODO.md 提取本卡（替换任务编号），核对前置任务。只查相关源码和测试。先复现或补测试，再实现和验证。保留日夜风格、既有快捷键和可撤销行为。只在隔离副本中测工程。
完成后勾选本卡，只暂存本任务文件及对应差异，做一次本地提交，标题以任务编号开头。不要自行推送、合并、发版或改日常安装。
用中文简报分支、提交哈希、改动、已跑测试、未验证项和下一步。验收有缺口就保留未勾选状态。无需复述整份规划。
```

## 快速取卡

在仓库根目录执行。第二行只输出指定任务。若已有本地仓库，先确认 `origin` 指向上面的项目。

```powershell
$id = 'S01'
rg -A 3 "^### $id " TODO.md
```

## 多人同时工作

首次执行可从主仓库创建独立目录。以下命令以 S01 为例，已有任务分支时先用 `git worktree list` 找到原目录。

```powershell
git fetch origin
if ($LASTEXITCODE -ne 0) { throw '未能更新远端引用' }
git merge-base --is-ancestor 6709b1f origin/main
if ($LASTEXITCODE -ne 0) { throw '请核对 4.9 基线' }
git worktree add -b work/s01 ../Marine-s01 origin/main
if ($LASTEXITCODE -ne 0) { throw '请检查已有分支和工作目录' }
Set-Location ../Marine-s01
git status -sb
```

核对历史时，`git merge-base` 退出码为 0 表示包含基线。若不包含，先检查远端、浅克隆深度和分支。交接时传递任务分支与实际提交哈希。跨机器接力需先将该分支推到双方可访问的远端，或传递提交补丁。

[查看任务清单](TODO.md) · [构建与测试](docs/build.md) · [掌机使用指南](docs/guide.md)
