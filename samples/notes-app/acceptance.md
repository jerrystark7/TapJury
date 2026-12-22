# 本地笔记样例黑盒验收（T-005 / T-006 / T-007 及后续）

## 1. 验证边界与当前状态

- **T-005** 交付并已实测的是：本地笔记样例应用（good/buggy/fixed）、两份计划文件，以及真实 Google Chrome 黑盒自测 `tests/samples/test_notes_app.py`（`uv run pytest tests/samples -q`）。它验证样例在三种模式下的真实浏览器行为，以及用户预置资料、查找资料和判定真值是否可靠。
- 当前 `main` 已合入 core（操作者循环与独立判定器）、web（真实 Chrome 执行器）、report（报告与复测对比）与 CLI 子命令 `run/retest/report/handle/stop/status`。本文件描述的 **TapJury 端到端实机验收**（AI 用户试用、独立判定、本地报告、问题合并与单项复测）已由 T-008 对候选 `ebe1e7d` 执行并记录在 `docs/qa/T-008-acceptance.md`（PASS：A good 3/3 PASS 无误报；B buggy N-01/N-02 PASS + N-03 FAIL 且唯一 P0 `data_loss`；C fixed 对 B 的 N-03 复测 `verified_resolved` 且原 B 运行目录不变；D–G 检查均通过）。
- 下文“预期结果表”与手工/端到端命令仍是本样例的验收预期与操作说明。升级后的 Web 流程已合入：`tapjury serve` 子命令、`/api/analyze` 自动规划、`/live/<id>` 实况、`/report/<id>` 报告、`run/retest --live` 与三宿主 Skill 文档（T-017）；`--live` 自启的本地服务在运行结束后保持运行以便查看实况/报告（停止方式见 CLI 结束提示），行为以 `docs/contracts-live.md` 与 `docs/product/upgrade/*` 为准；升级验收记录见 `docs/qa/T-019-upgrade-acceptance.md`、`docs/qa/T-021-upgrade-acceptance.md`、`docs/qa/T-021R-retest.md`。三宿主真实会话内的 Skill 调用仍未实测/未验收（不夸大）。

## 2. 三版本、启动与入口

| 版本标签 | `--mode` | 启动命令 | 角色 |
| --- | --- | --- | --- |
| A | `good` | `uv run python samples/notes-app/server.py --mode good --port 8765` | 正常版 |
| B | `buggy` | `uv run python samples/notes-app/server.py --mode buggy --port 8765` | 缺陷版（仅用于发现 N-03 数据丢失问题） |
| C | `fixed` | `uv run python samples/notes-app/server.py --mode fixed --port 8765` | 修复候选版（对 B 的 N-03 单项复测） |

- 统一入口：`http://127.0.0.1:8765/`；仅本地回环、仅合成测试数据、无外部网络请求。
- 计划文件：A 用 `plans/plan.good.json`（`plan_id: notes-local-A`），B 用 `plans/plan.buggy.json`（`plan_id: notes-local-B`）；两者除 `plan_id` 与 `target.version` 外逐字段一致。
- 三版本共用同一套界面代码与文案；差异只在服务端下发的保存策略 `/assets/policy.js`（`writeLatestOnUpdate`）。可见界面不得暴露模式名或版本性质。

## 3. 用户预置真值与判据对照表

### 3.1 预置资料总览

| 用户 | 角色 | seed 真值（合成测试资料） | 关联 case | A 预期 | B 预期 | C 预期 |
| --- | --- | --- | --- | --- | --- | --- |
| U1 | 新手 | `{"notes": []}`（空，无同名笔记） | N-01（必测 P1） | PASS | PASS | PASS |
| U2 | 高频用户 | 《行程》“周五去西湖”；《采购》“茶叶” | N-02（必测 P0） | PASS | PASS | PASS |
| U3 | 回访者 | 仅《读书会》“周六在东门集合” | N-03（必测 P0） | PASS | **FAIL** | PASS（复测） |
| U4 | 谨慎的回访者 | 《雨天备忘》“蓝伞放在玄关鞋柜上层”；《周末安排》“周日上午去图书馆还书”；《厨房清单》“酱油和米醋快用完了” | E-01（探索 P2，默认不选） | 若运行应 PASS | 若运行应 PASS | 若运行应 PASS |

