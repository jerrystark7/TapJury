# T-032R5 复审报告（候选 `5f35f8f`，T-068 / T-032R5）

| 项 | 值 |
| --- | --- |
| 任务编号 | T-068 / T-032R5（TJReview 执行 worker） |
| 被审 SHA | `5f35f8fb81a0525949648258ee102dac0bdc998d`（`main`；`git rev-parse HEAD` 与 `git rev-parse main` 一致，`git merge --ff-only main` 输出 `Already up to date.`） |
| 上一次审查 | `docs/reviews/T-032R4-rereview.md`（候选 `d3d60a7`，**不通过**：阻断 B-01 + N-01..N-04） |
| 本轮新增提交 | `9a4ff94`（N-01 文档残留）、`fd4d8e3`/`376c8ae`（T-064 QA 记录，含 F-03 同源）、`d3d3be0`/`5f35f8f`（T-066 TJWeb 修复 B-01/F-03：活动帧停留 `MIN_ACTIVITY_DWELL_MS=500` 后 observation 快照接替）；`git diff --stat d3d60a7..5f35f8f` 共 11 文件 +1422/−285 |
| 审查工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`；开始与结束时 `git status --short` 为空） |
| 审查日期 | 2026-12-22 |
| 修改范围 | 仅新增本文件 `docs/reviews/T-032R5-rereview.md`；只读审查与 `/tmp` 临时探针，未改任何代码/测试/其他文档，未推送 |
| 结论 | **通过（可发布）** —— 阻断 **B-01/F-03 已关闭**：T-066 取消 T-062 永久压制语义，活动帧在命中/聚焦后先显示并停留 ≥500ms，随后同动作权威 observation 快照预加载接替；真实 Chrome + 真实样例 109 事件（回放与直播 SSE 突发两种模式 + N-02 s1/s4/s5 补充）实测 11 个目标全部通过（dwell 502.5–515.9ms、快照静置 2.2s 保持、无旧帧永久停留/无白屏/无重复涟漪，静态 seek 立即权威快照）。**N-01 已关闭、N-02 测试已补齐、N-04 已修复并有用例**；N-03 未改（非阻断理论边界）。全量 `926 passed, 5 skipped`（退出码 0）；新增 3 项非阻断文档/测试边界项 N-05..N-07（无密钥/脱敏问题，不影响发布门禁） |

## 1. 范围与方法

- 工作树/候选：`git status --short` 空；`HEAD` = `main` = `5f35f8fb81a0525949648258ee102dac0bdc998d`；`git merge --ff-only main` → `Already up to date.`。
- 差异范围（`git diff --stat d3d60a7..5f35f8f`）：`web/live/live.js`（+266/−69）、`tests/web/test_live_page.py`（+656/−157）、`tests/web/live_stub_server.py`（+31/−5）、`web/live/README.md`（+58/−21）、`docs/web/live-b1-b4.md`（+63/−23）、`docs/qa/T-064-final-r9-acceptance.md`（+252）、`docs/reviews/T-032R4-rereview.md`（+99）、`README.md`/`samples/replay-demo/README.md`/`docs/product/v2/website-redesign.md`/`docs/qa/T-061-r9-acceptance.md`（各 1–2 行）。`git diff --stat d3d60a7..5f35f8f -- tapjury/ web/site/ tests/report/ tests/core/` 为空；`samples/` 仅 `README.md` 改 1 行（109 事件、29 帧、23 证据、run.json/report.json 等工件未变）。T-058/59/60/63 代码与样例零改动。
- 代码审查（逐行）：`web/live/live.js` T-066 全部新增/改动（`MIN_ACTIVITY_DWELL_MS`、`activityShownAt`/`activityDwellTimer`/`activityDwellToken`、`isOpenFrameView`、`observationIsNewerThanFrame`、`pageKeyChangedForFrame`、`clearActivityDwell`、`scheduleAuthorityReveal`、`revealAuthorityObservation`、`observationStepAccepted`、`applyObservationMetadata`、`commitObservationDisplay`、`finishObservationPreload`、`queueObservationDisplay`、`presentObservation`、`applyObservation`、`finishInFlightAnimation`、`applyActionStatic`/`applyAction`、`applyFrame`、`resetDerived`、`seekReplay`/`stepReplayTo`），并复核 `renderWindow` 视图/时序属性与 `web/live/live.html`、`web/live/live.css`（本轮未改）。
- 测试：`tests/web/test_live_page.py`（新增/更新用例逐段阅读：静态约束、R2/R9/R10 更新、T-062 真实 runner 顺序、T-066 真实样例内容级、静态 seek、page-key 提前接替）、`tests/web/live_stub_server.py`（`sample_root` 真实样例文件服务）。
- 文档与样例：`README.md`、`samples/replay-demo/README.md`、`docs/product/v2/website-redesign.md`、`docs/qa/T-061-r9-acceptance.md`、`docs/qa/T-064-final-r9-acceptance.md`、`web/live/README.md`、`docs/web/live-b1-b4.md`、`docs/v2/cloud-plan.md`；`samples/replay-demo` 全量复扫。
- 测试（真实 Chrome 无头，未访问外网、未调用真实模型/凭据）：
  - 全量：`TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → **`926 passed, 5 skipped in 306.09s (0:05:06)`**（退出码 0）。`926 = 923 + 3`：T-064 仅新增 QA 文档未加测试，T-066 净增 3 条（`t062` 更名 1 条 + 新增 3 条 `t066_*`），与任务预估 `~928–930` 的差异来自基线（923 而非 925）。5 项 skip 与上轮一致（live 门控 4 + 真实 Jev 缺凭据 1；本轮未改门控/测试选择逻辑）。
  - 目标测试：`TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q tests/web/test_live_page.py -k 't066 or t062'` → **`4 passed, 41 deselected in 19.34s`**（`test_live_page.py` 共收集 45 项）。
  - 品牌基线：`shasum -a 256 -c docs/v2/brand-baseline.sha256` → 4/4 OK。
