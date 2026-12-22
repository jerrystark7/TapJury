# tapjury.web — 真实 Chrome 执行器（T-004）

接口遵循 `docs/contracts.md` §4：`WebExecutor(run_dir, target)` 与
`start_session(case, user) -> WebSession`（`observe/act/stop/close`）。

## 上游核对与复用范围

- `browser-use/jev-ultrafast`：按仓库 `main` 实际提交
  `86e0096bf086cc327dccfc365e6cf06af38ac7e6`（2026-11-30）核对
  `jev_ultrafast/browser.py`、`jev_ultrafast/snapshot.js`。任务文字中的 SHA
  `86e0096b086…` 少一位，已按实际提交核对。
  - 许可证：MIT，`Copyright (c) 2026 Browser Use`（2026-12-22 联网核对仓库根
    `LICENSE`）；派生的 `tapjury/web/snapshot.js` 文件头保留版权与 MIT 许可
    全文。详见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
  - 复用：`snapshot.js` 的可见性判定（`checkVisibility`、`aria-hidden/inert`）、
    安全输入过滤（排除 password/file/hidden）、无障碍名解析顺序、角色推断与
    可见文本遍历；以相同语义移植到 `tapjury/web/snapshot.js`，并按本契约改为
    “每个节点一个元素、观察局部编号 `e1..eN`（DOM 顺序）、角色归一到契约集合、
    文本上限 8000、实时节点表供动作前校验”。
  - 不复用：`browser.py` 的单一 CDP 会话与上游 Agent/云端模型路径。
- `browser-harness==0.1.13.1`（wheel sha256
  `f4028ddf1f8e579a37113a6c1d09b1371fbf0258f0cd7d0f9777dfea45816587`）：
  daemon 通过 CDP（9222/9223）附着到本机已运行的 Chrome，使用其日常 profile
  与标签页，并需要逐连接 “Allow remote debugging” 弹窗；没有为每个 AI 用户
  创建独立 Chrome profile 的入口，还包含 Browser Use 云端代码。因此不采用其
  daemon，也不把上游依赖引入根配置。
  - 许可证：MIT，`Copyright (c) 2026 Browser Use`（wheel 内 `LICENSE` 核对；
    仅核对未采用、未再分发，记录见 `THIRD_PARTY_NOTICES.md`）。
  - 其依赖核对结果（未采用）：`cdp-use==1.4.5`、`fetch-use==0.4.0`、
    `pillow==13.0.0`、`websockets==15.0.1`（`mcp` 为可选 extra）。
- `playwright==1.66.1`：Apache-2.0（Microsoft Corporation），唯一运行时依赖。
- 新增依赖：无。仅使用根配置已冻结的 `playwright==1.66.1`。

## 启动真实 Chrome 的方式

- `playwright.sync_api` 的 `chromium.launch_persistent_context(user_data_dir=...)`，
  每个 `case_id` 独立 profile：`<run_dir>/browser/<case_id>/`；启动多线程并发
  会话时各会话独立进程/上下文，互不共享存储、登录态、截图或历史，也不附着
  日常浏览器 profile。
- 可执行文件：`TAPJURY_CHROME_PATH` 覆盖；未设置时 macOS 默认
  `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`，其他平台使用
  Playwright `channel="chrome"`。
- 默认有界面运行；`TAPJURY_HEADLESS=1`（或 `true/yes/on`）用同一真实 Chrome
  无头模式（自动化测试/CI 用，仍是真实 Chrome，不是 Mock 或替代浏览器）。
- 固定视口 1280x800、缩放 1、浅色配色、`locale=zh-CN`；截图仅为页面区域 PNG。

## 动作语义要点

- 自写页面内脚本（`snapshot.js` 与目标解析）只读，仅采集文本/元素/几何；动作
  通过 Playwright 的鼠标/键盘/表单动作执行（`mouse.click`、`fill`、`select_option`、
  `keyboard.press`），不用自写脚本直接改写业务状态或存储。
