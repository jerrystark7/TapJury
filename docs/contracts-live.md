# TapJury 增量契约 v2：Live Web（官网、网址自动启动、多用户实况、交互式报告、Skill 可视化）

T-012 · 负责人 TJLead · 2026-12-22 · 需求源 `~/Documents/TapJury-Orca/03-live-web.txt`

本契约在 v1（`docs/contracts.md` 及其 §15）之上增量定义升级能力。与 v1 冲突处以本文档为准；v1 的 CLI、`plan.json`、`run.json`、`verdicts.json`、`trace.jsonl`、`report.json`、`report.md`、`handled.json`、`comparison`、退出码 0–4、安全边界与脱敏规则全部保留，不重写、不删除。

## 1. 原则与形态

- 两个本地进程：现有 `tapjury` CLI 进程 + 一个 **本地 Web 服务** `tapjury serve`（Python 标准库 `http.server.ThreadingHTTPServer` + SSE，无数据库、无 Node 构建链）。前端是 `web/` 下的原生 HTML/CSS/JS 静态文件，无外部 CDN、无外网请求，界面文案 zh-CN。
- 默认只绑定 `127.0.0.1`（DNS rebinding 防护：Host 头主机名必须是 `127.0.0.1`/`localhost`/`[::1]`，否则 403）；不部署公网、不推送、不发布。
- **真实驱动**：实况页所有光标、涟漪、焦点、滚动、画面、状态、计数只来自真实执行事件（`live/events.jsonl`）与真实页面截图；禁止随机游走、脚本回放冒充实时、跨用户叠图、把录制内容写成“正在测试”。回放模式必须显式标注“回放”。旧运行缺少坐标/实时事件时显示“步骤快照”，不得补造鼠标位置。
- 运行目录/工件保持追加式：新增 `<run_dir>/live/events.jsonl` 与（可选）`live/frames/`；其余沿用 `RunPaths`。

## 2. 目录与所有权（前端与共享接口）

| 路径 | 负责人 | 内容 |
| --- | --- | --- |
| `tapjury/shared/**`、`docs/contracts*.md`、`pyproject.toml`、`uv.lock` | TJLead | 契约（含 `shared/live.py`、`executor.py` 的 `viewport`/`ActionResult.meta`、`Safety.allowed_origins`） |
| `tapjury/server/**`、`tests/server/**` | TJLead | 本地 Web 服务：静态托管、`/api/*`、SSE、运行子进程、授权目标域 |
| `tapjury/core/**`、`tests/core/**` | TJCore | 网址自动规划 `planner.auto_plan`；runner 发射 live 事件；状态/计数数据；并发与停止 |
| `tapjury/web/**`、`tests/web/**`、`web/live/**` | TJWeb | 执行器几何采集（`Observation.viewport`、`ActionResult.meta`）、授权 origin 拦截、实况页前端（多窗、光标、涟漪、状态、控制栏、回放模式、重连） |
| `tapjury/report/**`、`tests/report/**`、`web/site/**`、`web/report/**`、`web/assets/**` | TJReport | 官网、品牌资产（Logo/favicon/字标 SVG）、`web/assets/tokens.css` 与用户色、交互式报告页（沿用 report 数据） |
| `tapjury/cli.py`、`tapjury/__main__.py`、`skills/**`、`docs/hosts/**`、`tests/cli/**` | TJBridge | `tapjury serve` 子命令、`tapjury run/retest --live`（立即输出实况地址与 run_id、终端逐人进度、退出码不变）、Skill 可视化调用、三宿主 |
| `tapjury/device/**`、`tests/device/**`、`docs/device/**` | TJDevice | App 入口与设备状态（桌面 Freefall / 移动 Appium），无能力时明确原因 |
| `samples/**`、`tests/samples/**`、`docs/qa/**` | TJQA | 现有 notes-app 不动；新增一个非笔记本地 Web 样例、`samples/replay-demo/` 真实回放快照、升级验收 |
| `docs/reviews/**` | TJReview | 同候选 SHA 独立审查 |

