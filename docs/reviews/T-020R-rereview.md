# T-020R 复审报告：T-020 修复批次复核（候选 `c2d80f4`）

| 项 | 值 |
| --- | --- |
| 任务编号 | T-020R 复审（TJReview） |
| 被审 SHA | `c2d80f4866b8355ef3afb62d88cbbadcb587edb2`（`main` 候选） |
| 原审查基线 | `b8422f325aa50c494747dc1f1ed9586cddf8edea`（T-020 报告 `docs/reviews/T-020-upgrade-review.md`） |
| 复审工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`，已 `git merge main` 到 `c2d80f4`） |
| 复审日期 | 2026-12-22 |
| 修改范围 | 仅新增本文件 `docs/reviews/T-020R-rereview.md`；只读代码与本地探针，未改任何生产实现/测试/配置，未合并、未发布 |
| 结论 | **approve-with-findings** —— T-020 的 3 项 Major（U-01/U-02/U-03）与全部代码类 Minor/Nit（U-04～U-12）均已修复并经本复审独立实测确认；U-13 为文档 Nit 仍交 TJQA；另发现 2 项**残余绕过面**（R-01 `target=_blank`/popup 未挂守卫、R-02 跨站 iframe/OOPIF 请求绕过守卫，均 Minor），不阻断交付，但建议在定稿前或紧随补丁修复（或相应收窄“所有非允许 origin 请求均被拦截”的宣称） |

## 1. 范围与方法

- 复审对象：`git diff b8422f3..c2d80f4`（TJLead server/shared `375d6a1` + 文档 `c2d80f4`、TJCore planner `b9e40ac`、TJWeb `2e0f282`、TJBridge `196eeb6`），以及涉及文件现状与 `docs/contracts-live.md` §4 增补条款。
- 本地复跑：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → **493 passed, 4 skipped in 96.39s**（与预期一致）。4 个 skip 全为 `TAPJURY_LIVE_TESTS=1` 门控（`tests/cli/test_e2e_pending.py` 2 项、`tests/core/test_live_smoke.py`、`tests/core/test_planner_live_smoke.py`），理由如实（“live tests disabled …”）。
- 独立探针（临时目录/本地回环/真实 Chrome 无头；无外网、无真实模型、不改仓库既有运行目录）：
  - 服务端：本地 `create_server` + `http.client` 发送 CSRF 变体、allow_remote plan/retest、replay handle、已完成 stop、handle 失败回滚与成功重建、`max_steps` 透传；另以真实子进程在仓库外 cwd 启动 `tapjury serve` 完整跑通 `/api/runs` → 终态 → 报告。
  - planner：假 executor_factory 记录 `start_session` 时临时目录 `plan.json`。
  - 执行器：真实 Chrome 无头运行 `Shift+Enter`/`Control+Enter`/`Alt+Space` 焦点安全门；自建本地 WS echo 服务验证同源 WS 放行且消息往返、越界 WS 阻断；自建三端口 HTTP 服务验证 `target=_blank` 弹窗与跨站 iframe 行为；`LiveJournal` 空 literals 脱敏。

## 2. T-020 原问题逐项复核

| 编号 | 原严重度 | 状态 | 复核依据（摘要） |
| --- | --- | --- | --- |
| U-01 | **Major** | **已解决** | `tapjury/server/app.py` `do_POST` 全局守卫（`tapjury/server/app.py:759-772`）：`Content-Type: text/plain` → **415** `unsupported_media_type`；无 Content-Type → 415；`Origin: https://evil.example` → **403** `forbidden_origin`；`Origin: null` → 403；`Sec-Fetch-Site: cross-site` → **403** `forbidden_site`；同源回环 `Origin: http://127.0.0.1:<port>` + `Sec-Fetch-Site: same-origin` + JSON → 放行进入业务校验（202/400 正常）；无 Origin 的本机 CLI/curl JSON 仍可用。所有状态变更路由均为 POST（GET 只读）；跨站 JSON 需 CORS 预检而服务端不返回 CORS 头（OPTIONS 501），简单跨站只能 `text/plain`/form → 415/403。新增 `tests/server/test_server.py:525` 覆盖 |
| U-02 | **Major** | **已解决** | `tapjury/server/app.py:180-206` `_authorize_plan(plan, config)`：`/api/runs`（含 `analysis_id` 来源，共用同一校验后的 `plan`）与 `/api/runs/<id>/retest` 均调用；`allow_remote=false` 时 `plan.safety.allow_remote=true` → **403** `remote_not_allowed`（实测 /api/runs 与 retest 均 403）；非回环 `target.entry` 或非回环 `allowed_origins` 同拦截；`allow_remote=true` 服务端放行；本地 plan + 本地 `allowed_origins` + `max_steps=5` → 202 且 spawn 实参 `max_steps=5`。新增 `tests/server/test_server.py:559` 覆盖 |
| U-03 | **Major** | **已解决** | `tapjury/server/app.py:75-89` `ServerConfig.__post_init__` 对 `runs_dir`/`web_dir`/`replay_dir` 执行 `expanduser().resolve()`；spawn 命令传绝对路径（`str(config.runs_dir)` 已为绝对；retest 的 `original_dir` 亦在绝对 runs_dir 下）。复审实测：在临时 cwd 以相对 `--runs-dir rel/runs` 启动真实 `tapjury serve` 子进程并 `POST /api/runs {"plan":…,"max_steps":3}` → 轮询到 `completed`、`report_available=true`、`counts blocked 3`，`report.json`/`plan.json` 落在临时 cwd 的 `rel/runs/<run_id>/`，状态不再卡 `queued`。新增 `tests/server/test_server.py:579` 覆盖 |
| U-04 | Minor | **已解决** | `tapjury/server/app.py:994-999`：`_post_handle` 对 `source != "run"` 返回 **400** `replay_read_only`；复审在 `/tmp` 复制的 replay 上实测 400 且目录文件快照前后一致（无 `handled.json`、report 未改）；真实 run 副本 handle 成功 200 并写 `handled.json`。`tests/server/test_server.py:588` 覆盖 |
| U-05 | Minor | **已解决** | `tapjury/core/planner.py:501-512, 569-574`：`_observe_target(..., allow_remote=…)` 在 `factory(temp_dir, target)`/`start_session` 前写入 `plan.json`（`{"schema_version":1,"safety":{"allow_remote":bool,"allowed_origins":[]}}`）。复审探针：`allow_remote=True` → `exists=True safety={'allow_remote': True, 'allowed_origins': []}`；`False` → `allow_remote=False`；`tests/core/test_planner.py` 新增用例全绿 |
| U-06 | Minor | **已解决** | `tapjury/web/executor.py:412-418` `_is_activating_key`（按 `+` 取末段 ∈ `{Enter, NumpadEnter, Space}`）；`_act_press_key` 使用该判定。复审真实 Chrome 探针（Tab 聚焦“确认删除笔记”）：`Shift+Enter`、`Control+Enter`、`Alt+Space`、`Enter` 全部返回 `safety-blocked: 删除 in 确认删除笔记` 且 `del=0`；Tab 到安全按钮“保存草稿副本”后 `Shift+Enter` 正常生效（`safe=1`）。`tests/web/test_web_executor.py:679` 覆盖 Space/NumpadEnter/修饰键/Shift+Tab/输入值含“删除”等 |
| U-07 | Minor | **已解决** | `tapjury/cli.py:672-720` `_live_health` 返回健康响应体、`_check_live_runs_dir` 将 health `runs_dir` 与本地 `runs_dir_abs`（`expanduser().resolve()`）比对；不一致/缺失/非法均退出 3，不复用也不自启；自启服务就绪后同样校验，失败先停子进程；`_check_live_runs_dir` 在复用与自启两路径均生效。`tests/cli/test_live.py:1015,1046,1082,1106` 覆盖不一致/缺失/`~` 与相对路径等价 |
| U-08 | Minor | **已解决** | `tapjury/cli.py:1161-1166, 1235-1240`：`run --live` 与 `retest --live` 请求体携带 `max_steps`（默认 20）；`tapjury/server/app.py:171-177, 281-333, 936-951, 1073-1083` 校验 1–200 并在 spawn 命令追加 `--max-steps N`；服务端 400 由 CLI 映射 exit 3（不重试）；`docs/contracts-live.md` §4 与 SKILL/三宿主文档已同步。`tests/cli/test_live.py:1169,1200,1245,1298,1338`、`tests/server/test_server.py:603` 覆盖 |
| U-09 | Minor | **已解决（残余 R-01/R-02）** | 改为页面级 CDP Fetch 守卫（`tapjury/web/executor.py:642-675, 712-737`）：每个 HTTP(S) 请求与每跳 3xx 重定向在请求阶段被暂停，允许 origin `Fetch.continueRequest`，越界/非法 scheme `Fetch.failRequest(BlockedByClient)`，`about/data/blob` 放行，`ftp/file/chrome-extension` 等拦截；`context.route_web_socket`（`executor.py:557`）按 allow-list 校验 ws/wss（`ws→http`、`wss→https` 映射 origin，越界 close 1008 并记录）；`service_workers="block"`（`executor.py:536`）禁用目标页 Service Worker。复审真实 Chrome 探针：同源 `ws://` 放行并 `new WebSocket` 发 `ping` 收到 `GOT:ping`（消息转发正常，服务端连接 1 次）；越界 `ws://` 第二端口 → 页面 `CLOSED`、第二端口连接 0、`meta.blocked_requests` 含该 ws URL；`tests/web/test_web_executor.py:758,876,970,1124` 覆盖越界导航/图片/同源 302 越界/fetch 302/两跳重定向链/allowed_origins 放行。**残余绕过见 R-01/R-02** |
| U-10 | Nit | **已解决** | `tapjury/server/app.py:971-979`：已完成运行 `stop` 返回 `{"ok":true,"case_id":…,"already_finished":true}` 且不写 `control.json`（复审实测：`already_finished: True`、`control exists: False`） |
| U-11 | Nit | **已解决** | `tapjury/shared/live.py:135-137` 无条件 `redact_obj(dict(data or {}), self.literals)`。复审探针（空 literals）：`a@b.com` → `[redacted-email]`、主目录绝对路径样例 → `~/p`、`sk-…`/`Bearer …` → `[redacted-secret]` |
| U-12 | Nit | **已解决** | `tapjury/server/app.py:1017-1042`：`_handle_lock` 串行化读改写，重建失败恢复 `handled.json`（原不存在则删除）。复审探针：强制 `rebuild_report` 抛错 → 500 `report_failed` 且 `handled.json` 不存在（已回滚）；正常 run 副本 handle → 200 并写入 `handled.json`。`tests/server/test_server.py:588` 覆盖 |
| U-13 | Nit | **仍开放** | `samples/notes-app/README.md:103`、`samples/notes-app/acceptance.md:7,169` 仍写“基线尚未合入 T-017（`tapjury serve`/`--live`）”。按 TJLead 说明交 TJQA 随最终验收清理；不影响功能/安全，不阻断 |

