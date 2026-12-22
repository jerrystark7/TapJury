# T-020R2 确认报告：R-01/R-02 与 T-021 缺陷修复复核（候选 `0b94114`）

| 项 | 值 |
| --- | --- |
| 任务编号 | T-020R2 确认（TJReview） |
| 被审 SHA | `0b94114791679d2c26722c5e7cf259f0abc1a331`（`main` 候选） |
| 前次审查 | T-020 `b8422f3`（`T-020-upgrade-review.md`）、T-020R `c2d80f4`（`T-020R-rereview.md`） |
| 复审工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`，已 `git merge main` 到 `0b94114`） |
| 复审日期 | 2026-12-22 |
| 修改范围 | 仅新增本文件 `docs/reviews/T-020R2-rereview.md`；只读代码与本地探针，未改任何生产实现/测试/配置，未合并、未发布 |
| 结论 | **approve-with-findings（可交付）** —— T-021 的阻断项 F-01 及 F-02/F-03/F-04/F-05 修复均已确认；T-020R 的 R-02 已解决，**R-01 部分解决**（弹窗页面被关闭且 URL 被记录，但弹窗首个导航/favicon 请求在负载下仍可到达越界主机；README“0 请求（含 favicon）”表述不准确）——R-01 残留为 Minor，不阻断交付，但建议在定稿前/紧随补丁改用 `waitForDebuggerOnStart=True` 暂停后再关闭，或先修正文档表述；U-13 交 TJQA 清理；T-021R 复测由 TJQA 在新候选完成 |

## 1. 范围与方法

- 复审对象：`git diff c2d80f4..0b94114`（TJLead F-03 `6ad34ce`、TJWeb R-01/R-02 `91e92dc` 与 F-02/F-04 `b6281ab`、TJCore F-01 `8036e33`、TJBridge F-05 `df87a31`），以及 `docs/contracts-live.md`、`skills/tapjury/SKILL.md`、`docs/hosts/*.md` 同步内容。
- 本地复跑：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → **518 passed, 4 skipped in 105.13s**（与 TJLead 预期一致；4 个 skip 全为 `TAPJURY_LIVE_TESTS=1` 门控，理由如实）。本次全量运行**未**遇到 `test_out_of_scope_subresources_and_navigation_are_blocked` 偶发失败（TJLead 记录的一次偶发由 TJWeb T-015-fix5 排查中）。
- 独立探针（临时目录/本地回环/真实 Chrome 无头；无外网、无真实模型、不改仓库既有运行目录）：popup 与跨站 iframe 探针复跑（含 12～40 次重复点击与 CPU 负载压力）、专用 Web Worker fetch、`open_app` 豁免压力、F-03 幂等并发与 pending stop、F-01 代码/测试核对、F-02/F-04 代码与测试核对、F-05 代码与文档核对。

## 2. 逐项复核结论

| 项 | 原严重度 | 状态 | 复核依据（摘要） |
| --- | --- | --- | --- |
| T-020R R-01 | Minor | **部分解决（残留 R2-01）** | `tapjury/web/executor.py:595-663` 浏览器级 `Target.setAutoAttach(waitForDebuggerOnStart=False, flatten=True, filter=page)` + `_on_browser_target_attached` `Target.closeTarget`；`open_app` 经 `_creating_app_page` 豁免（负载下 open_app 压力 10/10 正常）；`_finalize_popups` 记录越界 `href`。**实测**：单次/轻载点击弹窗被关闭、`context.pages` 不残留弹窗、`blocked_requests` 记入越界 URL；**但 CPU 负载下 40 次重复点击有 39 次在关闭前到达越界主机**（目的端收到 `/popup-target` 39 次、`/favicon.ico` 若干次），轻载 15 次 0 泄漏、另一次轻载 3/12 泄漏 → 竞态窗口真实存在（见 R2-01） |
| T-020R R-02 | Minor | **已解决** | `tapjury/web/executor.py:918-955` 主页面 CDP 会话 `Target.setAutoAttach(autoAttach=True, waitForDebuggerOnStart=True, flatten=False)`，`_on_page_target_attached`（`:803-826`）对子 target 经 `Target.sendMessageToTarget` 发 `Fetch.enable` + `Runtime.runIfWaitingForDebugger`，`_handle_child_request_paused`（`:847-882`）套用同一 allow-list。复审探针（真实 Chrome）：入口 `127.0.0.1:<A>`、`allowed_origins=["http://localhost:<B>"]`，iframe `localhost:<B>/frame` 内 `<img src="http://127.0.0.1:<C>/leak.png">` → B `/frame` 正常加载，C **0 命中**，`blocked_requests` 含 `.../leak.png`；另测页面内专用 Web Worker `fetch` 越界 URL → 被拦并记录、C 0 命中。`tapjury/web/README.md:147-150` 已如实列出未测边界（OOPIF 内嵌套新进程 iframe；独立 worker 本次实测已拦） |
| T-021 F-01 | **Major（阻断项）** | **已解决（护栏）** | `tapjury/core/prompts.py`：`JUDGE_SYSTEM_PROMPT` 规则 3/4（FAIL 须在结束/停止前直接观察到 `fail_when`；`stopped`/`max_steps`/模型错误/安全 `blocked`/`safety_blocked` 无失败证据一律 BLOCKED、禁止以“未见通过证据”推断失败）+ `REVIEW_JUDGE_SYSTEM_SUFFIX`；`tapjury/core/runner.py:740-905`：`_request_judge_verdict`（同一解析重试 `JUDGE_PARSE_ATTEMPTS`、异常/解析失败→`blocked_verdict`，标签“复核判定”）、`_judge_case` 仅在首判 FAIL 且 `operator.finished_by ∈ {stopped, blocked}` 触发一次 `review=True` 复核；复核 FAIL（经 `finalize_verdict` 检查点/issue 完整校验）→ 保留首判 FAIL 并更新 `judged_at`；复核 PASS/BLOCKED/解析失败/模型不可用 → `_blocked_after_review` 最终 BLOCKED、`issue=None`、`missing` 含 `独立复核结论：<结果>`/`复核理由：…`/复核 missing；`done`/`max_steps`/`llm_error` 不触发复核。`tests/core/test_runner_review.py`（假模型/假执行器，注明非实机）覆盖 7 类场景：stopped 首判 FAIL→复核 BLOCKED/PASS 降级、stopped/blocked 复核 FAIL 保留、done 不复核（断言调用次数）、复核 `LLMError`、解析失败重试后降级/成功；`tests/core/test_prompts.py` 覆盖提示新口径与隔离断言；全量通过。未发现可比绕过或对合法 FAIL 的误伤（合法已观察失败后 `blocked` 的 FAIL 在复核仍 FAIL 时保留） |
| T-021 F-02 | Major（阻断项组） | **已解决（代码+测试）** | `web/live/live.js`：窗口集合改为 `run_started.cases` 中 `scope==='must'` 的 `case_id`（`makeCaseState` 默认 scope `'must'`，`applyCaseStarted` 对未知 must case 兜底入列）；`windowOrder` 为唯一建窗/切换/聚焦/轨迹/停止单位（`windowEl(caseId)`、`selectCase`/`focusCase`/`openTrace`/`requestStop(S.selectedCaseId)`）；仅探索用户不成窗；同一用户多个必测各占一窗，标签在多案例时追加 `case_id`，身份色/姓名仍取 `S.users[userId]`；`computeStats` 只遍历 `windowOrder`（active/queued/verified/blocked/issue 均按 must 案例；queued = 未 `case_started` 的 must 案例）；`renderStatePanel/switch/mobile/trace/plan` 均按 caseId；`samples/replay-demo` 兼容（run_started.cases 含 scope → N-01/N-02/N-03 三窗、U4 不出现）。`tests/web/test_live_page.py` 新增 4 个真实 Chrome 用例（3 must + 1 explore 3 窗/U4 无窗/排队=3；同用户 2 must 两窗互不串；5 must→5 窗；fill→click/wait/新 observation 清焦点框；replay-demo 三窗+回放徽标），全量通过 |
| T-021 F-04 | 同上 | **已解决（代码+测试）** | `applyAction`：仅 `type==='fill' && data.focus` 时写入 `c.visual.focus`（带 step），其他任何动作立即置 `null`；`applyObservation`：新 observation `step > focus.step` 时清除；`renderWindow` 仅在 `lastAction.type==='fill'` 且 `vis.focus.box` 有效时显示焦点框；切页/关闭/视口变化随 observation 清除。与契约-live §5/产品 `live.md` 一致 |
| T-021 F-03 | 新增/已修 | **已解决** | `tapjury/server/app.py:377-431, 974-1050, 1056-1090`：`_analysis_runs` 内存 + `<analyses>/<analysis_id>.run.json` 持久映射；`/api/runs` 在 `_lock`（改 `RLock`）内完成查找/登记/写映射，串行化并发。复审探针：4 线程并发 POST 同一 `analysis_id` → 全部 202、**同一 run_id**、仅 1 次 spawn，`idempotent` 标志实测为 `[None, True, True, True]`（首个非幂等、其余 3 个幂等）；完成后重提 → 仍返回原 run_id 且 `status:"completed", idempotent:true`；映射文件内容正确；spawn 失败清除 pending 后重提会新建并覆盖映射。pending stop：`POST /stop` 对 pending 返回 200 `queued_stop:true`，目录出现前不写文件；运行目录出现（`run.json` 未终态）后 watcher 写入 `control.json`（case_id 保留 stop_case/stop_all）；目录出现时已终态则不写；非法 `case_id` 400、未知 run 404；contracts-live §4 已同步 |
| T-021 F-05 | 新增/已修 | **已解决** | `tapjury/cli.py:729-760, 849-888, 1107-1182`：自启服务 `start_new_session=True, close_fds=True` 与 CLI 分离；运行创建成功后（`run_created=True`）CLI 结束/失败退出码/SIGINT 均**不终止**服务，`finally` 打印 `服务地址: http://127.0.0.1:<port>/` 与“本地服务保持运行以便查看实况/报告；如需停止请结束该 tapjury serve 进程”（`--json` 走 stderr）；启动前失败（如 400/3）或启动期异常（`except BaseException`）停止自启进程；外部已有且 runs_dir 匹配的服务不动、不打印 epilogue。`tests/cli/test_live.py` 新增/更新 10+ 项（detached spawn 参数、epilogue/保持存活、SIGINT、polling 异常、启动期中断清理、外部服务不动、真实本地 `tapjury serve` 集成保持存活）；SKILL/三宿主文档同步并保持“宿主内实测：未实测”。按裁定保持运行至用户手动停止，已在文档写明 |
| T-020 U-13 | Nit | **仍开放** | `samples/notes-app/README.md:103`、`samples/notes-app/acceptance.md:7,169` 仍写“基线尚未合入 T-017”；按 TJLead 交 TJQA T-021R 清理 |

## 3. 新增发现

### R2-01 R-01 弹窗守卫仍有请求泄漏竞态（Minor · R-01 部分解决）

- **位置**：`tapjury/web/executor.py:595-647`（`_setup_popup_guard` 使用 `Target.setAutoAttach(..., "waitForDebuggerOnStart": False, flatten=True)`；`_on_browser_target_attached` 收到 `attachedToTarget` 后才发送 `Target.closeTarget`）；`tapjury/web/README.md:137-146, 181` 声称“在首个请求发出前关闭，避免任何网络请求含 favicon”“目的端 0 请求”。
- **影响**：`waitForDebuggerOnStart=False` 时新弹窗 page target 不暂停，导航请求可在 Playwright 同步事件分发到 `_on_browser_target_attached`（并发出 `closeTarget`）之前离开浏览器；主线程忙于执行动作/截图或 CPU 竞争时几乎必现。结果是：弹窗页面被关闭、不残留、越界 URL 仍记入 `blocked_requests`，但**越界主机已收到弹窗的初始 GET（与 favicon）**——与 README 的“0 请求”承诺不符，仍是 R-01 所关注的越界请求泄漏。
- **复现（已实际运行，真实 Chrome 无头 + 本地 A/B 两服务，B 为未允许 origin）**：
  - 入口页含 `<a target="_blank" href="http://127.0.0.1:<B>/popup-target">`；循环「`observe` → `act(click)`」40 次，同时 3 个 Python 线程空转制造 CPU 竞争 → B 收到 `/popup-target` 39 次、`/favicon.ico` 若干次；`blocked_requests` 仍计数 40；`context.pages` 仅主页面（弹窗被关闭）。轻载下两次压力分别为 0/15 与 3/12 泄漏（3/12 那次同时有后台全量 pytest 在运行）。
  - 仅此页面（无跨站 iframe）即出现；与 R-02 无关。
- **最小修复建议**：
  1. 浏览器级 `Target.setAutoAttach` 改为 `waitForDebuggerOnStart=True`，在 `attachedToTarget` 回调里直接 `Target.closeTarget` 关闭弹窗——此时目标尚未恢复执行，不会有任何网络请求发出；
  2. 对 `open_app` 自建页面的豁免需在暂停状态下显式恢复（例如使用 `flatten=False` 的 `Target.sendMessageToTarget` 向该 target 发送 `Runtime.runIfWaitingForDebugger`，或仅在确认是弹窗时暂停/关闭——可按 `openerId` 区分，浏览器发起的 `context.new_page()` 无 opener）；
  3. 若暂不改实现，修正 `tapjury/web/README.md:137-146, 181` 的“0 请求（含 favicon）”表述为“创建时关闭弹窗页面；initial 请求可能在关闭前发出（竞态）”，并在文档与验收记录中如实列为残余风险。
- **应补回归测试**：重复 10+ 次点击 `target=_blank` 越界链接（可在动作间不 sleep，或高负载循环），断言目的端请求日志始终为空、`context.pages` 不残留、`blocked_requests` 每次记录；`open_app` 在 `waitForDebuggerOnStart=True` 下仍能正常打开（10 次压力）。

### 其他观察（非缺陷）

- `REVIEW_FINISH_REASONS` 仅含 `stopped`/`blocked`（按任务规格）；`done`/`max_steps` 路径下若判定模型违背提示（例如 `safety_blocked` 后 `done` 仍判 FAIL）无代码复核兜底，仍依赖判定提示与 LLM 语义（与 T-009 n-03 同类的残余风险，契约明确 `done`/`max_steps` 行为不变）。
- `tapjury/web/executor.py:536` `service_workers="block"` 与弹窗一律关闭（允许 origin 也不渲染）为已记录功能取舍；OOPIF 内嵌套新进程 iframe 未测；独立 web worker 本次探针验证会被子 target 守卫拦截并记入 `blocked_requests`。
- F-05 让自启 `tapjury serve` 在 CLI 退出后常驻直到手动结束（按裁定与文档）；无自动过期/端口回收，用户需按提示结束进程。
- T-021R 的 U-13 清理仍待 TJQA；`docs/qa/T-021-upgrade-acceptance.md` 在旧候选 `b8422f3` 上生成，最终验收需在新候选复跑。

## 4. 测试真实性与回归

- 全量 `TAPJURY_HEADLESS=1 uv run pytest -q -rs` → **518 passed, 4 skipped in 105.13s**；skip 均为 `TAPJURY_LIVE_TESTS=1` 门控（`tests/cli/test_e2e_pending.py` 2 项、`tests/core/test_live_smoke.py`、`tests/core/test_planner_live_smoke.py`），理由如实。
- 新增测试均为真实 Chrome（`tests/web` 54 项：`test_web_executor.py` 40、`test_live_page.py` 14）或注明“非实机证据”的假模型/假执行器单测（`tests/core/test_runner_review.py`、`tests/cli/test_live.py` stub 部分）；未发现以 Mock/假实现冒充实机证据。
- 新增 `tapjury/web/README.md` / `web/live/README.md` / `skills/tapjury/SKILL.md` / `docs/hosts/*.md` / `docs/contracts-live.md` 与本候选实现一致（除 R2-01 指出的“0 请求”表述需修正）。

## 5. 结论与未验证项

- **结论：`approve-with-findings`（可交付）**。T-021 阻断项 F-01 已修复并可证伪（停顿/受阻且未直接观察 `fail_when` 的 FAIL 经独立复核降为 BLOCKED、`issue=null`，合法 FAIL 保留）；F-02/F-03/F-04/F-05 已修复并经代码审阅、测试与本地探针确认；R-02 已解决；R-01 残留 R2-01 为 Minor（弹窗目标被关闭且记录 URL，但 initial/favicon 请求在负载下可泄漏至越界主机）。建议二选一：交付前用 `waitForDebuggerOnStart=True` 彻底封堵并补压力测试，或先修正 README 的“0 请求（含 favicon）”表述并在已知边界列明竞态；其余不阻断。U-13 交 TJQA 清理，最终验收以 TJQA 在定稿候选上的 T-021R 复测为准。
- **未验证项**：未由审查员发起真实模型端到端（全量默认跳过 live 项；以 TJLead 快速回归、TJBridge 记录与 TJQA T-021R 为准）；三宿主真实会话仍未实测；R2-01 仅在真实 Chrome 无头本机测量（未测有界面/Windows）；OOPIF 内嵌套新进程 iframe 未测；TJLead 记录的 `test_out_of_scope_subresources_and_navigation_are_blocked` 偶发失败本次未复现（T-015-fix5 处理中）。

## 6. 证据索引

- 全量测试：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → 518 passed, 4 skipped（105.13s）。
- R-01/R2-01：真实 Chrome 无头 + A/B 两服务，40 次重复 `target=_blank` 点击（3 线程 CPU 竞争）→ B 收到 `/popup-target` 39 次 + 多次 `/favicon.ico`，`blocked_requests` 40，弹窗不残留；轻载 0/15 与 3/12（后台全量 pytest 时）。
- R-02：真实 Chrome `allowed_origins=["http://localhost:<B>"]`、入口 `127.0.0.1:<A>`，iframe 内图片指向 `127.0.0.1:<C>` → B `/frame` 成功，C 0 命中，`blocked_requests` 含 `/leak.png`；专用 Worker fetch 越界 → C 0 命中且记录。
- F-03：并发 4 次 `POST /api/runs` 同一 `analysis_id` → 同一 run_id、spawn 1 次、`[None, True, True, True]`；完成重提 `status:"completed", idempotent:true`；pending stop → `queued_stop:true`、目录出现前无 control、出现后写入 `stop_case`；已终态出现时不写；非法 case 400。
- F-01/F-02/F-04/F-05：代码与测试审阅（`tests/core/test_runner_review.py` 7 项；`tests/web/test_live_page.py` 新增 4 项；`tests/cli/test_live.py` 新增/更新 10+ 项）；`open_app` 负载压力 10/10 正常。
- 文档复核：`docs/contracts-live.md` §4（F-03 幂等/pending stop）；SKILL 与三宿主 F-05 文案；`tapjury/web/README.md:137-150, 181`（R-01 表述见 R2-01）。
- 本报告文件：`docs/reviews/T-020R2-rereview.md`（`role/tjreview` 本地提交，未 push）。