前端规则：桌面 ≥1280 宽与手机 390×844 均可用；文字、按钮不得因缩放不可读；用户颜色统一用 `tokens.css` 的 `--user-c1..c5`（与 `shared/live.py` 的 `USER_COLOR_TOKENS` 对应），并为无颜色/减弱动效场景提供姓名标签与形状/文字标识。品牌与视觉规范以产品文档 `docs/product/upgrade/*`（T-011）为准；工程不得自行改写品牌含义。

## 3. Live 事件日志（`tapjury/shared/live.py`）

- 文件 `<run_dir>/live/events.jsonl`，每行一个 JSON；字段：`schema_version=1`、`seq`（run 内全局单调，从 1 起）、`ts`（UTC）、`run_id`、`case_id`（可为 null）、`type`、`data`。写入即 flush；读取容忍不完整尾行（`read_events(run_dir, since=0)`）。
- 类型与 `data`（冻结；所有字符串先按 §13 脱敏，**绝不包含模型原始输出或思考**）：
  - `run_started`：`{"target":{"name","entry","version","platform"},"users":[{"user_id","name","color_index"}],"cases":[{"case_id","user_id","user_name","title","priority","scope","goal"}],"must_total":int,"explore_total":int}`。`color_index` = 用户在 plan.users 中的序号 mod 5；`goal` 为脱敏后的自然语言目标；只含 must+explore 列表供界面展示，explore 不计入 must_total。
  - `case_started`（带 `case_id`）：`{"case_id","user_id","user_name","goal","priority","title"}`。
  - `status`：`{"state":"thinking|waiting|acting|blocked|done|stopped|error","label":"…"}`。操作者模型请求开始时发 `thinking`（label“正在判断下一步”）；会话结束发 `done|blocked|stopped|error`；等待类（如“等待登录/连接重试中”）用 `waiting`。
  - `observation`：`{"step":int,"app_state":"open|closed","url","title","screenshot":"evidence/<case>/step-XXXX.png"|null,"viewport":{"width":int,"height":int}|null,"text":"<脱敏可见文本摘要 ≤400 字符>"}`。
  - `action`：`{"step":int,"type":str,"ok":bool,"error":str|null,"description":"<脱敏后的可见动作说明，如 点击「保存」/在「正文」输入：…/关闭应用/重新打开应用>","target":{"id","role","name"}|null,"hit":{"x","y"}|null,"focus":{"x","y"}|null,"scroll":{"x","y"}|null,"element_box":{"x","y","width","height"}|null}`。坐标为该次观察视口 CSS 像素；执行器未采集时为 null（旧运行/旧执行器）。`description` 只能由动作类型、元素可见名称与输入文本生成，不含 `thought`/判据/版本提示。
  - `verdict`：`{"case_id","result":"PASS|FAIL|BLOCKED|NOT_RUN","reason":"<脱敏短句>","issue":{"category","priority","title"}|null,"missing":[…]}`。
  - `run_finished`：`{"status":"completed|stopped|error"}`。
- 发射者：TJCore runner（线程安全 `LiveJournal`，全局 seq 原子递增、每 case 顺序保持）。正常结束、停止控制、模型不可用、执行器错误均必须依次发出 `run_started` → 各 case 的 `case_started/.../verdict`（含 NOT_RUN/BLOCKED）→ `run_finished`。
- 旧运行（无 `live/events.jsonl`，如 `smoke2-buggy`）：不合成事件；实况页显示“该运行没有实时事件记录（步骤快照）”，报告页正常工作。
- `LiveJournal(run_dir, run_id, redact_literals=…)` 可选内置脱敏（对 `data` 中所有字符串执行 `redact_text`）；恢复写入时会修复被截断的尾行；关闭后再 `emit` 抛 `RuntimeError`；`read_events(run_dir, since)` 对非法 `since` 按 0 处理（T-009R N-06/N-07）。

## 4. 本地 Web 服务 `tapjury serve`（`tapjury/server/**`，TJLead）

