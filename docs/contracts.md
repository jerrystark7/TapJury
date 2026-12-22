# TapJury 共享契约（v1，冻结）

负责人：TJLead。`tapjury/shared/**` 中的代码是本契约的可执行形式；本文档补充语义与边界。任何角色不得修改 `tapjury/shared/**`、`pyproject.toml`、`uv.lock`、`.gitignore`；需要变更时在回报中提出，由 TJLead 修改后各工作树 `git merge main`。

## 1. 通用

- `SCHEMA_VERSION = 1`：plan、run、verdicts、report 的 `schema_version` 字段。
- 状态只有四种：`PASS`、`FAIL`、`BLOCKED`、`NOT_RUN`（`tapjury.shared.models.Result`），不设“部分通过”。
- 范围两种：`must`（必测）与 `explore`（探索，默认不运行、不计入必测分母）。
- 优先级：`P0` 确认的数据丢失/严重隐私或安全损害；`P1` 关键任务无法完成或结果错误；`P2` 有明确额外成本的体验问题。映射：`data_loss→P0`，`functional→P1`，`ux→P2`（`PRIORITY_BY_CATEGORY`）。
- 所有时间为 UTC ISO-8601（`tapjury.shared.paths.utc_now()`）。

## 2. 计划 `plan.json`（输入）

结构见 `tapjury.shared.models.Plan`（`Target`、`UserProfile`、`Case`、`Acceptance`、`EvidenceCheckpoint`、`Safety`）。校验失败抛 `PlanError`，CLI 退出码 3。`Plan.load(path)` 读取并校验。

**字段规则**

- `target.name`：产品展示名（如“本地笔记”）；`target.version`：不透明标签（A/B/C），不得写“缺陷版”等性质。
- `target.entry`：Web 必须是 http(s) URL；默认只允许回环主机 `localhost`/`127.0.0.1`/`::1`（`safety.allow_remote=true` 才放开）。`platform` 为 `web|desktop|android|ios`。
- `target.seed_scheme`：`none` 或 `url-query-b64json`。后者表示执行器用初始资料准备用户起点：把 `user.seed`（任意 JSON 对象）按 `base64url(无填充, 紧凑 UTF-8 JSON)` 编码，打开 `entry?seed=<编码>`（entry 已有查询串时用 `&`），等待加载后，再打开干净的 `entry` 作为第 0 步观察。被测应用须在加载时读取 `seed`、写入自身测试存储、清理地址栏。`user.seed` 非空时 `seed_scheme` 不能是 `none`。
- `users[]`：`user_id`（U1…）、`name`（如“新手”）、`persona`（性格与习惯）、`seed`（初始测试资料，可选）。
- `cases[]`：`case_id`（如 N-01，复测沿用）、`title`、`feature`、`priority`、`scope`、`user_id`（必须已定义）、`goal`（给 AI 用户的自然语言目标）、`preconditions`（测试资料/前置说明）、`acceptance`（`pass_when`/`fail_when`/`blocked_when`，只给判定器与报告，绝不传给操作用户）、`evidence_required[]`（`id` + `when`，判定必须逐项引用的可见证据检查点，至少 1 个）。
- `safety`：`environment` 必须 `local`；`allow_irreversible` 必须 `false`（true 直接拒绝）；`redact` 为额外需要脱敏的字面量列表。
- 至少 1 个 `must` case；`case_id`、`user_id`、检查点 `id` 各自唯一。

**信息隔离（硬规则）**：操作者（operator）只能得到 `user.name`、`user.persona`、`case.goal`、`case.preconditions`、初始资料 Seed 产生的界面、自己的历史动作与观察结果。不得传入 `acceptance`、`evidence_required`、`target.version`、`target.name` 以外的版本/缺陷提示、历史报告、源码、隐藏存储、测试答案。判定器（judge）得到 `acceptance`、`evidence_required` 与轨迹。

## 3. 运行目录布局

默认 `--runs-dir .tapjury/runs`；一次运行一个目录 `runs/<run_id>/`，`run_id` 默认 `r-<UTC YYYYMMDDTHHMMSSZ>-<4hex>`（`new_run_id()`）。运行目录一经写定不修改（`handled.json` 与重生成的 report 除外）。

```text
<run_dir>/
  plan.json                 本次运行的计划快照（TJCore 写入）
  run.json                  运行元数据（TJCore 写入，见 §7）
  verdicts.json             每项必测的判定（TJCore 写入，见 §7）
  sessions/<case_id>/
    trace.jsonl             轨迹事件流（见 §6）
    session.json            会话摘要（见 §7）
  evidence/<case_id>/step-<step:04d>.png   观察截图（TJWeb 写；closed 无截图）
  browser/<case_id>/…       该 case 的隔离 Chrome profile（不入报告）
  control.json              停止控制（可选，见 §11）
  handled.json              勾选状态（可选，见 §9）
  report.json / report.md   TJReport 生成（见 §9）
```

