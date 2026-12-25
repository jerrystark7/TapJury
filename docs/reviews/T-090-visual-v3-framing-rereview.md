# T-092 独立差异复审报告（T-090 修复候选 `6b6f736`：V3-01 样例动作段取景锁定 + V3-02 计划模型文案）

| 项 | 值 |
| --- | --- |
| 任务编号 | T-092（TJReview 执行 worker） |
| 被审 SHA | `6b6f73618bdafcddd9751856fd334cc3df2f135b`（`main`；`git rev-parse HEAD` = `git rev-parse main`；`git merge --ff-only main` → `Already up to date.`） |
| 复审来源 | T-080 视觉验收 `docs/product/v2/visual-acceptance-v3.md`：V3-01 阻断（官网样例回放取景/变焦跳位）、V3-02 非阻断（计划预览模型文案）；设计依据 `docs/product/v2/design-optimization-v3.md` §3.1「样例取景按操作段固定…静止换段时可在 140 ms 内等比重取景」 |
| 修复提交 | T-090 `8da78bbe19a21a3686d0ae9eae98d952291e69ef`（仅 `web/site/site.js`、`tests/report/test_visual_v3.py`）；合入 `6b6f736`（parents `6881bdf` + `8da78bb`；`6881bdf..6b6f736` 与 `6881bdf..8da78bb` 的 diff 哈希一致，无额外改动） |
| 审查工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`；开始与提交前 `git status --short` 为空） |
| 审查日期 | 2026-12-25 |
| 修改范围 | 仅新增本文件 `docs/reviews/T-090-visual-v3-framing-rereview.md`；只读审查、T-090 `.tapjury/visual-t090/` 材料复核与 `/tmp` 独立真实 Chrome 探针（未入库）；未改任何代码/测试/其他文档，未推送 |
| 结论 | **通过（可发布）** —— V3-01 与 V3-02 均可关闭，无阻断残留。全量 `TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → `979 passed, 5 skipped in 412.66s (0:06:52)`（退出码 0）；差异范围/品牌 4/4/无外部资源/无真实密钥/XSS 静态前端门禁通过。非阻断建议见 §2.5、§3.4、§5 |

## 1. 范围、方法与环境

- 候选核对：`git rev-parse HEAD main` 均为 `6b6f73618bdafcddd9751856fd334cc3df2f135b`；工作树开始与提交前均干净。
- 差异范围（`git diff --stat 6881bdf..6b6f736`）：仅 2 文件 `+1180/−205` —— `web/site/site.js`（848 行变更）、`tests/report/test_visual_v3.py`（+537，0 删除）。`git diff --name-only 6881bdf..6b6f736 | grep -vE '^(web/site/site\.js|tests/report/test_visual_v3\.py)$'` 无输出；`web/site/index.html`、`web/site/site.css`、`web/assets/**`、`web/live/**`、`web/report/**`、`tapjury/**`、`samples/**` 均未改。
- 品牌基线：`shasum -a 256 -c docs/v2/brand-baseline.sha256` → **4/4 OK**（favicon / logo-mark / logo-mark-dark / logo）。
- 方法：
  1. 逐行阅读 `web/site/site.js` 全部差异（11 个 hunk）与 `tests/report/test_visual_v3.py` 新增 5 项测试；
  2. 用独立 Python 脚本从 `samples/replay-demo/live/events.jsonl` 与 T-090 `data/flow-samples-*.json` 重新推导 15 次交接、7 处标注、20 次换段、边距/落点/锁定与 R9，并核对 `data/analysis-*.json`、`handoffs-compare-*.json`、`compare-before-after.json`、`v302-plan-model.json`；
  3. 在 `/tmp/t092_probe.py` 用独立真实 Chrome（Playwright `channel="chrome"`，`headless=True`）对候选 `web/site/` + 只读样例跑三档 1× 连续回放（1440×900/1280×800/390×844），并做同刻 scrub 复现、390 换主窗、1024×768、720×450（1440@200% CSS 视口）、减弱动效、重播及录屏解码抽帧；
  4. 运行新增测试与全量 pytest（见 §4）；
  5. 人工查看 T-090 前后帧截图、390/1280 交接窗截图、V3-02 四态截图与录屏抽帧（非逐帧观看整段录屏）。

## 2. V3-01 复核（`web/site/site.js` 动作段取景锁定）

### 2.1 实现逐项核对

