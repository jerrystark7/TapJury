---
name: tapjury
description: 当用户要求用 TapJury 对本地产品做 AI 用户试用、查看 TapJury 运行结果/报告、或对已修复问题进行同 case_id 复测时使用。通过统一 CLI 执行 run/retest/report/handle/stop/status，并以退出码和 report.json 中的 PASS/FAIL/BLOCKED/NOT_RUN、证据与 comparison 为唯一依据。
---

# TapJury 使用指南（Coding Agent）

TapJury 用多个独立的 AI 用户在**真实界面**上尝试完成自然语言任务，并由独立判定器按验收判据与轨迹证据给出结论。CLI 承载实际行为；本 Skill 只指导你如何安全地调用 CLI、读取结果、在获得授权后复测并汇报。

## 何时使用

- 用户要求对本地 Web 产品运行 TapJury 试用，或让你准备/执行计划（`plan.json`）。
- 用户让你查看某个 TapJury 运行目录的报告，找出仍失败、受阻或未测的任务。
- 用户已授权修复某个问题，需要按原 `case_id` 复测并对比修复前后证据。
- 用户要求重新生成报告、勾选/取消问题已处理状态、停止运行中的试用或查看运行状态。

## 前提与安全边界（必须先确认）

1. **只用于本地测试环境与合成测试数据。** 计划必须是 `safety.environment=local`、入口为回环地址（`localhost`/`127.0.0.1`/`::1`，除非计划显式 `safety.allow_remote=true`）、`allow_irreversible=false`。禁止对生产环境、真实账号或不可逆操作发起试用。
2. **TapJury 不修改被测产品。** 只有用户给出**明确修复授权**后，你才能改动被测产品代码；试用授权本身不包含修复权限。范围变化需重新确认。
3. **信息隔离。** 不要把验收判据（`acceptance`）、证据检查点（`evidence_required`）、版本缺陷提示、源码、历史报告或答案传给操作用户；这些只由判定器使用。你只需按计划调用 CLI。
4. **不伪造证据。** 没有真实运行与可追溯证据时，明确说明缺失，不得宣称试用成功或问题已解决。

## 统一 CLI

在 TapJury 仓库根目录用 `uv run tapjury ...`；若目标环境已安装 TapJury 可执行文件，也可直接 `tapjury ...`。默认 `--runs-dir` 为当前工作目录下的 `.tapjury/runs`，跨项目调用时建议显式传入 `--runs-dir`。

```sh
# 运行计划（默认 --runs-dir .tapjury/runs，默认 --max-steps 20）
uv run tapjury run --plan <plan.json> [--runs-dir DIR] [--run-id ID] [--max-steps N] [--json]

# 复测原运行中的必测 case（可重复 --case；原运行目录不被修改）
uv run tapjury retest --run <原 run 目录> --case <case_id> [--case <case_id> ...] \
  --target-version <VER> [--entry URL] [--runs-dir DIR] [--run-id ID] [--max-steps N] [--json]

# 仅重建报告 / 更新已处理勾选 / 停止控制 / 只读状态
uv run tapjury report --run <run 目录> [--json]
uv run tapjury handle --run <run 目录> --issue <I-01|U-01> [--undo] [--json]
uv run tapjury stop   --run <run 目录> [--case <case_id>] [--json]
uv run tapjury status --run <run 目录> [--json]

uv run tapjury --version
uv run tapjury --help
```

退出码（`run` 与 `retest`）：

| 退出码 | 含义 | 你的处理 |
| --- | --- | --- |
| `0` | 全部必测 PASS | 逐项核对证据后汇报通过；不得外推到未测平台或未复测任务 |
| `1` | 至少一个必测 FAIL | 读取 `report.json` 的 `issues`、受影响 case 与证据，列出待修项；未获授权不得修改产品 |
| `2` | 没有 FAIL，但至少一个 BLOCKED 或 NOT_RUN（含模型不可用、停止导致未完成） | 读取 `needs_retest` 与缺失条件，说明恢复/启动条件；不得当作通过 |
| `3` | 用法/计划/配置错误（含平台未支持、目录已存在、无效计划、原运行不完整） | 修正计划/参数/条件后重试，不修改原运行目录绕过校验 |
| `4` | 运行期基础设施错误（崩溃、报告无法生成等；报告可能不完整） | 如实说明失败与缺口；修复环境（例如缺失 `tapjury.report.build`）后再试，不宣称成功 |

