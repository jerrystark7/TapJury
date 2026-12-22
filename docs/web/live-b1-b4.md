# T-036：实况页时序（B1）与身份/判定（B4）

范围：`web/live/live.js`、`web/live/live.html`、`web/live/live.css`、
`tests/web/test_live_page.py`，配套更新 `web/live/README.md`。基线 `main`
`15694f855b40785d490d8a12ec79af96cc2c82e3`（合并时 main 已含 T-034/T-035）。

## B1 画面与指针时序

- `action(moves)` 到达：指针从 `moves[0]` 沿 `t_ms` 在**当前操作前帧**移动；
  窗口步数/画面保持上一 observation，`.win-action` 显示进行时说明（如
  “正在点击「保存」”）。动画期间同 step 的 `observation` 只进入
  `pendingObs`，不提前换帧。
- 到达 `hit`/`focus`：按 `(case_id, step)` 去重触发一次涟漪（click/select）或
  焦点框（fill），随后才预加载并切换新 `observation` 截图：先 `new Image()`
  `onload`，再替换 `.frame-img` 的 `src`；不提前清空/透明。`.frame-img`
  `data-frame-step` 只反映当前显示帧的 step（移动期间为上一帧 step）。
- `close_app`：以“应用已关闭”占位，不出现空白帧；`open_app` 保持占位直到新
  截图预加载完成再切换。
- 追赶/乱序：在途动画未完成时收到更高 step 的 `action`/`observation`，取消
  旧动画、旧涟漪与旧待切帧，跳过过期动作动画，直接跳到最新有效状态（最新帧 +
  最新真实落点）；过期旧 step 的动作/观察不覆盖新画面。迟到的重复同 step
  action 不再触发第二次涟漪或覆盖帧。
- 步骤快照/活动画面标识：`#snapshot-badge` 在“实时”/“回放”状态旁常驻显示
  “步骤快照”（连接重试/已结束同样保留；无实时事件的旧运行沿用原提示）；
  T-049 起收到真实 `frame` 事件后改显“活动画面”，仅无 frame 的运行/旧回放保留
  “步骤快照”，不补造中间帧。
- 回放：按事件时间推进，移动动画时长随回放倍速缩放，每 step 涟漪一次；seek
  使用静态状态（不补造动画）。

## B4 身份短名与判定状态

- 身份解析（`web/live/live.js::resolveIdentity`）：
  1. `run_started.users[].name` 含 `·`（或 `•`）时拆为 `short` / `role`；
  2. 否则按 `user_id` 映射品牌短名：`U1→小禾`、`U2→阿迅`、`U3→小岚`、
     `U4→阿简`、`U5→安安`；未知 `user_id` 用原 `name` 作短名；
     `role` 始终保留原 `name`。
  3. 窗头 `.win-name` 显示“短名 · 角色”（编号在 `.win-badge`，如 `01` +
     “小禾 · 新手”）；指针 `.cursor-tag` 只显示短名；底栏切换/停止、
     手机缩略条、轨迹标题同步使用短名。
  - **报告页请沿用同一映射**：`U1 小禾 / U2 阿迅 / U3 小岚 / U4 阿简 /
    U5 安安`，有 `·` 的原始 name 继续拆为短名+角色（TJReport 同步实现）。
- 终态与判定：
  - 操作者进入 `done`/`blocked`/`stopped`/`error` 而 `verdict` 未到时，窗头
    `.win-state` 统一显示“操作已停，正在核验”，不显示“受阻”/最终结论；
  - 收到 `verdict` 后 `.win-state` 显示“已结束”，`.win-verdict` 为唯一主结果
    徽标（`✓ 通过 PASS` / `✗ 失败 FAIL` / `⏸ 阻塞 BLOCKED` / `○ 未测 NOT_RUN`）；
  - 窗内不再显示“受阻”；操作停止原因只在轨迹抽屉事件中保留；顶部“阻塞”只按
    `verdict.result === "BLOCKED"` 计数，与最终徽标一致；真实 FAIL 保留为失败，
    操作停止不会改计为 BLOCKED。

## 验证

```bash
TAPJURY_HEADLESS=1 uv run pytest tests/web/test_live_page.py -q   # 20 passed（真实 Chrome）
TAPJURY_HEADLESS=1 uv run pytest tests/web -q                     # 全绿验收
```

新增真实 Chrome 用例：
`test_live_b1_moves_play_on_old_frame_then_preloaded_new_frame_no_blank`、
`test_live_b1_newer_step_cancels_inflight_animation_and_stale_overlay`、
`test_live_b1_close_open_placeholder_and_preloaded_return_no_blank`、
`test_live_b1_replay_with_moves_ripples_once_per_step`、
`test_live_b4_short_names_roles_terminal_status_and_verdict_states`。