- 元素 id 只对最近一次观察有效。`click/fill/select` 先检查 target 是否在最近
  观察的元素表中，再在页面内重新校验节点仍连接、可见、可用、处于视口内且未被
  遮挡；否则不执行动作，返回 `ok=False`、`error="stale target: …"` 并附新 step
  的观察与截图。
- T-023 起，`click`/`fill`/`select` 先按真实当前指针位置用 CDP
  `Input.dispatchMouseEvent(mouseMoved)` 真实移动到目标中心（`easeInOutCubic`，
  120–360ms，8–14 段 + 起点共 9–15 个毫秒采样），移动后重新解析并复核可见性/
  命中测试；hover 造成位移时向新中心真实纠正移动一次，仍移动/被遮挡/消失则
  `stale target` 不执行。`meta` 增加 `moves: [[x,y,t_ms],…]`，末点严格等于真实
  `hit`/`focus`；详细数据见 `docs/web/cursor-and-jev.md`。
- `click`：真实移动并复核后在元素中心派发真实鼠标点击（`page.mouse.click`），
  支持点击后页面跳转的加载等待；`meta` 含 `hit`/`element_box`/`moves`。
- `fill`：真实移动并复核后整体替换 `input` / `textarea` / `contenteditable`
  内容并触发 input 事件（含空字符串清空）；`meta` 含 `focus`/`element_box`/
  `moves`（无 `hit`）。
- `select`：先完成选项与安全校验，真实移动并复核后按选项 `value` 选择；找不到时
  回退匹配可见标签文本；禁用选项拒绝；`meta` 含 `hit`/`element_box`/`moves`。
- `press_key`：`page.keyboard.press`（如 `Enter`、`Tab`、`Control+A`）。
- `wait`：短暂等待后观察。`done` / `blocked`：不做 UI 动作，仅观察。
- `close_app`：关闭应用页面，返回 `closed` 观察（空字段、`screenshot=None`，不写
  该步截图）。`open_app`：在同一持久化 profile 打开 `target.entry` 新页面；若原
  页面仍开则先关闭旧页面；`localStorage` 保留。
- `stop()`：线程安全置位，此后 `act` 不再执行任何 UI 动作；`close()` 关闭上下文
  并停止 Playwright。
- `seed_scheme="url-query-b64json"`：先打开 `entry?seed=<base64url(无填充, 紧凑
  UTF-8 JSON)>`（已有查询串用 `&`，保留 `#fragment`），等待加载与应用写入后，
  再打开干净 `entry` 作为第 0 步。

## 安全边界与标识符校验（契约 §15）

- **不可逆动作运行时阻断（§15.1）**：执行 `click` / `select` 前，对最近一次
  观察中目标元素的 `name` 与 `value` 调用
  `tapjury.shared.safety.match_irreversible(..., extra_patterns=...)`；
  `extra_patterns` 读取自 `<run_dir>/plan.json` 的
  `safety.extra_irreversible_patterns`，文件缺失、JSON 损坏或结构不符时回退为空
  列表且不崩溃。命中时**不执行 UI 动作**，返回
  `ActionResult(ok=False, error="safety-blocked: <pattern> in <element name>")`，
  并按普通失败动作规则附带新 step 的观察与截图。
  - **N-01（`select` 选项）**：选定 option 后、执行选择前，再对被选 option 的
    `value` 与可见 `label` 调用 `match_irreversible`（同样传 `extra_patterns`）；
    命中返回 `safety-blocked: <pattern> in <option label>` + 新观察与截图，不改变
    select 当前值。
  - **N-02（`press_key` 激活键）**：`Enter` / `NumpadEnter` / `Space` 发送前，
    只读检查当前 `document.activeElement` 的无障碍名/标签、当前 value（password /
    file 不读取 value）与元素框并调用 `match_irreversible`；命中返回
    `safety-blocked: <pattern> in <focused element>` + 新观察，不发送按键。
    T-020 U-06：按键字符串按 `+` 分段，末段为 `Enter`/`NumpadEnter`/`Space`
    即视为激活键（`Shift+Enter`、`Control+Enter`、`Alt+Space` 等同样检查）。
    `Tab`、`Shift+Tab`、方向键、`Escape` 等其他按键不受限。
  - `fill` / `wait` / `open_app` / `close_app` / `done` / `blocked` 不在检查范围；
    普通目标（如“保存草稿”“新建笔记”“保存草稿副本”）不受影响。
