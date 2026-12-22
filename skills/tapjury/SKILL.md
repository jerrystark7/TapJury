---
name: tapjury
description: 当用户要求用 TapJury 对本地产品做 AI 用户试用、观看实况/停止运行、查看 TapJury 运行结果/报告、对已修复问题进行同 case_id 复测，或验证/使用用户自带的 DeepSeek/Jev 模型配置时使用。通过统一 CLI 执行 serve/run/retest/models test/report/handle/stop/status（含 run/retest --live 实况流程与 --model-config-file），启动后立即给出可点击实况地址与 run_id，并以退出码、report.json 与 comparison 为唯一依据。
---

# TapJury 使用指南（Coding Agent）

TapJury 用多个独立的 AI 用户在**真实界面**上尝试完成自然语言任务，并由独立判定器按验收判据与轨迹证据给出结论。CLI 承载实际行为；本 Skill 只指导你如何安全地调用 CLI、在运行中给出可观看/可停止的实况入口、读取结果、在获得授权后复测并汇报。

## 何时使用

- 用户要求对本地 Web 产品运行 TapJury 试用，或让你准备/执行计划（`plan.json`）。
- 用户希望**实时观看**多名 AI 用户的试用过程、查看进度或中途停止。
- 用户让你查看某个 TapJury 运行目录的报告，找出仍失败、受阻或未测的任务。
- 用户已授权修复某个问题，需要按原 `case_id` 复测并对比修复前后证据。
- 用户要求重新生成报告、勾选/取消问题已处理状态、查看运行状态或启动本地 TapJury Web 服务。
- 用户要求验证自己的 DeepSeek / Jev 模型连接，或为 `tapjury run` / `retest` 提供自带的模型配置（网页模型设置面板或 0600 配置文件 / `TAPJURY_MODEL_CONFIG_FILE`）。

## 前提与安全边界（必须先确认）

1. **只用于本地测试环境与合成测试数据。** 计划必须是 `safety.environment=local`、入口为回环地址（`localhost`/`127.0.0.1`/`::1`，除非计划显式 `safety.allow_remote=true`）、`allow_irreversible=false`。禁止对生产环境、真实账号或不可逆操作发起试用。
2. **TapJury 不修改被测产品。** 只有用户给出**明确修复授权**后，你才能改动被测产品代码；试用授权本身不包含修复权限。范围变化需重新确认。
3. **信息隔离。** 不要把验收判据（`acceptance`）、证据检查点（`evidence_required`）、版本缺陷提示、源码、历史报告或答案传给操作用户；这些只由判定器使用。你只需按计划调用 CLI。
4. **不伪造证据。** 没有真实运行与可追溯证据时，明确说明缺失，不得宣称试用成功或问题已解决。
5. **实况地址仅在本机/获授权环境有效。** `tapjury serve` 默认只绑定 `127.0.0.1`，不部署公网、不推送、不发布。若宿主与浏览器不在同一台机器，说明如何回到运行所在的本机控制台打开链接，不得承诺公网可达或擅自开通公网。

## 统一 CLI

在 TapJury 仓库根目录用 `uv run tapjury ...`；若目标环境已安装 TapJury 可执行文件，也可直接 `tapjury ...`。默认 `--runs-dir` 为当前工作目录下的 `.tapjury/runs`，跨项目调用时建议显式传入 `--runs-dir`。

