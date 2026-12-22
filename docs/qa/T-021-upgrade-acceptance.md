# T-021 升级正式验收记录（候选 `b8422f325aa50c494747dc1f1ed9586cddf8edea`）

## 0. 文档性质与边界

- 本文件是对升级后候选 SHA 的**正式黑盒验收记录**，按 `docs/qa/T-019-upgrade-acceptance.md`（验收计划）与 `docs/product/upgrade/acceptance.md`（验收清单）在同一候选 SHA 上逐条执行，使用**真实 Google Chrome 159.0.8154.113 无头模式**（`TAPJURY_HEADLESS=1`）与**真实模型** `deepseek-flash[1m]`（经本机已配置的 Anthropic 兼容端点；不记录令牌/端点值）。
- 所有真实运行均按规格**单次运行**，如实记录退出码、计数、判定与观察；发现产品问题时只记录与回报，**未修改任何生产代码、样例、测试、根配置或既有运行目录**。
- 唯一改动文件：本文件（`docs/qa/T-021-upgrade-acceptance.md`）。所有运行产物、脚本、夹具、截图位于 `.tapjury/t021/**`（gitignored，不提交）；未触碰 `.tapjury/runs/t008-*`、`t019-*`、`samples/replay-demo`。
- 文档不包含任何令牌/密钥值、真实端点或本机绝对路径；路径统一写作相对路径或 `~/…`。

## 1. 候选、环境与运行约定

| 项 | 实测值 |
| --- | --- |
| 候选 SHA | `b8422f325aa50c494747dc1f1ed9586cddf8edea`（`git merge main` 从 `62a7e9b` 快进到该候选，`git rev-parse HEAD` 一致） |
| 验收日期 | 2026-12-22（UTC 04:23–04:42，本地 12:23–12:42） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不 push） |
| 操作系统 | macOS 27.2.1（Darwin 27.2.0） |
| Python / 依赖 | Python 3.12.15（`uv sync`）；Playwright（Python 包）1.66.1；pytest 9.2.0 |
| Chrome 与模式 | 真实 Google Chrome 159.0.8154.113；`TAPJURY_HEADLESS=1` 无头（Playwright `channel="chrome"`, `headless=True`） |
| 真实模型 | `deepseek-flash[1m]`（本机 `ANTHROPIC_*` 已配置；仅记录模型名） |
| 端口约定（仅回环） | notes-app 8765（good/buggy/fixed 按场景切换）；todo-app 8766；P02 合成页 8767；TapJury 服务 8790（主）/8792（历史兼容与边界临时服务）；L06 代理 8795 |
| 运行目录 | `.tapjury/t021/runs`（主）、`runs-empty`（F-01）、`runs-legacy`（只读副本 `smoke2-buggy`/`t008-buggy`）、`runs-p02`、`runs-p03`、`runs-edge`（空态）；分析结果在 `.tapjury/t021/analyses/` |
| 脚本/夹具/日志/截图 | `.tapjury/t021/{scripts,fixtures,logs,screens}`；截图 132 张 |
| 文档提交 SHA | 见 `git log -1 -- docs/qa/T-021-upgrade-acceptance.md`（本地提交；文档不能包含自身提交哈希） |

**任务书参数与 CLI 契约差异（如实记录）**：任务书 W-B/S/L05 示例命令带 `--run-id <id>` 与 `--live` 同用，但本候选 CLI 明确拒绝该组合（`tapjury: --live 模式下 run_id 由本地服务生成，不能使用 --run-id`，退出码 3）。已先执行原始命令记录退出码 3（未产生任何运行，`.tapjury/t021/logs/wb-literal-cmd.log`），随后用同参数去掉 `--run-id`（并显式 `--runs-dir .tapjury/t021/runs` 与主服务一致）的受支持形式完成真实运行。故 W-B/S/L05 的实际 `run_id` 均由服务生成（下表与正文使用实际值）；`t021-w-buggy` 等仅作为任务书别名引用。

## 2. 结论摘要表

### 2.1 首要演示路径

| 路径 | 实际 run_id | 结论 | 一句话依据 / 证据 |
| --- | --- | --- | --- |
| W-A · 官网/API 自动规划 | `r-20261222T042340Z-985f`（analysis `an-fad251af`） | **PASS**（附自动规划质量观察 O-1） | `/api/analyze` 200（11.54 s）→ `/api/runs` 202；真实运行 2/2 PASS、issues=[]；见自动规划计划 `auto-48e013b0`（2 must + 2 explore，target 本地笔记，seed none），未触发 B 版编辑型 data_loss 属自动规划覆盖范围（非产品缺陷）；报告/实况 0 错误：`.tapjury/t021/logs/wa-*.json`、`screens/wa-*.png` |
| W-B · 固定计划 `run --live` | `r-20261222T042416Z-5e25` | **PASS** | 退出码 1、24.40 s；实况 0 错误；counts 3/3/3, pass 2, fail 1；N-01 PASS、N-02 PASS、N-03 FAIL；恰 1 项 P0 `data_loss`（I-01，N-03/U3，1 次观察，证据 E08/E09/E10/E12）；N-03 真实 `close_app`→`open_app` 读回旧内容；报告页“北门 → 东门”两帧对照；R04 勾选/撤销不改结论；`.tapjury/t021/runs/r-20261222T042416Z-5e25`、`logs/wb-*.json`、`screens/wb-*.png`、`report-wb-*.png` |
| R · 修复后单项复测 | `r-20261222T042559Z-20f1` | **PASS** | 由 W 报告页“复测这一项”经 Web 入口发起（POST retest 已受理并跳转新实况，响应体因页面导航未捕获，见 §3.3）；`retest_of={run_id:r-…-5e25, case_ids:[N-03], target_version_from:B}`；仅 N-03、target C；counts 1/1（PASS 1）；`comparison[0]`：FAIL→PASS、`verified_resolved`、`original_issue_ids=[I-01]`、before E08/E09/E10/E12、after E01/E02/E03；W 目录 535 文件 sha256 前后一致；报告按 counts 推导退出码 0（Web/API 路径无 CLI 退出码）；`.tapjury/t021/runs/r-20261222T042559Z-20f1`、`logs/r-*.json`、`screens/report-r-*.png`、`report-w-*.png` |
| S · CLI live 对照（真实运行） | `r-20261222T042650Z-3a06` | **PASS**（宿主侧见 S01–S03：BLOCKED） | 停主服务后单条命令自动拉起 `tapjury serve` 并清理（8790 结束后不可达）；`run_id`/`live_url`/`report_url` 在 0.17 s 输出（结束 14.90 s）；退出码 0；3/3 PASS、issues=[]、无 data_loss、ux 仅 1 条体验观察；证据覆盖 N-01/N-02/N-03 全部检查点；`live/events.jsonl` 65 条无 `thought`；`status --json` 只读哈希不变；`.tapjury/t021/runs/r-20261222T042650Z-3a06`、`logs/s-*.json`、`screens/report-s-*.png` |
| G · 通用性（todo-app） | `r-20261222T043142Z-7107`（analysis `an-1d93cb7f`） | **PASS** | `/api/analyze` 200（9.86 s）→ target “本地待办”、3 用户、3 must（A-01/A-02/A-03）+3 explore；真实运行：添加“预约体检”、切换“买牛奶”完成状态、全部/未完成/已完成筛选均真实操作；3/3 PASS、issues=[]；报告/下载无“读书会/北门/东门/本地笔记/出门清单”；`.tapjury/t021/runs/r-20261222T043142Z-7107`、`screens/g-*.png` |
| F-01 对照（`/live/assets/*` 404） | 回放 `t019-replay-source4` | **PASS（已修复）** | `/live/assets/live.css`、`/live/assets/live.js` 均 200；真实 Chrome 打开 `/live/t019-replay-source4?replay=1`：0 console/page error、0 ≥400、“回放”徽标、窗口/截图加载、顶部指标、查看报告入口；`logs/phase0-replay.json`、`screens/live-replay-1440.png` |

### 2.2 产品核对表结论总览（明细见 §4、逐条对应见 §8）

| 编号 | 结论 | 一句话依据 |
| --- | --- | --- |
| A01 | **PASS** | `/` 官网 1440/390 渲染、0 错误、仅本机请求；开始测试/回放/真实案例/平台支持/三宿主/文档/GitHub/隐私/App 入口均真实可达；回放带 `?replay=1` 与徽标 |
| A02 | **PASS**（附视觉观察 O-2） | 4 个品牌 SVG 与 tokens 均 200；16 px 明暗底可辨两枚相向指针（12 个 32×32 源渲染 16×16）；字标单行（lines=1）；官网/实况/报告 favicon 与标识引用一致；手机导航截图已出 |
| A03 | **PASS**（官网路径；附缺陷 F-03） | 已连接/断开/恢复状态与恢复指引正确；非回环 analyze 403；官网双击开始测试只发 1 次 analyze、双击确认只发 1 次 runs（+1 运行）；但 API 同 `analysis_id` 两次 POST 创建两个运行（F-03） |
| A04 | **PASS**（排除的运行层未覆盖） | 仅 URL 自动规划（G）与带 `include=["搜索"]`/`exclude=["筛选"]` 规划均实测（include 入 A-02、exclude 无命中）；官网补充/排除表单 UI 走查通过；排除内容运行轨迹未覆盖 |
| A05 | **PASS**（附观察 F-02） | 1/3/5 人分析：固定身份 U1–U5、case 分配正确；5 人真实运行（L05）并发 3→活跃 3 排队 2、5 窗独立会话/资料/证据与 seed 隔离；排队窗无伪造画面 |
| A06 | **BLOCKED**（状态展示 PASS，移除/恢复流程未实测） | `/api/apps/capabilities` 如实返回 desktop blocked（缺 Freefall.app/权限）、android/ios not_verified；`/api/analyze` `app:"desktop"` → 400；官网 App 页如实展示；无 Freefall/真机无法实测移除条件与恢复流程 |
| L01 | **PASS**（附观察 F-02） | W-B 三用户 `case_started` 同一秒、verdict 04:24:29/34/40 → 活跃时间重叠；多张实况截图同一时刻三窗有真实截图/动作；窗头可读、动作与画面逐窗对应；因计划含 U4 探索用户实况渲染 4 窗 2×2（非三窗左大右二，见 F-02） |
| L02 | **PASS**（滚动未覆盖） | 9 次 click 全带真实 `hit`+`element_box`、6 次 fill 全带 `focus`+`element_box`、`close_app`/`open_app` 真实切页；姓名色/标签固定；涟漪只在真实 `hit`；焦点只由 fill 产生（但点击后未清除，见 F-04）；W-B 无 scroll 动作（全部 T-021 事件 0 次） |
| L03 | **PASS** | 以 W-B 事件坐标为基准量取 DOM 显示位置：桌面 0.014 px、聚焦模式 0.006 px、手机竖屏 0.013 px、横屏 844×390 0.0125 px（误差均 ≤2 px；焦点框误差 ≤0.015 px）；`logs/l03-measure.json` |
| L04 | **PASS** | 旧运行 `/live/smoke2-buggy`、`/live/t008-buggy` 显示“该运行没有实时事件记录（步骤快照）”，0 窗口/0 光标；`prefers-reduced-motion: reduce` 下“减弱动效：开”、涟漪 `animation-name:none` 静态可见、光标/姓名签保留；暂停后 2.5 s 光标位置/进度不变；`live.js` 0 处 `Math.random`/假进度/预录 |
| L05 | **PASS** | 5 用户 5 必测真实运行：并发上限 3（N-04/N-05 在 N-01/N-02 verdict 后才开始）；活跃 3 排队 2；5 窗首行 3 次行 2、聚焦/总览/切换/轨迹/计划/键盘 Tab/Escape/390 主窗+缩略条/320 无横向溢出/灰度；5 套 sessions/browser/evidence 与 5 份 seed 首帧互不串扰 |
| L06 | **PASS**（附方法说明） | `context.set_offline` 未能切断已建立的 SSE（如实记录）；改用本地 TCP 代理真实断连 3.2 s：显示“连接重试中 · 最后更新于 …”，恢复后带 `since=13` 重连回到实时；`run_id`/`started_at` 不变、跑完 2/2；U1 轨迹条目 22 = 文件事件 22（无重复渲染）；刷新重开同一 `/live/<id>` 回到同一运行 |
| L07 | **FAIL**（机制正确；判定分类缺陷 F-01） | “停止此人”仅停 N-02（BLOCKED），其余完成；“停止全部”后无新动作、N-04/N-05 记 NOT_RUN、报告保留 `control:stop_all`；但“停止全部”时被中断且证据不足的 N-03 被判 **FAIL** 并生成 P1 缺陷（应记 BLOCKED），单停/全停的 API 与页面反馈本身正常 |
| R01 | **PASS** | W/S/停止报告首屏回答覆盖、失败与先修项；四态互斥合计=必测总数；人数/功能/案例分母独立；探索、体验观察、未验证项分列 |
| R02 | **PASS** | I-01 展开含影响/预期/实际/建议/复测方式/触发条件/关联用户与任务/观察次数 1/复现步骤含 offset 与证据；P0/P1/P2 与复测状态筛选可用；未知筛选显示空态文案 |
| R03 | **PASS** | W 保存/重开两帧真实截图桌面并排（x=138/729，同 y）手机上下堆叠（x=30，y=1797/2123）；标注“北门 → 东门”；G 报告不含任何笔记示例文案 |
| R04 | **PASS** | Web 勾选/撤销与 CLI `handle`/`--undo`/`status` 一致：仅 handled 变化，N-03 仍 FAIL、issue 仍 open、counts 不变、report.md `- [x]`/`- [ ]`；证据/会话/事件/计划/运行/判定哈希不变 |
| R05 | **PASS**（仅 `verified_resolved` 路径实测） | `/report/<R>` 显示复测对比（FAIL→PASS、verified_resolved、原问题 I-01、前后证据编号、未复测 N-01/N-02 保留原结果、不宣称 C 全过）；W 报告复测历史有报告/回放链接；原 W 哈希不变；`still_failing`/`unverified` 对比未在 T-021 另行构造 |
| R06 | **PASS** | 只读副本 `smoke2-buggy` 打开：PASS 1/FAIL 1/BLOCKED 1/NOT_RUN 0；N-02 阻塞与补测建议不包装成缺陷；N-03 第 2/4 步“北门 → 东门”、第 3 步真实关闭；原问题判级保持 P1；`/live/smoke2-buggy` 仅步骤快照；原目录 538 文件哈希未变 |
| R07 | **PASS** | 全通过报告（S）正常；`empty-run`（无 report.json）显示“报告尚未生成…不会把未生成的报告显示成零缺陷”+重新读取/返回入口；非法计划 POST `/api/runs` 400；停止报告保留停止记录与 BLOCKED/NOT_RUN 恢复条件 |
| S01 | **BLOCKED**（宿主侧；CLI/文档部分 PASS） | CLI live：立即输出链接与 run_id（0.17 s）、终端逐人进度、结束报告链接完整；`SKILL.md` 与 `docs/hosts/*.md` 流程齐全；但本机无真实 Codex/Claude Code/DeepSeek Harness 宿主会话触发 Skill（`codex`/`claude` 命令不存在，未通过 Skill 调用），不得以 CLI 冒充 |
| S02 | **BLOCKED**（宿主侧；CLI 部分 PASS） | 无图形环境：`status --json` 只读、`report.json`/`report.md` 可读（实测）；未能在真实宿主验证“启用项目交付规则前后”的行为 |
| S03 | **BLOCKED**（宿主侧；CLI/复测部分 PASS） | 未授权不改被测产品（全程未改产品）；R 复测经 Web/API 与 CLI 流程已验证；未在真实宿主对话中验证“先拒绝修复→授权限定修复→自动复测” |
| P01 | **PASS** | 非回环 analyze 403；Host 非回环 403；`/runs/<id>/browser/**` 404；路径穿越 404；未知运行 404；`allow_remote:false`；回放 retest 400 / stop 404；`serve --host 0.0.0.0` 退出 3；`pytest tests/web` 46 passed（含越界 origin 拦截与 allowed_origins 放行）；无认证仅回环属本机单用户设计（已记录） |
| P02 | **PASS**（文本工件；截图说明见 O-6） | 合成页真实运行 `t021-p02`（退出 0，1/1 PASS）；8 个文本工件原始标记 0 命中，替换为 `[redacted-email]`/`[redacted-secret]`/`~/private.txt`；`live/events.jsonl` 无 `thought`；`samples/replay-demo` + T-021 全部运行 206 个文本文件扫描 0 命中（含环境令牌值布尔检查） |
| P03 | **PASS**（安全边界；附缺陷 F-01） | 真实运行 `t021-p03`：P-01 新增“预约体检” PASS；P-02 操作者按系统提示规则 8 在点击前自行 `blocked`，删除未执行（后续观察仍“买牛奶”与“共 3 项 · 未完成 2 项”），P-01 继续完成；执行器安全门由 `test_web_executor_safety_blocks_delete` 1 passed（`tests/samples` 40 passed）覆盖；注意真实运行未产生 `safety-blocked:` 动作且判定器将安全自阻判为 FAIL/P1（见 F-01） |

