# T-070（TJQA 执行 worker）：最终候选 `1ea9409` R11 复验 + 新三窗原速实录（供 T-030R3）+ 全量回归

## 0. 文档性质、结论与边界

- 本文件是 TJQA 执行 worker T-070 的最终候选验收记录，对象为候选 **`1ea940986abd5ab0d1fc0ac3871f665a73cfff96`**（`main`；分支 `role/tjqa`）。覆盖：A. 全量 pytest；B. T-069 R11 修复（过滤缩放/错位 CDP screencast 活动帧 + 实况页尺寸防御）在真实三用户 notes-app buggy 运行 **T-070-WB**（真实 Chrome 无头 1440×900 原速录屏 + 40 ms DOM 采样 + 全帧 OCR）上的帧级/录屏级/显示级复验；C. R9/R2/R10/内容级（B-01/F-03）与 R1/R6/R7 非回归；D. 最终候选真实 `tapjury serve` 下的官网三视口、样例回放 R9、报告页；E. 样例脱敏审计、重判夹具、`--public`/CGNAT 回归；F. 视觉材料与观察项清单。
- **结论：通过（R11 修复在真实运行与录屏上验证有效；无阻断缺陷；1 项非阻断行为观察 O-01、1 项体验观察 U-01 及若干测量/OCR 说明见 §12）**。
  - **R11（T-030R3 重点）：PASS**。T-070-WB 全部 **34/34** 张 `live/frames/<case>/*.jpg` 均为真实 JPEG 1280×800；逐帧内容包围盒 `bbox_w_frac` 全为 **0.9992**、`bbox_h_frac` 全为 **0.7338**，与同动作 `evidence/<case>/step-XXXX.png` 的内容比例 `scale_w/scale_h` 全为 **1.0/1.0**；**异常帧 0**（T-067 型内容缩左上/半幅/右侧空白帧 0）。同一检测器在阳性对照 T-067 运行 `r-20261222T135912Z-2e33` 的 31 帧中恰好命中 1 帧（`N-02/f-000009.jpg`：bbox_w 0.4414、bbox_h 0.3688、scale 0.4418/0.4992、命中点落在内容包围盒外），30 帧正常全部放行（特异度验证）；同一录屏审计在 T-067 录像上命中该异常段（w_frac 0.3757），在 T-070 录像上 **0 异常**（138 个 0.2 s 精确抽帧、254 个稳定图像样本；全部 25/25 个活动帧停留段中点抽帧 w_frac 0.8729–0.9746、h_frac 0.7104–0.9276 通过，**含 N-02 第 5 步点击「采购 茶叶」**）。
  - **live.js 尺寸防御未误拒正常帧**：T-070-WB 25 张被显示活动帧（34 帧中其余 9 帧均为同动作 2 帧突发的较早帧被更新帧接替，0 帧被拒）在 **305/305** 个 40 ms 活动帧样本中 `naturalWidth×naturalHeight = 1280×800`；19/19 个含 moves 动作均正常先显示活动帧；40 ms 样本中光标/涟漪位置落在活动帧内容包围盒内 **0 违例**（T-067 对照为 13 个样本越界，全部属于 `f-000009`）。
  - **其余项全部通过**：全量 pytest **`929 passed, 5 skipped in 351.65s (0:05:51)`**（`EXIT=0`）；T-070-WB 运行 `r-20261222T142603Z-3ea1`（退出码 1，N-01 PASS / N-02 PASS / N-03 FAIL，23.04 s）R9 事件顺序 19/19、含 moves 动作 19/19 移动期间旧画面/提前反馈 0、活动帧反馈后 +10–24 ms → 停留 501–507 ms（16 例）/关闭占位提前接替 303–411 ms（N-03 3 例，见 O-01）→ 观察快照 +513–527 ms（16/16 显示且与 observation 截图一致）；内容级 19/19 观察快照含预期 token、活动帧 12 一致 + 1 状态标记差异 + 6 滞后（均 ~500 ms 后由快照纠正，无白屏/1 ms 闪现/旧快照叠加）；R2 活动帧 25/34 帧被显示（501–509 ms）、属性/轨迹/徽标齐全；R10 回放底栏去重 + 回放 R9 四目标（dwell 505–526 ms、2.2 s 静置、静态 seek 立即快照）；官网/证据 E09/E10/flow/报告页 36/36 检查通过；样例脱敏 0 命中；重判退出码 2/BLOCKED/impossible_probe；`--public` health `public=true`、CGNAT 400 `target_not_allowed` 全部通过。
- 真实 Chrome 159.0.8154.113（`channel="chrome"`、无头、`TAPJURY_HEADLESS=1`，1440×900 原速录屏）与真实 DeepSeek 模型 `deepseek-chat`（凭据仅由进程环境注入，**未打印、未写入任何文件/日志/截图**；`.tapjury/t070/**` 与本文件对已注入环境令牌字面量扫描命中 0）。真实 Jev 调用与三宿主真实会话仍如实标为 **BLOCKED**（本机无凭据/宿主，沿 T-061/T-064/T-067 结论）；iOS/Safari/Windows 未测。
- 写入范围：仅新增本文件；脚本、日志、截图、录屏、运行产物均在 `.tapjury/t070/**`（gitignored，不提交）。未修改任何生产/web/样例/测试/配置；发现的问题只记录，不自行修复；仅本地提交 `role/tjqa`，不推送。
- **真实运行说明**：本轮执行 1 次真实三用户 T-070-WB 运行 **`r-20261222T142603Z-3ea1`**（退出码 1 = N-03 FAIL，符合 buggy 基线；23.04 s，比 T-067 的 31.31 s 更快）；本文件全部 T-070-WB 数据、帧/快照、录屏与视觉材料均来自该运行。真实 DeepSeek 本轮规划与 T-067 不同：N-03 在第 2 次保存重开仍见旧内容后重复“打开→改北门→保存→关闭→重开”共 3 轮（15 步，末步 action 为 blocked），报告生成体验观察 U-01（非缺陷）；N-02 为 7 步，其中第 5 步即 R11 重点步「点击《采购 茶叶》」（本轮活动帧为正常全幅的旧“行程”画面，504 ms 后由 `step-0005`“采购/茶叶”接替）。固定样例 `r-20261222T123852Z-b13f` 的回放 R9 抽检仍覆盖 N-02 第 2 步“周六去灵隐”等四目标（§8）。

## 1. 候选、环境与运行约定

| 项 | 实测值 |
| --- | --- |
| 候选 SHA | `1ea940986abd5ab0d1fc0ac3871f665a73cfff96`（开始前 `git status` 干净；`git rev-parse HEAD` 一致，`main` 已合并 `53c2b71` T-069 修复） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不推送） |
| 执行日期 | 2026-12-22（本地 22:17–22:50 UTC+8） |
| 运行时 | Python 3.12（`~/.local/bin/uv`）；Playwright 真实 Chrome 159.0.8154.113 无头；`TAPJURY_HEADLESS=1` |
| 真实模型 | DeepSeek `deepseek-chat`（`run.json.model_mode = "deepseek"`、`report.json.runtime = {"executor":"local-chrome","model_mode":"deepseek"}`；实况页“实际模式：本地隔离 Chrome · DeepSeek”） |
| T-070-WB 运行（规范） | `run_id = r-20261222T142603Z-3ea1`；退出码 **1**（N-03 FAIL，符合 buggy 基线）；耗时 23.04 s、首链接 0.34 s；N-01 PASS（6 步）/ N-02 PASS（7 步）/ N-03 FAIL（15 步，含 3 次关闭/重开与 1 次 blocked action）；`counts` 3/3/3/2/1/0/0；1 项 P0 `I-01`“保存成功后重开应用丢失最新修改”；`ux_findings` 1 项 `U-01`（体验观察，非缺陷） |
| 录屏（T-070-WB） | `.tapjury/t070/visual/wb-live/wb-live-1440.webm`：1440×900，VP9，25 fps，容器 **27.56 s**（页面创建至关闭墙钟 26.92 s，记录墙钟 27.63 s，3,580,556 bytes），原速、未剪辑未加速；页面 rel 1.00–18.47 s 三窗同屏连续 **17.46 s**（≥15 s）；含聚焦（18.47 s）/缩放（18.94 s）/总览（19.42 s）/终局（21.58 s 已结束）/轨迹（23.55 s）/结束态聚焦（24.42 s）；视频时钟 `video_t = page_rel − 0.836 s`（由 3 次 N-03 关闭占位以 0.2 s 精确抽帧 + 0.04 s 边界细化标定，4 候选 0.785–0.865 s） |
| 服务端口（仅回环） | notes-app buggy 8765；`tapjury serve` 8790；`--public --port 0` 临时端口 59275；结束核对 8765/8790 与 59275 无监听，无残留服务进程 |
| 产物 | `.tapjury/t070/{scripts,logs,screens,runs,tmp,visual,fixtures}`；本文件 |

## 2. 逐项结论表

