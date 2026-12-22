# T-061（TJQA 执行 worker）：R9/R10 实测 + 新固定样例 `samples/replay-demo`（候选 `ef5288bbe8c2245565f4b88f820b1e55809b79e0`）

## 0. 文档性质与边界

- 本文件是 TJQA 执行 worker T-061 的验收记录，对象为候选 `ef5288bbe8c2245565f4b88f820b1e55809b79e0`（main；分支 `role/tjqa`）。覆盖：A. 真实三用户 notes-app buggy 运行 T-061-WB，R9/R10 实测及 R1/R2/R6/R7 非回归核对；B. 以该真实运行工件重建固定样例 `samples/replay-demo/**`；C. 全量回归、视觉材料与缺陷清单。
- 后续状态：F-02 已由 T-063 关闭（官网/测试已联动新样例）；F-01 由 T-062 修复并经 T-066（B-01 回修：活动帧停留后 observation 快照接替）完善，最终以最新候选上的 QA/Review 验收为准。
- 真实 Google Chrome 159.0.8154.113（`channel="chrome"`、无头、`TAPJURY_HEADLESS=1`，1440×900 原速录屏）与真实 DeepSeek 模型 `deepseek-chat`（凭据仅由进程环境注入，**未打印、未写入任何文件/日志/截图**；`.tapjury/t061/**` 文本文件与本文件对本轮环境令牌字面量扫描命中 0）。Jev 真实调用与三宿主真实会话仍如实标为 **BLOCKED**（本机无凭据/宿主），未用替身冒充。
- 允许写入范围内只改：`samples/replay-demo/**`（重新生成固定样例）、新增本文件；全部脚本、日志、截图、录屏、运行产物位于 `.tapjury/t061/**`（gitignored，不提交）。未修改任何生产代码、`web/**`、测试或根配置；发现缺陷只记录（F-01、F-02），不自行修复；仅本地提交，不推送。
- **真实运行次数说明**：本轮为校准录屏/DOM 采集先后执行 3 次真实三用户 T-061-WB 运行：`r-20261222T123345Z-020a`（首次，聚焦触发条件未满足）、`r-20261222T123532Z-5986`（第二次，聚焦/缩放触发过早，与 N-01 第 4 步保存动画重叠）、`r-20261222T123852Z-b13f`（第三次，规范 T-061-WB：聚焦/缩放在 16.72–17.64 s 执行，N-01 的输入/保存/切换均在稳定三窗阶段完成）。**前两次仅用于脚本校验**（归档 `.tapjury/t061/analyses/run1/`、`run2/`），**本文件的全部数据、新样例 `samples/replay-demo/`、关键帧与视觉材料均来自第三次规范运行 `r-20261222T123852Z-b13f`**。

## 1. 候选、环境与运行约定

| 项 | 实测值 |
| --- | --- |
| 候选 SHA | `ef5288bbe8c2245565f4b88f820b1e55809b79e0`（开始前 `git status` 干净，`git rev-parse HEAD` 与 `main` 一致；`git merge --ff-only main` 输出 `Already up to date.`） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不推送） |
| 执行日期 | 2026-12-22（本地 20:33–20:55 UTC+8） |
| 运行时 | Python 3.12（`~/.local/bin/uv`）；Playwright 真实 Chrome 159.0.8154.113 无头 |
| 真实模型 | DeepSeek `deepseek-chat`（环境注入；`run.json.model_mode = "deepseek"`、`report.json.runtime = {"executor":"local-chrome","model_mode":"deepseek"}`；实况页“实际模式：本地隔离 Chrome · DeepSeek”） |
| T-061-WB 运行 | `run_id = r-20261222T123852Z-b13f`（自动生成）；退出码 **1**（N-03 FAIL，符合 buggy 基线），耗时 31.35 s，首链接 0.33 s；N-01 PASS / N-02 PASS / N-03 FAIL；`counts` 3/3/3/2/1/0/0；1 项 P0 `I-01` `data_loss`“笔记保存后重开应用丢失最新修改，回退为旧地点”（N-03 / U3，证据 E08/E09/E10）；`ux_findings` 空；`scope.explore` E-01 `selected=false` |
| 录屏 | `.tapjury/t061/recordings/wb-live-1440.webm`（1440×900，25 fps，WebM 容器 35.0 s；页面创建至关闭墙钟 36.13 s；原速、未剪辑未加速；含 0–16.7 s 三窗同屏、16.72–17.64 s 聚焦/缩放切换、终局与结束交互） |
| 服务端口（仅回环） | notes-app buggy 8765；`tapjury serve` 8790；三阶段结束均已停止并核对 `ports_closed = {8765: true, 8790: true}` |
| 产物 | `.tapjury/t061/{scripts,logs,screens,recordings,runs,analyses,visual,tmp}`；`samples/replay-demo/**`（65 文件，1,388,048 bytes ≈ 1.32 MiB）；本文件 |

## 2. 逐项结论表