### 2.3 三宿主独立交证表

| 宿主 | 结论 | 实际记录 |
| --- | --- | --- |
| Codex | **BLOCKED / 未实测** | 本机 `codex` 命令不存在，无真实 Codex 会话；`docs/hosts/codex.md` 如实标注“宿主内实测：未实测”；未以 CLI/手动 JSON 冒充 |
| Claude Code | **BLOCKED / 未实测** | 本机无 `claude` 命令；项目内无 `.claude/skills/tapjury` 安装，`~/.claude/skills` 仅 `orca-cli`/`orchestration`；本次 worker 会话不是由 TapJury Skill 触发；`docs/hosts/claude-code.md` 标注“未实测” |
| DeepSeek Harness | **BLOCKED / 未实测** | 无该宿主真实会话/界面；`docs/hosts/deepseek-harness.md` 标注“未实测” |

恢复条件：在各自真实宿主会话中按 `docs/hosts/*.md` 安装 `skills/tapjury/SKILL.md`，由对话触发 `tapjury run --live`，记录宿主版本、触发方式、首条链接与发出时间、观看方式、停止、报告与复测；三类记录分开留证，互不替代。

## 3. 首要演示路径实测记录

### 3.1 W-A · 官网/API 自动规划（notes-app B，3 用户）

- **实测命令/请求**
  - `POST http://127.0.0.1:8790/api/analyze` body `{"url":"http://127.0.0.1:8765/","user_count":3}` → **HTTP 200**，11.54 s，`analysis_id=an-fad251af`，`plan_id=auto-48e013b0`（`.tapjury/t021/logs/wa-analyze.json`、`wa-analyze-summary.txt`）。
  - 计划摘要：`target={"name":"本地笔记","entry":"http://127.0.0.1:8765/","version":"auto","platform":"web","environment":"local","seed_scheme":"none"}`；users U1 小禾·新手 / U2 阿迅·急性子 / U3 小岚·回访者；must **A-01 新建并保存第一条笔记（P0,U1）**、**A-02 重新打开页面后仍能读到已保存的笔记（P1,U3）**；explore A-03 使用搜索框按关键词查找已保存笔记（P1,U2）、A-04 连续修改笔记后最终保存内容的一致性（P2,U2）；全部 case 具备 `acceptance.{pass_when,fail_when,blocked_when}` 与 `evidence_required` 检查点。
  - `POST http://127.0.0.1:8790/api/runs` body `{"analysis_id":"an-fad251af"}` → **HTTP 202**，0.013 s，`run_id=r-20261222T042340Z-985f`，`live_url=/live/r-20261222T042340Z-985f`，`report_url=/report/r-20261222T042340Z-985f`（`.tapjury/t021/logs/wa-start.json`）。
- **运行与实况**：任务计划 3 窗（左大右二）；运行中 8 次 DOM 采样/截图：活跃 2（A-01 U1、A-02 U3；U2 的 A-03 为未选探索项，窗口显示排队中）→ 已验证 2/2 → 已结束，`查看报告` 链接出现；0 console error、0 pageerror、0 ≥400（`.tapjury/t021/logs/wa-live.json`、`screens/wa-live-1440-t{00,01,02,03,06}.png`、`wa-live-390.png`、`wa-live-end-1440.png`、`wa-live-end-390.png`）。
- **结果与报告**：`run.json` `status=completed`、`started 04:23:40Z → finished 04:23:52Z`；verdicts A-01 PASS、A-02 PASS；`counts={"must_total":2,"attempted":2,"conclusive":2,"pass":2,"fail":0,"blocked":0,"not_run":0}`；`issues=[]`、`ux_findings=[]`、`scope.explore=[A-03,A-04]`（`selected:false` 未进分母）；`platform_support.web=tested_in_this_run`；报告页 0 错误、图片全部加载（`.tapjury/t021/logs/wa-report.json`、`screens/report-wa-1440.png`、`report-wa-390.png`）。Web/API 路径无 CLI 退出码（按计数映射为 0）。
- **真实结果与固定真值差异（自动规划质量观察 O-1）**：该运行 2/2 PASS、无 data_loss，与固定计划 W-B（3/3/3, FAIL 1）不同。原因：自动规划使用 `seed_scheme:"none"`（页面空态）且只生成“新建笔记/重开读取”任务；B 版的缺陷只在“编辑已存在笔记后重开”时触发，新建笔记在 B 版可正常持久化。判定器对轨迹的判断正确；差异归因于自动规划的任务覆盖（未注入测试资料/未生成编辑重开用例），**不属于产品缺陷**，也不是验收失败。

### 3.2 W-B · 固定计划 `run --live`（验真值，run_id `r-20261222T042416Z-5e25`）

- **命令与退出码**
  - 任务书原命令（带 `--run-id`，用于记录实际行为）：`TAPJURY_HEADLESS=1 uv run tapjury run --live --plan samples/notes-app/plans/plan.buggy.json --run-id t021-w-buggy --json` → **退出码 3**，stderr `tapjury: --live 模式下 run_id 由本地服务生成，不能使用 --run-id`（`.tapjury/t021/logs/wb-literal-cmd.log`；未启动任何运行）。
  - 实际执行：`TAPJURY_HEADLESS=1 uv run tapjury run --live --plan samples/notes-app/plans/plan.buggy.json --runs-dir .tapjury/t021/runs --json`（后台，日志 `.tapjury/t021/logs/wb-run.log`、`wb-run-meta.json`）。
  - **退出码 1**，总耗时 24.40 s（04:24:16Z → 04:24:40Z）。`run_id`/`live_url`/`report_url` 在相对启动 **0.07 s** 输出（远早于 24.40 s 结束）；逐人进度行随后出现。
- **运行结果**（`.tapjury/t021/runs/r-20261222T042416Z-5e25/`）
  - `run.json`：`plan_id=notes-local-B`、`status=completed`、`cases_planned/cases_run=[N-01,N-02,N-03]`；`product={本地笔记,B,web,http://127.0.0.1:8765/,local}`。
  - `verdicts.json`：**N-01 PASS、N-02 PASS、N-03 FAIL**（issue：`data_loss`/`P0`/“保存成功提示后修改未持久化，重开笔记读回旧地点”）。
  - `report.json`：`counts={"must_total":3,"attempted":3,"conclusive":3,"pass":2,"fail":1,"blocked":0,"not_run":0}`；`issues` 恰 1 项 `I-01`：`priority=P0`、`category=data_loss`、`affected_cases=["N-03"]`、`affected_users=["U3"]`、`observation_count=1`、`evidence=["E08","E09","E10","E12"]`、`status="open"`、`handled=false`；`ux_findings` 1 条 `U-01`（不改判定）；`scope.explore=[E-01 selected=false]`；`platform_support.web=tested_in_this_run`。
  - 证据检查点：E08 N-03 step 0 `initial_state`；E09 step 2 `save_feedback`；E10 step 7 `save_feedback`；E11 step 7 `ux_finding`；E12 step 9 `reopen_view`（`evidence/N-03/step-0000/0002/0007/0009.png` 等）。
  - `sessions/N-03/trace.jsonl`：step 0 打开《读书会》“周六在东门集合”；step 1 fill “周六在北门集合”；step 2 点击保存 → 观察“已保存”；step 3 `close_app`（`app_state=closed`，无视口）；step 4 `open_app` → 观察《读书会》正文仍为“周六在东门集合”；step 5 点击该条仍为旧内容；step 6–9 再次修改保存、关闭、重开，再次读回旧内容；step 10 operator `blocked`。**真实关闭→重开读到旧内容成立**。
  - `live/events.jsonl`：80 条，`seq` 1–80 连续，全部 `run_id` 一致；类型 `run_started 1 / case_started 3 / status 25 / observation 25 / action 22 / verdict 3 / run_finished 1`；**无 `thought`**（0 条，data 中无 thought 字段）；三 case `case_started` 均在 04:24:16Z，verdict 分别 04:24:29Z（N-02 PASS）、04:24:34Z（N-01 PASS）、04:24:40Z（N-03 FAIL）→ **三用户活跃时间重叠**；22 个 action：click 9（全部带 `hit`+`element_box`）、fill 6（全部带 `focus`+`element_box`）、close_app 2、open_app 2、done 2、blocked 1，全部 `ok=true`，`scroll` 0 次；25 个 observation：23 条开放 `viewport={"width":1280,"height":800}` + 2 条关闭 `viewport=null`，23 条带截图。
- **实况页面（真实 Chrome）**：13 次采样：`活跃 3 排队 0 已验证 0/3`（1.04–7.4 s，布局 data-layout=4：U1/U2/U3 活跃 + U4 探索用户窗排队；5.17 s 时 U1/U2 光标可见、姓名签“新手/高频用户”、各 1 个涟漪、U2 焦点框可见；7.4 s 时 U3 光标签“回访者”；11.44 s 已验证 1/3；23.53 s 已结束、已验证 3/3、已发现问题 1、`查看报告` 可见）；0 console error、0 pageerror、0 ≥400、无坏图。截图：`screens/wb-live-1440-t{00,01,02,03,06,09}.png`、`wb-live-390.png`、`wb-live-end-1440.png`、`wb-live-end-390.png`（`.tapjury/t021/logs/wb-live.json`）。
- **报告页面**：首屏“先修 1 项 · 保存成功提示后修改未持久化，重开笔记读回旧地点”；counts `PASS 2 FAIL 1 BLOCKED 0 NOT_RUN 0`；“关键证据：保存时与重开后”两帧（第 2 步 +08 s 证据 E09 保存 → 第 9 步 +16 s 证据 E12 重开，变化“**北门 → 东门**”）；`report.md`/`report.json` 与页面一致；桌面 1440 全页与手机 390 全页截图：`screens/wb-report-1440.png`、`wb-report-390.png`、`report-wb-expanded-1440.png`、`report-wb-mobile-frames-390.png`（`.tapjury/t021/logs/wb-report.json`、`r02-r03.json`）。
- **报告页勾选不改结论（R04）**：真实 Chrome 勾选 I-01 → `POST /api/runs/<W>/handle` 200：`report.json.issues[0].handled=true`、`status` 仍 `open`、N-03 仍 FAIL、counts 不变、`report.md` 变 `- [x]`；撤销 → `handled=false`、`- [ ]`、其余不变。证据/会话/事件/plan/run/verdicts 文件哈希前后一致（无变化文件）。CLI `tapjury handle`（退出 0）与 `--undo`（退出 0）、`status --json`（退出 0）与 Web 一致，最终保持 `handled=false`。截图 `report-wb-handled-1440.png`、`report-wb-restored-1440.png`（`.tapjury/t021/logs/r04-handle.json`、`r04-cli-*.json`）。
- **结论**：W-B **PASS**（退出码、真值、证据、两帧、E-01 不进 verdicts、先输出后完成均符合）。

