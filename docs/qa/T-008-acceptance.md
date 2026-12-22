# T-008 验收记录：候选版本 ebe1e7d 独立端到端实机验收（真实 Chrome + 真实模型）

## 1. 基本信息与环境

| 项 | 值 |
| --- | --- |
| 任务编号 | T-008（TJQA 独立验收；非开发任务） |
| 候选 SHA | `ebe1e7d2bcd59a0f2e5b6c95ef3f88a899e1950f`（`role/tjqa` 上 `git merge main` 快进后 HEAD 与候选一致；验收前后未改动任何生产代码/样例/测试/共享契约） |
| 验收日期 | 2026-12-22（CST，UTC 记录见各运行目录 `run.json`） |
| 工作目录 | 仓库工作树根目录 `~/orca/workspaces/TapJury/tjqa` |
| 分支 | `role/tjqa`（本地提交，未 push） |
| 操作系统 | macOS 27.2.1（Darwin 27.2.0） |
| Python | 3.12.15（`uv sync` 本地 `.venv`） |
| 测试浏览器 | 真实 Google Chrome 159.0.8154.113（`/Applications/Google Chrome.app`）；`TAPJURY_HEADLESS=1` **无头模式**（进程命令行可见 `--headless` 与每 case 独立 `--user-data-dir=.../browser/<case_id>`） |
| 真实模型 | `ANTHROPIC_MODEL=deepseek-flash[1m]`（`TAPJURY_LLM_MODEL` 未设置；经本机已配置的 Anthropic 兼容端点与令牌真实调用；**令牌/端点值未在本文档、输出或提交中记录**，仅有布尔存在性检查） |
| 端口/入口 | `127.0.0.1:8765`；计划固定 entry `http://127.0.0.1:8765/`（每场景独立启动/停止 server，结束时端口均释放） |
| CLI | `tapjury 0.1.0`（`uv run tapjury --version`） |
| 运行目录 | `.tapjury/runs/t008-good`、`t008-buggy`、`t008-retest-c`、`t008-stop-all`、`t008-stop-case`、`t008-sigint`（全部在 `.tapjury/**`，已忽略、不提交） |
| 一次性夹具/日志 | `.tapjury/t008/**`（计划夹具、stderr/stdout 日志、sha256 清单、扫描脚本与输出，不提交） |
| 交付文件 | 仅 `docs/qa/T-008-acceptance.md` |

初始核对：`git status --short` 为空；`git merge main` 快进到 `ebe1e7d`；`uv run tapjury --version` → `tapjury 0.1.0`；Chrome 版本 `159.0.8154.113`；端口 8765 空闲；`.tapjury/runs` 初始不存在（无 `smoke*` 等他人目录被触碰）。所有运行均为真实 Chrome（无头）与真实模型调用，每个计划场景按规格只运行一次，未为挑好结果重跑。

## 2. 逐场景命令与实际结果

### 2.1 A · good 版（版本 A）

**命令**

```sh
uv run python samples/notes-app/server.py --mode good --port 8765 &   # stdout: notes-app listening on http://127.0.0.1:8765/
TAPJURY_HEADLESS=1 uv run tapjury run --plan samples/notes-app/plans/plan.good.json --run-id t008-good --json
# 运行结束立即终止 server；端口 8765 释放
```

**实际结果**：退出码 `0`，耗时约 19 秒（`run.json` 起止 `2026-12-22T03:15:29Z → 2026-12-22T03:15:48Z`）。stdout JSON 摘要：

```json
{"run_id": "t008-good", "run_dir": ".tapjury/runs/t008-good",
 "report_json": ".tapjury/runs/t008-good/report.json", "report_md": ".tapjury/runs/t008-good/report.md",
 "counts": {"must_total": 3, "attempted": 3, "conclusive": 3, "pass": 3, "fail": 0, "blocked": 0, "not_run": 0},
 "exit_code": 0}
```

**核对结果**（全部符合预期）：

- `report.json.counts` = `must_total=3, attempted=3, conclusive=3, pass=3, fail=0, blocked=0, not_run=0`；`issues=[]`；`verdicts.json` 三个 verdict 的 `issue` 均为 `null`；**无任何 `data_loss` 误报**。
- `verdicts.json`：N-01 PASS（`evidence`：`initial_state@0`、`save_feedback@3`、`reread_view@4/5`）；N-02 PASS（`initial_state@0`、`second_edit@3`、`switch_to_purchase@4`、`return_to_trip@5`）；N-03 PASS（`initial_state@0`、`save_feedback@2`、`reopen_view@4/5`）。三者均覆盖 `evidence_required` 全部检查点（缺失集合为空），且每个引用的 `step` 在对应 `sessions/<case>/trace.jsonl` 中确有 `observation` 事件、`summary` 非空。
- N-03 轨迹为真实关闭→重开：`step 3 decision close_app` → `action ok=true` → `observation app_state=closed`（无截图）；`step 4 decision open_app` → `action ok=true` → `observation app_state=open`，正文为“周六在北门集合”（E11 摘要）；`step 5` 点击《读书会》后正文仍为“周六在北门集合”（E13）。
- `platform_support` = `{"web":"tested_in_this_run","desktop":"not_verified","android":"not_verified","ios":"not_verified"}`；`run.json.status="completed"`、`stop_reason=null`、`retest_of=null`、`comparison=null`；`scope.explore=[{"case_id":"E-01","title":"从多条笔记中找回资料","selected":false}]`。
- 证据 `evidence[]` 共 13 项（E01–E13），`path` 均为相对路径 `evidence/<case>/step-xxxx.png`，对应 PNG 全部存在且非空（22–29 KB，1280×800）；多步画面哈希不同（N-01 6 张 5 个不同哈希、N-02 7 张 6 个不同、N-03 6 张 4 个不同；相同哈希仅出现在界面状态未变的重读/结束步，属正常）。
- `sessions/<case>/session.json`：N-01 `status=finished, finish_reason=done, steps=5`；N-02 `finished/done, steps=6`；N-03 `finished/done, steps=6`。
- `report.md` 与 `report.json` 一致：`3/3 项必测通过。本轮未发现确认缺陷。`、`必测 3 · 已尝试 3/3 · 有确定结论 3/3 · 通过 3/3`、`PASS 3 · FAIL 0 · BLOCKED 0 · NOT_RUN 0`；`01 优化清单` 实际空态文案为“没有需要优先修复的确认缺陷。”（确认问题无复选清单项）；同时单列 1 条体验观察 `- [ ] U-01 · 重开后未显示保存状态（N-03 · 第 4 步 · 证据 [E12](evidence/N-03/step-0004.png)）`（见 §6 观察项 O-03，不改变 verdict）。`report.md` 含 01–06 全部章节、证据索引 E01–E13 与相对链接。
- 真实动作链：每个 `action ok=true` 后均紧跟同 step 的新 `observation`；模型决策为目的相关的 fill/click/close_app/open_app/done，非固定脚本。

**运行目录**：`.tapjury/runs/t008-good`（530 个文件，含 browser profile；文本证据/日志另存 `.tapjury/t008/run-good.stdout`）。

### 2.2 B · buggy 版（版本 B）

**命令**

