# T-088（TJQA 执行 worker）：最终视觉 v3 候选 `d0f005e` 确认验收（B-01/B-02/B-03 修复复验 + 新真实三窗实录/官网材料）

## 0. 文档性质、结论与边界

- 本文件是 TJQA 执行 worker T-088 的独立确认验收记录，对象为最终候选 **`d0f005ebf2eb7a1a480156439e18c0e8da82c404`**（`main`；本地分支 `role/tjqa`，开工前 `git status` 干净、`git rev-parse HEAD` 一致）。覆盖：A. 全量 pytest + 新测试抖动复测；B. **B-01 修复复验**（真实样例回放毫秒时间线/锚点/分段/同秒不重合、R10 底栏、轨迹详情毫秒、实况锚点 `ts_ms` 与单调、非阻断 N-01/N-02/N-05/N-06 抽查）；C. **B-02/B-03 修复复验**（390 三窗再放大全路径、搭建中 1900 ms resize 几何复位/仅高度变化/继续到 3320 ms 交接、N-04/N-07/N-08/N-14 抽查）；D. **最终候选同候选材料**（官网 1440/1280/390 首末/搭建关键帧/连续原速录屏/输入让路/键盘/减弱动效/滚动三段/模型设置/计划预览；真实 DeepSeek 三用户 notes-app `--mode buggy` 新运行 **`r-20261225T032004Z-f399`** 的 1440×900 原速连续录屏 + 关键帧 + 40 ms DOM 采样 + R9/R2/R11/R1/OCR 审计；新运行回放/390/报告；停止、断线、重判夹具、`--public`/CGNAT、样例脱敏与未改动）；E. 视觉材料索引（`.tapjury/t088/visual/README.md`）。
- **结论：通过（无阻断缺陷，无新增缺陷 F-xx；说明/观察 O-01..O-07 见 §7；未测/受限项见 §8）**。
  - **B-01（已修复）**：真实样例回放 seek 至索引 51（seq52，`ts_ms=1797943142332`）三窗时间线 `data-anchor` 均为 **`1797943142332`**（毫秒，非整秒）；N-03 step1 `19.25–22.22%`、step2 `36.12–39.45%`、step3 `52.63%`、step4 `72.47%`、N-01 step1 `20.45–23.88%`、N-02 step1 `74.97–77.80%` **全部偏差 0.00 pp**（≤0.5 pp）；同秒不同毫秒的 3 对动作位置分别相差 1.66 / 9.70 / 2.75 pp（不再重合）；全部 16 个条目与真实 `ts_ms` 公式 0 偏差；实况锚点 27 个均为事件 `ts_ms`、全程单调（迟到/旧帧/旧观察/旧状态不回退也不前进）；轨迹详情 10 条活动帧偏移/间隔与 11 条实况帧偏移逐字匹配真实毫秒；命中时间 9/9 等于动作 `ts_ms`（非整秒）。
  - **B-02（已修复）**：390×844 初始 N-03 active → 按钮/窗头/窗体中心/键盘 Enter/Space/触控 共 8 条路径均可使 N-03 再次放大为主窗（`(16,594,358×188)`），N-01/N-02 恢复小窗（`174×120`，y464），焦点落在激活窗；时间（`sampleTime=10750`、`scrub=650`）、三窗 step/src/task/slot/name 全程不变。
  - **B-03（已修复）**：搭建 1900 ms 时 1440×900→1280×800 三窗实测 **`(552,140,328×240)/(896,140,328×240)/(552,396,672×288)`**（误差 0 px、无越界，grid 高 544）；1440→390×844 实测 **`(16,464,174×120)/(200,464,174×120)/(16,594,358×188)`**（误差 0 px，指针 18×20.8）；仅高度变化 1440×900→1440×800 锚点保持 **`(632,164,360×260)/(1008,164,360×260)/(632,440,736×324)`**（与 900 高相同，grid 600）；继续到 3320 ms 交接 `state=sample`、同批窗口节点未重建、三图 `step-0000.png`、`samplePointers=0`、100 ms 时钟步进 `sampleTime` 仅 +100 ms（无双重播放）；1350 ms 拖拽中 resize 到 1280 后指针↔边线误差 **0.01 px**、1550 ms 对齐线 x=1224。
  - **全量 pytest**：`974 passed, 5 skipped in 455.77s (0:07:35)`，`EXIT=0`（无失败）；新增/受影响测试文件抖动复测 `45 passed in 102.49s`，`EXIT=0`。
  - **官网（真实 serve + 真实 Chrome）**：**153/153** 通过（`.tapjury/t088/logs/site-report.json`）：三档锚点偏差全 **0 px**、27 组对比度文本最低 **5.20∶1** / 关键轮廓最低 **4.20∶1**、品牌 sha256 4/4 一致；3320 ms 搭建 1440/390 关键帧、输入让路 **4.4 ms**（<80 ms）、键盘/Esc/点击跳过、减弱动效、显式重播、滚动三段 E09/E10、首页 1× 样例 R9（三用户各 5 段真实移动、空闲漂移 0、落点随 moves）、模型设置/计划预览/样例不可用恢复全部通过；56 张截图 + `homepage-flow-1440.webm`。
  - **实况/回放 v3（新真实运行 `r-20261225T032004Z-f399`）**：119 事件（`seq` 连续 1–119）；22 动作（9 click / 6 fill / 2 close_app / 2 open_app / 2 done / 1 blocked）、15 个含 `moves` 动作（185 采样点）、39 帧、25 观察、3 判定；N-01 PASS（5 步）/ N-02 PASS（7 步）/ N-03 FAIL（10 步，P0 `I-01`“笔记保存成功反馈与实际持久化不一致，重开应用后修改丢失”）、退出码 1、37.52 s、真实 DeepSeek `deepseek-chat`。DOM/帧/OCR 审计 **42/42** 通过：9 次点击各 1 次涟漪（`animstart` 9/9）、6 次输入焦点框、活动帧停留 **479–562 ms（p50 519）**、落点误差最大 **0.06 px**、短尾最长 80/52 px 且无跨动作、姓名签对比 5.77/6.37/7.12 且 **按压瞬时重叠 0**（T-084 F-01 本运行未复现）、700 ms 数字签（680–741 ms，832–886 ms 完全显示）、三档箭头 26/22/16 与 6/4、5/3 双轮廓、底栏时间线宽 96 且与真实毫秒公式 0 偏差、27 个实况锚点单调、R11 **39/39** 帧 1280×800（内容包围盒 0.9992/0.7338、相对同 step 快照比例 1.0/1.0、异常 0）、活动帧显示段 21 个（479–562 ms），40 ms 显示样本 271/271 为 1280×800、光标越界 0；关闭占位 2 段（36/38 样本）无旧光标、无白屏。录屏 `wb-live-1440.webm`：1440×900 原速未剪辑、6,997,869 bytes、容器 55.92 s / 页面墙钟 57.41 s；页面相对 4.45–37.56 s 三窗同屏连续 **33.11 s**（≥15 s，含一次用户换位 N-01→N-03 于 page_rel 7.54 s 与终局）；关键帧 10 张。回放/390/报告 **50/50** 通过；停止（`r-20261225T032102Z-9d34`，1.73 s 出现“操作已停，正在核验”，退出码 2，三窗 BLOCKED）、断线（`r-20261225T032525Z-c2d2`，0.06 s 显示“正在重连”、保留最后可信快照、1.38 s 恢复、运行正常完成）、重判 `t088-rejudge`（退出码 2、R-01 BLOCKED、`missing` 含 `impossible_probe`、9/9 项检查通过）、`--public --port 0`（health `public=true`、CGNAT 400 `target_not_allowed`）、样例审计（65 文件 / 1,387,933 bytes 未改动、脱敏 0 命中、23 PNG + 29 JPG 全 1280×800、旧样例引用 0）全部通过。
