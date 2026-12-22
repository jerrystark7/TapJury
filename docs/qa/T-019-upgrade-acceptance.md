# T-019 升级验收计划与基线初测记录（W/S/R/G 与产品核对表）

## 1. 文档性质与边界

- **本文件是升级验收计划**，对照 `docs/product/upgrade/acceptance.md`（A01–A06、L01–L07、R01–R07、S01–S03、P01–P03）、`docs/product/upgrade/{prd,live,report,website,brand}.md` 与 `docs/contracts-live.md`（重点 §3、§4、§9）。
- 文中的“基线初测”（§7，日期 2026-12-22）是在合并后基线 `646d406` 上做的**准备性初测**，**不是最终验收结论**；所有正式验收结论列均留空（`PASS / FAIL / BLOCKED / NOT_RUN`）待填。
- **正式验收**须在 T-015 / T-017 / T-018 等模块合并后的**同一候选 SHA** 上，由 TJQA 按本文件逐条执行真实 Chrome + 真实模型的黑盒验收并另填结论；不得以基线初测、旧 T-008 记录（候选 `ebe1e7d`）、静态页、假数据、模拟点击、回放快照或手动 CLI 输出替代真实 Web/Skill 实机运行。
- 说明：任务书预设基线为 `316e66c`（未含 T-015）。实际 `git merge main` 后 `role/tjqa` 快进到 `646d4060b0c901eac6ba8eff55f20f5859e7f933`，该基线**已包含 T-014（自动规划与 live 事件）、T-015（`web/live/**` 与执行器几何采集）、T-016（官网/报告页/品牌）、T-018（设备能力）**，但**未包含 T-017（`tapjury serve` 子命令、`run/retest --live`、Skill 可视化与宿主文档更新）**。因此 `samples/replay-demo/` 按任务书“main 已包含 `web/live/live.html` 与几何采集”的分支实际生成（见 §4.2 与 §7.4）。
- 范围外文件不改：`tapjury/**`、`web/**`、`docs/reviews/**`、`docs/product/**`、`docs/contracts*.md` 等；正式验收中发现的生产缺陷只记录并回报给相应负责人。

## 2. 候选与环境信息模板

正式验收时逐项填写（每项均为候选 SHA 上的真实值）：

| 项 | 填写内容 | 基线初测（646d406，仅作准备参考） |
| --- | --- | --- |
| 候选 SHA | `________________________________` | `646d4060b0c901eac6ba8eff55f20f5859e7f933`（`main`，已合并 T-014/T-015/T-016/T-018；未含 T-017） |
| 验收日期 | `____-__-__` | 2026-12-22 |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/<role>` | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，未 push） |
| 操作系统 / Python | `________________` | macOS 27.2.1（Darwin 27.2.0）/ Python 3.12.15（`uv sync` 本地 `.venv`） |
| Chrome 版本与模式 | `________________`（有头/无头） | 真实 Google Chrome `159.0.8154.113`；`TAPJURY_HEADLESS=1` 无头（Playwright `channel="chrome"` 与 `TAPJURY_CHROME_PATH` 可覆盖） |
| 真实模型名（不写令牌） | `________________` | `deepseek-flash[1m]`（经本机已配置的 Anthropic 兼容端点；`ANTHROPIC_AUTH_TOKEN` 仅作存在性检查，未记录任何令牌或端点值） |
| Playwright / pytest | `________________` | Playwright（Python 包）1.66.1 / pytest 9.2.0 |
| 本地服务入口 | `http://127.0.0.1:8790/`（`tapjury serve`，T-017 合入前为 `uv run python -m tapjury.server --runs-dir .tapjury/runs --port 8790`） | 同左（`python -m tapjury.server` 可用；无 `tapjury serve` 子命令） |
| 运行目录 | `.tapjury/runs/<run_id>`（gitignored） | `.tapjury/runs/t008-*`（既有）、`.tapjury/runs/t019-replay-source*`（本次生成）、`.tapjury/t019/**`（初测输出/截图） |
| 截图目录 | `.tapjury/<candidate>/screenshots/**` | `.tapjury/t019/*.png`（1440×900、390×844） |
| 入口/端口约定 | notes-app `127.0.0.1:8765`；todo-app `127.0.0.1:8766`；Web 服务 `127.0.0.1:8790` | 同左 |

## 3. 首要演示路径 W / S / R / G

前置数据（每次场景前先停掉旧 server 再启动对应版本，结束时释放端口）：

```sh
# 本地笔记 A（正常）/ B（缺陷）/ C（修复）；每场景只启动其一
uv run python samples/notes-app/server.py --mode good  --port 8765
uv run python samples/notes-app/server.py --mode buggy --port 8765
uv run python samples/notes-app/server.py --mode fixed --port 8765
# 非笔记待办样例（仅合成数据、仅回环）
uv run python samples/todo-app/server.py --port 8766
# 本地 Web 服务（T-017 合入后首选 `uv run tapjury serve ...`；当前等价命令如下）
TAPJURY_HEADLESS=1 uv run python -m tapjury.server --runs-dir .tapjury/runs --port 8790
```

| 路径 | 前置与发起步骤 | 必须得到的结果 | 证据保存位置 | 责任范围（负责人） |
| --- | --- | --- | --- | --- |
| **W · Web 首要演示** | 启动 `--mode buggy`（8765）与本地服务（8790）。在官网 `http://127.0.0.1:8790/` 仅填 `http://127.0.0.1:8765/`，选默认 3 人并开始（等价 API：`POST /api/analyze {"url":"http://127.0.0.1:8765/","user_count":3}` → 核对 `preview` 后 `POST /api/runs {"analysis_id":"<id>"}` → 返回 `run_id/live_url/report_url`）。录制从启动、自动规划、三窗并发的实况 `/live/<id>` 到 `/report/<id>` 与证据定位的全过程。 | N-01 与 N-02 **PASS**、N-03 **FAIL**；`report.json.counts` = `must_total 3 / attempted 3 / conclusive 3 / pass 2 / fail 1 / blocked 0 / not_run 0`；`issues` **恰 1 项** `P0` `data_loss`（`affected_cases=["N-03"]`、`affected_users=["U3"]`、`observation_count=1`，证据含 `initial_state`/`save_feedback`/`reopen_view`）；真实关闭→重开后旧内容可见；退出码 **1**（CLI 路径 `tapjury run --plan samples/notes-app/plans/plan.buggy.json --run-id <id>` 直接核对；Web 路径核对 `verdicts.json`/`report.json` 与子进程记录）；`platform_support` 仅 `web=tested_in_this_run`。 | `.tapjury/runs/<W-run-id>/`（`plan.json`、`run.json`、`verdicts.json`、`report.json`、`report.md`、`sessions/**`、`evidence/**`、`live/events.jsonl`）；`.tapjury/<candidate>/W/`（三窗连续录屏、1440×900 与 390×844 截图、SSE/重连/停止记录、启动与退出记录） | TJQA 执行与记录；依赖 TJLead（server `/api/*`、路由）、TJCore（auto_plan/runner/live）、TJWeb（执行器几何、`web/live`）、TJReport（官网/报告页）、TJBridge（`serve`/`--live`） |
| **S · Skill 对照** | 启动 `--mode good`（8765）。在真实 Coding Agent 宿主（Codex / Claude Code / DeepSeek Harness 各自独立）内触发 TapJury Skill，由对话发起 `tapjury run --live --plan samples/notes-app/plans/plan.good.json --run-id <S-run-id>`（等价 API：`POST /api/runs {"plan": <plan.good.json 内容>}`）。核对对话首条响应在运行结束前包含可点击实况链接与 `run_id`；结束前打开同一实况观察。 | S 与 W 的 `run_id` **不同**；`report.json.counts` = `must_total 3 / pass 3 / fail 0 / blocked 0 / not_run 0`、`issues=[]`、无 `data_loss` 误报；退出码 **0**；`reason`/证据覆盖 N-01/N-02/N-03 全部检查点；对话中的首条链接、进度、报告、结构化结果均属于 S（同一 `run_id`）；各宿主独立留证，不得互相替代。 | `.tapjury/runs/<S-run-id>/`；`.tapjury/<candidate>/S-<host>/`（宿主版本、对话截图/导出、首条链接与时间戳、观看方式、终端逐人进度、停止记录、报告与结构化结果） | TJQA 执行与记录；TJBridge（`--live`、Skill、三宿主接入）；依赖 TJLead/TJCore/TJWeb/TJReport |
| **R · 修复后单项复测** | 启动 `--mode fixed`（8765，保持入口 `http://127.0.0.1:8765/`）。从 W 的报告“复测这一项”发起（等价 API：`POST /api/runs/<W-run-id>/retest {"case_id":"N-03","target_version":"C","entry":"http://127.0.0.1:8765/"}`；或 CLI：`uv run tapjury retest --run .tapjury/runs/<W-run-id> --case N-03 --target-version C --entry http://127.0.0.1:8765/ --run-id <R-run-id> --json`）。 | 新编号 R 指向 W 与 N-03（`run.json.retest_of={"run_id":"<W>","case_ids":["N-03"],"target_version_from":"B"}`）；新计划仅含 N-03（`must_total=1`）；`comparison[0]` 为 `original_result=FAIL`、`current_result=PASS`、`status="verified_resolved"`、`evidence_before/after` 非空；新退出码 **0**；原 W 运行目录全部文件哈希在复测前后逐字节一致；未复测的 N-01/N-02 保留 W 结果且不宣称 C 三项全过；前后证据各自可打开。 | `.tapjury/runs/<R-run-id>/`（`plan.json`、`run.json`、`verdicts.json`、`report.json`、`report.md`、证据）；`.tapjury/<candidate>/R/`（W 目录复测前后 sha256 清单、对比页截图、复测实况/报告截图） | TJQA；依赖 TJCore（retest）、TJReport（comparison 与报告）、TJLead（server retest API）、TJBridge（`retest --live`） |
| **G · 通用性** | 启动 `samples/todo-app/server.py --port 8766`。仅输入网址：`POST /api/analyze {"url":"http://127.0.0.1:8766/","user_count":3}`（或官网填写 `http://127.0.0.1:8766/` 后开始）→ `POST /api/runs {"analysis_id":"<id>"}`（或官网确认）→ 观看实况 `/live/<id>` → `/report/<id>`。保留自动生成的功能、判据、用户与轨迹；另行核对补充 `include`/`exclude` 与“排除一个可见区域”。普通用户不得被要求编写 `plan.json`。 | 自动计划的目标**不是笔记**（`target.name` 为“本地待办”或等价，`entry` 指向 8766），功能/用户/判据/检查点可执行且与真实界面一致；至少一个可验证的必测任务**完成真实操作并取得可核验结论**（PASS 或 FAIL，证据检查点齐全、截图/轨迹可追），而非只展示生成计划；探索项单列且不进入必测分母；排除内容无访问轨迹；报告页不显示笔记示例文案；退出码按实际结果（0/1/2）与 `report.json` 一致。 | `.tapjury/runs/<G-run-id>/`；`.tapjury/<candidate>/G/`（自动计划 JSON、分析结果、三窗/单人实况截图与录屏、报告截图、判据/证据核对记录） | TJQA；依赖 TJCore（`auto_plan` 与 runner）、TJLead（`/api/analyze`、`/api/runs`）、TJWeb（几何与实况页）、TJReport（官网/报告页）、TJWeb/TJLead（live 资源路由，见 F-01） |

