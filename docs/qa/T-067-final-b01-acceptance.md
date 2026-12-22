# T-067（TJQA 执行 worker）：最终候选 `5f35f8f` B-01/F-03 内容级复验 + 新三窗原速实录（供 T-030R3）+ 全量回归

## 0. 文档性质、结论与边界

- 本文件是 TJQA 执行 worker T-067 的最终候选验收记录，对象为候选 **`5f35f8fb81a0525949648258ee102dac0bdc998d`**（`main`；分支 `role/tjqa`）。覆盖：A. 全量 pytest；B. 真实三用户 notes-app buggy 运行 **T-067-WB**（真实 Chrome 无头 1440×900 原速录屏 + 40 ms DOM 采样 + 全帧 OCR）上的 **T-066 B-01/F-03 内容级复验**、R9/R2/R10 与 R1/R6/R7 非回归；C. 最终候选真实 `tapjury serve` 下的官网三视口、样例回放 R9、报告页；D. 样例脱敏审计与关键回归（重判夹具、`--public`、CGNAT）；E. 视觉材料与观察项清单。
- **结论：通过（B-01/F-03 内容级修复已验证；无阻断缺陷；2 项非阻断观察/行为说明见 §12）**。
  - T-066 取消永久压制后，全部 **17/17** 个含 moves 的 fill/click 动作均在命中/聚焦后先显示最新活动帧（DOM 停留 **469–505 ms**，p50 503 ms；40 ms 采样每动作 12–13 个，480–520 ms，无 1 ms 闪现），随后由同动作权威 `observation` 快照预加载接替（**16/17** 在主画面显示，切换发生在反馈后 **+515–526 ms**，p50 521.5 ms；16/16 的 `img src` 与对应 `evidence/<case>/step-XXXX.png` 完全一致，并驻留至下一动作开始 314–2703 ms）。第 17 例 N-03 第 2 步（保存）因紧邻 `close_app` 在 494 ms 由 closed 立即占位接替，本步快照未在主画面显示：活动帧已正确显示“北门+已保存”，快照文件内容经 OCR 确认一致（见 §12 O-02；`closed 立即占位` 为 T-066 保留规则）。
  - 内容抽样（OCR + 真实帧/截图人工核对）：**17/17** 个 observation 快照文件均为动作后的正确结果（N-01 第 2 步“出门清单”、第 4 步“已保存”、N-02 第 3 步“周六去灵隐”、N-03 第 1 步“周六在北门集合”、第 7 步“已保存”等全部命中）；活动帧内容 **13/17** 与动作结果一致（其中 N-01 s5 仅“已保存”状态标记差异、N-02 s5 因 OCR 乱码人工核对为“采购/茶叶”），**4/17**（N-02 s3/s6、N-03 s1/s6）活动帧仍为操作前/上一步内容，但均在约 500 ms 后由正确快照纠正；**无白屏（blank=0）、无 1 ms 闪现、无旧快照叠新画面、显示步骤单调不回退**。T-064 的 F-03（结果主画面内容滞后且永不被快照纠正）已修复。
  - 其余项全部通过：全量 pytest `926 passed, 5 skipped`（EXIT=0）；R9 事件顺序 17/17、DOM 时序 17/17（1 条 -1 ms 回调边界记录经原始事件核实为完成时刻，非移动中提前；见 §6.2）；R2 活动帧 19/31 帧被显示、属性/轨迹/徽标齐全、无回退；R10 回放底栏去重 + 回放 R9 四目标内容级（先活动帧 506–528 ms 后正确快照，2.2 s 静置仍显示新文字，静态 seek 立即权威快照）；官网/证据 E09/E10/flow 审计/报告页 36/36 检查通过；样例脱敏 0 命中；重判 BLOCKED/退出码 2、`--public` health public=true、CGNAT 400 `target_not_allowed` 全部通过。
- 真实 Chrome 159.0.8154.113（`channel="chrome"`、无头、`TAPJURY_HEADLESS=1`，1440×900 原速录屏）与真实 DeepSeek 模型 `deepseek-chat`（凭据仅由进程环境注入，**未打印、未写入任何文件/日志/截图**；`.tapjury/t067/**` 与本文件对已注入环境令牌字面量扫描命中 0）。真实 Jev 调用与三宿主真实会话仍如实标为 **BLOCKED**（本机无凭据/宿主，沿 T-061/T-064 结论）；iOS/Safari/Windows 未测。
- 写入范围：仅新增本文件；脚本、日志、截图、录屏、运行产物均在 `.tapjury/t067/**`（gitignored，不提交）。未修改任何生产/web/样例/测试/配置；发现的问题只记录，不自行修复；仅本地提交 `role/tjqa`，不推送。
- **真实运行说明**：本轮执行 1 次真实三用户 T-067-WB 运行 **`r-20261222T135912Z-2e33`**（退出码 1 = N-03 FAIL，符合 buggy 基线；31.31 s）；本文件全部 T-067-WB 数据、帧/快照、录屏与视觉材料均来自该运行。真实 DeepSeek 本轮规划与 T-064 略有差异（N-02 为 7 步：输入“周六去西湖”→保存→输入“周六去灵隐”→保存→切《采购》→切《行程》→完成；T-064 为 N-02 6 步），已在 §5/§7 按本轮真实动作逐步核对；固定样例 `r-20261222T123852Z-b13f` 的回放 R9 抽检仍覆盖 N-02 第 2 步“周六去灵隐”等四目标（§8）。

## 1. 候选、环境与运行约定

| 项 | 实测值 |
| --- | --- |
| 候选 SHA | `5f35f8fb81a0525949648258ee102dac0bdc998d`（开始前 `git status` 干净；`git rev-parse HEAD` 一致；`git merge --ff-only main` → `Already up to date.`） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不推送） |
| 执行日期 | 2026-12-22（本地 21:53–22:15 UTC+8） |
| 运行时 | Python 3.12（`~/.local/bin/uv`）；Playwright 真实 Chrome 159.0.8154.113 无头；`TAPJURY_HEADLESS=1` |
| 真实模型 | DeepSeek `deepseek-chat`（`run.json.model_mode = "deepseek"`、`report.json.runtime = {"executor":"local-chrome","model_mode":"deepseek"}`；实况页“实际模式：本地隔离 Chrome · DeepSeek”） |
| T-067-WB 运行（规范） | `run_id = r-20261222T135912Z-2e33`；退出码 **1**（N-03 FAIL，符合 buggy 基线）；耗时 31.31 s、首链接 0.35 s；N-01 PASS / N-02 PASS / N-03 FAIL；`counts` 3/3/3/2/1/0/0；1 项 P0 `I-01`“笔记保存提示‘已保存’但重开后内容回退为旧值”（证据 E08/E09/E10）；`ux_findings` 空 |
| 录屏（T-067-WB） | `.tapjury/t067/visual/wb-live/wb-live-1440.webm`：1440×900，VP9，25 fps，容器 **36.96 s**（页面创建至关闭墙钟 37.71 s，4,573,762 bytes），原速、未剪辑未加速；页面 1.70–19.18 s 三窗同屏连续 **17.48 s**（其中三窗均有画面 16.72 s；活动帧自 3.26 s 徽标转“活动画面”）；含聚焦（19.18 s）/缩放（19.66 s）/总览（20.14 s）/终局（31.06 s 已结束）/轨迹（32.86–33.58 s）/结束态聚焦（33.78–34.26 s） |
| 服务端口（仅回环） | notes-app buggy 8765；`tapjury serve` 8790；`--public --port 0` 临时端口 63258；结束核对 8765/8790 无监听、临时端口关闭，无残留服务进程 |
| 产物 | `.tapjury/t067/{scripts,logs,screens,runs,tmp,visual,fixtures}`；本文件 |

