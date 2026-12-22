# T-020 升级候选独立审查报告（候选 `b8422f3`）

| 项 | 值 |
| --- | --- |
| 任务编号 | T-020 升级候选独立审查（TJReview） |
| 被审 SHA | `b8422f325aa50c494747dc1f1ed9586cddf8edea`（`main` 候选） |
| 前置审查 | T-009 `ebe1e7d`（`docs/reviews/T-009-review.md`）、T-009R `4770580`（`docs/reviews/T-009R-rereview.md`，本次仅按要求把旧报告中的本机绝对路径改为 `~/` 形式，问题编号与结论未改） |
| 审查工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`，已 `git merge main` 到 `b8422f3`） |
| 审查日期 | 2026-12-22 |
| 修改范围 | 仅 `docs/reviews/**`：新增本文件，并清理前两份报告中的本机绝对路径字面量；只读代码与本地检查，未改任何生产实现/测试/配置，未合并、未发布 |
| 结论 | **changes-required** —— 无阻断核心演示链路的 Blocker，但新增本地 Web 服务存在 3 项 Major（U-01 跨站 POST 可驱动本地服务、U-02 客户端 plan 可绕过服务端 `--allow-remote` 默认关闭、U-03 相对 `--runs-dir` 在仓库根以外启动 `serve` 时子进程写错目录），建议修复后复审；其余 Minor/Nit 可同批处理 |

## 1. 范围与方法

- 复审对象：`git diff 4770580..b8422f3`（T-014 自动规划与 runner live 事件、T-015 几何/授权 origin/实况页、T-016 品牌/官网/报告页、T-017 `serve`/`--live`/Skill/宿主文档、T-018 设备能力、T-019 样例/回放快照/验收计划、F-01 修复、T-003-fix4、契约 §15 补充与 contracts-live v2），以及 T-009/T-009R 仍开放项。
- 重点核查：server 安全边界（回环、Host、静态路由与 `/runs` 允许清单、`--allow-remote`、输入校验、只读性）、T-015 授权 origin 与 3xx/导航拦截、`--live` 控制与退出码、live 事件/SSE/planner/live 页是否只由真实事件驱动、前端 XSS 与外链、Skill 与三宿主文档是否夸大、`replay-demo` 与真实运行一致性、测试真实性与 skip 理由。
- 本地只读/隔离检查（不访问外网、不调用真实模型、不修改仓库既有运行目录；所有探针写入临时目录或 /tmp）：
  - `TAPJURY_HEADLESS=1 uv run pytest -q -rs` → **471 passed, 4 skipped in 77.86s**（与 TJLead 预期一致）。4 个 skip 均为显式 `TAPJURY_LIVE_TESTS=1` 门控的 live 测试：`tests/cli/test_e2e_pending.py` 2 项（真实 Chrome+模型 notes-app `run --live`/`retest --live`）、`tests/core/test_live_smoke.py` 1 项、`tests/core/test_planner_live_smoke.py` 1 项；skip 理由均如实注明“live tests disabled”，未发现把 Mock/假执行器当实机证据。
  - `uv run tapjury --help` → 子命令含 `serve`；`serve --help` 选项齐全。
  - 本地探针复现/验证（详见各条“复现/证据”）：server CSRF 样式 POST、plan `allow_remote` 绕过、相对 `--runs-dir` 子进程目录、replay 目录 handle 写入、`press_key` 修饰键绕过、planner 远程观察被拦、origin 拦截（fetch 重定向、EventSource 重定向、Service Worker fetch、Set-Cookie 经 route.fetch/fulfill 保留）、m-02 复测目录拒绝、N-04/N-08 共享校验、`replay-demo` 快照扫描。

## 2. 问题清单（按严重度）

| 编号 | 严重度 | 类型 | 位置 | 摘要 |
| --- | --- | --- | --- | --- |
| U-01 | **Major** | 安全（CSRF） | `tapjury/server/app.py:379-398, 699-733` | POST API 不校验 `Content-Type`/`Origin`；任意网页可用 `text/plain` 简单跨站请求驱动 `/api/analyze`、`/api/runs`、`/stop`、`/handle`、`/retest` |
| U-02 | **Major** | 安全/授权边界 | `tapjury/server/app.py:840-887, 945-994` | `/api/runs`（及 retest 链路）信任客户端 plan 自带的 `safety.allow_remote=true`，绕过服务端 `--allow-remote=false` 默认关闭；与 U-01 组合可从任意网页启动远程目标真实运行 |
| U-03 | **Major** | 功能（服务启动路径） | `tapjury/server/app.py:66-87, 232-291` | `tapjury serve` 以相对 `--runs-dir`（默认 `.tapjury/runs`）在仓库根以外目录启动时，子进程 `cwd=REPO_ROOT` 把运行写到别处，服务端轮询不到，运行永久 `queued` |
| U-04 | Minor | 数据完整性 | `tapjury/server/app.py:910-943` | `POST /api/runs/<replay_id>/handle` 会对回放快照目录写入 `handled.json` 并重建 `report.json`/`report.md`（stop/retest 均拒绝 replay，唯独 handle 未拒绝） |
| U-05 | Minor | 功能/边界 | `tapjury/core/planner.py:452-520`、`tapjury/web/executor.py`（`_load_plan_safety`/`_allow_remote`） | `auto_plan(allow_remote=True)` 的临时观察目录无 `plan.json`，`WebSession._allow_remote=False`，授权 origin 拦截会阻断远程入口，远程自动规划必失败（单测用假 executor_factory 未覆盖） |
| U-06 | Minor | 安全门绕过（残余） | `tapjury/web/executor.py:269, 1057-1095` | `press_key` 激活键检查只精确匹配 `Enter`/`NumpadEnter`/`Space`；实测真实 Chrome 中 `Shift+Enter` 仍激活聚焦的“删除记录”按钮（`Enter`/`NumpadEnter` 已正确阻断） |
| U-07 | Minor | CLI 一致性 | `tapjury/cli.py:666-670, 741-781, 1010-1065` | `run --live`/`retest --live` 复用已有 `tapjury serve` 时未校验其 `runs_dir` 与 CLI `--runs-dir` 一致（health 返回的 `runs_dir` 被忽略）：进度读错目录、输出不存在的 `run_dir/report_json/report_md` |
| U-08 | Minor | CLI 行为 | `tapjury/cli.py:1093-1118, 1120-1190`；`tapjury/server/app.py:232-274` | `--live` 模式接受并校验 `--max-steps` 但未传递给服务端/子进程，实际按默认 20 执行，参数被静默忽略 |
| U-09 | Minor | 残余绕过（代码审阅） | `tapjury/web/executor.py:534-560` | `context.route` 不拦截 WebSocket；`_on_route` 对非 http(s) scheme（含 `ws://`/`wss://`）直接放行，本地页面可对外建立 WS 连接而不被阻断/记录（代码审阅，未实测 WS） |
| U-10 | Nit | 行为差异 | `tapjury/server/app.py:889-908` | `POST /stop` 对已完成运行仍写入 `control.json`（CLI `stop` 对已结束运行为 no-op），与契约“同 CLI stop”略有差异 |
| U-11 | Nit | 共享 API 脚枪 | `tapjury/shared/live.py:135-137` | `LiveJournal.emit` 仅在 `self.literals` 非空时才调用 `redact_obj`；无 literals 的调用方连默认规则（主目录/邮箱/sk-/Bearer）也不会执行（runner 已自行预脱敏，实际 live 事件未泄漏） |
| U-12 | Nit | 稳健性 | `tapjury/server/app.py:932-943` | `/handle` 写 `handled.json` 后若 `rebuild_report` 失败不回滚（CLI `handle` 有回滚），也无写锁，并发勾选可能丢更新 |
| U-13 | Nit | 文档过期 | `samples/notes-app/README.md:103`、`samples/notes-app/acceptance.md:7,169` | 候选已合入 T-017，但样例文档仍写“基线尚未合入 T-017（`tapjury serve`/`--live`、Skill 可视化）” |

---

## 3. 问题详情

### U-01 本地 Web 服务可被任意网页跨站 POST 驱动（Major · 安全）

- **位置**：`tapjury/server/app.py:379-398`（`_read_json_body` 直接按原始 body 解析 JSON，不检查 `Content-Type`）；`tapjury/server/app.py:699-733`（`do_POST` 只检查 Host 头与路径，不检查 `Origin`/`Referer`/`Sec-Fetch-Site`，无 CSRF token）。
- **影响**：`tapjury serve` 运行期间，用户访问的任意网页都可用 `fetch("http://127.0.0.1:8790/api/runs", {method:"POST", mode:"no-cors", body: JSON.stringify({plan: ...})})`（浏览器对字符串 body 默认 `Content-Type: text/plain`，无需预检）驱动本地服务执行状态变更：`/api/analyze`（启动 Chrome 观察任意回环 URL、调用模型）、`/api/runs`（按攻击者 plan 启动真实 AI 用户运行，消耗本机模型令牌并操作浏览器）、`/stop`、`/handle`、`/retest`。Host 头校验只能防 DNS rebinding，无法阻止这种“真实发往 127.0.0.1 的简单跨站请求”；与 U-02 组合可从任意网页启动对远程 URL 的真实运行。
- **复现（已实际运行）**：本地 `create_server(ServerConfig(host="127.0.0.1", port=0, allow_remote=False, ...))`，用 `http.client` 发送
  `POST /api/runs`，`Content-Type: text/plain;charset=UTF-8`，`Origin: https://evil.example`，body 为合法本地 plan JSON → 实际返回 **202** `{"run_id":"r-…","status":"queued",...}`（服务端照常登记并 spawn）。
- **最小修复建议**：
  1. `do_POST` 对所有 `/api/*` 强制要求 `Content-Type` 以 `application/json` 开头（否则 415/400）；并要求 `Origin` 头若存在则 host 必须属于 `ALLOWED_HOSTS`（或 `Sec-Fetch-Site` 不得为 `cross-site`），拒绝跨站简单请求；可选再要求自定义头（触发 CORS 预检）或会话 token。
  2. 补测试：`text/plain` + 非回环 `Origin` 的 POST 被拒（4xx）且不 spawn、不写 analyses；同源 `application/json` POST 正常。
- **应补回归测试**：上述 CSRF 用例；确认 `GET` 响应仍不带 CORS 允许头。

### U-02 客户端 plan 的 `safety.allow_remote=true` 绕过服务端 `--allow-remote` 默认关闭（Major · 安全/授权边界）

- **位置**：`tapjury/server/app.py:855-865`（`_post_runs` 用 `Plan.from_dict(plan_dict).validate()` 校验，而 `Plan.validate` 允许 plan 自带 `safety.allow_remote=true` 的远程入口）；`tapjury/server/app.py:945-994`（`_post_retest` 未检查原 plan 的 `allow_remote` 与服务端 `cfg.allow_remote` 的关系）；对比 `_post_analyze` 在 `app.py:751` 正确按 `cfg.allow_remote` 返回 403。
- **影响**：服务端默认 `--allow-remote=false`（契约-live §4：“`--allow-remote` 关闭时拒绝非回环目标 URL（403）”）只约束 `/api/analyze`；但 `POST /api/runs {"plan": ...}` 只要 plan 里写 `"safety": {"allow_remote": true}` 即可让 `tapjury run` 启动真实 Chrome 访问任意外部站点；配合 U-01 即“任意网页 → 本机 TapJury → 外部目标真实运行（含模型操作）”。retest 链路同样信任原 plan 的 `allow_remote`。
- **复现（已实际运行）**：以 `allow_remote=False` 的服务端接收 `POST /api/runs`：plan 目标 `https://example.com/` 且 `safety.allow_remote` 未设 → 400 `invalid_plan`（正确）；同一个 plan 设 `safety.allow_remote=true` → 实际返回 **202** 并 spawn（`spawned` 计数增加）。
- **最小修复建议**：`_post_runs` 与 `_post_retest` 在 `not cfg.allow_remote` 时拒绝任何 `plan.safety.allow_remote == true`（或 `target.entry`/`allowed_origins` 含非回环 host）的计划，返回 403；同时在服务端 spawn 前再次核对（防止绕过 `plan.validate`）。
- **应补回归测试**：`allow_remote=False` 时 `plan.safety.allow_remote=true` + 远程 entry → 403/400 且不 spawn、不写 plan；`allow_remote=True` 时放行并传给子进程 `--allow-remote`（CLI `run --live` 已传）。

### U-03 相对 `--runs-dir` 且服务在仓库根外启动时子进程写错目录（Major · 功能）

- **位置**：`tapjury/server/app.py:66-87`（`ServerConfig.__post_init__` 仅 `Path(self.runs_dir)`，未 resolve 为绝对路径）；`tapjury/server/app.py:232-274`（spawn 命令 `--runs-dir str(config.runs_dir)` 为相对路径）；`tapjury/server/app.py:277-291`（`subprocess.Popen(..., cwd=str(REPO_ROOT))`）。
- **影响**：`tapjury serve` 默认 `--runs-dir .tapjury/runs` 是相对路径。用户在 TapJury 仓库根以外的目录（例如自己的产品项目目录）启动 `tapjury serve` 时：服务端自身以启动目录解析 `runs_dir` 读写 `<cwd>/.tapjury/runs`，但后台子进程 `tapjury run/retest` 以 `cwd=REPO_ROOT` 运行，文件写到 `<仓库根>/.tapjury/runs`。结果是 API 轮询不到新运行目录，`GET /api/runs/<id>` 永远返回 `queued`（UI 一直“等待”），运行产物落在错误位置；`/api/analyze` 的临时观察目录虽用绝对临时路径不受影响，但 `/api/runs` 主链路失效。
- **复现（已实际运行，monkeypatch `subprocess.Popen` 记录参数，不启动真实子进程）**：进程 `chdir` 到临时目录后以 `runs_dir=Path(".tapjury/runs")` 启动服务并 `POST /api/runs` → 记录到子进程 `cwd=/…/TapJury/tjreview`、`--runs-dir .tapjury/runs`，子进程实际目录 `…/TapJury/tjreview/.tapjury/runs` ≠ 服务端 `…/proj/.tapjury/runs`。
- **最小修复建议**：在 `ServerConfig.__post_init__` 中把 `runs_dir`、`replay_dir`、`web_dir` 解析为绝对路径（`Path(...).expanduser().resolve()`）；spawn 命令传 `str(config.runs_dir.resolve())` 与 `str(original_dir.resolve())`；或 `cwd` 设为 `config.runs_dir` 与绝对路径同时使用。补一个在临时 cwd 启动服务的测试。
- **应补回归测试**：`cwd` 不在仓库根时创建 `ServerConfig(runs_dir=Path("rel/runs"))`，断言 spawn 命令的 `runs_dir` 为绝对路径且等于服务端 `config.runs_dir.resolve()`。

### U-04 `/handle` 对回放快照目录可写（Minor · 数据完整性）

- **位置**：`tapjury/server/app.py:910-943`（`_post_handle` 只检查 `_run_dir_for` 找到目录，未像 `_post_stop:892` / `_post_retest:951` 那样要求 `source == "run"`）。
- **影响**：`samples/replay-demo/` 是随仓库分发的只读真实回放快照（`run_id=t019-replay-source4`）。用户在官网“看一次真实回放”→ 打开 `/report/<replay_id>` 并勾选任一问题后，服务会向 `samples/replay-demo/` 写入 `handled.json` 并重建 `report.json`/`report.md`，弄脏受版本控制的样例；若安装目录只读则会部分写入后 500。`stop` 与 `retest` 已拒绝 replay，handle 行为不一致。
- **复现（已实际运行，在 `/tmp` 副本上）**：复制 `samples/replay-demo` 为临时 replay 目录，`POST /api/runs/t019-replay-source4/handle {"issue_id":"I-01","handled":true}` → 200；副本目录新增 `handled.json` 且 `report.json`、`report.md` 被改写（仓库原件未动，探针只用副本）。
- **最小修复建议**：`_post_handle` 对 `found[1] != "run"` 返回 400/404（如 `replay_not_mutable`）；若产品希望回放页可勾选，可在服务端内存或独立可写缓存保存回放勾选状态，不改写快照文件。补测试断言 replay 目录文件快照前后一致。
- **应补回归测试**：对 replay 发 `/handle` 被拒且快照目录无变化；真实运行的 `/handle` 仍正常。

### U-05 `auto_plan(allow_remote=True)` 远程观察被授权 origin 拦截（Minor · 功能/边界）

- **位置**：`tapjury/core/planner.py:499-501`（`WebExecutor(temp_dir, target)` 的 `temp_dir` 内没有 `plan.json`）；`tapjury/web/executor.py` 的 `WebSession.__init__` 从 `<run_dir>/plan.json` 读取 `allow_remote`（`_load_plan_safety`），缺失时为 `False`，`_on_route` 对 `not self._allow_remote and not _is_loopback_origin(origin)` 的请求一律阻断。
- **影响**：`auto_plan(url, allow_remote=True)` 对非回环 URL 的观察阶段，入口导航请求命中 `_on_route`：`allowed_origins` 含远程 entry origin，但 `_allow_remote=False` → 被阻断并记为 blocked out-of-scope navigation → `WebExecutor.start_session` 抛 `WebExecutorError` → `PlannerBlocked("浏览器不可用：blocked out-of-scope navigation: …")`。因此服务端 `--allow-remote` 开启后 `/api/analyze` 对非回环 URL 必然 503，`POST /api/runs` 即便绕过 U-02 也无法使用自动规划；`tests/core/test_planner.py:311` 使用假 `executor_factory`，未覆盖真实 WebExecutor 路径。
- **复现（已实际运行，静态检查会话状态）**：`tempfile.mkdtemp()` 无 `plan.json`，`WebSession(run_dir=tmp, target=Target(entry="https://example.com/", …), case_id="P-01")` → `allowed_origins={'https://example.com'}`、`_allow_remote=False`、路由阻断条件为 `True`（即入口请求会被阻断）。
- **最小修复建议**：`_observe_target` 在临时目录写入最小 `plan.json`（`{"safety": {"allow_remote": allow_remote, "environment": "local", "allow_irreversible": false}}`）后再构造 `WebExecutor`（与真实运行目录布局一致）；或给 `WebExecutor`/`WebSession` 增加显式 `allow_remote` 参数。补用真实 `WebSession`/假路由的单测。
- **应补回归测试**：`allow_remote=True` 时创建观察会话，断言 `_allow_remote` 为真、远程 entry origin 不在路由阻断条件内；`False` 时仍阻断。

### U-06 `press_key` 激活键检查可被修饰键组合绕过（Minor · 安全门残余）

- **位置**：`tapjury/web/executor.py:269`（`_ACTIVATING_KEYS = frozenset({"Enter", "NumpadEnter", "Space"})`）；`tapjury/web/executor.py:1057-1095`（`if key in _ACTIVATING_KEYS:` 精确匹配）。
- **影响**：Playwright `keyboard.press` 接受 `Shift+Enter`、`Control+Enter` 等组合，浏览器在焦点按钮上会触发 click；而安全检查仅对精确 `Enter`/`NumpadEnter`/`Space` 生效。操作者模型若输出 `"Shift+Enter"`（或被页面文字诱导）即可激活已聚焦的不可逆按钮，绕过 T-009R N-02 的补充。契约 §15.1 写“当按键为会激活焦点控件的 `Enter`/`NumpadEnter`/`Space` 时”，修饰键组合仍以这些键结尾，属实现未覆盖。
- **复现（已实际运行，真实 Chrome 无头 + 临时本地页：`input aria-label="搜索"`、`button 删除记录`、`onclick` 计数）**：`click` 搜索框 → `press_key Tab` 聚焦“删除记录” → `press_key Enter` / `NumpadEnter` 均被阻断（`safety-blocked: 删除 in 删除记录`）；`press_key Shift+Enter` 返回 `ok=True, err=None`，页面 `deleted=1`。
- **最小修复建议**：解析按键组合（按 `+` 分割取最后一个键名，大小写规范），只要末键属于激活键集合即执行 `document.activeElement` 安全检查；`Space` 本身被 `Action.validate` 拒绝空白键，但保留无害。补测试覆盖 `Shift+Enter`、`Control+Enter`、`Shift+Space`。
- **应补回归测试**：Tab 聚焦危险按钮后 `Shift+Enter` 被阻断且页面计数不变；普通 `Shift+Enter` 在安全输入框不误伤。

### U-07 `--live` 复用已有服务时未校验 `runs_dir`（Minor · CLI 一致性）

- **位置**：`tapjury/cli.py:666-670`（`_live_health` 只看 `status==200 and body.get("ok") is True`，忽略 health 返回的 `runs_dir`）；`tapjury/cli.py:741-781`（`_ensure_live_server` 在健康时直接 `return None`）；`tapjury/cli.py:1047-1068`（`run_dir = runs_dir / run_id` 与 summary 路径来自 CLI 的 `--runs-dir`）。
- **影响**：若 8790 端口已有另一个 `tapjury serve`（其 `--runs-dir` 与本次 CLI 的 `--runs-dir` 不同），CLI 会复用它：服务在自身 runs_dir 创建运行，CLI 却在 `--runs-dir/<run_id>` 读取 `live/events.jsonl`（无进度输出）并把 `run_dir`/`report_json`/`report_md` 打印为不存在路径；退出码与报告仍能经 API 取得，但用户拿到的本地路径是错的。仓库 smoke 都使用默认 8790/同一目录，未触发。
- **最小修复建议**：`_ensure_live_server` 读取 health 的 `runs_dir` 并 `resolve()` 与 `runs_dir_abs` 比较；不一致时 `_CliError` 提示更换端口/一致 runs-dir（或改用服务端 runs_dir 读事件并如实输出其路径）。
- **应补回归测试**：stub 服务 health 返回不同 `runs_dir` → CLI 退出码 3 且不 POST `/api/runs`；一致时行为不变。

### U-08 `--live` 静默忽略 `--max-steps`（Minor · CLI 行为）

- **位置**：`tapjury/cli.py:1093-1118`（`_cmd_run` 校验 `args.max_steps` 后 live 分支不传）；`tapjury/cli.py:1120-1190`（`_cmd_retest_live` 同理）；`tapjury/server/app.py:232-274`（`spawn_plan_run`/`spawn_retest_run` 不接收 `--max-steps`）；契约-live §4 的 spawn 命令也未包含该参数。
- **影响**：`tapjury run --live --max-steps 5` 与 `tapjury retest --live --max-steps 5` 实际按默认 20 步执行，参数被静默忽略；与 v1 CLI（`--max-steps N` 有效）不一致。
- **最小修复建议**：在 `/api/runs`、`/api/runs/<id>/retest` 请求体与 spawn 命令中透传 `max_steps`（补契约-live §4），或 live 模式下显式拒绝非默认 `--max-steps`（退出码 3）并更新 Skill 文档。
- **应补回归测试**：live 请求体/spawn 命令携带 `--max-steps`；或非默认值被明确拒绝。

### U-09 WebSocket 不在 `context.route` 拦截范围（Minor · 残余绕过，代码审阅）

- **位置**：`tapjury/web/executor.py:534-560`（`_on_route` 对非 `http://`/`https://` 的 URL 直接 `route.continue_()`；允许方式亦无 `route_web_socket`）。
- **影响**：Playwright `context.route` 不拦截 WebSocket 连接（需 `context.route_web_socket`）；若被测页面或其中第三方脚本打开 `ws://`/`wss://` 外部地址，请求不会被 `_origin_of` 检查、不会记录在 `blocked_requests`，与“非允许 origin 的请求一律拦截”的目标存在缺口。本次实测了 `fetch` 302 重定向（被拦并记录）、EventSource 302（未触达目标）、Service Worker 内 fetch（被拦并记录）、Set-Cookie 经 `route.fetch/fulfill` 保留；WebSocket 未做真实 WS 服务器实测（仅代码审阅）。
- **建议**：如契约要求覆盖，安装 `context.route_web_socket` 仅放行允许 origin 的 `ws(s)`，越界 `close` 并记录；否则在契约/README 中明确 WebSocket 不在拦截范围。补本地 WS 拦截测试或记录限制。
- **回归测试**：本地页向非允许端口发起 WebSocket → 被拒并记录；`data:`/`blob:`/`about:` 行为不变。

### U-10～U-13（Nit）

- **U-10**：`_post_stop`（`app.py:889-908`）不检查 `finished_at`，对已完成运行也会写入 `control.json`；CLI `stop` 对已结束运行为 no-op。建议对齐 CLI（或更新测试/契约说明允许）。
- **U-11**：`LiveJournal.emit`（`shared/live.py:135-137`）`if self.literals:` 才做 `redact_obj`；当调用方不传 literals 时默认脱敏规则也不生效。runner 经 `_emit_live` 已先脱敏，实产事件安全；建议无条件 `redact_obj(payload, self.literals)`（空 literals 也会应用默认规则）。
- **U-12**：`_post_handle`（`app.py:932-943`）在 `rebuild_report` 失败时不回滚 `handled.json`（CLI `handle` 有回滚），且读改写无锁，并发勾选可能丢失更新。
- **U-13**：`samples/notes-app/README.md:103` 与 `samples/notes-app/acceptance.md:7,169` 仍写“基线尚未合入 T-017（`tapjury serve`/`--live`）”，候选 `b8422f3` 已含 T-017；属 T-019 在旧基线写下的说明未随合并更新。

## 4. 前次仍开放项与 T-009R 新发现复核

| 编号 | 原状态 | 本次复核 |
| --- | --- | --- |
| T-009 m-02 | 仍开放（TJBridge） | **已解决**：`tapjury/cli.py:834-846` `_reject_runs_dir_inside_original` 在 `run_plan` 之前拒绝；复审复跑原场景 `retest --runs-dir <orig>/nested` → 退出码 3、原运行目录新增文件 0（`tests/cli/test_retest.py` 有回归） |
| T-009 m-04 | 并入 T-015 | **已解决（残余见 U-09）**：`tapjury/web/executor.py` 安装 `context.route("**/*", self._on_route)`（`executor.py:514`）；允许集 = entry origin ∪ `plan.safety.allowed_origins`，强制回环（除非 `allow_remote`）；3xx `Location` 用 `route.fetch(max_redirects=0)` 预检；顶层越界导航返回 `ok=False, error="blocked out-of-scope navigation: <redacted url>"`；子资源拦截去重 ≤5 进 `meta.blocked_requests`。真实 Chrome 测试通过；复审探针：fetch 302 到未允许端口被拦并记录，EventSource 302 未触达目标，Service Worker fetch 被拦并记录，`route.fetch/fulfill` 保留 Set-Cookie；`data:`/`blob:`/`about:` 按契约放行（其内 fetch 仍走 route 被拦） |
| T-009 m-06 | 仍开放（TJBridge） | **已解决（残余 U-13）**：`tests/cli/test_e2e_pending.py` 已改为 `TAPJURY_LIVE_TESTS=1` 门控的真实 `run --live`/`retest --live` 端到端（默认 skip 理由诚实）；`docs/hosts/{codex,claude-code,deepseek-harness}.md` 全部标注“宿主内实测：未实测”，真实 Chrome+模型 CLI 记录标为“非宿主实测”；`skills/tapjury/SKILL.md` 更新 live 流程。样例文档两处过期见 U-13 |
| T-009 m-08 | 部分解决 | **已解决**：`docs/engineering.md:32`、`docs/qa/T-005-notes-sample.md`、`docs/qa/T-008-acceptance.md`、`samples/notes-app/acceptance.md` 已清理；`git grep` 本机主目录绝对路径 0 命中；`docs/reviews` 旧报告本次已一并清理 |
| T-009 n-01/n-02/n-03 | 仍开放（暂缓） | **仍开放（暂缓，契约 §15.6）**：Chrome profile 路径日志、停止不中止在途 LLM 请求、判定证据同一步多检查点结构校验均未变；不在本次阻断 |
| T-009R N-01 | 新发现 Minor | **已解决**：`executor.py:1006-1025` select 选择项同时检查被选 option `value` 与 `label`，命中返回 `safety-blocked: <pattern> in <option label>` + 新观察/截图；真实 Chrome 测试覆盖（`tests/web/test_web_executor.py`） |
| T-009R N-02 | 新发现 Minor | **已解决（残余 U-06）**：`executor.py:1067-1095` 对 `Enter`/`NumpadEnter`/`Space` 检查 `document.activeElement` 的可访问名/标签/value；真实 Chrome 中 Tab 聚焦危险按钮后 `Enter`/`NumpadEnter` 被阻断；修饰键组合 `Shift+Enter` 绕过见 U-06 |
| T-009R N-03 | 新发现 Minor | **已解决**：`shared/safety.py:19-89` 词表扩展（发送/send/pay/payment/clear/remove/订阅/续费/确认发送等）；说明：`send`/`pay`/`clear`/`remove`/`发送` 等短子串可能误伤“Clear filter/移除筛选”等普通控件，属安全优先取舍，建议在文档中说明并在出现误伤时用更具体短语/白名单评估 |
| T-009R N-04 | 新发现 Minor | **已解决**：`shared/models.py:370-410` 校验 `parsed_origin.port`（捕获 ValueError）与 1–65535；复审实测 `http://127.0.0.1:99999`、`:abc`、`:0` 均被 `Plan.validate` 拒绝 |
| T-009R N-05 | 新发现 Minor | **已解决**：`core/runner.py:340-360` `_normalize_obs` 保留并校验 `viewport`；`_TraceWriter.observation`（`:128-142`）在非 None 时写 `viewport`；`tests/core/test_runner_live.py` 覆盖 |
| T-009R N-06 | 新发现 Nit | **已解决**：`shared/live.py:48-54` `since` 强转 int（非法按 0）；`_repair_tail`（`:103-116`）补尾换行；`emit` close 后抛 `RuntimeError`（`:132-133`） |
| T-009R N-07 | 新发现 Nit | **已解决（含 U-11 小注）**：`LiveJournal(..., redact_literals=…)` + `core/runner.py:382-392, 394-410` `_redact_live_data` 在 emit 前统一脱敏（默认规则 + literals，且不含 thought）；`LiveJournal` 本身在 literals 为空时不跑默认规则（U-11） |
| T-009R N-08 | 新发现 Nit | **已解决**：`shared/models.py:85-87, 272-277` `_raw_list` 保留原始类型，`Plan.validate` 用 `isinstance(..., str)` 校验；复审实测 `extra_irreversible_patterns: [5]` 被拒 |

