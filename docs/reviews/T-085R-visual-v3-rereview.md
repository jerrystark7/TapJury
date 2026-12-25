# T-085R 独立差异复审报告（视觉优化 v3 修复候选 `d0f005e`，T-086 / T-087）

| 项 | 值 |
| --- | --- |
| 任务编号 | T-089（TJReview 执行 worker） |
| 被审 SHA | `d0f005ebf2eb7a1a480156439e18c0e8da82c404`（`main`；`git rev-parse HEAD` = `git rev-parse main`；`git merge --ff-only main` → `Already up to date.`） |
| 复审来源 | T-085 复审（`docs/reviews/T-085-visual-v3-review.md`）对 `683a445` 判不通过：B-01 时间线秒级 `ts` 覆盖 `ts_ms`、B-02 390 下 N-03 无法再放大、B-03 搭建中 resize 几何错位；另 N-01..N-15 |
| 修复提交 | T-086 `aeaaafe`（`web/live/**`：B-01 + N-01/02/03/05/06/10/11/12/13）；T-087 `9a9e1f4`（`web/site/**`、`web/assets/tokens.css`：B-02/B-03 + N-04/07/08/14）；均合入 `d0f005e` |
| 审查工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`；开始与提交前 `git status --short` 为空） |
| 审查日期 | 2026-12-25 |
| 修改范围 | 仅新增本文件 `docs/reviews/T-085R-visual-v3-rereview.md`；只读审查与 `/tmp` 独立 Playwright 探针，未改任何代码/测试/其他文档，未推送 |
| 结论 | **通过（可发布）** —— B-01/B-02/B-03 均已关闭且无阻断残留；N-01/N-02/N-03/N-04/N-05/N-06/N-07/N-08/N-10/N-11/N-12/N-13 已修复，N-14 为部分修复（全局/报告页已达标，实况/模型设置面板自定义焦点环仍有 1px 环宽差异，非阻断），N-09/N-15 保持待 TJProduct 确认（非阻断）。全量 pytest `974 passed, 5 skipped in 516.66s (0:08:36)`；范围/品牌/无外部资源/无敏感字面量/静态部署门禁全部通过 |

## 1. 范围、方法与环境

- 工作树/候选：`git status --short` 空；`HEAD` = `main` = `d0f005ebf2eb7a1a480156439e18c0e8da82c404`；`git merge --ff-only main` 输出 `Already up to date.`。
- 差异范围（`git diff --stat 683a445..d0f005e`，14 文件 `+2111/−150`）：
  - 运行时静态资源：`web/live/live.js`（+232/−88）、`web/live/live.css`（+14/−10）、`web/live/README.md`（+73/−17）、`web/site/site.js`（+31/−16）、`web/site/site.css`（+40/−6）、`web/assets/tokens.css`（+9）。
  - 测试：`tests/web/test_live_v3.py`（+594/−4，仅 `Ev` 构造签名 4 行改写）、`tests/web/live_stub_server.py`（+30/−2）、`tests/web/test_live_page.py`（+8）、`tests/report/test_visual_v3.py`（+687，0 删除）、`tests/report/test_web_browser_smoke.py`（+9，仅等待条件）。
  - 文档：`docs/web/live-b1-b4.md`（+28/−7）、`docs/qa/T-084-visual-v3-acceptance.md`（+216，T-084 既有）、`docs/reviews/T-085-visual-v3-review.md`（+140，T-085 既有）。
- 范围复核：`git diff --name-only 683a445..d0f005e | grep -vE '^(web/assets/tokens\.css|web/site/|web/live/|tests/(report|web)/|docs/)'` 无输出；`web/report/**`、`web/assets/brand/**`、`web/site/index.html`、`web/site/model-settings.{js,css}`、`web/live/live.html`、`tapjury/**`、`samples/**` 均未改。
- 品牌基线：`shasum -a 256 -c docs/v2/brand-baseline.sha256` → **4/4 OK**。
- 方法：逐行阅读 `live.js`/`site.js`/`site.css`/`live.css`/`tokens.css` 全部差异，核对新增/改写的 19 项测试（18 项真实 Chrome + 1 项文档契约单测）；运行目标测试与全量 pytest；在 `/tmp` 用独立 Playwright 探针（真实本机 Google Chrome，未入库）复跑 B-01 真实样例与实况/回放/旧事件、B-02 390 交互与重播重置、B-03 三种 resize 与 3320ms 交接，以及 N-04/N-06/N-07/N-08/N-14 的计算样式与几何。未做人工录屏/截图视觉签收（T-080 §6 与真机验收仍需 TJProduct/QA 另行完成）。

## 2. B-01 复核（`web/live/live.js`）

### 2.1 修复实现核对

| 检查点 | 实现与位置 | 复核 |
| --- | --- | --- |
| 时间戳优先级 | `eventTimeMs()`（`live.js:217-227`）改为 `ev.ts_ms → d.ts_ms → parseTs(ev.ts)`，与 `site.js:1456-1463 eventTimeRaw` 一致 | 通过；探针 `ev.ts_ms` 同时压过 `data.ts_ms` 与整秒 `ts`，无 `ev.ts_ms` 时 `data.ts_ms` 压过 `ts`，旧事件无 `ts_ms` 时回退 `parseTs` |
| 实况锚点单调 | `applyEvent()`（`live.js:2128-2174`）：`applyCaseStarted/applyStatus/applyObservation/applyAction/applyVerdict` 全部返回布尔接受结果，`applyFrame` 以 `record` 为接受结果；仅 `accepted && Number.isFinite(evMs)` 时 `S.lastDisplayedMs = Math.max(old, evMs)`（`:2168-2173`） | 通过；迟到旧 observation/action/frame 被拒时不推进、不回退；已接受的旧时间 status 不回退；新帧/新 status 正常推进 |
| 回放锚点 | `timelineAnchorMs()`（`live.js:3517-3526`）回放取 `S.replayEvents[S.replayIndex]` 的 `eventTimeMs`；`seekReplay()`（`:4462-4478`）经 `resetDerived()` 清空 `S.lastDisplayedMs` 后重放至索引 | 通过；seek 108 → 51 锚点从 `1797943163559` 正确回到 `1797943142332`，不回退粘连 |
| 轨迹活动帧偏移 | `S.runStartedMs`（`live.js:447-448`）与 `S.runFinishedMs`（`:2161-2162`）；`renderTracePanel` 用 `runStartedMs`（`:3901`）与 `data.ts_ms → eventTimeMs`（`:3922-3932`）；`normalizeFrameEvent`（`:1087-1103`）取 `d.ts_ms` 否则 `eventTimeMs`，帧间间隔/陈旧判定同为毫秒 | 通过；真实样例 N-01 轨迹为 `活动帧 #1 · 采集 +3.44s · 间隔 0ms`、`#2 · 采集 +4.74s · 间隔 1300ms`（真值 `3438ms`/`1300ms`） |
| 命中/动作时刻 | `noteHit()`（`:1475-1499`）与 `applyAction` 的 `inFlight.evTsMs`（`:2076`）均改走 `eventTimeMs`；`finishInFlightAnimation` 传给 `noteHit` 的 `{ts_ms: inFlight.evTsMs}` 保留真实毫秒 | 通过；探针 `.window` 的 `dataset.hitTs` = 动作 `ts_ms`（base+5250），非整秒 |
| 时长显示 | `renderElapsed()`（`:3396-3412`）用 `runStartedMs/runFinishedMs`，回放取末事件 `eventTimeMs` | 通过（代码核对；旧 `ts` 仅作回退） |
| 测试补齐 | `tests/web/live_stub_server.py:212-259` `make_event()` 默认由 `ts` 补 `ts_ms`、支持显式 `ts_ms` 与 `include_ts_ms=False`；`test_live_v3.py:1352-1603` 新增真实样例/实况单调/时间戳优先级 3 项真实 Chrome；`test_live_page.py:1841-1848` stub 单测 | 通过；测试独立由 `samples/replay-demo/live/events.jsonl` 计算真值，未硬编码前端输出 |

### 2.2 独立探针证据

- **真实样例（`samples/replay-demo`，`/live/r-…-b13f?replay=1`）seek 索引 51（seq 52 status，`ts_ms=1797943142332`）**：
  - 三个用户 `.user-tl` 均为 `mode=time`、`data-anchor=1797943142332`（`N-01`/`N-02`/`N-03` 一致）。
  - 分段误差（相对按 `events.jsonl` 的 `ts_ms` 与 `moves` 跨度独立计算的真值；全部 ≤0.05pp，远优于 0.5pp 验收线）：

  | 项 | 真值起–止（%） | 探针最大偏差 | T-085 复审列值（≤0.5pp） |
  | --- | --- | --- | --- |
  | N-03 step1 fill | 19.25–22.22 | 0.003pp | 19.25–22.22 |
  | N-03 step2 click | 36.12–39.45 | 0.003pp | 36.12–39.45 |
  | N-03 step3 close_app | 52.63 | 0.003pp | 52.63 |
  | N-03 step4 open_app | 72.47 | 0.003pp | 72.47 |
  | N-01 step1 click | 20.45–23.88 | 0.003pp | 20.45–23.88 |
  | N-02 step1 fill | 74.97–77.80 | 0.003pp | 74.97–77.80 |

  - 同秒动作不再合并（N-03 open 72.47% 与 N-01 后续 62.77%/80.55% 分离；N-01 step4 位于 100%）；seek 至末尾 108（`run_finished ts_ms=1797943163559`）后回 seek 51，锚点与分段完全复现上述值。
- **实况（带 `ts_ms` 流）**：初始无动作时 `data-mode=latest`、`data-anchor=""`；动作 `ts=+5s, ts_ms=+5.250s` → 锚点 `base+5250`、动作段 `96.67%→100%`、`hitTs=base+5250`；observation `+6.400s` → 锚点 `base+6400`；迟到旧 step observation（`+9.5s`）与重复旧 action（`+4.0s`）被拒，锚点保持 `base+6400`；接受的活动帧 `+6.600s` 推进，陈旧帧（step 0，`+9.9s`）被拒保持 `base+6600`；status `+8.250s` 推进，其后接受但时间更早的 status（`+7.0s`）不回退。
- **旧事件兼容/优先级**：无 `ts_ms` 的旧 action 使用小数 ISO `ts`（`+3.250s`）得锚点 `base+3250`、段 `96.67%→100%`；带 `ts_ms` 的 action 即使 `ts` 与 `data.ts_ms` 不同也以 `ev.ts_ms` 为准（`+5000ms`）；无 `ev.ts_ms` 时 `data.ts_ms`（`+7200ms`）压过 `ts`（`+5000ms`）。
- **直播/回放/seek 均正确**；无控制台/页面错误。

### 2.3 非阻断项修复复核（T-086）

- **N-01（过去轨迹按页）**：`live.js:2678-2779` 以 owning observation 的 `app_state|url|title|viewport` 过滤非当前步轨迹，当前步完整路径保留；`c.view.kind==="frame"` 且尚未确认新页 observation 时保守不叠旧页轨迹。探针（step1 页 A → step2/3/4 页 B）打开轨迹后 A-01 仅叠 `["2","3"]`；新同页 step4 后更新为 `["2","3","4"]`，旧页 step1 不出现。
- **N-02（数字签键盘焦点）**：`live.js:3063-3075` 仅在 `idle && placement && tier !== "mini"` 时 `tabindex=0` 并移除 `aria-hidden`，否则 `-1` + `aria-hidden="true"` 且对已聚焦节点 `blur()`；模板默认 `tabindex="-1" aria-hidden="true"`（`:2306`）。探针：idle 可见 `{tab:0, aria:null}`，新动作后 `{tab:-1, aria:"true"}`；`tag-in-head`/mini/隐藏分支由 `test_v3_cursor_sign_keyboard_focus_only_when_idle_visible` 覆盖。
- **N-03（单调锚点）**：并入 B-01，见上。
- **N-05（令牌名）**：`live.css:17-18` 改为 `var(--action-hover, …)` / `var(--action-pressed, …)`；静态断言通过。
- **N-06（窗阴影）**：`live.css:459-500` 普通窗 `box-shadow: none`，仅 `.is-selected/.is-focused` 保留 `0 0 0 2px var(--lj-action)`。探针：选中窗 `rgb(32, 69, 245) 0px 0px 0px 2px`、其余窗 `none`；换位后选中环跟随（旧布局测试增强断言）。
- **N-10 / N-11（文档）**：`web/live/README.md` 与 `docs/web/live-b1-b4.md` 标注旧措辞已被 T-083 取代、`view.crop` 为“未来契约、当前暂未启用”；`test_v3_view_crop_documented_as_future_contract_unit` 校验。
- **N-12（缓存）**：`tagBoxSize`（`:1655-1663`）按 tier+文本缓存；`renderFeedback`（`:2781-2836`）按内容签名；`drawPastTrails`（`:2720-2779`）按布局/页面/`eventsRev` 签名；探针确认与既有测试：渲染另一 case 不重建 A-01 轨迹节点（节点同一性保持）。tier 在 767 断点由 big↔small、small↔mini 切换，缓存键随 tier 失效，无跨断点陈旧尺寸问题。
- **N-13（换位不移动 DOM）**：`ensureWindows()`（`:2411-2454`）改为 `style.order` + `data-slot`，不再 `insertBefore` 既有窗口；`live.css:398-404` 的 5 窗布局改用 `data-slot`；`test_v3_swap_does_not_restart_running_ripple_or_focus_animation` 验证换位时涟漪/焦点动画各只触发一次、窗口节点同一。其余布局（1/2/3/4/many/聚焦/移动端）均按 `order`/类选择器，未发现 `nth-child` 依赖窗口顺序（`focus-corners i:nth-child` 为角标内部，不受影响）。
- **残余非阻断观察（本轮新增说明，不阻断）**：`scheduleReplayNext()`（`live.js:4421-4448`）仍用 `parseTs(cur.ts)/parseTs(nxt.ts)`（整秒 `ts`）计算回放自动播放间隔（夹在 120–1200ms）。它只影响自动回放节奏的平滑度，不影响 6 秒时间线、锚点、分段、轨迹或命中时刻；后续可顺手改用 `eventTimeMs`。

## 3. B-02 复核（`web/site/site.js`）

### 3.1 修复实现核对

- `activateMobileWindow`（`site.js:5321-5341`）移除了 `if (caseId !== "N-01" && caseId !== "N-02") return;` 白名单；保留“搭建中（`state.demo.running`）或非样例模式不切换”、“已是 active 不重复切换”守卫；三窗均可进入 expanded 槽位（下窗位），并同步 `.mobile-thumb` 的 `aria-selected`。
- `prepareDemoWindows()`（`site.js:4246-4312`）在重播搭建/开始搭建时把 `data-mobile-active` 重置为 `N-03=true`、其余 `false`，并重置缩略条 `aria-selected`；`setModeDemo/finishDemo/renderSampleAt` 不调用任何 `.focus()`。启动页与样例加载/滚动均无自动抢焦点：探针初始 `document.activeElement` 为 `BODY`，重播搭建交接后 `focusIsWindow=false`；只有用户激活某窗时才 `win.focus({preventScroll:true})`（设计要求的“保留焦点”）。
- 展开入口 `button.window-expand[data-expand="N-0x"]` 的 click 冒泡到窗口 click（`a` 链接除外），同时窗口自身监听 `Enter/Space`（`:5344-5352`），触控点击为同一路径。

### 3.2 独立探针证据（真实 Chrome 390×844，`has_touch=True`，reduced-motion 定稿后 scrub=650 / N-03 step6）

- 初始：`active=N-03`、`activeElement=BODY`、`#mobile-thumbs` 隐藏、N-03 `16,594,358×188`、N-01/N-02 `174×120 @ y464`、N-03 `src=…/N-03/step-0006.png`、`scrub=650`。
- 逐路径验证（每次均核对 active、焦点、时间、step/src/name/slot/user/task、几何）：
  - 展开按钮：初始 N-03 → 点 N-01（active/focus=N-01，N-03/N-02 恢复小窗并有展开按钮）→ 点 N-03（active/focus=N-03，N-01/N-02 恢复 y464、174×120）——**T-085 B-02 回归路径通过**。
  - 点 N-03 窗头（`.window-head`）与窗体中心（鼠标点击中心坐标）：均切回 active/focus=N-03。
  - 键盘：聚焦可见的 N-03 展开按钮后按 `Enter` 与 `Space`：均切回 active/focus=N-03。
  - 触控：`touchscreen.tap` N-01 展开 → N-03 展开：均正确；另验证 N-02 可展开、再从 N-02 切回 N-03。
  - 所有切换：`#hero-demo data-sample-time=10750`、`scrub=650` 不变；三窗 `name/slot/user/step/src/task` 完全一致；激活窗 `expand=false`，其余 `true`。
- **重播搭建重置**（390×844，fake clock）：搭建 @1900ms 时 `active=N-03`；交接后 `demoState=sample`、`active=N-03`、缩略条 `aria-selected=[false,false,true]`、`focusIsWindow=false`；展开 N-01（active=N-01）后点“重播搭建”（`#demo-more` → `#demo-replay`）：立即回到 `active=N-03`、N-01/N-02 `data-mobile-active=false`、缩略条 `[false,false,true]`；推进到 3320ms 交接后仍 `active=N-03`、无自动焦点。

## 4. B-03 复核（`web/site/site.js`）

### 4.1 修复实现核对

- 新增 `resetDemoWindowGeometry()`（`site.js:4183-4191`）：清除 `.sample-window` 的内联 `left/top/width/height/transform`；三处复用：
  1. `setWindowsBuiltFinal()`（`:4193-4216`，交接定稿）；
  2. `prepareDemoWindows()`（`:4246-4312`，开始/重播搭建）；
  3. resize 处理器（`:5425-5444`）：搭建进行中先取 `elapsed = state.demo.elapsed || 0`，移除 `demo-building`、清空 `#sample-windows` 高度，调用 `resetDemoWindowGeometry()` 让 CSS grid 按新视口排版，再 `measureDemoGeometry()`、重设 grid 高度、恢复 `demo-building`、`applyDemoFrame(elapsed)`。
- 保留 `elapsed`、`state.demo.fired`（不重放已触发的环）、`data-build-started/build-edge/head-ready/dragging`；`applyDemoFrame` 按新 `geo` 重写所有窗口与指针/辅助线位置；交接仍走 `finishDemo(true)`，样例播放只启动一次。

### 4.2 独立探针证据（真实 Chrome + fake clock）

- **1440×900 @1900ms → 1280×800**（在 1900ms 记录后调用 `__mark()` 观察新增 `.demo-click-ring`）：
  - resize 后：`state=running`、`demoTime=1900`、`building=true`、`gridH=544px`、`layerHidden=false`、`ringsAdded=0`（未重放旧环）；三窗 `rect = (552,140,328×240) / (896,140,328×240) / (552,396,672×288)`（与要求逐项一致，误差 ≤1.5px 且全在视口内）；`started=true, built=false, edge=draft`；`N-01 task=新建笔记`、`N-02 task=连续编辑`、`N-01 taskTransform=translateY(6px)`；无样例图/样例指针（`sampleImgs=[null,null,null]`、`samplePointers=0`）；`c1` 为 `ibeam`、`rect.top = N-01.top + 18`、位于 N-01 头部水平范围，三指针 26×30。
  - 推进到 2100ms：仍 `running`、`demoTime=2100`、同一 1280 锚点、`ringsAdded=1`（仅为 2060ms 新触发的 c2-head 环，旧环未重放）；`taskTransform=translateY(5.88px)`。
  - 推进 1220ms 到 3320ms 并等待样例就绪：`state=sample`、`demoTime=3320`、`building=false`、`gridH=""`、`layerHidden=true`、`modeBadgeVisible=false`、`sampleTitleHidden=false`，三窗 `built=true, edge=final`、`rect` 为 1280 目标锚点、`N-03 task=保存后重开`、`sampleImgs=…/step-0000.png`、`demo-pointer` 全隐藏、`samplePointers=0`；样例播放为单一 1× 循环（连续 100ms 假时钟推进 scrub `+6.0 / +6.0`，期望 `6.0`；rAF 队列 3→2 不增长），无双重播放或重建。
- **1440×900 @1900ms → 390×844**：resize 后 `rect = (16,464,174×120) / (200,464,174×120) / (16,594,358×188)`、`gridH=318px`、`ringsAdded=0`、`N-01 task=新建笔记`、`taskTransform=translateY(6px)`、`c1.rel.top = N-01.top + 14`、三指针 18×20.8；2100ms 保持 390 锚点；3320ms 交接 `sample`、390 目标锚点、`N-03 task=保存后重开`、`step-0000.png`。
- **仅高度变化 1440×900 → 1440×820 @1900ms**：resize 后 `rect` 保持 `(632,164,360×260) / (1008,164,360×260) / (632,440,736×324)`、`gridH=600px`、`ringsAdded=0`、任务保留；2100ms/3320ms 交接正常。
- 旧用例 `test_v3_build_resize_during_drag_keeps_pointer_edge_alignment_real_chrome` 额外覆盖 1350ms 拖拽中 resize 到 1280×800 的指针/边线贴合（≤2px）、落点对齐线 D=1224 与后续 3320ms 交接。

## 5. 非阻断项状态表（N-01..N-15）

| 编号 | 状态 | 说明与证据 |
| --- | --- | --- |
| N-01 跨页过去轨迹 | **已修复** | `live.js:2678-2779`；探针跨页 `["2","3"]`→`["2","3","4"]`；既有验收测试 |
| N-02 数字签隐形焦点 | **已修复** | `live.js:3063-3075`；探针 idle `{tab:0,aria:null}` / 非 idle `{tab:-1,aria:"true"}`；新测试覆盖 tag-in-head/mini/390 |
| N-03 实况锚点回退 | **已修复** | 并入 B-01；`Math.max` 单调；探针拒绝迟到事件与接受旧时间事件均不回退 |
| N-04 200%/极窄重排 | **已修复** | `site.css:4040-4068`（<360 头部换行、标题 `min(36px,(100vw-48px)/6)`）、`:4070-4089`（<240 隐藏次要状态、单列卡片、`overflow-wrap:anywhere`）；探针 195×844/320×700/640×844/720×844 全部 `scrollWidth==innerWidth`，控件在视口内；补测 240/260/280/300/340/359/360/380 均无横向溢出（240–300 头部两行 81px，340+ 单行 56px）；195 下 status 隐藏、header 81px、标题 57.2px |
| N-05 令牌名 | **已修复** | `live.css:17-18`；静态断言 + 布局测试 |
| N-06 普通窗阴影 | **已修复** | `live.css:459-500`；探针选中窗 `2px` 深蓝环、其余 `none`；换位后环跟随 |
| N-07 指针描边/手机等比 | **已修复（规格）** | `site.js:293-315` 外 6/内 4；`site.css:3756,3760,4008,4013` 18×20.8；探针 1440 下 26×30、390 下 18×20.8、`viewBox 0 0 26 30`、`leftOff/topOff=0`。**非阻断观察**：`POINTER_PATH` 尖端在 `M0 0`（viewBox 原点）且 SVG `overflow:visible`，居中外描边 6 使墨迹向尖端/左侧外扩 3px（旧 4px 时为 2px），热点仍在 `(0,0)`；建议后续将路径内缩 3px 或平移 viewBox 使墨尖与热点重合（不影响功能与点击坐标） |
| N-08 双层缓动 | **已修复** | `site.js:3382` `shift = 6 * (1 - p)`；探针 2080–2330ms 指针/任务位移最大差 `0.000px`（旧约 1.83px） |
| N-09 搭建 `.sketch` 结果词 | **待 TJProduct 确认（非阻断）** | 本轮未改 `index.html` 示意与相关断言；T-084 QA 未列为阻断；保持“设计/QA 确认示意是否允许‘已保存’等结果词”的开放状态 |
| N-10 README 旧段落 | **已修复** | `web/live/README.md`、`docs/web/live-b1-b4.md` 标注 T-083 取代与当前措辞 |
| N-11 `view.crop` 契约 | **已修复（声明）** | 文档明确“未来契约、暂未启用”，`test_v3_view_crop_documented_as_future_contract_unit` |
| N-12 渲染缓存 | **已修复** | 标签尺寸、反馈签名、过去轨迹签名；探针/测试确认节点复用、无每帧重建 |
| N-13 换位重启动画 | **已修复** | `live.js:2411-2454` + `live.css:398-404`；测试确认换位不重挂 DOM、涟漪/焦点动画各一次 |
| N-14 焦点环统一 | **部分修复（非阻断残留）** | `tokens.css:351-364` 已把全局 `:focus-visible` 改为白间隔 2 + 外环 3，`body.report-page` 保持原环；探针官网 skip-link/brand 为 `rgb(255,255,255) 0 0 0 2px, rgb(32,69,245) 0 0 0 5px`，报告页仍为深环 2px + 白 4px。**残留**：`web/live/live.css:76` 同优先级且后加载，实况页仍为 `outline 2px solid rgb(32,69,245) + box-shadow white 0 0 0 4px`（探针实测），视觉上为 2px 环而非 3px；`web/site/model-settings.css:70-74,460-464` 亦保留自定义 2px outline + 4px halo。差异仅 1px 环宽、对比度/可见性不受影响，建议后续统一为 `0 0 0 2px halo, 0 0 0 5px ring` |
| N-15 布局/文案待确认 | **待 TJProduct 确认（非阻断）** | 桌面 Skill 问题/复测布局、390 `#url-help`、桌面关闭刻度文字未改；保持开放状态 |

## 6. 回归、差异、安全与发布门禁

- **差异逐文件复核**：`live.js` 仅涉及时间戳/接受返回值、缓存签名、页面过滤、数字签可聚焦、`ensureWindows` order/slot、`recordEvent`；`live.css` 仅令牌名、5 窗 slot 选择器、窗阴影；`site.js` 仅指针描边、N-08 曲线、`resetDemoWindowGeometry` 三处复用、移动端白名单移除与重播重置；`site.css` 仅 N-04 两段媒体查询与手机指针高度；`tokens.css` 仅全局/报告页焦点环拆分。未改 `tapjury/**`、`samples/**`、`web/report/**`、`web/site/index.html`、`model-settings.{js,css}`、`web/live/live.html`。
- **测试变更评估**：`test_visual_v3.py` 仅新增（0 删除）12 项真实 Chrome（390 三窗再放大、1280/390/1440×800 搭建中 resize、拖拽中 resize、N-04 四宽度、N-07 指针、N-08 曲线、N-14 焦点环与报告保持）；`test_live_v3.py` 仅新增 7 项（真实样例毫秒时间线/实况单调与迟到/时间戳优先级与旧事件/跨页轨迹/数字签键盘/换位动画/crop 文档）并对既有布局/身份测试补充 N-05/N-06/按压态等待断言；`test_live_page.py` 仅扩展 stub 单测；`test_web_browser_smoke.py` 仅把 360ms 循环里的脆性等待改为等待已启动 `.sketch` 可见；`live_stub_server.py` 默认补齐 `ts_ms`。无断言删弱，既有 R1/R2/R9/R10/R11/B1/B4/模型设置/报告页测试全绿（见 §7）。
- **安全/XSS**：新增行无 `innerHTML/outerHTML/insertAdjacentHTML/eval/new Function/document.write`；所有新增文本走 `textContent`/`createElementNS`，SVG 属性为数值/常量；`live.js` 既有静态 `WINDOW_TEMPLATE` 未扩大。新增行无外部 URL/CDN/字体/`@import`；无 `sk-`/`ghp_`/`AKIA`/私钥/`Bearer` 等敏感字面量（全 diff 新增行扫描 0 命中）。
- **性能/清理**：N-12 缓存减少每帧 DOM/布局读取；resize 重排仅清几何并重放，不重建窗口节点；演示/样例/回滚 rAF 与定时器清理路径未变，探针未见泄漏或重复播放。
- **发布门禁**：此次差异为纯静态前端（`web/*.css/js` 与测试/文档），无服务端路由/权限/SSE/隔离/nginx/systemd/证书/部署脚本变更，无新 API 或数据面变化；沿用既有 nginx/systemd/IP 证书/静态发布与回滚流程即可（部署 `web/` 静态资源，回滚即代码回退）。报告页外观由 `body.report-page` 作用域与既有测试/探针确认保持；品牌 4/4 原样。

## 7. 测试与工作树证据

- 全量（任务要求命令）：`TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → **`974 passed, 5 skipped in 516.66s (0:08:36)`**，退出码 0（收集 979 项，含 `tests/report`、`tests/web`、`tests/cli` 全部目录；5 项 skip 为既有 live/真实 Jev 凭据门控：`test_live_llm_minimal_text_smoke`、`test_live_planner_real_chrome_and_model_observe_only`、`test_live_jev_call_when_credentials_configured`、`tests/cli/test_e2e_pending.py` 2 项，无 Chrome 跳过）。
- 目标测试（真实 Chrome 视觉 v3 + 实况 v3/旧语义 + 静态资源）：`TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q tests/report/test_visual_v3.py tests/web/test_live_v3.py tests/report/test_web_assets_static.py tests/web/test_live_page.py` → **`103 passed in 179.66s (0:02:59)`**。
- 目标目录补充：`TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q tests/cli` → **`176 passed, 2 skipped in 34.97s`**（2 项 skip 为既有 `TAPJURY_LIVE_TESTS=1` 门控；全量已含 `tests/report`、`tests/web`、`tests/cli`）。
- 独立探针（`/tmp/t085r_live_probe.py`、`/tmp/t085r_site_probe.py`，未入库）：全部断言通过，输出要点见 §2.2/§3.2/§4.2 与 §5。
- 工作树：审查开始与提交前 `git status --short` 为空；提交前仅新增本文件；未推送。

## 8. 结论、残余说明与未验证项

**最终结论：通过（可发布）。** T-085 的三项阻断项均已实质修复并由代码审查、新增/既有自动化与独立真实 Chrome 探针共同确认：

1. **B-01 关闭**：`eventTimeMs` 优先 `ts_ms → data.ts_ms → parseTs(ts)`；真实样例 seek 51 锚点 `1797943142332`，N-03 step1–4、N-01 step1、N-02 step1 全部 ≤0.003pp 误差；实况锚点仅在事件被接受后单调推进，迟到/被拒不回退；轨迹活动帧偏移与命中时刻统一真实毫秒；旧无 `ts_ms` 事件兼容；回放/实况/seek 均正确。
2. **B-02 关闭**：390 下三窗均可原位放大，N-03→N-01→N-03 的按钮/窗头/中心/键盘/触控路径全部正确；时间、焦点、step/src/身份不变；重播搭建重置 active=N-03；无自动抢焦点。
3. **B-03 关闭**：搭建中 resize 先清内联几何再重测并在当前 elapsed 重放；1440→1280、1440→390、仅高度变化均得到目标锚点并正常交接 3320ms；进度/任务/触发环不丢不重放，样例单一 1× 播放。

**非阻断残留/建议**（均不阻断发布，建议后续迭代处理）：
- N-14 残留：实况 `web/live/live.css:76` 与模型设置面板 `web/site/model-settings.css:70-74,460-464` 仍为自定义 2px 外环 + 4px 白影，未统一到 `tokens.css` 的白间隔 2 + 外环 3（视觉 1px 环宽差异；建议统一）。
- N-07 观察：指针 SVG 路径尖端在 (0,0) 且 `overflow:visible`，6px 外描边使墨尖相对热点外扩 3px（旧 2px）；热点坐标不变，建议后续内缩路径。
- B-01 观察：回放自动播放间隔仍按整秒 `ts` 计算（`live.js:4421-4448`），不影响时间线/锚点/轨迹/命中，建议后续改用 `eventTimeMs`。
- N-09/N-15：仍待 TJProduct 确认（搭建 `.sketch` 结果词、Skill 三行/390 用量说明/桌面关闭刻度文字），本轮未改，非阻断。

**未验证/待补验收**：本报告做代码/测试/独立探针复核，未替代 T-080 §6 的人工视觉签收与真机验收（建议 QA/Product 对修复后的 390 真机触控/旋转、1440/1280/390 搭建关键帧与 15 秒真实并发实录做抽样复看；T-084 已有 683a445 的真实运行实录作为基线）。

**证据索引**：
- 候选/差异：`git rev-parse HEAD main` = `d0f005ebf2eb7a1a480156439e18c0e8da82c404`；`git diff --stat 683a445..d0f005e`；品牌 `docs/v2/brand-baseline.sha256`（4/4 OK）。
- T-085 原问题：`docs/reviews/T-085-visual-v3-review.md` §7。
- B-01 探针：真实样例 `samples/replay-demo/live/events.jsonl`（seek 51 anchor `1797943142332`；分段误差 0.003pp；轨迹 `+3.44s/+4.74s/1300ms`）；实况/旧事件/优先级探针输出见 §2.2。
- B-02 探针：390×844 active/focus/几何/时间与重播重置输出见 §3.2。
- B-03 探针：1280/390/1440×820 resize 几何、`ringsAdded=0`、`demoTime=1900→2100→3320`、交接与 1× 样例输出见 §4.2。
- 测试：目标 `103 passed in 179.66s`；`tests/cli` `176 passed, 2 skipped in 34.97s`；全量 `974 passed, 5 skipped in 516.66s (0:08:36)`。
