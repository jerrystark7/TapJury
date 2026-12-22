# T-021S 最终候选最小回归确认（`62d6e6663b5ccabc357298bd9bd18708e7c2c528`）

## 1. 候选、环境与范围

| 项 | 实测值 |
| --- | --- |
| 最终候选 SHA | `62d6e6663b5ccabc357298bd9bd18708e7c2c528`（`git merge main` 从 `3a57574` 快进，`git rev-parse HEAD` 一致） |
| 日期 | 2026-12-22（UTC 05:17–05:19） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不 push） |
| 操作系统 / Python | macOS 27.2.1（Darwin 27.2.0）/ Python 3.12.15（`uv sync`） |
| Chrome 与模式 | 真实 Google Chrome 159.0.8154.113；`TAPJURY_HEADLESS=1` 无头（Playwright `channel="chrome"`） |
| Playwright / pytest | 1.66.1 / 9.2.0 |
| 真实模型 | `deepseek-flash[1m]`（仅记录模型名，不写令牌/端点） |
| 端口与运行目录 | notes-app 8765（good → buggy 切换）；TapJury 服务 8790；运行目录 `.tapjury/t021s/runs` |
| 产物 | `.tapjury/t021s/{runs,logs,screens,scripts}`（截图 23 张；gitignored，不提交） |
| 与 T-021R 候选差异 | T-021R 验收的候选为 `0b94114`；最终候选的**代码改动仅多 `5e4d0cf`**（T-015-fix5 R2-01：`tapjury/web/executor.py` 弹窗守卫改为在暂停态创建即关闭，消除 `target=_blank` 越界请求竞态 + `tapjury/web/README.md`）；其余差异为已合入的 T-021R 文档/U-13 文案（`docs/qa/T-021R-retest.md`、`samples/notes-app/{README,acceptance}.md`）与 T-020R2 复审文档 |
| 文档提交 SHA | 见 `git log -1 -- docs/qa/T-021S-final-confirm.md`（本地提交；文档不能包含自身提交哈希） |

**范围**：仅最小回归抽查——S（good，含 F-05 自启服务保持运行确认）与 W-B（buggy，固定计划 `--live`）各一次真实运行，外加 W-B 期间 `/live/<run_id>` 的 3 窗/无探索窗/无残留焦点快速核对；不做 T-021R 已完成的 F-01–F-05 全量复测。

## 2. 回归结果摘要

| 项 | 新 run_id | 结论 | 关键依据 |
| --- | --- | --- | --- |
| S（good，含 F-05 自启保持运行） | `r-20261222T051751Z-860a` | **PASS** | 8790 无服务时 `run --live` 自启 serve；`run_id/live_url/report_url` 在 0.59 s 输出；退出码 **0**（17.32 s）；counts 3/3/3 pass 3、`issues=[]`、`ux=[]`、无 `data_loss`、live 68 条无 `thought`；CLI 退出后 `/api/health` 200（serve PID 2337 存活）、实况页自动“已结束”并可点“查看报告”打开 3/3 报告页（0 console error、无坏图）；epilogue 文案齐全 |
| W-B（buggy，固定计划 `--live`） | `r-20261222T051825Z-1fdb` | **PASS** | 复用既有 serve（同 `runs_dir`，CLI 无 epilogue）；首屏 0.12 s 输出三个链接；退出码 **1**（35.78 s）；counts 3/3/3 pass 2 fail 1 blocked 0 not_run 0；N-01 PASS、N-02 PASS、N-03 FAIL；`issues` 恰 1 项 P0 `data_loss` I-01（N-03/U3/1 次观察，证据含 `initial_state`/`save_feedback`/`reopen_view`）；报告页两帧“北门 → 东门”、0 console error、无坏图 |
| W-B `/live` 快速核对（可选） | 同上 | **PASS** | 98 次采样恒 3 窗 `data-case-id=[N-01,N-02,N-03]`、无 U4/E-01、`data-layout="3"`；顶部 `活跃 3 排队 0 已验证 0/3` → `已验证 3/3 已发现问题 1`；结束态 3 窗 `focusVisible` 全 false |