## 5. 契约 v2 与升级需求符合性

| 范围 | 结论 | 说明 |
| --- | --- | --- |
| contracts-live §1 原则/两个本地进程/禁止假实况 | ✅ 符合 | `tapjury serve` 标准库 HTTP+SSE，无数据库/Node；默认回环；实况页只消费真实事件/截图/坐标；回放仅 `?replay=1` 或 `source=="replay"` 显示徽标与进度条，无随机动画（`live.js` 仅在 `action.hit` 更新光标、仅 click/select 真实 `hit` 产生涟漪、短距/短时插值） |
| §2 目录与所有权/前端无外链 | ✅ 符合 | 静态文件全部本地；`web/` 仅 GitHub 外链（产品要求的 GitHub 入口，带 `rel="noopener noreferrer"`）；无外部 CSS/JS/图片/字体；`web/live/**` 归 TJWeb、`web/site|report|assets/**` 归 TJReport，无越界 |
| §3 live 事件日志 | ✅ 符合 | `runner.py` 创建 `LiveJournal(run_dir, run_id, redact_literals=literals)`，正常/停止/模型不可用/执行器错误路径均发 `run_started → case_started/status/action/observation/verdict → run_finished`；`seq` 线程安全递增；`observation` 文本 ≤400 且脱敏、含 `viewport`；`action` 含 `description/target/hit/focus/scroll/element_box` 与 `blocked_requests`；`verdict` 含 issue 摘要与 missing；**不写 thought/模型原文**（代码核对 + `replay-demo` 96 条事件无 thought） |
| §4 本地 Web 服务 | ⚠️ 基本符合，有 U-01/U-02/U-03/U-04 | Host 头校验（403）、静态路由 safe-join 与禁目录、`/live/assets/<file>` 修复（F-01 已解决：测试与浏览器探针通过）、`/runs/<id>/**` 允许清单（拒 `browser/**`、`..`、绝对/越界、符号链接逃逸）、SSE `since`/重连/closed/unavailable/keepalive、API 字段与派生状态（queued/running/completed|stopped|error）、`/api/runs/<id>/report` 只读均符合；**缺口**：CSRF（U-01）、plan `allow_remote` 绕过（U-02）、相对 runs-dir（U-03）、replay handle（U-04） |
| §5 执行器几何与授权 origin | ✅ 基本符合（残余 U-09） | `Observation.viewport` 为真实 `innerWidth/innerHeight`；`ActionResult.meta` 的 hit/focus/scroll/element_box 来自真实执行/解析坐标，失败动作不伪造 hit；`context.route` 阻断越界 origin、检查 3xx `Location`、顶层越界导航返回 `blocked out-of-scope navigation: <脱敏 url>` 并附新观察，子资源拦截进 `meta.blocked_requests`；每 case 独立 profile 未退化（原隔离测试通过）；`allowed_origins`/`allow_remote` 从 `<run_dir>/plan.json` 防御性读取；残余 WebSocket 见 U-09 |
| §6 planner 与 runner live | ✅ 基本符合（U-05 边界） | `auto_plan` URL/端口/`user_count`/`include`/`exclude` 校验、真实 Chrome 临时隔离 profile 只读 `observe(0)`、临时目录清理、`LLMClient.from_env()`、输出结构校验 + 失败重试一次、`PlannerError`/`PlannerBlocked` 映射；用户身份表与 `brand.md` 一致（U1 小禾·新手 / U2 阿迅·急性子 / U3 小岚·回访者 / U4 阿简·熟练用户 / U5 安安·容易出错）；`goal` 提示禁止写判据/答案（无硬校验，见未验证项）；`scope=explore` 由模型给出且有验收判据约束；safety 固定 `allow_irreversible=false`、`allow_remote=allow_remote`；`allow_remote=true` 真实观察被拦见 U-05 |
| §7 官网/品牌/报告页 | ✅ 符合（代码与自动化测试层面） | `web/assets/brand/{logo.svg,logo-mark.svg,logo-mark-dark.svg,favicon.svg}`、`tokens.css` 变量齐全（含 `--user-c1..c5`）；官网 `/`、`/site/docs.html` 与报告页 `/report/<id>` 由真实 API/报告数据渲染，无外链静态资源，无 `innerHTML` 注入点（仅 `live.js` 使用静态 `WINDOW_TEMPLATE`，其余动态内容用 `textContent`/`createElement`）；报告页证据 URL 经 `safeRelativePath` + 逐段 `encodeURIComponent`；`comparison`/`retests` 分区、勾选调用 `/handle`、复测调用 `/retest`；历史 smoke2-buggy 夹具显示兼容（自动化真实 Chrome smoke 测试通过） |
| §8 CLI/Skill/宿主/设备 | ⚠️ 基本符合，有 U-07/U-08 | `tapjury serve` 子命令与参数/退出码（非回环/参数错 3、绑定失败 4）；`run --live`/`retest --live` 立即输出 `run_id/live_url/report_url`、逐人进度仅 `case_started/status/verdict`（无 thought/原文）、自启服务清理、`--json` 追加字段；m-02 已修；SKILL 与三宿主文档如实标注宿主内“未实测”，未夸大；设备能力 `capabilities()` 生产 `FREE_FALL_BACKEND_VERIFIED=False`，desktop `blocked`、Android/iOS `not_verified`，未虚标 ready；缺口 U-07/U-08 |
| §9 样例与验收 | ✅ 符合（准备层面） | `samples/todo-app` 回环+合成数据、真实 Chrome 测试含“删除”安全门阻断；`samples/replay-demo` 为真实运行快照（`run_id=t019-replay-source4`，96 条 seq 连续 live 事件、27 张截图、无 `browser/`、无 thought/令牌/主目录/邮箱、report/verdicts 一致：PASS 2 / FAIL 1 / I-01 P0 data_loss）；`docs/qa/T-019-upgrade-acceptance.md` 验收计划存在（正式验收由 TJQA T-021 执行） |