## 3. 新增发现（本批复审）

### R-01 `target=_blank` / `window.open` 新页面未挂授权 origin 守卫（Minor · 残余绕过 / 覆盖面回归）

- **位置**：`tapjury/web/executor.py:712-737`（`_attach_page` 仅对 `self._page` 创建 CDP 会话并 `Fetch.enable`）；`:550-559` 仅注册了 context 级 `route_web_socket`，未对 `context.on("page", …)` 的新页面（popup）做任何 CDP/导航守卫。上一版 `context.route("**/*", …)` 是 context 级、能覆盖 popup；改为页面级 CDP 后覆盖范围收窄（TJWeb 已在回报中列为已知边界）。
- **影响**：若被测页面含 `target="_blank"` 链接或 `window.open` 指向未允许 origin，操作者点击后新标签页会在同一隔离 profile 内直接加载该越界来源（不经守卫、不记录、`blocked_requests` 为空，点击动作仍返回 `ok=True`）；新页面中的脚本可继续对外请求（WS 仍由 context 级 `route_web_socket` 管，但 HTTP(S) 不受控）。与“非允许 origin 请求一并拦截”的契约目标存在缺口。
- **复现（已实际运行，真实 Chrome 无头 + 三个本地 HTTP 服务）**：入口页 `http://127.0.0.1:<A>/` 含 `<a target="_blank" href="http://127.0.0.1:<B>/popup-target">`（B 未在 `allowed_origins`）。`WebExecutor.observe(0)` 后 `act(click)` → 返回 `ok=True, err=None`；`context.pages` 为 `['http://127.0.0.1:<A>/', 'http://127.0.0.1:<B>/popup-target']`；B 记录到 `['/popup-target', '/favicon.ico']`；`session._blocked_requests == []`、`_blocked_navigations == []`。
- **最小修复建议**：在 `_launch`（持 `context` 处）注册 `context.on("page", self._on_new_page)`：新页面出现时安装同一 CDP Fetch 守卫（或直接关闭并记录该 URL 到 `blocked_requests`/`blocked_navigations`，由 action 结果报 `blocked out-of-scope navigation`）；`_attach_page` 的 CDP 逻辑抽成独立 helper 复用到新页面；确保 `close()`/`close_app` 清理所有附加的 CDP 会话与页面。若决定作为已记录边界保留，需在 README/契约中明确“新窗口/popup 不在拦截范围”。
- **应补回归测试**：入口页 `target=_blank` 指向未允许端口 → 点击后要么新页面被关闭/未加载（B 无请求、`blocked_requests` 含该 URL、action `ok=False` 或 meta 记录），要么按产品决策明确断言边界；指向允许 origin 的弹窗正常（或按决策关闭）。同时断言 `context.pages` 不残留越界页面。