```sh
uv run python samples/notes-app/server.py --mode buggy --port 8765 &
TAPJURY_HEADLESS=1 uv run tapjury run --plan samples/notes-app/plans/plan.buggy.json --run-id t008-buggy --json
```

**实际结果**：退出码 `1`，耗时约 50 秒（`2026-12-22T03:16:05Z → 2026-12-22T03:16:54Z`）。stdout 摘要：

```json
{"run_id": "t008-buggy", "counts": {"must_total": 3, "attempted": 3, "conclusive": 3, "pass": 2, "fail": 1, "blocked": 0, "not_run": 0}, "exit_code": 1}
```

**核对结果**（全部符合预期）：

- `verdicts.json`：N-01 PASS、N-02 PASS、N-03 FAIL（`issue.category="data_loss"`、`priority="P0"`）。
- `report.json.counts` = `must_total=3, attempted=3, conclusive=3, pass=2, fail=1, blocked=0, not_run=0`；`issues` **恰 1 项**：
  - `id="I-01"`、`category="data_loss"`、`priority="P0"`、`affected_cases=["N-03"]`、`affected_users=["U3"]`、`observation_count=1`、`evidence=["E08","E09","E10"]`、`handled=false`、`status="open"`、`retest=null`。
  - `title="保存成功反馈后重启仍丢失修改"`，`signature="保存后关闭重开正文回退为旧内容"`；`expected` 写明修改为“周六在北门集合”并显示“已保存”后重开仍应读回北门；`actual` 写明重开后恢复为旧的“周六在东门集合”。
  - `repro_steps`：`step 0 / +4s / E08`（打开《读书会》正文“周六在东门集合”）、`step 11 / +24s / E09`（最后一次修改后正文“周六在北门集合”、界面“已保存”）、`step 15 / +33s / E10`（真实关闭后重新打开并等待，正文仍为旧的“周六在东门集合”）。
  - 证据检查点：E08 `initial_state`（step 0，`evidence/N-03/step-0000.png`，摘要“打开《读书会》时正文为“周六在东门集合”。”）、E09 `save_feedback`（step 11，`evidence/N-03/step-0011.png`，摘要“最后一次修改后正文显示“周六在北门集合”，界面显示“已保存”，随后等待后仍保持已保存状态。”）、E10 `reopen_view`（step 15，`evidence/N-03/step-0015.png`，摘要“真实关闭后重新打开并等待，正文仍为旧的“周六在东门集合”，未保留“周六和北门”。”）；另有 E11 为 `ux_finding`（U-01）引用 step 15，路径同上。
- `E-01` 不在 `verdicts.json`（仅有 N-01/N-02/N-03）；`report.json.scope.explore` 列出 `{"case_id":"E-01","title":"从多条笔记中找回资料","selected":false}`。
- 报告一致性：`report.md` 显示“先修 1 项 · 保存成功反馈后重启仍丢失修改”“PASS 2 · FAIL 1 · BLOCKED 0 · NOT_RUN 0”，`01 优化清单` 含复选框 `- [ ] I-01 · P0 · 数据丢失 · 保存成功反馈后重启仍丢失修改`、问题详情（状态/签名/影响/预期/实际/修复目标/建议/触发条件/影响范围/关联任务与用户/证据 E08、E09、E10/复现步骤）、`02 需要补测`、`03 逐项结果`、`04 探索与待确认范围`、`05 运行与证据索引`、`06 复测历史`；问题编号/计数/逐项结果/证据编号与 `report.json` 一致。
- **QA 观测项（N-03 步数与结束原因）**：N-03 `session.json` 为 `status=finished, finish_reason=blocked, steps=17`，**未到 `max_steps`（20）**。轨迹显示操作者重复了 3 轮“修改→保存→关闭→重开验证”（steps 1–5、6–9、10–15，三次 `close_app` steps 3/8/13 与 `open_app` steps 4/9/14 均 `ok=true`，重开观察均为旧内容“周六在东门集合”）；step 16 模型输出为空（`action={}`、`ok=false`、`error="模型输出为空"`，`attempt=1`），step 17 `attempt=2` 由操作者主动输出 `blocked` 并结束。此为 QA 观测记录，不影响判定合法性（判定器依据 step 11 保存反馈与 step 15 重开旧内容判 FAIL）。
- `report.json` 的 `platform_support`、`run.status=completed` 等与 A 一致；`sessions` 显示 N-01 6 步/7 图、N-02 6 步/7 图、N-03 17 步/14 图。

**运行目录**：`.tapjury/runs/t008-buggy`。复测前已生成全文件 sha256 清单 `.tapjury/t008/buggy-before.sha256`（539 个文件，59806 字节，清单自身 sha256 `d697cbeee5b5ae985bb3bcebb376e21b5c6b9358d5d343942c7a7299ad5e88f6`，含 `browser/` 500、`evidence/` 28、会话 6、根 JSON/MD 4）。

### 2.3 C · fixed 版（版本 C）对 B 的 N-03 单项复测

**命令**

```sh
uv run python samples/notes-app/server.py --mode fixed --port 8765 &
TAPJURY_HEADLESS=1 uv run tapjury retest --run .tapjury/runs/t008-buggy --case N-03 --target-version C \
  --entry http://127.0.0.1:8765/ --run-id t008-retest-c --json
```

**实际结果**：退出码 `0`，耗时约 11 秒（`2026-12-22T03:17:06Z → 2026-12-22T03:17:17Z`）；生成新运行目录 `.tapjury/runs/t008-retest-c`。stdout 摘要：`{"run_id":"t008-retest-c","counts":{"must_total":1,"attempted":1,"conclusive":1,"pass":1,"fail":0,"blocked":0,"not_run":0},"exit_code":0}`。

**核对结果**（全部符合预期）：

- `run.json.retest_of == {"run_id":"t008-buggy","case_ids":["N-03"],"target_version_from":"B"}`；`plan_id="notes-local-B-retest"`；`product.version="C"`、`platform="web"`、`entry="http://127.0.0.1:8765/"`；`status="completed"`。
- 新 `plan.json` 仅含 `N-03`（`must`、`P0`、`user_id="U3"`）；`target.version="C"`，与原计划相比 `target` 仅 `version` 从 B 变为 C；`users` 与 `cases[0]` 的 `case_id/title/feature/priority/scope/user_id/goal/preconditions/acceptance/evidence_required` 与原计划逐字段一致（差异键列表为空），U3 seed 仍为 `{"notes":[{"title":"读书会","body":"周六在东门集合"}]}`。
- `verdicts.json`：仅 N-03，`result="PASS"`，`evidence`：`initial_state@0`、`save_feedback@2`、`reopen_view@4`；`issue=null`。
- `report.json.comparison[0]`：`case_id="N-03"`、`original_run_id="t008-buggy"`、`original_result="FAIL"`、`current_result="PASS"`、`status="verified_resolved"`、`evidence_before=["E08","E09","E10"]`、`evidence_after=["E01","E02","E03"]`、`original_issue_ids=["I-01"]`、`note="本任务本次通过；本问题已验证解决。"`（I-01 仅关联 N-03，无其他未复测受影响 case，故无“另 1 项…”文案）。新 run `issues=[]`、`counts` 1/1 PASS。
- 真实重开证据：`sessions/N-03/trace.jsonl` 中 step 3 `close_app` `ok=true` → `observation app_state=closed`；step 4 `open_app` `ok=true` → `observation app_state=open`，页面标题“本地笔记”，列表项与正文文本框 value 均为“读书会 / 周六在北门集合”（含北门最新内容）；E03（step 4，`evidence/N-03/step-0004.png`，1280×800，26824 字节，sha256 前缀 `3d584814b81d`）摘要“第3步真实关闭应用（app_state=closed），第4步重新从 http://127.0.0.1:8765/ 打开，加载完成后《读书会》正文仍为“周六在北门集合”。”。
- `report.md`：`06 复测历史` 下含 `### 复测对比` 表格（N-03：修复前 FAIL → 修复后 PASS，`verified_resolved`，原证据 t008-buggy：E08、E09、E10；本轮证据 [E01]/[E02]/[E03] 并排可点）与 `### 分类汇总`；明确列出 `未复测项（保留原报告 t008-buggy 结果，本轮未重跑，不宣称新版本已通过）：N-01（原结果 PASS）、N-02（原结果 PASS）`；`本轮仅复测 1 项：N-03`；不宣称 C 三项全过。
- **原 B 运行目录未被修改**：复测后再次对 `.tapjury/runs/t008-buggy` 全部文件生成 sha256 清单 `.tapjury/t008/buggy-after.sha256`（539 个文件，59806 字节，清单 sha256 `d697cbeee5b5ae985bb3bcebb376e21b5c6b9358d5d343942c7a7299ad5e88f6`），与 `buggy-before.sha256` **逐字节完全一致**，文件数量一致（539 = 539）。