- 本地探针（`/tmp` 临时脚本，未入库）：
  1. **`/tmp/t068_probe.py`**（真实 Chrome 无头 1440×900；`tests/web/live_stub_server.py` 本地 stub，`sample_root=samples/replay-demo` 直接返回真实 1280×800 JPEG/PNG 文件并记录服务 URL→磁盘文件 SHA-256；加载 `samples/replay-demo/live/events.jsonl` 109 条事件）：
     - **回放模式**（`?replay=1`）：对 N-01 第 2 步、N-02 第 2 步、N-03 第 1 步、N-01 第 4 步保存，seek 到 action 前一项、播放、命中/聚焦后采样 40ms + MutationObserver 至快照出现并**暂停后静置 2.2s**；断言活动帧先可见、停留≈500ms、随后对应真实快照且之后所有样本保持该快照、帧/快照时序属性/last-hit/步骤文案/涟漪/焦点/无白屏。
     - **直播 SSE 突发模式**（无 `?replay=1`，`hold_open=True`）：先推入目标动作前的全部样例事件并等待前一步快照稳定，再按 T-058 真实顺序（action → 缓冲 frame → observation）连续突发目标动作片段的原样例事件；同样断言命中/聚焦后先活动帧停留再快照并静置 2.2s。
     - **静态 seek / 占位 / 无帧运行**：seek 到 observation 索引（N-01 第 2 步 `step-0002.png`）立即权威快照并保持 800ms；seek 到 frame 索引（N-01 第 2 步 `f-000004.jpg`）保持 900ms 不被计时器改切；N-03 关闭索引显示“应用已关闭”占位；初始帧（N-01 `f-000001`）、open_app 帧（N-03 `f-000005`）、done 帧（N-01 `f-000010`）静态保持；终点索引 108 三窗为 `step-0006/step-0006/step-0010.png`；R10 seek 序列 0/78/108/6/108 恒 3 按钮、高亮 ≤1、3 缩略条、无涟漪；合成无帧运行保持“步骤快照”徽标与 `step-0001.png`。
  2. **`/tmp/t068_probe_f03.py`**：补充 T-064 F-03 其余步骤 N-02 第 1 步（输入“周六去西湖”）、第 4 步（切《采购 茶叶》）、第 5 步（切《行程 周六去灵隐》）的回放内容级实测。
- 样例/脱敏复扫：`samples/replay-demo` 65 文件、1,387,933 bytes（较 T-061 的 1,388,048 少 115 bytes 为 N-01 README 单行更新）；`events.jsonl` 109 条 seq 1–109 连续、无 `thought`、类型 `frame 29 / observation 25 / status 25 / action 22 / case_started 3 / verdict 3 / run_started 1 / run_finished 1`；无 `browser/**`；13 个文本工件扫描主目录绝对路径/邮箱/`sk-`/Bearer 0 命中。

## 2. 逐项复核表