路径一律用 `tapjury.shared.paths.RunPaths`。报告与轨迹中的证据路径相对 `<run_dir>`，如 `evidence/N-03/step-0006.png`。

## 4. 执行器接口（TJWeb 实现，TJCore 调用）

见 `tapjury.shared.executor.py`：`Executor.start_session(case, user) -> Session`；`Session.observe(step) -> Observation`；`Session.act(action, step) -> ActionResult`；`Session.stop()`；`Session.close()`。构造函数冻结为：

```python
from tapjury.web import WebExecutor
executor = WebExecutor(run_dir: Path, target: Target)
```

`action_scheme`（冻结）：`click`、`fill`、`select`、`press_key`、`wait`、`open_app`、`close_app`、`done`、`blocked`。字段：`target`（当前观察的元素 id，如 `e3`）、`text`（fill 文本）、`value`（select 值）、`key`（如 `Enter`）、`summary`（done 摘要）、`reason`（blocked 原因）。`Action.validate()` 返回错误或 None。

**Observation 语义**

- `step`：由 TJCore 给出的单调轮次号。第 0 步为 `start_session` 后的初始观察；之后每执行一次动作产生一个新观察，`step` 递增（失败的执行器级动作同样产生新观察）。
- `app_state`：`open` 或 `closed`。`closed` 时 `url/title/text/elements` 为空、`screenshot=None`。
- `text`：真实页面可见文本（≥ 合理截断，上限 8000 字符；不需要执行器脱敏，TJCore 在落盘与进提示前脱敏）。
- `elements`：可见可交互元素，`id` 为本次观察局部编号 `e1..eN`（DOM 顺序），`role ∈ {button, link, textbox, combobox, checkbox, radio, option, menuitem, tab, other}`，`name` 为可见标签/无障碍名/占位符，`value` 为输入框当前值。只基于真实渲染页面（如复用 jev-ultrafast `snapshot.js` 的可见性判定）。
- `screenshot`：`app_state="open"` 时必有，路径固定 `evidence/<case_id>/step-<step:04d>.png`（仅页面区域、固定视口；合成测试数据）。PNG 非空。
- **过期目标**：`click/fill/select` 的 `target` 不在最近一次观察的 `elements` 中时，动作不得执行，返回 `ok=False, error="stale target: ..."`，并附带新观察（新 step）。
- **动作语义**：`click` 真实点击；`fill` 用 `text` 整体替换字段当前内容并触发输入事件（支持 `input`、`textarea`、`contenteditable`）；`select` 选择下拉值；`press_key` 发送键；`wait` 短暂等待后观察；`close_app` 关闭应用页面/标签后观察（`closed`）；`open_app` 在**同一持久化 profile** 打开 `target.entry` 的新页面后观察（应用数据如 `localStorage` 必须保留）；`done`/`blocked` 不产生 UI 动作，仅观察。用户级失败返回 `ok=False` 与 `error`，不抛异常。
- **隔离**：每个 case 独立 Chrome profile（`RunPaths.browser_profile_dir(case_id)`），独立进程/上下文，互不共享登录态、存储、截图或历史；`start_session` 可被多线程并发调用。真实 Chrome（本机 `/Applications/Google Chrome.app`，可用 `TAPJURY_CHROME_PATH` 覆盖），默认有界面运行（可用 `TAPJURY_HEADLESS=1` 用真实 Chrome 无头模式，须在文档注明）；不得附着用户日常浏览器 profile。
- **Seed**：按 §2 `seed_scheme` 执行；`start_session` 打开入口（或先 seed 再入口）并完成加载，第 0 步观察由 `observe(0)` 捕获。

## 5. 轨迹 `sessions/<case_id>/trace.jsonl`

每行一个 JSON 对象，`ts` 为 UTC 时间；`case_id` 字段在场。事件种类：

- `{"kind":"observation","step":0,"url":"…","title":"…","app_state":"open","text":"<脱敏后>","elements":[…],"screenshot":"evidence/N-01/step-0000.png"}`
- `{"kind":"decision","step":n,"attempt":m,"thought":"…","action":{…}}`——操作者模型的原始输出（自述，只作记录，不作结论）。
- `{"kind":"action","step":n,"action":{…},"ok":true|false,"error":null|"…"}`——动作是否被接受/执行。
- `{"kind":"event","step":n,"event":"session_start|operator_done|operator_blocked|stopped|max_steps|llm_error|executor_error|session_end","detail":"…"}`

