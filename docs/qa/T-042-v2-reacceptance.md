# T-042 v2 新候选独立复验记录（候选 `2cad14b6c2c0ec81fc10f1cc2f8e1f5c51655fb0`）

## 0. 文档性质与边界

- 本文件是对 v2 新候选 SHA 的独立黑盒复验记录：使用真实 Google Chrome 159.0.8154.113 无头模式（`TAPJURY_HEADLESS=1`）与真实 DeepSeek 模型 `deepseek-chat`（凭据仅由进程从环境注入，**未打印、未写入任何文件/截图/日志**；站点页面输入仅经密码框进入内存，密钥卫生布尔比对全部为 false），按任务书逐项复验 T-031 缺陷修复与新候选实测。
- 所有真实运行按单次执行，如实记录退出码、计数、判定、证据与异常；发现缺陷只记录与回报，**未修改任何生产代码、样例、测试、既有 `docs/qa/*` 或其他角色文档**。
- 唯一入库改动：本文件 `docs/qa/T-042-v2-reacceptance.md`。全部脚本、夹具、运行产物、日志、截图、录屏、视觉材料位于 `.tapjury/t042/**`（gitignored，不提交）。
- 文档不含任何令牌/密钥值、个人邮箱或本机主目录绝对路径；路径统一写作相对路径或 `.tapjury/...`。完整绝对路径清单与逐图观察见 gitignored `.tapjury/t042/visual/README.md`（随本次工作回报一并提交给协调者）。
- 本机无 Jev/TypeSafe 授权凭据、无 `codex`/`claude`/`dsh` 宿主可执行文件/真实会话；相关项如实标 BLOCKED/未实测，不用替身或 CLI 冒充。三宿主真实会话、真机（桌面 App / Android / iOS）均未实测。

## 1. 候选、环境与运行约定

| 项 | 实测值 |
| --- | --- |
| 候选 SHA | `2cad14b6c2c0ec81fc10f1cc2f8e1f5c51655fb0`（`git rev-parse HEAD` 与 `main` 一致；`git status` 干净；`git merge --ff-only main` 输出 `Already up to date.`） |
| 验收日期 | 2026-12-22（本地 17:12–17:35 UTC+8） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不 push） |
| 操作系统 | macOS 27.2.1（Darwin 27.2.0） |
| 运行时 | Python 3.12.15（`uv 0.13.5`）；Playwright（Python）1.66.1；pytest 9.2.0 |
| Chrome 与模式 | 真实 Google Chrome 159.0.8154.113；Playwright `channel="chrome"`、`headless=True`；`TAPJURY_HEADLESS=1` |
| 真实模型 | DeepSeek 模型 `deepseek-chat`（凭据由环境注入，未记录值；连接测试 631 ms `connected`） |
| 端口（仅回环，结束均已停止） | notes-app 8765（buggy↔good 切换）；本地主服务 8790；`--public` 探针 8799；临时 replay-demo 夹具公网服务 62307（`--port 0`）；`tapjury serve --public --port 0` 自测 62319；全部结束无监听 |
| 运行目录 | `.tapjury/t042/runs`（T-042-WB、stop、rejudge）、`.tapjury/t042/analyses`、`.tapjury/t042/sessions`、`.tapjury/t042/secrets`（空）、`.tapjury/t042/tmp`（公网探针临时副本） |
| 脚本/夹具/日志/截图/录屏 | `.tapjury/t042/{scripts,fixtures,logs,screens,recordings,visual}`；截图 100+ 张、录屏 1 段；视觉精选 42 文件在 `.tapjury/t042/visual/` |
| 文档提交 SHA | 见 `git log -1 -- docs/qa/T-042-v2-reacceptance.md`（文档不能包含自身提交哈希） |

**录屏方法说明**：本机无 `ffmpeg`。使用 Playwright `record_video_dir` / `record_video_size=1440×900` 在真实 Chrome 无头模式原速连续录制 WebM（未剪辑、未加速、未转码）；时长/分辨率由脚本解析 WebM EBML（Segment/Info/TimecodeScale+Duration、Tracks/Video/PixelWidth/Height）得出，并以脚本墙钟与运行起止时间交叉记录。

## 2. 逐项结论表

### 2.1 T-031 缺陷与修复复验（F-01…F-08）

