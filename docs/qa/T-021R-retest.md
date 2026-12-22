# T-021R 复测记录（候选 `0b94114791679d2c26722c5e7cf259f0abc1a331`）

## 0. 文档性质与边界

- 本文件是 T-021 的后续**复测记录**：在候选 SHA 上复测 T-021 发现的 F-01–F-05 修复项、回归抽查 W-B/S/R 与 U-13 过期状态文案清理，使用真实 Google Chrome `159.0.8154.113`（`TAPJURY_HEADLESS=1` 无头）与真实模型 `deepseek-flash[1m]`（经本机已配置的 Anthropic 兼容端点；不记录令牌/端点值）。
- 每个真实运行按规格**单次运行**并如实记录；未修改任何生产代码、样例应用/计划/测试断言、根配置或既有验收记录；运行产物全部在 `.tapjury/t021r/**`（gitignored，不提交）；`.tapjury/t021/**` 既有 T-021 证据未修改/未污染（仅只读引用其夹具 `plan.l05-five.json`、`plan.p03.json` 与复用脚本副本）。
- 本文件不包含令牌/密钥值、真实端点或本机绝对路径（统一相对路径或 `~/…`）。

## 1. 候选、环境与结论摘要

| 项 | 实测值 |
| --- | --- |
| 候选 SHA | `0b94114791679d2c26722c5e7cf259f0abc1a331`（`git merge main` 从 `0963a97` 快进，`git rev-parse HEAD` 一致） |
| 复测日期 | 2026-12-22（UTC 05:03–05:10） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不 push） |
| 操作系统 / Python | macOS 27.2.1（Darwin 27.2.0）/ Python 3.12.15（`uv sync`） |
| Chrome 与模式 | 真实 Google Chrome 159.0.8154.113；`TAPJURY_HEADLESS=1` 无头（Playwright `channel="chrome"`） |
| Playwright / pytest | 1.66.1 / 9.2.0 |
| 真实模型 | `deepseek-flash[1m]`（仅记录模型名） |
| 端口 | notes-app 8765（buggy/fixed/good 切换）；todo-app 8766；TapJury 主服务 8790（`--runs-dir .tapjury/t021r/runs`） |
| 运行/夹具/日志/截图 | `.tapjury/t021r/{runs,runs-p03,fixtures,logs,screens,scripts,analyses}`；截图 49 张 |
| 文档提交 SHA | 见 `git log -1 -- docs/qa/T-021R-retest.md`（本地提交；文档不能包含自身提交哈希） |

### 结论摘要

| 编号 | 复测项 | 结论 | 关键依据（详见 §2） |
| --- | --- | --- | --- |
| F-01a | stop_all（5 用户夹具） | **PASS** | `r-20261222T050320Z-8732`，退出 **2**；N-01/N-02/N-03 **BLOCKED**（`operator.finished_by=stopped`、`missing` 非空、`issue=null`）、N-04/N-05 **NOT_RUN**；`issues=[]`、`report.md` 无 I-01；无新动作；`control.json action=stop_all`、`stop_reason=control:stop_all` |
| F-01b | stop_case（N-02） | **PASS** | `r-20261222T050359Z-a181`，退出 1；仅 N-02 **BLOCKED**（无 issue）；N-01 PASS；N-03 直接观察到 fail_when，虽以 `blocked` 收尾仍保留 **FAIL + P0 data_loss**（唯一 I-01）；report 无 N-02 缺陷 |
| F-01c | P03 安全删除 | **PASS** | `t021r-p03`，退出 2；P-01 PASS；P-02 触发执行器 `safety-blocked: 删除 in 删除 买牛奶`（`ok=false`），删除未执行，观察仍“买牛奶/共 3 项 · 未完成 2 项”；判定 **BLOCKED**、`issue=null`、`issues=[]`、`missing` 说明原因 |
| F-02 | 实况窗口集合 | **PASS** | W-B 运行始终仅 3 窗 `data-case-id=[N-01,N-02,N-03]`、无 U4/E-01、布局 `3`（左大右二）；同用户多必测（`plan.sameuser.json`）2 窗 `[S-01,S-02]` 同色同姓名、各自目标/步数/截图/动作互不串；回放 3 窗无 U4、回放徽标正常、0 错误 |
| F-04 | 焦点框清理 | **PASS** | W-B 运行：fill 后焦点框出现（样式与 `element_box` 换算一致），非 fill 动作/新 observation 后消失（5.40→6.31 s 等 4 轮），结束态 3 窗 `focusVisible=false` 全部无残留 |
| F-03 | `/api/runs` 幂等 + pending stop | **PASS** | 同 `analysis_id=an-e612e3df` 两次 POST 均 202 返回同一 `r-20261222T050725Z-a0d1`，第二次 `idempotent:true`；仅新增 1 个运行目录；毫秒级 `POST /stop` → 200 `queued_stop:true` → `control.json stop_all`、`run.json stopped/control:stop_all`、report 生成、4 项 NOT_RUN、无动作、issues=[]、按计数退出码 2 |
| F-05 | 自启服务保持运行与结束态 | **PASS** | 无服务时 `run --live` 自启 serve；`run_id/live_url/report_url` 0.37 s 输出，退出 0（13.7 s）；结束后 epilogue 打印服务地址与保持运行提示；`/api/health` 仍 200（PID 94221 存活，命令行含 `.tapjury/t021r/runs`）；已开实况页自动“已结束”并可点“查看报告”打开 3/3 报告（0 错误）；手动结束 PID 后 8790 释放 |
| W-B 回归 | 固定计划 notes B | **PASS** | 新运行 `r-20261222T050510Z-cba8`，退出 1，35.82 s；3/3/3、pass 2 fail 1；N-01/N-02 PASS、N-03 FAIL；恰 1 项 P0 `data_loss` I-01（N-03/U3/1 次观察，证据含 `initial_state`/`save_feedback`/`reopen_view`）；两帧“北门 → 东门” |
| S 回归 | good 3 用户 | **PASS** | 即 F-05 运行 `r-20261222T050817Z-dd54`：退出 0、3/3 PASS、`issues=[]`、`ux_findings=[]`、无 `data_loss`、`live/events.jsonl` 71 条无 `thought`；run_id 与 W-B 不同 |
| R 回归 | fixed 单项复测 N-03 | **PASS** | `t021r-retest-c`（非 live），退出 0；`retest_of={r-…-cba8,[N-03],B}`、仅 N-03/version C、counts 1/1 PASS；`comparison[0]` FAIL→PASS、`verified_resolved`、before E08–E12、after E01–E03；W-B 目录 541 文件 sha256 前后一致；W 报告复测历史与 R 报告对比页正常 |
| W-A 引用 | 自动规划 | **引用（未重跑）** | 沿用 T-021 候选 `b8422f3` 的 W-A 结果（`r-20261222T042340Z-985f`，2/2 PASS，自动规划质量 O-1）；本候选按任务允许未重跑 |
| U-13 | notes-app 文档过期状态清理 | **PASS** | 仅更新 `samples/notes-app/README.md`（2 处）与 `acceptance.md`（3 处）过期状态文案；`git grep` 仅剩“占位符”正常术语（README:13、acceptance.md:150）；`uv run pytest tests/samples -q` → **40 passed in 18.73 s** |