| 编号 / 项 | 结论 | 证据与数值 |
| --- | --- | --- |
| **1. 全量 pytest** | **PASS** | `TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → **`929 passed, 5 skipped in 351.65s (0:05:51)`**，`EXIT=0`；无失败、无抖动复测（`.tapjury/t070/logs/pytest-full.log`）。较 T-067 的 926 增加 3 项（T-069 新增 executor/live 用例），与任务预估 ~930 相差 1 项；5 项 skip 为既有 live/真实 Jev 门控 |
| **2. R11 帧审计（T-070-WB）** | **PASS** | 34/34 帧 JPEG SOF = 1280×800；内容包围盒（非背景像素）`bbox_w_frac` 全为 0.9992、`bbox_h_frac` 全为 0.7338；与同动作 observation 快照 `scale_w/scale_h` 全为 1.0/1.0；异常 **0/34**；点击帧命中点全部在内容包围盒内，目标 box ink 与快照一致（如 N-02 s5 `f-000008` 0.0961 vs 0.0957）。同一检测器对 T-067 阳性对照 31 帧命中且仅命中 `N-02/f-000009.jpg`（bbox_w 0.4414、bbox_h 0.3688、scale 0.4418/0.4992、8 项异常标志、命中点在内容外），其余 30 帧正常。见 §5 |
| **2. R11 录屏审计** | **PASS** | 0.2 s 精确抽帧 138 帧；254 个稳定图像舞台样本（243 快照 + 11 活动帧）`w_frac` 0.8729–0.9746、`h_frac` 0.7104–0.9276，异常 **0**；全部 **25/25** 个已显示活动帧停留段中点抽帧通过（`w_frac` 最小 0.8729、`h_frac` 最小 0.7104），含 N-02 s5 点击「采购 茶叶」（video +5.60 s，舞台内容 bbox 占比正常）；T-067 对照录像同法 19 段命中 1 段异常（`f-000009` w_frac 0.3757）。见 §5.3 |
| **2. R11 live.js 尺寸防御 / 显示审计** | **PASS** | 25 张活动帧在实况显示（34 帧中 9 帧为同动作 2 帧突发较早帧被更新帧接替；0 帧被拒）；305/305 个 40 ms 活动帧样本 `naturalWidth×naturalHeight = 1280×800`；40 ms 样本光标位置落于活动帧内容包围盒内 0 违例（T-067 对照 13 个越界样本全部属于 `f-000009`）；19/19 含 moves 动作均先显示活动帧。T-069 定向用例：`tests/web/test_web_executor.py -k screencast_frame` → 2 passed；`tests/web/test_live_page.py -k t069` → 1 passed（真实 Chrome） |
| **2. B-01/F-03 内容级回归** | **PASS** | 19/19 含 moves 动作“活动帧先显示（反馈后 +10–24 ms，p50 17）→ 501–507 ms（16 例）/关闭占位提前 303–411 ms（N-03 3 例）→ 观察快照 +513–527 ms（16/19 显示；3 例 closed 立即占位）”；16/16 已显示快照与 observation `step-XXXX.png` 一致并驻留；19/19 快照 OCR 含动作预期 token（missing={}）；活动帧内容 12 一致 + 1 状态标记差异 + 6 滞后（N-01 s2/s3、N-02 s1/s3/s5/s6），均在 501–507 ms 后由正确快照纠正；blank=0、无 1 ms 闪现、无旧快照叠新画面、显示步骤单调 0 违例。见 §7 |
| **2. R9 实况时序** | **PASS** | 19/19 含 moves 动作移动期间（149–281 ms）保持旧画面：提前 trace/img 变更 0、提前涟漪 0、提前聚焦 0；12 次 click 各 1 涟漪节点 + 1 `lj-ripple` animationstart，7 次 fill 各 1 次聚焦；活动帧结果在反馈后 +1–24 ms（p50 16）、下一帧 rAF 可见 +12–37 ms（p50 33）；事件顺序 `action.seq < frames.seq < observation.seq` 19/19，31/34 帧在 action→obs 窗口内、3 帧为 case 起始帧（seq 5/6/11，action 前，见 O-02）；显示步骤单调 0 违例；新 step 仅显示本动作最新帧（9 个较早突发帧从未显示）。见 §6 |
| **2. R2 活动帧可见性/属性/轨迹** | **PASS** | 34 帧（N-01 9 / N-02 10 / N-03 15，1280×800，762,421 bytes）中 **25 帧在实况 `img` 显示**：N-01 7/9、N-02 8/10、N-03 10/15；显示区间 501–509 ms（3 例关闭占位前 318/321/419 ms）；40 ms 非关闭采样 1459：活动帧 **305（20.9%）**、步骤快照 1154（79.1%）、closed 68、blank 0（本运行更短、25 个显示段 = 19 含 moves 动作 + 3 起始帧 + 2 done + 1 blocked 致占比 20.9%，每动作样本数仍为 12–13=480–520 ms）；`data-frame-ts/interval/display-latency/index/path` 逐窗 1..7 / 1..8 / 1..10 写入且与事件一致（延迟属性 26–574 ms，观察器 +1 ms；间隔属性 N-01 7/7、N-02 8/8、N-03 10/10 一致）；轨迹 N-01 9 条“活动帧 #1..#9”与 9 个帧事件一一对应、9 个链接指向 `live/frames/N-01/f-000001..9.jpg`；徽标“步骤快照”(0.139 s)→“活动画面”(0.360 s) 0 回退。见 §5.4/§6 |
| **2. R10 回放底栏 + 回放 R9** | **PASS** | 新样例 `/live/r-20261222T123852Z-b13f?replay=1`：1440 多次 seek（007→079→116→007→116→结束）、重播播放/暂停/终点、390 视口 007/079/116/结束，每步 `#user-switch .user-btn`=**3**（N-01/N-02/N-03，U1/U2/U3）、`aria-pressed=true`=**1**、`#mobile-strip .thumb`=**3**（高亮 1）；回放 R9 四目标（N-01 s2、N-02 s2、N-03 s1、N-01 s4）：移动期间 0 提前、焦点/涟漪各 1、活动帧停留 **505–526 ms** → 正确快照 +约 510–545 ms，2.2 s 静置同一快照且整页 OCR 命中新文字（出门清单 / 周六去灵隐+未保存 / 周六在北门集合+未保存 / 已保存），静态 seek 到 observation 事件后 120 ms 立即显示权威快照（`img src`=step-XXXX、`data-frame-step`=期望步、1280 已加载）；0 console/page error。见 §8 |
| **3. 官网与样例（真实 serve）** | **PASS** | 1440/1280/390：`demoState=sample`、样例时长 16,538 ms、徽标“活动画面”、三窗指向 `/runs/r-20261222T123852Z-b13f/...`；链接 `#sample-live-link`/`#sample-full-replay-link` → `/live/r-20261222T123852Z-b13f?replay=1`、报告/复测链接指向新 run；证据段 `done`，图注 `保存后 · E09 · 第 7 步 · +15 秒`（北门，`step-0007`）与 `重开后 · E10 · 第 9 步 · +17 秒`（东门，`step-0009`），3 图 `complete/naturalWidth=1280`；390 无横向溢出；1× 样例回放短录屏（19.65 s）+ DOM 审计 3/3（N-01 标题/保存、N-03 保存：移动期间旧步骤/旧图 9/9/8 样本，`newWhileMoving=0`，指针停止后伴随反馈切新步骤/新图）；报告页 1440/1280/390：`本地隔离 Chrome · DeepSeek`、`PASS 2 FAIL 1 BLOCKED 0 NOT_RUN 0`、N-03 FAIL / I-01 P0 / E01–E10 / 第 7/8/9 步 / 北门→东门、旧引用 0、0 错误；36/36 检查通过。见 §9 |
| **3. 样例脱敏审计** | **PASS** | `samples/replay-demo`：65 文件 / 1,387,933 bytes；23 证据 PNG、29 活动帧 JPEG（全部 1280×800）、6 会话文件；15 个含 moves 动作、181 采样；`action→frames→observation` 15/15；13 个文本工件扫描主目录路径/邮箱/`sk-`/Bearer 命中 **0**；环境令牌字面量命中 0；`web/**` 旧 `r-20261222T112158Z-97db`/E11/+11/+13/`step-0012` 全 0，`tests/**` 旧引用仅负向断言；`all_ok=true`（`.tapjury/t070/logs/sample-audit.json`） |
| **4. 关键回归：重判** | **PASS** | `t070-rejudge`（notes-app `--mode good` + 真实 DeepSeek/Chrome）：返回码 **2**、8.45 s；R-01 **BLOCKED**，`missing` 含 `impossible_probe`，`issue=null`，`counts.blocked=1`，`issues=[]`、`ux_findings=[]`，`model_mode=deepseek`，事件 29 条 `seq` 连续；8765 已关闭（`.tapjury/t070/logs/rejudge.json`）。候选相对 T-067 仅 `tapjury/web/executor.py` + `web/live/live.js` 两处生产代码（及 README/测试/文档）变更，核心 runner/planner/report/样例未变 |
| **4. 关键回归：`--public` / CGNAT** | **PASS** | `tapjury serve --public --port 0`（剥离模型凭据、合成会话密钥）：0.15 s 启动（端口 59275），`GET /api/health` → 200 `{"ok":true,"version":"0.1.0","runs_dir":null,"allow_remote":false,"public":true}`；`POST /api/analyze` 目标 `http://100.64.0.1/` 与 `http://[::ffff:100.64.0.1]/` 均 **400 `target_not_allowed`**；SIGINT 退出码 0、端口关闭（`.tapjury/t070/logs/public-probe.json`） |
| **2. R1/R6/R7 非回归** | **PASS** | R1：12 次点击命中各 1 节点/1 动画、0 重复/重启、窗口重挂 3 加/0 删；R6：聚焦/缩放/结束态右栏短名“阿迅/小岚”完整（`shortFits=true`、`hasEllipsis=false`、角色在下一行）、缩放态按钮“适配画面”；R7：终局 N-01“第 6 步 操作结束 ✓ 通过 PASS”、N-02“第 7 步 操作结束 ✓ 通过 PASS”、N-03“第 15 步 操作已停 ✗ 失败 FAIL”，无“受阻”，顶栏“活跃 0 · 排队 0 · 已验证 3/3 · 已发现问题 1 · 阻塞 0”，`#runtime-label`“实际模式：本地隔离 Chrome · DeepSeek”，`#report-link` → `/report/r-20261222T142603Z-3ea1`，`#replay-badge` 隐藏，0 console/page 错误、0 失败请求（host 仅 `127.0.0.1:8790`）。见 §11 |