## 3. S · good 3 用户 + F-05 自启服务保持运行

- **准备**：检查 8790 无服务（`http://127.0.0.1:8790/api/health` HTTP 000）；启动 `uv run python samples/notes-app/server.py --mode good --port 8765`（`notes-app listening on http://127.0.0.1:8765/`）。
- **实际命令**（由 `.tapjury/t021s/scripts/f05_keepalive.py` 启动并记录日志/计时，`logs/f05.json`、`logs/f05-cli.log`）：
  `TAPJURY_HEADLESS=1 uv run tapjury run --live --plan samples/notes-app/plans/plan.good.json --runs-dir .tapjury/t021s/runs --json`
  → `run_id=r-20261222T051751Z-860a`，`live_url=http://127.0.0.1:8790/live/r-20261222T051751Z-860a`，`report_url=http://127.0.0.1:8790/report/r-20261222T051751Z-860a`。
- **首屏输出与退出**：`run_id`/`live_url`/`report_url` 在 **0.59 s** 输出（stderr，因 `--json`；远早于结束）；逐人进度行随后出现；**退出码 0**，CLI 于 17.32 s 结束（`run.json`：`started 05:17:52Z → finished 05:18:07Z`）；结束输出（stderr）：
  - `服务地址: http://127.0.0.1:8790/`
  - `本地服务保持运行以便查看实况/报告；如需停止请结束该 tapjury serve 进程`
- **运行结果**（`.tapjury/t021s/runs/r-20261222T051751Z-860a/`）：`plan_id=notes-local-A`、`status=completed`、`cases_planned/cases_run=[N-01,N-02,N-03]`；`counts={"must_total":3,"attempted":3,"conclusive":3,"pass":3,"fail":0,"blocked":0,"not_run":0}`；`issues=[]`、`ux_findings=[]`、无 `data_loss` 误报；`scope.explore=[E-01 selected=false]`；`platform_support.web=tested_in_this_run`；`live/events.jsonl` 68 条、`seq` 连续、**无 `thought`**；run_id 为独立新编号（与 W-B 不同）。
- **CLI 退出后服务存活与实况/报告**：
  - `GET http://127.0.0.1:8790/api/health` → **200** `{"ok":true,"version":"0.1.0","runs_dir":"…/.tapjury/t021s/runs","allow_remote":false}`；`lsof` 显示 PID 2337 监听 8790，`ps` 命令行 `… -m tapjury serve --host 127.0.0.1 --port 8790 --runs-dir …/.tapjury/t021s/runs`。
  - 运行期间真实 Chrome 打开的实况页（30 次采样）：3 窗 `N-01/N-02/N-03` 活跃；CLI 退出后采样（t=18.83 s）：**chip=“已结束”**（无“连接重试中”）、`活跃 0 排队 0 已验证 3/3 已发现问题 0 阻塞 0`、`查看报告` 可见（href `/report/r-20261222T051751Z-860a`）、0 console error / 0 pageerror / 0 ≥400。
  - 点击“查看报告” → 跳转 `/report/r-20261222T051751Z-860a`：标题“本地笔记 A 报告 · TapJury”，首屏“3/3 项必测通过。本轮未发现确认缺陷。”、counts `PASS 3 FAIL 0 BLOCKED 0 NOT_RUN 0`、“本轮没有确认缺陷。”、无坏图、0 console error。
  - 截图：`screens/f05-live-running-1440.png`、`f05-live-390.png`（运行中）、`f05-live-end-1440.png`、`f05-live-end-390.png`（CLI 退出后结束态 + 查看报告）、`f05-report-1440.png`、`f05-report-390.png`（报告页）。
- **serve 处置**：按任务允许“先不结束留给 W-B 复用”——保留 PID 2337 继续运行；随后 W-B 使用同一 `--runs-dir .tapjury/t021s/runs` 自动复用该 serve（W-B CLI 日志无 epilogue，未另起服务）；W-B 结束后按端口核对命令行（含 `tapjury serve` 与 `.tapjury/t021s/runs`）后 `SIGTERM` 结束 PID 2337，8790 无监听。
- **结论**：S **PASS**（退出码 0、3/3 PASS、issues=[]、无 data_loss、无 thought、自启 serve 保持运行与结束态/报告链路正常）。