| 编号 / 项 | 结论 | 证据与数值 |
| --- | --- | --- |
| **A.1 事件顺序（T-058：`action → frames → observation`）** | **PASS** | 15/15 含 `moves` 的 click/fill 动作满足 `action.seq < 该动作期间采集的每个 frame.seq < 对应 observation.seq`；`frame.data.ts_ms` 为真实采集时刻（早于动作事件 `ts_ms` 87–385 ms）；`seq` 1–109 连续、无 `thought`。见 §3 |
| **A.2 R9 实况显示顺序** | **PASS** | 15/15 含 `moves` 动作：移动期间 DOM/画面保持操作前状态（提前显示违规 0），命中/聚焦各恰 1 次，结果在反馈后 +2–5 ms（DOM 变更）/+11–20 ms（rAF 可见）才显示；N-01 输入标题/保存/切换笔记逐项毫秒级对照与录屏抽帧一致。见 §4 |
| **A.3 R10 回放底栏去重** | **PASS** | 新样例 `/live/<id>?replay=1`：桌面 1440 多次 seek（7→79→116→7→116→结束）+ 重播中/暂停/终点 + 390 视口 7/79/116/结束；`#user-switch .user-btn` 恒为 3、`aria-pressed=true` ≤1、`#mobile-strip .thumb` 恒为 3、无重复按钮。见 §5 |
| **A.4 R1 单涟漪** | **PASS** | 9 次点击命中各 1 个 `.ripple` 节点、1 次 `lj-ripple` `animationstart`；无重复/额外涟漪；节点 227–328 ms 后出现（= 对应移动动画结束时）；窗口重挂 3 加/0 删。见 §6.1 |
| **A.4 R2 活动画面/帧序号/时序** | **采集/轨迹/时序 PASS；实况可见活动画面 FAIL（F-01 回归）** | 29 个 `frame` 事件/29 张真实 JPEG（1280×800，628,746 bytes）、逐窗有序、间隔/去重/等待静止/终局间隔/轨迹 10 行均正常，徽标“步骤快照→活动画面”且无回退、无白屏；**但实况页 4/29 个活动帧仅显示 1 ms 即被 observation 快照覆盖，40 ms DOM 采样只见到步骤快照**（N-01 1/10、N-02 1/8、N-03 2/11，全部 1 ms），活动帧在实况中实际不可见。见 §6.2 与 F-01 |
| **A.4 R6 短名/聚焦缩放** | **PASS** | 运行中 16.72–17.64 s 聚焦 N-01、切“原尺寸”再恢复三窗；右栏 N-02“阿迅”/N-03“小岚”完整短名、角色下一行、`shortFits=true`、`hasEllipsis=false`、编号保留。见 §6.3 |
| **A.4 R7/判定态** | **PASS** | 终局 N-01/N-02“操作结束”+PASS、N-03“操作已停”+FAIL；页面无“受阻”（`bodyHasBlocked=false`）；顶栏“已验证 3/3 · 已发现问题 1 · 阻塞 0”；运行时“本地隔离 Chrome · DeepSeek”。见 §6.4 |
| **B 新样例重建（真实工件）** | **PASS** | `r-20261222T123852Z-b13f`；109 条事件（`action` 22 / `frame` 29 / `observation` 25 / `status` 25 等），15 个带 moves 动作（181 采样）、29 帧（N-01 10 / N-02 8 / N-03 11）、23 证据 PNG、6 会话文件；无 `browser/**`；脱敏扫描 13 个文本工件（含 README）命中全 0；模型 `deepseek`；`action.seq < frame.seq < observation.seq` 15/15。见 §7 |
| **B 新样例 serve 验证** | **PASS**（`/live/<new>?replay=1` 回放 R9 正确、R10 无重复；`/report/<new>` 正常；`/api/runs` 回放条目为新 `run_id`、retest 400、stop 404） | 回放 R9：保存（涟漪后 +20 ms 活动帧 / +165 ms 快照）、输入标题（聚焦后 +17 ms 活动帧 / +141 ms 快照），无提前显示；报告运行时“本地隔离 Chrome · DeepSeek”、关键帧“第 7 步 +15s 保存 → 第 8 步 +16s 关闭 → 第 9 步 +17s 重开”“变化 北门 → 东门”。见 §7.3 |
| **B 官网联动（旧引用）** | **非阻断联动项（F-02，待 T-062）** | 新样例证据文件名仍为 `step-0007.png`/`step-0009.png`，官网首页样例/证据段在真实 serve 下可正常加载（0 console/page error、0 失败请求、图片 1280、链接动态指向新 `run_id`）；但 `web/site/index.html` 静态文案仍为旧 `E09 · +11 秒`/`E11 · +13 秒`，与真实报告 E09/+15s、E10/+17s 不一致；旧 `run_id` 耦合测试失败清单见 §8 与 F-02 |
| **C 全量 pytest** | 基线（替换样例前）**922 passed, 5 skipped**，`EXIT=0`；替换样例后见 §8（全部为旧样例/官网引用耦合，单列供 T-062） | 见 §8 |

## 3. A.1 事件顺序（T-058）证据

来源：`.tapjury/t061/runs/r-20261222T123852Z-b13f/live/events.jsonl`，分析见 `.tapjury/t061/logs/wb-analysis.json` 的 `events` / `event_order` / `frames`。

- **事件流**：109 条，`seq` 1–109 连续，`run_id` 全部为 `r-20261222T123852Z-b13f`；类型 `run_started 1 / case_started 3 / frame 29 / observation 25 / action 22 / status 25 / verdict 3 / run_finished 1`；无 `thought` 字段；动作类型 `fill 6 / click 9 / close_app 2 / open_app 2 / done 2 / blocked 1`（含 `moves` 的 click/fill 共 15 个，移动采样合计 181 点）。
- **15 个含 moves 的 click/fill 动作逐项顺序**（`action` 事件 `ts_ms` 在 `session.act()` 返回后写入，故晚于真实采集时刻）：

| 用例/步 | 动作（seq） | 动作 `ts_ms` | 缓冲 `frame` seq（采集 `data.ts_ms`） | 采集早于动作事件 ms | 对应 `observation` seq | 顺序 |
| --- | --- | --- | --- | --- | --- | --- |
| N-03 s1 | 在「正文」输入：周六在北门集合 fill (14) | 1797943137665 | 15 (1797943137533) | 132 | 16 | OK |
| N-01 s1 | 点击「新建笔记」click (18) | 1797943137765 | 19 (1797943137579) | 186 | 20 | OK |
| N-03 s2 | 点击「保存」click (22) | 1797943138699 | 23 (1797943138351), 24 (1797943138579) | 348, 120 | 25 | OK |
| N-01 s2 | 在「标题」输入：出门清单 fill (30) | 1797943140098 | 31 (1797943139713), 32 (1797943139963) | 385, 135 | 33 | OK |
| N-02 s1 | 在「正文」输入：周六去西湖 fill (39) | 1797943141000 | 40 (1797943140913) | 87 | 41 | OK |
| N-01 s3 | 在「正文」输入：带钥匙、雨伞和水杯 fill (43) | 1797943141165 | 44 (1797943140813), 45 (1797943141035) | 352, 130 | 46 | OK |
| N-01 s4 | 点击「保存」click (48) | 1797943142332 | 49 (1797943141983), 50 (1797943142210) | 349, 122 | 51 | OK |
| N-02 s2 | 在「正文」输入：周六去灵隐 fill (53) | 1797943142965 | 54 (1797943142695) | 270 | 55 | OK |
| N-03 s5 | 点击「读书会 周六在东门集合」click (57) | 1797943143566 | 58 (1797943143200), 59 (1797943143455) | 366, 111 | 60 | OK |
| N-02 s3 | 点击「保存」click (62) | 1797943144715 | 63 (1797943144343), 64 (1797943144598) | 372, 117 | 65 | OK |
| N-01 s5 | 点击「出门清单 带钥匙、雨伞和水杯」click (67) | 1797943145398 | 68 (1797943145149) | 249 | 69 | OK |
| N-03 s6 | 在「正文」输入：周六在北门集合 fill (71) | 1797943146115 | 72 (1797943145954) | 161 | 73 | OK |
| N-02 s4 | 点击「采购 茶叶」click (75) | 1797943146481 | 76 (1797943146227) | 254 | 77 | OK |
| N-03 s7 | 点击「保存」click (82) | 1797943147265 | 83 (1797943146914), 84 (1797943147144) | 351, 121 | 85 | OK |
| N-02 s5 | 点击「行程 周六去灵隐」click (88) | 1797943148249 | 89 (1797943148090) | 159 | 90 | OK |