## 6. 安全与隐私专项核对（实测/审阅）

- **回环绑定与 Host 校验**：`run_server`/`create_server` 拒绝非回环 `--host`（退出码 3 / ValueError）；GET/POST 均检查 Host 头（`127.0.0.1`/`localhost`/`::1`），`Host: evil.example` 403（测试通过）。默认 `--allow-remote` 关闭；`/api/analyze` 非回环 403（测试通过）；但 `/api/runs` plan 可绕过（U-02）。
- **静态与运行文件访问**：`_safe_join` 拒绝绝对路径、`..`、反斜杠、NUL 与越界/非文件；`/runs/<id>/<rel>` 仅允许顶层 6 个文件与 `evidence/`、`sessions/`、`live/` 目录，`browser/**` 与 `..` 404（测试通过）；`/report/report.js|css`、`/live/assets/live.js|css` 正确映射且不被 `<run_id>` 路由遮蔽（F-01 修复验证）。
- **SSE/stop/handle/retest 输入校验**：`since` 非整数 400（server 与 `read_events` 双层）；`run_id` 均经 `is_safe_run_id`；`case_id` 经 `is_safe_identifier`；`issue_id` 正则 + 已知 id 校验；`handled` 必须 bool；`retest` 的 `target_version` 非空、`entry` 回环（或 `allow_remote`）、原运行必须存在且有 `report.json`、case 必须是原 plan 的 must；replay 的 stop/retest 被拒（handle 例外见 U-04）。
- **只读性**：`/api/runs/<id>/report` 只读文件；服务端仅 stop 写 `control.json`、handle 写 `handled.json` 并重建报告、run/retest/analyze 写各自的 analyses/运行目录/子进程日志（符合契约 §4 职责边界；U-04 属 replay 例外）。
- **live 事件与回放快照脱敏**：runner `_emit_live` 在 emit 前对 data 递归 `redact_text`（默认规则 + `plan.safety.redact` + LLM token 字面量），`LiveJournal` 再次脱敏；live 事件字段白名单不含 thought/模型原文；`samples/replay-demo/**` 扫描无 `~/` 主目录路径、`sk-`/Bearer/邮箱，`live/events.jsonl` 无 `thought`、无 `browser/`；`samples/todo-app` 无外链请求。
- **前端 XSS/外链**：`report.js`/`site.js`/`live.js` 动态文本均用 `textContent`/`createTextNode`/`el(..., text)`；唯一 `innerHTML` 为 `live.js:577` 静态 `WINDOW_TEMPLATE`；链接目标由固定前缀 + `encodeURIComponent`/`safeRelativePath` 构造；除官网 GitHub 外链外无 `http(s)://` 资源；未发现 `eval`/`new Function`/`document.write`。
- **授权 origin 拦截探针（真实 Chrome 无头，临时本地服务）**：
  - 页面 `fetch('/redir')` 被 302 指向未允许端口的 `/fetch-target` → 目标端口 0 命中，`blocked_requests` 记录 `http://127.0.0.1:<B>/fetch-target`。
  - `new EventSource('/es')` 被 302 指向未允许端口 → 目标端口 0 命中（未触达）。
  - Service Worker 控制页面内 `fetch('http://127.0.0.1:<B>/from-sw')` → 目标端口 0 命中，`blocked_requests` 记录（`SWERR: Failed to fetch`）。
  - `route.fetch(max_redirects=0)` + `route.fulfill` 保留 `Set-Cookie`：首访设置 cookie，点击/重开后面向服务端均带 `Cookie: sid=xyz`。
  - WebSocket 未实测（U-09）；`data:`/`blob:`/`about:` 按契约放行（其内脚本发起的 http(s) fetch 同受 context.route 约束）。