`step` 是轮次号：第 0 步初始观察；每轮先写 `decision`，再写 `action`；只有当执行器给出新观察时才写该 step 的 `observation`（操作者输出非法、未调用执行器的轮次没有 observation）。证据只能引用存在 `observation` 事件的 step。

`sessions/<case_id>/session.json`：

```json
{"case_id":"N-03","user_id":"U3","status":"finished|stopped|error",
 "finish_reason":"done|blocked|max_steps|stopped|llm_error|executor_error",
 "steps":12,"started_at":"…","finished_at":"…","operator_summary":"…"}
```

## 6. 操作者与判定器（TJCore 实现）

**模型客户端（`tapjury/core/llm.py`）**

- 环境变量优先：`TAPJURY_LLM_BASE_URL` → `ANTHROPIC_BASE_URL`；`TAPJURY_LLM_TOKEN` → `ANTHROPIC_AUTH_TOKEN` → `ANTHROPIC_API_KEY`；`TAPJURY_LLM_MODEL` → `ANTHROPIC_MODEL`；`TAPJURY_LLM_TIMEOUT`（秒，默认 60）。
- 协议：Anthropic Messages 兼容接口 `POST {base_url}/v1/messages`，头 `content-type: application/json`、`anthropic-version: 2023-06-01`、`authorization: Bearer <token>`；请求体含 `model`、`max_tokens`、`system`、`messages`。从响应 `content` 中拼接 `type=="text"` 的文本（忽略 `thinking` 块）。只发文本，不要求视觉；不使用任何上游 Agent 自带模型或云服务。
- 令牌不得写入日志、轨迹、报告、异常文本。网络/HTTP 错误重试至多 2 次（429/5xx/连接错误）；仍失败抛 `LLMError`（消息不含令牌）。
- 未配置模型（无 base_url 或 token）时：`run_plan` 不得执行任何 UI 动作；每个必测 case 记 `BLOCKED`，reason 为“模型不可用：未配置 …”，运行正常产出报告，退出码 2。

**操作者循环（每 case）**

- 输入仅限 §2 信息隔离允许的内容 + 当前 `Observation`（含元素表与编号）+ 自己本轮历史（动作、结果、简短想法）+ 可用动作说明。系统提示明确：你是真实用户，只能依据当前真实界面决定下一步，不要臆测；`done` 表示你认为目标已完成或不再继续，`blocked` 表示你无法继续并说明原因。
- 输出 JSON：`{"thought":"…","action":{"type":"…",…}}`。解析失败或动作字段非法（`Action.validate()` 非空）时记 `decision`+`action(ok=false)`，把错误反馈给模型重试，占用步数。
- `target` 必须属于最近观察的 `elements`；否则不调用执行器，记 `action(ok=false, error="invalid target: …")` 并反馈重试。
- 默认最多 `max_steps=20` 轮；`done`、`blocked`、达到上限、`stop` 控制或错误时结束循环。
- 操作者自述 `done` 永远不能直接产生 PASS；判定器独立判断。

**判定器（每 case 结束后）**

- 输入：`case.acceptance`（pass/fail/blocked 判据）、`case.evidence_required`、完整轨迹（各 step 的动作、观察文本摘要、截图路径）、操作者结束状态。输出 JSON：
  `{"verdict":"PASS|FAIL|BLOCKED","reason":"…","evidence":[{"checkpoint":"<evidence id>","step":n,"summary":"…"}],"missing":["…"],"issue":{…}|null,"ux_findings":[{"title":"…","detail":"…","step":n}]}`
- `FAIL` 时 `issue` 必填：`{"category":"data_loss|functional|ux","title":"…","signature":"<稳定短语>","impact":"…","expected":"…","actual":"…","fix_goal":"…"}`。`title/impact/expected/actual/fix_goal` 缺失时 TJCore 用 `case.title`、`reason` 与 `acceptance` 补全；`category` 或 `signature` 缺失视为判定输出不完整。
- **TJCore 校验（必须实现）**：
  1. `verdict ∈ {PASS, FAIL, BLOCKED}`（`NOT_RUN` 只由 runner 对未启动 case 标注）。
  2. `PASS`/`FAIL` 要求 `evidence_required` 的每个检查点都在 `evidence` 中出现，且 `step` 是轨迹里存在 `observation` 事件的整数步、`summary` 非空；否则降级为 `BLOCKED`，`missing` 列出未满足的检查点及原因。
  3. `FAIL` 的 `issue.category ∈ {data_loss, functional, ux}` 且 `signature` 非空；否则降级 `BLOCKED`（missing: “判定输出不完整：issue”）。
  4. 判定模型不可用或重试后仍无法解析 → `BLOCKED`（reason 说明）。
  5. 操作者因模型不可用/执行器未产生任何观察而中止 → `BLOCKED`，不调用判定器。
  6. 停止控制：停止时仍在进行的 case 以已有轨迹交判定器（缺检查点自然降级 BLOCKED），`operator.finished_by="stopped"`；尚未启动的 case → `NOT_RUN`，reason “停止时尚未开始”。
