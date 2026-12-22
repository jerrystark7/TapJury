# T-032R6 复审报告（候选 `1ea9409`，T-071 / T-032R6）

| 项 | 值 |
| --- | --- |
| 任务编号 | T-071 / T-032R6（TJReview 执行 worker） |
| 被审 SHA | `1ea940986abd5ab0d1fc0ac3871f665a73cfff96`（`main`；`git rev-parse HEAD` 与 `git rev-parse main` 一致，`git merge --ff-only main` 输出 `Already up to date.`） |
| 上一次审查 | `docs/reviews/T-032R5-rereview.md`（候选 `5f35f8f`，**通过（可发布）**；B-01/F-03 关闭，N-05..N-07 非阻断） |
| 本轮新增提交 | `603c6c3`（T-032R5 复审）、`8ffb180`/`dda4081`（N-05/N-06 文档清理与 T-064 后续状态注记）、`79b6128`/`14ae434`（T-067 QA 记录 + 合入）、`817fa0a`（T-067 文档路径清理）、`53c2b71`/`1ea9409`（T-069 TJWeb 修复 R11：executor metadata + JPEG SOF 过滤，`live.js` 图片比例防御）；`git diff --stat 5f35f8f..1ea9409` 共 11 文件 +1096/−32 |
| 审查工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`；开始与结束时 `git status --short` 为空） |
| 审查日期 | 2026-12-22 |
| 修改范围 | 仅新增本文件 `docs/reviews/T-032R6-rereview.md`；只读审查与 `/tmp` 临时探针，未改任何代码/测试/其他文档，未推送 |
| 结论 | **通过（可发布）** —— R11 修复设计成立：执行器对 `Page.screencastFrame` 先 Ack 再按 metadata（`pageScaleFactor` 1±0.01、`deviceWidth/deviceHeight` 与视口一致）与 JPEG SOF 实际宽高过滤异常帧，跳过帧不落盘/不回调/不推进序号/不污染去重与节流；实况页活动帧预加载后按期望视口尺寸（≤2%）拒绝异常图并保留现画面，`S.hasFrames` 改为实际显示时置位。**全量 `929 passed, 5 skipped`（退出码 0）**，T-069 三条新用例直跑 `3 passed`；新增 4 项非阻断观察/卫生项 N-08..N-11（无密钥/脱敏/部署门禁问题）。**T-070 真实运行复验记录在仓库中尚不存在**（已核对 `main..role/{tjqa,tjproduct,tjweb,tjcore,tjreport,tjbridge}` 均无新提交），本结论仅就代码/测试/夹具与 T-067 运行工件核对得出 |

## 1. 范围与方法

- 工作树/候选：`git status --short` 空；`HEAD` = `main` = `1ea940986abd5ab0d1fc0ac3871f665a73cfff96`；`git merge --ff-only main` → `Already up to date.`。
- 差异范围（`git diff --numstat 5f35f8f..1ea9409`）：
  - 运行时代码：`tapjury/web/executor.py`（+103）、`web/live/live.js`（+58/−23）。
  - 测试：`tests/web/test_web_executor.py`（+253）、`tests/web/test_live_page.py`（+90）、`tests/web/live_stub_server.py`（+152/−5）。
  - 文档：`docs/qa/T-067-final-b01-acceptance.md`（+251，新 QA 记录）、`docs/qa/T-064-final-r9-acceptance.md`（+2/−1，后续状态注记）、`docs/reviews/T-032R5-rereview.md`（+110，上轮复审）、`docs/web/live-b1-b4.md`（+47/−1）、`tapjury/web/README.md`（+16）、`web/live/README.md`（+14/−2）。
  - 未变：`tapjury/core/**`、`tapjury/web/serve*.py`/安全与隔离代码、`web/site/**`、`tests/report/**`、`tests/core/**`、`samples/**`、`docs/v2/**`（`git diff --stat 5f35f8f..1ea9409 -- samples/ docs/v2/ web/site/ tapjury/core/` 为空）。
- 代码审查（逐行）：`executor.py` 新增 `_jpeg_sof_dimensions`（`:555`）、`_screencast_metadata_reject_reason`（`:590`）、`_skip_screencast_frame`（`:1122`）与 `_save_screencast_frame`（`:1126`）/`_on_screencast_frame`（`:1103`）改动；`live.js` 新增 `frameExpectedViewport`（`:445`）/`frameImageMatchesViewport`（`:456`）/`rejectFramePreload`（`:1126`）与 `stashPendingActivity`（`:1013`）/`commitFrameDisplay`（`:955`）/`applyFrame`（`:1141`）改动。
- 探针（`/tmp` 临时脚本，未入库）：SOF 解析边界与真实样本/运行工件逐帧核对；metadata 类型/阈值矩阵；`_save_screencast_frame` 跳过语义与 malformed 载荷行为。
- 工件复核：读取 T-067 工作树（`../tjqa/.tapjury/t067/runs/r-20261222T135912Z-2e33`）的 R11 帧与事件（只读），确认 `f-000008/9/10.jpg` 的 SOF 均为 1280×800、事件 seq 78–81 顺序与 T-067 §12 O-01 一致。

## 2. T-069 执行器过滤复核（`tapjury/web/executor.py`）

### 2.1 代码结论

- **Ack 总发送**：`_on_screencast_frame`（`:1103-1118`）先对带 `sessionId` 的任意 dict 帧发送 `Page.screencastFrameAck`，之后才检查 `_on_frame is None` / `_closed` / `_cdp is not cdp`；`_save_screencast_frame` 内任何跳过/异常都发生在 Ack 之后，被过滤帧仍 Ack（新单测逐帧断言 Ack 列表）。
- **metadata 校验**（`:590-636`）：非 dict（缺失/`None`）兼容接受；dict 内字段“存在即严格校验”：
  - `pageScaleFactor` 存在且非 `None`：拒绝 `bool`（`isinstance(raw_scale, bool)`），其余尝试 `float()`；非有限值（NaN/inf）、不可转换（如 `"zoom"`）或 `abs(scale-1.0) > 0.01` → 返回 `page_scale_factor`。
  - `deviceWidth`/`deviceHeight` 存在且非 `None`：拒绝 bool、非有限/不可转换/`<=0`（`invalid_deviceWidth`/`invalid_deviceHeight`），与当前会话 `_viewport_w/_viewport_h`（`:1133-1134`，默认 1280×800）相差 `> 0.5` → 返回字段名。
  - `offsetTop`/`scrollOffsetX`/`scrollOffsetY` 不校验（滚动帧不误杀）；正常 Chrome metadata 形状（`_NORMAL_FRAME_META`）返回 `None`。
  - 缺失字段/`None`/空 dict 兼容接受（测试已覆盖）。
- **JPEG SOF 解析**（`:555-588`）：校验 `FFD8` 头；按 marker 段长度单遍扫描，处理 `FF` 填充字节、无长度独立 marker（`00/01/D8/D9/D0-D7`）；识别 `SOF0–SOF15` 但排除 `C4(DHT)/C8(JPG)/CC(DAC)`；从 `i+5:i+7`/`i+7:i+9` 读 height/width（大端），宽高 `<=0` 或不足 9 字节返回 `None`；遇 `DA(SOS)` 仍未找到 SOF 返回 `None`；`seg_len < 2` 返回 `None` 防死循环/越界；`i += 2 + seg_len` 跳过 APPn/DQT/DHT 等段。
  - 性能/边界：单遍 O(n)，真实帧 SOF 位于文件前几十至几百字节；最坏（无 SOF 的畸形数据）线性扫完整帧（~10–30 KB，≤5 fps），可忽略；无递归、无无界结构。
- **跳过语义**（`:1126-1150`）：metadata/SOF 过滤位于 base64 解码（在 metadata 检查之后，避免无谓解码）、去重、200ms 节流、400 帧上限、落盘与回调之前；跳过时只调用 `_skip_screencast_frame`（累计 `_frames_skipped` 与内部常量键的 `_frames_skipped_reasons`，键集合有界），不写文件、不回调、不改 `_frame_saved`/`_frame_last_bytes`/`_frame_last_saved_mono`。
- **正常帧行为不变**：去重（`raw == _frame_last_bytes`）、200ms（`SCREENCAST_MIN_INTERVAL_MS`）、400 帧上限（`SCREENCAST_MAX_FRAMES`）、安全路径校验（`frames_root`/`case_id`、`tmp`+`os.replace`）与回调顺序（先落盘后回调）逐行未改；仅新增预期视口取会话当前 `_viewport_w/_viewport_h`（视图切换后跟随）。
- **元数据缺失时的 SOF 兜底**：`dims is not None and dims != (expected_w, expected_h)` → 跳过 `jpeg_dimensions`；`dims is None` 时兼容接受（文档明示，见 §4 N-09）。

### 2.2 探针与测试证据

| 项 | 输入 | 结果 |
| --- | --- | --- |
| 真实样本 SOF | `samples/replay-demo` 29 帧 | 全部 `(1280, 800)` |
| T-067 运行工件 | `r-20261222T135912Z-2e33` 31 帧（含 R11 帧 `f-000009.jpg`，11,309 bytes） | 全部 `(1280, 800)`；`f-000008` 21,627 / `f-000010` 20,828 bytes |
| SOF 边界 | 正常/渐进 SOF2/APP0 前置/`FF` 填充/DHT 与 DAC 前置 | 均正确返回宽高（`1280×800` 或 `640×400`） |
| SOF 畸形 | 截断 SOF、仅 `FFD8 FFD9`、`FFD8`+垃圾、截断 APP 段、SOS 早于 SOF、零宽高、`seg_len=1`、非 JPEG | 全部 `None`（不崩溃） |
| metadata 拒绝 | `pageScaleFactor` 0.5 / 0.75 / 0.99 / 1.011 / 1.2、`"0.5"`、NaN、inf、`True` | 均 `page_scale_factor` |
| metadata 接受 | 1 / 1.005 / `"1.0"`、`None`、缺失、`{}`、仅滚动字段 | `None`（接受） |
| 设备尺寸 | `deviceWidth` 640/1024/1281/0/-1/NaN/`True`、`deviceHeight` 400/600 | 均拒绝（`deviceWidth`/`deviceHeight`/`invalid_*`）；1280.5 与 `"1280"` 接受 |
| 端到端跳过 | `pageScaleFactor` 0.5/0.75/1.2、device 640×400/1024/600、非法值、SOF 640×400（9 类）+ 缺失 metadata 的 640×400 | 全部 Ack、`frames==[]`、`_frame_saved==0`、`_frame_last_bytes is None`、`_frame_last_saved_mono==0.0`、无 frames 目录；随后正常 1280×800 首帧立即保存为 `f-000001.jpg`，跳过帧夹在中间不改变去重/节流/序号 |
| 缺失 metadata 兼容 | 无 metadata / `{}` / 仅滚动字段（1280×800） | 连续保存 `f-000001..3`，`_frames_skipped==0`；`_viewport_w/h` 改为 1024×768 后旧 1280×800 帧被跳过、新 1024×768 帧保存为 `f-000004` |
| malformed 载荷 | `FFD8`+垃圾（无 SOF，正常 metadata） | **被保存**（`dims is None` 兼容接受），`_frames_skipped==0`；非 `FFD8` 垃圾不保存；见 N-09 |
| 真实 Chrome 非回归 | `test_activity_frames_real_chrome_files_timing_and_static_dedupe`（静态页与动画页） | 采集真实活动帧且两处均断言 `_frames_skipped == 0`（`tests/web/test_web_executor.py:1503,1521`）——证明正常 Chrome screencast metadata/SOF 与 1280×800 视口一致、不误杀 |

- 新单测：`test_screencast_frame_metadata_filter_drops_bad_frames_unit`（`tests/web/test_web_executor.py:1705`）、`test_screencast_frame_missing_metadata_compatible_and_viewport_follows_session_unit`（`:1820`），直跑通过。
- 浮点边界说明：`pageScaleFactor=1.01` 因二进制浮点表示 `1.01-1.0 > 0.01` 被判拒绝（实际容差略小于 1.01）；正常 Chrome 为 1.0，测试用 0.995/1.005 通过、1.02 拒绝，不影响功能。

### 2.3 残余风险（R11 类异常是否仍可能漏过）

1. **同尺寸内容缩放 + metadata 缺失或伪造正常**：R11 帧本身是 1280×800 SOF（已核对 `f-000009.jpg`），SOF 过滤与 live.js 的 `naturalWidth/naturalHeight` 校验都挡不住“1280×800 画布内内容缩到半幅”。此时只能靠 metadata。若 metadata 缺失（兼容接受）或 Chrome 报告的 `pageScaleFactor/deviceWidth/deviceHeight` 恰为正常值却输出缩放内容，两层防线都会漏过。
   - 概率判断：正常 Chrome 的 `Page.screencastFrame` 恒带 metadata，真实 Chrome 用例确认 `_frames_skipped==0`；R11 发生在 T-067 的 31 帧中仅 1 帧，T-067 文档将其归因于瞬时 `pageScaleFactor`/设备尺寸异常，但**该帧的原始 metadata 未被 T-067 落盘记录**（executor 不记录 metadata，运行日志仅 5 行），故“metadata 当时确为异常值”是推断而非直接观测。
   - 影响上限：即使漏过，T-066 的 `MIN_ACTIVITY_DWELL_MS=500` 会使该帧最多显示约 500ms 后由同动作权威 observation 快照接替；T-067 人工/OCR 核对 R11 帧内容仍是动作后的正确新状态（仅渲染比例异常）。因此残余风险为**偶发短暂视觉比例异常（≤~500ms，随后自愈）**，不会导致持久错误结果。
   - 建议：T-070 真实运行复验时核对是否再现 R11 类帧（尤其 N-02 s5 同类点击）；必要时可把被跳过的原因/计数写入运行工件以便追溯（见 N-11）。
2. **未来视口超出 screencast 上限**：`_start_screencast` 固定 `maxWidth=1280/maxHeight=800`；当前执行器无运行时改视口动作（`_viewport_w/_viewport_h` 仅由 observe 探测值更新，启动视口固定 1280×800 `device_scale_factor=1`），若未来引入 >1280×800 视口动作，Chrome 会按上限缩放帧而被 SOF/尺寸过滤全部丢弃；当前不可达，仅记录。
3. **畸形 JPEG 无 SOF**：见 N-09；浏览器 `onerror` 不会显示，仅浪费帧序号/磁盘。

## 3. 实况页比例防御复核（`web/live/live.js`）

- **期望视口**（`:445-451`）：优先当前 `c.obs.viewport`，否则 `viewViewport(c)`（`view.viewport` → `obs.viewport` → frame 视图默认），再否则 `DEFAULT_FRAME_VIEWPORT` 1280×800；`normalizeViewport` 已保证正数并取整。
- **尺寸校验**（`:456-466`）：`naturalWidth/naturalHeight > 0` 且与期望视口各轴误差 `≤ max(1, vp*0.02)`；正常 1280×800 活动帧通过；640×400 被拒。
- **接入点**：
  - `applyFrame` 预加载 `onload`（`:1187-1196`）：不匹配 → `rejectFramePreload`；匹配 → `finishFramePreload`（含 in-flight 分支与 `stashPendingActivity({preloaded:true})`——后者此前刚经过同一校验）。
  - `stashPendingActivity` 预加载路径（`:1013-1070`，`onload` 在 `:1046`）：不匹配 → `failEntry()`（state=error，若正等待则回退折叠的 observation）；`onerror` 复用 `failEntry`。
- **拒绝语义**（`rejectFramePreload :1126-1137`）：保留当前画面（不清空、不 white-flash）；若当前仍是 open 快照且未显示 frame 视图，则回退显示已折叠 observation 快照；否则按 dwell 路径 `scheduleAuthorityReveal`；不推进 `frameCount`/`lastFrameSeq`/`c.frame`/`data-frame-*` 属性；不修改 `S.hasFrames`。
- **`S.hasFrames` 置位迁移**：`applyFrame` 中移除 `S.hasFrames = true`（`:1154` 仅保留未消费的 `c.hasFrames`），改在 `commitFrameDisplay` 实际显示帧时置位（`:979`）；拒绝/加载失败帧不把 `#snapshot-badge` 切为“活动画面”。回放模式仍由 `S.replayHasFrames` 驱动（`:3116,3191`），无帧运行/closed 占位/初始快照语义不变。
- **边界（N-10）**：静态 seek/回放以 `animate:false` 调用 `applyFrame`（`:1156-1162`）直接 `commitFrameDisplay(staticMode)`，不经过尺寸校验（`seekReplay :3185-3203` 经 `applyEvent(..., animate:false)`）。新运行的活动帧已被执行器过滤，样例 29 帧均 1280×800，不阻断；仅对 T-069 之前录制的历史运行静态 seek 时可能显示旧异常帧（回放播放路径 `animate:true` 会被拒）。
- **回归确认**：全量 929 passed 覆盖既有 R9/R2/R10/B1/B4、closed/占位、无帧运行、T-062/T-066 用例；新用例 `test_live_t069_mismatched_frame_dimensions_rejected_keep_previous_picture`（`tests/web/test_live_page.py:3408`，真实 Chrome）覆盖：首帧前 640×400 被拒（仍 `step-0000.png`、`data-frame-count` 为空/0、徽标“步骤快照”）→ 有效 1280×800 `f-000001.jpg` 正常显示（徽标“活动画面”）→ 已显示后 640×400 被拒（`src`/`data-frame-count=1`/`data-frame-ts`/徽标保持）→ 后续有效 `f-000002.jpg` 正常显示（count=2）且 0 page error。

## 4. T-067/T-064 文档、状态与脱敏

- **T-067 记录与 R11 关系**：`docs/qa/T-067-final-b01-acceptance.md:6` 结论“通过”针对其候选 `5f35f8f` 的 B-01/F-03 内容级复验；`§12 O-01`（`:231`）已如实记录 N-02 第 5 步 `f-000009.jpg`（11,309 bytes、约 0.47 倍缩放、显示 503ms 后快照接替），与 T-030R3 预验提出的 R11 为同一事件，证据与 `docs/web/live-b1-b4.md:186-230` 一致（seq 78–81、1280×800、11309 bytes）。关系清楚，但 T-067 文档尚无类似 T-064 的“已由 T-069 修复”后续状态注记（见 N-08，非阻断；`14ae434` 的合并提交信息已注明“后续 R11 由 T-069 处理”）。
- **T-064**：`docs/qa/T-064-final-r9-acceptance.md:6` 已加后续状态注记（F-03 由 T-066 修复、T-068/T-067 确认，结论以最新候选验收为准），准确。
- **T-070 真实运行复验**：仓库任何本地分支均不存在 T-070 文档/提交（`main..role/*` 全空）；本报告仅基于代码/测试/夹具与 T-067 工件核对。
- **路径/脱敏复扫**（跟踪文件 268 个）：
  - `817fa0a` 已将 T-067 文档 `cd` 命令改为 `~/orca/workspaces/TapJury/tjqa`；全仓非测试文本不再含本机用户主目录绝对路径。
  - 新增/改动文档与测试：无 `sk-` 真实密钥、无 Bearer 真实令牌、无私钥块、无邮箱、无本机绝对路径；涉及 GitHub 的 `jerrystark7` 仅为既有公开项目链接/组织名。
  - 全仓 `sk-*`/`Bearer` 命中仍仅为测试合成夹具（`sk-test-fake-*`、`sk-SECRET*`、`sk-tjcore-synthetic-*`、`sk-SUPERSECRETTOKEN…`、`Bearer tok-123` 等）与历史复审文本中的已标注合成值；`/Users/*` 仅测试夹具 `alice`。
  - `samples/replay-demo` 未变（65 文件、29 帧均 1280×800）；`live_stub_server.py` 的 1280×800/640×400 JPEG 为测试夹具且无外链。

## 5. 差异、回归、安全、性能与发布门禁

- **差异范围**：仅 `tapjury/web/executor.py` 与 `web/live/live.js` 两处运行时改动 + 测试 + 文档；`tapjury/core/**`、服务端/鉴权/隔离/公网模式、`web/site/**`、样例工件零改动；无新依赖。
- **安全/注入**：`executor.py` 新逻辑只读 CDP 帧数据，落盘路径沿用既有 `frames_root`/`case_id`/`resolve()` 校验；`live.js` 新代码无 `innerHTML`/`eval`/`insertAdjacentHTML`/动态 HTML，仅数值比较与属性赋值；解析器对恶意长度/截断有边界保护且不含用户可控键的无限增长（原因键为内部常量）。无新增外部请求或信息泄露面。
- **性能**：每帧一次 O(n) SOF 扫描（真实 SOF 在前部）+ 常数级 metadata 检查；≤5 fps；`live.js` 仅 `Image.onload` 后一次数值比较；无新增定时器/预加载。
- **部署检查项仍成立**：`docs/v2/cloud-plan.md` 未改，运行时代码未触及服务入口/反代/鉴权；上线仍须按 `docs/v2/cloud-plan.md:28` 由 nginx 覆盖 `Host`/`X-Forwarded-Proto https`/`X-Forwarded-Host`/`X-Real-IP`/`X-Forwarded-For`，仅开放 443 TLS，TapJury 仅 `--public --host 127.0.0.1 --port <私有端口>` 回环监听、不暴露 8790、保留上一 release 与 nginx 配置备份并按文档回滚；`/api/runs/<id>/events` 关闭 `proxy_buffering`、限制请求体/连接数、`TAPJURY_SESSION_SECRET` 0600 随机 64hex 且不注入开发者模型/SSH 凭据、上线后外部复验伪造/轮换限流头、私网/回环/元数据目标拒绝、跨会话隔离与回放只读。

## 6. 测试与工作树

- 全量：`TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → **`929 passed, 5 skipped in 352.45s (0:05:52)`**，无失败、无错误（`EXIT=0`；与任务预估 ~930 passed 差 1 为实际新增 3 条用例：926+3=929；5 项 skip 为既有 Jev/live 门控）。注：本轮运行时另一个 worktree（`role/tjqa`）同时跑了全量 pytest，耗时略长（352s vs 306s），但结果全绿无抖动。
- T-069 新用例直跑：`test_screencast_frame_metadata_filter_drops_bad_frames_unit`、`test_screencast_frame_missing_metadata_compatible_and_viewport_follows_session_unit`、`test_live_t069_mismatched_frame_dimensions_rejected_keep_previous_picture` → **`3 passed in 2.77s`**。
- 品牌基线：`shasum -a 256 -c docs/v2/brand-baseline.sha256` → 4/4 OK。
- 工作树：开始与结束 `git status --short` 为空；本报告仅本地提交于 `role/tjreview`，未推送。

## 7. 新发现问题（均非阻断）

| 编号 | 严重级别 | 类型/位置 | 现象与影响 | 建议 |
| --- | --- | --- | --- | --- |
| **N-08** | Nit（非阻断，文档状态） | `docs/qa/T-067-final-b01-acceptance.md:231` | T-067 候选 `5f35f8f` 的 O-01（N-02 s5 `f-000009.jpg` 缩放异常，503ms）即 T-030R3 的 R11，已由 T-069（`1ea9409`）修复，但 T-067 文档无类似 T-064 的后续状态注记；结论“通过”对 5f35f8f 的 B-01/F-03 范围仍成立，不影响发布 | 可选：在 T-067 §12 O-01 或文档头补一行“R11 已由 T-069 修复，最终以 T-070 复验为准” |
| **N-09** | Nit（非阻断，兼容边界） | `tapjury/web/executor.py:1147-1150`、`docs/web/live-b1-b4.md:200` | 以 `FFD8` 开头但无法解析 SOF 的畸形 JPEG（`dims is None`）按设计兼容接受并保存/回调（探针：`FFD8`+垃圾 → `f-000001.jpg`、`_frames_skipped==0`）；浏览器 `new Image()` 会 `onerror`，live.js 保留现画面，仅浪费帧序号/磁盘，不产生错误显示；无 `FFD8` 开头则直接不保存 | 可选（更严格）：对 `FFD8` 前缀且 SOF 解析失败视为损坏跳过；不影响当前发布 |
| **N-10** | Nit（非阻断，前端边界） | `web/live/live.js:1156-1162,3185-3203` | 静态 seek/回放（`animate:false`）直接 `commitFrameDisplay(staticMode)`，不经过 `frameImageMatchesViewport`，与回放播放路径（`animate:true` 会校验）不一致；仅影响 T-069 之前录制的历史运行静态 seek，新运行已被执行器过滤、样例 29 帧均正常 | 可选：静态路径同样校验尺寸（保留现画面或回退快照） |
| **N-11** | Minor（非阻断，可观测性） | `tapjury/web/executor.py:654-655,1122-1124` | `_frames_skipped`/`_frames_skipped_reasons` 仅存内存，未写入运行工件/事件/诊断；T-067 O-01 建议“runner 记录 screencast 帧异常缩放供查”，当前真实运行后无法从产物确认是否有帧被过滤（真实 Chrome 测试已保证正常为 0） | 可选：在 run 诊断/报告或日志记录按 case 汇总的 skipped 计数与原因，便于 T-070 复验与线上排查 |

补充：探针发现的 `pageScaleFactor=1.01` 浮点边界拒绝（实际容差 <1.01）记为边界说明，不单列编号。

## 8. 结论、未验证项与证据索引

**最终结论：通过（可发布）。**

- **R11 修复设计成立**：执行器两层过滤（metadata 严格字段校验 + JPEG SOF 实际宽高）在 Ack 之后、任何落盘/去重/节流/回调之前执行，跳过不污染正常帧状态（单测与探针逐项验证）；正常 Chrome 真实 screencast 帧仍保存为 1280×800 且 `_frames_skipped==0`；实况页比例防御保留现画面/回退快照、仅在真实显示时切“活动画面”徽标，正常 1280×800 帧与 R9/R2/R10/B1/B4/closed/无帧运行均无回归。**无阻断项**；残余风险限于“metadata 缺失或恰为正常值时同尺寸内容缩放”，属偶发 ≤~500ms 视觉异常且由 T-066 权威快照自愈，不阻断发布。
- **T-067/T-064 文档与脱敏**：T-067 通过结论限定于其候选且 O-01 已记录 R11 证据，关系清楚；仅缺后续状态注记（N-08）。路径清理与脱敏复扫 0 命中（无密钥/本机路径/真实令牌）；`samples/**` 未变。
- **发布门禁**：差异仅执行器过滤与实况前端防御，无服务端/鉴权/网络/依赖变化；`docs/v2/cloud-plan.md:28` 的 nginx 头覆盖、仅 443 TLS、不暴露 8790、回滚等检查项继续成立。
- **未验证项**：仓库中无 T-070 真实运行复验记录（真实三用户运行 + R11 未再现证据待 T-070 补充）；本轮未重新执行真实 DeepSeek 运行，仅运行真实 Chrome 自动化用例与真实 T-067 帧/事件工件核对；未在真实 nginx/HTTPS/云主机执行部署；真实 Jev/三宿主仍无凭据未测（沿用 5 项 skip）。

**证据索引**

- 工作树/候选：`git status --short` 空；`git rev-parse HEAD` = `git rev-parse main` = `1ea940986abd5ab0d1fc0ac3871f665a73cfff96`；`git merge --ff-only main` → `Already up to date.`；`git diff --stat 5f35f8f..1ea9409`（11 文件 +1096/−32）。
- 源码：`tapjury/web/executor.py:555-588,590-636,651-655,1103-1118,1122-1124,1126-1190`；`web/live/live.js:417,437-466,955-1008,1013-1070,1101-1120,1126-1137,1141-1197,3116,3185-3203,3191`。
- 测试：`tests/web/test_web_executor.py:1503,1521,1705,1820`；`tests/web/test_live_page.py:3408`；`tests/web/live_stub_server.py:44-186,336-349`。
- 文档：`docs/qa/T-067-final-b01-acceptance.md:6,231`；`docs/qa/T-064-final-r9-acceptance.md:6`；`docs/web/live-b1-b4.md:186-230`；`tapjury/web/README.md:216-230`；`web/live/README.md:146-153`；`docs/v2/cloud-plan.md:28`；`docs/reviews/T-032R5-rereview.md`。
- 测试输出：全量 `929 passed, 5 skipped in 352.45s (0:05:52)`（`EXIT=0`）；T-069 三条新用例 `3 passed in 2.77s`；品牌基线 4/4 OK。
- 探针输出（`/tmp` 临时脚本，未入库）：SOF 解析 15 类边界、metadata 19 类矩阵、端到端跳过/malformed 行为、`samples/replay-demo` 29 帧与 T-067 运行 31 帧（含 `f-000009.jpg`）SOF 全为 1280×800、T-067 事件 seq 76–84 顺序核对。
- 本报告文件：`docs/reviews/T-032R6-rereview.md`（`role/tjreview` 本地提交，未推送）。