```sh
# 本地 Web 服务（实况页、报告页与 /api/*）；默认仅绑定回环地址 127.0.0.1:8790
uv run tapjury serve [--host 127.0.0.1] [--port 8790] [--runs-dir DIR] [--allow-remote] \
  [--replay-dir samples/replay-demo]

# 公网部署模式（仅用于部署在可信 HTTPS 反代之后；会话隔离、仅用户自带凭据、公网目标校验；本地默认不带 --public）
uv run tapjury serve --public --host 127.0.0.1 --port 8790 --runs-dir DIR

# 运行计划（实时实况流程：自动检查/拉起本地服务，立即输出 run_id 与可点击地址）
uv run tapjury run --plan <plan.json> [--runs-dir DIR] --live [--max-steps N] \
  [--model-config-file <0600 文件>] [--json]

# 非 live 运行（不启动服务，继续直接写入运行目录，同时 runner 仍写 live/events.jsonl）
uv run tapjury run --plan <plan.json> [--runs-dir DIR] [--run-id ID] [--max-steps N] \
  [--model-config-file <0600 文件>] [--json]

# 复测原运行中的必测 case（live：由 --run 目录 basename 取原 run_id，经服务创建新运行）
uv run tapjury retest --run <原 run 目录> --case <case_id> --target-version <VER> \
  [--entry URL] [--runs-dir DIR] --live [--max-steps N] \
  [--model-config-file <0600 文件>] [--json]

# 非 live 复测（可重复 --case；原运行目录不被修改）
uv run tapjury retest --run <原 run 目录> --case <case_id> [--case <case_id> ...] \
  --target-version <VER> [--entry URL] [--runs-dir DIR] [--run-id ID] [--max-steps N] \
  [--model-config-file <0600 文件>] [--json]

# 验证用户自带的模型连接（不打印密钥；--json 输出脱敏状态 JSON）
uv run tapjury models test --kind deepseek|jev [--model-config-file <0600 文件>] [--json]

# 仅重建报告 / 更新已处理勾选 / 停止控制 / 只读状态
uv run tapjury report --run <run 目录> [--json]
uv run tapjury handle --run <run 目录> --issue <I-01|U-01> [--undo] [--json]
uv run tapjury stop   --run <run 目录> [--case <case_id>] [--json]
uv run tapjury status --run <run 目录> [--json]

uv run tapjury --version
uv run tapjury --help
```

### `--live` 服务与输出行为

- 服务基址取 `TAPJURY_SERVER_URL`，否则默认 `http://127.0.0.1:${TAPJURY_SERVER_PORT:-8790}`。
- CLI 先 `GET /api/health`；若已有健康服务，会核对 health 返回的 `runs_dir`（服务端解析后的绝对路径）与本次 `--runs-dir`（`~` 展开并 `resolve()` 后的路径）：一致才复用；不一致、缺少 `runs_dir` 或无法比较时**不复用也不另起第二个服务**，直接以退出码 3 报错，并提示统一 `--runs-dir` 或设置 `TAPJURY_SERVER_URL` 指向匹配的服务（`--json` 时错误只写 stderr，stdout 保持为空/纯 JSON）。服务不可用时在后台以同一 `--runs-dir` 启动 `tapjury serve` 并等待最多 5 秒；自启进程以独立会话/进程组脱离 CLI 运行（stdin/stdout/stderr 不与 CLI 共享），CLI 退出或用户中断（SIGINT）不会将其一并结束。
- **运行结束后本地服务保持运行（T-021 F-05）**：运行成功、失败退出码 1/2/4 或用户中断后，CLI **不关闭**本次自启的 `tapjury serve`，继续为已打开的实况页与报告页提供服务，实况页结束后显示的“查看报告”可直接打开对应 `/report/<run_id>`。CLI 在结束输出中打印服务地址（默认 `http://127.0.0.1:<port>/`）与提示：“本地服务保持运行以便查看实况/报告；如需停止请结束该 tapjury serve 进程”。需要停止时请找到并结束该 `tapjury serve` 进程（例如按端口找到对应 PID 后结束，或使用 `ps` 查看命令行含 `tapjury serve` 的进程）。下次 `--live` 会先检测并复用同一 `runs_dir` 的既有健康服务，不会重复启动。若自启服务后在**启动运行之前**就失败（如计划被拒绝返回 HTTP 400 / 退出码 3），CLI 会关闭该自启服务以避免残留。原本已在运行且 `runs_dir` 匹配的外部服务保持不动，不会被终止。
- `run --live` 读取 `--plan` 内容并 `POST /api/runs {"plan": …, "max_steps": N}`；`retest --live` 由 `--run <目录>` 的 basename 取得原 `run_id` 后 `POST /api/runs/<原 run_id>/retest {"case_id","target_version","entry","max_steps": N}`（live 每次仅支持一个 `--case`；新运行 `run_id` 由服务生成，不能配合 `--run-id`）。
- `--max-steps`（默认 20）在 `--live` 下同样生效：CLI 侧与既有非 live 一致校验为正整数（非正数退出码 3，不联系服务）；服务端接受 1–200 的整数并透传给运行子进程。若服务端返回 400 校验错误（如 `invalid_max_steps`），CLI 按既有错误处理映射为退出码 3，且不重试。
- 启动请求被受理（HTTP 202）后，CLI **立即**输出 `run_id`、可点击的完整 `live_url`（`{base}/live/<run_id>`）与 `report_url`（`{base}/report/<run_id>`），绝不等待运行结束。
- 随后 CLI 轮询 `GET /api/runs/<id>`（间隔 ≤1 秒）并从 `<runs_dir>/<id>/live/events.jsonl` 打印逐人进度的一行式摘要（仅 `case_started`/`status`/`verdict`；**不打印任何模型思考或原始输出**）。
- 运行结束后按 `GET /api/runs/<id>/report` 的 `counts` 计算退出码并打印报告路径与 URL。`--json` 摘要字段为 `run_id, run_dir, report_json, report_md, counts, exit_code, live_url, report_url`（非 live 时 `live_url`/`report_url` 为 `null`）；`--live --json` 时 stdout 只输出最终 JSON，即时信息、逐人进度与结束时的服务保持运行提示（服务地址与停止方式）写到 stderr，保持机器可读。
- 不带 `--live` 的行为保持不变（直接调用 runner 与报告构建器）。

