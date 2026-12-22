# TapJury 增量契约 v3：v2 发布升级（Swarm 官网、真实毫秒光标、用户自带模型、发布与云端边界）

T-025 · 负责人 TJLead · 2026-12-22 · 基线 main `fb5d1cf`（其前 `6854594` 记录品牌资产基线指纹）
依据：本机发布需求与审查报告（仅本地保留，不随仓库公开）。与 v1/v2（`docs/contracts.md`、`docs/contracts-live.md`）冲突处，以本文件为准；未覆盖部分继续有效。`schema_version` 仍为 1，新增字段一律向后兼容（缺省可忽略）。

## 1. 基线、品牌与不变项

- 品牌资产 `web/assets/brand/{favicon.svg,logo-mark.svg,logo-mark-dark.svg,logo.svg}` **路径与内容保持原样**（基线 sha256 见 `docs/v2/brand-baseline.sha256`，发布前复核）。不得复制参考站（`califa.github.io/swarm-site`）代码、素材、商标或版式。
- 旧运行（含 `.tapjury/runs/ui-audit-142711`、`ui-audit-142816` 与 `samples/replay-demo`）只读保留：旧事件无 `moves` 时不得伪造中间指针点；两轮自测样例作为判定回归依据（`ui-audit-142711` 缺检查点引用 → 有限重判后仍缺则 BLOCKED，不放宽）。
- 开发模型路由不变：TJProduct=codex，其余=claude（DeepSeek 兼容）。产品内用户配置的测试模型（DeepSeek/Jev）与开发 Bot 模型分离。

## 2. Live 光标、毫秒时间与活动帧（v3 扩展）

- 每个 live 事件新增 `ts_ms`（UTC 整数 Unix epoch 毫秒；`tapjury.shared.live.LiveJournal.emit` 已自动写入）；`ts` 保留。工具：`tapjury.shared.paths.utc_now_ms()` / `epoch_ms()`。
- `action` 事件 `data` 新增（可选，向后兼容）：
  - `moves`: `[[x, y, t_ms], …]` —— 该动作执行的真实指针移动采样（CSS px，`t_ms` 为相对该动作开始的毫秒整数，递增）；终点与真实 `hit`/`focus` 一致；旧执行器/无移动动作缺省。
  - `t_ms`（动作开始相对 run 开始的毫秒，可选）与 `blocked_requests`（透传 `ActionResult.meta`，脱敏 ≤5）。
  - TJCore runner 必须把 `ActionResult.meta` 中的 `moves`（以及 `blocked_requests`）原样（脱敏后）写入 live `action.data`；`action.description` 规则不变。
- `observation` 事件 `data.screenshot` 即该 step 的活动帧（`evidence/<case>/step-XXXX.png`，低延迟、`app_state=open` 时必有）；`viewport` 已有。旧回放无 `moves` 时 `web/live/live.js` 只显示真实落点静态标记（不补造中间点）；新运行按 `moves` 的 `t_ms` 采样路径播放，**不再以“相邻落点 ≤120ms 且 ≤32px”作为移动前提**。
- 指针移动必须由执行器在真实浏览器中受控执行（CDP `Input.dispatchMouseEvent` `mouseMoved` 分段），移动到目标后复核命中元素仍在原位且可见再点击；禁止随机坐标、脚本假点、录制动画冒充实时。静止时减少采集。
- `status` 状态与“等待模型时停下并显示原因”不变；三窗/五窗、手机缩略条、停止/重连/回放规则沿用 `contracts-live.md`。

## 3. 用户自带模型与凭据（DeepSeek + Jev Ultrafast）