- `PASS`/`FAIL` 的 `evidence` 保留合法引用（检查点、step、summary）；`BLOCKED` 的 `missing` 非空说明缺什么；`ux_findings` 可出现在任何结果的 case 上（不改变 verdict）。

## 7. `verdicts.json` 与 `run.json`

```json
{
  "schema_version": 1,
  "run_id": "r-…",
  "verdicts": [
    {
      "case_id": "N-03", "user_id": "U3",
      "result": "FAIL", "reason": "已提示保存，重开后仍显示旧地点",
      "missing": [],
      "evidence": [
        {"checkpoint": "save_feedback", "step": 6, "summary": "《读书会》已保存 周六在北门集合"},
        {"checkpoint": "reopen_view", "step": 12, "summary": "重开后《读书会》显示 周六在东门集合"}
      ],
      "ux_findings": [],
      "issue": {
        "category": "data_loss", "priority": "P0",
        "title": "已提示保存，重新打开《读书会》仍显示旧内容",
        "signature": "saved-feedback-but-reopen-shows-previous-content",
        "impact": "…", "expected": "…", "actual": "…", "fix_goal": "…"
      },
      "operator": {"finished_by": "done", "summary": "更新后我关掉应用再打开，看到的还是东门"},
      "judged_at": "…"
    }
  ]
}
```

- `verdicts` 必含每个 `must` case 恰好一条（按 plan 顺序）；`issue` 仅 `FAIL` 非空（`priority` 按 `PRIORITY_BY_CATEGORY[category]` 填好）；`operator.finished_by ∈ {done, blocked, max_steps, stopped, llm_error, executor_error}`。
- `explore` case 不进 `verdicts.json`。

`run.json`（TJCore 写入）：

```json
{"schema_version":1,"run_id":"r-…","plan_id":"…","tapjury_version":"0.1.0",
 "product":{"name":"本地笔记","version":"B","platform":"web","entry":"http://127.0.0.1:8765/","environment":"local"},
 "started_at":"…","finished_at":"…","status":"completed|stopped|error",
 "stop_reason":null,
 "retest_of":null,
 "cases_planned":["N-01","N-02","N-03"],"cases_run":["N-01","N-02","N-03"]}
```

`status`：`completed`=所有必测已正常结束（含步数上限/模型不可用导致的 BLOCKED）；`stopped`=停止控制或 SIGINT；`error`=运行器异常。`retest_of` 非空时形如 `{"run_id":"<原 run_id>","case_ids":["N-03"],"target_version_from":"B"}`。`stop_reason` 如 `control:stop_all`、`control:stop_case:N-03`、`signal:SIGINT`。

## 8. 报告 `report.json` / `report.md`（TJReport 实现）

`tapjury.report.build.build_run_report(run_dir: Path) -> dict` 读取 `plan.json`、`run.json`、`verdicts.json`、`trace.jsonl`、`handled.json`（若有）写出 `report.json` 与 `report.md`，返回 report dict。`tapjury.report.build.build_retest_report(new_run_dir: Path, original_run_dir: Path) -> dict` 额外生成 `comparison`（§10）。报告必须忠实于 [docs/product/report.md](product/report.md) 的阅读顺序、文案与规则（分母、计数恒等式、四态、问题合并/排序、勾选不改结论、空态文案、证据脱敏与缺口）。

**`report.json` 必备结构**