- 汇总：15/15 动作满足 `action.seq < 每个缓冲 frame.seq < observation.seq`（违例 0）；15/15 动作在其 `action` 与 `observation` 之间至少 1 个 `frame`；26 个 `frame` 落在 `action → observation` 窗口内（缓冲证据，`data.ts_ms` 早于动作事件 87–385 ms，n=22，p50 173.5，mean 221.7，p90 366）；其余 3 个为动作开始前的初始帧（seq 5 N-02 f-000001、seq 8 N-03 f-000001、seq 9 N-01 f-000001，均在首次观察前即时写入，符合“act 之外的帧立即写出”）。
- **`data.ts_ms` 保持真实采集时刻**：29 个 `frame` 事件 `event.ts_ms − data.ts_ms` 为 2–385 ms（n=29，p50 132，mean 171.4，p90 352），负值 0；采集时刻逐窗单调递增（非单调 0）。即事件顺序改为 `action → frame` 后，帧的 `data.ts_ms` 仍是动作执行中真实采集时间，而非事件写入时间。
- **帧文件**：29 个 `frame` 事件引用 29 个 `live/frames/<case>/f-0000NN.jpg`，全部存在、均为真实 JPEG（FFD8…FFD9）、全部 1280×800，合计 628,746 bytes；逐窗数量 N-01 10 / N-02 8 / N-03 11；采集间隔 N-01 222–2939 ms（p50 948）、N-02 255–4724 ms（p50 1648）、N-03 228–2538 ms（p50 1109.5），<200 ms 间隔 0；相邻帧连续重复哈希 0（N-03 唯一内容 6/11，存在 4 组跨秒非连续相同画面：seq 8/58/96、23/83、24/84、36/59，为关闭重开回到同一列表画面的真实回放，未补造）。
- **等待/终局无补帧**：终局 `done/blocked → verdict` 间隔 N-01 4,240 ms / N-02 4,736 ms / N-03 10,826 ms，期间 `frame` 事件均为 0；N-03 无显式 `wait` 动作；除 3 个初始帧外，所有 26 帧都在 act 缓冲窗口内（runner 仅在 `session.act()` 内调用 `frame_buffer.append`）。

## 4. A.2 R9 实况显示顺序（DOM + 原速录屏）

采集方法：真实 Chrome 无头 1440×900 打开 `/live/r-20261222T123852Z-b13f`，注入 `.tapjury/t061/scripts/sampler.js`：`MutationObserver` 记录 `.ripple` 节点增删、`animationstart`、`.focus-box` hidden 切换、`.win-action`/`.win-step` 文本变化、`img src`/`data-frame-*`/`data-last-hit-ts` 属性变化、窗口属性变化；`requestAnimationFrame` 逐帧记录每窗可见状态（含指针 `left/top`、`ripple` 数、`focusHidden`、`imgSrc`、`imgStep`、`stepText`、`actionText`、`frame` 属性）到 `visualTrace`；另以 40 ms 间隔采样 799 个 DOM 样本。全量结果 `.tapjury/t061/logs/wb-dom.json` 与 `wb-analysis.json` 的 `r9`。

### 4.1 总体结果

- 15 个含 `moves` 的动作全部在 DOM 中检测到动画区间（`.win-action` 文本 `正在点击/正在输入…` → 非动作文本），全部满足：
  - **移动期间保持操作前画面/文字**：区间内 `visualTrace` 的 `imgSrc`/`imgStep`/`stepText`/`winFrameTs` 与操作前完全一致（提前变化 0 条）；`img src` 变更记录在区间内为 0；命中前涟漪节点 0、聚焦未提前显示；
  - **命中/聚焦恰一次**：9 次点击各 1 个 `.ripple` 节点 + 1 次 `lj-ripple` animationstart；6 次 fill 各 1 次 `.focus-box` 显示（hidden=true→false），无重复/闪烁；
  - **结果晚于反馈**：结果 DOM 变更发生在反馈后 **+2–5 ms**（n=15，p50 3，mean 2.87，p90 4）；下一帧 `visualTrace` 可见结果发生在反馈后 **+11–20 ms**（n=15，p50 16，mean 15.5，p90 19）；从动作事件 `ts_ms`（act 结束后写入）到结果可见为 209–344 ms（p50 277；含 SSE 送达、移动动画 ~135–237 ms、反馈与预加载）。
  - 违例总数 **0**（`r9.violations = []`）。
- 本运行 15 个动作的结果显示均为 **observation 步骤快照**（`evidence/<case>/step-XXXX.png`）：在 T-058 顺序下 observation 的 `seq` 始终大于同动作缓冲帧，T-059 按 `seq` 取新，命中/聚焦后选择等待中的 observation 快照显示；活动帧被搁置后丢弃（相关 R2 回归见 F-01）。
- 15 个动作汇总（`feedback` = 命中涟漪或聚焦；`result DOM+` / `可见+` 相对反馈）：

| 用例/步 | 动作 | 移动 ms | 反馈 | result DOM / 可见（相对反馈） | 违规 |
| --- | --- | ---: | --- | --- | --- |
| N-03 s1 | fill 在「正文」输入：周六在北门集合 | 189 | focus | +2 / +16 ms | 无 |
| N-03 s2 | click 点击「保存」 | 218 | ripple | +4 / +16 ms | 无 |
| N-03 s5 | click 点击「读书会 周六在东门集合」 | 234 | ripple | +3 / +19 ms | 无 |
| N-03 s6 | fill 在「正文」输入：周六在北门集合 | 237 | focus | +3 / +16 ms | 无 |
| N-03 s7 | click 点击「保存」 | 212 | ripple | +3 / +12 ms | 无 |
| N-01 s1 | click 点击「新建笔记」 | 223 | ripple | +3 / +11 ms | 无 |
| N-01 s2 | fill 在「标题」输入：出门清单 | 233 | focus | +3 / +17 ms | 无 |
| N-01 s3 | fill 在「正文」输入：带钥匙、雨伞和水杯 | 208 | focus | +2 / +16 ms | 无 |
| N-01 s4 | click 点击「保存」 | 224 | ripple | +2 / +12 ms | 无 |
| N-01 s5 | click 点击「出门清单 带钥匙、雨伞和水杯」 | 223 | ripple | +3 / +16 ms | 无 |
| N-02 s1 | fill 在「正文」输入：周六去西湖 | 178 | focus | +2 / +16 ms | 无 |
| N-02 s2 | fill 在「正文」输入：周六去灵隐 | 135 | focus | +3 / +14 ms | 无 |
| N-02 s3 | click 点击「保存」 | 229 | ripple | +2 / +20 ms | 无 |
| N-02 s4 | click 点击「采购 茶叶」 | 212 | ripple | +3 / +16 ms | 无 |
| N-02 s5 | click 点击「行程 周六去灵隐」 | 146 | ripple | +5 / +16 ms | 无 |

