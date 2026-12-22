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
- R2 活动画面：`frame` 事件预加载后替换 `.frame-img`，按 `seq`/`ts_ms` 丢弃
  乱序旧帧，观察快照与活动帧按最新事件切换；`.window`/`.frame-img` 记录
  `data-frame-ts`、`data-frame-interval-ms`、`data-frame-display-latency-ms`、
  `data-last-hit-ts`；轨迹抽屉显示“活动帧 #n · 采集 +x.xxs · 间隔 Nms”。
- R6 聚焦右栏：`.win-name-short` 首行完整短名，`.win-name-role` 与任务编号
  换行；编号徽标保留。
- R7 停止文案：`done` 动作显示“操作结束”；BLOCKED 追加 `verdict.missing`
  （“未验证：…”）或判定原因，停止待核验显示真实停止原因，不编造。
- N-17：品牌短名查表用自有属性判断，`constructor`/`toString`/`__proto__`
  等未知 id 不读取原型属性。


## T-030R2 R9/R10 增补

- R9 结果晚于命中：T-058 事件顺序 `action(moves)` → 动作期间 `frame` →
  `observation`。`applyFrame()` 在 `c.inFlight` 动画期间只把最新帧暂存为
  `c.pendingActivity`（按 `seq`/采集 `ts_ms` 覆盖，可后台预加载但不替换可见
  `<img>`）；`finishInFlightAnimation()` 在 `hit`/`focus` 涟漪/焦点触发一次后，
  按事件 `seq`（缺失时按到达先后）比较 `pendingObs` 与 `pendingActivity`，
  取更新者预加载后切换（无白屏）并 `renderAll`。新 step 的
  `action`/`observation`/`frame` 到达、`finishObservationPreload` 的新 step
  分支与 `cancelInFlightAnimation` 同步清空 `pendingActivity`，丢弃过期旧帧但
  让最新可信帧/快照继续显示；时序属性在帧实际显示时计算。真实 Chrome 用例
  `test_live_r9_moves_hold_result_frames_until_hit_then_latest_frame_no_blank`、
  `test_live_r9_observation_during_action_wins_over_held_frames_by_seq`、
  `test_live_r9_frame_newer_than_observation_during_action_wins`、
  `test_live_r9_newer_step_discards_stale_held_frames_and_shows_latest`。
- R10 回放底栏去重：根因是 `resetDerived()` 只清空 `switchEls`/`stripEls`
  映射与窗口网格，未清空 `#user-switch`/`#mobile-strip` 容器子节点；seek/重播
  重建后新按钮追加到旧按钮之后。修复为重建时同步清空两容器，并在
  `renderUserSwitch()`/`renderMobileStrip()` 按 `case_id` 对账、移除未跟踪
  子节点；每名用户/窗口唯一按钮、至多一个高亮。真实 Chrome 用例
  `test_live_r10_replay_seek_keeps_single_user_button_per_window` 覆盖多次
  seek（7→79→116→7→结束）与重播。