### R-02 跨站 iframe（OOPIF）内请求绕过页面级 CDP Fetch 守卫（Minor · 残余绕过 / 覆盖面回归）

- **位置**：`tapjury/web/executor.py:721-723`（`page.context.new_cdp_session(page)` + `Fetch.enable` 仅绑定主 page target）；`:642-675` 的 `_on_cdp_request_paused` 只收到该 target 的请求。
- **影响**：Chromium site isolation 下跨站 iframe 是独立 target（OOPIF），其网络请求不会进入主页面 CDP 会话的 `Fetch.requestPaused`，因此不在守卫与记录范围内。初始 iframe 文档导航由主页面发起时仍会被拦（`frameId` 非主帧 → 子资源拦截），但若 iframe 的 origin 位于 `plan.safety.allowed_origins`（例如 entry 用 `127.0.0.1`、`allowed_origins` 含 `localhost` 或反之——二者为不同 site），该 iframe 内部加载/请求其他未允许 origin 将直接到达目标主机且不被记录。
- **复现（已实际运行，真实 Chrome 无头 + 三个本地 HTTP 服务）**：入口 `http://127.0.0.1:<A>/`，`run_dir/plan.json` 设 `safety.allowed_origins=["http://localhost:<B>"]`；入口页 `<iframe src="http://localhost:<B>/frame">`（B 收到 `/frame`，允许），该 frame 内 `<img src="http://127.0.0.1:<C>/leak.png">`（C 未在允许集）。结果：`observe(0)` 期间 **C 实际收到 `/leak.png`**；`session._blocked_requests == []`、`_blocked_navigations == []`。
- **最小修复建议**：对 OOPIF/新 target 做自动附加：在 CDP 会话上 `Target.setAutoAttach {autoAttach: true, waitForDebuggerOnStart: true, flatten: true}`（或 `Target.setDiscoverTargets` + `Target.attachToTarget`），对每个子 session 同样 `Fetch.enable` 并复用 `_on_cdp_request_paused`（注意清理与 detach）；或保留 context 级网络拦截（`context.route`）对未附加 target 兜底。至少把“OOPIF 不在页面级守卫范围”写明，并评估是否收窄“所有请求均被拦截”的宣称。
- **应补回归测试**：`allowed_origins` 含跨站 origin 时，该 origin 的 iframe 内对未允许端口的图片/fetch 被拦截且第三端口 0 请求、`blocked_requests` 记录；同站 iframe（同 host 不同端口）行为保持；iframe 文档本身指向未允许 origin 仍被拦。