## 7. 测试真实性与质量核对

- `TAPJURY_HEADLESS=1 uv run pytest -q -rs` → **471 passed, 4 skipped**；4 个 skip 全部为 `TAPJURY_LIVE_TESTS=1` 门控（真 Chrome + 真模型 notes-app `run --live`/`retest --live`、live LLM 冒烟、planner live 冒烟），默认运行不消耗模型调用；`tests/cli/test_e2e_pending.py` 标题/文档/跳过原因已改为真实端到端门控，不再是过期占位。
- 假实现测试文件头（`tests/cli/test_live.py`、`tests/core/test_runner_live.py`、`tests/core/test_planner.py`、`tests/core/fakes.py` 等）均明确标注“非实机证据 / NOT real-device evidence”；`tests/web/test_web_executor.py` 与新增 live/origin 测试、`tests/samples/test_todo_app.py`、`tests/report/test_web_browser_smoke.py`、`tests/web/test_live_page.py` 均驱动真实 Chrome（stub 仅作 HTTP/API/SSE 服务端）；无 Mock 点击冒充实机证据。
- `samples/replay-demo` 与真实运行一致性：`report.json` counts `must_total 3 / pass 2 / fail 1`、`verdicts` N-01 PASS/N-02 PASS/N-03 FAIL、I-01 P0 `data_loss`；live 事件 96 条 seq 1..96 连续、7 类事件齐全；10/10 click 有 `hit`、7/7 fill 有 `focus`、27/27 打开观察有 `viewport=1280×800`；无 `thought`、无 `browser/`、无脱敏扫描命中。
- `tests/report/fixtures/smoke2_buggy` 为冻结的历史报告的合成样例副本，README 如实说明；report counts 含 N-02 BLOCKED 与 I-01 P1（历史旧优先级），用于历史兼容显示测试。