- **真实 Chrome 159（`channel="chrome"`、无头、`TAPJURY_HEADLESS=1`、1440×900 原速录屏）与真实 DeepSeek `deepseek-chat`**（凭据仅由进程环境注入，**未打印、未写入任何文件/日志/截图**；`.tapjury/t088/**` 文本工件对已注入环境令牌字面量 / `Bearer` 扫描命中 **0**；仅脚本内保留 2 个故意无效占位密钥 `sk-qa-invalid-0000` / `sk-t088-invalid-placeholder-not-a-real-key` 用于 `/api/models/test` 与 `/api/analyze` 负向用例）。真实 Jev 调用与三宿主真实会话仍如实标为 **BLOCKED**（本机无凭据/宿主）。iOS/Safari/Windows/Android 未测。
- 写入范围：仅新增本文件；脚本、日志、截图、录屏、运行产物均在 `.tapjury/t088/**`（gitignored，不提交）。未修改任何生产/web/样例/测试/配置；发现的问题只记录，不自行修复；仅本地提交 `role/tjqa`，不推送。
- **真实运行说明**：主验收运行 **`r-20261225T032004Z-f399`**（退出码 1 = N-03 FAIL，符合 buggy 基线；37.52 s；首链接 2.5 s）；停止运行 `r-20261225T032102Z-9d34`（退出码 2）；断线运行 `r-20261225T032525Z-c2d2`（退出码 1，正常完成，N-03 第 15 步）；重判 `t088-rejudge`（退出码 2）。固定样例 `r-20261222T123852Z-b13f` 未改动（脱敏扫描 0 命中）。

## 1. 候选、环境与运行约定

| 项 | 实测值 |
| --- | --- |
| 候选 SHA | `d0f005ebf2eb7a1a480156439e18c0e8da82c404`（开工 `git rev-parse HEAD` 一致，`git status` 干净） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不推送） |
| 执行日期 | 2026-12-25（本地 11:05–11:40 UTC+8） |
| 运行时 | Python 3.12（`~/.local/bin/uv`）；Playwright 真实 Chrome 159.0.8154.113 无头；`TAPJURY_HEADLESS=1` |
| 真实模型 | DeepSeek `deepseek-chat`（`run.json.model_mode = "deepseek"`；`report.json.runtime = {"executor":"local-chrome","model_mode":"deepseek"}`；实况顶栏“实际模式：本地隔离 Chrome · DeepSeek”） |
| 主运行 | `r-20261225T032004Z-f399`：退出码 1；37.52 s；119 事件；22 动作 / 15 含 moves / 185 采样；39 帧 / 25 观察；N-01 PASS（5 步）、N-02 PASS（7 步）、N-03 FAIL（10 步）；P0 `I-01`“笔记保存成功反馈与实际持久化不一致，重开应用后修改丢失”；`ux_findings` 1 项 |
| 停止运行 | `r-20261225T032102Z-9d34`：点击“停止全部”后 1.73 s 出现“操作已停，正在核验”；6.08 s 退出码 2（三窗 BLOCKED，`missing` 2/4/2，`report.json` 生成，`control.json` 存在） |
| 断线运行 | `r-20261225T032525Z-c2d2`：经本地 HTTP 代理（127.0.0.1:8791→8790）仅切断浏览器 SSE；0.06 s 出现“正在重连 · 最后更新于 11:25:30”，三窗保留最后可信快照，1.38 s 恢复“实时”；运行正常完成（completed，退出码 1，PASS 2 / FAIL 1） |
| 重判运行 | `t088-rejudge`：notes-app `--mode good` + 真实 DeepSeek/Chrome；退出码 2；11.9 s；R-01 BLOCKED / missing `impossible_probe` / issue null |
| 录屏（主运行） | `.tapjury/t088/visual/live/wb-live-1440.webm`：1440×900，真实 Chrome 原速未剪辑，容器 **55.92 s**（页面墙钟 57.41 s，6,997,869 bytes，VP9）；页面相对 **4.45–37.56 s** 三窗同屏连续 **33.11 s**（≥15 s，含等待、真实并发、一次用户换位 page_rel 7.54 s［视频 6.74 s，标定 `video_t = page_rel − 0.80 s`］与终局）；无取景缩放；`live/keyframes/01..09`（+`03b`）为对齐抽取帧 |
| 官网录屏 | `.tapjury/t088/visual/homepage-flow-1440.webm`（5,101,613 bytes，1440×900 原速：构建 3.4 s → 1× 样例 16.5 s → 滚动三段 → 页尾） |
| 服务端口（仅回环） | notes-app buggy/good 8765；`tapjury serve` 8790（官网/实况/回放/报告，均使用默认 replay-dir）；公共探针临时端口（port 0）；断线代理 8791。结束时 8765/8790/8791 与公共探针端口均无监听，无残留服务进程 |
| 产物 | `.tapjury/t088/{scripts,logs,runs,visual,fixtures,tmp}`；本文件；`.tapjury/t088/visual/README.md` |

## 2. 全量 pytest 与抖动复测

- 全量命令：`cd ~/orca/workspaces/TapJury/tjqa && TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q`
  - 日志 `.tapjury/t088/logs/pytest-full.log` → 尾行 **`974 passed, 5 skipped in 455.77s (0:07:35)`**，`EXIT=0`（一次通过，无失败；较 T-084 的 955 增加 19 项 T-086/T-087 新增用例；5 项 skip 为既有 live/真实 Jev 门控，无 deselected）。
- 抖动复测：针对本轮修改涉及的测试文件 `tests/web/test_live_v3.py`、`tests/report/test_visual_v3.py` 复跑 →
  日志 `.tapjury/t088/logs/pytest-new-tests-rerun.log` → **`45 passed in 102.49s (0:01:42)`**，`EXIT=0`。

## 3. B-01 修复复验（实况 / 回放 6 秒时间线、轨迹毫秒、非阻断项）

独立脚本 `.tapjury/t088/scripts/check_fixes.py`（真实 `tapjury serve` + 真实 Chrome 1440×900，报告 `.tapjury/t088/logs/fixes-report.json`，**32/32** 通过）。真实运行侧的补充校验见 `analyze_live.py` 的 `timeline.live_anchor_monotonic_and_real_ms`、`r9.hit_time_real_ms`、`postrun.trace_frame_offsets_real_ms`（`live-analysis.json`，**42/42**）。

### 3.1 真实样例回放（`/live/r-20261222T123852Z-b13f?replay=1`，seek 索引 51 = seq52）