| 项 | 结论 | 文件:行号与证据 |
| --- | --- | --- |
| **B-01/F-03 修复：dwell 机制逐行审查**（`web/live/live.js` T-066） | **PASS（关闭）** | `:25-29` `MIN_ACTIVITY_DWELL_MS=500` 与 `window.__tjLiveTiming` 只读暴露；`:243-245` 每 case `activityShownAt`/`activityDwellTimer`/`activityDwellToken`；`:264-268` `resetDerived` 清计时器（replay 重启/seek/重载）；`:492-499` `clearPendingActivity` 同时 `clearActivityDwell`；`:517-532` `isOpenFrameView` + `observationIsNewerThanFrame`（仅 open 帧视图、open 且有截图、obs.step ≥ 帧 step、obs.seq ≥ 帧事件 seq 才视为权威；更老 observation 不回滚）；`:534-541` `clearActivityDwell`（token++ + clearTimeout）；`:546-552` `pageKeyChangedForFrame`（仅 open→open url/viewport 变化，closed↔open 豁免，N-04）；`:558-588` `scheduleAuthorityReveal`（`elapsed = performance.now() - activityShownAt`，`remaining = 500 - elapsed`；pageChanged→0 立即；先清旧计时器再设新计时器；回调校验 token、case 对象身份、`isOpenFrameView` 且 `view.seq`/`capturedMs` 未变）；`:590-599` `revealAuthorityObservation` 重新校验后经 `queueObservationDisplay` 预加载切换；`:601-616` `observationStepAccepted`/`applyObservationMetadata` 仅折入元数据；`:620-686` `commitObservationDisplay` 在 `immediate/overrideActivity` 未置位且 open 帧视图/权威 obs 且 `elapsed<500` 时只折元数据+排计时器，否则提交并 `clearActivityDwell`（`:638`）、pageKey 变化清理指针/动画/覆盖层（`:644-656`）、仅当 `obs.seq >= displaySeq` 才换 view（`:671-685`）；`:703-754` `finishObservationPreload` 处理动画/新 step（`:708-721`）、活动帧预加载中折元数据（`:723-732`）、预加载期间新帧接替仍守 dwell（`:733-745`）、错误/override 立即；`:759-801` `queueObservationDisplay` dwell 守卫（`:770-782`）、同 src 立即（`:783-792`）、预加载后切换并先清计时器（`:793-800`）；`:808-845` `presentObservation` 统一入口（`animate=false` 静态立即；closed 立即；活动帧加载中先折元数据；open→open 页面键变化 `overrideActivity` 立即；否则折元数据+排计时器）；`:934-986` `commitFrameDisplay` 每次显示真实帧刷新 `activityShownAt`、清旧计时器（`:972-973`），非静态模式排接替（`:984`）；`:1098-1164` `applyFrame` 静态不排计时器（`staticMode:true`），新帧清 dwell 并取消在途 observation 预加载（`:1135-1141`），预加载失败回退（`:1148-1161`）；`:1375-1423` `finishInFlightAnimation` 命中/聚焦反馈与单次涟漪先渲染（`:1400`），closed 观察立即占位（`:1411-1416`），有活动帧则先帧再停留（`:1417-1419`），无帧走 `presentObservation`（`:1420-1422`）；`:1425-1461`/`:1467-1548` 新 action 静态/动画路径清 dwell（`:1428`/`:1537`）；静态 seek 经 `presentObservation(!animate)` + `queueObservationDisplay` 立即提交且不启动计时器（`:812-816`/`:785-791`/`:627`）。**定时器/状态**：每 case 同时最多 1 个 dwell 计时器，所有状态转换（新帧/新动作/新 step/closed/override/seek/重置/取消动画）均清除；token + case 身份 + view seq/capturedMs 守卫杜绝陈旧回调；无泄漏、无错乱状态。**命名说明**：实现没有单独的 `pendingObsAfterFrame` 队列，语义等价地由 `c.obs` 折元数据 + `activityDwellTimer`/`activityDwellToken` 延迟触发 `queueObservationDisplay` 预加载完成（无白屏）。 |
| **B-01/F-03 真实样例探针（真实 Chrome，回放 + 直播 SSE 突发）** | **PASS（关闭）** | 见 §3 表：N-01 s2、N-02 s2、N-03 s1、N-01 s4 + T-064 其余 N-02 s1/s4/s5 共 11 次，dwell 502.5–515.9ms、最终活动帧可见 467.2–510.3ms（回放 N-01 s4 另见同动作 `f-000007→f-000008` 120ms 节流过渡）、快照静置 2.2s 后仍为正确快照（`step-0002/0004/0001` 等）、样本中首次快照之后 100% 保持正确快照（无旧活动帧永久停留/回退）、无白屏、无重复涟漪（fill 0、click 1）、步骤/动作文案一致；0 page error |
| **R9 时序仍成立** | **PASS** | 探针：fill 最终活动帧首见 ≥ 焦点可见 −25ms、快照 ≥ 帧；save/click 活动帧首见 ≥ 涟漪 −6ms、单次涟漪、快照 ≥ 帧；自动化 `test_live_t062_real_runner_order_activity_frames_dwell_then_snapshot`（`tests/web/test_live_page.py:2693-3008`）断言移动期保持旧画面/涟漪前 `step-0000`、`f-000003/f-000006/f-000007` 首见 ≥ 涟漪 −5ms、`step-0001/0002/0004/0006/0007` 首见 ≥ 对应帧 + dwell −100ms；`test_live_t066_real_sample_replay_fill_dwell_then_snapshot_content`（`:3125-3268`）同断言；新 step 在 dwell 期间到达丢弃过期 `step-0003.png`（`:2826-2852`、`:2912-2913`）通过 |
| **R2 活动帧可见（非 1ms）** | **PASS** | 探针每目标最终活动帧可见 467.2–510.3ms（与 dwell 500ms 匹配）；自动化 `test_live_t062` 40ms 采样断言 7 个显示帧（f1/f3/f5/f6/f7/f8/f9）每段 span ≥ dwell−200ms、帧序号 1..7 递增、`dwell_pairs` 6 对帧→快照间隔 400–3000ms；`test_live_r9_*` 同步更新后通过 |
| **R10 回放底栏去重** | **PASS** | 探针回放初始及 seek 0/78/108/6/108 后 `#user-switch .user-btn` 恒 3、`aria-pressed=true` ≤1、`#mobile-strip .thumb` 恒 3；自动化 `test_live_r10_replay_seek_keeps_single_user_button_per_window` 与静态 seek 用例（`:3345-3349`）通过 |
| **closed 占位 / 无帧运行 / 初始/open_app/done / 时序属性** | **PASS** | 探针静态 seek 索引 27 → N-03“应用已关闭”、`frame-fit` 隐藏；索引 8/35/79 分别显示初始 `f-000001`、open_app `f-000005`、done `f-000010` 并保持 850ms；无帧合成运行显示 `step-0001.png`、`#snapshot-badge`=“步骤快照”、无 `data-frame-ts`。自动化 `test_live_t062`：初始帧→`step-0000`、close 占位（`:2854-2861`）、open_app `f-000008`→`step-0006`（`:2863-2873`）、done `f-000009`→`step-0007`（`:2875-2887`）、时序属性 `data-frame-ts/interval/display-latency/index/path` 与 `data-last-hit-ts`（`:2930-2998`）、轨迹 9 条活动帧（`:3000-3007`）；既有 B1/B4/无帧用例全绿 |
| **测试覆盖（内容可区分 + dwell↔快照 + 漏检边界）** | **PASS（N-02 关闭）** | `test_live_t066_real_sample_replay_fill_dwell_then_snapshot_content`（`:3125-3268`）用 `sample_root` 提供真实样例文件：断言请求 URL 的 SHA-256 等于磁盘 `live/frames/N-0x/f-00000N.jpg` 与 `evidence/N-0x/step-000N.png`、两者哈希不同、渲染 `<img>` 的画布像素签名 hash 等于真实快照文件（非占位图）、快照 1280×800 且最终画面稳定、dwell ≥ dwell_ms−100、无白屏、fill 无涟漪/click 单次涟漪、侧栏文案 `第 N 步` 与动作文案一致；`test_live_t066_replay_seek_static_authority_snapshot_and_no_retrigger`（`:3272-3350`）验证静态 seek 立即权威快照/帧且 800ms 不被计时器改切、无涟漪、R10；`test_live_t062_real_runner_order_activity_frames_dwell_then_snapshot`（`:2693-3008`）验证真实 runner 顺序、fill focus、click 涟漪、dwell→快照、新 step 丢弃 `step-0003`、close/open_app/done、轨迹；`test_live_t066_page_key_change_reveals_authority_snapshot_early`（`:3354-3402`）验证 N-04；静态约束断言常量/接口且旧 `observationKeepsActivityFrame` 已移除（`:211-218`）。**残余边界**：内容级真实样例自动化用例仅在回放模式（直播顺序由合成占位图用例覆盖；本轮探针已用真实样例在直播 SSE 突发下验证同一路径）；该用例快照后静置 250ms 即暂停（2.2s 静置由 `test_live_t062` 跨步保持与本轮探针覆盖）。见 N-07（非阻断） |
| **文档 N-01（残留清理）** | **PASS（关闭）** | `README.md:40` 新样例 `r-20261222T123852Z-b13f`；`samples/replay-demo/README.md:32` 联动段改为“已由 T-063 完成”并说明 E09 第 7 步 +15s / E10 第 9 步 +17s；`docs/product/v2/website-redesign.md:102` 关键帧表改为“保存后 · E09 · 第 7 步 · +15 秒 / 重开后 · E10 · 第 9 步 · +17 秒”；`docs/qa/T-061-r9-acceptance.md:6` 新增后续状态注记（F-02 由 T-063 关闭、F-01 由 T-062/T-066 完善）；`web/site/**` 旧 `E11/+11/+13`/旧 run_id 仍清零（grep 0 命中）；旧 run_id 仅存于历史 QA/复审文档与负向断言 |
| **N-02（测试补齐）** | **PASS（关闭）** | 见“测试覆盖”行：真实样例内容级、真实 runner 顺序、静态 seek、page-key 4 类新用例均真实断言新文字/结果画面与 dwell→快照时序；旧的“observation 不覆盖活动帧”断言已替换为更强的新语义断言（删除行均为旧语义耦合，未弱化） |
| **N-03（runner 缓冲竞态）** | **维持非阻断（未改）** | `tapjury/core/runner.py` 本轮未改（`git diff d3d60a7..5f35f8f -- tapjury/` 为空）；仍为理论边界（当前同步 Playwright 回调只在同线程 act 内派发，不可达） |
| **N-04（pageKey 变化）** | **PASS（关闭）** | `web/live/live.js:546-552` `pageKeyChangedForFrame` 仅对 open→open 的 `obsPageKey`（url/viewport/截图存在性）变化提前接替；`scheduleAuthorityReveal`/`presentObservation`/`revealAuthorityObservation` 走 `overrideActivity` 立即预加载切换；新用例 `test_live_t066_page_key_change_reveals_authority_snapshot_early` 断言切换耗时 < dwell（`:3399-3400`）通过 |
| **差异/回归/安全/性能** | **PASS** | 仅 `web/live/live.js` + 测试 + 文档变动；T-058/59/60/63、`tapjury/**`、`web/site/**`、`tests/report/**`、样例工件未变。XSS：`web/live/live.js` 新代码全部 `textContent`/`dataset`/`setAttribute`/`createElement`，既有模板 `innerHTML` 未变，无新增动态 HTML/`eval`；`tests/web/live_stub_server.py:230-244` `sample_root` 仅测试用且校验 `resolve()` 位于 root 下（无穿越）。性能：每 case 最多 1 个 dwell 计时器且清除/替换无累积；每动作额外 1 次 observation 快照预加载（即 T-062 被压制的既有能力） |
| **测试与工作树** | **PASS** | 全量 `926 passed, 5 skipped in 306.09s`（退出码 0）；目标 4 passed；品牌 4/4 OK；开始工作树干净；本报告仅新增于 `role/tjreview` 本地提交，未推送 |
| **发布门禁：密钥/脱敏/部署** | **PASS（N-05 为非阻断文档卫生项）** | 见 §4、§5 |

