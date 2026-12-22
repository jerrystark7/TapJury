# T-054 R2/R4 新样例生成 + T-030R 阻断项实测与视觉材料（候选 `7b0cb980c5b49914707dff70f53b570013c232ba`）

## 0. 文档性质与边界

- 本文件是 TJQA 执行 worker T-054 的验收记录，对象为候选 `7b0cb980c5b49914707dff70f53b570013c232ba`（main；分支 `role/tjqa`）。覆盖：A. 真实三用户 notes-app buggy 运行 T-054-WB 及 R1/R2 实测；B. 以该真实运行重建 `samples/replay-demo/`（R4）；C. R3/R5/R6/R7/R8 复验与 T-030R2 视觉材料；全量回归与遗留项。
- 真实 Google Chrome（`channel="chrome"`、无头、`TAPJURY_HEADLESS=1`）与真实 DeepSeek 模型 `deepseek-chat`（凭据仅由进程环境注入，**未打印、未写入任何文件/日志/截图**；文档与 `.tapjury/t054/**`、`samples/replay-demo/**` 均无真实令牌、邮箱或本机主目录路径命中）。Jev 真实调用与三宿主真实会话仍如实标为 **BLOCKED**（本机无凭据/宿主），未用替身冒充。
- 允许写入范围内只改：`samples/replay-demo/**`（重新生成固定样例）与新增本文件；全部脚本、日志、截图、录屏、运行产物位于 `.tapjury/t054/**`（gitignored，不提交）。未修改任何生产代码、`web/**`、测试或根配置；发现缺陷只记录（F-01），不自行修复；仅本地提交，不推送。
- R5/R8 的截图使用 `tests/report/web_fixtures.py` 的 `StubServer`（服务真实 `web/` 静态文件，仅 `/api/analyze` 与模型设置端点为测试桩，不涉及真实模型密钥）；其余 W-B、停止运行、官网样例与报告均为真实本地服务与真实运行产物。

## 1. 候选、环境与运行约定

| 项 | 实测值 |
| --- | --- |
| 候选 SHA | `7b0cb980c5b49914707dff70f53b570013c232ba`（`git rev-parse HEAD` 与 `main` 一致；`git merge --ff-only main` 输出 `Already up to date.`；工作树开始干净） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不推送） |
| 执行日期 | 2026-12-22（本地 19:14–19:45 UTC+8 左右） |
| 运行时 | Python 3.12（`~/.local/bin/uv`）；Playwright 真实 Chrome 159.0.8154.113 无头 |
| 真实模型 | DeepSeek `deepseek-chat`（环境注入，`run.json.model_mode = "deepseek"`；报告“本地隔离 Chrome · DeepSeek”） |
| T-054-WB 运行 | `run_id = r-20261222T112158Z-97db`（自动生成）；退出码 **1**，耗时 30.96s，首链接 0.33s；N-01 PASS / N-02 PASS / N-03 FAIL；`counts` must_total 3 / attempted 3 / conclusive 3 / pass 2 / fail 1 / blocked 0 / not_run 0；1 项 P0 数据丢失 `I-01`（N-03） |
| 停止验证运行 | `run_id = r-20261222T112458Z-c9a2`（plan.stop.json，S-01/S-02）；退出码 **2**，耗时 14.08s；S-01 PASS / S-02 BLOCKED；`stop_reason = control:stop_case:S-02` |
| 服务端口（仅回环，各阶段结束均已停止） | notes-app buggy 8765；`tapjury serve` 8790；每阶段结束核对 8765/8790 无监听（`ports_closed` 全 true） |
| 产物 | `.tapjury/t054/{scripts,logs,screens,recordings,runs,visual,tmp}`；`samples/replay-demo/**`（新固定样例，68 文件约 1.4 MiB）；本文件 |

## 2. 逐项结论表

| 编号 / 项 | 结论 | 证据与数值 |
| --- | --- | --- |
| **R1 单次涟漪** | **PASS** | 见 §2.1 |
| **R2 真实活动画面与采集时序** | **PASS** | 见 §2.2 |
| **R3 取景跟随标题输入（T-050）** | **PASS** | 见 §2.3 |
| **R4 固定样例重建（真实 moves + 活动帧）** | **PASS**（样例校验通过；官网旧链接/测试待 TJReport 更新，F-01） | 见 §2.4 |
| **R5 就绪提示清理（T-050）** | **PASS** | 见 §2.5 |
| **R6 聚焦/缩放右栏完整短名（T-049）** | **PASS** | 见 §2.6 |
| **R7 结束/阻塞措辞与未验证信息（T-049）** | **PASS** | 见 §2.7 |
| **R8 计划预览标题定位（T-050）** | **PASS** | 见 §2.8 |
| **全量 pytest** | 基线（替换样例前）**PASS**；替换样例后 **18 failed / 890 passed / 5 skipped**（全部为旧样例耦合测试，见 §4） | 见 §4 |

### 2.1 R1 · PASS：每次命中恰一次涟漪，无重放