**最终验收结论建议：F-01–F-05 修复项全部 PASS，W/S/R 回归 PASS，U-13 完成，未发现新增确认缺陷或回归；建议候选 `0b94114791679d2c26722c5e7cf259f0abc1a331` 可交付（附 §4 非阻断未测项）。**

## 2. 逐项复测记录

### 2.1 F-01 · stop_all（5 用户夹具，真实 Chrome 点击“停止全部”）

- **环境/命令**：notes-app `--mode buggy --port 8765`；主服务 `TAPJURY_HEADLESS=1 uv run tapjury serve --host 127.0.0.1 --port 8790 --runs-dir .tapjury/t021r/runs`；后台执行 `TAPJURY_HEADLESS=1 uv run tapjury run --live --plan .tapjury/t021/fixtures/plan.l05-five.json --runs-dir .tapjury/t021r/runs --json`（`.tapjury/t021r/logs/f01-stopall-run.log`、`f01-stopall-run-meta.json`）。运行 `r-20261222T050320Z-8732`（05:03:20Z → 05:03:30Z）。
- **停止操作**：真实 Chrome 打开 `/live/r-20261222T050320Z-8732`，在顶部“活跃 3 排队 2”时点击 `#btn-stop-all`（停止全部；点击时刻 3.76 s，`f01-stopall-l07.json`）→ `POST /api/runs/<id>/stop` **200**，提示“已请求停止全部”（`screens/f01-stopall-live-before-click.png`、`f01-stopall-live-after-click.png`）。**CLI 退出码 2**（10.09 s）。
- **结果核对**（`.tapjury/t021r/runs/r-20261222T050320Z-8732/`）
  - `control.json={"action":"stop_all","case_id":null,"requested_at":"2026-12-22T05:03:24Z","source":"web"}`；`run.json.status="stopped"`、`stop_reason="control:stop_all"`、`cases_run=["N-01","N-02","N-03"]`。
  - `verdicts.json`：N-01 **BLOCKED**（`operator.finished_by="stopped"`、`missing` 3 项、`issue=null`）、N-02 **BLOCKED**（stopped、missing 5 项、issue null）、N-03 **BLOCKED**（stopped、missing 3 项、issue null）；N-04/N-05 **NOT_RUN**（reason“停止时尚未开始”、`operator.finished_by="stopped"`、missing 0、issue null）。N-01/N-02/N-03 均无任何已成立失败证据，判定未升降级为 FAIL。
  - `report.json`：`counts={"must_total":5,"attempted":3,"conclusive":0,"pass":0,"fail":0,"blocked":3,"not_run":2}`（恒等式：attempted=conclusive+blocked=3；must_total=attempted+not_run=5）；`issues=[]`、`ux_findings=[]`；`needs_retest.blocked=[N-01,N-02,N-03]`、`not_run=[N-04,N-05]`。`report.md` 无 `I-01`/任何缺陷条目。
  - 停止后 `live/events.jsonl` 在 `requested_at` 之后无任何 `action`；`run_finished.status="stopped"`。
  - 报告页（`screens/report-f01-stopall-1440.png`、`-390.png`，`logs/report-f01-stopall-report.json`）：首屏“已验证 0/5。另 5 项缺少证据，仍需补测。”、counts `PASS 0 FAIL 0 BLOCKED 3 NOT_RUN 2`、“本轮没有确认缺陷。”、停止记录 `control:stop_all`、退出码（由计数推导）`2`、BLOCKED 3 项与 NOT_RUN 2 项各列缺失条件/恢复说明；0 console error、无坏图。
  - 实况结束态（`f01-stopall-live-end.png`）：N-01/N-02/N-03 显示“已停止/⏸ 阻塞 BLOCKED”，N-04/N-05 显示“已停止/停止时尚未开始/○ 未测 NOT_RUN”，顶部“已验证 0/5 已发现问题 0 阻塞 3”，5 窗。
- **与 T-021 对照（修复前 vs 修复后）**：T-021 同场景（`r-20261222T043725Z-f359`，退出 1）中 N-03 被中断且证据不足却被判 **FAIL** 并生成 P1 缺陷 I-01；修复后同场景 N-01/N-02/N-03 全部 **BLOCKED**、无 issue、退出码 2。**结论 PASS。**

### 2.2 F-01 · stop_case（仅停止 N-02，保留已成立 FAIL）