### 其他观察（不单列为问题）

- `service_workers="block"`（`executor.py:536`）会让依赖 Service Worker/PWA 能力的被测页面无法注册 SW（真实 Chrome 测试与夹具均未受影响；模块注释与 README 已说明）。作为本地测试隔离的已知取舍可接受，但若后续测试 PWA 目标需评估。
- `_origin_allowed`（`tapjury/server/app.py:159-169`）允许任意回环端口作为 `Origin`；结合“必须 `application/json` 且无 CORS 预检响应”，跨端口回环页无法发起简单跨站 JSON POST，当前不构成可利用绕过；如需更严可再要求 `Origin` 与 `Host` 同 host:port。
- `docs/contracts-live.md` §4 新增条款与实现一致（`app.py:759-772, 180-206, 75-89, 994-999, 971-979, 1017-1042` 及 `--max-steps`）。

## 4. 测试真实性与契约符合性

- 全量 **493 passed, 4 skipped**（96.39s），skip 均为 `TAPJURY_LIVE_TESTS=1` 显式门控且理由如实；`tests/server` 新增 5 项（CSRF、`allow_remote` 绕过、相对 runs_dir、replay 只读/回滚、`max_steps`）；`tests/cli` 新增 9 项（`runs_dir` 不匹配/缺失/等价路径、`max_steps` 透传/本地拒绝/服务端 400→exit 3）；`tests/core/test_planner.py` 新增 `plan.json` 透传单测；`tests/web/test_web_executor.py` 49 项（真实 Chrome 覆盖修饰键安全门、越界/同源 WS、CDP 守卫的越界子资源/导航/302/两跳链与 `allowed_origins` 放行、CDP 单元测试）。未发现 Mock/假实现被当作实机证据。
- `docs/contracts-live.md` §4、`skills/tapjury/SKILL.md`、`docs/hosts/{codex,claude-code,deepseek-harness}.md` 已同步 `--max-steps`、`runs_dir` 一致性校验、400→退出 3 与防护条款；宿主“未实测”声明保持不变，未夸大。
- T-020 原报告 §3 各项的最小修复建议均已在实现与测试中落实；`docs/reviews/T-009*` 与 `docs/reviews/T-020*` 已无本机绝对路径字面量。

