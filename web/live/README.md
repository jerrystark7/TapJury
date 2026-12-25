# web/live — TapJury 多用户实况页（T-015）

原生 HTML/CSS/JS，无外链、无构建、无第三方脚本；所有文案 zh-CN。页面只消费
真实 live 事件（`<run_dir>/live/events.jsonl` 经本地 Web 服务 SSE）与真实
页面截图，不使用随机动画、假进度或预录内容。旧运行无 live 事件时只显示
“该运行没有实时事件记录（步骤快照）”。

## 文件与静态路由约定（给 `tapjury/server`）

| 文件 | 服务端路由 |
| --- | --- |
| `live.html` | `GET /live/<run_id>` |
| `live.css` | `GET /live/assets/live.css` |
| `live.js` | `GET /live/assets/live.js` |
| `/assets/tokens.css`（TJReport，可选） | `GET /assets/tokens.css`（缺失时 CSS 回退值生效） |
| `/assets/brand/favicon.svg`、`/assets/brand/logo-mark.svg`（TJReport） | `GET /assets/brand/*` |

`live.css` 通过 `var(--user-c1, #2651FA)` … `var(--user-c5, #F25298)` 引用身份色，
字色/线条色使用 `var(--user-cN-text, …)`、`var(--user-cN-line, …)`（v3 回退值：
`#FFFFFF/#24120A/#06271F/#FFFFFF/#22091C` 与 `#2045F5/#BD3810/#00725A/#6537BF/#9A2662`），
其余 v3 品牌色（`#F7FAFF/#FFFFFF/#EDF3FF`、`#121C38/#4C5A72/#5A6980`、
`#DAE2F0/#697996`、`#2045F5/#1837D1/#142B9F` 等）用内部 `--lj-*` 变量 +
回退值，不修改也不重复定义 `tokens.css` 的 tokens；TJReport 合并 v3 tokens 后自动沿用。

## 消费的 API

- `GET /api/runs/<id>`：读取 `source`、`status/pending`、`live.available`、
  `report_available`、`product`、`runtime`（T-041 F-02：`runtime.executor`
  缺省 `local-chrome`，`runtime.model_mode` 仅在实际调用有记录时为
  `deepseek` 或 `deepseek+jev`）；`source=="replay"` 自动进入回放模式，
  URL `?replay=1` 也强制回放模式。
- `GET /api/runs/<id>/events?since=<seq>`（SSE `event: live` /
  `event: closed` / `event: unavailable`）：按 `seq` 去重；断线后以
  `since=last_seq` 自动重连，不重复、不重启运行；回放模式先收集全部事件
  （`closed.last_seq` 之前不丢）再本地回放。
- `POST /api/runs/<id>/stop`，body `{"case_id": "<id>" | null}`：「停止此人」
  用当前选中用户的 `case_id`，「停止全部」用 `null`；失败显示“停止请求未送达，
  请重试（…）”，成功显示“已请求停止 …”（不把请求当作已停止）。
- 截图：`GET /runs/<id>/<evidence path>`（`evidence/<case>/step-XXXX.png`）。
- 活动画面（T-049，contracts-v3 §7）：`GET /runs/<id>/<frame path>`
  （`live/frames/<case>/f-XXXXXX.jpg`，执行器经 CDP `Page.startScreencast`
  采集的真实 Chrome 帧；同内容去重、节流约 5 fps、每会话上限 400 帧）。
  `frame` 事件形状 `{type:"frame", case_id, data:{path, ts_ms, step?}}`。

## 界面与行为

- **窗口集合 = 必测会话（F-02）**：窗口按 `run_started.cases` 中 `scope=="must"` 的
  `case_id` 建立（每窗 `data-case-id=<case_id>`，保留 `data-user-id=<user_id>`
  供身份显示），不再按 `run_started.users` 全量建窗。仅探索案例的用户（如笔记
  计划中只做 E-01 的 U4）不建窗；同一用户多个必测案例各占一窗且轨迹/停止按
  `case_id` 隔离；窗口按用户身份色（`color_index`）+ 编号 + 姓名显示，窗头带
  `case_id` 标签与案例目标。顶部 `已验证/计划/活跃/排队/已发现问题/阻塞` 全部
  按必测案例计算：`排队` = 尚未出现 `case_started` 的必测案例数，`活跃` = 已开始
  且未结束/未等待的必测案例数；探索案例不计入分母。
