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

`live.css` 通过 `var(--user-c1, #2455C3)` … `var(--user-c5, #A42157)` 引用身份色，
其余品牌色用内部 `--lj-*` 变量 + 回退值，不重复定义 `tokens.css` 的 tokens。

## 消费的 API

- `GET /api/runs/<id>`：读取 `source`、`status/pending`、`live.available`、
  `report_available`、`product`；`source=="replay"` 自动进入回放模式，
  URL `?replay=1` 也强制回放模式。
- `GET /api/runs/<id>/events?since=<seq>`（SSE `event: live` /
  `event: closed` / `event: unavailable`）：按 `seq` 去重；断线后以
  `since=last_seq` 自动重连，不重复、不重启运行；回放模式先收集全部事件
  （`closed.last_seq` 之前不丢）再本地回放。
- `POST /api/runs/<id>/stop`，body `{"case_id": "<id>" | null}`：「停止此人」
  用当前选中用户的 `case_id`，「停止全部」用 `null`；失败显示“停止请求未送达，
  请重试（…）”，成功显示“已请求停止 …”（不把请求当作已停止）。
- 截图：`GET /runs/<id>/<evidence path>`（`evidence/<case>/step-XXXX.png`）。

## 界面与行为

- **窗口集合 = 必测会话（F-02）**：窗口按 `run_started.cases` 中 `scope=="must"` 的
  `case_id` 建立（每窗 `data-case-id=<case_id>`，保留 `data-user-id=<user_id>`
  供身份显示），不再按 `run_started.users` 全量建窗。仅探索案例的用户（如笔记
  计划中只做 E-01 的 U4）不建窗；同一用户多个必测案例各占一窗且轨迹/停止按
  `case_id` 隔离；窗口按用户身份色（`color_index`）+ 编号 + 姓名显示，窗头带
  `case_id` 标签与案例目标。顶部 `已验证/计划/活跃/排队/已发现问题/阻塞` 全部
  按必测案例计算：`排队` = 尚未出现 `case_started` 的必测案例数，`活跃` = 已开始
  且未结束/未等待的必测案例数；探索案例不计入分母。
- 布局：1 窗居中；2 窗等宽；3 窗左侧约 2/3 大窗 + 右侧上下两窗；4 窗 2×2；
  5 窗首行 3 窗、次行 2 窗居中；聚焦时主窗 + 其余窗口缩略列，主窗支持
  “原尺寸/适配画面”切换；`≤820px` 手机单主窗 + 缩略条（含“已选”文字）。
  窗口位置稳定，不因事件换位。
- 每窗：固定身份色编号徽标、姓名（`·` 后角色原样显示）、`case_id` 标签、
  状态文字、案例标题/目标、真实浏览器画面（`object-fit` 按视口比例居中留白，
  覆盖层用百分比坐标与视口严格对齐）、步数、最近真实动作/错误、判定结果
  （符号 + 文字）与轨迹按钮（轨迹抽屉只列该 `case_id` 的事件）。
- 光标与反馈：只在动作事件带真实坐标时绘制；`hit` 处指针与约 220ms、
  8→28px 的涟漪；`focus` + `element_box` 细框**只在当前 step 最近一次动作为
  `fill` 且带 `focus` 时显示**（F-04）——收到任何非 `fill` 的新动作（`click`/
  `wait`/`open_app`/`close_app`/`press_key`/`select`/`done`/`blocked` 等）立即清除
  旧焦点框，新 `fill` 替换为新字段框，同一案例更新的 `observation`（step 大于
  该 `fill` 的 step）也清除旧焦点；切页/关闭/视口变化同样清除旧指针与焦点。
  **T-023 真实毫秒轨迹**：动作事件带 `moves: [[x,y,t_ms],…]`（执行器真实 CDP
  鼠标移动采样、相对 ms）时，按 `t_ms` 用 `requestAnimationFrame` 在真实采样点
  间插值播放（`normalizeMoves`/`sampleMoveAt`/`startMoveAnimation`），到达末点后
  才在真实 `hit` 处触发涟漪（`select` 同理）；`fill` 移动到真实 `focus`。
  **旧事件/回放无 `moves`**：只把光标静态放在真实 `hit`/已有 `focus` 落点，
  不编造任何中间点，旧点击仍在真实 `hit` 处涟漪。旧 `≤120ms 且 ≤32px` 阈值
  插值已删除。`scroll` 仍按真实坐标同步滚动指示。无动作时指针静止，窗内显示
  真实 `status.label`（如“正在判断下一步”）。
  （端到端注意：runner 的 live action 事件需透传 `moves`，见
  `docs/web/cursor-and-jev.md` §4。）
- 顶部：产品/平台、回放徽标、连接状态（实时/连接重试中·最后更新于/已结束/
  步骤快照）、实际耗时、运行编号、本轮计划、活跃/排队/已验证/已发现问题/
  阻塞（全部由事件计算；计划未形成显示“正在规划”）、查看报告入口、减弱动效
  开关（同时尊重 `prefers-reduced-motion`，保留静态指针与静态命中环）。
- 底部控制栏：总览、用户切换、聚焦、轨迹（抽屉，带真实时间与真实快照链接，
  直播模式按钮为“返回实时”）、停止此人、停止全部；回放模式只显示播放/暂停、
  拖动条、进度与倍速（0.5×/1×/2×/4×），不显示停止控件。
- 键盘：按钮可 Tab 到达，`Escape` 关闭轨迹抽屉/计划弹窗或退出聚焦；焦点
  可见；颜色之外始终有编号、姓名、状态/结果文字与符号。

## 测试

```bash
TAPJURY_HEADLESS=1 uv run pytest tests/web/test_live_page.py -q   # 真实 Chrome 无头
uv run pytest tests/web -q                                        # 默认有界面真实 Chrome
```

`tests/web/live_stub_server.py` 是测试用本地 stub（不进入生产），按契约形状
发送脚本化真实事件、SSE 断线/重连、`closed`、停止端点与真实 PNG 截图；
`tests/web/test_live_page.py` 覆盖静态无外链检查、3/5 窗布局与聚焦/总览、
手机布局、坐标映射、涟漪、切页清指针、轨迹/计划、停止请求与失败重试、
`since` 重连去重、回放、减弱动效、旧运行提示；T-023 真实毫秒 `moves` 播放
（rAF 中间采样、末点=hit/focus、点击涟漪时序、旧事件静态、旧阈值删除）；
以及 T-021 F-02/F-04 回归：
3 must + 1 explore（U4 不成窗、排队=3）、同用户 2 个 must 各占一窗且动作/
轨迹/停止互不串窗、5 must→5 窗、fill→click/wait/新 observation 清焦点框、
`samples/replay-demo` 真实事件回放仍为 N-01/N-02/N-03 三窗且“回放”徽标正常。