- 职责：`deepseek` 负责规划（auto_plan）、AI 用户操作决策、判定/复核；`jev`（可选）负责浏览器动作选择与目标定位，本地隔离执行器复核并执行，文本值由已配置的文字模型提供。仅复用 `snapshot.js` 不得标称“已调用 Jev”；Jev 故障/未配置不得静默改用其他动作模型；未启用 Jev 时不要求 Jev 凭据。
- 后端接口（已实现于 `tapjury/core/models.py`，T-024）：`ModelConfig`（`provider/model/api_key/base_url/endpoint/timeout`，`repr`/`str` 不含凭据）、`test_connection(kind, config)`（状态：`connected|missing_config|auth_failed|insufficient_balance|rate_limited|timeout|incompatible|error`，≤10s，不跟随重定向，消息脱敏）、`make_llm_client(config)`（传入配置时**不读** env；仅 `config is None` 回退 `from_env` 本地默认）；`auto_plan(...)`、`run_plan(...)` 接受可选 `model_config=` 注入。
- **服务端模型 API（T-026，TJLead 实现）**：
  - `POST /api/models/test`：body `{"kind":"deepseek"|"jev","config":{"api_key","model"?,"base_url"?,"endpoint"?}}` → 200 返回 `test_connection` 结果（不含密钥）；无状态：服务端不存储、不写日志、不回显 `api_key`；沿用现有 POST CSRF/Origin/Host 守卫。
  - `POST /api/analyze`：body 可选 `model_config`（`{"deepseek":{…},"jev":{…}|null}`）；服务器校验形状（字符串、长度上限，不打印内容），传给 `auto_plan(..., model_config=…)`；缺 deepseek 配置返回 400 `missing_model_config`；`--public` 模式强制要求。
  - `POST /api/runs`、`POST /api/runs/<id>/retest`：body 可选 `model_config`。服务器将其写入仅属主可读的临时文件 `<runs_dir.parent>/secrets/<run_id>.json`（目录 0700、文件 0600，位于 runs_dir 与仓库之外；**绝不进入命令行参数、runs 工件或日志**），通过子进程环境变量 `TAPJURY_MODEL_CONFIG_FILE=<路径>` 传递；CLI/runner 启动时读取并用于该次运行的 planner/LLM 调用，运行结束（含异常/停止）后删除该文件；服务器不保留、不打印密钥。缺 `model_config` 且环境无可用本地开发凭据时返回 400 `missing_model_config`。
  - `--public` 模式（`ServerConfig.public_mode`，CLI `tapjury serve --public`）：拉起 run 子进程时从子进程环境移除 `TAPJURY_LLM_*`、`ANTHROPIC_*`、`DEEPSEEK_API_KEY`、`JEV_API_KEY` 等开发凭据；任何依赖环境凭据的 analyze/run 直接 400 `missing_model_config`。本地默认（非 public）保留环境回退以兼容既有测试与本地开发。
- **密钥卫生（硬规则）**：真实密钥只来自用户在模型设置界面的安全输入（页面内存，默认仅当次页面会话有效，可替换/断开/立即清除）或授权秘密存储；禁止进入 URL、localStorage、sessionStorage、模型提示、截图、报告、live 事件、日志、命令参数、Git、静态包、Bot 群聊；错误消息与日志一律脱敏；测试连接与模型请求只向对应供应商的可信地址发送凭据（拒绝 3xx 重定向）；开发者个人密钥不得随公共服务分发给公网用户。

## 4. 会话、公私有隔离与公网/本地边界（service 端，T-026）