- 布局（T-083 T-080 v3 §4.1）：1440×900 边距 24、顶栏 68、窗区 y84、
  左窗 862、右列 514（间隔 16；右列两窗紧凑窗头 36 + 16:10 画幅约 512×320，
  间隔 12），底栏 64；1280×800 边距 20、顶栏 64、窗区 y76、左窗 780、
  右列 448（间隔 12，画幅约 446×279）、底栏 60；390×844 两行顶栏 ≤96，
  主窗 358（窗头 36/画幅 224/动作行 44），下方两小窗 174（头 32/画幅 109）
  间隙 10 三窗同屏；可点小窗或 390 缩略条**一次换位**切换主次（保持时间与
  身份，不自动进入聚焦）。1 窗居中；2 窗等宽；4 窗 2×2；5 窗首行 3 窗、
  次行 2 窗居中；821–1023 主窗在上其余并排；聚焦时主窗 + 其余窗口缩略列，
  主窗支持“原尺寸/适配画面”切换；窗口位置稳定，不因事件换位。
- 每窗：固定身份色编号徽标、`短名 · 角色`（聚焦右栏缩略窗新增
  `.win-name-short` / `.win-name-role`：首行保留编号与完整短名，角色与任务
  编号换行，T-030R R6；T-036 B4：`user.name` 含 `·` 时
  拆为短名+角色；否则按 `user_id` 映射品牌短名 `U1→小禾 / U2→阿迅 / U3→小岚 /
  U4→阿简 / U5→安安`，未知用原名，原 `name` 作为角色；品牌短名查表用自有
  属性判断，`constructor`/`toString`/`hasOwnProperty`/`__proto__` 等未知 id
  不读取原型属性（T-048 N-17）；窗头显示“编号 短名 · 角色”，
  指针姓名标签只显示短名；同一映射见 `docs/web/live-b1-b4.md` 供报告页沿用）、
  `case_id` 标签、状态文字、案例标题/目标、真实浏览器画面（`object-fit` 按
  视口比例居中留白，覆盖层用百分比坐标与视口严格对齐）、步数、最近真实动作/
  错误、判定结果（符号 + 文字）与轨迹按钮（轨迹抽屉只列该 `case_id` 的事件）。
- 状态与判定（T-036 B4；T-083 起 v3 更新）：操作者进入 `done/blocked/stopped/error` 但 `verdict`
  未到时，窗头状态固定显示“操作已停，正在核验”，**不**把受阻/停止当最终结论；
  收到 `verdict` 后过程状态隐藏、由 `win-verdict` 唯一主结果徽标
  `✓通过 PASS` / `✗失败 FAIL` / `⏸阻塞 BLOCKED` / `○未测 NOT_RUN` 替代（旧版
  “窗头显示‘已结束’”的表述已被 T-083 取代；“已结束/连接已关闭”仅用于 `#stream-chip`）；
  窗内不再显示
  “受阻”，操作停止原因只保留在轨迹抽屉与详情；顶部“阻塞”数只按 BLOCKED 判定
  计数（与最终徽标一致），真实 FAIL 仍计入已验证/问题，不改计阻塞。
