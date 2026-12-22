# T-021T 最终候选快速确认（`4c7ecf2dac6954797d5d1407864c51e1085506dd`）

## 1. 候选、环境与范围

| 项 | 实测值 |
| --- | --- |
| 最终候选 SHA | `4c7ecf2dac6954797d5d1407864c51e1085506dd`（`git merge main` 从 `a0c247c` 快进，`git rev-parse HEAD` 一致） |
| 日期 | 2026-12-22（UTC 05:25–05:28） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不 push） |
| 操作系统 / Python | macOS 27.2.1（Darwin 27.2.0）/ Python 3.12.15（`uv sync`） |
| Chrome 与模式 | 真实 Google Chrome 159.0.8154.113；`TAPJURY_HEADLESS=1` 无头（Playwright `channel="chrome"`） |
| Playwright / pytest | 1.66.1 / 9.2.0 |
| 真实模型 | `deepseek-flash[1m]`（仅记录模型名，不写令牌/端点） |
| 端口与运行目录 | notes-app 8765（buggy → good 切换）；TapJury 服务 8790；运行目录 `.tapjury/t021t/runs` |
| 产物 | `.tapjury/t021t/{runs,logs,screens,scripts}`（截图 19 张；gitignored，不提交） |
| 相对 T-021S 候选 | T-021S 验收候选为 `62d6e66`；本候选仅多 `6c733a8`（`tapjury/web/executor.py` 的 `_wait_for_popup_event` 默认超时 0.5→1.0 s、`tapjury/web/README.md`、`tests/web/test_web_executor.py` +81 行 2 个测试）以及文档提交 `docs/qa/T-021S-final-confirm.md`、`docs/reviews/T-020R3-confirm.md` |
| 文档提交 SHA | 见 `git log -1 -- docs/qa/T-021T-final-confirm.md`（本地提交；文档不能包含自身提交哈希） |

**范围**：差异核对 + W-B 单次真实运行（含 `/live` 快速核对）+ S 单次真实运行（含 F-05 自启服务保持运行确认）+ `TAPJURY_HEADLESS=1 uv run pytest -q` 全量辅助核对。

## 2. 差异核对（`62d6e66..4c7ecf2`）

- `git diff --stat 62d6e66..4c7ecf2`：

  | 文件 | 变更 |
  | --- | --- |
  | `tapjury/web/executor.py` | 1 行：`def _wait_for_popup_event(self, timeout_s: float = 0.5)` → `1.0`（2 行 +/-） |
  | `tapjury/web/README.md` | 文档更新：记录 15 次越界 `target=_blank` 压力、4 路并发 × 5 次、`open_app` 连续 10 次 `close_app→open_app`、扁平化 auto-attach 说明、`tests/web/test_web_executor.py` 19→21 个实机测试 |
  | `tests/web/test_web_executor.py` | +81 行：新增 `test_out_of_scope_popup_guard_stays_zero_requests_under_repeated_clicks`（2 个后台 CPU 负载线程下连续 15 次越界弹窗点击，目的端 0 请求且每次 `blocked_requests` 记录）与 `test_open_app_works_repeatedly_after_close`（连续 10 次 `close_app→open_app`，内容保留、元素与截图断言） |
  | `docs/qa/T-021S-final-confirm.md` | 新增（T-021S 验收记录） |
  | `docs/reviews/T-020R3-confirm.md` | 新增（T-020R3 审查确认文档） |

  合计 `5 files changed, 274 insertions(+), 17 deletions(-)`。
- `git diff 62d6e66..4c7ecf2 -- tapjury/`：仅上述 `executor.py` 1 行与 `web/README.md`；**无其他生产代码改动**。
- `git diff 62d6e66..4c7ecf2 -- tests/`：仅 `tests/web/test_web_executor.py` 新增 2 个测试；**无既有测试修改/删除**。
- **1 行超时的生效范围**：`_wait_for_popup_event()` 仅在 `popup_hint` 非空时调用——`popup_hint = _popup_hint_from_info(info)` 仅当被点击/激活的元素带有非空 `href` 且 `target` 非空且不是 `_self/_parent/_top` 时返回非空（`executor.py` `_popup_hint_from_info`）；`click` 与激活键路径才会调用。**notes-app 不含此类链接**：`samples/notes-app/static/index.html`、`app.js` 与 `server.py` 中只有 `<link rel="icon">`/`<link rel="stylesheet">`，没有任何 `<a href>`、`target=`、`_blank`、`window.open` 或 `popup_hint`；因此该 1 行超时在 W-B 与 S 运行中不会被触发，对 W-B/S 无行为影响。
- **结论**：除上述 1 行超时、README、2 个测试与验收/审查文档外，**无其他行为改动**。