### 退出码（`run` 与 `retest`，含 `--live`）

| 退出码 | 含义 | 你的处理 |
| --- | --- | --- |
| `0` | 全部必测 PASS | 逐项核对证据后汇报通过；不得外推到未测平台或未复测任务 |
| `1` | 至少一个必测 FAIL | 读取 `report.json` 的 `issues`、受影响 case 与证据，列出待修项；未获授权不得修改产品 |
| `2` | 没有 FAIL，但至少一个 BLOCKED 或 NOT_RUN（含模型不可用、停止导致未完成） | 读取 `needs_retest` 与缺失条件，说明恢复/启动条件；不得当作通过 |
| `3` | 用法/计划/配置/服务错误（含平台未支持、目录已存在、无效计划、原运行不完整、服务不可用、已有服务 `runs_dir` 与 `--runs-dir` 不一致或无法比较、`--max-steps` 被服务端拒绝、`--runs-dir` 位于原运行目录内、模型配置文件缺失/权限过宽（非 0600）/非法 JSON/缺少 deepseek 配置） | 修正计划/参数/环境后重试，不修改原运行目录绕过校验 |
| `4` | 运行期基础设施错误（崩溃、运行 error 且无终态、报告无法生成等；报告可能不完整） | 如实说明失败与缺口；修复环境后再试，不宣称成功 |

`--json` 在 `run`/`retest` 成功执行后输出机器可读摘要：`run_id`、`run_dir`、`report_json`、`report_md`、`counts`、`exit_code`、`live_url`、`report_url`。无论是否使用 `--json`，都应以 `report.json` 的事实为准。

## 用户自带模型配置（DeepSeek 必需，Jev Ultrafast 可选）

产品内测试模型与开发 Bot 模型分离：`deepseek` 负责规划（`auto_plan`）、AI 用户决策、文字输入与判定复核；`jev`（可选）负责浏览器动作选择与目标定位，由本地隔离执行器复核后执行。未启用 Jev 时不得要求 Jev 凭据；Jev 失败或未验证时不得显示就绪，也不得静默改用其他动作模型。

### 网页模型设置面板（`web/site/model-settings.js` + `.css`）