- 光标与反馈（T-015 旧规格已由 T-083 增补取代）：只在动作事件带真实坐标时绘制；
  （旧版“约 220ms、8→28px 涟漪”与“细焦点框”已被文末 T-083 的 320ms /
  38·30·20px 命中环、外扩 3px 焦点框取代）；`focus` + `element_box` 框**只在当前 step 最近一次动作为
  `fill` 且带 `focus` 时显示**（F-04）——收到任何非 `fill` 的新动作（`click`/
  `wait`/`open_app`/`close_app`/`press_key`/`select`/`done`/`blocked` 等）立即清除
  旧焦点框，新 `fill` 替换为新字段框，同一案例更新的 `observation`（step 大于
  该 `fill` 的 step）也清除旧焦点；切页/关闭/视口变化同样清除旧指针与焦点。
  **T-023/T-036 真实毫秒轨迹与帧时序**：动作事件带 `moves: [[x,y,t_ms],…]`
  （执行器真实 CDP 鼠标移动采样、相对 ms；runner 已校验透传）时，按 `t_ms` 用
  `requestAnimationFrame` 在真实采样点间插值播放（`normalizeMoves`/
  `sampleMoveAt`/`startMoveAnimation`）。**指针先于结果（B1）**：移动期间保持
  上一张（操作前）帧与上一帧步数，`win-action` 显示“正在点击「保存」”类进行时
  动作说明；移动到 `hit`/`focus` 时才触发一次涟漪/焦点；同 step 的新
  `observation` 在动画期间只入队，动画结束后先用 `new Image()` 预加载 onload，
  再原子替换 `<img>` 的 `src`（不先清空/变透明）并切换展示帧。`data-frame-step`
  在 `.frame-img` 上只等于当前显示帧的 step。`close_app` 用“应用已关闭”占位；
  `open_app` 保持占位直到新图预加载完成。**过期动作不叠新帧**：若在途动画未完成
  就收到更新 step 的 `action`/`observation`，取消旧动画、旧涟漪与旧待切帧，跳过
  过期动作动画，直接跳到最新有效状态（最新帧 + 最新真实落点）；过期的旧 step
  动作/观察不会覆盖较新画面。**单次涟漪**：按 `(case_id, step)` 去重，重连/重复
  事件/回放每个 step 最多一次；回放按事件时间重放并按倍速缩放移动时长。
  **旧事件/回放无 `moves`**：只把光标静态放在真实 `hit`/已有 `focus` 落点，
  不编造任何中间点，旧点击仍在真实 `hit` 处涟漪。旧 `≤120ms 且 ≤32px` 阈值
  插值已删除。`scroll` 仍按真实坐标同步滚动指示。无动作时指针静止，窗内显示
  真实 `status.label`（如“正在判断下一步”）。
  **活动帧也等待命中（T-030R2 R9 + T-062 F-01 + T-066 B-01）**：T-058 后
  事件顺序为 `action(moves)` → 动作期间采集的 `frame` → `observation`。
  移动/聚焦动画进行中到达的活动帧不立即替换画面：`applyFrame()` 将最新帧
  暂存为 `pendingActivity`（按事件 `seq`/采集 `ts_ms` 覆盖旧值，可在后台
  `new Image()` 预加载但不改可见 `<img>`）；到达 `hit`/`focus` 并起一次
  涟漪/焦点后，动画完成时若存在 `pendingActivity` 就预加载并切换到该最新
  活动帧（无白屏）并 `renderAll`，同时把同动作 `pendingObs` 的步数/focus
  等元数据并入（`applyObservationMetadata`）；只有不存在 `pendingActivity`
  时才走 `pendingObs` 步骤快照路径。结果帧/快照都不会早于涟漪/焦点出现。
  新 step 的 `action`/`observation`/`frame` 到达时取消旧动画并同时丢弃旧
  step 的暂存帧/暂存快照与停留计时器（旧结果不叠到新画面；`frameIsStale`
  只按帧间 `seq`/采集 `ts_ms` 与 step 过期判断，不再拿 observation 的更大
  `seq` 判活动帧过期），随后显示新 step 的最新可信帧/快照；
  `finishObservationPreload`/`cancelInFlightAnimation`/关闭占位同样清理
  `pendingActivity` 与停留计时器。
  `data-frame-ts`/`data-frame-interval-ms`/`data-frame-display-latency-ms`/
  `data-last-hit-ts` 在帧实际显示时写入（延迟 = 实际显示时刻 − 采集
  `ts_ms`，包含等待动画的时间）。
- **步骤快照 / 活动画面标识（B1，T-049 R2）**：在“实时”/“回放”状态旁常驻
  第二枚 `#snapshot-badge`。运行收到真实 `frame` 事件后显示“活动画面”
  （`badge-activity`）；没有 `frame` 事件的运行/旧回放保留“步骤快照”标识，
  绝不补造中间帧。旧运行无实时事件时仍显示“步骤快照”提示。