### 4.2 关键步骤毫秒级对照（N-01）

**N-01 第 2 步 在「标题」输入：出门清单（action seq 30，`ts_ms` 1797943140098）**

- 指针移动：1797943140159 → 1797943140392（233 ms，14 个 rAF 采样）；指针位置 `(20.625%, 24.219%)` → 中间 `(28.603%, 23.082%)` → `(62.008%, 18.320%)`；移动期间 `imgSrc=evidence/N-01/step-0001.png`、`stepText=第 1 步`、`imgStep=1` 全程不变（14/14 条 trace，提前变化 0）。
- 反馈：聚焦框 `.focus-box` hidden=true→false 于 **1797943140392**（1 次，与移动结束同刻）。
- 结果：`img src` 切到 `evidence/N-01/step-0002.png`（`data-frame-step=2`、`stepText=第 2 步`）于 **1797943140395（聚焦后 +3 ms）**；下一帧 `visualTrace` 于 **1797943140409（聚焦后 +17 ms）** 可见，`img.complete=true, naturalWidth=1280`，无空白；动作事件 `ts_ms` → 结果可见 +311 ms。
- 录屏（`visual/r9-sheet-N-01-s2-title-fill.png`、`wb-live/keyframes/N-01-s2-title-fill-*.png`；视频时钟分段校准 `wall_rel ≈ video+1.57–1.65 s`）：video 4.30–4.58 s 为第 1 步旧画面（标题为空，指针从“新建笔记”移向标题）；4.62 s 起出现“出门清单”新文字。

**N-01 第 4 步 点击「保存」（action seq 48，`ts_ms` 1797943142332）**

- 指针移动：1797943142403 → 1797943142627（224 ms，14 个 rAF 采样）；`(62.5%, 46.195%)` → `(50.981%, 57.924%)` → `(37.979%, 71.162%)`；移动期间画面保持 `evidence/N-01/step-0003.png`（第 3 步，保存前“未保存”），`imgSrc/imgStep/stepText` 14/14 不变，涟漪 0。
- 反馈：涟漪节点新增并触发 animationstart 于 **1797943142627**（1 个节点、1 次动画；距动作事件 +295 ms，距 SSE 后动画开始约 +224 ms）；无重放。
- 结果：`img src` 切到 `evidence/N-01/step-0004.png`（第 4 步“已保存”，`data-frame-step=4`）于 **1797943142629（涟漪后 +2 ms）**；下一帧 `visualTrace` 于 **1797943142639（涟漪后 +12 ms）** 可见，此时 `ripples=1`、`focusHidden=true`、`imgNatural=1280`；动作事件 → 结果可见 +307 ms。
- 录屏（`visual/r9-sheet-N-01-s4-save.png`、`r9-ripple-zoom-N-01-s4.png`）：video 6.35–6.82 s 显示“未保存”旧画面，6.78 s 指针到达保存按钮（仍“未保存”，命中起圈），6.82 s 仍“未保存”，**6.86 s 起显示“已保存”**；40 ms 粒度可见结果晚于指针到达。命中涟漪动画仅 220 ms 且用户蓝色环叠在蓝色“保存”按钮上，视觉不醒目，单次涟漪的精确证据为 DOM 计数。
- `data-frame-ts/interval/display-latency/last-hit` 记录：结果时刻 N-01 窗口 `data-last-hit-ts = 1797943142332`（等于动作 `ts_ms`/真实 hit），`data-frame-ts / data-frame-interval-ms / data-frame-display-latency-ms` 为空（N-01 全程未显示过活动帧，见 F-01）；`img` 上同样为空（当前 view 为 observation 快照，`data-last-hit-ts` 仅在 frame view 时写到 `img`）。

**N-01 第 5 步 点击「出门清单 带钥匙、雨伞和水杯」（action seq 67，`ts_ms` 1797943145398）**

- 指针移动：1797943145503 → 1797943145726（223 ms，13 个 rAF 采样）；`(37.969%, 71.172%)` → `(32.563%, 59.071%)` → `(20.741%, 32.603%)`；移动期间保持 `evidence/N-01/step-0004.png`（第 4 步），提前变化 0。
- 反馈：涟漪节点/动画于 **1797943145726**（1 次）。
- 结果：`img src` 切到 `evidence/N-01/step-0005.png`（第 5 步回读）于 **1797943145729（涟漪后 +3 ms）**；可见 **1797943145742（+16 ms）**，`imgNatural=1280`；`winLastHitTs=1797943145398`；动作事件 → 可见 +344 ms。
- 录屏（`visual/r9-sheet-N-01-s5-switch-note.png`）：video 9.72–9.96 s 保持第 4 步画面、指针移向列表项；10.00 s 起切到第 5 步回读画面。

### 4.3 `data-frame-ts / interval / display-latency / last-hit` 汇总

- 9 次点击命中：窗口级 `data-last-hit-ts` 均等于对应 action 的 `hit` 时间（9/9，`hit_alignment[*].last_hit_attr_matches_hit_ts = true`），写入墙钟比动作事件晚 227–328 ms（与涟漪同刻）。
- 活动帧时序属性：本运行实况页实际把 `data-frame-ts` 写进 `img` 的次数为 4（N-03 f-000005、N-01 f-000010、N-03 f-000011、N-02 f-000008），对应 `data-frame-interval-ms`/`data-frame-display-latency-ms` 分别 0/34、0/68、8598/60、0/113 ms（观察器实测延迟 34–114 ms）；但每个帧在 `img` 上仅停留 **1 ms** 即被随后的 observation 快照替换（`data-frame-ts` 置空），40 ms DOM 采样未捕获到任何活动帧画面（`display_src_kinds_by_sample` 全为 `step_snapshot`：N-01 694、N-02 697、N-03 645 个样本）。终局仅 N-01/N-02/N-03 窗口分别保留 `frameIndex=1/1/2`、`frameTs` 1797943146926/1797943149426/1797943149260、`framePath` f-000010/f-000008/f-000011，N-01 第 4 步保存等动作结果的显示延迟以 observation 快照预加载为准（结果可见 +11–20 ms 内），不含活动帧等待。详见 F-01。

## 5. A.3 R10 回放底栏去重