- 挂载于 `#tj-model-settings-root`；若页面存在顶栏 `#tj-model-settings-open` / `#tj-model-settings-status` 会自动联动（不存在也能独立工作）。三行独立状态：
  1. **浏览器执行器**：读取 `GET /api/health`，显示“隔离 Chrome · 本机/云端”与可用并发（服务端未提供时如实写“可用并发未提供”）或“未连接 / 连接本机”；不显示、不收集任何密钥。
  2. **测试用户模型（DeepSeek，必需）**：模型选择 `deepseek-chat`（默认）/ `deepseek-reasoner` / 自定义模型名；仅写密码输入（`type=password autocomplete=off`）；“测试连接”只向同源 `POST /api/models/test` 发送 `{"kind":"deepseek","config":{"api_key","model"}}`（面板不提供任意 base_url 收件地址，按产品文档仅发往供应商可信地址）。状态映射为“正在验证… / 已连接 · 耗时 ms / 缺配置 / 授权失败 / 余额不足 / 限流 / 超时 / 不兼容 / 无法确认”并可取消；验证成功后输入框清空，“本次会话使用”生效后显示“本次已配置 · 替换 / 断开 / 立即清除”，并支持全局清除。
  3. **浏览器动作模型（Jev Ultrafast，可选）**：未勾选时不显示凭据字段也不索取任何 Jev 凭据，显示“当前由 DeepSeek 决策，独立 Chrome 执行并复核”；仅勾选后才显示 Jev API Key、模型 `jev-latest`、可信 endpoint（`https://api.typesafe.ai/v1/systemone`，只读展示）与独立“测试连接” → `POST /api/models/test {"kind":"jev","config":{"api_key","model","endpoint"}}`。未验证/失败显示“需验证/错误”，不得显示“已启用 Jev Ultrafast · 选择动作与目标”，也不得静默降级；验证成功并“本次会话使用”后才进入该模式。
- **密钥卫生**：页面内密钥只驻留页面 JS 内存（以及正在输入的密码框），本页不保存到浏览器存储，不写 cookie、URL、console、DOM 属性、错误回显或日志；错误消息中的密钥会被替换为 `[已脱敏]`。关闭面板不清除，但页面刷新 / `beforeunload` / `pagehide` / `clear()` 立即抹除；替换、断开、清除立即清空内存与输入框。面板在 DeepSeek/Jev 输入前与底部明确告知：测试连接和运行需将凭据交给服务端；运行期间服务端会临时存放（仅属主可读临时文件），运行结束后清理；测试连接与运行可能产生模型费用；页面内清除不会撤回已发出的请求；公网部署（`/api/health` 报告 `public:true`）时不承诺凭据留在本机。非安全上下文（非 HTTPS 且非 `localhost`/`127.0.0.1`）显示“仅浏览样例”，禁用密钥输入并拒绝接收凭据。
- **“全局清除”语义**：按 `docs/product/v2/model-settings.md` §3.7 实现为同时清除 DeepSeek 与 Jev 的会话内存凭据、取消进行中的验证、清空输入框并取消 Jev 勾选、恢复默认模式（契约 v3 §3 未另行定义“全局”，此处以产品文档为准）。
- **导出与集成契约**：`window.TapJuryModelSettings = { open(options?), close(), isReady(), getModelConfig(), clear(), onChange(cb) }`；`open({reason:"need-model", context})` 顶部按 context 如实显示“返回网页测试 · 已保留网址、目标和 N 人设置”（不回显网址参数或私密任务文本）；`isReady()` 仅在 DeepSeek 已连接且已“本次会话使用”、且勾选 Jev 时 Jev 也已验证并启用时为真；`getModelConfig()` 就绪时返回 `{deepseek:{api_key,model}, jev:{api_key,model,endpoint}|null}`，未就绪返回 `null`；`onChange(cb)` 返回取消订阅函数。窗口事件：`tj-model-settings-change`（`detail {ready, status, mode}`，`status ∈ ready|needs-config|needs-attention|verifying|readonly`，`mode ∈ none|deepseek|deepseek+jev`）与 `tj-model-settings-ready`（ready 由 false 变 true 时）。页面“开始测试”前必须检查 `isReady()`，未就绪调用 `open({reason:"need-model", context:...})`；就绪后把 `getModelConfig()` 作为 `model_config` 发给 `POST /api/analyze` 与 `POST /api/runs`。连接成功或关闭面板不得自动启动测试。

### Coding Agent / CLI 流程

1. **优先让用户在本地浏览器模型设置面板输入密钥**（页面内不保存到浏览器存储；测试连接和运行会交给服务端，运行期间服务端以仅属主可读临时文件临时存放并在运行结束后清理，测试连接与运行可能产生模型费用）。**严禁要求用户把密钥贴进聊天、模型提示、命令参数、计划、报告、日志或仓库**，也不要替用户索取或保存真实凭据。
2. 若用户已自行准备仅属主可读写的 0600 配置文件（内容 `{"deepseek":{"api_key":"…","model":"deepseek-chat"},"jev":{…}|null}`，或扁平 `ModelConfig` 字段如 `api_key/model/base_url/endpoint`），用 CLI 验证连接：