## 5. 结论与未验证项

- **结论：`approve-with-findings`**。T-020 的 3 项 Major（U-01、U-02、U-03）与全部代码类 Minor/Nit（U-04～U-12）已修复并由本复审独立实测确认；无阻断交付的问题。U-13 为样例文档 Nit，交 TJQA 清理。R-01（popup 新窗口）/R-02（跨站 iframe/OOPIF）为 Minor 残余绕过（相对上一版 `context.route` 的覆盖面回归），不阻断交付，但建议在定稿前或紧随补丁处理；若暂不处理，请将这两项写入 `docs/contracts-live.md`/`tapjury/web/README.md` 的已知边界，并避免对外宣称“所有非允许 origin 的 HTTP(S) 请求均被拦截”。
- **残余风险**：R-01、R-02、`service_workers="block"` 的功能取舍；其余同 T-020（历史 `n-01/n-02/n-03` 暂缓）。
- **未验证项**：未由审查员发起真实模型端到端（全量测试默认跳过 live 项；以 TJLead 冒烟、TJBridge 记录与 TJQA T-021/T-021 复跑为准）；三宿主真实会话仍未实测；R-01/R-02 仅在真实 Chrome 无头 + 本地临时服务验证，未测 Windows/有界面模式；未测 `target=_blank` 在 `window.open` 带 `noopener` 以外的所有变体（`<form target="_blank">` 同属新页面，机理相同）；OOPIF 修复若采用 CDP `setAutoAttach` 需另行验证不影响正常跨站 iframe。

## 6. 证据索引

- 全量测试：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → 493 passed, 4 skipped（96.39s）。
- U-01：`text/plain`→415、无 Content-Type→415、`Origin: https://evil.example`→403、`Origin: null`→403、`Sec-Fetch-Site: cross-site`→403、同源回环 Origin+same-origin→202、无 Origin JSON→202。
- U-02：`allow_remote=false` 服务端：远程 plan + `allow_remote=true` → 403（/api/runs 与 retest）；本地 plan + 本地 allowed_origins + `max_steps=5` → 202，spawn 记录 `max_steps=5`。
- U-03：临时 cwd 启动真实 `tapjury serve --runs-dir rel/runs` 子进程 → `POST /api/runs` 202 → 轮询 `completed`、`report_available=true`，文件在临时 cwd `rel/runs/<run_id>/`。
- U-04/U-10/U-12：replay handle 400 且副本无变化；已完成 stop 返回 `already_finished: True` 且无 `control.json`；重建失败 500 且回滚（无 `handled.json`）；正常 run 副本 handle 200。
- U-05：假 executor 在 `start_session` 时读到 `plan.json`（True/False 两种 `allow_remote`）。
- U-06：真实 Chrome：Tab 聚焦“确认删除笔记”后 `Shift+Enter`/`Control+Enter`/`Alt+Space`/`Enter` 均 `safety-blocked: 删除 in 确认删除笔记`；安全按钮 `Shift+Enter` 正常。
- U-09 + R-01/R-02：本地 WS echo 服务（同源放行 `GOT:ping`；越界阻断且第二端口 0 连接）；三端口 HTTP 探针（popup：B 收到 `/popup-target`、`blocked_requests=[]`；OOPIF：`allowed_origins` 含 `localhost:<B>` 时 iframe 内图片请求到达未允许的 `<C>/leak.png` 且无记录）。
- U-11：`LiveJournal` 空 literals 下邮箱/主目录/sk-/Bearer 均被脱敏。
- 文档复核：`docs/contracts-live.md` §4 增补条款；`skills/tapjury/SKILL.md` 与 `docs/hosts/*.md` 的 `max_steps`/`runs_dir` 说明。
- 本报告文件：`docs/reviews/T-020R-rereview.md`（`role/tjreview` 本地提交，未 push）。