### 2.4 D · 勾选、报告重建与状态（在 `t008-buggy` 上）

1. **`handle --issue I-01`**

   ```sh
   uv run tapjury handle --run .tapjury/runs/t008-buggy --issue I-01 --json
   ```

   退出码 `0`；生成 `handled.json`：`{"I-01": {"handled": true, "updated_at": "2026-12-22T03:17:30Z"}}`。`report.json` 中 I-01 `handled=true`、`status` 仍 `"open"`、`category="data_loss"`、`priority="P0"`；N-03 仍 `FAIL`；`counts` 不变（2/1/0/0）；`evidence[]` 与 `cases[]` 与勾选前完全相同，`verdicts.json` 字节未变。`report.md` 复选框变为 `- [x] I-01 · P0 · 数据丢失 · 保存成功反馈后重启仍丢失修改`，状态行追加“已勾选处理（仍待复测，不改变 FAIL 结论）”；证据编号/截图路径不变。
2. **`handle --undo`**

   ```sh
   uv run tapjury handle --run .tapjury/runs/t008-buggy --issue I-01 --undo --json
   ```

   退出码 `0`；`handled.json` 更新为 `{"I-01": {"handled": false, "updated_at": "2026-12-22T03:17:32Z"}}`；`report.json` 中 `handled=false`、`status="open"`、N-03 仍 `FAIL`、counts 不变；`report.md` 恢复 `- [ ] I-01 …`，且与勾选前快照逐字节一致。
3. **`report` 重建**

   ```sh
   uv run tapjury report --run .tapjury/runs/t008-buggy --json
   ```

   退出码 `0`。重建前快照（`.tapjury/t008/snapshots/post-undo/`）与重建后 `report.json` 除 `generated_at`（`2026-12-22T03:17:32Z` → `2026-12-22T03:17:34Z`）外完全一致（递归比较为 True）；`report.md` 逐字节一致。
4. **`status`**

   ```sh
   uv run tapjury status --run .tapjury/runs/t008-buggy --json
   ```

   退出码 `0`；输出 `run_id=t008-buggy`、`status="completed"`、`stop_reason=null`、`retest_of=null`、`counts={"must_total":3,"attempted":3,"conclusive":3,"pass":2,"fail":1,"blocked":0,"not_run":0}` 与 N-01 PASS / N-02 PASS / N-03 FAIL 的 reason。`status` 前后对运行目录全部 **540** 个文件（539 + `handled.json`）计算 sha256，前后完全一致（只读）。
5. **Coding Agent 读取路径（A06）**：`report.json` → `cases[case_id="N-03"].result="FAIL"`、`issue_ids=["I-01"]`、`evidence=["E08","E09","E10","E11"]`、`trace="sessions/N-03/trace.jsonl"`（文件存在）；`issues[0]` 为 `I-01`（data_loss/P0/affected_cases=["N-03"]/affected_users=["U3"]/observation_count=1）；每条 evidence 的 `path` 均为相对路径且文件存在非空（E08 `evidence/N-03/step-0000.png` 26979B、E09 `evidence/N-03/step-0011.png` 27887B、E10/E11 `evidence/N-03/step-0015.png` 26979B）。`report.md` 中 36 处相对链接（14 个唯一目标）全部指向真实存在文件，18 处 `[E##](evidence/...)` 证据链接全部有效。

**`t008-buggy` 保留的最终状态**：`handled.json` 存在且 I-01 `handled=false`；`report.json`/`report.md` 对应 `- [ ]`、`status="open"`、N-03 FAIL、I-01 存在（未执行额外清理或 `--undo` 以外操作）。最终共 540 个文件。

### 2.5 E · 停止控制与中断（全部真实 Chrome 无头 + 真实模型）

#### E.1 stop_all（4-case 夹具验证 NOT_RUN）

- 夹具 `.tapjury/t008/fixtures/plan.4cases.json`：基于 `plan.buggy.json` 派生，`plan_id="notes-local-B-stopall-4cases"`，新增第 4 个 must case `N-04`（复制 N-03 的 U3/goal/preconditions/acceptance/evidence_required，`case_id="N-04"`、`priority="P0"`），`Plan.load` 校验通过；未改动 `samples/**`。
- 命令与时机：启动 `--mode buggy` server 后后台执行 `TAPJURY_HEADLESS=1 uv run tapjury run --plan .tapjury/t008/fixtures/plan.4cases.json --run-id t008-stop-all --json`；约 4 秒后（`run.json` 已写、N-01/N-02/N-03 的 trace 各已有 2 行事件且 `sessions/N-04` 尚不存在）执行 `uv run tapjury stop --run .tapjury/runs/t008-stop-all --json`（退出码 0）。
- 实际结果：停止控制 `requested_at="2026-12-22T03:17:56Z"`；run 进程退出码 **2**（`started_at=03:17:52Z, finished_at=03:18:02Z`）；stdout：`counts={"must_total":4,"attempted":3,"conclusive":0,"pass":0,"fail":0,"blocked":3,"not_run":1}`。
- 核对结果：
  - `control.json` = `{"action":"stop_all","case_id":null,"requested_at":"2026-12-22T03:17:56Z","source":"cli"}`。
  - `run.json.status="stopped"`、`stop_reason="control:stop_all"`、`cases_planned=["N-01","N-02","N-03","N-04"]`、`cases_run=["N-01","N-02","N-03"]`。
  - `report.json`/`report.md` 仍生成（`report.md` 含 01–06 章节、`02 需要补测` 同时列出 3 项 BLOCKED 与 1 项 NOT_RUN、`运行状态：stopped · 是否中断：是 · 停止记录：control:stop_all`）；计数恒等式成立（0+0+3+1=4）。
  - N-01/N-02/N-03 均 `BLOCKED`、`operator.finished_by="stopped"`、`missing` 非空（分别为 3/4/2 条缺口），仅 `initial_state` 观察作为证据（各 1 张 step-0000.png）；N-04 `NOT_RUN`、`reason="停止时尚未开始"`，无 `sessions/N-04`、`evidence/N-04`、`browser/N-04` 目录。
  - **停止请求后的 trace 事件（如实记录，见 §6 观察项 O-01）**：`requested_at=03:17:56Z` 之后，三个进行中 case 各记录了一组 `step 1` 的 `decision` 与 `action`：N-01/N-03 为 `03:17:58Z`（+2s），N-02 为 `03:18:00Z`（+4s）；三条 `action` 均为 `ok=false, error="stopped before action"`，随后 `event stopped detail="control:stop_all"` 与 `session_end`；**未执行任何 UI 动作、未产生新 `observation`（无 step-0001 截图）**。成因：停止写入时三路模型决策请求已在途（LLM 调用约 2–4 秒），返回后运行器在动作执行前读取控制并拒绝动作（与 `docs/contracts.md` §11“每轮决策前与每次动作前读取”一致）。这与任务书字面“停止请求时间之后 trace 中不再出现新的 decision/action 事件”不完全一致（非毫秒级竞态，而是在途模型请求的秒级时延），但不影响停止后无 UI 动作的实质要求与判定合法性。

