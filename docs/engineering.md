# TapJury 工程设计（T-002）

负责人：TJLead。产品依据：[brief.md](product/brief.md)、[journeys.md](product/journeys.md)、[report.md](product/report.md)（T-001，基线 `ae3bbd9`）。
数据结构、文件布局、接口、CLI 与退出码的冻结定义见 [contracts.md](contracts.md)。

## 1. 最小架构

- **一个 Python 3.12 CLI 进程** `tapjury`（`tapjury.cli:main`），不引入常驻服务、数据库或在线控制台。
- **简单数据结构 + 本地文件**：计划是 JSON，运行产物是运行目录下的 JSON / JSONL / Markdown / PNG。
- **决策与执行分离**：AI 用户（TJCore）只根据真实界面观察决定下一步；浏览器执行器（TJWeb）负责真实 Chrome 操作与取证；判定（TJCore）只依据验收判据与轨迹证据；报告（TJReport）只整理事实，不能补结论。
- **零散依赖**：运行时依赖只有已核实的 `playwright==1.66.1`（驱动本机真实 Chrome，使用独立 profile）；其余模块用标准库。上游 jev-ultrafast 的 Browser 操作层由 TJWeb 核对后决定复用范围并回报锁定版本，任何新增依赖只由 TJLead 写入根配置。
- **默认只允许本地环境**：计划校验强制 `local`、回环入口、禁止不可逆操作；证据在写入轨迹与报告时统一脱敏。

## 2. 目录边界与所有权

| 路径 | 负责人 | 职责 |
| --- | --- | --- |
| `tapjury/shared/**`、`pyproject.toml`、`uv.lock`、`.gitignore` | TJLead | 公共契约、模型与存储路径、脱敏、根配置与依赖锁 |
| `tapjury/core/**` | TJCore | AI 用户人格与目标、会话隔离、多用户调度、操作决策（LLM 客户端与提示）、结果判定、轨迹与 verdicts、停止控制 |
| `tapjury/web/**` | TJWeb | 真实 Chrome 执行器（Playwright + jev-ultrafast 操作层复用）、独立用户环境、观察/动作/截图、close/reopen app |
| `tapjury/report/**` | TJReport | `report.json` / `report.md`、问题聚合去重优先级、优化清单与勾选、证据索引、复测对比 |
| `tapjury/cli.py`、`tapjury/__main__.py`、`skills/**`、`docs/hosts/**` | TJBridge | 统一 CLI（run/retest/report/handle/stop/status）、Agent Skill、Codex/Claude Code/DeepSeek Harness 接入 |
| `samples/notes-app/**`、`tests/samples/**`、`docs/qa/**` | TJQA | 被测笔记样例（good/buggy/fixed）、计划文件、黑盒验收与回归、故障注入 |
| `tapjury/device/**` | TJDevice | 桌面（freefall）与移动（Appium）执行器，第四、五阶段 |
| `docs/product/**` | TJProduct | 产品文档（已完成，不再改动） |
| `docs/engineering.md`、`docs/contracts.md`、`tests/shared/**` | TJLead | 工程设计与冻结契约、契约自测 |
| `tests/core/**`、`tests/web/**`、`tests/report/**`、`tests/cli/**`、`tests/device/**` | 各模块负责人 | 各自单元测试与实机冒烟 |

规则：

1. 只改自己范围内的文件；不得修改 `tapjury/shared/**`、根配置、依赖锁及其他角色的目录。需要契约变更或新依赖时在回报中提出，由 TJLead 在 `main` 修改。
2. 每个角色在 `~/orca/workspaces/TapJury/<角色>` 的专用工作树、分支 `role/<角色>` 上开发；需要最新 `main` 时在工作树内 `git merge main`。一律不 push 远程。
3. 单元测试可用假执行器/假模型驱动逻辑，但不得把假执行器、模拟点击、dry-run 或 Mock 当作实机成功证据；证据只来自真实 Chrome 和真实模型调用。
4. 每张任务回报：产物与提交 SHA、修改文件、验证命令与实际结果、剩余问题与阻塞。

## 3. 数据流

```text
plan.json
   │  Plan.load() 校验（local / 回环入口 / 禁止不可逆 / 必测非空）
   ▼
tapjury.core.runner.run_plan()
   ├─ 写 run_dir/plan.json、run.json
   ├─ 每个必测 case 一个独立会话（并发，最多 3）
   │     Session = Executor.start_session(case, user)   ← TJWeb：独立 Chrome profile + 入口 + seed
   │     循环（默认最多 20 步）：
   │        观察 Observation（文本 + 元素表 + 截图）
   │        → 操作者 LLM 只读：人格、目标、前置资料、当前真实界面、自己的历史
   │        → Action 校验后交 Session.act() 执行 → 新 Observation + 截图
   │        → 写 sessions/<case_id>/trace.jsonl（observation / decision / action / event）
   │     结束（done / blocked / 步数上限 / 停止 / 错误）
   │        → 判定 LLM 只读：验收判据 + evidence_required + 轨迹与证据编号
   │        → TJCore 校验判定（缺证据或输出不完整降级 BLOCKED）→ verdicts.json
   └─ 写 run.json 最终状态；NOT_RUN 只由 runner 对未启动 case 标注
   ▼
tapjury.report.build.build_run_report(run_dir)   ← TJReport
   ├─ report.json（必测分母、四种结果计数、问题清单、证据索引、平台支持状态、comparison）
   └─ report.md（人读与勾选；章节顺序遵循产品报告设计）
   ▼
tapjury retest → 新运行目录（retest_of 指向原运行）→ 原运行不被修改；新报告含复测对比
```