## 2. 逐项结论表

| 编号 / 项 | 结论 | 证据与数值 |
| --- | --- | --- |
| **1. 全量 pytest** | **PASS** | `TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → **`926 passed, 5 skipped in 305.87s (0:05:05)`**，`EXIT=0`；无失败、无需抖动复测（`.tapjury/t067/logs/pytest-final.log`）。注：收集总数 931，低于任务预估区间约 2–4 项（候选实际新增用例数），全绿无失败 |
| **2. B-01/F-03 内容级复验** | **PASS（F-03 已修复）** | 17/17 含 moves 动作为“活动帧先显示（469–505 ms）→ observation 快照接替（+515–526 ms）/ 1 例 closed 立即占位”；16/16 已显示快照与对应 observation `evidence/<case>/step-XXXX.png` 一致并驻留 314–2703 ms；17/17 快照内容 OCR/人工核对为动作结果（含 N-01 标题“出门清单”、正文“带钥匙、雨伞和水杯”、保存“已保存”、列表新笔记；N-02 “周六去灵隐”、切换笔记；N-03 “周六在北门集合”、“已保存”）；4/17 活动帧仍滞后但 502–505 ms 后被正确快照纠正；blank=0、最小停留 469 ms（无 1 ms 闪现）、无旧快照叠新画面。见 §7 |
| **2. R9 实况时序** | **PASS** | 17/17 含 moves 动作移动期间保持操作前画面/文字/无提前涟漪或聚焦；11 次 click 各 1 涟漪节点 + 1 animationstart，6 次 fill 各 1 次聚焦；活动帧切换在反馈后 **+12–46 ms**（p50 18）、下一帧 rAF 可见 **+14–50 ms**（p50 33）；事件顺序 `action.seq < frames.seq < observation.seq` **17/17**，31 个 frame 全在 action→observation 窗口，frame `data.ts_ms` 为采集时刻（event−data 23–397 ms，负值 0）；新 step 丢弃过期暂存（显示活动帧均为本动作窗口最后一帧 17/17；显示步骤单调 0 违例）。见 §6 |
| **2. R2 活动帧可见性/属性/轨迹** | **PASS** | 31 个真实 frame（1280×800，664,488 bytes）中 **19 帧在实况 `img` 显示**，每次显示 469–507 ms（p50 503 ms；12 帧为同动作较早突发帧被较新帧取代/关闭帧，从未显示）；40 ms 非关闭采样活动帧 **239/2110 = 11.33%**、步骤快照 1871 = 88.67%（快照驻留至下一动作所致；每动作活动帧采样均 480–520 ms，与 dwell 一致）；`data-frame-ts/interval/display-latency/index/path` 各写 19 次、值与事件一致（延迟属性 66–652 ms，观察器 +1–3 ms；间隔属性 19/19 一致）；轨迹 N-01 9 条活动帧 = 9 个事件、9 个帧链接；徽标“步骤快照”(1.663 s)→“活动画面”(3.262 s) 0 回退；白屏 0。见 §5 |
| **2. R10 回放底栏 + 回放 R9** | **PASS** | 新样例 `/live/r-20261222T123852Z-b13f?replay=1`：1440 多次 seek（007→079→116→007→116→结束）、重播播放/暂停/终点、390 视口 007/079/116/结束，每步 `#user-switch .user-btn`=**3**（N-01/N-02/N-03，U1/U2/U3）、`aria-pressed=true`=**1**、`#mobile-strip .thumb`=**3**（高亮 1）；回放 R9 四目标（N-01 s2、N-02 s2、N-03 s1、N-01 s4）：移动期间 0 提前、焦点/涟漪各 1、活动帧 +5–21 ms → 停留 **506–528 ms** → 正确快照 +511–544 ms，2.2 s 静置同一快照且 OCR 命中新文字（出门清单 / 周六去灵隐+未保存 / 周六在北门集合+未保存 / 已保存），静态 seek 到 observation 事件后 120 ms 立即显示权威快照（`img src`=对应 `step-XXXX.png`、`data-frame-step`=期望步、1280 已加载）；0 console/page error。见 §8 |
| **3. 官网与样例（真实 serve）** | **PASS** | 1440/1280/390：`demoState=sample`、样例时长 16,538 ms、徽标“活动画面”、三窗指向 `/runs/r-20261222T123852Z-b13f/...`；链接 `#sample-live-link`/`#sample-full-replay-link` → `/live/r-20261222T123852Z-b13f?replay=1`、报告/复测链接指向新 run；证据段 `done`，图注 `保存后 · E09 · 第 7 步 · +15 秒`（北门/已保存，`step-0007`）与 `重开后 · E10 · 第 9 步 · +17 秒`（东门，`step-0009`），3 图 `complete/naturalWidth=1280`；390 无横向溢出；1× 样例回放短录屏 + DOM 审计 3/3（N-01 标题/保存、N-03 保存：移动期间旧步骤/旧图、命中/聚焦后切新步骤/新图）；报告页 1440/1280/390：`本地隔离 Chrome · DeepSeek`、`PASS 2 FAIL 1 BLOCKED 0 NOT_RUN 0`、N-03 FAIL / I-01 P0 / E01–E10 / 第 7/8/9 步 / 北门→东门、旧引用 0、0 错误；36/36 检查通过。见 §9 |
| **3. 样例脱敏审计** | **PASS** | `samples/replay-demo`：65 文件 / 1,387,933 bytes；23 证据 PNG、29 活动帧 JPEG（1280×800）、6 会话文件；15 个含 moves 动作、181 采样；`action→frames→observation` 15/15；13 个文本工件扫描主目录路径/邮箱/`sk-`/Bearer 命中 **0**；环境令牌字面量命中 0；`web/**` 旧 `r-20261222T112158Z-97db`/E11/+11/+13/`step-0012` 全 0，`tests/**` 旧引用仅负向断言；`all_ok=true`（`.tapjury/t067/logs/sample-audit.json`） |
| **4. 关键回归：重判** | **PASS** | `t067-rejudge`（notes-app `--mode good` + 真实 DeepSeek/Chrome）：退出码 **2**、9.88 s；R-01 **BLOCKED**，`missing` 含 `impossible_probe`，`issue=null`，`counts.blocked=1`，`issues=[]`、`ux_findings=[]`，`model_mode=deepseek`，事件 28 条 `seq` 连续；8765 已关闭（`.tapjury/t067/logs/rejudge.json`） |
| **4. 关键回归：`--public` / CGNAT** | **PASS** | `tapjury serve --public --port 0`（剥离模型凭据、合成会话密钥）：0.08 s 启动（端口 63258），`GET /api/health` → 200 `{"ok":true,"version":"0.1.0","runs_dir":null,"allow_remote":false,"public":true}`；`POST /api/analyze` 目标 `http://100.64.0.1/` 与 `http://[::ffff:100.64.0.1]/` 均 **400 `target_not_allowed`**；SIGINT 退出码 0、端口关闭（`.tapjury/t067/logs/public-probe.json`） |
| **2. R1/R6/R7 非回归** | **PASS** | R1：11 次点击命中各 1 节点/1 动画、0 重复/重启、窗口重挂 3 加/0 删；R6：聚焦/缩放/结束态右栏短名“阿迅/小岚”完整（`shortFits=true`、`hasEllipsis=false`、角色在下一行）；R7：终局 N-01“第 6 步 操作结束 ✓ PASS”、N-02“第 7 步 操作结束 ✓ PASS”、N-03“第 11 步 操作已停 ✗ FAIL”，无“受阻”，顶栏“活跃 0 · 排队 0 · 已验证 3/3 · 已发现问题 1 · 阻塞 0”，`#runtime-label`“实际模式：本地隔离 Chrome · DeepSeek”，`#report-link` → `/report/r-20261222T135912Z-2e33`，`#replay-badge` 隐藏，0 console/page 错误、0 失败请求（host 仅 `127.0.0.1:8790`）。见 §11 |

