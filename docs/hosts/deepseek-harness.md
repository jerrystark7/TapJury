# TapJury × DeepSeek Harness 接入说明

> **状态声明：接入说明已准备，各宿主实际调用尚未逐一实测/未验收。**
>
> - **已准备**：统一 CLI（`tapjury run/retest/report/handle/stop/status`）、Agent Skill 源文件 `skills/tapjury/SKILL.md`、本接入说明与可复制安装/撤销命令。
> - **已在本仓库验证（仅限单元测试，非实机/非宿主实测）**：CLI `--version`/`--help`、子命令参数与退出码行为由 `tests/cli/**` 使用假执行器、假模型、假报告构建器与真实核心 runner 验证；`uv run pytest tests/cli -q` 通过不代表真实 Chrome、真实模型或 DeepSeek Harness 宿主已验收。
> - **未验证/未验收**：DeepSeek Harness 宿主对 `.agents/skills/` 的自动发现与触发、Harness 在真实会话中按本 Skill 调用 CLI、符号链接安装兼容性、真实 Chrome + 真实模型的端到端 CLI 验收（待 T-004 `tapjury.web` 与 T-006 `tapjury.report.build` 合入后补跑）。每个宿主的实际调用需单独实测并留记录后才可宣称验收。

## 1. 统一 CLI 调用方式

在 TapJury 仓库根目录使用 `uv run tapjury ...`；若执行环境已安装 TapJury 命令，则直接使用 `tapjury ...`。默认 `--runs-dir` 为当前工作目录下的 `.tapjury/runs`，跨项目调用时建议显式指定 `--runs-dir`。

```sh
uv run tapjury --version
uv run tapjury --help

uv run tapjury run --plan <plan.json> [--runs-dir DIR] [--run-id ID] [--max-steps N] [--json]
uv run tapjury retest --run <原 run 目录> --case <case_id> [--case <case_id> ...] \
  --target-version <VER> [--entry URL] [--runs-dir DIR] [--run-id ID] [--max-steps N] [--json]
uv run tapjury report --run <run 目录> [--json]
uv run tapjury handle --run <run 目录> --issue <I-01|U-01> [--undo] [--json]
uv run tapjury stop   --run <run 目录> [--case <case_id>] [--json]
uv run tapjury status --run <run 目录> [--json]
```

- 退出码（`run`/`retest`）：`0` 全部必测 PASS；`1` 至少一个必测 FAIL；`2` 无 FAIL 但有 BLOCKED/NOT_RUN；`3` 用法/计划/配置错误；`4` 运行期基础设施错误（含报告无法生成）。
- `--json` 在 `run`/`retest` 完成后输出摘要字段：`run_id`、`run_dir`、`report_json`、`report_md`、`counts`、`exit_code`。
- 真实行为与判据以 `report.json` 为准；`skills/tapjury/SKILL.md` 指导 Agent 按退出码、报告与 `comparison` 行动。模拟、Mock、dry-run、AI 自述均不能算实机通过。

## 2. Skill 源文件与安装位置

- 源文件：本仓库 `skills/tapjury/SKILL.md`。
- DeepSeek Harness 项目内安装路径：`<project>/.agents/skills/tapjury/SKILL.md`（即 Skill 目录 `.agents/skills/tapjury/`）。

### 2.1 复制安装（推荐，最易撤销）

在**目标项目根目录**执行（先把 `TAPJURY_HOME` 改为本仓库检出目录的绝对路径）：

```sh
TAPJURY_HOME="/path/to/TapJury"   # 修改为 TapJury 仓库检出目录
DEST=".agents/skills/tapjury"

if [ -e "$DEST" ] || [ -L "$DEST" ]; then
  echo "已存在 $DEST，未覆盖。请让用户选择：先备份再安装、手动合并，或取消安装。"
else
  mkdir -p "$(dirname "$DEST")"
  cp -R "$TAPJURY_HOME/skills/tapjury" "$DEST"
  echo "已安装到 $DEST"
fi
```

撤销：

```sh
DEST=".agents/skills/tapjury"
if [ -L "$DEST" ]; then
  rm "$DEST"
elif [ -d "$DEST" ]; then
  rm -rf "$DEST"
fi
```

> 撤销只删除安装到项目的 skill 副本；若复制后你手动修改过该目录，先在删除前备份。安装前已存在的同名 skill 本流程从未覆盖。

### 2.2 符号链接安装（与源文件同步，撤销只删链接）