## 8. 结论与未验证项

**结论：`changes-required`**。核心升级链路（自动规划 → 三名 AI 用户真实 Chrome → live 事件/多窗实况页 → 报告页 → 单项复测 → `run/retest --live`）在 471 项自动化测试、真实 Chrome 探针与只读 `replay-demo` 快照核对上成立，前次 Major（M-01/M-02/M-03）与 T-009R 的 N-01/N-03～N-08 已解决，m-02/m-04/m-06/m-08 已解决；但新增本地 Web 服务存在 3 项 Major，建议交付前修复并复审：

1. **U-01**：POST API 增加 `Content-Type: application/json` 与 `Origin`（或 `Sec-Fetch-Site`）校验，阻断跨站简单请求；补 CSRF 回归测试。
2. **U-02**：`/api/runs` 与 `/api/runs/<id>/retest` 在 `not cfg.allow_remote` 时拒绝任何需要远程目标的 plan（含 `plan.safety.allow_remote=true`、非回环 entry / allowed_origins）；补回归测试。
3. **U-03**：`ServerConfig` 将 `runs_dir`/`replay_dir`/`web_dir` resolve 为绝对路径，spawn 命令传绝对 `runs_dir`/`original_dir`；补 `cwd != REPO_ROOT` 测试。

Minor/Nit（U-04～U-13）建议同批或紧随修复：U-04 replay handle 拒写、U-05 planner 远程观察、U-06 `Shift+Enter` 等修饰键、U-07 已有服务 runs_dir 校验、U-08 `--max-steps` 透传/拒绝、U-09 WebSocket 拦截或文档注明、U-10～U-13 小修。仅 N-01/N-02/N-03（T-009 暂缓项）继续按契约 §15.6 记录。