- **活动画面与采集时序（T-049 R2 + T-062 F-01 + T-066 B-01）**：`frame`
  事件先 `new Image()` 预加载 `/runs/<run_id>/<path>`，成功后替换窗口 `<img>`
  （不清空、不闪白）；按帧间 `seq`、采集 `ts_ms` 与 step 忽略乱序旧帧。
  **先活动帧、再权威快照（T-066，修复 B-01）**：取消 T-062“显示过活动帧后
  非 closed observation 永不覆盖”的永久保留语义。活动帧显示后至少停留
  `MIN_ACTIVITY_DWELL_MS`（500ms，可经 `window.__tjLiveTiming` 读取；直播与
  回放同值），期间不切换；同动作/不早于该帧的 open `observation`（step 与
  事件 `seq` 均不早于当前活动帧）在停留到期后先预加载再切换为该权威步骤
  快照（不清空旧图、无白屏）；`app_state=="closed"` 仍立即显示“应用已关闭”
  占位（`open_app` 后先显示新活动帧、停留后再切 open 快照）；无 `frame` 的
  旧运行/回放保持原“步骤快照”行为。停留期间若新 step/新动作开始/关闭/重置，
  立即取消计时器并丢弃过期暂存快照；同一页面键（`obsPageKey` 的 open
  url/viewport）变化时（N-04）不等待停留，提前预加载切换权威快照（closed↔open
  不算页面键过期）。观察快照显示后到达的更新真实活动帧（更高事件 `seq`/step）
  仍正常显示并重新按停留/接替规则处理；事件 `seq` 早于当前帧的迟到
  observation 不回滚更新的帧。非 inFlight 的 `frame`（初始帧、`open_app`/
  `done` 等无移动动作期间采集帧）同样先预加载再显示，并先停留再切权威快照。
  静态回放拖动（seek/`animate=false`）直接显示该时刻的权威 observation 快照
  （或没有更新观察时的最新帧），不启动停留计时器、不补帧、不重触发涟漪。
  每窗在 `.window` 与当前 `.frame-img` 上记录
  `data-frame-ts`（采集 epoch ms）、`data-frame-interval-ms`（与上一显示帧
  间隔）、`data-frame-display-latency-ms`（显示时 `Date.now() - ts_ms`）、
  `data-frame-index`/`data-frame-count`/`data-frame-path` 与
  `data-last-hit-ts`/`data-hit-ts`（最近真实 `hit` 时间）；轨迹抽屉对每个
  已显示活动帧记录“活动帧 #n · 采集 +x.xxs · 间隔 Nms”并提供原图链接。
  回放模式按事件时间推进 `frame`；拖动进度条（seek）显示该时刻最近帧或
  步骤快照，不补帧。移动/点击流程保持 B1：移动期间显示真实当前画面、
  单次涟漪、预加载换帧无白屏。
  **异常活动帧过滤（T-069，修复 T-030R3 R11）**：活动帧预加载 `onload` 后
  校验 `naturalWidth/naturalHeight` 与期望视口（当前 open observation 视口，
  缺省 1280×800）误差 ≤2%（至少 1px）；明显不符（如 640×400/半幅缩放）的帧
  按加载失败处理（`rejectFramePreload()`）：保留当前画面、不推进帧序号/计数/
  时序属性、不把 `#snapshot-badge` 切为“活动画面”（`S.hasFrames` 在实际
  `commitFrameDisplay()` 显示帧时才置位），已有折叠 observation 时回退显示其
  快照。同尺寸但内容缩放的 R11 帧由执行器 metadata/SOF 过滤拦截（见
  `tapjury/web/README.md` 与 `docs/web/live-b1-b4.md` 的 T-069 增补）。
- **单次涟漪（T-030R R1；T-086 N-13 更新）**：`(case_id, step)` 去重之外，窗口
  顺序改由 CSS `order` + `data-slot` 表达，不再移动已有 `.window` DOM 节点
  （旧版 `insertBefore` 已移除）；用户换位、换帧、其他窗口更新、聚焦/缩放/
  布局变化都不会重起进行中的涟漪/焦点 CSS 动画。
- **操作结束措辞（T-030R R7）**：`done` 动作显示“操作结束”（不写“完成”），
  `blocked` 显示“操作已停”；BLOCKED 判定时在底栏追加 `verdict.missing`
  （“未验证：…”），缺失为空时显示判定原因，停止待核验时显示真实停止
  状态/reason，不编造验证内容。
- 顶部：产品/平台、回放徽标、连接状态（实时/已就绪/载入中…/正在重连 · 最后更新于 …/
  已结束/连接已关闭/步骤快照）、**实际运行模式与执行位置**（`#runtime-label`，带 `data-runtime`；
  只由 `GET /api/runs/<id>` 的 `runtime` 计算：`local-chrome` 显示
  `本地隔离 Chrome`，云/其他可读值显示 `隔离云浏览器` 或原值；`deepseek` →
  `DeepSeek`、`deepseek+jev` → `DeepSeek + Jev`，缺失/空/未知显示
  `模型模式未记录`，不从计划或 plan.json 推断，也不展示任何凭据；实时与回放
  模式都显示，meta 未返回/失败时保持“模型模式未记录”占位）、实际耗时、运行
  编号、本轮计划、活跃/排队/已验证/已发现问题/
  阻塞（全部由事件计算；计划未形成显示“正在规划”）、查看报告入口、减弱动效
  开关（同时尊重 `prefers-reduced-motion`，保留静态指针与静态命中环）。
- 底部控制栏：总览、用户切换、聚焦、轨迹（抽屉，带真实时间与真实快照链接，
  直播模式按钮为“返回实时”）、停止此人、停止全部；回放模式只显示播放/暂停、
  拖动条、进度与倍速（0.5×/1×/2×/4×），不显示停止控件。**用户按钮去重
  （T-030R2 R10）**：`resetDerived()` 重建回放/seek 状态时同步清空
  `#user-switch` 与 `#mobile-strip` 容器及其映射；`renderUserSwitch()` /
  `renderMobileStrip()` 按 `case_id` 对账并移除未跟踪子节点，保证每名参与者/
  窗口始终只有一个按钮、至多一个 `aria-pressed="true"` 高亮，拖动、回退、
  重播与结束后均只保留一组。
- 键盘：按钮可 Tab 到达，`Escape` 关闭轨迹抽屉/计划弹窗或退出聚焦；焦点
  可见；数字签仅在 idle 且可见（非 `.tag-in-head`、非 mini、非隐藏/减弱动效）时
  `tabindex=0`，其余 `tabindex=-1` 且 `aria-hidden=true`（T-086 N-02）；颜色之外
  始终有编号、姓名、状态/结果文字与符号。