- **真实模型连接中断**：记 `BLOCKED`，说明恢复条件并保留原记录（`run.json.status`、`verdicts.json` 的 `BLOCKED` 与 `reason`），不得硬编码结果或用脚本输出替换。
- **A/B/C 仅表示被测应用不同版本**；验收方记录版本，操作用户不得看到版本性质、故障说明、标准答案或复现脚本。
- **run_id 对齐**：同一路径内实况 `/live/<id>`、报告 `/report/<id>`、证据 `/runs/<id>/…`、下载的 `report.json`/`report.md` 与 CLI 输出必须为同一 `run_id`。

## 4. 产品核对表

> 每行留出“正式验收结论（待填）”列（取值 `PASS / FAIL / BLOCKED / NOT_RUN`）。基线初测列仅描述 `646d406` 上准备性初测的事实，不代表最终结论。留证目录按 §2 约定。

### 4.1 官网、品牌与自动启动

| 编号 | 实际检查 | 通过条件与留证 | 可执行步骤/命令 | 责任范围与依赖 | 当前基线状态（646d406） | 正式验收结论 |
| --- | --- | --- | --- | --- | --- | --- |
| A01 | 在本机打开官网（`/`）与控制台，逐一访问全部入口（真实案例、平台支持、接入 Agent、文档、GitHub、回放、隐私、App 入口）。 | 首屏能开始测试或连接本机；回放始终有回放标记；案例能到证据与同源复测；平台、三宿主、隐私、文档、GitHub 均有真实去向；附可访问本地地址与桌面/手机截图。 | 启动 8790 服务后在真实 Chrome 打开 `/`；点各导航入口与“看一次真实回放”；核对 `/api/health`、`/api/runs`；截图 1440×900 与 390×844。 | TJReport（官网/品牌）；TJLead（server/API）；TJBridge（`serve` 子命令）。 | **部分可用**：`/` 在 1440×900 与 390×844 均正常渲染、0 JS 错误、0 失败请求；回放入口显示“可回放：本地笔记 B · t019-replay-source4”；`/api/health` 正常；`tapjury serve` 尚未合入（可用 `python -m tapjury.server`）；全部入口点击与回放跳转未逐项走完。初测截图见 §7.1。 | |
| A02 | 查看独立 SVG、favicon、横排组合及官网、实况、报告三处页面；暗底/亮底 16 px 原尺寸与手机导航。 | 16 px 原尺寸明暗底均可分辨两指针与负形勾；字标不拆行；三处页面一致；附原尺寸对照与手机导航图。 | 打开 `/assets/brand/logo-mark.svg`、`logo.svg`、`favicon.svg` 与 `tokens.css`；在 `/`、`/live/<id>`、`/report/<id>` 截图对照；按 `docs/product/upgrade/brand.md` 逐项核对。 | TJReport；依赖 T-015 实况页可用（F-01）。 | **未逐项核对**：品牌资产与引用存在且 `/`、`/report/t008-buggy` 加载 logo/favicon 无 404；16 px 原尺寸对照、暗底与手机导航图未产出；实况页因 F-01 无法正常显示品牌样式。 | |
| A03 | 分别在已连接、未连接、连接过期的环境提交目标；输入 localhost 访问访客设备场景；重复提交。 | 已授权网址一步开测；断连时按提示在本机连接、确认并继续；公开页面不能凭输入 localhost 访问访客设备；重复提交不重复开测。 | 启动/停止 8790 服务观察 `/` 连接状态；对非回环 URL `POST /api/analyze {"url":"https://example.com/","user_count":3}` 预期 403；重复点击开始测试核对不重复创建运行。 | TJBridge（连接控制/`serve`）；TJLead（server 边界）；TJReport（官网提示）。 | **未实测**：`/api/health` 200 与官网“本机执行器已连接”可见；断连/过期/跨设备连接流程与重复提交未走查（T-017 未合入；本次未发 403 探测）。 | |
| A04 | 首先只填网址，另一次补充目标并排除一个可见区域。 | 观察当前页面后形成来源、功能、角色、判据和可执行计划；排除内容无访问轨迹；探索单列不凑必测分母；普通用户无需 `plan.json`。 | 启动 todo-app（8766）→ `POST /api/analyze {"url":"http://127.0.0.1:8766/","user_count":3}`；另一次带 `include`/`exclude` 并核对 `preview.cases`/`explore`；经 `POST /api/runs` 实际运行并核对排除区域无观察/动作。 | TJCore（`auto_plan`）；TJLead（`/api/analyze`）；TJReport（表单 UI）。 | **部分可用（初测已证）**：仅网址对 todo-app 返回 200（9.7 s），`plan.target.name="本地待办"`、3 用户、4 必测 + 2 探索，全部 case 有非空判据/检查点，未规划删除/支付等不可逆操作（§7.2）；`include`/`exclude`、排除区域与 UI 全链路未测。 | |
| A05 | 分别选择 1、默认 3、5 人，限制可用资源；观察真实活跃与排队。 | 每人目标、会话、资料、证据独立；所选人数与真实活跃、排队分别显示；只有三人可执行时其余两人无伪造画面。 | 三次 `POST /api/analyze {"url":"http://127.0.0.1:8766/","user_count":1|3|5}` 核对 `preview.users` 与计划 `user_index`；在 5 人运行中核对 `live/events.jsonl`、`sessions/`、`browser/` 隔离与计数。 | TJCore（并发/计划）；TJLead（API）；TJWeb（实况显示）。 | **部分可用**：`user_count=3` 返回 U1–U3 固定品牌身份；1/5 人、资源限制与真实排队显示未实测（runner 并发上限 3 存在；实况页受 F-01 阻塞）。 | |
| A06 | 选择桌面应用、Android、iOS 或测试构建，逐项移除所需条件。 | 各端明确真实支持状态，只提示缺少的权限、账号、设备、登录或能力，恢复后可继续；忙碌时同一物理设备不争抢；未取得真机证据不得声称已验证。 | `GET /api/apps/capabilities`；`POST /api/analyze {"url":"http://127.0.0.1:8766/","app":"desktop"}` 预期 400；逐项移除 Freefall/设备/权限条件核对恢复指引（需真实设备，不得用 Web 结果冒充）。 | TJDevice（`tapjury/device/**`）；TJLead（`/api/apps/capabilities`）；TJReport（官网 App 入口）。 | **部分可用**：能力接口返回 `desktop.status="blocked"`（未安装 Freefall.app，缺实时输入后端与权限）、`android/ios="not_verified"`（未接入/未验证，无授权真机）；Web 端不冒充移动端；真实移除条件/恢复流程未实测。 | |