- CLI：`tapjury serve [--host 127.0.0.1] [--port 8790] [--runs-dir .tapjury/runs] [--allow-remote] [--replay-dir samples/replay-demo]`。默认值取 `shared/live.py`（`DEFAULT_SERVER_HOST=127.0.0.1`、`DEFAULT_SERVER_PORT=8790`）；非回环 `--host` 直接退出 3。启动打印 `tapjury server listening on http://127.0.0.1:8790/`。`--allow-remote` 关闭时拒绝非回环目标 URL（403）。
- 静态路由（只读、safe-join、禁目录列举）：
  - `GET /` → `web/site/index.html`；`GET /assets/*` → `web/assets/*`；`GET /site/*` → `web/site/*`；`GET /report/*`（非 run_id 的静态资源如 `web/report/report.css`）与 `GET /live/assets/*` → 对应静态文件（路由以服务端注册表为准，不得穿越 `web/`）。
  - `GET /live/<run_id>` → `web/live/live.html`；`GET /report/<run_id>` → `web/report/report.html`（参数由前端从路径解析）。
  - `GET /runs/<run_id>/<relpath>` → 只读返回 `runs_dir/<run_id>/<relpath>`；拒绝 `browser/**`、越界路径与目录；允许 `evidence/**`、`report.json`、`report.md`、`plan.json`、`run.json`、`verdicts.json`、`sessions/**`、`live/events.jsonl`。
- API（JSON UTF-8，`Cache-Control: no-store`；错误体 `{"error":"…","code":"…"}`）。**派生状态**：API 返回的 `status` 取值为 `queued`（已派发尚未落盘）、`running`（`run.json` 存在但 `finished_at` 为空）、`completed|stopped|error`（`run.json` 终态）；由服务端按 `run.json.finished_at` 派生，不修改 `run.json` 本身：
  - `GET /api/health` → `{"ok":true,"version","runs_dir","allow_remote":bool}`。
  - `POST /api/analyze` body `{"url":str,"user_count":3,"include":[str]?,"exclude":[str]?,"app":null|str}` → 调 `tapjury.core.planner.auto_plan(...)`；200 `{"analysis_id","plan":<Plan dict>,"preview":{"target","users","cases","explore"}}`。错误：400 非法/未授权 URL 或参数；403 非回环 URL 且未开 `--allow-remote`；501/400 `app` 非空时说明 App 执行器状态（未支持/未验证，不伪造）；503 模型不可用（`{"error":"模型不可用：…"}`）；422 规划失败（含重试后仍非法）。分析结果存 `<runs_dir>/../analyses/<analysis_id>.json`（即 `.tapjury/analyses/`）。
  - `POST /api/runs` body `{"analysis_id":str}` 或 `{"plan":<Plan dict>}`（可选 `"max_steps": 1–200`）→ 校验计划（400 `PlanError`）；生成 `run_id = r-<UTC>-<4hex>`；**先返回、后在后台子进程运行**：`[sys.executable, "-m", "tapjury", "run", "--plan", <plan 文件>, "--runs-dir", runs_dir, "--run-id", run_id, ("--max-steps", N)?]`；202 `{"run_id","status":"queued","live_url":"/live/<run_id>","report_url":"/report/<run_id>"}`。
  - `POST /api/runs/<run_id>/retest` body `{"case_id":str,"target_version":str,"entry":str|null}`（可选 `"max_steps": 1–200`）→ 校验原运行存在且可复测；生成新 `run_id`；后台子进程 `[sys.executable, "-m", "tapjury", "retest", "--run", <原运行目录>, "--case", case_id, "--target-version", ver, ("--entry", entry)?, "--runs-dir", runs_dir, "--run-id", new_id, ("--max-steps", N)?]`；202 `{"run_id","original_run_id","live_url","report_url"}`。原运行目录不得修改。
  - `GET /api/runs` → `{"runs":[{run_id,status,started_at,finished_at,product:{name,version,platform},must_total,counts|null,retest_of|null,has_live:bool,has_report:bool,source:"run"|"replay"}]}` 新→旧。`--replay-dir`（默认 `samples/replay-demo`，存在时）作为一个 `source:"replay"` 条目列出（同 id 时真实运行优先）。
  - `GET /api/runs/<run_id>` → `{"run_id","status","pending":bool,"live":{"available":bool,"last_seq":int},"report_available":bool,"counts":{…}|null,"retest_of":…|null,"product":{…}|null,"source":"run|replay"}`；已派发未落盘的运行返回 `status:"queued", pending:true`；未知 404。
  - `GET /api/runs/<run_id>/events?since=<int>` → `text/event-stream`：先重放 `seq > since` 的事件，再 ≤250ms 轮询追加；每条 `id: <seq>\nevent: live\ndata: <json>\n\n`；运行结束（`run.json` 状态 completed/stopped/error 且 0.5s 内无新事件）后发 `event: closed\ndata: {"last_seq":n}\n\n` 并关闭；每 10s 心跳 `: keepalive\n\n`。旧运行无 live 文件且非 pending → `event: unavailable\ndata: {"reason":"…"}\n\n` 后关闭。前端以 `since=last_seq` 重连不得重复事件、不得重启运行。
  - `POST /api/runs/<run_id>/stop` body `{"case_id":str|null}` → 原子写 `<run_dir>/control.json`（同 CLI stop）；200 `{"ok":true,"case_id":…}`；未知 404。
  - `GET /api/runs/<run_id>/report` → `report.json` 原文（404 缺失）。
  - `POST /api/runs/<run_id>/handle` body `{"issue_id":"I-01|U-01","handled":true|false}` → 更新 `handled.json` 并 `build_run_report(run_dir)`；200 `{"ok":true,"issue_id","handled"}`；未知 id 400。
  - `GET /api/runs/<run_id>/retests` → `{"retests":[{run_id,status,comparison:[…原 report.comparison 条目…]}]}`：扫描 runs_dir 中 `run.json.retest_of.run_id == <run_id>` 的运行。