## 测试

```bash
TAPJURY_HEADLESS=1 uv run pytest tests/web/test_live_page.py -q   # 真实 Chrome 无头
uv run pytest tests/web -q                                        # 默认有界面真实 Chrome
```

`tests/web/live_stub_server.py` 是测试用本地 stub（不进入生产），按契约形状
发送脚本化真实事件、SSE 断线/重连、`closed`、停止端点与真实 PNG 截图/1280×800 JPEG 活动帧；
`tests/web/test_live_page.py` 覆盖静态无外链检查、3/5 窗布局与聚焦/总览、
手机布局、坐标映射、涟漪、切页清指针、轨迹/计划、停止请求与失败重试、
`since` 重连去重、回放、减弱动效、旧运行提示；T-023 真实毫秒 `moves` 播放
（rAF 中间采样、末点=hit/focus、点击涟漪时序、旧事件静态、旧阈值删除）；
以及 T-021 F-02/F-04 回归：
3 must + 1 explore（U4 不成窗、排队=3）、同用户 2 个 must 各占一窗且动作/
轨迹/停止互不串窗、5 must→5 窗、fill→click/wait/新 observation 清焦点框、
`samples/replay-demo` 真实事件回放仍为 N-01/N-02/N-03 三窗且“回放”徽标正常；
T-036 B1/B4：真实 Chrome 下 `moves` 播放期间保持上一帧与 `data-frame-step`，
涟漪/焦点到达才出现、预加载切帧无空白 src、乱序新 step 取消旧动画与旧涟漪、
`close_app` 占位/`open_app` 预加载、回放每 step 单次涟漪、步骤快照徽标、
“新手/U1 → 小禾 · 新手”、blocked→FAIL/BLOCKED 状态与计数回归。

T-049：R1 单次涟漪（`animationstart`/节点计数跨重渲染、换帧、他窗事件、
聚焦/缩放/布局不变）；R2 活动画面（badge 切换、预加载无白屏、乱序旧帧
忽略、时序 DOM 属性、轨迹“活动帧 #n · 采集 +x.xxs · 间隔 Nms”、回放
frame 推进与 seek 不补帧、旧运行保留步骤快照）；R6 聚焦/缩放右栏完整
短名；R7 操作结束/未验证缺失；N-17 品牌短名自有属性；执行器真实 Chrome
`on_frame` 帧文件（FFD8）、去重、节流、上限、`open_app` 重启与回调异常
隔离。

T-030R2 R9/R10 回归：`test_live_r9_*` 在真实 Chrome 下验证动作动画期间
多帧活动帧只暂存不提前替换画面、hit 前图片/`data-frame-step` 保持操作前、
单次涟漪、动画结束后先显示最新活动帧并停留、停留到期后同动作
`observation` 快照预加载接替（无白屏）、观察事件早于帧事件时更新的帧胜出、
时序属性在实际显示时写入，以及新 step 取消旧动画时丢弃旧暂存帧并显示最新
状态；`test_live_r10_replay_seek_keeps_single_user_button_per_window`
用固定回放样例多次 seek/回退/重播/结束，断言底栏用户按钮恒为 3 个、无重复
且高亮 ≤1。
T-062 F-01 + T-066 B-01：
`test_live_t062_real_runner_order_activity_frames_dwell_then_snapshot`
按真实 runner 顺序（初始帧、`action(moves)` → 同动作多帧不同
`data.ts_ms` 的 `frame` → `observation` 突发，含 `fill` 焦点、`click`
单次涟漪、`open_app`/`done` 无移动动作帧、`close_app` 占位，以及停留期间
新 step 丢弃过期 `step-0003.png`）端到端验证活动帧在命中/聚焦后显示并停留
≥`MIN_ACTIVITY_DWELL_MS`、随后权威 observation 快照接替、40ms DOM 采样
既看到活动帧（可感知时长）也看到正确快照、`frameIndex` 递增、时序/last-hit
属性、无白屏、无重复涟漪、轨迹列出全部 frame 事件；
`test_live_t066_real_sample_replay_fill_dwell_then_snapshot_content`
用固定真实样例回放（内容可区分的真实样本帧/快照）验证 N-01 第 2 步
（出门清单）、N-02 第 2 步（周六去灵隐）、N-03 第 1 步（周六在北门集合）
与 N-01 第 4 步保存：聚焦/命中后先显示真实活动帧 ≥dwell、再显示对应
observation 快照（真实 1280×800 文件、像素签名与旧帧可区分、无白屏、
填充无涟漪/点击单次涟漪）；`test_live_t066_replay_seek_static_authority_snapshot_and_no_retrigger`
验证静态 seek 立即显示权威快照/最新帧且不启动停留计时器、不重触发涟漪；
`test_live_t066_page_key_change_reveals_authority_snapshot_early` 验证
open→open 页面键变化提前接替（N-04）。既有 R2/R9 用例已按 T-066
“先活动帧、dwell 后权威快照接替”语义更新。
T-069：`test_live_t069_mismatched_frame_dimensions_rejected_keep_previous_picture`
验证 640×400 活动帧被拒（当前快照/已显示有效帧保留、帧计数/时序/徽标不变），
随后有效 1280×800 帧正常显示；stub 占位 JPEG 改为真实 1280×800 并提供
`small-*` 640×400 变体。