| 项 | 结论 | 一句话依据 / 证据 |
| --- | --- | --- |
| **1. F-01（Blocker，T-040 / 76ed00f）** 不可观察检查点重判 | **PASS** | `.tapjury/t042/fixtures/plan.rejudge.json`（同 T-031 形状：R-01 `evidence_required=[real_probe, impossible_probe]`，impossible 为“页面显示一个不存在的量子结算按钮”）对本地 notes-app `--mode good` 真实运行：`TAPJURY_HEADLESS=1 uv run tapjury run --plan .tapjury/t042/fixtures/plan.rejudge.json --runs-dir .tapjury/t042/runs --run-id t042-rejudge --json` → **退出码 2**、10.58s；R-01 **BLOCKED**，`missing=["impossible_probe：页面显示一个不存在的量子结算按钮——该元素在轨迹中不存在，无法观察或引用正面证据。"]`，`issue=null`，counts `must_total 1 / attempted 1 / conclusive 0 / pass 0 / fail 0 / blocked 1 / not_run 0`，`issues=[]`、`ux_findings=[]`；evidence 仅引用 real_probe step 4/5；无虚假缺陷。`.tapjury/t042/logs/rejudge.json`、`.tapjury/t042/runs/t042-rejudge/{verdicts.json,report.json,report.md}` |
| **2. F-02/B6（T-034+T-037+T-041+server c1256b4）** 模型模式 | **PASS** | T-042-WB（`r-20261222T091907Z-cefb`）：`run.json.model_mode=="deepseek"`；`report.json.runtime={"executor":"local-chrome","model_mode":"deepseek"}`；`report.md` “实际模式与执行位置：本地隔离 Chrome · DeepSeek”；报告页 `#report-runtime` “本地隔离 Chrome · DeepSeek”（`data-runtime=chrome-deepseek`）；实况页 `#runtime-label` “实际模式：本地隔离 Chrome · DeepSeek”（`data-runtime=local-chrome-deepseek`，连上实时流后的 240/240 采样一致）；旧运行 `samples/replay-demo`（`t019-replay-source4`）报告页“本地隔离 Chrome · 模型模式未记录”、实况页“实际模式：本地隔离 Chrome · 模型模式未记录”（`local-chrome-unrecorded`，回放推进到真实帧加载后仍为未记录，不从计划推断）；计划预览 `#plan-mode` 仍为“执行位置：本地隔离 Chrome · 拟使用模型：DeepSeek”。`.tapjury/t042/logs/{wb-live.json,wb-analysis.json,report-live-check.json,site-f05-preview.json}`、`.tapjury/t042/screens/{report-wb-1440.png,old-report-runtime-1440.png,old-live-frames-1440.png,plan-preview-mode-1440.png}` |
| **3. F-03（T-037）** 报告关键帧 | **PASS** | T-042-WB 报告关键帧 N-03：时间线 **“第 7 步 +22s 保存 → 第 8 步 +26s 关闭 → 第 9 步 +27s 重开”**（含真实 close_app 步）；“变化 **北门 → 东门**”（`data-diff="北门 → 东门"`，非“→ 已保存”）；两张截图 `evidence/N-03/step-0007.png`（E09）与 `step-0009.png`（E10）加载正常（`complete=true, naturalWidth=1280`）；全文无“旧运行缺少完整关闭步骤事件”误报；0 console/page error。`.tapjury/t042/logs/report-live-check.json`、`.tapjury/t042/screens/report-wb-keyframe-block-1440.png` |
| **4. F-04（server/shared e26bfcc）** 公网目标校验 | **PASS** | `--public` 探针（8799，HTTPS 头/合法会话/用户模型）对 `http://100.64.0.1/`、`http://100.100.100.200/`、`http://[::ffff:100.64.0.1]/` 均在 ≤0.001s 返回 **400 `target_not_allowed`**；原 14 个拒绝项全部仍拒绝（11 个 `target_not_allowed` + `file://`/`ftp://`/`javascript:` 3 个 `invalid_url`）；直接调用 `_is_public_ip`：15 个拒绝样本（含 CGNAT、mapped、私网/回环/元数据/保留/非法）全 False，6 个公网样本（含 `[::ffff:8.8.8.8]`）全 True。`.tapjury/t042/logs/public-probe.json` |
| **5. F-05/F-06（T-038 / 785265c）** 上下文与移动端 Escape | **PASS** | F-05：真实官网缺模型点“开始测试”后，1440 面板顶部上下文“**返回网页测试 · 已保留网址、目标和 5 人设置**”（390 为“…3 人设置”），网址/人数保留、无 analyze 请求；`model-settings-gate-context-{1440,390}.png`。F-06：`tests/cli/test_model_settings_browser.py` 整文件连续 3 次 **15 passed**（8.59s / 7.38s / 7.60s）；相关 3 个用例（`test_mobile_390_fullscreen_focus_trap_and_long_model_wrap`、`test_context_string_from_site_gate_is_preserved_including_readonly`、`test_escape_and_focus_trap_hold_when_focus_falls_to_body`）连续 3 次 **3 passed**（2.06s / 1.99s / 2.42s）；真实站 390 启用“本次会话使用”后焦点留在面板内（替换按钮），按 Escape 面板关闭且焦点回到触发按钮 `start-button`，密钥卫生 0 命中。`.tapjury/t042/logs/{site-f05-preview.json,pytest-ms-browser-run{1,2,3}.log,pytest-ms-targeted-run{1,2,3}.log}` |
| **6. F-07（server e26bfcc）** 公网壳/retests 归属 | **PASS** | `--public` 下 B 访问 A 的 `/api/runs/<A>/retests`、`/live/<A>`、`/report/<A>` 均 **404**，A 三者均 **200**（retests 返回 `{"retests":[]}`）；B 访问 A 的详情/report/runs 文件/events/POST stop/handle/retest 全 404；未知安全 id `r-20990101T000000Z-0000` 的 `/live/<id>`、`/report/<id>`、`/api/runs/<id>`、`/api/runs/<id>/retests` 对 A/B 均 404；回放 `t019-replay-source4` 对 A/B 详情/报告/SSE/壳/文件均 200（retest→400 `replay_not_retestable`、stop→404 `run_not_found`）；临时 `run_id=replay-demo` 夹具服务下 `/live/replay-demo`、`/report/replay-demo` 对 A/B 均 200；本地模式壳路由 `/live/*`、`/report/*`（已有/回放/未知安全 id）均 200；owner 夹具目录哈希前后一致（14 文件）。`.tapjury/t042/logs/public-probe.json` |
| **7. F-08（T-035 / f600194）** `tapjury serve --public` | **PASS** | `uv run tapjury serve --public --port 0 --runs-dir .tapjury/t042/tmp/public-cli-runs` 0.1s 启动，stdout `tapjury server listening on http://127.0.0.1:62319/`，`/api/health` → 200 `{"ok":true,"version":"0.1.0","runs_dir":null,"allow_remote":false,"public":true}`；stderr 空、无 `unrecognized arguments`；SIGINT 退出码 0，端口确认关闭。`.tapjury/t042/logs/public-probe.json` |
| **8. B1/B4 实况（T-036 59f8624 + T-041 368ff61）** 实测 | **PASS** | 见 §2.2：≥15s 原速录屏（46.00s / 1440×900）、`#snapshot-badge` 常驻、15 个带 moves 动作全部保持操作前帧→命中单次涟漪→切新帧、无白屏、窗头短名·角色/指针短名、无“受阻”、停止运行判定前“操作已停，正在核验”、最终徽标与计数一致、实况运行时 DeepSeek。`.tapjury/t042/logs/{wb-live.json,wb-dom.json,wb-analysis.json,stop-live.json}`、`.tapjury/t042/recordings/wb-live-1440.webm` |
| **9. B4 报告短名（T-039 a52eb13）** | **PASS** | T-042-WB 报告页可见 chip `U1 · 小禾 · 新手`、`U2 · 阿迅 · 高频用户`、`U3 · 小岚 · 回访者`（`.user-chip-id/.user-chip-short/.user-chip-role` 分离）；`report.md` 为 `小禾（新手，U1）`/`阿迅（高频用户，U2）`/`小岚（回访者，U3）`；`report.json.cases` 含 `user_short_name`/`user_role` 且保留 `user_name`。旧样本 `samples/replay-demo`（无新字段）报告页仍显示 小禾/阿迅/小岚 + 角色；对其旧 `report.json` 调 `render_markdown` 也输出 `小禾（新手，U1）` 等与“模型模式未记录”。`.tapjury/t042/logs/report-live-check.json`、`.tapjury/t042/screens/{report-wb-1440.png,old-report-full-1440.png}` |
| **10. 全量 pytest** | **PASS** | `TAPJURY_HEADLESS=1 uv run pytest -q` → **819 passed, 5 skipped in 187.07s (0:03:07)**，退出码 0，无失败/无抖动；`.tapjury/t042/logs/pytest-full.log` |
| **11. 回归抽检** | **PASS** | 真实 Chrome 重拍 1440×900 / 1280×800 / 390×844 首屏与滚动证据/390 保存态：约 4.6s 首屏为 `data-demo-state=sample` 单一标签“样例回放 · 本地笔记 · 3 个独立浏览器”+“步骤快照”，每名可见指针 ≤1，三窗布局与 390 主窗+缩略条正常、无横向溢出；样例回放/报告/复测及证据原图链接全部指向 `t019-replay-source4`；证据段 `state=done, playCount=1`，两帧 1280×800 原图加载，标注均在裁切框内，390 保存证据完整先于重开图；`samples/replay-demo` 40 文件 sha256 与验收前一致；`shasum -a 256 -c docs/v2/brand-baseline.sha256` 4/4 OK；`--public` 会话隔离（A/B cookie 不同且 `HttpOnly; SameSite=Lax; Secure`）、HTTPS 门（无 `X-Forwarded-Proto: https` 的 models/analyze/runs/retest 均 403 `https_required`；带 https 缺 Key→200 `missing_config`）与 Host/Origin/Sec-Fetch-Site/Content-Type 守卫（403/415）仍工作。`.tapjury/t042/logs/{site-regression.json,fixtures.json,public-probe.json}` |