- 服务端职责边界：不修改运行产物（除 stop 写 `control.json`、handle 写 `handled.json` 并重建 report）；子进程退出码只记录用于列表展示，不作为 API 响应码。
- **本机请求与授权防护（T-020 U-01/U-02/U-03/U-04/U-10/U-12）**：所有 `POST /api/*` 必须 `Content-Type: application/json`（否则 415 `unsupported_media_type`）；若带 `Origin` 必须是回环来源、若带 `Sec-Fetch-Site` 必须是 `same-origin`/`none`（否则 403 `forbidden_origin`/`forbidden_site`）；服务端未启用 `--allow-remote` 时，`POST /api/runs` 与 `retest` 拒绝 `plan.safety.allow_remote=true`、非回环 entry 或非回环 `allowed_origins`（403 `remote_not_allowed`）。`runs_dir`/`web_dir`/`replay_dir` 在配置时解析为绝对路径，子进程使用同一绝对 `runs_dir`（相对路径以服务进程 cwd 为准）。回放快照只读：`handle` 对 replay 返回 400 `replay_read_only`。已结束运行的 `stop` 不写 `control.json`，返回 `{"ok":true,"case_id":…,"already_finished":true}`。`handle` 串行加锁并在报告重建失败时回滚 `handled.json`。`POST /api/runs` 与 `/retest` 接受可选 `max_steps`（1–200 整数），透传 CLI `--max-steps`。
- **幂等与排队取消（T-021 F-03）**：`POST /api/runs` 以 `analysis_id` 提交时对同一 `analysis_id` 幂等——已有对应运行（pending 或已落盘）时返回原 `run_id`/链接并带 `"idempotent": true`，不重复启动；映射持久化于 `<analyses_dir>/<analysis_id>.run.json`。对尚未落盘的 pending 运行调用 `POST /api/runs/<id>/stop` 返回 200 `{"ok":true,"case_id":…,"queued_stop":true}`，服务端在该 run 目录出现后立即写入 `control.json`（若出现前已结束则不再写）。