脚本 `.tapjury/t061/scripts/check_serve.py`；结果 `.tapjury/t061/logs/serve-check.json`；截图 `visual/r10/**`。干净 `runs-dir` 的 `tapjury serve` + 真实 Chrome 打开新样例 `/live/r-20261222T123852Z-b13f?replay=1`（109 条事件，滑块 `max=108`）。

- **桌面 1440×900 多次 seek**：7/109 → 79/109 → 请求 116 钳制到 109/109 → 7/109 → 116 再钳制到 109/109 → 结束 109/109（任务书示例“7→79→116→7→结束”；样例 109 条事件，116 超出范围由滑块钳制为终点）。每一步：`#user-switch .user-btn` = **3**（case 恒为 N-01/N-02/N-03，user 恒为 U1/U2/U3，`#user-switch` 子节点 = 3，标签互不重复），`aria-pressed="true"` = **1**（≤1），`#mobile-strip .thumb` = **3**（子节点 3、case 不重复）。`all_steps_clean=true`。
- **重播**：终点（按钮文案“重播”）点击 `#btn-replay-toggle` → 播放中 4/109：按钮仍 3、高亮 1、缩略条 3（`r10-replay-restarted-playing.png`）；暂停后再拖到终点 109/109：仍 3/1/3（`r10-end-after-restart.png`）；`end_after_restart_clean=true`。
- **390×844 视口**：7/109、79/109、109/109（请求 116 钳制）、结束 109/109，`#user-switch .user-btn` = 3、`#mobile-strip .thumb` = 3、高亮 ≤1，`all_clean=true`（`r10-mobile-390-end.png`）。
- 全程 0 console/page error、0 失败请求（`replay_sink_clean=true`）。
- 同一回放页另做 R9 顺序抽检（清空 sampler 后在动作前一条事件 seek，再播放）：
  - N-01 第 4 步保存（click）：移动期间旧画面 `step-0003.png` 不变（`trace_during_count=13`，提前变化 0）；涟漪 1 节点/1 动画出现于 1797944724214；结果活动帧 `live/frames/N-01/f-000007.jpg` 于涟漪后 **+20 ms** 显示（可见首帧 +29 ms），`f-000008.jpg` 于 +39 ms、observation 快照 `evidence/N-01/step-0004.png` 于 **+165 ms** 接替；`violations=[]`（`visual/replay/r9-replay-N-01-s4-click-{pre,after}.png`）。
  - N-01 第 2 步输入标题（fill）：移动期间旧画面 `step-0001.png` 不变（`trace_during_count=15`）；聚焦显示 1 次于 1797944728327；活动帧 `f-000004.jpg` 于聚焦后 **+17 ms**（可见首帧 +19 ms）、快照 `step-0002.png` 于 **+141 ms** 接替；`violations=[]`（`visual/replay/r9-replay-N-01-s2-fill-{pre,after}.png`）。
  - 回放页底栏在抽检结束时仍为 3 按钮、1 高亮、3 缩略条。

## 6. A.4 非回归核对

### 6.1 R1 单涟漪 · PASS

- DOM 记录 9 次点击命中（`r1.hits_total=9`）各 **1 个 `.ripple` 节点、1 次 `animationstart`**（`animName=lj-ripple`），`hits_with_duplicate=[]`、`extra_ripple_keys={}`、`max_anim_starts_per_node=1`、`nodes_with_restarted_animation={}`。
- 各命中节点出现墙钟比动作事件晚 227–328 ms（移动动画结束时，与 T-054 的 178–303 ms 同量级），不是第二次点击；窗口重挂 3 次 `window_added`、**0 次 `window_removed`**。
- 录屏抽帧（`visual/r9-ripple-zoom-N-01-s4.png`）在 40 ms 粒度显示 N-01 保存命中时指针到达与“未保存→已保存”顺序正确；涟漪动画 220 ms 且蓝环叠在蓝色按钮上不醒目，精确计数以 DOM 为准。

### 6.2 R2 活动画面/帧序号/时序 · 采集/轨迹/时序 PASS，实况可见活动画面 FAIL（F-01）

- **采集与事件/文件（PASS）**：29 个 `frame` 事件、29 张 JPEG 1280×800（628,746 bytes），逐窗 10/8/11，全部文件存在、路径合法；采集时刻单调递增、无 <200 ms 间隔、无相邻重复内容；终局 `done/blocked → verdict` 4.2–10.8 s 期间 0 帧；除 3 个初始帧外均在 act 缓冲窗口内（真实动作中页面变化，无等待补帧）；`data.ts_ms` 为真实采集时刻（§3）。
- **徽标与不空白（PASS）**：`#snapshot-badge` 先“步骤快照”（`badge badge-snapshot`，墙钟 1797943135834）后“活动画面”（`badge badge-activity`，1797943136278，+444 ms），之后 0 次回退；首个活动帧后所有窗口采样 `imgVisible/complete/naturalWidth=1280` 均成立，`blank_violations=0`；关闭态占位 49 个采样；N-03 关闭/重开期间无空帧。
- **轨迹抽屉（PASS）**：N-01 轨迹 127 行，10 条“活动帧 #n · 采集 +x.xxs · 间隔 Nms”与 N-01 的 10 个 `frame` 事件一一对应（`n01_trace_frame_lines_match=true`，格式匹配），10 个活动帧原图链接指向 `live/frames/N-01/f-000001..10.jpg`（`wb-live-trace-1440.png`）。
- **实况可见活动画面（FAIL，F-01）**：全部 29 个帧事件中，只有 4 个曾在 `img` 上短暂成为可见图片（N-03 f-000005、N-01 f-000010、N-03 f-000011、N-02 f-000008），且每个仅持续 **1 ms**（`data-frame-ts` 设置/清除墙钟：1797943140696/1797943140697、1797943146995/1797943146996、1797943149320/1797943149321、1797943149540/1797943149541），随后立即被 observation 步骤快照覆盖；按 40 ms DOM 采样，三窗全部 2036 个非关闭画面样本均为 `step_snapshot`，**实况观众实际看不到真实活动帧**（仅徽标显示“活动画面”与轨迹可查）。N-01 10 个帧 1/10（且仅 1 ms）、N-02 1/8、N-03 2/11。仅 N-01/N-02/N-03 窗口终局保留 `frameIndex=1/1/2`，其余动作结果均无 `data-frame-ts/interval/display-latency`。根因：T-058 把动作期间采集的帧排在 `action` 之后、`observation` 之前，observation 的 `seq` 更大；T-059 在命中/聚焦后按 `seq` 在 `pendingObs` 与 `pendingActivity` 中取新，因此总是选择 observation 快照并丢弃活动帧；初始帧因初始 observation `seq` 更大被 `frameIsStale` 丢弃；无移动动作（open_app/done）中 JPG 与 PNG 预加载几乎同时完成，活动帧仅抢先 1 ms。详见 F-01（未自行修复）。