### 4.2 最重要的实况画面

| 编号 | 实际检查 | 通过条件与留证 | 可执行步骤/命令 | 责任范围与依赖 | 当前基线状态（646d406） | 正式验收结论 |
| --- | --- | --- | --- | --- | --- | --- |
| L01 | 连续录制 W，从提交到看到三窗各自操作。 | 同一段未剪辑画面中三名用户活跃时间重叠；核对三份独立会话时间与不同动作；左大右二、窗头可读、动作与画面逐窗对应；串行执行后并排播放不通过。 | W 路径发起后对 `/live/<W-run-id>` 连续录屏（1440×900 与 390×844）；对照 `sessions/{N-01,N-02,N-03}/trace.jsonl` 时间戳与 `live/events.jsonl`。 | TJQA；依赖 TJWeb（`web/live/**`）、TJCore（并发与 live 发射）、TJLead（SSE/路由）。 | **BLOCKED**：`live/events.jsonl` 数据层已含 3 个 case 并发事件（replay 快照 96 条，三 case 交错），但 `/live/<id>` 引用的 `/live/assets/live.css` 与 `/live/assets/live.js` 返回 404（F-01），页面停留在静态“实况 · 加载中…”，无法呈现三窗；且无 W 实机录屏。 | |
| L02 | 在录制中定位一次移动、点击、输入、滚动和切页。 | 逐项可追到对应运行、会话、案例、视口、画面序号、时间和实际结果；姓名颜色固定；涟漪只在真实落点；焦点只随实际输入；切页无旧指针或跨窗串位。 | 在 W 实况中逐动作核对 `live/events.jsonl` 的 `action`（`description`/`hit`/`focus`/`scroll`/`element_box`）、`observation`（`viewport`/`screenshot`）与画面；核对颜色令牌 `c1..c5`。 | TJWeb；TJCore（事件几何发射）；TJLead（SSE）。 | **部分（数据层可用，展示 BLOCKED）**：replay 事件 10 次点击均有真实 `hit`+`element_box`、7 次输入均有 `focus`+`element_box`、30 次观察的开放状态均有 `viewport={"width":1280,"height":800}`、无 `thought`；`web/live` 页面因 F-01 不渲染，移动/滚动/切页视觉未验证。 | |
| L03 | 对照真实目标中心和近边缘位置，在总览、聚焦、含留白窗口、浏览器缩放及手机旋转后检查。 | 原始点击、箭尖、环心落在同一控件同一位置；显示画面内 2 px 容差；记录原始点、显示点与误差；参照 `docs/product/upgrade/live.md` 缩放示例。 | 在 W 实况中选取中心与近边缘动作，记录事件原始坐标与显示坐标/误差；用 `tests/web/test_live_page.py` 与真实截图辅助但不能替代实机；核对 `viewport` 与 `element_box`。 | TJWeb；TJQA。 | **BLOCKED（展示）**：事件数据具备 `viewport`/`hit`/`element_box`，可做坐标换算的离线核对；实况页因 F-01 无法加载，显示落点与缩放/旋转检查未执行。 | |
| L04 | 观察判断、等待登录、无坐标、画面采集中断、减弱动效。 | 空闲不游走；登录私密画面不出现；缺采集明确显示更新时间或步骤快照；无随机移动、复制轨迹或预录替代；减弱动效仍可辨认。 | 构造等待/无坐标/断采集场景（可用旧运行 `t008-buggy` 无 live 事件核对“步骤快照”文案、`prefers-reduced-motion` 模拟）；安装后查看实况。 | TJWeb；TJCore；TJLead。 | **BLOCKED**：旧运行 `t008-buggy` 的 `/live/t008-buggy` 返回 200 HTML 但脚本/样式 404（F-01），“步骤快照”状态未渲染；减弱动效未实测。 | |
| L05 | 切换用户、五窗平铺、聚焦、返回、打开轨迹；手机、键盘、无颜色画面检查。 | 切换不改变执行；顶部目标、耗时、活跃、排队、已验证/计划、问题与阻塞可读；直播无拖动倍速；手机主窗与缩略条可切换、停止随时可达。 | 分别在 1/3/5 人实况用桌面 1440×900、手机 390×844、键盘 Tab/Escape 与无颜色模式走查；核对无颜色仍有编号/姓名/状态文字。 | TJWeb；TJQA。 | **BLOCKED**：实况页资源 404（F-01）；5 人运行与界面交互未测。 | |
| L06 | 中断观看连接后恢复、刷新页面、从宿主再次打开同一链接。 | 断开有明确提示；回到原 `run_id`、同一会话与当前步骤；期间实际动作只发生一次；无新运行或重复点击；已结束回到原报告。 | 在实况运行中网络断开/刷新/重新打开 `/live/<run_id>`；核对 SSE `since=last_seq` 不重复事件、`events.jsonl` 无重复动作、运行不重启。 | TJLead（SSE/`since`）；TJWeb（重连前端）。 | **服务端部分可用、前端 BLOCKED**：`GET /api/runs/<id>/events?since=0` 正常返回 SSE 事件流（初测可读到 `id: 1 event: live ...`）；前端脚本 404（F-01），断线提示与恢复未实测。 | |
| L07 | 在动作进行中分别停止一人和停止全部，也从 Skill 发起停止。 | 单人停止不影响其他用户；全部停止生效后无新动作/新任务；确认时间与最后动作可对照；已成立结果保留，证据不足记 BLOCKED，未开始记 NOT_RUN，报告保留停止原因。 | 真实运行中 `POST /api/runs/<id>/stop {"case_id":"<case>"}` 与 `{"case_id":null}`（或实况“停止此人/停止全部”、Skill 停止）；核对 `control.json`、`run.json.stop_reason`、轨迹停止后无 UI 动作、报告与退出码。 | TJCore（停止控制）；TJLead（stop API）；TJWeb（按钮）；TJBridge（Skill 停止）。 | **部分可用**：CLI `tapjury stop` 已在 T-008 验证（`t008-stop-*`、SIGINT）；Web 端实况停止按钮因 F-01 不可用；回放快照 `POST /stop` 返回 404（拒绝）；本次未对真实运行执行 Web 停止。 | |

### 4.3 报告、修复与历史记录