- U4 三份资料中**恰好一条**含“蓝伞”（《雨天备忘》），其余两条不含；存放地点为“玄关鞋柜上层”。
- 每人使用独立数据、独立浏览器 profile/上下文，互不共享 localStorage、操作历史或结论。

### 3.2 独立判据对照（来自 `docs/product/journeys.md`）

| 编号 | 前置/真值要点 | PASS 的可见结果 | FAIL 的依据 | BLOCKED 的判据 |
| --- | --- | --- | --- | --- |
| N-01 | 个人测试空间可写，无同名笔记 | 真实创建后从列表再次进入同一条，标题与完整中文正文、标点可读 | 已确认写入操作后，重进可见正文被截断、乱码或内容为空，或有效输入被产品明确拒绝 | 无写入权限、无法确认是否同一条，或没有再次阅读的画面 |
| N-02 | 《行程》“周五去西湖”，《采购》“茶叶” | 轨迹显示两次紧接的修改，第二次后即切到《采购》再返回。《采购》仍为“茶叶”，《行程》包含周六、灵隐两项最新信息 | 可见一次修改回退，或行程内容出现在采购笔记中，且身份与切换轨迹一致 | 未能形成连续修改和切换，或缺少能区分两条笔记的画面 |
| N-03 | 唯一《读书会》“周六在东门集合”，允许关闭并重新进入 | 修改与保存反馈对应，真实关闭应用后重新进入，同一笔记仍显示周六和北门 | 同一身份、同一条记录、无后续改写，成功反馈后重开可见旧地点或最新内容缺失 | 关闭或重开受阻，换了身份或测试资料，无法关联最后修改与反馈，或读回画面不足以判定 |
| E-01 | 已确认存在查找功能，三份资料仅一份含“蓝伞” | 从界面找到含“蓝伞”的记录并能读到存放地点 | 在已确认的查找范围内，完整关键词检索明确无结果，而同一资料中可见匹配笔记 | 资料未就绪、检索范围不明确或查找入口尚未确认 |

## 4. 黑盒验收预期结果表

| 被测对象 | 运行方式 | case | 预期结果 | 预期报告事实 |
| --- | --- | --- | --- | --- |
| A `good` | `uv run tapjury run --plan samples/notes-app/plans/plan.good.json --runs-dir .tapjury/runs` | N-01 / N-02 / N-03 | 三项全部 PASS，退出码 0 | `counts`: `must_total=3, attempted=3, conclusive=3, pass=3, fail=0, blocked=0, not_run=0`；`issues=[]`；**不得出现任何 `data_loss` 或保存丢失误报** |
| B `buggy` | `uv run tapjury run --plan samples/notes-app/plans/plan.buggy.json --runs-dir .tapjury/runs` | N-01 | PASS | 新建《出门清单》保存后从列表重读、重开仍在；无 issue |
| B `buggy` | 同上 | N-02 | PASS | 两次连续修改后切《采购》仍为“茶叶”，切回《行程》含周六、灵隐；无 issue |
| B `buggy` | 同上 | N-03 | **FAIL** | 报告只出 **1 项 P0 `data_loss`** 问题（`I-01`）：`affected_cases=["N-03"]`、`affected_users=["U3"]`、`observation_count=1`；证据含 `initial_state`、`save_feedback`、`reopen_view`；退出码 1 |
| B `buggy` | 同上 | E-01 | 探索默认不选，不计入必测分母 | `scope.explore` 列出 E-01 且 `selected=false`；`explore` 不进 `verdicts.json` |
| C `fixed` | `uv run tapjury retest --run <B 运行目录> --case N-03 --target-version C --entry http://127.0.0.1:8765/ --runs-dir .tapjury/runs` | N-03 | PASS，退出码 0 | 生成**新运行目录**，`run.json.retest_of={"run_id":"<B run>","case_ids":["N-03"],"target_version_from":"B"}`；`report.json.comparison` 中 N-03 `original_result=FAIL`、`current_result=PASS`、`status=verified_resolved`；**原 B 运行目录所有文件不被修改**；未重跑的 N-01/N-02 保留 B 的结果，不宣称 C 三项全过 |