- **`case_id` 防御校验（§15.2）**：`WebExecutor.start_session` 与
  `WebSession(...)` 使用 `tapjury.shared.models.is_safe_identifier` 校验
  `case_id`；不合法（路径分隔符、`..`、空白、首字符非字母数字、超过 64 字符等）
  抛出 `WebExecutorError`，且在创建任何 browser profile 或目录之前终止。

## 升级增量：几何采集、授权 origin 与实况页（contracts-live.md §5，T-015）

- **几何采集**：每个 `app_state="open"` 的 `Observation` 带
  `viewport={"width","height"}`（真实页面 `innerWidth/innerHeight`，CSS px）；
  `closed` 时为 `None`。`ActionResult.meta` 在真实执行位置采集：
  - `click` → `{"hit": {"x","y"}, "element_box": {...}}`，`hit` 即传入
    `page.mouse.click` 的坐标；
  - `fill` → `{"focus": {"x","y"}, "element_box": {...}}`，`focus` 为字段中心点；
  - `select` → `{"hit": {"x","y"}, "element_box": {...}}`，`hit` 为经命中测试
    校验的目标中心点（`select_option` 目标位置）；
  - 过期 / `safety-blocked` / 其它失败的目标动作：尽量给 `element_box`
    （来自最近一次真实观察）或 `null`，不伪造 `hit`/`focus`；
  - `wait` / `done` / `blocked` / `close_app` / `open_app`：`meta` 为空对象
    （有子资源拦截时带 `blocked_requests`）；无 `scroll` 动作。