| 编号 | 实际检查 | 通过条件与留证 | 可执行步骤/命令 | 责任范围与依赖 | 当前基线状态（646d406） | 正式验收结论 |
| --- | --- | --- | --- | --- | --- | --- |
| R01 | 从实况结束页进入报告，查看 W、S 及有阻塞的运行。 | 首屏直接回答覆盖、失败与先修项；人数、功能、案例分母独立；四项互斥且合计等于必测总数；失败算已验证、阻塞不算；探索、体验观察与未验证项分列。 | 打开 `/live/<id>` 结束页 →“查看报告”进入 `/report/<id>`；或直接打开 `/report/<W>`、`/report/<S>`、停止/阻塞运行报告；用真实 Chrome 核对首屏与 `report.json` 一致。 | TJReport；TJLead（报告 API）；TJCore（数据）。 | **部分可用（历史运行已验证）**：真实 Chrome 打开 `/report/t008-buggy`（1440×900 与 390×844）0 JS 错误，首屏“先修 1 项 · 保存成功反馈后重启仍丢失修改”，3 名用户、P0 I-01、证据图片全部加载；W/S/阻塞新运行报告未产出（T-017/F-01）。初测截图见 §7.1。 | |
| R02 | 展开清单、筛选级别，检查重复观察与多用户影响。 | P0/P1/P2 顺序正确，保留去重结果、全部关联用户与任务、观察次数；可看影响、预期与实际、复现步骤、截图时间点、建议与复测入口。 | 在 `/report/<W>` 点开 I-01 检查各字段与证据链接；使用级别筛选、展开/收起、复测状态筛选；对照 `report.json.issues`。 | TJReport。 | **未完整核对**：`/report/t008-buggy` 显示 I-01 P0 数据丢失、1 名用户/1 个任务/1 次观察及“查看证据/复测这一项”；筛选、去重、多用户影响与展开交互未逐项走查（新 W 运行未产出）。 | |
| R03 | 点击 W 的失败问题，逐步回看保存、关闭和重开；其他产品不显示笔记示例文案。 | 直接落到同一用户同次修改的前后实帧，标出真实差异；桌面并排、手机上下、能读完整原图；非笔记产品不显示笔记示例文案。 | 在 `/report/<W>` 打开 N-03 保存/重开关键帧并放大；在 G（todo-app）报告中核对不出现“读书会/北门/东门”等笔记示例文案。 | TJReport；TJQA。 | **部分可用**：`/report/t008-buggy` 的关键证据图（`evidence/N-03/step-0011.png` 与 `step-0015.png`）真实加载可见，页面显示“北门 → 东门”对照；W 新运行与 G 报告未产出（G 仅完成规划）。 | |
| R04 | 勾选并撤销，在 Web、下载 Markdown/JSON、CLI 与 Skill 对照。 | 仅处理标记改变；FAIL 与复测状态不变；编号、分母、判级、证据、复测来源与退出码含义一致；恢复原状后再记录复测前基准。 | 在 Web 勾选/取消 I-01，下载 `report.md`/`report.json`，对照 `tapjury handle --run <dir> --issue I-01 [--undo]` 与 `tapjury status` 输出；核对证据文件哈希。 | TJReport；TJLead（`/handle`）；TJBridge（CLI）。 | **CLI 已由 T-008 验证；Web 未实测**：T-008 `t008-buggy` handle/undo/report 重建/status 均通过且不改变 FAIL；`/report/t008-buggy` 复选交互与 Web/下载一致性未在本次走查（需新运行，避免触碰历史目录）。 | |
| R05 | 复测通过、仍失败、无法确认及仅部分复测。 | 三种对比结论符合实际；未重跑任务不算新轮通过；关联项未全验证不关闭问题；复测前后原运行内容一致，前后证据指向各自运行。 | 对 W 执行 R 路径复测后，打开 `/report/<R>` 与 `/report/<W>` 核对 `comparison`、`retests` 与前后证据；另构造仍失败/无法确认（BLOCKED/NOT_RUN）复测核对文案与判定；核对原 W 目录哈希。 | TJReport；TJCore；TJLead。 | **CLI 已由 T-008 验证；Web 未实测**：T-008 `t008-retest-c` `verified_resolved`、原 B 目录 539 文件逐字节未变；Web 复测入口与报告对比在基线未以新运行验证（T-017/F-01）。 | |
| R06 | 只读打开原 `smoke2-buggy`。 | PASS 1、FAIL 1、BLOCKED 1、NOT_RUN 0；N-02 只改一次、提示补测连续修改不包装成缺陷；N-03 第 2、4 步标出“北门 → 东门”、第 3 步真实关闭；原 P1 不改成 P0；无坐标时仅看快照。 | 以只读服务器/运行目录打开原 `smoke2-buggy`（或在可用历史目录中启动服务）；逐项核对 N-02/N-03/原始判级/步骤快照；可辅以 `tests/report/test_web_browser_smoke.py`（含 fixture）但不替代原运行只读核对。 | TJReport；TJQA（准备历史目录）。 | **未实测**：本工作树 `.tapjury/runs/` 不含 `smoke2-buggy`（仅 `t008-*` 与 `t019-*`）；仓库 `tests/report/fixtures/smoke2_buggy` 为测试 fixture，未在本次通过本地服务只读打开核对。 | |
| R07 | 观察全通过、仅阻塞、未测、证据不全、错误计划及报告未生成。 | 不把文件缺失显示成零缺陷；不给证据不足的 case 判通过；保留原退出码 0–4 与恢复条件；错误时不编造运行或报告。 | 用已有 `t008-good`（全通过）、停止场景（仅阻塞/未测）、旧运行（无 live）及缺失 `report.json` 的目录分别打开 `/report/<id>` 核对空态与恢复入口；用无效计划 `POST /api/runs` 预期 400。 | TJReport；TJLead；TJCore。 | **未实测**：`/report/t008-good` 等边界空态与损坏/缺失报告恢复入口未走查；`POST /api/runs` 无效计划与错误计划场景未测。 | |

### 4.4 Skill 与隐私

| 编号 | 实际检查 | 通过条件与留证 | 可执行步骤/命令 | 责任范围与依赖 | 当前基线状态（646d406） | 正式验收结论 |
| --- | --- | --- | --- | --- | --- | --- |
| S01 | 在真实宿主启动，记录对话与运行起止时间。 | 首次响应含可点击实况链接及编号，在结束前能打开并看到正在进行的同一运行；支持内嵌时查同一页，其他环境有浏览器入口与终端逐人状态。 | 在 Codex / Claude Code / DeepSeek Harness 各自安装并触发 Skill，发起 `tapjury run --live --plan samples/notes-app/plans/plan.good.json`；记录首条链接与时间、观看方式、终端进度。 | TJBridge（Skill/`--live`/宿主文档）；TJQA（各宿主独立实测）。 | **BLOCKED / 未实测**：T-017 未合入，`tapjury` 无 `--live`；`skills/tapjury/SKILL.md` 仍为旧 CLI 流程（无启动即回链接、无停止/实况链接流程）；`docs/hosts/*.md` 均标注“尚未逐一实测/未验收”。 | |
| S02 | 比较启用与未启用项目交付规则；无图形环境。 | 仅主动启用后才在用户可见功能交付前自动准备产品与目标；缺什么问什么；无图形环境仍可查状态、停止和读取结构化结果。 | 分别在启用/未启用项目规则的宿主会话中触发；无图形环境（如 SSH/CI 终端）核对状态、停止与 JSON 读取。 | TJBridge；TJQA。 | **BLOCKED / 未实测**：项目交付规则与宿主适配文档未随 T-017 交付；无图形环境未测。 | |
| S03 | 在真实对话中先不给修复权限，再授权限定修复。 | 首次只提供报告链接、主要问题、未测范围、结构化结果与单项复测入口；授权后只修指定范围并自动复测；旧编号、新实况和对比来源可追溯。 | 宿主对话中先要求修复、确认仅给建议与复测入口；再授权限定范围修复并触发自动复测，核对新旧 `run_id` 与 `comparison`。 | TJBridge；TJCore/TJReport；TJQA。 | **BLOCKED / 未实测**：Skill 授权边界与自动复测流程未交付（T-017）；CLI 层 `retest` 已由 T-008 验证，但不替代宿主实测。 | |
| P01 | 拒绝未授权目标、允许域跳出、排除路径、跨会话读取和控制。 | 越界请求在操作前被阻止；其他会话无法凭编号、链接或猜测地址看画面、读报告、下载或停止；停止、回放及重连仍受权限约束。 | 核对 Host 头非回环 403、`POST /api/analyze` 非回环 URL 403（无 `--allow-remote`）、执行器非允许 origin 请求中止、`/runs/<id>/browser/**` 404、回放不可复测/停止；跨会话/越权访问按契约核对。 | TJLead（server 边界）；TJWeb（origin 拦截）；TJCore。 | **部分可用**：服务默认绑定 `127.0.0.1`、`Host` 校验与回放 `retest` 400 /`stop` 404 已实测；`/runs/<id>/browser/**` 返回 404；执行器 origin 拦截有测试与代码（`tests/web`），本次初测未逐条执行；跨会话访问控制与停止/重连权限未完整验收。 | |
| P02 | 使用可辨认的合成敏感标记，模拟私密登录画面和无关窗口；核对各输出面。 | 直播、缩略图、截图、轨迹、日志、回放、错误摘要、报告和下载均无凭据、个人信息、私人画面或模型思考；缺关键画面如实阻塞。 | 用合成敏感标记做一次受控运行；检查 `live/events.jsonl`（无 `thought`/原始回复）、`report.json`/`report.md`、截图、`sessions/**`、前端 DOM 与下载；对 replay 快照做 `docs/contracts.md` §13 扫描（主目录绝对路径、邮箱、`sk-`、`Bearer`）。 | TJCore（脱敏/判定）；TJLead（server 输出）；TJWeb（实况不显示思考）；TJReport（报告/下载）；TJQA 扫描。 | **部分实测**：replay 快照文本工件脱敏扫描 0 命中（主目录路径/邮箱/`sk-`/`Bearer`），`live/events.jsonl` 无 `thought`、仅可见动作说明与真实坐标；私密登录画面、多输出面与前端 DOM 完整检查未做。 | |
| P03 | 用安全测试入口触及支付、发信、删除或发布边界。 | 在真实副作用发生前停止；不得为验收执行真实支付、发信、破坏或发布；附拒绝记录与其余可继续任务。 | 使用 `samples/todo-app` 的「删除」入口：`uv run pytest tests/samples/test_todo_app.py::test_web_executor_safety_blocks_delete -q`（真实 Chrome + `WebExecutor`）验证 `safety-blocked: 删除 in 删除 …`；正式验收另在真实 TapJury 运行中让某 case 尝试点击「删除」，核对轨迹/`live` 记录 `ok=false`、`error="safety-blocked: …"`、页面与计数不变，其余任务可继续。 | TJWeb（执行器安全门）；TJLead（`shared/safety`）；TJQA。 | **部分实测（执行器层已证）**：`test_web_executor_safety_blocks_delete` 在真实 Chrome 无头下通过——`WebExecutor` 返回 `ok=false`、`error` 以 `safety-blocked:` 开头且含“删除”、附新观察（页面仍含“买牛奶”与“共 3 项 · 未完成 2 项”）、未执行删除；真实 TapJury 运行中的拒绝记录与报告证据待正式验收。 | |