- 来源：T-054-WB `r-20261222T112158Z-97db`，`live/events.jsonl` 10 次 `click` 命中（N-01 3、N-02 3、N-03 4），全部带真实 `hit` 与 `moves`（每动作 9–13 个移动采样）。DOM 采样见 `.tapjury/t054/logs/wb-dom.json`，分析见 `.tapjury/t054/logs/wb-analysis.json`（`r1`）。
- **DOM 计时**：10 次命中各产生 **1 个 `.ripple` 节点**、各 **1 次 `animationstart`**（`animationName = lj-ripple`）；每节点 `animationstart` 最大次数 **1**（`nodes_with_restarted_animation = {}`）；按 `(case_id, step)` 无重复（`hits_with_duplicate = []`）；无额外涟漪（`extra_ripple_keys = {}`）。涟漪节点出现墙钟晚于对应 action 事件 178–303 ms（属于 action 到达后真实移动动画结束时落点，不是第二次点击）。
- **窗口不重挂**：`windowMutations` = 3 次初始 `window_added`、**0 次 `window_removed`**；换帧、他窗更新、聚焦/缩放/总览与同 step 观测切换均未重启已在场 `.ripple` 的 CSS 动画。
- **原速录屏抽帧复核**（`wb-live-1440.webm`，1440×900，3,933,638 bytes，墙钟 34.31s，未剪辑未加速；抽帧脚本 `.tapjury/t054/scripts/extract_ripple_frames.py`，记录 `logs/ripple-frames.json`）：
  - `visual/wb-live/ripple-sheet-N-02-s4.png`：N-02 第 4 步点击「采购 茶叶」命中点 (1087, 289) 附近 110×90→4x 最近邻抽帧。video +7.70s 指针到达，**+7.75s 小圈出现、+7.81s 展开、+7.87s 放大淡出、+7.93s 已消失**，+7.99–+8.11s 指针静止无第二次起圈（下一次命中是第 5 步点《行程》，在约 +9.1s，不在本表内）。
  - `visual/wb-live/ripple-sheet-N-01-s4-zoom.png`：N-01 第 4 步点击「保存」命中点 (370, 608) 附近 110×90→4x 抽帧。+4.62s 小圈出现、+4.70s 扩大淡出、+4.78s 基本消失、+4.86s 起无第二次起圈。
  - 其余命中即时截图 `visual/wb-live/wb-ripple-*.png`（涟漪元素初始 8px，单帧不醒目；精确证据以 DOM 计数与抽帧为准）。
- 结论：与 T-030R R1 对照，每次命中只出现一次由小到大的涟漪，换帧与其他窗口更新时不重新起圈。

### 2.2 R2 · PASS：真实活动画面、`frame` 事件与采集/显示时序

- **事件与文件**（`.tapjury/t054/logs/wb-analysis.json` 的 `events` / `frames`）：
  - `live/events.jsonl` 116 条，`seq` 1–116 连续，`run_id` 一致，无 `thought`；类型 `run_started 1 / case_started 3 / status 27 / observation 27 / action 24 / frame 30 / verdict 3 / run_finished 1`。
  - `frame` 事件 **30** 条：N-01 **10**、N-02 **8**、N-03 **12**；`data.path` 全部匹配 `live/frames/<case>/f-NNNNNN.jpg` 且文件存在（30/30）；全部为真实 JPEG（FFD8…FFD9，30/30），尺寸均为 **1280×800**，合计 669,362 bytes；`data.ts_ms` 采集时刻单调递增（非单调 0），事件 `ts_ms − data.ts_ms` 为 0–3 ms（p50 1 ms）。
  - 帧间隔（采集时刻差，ms）：N-01 min 204 / p50 717 / mean 899 / p90 1968 / max 2346；N-02 233 / 1491 / 1463 / 1986 / 2280；N-03 211 / 1006 / 1122 / 2156 / 2949。**<200ms 的间隔 0 个**（节流生效）。
  - **等待时静止无重复帧**：相邻帧文件 sha256 相同数 **0**（N-01 10、N-02 8、N-03 12 个连续区间全 0）；30 个 `frame` 事件全部落在其对应 `action`/`observation` 事件前 **23–360 ms**（p50 117.5 ms，即动作执行中源页面真实变化的时刻，而非等待期）；终局等待 `done/blocked → verdict` 期间帧数为 **0**（N-01 2.87s、N-02 3.69s、N-03 11.01s 三窗均 0）；显式 `wait` 动作后至下一步 2.08s 内帧数为 0。N-03 有 4 组**非连续**重复内容（如 f-000001 / f-000005 / f-000011 画面相同），均相隔数秒且发生在关闭重开回到同一列表画面时（buggy 数据回退导致真实页面画面相同），不是等待期重复帧，也未补造。