### 2.2 T-042-WB 真实三用户运行与实况时序（B1/B4）

| 项 | 实测值 |
| --- | --- |
| 运行命令 / 运行 | `TAPJURY_HEADLESS=1 uv run tapjury run --live --plan samples/notes-app/plans/plan.buggy.json --runs-dir .tapjury/t042/runs --json`（notes-app `--mode buggy` 8765，主服务 8790）；run_id `r-20261222T091907Z-cefb`，退出码 **1**，45.40s（首链接 0.08s），status=completed |
| 结果概况 | counts `must_total 3 / attempted 3 / conclusive 3 / pass 2 / fail 1 / blocked 0 / not_run 0`；N-01 PASS、N-02 PASS、N-03 FAIL（P0 `data_loss` I-01“成功保存后重新打开笔记，正文回退为旧内容”，affected N-03/U3）；events 80 条 `seq` 1–80 连续、`ts_ms` 无缺失、`thought` 0；action 类型 click 9 / fill 6 / close_app 2 / open_app 2 / done 2 / blocked 1；证据 E01–E10 |
| 录屏 | `.tapjury/t042/recordings/wb-live-1440.webm`（同 `.tapjury/t042/visual/wb-live/wb-live-1440.webm`）：4,841,204 bytes，WebM 容器 **46.00s**，**1440×900**，11 个 Cluster；录制墙钟 45.97s、LIVE 页打开 45.52s、运行 45.40s；真实 Chrome 无头原速连续录制，从运行开始（0.08s）到结束并完成聚焦/缩放/总览/轨迹交互，未剪辑未加速未转码；同步抽样截图 18 张（`wb-live-t*.png`）+ 事件瞬间截图（`wb-inflight-*`、`wb-ripple-*`、`wb-closed-*`、`wb-verdict-pending-*`） |
| `#snapshot-badge` 常驻 | DOM 采样 241 帧：连上实时流后 240/240 帧 `snapshotVisible=true`、文本恒为“步骤快照”（仅首个 `连接中…` 首屏 t=325ms 隐藏，符合未连接状态设计）；结束时仍可见（`wb-live-end-1440.png`） |
| 帧/涟漪/白屏时序（B1） | 逐动作分析 15 个带 `moves` 的动作（9 click + 6 fill，单个动作在途 4–21 个采样帧）：`data-frame-step` 在全部在途采样保持操作前步（`pre_step_held_all=true`），`win-step` 同步为“第 N-1 步”，脚注显示“正在点击/输入「…」”，在途图像 `src` 非空、`complete=true`、`naturalWidth=1280`、可见（`inflight_src_ok_all=true`）；9 个 click 各仅 1 次涟漪（`click_ripples_one_each=true`，无重复/无提前），切新帧时间均在涟漪之后 **+2.4～+19.7ms**（`[4.6, 2.9, 3.7, 3.1, 19.7, 2.4, 2.7, 11.1, 2.9]` ms），无提前新帧采样、无提前涟漪；6 个 fill 无涟漪（`fills_ripple_zero=true`），在途焦点框隐藏、到达后首个采样帧焦点框可见；全过程 0 白屏违规（`violation_count=0`，`img` 空 src 事件 0，开放态始终 `fitHidden=false`、图像可见且已加载）；close_app/open_app 实测 N-03 第 3、8 步显示“应用已关闭 / 等待重新打开”占位（`t=7438.8ms/21484.9ms`），第 4、9 步打开时首采样即 `complete=true, naturalWidth=1280, imgVisible=true`（预加载后切换，无空白过渡） |
| 窗头身份与指针（B4） | 三窗 `01 小禾 · 新手`（N-01）、`02 阿迅 · 高频用户`（N-02）、`03 小岚 · 回访者`（N-03）；指针标签仅短名 `小禾`/`阿迅`/`小岚`；底栏切换“小禾/阿迅/小岚”、轨迹标题“01 小禾 的操作轨迹”；窗口状态/脚注/结论文本 0 帧含“受阻”（结束时页面 body 亦无“受阻”），N-03 虽含操作者 blocked 事件与 FAIL 结论，窗内只显示“操作已停，正在核验”→“已结束”+唯一主徽标“✗ 失败 FAIL”，顶栏“阻塞 0”“已发现问题 1”，FAIL 未计入阻塞 |
| 结束态 | 三窗“已结束”，N-01 `✓ 通过 PASS`、N-02 `✓ 通过 PASS`、N-03 `✗ 失败 FAIL`；顶栏 `活跃 0 排队 0 已验证 3/3 已发现问题 1 阻塞 0`；`#runtime-label` “实际模式：本地隔离 Chrome · DeepSeek”；`#snapshot-badge` 可见；`查看报告` 链接 `/report/r-20261222T091907Z-cefb`；无 console/page error，请求 host 仅 `127.0.0.1:8790` |
| 390×844 与交互 | 390×844 主窗 + 三缩略条（`03 小岚 已选`），`scrollWidth=390`；切换缩略条正常；结束态聚焦 N-01 放大 1156×704、右二缩为 240×78 头部条；原尺寸/总览/轨迹抽屉（22 条）可用 |
| 停止运行（另跑短运行） | `r-20261222T092604Z-768a`（`.tapjury/t042/fixtures/plan.stop.json`，S-01 小禾/S-02 阿迅，notes-app buggy）：退出码 **2**，16.3s；约 t=6.1s 在实况页选 02 阿迅点“停止阿迅” → 提示“已请求停止 阿迅”、`POST /api/runs/…/stop`、`control.json={action:"stop_case",case_id:"S-02",source:"web"}`，`run.json.stop_reason="control:stop_case:S-02"`；停止后 S-02 在下一步动作前停止（`stopped before action`），判定前两窗均抓拍到“**操作已停，正在核验**”（`stop-verdict-pending-01..04.png`，无“受阻”、无最终徽标、顶栏阻塞 0）；最终两窗均“已结束”+唯一主徽标“⏸ 阻塞 BLOCKED”（S-01 因缺重进阅读画面 BLOCKED、S-02 因停止 BLOCKED），顶栏“阻塞 2”与 2 个 BLOCKED 徽标一致、无“受阻”、`issues=[]`、运行时 DeepSeek。结合 T-042-WB 的 FAIL=1/阻塞 0，确认 FAIL 不计入阻塞 |