```json
{
  "schema_version": 1, "report_id": "rep-<run_id>", "run_id": "…", "generated_at": "…",
  "retest_of": null,
  "product": {"name":"…","version":"…","platform":"web","entry":"…","environment":"local"},
  "run": {"started_at":"…","finished_at":"…","status":"completed","interrupted":false,"stop_reason":null},
  "scope": {"must_cases":3,"explore_cases":1,
            "explore":[{"case_id":"E-01","title":"…","selected":false}]},
  "counts": {"must_total":3,"attempted":3,"conclusive":2,"pass":2,"fail":1,"blocked":0,"not_run":0},
  "platform_support": {"web":"tested_in_this_run","desktop":"not_verified","android":"not_verified","ios":"not_verified"},
  "cases": [
    {"case_id":"N-03","title":"…","feature":"…","scope":"must","priority":"P0",
     "user_id":"U3","user_name":"回访者","result":"FAIL","reason":"…","missing":[],
     "evidence":["E01","E02","E03","E04"],"issue_ids":["I-01"],
     "ux_finding_ids":[],"trace":"sessions/N-03/trace.jsonl"}
  ],
  "issues": [
    {"id":"I-01","category":"data_loss","priority":"P0","title":"…","impact":"…","expected":"…","actual":"…","fix_goal":"…",
     "repro_steps":[{"step":6,"offset_s":6.0,"evidence_id":"E02","text":"…"}],
     "affected_cases":["N-03"],"affected_users":["U3"],"observation_count":1,
     "evidence":["E02","E04"],"handled":false,"status":"open","retest":null}
  ],
  "ux_findings": [ {"id":"U-01","case_id":"…","title":"…","detail":"…","step":5,"evidence_id":"E03","handled":false} ],
  "needs_retest": {"blocked":[{"case_id":"…","reason":"…","missing":["…"]}],
                   "not_run":[{"case_id":"…","reason":"…"}]},
  "evidence": [
    {"id":"E01","case_id":"N-03","user_id":"U3","step":2,"checkpoint":"initial_state",
     "kind":"observation","path":"evidence/N-03/step-0002.png","summary":"…","redacted":true}
  ],
  "sessions": [{"case_id":"…","user_id":"…","status":"finished","steps":12,"trace":"sessions/N-03/trace.jsonl","screenshot_count":8}],
  "comparison": null
}
```

- **计数**：`must_total` = 必测数；`attempted` = PASS+FAIL+BLOCKED；`conclusive` = PASS+FAIL；`pass+fail+blocked+not_run = must_total`。无必测时不得给出通过率。
- **证据编号**：`E01, E02…` 按 plan 中 case 顺序、再按 step 升序，对 `verdicts.json` 里每个 `evidence` 引用（以及 `ux_findings` 引用的 step）生成 `evidence[]` 条目；`path` 取自 trace 该 step 的 `observation.screenshot`；`summary` 用判定给出的 summary（脱敏后）；`redacted=true`。`cases[].evidence` 列出属于该 case 的全部证据编号（按 step 升序）。截图缺失时 `path=null` 并在 summary 标注“证据不可用”。
- **问题合并**：同一 `version`、`platform` 且 `issue.signature` 相同的 FAIL verdict 合并为一个 issue；`affected_cases`、`affected_users`（去重）、`observation_count`（合并的 FAIL 判定数）、`evidence`（各 FAIL 的检查点证据编号去重排序）。`title` 取首个；若后续 verdict 的 title 不同，`title` 保持首个，其余放入 `actual` 汇总不必。`repro_steps` 由该 case 的证据与轨迹动作生成（step、相对开始秒数、证据编号、简短文本，按 step 升序）。
- **排序**：issues 按 `priority`（P0→P2）、`len(affected_users)` 降序、受影响 case 在 plan 中的最早顺序、编号；issue 编号 `I-01…` 在排序后分配。`status`：无复测 `open`；复测见 §10。`handled` 读自 `handled.json`（缺省 false），勾选不改变 `result`/`status`。
- **ux_findings**：来自 verdicts 的 `ux_findings`，编号 `U-01…`；不改变任何 verdict 结果，也不进入 `issues`（Markdown 单列体验观察）；单列 `handled`。若复测与原 run 的同一 ux（同 case + 标题）仍出现，由 comparison 说明保留。
- **平台状态**：`platform_support` 中被测平台为 `tested_in_this_run`（仅本轮实测范围），其余平台一律 `not_verified`。
- **`report.md`** 章节顺序与内容对齐产品文档：标题与范围行、首屏摘要（先修 N 项、四态计数、探索/范围外说明）、`01 优化清单`（`- [ ]`/`- [x]` 复选框 + 问题详情与证据对照）、`02 需要补测`（BLOCKED→恢复条件、NOT_RUN→启动条件）、`03 逐项结果`（FAIL、BLOCKED、NOT_RUN、PASS 排列）、`04 探索与待确认范围`、`05 运行与证据索引`、`06 复测历史`；未测项不得生成虚构截图说明。`report.md` 内链接使用相对路径。

## 9. 勾选 `handled.json`

`{"I-01": {"handled": true, "updated_at": "…"}}`（键为 issue id 或 ux id）。`tapjury report --run <dir>` 重生成报告时读取；`tapjury handle --run <dir> --issue I-01 [--undo]` 更新它并重生成报告，退出码 0。勾选只表示“已处理”，不得把 FAIL 改成 PASS 或改变 `result`。

## 10. 复测与对比（TJReport + TJBridge）

