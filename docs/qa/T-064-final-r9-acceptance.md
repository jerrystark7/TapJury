# T-064（TJQA 执行 worker）：最终候选 `d3d60a7` R9/R2（活动帧可见）/R10 实测与新三窗原速实录 + 全量回归

## 0. 文档性质、结论与边界

- 本文件是 TJQA 执行 worker T-064 的最终候选验收记录，对象为候选 **`d3d60a758fe9d0152b2a90d17b382ac0c8931c28`**（`main`；分支 `role/tjqa`）。覆盖：A. 全量 pytest；B. 真实三用户 notes-app buggy 运行 T-064-WB（真实 Chrome 无头 1440×900 原速录屏 + 40 ms DOM 采样）在最终候选上复验 R9/R2（F-01 修复）/R10 与 R1/R6/R7 非回归；C. 最终候选真实 `tapjury serve` 下的官网三视口 + 样例回放 R9 + 报告页；D. 样例脱敏审计与关键回归（重判夹具、`--public`、CGNAT）；E. 视觉材料与缺陷清单。
- 后续状态：F-03 已由 T-066 修复（命中/聚焦后活动帧停留 500ms，随后同动作权威 observation 快照接替）并经 T-068 复审与 T-067 最终候选复验确认，最终结论以最新候选验收记录为准。
- **结论：不通过（1 项阻断缺陷 F-03；其余各项全部通过）**。T-062 对 F-01 的修复在真实 runner 顺序下**已验证有效**：活动帧在实况 `img` 上稳定可见（非关闭 40 ms 采样中占 97.78%，N-01/N-02 100%、N-03 92.87%；21/30 帧被显示，持续 504–15,691 ms，无 1 ms 闪现；`data-frame-*`/last-hit 属性齐全；徽标无回退；无白屏；等待/终局无假帧）。R9 的**时序**保持（16/16 含 moves 动作：移动期间旧画面、命中/聚焦恰一次、结果图像在反馈后 +15–27 ms 切换、下一帧 +29–35 ms 可见，0 违规）。**但**真实 runner 顺序下发现缺陷 **F-03**：T-062 将“动作期间采集的最新活动帧”作为结果主画面并压制 observation 快照后，部分动作的最新活动帧采集于点击/输入生效**之前**，实况结果画面仍是操作前（或上一步）内容——16 个含 moves 动作中 **7 个**（N-01 s2 标题输入、N-01 s4 保存、N-02 s1/s2 输入、N-02 s4/s5 切换笔记、N-03 s1 输入）结果帧与整段持续画面均未显示新状态（如 N-01 输入“出门清单”后画面标题仍为空占位、保存后仍显示“未保存”、N-02 切换笔记后画面仍是上一笔笔记）；对应的观察快照（`evidence/N-0x/step-XXXX.png`，动作后的真实状态）不再作为主画面显示。因此“重点抽帧核对输入标题/正文、保存、切换笔记（结果在反馈后显示新生状态）”不满足，建议修复后再验收（详见 §7 与 F-03）。
- 真实 Chrome 159.0.8154.113（`channel="chrome"`、无头、`TAPJURY_HEADLESS=1`，1440×900 原速录屏）与真实 DeepSeek 模型 `deepseek-chat`（凭据仅由进程环境注入，**未打印、未写入任何文件/日志/截图**；`.tapjury/t064/**` 文本与本文件对本轮环境令牌字面量扫描命中 0）。Jev 真实调用与三宿主真实会话仍如实标为 **BLOCKED**（本机无凭据/宿主，本轮未重测，沿 T-061/T-057 结论）；iOS/Safari/Windows 未测。
- 写入范围：仅新增本文件；脚本、日志、截图、录屏、运行产物均在 `.tapjury/t064/**`（gitignored，不提交）。未修改任何生产/web/样例/测试/配置；发现缺陷只记录（F-03），不自行修复；仅本地提交 `role/tjqa`，不推送。
- **真实运行次数说明**：本轮为校准三窗连续时长执行 2 次真实三用户 T-064-WB 运行：
  - `r-20261222T133001Z-ee71`（第 1 次，22.6 s，聚焦触发 15.0 s 阈值，三窗同屏连续 15.09 s 含 0.48 s 加载占位、活动帧画面连续 14.68 s，临界）：仅用于脚本校准，归档 `.tapjury/t064/analyses/run1/`，**不用于本文件数据**。
  - `r-20261222T133250Z-389d`（第 2 次，**规范 T-064-WB**：聚焦触发调至 17.5 s 空闲阈值，三窗同屏连续 **17.60 s**（含活动帧 **17.08 s**），随后聚焦/缩放/总览/结束态聚焦）：**本文件全部 T-064-WB 数据、关键帧、录屏与视觉材料均来自该运行**。

## 1. 候选、环境与运行约定

| 项 | 实测值 |
| --- | --- |
| 候选 SHA | `d3d60a758fe9d0152b2a90d17b382ac0c8931c28`（开始前 `git status` 干净；`git rev-parse HEAD` = `main`；`git merge --ff-only main` → `Already up to date.`） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不推送） |
| 执行日期 | 2026-12-22（本地 21:35–21:45 UTC+8） |
| 运行时 | Python 3.12（`~/.local/bin/uv`）；Playwright 真实 Chrome 159.0.8154.113 无头；`TAPJURY_HEADLESS=1` |
| 真实模型 | DeepSeek `deepseek-chat`（环境注入；`run.json.model_mode = "deepseek"`、`report.json.runtime = {"executor":"local-chrome","model_mode":"deepseek"}`；实况页“实际模式：本地隔离 Chrome · DeepSeek”） |
| T-064-WB 运行（规范） | `run_id = r-20261222T133250Z-389d`；退出码 **1**（N-03 FAIL，符合 buggy 基线）；耗时 24.04 s、首链接 0.35 s；N-01 PASS / N-02 PASS / N-03 FAIL；`counts` 3/3/3/2/1/0/0；1 项 P0 `I-01` `data_loss`“笔记修改显示已保存但重开应用后读回旧内容”（证据 E08/E09/E10）；`ux_findings` 空 |
| 录屏（T-064-WB） | `.tapjury/t064/visual/wb-live/wb-live-1440.webm`：1440×900，VP9，25 fps，**28.08 s**（页面创建至关闭墙钟 28.17 s），原速、未剪辑未加速；三窗同屏连续 17.60 s（page_rel 1.09–18.69 s ↔ 视频 0.19–17.79 s；活动帧自 0.71 s 起）；含聚焦（18.69 s）/缩放（19.17 s）/总览（19.66 s）/结束态聚焦（25.66 s）/总览终局 |
| 服务端口（仅回环） | notes-app buggy 8765；`tapjury serve` 8790；`--public --port 0` 临时端口 50504；结束核对 8765/8790 无监听、临时端口关闭，无残留进程 |
| 产物 | `.tapjury/t064/{scripts,logs,screens,recordings,runs,analyses,visual,tmp}`；本文件 |

## 2. 逐项结论表