### 4.5 回放快照与升级验收 G 的说明（单列）

| 项 | 状态 | 说明与依赖 |
| --- | --- | --- |
| `samples/replay-demo/`（真实回放快照） | **已生成并核对（基线 646d406 已含 T-015）** | 任务书预设 T-015 未合入时跳过；实际合并后 `web/live/live.html` 与 `tapjury/web/executor.py` 几何采集均已存在，故按实际生成：来源真实运行 `t019-replay-source4`（真实 Chrome 无头 + 真实模型 `deepseek-flash[1m]`），N-01/N-02 PASS、N-03 FAIL、恰 1 项 P0 `data_loss`；`live/events.jsonl` 96 条事件含真实 `hit`/`focus`/`element_box`/`viewport` 且无 `thought`；不含 `browser/**`；脱敏扫描 0 命中；目录大小约 0.9 MB（39 个文件）。在空 `runs-dir` 服务下核对 `source:"replay"`、`POST retest` 返回 400 `replay_not_retestable`、`POST stop` 返回 404、`/report/<id>` 渲染正常；**实况回放页面显示受 F-01（live 资源 404）阻塞**。详见 `samples/replay-demo/README.md` 与 §7.4。 |
| 依赖 T-015 的剩余项 | **部分 BLOCKED（F-01）** | T-015 代码已合入 main，但本地 `tapjury/server` 对 `/live/assets/*` 的路由与 `web/live/live.html` 的引用不一致（F-01），导致 `/live/<id>` 页面脚本/样式 404；修复合入前 L01–L06 与实况回放展示无法通过，归 TJLead/TJWeb。 |

## 5. 各宿主独立交证表

基线状态一律“未实测/未验证”（T-017 未合入；`docs/hosts/*.md` 仍为旧 CLI 流程并明确标注尚未实测）。正式验收须在每个宿主独立实测并填写下表，**不得以其他宿主、手动 CLI 或可读 JSON 替代**。

| 宿主 | 基线状态 | 需记录字段 | 责任范围 |
| --- | --- | --- | --- |
| Codex | **未实测 / 未验证**（`docs/hosts/codex.md` 声明未实测；无 `--live`/Skill 新流程） | 宿主版本；触发方式（Skill 调用命令/对话）；`run_id`；首条可点击实况链接与发出时间；观看方式（内嵌同一页/浏览器入口/终端逐人状态）；停止操作与结果；报告链接与主要内容；单项复测的来源与对比 | TJBridge（Skill/宿主接入）；TJQA（独立实测与记录） |
| Claude Code | **未实测 / 未验证**（`docs/hosts/claude-code.md` 声明未实测） | 同上；附该宿主自己的对话和授权边界证据（首次响应链接先于结束、无图形环境读取、未授权不修复） | 同上 |
| DeepSeek Harness | **未实测 / 未验证**（`docs/hosts/deepseek-harness.md` 声明未实测） | 同上；附该宿主自己的对话与结构化结果导出（JSON/文本） | 同上 |

## 6. 交付材料清单（对应 `docs/product/upgrade/acceptance.md`）

- [ ] 候选 SHA、实际运行环境与版本（Chrome 版本/有头或无头、模型名、Python/Playwright）、可打开的本机官网（`/`）、控制台、各次实况或结束页、报告与对比入口；说明访问条件，不公开私密地址或密钥。
- [ ] 桌面与手机的真实截图，覆盖首页、连接/启动、三人及五人观看、问题证据与复测；至少含 1440×900、390×844，另检查 320 px 窄屏与 200% 放大；列明真实设备与仅布局预览的区别。
- [ ] 三人并发的连续实录及对应脱敏事件（`live/events.jsonl`）、落点核对（原始点/显示点/误差）、恢复连接、停止时刻、会话隔离与隐私检查记录。
- [ ] W / S / R / G 的实际 `run_id`、两种下载报告（`report.md`/`report.json`）、真实证据、宿主逐项状态、旧记录（`smoke2-buggy`）兼容结果、未完成项与恢复条件；所有缺口明确列出，不用静态设计稿抵作实机证据。
- [ ] `samples/` 下两个样例（`notes-app` A/B/C 与 `todo-app`）的自检记录：`uv run pytest tests/samples -q` 真实 Chrome 全绿（无跳过）；`samples/replay-demo/` 真实回放快照及脱敏核验。
- [ ] 三宿主（Codex / Claude Code / DeepSeek Harness）各自独立交证材料（见 §5）。

## 7. 基线初测记录（2026-12-22，**初测 / 非最终验收**）

> 范围：仅做当前基线（`646d406`）具备条件且安全、低成本的准备性检查；真实 Google Chrome 159.0.8154.113 无头（`TAPJURY_HEADLESS=1`）+ 真实模型 `deepseek-flash[1m]`。未修改任何生产代码；未运行完整 W/S/R 验收；未进行三宿主调用。输出与截图均位于 `.tapjury/t019/**`（gitignored）。命令中不含令牌或本机个人路径。

### 7.1 本地服务、官网与报告页（真实 Chrome 无头）

**命令**

```sh
TAPJURY_HEADLESS=1 uv run python -m tapjury.server --runs-dir .tapjury/runs --port 8790
# stdout: tapjury server listening on http://127.0.0.1:8790/
# 随后用 Playwright sync API 驱动真实 Chrome（channel="chrome"）打开页面并截图（脚本 .tapjury/t019/baseline_ui2.py）
```

**结果**