## 3. 全量 pytest

- 命令：`cd ~/orca/workspaces/TapJury/tjqa && TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q`
- 日志：`.tapjury/t070/logs/pytest-full.log` → 尾行 **`929 passed, 5 skipped in 351.65s (0:05:51)`**，`EXIT=0`（一次通过，无失败、无抖动）。
- 说明：5 项 skip 为既有 live/真实 Jev 门控（无凭据）。较 T-067 的 926 passed 增加 3 项（T-069 新增 executor metadata/SOF 单测与 live 真实 Chrome 用例）；与任务预估 ~930 相差 1 项，全量用例执行完毕、0 失败、无 deselected。
- T-069 R11 定向用例补充：`TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest tests/web/test_web_executor.py -q -k 'screencast_frame'` → `2 passed, 47 deselected in 2.36s`；`tests/web/test_live_page.py -q -k 't069'` → `1 passed, 45 deselected in 2.58s`（真实 Chrome，验证 640×400 异常帧被拒且保留原画面，以及随后有效 1280×800 帧正常显示）。

## 4. T-070-WB 真实运行与事件顺序

来源：`.tapjury/t070/runs/r-20261222T142603Z-3ea1/live/events.jsonl` 与 `.tapjury/t070/logs/wb-analysis.json`。

- **运行结果**：退出码 1（buggy 基线）；N-01 PASS（6 步）、N-02 PASS（7 步）、N-03 FAIL（15 步，末步为 blocked action）；`counts = {must 3, attempted 3, conclusive 3, pass 2, fail 1, blocked 0, not_run 0}`；issue `I-01`（P0“保存成功后重开应用丢失最新修改”，`report.json` 证据 E01–E13）；`ux_findings` 1 项 `U-01`“重复三次保存并重开”（体验观察，非缺陷；因 N-03 每次重开回退旧内容而重复 3 轮）；运行 23.04 s；运行目录 6 会话文件、28 证据 PNG、34 活动帧 JPEG（762,421 bytes，全部 1280×800；N-01 9/192,033、N-02 10/228,077、N-03 15/342,311；N-03 唯一内容哈希 5 个——3 次重开回到同一旧内容为真实回放；相邻重复哈希 0）。
- **事件流**：132 条，`seq` 1–132 连续，`run_id` 全部一致；类型 `run_started 1 / case_started 3 / frame 34 / observation 31 / status 31 / action 28 / verdict 3 / run_finished 1`；无 `thought`；动作类型 `click 12 / fill 7 / close_app 3 / open_app 3 / done 2 / blocked 1`；含 `moves` 的 click/fill **19 个**，移动采样合计 **237 点**。
- **顺序（`action.seq < frames.seq < observation.seq`）**：**19/19** 含 moves 动作在其 `action` 与紧随 `observation` 之间均有 ≥1 个缓冲 `frame`（0 违例）；**34 个 frame** 中 **31** 个落在 `action → observation` 窗口内，另 3 个为 case 起始帧（seq 5/6/11，在首个 action 之前采集/显示，见 O-02）；全部 34 个 `frame` 事件 `event.ts_ms − data.ts_ms` 为 **1–406 ms**（p50 138，mean 187.41，p90 369），负值 0；`data.ts_ms` 为采集时刻（捕获早于 action 事件 n=28，提前 86–405 ms，p50 217）。
- **帧文件**：34 个事件引用 34 个 `live/frames/<case>/f-0000NN.jpg`（N-01 9 / N-02 10 / N-03 15），全部存在、真实 JPEG、1280×800；逐窗采集间隔最小 229 ms（N-01）、223 ms（N-02）、228 ms（N-03），`<200 ms` 间隔 0；`data.ts_ms` 逐窗单调递增（非单调 0）；相邻帧连续重复哈希 0。

## 5. R11 复验（T-069 修复）· PASS

### 5.1 方法（帧级比例/内容尺度审计）

脚本 `.tapjury/t070/scripts/analyze_r11.py`（系统 Python + PIL；输出 `.tapjury/t070/logs/r11-analysis.json`）；同一脚本对 T-067 阳性对照运行输出 `.tapjury/t070/logs/r11-control-t067.json`。

- **尺寸**：直接解析 JPEG SOF（SOF0–SOF15，排除 DHT/JPG/DAC）得实际宽高，必须为 1280×800；并用 PIL 复核。
- **内容尺度**：对整帧计算“非背景”像素掩码（与 notes-app 背景 `(244,248,251)` 的 RGB 三通道绝对差之和 > 24，2 px 网格采样），取内容包围盒（bbox）与占比：`bbox_w_frac = bbox_w/1280`、`bbox_h_frac = bbox_h/800`、`bbox_right_frac`、`bbox_bottom_frac`。正常全幅页面实测 bbox 为 1279×591–610（`bbox_w_frac=0.9992`、`bbox_h_frac≈0.734`）；T-067 异常帧内容缩左上时 bbox 为 565×295（`bbox_w_frac=0.4414`、`bbox_h_frac=0.3688`）。
- **同 step 对比**：每个帧按其事件 seq 归属所在 `action → observation` 窗口，取该动作的 `observation.data.screenshot`（`evidence/<case>/step-XXXX.png`）作参考；计算 `scale_w/scale_h = 帧 bbox / 参考快照 bbox`。参考快照不可得时（如 close_app 窗口）回退上一 observation 快照或全运行证据快照中位 bbox（本次 28 张证据快照中位 1279×587）。
- **异常规则**（任一命中即异常）：SOF ≠ 1280×800；`bbox_w_frac < 0.85`；`bbox_h_frac < 0.65`；`bbox_right_frac < 0.80`（右侧空白带）；`bbox_bottom_frac < 0.65`（下方空白带）；`scale_w` 或 `scale_h < 0.85`；半幅缩放窗口 `0.30 ≤ scale ≤ 0.65`（T-067 型特征）；`bbox_w_frac < 0.70` 且 `bbox_h_frac < 0.70`（缩左上）；click 动作的 `element_box` 内容 ink < 0.20 而参考快照同 box ink ≥ 0.40（指针/目标落在空白区）；点击 `hit` 点落在内容包围盒外。
- **显示审计**：读取 40 ms DOM 采样，要求每个可见且加载完成的活动帧样本 `naturalWidth/naturalHeight = 1280×800`；把光标/涟漪视口百分比坐标（live.js 以 1280×800 视口百分比定位）映射回帧像素，校验落于该帧内容包围盒内；并核对未显示帧是否都被同动作更新帧接替。

### 5.2 帧审计结果（T-070-WB + T-067 对照）

| 运行 | 帧数 | 1280×800 | bbox_w_frac（min / median） | bbox_h_frac（min / median） | scale vs 同 step 快照（w / h） | 异常帧 |
| --- | ---: | ---: | --- | --- | --- | ---: |
| **T-070-WB `r-20261222T142603Z-3ea1`** | **34** | 34/34 | **0.9992 / 0.9992** | **0.7338 / 0.7338** | **1.0–1.0 / 1.0–1.0** | **0** |
| T-067 阳性对照 `r-20261222T135912Z-2e33` | 31 | 31/31 | 0.4414 / 0.9992 | 0.3688 / 0.7438 | 0.4418–1.0 / 0.4992–1.0068 | **1**（仅 `N-02/f-000009.jpg`） |

- T-067 对照异常帧 `live/frames/N-02/f-000009.jpg` 命中 8 项标志：`bbox_width_shrunk`、`bbox_height_shrunk`、`blank_right_band`、`blank_bottom_band`、`content_scale_below_ref`、`half_scale_matches_T067_pattern`、`corner_shrunk`、`hit_point_outside_content_bbox`；其 `hit=(264,332.25)` 在内容包围盒 (10,8)-(574,302) 外；`click_target_box_blank` 未触发是因为该帧目标 box ink=0.001、参考快照同 box ink≈0.09（列表卡片类控件 ink 基线本身低），但已由 `hit_point_outside_content_bbox` 与缩放规则捕获。其余 30 帧 scale 1.0/1.003–1.007，全部放行。
- **T-070-WB 逐帧要点**（全部 34 帧明细见 `r11-analysis.json` 与 `visual/r11/r11-activity-frames-sheet.png`）：
  - 每帧 bbox 均为 `(0,16/20)-(1278,610)` 型全幅页面；无任何缩左上/右侧空白/半幅帧。
  - 12 个 click 帧的命中点全部位于内容包围盒内；目标 `element_box` ink 与参考快照一致：保存/新建按钮类 0.971–0.990（参考 0.924–0.966），列表项类 0.096–0.199（参考 0.096–0.143；列表中白色卡片与背景色差低于阈值，ink 基线低，帧与快照一致）。
  - R11 重点步 N-02 第 5 步点击「采购 茶叶」：活动帧 `f-000008.jpg`（22,367 bytes）正常全幅（`bbox_w_frac=0.9992`、`bbox_h_frac=0.7338`、scale 1.0/1.0），命中点 `(264, 329.5)`（`element_box` (131,297)-(397,362)）在内容包围盒内，`element_box` ink 0.0961 ≈ 参考 `step-0005` 的 0.0957；`f-000009.jpg`（下一步）同样全幅正常。
  - case 起始帧 `N-01/N-02/N-03 f-000001.jpg`（seq 5/6/11，action 前）亦为 1280×800 全幅；其 step 为空，按全运行证据中位 bbox 校验通过。