- 事件：`samples/replay-demo/live/events.jsonl[51]` 为 `status`（seq 52，`ts=2026-12-22T12:39:02Z`，`ts_ms=1797943142332`）；窗口 `[1797943136332, 1797943142332]`（6 s）。
- 三窗底栏实测（`fixes-report.json.b01_sample`）：
  - `data-anchor`：N-01 / N-02 / N-03 均为 **`1797943142332`**（`mode=time`，`data-window-ms=6000`），非整秒 `1797943142000`。
  - 分段位置（DOM 实测 vs 真实 `ts_ms` 真值，偏差单位 pp）：

| 动作 | 实测起点 / 终点（%） | 真值（%） | 偏差 |
| --- | --- | --- | --- |
| N-03 step1 fill | 19.25–22.22 | 19.25–22.22 | 0.00 / 0.00 |
| N-03 step2 click | 36.12–39.45 | 36.12–39.45 | 0.00 / 0.00 |
| N-03 step3 close_app | 52.63 | 52.63 | 0.00 |
| N-03 step4 open_app | 72.47 | 72.47 | 0.00 |
| N-01 step1 click | 20.45–23.88 | 20.45–23.88 | 0.00 / 0.00 |
| N-02 step1 fill | 74.97–77.80 | 74.97–77.80 | 0.00 / 0.00 |

  - 全部 16 个 DOM 条目（8 段 + 8 标记）与按 `ts_ms` 独立计算的期望 **0 偏差**（≤0.25 pp 容差内 0.00），无按事件条数生成。
  - 同秒不同毫秒动作不再重合：N-03 s1（`…37665`）22.22 vs N-01 s1（`…37765`）23.88（差 1.66 pp）；N-01 s2（`…40098`）62.77 vs N-03 s4（`…40680`）72.47（差 9.70 pp）；N-02 s1（`…41000`）77.80 vs N-01 s3（`…41165`）80.55（差 2.75 pp）。
  - R10 底栏：seek 0（`latest`/空锚点/3 按钮/≤1 高亮）、76 → `1797943146482`、84 → `1797943147265`、96 → `1797943149282`、108 → `1797943163559`、回 51 → `1797943142332`；每次均 **3 个按钮、恰好 1 个高亮、`.user-tl` 宽 96 px**。`check_replay.py` 固定样例多次 seek/重播（`sample1440.seeks_3users_le1_highlight`、`sample390.bottom_bar_3users_54px`、`restart_keeps_3users`）亦通过（3 按钮 / 1 高亮 / 96 或 54 px）。

### 3.2 轨迹详情毫秒与命中时间

- 真实样例回放（seek 至 N-03 第 7 步观察，行内 `.win-trace` 打开抽屉；回放模式下工具栏 `#btn-trace` 隐藏，入口为窗口内“轨迹 ›”）：10 条活动帧文本逐字等于按 `run_started.ts_ms=1797943132841` 与各帧 `data.ts_ms` 计算的 `活动帧 #k · 采集 +X.XXs · 间隔 Nms`（首帧 `+3.43s`、`间隔 0ms`，随后 `+4.69s/1259ms`、`+5.51s/818ms` 等）；窗口 `data-last-hit-ts = 1797943147265` 等于第 7 步点击动作 `ts_ms`（非整秒；图片节点仅在活动帧视图设置该属性，快照视图为空符合实现）。
- 真实运行 `r-20261225T032004Z-f399`：后置轨迹抽屉（N-01）`frameLines` 过滤后 11 条与事件 `run_started.ts_ms`/`data.ts_ms` 独立计算逐字一致（`+3.91s/0ms`、`+5.64s/1733ms`、`+6.78s/1131ms` …，`trace_frames_ms.ok=true`）；9 次含 `hit` 的点击窗口 `dataset.lastHitTs` 观测集合 = 9 个动作 `ts_ms` 集合（`1798168813222` … `1798168821239`，无一整秒，`r9.hit_time_real_ms` PASS）。

### 3.3 实况模式锚点：`ts_ms` 优先 + 单调（迟到/旧事件不回退）

- 真实运行 DOM 采样（990 样本）：27 个锚点全部 ∈ 事件 `ts_ms` 集合、按用户时间序列**单调不减**、`ms_precision=true`、`second_aligned_all=false`；三用户共享同一锚点；与 `ts_ms` 期望逐项 0 偏差（19 条目、8 段、`stable_within_anchor=true`）。例：锚点 `1798168820292`（`2026-12-25T03:20:20.292Z`）。
- 受控实时流（`tests/web/live_stub_server.py`，真实 Chrome）：`ts` 整秒 + `ts_ms` 毫秒的事件 → 锚点 `…605250`（非 `…605000`）；观察 `…606400`；迟到旧观察（+9.5 s 旧步）与重复旧动作（+4 s）被拒 → 保持 `…606400`；被接受活动帧 +6.6 s → `…606600`，旧步帧（事件 +9.9 s）被拒 → 保持；被接受状态 +8.25 s → `…608250`，较早状态 +7.0 s 不回退 → 保持 `…608250`。序列 `[+5250, +6400, +6400, +6600, +6600, +8250, +8250]` 单调（`b01.live_anchor_monotonic_stale_rejected`）。
- 时间戳优先级与无 `ts_ms` 旧事件兼容由 `tests/web/test_live_v3.py::test_v3_timeline_ms_priority_and_legacy_ts_only_replay` / `test_v3_timeline_real_sample_ms_anchor_and_action_segments` / `test_v3_timeline_live_anchor_monotonic_and_rejects_stale_events` 覆盖（全量与抖动复测均通过）。

### 3.4 非阻断修复抽查（N-01/N-02/N-05/N-06/N-13）

| 项 | 复验结果（真实 Chrome） |
| --- | --- |
| **N-01 过去轨迹仅当前页** | 真实样例回放 N-03 第 7 步开轨迹抽屉：`.past-trails` 可见、5 条路径步骤 `['1','2','5','6','7']`（均为当前页，当前步完整保留）；第 8 步关闭占位时 `hidden`、0 条。双页 stub（A→B 导航后第 3 步）：仅 `['2','3']`，第 1 步旧页路径被排除。 |
| **N-02 数字签仅空闲可见时可聚焦** | 1440：隐藏/操作中（`cursor is-press`）时 `tabindex=-1`、`aria-hidden=true`；空闲后 `tabindex=0`、`aria-hidden` 移除，聚焦出现 `is-idle is-peek` 且姓名签不透明度 1、文本“小禾”；新动作后自动失焦并恢复 `-1/true`；`tag-in-head`（满幅目标）空闲仍 `-1/true`，30 次 Tab 无一次落到 `cursor-sign`。390：次窗 mini 数字签 `display:none`、`tabindex=-1`；主窗 small 空闲为 `tabindex=0`。 |
| **N-05 令牌变量** | 计算值：`--lj-action-hover` 默认 `rgb(24, 55, 209)`（#1837D1）、`--lj-action-pressed` `rgb(20, 43, 159)`；将 `--action-hover/--action-pressed` 覆盖为 `rgb(1,2,3)/rgb(4,5,6)` 后立即跟随；`live.css` 源码含 `var(--action-hover, #1837D1)`/`var(--action-pressed, #142B9F)`，无 `var(--hover,`/`var(--pressed,`。 |
| **N-06 普通窗无浮动阴影** | 真实样例回放 1440（N-01 选中为主窗）：选中窗 `box-shadow = rgb(32, 69, 245) 0px 0px 0px 2px`（仅 2 px 深蓝外环）；N-02/N-03 普通窗均为 `none`。 |
| **N-13 换位不重启涟漪/焦点** | 由新增测试 `test_v3_swap_does_not_restart_running_ripple_or_focus_animation`（45 项复跑通过）与真实运行换位（`layout.swap_once_preserves_identity_time`：N-03 切主窗保持步骤/光标百分比、无聚焦态；换位后涟漪/焦点计数无重复）佐证；真实运行 9/9 次点击各 1 涟漪。 |