- **本地模式**（默认，绑定 127.0.0.1，无 `--public`）：保持 v1/v2 行为（单用户、无登录、仅回环目标、`--allow-remote` 默认关），不得直接暴露公网。
- **公网模式**（`--public`，部署在云服务器可信 HTTPS 之后）：
  - 会话：首次访问或 `POST /api/session` 签发 HMAC 签名的 `HttpOnly; SameSite=Lax; Secure` Cookie `tj_session`（密钥 `TAPJURY_SESSION_SECRET`，未设则进程随机，不写日志）；每次 `POST /api/runs` / `retest` 记录 `owner_session` 到 `<runs_dir.parent>/sessions/<run_id>.json`；`/api/runs` 只列本会话运行 + 公共回放；`/api/runs/<id>*`、`/runs/<id>/**`、live SSE、report、stop/handle/retest 仅 owner 可访问（跨会话一律 404，不泄露存在性）；`replay-dir` 演示与 `samples/replay-demo` 为只读公共资产；停止/处理/复测不改变他人运行。
  - 目标边界：公网模式仅接受**公网 http(s) 目标**——服务端解析目标域名并拒绝 loopback/私网/链路本地/保留段/云元数据（169.254.169.254 等）与非法 scheme；生成的运行计划 `safety.allow_remote=true` 且 `allowed_origins` 仅含经校验的公网 origin；执行器对每一跳重定向与子资源目标执行同样校验（DNS 解析结果校验，防重绑定），阻断私网/回环/链路本地/元数据；不得访问云服务器本机或内网。
  - 访客 localhost、桌面 App、Android/iOS 真机只能经访客本人明确连接的本地执行器（本机 `tapjury serve` 本地模式）运行；云服务不代访客访问其 localhost；App 页只展示真实能力状态与下一步，技术诊断折叠。
  - 官网案例固定为随发行版发布的脱敏演示/回放（`samples/replay-demo`），**不得随访客私有运行变化**；禁止无限递归自测（测试目标白名单 + 演示数据只读 + 运行上限）。
  - 资源与费用上限：并发运行数、每运行用户数（≤3 并发线程）、步数上限、事件与工件大小上限、单 IP/会话速率限制；运行目录留存期与清理（私有运行按 TTL 清理，不对外提供历史全量目录）。
- **T-026 实现注记（已合入 `tapjury/server`）**：`tapjury serve --public` 启用公网模式；环境 `TAPJURY_PUBLIC_ORIGIN`（逗号分隔的可信公网 origin，如 `https://tap.example.com`）决定 Host/Origin 白名单，`TAPJURY_SESSION_SECRET` 为会话签名密钥（缺省进程随机）。`/api/models/test` 为无状态探测（校验凭据后即弃、不回显、不落盘）；`/api/analyze|runs|retest` 的 `model_config` 经校验后：`analyze` 以显式凭据调用 planner（不改写 env）；`runs|retest` 写入 `<runs_dir.parent>/secrets/<run_id>.json`（目录 0700、文件 0600、含 `model_mode`），仅通过子进程环境变量 `TAPJURY_MODEL_CONFIG_FILE` 传递路径（同时设 `TAPJURY_MODEL_CONFIG_EPHEMERAL=1` 表示该文件由服务端创建、子进程 CLI 用毕须删除；服务端写文件时顺带清理 24h 前的陈旧 secrets 文件），子进程环境在 public 模式移除全部开发凭据变量（`TAPJURY_LLM_*`、`ANTHROPIC_*`、`DEEPSEEK_API_KEY`、`JEV_API_KEY`、`TYPESAFE_API_KEY`、`OPENAI_API_KEY`）；公网模式下接受凭据的请求必须带可信代理头 `X-Forwarded-Proto: https`（否则 403 `https_required`）。Owner 记录位于 `<runs_dir.parent>/sessions/<run_id>.json` 与 `<analyses_dir>/<analysis_id>.owner.json`；跨会话访问运行/事件/报告/证据/停止/处理/复测一律 404；replay 公共只读。公网模式 `/api/analyze` 与 `/api/runs` 目标需为可解析到公网单播地址的 http(s) URL（拒绝回环、私网、链路本地、保留段、云元数据 169.254.169.254；DNS 解析任一地址不满足即拒）。
- **v3.1 审查加固（T-032 V-01～V-11）**：
  - **V-02 凭据只发可信端点**：公网模式 `model_config`/`/api/models/test` 中 `base_url`/`endpoint` 若出现，必须 https 且主机属于供应商白名单（DeepSeek `api.deepseek.com`、Jev `api.typesafe.ai`，禁 userinfo/query），否则 400 `model_endpoint_not_allowed`；未提供时用核心默认受信地址。
  - **V-03 运行时 DNS 复验**：`Safety.require_public_ips`（需 `allow_remote=true`；公网模式服务端强制置真）——执行器对每一跳请求/重定向/子资源/iframe/WebSocket 在放行前重新解析主机名并要求全部地址为公网单播（`tapjury.shared.safety.resolve_public_host`），否则阻断并记入 `blocked_requests`；`auto_plan(..., require_public_ips=True)` 观察阶段同样生效。
  - **V-04 公网资源治理**：公网模式用户 ≤ `TAPJURY_PUBLIC_MAX_USERS`(5)、必测 ≤ `TAPJURY_PUBLIC_MAX_CASES`(6)、总 case ≤ `TAPJURY_PUBLIC_MAX_TOTAL_CASES`(10)、`max_steps` ≤ `TAPJURY_PUBLIC_MAX_STEPS`(30)；同时活跃运行数 ≤ `TAPJURY_PUBLIC_MAX_RUNS`(1，超限 429 `too_many_runs`)；每会话速率限制 `TAPJURY_PUBLIC_RATE_LIMIT`(8 次/`TAPJURY_PUBLIC_RATE_WINDOW` 300s，超限 429 `rate_limited`)；TTL 清理 `TAPJURY_PUBLIC_RUN_TTL_HOURS`(12h，后台线程每 60s 清理过期运行/分析/secrets/sessions)；目标主机为 `TAPJURY_PUBLIC_ORIGIN` 自身时拒绝（400 `target_not_allowed`，防递归自测）。
  - **V-01/V-06/V-07**：主 CLI `tapjury serve --public` 与 `python -m tapjury.server --public` 等价；公网 `GET /api/runs/<id>/retests` 跨会话 404；公网 `/api/health` 的 `runs_dir` 为 null。
  - **V-05 Jev 运行接入**：`run_plan`/`auto_plan` 在 `model_config` 含 `jev` 时必须真实调用 `tapjury.web.jev.JevActionSelector` 选择动作与目标（文本由已配置文字模型提供，本地执行器复核执行）；Jev 故障/不可用不得静默回退，记 BLOCKED；`run.json.model_mode` 记录 `deepseek` 或 `deepseek+jev`；`core.models.test_connection("jev")` 使用 TypeSafe System One 协议探测（经 `tapjury.web.jev.probe_connection`）。未配置 Jev 时不要求 Jev 凭据、保持 DeepSeek 单独模式。
  - **V-08 边界**：公网目标仍只允许 entry origin（及经校验的 allowed_origins）；真实公网站点的第三方 CDN/字体/跨域 iframe 会被拦截、Service Worker 被禁用，需在公网验收记录中如实说明。