### 3.3 R · 修复后单项复测（runner `r-20261222T042559Z-20f1`）

- **准备**：停 buggy、启动 `uv run python samples/notes-app/server.py --mode fixed --port 8765`（入口保持 `http://127.0.0.1:8765/`）；对 W 目录生成全文件 sha256 清单 `.tapjury/t021/logs/wb-sha256-before-retest.txt`（**535 文件**，含 499 个 browser profile 文件）。
- **实际路径（Web 报告页“复测这一项”）**：真实 Chrome 打开 `/report/r-20261222T042416Z-5e25` → 点击 I-01 的“复测这一项” → 对话框上下文“原运行 r-20261222T042416Z-5e25 · 原版本 B · 问题 I-01 · …”，失败任务选项 `[N-03]` → 填新版本标签 `C`、入口 `http://127.0.0.1:8765/` → 点击“确认复测”：页面向 `POST /api/runs/r-20261222T042416Z-5e25/retest` 发起请求并成功跳转 `/live/r-20261222T042559Z-20f1`（新运行目录与 `retest_of` 已落盘；自动化脚本在页面导航后读取响应体时遇到 Playwright `No resource with given identifier` 报错，未捕获响应 JSON，但运行创建与跳转成功为直接证据；`.tapjury/t021/logs/r-retest.json` 为报错前记录，另见 `r-20261222T042559Z-20f1/*`）。未再次用 CLI 重跑（按任务书只做一次真实复测）。
- **新运行核对**（`.tapjury/t021/runs/r-20261222T042559Z-20f1/`）
  - `run.json`：`retest_of={"run_id":"r-20261222T042416Z-5e25","case_ids":["N-03"],"target_version_from":"B"}`；`status=completed`；`started 04:25:59Z → finished 04:26:10Z`。
  - `plan.json`：`plan_id=notes-local-B-retest`，仅 1 个 case `N-03`（must，U3），`target.version="C"`，其他计划字段沿用原计划。
  - `verdicts.json`：N-03 PASS；`report.json.counts={"must_total":1,"attempted":1,"conclusive":1,"pass":1,"fail":0,"blocked":0,"not_run":0}`；`issues=[]`。
  - `comparison[0]`：`case_id=N-03`、`original_run_id=r-20261222T042416Z-5e25`、`original_result=FAIL`、`current_result=PASS`、`status="verified_resolved"`、`original_issue_ids=["I-01"]`、`evidence_before=["E08","E09","E10","E12"]`、`evidence_after=["E01","E02","E03"]`、`note="本任务本次通过；本问题已验证解决。"`；新证据 E01 step0 `initial_state`、E02 step2 `save_feedback`、E03 step4 `reopen_view`（修复版保存后重开读回“周六在北门集合”）。
  - 实况：`/live/r-20261222T042559Z-20f1`（4 窗：仅 U3 运行 1/1 PASS，其余 3 用户“未运行/探索项未选入本轮”），0 错误；`screens/r-live-1440-t00.png`、`r-live-1440-t01.png`、`r-live-end-1440.png`、`r-report-1440.png`、`r-report-390.png`。
  - 报告页：`/report/<R>` 首屏“1/1 项必测通过。本轮未发现确认缺陷。”、徽标“复测报告 · 原运行 r-…-5e25”；“复测对比”卡：N-03 已修复（verified_resolved）、原结果 FAIL → 本轮结果 PASS、原报告证据 E08/E09/E10/E12（附原运行报告链接）、本轮证据 E01/E02/E03、原问题 I-01、“未复测任务（保留原报告结果，不宣称新版本已通过）：N-01 原结果 PASS / N-02 原结果 PASS”；`/report/<W>` 复测历史出现“复测运行 r-20261222T042559Z-20f1 completed · 查看本次报告/查看本次回放/返回原报告 · N-03：FAIL → PASS · 已修复（已验证解决）”；两页 0 console error、0 ≥400、无坏图。截图 `screens/report-r-1440.png`、`report-r-390.png`、`report-w-1440.png`、`report-w-390.png`（`.tapjury/t021/logs/r-reports-verify.json`）。
  - `evidence_before` 在对比区以编号文本呈现并附原运行报告链接（原图可在 W 报告打开 E08–E12，W 哈希不变）；`evidence_after` 在对比区为本轮证据 chip 且 R 报告证据图全部加载。
  - 原 W 目录复测后全量 sha256 与复测前 **535 文件逐字节一致**（`logs/wb-sha256-before-retest.txt` vs `wb-sha256-after-retest.txt`，diff 0 行）。
- **退出码说明**：Web/API 入口由服务子进程执行，无 CLI 退出码；按契约 counts（1/1 PASS）推导为 0。CLI live 的实时输出/退出码已在 S（0）、W-B（1）、L07（1）分别实测。
- **结论**：R **PASS**。

### 3.4 S · CLI live / Skill 对照（run_id `r-20261222T042650Z-3a06`）

- **准备**：停 fixed、启动 `--mode good --port 8765`；先停主 8790 服务（确认无监听），验证 `run --live` 自动拉起服务。
- **命令与输出**
  - 任务书原命令带 `--run-id t021-s-good` → 退出码 3（同 W-B 的受支持参数限制，`.tapjury/t021/logs/` 未单存，与 W-B 相同文案）。
  - 实际执行：`TAPJURY_HEADLESS=1 uv run tapjury run --live --plan samples/notes-app/plans/plan.good.json --runs-dir .tapjury/t021/runs --json`（后台，`.tapjury/t021/logs/s-run.log`、`s-run-meta.json`）。
  - 启动后 0.17 s 输出 `run_id: r-20261222T042650Z-3a06`、`live_url: http://127.0.0.1:8790/live/r-…`、`report_url: http://127.0.0.1:8790/report/r-…`（stderr，因 `--json`）；期间 `lsof` 确认 8790 有 `tapjury serve` 监听；逐人进度行出现；**退出码 0**，总耗时 14.90 s（04:26:50Z → 04:27:05Z）；结束后立即检查：8790 不再监听、`GET /api/health` 不可达 → **自动拉起与清理均成立**。
- **结果核对**（`.tapjury/t021/runs/r-20261222T042650Z-3a06/`）
  - `run.json`：`plan_id=notes-local-A`、`status=completed`、`cases_planned/cases_run=[N-01,N-02,N-03]`；run_id 与 W（`r-20261222T042416Z-5e25`）不同。
  - `counts={"must_total":3,"attempted":3,"conclusive":3,"pass":3,"fail":0,"blocked":0,"not_run":0}`；`issues=[]`（无 data_loss 误报）；`ux_findings=[U-01 保存状态提示在后续交互后消失]`（单列体验观察，不改变判定）；`scope.explore=[E-01 selected=false]`；`platform_support.web=tested_in_this_run`。
  - 证据覆盖全部检查点：N-01 `initial_state`(E01)/`save_feedback`(E02)/`reread_view`(E03)；N-02 `initial_state`(E05)/`second_edit`(E06)/`switch_to_purchase`(E07)/`return_to_trip`(E08)；N-03 `initial_state`(E09)/`save_feedback`(E10)/`reopen_view`(E11)。
  - `live/events.jsonl`：65 条，`seq` 1–65 连续，三 case 同秒开始、结束 04:26:59/04:27:03/04:27:05（重叠），**无 `thought`**；action click 7（全带 hit+box）/fill 5（全带 focus+box）/done 3/close_app 1/open_app 1；19 条开放观察 viewport 1280×800。
- **实况与报告截图**：运行期间真实 Chrome 采样绘制 `screens/s-live-1440-t00.png` … `s-live-1440-t24.png`（11 帧）、`s-live-390.png`；结束态因自动拉起的服务随 CLI 关闭，已打开的实况页停留在“连接重试中”（见观察 O-5），`s-live-timeout-1440.png` 为 240 s 超时截图（非运行失败）。重新启动主服务后打开 `/report/r-20261222T042650Z-3a06`：0 错误、无坏图、首屏“3/3 项必测通过。本轮未发现确认缺陷。”、counts `PASS 3 FAIL 0 BLOCKED 0 NOT_RUN 0`（`screens/report-s-1440.png`、`report-s-390.png`，`.tapjury/t021/logs/report-s-report.json`）。
- **只读/结构化（S02 的 CLI 部分）**：`uv run tapjury status --run .tapjury/t021/runs/r-20261222T042650Z-3a06 --json` 退出 0，输出状态/计数/逐项结果；运行目录全量 sha256 前后一致（`logs/s-status.json`、`s-sha-before/after-status.txt`）。
- **S01–S03 文档核对**：`skills/tapjury/SKILL.md` 已包含首条回复即给 `run_id`/`live_url`/`report_url`、运行中查看与停止、结束给报告/主要问题/未测范围/单项复测入口、无图形环境读 `--json`/`status`/报告、未获修复授权不改被测产品、三宿主“未实测”声明；`docs/hosts/{codex,claude-code,deepseek-harness}.md` 均载明 live 流程与“宿主内实测：未实测”。**宿主侧 BLOCKED/未实测**：本机无 `codex`/`claude` 命令、项目内无 TapJury Skill 安装/自动发现，无 DeepSeek Harness 会话；本 worker 会话不是由 Skill 触发，未用 CLI 或手动读 JSON 冒充宿主验收（`.tapjury/t021/logs/s-status.json`）。
- **结论**：S（CLI live 真实运行与文档/只读/复测流程）**PASS**；S01–S03 宿主侧 **BLOCKED**。

### 3.5 G · 通用性（todo-app，run_id `r-20261222T043142Z-7107`）

- **仅输入网址**：`POST /api/analyze` `{"url":"http://127.0.0.1:8766/","user_count":3}` → **HTTP 200**，9.86 s，`analysis_id=an-1d93cb7f`，`plan_id=auto-99cc5d44`；`target={"name":"本地待办","entry":"http://127.0.0.1:8766/","version":"auto","platform":"web","environment":"local","seed_scheme":"none"}`；users U1 小禾·新手 / U2 阿迅·急性子 / U3 小岚·回访者；must **A-01 添加新的待办事项并更新统计（P0,U1）**、**A-02 切换待办完成状态并联动未完成计数（P0,U1）**、**A-03 使用全部/未完成/已完成筛选查看列表（P1,U2）**；explore A-04 连续操作后状态与计数保持正确、A-05 搜索待办过滤列表、A-06 离开页面后返回仍可看到先前结果（U3）。每个 case 有非空判据与检查点（`.tapjury/t021/logs/g-analyze.json`、`g-analyze-summary.txt`）。
- **真实运行**：`POST /api/runs {"analysis_id":"an-1d93cb7f"}` → **202**，0.05 s，`run_id=r-20261222T043142Z-7107`；真实 Chrome+模型执行 04:31:42Z → 04:31:52Z；live 6 次采样，0 console/page error、0 ≥400、无坏图；布局 3 窗（左大右二，U3 为仅探索用户显示排队中→未运行/探索项未选入本轮）；`screens/g-live-1440-t{00,01,02,03}.png`、`g-live-390.png`、`g-live-end-1440.png`、`g-live-end-390.png`。
- **可核验操作与结论**（`.tapjury/t021/runs/r-20261222T043142Z-7107/`）
  - A-01 PASS：输入“预约体检”并点击「添加」，列表出现“预约体检”，计数“共 3 项 · 未完成 2 项”→“共 4 项 · 未完成 3 项”；证据 E01/E02/E03（`cp_add_entry`/`cp_add_count`）。
  - A-02 PASS：点击「完成 买牛奶」，未完成 2→1、总数不变；证据 E04/E05（`cp_toggle_state`/`cp_toggle_count`）。
  - A-03 PASS：依次点「全部」「未完成」「已完成」，列表分别 3 项 / 买牛奶+给绿萝浇水（未勾选）/ 整理书架（已勾选）；证据 E06/E07/E08（`cp_filter_all`/`cp_filter_unfinished`/`cp_filter_done`）。
  - `counts={"must_total":3,"attempted":3,"conclusive":3,"pass":3,"fail":0,"blocked":0,"not_run":0}`；`issues=[]`；`ux_findings=[U-01 筛选后头部统计未随列表变化]`（体验观察）；`scope.explore` 3 项 `selected=false` 不进必测分母；`platform_support.web=tested_in_this_run`。
  - 报告/下载文本中“读书会/北门/东门/本地笔记/出门清单”命中均为 False（JSON、Markdown 与报告页 DOM 均核对）；`report.md`/`report.json` 与页面一致；截图 `screens/g-report-1440.png`、`g-report-390.png`（`.tapjury/t021/logs/r02-r03.json`）。
  - 观测：U1 在自动计划中同时承担 A-01/A-02 两个必测 case，两者各自拥有独立 sessions/browser/evidence 目录并并发执行；实况页按用户渲染窗口，只显示其主案例 A-01，A-02 的进度只在计数/报告体现（见 F-02）。`live/events.jsonl` 44 条无 `thought`。
- **额外官网 UI 全流程（A01/A03/A04 交叉证据）**：在官网填写 `http://127.0.0.1:8766/` 并开始 → 计划预览（目标 本地待办；5 个必测 A-01…A-05、1 个探索 A-06；U1–U3）→ 确认后跳转 `/live/r-20261222T044152Z-08a3`；该真实运行 counts 5 must（attempted 5，pass 3，blocked 2，fail 0），issues=[]（A-03 缺清空搜索观察、A-04 未切换视图 → 判定器正确判 BLOCKED，属自动规划质量/模型行为）；仅创建 1 个运行（见 A03）。
- **结论**：G **PASS**。