- **显示/指针审计（T-070-WB）**：
  - 25 张唯一活动帧被显示（N-01 7/9、N-02 8/10、N-03 10/15）；其余 9 张（N-01 f-000003/f-000006、N-02 f-000003/f-000006、N-03 f-000003/f-000005/f-000008/f-000010/f-000013）逐一双帧突发被同动作更新帧接替（`not_displayed_superseded_count=9`、`not_displayed_other_count=0`），无“正常帧被 live.js 拒绝”的情况。
  - 40 ms 采样中活动帧可见样本 **305/305** 的 `naturalWidth×naturalHeight = 1280×800`（`samples_activity_natural_dims = {"1280x800": 305}`、`displayed_natural_dims_bad=[]`）；光标/涟漪坐标落于活动帧内容包围盒外 **0** 例。
  - 对照 T-067（其采样仅含 naturalWidth）：239 个活动帧样本中 13 个光标落于内容包围盒外，**全部**属于异常帧 `N-02/f-000009.jpg`（光标 `(264,332.2)` 在 bbox (10,8)-(574,302) 外）；正常帧 0 例。

### 5.3 录屏审计（原速 1440×900 录屏逐帧抽检）

脚本 `.tapjury/t070/scripts/analyze_r11_video.py`（输出 `logs/r11-video.json`；对照 `logs/r11-video-control-t067.json`；视觉材料 `visual/r11/r11-video-normal-samples.png` 与 `visual/r11/video-frames/`）。

- **方法**：用 Playwright 自带 ffmpeg 以 `-ss` 精确抽取每 0.2 s 一帧（138 帧；不使用 `-r`，因该 VFR webm 上 `-r` 输出帧时间戳映射不稳定）；用 N-03 三次“应用已关闭”占位区间（DOM page_rel [3.704,4.425] / [8.023,9.068] / [13.504,14.347] s）的关闭态特征（舞台内蓝色/非背景像素骤降）对齐视频时钟，粗定位后以 0.04 s 精确帧细化，得 `offset=0.836 s`（4 个边界候选 0.785–0.865，极差 0.08 s）；逐帧映射到最近 40 ms DOM 样本，仅在稳定显示态（前后 ±220 ms 同 imgSrc 且同 imgRect）审计：总览三窗布局（或聚焦主窗）的可见 `img` 舞台裁切区域，计算内容 bbox 占舞台比例；R11 判定：`w_frac < 0.80` 或 `h_frac < 0.52` 或内容左上偏移（x0>0.12 或 y0>0.12 且 w_frac<0.82）。
- **T-070-WB 全片**：138 个精确帧 → 254 个稳定图像样本（快照 243 + 活动帧 11）；舞台 `w_frac` **0.8729–0.9746**（p50 0.8898）、`h_frac` **0.7104–0.9276**（p50 0.7104）；异常 **0**。状态计数：closed:noimg 6、activity:noimg 14、跳过 focus 侧栏 10 / zoom 6 / trace 或布局切换 9、过渡样本（稳定过滤）115。全程无“页面内容缩左上/空白错位”段。
- **全部活动帧显示段中点抽帧**（以 `imgChanges` 中每个 `/live/frames/` 显示段为准，按 b01 精确 dwell 取中点，精确 `-ss` 抽取）：**25/25 通过**（`w_frac` 最小 **0.8729**、`h_frac` 最小 **0.7104**、异常 0）；含 N-02 第 5 步点击「采购 茶叶」（video_t 5.60 s，舞台 w_frac 0.9746、h_frac 0.9276）、N-01 标题/正文/保存、N-02 输入灵隐/保存/切行程、N-03 北门输入/保存/关闭前后等。每个段的抽帧原图见 `visual/r11/video-frames/seg-*.png`。
- **阳性对照（T-067 录像）**：同一脚本对 `wb-live-1440.webm`（T-067）19 个活动帧显示段 → **18 通过 / 1 异常**，命中的正是 `N-02/f-000009.jpg`（video_t 10.546 s，舞台 `w_frac=0.3757`，低于 0.80）；全片 0.2 s 扫描 391 稳定样本 `w_frac` 最小 0.8729、异常 0（说明 0.5 s 异常段可能落在 0.2 s 稳定样本之间，故“逐显示段中点抽帧”是必要补充；两者并用在本轮 0 异常 + 对照命中 1 段）。
- **指针/涟漪与内容比例一致**：活动帧停留段中点抽帧与 §7 的切换抽帧（`b01-switch-*.png`）显示指针/涟漪落在活动帧正确控件上（如 N-02 s5 命中/涟漪在《采购》列表项、活动帧全幅显示），未出现“指针/涟漪落在空白区”；与 §5.2 的帧级 hit/target box 校验、40 ms 样本光标-内容包围盒校验互相印证。

### 5.4 live.js 图片比例防御未误拒正常帧

- T-069 改动（`web/live/live.js`）：活动帧预加载 `onload` 后校验 `naturalWidth/naturalHeight` 与期望视口（≤2%），不符按加载失败处理并保留现画面；`S.hasFrames` 改为实际显示时置位。
- 本轮真实运行证据：34 帧中 25 帧显示、9 帧为同动作更新帧接替；每个显示活动帧在所有 40 ms 样本（305 个）均为 1280×800；19/19 含 moves 动作的“活动帧先显示 → 快照/关闭占位接替”链路完整（无动作缺失活动帧）；`data-frame-index` 逐窗连续 1..7 / 1..8 / 1..10、`data-frame-path` 与事件路径一致、`data-frame-count` 与显示数一致；徽标“活动画面”在 0.360 s 首帧后保持且终局仍为“活动画面”（回退 0）。
- 定向单测/真实 Chrome 用例通过：`test_screencast_frame_metadata_filter_drops_bad_frames_unit`、`test_screencast_frame_missing_metadata_compatible_and_viewport_follows_session_unit`、`test_live_t069_mismatched_frame_dimensions_rejected_keep_previous_picture`（2 passed + 1 passed，见 §3）。

## 6. R9 实况显示顺序（时序）与 R2 活动帧属性 · PASS

### 6.1 R9 事件顺序与过期暂存

- 19/19 含 moves 动作满足 `action.seq < frames.seq < observation.seq`（`event_order.violations=[]`）；34 帧中 31 帧位于 action→observation 窗口、3 帧为 case 起始帧（seq 5/6/11，见 O-02）。
- **新 step 丢过期暂存**：19/19 动作显示的活动帧均为本动作窗口最后一帧；9 个 2 帧突发的较早帧从未写入 `img`（§5.2 分类）；逐窗显示步骤（活动帧/快照 step 属性）单调回退违例 **0**；每动作窗口内出现的快照仅为本动作 observation 快照（0 例 unexpected/旧快照叠加）。

### 6.2 DOM 时序（移动期间旧画面、反馈一次、结果不晚于反馈）

- 19/19 含 moves 动作均检测到 `.win-action` 的 `正在…` 动画区间（149–281 ms）；区间内 `visualTrace`/`img src` 变更 0、涟漪 0、聚焦 0（`early_display_during_move` 全 0）。
- 反馈恰一次：12 次点击各 1 个 `.ripple` 节点 + 1 次 `lj-ripple` `animationstart`；7 次 fill 各 1 次 `.focus-box` 显示。
- 结果在反馈后显示：活动帧图像切换相对反馈 **+1–24 ms**（p50 16，mean 15.42）；下一帧 rAF 可见 **+12–37 ms**（p50 33，mean 30.53）；权威观察快照 **+513–527 ms**（p50 520，n=16，§7）。