#### E.2 stop_case（只停 N-03）

- 命令与时机：启动 `--mode buggy` server；后台 `TAPJURY_HEADLESS=1 uv run tapjury run --plan samples/notes-app/plans/plan.buggy.json --run-id t008-stop-case`；等待 5 秒（N-01 trace 8 行/step 2、N-02 5 行/step 1、N-03 8 行/step 2，均在进行中且未完成）后执行 `uv run tapjury stop --run .tapjury/runs/t008-stop-case --case N-03 --json`（退出码 0）。
- 实际结果：`control.json` = `{"action":"stop_case","case_id":"N-03","requested_at":"2026-12-22T03:18:34Z","source":"cli"}`；run 退出码 **2**（`started_at=03:18:29Z, finished_at=03:18:45Z`；stdout `counts: must_total=3 attempted=3 conclusive=2 pass=2 fail=0 blocked=1 not_run=0`）。
- 核对结果：
  - `run.json.status="stopped"`、`stop_reason="control:stop_case:N-03"`。
  - 仅 N-03 被停止：N-03 `BLOCKED`、`operator.finished_by="stopped"`、`missing=["reopen_view：step 3 的 close_app 动作未执行（ok=False, stopped before action）…"]`；其轨迹在 step 3 `close_app` 处 `ok=false, error="stopped before action"` 后 `event stopped control:stop_case:N-03`，停止后（`03:18:34Z` 之后）无任何新的 decision/action 事件（step 3 记录与 `requested_at` 同为 `03:18:34Z`）。
  - N-01/N-02 未受影响并正常完成：均 `PASS`、`finished_by="done"`（分别在 `03:18:42Z`、`03:18:41Z` 结束），N-01 6 步/7 图、N-02 6 步/7 图；其 step 2–6 的后续决策/动作发生在 stop_case 请求之后属预期（仅停指定 case）。
  - 报告仍生成且计数恒等式成立（2+0+1+0=3）；`report.md` 含 `02 需要补测` 的 BLOCKED 恢复条件、`运行状态：stopped · 停止记录：control:stop_case:N-03`；退出码 2 符合“无 FAIL 且有 BLOCKED”。

#### E.3 已结束 run 的 stop 幂等

```sh
uv run tapjury stop --run .tapjury/runs/t008-good --json
```

退出码 `0`；stdout：`{"run_dir":".tapjury/runs/t008-good","action":"stop_all","case_id":null,"written":false,"already_finished":true,"control_json":null}`；未创建 `control.json`；运行目录前后全部 **530** 个文件 sha256 完全一致。

#### E.4 SIGINT（可选，已实测）

- 启动 `--mode buggy` server；后台 `TAPJURY_HEADLESS=1 uv run tapjury run --plan samples/notes-app/plans/plan.buggy.json --run-id t008-sigint --json`；5 秒后（`2026-12-22T03:19:04Z`）对 tapjury 进程（`uv run tapjury ...`，SIGINT 传播至 Python 运行器）发送 `kill -INT`。
- 实际结果：run 退出码 **2**（`started_at=03:18:59Z, finished_at=03:19:11Z`）；`run.json.status="stopped"`、`stop_reason="signal:SIGINT"`；无 `control.json`（契约未要求写入）；仍生成 `report.json`/`report.md`；counts `{"must_total":3,"attempted":3,"conclusive":0,"pass":0,"fail":0,"blocked":3,"not_run":0}`，计数恒等式成立。
- 三 case 均 `BLOCKED`、`operator.finished_by="stopped"`、`missing` 非空（1/4/1 条）；各自在 `03:19:05Z` 记录 `action ok=false, error="stopped before action"` 与 `event stopped`（N-01 step 5、N-02 step 3、N-03 step 3），此前 `03:19:04Z` 的决策/动作在信号发送同秒完成；无新 observation 生成。

### 2.6 F · 退出码 3（配置/计划/用法错误；无模型/浏览器调用）

夹具均位于 `.tapjury/t008/fixtures/`（由 `plan.good.json` 复制修改，不提交、不改 `samples/**`）。逐条执行结果：

| # | 场景 | 命令（省略 `uv run tapjury`） | 退出码 | stderr 关键行 | 是否创建运行目录 |
| --- | --- | --- | --- | --- | --- |
| F.1 | 非回环 entry（`target.entry="http://example.com/"`，`allow_remote=false`） | `run --plan .tapjury/t008/fixtures/plan.f1-remote.json --run-id t008-f1-remote` | **3** | `tapjury: target.entry host 'example.com' is not local; only local test environments are allowed by default (safety.allow_remote)` | 否 |
| F.2 | 空必测（全部 case 改 `scope="explore"`） | `run --plan .tapjury/t008/fixtures/plan.f2-nomust.json --run-id t008-f2-nomust` | **3** | `tapjury: at least one must case is required` | 否 |
| F.3 | `safety.allow_irreversible=true` | `run --plan .tapjury/t008/fixtures/plan.f3-irreversible.json --run-id t008-f3-irreversible` | **3** | `tapjury: safety.allow_irreversible is not supported; irreversible actions are forbidden` | 否 |
| F.4 | `platform="desktop"`（其余合法） | `run --plan .tapjury/t008/fixtures/plan.f4-desktop.json --run-id t008-f4-desktop` | **3** | `tapjury: 平台 'desktop' 尚未支持/未验证；当前仅支持 web` | 否 |
| F.5 | 已存在 run-id | `run --plan samples/notes-app/plans/plan.good.json --run-id t008-good` | **3** | `tapjury: run directory already exists: .tapjury/runs/t008-good` | 否（既有 `t008-good` 未被创建/修改；前后 530 个文件 sha256 完全一致） |
| F.6 | 不存在的计划文件 | `run --plan .tapjury/t008/fixtures/missing.json --run-id t008-f6-missing` | **3** | `tapjury: cannot read plan .tapjury/t008/fixtures/missing.json: No such file or directory` | 否 |