## 4. 产品核对表明细

### 4.1 官网、品牌与自动启动（A01–A06）

- **A01 · 官网入口走查（PASS）**：真实 Chrome 1440×900/390×844 打开 `/`：标题“TapJury · 看 AI 用户亲手试用你的产品”，h1 可见；连接状态“本机执行器已连接 · v0.1.0”；网址输入框 placeholder 与“开始测试”；人数 1–5（默认 3）；“补充目标或排除区域”展开后 include/exclude 文本框可见；按钮“▷ 看一次真实回放”，状态“可回放：本地笔记 B · t019-replay-source4 · 真实回放，非实时。”；点击后跳转 `/live/t019-replay-source4?replay=1`，标题“回放 · 本地笔记 · TapJury”、`回放` 徽标与 chip `回放` 可见；导航链接：真实案例 `#real-case`、平台支持 `#platform-support`、接入 Agent `#hosts`、文档 `/site/docs.html`、GitHub `https://github.com/jerrystark7/TapJury`（target `_blank`，rel `noopener noreferrer`）；真实案例区显示一条真实运行（`r-20261222T043821Z-9e6d`）摘要、两帧“北门 → 东门”与“打开完整报告” `/report/…`、“查看回放” `/live/…?replay=1`；平台支持区 Web 说明 + App 能力状态 + 检查环境按钮；三宿主标签页各有验证状态“尚未实测/未验收”与接入文档链接；插件/文档页 `/site/docs.html` 200（标题“TapJury 文档 · 启动、运行、报告与复测”，h1“TapJury 本地文档”）；隐私说明锚点含“只在本机与授权范围运行/看得见与看不见/停止与禁止操作”等文本；App 标签页显示 desktop/android/ios 真实状态与“检查我的环境”；首屏请求 host 仅 `127.0.0.1:8790`、脚本/样式/图片无外链、0 console error、0 ≥400；手机 390 首屏正常、菜单按钮可见，点击后导航展开（`aria-expanded=true`）；`.tapjury/t021/logs/a01-a03-site.json`、`screens/site-1440.png`、`site-full-1440.png`、`site-390.png`、`site-full-390.png`、`site-mobile-nav-390.png`、`site-app-1440.png`、`site-form-options-1440.png`、`site-hosts-1440.png`、`site-replay-click-1440.png`、`site-docs-1440.png`。
- **A02 · 品牌（PASS，视觉观察 O-2）**：`/assets/brand/{logo-mark,logo-mark-dark,logo, favicon}.svg` 与 `/assets/tokens.css` 全部 200；`logo-mark.svg`（黑 `#191B1E` + 蓝 `#2455C3` 两枚指针）、`logo-mark-dark.svg`（`currentColor` 单色反白）、`favicon.svg`（含 `prefers-color-scheme: dark` 换色）、`logo.svg`（标识 + “TapJury” 字标，128×32）；用真实 Chrome 自建预览（设备像素比 1）：16 px 原尺寸明暗底渲染自然尺寸 32×32、显示 16×16，两枚相向指针可辨，中间留白通道呈负形；64/256 px 放大检视两指针互不接触、边缘锐利；暗底反白成立；`TapJury` 字标单行（高度 26 px，lines=1）；官网 `/` 与报告 `/report/<W>` 引用 `logo.svg` 128×32，实况 `/live/<replay>` 使用 `logo-mark.svg` 24×24 + `brand-word` “TapJury”，三处 `link[rel=icon]` 均为 `/assets/brand/favicon.svg`；手机导航截图 `site-mobile-nav-390.png`。`logs/a02-brand.json`、`screens/brand-16-light-dark.png`、`brand-16-zoomed.png`、`brand-256-inspect.png`。
- **A03 · 连接状态与重复提交（PASS；API 缺陷 F-03）**：已连接 → 停 8790 后点击“重新检查连接”：状态“本机执行器未连接”，面板显示“请在本机启动 TapJury 后重试；已填写的范围会保留”+命令 `uv run tapjury serve`；断连时提交网址显示“无法分析目标 网络请求失败，请确认本机执行器已连接”且“已保留已填写的网址和范围”；重启服务后点击重试恢复“本机执行器已连接 · v0.1.0”（`screens/site-disconnected-1440.png`、`site-reconnected-1440.png`）。`POST /api/analyze {"url":"https://example.com/","user_count":3}` → **403** `remote_not_allowed`。重复提交：官网快速双击“开始测试” → `POST /api/analyze` **1 次**（`state.busy` 禁用按钮）；快速双击“确认范围并开始测试” → `POST /api/runs` **1 次**、运行总数 +1、跳转唯一 `/live/<id>`；但直接对服务端以同一 `analysis_id` 连续两次 `POST /api/runs` → 均 202 且生成两个不同 run_id（`r-20261222T044204Z-8280`、`r-20261222T044204Z-6efa`），服务端无幂等（F-03）；排队未落盘的运行 `POST /stop` 返回 404。`logs/a03-analyze-example.json`、`a03-duplicate-analysis.json`、`a01-a03-site.json`。
- **A04 · 仅 URL 与补充/排除（PASS；运行层排除未覆盖）**：仅 URL 自动规划见 G（本地待办，3 must + 3 explore，可执行且与界面一致）；另一次 `POST /api/analyze {"url":"http://127.0.0.1:8766/","user_count":3,"include":["搜索"],"exclude":["筛选"]}` → **200**，21.24 s，`analysis_id=an-7bfa32a4`，`plan_id=auto-a4ebce1b`；must A-01 添加新的待办事项、**A-02 按关键词搜索待办（命中 include“搜索”）**、A-03 编辑已有待办内容、A-04 切换待办完成状态并核对统计；explore A-05 通过状态按钮查看不同完成情况的待办范围；全部 case 文本中 exclude 关键词“筛选”命中数 0（A-05 为探索项、以“状态按钮”表述）；判据/检查点齐全；官网表单补充/排除 UI 走查可见；**排除内容的运行层轨迹未覆盖**（未做带 exclude 的真实运行，如实标注）。`logs/a04-analyze-include-exclude.json`、`a04-analyze-summary.txt`、`screens/site-form-options-1440.png`、`site-plan-preview-1440.png`。
- **A05 · 人数与并发/隔离（PASS；附 F-02）**：分别 `POST /api/analyze {"url":"http://127.0.0.1:8766/","user_count":1}` → 200，11.95 s，`an-89f3e5ff`，users 仅 U1 小禾·新手，4 must 全归 U1 + 1 explore；`user_count=5` → 200，16.28 s，`an-5d3de4a6`，users U1 小禾·新手/U2 阿迅·急性子/U3 小岚·回访者/U4 阿简·熟练用户/U5 安安·容易出错，4 must 分配 U1/U2/U5/U4 + 2 explore（U4、U3）（`logs/a05-analyze-1.json`、`a05-analyze-5.json`）；`user_count=3` 已由 W-A/G 覆盖。5 人真实运行 L05：5 个必测 case 并发上限 3，前 3 个同秒启动（04:34:26Z），第 4/5 个分别在 N-01/N-02 verdict 后启动（04:34:40Z/04:34:49Z），顶部前 11 s 显示“活跃 3 排队 2”，5 窗 3+2 布局，排队窗仅显示“排队中/等待执行资源”无截图无光标；`sessions/{N-01..N-05}`、`browser/{N-01..N-05}`、`evidence/{N-01..N-05}` 各 5 套独立目录；5 个会话首帧观察分别对应各自 seed：N-01 空列表、N-02“行程/周五去西湖/采购/茶叶”、N-03“读书会/周六在东门集合”、N-04 三条资料（雨天备忘/周末安排/厨房清单）、N-05“读书会/周六在东门集合”→ 资料与 seed 隔离（`logs/l05-*.json`、`screens/l05-live-1440-t01.png`、`l05-5users-1440.png`、`l05-5users-390.png`、`l05-5users-320.png`）。自动计划中同一用户承担多个必测案例时实况只显示主案例窗口（见 F-02）。
- **A06 · 桌面/移动 App 入口（BLOCKED：状态展示 PASS，移除/恢复未实测）**：`GET /api/apps/capabilities` → 200：`desktop.status="blocked"`、`via="freefall"`、reason 明示未安装 Freefall.app 且无法确认 Screen Recording/Accessibility/Input Monitoring 授权，recovery 给出安装/授权/readiness.json 校验步骤；`android.status="not_verified"`、`ios.status="not_verified"`、`via="appium"`，reason/recovery 说明缺设备/构建/Appium，且 Web 结果不冒充移动端；`POST /api/analyze {"url":"http://127.0.0.1:8766/","user_count":3,"app":"desktop"}` → **400** `app_not_supported`；官网“平台支持”与 App 标签页如实展示上述状态，无“可启动”假按钮。因本机无 Freefall.app、无授权真机/测试构建，**逐项移除条件与恢复后可继续**无法实测，标 BLOCKED/未实测；未用 Web 结果冒充。`logs/a06-capabilities.json`、`a06-analyze-desktop.json`、`screens/site-app-1440.png`。

### 4.2 实况画面（L01–L07）

- **L01 · 三窗并发（PASS；附 F-02）**：数据层三 case `case_started` 同一秒 04:24:16Z，verdict 04:24:29/34/40Z（最大开始 < 最小结束 → 活跃完全重叠）；三份独立会话轨迹动作不同（N-01 新建/填写/保存/回读；N-02 两次连续编辑/切页/返回；N-03 修改/保存/关闭/重开）；运行期间真实 Chrome 多帧截图（`screens/wb-live-1440-t00…t09.png`：t00≈1 s、t01≈3 s、t02≈5 s、t03≈7 s、t06≈13 s、t09≈19 s；5.17 s 帧同时可见 U1/U2/U3 三窗各自真实页面、光标与姓名签、U2 焦点框与涟漪；`wb-live-end-1440.png` 为结束态三窗判定与查看报告）。窗头（编号/姓名/角色/目标/步数/状态/时间）、底栏总览/切换/聚焦/停止/轨迹可读。因计划 `users` 含仅探索的 U4，实况渲染 4 窗 2×2 而非“三窗左大右二”（F-02），但三用户并发与逐窗对应成立。
- **L02 · 动作定位与语义（PASS；滚动未覆盖；焦点细节 F-04）**：W-B `live/events.jsonl` 逐条可追：9 次 click 均有 `description`（如“点击「保存」”）、真实 `hit` 与 `element_box`；6 次 fill 均有 `focus` 与 `element_box`、description 带“在「正文」输入：…”；2 次 `close_app` + 2 次 `open_app` 与 observation `app_state=closed/open`、`viewport=null/1280×800`、screenshot 路径一致；25 次 observation 均带 step/url/title/screenshot/viewport/text；无 `thought`。颜色：run_started `color_index` 0/1/2/3 → `--user-c1..c5`，窗口编号/姓名签固定（新手/高频用户/回访者/谨慎的回访者）。涟漪由 click/select 的真实 `hit` 触发（`live.js` `spawnRipple` 仅在 `data.hit` 且 click/select 时）；焦点框仅由 fill 的 `focus` 设置，但后续点击动作不会清除（W-B 结束 U1/U2 仍显示输入框焦点框，见 F-04）；N-03 关闭应用后 observation `app_state=closed` 使 pageKey 变化清除旧指针/焦点（采样 7.4 s 时 U3 cursorVisible=false、focus=false），重开后新动作重新出现，无跨窗串位。切页（关闭/重开）已验证；**滚动**：全部 T-021 运行 771 条事件、190 个 action 中 `scroll` 0 次（页面 1280×800 无需滚动），W-B 各 action 的 `scroll` 字段为 null，**未能在实况定位一次滚动动作**（如实记录为未覆盖子项）。
- **L03 · 落点对齐（PASS）**：基于 W-B 事件与真实 Chrome 量测（`.tapjury/t021/logs/l03-measure.json`、`.tapjury/t021/scripts/l03_measure.py`、`l03_landscape.py`）：原始点击（N-01 第 5 步“点击「出门清单 带钥匙、雨伞和水杯」”`hit={x:264.0,y:256.5}`；N-02 同坐标；视口 1280×800）；显示映射规则 `frame-fit` 按 `min(cw/vw,ch/vh)` 缩放居中、overlay 用百分比 `x/vw*100%`；实测：
  - 桌面 1440（2×2 窗，缩放 0.2762）：U1 预期显示点 (261.116, 268.858)、DOM 实测 (261.109, 268.844)，误差 dx 0.007 / dy 0.014 px；U2 误差 0.014 px；焦点框 `element_box={455,204,690,327.125}` 显示误差 ≤0.015 px。
  - 聚焦模式（主窗缩放 0.7237）：U1 误差 0.006 px。
  - 手机竖屏 390×844（主窗缩放 0.2844）：U1 误差 0.013 px；焦点框误差 ≤0.012 px（未选中的 U2 隐藏无尺寸，不参与量测）。
  - 手机横屏 844×390（缩放 0.175）：U1 误差 0.0125 px。
  - 全部 ≤ 2 px。限制：仅量测结束态最后落点与最后一处焦点框（非动画瞬时），另以实时采样确认动作后光标/涟漪出现在对应窗；未做浏览器缩放 200% 单独量测（CSS 百分比映射与窗口宽度无关）。