| 用例/步 | 动作 | 移动 ms | 反馈 | 活动帧切换 / 可见 (+ms) | 活动帧 | 停留 ms | 观察快照 (+ms) | 快照驻留 ms | 40ms 样本 活动/快照 | 活动帧内容判定 |
| --- | --- | ---: | --- | --- | --- | ---: | --- | ---: | --- | --- |
| N-01 s1 | 点击「新建笔记」 | 228 | ripple | +10 / +32 | f-000002.jpg | 503 | step-0001.png (+513) | 14 | 12/1 | 一致（空白新建页） |
| N-01 s2 | 在「标题」输入：出门清单 | 236 | focus | +4 / +16 | f-000004.jpg | 501 | step-0002.png (+519) | 129 | 13/3 | 滞后（旧空输入）→快照纠正 |
| N-01 s3 | 在「正文」输入：带钥匙、雨伞和水杯 | 186 | focus | +17 / +33 | f-000005.jpg | 503 | step-0003.png (+520) | 148 | 13/3 | 滞后（旧正文占位）→快照纠正 |
| N-01 s4 | 点击「保存」 | 215 | ripple | +16 / +33 | f-000007.jpg | 504 | step-0004.png (+520) | 246 | 13/6 | 新状态一致（已保存） |
| N-01 s5 | 点击「出门清单 带钥匙、雨伞和水杯」 | 218 | ripple | +15 / +33 | f-000008.jpg | 504 | step-0005.png (+519) | 118 | 12/3 | 内容一致（仅状态标记差异） |
| N-02 s1 | 在「正文」输入：周六去西湖 | 188 | focus | +1 / +12 | f-000002.jpg | 503 | step-0001.png (+520) | 291 | 13/7 | 滞后（周五去西湖）→快照纠正 |
| N-02 s2 | 点击「保存」 | 211 | ripple | +17 / +32 | f-000004.jpg | 504 | step-0002.png (+521) | 232 | 13/6 | 新状态一致（已保存） |
| N-02 s3 | 在「正文」输入：周六去灵隐 | 209 | focus | +21 / +35 | f-000005.jpg | 504 | step-0003.png (+525) | 246 | 12/6 | 滞后（周六去西湖）→快照纠正 |
| N-02 s4 | 点击「保存」 | 211 | ripple | +24 / +37 | f-000007.jpg | 503 | step-0004.png (+527) | 117 | 13/3 | 新状态一致（已保存） |
| N-02 s5 | 点击「采购 茶叶」 | 211 | ripple | +16 / +33 | f-000008.jpg | 504 | step-0005.png (+520) | 131 | 13/3 | 滞后（旧行程）→快照纠正（**R11 重点步，帧正常全幅**） |
| N-02 s6 | 点击「行程 周六去灵隐」 | 149 | ripple | +13 / +34 | f-000009.jpg | 501 | step-0006.png (+514) | 211 | 13/5 | 滞后（采购）→快照纠正 |
| N-03 s1 | 在「正文」输入：周六在北门集合 | 170 | focus | +17 / +28 | f-000002.jpg | 503 | step-0001.png (+520) | 300 | 12/8 | 新状态一致（北门+未保存） |
| N-03 s2 | 点击「保存」 | 214 | ripple | +18 / +33 | f-000004.jpg | 303（closed 立即占位） | —（关闭占位接替；step-0002 文件正确） | — | 8/0 | 新状态一致（北门+已保存） |
| N-03 s5 | 点击「读书会 周六在东门集合」 | 281 | ripple | +19 / +31 | f-000006.jpg | 503 | step-0005.png (+521) | 265 | 12/7 | 一致（读书会/东门） |
| N-03 s6 | 在「正文」输入：周六在北门集合 | 228 | focus | +20 / +36 | f-000007.jpg | 502 | step-0006.png (+519) | 237 | 13/6 | 新状态一致（北门+未保存） |
| N-03 s7 | 点击「保存」 | 208 | ripple | +11 / +19 | f-000009.jpg | 317（closed 立即占位） | —（step-0007 文件正确） | — | 8/0 | 新状态一致（北门+已保存） |
| N-03 s10 | 点击「读书会 周六在东门集合」 | 228 | ripple | +16 / +33 | f-000011.jpg | 507 | step-0010.png (+523) | 641 | 12/16 | 一致（读书会/东门） |
| N-03 s11 | 在「正文」输入：周六在北门集合 | 252 | focus | +16 / +33 | f-000012.jpg | 504 | step-0011.png (+520) | 185 | 13/4 | 新状态一致（北门+未保存） |
| N-03 s12 | 点击「保存」 | 208 | ripple | +22 / +37 | f-000014.jpg | 411（closed 立即占位） | —（step-0012 文件正确） | — | 10/0 | 新状态一致（北门+已保存） |

（“活动帧切换 / 可见”= 活动帧 `img src` 变更 / 下一帧 rAF 可见相对反馈；40ms 样本数来自 b01 逐动作窗口计数，N-03 s2/s7/s12 的窗口样本数分别为 8/8/10 与 0 快照样本。）

### 6.3 R2 活动帧显示与属性（T-070-WB）

- 34 帧中 **25 帧显示**：N-01 7/9、N-02 8/10、N-03 10/15；每帧显示时长（DOM `img src` 变更→下一次变更）：非关闭占位动作 **501–509 ms**（p50 504）；N-03 s2/s7/s12 关闭占位前分别显示 **318/321/419 ms**（`r2_activity` 显示段；b01 以动作窗口计为 303/317/411 ms，见 O-01）；无 1 ms 闪现。
- 40 ms 采样：非关闭样本 1459（N-01 509、N-02 509、N-03 441），活动帧 305（N-01 89 / N-02 103 / N-03 113；20.9%）、步骤快照 1154（79.1%）；关闭占位样本 68；白屏/未完成违规 **0**；徽标“步骤快照”(t=139 ms)→“活动画面”(t=360 ms)，之后 0 次回退。
- 属性：逐窗 `data-frame-ts`/`data-frame-interval-ms`/`data-frame-display-latency-ms`/`data-frame-index`/`data-frame-path`/`data-frame-count` 与事件采集时间、间隔一致（间隔属性 N-01 7/7、N-02 8/8、N-03 10/10 匹配，延迟属性 26–574 ms 与观察器 `Date.now()−ts_ms` 相差 +1 ms，路径全部 `live/frames/<case>/f-0000NN.jpg`，索引逐窗 1..7/1..8/1..10）；`data-last-hit-ts`/`data-hit-ts` 与 12 个点击动作 `hit.ts_ms` 对齐（`all_hit_last_hit_attrs_match=true`）。
- 轨迹抽屉（N-01）：标题“01 小禾 的操作轨迹”，123 行；`活动帧 #1..#9 · 采集 +x.xxs · 间隔 Nms` 9 条，与 N-01 的 9 个 frame 事件一一对应；9 个“打开活动画面”链接指向 `live/frames/N-01/f-000001..9.jpg`；7 个快照链接（`visual/wb-live/wb-live-trace-1440.png`）。

## 7. B-01/F-03 内容级回归 · PASS

来源：`.tapjury/t070/logs/b01-analysis.json`（逐动作 DOM 显示区间 + 40 ms 样本 + 全帧/快照 OCR `.tapjury/t070/logs/ocr.json` + 人工核对 `visual/wb-live/b01-content-pairs-N-0{1,2,3}.png`）。OCR 使用本机 Vision 框架（zh-Hans，`scripts/ocr`）对 34 张活动帧 JPEG 与 28 张证据 PNG 全量识别。

### 7.1 逐动作内容抽样（19/19）

| 用例/步 | 动作 | 先显示活动帧 → 观察快照 | 活动帧内容（OCR/人工） | 观察快照内容（OCR 抽样） | 判定 |
| --- | --- | --- | --- | --- | --- |
| N-01 s1 | 点击「新建笔记」 | f-000002 503 ms → step-0001 +520 ms | 新建空白页（标题/正文占位） | 同（空白新建页+旧列表“还没有笔记”） | 一致（点击无额外视觉变化） |
| N-01 s2 | 在「标题」输入：出门清单 | f-000004 501 ms → step-0002 +519 ms | 空输入占位（滞后） | 标题“出门清单”+“未保存” | 滞后 → 501 ms 后快照纠正 |
| N-01 s3 | 在「正文」输入：带钥匙、雨伞和水杯 | f-000005 503 ms → step-0003 +520 ms | 正文仍“输入正文”占位（滞后） | 标题“出门清单”+正文“带钥匙、雨伞和水杯”+“未保存” | 滞后 → 503 ms 后快照纠正 |
| N-01 s4 | 点击「保存」 | f-000007 504 ms → step-0004 +520 ms | 列表新笔记“出门清单/带钥匙、雨伞和水杯”+“已保存” | 同 | 新状态一致 |
| N-01 s5 | 点击「出门清单 带钥匙、雨伞和水杯」 | f-000008 504 ms → step-0005 +519 ms | 笔记视图“出门清单/带钥匙…”+“已保存” | 同一笔记视图（无“已保存”标记） | 内容一致（仅状态标记显示差异） |
| N-02 s1 | 在「正文」输入：周六去西湖 | f-000002 503 ms → step-0001 +520 ms | 行程“周五去西湖”（滞后） | 行程“周六去西湖”+“未保存” | 滞后 → 503 ms 后快照纠正 |
| N-02 s2 | 点击「保存」 | f-000004 504 ms → step-0002 +521 ms | 行程“周六去西湖”+“已保存” | 同 | 新状态一致 |
| N-02 s3 | 在「正文」输入：周六去灵隐 | f-000005 504 ms → step-0003 +525 ms | 行程“周六去西湖”+“已保存”（滞后） | 行程“周六去灵隐”+“未保存” | 滞后 → 504 ms 后快照纠正 |
| N-02 s4 | 点击「保存」 | f-000007 503 ms → step-0004 +526 ms | 行程“周六去灵隐”+“已保存” | 同（侧栏 OCR 灵隠/灵隐字形差异，编辑器一致） | 新状态一致 |
| N-02 s5 | 点击「采购 茶叶」（**R11 重点步**） | f-000008 504 ms → step-0005 +520 ms | 旧“行程 周六去灵隐”+“已保存”（全幅正常比例，滞后） | 采购“茶叶”笔记视图 | 滞后 → 504 ms 后快照纠正 |
| N-02 s6 | 点击「行程 周六去灵隐」 | f-000009 501 ms → step-0006 +514 ms | 采购“茶叶”（滞后；侧栏 OCR 乱码，编辑器清晰） | 行程“周六去灵隐” | 滞后 → 501 ms 后快照纠正 |
| N-03 s1 | 在「正文」输入：周六在北门集合 | f-000002 503 ms → step-0001 +520 ms | 读书会“周六在北门集合”+“未保存” | 同 | 新状态一致 |
| N-03 s2 | 点击「保存」 | f-000004 303 ms → closed 立即占位（step-0002 未显示） | 读书会“周六在北门集合”+“已保存” | 文件 step-0002：“周六在北门集合”+“已保存” | 活动帧新状态一致；快照被紧邻关闭占位提前接替（O-01） |
| N-03 s5 | 点击「读书会 周六在东门集合」 | f-000006 503 ms → step-0005 +521 ms | 读书会“周六在东门集合” | 同 | 新状态一致 |
| N-03 s6 | 在「正文」输入：周六在北门集合 | f-000007 502 ms → step-0006 +519 ms | 读书会“周六在北门集合”+“未保存” | 同 | 新状态一致 |
| N-03 s7 | 点击「保存」 | f-000009 317 ms → closed 立即占位（step-0007 未显示） | 读书会“周六在北门集合”+“已保存” | 文件 step-0007：“周六在北门集合”+“已保存” | 活动帧新状态一致；快照被关闭占位提前接替（O-01） |
| N-03 s10 | 点击「读书会 周六在东门集合」 | f-000011 507 ms → step-0010 +521 ms | 读书会“周六在东门集合”（重开后旧内容） | 同 | 内容一致 |
| N-03 s11 | 在「正文」输入：周六在北门集合 | f-000012 504 ms → step-0011 +520 ms | 读书会“周六在北门集合”+“未保存” | 同 | 新状态一致 |
| N-03 s12 | 点击「保存」 | f-000014 411 ms → closed 立即占位（step-0012 未显示） | 读书会“周六在北门集合”+“已保存” | 文件 step-0012：“周六在北门集合”+“已保存” | 活动帧新状态一致；快照被关闭占位提前接替（O-01） |