## 3. W-B · buggy 固定计划 `--live`（单次真实运行）

- **准备**：启动 `uv run python samples/notes-app/server.py --mode buggy --port 8765`（`notes-app listening on http://127.0.0.1:8765/`）；确认 8790 无服务（`/api/health` HTTP 000），由 `run --live` 自启 serve。
- **实际命令**（后台，`logs/wb-run.log`、`logs/wb-run-meta.json`）：
  `TAPJURY_HEADLESS=1 uv run tapjury run --live --plan samples/notes-app/plans/plan.buggy.json --runs-dir .tapjury/t021t/runs --json`
  → `run_id=r-20261222T052524Z-7d3b`，`live_url=http://127.0.0.1:8790/live/r-20261222T052524Z-7d3b`，`report_url=http://127.0.0.1:8790/report/r-20261222T052524Z-7d3b`。
- **首屏输出与退出**：`run_id`/`live_url`/`report_url` 在 **0.54 s** 输出（stderr，因 `--json`；远早于结束）；逐人进度行随后出现；**退出码 1**，总耗时 24.65 s（05:25:23Z → 05:25:48Z）；结束时（24.64 s）打印 epilogue：`服务地址: http://127.0.0.1:8790/` 与 `本地服务保持运行以便查看实况/报告；如需停止请结束该 tapjury serve 进程`。
- **运行结果**（`.tapjury/t021t/runs/r-20261222T052524Z-7d3b/`）
  - `run.json`：`plan_id=notes-local-B`、`status=completed`、`cases_planned/cases_run=[N-01,N-02,N-03]`、`product={本地笔记,B,web,http://127.0.0.1:8765/,local}`。
  - `verdicts.json`：**N-01 PASS**、**N-02 PASS**、**N-03 FAIL**（`issue`: `data_loss`/`P0`，title“《读书会》保存提示“已保存”后关闭重开正文回退为旧内容”；`operator.finished_by="blocked"`，轨迹在结束前已直接观察到 fail_when——step 2 保存→step 4 重开、step 7 保存→step 9 重开均读回“周六在东门集合”，判定维持 FAIL）。
  - `report.json`：`counts={"must_total":3,"attempted":3,"conclusive":3,"pass":2,"fail":1,"blocked":0,"not_run":0}`；`issues` **恰 1 项** `I-01`：`priority=P0`、`category=data_loss`、`title="《读书会》保存提示“已保存”后关闭重开正文回退为旧内容"`、`affected_cases=["N-03"]`、`affected_users=["U3"]`、`observation_count=1`、`evidence=["E09","E10","E12","E13","E14"]`（E09 `initial_state` step0、E10 `save_feedback` step2、E12 `reopen_view` step4、E13 `save_feedback` step7、E14 `reopen_view` step9；E11 为 step2 的 `ux_finding`）、`status="open"`、`handled=false`；`ux_findings=[U-01 空状态与编辑表单同时展示, U-02 保存状态反馈与实际持久化不一致]`；`scope.explore=[E-01 selected=false]`；`platform_support.web=tested_in_this_run`；`needs_retest={blocked:[],not_run:[]}`。
  - 证据检查点：N-03 含 `initial_state`（E09）、`save_feedback`（E10、E13）、`reopen_view`（E12、E14）；N-01 E01 `initial_state`/E03 `save_feedback`/E04 `reread_view`；N-02 E05–E08（`initial_state`/`second_edit`/`switch_to_purchase`/`return_to_trip`）。
  - `report.md`：`- [ ] I-01 · P0 · 数据丢失 · 《读书会》保存提示“已保存”后关闭重开正文回退为旧内容` 与 `关联问题：I-01`，与 `report.json` 及报告页一致。
  - `live/events.jsonl`：80 条，`run_id` 全部一致、`seq` 连续；类型 `run_started 1 / case_started 3 / status 25 / observation 25 / action 22 / verdict 3 / run_finished 1`；**无 `thought`**。