## T-049 增补（R1/R2/R6/R7/N-17）

- R1 单次涟漪：`ensureWindows()` 仅在新增/乱序时 `insertBefore`，不重挂已有
  `.window`；避免每次 `renderAll` 重启仍在场 `.ripple` 的 CSS 动画。
- R2 活动画面：`frame` 事件预加载后替换 `.frame-img`，按帧间 `seq`/`ts_ms`
  与 step 丢弃乱序旧帧；T-062 起活动帧为主画面（见下节）；T-066（B-01）改为
  “先活动帧、停留 ≥ MIN_ACTIVITY_DWELL_MS（500ms）后同动作权威 observation
  快照接替”（见 T-066 增补）；`.window`/`.frame-img` 记录
  `data-frame-ts`、`data-frame-interval-ms`、`data-frame-display-latency-ms`、
  `data-last-hit-ts`；轨迹抽屉显示“活动帧 #n · 采集 +x.xxs · 间隔 Nms”。
- R6 聚焦右栏：`.win-name-short` 首行完整短名，`.win-name-role` 与任务编号
  换行；编号徽标保留。
- R7 停止文案：`done` 动作显示“操作结束”；BLOCKED 追加 `verdict.missing`
  （“未验证：…”）或判定原因，停止待核验显示真实停止原因，不编造。
- N-17：品牌短名查表用自有属性判断，`constructor`/`toString`/`__proto__`
  等未知 id 不读取原型属性。


## T-030R2 R9/R10 增补

- R9 结果晚于命中（T-062 更新 + T-066 B-01）：T-058 事件顺序 `action(moves)`
  → 动作期间 `frame` → `observation`。`applyFrame()` 在 `c.inFlight` 动画期间
  只把最新帧暂存为 `c.pendingActivity`（按 `seq`/采集 `ts_ms` 覆盖，可后台
  预加载但不替换可见 `<img>`）；`finishInFlightAnimation()` 在 `hit`/`focus`
  涟漪/焦点触发一次后，优先取 `pendingActivity`（该动作期间采集的最新活动帧）
  预加载切换（无白屏）并 `renderAll`，同动作 `pendingObs` 的步数/focus 元数据
  通过 `applyObservationMetadata` 并入；仅当无 `pendingActivity` 时才走
  `pendingObs` 步骤快照。T-066 起活动帧显示后至少停留
  `MIN_ACTIVITY_DWELL_MS`（500ms），同动作/不早于该帧的 open observation
  快照在停留到期后预加载接替（修复 B-01：动作期间采集的活动帧可能早于输入
  生效，永久保留会显示旧文字）；新 step 的 `action`/`observation`/`frame`
  到达、`finishObservationPreload` 的新 step 分支与 `cancelInFlightAnimation`
  同步清空 `pendingActivity` 与停留计时器，丢弃过期旧帧/暂存快照；时序属性在
  帧实际显示时计算。真实 Chrome 用例
  `test_live_r9_moves_hold_result_frames_until_hit_then_latest_frame_no_blank`、
  `test_live_r9_observation_during_action_does_not_displace_activity_frame`、
  `test_live_r9_frame_newer_than_observation_during_action_wins`、
  `test_live_r9_newer_step_discards_stale_held_frames_and_shows_latest`。
- R10 回放底栏去重：根因是 `resetDerived()` 只清空 `switchEls`/`stripEls`
  映射与窗口网格，未清空 `#user-switch`/`#mobile-strip` 容器子节点；seek/重播
  重建后新按钮追加到旧按钮之后。修复为重建时同步清空两容器，并在
  `renderUserSwitch()`/`renderMobileStrip()` 按 `case_id` 对账、移除未跟踪
  子节点；每名用户/窗口唯一按钮、至多一个高亮。真实 Chrome 用例
  `test_live_r10_replay_seek_keeps_single_user_button_per_window` 覆盖多次
  seek（7→79→116→7→结束）与重播。


## T-062 增补（F-01：真实 runner 顺序下活动帧为主画面）

- 背景：T-061 真实运行（T-058 顺序 `action → frames → observation`）下，
  observation 的 `seq` 恒大于同动作缓冲帧；T-059 命中后按 `seq` 比较取新导致
  总是选 `pendingObs` 快照、丢弃 `pendingActivity`，活动帧仅 4/29 出现且各
  1 ms；初始帧与 `open_app`/`done` 无移动动作帧被 observation 的高 `seq`
  判过期或覆盖。
- 命中后优先活动帧：`finishInFlightAnimation()` 在反馈后若存在
  `pendingActivity` → `releasePendingActivity` 预加载并在 rAF 提交最新活动
  帧；`pendingObs` 仅并入元数据（`applyObservationMetadata`），无
  `pendingActivity` 时才走 `pendingObs` 快照。
