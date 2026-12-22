# TJWeb T-023：真实毫秒级多光标运动、活动帧与 Jev Ultrafast 适配

日期：2026-12-22；工作树：`~/orca/workspaces/TapJury/tjweb`（`role/tjweb`）；
基线：`main` `6854594a07a694db9e349906dcc2e5aaa38eaf2b`。
写入范围仅 `tapjury/web/**`、`web/live/**`、`tests/web/**`、`docs/web/**`；未修改
shared/core/server/cli/report。

## 1. 缺陷数据与根因（来自本机审查 + 本次实测）

审查依据：本机发布前审查报告（仅本地保留，不随仓库公开）。

1. **旧实况页** `web/live/live.js` 只在相邻两个真实落点满足 **≤120ms 且 ≤32px** 时
   做最长 80ms 的线性插值；审查样本 7 次相邻落点满足条件数为 **0**。也就是说
   真实移动从未被播放，光标只是从一个落点跳到下一个落点。
2. **旧执行器** `tapjury/web/executor.py` 的 `click/fill/select` 直接向目标中心
   调用 `page.mouse.click`/`fill`/`select_option`，没有真实的指针移动过程，也没有
   毫秒级轨迹样本；`ActionResult.meta` 只有 `hit`/`focus`/`element_box`。
3. 事件时间戳只有秒级 `Observation.ts`（ISO 字符串），无法驱动毫秒级轨迹回放；
   且上游 runner 的 live `action` 事件只透传 `hit/focus/scroll/element_box`，
   尚未透传 `moves`（见 §4 契约建议；该文件不在 TJWeb 写入范围）。

## 2. 解决方案（已实现并在真实 Chrome 验证）

### 2.1 执行器真实移动 + 移动后复验（`tapjury/web/executor.py`）

- **真实 CDP 输入**：每次目标动作（`click` / `fill` / `select`）前，通过
  `Input.dispatchMouseEvent`（`type="mouseMoved"`, `button="none"`, `buttons=0`）
  从**真实当前指针位置**（会话首个动作从视口中心 640,400 开始；之后始终是上一次
  真实落点）出发，按 `easeInOutCubic` 缓动真实派发鼠标移动。
- **时长与采样**：目标时长 `min(360, max(120, 120 + distance*0.18))` ms；基础分段
  8（<80px）/10（<250px）/12（<600px）/14（更远），加 t=0 起始点共 **9–15 个
  真实采样**（悬停布局变化纠正时外加 1–2 个真实纠正采样）。每个采样是
  `[x, y, t_ms]`，`x/y` 为视口 CSS 像素、`t_ms` 相对本次移动起点、单调递增整数；
  最后一个采样严格等于真实目标中心，并派发真实 `mouseMoved`，随后才真实点击/聚焦。
- **移动后复验**：移动结束后重新解析目标（节点仍连接、可见、可用、在视口内、
  `document.elementFromPoint` 命中目标）；若悬停导致布局位移（如 hover 后位移的
  按钮）超过 0.5px，向新中心再派发一次真实移动并复验一次；若第二次仍移动、被遮挡
  或节点消失，按原 stale 规则返回 `ok=False, error="stale target: …"` + 新观察/
  截图，**不执行**点击/输入/选择。`fill`/`select` 的只读/可编辑/选项安全校验在
  移动前完成，不产生副作用。
- **`ActionResult.meta`**：
  - `click` / `select`：`{"hit": {"x","y"}, "element_box": {...}, "moves": [[x,y,t_ms],…]}`
    （`hit` 与最后采样完全相等）；
  - `fill`：`{"focus": {"x","y"}, "element_box": {...}, "moves": [[x,y,t_ms],…]}`
    （无 `hit`；`focus` 与最后采样完全相等，展示到字段的移动）；
  - 既有 `hit/focus/element_box` 字段与语义保留；stale/安全阻断失败不伪造
    `hit/focus/moves`。
- **测试** `tests/web/test_web_executor.py::
  test_real_pointer_moves_millisecond_samples_and_hover_reverification` 使用本地
  `/motion` fixture 验证：真实 mousemove 事件数、时间/坐标范围、跨动作起点衔接、
  hover 位移纠正、hover 遮挡与 hover 消失 stale 不点击。