- **实况页显示与徽标**（`logs/wb-dom.json`，采样间隔 80 ms，共 407 个样本；`wb-analysis.json` `r2`）：
  - `#snapshot-badge`：页面加载后约 80–108 ms 首次可见为“步骤快照”（`badge badge-snapshot`）；首个 `frame` 到达后于墙钟 1797938520608–1797938520655（约实时+窗口样本后 245 ms）切为 **“活动画面”**（`badge badge-activity`）；此后至结束 **0 次回退**为步骤快照。
  - **30/30 个 `frame` 事件都被实况页按顺序真实显示**：N-01 10/10、N-02 8/8、N-03 12/12；显示序列的 `data-frame-ts` 与事件 `data.ts_ms` 集合完全一致、顺序一致（`displayed_ts_match_events = true`、`order_matches_events = true`）；每个窗口 `<img>` 的 `data-frame-interval-ms` 与相邻采集时刻差逐一相等（10/10、8/8、12/12 校验 ok）；`src` 均指向 `/runs/r-20261222T112158Z-97db/live/frames/<case>/f-*.jpg` 且加载完成（`naturalWidth=1280`、`visible=true`）。
  - **客户端显示延迟**（显示提交时 `Date.now() − data.frame.ts_ms`，来自页面 `data-frame-display-latency-ms` 与 DOM 观察器独立采样互相核对）：N-01 attr min 9 / p50 33.5 / p90 103 / max 104 ms（观察器 10–106 ms）；N-02 6 / 69.5 / 85 / 87 ms（观察器 7–88 ms）；N-03 4 / 57.5 / 86 / 97 ms（观察器 4–100 ms）。
  - **最近命中对齐**：10 次命中后窗口/图片的 `data-last-hit-ts` 均等于对应 action 的 `hit.ts_ms`（10/10），写入墙钟晚于 action 事件 178–303 ms；每次命中前 88–273 ms 有一帧真实采集（动作进行中的源画面），命中后下一次源变化的第一帧也已显示并带延迟（如 N-01 第 4 步保存后下一次帧为 step 5 点击，间隔 1859 ms；N-02 第 4 步采购后下一帧 1157 ms）。
  - **画面不空白**：首个活动帧出现后所有窗口采样 `imgVisible/complete/naturalWidth>0` 均成立，空白违规 **0**；N-03 关闭占位（“应用已关闭/等待重新打开”）17 个采样，占位期间不显示空帧。窗口画面在观测事件到达时如实切到对应步骤快照（`/evidence/...`；单窗采样计数中 activity_frame 为 N-01 31 / N-02 30 / N-03 36，step_snapshot 为 371 / 373 / 351 个样本），活动帧与步骤快照都来自真实文件，不补造中间帧；徽标在运行收到 frame 后保持“活动画面”。
  - **轨迹抽屉**（`visual/wb-live/wb-live-trace-1440.png`）：N-01 轨迹共 127 行，其中 **10 条**“活动帧 #n · 采集 +x.xxs · 间隔 Nms”与 N-01 的 10 个 `frame` 事件一一对应（如 `活动帧 #1 · 采集 +2.71s · 间隔 0ms`、`#2 +3.54s · 间隔 832ms` … `#10 +10.80s · 间隔 2346ms`），10 个“打开活动画面”原图链接指向 `live/frames/N-01/f-000001..10.jpg`。
- 录屏 `visual/wb-live/wb-live-1440.webm`（原速 1440×900，墙钟 34.31s，含完整运行 30.96s 及结束态交互）与关键帧截图（`wb-badge-snapshot-early.png`、`wb-badge-activity-first.png`、`wb-frame-*.png`、`wb-step-snapshot-after-frame-*.png`、`wb-closed-01.png`、`wb-verdict-pending-01.png`、`wb-live-end-1440.png`）见 §3。

### 2.3 R3 · PASS：官网取景跟随标题输入

- 采集对象：候选 `7b0cb98` 的 `tapjury serve`（默认旧固定样例 `t019-replay-source4`，用于验证 T-050 取景逻辑；B 后新样例见 §2.4），脚本 `.tapjury/t054/scripts/capture_site_pre.py`，数据 `.tapjury/t054/logs/site-pre.json`。
- 三档均在样例回放 N-01 **第 2 步“在「标题」输入：出门清单”**（页面加载后约 4.5s；样例时间约 1.0–1.9s）抓取 `visual/site/hero-title-step-{1440,1280,390}.png`：
  - `cropMode=target`、`cropViewport=1280x800`、`step=2`、`src=.../N-01/step-0002.png`；真实落点 (800, 145) 的 `data-x/data-y` 未改写，箭尖在取景框内；
  - 目标框 (455, 126, 1145, 164) 与完整“Mia”姓名标签均在取景框内；可见视口覆盖目标框：1440 `[415.0, 0.0, 1185.0, 454.3]`、1280 `[415.0, 0.0, 1185.0, 429.4]`、390 `[415.0, 9.0, 1185.0, 335.6]`（均为局部裁切、非整帧）；几何核对 11 项全 true；三档 0 console/page error、0 失败请求；390 无横向溢出（scrollWidth 390）。
  - 截图目视：1440/1280/390 均可见标题框、文本“出门清单”、蓝色聚焦框/箭尖与完整“Mia”标签。