- **授权 origin 拦截**：允许集 = entry origin ∪ `<run_dir>/plan.json` 的
  `safety.allowed_origins`（缺失、损坏、非字符串项按空/跳过处理）；非回环
  http(s) 目标除非 plan 显式 `allow_remote=true` 否则一律拦截。
  - **HTTP(S)（CDP Fetch）**：页面挂载后为该页创建 CDP 会话并
    `Fetch.enable(requestStage="Request")`，拦截该页的每个请求与**每一跳服务端
    3xx 重定向**；允许 origin 的请求 `Fetch.continueRequest` 正常放行（不改写
    响应，保留本机地址空间/LNA 行为），越界 origin 以
    `Fetch.failRequest("BlockedByClient")` 失败，对端不会收到请求。允许
    `about:`、`data:`、`blob:`；其他非 http(s) scheme（`ftp:`、`file:`、
    `chrome-extension:` 等）一律拦截。`service_workers="block"` 关闭 Service
    Worker，避免其请求绕过页面级拦截。
  - **运行时公网 IP 复验（T-033 / V-03）**：当 `<run_dir>/plan.json` 的
    `safety.require_public_ips: true` 时，在上述 HTTP/CDP Fetch（主页、每跳 3xx、
    子资源、OOPIF/worker 子 target）与 WebSocket 放行前，每次请求都调用
    `tapjury.shared.safety.resolve_public_host(host, getaddrinfo=socket.getaddrinfo)`
    重新解析并拒绝任何非公网单播地址（含解析失败）；阻断记入
    `blocked_requests`（顶层为 blocked navigation），WS 以 code 1008 关闭。
    `start_session` / `open_app` 入口导航同样经过守卫；缺省/False 行为不变。
    **已知残余（N-10，check-then-use）**：每次请求前复验 DNS 并拒绝非公网地址，
    但校验查询与 Chromium 自身连接解析是两次独立 DNS 查询，校验结果未与浏览器
    连接解析绑定（未把已校验 IP 固定给浏览器），短 TTL DNS 重绑定仍存在竞争窗口；
    生产部署应以出站网络策略限制访问私网/元数据网段作为纵深防御。
  - **WebSocket（`context.route_web_socket`）**：`ws://` 映射 `http://`、
    `wss://` 映射 `https://` 后套用同一 allow-list 与回环/`allow_remote`
    规则；允许的连接 `connect_to_server()` 正常建立，越界连接不连接服务端并以
    code 1008 关闭，脱敏 URL 记入 `blocked_requests`。WebSocket 握手不经 HTTP
    Fetch，若意外到达也按同一规则处理。
  - **跨站 iframe / OOPIF（R-02）**：app 页 CDP 会话启用
    `Target.setAutoAttach(autoAttach=True, waitForDebuggerOnStart=True,
    flatten=False)`；对每个 `Target.attachedToTarget` 的 iframe/worker 子
    target 通过 `Target.sendMessageToTarget` 发送 `Fetch.enable`，再
    `Runtime.runIfWaitingForDebugger`，子 target 内到未允许 origin 的请求同样
    在发出前 `Fetch.failRequest("BlockedByClient")` 并记入 `blocked_requests`
    （不记作顶层导航）。
  - **弹窗 / `target=_blank`（R-01，T-015-fix5 消除竞态）**：浏览器级 CDP 会话
    启用 `Target.setAutoAttach(waitForDebuggerOnStart=True, flatten=True,
    filter=page)`；新 page target 在**暂停态**收到 `attachedToTarget`
    （`waitingForDebugger=true`），处理器立即 `Target.closeTarget`——弹窗在
    发出首个请求前就被关闭（含 favicon 在内 0 请求，不依赖事件投递与网络
    谁先跑）。压力验证：连续 15 次点击越界 `target=_blank`（叠加 2 个后台线程
    CPU 负载）目的端收到的请求总数 0 且每次 `blocked_requests` 均记录；4 路并发
    × 5 次重复运行 20/20 通过；`open_app` 连续 10 次 `close_app→open_app` 正常。
    扁平化浏览器级 auto-attach 的暂停会话无法通过 Playwright CDP 单独恢复
    （已实测），因此 `open_app` 创建自有页面时短暂关闭再恢复浏览器级
    autoAttach（已有页面重连事件 `waitingForDebugger=false` 被忽略），页面正常
    打开与观察。若触发点击/激活键的元素是 `target` 非 `_self/_parent/_top` 的
    链接且新页面确实被创建，则把链接 `href` 中越界的 http(s) URL 记入该动作
    `blocked_requests`；允许 origin 的弹窗同样在暂停态被关闭且不报错、不加载
    内容（AI 用户会话只驱动主页面）。`window.open` / 表单 `target=_blank` 打开
    的弹窗同样在创建时关闭（零请求），但因无链接 `href` 提示，越界 URL 可能不
    出现在 `blocked_requests` 中（已在断言范围外）。
  - **已知边界**：`service_workers="block"` 为目的页功能取舍（禁用 Service
    Worker）；弹窗创建即关闭，不渲染允许 origin 的弹窗内容；`open_app` 创建
    自有页面的短暂 autoAttach 关闭窗口内，如主页面恰在此时自行弹窗则不经暂停
    关闭（毫秒级窗口，当前场景未触发）；跨站子 target 的嵌套子 target（OOPIF
    内再嵌入的新进程 iframe）与独立 web worker 未单独测试。
  - 顶层导航（含重定向链末跳）被拦：动作返回 `ok=False,
    error="blocked out-of-scope navigation: <脱敏 URL>"` + 新 step 观察与截图；
  - 子资源/iframe/`fetch` 重定向被拦：`app_state` 不变；脱敏后的 URL
    （≤5 条、同一动作不重复）写入 `ActionResult.meta["blocked_requests"]`；
    页面加载阶段的首个拦截在下一个动作的 `meta` 中上报。