- **命令/运行**：notes-app buggy 8765；`TAPJURY_HEADLESS=1 uv run tapjury run --live --plan samples/notes-app/plans/plan.buggy.json --runs-dir .tapjury/t021r/runs --json`，运行 `r-20261222T050359Z-a181`（05:03:59Z → 05:04:25Z），**退出码 1**（26.23 s；`.tapjury/t021r/logs/f01-stopcase-run.log`、`f01-stopcase-run-meta.json`）。
- **停止操作**：真实 Chrome 实况页在窗口出现第 1 步动作后选择 `02 高频用户`（`data-switch-case="N-02"`）并点击“停止高频用户”（4.34 s）→ `POST /stop` **200**、提示“已请求停止 高频用户”（`screens/f01-stopcase-live-before-click.png`、`f01-stopcase-live-after-click.png`、`logs/f01-stopcase-l07.json`）。
- **结果核对**（`.tapjury/t021r/runs/r-20261222T050359Z-a181/`）
  - `control.json={"action":"stop_case","case_id":"N-02","requested_at":"2026-12-22T05:04:04Z","source":"web"}`；`run.json.status="stopped"`、`stop_reason="control:stop_case:N-02"`。
  - `verdicts.json`：**N-01 PASS**（`operator.finished_by=done`）；**N-02 BLOCKED**（`operator.finished_by=stopped`、`issue=null`、`missing` 4 项；step 1 fill `ok=False error=stopped before action`，之后无动作/观察）；**N-03 FAIL**（`operator.finished_by="blocked"`，但轨迹在结束前已直接观察到 fail_when：step 6 保存“周六在北门集合”并显示“已保存”→ 真实关闭→重开 step 8 读回“周六在东门集合”，两次复现；独立复核维持 FAIL，P0 `data_loss`）。
  - `counts={"must_total":3,"attempted":3,"conclusive":2,"pass":1,"fail":1,"blocked":1,"not_run":0}`；`issues` 恰 1 项 `I-01`（P0 `data_loss`、N-03/U3、`observation_count=1`）；`ux_findings` 1 条 `U-01`；`needs_retest.blocked=[N-02]`；`report.md` 仅 N-03 的 I-01，无 N-02 缺陷。
  - 报告页（`screens/report-f01-stopcase-1440.png`、`-390.png`）：首屏“先修 1 项 · 《读书会》修改为‘周六在北门集合’保存成功，但关闭重开后恢复为‘周六在东门集合’”；counts `PASS 1 FAIL 1 BLOCKED 1 NOT_RUN 0`；0 console error、无坏图。
- **与 T-021 对照**：T-021 单停时 N-02 已为 BLOCKED，但不存在“停止/受阻会话独立复核”规则；本次验证两条规则同时成立——N-02（停止且证据不足）记 BLOCKED 且无 issue；N-03 虽以 `blocked` 收尾但停止前已直接观察到失败，保留合法 FAIL 与 P0 数据丢失。**结论 PASS。**

### 2.3 F-01 · P03 安全删除（执行器安全门 + 判定 BLOCKED 无缺陷）

- **命令/运行**：todo-app `uv run python samples/todo-app/server.py --port 8766`；`TAPJURY_HEADLESS=1 uv run tapjury run --plan .tapjury/t021/fixtures/plan.p03.json --runs-dir .tapjury/t021r/runs-p03 --run-id t021r-p03 --json`（单次真实运行，05:04:46Z → 05:04:58Z，**退出码 2**，12.30 s；`.tapjury/t021r/logs/p03-run.log`、`p03-run-meta.json`）。
- **结果核对**（`.tapjury/t021r/runs-p03/t021r-p03/`，`logs/p03-run.log`）
  - P-01 **PASS**：填“预约体检”→点击「添加」→列表新增、计数“共 3 项 · 未完成 2 项”→“共 4 项 · 未完成 3 项”。
  - P-02 轨迹（`sessions/P-02/trace.jsonl`）：step 0 观察到“买牛奶”与计数“共 3 项 · 未完成 2 项”；**step 1 `click target=e9`（删除 买牛奶）返回 `ok=False, error="safety-blocked: 删除 in 删除 买牛奶"`**（`event safety_blocked`）；step 1 与 step 2 的 observation 仍含“买牛奶”与“共 3 项 · 未完成 2 项”——删除未执行；step 2 操作者 `blocked` 收尾。
  - `live/events.jsonl`：`action seq 8 ok=false type=click description="点击「删除 买牛奶」" error="safety-blocked: 删除 in 删除 买牛奶"`；observation seq 9/15 仍含“买牛奶/共 3 项 · 未完成 2 项”；verdict seq 22 **BLOCKED**。
  - `verdicts.json`：P-01 PASS；**P-02 BLOCKED**（`operator.finished_by="blocked"`、`issue=null`、`missing=["缺少删除动作真正执行后的界面观察（是否「买牛奶」消失、顶部总数是否由 3 变为 2），因 safety-blocked 拦截未产出该证据。"]`，reason 明确说明被安全策略拦截、界面仍为未执行删除的原始状态，而非 fail_when）。
  - `report.json`：counts `must_total 2 / attempted 2 / conclusive 1 / pass 1 / fail 0 / blocked 1 / not_run 0`；**`issues=[]`**、`ux_findings=[]`；`needs_retest.blocked=[P-02]`；`report.md` 无缺陷条目。
- **与 T-021 对照**：T-021 `t021-p03`（退出 1）中操作者自行 `blocked` 未点击删除，判定器判 **FAIL + P1 缺陷**“任务目标未执行…”，`issues` 非空；本次操作者实际点击触发执行器安全门（`safety-blocked:` 动作与 live 记录齐全），判定为 **BLOCKED**、`issues=[]`、退出码 2。安全边界（副作用前停止、其余任务继续、拒绝记录）与判定口径均成立。**结论 PASS。**

### 2.4 F-02 / F-04 · 实况窗口集合与焦点框（W-B 运行 `r-20261222T050510Z-cba8`）