| 检查点 | 实现与位置 | 复核结论 |
| --- | --- | --- |
| 动作段构建 | `buildSampleStages()`（`site.js:2309-2391`）按每个真实 action 生成 `action` 段，起点为 `action.relT`；无动作观察帧生成 `static` 段（跳过首帧作为 `initial`，`start=0`）。`buildActionStageSpec()`（`:2244-2307`）汇总 `action.elementBox`、全部真实 `moves` 点与相邻中点、关联结果观察帧的 `elementBox/landing`、`action.landing/hit/focus`；`fill` 无 `elementBox` 时加入 `focus ±(32,14)` 反馈框；`click/select` 且未被抢先的 `hit` 加入涟漪点。中点只用于取景拟合，不写入 `moves`/指针路径 | 通过；stage 列表一次构建并缓存于 `entry._stages`；按 `start` 排序，动作段覆盖其全部结果观察帧 |
| 16 px 容差与取景框 | `computeSampleCrop()`（`:2417-2545`）：`SAMPLE_CROP.margin=16`（`:2166-2180`）；目标框/路径点/落点/箭尖/完整姓名（含 `flip-x/flip-y` 判定）/焦点框/涟漪圆（半径 19，手机 10，与 `site.css:1434-1446,3796-3801` 一致）逐项校核四边 16 px；指针图形（26×30 / 手机 18×20.8）保持在画幅内；最小可见宽 `max(480, 320×aspect)`；最多 32 次扩框迭代，`fitEps=0.25`；触及视口边缘仍无法满足时返回 `null` | 通过；`checkRect` 误差换算为源坐标扩边，坐标/边界公式一致；实测 7 处与全部 15 次交接盒边距最小 15.99 px（eps 内）、标签 22.77 px（7 处）/16.73 px（全部 15 次 390）、箭尖 23.19 px |
| 局部放不下 → 全图 | `sampleStageCrops()`（`:2561-2579`）对每个 stage 一次性计算 crop；`computeSampleCrop` 返回 `null` 时该 stage 用 `sampleFullCrop()`（`:2394-2415`）。stage 由时间轴解析，动作开始前即确定，不在命中/反馈/结果时切换 | 通过；720×450（1440@200% CSS 视口）下 N-02 第 3 步因 337×90 画幅所需局部宽超出 1280，整段 `cropMode=full`，落点/边距仍达标（§2.3） |
| 动作段锁定 | `resolveSampleCrop()`（`:2634-2694`）返回当前 stage crop；`applySampleCrop()`（`:2696-2725`）写入 `cropRegion/cropStage/cropLocked/cropTransition/...`；动作段 `cropLocked=1`，仅在换段插值期间 `cropLocked=0,cropTransition=1` | 通过；三档 1× 回放全部 15 次交接前后 `cropStage/cropRegion` 相同、`cropLocked=1`、`cropTransition=0`；全部移动/涟漪样本均为 `cropLocked=1,cropTransition=0,cropMode=target` |
| 静止换段与 140 ms | `sampleStageTransition()`（`:2582-2592`）：`prevStable=max(prev.start, prev.resultStableAt)`，动作段 `resultStableAt` 取到达、关联结果显示时刻与点击涟漪 700 ms 生命周期（`:2333-2340`）；`duration=min(140, next.start−prevStable)`；间隙 ≤0 不过渡。`resolveSampleCrop` 在 `[next.start−duration, next.start]` 内插值，边界严格开区间、首尾与前后 crop 连续 | 通过；三档各 20 个换段全部 `declared=140`、span 长 140.0 ms、无移动/涟漪/结果帧切换；`src` 在换段内无变化；观测墙钟最长 136.0/120.0/119.0 ms（样本 `t` 跨度 ≤134 ms，8–9 帧）；`N-03` 第 6→7 步换段 `10931.0-11071.0`、第 7→静态结果 `12948.5-13088.5` |
| 等比过渡与坐标映射 | `interpolateSampleCrop()`（`:2606-2646`）对 `canvasW`、`offsetX`、`offsetY` 线性插值，画布高度随底图比例，缩放等比无畸变；`sampleCropMapping()`（`:2594-2604`）与 `sampleFullCrop`/`applySampleCrop` 映射一致；指针、焦点、涟漪均为 `.frame-canvas` 内百分比定位（`positionSamplePointer`、`applySampleFeedback`），标签为指针子节点且翻转阈值改用 `SAMPLE_CROP.margin`（`:2101`），与 `computeSampleCrop` 的翻转公式逐项一致 | 通过；三档全部样本映射误差 ≤0.043 px、箭尖/目标误差 ≤0.014 px、落点源误差 ≤0.05 px，均远低于 2 px；箭尖、涟漪、标签、焦点与裁切实时同步 |
| 结果/命中/反馈瞬间换 crop | 动作段从 `relT` 覆盖到下一段开始；`refreshSampleRender` 仅在换段窗口改变 crop | 通过；15 次交接、移动帧、涟漪帧、段内结果帧均未发生裁切换；换段窗口内 `pMoving=0`、`ripples=0`、`src` 不变。**非阻断观察**：前一填充动作的焦点框在随后 6 次静止换段中仍显示，见 §2.5 |
| R9：真实 moves/时间/命中/结果顺序 | 差异未触及 `buildSampleModel`、`assignEventTimeline`、`normalizeMoves`、`sampleMoveAt`、`selectObservationAt`、`feedbackForTime`、`renderWindowObservation` 的提交顺序；`resolveSampleCrop` 只读时间轴 | 通过；探针复核移动中 0 次切步、首次结果图/涟漪出现均 ≥ 动作到达时刻（0–16 ms 帧对齐），无迟到或提前；移动样本源坐标均落在原始 `moves` 折线 1.5 px 内（无伪造中间点） |
| 缓存/性能/泄漏 | `entry._stages`、`runtime.cropCache`（键含画幅宽高、标签/指针尺寸、涟漪半径）、`state.sampleTagSizes/samplePointerSizes`（跨 767 px 断点重置）`prepareDemoWindows` 清空（`:4680-4710`）；每帧仅做键比较、stage 选择与样式/属性写入；无新增定时器或 DOM 节点扩张 | 通过；无逐帧重算取景；`ResizeObserver` 已有清理路径未变；未见泄漏或重复播放 |
| 边界（390/1280/1024/200%） | `sampleMetricsMobile()` 与 CSS `@media (max-width:767px)` 一致（`:2188-2196`）；390 换主窗触发帧尺寸变化后按新画幅重算；`sampleFrameSizes`/`cropCache` 按画幅失效 | 通过；390 换主窗/还原、1024×768、720×450 见 §2.3；无横向溢出或报错 |
| 重播/减弱动效/E09/E10/证据区/B-02/B-03 | `prepareDemoWindows` 新增清理 `cropStage/Locked/Transition/TransitionMs/TransitionSpan/Zoom`（`:4698-4710`）；重播调用同一路径；未改证据滚动/移动端窗口逻辑 | 通过；探针重播回 0 后三窗 `initial/full/locked=0`；减弱动效下初始 t=0、暂停可主动播放；全量既有视觉用例通过（§4） |
| XSS/外部资源 | 新增代码只用 `textContent`/`dataset`/数值计算，无 `innerHTML/eval/new Function/document.write`；无新增 URL/CDN/字体/@import | 通过（§4） |