- **报告页**（`/report/r-20261222T052524Z-7d3b`，`logs/wb-report.json`、`screens/wb-report-1440.png`、`wb-report-390.png`）
  - 标题“本地笔记 B 报告 · TapJury”；首屏“先修 1 项 · 《读书会》保存提示“已保存”后关闭重开正文回退为旧内容”；counts `PASS 2 FAIL 1 BLOCKED 0 NOT_RUN 0`。
  - 优化清单 `I-01 · 《读书会》保存提示“已保存”后关闭重开正文回退为旧内容`、P0 数据丢失、待复测、1 名用户 / 1 个任务 / 1 次观察、查看证据 / 复测这一项。
  - 关键帧对照：“第 2 步 +05 s 保存（证据 E10）→ 第 4 步 +07 s 重开（证据 E12）… **变化 北门 → 东门**”；`close_app` 后 `open_app` 重新加载完成读回“周六在东门集合”。
  - **0 console error、0 pageerror、0 ≥400、无坏图**。
- **`/live` 快速核对（真实 Chrome，68 次采样，`logs/wb-live.json`、`screens/wb-live-*.png`）**
  - 窗口恒为 **3 个**、`data-case-id` 恒 `[N-01,N-02,N-03]`、`data-layout="3"`（左大 N-01 + 右侧上下 N-02/N-03）；全程无 `E-01`/U4 探索窗；窗头 `01 新手 N-01`（创建、保存、再次阅读中文笔记）、`02 高频用户 N-02`（快速连续编辑并切换笔记）、`03 回访者 N-03`（修改后关闭并重开应用），颜色 `u-c1/u-c2/u-c3`。
  - 顶部指标只按必测计算：首个采样 `活跃 3 排队 0 已验证 0/3 已发现问题 0 阻塞 0`；结束 `活跃 0 排队 0 已验证 3/3 已发现问题 1 阻塞 0`；结束 chip `已结束`，`查看报告` href `/report/r-20261222T052524Z-7d3b`。
  - 结束态 3 窗 `focusVisible` 全 false（无残留焦点框）；0 console error / 0 pageerror / 0 ≥400。截图：`wb-live-1440-t{00,01,14,28,42,56}.png`、`wb-live-focus-1440.png`、`wb-live-cursor-1440.png`、`wb-live-390.png`、`wb-live-end-1440.png`、`wb-live-end-390.png`。
- **serve 处置**：W-B 自启 serve 在 CLI 退出后仍存活（`/api/health` 200，`runs_dir=…/.tapjury/t021t/runs`；PID 8693 命令行含 `tapjury serve` 与 `.tapjury/t021t/runs`）；随后为让 S 重新验证 F-05 自启，按端口核对命令行后 `SIGTERM` 结束 PID 8693，8790 释放。
- **结论**：W-B **PASS**（与验收真值一致）。

## 4. S · good 3 用户（单次真实运行，含 F-05 自启保持运行）

- **准备**：停 buggy server，启动 `uv run python samples/notes-app/server.py --mode good --port 8765`；确认 8790 无服务（`/api/health` HTTP 000）。
- **实际命令**（由 `.tapjury/t021t/scripts/f05_keepalive.py` 启动并记录日志/计时，`logs/f05.json`、`logs/f05-cli.log`）：
  `TAPJURY_HEADLESS=1 uv run tapjury run --live --plan samples/notes-app/plans/plan.good.json --runs-dir .tapjury/t021t/runs --json`
  → `run_id=r-20261222T052609Z-101a`，`live_url=http://127.0.0.1:8790/live/r-20261222T052609Z-101a`，`report_url=http://127.0.0.1:8790/report/r-20261222T052609Z-101a`。