### 2.2 实况页按真实毫秒采样播放（`web/live/live.js`）

- 删除旧 `≤120ms 且 ≤32px` 插值前提；新增 `normalizeMoves` / `sampleMoveAt` /
  `startMoveAnimation`：按 `action.data.moves` 的 `t_ms` 用 `requestAnimationFrame`
  在真实采样点之间插值播放；结束位置严格落在 `moves` 最后一点，再落到
  `data.hit`/`data.focus`。
- 点击/选择涟漪在**移动结束到达真实 `hit` 时**触发（不是提前在旧位置）；
  `fill` 的焦点框与 `scroll` 指示仍按真实 `focus`/`scroll` 同步；F-04 规则保持
  （只有当前 step 最近一次 `fill` 拥有焦点框，非 `fill`/新观察清除）。
- **旧事件/回放兼容**：无 `moves` 的旧事件只把光标静态放在真实 `hit` 落点
  （或已有真实 `focus`），绝不编造中间点；无移动的旧点击仍有真实 `hit` 涟漪。
  减弱动效/回放拖动/暂停时同样不播放伪造轨迹，直接静态定位。
- 继续使用按必测 `case_id` 的独立窗口、身份色与姓名标签；等待/排队/停止沿用
  真实事件状态，不生成假进度。
- **测试** `tests/web/test_live_page.py::
  test_live_page_plays_real_millisecond_moves_and_old_events_static` 在真实 Chrome
  中验证：新事件 rAF 中间采样 ≥2 个不同中点、终态与 `hit`/`focus` 一致、涟漪时序；
  旧无 `moves` 事件静态；静态检查断言旧阈值代码已不存在且存在新播放函数。

### 2.3 活动帧策略与三用户并发实测

- **当前活动帧 = 步骤级证据帧**：每次 `observe` / 动作后的新观察写
  `evidence/<case_id>/step-<step:04d>.png`（真实视口 PNG）；没有空闲轮询截图，
  没有定时器空转截图。三用户并发 4 个动作各产生 5 张帧（step 0..4），共 15 张；
  空闲 **1.20s 内新增帧 0**（文件列表、大小、mtime 全部不变）。
- **测试**：`tests/web/test_three_user_motion.py::
  test_three_users_concurrent_real_moves_active_frames_and_idle`，命令
  `TAPJURY_HEADLESS=1 uv run pytest tests/web/test_three_user_motion.py -q -s`。
  环境：真实 Chrome 无头、固定 1280×800、DSF1、本地 `/motion` fixture、三个独立
  持久化 profile `browser/CONC-01..03/`、并发线程各驱动一个独立 `WebSession`。
- **实测数据（2026-12-22 本次运行，JSON 记录于测试输出）**：

| 用户/案例 | 动作墙钟耗时 ms（click, fill, select, click） | 活动帧间隔 ms（step0→4） | 指针采样数 | 移动跨度 ms |
|---|---|---|---|---|
| U1 / CONC-01 | 354.8, 317.0, 300.6, 349.5 | 355, 317, 300, 350 | 13, 11, 11, 14 | 224, 174, 171, 220 |
| U2 / CONC-02 | 359.2, 317.5, 300.3, 348.7 | 359, 318, 300, 349 | 13, 11, 11, 14 | 223, 170, 169, 219 |
| U3 / CONC-03 | 359.8, 317.2, 297.2, 351.6 | 360, 317, 297, 352 | 13, 11, 11, 14 | 228, 170, 170, 221 |

  - 并发度：`max_concurrent_users = 3`，不同用户动作时间窗重叠对数 `21`；
    三会话真实并行执行（不是串行排程）。
  - 动作墙钟总范围 **297.2–359.8 ms**；指针采样总计：每次 13/11/11/14 个
    （基础 9–15 + 起点），单次移动跨度 169–228 ms。
  - 隔离：三个 profile 目录存在且互异；三用户各自输入独立文本
    `三用户并发-1/2/3`，最终状态各自保持自己的输入，无串号；证据目录
    `evidence/CONC-01|02|03/step-0000..0004.png` 各自独立。
  - 单用户真实采样示例（U1 step1 click，从视口中心到按钮中心 190,142）：
    `[[640.0,400.0,0],[638.96,399.4,34],[631.67,395.22,56],[611.88,383.88,73],
    [573.33,361.78,92],[509.79,325.35,108],[415.0,271.0,124],
    [320.21,216.65,141],[256.67,180.22,159],[218.12,158.12,174],
    [198.33,146.78,190],[191.04,142.6,207],[190.0,142.0,224]]`
    （单位 px/相对 ms；末点 = 真实 `hit`）。
  - **成本**：每活动步骤 1 次 DOM 快照 + 1 张视口 PNG（大小随页面内容变化）；
    空闲期 0 次截图、0 次新帧。相比连续录屏/10fps 抓帧（3 用户约 30 PNG/s）成本
    低得多，且足够驱动实况页用真实 `moves` 做 60fps 客户端插值。建议默认保持
    步骤级帧；如后续需要连续活动帧，只在明确的 active 窗口内按 2–4fps 抓帧并
    在动作/等待后自动停止。