## 3. 真实样例探针结果（真实 Chrome 1440×900 + `samples/replay-demo` 109 事件）

采样方式：`page.evaluate(SAMPLER_JS)` 注入 40ms 定时 + `MutationObserver`（img src/step、frame-fit hidden、focus-box hidden、`.ripples` 子节点、侧栏文案）；页面 pause 后静置 2.2s 再停止。`dwell_ms=500`（`window.__tjLiveTiming.MIN_ACTIVITY_DWELL_MS`）。全部样本无空 `src`/白屏（`fitHidden` 仅 closed 占位合法），全部 0 page error。

| 模式 | 目标 | 停留 dwell（最终帧→快照） | 最终帧可见 span | 显示的活动帧 | 接替快照（并保持至结束） | 快照后静置 | 涟漪 | 结果 |
| --- | --- | ---: | ---: | --- | --- | ---: | --- | --- |
| 回放 | N-01 第 2 步（标题：出门清单） | 505.7 ms | 504.0 ms | f-000004 | `evidence/N-01/step-0002.png` | 2290.4 ms | 无（focus 可见） | PASS |
| 回放 | N-02 第 2 步（正文：周六去灵隐） | 508.7 ms | 504.5 ms | f-000003 | `evidence/N-02/step-0002.png` | 2398.3 ms | 无（focus 可见） | PASS |
| 回放 | N-03 第 1 步（正文：周六在北门集合） | 507.2 ms | 504.0 ms | f-000002 | `evidence/N-03/step-0001.png` | 2316.5 ms | 无（focus 可见） | PASS |
| 回放 | N-01 第 4 步（点击保存） | 505.9 ms | 472.0 ms | f-000007→f-000008 | `evidence/N-01/step-0004.png` | 2328.1 ms | 1 次（step 4） | PASS |
| 直播 SSE 突发 | N-01 第 2 步 | 515.9 ms | 510.3 ms | f-000004 | `evidence/N-01/step-0002.png` | 2195.9 ms | 无（focus 可见） | PASS |
| 直播 SSE 突发 | N-02 第 2 步 | 504.1 ms | 486.4 ms | f-000003 | `evidence/N-02/step-0002.png` | 2230.3 ms | 无（focus 可见） | PASS |
| 直播 SSE 突发 | N-03 第 1 步 | 511.6 ms | 467.2 ms | f-000002 | `evidence/N-03/step-0001.png` | 2205.0 ms | 无（focus 可见） | PASS |
| 直播 SSE 突发 | N-01 第 4 步（点击保存） | 511.6 ms | 486.5 ms | f-000008 | `evidence/N-01/step-0004.png` | 2221.3 ms | 1 次（step 4） | PASS |
| 回放（T-064 其余 F-03 步） | N-02 第 1 步（正文：周六去西湖） | 502.6 ms | 491.8 ms | f-000002 | `evidence/N-02/step-0001.png` | 2310.8 ms | 无（focus 可见） | PASS |
| 回放（T-064 其余 F-03 步） | N-02 第 4 步（切《采购 茶叶》） | 507.1 ms | 492.1 ms | f-000006 | `evidence/N-02/step-0004.png` | 2458.8 ms | 1 次（step 4） | PASS |
| 回放（T-064 其余 F-03 步） | N-02 第 5 步（切《行程 周六去灵隐》） | 502.5 ms | 469.5 ms | f-000007 | `evidence/N-02/step-0005.png` | 2328.8 ms | 1 次（step 5） | PASS |

