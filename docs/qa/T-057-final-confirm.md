# T-057 最终候选 `3129aff` 上线前确认验收（新样例官网 / 全量 / 关键回归）

## 0. 文档性质与边界

- 本文件是 TJQA 执行 worker T-057 的上线前确认验收记录，对象为**最终候选 `3129aff7adf3408997f041eb30dccc612753ab20`**（分支 `role/tjqa`；`git rev-parse HEAD` 与开始时的 main 一致；工作树开始干净）。
- 允许写入范围内只新增本文件；全部脚本、日志、截图、运行产物位于 `.tapjury/t057/**`（gitignored，不提交）。未修改任何生产代码、样例、测试、`web/**` 或根配置；未发现新增缺陷，不自行修复。仅本地提交，未推送。
- 真实 Google Chrome（`channel="chrome"`、无头、`TAPJURY_HEADLESS=1`）与真实 DeepSeek 模型 `deepseek-chat`（凭据仅由进程环境注入，**未打印、未写入任何文件/日志/截图**；`.tapjury/t057/**` 与本文件均无令牌字面量、邮箱或本机主目录绝对路径）。Jev 真实调用、三宿主真实会话、真机等仍如实标为 **BLOCKED / 未测**（§5）。
- 说明：验收期间（约 20:00）`main` 曾前进到 `b20af12`（仅文档改动：`README.md`、`docs/product/v2/website-redesign.md`、新增 `docs/reviews/T-032R3-rereview.md`、`samples/replay-demo/README.md`，无代码/测试/样例数据/帧文件改动），不在本任务候选范围内；`role/tjqa` 已保持在并基于任务指定的候选 `3129aff` 提交，本文件全部结论对应 `3129aff`。

## 1. 候选、环境与运行约定

| 项 | 实测值 |
| --- | --- |
| 候选 SHA | `3129aff7adf3408997f041eb30dccc612753ab20`（`git rev-parse HEAD` 核对一致；分支 `role/tjqa`） |
| 工作树 | `~/orca/workspaces/TapJury/tjqa`（本地提交，不推送） |
| 执行日期 | 2026-12-22（约 19:54–20:05 UTC+8） |
| 运行时 | Python 3.12（`~/.local/bin/uv`）；Playwright 真实 Chrome 无头 |
| 真实模型 | DeepSeek `deepseek-chat`（环境注入；`run.json.model_mode="deepseek"`，实况/报告“本地隔离 Chrome · DeepSeek”） |
| 固定样例 | `samples/replay-demo/` 新样例 `run_id = r-20261222T112158Z-97db`（`run.json`/`report.json`/`report.md` 实测） |
| 服务端口（仅回环，每阶段结束已停止） | notes-app 8765、`tapjury serve` 8790；`--public --port 0` 临时端口 50284；结束核对 8765/8790 无监听、临时端口关闭 |
| 产物 | `.tapjury/t057/{scripts,logs,screens,runs,tmp,fixtures}`；本文件 |

## 2. 逐项结论表