## 3. Jev Ultrafast 官方接口核对与适配（`tapjury/web/jev.py`）

### 3.1 上游核对结论

- 官方仓库：<https://github.com/browser-use/jev-ultrafast>，固定提交
  `86e0096bf086cc327dccfc365e6cf06af38ac7e6`（MIT，`Copyright (c) 2026 Browser Use`）。
  已核对 `README.md`、`jev_ultrafast/{agent.py,model.py,questions.py,browser.py}`、
  `snapshot.js`、`pyproject.toml` 与仓库根 `LICENSE`。
- **README 说明**：Jev Ultrafast 已并入 Browser Use 的 ultrafast 模式
  （Hosted 入口，上游示例 `Agent(task, mode="ultrafast")` / `bu-ultrafast`）。
  TapJury **不** 使用上游 cloud Agent、Browser Use 云浏览器、browser-harness
  daemon 或上游 Agent 自带模型作为开发/执行模型；只按上游公开的 TypeSafe
  System One 协议调用动作选择接口，由本仓库 Playwright 隔离执行器真实复验并执行。
- **凭据与配置**（仅运行时环境变量/调用方注入，不打印、不落盘、不进仓库）：
  - Jev：`JEV_API_KEY`（兼容上游 `TYPESAFE_API_KEY`）→
    `Authorization: Bearer <key>`；端点 `JEV_ENDPOINT`（默认
    `https://api.typesafe.ai/v1/systemone`，兼容 `TYPESAFE_ENDPOINT`）；
    模型 `JEV_MODEL`（默认 `jev-latest`，兼容 `TYPESAFE_MODEL`）；
    超时 `JEV_TIMEOUT_S`（默认 25s）。
  - 文字值模型（OpenAI 兼容）：`JEV_TEXT_API_KEY`（兼容 `TEXT_MODEL_API_KEY`）；
    `TEXT_MODEL_BASE_URL` 默认 `https://api.deepseek.com/v1`；`TEXT_MODEL`
    默认 `deepseek-chat`；`TEXT_MODEL_REASONING=none` 时发送
    `reasoning={"enabled": false}`；默认 DeepSeek 主机发送
    `thinking={"type": "disabled"}`，其他主机发送 `reasoning={"effort": "low"}`。
- **请求格式**（与上游 `model.py` 对齐）：单次 POST JSON
  `{model, state:{page:{url,title,text<=6000}, elements:[{index,role,label,value,
  operations,options?}], recent_actions:[最近10条]}, questions:{operation,
  click_target?, type_text_target?, select_target?}}`。
  `questions.action.type="choice"`，criteria 为本地元素/操作；指令文本原样移植
  `questions.py` 的 `NEXT_ACTION` / `TARGET` / `TEXT_VALUE`。元素索引从 1 开始，
  每个操作只提供自己的合法目标集合（select 选项为 `index:ordinal`），`WAIT`
  作为控件操作；未提供的操作不生成对应 target 问题。
- **响应格式与校验**：`answers.operation` 与所选操作的
  `answers.<op>_target` 必须通过从上游 `model.validate_choice` 原样移植的严格校验：
  choice ∈ 合法 id；probability 键集合 == id 集合且正好覆盖；所有数值类型为
  int/float（拒绝 bool）、有限、在 [0,1]；概率和 |Σ−1| < 0.02；选中项概率 ≥
  最大值 − 1e-6；confidence 在 [0,1]。未选中的 target 头不参与校验（上游行为）。
  任何校验失败 → `JevProtocolError(status="incompatible")`，不返回/不执行动作。