- 活动帧为主画面（已被 T-066 取代）：T-062 曾让 `commitObservationDisplay()`
  在显示过活动帧后对一切非 `closed` observation 只更新元数据、不切换 view；
  T-032R4 复审 B-01 证明这会在活动帧早于输入生效时永久显示旧文字，T-066
  已改为“活动帧停留 `MIN_ACTIVITY_DWELL_MS` 后由同动作权威 observation
  快照接替”（见下节）；`closed` 仍显示“应用已关闭”占位，`open_app` 后仍先
  显示新活动帧并按停留/接替规则处理；无 frame 的旧运行/回放保持步骤快照。
- 帧过期与初始/无移动动作帧：`frameIsStale()` 删除与 observation view `seq`
  的比较，只比较帧间 `seq`/采集 `ts_ms` 与 step；真实 frame 无 `step` 时按
  inFlight/lastAction 推断（`frameStepContext`）；非 inFlight 的 frame 正常预加载
  并显示，显示持续到被下一真实帧或关闭占位取代。
- 元数据与证据：`renderWindow()` 的帧视图 `data-frame-step` 跟随最新元数据
  `c.step`（observation 可更新步数而保留帧）；`data-frame-ts`/
  `data-frame-interval-ms`/`data-frame-display-latency-ms`/`data-frame-index`/
  `data-last-hit-ts` 在实际显示时写入；轨迹仍列出所有有效 frame 事件。
- 用例：新增
  `test_live_t062_real_runner_order_activity_frames_dwell_then_snapshot`
  （T-066 更新后的名称；真实顺序端到端 + 初始帧 + open_app/done + close 占位 +
  40ms DOM 采样占比/持续时长/帧序号/涟漪时序/轨迹）；更新 `test_live_r2_frame_events_*`、
  `test_live_r2_replay_advances_frames_*` 与 `test_live_r9_*` 中“observation
  覆盖活动帧”的旧断言为新语义。`TAPJURY_HEADLESS=1 uv run pytest
  tests/web/test_live_page.py -q` → 45 passed；`tests/web -q` → 152 passed,
  1 skipped。


## T-066 增补（B-01：先活动帧、可感知停留后权威 observation 快照接替）

- 背景：T-032R4 复审 B-01 指出 T-062 的 `observationKeepsActivityFrame()`
  在显示过活动帧后让一切非 closed observation 永不覆盖画面；真实 runner 在
  `act` 期间缓冲的活动帧可能早于输入生效（200ms 节流），固定样例 3/6 个
  fill 动作（N-01 第 2 步标题“出门清单”、N-02 第 2 步正文“周六去灵隐”、
  N-03 第 1 步正文“周六在北门集合”）命中/聚焦后一直显示旧画面，正确的
  observation 快照被丢弃。
- 新显示语义（`web/live/live.js`）：常量 `MIN_ACTIVITY_DWELL_MS = 500`
  （`window.__tjLiveTiming` 可读，直播与回放同值）。活动帧在命中/聚焦后
  仍优先提交（R9 不早于命中/涟漪，R2 真实活动帧可见）；`commitFrameDisplay()`
  记录 `activityShownAt` 并 `scheduleAuthorityReveal()` 安排停留到期计时器
  （`activityDwellTimer`/`activityDwellToken`）。
  `observationIsNewerThanFrame()` 只把 step 与事件 `seq` 均不早于当前活动帧
  的 open observation 视为权威结果；`presentObservation()` 在活动帧显示后
  同动作 observation 到达时先 `applyObservationMetadata()` 并入步数/focus
  元数据，等停留到期（或已过停留时长）后经 `queueObservationDisplay()`
  `new Image()` 预加载再原子切换（不清空旧图、无白屏）。停留期间新
  action/step、关闭、重置（`resetDerived` 清计时器）均取消计时器并丢弃过期
  暂存快照；`closed` 立即显示占位；无活动帧保持步骤快照；open→open 的
  `obsPageKey`（url/viewport）变化（N-04）提前接替（closed↔open 不停留提前）；
  观察快照后到达的更高 `seq`/step 真实活动帧正常显示并重新按停留/接替规则
  处理；迟到（`seq` 早于当前帧）observation 不回滚更新的帧。静态 seek/
  `animate=false` 立即显示权威快照（或该时刻最新帧），不启动停留计时器、
  不重触发涟漪。