| 编号 / 项 | 结论 | 证据与数值 |
| --- | --- | --- |
| **1. 全量 pytest** | **PASS** | `TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → **`923 passed, 5 skipped in 324.72s (0:05:24)`**，`EXIT=0`；无失败、无需复测（`.tapjury/t064/logs/pytest-final.log`） |
| **2. R2 活动帧可见性（F-01 复验）** | **PASS（F-01 已修复）** | 30 个真实 `frame`/30 张 JPEG（1280×800，669,655 bytes，N-01 10 / N-02 8 / N-03 12）；**21 帧在实况 `img` 上显示**，持续 504–15,691 ms（p50 1,084 ms，mean 2,851.6 ms；0 个 1 ms 闪现）；9 帧为同动作 2 帧突发的较早帧被较新帧取代（0 ms，从未显示）；40 ms 采样非关闭样本：N-01 529/529（100%）、N-02 526/526（100%）、N-03 443/477（92.87%，34 个步骤快照采样为 N-03 重开后等待活动帧的 1.36 s）；合计 **1,498/1,532 = 97.78%**；`data-frame-ts/interval/display-latency/index/path` 在 window 与 img 各写入 21 次、值一致（延迟属性 24–646 ms，观察器实测 +1–3 ms；间隔属性与采集差一致 21/21）；`data-frame-count` 仅 window 21 次（设计如此）；last-hit 10 次命中 → window 写 10 次（值=动作 `ts_ms`，墙钟 +220–345 ms）、img 写 11 次（10 个不同值）；轨迹抽屉 N-01 列出 10 条活动帧（=10 个 frame 事件）与 10 个帧链接；徽标“步骤快照→活动画面”（+521 ms）0 回退；无白屏（blank=0）；等待/终局无假帧。见 §5 |
| **2. R9 实况显示顺序（时序）** | **PASS** | 16/16 含 `moves` 动作均检测到动画区间：移动期间 `img`/步数/文字与操作前一致（提前变化 0、提前涟漪/聚焦 0）；10 次点击各 1 个 `.ripple` + 1 次 `lj-ripple` animationstart，6 次 fill 各 1 次聚焦显示；结果（优先活动帧）在反馈后图像切换 **+15–27 ms**、下一帧 rAF 可见 **+29–35 ms**（元数据步骤文字更新 +1–20 ms）；违例 0。见 §6 |
| **2. R9 结果内容抽帧核对** | **FAIL（F-03）** | 结果活动帧为新状态 9/16，为操作前/上一步内容 **7/16**：N-01 s2 标题输入后画面仍空标题（未显示“出门清单”）、N-01 s4 保存后画面仍“未保存”、N-02 s1/s2 输入后仍为旧文字、N-02 s4/s5 切笔记后仍为上一笔、N-03 s1 输入后仍“东门”（选中）。对应观察快照（含新状态）被压制不再显示。见 §7 与 F-03 |
| **2. R10 回放底栏去重 + 回放 R9** | **PASS** | 新样例 `/live/r-20261222T123852Z-b13f?replay=1`：桌面 1440 多次 seek（7→79→116→7→116→结束）、重播中/暂停/终点、390 视口 7/79/116/结束，每一步 `#user-switch .user-btn` = **3**（N-01/N-02/N-03，U1/U2/U3）、`aria-pressed=true` = **1**（≤1）、`#mobile-strip .thumb` = **3**（`aria-pressed=true` 1，≤1）；回放 R9 抽检 2/2 通过：移动期间旧画面不变（0 提前），涟漪/聚焦各 1 次，活动帧在反馈后 +18/+19 ms 起切换、+32/+33 ms 可见，最终主画面为活动帧（f-000008 / f-000004）持续显示、`data-frame-ts` 与 sample 帧采集时刻一致，40 ms 采样 20/20 活动帧、0 快照。见 §8 |
| **3. 官网与样例（真实 serve）** | **PASS** | 1440/1280/390 官网：`demoState=sample`、样例时长 16,538 ms、徽标“活动画面”、三窗均指向 `/runs/r-20261222T123852Z-b13f/...`；链接 `#sample-live-link`/`#sample-full-replay-link` → `/live/r-20261222T123852Z-b13f?replay=1`、`#sample-report-link` → `/report/r-20261222T123852Z-b13f`、`#sample-retest-link` → `/report/r-...b13f#issues-section`；证据段 `done`，文案 `保存后 · E09 · 第 7 步 · +15 秒`（step-0007，北门+已保存）与 `重开后 · E10 · 第 9 步 · +17 秒`（step-0009，东门）正常，3 张图 `complete`/1280px、原图链接指向新样例；390 无横向溢出；三视口 0 console/page error、0 失败请求；1× 样例回放短录屏（约 19.7 s）+ DOM 审计 R9 顺序 3/3（N-01 标题/保存、N-03 保存：移动期间旧步骤旧图、命中/聚焦后切新步骤新图，switch 均晚于移动结束）；报告页 1440/1280/390：`本地隔离 Chrome · DeepSeek`、`PASS 2 FAIL 1 BLOCKED 0 NOT_RUN 0`、N-03 FAIL / I-01 P0 数据丢失、关键帧“步骤：第 7 步 +15s 保存 → 第 8 步 +16s 关闭 → 第 9 步 +17s 重开”“变化 北门 → 东门”、E01–E10、无旧引用、0 错误。见 §9 |
| **3. 样例脱敏** | **PASS** | `samples/replay-demo`：65 文件 / 1,388,048 bytes；13 个文本工件扫描主目录绝对路径/邮箱/`sk-`/Bearer 命中全 0；环境令牌字面量命中 0；`web/**` 旧 `r-20261222T112158Z-97db`/`E11`/`+11 秒`/`+13 秒`/`step-0012` 全 0；`tests/**` 旧引用仅存在于“not in”负向断言中；E08/E09/E10 与 `+04s/+15s/+17s` 一致；顺序 15/15。见 §10.1（`.tapjury/t064/logs/sample-audit.json`） |
| **4. 关键回归：重判** | **PASS** | `t064-rejudge`（notes-app `--mode good` + 真实 DeepSeek + Chrome）：退出码 **2**、7.94 s；R-01 **BLOCKED**，`missing` 含 `impossible_probe`，`issue=null`，`counts.blocked=1`，`issues=[]`，`ux_findings=[]`，`model_mode=deepseek`，事件 28 条 `seq` 连续；8765 已关闭。见 §10.2 |
| **4. 关键回归：`--public` / CGNAT** | **PASS** | `tapjury serve --public --port 0`（剥离模型凭据、合成会话密钥）：0.08 s 启动（临时端口 50504），`GET /api/health` → 200 `{"ok":true,"public":true,"runs_dir":null,"allow_remote":false}`；`POST /api/analyze` 目标 `http://100.64.0.1/` 与 `http://[::ffff:100.64.0.1]/` 均 **400 `target_not_allowed`**；SIGINT 退出码 0、端口关闭。见 §10.3 |
| **2. R1/R6/R7 非回归** | **PASS** | R1：10 次点击命中各 1 节点/1 动画、0 重复/重启、窗口重挂 3 加/0 删；R6：聚焦/缩放/结束态右栏短名“阿迅/小岚”完整（`shortFits=true`、`hasEllipsis=false`、角色在下一行）；R7：终局 N-01/N-02“操作结束”+PASS、N-03“操作已停”+FAIL、无“受阻”、`已验证 3/3 · 已发现问题 1 · 阻塞 0`、`本地隔离 Chrome · DeepSeek`、0 控制台/页面错误。见 §11 |