## 3. 全量 pytest

- 命令：`cd /Users/jerrystark/orca/workspaces/TapJury/tjqa && TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q`
- 日志：`.tapjury/t067/logs/pytest-final.log` → 尾行 **`926 passed, 5 skipped in 305.87s (0:05:05)`**，`EXIT=0`（一次通过，无失败、无抖动）。
- 说明：5 项 skip 为既有 live/真实 Jev 门控（无凭据）。收集总数 931；任务预估 ~928–930 passed 略高于实际，已核实全量用例执行完毕、0 失败、无 deselected。

## 4. T-067-WB 真实运行与事件顺序（T-058）

来源：`.tapjury/t067/runs/r-20261222T135912Z-2e33/live/events.jsonl` 与 `.tapjury/t067/logs/wb-analysis.json`。

- **运行结果**：退出码 1（buggy 基线）；N-01 PASS、N-02 PASS、N-03 FAIL；`counts = {must 3, attempted 3, conclusive 3, pass 2, fail 1, blocked 0, not_run 0}`；issue `I-01`（P0“笔记保存提示‘已保存’但重开后内容回退为旧值”，证据 E08/E09/E10）；`ux_findings=[]`；运行 31.31 s；运行目录 6 会话文件、25 证据 PNG（688,937 bytes）、31 活动帧 JPEG（664,488 bytes，均 1280×800）。
- **事件流**：117 条，`seq` 1–117 连续，`run_id` 全部一致；类型 `run_started 1 / case_started 3 / frame 31 / observation 27 / status 27 / action 24 / verdict 3 / run_finished 1`；无 `thought`；动作类型 `click 11 / fill 6 / close_app 2 / open_app 2 / done 2 / blocked 1`；含 `moves` 的 click/fill **17 个**，移动采样合计 **211 点**。
- **顺序（`action.seq < frames.seq < observation.seq`）**：**17/17** 含 moves 动作在其 `action` 与紧随 `observation` 之间均有 ≥1 个缓冲 `frame`（0 违例）；**31/31** 个 `frame` 全部落在 `action → observation` 窗口内；全部 31 个 `frame` 事件 `event.ts_ms − data.ts_ms` 为 **23–397 ms**（p50 160，mean 218.29，p90 369），负值 0；`data.ts_ms` 为采集时刻（捕获时刻早于对应 action 事件，n=28，提前 49–397 ms，p50 253.5）。
- **帧文件**：31 个事件引用 31 个 `live/frames/<case>/f-0000NN.jpg`（N-01 9 / N-02 11 / N-03 11），全部存在、真实 JPEG、1280×800；逐窗采集间隔最小 215 ms（N-01）、231 ms（N-02）、223 ms（N-03），`<200 ms` 间隔 0；`data.ts_ms` 逐窗单调递增（非单调 0）；相邻帧连续重复哈希 0（N-03 唯一内容 7/11，关闭重开回到同一列表画面为真实回放）；等待/终局无假帧（`done/blocked → verdict` 间隔 N-01 3,844 ms / N-02 5,060 ms / N-03 9,201 ms，期间 frame=0）。

## 5. R2 活动帧可见性（属性/徽标/轨迹）· PASS

采集：真实 Chrome 无头 1440×900 打开 `/live/r-20261222T135912Z-2e33`，注入 `.tapjury/t067/scripts/sampler.js`（MutationObserver + rAF `visualTrace` + 40 ms 采样），结果 `.tapjury/t067/logs/wb-dom.json` 与 `wb-analysis.json` 的 `r2`/`r2_activity`。

### 5.1 40 ms 采样统计

| 用例 | 非关闭样本 | 活动帧样本 | 步骤快照样本 | 活动帧占比 | 关闭占位样本 | 白屏/未完成违规 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| N-01 | 715 | 62 | 653 | **8.67%** | 0 | 0 |
| N-02 | 726 | 89 | 637 | **12.26%** | 0 | 0 |
| N-03 | 669 | 88 | 581 | **13.15%** | 57（两段：N-03 关闭 5.16–6.27 s、14.55–15.73 s） | 0 |
| 合计 | 2,110 | 239 | 1,871 | **11.33%** | 57 | **0** |

- 活动帧整体占比 11.33% 是 T-066 语义的预期结果：每个含 moves 动作先显示活动帧约 500 ms，随后权威 observation 快照驻留到下一动作（含静置/等待）。**按动作**统计每个动作的 40 ms 活动帧样本均为 **12–13 个（480–520 ms）**，与 500 ms dwell 一致；步骤快照样本自 dwell 后起 8–67 个（320–2,680 ms）直至下一动作。
- 徽标：`步骤快照`（page_rel 1.663 s）→ `活动画面`（3.262 s）→ 之后 **0 次回退**（`regressions_after_activity=[]`）；首帧之后所有非关闭采样 `imgVisible=true, complete=true, naturalWidth=1280`，**白屏违规 0**。

### 5.2 活动帧显示区间与持续时长

- 31 个 frame 中 **19 帧被显示**：N-01 5/9（f-000002/4/6/8/9）、N-02 7/11（f-000002/4/5/7/9/10/11）、N-03 7/11（f-000001/3/6/7/9/10/11）；其余 12 帧未写入 `img`：11 帧为同动作 2 帧突发中的较早帧（N-01 f-000001/3/5/7、N-02 f-000001/3/6/8、N-03 f-000002/5/8），另 1 帧为 N-03 close_app 的 f-000004（closed observation 立即占位，未显示）。
- 19 个显示区间持续 **469–507 ms**（N-02 f-000002 = 469 ms；N-03 f-000003 = 507 ms；p50 503 ms，mean 501.7 ms）；**无 1 ms 闪现**；逐窗 `display_segments` 在活动帧后均为 observation 快照段。
- 每个显示帧 `window`/`img` 的 `data-frame-ts` 写入各 1 次且值等于该帧采集 `ts_ms`；`data-frame-interval-ms` 19/19 与相邻显示帧采集差一致（首帧 0）；`data-frame-display-latency-ms` 66–652 ms（观察器实测 `Date.now()−ts_ms` 比属性 +1–3 ms）；`data-frame-index` 逐窗 1..5 / 1..7 / 1..7；`data-frame-path` 全部 `live/frames/<case>/f-0000NN.jpg`；`data-frame-count` 仅在 window 写 19 次；`data-last-hit-ts`/`data-hit-ts` window 写 11 次（11 个点击动作 `ts_ms` 全部一致），img 写 17 次（11 个不同值；帧切换重写同值）。
- 轨迹抽屉（N-01）：标题“01 小禾 的操作轨迹”，123 行；`活动帧 #n · 采集 +x.xxs · 间隔 Nms` 共 **9 条**，与 N-01 的 9 个 frame 事件一一对应；9 个“打开活动画面”链接指向 `live/frames/N-01/f-000001..9.jpg`（`n01_trace_frame_lines_match=true`，`visual/wb-live/wb-live-trace-1440.png`）。