- **重试与错误分类**（与上游 `model.post_json` 对齐）：仅 HTTP **429 / 529 / 503**
  重试，最多 3 次尝试，退避 `0.5 * 2^attempt` 秒（0.5s、1.0s）；401/403 →
  `auth_failed`；402 → `insufficient_balance`；429 重试耗尽 → `rate_limited`；
  其他 HTTP 状态码（含 500）立即报错；**3xx 拒绝跟随**（自定义 no-redirect
  opener，避免把 Authorization 转发到新地址）；超时 →
  `JevConnectionError(status="timeout")`；连接失败 → `connection_error`；
  非 JSON/缺 `answers` → `incompatible`。**任何失败都不静默回退到其他动作模型，
  不返回动作，由调用方按 BLOCKED 记录显式阻塞。**
- **本地映射与执行**：`JevDecision.action` 映射为本地 `tapjury.shared.executor.Action`：
  `CLICK` → `click(target=eN)`；`TYPE_TEXT` → `fill(target=eN, text=文字模型值)`；
  `SELECT` → `select(target=eN, value=选项值)`（选项表由调用方提供已观察的真实
  `options` 映射，不由模型编造）；`WAIT` → `wait`；`DONE`/`BLOCKED` 仅映射为对应
  终结动作。动作只由 `WebSession.act` 在自己的真实 Chrome 会话中重新校验命中、
  真实移动并执行。
- **文字值**：`field_context` 格式与上游 `field_text` 对齐（goal、field
  label/role/value、page title/text[:6000]、最近 6 条动作）；响应必须为严格
  JSON `{"text": 非空字符串 ≤2000}`（`{"text": null}`/缺键/多键/超长/非 JSON
  均报错，不输入任何内容）。文字模型缺 Key/失败/非法输出同样阻断，不硬编码猜测值。
- **凭据保护**：`JevConfig`/`JevTextConfig` 的 `api_key` 字段 `repr=False`，
  `repr`/`str` 只显示 `api_key=set|missing`；请求体、`JevDecision`、异常消息均不含
  key；错误路径不链式暴露底层异常内容（`from None`）；测试用哨兵密钥断言
  key 不出现在请求体、配置/决策字符串、错误 repr/str 中。开发者真实 key 不入库。

### 3.1.1 连接探测 `probe_connection`（T-033，供 TJCore T-034 调用）

`from tapjury.web.jev import probe_connection`：

```python
probe_connection(
    api_key: str,
    model: str = "jev-latest",
    endpoint: str = "https://api.typesafe.ai/v1/systemone",
    timeout: float = 10.0,
    *, sleep=time.sleep,
) -> {"status": str, "message": str, "http_status": int | None, "latency_ms": int}
```

- 用与真实调用相同的 System One 协议发一个最小单请求（`state.page` 为空
  `about:blank`、`elements=[]`、只含 `operation` 问题，criteria 为 `DONE` /
  `BLOCKED`），不跟随重定向，超时上限 10s。
- 200 响应须含 `answers.operation` 并通过上游 `validate_choice`（id 集合
  `{DONE, BLOCKED}`；`model` 若存在须为非空字符串）才判 `connected`，否则
  `incompatible`。`status` 取值仅 `connected | auth_failed | insufficient_balance |
  rate_limited | timeout | incompatible | error`；函数不抛异常，`message` 不含
  API Key；`latency_ms` 为整体探测耗时。缺 Key/端点无效返回 `error`。

### 3.2 真实调用状态（必须明确）

**真实 Jev 调用未实测，缺凭据。** 本机环境没有配置 `JEV_API_KEY` /
`TYPESAFE_API_KEY`（也未索取、未打印任何真实密钥），因此：
- HTTP stub 单测 52 项覆盖上述请求/响应/校验/重试/超时/错误分类/映射/文字模型/
  凭据防泄漏、`probe_connection` 连接探测，以及“判定 → 真实 Chrome 执行器复验并执行”的集成测试（stub 只替代
  远端 HTTP，不替代本地 Chrome）。