```sh
chmod 600 <模型配置文件>           # 权限过宽（group/other 可读）会被拒绝（退出码 3）
uv run tapjury models test --kind deepseek --model-config-file <模型配置文件> --json
uv run tapjury models test --kind jev --model-config-file <模型配置文件> --json
```

3. 用同一配置启动试用 / 复测（非 live 与 `--live` 均支持）：

```sh
uv run tapjury run --plan <plan.json> --runs-dir <runs_dir> --live \
  --model-config-file <模型配置文件>
uv run tapjury retest --run <原 run 目录> --case <case_id> --target-version <VER> \
  --runs-dir <runs_dir> --live --model-config-file <模型配置文件>
```

   - 配置来源优先级：`--model-config-file PATH` > 环境变量 `TAPJURY_MODEL_CONFIG_FILE` > `models test` 的 stdin JSON。两者同时存在时显式参数优先。`run/retest` 不读 stdin，未提供文件/环境变量时保持原有行为（继续使用现有环境回退）。
   - 服务端子进程场景（T-026）通过 `TAPJURY_MODEL_CONFIG_FILE=<0600 路径>` 传递，CLI/runner 读取后用于该次运行的 planner/LLM 调用；密钥绝不进入命令行参数、日志、输出或运行工件。服务端同时标记 `TAPJURY_MODEL_CONFIG_EPHEMERAL=1` 时，该临时凭据文件由 CLI 用毕在 `finally` 中尽力删除（覆盖退出码 0/1/2/3/4、异常与中断；仅删普通文件，不跟随符号链接）；用户显式 `--model-config-file` 提供的文件、stdin 以及无该标记的环境变量文件永不删除（显式参数优先时 env 文件也不删除）。
   - 非 live：配置作为 `model_config=` 注入 `run_plan`（核心创建显式凭据客户端，不读 `TAPJURY_LLM_*` 环境变量；配置含非空 `jev` 时以 `{"deepseek": ModelConfig, "jev": ModelConfig}` 包装传入以启用 Jev 动作选择，仅 deepseek 时仍传单个 `ModelConfig`）；`--live`：`--model-config-file` 的配置按契约 v3 §3 形状 `{"deepseek":{...},"jev":{...}|null}` 放进 `POST /api/runs` / `POST /api/runs/<id>/retest` 请求体。
   - 文件缺失、权限过宽（非 0600）、非法 JSON、格式无效或缺少 deepseek 配置时拒绝并退出码 3，且不把文件内容写入日志/错误。
4. **`models test` 退出码**：`0` = `connected`；`3` = `missing_config` 或配置/用法错误；`2` = 其他未连接状态（`auth_failed` / `insufficient_balance` / `rate_limited` / `timeout` / `incompatible` / `error`）。`--json` 仅输出脱敏 JSON（`kind/ok/status/message/http_status/latency_ms`），非 JSON 输出人类可读摘要；均不含密钥，不自动重试。
5. **缺配置时**：若 `models test` 返回 `missing_config` / `tapjury run --live` 返回 `missing_model_config` / 面板显示“缺配置”，应提示用户到本地模型设置面板（`/` 页面顶栏“模型设置”）完成验证与“本次会话使用”，或由用户自行提供 0600 文件 / `TAPJURY_MODEL_CONFIG_FILE`；不得伪造密钥、不得把密钥写进命令或计划、不得回退到开发者默认密钥（`--public` 模式强制要求用户配置）。
6. **实测边界**：模型设置面板在真实本地 Chrome + 本地 stub `/api/models/test` 下的渲染/状态映射/清除/焦点/非安全上下文与模拟 `site.js` 门控由 `tests/cli/test_model_settings_browser.py` 验证；`models test`、`--model-config-file`、环境变量与 `model_config` 透传由 `tests/cli/test_models_cli.py` 以本地 stub HTTP 与假执行器验证。**真实 `/api/models/test`（T-026）已用真实 DeepSeek 端点实测（有效凭据 `connected`、合成无效凭据 `auth_failed`、缺配置 `missing_config`，TJLead 记录）；Jev 真实调用仍未实测（缺授权凭据）**，不得把 stub 测试或 `test_connection` 成功当作 Jev 或真实对话调用已实测的证据。