- **首屏输出与退出**：三个链接在 **0.20 s** 输出（stderr）；**退出码 0**，CLI 于 12.57 s 结束；结束输出（stderr，11.75 s）：`服务地址: http://127.0.0.1:8790/` 与 `本地服务保持运行以便查看实况/报告；如需停止请结束该 tapjury serve 进程`。
- **运行结果**（`.tapjury/t021t/runs/r-20261222T052609Z-101a/`）：`plan_id=notes-local-A`、`status=completed`、`cases_planned/cases_run=[N-01,N-02,N-03]`；`counts={"must_total":3,"attempted":3,"conclusive":3,"pass":3,"fail":0,"blocked":0,"not_run":0}`；`issues=[]`、`ux_findings=[]`、无 `data_loss` 误报；`scope.explore=[E-01 selected=false]`；`platform_support.web=tested_in_this_run`；`live/events.jsonl` 65 条、`seq` 连续、**无 `thought`**；run_id 与 W-B 独立。
- **CLI 退出后自启 serve 与实况/报告**：
  - `GET http://127.0.0.1:8790/api/health` → **200** `{"ok":true,"version":"0.1.0","runs_dir":"…/.tapjury/t021t/runs","allow_remote":false}`；`lsof` 显示 PID 9225 监听 8790，`ps` 命令行 `… -m tapjury serve --host 127.0.0.1 --port 8790 --runs-dir …/.tapjury/t021t/runs`。
  - 已打开的实况页在 CLI 退出后采样（t=14.07 s）：**chip=“已结束”**、`活跃 0 排队 0 已验证 3/3 已发现问题 0 阻塞 0`、`查看报告` 可见（`/report/r-20261222T052609Z-101a`）、窗口 `[N-01,N-02,N-03]`；0 console error / 0 pageerror / 0 ≥400。
  - 点击“查看报告” → 跳转 `/report/r-20261222T052609Z-101a`：标题“本地笔记 A 报告 · TapJury”，首屏“3/3 项必测通过。本轮未发现确认缺陷。”、counts `PASS 3 FAIL 0 BLOCKED 0 NOT_RUN 0`、“本轮没有确认缺陷。”、无坏图、0 console error。
  - 截图：`screens/f05-live-running-1440.png`、`f05-live-390.png`、`f05-live-end-1440.png`、`f05-live-end-390.png`、`f05-report-1440.png`、`f05-report-390.png`。
  - 手动结束自启 serve：核对 PID 9225 命令行含 `tapjury serve` 与 `.tapjury/t021t/runs` 后 `SIGTERM` → `port_8790_free_after_kill=true`、`/api/health` 不可达。
- **结论**：S **PASS**。

## 5. 全量 pytest 辅助核对

- **命令**：`TAPJURY_HEADLESS=1 uv run pytest -q`（`logs/pytest-all.log`、`logs/pytest-all-meta.json`）
- **结果**：**`520 passed, 4 skipped in 93.14s (0:01:33)`**，退出码 **0**（包装器记录耗时 93.35 s，05:26:32Z → 05:28:05Z）。
- **4 个 skipped 原因**（均为默认关闭的真实模型/Chrome 实机 smoke/e2e 门控，`TAPJURY_LIVE_TESTS=1` 才运行；非失败项）：
  1. `tests/cli/test_e2e_pending.py::test_e2e_real_chrome_good_plan_run_live_exit_0_and_report`（`TAPJURY_LIVE_TESTS != 1` 时 `pytest.skip("live tests disabled …")`）
  2. `tests/cli/test_e2e_pending.py::test_e2e_real_chrome_buggy_run_live_then_fixed_retest_live`（同上）
  3. `tests/core/test_live_smoke.py::test_live_llm_minimal_text_smoke`（`TAPJURY_LIVE_TESTS != 1` 时 skip）
  4. `tests/core/test_planner_live_smoke.py::test_live_planner_real_chrome_and_model_observe_only`（`TAPJURY_LIVE_TESTS != 1` 时 skip）
- 说明：本次新增的 `tests/web/test_web_executor.py` 2 个实机测试包含在 520 passed 内（真实 Chrome 无头）；`tests/samples`、`tests/web`、`tests/report`、`tests/server` 无跳过。

## 6. 新发现问题 / 观察项

- **未发现新确认缺陷或回归。**
- 非阻断观察：
  1. **O-1**：W-B 的 I-01 标题为“《读书会》保存提示“已保存”后关闭重开正文回退为旧内容”，与 T-021/T-021R/T-021S 各轮措辞略有差异；`priority=P0`、`category=data_loss`、`affected_cases=[N-03]`、`affected_users=[U3]`、`observation_count=1` 与检查点（`initial_state`/`save_feedback`/`reopen_view`）一致，属模型措辞波动。
  2. **O-2**：W-B 的 N-03 操作者以 `blocked` 收尾，但失败证据（保存→重开旧内容）在结束前已被直接观察两次，判定维持合法 FAIL 并生成唯一 P0 `data_loss`。
  3. **O-3**：W-B 与 S 均触发 `run --live` 自启 serve 并打印 epilogue“服务地址/保持运行”文案；结束时均按端口核对命令行后手动结束对应 serve；`logs/r-<run_id>.log` 为服务端子进程日志。
  4. **O-4**：1.0 s 弹窗等待超时仅在带 `popup_hint` 的动作（非 `_self/_parent/_top` 且带 `href` 的链接点击/激活键）生效；notes-app 无任何 `<a href>`/`target`/`_blank`/`window.open`，本轮 W-B/S 未触发该路径，也未被新测试以外的变化影响。

### 继承的非阻断未测项（与 T-021/T-021R/T-021S 一致）