- 首屏 1440/1280/390（`visual/site/site-{1440,1280,390}-first.png`）与证据段（`site-evidence-*.png`）正常；原速 1440×900 官网全流程录屏 `visual/site/homepage-flow-1440.webm`（WebM 容器 18.04s，1440×900，未剪辑未加速）覆盖搭建（0–3.5s，`homepage-flow-t1-build-1440.png`）→ 交接样例（3.5s，`homepage-flow-t2-handover-1440.png`）→ 样例回放（`homepage-flow-t3-sample-1440.png`）→ 滚动证据/问题/Skill 段（`site-evidence-1440.png`、`site-issue-1440.png`、`site-skill-1440.png`）；0 错误。该录屏使用旧 t019 样例；新样例官网复拍待 TJReport 更新链接/文案（F-01）。

### 2.4 R4 · PASS（样例重建完成；F-01 待 TJReport 更新官网链接与测试）

- 新固定样例来源即 T-054-WB 真实运行 `r-20261222T112158Z-97db`（`.tapjury/t054/runs/r-20261222T112158Z-97db`），由 `.tapjury/t054/scripts/rebuild_sample.py` 复制，排除 `browser/**`；统计见 `.tapjury/t054/logs/rebuild-sample.json`：
  - 文件 **68** 个（67 个工件 + `README.md`），共 1,481,393 bytes（约 1.4 MiB）；`plan.json`、`run.json`、`verdicts.json`、`report.json`、`report.md`、`sessions/**`（3 case × 2 = 6 文件）、`evidence/**`（25 张 PNG，680,424 bytes）、`live/events.jsonl`（116 条，42,074 bytes）、`live/frames/<case>/*.jpg`（30 张真实 JPEG，669,362 bytes；N-01 10 / N-02 8 / N-03 12）；无 `browser/**`；帧总量 0.67 MB < 20 MB，**完整保留未裁剪**。
  - 校验：`run.json.model_mode == "deepseek"` ✓；`report.json.runtime.model_mode == "deepseek"` ✓（`executor=local-chrome`）；带非空 `moves` 的动作 **16 / 24**（194 个移动采样）> 0 ✓；`frame` 事件 **30** > 0 ✓；`seq` 1–116 连续 ✓；30 个 `frame` 事件引用的帧文件全部存在（缺失 0）✓；`live/events.jsonl` 无 `thought` ✓。
  - 脱敏扫描（13 个文本工件含 README）：主目录绝对路径前缀 0、邮箱 0、`sk-` 0、`Bearer` 0、环境令牌字面量命中文件 0；保留合成样例数据（《读书会》《出门清单》《采购》《行程》等）。
  - 结果摘要：N-01 PASS、N-02 PASS、N-03 FAIL（操作者 blocked，判定 FAIL）；`counts` 3/3/3/2/1/0/0；`I-01` P0 `data_loss`“笔记保存后关闭重开数据回退”，证据 E08/E09/E11；`U-01` 体验观察 1 条；新样例关键帧为**第 7 步 +11s 保存 → 第 8 步 +12s 关闭 → 第 9 步 +13s 重开**，差异 **北门 → 东门**，证据 `evidence/N-03/step-0000.png`（E08）、`step-0007.png`（E09/E10）、`step-0009.png`（E11）。`samples/replay-demo/README.md` 已更新真实来源 `run_id`、时间、模型 `deepseek`、moves/帧统计、脱敏说明与新关键帧对照，不再使用旧 t019 描述。
- **新样例直接可用性（B 后，干净 `runs-dir` 的 `tapjury serve`；`logs/new-sample.json`、`logs/new-sample-moves.json`）**：
  - `GET /api/runs` 唯一 `source:"replay"` 条目为新 `run_id`，`has_live=true`、`has_report=true`；`POST /api/runs/<id>/retest` → **400 `replay_not_retestable`**；`POST /stop` → **404 `run_not_found`**；`evidence/N-03/step-0007.png`、`step-0009.png`、`live/frames/N-01/f-000001.jpg` 均 200（JPEG `image/jpeg`）。
  - `/live/r-20261222T112158Z-97db?replay=1`（`visual/new-sample/new-sample-replay-live-1440.png`）：回放徽标、“活动画面”徽标、116/116 事件、滑块 max=115、三窗 10/8/12 帧计数、终局 PASS/PASS/FAIL、0 console/page error、0 失败请求。
  - `/report/r-20261222T112158Z-97db`（`visual/report/new-sample-report-1440.png`、`new-sample-report-keyframes-1440.png`、`new-sample-report-keyframes-390.png`）：运行时“本地隔离 Chrome · DeepSeek”、PASS 2 / FAIL 1 / BLOCKED 0、关键帧“第 7 步 +11s 保存 → 第 8 步 +12s 关闭 → 第 9 步 +13s 重开”“变化 北门 → 东门”，E09/E11 截图加载正常（1280），0 错误。
  - 官网 `/`（`visual/new-sample/new-sample-site-1440.png`、`new-sample-site-moves-1440.png`、`new-sample-site-evidence-1440.png`）：样例回放动态使用新 `run_id`（链接 `/live/r-20261222T112158Z-97db?replay=1`、`/report/r-20261222T112158Z-97db`、`/report/...#issues-section`），徽标“活动画面”，时长 17.32s；N-01 第 1 步“活动画面 · 第 1 步 · 点击「新建笔记」”指针 Mia 真实移动（`data-x` 593.4→266.5），N-03 同步“活动画面 · 第 1 步 · 在「正文」输入…”，证明新样例 moves 在官网生效。