## 标准流程

### 1. 确认范围

- 读取并核对计划：产品、版本标签、平台、入口、必测（`must`）与探索（`explore`，默认不运行、不计入必测分母）case、用户与合成起始资料。
- 若用户尚未提供计划，先按 `docs/contracts.md` §2 准备 `plan.json` 并让用户确认必测范围。计划 `target.version` 只用不透明标签（如 A/B/C），不得写“缺陷版”等性质。
- 当前实测支持 `platform=web`（真实 Chrome）；桌面/Android/iOS 为未验证/未支持（`GET /api/apps/capabilities` 如实报告），不得用模拟、网页预览或替换手段假装支持。

### 2. 启动试用（live 流程，立即给出实况入口）

```sh
uv run tapjury run --plan <plan.json> --runs-dir <runs_dir> --live
# 需要机器可读摘要时：
uv run tapjury run --plan <plan.json> --runs-dir <runs_dir> --live --json
```

**启动后立即（在任何等待之前）**，在你的回复中写入：

- “测试已开始”与真实 `run_id`；
- 可点击的实况地址 `live_url`（来自 CLI 第一时间输出的 `live_url:` 行；宿主支持内嵌浏览器/链接时直接展示，否则提供外部浏览器链接）；
- 结束后的报告地址 `report_url`（同样可点击）；
- 查看进度与停止的方式：终端逐人进度、宿主内嵌/外部浏览器实况，以及停止入口。

不得等待运行结束才发链接。运行期间：

- 可查看：宿主内嵌实况页（若宿主支持）或外部浏览器打开 `live_url`；终端输出逐人 `case_started` / `status` / `verdict` 一行式进度；无图形环境也可读 `--json`/`status`/报告文件。
- 可停止：`POST /api/runs/<run_id>/stop`（body `{"case_id": null}` 停止全部，或 `{"case_id":"N-03"}` 停止单人），或执行 `uv run tapjury stop --run <runs_dir>/<run_id> [--case <case_id>]`。停止后不再发起新动作；已成立结果保留，进行中且证据不足记 BLOCKED，尚未开始记 NOT_RUN。停止/中断不是产品缺陷也不是通过。
- 结束或中断后：若服务是本次 `--live` 自启的，本地服务会保持运行（CLI 输出服务地址与停止提示）；已打开的实况页可见结束态并显示“查看报告”，可直接打开报告。下次 `--live` 会复用同一 `runs_dir` 的既有服务；截图/实机证据仍以真实运行产物为准。
- 非 live 的 `uv run tapjury run ...` 仍可用，但没有即时实况入口，只在结束后输出结果。

若退出码为 3 或 4，先排查配置/环境/服务/报告模块问题，不要基于不存在的报告下结论。

### 3. 按 `report.json` 读取结论与证据

先核对产品、版本、平台与范围（`cases`、`scope`），再逐项读取：

- **FAIL**：进入待修列表。读取 `issues[]`（`id`、`priority`、`category`、`title`、`impact`、`expected`、`actual`、`fix_goal`、`repro_steps`、`evidence`、`affected_cases`、`affected_users`、`status`）以及相关 `cases[].result`、`reason`、`evidence`。引用证据编号（如 `E02`）与 `evidence[]` 中相对运行目录的路径/摘要；截图缺失或标注“证据不可用”时如实说明。
- **BLOCKED**：进入 `needs_retest.blocked`，向用户说明缺失条件与恢复条件；这不是产品缺陷，也不是通过。
- **NOT_RUN**：进入 `needs_retest.not_run`，说明未启动原因与启动条件。
- **PASS**：可追到 `evidence[]` 中对应检查点的步骤记录；汇报时引用证据编号，不只说“通过”。
- 核对计数：`pass + fail + blocked + not_run = must_total`；`attempted = pass + fail + blocked`；`conclusive = pass + fail`。不要把不同轮次结果拼成一轮全通过。
- 查看 `platform_support`：只有被测平台标记 `tested_in_this_run`，其余一律 `not_verified`；Web 结论不扩展到桌面或移动平台。
- `handled` / 勾选只表示“已处理”，不改变 `result` 或 `status`；未经复测，任何勾选都不能把 FAIL 改成 PASS。