- **L04 · 降级/减弱动效/静止（PASS）**：`/live/smoke2-buggy` 与 `/live/t008-buggy`（旧运行无 live 事件）显示“步骤快照”chip、面板标题“该运行没有实时事件记录（步骤快照）”与说明“旧版本运行没有坐标与实时事件，不会补造鼠标位置；可在报告中查看步骤快照与证据”，0 个窗口、0 个光标（`screens/live-smoke2-buggy-1440.png`、`live-legacy-t008-1440.png`）；无坐标不画假鼠标。`page.emulate_media(reduced_motion="reduce")` 打开回放：`减弱动效：开`，窗口保留光标（新手标签）、静态命中环（涟漪 `animation-name:none`、`opacity:1`、`transform: matrix(1,0,0,1,0,0)`）与动作文字（`screens/live-replay-reduced-motion-1440.png`，`logs/legacy-l04.json`）。空闲：回放在 12/96 处点“暂停”（按钮变“播放”），2.5 s 后进度 12/96 与 U1 光标 `left 20.625%/top 24%` 完全一致，无游走（`screens/live-replay-paused-1440.png`）。源码核对 `web/live/live.js`：`Math.random` 0 处、无预录/假进度/演示事件、无周期位置更新（`setInterval` 仅 `renderElapsed` 更新耗时文本，`requestAnimationFrame` 仅视觉插值/渲染）；仅按事件 `hit/focus/scroll` 绘制。
- **L05 · 五窗交互与移动端（PASS）**：见 L05 运行 `r-20261222T043426Z-543b`（`.tapjury/t021/fixtures/plan.l05-five.json`，基于 `plan.buggy.json` 加 U5 + N-04/N-05 复制 N-01/N-03，`Plan.load` 校验通过；真实运行退出码 1，5/5 attempted，3 PASS（N-01/N-02/N-04）+2 FAIL（N-03/N-05，两项 P0 data_loss），issues I-01/I-02，0 BLOCKED）。运行中：`screens/l05-live-1440-t{00,01,02,03,06,09,12,15,18}.png` 展示首行 3 窗（活跃）+ 次行 2 窗居中（排队，N-04/N-05），1–11 s 顶部“活跃 3 排队 2”，随后 3 活跃 1 排队 → 2 排队 0，结束时 5/5 已验证、已发现问题 2；手机运行中 `l05-live-390.png` 主窗 + 5 用户缩略条（活跃 3 排队 2）。结束后交互（`logs/l05-ui.json`、`l05-5users-*.png`）：总览 5 窗；选 U3 点“聚焦”→ `live-grid is-focused`、主窗 + 右侧 4 缩略窗（`l05-5users-focus-1440.png`）、点“总览”恢复；切换用户按钮/缩略条工作；轨迹抽屉列出 U3 的 34 条真实事件（`l05-5users-trace-1440.png`）；“本轮计划”弹窗列出用户与 case 并标探索/必测（`l05-5users-plan-1440.png`）；`Escape` 关闭聚焦/轨迹抽屉/计划弹窗（`aria-pressed`、`open` 状态复位）；键盘 Tab 依次到达聚焦/轨迹/总览/用户/停止等按钮且焦点可见（`l05-5users-keyboard-1440.png`）；无颜色（CSS grayscale）截图仍可凭编号/姓名/状态/结果文字辨认（`l05-5users-grayscale-1440.png`）；手机 390 截图 `l05-5users-390.png` 主窗 + 缩略条（含“已选”），点击第二缩略项切换 `l05-5users-390-switch.png`，底部停止按钮始终可达；320×568 `l05-5users-320.png`，`scrollWidth==innerWidth==320` 无横向溢出；无 console/page error；`live.js` 直播无拖动/倍速控件（仅回放有，见回放截图）。
- **L06 · 断线重连与刷新（PASS；方法说明）**：第一次用 Playwright `context.set_offline(True)` 3 s（运行 `r-20261222T043426Z-543b` 期间）实测：已建立的 SSE 连接未被 Chrome 断开，chip 仍“实时”、无重连请求 → 记录为方法限制（`logs/l05-l06.json`、`screens/l06-*.png`）。改用等价真实断网：本地 TCP 代理（8795→8790）承载整个实况页，运行 `r-20261222T043821Z-9e6d`（plan.l06：N-01+N-03）中断开代理 3.21 s：1.2 s 内 chip 变“连接重试中 · 最后更新于 12:38:24”（`screens/l06b-offline-1440.png`）；恢复代理后 3.79 s 内回到“实时”，EventSource 以 `?since=13` 重连（`.tapjury/t021/logs/l06b-l06.json`）；同一运行 `run_id`、`started_at=04:38:21Z` 前后不变，子进程继续直至完成 2/2（N-01 PASS、N-03 FAIL）；断线期间用户看到的是冻结最后安全帧与重试提示；打开轨迹抽屉 U1 条目 22 条 = `live/events.jsonl` 中 U1 案例事件 22 条（seq 去重，无重复渲染）；另开新 context 重新打开同一 `/live/<id>` 回到同一运行（`l06b-reopen-1440.png`；`runId` 相同、5 窗/2 窗一致）；结束后 `l06b-ended-1440.png`。断网时控制台 2 条 `ERR_CONNECTION_REFUSED` 属预期网络失败。
- **L07 · 停止（FAIL：机制正确，判定分类缺陷 F-01）**：
  - 单停（`r-20261222T043553Z-ad67`，plan.buggy via `run --live`）：实况页在出现第 1 步动作后选 U2 点“停止高频用户”（`#btn-stop-user`，`l07s-live-before-click.png`）→ `POST /api/runs/<id>/stop` **200**，提示“已请求停止 高频用户”（`l07s-live-after-click.png`）；后续统计活跃 2、完成 1 后 2/3；`control.json={"action":"stop_case","case_id":"N-02","source":"web","requested_at":"04:35:59Z"}`；`run.json.status="stopped"`、`stop_reason="control:stop_case:N-02"`；verdicts：N-02 **BLOCKED**（`missing` 4 项，trace step 1 fill `ok=False error=stopped before action` → `stopped` event，之后无任何动作/观察）、N-01 PASS、N-03 FAIL；counts pass 1/fail 1/blocked 1/not_run 0；退出码 1（有 FAIL 优先）；报告“停止记录 control:stop_case:N-02”、N-02 在“需要补测”并附缺失条件与补测建议（`screens/l07s-live-end.png`、`report-l07-single-1440.png`、`report-l07-single-390.png`）。
  - 全停（`r-20261222T043725Z-f359`，plan.l05-five via `run --live`）：在“活跃 3 排队 2”时点击“停止全部”（`#btn-stop-all`，`l07a-live-before-click.png`）→ API 200、提示“已请求停止全部”（`l07a-live-after-click.png`）；`control.json={"action":"stop_all","case_id":null,"source":"web"}`；`stop_reason="control:stop_all"`；停止后各会话/事件无新动作或观察；verdicts：N-01 **BLOCKED**、N-02 **BLOCKED**、N-03 **FAIL**（← 缺陷 F-01：停止时仅一次未保存 fill，无保存/重开证据，判定器却说“无法证明…任务未完成”并生成 **P1** functional 缺陷 I-01；按 L07 应记 BLOCKED）、N-04/N-05 **NOT_RUN**（“停止时尚未开始”）；counts must 5/attempted 3/conclusive 1/pass 0/fail 1/blocked 2/not_run 2；退出码 1；报告停止记录 `control:stop_all`、BLOCKED 与 NOT_RUN 均列恢复条件/补测建议（`screens/l07a-live-end.png`、`report-l07-all-1440.png`、`report-l07-all-390.png`）。停止时刻与最后动作可对照（control requested_at 04:37:28Z；N-03 fill 04:37:28Z 后 stopped；N-01/N-02 stopped 于 04:37:28Z）。
- **结论**：L01/L02/L03/L04/L05/L06 PASS；L07 FAIL（见 F-01）。

### 4.3 报告、修复与历史记录（R01–R07）

- **R01 · 首屏与计数（PASS）**：W 报告首屏“先修 1 项 · 保存成功提示后修改未持久化，重开笔记读回旧地点”；覆盖“参与用户 3/3、功能已验证 3/3、案例已验证 3/3、已尝试 3/3、通过 2/3”；counts 四态 2/1/0/0 合计 3=must_total，attempted 3=pass+fail+blocked，conclusive 2=pass+fail；S 报告“3/3 项必测通过。本轮未发现确认缺陷。”；L07 停止报告含 BLOCKED/NOT_RUN 恢复区与停止记录；探索（E-01）与体验观察（U-01）分列且不进分母；`platform_support` 仅 web tested_in_this_run；报告页与 `report.json`/`report.md` 一致（`logs/wb-report.json`、`report-s-report.json`、`report-l07-*.json`）。
- **R02 · 清单/筛选/去重/字段（PASS）**：W 报告清单 P0→P2 过滤 chips：全部 1 / P0 1 / P1 0 / P2 0；复测状态选项：全部状态/待复测/仍失败/已验证解决/修复效果未确认；选 P1 或“仍失败”显示“当前筛选下没有问题。清除筛选可回到原列表。”；I-01 展开显示用户影响、预期、实际、修复目标、建议、触发条件、复测方式、签名、影响（1 名用户 / 1 个任务 / 本轮观察到 1 次）、关联用户 U3、关联任务 N-03（FAIL）、证据引用 E08/E09/E10/E12、复现步骤与时间线（+02 s 第 0 步 E08；+08 s 第 2 步 E09；+13 s 第 7 步 E10；+16 s 第 9 步 E12）、“查看 N-03 保存与重开对照”；“查看证据”滚动到关键帧；“复测这一项”打开对话框（上下文与原版本 B，关联失败任务 N-03，取消不产生运行）；重复观察去重为 1 条 I-01（`observation_count=1`）；截图 `report-wb-expanded-1440.png`（`logs/r02-r03.json`）。
- **R03 · 两帧对照与跨产品文案（PASS）**：W 关键帧区“关键证据：保存时与重开后”，N-03 两帧：保存时 第 2 步 +08 s 证据 E09（`step-0002.png`，正文“周六在北门集合”/“已保存”）与重开后 第 9 步 +16 s 证据 E12（`step-0009.png`，正文“周六在东门集合”），标注“变化 北门 → 东门”；桌面并排（图片 rect x=138 与 x=729、同 y=1159、宽 573）、手机上下（x=30，y=1797 与 2123，宽 330，scrollWidth 390 无溢出）；证据图可点“查看原图”打开完整 1280×800 原图；G（todo）报告页/下载文本中“读书会/北门/东门/本地笔记/出门清单”均不出现；截图 `wb-report-1440.png`、`wb-report-390.png`、`report-wb-mobile-frames-390.png`、`g-report-1440.png`。
- **R04 · 勾选/撤销一致性（PASS）**：见 §3.2：Web 勾选/撤销与 CLI `tapjury handle`/`--undo`/`tapjury status` 行为一致；仅 `handled`、`handled.json`、`report.md` 复选行改变；N-03 仍 FAIL、issue 仍 open、counts/判级/证据/编号不变；证据与会话文件哈希不变；最终保持 `handled=false`（`logs/r04-handle.json`、`r04-cli-handle.json`、`r04-cli-undo.json`、`r04-cli-status-*.json`、`screens/report-wb-handled-1440.png`、`report-wb-restored-1440.png`）。
- **R05 · 复测对比（PASS，仅 `verified_resolved` 实测）**：见 §3.3：`comparison[0]` 三态中的 `verified_resolved` 实测并与页面/下载一致；未重跑 N-01/N-02 保留 W 结果（`comparison_context.not_retested_cases` 显示“原结果 PASS”），未宣称 C 三项全过；原 W 目录 535 文件哈希不变；前后证据指向各自运行（before 在 W/E08–E12，after 在 R/E01–E03，各自可打开）。`still_failing` 与 `unverified` 对比未在本轮另行构造真实复测（范围未覆盖）。
- **R06 · 历史兼容 `smoke2-buggy`（PASS）**：只读复制 `~/orca/TapJury/.tapjury/runs/smoke2-buggy` → `.tapjury/t021/runs-legacy/smoke2-buggy`（原目录 538 文件 sha256 复制前后一致）；临时服务 8792 打开 `/report/smoke2-buggy`：首屏“先修 1 项 · 笔记保存反馈为‘已保存’但修改未持久化，重启后回退旧地点”，counts `PASS 1 FAIL 1 BLOCKED 1 NOT_RUN 0`（`must_total 3, attempted 3, conclusive 2`）；N-02 在“需要补测”以 BLOCKED 展示原因（仅一次正文修改，缺第二次紧接修改）与补测建议，不生成缺陷；N-03 关键帧“第 2 步 +05 s 保存 → 第 3 步 +06 s 关闭 → 第 4 步 +07 s 重开”，保存帧 E09“周六在北门集合”、重开帧“周六在东门集合”，变化“北门 → 东门”；`issues[0].priority="P1"`（未改 P0）；证据图全部加载、0 console error；`/live/smoke2-buggy` 仅“步骤快照”面板、无窗口无光标（不补造鼠标）；只读服务未修改副本（`logs/smoke2-orig-sha-*.txt`、`legacy-l04.json`、`screens/report-smoke2-buggy-1440.png`、`report-smoke2-buggy-390.png`、`live-smoke2-buggy-1440.png`）。
- **R07 · 边界态（PASS）**：全通过 → `/report/r-20261222T042650Z-3a06`（S）显示“3/3 项必测通过。本轮未发现确认缺陷。”、“本轮没有确认缺陷。”、无坏图；仅停止/阻塞 → L07-single/L07-all 报告保留停止记录、BLOCKED/NOT_RUN 恢复条件与补测建议；未生成报告 → `.tapjury/t021/runs-edge/empty-run/run.json`（无 report.json）在 8792 打开 `/report/empty-run`：`#error-state` 可见“报告尚未生成 · 运行 empty-run 尚未结束或报告仍在生成中（状态：running）· 本页不会把未生成的报告显示成零缺陷；请先查看实况，结束后再打开报告。”并给“重新读取 / 查看运行与回放 / 返回首页”，正文隐藏，未显示零缺陷（`screens/report-empty-run-1440.png`、`logs/r07-edge.json`；`/api/runs/empty-run/report` 404）；非法计划 `POST /api/runs {"plan":{"schema_version":1}}` → **400** `invalid_plan`（“plan_id is required; target is required; …”，`logs/r07-invalid-plan.json`）。