## 5. 发布与部署（授权流程，T-030）

验收（TJQA）与独立审查（TJReview）对同一候选 SHA 通过后，由 TJLead 单独执行：

1. GitHub：核对工作树/远端分支/候选 SHA；排除本机审查文件（`04-*.txt/.md`）、`.tapjury/**`、密钥、私人路径、浏览器资料、用户截图与非脱敏工件；补根 README（安装、模型配置示例、Skill、实机演示、部署）；使用 SSH `git@github.com:jerrystark7/TapJury.git` 推送 `main`（不强推），核对远端 SHA 与提交链接；推送成功与部署成功分别核验。
2. 腾讯云目标主机（经 Orca 已连接 SSH 主机，`root@`；登录密钥与主机指纹仅保存在本机，密钥权限 0600，禁止输出/复制/上传/提交私钥）：先只读盘点现有站点/端口/代理/证书/磁盘，保留其他服务；独立目录 + 非特权用户 + 反向代理 + 可信 HTTPS（无可信证书前不开放密钥输入或真实任务）；进程管理（systemd）、回滚（上一版本目录 + 切换/重启脚本）、日志脱敏、私有运行 TTL 清理；不将本地 8790 调试服务原样暴露公网；从服务器外部验证入口、模型设置、三窗实况、报告、回放、隔离与停止；失败回滚并进行再次核验。
3. 最终回报：GitHub 提交链接、远端 SHA、线上地址、实际运行版本、截图/录屏/测试证据、未完成项与回滚方式。

## 6. v2 任务批次（T-022 起）