## 3. 全量 pytest

- 命令：`cd ~/orca/workspaces/TapJury/tjqa && TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q`
- 日志：`.tapjury/t064/logs/pytest-final.log` → 尾行 **`923 passed, 5 skipped in 324.72s (0:05:24)`**，`EXIT=0`。
- 说明：5 项 skip 为既有 live/真实 Jev 门控（无凭据）；本次全量一次通过，无抖动、无单跑复测。T-061 时的 10 项旧样例耦合失败与 1 项超时已随 T-063 测试联动修复消失。

## 4. T-064-WB 真实运行与事件顺序（T-058）

来源：`.tapjury/t064/runs/r-20261222T133250Z-389d/live/events.jsonl` 与 `.tapjury/t064/logs/wb-analysis.json`。

- **运行结果**：退出码 1（buggy 基线）；N-01 PASS、N-02 PASS、N-03 FAIL；`counts = {must 3, attempted 3, conclusive 3, pass 2, fail 1, blocked 0, not_run 0}`；issue `I-01`（P0 `data_loss`“笔记修改显示已保存但重开应用后读回旧内容”，证据 E08/E09/E10）；`ux_findings=[]`；运行 24.04 s；真实运行目录 6 会话文件、23 证据 PNG、30 活动帧 JPEG（合计 669,655 bytes，均 1280×800）。
- **事件流**：113 条，`seq` 1–113 连续，`run_id` 全部一致；类型 `run_started 1 / case_started 3 / frame 30 / observation 26 / status 26 / action 23 / verdict 3 / run_finished 1`；无 `thought` 字段；动作类型 `fill 6 / click 10 / close_app 2 / open_app 2 / done 2 / blocked 1`；含 `moves` 的 click/fill **16 个**，移动采样合计 **194 点**。
- **顺序（`action.seq < frames.seq < observation.seq`）**：**16/16** 个含 moves 动作在其 `action` 与紧随 `observation` 之间均有 ≥1 个缓冲 `frame`（0 违例）；27 个 `frame` 落在 `action → observation` 窗口内，另 3 个为动作前初始帧（seq 5 N-03 f-000001、seq 6 N-01 f-000001、seq 9 N-02 f-000001），合计 30。全部 30 个 `frame` 事件 `event.ts_ms − data.ts_ms` 为 **1–389 ms**（p50 148，mean 190.9，p90 362），负值 0；捕获时刻均早于对应 action 事件（n=25，提前 83–389 ms，p50 173）。
- **帧文件**：30 个事件引用 30 个 `live/frames/<case>/f-0000NN.jpg`，全部存在、真实 JPEG、1280×800；逐窗 N-01 10 / N-02 8 / N-03 12；采集间隔最小 204 ms（N-01）、226 ms（N-02）、217 ms（N-03），`<200 ms` 间隔 0；`data.ts_ms` 逐窗单调递增（非单调 0）；相邻帧连续重复哈希 0；N-03 唯一内容 7/12（关闭重开回到同一列表画面的跨时刻重复为真实回放，未补造）。
- **等待/终局无假帧**：`done/blocked → verdict` 间隔 N-02 2,506 ms / N-01 1,513 ms / N-03 9,171 ms，期间 `frame` 事件均为 0；无显式 `wait` 动作；除 3 个初始帧外所有 27 帧都在 `session.act()` 缓冲窗口内（runner 仅在 act 内缓冲帧，静默等待页面无变化时 Chrome screencast 不产帧）。

## 5. R2 活动帧可见性（F-01 修复复验）· PASS

采集：真实 Chrome 无头 1440×900 打开 `/live/r-20261222T133250Z-389d`，注入 `.tapjury/t064/scripts/sampler.js`（MutationObserver + rAF `visualTrace` + 40 ms 采样），结果 `.tapjury/t064/logs/wb-dom.json` 与 `wb-analysis.json` 的 `r2`/`r2_activity`。

### 5.1 逐窗 40 ms 采样统计

| 用例 | 非关闭样本 | 活动帧样本 | 步骤快照样本 | 活动帧占比 | 关闭占位样本 | 初始加载占位（无 src） | 白屏/未完成违规 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| N-01 | 529 | 529 | 0 | **100.00%** | 0 | — | 0 |
| N-02 | 526 | 526 | 0 | **100.00%** | 0 | — | 0 |
| N-03 | 477 | 443 | 34 | **92.87%** | 51（两段：page_rel 4.41–5.49、9.37–10.33） | — | 0 |
| 合计 | 1,532 | 1,498 | 34 | **97.78%** | 51 | 43（三窗各约 0.55 s 首屏占位） | **0** |

- N-03 的 34 个步骤快照样本（1.36 s，page_rel 5.49–6.83）为关闭后重开（step 4 `open_app`）观察到达后、对应活动帧尚未被 Chrome screencast 交付前的等待画面（`evidence/N-03/step-0004.png`，完整 1280 px），随后活动帧 f-000006 接替；不是回退到旧快照。
- 徽标：`步骤快照`（首帧前，墙钟 1797946372565）→ `活动画面`（1797946373086，+521 ms）→ 之后 **0 次回退**（`regressions_after_activity=[]`）；首帧之后所有非关闭采样 `imgVisible=true, complete=true, naturalWidth=1280`，**白屏违规 0**。

### 5.2 活动帧显示区间与持续时长（page_rel 相对页面创建，秒）

- **N-01**（6 帧显示，4 帧同动作较早帧被取代）：`f-000001` 1.61→3.11（1,502 ms）→ `f-000002` 3.11→3.92（814）→ `f-000004` 3.92→4.81（883）→ `f-000006` 4.81→5.83（1,020）→ `f-000008` 5.83→7.04（1,216）→ `f-000010` 7.04→22.73（15,691）。
- **N-02**（7 帧）：`f-000001` 1.72→2.94（1,225）→ `f-000002` 2.94→3.83（884）→ `f-000003` 3.83→4.94（1,118）→ `f-000005` 4.94→6.03（1,084）→ `f-000006` 6.03→7.09（1,066）→ `f-000007` 7.09→7.89（796）→ `f-000008` 7.89→22.73（14,845）。
- **N-03**（8 帧）：`f-000001` 1.61→2.94（1,328）→ `f-000002` 2.94→3.91（965）→ `f-000004` 3.91→4.41（504）→ [关闭占位 4.41–5.49] → [步骤快照 step-0004 5.49–6.83] → `f-000006` 6.83→8.01（1,176）→ `f-000007` 8.01→8.86（849）→ `f-000009` 8.86→9.37（515）→ [关闭占位 9.37–10.33] → `f-000010` 10.33→11.79（1,460）→ `f-000012` 11.79→22.73（10,943）。
- 全部 21 个显示区间 **最短 504 ms**（N-03 f-000004）、p50 1,084 ms、mean 2,851.6 ms、最长 15,691 ms（N-01 f-000010）；**无 1 ms 闪现**（T-061 F-01 的 1 ms 现象消失）。
- 30 个帧事件中 21 个被显示、9 个未显示（均为同一次动作内 2 帧突发的**较早**一帧，被同一动作较新帧在 `pendingActivity` 中覆盖，从未写入 `img`，非闪现）：N-01 `f-000003/000005/000007/000009`、N-02 `f-000004`、N-03 `f-000003/000005/000008/000011`；各显示帧的 `window`/`img` `data-frame-ts` 写入各 1 次且值等于该帧采集 `ts_ms`。

