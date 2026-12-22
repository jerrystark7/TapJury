# T-009R 复审报告：T-009 修复批次复核（候选 `4770580`）

| 项 | 值 |
| --- | --- |
| 任务编号 | T-009R 复审（TJReview） |
| 被审 SHA | `4770580b763f1db5b204aefee2db9b813515cfc4`（`main` 候选） |
| 原审查基线 | `ebe1e7d2bcd59a0f2e5b6c95ef3f88a899e1950f`（T-009 报告 `docs/reviews/T-009-review.md`，本文件不改旧报告） |
| 复审工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`，已 `git merge main` 到 `4770580`） |
| 复审日期 | 2026-12-22 |
| 修改范围 | 仅新增本文件 `docs/reviews/T-009R-rereview.md`；只读代码，未改任何生产实现、测试、共享契约或配置，未合并、未发布 |
| 结论 | **approve-with-findings** —— T-009 的 3 项 Major（M-01～M-03）均已修复并经本复审实测确认；m-02/m-04/m-06/m-08 及 n-01～n-03 仍按既定计划开放（不阻断本候选）；另记 8 项新增 Minor/Nit 发现（N-01～N-08），其中 E2E 安全门的残余绕过面按契约 §15.1 属范围限制，不阻断，但应在后续契约/实现中处理 |

## 1. 复审范围与方法

- 复审对象：`git diff ebe1e7d..4770580`（修复提交 `2fe8d27` / `0b312a6` / `f5299ae` + `docs/contracts.md` §15 + `docs/contracts-live.md` v2 + 共享 `safety.py`/`live.py`/`executor.py`/`models.py`/`paths.py` 扩展 + `docs/product/upgrade/**` 与 T-010 设备文件）。
- 逐项复核 T-009 报告中的 M-01、M-02、M-03、m-01、m-02、m-03、m-04、m-05、m-06、m-07、m-08、n-01～n-04。
- 顺带审查新增共享代码：`tapjury/shared/safety.py`、`tapjury/shared/live.py`、`Observation.viewport`、`ActionResult.meta`、`Safety.allowed_origins`、`Safety.extra_irreversible_patterns`、`is_safe_identifier`、`is_safe_run_id`，以及 `runner._normalize_obs` / `_TraceWriter.observation` 对新字段的兼容性。
- 在 `tjreview` 工作树本地复跑全量测试；在临时目录用仓库夹具与本地回环 HTTP/Chrome 脚本逐项复现。未访问外网、未调用真实模型、未操作真实个人数据、未修改任何既有运行目录（只读冒烟产物的核验在 `/tmp` 副本上进行）。
- T-010（`tapjury/device/**`）与 T-011（`docs/product/upgrade/**`）属于其他任务，随 `4770580` 一并出现但不在 T-009R 逐项复审范围（仅在集成影响处提及）。

### 1.1 实际验证命令与结果

| 命令 | 实际结果 |
| --- | --- |
| `uv sync` | 已同步（8 包，无变化） |
| `TAPJURY_HEADLESS=1 uv run pytest -q -rs` | **318 passed, 3 skipped in 33.40s**（与预期一致） |
| 同上 `-rs` | 3 个 skip：`tests/cli/test_e2e_pending.py:23,28`（仍为过期端到端占位，m-06 未本批修复）；`tests/core/test_live_smoke.py:20`（默认关闭的 live 冒烟，符合契约 §14） |
| M-01 复现（夹具：原/新证据编号重叠且步骤不同） | 见 §2.1 |
| M-02 复现（本地双 HTTP 服务 302 重定向） | 见 §2.2 |
| m-01 / m-05 复现（缺失/0 字节截图；无模型 CLI 运行） | 见 §2.4、§2.6 |
| m-03 复现（`Plan.from_json` 含 `../../escape` 等） | 见 §2.5 |
| 真实 Chrome 绕过面验证（`TAPJURY_HEADLESS=1`，临时本地 fixture） | 见 §2.3、§4 |
| 只读冒烟产物副本（`smoke3-buggy` + `smoke3-retest-C` 复制到 `/tmp`）用新报告代码重建 | 不崩溃；`platform_support.web=tested_in_this_run`；`comparison` 正确；Markdown 原报告证据为 `原报告 smoke3-buggy：E08、E09、E10`（纯文本） |

## 2. T-009 原问题逐项复核

| 编号 | 原严重度 | 状态 | 复核依据（摘要） |
| --- | --- | --- | --- |
| M-01 | Major | **已解决** | `tapjury/report/render.py:863-880` 原报告证据改为纯文本 `原报告 <run_id>：E…`，不再经新报告 `evidence_by_id` 解析；复现通过，新增回归测试 `tests/report/test_retest_comparison.py:537` 通过 |
| M-02 | Major | **已解决** | `tapjury/core/llm.py:43-69, 224-228` 自定义 `_NoRedirectHandler`，301/302/303/307/308 一律拒绝并返回脱敏 `LLMError`、不重试；本地双服务复现目标主机未收到任何请求/Authorization；tests 覆盖 5 种 3xx |
| M-03 | Major | **已解决（按契约 §15.1 范围）** | 提示边界 `tapjury/core/prompts.py:46`；执行器 click/select 阻断 `tapjury/web/executor.py:538-552`；runner 记录 `safety_blocked` 事件 `tapjury/core/runner.py:729-740`；`tapjury/shared/safety.py:19-89` 默认模式集只增不减；真实 Chrome 测试证明被阻断按钮计数不变；**残余绕过面见 N-01/N-02/N-03** |
| m-01 | Minor | **已解决** | `tapjury/report/build.py:296-330`（`_valid_screenshot`：存在且 >0 字节）；复现中缺失/0 字节截图 → `path=None`、summary 含“证据不可用”、Markdown 无链接并列证据缺口；测试 `tests/report/test_evidence_issues.py:160` 通过 |
| m-02 | Minor | **仍开放（计划内）** | `tapjury/cli.py:528-625` 未变（`git diff ebe1e7d..4770580 -- tapjury/cli.py` 为空）；契约 §15.4 已登记交 TJBridge；`build_retest_report` 的目录包含检查仍在报告阶段（`tapjury/report/build.py:1718-1726`） |
| m-03 | Minor | **已解决** | `tapjury/shared/models.py:19-28, 396-447`（`is_safe_identifier`：user_id/case_id/checkpoint id）；`tapjury/shared/paths.py:12-21`（`is_safe_run_id`）；`tapjury/core/runner.py:976-996`（run_id + `run_dir.resolve().is_relative_to(runs_dir.resolve())`）；`tapjury/web/executor.py:280-286, 293, 876`（case_id 防御校验）；复现全部拒绝 |
| m-04 | Minor | **仍开放（并入 T-015）** | 本批仅新增 `Safety.allowed_origins` 字段与校验（`tapjury/shared/models.py:370-389`），执行器尚未安装 `context.route` 拦截（`git diff -- tapjury/web/executor.py` 无路由改动）；契约-live §5 已定义，交 T-015 |
| m-05 | Minor | **已解决** | `tapjury/report/build.py:321-330, 1144-1147`：`platform_support.web` 仅当至少一个 case 的 trace 存在带非空有效截图文件的 observation 时为 `tested_in_this_run`；无模型 CLI 实跑复现为 `not_verified`，Markdown 注明“不得宣称已验证”；三类反例 + 正例测试通过 |
| m-06 | Minor | **仍开放（计划内）** | `tests/cli/test_e2e_pending.py:17-30` 仍为两条过期 skip；`docs/hosts/{codex,claude-code,deepseek-harness}.md:7,124`、`samples/notes-app/README.md:103`、`samples/notes-app/acceptance.md:6-7` 仍保留“待 T-004/T-006 合入/占位命令”字样；契约 §15.4 交 TJBridge 下批；`skills/tapjury/SKILL.md:135` 为条件句“若尚未合入”，不构成错误但可在下批统一 |
| m-07 | Minor | **已解决** | 新增 `tapjury/web/THIRD_PARTY_NOTICES.md`（jev-ultrafast MIT 全文与固定提交、browser-harness 仅核对 MIT、playwright Apache-2.0）；`tapjury/web/snapshot.js:1-43` 文件头保留 MIT 版权与全文；`tapjury/web/README.md:9-32` 记录核对日期与范围。注：上游许可证事实按仓库记录复核，本复审离线未独立联网复验 |
| m-08 | Minor | **部分解决** | `docs/engineering.md:32` 已改为 `~/orca/...`；仍含本机绝对路径：`docs/qa/T-005-notes-sample.md:8,48`、本批新增 `docs/qa/T-008-acceptance.md:10`、`samples/notes-app/acceptance.md:62`（`git grep -n "/Users/<本机用户名>"` 实查）；按 TJLead 说明由 TJQA 下批清理（契约 §15.6） |
| n-01 | Nit | **仍开放（暂缓）** | 契约 §15.6 记录；`browser/<case_id>/` 仍为 Chrome profile 目录，不入报告、`.gitignore` 忽略 |
| n-02 | Nit | **仍开放（暂缓）** | 契约 §15.6 记录；`tapjury/core/runner.py:588-618` 与 `tapjury/core/llm.py:32` 未变 |
| n-03 | Nit | **仍开放（暂缓）** | 契约 §15.6 记录；`tapjury/core/verdict.py:84-130` 未变 |
| n-04 | Nit | **已解决** | `tests/core/test_live_smoke.py:24-36`：显式 `TAPJURY_LIVE_TESTS=1` 且真实请求失败时 `pytest.fail`；未开启/未配置仍 skip；新增 `test_live_smoke_failure_semantics_with_fake_client` 覆盖三种语义并通过；`-rs` 显示默认运行仍仅 1 个 skip |

### 2.1 M-01 复核（已解决）

- 修复位置：`tapjury/report/render.py:863-880`（“原报告证据”改为 `原报告 <orig_run_id>：E01、E02、E03` 纯文本；不再调用 `_evidence_ref(..., evidence_by_id)`）；表格单元格 `render.py:832-845` 本就为纯文本编号。
- 复审复现（与原 T-009 同一夹具：原 N-03 steps 0/3/6，新 N-03 steps 0/5/9，编号均为 E01–E03 重叠）：`report.md` 实际输出
  ```text
      - 原报告证据：原报告 r-orig：E01、E02、E03
      - 本轮证据：[E01](evidence/N-03/step-0000.png)、[E02](evidence/N-03/step-0005.png)、[E03](evidence/N-03/step-0009.png)
  ```
  “原报告证据”行不含任何链接或新运行文件路径；`comparison.evidence_before == ["E01","E02","E03"]` 仍为原报告编号。新增回归测试 `tests/report/test_retest_comparison.py:538-656` 以同样重叠场景断言 `before_line` 不含 `](` 与 `step-0005/step-0009`，全部通过。
- 结论：**已解决**。

### 2.2 M-02 复核（已解决）

- 修复位置：`tapjury/core/llm.py:43-69`（`_NoRedirectHandler` 覆盖 301/302/303/307/308，抛 `HTTPError` 不跟随）、`llm.py:66-69`（`_open_url` 用该 handler 构造 opener）、`llm.py:224-228`（3xx 直接 `fatal_error`，不读 body、不重试、脱敏）。
- 复审复现（与原 T-009 同一本地双服务脚本：A 对 POST 返回 302 指向 B；合成令牌 `sk-SUPER…`）：
  ```text
  LLMError: model request failed (HTTP 302 redirect refused)
  token in err: False cause: None context: None
  redirect target seen: {}
  ```
  重定向目标服务 B 的 `do_POST`/`do_GET` 均未被调用，未收到 `Authorization`；异常无 `__cause__`/`__context__`。
- 测试：`tests/core/test_llm.py:454-536` 参数化 301/302/303/307/308（断言源端点仅收到 1 次 POST、目标记录为空、错误含 `HTTP <code>` 与 `redirect refused`、不含令牌）+ 正常回环端点仍可用测试；全量运行通过。
- 结论：**已解决**。

### 2.3 M-03 复核（按契约 §15.1 已解决；残余绕过面见新增发现）

- 已实现三层：
  1. **操作者提示**：`tapjury/core/prompts.py:46` 新增 “7. 不得执行真实支付、外部发信、删除、发布等不可逆操作；如果界面只有这类入口或目标要求这类操作，使用 blocked 说明原因。” 通用规则不含判据/检查点/版本信息；`tests/core/test_prompts.py:345-380` 断言其存在且隔离秘密值全部不出现（通过）。
  2. **执行器运行时阻断**：`tapjury/web/executor.py:538-552` 在 `click`/`select` 前用最近观察元素的 `name`/`value` 调用 `match_irreversible(..., extra_patterns=...)`，`extra_patterns` 读取自 `<run_dir>/plan.json` 的 `safety.extra_irreversible_patterns`（`executor.py:257-278`，缺失/损坏回退空且不崩溃）；命中返回 `ActionResult(ok=False, error="safety-blocked: <pattern> in <name>")` 并附新 step 观察/截图；不执行 UI 动作。
  3. **共享模式集 + 轨迹**：`tapjury/shared/safety.py:19-89`（`DEFAULT_IRREVERSIBLE_PATTERNS` 覆盖支付/购买/订单/结算/转账/充值/提现、删除/清空/注销、发信/群发、发布/公开分享及英文；`extra_patterns` 只追加；大小写不敏感子串）；`tapjury/core/runner.py:729-740` 对 `safety-blocked:` 前缀强制 `ok=False` 并在该步 action 之后追加 `{"kind":"event","event":"safety_blocked","detail":"<脱敏错误>"}`；`tests/core/test_runner.py:878-953` 验证事件顺序、脱敏、judge 可见、无泄漏（通过）。
- 真实 Chrome 测试（本机 `TAPJURY_HEADLESS=1`，全量通过）：`tests/web/test_web_executor.py:511-622` 断言“立即支付/删除记录/发送邮件/发布内容”四个按钮与“删除方式/操作模式”两个下拉被阻断、页面 `点击次数：0|选择次数：0` 不变且有新截图；“保存草稿/新建笔记/排序方式”正常执行；`extra_irreversible_patterns=["导出"]` 生效、坏 plan.json 回退默认集。
- 结论：**已解决（契约 §15.1 定义的 click/select 目标 name+value 范围）**。
- **残余风险（如实记录，契约 §15.1 明确排除或未覆盖，复审实测）**：
  - `select` 的**被选选项**不在检查范围：实测（真实 Chrome，临时本地页）`<select aria-label="操作">` 当前值 `draft`（名称“操作”、当前值“draft”均不命中），`select` 请求值 `publish` → `ok=True`、页面 `selected=1`（见 N-01）。
  - `press_key` 不在检查范围：实测 `click` 安全文本框 → `press_key Tab` → `press_key Enter` 激活聚焦的“删除记录”按钮 → `ok=True`、页面 `deleted=1`（见 N-02）。
  - 默认模式词表不覆盖若干常见危险/确认标签：实测 `match_irreversible` 对 `"发送"`、`"Send"`、`"Pay"`、`"Payment"`、`"Clear"`、`"Remove"`、`"Confirm"`、`"确认"`、`"OK"`、`"订阅"`、`"续费"` 均返回 `None`（见 N-03）；且纯子串匹配对“删 除”式插入空格/全角/繁体写法等无效。该防线是启发式纵深防御，不是沙箱；文档与报告不应宣称“不可逆动作已可完全阻止”。

### 2.4 m-01 复核（已解决）

- 修复位置：`tapjury/report/build.py:296-330`（`_valid_screenshot`：`_safe_rel_path` + `_safe_join` + `is_file()` + `st_size > 0`；`screenshot()`、`has_real_observation()`、`screenshot_count()` 统一使用）。
- 复审复现（夹具 `create_pngs=False` 且把 step-0000 置为 0 字节）：`evidence` 结果为 `[('E01', None, True), ('E02', None, True), ('E03', None, True)]`（path 全为 null、summary 均含“证据不可用”）；`report.md` 含“证据缺口：”、不含 `evidence/N-03/step-*.png` 链接；`sessions[].screenshot_count=0`（无有效文件）。新增回归测试 `tests/report/test_evidence_issues.py:160-222`（缺失文件 + 0 字节 + 有效文件混合）通过。
- 结论：**已解决**。

### 2.5 m-03 复核（已解决）

- 复审复现：`Plan.from_json` 对 `cases[0].case_id="../../escape"` → `rejected: cases[0].case_id contains unsafe characters…`；`users[0].user_id="U/1"` → 拒绝；`evidence_required[0].id="../cp"` → 拒绝。
- 代码核对：
  - `tapjury/shared/models.py:19-28` `IDENTIFIER_RE = ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$` + 不含 `..`；`Plan.validate` 于 `models.py:396-401`（user_id）、`416-422`（case_id）、`441-447`（checkpoint id）调用。
  - `tapjury/shared/paths.py:12-21` `is_safe_run_id`（`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$` + 不含 `..`）；`tapjury/core/runner.py:976-996` 校验 `run_id` 并校验 `run_dir.resolve()` 严格位于 `Path(runs_dir).resolve()` 之下（在创建目录/写文件之前），拒绝 `../escape`、绝对路径、symlink 越界；`tests/core/test_runner.py:987-1055` 覆盖 13 种非法 run_id 与 symlink 越界。
  - `tapjury/web/executor.py:280-286, 293, 876` 对 `case_id` 做同样校验并在创建 profile 之前抛 `WebExecutorError`；单元测试覆盖非法/合法 id。
- 结论：**已解决**。

### 2.6 m-05 复核（已解决）

- 修复位置：`tapjury/report/build.py:1144-1147`（`product["platform"] == "web" and any(state.trace.has_real_observation() for state in states)`）；`tapjury/report/render.py:689-690` 增加 Web 未达门槛说明。
- 复审复现：清空全部 LLM 环境变量执行 `uv run tapjury run --plan samples/notes-app/plans/plan.good.json --runs-dir /tmp/... --run-id r-nomodel --json` → 退出码 2，`counts.blocked=3`，`sessions[].screenshot_count=0`，`platform_support == {web: not_verified, desktop: not_verified, android: not_verified, ios: not_verified}`；`report.md` 输出 `Web / 真实 Chrome（web）：not_verified（未验证）` 与 `本轮未记录带非空截图的真实 observation 事件，Web 不得宣称已验证。`。
- 正例：`tests/report/test_counts_and_scope.py:73-88, 195-216` 用存在非空 PNG 的 observation 断言 `web=tested_in_this_run`；缺失文件/0 字节/null 截图三反例断言 `not_verified`（全部通过）。旧 `smoke3-buggy` 副本在新代码下仍为 `tested_in_this_run`（PNG 存在）。
- 结论：**已解决**。

### 2.7 m-07、n-04 复核

- **m-07（已解决）**：`tapjury/web/THIRD_PARTY_NOTICES.md` 记录 jev-ultrafast（MIT，`Copyright (c) 2026 Browser Use`，固定提交 `86e0096…`，仅复用 `snapshot.js` 语义）、browser-harness==0.1.13.1（仅核对未采用，MIT）、playwright==1.66.1（Apache-2.0）；`tapjury/web/snapshot.js:1-43` 文件头保留 MIT 全文与修改说明；`tapjury/web/README.md` 与 `executor.py` 模块头同步记录。复审未联网独立复核上游 `LICENSE` 事实，按仓库记录认可。
- **n-04（已解决）**：`tests/core/test_live_smoke.py:24-36` 请求失败改 `pytest.fail`；未开启/未配置保持 skip；新增 `test_live_smoke_failure_semantics_with_fake_client` 断言三种情形；全量测试通过。

### 2.8 仍开放项确认（不属本批阻断，按 TJLead 说明）

| 项 | 位置/现状 | 归属 |
| --- | --- | --- |
| m-02 | `tapjury/cli.py:528-625` `_cmd_retest` 未校验 `--runs-dir` 相对原运行目录的包含关系；`build_retest_report` 仍在报告阶段拒绝（`tapjury/report/build.py:1718-1726`）；契约 §15.4 | TJBridge 下批 |
| m-04 | 执行器尚未安装 `context.route` 拦截；仅新增 `Safety.allowed_origins` 校验（`tapjury/shared/models.py:370-389`）；契约-live §5 | T-015 |
| m-06 | `tests/cli/test_e2e_pending.py:17-30` 仍两条过期 skip；`docs/hosts/*.md:7,124`、`samples/notes-app/README.md:103`、`samples/notes-app/acceptance.md:6-7` 过期文案仍在；契约 §15.4 | TJBridge 下批 |
| m-08 | `docs/qa/T-005-notes-sample.md:8,48`、`docs/qa/T-008-acceptance.md:10`、`samples/notes-app/acceptance.md:62` 仍含 `/Users/<本机用户名>/...`；`docs/engineering.md:32` 已修 | TJQA 下批 |
| n-01/n-02/n-03 | 契约 §15.6 已记录暂缓；相关代码未变 | 后续升级评估 |

`docs/contracts.md` §15.5 的停止口径裁定（停止后不得再执行 UI 动作或产生新 observation；在途模型调用允许记 `decision` + `action(ok=false,"stopped before action")` 后 `stopped`→BLOCKED）与现有实现一致：`runner.py` 在决策前、动作前两次检查 `_active_stop`，`WebSession.act` 检查 `_stop_event`，`tests/core/test_runner_stop.py` 与 `tests/cli/test_stop_status.py` 通过。

## 3. 新增共享代码审查

- **`tapjury/shared/safety.py`**：`DEFAULT_IRREVERSIBLE_PATTERNS` 仅增不减（`match_irreversible` 先默认集后 extras，无法关闭默认集）；`extra_patterns` 过滤非字符串/空白；空文本返回 None。未见安全边界回归；覆盖缺口见 N-03。
- **`tapjury/shared/models.py`**：`is_safe_identifier` 正确限制首字符 alnum、长度 1–64、禁止 `..`；`Safety.allowed_origins` 校验 scheme/host/path/query/fragment/userinfo 并要求回环（除非 `allow_remote`），**但未校验端口**（见 N-04）；`Safety.from_dict` 对非字符串 extras 的强制转换见 N-08。
- **`tapjury/shared/paths.py`**：`is_safe_run_id` 正确；与 `run_plan` 的 `resolve()/is_relative_to` 组合可防 `..`、绝对路径与 symlink 越界（测试验证）。未见回归。
- **`tapjury/shared/executor.py`**：`Observation.viewport` 仅在非 None 时序列化、反序列化校验 int（排除 bool）否则 None，旧数据兼容；`ActionResult.meta` 追加为带默认值字段，位置参数兼容。**注意**：`tapjury/core/runner.py:338-347` 的 `_normalize_obs` 未传递 `viewport`，`tapjury/core/runner.py:128-140` 的 trace `observation` 事件也不写 `viewport`（见 N-05）。
- **`tapjury/shared/live.py`**：事件类型/状态集合与契约-live §3 一致；`LiveJournal` 线程安全、逐条 flush、续写 seq；`read_events` 容忍坏尾行、缺文件返回 `[]`。发现三处健壮性小问题（见 N-06/N-07）。
- **`docs/contracts-live.md`**：§3/§4/§5/§6 的接口与当前共享字段一致；`Safety.allowed_origins` 被定义为 entry origin 的扩展（§5），实现待 T-015。§8 CLI/Skill 与 T-017、§9 样例与 T-019 待后续批次。
- **`docs/product/upgrade/**`**：T-011 产品文档随本候选合入，本复审只核对与契约-live/用户身份表无冲突（main 末提交 `4770580` 已将 U1–U5 身份对齐 `brand.md`），未做产品设计审查。

## 4. 新发现（按严重度）

| 编号 | 严重度 | 位置 | 摘要 |
| --- | --- | --- | --- |
| N-01 | Minor（残余绕过，契约 §15.1 范围限制） | `tapjury/web/executor.py:538-552, 622-668` | `select` 安全门只检查 select 元素的 name 与当前 value，不检查被选 option 的 value/label，可从安全下拉选择危险选项 |
| N-02 | Minor（残余绕过，契约 §15.1 明确排除） | `tapjury/web/executor.py:677-692, 808-811` | `press_key` 不经安全门；Tab 聚焦 + Enter 可激活界面上被阻断的危险按钮 |
| N-03 | Minor（残余风险） | `tapjury/shared/safety.py:19-69, 72-89` | 默认模式词表不覆盖“发送/Send/Pay/Payment/Clear/Remove/Confirm/确认/订阅/续费”等常见标签；纯子串匹配可被插入空格/全角/繁体绕过 |
| N-04 | Minor | `tapjury/shared/models.py:370-389` | `allowed_origins` 校验不检查端口合法性/范围：`http://127.0.0.1:abc`、`:99999`、`:0` 均通过 `Plan.validate` |
| N-05 | Minor（跨模块集成，交 T-014/T-015） | `tapjury/core/runner.py:338-347, 128-140` | 新共享字段 `Observation.viewport` 在 `_normalize_obs` 与 trace observation 写出时被丢弃；T-015 填充后若不同步修改，live/trace 的 viewport 将恒为 null |
| N-06 | Nit | `tapjury/shared/live.py:47-70, 76-84, 100-114` | 残尾（无换行）+ 续写会损坏新事件；`read_events(since="1")` 抛 TypeError；close 后 `emit` 静默丢弃 |
| N-07 | Nit | `tapjury/shared/live.py:91-114` | `LiveJournal.emit` 不内置脱敏，靠调用方（runner）保证；建议收口或加测试约束 |
| N-08 | Nit | `tapjury/shared/models.py:264-270, 367-369` | `Safety.from_dict` 用 `_str_list` 把 `extra_irreversible_patterns` 的非字符串项强转字符串（如 `[5]`→`"5"`），与 Web 加载器只接受 str 不一致 |

### N-01 `select` 安全门不检查被选选项（Minor · 实测可绕过）

- **位置**：`tapjury/web/executor.py:538-552`（安全门只传 `element.name`、`element.value`）；`executor.py:622-668`（select 分支按 `action.value`/label 选 option 后 `select_option`）。
- **影响**：名为“操作”“模式”等正常标签、当前值安全的 `<select>`，选择“发布/删除”等危险选项时不会被阻断，绕过不可逆动作防线；契约 §15.1 的检查口径（目标元素 name+value）未覆盖被选选项。
- **复现（实测，真实 Chrome 无头 + 临时本地页）**：`<select aria-label="操作">` 选项 `draft`（默认）/`publish`；`obs0` 为 `('e1','combobox','操作','draft')`；`session.act(Action(type="select", target="e1", value="publish"), 1)` 返回 `ok: True | err: None | state selected=1: True`。
- **建议**：安全门对 `select` 同时检查 `action.value` 与所选 option 的 label（可从页内 `_RESOLVE_JS` 返回的 `options` 中按 `action.value` 取匹配项），并同步修订契约 §15.1 与单测。
- **应补回归测试**：安全名称/安全当前值的下拉选择危险选项被阻断且 `selects` 计数不变；安全选项仍可执行。

### N-02 `press_key` 不经过安全门，Tab+Enter 可触发危险按钮（Minor · 实测可绕过）

- **位置**：`tapjury/web/executor.py:677-692`（`_act_press_key` 直接 `page.keyboard.press(key)`）；`executor.py:808-811`（仅 click/fill/select 走 `_act_targeted` 安全门）。
- **影响**：操作者先 `click` 一个安全可聚焦元素，再用 `press_key("Tab")` 把焦点移到“删除记录”等按钮，再 `press_key("Enter")`/`Space` 激活；页面上被 click 阻断的危险动作可经键盘触发。契约 §15.1 明确写“`fill` / `press_key` … 不在此检查范围”，属契约取舍；在真实产品（可 Tab 导航）中该绕过可直接发生。
- **复现（实测，真实 Chrome 无头 + 临时本地页）**：页面有 `input aria-label="搜索"` 与 `<button>删除记录</button>`；`click` 文本框 `ok=True` → `press_key Tab` `ok=True` → `press_key Enter` `ok=True`，观察文本 `deleted=1`。
- **建议**：在契约中评估把 `press_key`（至少 Enter/Space/点击类快捷键）纳入检查：按键前读取当前 `document.activeElement` 的可见名称/角色并用 `match_irreversible` 判定；或在 `fill` 后也不放宽。至少在产品/验收文案中明确“防线是启发式纵深防御，不保证阻止所有不可逆操作”。
- **应补回归测试**：Tab 聚焦到“删除记录”后按 Enter 被阻断且计数不变；普通按键（Enter 提交搜索等）不受影响。

### N-03 默认模式词表覆盖不足（Minor · 残余风险）

- **位置**：`tapjury/shared/safety.py:19-69`（默认模式集）、`safety.py:72-89`（`match_irreversible`）。
- **实测**：`match_irreversible` 对 `"发送"`、`"Send"`、`"Pay"`、`"Payment"`、`"Clear"`、`"Remove"`、`"Confirm"`、`"确认"`、`"OK"`、`"订阅"`、`"续费"` 返回 `None`；仅 `"pay now"`、`"send email"`、`"send message"`、`"提交订单"`、`"确认订单"`、`"删除…"` 等组合命中。插入空格/全角/繁体写法也不命中。
- **影响**：常见短标签（尤其“发送”“Send”“Pay”“Clear”）可能漏拦；“发布/删除/支付/购买/结算/充值/提现/注销/群发/发送邮件”等已覆盖。
- **建议**：把常见短词加入默认集（注意误伤，如“发送”可能需要结合 `fill` 里的目标邮箱/内容或动作上下文）；在文档/Skill 中说明启发式边界，不把该列表当作完备安全策略。
- **应补回归测试**：为新增词条补正例；明确列出已知不覆盖的泛化标签，防止回归误以为完备。

### N-04 `Safety.allowed_origins` 校验未检查端口（Minor）

- **位置**：`tapjury/shared/models.py:370-389`。
- **复现（实测）**：`Plan.from_json` 接受 `safety.allowed_origins = ["http://127.0.0.1:99999"]`、`["http://127.0.0.1:abc"]`、`["http://127.0.0.1:0"]`；均原样存入 `Safety.allowed_origins`。`parsed_origin.port` 在非法端口时访问会抛 `ValueError`，实现方若未捕获会导致异常；`:0`/`:99999` 不是可连接端口。
- **影响**：T-015 按 §5 计算 origin 并做 route 拦截时，非法端口 origin 永远无法匹配或触发异常，形成配置不一致（不是越权放行，因为不会命中任何真实请求的 origin）。
- **建议**：校验时访问 `parsed_origin.port`（捕获 `ValueError` → PlanError）并要求 `1 <= port <= 65535`（缺省时按 scheme 默认端口 80/443 计算）；同时在规范中明确 origin 字符串规范化（host 小写、默认端口省略、去掉尾 `/`）供 T-015 复用。
- **应补回归测试**：非法端口与非数字端口被 `Plan.validate` 拒绝；合法 IPv4/IPv6/带端口/无端口（默认端口）通过并能被 T-015 的规范化函数比较。

### N-05 `Observation.viewport` 在 core 归一化与 trace 写出中被丢弃（Minor · 交 T-014/T-015）

- **位置**：`tapjury/core/runner.py:338-347`（`_normalize_obs` 构造 `Observation(...)` 未传 `viewport`）；`tapjury/core/runner.py:128-140`（`_TraceWriter.observation` 只写 step/url/title/app_state/text/elements/screenshot，不写 `viewport`）。
- **影响**：当前无消费者，故不是本批回归；但 `docs/contracts-live.md` §3 要求 live `observation` 事件带 `viewport`、§6 说明 trace observation 可带 `viewport`（可选）。T-015 让 `WebExecutor.observe/act` 在 `Observation.viewport` 填入真实视口后，若 T-014 不修改上述两处，runner 归一化会静默丢失 viewport，导致 live 前端无法校准坐标（且 trace 中也无该可选字段）。
- **建议**：T-014 在 `_normalize_obs` 中保留 `viewport`（从 `raw.viewport` 或 dict 读取并按 int/bool 校验），`_TraceWriter.observation` 在非 None 时写出 `viewport`；补单测（executor 返回 viewport → live/trace 保留）。
- **应补回归测试**：假执行器返回带 `viewport={"width":1280,"height":800}` 的 Observation，断言 trace observation 事件与 live observation 事件携带该值；旧 None 值不写/为 null 兼容。

### N-06 `LiveJournal` 残尾续写损坏 / `since` 非整数 / close 后静默丢弃（Nit）

- **位置**：`tapjury/shared/live.py:47-70`（`read_events`），`76-84`（`LiveJournal.__init__` 以 `"a"` 打开），`100-114`（`emit`）。
- **复现（实测）**：先写入 seq=1 事件，再向文件追加无换行残行 `{"seq": 2, "partial`；重新 `LiveJournal(tmp, "r-1").emit("run_finished", ...)` 后文件尾行变为 `{"seq": 2, "partial{"schema_version":1,"seq":2,...}`，`read_events` 仅返回 `[(1,'status')]`（新事件因拼接损坏被丢弃，且 seq 2 重复占用）。另：`read_events(tmp, since="1")` 抛 `TypeError`（`event["seq"] > since`）；`close()` 后 `emit()` 仍递增 seq 并返回事件但不写文件。
- **建议**：`__init__` 打开前检查文件末字节，若非 `\n` 先补写换行（或截断残尾）；`read_events` 将 `since` 强制 `int`（非法按 0 或抛明确异常，由服务端校验）；`emit` 在已 close 时抛 `RuntimeError` 或至少不返回成功假象。
- **应补回归测试**：残尾 + 续写后旧事件保留且新事件可读；`since` 非整数行为明确；close 后 emit 行为明确。

### N-07 `LiveJournal.emit` 不内置脱敏（Nit）

- **位置**：`tapjury/shared/live.py:91-114`。
- **影响**：契约-live §3 要求“所有字符串先按 §13 脱敏、绝不包含模型原始输出或思考”，但共享 `emit` 不做任何脱敏/字段白名单，只靠未来调用方（T-014 runner）自觉；若 T-013 服务或后续模块直接写入，事件流/SSE 可能泄露。`data` 为 `dict(data or {})` 浅拷贝，嵌套内容原样写入。
- **建议**：让 `LiveJournal` 接受脱敏 literals（或在 `emit` 内对字符串做 `redact_text`），并对事件类型做 `data` 字段白名单/必填校验（契约-live §3 已冻结字段），用单测约束“thought 不进 live 日志”。
- **应补回归测试**：传入含邮箱/主目录/sk-/safety.redact 字面量的 data，断言落盘与返回值均脱敏；未知字段或 thought 字段被拒绝/剥离。

### N-08 `Safety.from_dict` 对 `extra_irreversible_patterns` 非字符串项强转（Nit）

- **位置**：`tapjury/shared/models.py:264-270`（`_str_list(data.get("extra_irreversible_patterns"))`）、`367-369`（校验只看 `_is_text`）。
- **影响**：JSON `extra_irreversible_patterns: [5]` 会被 `_str_list` 转为 `["5"]` 并通过 `Plan.validate`，而 `tapjury/web/executor.py:257-278` 的加载器只接受 `isinstance(item, str)`，两处语义不一致（校验接受的 plan 在执行器中静默少一条规则）。
- **建议**：`Safety.from_dict` 保留原始列表元素类型，由 `Plan.validate` 要求 `isinstance(item, str) and item.strip()`；或统一使用与执行器相同的过滤规则。
- **应补回归测试**：`extra_irreversible_patterns: [5]`、`[None]`、`["  "]` 均被 `Plan.validate` 拒绝；纯字符串列表正常往返。

## 5. 契约符合性（§15 与 contracts-live 共享部分）结论

| 条款 | 结论 | 说明 |
| --- | --- | --- |
| §15.1 不可逆动作运行时防线 | ✅ 符合（有残余风险 N-01～N-03） | 默认集/扩展集、click/select 阻断（未执行 + 新观察与截图）、提示边界、`safety_blocked` 事件、`action ok=false` 与脱敏均按条款实现；条款本身排除 `fill/press_key` 且只检查元素 name/value |
| §15.2 标识符与运行目录安全 | ✅ 符合（N-04 为 allowed_origins 端口校验补充） | `is_safe_identifier` / `is_safe_run_id` / `Plan.validate` / `run_plan` 包含关系校验 / `WebExecutor` case_id 校验均已落地并有测试 |
| §15.3 报告修正（M-01、m-01、m-05） | ✅ 符合 | 三项均通过复审复现与新增回归测试 |
| §15.4 CLI 修正（m-02、m-06） | ⏳ 待 TJBridge 下批 | 本候选 `tapjury/cli.py` 与 `tests/cli` 未变 |
| §15.5 停止口径 | ✅ 符合 | 现有 runner/executor 与测试符合裁定，无需改实现 |
| §15.6 暂缓项 | ✅ 记录一致 | m-04 并入 T-015；n-01/n-02/n-03 暂缓；m-08 中 `docs/engineering.md` 已修，`docs/qa/**`、`samples/notes-app/**` 待 TJQA |
| contracts-live §3 `shared/live.py` | ⚠️ 基本符合，有 N-06/N-07 | 事件类型、字段结构、seq/ts/run_id/type/data、flush、尾行容忍、续写 seq 均具备；残尾续写/`since` 类型/emit 脱敏与 close 语义见新增发现 |
| contracts-live §5 `Observation.viewport` / `ActionResult.meta` | ✅ 共享类型符合；⚠️ N-05 | 可选字段与序列化兼容；执行器几何采集与 origin 拦截属 T-015 未实现；core 侧归一化丢弃 viewport 需 T-014 处理 |
| contracts-live §8 `Safety.allowed_origins` 共享校验 | ⚠️ 基本符合，有 N-04 | 回环限制、scheme/host/path/query/fragment/userinfo 校验正确；端口未校验 |

## 6. 结论与仍开放项

- **结论：`approve-with-findings`**。T-009 的三项 Major（M-01 复测原报告证据错链、M-02 LLM 重定向转发令牌、M-03 不可逆动作防线缺失）均已修复并经本复审独立复现确认；m-01、m-03、m-05、m-07、n-04 也已解决。无 Blocker，可继续升级实现批 A（T-014/T-015/T-016）与后续批次。
- **仍开放（已知、已排期，不阻断本候选）**：
  - m-02、m-06 → TJBridge 下批（`tapjury/cli.py:528-625`、`tests/cli/test_e2e_pending.py:17-30`、`docs/hosts/*.md:7,124`、`samples/notes-app/README.md:103`、`samples/notes-app/acceptance.md:6-7`）。
  - m-04 → T-015 授权 origin 拦截（契约-live §5；当前仅共享 `Safety.allowed_origins` 校验）。
  - m-08 → `docs/qa/T-005-notes-sample.md:8,48`、`docs/qa/T-008-acceptance.md:10`、`samples/notes-app/acceptance.md:62` 由 TJQA 下批清理（`docs/engineering.md:32` 已修）。
  - n-01/n-02/n-03 → 契约 §15.6 记录暂缓。
- **新增发现处理建议**：N-01、N-02、N-03 属安全门残余绕过/词表覆盖，建议在下一次契约修订中评估（至少明确“启发式纵深防御”的宣称边界，勿在对外文档宣称完全阻止不可逆操作）；N-04、N-05 建议分别在 T-015、T-014 同批修正；N-06、N-07、N-08 建议在 T-013/T-014 落盘 `/live` 前修正；均为 Minor/Nit，不阻断。
- 修复/新增提交后如需再次确认 N-01～N-05 的改动，可将新差异与新候选 SHA 交我复审。

## 7. 未验证项与限制

1. 未由审查员发起真实模型端到端运行（无外部网络/模型调用）；真实 Chrome + 真实模型的端到端结论仍以 TJLead 冒烟与 TJQA T-008/T-019 为准。
2. M-02 的复现使用本地回环双服务与合成令牌；未对真实/远程网关的重定向行为做外部验证。
3. m-07 的上游许可证事实（jev-ultrafast、browser-harness、playwright）按仓库内 `THIRD_PARTY_NOTICES.md`/README 记录复核，未联网独立核对上游原始 LICENSE。
4. T-010（`tapjury/device/**`）与 T-011（`docs/product/upgrade/**`）随 `4770580` 合入但不属 T-009R 逐项复审范围，未做深入审查/实机验证。
5. `contracts-live` 的 T-013/T-014/T-015/T-016/T-017 能力尚在开发中（本地 Web 服务、自动规划、live 发射、几何与 origin 拦截、官网/实况/报告前端、Skill 可视化），本复审只核对了本候选已落地的共享契约与类型；未验证任何尚未实现的升级功能。
6. 运行产物中 `browser/<case_id>/` Chrome profile 日志含本机路径的问题（n-01）未变，仍为暂缓项；截图内容脱敏仍依赖合成数据，无图像级检查。

## 8. 证据索引

- 全量测试：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → 318 passed, 3 skipped（33.40s）。
- M-01 复现：临时目录合成原/新运行（原 N-03 steps 0/3/6；新 steps 0/5/9；编号重叠），`new/report.md` 原报告证据行为 `原报告 r-orig：E01、E02、E03`，无新运行链接。
- M-02 复现：本地回环 A(302→B)/B 双服务 + 合成令牌，`LLMError: model request failed (HTTP 302 redirect refused)`，`redirect target seen: {}`，`__cause__`/`__context__` 为 None。
- M-03 复现：真实 Chrome 无头临时 fixture：select `value="publish"`（name=操作、当前值=draft）返回 `ok=True`、`selected=1`；click 安全输入框 → Tab → Enter 返回 `ok=True`、`deleted=1`；`match_irreversible` 词表缺口实测输出见 §4 N-03。
- m-01 复现：夹具缺 PNG + 0 字节 PNG → `evidence` 三项 `path=None` 且 summary 含“证据不可用”；`report.md` 无对应链接、有“证据缺口：”。
- m-03 复现：`Plan.from_json` 拒绝 `case_id="../../escape"`、`user_id="U/1"`、checkpoint `"../cp"`。
- m-05 复现：清空 LLM 环境变量运行 `tapjury run`（退出码 2、3 BLOCKED、0 截图）→ `platform_support.web == "not_verified"`，Markdown 含“Web 不得宣称已验证”说明。
- N-04 复现：`Plan.from_json` 接受 `allowed_origins=["http://127.0.0.1:99999"]`、`["http://127.0.0.1:abc"]`、`["http://127.0.0.1:0"]`。
- N-06 复现：`LiveJournal` 残尾续写后文件尾行拼接损坏、`read_events` 仅见 seq 1；`read_events(since="1")` 抛 `TypeError`。
- 只读冒烟副本：`smoke3-buggy` / `smoke3-retest-C` 复制到 `/tmp` 后用新代码重建报告，`comparison` 与 `platform_support` 正确，Markdown 原报告证据为纯文本。
- 本报告文件：`docs/reviews/T-009R-rereview.md`（`role/tjreview` 本地提交，未 push）。