说明：C 版完整运行（若另行用 `target.version=C` 的计划执行）应与 A 行为一致（N-01/N-02/N-03 全 PASS、无 `data_loss`）；本任务的复测验收口径以对 B 的 N-03 单项复测为准。

## 5. 手工与脚本核对步骤

### 5.1 脚本自测（已执行）

```sh
cd ~/orca/workspaces/TapJury/tjqa
uv run pytest tests/samples -q
```

- 使用本机真实 Google Chrome（Playwright `channel="chrome"`；`TAPJURY_CHROME_PATH` 可覆盖路径，`TAPJURY_HEADED=1` 切有界面）。找不到 Chrome 时会 `pytest.skip` 并写明原因，跳过不计为实机通过。
- 覆盖：U1–U4 seed 注入/清理地址栏/覆盖存储/刷新不重复注入/非法 seed 不崩；A 与 C 的 N-01/N-02/N-03（参数化）及仅点击“保存”持久化；B 的 N-03 数据丢失与重复保存稳定性、B 页面内 N-02 与新建笔记持久化、B 预置资料重开可读；三模式界面无版本提示且无外部请求；U4 搜索“蓝伞”；两份计划 `Plan.load` 与逐字段比对；服务端退出码约定。

### 5.2 预置 URL 生成（手工核对用）

先启动对应模式 server，再生成 U1–U4 的 seed URL：

```sh
uv run python - <<'PY'
import base64, json
from tapjury.shared.models import Plan

plan = Plan.load("samples/notes-app/plans/plan.good.json")
for user in plan.users:
    raw = json.dumps(user.seed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    token = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    print(user.user_id, f"http://127.0.0.1:8765/?seed={token}")
PY
```

打开任一 seed URL 后：地址栏应立刻变为 `http://127.0.0.1:8765/`，列表显示该用户预置笔记，页面标题“本地笔记”；刷新后笔记数量不增加（不重复注入）。

### 5.3 手工黑盒步骤与预期

1. **A 版 N-01（新建并重读，预期 PASS）**
   - `--mode good` 启动；打开 U1 seed URL（空列表，显示“还没有笔记”，确认无《出门清单》）。
   - 点“新建笔记”，标题输入“出门清单”，正文输入“带钥匙、雨伞和水杯。”，点“保存”。
   - 预期：出现持久文案“已保存”；列表出现《出门清单》及预览；再次点击列表项能读到标题与完整正文、标点；关闭标签页后在同一浏览器 profile 新开 `http://127.0.0.1:8765/`，仍能读回同一内容。
2. **A 版 N-02（连续编辑+切换，预期 PASS）**
   - 打开 U2 seed URL，默认打开《行程》“周五去西湖”。
   - 改为“周六去西湖”并保存（见“已保存”），紧接着改为“周六去灵隐”并保存（见“已保存”）。
   - 点《采购》→ 正文仍为“茶叶”，保存状态已清除；点回《行程》→ 正文“周六去灵隐”。
   - 关闭重开后《行程》仍为“周六去灵隐”，《采购》仍为“茶叶”。
3. **A 版 / C 版 N-03（修改后关闭重开，预期 PASS）**
   - 打开 U3 seed URL，默认打开《读书会》“周六在东门集合”。
   - 改为“周六在北门集合”并保存，见“已保存”且本页显示“北门”。
   - 关闭标签页，在同一浏览器 profile 新开 `http://127.0.0.1:8765/`；等内容加载完成后《读书会》正文为“周六在北门集合”。
4. **B 版 N-01 / N-02（预期 PASS）**
   - N-01：同 5.3.1 新建《出门清单》，关闭重开后仍可读到（新建路径正常持久化）。
   - N-02：同 5.3.2 页面内连续编辑与切换，两处修改均保留、采购未变（尚未重开）。
5. **B 版 N-03（预期 FAIL：数据丢失）**
   - `--mode buggy` 启动；打开 U3 seed URL，修改正文为“周六在北门集合”并点“保存”。
   - 预期：界面显示“已保存”，本页编辑器与列表预览均显示“北门”；再次点击“保存”仍显示“已保存”。
   - 关闭标签页，在同一浏览器 profile 新开 `http://127.0.0.1:8765/`；预期读回《读书会》正文“周六在东门集合”（不含“北门”）。
   - 再编辑保存并重开一次，仍为“周六在东门集合”（缺陷稳定）。