### 4. 汇报并等待修复授权

运行结束或被中断后，回复至少包含：

- 可点击的报告地址（`report_url` 或本机报告文件/路径），以及同一个 `run_id`；
- 结构化结果：四态计数、逐项结论与证据编号、首要问题与影响用户；
- 未测范围：BLOCKED/NOT_RUN、探索项、未复测 case 及各自恢复/启动条件；
- 单项复测入口（等待修复授权后使用）：`uv run tapjury retest --run <run 目录> --case <case_id> --target-version <新版本标签> --runs-dir <runs_dir> --live`；
- 若实况页因前端未就绪、无图形环境或跨机器而不可打开，明确说明并给出终端逐人进度/`report.json`/`report.md` 的结构化读取方式，不把“看不见页面”说成运行失败或通过。

**没有明确修复授权时停在建议与复测方法，不修改被测产品。**

### 5. 获授权后修复并复测

1. 仅在用户明确授权范围内修改被测产品；保持原任务本义、角色、测试资料与验收判据不变。
2. 使用原运行目录与相同 `case_id` 发起复测（原运行目录只读，不会修改其任何文件）：

```sh
uv run tapjury retest --run <原 run 目录> --case <case_id> --target-version <新版本标签> \
  [--entry <URL>] --runs-dir <runs_dir> --live
```

`--live` 复测由 `--run` 目录的 basename 取原 `run_id`，经本地服务创建**新的**运行（新 `run_id` 由服务生成）；同样立即给出新 `live_url`/`report_url`，并按新运行报告计算退出码。原运行目录的任何文件都不被修改。若需要一次复测多个 case，请分别发起多次单项 live 复测，或使用非 live `retest`。

复测会生成**新的运行目录**：派生计划只保留选中的 must case、`plan_id` 加 `-retest`、`target.version` 换为新标签（`--entry` 可选覆盖），并在新 `run.json.retest_of` 记录原 `run_id`、`case_ids` 与 `target_version_from`。

### 6. 读取 `comparison` 并逐项汇报

读取新运行 `report.json` 的 `comparison`（每项对应一个复测 case）：

- `verified_resolved`：本次 PASS。若原问题还关联其他未复测的失败 case，注意 `note` 中的“已验证 1/N，另 N-1 项仍待复测”，不得宣称整项问题已全部解决。
- `still_failing`：本次仍 FAIL，保留前后证据，回到失败细节继续处理。
- `unverified`：本次 BLOCKED/NOT_RUN，修复效果未确认，保留前次失败并列出恢复/启动条件。
- 对照 `evidence_before` 与 `evidence_after`、`original_result` 与 `current_result`；未复测的任务（原运行中其它 case）保留旧结论，不得声称它们在新版本通过。
- 复测退出码只按**新运行**的必测结果计算（0/1/2）。

汇报内容至少包含：新运行 `run_id`/目录与报告路径（及可点击报告地址）、新实况地址、每个复测 case 的前后结果与证据编号、仍失败/未确认项、以及哪些关联任务尚未复测。

## 其它子命令

- `tapjury serve [--host 127.0.0.1] [--port 8790] [--runs-dir DIR] [--allow-remote] [--replay-dir DIR] [--public]`：启动 Web 服务。本地默认不带 `--public`（单用户、仅回环目标）；`--public` 为公网部署模式（会话隔离、仅用户自带凭据、公网目标校验），必须位于可信 HTTPS 反代之后，不得直接暴露到非 HTTPS 入口。非回环 `--host` 或参数错误退出码 3，绑定失败退出码 4。`--allow-remote` 仅在用户明确授权非回环测试目标时使用。
- `tapjury report --run <run 目录>`：仅重新生成 `report.json`/`report.md`，不改变运行结论或原始证据。
- `tapjury handle --run <run 目录> --issue <I-01|U-01> [--undo]`：更新 `handled.json` 并重建报告；只表示使用者已处理，不改变 `result`/`status`。
- `tapjury stop --run <run 目录> [--case <case_id>]`：原子写入 `control.json`，停止全部或单个 case；运行已结束时为无害空操作并返回 0。SIGINT 等价 `stop_all`（`run.json.stop_reason="signal:SIGINT"`），仍会生成报告。停止后不再发起新动作；已成立的结果保留，进行中且证据不足记 BLOCKED，尚未开始记 NOT_RUN；恢复须重新确认范围，不自动续跑。
- `tapjury status --run <run 目录> [--json]`：只读查看状态与计数，不修改任何文件。