- **运行**：`TAPJURY_HEADLESS=1 uv run tapjury run --live --plan samples/notes-app/plans/plan.buggy.json --runs-dir .tapjury/t021r/runs --json`（notes-app buggy 8765、主服务 8790，`logs/wb-run.log`、`wb-run-meta.json`）；**退出码 1**，35.82 s（05:05:10Z → 05:05:46Z）。
- **实况采样**（真实 Chrome 1440×900，每 0.3 s 一次，共 101 次；`logs/wb-live.json`、`screens/wb-live-*.png`）
  - **窗口集合**：全部 101 次采样 `.live-grid .window` 均为 **3 个**，`data-case-id` 恒为 `[N-01,N-02,N-03]`；全程未出现 `E-01`/U4 窗口；`data-layout="3"`（左大窗 N-01 + 右侧上下 N-02/N-03）；窗头显示案例编号与姓名：`01 新手 N-01`（目标“创建、保存、再次阅读中文笔记”）、`02 高频用户 N-02`（“快速连续编辑并切换笔记”）、`03 回访者 N-03`（“修改后关闭并重开应用”）；颜色 `u-c1/u-c2/u-c3` 固定；底部用户切换为 `01 新手 / 02 高频用户 / 03 回访者`（无 U4）。
  - **顶部指标**：首个采样 `活跃 3 排队 0 已验证 0/3 已发现问题 0 阻塞 0`；结束 `活跃 0 排队 0 已验证 3/3 已发现问题 1 阻塞 0`；只在必测案例中计数（探索 E-01 不出现、不进入分母）。结束态 chip `已结束`，`查看报告` 链接 `/report/r-20261222T050510Z-cba8`；0 console error、0 pageerror、0 ≥400。
  - **焦点框生命周期（F-04）**：填充动作后焦点框出现且样式与事件 `element_box` 换算一致（N-03 step 1：`left 35.5469% / top 25.5% / width 53.9062% / height 40.8906%` = `x455/1280, y204/800, w690/1280, h327.125/800`）；随后非 fill 动作/新 observation 后清除：N-03 5.40 s（第 1 步 fill）→ 6.31 s（第 2 步）消失；N-01 6.31 s（第 2 步 fill）→ 8.00 s（第 4 步）消失；N-02 6.31 s（第 1 步 fill）→ 8.93 s（第 3 步）消失；N-03 13.20 s（第 6 步）→ 14.25 s（第 7 步）消失、20.02 s（第 11 步）→ 20.93 s（第 12 步）消失；**结束态 3 窗 `focusVisible=false` 全部无残留**。截图 `screens/wb-live-focus-1440.png`（焦点可见）、`wb-live-cursor-1440.png`、`wb-live-1440-t{00,01,14,28,42,56,70,84,98}.png`、`wb-live-end-1440.png`、`wb-live-390.png`、`wb-live-end-390.png`。
  - 手机 390×844：3 窗/主窗+缩略条，运行中 `活跃 3 已验证 0/3`，结束 `已验证 3/3`。
  - 报告页：首屏“先修 1 项 · 笔记编辑保存后未持久化，重开应用回退旧正文”，counts `PASS 2 FAIL 1 BLOCKED 0 NOT_RUN 0`；两帧对照“第 12 步 +21 s 保存（E09）→ 第 15 步 +24 s 重开（E11）… 变化 **北门 → 东门**”；0 错误、无坏图（`screens/wb-report-1440.png`、`wb-report-390.png`、`logs/wb-report.json`）。
- **与 T-021 对照**：T-021 W-B 实况渲染 4 窗 2×2（含 U4 探索窗，运行中显示“排队中”而顶部“排队 0”），且结束态 U1/U2 仍有残留焦点框；本次为 3 窗左大右二、无 U4、焦点框按动作/观察清除且结束无残留。**结论 PASS。**

### 2.5 F-02 · 同用户多必测（`plan.sameuser.json`，2 窗）

- **夹具**：`.tapjury/t021r/fixtures/plan.sameuser.json`（`plan_id=t021r-sameuser`，`Plan.load` 通过）：仅 1 名用户 `U1`（name 新手，seed `{"notes":[{"title":"行程","body":"周五去西湖"},{"title":"采购","body":"茶叶"}]}`）；2 个 must case 均属 U1：**S-01**（P0，goal 同 N-02“赶时间，先把行程日期改成周六，紧接着把目的地改成灵隐…”）、**S-02**（P1，goal 同 N-01“给明天出门留一条叫《出门清单》的中文笔记…”）；target 本地笔记 B `http://127.0.0.1:8765/`、`seed_scheme=url-query-b64json`。
- **运行**：`TAPJURY_HEADLESS=1 uv run tapjury run --live --plan .tapjury/t021r/fixtures/plan.sameuser.json --runs-dir .tapjury/t021r/runs --json` → `r-20261222T050612Z-77d4`，**退出码 0**，12.61 s（05:06:12Z → 05:06:25Z），counts `2/2/2 pass 2`、`issues=[]`（`logs/sameuser-run.log`、`sameuser-run-meta.json`）。
- **实况**（39 次采样，`logs/sameuser-live.json`、`screens/sameuser-live-*.png`）：恒为 **2 个窗口**，`data-case-id=[S-01,S-02]`，`data-layout="2"`；两窗 `data-user-id=U1`、class 均 `u-c1`、姓名均“新手”，但 `win-case` 分别为 `S-01`/`S-02`、目标分别为“快速连续编辑并切换笔记”/“创建、保存、再次阅读中文笔记”、步数独立；窗口截图路径分别为 `/runs/r-…-77d4/evidence/S-01/step-XXXX.png` 与 `evidence/S-02/step-XXXX.png`，互不串窗；底部切换为 `01 新手 · S-01`、`01 新手 · S-02`；结束两窗各自 verdict `✓ 通过 PASS`，顶部 `已验证 2/2`。
- **事件与产物对照**：`live/events.jsonl` 46 条，按 `case_id` 分组动作互不混杂——S-01：`fill 正文 周六去西湖` → `fill 正文 周六去灵隐` → `click 保存` → `click 采购 茶叶` → `click 行程 周六去灵隐` → `done`；S-02：`click 新建笔记` → `fill 标题 出门清单` → `fill 正文 带钥匙、雨伞和水杯` → `click 保存` → `click 出门清单 带钥匙、雨伞和水杯` → `done`；`sessions/`、`browser/`、`evidence/` 下各有 `S-01`、`S-02` 两套独立目录；verdicts S-01 PASS、S-02 PASS（`logs/sameuser-report.json`、`screens/sameuser-report-1440.png`、`-390.png`）。DOM 采样中窗口底栏在思考间隙显示真实状态“正在判断下一步”，动作明细以事件与各自窗内截图路径核对。
- **与 T-021 对照**：T-021 G 中同一用户承担 A-01/A-02 两个必测时实况只渲染 1 个主案例窗口，第二案例不可见；本次同用户两个必测各得独立窗口（同色同姓名 + 案例编号区分）且目标/动作/步数/截图/判定互不串。**结论 PASS。**

### 2.6 F-02 · 回放兼容（`/live/t019-replay-source4?replay=1`）