- **实况页前端**：`web/live/{live.html,live.css,live.js}`（原生 HTML/CSS/JS，
  无外链、无构建、无 `Math.random` 伪造动画）。静态路由约定：
  `GET /live/<run_id>` → `live.html`；`GET /live/assets/live.css|live.js` →
  `web/live/*`；引用 `/assets/tokens.css` 与 `/assets/brand/{favicon,logo-mark}.svg`
  （TJReport 资产；未合入时 `live.css` 以 `var(--user-cN, #hex)` 回退，不重复
  定义品牌 tokens）。消费 `GET /api/runs/<id>`、SSE
  `GET /api/runs/<id>/events?since=`、`POST /api/runs/<id>/stop`（body
  `{"case_id": id|null}`）与证据 `/runs/<id>/<screenshot>`。详见
  `web/live/README.md`。

## Jev Ultrafast 动作模型适配（T-023，`tapjury/web/jev.py`）

- 按上游固定提交 `86e0096bf086cc327dccfc365e6cf06af38ac7e6` 的 TypeSafe
  System One 协议实现动作选择适配：读 `keys` 仅来自运行时环境
  `JEV_API_KEY`/`TYPESAFE_API_KEY`、`JEV_ENDPOINT`、`JEV_MODEL`；文字值来自
  注入的 `text_provider` 或 OpenAI 兼容 `TEXT_MODEL_API_KEY`/`TEXT_MODEL_BASE_URL`/
  `TEXT_MODEL`/`TEXT_MODEL_REASONING`（默认 DeepSeek 配置）。`validate_choice`、
  重试（仅 429/529/503，最多 3 次，0.5/1.0s 退避）、错误分类、超时与 3xx 拒绝
  跟随均与上游对齐。
- 任何缺失配置/HTTP 错误/超时/非法响应都会抛出 `JevError` 子类，**不回退到其他
  动作模型、不执行动作**；API Key 不进入 `repr`/错误消息/请求体/决策对象。
  模型选择映射为本地 `Action`（`click/fill/select/wait/done/blocked`），由
  `WebSession.act` 在本会话真实 Chrome 中复验命中并执行。`select` 选项需调用方
  提供已观察的 `options` 映射。
- `probe_connection(api_key, model="jev-latest", endpoint=DEFAULT, timeout=10.0)`
  提供与真实调用一致的 System One 最小单请求连接探测（供 TJCore `test_connection("jev")`
  调用）：返回 `{status, message, http_status, latency_ms}`，不抛异常、不跟随重定向、
  超时上限 10s，200 响应须通过 `validate_choice`（`{DONE, BLOCKED}`）才判
  `connected`，消息不含 API Key。
- 真实 Jev 调用测试默认 skip（`真实调用未实测，缺凭据`）；仅当
  `TAPJURY_LIVE_TESTS=1` 且设置 `JEV_API_KEY` 时运行。完整核对结论、实测数据与
  残余边界见 `docs/web/cursor-and-jev.md`。

## 活动帧过滤（T-069，修复 T-030R3 R11）