### 6.3 R6 短名/聚焦/缩放 · PASS

- 运行中 16.72–17.64 s 点击 N-01“聚焦”→“原尺寸”→“总览”（`wb-live-focus-1440.png`、`wb-live-zoom-1440.png`、`wb-live-overview-mid.png`）：
  - 聚焦态右栏两窗首行均保留编号与完整短名：N-02“02 阿迅”、N-03“03 小岚”；角色“高频用户”“回访者”在下一行；`shortFits=true`、`hasEllipsis=false`；无“…”；聚焦窗 N-01 按钮“原尺寸”。
  - 缩放态（`zoomed=true`，按钮“适配画面”）右栏仍完整；总览恢复三窗（`layout=3`）；结束态聚焦（`wb-live-focus-ended-1440.png`）右栏 N-02“阿迅”、N-03“小岚”仍完整。0 页面错误。

### 6.4 R7 与判定态 · PASS

- 结束态（`visual/wb-live/wb-live-end-1440.png`）：N-01 第 6 步“操作结束”+“✓ 通过 PASS”，N-02 第 6 步“操作结束”+“✓ 通过 PASS”，N-03 第 10 步“操作已停”+“✗ 失败 FAIL”；`bodyHasBlocked=false`（页面无“受阻”）；顶栏“活跃 0 / 排队 0 / 已验证 3/3 / 已发现问题 1 / 阻塞 0”；`#runtime-label`“实际模式：本地隔离 Chrome · DeepSeek”（`data-runtime=local-chrome-deepseek`），`#report-link` → `/report/r-20261222T123852Z-b13f`，`#replay-badge` 隐藏（实况页）；三窗 `img.complete=true, naturalWidth=1280`。等待态见 `wb-verdict-pending-01.png`（N-02 “操作已停，正在核验”）。运行中 N-03 关闭占位见 `wb-closed-01.png`。
- 0 console error / 0 page error / 0 失败请求；请求 host 仅 `127.0.0.1:8790`。

## 7. B 重新生成固定样例 `samples/replay-demo`

### 7.1 来源与统计

来源运行 `r-20261222T123852Z-b13f`（`.tapjury/t061/runs/r-20261222T123852Z-b13f`），由 `.tapjury/t061/scripts/rebuild_sample.py` 复制，排除 `browser/**`；校验数据见 `.tapjury/t061/logs/rebuild-sample.json` 与 `sample-final-scan.json`：

- 文件 **65** 个（64 个工件 + `README.md`），共 **1,388,048 bytes**（约 1.32 MiB）。
- `plan.json`、`run.json`、`verdicts.json`、`report.json`、`report.md`；`sessions/**` 3 case × 2 = 6 文件；`evidence/**` 23 张 PNG（633,131 bytes，1280×800，N-01 7 / N-02 7 / N-03 9，关闭态步骤无截图）；`live/events.jsonl`（109 条，39,689 bytes）；`live/frames/<case>/*.jpg` 29 张真实 JPEG（628,746 bytes，1280×800，N-01 10 / N-02 8 / N-03 11）；无 `browser/**`。
- 事件类型：`run_started 1 / case_started 3 / status 25 / observation 25 / action 22 / frame 29 / verdict 3 / run_finished 1`；`seq` 1–109 连续；`run_id` 全部一致；无 `thought`。
- 校验：`run.json.model_mode == "deepseek"` ✓；`report.json.runtime.model_mode == "deepseek"` ✓（`executor=local-chrome`）；含 moves 动作 **15 / 22**（181 个移动采样）> 0 ✓；`frame` 事件 **29** > 0 ✓；`action.seq < frame.seq < observation.seq` 15/15 ✓；29 个帧文件全部存在 ✓；无 `thought` ✓；`seq` 连续 ✓。
- 结果摘要：N-01 PASS、N-02 PASS、N-03 FAIL；`counts` 3/3/3/2/1/0/0；`I-01`（P0 `data_loss`，“笔记保存后重开应用丢失最新修改，回退为旧地点”，证据 E08/E09/E10）；`ux_findings` 空；`scope.explore` E-01 `selected=false`。
- 新样例关键帧（N-03）：**第 7 步 +15s 保存 → 第 8 步 +16s 关闭 → 第 9 步 +17s 重开**，差异 **“周六在北门集合” → “周六在东门集合”**；证据 `evidence/N-03/step-0000.png`（E08，+04s 初始“周六在东门集合”）、`evidence/N-03/step-0007.png`（E09，+15s 保存后“周六在北门集合”+“已保存”）、`evidence/N-03/step-0009.png`（E10，+17s 重开后回到“周六在东门集合”）。N-03 步骤：1/6 输入、2/7 保存、3/8 关闭、4/9 重开、5 点击《读书会》、10 blocked。
- **脱敏扫描**：13 个文本工件（含本 README）扫描主目录绝对路径前缀、邮箱、密钥前缀、认证头命中全 **0**；环境令牌字面量命中文件数 **0**；`.tapjury/t061/**` 文本文件同样 0。样例仅含合成数据与环回地址。
- `samples/replay-demo/README.md` 已更新：新 `run_id`、运行时间（2026-12-22T12:38:52Z → 12:39:23Z）、模型 `deepseek`、事件顺序（T-058 `action→frames→observation`、`data.ts_ms` 真实采集）与 moves/帧统计、目录说明、关键帧 E08/E09/E10 与 step-0000/0007/0009、脱敏与校验步骤、本地查看命令；不再使用旧 `r-20261222T112158Z-97db` 描述。

### 7.2 新样例直接可用性与 serve 验证（脚本 `.tapjury/t061/scripts/check_serve.py`，结果 `.tapjury/t061/logs/serve-check.json`）

- 干净 `runs-dir` 启动 `tapjury serve --port 8790 --runs-dir .tapjury/t061/tmp/serve-runs --replay-dir samples/replay-demo`：
  - `GET /api/runs` 唯一 `source:"replay"` 条目为 `r-20261222T123852Z-b13f`，`status=completed`、`has_live=true`、`has_report=true`、started/finished 与 run.json 一致。
  - `POST /api/runs/<id>/retest` → **400** `{"code":"replay_not_retestable"}`；`POST /api/runs/<id>/stop` → **404** `{"code":"run_not_found"}`。
  - 文件：`evidence/N-03/step-0007.png` 200（28,156 bytes，image/png）、`step-0009.png` 200（27,304 bytes）、`live/frames/N-01/f-000001.jpg` 200（18,912 bytes，image/jpeg）、`live/frames/N-03/f-000011.jpg` 200、`live/events.jsonl` 200（39,689 bytes）；旧 run2 关键帧 `step-0011.png`/`step-0014.png` 在本样例不存在（404，符合预期）。