## 5. 执行器几何采集与授权 origin（`tapjury/web/**`，TJWeb）

- `Observation.viewport = {"width","height"}`（CSS 像素，真实页面视口）；`ActionResult.meta` 按 `shared/executor.py` 文档：click/select → `hit` + `element_box`；fill → `focus` + `element_box`；scroll/滚动 → `scroll`；`closed`/无目标错误可为空或省略。**必须在实际执行位置采集**（点击点=真实鼠标点击坐标；fill focus=字段中心点）。
- 授权 origin（解决 m-04 与升级“授权目标域、重定向越界”）：允许集 = `{entry 的 scheme://host[:port]}` ∪ `plan.safety.allowed_origins`。执行器对页面发出的非允许 origin 请求做拦截（Playwright `context.route` 中止并记录）；顶层导航被拦截时该动作返回 `ok=false, error="blocked out-of-scope navigation: <url>"` 并附新观察；页面内子资源被拦截不改变 app_state，但首个拦截写入 trace/live 可见事件（`live` 的 `action.error` 或 `status` label 说明）。所有请求到非回环主机在 `allow_remote=false` 时一律不可能发生（entry 与 allowed_origins 校验已保证）。
- `web/live/**` 实况页（原生 JS）：消费 `GET /api/runs/<id>` 与 SSE `/events`；布局按产品 `docs/product/upgrade/live.md`（3 人：左一大窗 + 右上下两小窗；5 人平铺/聚焦/切换；手机：主窗 + 用户缩略条）；每用户固定颜色 `c1..c5` + 短姓名标签箭头光标；只在相邻真实坐标间做短距离视觉插值；`hit` 处短促涟漪；`focus` 显示输入焦点；`scroll` 跟随；无动作停住并显示真实 `status.label`；顶部（目标、耗时、活跃/排队人数、已验证/计划、已发现问题与阻塞，全部由事件/`run.json`/`report.json` 计算）；每窗（姓名、角色、当前目标、当前动作、步数、状态）；底栏（用户切换、聚焦、停止——调用 `POST /stop`，可停单个 case）；放大/总览/查看该用户轨迹；`prefers-reduced-motion` 与无颜色可读标识；断线自动带 `since` 重连；结束后显示直达 `/report/<run_id>`；回放模式（URL `?replay=1` 或 `source=="replay"`）显示“回放”徽标并提供拖动与倍速；旧运行显示步骤快照说明。新运行坐标缺失（旧执行器）时只显示步骤快照，不画假光标。

## 6. 自动规划与 live 发射（`tapjury/core/**`，TJCore）

- `tapjury/core/planner.py`：`auto_plan(url: str, *, user_count: int = 3, include: list[str] | None = None, exclude: list[str] | None = None, allow_remote: bool = False) -> Plan`；错误类型 `PlannerError`（参数/URL/输出非法）、`PlannerBlocked`（模型不可用/浏览器不可用，带原因）。
  1. 校验 URL：http(s)；非回环且 `allow_remote=False` → `PlannerError`；`user_count` 1–5。
  2. 用真实 Chrome（`WebExecutor`，隔离临时 profile 于 `<runs_dir>/../analyses/<analysis_id>/` 或系统临时目录）打开目标并 `observe(0)`（可做有限滚动/等待，禁止点击会产生副作用的动作；不写目标数据），得到真实可见文本与元素表。
  3. 用同一 LLM 客户端（`LLMClient.from_env()`）生成候选功能与用户任务：输出 JSON `{target_name, features:[{title, priority, scope:"must|explore", goal, preconditions, acceptance:{pass_when,fail_when,blocked_when}, evidence:[{id,when}], user_index}]}`；`include` 关键词必须纳入、`exclude` 关键词排除；“没有可验证标准”的发现必须 `scope:"explore"`。不得把判据/答案写进 `goal`。
  4. 组装 `Plan`：`target={name: target_name 或页面标题, entry: url, version:"auto", platform:"web", seed_scheme:"none"}`；用户固定取自产品品牌身份表 `docs/product/upgrade/brand.md`（U1 小禾·新手、U2 阿迅·急性子、U3 小岚·回访者、U4 阿简·熟练用户、U5 安安·容易出错），默认取前 3 名，`user_count` 1–5 截取前 N 名；`case_id` 用 `A-01…`；`plan_id="auto-<8hex>"`；`safety.environment="local"`、`allow_remote=allow_remote`。`Plan.validate()` 不通过则带错误重试一次，仍失败抛 `PlannerError`。返回可执行 `Plan`。