## 4. B-02 / B-03 修复复验（官网 390 再放大、搭建中 resize 复位、N-04/N-07/N-08/N-14）

独立脚本 `check_fixes.py`（真实 `tapjury serve` + 真实 Chrome，`fixes-report.json` 32/32）。

### 4.1 B-02：390×844 三窗均可原位放大（N-03 再放大）

真实 `tapjury serve` 首页、`reduced_motion="reduce"`、`has_touch=True`、390×844；`scrub=650` 基线 `sampleTime=10750`、`active=N-03`、N-03 `(16,594,358×188)`、N-01/N-02 `(16/200,464,174×120)`、三窗 step 5/4/6、src `step-0005/0004/0006.png`。逐路径结果（每条均校验 `active=目标`、`activeElement=该窗`、目标 `(16,594,358×188)` 且 expand 隐藏、另两窗 `(16/200,464,174×120)` 且 expand 可见、`time=10750`、`scrub=650`、三窗 `step/src/task/slot/name/user` 全部不变）：

| 路径 | 结果 |
| --- | --- |
| 按钮：初始 N-03 → 点 N-01 展开 → 点 N-03 展开 | N-01 激活后 N-03 再次激活：**通过**（N-01 回小窗） |
| 窗头点击（N-01 激活时点 N-03 窗头） | **通过** |
| 窗体中心点击（N-03 窗体中心） | **通过** |
| 键盘 Enter（聚焦 N-03 展开按钮） | **通过** |
| 键盘 Space（聚焦 N-03 展开按钮） | **通过** |
| 触控 tap（N-01 展开 → N-03 展开） | N-01 **通过**、N-03 **通过** |

新增测试 `test_v3_mobile_window_reexpand_all_three_real_chrome` 亦覆盖并复跑通过。

### 4.2 B-03：搭建进行中 resize 几何复位 + 继续到 3320 ms 交接

真实 `tapjury serve` 首页、fake clock、1440×900 起，推进至 1900 ms（`state=running`、`demoTime=1900`、`building=true`、grid 600 px）后 `set_viewport_size`；每次校验三窗几何、无越界、进度保留、`data-build-*` 保持、3 指针、无样例图/样例指针，再推进 200→2100、1220→3320 交接（同批窗口节点未重建、三图 `step-0000.png`、2 次 100 ms 时钟步进中 `sampleTime` 仅 +100 ms）。

| 场景 | resize 后实测三窗（x,y,w×h） | 期望误差 / grid | 交接（3320 ms） |
| --- | --- | --- | --- |
| 1440×900 → **1280×800** | N-01 `(552,140,328×240)`、N-02 `(896,140,328×240)`、N-03 `(552,396,672×288)` | 全 0 px、原地内联复位为 `0,0/344,0/0,256`，grid 544 px，无越界；指针 26×30（c1/c3 ibeam，c2 arrow） | `state=sample`、`layerHidden=true`、同批节点、`step-0000.png`×3、`samplePointers=0`、`delta=100` |
| 1440×900 → **390×844** | N-01 `(16,464,174×120)`、N-02 `(200,464,174×120)`、N-03 `(16,594,358×188)` | 全 0 px、grid 318 px、无横向溢出；指针 18×20.8 | 同上；`delta=100` |
| 1440×900 → **1440×800（仅高度变化）** | N-01 `(632,164,360×260)`、N-02 `(1008,164,360×260)`、N-03 `(632,440,736×324)` | 与 900 高时锚点完全一致（0 px），grid 600 px | 同上；`delta=100` |
| 1350 ms 拖拽中 → 1280×800（附加） | N-01 `(552,140,356.34×237.55)`、N-03 `(552,412,662.92×272)`，仍 `is-dragging` | c1/c3 指针↔右下边误差 **0.01 px**；1550 ms 对齐线 `x=1224`、N-03 右边 1224、c2 cross 贴分界线 | 交接 `state=sample`、3320、锚点 0 误差、`step-0000.png`×3 |

新增测试 `test_v3_build_resize_midbuild_relayouts_anchors_and_handoff_real_chrome`（1280/390/1440×800）与 `test_v3_build_resize_during_drag_keeps_pointer_edge_alignment_real_chrome` 复跑通过。

### 4.3 N-04 / N-07 / N-08 / N-14 抽查

| 项 | 实测（真实 Chrome） |
| --- | --- |
| **N-04 极窄重排无横向溢出** | 195×844：`scrollW=195=vw`，头部换行（高 81 px）、隐藏次要状态（`display:none`）、工具行在品牌下方、标题高 57.2；320/640/720/390：`scrollW==vw`、头部 56 px、状态可见、标题 ≤96 px；全部关键控件/三窗在视口内、开始按钮高 48。 |
| **N-07 指针描边 6/4 与移动端比例** | 示范指针 1440：26×30、viewBox `0 0 26 30`、外描边 `stroke-width=6` #121C38、内描边 `4` #FFFFFF、热点偏移 ≤0.5；390：18×20.8（高/宽 1.156=30/26）、同 6/4；样例指针（减弱动效定格）1440 26×30、390 18×20.8，均通过。 |
| **N-08 基线拖拽指针/任务同步** | 2080–2330 ms 8 个采样：`taskShift=[6, 5.39, 3, 1.31, 0.51, 0.13, 0.02, 0]`，`ptrShift` 与逐点完全相同，最大误差 **0.0 px**（≤2 px 要求），单调下降，起点 6、终点 0。 |
| **N-14 焦点环** | 官网：Tab 到 skip-link / brand-link，`:focus-visible` 命中，`outline 2px solid transparent`、`outline-offset 2px`、`box-shadow = rgb(255,255,255) 0 0 0 2px, rgb(32,69,245) 0 0 0 5px`（白 2 + 外环 3）；报告页 `/report/r-20261222T123852Z-b13f` 保持原环：`outline 2px solid rgb(25,27,30)`、offset 2px、`box-shadow = rgb(255,255,255) 0 0 0 4px`。 |

## 5. 最终候选同候选材料（官网 + 真实三窗实录 + 回放/报告 + 回归）

### 5.1 官网（真实 `tapjury serve` + 真实 Chrome；`check_site.py`，`.tapjury/t088/logs/site-report.json` **153/153**）