- 每个目标断言还包括：显示的帧名 ⊆ 该动作期间真实帧且包含最终帧；快照首次出现后全部样本（40ms 采样 + 变更回调）均保持该快照；最终样本 `complete=true, naturalWidth=1280, naturalHeight=800`、`data-frame-step`/`win-step` 为该步；最终帧行 `data-frame-ts` 等于该帧事件 `data.ts_ms`、`data-frame-path` 指向真实样例路径、`data-frame-interval-ms` 非空、`data-frame-display-latency-ms >= 0`；保存步骤 `data-last-hit-ts` 等于动作事件 `ts_ms`（`1797943142332`）；活动帧停留期间侧栏显示本动作文案且步号为该步。
- 回放 N-01 第 4 步 `f-000007→f-000008`：回放按事件时间以最小 120ms 节流逐条应用，同动作较早帧 `f-000007` 短暂可见后收敛到 `f-000008`（T-032R4 已记为回放节流既有现象），随后 505.9ms 切 `step-0004.png` 并保持；直播突发只显示最新 `f-000008`。
- **静态 seek 探针**：seek 到 N-01 第 2 步 observation 索引 32 → 立即 `evidence/N-01/step-0002.png`（加载 1280×800）并保持 800ms；seek 到 frame 索引 31 → `live/frames/N-01/f-000004.jpg`（`data-frame-step=2`）保持 900ms 未被 dwell 计时器改切；seek 到 N-03 关闭索引 27 → `frame-fit` 隐藏、“应用已关闭”保持；seek 到索引 8/35/79 → 初始 `f-000001`、open_app `f-000005`、done `f-000010` 各保持 850ms；seek 0/78/108/6/108 → R10 恒 3/≤1/3，终点三窗 `evidence/N-01/step-0006.png`、`evidence/N-02/step-0006.png`、`evidence/N-03/step-0010.png` 均加载；全程 0 `.ripple`。
- **无帧运行探针**：合成 5 事件（无 `frame`）→ `evidence/A-01/step-0001.png`、`#snapshot-badge`=“步骤快照”、window 无 `data-frame-ts`、0 page error。