### 5.3 时序属性与 last-hit 写入次数/数值

| 属性 | window 写入 | img 写入 | 数值核验 |
| --- | ---: | ---: | --- |
| `data-frame-ts` | 21（21 个不同帧采集时刻；跨窗 2 帧恰好同毫秒→全局 20 个不同值） | 21 | 全部等于对应 `frame.data.ts_ms`（N-01 6 / N-02 7 / N-03 8） |
| `data-frame-interval-ms` | 21 | 21 | 首帧 0；其后等于与上一显示帧采集 `ts_ms` 之差，21/21 核对一致（N-01 6 / N-02 7 / N-03 8） |
| `data-frame-display-latency-ms` | 21 | 21 | 24–646 ms（N-01 24–511、N-02 35–646、N-03 66–405）；观察器实测 `Date.now()−ts_ms` 比属性 +1–3 ms |
| `data-frame-index` / `-path` | 21 / 21 | 21 / 21 | 逐窗 1..6 / 1..7 / 1..8 递增，path 均为 `live/frames/<case>/f-0000NN.jpg` |
| `data-frame-count` | 21 | 0 | 设计仅在 window 写入（=当前 index） |
| `data-last-hit-ts`（及 `data-hit-ts`） | 10（10 次点击命中各 1 次，10 个不同值） | 11（10 个不同值；N-03 s7 帧切换时同值重写 1 次） | 值与对应点击动作 `ts_ms` 完全一致（10/10）；写入墙钟比动作事件晚 220–345 ms（与涟漪同刻） |

### 5.4 轨迹、等待无假帧

- 轨迹抽屉（N-01）：标题“01 小禾 的操作轨迹”，127 行；`活动帧 #n · 采集 +x.xxs · 间隔 Nms` 共 **10 条**，与 N-01 的 10 个 `frame` 事件一一对应；10 个“打开活动画面”链接指向 `live/frames/N-01/f-000001..10.jpg`（`n01_trace_frame_lines_match=true`，截图 `visual/wb-live/wb-live-trace-1440.png`）。
- 等待/终局无假帧：§4 已列（终局 0 帧、捕获间隔最小 204 ms、连续重复 0、仅 3 初始帧 + 27 动作缓冲帧）。

## 6. R9 实况显示顺序（时序）· PASS（16/16，0 违规）

- 16/16 含 moves 动作全部检测到 `.win-action` 的 `正在…` 动画区间（133–248 ms）：区间内 `visualTrace` 与 `img src` 变更记录均为 0（**移动期间保持操作前画面与文字**，提前显示违规 0）；命中前涟漪 0、聚焦提前显示 0。
- 反馈恰一次：10 次点击各 1 个 `.ripple` 节点 + 1 次 `lj-ripple` `animationstart`；6 次 fill 各 1 次 `.focus-box` 显示（hidden true→false），无重复/闪烁。
- 结果在反馈后显示（“结果切换”= 新活动帧 `img src` 变更；“可见”= 下一帧 rAF `visualTrace` 含新图）：图像切换相对反馈 **+15–27 ms**（首个结果变化含步骤文字为 +1–20 ms；其中 N-01 s2、N-03 s5 的步骤文字先在 +1/+13 ms 更新，图像随后在 +18/+27 ms 切换），下一帧可见 **+29–35 ms**；详情（图像切换/可见，相对反馈）：

| 用例/步 | 动作 | 移动 ms | 反馈 | 结果帧（活动帧） | 图像切换 | 下一帧可见 | 违规 |
| --- | --- | ---: | --- | --- | ---: | ---: | --- |
| N-02 s1 | fill 在「正文」输入：周六去西湖 | 176 | focus | f-000002 | +17 ms | +33 ms | 无 |
| N-02 s2 | fill 在「正文」输入：周六去灵隐 | 133 | focus | f-000003 | +17 ms | +31 ms | 无 |
| N-02 s3 | click 点击「保存」 | 206 | ripple | f-000005 | +20 ms | +33 ms | 无 |
| N-02 s4 | click 点击「采购 茶叶」 | 237 | ripple | f-000006 | +20 ms | +31 ms | 无 |
| N-02 s5 | click 点击「行程 周六去灵隐」 | 153 | ripple | f-000007 | +19 ms | +33 ms | 无 |
| N-03 s1 | fill 在「正文」输入：周六在北门集合 | 173 | focus | f-000002 | +18 ms | +33 ms | 无 |
| N-03 s2 | click 点击「保存」 | 208 | ripple | f-000004 | +16 ms | +31 ms | 无 |
| N-03 s5 | click 点击「读书会 周六在东门集合」 | 201 | ripple | f-000006（步骤文字 +13 ms；图像 +27 ms） | +27 ms | +33 ms | 无 |
| N-03 s6 | fill 在「正文」输入：周六在北门集合 | 234 | focus | f-000007 | +17 ms | +31 ms | 无 |
| N-03 s7 | click 点击「保存」 | 213 | ripple | f-000009 | +18 ms | +33 ms | 无 |
| N-03 s10 | click 点击「读书会 周六在东门集合」 | 202 | ripple | f-000012 | +18 ms | +35 ms | 无 |
| N-01 s1 | click 点击「新建笔记」 | 238 | ripple | f-000002 | +20 ms | +32 ms | 无 |
| N-01 s2 | fill 在「标题」输入：出门清单 | 228 | focus | f-000004（步骤文字 +1 ms；图像 +18 ms） | +18 ms | +32 ms | 无 |
| N-01 s3 | fill 在「正文」输入：带钥匙、雨伞和水杯 | 178 | focus | f-000006 | +15 ms | +30 ms | 无 |
| N-01 s4 | click 点击「保存」 | 248 | ripple | f-000008 | +18 ms | +29 ms | 无 |
| N-01 s5 | click 点击「出门清单 带钥匙、雨伞和水杯」 | 206 | ripple | f-000010 | +18 ms | +33 ms | 无 |