- 服务：`tapjury serve --port 8790 --runs-dir .tapjury/t088/tmp/site-runs`（**不传 `--replay-dir`**）；`/api/health` → 200 `{"ok":true,"public":false,...}`；`/api/runs` 列出固定样例 `r-20261222T123852Z-b13f`（`source="replay"`）。全程无 console/page error、无 4xx/5xx（样例不可用为脚本注入 404 模拟）。
- 三档首末/构图：`hero-first-{1440,1280,390}.png`、`hero-final-{1440,1280,390}.png`；三档锚点与设计 §3.1 偏差全 **0 px**（导航 72/64/56、左列/输入组、右侧阶段栏/三窗/播放栏、390 `.url-field` 等）；标题唯一、强调色 `rgb(32, 69, 245)`；30 项 token 计算值逐一匹配；实际计算样式正确；27 组对比度：文本最低 **5.20∶1**（pass_on_passbg；muted_on_canvas 5.33）、主按钮白字 6.50、身份表 5.77/6.37/7.12/5.40/5.73、轮廓最低 **4.20∶1**（boundary on canvas，≥3）；品牌 `favicon/logo-mark/logo-mark-dark/logo` sha256 **4/4** 与 `1ea9409` 一致。旧版对照 `old-1ea9409-vs-new-d0f005e-hero-1440.png`（旧暖灰 `#F8F8F4` / 新冷白 `#F7FAFF`）。
- 3320 ms 搭建：1440 关键帧 0.30/0.85/1.35/1.55/1.90/2.55/3.10/3.40 s 全部命中（实测 demoTime 314/864/1364/1581/1914/2564/3114/3331 ms）；0.30 三箭头聚拢；0.85 小禾 pen 选框 + 阿迅输入“连”+ 小岚拖边；1.35 两人同时拖 N-01/N-03（笔尖↔边 0.01 px）；1.55 对齐线 x=1368；1.90 间距 16 / 360×260；2.55 任务全成；3.10 二次聚拢；3.40 交接（层隐藏、真实 `step-0000.png`×3、样例指针 0、无双层光标）。390 约束 0 违例（笔尖/姓名签均在画布内）。
- 输入让路/键盘/减弱动效/重播/200%：聚焦 `#url-input` 后 **4.4 ms**（<80 ms）同步定稿、保留焦点/值/滚动；人数改 4 即时；Esc / Enter 跳过 / 点击窗体均可跳过；减弱动效直达定稿且暂停“继续”可显式播放；重播仅显式（回顶/滚动/切页签不自动重播，`playCount` 保持 1）；200% 缩放（720×450 CSS 视口）6 项通过（无横向滚动、标题一次、门控/播放/证据/页尾返回保留输入）。
- 滚动三段：证据段 `done`、`playCount=1`，E09/E10 签“E09 · 第 7 步 · +15 秒 / E10 · 第 9 步 · +17 秒”、关闭刻度“第 8 步 · +16 秒 · 关闭”、两图 536×371.06、OCR 北门/已保存/东门、390 先 E09 后 E10 且进入视口才标注；问题段 recess 底、P0 展开、示例复选框 disabled 未勾选；Skill 段深墨蓝底、三行观看/问题/复测、链接指向回放/报告/复测、宿主默认折叠；页尾返回输入保留；快速滚过/回滚各计数仍 1。
- 首页 1× 样例 R9：交接 3.44 s，样例时长 **16,538 ms** 自动播完一次（终局 N-01 第 6 步 / N-02 第 6 步 / N-03 第 10 步、按钮“重看”、无可见样例指针）；三用户各 5 段真实移动（预期 5/5，`runsAllMove`、`runsInBounds`、`runsLandingOk` 全真，空闲漂移 0，无移动中切步）；落点随 `moves` 动态移动。
- 模型设置/计划预览/样例不可用：面板外观/告知/空密钥本地校验/伪密钥真实 `/api/models/test` 返回 401 且不回显完整密钥/全局清除/关闭返回表单；未配置时“开始测试”以 `need-model` 打开并保留网址；真实 `/api/analyze` 计划预览（摘要“目标 本地笔记 · 计划让 3 名 AI 用户试用 · 已选必测 3 项 · 探索 1 项 · 默认仅使用测试数据。”、3 用户、A-01..A-03、无错误框；因未在浏览器输入真实密钥，`#plan-mode` 显示“拟使用模型：未配置”）；注入 404 显示“样例暂不可用 · 重试”且表单可用，重试恢复三图 1280×800 并保留网址。
- 材料：`visual/site/` 56 张 + `visual/homepage-flow-1440.webm`（5,101,613 bytes）。

### 5.2 真实三用户主运行 `r-20261225T032004Z-f399`（真实 DeepSeek；`live-analysis.json` **42/42**）