## T-083 增补（T-080 v3 实况/回放视觉层）

- **顶栏**：整页只写一次“实况/回放”（`#stage-label` 与 `#replay-badge` 互斥，
  回放时 `#stream-chip` 为“已就绪”，不再重复“回放”）；`#runtime-label` 保持
  “实际模式：执行位置 · 模型”与 `data-runtime` 语义，新增：runtime 对象存在但
  `executor` 缺失/空/非法 → “执行位置未记录”；`runtime.location` 存在且为云端
  执行器时优先显示服务端位置；缺失 `runtime` 的旧样本仍按 `local-chrome` 兼容。
  点击 `#runtime-label` 展开 `#runtime-detail`（`title` 同步完整说明）。断线时
  `#stream-chip` 显示“正在重连 · 最后更新于 …”，保留最后可信画面、步骤与指针。
- **窗头**：墨色姓名前是深线色小箭头 + 序号（无彩色实底；移动姓名牌才有身份色
  实底），加任务名（`.win-goal`）、固定同宽来源标记 `.win-source`（实际可见活动帧
  才写“活动画面”，否则“步骤快照”，排队时不显示）与一处状态 `.win-state`
  （“等待下一步”=thinking/waiting、“操作中”（含 inFlight）、“浏览器已关闭”、
  “操作已停，正在核验”）。有 `verdict` 时过程状态隐藏、由 `.win-verdict` 徽标
  替代；FAIL 显示“看问题”、BLOCKED 显示“看缺少的证据”（`.win-verdict-link`，
  点击打开该窗轨迹抽屉）。排队位（未 `case_started`）只显示任务名与“等待空位”
  （`.is-queued`、占位“等待空位 / 排队中，尚未开始”，不显示来源/动作行/指针）。
  主窗窗脚保留步骤 + 当前动作 + 时间 + 判定 + 轨迹入口 + 最多两条可见反馈
  （`.win-feedback`）；右列/小窗/聚焦右栏/手机次窗为紧凑窗头（步骤+动作在窗头，
  无独立动作行，保持 16:10 画幅），聚焦右栏仍保留完整短名 + 角色换行（R6）。
- **箭头三档**：`data-arrow-size="big|small|mini"` 对应 26/22/16px：
  主/总览窗 big（1440/1280 左主窗、1/2 窗居中等），右列/4–5 人总览/聚焦右栏/
  手机主窗 small，手机次窗 mini。SVG 双路径：身份色填充 + `.arrow-body` 白色内
  描边（`stroke-width` 4/3/2px = 2/1.5/1px 每侧）+ `.arrow-dark` 深墨 `#121C38`
  外描边（6/5/4px = 再外扩 1px），`drop-shadow(0 2px 4px #121C3840)`；热点为尖端
  （`.cursor` 左上角即映射落点），移动不旋转。点击/选择命中时 `.is-press` 70ms
  缩至 92%（`transform-origin: 0 0`）再 110ms 回正。
- **姓名牌**：`.cursor-tag` 身份色底 + 配对字色，13/18（big）或 12/16（small/mini），
  内边距 7/3，距尖端右 14 下 16（窄窗右 10 下 12）。按右下→右上→左下→左上
  依次避开 `element_box` / 焦点插入点 / 窗缘 6px；四象限都被目标框挡住时外推到
  目标框外侧，仍放不下则加 `.tag-in-head`（浮签透明，姓名留在窗头）。方向按
  `step|ts|短名` 锁定并随尖端移动，仅在越界或压到目标框时重选。停止 700ms 后
  `.is-idle`：姓名牌收成同色数字签 `.cursor-sign`（`01`…，`title`/`aria-label`
  含全名，悬停/聚焦加 `.is-peek` 显示全名；**仅 idle 且可见**时 `tabindex=0` 可 Tab
  聚焦，非 idle、`.tag-in-head`、mini 或被隐藏时为 `tabindex=-1` + `aria-hidden=true`，
  T-086 N-02）。手机次窗不显示浮签。