- 用例：`test_live_t062_real_runner_order_activity_frames_dwell_then_snapshot`
  （真实 runner 顺序直播端到端 + 停留/接替 + 新 step 丢弃 step-0003 快照 +
  40ms 采样 + close/open_app/done/初始帧），
  `test_live_t066_real_sample_replay_fill_dwell_then_snapshot_content`
  （固定真实样例回放 N-01 第 2 步/N-02 第 2 步/N-03 第 1 步/N-01 第 4 步：
  活动帧停留 ≥dwell→对应真实 observation 快照，真实文件 1280×800 与像素
  签名区分旧/新内容、无白屏、填充无涟漪/点击单次涟漪），
  `test_live_t066_replay_seek_static_authority_snapshot_and_no_retrigger`，
  `test_live_t066_page_key_change_reveals_authority_snapshot_early`；
  `tests/web/live_stub_server.py` 增加可选 `sample_root` 以提供真实样例文件。
  既有 T-062/R2/R9 断言已更新为“停留后接替”语义。


## T-069 增补（T-030R3 R11：过滤缩放/错位 CDP screencast 活动帧）

- 背景：T-030R3 预验运行 `r-20261222T135912Z-2e33`（N-02 第 5 步点击
  「采购 茶叶」）中，`live/frames/N-02/f-000009.jpg`（1280×800，11309 bytes，
  明显小于相邻 ~21KB）页面内容被缩到左上约半幅，橙色指针与点击涟漪落在空白
  区域；该异常活动帧被实况显示约 503ms（10.40–10.80s 约 11 帧，10.84s 恢复），
  与正常 1280×800 的 `evidence/N-02/step-0005.png` 内容比例不一致（事件
  seq 78–81：action → frame f-000008 → frame f-000009 → observation）。
  根因是 Chrome `Page.screencastFrame` 的 `metadata.pageScaleFactor` 瞬时
  非 1（或 `deviceWidth/deviceHeight` 与视口不一致）导致该帧按缩放渲染。
- 执行器过滤（`tapjury/web/executor.py`）：`_on_screencast_frame()` 对所有帧
  先发送 `Page.screencastFrameAck`；`_save_screencast_frame()` 在保存/去重/
  节流/回调之前检查 `params["metadata"]`（dict 时）：
  - `pageScaleFactor` 存在时必须为有限数值且 `abs(v - 1.0) <= 0.01`，否则丢弃；
  - `deviceWidth`/`deviceHeight` 存在时必须为正有限数值且与当前会话视口
    `self._viewport_w × self._viewport_h`（默认 1280×800，±0.5px）一致，否则丢弃；
  - `offsetTop`/`scrollOffsetX`/`scrollOffsetY` 忽略（避免误杀滚动帧）；
  - metadata 或字段缺失/`None` 时兼容接受，但存在即严格校验；
  - 额外解析 JPEG SOF（SOF0–SOF15，排除 DHT/JPG/DAC）实际宽高，与视口不一致
    也丢弃（无法解析 SOF 时兼容接受）。
  被丢弃帧不写文件、不回调、不增加 `_frame_saved`，不更新
  `_frame_last_bytes`/`_frame_last_saved_mono`，并累计 `_frames_skipped` 与
  `_frames_skipped_reasons`；正常帧的去重/200ms 节流/400 帧上限/回调不变。
- 实况页防御（`web/live/live.js`）：活动帧 `new Image()` 预加载 `onload` 后
  校验 `naturalWidth/naturalHeight` 与期望视口（当前 open observation 视口，
  缺省 1280×800）误差 ≤2%（至少 1px）；不符则按加载失败处理
  （`rejectFramePreload()` 保留现画面/已折叠 observation 回退，不推进帧
  序号/计数/时序属性）；`S.hasFrames` 改为在 `commitFrameDisplay()` 实际
  显示帧时才置位。同尺寸但内容缩放的 R11 帧依赖执行器 metadata 过滤，不由
  前端尺寸校验兜底。
- 测试：`tests/web/test_web_executor.py` 新增
  `test_screencast_frame_metadata_filter_drops_bad_frames_unit` 与
  `test_screencast_frame_missing_metadata_compatible_and_viewport_follows_session_unit`
  （scale 0.5/0.75/1.2、deviceWidth/Height 640×400/1024/600、非法值、SOF
  640×400 丢弃且仍 Ack；缺失 metadata/空 dict/仅滚动字段兼容；跳过不污染
  序号/去重/节流，随后正常帧立即保存；视口跟随 `_viewport_w/_viewport_h`），
  并在真实 Chrome 活动帧用例断言正常采集 `_frames_skipped == 0`。
  `tests/web/test_live_page.py` 新增
  `test_live_t069_mismatched_frame_dimensions_rejected_keep_previous_picture`
  （640×400 帧被拒、原快照/原有效帧保留、计数/时序/徽标不变、随后有效帧
  正常显示）；`tests/web/live_stub_server.py` 将占位 JPEG 改为真实 1280×800
  （新增 `_SHOT_JPG_SMALL` 640×400 供 `small-*` 用例）。
  验收：`TAPJURY_HEADLESS=1 uv run pytest tests/web/test_web_executor.py -q`
  → 49 passed；`tests/web -q` → 155 passed, 1 skipped。