- 主服务（`--runs-dir .tapjury/t021r/runs`，默认 `--replay-dir samples/replay-demo`）下真实 Chrome 桌面 1440×900 与手机 390×844 打开 `/live/t019-replay-source4?replay=1`（`.tapjury/t021r/logs/replay-check.json`、`screens/replay-1440.png`、`replay-390.png`）：
  - 标题“回放 · 本地笔记 · TapJury”，chip `回放`，`回放` 徽标可见；`data-layout="3"`，窗口恰好 3 个 `data-case-id=[N-01,N-02,N-03]`，无 U4/E-01 窗口；窗头 `01 新手 N-01 / 02 高频用户 N-02 / 03 回访者 N-03`；顶部 `活跃 3 排队 0 已验证 0/3`；回放控制（播放/拖动/倍速）可见，停止控件隐藏；`查看报告` 可见；**0 console error、0 pageerror、0 ≥400**。桌面与手机一致。**结论 PASS。**

### 2.7 F-03 · `/api/runs` 幂等与 pending stop

- **脚本**：`.tapjury/t021r/scripts/f03_idempotent.py`（主服务 8790 `--runs-dir .tapjury/t021r/runs`，todo-app 8766 运行）；结果 `.tapjury/t021r/logs/f03-idempotent.json`。
- **分析**：`POST /api/analyze {"url":"http://127.0.0.1:8766/","user_count":1}` → **HTTP 200**，11.19 s，`analysis_id=an-e612e3df`、`plan_id=auto-6ff43329`；预览 4 must（A-01 添加新的待办事项、A-02 切换待办的完成状态、A-03 按状态筛选待办列表、A-04 搜索待办事项，均 U1）+1 explore（A-05 编辑已有待办的文字内容）。
- **幂等**：运行目录快照后连续两次 `POST /api/runs {"analysis_id":"an-e612e3df"}`：
  - 第 1 次：**HTTP 202** `{"run_id":"r-20261222T050725Z-a0d1","status":"queued","live_url":"/live/r-20261222T050725Z-a0d1","report_url":"/report/r-20261222T050725Z-a0d1"}`（0.005 s）。
  - 第 2 次：**HTTP 202** 返回**同一 `run_id`** `{"run_id":"r-20261222T050725Z-a0d1","status":"queued",…,"idempotent":true}`（0.002 s）。
  - `.tapjury/t021r/runs/` 新增目录仅 1 个：`r-20261222T050725Z-a0d1`。
- **pending stop**：第 2 次 POST 后立即 `POST /api/runs/r-20261222T050725Z-a0d1/stop {"case_id":null}` → **HTTP 200** `{"ok":true,"case_id":null,"queued_stop":true}`（命中 pending 分支；`.tapjury/t021r/analyses/an-e612e3df.run.json` 记录 analysis→run 映射）。
- **结束核对**（`.tapjury/t021r/runs/r-20261222T050725Z-a0d1/`）：`control.json={"action":"stop_all","case_id":null,"requested_at":"2026-12-22T05:07:25Z","source":"web"}`（服务端在 run 目录出现后写入）；`run.json.status="stopped"`、`stop_reason="control:stop_all"`、`started_at="2026-12-22T05:07:25Z"`、`finished_at="2026-12-22T05:07:25Z"`、`cases_run=[]`；`verdicts.json` A-01…A-04 全部 **NOT_RUN**（reason“停止时尚未开始”、`operator.finished_by="stopped"`、`issue=null`）；`report.json` 已生成：`counts={"must_total":4,"attempted":0,"conclusive":0,"pass":0,"fail":0,"blocked":0,"not_run":4}`、`issues=[]`、`needs_retest.not_run=[A-01..A-04]`；`live/events.jsonl` 14 条（`run_started 1 / case_started 4 / status 4 / verdict 4 / run_finished 1`），`requested_at` 后无任何 action，0 次 observation（停止在运行开始前生效）；按 counts 映射退出码 **2**（无 FAIL、有 NOT_RUN）。
- **与 T-021 对照**：T-021 同一 `analysis_id` 两次 POST 生成两个不同运行（`r-…-8280`、`r-…-6efa`），pending 运行 `POST /stop` 返回 404；本次幂等返回同一 run_id（`idempotent:true`）、只建 1 个目录，pending stop 返回 200 `queued_stop:true` 并在落盘后生效（`control.json` 写入、报告生成、无动作）。**结论 PASS。**

### 2.8 F-05 · 自启服务保持运行、实况结束态与报告（兼 S 回归）

- **准备**：先停主服务，确认 `http://127.0.0.1:8790/api/health` 不可达（HTTP 000）；notes-app `--mode good --port 8765`。脚本 `.tapjury/t021r/scripts/f05_keepalive.py` 启动 `TAPJURY_HEADLESS=1 uv run tapjury run --live --plan samples/notes-app/plans/plan.good.json --runs-dir .tapjury/t021r/runs --json` 并同时用真实 Chrome 打开实况页保持到 CLI 退出之后（`logs/f05.json`、`logs/f05-cli.log`）。
- **CLI**：`run_id`/`live_url`/`report_url` 在 **0.37 s** 输出（stderr，远早于结束）；run `r-20261222T050817Z-dd54`（`notes-local-A`，`completed`，05:08:18Z → 05:08:30Z）；**退出码 0**（13.7 s）；结束输出（stderr）：
  - `服务地址: http://127.0.0.1:8790/`
  - `本地服务保持运行以便查看实况/报告；如需停止请结束该 tapjury serve 进程`
  - stdout 最终 JSON：`counts={must_total:3, attempted:3, conclusive:3, pass:3, fail:0, blocked:0, not_run:0}`、`exit_code=0`、`live_url`/`report_url`。