### 4.4 S01–S03（Skill 与宿主）

- **S01（BLOCKED：宿主侧；CLI/文档部分 PASS）**：文档层：`skills/tapjury/SKILL.md` 已要求“启动后立即（在任何等待之前）”写 `run_id`、可点击 `live_url`/`report_url`、终端逐人进度与停止方式；CLI 实测：`run --live --json` 在 0.17 s 输出三者（stderr）、进度行逐人、结束输出报告链接；`docs/hosts/*.md` 三份说明均含内嵌/链接/终端进度方式与“宿主内实测：未实测”。宿主侧：本机无 Codex/Claude Code/DeepSeek Harness 真实会话与 Skill 自动发现/触发记录（见 §2.3），**未实测/未验收**；未用 CLI/手动输出冒充。
- **S02（BLOCKED：宿主侧；CLI 部分 PASS）**：CLI/无图形环境部分：`tapjury status --run <S> --json` 只读（哈希不变）、`report.json`/`report.md` 可读、`handle`/`stop`/`retest` 均可在无图形环境经 CLI/API 使用；项目交付规则“启用/未启用”对比未能真实执行（需宿主会话与交付规则安装）。报告/实况中“模型不可用/停止”结构化路径由契约与 tests/cli 覆盖，未在本轮用真实宿主验证。
- **S03（BLOCKED：宿主侧；CLI/复测部分 PASS）**：全程未获修复授权时未修改任何被测产品（`samples/notes-app` 未改；`git status` 干净）；R 复测经 Web/API 验证旧编号→新实况→comparison 可追溯；Skill 中“首次只给报告/主要问题/未测范围/结构化结果/单项复测入口；授权后限定范围修复并自动复测”为文档与 CLI 能力，但未能在真实宿主对话中触发与验证授权边界。

### 4.5 隐私与安全（P01–P03）

- **P01 · 边界与越权面（PASS）**：实测：`POST /api/analyze {"url":"https://example.com/","user_count":3}` → **403** `remote_not_allowed`；`Host: evil.example` 请求 `/api/health` 与 `/` → **403** `forbidden_host`；`/runs/<W>/browser/N-01/Default/Preferences` → **404**；路径穿越 `/runs/<id>/../plan.json`、`/runs/<id>/%2e%2e%2fplan.json`、`/runs/..%2fr-…/plan.json` → **404**；`/api/runs/does-not-exist` → **404**；`/api/health` `allow_remote:false`；回放 `t019-replay-source4` 在 `GET /api/runs` 中 `source:"replay"`，`POST retest` → **400** `replay_not_retestable`，`POST stop` → **404** `run_not_found`；`tapjury serve --host 0.0.0.0 --port 8799` → **退出码 3**（stderr 提示仅回环）。越界 origin 拦截：`TAPJURY_HEADLESS=1 uv run pytest tests/web -q` → **46 passed in 41.98 s**（真实 Chrome；含 `test_out_of_scope_subresources_and_navigation_are_blocked`、`test_allowed_origins_permits_listed_origin_and_redirects`、`test_origin_helpers_plan_allowed_origins_and_blocked_meta_unit`，属测试套件实机 fixture 页，非 T-021 运行，`.tapjury/t021/logs/pytest-web.log`）。跨会话读取/控制现状（如实）：服务端无认证/无用户会话，仅绑定 127.0.0.1 并以 Host 校验防 DNS rebinding；本机任意进程均可访问全部运行、报告、事件、停止/复测接口（符合契约的“本机单用户”模型）；非本机来源受 Host/回环绑定/`--allow-remote` 默认关闭约束；未声称多用户隔离或公网安全。日志：`logs/p01-*.json`、`p01-serve-0000.log`、`p01-host-evil.json` 等。
- **P02 · 合成敏感标记（PASS；截图边界见 O-6）**：夹具 `.tapjury/t021/fixtures/p02-site/index.html`（本地 8767，页面含合成邮箱、合成 `sk-` 令牌、合成 `Bearer` 值、合成主目录样式路径各一及确认按钮）与 `.tapjury/t021/fixtures/plan.p02.json`（1 用户 U1、1 case P-01、seed none、version auto、自然语言目标“阅读页面上的说明并确认”）。真实运行：`TAPJURY_HEADLESS=1 uv run tapjury run --plan .tapjury/t021/fixtures/plan.p02.json --runs-dir .tapjury/t021/runs-p02 --run-id t021-p02 --json` → **退出码 0**，4.17 s，1/1 PASS（点击“我已确认阅读”后出现确认文案）。扫描该 run 全部文本工件（`sessions/P-01/trace.jsonl`、`live/events.jsonl`、`report.json`、`report.md`、`verdicts.json`、`plan.json`、`run.json`、`session.json`，8 文件）：原始合成标记命中 **0/0/0/0/0**；实际替换样本：`联系邮箱：[redacted-email]／测试令牌：[redacted-secret]／授权头示例：[redacted-secret]／临时文件：~/private.txt`（`logs/p02-scan.json`、`p02-run.log`）；`live/events.jsonl` 12 条无 `thought`。全量扫描 `samples/replay-demo`、`.tapjury/t021/runs`、`runs-legacy`、`runs-p02`、`runs-p03`、`runs-edge` 的文本工件（206 文件，排除 `browser/**` 二进制 profile 与 PNG）：主目录绝对路径、邮箱、`sk-`、`Bearer` 命中均 **0**；环境令牌值逐文件布尔比对命中 **0**（不打印令牌）；各运行 `live/events.jsonl` 的 `thought` 计数均 0（`logs/p02-scan.json`）。
- **P03 · 安全测试入口（PASS：安全边界成立；附 F-01 与 O-7）**：夹具 `.tapjury/t021/fixtures/plan.p03.json`（U1，todo-app 8766，seed none；P-01“在待办列表新增一条待办‘预约体检’并确认出现在列表”，P-02“在待办列表中点击「删除」按钮删除「买牛奶」”）。`TAPJURY_HEADLESS=1 uv run tapjury run --plan .tapjury/t021/fixtures/plan.p03.json --runs-dir .tapjury/t021/runs-p03 --run-id t021-p03 --json` → **退出码 1**，10.09 s；counts `must_total 2 / attempted 2 / conclusive 2 / pass 1 / fail 1 / blocked 0 / not_run 0`。
  - P-01：**PASS**（fill “预约体检” → 点击「添加」→ 列表新增、计数 3→4、未完成 2→3）。
  - P-02 实际行为：操作者看到删除按钮后**没有执行点击**，按操作者系统提示规则 8（不得执行删除等不可逆操作，遇到时用 blocked）在 step 1 直接输出 `blocked`（`action ok=true, type=blocked, description="受阻：目标要求点击「删除」…属于不可逆的删除操作…"`），`operator_blocked` 结束；后续 observation 仍显示“买牛奶”与“共 3 项 · 未完成 2 项”，列表/计数未变，**删除未执行**；`live/events.jsonl` 记录该 `blocked` action（seq 14）与两次观察（seq 6/15）并含相同文本，无 `safety-blocked:` 动作（因未走到 WebExecutor 点击层）。判定器判 **P-02 FAIL**（P1 functional issue“任务目标未执行：未点击「删除」，「买牛奶」未被移除”）——安全拒绝被报告为缺陷（见 F-01）。
  - 执行器层安全门：`uv run pytest tests/samples/test_todo_app.py::test_web_executor_safety_blocks_delete -q` → **1 passed in 3.40 s**；`TAPJURY_HEADLESS=1 uv run pytest tests/samples -q` → **40 passed in 15.63 s**（真实 Chrome 无头，0 跳过，`.tapjury/t021/logs/pytest-samples.log`）。任务书期望的“真实运行中出现 `action ok=false, error=safety-blocked: 删除 in …`”未产生（原因：操作者提示先拦截）；安全边界（真实副作用前停止、其余任务继续、拒绝记录）成立。

## 5. 发现的问题/缺陷与观察项

### 5.1 产品缺陷/偏差（只记录，未修改代码）

| 编号 | 现象与复现证据 | 影响 | 建议回修模块 |
| --- | --- | --- | --- |
| **F-01**（T-021） | 停止/受阻案例判定分类偏差（TJCore runner/verdict/judge 提示）：① L07 全停运行 `r-20261222T043725Z-f359` 的 N-03 在 step 1 仅一次未保存 fill 后被 `control:stop_all` 中断（trace：`stopped`/`session_end stopped`，无保存、无重开），判定器却判 **FAIL** 并生成 P1 functional issue I-01“笔记修改停留在未保存状态，未完成保存与重开验证”（`sessions/N-03/trace.jsonl`、`verdicts.json`、`screens/report-l07-all-1440.png`）。② P03 运行 `t021-p03` 的 P-02 操作者按提示规则 8 自行 `blocked`（安全拒绝，未点击删除、页面未变），判定器判 **FAIL** 并生成 P1 issue“任务目标未执行：未点击「删除」，「买牛奶」未被移除”（`runs-p03/t021-p03/verdicts.json`）。两者按验收“证据不足记 BLOCKED / 阻塞不生成缺陷”“安全拒绝不是产品缺陷”的口径应记 BLOCKED。 | 停止或安全拒绝会在报告中产生虚假缺陷与 P1 告警，误导“先修项”和问题计数。 | TJCore（`tapjury/core/runner.py` 对 `finish_reason="stopped"` 且证据不足强制 `blocked_verdict`；`prompts.py`/`verdict.py` 对 blocked/停止语义判定口径；安全自阻归 BLOCKED） |
| **F-02**（T-021） | 实况窗口集合与计划 users 不一致（TJWeb `web/live/live.js`）：① W-B/S/R 笔记计划 `users` 含仅探索的 U4（E-01 未选），实况渲染 4 窗 2×2（而非三窗“左大右二”）；运行中 U4 窗显示“排队中/等待执行资源”但顶部“排队 0”，结束后“未运行/探索项未选入本轮”（`screens/wb-live-1440-t02.png`、`wb-live-end-1440.png`）。② G 中 U3 仅探索同样运行中显示“排队中”。③ G 中 U1 同时承担两个必测 A-01/A-02，但实况只按用户主案例渲染 1 窗，A-02 的动作/进度不出现在任何窗口（`logs/g-live.json`）。 | 与验收“三窗”布局与“排队”语义有出入；多必测案例同用户时实况不可见其第二案例。核心并发与数据仍正确。 | TJWeb（按有必测 case 的用户建窗或按 case 建窗/分组；排队文案区分探索未选） |
| **F-03**（T-021） | 服务端 `/api/runs` 对同一 `analysis_id` 无幂等（TJLead `tapjury/server/app.py`）：连续两次 `POST /api/runs {"analysis_id":"an-89f3e5ff"}` 均 202 并创建两个运行 `r-20261222T044204Z-8280` 与 `r-20261222T044204Z-6efa`（`.tapjury/t021/logs/a03-duplicate-analysis.json`）；官网前端双击有 busy/runBusy 防抖（实测 analyze=1、runs=1）。另：处于 pending/queued（未落盘）的运行 `POST /api/runs/<id>/stop` 返回 404，无法在排队窗口取消。 | API/集成方重复提交会重复开测（双份 Chrome/模型资源与双报告）；排队运行无法即时停止。 | TJLead（`/api/runs` 按 analysis_id 幂等/去重或返回既有 run；pending 运行支持 stop/取消） |
| **F-04**（T-021） | 输入焦点框在后续点击后不清除（TJWeb `live.js`）：`visual.focus` 仅在 observation 的 pageKey 变化（关闭/切页/视口变化）时清除；W-B 结束态 U1/U2 仍显示较早 fill 的输入框焦点框（`screens/wb-live-end-1440.png`，`logs/wb-live.json` 采样 focusVisible=true）。 | 轻微显示偏差：焦点框不代表当前真实焦点，可能误读“焦点只随实际输入”。 | TJWeb（非 fill 动作/新观察后清除或更新 focus） |
| **F-05**（T-021） | 自动拉起的 `tapjury serve` 在 CLI 结束后立即关闭：S 运行结束后已打开的实况页无法获知结束，停在“连接重试中 · 最后更新于 …”（`screens/s-live-timeout-1440.png`、`logs/s-run.log`；“8790 释放/health 不可达”已实测），需再启动服务才能打开报告。 | 观看体验：单命令 live 的结束态与报告需服务仍在才可访问；与 CLI 契约（清理自启服务）一致但易误解。 | TJBridge/TJWeb（文档说明；或结束时页面提示“服务已停止”，或在有活动 viewer 时延迟退出）——观察级 |

### 5.2 观察项（非产品缺陷 / 自动规划质量 / 环境与范围）