### 2.3 报告 / 短名 / 计划预览细节

- T-042-WB 报告（1440）：`#report-runtime` = “本地隔离 Chrome · DeepSeek”（caption“实际模式与执行位置”）；覆盖摘要“参与用户 3/3 功能已验证 3/3 案例已验证 3/3 已尝试 3/3 通过 2/3”；四态 PASS 2 / FAIL 1 / BLOCKED 0 / NOT_RUN 0；关键帧块文本：`N-03 · 修改后关闭并重开应用 U3 · 小岚 · 回访者 证据对照 步骤：第 7 步 +22s 保存 → 第 8 步 +26s 关闭 → 第 9 步 +27s 重开 … 变化 北门 → 东门`；两图 `step-0007.png`/`step-0009.png` 加载正常；无“缺少完整关闭步骤事件”。
- 报告 390（`report-wb-390.png`）：`scrollWidth=390`，运行时与短名正常。
- 旧样本 `samples/replay-demo` 报告页：`#report-runtime` = “本地隔离 Chrome · 模型模式未记录”；chips 显示 `U1 · 小禾 · 新手`、`U2 · 阿迅 · 高频用户`、`U3 · 小岚 · 回访者`；关键帧时间线“第 2 步 +03s 保存 → 第 3 步 +04s 关闭 → 第 14 步 +17s 重开”、“变化 北门 → 东门”。旧样本文件 40 个 sha256 与验收前逐字节一致，未改动。
- `report.md`（T-042-WB）：`实际模式与执行位置：本地隔离 Chrome · DeepSeek`；`关联任务：N-03（小岚（回访者，U3），FAIL）`、`- N-01 · 小禾（新手，U1）· PASS …` 等；旧 `report.json` 经 `render_markdown` 仍输出 `小禾（新手，U1）`/`阿迅（高频用户，U2）`/`小岚（回访者，U3）` 与“模型模式未记录”。
- 计划预览（真实模型、真实 `/api/analyze`，未确认运行）：`#plan-mode` = “执行位置：本地隔离 Chrome · 拟使用模型：DeepSeek”；本轮仅 1 次 `POST /api/analyze`，`POST /api/runs` 0 次；页面/存储/控制台密钥字面量布尔比对全 false。

