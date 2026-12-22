# T-020R3 最终确认：候选 `62d6e66` 的 R2-01 修复与文档

| 项 | 值 |
| --- | --- |
| 任务编号 | T-020R3 最终确认（TJReview） |
| 被审 SHA | `62d6e6663b5ccabc357298bd9bd18708e7c2c528`（`main` 最终候选） |
| 前次审查 | T-020R2 `0b94114`（`T-020R2-rereview.md`，结论 approve-with-findings，仅余 R2-01）；T-021R `0b94114`（TJQA，F-01～F-05 复测 PASS） |
| 复审工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`，已 `git merge main` 到 `62d6e66`） |
| 复审日期 | 2026-12-22 |
| 修改范围 | 仅新增本文件 `docs/reviews/T-020R3-confirm.md`；只读代码与本地探针，未改任何生产实现/测试/配置，未合并、未发布 |
| 结论 | **approve（可交付）** —— R2-01 已解决并经压力探针确认：越界 `target=_blank` 弹窗在暂停态创建即关闭，负载下 40 次重复点击目的端 0 请求（无 `/popup-target`、无 `/favicon.ico`），每次 `blocked_requests` 均记录；`open_app`/`close_app`、允许 origin 弹窗、R-02 OOPIF 均无回归；README 表述与实测一致；无新增阻断问题 |

## 1. 确认范围与方法

- 确认对象：`git diff 0b94114..62d6e66`。代码/文档改动仅 `tapjury/web/executor.py`（+62/−39）与 `tapjury/web/README.md`（+14/−10）；其余为 QA/审查/样例文档（`docs/qa/T-021R-retest.md`、`docs/reviews/T-020R2-rereview.md`、`samples/notes-app/{README,acceptance}.md`），**未触及** `core`/`server`/`cli`/`shared`。因此 T-021R 在 `0b94114` 上确认的 F-01～F-05 修复不受影响。
- 本地复跑：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → **518 passed, 4 skipped in 132.52s**（4 个 skip 全为 `TAPJURY_LIVE_TESTS=1` 门控，理由如实；本次全量未出现偶发失败）。
- 独立探针（真实 Chrome 无头 + 本地回环临时服务，无外网/无真实模型）：与 T-020R2 相同的 40 次重复 `target=_blank` 越界点击压力（叠加 3 线程 CPU 竞争）、`open_app`/`close_app` 10 次压力、允许 origin 的 `_blank` 弹窗、R-02 跨站 iframe 探针复跑；对偶发失败相关测试（`test_out_of_scope_subresources_and_navigation_are_blocked`、`test_out_of_scope_websocket_blocked_and_same_origin_websocket_allowed`）额外串行复跑 3 次（3×2 passed）。

## 2. R2-01 复核结论：已解决

| 检查点 | 结论 | 依据 |
| --- | --- | --- |
| 暂停态创建即关闭 | ✅ | `tapjury/web/executor.py:593-640` `_send_browser_auto_attach(enabled)`：启用时 `Target.setAutoAttach(autoAttach=True, waitForDebuggerOnStart=True, flatten=True, filter=[page])`（旧 CDP 无 filter 时回退不带 filter）；`_on_browser_target_attached`（`:642-660`）对 `type=="page"` 且 `waitingForDebugger` 为真的新 target 立即 `Target.closeTarget`，不再等待事件投递与网络谁先跑。初始页面在启用守卫前创建（`:589`），`open_app` 自建页面在 `_act_open_app`（`:1510-1524`）短暂 `Target.setAutoAttach(autoAttach=False)` 后 `context.new_page()` 再恢复启用；恢复后已有页面重连事件 `waitingForDebugger=false` 被忽略，不会误关主页面/自有页面 |
| 越界弹窗目的端 0 请求（含 favicon） | ✅ | 复审压力探针（真实 Chrome 无头；入口 A `127.0.0.1:<A>` 含 `<a target="_blank" href="http://127.0.0.1:<B>/popup-target">`，B 为未允许 origin；3 线程 CPU 空转竞争）：连续 40 次 `observe → click` → **B 收到请求 `[]`**（无 `/popup-target`、无 `/favicon.ico`）；`blocked_requests` 计数 40/40（每次均记录越界 `href`）；`context.pages` 始终仅主页面 `['http://127.0.0.1:<A>/']`。对比 T-020R2 同条件（修复前 39/40 泄漏、含多次 `/favicon.ico`）已消除竞态 |
| `blocked_requests` 汇总时序 | ✅ | `_wait_for_popup_event`（`:662-673`，最多 0.5s、10ms 泵事件）在带 `popup_hint` 的 click/激活键后等待弹窗事件被 `_on_browser_target_attached` 记录，再进入 `_finish_action` → `_finalize_popups(hint)`（`:1160-1173`）写入 `blocked_requests` 并随 `meta` 返回；40/40 次点击均记录，无遗漏。无 `popup_hint` 动作不额外等待 |
| `open_app`/`close_app` 无回归 | ✅ | CPU 负载下连续 10 次 `close_app → open_app` 全部成功（`ok=True`、`app_state=open`、页面内容正确），自有页面未被弹窗守卫误关；`_attach_page` 正常重挂 CDP Fetch 守卫 |
| 允许 origin 的 `_blank` 弹窗 | ✅ | `allowed_origins` 含 B 时点击 `target="_blank"` 指向 B：弹窗仍在暂停态被关闭、`context.pages` 仅主页面、B 收到请求 `[]`、`blocked_requests` 不记录（允许来源按设计不记越界） |
| R-02 OOPIF 无回归 | ✅ | 复跑探针：入口 `127.0.0.1:<A>`、`allowed_origins=["http://localhost:<B>"]`，iframe `localhost:<B>/frame` 正常加载（B 收到 `/frame`），其内 `<img src="http://127.0.0.1:<C>/leak.png">` 未触达 C（C 命中 `[]`），`blocked_requests` 含 `.../leak.png` |
| 偶发失败排查（T-015-fix5） | ✅（同源修复） | 根因即 R2-01 弹窗首请求逃逸（T-020R2 在负载下已实测 39/40 泄漏；TJLead 在 main 也复现 `secondary.requested_paths() == ['/popup-target']`）。暂停态关闭后本复审全量 518 passed 无失败，相关测试额外 3 次运行全绿；未弱化断言 |
| README 表述 | ✅ | `tapjury/web/README.md:137-153` 已改为 `waitForDebuggerOnStart=True` 暂停态创建即关闭（含 favicon 0 请求、不依赖事件/网络先后、已通过 4 路并发×5 次压力）、`open_app` 短暂关闭并恢复 autoAttach（`waitingForDebugger=false` 忽略）；如实保留已知边界（`window.open`/表单无 `href` 时不记越界 URL；嵌套 OOPIF 与独立 worker 未单独实测——独立 worker 本复审在 `0b94114` 实测已被子 target 守卫拦截；`service_workers="block"` 功能取舍；允许 origin 弹窗内容不渲染）。与实现/实测一致 |

## 3. 代码审阅备注（非问题）

- `_launch`（`executor.py:589`）将初始页面创建移到 `_setup_popup_guard` 之前，初始 about:blank 页面不在暂停范围，`_start` 随后用 `_attach_page` 挂主页面 CDP Fetch 守卫（探针确认入口页/子资源/重定向守卫正常）。
- `_act_open_app` 中关闭/恢复浏览器级 autoAttach 的窗口期极短；若主页面恰好同时脚本打开弹窗，该瞬间弹窗可能不被暂停关闭——属理论竞态窗口，不影响常规弹窗守卫；如需完全封闭可后续在 `open_app` 期间保持 autoAttach 并以 `waitingForDebugger`/opener 区分自有页面，当前不阻断。
- `_wait_for_popup_event` 对带 `popup_hint` 但实际未创建弹窗的点击最多增加 0.5s 延迟（例如 `target="_blank"` 被页面脚本取消）；行为可接受。
- F-05 自启服务常驻、`service_workers="block"`、`window.open` 无 href 不记 URL 等为已文档化行为/边界，沿用 T-020R/T-020R2 的残余记录。

## 4. 残余与未验证项

1. 审查员未发起真实模型端到端运行；真实 Chrome + 真实模型在候选 `0b94114` 上的 W/S/R/F-01～F-05 复测见 TJQA `docs/qa/T-021R-retest.md`，最终候选 `62d6e66` 的最小回归由 TJQA T-021S 另行记录（本候选相对 `0b94114` 只改弹窗守卫与 README，不动 core/server/cli）。
2. 三宿主（Codex / Claude Code / DeepSeek Harness）真实会话内 Skill 调用仍未实测（文档如实标注“未实测”）。
3. 弹窗/OOPIF 探针仅在本机真实 Chrome 无头 + 本地回环服务验证；未测有界面模式、Windows；嵌套 OOPIF（OOPIF 内再嵌跨进程 iframe）未测；`window.open` 无 `href` 时越界 URL 不入 `blocked_requests` 为已记录边界（弹窗仍暂停态关闭、零请求）。
4. 继承 T-021/T-021R 的非阻断未测项：A06 真机（Freefall/Android/iOS）、宿主侧 S01–S03、滚动实机事件、`still_failing`/`unverified` 复测对比实跑、200% 缩放、`--allow-remote` 真实远程目标。

## 5. 结论

**approve（可交付）**。最终候选 `62d6e66` 相对已通过 TJQA T-021R 全量复测的 `0b94114` 仅修改 `tapjury/web/executor.py` 与 `tapjury/web/README.md`；R2-01 已解决并经负载压力探针确认（40/40 点击 0 请求且 40/40 记录），`open_app`/允许 origin 弹窗/OOPIF 无回归，全量 518 passed, 4 skipped，偶发失败根因同源修复且本次未复现。T-020R2 仅余的 R2-01 关闭，无新增阻断或未关闭 Major/Minor 问题，可进入最终交付汇总。

## 6. 证据索引

- 全量测试：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → 518 passed, 4 skipped（132.52s）。
- R2-01 压力：真实 Chrome 无头 + 三角色本地服务（A 入口/B 未允许目标）；3 线程 CPU 竞争下 40 次 `observe→click(target=_blank 越界 href)` → B 请求日志 `[]`、`blocked_requests=40`（0 次遗漏）、`context.pages` 仅主页面。
- `open_app`/`close_app`：CPU 竞争下 10/10 成功。
- 允许 origin `_blank`：弹窗关闭、B 请求 `[]`、`blocked_requests=[]`。
- R-02 复跑：iframe 允许加载、越界图片 C 0 命中、`blocked_requests` 含 `/leak.png`。
- 偶发测试：`tests/web/test_web_executor.py -k "out_of_scope_subresources_and_navigation_are_blocked or out_of_scope_websocket"` 连续 3 次 → 每次 2 passed。
- 文档：`tapjury/web/README.md:137-153`；`docs/qa/T-021R-retest.md`（TJQA，`0b94114`）。
- 本报告文件：`docs/reviews/T-020R3-confirm.md`（`role/tjreview` 本地提交，未 push）。