- 汇总：`result_minus_feedback_ms`（首个结果变化，含步骤文字）n=16，min 1 / p50 18 / mean 16.6 / max 20；`visible_result_minus_feedback_ms` n=16，min 16 / p50 31.5 / mean 30.5 / max 35；**16/16 结果可见时间 − 反馈时间 > 0**；`r9.violations = []`。

## 7. R9 结果内容抽帧核对 · FAIL（F-03）

对 16 个动作的结果活动帧逐张核对内容（并与对应观察快照 `evidence/<case>/step-XXXX.png` 对照；列 `.tapjury/t064/runs/r-20261222T133250Z-389d/live/frames/` 与 `evidence/`，对照图 `visual/wb-live/f03-activity-frame-vs-observation.png`）：

| 动作 | 实况显示的结果活动帧 | 观察快照（未显示为主画面） | 判定 |
| --- | --- | --- | --- |
| N-01 s2 标题输入 | f-000004（采集 +3.48 s，输入前）：标题仍为占位“输入标题” | step-0002：标题“出门清单”+正文占位 | **滞后（操作前）** |
| N-01 s4 点击保存 | f-000008（采集 +5.35 s，点击生效前）：仍显示“未保存” | step-0004：“已保存”+列表出现“出门清单” | **滞后（操作前）** |
| N-02 s1 输入正文 | f-000002（+2.57 s）：仍为“周五去西湖”（选中） | step-0001：“周六去西湖”+“未保存” | **滞后（操作前）** |
| N-02 s2 输入正文 | f-000003（+3.31 s）：仍为“周六去西湖”+“未保存” | step-0002：“周六去灵隐”+“未保存” | **滞后（上一步）** |
| N-02 s4 点击采购 | f-000006（+5.38 s）：仍为《行程》+“已保存” | step-0004：切换到《采购 茶叶》 | **滞后（上一步）** |
| N-02 s5 点击行程 | f-000007（+6.55 s）：仍为《采购 茶叶》 | step-0005：切回《行程 周六去灵隐》 | **滞后（上一步）** |
| N-03 s1 输入正文 | f-000002（+2.60 s）：仍为“周六在东门集合”（选中） | step-0001：“周六在北门集合”+“未保存” | **滞后（操作前）** |
| N-01 s1 新建笔记 | f-000002：空白新建页 | step-0001：空白新建页（点击无视觉变化） | 一致 |
| N-01 s3 输入正文 | f-000006（+4.40 s，输入后）：标题“出门清单”+正文“带钥匙、雨伞和水杯”+“未保存” | step-0003：同 | 一致 |
| N-01 s5 切换笔记 | f-000010（+6.63 s）：列表“出门清单”+回读画面 | step-0005：同 | 一致 |
| N-02 s3 点击保存 | f-000005（+4.48 s，保存生效后）：《行程》周六去灵隐+“已保存” | step-0003：周六去灵隐+“已保存” | 一致 |
| N-03 s2 点击保存 | f-000004（+3.54 s，保存生效后）：北门+“已保存” | step-0002：同 | 一致 |
| N-03 s5 点击读书会 | f-000006（+6.44 s）：东门回读画面 | step-0005：同 | 一致 |
| N-03 s6 输入正文 | f-000007（+7.62 s，输入后）：北门+“未保存” | step-0006：同 | 一致 |
| N-03 s7 点击保存 | f-000009（+8.45 s，保存生效后）：北门+“已保存” | step-0007：同 | 一致 |
| N-03 s10 点击读书会 | f-000012（+11.46 s）：东门回读画面 | step-0010：同 | 一致 |

- **证据 1（录屏 + DOM）**：N-01 第 2 步聚焦 3.906 s（图像切换 +18 ms、可见 +32 ms）后，实况 N-01 窗持续显示活动帧 f-000004（空标题）至 4.81 s（883 ms）；视频抽帧 3.03–4.64 s（`r9-sheet-N-01-s2-title-fill.png`）N-01 标签已是“第 2 步”，但标题始终是占位“输入标题”，**未出现“出门清单”**；`r9` DOM 采样 N-01 全窗 0 个步骤快照样本，观察快照 step-0002 从未显示。
- **证据 2**：N-01 第 4 步涟漪 5.809 s 后显示活动帧 f-000008（未保存）至 7.04 s（1,216 ms）；视频 4.90–6.20 s（`r9-sheet-N-01-s4-save.png`、`r9-ripple-zoom-N-01-s4.png`）N-01 标签“第 4 步”，画面仍“未保存”；含“已保存”的活动帧 f-000009 在下一步骤被采集但被更新的 f-000010 取代，观察快照 step-0004（已保存）从未显示。N-02 第 4/5 步切换笔记后画面仍停在上一笔（`f03-activity-frame-vs-observation.png`）。
- **对照**：N-03 s2/s6/s7/s10、N-01 s3/s5、N-02 s3 等 9 个动作的最新活动帧采集于动作生效后，与观察快照一致（如 N-03 s7 f-000009“北门+已保存”）。
- **终局画面**：三窗终局显示的帧（N-01 f-000010、N-02 f-000008、N-03 f-000012）与各自最终观察（step-0006/0006/0011）一致；问题集中在中途动作的结果瞬间及之后约 0.5–1.2 s 的持续画面。
- 根因（记录，不修复）：Chrome screencast 只在新画面产出时交付帧；动作期间（真实指针移动/输入）交付的最新帧常早于点击/输入的 DOM 生效绘制；T-062 在命中后优先取“该动作期间采集的最新活动帧”并让后续非 closed `observation` 只更新元数据、不覆盖画面，于是观察快照（动作后 `observe()` 截图，含真实新状态）被压制。T-061 的旧行为是以观察快照为结果（内容准确但活动帧不可见）；T-062 反转为活动帧可见但部分结果画面内容滞后。建议（供 TJCore/TJWeb/TJProduct）：动作生效后保证产生一张结果帧（如 `act` 末尾/`_settle` 后补采且归属该动作），或允许动作后的 observation 快照替换“采集时刻早于动作生效”的活动帧，或按动作结果状态选择帧/快照；并补真实 runner 顺序的端到端内容新鲜度用例（当前 T-062 合成用例只断言帧可见性与时序，不校验帧内容是否晚于动作生效）。

## 8. R10 回放底栏去重 + 回放 R9（新样例 `r-20261222T123852Z-b13f`）

脚本 `.tapjury/t064/scripts/check_serve.py`（结果 `.tapjury/t064/logs/serve-check.json`，截图 `visual/r10/`、`visual/replay/`）。