## 6. R9 实况显示顺序（时序）· PASS（17/17）

### 6.1 事件顺序与过期暂存

- 17/17 含 moves 动作满足 `action.seq < frames.seq < observation.seq`；31/31 帧均在对应动作窗口内（§4）。
- **新 step 丢过期暂存**：17/17 动作实际显示的活动帧均为该动作窗口的**最后一帧**（2 帧突发时只显示较新帧，较早帧从未写入 `img`）；逐窗显示步骤（活动帧/快照 step 属性）单调不回退，违例 **0**；每个动作窗口内只出现本动作的 observation 快照，无上一步快照叠新画面（0 例 `unexpected_snapshot`）。

### 6.2 DOM 时序（移动期间旧画面、反馈一次、结果不早于反馈）

- 17/17 含 moves 动作均检测到 `.win-action` 的 `正在…` 动画区间（147–328 ms）：区间内 `visualTrace` 与 `img src` 变更 0（**移动期间保持操作前画面与文字**），提前涟漪 0、提前聚焦 0（1 条 -1 ms 边界记录见下）。
- 反馈恰一次：11 次点击各 1 个 `.ripple` 节点 + 1 次 `lj-ripple` `animationstart`；6 次 fill 各 1 次 `.focus-box` 显示（hidden true→false）。
- 结果在反馈后显示：活动帧图像切换相对反馈 **+12–46 ms**（p50 18，mean 19.6），下一帧 rAF 可见 **+14–50 ms**（p50 33，mean 32.7）；权威观察快照随后在 **+515–526 ms** 出现（§7）。
- **边界记录说明**：原始严格区间分析（`analyze_wb.py`）对 N-01 第 3 步记录 1 条 `focus_shown_during_move`：聚焦记录 wall 8527 早于 `win-action` 文字回调 8528 仅 **-1 ms**；原始记录中该聚焦事件触发时 `actionText` 已为“正在判断下一步”（非移动中），二者为同一 `finishInFlightAnimation` 同步任务里两个 MutationObserver 回调顺序差，**非移动期间提前反馈**。其余 16 条 0 违规；结果图像 +23 ms、下一帧 +34 ms 均晚于反馈。

| 用例/步 | 动作 | 移动 ms | 反馈 | 活动帧切换 / 可见 (+ms) | 活动帧 | 停留 ms | 观察快照 (+ms) | 快照驻留 ms | 40ms 样本 活动/快照 | 活动帧内容判定 |
| --- | --- | ---: | --- | --- | --- | ---: | --- | ---: | --- | --- |
| N-01 s1 | 点击「新建笔记」 | 230 | ripple | +18 / +29 | f-000002.jpg | 503 | step-0001.png (+521) | 634 | 12/16 | 新状态一致 |
| N-01 s2 | 在「标题」输入：出门清单 | 242 | focus | +22 / +31 | f-000004.jpg | 502 | step-0002.png (+524) | 404 | 12/10 | 新状态一致 |
| N-01 s3 | 在「正文」输入：带钥匙、雨伞和水杯 | 191 | focus | +23 / +34 | f-000006.jpg | 502 | step-0003.png (+525) | 497 | 12/13 | 新状态一致 |
| N-01 s4 | 点击「保存」 | 209 | ripple | +23 / +35 | f-000008.jpg | 503 | step-0004.png (+526) | 765 | 13/19 | 新状态一致 |
| N-01 s5 | 点击「出门清单 带钥匙、雨伞和水杯」 | 209 | ripple | +23 / +36 | f-000009.jpg | 503 | step-0005.png (+526) | 1207 | 13/30 | 内容一致（仅状态显示差异） |
| N-02 s1 | 在「正文」输入：周六去西湖 | 219 | focus | +46 / +50 | f-000002.jpg | 469 | step-0001.png (+515) | 1544 | 13/38 | 新状态一致 |
| N-02 s2 | 点击「保存」 | 220 | ripple | +15 / +33 | f-000004.jpg | 502 | step-0002.png (+517) | 1074 | 13/27 | 新状态一致 |
| N-02 s3 | 在「正文」输入：周六去灵隐 | 206 | focus | +20 / +32 | f-000005.jpg | 502 | step-0003.png (+522) | 570 | 13/14 | 滞后（上一步）→快照纠正 |
| N-02 s4 | 点击「保存」 | 211 | ripple | 文字 +12 / 图像 +15 / 下一帧 +33 | f-000007.jpg | 503 | step-0004.png (+518) | 314 | 12/8 | 新状态一致 |
| N-02 s5 | 点击「采购 茶叶」 | 218 | ripple | +16 / +31 | f-000009.jpg | 503 | step-0005.png (+519) | 682 | 13/17 | 新状态一致（OCR 乱码，人工核对） |
| N-02 s6 | 点击「行程 周六去灵隐」 | 147 | ripple | +18 / +34 | f-000010.jpg | 504 | step-0006.png (+522) | 534 | 12/14 | 滞后（上一步）→快照纠正 |
| N-03 s1 | 在「正文」输入：周六在北门集合 | 176 | focus | +15 / +29 | f-000001.jpg | 505 | step-0001.png (+520) | 474 | 13/12 | 滞后（上一步）→快照纠正 |
| N-03 s2 | 点击「保存」 | 224 | ripple | +12 / +34 | f-000003.jpg | 494 | —（关闭占位提前接替） | — | 12/0 | 新状态一致 |
| N-03 s5 | 点击「读书会 周六在东门集合」 | 205 | ripple | +14 / +35 | f-000006.jpg | 503 | step-0005.png (+517) | 2703 | 13/67 | 新状态一致 |
| N-03 s6 | 在「正文」输入：周六在北门集合 | 328 | focus | +17 / +34 | f-000007.jpg | 505 | step-0006.png (+522) | 435 | 12/11 | 滞后（上一步）→快照纠正 |
| N-03 s7 | 点击「保存」 | 228 | ripple | +17 / +32 | f-000009.jpg | 504 | step-0007.png (+521) | 992 | 13/25 | 新状态一致 |
| N-03 s10 | 点击「读书会 周六在东门集合」 | 221 | ripple | +19 / +33 | f-000010.jpg | 504 | step-0010.png (+523) | 2599 | 12/65 | 新状态一致 |