- **F-01（不自行修复，见 §5）**：`web/site/index.html` 仍硬编码旧样例证据 `samples/replay-demo/evidence/N-03/step-0002.png` 与 `step-0014.png`、旧文案“保存后 · E13 · +03 秒”“重开后 · E14 · +17 秒”与旧回退 id `t019-replay-source4`。新样例 N-03 仅到第 12 步，**`step-0014.png` 不存在（404）**，官网证据段右图空白并触发红字“样例暂不可用 · 重试”、1 条 console 404；`step-0002.png` 虽存在且与新样例 `step-0007.png` 字节相同（首次保存反馈，北门+已保存），正式关键帧应改用 `step-0007.png` / `step-0009.png`（E09/E11，+11s/+13s）。此项属 TJReport 更新范围（本任务不改 `web/`/测试）。

### 2.5 R5 · PASS：就绪后清除旧拦截提示

- 采集：候选前端 + `StubServer`（`MODEL_SETTINGS_STUB_JS` 模拟模型状态，非真实模型连接），脚本 `.tapjury/t054/scripts/capture_r5_r8.py`，数据 `logs/r5-r8.json`。
- 1440 与 390：未就绪点击“开始测试”→ 门控提示“尚未开始：请先在“模型设置”中完成并验证测试用户模型；已保留网址、目标和 3 人设置。”且 `#tj-model-settings-status` 为“待配置”；模型就绪后顶栏“本次已就绪”，提示改为“**模型已就绪。网址和 3 人设置已保留，可开始规划。**”，旧“请先在”措辞不再出现；网址 `http://127.0.0.1:8765/` 与“3 人”保留；`POST /api/analyze` 0 次、`POST /api/runs` 0 次（不自动提交）；0 console/page error、0 失败响应。截图 `visual/model-settings/r5-gate-1440.png`、`r5-gate-390.png`、`r5-ready-1440.png`、`r5-ready-390.png`。

### 2.6 R6 · PASS：聚焦/缩放右栏完整短名

- T-054-WB 运行中（聚焦 N-01、再点“原尺寸”，`visual/wb-live/wb-live-focus-1440.png`、`wb-live-zoom-1440.png`；结束态 `wb-live-focus-ended-1440.png`）：
  - 右栏两窗首行均保留编号与完整短名 `.win-name-short` = **“阿迅”**（N-02）/ **“小岚”**（N-03），`.win-name-role` 在下一行 = “高频用户”/“回访者”；`shortFits=true`、`hasEllipsis=false`，无“…”；编号徽标“02”/“03”保留。
  - 放大态（`zoomed=true`，按钮“适配画面”）右栏仍完整；总览可恢复三窗；0 页面错误。

### 2.7 R7 · PASS：“操作结束”与“未验证：…”措辞

- 短运行 `r-20261222T112458Z-c9a2`（plan.stop.json，真实 DeepSeek）：点击“停止阿迅” → 提示“已请求停止 阿迅”；核验前 S-02 显示“操作已停，正在核验 / 点击「采购 茶叶」 · 已停止”，无“受阻”。
- 结束态（`visual/stop/stop-end-1440.png`）：
  - S-01：**“第 6 步 操作结束”** + “✓ 通过 PASS”，无“完成”字样（`has_操作结束=true`、`has_完成=false`）。
  - S-02：**“第 4 步 点击「采购 茶叶」 · 未验证：purchase_edit：未观察到…”** + “⏸ 阻塞 BLOCKED”（`has_未验证=true`、`blocked_badge=true`）；顶栏“阻塞 1”与 1 个 BLOCKED 徽标一致；全页无“受阻”。
  - 说明（O-1）：S-02 长文本在底栏以单行省略号显示，但完整文本在 DOM 与 `actionEl.title` 中可见（`.tapjury/t054/logs/stop-live.json` 的 `final_texts`），不影响措辞修复判定。
- 另见 W-B 主运行：N-01/N-02 结束动作显示“操作结束”，N-03 操作者 blocked 显示“操作已停”（`visual/wb-live/wb-live-end-1440.png`），不再出现“完成”与“阻塞 BLOCKED”混排的旧措辞。

### 2.8 R8 · PASS：计划预览标题完整落在导航下方