### 2.4 模型设置与移动端 Escape（F-05/F-06 明细）

- 1440 缺模型门控：点击“开始测试” → 面板顶部 `#tj-model-settings-context` = “返回网页测试 · 已保留网址、目标和 5 人设置”（`hidden=false`），URL `http://127.0.0.1:8765/` 与人数 5 保留，`plan-count-line` “计划让 5 名 AI 用户试用”，无 `POST /api/analyze`/`/api/runs`，状态行“尚未开始：请先在“模型设置”中完成并验证测试用户模型；已保留网址、目标和 5 人设置。”。
- 1440 真实连接：`deepseek-chat` 测试连接 631 ms → `connected`，点击“本次会话使用” → “本次已配置 · deepseek-chat”、密钥输入框清空、焦点在替换按钮（面板内）、主按钮“返回并继续规划”可用；点主按钮关闭面板，焦点回 `start-button`。
- 390 缺模型门控：上下文“返回网页测试 · 已保留网址、目标和 3 人设置”，无 analyze；真实启用后焦点在替换按钮（面板内、非 body）；按 **Escape** → 面板隐藏、`document.activeElement` 为 `start-button`（触发按钮）、网址/人数保留；`scrollWidth=390`。
- 密钥卫生（1440/390、启用后/最终态）：localStorage、sessionStorage、cookie、URL/hash、所有 input 值、HTML、DOM 属性、body 文本、console 消息布尔比对全部 **false**。
- 自动测试：`tests/cli/test_model_settings_browser.py -q` 连续 3 次均 **15 passed**（8.59s/7.38s/7.60s）；相关 3 用例 `-v` 连续 3 次 **3 passed, 12 deselected**（2.06s/1.99s/2.42s）；全量套件中同文件用例同样全绿（819 passed / 5 skipped）。