- runner live 发射（契约 §3）：`run_plan` 内创建 `LiveJournal(run_dir, run_id)`；`run_started` 在任何模型/执行器工作前发出；每 case：`case_started` → 每轮 `status(thinking)` → 决策/执行后 `action`+`observation` → 结束 `status(done|blocked|stopped|error)` → 判定后 `verdict`；最后 `run_finished`。线程安全；所有字符串字段经 `redact_text` + literals 脱敏；`action.description` 由动作与元素名生成（例：`click`→`点击「保存」`；`fill`→`在「正文」输入：…`（摘要截断 60 字）；`close_app`→`关闭应用`；`open_app`→`重新打开应用`；`select`→`选择「…」`；`press_key`→`按键 Enter`；`wait`→`等待`；`done`→`完成`；`blocked`→`受阻：…`）。`action` 事件同时带 `ActionResult.meta` 的几何字段（缺省 null）。
- 模型不可用路径同样发事件（`run_started` → 每 case `case_started`+`status(blocked)`+`verdict(BLOCKED)` → `run_finished`）。

## 7. 官网、品牌与交互式报告页（`web/**`，TJReport）

- `web/assets/brand/`：`logo-mark.svg`（原创极简标识：两枚相向指针以负形形成勾；单色先成立；16px 明暗底清楚）、`logo.svg`（标识 + TapJury 字标组合）、`favicon.svg`；`web/assets/tokens.css`（暖白/纸白画布、近黑文字、细线、间距与字号、`--user-c1..c5` 用户色——颜色集中于光标与状态）；站点、实况页、报告页统一引用，页面 `<link rel="icon" href="/assets/brand/favicon.svg">`。
- `web/site/index.html|site.css|site.js`：信息架构与文案按产品 `docs/product/upgrade/website.md`；首屏主标题、网址输入框 + “开始测试”（`POST /api/analyze` → 显示自动分析出的功能清单/用户/首测项，可补选/排除 → 确认后 `POST /api/runs` → 跳转 `/live/<run_id>`）；“看一次真实回放” → 最近 `source:"replay"` 或已完成真实运行的 `/live/<id>?replay=1`（显式“回放”标注）；真实案例（smoke 类真实运行报告链接）、Web/App 支持状态、三宿主 Skill 接入说明、隐私说明、GitHub（`https://github.com/jerrystark7/TapJury`）与文档入口；所有入口可用，不写“正在测试”给录制内容。桌面与手机布局按产品线框。
- `web/report/index?`：`GET /report/<run_id>` 由 `report.html|report.css|report.js` 渲染：读取 `GET /api/runs/<id>/report`、`GET /api/runs/<id>`、`GET /api/runs/<id>/retests`；截图走 `/runs/<id>/<evidence.path>`；四态计数与覆盖分母；按 P0→P1→P2 可展开清单（复选勾选 → `POST /handle`，不改判定）；问题详情：受影响用户、复现步骤/时间线（`repro_steps` 的 step/offset_s/evidence_id/text）、预期/实际、改进建议、“复测这一项”（输入新版本标签与可选入口 → `POST /retest` → 跳转/提示新实况与报告）；**保存前后对比**：对带 `save_feedback` 与 `reopen_view` 检查点的失败案例并列展示两帧真实截图（按 evidence 编号与 `/runs/<id>/…` 路径），并并排显示两帧证据 summary / expected-actual 文本差异（如“北门 → 东门”），不得伪造画面；体验观察与未验证项单列；`comparison`（复测报告）与 `retests`（原报告复测历史）分区；旧报告兼容（`path=null` 显示“证据不可用”；`smoke2-buggy`：N-02 BLOCKED 在需要补测与补测建议中展示，N-03 两帧对照“北门→东门”）；网页、下载 report.md、CLI、Skill 结论一致。
- 不改 `report.json`/`report.md` 的字段与生成逻辑（v1 契约不变）；页面只读 API/静态文件。