`--json` 在 `run`/`retest` 成功执行后输出机器可读摘要：`run_id`、`run_dir`、`report_json`、`report_md`、`counts`、`exit_code`。无论是否使用 `--json`，都应以 `report.json` 的事实为准。

## 标准流程

### 1. 确认范围

- 读取并核对计划：产品、版本标签、平台、入口、必测（`must`）与探索（`explore`，默认不运行、不计入必测分母）case、用户与合成起始资料。
- 若用户尚未提供计划，先按 `docs/contracts.md` §2 准备 `plan.json` 并让用户确认必测范围。计划 `target.version` 只用不透明标签（如 A/B/C），不得写“缺陷版”等性质。
- 当前 v0.1 仅支持 `platform=web`；桌面/Android/iOS 会被拒绝（退出码 3），不得用模拟或替换手段假装支持。

### 2. 运行试用

```sh
uv run tapjury run --plan <plan.json> --runs-dir <runs_dir> --json
```

记录退出码、`run_id`、`run_dir`、`report_json`、`report_md` 与 `counts`。若退出码为 3 或 4，先排查配置/环境/报告模块问题，不要继续基于不存在的报告下结论。

### 3. 按 `report.json` 读取结论与证据

先核对产品、版本、平台与范围（`cases`、`scope`），再逐项读取：

- **FAIL**：进入待修列表。读取 `issues[]`（`id`、`priority`、`category`、`title`、`impact`、`expected`、`actual`、`fix_goal`、`repro_steps`、`evidence`、`affected_cases`、`affected_users`、`status`）以及相关 `cases[].result`、`reason`、`evidence`。引用证据编号（如 `E02`）与 `evidence[]` 中相对运行目录的路径/摘要；截图缺失或标注“证据不可用”时如实说明。
- **BLOCKED**：进入 `needs_retest.blocked`，向用户说明缺失条件与恢复条件；这不是产品缺陷，也不是通过。
- **NOT_RUN**：进入 `needs_retest.not_run`，说明未启动原因与启动条件。
- **PASS**：可追到 `evidence[]` 中对应检查点的步骤记录；汇报时引用证据编号，不只说“通过”。
- 核对计数：`pass + fail + blocked + not_run = must_total`；`attempted = pass + fail + blocked`；`conclusive = pass + fail`。不要把不同轮次结果拼成一轮全通过。
- 查看 `platform_support`：只有被测平台标记 `tested_in_this_run`，其余一律 `not_verified`；Web 结论不扩展到桌面/移动。
- `handled` / 勾选只表示“已处理”，不改变 `result` 或 `status`；未经复测，任何勾选都不能把 FAIL 改成 PASS。

### 4. 汇报并等待修复授权

向用户说明：哪些任务 FAIL、对应用户影响、证据编号与本地报告位置、哪些只是 BLOCKED/NOT_RUN。**没有明确修复授权时停在建议与复测方法，不修改被测产品。**

### 5. 获授权后修复并复测

1. 仅在用户明确授权范围内修改被测产品；保持原任务本义、角色、测试资料与验收判据不变。
2. 使用原运行目录与相同 `case_id` 发起复测（原运行目录只读，不会修改其任何文件）：

```sh
uv run tapjury retest --run <原 run 目录> --case <case_id> --target-version <新版本标签> \
  [--entry <URL>] --runs-dir <runs_dir> --json
```

复测会生成**新的运行目录**：派生计划只保留选中的 must case、`plan_id` 加 `-retest`、`target.version` 换为新标签（`--entry` 可选覆盖），并在新 `run.json.retest_of` 记录原 `run_id`、`case_ids` 与 `target_version_from`。

### 6. 读取 `comparison` 并逐项汇报

读取新运行 `report.json` 的 `comparison`（每项对应一个复测 case）：