### 2.5 F-04 / F-07 / F-08 公网探针明细（`--public` 8799）

- 会话与隔离：A/B 各自获得 `tj_session`（`Path=/; HttpOnly; SameSite=Lax; Secure`，sid 32 hex 且不同）；`/api/runs` A 见 owner 夹具 `t042-rejudge` + replay，B 仅 replay；B 对 A 的 detail/report/retests/runs 文件/evidence/events/live 壳/report 壳及 POST stop/handle/retest 全 404，A 全部 200（events SSE 重放含 `live`+`closed`，post retest 无 https 403 `https_required`）；未知安全 id 四项 A/B 均 404；回放双会话可读、不可复测/停止；本地模式 `/live/*`、`/report/*` 6 条（含未知安全 id）均 200 静态壳；owner 夹具目录 sha256 前后一致。
- 目标拒绝（`POST /api/analyze`，HTTPS 头+合法会话+合成 model_config）：`100.64.0.1`/`100.100.100.200`/`[::ffff:100.64.0.1]` → 400 `target_not_allowed`（0.000–0.001s）；原 14 项：`127.0.0.1:8765`、`localhost:8765`、`10.0.0.1`、`192.168.1.1`、`172.16.0.1`、`169.254.169.254/latest/meta-data/`、`[::1]`、`0.0.0.0`、`[::ffff:127.0.0.1]`、`198.18.0.1`、`user:pass@127.0.0.1:8765` → 400 `target_not_allowed`；`file:///etc/passwd`、`ftp://example.com/`、`javascript:alert(1)` → 400 `invalid_url`。
- `_is_public_ip`：False = `100.64.0.1`、`100.100.100.200`、`::ffff:100.64.0.1`、`100.127.255.254`、`198.18.0.1`、`127.0.0.1`、`::1`、`::ffff:127.0.0.1`、`169.254.169.254`、`0.0.0.0`、`10.0.0.1`、`192.168.1.1`、`172.16.0.1`、`not-an-ip`、空串；True = `8.8.8.8`、`1.1.1.1`、`93.184.216.34`、`2606:4700:4700::1111`、`2001:4860:4860::8888`、`[::ffff:8.8.8.8]`。
- 守卫：无 https 的 `/api/models/test`、`/api/analyze`、`/api/runs`、`/api/runs/<A>/retest` 均 403 `https_required`；带 https 缺 Key models/test → 200 `missing_config`；`Host: evil.example` → 403 `forbidden_host`；`Origin: https://evil.example` → 403 `forbidden_origin`；`Sec-Fetch-Site: cross-site` → 403 `forbidden_site`；`Content-Type: text/plain` → 415 `unsupported_media_type`。
- F-08：见 §2.1 第 7 项。

### 2.6 官网回归抽检明细（真实 Chrome 重拍）

| 视口 | 首屏（约 4.6s，`data-demo-state=sample`） | 滚动证据（`state=done, playCount=1`） | 链接 / 错误 |
| --- | --- | --- | --- |
| 1440×900 | 标题 (120,101,1200×88)、表单 (328,253,784×108)、三窗 (72/508/944, 417, 424×336)；`demo-mode-badge` 隐藏、样例标题“样例回放 · 本地笔记 · 3 个独立浏览器”、质量徽标“步骤快照”；可见指针 Mia/Lin 各 1；无溢出 | 证据两帧 step-0002/0014 加载（1280），标注均在裁切框内，保存证据先于重开 | 回放/实况 `/live/t019-replay-source4?replay=1`、报告 `/report/t019-replay-source4`、复测 `/report/t019-replay-source4#issues-section`；0 console/page/≥400 |
| 1280×800 | 标题 (92,85,1096×80)、表单 (272,221,736×104)、三窗 (52/448/844, 381, 384×300)，底边 681 < 800；指针/标签同 1440；无溢出 | 同上 | 同上 |
| 390×844 | 双行标题 (75,77,240×88)、表单 (16,239,358×154)、主窗 N-03 (16,477,358×238)、三缩略条；`scrollWidth=390`；可见指针仅 Lin 1 个 | 保存证据完整先于重开图，北门/东门标注未裁切；`saveProofBeforeReopen=true` | 同上 |
| 390 保存态 | 暂停并拖至 2.5s（scrub=117）：主窗 `03 Lin · 回访者`“第 2 步 点击「保存」”，`step-0002.png` 含“保存/已保存”；Lin 标签窗内（`flip-y`）、姓名完整；缩略条选中 03 | — | 无溢出 |