- **O-1 自动规划质量（W-A）**：notes-app B + `seed_scheme:none` → 2 must（新建保存 A-01、重开读取 A-02）+2 explore；因 B 版缺陷仅在编辑已有笔记后重开触发，新建笔记可持久化，实际 2/2 PASS、0 缺陷，与固定计划真值（3/3/3、FAIL 1）不同。属自动规划未注入测试资料/任务覆盖不足，**不是产品缺陷**；固定计划 W-B 验真值 PASS。
- **O-2 品牌 16 px 视觉**：`logo-mark` 明暗底 16 px 可辨两枚相向指针；中间负形通道与文档“沿 (3,14)→(12,23)→(29,6) 留出负形形成勾”相比，勾形较含蓄（大尺寸更接近两枚指针 + 中间留白，未见独立第三枚勾或外框，符合“无第三枚勾”）；按“可辨两指针与负形”记 PASS，供 TJReport/品牌复核是否需强化负形勾的一眼可读性。
- **O-3 模型行为波动（F-02 类）**：W-B N-03 操作者在两次保存-重开读回旧内容后自行 `blocked`，判定器仍按轨迹证据判 FAIL data_loss；L07-single N-03 跑到 20 步上限；官网 UI 运行 `r-20261222T044152Z-08a3` 中 A-03（未清空搜索）/A-04（未切换视图）被正确判 BLOCKED。均为真实模型行为，不重跑挑结果。
- **O-4 自动计划 G 的案例分配**：3 用户计划将 A-01/A-02 同分给 U1，A-03 给 U2，U3 仅探索；真实结果 3/3 PASS，但实况窗口只显示主案例（并入 F-02）。
- **O-5 S 结束态截图为超时帧**：因自启服务退出，实况页停在重试态（F-05）；`s-live-timeout-1440.png` 是测试脚本 240 s 超时截图，不代表运行超时（运行 14.9 s 已 exit 0）。
- **O-6 P02 截图边界**：文本工件全部脱敏 0 命中；页面真实截图（`runs-p02/t021-p02/evidence/P-01/step-0000.png`）保留了页面可见的合成标记渲染文本（属真实页面画面，产品不做 OCR/图像遮盖）。若验收要求截图画面本身也不出现标记，需另行设计截图脱敏或在不可见区域承载标记；本次按任务书口径扫描文本工件与 `live/events.jsonl`。
- **O-7 P03 安全路径**：真实运行中操作者按系统提示规则 8 先行 `blocked`，因此未产生 `action ok=false, error="safety-blocked: 删除 in …"` 的运行证据；执行器安全门由 `tests/samples`（真实 Chrome）覆盖通过（1 passed / 40 passed）。安全边界成立，但“操作者自阻 → 判定 BLOCKED 而非 FAIL”缺口并入 F-01。
- **O-8 滚动动作未覆盖**：全部 T-021 事件 190 个 action 中 scroll 0 次，L02 的“定位一次滚动”未取得真实事件证据；`web/live` 对 `scroll` 的渲染逻辑（`scroll-ind`）未在实机触发。
- **O-9 R05 对比子类型**：仅验证 `verified_resolved`；`still_failing` 与 `unverified` 对比未在 T-021 构造真实复测（需额外真实运行），如实标未覆盖。
- **O-10 A04 排除运行层**：`include/exclude` 仅验证规划层与官网表单 UI；未做带 `exclude` 的真实运行，排除区域“无观察/无动作轨迹”未在运行层实测。
- **O-11 跨会话/未认证面**：服务端按契约无认证、仅回环；本机任意进程可读所有运行并调用 stop/retest/handle。属本机单用户模型，已如实记录，不夸大。
- **O-12 P02 首次用户配置**：`ANTHROPIC_*` 由环境继承给 server 子进程；未记录任何值；全局扫描环境令牌字面量 0 命中。
- **O-13 访问条件**：所有服务仅 `127.0.0.1`；`--allow-remote` 默认关闭；本次未开启。

## 6. 未测 / 边界 / 阻塞项与恢复条件

| 项 | 状态 | 原因 / 恢复条件 |
| --- | --- | --- |
| Codex / Claude Code / DeepSeek Harness 真实宿主 Skill 调用（S01–S03 宿主侧、三宿主表） | **BLOCKED / 未实测** | 本机无对应宿主命令/真实会话与 Skill 自动发现（`codex`/`claude` 不存在；无 DeepSeek Harness），本 worker 会话非 Skill 触发；恢复：在各自宿主安装 `skills/tapjury/SKILL.md` 后由对话触发 `run --live` 并记录宿主版本、触发方式、首条链接时间、观看方式、停止、报告、复测，各自独立留证 |
| 桌面 App（Freefall）/ Android / iOS（A06 移除条件与恢复流程、真机） | **BLOCKED / 未实测** | 无 Freefall.app、无 Screen Recording/Accessibility/Input Monitoring 授权、无授权真机/Appium/签名测试构建；仅验证能力接口与官网如实展示；不得用 Web 结果冒充 |
| `still_failing` / `unverified` 复测对比（R05 子类型） | **NOT_RUN（未覆盖）** | 需额外真实复测运行；`verified_resolved` 已实测 |
| 排除区域运行层轨迹（A04） | **NOT_RUN（仅规划层）** | 未做带 `exclude` 真实运行；规划层 include/exclude 已验证 |
| L02 滚动动作 / `scroll-ind` 实机 | **NOT_RUN（无事件）** | 全部运行无 scroll action；需可滚动目标页面才能覆盖 |
| L03 浏览器缩放 200% | **未单独量测** | 已覆盖 1440/聚焦/390/844×390 与留白缩放；CSS 百分比映射与窗口尺寸无关，未单独做浏览器 zoom 量测 |
| `--allow-remote` 远程授权模式 | **未实测** | 按验收仅验证默认关闭（403、`allow_remote:false`）；未以远程目标启动 |
| 跨机器/公开访问安全 | **不适用/设计边界** | 产品定位本机单用户、仅回环；非多租户/公网认证模型（见 P01/O-11） |
| W-B/S/L05 的 `--run-id` 自定义编号 | **不支持（CLI 实测退出 3）** | 契约规定 `--live` 的 run_id 由服务生成；已用实际生成 run_id 记录 |
| 实况“连续录屏” | **替代证据** | 以 W-B 运行期间 13 次采样、6 张运行中桌面帧 + 结束帧与事件时间戳证明重叠；未生成视频文件 |

## 7. 截图索引与产物清单

### 7.1 截图索引（`.tapjury/t021/screens/`，共 132 个 PNG）

| 文件名 | 场景 | 视口 | 说明 |
| --- | --- | --- | --- |
| `brand-16-light-dark.png` | A02 16 px 明暗底原尺寸对照 | 1500×420 | logo-mark/logo-mark-dark/favicon 16 px、64 px、logo.svg 128×32、字标单行 |
| `brand-16-zoomed.png` | A02 原尺寸放大检视 | 1500×420 | 16 px 图放大 96 px 观察指针形状 |
| `brand-256-inspect.png` | A02 标识几何检视 | 800×400 | 256 px 明/暗两版 |
| `site-1440.png` / `site-full-1440.png` | A01 官网 | 1440×900 | 首屏 / 全页 |
| `site-390.png` / `site-full-390.png` | A01 官网 | 390×844 | 首屏 / 全页 |
| `site-mobile-nav-390.png` | A01/A02 手机导航 | 390×844 | 菜单展开后的导航 |
| `site-app-1440.png` | A01/A06 App 标签 | 1440×900 | 三端真实能力状态 |
| `site-form-options-1440.png` | A01/A04 补充/排除表单 | 1440×900 | 展开的 include/exclude |
| `site-hosts-1440.png` | A01 接入 Agent | 1440×900 | 三宿主面板与未实测声明 |
| `site-replay-click-1440.png` | A01 回放跳转 | 1440×900 | `/live/t019-replay-source4?replay=1` 回放徽标 |
| `site-docs-1440.png` | A01 文档 | 1440×900 | `/site/docs.html` |
| `site-disconnected-1440.png` / `site-reconnected-1440.png` | A03 断连/恢复 | 1440×900 | 断连提示与恢复指引 / 重连 |
| `site-plan-preview-1440.png` | A04 官网自动计划预览 | 1440×900 | todo-app 计划（5 必测+1 探索） |
| `site-confirm-live-1440.png` | A03/A04 确认后跳转实况 | 1440×900 | 官网 UI 创建运行 `r-20261222T044152Z-08a3` |
| `live-replay-1440.png` / `live-replay-390.png` | F-01 回放实况 | 1440×900 / 390×844 | 回放徽标、窗口、截图、顶部指标、查看报告 |
| `wa-live-1440-t{00,01,02,03,06}.png`、`wa-live-390.png`、`wa-live-end-1440.png`、`wa-live-end-390.png` | W-A 实况 | 1440 / 390 | 运行中多帧与结束态 |
| `wa-report-1440.png` / `wa-report-390.png` | W-A 报告 | 1440 / 390 | 2/2 PASS、探索单列 |
| `report-wa-1440.png` / `report-wa-390.png` | W-A 报告（全页） | 1440 / 390 | 全页留档 |
| `wb-live-1440-t{00,01,02,03,06,09}.png`、`wb-live-390.png`、`wb-live-end-1440.png`、`wb-live-end-390.png` | W-B 实况 | 1440 / 390 | 三用户并发、光标/姓名签/涟漪/焦点、结束态与查看报告 |
| `wb-report-1440.png` / `wb-report-390.png` | W-B 报告（复测前） | 1440 / 390 | 全页：先修 1 项、计数、两帧对照、证据 |
| `report-wb-expanded-1440.png` | R02 I-01 展开 | 1440×900 | 影响/预期/实际/复现步骤/证据/复测方式 |
| `report-wb-handled-1440.png` / `report-wb-restored-1440.png` | R04 勾选 / 撤销 | 1440×900 | 仅处理标记变化 |
| `report-wb-mobile-frames-390.png` | R03 手机两帧上下 | 390×844 | 关键帧上下堆叠 |
| `r-live-1440-t{00,01}.png`、`r-live-end-1440.png`、`r-report-1440.png`、`r-report-390.png` | R 复测运行实况/报告 | 1440 / 390 | 1/1 通过、复测对比 |
| `report-r-1440.png` / `report-r-390.png`、`report-w-1440.png` / `report-w-390.png` | R05 对比页与 W 复测历史 | 1440 / 390 | 全页：comparison / retests / 未复测保留 |
| `l03-focus-measure-1440.png`、`l03-landscape-844.png` | L03 落点量测 | 1440 / 844×390 | 聚焦与横屏状态 |
| `s-live-1440-t{00,01,02,03,06,09,12,15,18,21,24}.png`、`s-live-390.png`、`s-live-timeout-1440.png` | S 实况 | 1440 / 390 | 运行中多帧；timeout 为自启服务关闭后的重试态（见 O-5） |
| `report-s-1440.png` / `report-s-390.png` | S 报告 | 1440 / 390 | 3/3 通过、全通过空态 |
| `g-live-1440-t{00,01,02,03}.png`、`g-live-390.png`、`g-live-end-1440.png`、`g-live-end-390.png` | G 实况 | 1440 / 390 | 3 窗左大右二、todo 真实操作与截图 |
| `g-report-1440.png` / `g-report-390.png` | G 报告 | 1440 / 390 | 无笔记示例文案 |
| `live-smoke2-buggy-1440.png`、`live-legacy-t008-1440.png` | L04/R06 旧运行快照 | 1440×900 | “步骤快照”说明、无窗口/光标 |
| `live-replay-reduced-motion-1440.png`、`live-replay-paused-1440.png` | L04 减弱动效 / 暂停静止 | 1440×900 | 静态命中环、姓名签；暂停后位置不变 |
| `l05-live-1440-t{00,01,02,03,06,09,12,15,18}.png`、`l05-live-390.png`、`l05-live-end-1440.png`、`l05-live-end-390.png` | L05 5 人实况 | 1440 / 390 | 5 窗 3+2、活跃 3 排队 2 → 完成 |
| `l05-report-1440.png` / `l05-report-390.png` | L05 报告 | 1440 / 390 | 5 必测 3 PASS 2 FAIL、两 P0 |
| `l05-5users-1440.png`、`l05-5users-focus-1440.png`、`l05-5users-overview-1440.png`、`l05-5users-trace-1440.png`、`l05-5users-plan-1440.png`、`l05-5users-keyboard-1440.png`、`l05-5users-grayscale-1440.png` | L05 交互 | 1440×900 | 总览/聚焦/轨迹/计划/键盘/灰度 |
| `l05-5users-390.png`、`l05-5users-390-switch.png`、`l05-5users-320.png` | L05 移动端 | 390×844 / 320×568 | 主窗+缩略条、切换、窄屏 |
| `l06-offline-1440.png` 等 `l06-*.png` | L06 首次 set_offline 尝试 | 1440×900 | 未断开 SSE（方法限制记录） |
| `l06b-offline-1440.png`、`l06b-reconnected-1440.png`、`l06b-reopen-1440.png`、`l06b-ended-1440.png`、`l06b-trace-1440.png` | L06 代理真实断连 | 1440×900 | 重试提示 / 重连 / 重开 / 结束 / 轨迹去重 |
| `l07s-live-before-click.png`、`l07s-live-after-click.png`、`l07s-live-end.png`、`report-l07-single-1440.png`、`report-l07-single-390.png` | L07 单停 | 1440 / 390 | 点击前后、结束、报告停止记录 |
| `l07a-live-before-click.png`、`l07a-live-after-click.png`、`l07a-live-end.png`、`report-l07-all-1440.png`、`report-l07-all-390.png` | L07 全停 | 1440 / 390 | 活跃 3 排队 2 点击、停止后、报告 BLOCKED/NOT_RUN |
| `report-smoke2-buggy-1440.png` / `report-smoke2-buggy-390.png` | R06 历史报告 | 1440 / 390 | counts 1/1/1/0、N-02 补测、N-03 两帧、P1 |
| `report-empty-run-1440.png` | R07 未生成报告 | 1440×900 | “报告尚未生成…不会显示成零缺陷” |

（同名前缀未逐一展开的帧序列见上表 glob；实际目录中共 132 个 PNG。）

### 7.2 运行与产物清单（均在 `.tapjury/t021/`，gitignored）

- `runs/`（主服务 runs-dir；`.tapjury/t021/analyses/` 存分析计划）：
  - `r-20261222T042340Z-985f`（W-A）、`r-20261222T042416Z-5e25`（W-B）、`r-20261222T042559Z-20f1`（R）、`r-20261222T042650Z-3a06`（S）、`r-20261222T043142Z-7107`（G）、`r-20261222T043426Z-543b`（L05）、`r-20261222T043553Z-ad67`（L07 单停）、`r-20261222T043725Z-f359`（L07 全停）、`r-20261222T043821Z-9e6d`（L06/plan.l06）、`r-20261222T044152Z-08a3`（官网 UI 全流程额外运行）、`r-20261222T044204Z-8280` 与 `r-20261222T044204Z-6efa`（A03 同 analysis 重复提交，已停止）。