| 项 | 状态 | 说明 / 恢复条件 |
| --- | --- | --- |
| A06 桌面 App（Freefall）/ Android / iOS 真机与移除条件/恢复流程 | **BLOCKED / 未实测** | 无 Freefall.app、无授权真机/Appium/签名测试构建 |
| S01–S03 三宿主真实会话 Skill 调用（Codex / Claude Code / DeepSeek Harness） | **BLOCKED / 未实测** | 本机无对应宿主命令/真实会话；CLI live 流程由本轮 S 实跑覆盖 |
| 滚动动作实机事件（`scroll` / `scroll-ind`） | **未覆盖** | 本次运行仍无 scroll action（页面 1280×800 无需滚动） |
| `still_failing` / `unverified` 复测对比 | **未覆盖** | 仅 `verified_resolved` 路径已在 T-021/T-021R 验证 |
| 200% 浏览器缩放对齐 | **未单独量测** | T-021 已量测 1440/聚焦/390/横屏，误差 ≤0.015 px；本次未重做 |
| `--allow-remote` 远程授权模式 | **未实测** | 保持默认关闭（`/api/health` `allow_remote:false`） |

## 7. 结论

**最终候选 `4c7ecf2` 确认通过**：W-B 实跑（`r-20261222T052524Z-7d3b`：退出码 1、3/3/3 pass 2 fail 1、N-01/N-02 PASS、N-03 FAIL、唯一 P0 `data_loss` I-01、证据含 `initial_state`/`save_feedback`/`reopen_view`、两帧“北门 → 东门”、`/live` 3 窗无探索窗且无残留焦点）与验收真值一致；S 实跑（`r-20261222T052609Z-101a`：退出码 0、3/3 PASS、`issues=[]`、无 `data_loss`、live 无 `thought`、自启 serve 保持运行且结束态/报告可打开）一致；`TAPJURY_HEADLESS=1 uv run pytest -q` 为 `520 passed, 4 skipped`（4 项均为 `TAPJURY_LIVE_TESTS=1` 门控）。结合 T-021R 在 `0b94114` 的全量复测（F-01–F-05 全部 PASS、W/S/R 回归 PASS）与 T-021S 在 `62d6e66` 的最小回归，且最终候选相对 `62d6e66` 仅 1 行超时（仅 `popup_hint` 动作可能生效，notes-app 无此类链接）+ README + 2 测试（+验收/审查文档），**建议最终候选可交付（附 §6 非阻断未测项）**。

## 8. 截图与产物索引（`.tapjury/t021t/`，gitignored）

- **截图（`screens/`，19 个 PNG）**：
  - W-B 实况：`wb-live-1440-t{00,01,14,28,42,56}.png`、`wb-live-focus-1440.png`、`wb-live-cursor-1440.png`、`wb-live-390.png`、`wb-live-end-1440.png`、`wb-live-end-390.png`。
  - W-B 报告：`wb-report-1440.png`、`wb-report-390.png`。
  - S（good，F-05 自启保持运行）：`f05-live-running-1440.png`、`f05-live-390.png`、`f05-live-end-1440.png`、`f05-live-end-390.png`、`f05-report-1440.png`、`f05-report-390.png`。
- **运行**：`runs/r-20261222T052524Z-7d3b`（W-B）、`runs/r-20261222T052609Z-101a`（S）；`analyses/` 含两份计划。
- **日志（`logs/`）**：`wb-run.log`、`wb-run-meta.json`、`wb-run-id.txt`、`wb-live.json`、`wb-report.json`、`f05.json`、`f05-cli.log`、`pytest-all.log`、`pytest-all-meta.json`、`notes-8765-buggy.log`、`notes-8765-good.log`、`r-<run_id>.log`（服务端子进程日志）。
- **脚本（`scripts/`）**：`run_logged.py`、`live_watch_r.py`、`report_shot.py`、`hash_dir.py`、`f05_keepalive.py`（均指向 `.tapjury/t021t` 路径；只读复制自 `.tapjury/t021r`/`.tapjury/t021s` 后改路径）。
- **清理与未污染核对**：停止 notes-app（8765）与自启 serve（核对命令行后结束；PID 8693、9225）；`lsof -nP -iTCP:8765 -iTCP:8766 -iTCP:8790 -iTCP:8792 -iTCP:8795 -sTCP:LISTEN` 无监听（ALL_PORTS_FREE）；`.tapjury/t021`、`.tapjury/t021r`、`.tapjury/t021s` 既有证据 0 个文件在本轮新增/修改；本轮唯一改动为新增本文件；`git status --short` 仅该文件、`git diff --check` 干净、`git diff --stat 4c7ecf2..HEAD` 仅该文件。