- 品牌原件：`shasum -a 256 -c docs/v2/brand-baseline.sha256` → favicon.svg / logo-mark.svg / logo-mark-dark.svg / logo.svg 全部 **OK**（4/4）。
- 固定样例：`samples/replay-demo` 40 个文件 sha256 与验收前一致；`/api/runs` 仍提供 `source:"replay"` 的 `t019-replay-source4`。

## 3. 关键复现命令（摘要）

```bash
# 准备夹具（不改 samples/**；校验 Plan.load）
uv run python .tapjury/t042/scripts/make_fixtures.py

# 服务（示例：notes-app buggy 8765 + 本地主服务 8790）
uv run python samples/notes-app/server.py --mode buggy --port 8765
uv run tapjury serve --port 8790 --runs-dir .tapjury/t042/runs

# T-042-WB 真实三用户实况 + 原速录屏 + DOM 时序采样 + 报告/旧样本检查
TAPJURY_HEADLESS=1 uv run python .tapjury/t042/scripts/run_wb_live.py
TAPJURY_HEADLESS=1 uv run python .tapjury/t042/scripts/analyze_wb.py
TAPJURY_HEADLESS=1 uv run python .tapjury/t042/scripts/check_report_live.py

# F-01 重判（notes-app --mode good）
TAPJURY_HEADLESS=1 uv run tapjury run --plan .tapjury/t042/fixtures/plan.rejudge.json \
  --runs-dir .tapjury/t042/runs --run-id t042-rejudge --json   # 退出码 2

# F-05/F-06 与计划预览（真实官网 + 真实 DeepSeek，仅内存输入）
TAPJURY_HEADLESS=1 uv run python .tapjury/t042/scripts/site_f05_preview.py
for i in 1 2 3; do TAPJURY_HEADLESS=1 uv run pytest tests/cli/test_model_settings_browser.py -q; done

# 停止运行（notes-app buggy）
TAPJURY_HEADLESS=1 uv run python .tapjury/t042/scripts/run_stop_live.py

# F-04/F-07/F-08 与公网守卫/本地壳回归
TAPJURY_HEADLESS=1 uv run python .tapjury/t042/scripts/public_probe.py

# 官网三档首屏/证据/390 保存态回归
TAPJURY_HEADLESS=1 uv run python .tapjury/t042/scripts/site_regression.py
shasum -a 256 -c docs/v2/brand-baseline.sha256

# 全量回归
TAPJURY_HEADLESS=1 uv run pytest -q
```

## 4. 缺陷清单与观察项

**新增缺陷：无。** T-031 记录的 F-01（Blocker）、F-02、F-03、F-04、F-05、F-06、F-07、F-08 在本候选全部复验通过，未发现回退或新缺陷。如实记录以下非缺陷观察：

- **O-1 实况首帧加载前瞬态**：`/live/<id>` 首个采样帧（t=325ms、`连接中…`、尚无窗口）`#snapshot-badge` 隐藏、`#runtime-label` 为默认“模型模式未记录”；实时流连上（t=364ms）后 240/240 帧均为“步骤快照”可见 + “实际模式：本地隔离 Chrome · DeepSeek”。符合“连上实时/回放后常驻”的设计实现。
- **O-2 旧回放起点占位**：`samples/replay-demo` 回放页在早期（约 1.5s、进度 4/96）三窗显示“正在打开页面 / 等待真实画面”；推进到 11/96 后首帧加载正常；运行时标签全程“模型模式未记录”。非缺陷。
- **O-3 CLI 原始事件文案**：`tapjury run` stderr 逐人进度在操作者以 `blocked` 结束时仍打印原始标签 `[N-03] blocked：受阻`；实况页 UI 按 B4 仅显示“操作已停/操作已停，正在核验”，无“受阻”。属 CLI 文案与 UI 文案差异（不在 B4 实况页范围），如实记录。
- **O-4 报告关键帧选取**：T-042-WB 的 N-03 有两次保存/重开尝试（步 2→3→4 与步 7→8→9），报告取后一次证据 E09/E10（步 7/9）并正确补出 step 8 关闭；摘要“变化 北门 → 东门”正确。
- **O-5 停止测试的 S-01 结论**：stop 短运行中 S-01 操作者保存后直接结束未再进入笔记，判官据缺口判 BLOCKED（无虚假缺陷）；S-02 由 UI 停止在动作前，判 BLOCKED；两者均非 FAIL，顶栏“阻塞 2”与两个 BLOCKED 主徽标一致。
- **O-6 公开目标实跑**：未对任何外部公网目标发起真实访问/运行（未授权），仅做拒绝探针与 `_is_public_ip` 直调；公网真实目标运行仍为 NOT_RUN。
- **O-7 录屏时长**：无 ffmpeg，按 WebM EBML `Duration=46.00s`（1440×900）与脚本墙钟 45.97s 交叉记录，未二次转码；全程原速。

## 5. 剩余未测 / 边界项