## 8. CLI/Skill 可视化（`tapjury/cli.py`、`skills/**`、`docs/hosts/**`，TJBridge）与 App（TJDevice）

- CLI 增补：`tapjury serve [同 §4 参数]`（转调 `tapjury.server.app:main`）；`tapjury run --live` 与 `tapjury retest --live`：先确保本地服务可用（`GET /api/health`；不可用则在后台启动 `tapjury serve --host 127.0.0.1 --port ${TAPJURY_SERVER_PORT:-8790} --runs-dir <runs-dir> [--allow-remote?]`，最多等 5s）；`run --live`：`POST /api/analyze` 不需要——用已有 `--plan`（`POST /api/runs` 传 `{"plan": <plan.json 内容>}`）；`retest --live`：`POST /api/runs/<原 run_id>/retest`；**立即**在 stdout 输出实况地址 `http://127.0.0.1:8790/live/<run_id>`、`run_id`、`report_url`（不等人跑完），然后轮询 `GET /api/runs/<run_id>` 打印逐人进度（从 `live/events.jsonl` 经 SSE 或读取 run 目录）直到结束，从 report/counts 计算退出码（0/1/2/3/4 与 v1 相同）并打印报告地址；不带 `--live` 行为不变（继续直接调用 `run_plan`，同时 runner 仍会写 `live/events.jsonl`）。`--json` 摘要追加 `live_url`、`report_url` 字段。
- `skills/tapjury/SKILL.md`：流程更新——启动即把可点击实况地址与 run_id 写入回复（不得等结束才给）；运行中可查看与停止（`POST /api/runs/<id>/stop` 或 `tapjury stop`）；结束时返回报告链接、主要问题、未测范围与单项复测入口；无图形环境仍能读结构化结果；未获修复授权不得修改被测产品；三宿主（Codex、Claude Code、DeepSeek Harness）各自实测记录分开列，未实测明确写“未实测”。
- `docs/hosts/*.md`：更新为 live 流程与各宿主内嵌/链接/终端进度方式；每宿主注明实际验证状态（真实调用记录）或“未实测”。
- TJBridge 同批清理 T-009 m-02（`retest --runs-dir` 位于原运行内先拒绝退出 3）、m-06（过期文案；`tests/cli` 端到端占位改为 `TAPJURY_LIVE_TESTS=1` 门控的真实测试）。
- TJDevice：`GET /api/apps/capabilities`（由 `tapjury.device.capabilities()` 提供）→ `{"desktop":{"status":"blocked|not_verified|ready","via":"freefall","reason":"…","recovery":"…"},"android":{…,"via":"appium"},"ios":{…}}`；官网/启动台展示 App 入口时如实显示缺失条件与继续入口；禁止用网页结果冒充移动端。

## 9. 样例与验收（TJQA T-018 / TJReview T-019）