## 4. 安全、密钥与部署门禁

- **密钥/仓库卫生：通过（含 N-05 非阻断）**。跟踪文件 266 个（本报告提交前）；无 `.env/.pem/.key`/证书/浏览器 profile/`.tapjury/**`；`sk-*`/`Bearer` 命中均为测试合成值或脱敏测试夹具（`sk-test-fake-*`、`sk-tjcore-synthetic-*`、`sk-SECRET*`、`Bearer abcdef123456` 等）；无私钥块/AWS/GitHub token；`/Users/*` 除测试夹具 `alice/bob/someone` 外，本轮新增命中仅 `docs/qa/T-064-final-r9-acceptance.md:44` 的本机工作树路径（见 N-05，无凭据）。本报告未复述任何已移除敏感字面量。
- **新样例脱敏：通过**。`samples/replay-demo` 65 文件 1,387,933 bytes；109 事件 seq 1–109 连续、无 `thought`、无 `browser/**`；13 个文本工件扫描主目录绝对路径/邮箱/密钥前缀/认证头 0 命中；工件本身未变（仅 README 1 行联动说明）。
- **T-064/T-066 新文档与测试扫描：通过**。`docs/qa/T-064-final-r9-acceptance.md`、`web/live/README.md`、`docs/web/live-b1-b4.md`、`tests/web/test_live_page.py`、`tests/web/live_stub_server.py` 与 `web/live/live.js` 新代码：无真实密钥/令牌/邮箱/绝对路径（仅 N-05 一处本机路径）；`live_stub_server.py` 为测试夹具，`sample_root` 路径校验无穿越；生产服务端/执行器/会话隔离代码未变（`tapjury/**` 零改动），沿用上轮结论：公网子进程凭据隔离、secrets 0700/0600、run 结束清理、工件脱敏、Cookie 签名/跨会话 404、回放只读、`/api/health` 不泄露路径、静态白名单。
- **部署检查项仍成立（上线时强制执行，`docs/v2/cloud-plan.md` 本轮未改）**：按 `docs/v2/cloud-plan.md:28` nginx 必须覆盖 `Host`/`X-Forwarded-Proto https`/`X-Forwarded-Host`/`X-Real-IP $remote_addr`/`X-Forwarded-For $proxy_add_x_forwarded_for`；仅开放 443 TLS（可信证书）；TapJury 仅 `--public --host 127.0.0.1 --port <私有端口>` 回环监听，不暴露 8790、不直连私有端口；`/api/runs/<id>/events` 关闭 `proxy_buffering`、放宽读超时；限制请求体/连接数；`TAPJURY_SESSION_SECRET` 随机 64hex 存 0600 环境文件，不注入开发者模型/SSH 凭据；保留上一 release 与 nginx 配置备份并按 cloud-plan 回滚；上线后外部复验伪造/轮换限流头、私网/回环/元数据目标拒绝、跨会话隔离与回放只读。

