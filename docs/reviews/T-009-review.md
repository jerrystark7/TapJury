# T-009 独立代码审查报告（候选 `ebe1e7d`）

| 项 | 值 |
| --- | --- |
| 任务编号 | T-009 候选版本独立代码审查（TJReview） |
| 被审 SHA | `ebe1e7d2bcd59a0f2e5b6c95ef3f88a899e1950f`（`main` 候选；`role/tjreview` 基线即该 SHA） |
| 审查工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`） |
| 审查日期 | 2026-12-22 |
| 评审依据 | `docs/contracts.md`（v1 冻结）、`docs/engineering.md`、`docs/product/{brief,journeys,report}.md`、`docs/hosts/*.md`、`skills/tapjury/SKILL.md`、`samples/notes-app/**` |
| 修改范围 | 仅新增本文件 `docs/reviews/T-009-review.md`；未改任何生产代码、测试、共享契约、根配置或样例；未合并、未发布 |
| 结论 | **changes-required（需修改后复审）** —— 无 Blocker；有 3 项 Major（M-01～M-03）建议在交付前修复或由 TJLead 明确处理意见，其余 Minor/Nit 可在同一修复批次处理 |

## 1. 范围与方法

1. 只读通读 `tapjury/shared/**`、`tapjury/core/**`、`tapjury/web/**`、`tapjury/report/**`、`tapjury/cli.py`、`skills/tapjury/SKILL.md`、`docs/hosts/**`、`samples/notes-app/{server.py,static/app.js,plans/*.json,acceptance.md}` 与 `tests/**` 全部测试源码。
2. 在 `tjreview` 工作树 `uv sync` 后本地复跑全量测试与 CLI 基本命令；未访问外部网络、未调用真实模型、未操作真实个人数据。
3. 在临时目录（`/tmp` 与 `tempfile.mkdtemp`）用仓库内 `tests/report/report_fixtures.py` 构造合成运行目录，复现或验证本报告中的问题；未改动任何既有运行目录。
4. 只读查看 TJLead 集成冒烟产物（TapJury 主工作树 `.tapjury/runs/{smoke3-buggy,smoke3-good,smoke3-retest-C}`），用于核对真实报告结构与脱敏结果（仅作交叉印证，不替代 TJQA T-008 独立实机验收）。
5. 全程按 `docs/contracts.md` §1–§14 与 `docs/product/brief.md` A01–A09、`docs/product/report.md` 逐项对照。

### 1.1 实际验证命令与结果

| 命令 | 实际结果 |
| --- | --- |
| `uv sync` | 安装 `playwright==1.66.1`、`pytest==9.2.0` 等 8 个包，成功 |
| `TAPJURY_HEADLESS=1 uv run pytest -q` | **227 passed, 3 skipped in 70.65s**（与预期一致；复跑一次 55.08s 同为 227 passed, 3 skipped） |
| `TAPJURY_HEADLESS=1 uv run pytest -q -rs` | 3 个 skip 理由：`tests/cli/test_e2e_pending.py` 两项（“待 T-004/T-006 合入后补跑；当前仅为 skip 占位，不构成实机证据”）、`tests/core/test_live_smoke.py` 一项（`live tests disabled (set TAPJURY_LIVE_TESTS=1 to enable)`） |
| `uv run tapjury --version` | `tapjury 0.1.0`，退出码 0 |
| `uv run tapjury --help` | 列出 `run/retest/report/handle/stop/status` 六个子命令，退出码 0 |
| 无模型配置下 `uv run tapjury run --plan samples/notes-app/plans/plan.good.json --runs-dir /tmp/... --run-id r-nomodel --json` | 退出码 2；`counts`: must_total 3, attempted 3, conclusive 0, pass 0, fail 0, blocked 3, not_run 0；未启动 Chrome（`sessions[].screenshot_count=0`、`status=error`）；`platform_support.web` 仍为 `tested_in_this_run`（见 m-05） |
| 只读检查 `smoke3-buggy` / `smoke3-good` / `smoke3-retest-C` | `report.json` 顶层必备字段齐全；`counts` 恒等式成立（2+1+0+0=3、3+0+0=0）；E01–E11 编号按 plan case 顺序再按 step 升序；`report.json`/`report.md`/`trace.jsonl`/`verdicts.json`/`plan.json`/`run.json` 中未出现 `/Users/`；`smoke3-retest-C` 的 `retest_of` 与 `comparison`（N-03 FAIL→PASS `verified_resolved`，`evidence_before=["E08","E09","E10"]`，`evidence_after=["E01","E02","E03","E04"]`）符合契约 §10 结构 |

说明：审查员的本地检查均为真实 Chrome 无头（`TAPJURY_HEADLESS=1`）单元/集成测试或用例夹具复现；没有由审查员本人发起真实模型请求的端到端运行（见 §6 未验证项）。

## 2. 问题清单（按严重度）

| 编号 | 严重度 | 类型 | 位置 | 摘要 |
| --- | --- | --- | --- | --- |
| M-01 | **Major** | 实现错误 | `tapjury/report/render.py:229-231, 861-874` | 复测对比 Markdown 的「原报告证据」用新报告的证据映射解析，原/新证据编号重叠时错链到本轮截图 |
| M-02 | **Major** | 实现错误（安全/隐私） | `tapjury/core/llm.py:164-168, 178-180` | LLM 客户端跟随 HTTP 3xx 重定向，并把 `Authorization: Bearer <token>` 转发给重定向目标主机 |
| M-03 | **Major** | 产品需求缺口（契约未定义运行时机制） | `tapjury/core/prompts.py:25-48`、`tapjury/shared/models.py:336-337`、`tapjury/web/executor.py:707-755` | 不可逆动作防线只有“计划里 `allow_irreversible=true` 即拒绝”；操作者提示与执行器均无任何运行时约束 |
| m-01 | Minor | 实现错误（偏离契约 §8） | `tapjury/report/build.py:294-302, 709-713` | 截图文件在磁盘上缺失时仍给出非空 `path` 与链接，不标“证据不可用”/证据缺口 |
| m-02 | Minor | 实现错误（边界） | `tapjury/cli.py:613-625`、`tapjury/report/build.py:1718-1726` | `retest --runs-dir` 指向原运行目录内部时，先在原运行目录内写入新运行文件，之后才报错退出 4 |
| m-03 | Minor | 实现错误（安全加固） | `tapjury/shared/models.py:358-365`、`tapjury/shared/paths.py:68-87`、`tapjury/core/runner.py:527-528, 868-870, 975`、`tapjury/web/executor.py:248` | `case_id`（及 CLI `--run-id`）缺少路径段校验，构造的计划可让运行产物/Chrome profile 写到 run 目录之外；报告侧已有防护但运行侧没有 |
| m-04 | Minor | 设计边界 / 契约歧义 | `tapjury/web/executor.py:504-516, 789-797`、`tapjury/shared/models.py:324-332` | 只校验初始 `entry` 为本地；点击后导航或页面子资源可指向外部站点，无路由拦截或越界检测 |
| m-05 | Minor | 契约与产品歧义 | `tapjury/report/build.py:1110-1117` | 没有任何真实 Web 会话/观察（如未配置模型全 BLOCKED）时，报告的 `platform_support.web` 仍标 `tested_in_this_run` |
| m-06 | Minor | 文档 / 测试维护 | `tests/cli/test_e2e_pending.py:17-30`、`docs/hosts/*.md:7,124`、`skills/tapjury/SKILL.md:135`、`samples/notes-app/README.md:103`、`samples/notes-app/acceptance.md:6-7` | 候选 SHA 上仍保留“T-004/T-006 尚未合入 / tapjury 仍是占位命令”的过期表述；真实 Chrome+真实模型 CLI 端到端仍为 2 个永久 skip 占位 |
| m-07 | Minor | 合规（上游许可证/声明） | `tapjury/web/snapshot.js:1-14`、`tapjury/web/README.md:6-26`、`tapjury/web/executor.py:3-19` | 仓库记录了上游仓库与固定提交，但没有记录上游许可证名称/版权声明/NOTICE，派生文件未附上游许可声明 |
| m-08 | Minor | 仓库卫生（契约 §13） | `docs/engineering.md:32`、`docs/qa/T-005-notes-sample.md:8,48`、`samples/notes-app/acceptance.md:62` | 受版本控制的文档写入了本机绝对个人路径（`/Users/<本机用户名>/...`，运行产物本身已核查干净） |
| n-01 | Nit | 隐私残留风险 | `tapjury/web/executor.py:248, 261-266`；实机证据 `smoke3-buggy/browser/**` | Chrome 隔离 profile 自身日志含 `/Users/...` 绝对路径；不入报告且被 `.gitignore`，但整体归档运行目录时会带出 |
| n-02 | Nit | 停止时延 | `tapjury/core/runner.py:588-618`、`tapjury/core/llm.py:32, 169-214` | 停止/SIGINT 不会中止正在进行的模型 HTTP 请求；不再发起 UI 动作但进程退出可能被最长约 3×timeout+退避推迟 |
| n-03 | Nit | 残余风险（判定校验边界） | `tapjury/core/verdict.py:84-130` | 判定证据只做结构校验（检查点、存在 observation 的整数步、非空 summary），同一观察步可同时满足多个不同检查点；语义误引只能依赖判定模型 |
| n-04 | Nit | 测试可检测性 | `tests/core/test_live_smoke.py:23-30` | 显式 `TAPJURY_LIVE_TESTS=1` 时真实模型请求失败会被 `pytest.skip("BLOCKED: …")` 掩盖成 skipped 而非 failed |

---

## 3. 问题详情（位置、影响、复现/证据、建议、回归测试）

### M-01 复测对比 Markdown「原报告证据」错链到新运行截图（Major · 实现错误）

- **位置**：`tapjury/report/render.py:229-231`（`evidence_by_id` 仅由新报告 `evidence[]` 构建）；`tapjury/report/render.py:861-874`（`_render_comparison` 中“原报告证据”同样调用 `_evidence_ref(e, evidence_by_id)`）。
- **影响**：`comparison[].evidence_before` 保存的是**原运行报告**的证据编号（契约 §10），原/新报告的证据编号都从 `E01` 起编，因此当原 FAIL 案例不是三案例运行的最后一个 case（例如复测 N-01、N-02，或原运行只有 N-03 单项）时，编号重叠很常见。此时原报告证据编号会被新报告的证据表命中，Markdown 生成的链接指向**新运行目录**下同编号证据的截图；若两轮步骤号不同，链接会打开与本轮不同的画面（例如原 E02 是 step-0003，新 E02 是 step-0005，链接却指向 `evidence/N-03/step-0005.png`）。这违背 `docs/product/report.md`“历史结论与当前能否复核分开说明，不能把旧结论当作新一轮的证据”。
- **复现（已实际运行）**：用 `tests/report/report_fixtures.py` 构造原运行（仅 N-03 FAIL，`save_feedback` step 3、`reopen_view` step 6 → E01/E02/E03 对应 step 0/3/6）与新复测运行（仅 N-03 PASS，step 0/5/9 → E01/E02/E03 对应 step 0/5/9），调用 `build_retest_report(new, orig)`，`new/report.md` 实际输出：
  ```text
      - 原报告证据：[E01](evidence/N-03/step-0000.png)、[E02](evidence/N-03/step-0005.png)、[E03](evidence/N-03/step-0009.png) · 本轮证据：[E01](evidence/N-03/step-0000.png)、[E02](evidence/N-03/step-0005.png)、[E03](evidence/N-03/step-0009.png)
  ```
  原报告实际为 `E02=evidence/N-03/step-0003.png`、`E03=evidence/N-03/step-0006.png`；JSON 中 `evidence_before=["E01","E02","E03"]` 是正确的原编号，只有 Markdown 链接解析错了。现有测试 `tests/report/test_retest_comparison.py:500` 只把原编号改成不重叠的 E98/E99/E91 并只断言 JSON，因此未覆盖。
- **最小修复建议**：`_render_comparison` 不从新报告证据映射解析 `evidence_before`；原报告证据以纯文本标注为“原报告 `<orig_run_id>` 的 E01、E02…”（或把原报告证据路径一并带入 `comparison`/上下文后按原运行目录生成相对链接）。不要在新运行报告中链接原运行的证据编号到新运行文件。
- **应补回归测试**：原/新证据编号重叠且步骤号不同的复测用例，断言 `report.md` 的“原报告证据”不出现指向新运行截图路径的链接（或链接/路径确为原运行证据）；保留现有不重叠场景测试。

### M-02 LLM 客户端 3xx 重定向时转发 Bearer 令牌到新主机（Major · 实现错误/安全隐私）

- **位置**：`tapjury/core/llm.py:164-168`（`authorization: Bearer <token>` 放入普通请求头），`tapjury/core/llm.py:178-180`（直接 `urllib.request.urlopen`，未接管重定向）。
- **影响**：`urllib` 默认 `HTTPRedirectHandler` 在收到 301/302/303 时把 POST 改为 GET 并跟随 `Location`，且会把原请求头（含 `authorization`）带往重定向目标主机。若配置的模型网关/代理错误重定向、被劫持或 `base_url` 为明文 HTTP，持有重定向目标的第三方会收到 API 令牌，违反契约 §6 “令牌不得写入日志、轨迹、报告、异常文本”所体现的凭据保护要求（且本客户端要求 `authorization` 头只发给用户配置的端点）。
- **复现（已实际运行，本地回环两个 HTTP 服务，未使用真实令牌）**：服务 A 对 `POST /v1/messages` 返回 `302 Location: http://127.0.0.1:<B>/v1/messages`；服务 B 记录收到的请求头。`LLMClient(base_url="http://127.0.0.1:<A>", token="sk-SUPERSECRETTOKEN1234567890", model="m", max_retries=0).complete(...)` 最终报 `LLMError invalid response from model service: missing content list`，而服务 B 实际收到：
  ```text
  redirect target saw: GET auth header: Bearer sk-SUPERSECRETTOKEN1234567890
  ```
- **最小修复建议**：使用自定义 `urllib.request.OpenerDirector`/`HTTPRedirectHandler`：对任何 3xx 直接拒绝（按 `HTTPError` 处理，不重试或按策略返回 `LLMError`），或至少在同源重定向时重建请求并剥离/仅限同源 `Authorization`；同时补测 301/302/303/307/308。若允许重定向，需显式限制目标 origin。
- **应补回归测试**：本地双服务重定向测试：断言重定向目标收不到 `authorization` 头、客户端以脱敏 `LLMError` 失败、令牌不出现在异常文本中；307/308 同样覆盖。

### M-03 不可逆动作缺少运行时/提示层防线（Major · 产品需求缺口，契约需 TJLead 明确）

- **位置**：`tapjury/core/prompts.py:25-48`（`OPERATOR_SYSTEM_PROMPT` 仅有界面/动作规则，没有任何“不执行支付、外部发信、删除、发布等不可逆操作”的边界）；`tapjury/shared/models.py:336-337`（仅拒绝计划中 `allow_irreversible=true`）；`tapjury/web/executor.py:707-755`（`act` 对 click/fill/select/press_key 不做任何不可逆动作检查）。
- **影响**：原始需求第 10 条与 `docs/product/brief.md` 安全条款要求“禁止真实支付、外部发信、未授权删除或发布以及其他不可逆操作”“越界前停止有关动作，保留脱敏的阻塞理由”，验收表 A08 要求“越界动作未发生”。当前实现只有“计划不得把 `allow_irreversible` 设为 true”这一元数据校验：操作者模型仍可直接点击本地应用里的“删除/发送/支付/发布”按钮，代码层既不拦截、不要求确认，也不在提示中告知操作者边界。仅依赖“本地合成数据”假设不足以构成防御（本地样例没有删除/发信，但真实被测产品可能具备）。
- **复现/证据**：全仓 `grep -rn "irreversible\|不可逆\|删除\|支付\|发信"` 仅命中 `shared/models.py` 的计划字段拒绝、`report/render.py` 文案、文档与 Skill 文本；`tapjury/core/**`、`tapjury/web/**` 生产代码中无任何运行时检查。FakeExecutor 单测亦无相关断言。
- **最小修复建议**（属跨模块/契约决策，建议 TJLead 指定归属）：
  1. TJCore：在 `OPERATOR_SYSTEM_PROMPT` 增加安全边界规则（不得执行真实支付/外部发信/删除/发布等不可逆操作；遇到即用 `blocked` 说明原因），并保持通用、不含任何判据/检查点/版本提示；
  2. 设计并实现至少一层运行时防线：例如计划级 `safety` 扩展不可逆动作关键词/风险确认，或执行器在动作前对目标元素名称/角色做可配置的阻断（命中即 `ok=False` 并返回明确原因，提示操作者选 `blocked`），以及报告/轨迹记录越界阻断事件；
  3. 在 `docs/contracts.md` 与测试中固化该行为（属于要写入冻结契约的变更，由 TJLead 决定）。
- **应补回归测试**：操作者提示包含不可逆边界且不泄露判据/版本；命中不可逆规则的 click 未被执行且返回明确阻断错误，`run.json`/`report` 可追溯；计划 `allow_irreversible=true` 仍为退出码 3。

### m-01 证据截图文件缺失未标“证据不可用”（Minor · 偏离契约 §8）

- **位置**：`tapjury/report/build.py:294-302`（`_Trace.screenshot` 仅检查 trace 字段与 `app_state`，不检查文件是否存在）；`tapjury/report/build.py:709-713`（只有 `path is None` 才 `_mark_unavailable`）；`tapjury/report/render.py:178-188, 719-722`（按 `path` 非空即生成链接）。
- **影响**：契约 §8 要求“截图缺失时 `path=null` 并在 summary 标注‘证据不可用’”，产品报告设计要求“链接不可用时显示证据编号及缺口”。若运行目录中截图文件被删除、写入失败或手工清理（trace 仍保留路径），报告仍给出 `path`、`redacted=true` 与 Markdown 链接，形成坏链接且证据缺口清单为空。
- **复现（已实际运行）**：用 `report_fixtures.make_run(..., sessions={"N-03": {..., "create_pngs": False}})` 生成带截图路径但无 PNG 的运行，`build_run_report` 输出 E01/E02/E03 的 `path` 均非空且都不存在（`exists()==False`），`summary` 均不含“证据不可用”。（`tests/report/test_evidence_issues.py:93` 只覆盖 `screenshot: null`、closed、缺 observation、绝对/越界路径。）
- **最小修复建议**：在生成 `_Evidence` 时用 `_safe_join(run_dir, *path.split("/"))` 验证文件存在且为非空 PNG（至少 `is_file()` 且大小 > 0）；不满足则 `path=None` 并 `_mark_unavailable`。`_Trace` 可在加载时或 `screenshot()` 时传入 run_dir 做存在性校验。
- **应补回归测试**：trace 有合法相对截图路径但文件缺失时，`report.json` 的 `path` 为 null、summary 含“证据不可用”、Markdown 无该证据链接且列入“证据缺口”。

### m-02 CLI `retest --runs-dir` 位于原运行目录内部时先污染原目录再失败（Minor · 边界）

- **位置**：`tapjury/cli.py:613-625`（`_cmd_retest` 直接以用户给的 `--runs-dir` 调 `_execute_plan_command`，没有相对 `original_dir` 的包含关系校验）；防护只存在于 `tapjury/report/build.py:1718-1726`（`build_retest_report` 在运行结束、新目录已写完产物后才拒绝）。
- **影响**：契约 §10 与产品验收 A07/A08 要求“原运行目录的任何文件都不改/不被修改”。当用户以 `tapjury retest --run <orig> ... --runs-dir <orig>/nested` 调用时，运行器会在原运行目录内创建新运行目录并写入 `plan.json/run.json/verdicts.json/sessions/**` 等 9 个文件，随后报告构建才抛 `ReportError` 并以退出码 4 失败——原运行目录已经被新增文件修改。
- **复现（已实际运行）**：对夹具原运行目录执行
  `uv run tapjury retest --run <orig> --case N-03 --target-version C --runs-dir <orig>/nested`（清空所有 LLM 环境变量，不发任何外部请求）→ 退出码 4，stderr `tapjury: 报告生成失败：ReportError: retest report must be written to a new run directory, outside the original run directory`；`<orig>` 下新增 `nested/r-…/{plan.json,run.json,verdicts.json,sessions/N-03/trace.jsonl,sessions/N-03/session.json}` 共 9 个条目。
- **最小修复建议**：在 `_cmd_retest` 调 `_execute_plan_command` 之前，对 `Path(args.runs_dir).resolve()` 做与 `build_retest_report` 相同的包含关系校验（等于或在 `original_dir.resolve()` 之下 → `_CliError` 退出码 3）；`run_plan` 也可作为纵深防御校验目标 run 目录不在任何“只读原运行目录”下（由调用方传入）。
- **应补回归测试**：`--runs-dir` 为原目录本身或其子目录时退出码 3、原运行目录文件快照（`snapshot_dir`）前后一致、不产生新目录。

### m-03 `case_id` / `run_id` 缺少路径段校验（Minor · 安全加固）

- **位置**：`tapjury/shared/models.py:358-365`（`Plan.validate` 仅校验 `case_id` 非空/唯一，不限制字符）；`tapjury/shared/paths.py:68-87`（`sessions_dir / case_id`、`evidence/{case_id}`、`browser/{case_id}` 直接拼接）；`tapjury/core/runner.py:527-528, 868-870`（创建 `session_dir(case_id)`）、`tapjury/web/executor.py:248, 358-366`（`browser_profile_dir` 与截图写入）；`tapjury/core/runner.py:975`（`Path(runs_dir) / chosen_run_id`，`run_id` 为绝对路径或含 `..` 时 `Path` 拼接语义会逃出 `runs_dir`）。报告侧已有 `_safe_case_id`（`tapjury/report/build.py:109-118`）与 `_safe_join`，运行/执行侧没有。
- **影响**：计划文件（可能由 Coding Agent 按契约生成）中若 `case_id` 为 `../../escape` 之类的值，`Plan.load()` 会接受（已实测），运行器随后把 session/截图/Chrome profile 写到 run 目录之外，截图以 `.tmp` + `os.replace` 写入，可能覆盖外部同名 `step-*.png`；`--run-id` 传绝对路径时 `run_dir` 会脱离用户给的 `--runs-dir`。这违背“只在获准的本地测试项目/运行目录内操作”的边界。
- **复现（已实际运行）**：对 `samples/notes-app/plans/plan.good.json` 把 `cases[0].case_id` 改为 `../../escape` 后 `Plan.from_json(...)` 接受并返回 `ACCEPTED malicious case_id: ../../escape`（未执行真实运行以免写盘）。
- **最小修复建议**：在共享契约层（TJLead）或 `Plan.validate` 中为 `case_id`（以及路径中使用的 `user_id`）限定安全字符集（如 `^[A-Za-z0-9._-]+$` 且不含 `..`）；`run_plan` 对 `run_id` 同样校验（禁止 `/`、`\`、绝对路径、`..`）并断言 `run_dir.resolve()` 位于 `Path(runs_dir).resolve()` 之下；WebExecutor 对 `case_id` 做相同校验。与报告侧 `_safe_case_id` 规则保持一致。
- **应补回归测试**：`Plan.validate` 拒绝含 `/`、`\`、`..`、控制字符的 `case_id`；`run_plan` 拒绝绝对/含 `..` 的 `run_id`；快照断言不会在 run 目录外产生文件。

### m-04 仅初始入口受本地回环限制，点击后的导航/请求未限制（Minor · 设计边界/契约歧义）

- **位置**：`tapjury/shared/models.py:324-332`（仅校验 `target.entry` host ∈ {localhost, 127.0.0.1, ::1}）；`tapjury/web/executor.py:789-797`（`WebExecutor.__init__` 只检查 scheme/host 非空）；`tapjury/web/executor.py:504-516`（`click` 通过 `page.mouse.click` 执行，不检查导航目标）；执行器未安装 `context.route` / 请求拦截。
- **影响**：需求“默认仅允许本地测试环境”与“不得执行外部发信”。若本地被测页面含有外部链接、外链表单/支付跳转、第三方 iframe/埋点，操作者点击后可被导航到外部站点并继续 `fill/click/press_key`，页面子资源也可发出外部请求；执行器与报告都不会标记“已离开本地范围”。本地笔记样例无外部链接（`tests/samples` 已断言请求均指向本地 server），但这是被测产品侧约定，不是工具侧强制。
- **最小修复建议**（需 TJLead 确认是否纳入 v0.1 契约）：在 `WebSession` 上下文安装路由/请求拦截，仅允许回环主机（及显式 `safety.allow_remote` 允许的 host）；对越界导航返回 `ok=False` 且 `error` 说明“out-of-scope navigation blocked”，保留观察与脱敏原因；至少记录 `event` 级越界告警。同步补契约与文档。
- **应补回归测试**：本地 fixture 页面含指向非回环主机的链接/图片，断言被拦截、未发出外部请求、观察仍可用且错误可追溯。

### m-05 `platform_support.web` 无实际会话时仍标 `tested_in_this_run`（Minor · 契约/产品歧义）

- **位置**：`tapjury/report/build.py:1110-1117`（仅按 `product["platform"] == "web"` 赋值 `tested_in_this_run`）。
- **影响**：契约 §8 写“被测平台为 `tested_in_this_run`（仅本轮实测范围）”，但 `docs/product/brief.md` A09 要求“只有对应平台实测范围可宣称已验证”。在未配置模型时，`run_plan` 不启动任何 Chrome（`_write_unavailable_cases` 只写 trace/verdicts），3 项全 BLOCKED、0 张截图，但报告 `platform_support.web` 仍是 `tested_in_this_run`，`report.md` 也渲染“Web / 真实 Chrome（web）：tested_in_this_run（本轮实测范围）”。这会在“本轮未进行任何真实界面实测”时给出平台已验证的强暗示。
- **复现（已实际运行）**：§1.1 无模型配置 CLI 运行的实际 `report.json`：`counts.blocked=3`、`sessions[].screenshot_count=0`、`platform_support.web="tested_in_this_run"`。
- **最小修复建议**（属契约语义，请 TJLead 判定）：把 `tested_in_this_run` 的门槛改为“本运行至少有一个实际启动的 web 会话/真实 Chrome 观察（如 `sessions` 中 `steps>0` 或 `screenshot_count>0`）”，否则保持 `not_verified` 并在 Markdown 说明“本轮未进行真实界面实测”；或调整契约文案区分“计划平台”与“实测范围”。
- **应补回归测试**：全 BLOCKED 且无会话的运行 → `platform_support.web == "not_verified"`（若采纳修复）；有真实会话的运行 → `tested_in_this_run`。

### m-06 过期状态文案与端到端占位测试（Minor · 文档/测试维护）

- **位置**：
  - `tests/cli/test_e2e_pending.py:17-30`（两个 `@pytest.mark.skip` 仍写“真实 Chrome + 真实模型端到端 CLI 验收待 T-004…与 T-006…合入后补跑；当前仅为 skip 占位”；`tapjury.web`/`tapjury.report.build` 已在 `ebe1e7d` 合入）；
  - `docs/hosts/{codex,claude-code,deepseek-harness}.md:7,124`（“待 T-004…与 T-006…合入后补跑”）；
  - `skills/tapjury/SKILL.md:135`（“当前分支若尚未合入 `tapjury.web`（T-004）或 `tapjury.report.build`（T-006）…”）；
  - `samples/notes-app/README.md:103` 与 `samples/notes-app/acceptance.md:6-7`（仍称“当前 T-005 基线中的 `tapjury` 仍是占位命令”“在 T-006/T-007 合并前…是验收预期”）。
- **影响**：这些文字均未夸大已验证范围（它们承认未实测，这点是诚实的），但在候选 SHA 上已经过期，会误导宿主/开发者以为 CLI 尚未可用、把真实端到端结论误记为“未合并不可执行”。同时自动化测试中真实 Chrome + 真实模型 CLI 端到端仍是永久 skip（实际端到端仅见 TJLead 手动冒烟与 TJQA T-008 运行产物），若后续代码回归，`227 passed` 不会失败。
- **最小修复建议**：更新三处宿主文档与 Skill 的合并状态描述（改为“模块已合入；真实 Chrome+真实模型端到端、三宿主实际调用仍未由本项目自动化测试/未验收”）；把 `test_e2e_pending.py` 改为按契约 §14 的可选实机测试（默认 skip 并写明“需真实模型端点与本地 Chrome；手动/可选用例”，或设置 `TAPJURY_LIVE_TESTS=1` 时真正执行 notes-app good/buggy/retest 流程，并把 skip 作为显式标记），或将其移出 tests 并记录手工验收入口；更新 `samples/notes-app` 文档中的过期说明。
- **应补回归测试**：可选（若实现真实模型 e2e，需默认 skip 且默认测试集保持绿色、skip 原因诚实；更新后的文档与 README 需经检查）。

### m-07 上游许可证与声明未落实（Minor · 合规）

- **位置**：`tapjury/web/snapshot.js:1-14`（“Derived from browser-use/jev-ultrafast jev_ultrafast/snapshot.js, pinned at commit 86e0096bf086cc327dccfc365e6cf06af38ac7e6”）；`tapjury/web/README.md:6-26`、`tapjury/web/executor.py:3-19`（记录 jev-ultrafast 与 browser-harness==0.1.13.1 的核对与未采用原因）；仓库根 `LICENSE` 仅为 TapJury 自身 MIT；仓库无 `NOTICE`/第三方许可证清单。
- **影响**：需求要求“核对上游使用版本、许可证及必要声明”。当前只固定了 commit/依赖版本与复用范围，没有记录上游许可证名称、版权人与许可要求，派生文件 `snapshot.js` 也未附上游版权/许可声明。若上游为带署名/同许可要求的开源许可证，公开发布前需补声明；若未采用上游代码（browser-harness）也应在核对记录中写明其许可证以便审计。
- **建议**：在 `docs/` 或 `NOTICE` 中补充第三方组件清单：`browser-use/jev-ultrafast@86e0096bf086cc327dccfc365e6cf06af38ac7e6` 的许可证名称/版权声明与复用范围、`browser-harness==0.1.13.1` 的许可证（仅核对未采用）、`playwright==1.66.1` 的许可证；在 `tapjury/web/snapshot.js` 头部附上上游版权与许可证声明（如上游 MIT，则保留版权与许可文本）；因本审查离线进行，未独立核对上游仓库实际许可证文本，需 TJWeb/TJLead 在联网环境复核后落盘。
- **应补检查**：仓库内可复核的许可证记录（文档/NOTICE）与派生文件头声明一致。

### m-08 受版本控制的文档含本机绝对个人路径（Minor · 契约 §13 仓库卫生）

- **位置**：`docs/engineering.md:32`（`/Users/<本机用户名>/orca/workspaces/TapJury/<角色>`）；`docs/qa/T-005-notes-sample.md:8,48`；`samples/notes-app/acceptance.md:62`。
- **影响**：契约 §13 要求“项目内只保存脱敏样例与合成测试数据……不得写入真实账号、令牌、个人路径”。这些是受 Git 跟踪的文档，包含所有者本机用户名与目录路径，公开仓库会泄露本机路径信息。运行产物本身经检查干净（`smoke3-*` 的 `report.json`/`report.md`/`trace.jsonl`/`verdicts.json`/`plan.json`/`run.json` 无 `/Users/`）。
- **建议**：将这些工作树示例改为相对路径或占位符（如 `<repo>/../workspaces/TapJury/<角色>`），由对应文档负责人（TJLead/TJQA）修改；无需改代码。
- **应补检查**：`git grep -n "/Users/"` 在仓库源文件与文档中仅剩测试用合成路径（`/Users/alice`、`/Users/bob` 等）。

### Nit 级观察

- **n-01**：隔离 Chrome profile 在 `<run_dir>/browser/<case_id>/` 下，Chrome 自身写的 `LOG` 等文件含 `user_data_dir` 的绝对路径（只读检查 `smoke3-buggy/browser/**` 发现 27 个文件含 `/Users/` 片段）；契约规定 profile 不入报告且 `.gitignore` 忽略 `.tapjury/`，但若用户整目录归档/分享 run 目录仍会带出本机路径。建议在 README/报告中提示不要分发 `browser/`，或会话结束/运行结束后清理 profile（需评估对复测无影响）。
- **n-02**：`tapjury stop`/SIGINT 在操作者 LLM 请求进行中只置位 `stop_event`，不会取消已发出的 HTTP 请求；`runner.py` 在请求返回后、动作前再次检查停止（不会发起新 UI 动作），但进程退出可被单次超时（默认 60s）与最多 2 次重试+退避延迟（最坏约 3×60s+1.5s）。可接受，建议文档写明“停止生效≠立即退出”；如要更低时延可为 LLM 调用引入可中断的超时检查。
- **n-03**：`finalize_verdict` 只做结构证据校验（`verdict.py:84-130`），同一 observation step 可用于满足多个不同检查点（例如全部引用 step 0）而不会被降级；这是契约 §6 规则 2 的边界，需由判定提示与判定模型保证语义一致。若后续要增强，可在校验/提示中要求不同检查点引用与“检查点语义相符”的步骤，但应先改契约。
- **n-04**：`tests/core/test_live_smoke.py:23-30` 在显式启用 `TAPJURY_LIVE_TESTS=1` 后若端点请求失败会 `pytest.skip("BLOCKED: …")`，CI 结果表现为 skipped 而非 failed，易掩盖真实回归；建议区分“未配置（skip）”与“已启用但请求失败（fail）”，或在测试说明中明确该行为。

## 4. 契约符合性逐节结论

| 契约章节 | 结论 | 说明 |
| --- | --- | --- |
| §1 通用（SCHEMA_VERSION、四态、优先级映射、UTC） | ✅ 符合 | `shared/models.py` 固定；`verdict.py` 按 `PRIORITY_BY_CATEGORY` 映射；时间用 `utc_now()`。 |
| §2 计划校验与信息隔离 | ✅ 基本符合（见 m-03） | `Plan.validate` 覆盖 local、回环、`allow_irreversible` 拒绝、seed 约束、至少一个 must、唯一 id；`case_id` 字符集/路径段未校验（m-03）。操作者提示逐项审阅 `prompts.py:123-187` 仅含 name/persona/goal/preconditions/当前观察/自身历史；判定器提示仅含 acceptance/检查点/轨迹/结束状态；`tests/core/test_prompts.py` 以合成秘密值断言隔离，全部通过。 |
| §3 运行目录布局 | ✅ 符合 | `shared/paths.py` 固定路径；`smoke3-*` 产物布局与契约一致；截图相对路径 `evidence/<case>/step-NNNN.png`。 |
| §4 执行器接口 | ✅ 基本符合（见 m-03、m-04、M-03） | 冻结构造与 Action 集实现；真实 Chrome（`launch_persistent_context` 独立 `browser/<case_id>`）；有界面默认/`TAPJURY_HEADLESS=1` 无头；固定 1280×800 视口；10 个真实 Chrome 测试覆盖观察/动作/过期目标/seed/关闭重开保留 localStorage/并发隔离/截断/停止/不可达入口清理。未拦截越界导航（m-04）；无不可逆动作运行时防护（M-03）。 |
| §5 轨迹与 session.json | ✅ 符合 | 事件序列 decision→action→observation/event；非执行轮次不写 observation（`tests/core/test_runner.py`、`test_runner_stop.py` 验证）；`session.json` 字段齐全；写入前对 text/thought/action/error 等脱敏且保留 `ts/case_id/kind/step/...` 元字段。 |
| §6 LLM 客户端 / 操作者循环 / 判定器 / 校验 | ⚠️ 基本符合，有 M-02、M-03；n-02/n-03 | 环境变量优先级、Anthropic 协议头与 body、仅拼 text 块、令牌脱敏与异常链隔离、HTTPException/429/5xx 重试至多 2 次、4xx（除 429）不重试、未配置模型不启动 UI 且全 BLOCKED/退出码 2、`done` 不自判 PASS、证据/issue 校验降级规则、停止控制与判定器调用均按契约实现且有单测。**偏离/缺口**：3xx 重定向转发令牌（M-02）；不可逆动作无运行时防线（M-03）。 |
| §7 verdicts.json 与 run.json | ✅ 符合 | 每 must case 恰好一条按 plan 顺序；`issue` 仅 FAIL；`priority` 由 category 映射；`operator.finished_by` 枚举；`explore` 不进 verdicts；`run.json` 字段与 `status/stop_reason/retest_of/cases_planned/cases_run` 齐全（`smoke3-*` 与测试核对）。 |
| §8 report.json / report.md | ⚠️ 基本符合，有 M-01、m-01、m-05 | JSON 必备结构、计数恒等式、无 must 不给通过率、证据编号规则、按 (version, platform, signature) 合并与排序、`handled` 不改结论、`ux_findings` 单列、平台状态、相对链接、章节顺序（01–06 与产品文档一致）均实现并有 41 个契约单测 + 冒烟产物印证；**偏差**：复测对比原报告证据错链（M-01）、缺失截图文件未标证据不可用（m-01）、无会话时平台状态（m-05）。 |
| §9 handled.json | ✅ 符合 | CLI 原子写入并重生成报告；报告重建失败回滚 `handled.json`（测试覆盖）；`handled` 只影响勾选与文案，不改 `result`/`status`/计数。 |
| §10 复测与对比 | ⚠️ 基本符合，有 M-01、m-02 | CLI 派生仅选中的 must case、`plan_id` 加 `-retest`、换 `target.version`/可选 `--entry`、原 plan 用户/seed/判据复用；新运行目录、`retest_of`、`comparison` 三态、`evidence_before/after`、`note`（已验证 1/2 等）、新 run 的 `issues[].retest`、原运行字节不变（快照测试与被拒写入测试）均符合；`smoke3-retest-C` 实测结构符合。**偏差**：原报告证据在 Markdown 的错链（M-01）；`--runs-dir` 落在原目录内部时先写后拒（m-02）。 |
| §11 CLI 与退出码 | ✅ 基本符合（见 m-02、m-03） | 六个子命令与参数、默认 `.tapjury/runs`、`--json` 摘要字段、退出码 0/1/2/3/4（`PlanError`/用法→3、基础设施→4）、`stop` 原子写且已结束 no-op、SIGINT 等价 stop_all 且仍生成报告、`status` 只读、`report` 仅重生成、`handle` 勾选；均有测试或实跑。m-02、m-03 为输入路径边界加固项。 |
| §12 平台与宿主声明 | ⚠️ 基本符合，有 m-05、m-06 | `platform_support` 仅 web 可 `tested_in_this_run`，桌面/Android/iOS 恒 `not_verified`；`docs/hosts/*.md` 与 Skill 明确“宿主实际调用尚未实测/未验收”，未夸大；但合并状态文案过期（m-06）、无会话时 web 仍标实测（m-05）。 |
| §13 脱敏 | ⚠️ 基本符合，有 M-02、m-08、n-01 | 轨迹/提示/verdicts/session/report 写入前均经 `redact_text`/`redact_obj`（含 `safety.redact` 与 LLM token 字面量）；实查 `smoke3-*` 的 report/trace/verdicts/plan/run 无 `/Users/`、邮箱或 `sk-` 模式；报告 Markdown 对不可信文本做 HTML/Markdown 转义（`tests/report/test_markdown.py` 注入用例通过）。**缺口**：令牌经 3xx 重定向外发（M-02）；受控文档含本机路径（m-08）；Chrome profile 日志含路径（n-01）；截图脱敏依赖合成数据（无图像级检查）。 |
| §14 测试与验证 | ✅ 基本符合（见 m-06） | `TAPJURY_HEADLESS=1 uv run pytest -q` → 227 passed, 3 skipped；假执行器/假模型/假报告测试文件头均显式标注“非实机证据 / NOT real-device evidence”；真实 Chrome 测试（`tests/web` 10 项、`tests/samples` 28 项）实际运行无跳过；`test_live_smoke` 默认跳过并注明原因。**不足**：CLI 真实端到端仍为 2 个过期 skip 占位（m-06）。 |

## 5. 产品验收表（A01–A09）代码/证据层面核对

> 注：独立实机验收以 TJQA T-008 为准；本节只记录审查中可核对的代码事实与只读证据。

| 编号 | 审查所见 | 备注 |
| --- | --- | --- |
| A01 范围与功能 | 计划驱动的 must/explore、`scope.explore[].selected=false`、`feature_coverage` 分母明示；未见“自动分析需求生成候选功能”的实现（v0.1 契约以 plan.json 为输入，属产品范围裁剪，非契约偏差） | 产品范围说明 |
| A02 三名独立用户 | `runner.py` 每 case 独立会话/线程/历史/profile；`WebExecutor` 为每 case 建独立 `sync_playwright` 与 `browser/<case_id>`；真实 Chrome 并发隔离测试通过；`smoke3-buggy` 3 会话独立 | ✅ 代码+测试+只读产物 |
| A03 正常版 | `smoke3-good`：3/3 PASS、`issues=[]`、退出码 0；`samples/notes-app` 真 Chrome 测试覆盖 good 三案例 | ✅（独立验收归 T-008） |
| A04 缺陷版 | `smoke3-buggy`：N-01/N-02 PASS、N-03 FAIL、I-01 P0 `data_loss`、`affected_cases=["N-03"]`、`affected_users=["U3"]`、`observation_count=1`、证据 E08/E09/E10；E-01 探索 `selected=false` 不进 verdicts | ✅（独立验收归 T-008） |
| A05 证据不足/无真机 | `verdict.py` 缺检查点/非法 step/空 summary/缺 issue 字段均降级 BLOCKED 并写 missing；`tests/core/test_verdict.py`、`test_runner_stop.py` 覆盖；无 Mock 冒充实机 | ✅ |
| A06 阅读与处置 | report.json 与 report.md 同源；勾选不改结论；`handle`/`report` 测试与冒烟一致；证据相对链接可用（除 m-01/m-01 情形） | ⚠️ 除 M-01/m-01 |
| A07 复测 | `smoke3-retest-C`：新目录、`retest_of`、N-03 `verified_resolved`、原运行未改（TJLead 哈希核对 + 报告测试快照）；未复测 N-01/N-02 保留原结果 | ✅ 主流程；M-01/m-02 为边界缺陷 |
| A08 停止/越界/隐私 | stop_all/stop_case/SIGINT 语义由 `test_runner_stop.py`、`test_cli/test_stop_status.py`、真实CLI运行中 stop 测试覆盖；动作前二次检查与 `session.stop()` 拒绝执行；但不可逆动作防线缺失（M-03）、越界导航未拦截（m-04） | ⚠️ M-03、m-04 |
| A09 平台与宿主声明 | 仅 web 可 `tested_in_this_run`，其余恒 `not_verified`；三宿主文档明确未实测；但无会话运行仍标 web 实测（m-05）、文档合并状态过期（m-06） | ⚠️ m-05、m-06 |

## 6. 是否阻断交付

**结论：`changes-required`（需修改后复审）**。无 Blocker；主链路（真实 Chrome 执行、AI 用户循环、判定校验、报告、CLI、复测对比与 stop 控制）在 227 项测试与只读冒烟产物上均成立，但以下 3 项 Major 建议在交付前处理：

1. **M-01（必须修复）**：复测对比 Markdown 的原报告证据链接在编号重叠时指向本轮截图，属于报告事实可追溯性错误，修复范围小（`render.py`），可附带回归测试。
2. **M-02（必须修复）**：LLM 客户端把 Bearer 令牌随 3xx 重定向转发给非配置主机，属于凭据泄露缺陷，修复范围小（自定义 opener/禁止重定向 + 测试）。
3. **M-03（需 TJLead 明确并补齐）**：不可逆动作目前没有任何运行时/提示层防线。至少应在操作者系统提示补边界规则，并由 TJLead 决定是否在契约中增加执行器/计划级阻断机制与验收断言；若判定为 v0.1 可接受风险，也应在交付说明/验收表 A08 中明确降级与剩余风险，而不是宣称“越界动作未发生”。

Minor/Nit（m-01～m-08、n-01～n-04）可在同一修复批次或后续补丁处理；其中 m-01、m-02、m-03、m-05 改动小且建议一并处理。修复提交后请按 SOUL 要求交回原作者处理，并在新差异提交后交我复审（我会核对新差异与上述复现用例，并写明尚未覆盖部分）。

## 7. 未验证项与限制

1. **真实模型端到端**：审查员本人未发起真实模型请求（避免消耗/未授权外部调用）；真实 Chrome+真实模型的端到端结论仅来自只读查看的 TJLead `smoke3-*` 产物，独立实机验收由 TJQA T-008 负责，审查结论不外推。
2. **三宿主（Codex / Claude Code / DeepSeek Harness）**：Skill 自动发现、触发与真实会话内调用均未实测（文档自认“未验收”），本审查只核对了 Skill 文本与 CLI 参数一致性。
3. **桌面 / Android / iOS**：T-010 尚在进行，无真实运行证据；按要求平台声明保持 `not_verified`。
4. **上游核对（离线）**：未联网核对 `browser-use/jev-ultrafast@86e0096bf086cc327dccfc365e6cf06af38ac7e6` 与 `browser-harness==0.1.13.1` 的许可证文本与源码内容，仅依据仓库内记录复核了版本/复用范围/声明；m-07 需联网复核后落盘。
5. **截图内容脱敏**：代码仅保证截图是隔离浏览器视口的页面 PNG，没有图像级遮挡/PII 检测；本审查未验证包含真实个人数据的页面或截图。
6. **跨平台脱敏**：`shared.redact` 仅覆盖 `/Users/...` 与 `/home/...`，未覆盖 Windows 路径（`C:\Users\...`）；当前仅 macOS 环境验证。
7. **实机停止/中断竞态**：stop 语义由真实 Chrome 测试、真实 CLI + 假执行器测试与只读运行目录核对，未由审查员在真实 Chrome + 真实模型长跑中独立注入 SIGINT（TJQA T-008 E 项覆盖）。
8. **网络外联抓包**：仅通过样例/fixture 测试断言本地页面无外部请求，未对真实 Chrome 做流量抓包；m-04 的越界导航为代码审阅结论。
9. **第三方依赖供应链**：`uv.lock` 锁定版本已读；未独立核验 PyPI 包来源/哈希签名（离线环境）。

## 8. 证据索引（本报告引用）

- 全量测试与 skip 理由：`TAPJURY_HEADLESS=1 uv run pytest -q -rs`（227 passed, 3 skipped）。
- M-01 复现：临时目录合成原/新运行，`build_retest_report` 后 `new/report.md` 的“原报告证据”链接行（复现代码见 §3 M-01）。
- M-02 复现：本地回环双 HTTP 服务 302 重定向捕获 `Authorization: Bearer sk-SUPER…`（合成令牌，见 §3 M-02）。
- m-01 复现：`report_fixtures.make_run(..., create_pngs=False)` 后 `build_run_report` 的 `evidence[].path` 均非空但文件不存在、无“证据不可用”标注。
- m-02 复现：`tapjury retest --runs-dir <orig>/nested` 退出码 4，`<orig>/nested/r-…/` 新增 9 个文件。
- m-03 复现：`Plan.from_json` 接受 `case_id="../../escape"`。
- m-05 复现：清空 LLM 环境变量执行 `tapjury run`，退出码 2、blocked 3、`screenshot_count=0`、`platform_support.web="tested_in_this_run"`。
- 只读冒烟产物：TapJury 主工作树 `.tapjury/runs/smoke3-{buggy,good,retest-C}`（`report.json`/`report.md`/`run.json`/`verdicts.json`/`sessions/**`）；`smoke3-buggy/browser/**` 仅用于 n-01 的只读核查。
- 本报告文件：`docs/reviews/T-009-review.md`（`role/tjreview` 本地提交，未 push）。