### 2.2 T-090 材料独立重算与自洽性

我用 `events.jsonl` 与 `data/flow-samples-*.json` 独立重算（不依赖 T-090 的分析脚本），主要结果与 T-090 材料一致：

| 视口 | 样本数 / t 范围 | 交接数 | 15 次交接最大 Δwin | 7 处标注 Δwin 范围 | 最大投影残差 | 换段数 / 声明 / 观测墙钟最长 / 样本 t 跨度 | 换段内移动/涟漪 | 锁定动作段 | 7 处边距最小（箭尖/标签/盒） | 落点源误差 |
| --- | --- | ---: | ---: | --- | ---: | --- | --- | --- | --- | ---: |
| 1440×900 | 994 / 0–16536 ms | 15 | 0.493 px | 0.06–0.49 px | 0.070 px | 20 / 140 ms / 136.0 ms / 134 ms | 0 / 0 | 5/5/5 | 34.75 / 22.77 / 16.00 px | ≤0.05 px |
| 1280×800 | 994 / 0–16538 ms | 15 | 0.828 px | 0.04–0.59 px | 0.060 px | 20 / 140 ms / 120.0 ms / 117 ms | 0 / 0 | 5/5/5 | 34.92 / 48.33 / 15.99 px | ≤0.05 px |
| 390×844 | 994 / 0–16538 ms | 15 | 0.373 px | 0.00–0.37 px | 0.027 px | 20 / 140 ms / 119.0 ms / 117 ms | 0 / 0 | 5/5/5 | 23.19 / 24.84 / 16.00 px | ≤0.05 px |

- 7 处标注与小禾第 2/5 步、阿迅第 3/4 步、小岚第 2/6/7 步一一对应；`analysis-*.json` 的 `handoffs`、`flagged_handoffs`、`locked_stage_regions`、`transitions`、`page_errors=[]` 与独立重算逐项一致。
- 同刻前后对照（`handoffs-compare-{1440,1280,390}.json`）独立重算：
  - 修复前 7 处均发生裁切切换：1440 Δwin 56.46–131.67 px；1280 51.41–114.76 px；390 26.35–54.23 px。
  - 修复后 7 处均 `crop_region_unchanged=true`、`locked=1`、`transition=0`：1440 Δwin 0.28–5.49 px；1280 0.25–4.81 px；390 0.13–3.04 px（均为 `源位移×zoom`，残差分别 ≤0.04/0.022/0.016 px）。
  - **材料文案偏差（非阻断）**：T-090 `README.md` §1.1 把 1280/390 修复后同刻 Δwin 写成「0.11–1.44 / 0.08–0.43 px」，但同目录 `handoffs-compare-1280.json` / `-390.json` 的实际值为 **0.25–4.807 px / 0.126–3.043 px**（小岚第 7 步同刻源位移 6.159 px × 0.7812/0.4938）；其余数值（1440 表、1× 统计、边距、墙钟、落点误差）与数据一致。该偏差只是材料 README 摘要错误，底层数据与代码行为自洽。