- `samples/notes-app/`、计划文件与既有验收真值保持不变。
- 新增第二个本地非笔记 Web 样例（如 `samples/<app>/`：本地待办/活动报名类合成数据应用，`server.py` 本地回环，含若干可自动发现的功能入口），仅输入其 URL 运行 `/api/analyze` + 一次真实 run，证明自动规划与通用性。
- `samples/replay-demo/`：来自真实完成的 3 用户 notes-app 运行的**真实工件快照**（`plan.json`、`run.json`、`verdicts.json`、`report.json`、`report.md`、`sessions/**`、`evidence/**`、`live/events.jsonl`；不含 `browser/**`；全部脱敏、合成数据），用于官网“看一次真实回放”与报告演示，标注回放。
- 验收要点（T-018 对同一候选 SHA，真实 Chrome + 真实模型；可用 `TAPJURY_HEADLESS=1` 并注明）：
  1. 从 Web 启动一次（`/api/analyze` → `/api/runs`），从 Skill（`tapjury run --live`）启动一次，各有独立 run_id；单次运行中实况、报告、复测来源一致（run_id 对齐）。
  2. 三窗实况：三名用户并发连续实录（真实事件流+截图，非静态/脚本回放）；点击命中坐标与缩放后画面落点对齐（`viewport` 与 `hit` 校准）；停止生效（停止后无新动作/观察）；重连（断 SSE 带 `since` 重连）不重复事件不重启。
  3. 报告：概览/覆盖/P0-P2 清单/去重/受影响用户/保存前重开对比帧（“北门→东门”）/时间线/勾选/单项复测/版本对比；网页结论与 `report.json`、`report.md`、CLI 退出码一致。
  4. `smoke2-buggy` 历史兼容：N-02 显示阻塞与补测建议（不包装成缺陷）；N-03 并排两帧（step 2 北门+已保存 vs step 4 东门）标注差异；旧轨迹无坐标 → 步骤快照不补造鼠标。
  5. 自动规划：仅输入 notes-app 与非笔记样例 URL 各完成自动规划并实测；普通用户不写 plan.json；无验证标准的探索项单列。
  6. 桌面与手机布局真实截图（官网、实况、报告）；三宿主验证状态如实；脱敏与会话隔离扫描（直播/报告无密钥、主目录路径、登录数据）；退出码/CLI/Markdown/JSON 保持。
  7. 模型连接中断 → 该 case 记 BLOCKED（不硬编码结果、不伪造）。
- 验收提交物：可打开本地地址（`tapjury serve`）、桌面/手机布局实截图、三用户并发实录、报告与复测证据、每宿主验证状态、候选 SHA、未完成项。

## 10. 任务与批次（T-012 拆分）

| 任务 | 负责人 | 依赖 | 范围 |
| --- | --- | --- | --- |
| T-011 升级产品设计 | TJProduct | — | `docs/product/upgrade/**`（进行中） |
| T-012 增量技术契约 | TJLead | T-011 并行 | 本文件、`shared/live.py`、executor 扩展、`Safety.allowed_origins`（本批） |
| T-013 本地 Web 服务与集成 | TJLead | T-012 | `tapjury/server/**`、`tests/server/**`、集成联调 |
| T-009 修复批次（fix3 / fix2 / fix） | TJCore / TJReport / TJWeb | T-012 前 | 已派（`docs/contracts.md` §15） |
| T-014 URL 自动规划 + live 事件发射 | TJCore | T-012 | `tapjury/core/planner.py`、`runner.py` live、`tests/core/**` |
| T-015 执行器几何 + 授权 origin + 多窗实况前端 | TJWeb | T-012 | `tapjury/web/**`、`web/live/**`、`tests/web/**` |
| T-016 品牌资产 + 官网 + 交互式报告页 | TJReport | T-012、T-011 | `web/assets/**`、`web/site/**`、`web/report/**`、`tests/report/**` |
| T-017 `tapjury serve` 子命令 + `--live` + Skill/三宿主 | TJBridge | T-013 接口（契约冻结）、T-014/15/16 | `tapjury/cli.py`、`skills/**`、`docs/hosts/**`、`tests/cli/**` |
| T-018 App 入口与设备能力状态 | TJDevice | T-010 | `tapjury/device/**`、`/api/apps/capabilities` 数据 |
| T-019 升级黑盒验收（Web+Skill 启动、三窗实录、报告） | TJQA | T-013–T-018 | `samples/**`、`docs/qa/**` |
| T-020 同 SHA 独立审查 | TJReview | 候选 | `docs/reviews/**` |

每批最多 3 名执行者；先合 T-009 修复与复审（T-009R），再按批 A（TJCore、TJWeb、TJReport）→ 批 B（TJBridge、TJDevice、TJQA）推进；所有角色本地提交、不 push、不改共享契约与根配置。