- `/live/r-20261222T123852Z-b13f?replay=1`：回放徽标可见、`#snapshot-badge`=“活动画面”、滑块 max=108、109 条事件；R10 seek/重播/390 全部通过（§5）；回放 R9 抽检通过（§5）。0 console/page error、0 失败请求。
- `/report/r-20261222T123852Z-b13f`（`visual/report/new-sample-report-1440.png`、`new-sample-report-keyframes-1440.png`）：`#report-runtime`“本地隔离 Chrome · DeepSeek”（`data-runtime=chrome-deepseek`）、`#counts-row`“PASS 2 FAIL 1 BLOCKED 0 NOT_RUN 0”；关键帧块“步骤：第 7 步 +15s 保存 → 第 8 步 +16s 关闭 → 第 9 步 +17s 重开”“变化 北门 → 东门”，两张图 `evidence/N-03/step-0007.png`/`step-0009.png` 均 `complete=true, naturalWidth=1280`；证据 E01–E10 区块存在；0 错误。
- 官网首页 `/` 探测（`visual/new-sample/new-sample-site-1440.png`、`new-sample-site-evidence-1440.png`）：样例回放段加载（`demoState=sample`、`sampleDuration=16538`、质量徽标“活动画面”、样例错误提示隐藏，三窗初始均为“步骤快照 · 第 0 步”且 `src=/runs/r-20261222T123852Z-b13f/evidence/N-0x/step-0000.png`）；链接 `#sample-full-replay-link`/`#sample-live-link` → `/live/r-20261222T123852Z-b13f?replay=1`、`#sample-report-link` → `/report/r-20261222T123852Z-b13f`、`#sample-retest-link` → `/report/r-...b13f#issues-section`；证据段 `#evidence-north` 状态 done，三张证据图（step-0007 两张 + step-0009 一张）与两张原图链接均经服务端重写为 `/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0007.png`、`step-0009.png` 且 `naturalWidth=1280`；**0 console/page error、0 失败请求**。唯静态文案仍为旧“保存后 · E09 · +11 秒”“重开后 · E11 · +13 秒”（新报告为 E09 +15s、E10 +17s），归入 F-02（T-062 更新文案与测试）。

## 8. C 全量回归与视觉材料

### 8.1 pytest

- **候选基线（替换 `samples/replay-demo` 之前，旧样例 `r-20261222T112158Z-97db`）**：`.tapjury/t061/logs/pytest-baseline.log` → `922 passed, 5 skipped in 258.48s (0:04:18)`，`EXIT=0`。候选 `ef5288b` 在旧样例下全绿。
- **替换固定样例之后（最终工作树）**：`.tapjury/t061/logs/pytest-final.log` → **`11 failed, 911 passed, 5 skipped in 849.93s (0:14:09)`**，`EXIT=1`。
- **失败归因**：11 项中 **10 项**为 `tests/report/**` 仍按旧样例 `r-20261222T112158Z-97db` 断言（旧 `run_id`、旧证据路径/文案、旧样例精确几何与旧夹具 `evidence/N-03/step-0012.png` 引用），非候选代码回归（同一候选替换前基线 922 passed / 5 skipped）；这 10 项单跑复测 **`10 failed in 21.17s`，`EXIT=1`**（`.tapjury/t061/logs/pytest-final-failures-retest.log`，可复现）。另 **1 项** `tests/samples/test_notes_app.py::test_buggy_n03_shows_saved_but_reopen_reads_old_content` 为整轮高负载下重复点击“保存”按钮等待稳定的 30 s 超时；单跑复测 **`1 passed in 2.23s`**，与样例替换无关。5 项 skip 与基线一致（既有 live 门控 / 真实 Jev 缺凭据）。

| 失败测试（10 项可复现） | 直接原因（旧样例耦合，供 T-062 更新） |
| --- | --- |
| `tests/report/test_identity_display.py::test_old_report_markdown_falls_back_to_shared_resolution` | 断言样例 `report.json` 的 `run_id == "r-20261222T112158Z-97db"`；实际新样例为 `r-20261222T123852Z-b13f`。 |
| `tests/report/test_web_browser_smoke.py::test_report_identity_short_names_roles_and_legacy_fallback_real_chrome` | 同上：`legacy_report["run_id"]` 硬编码旧样例 `r-20261222T112158Z-97db`。 |
| `tests/report/test_web_browser_smoke.py::test_site_v2_demo_controls_sample_frames_and_error_state_real_chrome` | 断言三窗初始图路径为旧 `/runs/r-20261222T112158Z-97db/evidence/N-0x/step-0000.png`；实际为 `/runs/r-20261222T123852Z-b13f/...`。 |
| `tests/report/test_web_browser_smoke.py::test_site_v2_scroll_sections_final_states_evidence_and_issue_real_chrome` | 断言证据原图/原图链接为旧 `run_id` 路径（`/runs/r-20261222T112158Z-97db/evidence/N-03/step-0007.png`、`step-0009.png` 等）；实际为新 `run_id`。 |
| `tests/report/test_web_browser_smoke.py::test_site_v2_frame_crop_pointer_label_bounds_and_mobile_evidence_real_chrome` | 断言取景源图路径含旧 `run_id`（`/runs/r-20261222T112158Z-97db/evidence/N-01/step-0004.png`、`N-02/step-0003.png`、`N-03/step-0007.png`）。 |
| `tests/report/test_web_browser_smoke.py::test_site_v2_sample_moves_dynamic_pointer_path_and_snapshot_fallback_real_chrome` | 同上：断言旧 `run_id` 的 `/runs/.../evidence/N-0x/...` 路径与旧样例时间轴。 |
| `tests/report/test_web_browser_smoke.py::test_site_v2_sample_replay_order_action_frames_observation_real_chrome` | T-060 合成夹具 `ordered_replay_events_jsonl()`（`tests/report/web_fixtures.py:1714`）引用旧样例证据 `evidence/N-03/step-0012.png`；新样例 N-03 仅到第 10 步（证据 0–10，无 step-0012.png），末步图片预加载失败保持 `step-0005.png`，并产生 1 条 404 console。 |
| `tests/report/test_web_browser_smoke.py::test_site_v2_sample_replay_preload_no_white_and_single_ripple_real_chrome` | 同一合成夹具引用旧样例证据路径（含不存在的 `N-03/step-0012.png` 等）与旧样例断言，`assert_clean` 报 404 console error。 |
| `tests/report/test_web_browser_smoke.py::test_site_v2_sample_crop_follows_target_title_tag_and_steps_three_viewports_real_chrome` | 硬编码旧样例真实落点/聚焦点精确坐标（容差 0.25 px）：第 1 步 `hit.y` 期望 192.0、新样例实测 193.75（差 1.8）；实际事件与坐标均真实。 |
| `tests/report/test_web_browser_smoke.py::test_site_v2_hero_sample_autoplay_title_step_crop_follows_target_real_chrome` | 硬编码旧样例第 2 步 `focus.y = 145.0`（容差 0.25 px），新样例真实执行采集为 146.0（差 1.0）。 |