## 4. W-B · buggy 固定计划 `--live`

- **准备**：停 good server，启动 `uv run python samples/notes-app/server.py --mode buggy --port 8765`（`notes-app listening on http://127.0.0.1:8765/`）；8790 上已有 F-05 自启 serve（runs_dir=.tapjury/t021s/runs）会被复用。
- **实际命令**（后台 `logs/wb-run.log`、`logs/wb-run-meta.json`）：
  `TAPJURY_HEADLESS=1 uv run tapjury run --live --plan samples/notes-app/plans/plan.buggy.json --runs-dir .tapjury/t021s/runs --json`
  → `run_id=r-20261222T051825Z-1fdb`，`live_url=http://127.0.0.1:8790/live/r-20261222T051825Z-1fdb`，`report_url=http://127.0.0.1:8790/report/r-20261222T051825Z-1fdb`。
- **首屏输出与退出**：`run_id`/`live_url`/`report_url` 在 **0.12 s** 输出；逐人进度行随后出现；**退出码 1**，CLI 于 35.78 s 结束（`started 05:18:25Z → finished 05:19:01Z`）；因复用既有外部 serve，无“服务地址/保持运行”epilogue（仅自启服务时打印）。
- **运行结果**（`.tapjury/t021s/runs/r-20261222T051825Z-1fdb/`）
  - `run.json`：`plan_id=notes-local-B`、`status=completed`、`cases_planned/cases_run=[N-01,N-02,N-03]`、`product={本地笔记,B,web,http://127.0.0.1:8765/,local}`。
  - `verdicts.json`：**N-01 PASS**、**N-02 PASS**、**N-03 FAIL**（`issue`: `data_loss`/`P0`，title“笔记保存反馈不持久，重开后正文回退为旧内容”；`operator.finished_by="blocked"`，但轨迹在结束前已直接观察到 fail_when，判定维持 FAIL）。
  - `report.json`：`counts={"must_total":3,"attempted":3,"conclusive":3,"pass":2,"fail":1,"blocked":0,"not_run":0}`；`issues` **恰 1 项** `I-01`：`priority=P0`、`category=data_loss`、`title="笔记保存反馈不持久，重开后正文回退为旧内容"`、`affected_cases=["N-03"]`、`affected_users=["U3"]`、`observation_count=1`、`evidence=["E08","E09","E11","E12"]`（E08 `initial_state` step0、E09 `save_feedback` step12、E11 `reopen_view` step14、E12 `reopen_view` step16；E10 为 step12 的 `ux_finding`）、`status="open"`、`handled=false`；`ux_findings=[U-01 保存反馈与持久化结果不一致]`；`scope.explore=[E-01 selected=false]`；`platform_support.web=tested_in_this_run`；`needs_retest={blocked:[],not_run:[]}`。
  - 证据检查点齐全：N-03 含 `initial_state`（E08）、`save_feedback`（E09）、`reopen_view`（E11、E12）——保存显示“已保存”后真实关闭→重开读回旧正文“周六在东门集合”。
  - `report.md`：`- [ ] I-01 · P0 · 数据丢失 · 笔记保存反馈不持久，重开后正文回退为旧内容` 与 `关联问题：I-01`，与 `report.json` 及报告页一致。
  - `live/events.jsonl`：96 条，`run_id` 全部一致、`seq` 连续；类型 `run_started 1 / case_started 3 / status 31 / observation 30 / action 27 / verdict 3 / run_finished 1`；**无 `thought`**。