- **动态短尾**：`.trail-svg > .trail-path` 仅由当前动作连续有效 `moves` 采样
  生成（不连上一动作终点、无惯性/粒子/等待漂移）：取最近 160ms，按 CSS 长度
  上限 80/52/28px（big/small/mini）自箭端回溯裁剪，沿采样折线画渐细带（箭端
  3px → 尾端 0），渐变不透明度 46% → 20% → 0；停住后 160ms 线性消隐；新动作/
  切页/seek/关闭/取消立即清空。
- **命中环**：`.ripple` 圆心=真实 `hit`，直径 38/30/20px，深线色 2px + 白衬 1px，
  320ms `cubic-bezier(.16,1,.3,1)`，不透明度 84%→0；按 `(case_id, step)` 去重，
  换帧/其他用户更新/重连/布局重绘不重播（DOM 保持不重挂，R1）。DOM 节点在动画
  结束后保留至约 920ms 再移除（透明，不影响视觉，避免自动化轮询漏帧）。
- **焦点框**：真实 `fill` 的 `focus`/`element_box` 外扩 3px，深线色 2px + 白衬
  1px，圆角 = 目标圆角（`element_box.radius`，缺省 4）+3 且最大 10；进入 100ms、
  保持 420ms、之后降至 45%，失焦/切页/新动作/新 observation 立即消失（沿用 F-04）。
  仅 `focus` 坐标无线框时显示 `.focus-corners` 四角短定位角。
- **坐标共用底图**：`viewGeometry()` 统一完整画幅与 `view.crop` 局部裁剪分支
  的坐标变换；**`view.crop` 是保留的未来契约、当前暂未启用**——没有事件/状态
  生产者写入 `crop`，当前所有画面按完整视口映射，不宣称已支持局部取景（T-086 N-11）；
  `layoutFrame()` 等比容纳并同步刷新 `viewBox` 与指针/焦点/轨迹/涟漪位置；窗口
  缩放、聚焦、原尺寸与 viewport resize 均重算。图片固有尺寸与声明视口误差 >2%
  时（含 observation 快照）按不匹配处理：保留最后一张可信图（`trustedView`）、
  隐去不匹配指针并等待有效图；无任何可信图时显示“画面比例不一致 / 等待有效画面”
  （不把缩左上内容二次拉伸冒充全幅，保留 T-069 R11 活动帧预加载尺寸校验）。
- **底栏 6 秒时间线**：每个 `.user-btn` 内 `.user-tl`（桌面 96px/手机 54px，
  `data-window-ms=6000`）最右端 = 当前回放事件时刻或最近已展示实况事件时刻
  （同一 anchor 贯穿所有用户）；按事件真实毫秒时间戳计算（T-086 B-01：`ts_ms`
  → `data.ts_ms` → `parseTs(ev.ts)`，与 `site.js` `eventTimeRaw` 一致；真实运行/
  样例的整秒 `ts` 不再覆盖毫秒 `ts_ms`），实况 `lastDisplayedMs` 只在事件被接受/
  显示后以 `Math.max` 推进，迟到或被丢弃的旧帧/观察不推进也不回退（N-03）；
  `click/select` 画圆点
  `.tl-dot`、`fill` 画短竖线 `.tl-tick`，带可靠起止（`moves` 跨度）的动作另画
  `.tl-seg`（left/width 百分比 = 时间比例）；无动作留白；缺可比时间戳时
  `data-mode="latest"` 只列最近一步（`data-phase="latest"`）。几何只由时间与
  身份决定，与事件条数无关。
- **轨迹详情**：动作行新增“落点 #n (x, y)”，带 `moves` 的动作提供
  `<details class="trace-samples">` 展开逐点原始采样 `+t_ms (x, y)`；当前显示步
  动作高亮 `.trace-item.is-current`。打开抽屉时对应窗口 `.past-trails` 仅叠加
  **当前页面**的过去步轨迹（按 owning observation 的 `app_state/url/title/viewport`
  过滤；旧页面步不叠到当前证据图，当前步完整路径保留）与当前步路径（位于当前
  指针/短尾下层，T-086 N-01）；仅在该用例事件、显示步、当前页面或布局变化时
  重建（N-12）；关闭立即隐藏清空。
- **减弱动效**：`prefers-reduced-motion` 或 `#btn-motion` 开启时，指针直接落在
  真实落点、无短尾/按压/渐移/数字签收起，命中环为静态 38/30/20px 环（84%），
  焦点框固定不衰减，过去轨迹层隐藏；保留暂停、拖动 seek 与轨迹/证据查看。