（“活动帧切换 / 可见”= 活动帧 `img src` 变更 / 下一帧 rAF 可见相对反馈；N-02 s4 首个变化为步骤文字 +12 ms，活动帧图像 +15 ms，新图像下一帧 +33 ms。）

## 7. B-01/F-03 内容级复验 · PASS（F-03 已修复）

来源：`.tapjury/t067/logs/b01-analysis.json`（逐动作 DOM 显示区间 + 40 ms 样本 + 全帧/快照 OCR `.tapjury/t067/logs/ocr.json` + 人工核对视觉对照图 `visual/wb-live/b01-content-pairs-N-0{1,2,3}.png`）。OCR 使用本机 Vision 框架（zh-Hans，`.tapjury/t067/scripts/ocr.swift`）对 31 张活动帧 JPEG 与 25 张证据 PNG 全量识别；对少量 OCR 错字（水柄→水杯、茶汗→茶叶）与 N-02 f-000009 乱码按原图人工核对。

### 7.1 逐动作内容抽样（17/17）

| 用例/步 | 动作 | 先显示活动帧 → 观察快照 | 活动帧内容（OCR/人工） | 观察快照内容（OCR 抽样） | 判定 |
| --- | --- | --- | --- | --- | --- |
| N-01 s1 | 点击「新建笔记」 | f-000002 503 ms → step-0001 +521 ms | 新建空白页（标题/正文占位） | 同（空白新建页） | 一致（点击无额外视觉变化） |
| N-01 s2 | 在「标题」输入：出门清单 | f-000004 502 ms → step-0002 +524 ms | 标题“出门清单”+“未保存” | 标题“出门清单”+“未保存” | 新状态一致（F-03 原滞后项已修复） |
| N-01 s3 | 在「正文」输入：带钥匙、雨伞和水杯 | f-000006 502 ms → step-0003 +525 ms | 标题“出门清单”+正文“带钥匙、雨伞和水杯”+“未保存” | 同（OCR 水杯→水柄 已校正） | 新状态一致 |
| N-01 s4 | 点击「保存」 | f-000008 503 ms → step-0004 +526 ms | 列表新笔记“出门清单/带钥匙、雨伞和水杯”+“已保存” | 同（“已保存”，列表新笔记） | 新状态一致（F-03 原滞后项已修复） |
| N-01 s5 | 点击「出门清单 带钥匙、雨伞和水杯」 | f-000009 503 ms → step-0005 +526 ms | 笔记视图“出门清单/带钥匙…”+“已保存” | 同一笔记视图（无“已保存”标记） | 内容一致（仅状态标记显示差异） |
| N-02 s1 | 在「正文」输入：周六去西湖 | f-000002 469 ms → step-0001 +515 ms | 行程“周六去西湖”+“未保存” | 同 | 新状态一致 |
| N-02 s2 | 点击「保存」 | f-000004 502 ms → step-0002 +517 ms | 行程“周六去西湖”+“已保存” | 同 | 新状态一致 |
| N-02 s3 | 在「正文」输入：周六去灵隐 | f-000005 502 ms → step-0003 +522 ms | 行程“周六去西湖”+“已保存”（上一步） | 行程“周六去灵隐”+“未保存” | 活动帧滞后 → ~500 ms 后快照纠正 |
| N-02 s4 | 点击「保存」 | f-000007 503 ms → step-0004 +518 ms | 行程“周六去灵隐”+“已保存” | 同 | 新状态一致 |
| N-02 s5 | 点击「采购 茶叶」 | f-000009 503 ms → step-0005 +519 ms | 采购“茶叶”笔记视图（渲染缩放异常，人工核对） | 采购“茶叶” | 新状态一致（见 O-01） |
| N-02 s6 | 点击「行程 周六去灵隐」 | f-000010 504 ms → step-0006 +522 ms | 采购“茶叶”（上一步） | 行程“周六去灵隐” | 活动帧滞后 → ~500 ms 后快照纠正 |
| N-03 s1 | 在「正文」输入：周六在北门集合 | f-000001 505 ms → step-0001 +520 ms | 读书会“周六在东门集合”（选中，旧） | “周六在北门集合”+“未保存” | 活动帧滞后 → ~500 ms 后快照纠正（F-03 原滞后项已修复） |
| N-03 s2 | 点击「保存」 | f-000003 494 ms → closed 立即占位（step-0002 未显示） | “周六在北门集合”+“已保存” | 文件 step-0002：“周六在北门集合”+“已保存” | 活动帧新状态一致；快照被紧邻关闭占位提前接替（见 O-02） |
| N-03 s5 | 点击「读书会 周六在东门集合」 | f-000006 503 ms → step-0005 +517 ms | 读书会“周六在东门集合”（回读） | 同 | 新状态一致 |
| N-03 s6 | 在「正文」输入：周六在北门集合 | f-000007 505 ms → step-0006 +522 ms | 读书会“周六在东门集合”（旧） | “周六在北门集合”+“未保存” | 活动帧滞后 → ~500 ms 后快照纠正 |
| N-03 s7 | 点击「保存」 | f-000009 504 ms → step-0007 +521 ms | “周六在北门集合”+“已保存” | 同（`step-0007`） | 新状态一致 |
| N-03 s10 | 点击「读书会 周六在东门集合」 | f-000010 504 ms → step-0010 +523 ms | 读书会“周六在东门集合”（回读） | 同 | 新状态一致 |

### 7.2 汇总与核对

- **先活动帧后快照**：17/17 均先显示本动作窗口最新活动帧（`activity_src_matches_action_frames=true` 17/17），随后接替：16/17 观察快照；16/16 已显示快照 src 与同动作 observation 事件 `screenshot` 路径完全一致（`snapshot_matches_observation=true`）；1 例 N-03 s2 由 closed 占位提前接替（O-02）。
- **停留时长**：DOM 活动帧停留（活动帧 src 变更 → 快照/占位接替）**469–505 ms**（n=17，min 469 / p50 503 / mean 500.65 / max 505；N-03 s2 按 close_app 占位计 494 ms）；40 ms 样本每动作活动帧 12–13 个（480–520 ms，min 480 / p50 520）。快照出现在反馈后 **+515–526 ms**（p50 521.5，mean 521.1）。快照驻留至下一动作开始 **314–2,703 ms**（n=16，min 314 / p50 658 / mean 964）。
- **结果晚于命中/涟漪**：所有动作的权威结果（正确内容快照）均在命中/涟漪/聚焦反馈之后（+515–526 ms）出现；活动帧本身在 +12–46 ms 出现（其中 13/17 已含新状态，4/17 为旧状态约 500 ms 后被快照纠正）。画面/元数据未早于反馈（§6）。
- **无白屏/无 1 ms 闪现/无旧快照叠新画面**：17 动作窗口内 `blank=0`，40 ms 样本序列均为 `[pre_result] → activity_frame×12–13 → step_snapshot×8–67`；活动帧最小停留 469 ms（远大于 1 ms）；每动作窗口内出现的快照仅为本动作 observation 快照（0 例 unexpected；N-03 s2 无快照，仅关闭占位）；显示步骤单调（0 违例）。
- **观察快照内容正确性**：17/17 observation 快照 OCR 均含动作预期 token（`snapshot_expected_missing={}`）：N-01 s2“出门清单”、s3“带钥匙、雨伞和水杯”、s4“已保存”、s5 列表/回读；N-02 s1“周六去西湖”、s2“已保存”、s3“周六去灵隐”+“未保存”、s4“已保存”、s5“采购/茶叶”、s6“行程/周六去灵隐”；N-03 s1“周六在北门集合”+“未保存”、s2“已保存”、s5“东门集合”、s6“周六在北门集合”+“未保存”、s7“已保存”、s10“东门集合”。
- **证据**：逐动作源图对照 `.tapjury/t067/visual/wb-live/b01-content-pairs-N-01.png` / `-N-02.png` / `-N-03.png`；原速录屏抽帧 `b01-switch-N-01-s2-title-fill.png`、`b01-switch-N-01-s3-body-fill.png`、`b01-switch-N-01-s4-save.png`、`b01-switch-N-02-s2-save.png`、`b01-switch-N-02-s3-fill-lingyin.png`、`b01-switch-N-03-s1-fill-beimen.png`、`b01-switch-N-03-s2-save-close-preempt.png`、`b01-switch-N-03-s7-save.png`（每表 6 格含移动前/移动中/命中聚焦/活动帧/接替/稳定）；全分辨率关键帧 `visual/wb-live/keyframes/`；录屏 `visual/wb-live/wb-live-1440.webm`。