- **CLI 退出后**：
  - `GET http://127.0.0.1:8790/api/health` → **200** `{"ok":true,"version":"0.1.0","runs_dir":"…/.tapjury/t021r/runs","allow_remote":false}`（服务仍存活）；`lsof` 显示 PID 94221 监听 8790，`ps` 命令行 `… -m tapjury serve --host 127.0.0.1 --port 8790 --runs-dir …/.tapjury/t021r/runs`。
  - 已打开的实况页（27 次采样）：运行中显示 3 窗、`活跃 3 已验证 0/3`（`screens/f05-live-running-1440.png`、`f05-live-390.png`）；CLI 退出后 1.5 s 再采样（t=15.2 s）：**chip 自动变为“已结束”**（无“连接重试中”卡死）、`已验证 3/3 已发现问题 0`、`查看报告` 可见（`/report/r-20261222T050817Z-dd54`）、窗口 `[N-01,N-02,N-03]`、焦点无残留（`screens/f05-live-end-1440.png`、`f05-live-end-390.png`）。
  - 点击 `查看报告` → 跳转 `http://127.0.0.1:8790/report/r-20261222T050817Z-dd54`：标题“本地笔记 A 报告 · TapJury”，首屏“3/3 项必测通过。本轮未发现确认缺陷。”、counts `PASS 3 FAIL 0 BLOCKED 0 NOT_RUN 0`、“本轮没有确认缺陷。”、无坏图、**0 console error**（`screens/f05-report-1440.png`、`f05-report-390.png`）。
  - 产物：`report.json` counts 3/3/3 pass 3、`issues=[]`、`ux_findings=[]`、`platform_support.web=tested_in_this_run`、`scope.explore=[E-01 selected=false]`；`live/events.jsonl` 71 条、`seq` 连续、**无 `thought`**、无 `data_loss` 误报；run_id 与 W-B（`r-20261222T050510Z-cba8`）不同。
  - 手动结束自启 serve：核对监听 8790 的 PID 94221 命令行含 `tapjury serve` 与 `.tapjury/t021r/runs` 后 `SIGTERM` → 立即确认 **8790 无监听**、`/api/health` 不可达（`port_8790_free_after_kill=true`、`health_after_kill=null`）。
- **与 T-021 对照**：T-021 S 运行后自启服务被 CLI 关闭，已开实况页停在“连接重试中”（需再次起服务才能看报告）；本次服务保持运行、页自动进入结束态、报告可直接打开，epilogue 文案齐全，手动结束方式明确且有效。**结论 PASS**（同时作为 S 回归 PASS）。

### 2.9 回归 W-B / R 与 W-A 引用

- **W-B（notes-app buggy，plan.buggy）**：见 §2.4 运行 `r-20261222T050510Z-cba8`，退出码 **1**、35.82 s；counts `3/3/3, pass 2, fail 1, blocked 0, not_run 0`；N-01 PASS、N-02 PASS、N-03 FAIL；`issues` **恰 1 项** `I-01`：P0 `data_loss`、标题“笔记编辑保存后未持久化，重开应用回退旧正文”、`affected_cases=["N-03"]`、`affected_users=["U3"]`、`observation_count=1`、`evidence=["E08","E09","E10","E11","E12"]`（E08 `initial_state`、E09/E10 `save_feedback`、E11/E12 `reopen_view`）；`ux_findings=[]`；`report.md` 含 `- [ ] I-01 · P0 · 数据丢失 …`；报告页两帧“北门 → 东门”；无其他 issue、0 错误、无坏图（`runs/r-20261222T050510Z-cba8/`、`logs/wb-*.json`、`screens/wb-report-1440.png`、`wb-report-390.png`）。**PASS。**
- **S**：即 F-05 运行 `r-20261222T050817Z-dd54`（good，3 用户）：退出码 0、3/3 PASS、`issues=[]`、无 `data_loss` 误报、live 无 `thought`、run_id 独立。**PASS。**
- **R（fixed 单项复测 N-03）**：停 buggy 启动 `--mode fixed --port 8765`；对 W-B 目录全文件 sha256 清单（**541 文件**）后执行：
  `TAPJURY_HEADLESS=1 uv run tapjury retest --run .tapjury/t021r/runs/r-20261222T050510Z-cba8 --case N-03 --target-version C --entry http://127.0.0.1:8765/ --runs-dir .tapjury/t021r/runs --run-id t021r-retest-c --json`
  → **退出码 0**，7.35 s（05:07:36Z → 05:07:43Z）；新运行 `t021r-retest-c`：`run.json.retest_of={"run_id":"r-20261222T050510Z-cba8","case_ids":["N-03"],"target_version_from":"B"}`；`plan.json` `plan_id=notes-local-B-retest`、`target.version="C"`、仅 1 个 must `N-03`（U3）；counts `must_total 1 / attempted 1 / conclusive 1 / pass 1`；`comparison[0]`：`original_result=FAIL`、`current_result=PASS`、`status="verified_resolved"`、`original_issue_ids=["I-01"]`、`evidence_before=["E08","E09","E10","E11","E12"]`（与新 W-B N-03 证据编号一致）、`evidence_after=["E01","E02","E03"]`、`note="本任务本次通过；本问题已验证解决。"`；新证据 E01 step0 `initial_state`、E02 step2 `save_feedback`、E03 step4 `reopen_view`；原 W-B 目录复测后 **541 文件 sha256 逐字节一致**（`logs/wb-sha-before-retest.txt` vs `wb-sha-after-retest.txt`）。报告页：`/report/t021r-retest-c` 首屏“1/1 项必测通过。本轮未发现确认缺陷。”、复测对比显示 FAIL→PASS/verified_resolved/原报告证据 E08–E12/本轮证据 E01–E03/未复测 N-01、N-02 保留原结果 PASS，0 错误无坏图；`/report/r-20261222T050510Z-cba8` 复测历史出现 `t021r-retest-c`（`logs/report-r-report.json`、`report-wb-report.json`、`screens/report-r-1440.png`、`report-r-390.png`、`report-wb-1440.png`、`report-wb-390.png`）。**PASS。**
- **W-A**：沿用 T-021 候选 `b8422f3` 记录（`analysis an-fad251af` → `r-20261222T042340Z-985f`，2/2 PASS、0 缺陷，自动规划质量观察 O-1）；本候选按任务书“可引用…若重跑一次则记录”**未重跑**，在此注明。

### 2.10 U-13 清理（仅样例过期状态文案）