- **R10 桌面 1440 多次 seek**：7/109 → 79/109 → 请求 116 钳制 109/109 → 7/109 → 116 钳制 109/109 → 结束 109/109；每一步 `#user-switch .user-btn`=**3**（`N-01/N-02/N-03`、`U1/U2/U3`，`#user-switch` 子节点 3、标签互不重复）、`aria-pressed="true"`=**1**、`#mobile-strip .thumb`=**3**（子节点 3、`aria-pressed="true"` 1）。`all_steps_clean=true`（截图 `r10/r10-seek-007/079/116/007-again/116-again/end.png`）。
- **重播**：终点按钮“重播”点击后播放中 4/109（3/1/3，按钮“暂停”）；暂停（3/1/3，按钮“播放”）；再拖到终点 109/109（3/1/3，按钮“重播”）；`end_after_restart_clean=true`（`r10-replay-restarted-playing.png`、`r10-end-after-restart.png`）。
- **390×844 视口**：7/79/116（钳制 109）/结束，均 `#user-switch .user-btn`=3、`#mobile-strip .thumb`=3、`aria-pressed=true`=1（`r10-mobile-390-end.png`）。
- 回放全程 0 console/page error、0 失败请求（仅 `127.0.0.1:8790`）。
- **回放 R9 抽检（T-062 修复后：结果活动帧保持显示）**：清空采样器后在动作前一条事件 seek 再播放：
  - N-01 第 4 步保存（click，动作 seq 48）：移动期间旧画面 f-000006 不变（`early_visible_during_move=0`、`early_img_change_during_move=0`）；涟漪 1 节点/1 动画；反馈后 +18 ms 切 f-000007、+40 ms 切 f-000008（均为活动帧）；+32 ms 下一帧 rAF 可见新图；最终窗 `img = /runs/r-20261222T123852Z-b13f/live/frames/N-01/f-000008.jpg`，`frameTs/imgFrameTs = 1797943142210`（= f-000008 真实采集时刻），`imgStep=4`、`imgComplete=true, naturalWidth=1280`；40 ms 采样 20/20 活动帧、0 快照；`violations=[]`（`visual/replay/r9-replay-N-01-s4-click-{pre,after}.png`）。
  - N-01 第 2 步输入标题（fill，动作 seq 30）：移动期间旧画面不变（提前 0）；聚焦 1 次；+19 ms 切 f-000003、+29 ms 切 f-000004，+33 ms 可见新图；最终 `f-000004.jpg`，`frameTs = 1797943139963`，`imgComplete/naturalWidth=1280`；20/20 活动帧采样；`violations=[]`（`visual/replay/r9-replay-N-01-s2-fill-{pre,after}.png`）。
  - 抽检结束底栏仍 3 按钮 / 1 高亮 / 3 缩略条；回放页 0 错误（`.tapjury/t064/logs/serve-check.json` `replay_sink`）。
- API/文件：`/api/runs` 唯一 replay 条目为 `r-20261222T123852Z-b13f`（completed、has_live/has_report true）；`POST /api/runs/<id>/retest` → **400**；`POST /api/runs/<id>/stop` → **404**；`evidence/N-03/step-0007.png` 200（28,156 B）、`step-0009.png` 200（27,304 B）、`step-0011.png` 404（符合新样例）、`live/frames/N-01/f-000001.jpg` 200（18,912 B）、`f-000011.jpg` 200、`live/events.jsonl` 200（39,689 B）。健康检查 `public=false`。

## 9. 官网、样例回放与报告页（最终候选，真实 serve）

脚本 `.tapjury/t064/scripts/check_site.py`；结果 `.tapjury/t064/visual/site/capture-log.json`、`flow-audit.json`；材料 `visual/site/**`、`visual/report/**`。

### 9.1 官网三视口（1440×900 / 1280×800 / 390×844）

- 三视口均：`#hero-demo` `demoState=sample`、`sampleDuration=16538`、质量徽标“活动画面”、`#sample-error` 隐藏、0 console/page error、0 失败请求、页面无旧引用（`r-20261222T112158Z-97db`/`E11`/`+11 秒`/`+13 秒`）。
- 链接：`#sample-live-link` 与 `#sample-full-replay-link` → `/live/r-20261222T123852Z-b13f?replay=1`；`#sample-report-link` → `/report/r-20261222T123852Z-b13f`；`#sample-retest-link` → `/report/r-20261222T123852Z-b13f#issues-section`；三窗“局部·查看全图”链接均指向 `/runs/r-20261222T123852Z-b13f/evidence/...`。
- 三窗样例（时间线 11.4 s 处）：N-01 step 6 `/runs/r-20261222T123852Z-b13f/evidence/N-01/step-0006.png`、N-02 step 4 `.../N-02/step-0004.png`、N-03 step 7 `.../N-03/step-0007.png`（1400/1280 三窗可见；390 移动端仅当前窗可见且指向新样例）。
- 截图：`visual/site/hero-1440.png`、`hero-1280.png`、`hero-390.png`。

### 9.2 证据段（E09/E10）

- 1440 与 1280：`#evidence-north` `data-state=done`；图注 `<strong>` = `保存后 · E09 · 第 7 步 · +15 秒`、`北门`（差异标注）、`重开后 · E10 · 第 9 步 · +17 秒`、`东门`；证据文本“周六在北门集合，同帧界面可见‘已保存’”“同一标题《读书会》，正文回到东门集合”；3 张证据图（step-0007×2 + step-0009×1）`src` 均重写为 `/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0007.png` / `step-0009.png`，全部 `complete=true, naturalWidth=1280`；2 个“查看原图”链接同新 `run_id`；0 错误（`scroll-evidence-1440.png`、`scroll-evidence-1280.png`）。
- 390：同图注/同 3 图加载、`scrollWidth=390=innerWidth` 无横向溢出、0 错误（`scroll-evidence-390.png`、`scroll-evidence-390-save.png`、`scroll-evidence-390-reopen.png`）。

### 9.3 样例回放 R9 顺序（1× 短录屏 + DOM 审计）

- `visual/site/homepage-flow-1440.webm`（1440×900，约 19.7 s，无剪辑）：从首屏载入 → 样例 1× 完整播放（16.54 s，`playedWall=19,650 ms`）→ 平滑滚动到证据段。
- 25 ms DOM 采样审计（`visual/site/flow-audit.json`）：
  - **N-01 第 1→2 步（输入标题）**：移动期间 9 个采样全部为旧步骤/旧图（step 1 / `step-0001.png`），`newWhileMoving=0`；切换在指针停止移动后（`switchAfterMove=true`, `switchPointerStopped=true`）且伴随聚焦反馈（`focus=true`）→ step 2 / `step-0002.png`（出门清单）。
  - **N-01 第 3→4 步（保存）**：移动期间 9 个采样全为 step 3 / `step-0003.png`，`newWhileMoving=0`；移动结束后带 1 个涟漪（`ripples=1`）切到 step 4 / `step-0004.png`（已保存）。
  - **N-03 第 6→7 步（保存）**：移动期间 8 个采样全为 step 6 / `step-0006.png`，`newWhileMoving=0`；移动结束后 1 个涟漪切到 step 7 / `step-0007.png`（北门+已保存）。
  - 审计时证据段 `state=done`、图注与 §9.2 一致、页面无旧引用、0 错误。
- 说明：官网样例本身按 `samples/replay-demo` 的观察快照（`evidence/N-0x/step-XXXX.png`）随事件时间线播放，新步骤图像（新文字/已保存）只在移动结束命中/聚焦后出现，满足 R9 顺序。

### 9.4 报告页 `/report/r-20261222T123852Z-b13f`（1440/1280/390）