修复提交后请把新差异与新候选 SHA 交我复审；我会逐项核对本报告 U-01～U-09 的复现用例与回归测试，并说明仍未覆盖部分。

**未验证项与限制**
1. 未由审查员发起真实模型端到端运行（无外部模型调用）；真实 Chrome+真实模型 live 端到端结果以 TJLead 冒烟、TJBridge worker 记录与 TJQA T-021 正式验收为准；本次仅只读复核了 `replay-demo` 与测试代码。
2. 三宿主（Codex / Claude Code / DeepSeek Harness）真实会话内 Skill 自动发现、调用与实况内嵌均未实测——`docs/hosts/*.md` 亦如实标注“宿主内实测：未实测”，本次未替其确认。
3. 报告/官网/实况页的视觉设计质量、响应式与无障碍细节未做人工目视审查（仅自动化真实 Chrome 测试与静态资源/外链/XSS 代码审阅）。
4. WebSocket 拦截未做真实 WS 服务器实测（U-09 为代码审阅）；`fetch`/EventSource/Service Worker/Set-Cookie 已实测；未做真实 Chrome 抓包验证绝对“零外部请求”（由 route 与实际 stubbed 测试间接证明）。
5. 自动规划质量（`goal` 是否语义上不含判据/答案、`explore` 归类稳定性、重复运行 case 组合波动）为 LLM 行为，无硬校验；T-019 基线已观察到 N-02 偶发 BLOCKED（判定器如实处理），属模型稳定性议题，非实现缺陷。
6. 桌面/Android/iOS 未被实测（T-018 capabilities 如实 `blocked`/`not_verified`）；Freefall/Appium 真实运行不在本候选范围。
7. 未验证安装包（wheel）打包是否包含 `web/` 与 `samples/`（`pyproject.toml` 仅打包 `tapjury`）；本地仓库运行时无影响，发行打包前需检查。
8. 未运行 `TAPJURY_LIVE_TESTS=1` 的真实模型测试（会调用本机模型）；不将该结果计入本次独立验证。