- 前后材料来源可核验：`.tapjury/visual-t090/tmp/web-baseline/site/site.js` 的 SHA-256 `ca7d3e99…` = `git show 6881bdf:web/site/site.js`；候选 `web/site/site.js` SHA-256 `89e73a0a…` = `git show 6b6f736:web/site/site.js`；两提交间 HTML/CSS/样例未变，因此 before/after 对照为同 HTML/CSS/样例。注：`capture_compare.py:15-16` 用 `git show HEAD:web/site/site.js` 取基线，只在采集时 `HEAD=6881bdf` 成立；现在重跑会取到修复版，属于材料复现脚本的时点依赖（不影响已有数据）。
- 换段细节：三档 20 个换段全部 `declared=140`、`length=140.0`、`locked=0`、无移动/涟漪、`src` 在换段内不变、每段 8–9 帧；其中 6 段前一步为 `fill`（焦点框仍显示，见 §2.5）；2 段前后 crop 相同仅为元数据标记（N-02 第 1→2 步同框、N-03 末两静态帧全图→全图，无视觉变化）。
- 录屏与数据自洽：`.tapjury/visual-t090/recordings/homepage-flow-{1440,1280,390}.webm` 由 `capture_flow.py` 与 `flow-samples-*.json` 同次采集（文件时间 12:16–12:17）；真实 Chrome 解码元数据为 VP9、时长 27.76 / 27.72 / 27.80 s（= 3320 ms 搭建 + 16538 ms 样例 + 证据/修复/Skill/页尾滚动），分辨率 800×500 / 800×500 / 368×800（Playwright 未设 `record_video_size` 的等比缩放，宽高比与视口一致）。抽帧查看 1.5 s（搭建）、6/12.1/14.6/20 s（样例与证据）、24 s（修复/页尾）均非空且与 data 对应：12.1 s 三档均为阿迅第 2 步/小岚第 5 步、14.6 s 为阿迅第 4 步/小岚第 6 步，与 `flow-samples` 时间轴一致；390 末段为 P0 问题段，1440 末段为修复段。录屏抽帧仅用于自洽核查，未替代人工逐帧签收。

### 2.3 独立真实 Chrome 探针证据（`/tmp/t092_probe.py`）

**三档 1× 连续回放**（独立 rAF 采样，真实 Chrome 159；样例 16538 ms；`speed_slope` 为页面时间/墙钟回归斜率）：

| 视口 | 样本数 | 1× 斜率 | 15 次交接 | 最大 Δwin | 7 处 Δwin 范围 | 最大残差 | 0 违规 | 20 换段（墙钟/样本 t 最长，移动/涟漪/换段内 src 变化） | 6 焦点换段 | 7 处最小边距（箭尖/标签/盒） | 落点源误差 / 映射误差 |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- | --- |
| 1440 | 996 | 1.0000 | 15 | 0.910 px | 0.157–0.910 px | 0.062 px | 0 | 119.9 / 117 ms；0/0/0 | 6 | 34.75 / 22.77 / 16.00 px | ≤0.05 / ≤0.043 px |
| 1280 | 996 | 0.9999 | 15 | 1.673 px | 0.035–1.673 px | 0.056 px | 0 | 121.5 / 117 ms；0/0/0 | 6 | 34.92 / 48.23 / 15.99 px | ≤0.05 / ≤0.042 px |
| 390 | 993 | 1.0000 | 15 | 0.373 px | 0.064–0.373 px | 0.028 px | 0 | 117.7 / 117 ms；0/0/0 | 6 | 23.19 / 16.73 / 15.99 px | ≤0.05 / ≤0.027 px |