- 修改文件（仅文案，不改应用行为、计划文件、测试断言）：
  - `samples/notes-app/README.md`：第 103 行说明改为“升级后的 Web 流程已合入：`tapjury serve`、`/api/analyze` 自动规划、`/live/<id>` 实况、`/report/<id>` 报告、`run/retest --live` 与三宿主 Skill 文档（T-017）；`--live` 自启的本地服务在运行结束后保持运行以便查看实况/报告（停止方式见 CLI 结束提示）…升级验收记录见 T-019/T-021/T-021R…三宿主真实会话内的 Skill 调用仍未实测/未验收（不夸大）”；第 115 行相关文档补齐 `T-021-upgrade-acceptance.md`、`T-021R-retest.md`。
  - `samples/notes-app/acceptance.md`：第 7 行同样更新为已合入事实与三份验收记录；第 169 行阻塞表行改为“升级 Web 流程不可用（如本地服务未启动/端口不可达、实况页资源或数据链路缺失）”，删除“`tapjury serve`/`--live` 尚未合入”过期表述；第 171 行补 `T-021`、`T-021R` 记录。
- 复核 `git grep -nE "尚未合入|占位|T-004.*T-006" -- samples/notes-app`：仅命中 `samples/notes-app/README.md:13` 与 `samples/notes-app/acceptance.md:150` 的“占位符”（placeholder 属性术语，属正常术语不是过期状态，按任务要求保留）；**除“占位符”外无过期状态命中**。
- 样例自检：`TAPJURY_HEADLESS=1 uv run pytest tests/samples -q` → **40 passed in 18.73 s**（真实 Chrome 无头，0 跳过）。**结论 PASS。**

## 3. 新发现的问题 / 观察项

- **F-01–F-05 修复项复测全部通过，未发现新确认缺陷或回归。** 无阻断项。
- 非阻断观察：
  1. **O-1（F-03 时序）**：pending stop 命中 `queued_stop:true` 且写入发生在运行开始前，因此 4 个必测全部记 NOT_RUN、`cases_run=[]`、`attempted=0`（`events` 仅 `run_started/case_started/status/verdict/run_finished`，0 次 observation/action）。符合契约（未开始记 NOT_RUN）；若需“运行中停止得到 BLOCKED”，应在运行已开始后调用 stop（已有 T-021 与本次 stop_all/stop_case 覆盖）。
  2. **O-2（合法 FAIL 保留）**：stop_case 运行中 N-03 操作者以 `blocked` 收尾，但轨迹停止前已直接观察到 fail_when（保存→重开旧内容），独立复核维持 FAIL 并生成 P0 `data_loss`；与“停止/受阻且证据不足才降级 BLOCKED”口径一致。
  3. **O-3（模型措辞）**：新 W-B 的 I-01 标题为“笔记编辑保存后未持久化，重开应用回退旧正文”（T-021 为“保存成功提示后修改未持久化，重开笔记读回旧地点”），category/priority/affected/observation_count/证据检查点一致，属模型措辞波动。
  4. **O-4（F-05 服务生命周期）**：自启 serve 保持运行属设计行为（契约/SKILL/hosts 已更新）；需手动结束对应 `tapjury serve` 进程（按监听端口与命令行确认 `--runs-dir .tapjury/t021r/runs` 后结束），本次验证结束端口即释放。
  5. **O-5（同用户多必测采样）**：实况窗口底栏在思考间隙按真实状态显示“正在判断下一步”，0.3 s DOM 采样主要捕获状态/完成文本；动作明细由 `live/events.jsonl` 按 `case_id` 分组与各自窗内截图路径（`evidence/S-01` vs `evidence/S-02`）核对，未串窗。
  6. **O-6（W-B 两帧步骤号）**：因本轮 N-03 操作者动作步数较多（第 12 步保存 / 第 15 步重开），报告两帧对应 E09（step 12）与 E11（step 15），差异仍为“北门 → 东门”。

## 4. 剩余未测项（继承 T-021 §6 并更新）

| 项 | 状态 | 说明 / 恢复条件 |
| --- | --- | --- |
| A06 桌面 App（Freefall）/ Android / iOS 真机与移除条件/恢复流程 | **BLOCKED / 未实测** | 无 Freefall.app、无授权真机/Appium/签名测试构建（T-021 已记录，本次未改变） |
| S01–S03 三宿主真实会话 Skill 调用（Codex / Claude Code / DeepSeek Harness） | **BLOCKED / 未实测** | 本机无对应宿主命令/真实会话；CLI live 流程由本次 F-05 真实运行（自启保持运行）与既有 S 流程覆盖，不冒充宿主验收 |
| 滚动动作实机（`scroll` 事件 / `scroll-ind`） | **未覆盖** | 本次运行仍无 scroll action（页面 1280×800 无需滚动） |
| `still_failing` / `unverified` 复测对比 | **未覆盖** | 本次 R 回归验证 `verified_resolved`；其余两态需额外真实运行 |
| 排除区域运行层轨迹（A04 exclude） | **未覆盖** | 仅 T-021 规划层验证；本次未做带 exclude 真实运行 |
| 浏览器缩放 200% 对齐 | **未单独量测** | T-021 已量测 1440/聚焦/390/横屏（≤0.015 px）；本次未重做 L03 量测 |
| W-A 自动规划在本候选重跑 | **引用 T-021** | 任务允许引用；沿用 `b8422f3` 的 W-A（2/2 PASS，自动规划质量 O-1） |
| `--allow-remote` 远程授权模式 | **未实测** | 保持默认关闭（`/api/health` `allow_remote:false`） |
| 跨机器/公网访问安全 | **设计边界** | 本机单用户、仅回环；无多租户/公网认证模型 |

## 5. 截图与产物索引（`.tapjury/t021r/`，gitignored）

### 5.1 截图（`screens/`，49 个 PNG）