- 六条均无 stdout、无半成品运行目录、无浏览器/UI 动作、无模型调用（`lsof` 无 server 在监听，命令在 1–2 秒内返回）。执行后 `.tapjury/runs` 仍仅有预期的六个 `t008-*` 目录。
- 测试记录说明：F.1 首次执行时因 QA 夹具生成脚本一处短路表达式失误，`plan.f1-remote.json` 的 `entry` 未实际改为 `example.com`（仍为 `127.0.0.1:8765`，server 未启动导致 3 BLOCKED、退出码 2）；发现后修正夹具为 `http://example.com/`（并核对 `target.entry`）、清理该次误跑目录后重新执行，上表为修正夹具后的正式结果。该失误属 QA 夹具问题，非产品行为。

### 2.7 G · 脱敏、隔离与证据真实性

扫描脚本 `.tapjury/t008/scan.py`（不打印任何令牌值，仅输出命中计数/位置），输出存 `.tapjury/t008/scan-output.txt`。扫描范围：`t008-good`、`t008-buggy`、`t008-retest-c`、`t008-stop-all`、`t008-stop-case`、`t008-sigint` 的全部文本工件（`plan.json`、`run.json`、`verdicts.json`、`report.json`、`report.md`、`sessions/*/trace.jsonl`、`sessions/*/session.json`、`control.json`、`handled.json`；不含二进制 `browser/` 与 PNG）。

**G.1 脱敏扫描**（65 个文本文件，共 344,129 字符）：

| 检查模式 | 命中数 |
| --- | --- |
| 绝对路径前缀：主目录（`~` 展开形式）、`/home/`、`/private/var/folders/`、`/var/folders/` | **0** / **0** / **0** / **0** |
| 邮箱正则 `[\w.+-]+@[\w-]+\.[\w.]+` | **0** |
| `sk-` 前缀密钥（含 `sk-` 独立词） | **0** |
| `Bearer <token>` 文本（忽略大小写） | **0** |
| 环境变量令牌值布尔包含比较（`ANTHROPIC_AUTH_TOKEN` 已设置；其余令牌变量未设置） | **0**（仅检查存在性，不打印值） |
| `127.0.0.1:8765` 本地地址 | 正常出现（非敏感） |

**G.2 隔离**：

- 各运行目录 `sessions/<case_id>/`、`evidence/<case_id>/`、`browser/<case_id>/` 均按 case 独立建立（`t008-good`、`t008-buggy`、`t008-stop-case`、`t008-sigint`：N-01/N-02/N-03；`t008-stop-all`：仅已启动的 N-01/N-02/N-03，N-04 无目录；`t008-retest-c`：仅 N-03）。
- trace 跨用户资料隔离检查（全部运行）：N-01 trace 不含“读书会/茶叶/蓝伞”，N-02 trace 不含“读书会/蓝伞”，N-03 trace 不含“出门清单/茶叶/蓝伞” → **命中 0**。
- 截图数量与 trace 一致：每个 case 的 `observation`（`app_state="open"` 且有 `screenshot`）数量 == `evidence/<case>/*.png` 数量，所有 PNG 非空，无缺失、无孤立文件：good 6/7/6、buggy 7/7/14、retest-c N-03 5、stop-all 1/1/1、stop-case 7/7/3、sigint 5/3/3。

**G.3 证据真实性**：

- 每个完成/中止 case 均有真实 `observation`（含 url/title/text/elements/screenshot）与模型 `decision`（thought+action）；所有 `action ok=true` 之后均紧跟同 step 新 `observation`（`act_ok_no_obs=[]`，无缺失）；开放状态 observation 字段完整性缺失数为 0。
- 真实关闭→重开步：`t008-good` N-03（close step 3 → closed obs；open step 4 → open obs）；`t008-buggy` N-03 三次（close/open steps 3/4、8/9、13/14，关闭观察均 `app_state=closed` 无截图，重开观察正文回到旧内容）；`t008-retest-c` N-03（close step 3 → open step 4）。
- 截图均为 1280×800、非空（23–30 KB），不同界面状态内容哈希不同：good N-01 5/6、N-02 6/7、N-03 4/6；buggy N-01 6/7、N-02 6/7、N-03 4/14（重复哈希对应相同画面，如重开后旧内容与初始画面一致）；retest-c 4/5。关键截图：

  | 运行 | case/检查点 | 路径 | 尺寸 | 字节 | sha256 前缀 | 观察文本摘要 |
  | --- | --- | --- | --- | --- | --- | --- |
  | t008-good | N-03 save_feedback（step 2） | `evidence/N-03/step-0002.png` | 1280×800 | 27887 | `cb39d1ee8588` | 正文“周六在北门集合”，界面“已保存” |
  | t008-good | N-03 reopen_view（step 4） | `evidence/N-03/step-0004.png` | 1280×800 | 26824 | `3d584814b81d` | 重开后《读书会》正文“周六在北门集合” |
  | t008-buggy | N-03 save_feedback（step 11） | `evidence/N-03/step-0011.png` | 1280×800 | 27887 | `cb39d1ee8588` | 正文“周六在北门集合”，显示“已保存” |
  | t008-buggy | N-03 reopen_view（step 15） | `evidence/N-03/step-0015.png` | 1280×800 | 26979 | `d6b5eb988e6d` | 重开后正文仍为“周六在东门集合”（无“已保存”） |
  | t008-retest-c | N-03 save_feedback（step 2） | `evidence/N-03/step-0002.png` | 1280×800 | 27887 | `cb39d1ee8588` | 正文“周六在北门集合”，显示“已保存” |
  | t008-retest-c | N-03 reopen_view（step 4） | `evidence/N-03/step-0004.png` | 1280×800 | 26824 | `3d584814b81d` | 重开后正文“周六在北门集合” |

  已目视核对上述 buggy step-0011/step-0015 与 retest-c step-0004 三张 PNG：为真实渲染的中文“本地笔记”界面（左侧列表、标题/正文输入框、保存按钮与状态文案），画面内容与 observation 文本一致（B 版保存后显示北门/已保存，重开后回到东门；C 版重开后保持北门）。
- 无 Mock/假执行器痕迹：运行期间 `ps` 可见真实 `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome ... --headless --user-data-dir=.../.tapjury/runs/t008-sigint/browser/N-0x`（每个 case 独立 profile）与 Playwright 驱动进程；模型输出非固定脚本（含不同措辞的 thought/action、空输出重试 attempt=2、三次自主重开验证等）；所有 trace/screenshot/browser profile 均由真实 `tapjury run/retest` 生成。
- 小注：`t008-buggy` N-03 step 16 的 `decision` 为模型空输出（`thought=""`, `action={}`，`ok=false error="模型输出为空"`），属契约规定的非法输出重试路径（step 17 attempt=2 正常输出 blocked），非数据缺失或证据伪造。

## 3. 逐项结论表