- **报告页**（`/report/r-20261222T051825Z-1fdb`，`logs/report-wb-report.json`、`screens/report-wb-1440.png`、`report-wb-390.png`、`wb-report-1440.png`、`wb-report-390.png`）
  - 首屏“先修 1 项 · 笔记保存反馈不持久，重开后正文回退为旧内容”；counts `PASS 2 FAIL 1 BLOCKED 0 NOT_RUN 0`。
  - 优化清单 `I-01 · 笔记保存反馈不持久，重开后正文回退为旧内容`、P0 数据丢失、待复测、1 名用户 / 1 个任务 / 1 次观察、查看证据 / 复测这一项。
  - 关键帧对照：“第 12 步 +17 s 保存（E09）→ 第 14 步 +19 s 重开（E11）… **变化 北门 → 东门**”；证据图加载正常；**0 console error、0 pageerror、0 ≥400、无坏图**。
  - 结论：W-B **PASS**。
- **可选 `/live` 快速核对（已做）**：真实 Chrome 运行期间 98 次采样（0.3 s 间隔；`logs/wb-live.json`、`screens/wb-live-*.png`）
  - 窗口恒为 **3 个**、`data-case-id` 恒 `[N-01,N-02,N-03]`、`data-layout="3"`（左大 N-01 + 右侧上下 N-02/N-03）；全程无 `E-01`/U4 探索窗；窗头 `01 新手 N-01`（创建、保存、再次阅读中文笔记）、`02 高频用户 N-02`（快速连续编辑并切换笔记）、`03 回访者 N-03`（修改后关闭并重开应用），颜色 `u-c1/u-c2/u-c3`。
  - 顶部指标只按必测计算：首个采样 `活跃 3 排队 0 已验证 0/3`；结束 `活跃 0 排队 0 已验证 3/3 已发现问题 1 阻塞 0`；结束 chip `已结束`，`查看报告` href `/report/r-20261222T051825Z-1fdb`。
  - 焦点框：填充后出现（5.26 s 首次，样式 `35.5469%/25.5%/53.9062%/40.8906%` 与 `element_box` 换算一致），随后非 fill/新观察清除（8.06 s）；**结束态 3 窗 `focusVisible` 全 false**，无残留。
  - 0 console error / 0 pageerror / 0 ≥400。截图：`wb-live-1440-t{00,01,14,28,42,56,70,84}.png`、`wb-live-focus-1440.png`、`wb-live-cursor-1440.png`、`wb-live-390.png`、`wb-live-end-1440.png`、`wb-live-end-390.png`。

## 5. 新发现问题 / 观察项

- **未发现新确认缺陷或回归。**
- 非阻断观察：
  1. **O-1**：W-B 的 I-01 标题为“笔记保存反馈不持久，重开后正文回退为旧内容”（T-021/T-021R 运行标题措辞略有差异），`category/priority/affected_cases/affected_users/observation_count` 与证据检查点一致，属模型措辞波动。
  2. **O-2**：W-B 的 N-03 操作者以 `blocked` 收尾，但轨迹在结束前已直接观察到保存后重开回退旧内容，判定器按复核规则维持合法 FAIL 并生成唯一 P0 `data_loss`。
  3. **O-3**：W-B 复用 F-05 留下的自启 serve（同 `--runs-dir`），因此 W-B CLI 不打印 epilogue（epilogue 仅自启服务时输出，符合契约）；W-B 结束后手动结束该 serve PID 2337，8790 端口释放。
  4. **O-4**：S 运行截图沿用脚本前缀 `f05-*`（代表 S/F-05 自启保持运行场景）；截图内容为 S（good 3 用户）实况与报告。

## 6. 继承的非阻断未测项（与 T-021/T-021R 一致）

| 项 | 状态 | 说明 / 恢复条件 |
| --- | --- | --- |
| A06 桌面 App（Freefall）/ Android / iOS 真机与移除条件/恢复流程 | **BLOCKED / 未实测** | 无 Freefall.app、无授权真机/Appium/签名测试构建 |
| S01–S03 三宿主真实会话 Skill 调用（Codex / Claude Code / DeepSeek Harness） | **BLOCKED / 未实测** | 本机无对应宿主命令/真实会话，不冒充宿主验收；CLI live 流程由本次 S 真实运行覆盖 |
| 滚动动作实机事件（`scroll` / `scroll-ind`） | **未覆盖** | 本次运行仍无 scroll action（页面 1280×800 无需滚动） |
| `still_failing` / `unverified` 复测对比 | **未覆盖** | 仅 `verified_resolved` 路径在 T-021/T-021R 已验证 |
| 200% 浏览器缩放对齐 | **未单独量测** | T-021 已量测 1440/聚焦/390/横屏，误差 ≤0.015 px；本次未重做 |
| `--allow-remote` 远程授权模式 | **未实测** | 默认关闭（`/api/health` `allow_remote:false`） |