## 5. 新发现问题（均非阻断）

| 编号 | 严重级别 | 类型/位置 | 现象与影响 | 建议 |
| --- | --- | --- | --- | --- |
| **N-05** | Minor（非阻断，文档卫生） | `docs/qa/T-064-final-r9-acceptance.md:44` | 新增 T-064 QA 文档写入本机绝对路径 `cd /Users/jerrystark/orca/workspaces/TapJury/tjqa && ...`（仓库跟踪的非测试文件中唯一 `/Users/` 命中）；不含凭据/密钥，非脱敏样例问题，但暴露本机工作树路径且与同文档 §1 的 `~/orca/workspaces/TapJury/tjqa` 写法不一致 | 发布前顺手改为 `~/orca/workspaces/TapJury/tjqa`（或 `<worktree>`）；不影响发布门禁 |
| **N-06** | Nit（非阻断，文档准确性） | `docs/web/live-b1-b4.md:144`、`web/live/README.md:110`、`docs/qa/T-064-final-r9-acceptance.md` | (a) `live-b1-b4.md:144` 仍写 `test_live_page.py -q → 42 passed`，T-066 净增 3 条后该文件收集 45 项（全量 926）；(b) `web/live/README.md:110` 错别字“呆留计时器”应为“停留计时器”；(c) T-064 历史 QA 记录（对象 `d3d60a7`）无类似 T-061 的“F-03 已由 T-066 关闭”后续状态注记 | 发布前顺手修正数字/错别字，并可在 T-064 文档加一行 F-03 后续状态注记 |
| **N-07** | Nit（非阻断，测试覆盖边界） | `tests/web/test_live_page.py:2693-3008,3125-3268` | 自动化内容级真实样例用例只在回放模式；直播 SSE 突发顺序由合成占位图用例覆盖（同一 `presentObservation`/dwell 路径，本轮真实样例直播突发探针已通过）；内容级用例在快照出现后 250ms 暂停，长静置保持由 `test_live_t062` 跨步断言与本轮 2.2s 探针覆盖 | 可选：将真实样例内容断言扩到一次直播 SSE 突发用例，并把内容级用例静置窗口延长到 ≥1s；不阻断 |

补充边界（非缺陷）：`applyObservation`/`presentObservation` 对同一步骤只按 `step >=` 接受；若人为构造“同一步骤两条 observation 且更旧 seq 后到”的乱序投递，可能覆盖 `c.obs` 并取消 dwell 计时器（视图因 `obs.seq < displaySeq` 不回退）。真实 runner 每步仅一条 observation、SSE/回放按 seq 有序（样例 25 obs/22 action 无同一步重复），不触发。

## 6. 结论、未验证项与证据索引

**最终结论：通过（可发布）。**