- `verified_resolved`：本次 PASS。若原问题还关联其他未复测的失败 case，注意 `note` 中的“已验证 1/N，另 N-1 项仍待复测”，不得宣称整项问题已全部解决。
- `still_failing`：本次仍 FAIL，保留前后证据，回到失败细节继续处理。
- `unverified`：本次 BLOCKED/NOT_RUN，修复效果未确认，保留前次失败并列出恢复/启动条件。
- 对照 `evidence_before` 与 `evidence_after`、`original_result` 与 `current_result`；未复测的任务（原运行中其它 case）保留旧结论，不得声称它们在新版本通过。
- 复测退出码只按**新运行**的必测结果计算（0/1/2）。

汇报内容至少包含：新运行目录与报告路径、每个复测 case 的前后结果与证据编号、仍失败/未确认项、以及哪些关联任务尚未复测。

## 其它子命令

- `tapjury report --run <run 目录>`：仅重新生成 `report.json`/`report.md`，不改变运行结论或原始证据。
- `tapjury handle --run <run 目录> --issue <I-01|U-01> [--undo]`：更新 `handled.json` 并重建报告；只表示使用者已处理，不改变 `result`/`status`。
- `tapjury stop --run <run 目录> [--case <case_id>]`：原子写入 `control.json`，停止全部或单个 case；运行已结束时为无害空操作并返回 0。SIGINT 等价 `stop_all`（`run.json.stop_reason="signal:SIGINT"`），仍会生成报告。停止后不再发起新动作；已成立的结果保留，进行中且证据不足记 BLOCKED，尚未开始记 NOT_RUN；恢复须重新确认范围，不自动续跑。
- `tapjury status --run <run 目录> [--json]`：只读查看状态与计数，不修改任何文件。

## 严格禁止

- **禁止把 AI 自述或模拟记录当作通过。** 操作者自己说“完成了”“已保存”，或点击完成、进度结束，都不能直接产生 PASS；只有独立判定器引用真实观察步骤的全部证据检查点才能 PASS。
- **禁止把模拟、Mock、假执行器、dry-run、测试替身或单元测试当作实机成功证据。** 单元测试（如 `tests/cli/**` 的假执行器/假模型/假报告构建器）只验证 CLI 逻辑，不是实机覆盖，不能补足真机证据。
- **禁止伪造或补写证据。** 不得编造截图、步骤、检查点、判定结果或修复前后对比；证据缺失时如实说明。
- **禁止修改原运行目录。** 除 CLI 自身允许的 `handled.json` 与重生成的报告外，不改动、不删除、不覆盖原运行文件；复测必须写入新运行目录。
- **禁止用勾选代替复测。** 不得通过 `handle` 把 FAIL 标成通过或宣称已修复。
- **禁止越权或越界。** 不在未获授权时修改被测产品；不将验收判据、缺陷提示、源码或答案泄露给操作用户；不运行非本地/生产环境或不可逆操作。

## 平台与宿主声明边界

- v0.1 的实测范围仅限计划指定的本地 Web（真实 Chrome）本轮运行；桌面、Android、iOS 一律为未支持/未验证（`not_verified`），Web 结论不得扩展到桌面或移动，也不得用 Android 结果代替 iOS。
- 模拟点击、Mock、dry-run、测试替身和模拟器演示必须明确标注并与实机记录分开，不能补足实机覆盖。
- 各宿主（Codex、Claude Code、DeepSeek Harness）的 Skill 安装与接入说明见 `docs/hosts/`。自动触发依赖各宿主对 skill 的支持；**接入说明已准备，各宿主实际调用尚未逐一实测/未验收**。如果宿主未自动加载本 Skill，可显式要求 Agent 读取项目内安装的 `SKILL.md`。
- 当前分支若尚未合入 `tapjury.web`（T-004）或 `tapjury.report.build`（T-006），CLI 会给出明确错误与退出码（报告模块缺失退出码 4；Web 执行器缺失按计划错误退出码 3）；真实 Chrome + 真实模型的端到端验收需在合并后补跑，不得把缺失依赖时的失败当作通过。