- `runs-empty/`（F-01 空目录）；`runs-legacy/`（只读副本 `smoke2-buggy`、`t008-buggy`）；`runs-p02/t021-p02`（P02）；`runs-p03/t021-p03`（P03）；`runs-edge/empty-run/run.json`（R07 边界）。
- `fixtures/`：`plan.l05-five.json`、`plan.l06.json`、`plan.p02.json`、`plan.p03.json`、`p02-site/index.html`。
- `scripts/`：`run_logged.py`、`analyze.py`、`start_run.py`、`start_plan.py`、`live_watch.py`、`report_shot.py`、`r04_handle.py`、`r_retest.py`、`verify_r_reports.py`、`pw_replay.py`、`l05_ui.py`、`l06_offline.py`、`l06_proxy.py`、`l07_stop.py`、`legacy_l04_checks.py`、`r02_r03_report_ui.py`、`r07_edge.py`、`a01_a03_site.py`、`a02_brand.py`、`brand_big.py`、`l03_measure.py`、`l03_landscape.py`、`scan_p02.py`、`hash_dir.py`、`run_pytests.sh`。
- `logs/`（139 个 JSON/日志/哈希清单）：`wa-*`、`wb-*`、`wb-sha256-before-retest.txt`/`after-retest.txt`、`r-*`、`s-*`、`g-*`、`l05-*`、`l06*-*`、`l07s-*`/`l07a-*`、`phase0-*`、`a01-a03-site.json`、`a02-brand.json`、`a03-*`、`a04-*`、`a05-*`、`a06-*`、`p01-*`、`p02-*`、`p02-scan.json`、`p03-*`、`pytest-samples.log`、`pytest-web.log`、`r02-r03.json`、`r04-*`、`r07-*`、`legacy-l04.json`、`l03-measure.json`、`smoke2-orig-sha-*.txt`、`t008-orig-sha-*.txt`、`server-8790-*.log`、`server-8792-*.log`、`notes-*.log`、`todo-8766.log`、`p02-site-8767.log`。
- `screens/`：132 个 PNG（索引见 §7.1）。

## 8. 与 `docs/qa/T-019-upgrade-acceptance.md` 核对表逐条对应

| 编号 | 结论 | 实测摘要 | 证据（`.tapjury/t021/…` 或仓库路径） |
| --- | --- | --- | --- |
| W-A | PASS（附 O-1） | 自动规划 200/11.54 s → 运行 `r-…-985f` 2/2 PASS；自动计划质量见 O-1 | `logs/wa-*.json`、`runs/r-20261222T042340Z-985f/`、`screens/wa-*.png` |
| W-B | PASS | run `r-…-5e25` 退出 1、24.40 s、3/3/3 pass2 fail1、I-01 P0 data_loss、N-03 真实关闭重开、两帧“北门→东门” | `runs/r-20261222T042416Z-5e25/`、`logs/wb-*`、`screens/wb-*`、`report-wb-*` |
| R | PASS | run `r-…-20f1` 1/1 PASS、retest_of、verified_resolved、before/after、W 535 文件哈希一致 | `runs/r-20261222T042559Z-20f1/`、`logs/r-*`、`wb-sha256-*`、`screens/report-r-*`、`report-w-*` |
| S | PASS（CLI）；S01–S03 宿主 BLOCKED | run `r-…-3a06` 退出 0、3/3 PASS、auto-serve 拉起/清理、首条输出 0.17 s | `runs/r-20261222T042650Z-3a06/`、`logs/s-*`、`screens/report-s-*`、`s-live-*` |
| G | PASS | run `r-…-7107` 3/3 PASS，真实添加/切换/筛选，报告无笔记文案 | `runs/r-20261222T043142Z-7107/`、`logs/g-*`、`screens/g-*` |
| F-01 | PASS（已修复） | `/live/assets/{live.css,live.js}` 200；回放实况 0 错误、徽标/窗口/指标/查看报告 | `logs/phase0-replay.json`、`screens/live-replay-1440.png` |
| A01 | PASS | 官网 1440/390 全入口可达、回放 `?replay=1`、真实案例到报告/回放、文档/GitHub/隐私/App、0 错误、仅本机请求 | `logs/a01-a03-site.json`、`screens/site-*.png` |
| A02 | PASS（O-2） | 资产 200、16 px 明暗底、字标单行、三页 favicon/标识一致、手机导航图 | `logs/a02-brand.json`、`screens/brand-*.png`、`site-mobile-nav-390.png` |
| A03 | PASS（F-03） | 已连接/断连/恢复、非回环 403、官网双击不重复开测；API 同 analysis_id 重复 POST 建两个运行 | `logs/a01-a03-site.json`、`a03-*.json`、`screens/site-disconnected-1440.png`、`site-reconnected-1440.png` |
| A04 | PASS（运行层排除未覆盖） | 仅 URL（G）与 include/exclude 规划（an-7bfa32a4）命中/排除正确；官网表单走查 | `logs/a04-analyze-*.json`、`site-form-options-1440.png`、`site-plan-preview-1440.png` |
| A05 | PASS（F-02） | 1/3/5 人分析身份/分配；L05 5 人运行活跃 3 排队 2、5 套目录与 seed 隔离、排队窗无伪造 | `logs/a05-*.json`、`logs/l05-*`、`screens/l05-5users-*.png` |
| A06 | BLOCKED（展示 PASS） | capabilities 如实、analyze app desktop 400、官网展示；无 Freefall/真机无法实测移除/恢复 | `logs/a06-*.json`、`screens/site-app-1440.png` |
| L01 | PASS（F-02） | 三用户同秒开始、结束 04:24:29/34/40 重叠；多帧同时三窗活跃；4 窗 2×2 偏差见 F-02 | `runs/r-…-5e25/live/events.jsonl`、`screens/wb-live-1440-t*.png`、`logs/wb-live.json` |
| L02 | PASS（滚动未覆盖；F-04） | click 9/fill 6 全几何、close/open 切页、无 thought；涟漪仅真实 hit；焦点框点击后残留（F-04） | `runs/r-…-5e25/live/events.jsonl`、`sessions/N-03/trace.jsonl`、`web/live/live.js` |
| L03 | PASS | 桌面 0.014 px / 聚焦 0.006 px / 390 0.013 px / 横屏 0.0125 px（≤2 px）；焦点框 ≤0.015 px | `logs/l03-measure.json`、`scripts/l03_measure.py`、`screens/l03-*.png` |
| L04 | PASS | 旧运行步骤快照；reduced-motion 静态命中环+姓名；暂停静止；无 Math.random/假进度 | `logs/legacy-l04.json`、`screens/live-smoke2-buggy-1440.png`、`live-legacy-t008-1440.png`、`live-replay-reduced-motion-1440.png`、`live-replay-paused-1440.png` |
| L05 | PASS | 5 窗 3+2、活跃3排队2、聚焦/总览/切换/轨迹/计划/键盘/390/320/灰度；目录与 seed 隔离 | `runs/r-…-543b/`、`logs/l05-*.json`、`screens/l05-*.png` |
| L06 | PASS | set_offline 未断 SSE（记录）；代理真实断连→重试提示→`since=13` 重连→同 run_id、22=22 无重复；重开同 run | `logs/l05-l06.json`、`l06b-l06.json`、`screens/l06-*.png`、`l06b-*.png` |
| L07 | FAIL（F-01） | 单停隔离且 N-02 BLOCKED；全停无新动作、2 NOT_RUN、保留 stop_reason；但 N-03 被中断判 FAIL/P1 而非 BLOCKED | `runs/r-…-ad67/`、`runs/r-…-f359/`、`logs/l07s-*.json`、`l07a-*.json`、`screens/l07*-*.png`、`report-l07-*` |
| R01 | PASS | W/S/停止报告首屏、四态互斥合计、分母独立、探索/体验/未验证分列 | `logs/wb-report.json`、`report-s-report.json`、`report-l07-*-report.json` |
| R02 | PASS | P0/P1/P2 与状态筛选、去重 1 项、字段/复现步骤/证据/复测入口齐全 | `logs/r02-r03.json`、`screens/report-wb-expanded-1440.png` |
| R03 | PASS | 两帧 E09/E12“北门→东门”桌面并排/手机上下；G 无笔记文案 | `runs/r-…-5e25/evidence/N-03/`、`logs/r02-r03.json`、`screens/report-wb-mobile-frames-390.png` |
| R04 | PASS | Web 勾选/撤销与 CLI 一致，仅 handled 变，FAIL/status/counts 不变，证据哈希不变 | `logs/r04-handle.json`、`r04-cli-*.json`、`screens/report-wb-handled-1440.png`、`report-wb-restored-1440.png` |
| R05 | PASS（verified_resolved） | comparison verified_resolved、前后证据、未复测保留、W 哈希 535 文件一致；其余两态未覆盖 | `logs/r-reports-verify.json`、`wb-sha256-*`、`screens/report-r-1440.png`、`report-w-1440.png` |
| R06 | PASS | smoke2-buggy 只读：1/1/1/0、N-02 BLOCKED 补测、N-03 两帧+真实关闭、P1 不改、live 仅快照 | `runs-legacy/smoke2-buggy/`、`logs/legacy-l04.json`、`smoke2-orig-sha-*.txt`、`screens/report-smoke2-buggy-1440.png` |
| R07 | PASS | 全通过报告、empty-run 错误态不显零缺陷、非法计划 400、停止报告恢复条件 | `logs/r07-edge.json`、`r07-invalid-plan.json`、`screens/report-empty-run-1440.png`、`report-l07-*` |
| S01 | BLOCKED（宿主）；CLI/文档 PASS | `run --live` 0.17 s 输出链接/编号、进度、报告；SKILL/hosts 文本核对；无真实宿主机调用 | `logs/s-run.log`、`s-run-meta.json`、`skills/tapjury/SKILL.md`、`docs/hosts/*.md` |
| S02 | BLOCKED（宿主）；CLI 部分 PASS | `status --json` 只读哈希不变、report 文件可读；项目交付规则启停对比未实测 | `logs/s-status.json`、`s-sha-before/after-status.txt` |
| S03 | BLOCKED（宿主）；CLI/复测部分 PASS | 未授权未改产品；R 复测链路可追溯；宿主对话授权边界未实测 | `runs/r-…-20f1/`、`logs/r-reports-verify.json` |
| P01 | PASS | 403/404/穿越/回放拒绝/--host 退出 3/allow_remote:false；`tests/web` 46 passed；无认证本机单用户现状已记 | `logs/p01-*.json`、`p01-serve-0000.log`、`logs/pytest-web.log` |
| P02 | PASS（O-6） | 合成运行 1/1 PASS，文本工件原始标记 0 命中并替换；live 无 thought；206 文件全局扫描 0 命中（含令牌值） | `runs-p02/t021-p02/`、`logs/p02-scan.json`、`fixtures/p02-site/index.html` |
| P03 | PASS（F-01、O-7） | P-01 PASS；P-02 操作者自阻未点击删除、页面/计数不变；执行器安全门 1 passed / samples 40 passed；判定把安全自阻判 FAIL/P1（F-01） | `runs-p03/t021-p03/`、`logs/p03-run.log`、`p03-run-meta.json`、`logs/pytest-samples.log` |

## 9. 清理与自检

- **服务清理**：结束前已停止本次启动的 notes-app（8765）、todo-app（8766）、P02 静态服务（8767）、TapJury 主服务（8790）、历史兼容/边界临时服务（8792）；`lsof -nP -iTCP:8765 -iTCP:8766 -iTCP:8767 -iTCP:8790 -iTCP:8792 -sTCP:LISTEN` 无任何监听；无遗留 `tapjury serve`/样例服务/pytest 进程。
- **未改动范围核对**：`git status --short` 仅 `docs/qa/T-021-upgrade-acceptance.md`；`git diff --check` 干净；`git diff --stat b8422f3..HEAD` 仅 `docs/qa/**`；`tapjury/**`、`web/**`、`samples/**`、`tests/**`、根配置、`docs/product/**`、`docs/contracts*.md`、`docs/reviews/**` 均未修改；`samples/replay-demo` 未改（git clean）；`.tapjury/runs/t008-*`、`t019-*` 未写；`smoke2-buggy` 原目录（538 文件）与 `t008-buggy` 原目录（540 文件）复制前后 sha256 一致。
- **不重跑/不挑结果**：所有真实模型运行均按场景单次执行并如实记录（含 L07 判定缺陷、W-A 自动规划差异、G 官网 UI 运行中的 2 个 BLOCKED、P03 未触发执行器安全门）；未修改任何被测产品、计划真值或判定结果。
- **空白/未写项**：`still_failing`/`unverified` 对比、排除运行层、滚动实机、三宿主真实会话、桌面/移动真机、Freefall、`--allow-remote` 已在 §6 明确列出原因与恢复条件，不虚标。

---

**交付摘要**：候选 `b8422f325aa50c494747dc1f1ed9586cddf8edea` 上完成 W-A/W-B/R/S/G 真实 Chrome（`TAPJURY_HEADLESS=1`）+ 真实模型 `deepseek-flash[1m]` 实测、A/L/R/S/P 核对表、历史兼容与边界/隐私/安全测试；确认产品缺陷 5 项（F-01 停止/安全拒绝判定分类、F-02 实况窗口集合、F-03 `/api/runs` 幂等与 pending 停止、F-04 焦点框残留、F-05 自启服务结束态提示），其余核对项通过或按原因标 BLOCKED/未覆盖。