- **测试**：`tests/web/test_live_v3.py` 真实 Chrome 覆盖身份色对比与三档箭头、
  姓名牌避让/数字签/窗头回退、短尾窗口/上限/消隐/不跨动作、单次命中环与减弱
  动效、焦点外扩/保持衰减/定位角、6 秒时间线（实况/回放/缺时间/不随条数）、
  窗头来源/状态/判定控件、轨迹采样与过去轨迹、1440/1280/390 布局与一次换位、
  坐标映射（resize/zoom）与错位图隐藏、运行模式“执行位置未记录/云端位置”、
  断线“正在重连”保留最后可信画面。既有 `tests/web/test_live_page.py` 的
  R1/R2/R9/R10/R11/B1/B4/身份/运行模式/判定/回放语义全部保持。

## T-086 增补（T-085 复审修复：B-01 + 实况 N-01/02/03/05/06/10/11/12/13）

- **B-01 毫秒时间线**：`eventTimeMs()` 改为优先 `ev.ts_ms` → `data.ts_ms` →
  `parseTs(ev.ts)`（与 `site.js` `eventTimeRaw` 一致）；真实样例 seek 到索引 51
  （seq 52 `ts_ms=1797943142332`）时 `data-anchor=1797943142332`，N-03 step1-4、
  N-01 step1、N-02 step1 分段/落点与真实毫秒误差 ≤0.5 个百分点（旧实现因整秒
  `ts` 覆盖 `ts_ms` 提前 332ms 并最多偏移 10+ 个百分点）。轨迹抽屉活动帧偏移
  以 `run_started`/帧真实 `ts_ms` 计算，`noteHit`/`inFlight.evTsMs` 同样走
  `eventTimeMs`。`tests/web/live_stub_server.py` 的 `make_event()` 支持显式
  `ts_ms=`、默认由可解析 `ts` 补齐 `ts_ms`，并保留 `include_ts_ms=False` / 不可
  解析 `ts` 的旧事件兼容。
- **N-03 实况锚点单调**：`S.lastDisplayedMs` 仅在事件被接受/实际显示后更新
  （`applyAction`/`applyObservation`/`applyFrame` 返回接受与否），并用 `Math.max`
  保持单调；迟到/被丢弃的旧帧、旧观察、重复动作不推进也不回拉 6 秒窗口。
- **N-01 过去轨迹同页**：`drawPastTrails()` 通过 owning observation 的
  `app_state/url/title/viewport` 匹配当前页面；过去步只在同页时叠加，当前步完整
  路径保留；活动帧尚未等来新 observation 时当前页面视为未确认，不叠旧页轨迹。
- **N-02 数字签键盘焦点**：`.cursor-sign` 模板默认 `tabindex=-1` +
  `aria-hidden=true`；仅 idle 且可见（非 `.tag-in-head`、非 mini、非减弱动效）
  时设为 `tabindex=0` 并移除 `aria-hidden`，退场时 `blur()`，消除隐形焦点。
- **N-06 实况窗阴影**：普通 `.window` 不再加浮动阴影（`box-shadow: none`），仅
  `.is-selected`/`.is-focused` 保留 2px 深蓝外环；卡片本身仍以 1px 边线与画布
  分隔。**N-05 令牌**：`--lj-action-hover/pressed` 改用 `var(--action-hover/--action-pressed, …)`。
- **N-11 `view.crop` 契约**：保留 `viewGeometry()` 的 crop 分支作为未来契约，
  当前无事件/状态生产者写入 `crop`，暂未启用；README 与 `docs/web/live-b1-b4.md`
  均明确标注，不宣称支持局部取景。
- **N-12 性能缓存**：姓名牌尺寸按 `tier|文本` 缓存于窗口（避免逐帧
  `offsetWidth/offsetHeight`），避让仅在动作键/位姿/焦点变化或不再适配时重算；
  `.win-feedback` 按内容签名更新；`drawPastTrails()` 按用例事件版本 `eventsRev`、
  显示步、当前页面与画幅签名跳过无变化重建。
- **N-13 换位不重启动画**：`ensureWindows()` 不再 `insertBefore` 移动已有
  `.window`；顺序由 CSS `order` + `data-slot`（5 窗网格）表达，用户换位期间正在
  播放的涟漪/焦点 CSS 动画不重启（保持 R1）。
- **测试**：`tests/web/test_live_v3.py` 新增真实样例 B-01 锚点/分段（含评审列出的
  N-03 step1-4、N-01 step1、N-02 step1 真值）、实况毫秒与单调/丢弃迟到事件、
  `ts_ms`→`data.ts_ms`→`ts` 优先级与旧事件兼容、跨页过去轨迹、数字签键盘焦点
  （含 `tag-in-head` 与 390 mini）、换位不重启涟漪/焦点动画、`view.crop` 文档契约、
  普通窗无阴影与按选中窗外环；`test_live_page.py` 的 stub 单元断言同步覆盖
  `ts_ms` 补齐/显式值/旧事件省略。