## 9. 证据索引

- 全量测试：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → 471 passed, 4 skipped（77.86s）。
- U-01：本地 `create_server(allow_remote=False)` + `POST /api/runs`，`Content-Type: text/plain`、`Origin: https://evil.example`、合法本地 plan → 202（探针在临时目录）。
- U-02：`POST /api/runs` 远程 entry + `safety.allow_remote=true`，服务端 `allow_remote=False` → 202 并 spawn（对照未设 allow_remote → 400 invalid_plan）。
- U-03：临时 cwd 下 `ServerConfig(runs_dir=Path(".tapjury/runs"))` + monkeypatch `subprocess.Popen` 记录：child cwd=REPO_ROOT、child 实际 runs_dir ≠ 服务端 runs_dir。
- U-04：`/tmp` 复制的 `samples/replay-demo` + `POST /api/runs/t019-replay-source4/handle` → 200，副本新增 `handled.json` 且 `report.json/md` 变更。
- U-05：`WebSession(run_dir=空临时目录, target=https://example.com/)` → `allowed_origins={'https://example.com'}`、`_allow_remote=False`、路由阻断条件 True。
- U-06：真实 Chrome 无头探针：`Enter`/`NumpadEnter` → `safety-blocked: 删除 in 删除记录`；`Shift+Enter` → `ok=True`、页面 `deleted=1`。
- Origin 探针：见 §6（fetch 302 / EventSource 302 / Service Worker fetch / Set-Cookie）。
- 共享校验复核：`Plan.from_json` 拒绝 `allowed_origins=["http://127.0.0.1:99999"]` 与 `extra_irreversible_patterns=[5]`；m-02 CLI 复测 `--runs-dir <orig>/nested` → 退出码 3、原目录 0 新增文件。
- 只读快照扫描：`samples/replay-demo/**` 无本机主目录/令牌/邮箱/thought；`live/events.jsonl` 96 条 seq 连续；`tests/report/fixtures/smoke2_buggy/report.json` counts/P1 历史值核对。
- 文档复核：`docs/hosts/{codex,claude-code,deepseek-harness}.md` 状态声明；`skills/tapjury/SKILL.md` live 流程；`docs/contracts-live.md` / `docs/contracts.md` §15。
- 本报告文件：`docs/reviews/T-020-upgrade-review.md`（`role/tjreview` 本地提交，未 push）。