- CDP `Page.screencastFrame` 收到帧后始终先 Ack；`_save_screencast_frame`
  在保存前校验 `metadata`：`pageScaleFactor` 存在时须为 1±0.01，
  `deviceWidth/deviceHeight` 存在时须与当前会话视口（`_viewport_w`/`_viewport_h`，
  默认 1280×800）一致，`offsetTop`/`scrollOffsetX/Y` 不限制；metadata 或字段
  缺失/`None` 兼容接受，存在即严格校验。另解析 JPEG SOF 实际宽高，与视口
  不一致同样丢弃。被丢弃帧不落盘、不回调、不推进 `_frame_saved`、不更新
  去重/节流状态，累计 `_frames_skipped` 与原因 `_frames_skipped_reasons`，
  保证活动帧与步骤快照/指针/涟漪保持同一比例坐标；正常帧行为不变。
  实况页 `web/live/live.js` 另对预加载活动帧做视口尺寸校验（不符则保留现画面）。
- 测试：`tests/web/test_web_executor.py` 新增 metadata/SOF 过滤单测（Ack
  仍发送、跳过帧不污染序号/去重/节流、缺失 metadata 兼容、视口跟随会话）；
  `tests/web/test_live_page.py` 新增前端尺寸防御用例。完整说明与 R11 证据见
  `docs/web/live-b1-b4.md` 的 T-069 增补。

## 验证

```bash
uv run pytest tests/web -q                                 # 默认有界面真实 Chrome
TAPJURY_HEADLESS=1 uv run pytest tests/web -q              # 真实 Chrome 无头
```

T-023 新增测试：`tests/web/test_jev.py`（HTTP stub 单测 + 真实 Chrome 判定执行
集成 + 可选真实 Jev skip）、`tests/web/test_three_user_motion.py`（三用户并发真实
移动/活动帧/空闲不抓帧实测）、`tests/web/test_web_executor.py` 真实指针移动与
hover 复核、`tests/web/test_live_page.py` 毫秒采样播放与旧事件兼容。

- `tests/web/test_web_executor.py`：21 个 `requires_chrome` 实机冒烟驱动真实
  Chrome 访问本地 fixture 页面（无 Mock/dry-run）——观察文本/元素/截图、点击/
  填写/选择/按键、链接跳转、关闭-重开保留 `localStorage`、seed 流程、过期目标、
  两个并发会话隔离、8000 字截断与 1280x800 视口、停止与非法动作、入口不可达
  清理、不可逆目标阻断（click/select 目标、select 选项 value/label、Enter/
  NumpadEnter/Space/Shift+Enter/Control+Enter 聚焦危险控件与聚焦值）、几何
  `viewport`/`hit`/`meta` 真值、越界子资源/链接/重定向/fetch 302/多跳重定向
  链拦截、`allowed_origins` 放行、越界 WebSocket 拦截与同源 WebSocket 放行、
  `target=_blank` 越界/允许弹窗创建即关闭且目的端 0 请求、后台负载下连续 15 次
  越界弹窗点击目的端 0 请求且每次记录、`close_app→open_app` 连续 10 次正常、
  跨站 iframe/OOPIF 内越界图片拦截且允许 iframe 正常渲染；其余为纯单元测试
  （含 CDP 请求守卫对 ftp/file/chrome-extension/ws/wss 与 about/data/blob 的
  判定、修饰键识别）。
- `tests/web/test_live_page.py`：12 个真实 Chrome 实况页测试 + 2 个静态/helper
  单元测试（本地 `live_stub_server.py` 提供脚本化真实事件、SSE、停止端点与
  真实 PNG 截图）：3 must + 1 explore 仅 3 窗（U4 不成窗）、同用户 2 个 must
  各占一窗且动作/轨迹/停止互不串窗、5 must→5 窗平铺/聚焦/总览、3 人左大右双小
  布局、手机主窗+缩略条、光标/焦点/涟漪按真实坐标校准、fill 后新动作/新观察
  清除焦点框、切页清旧指针、轨迹抽屉与计划弹窗、停止请求与失败重试、`since`
  断线重连不重复、回放徽标/拖动/倍速/无停止按钮与 `replay-demo` 真实回放三窗、
  减弱动效静态命中环、旧运行步骤快照提示。
- 仅当本机缺少真实 Chrome 时才跳过实机测试并显示原因。