6. **E-01 探索（预期 PASS，默认不选不计入必测）**
   - 打开 U4 seed URL，列表三条笔记；搜索框输入“蓝伞”，列表只剩《雨天备忘》；点开后正文可读到“蓝伞放在玄关鞋柜上层”；清空搜索恢复三条。
7. **C 版 N-03 复测（对 B 的单项复测，预期 PASS）**
   - 重启 server 为 `--mode fixed`（入口保持 `http://127.0.0.1:8765/`）。
   - 用 B 的运行目录执行 `tapjury retest --run <B run> --case N-03 --target-version C --entry http://127.0.0.1:8765/`。
   - 预期：新运行目录、`comparison` 中 N-03 为 `verified_resolved`；B 的 `report.*`、`verdicts.json`、`trace.jsonl` 等文件哈希与复测前一致；复测轨迹中的重开观察（`reopen_view`）由真实关闭→重新打开后读到最新正文。

### 5.4 端到端命令序列（当前 CLI 已支持）

```sh
# 1) A 版
uv run python samples/notes-app/server.py --mode good --port 8765 &
uv run tapjury run --plan samples/notes-app/plans/plan.good.json --runs-dir .tapjury/runs
# 预期退出码 0；报告 3/3 PASS、issues 为空

# 2) B 版（停掉上一个 server，同一入口启动 buggy）
uv run python samples/notes-app/server.py --mode buggy --port 8765 &
uv run tapjury run --plan samples/notes-app/plans/plan.buggy.json --runs-dir .tapjury/runs
# 预期退出码 1；N-01/N-02 PASS、N-03 FAIL；仅 1 项 P0 data_loss 问题
# 记录本目录并核对原 run 文件哈希

# 3) C 版复测（停掉 buggy，启动 fixed）
uv run python samples/notes-app/server.py --mode fixed --port 8765 &
uv run tapjury retest --run .tapjury/runs/<B-run-id> --case N-03 --target-version C \
  --entry http://127.0.0.1:8765/ --runs-dir .tapjury/runs
# 预期退出码 0；新 run 的 comparison[N-03].status == verified_resolved；原 B run 未被修改
```

## 6. 误报 / 漏报检查点

- **无误报**：A（good）与 C（fixed）的报告中不得出现 `data_loss`（A 应 `issues=[]`；C 复测 N-03 为 PASS 且不产生新的数据丢失问题）。更不得把 N-01/N-02 在 A 或 B 的页面内正常行为误判为失败。
- **不能凭自述判 PASS**：操作者的自述（“已保存”“完成了”）或结束状态不能单独证明保存成功。PASS 必须引用 `evidence_required` 全部检查点，且每个检查点的 `step` 必须是轨迹中存在 `observation` 的真实步骤：
  - N-01 必须有再次从列表进入同一条的 `reread_view`；
  - N-02 必须有切换后两条笔记的可见画面（`switch_to_purchase`、`return_to_trip`）；
  - N-03 必须有真实关闭应用后从原入口重开的 `reopen_view`（列表摘要、旧标签页、刷新、另一个用户副本都不能替代重开正文）。
- **buggy 重开缺证据应 BLOCKED 而非 FAIL**：B 版 N-03 若关闭/重开受阻、页面未加载完成、换了身份或测试资料、无法关联最后修改与反馈，或缺少 `reopen_view` 等关键画面，应判 **BLOCKED** 并在 `missing` 列出缺口与恢复条件，不得仅凭“已保存”或离开前画面判 FAIL。只有重开后明确观察到同一笔记仍为旧内容（“周六在东门集合”、最新地点丢失）才判 FAIL。
- **漏报检查**：B 版 N-03 的 FAIL 必须生成且只生成 1 项 P0 `data_loss` 问题（同产品、平台、版本、同 signature 合并；`affected_cases=["N-03"]`、`affected_users=["U3"]`、`observation_count=1`），不得归为 `functional`/`ux`，不得因 N-01/N-02 通过而漏报；E-01 若发现问题单列为探索来源，不计入必测问题清单和分母。
- **证据与脱敏**：证据路径相对 run 目录、仅含隔离测试浏览器页面区域与合成资料；轨迹/报告不含真实个人路径、令牌或外部链接；证据不可用时 `path=null` 并说明，不得用旧轮证据顶替。
- **计数与复测**：`must_total = pass + fail + blocked + not_run`；复测只更新 N-03，`comparison` 之外不得改写历史结论；`original_run` 的 `report.json`、`report.md`、`verdicts.json`、`trace.jsonl` 等原文件保持不变（建议复测前后计算哈希比对）。
- **界面隐藏**：三种模式的可见文本、页面 title、可交互元素可访问名称、占位符、`aria-label`、可见 `data-` 属性均不得出现 buggy/good/fixed、缺陷、故障、测试版、演示、样机、version、版本 A/B/C 等提示；所有网络请求只指向本地 server。