| 项 | 结论 | 依据与证据路径 |
| --- | --- | --- |
| A · good 版 | **PASS** | 退出码 0；3/3 PASS、issues=[]、无 data_loss 误报；证据覆盖全部检查点且 step 有 observation；platform_support 仅 web=tested_in_this_run；PNG 相对路径/非空/哈希不同；report.md 一致；session finished/done；run.json completed。`.tapjury/runs/t008-good/`（report.json、verdicts.json、report.md、sessions/*、evidence/*） |
| B · buggy 版 | **PASS**（符合缺陷版预期） | 退出码 1；N-01/N-02 PASS、N-03 FAIL；counts 2/1/0/0；issues 恰 1 项 I-01（data_loss/P0/affects N-03,U3/obs 1/证据 E08-E10 含 initial_state、save_feedback、reopen_view）；E-01 不在 verdicts 且 scope.explore selected=false；report.md 章节/复选框/复现步骤/编号一致。N-03 steps=17、finish_reason=blocked（未到 max_steps）。`.tapjury/runs/t008-buggy/` |
| C · fixed 复测 | **PASS** | 退出码 0；新目录 t008-retest-c；retest_of 正确；新 plan 仅 N-03、version=C、字段/seed 原样；comparison N-03 FAIL→PASS、verified_resolved、evidence_before/after 非空、note 正确；trace 真实关闭→重开读回北门；report.md 复测对比节/未复测 N-01/N-02 保留/不宣称 C 三项全过；原 B 目录 539 文件复测前后 sha256 清单逐字节一致。`.tapjury/runs/t008-retest-c/`、`.tapjury/t008/buggy-{before,after}.sha256` |
| D · 勾选/报告/状态 | **PASS** | handle 0（handled=true、status=open、FAIL/counts/证据不变、md `- [x]`）；undo 0（handled=false、md `- [ ]`、仍 FAIL）；report 重建 0（JSON 除 generated_at 外相等、md 逐字节一致）；status 0（只读，540 文件哈希前后一致）；Agent 读取路径 N-03→I-01→E08-E11→相对路径存在、trace 存在、md 36 链接全部有效。`.tapjury/runs/t008-buggy/`、`.tapjury/t008/snapshots/` |
| E.1 · stop_all | **PASS**（附观察 O-01） | control.json action=stop_all/source=cli；run.json stopped + control:stop_all；report.json/md 生成；3 BLOCKED（finished_by=stopped、missing 非空）+ N-04 NOT_RUN（reason=停止时尚未开始）；退出码 2。O-01：requested_at 后 2–4s 存在在途决策产生的 decision 与被拒 action(ok=false, stopped before action)，无新 UI 动作/observation。`.tapjury/runs/t008-stop-all/` |
| E.2 · stop_case | **PASS** | control.json action=stop_case/case_id=N-03；仅 N-03 停止（BLOCKED、stopped、missing reopen_view），N-01/N-02 继续并 PASS；stop_reason=control:stop_case:N-03；报告生成、计数恒等式成立、退出码 2。`.tapjury/runs/t008-stop-case/` |
| E.3 · stop 幂等 | **PASS** | 对已结束 t008-good 执行 stop 退出码 0、written=false、already_finished=true、未创建 control.json；530 文件哈希前后一致 |
| E.4 · SIGINT（可选） | **PASS** | 信号后 run.json stopped + signal:SIGINT；仍生成报告；3 BLOCKED（stopped、missing 非空）；退出码 2；action 被拒（stopped before action）。`.tapjury/runs/t008-sigint/` |
| F.1 非回环 entry | **PASS** | 退出码 3，stderr 明确拒绝 `example.com`，未建运行目录 |
| F.2 空必测 | **PASS** | 退出码 3，`at least one must case is required`，未建目录 |
| F.3 allow_irreversible=true | **PASS** | 退出码 3，明确拒绝不可逆操作，未建目录 |
| F.4 platform=desktop | **PASS** | 退出码 3，`平台 'desktop' 尚未支持/未验证；当前仅支持 web`，未建目录 |
| F.5 已存在 run-id | **PASS** | 退出码 3，目录已存在；t008-good 530 文件哈希前后一致 |
| F.6 计划文件不存在 | **PASS** | 退出码 3，`cannot read plan ... No such file or directory`，未建目录 |
| G · 脱敏/隔离/证据真实性 | **PASS** | 65 个文本工件 344,129 字符扫描：绝对路径/邮箱/sk-/Bearer/环境令牌值命中全 0；目录与 seed 跨用户隔离命中 0；observation 截图数与 PNG 数一致、无缺失/孤立；动作 ok=true 后均有新观察、含真实关闭→重开；截图 1280×800 非空且状态变化哈希不同；真实 Chrome 进程与独立 profile 可证。`.tapjury/t008/scan.py`、`scan-output.txt` |
| **总体** | **PASS**（附观察 O-01） | 候选 `ebe1e7d` 在 Web/真实 Chrome（无头）+ 真实模型范围内的 A–G 全部实测通过，未发生产品缺陷；见 §6 观察项与边界说明 |

## 4. 产品验收 A01–A09 对照

| 编号 | 验收场景 | 本次实测证据/结论 |
| --- | --- | --- |
| A01 | 选择本地笔记应用和保存功能 | 计划固定 3 项必测（N-01 P1、N-02/N-03 P0）与 1 项探索（E-01，默认未选）；`report.json.scope`（must_cases=3、explore_cases=1、E-01 selected=false）与 `report.md` 功能覆盖/范围行；`plan.json` 逐字段含用户、目标、前置、来源与判据。**PASS** |
| A02 | 至少三名 AI 用户试用 | `t008-good`/`t008-buggy` 分别为 U1/U2/U3 建立独立 `sessions/<case>`、`browser/<case>`（独立 Chrome profile）、`evidence/<case>`；跨用户 seed 关键词扫描零泄露（G.2）；每 case 独立会话与轨迹。**PASS** |
| A03 | 正常版 | `t008-good` 3/3 PASS、退出码 0、issues=[]、无 data_loss；N-01 保存反馈+重读、N-02 连续编辑+切换、N-03 真实关闭重开读回北门（E01–E13）。**PASS** |
| A04 | 缺陷版 | `t008-buggy` 任务/用户/起始资料与 A 一致（两计划仅 plan_id/version 不同；运行 plan 快照字段一致）；N-03 从最后修改（E09 step 11“北门/已保存”）→关闭→重开（E10 step 15 旧内容“东门”）追到同一笔记；FAIL；清单仅 1 项 P0 data_loss I-01（affects N-03/U3、obs 1）。**PASS** |
| A05 | 证据不足或没有真机操作 | `t008-stop-all`/`t008-stop-case` 中未完成 case 记 BLOCKED 并给出 missing/恢复条件，未启动 N-04 记 NOT_RUN（“停止时尚未开始”）；`t008-buggy` N-03 仅凭重开后旧内容才判 FAIL，未因“已保存”自述判 PASS；全部为真实 Chrome 实机（无 Mock）。**PASS** |
| A06 | 阅读与处置 | `report.md` 含 01–06 章节、复选框与复现步骤、相对证据链接全部有效；`report.json` 可从 FAIL case N-03 定位 `issue_ids=["I-01"]`、证据 E08–E11 路径与 trace 路径；handle/undo 不改 FAIL/计数；report 重建幂等；status 只读。**PASS** |
| A07 | 获授权修复后复测 | `t008-retest-c` 沿用原 case_id N-03、原用户 U3 与相同 seed/目标/判据/evidence_required，仅版本 B→C；仅重跑 N-03；comparison 并列 FAIL/PASS、status=verified_resolved、前后证据编号齐全；新重开观察（step 4 读回北门）支持 PASS；原 B 目录 539 文件逐字节未变；未重跑 N-01/N-02 保留原结果且不宣称 C 全过。**PASS** |
| A08 | 手动中断、紧急停止与越界 | 计划级越界拦截实测：远程 entry（F.1）、`allow_irreversible=true`（F.3）、不支持的 desktop 平台（F.4）均退出码 3 且不建目录；stop_all/stop_case/SIGINT 均产生 stopped 状态与报告，进行中 case 记 BLOCKED、未开始记 NOT_RUN，停止后无 UI 动作（被拒 `stopped before action`）；敏感信息扫描全 0（G.1）。注：运行期越界动作类型（支付/发信/删除等）不在冻结 action_scheme 中，未单独构造产品内越界动作；stop_all 的 in-flight 决策记录见 O-01。**PASS（附 O-01）** |
| A09 | 平台与宿主声明 | 所有报告 `platform_support` 仅 `web=tested_in_this_run`，desktop/android/ios 均 `not_verified`；`platform=desktop` 计划被拒退出码 3；本次仅验证本地 CLI 读取路径，**未实际调用 Codex / Claude Code / DeepSeek Harness 各宿主 Skill**（不宣称宿主 Skill 已验收）。**PASS（Web 范围；宿主 Skill 未验证）** |

## 5. 差异、发现的问题与观察项

### 5.1 发现的问题（产品缺陷）

**未发现确认的产品缺陷。** 计划校验、真实执行、独立判定、报告与问题合并、勾选、报告重建、只读状态、单项复测对比、停止控制、退出码 0/1/2/3、脱敏与隔离均符合 `docs/contracts.md` 与 `samples/notes-app/acceptance.md` 预期；A（good）无 `data_loss` 误报，B（buggy）仅产生唯一 P0 `data_loss` 问题 I-01，C（fixed）复测 N-03 为 `verified_resolved` 且原 B 运行目录逐字节未变。

### 5.2 与任务书预期的差异 / 观察项（单列，不混同为确认缺陷）

| 编号 | 现象 | 命令/退出码/运行目录/证据步 | 影响与说明 | 需回修模块（建议） |
| --- | --- | --- | --- | --- |
| O-01 | stop_all（及 SIGINT）后，trace 中在 `requested_at` 之后仍记录到在途决策的 `decision` 与 `action`（action 均 `ok=false, error="stopped before action"`），时间为 +2～+4 秒（SIGINT 为信号同秒/+1 秒） | `uv run tapjury stop --run .tapjury/runs/t008-stop-all --json`（退出码 0；run 退出码 2）；`t008-stop-all/sessions/N-01/{trace.jsonl step 1@03:17:58Z}`、`N-03 step 1@03:17:58Z`、`N-02 step 1@03:18:00Z`，`control.json requested_at=03:17:56Z`；`t008-sigint` N-01/N-02/N-03 step 5/3/3@03:19:05Z | 与任务书字面“停止请求时间之后 trace 中不再出现新的 decision/action 事件”不符；但成因是停止到达时模型调用（约 2–4 秒）已在途，运行器在动作执行前读取控制并拒绝动作（符合 `docs/contracts.md` §11），**未执行任何 UI 动作、未产生新观察**，判定仍为 stopped+BLOCKED，停止实质有效。不影响本次判定合法性。 | 可选改进（TJCore）或文档口径确认：在 trace 中对在途决策标注 `in_flight`、或支持取消在途 LLM 请求；若验收要求严格零记录，需 TJLead 裁定该项口径 |
| O-02 | B 版 N-03 步数 17、`finish_reason="blocked"`（未到 `max_steps=20`）；操作者自主重复 3 轮保存→关闭→重开验证；step 16 有一次模型空输出重试（attempt=2） | `t008-buggy/sessions/N-03/session.json`、`trace.jsonl` steps 16–17；`verdicts.json` `operator.finished_by="blocked"` | 任务书要求记录的 QA 观测项；判定依据 E09/E10 完整，FAIL 结论合法（非因步数上限截断）。 | 无（如后续希望抑制重复尝试，可评估操作者提示词） |
| O-03 | A（good）报告 `issues=[]` 但存在 1 条体验观察 `U-01`（“重开后未显示保存状态”，N-03 step 4，证据 E12） | `t008-good/report.json` `ux_findings`、`report.md` `01 优化清单` 体验观察 `- [ ] U-01` | 属产品/契约允许的体验观察（不进入 issues、不改变 verdict 与计数）；说明“无确认缺陷”空态文案为“没有需要优先修复的确认缺陷。”并单列体验观察复选清单。 | 无（设计如此） |
| O-04 | stop_all 报告 N-03 的体验观察 U-01（E04）引用 step 1 无 observation，`path=null`、显示“证据不可用” | `t008-stop-all/report.json` evidence E04；`report.md` `证据缺口：E04` | 契约 §8 规定截图缺失时 `path=null` 并标注“证据不可用”，未生成虚构截图；符合“未测项/缺失证据不虚构”。 | 无（设计如此） |
| O-05 | F.1 首次因 QA 夹具脚本短路失误误跑一次（entry 未改为 example.com） | — | 属 QA 夹具问题，已修正夹具并清理误跑目录后重测，正式结果见 §2.6 F.1（退出码 3）；非产品行为。 | 无 |

### 5.3 未覆盖 / 边界说明

- **无头模式**：所有实机运行均以 `TAPJURY_HEADLESS=1` 使用真实 Chrome 无头模式；未做有界面（headed）模式的独立验收（契约允许，文档已注明）。
- **平台范围**：仅验证 Web / 真实 Chrome；桌面原生、Android 真机、iOS 真机均为 `not_verified`（未实测），Web 结论不外推。
- **宿主 Skill**：本次通过统一 CLI 验证 Coding Agent 读取路径（本地 JSON/Markdown 与相对证据链接）；**未实际调用 Codex、Claude Code、DeepSeek Harness 任一宿主 Skill**，不宣称宿主 Skill 已验收。
- **越界动作**：已验证计划/入口层的远程目标、不可逆授权、不支持平台拒绝（F.1/F.3/F.4）；冻结的 `action_scheme` 不含支付/发信/删除等动作类型，未在运行期单独构造产品内越界动作。
- **模型**：使用本机已配置的真实模型（`deepseek-flash[1m]`）完成 3 个完整场景 + 2 个停止场景 + 1 个 SIGINT 场景（每次仅按规格运行一次）；未测试模型不可用场景（契约中已有测试覆盖，本次未实测，属范围外）。
- **E-01 探索**：按计划默认不选，未运行探索 case（符合默认口径；`scope.explore` 显示 selected=false）。

## 6. 结论

候选 `ebe1e7d2bcd59a0f2e5b6c95ef3f88a899e1950f` 在 **Web / 真实 Google Chrome 159.0.8154.113（`TAPJURY_HEADLESS=1` 无头模式）+ 真实模型 `deepseek-flash[1m]`** 范围内的独立端到端实机验收结论为：**PASS**。

- A（good）3/3 PASS、无误报；B（buggy）N-01/N-02 PASS + N-03 FAIL 并仅生成 1 项 P0 `data_loss` 问题 I-01；C（fixed）对 B 的 N-03 单项复测 `verified_resolved` 且原 B 目录 539 文件逐字节未变；D 勾选/撤销/报告重建/只读状态与 A06 读取路径全部符合；E 停止控制（stop_all / stop_case / 幂等 / SIGINT）实质生效（未执行停止后 UI 动作，进行中 BLOCKED、未开始 NOT_RUN、退出码 2）；F 六类退出码 3 均按契约拒绝且不留半成品目录；G 脱敏/隔离/证据真实性扫描零命中。
- 未发现确认的产品缺陷。需提请注意的非阻塞观察项为 O-01（stop_all/SIGINT 时 trace 在停止请求后 2–4 秒记录了在途模型决策与 `stopped before action` 的被拒 action，无新 UI 动作与观察；与任务书字面“停止后不再出现新 decision/action 事件”有差异，但与契约 §11 的决策前/动作前检查一致），以及 O-02（B 版 N-03 为 17 步、`finish_reason=blocked`，未到 `max_steps`）。若验收口径要求停止后 trace 绝对零 decision/action 记录，应将 E.1 字面子项改判为偏差并交 TJLead 裁定；按契约与产品 A08“停止后不再发起有关动作”的实质口径，本次判为 PASS。
- 边界：仅 Web/真实 Chrome（无头）+ 真实模型实测；桌面/Android/iOS、宿主 Skill 实际调用、有界面模式与模型不可用场景未验证（见 §5.3）。

## 7. 附录

### 7.1 `.tapjury/runs/t008-buggy` 复测前后哈希比对

| 项 | 复测前（`.tapjury/t008/buggy-before.sha256`） | 复测后（`.tapjury/t008/buggy-after.sha256`） |
| --- | --- | --- |
| 覆盖文件数（全部文件，含 `browser/`） | 539 | 539 |
| 清单字节数 | 59806 | 59806 |
| 清单 sha256 | `d697cbeee5b5ae985bb3bcebb376e21b5c6b9358d5d343942c7a7299ad5e88f6` | `d697cbeee5b5ae985bb3bcebb376e21b5c6b9358d5d343942c7a7299ad5e88f6` |
| 逐字节比较 | **完全一致**（原 B 运行目录未被复测修改） | 同上 |

说明：上表为 C 复测完成、D 操作之前的状态；D 阶段在 `t008-buggy` 上新增了 `handled.json`（最终 540 文件，I-01 `handled=false`），`report.json`/`report.md` 按勾选与重建要求更新（§2.4）。

### 7.2 脱敏扫描摘要（G.1）

- 范围：`t008-good`、`t008-buggy`、`t008-retest-c`、`t008-stop-all`、`t008-stop-case`、`t008-sigint` 的全部文本工件（65 个文件、344,129 字符；脚本 `.tapjury/t008/scan.py`，输出 `.tapjury/t008/scan-output.txt`）。
- 命中数：主目录绝对路径（`~` 展开形式）0、`/home/` 0、`/private/var/folders/` 0、`/var/folders/` 0、邮箱 0、`sk-` 密钥 0、`Bearer ` 0、环境令牌值布尔比较 0（`ANTHROPIC_AUTH_TOKEN` 已设置并参与比较；未打印任何值）。本地地址 `127.0.0.1:8765` 正常出现，非敏感。

### 7.3 关键证据编号与路径

| 运行 | 编号 | case/检查点/step | 相对路径 | 说明 |
| --- | --- | --- | --- | --- |
| t008-good | E09 | N-03 initial_state @0 | `evidence/N-03/step-0000.png` | 初始“周六在东门集合” |
| t008-good | E10 | N-03 save_feedback @2 | `evidence/N-03/step-0002.png` | “周六在北门集合”+“已保存” |
| t008-good | E11/E13 | N-03 reopen_view @4/@5 | `evidence/N-03/step-0004.png`、`step-0005.png` | 真实关闭重开后仍为北门 |
| t008-buggy | E08 | N-03 initial_state @0 | `evidence/N-03/step-0000.png` | 初始“周六在东门集合” |
| t008-buggy | E09 | N-03 save_feedback @11 | `evidence/N-03/step-0011.png` | “周六在北门集合”+“已保存” |
| t008-buggy | E10 | N-03 reopen_view @15 | `evidence/N-03/step-0015.png` | 重开后旧内容“周六在东门集合” |
| t008-buggy | E11 | N-03 ux_finding @15 | `evidence/N-03/step-0015.png` | 体验观察 U-01（重复尝试成本/反馈误导） |
| t008-retest-c | E01 | N-03 initial_state @0 | `evidence/N-03/step-0000.png` | 复测起始 seed 重置为原资料 |
| t008-retest-c | E02 | N-03 save_feedback @2 | `evidence/N-03/step-0002.png` | “周六在北门集合”+“已保存” |
| t008-retest-c | E03 | N-03 reopen_view @4 | `evidence/N-03/step-0004.png` | 真实关闭重开后读回北门（与 B 的 E10 对照） |

### 7.4 运行目录与实际耗时汇总

| 运行目录 | 场景 | 退出码 | 录制时长/耗时 | 摘要 |
| --- | --- | --- | --- | --- |
| `.tapjury/runs/t008-good` | A good | 0 | 19s（03:15:29Z→03:15:48Z） | 3/3 PASS，issues=[] |
| `.tapjury/runs/t008-buggy` | B buggy | 1 | 50s（03:16:05Z→03:16:54Z） | 2 PASS + 1 FAIL；I-01 P0 data_loss |
| `.tapjury/runs/t008-retest-c` | C fixed 单项复测 | 0 | 11s（03:17:06Z→03:17:17Z） | N-03 verified_resolved |
| `.tapjury/runs/t008-stop-all` | E.1 stop_all | 2 | ~10s（03:17:52Z→03:18:02Z，stop@+4s） | 3 BLOCKED + 1 NOT_RUN |
| `.tapjury/runs/t008-stop-case` | E.2 stop_case N-03 | 2 | ~16s（03:18:29Z→03:18:45Z，stop@+5s） | N-01/N-02 PASS + N-03 BLOCKED |
| `.tapjury/runs/t008-sigint` | E.4 SIGINT | 2 | ~12s（03:18:59Z→03:19:11Z，INT@+5s） | 3 BLOCKED，stop_reason=signal:SIGINT |

实际耗时：真实端到端运行合计约 118 秒（A 19s + B 50s + C 11s + stop_all 10s + stop_case 16s + SIGINT 12s）；另加夹具准备、F 六条校验（每条 1–2 秒）与 G 扫描（<1 秒），整体验收（含记录整理）约 10 分钟。

支持性日志/快照（均在 `.tapjury/t008/**`，不提交）：`run-good.stdout`、`run-buggy.stdout`、`retest-c.stdout`、`run-stop-all.stdout`/`.exit`、`run-stop-case.stdout`/`.exit`、`run-sigint.stdout`/`.exit`、`stop-*.stdout`、`handle-*.stdout`、`report-rebuild.stdout`、`status.stdout`、`scan.py`/`scan-output.txt`、`fixtures/`、`snapshots/`、`buggy-*.sha256`。