- `tapjury retest --run <原 run_dir> --case <case_id> [--case …] --target-version <VER> [--entry URL] [--runs-dir DIR] [--run-id ID] [--max-steps N] [--json]`
- 从原运行 `plan.json` 取被选 case 及其 user、`goal/preconditions/acceptance/evidence_required`、`seed` 原样复用；`target.version` 换成 `--target-version`（`--entry` 缺省沿用原 entry）；只保留被选 case（全部为 `must`，plan_id 加 `-retest` 后缀）。**新运行目录**，`run.json.retest_of={"run_id":"<原>","case_ids":[…],"target_version_from":"<原 version>"}`；原运行目录的任何文件都不改。
- 新运行按 §3–§7 正常执行与判定，`report.json.comparison` 为列表，每项：
  `{"case_id":"N-03","original_run_id":"r-…","original_result":"FAIL","original_issue_ids":["I-01"],"current_result":"PASS","status":"verified_resolved|still_failing|unverified","evidence_before":["E02","E04"],"evidence_after":["E03","E05"],"note":"…"}`
  - `status`：本次 PASS → `verified_resolved`（若原 issue 还关联其他未复测失败 case，`note` 写“已验证 1/2，另 1 项仍待复测”）；本次 FAIL → `still_failing`；本次 BLOCKED/NOT_RUN → `unverified`（保留前次失败）。
  - 新 run 的 `issues[].retest` 记录：`{"of_run_id":"…","original_result":"FAIL","status":"verified_resolved|still_failing|unverified"}`；新 run 若仍 FAIL 仍生成新的 issue 条目并给 `status`（`still_failing` 对应原 issue）。
  - `report.md` 增加“复测对比”节：并列修复前后结果与证据编号、未复测项保留说明；文案对齐产品文档 [report.md](product/report.md)。
- 复测退出码按新运行的必测结果计算（§11）。

## 11. CLI 与退出码（TJBridge 实现，冻结）

```
tapjury run    --plan <plan.json> [--runs-dir DIR] [--run-id ID] [--max-steps N] [--json]
tapjury retest --run <run_dir> --case <ID> [--case <ID> …] --target-version <VER> [--entry URL] [--runs-dir DIR] [--run-id ID] [--max-steps N] [--json]
tapjury report --run <run_dir> [--json]
tapjury handle --run <run_dir> --issue <ID> [--undo] [--json]
tapjury stop   --run <run_dir> [--case <ID>] [--json]
tapjury status --run <run_dir> [--json]
tapjury --version
```

- 默认 `--runs-dir .tapjury/runs`；`--run-id` 指定时若目录已存在 → 退出码 3。`run` 创建 `<runs-dir>/<run_id>/`，调用 `tapjury.core.runner.run_plan(...)`，再调用 `tapjury.report.build.build_run_report(run_dir)`；打印报告路径（`--json` 打印机器可读摘要：`run_id, run_dir, report_json, report_md, counts, exit_code`）。
- `run_plan` 签名（`tapjury.core.runner.run_plan`，TJCore 实现）：
  ```python
  def run_plan(plan_path: Path | str, runs_dir: Path | str, *, run_id: str | None = None,
               max_steps: int = 20, executor=None, llm=None,
               retest_of: dict | None = None, case_ids: list[str] | None = None,
               stop_event: threading.Event | None = None) -> RunOutcome
  ```
  `RunOutcome` 至少含 `run_dir: Path`、`run_id: str`、`status: str`、`verdicts: list[dict]`、`exit_code: int`。`executor=None` 时默认 `tapjury.web.WebExecutor(run_dir, plan.target)`（仅 `platform=web`；其他平台抛 `PlanError` 说明该平台尚未支持/未验证 → CLI 退出码 3）。`llm=None` 时默认 `LLMClient.from_env()`。
- **退出码**（`run` / `retest`）：
  - `0`：已完成，全部必测 PASS；
  - `1`：已完成，至少一个必测 FAIL；
  - `2`：没有 FAIL，但至少一个 BLOCKED 或 NOT_RUN（含模型不可用、停止导致未完成）；
  - `3`：用法/计划/配置错误（含平台未支持、目录已存在、模板块非法）；
  - `4`：运行期基础设施错误（崩溃、报告无法生成等；报告可能不完整）。
  - 其余子命令成功 0，参数/目标错误 3。
- **停止控制**：`tapjury stop --run DIR [--case ID]` 原子写入 `<run_dir>/control.json`：`{"action":"stop_all"|"stop_case","case_id":"N-03"|null,"requested_at":"…","source":"cli"}`。运行器在每轮决策前与每次动作前读取：`stop_all` 停止全部 case，`stop_case` 只停指定 case；首次生效的原因写入 `run.json.stop_reason`。SIGINT 等价 `stop_all`（`source:"signal"`, `run.json.stop_reason="signal:SIGINT"`），仍生成报告。若 run 已结束，`stop` 为无害空操作并返回 0。
- **状态**：`tapjury status --run DIR [--json]` 读取 `run.json`（及 `verdicts.json` 若有）输出当前状态与计数，不修改任何文件。`tapjury report --run DIR` 仅重生成 report。`tapjury handle` 见 §9。