| 项 | 状态 | 原因 / 恢复条件 |
| --- | --- | --- |
| Jev Ultrafast 真实连接与动作调用 | **BLOCKED / 未实测** | 本机无 Jev/TypeSafe 授权凭据；有凭据后在面板单独验证并在隔离运行中核对动作选择与执行器复核证据。 |
| Codex / Claude Code / DeepSeek Harness 真实宿主会话 | **BLOCKED / 未实测** | 本机无 `codex`/`claude`/`dsh` 可执行文件或真实会话；不互相替代、不用 CLI 冒充。 |
| `--public` 公网目标真实运行 | **NOT_RUN** | 未授权访问外部公网目标；仅做本地/私网/元数据/CGNAT/mapped/非法 scheme 拒绝探针与 `_is_public_ip` 直调。 |
| 桌面 App / Android / iOS 真机 | **未实测** | 本机无 Freefall.app/Appium/真机；未用网页结果冒充。 |
| `still_failing` / `unverified` 复测对比、200% 缩放等 | **未覆盖** | 不在 T-042 复验范围（T-031 已列边界）；本轮聚焦 T-031 缺陷修复与新候选实测。 |
| 执行器 `scroll` 动作实机覆盖 | **未覆盖** | `tapjury/core/prompts.py` / `web/executor.py` 无 `scroll` 动作（沿用 T-031 O-5）。 |

## 6. 证据与材料路径（`.tapjury/t042/**`，均未入库）

- **精选视觉材料**：`.tapjury/t042/visual/`（42 文件：`wb-live/` 实录 webm + 关键帧/时序/短名/步骤快照/运行模式/判定态截图；`report/` T-042-WB 报告与旧报告未知态；`live-old/` 旧回放运行时未记录；`model-settings/` 1440/390 上下文、启用态、Escape 后焦点、计划预览；`stop/` 停止前后/判定前/结束态；`site/` 三档首屏、滚动证据、390 保存态）。逐图观察与**绝对路径清单**见 `.tapjury/t042/visual/README.md`。
- **日志**：`logs/rejudge.json`、`logs/wb-live.json`、`logs/wb-dom.json`（241 帧 DOM 原始采样 + 涟漪/图像事件）、`logs/wb-analysis.json`（逐动作时序与白屏/close-open 分析 + WebM 元数据）、`logs/report-live-check.json`、`logs/stop-live.json`、`logs/site-f05-preview.json`、`logs/public-probe.json`、`logs/site-regression.json`、`logs/fixtures.json`、`logs/pytest-full.log`、`logs/pytest-ms-browser-run{1,2,3}.log`、`logs/pytest-ms-targeted-run{1,2,3}.log`。
- **运行**：`runs/r-20261222T091907Z-cefb`（T-042-WB）、`runs/r-20261222T092604Z-768a`（stop）、`runs/t042-rejudge`（F-01）；`analyses/an-2e86efde.json`（真实 analyze 计划）；`secrets/` 空；`tmp/` 公网探针副本（未改 `samples/**`）。
- **脚本 / 夹具**：`scripts/{common,make_fixtures,run_wb_live,analyze_wb,check_report_live,run_rejudge,site_f05_preview,run_stop_live,public_probe,site_regression}.py`；`fixtures/{plan.rejudge.json,plan.stop.json}`。
- **清理确认**：全部自启服务（notes-app 8765、主服务 8790、公网探针 8799、临时回放夹具 62307、F-08 62319）已停止；结束检查 8765/8766/8790–8799 无监听；`.tapjury/t042/secrets/` 为空；产品工件与全部 QA 文本工件真实密钥字面量命中 0、邮箱 0。

## 7. 结论

**候选 `2cad14b6c2c0ec81fc10f1cc2f8e1f5c51655fb0` 的 v2 新候选复验结论：通过。**

- T-031 全部 8 项缺陷（F-01 Blocker；F-02、F-03、F-04 Major；F-05、F-06、F-07、F-08 Minor）逐项复验 **PASS**，未发现回归或新增缺陷。
- 新候选实测：T-042-WB 真实三用户 buggy 运行 45.40s（退出码 1；PASS 2 / FAIL 1 P0 `data_loss`），模型模式/执行位置在 run.json、report.json、report.md、报告页、实况页、计划预览（拟使用）与旧报告未知态全部符合；B1 实况帧/涟漪时序与无白屏在 15 个带 moves 动作上全部成立并有 46.00s 原速 1440×900 录屏与 DOM 采样证据；B4 短名/角色、操作已停文案、停止运行验证与徽标/计数一致；B4 报告短名与旧样本回退正确；官网三档首屏/滚动证据/390 保存态与固定样例、品牌指纹、公网隔离与 HTTPS 门回归正常；全量 pytest **819 passed, 5 skipped** 全绿。
- 非阻断未测项：Jev 真实调用（无凭据，BLOCKED）、三宿主真实会话（无宿主，BLOCKED）、公网目标实跑（未授权，NOT_RUN）、真机与早期边界项（见 §5）。
