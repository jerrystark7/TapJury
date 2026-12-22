# T-020R4 最终确认：候选 `4c7ecf2` 的 T-015-fix6 补充差异

| 项 | 值 |
| --- | --- |
| 任务编号 | T-020R4 最终确认（TJReview） |
| 被审 SHA | `4c7ecf2dac6954797d5d1407864c51e1085506dd`（`main` 最终候选） |
| 前次确认 | T-020R3 `62d6e66`（`T-020R3-confirm.md`，结论 **approve（可交付）**） |
| 复审工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`，已 `git merge main` 到 `4c7ecf2`） |
| 复审日期 | 2026-12-22 |
| 修改范围 | 仅新增本文件 `docs/reviews/T-020R4-confirm.md`；只读与本地复跑，未改任何代码/测试/配置，未合并、未发布 |
| 结论 | **approve（可交付）** —— `62d6e66..4c7ecf2` 仅含 `_wait_for_popup_event` 默认超时 0.5→1.0s（1 行）、`tapjury/web/README.md` 与 2 个真实 Chrome 压力测试（另含 T-021S/T-020R3 确认文档）；无其他行为改动；T-020R3 的 approve 结论延续至 `4c7ecf2` |

## 1. 差异核对（`git diff 62d6e66..4c7ecf2`）

`git diff --name-only 62d6e66..4c7ecf2` 共 5 个文件，无其他路径改动：

| 文件 | 改动 | 评估 |
| --- | --- | --- |
| `tapjury/web/executor.py` | `_wait_for_popup_event(self, timeout_s: float = 1.0)`（原 `0.5`，`:662`） | 仅默认超时值 1 行；调用点仅在带 `popup_hint` 的 click（`:1253`）与激活键 press_key（`:1431`）之后，无 `popup_hint` 的动作无额外等待。**零请求保证由 `Target.setAutoAttach(waitForDebuggerOnStart=True)` 暂停态创建即 `Target.closeTarget` 决定，与本超时无关**；超时仅用于等待暂停弹窗的 `attachedToTarget` 事件被记录后再 `_finalize_popups` 汇总 `blocked_requests`。上限从 0.5s 提到 1.0s 只增加负载下事件汇总之余量（更不易漏记 `blocked_requests`），不会放宽任何越界请求拦截；对“带 `popup_hint` 但实际未创建弹窗”的点击最多多等 0.5s 延迟，属可接受行为。**不影响 T-020R3 的 R2-01 结论与 `62d6e66` 上 40/40 零请求压力结果** |
| `tapjury/web/README.md` | 更新压力验证说明（15 次越界 `_blank` + 2 后台 CPU 线程目的端 0 请求且每次 `blocked_requests` 记录；4 路并发×5 次 20/20；`open_app` 连续 10 次正常）；补充扁平浏览器级暂停会话无法经 Playwright CDP 单独恢复故 `open_app` 短暂关闭再恢复 autoAttach；已知边界新增“`open_app` 创建自有页面的短暂 autoAttach 关闭窗口内主页面若恰自行弹窗则不经暂停关闭（毫秒级窗口）”；`requires_chrome` 测试数 19→21 | 与实现及本复审/前次实测一致；如实保留 `window.open`/表单无 `href` 不记 URL、嵌套 OOPIF 与独立 worker 未单独实测、`service_workers="block"`、允许 origin 弹窗不渲染内容等边界 |
| `tests/web/test_web_executor.py` | +81 行：新增 2 个 `@requires_chrome` 真实 Chrome 测试（见 §2） | 断言严格、无跳过/无弱化、清理完整（`finally` 停负载线程与 secondary 服务） |
| `docs/qa/T-021S-final-confirm.md` | TJQA 在 `62d6e66` 的 T-021S 最小回归记录（随 main 合入） | 文档，无代码影响 |
| `docs/reviews/T-020R3-confirm.md` | 本复审上一轮确认报告（随 main 合入） | 文档，无代码影响 |

核对确认 `pyproject.toml`/`uv.lock`/`.gitignore`/`tapjury/{shared,core,report,server,cli.py,device}`/`web/`/`skills/`/`docs/contracts-live.md` 在 `62d6e66..4c7ecf2` 间**均无改动**。

### 新增测试可信性

1. `test_out_of_scope_popup_guard_stays_zero_requests_under_repeated_clicks`：启动第二个 `FixtureServer`（未允许 origin）与 2 个后台 CPU 负载线程；在 `/origin` 页面连续 15 次点击 `target=_blank` 越界链接，每次断言 `res.ok and res.error is None`、`blocked_requests` 含精确的 `secondary.base_url + "/popup-target"`、主页面仍 `app_state=="open"` 且标题为“跨域拦截样例”；15 次后断言 `secondary.requested_paths() == []` **且** `secondary.raw_requests() == []`（`raw_requests` 含所有请求路径，能捕获 favicon 等任何逃逸请求）。未放宽断言、未 skip；与 T-020R2 抓到的竞态（39/40 泄漏）相对，是可直接证伪 R2-01 的回归测试。
2. `test_open_app_works_repeatedly_after_close`：在 `/app` fixture 上保存笔记后连续 10 次 `close_app → open_app`，断言每次 `open_app` `ok`、`app_state=="open"`、URL、持久化文本“已存：重复开关保留内容”、元素表一致，并校验最终截图；覆盖 `open_app` 的 autoAttach 短暂关闭/恢复与 `waitingForDebugger=false` 过滤路径。
3. `grep -c "@requires_chrome" tests/web/test_web_executor.py` = 21，与 README 更新后的“21 个 `requires_chrome` 实机冒烟”一致；`tests/web/test_live_page.py` 计数说明未变。

## 2. 本地验证

- 全量：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → **520 passed, 4 skipped in 101.42s**（与 TJLead 预期一致；4 个 skip 全为 `TAPJURY_LIVE_TESTS=1` 门控，理由如实；无偶发失败）。
- 新测试单独复跑 2 次：`tests/web/test_web_executor.py -k "popup_guard_stays_zero_requests or open_app_works_repeatedly"` → 每次 **2 passed**（10.52s / 8.80s），无 flaky。
- T-020R3 在 `62d6e66` 上的独立探针结论在本候选适用（代码仅差 1 行超时默认值）：3 线程 CPU 竞争下 40 次重复 `target=_blank` 越界点击目的端 0 请求（无 `/popup-target` 无 `/favicon.ico`）、`blocked_requests` 40/40；`open_app`/`close_app` 负载下 10/10 正常；允许 origin `_blank` 暂停态关闭且 0 请求；R-02 OOPIF 越界图片被拦并记录。本候选新增的 15 次压力测试（2 负载线程）再次确认零请求保证。

## 3. 结论、残余与未验证项

- **结论：approve（可交付）**。`62d6e66..4c7ecf2` 仅含所述低风险改动（1 行超时放宽以增强 `blocked_requests` 汇总稳健性、README 与 2 个真实 Chrome 压力/恢复测试及确认文档），无其他行为或依赖变化；R2-01 零请求保证不受影响且新增压力测试可证伪；T-020R3 的 approve 结论延续至最终候选 `4c7ecf2`。
- **残余/已知边界**（沿用 T-020R3 与 README）：`window.open`/表单无 `href` 时越界 URL 可能不记入 `blocked_requests`（弹窗仍暂停态关闭、零请求）；`open_app` 创建自有页面的毫秒级 autoAttach 关闭窗口内主页面若并发自行弹窗则不经暂停关闭（已在 README 写明）；嵌套 OOPIF 与独立 worker 未单独实测（独立 worker 在 `0b94114` 实测已被子 target 守卫拦截）；`service_workers="block"`；允许 origin 弹窗内容不渲染；带 `popup_hint` 但未实际弹窗时点击最多增加 1.0s 等待。
- **未验证项**：审查员未发起真实模型端到端；真实 Chrome+模型的最小回归由 TJQA 在最终候选执行（T-021S 已记录 `62d6e66` 上 W-B/S PASS；`4c7ecf2` 的 T-021T 以 TJQA 记录为准）；三宿主真实会话未实测；有界面模式/Windows、A06 真机、滚动实机事件、`still_failing`/`unverified`、200% 缩放、`--allow-remote` 等继承 T-021/T-021R 的非阻断未测项。

## 4. 证据索引

- 差异：`git diff --name-only 62d6e66..4c7ecf2` → 仅 5 文件（上表）；`git diff 62d6e66..4c7ecf2 -- tapjury/web/executor.py` → 仅 `timeout_s: float = 0.5` → `1.0`。
- 测试：全量 `TAPJURY_HEADLESS=1 uv run pytest -q -rs` → 520 passed, 4 skipped（101.42s）；新增 2 个真实 Chrome 测试单独复跑 2 次均 2 passed；`grep -c @requires_chrome` = 21。
- 代码：`tapjury/web/executor.py:662, 1253, 1431`（`_wait_for_popup_event` 默认超时与两处调用）；`tests/web/test_web_executor.py` 新增 `test_out_of_scope_popup_guard_stays_zero_requests_under_repeated_clicks`、`test_open_app_works_repeatedly_after_close`；`tapjury/web/README.md:137-160, 181-192`。
- 本报告文件：`docs/reviews/T-020R4-confirm.md`（`role/tjreview` 本地提交，未 push）。