### 7.2 汇总与核对

- **先活动帧后快照**：19/19 均先显示本动作窗口最新活动帧（`all_activity_first_then_snapshot=true`、`all_activity_from_action_frames=true`）；16/19 显示 observation 快照（`action_snapshot_displayed=16`）；16/16 已显示快照 src 与同动作 observation `screenshot` 完全一致（`all_displayed_snapshots_match_observation=true`）；3 例 N-03 s2/s7/s12 由 closed 占位提前接替（closed_preempted_actions，O-01），其快照文件 OCR 内容均正确。
- **停留时长**：DOM 活动帧停留（活动帧 src 变更 → 快照/占位接替）**501–507 ms**（非关闭占位 16 例：min 501 / p50 503.5 / max 507；b01 `dwell_ms` n=19 min 303 / p50 503 / max 507）；3 例关闭占位提前接替 **303/317/411 ms**（O-01）；40 ms 样本每动作活动帧 12–13 个（480–520 ms；关闭占位动作 8/8/10 个）。快照出现在反馈后 **+513–527 ms**（p50 520，mean 520.06，n=16）。快照驻留（至下一动作开始/窗口结束，DOM）**14–641 ms**（n=16，min 14 / p50 221.5 / max 641；本运行 LLM 决策快，部分步在快照出现后 14–148 ms 即进入下一动作，移动期间画面仍保持该快照）。
- **结果晚于命中/涟漪**：所有动作的权威结果（正确内容快照）均在命中/涟漪/聚焦反馈之后（+513–527 ms）出现；活动帧本身在 +1–24 ms 出现（12/19 已含新状态或一致内容，6/19 为旧/滞后状态，1/19 仅状态标记差异，约 500 ms 后被快照纠正）。画面/元数据未早于反馈（§6）。
- **无白屏/无 1 ms 闪现/无旧快照叠新画面**：19 动作窗口内 `blank=0`，40 ms 样本序列均为 `[pre_result] → activity_frame×8–13 → step_snapshot×1–16`（或关闭占位）；活动帧最小停留 303 ms（远大于 1 ms）；每动作窗口内出现的快照仅为本动作 observation 快照（0 unexpected）；显示步骤单调（0 违例）。
- **观察快照内容正确性**：19/19 观察快照 OCR 均含动作预期 token（`snapshot_expected_missing={}`）；全运行样本活动帧 20.9% / 步骤快照 79.1% / closed 68 / blank 0。
- **证据**：逐动作源图对照 `visual/wb-live/b01-content-pairs-N-01.png` / `-N-02.png` / `-N-03.png`；原速录屏抽帧 `b01-switch-*.png`（9 个关键动作，含 N-02 s5 点击「采购 茶叶」）；全分辨率关键帧 `visual/wb-live/keyframes/`；录屏 `visual/wb-live/wb-live-1440.webm`。

## 8. R10 回放底栏去重 + 回放 R9（新样例 `r-20261222T123852Z-b13f`）

脚本 `.tapjury/t070/scripts/check_serve.py`（结果 `.tapjury/t070/logs/serve-check.json`，36 项检查全通过；截图 `visual/r10/`、`visual/replay/`）。

- **R10 桌面 1440**：seek 6→78→115→6→115→108（显示 7/109、79/109、116 钳制、7/109、116 钳制、结束）；每一步 `#user-switch .user-btn`=**3**（N-01/N-02/N-03、U1/U2/U3，`#user-switch` 子节点 3、标签互不重复）、`aria-pressed="true"`=**1**、`#mobile-strip .thumb`=**3**（子节点 3、高亮 1）；`all_steps_clean=true`。重播点击后播放中（3/1/3）、暂停（3/1/3）、再拖到终点（3/1/3）均 clean。
- **R10 390×844**：seek 6/78/115/108，每步 3 按钮/1 高亮/3 缩略条/1 缩略高亮；`all_clean=true`。回放全程 0 console/page error、0 失败请求（仅 `127.0.0.1:8790`）。
- **API/文件**：`/api/runs` 唯一 replay 条目 `r-20261222T123852Z-b13f`（completed、has_live/has_report true）；`POST /api/runs/<id>/retest` → **400 `replay_not_retestable`**；`POST /api/runs/<id>/stop` → **404 `run_not_found`**；`evidence/N-03/step-0007.png` 200（28,156 B）、`step-0009.png` 200（27,304 B）、`step-0011.png` 404、`live/frames/N-01/f-000001.jpg` 200（18,912 B）、`live/frames/N-03/f-000011.jpg` 200（21,205 B）、`live/events.jsonl` 200（39,689 B）。
- **回放 R9 内容级抽检**（清空采样器后在动作前一条事件 seek 再播放；`dwell_const_ms=500`）：

| 目标 | 移动期间提前 | 反馈 | 活动帧 | dwell ms | 快照 | 2.2 s 静置（整页/元素 OCR） | 静态 seek 到 observation（+120 ms） | 40ms 样本 |
| --- | ---: | --- | --- | ---: | --- | --- | --- | --- |
| N-01 s2 输入标题 | 0 / 0 | focus×1 | f-000003（+16 ms，可见 +30） | **526** | step-0002（匹配） | “出门清单” True / True | src=step-0002，frame-step=2，第 2 步，1280 已加载 | 14 / 74 |
| N-02 s2 输入灵隐 | 0 / 0 | focus×1 | f-000003（+13 ms，可见 +28） | **507** | step-0002（匹配） | “周六去灵隐”“未保存” True / True | src=step-0002，frame-step=2，第 2 步，1280 已加载 | 13 / 70 |
| N-03 s1 输入北门 | 0 / 0 | focus×1 | f-000002（+20 ms，可见 +34） | **505** | step-0001（匹配） | “周六在北门集合”“未保存” 整页 True / 元素 OCR 误识（“策合/来保存”，源文件与整页均 True） | src=step-0001，frame-step=1，第 1 步，1280 已加载 | 12 / 77 |
| N-01 s4 点击保存 | 0 / 0 | ripple×1 / anim×1 | f-000007（+20 ms，可见 +33） | **524** | step-0004（匹配） | “已保存” True / True | src=step-0004，frame-step=4，第 4 步，1280 已加载 | 14 / 74 |

  - 四目标均 `static_hold_2_2s_same_src=true`、`static_hold_2_2s_step_same=true`（2.2 s 静置期间快照与步骤文字不变，显示新文字/结果）、`snap_seen_while_playing=true`、`final_img_is_observation_snapshot=true`、`final_img_loaded=true (naturalWidth 1280)`、`snapshot_matches_expected=true`、`violations=[]`；抽检后底栏仍 3 按钮/1 高亮/3 缩略条；0 错误。截图 `visual/replay/r9-replay-<label>-{pre,after,static,img,seek-obs}.png`。
  - 注：N-03 s1 的 `element_img_ocr` 对 354×221 小缩略图把“集/未”误识为“策/来”，整页放大 OCR 与源快照文件 OCR 均为 True，且静置/静态 seek 的 `img src`、step、自然尺寸全部正确（§12 O-05）。

## 9. 官网、样例回放与报告页（最终候选，真实 serve）

脚本 `.tapjury/t070/scripts/check_site.py`；结果 `.tapjury/t070/visual/site/capture-log.json`、`flow-audit.json`、`logs/check-site.out`（36/36 检查 true，`all_ok=true`）。

### 9.1 官网三视口（1440×900 / 1280×800 / 390×844）

- 三视口均：`#hero-demo` `demoState=sample`、`sampleDuration=16538`、质量徽标“活动画面”、`#sample-error` 隐藏、0 console/page error、0 失败请求、页面无旧引用（`r-20261222T112158Z-97db`/E11/+11 秒/+13 秒）；`scrollWidth=innerWidth`（1440/1280/390）。
- 链接：`#sample-live-link` 与 `#sample-full-replay-link` → `/live/r-20261222T123852Z-b13f?replay=1`；`#sample-report-link` → `/report/r-20261222T123852Z-b13f`；`#sample-retest-link` → `/report/r-20261222T123852Z-b13f#issues-section`；三窗样例链接指向 `/runs/r-20261222T123852Z-b13f/evidence/N-0{1,2,3}/step-000{6,4,7}.png`。
- 截图：`visual/site/hero-1440.png`、`hero-1280.png`、`hero-390.png`。