## 4. 平台支持状态

| 平台 | v0.1 状态 | 说明 |
| --- | --- | --- |
| Web（真实 Chrome） | 开发中（第三阶段 MVP） | 本机已安装 Google Chrome；独立 profile；close/reopen 保留应用数据 |
| 桌面原生应用 | 未验证，第四阶段 | TJDevice 先核对 `walidboulanouar/freefall` 的 MCP 操作层 |
| Android 真机 | 未验证，第五阶段 | Appium |
| iOS 真机 | 未验证，第五阶段 | Appium；Android 结果不能代替 |

`tapjury run` 在 v0.1 只执行 `platform=web` 的计划；其他平台直接以退出码 3 说明“该平台尚未支持/未验证”。报告始终把被测平台之外的平台标为 `not_verified`，Web 结论不扩展到桌面或手机。

## 5. 安全、停止与隐私

- **校验层**：`Plan.validate()` 拒绝非 local 环境、非回环入口（除非显式 `allow_remote`）、`allow_irreversible=true`、空必测清单。
- **停止**：`tapjury stop --run <dir> [--case <id>]` 原子写入 `control.json`；运行器在每次模型决策与每次动作前检查；SIGINT 等价于全部停止。停止后不再发起新动作，进行中证据不足的 case 记 BLOCKED，未启动的记 NOT_RUN，已成立的 FAIL/PASS 保留。
- **脱敏**：`tapjury.shared.redact` 在写入轨迹、提示词、报告前处理文本（用户主目录、邮箱、`sk-` 密钥、Bearer 令牌、计划 `safety.redact` 字面量）。截图为隔离测试浏览器页面区域、仅含合成测试数据；不可安全展示的证据不提供原件入口。
- **修复授权**：TapJury 不修改被测产品；修复由 Coding Agent 在获得明确授权后自行完成，再调用 `tapjury retest`。

## 6. 任务依赖与批次

| 任务 | 负责人 | 依赖 | 状态 |
| --- | --- | --- | --- |
| T-001 产品设计 | TJProduct | — | 完成 `ae3bbd9`，已并入 main |
| T-002 工程设计 + 共享契约 | TJLead | T-001 | 本轮提交 |
| T-003 核心：AI 用户、调度、判定、轨迹、LLM 客户端 | TJCore | T-002 | 第一批（并行） |
| T-004 Web 执行器：真实 Chrome、独立环境、证据 | TJWeb | T-002 | 第一批（并行） |
| T-005 笔记样例 good/buggy/fixed、计划、黑盒验收 | TJQA | T-002 | 第一批（并行） |
| 集成评审与第一次合并 | TJLead | T-003/4/5 | 第一批之后 |
| T-006 报告与复测对比 | TJReport | T-002（读契约产物，可与 T-007 并行） | 第二批 |
| T-007 CLI + Skill + 三宿主接入 | TJBridge | T-003/4/6 接口（契约冻结，可与 T-006 并行） | 第二批 |
| 候选版本实机验收（同一 SHA） | TJQA | T-006/7 合并 | 第三批 |
| 独立代码审查（同一 SHA） | TJReview | 同一候选 SHA | 第三批（与 TJQA 并行） |
| T-008 桌面 Freefall；移动 | TJDevice | Web MVP 验收后 | 第四、五阶段 |

每批最多 3 个执行者；不重复派单、不重复唤醒；完成者回报产物、提交、验证命令与结果。

## 7. 升级版（Live Web）增量

需求源 `~/Documents/TapJury-Orca/03-live-web.txt`（2026-12-22）：官网、网址/App 自动开始、多用户实时实况、交互式 Web 报告、Skill 可视化。增量契约与目录边界见 [contracts-live.md](contracts-live.md)：

- 新增本地 Web 服务 `tapjury serve`（`tapjury/server/**`，TJLead）、live 事件日志（`tapjury/shared/live.py`，`<run_dir>/live/events.jsonl`）、自动规划（`tapjury/core/planner.py`，TJCore）。
- 前端静态目录 `web/`：`web/site/**`、`web/report/**`、`web/assets/**`（TJReport）；`web/live/**`（TJWeb）。
- 执行器新增 `Observation.viewport`、`ActionResult.meta` 几何采集与 `Safety.allowed_origins` 授权 origin 拦截（TJWeb）。
- CLI/Skill：`tapjury serve`、`tapjury run|retest --live`（立即输出实况地址与 run_id）、三宿主实测记录（TJBridge）；App 入口与设备状态（TJDevice）。
- v1 的 CLI、JSON/Markdown 报告、handled、comparison、退出码与安全边界保持不变。