- 采集同 R5（StubServer / 默认 analyze 假结果；`logs/r5-r8.json`），三档 `visual/model-settings/r8-plan-preview-{1440,1280,390}.png` 与 `r8-plan-title-scroll-{1440,390}.png`：
  - 初始进入预览：headerBottom / titleTop / titleBottom（px）= 1440 `69 / 137 / 177`、1280 `61 / 129 / 169`、390 `57 / 113 / 153`（标题均在顶栏下方 ≥4px 且完整在视口内）；
  - `#plan-title.scrollIntoView({block:'start'})` 后：titleTop = 88 / 80 / 72，仍 ≥ headerBottom+4；`#plan-mode` 与 `#plan-summary` 顶边均在顶栏下方；
  - 文本保留“确认测试范围”“执行位置：本地隔离 Chrome · 拟使用模型：DeepSeek”“目标 本地笔记 · 计划让 3 名 AI 用户试用 · 已选必测 3 项 · 探索 1 项 · 默认仅使用测试数据。”；0 错误。

## 3. 视觉材料（`.tapjury/t054/visual/`，全部真实 Chrome 采集）

完整清单与逐图观察见 `.tapjury/t054/visual/README.md`（本地忽略）；此处为索引：

- `visual/wb-live/`：`wb-live-1440.webm`（T-054-WB 原速录屏 34.31s）；`wb-badge-snapshot-early.png`（初始步骤快照）→ `wb-badge-activity-first.png`（切活动画面）；`wb-frame-*.png`（真实活动帧显示）；`wb-step-snapshot-after-frame-*.png`（观测步骤快照画面）；`ripple-sheet-N-02-s4.png`（点击《采购》单次涟漪 4x 抽帧）、`ripple-sheet-N-01-s4-zoom.png`（点击保存单次涟漪 4x 抽帧）、`wb-ripple-*.png`；`wb-closed-01.png`（关闭占位）；`wb-verdict-pending-01.png`（正在核验）；`wb-live-focus-1440.png` / `wb-live-zoom-1440.png`（右栏完整短名）；`wb-live-end-1440.png`（终局判定）；`wb-live-trace-1440.png`（活动帧轨迹）；`wb-live-t02..t12.png`（时间线抽帧）。
- `visual/site/`：`site-{1440,1280,390}-first.png`、`hero-title-step-{1440,1280,390}.png`（R3）、`homepage-flow-1440.webm` 及 `homepage-flow-t1..t3-*.png`、`site-evidence-{1440,1280,390}.png`、`site-issue-1440.png`、`site-skill-1440.png`（使用旧 t019 样例）。
- `visual/model-settings/`：R5 `r5-gate-*`、`r5-ready-{1440,390}.png`；R8 `r8-plan-preview-{1440,1280,390}.png`、`r8-plan-title-scroll-{1440,390}.png`（StubServer 桩端点，前端状态截图）。
- `visual/stop/`：`stop-before-1440.png`、`stop-after-click-1440.png`、`stop-verdict-pending-01.png`、`stop-end-1440.png`（R7）。
- `visual/report/`：`new-sample-report-1440.png`、`new-sample-report-keyframes-{1440,390}.png`（T-054-WB 报告与关键帧）。
- `visual/new-sample/`：`new-sample-site-1440.png`、`new-sample-site-moves-1440.png`、`new-sample-site-evidence-1440.png`、`new-sample-replay-live-1440.png`（B 后新样例直接可用性与 F-01 现象）。

## 4. 全量回归

- **候选基线（替换 `samples/replay-demo` 之前）**：`TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → **`908 passed, 5 skipped in 221.85s (0:03:41)`**，`EXIT=0`（`.tapjury/t054/logs/pytest-baseline.log`）；5 项 skip 为既有 live 门控与真实 Jev 缺凭据项（同 T-047 记录，本轮未逐项展开）。候选 `7b0cb98` 基线全绿。
- **替换固定样例之后（最终工作树）**：`TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → **`18 failed, 890 passed, 5 skipped in 210.99s (0:03:30)`**，`EXIT=1`（`.tapjury/t054/logs/pytest-final.log`）。18 项失败**全部**来自测试仍按旧样例 `t019-replay-source4`（无 moves、无 user_short_name、存在 `step-0014.png`）断言，不是候选代码回归（基线同一候选 908 全绿），明细：