- `#report-runtime`：“本地隔离 Chrome · DeepSeek”（`data-runtime=chrome-deepseek`）；`#counts-row`：“PASS 2 FAIL 1 BLOCKED 0 NOT_RUN 0”；结论“先修 1 项 · 笔记保存后重开应用丢失最新修改，回退为旧地点”。
- 用例卡：`N-03 FAIL`、`N-01 PASS`、`N-02 PASS`；问题卡 `issue-I-01`：“P0 数据丢失 I-01 · 笔记保存后重开应用丢失最新修改，回退为旧地点 · 待复测”。
- 关键帧块（1440）：时间线“步骤：第 7 步 +15s 保存 → 第 8 步 +16s 关闭 → 第 9 步 +17s 重开”；差异“变化 北门 → 东门”；两图 `/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0007.png`、`step-0009.png` 均 `complete=true, naturalWidth=1280`；卡片文本含 E09/E10 摘要。
- 证据 E01–E10 区块存在（含 E08/E09/E10）；页面正文含第 7/8/9 步、北门/东门、I-01/P0/数据丢失、DeepSeek；无旧 `run_id`/E11/+11/+13；三视口 0 错误。
- 截图：`visual/site/report-1440.png`、`report-1280.png`、`report-390.png`、`report-frames-1440.png`；`visual/report/report-1440.png`、`report-keyframes-1440.png`。
- 同 serve 回放页 `/live/r-20261222T123852Z-b13f?replay=1` 截图 `visual/site/live-replay-1440.png`（回放徽标可见、3 窗、85/109、图片加载）。

## 10. 样例脱敏审计与关键回归

### 10.1 `samples/replay-demo` 脱敏与完整性（`.tapjury/t064/scripts/sample_audit.py` → `logs/sample-audit.json`，`all_ok=true`）

- 65 文件 / 1,388,048 bytes；`run_id=r-20261222T123852Z-b13f`；`model_mode=deepseek`，`report.runtime.model_mode=deepseek`；无 `browser/**`；6 个会话文件；23 张证据 PNG；29 张活动帧 JPEG（全部存在、1280×800）；事件 109 条、`seq` 连续、无 `thought`；16 个含 moves 动作（181 采样）；`action → frames → observation` 15/15；E08/E09/E10 存在且 `report.md` 关键帧 `+04s 第 0 步`、`+15s 第 7 步`、`+17s 第 9 步`；`I-01 P0 data_loss`；counts 2/1/0。
- **脱敏 0 命中**：13 个文本工件（README、events.jsonl、plan/report/run/verdicts、报告 md、6 会话文件）扫描主目录绝对路径前缀、邮箱、`sk-` 前缀、Bearer 全部命中 **0**；环境令牌字面量（1 个已注入变量）命中 **0** 文件；全部图片为合成 UI 截图。
- **旧引用清零**：`web/site/index.html`、`site.js` 中旧 `r-20261222T112158Z-97db`、`E11`、`+11 秒`、`+13 秒`、`step-0012.png` 均 0，新 `b13f` 引用 7/1 处；`tests/report/**` 中旧引用只出现在“not in / stale 列表”负向断言（`tests_old_refs_negative_only=true`）。

### 10.2 重判夹具（`.tapjury/t064/scripts/run_rejudge.py` → `logs/rejudge.json`，`all_ok=true`）

- notes-app `--mode good`（8765）+ 真实 Chrome/DeepSeek；夹具 `.tapjury/t064/fixtures/plan.rejudge.json`（同 T-057 形：`real_probe` + `impossible_probe`）。
- `TAPJURY_HEADLESS=1 TAPJURY_LLM_MODEL=deepseek-chat uv run tapjury run --plan .tapjury/t064/fixtures/plan.rejudge.json --runs-dir .tapjury/t064/runs --run-id t064-rejudge --json` → **退出码 2**、7.94 s；R-01 **BLOCKED**；`missing` 含 `impossible_probe：页面需显示一个不存在的量子结算按钮…该检查点条件不可观察，无法提供正面证据。`；`issue=null`；`counts.blocked=1`；`issues=[]`、`ux_findings=[]`；`model_mode=deepseek`；事件 28 条 `seq` 连续；`real_probe` 在 step 4/5 有正面证据（“复测记录 明天带伞”+“已保存”）；运行后 8765 已关闭。

### 10.3 `--public` 与 CGNAT（`.tapjury/t064/scripts/probe_public.py` → `logs/public-probe.json`，`all_ok=true`）

- 剥离 `ANTHROPIC_*`/`TAPJURY_LLM_*`/模型 API key、合成 `TAPJURY_SESSION_SECRET`、`TAPJURY_CHROME_PATH` 指向不存在路径。
- `tapjury serve --public --port 0` 0.08 s 启动（临时端口 50504）；`GET /api/health` → 200 `{"ok":true,"version":"0.1.0","runs_dir":null,"allow_remote":false,"public":true}`；SIGINT 退出码 0、端口关闭。
- `POST /api/analyze`（带真实会话 cookie/Host/Origin/`X-Forwarded-Proto`/`Sec-Fetch-Site`）：`http://100.64.0.1/` → **400 `target_not_allowed`**；`http://[::ffff:100.64.0.1]/` → **400 `target_not_allowed`**（“公网模式仅允许可解析到公网地址的 http(s) 目标；禁止回环、私网、链路本地与云元数据”）。

## 11. 非回归抽查（T-064-WB）

- **R1 单涟漪 · PASS**：10 次点击命中各 1 个 `.ripple` 节点、1 次 `lj-ripple` `animationstart`（`hits_with_duplicate=[]`、`max_anim_starts_per_node=1`、`nodes_with_restarted_animation={}`、`extra_ripple_keys={}`）；窗口重挂 3 加/0 删。
- **R6 短名 / 聚焦 / 缩放 · PASS**：运行中 18.69–19.66 s 聚焦 N-01 → 缩放 → 总览；右栏 N-02“阿迅/高频用户”、N-03“小岚/回访者”完整（`shortFits=true`、`hasEllipsis=false`、角色位于短名下一行）；缩放态按钮“适配画面”；总览恢复三窗；结束态聚焦右栏仍完整（`wb-live-focus-1440.png`、`wb-live-zoom-1440.png`、`wb-live-overview-mid.png`、`wb-live-focus-ended-1440.png`）。
- **R7 判定态 · PASS**：终局 N-01“第 6 步 操作结束 ✓ 通过 PASS”、N-02“第 6 步 操作结束 ✓ 通过 PASS”、N-03“第 11 步 操作已停 ✗ 失败 FAIL”；页面无“受阻”（`bodyHasBlocked=false`）；顶栏“活跃 0 · 排队 0 · 已验证 3/3 · 已发现问题 1 · 阻塞 0”；`#runtime-label`“实际模式：本地隔离 Chrome · DeepSeek”（`local-chrome-deepseek`）；`#report-link` → `/report/r-20261222T133250Z-389d`；`#replay-badge` 隐藏；三窗 `img.complete=true, naturalWidth=1280`（`wb-live-end-1440.png`）。
- 0 console error / 0 page error / 0 失败请求（host 仅 `127.0.0.1:8790`）；徽标“步骤快照”（3 s 前）→“活动画面”且终局保持“活动画面”。