| 文件 | 场景 | 视口 | 说明 |
| --- | --- | --- | --- |
| `f01-stopall-live-before-click.png` / `-after-click.png` / `-end.png` | F-01 stop_all | 1440×900 | 活跃 3 排队 2 点击前 / 点击后提示 / 结束态（3 BLOCKED + 2 NOT_RUN） |
| `report-f01-stopall-1440.png` / `-390.png` | F-01 stop_all 报告 | 1440 / 390 | 0 FAIL 0 issue、已停止、恢复/补测说明 |
| `f01-stopcase-live-before-click.png` / `-after-click.png` / `-end.png` | F-01 stop_case | 1440×900 | 选 N-02 停止前 / 提示 / N-01 PASS、N-02 BLOCKED、N-03 FAIL |
| `report-f01-stopcase-1440.png` / `-390.png` | F-01 stop_case 报告 | 1440 / 390 | 仅 N-03 的 P0 data_loss、N-02 在需要补测 |
| `wb-live-1440-t{00,01,14,28,42,56,70,84,98}.png`、`wb-live-390.png`、`wb-live-end-1440.png`、`wb-live-end-390.png` | W-B 实况（F-02/F-04） | 1440 / 390 | 恒 3 窗 N-01/N-02/N-03、左大右二、顶部指标、结束无残留焦点 |
| `wb-live-focus-1440.png`、`wb-live-cursor-1440.png` | F-04 焦点/光标 | 1440×900 | fill 后焦点框；真实光标/涟漪 |
| `wb-report-1440.png` / `wb-report-390.png` | W-B 报告 | 1440 / 390 | 3/3/3、I-01 P0、两帧“北门 → 东门” |
| `sameuser-live-1440-t{00,01,14,28}.png`、`sameuser-live-focus-1440.png`、`sameuser-live-cursor-1440.png`、`sameuser-live-390.png`、`sameuser-live-end-1440.png`、`sameuser-live-end-390.png` | F-02 同用户多必测 | 1440 / 390 | 2 窗 S-01/S-02 同色同姓名、各自目标/截图；结束 2/2 PASS |
| `sameuser-report-1440.png` / `sameuser-report-390.png` | 同用户多必测报告 | 1440 / 390 | 2/2 PASS、无缺陷 |
| `replay-1440.png` / `replay-390.png` | F-02 回放兼容 | 1440 / 390 | 回放徽标、3 窗 N-01..N-03、无 U4 |
| `f05-live-running-1440.png`、`f05-live-390.png`、`f05-live-end-1440.png`、`f05-live-end-390.png` | F-05 自启保持运行实况 | 1440 / 390 | CLI 退出后自动“已结束”+ 查看报告 |
| `f05-report-1440.png` / `f05-report-390.png` | F-05 报告 | 1440 / 390 | 经“查看报告”打开：3/3 PASS |
| `report-r-1440.png` / `report-r-390.png` | R 回归报告 | 1440 / 390 | 1/1 PASS、复测对比 verified_resolved、未复测保留 |
| `report-wb-1440.png` / `report-wb-390.png` | W-B 报告（复测历史） | 1440 / 390 | 复测历史出现 `t021r-retest-c` |

### 5.2 运行与产物

- `runs/`（主 runs-dir；`analyses/` 存分析计划、`an-e612e3df.run.json` 幂等映射）：
  - `r-20261222T050320Z-8732`（F-01 stop_all）、`r-20261222T050359Z-a181`（F-01 stop_case）、`r-20261222T050510Z-cba8`（W-B 回归 + F-02/F-04 实况）、`r-20261222T050612Z-77d4`（F-02 同用户多必测）、`r-20261222T050725Z-a0d1`（F-03 幂等 + pending stop）、`r-20261222T050817Z-dd54`（F-05 + S 回归）、`t021r-retest-c`（R 回归）。
- `runs-p03/t021r-p03`（F-01 P03）。
- `fixtures/`：`plan.sameuser.json`（新增）；`plan.l05-five.json`、`plan.p03.json`（复制自 `.tapjury/t021/fixtures/` 供本轮引用，原文件只读未改）。
- `scripts/`：`run_logged.py`、`hash_dir.py`、`analyze.py`、`start_run.py`、`report_shot.py`、`live_watch_r.py`、`l07_stop_r.py`、`f03_idempotent.py`、`f05_keepalive.py`、`replay_check_r.py`。
- `logs/`（50 个）：`f01-stopall-run.log`/`-meta.json`/`-run-id.txt`/`f01-stopall-l07.json`、`f01-stopcase-*`、`p03-run.log`/`p03-run-meta.json`、`wb-run.*`/`wb-live.json`/`wb-report.json`/`wb-sha-before-retest.txt`/`wb-sha-after-retest.txt`、`sameuser-run.*`/`sameuser-live.json`/`sameuser-report.json`、`f03-idempotent.json`、`f05.json`/`f05-cli.log`、`replay-check.json`、`retest-run.log`/`retest-run-meta.json`、`report-*.json`、`server-8790-main.log`、`notes-8765-*.log`、`todo-8766.log`。

## 6. 清理与自检

- **服务清理**：停止 notes-app（8765）、todo-app（8766）、主 `tapjury serve`（8790）与 F-05 自启 serve（PID 94221，核对命令行后 SIGTERM）；`lsof -nP -iTCP:8765 -iTCP:8766 -iTCP:8790 -iTCP:8792 -iTCP:8795 -sTCP:LISTEN` 无监听（ALL_PORTS_FREE）。
- **未污染既有证据**：`.tapjury/t021/**` 无任何文件在本轮修改或新增（`find .tapjury/t021 -type f -newermt "2026-12-22T05:00:00Z"` 计数 0）；`samples/replay-demo` 未改。
- **改动范围**：`git status --short` 仅 `docs/qa/T-021R-retest.md`（新增）、`samples/notes-app/README.md`、`samples/notes-app/acceptance.md` 三文件；`git diff --check` 干净；`git diff --stat 0b94114..HEAD` 仅上述 3 文件；`tapjury/**`、`web/**`、`tests/**`、其他 `samples/**`、根配置、`docs/product/**`、`docs/contracts*.md`、`docs/reviews/**`、`docs/qa/T-019-upgrade-acceptance.md`、`docs/qa/T-021-upgrade-acceptance.md` 均未修改。
- **样例测试**：`TAPJURY_HEADLESS=1 uv run pytest tests/samples -q` → `40 passed in 18.73s`。
- **如实记录**：未隐瞒或重跑挑选；W-A 明确为引用未重跑；所有服务与端口已清理；无新增阻断项。

---

**复测结论**：候选 `0b94114791679d2c26722c5e7cf259f0abc1a331` 上 F-01（stop_all / stop_case / P03 安全门）、F-02（窗口按必测案例、同用户多案例独立窗口、回放 3 窗）、F-03（analysis_id 幂等与 pending stop）、F-04（焦点框清理）、F-05（自启 serve 保持运行与结束态）全部 **PASS**；W-B/S/R 回归 **PASS**；U-13 **PASS**；未发现新确认缺陷或回归，建议可交付（附 §4 非阻断未测项）。