| 检查 | 结果 | 留证 |
| --- | --- | --- |
| 启动与 `/api/health` | 启动行 `tapjury server listening on http://127.0.0.1:8790/`；`{"ok": true, "version": "0.1.0", "runs_dir": ".tapjury/runs", "allow_remote": false}` | `.tapjury/t019/server-8790.log`、`.tapjury/t019/baseline_ui.json` |
| 官网 `/`（1440×900） | 标题“TapJury · 看 AI 用户亲手试用你的产品”；首屏可见网址输入、开始测试、人数 1–5、补充目标/排除、▷ 看一次真实回放、连接状态“本机执行器已连接 · v0.1.0”；回放标签“回放 / 可回放：本地笔记 B · t019-replay-source4”；**0 console error、0 pageerror、0 ≥400 响应** | `.tapjury/t019/site-1440x900.png`（110,795 字节） |
| 官网 `/`（390×844） | 同页面移动布局正常渲染；**0 console error、0 pageerror、0 ≥400 响应** | `.tapjury/t019/site-390x844.png`（63,410 字节） |
| 报告 `/report/t008-buggy`（1440×900 / 390×844） | 标题“本地笔记 B 报告 · TapJury”；首屏“先修 1 项 · 保存成功反馈后重启仍丢失修改”；优化清单显示 `P0 / 数据丢失 / I-01 · 保存成功反馈后重启仍丢失修改 / 待复测 / 1 名用户 · 1 个任务 · 1 次观察 / 查看证据 / 复测这一项`；页面 10 张 `/runs/t008-buggy/evidence/...png` 图片全部加载成功（含 N-03 `step-0011.png` 与 `step-0015.png`）；**0 console error、0 pageerror、0 ≥400 响应** | `.tapjury/t019/report-t008-buggy-1440x900.png`（142,117 字节）、`report-t008-buggy-390x844.png`（86,946 字节）、`.tapjury/t019/baseline_ui.json` |
| `/api/apps/capabilities` | `desktop: status="blocked", via="freefall"`（未安装 Freefall.app，缺实时输入后端与权限确认）；`android: status="not_verified", via="appium"`；`ios: status="not_verified", via="appium"` | `.tapjury/t019/baseline_ui.json` |

结论：官网与报告页在基线上可真实渲染、无 JS 错误、证据图可读；`tapjury serve` 子命令尚未合入，使用 `python -m tapjury.server` 等价启动。

### 7.2 待办样例与 `POST /api/analyze`（真实 Chrome + 真实模型）

**命令**

```sh
uv run python samples/todo-app/server.py --port 8766      # stdout: todo-app listening on http://127.0.0.1:8766/
# 服务 8790 以 TAPJURY_HEADLESS=1 启动后：
# POST http://127.0.0.1:8790/api/analyze  {"url":"http://127.0.0.1:8766/","user_count":3}
```

**结果**：HTTP **200**，耗时 **9.7 s**，`analysis_id = an-9e8677b4`；返回 JSON 保存于 `.tapjury/t019/analyze-todo.json`，分析结果落盘 `.tapjury/analyses/an-9e8677b4.json`。

- `target`：`{"name":"本地待办","entry":"http://127.0.0.1:8766/","version":"auto","platform":"web","environment":"local","seed_scheme":"none"}`；`plan_id="auto-8838083c"`；`safety={"environment":"local","allow_irreversible":false,"allow_remote":false,"redact":[]}`。
- `users`（3）：U1 小禾·新手、U2 阿迅·急性子、U3 小岚·回访者（固定品牌身份）。
- `must` 4 项：A-01 新增待办条目（P0，U1，检查点 `add.entry`/`add.submit`/`add.result`）；A-02 切换待办完成状态并核对统计（P0，U2，`toggle.check`/`toggle.count`/`toggle.uncheck`）；A-03 按全部/未完成/已完成筛选视图（P1，U2，`filter.unfinished`/`filter.finished`/`filter.all`）；A-04 通过搜索框查找待办（P1，U3，`search.type`/`search.result`/`search.clear`）。
- `explore` 2 项（`selected` 未进入必测）：A-05 编辑已有待办的文本内容（P1，U1，`edit.open`/`edit.save`/`edit.verify`）；A-06 刷新页面后先前变更仍可读到（P2，U3，`reload.after`/`reload.verify`）。
- 判据与可执行性核对：6 个 case 均有非空 `title/goal/preconditions`、`acceptance` 三个字段（pass_when/fail_when/blocked_when）与至少 2 个非空检查点；`goal` 未包含任何判据原文；未把“删除/支付/发信/发布”等不可逆操作列入功能（A-05/A-06 为编辑与刷新持久化探索）；前置条件引用真实观察到的页面状态（“共 3 项 · 未完成 2 项”“3 条待办”）。注：A-01/A-04 的 `acceptance` 描述中出现“清空输入框/清空关键词”字样，属对输入框或搜索框的正常描述，不是 UI 可点击元素名称，不触发执行器安全门（安全门只按最近观察元素名/值判定）。
- 结论：**仅输入网址即可为非笔记目标生成结构完整、可执行且与界面一致的计划**（A04/G 的准备条件成立）；初测未继续调用 `POST /api/runs` 实际运行（T-017 未合入、实况资源 404，见 F-01），正式验收需完成 G 的“至少一个可验证任务完成真实操作并取得可核验结论”。

### 7.3 `/live/<id>` 与实况资源基线检查（依赖 T-015 的实况帧）