- 运行：`status=completed`、`model_mode=deepseek`、退出码 1、37.52 s、首链接 2.5 s；119 事件（`seq` 1–119 连续：`run_started 1 / case_started 3 / frame 39 / observation 25 / status 25 / action 22 / verdict 3 / run_finished 1`）；动作 `click 9 / fill 6 / close_app 2 / open_app 2 / done 2 / blocked 1`；15 个含 moves 动作共 185 采样点，全部满足 `action.seq < frame.seq < observation.seq`；判定 N-01 PASS（5 步）、N-02 PASS（7 步）、N-03 FAIL（10 步，P0 `I-01`）；`report.json.runtime = local-chrome · deepseek`。
- 录屏与关键帧：`visual/live/wb-live-1440.webm`（1440×900 原速未剪辑，容器 55.92 s / 页面墙钟 57.41 s / 6,997,869 bytes）；40 ms 采样 990 个样本；页面相对 4.45–37.56 s 三窗同屏连续 **33.11 s**（828/828 个样本三窗均在屏且已加载，含 N-03 关闭占位 2 段，无空白窗/半幅）；用户主动换位一次于 page_rel 7.54 s（视频 6.74 s，主窗 N-01→N-03；`video_t = page_rel − 0.80 s` 由 `build_visuals.py` 对录屏主窗箭头蓝→青自动标定）；关键帧 `keyframes/01..09` + `03b-swap-after`（01 等待、02 首活动帧、03 换位前、03b 换位后 N-03 主窗、04 N-03 第 7 步保存活动帧、05 约 520 ms 后快照 北门+已保存、06 应用已关闭占位、07 操作已停正在核验、08 终局 PASS×2/FAIL+看问题+查看报告、09 终局保持；已人工查看 01/03/03b/04/05/06/07/08 及 OCR 复核）。
- 布局与信息：1440×900 顶栏 68、窗区 (24,84,1392,752)，主窗 N-03 862×752（x24），右列 N-01/N-02 514×358（x902，y84/y454，间隔 12）、底栏 64；换位后主窗 N-03 保持步骤与光标百分比（`cursorLeft 62.5%`），未进入聚焦态；顶栏“实况”1 次、无“回放”；“实际模式：本地隔离 Chrome · DeepSeek”；运行编号、查看报告（`/report/r-20261225T032004Z-f399`）；窗头来源标记恒 1 个且“步骤快照/活动画面”宽度均 64.0；状态集合 {等待下一步, 操作中, 操作已停，正在核验, 浏览器已关闭, 已结束}；判定徽标 PASS/FAIL（N-03 带“看问题”）；终局统计 活跃 0 / 排队 0 / 已验证 3/3 / 已发现问题 1 / 阻塞 0。
- 底栏 6 秒共同时标：990 样本切换项恒 3、标签 `01 小禾 / 02 阿迅 / 03 小岚`、`.user-tl` 宽恒 **96 px**、`aria-pressed` 恒 ≤1、`data-window-ms=6000`；共享锚点、同一锚点内几何稳定；27 个锚点全为真实 `ts_ms` 且单调；锚点 `1798168820292` 样本 19 条目/8 段与真实毫秒公式 **0 偏差**（`timeline.items_match_real_times`）。`wb-timeline-1440.png`、`wb-timeline-midrun-1440.png`、`wb-timeline-390.png`。
- 多光标 swarm：三档箭头 big 26（深 6/白 4、`drop-shadow(rgba(18,28,56,.25) 0 2px 4px)`）、small 22（5/3）、mini 16（390 次窗）；身份色每窗唯一且正确（N-01 `rgb(38,81,250)` / N-02 `rgb(255,107,61)` / N-03 `rgb(8,196,155)`；大窗出现蓝+青、小窗三色齐）；姓名牌底色=身份色、字色配对色，对比 **5.77 / 6.37 / 7.12∶1**，字号 13/12；423 可见样本均在画幅内、静止避让 0 重叠、**按压瞬时重叠 0**（152 个重叠检查样本，其中 135 静止）；14 次 idle 切换 **680–741 ms** 出现，832–886 ms 数字签完全显示且为同色底 `01/02/03`、原姓名签淡出；短尾 188 样本最长 **80 px**（big）/ **52 px**（small），全部可反算回本动作真实 `moves`（0 跨动作/空闲漂移），反馈后 131–165 ms 淡出；9 次点击各 1 个 `.ripple`、`animationstart` 9/9（差 14–33 ms）、直径 38/30、`lj-ripple 0.32s cubic-bezier(0.16,1,0.3,1)`、由 8.0 px 增长至满径（N-03 s5 首个 40 ms 采样在 +33 ms 为 23.3 px，反映采样相位而非缺陷）；6 次 fill 焦点框外扩 3 px、误差 0.04–0.05 px、`lj-focus-in 0.1s`、约 517–558 ms 后 dim 至 0.45、下一动作前清除；全运行落点/焦点框/指针误差最大 **0.06 px**；空闲漂移 0。
- R9/R2/R1/OCR：15/15 含 moves 动作 `action→frame→observation`；9 次点击移动期间 112/112 样本仍显示旧快照（新图 0 提前）；6 次输入移动期间同样保持旧图；活动帧停留 **479–562 ms（p50 519）**（`r2` 计 18 段 480–563 ms、p50 519；R11 显示段 21 个含初始/结束帧），随后接替同 step 快照；关闭应用占位 2 段（36/38 样本，光标隐藏、无旧画面），重开使用新页 `step-0004/0009.png`；无白屏帧；OCR：N-01 s1 `出门清单`、N-01 s3 `已保存`、N-02 s3 `灵隐`、N-02 s4 `已保存`、N-03 s7 `北门+已保存`、N-03 s9 `东门` 快照全部可读，活动帧在 N-02 s3/s4、N-03 s9 命中，所有快照均在命中反馈后 517–564 ms 出现（活动帧未见新文字者由 500 ms 后快照纠正）；9 步各 1 次涟漪且在移动/他人事件/重渲染后不重播。
- R11：39/39 帧真实 JPEG 1280×800；内容包围盒 `bbox_w_frac=0.9992`、`bbox_h_frac=0.7338`；相对同 step 快照 `scale_w/scale_h = 1.0 / 1.0`；异常 0（无半幅/缩角/空白）；显示审计 40 ms 样本中活动帧 271/271 为 1280×800、光标越出内容包围盒 0；`keyframes/03..08`、`wb-focus/zoom/overview` 已人工查看无缩角/错位。
- 后置交互：focus N-01（主窗放大至 1136×752、右列短名“阿迅/小岚”无省略、按钮“原尺寸”）；zoom 原尺寸（fit 1280×800、按钮“适配画面”）；overview 回到总览（主窗 N-03、`live-grid` 无 `is-focused`）；trace N-01（标题“01 小禾 的操作轨迹”、4 个采样折叠、11 活动帧链接、6 快照链接、11 条毫秒偏移）。
- 回放（新运行 `/live/r-20261225T032004Z-f399?replay=1`）：1440 顶栏“回放”一次/无“实况”、seek 0 三窗“等待空位”；静态 seek N-03 s7/s9、N-02 s4、N-01 s2 均为对应 `step-000X.png`（`data-frame-step` 一致、1280×800）、来源“步骤快照”、0 涟漪/无短尾、指针映射 **0.01 px**、N-01 s2 焦点框误差 dx 0.0 / dy 0.01 px（2 px 边框、外扩 3、opacity 1、无 dim）；终局 PASS/PASS/FAIL+看问题；播放/暂停/重播（`1 / 119`）；1280 主窗 780×664、右列 448×316.75（fit 446×278.75）、顶 64/底 60；390 主窗 358×304.5、次窗 174×141.5（y420.5）、底栏 3 项各 54 px 恰 1 高亮、缩略条 3 项恰 1 高亮、点次窗换位保持步骤/图/高亮、N-01 s2 焦点框误差 0.01 px；R9 1× 回放：N-03 s7 移动 9 样本全旧图→涟漪→活动帧→**524 ms** 快照（游标误差 0.00）、N-01 s2 填 15 样本旧图→焦点框→活动帧→**501 ms** 快照；减弱动效 0 移动/0 短尾/涟漪 `none/0s`、静态定位、活动帧→快照 649 ms。
- 固定样例回放 R10（`/live/r-20261222T123852Z-b13f?replay=1`）：多次 seek 0/84/76/96/32/108/回 84 与重播，每次 3 按钮、1 高亮、96 px；N-03 s7/s9 对应 `step-0007/0009.png`、N-02 s4 `step-0004.png`、N-01 s2 `step-0002.png`，静态无涟漪/短尾，坐标映射 **0.01 px**（N-03 s7、N-02 s4、N-01 s2 焦点框）；N-03 窗截图 OCR `已保存`/`北门`/`东门`；390 各 seek 3 用户各 54 px、缩略 3 项 1 高亮、坐标 0.01 px；减弱动效静态回放；R9 回放：固定样例 N-03 s7 **547 ms**、N-01 s2 **502 ms**。
- 报告页：`/report/r-20261225T032004Z-f399` 与 `/report/r-20261222T123852Z-b13f` 在 1440/1280/390 均无水平滚动、0 console/page/4xx、无密钥泄漏；保持 `body.report-page` 原报告样式（`web/report/**` 相对 `1ea9409` 无改动）；新运行报告含“本地隔离 Chrome / DeepSeek / PASS / FAIL / N-03 / 第 7 步 / 第 9 步 / 北门 / 东门 / 已保存 / 关闭并重开”，`I-01` 展开可见影响/原证据 step-0007/0009/步骤与复测；样例报告保持 E09/E10、+15/+16/+17、北门/东门。
- 停止：`r-20261225T032102Z-9d34` 点击“停止全部”后 **1.73 s** 出现“操作已停，正在核验”（N-03 首动作前），**6.08 s** 退出码 2；三窗 `⏸ 阻塞 BLOCKED` + “看缺少的证据”（missing 2/4/2）；`control.json` 存在；`wb-stop-pending-1440.png`、`wb-stop-final-1440.png`。
- 断线：`r-20261225T032525Z-c2d2` 仅切断浏览器 SSE；0.06 s 出现“正在重连 · 最后更新于 11:25:30”，三窗保留最后可信快照（src 相同、1280×800、窗框矩形一致、无空白/拉伸），1.38 s 恢复“实时”；运行正常完成（completed，退出码 1，PASS 2 / FAIL 1，N-03 至第 15 步）；`disconnect.json` 7/7（唯一 console 错误为切断 SSE 的 `ERR_EMPTY_RESPONSE`，属注入操作预期）。