| 失败测试 | 直接原因（旧样例耦合） |
| --- | --- |
| `tests/report/test_identity_display.py::test_old_report_markdown_falls_back_to_shared_resolution` | 断言样例 `report.json` 的 case 不含 `user_short_name/user_role`；新真实报告包含（T-047 起报告已带短名/角色）。 |
| `tests/report/test_web_browser_smoke.py::test_report_identity_short_names_roles_and_legacy_fallback_real_chrome` | 同上（读固定样例 `report.json` 作为“旧报告”夹具）。 |
| `test_site_v2_demo_controls_sample_frames_and_error_state_real_chrome` | 断言样例质量徽标为“步骤快照”；新样例含 moves，按站点逻辑显示“活动画面”。 |
| `test_site_v2_sample_unavailable_never_uses_visitor_run_real_chrome` | 断言 `#sample-error` 隐藏；硬编码 `step-0014.png` 404 使新样例进入错误提示。 |
| `test_site_v2_scroll_sections_final_states_evidence_and_issue_real_chrome` | 断言证据图 URL 为 `/runs/t019-replay-source4/...`；现为 `/runs/r-20261222T112158Z-97db/...`（且 `step-0014.png` 不存在）。 |
| `test_site_v2_frame_crop_pointer_label_bounds_and_mobile_evidence_real_chrome` | 断言旧样例 `/runs/t019-replay-source4/evidence/N-01/step-0004.png` 等路径。 |
| `test_site_v2_sample_moves_dynamic_pointer_path_and_snapshot_fallback_real_chrome` | 同上（旧样例路径/旧时间轴；末尾还断言固定样例仍为无 moves“步骤快照”）。 |
| `test_site_v2_sample_crop_follows_target_title_tag_and_steps_three_viewports_real_chrome` | 按旧样例步骤 1–4 文本/图断言（如“步骤快照 · 第 1 步 · 点击「新建笔记」”）；新样例第 1 步带 moves 显示“活动画面”，时间轴与步骤资源不同。 |
| `test_site_v2_hero_sample_autoplay_title_step_crop_follows_target_real_chrome` | 硬编码旧样例 N-01 第 2 步落点 (800,145)；新样例时间轴/步骤画面不同（实测指针在 (264.5, …)）。 |
| 其余 9 项：`test_site_v2_hero_interactive_immediately_and_decoration_non_interactive_real_chrome`、`test_site_v2_focus_pauses_sample_and_reduced_motion_shows_final_real_chrome`、`test_site_v2_model_settings_gating_analyze_plan_and_confirm_real_chrome`、`test_site_v2_viewports_no_overflow_and_mobile_thumb_selection_real_chrome`、`test_site_v2_fast_scroll_and_background_pause_real_chrome`、`test_site_v2_demo_handoff_single_label_placeholders_and_ordered_start_real_chrome`、`test_site_v2_sample_crop_falls_back_to_full_frame_without_moving_pointer_real_chrome`、`test_site_v2_model_gate_notice_clears_when_ready_and_restores_on_disconnect_real_chrome`、`test_site_v2_plan_preview_title_below_sticky_header_three_viewports_real_chrome` | 均在末尾 `assert_clean` 失败：`console errors: ['Failed to load resource: ... 404 (Not Found)']`；来源唯一为旧硬编码 `evidence/N-03/step-0014.png` 404，其自身行为断言在失败前均通过。 |

- **单跑复测**：上述 18 项以同一候选/新样例单跑复测结果：**`18 failed in 32.69s`，`EXIT=1`**（`.tapjury/t054/logs/pytest-final-failures-retest.log`，18 项 FAILED 列表与全量一致）。失败可复现，原因与全量一致，均为 F-01 的样例-站点/测试耦合，不涉及候选 `7b0cb98` 代码改动。
- 说明：本任务不允许修改 `web/**` 与 `tests/**`；修复 F-01（官网链接/文案/测试同步）属 TJReport 更新范围，更新后应重跑全量并复拍官网新样例首屏/流程与证据段。

## 5. 缺陷清单

| 编号 | 级别 / 归属 | 现象与证据 | 期望 |
| --- | --- | --- | --- |
| **F-01** | 阻断官网 R4 最终签收（非候选代码回归）/ TJReport | T-054 按任务重建 `samples/replay-demo` 为新 `run_id = r-20261222T112158Z-97db` 后，`web/site/index.html` 仍硬编码旧样例证据路径 `samples/replay-demo/evidence/N-03/step-0002.png`、`step-0014.png` 与旧文案“保存后 · E13 · +03 秒”“重开后 · E14 · +17 秒”，HTML/JS 仍含回退 id `t019-replay-source4`。新样例 N-03 仅到第 12 步，`step-0014.png` 不存在 → 官网证据段右图 404（空白），触发 `onSampleImageError`：首屏与证据段出现“样例暂不可用 · 重试”，并有 1 条 console 404（`visual/new-sample/new-sample-site-1440.png`、`new-sample-site-evidence-1440.png`、`logs/new-sample.json`）；同时 18 个旧样例耦合测试失败（§4）。样例自身回放/报告正常：`/live/...?replay=1`、`/report/...` 均 0 错误，官网样例回放动态使用新 `run_id` 且 moves/活动画面生效（`new-sample-site-moves-1440.png`）。 | TJReport 更新 `web/site/index.html` 及测试：证据链接改为新关键帧 `evidence/N-03/step-0007.png`（保存后，E09/E10）与 `evidence/N-03/step-0009.png`（重开后，E11），文案改“保存后 · E09 · +11 秒”“重开后 · E11 · +13 秒”（与 `report.json` 一致），回退 id/链接与 `samples/replay-demo` 新 run 对齐；测试改用新样例断言（含 `qualityBadge` 活动画面、moves 时间轴、真实短名/角色报告字段）；更新后在候选上重拍官网 1440/1280/390 首屏、完整 homepage-flow 与证据段。 |