### 9.2 证据段（E09/E10）

- 1440/1280：`#evidence-north` `data-state=done`；图注 `保存后 · E09 · 第 7 步 · +15 秒`（“北门”）、`重开后 · E10 · 第 9 步 · +17 秒`（“东门”）；证据文本“周六在北门集合，同帧界面可见‘已保存’”“同一标题《读书会》，正文回到东门集合”；3 张图（`step-0007`×2 + `step-0009`×1）`complete=true, naturalWidth=1280`；2 个“查看原图”链接指向新 run；0 错误（`scroll-evidence-1440.png`、`scroll-evidence-1280.png`）。
- 390：同图注/同 3 图加载、`scrollWidth=390=innerWidth` 无横向溢出、0 错误（`scroll-evidence-390*.png`）。

### 9.3 样例回放 R9 顺序（1× 短录屏 + DOM 审计）

- `visual/site/homepage-flow-1440.webm`（1440×900，约 19.7 s，3,142,691 bytes，无剪辑）：首屏载入 → 样例 1× 完整播放（`playedWall=19,651 ms`，样例 16.54 s）→ 滚动到证据段。
- 25 ms DOM 审计（`visual/site/flow-audit.json`）：
  - **N-01 第 1→2 步（输入标题）**：移动期间 9 个采样全部旧步骤/旧图（step 1 / `step-0001.png`），`newWhileMoving=0`；切换在指针停止后（switchAt t=4139）且伴随聚焦（focus=true）→ step 2 / `step-0002.png`（出门清单）。
  - **N-01 第 3→4 步（保存）**：移动期间 9 个采样全为 step 3 / `step-0003.png`，`newWhileMoving=0`；移动结束后带 1 个涟漪切到 step 4 / `step-0004.png`（已保存）。
  - **N-03 第 6→7 步（保存）**：移动期间 8 个采样全为 step 6 / `step-0006.png`，`newWhileMoving=0`；移动结束后 1 个涟漪切到 step 7 / `step-0007.png`（北门+已保存）。
  - 审计时证据段 `state=done`、图注一致、无旧引用、0 错误。

### 9.4 报告页 `/report/r-20261222T123852Z-b13f`（1440/1280/390）

- `#report-runtime`“本地隔离 Chrome · DeepSeek”（`data-runtime=chrome-deepseek`）；`#counts-row`“PASS 2 FAIL 1 BLOCKED 0 NOT_RUN 0”；结论“先修 1 项 · 笔记保存后重开应用丢失最新修改，回退为旧地点”。
- 用例卡：`N-03 FAIL`、`N-01 PASS`、`N-02 PASS`；问题卡 `issue-I-01`“已处理 P0 数据丢失 I-01 · 笔记保存后重开应用丢失最新修改，回退为旧地点 · 待复测”。
- 关键帧块（1440）：时间线“步骤：第 7 步 +15s 保存 → 第 8 步 +16s 关闭 → 第 9 步 +17s 重开”；差异“变化 北门 → 东门”；两图 `step-0007.png`/`step-0009.png` 均 `complete=true, naturalWidth=1280`；证据 E01–E10 齐；正文含第 7/8/9 步、北门/东门、I-01/P0/数据丢失、DeepSeek；无旧 `run_id`/E11/+11/+13；三视口 0 错误。
- 截图：`visual/report/report-1440.png`、`report-1280.png`、`report-390.png`、`report-frames-1440.png`、`report-keyframes-1440.png`；`visual/site/live-replay-1440.png`（回放页 85/109、3 窗、图片自然宽 1280）。

## 10. 样例脱敏审计与关键回归

### 10.1 `samples/replay-demo` 脱敏与完整性（`scripts/sample_audit.py` → `logs/sample-audit.json`，`all_ok=true`）

- 65 文件 / 1,387,933 bytes；`run_id=r-20261222T123852Z-b13f`；`model_mode=deepseek`、`report.runtime.model_mode=deepseek`；无 `browser/**`；6 个会话文件；23 张证据 PNG；29 张活动帧 JPEG（全部存在、1280×800，628,746 bytes）；事件 109 条、`seq` 连续、无 `thought`；22 个动作，其中 15 个含 moves（181 采样）；`action → frames → observation` 15/15；E08/E09/E10 存在且 `report.md` 关键帧一致；`I-01 P0`；counts 2/1/0。
- **脱敏 0 命中**：13 个文本工件扫描主目录绝对路径前缀、邮箱、`sk-`、Bearer 全部 0；环境令牌字面量扫描 0 文件；全部图片为合成 UI 截图。`web/site/index.html`、`site.js` 旧 `r-20261222T112158Z-97db`/E11/+11 秒/+13 秒/`step-0012.png` 均 0，新 `b13f` 引用齐全；`tests/**` 旧引用仅负向断言。

### 10.2 重判夹具（`scripts/run_rejudge.py` → `logs/rejudge.json`，`all_ok=true`）

- notes-app `--mode good`（8765）+ 真实 Chrome/DeepSeek；夹具 `.tapjury/t070/fixtures/plan.rejudge.json`（同 T-057/T-064/T-067 形：`real_probe` + `impossible_probe`）。
- `TAPJURY_HEADLESS=1 TAPJURY_LLM_MODEL=deepseek-chat uv run tapjury run --plan .tapjury/t070/fixtures/plan.rejudge.json --runs-dir .tapjury/t070/runs --run-id t070-rejudge --json` → **返回码 2**、8.45 s；R-01 **BLOCKED**；`missing` 含 `impossible_probe`；`issue=null`；`counts.blocked=1`；`issues=[]`、`ux_findings=[]`；`model_mode=deepseek`；事件 29 条 `seq` 连续；`real_probe` 有正面证据（第 4 步“复测记录 明天带伞”+“已保存”）；运行后 8765 已关闭。
- **核心未变确认**：`git diff --name-only 5f35f8f..1ea9409 -- tapjury web samples` 仅 `tapjury/web/executor.py`、`web/live/live.js`、`tapjury/web/README.md`、`web/live/README.md`（另 `tests/web/**` 与 `docs/**`）；runner/planner/report/samples 未变，与重判结果一致。

### 10.3 `--public` 与 CGNAT（`scripts/probe_public.py` → `logs/public-probe.json`，`all_ok=true`）

- 剥离 `ANTHROPIC_*`/`TAPJURY_LLM_*`/模型 API key、合成会话密钥。
- `tapjury serve --public --port 0` 0.15 s 启动（临时端口 **59275**）；`GET /api/health` → 200 `{"ok":true,"version":"0.1.0","runs_dir":null,"allow_remote":false,"public":true}`；SIGINT 退出码 0、端口关闭。
- `POST /api/analyze`（带会话 cookie/Host/Origin/`X-Forwarded-Proto`/`Sec-Fetch-Site`）：`http://100.64.0.1/` → **400 `target_not_allowed`**；`http://[::ffff:100.64.0.1]/` → **400 `target_not_allowed`**（“公网模式仅允许可解析到公网地址的 http(s) 目标；禁止回环、私网、链路本地与云元数据”）。

## 11. 非回归抽查（T-070-WB）

- **R1 单涟漪 · PASS**：12 次点击命中各 1 个 `.ripple` 节点、1 次 `lj-ripple` `animationstart`（`hits_with_duplicate=[]`、`max_anim_starts_per_node=1`、`nodes_with_restarted_animation={}`、`extra_ripple_keys={}`）；窗口重挂 3 加/0 删。
- **R6 短名 / 聚焦 / 缩放 · PASS**：18.47–19.42 s 聚焦 N-01 → 缩放 → 总览；右栏 N-02“阿迅/高频用户”、N-03“小岚/回访者”完整（`shortFits=true`、`hasEllipsis=false`、角色位于短名下一行）；缩放态按钮“适配画面”；结束态聚焦右栏仍完整（`visual/wb-live/wb-live-focus-1440.png`、`wb-live-zoom-1440.png`、`wb-live-overview-mid.png`、`wb-live-focus-ended-1440.png`）。
- **R7 判定态 · PASS**：终局 N-01“第 6 步 操作结束 ✓ 通过 PASS”、N-02“第 7 步 操作结束 ✓ 通过 PASS”、N-03“第 15 步 操作已停 ✗ 失败 FAIL”；页面无“受阻”（`bodyHasBlocked=false`）；顶栏“活跃 0 · 排队 0 · 已验证 3/3 · 已发现问题 1 · 阻塞 0”；`#runtime-label`“实际模式：本地隔离 Chrome · DeepSeek”（`local-chrome-deepseek`）；`#report-link` → `/report/r-20261222T142603Z-3ea1`；`#replay-badge` 隐藏；三窗 `img.complete=true, naturalWidth=1280`（`wb-live-end-1440.png`）。
- 0 console error / 0 page error / 0 失败请求（host 仅 `127.0.0.1:8790`）；徽标“活动画面”终局保持。

## 12. 观察项与缺陷清单（只记录，不自行修复）

