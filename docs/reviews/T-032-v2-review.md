# T-032 v2 独立审查报告（候选 `b65b32a`）

| 项 | 值 |
| --- | --- |
| 任务编号 | T-032 v2 独立审查（TJReview） |
| 被审 SHA | `b65b32ab673af97a6f34d1b072cee85632915f94`（`main` 候选） |
| 基线 | v1 最终候选 `4c7ecf2dac6954797d5d1407864c51e1085506dd`（T-020R4 approve）；本次审查 `4c7ecf2..b65b32a` 的完整 v2 工程（T-023/T-024/T-025/T-026/T-027/T-028/T-029）及仍相关基线 |
| 审查工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`；原工作树被移除，已用 Orca 从 main 重建，HEAD=`b65b32a`） |
| 审查日期 | 2026-12-22 |
| 修改范围 | 仅新增本文件 `docs/reviews/T-032-v2-review.md`；只读代码与本地探针，未改任何生产实现/测试/配置，未合并、未发布 |
| 结论 | **changes-required（阻断公网部署/发布；本地版可运行）** —— 本地单机链路与 711 passed 回归成立，v2 的密钥面板/会话隔离/真实 moves/有限重判/官网固定样例/品牌不变等均已核对；但公网发布路径存在 4 项 Major（`tapjury serve --public` CLI 缺失、模型测试 API 公网 SSRF、公网目标无运行时 DNS/防重绑定复验、公网模式缺资源上限/并发/限流/TTL 清理）与 1 项产品需求 Major（Jev 仅适配层、未接入运行循环却可被 UI 启用为 `deepseek+jev`） |

## 1. 范围与方法

- 通读：`docs/contracts-v3.md`、`docs/v2/cloud-plan.md`、`docs/product/v2/*`、`docs/web/cursor-and-jev.md`、`docs/hosts/*.md`、`skills/tapjury/SKILL.md`；逐段审阅 `tapjury/core/{models,runner,verdict,prompts,planner}.py`、`tapjury/server/app.py`、`tapjury/cli.py`、`tapjury/web/{executor,jev}.py`、`tapjury/device/capabilities.py`、`tapjury/shared/{live,paths}.py`、`web/site/{model-settings.js,site.js}`、`web/live/live.js`、`web/report/report.js` 及 `tests/**` 关键用例。
- 本地复跑：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → **711 passed, 5 skipped in 222.87s**。5 个 skip：`tests/cli/test_e2e_pending.py` 2 项、`tests/core/test_live_smoke.py` 1 项、`tests/core/test_planner_live_smoke.py` 1 项（均为 `TAPJURY_LIVE_TESTS=1` 门控），`tests/web/test_jev.py:1053` 1 项（“真实调用未实测，缺凭据：需 TAPJURY_LIVE_TESTS=1 且 JEV_API_KEY”），理由均如实。
- 品牌基线：`shasum -a 256 -c docs/v2/brand-baseline.sha256` → 4/4 OK（`favicon.svg`、`logo-mark.svg`、`logo-mark-dark.svg`、`logo.svg` 未改）。
- 敏感面扫描：`git grep` 未发现真实密钥/私钥/`.env`/证书文件（仅测试合成值如 `sk-test-fake-*`、`sk-SYNTHETIC*`、`sk-SUPERSECRETTOKEN…` 等明显合成/标注“synthetic”）；`web/` 除官网 GitHub 链接与 Jev 默认端点字符串外无外部资源，唯一 `innerHTML` 为 `live.js:700` 静态 `WINDOW_TEMPLATE`；无 `califa/swarm-site` 代码/素材引用。
- 独立探针（临时目录/本地回环/真实代码路径；未访问外网、未调用真实模型、未用真实密钥）：
  - 公网模式服务器（`ServerConfig(public_mode=True)` + `TAPJURY_PUBLIC_ORIGIN=https://tap.example.com`）：会话 Cookie 签发与跨会话隔离、Host/Origin/HTTPS 门禁、`/api/models/test`、`/api/runs` 超限计划。
  - `_is_public_ip`/`_resolve_public_host` 对回环/私网/链路本地/元数据/映射 IPv6/NAT64/数字形式的判定。
  - 真实 Chrome 下既有的 moves/弹窗/OOPIF 守卫由 711 项测试覆盖（本报告未修改任何实现）。

## 2. 问题清单（按严重度）

| 编号 | 严重度 | 类型 | 位置 | 摘要 |
| --- | --- | --- | --- | --- |
| V-01 | **Major（阻断公网部署）** | 功能/契约 | `tapjury/cli.py:347-382, 2105-2114` | 主 CLI `tapjury serve` 没有 `--public` 参数，`_cmd_serve` 也不传 `public_mode`；实测 `tapjury serve --public` → `unrecognized arguments: --public`（退出 3）。契约 v3 §4 与 `docs/v2/cloud-plan.md:27` 均要求 `tapjury serve --public` |
| V-02 | **Major（安全，公网 SSRF）** | 安全/隐私 | `tapjury/core/models.py:253-296, 472-538`；`tapjury/server/app.py:1214-1246, 1279-1316, 1403-1433` | `/api/models/test`（以及 `/api/analyze`、`/api/runs`、`/retest` 的 `model_config.base_url`/`endpoint`）接受任意 http(s) 端点：公网模式下任意访客可令服务器向本机/内网/云元数据发起 POST 并读取错误响应片段（实测 127.0.0.1 内部服务收到 `Bearer` 请求、响应回显内部错误文本）；`test_connection` 的 `response.read()` 无大小上限 |
| V-03 | **Major（安全，DNS 重绑定残余）** | 安全/契约 | `tapjury/server/app.py:252-291, 1264-1272, 1415-1429`（仅入口处校验一次）；`tapjury/web/executor.py:737-820, 885-925`、`tapjury/core/planner.py`（无任何公网 IP/DNS 运行时复验） | 公网模式目标只在 API 请求时解析一次 DNS；契约 v3 §4 明确要求“执行器对每一跳重定向与子资源目标执行同样校验（DNS 解析结果校验，防重绑定）”，执行器/planner/runner 均未实现 → 公网主机可在校验后重绑定到 127.0.0.1/169.254.169.254/内网 |
| V-04 | **Major（资源/滥用，公网）** | 契约缺口 | `tapjury/server/app.py:1375-1510`（无 users/cases 上限/并发上限/限流/TTL）；`app.py:427-437` 仅清 24h 旧 secrets；`docs/v2/cloud-plan.md:15-22, 27` 仅列为部署 TODO | 契约 v3 §4 要求的并发运行数、每运行用户数、事件/工件大小上限、单 IP/会话速率限制、私有运行 TTL 清理、防无限递归自测均未在服务端实现：实测公网模式 `/api/runs` 直接接受 8 用户/8 必需 case 的计划并 spawn（绕过 analyze 的 1–5 限制）；可无限建 run/分析/会话消耗 1.9G 内存主机磁盘与 Chrome 内存 |
| V-05 | **Major（产品需求三）** | 功能/诚实性 | `tapjury/web/jev.py:561-701`（仅适配层）；`tapjury/cli.py:1682-1694, 1867-1883`（只构建 deepseek `ModelConfig`）；`tapjury/core/runner.py`（无 jev 调用）；`web/site/model-settings.js`（可启用并返回 jev 配置）；`tapjury/server/app.py:441`（写 `model_mode=deepseek+jev`）；`tapjury/core/models.py:284-308`（jev 连接测试用通用探针而非 TypeSafe 协议） | Jev 只有独立适配器与 stub 单测，**运行循环从不调用 `JevActionSelector`**；用户在模型面板验证并选择 “DeepSeek + Jev” 后，`getModelConfig()` 把 jev 发给 `/api/analyze`/`/api/runs`，服务端写 secrets 为 `deepseek+jev`，但运行实际只用 DeepSeek 操作者循环，既不调用也不报错/提示（静默未使用）；另 `core.models.test_connection("jev")` 发送通用 Anthropic/OpenAI 形状探针，与 `jev.py` 的 System One 协议不一致，真实 Jev 连接测试大概率 incompatible |
| V-06 | Minor | 契约偏差 | `tapjury/server/app.py:894-895, 982-1011` | `GET /api/runs/<id>/retests` 未校验父 run 的会话所有权/存在性：跨会话请求返回 `200 {"retests":[]}`（实测），而契约 §4 要求跨会话一律 404（无存在性泄露，但状态码不一致） |
| V-07 | Minor | 信息披露 | `tapjury/server/app.py:860-869` | 公网模式 `GET /api/health` 向任意访客返回服务器绝对 `runs_dir` 路径（实测响应含部署路径）；本地模式为 CLI/U-07 比对需要可保留，公网宜省略或仅返回布尔 |
| V-08 | Minor | 公网功能边界（已知） | `tapjury/web/executor.py:737-820`、`tapjury/shared/safety.py` | 公网目标计划只有 `entry` origin 一个允许 origin（planner 不填 `allowed_origins`），真实公网站点的 CDN 字体/图片/API、第三方 iframe、Service Worker 均会被拦或禁用，可能造成页面缺失/功能失败误判；同时弹窗一律关闭、非允许跨域请求一律阻断。属已记录设计取舍，但公网基础验收须写明并考虑受控 `allowed_origins`（经用户/管理员确认的公网 origin）体验 |
| V-09 | Nit | 仓库卫生 | `docs/web/cursor-and-jev.md:3` | 文档含本机主目录绝对路径（`~/...` 形式），应改为 `~/` 写法 |
| V-10 | Nit | 文档过期 | `docs/hosts/codex.md:83,193`、`claude-code.md:83,193`、`deepseek-harness.md:83,193`、`skills/tapjury/SKILL.md:131,241` | 仍写“真实 `/api/models/test`（T-026）联调…尚未实测”；TJLead 后续已用真实 DeepSeek 端点验证 `connected/auth_failed/missing_config`（本轮审查前已记录），文档应更新为“DeepSeek 已真实联调；Jev 未实测”，保持如实不夸大 |
| V-11 | Nit | 稳健性 | `tapjury/core/models.py:502, 552`；`tapjury/core/llm.py` | 模型 HTTP 响应 `response.read()` 无大小上限（公开模式下与 V-02 可组合成内存放大）；建议设上限（如 2 MiB） |

## 3. 问题详情

### V-01 `tapjury serve --public` 在 CLI 不可用（Major · 阻断公网部署）

- **位置**：`tapjury/cli.py:347-382`（`serve` 子命令只定义 `--host/--port/--runs-dir/--allow-remote/--replay-dir`）；`tapjury/cli.py:2105-2114`（`_cmd_serve` 调 `run_server` 未传 `public_mode`）。`tapjury/server/app.py:1771-1798, 1824-1850` 的 `run_server`/`serve_main` 已支持 `public_mode` 与 `--public`，但 `tapjury/server/__main__.py` 不在 `docs`/`cloud-plan` 的部署命令中。
- **影响**：契约 v3 §3/§4 写明“`--public` 模式（`ServerConfig.public_mode`，CLI `tapjury serve --public`）”；`docs/v2/cloud-plan.md:27` 的 systemd 部署命令即 `tapjury serve --public --host 127.0.0.1 --port <私有端口>`。实测 `uv run tapjury serve --public --port 0` → `tapjury: unrecognized arguments: --public`、退出码 3。按文档部署会直接启动失败；若部署者为绕过删去 `--public`，则 nginx 反代的是**本地模式**服务：无会话 Cookie/owner 隔离、无 HTTPS 门禁、无公网目标校验、允许回环目标、子进程保留开发环境凭据（`_child_env` 仅在 `public_mode` 清理）——属于严重暴露风险。
- **最小修复建议**：在 `serve_p` 增加 `--public`（`dest="public"`/`action="store_true"`）并在 `_cmd_serve` 传 `public_mode=bool(args.public)`；`tapjury --help`/`serve --help` 同步；补 CLI 测试（`tapjury serve --public --port 0` 启动后 `/api/health` 返回 `"public":true`、无 Cookie 请求跨会话 404、缺失 `X-Forwarded-Proto: https` 的凭证 API 403）。另建议在 `run_server` 加显式警示或在文档明确：公网模式不得直接暴露到非 HTTPS 入口。
- **应补回归测试**：CLI 解析 `serve --public` 并转发 `public_mode=True`；本地模式仍为默认；`cloud-plan.md` 的命令可实际启动。

### V-02 `/api/models/test` 与用户 `model_config` 端点的未认证 SSRF（Major · 安全）

- **位置**：`tapjury/server/app.py:1214-1246`（`_post_models_test` 仅做字段长度校验后调用 `models.test_connection(kind, cleaned)`，`base_url`/`endpoint` 任意）；`tapjury/core/models.py:253-296, 472-538`（`_valid_http_url` 只查 scheme+hostname，`_probe_request` 对 DeepSeek `base_url + "/v1/messages"` 或 Jev `endpoint` 直接 `urlopen`，只禁用重定向、不限主机/IP、`response.read()` 无限长）；`tapjury/server/app.py:1279-1316, 1403-1433`（`/api/analyze`、`/api/runs`、`/retest` 同样把用户 `base_url`/`endpoint` 传入 planner/LLMClient）。`docs/contracts-v3.md:32` 要求“测试连接与模型请求只向对应供应商的可信地址发送凭据（拒绝 3xx 重定向）”。
- **影响**：公网部署（经 nginx 后所有请求带 `X-Forwarded-Proto: https`）下，任何访客无需登录/会话（首次请求自动获得会话）即可 POST `/api/models/test`，让服务器向任意 http(s) 地址发 POST（含 `Authorization: Bearer <访客提供的任意 key>`），并读取响应状态与最多 200 字符的错误片段。可用于探测云主机内网/本机服务（公开拓扑显示主机有宝塔面板 `*:8888`、mysqld、本地 Python 服务 6800/46811 等），并借 `response.read()` 无上限做内存放大。`/api/analyze` 用自定义 `deepseek.base_url` 时 planner 也会向该地址发模型请求（错误经 `PlannerBlocked` 回传）。
- **复现（已实际运行，本地回环内部服务，合成 key）**：公网模式服务端（`public_mode=True`，Host/Origin 合规，`X-Forwarded-Proto: https`）收到
  `POST /api/models/test {"kind":"deepseek","config":{"api_key":"sk-ATTACKER-…","model":"m","base_url":"http://127.0.0.1:<内部端口>"}}`
  → 本地内部监听收到 `POST /v1/messages`、`Authorization: Bearer sk-ATTACK…`；内部服务返回 500 `{"error":{"message":"INTERNAL-ONLY-DIAGNOSTIC-XYZ"}}`，客户端响应为 `{"ok":false,"status":"error","message":"连接失败（HTTP 500）：INTERNAL-ONLY-DIAGNOSTIC-XYZ",…}`（内部响应文本被回显）。
- **最小修复建议**：
  1. 对 `deepseek`/`jev` 的 `base_url`/`endpoint` 设可信主机白名单（默认 `api.deepseek.com` / `api.typesafe.ai`；自定义端点仅在本地模式或由管理员显式配置的 `TAPJURY_MODEL_ENDPOINT_ALLOWLIST` 下允许）；
  2. 公网模式下拒绝解析到回环/私网/链路本地/保留/云元数据的端点（复用 `_is_public_ip`/`_resolve_public_host`，并校验所有 DNS 地址），或直接禁用自定义 `base_url/endpoint`；
  3. `core/models.py` 与 `LLMClient` 对响应体设读取上限（如 2 MiB）并保持不跟随重定向（已具备）。
- **应补回归测试**：`/api/models/test` 传 `http://127.0.0.1:<port>`/内网 IP/`169.254.169.254`/任意第三方主机被 400 拒绝且不发起任何连接；默认 `api.deepseek.com`/`api.typesafe.ai` 仍可测试；`/api/analyze`/`/api/runs` 的自定义 `base_url` 同样受限；超大响应被截断/拒绝。

### V-03 公网目标只在入口校验一次，执行器无每跳 DNS/防重绑定复验（Major · 安全/契约）

- **位置**：`tapjury/server/app.py:252-291`（`_is_public_ip`/`_resolve_public_host`/`_validate_public_target`）只被 `_post_analyze`（`:1264-1272`）、`_post_runs`（`:1415-1429`）、`_post_retest`（`:1621-1623, 1653-1654`）在请求时调用一次；全仓 `grep is_public|public_ip|rebind` 仅在 `tapjury/server/app.py` 命中；`tapjury/web/executor.py:737-800`（`_on_cdp_request_paused` 只做 origin 允许集判定）、`:885-925`（子 target 同）、`:703-735`（WebSocket 同）与 `tapjury/core/planner.py` 无任何 DNS/IP 校验。
- **影响**：公网模式下 `allow_remote=True` + allowed origin 一旦通过请求时校验，Chrome 加载与随后每一跳重定向/子资源请求均由浏览器自行解析域名；攻击者控制的权威 DNS（短 TTL）可在校验后返回 `127.0.0.1`、`169.254.169.254`/云元数据（腾讯云 `metadata.tencentyun.com` 等）或内网地址，形成 DNS rebinding SSRF；`/api/analyze` 的 planner 观察阶段与 `/api/runs` 的运行阶段都会受影响。这与契约 v3 §4 明确要求的“执行器对每一跳重定向与子资源目标执行同样校验（DNS 解析结果校验，防重绑定）”不符。前置探针确认 `_is_public_ip` 对常见字面量（`::ffff:127.0.0.1`、`64:ff9b::7f00:1`、`2002:7f00:1::1`、`2130706433`、`0x7f000001`、`127.1` 等）判定正确，问题在于**只在请求时做一次**且执行器不复验。
- **最小修复建议**：在 `plan.json` 的 safety/目标元数据中携带“公网模式”标记（或子进程 env），由 `WebExecutor`（及 planner 观察）在 CDP `Fetch.requestPaused`/`_handle_child_request_paused`/WebSocket 守卫中对每个请求的 host 解析全部地址并要求公网单播（`_is_public_ip` 逻辑移至/复用于 shared/web 层，结果可短缓存但需防 TTL=0 重绑定——建议不缓存或 TTL 很短）；拦截到非公网地址时 `failRequest(BlockedByClient)` 并记录 `blocked_requests`；对非 http(s) 方案维持现有拦截。补假 DNS 解析单测与本地 rebind 模拟测试。
- **应补回归测试**：公网标记下，目标主机第二次解析到 127.0.0.1/169.254.169.254 时该请求被拦且不触达目标；重定向到重绑定主机被拦；普通公网单播主机正常。

### V-04 公网模式缺资源上限、并发/速率限制与 TTL 清理（Major · 契约缺口，阻断公网滥用防护）

- **位置**：`tapjury/server/app.py:1375-1510`（`_post_runs` 对客户端 `plan` 只做 `Plan.validate`/平台/公网目标/模型配置校验，未限制 `len(plan.users)`、`len(plan.cases)`、并发 run 数；`/api/analyze` 的 `user_count 1–5` 仅约束 analyze 路径，绕不过 `/api/runs` 直接 plan）；`app.py:427-437` 仅在 `write_run_secrets` 时清 24h 前 `secrets/r-*.json`；未见 runs/analyses/sessions/logs 的 TTL 清理、per-IP/session 速率限制、并发上限、`/api/analyze` 自测递归/白名单保护。`docs/contracts-v3.md:42` 明确列出“并发运行数、每运行用户数（≤3 并发线程）、步数上限、事件与工件大小上限、单 IP/会话速率限制；运行目录留存期与清理”；`docs/v2/cloud-plan.md:15-22, 27` 也承认内存仅 1.9G、需限流与清理，但仅作为部署 TODO（nginx 限流只能按 IP 粗限，不能限制单 plan 规模/并发 run 数/TTL）。
- **影响**：公网模式下单个访客可反复提交超大计划（任意 users/cases）与无限并发运行，在 1.9G 内存云主机上启动多个 Chrome/模型调用、写满磁盘（runs/analyses/sessions/logs 无 TTL），或借测试自身公网 URL 形成递归自测（每个 run 3 个 AI 用户操作官网，可能触发表单/再建运行）。契约 §4 的反滥用与留存要求未落地。
- **复现（已实际运行）**：进程内公网模式服务端（仅将 `_validate_public_target` 临时替换为 True 以模拟合法公网目标，其余路径真实）`POST /api/runs {"plan":<8 用户/8 必须 case, safety.allow_remote=true>, "model_config":<合成>}` → `202` 并调用 `spawn_plan_run`（`Plan.validate` 接受 8/8）。代码审阅确认无速率/并发/TTL 逻辑。
- **最小修复建议**（公网部署前必须补齐）：
  1. `_post_runs` 公共模式限制 `users ≤ 5`、`cases` 数量上限（如 ≤10）、`len(must) ≥ 1`，与 `/api/analyze` 一致；限制单会话/全局并发运行数（如全局 1、单会话 1）与队列上限；
  2. 单 IP/会话速率限制（`/api/analyze`、`/api/runs`、`/api/models/test`、`/api/runs/<id>/retest`）；
  3. 私有 run/analysis/session/logs 的 TTL 清理（后台任务或启动时 + 运行时定期）与磁盘配额；
  4. 自我测试防递归：拒绝公网模式目标为 `TAPJURY_PUBLIC_ORIGIN` 自身（或提供只读静态副本/受控演示模式），并在测试计划中禁止触发再建运行；
  5. 保留 `max_steps 1–200`，并对 `model_config` 长度（已有 8192）与运行事件/工件规模做上限；部署层同时加 nginx `limit_req`/`client_max_body_size`。
- **应补回归测试**：超限 users/cases 计划 400/413；超并发 429/503；速率限制 429；TTL 清理测试（构造旧目录）；公网自我 URL 被拒。

### V-05 Jev Ultrafast 仅适配层，未接入运行循环（Major · 产品需求三）

- **位置**：`tapjury/web/jev.py:561-701`（`JevActionSelector` 完整适配器，仅被 `tests/web/test_jev.py` 引用）；全仓 `grep JevActionSelector` 无任何运行时代码 import（`tapjury/web/__init__.py:15` 仅文档注释）；`tapjury/cli.py:1682-1694`（`_cmd_run` 仅 `_build_provider_model_config("deepseek", …)`）、`:1867-1883`（retest 同）；`tapjury/core/{runner,planner}.py` 无 jev 引用；而 `web/site/model-settings.js` 允许勾选 Jev、验证连接、`getModelConfig()` 返回 `jev` 配置、`site.js` 将 `model_config` 发给 `/api/analyze` 与 `/api/runs`；`tapjury/server/app.py:441` 将含 jev 的 run 标记为 `model_mode="deepseek+jev"`；`tapjury/core/models.py:284-308`（`test_connection("jev")` 发的是通用 `{model,max_tokens,messages}` 探针并接受 `content`/`choices`，与 `jev.py` 的 TypeSafe System One 请求/响应协议不同）。
- **影响**：产品需求第 3 条要求“Jev 负责浏览器动作选择与目标定位。必须真正接入 Jev 模型接口”，产品 `docs/product/v2/model-settings.md` 与 SKILL 也描述“DeepSeek + Jev Ultrafast”模式“Jev 根据可见候选选择动作与目标……Jev 不可用时明示……绝不静默换模型”。当前用户即使配置并验证了 Jev，实际运行完全不调用 Jev（无动作选择、无 `provider` 记录、无“未启用/未调用”提示），相当于静默以 DeepSeek-only 循环替代；且测试连接对 Jev 用的是不兼容的通用探针，真实 Jev 连通性大概率被判 `incompatible`。文档虽如实说明“真实 Jev 调用未实测（缺凭据）”（`docs/web/cursor-and-jev.md` §3.2、tests/web/test_jev.py skip 理由），但**未接入运行**不是“缺凭据”能解释的，属于需求未实现。
- **最小修复建议**：将 `JevActionSelector` 接入 runner 操作者决策路径（在配置含 jev 时由 Jev 选择动作/目标，文字值用 DeepSeek，`ActionResult` 仍由 `WebSession.act` 真实复验执行；任何 `JevError` 记录该步/该 case BLOCKED 并明示原因，不静默回退）；在 `run.json`/报告/实况记录 `provider`、模型、operation、element_id、latency 等元数据（不含 key）；若本轮不接入，则 UI/SKILL 必须禁用/隐藏“本次会话使用”Jev 选项并显示“适配层已就绪，运行接入未完成”，`/api/models/test` 的 jev 探测改为使用 `jev.py` 的真实 System One 协议形状（或至少如实显示“未验证”）。有授权凭据后按 T-023 文档命令补真实调用记录。
- **应补回归测试**：端到端（假 Jev HTTP + 真实 Chrome）验证启用 Jev 时每步动作来自 Jev 选择并经本地复验；Jev 失败 → BLOCKED 且不以 DeepSeek 代替；报告/live 中 provider 字段真实；未启用 Jev 时不调用 Jev 端点、不需要 Jev 凭据。

### V-06～V-11（Minor/Nit）

- **V-06**：`_get_retests`（`app.py:982-1011`）未校验 `run_id` 的会话所有权/存在性；实测 B 访问 A 的 `/api/runs/<A>/retests` 得 `200 {"retests":[]}`（不泄露存在性，但对不存在的 run 也是 200，与“跨会话一律 404”不一致）。建议父 run 不存在或非 owner 时 404。
- **V-07**：`/api/health` 公网模式返回绝对 `runs_dir`（`app.py:860-869`，实测响应含部署路径）。建议 `public_mode` 时省略 `runs_dir`（或只返回 `runs_dir_configured` 布尔），本地模式保留以支持 CLI U-07 比对。
- **V-08**：公网目标仅允许 `target.entry` 一个 origin，真实公网站点的跨域 CDN/字体/API、第三方 iframe、Service Worker 被拦/禁用，可能造成公网产品渲染不完整；属已记录边界，但应写入产品公开说明并在公网验收样例中说明，避免把资源被拦误判为产品缺陷；如需支持，可评估受控的 `allowed_origins`（经管理员/用户确认的公网 origin，仍逐跳校验公网 IP）。
- **V-09**：`docs/web/cursor-and-jev.md:3` 含本机主目录绝对路径（`~/...` 形式），按仓库卫生要求改为 `~/...`。
- **V-10**：`docs/hosts/*.md:83,193` 与 `skills/tapjury/SKILL.md:131,241` 仍写“真实 `/api/models/test`（T-026）联调…尚未实测”；DeepSeek 真实端点已验证（`connected/auth_failed/missing_config`），应更新为“DeepSeek 真实联调已通过；Jev 真实调用未实测”，其余“未夸大”保持。
- **V-11**：`core/models.py:502, 552` 等 `response.read()` 无长度上限；与 V-02 可组合为内存放大，建议 2 MiB 上限与内容类型校验。

## 4. 契约 v3 与审查范围逐项符合性

| 范围 | 结论 | 核对要点 |
| --- | --- | --- |
| 1. 密钥与隐私 | ⚠️ 面板/CLI 良好；公网端点 SSRF 与健康接口路径见 V-02/V-07/V-11 | `model-settings.js`：密钥仅存 JS 内存 state（`session`/`pending`），无 `localStorage`/`sessionStorage`/`cookie`/`console`/`innerHTML`/URL 写入；验证成功清空输入框；替换/断开/立即清除/全局清除/`beforeunload`/`pagehide` 均擦除；非 HTTPS 且非 localhost/127.0.0.1 只读降级（`isSecureLocation`）；服务端消息经 `sanitizeText` 去密钥；`getModelConfig()` 仅就绪时返回内存副本；`/api/models/test` 不落盘不日志不回显（`_error_snippet` 用 key literal 脱敏）；`write_run_secrets` 目录 0700、文件 0600（`os.open` 0600 + chmod）、位于 `runs_dir.parent/secrets`；仅通过 env `TAPJURY_MODEL_CONFIG_FILE` + `TAPJURY_MODEL_CONFIG_EPHEMERAL=1` 传给子进程；CLI `run/retest/models test` 在 `main` 外层 `finally`（含 parse 错误/异常/中断）仅对 env+EPHEMERAL 来源 `lstat`+`unlink` 普通文件，显式 `--model-config-file`/stdin/env 无标记不删（`cli.py:758-835, 2191-2241`）；public 模式 `_child_env` 移除 `TAPJURY_LLM_*`/`ANTHROPIC_*`/`DEEPSEEK_API_KEY`/`JEV_API_KEY`/`TYPESAFE_API_KEY`/`OPENAI_API_KEY` 与继承的 `TAPJURY_MODEL_CONFIG_*`；`ModelConfig`/`LLMClient` repr 不含 key；`_build_provider_model_config` 显式 config 经 `make_llm_client` 不读 env；仓库无真实密钥（仅合成测试值） |
| 2. 会话与公网边界 | ⚠️ 会话/owner/目标字面量校验正确；V-01/V-03/V-04/V-06/V-07 见上 | 公网探针：A 创建 run 得 `Set-Cookie: tj_session=<32hex>.<hmac>; HttpOnly; SameSite=Lax; Secure`；B 无 A Cookie：`GET /api/runs/<A>`、`/report`、`/runs/<A>/evidence/x.png`、`POST /stop`、`POST /handle` 均 **404**；`/api/runs` 列表仅返回本会话 run（A 见自己的 run，B 空）；`Origin: https://evil.example`、`tap.example.com.evil.example` → 403 `forbidden_origin`；`Host: evil.example` → 403；缺 `X-Forwarded-Proto: https` 的凭证 API → 403 `https_required`；HMAC-SHA256 + `compare_digest`、随机 32 字节 secret（env 可设）、cookie 签名格式校验；replay 对全部会话只读可访问，`handle/stop/retest` 拒绝 replay；pending owner 检查；`analysis_id` owner 检查（跨会话 404）。`_is_public_ip`/`_resolve_public_host` 对回环、私网、链路本地、保留、组播、未指定、`169.254.169.254`、IPv4 映射 IPv6、NAT64、6to4、十进制/十六进制/缩写 IPv4 形式均正确拒绝（探针验证） |
| 3. 光标与 Jev | ✅ 光标链路符合；❌ Jev 见 V-05 | `WebSession._move_pointer`（`executor.py:1240-1274`）通过 CDP `Input.dispatchMouseEvent(mouseMoved)` 从真实当前位置沿 `easeInOutCubic` 发 9–15 个真实采样（120–360ms），末点严格为目标中心；`_move_and_reverify`（`:1276-1323`）移动后重解析目标，悬停位移 >0.5px 时补一次真实纠正采样并复验，仍移动/遮挡/消失则 `stale target:` 不执行；`fill` 只读/不可编辑与 `select` 安全门在移动前校验；失败不伪造 `hit/focus/moves`；`ActionResult.meta.moves` 经 `core/runner.py:532-640` `_validated_moves`（有限数值、非 bool、t 单调、≤64 点、≤5 条 blocked_requests 脱敏）写入 live `action.data`；`LiveJournal.emit` 自动写 `ts_ms`；`web/live/live.js` 删除旧 120ms/32px 前提，按 `moves` 的 `t_ms` 用 rAF 播放并在到达真实 `hit` 时触发涟漪，终点等于 `hit`/`focus`，旧事件无 `moves` 仅静态落点（`normalizeMoves`/`sampleMoveAt`/`startMoveAnimation`），新动作/切页/减弱动效取消动画；`tests/web/test_three_user_motion.py` 真实 Chrome 三并发会话实测动作 297–360ms、采样 13/11/11/14、21 对时间窗重叠、独立 profile/证据目录，空闲 1.2s 无新帧；`docs/web/cursor-and-jev.md` 如实记录真实 Jev 未实测与边界 |
| 4. 判定与模型后端 | ✅ 符合（重判/护栏/模型工厂） | `core/verdict.py:133-193` `evidence_reference_problems` + `core/runner.py:826-1004` 有限重判：仅对 PASS/FAIL 且证据引用不完整/不合法时追加 1 次带校验错误、合法 checkpoint id、可引用 observation 步的回退重判；重判仍无效→`finalize_verdict` 原样降级 BLOCKED 并写明 missing；重判解析失败/模型异常→回退原 payload 由 `finalize_verdict` 严格降级；首次解析仍保留原 2 次尝试；T-020R 的 stopped/blocked FAIL 独立复核保留；提示加入精确 id/可引用步说明且信息隔离不变；`core/models.py` 状态分类/脱敏/不跟随重定向/`make_llm_client(config)` 不读 env（仅 None 回退 `from_env`）；`auto_plan`/`run_plan` 接受 `model_config` 并传给 `make_llm_client`；`tests/core/test_verdict_rejudge.py` 12 项、`test_models.py` 覆盖；CLI `models test` 退出码 0/2/3、脱敏输出、0600/属主/0600 拒绝、显式>env>stdin、env+EPHEMERAL 删除与显式保留（`tests/cli/test_models_cli.py`、`test_model_settings_*` 全绿） |
| 5. 官网与报告前端 | ✅ 符合（存在 V-08 公网资源边界） | `site.js`/`report.js`/`model-settings.js` 均无 `innerHTML`/`eval`/`document.write`/`localStorage`/`sessionStorage`/cookie；动态内容用 `textContent`/`createElement`；样例固定只选 `data.runs.find(item.source === "replay")`（不选访客运行，失败显示“样例暂不可用·重试”且表单可用）；装饰层 `aria-hidden="true"` + CSS `pointer-events:none`、`focusin` 让路、`prefers-reduced-motion` 直接定稿、可跳过/重播/重看；模型设置钩子 `#tj-model-settings-*`、缺失时降级且表单不启动；`site.js` 开始测试前校验 URL（拒绝带凭据 URL）、执行位置 `/api/health`、模型就绪 `isReady()`（未就绪调用 `open({reason:"need-model",context})` 且不发 analyze/run）、`getModelConfig()` 仅就绪时取；报告页运行模式仅在数据含 runtime/model_mode/jev 等字段时显示 DeepSeek/Jev，否则默认“本地隔离 Chrome”（当前 report/run 不含该字段，不编造 Jev）；无外链资源、无参考站代码/素材；品牌指纹 4/4 不变；`docs.html` 三宿主“未实测”如实 |
| 6. 设备与文档/部署方案 | ✅ 设备诚实；⚠️ 部署命令与限额见 V-01/V-04/V-10 | `device.capabilities()` 新增 `missing/next_step/details/verified/local_executor`；`FREE_FALL_BACKEND_VERIFIED=False`，生产 `verified=False`、desktop `blocked`（本机）/android/ios `not_verified`，不虚标 ready/verified（`tests/device` 通过）；SKILL/`docs/hosts/*` 宿主内实测均标“未实测”，模型面板/CLI 真实供应商调用限制说明诚实（Jev 未实测/DeepSeek 已由 TJLead 验证的过期表述见 V-10）；`docs/v2/cloud-plan.md` 覆盖独立目录/非特权用户/HTTPS/回滚/nginx 限流/日志/隔离/Chrome 内存风险与二轮只读盘点，但其中 `tapjury serve --public` 当前不可用（V-01），且限流/TTL 仅停留部署 TODO（V-04），公网 DNS 重绑定/模型端点 SSRF 不在计划中（V-02/V-03） |

## 5. 测试真实性与回归

- 全量：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → **711 passed, 5 skipped in 222.87s**；5 个 skip 均为显式门控/缺凭据并如实说明（2 项 e2e live-gated、live smoke、planner live smoke、Jev 真实调用缺凭据）。
- 新增测试均为真实 Chrome（`tests/cli/test_model_settings_browser.py` 11 项、`tests/web/test_three_user_motion.py` 三并发实机、`tests/web/test_jev.py` 32 项 stub + 1 skip、`tests/report` 真实 Chrome 官网/报告 smoke）或注明假模型/假执行器/本地 stub 的单元测试；未发现 Mock 当实机证据；测试中密钥全为明确合成值。
- `samples/replay-demo` 与 `ui-audit-*` 旧运行未被改动（仓库内无旧运行文件；审查未触碰本机旧运行目录）；`docs/v2/brand-baseline.sha256` 4/4 OK。
- 本审查未发现对既有 v1/v2 能力的回归（`tests/{shared,core,web,report,server,cli,samples,device}` 全绿；`T-020R4` 的零请求弹窗/OOPIF/停止/报告约束测试仍在套件中通过）。

## 6. 结论与部署前检查意见

**结论：`changes-required`（阻断公网部署；本地版可运行）**。本地单机（`tapjury serve` 默认本地模式、模型设置面板、DeepSeek 用户 Key、真实 moves 多光标、官网/报告/复测）经 711 passed 回归与本报告探针确认基本成立，v2 的密钥面板卫生、会话隔离（在 `public_mode` 内）、真实 moves、有限重判、固定样例、品牌不变均已核对；但公网发布路径存在 5 项 Major：

1. **V-01** 修复 `tapjury serve --public`（TJBridge CLI + 测试），确保文档/cloud-plan 命令可直接启动公网模式；切勿让 nginx 反代到本地模式。
2. **V-02** 限制 `model_config` 的 `base_url`/`endpoint`（供应商可信主机白名单 + 公网模式禁止私有/回环/元数据端点 + 响应大小上限），并覆盖 `/api/models/test`、`/api/analyze`、`/api/runs`、`/retest`。
3. **V-03** 在执行器/planner 的每一跳请求与 WebSocket（CDP Fetch 钩子已有）实现公网 DNS/IP 复验，防止 DNS 重绑定 SSRF。
4. **V-04** 在服务端补齐公网模式的 per-run 用户/case 上限、并发运行上限、速率限制、run/analysis/session TTL 清理与防递归自测；部署层配合 nginx `limit_req`/`client_max_body_size` 与 systemd 资源限制。
5. **V-05** 接入 Jev 到运行循环（或先禁用 UI 启用并如实标注“运行未接入”），修正 Jev 连接测试协议；未接入前不得把 `deepseek+jev` 显示为可用模式/写入 `model_mode` 声称。

**部署前检查意见（给 TJLead）**：完成上述修复并复审后，在执行 GitHub 推送与腾讯云部署前逐项核对——（a）`tapjury serve --public` 实测（`/api/health public=true`；Host=`TAPJURY_PUBLIC_ORIGIN` 主机；Origin 非白名单 403；无 `X-Forwarded-Proto: https` 403）；（b）nginx 仅 443 暴露、HTTP→HTTPS 跳转、`X-Forwarded-Proto $scheme` 且不透传客户端伪造值、`Host $host`、请求体限制、`limit_req`；（c）systemd 以非特权用户运行、`/opt/tapjury` 独立 release、`runs_dir` 在不可公开访问目录、secrets/sessions/analyses 权限 0700/0600 与 TTL 清理、不注入开发者模型/SSH 凭据；（d）`TAPJURY_SESSION_SECRET` 随机强密钥、`TAPJURY_PUBLIC_ORIGIN` 精确配置；（e）清理仓库/发布包中本机 `.tapjury`、旧运行、`04-*.txt/.md`、`.pem`；（f）外部验证首屏/模型设置（自带 Key 测试连接不落盘）/analyze/三窗实况/报告/回放/跨会话 404/停止/脱敏；失败按保留的上一 release 与 nginx 配置备份回滚再核验。

**残余与未验证项**
1. 审查员未访问外网、未调用真实模型/真实 Jev/腾讯云/GitHub；真实 DeepSeek `/api/models/test` 与 v2 端到端联调以 TJLead 记录和 TJQA T-031 为准；T-031 的 TarpJury 自测防递归、ui-audit 两轮旧运行复核不在本仓库内，由 TJQA 验收记录承载。
2. 三宿主（Codex/Claude Code/DeepSeek Harness）真实会话仍为未实测（文档自认），本审查未代验。
3. 官网 3.1s 分镜/滚动叙事/响应式的像素级视觉效果与无障碍细节由 TJProduct T-030 视觉验收；本审查只做代码层（无外链/无 innerHTML/降级/键盘/减弱动效钩子/品牌不变）。
4. 公网模式实测在进程内 `create_server(public_mode=True)` + `TAPJURY_PUBLIC_ORIGIN` 环境变量 + 本地回环探针完成，未在真实 nginx/HTTPS/云主机上验证；`X-Forwarded-Proto`/`Host` 依赖反向代理正确配置。
5. 公网目标跨域资源限制（V-08）、Service Worker 禁用、弹窗关闭等为已记录边界；公网真实站点（CDN/登录/验证码）的可用性未实测。
6. `tests/web/test_three_user_motion.py`、`test_jev.py` 等在真实 Chrome/本地 stub 下通过；Jev 真实 API 因无凭据未测（skip 理由如实），且运行未接入见 V-05。

## 7. 证据索引

- 全量测试：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → 711 passed, 5 skipped（222.87s）；skip 理由含 `tests/web/test_jev.py:1053` 真实 Jev 缺凭据。
- 品牌：`shasum -a 256 -c docs/v2/brand-baseline.sha256` → 4/4 OK。
- V-01：`uv run tapjury serve --public --port 0` → `tapjury: unrecognized arguments: --public`；`python -m tapjury.server --help` 显示 `--public`；`docs/contracts-v3.md:36-43`、`docs/v2/cloud-plan.md:27`。
- V-02：公网模式 `POST /api/models/test`（Host=`tap.example.com`、Origin=`https://tap.example.com`、`Sec-Fetch-Site: same-origin`、`X-Forwarded-Proto: https`、`Content-Type: application/json`）`base_url=http://127.0.0.1:<内部端口>` → 内部监听收到 `POST /v1/messages` + `Authorization: Bearer sk-ATTACK…`；响应消息含内部 500 body `INTERNAL-ONLY-DIAGNOSTIC-XYZ`。
- V-03：`grep -rn "is_public|public_ip|rebind" tapjury/` 仅命中 `tapjury/server/app.py`；`tapjury/web/executor.py:784-925` 无 DNS 校验。
- V-04：公网模式（仅临时放宽 `_validate_public_target` 以模拟合法公网目标）`POST /api/runs` 提交 8 用户/8 必测 case 计划 → 202 并 spawn；`grep -rniE "rate.?limit|quota|max_concurrent|ttl"` 在 `tapjury/` 仅命中注释/无实现。
- V-05：`grep -rn "JevActionSelector|web.jev" tapjury/` 除 `tapjury/web/jev.py` 与 `tapjury/web/__init__.py` 注释外无命中；`tapjury/cli.py:1682-1694, 1867-1883` 仅 deepseek；`tapjury/server/app.py:441` `model_mode`。
- 公网隔离探针：A/B 两会话（Cookie `tj_session=<32hex>.<hmac>`）——B 对 A 的 run/report/evidence/stop/handle 均 404、列表为空；`/api/runs/<A>/retests` 对 B 为 200 空列表；恶意 Origin/Host 403；缺 HTTPS 头 403。
- IP 判定探针：`_is_public_ip` 对 127.0.0.1/10.0.0.1/169.254.169.254/::1/::ffff:127.0.0.1/::ffff:169.254.169.254/0.0.0.0/64:ff9b::7f00:1/2002:7f00:1::1 均 False，8.8.8.8/2606:4700:4700::1111 为 True；`_resolve_public_host` 对 localhost/127.0.0.1/2130706433/0x7f000001/127.1/localhost./169.254.169.254/::ffff:127.0.0.1 均 False。
- 密钥与前端扫描：`git grep` 无真实密钥/私钥；`web/` 外部 URL 仅 GitHub 链接与 `web/site/model-settings.js:44` Jev 默认端点字符串；`web/` 中 `innerHTML` 仅 `web/live/live.js:700` 静态模板；`web/site/model-settings.js` 无 localStorage/sessionStorage/cookie/console/innerHTML。
- 文档审阅：`docs/contracts-v3.md`、`docs/v2/cloud-plan.md`、`docs/product/v2/*`、`docs/web/cursor-and-jev.md`、`docs/hosts/*`、`skills/tapjury/SKILL.md`、`web/site/docs.html`。
- 本报告文件：`docs/reviews/T-032-v2-review.md`（`role/tjreview` 本地提交，未 push）。