## 12. 平台与宿主声明

- 报告只能声称“本轮在真实 Chrome 实测的范围”；桌面/Android/iOS 一律 `not_verified`，Web 结论不扩展。
- TJBridge 的 Skill（`skills/tapjury/SKILL.md`）指导 Coding Agent：读取计划范围 → `tapjury run` → 按退出码与 `report.json` 处理（FAIL→待修列表；BLOCKED→恢复条件；NOT_RUN→原因）→ 获得明确修复授权才改产品 → `tapjury retest` 同一 case_id → 读取 `comparison` 汇报。CLI 承载实际行为，Skill 只做指导；接入 Codex、Claude Code、DeepSeek Harness 的说明放 `docs/hosts/`。不得宣称“能读 JSON 就是各宿主 Skill 已验收”；每个宿主的实际调用需单独实测记录。

## 13. 脱敏

- `tapjury.shared.redact.redact_text/redact_obj`：用户主目录→`~`、邮箱→`[redacted-email]`、`sk-…`→`[redacted-secret]`、`Bearer …`→`[redacted-secret]`、`safety.redact` 字面量→`[redacted]`。
- TJCore 在写 `trace.jsonl`（text/thought/summary）、构造提示词前对观测文本与模型输入输出脱敏；TJReport 在写报告前对全部文本字段脱敏。截图只含隔离测试浏览器的页面区域与合成测试数据；没有可安全展示的证据时 `path=null` 并说明，不得提供未脱敏原件。
- 项目内只保存脱敏样例与合成测试数据（如“带钥匙、雨伞和水杯”“周六在东门集合”）；不得写入真实账号、令牌、个人路径。

## 14. 测试与验证

- 安装/运行：`uv sync`（项目本地 `.venv`，依赖由 `uv.lock` 锁定）；`uv run pytest -q`；`uv run tapjury --version`。
- 单元测试可用假执行器/假模型，但必须在测试名或文档中注明是单元测试，不得作为实机证据。实机冒烟必须用真实 Chrome（缺少 Chrome 可跳过并说明原因）。真实模型冒烟默认跳过，设 `TAPJURY_LIVE_TESTS=1` 才运行，且只发最小请求。
- 第一批验收命令：TJCore `uv run pytest tests/core -q`；TJWeb `uv run pytest tests/web -q`；TJQA `uv run pytest tests/samples -q` 及样例启动/自检命令。

## 15. v1.1 增量（T-009 审查修复与安全加固，2026-12-22）

本节由 TJLead 在 T-009 审查结论（`docs/reviews/T-009-review.md`）基础上追加，与上文冲突处以本节为准；`schema_version` 仍为 1（仅新增可选字段）。

### 15.1 不可逆动作运行时防线（M-03）

- 内置模式集：`tapjury.shared.safety.DEFAULT_IRREVERSIBLE_PATTERNS`（支付/付款/购买/下单/订单/结算/转账/提现/充值、删除/清空/注销、发送邮件/短信/消息、发布/公开分享 及对应英文），只增不减。
- 计划只能追加：`plan.safety.extra_irreversible_patterns`（非空字符串列表，可选；序列化时为空则省略该键），只能扩展默认集，不能关闭默认集；`allow_irreversible=true` 仍直接拒绝（退出码 3）。
- 匹配：`tapjury.shared.safety.match_irreversible(*texts, extra_patterns=()) -> str | None`，对文本做大小写不敏感的子串匹配，返回命中的模式。
- 执行器（TJWeb 及后续设备执行器）动作前安全门（T-009R N-01/N-02 补充，`ad1e2a3`）：`extra_patterns` 每次动作前读取 run 的 `plan.json` 中 `safety.extra_irreversible_patterns`（缺失/损坏容错为空）。
  - `click`：对最近一次观察中目标元素的 `name` 与 `value` 调用 `match_irreversible`；命中时**不得执行该动作**，返回 `ActionResult(ok=False, error="safety-blocked: <pattern> in <element name>")` 并附新 step 观察与截图。
  - `select`：除目标元素 `name`/`value` 外，还必须对被选 option 的 `value` 与可见 `label` 调用 `match_irreversible`；命中不执行选择，返回 `safety-blocked: <pattern> in <option label>` + 新观察截图。
  - `press_key`：当按键为会激活焦点控件的 `Enter` / `NumpadEnter` / `Space` 时，发送前对 `document.activeElement` 的可访问名/标签与当前 value 调用 `match_irreversible`；命中不发送按键，返回 `safety-blocked: <pattern> in <focused element>` + 新观察截图；`Tab`/`Shift+Tab`/方向键/`Escape` 等其他按键不受限。
  - `fill` / `wait` / `open_app` / `close_app` / `done` / `blocked` 不在此检查范围。安全词表见 `tapjury.shared.safety.DEFAULT_IRREVERSIBLE_PATTERNS`（T-009R N-03 已扩展 发送/send/pay/payment/clear/remove/订阅/续费 等，具体短语优先于裸动词）。