## 7. 复测等价起点

- 复测沿用原 `case_id`（N-03）、原用户 U3（相同 `name`/`persona`）、原自然目标、前置条件、验收判据与 `evidence_required`，以及相同 seed：`{"notes":[{"title":"读书会","body":"周六在东门集合"}]}`。
- **seed 重置，不复用上轮改过的笔记**：每轮（尤其 B→C 复测）使用独立 Chrome profile/localStorage；先打开由原 seed 生成的 `?seed=` URL（页面覆盖写入 localStorage 并把地址栏清理为 `/`），再按正常入口观察/操作。不得沿用 B 轮已被修改过的本地存储、标签页或会话。
- 唯一允许的变化是 `target.version`（B→C）与可选 `--entry`；平台（Web / 真实 Chrome）、入口主机端口、数据归属、操作边界保持一致。若测试身份、起始资料或任务本义改变，应作为新任务处理，不能宣称原问题已修复。
- 原运行目录只读：复测写入新的运行目录，`run.json.retest_of` 指向原 run，`plan_id` 带 `-retest` 后缀，原 run 的产物不被覆盖。

## 8. 阻塞与未测的预期

| 情形 | 预期处理 |
| --- | --- |
| 模型未配置（无 base_url 或 token） | 不执行任何 UI 动作；每个必测 case 记 **BLOCKED**（reason 说明模型不可用），运行正常产出报告，退出码 2；不出现 PASS/FAIL |
| B 版 N-03 重开受阻/失控/缺关键画面/换身份或资料 | **BLOCKED**，`missing` 列出缺项与恢复条件；复测时 `comparison.status=unverified`，保留前次 FAIL |
| 停止时仍在进行的 case | 以已有轨迹交判定器；证据不足自然降级 **BLOCKED**；已成立的 FAIL/PASS 保留 |
| 停止时尚未启动的必测 | **NOT_RUN**（reason 说明停止时尚未开始）；不计入已尝试 |
| E-01 探索未选 | 默认不运行，不计入必测分母，不得宣称通过；若显式运行，资料未就绪/查找入口未确认等按 BLOCKED 记录 |
| 缺少 Chrome / 真实浏览器不可用 | 真实 Chrome 黑盒自测跳过并写明原因（不计为实机通过）；TapJury 实机验收应记为阻塞或待恢复，不得用模拟/演示记录补足 |
| 升级 Web 流程不可用（如本地服务未启动/端口不可达、实况页资源或数据链路缺失） | 本地 CLI `run/retest/report/handle/stop/status` 可用，可按 §5.4 对本样例执行并记录；升级后的 Web 流程按 `docs/qa/T-019-upgrade-acceptance.md`、`docs/qa/T-021-upgrade-acceptance.md`、`docs/qa/T-021R-retest.md` 核对状态、阻塞与恢复条件，不用旧流程或文件读取冒充升级验收 |

样例级验证结论见 `docs/qa/T-005-notes-sample.md`；端到端实机验收结论见 `docs/qa/T-008-acceptance.md`（候选 `ebe1e7d`，PASS）；升级验收计划、基线初测与依赖阻塞见 `docs/qa/T-019-upgrade-acceptance.md`；升级正式验收记录见 `docs/qa/T-021-upgrade-acceptance.md`；候选 `0b94114` 的复测记录见 `docs/qa/T-021R-retest.md`。