### 5.3 关键回归与补充（`audit-zoom.json` 12/12、`rejudge.json`、`public-probe.json`）

| 项 | 结论 | 证据与数值 |
| --- | --- | --- |
| 重判夹具 | **PASS** | `.tapjury/t088/fixtures/plan.rejudge.json`（同形夹具，notes-app `--mode good` 8765 + 真实 DeepSeek/Chrome）：退出码 **2**、11.9 s；R-01 **BLOCKED**、`missing` 含 `impossible_probe`、`issue=null`、`counts.blocked=1`、`issues=[]`、`ux_findings=[]`、`model_mode=deepseek`、29 事件 `seq` 连续、8765 关闭（`logs/rejudge.json`） |
| `--public --port 0` / CGNAT | **PASS** | 真实 `tapjury serve --public --port 0`（剥离模型凭据、合成会话密钥）：启动成功；`/api/health` → `{"ok":true,"version":"0.1.0","runs_dir":null,"allow_remote":false,"public":true}`；`POST /api/analyze` 目标 `http://100.64.0.1/` 与 `http://[::ffff:100.64.0.1]/` 均 **400 `target_not_allowed`**；SIGINT 退出码 0、端口关闭（`logs/public-probe.json`） |
| 样例脱敏与未改动 | **PASS** | `samples/replay-demo`：65 文件 / **1,387,933 bytes**；23 证据 PNG + 29 活动帧 JPEG 全 1280×800；109 事件（22 动作 / 15 含 moves / 181 采样 / `action→frame→obs` 15/15 / `seq` 连续）；13 个文本工件扫描主目录路径/邮箱/`sk-`/Bearer/环境令牌字面量命中 **0**；`git status samples` 空、`git diff 1ea9409..d0f005e samples` 空；`web/**` 旧样例引用 0 |
| 200% 缩放 + 旧版对照 | **PASS** | 720×450 CSS 视口 7 项通过（无横向滚动、标题 1 次、模型门控宽 500、样例播放/暂停、证据 1280×800、页尾返回保留输入、无错误）；旧版 `1ea9409` 对照图 `old-1ea9409-vs-new-d0f005e-hero-1440.png`（旧 canvas `#F8F8F4`、新 `#F7FAFF`） |
| `tapjury serve` 默认 replay-dir | **PASS** | 不带 `--replay-dir` 启动：`/api/runs` 列出 `r-20261222T123852Z-b13f`（`source=replay`）；官网/回放/报告/新运行列表均可用（`site-report.json.servers`、`replay-report.json.runs_listed`） |

## 6. 视觉材料索引（供 TJProduct T-080 §6 签收）

完整索引见 **`.tapjury/t088/visual/README.md`**；材料根目录 **`/Users/jerrystark/orca/workspaces/TapJury/tjqa/.tapjury/t088/visual/`**。

- **官网** `visual/site/`（56 张）：`hero-{first,final}-{1440,1280,390}.png`；`build-1440-{0300,0850,1350,1550,1900,2550,3100,3400}.png`、`build-390-*.png`；`old-1ea9409-vs-new-d0f005e-hero-1440.png`；`input-yield-1280.png`、`input-yield-count-1280.png`；`reduced-motion-1440.png`；`evidence-1440-{mid,done,section}.png`、`fix-1440-{mid,done}.png`、`skill-1440-{mid,done,hosts-open}.png`、`evidence-390-{running,save,reopen}.png`、`footer-1440.png`；`flow-1440-*.png`（交接/样例/滚动）；`model-settings-1280-{open,test-result,cleared}.png`、`model-gate-1280.png`、`plan-preview-1280{,-top}.png`、`sample-unavailable-1280.png`、`sample-recovered-1280.png`、`zoom200-720*.png`。
- **官网录屏** `visual/homepage-flow-1440.webm`（5,101,613 bytes，原速 1440×900：进入→搭建→交接→1× 样例→滚动三段→页尾）。
- **真实三窗实录** `visual/live/wb-live-1440.webm`（6,997,869 bytes；容器 55.92 s；三窗同屏连续 33.11 s；运行 `r-20261225T032004Z-f399`）；关键帧 `visual/live/keyframes/01-waiting-1440.png`、`02-activity-first-1440.png`、`03-swap-1440.png`、`03b-swap-after-1440.png`、`04-N03-save-step7-1440.png`、`05-N03-save-snapshot-1440.png`、`06-closed-placeholder-1440.png`、`07-pending-verify-1440.png`、`08-final-verdicts-1440.png`、`09-end-hold-1440.png`。
- **实况/回放状态与报告**：`visual/live/wb-{activity-first,waiting,closed,swap,pending-verdict,live-end,focus,zoom,overview,trace}-1440.png`；`wb-stop-{pending,final}-1440.png`；`wb-disconnect{,-recovered,-final}-1440.png`；`wb-timeline{,-midrun}-1440.png`、`wb-timeline-390.png`；`replay-run-1440-*.png`、`replay-run-1280.png`、`replay-run-390*.png`、`replay-sample-1440-*.png`、`replay-sample-390-*.png`、`replay-sample-reduced-1440.png`、`replay-r9-*.png`；`report-run-{1440,1280,390}.png`、`report-sample-{1440,1280,390}.png`。
- **数据**：`visual/live/data/{timeline-1440,actions-ripples-focus-dwell,frames-analysis-summary,ocr,key-numbers,stop-disconnect}.json`；原始日志/JSON `logs/{fixes-report,site-report,live-analysis,frames-analysis,replay-report,disconnect,rejudge,public-probe,audit-zoom,pytest-full,pytest-new-tests-rerun}.json|log`。
- **建议签收顺序**：先静音 1× 看 `wb-live-1440.webm`（不看事件表），再对照 `keyframes/01..09` 与 `live-analysis.json`；官网看 `homepage-flow-1440.webm` + `build-1440/390-*.png` + `evidence/fix/skill-*.png`；最后 `hero-*`、`old-1ea9409-vs-new-*`、报告页与模型/计划截图。

## 7. 缺陷与观察清单