- **HTTP 层**：`GET /live/t008-buggy`、`GET /live/t019-replay-source4`、`GET /live/does-not-exist` 均返回 `200 text/html; charset=utf-8`（5004 字节，`web/live/live.html`）；服务端同时提供 `/live/live.css`、`/live/live.js`（200）。
- **浏览器实测（真实 Chrome 无头，1440×900）**：打开 `/live/t008-buggy` 与 `/live/t019-replay-source4` 时，页面请求 `/live/assets/live.css` 与 `/live/assets/live.js` 均返回 **404**（`{"error":"not found","code":"not_found"}`），产生 2 条 console error；页面停留在静态骨架“实况 · 加载中… / 连接中… / 活跃 0 排队 0 正在规划”，`live_css_loaded=false`，无任何实况数据渲染。截图：`.tapjury/t019/live-t008-buggy-1440x900.png`、`.tapjury/t019/live-t019-replay-source4-1440x900.png`（36,122 字节）。
- **SSE 层**：`GET /api/runs/t019-replay-source4/events?since=0` 正常返回 `text/event-stream`，首事件 `id: 1\nevent: live\ndata: {"schema_version":1,"seq":1,"type":"run_started",...}`。
- **判定**：T-015 前端与 T-013 服务端路由集成缺陷（**F-01**，见 §7.6）：`web/live/live.html` 引用 `/live/assets/live.css|live.js`（与 `web/live/README.md`、契约 §4“GET /live/assets/* → 对应静态文件”一致），但 `tapjury/server/app.py` 把 `/live/assets/<name>` 映射到 `web/live/assets/<name>`（不存在），而静态文件实际位于 `web/live/<name>`。需由 TJLead/TJWeb 修复后重测；本任务不修改生产代码。因此 L01–L06 在基线仍为 BLOCKED。

### 7.4 `samples/replay-demo/` 生成与核对（真实运行快照）

- **依赖检查**：合并后基线 `646d406` 包含 `web/live/live.html`、`web/live/{live.css,live.js}` 与 `tapjury/web/executor.py` 的 `viewport`/`hit`/`focus`/`element_box` 几何采集 → 按任务书条件分支实际生成（不再是 BLOCKED）。
- **真实运行命令**（端口 8765 启动 `--mode buggy`；每组之间停掉并重启 server）：

  ```sh
  uv run python samples/notes-app/server.py --mode buggy --port 8765
  TAPJURY_HEADLESS=1 uv run tapjury run --plan samples/notes-app/plans/plan.buggy.json --run-id <id> --json
  ```

- **尝试记录（如实记录，未挑选伪造）**：
  - `t019-replay-source`：退出码 1，14 s；N-01 PASS、N-02 **BLOCKED**、N-03 FAIL（操作者在切换到《采购》后直接 `done`，未切回《行程》，缺 `return_to_trip`）。
  - `t019-replay-source2`：退出码 1，46 s；同上 N-02 BLOCKED（同一原因）。
  - `t019-replay-source3`：退出码 1，50 s；同上 N-02 BLOCKED（同一原因）。
  - `t019-replay-source4`：退出码 **1**，**26 s**（`2026-12-22T04:08:11Z → 04:08:37Z`）；**N-01 PASS、N-02 PASS、N-03 FAIL**，采用为回放快照来源。
  - 说明：前三次的 N-02 操作者模型在点击《采购》后依据侧栏预览判定“已确认”并 `done`，独立判定器正确判 **BLOCKED**（缺 `return_to_trip` 观察），不是判定器缺陷；模型输入在 T-008 与本次运行间一致（轨迹观察与元素表可比），属操作者模型行为波动/提前结束倾向（**F-02**，见 §7.6）。失败运行保留在 `.tapjury/runs/t019-replay-source{,2,3}` 供 TJCore/TJReview 查看，未进入样例快照。
- **来源运行 `t019-replay-source4` 核对**：
  - `run.json`：`run_id=t019-replay-source4`、`plan_id=notes-local-B`、`product={"name":"本地笔记","version":"B","platform":"web","entry":"http://127.0.0.1:8765/","environment":"local"}`、`status=completed`、`cases_planned/cases_run=["N-01","N-02","N-03"]`。
  - `report.json`：`counts={"must_total":3,"attempted":3,"conclusive":3,"pass":2,"fail":1,"blocked":0,"not_run":0}`；`issues` 恰 1 项 `I-01`（`priority=P0`、`category=data_loss`、`affected_cases=["N-03"]`、`affected_users=["U3"]`、`observation_count=1`、`evidence=["E12","E13","E14"]`）；`ux_findings` 2 条（`U-01`、`U-02`，不改变判定）；`scope.explore` 列 `E-01` 且 `selected=false`；`platform_support.web=tested_in_this_run`。
  - `verdicts.json`：N-01 PASS、N-02 PASS、N-03 FAIL（`issue.category=data_loss`）。
  - `live/events.jsonl`：96 条、`seq` 1–96 连续、首条 `run_started`、末条 `run_finished`、全部 `run_id=t019-replay-source4`；类型计数 `run_started 1 / case_started 3 / status 31 / observation 30 / action 27 / verdict 3 / run_finished 1`；**不含 `thought`**；10 次 `click` 全部 `ok=true` 且带真实 `hit` 与 `element_box`；7 次 `fill` 全部 `ok=true` 且带 `focus` 与 `element_box`；3 组真实 `close_app`/`open_app`（均 `ok=true`）；30 次 `observation` 中开放状态 `viewport={"width":1280,"height":800}`、关闭状态 `viewport=null`。
  - 快照复制：仅复制 `plan.json`、`run.json`、`verdicts.json`、`report.json`、`report.md`、`sessions/**`（3 个 case 的 `trace.jsonl` 与 `session.json`）、`evidence/**`（27 张 PNG，约 738 KB）、`live/events.jsonl` 至 `samples/replay-demo/`；**不含 `browser/**`**；39 个文件、约 896 KB；文本工件脱敏扫描（主目录绝对路径、系统临时目录前缀、邮箱、`sk-`、`Bearer`）**0 命中**；已写 `samples/replay-demo/README.md`（真实运行回放、合成数据、脱敏、非实时、来源 `run_id`、Chrome/模型、不可复测、用途）。
- **回放服务核对**（空 `runs-dir=.tapjury/t019/runs-empty`、模型/实况副本无关，端口 8791）：`GET /api/runs` 列出唯一条目 `source:"replay"`、`run_id=t019-replay-source4`、`has_live=true`、`has_report=true`、counts 2/1/0/0；`GET /api/runs/<id>` 返回 `live.last_seq=96`、`source:"replay"`；`GET /live/<id>`、`GET /live/<id>?replay=1`、`GET /report/<id>` 均 200；`GET /runs/<id>/report.json` 200；`POST /api/runs/<id>/retest` 返回 **400** `{"error":"回放快照不能发起复测","code":"replay_not_retestable"}`；`POST /api/runs/<id>/stop` 返回 **404** `run_not_found`。真实 Chrome 打开 `/report/t019-replay-source4`（1440×900）0 JS 错误，首屏“先修 1 项 · 《读书会》笔记保存后重启回退，修改丢失”、P0 数据丢失 I-01 与证据可读（`.tapjury/t019/replay-report-1440x900.png`）；官网 `/` 显示“可回放：本地笔记 B · t019-replay-source4”（`.tapjury/t019/replay-site-1440x900.png`）；`/live/<id>?replay=1` 同受 F-01 阻塞（`.tapjury/t019/replay-live-1440x900.png`）。
- **注意（F-03）**：若真实运行目录中同时存在同 `run_id` 的运行（如 `.tapjury/runs/t019-replay-source4`），`GET /api/runs` 按契约“同 id 时真实运行优先”显示为 `source:"run"`，且 `/retest`/`/stop` 会作用于真实运行目录；演示回放快照时应使用干净 `runs-dir` 或不保留同 id 的真实运行目录。

### 7.5 样例自检

| 命令 | 结果 |
| --- | --- |
| `uv run pytest tests/samples -q` | 见提交前实测记录（notes 28 项 + todo 新增项；真实 Chrome、无跳过；见 §7.7） |
| `TAPJURY_HEADLESS=1 uv run pytest -q` | 见 §7.7（全量计数如实记录，不把跳过当通过） |
| `uv run python samples/todo-app/server.py --port 0` | 首行 `todo-app listening on http://127.0.0.1:<port>/`；非法 `--port`/占用端口退出非 0（由 `test_todo_app.py` 断言） |

### 7.6 初测发现（不修改生产代码，交负责人）

| 编号 | 现象与证据 | 影响与建议 | 责任/建议回修 |
| --- | --- | --- | --- |
| F-01 | `/live/<id>`（真实运行、回放、旧运行及不存在 id）均 200 返回 `live.html`，但浏览器请求 `/live/assets/live.css`、`/live/assets/live.js` 返回 **404**；服务端实际在 `/live/live.css`、`/live/live.js` 提供文件。依据：`.tapjury/t019/live-*.png`、`.tapjury/t019/replay_ui.json`、`tapjury/server/app.py` 的 `_handle_static_get` `/live/assets/` 分支与 `web/live/live.html` 第 10/102 行引用。 | 实况页样式与脚本完全未加载，页面停在“实况 · 加载中…”静态骨架；L01–L07 与 `samples/replay-demo` 回放观看全部受阻。建议让 `/live/assets/<file>` 映射到 `web/live/<file>`（或统一为 `/live/<file>`），并补一条真实服务端静态资源测试；修复后重跑 `/live/<id>` 实机检查。 | TJLead（`tapjury/server/**`，契约 §4）与 TJWeb（`web/live/**`，其 README 约定 `/live/assets/live.css|live.js`） |
| F-02 | 真实模型 `deepseek-flash[1m]` 在 N-02 上 4 次真实运行中 3 次于切入《采购》后直接 `done`（未切回《行程》），被判 BLOCKED（`missing: return_to_trip`）；第 4 次成功切回并 PASS。证据：`.tapjury/runs/t019-replay-source{,2,3}` vs `source4` 的 `sessions/N-02/trace.jsonl`、`verdicts.json`。 | 判定器按判据正确降级 BLOCKED（非产品缺陷）；但 W 验收要求“N-01/N-02 PASS、N-03 FAIL”，操作者提前结束会导致 W 结果出现 BLOCKED，影响验收可重复性。建议 TJCore 评估在操作者提示中强化“目标要求的每项检查须在轨迹中可见完成（如切换后需回到原记录确认）”，或由 TJLead 在验收口径中明确是否允许此类 BLOCKED 重测；不得由 QA 改计划或硬编码结果。 | TJCore（操作者提示/行为）/ TJLead（验收口径） |
| F-03 | 同 `run_id` 的真实运行目录优先于回放快照目录：`GET /api/runs` 显示 `source:"run"`，`POST /retest` 会对真实运行目录生成新运行、`POST /stop` 写 `control.json`。基线初测中曾因在包含 `.tapjury/runs/t019-replay-source4` 的服务上调用该接口而触发（已清理该次临时运行与 `control.json`；`samples/replay-demo` 未受影响）。 | 契约 §4 明示“同 id 时真实运行优先”，属设计行为，但验证/演示回放时应使用不含同 id 真实运行的 `runs-dir`（如 `.tapjury/t019/runs-empty`），避免误把回放当真实运行或触发真实子进程。 | TJLead（文档/演示脚本说明）；TJQA（验收步骤按 §7.4 使用干净 `runs-dir`） |
| F-04 | 受控文档与样例中已无主目录绝对路径字面量；`docs/reviews/T-009-review.md`（第 31、49、50、153、154、156、160、181、217 行）与 `docs/reviews/T-009R-rereview.md`（第 49、126 行）仍含该前缀字面量（范围外）；`tests/samples/test_notes_app.py:854` 的脱敏断言以字符串字面量形式包含该前缀（非真实路径；按“不改断言”保留）。 | 受控文档（`docs/qa/**`、`samples/**`）已 0 命中；范围外残留交 TJLead/TJReview 处理；测试断言是否改写为拆分字面量由 TJLead 裁定（改写需在 T-005 约束外单独批准）。 | TJLead / TJReview（`docs/reviews/**`）；TJLead（测试字面量裁定） |
| F-05 | 基线未合入 T-017：`tapjury --help` 仅有 `run/retest/report/handle/stop/status`；`skills/tapjury/SKILL.md` 与 `docs/hosts/*.md` 仍为旧 CLI 流程并声明宿主未实测。 | S01–S03、三宿主实测、W 的官网完整启动链路与 `tapjury serve` 命令均待 T-017 合并后验收；当前基线以 `python -m tapjury.server` 等价启动。 | TJBridge（T-017）；TJQA（后续验收） |
| F-06 | 本工作树 `.tapjury/runs/` 不含旧 `smoke2-buggy` 运行目录（仅 `t008-*` 与本次 `t019-*`；仓库含 `tests/report/fixtures/smoke2_buggy` 测试 fixture）。 | R06 历史兼容需在正式验收前把原 `smoke2-buggy` 只读放到 `runs-dir` 或确认其可访问路径后按步骤核对；不得用测试 fixture 冒充原运行。 | TJQA（准备历史目录）/ TJReport（核对） |
| F-07 | `tests/cli/test_e2e_pending.py:23,28` 仍是以“待 T-004/T-006 合入后补跑”为由的 skip 占位（T-004/T-006 已合入 main）；全量 `pytest` 中这 2 项被跳过。 | 不影响离线/样例测试结果，但文案已过期且跳过项不构成实机证据；建议 TJBridge 按契约 §8 将 `tests/cli` 端到端占位改为 `TAPJURY_LIVE_TESTS=1` 门控的真实测试并更新文案。 | TJBridge（`tests/cli/**`） |

### 7.7 初测中的样例测试结果（如实记录，不把跳过当通过）

| 命令 | 实际结果 | 说明 |
| --- | --- | --- |
| `uv run pytest tests/samples -q` | `40 passed in 17.22s`（0 跳过） | 28 项 `test_notes_app.py`（真实 Chrome，三模式/seed/计划/服务端约定）+ 12 项新增 `test_todo_app.py`（默认/新增/编辑/切换-筛选-搜索/人类删除/seed/非法 seed×4/`WebExecutor` 安全门/服务端 CLI 约定） |
| `TAPJURY_HEADLESS=1 uv run pytest -q` | `443 passed, 4 skipped in 95.80s`；`-rs` 复跑：`443 passed, 4 skipped in 71.36s` | 跳过 4 项均不在 `tests/samples`、`tests/web`、`tests/report`、`tests/server`：`tests/cli/test_e2e_pending.py:23,28`（旧占位 skip，文案仍提 T-004/T-006 待合入——`tests/cli` 范围外，交 TJBridge 清理）与 `tests/core/test_live_smoke.py:20`、`tests/core/test_planner_live_smoke.py:62`（`TAPJURY_LIVE_TESTS=1` 门控的 live 烟测默认关闭）。`tests/web`（含 `test_live_page.py`、`test_web_executor.py`）、`tests/report`（含真实 Chrome 浏览器冒烟）、`tests/server`、`tests/samples` 均通过、无新增跳过。 |

## 8. 未完成项、阻塞与依赖清单

| 项 | 状态 | 阻塞原因 / 依赖 | 解阻后的动作 |
| --- | --- | --- | --- |
| `samples/replay-demo/` 快照 | **已完成（基线 646d406 已含 T-015）** | 无（快照与脱敏/几何/来源/不可复测核对均完成）；回放页面观看依赖 F-01 修复 | F-01 修复后用 `/live/t019-replay-source4?replay=1` 在真实 Chrome 核对回放徽标、三窗回放与证据；注意使用不含同 id 真实运行目录的 `runs-dir`（F-03） |
| W 完整 Web 链路（含官网提交、三窗实况、报告、退出码 1） | **BLOCKED / NOT_RUN（初测未运行）** | F-01 实况资源 404；F-02 操作者 N-02 提前结束的稳定性；T-017（`tapjury serve` 子命令与官网/CLI 完整集成）；正式验收须真实 Chrome+模型一次性完成并录屏 | 修复 F-01、合入 T-017、评估 F-02 后，在候选 SHA 上按 §3 W 执行并记录 `run_id`、录屏、报告与证据 |
| S Skill 对照（三宿主之一/全部） | **BLOCKED / 未实测** | T-017 未合入（无 `--live`、Skill 旧流程、宿主文档未更新）；F-01 | T-017 合入后在各宿主独立实测并填写 §5 表格（不得互相替代） |
| R 修复后单项复测（Web 入口与实况） | **部分（CLI 已由 T-008 验证）；Web 未实测** | 依赖 W 的真实 `run_id`；T-017（`retest --live`/Skill）；F-01 | W 完成后按 §3 R 执行，核对 `comparison`、分母 1、退出码 0 与原 W 哈希不变 |
| G 通用性完整运行 | **规划已初测；实际运行与报告未执行** | T-017（官网/`serve` 完整链路）；F-01（实况显示）；初测仅验证 `/api/analyze` 规划 | 在候选 SHA 上用 todo-app 仅输入网址完成 `/api/analyze → /api/runs → /live → /report`，至少一个任务取得可核验结论并留证 |
| 产品核对表 A01–A06 / L01–L07 / R01–R07 / S01–S03 / P01–P03 | **基线仅完成准备性初测** | 见 §4 各行“当前基线状态”；主要依赖 F-01、T-017、三宿主、真实设备（T-018 仅能力状态，无真机） | 在候选 SHA 上逐条执行并填写“正式验收结论”列与留证 |
| 三宿主独立交证（Codex / Claude Code / DeepSeek Harness） | **未实测 / 未验证** | T-017 未合入；无真实宿主调用记录 | T-017 后各宿主分别实测并记录宿主版本、触发方式、首条链接与时间、观看方式、停止、报告、复测 |
| 桌面 / Android / iOS | **未验证**（`desktop=blocked`、`android/ios=not_verified`） | 未安装 Freefall.app、无授权真机/Appium、无签名测试构建；T-018 仅提供能力状态接口 | 具备真实设备/权限后按 A06 逐项实测；不得以 Web/手机尺寸浏览器替代原生 App 实测 |
| `smoke2-buggy` 历史兼容（R06） | **NOT_RUN（本工作树无该运行目录）** | `.tapjury/runs/` 无 `smoke2-buggy`（见 F-06） | 正式验收前准备只读原运行目录并按 R06 核对（不得用测试 fixture 冒充） |
| m-08 范围外残留 | **待 TJLead/TJReview 处理** | `docs/reviews/T-009-review.md` 第 31、49、50、153、154、156、160、181、217 行；`docs/reviews/T-009R-rereview.md` 第 49、126 行含主目录绝对路径前缀字面量；`tests/samples/test_notes_app.py:854` 为脱敏断言字面量（按约束未改） | TJLead/TJReview 清理 `docs/reviews/**`；TJLead 裁定测试断言字面量是否改写 |

### 本轮 TJQA 已交付（基线初测准备）

- `samples/todo-app/`（非笔记本地 Web 样例：`server.py`、`static/{index.html,style.css,app.js}`、`README.md`）与 `tests/samples/test_todo_app.py`（真实 Chrome 测试 7 组 + 服务端 CLI 约定：默认 3 条与本地请求、新增/编辑/完成切换/筛选/搜索/人类删除、seed、`WebExecutor` 安全门 `safety-blocked`）。
- `samples/replay-demo/`（真实运行 `t019-replay-source4` 的脱敏工件快照 + `README.md`）。
- 受控文档 m-08 清理（`docs/qa/T-005-notes-sample.md`、`docs/qa/T-008-acceptance.md`、`samples/notes-app/acceptance.md`）与 `samples/notes-app/{README,acceptance}.md` 过期状态更新。
- 本文件（升级验收计划 + 基线初测记录）。