- `test_live_jev_call_when_credentials_configured` 被显式 skip，原因：
  `真实调用未实测，缺凭据：需 TAPJURY_LIVE_TESTS=1 且 JEV_API_KEY`。
- 有凭据时的真实调用命令：
  `TAPJURY_LIVE_TESTS=1 JEV_API_KEY=... uv run pytest tests/web/test_jev.py -q -k live_jev`。
  在取得授权测试凭据并实际跑通前，不宣称已与 TypeSafe 线上接口联调成功。

### 3.3 残余边界

- **Runner 透传 `moves`（阻塞端到端实况播放）**：`tapjury/core/runner.py`
  `_live_action` 当前只复制 `hit/focus/scroll/element_box`，未复制
  `meta["moves"]`。前端与执行器均已就绪，但真实运行经 SSE 推到实况页前需要
  TJLead 在 runner 增加透传（见 §4），否则实际事件到达实况页仍为无 `moves` 的
  旧形状，只能静态落点。TJWeb 按写入范围未修改 `tapjury/core/`。
- **Jev 线上协议漂移/额度/网络**：等待授权凭据后真实调用才能确认；当前按固定
  commit 源码对齐，未验证线上真实返回的额外字段或限流行为。
- **`select` 选项来源**：`Element` 契约只含 id/role/name/value，适配器要求调用方
  传入已观察的 `options`（键为元素 id/name）；无可信选项时不生成 `SELECT` 目标，
  不猜测下拉值。后续若扩展观察契约带 options，可直接接入同一接口。
- **上游控件操作范围**：上游 README/snapshot 还列出 `SCROLL_UP` / `SCROLL_DOWN`
  滚动控件，但 TapJury 共享 `Action` 契约没有 scroll 动作（实况页的 `scroll`
  仅是动作 meta 指示），本地 `/motion` 观察也不生成滚动控件，因此适配器当前只
  提供 `WAIT` 控件操作，`DONE`/`BLOCKED` 照常；若后续契约增加滚动动作，可在
  `_build_action_space` 的 controls 中扩展映射。
- **活动帧为步骤级**：不提供连续视频帧；实况页的平滑来自真实 `moves` 采样的
  客户端 rAF 插值，不伪造中间动作。
- 其他：不处理跨域/验证码/真实支付；`press_key` 无指针移动，`moves` 为空；
  多用户并发实测为 3 个独立 Chrome 会话（更高并发的内存/CPU 成本未测）。

## 4. 给 TJLead 的共享/契约建议（需 shared/core/server 侧改动，未越界修改）

1. **`meta.moves` 透传到 live action 事件（P0）**：在
   `tapjury/core/runner.py::_live_action` 的 `data` 中增加
   `"moves": validate_moves(meta_dict.get("moves"))`，保留
   `[[x,y,t_ms],…]`（数值有限、t 单调、≤视口、末点==hit/focus 可校验）；旧运行
   无该字段保持缺省（实况页已兼容为静态真实落点）。
2. **事件时间/活动帧字段（P1，推荐）**：
   - `action.data.t_ms`：运行相对单调毫秒时间戳（事件被 runner 记录时），用于
     多用户统一时间轴与回放排序，不改现有 ISO `ts`；
   - `action.data.duration_ms`：动作墙钟耗时（本次实测 297–360ms），供活动帧/
     轨迹展示；
   - `action.data.moves` 保持**动作内相对 ms**（t=0 起），与 `duration_ms` 一致；
   - `observation`/快照帧保留 `screenshot` + `step`；如契约增加 `frame_kind`
     （`step`/`verdict`）与 `frame_ts_ms` 可帮助回放精确对齐活动帧；当前步骤级
     `evidence/<case>/step-XXXX.png` 已足够，默认不新增空闲抓帧。
3. **Jev/文字模型结果记录（P1，推荐）**：在模型决策事件中记录
   `provider:"jev"`、`model`、`operation`、`choice`、`element_id`、`confidence`/
   `probabilities`、`latency_ms`、`text_model` 元数据；失败时记录
   `blocked_reason/status`（如 `missing_config/auth_failed/timeout/incompatible`），
   **绝不记录 API Key、Authorization 头或请求原文中的密钥**。缺凭据/失败按
   BLOCKED，不回退到其他动作模型。