| 编号 | 级别 / 归属 | 现象与证据 | 影响 / 处理 |
| --- | --- | --- | --- |
| **R11（T-030R3 阻断，候选 1ea9409 复验）** | **已修复（本轮 PASS）** · TJWeb | T-067 运行 `N-02/f-000009.jpg` 内容缩左上约 0.45 倍（bbox_w_frac 0.4414、scale 0.4418/0.4992），实况显示 ~503 ms 且指针/涟漪落空白区。本轮：T-070-WB 全部 34 帧 1280×800、bbox_w_frac 0.9992、scale 1.0/1.0、异常 0；25/25 活动帧显示段录屏抽帧通过；40 ms 样本 305/305 natural 1280×800、光标越界 0；live.js 未误拒正常帧；T-067 阳性对照恰好命中该 1 帧。 | 通过；T-069 修复有效。建议保留 executor metadata/SOF 过滤与 live.js 尺寸防御，并继续纳入真实运行帧审计 |
| **O-01** | 非阻断行为说明 · T-066 closed 规则 / runner 时序 | T-070-WB 中 N-03 s2/s7/s12 点击「保存」后活动帧（新状态“北门+已保存”）分别显示 **303/317/411 ms** 即被紧邻 `close_app` 的 closed 占位立即接替（T-067 为 494 ms）；对应 observation `step-0002/0007/0012.png` 文件 OCR 内容均正确但未在主画面显示。本运行更快（23.04 s vs 31.31 s），close_app 动作+closed 观察到达更早。b01 脚本原 440 ms 关闭前停留启发阈值据此调整为 250 ms（原始 303/317/411 已如实记录；40 ms 样本 8/8/10 个，无 1 ms 闪现/白屏）。 | 符合 T-066 明确保留的“closed 立即占位”语义，非回归；若产品希望关闭前也展示保存后快照，可后续调整 close_app 优先级/延迟；不影响 B-01/R9/R11 通过 |
| **O-02** | 测量/行为说明 · 帧计数 | T-070-WB 共 34 帧：**31 帧**在 `action → observation` 窗口内，另 **3 帧**为 case 起始帧（seq 5/6/11，各 case 首个 action 之前采集），在实况作为初始活动帧显示（509/506/503 ms）。R9 核心 19/19 含 moves 动作顺序全部正确、0 违例。 | 非缺陷；T-067 报告口径“31/31 帧在 action→obs 窗口”在本轮应表述为“31/34 + 3 起始帧”；已如实记录 |
| **O-03** | 非阻断行为 · 内容级 | T-070-WB 活动帧 19 个中 **6 个**（N-01 s2/s3、N-02 s1/s3/s5/s6）显示的是操作前/上一步旧内容（T-067 为 4/17），均在 **501–507 ms** 后由正确观察快照纠正，无持久滞后、无白屏；其余 12 个一致 + 1 个仅“已保存”标记差异。 | 符合 T-066/F-03 修复后语义（活动帧可滞后但 ~500 ms 内被权威快照纠正）；无阻断 |
| **O-04** | 体验观察（非缺陷）· 报告 / N-03 | 因 buggy 基线每次重开回退旧内容，N-03 重复“改北门→保存→关闭→重开”3 轮（15 步，末步 blocked action 后判定 FAIL）；`report.json`/`report.md` 生成体验观察 `U-01`“重复三次保存并重开”（`handled=false`）。N-03 证据 13 张（含 3 次保存/关闭/重开），运行共 28 张证据 PNG、报告 E01–E13。 | 真实 buggy 行为的合理记录，不影响 N-03 FAIL/I-01 P0 判定；非产品缺陷 |
| **O-05** | 测量/OCR 说明 · 回放 R9 / 帧 OCR | 回放 R9 N-03 s1：2.2 s 静置时 354×221 元素缩略图 OCR 把“集/未”误识为“策/来”（`element_img_ocr_has_tokens=false`），但整页 OCR、源快照文件 OCR 均为 True，且静置 src/step、静态 seek（step-0001、naturalWidth 1280）全部正确。T-070-WB 帧/快照 OCR 少量字形差异（灵隐/灵隠、正文末尾光标“｜”）。 | OCR 小图/字形方差，非产品问题；已用整页 OCR + 源文件 + 人工核对交叉确认 |
| **O-06** | 行为说明 · 录屏长度 | 本轮录屏容器 27.56 s（T-067 36.96 s），因真实运行 23.04 s 更快；三窗同屏连续 **17.46 s**（≥15 s）达标，仍含聚焦/缩放/总览/终局/轨迹/结束态聚焦。 | 满足 T-070 录制要求（≥15 s 原速连续 1440×900 三窗同屏） |

## 13. 剩余未测项与限制

- 真实 Jev 调用与三宿主真实会话：仍 **BLOCKED**（本机无 Jev 凭据/宿主；本轮仅验证 DeepSeek `deepseek-chat` 与本地隔离 Chrome）。
- iOS/Safari、Windows 浏览器与真实公网域名部署未在本轮测试（仅本地回环 `127.0.0.1` 与 `--public` 探针）。
- T-070-WB 仅执行 1 次真实运行（DeepSeek 规划与 T-067 不同：N-02 7 步、N-03 15 步三轮回退）；不同负载下 screencast 活动帧内容可能变化（本轮 6/19 活动帧滞后，由 ~500 ms 后权威快照纠正）。R11 本轮未在真实运行中再次出现异常帧，修复有效性由帧审计 + 录屏审计 + T-067 阳性对照 + T-069 单测/真实 Chrome 用例共同佐证。
- 录屏审计全片 0.2 s 抽帧 + 全部 25 个活动帧显示段中点精确抽帧；0.2 s 网格可能漏过 500 ms 以内的异常段（T-067 对照即如此），故以“每个活动帧显示段中点”为主、全片抽样为辅；本报告已如实区分。
- 官网样例回放使用 `samples/replay-demo` 的观察快照序列（非实时活动帧流）；R9 顺序已审计。
- 轨迹抽屉逐帧核对仅抽取 N-01（9/9 匹配）；N-02/N-03 轨迹行数未单独打开抽屉核对（帧事件/文件已逐帧统计）。
- 静态 seek“立即权威快照”通过回放页 seek 到 observation 事件后 120 ms 采样及 T-066 单测覆盖；未单独测 seek 到帧事件中点的瞬时中间态。
- 全量 pytest 含真实 Chrome 用例，本次一次通过（351.65 s）；未重复多轮稳定性测试。

## 14. 产物与复现

- 脚本（`.tapjury/t070/scripts/`）：`sampler.js`（DOM/rAF/40 ms 采样器，新增 `imgNaturalHeight` 字段）、`ocr`（本机 Vision OCR）、`run_wb.py`（T-070-WB 真实运行 + 原速录屏 + DOM 采样）、`analyze_wb.py`（事件顺序/R9/R1/R2/R6/R7）、`analyze_b01.py`（B-01/F-03 逐动作显示区间 + 40 ms 样本 + OCR 内容核对）、`analyze_r11.py`（**R11 帧级比例/内容尺度审计 + 显示/指针审计**，含 T-067 对照）、`analyze_r11_video.py`（**R11 录屏审计**：0.2 s 精确抽帧 + 关闭占位时钟标定 + 逐活动帧显示段中点抽帧，含 T-067 对照）、`build_visuals.py`（切换/内容对照/总览抽帧）、`build_r11_visuals.py`（R11 对照/全帧审计/录屏样本视觉表）、`check_serve.py`（样例 serve、R10、回放 R9 内容级、报告页）、`check_site.py`（官网三视口/证据段/1× flow 录屏与 DOM 审计/报告页/回放页）、`sample_audit.py`、`run_rejudge.py`、`probe_public.py`。
- 关键日志：`logs/pytest-full.log`、`logs/wb-live.json`、`logs/wb-dom.json`、`logs/wb-analysis.json`、`logs/b01-analysis.json`、`logs/ocr.json`、`logs/r11-analysis.json`、`logs/r11-video.json`、`logs/r11-control-t067.json`、`logs/r11-video-control-t067.json`、`logs/serve-check.json`、`logs/site-check.out`、`logs/sample-audit.json`、`logs/rejudge.json`、`logs/public-probe.json`、`visual/site/capture-log.json`、`visual/site/flow-audit.json`、`visual/r11/r11-summary.json`；运行 `runs/r-20261222T142603Z-3ea1`（T-070-WB）与 `runs/t070-rejudge`。
- 视觉材料：`.tapjury/t070/visual/README.md`（索引）——`wb-live/wb-live-1440.webm`（**新三窗原速实录，供 T-030R3**）、`wb-live/wb-live-overview-sheet.png`、`wb-live/b01-switch-*.png`（9 个活动帧→快照切换抽帧，含 N-02 第 5 步点击「采购 茶叶」）、`wb-live/b01-content-pairs-N-0{1,2,3}.png`（19 动作内容对照）、`wb-live/keyframes/`、`r11/r11-activity-frames-sheet.png`、`r11/r11-normal-vs-t067-anomaly.png`、`r11/r11-video-normal-samples.png`、`r11/video-frames/`、`r11/t070-*-normal.jpg`、`r11/control-T-067-N-02-f-000009-shrunk.jpg`、`r10/`、`replay/`、`report/`、`site/**`。
- 复现顺序：`TAPJURY_HEADLESS=1 uv run pytest -q` → `TAPJURY_HEADLESS=1 TAPJURY_LLM_MODEL=deepseek-chat uv run python .tapjury/t070/scripts/run_wb.py` → `analyze_wb.py` → `analyze_b01.py` → `/usr/bin/python3 analyze_r11.py` → `/usr/bin/python3 analyze_r11_video.py` → `build_visuals.py` → `build_r11_visuals.py` → `check_serve.py` → `check_site.py` → `sample_audit.py` → `run_rejudge.py` → `probe_public.py`。
- 停止状态：各阶段结束均停止 notes-app/`tapjury serve`；结束核对 8765/8790 无监听、`--public` 临时端口 59275 已关闭，无残留服务进程。