```sh
TAPJURY_HOME="/path/to/TapJury"   # 修改为 TapJury 仓库检出目录
DEST=".agents/skills/tapjury"

if [ -e "$DEST" ] || [ -L "$DEST" ]; then
  echo "已存在 $DEST，未覆盖。请让用户选择：先备份再安装、手动合并，或取消安装。"
else
  mkdir -p "$(dirname "$DEST")"
  ln -s "$TAPJURY_HOME/skills/tapjury" "$DEST"
  echo "已链接到 $DEST"
fi
```

撤销：

```sh
DEST=".agents/skills/tapjury"
if [ -L "$DEST" ]; then
  rm "$DEST"          # 只删除符号链接本身，不删除 TapJury 源文件
elif [ -d "$DEST" ]; then
  echo "$DEST 不是符号链接；确认内容与归属后再手动处理"
fi
```

注意：不要对符号链接使用带尾斜杠的 `rm -rf "$DEST/"`。若目标路径已存在同名目录/链接，上述脚本只提示、不静默覆盖；如需替换，先经用户确认并备份，例如：

```sh
# 经用户明确同意后备份（示例）
mv "$DEST" "$DEST.bak-$(date +%Y%m%d%H%M%S)"
```

### 2.3 读取方式

DeepSeek Harness 是否自动读取 `.agents/skills/tapjury/SKILL.md` 取决于宿主版本与配置；**尚未在 DeepSeek Harness 中实测**。若未自动触发，在任务提示中明确要求 Agent：“先读取本项目 `.agents/skills/tapjury/SKILL.md` 并按其流程使用 `tapjury` CLI”。

### 2.4 可选：项目交付规则样例（选择加入，不强制）

以下片段**仅在用户明确同意后**追加到项目自己的规则/交付约定文件（以该 Harness 版本实际支持的项目规则机制为准），不是安装脚本的一部分，也不会由本仓库自动写入用户项目。**自动触发仍依赖 DeepSeek Harness 对 skill/规则的支持，尚未在 DeepSeek Harness 实测。**

```markdown
## TapJury（可选规则样例）
当用户要求用 TapJury 测试本地产品、查看 TapJury 报告或复测修复时：
1. 先读取本项目的 `.agents/skills/tapjury/SKILL.md` 并遵循其中流程。
2. 顺序：确认范围 → `tapjury run` → 读取退出码与 report.json 的 PASS/FAIL/BLOCKED/NOT_RUN 与证据 → 获得明确修复授权后才修改被测产品 → `tapjury retest` 同一 case_id → 读取 comparison 汇报。
3. 只把真实 Chrome 与真实模型产生的实机证据当作通过依据；模拟、Mock、dry-run、测试替身与 AI 自述不算通过。
4. 不覆盖或改动项目已有规则；范围仅限本地测试环境与合成测试数据。
```

## 3. 验证清单

- [ ] `uv run tapjury --version` 输出 `tapjury 0.1.0`。
- [ ] `uv run tapjury --help` 列出 `run`、`retest`、`report`、`handle`、`stop`、`status`。
- [ ] Skill 已安装到 `<project>/.agents/skills/tapjury/SKILL.md`；内容与 `TAPJURY_HOME/skills/tapjury/SKILL.md` 一致（复制安装可用 `shasum -a 256` 比对；符号链接可用 `readlink .agents/skills/tapjury` 确认）。
- [ ] 安装前若已存在同名 skill，已由用户选择备份/合并/取消，未静默覆盖。
- [ ] 撤销命令只移除本次安装的副本或链接，重新安装可恢复；源仓库文件不受影响。
- [ ] `uv run pytest tests/cli -q` 通过（**仅为单元测试/非实机证据**，不得据此宣称 DeepSeek Harness 宿主或实机验收）。
- [ ] 在真实 DeepSeek Harness 会话中人工验证 skill 是否被自动发现/触发，以及是否按 Skill 调用 CLI 并正确读取报告；**当前尚未执行，待补测并记录**。
- [ ] 真实 Chrome + 真实模型的端到端 CLI 验收待 T-004/T-006 合入后补跑，并另行记录。

## 4. 当前未验证与遗留

- DeepSeek Harness 宿主内的实际 Skill 加载、自动触发与 CLI 调用尚未实测/未验收；本页只准备接入说明。
- 该 Harness 的具体项目规则文件位置与自动加载规则未在本次验证中确认；请以实际 Harness 版本文档为准，且不得覆盖用户已有规则。
- 符号链接在受权限限制环境中的行为未验证，优先使用复制安装。
- `tapjury.web.WebExecutor`（T-004）与 `tapjury.report.build`（T-006）合入前，真实运行端到端不可执行；缺失时 CLI 会明确报错并返回 3/4，不构成成功。