- **F-xx：本轮未发现新增缺陷（0 项阻断、0 项新增非阻断缺陷）。** T-084 记录的 F-01（姓名牌按压动画 110 ms 内亚像素轻擦）在本次真实运行中**未复现**（`live-analysis.json.tags.press_transient_count = 0`，152 个重叠检查样本含按压样本 0 重叠，423 个可见姓名签样本 0 问题）——保留为已知极低概率观察，非阻断；代码层按下缩放未改，如极端时序仍可能出现，建议后续可抵消缩放或略增间距。
- **O-01（方法说明：B-01 独立探针的取样口径）**：40 ms DOM 采样下，N-03 第 5 步涟漪首个采样出现在 +33 ms（23.3 px），其余 8 次在 +3–28 ms 采到 8.0–16.7 px；增长均单调到满径（38/30 px）。`analyze_live.py` 的涟漪增长判据按“早期采样（≤16 px 或首采延迟 ≤55 ms）+ 单调 + 达 90% 满径”判定，避免把采样相位误判为缺陷。
- **O-02（方法说明：录屏时钟标定）**：本次 `wb-live-1440.webm` 容器 55.92 s / 墙钟 57.41 s，Playwright 录屏起始相对 `page_created` 有额外开销；`build_visuals.py` 用 DOM 换位时刻（主窗 N-01→N-03，page_rel 7.54 s）对录屏主窗箭头蓝→青（视频 6.74 s）自动标定 `video_t = page_rel − 0.80 s`（不同于 T-084 的 0.25 s）。关键帧抽取后以 OCR/人工复核 01/03/03b/04/05/06/07/08 状态一致。
- **O-03（说明：运行内容差异）**：本次 DeepSeek 运行与 T-084 同计划同 buggy 应用但步骤编号/文案不同（N-01 5 步、N-02 7 步、N-03 10 步；事件结构 119 条；issue 标题“笔记保存成功反馈与实际持久化不一致，重开应用后修改丢失”；换位目标 N-03；计划预览为 3 项必测）。`analyze_live.py`/`check_replay.py` 的断言已按真实事件动态推导（目标步骤/坐标/焦点框/OCR 键值/换位目标/轨迹帧数），无放宽语义。
- **O-04（方法说明：三处 QA 注入/模拟，与 T-084 同）**：① 样例不可用：Playwright 拦截样例 `events.jsonl` 返回 404；② 断线：本地 HTTP 代理仅切断浏览器 SSE（运行本身在服务端继续并完成）；③ 计划预览：浏览器内占位 `isReady/getModelConfig` 绕过门控，使 `/api/analyze` 不带密钥、由服务端环境注入的 DeepSeek 真实规划（页面显示“拟使用模型：未配置”）；④ 重判夹具中 `impossible_probe` 为既有夹具断言，用于验证 BLOCKED 路径。以上均在日志/截图中可追溯。
- **O-05（说明：B-03 验证使用 fake clock）**：`check_fixes.py` 的搭建 resize 用注入 `window.__clock/__step` 精确停在 1900/2100/3320 ms（与 T-087 测试同法），真实 `check_site.py` 另以真实时钟抓拍 0.30–3.40 s 关键帧（实测 314–3331 ms）相互印证；390 布局在真实时钟下 0 违例。
- **O-06（说明：旧版对照与 200% 缩放）**：旧版对照使用 T-070 在 `1ea9409` 上的同视口截图；200% 以 720×450 CSS 视口近似（未用系统 Cmd+ 缩放动画）。
- **O-07（说明：回放模式下轨迹入口）**：回放模式工具栏隐藏实况专用按钮（`#btn-trace` 在 `.bar-live.live-only`），轨迹抽屉入口为窗口脚部“轨迹 ›”（真实样例回放已用该入口验证毫秒偏移与命中时间）；实况模式两者均可用。

## 8. 未测与限制

- **真实 Jev 动作模型**（`deepseek+jev`）与 **Coding Agent 三宿主真实会话**（Codex / Claude Code / DeepSeek Harness）：本机无凭据/宿主，**BLOCKED**（沿用 T-061/T-064/T-067/T-070/T-084）。页面“Jev 未启用/不会静默降级”、三宿主“尚未逐一实测”文案与结构由全量 pytest 覆盖。
- **非 Chrome 浏览器与设备**：Safari/Firefox/Edge、iOS/Android 真机、Windows、真实窄屏触控与软键盘未测；390/195 为 Chrome 设备视口模拟。真实屏幕阅读器与系统级“减弱动效”偏好未测（使用 Playwright `reduced_motion="reduce"`）。
- **真实网络断线/服务中断**：以本地代理切断浏览器 SSE 模拟；未测试真实 Wi-Fi 断开或服务端崩溃后的长时重连退避。
- **错位/比例不一致图片守卫**：真实运行帧全 1280×800 未触发错误分支；由 `tests/web/test_live_v3.py::test_v3_coordinate_mapping_resize_zoom_and_mismatched_image_guard`（全量通过）覆盖。
- **首页后台标签页切换、样例进度条真实拖拽手势**：未单独实测（已测显式重播/重看、快速滚动与回滚、页尾返回、200% 与减弱动效）；`document.hidden` 暂停逻辑由代码/测试覆盖。
- **真人“静音 1×”终签**：本文件 §5/§6 为 QA 复看与材料整理；设计 §6 要求的“由 TJProduct 先看 1× 连续画面再复看锚点”仍需产品人工签收。
- 录制帧率受 Playwright（25 fps）约束；关键动作时刻以 40 ms DOM 采样与 25 ms 回放采样为准。

## 9. 证据与复现

- 脚本：`.tapjury/t088/scripts/{check_fixes,check_site,run_live,analyze_live,check_replay,run_disconnect,run_rejudge,probe_public,check_audit_zoom,build_visuals}.py`（均在 `.tapjury/t088/**`，未入库）。
- 日志与报告：`.tapjury/t088/logs/{pytest-full.log,pytest-new-tests-rerun.log,fixes-report.json,check-fixes.out,site-report.json,check-site.out,live-meta.json,live-dom.json,live-analysis.json,analyze-live.out,frames-analysis.json,replay-report.json,check-replay.out,disconnect.json,rejudge.json,public-probe.json,audit-zoom.json,build-visuals.out}`。
- 视觉材料索引：`.tapjury/t088/visual/README.md`；官网 `visual/site/`（56 张 + `visual/homepage-flow-1440.webm`）；实况/回放 `visual/live/`（`wb-live-1440.webm`、`keyframes/01..09`（+`03b`）、状态/停止/断线/回放/390/报告截图、`data/*.json`、`visual-index.json`）。
- 运行目录：`.tapjury/t088/runs/{r-20261225T032004Z-f399, r-20261225T032102Z-9d34, r-20261225T032525Z-c2d2, t088-rejudge}`。
- 复现顺序：`pytest -q` → `check_fixes.py` → `check_site.py` → `run_live.py` → `analyze_live.py` → `check_replay.py` → `run_disconnect.py` → `probe_public.py` → `run_rejudge.py` → `check_audit_zoom.py` → `build_visuals.py`（各脚本自起/自停服务，端口 8765/8790/8791/0；结束后无残留）。

## 10. 结论

候选 **`d0f005ebf2eb7a1a480156439e18c0e8da82c404`** 的 T-080 视觉优化 v3（含 T-086 B-01/N-03 毫秒时间线修复与 T-087 B-02/B-03/N-04/N-07/N-08/N-14 修复）在真实 Chrome、真实 `tapjury serve` 与真实 DeepSeek 三用户运行上**通过确认验收**：全量 pytest **974 passed, 5 skipped**（复测 45 passed）；B-01/B-02/B-03 逐项复验全部通过且无回归（`fixes-report.json` **32/32**）；官网 **153/153**、实况 **42/42**、回放/报告 **50/50**、补充 **12/12**、断线 **7/7**、重判/公共探针/样例审计/停止全部通过；无阻断缺陷、无新增 F-xx，T-084 的 F-01 本运行未复现（0/423）；仅有 O-01..O-07 方法说明。剩余 BLOCKED/未测项（真实 Jev/三宿主、非 Chrome 与真机、真实断网、人工静音终签）见 §8。建议由 TJProduct 以 **`.tapjury/t088/visual/live/wb-live-1440.webm`**、**`.tapjury/t088/visual/homepage-flow-1440.webm`** 与 **`.tapjury/t088/visual/README.md`** 完成 T-080 §6 最终人工视觉签收。