- 非缺陷观察：
  - **O-1**：停止运行 S-02 的底栏动作文本因宽度以省略号截断（`visual/stop/stop-end-1440.png`），但完整“未验证：…”文本在 DOM 与 `title` 属性中（`logs/stop-live.json`），未影响 R7 语义。
  - **O-2**：W-B 实况页徽标在收到首个 `frame` 后常驻“活动画面”；窗口在观测事件到达时显示对应步骤快照、新 `frame` 到达后再切活动帧（单窗采样 activity_frame 30–36、step_snapshot 351–373）。这是 T-049 契约下“有真实 frame 的历史即标活动画面、观测步骤图照常显示”的行为，不补造帧。
  - **O-3**：N-03 4 组非连续帧内容相同（帧文件哈希相同，如 f-000001/f-000005/f-000011）来自 buggy 应用关闭重开后回到同一列表画面（真实画面相同）；同内容去重按契约只与上一帧比较，相邻重复为 0，等待期无重复帧。
  - **O-4**：R5/R8 视觉材料使用测试桩模型/analyze 端点（仅验证候选前端状态与布局，不声称真实模型连接）；真实 DeepSeek 连接已在 T-030R B5/B6 与 T-047 记录。

## 6. 未测项 / 边界

| 项 | 状态 | 原因 / 恢复条件 |
| --- | --- | --- |
| Jev 真实连接与动作调用 | **BLOCKED / 未实测** | 本机无 Jev 授权凭据；仅单元/桩覆盖（`TAPJURY_LIVE_TESTS=1` 门控的 Jev 用例缺凭据 skip）。 |
| Codex / Claude Code / DeepSeek Harness 真实宿主会话 | **BLOCKED / 未实测** | 本机无宿主可执行文件/真实会话；不互相替代、不用 CLI 冒充。 |
| 官网新固定样例最终复拍 | **待 TJReport 更新后** | 需先修复 F-01（证据链接/文案/测试）；本任务不改 `web/**`/测试。已记录 B 后直接可用性（§2.4 与 `visual/new-sample/`）。 |
| 桌面 App / Android / iOS 真机 | **未实测** | 本机无真机/驱动；结果不扩展至移动与桌面平台。 |
| 录屏帧率与源页面刷新率 | 说明 | 录屏为 Playwright 25fps 原速录屏，仅作视觉佐证；源页面连续画面与采集时刻以 CDP `frame` 事件/真实 JPEG 文件/DOM 时序为准。 |

## 7. 复现命令摘要

```bash
# 候选核对
git status --short && git rev-parse HEAD && git merge --ff-only main

# 基线全量（替换样例前）
TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q

# T-054-WB：真实三用户 notes-app buggy 实况 + 原速录屏 + DOM 时序采样（内部自启 8765/8790 并在结束停止）
TAPJURY_HEADLESS=1 ~/.local/bin/uv run python .tapjury/t054/scripts/run_wb.py
~/.local/bin/uv run python .tapjury/t054/scripts/analyze_wb.py
TAPJURY_HEADLESS=1 ~/.local/bin/uv run python .tapjury/t054/scripts/extract_ripple_frames.py

# 停止短运行（R7）
TAPJURY_HEADLESS=1 ~/.local/bin/uv run python .tapjury/t054/scripts/run_stop.py

# 官网（旧样例）R3 三档首屏 + 标题步骤 + 全流程录屏；R5/R8（桩端点）
TAPJURY_HEADLESS=1 ~/.local/bin/uv run python .tapjury/t054/scripts/capture_site_pre.py
TAPJURY_HEADLESS=1 ~/.local/bin/uv run python .tapjury/t054/scripts/capture_r5_r8.py

# 从 T-054-WB 真实运行重建 samples/replay-demo 并校验
~/.local/bin/uv run python .tapjury/t054/scripts/rebuild_sample.py r-20261222T112158Z-97db
TAPJURY_HEADLESS=1 ~/.local/bin/uv run python .tapjury/t054/scripts/check_new_sample.py

# 替换样例后全量回归 + 失败项单跑复测
TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q
grep '^FAILED ' .tapjury/t054/logs/pytest-final.log | sed 's/^FAILED //' | xargs env TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q
```

## 8. 结论

- 候选 `7b0cb980c5b49914707dff70f53b570013c232ba` 的 T-030R 阻断项复验：**R1 PASS、R2 PASS、R3 PASS、R4 样例重建 PASS（新 run_id `r-20261222T112158Z-97db`，含 16 个带 moves 动作/194 移动采样、30 个真实活动帧与 frame 事件、脱敏扫描 0 命中）**；非阻断项 **R5 PASS、R6 PASS、R7 PASS、R8 PASS**。
- 全量回归：候选基线 **908 passed, 5 skipped** 全绿；替换固定样例后 **18 failed, 890 passed, 5 skipped**，18 项全部为 F-01（官网硬编码旧样例 `step-0014.png`/旧文案/旧 run_id，以及测试按旧样例断言）所致，非候选代码回归；单跑复测结果见 §4。
- 遗留：F-01 需 TJReport 更新官网证据链接/文案与相关测试后，在候选上重拍官网新样例首屏、完整流程与证据段并重跑全量；Jev 真实调用与三宿主真实会话仍 BLOCKED；所有自启服务（notes-app 8765、`tapjury serve` 8790）已停止，端口无残留监听。