## 12. 缺陷与联动项清单（只记录，不自行修复）

| 编号 | 级别 / 归属 | 现象与证据 | 期望 |
| --- | --- | --- | --- |
| **F-01**（T-061 发现，T-062 修复） | 已修复（本轮复验 PASS）· TJWeb/TJCore | T-061：真实 runner 顺序下活动帧仅 4/29 出现且各 1 ms，实况只显示步骤快照。T-062 后本轮：30 个 `frame` 中 21 个在 `img` 显示、持续 504–15,691 ms；非关闭 40 ms 采样活动帧 97.78%（N-01/N-02 100%、N-03 92.87%）；`data-frame-ts/interval/display-latency/index/path` 与 last-hit 写入齐全；轨迹 10/10；徽标无回退；无白屏 | 保持；并修复下方 F-03 |
| **F-03** | **阻断（R9 结果内容新鲜度）· TJCore/TJWeb/TJProduct** | 真实 runner 顺序下，T-062 “命中后优先活动帧 + open observation 不覆盖”使结果画面为该动作期间采集的最新 screencast 帧；该帧常采集于点击/输入生效之前（动作真实指针移动期间/生效前），导致 16 个含 moves 动作中 **7 个**的结果活动帧及其整段显示（约 0.5–1.5 s）为操作前/上一步内容：N-01 s2 标题输入后标题仍为占位“输入标题”（未显示“出门清单”，f-000004/step-0002）；N-01 s4 保存后仍“未保存”（f-000008/step-0004“已保存”）；N-02 s1/s2 输入后仍为旧文字（f-000002/f-000003）；N-02 s4/s5 切换笔记后仍停在上一笔（f-000006/f-000007）；N-03 s1 输入后仍“东门”（f-000002）。观察快照（动作后 `observe()` 的真实新状态）不再显示为主画面；含“已保存”的 f-000009 在下一步骤被 f-000010 取代。见 §7、`visual/wb-live/f03-activity-frame-vs-observation.png`、`r9-sheet-N-01-s2-title-fill.png`、`r9-sheet-N-01-s4-save.png`、`r9-ripple-zoom-N-01-s4.png`、录屏 `wb-live-1440.webm` 3.03–4.64 s / 4.90–6.20 s | 结果主画面须为动作生效后的真实状态：例如 (a) executor 在动作生效（click/fill 后、`_settle` 内）保证交付一张归属该动作的结果活动帧（`data.ts_ms` 为该时刻），或 (b) 前端允许动作后的 observation 快照替换“采集时刻早于动作生效”的旧活动帧/在 pendingActivity 帧早于动作效果时不将其作为最终结果，或 (c) 命中后先显示活动帧、随后用动作后的 observation 快照更新主画面；并补真实 runner 顺序下校验结果帧内容晚于动作生效的端到端用例。本任务不改 `web/**`/`tapjury/**`/测试 |
| **F-02**（T-061 发现，T-063 联动） | 已解决（本轮复验 PASS） | 官网/测试旧样例耦合：本轮官网三视口、证据 E09/E10、链接、报告页与全量 pytest 均与 `r-20261222T123852Z-b13f` 一致，旧引用清零 | — |

## 13. 剩余未测项与限制

- 真实 Jev 调用与三宿主真实会话：仍 **BLOCKED**（本机无 Jev 凭据/宿主；本轮仅验证 DeepSeek `deepseek-chat` 与本地隔离 Chrome）。
- iOS/Safari、Windows 浏览器与真实公网域名部署未在本轮测试（仅本地回环 `127.0.0.1` 与 `--public` 探针）。
- 官网样例回放使用 `samples/replay-demo` 的观察快照序列（非实时活动帧流），其 R9 顺序已抽检；实时活动帧内容问题属 F-03，仅在 T-064-WB 实况页复现。
- 轨迹抽屉逐帧核对仅抽取 N-01（10/10 匹配）；N-02/N-03 的轨迹行数未单独打开抽屉核对（帧事件/文件与 `r2_activity` 已逐帧统计）。
- F-03 的 7/16 滞后统计基于本次规范运行的真实 screencast 时序；不同负载下具体滞后动作集合可能变化（T-061 同类运行也可见 screencast 帧早于生效的采集时序），但机制性风险持续存在。
- 全量 pytest 含真实 Chrome 用例，本次一次通过；未重复多轮稳定性测试。

## 14. 产物与复现

- 脚本（`.tapjury/t064/scripts/`）：`sampler.js`（DOM/rAF/40 ms 采样器）、`run_wb.py`（T-064-WB 真实运行 + 原速录屏 + DOM 采样）、`analyze_wb.py`（事件顺序/R9/R1/R2/R2 活动帧可见性与显示区间/R6/R7 分析）、`extract_video_frames.py`（原速录屏抽帧、关键帧、涟漪缩放、总览与 F-03 对照表）、`check_serve.py`（新样例 serve、R10、回放 R9、报告页）、`check_site.py`（官网三视口/证据段/1× flow 录屏与 DOM 审计/报告页/回放页）、`sample_audit.py`、`run_rejudge.py`、`probe_public.py`。
- 关键工件/日志：`logs/pytest-final.log`、`logs/wb-live.json`、`logs/wb-dom.json`、`logs/wb-analysis.json`、`logs/video-frames.json`、`logs/serve-check.json`、`logs/sample-audit.json`、`logs/rejudge.json`、`logs/public-probe.json`、`visual/site/capture-log.json`、`visual/site/flow-audit.json`；运行 `runs/r-20261222T133250Z-389d`（规范）与 `runs/t064-rejudge`；校准运行归档 `analyses/run1/`（`r-20261222T133001Z-ee71`）。
- 视觉材料：`.tapjury/t064/visual/README.md`（索引）——`wb-live/wb-live-1440.webm`（新三窗原速实录）、`wb-live/r9-sheet-*.png`、`wb-live/f03-activity-frame-vs-observation.png`、`wb-live/r2-displayed-frames-N-0x.png`、`wb-live/keyframes/`、`wb-live/wb-live-overview-sheet.png`、`r10/`、`replay/`、`report/`、`site/**`。
- 复现顺序：`TAPJURY_HEADLESS=1 uv run pytest -q` → `TAPJURY_HEADLESS=1 TAPJURY_LLM_MODEL=deepseek-chat uv run python .tapjury/t064/scripts/run_wb.py`（聚焦阈值 17.5 s）→ `analyze_wb.py` → `extract_video_frames.py` → `check_serve.py` → `check_site.py` → `sample_audit.py` → `run_rejudge.py` → `probe_public.py`。
- 停止状态：各阶段结束均停止 notes-app/`tapjury serve`；结束核对 8765/8790 无监听、`--public` 临时端口 50504 已关闭，无残留服务进程。