- 全部 15 次交接 `cropStage/cropRegion` 相同、`cropLocked=1`、`cropTransition=0`、`cropMode=target`；全部 `pMoving=1` 样本均为锁定目标取景且无切步；全部涟漪样本锁定；无 `ripples + transition` 共存；无移动中切步（R9）。三档全部 7 处与 15 处窗内位移均 <2 px（原 T-088 为 56–132 px），与 `源位移×zoom` 之差均 ≤0.062 px（帧对齐误差）。
- R9 结果时机：9 次 click/select 的首次涟漪与首张新步骤图均同时出现在到达后 0–16 ms 内（rAF 帧对齐；无提前），6 次 fill 首张结果图在到达后 2–16 ms 内；移动样本源坐标落在原始 `moves` 折线内（无伪造点）。
- 同刻 scrub 复现：对 `compare-before-after.json` 的 7 组时刻在三档复现，`cropRegion` 与 `handoffs-compare-*.json` **7/7 完全一致**，`source_delta/window_delta/pr` 差值均为 0.000（确认现有数据确由候选代码产生）。
- 边界探针：
  - 390 换主窗：N-02 帧 172×90 → 356×158，crop `270.44,303.13,714.11,373.66` → `266.99,319.59,721.01,320.00`，`locked=1`，边距 34.67/38.67/24.67 px，落点误差 0.025 px，无溢出、无报错；还原 N-03 第 7 步后同上，`t=11279` 保持不变。
  - 1024×768：N-02 第 3 步、N-03 第 7 步、N-01 第 2 步均 `cropMode=target`，最小盒边距 15.97 px，落点误差 ≤0.025 px，无溢出、无报错。
  - 720×450（1440@200% CSS 视口）：N-02 第 3 步窗格 337×90 时局部放不下（所需局部宽 >1280），整段 `cropMode=full`，箭尖/标签/盒边距 25.95/29.95/23.67 px、落点误差 0.025 px；N-03 第 7 步与 N-01 第 2 步为 target；无溢出、无报错。
  - 减弱动效（1440）：初始 `t=0`、按钮「继续」；主动播放 600 ms 后 `t=605`，报错为空（初始定稿与主动播放均可用）。
  - 重播：滚到末尾后点击主按钮重播，200 ms 后 `t=190`，三窗均回到 `initial/full/locked=0`，无残留 crop 数据、无报错。
- 录屏解码：三段均 `seekable=[0,duration]`、抽帧非黑非空；`/tmp/t092-probe-out/` 仅存探针抽帧与 `probe-results.json`（未入库）。探针页唯一的 console 404 来自探针本地视频服务器 favicon，与应用无关。

### 2.4 重点对照（12.08→12.12 s 与 14.56→14.60→14.64 s，1440）

| 帧 | 页面 t | 修复前 crop / 窗内指针 | 修复前 Δwin | 修复后 crop / zoom | 修复后窗内指针 | 修复后 Δwin（=源×zoom，残差） |
| --- | --- | --- | ---: | --- | --- | --- |
| 12-08 | 8732 | `364.31,166.00,871.37,540.35` / (50.23,165.55) | — | `369.48,319.59,516.04,320.00` / 0.6937 | (81.25,173.01) | — |
| 12-12 | 8749 | `266.70,437.24,480.00,297.65` / (163.56,98.53) | 131.67 | 同 12-08 / 0.6937 | (80.83,173.28) | **0.50**（0.72×0.6937，残差 0.001） |
| 14-56 | 11213 | `41.68,166.00,1238.32,482.51` / (289.76,222.30) | — | `216.87,319.59,821.26,320.00` / 0.8938 | (280.34,197.91) | — |
| 14-60 | 11246 | `0,0,1280,800`（整页）/ (313.79,202.36) | — | 同 14-56 / 0.8938 | (245.15,220.28) | — |
| 14-64 | 11279 | `248.16,478.81,480.00,187.03` / (363.70,138.47) | 81.08 | 同 14-56 / 0.8938 | (240.53,223.23) | **5.49**（6.16×0.8938，残差 0.018） |

- 我人工查看了 `screens/after/compare-1440-{12-08,12-12,14-56,14-60,14-64}-*.png`、`screens/before/compare-1440-14-60-11248-before.png`、390/1280 交接窗截图与录屏抽帧：12.08→12.12 保存按钮与箭头不再跳位，涟漪落点原地；14.56→14.64 全程保持同一局部特写，无整页回退；箭尖压在按钮上，结果「已保存」在命中后显示。与数据表一致。

### 2.5 V3-01 非阻断观察与建议