## 8. R10 回放底栏去重 + 回放 R9（新样例 `r-20261222T123852Z-b13f`）

脚本 `.tapjury/t067/scripts/check_serve.py`（结果 `.tapjury/t067/logs/serve-check.json`，31/31 检查通过；截图 `visual/r10/`、`visual/replay/`）。

- **R10 桌面 1440**：seek 6→78→115→6→115→108（显示 7/109、79/109、116 钳制、7/109、116 钳制、结束）；每一步 `#user-switch .user-btn`=**3**（N-01/N-02/N-03、U1/U2/U3，`#user-switch` 子节点 3、标签互不重复）、`aria-pressed="true"`=**1**、`#mobile-strip .thumb`=**3**（子节点 3、高亮 1）；`all_steps_clean=true`。重播点击后播放中（3/1/3）、暂停（3/1/3）、再拖到终点（3/1/3）均 clean。
- **R10 390×844**：seek 6/78/115/108，每步 3 按钮/1 高亮/3 缩略条/1 缩略高亮；`all_clean=true`。回放全程 0 console/page error、0 失败请求（仅 `127.0.0.1:8790`）。
- **API/文件**：`/api/runs` 唯一 replay 条目 `r-20261222T123852Z-b13f`（completed、has_live/has_report true）；`POST /api/runs/<id>/retest` → **400 `replay_not_retestable`**；`POST /api/runs/<id>/stop` → **404 `run_not_found`**；`evidence/N-03/step-0007.png` 200（28,156 B）、`step-0009.png` 200（27,304 B）、`step-0011.png` 404、`live/frames/N-01/f-000001.jpg` 200（18,912 B）、`live/frames/N-03/f-000011.jpg` 200（21,205 B）、`live/events.jsonl` 200（39,689 B）。
- **回放 R9 内容级抽检**（清空采样器后在动作前一条事件 seek 再播放；`dwell_const_ms=500`）：

| 目标 | 移动期间提前 | 反馈 | 活动帧 (+ms) | dwell ms | 快照 (+ms) | 2.2 s 静置 OCR（整页/元素） | 静态 seek 到 observation（+120 ms） | 40ms 样本 活动/快照 |
| --- | ---: | --- | --- | ---: | --- | --- | --- | --- |
| N-01 s2 输入标题 | 0 / 0 | focus×1 | f-000003 +12 | **512** | step-0002 +524 | “出门清单” True / True | src=step-0002，frame-step=2，第 2 步 | 13 / 73 |
| N-02 s2 输入灵隐 | 0 / 0 | focus×1 | f-000003 +5 | **506** | step-0002 +511 | “周六去灵隐”“未保存” True | src=step-0002，frame-step=2，第 2 步 | 13 / 69 |
| N-03 s1 输入北门 | 0 / 0 | focus×1 | f-000002 +21 | **506** | step-0001 +527 | “周六在北门集合”“未保存” True | src=step-0001，frame-step=1，第 1 步 | 13 / 72 |
| N-01 s4 点击保存 | 0 / 0 | ripple×1 / anim×1 | f-000007 +16（+20 ms 另一帧） | **528** | step-0004 +544 | “已保存” True / True | src=step-0004，frame-step=4，第 4 步 | 14 / 73 |

  - 四目标均 `static_hold_2_2s_same_src=true`、`static_hold_2_2s_step_same=true`（2.2 s 静置期间快照与步骤文字不变，显示新文字/结果）、`snap_seen_while_playing=true`、`final_img_is_observation_snapshot=true`、`final_img_loaded=true (naturalWidth 1280)`、`snapshot_matches_expected=true`、`violations=[]`；抽检后底栏仍 3 按钮/1 高亮/3 缩略条；0 错误。截图 `visual/replay/r9-replay-<label>-{pre,after,static,img,seek-obs}.png`。

## 9. 官网、样例回放与报告页（最终候选，真实 serve）

脚本 `.tapjury/t067/scripts/check_site.py`；结果 `.tapjury/t067/visual/site/capture-log.json`、`flow-audit.json`、`logs/site-check.out`（36/36 检查 true，`all_ok=true`）。

### 9.1 官网三视口（1440×900 / 1280×800 / 390×844）

- 三视口均：`#hero-demo` `demoState=sample`、`sampleDuration=16538`、质量徽标“活动画面”、`#sample-error` 隐藏、0 console/page error、0 失败请求、页面无旧引用（`r-20261222T112158Z-97db`/E11/+11 秒/+13 秒）；`scrollWidth=innerWidth`（1440/1280/390）。
- 链接：`#sample-live-link` 与 `#sample-full-replay-link` → `/live/r-20261222T123852Z-b13f?replay=1`；`#sample-report-link` → `/report/r-20261222T123852Z-b13f`；`#sample-retest-link` → `/report/r-20261222T123852Z-b13f#issues-section`；三窗样例链接指向 `/runs/r-20261222T123852Z-b13f/evidence/N-0{1,2,3}/step-000{6,4,7}.png`。
- 截图：`visual/site/hero-1440.png`、`hero-1280.png`、`hero-390.png`。

### 9.2 证据段（E09/E10）

- 1440/1280：`#evidence-north` `data-state=done`；图注 `保存后 · E09 · 第 7 步 · +15 秒`（“北门”）、`重开后 · E10 · 第 9 步 · +17 秒`（“东门”）；证据文本“周六在北门集合，同帧界面可见‘已保存’”“同一标题《读书会》，正文回到东门集合”；3 张图（`step-0007`×2 + `step-0009`×1）`complete=true, naturalWidth=1280`；2 个“查看原图”链接指向新 run；0 错误（`scroll-evidence-1440.png`、`scroll-evidence-1280.png`）。
- 390：同图注/同 3 图加载、`scrollWidth=390=innerWidth` 无横向溢出、0 错误（`scroll-evidence-390*.png`）。

### 9.3 样例回放 R9 顺序（1× 短录屏 + DOM 审计）