4. **模型配置隔离**：开发者测试凭据只经运行时环境/受保护配置注入，不下发公网
   用户；用户自定义配置由服务端安全存储/代理，浏览器端与日志不回显明文 Key。

## 4.1 T-033 审查加固：执行器运行时 DNS/IP 复验（V-03）

- `WebSession` 读取 `<run_dir>/plan.json` 的 `safety.require_public_ips`（仅 JSON
  `true` 生效；缺省/损坏/非布尔为 `False`）。默认模式（False）行为与 T-023 完全
  一致，不做额外 DNS 查询。
- 为 True 时，在 CDP Fetch 守卫（主页面、每一跳 3xx 重定向、子资源、OOPIF/worker
  子 target）与 `route_web_socket` 守卫的**放行判定前**，对每个 http(s)/ws(s)
  请求 URL 取 hostname，调用
  `tapjury.shared.safety.resolve_public_host(host, getaddrinfo=socket.getaddrinfo)`
  ——**每次请求重新解析，无正缓存**（避免 DNS 重绑定复用旧公网答案）；解析失败
  或任一地址非公网单播（回环/私网/链路本地/元数据/保留/多播/未指定/IPv4-mapped
  等）→ `Fetch.failRequest("BlockedByClient")`（WS 不连接并 `close(code=1008)`），
  脱敏 URL 记入 `blocked_requests`（≤5），顶层导航记入 blocked navigation。
  `about:`/`data:`/`blob:` 仍按原规则直接放行；非 http(s) 其他 scheme 仍阻断。
- **已知残余（N-10，DNS check-then-use）**：运行时对每个请求/重定向/子资源/OOPIF/WS
  都用 `resolve_public_host` 重新解析并拒绝非公网地址，但校验查询与 Chromium 自身
  连接解析是两次独立 DNS 查询，校验结果未与浏览器连接解析绑定（未把已校验 IP
  固定给浏览器，未使用 host-resolver-rules/连接层 IP 校验），短 TTL DNS 重绑定仍
  存在“校验时公网、浏览器解析时私网”的竞争窗口；现有测试用假解析器模拟第二次
  查询失败，未覆盖检查组与浏览器视图不一致的真实时序。生产部署应以出站网络策略
  限制访问私网/元数据网段作为纵深防御。
- 初始 `start_session` 入口导航与 `open_app` 新页面入口都在 `Fetch.enable` 之后
  `goto`，因此同样经过该守卫；被阻断时 `start_session` 抛
  `WebExecutorError("blocked out-of-scope navigation: …")`，`open_app` 返回
  `ok=False, error="blocked out-of-scope navigation: …"` + 新观察（closed）。
- 测试 `tests/web/test_require_public_ips.py`：
  - 单测：解析器首次公网、二次 127.0.0.1（模拟重绑定）→ 第二次请求被阻断且每次
    重解析；私有/回环/元数据/IPv4-mapped/无 DNS 全部阻断；子 target 与 WS
    路径阻断（1008）；默认模式不调用 DNS 守卫；
  - 真实 Chrome：`http://localhost:<port>/motion` 在 `require_public_ips=True`
    时入口被阻断（服务端 0 请求），False 时正常；重定向、子资源、OOPIF iframe、
    WebSocket 在允许 origin 但主机名解析非公网时全部阻断且无网络请求；`open_app`
    入口在 DNS 变为非公网后同样被阻断。

## 5. 验证命令与结果

```bash
TAPJURY_HEADLESS=1 uv run pytest tests/web/test_jev.py -q        # 52 passed, 1 skipped（真实 Jev 缺凭据）
TAPJURY_HEADLESS=1 uv run pytest tests/web/test_three_user_motion.py -q -s   # 1 passed（三用户并发实测）
TAPJURY_HEADLESS=1 uv run pytest tests/web/test_require_public_ips.py -q   # V-03 单测 + 真实 Chrome
TAPJURY_HEADLESS=1 uv run pytest tests/web -q                    # 验收命令
```

（全套 `tests/web` 与仓库完整测试结果见本次提交回报。）