## 严格禁止

- **禁止把 AI 自述或模拟记录当作通过。** 操作者自己说“完成了”“已保存”，或点击完成、进度结束，都不能直接产生 PASS；只有独立判定器引用真实观察步骤的全部证据检查点才能 PASS。
- **禁止把模拟、Mock、假执行器、dry-run、测试替身、脚本回放、录制内容或单元测试当作实机成功证据。** 单元测试（如 `tests/cli/**` 的假执行器/假模型/假报告构建器/stub 服务）只验证 CLI 逻辑，不是实机覆盖，不能补足真机证据。
- **禁止伪造或补写证据。** 不得编造截图、步骤、检查点、判定结果或修复前后对比；证据缺失时如实说明。
- **禁止把模型思考或原始回复写进汇报/前端/报告。** 终端进度只转述 `case_started`/`status`/`verdict` 一行式摘要；不得粘贴原始模型输出、思考链、验收判据或密钥。
- **禁止把密钥写入聊天、命令参数、计划、日志、报告、仓库或浏览器持久存储/cookie/URL。** 模型凭据只可来自用户在本地模型设置面板的安全输入（页面内不保存到浏览器存储；测试连接和运行时由面板交给服务端临时存放，运行结束后清理）或用户授权的 0600 配置文件 / `TAPJURY_MODEL_CONFIG_FILE`；不得向用户索取真实密钥或把测试用假密钥用于真实运行。
- **禁止修改原运行目录。** 除 CLI 自身允许的 `handled.json` 与重生成的报告外，不改动、不删除、不覆盖原运行文件；复测必须写入新运行目录。
- **禁止用勾选代替复测。** 不得通过 `handle` 把 FAIL 标成通过或宣称已修复。
- **禁止越权或越界。** 不在未获授权时修改被测产品；不将验收判据、缺陷提示、源码或答案泄露给操作用户；不运行非本地/生产环境或不可逆操作；不把本地服务暴露到公网。

## 平台与宿主声明边界

- **Web**：结论仅限计划指定的本地 Web 目标在本轮真实 Chrome 运行中的范围；`platform_support.web` 仅为 `tested_in_this_run` 时有效。
- **桌面 / Android / iOS**：当前均为未验证/未支持（`not_verified` 或能力接口如实报告的原因），不得用 Web 结论替代，也不得用 Android 结果代替 iOS；模拟、网页预览、模拟器演示必须明确标注且不能补足实机覆盖。
- **宿主可视化方式**：支持内嵌的宿主可直接展示实况链接；其他宿主提供外部浏览器链接与终端逐人进度；无图形环境仍可读 `run_id`、状态、已验证数、停止控制与 `report.json`/`report.md` 结构化结果。
- 各宿主（Codex、Claude Code、DeepSeek Harness）的 Skill 安装路径与接入说明见 `docs/hosts/`。自动触发依赖各宿主对 skill 的支持；**各宿主真实会话内的自动发现、调用与可视化接入状态以 `docs/hosts/` 的逐宿主实测记录为准，未实测的明确标注“未实测”**。如果宿主未自动加载本 Skill，可显式要求 Agent 读取项目内安装的 `SKILL.md`。
- 本仓库的 Web 执行器、报告构建器与本地服务均已实现；CLI 的 `serve` / `--live` 行为由 `tests/cli/**` 验证（stub 测试与本地服务测试不等于真实模型实机证据）；真实 Chrome + 真实模型的端到端运行需显式开启 `TAPJURY_LIVE_TESTS=1`，结果以实际运行记录为准。
- T-028 的模型设置面板与 `models test` / `--model-config-file` 由本地 stub HTTP 与真实本地 Playwright Chrome（stub `/api/models/test` 响应）验证；真实 `/api/models/test`（T-026）的 DeepSeek 端点已实测（有效凭据 `connected`、合成无效凭据 `auth_failed`、缺配置 `missing_config`）；Jev 真实调用仍未实测（缺授权凭据），三宿主真实会话仍为**未实测**。
