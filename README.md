# TapJury

**让多个独立的 AI 用户在真实界面里试用你的产品，并用可追溯的证据告诉你：哪些功能真的通过了、哪里坏了、下一步该修什么。**

TapJury 是一个开源（MIT）的 AI 用户真实设备测试平台：Coding Agent（Codex / Claude Code / DeepSeek Harness）或开发者通过统一的 CLI 与 Skill 调用它，启动真实浏览器里的多个独立 AI 用户（各自拥有独立的性格、目标、会话、浏览器环境与证据），在真实界面上移动、点击、输入、滚动、切换页面，再由独立判定器依据验收判据与轨迹证据给出 `PASS / FAIL / BLOCKED / NOT_RUN` 结论，最终产出交互式网页报告与 JSON/Markdown 报告，并支持按 `case_id` 单项复测与版本对比。

> AI 用户的自我报告永远不构成成功证据；没有真实执行与可追溯证据时，结论只能是 `BLOCKED` 或 `NOT_RUN`。

## 功能亮点

- **官网 + 开箱即用的 Web 控制台**：首屏多光标协作分镜、真实回放样例、网址输入即测。默认仅监听本机回环 `http://127.0.0.1:8790/`。
- **输入网址自动测试**：输入产品 URL、选择 AI 用户人数 → 自动分析页面并生成计划（必测 / 探索）→ 一键开跑，无需手写 `plan.json`。
- **多 AI 用户多窗实时实况**：每位 AI 用户使用独立 Chrome profile 与独立会话，实况页并排展示多个真实浏览器窗口，每人有专属颜色、姓名与轨迹的光标；所有移动、点击、涟漪、滚动、页面切换均来自真实执行事件（毫秒时间戳、真实命中坐标与元素框），不是随机动画或录屏扮演。逐步观察帧旁常驻“步骤快照”，光标先行、命中反馈一次、画面随后切换。
- **交互式报告**：总览与四态计数、覆盖率、P0/P1/P2 检查清单、问题去重、受影响用户、证据截图、轨迹回放、修复建议、已处理勾选、单问题复测、版本对比。
- **用户自带模型配置**：正式模型设置面板，支持 **DeepSeek**（AI 用户规划 / 决策 / 操作与判定）与 **Jev Ultrafast**（动作模型：动作选择与目标定位，官方 TypeSafe System One 端点 `https://api.typesafe.ai/v1/systemone`）。支持测试连接、下拉选择模型、编辑、清除与独立连接状态。凭据不写入浏览器存储，经安全输入交给服务端，仅在运行期间以仅属主可读的临时文件存在，运行结束后删除。
- **Coding Agent Skill**：`skills/tapjury/SKILL.md` `--live` 模式立即返回可点击的实况地址、报告地址、`run_id` 与结构化结果；修复授权后按 `case_id` 自动复测。
- **安全边界**：本地测试环境默认；禁止真实支付、外部发送、未授权删除/发布等不可逆操作（执行器点击/按键前有安全门）；脱敏输出；本地 / 公网模式隔离（会话 Cookie、仅用户自带凭据、目标公网 IP 校验、限流与 TTL 清理）。
- **本地设备**：桌面与移动设备的原生执行能力目前处于“如实标注未验证/未覆盖”状态（见[已知限制](#已知限制与未覆盖项)）。

## 快速开始

环境要求：macOS / Linux，Python ≥ 3.12，[uv](https://docs.astral.sh/uv/)，本机已安装 Google Chrome（Playwright 使用真实 Chrome，`channel="chrome"`）。

```sh
git clone git@github.com:jerrystark7/TapJury.git
cd TapJury
uv sync
uv run tapjury serve            # 启动本地 Web 服务：http://127.0.0.1:8790/
```

打开 `http://127.0.0.1:8790/`：

1. 在首屏输入被测网址（本机样例或回环地址），例如先启动本地笔记样例：

   ```sh
   uv run python samples/notes-app/server.py --mode buggy --port 8765   # http://127.0.0.1:8765/
   ```

2. （可选）打开“模型设置”填写你自己的 DeepSeek API Key（必填才能运行真实 AI 用户）与 Jev API Key（可选，启用 Jev 动作模型），先点“测试连接”。
   - 未配置模型时可以直接体验官网的“真实回放样例”（`samples/replay-demo`，来自一次真实运行 `r-20261222T123852Z-b13f` 的脱敏只读快照，含真实移动采样与活动帧），但回放不是实时运行，也不能复测。
3. 点击“开始测试”→ 查看自动生成的计划预览 → 确认开跑 → 自动跳转到多窗实况页 → 结束后查看交互式报告，可点开问题查看证据、勾选已处理、发起单项复测。

样例应用（仅合成数据、仅回环地址、无外部网络）：

| 样例 | 启动 | 说明 |
| --- | --- | --- |
| 本地笔记 A/B/C | `uv run python samples/notes-app/server.py --mode good\|buggy\|fixed --port 8765` | `good` 正常版；`buggy` 缺陷版（界面提示“已保存”但重开读回旧内容）；`fixed` 修复版（用于同 `case_id` 复测） |
| 本地待办 | `uv run python samples/todo-app/server.py --port 8766` | 第二个独立样例，含“删除”入口用于验证不可逆操作安全门 |

## 统一 CLI

在仓库根目录用 `uv run tapjury ...`（默认 `--runs-dir .tapjury/runs`）。

```sh
# 本地 Web 服务（官网 / 实况 / 报告 / API）；默认只绑定 127.0.0.1:8790
uv run tapjury serve [--host 127.0.0.1] [--port 8790] [--runs-dir DIR] [--allow-remote] \
  [--replay-dir samples/replay-demo]

# 运行计划（--live：自动确保本地服务、立即打印 run_id / live_url / report_url，并持续输出进度）
uv run tapjury run --plan <plan.json> [--runs-dir DIR] --live [--max-steps N] \
  [--model-config-file <0600 JSON>] [--json]

# 非 live 运行（直接写入运行目录，runner 仍写 live/events.jsonl）
uv run tapjury run --plan <plan.json> [--runs-dir DIR] [--run-id ID] [--max-steps N] \
  [--model-config-file <0600 JSON>] [--json]

# 对已修复问题按原 case_id 单项复测
uv run tapjury retest --run <原 run 目录> --case <case_id> --target-version <VER> [--entry URL] \
  [--runs-dir DIR] --live [--max-steps N] [--model-config-file <0600 JSON>]

# 其它
uv run tapjury models test --kind deepseek|jev [--model-config-file <0600 JSON 或 - 读 stdin>] [--json]
uv run tapjury report --run <run 目录> [--json]
uv run tapjury handle --run <run 目录> --issue I-01 [--undo] [--json]
uv run tapjury stop --run <run 目录> [--case <case_id>] [--json]
uv run tapjury status --run <run 目录> [--json]
```

退出码（`run` / `retest`）：`0` 全部 `PASS`；`1` 存在 `FAIL`；`2` 存在 `BLOCKED` 或 `NOT_RUN`；`3` 配置/用法错误；`4` 运行时错误。`SIGINT` 等同于停止全部并仍会生成报告。

### 模型配置

模型设置面板与 CLI 使用同一配置模型，支持两种提供方：

| 提供方 | 作用 | 默认端点 | 默认模型 |
| --- | --- | --- | --- |
| `deepseek` | AI 用户的规划、操作决策、文本输入与最终判定 | `https://api.deepseek.com/anthropic`（Anthropic 兼容 `/v1/messages`） | 由用户填写（如 `deepseek-chat`） |
| `jev` | 动作模型：在真实页面上选择动作与目标定位（TypeSafe System One） | `https://api.typesafe.ai/v1/systemone` | `jev-latest` |

- 通过 CLI 传配置：`--model-config-file <0600 JSON>` 或环境变量 `TAPJURY_MODEL_CONFIG_FILE`。配置形如：

  ```json
  {
    "deepseek": {"api_key": "sk-...", "model": "deepseek-chat", "base_url": "https://api.deepseek.com/anthropic"},
    "jev": {"api_key": "...", "model": "jev-latest", "endpoint": "https://api.typesafe.ai/v1/systemone"}
  }
  ```

  文件权限必须为 `0600`；服务端创建的临时文件会在运行结束（或进程退出）后删除。未配置任何模型时，CLI 可回退读取 `TAPJURY_LLM_*` / `ANTHROPIC_*` 环境变量（仅本地开发用；公网模式会清除这些变量并拒绝继承开发者凭据）。
- 凭据不回显、不进 URL、不进日志/报告/截图，模型请求仅发往受信端点并禁用 3xx 重定向转发。
- **Jev 说明**：动作模型适配器、连接探测与运行接入已实现并有本地协议替身测试；由于开发环境未提供 Jev 密钥，**对真实 Jev 服务的端到端调用尚未实测**（详见[已知限制](#已知限制与未覆盖项)）。

## Coding Agent Skill 与宿主接入

- Skill 定义：`skills/tapjury/SKILL.md`（何时使用、安全边界、CLI 用法、实况/停止/复测流程、模型配置验证）。
- 宿主说明：`docs/hosts/codex.md`、`docs/hosts/claude-code.md`、`docs/hosts/deepseek-harness.md`。
- 典型用法：向 Coding Agent 提供被测本地产品与目标 → Agent 调用 `tapjury run --live`（或先 `tapjury serve`）→ 立即得到 `live_url` 与 `report_url` → 读取 `report.json` 的计数与问题 → 经用户明确授权后修复 → `tapjury retest --run ... --case <case_id>` 对比修复前后证据。

## 项目结构

```
tapjury/             Python 包
  shared/            共享契约：Plan/Case/User/Safety 模型、执行器协议、路径、脱敏、安全门、实况事件
  core/              LLM 客户端、提示词、自动规划、运行循环（多用户并发）、证据校验与判定、模型配置探测
  web/               真实 Chrome 执行器（CDP 几何/守卫/安全门）、Jev 动作选择器与协议探测
  report/            报告构建（report.json / report.md）、问题去重、复测对比
  server/            本地与公网模式 Web 服务（官网/实况/报告/API/SSE/会话隔离/限流）
  device/            设备能力清单（桌面/Android/iOS 现状如实上报）
  cli.py             统一 CLI
web/                 前端：site（官网）、live（实况）、report（报告）、assets（品牌与设计令牌）
samples/             本地样例应用（notes-app / todo-app）与脱敏真实回放快照（replay-demo）
skills/              Coding Agent Skill
docs/                工程、契约、产品设计、验收、审查与部署文档
tests/               单元 / 真实 Chrome / 服务 / CLI / 样本 / 报告 / 设备测试
```

## 安全与隔离

- **本地模式**（默认）：仅绑定回环地址，仅允许回环目标 URL，CSRF 防护（`Content-Type` + `Origin` + `Sec-Fetch-Site` 校验），运行目录禁止访问 `browser/**` 隔离 profile。
- **公网模式**（`tapjury serve --public`）：必须部署在可信 HTTPS 反向代理之后（未检测到可信 HTTPS 时拒绝接收凭据与真实任务）；签名 `HttpOnly` 会话 Cookie 与运行/分析属主校验，跨会话访问返回 404；仅使用用户自带模型凭据，不继承任何开发者环境变量；目标仅允许公网 IP（DNS 解析在每次请求/重定向/子资源/WebSocket 时运行时复验，拒绝私网、回环、链路本地与云元数据地址）；并发/用户数/步骤数/速率上限与运行 TTL 清理；回放快照只读。
- **执行安全门**：不可逆操作关键词拦截（含 `select` 选项与带修饰键的 `press_key`）、弹窗/重定向/WebSocket 守卫（含跨进程 iframe 与 pause-on-start 弹窗关闭）、`allow_irreversible` 必须为 `false`。
- **数据脱敏**：事件、报告与证据统一脱敏（主目录路径、邮箱、`sk-` 密钥、Bearer 令牌等）；项目内只保留脱敏样例，不含隔离浏览器 profile、原始用户截图或真实凭据。

公网部署清单、服务器现状与回滚步骤见 `docs/v2/cloud-plan.md`。**不得**把仅限本机的 8790 服务直接暴露到公网。

## 测试

```sh
TAPJURY_HEADLESS=1 uv run pytest -q          # 全量：单元 + 真实 Chrome（无头）+ 服务 + CLI + 样本 + 报告
uv run pytest tests/core tests/shared -q     # 仅核心与共享契约
uv run pytest tests/server -q                # Web 服务与公网模式
TAPJURY_LIVE_TESTS=1 uv run pytest -q        # 可选：需要真实模型凭据的端到端（默认跳过）
```

## 已知限制与未覆盖项

- **Jev 真实端点**：适配器、`probe_connection` 与运行期接入均有测试（HTTP 替身/假选择器），但未对 `api.typesafe.ai` 发起真实调用（无授权密钥），线上真实连通性需用户以自带密钥验证。
- **移动端与桌面原生设备**：`tapjury device capabilities` 如实报告 Android 需 Appium（未验证）、iOS 未验证、桌面 Freefall 后端未验证；当前真实执行路径为 Web（真实 Chrome）。
- **多用户并发与云端资源**：本地已验证 3 名 AI 用户并发真实浏览器；2G 内存的云主机需按 `docs/v2/cloud-plan.md` 限制并发（先 1 个运行、3 名用户以内），否则有 OOM 风险。
- **公网目标范围**：公网模式对含大量第三方 CDN/跨域资源的页面会因同源/白名单限制而呈现不完整（首轮上线验收使用自包含单源测试页）。
- **真实宿主会话**：Codex / Claude Code / DeepSeek Harness 的 Skill 文档与调用约定已就绪，三宿主的真实会话调用未逐一实测。
- **已知未覆盖的验收项**：键盘完整可达性 / 减弱动效 / 真机（移动物理设备）身份材料 / 异常恢复演练等由独立验收记录（`docs/qa/`、`docs/product/v2/visual-acceptance.md`）如实标注。

## 许可证

MIT（见 `LICENSE`）。