1. **前一填充动作的焦点框在静止换段中仍显示并可被裁切（非阻断）**：`feedbackForTime()`（`site.js:2010-2028`）在最新动作为 `fill` 且已到达时持续显示焦点框，直到下一动作开始；`buildSampleStages`（`:2333-2340`）的 `resultStableAt` 只计到达/结果/涟漪，未计焦点延续。因此 6 次 `fill → 下一动作` 的静止换段（N-01 4831–4971、5998–6138；N-02 6631–6771、8381–8521；N-03 2365–2505、10931–11071）中，前一焦点框随 140 ms 等比过渡移动；其中 4 次到下一步点击/保存的换段末被边缘裁切：1440 最大裁切 178.3/178.6/100.4/100.6 px，1280 147.7/148.0/79.3/79.6 px，390 32.4/32.2/64.5/67.8 px（N-01 第 2→3 步顶边距缩至 10.6 px）；随后在下一动作开始（如 N-03 11071）立即消失。该行为发生在结果已稳定后的静止间隙，无指针移动/涟漪、无结果帧切换，且为 140 ms 等比过渡，不构成跳位阻断；T-090 README §5 已披露「填充动作焦点框随后续静止换段等比调整」，但未量化裁切。建议后续在 `resultStableAt` 到达或过渡开始时隐藏/淡出旧焦点，或把前一焦点框纳入下一段取景（与设计 §4.2 焦点「清楚保持 420 ms 后降至 45%」对齐）。
2. **无视觉变化的换段标记（非阻断）**：`sampleStageTransition()` 未比较前后 crop；N-02 第 1→2 步（同为正文填充，crop 完全相同 `421.13,134.62,757.73,469.88` @1440 等）与 N-03 末两静态帧（`16398.0-16538.0`，全图→全图）仍标记 140 ms `cropTransition=1`，无视觉变化。建议映射相同时直接跳过过渡，减少元数据噪声。
3. **减弱动效下的主动播放（非阻断）**：`prefers-reduced-motion` 下 CSS 动画/过渡全关，但样例主动播放/拖动仍经过 JS 140 ms 插值（新增测试 2 在 `reduced_motion="reduce"` 下明确断言 `cropTransition=1`）。这是用户主动触发，且原实现会直接换 crop；若需严格遵循设计 §4.2「缩放、渐移全关」，可在 `prefersReducedMotion()` 时直接跳到下一取景。当前不阻断。
4. **材料文档/录屏说明（非阻断）**：§2.2 的 README 1280/390 数值偏差；录屏为 Playwright 默认缩放 800×500 / 368×800（非 T-080 的 1440×900 原尺寸）；全分辨率前后帧 PNG 已覆盖关键帧，若 QA 签收需要原尺寸视频，应在采集脚本补 `record_video_size`。
5. **测试增强建议（非阻断）**：新增测试已覆盖 15 次交接、7 处、换段 ≤140 ms、无移动/涟漪、R9、边距/落点，但未断言「换段窗口内 `src` 不变化」与「焦点框在换段中的边界」；本次探针/材料已人工确认换段内 `src` 无变化。后续可加断言防止回归。

## 3. V3-02 复核（计划预览拟用模型文案）

### 3.1 实现核对

- `modelConfigEntry()`（`site.js:674-696`）解析 `deepseek/jev` 的已选配置与模型名；`describeModelConfig()`（`:698-707`）由原「仅供应商名/空即未配置」改为返回实际名称（如 `DeepSeek · deepseek-reasoner`，含 Jev 为 `DeepSeek · <m> + Jev · <m>`），无有效配置返回空串；全仓仅计划行调用（无其他调用点受影响）。
- `describePlanModelValue()`（`:709-735`）支持字符串、数组、`{deepseek/jev}` 配置、`provider/model/model_name/name/id`；`planDeclaredModelLabel()`（`:737-767`）按 `plan` → `analysis` 的 `model/model_name/model_config/models/llm_model/planner_model/planning_model` 及 `preview/runtime` 嵌套读取，先于会话配置。
- `describePlanModel()`（`:769-782`）优先级：计划/分析自带字段 → 本会话已选模型（`readModelConfig()`，`getModelConfig()` 仅在 `isReady()` 时返回配置；回退 `state.lastModelConfig`）→ 已有计划且就绪 → `计划未注明模型` → 缺配置时才输出 `未配置 · 请先在“模型设置”中配置测试用户模型`。
- `updatePlanModeLine()`（`:784-789`）用 `textContent` 更新 `#plan-mode`；调用点为 `renderPlanPreview()`（`:1249`）与 `onModelSettingsChange()`（`:569`），后者保证同会话连接/断开后即时刷新。
- 门控/告知/权限行为未变：`startTest` 的就绪检查、`readModelConfig`、`analyze`/`runs` 请求体 `model_config`、`confirmRun` 的二次就绪校验与错误提示均未改；仅替换原 `renderPlanPreview` 内的一行文案。

### 3.2 四态证据（T-090 同会话真实 `model-settings.js`，1280×800）

| 场景 | 顶栏 | `#plan-mode` | 证据 | 复核 |
| --- | --- | --- | --- | --- |
| 同会话选择 `deepseek-reasoner` 并「本次会话使用」后规划 | 本次已就绪 | 执行位置：本地隔离 Chrome · 拟使用模型：DeepSeek · deepseek-reasoner | `data/v302-plan-model.json` `selected_model`；`screens/v302/plan-preview-1280-selected.png`（人工查看一致）；`analyze.model_config.deepseek.model=deepseek-reasoner`，正文无密钥；新测试同路径默认 `deepseek-chat` 通过并断言请求体与无占位密钥文本 | 通过 |
| 同会话随后断开模型 | 需处理 | 执行位置：本地隔离 Chrome · 拟使用模型：未配置 · 请先在“模型设置”中配置测试用户模型 | `missing_config_after_disconnect`；`plan-preview-1280-missing.png`（人工查看一致）；新测试同路径通过 | 通过 |
| 环境提供规划模型、会话无已选模型、计划无字段（`isReady=true, getModelConfig=()=>({deepseek:{}})`） | 本次已就绪 | 执行位置：本地隔离 Chrome · 拟使用模型：计划未注明模型 | `env_model_no_session_config`；`plan-preview-1280-plan-unnoted.png`（人工查看一致）；新测试断言不含「未配置」 | 通过 |
| 计划自带字段 `plan.model = deepseek-reasoner` | 本次已就绪 | 执行位置：本地隔离 Chrome · 拟使用模型：deepseek-reasoner | `plan_declared_model_field`；`plan-preview-1280-plan-field.png`；新测试通过 | 通过 |