## 7. 截图与产物索引（`.tapjury/t021s/`，gitignored）

- **截图（`screens/`，23 个 PNG）**：
  - S（good，F-05 自启保持运行）：`f05-live-running-1440.png`、`f05-live-390.png`、`f05-live-end-1440.png`、`f05-live-end-390.png`、`f05-report-1440.png`、`f05-report-390.png`。
  - W-B 实况：`wb-live-1440-t{00,01,14,28,42,56,70,84}.png`、`wb-live-focus-1440.png`、`wb-live-cursor-1440.png`、`wb-live-390.png`、`wb-live-end-1440.png`、`wb-live-end-390.png`。
  - W-B 报告：`report-wb-1440.png`、`report-wb-390.png`、`wb-report-1440.png`、`wb-report-390.png`。
- **运行**：`runs/r-20261222T051751Z-860a`（S）、`runs/r-20261222T051825Z-1fdb`（W-B）；`analyses/` 含两份计划与分析映射。
- **日志（`logs/`）**：`f05.json`、`f05-cli.log`、`wb-run.log`、`wb-run-meta.json`、`wb-run-id.txt`、`wb-live.json`、`wb-report.json`、`report-wb-report.json`、`notes-8765-good.log`、`notes-8765-buggy.log`。
- **脚本（`scripts/`）**：`f05_keepalive.py`（复用并改为保留 serve 供 W-B 复用）、`live_watch_r.py`、`report_shot.py`、`hash_dir.py`（均指向 `.tapjury/t021s` 路径）。

## 8. 清理与自检

- **服务清理**：停止 notes-app（8765）；按端口核对命令行（含 `tapjury serve` 与 `.tapjury/t021s/runs`）后结束自启 serve（PID 2337）；确认 `lsof -nP -iTCP:8765 -iTCP:8790 -iTCP:8766 -iTCP:8792 -iTCP:8795 -sTCP:LISTEN` 无监听（ALL_PORTS_FREE）。
- **未污染既有证据**：`.tapjury/t021` 与 `.tapjury/t021r` 无任何文件在本轮新增/修改（`find .tapjury/t021 .tapjury/t021r -type f -newermt "2026-12-22T05:15:00Z"` 计数 0）。
- **改动范围**：仅新增 `docs/qa/T-021S-final-confirm.md`；未修改任何 `tapjury/**`、`web/**`、`samples/**`、`tests/**`、根配置、`docs/product/**`、`docs/contracts*.md`、`docs/reviews/**`、既有 `docs/qa/*` 记录；`git status --short` 仅该文件；`git diff --check` 干净；`git diff --stat 62d6e66..HEAD` 仅该文件。
- **如实记录**：两个真实运行均单次执行、未重跑挑结果；W-B 的 `/live` 核对为可选项且已完成；无新增阻断项。

---

**最终结论**：最终候选 `62d6e66` 最小回归通过（W-B `r-20261222T051825Z-1fdb`：退出码 1、3/3/3 pass 2 fail 1、N-01/N-02 PASS、N-03 FAIL、唯一 P0 `data_loss` I-01 与两帧“北门 → 东门”；S `r-20261222T051751Z-860a`：退出码 0、3/3 PASS、issues=[]、无 data_loss、自启 serve 保持运行且结束态/报告可打开；两者均与验收真值一致，证据见 `.tapjury/t021s/runs/`、`logs/`、`screens/`）；结合 T-021R 在 `0b94114` 的全量复测（F-01–F-05 全部 PASS、W/S/R 回归 PASS）与最终候选仅新增 R2-01 弹窗守卫/README 改动，**建议最终候选可交付（附 §6 非阻断未测项）**。