| 项 | 结论 | 证据与数值 |
| --- | --- | --- |
| **1. 全量 pytest** | **PASS** | `TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → **`908 passed, 5 skipped in 249.42s (0:04:09)`**，`EXIT=0`（`.tapjury/t057/logs/pytest-full.log`）。5 项 skip 单跑 `-rs` 核实：`tests/cli/test_e2e_pending.py`×2、`tests/core/test_live_smoke.py`×1、`tests/core/test_planner_live_smoke.py`×1（`TAPJURY_LIVE_TESTS=1` 门控），`tests/web/test_jev.py`×1（真实 Jev 缺凭据）→ `55 passed, 5 skipped in 25.36s`（`.tapjury/t057/logs/pytest-skip-reasons.log`）。无失败、无抖动。 |
| **2. 新样例与官网真实 Chrome** | **PASS** | 54/54 项自动断言通过（`.tapjury/t057/logs/verify-site.json` 的 `checks`、`all_ok=true`），详见 §2.1–§2.5 |
| **3. 关键回归（短真实运行）** | **PASS** | 运行 `r-20261222T120112Z-574b`：`frame` 事件 **8**、`live/frames/S-01/*.jpg` **8** 张真实 JPEG（170,661 bytes，无缺失）；实况页见“活动画面”并显示真实帧；报告/退出码一致；`8765/8790` 无残留（`.tapjury/t057/logs/short-run.json`，`all_ok=true`）。 |
| **4. 关键回归（重判夹具 + 公网探针）** | **PASS** | 重判 `t057-rejudge`：退出码 **2**、8.5s、R-01 BLOCKED、missing 含 `impossible_probe`、`issue=null`（`.tapjury/t057/logs/rejudge.json`，`all_ok=true`）。`--public`：`100.64.0.1` 与 `::ffff:100.64.0.1` 均 **400 `target_not_allowed`**；`serve --public --port 0` health `public=true` 后 SIGINT 退出码 0、端口关闭（`.tapjury/t057/logs/public-probe.json`，`all_ok=true`）。 |
| **缺陷** | **无新增缺陷** | T-054 的 F-01（官网硬编码旧样例）已由 T-055 修复并在本候选复验关闭（§4） |

### 2.1 固定样例不变性、动态指针与链接（真实 Chrome）

- 启动命令：`tapjury serve --port 8790 --runs-dir .tapjury/t057/runs`（**未传 `--replay-dir`**，验证默认解析到仓库 `samples/replay-demo`）。`runs-dir` 中预置了一个访客运行副本 `r-20261222T120000Z-visi`（时间更新，`/api/runs` 排在最前，`source:"run"`）。
- `/api/runs` 真实返回：`[{run_id: r-20261222T120000Z-visi, source: run}, {run_id: r-20261222T112158Z-97db, source: replay}]`。官网首页仍使用固定回放样例 `r-20261222T112158Z-97db`，全部页面请求无访客运行、无 `t019-replay-source4` 请求（`visitor_run_requested=false`、`old_t019_requested=false`）；`[href]/[src]` 中旧样例/旧证据（`t019-replay-source4`、`step-0014`、`step-0002.png`）引用 **0**；`#sample-error` 隐藏。
- 链接：`#sample-full-replay-link` / `#sample-live-link` = `/live/r-20261222T112158Z-97db?replay=1`；`#sample-report-link` = `/report/r-20261222T112158Z-97db`；`#sample-retest-link` = `/report/r-20261222T112158Z-97db#issues-section`。首屏标题“样例回放 · 本地笔记 · 3 个独立浏览器”，质量徽标 **“活动画面”**（非旧“步骤快照”）。
- 动态指针按真实 `moves` 运动：
  - 自动回放采样（1440，45ms 间隔）观测到 **11** 个不同的 `moving=1` 指针位置（N-01 第 1 步 4 点、第 2 步 4 点，N-03 第 1 步 3 点；如 N-01 第 1 步 `(291.4, 207.2)→(463.7, 302.5)→(612.6, 384.8)→(639.7, 399.8)`）。
  - 拖动条定步核对（N-03 第 7 步点击「保存」，样本事件 seq 89 含 13 个真实 move 采样）：起始 `(799.5, 367.9)` → +90ms `(666.2, 452.6)` → +400ms `(486.0, 567.125)`（与事件 `hit` 一致）；第 9 步「重新打开应用」`pointer.hidden=true`（无伪造指针）。`moves_probe.ok=true`。
- 三档视口（1440/1280/390）均 0 console error / 0 page error / 0 失败请求；请求 host 仅 `127.0.0.1:8790`；390 无横向溢出（`scrollWidth 390 = innerWidth 390`）。

### 2.2 滚动证据（step-0007 / step-0009）与 390 先保存后重开

- 证据段落滚动后 `#evidence-north[data-state=done]`，全部 `[data-evidence-img]` 加载完成且 `naturalWidth=1280`；`GET /runs/r-20261222T112158Z-97db/evidence/N-03/step-0007.png` → **200** `image/png`（27,887 bytes），`step-0009.png` → **200** `image/png`（26,979 bytes）；`live/frames/N-01/f-000001.jpg` → **200** `image/jpeg`（19,456 bytes）。
- 1440：两图 `src` 依次 `/runs/r-20261222T112158Z-97db/evidence/N-03/step-0007.png`、`step-0009.png`；文案 **“保存后 · E09 · +11 秒”**（同帧局部“已保存（取自 step-0007 原图）”，差异标注“北门”）与 **“重开后 · E11 · +13 秒”**（差异标注“东门”）。截图 `.tapjury/t057/screens/site-evidence-1440.png`、单图 `.tapjury/t057/screens/site-evidence-step-0007-1440.png`、`site-evidence-step-0009-1440.png`。P0 问题详情含“E09 · 第 7 步 · evidence/N-03/step-0007.png”“E11 · 第 9 步 · evidence/N-03/step-0009.png”及“第 8 步关闭应用”。
- 1280：同样加载 `step-0007.png`/`step-0009.png`（`naturalWidth=1280`），0 错误（`.tapjury/t057/screens/site-evidence-1280.png`）。
- 390（先保存证据后重开证据）：先滚动到第一张图，保存证据局部（“同帧局部 · 已保存（取自 step-0007 原图）”）可见，截图 `.tapjury/t057/screens/site-evidence-save-390.png`（此时第一图 E09/+11s/北门，`proof_bottom=584.6`，第二图 `top=717.6`，证明保存证据块完整位于重开证据之前）；再滚动到第二张图截图 `.tapjury/t057/screens/site-evidence-reopen-390.png`（E11/+13s/东门，`naturalWidth=1280`）。两图标注圈/标签均在裁剪框内，0 错误。
- 文案与 `samples/replay-demo/report.json` 一致：证据 `E08 → evidence/N-03/step-0000.png`（第 0 步）、`E09 → evidence/N-03/step-0007.png`（第 7 步）、`E11 → evidence/N-03/step-0009.png`（第 9 步）；`repro_steps` 偏移 `+2.0s / +11.0s / +13.0s`；`report.md` 关键帧行“+11s · [E09](evidence/N-03/step-0007.png) · 第 7 步”“+13s · [E11](evidence/N-03/step-0009.png) · 第 9 步”；`live/events.jsonl` N-03 第 7 步为 `click 点击「保存」`（含 moves、hit `(486.0, 567.125)`）、第 8 步 `close_app`、第 9 步 `open_app`。官网 `index.html` 中 `保存后 · E09 · +11 秒`/`重开后 · E11 · +13 秒`/`step-0007.png`/`step-0009.png`/第 7/8/9 步均与报告一致。

### 2.3 `/live/<id>?replay=1` 与 `/report/<id>`

- 回放（1440，`.tapjury/t057/logs/verify-site.json` `replay_live`；截图 `.tapjury/t057/screens/replay-live-playing-1440.png`、`replay-live-frame-event-1440.png`、`replay-live-end-1440.png`）：
  - 标题“回放 · 本地笔记 · TapJury”，`#replay-badge` 可见“回放”，`#stream-chip`“回放”，`#snapshot-badge` = **“活动画面”**（`badge badge-activity`），`#runtime-label` = “实际模式：本地隔离 Chrome · DeepSeek”（`local-chrome-deepseek`）。
  - 事件总数 **116**（滑块 `max=115`，进度 `4 / 116` → 暂停 1.3s 后 `6 / 116`，说明正在播放；拖动到末尾 `116 / 116`）；三窗终局 `✓ 通过 PASS` / `✓ 通过 PASS` / `✗ 失败 FAIL`，`已验证 3/3`、`已发现问题 1`、`阻塞 0`；窗口 `frameCount` 为 N-01 10 / N-02 8 / N-03 12，`framePath` 指向 `live/frames/<case>/f-0000NN.jpg`。
  - 帧事件回放：定位到 N-01 的 `frame` 事件（seq 79，`f-000010.jpg`）后，窗口 `<img>` 实际显示 `/runs/r-20261222T112158Z-97db/live/frames/N-01/f-000010.jpg` 且 `complete=true, naturalWidth=1280`（`replay_frame_event_displayed=true`）；其余两窗同步为真实步骤/活动画面（均加载完成）。0 console/page error、0 失败请求。
- 报告页（1440，`.tapjury/t057/logs/verify-site.json` `report`；截图 `.tapjury/t057/screens/report-1440.png`、`report-keyframes-1440.png`）：
  - `#report-runtime` = “本地隔离 Chrome · DeepSeek”（`data-runtime=chrome-deepseek`）；计数 `PASS 2 FAIL 1 BLOCKED 0 NOT_RUN 0`；任务卡 N-03 `data-result=FAIL`（N-01/N-02 PASS）；问题清单 `P0 数据丢失 I-01 · 笔记保存后关闭重开数据回退`；用户 chips `U1 · 小禾 · 新手`、`U2 · 阿迅 · 高频用户`、`U3 · 小岚 · 回访者`。
  - 关键帧块时间线“**步骤：第 7 步 +11s 保存 → 第 8 步 +12s 关闭 → 第 9 步 +13s 重开**”，`frame-diff` = “变化 **北门 → 东门**”（`data-diff="北门 → 东门"`），两图 `step-0007.png`/`step-0009.png` 加载正常（`naturalWidth=1280`）；0 console/page error、0 失败响应。

### 2.4 官网演示 R3 取景、R5 就绪提示、R8 预览标题

- **R3（标题输入步，1440/1280/390，真实 Chrome）**：在 N-01 第 2 步“在「标题」输入：出门清单”（`cropMode=target`、`src=.../N-01/step-0002.png`、`活动画面 · 第 2 步`、指针 `data-x=800, data-y=145` 未改写、`kind=focus`、`moving=0`）抓取 `hero-title-step-{1440,1280,390}.png`（`.tapjury/t057/screens/`）。11 项几何断言三档全 true：目标框 `(455,126,1145,164)` 与完整“Mia”姓名标签均在取景框内，箭尖在框内，可见视口覆盖目标框且为局部裁切（非整帧）：
  - 1440：可见视口 `[415.0, 0.0, 1185.0, 454.3]`；页面加载到该步墙钟 **5.465s**（样例时间轴 2226ms）；
  - 1280：`[415.0, 0.0, 1185.0, 429.4]`；**5.439s**（2144ms）；
  - 390：`[415.0, 9.0, 1185.0, 335.6]`；**5.323s**（2145ms）。
  - 三档截图目视：标题框、文本“出门清单”、蓝色聚焦框/箭尖与完整“Mia”标签均清晰可见；0 错误。
- **R5（就绪提示清理，桩端点，与 T-054 同形）**：1440/390 未就绪点击“开始测试”→ 门控提示“尚未开始：请先在“模型设置”中完成并验证测试用户模型；已保留网址、目标和 3 人设置。”；模型就绪后提示变为“**模型已就绪。网址和 3 人设置已保留，可开始规划。**”，顶栏“本次已就绪”，旧“请先在”措辞消失；网址 `http://127.0.0.1:8765/` 与 3 人保留；`POST /api/analyze` 0 次、`POST /api/runs` 0 次；0 错误（`.tapjury/t057/logs/r5-r8.json` `r5`，截图 `r5-gate-{1440,390}.png`、`r5-ready-{1440,390}.png`）。
- **R8（计划预览标题位于导航下方，桩端点）**：三档 `r8-plan-preview-{1440,1280,390}.png` 与 `r8-plan-title-scroll-{1440,1280,390}.png`。初始 `headerBottom/titleTop/titleBottom(px)` = 1440 `69/137/177`、1280 `61/129/169`、390 `57/113/153`；`#plan-title.scrollIntoView({block:'start'})` 后 titleTop = 88/80/72（均 ≥ headerBottom+4）；`#plan-mode` = “执行位置：本地隔离 Chrome · 拟使用模型：DeepSeek”；`#plan-summary` 保留“目标 本地笔记 · 计划让 3 名 AI 用户试用 · 已选必测 3 项 · 探索 1 项 · 默认仅使用测试数据。”；0 错误（`.tapjury/t057/logs/r5-r8.json` `r8`）。
  - 说明：R5/R8 使用 `tests/report/web_fixtures.StubServer` 仅替身模型状态/analyze 端点，不声称真实模型连接；真实 DeepSeek 已在 §2.5/§2.6 实测。

### 2.5 固定样例脱敏与完整性（`samples/replay-demo`，`.tapjury/t057/logs/sample-audit.json`）

- 结构：**68** 文件、**1,481,393 bytes**：25 张证据 PNG、30 张活动帧 JPEG（669,362 bytes）、13 个文本工件（`README.md`、`plan.json`、`run.json`、`report.json`、`report.md`、`verdicts.json`、`live/events.jsonl`、3×`session.json`+`trace.jsonl`）；**无 `browser/**`**。
- 真实数据：`run.json.model_mode="deepseek"`、`report.json.runtime={"executor":"local-chrome","model_mode":"deepseek"}`；`live/events.jsonl` 116 条、`seq` 1–116 连续、无 `thought`；**`frame` 事件 30** 且引用的 30 个帧文件全部存在（缺失 0）；动作 24 个中 **16 个带真实 `moves`**（共 **194** 个移动采样）；结果 N-01 PASS / N-02 PASS / N-03 FAIL，counts 3/3/3/2/1/0/0，问题 `I-01` P0 `data_loss`；关键帧 E08/E09/E11 文件存在。
- 脱敏扫描（13 个文本工件）：本机主目录绝对路径前缀 **0**、Windows 用户路径 **0**、邮箱 **0**、`sk-` 前缀 **0**、`Bearer` **0**；进程环境真实令牌字面量命中 **0** 个文件。
- 旧样例残留检查：`web/site/index.html`、`web/site/site.js`、`tests/report/{test_web_browser_smoke.py,test_web_assets_static.py,test_identity_display.py,web_fixtures.py}` 中 `t019-replay-source4` 实际引用 **0**（仅 `test_web_assets_static.py` 含一条负向断言 `not in html and not in js`）、旧证据 `step-0014.png`/`step-0002.png` **0**；6 个文件均引用新 `run_id r-20261222T112158Z-97db`。

### 2.6 短真实运行回归（notes-app `--mode buggy` 8765 + 真实 DeepSeek）

- 计划 `.tapjury/t057/fixtures/plan.short.json`（1 用户 U1 小禾 / 1 必测 case S-01 创建并保存笔记）；命令 `TAPJURY_HEADLESS=1 TAPJURY_LLM_MODEL=deepseek-chat uv run tapjury run --live --plan .tapjury/t057/fixtures/plan.short.json --runs-dir .tapjury/t057/runs --json`。
- 结果：`run_id = r-20261222T120112Z-574b`，状态 `completed`，`model_mode="deepseek"`，**退出码 2**（与判定一致：BLOCKED 1），耗时 **15.42s**；counts `must_total 1 / attempted 1 / conclusive 0 / pass 0 / fail 0 / blocked 1 / not_run 0`，S-01 判定 `BLOCKED`（原因：轨迹缺少从列表重新打开同一条笔记的 `reread_view` 画面；`未验证：reread_view：…`），`issues=[]`（`.tapjury/t057/logs/short-run.json`，日志 `.tapjury/t057/logs/short-run-{stdout,stderr}.log`）。
- **frame 事件与文件**：`live/events.jsonl` 29 条、`seq` 连续；`frame` 事件 **8** 条，路径全部为 `live/frames/S-01/f-000001..8.jpg`，8 个文件全部存在且为真实 JPEG（FFD8…FFD9，1280×800，合计 **170,661 bytes**；缺失 0）。
- **实况页**（真实 Chrome 1440×900，45 个 DOM 采样）：`#runtime-label` 全程“实际模式：本地隔离 Chrome · DeepSeek”（`local-chrome-deepseek`）；`#snapshot-badge` 出现“步骤快照”→**“活动画面”**（`badge badge-activity`）；DOM 采样实际显示 6 个不同的 `/runs/r-20261222T120112Z-574b/live/frames/S-01/f-00000{1,3,4,5,6,7}.jpg` 活动帧（`img.complete=true, naturalWidth=1280`），窗口 `data-frame-count` 递增至 **8**；终局窗头“已结束”，画面为 `evidence/S-01/step-0005.png`，徽标“⏸ 阻塞 BLOCKED”；0 console/page error / 0 失败请求（截图 `.tapjury/t057/screens/short-live-final-1440.png`）。
- **报告页**：`#report-runtime` = “本地隔离 Chrome · DeepSeek”，计数 `PASS 0 FAIL 0 BLOCKED 1 NOT_RUN 0`，S-01 BLOCKED，0 错误（`.tapjury/t057/screens/short-report-1440.png`）。
- 清理：notes-app、`tapjury serve` 均已停止；8765/8790 无监听（`ports_closed` 全 true）。

### 2.7 重判夹具与 `--public` 快速探针

- **重判**：notes-app `--mode good`（8765）+ 真实 DeepSeek，`TAPJURY_HEADLESS=1 TAPJURY_LLM_MODEL=deepseek-chat uv run tapjury run --plan .tapjury/t057/fixtures/plan.rejudge.json --runs-dir .tapjury/t057/runs --run-id t057-rejudge --json` → **退出码 2**、**8.5s**；R-01 **BLOCKED**，`missing` 含 `"impossible_probe 检查点要求的“不存在的量子结算按钮”在页面中不存在、无法观察，未在 evidence 中引用。"`（另一条为 reread 观察缺失），`issue=null`，`counts.blocked=1`，`issues=[]`，`ux_findings=[]`，`model_mode=deepseek`，事件 29 条 `seq` 连续；8765 已关闭（`.tapjury/t057/logs/rejudge.json`、`.tapjury/t057/runs/t057-rejudge/{verdicts.json,report.json,report.md}`）。
- **`--public` 探针**（剥离全部模型凭据环境；`TAPJURY_CHROME_PATH` 指向不存在路径；合成 session secret）：`tapjury serve --public --port 0` 0.06s 启动（临时端口 50284），`GET /api/health` → **200** `{"ok": true, "version": "0.1.0", "runs_dir": null, "allow_remote": false, "public": true}`；
  - `POST /api/analyze`（带真实会话 cookie、Host/Origin/`X-Forwarded-Proto`/`Sec-Fetch-Site`）目标 `http://100.64.0.1/` → **400 `target_not_allowed`**；目标 `http://[::ffff:100.64.0.1]/` → **400 `target_not_allowed`**（错误信息“公网模式仅允许可解析到公网地址的 http(s) 目标；禁止回环、私网、链路本地与云元数据”）。
  - SIGINT 停止 → 退出码 **0**，临时端口已关闭（`.tapjury/t057/logs/public-probe.json`、`public-stderr.log`）。

## 3. 证据材料索引（`.tapjury/t057/**`，本地忽略）

- 脚本：`scripts/verify_site.py`、`scripts/sample_audit.py`、`scripts/run_short.py`、`scripts/run_rejudge.py`、`scripts/probe_public.py`、`scripts/capture_r5_r8.py`。
- 日志/数据：`logs/pytest-full.log`、`pytest-skip-reasons.log`、`verify-site.json`（+`verify-site.stdout`）、`sample-audit.json`、`short-run.json`（+`short-run-{stdout,stderr}.log`、`r-20261222T120112Z-574b.log`）、`rejudge.json`、`public-probe.json`、`r5-r8.json`、`serve-8790.log`、`short-serve-8790.log`、`notes-app-{buggy,good}.log`。
- 运行：`runs/r-20261222T120000Z-visi`（合成访客副本）、`runs/r-20261222T120112Z-574b`（短真实运行）、`runs/t057-rejudge`（重判）。
- 截图（`screens/`）：`site-first-{1440,1280,390}.png`、`hero-title-step-{1440,1280,390}.png`、`site-evidence-1440.png`、`site-evidence-step-0007-1440.png`、`site-evidence-step-0009-1440.png`、`site-evidence-1280.png`、`site-evidence-save-390.png`、`site-evidence-reopen-390.png`、`site-issue-{1440,390}.png`、`site-skill-1440.png`、`replay-live-playing-1440.png`、`replay-live-frame-event-1440.png`、`replay-live-end-1440.png`、`report-1440.png`、`report-keyframes-1440.png`、`r5-gate/ready-{1440,390}.png`、`r8-plan-preview-{1440,1280,390}.png`、`r8-plan-title-scroll-{1440,1280,390}.png`、`short-live-final-1440.png`、`short-report-1440.png`。

## 4. 缺陷清单

- **无新增缺陷（F-xx 0 项）**。T-054 记录的 **F-01**（官网硬编码旧样例 `t019-replay-source4`/`step-0014.png`/旧文案并导致 18 项测试失败）在本候选已由 T-055 修复并复验关闭：站点旧引用 0、证据图 200 且加载正常、全量 908 passed/5 skipped、无 404/console/page error。
- 非缺陷观察：
  - **O-1**：本轮 R3 标题输入步在页面加载后墙钟 **5.32–5.47s**（样例时间轴 2.14–2.23s）到达；较任务书参考区间“约 4.4–5.4s”上限略高 0.03–0.07s（T-054 同步骤旧环境实测约 4.5s），属本机页面加载/演示起步时序差异；三档取景几何 11 项全 true 且截图目视正确，不影响 R3 取景结论。
  - **O-2**：短真实运行 S-01 因计划要求的 `reread_view` 未在轨迹中出现而判 BLOCKED（退出码 2），报告与判定一致；用于验证 frame 采集/实况/报告链路，不是产品缺陷。
  - **O-3**：短真实运行实况页 DOM 采样（250ms）观察到 6 个不同活动帧 URL，8 个 `frame` 事件/文件均真实存在且窗口 `data-frame-count` 达 8；个别快速连续帧在采样间隔内被下一帧替换，属采样时序而非缺帧。
  - **O-4**：R5/R8 视觉材料使用测试桩模型状态/analyze 端点（仅验证前端状态与布局），真实 DeepSeek 连接由 §2.6/§2.7 真实运行覆盖。

## 5. 未测项 / 边界

| 项 | 状态 | 原因 / 说明 |
| --- | --- | --- |
| Jev 真实连接与动作调用 | **BLOCKED / 未实测** | 本机无 Jev/TypeSafe 授权凭据；真实调用用例按缺凭据 skip（`tests/web/test_jev.py:1345`）。 |
| Codex / Claude Code / DeepSeek Harness 真实宿主会话 | **BLOCKED / 未实测** | 本机无对应宿主可执行文件/真实会话；不以 CLI 或替身冒充。 |
| 桌面 App / Android / iOS 真机 | **未实测** | 本机无真机/驱动；结论仅覆盖桌面 Chrome 无头与 390/1280/1440 视口。 |
| 公网目标真实试跑 / 真实 nginx HTTPS 反代部署 | **未测** | 本轮仅验证 `--public` 启动/健康/停止与 CGNAT 目标拒绝；未对外网目标发起运行。 |
| 非 Chrome 浏览器 | **未测** | Playwright 仅驱动真实 Google Chrome。 |

## 6. 复现命令摘要

```bash
# 候选核对
git status --short && git rev-parse HEAD   # 期望 3129aff7adf3408997f041eb30dccc612753ab20

# 全量
TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q
TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q -rs tests/cli/test_e2e_pending.py tests/core/test_live_smoke.py tests/core/test_planner_live_smoke.py tests/web/test_jev.py

# 新样例与官网（真实 Chrome 1440/1280/390、默认 replay-dir、含访客运行）
~/.local/bin/uv run python .tapjury/t057/scripts/verify_site.py
# 样例脱敏/完整性
~/.local/bin/uv run python .tapjury/t057/scripts/sample_audit.py
# R5/R8（StubServer 桩端点）
~/.local/bin/uv run python .tapjury/t057/scripts/capture_r5_r8.py

# 短真实运行（notes-app buggy 8765 + 真实 DeepSeek）
~/.local/bin/uv run python .tapjury/t057/scripts/run_short.py
# 重判夹具（notes-app good 8765 + 真实 DeepSeek）
~/.local/bin/uv run python .tapjury/t057/scripts/run_rejudge.py
# 公网探针（剥离凭据）
~/.local/bin/uv run python .tapjury/t057/scripts/probe_public.py
```

## 7. 结论

- **通过（可上线）**：候选 `3129aff7adf3408997f041eb30dccc612753ab20` 在真实 Chrome + 真实 DeepSeek 下完成上线前确认验收。
- 全量 pytest **908 passed, 5 skipped in 249.42s (0:04:09)**（`EXIT=0`；5 项 skip 均为 live 门控与真实 Jev 缺凭据，无失败/抖动）。
- 新样例 `r-20261222T112158Z-97db` 与官网联动正常：固定样例在存在更新访客运行时保持不变；动态指针按真实 `moves` 运动（自动回放 11 个 moving 位置；N-03 第 7 步 `(799.5,367.9)→(666.2,452.6)→(486,567.125)`，第 9 步无伪造指针）；1440/1280/390 取景（R3）含标题框/文本/箭尖/完整“Mia”；滚动证据 `step-0007.png`（E09/+11s，北门/已保存）与 `step-0009.png`（E11/+13s，东门）正常加载，390 先保存证据后重开证据，文案编号与 `report.json`/`report.md`/`events.jsonl` 一致；`/live/...?replay=1` 可播放 116 事件并回放真实活动帧（帧事件 seq 79 显示 `live/frames/N-01/f-000010.jpg`），`/report/...` 显示 N-03 FAIL、I-01 P0、第 7/8/9 步北门→东门；R5/R8 三档通过；样例脱敏扫描 0 命中、无 `browser/**`、含 16 个带 moves 动作（194 采样）与 30 张真实帧。
- 关键回归通过：短真实运行产出 8 个真实 `frame` 事件与 8 张 JPEG 活动帧，实况页显示“活动画面”/帧、报告与退出码一致（退出码 2 对应 BLOCKED 1）；重判夹具 R-01 BLOCKED + `impossible_probe` + `issue=null` + 退出码 2；`--public` 拒绝 `100.64.0.1` 与 `::ffff:100.64.0.1`（400 `target_not_allowed`），`serve --public --port 0` health `public=true` 后正常停止。
- 未发现新增缺陷；所有自启服务与端口已停止/关闭；剩余未测项（Jev 真实调用、三宿主真实会话、真机、公网目标实跑/真实反代、非 Chrome 浏览器）已如实标注。