- **阻断关闭**：B-01/F-03（T-062 活动帧永久压制导致输入/保存/切换结果画面滞后）已由 T-066 修复关闭：命中/聚焦后先显示真实活动帧并停留 ≥500ms（实测 dwell 502.5–515.9ms、活动帧可见 467.2–510.3ms），随后同动作权威 observation 快照预加载接替并保持（2.2s 静置实测正确），静态 seek 立即权威快照、新 step 丢弃过期暂存、closed 立即占位、无帧运行保持步骤快照；R9/R2/R10/时序属性全部保持。真实样例 4 个指定目标（回放 + 直播 SSE 突发）与 T-064 F-03 其余 3 步均实测通过。
- **非阻断项状态**：N-01 关闭；N-02 关闭（测试补齐，内容级真实样例 + dwell/快照时序断言）；N-03 维持未改的理论边界；N-04 关闭（pageKey 变化提前接替 + 用例）；本轮新增 N-05（T-064 文档本机绝对路径，Minor）、N-06（文档数字/错别字/状态注记，Nit）、N-07（自动化内容级直播突发/长静置边界，Nit），均不影响运行/安全/脱敏/发布门禁。
- **测试与工作树**：全量 `926 passed, 5 skipped in 306.09s`（退出码 0）；目标 `4 passed, 41 deselected in 19.34s`；品牌 4/4 OK；开始/结束工作树干净；本报告仅新增于 `role/tjreview` 本地提交，未推送。
- **未验证项与边界**：(1) 未访问外网、未调用真实 DeepSeek/Jev/TypeSafe、未使用真实凭据、未连接云主机或 GitHub；未在真实 nginx/HTTPS/云主机执行部署验证，部署时仍需按 `docs/v2/cloud-plan.md:28` 实际配置并外部复验反代头、443/私有端口/回滚。(2) 探针使用真实 Chrome 与真实固定样例工件、经本地 stub 提供 SSE/图片（真实样例文件直接服务），未重新执行一次真实 DeepSeek 三用户运行；直播突发探针按 T-058 真实事件顺序推送样例 action/frames/observation。(3) 真实 Jev 调用与三宿主真实会话仍无凭据未实测（5 项 skip 理由与上轮一致）；本轮未构造异步帧回调（N-03）或同一步骤乱序 observation 的异常投递时序。(4) 内容级自动化断言通过真实样例文件 SHA-256 与画布像素签名验证“结果画面=已知新文字快照”，未做 OCR 文本识别；样例工件内容沿用 T-061/T-064 与上轮逐帧核对结论。

**证据索引**

- 工作树/候选：`git status --short` 空；`git rev-parse HEAD` = `git rev-parse main` = `5f35f8fb81a0525949648258ee102dac0bdc998d`；`git merge --ff-only main` → `Already up to date.`；`git diff --stat d3d60a7..5f35f8f` 11 文件 +1422/−285。
- 测试：全量 `926 passed, 5 skipped in 306.09s (0:05:06)`（`/tmp/t068_full_pytest.log`，`EXIT=0`）；目标 `tests/web/test_live_page.py -k 't066 or t062'` → `4 passed, 41 deselected in 19.34s`；`shasum -a 256 -c docs/v2/brand-baseline.sha256` → 4/4 OK。
- 探针输出（/tmp 临时脚本，未入库）：`/tmp/t068_probe.py` → 10 项 PASS（4 回放 + 4 直播突发 + 静态 seek + 无帧运行），dwell/span/hold/ripples 见 §3；`/tmp/t068_probe_f03.py` → N-02 s1/s4/s5 3 项 PASS（dwell 502.6/507.1/502.5ms，快照 `step-0001/0004/0005.png`，静置 2310.8/2458.8/2328.8ms）。
- 源码：`web/live/live.js:25-29,243-245,252-300,492-499,517-532,534-541,546-552,558-588,590-599,601-616,620-686,703-754,759-801,808-845,847-876,934-986,991-1040,1042-1072,1098-1164,1375-1423,1425-1461,1467-1548,1885-2067,3078-3086,3138-3166`。
- 测试与夹具：`tests/web/test_live_page.py:211-218,2012-2040,2106-2112,2364-2397,2443-2472,2487-2513,2573-2595,2662-2689,2693-3008,3011-3402`；`tests/web/live_stub_server.py:110-113,193-203,230-244`。
- 文档：`README.md:40`；`samples/replay-demo/README.md:3,32`；`docs/product/v2/website-redesign.md:102`；`docs/qa/T-061-r9-acceptance.md:6`；`docs/qa/T-064-final-r9-acceptance.md:44`；`web/live/README.md:110`；`docs/web/live-b1-b4.md:144`；`docs/v2/cloud-plan.md:18-37`；`docs/reviews/T-032R4-rereview.md`。
- 样例统计：`samples/replay-demo` 65 文件 1,387,933 bytes；`live/events.jsonl` 109 条 seq 1–109 连续、无 `thought`；文本工件脱敏扫描 0 命中；无 `browser/**`。
- 本报告文件：`docs/reviews/T-032R5-rereview.md`（`role/tjreview` 本地提交，未推送）。