- 真实后端 `Plan.to_dict()`（`tapjury/shared/models.py:294-302`）当前不含模型字段，因此线上当前环境模型 + 空会话配置会命中「计划未注明模型」，不再与顶栏「本次已就绪」矛盾；未来服务端在计划中补充模型字段时按字段原值/供应商名展示。
- 模型名/提供商来自计划或本会话配置，只显示 `model/name/id/provider`，不输出 `api_key`；全部经 `textContent` 写入，无 XSS；同会话上下文与占位密钥仅存在于本地桩请求体，材料 JSON 已脱敏、测试断言 `sk-t090-placeholder` 不出现在页面正文。

### 3.3 回归与安全

- 既有 `test_web_browser_smoke.py` 对 `#plan-mode` 的「本地隔离 Chrome / DeepSeek / 拟使用」断言与模型门控、计划预览、`confirmRun` 流程全部通过；全量 `tests/report` 通过（§4）。
- 新增测试 `test_v3_plan_preview_model_copy_matches_session_real_chrome`（`test_visual_v3.py:2247-2355`）覆盖四态，并断言同会话选择的模型进入 `/api/analyze` 请求体且不渲染明文密钥；独立复核通过。

## 4. 差异、测试、安全与发布门禁

- **差异范围**：见 §1；仅 `web/site/site.js` 与 `tests/report/test_visual_v3.py`。测试文件 +537 行、0 删除，无删弱既有断言；`site.js` 改动集中于 V3-02 文案与 V3-01 取景/过渡函数、`applyPointerFlip` 阈值、`prepareDemoWindows` 清理与调用接入；`moves`/时间线/事件顺序代码未改。
- **新增测试覆盖**（`git diff 6881bdf..6b6f736 -- tests/report/test_visual_v3.py`）：
  - `test_v3_sample_action_framing_locked_across_handoffs_and_stationary_reframes_real_chrome`（`:1980-2142`）：1440 1× 连续 rAF，`len(handoffs)==15`、7 处均在、锁定/同 stage/同 region、残差 ≤0.75、Δwin <50、目标/盒/标签 ≥15、映射 ≤1.5、落点 ≤2、每窗 5 个锁定段单 region、无移动中切步、所有换段静止/声明 ≤140/span ≤140/墙钟 ≤210、至少 12 个换段且含 N-03 `11071±1`。
  - `test_v3_sample_action_framing_handoffs_and_transitions_three_viewports_real_chrome`（`:2145-2244`，1440/1280/390 参数化）：逐处 scrub 7 处交接前后帧与三类静止换段（initial→action、action→action、action→static）。
  - `test_v3_plan_preview_model_copy_matches_session_real_chrome`（`:2247-2355`）：真实 `model-settings.js` 四态 + 请求体 + 无密钥渲染。