- 说明：本任务不允许修改 `web/**` 与 `tests/**`；上述 10 项与官网静态文案（F-02）一并由 TJReport / T-062 同步到新样例后重跑全量。`samples/replay-demo` 本身通过了 §7 的全部结构与 serve 校验。

### 8.2 视觉材料（`.tapjury/t061/visual/`，索引见 `visual/README.md`）

- `wb-live/wb-live-1440.webm`：T-061-WB 原速三窗实录（1440×900，25 fps，WebM 35.0 s，墙钟 36.13 s，≥15 s；含 0–16.7 s 三窗同屏的输入/保存/切换笔记、16.72–17.64 s 聚焦/缩放切换、终局与结束交互）。
- `wb-live/r9-sheet-N-01-s2-title-fill.png`、`r9-sheet-N-01-s4-save.png`、`r9-sheet-N-01-s5-switch-note.png`：关键步骤原速抽帧对照表（含阶段色块与 DOM 毫秒数据）；`r9-ripple-zoom-N-01-s4.png`：保存按钮局部 3x 抽帧；`keyframes/` 12 张全分辨率关键帧；徽标/聚焦/缩放/关闭/核验/终局/轨迹截图。
- `r10/`：桌面 seek 7/79/116/7/116/结束、重播中、重播后结束、390 视口截图 9 张。
- `replay/`：回放 R9 保存/输入标题的 pre/after 截图 4 张。
- `report/`：新样例报告页与关键帧截图；`new-sample/`：新样例回放实况、官网首页/证据段截图、E08/E09/E10 关键帧原图副本。

## 9. 缺陷与联动项清单（只记录，不自行修复）

| 编号 | 级别 / 归属 | 现象与证据 | 期望 |
| --- | --- | --- | --- |
| **F-01** | 回归（非 R9 阻断；影响 R2“真实活动画面”可见性）· TJCore/TJWeb/产品 | 实况页活动帧几乎不可见：29 个 `frame` 事件/29 张真实 JPEG 中仅 4 个在 `img` 上出现且各仅 **1 ms**（N-03 f-000005 置 1797943140696/清 1797943140697；N-01 f-000010 置 1797943146995/清 1797943146996；N-03 f-000011 置 1797943149320/清 1797943149321；N-02 f-000008 置 1797943149540/清 1797943149541），40 ms DOM 采样 2036 个非关闭样本全为 `step_snapshot`；N-01 10 帧中仅 1 个写入 1 ms（40 ms 采样 0 可见）、N-02 1/8、N-03 2/11；终局窗口 `frameIndex=1/1/2`、其余动作无 `data-frame-ts/interval/display-latency`；根因：T-058 顺序使 observation 的 `seq` 恒大于同动作缓冲帧，T-059 命中后按 `seq` 取新选择 `pendingObs` 并丢弃 `pendingActivity`；初始帧因初始 observation `seq` 更大被 `frameIsStale` 丢弃；open_app/done 等无移动动作中 JPG 抢先 PNG 预加载 1 ms。回放页因事件间隔 120 ms，反能短暂显示活动帧（保存 +20 ms / 输入 +17 ms），说明采集与前端暂存逻辑本身可用。 | 需产品/TJWeb/TJCore 明确 R2 语义：在保持 R9“结果不早于命中”的前提下，使 action 期间采集的真实活动帧在实况中有可感知显示（如在命中后先展示活动帧再切 observation 快照，或按采集时刻/步内顺序而非单纯事件 seq 决定结果，或明确 R2 仅要求轨迹可查并同步验收口径）；并补一条使用真实 runner 事件顺序（action→frames→observation）的实况页端到端用例（现有 `tests/web/test_live_page.py` 的 R9/R2 用例在两帧 scenario 下通过，但未覆盖真实顺序下 observation 恒胜导致活动帧全丢的组合）。 |
| **F-02** | 非阻断联动项（预期；TJReport / T-062 + 测试）· 官网/测试旧样例耦合 | `web/site/index.html` 仍硬编码旧样例文案/引用：`E09 · +11 秒`、`E11 · +13 秒`、复现步骤“第 7 步…第 8 步…第 9 步…E11”（新样例报告为 E09 第 7 步 +15s、E10 第 9 步 +17s；证据文件名 `step-0007.png`/`step-0009.png` 恰好仍存在，故首页图片可加载且 0 错误，但静态文案与报告编号不一致）；`tests/report/**` 仍断言旧 `run_id` `r-20261222T112158Z-97db` 与旧时间线/文案。全量 pytest 失败清单见 §8.1（全部为旧样例/官网引用耦合，非候选代码回归——同一候选在旧样例基线 922 passed / 5 skipped）。 | T-062 按 `samples/replay-demo/README.md` 与本文件将官网引用/文案/测试切换到新样例 `r-20261222T123852Z-b13f`（E08/E09/E10、step-0000/0007/0009、+15s/+17s、N-03 步骤 7/8/9），并复跑全量 pytest；本任务不改 `web/**`、`tests/**`。 |

## 10. 产物与复现

- 脚本（`.tapjury/t061/scripts/`）：`sampler.js`（DOM/rAF 采样器）、`run_wb.py`（T-061-WB 真实运行 + 录屏 + DOM 采样）、`analyze_wb.py`（事件顺序/R9/R1/R2/R6/R7 分析）、`rebuild_sample.py`（样例重建与校验）、`check_serve.py`（新样例 serve 验证 + R10 seek + 回放 R9 + 报告/官网探测）、`extract_video_frames.py`（原速录屏抽帧与关键帧）。
- 关键工件：`logs/wb-live.json`、`logs/wb-dom.json`、`logs/wb-analysis.json`、`logs/rebuild-sample.json`、`logs/sample-final-scan.json`、`logs/serve-check.json`、`logs/video-frames.json`、`logs/pytest-baseline.log`、`logs/pytest-final.log`、`recordings/wb-live-1440.webm`、`visual/**`（索引 `visual/README.md`）。
- 停止状态：各阶段结束均停止 notes-app/`tapjury serve`，`ports_closed` 8765/8790 均为 true；无残留服务进程。