- `visual/site/homepage-flow-1440.webm`（1440×900，约 19.7 s，3,101,205 bytes，无剪辑）：首屏载入 → 样例 1× 完整播放（`playedWall=19,652 ms`，样例 16.54 s）→ 滚动到证据段。
- 25 ms DOM 审计（`visual/site/flow-audit.json`）：
  - **N-01 第 1→2 步（输入标题）**：移动期间 9 个采样全部旧步骤/旧图（step 1 / `step-0001.png`），`newWhileMoving=0`；切换在指针停止后（switchAt t=4154）且伴随聚焦（focus=true）→ step 2 / `step-0002.png`（出门清单）。
  - **N-01 第 3→4 步（保存）**：移动期间 8 个采样全为 step 3 / `step-0003.png`，`newWhileMoving=0`；移动结束后带 1 个涟漪切到 step 4 / `step-0004.png`（已保存）。
  - **N-03 第 6→7 步（保存）**：移动期间 8 个采样全为 step 6 / `step-0006.png`，`newWhileMoving=0`；移动结束后 1 个涟漪切到 step 7 / `step-0007.png`（北门+已保存）。
  - 审计时证据段 `state=done`、图注一致、无旧引用、0 错误。

### 9.4 报告页 `/report/r-20261222T123852Z-b13f`（1440/1280/390）

- `#report-runtime`“本地隔离 Chrome · DeepSeek”（`data-runtime=chrome-deepseek`）；`#counts-row`“PASS 2 FAIL 1 BLOCKED 0 NOT_RUN 0”；结论“先修 1 项 · 笔记保存后重开应用丢失最新修改，回退为旧地点”。
- 用例卡：`N-03 FAIL`、`N-01 PASS`、`N-02 PASS`；问题卡 `issue-I-01`“已处理 P0 数据丢失 I-01 · 笔记保存后重开应用丢失最新修改，回退为旧地点 · 待复测”。
- 关键帧块（1440）：时间线“步骤：第 7 步 +15s 保存 → 第 8 步 +16s 关闭 → 第 9 步 +17s 重开”；差异“变化 北门 → 东门”；两图 `step-0007.png`/`step-0009.png` 均 `complete=true, naturalWidth=1280`；证据 E01–E10 齐；正文含第 7/8/9 步、北门/东门、I-01/P0/数据丢失、DeepSeek；无旧 `run_id`/E11/+11/+13；三视口 0 错误。
- 截图：`visual/report/report-1440.png`、`report-1280.png`、`report-390.png`、`report-frames-1440.png`、`report-keyframes-1440.png`；`visual/site/live-replay-1440.png`（回放页 85/109、3 窗、图片自然宽 1280）。

## 10. 样例脱敏审计与关键回归

### 10.1 `samples/replay-demo` 脱敏与完整性（`scripts/sample_audit.py` → `logs/sample-audit.json`，`all_ok=true`）

- 65 文件 / 1,387,933 bytes；`run_id=r-20261222T123852Z-b13f`；`model_mode=deepseek`、`report.runtime.model_mode=deepseek`；无 `browser/**`；6 个会话文件；23 张证据 PNG；29 张活动帧 JPEG（全部存在、1280×800）；事件 109 条、`seq` 连续、无 `thought`；15 个含 moves 动作（181 采样）；`action → frames → observation` 15/15；E08/E09/E10 存在且 `report.md` 关键帧 `+04s 第 0 步`、`+15s 第 7 步`、`+17s 第 9 步`；`I-01 P0`；counts 2/1/0。
- **脱敏 0 命中**：13 个文本工件扫描主目录绝对路径前缀、邮箱、`sk-` 前缀、Bearer 全部 0；环境令牌字面量扫描 0 文件；全部图片为合成 UI 截图。`web/site/index.html`、`site.js` 旧 `r-20261222T112158Z-97db`/E11/+11 秒/+13 秒/`step-0012.png` 均 0，新 `b13f` 引用齐全；`tests/**` 旧引用仅负向断言。

### 10.2 重判夹具（`scripts/run_rejudge.py` → `logs/rejudge.json`，`all_ok=true`）

- notes-app `--mode good`（8765）+ 真实 Chrome/DeepSeek；夹具 `.tapjury/t067/fixtures/plan.rejudge.json`（同 T-057/T-064 形：`real_probe` + `impossible_probe`）。
- `TAPJURY_HEADLESS=1 TAPJURY_LLM_MODEL=deepseek-chat uv run tapjury run --plan .tapjury/t067/fixtures/plan.rejudge.json --runs-dir .tapjury/t067/runs --run-id t067-rejudge --json` → **退出码 2**、9.88 s；R-01 **BLOCKED**；`missing` 含 `impossible_probe`；`issue=null`；`counts.blocked=1`；`issues=[]`、`ux_findings=[]`；`model_mode=deepseek`；事件 28 条 `seq` 连续；`real_probe` 有正面证据（第 4 步“复测记录 明天带伞”+“已保存”）；运行后 8765 已关闭。

### 10.3 `--public` 与 CGNAT（`scripts/probe_public.py` → `logs/public-probe.json`，`all_ok=true`）

- 剥离 `ANTHROPIC_*`/`TAPJURY_LLM_*`/模型 API key、合成会话密钥。
- `tapjury serve --public --port 0` 0.08 s 启动（临时端口 **63258**）；`GET /api/health` → 200 `{"ok":true,"version":"0.1.0","runs_dir":null,"allow_remote":false,"public":true}`；SIGINT 退出码 0、端口关闭。
- `POST /api/analyze`（带会话 cookie/Host/Origin/`X-Forwarded-Proto`/`Sec-Fetch-Site`）：`http://100.64.0.1/` → **400 `target_not_allowed`**；`http://[::ffff:100.64.0.1]/` → **400 `target_not_allowed`**（“公网模式仅允许可解析到公网地址的 http(s) 目标；禁止回环、私网、链路本地与云元数据”）。

## 11. 非回归抽查（T-067-WB）

- **R1 单涟漪 · PASS**：11 次点击命中各 1 个 `.ripple` 节点、1 次 `lj-ripple` `animationstart`（`hits_with_duplicate=[]`、`max_anim_starts_per_node=1`、`nodes_with_restarted_animation={}`、`extra_ripple_keys={}`）；窗口重挂 3 加/0 删。
- **R6 短名 / 聚焦 / 缩放 · PASS**：19.18–20.14 s 聚焦 N-01 → 缩放 → 总览；右栏 N-02“阿迅/高频用户”、N-03“小岚/回访者”完整（`shortFits=true`、`hasEllipsis=false`、角色位于短名下一行）；缩放态按钮“适配画面”；结束态聚焦右栏仍完整（`visual/wb-live/wb-live-focus-1440.png`、`wb-live-zoom-1440.png`、`wb-live-overview-mid.png`、`wb-live-focus-ended-1440.png`）。
- **R7 判定态 · PASS**：终局 N-01“第 6 步 操作结束 ✓ 通过 PASS”、N-02“第 7 步 操作结束 ✓ 通过 PASS”、N-03“第 11 步 操作已停 ✗ 失败 FAIL”；页面无“受阻”（`bodyHasBlocked=false`）；顶栏“活跃 0 · 排队 0 · 已验证 3/3 · 已发现问题 1 · 阻塞 0”；`#runtime-label`“实际模式：本地隔离 Chrome · DeepSeek”（`local-chrome-deepseek`）；`#report-link` → `/report/r-20261222T135912Z-2e33`；`#replay-badge` 隐藏；三窗 `img.complete=true, naturalWidth=1280`（`wb-live-end-1440.png`）。
- 0 console error / 0 page error / 0 失败请求（host 仅 `127.0.0.1:8790`）；徽标“活动画面”终局保持。