- 操作者提示（TJCore）：`OPERATOR_SYSTEM_PROMPT` 必须包含通用安全边界——不得执行真实支付、外部发信、删除、发布等不可逆操作；如果界面只有这类入口或目标要求这类操作，使用 `blocked` 说明原因。不得含判据/检查点/版本信息。
- 轨迹（TJCore）：当执行器返回的 `ActionResult.error` 以 `safety-blocked:` 开头时，在该 step 的 `action` 事件之后追加 `{"kind":"event","step":n,"event":"safety_blocked","detail":"<脱敏后的错误>"}`；动作仍记 `action ok=false`；判定器与报告通过 trace 追溯。
- 回归测试必须证明被命中的 click 未执行（如 fixture 页面按钮计数器保持不变）。

### 15.2 标识符与运行目录安全（m-03）

- `user_id`、`case_id`、证据检查点 `id` 必须匹配 `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$` 且不含 `..`（`tapjury.shared.models.is_safe_identifier`）；`Plan.validate()` 拒绝不合法值（退出码 3）。
- `run_id` 必须匹配 `tapjury.shared.paths.RUN_ID_RE`（`is_safe_run_id`：`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$` 且不含 `..`）；`run_plan` 对不合法 `run_id` 抛 `PlanError`（退出码 3），并确保新运行目录位于 `--runs-dir` 之下。执行器对 `case_id` 做同样的防御性校验。

### 15.3 报告修正（TJReport）

- **M-01**：复测报告 Markdown 的“原报告证据”必须按**原运行报告**的证据映射解析，不得用新报告的证据表解析 `comparison[].evidence_before`。推荐以纯文本呈现（如 `原报告 <orig_run_id>：E08、E09、E10`）不生成跨运行链接；如生成链接，只能指向原运行相对路径，绝不指向新运行文件。
- **m-01**：证据截图文件不存在或为空（`<run_dir>/<path>` 非文件或 0 字节）时，`evidence[].path` 必须为 `null`，`summary` 含“证据不可用”，Markdown 不生成该证据链接并列入证据缺口。
- **m-05**：`platform_support.web` 仅当本轮至少一个 case 的 trace 中存在带非空截图的 `observation` 事件（真实观察）时为 `tested_in_this_run`；否则为 `not_verified`。

### 15.4 CLI 修正（TJBridge）

- **m-02**：`retest --runs-dir` 解析后若等于或位于原运行目录之内，必须在调用 `run_plan` 之前以退出码 3 拒绝，且不产生任何新文件。
- **m-06**：清理 `docs/hosts/*.md`、`skills/tapjury/SKILL.md` 中“T-004/T-006 尚未合入/占位命令”等过期表述；`tests/cli` 的端到端占位改为受 `TAPJURY_LIVE_TESTS=1` 控制的真实端到端测试（默认跳过并注明，不默认消耗模型调用）。

### 15.5 停止口径（TJQA T-008 O-01 裁定）

停止请求（`control.json`/SIGINT）生效后不得再执行任何 UI 动作或产生新 `observation`。停止到达时已在途的模型调用允许在 trace 中记录为 `decision` 与 `action(ok=false, error="stopped before action")`（不产生 observation），随后以 `stopped` 结束并经判定器给出 BLOCKED。该口径符合 §11，无需改实现；`docs/qa` 验收按此记录。

### 15.6 暂缓项

- **m-04**（点击后外链导航/子资源越界）与升级版“授权目标域、重定向越界、跨会话读取”统一在增量契约中实现。
- **n-01/n-02/n-03/n-04**：n-04 由 TJCore 在本批一并修正（显式开启 live 测试后失败应为 failed 而非 skipped）；n-01（Chrome profile 日志含本机路径，不入报告）、n-02（停止不中止在途 LLM 请求，无后续 UI 动作）、n-03（证据同一步多检查点的语义校验边界）记录在案，后续升级时评估。
- **m-08**：受版本控制文档不得出现本机个人绝对路径；`docs/engineering.md` 已由 TJLead 修正，`docs/qa/**` 与 `samples/notes-app/**` 由 TJQA 在本批清理。