| 任务 | 负责人 | 依赖 | 内容 |
| --- | --- | --- | --- |
| T-022 官网重设计 | TJProduct | — | `docs/product/v2/**`（Swarm 观察、首屏分镜、滚动叙事、模型设置、验收标准） |
| T-023 真实多光标 + Jev | TJWeb | — | 移动→复核→点击、`moves` 采样、live 按采样播放、Jev 适配层 |
| T-024 判定重判 + 模型后端 | TJCore | — | 有限重判、`core/models.py`（已完成合入） |
| T-025 契约 v3 + 勘察 | TJLead | — | 本文件、`ts_ms`、`docs/v2/cloud-plan.md` |
| T-026 服务端 v3 | TJLead | T-024/025 | 模型设置/凭据代理 API、`--public` 会话与隔离、公网目标/SSRF 边界 |
| T-027 官网 v2 实现 | TJReport | T-022 | Swarm 首屏搭建分镜、滚动叙事、演示/私有分离、控制台与报告 |
| T-028 模型设置 UI + Skill | TJBridge | T-026 | 模型设置界面（状态/测试连接/清除/错误）、Skill 实况链接与命令 |
| T-029 设备/App 状态 | TJDevice | — | 本地执行器连接与 App 页状态（不可用如实显示） |
| T-030 验收/审查/发布 | TJQA、TJReview、TJLead | 全部 | 真实验收（15s+ 三窗录屏、自测、DeepSeek+Jev）、同 SHA 审查、推送与腾讯云部署 |

## 7. v3.2 活动画面（T-030R R2/R4，T-049 起）——`frame` 事件与执行器回调契约

为满足 T-030R“连续活动画面及采集时序证据”要求，新增真实浏览器源画面连续采集（CDP `Page.startScreencast` 真实帧，不补造中间帧）：

- **共享事件**：`tapjury/shared/live.py` `LIVE_EVENT_TYPES` 新增 `"frame"`。事件形状（经 `LiveJournal.emit`）：
  `{"seq": n, "ts": "...", "ts_ms": <emit epoch ms>, "run_id": "...", "case_id": "N-01", "type": "frame", "data": {"path": "live/frames/N-01/f-000001.jpg", "ts_ms": <capture epoch ms>}}`
  - `path` 为相对 run 目录的安全路径（`live/frames/<case_id>/<file>.jpg`），经脱敏；不含任何凭据/思考。
  - 可选附加键：`step`（采集时该 case 当前 step 整数，若可得）、`seq_in_case`（帧序号，可选）。
- **执行器回调（TJWeb `WebExecutor`）**：`WebExecutor(run_dir, target, on_frame=None)`；`on_frame` 可选可调用对象，签名 `on_frame(case_id: str, rel_path: str, captured_ts_ms: int)`。仅在真实 screencast 帧落盘后调用；静止/无变化时不产生新帧（同内容去重），节流上限约 5 fps，每 session 有帧数上限；frame 文件写入 `<run_dir>/live/frames/<case_id>/`（JPEG，≤1280×800）。文件为真实浏览器画面（测试仅合成数据；不得含真实密钥）。
- **Runner（TJCore）**：`run_plan` 自建 `WebExecutor` 时传入回调，将 `frame` 事件写入 live journal（`journal.emit("frame", case_id=case_id, data={"path": rel, "ts_ms": captured_ts_ms, "step": <当前 step 若可得>})`）；不得阻塞/抛错影响执行循环。
- **服务端（TJLead）**：`/runs/<run_id>/live/frames/...` 已由既有 `/runs/<id>/<rel>` 白名单（`live` 目录，无 `browser/**`）提供，`Content-Type: image/jpeg`，跨会话隔离沿用。
- **实况页（TJWeb `web/live/live.js`）**：收到 `frame` 事件时预加载并显示该真实活动帧（含采集时刻/间隔/最近命中信息，供逐窗核对采集时刻与显示延迟）；仅当运行存在 frame 事件时方可显示“活动画面”（如 badge 文本），无 frame 的旧运行/回放保留“步骤快照”标识且不补造中间帧；不得破坏 T-036 B1 时序（移动期间操作前画面、单次涟漪、预加载换帧无白屏）与 B4 身份/判定。
- **样例（R4）**：`samples/replay-demo` 从新候选真实运行重新生成（脱敏、含真实 `moves` 与真实活动帧/采集时序），官网固定样例链接与测试随新 run_id 更新，不借用访客运行、不给旧落点补动画。