## 12. 观察项与缺陷清单（只记录，不自行修复）

| 编号 | 级别 / 归属 | 现象与证据 | 影响 / 处理 |
| --- | --- | --- | --- |
| **F-03**（T-064 阻断，候选 5f35f8f 复验） | **已修复（本轮 PASS）** · TJWeb/TJCore | T-064 在 `d3d60a7` 发现：T-062 永久压制 observation 使 7/16 结果活动帧为操作前/上一步内容且整段持续。本轮：17/17 动作为活动帧 ~500 ms → 权威 observation 快照（16/17 显示，1 例 closed 立即占位）；16/16 已显示快照与对应 `step-XXXX.png` 一致且内容为动作结果；4/17 活动帧仍滞后但 500 ms 级被正确快照纠正；无白屏/1 ms 闪现/旧快照叠新画面 | 通过；建议 TJWeb/TJCore 保持，后续新增动作类型继续覆盖 runner 真实顺序内容级用例 |
| **O-01** | 非阻断观察 · Chrome screencast/notes-app | N-02 第 5 步（点击「采购 茶叶」）活动帧 `live/frames/N-02/f-000009.jpg`（11,309 bytes，同批约 21 KB）画面内容以约 0.47 倍缩放显示在左上角、其余留白（`visual/wb-live/b01-content-pairs-N-02.png` 第 5 行）；内容仍为“标题 采购 / 正文 茶叶”（新状态），显示 503 ms 后由正确快照 `step-0005.png` 接替 | 仅 1/31 帧，疑似 Chrome screencast 瞬态/渲染抖动；不影响结果内容与 R9/R2/B-01 判定；建议 runner 记录 screencast 帧异常缩放供查 |
| **O-02** | 行为说明（非阻断）· T-066 closed 规则 | N-03 第 2 步点击「保存」：活动帧 `f-000003`（“周六在北门集合”+“已保存”）显示 494 ms 后，紧邻 `close_app`（下一动作）到达并触发 closed 立即占位，`observation` 快照 `step-0002.png` 被 dwell 计时器清除而未在主画面显示；快照文件 OCR 内容正确（“已保存”）；随后第 4 步重开快照 `step-0004`、第 7 步保存快照 `step-0007`（显示 992 ms）均正常 | 符合 T-066 明确保留的“closed 仍立即占位”语义；若产品希望关闭前也短暂展示保存后快照，可在后续任务调整 close_app 优先级/延迟，不影响本轮 B-01 通过 |
| **边界记录** | 工具/测量说明 | `analyze_wb.py` 严格区间对 N-01 s3 报 1 条 `focus_shown_during_move`（-1 ms）：聚焦回调 8527 早于 win-action 文字回调 8528；原始聚焦记录 `actionText='正在判断下一步'`，属同一任务内 MutationObserver 回调顺序 | 非移动中提前反馈；R9 判定 PASS（其余 16/16 严格 0 违规） |

## 13. 剩余未测项与限制

- 真实 Jev 调用与三宿主真实会话：仍 **BLOCKED**（本机无 Jev 凭据/宿主；本轮仅验证 DeepSeek `deepseek-chat` 与本地隔离 Chrome）。
- iOS/Safari、Windows 浏览器与真实公网域名部署未在本轮测试（仅本地回环 `127.0.0.1` 与 `--public` 探针）。
- T-067-WB 仅执行 1 次真实运行（DeepSeek 规划与 T-064 不同：N-02 本轮 7 步、T-064 6 步）；不同负载下 screencast 活动帧内容可能变化（本轮 4/17 活动帧滞后，由 ~500 ms 后权威快照纠正）。
- 官网样例回放使用 `samples/replay-demo` 的观察快照序列（非实时活动帧流）；R9 顺序已审计。
- 轨迹抽屉逐帧核对仅抽取 N-01（9/9 匹配）；N-02/N-03 轨迹行数未单独打开抽屉核对（帧事件/文件已逐帧统计）。
- 全量 pytest 含真实 Chrome 用例，本次一次通过；未重复多轮稳定性测试。
- 静态 seek“立即权威快照”通过回放页 seek 到 observation 事件后 120 ms 采样及 T-066 单测覆盖；未单独测 seek 到帧事件中点的瞬时中间态。

## 14. 产物与复现

- 脚本（`.tapjury/t067/scripts/`）：`sampler.js`（DOM/rAF/40 ms 采样器）、`ocr.swift` + `ocr`（本机 Vision OCR 辅助）、`run_wb.py`（T-067-WB 真实运行 + 原速录屏 + DOM 采样）、`analyze_wb.py`（事件顺序/R9/R1/R2/R6/R7）、`analyze_b01.py`（B-01/F-03 逐动作显示区间 + 40 ms 样本 + OCR 内容核对）、`build_visuals.py`（原速录屏抽帧、内容对照表、总览、截图归档）、`check_serve.py`（新样例 serve、R10、回放 R9 内容级、报告页）、`check_site.py`（官网三视口/证据段/1× flow 录屏与 DOM 审计/报告页/回放页）、`sample_audit.py`、`run_rejudge.py`、`probe_public.py`。
- 关键日志：`logs/pytest-final.log`、`logs/wb-live.json`、`logs/wb-dom.json`、`logs/wb-analysis.json`、`logs/b01-analysis.json`、`logs/b01-analysis.out`、`logs/ocr.json`、`logs/video-frames.json`、`logs/serve-check.json`、`logs/site-check.out`、`logs/sample-audit.json`、`logs/rejudge.json`、`logs/public-probe.json`、`visual/site/capture-log.json`、`visual/site/flow-audit.json`；运行 `runs/r-20261222T135912Z-2e33`（T-067-WB）与 `runs/t067-rejudge`。
- 视觉材料：`.tapjury/t067/visual/README.md`（索引）——`wb-live/wb-live-1440.webm`（**新三窗原速实录，供 T-030R3**）、`wb-live/wb-live-overview-sheet.png`、`wb-live/b01-switch-*.png`（8 个活动帧→快照切换抽帧）、`wb-live/b01-content-pairs-N-0{1,2,3}.png`（17 动作内容对照）、`wb-live/keyframes/`、`r10/`、`replay/`、`report/`、`site/**`。
- 复现顺序：`TAPJURY_HEADLESS=1 uv run pytest -q` → `TAPJURY_HEADLESS=1 TAPJURY_LLM_MODEL=deepseek-chat uv run python .tapjury/t067/scripts/run_wb.py` → `analyze_wb.py` → `analyze_b01.py` → `build_visuals.py` → `check_serve.py` → `check_site.py` → `sample_audit.py` → `run_rejudge.py` → `probe_public.py`。
- 停止状态：各阶段结束均停止 notes-app/`tapjury serve`；结束核对 8765/8790 无监听、`--public` 临时端口 63258 已关闭，无残留服务进程。