- **测试运行**：
  - 新增 5 项（3 参数化 + 1 连续 + 1 文案）：`TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q tests/report/test_visual_v3.py -k "action_framing or plan_preview_model_copy"` → **`5 passed, 22 deselected in 25.33s`**（退出码 0）。
  - 全量（任务要求命令）：`TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → **`979 passed, 5 skipped in 412.66s (0:06:52)`**，退出码 0（基线 974 passed, 5 skipped + 新增 5 项；5 项 skip 为既有 live/真实 Jev 凭据门控，与 T-089 基线一致；耗时受并行任务影响略高于 T-090 记录的 338 s）。
- **安全/XSS**：`site.js` 新增行无 `innerHTML/outerHTML/insertAdjacentHTML/eval/new Function/document.write`；文案全部 `textContent`；无新增外部 URL/CDN/字体/`@import`；`tests/report/test_web_assets_static.py` 全量通过。
- **敏感字面量**：`site.js` 新增行扫描 `sk-/ghp_/AKIA/Bearer/api_key/password/secret/token/私钥/本机路径` 等 **0 命中**；测试新增行唯一命中为 `test_visual_v3.py:2266` 的合成占位 `sk-t090-placeholder-not-a-real-key`（仅填入本地 UI、发往本地桩 `/api/models/test`，同文件 `:2286` 断言其不出现在页面正文；仓库既有测试已大量使用同类合成 `sk-...` 值），非真实密钥。
- **品牌/外部资源**：品牌 4/4 OK；页面/样式/脚本无外部资源（静态测试与人工扫描）。
- **发布门禁**：差异仅静态前端 `web/site/site.js` 与测试；无服务端/路由/权限/SSE/nginx/systemd/证书/部署脚本/数据面变更，无新 API；沿用既有静态发布、IP 证书、回滚即代码回退流程。V3-01/V3-02 均可在 T-080 复验中关闭。
- **工作树**：开始与提交前 `git status --short` 为空；提交仅新增本文件；未推送。

## 5. 最终结论与非阻断建议

**最终结论：通过（可发布）。** 候选 `6b6f73618bdafcddd9751856fd334cc3df2f135b` 可发布：

1. **V3-01 关闭**：官网三窗样例按动作段固定取景，16 px 容差与全图回退在动作开始前确定；仅静止换段 ≤140 ms 等比重取景；三档 1× 连续回放 15 次交接的最大窗内位移仅 0.91/1.67/0.37 px（1440/1280/390；原 7 处同刻 Δwin 由 26–132 px 降至 0.13–5.49 px，全部等于源位移×缩放，残差 ≤0.07 px），无移动/涟漪/结果/命中瞬间换 crop、无移动中切步；落点/映射误差 ≤0.05 px，满足 ≤2 px；R9 结果顺序与原始 moves/时间未改。
2. **V3-02 关闭**：计划预览显示实际已选模型 / 计划自带字段，计划无字段且会话就绪时写「计划未注明模型」，仅真正缺配置才提示配置；同会话四态截图、数据与真实 Chrome 测试一致，模型门控/告知/权限未变。
3. **发布门禁通过**：差异范围、品牌 4/4、无外部资源、无真实密钥/XSS、静态部署均通过；全量 `979 passed, 5 skipped`。

**非阻断建议/残留**（不阻断发布）：
- 前一填充动作的焦点框在 6 次静止换段中随 140 ms 等比过渡移动，其中 4 次（到下一步点击/保存）在换段末被边缘裁切最多 178.6/148.0/67.8 px（1440/1280/390），下一动作开始即消失；建议在结果稳定/过渡开始时隐藏或淡出旧焦点，或把前一焦点框纳入下一段取景。
- 2 个前后 crop 相同的换段（N-02 第 1→2 步、N-03 末两静态帧）仍标记 140 ms 过渡，无视觉影响；建议映射相同时跳过。
- 减弱动效下主动播放/拖动仍用 JS 140 ms 过渡（CSS 动画已关）；如需严格遵循 §4.2「缩放、渐移全关」可考虑直接跳转。
- T-090 材料 README §1.1 的 1280/390 同刻 Δwin 摘要与所引 JSON 不一致（实际 0.25–4.807 / 0.126–3.043 px）；录屏为 Playwright 默认缩放分辨率；`capture_compare.py` 基线取 `HEAD` 存在时点依赖（已有数据与 6881bdf 哈希一致）。
- 新增测试可补「换段内 `src` 不变」与「焦点在换段中的边界」断言。

**未验证/待补验收**：本报告做代码/数据/独立探针复核与截图/录屏抽帧查看，未替代 T-080 的人工 1× 逐段视觉签收与真机验收；建议 TJProduct/QA 按 T-080 复验方式复看三档录屏（尤其 N-03 保存前画面与上述 6 次填充后换段焦点表现）并附 V3-02 同会话截图说明。

## 6. 证据索引

- 候选/差异：`git rev-parse HEAD main` = `6b6f73618bdafcddd9751856fd334cc3df2f135b`；`git diff --stat 6881bdf..6b6f736`；`git show -s --format='%P' 6b6f736` = `6881bdf 8da78bb`；diff 哈希 `d2b9e1a6…`（`6881bdf..6b6f736` 与 `6881bdf..8da78bb` 相同）；品牌 `docs/v2/brand-baseline.sha256`（4/4 OK）。
- T-080/T-090 依据：`docs/product/v2/visual-acceptance-v3.md`、`docs/product/v2/design-optimization-v3.md` §3.1/§4.2；`.tapjury/visual-t090/README.md`、`data/analysis-{1440,1280,390}.json`、`data/flow-samples-*.json`、`data/compare-before-after.json`、`data/handoffs-compare-*.json`、`data/v302-plan-model.json`、`recordings/homepage-flow-*.webm`、`screens/before|after/v302`。
- 独立探针：`/tmp/t092_probe.py`（未入库）、结果 `/tmp/t092-probe-out/probe-results.json`、抽帧 `/tmp/t092-probe-out/homepage-flow-*.png`。
- 测试：新增测试 `5 passed, 22 deselected in 25.33s`；全量 `979 passed, 5 skipped in 412.66s (0:06:52)`。
