# T-031 v2 独立验收记录（候选 `b65b32ab673af97a6f34d1b072cee85632915f94`）

## 0. 文档性质与边界

- 本文件是对 v2 候选 SHA 的独立黑盒验收记录：使用真实 Google Chrome 159.0.8154.113 无头模式（`TAPJURY_HEADLESS=1`）与真实 DeepSeek 凭据（仅由进程从环境注入、经页面安全输入框进入内存；**未记录任何值**；模型名 `deepseek-chat`），按任务书逐项真实验收。
- 所有真实运行按单次执行，如实记录退出码、计数、判定、证据与异常；发现缺陷只记录与回报，**未修改任何生产代码、样例、测试、根配置、既有 `docs/qa/*` 或其他角色文档**。
- 唯一入库改动：本文件 `docs/qa/T-031-v2-acceptance.md`。全部脚本、夹具、运行产物、日志、截图、录屏位于 `.tapjury/t031/**`（gitignored，不提交）。
- 文档不含任何令牌/密钥值、个人邮箱、本机主目录绝对路径或真实端点值；路径统一写作相对路径或 `.tapjury/...`。
- 本机无 Jev/TypeSafe 授权凭据、无 `codex`/`claude`/`dsh` 宿主可执行文件；相关项如实标 BLOCKED/未实测，不用替身或 CLI 冒充。

## 1. 候选、环境与运行约定

| 项 | 实测值 |
| --- | --- |
| 候选 SHA | `b65b32ab673af97a6f34d1b072cee85632915f94`（`git status` 干净；`git merge main` 输出 Already up to date；`git rev-parse HEAD` 一致） |
| 验收日期 | 2026-12-22（本地 15:57–16:33 UTC+8，UTC 07:57–08:33） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不 push） |
| 操作系统 | macOS 27.2.1（Darwin 27.2.0） |
| 运行时 | Python 3.12.15（`uv sync`）；Playwright（Python）1.66.1；pytest 9.2.0 |
| Chrome 与模式 | 真实 Google Chrome 159.0.8154.113；Playwright `channel="chrome"`, `headless=True`；`TAPJURY_HEADLESS=1` |
| 真实模型 | DeepSeek 模型 `deepseek-chat`（凭据由环境注入，未记录值） |
| 端口（仅回环，结束均已停止） | notes-app 8765（buggy→fixed→good 切换）；todo-app 8766；主服务 8790；内层自测 8791；旧运行只读 8792；样例缺失回退临时服务 8793；非安全上下文公网只读模拟 8794；`--public` 探针 8795；断线重连 TCP 代理 8796 |
| 运行目录 | `.tapjury/t031/runs`（主）、`runs-inner`（内层空）、`runs-legacy`（只读副本）、`runs-public`（公网探针 owner 夹具）、`analyses/`、`sessions/`、`secrets/` |
| 脚本/夹具/日志/截图/录屏 | `.tapjury/t031/{scripts,fixtures,logs,screens,recordings}`；截图 171 张，录屏 2 段 |
| 文档提交 SHA | 见 `git log -1 -- docs/qa/T-031-v2-acceptance.md`（文档不能包含自身提交哈希） |

**录屏/抽帧方法说明**：本机无 `ffmpeg`。使用 Playwright `record_video_dir` / `record_video_size`（Chrome 无头真实录制，原速、未剪辑未加速）产出 WebM；未做抽帧，画面核对使用录制期间同一时刻的 `page.screenshot` 序列（`screens/three-live-1440-t01..t40.png`、`screens/site-*.png`）与 `live/events.jsonl` 事件时间对照。录屏时长按脚本记录的内容起止时间与文件大小记录，未用外部工具二次转码。

## 2. 逐项结论表

### 2.1 官网视觉与交互（第 1 项）

| 子项 | 结论 | 一句话依据 / 证据 |
| --- | --- | --- |
| 首屏三尺寸（1440×900 / 1280×800 / 390×844） | **PASS** | 首帧/构建/定稿截图齐全；1280×800 不滚动可见完整标题（y 85–165）、网址条（221–325）与三窗（381–681 ≤ 800）；1440 三窗等宽左中右（x 72/508/944，y 417）；390 双行标题、主窗 Lin（16,477,358×238）+ 三缩略条可切换；`.tapjury/t031/screens/site-{1440,1280,390}-{0ms,820ms,build,final}.png`、`site-390-thumb-n01.png` |
| 3.1s 首屏分镜 | **PASS** | 0/300/820/1540/2180/2600/3100ms 采样：设计演示标记与跳过可见；三色指针错峰分工（选框→I 形键入“哪一步”→拉三窗→标尺/“对齐上沿”吸附→归位身份栏）；2820→3100ms 切到“样例回放 · 本地笔记 · 3 个独立浏览器”+“步骤快照”徽标；装饰层 `aria-hidden=true`、`pointer-events:none`；`site-story-*ms.png`、`logs/s1-site.json` |
| 跳过 / 重播搭建 / 重看样例 / 暂停 / 倍速 / 拖动 | **PASS** | 跳过立即定稿、重播重新构建再定稿；样例播放/暂停/继续、1×→2×→4×、scrub=900 切帧；`logs/s1-site.json` controls、`site-skip-1440.png` |
| `prefers-reduced-motion: reduce` | **PASS** | 首帧即定稿（`data-demo-state=sample`、装饰层隐藏、三窗 built、无自动播放、`sample-toggle=继续`、scrub 保持 0、scrollY 0）；滚动段 `state=done` 且 `playCount=0`；`site-reduced-1440.png` |
| 键盘可达与焦点可见 | **PASS** | 45 次 Tab 覆盖跳转链接、导航、模型设置、网址/人数/开始、范围、回放、样例控件、证据链接、问题展开、Skill 链接与页脚；所需入口全部可达，焦点环可见（outline 2px 或等值 box-shadow）；`logs/s1-site.json` keyboard、`site-keyboard-focus-1440.png` |
| 构建中输入让路 | **PASS** | 500ms 时聚焦网址框键入中文“中文输入测试”：装饰层立即隐藏、`data-demo-state=sample`、三窗定稿；焦点仍在 `url-input`，值完整且 `selectionStart=6`；无任何非 GET 请求（无 analyze/runs）；人数改 5 后副文案“计划让 5 名 AI 用户试用”，固定样例仍写“3 个独立浏览器”；`site-input-yield-1440.png` |
| 滚动三段 | **PASS** | `mouse.wheel` 滚轮未被劫持（350→700→1050→1400）；证据段进入视口时播放一次（`running→done, playCount=1`），回顶仍 1 不重播；快速跳到底 → `done, playCount=0`；证据两帧加载真实原图（step-0002/0014，naturalWidth 1280）、标注可隐藏、P0 展开且示例勾选禁用、复测方法可见；Skill 段“调用示意”与三宿主“尚未实测”声明；`site-evidence-1440.png`、`site-fix-expanded-1440.png`、`site-skill-1440.png`、`site-full-1440/390.png` |
| 固定样例与失败回退 | **PASS**（附 F-05） | 有 10 个访客运行后官网样例图/回放/报告入口仍全部指向 `t019-replay-source4`（`/runs/t019-replay-source4/...`、`/live/t019-replay-source4?replay=1`、`/report/t019-replay-source4`），`/api/runs` 含 replay 与 10 个 `source:"run"` 条目；“看真实回放”跳转带“回放”徽标的 `/live/t019-replay-source4?replay=1`；缺失 replay 目录的临时服务 8793 显示“样例暂不可用 · 重试”，表单仍可用（非法网址正常校验、合法网址进入模型门控、无 analyze 请求）；`site-1440-final-with-visitor-runs.png`、`site-sample-fallback*.png`、`logs/s1-fallback.json`、`logs/s5-fixed-sample-final.json` |
| 品牌原件指纹 | **PASS** | `shasum -a 256 -c docs/v2/brand-baseline.sha256`：favicon.svg、logo-mark.svg、logo-mark-dark.svg、logo.svg 全部 OK |
| 无外链 / 0 错误 | **PASS** | 全部页面请求 host 仅 `127.0.0.1:8790`（公网只读页仅合成域名 8794）；各页面 0 console error、0 pageerror、0 ≥400 |

### 2.2 模型设置与用户自带 Key（第 2 项）

| 子项 | 结论 | 一句话依据 / 证据 |
| --- | --- | --- |
| 面板三行与缺模型门控 | **PASS**（上下文行见 F-05） | 顶栏“模型设置”打开：执行器“可用 · 隔离 Chrome · 本机 · 可用并发未提供”、测试用户模型“待配置”、浏览器动作模型“未启用”（不索要 Jev Key，当前由 DeepSeek 决策文案）；缺模型点开始测试：不发送 analyze、不创建运行，保留网址 `http://127.0.0.1:8765/` 与 5 人，底部主按钮禁用并提示“请先验证并启用测试用户模型”，关闭后焦点回 `start-button`；但面板顶部上下文实际仅显示“返回网页测试”，未显示“· 已保留网址、目标和 5 人设置”（F-05）；`model-settings-initial-1440.png`、`model-settings-gate-1440.png`、`logs/s2-panel.json` |
| 测试连接：有效真实 DeepSeek | **PASS** | 面板 UI：已连接 · 耗时 1514 ms（输入框清空、待确认→使用）；`POST /api/models/test` 真实 Key + `deepseek-chat` → 200 `connected`，latency_ms 1437（另一次 514/326）；`logs/s2-models-test.json`、`logs/s2-panel.json`、`model-settings-connected-1440.png` |
| 测试连接：合成无效 Key | **PASS** | 脚本内生成的非真实无效 Key → 200 `auth_failed`（HTTP 401，上游回显仅星号尾 4 位），UI 显示“授权失败”与脱敏详情，耗时 2.2s/3169ms；`model-settings-auth-failed-1440.png`、`logs/s2-models-test.json` |
| 测试连接：缺 Key | **PASS** | UI 本地“缺配置”（不发请求、聚焦 Key 输入）；`/api/models/test` 缺 Key → 200 `missing_config`（0ms）；Jev 缺 Key 同样 `missing_config` |
| 限流/余额不足/超时/不兼容 | **PASS（单测证据）** | 非实机：`uv run pytest tests/core/test_models.py tests/cli/test_models_cli.py -q` → **68 passed**（覆盖 `test_test_connection_http_status_classification_and_sanitization`（401/403/402/429/408/504）、`test_test_connection_timeout`、`test_test_connection_incompatible_responses`、`test_test_connection_missing_config_and_invalid_kind`、重定向不跟随/密钥脱敏等）；`logs/pytest-models.log` |
| 本次会话使用 / 替换 / 断开 / 立即清除 / 全局清除 | **PASS** | 使用后“本次已配置 · deepseek-chat”+替换/断开/立即清除、顶栏“本次已就绪”、`isReady=true`、Key 输入清空；改模型或改 Key 后旧验证立即失效（待验证、使用按钮禁用）；断开→“已断开”且配置 null、重新连接需重验；立即清除→“已清除”且配置 null；全局清除同时清除 DeepSeek/Jev、取消 Jev 勾选；替换清空内存并聚焦 Key；`logs/s2-panel.json`、`model-settings-configured-1440.png`、`model-settings-cleared-1440.png` |
| 密钥卫生断言 | **PASS** | 输入/验证/使用/断开/清除/全局清除/最终态：`localStorage`、`sessionStorage`、`document.cookie`、URL/hash、所有 input 值（启用后）、页面 HTML、DOM 属性、body 文本、console 消息布尔比对全部 **false**（不含 Key 字面量）；服务端日志与全部日志无 Key；`logs/s2-panel.json` hygiene_*、`logs/s2-models-test.json`（contains_token=false） |
| 非安全上下文降级 | **PASS（真实非安全上下文）** | 8794 以 `TAPJURY_PUBLIC_ORIGIN=http://qa-local.test:8794` + `python -m tapjury.server --public` 启动，Chrome `--host-resolver-rules=MAP qa-local.test 127.0.0.1 --no-proxy-server` 打开 `http://qa-local.test:8794/`（`window.isSecureContext=false`）：顶栏与模型行“仅浏览样例”，面板显示只读提示，DeepSeek 模型/Key/测试/使用与 Jev 勾选全部 disabled，`isReady=false`、`getModelConfig=null`，点开始仅打开只读面板（无 analyze/models/test 请求）；固定样例回放可正常打开；`model-settings-readonly-8794.png`、`live-replay-public-8794.png`、`logs/s2-readonly.json` |
| BYOK 全链路 notes-app buggy | **PASS**（附 F-02；自动规划观察 O-1） | 官网面板配置真实 DeepSeek → “本次会话使用” → 仅填 `http://127.0.0.1:8765/`、3 人 → analyze（真实）→ 预览计划（3 must A-01/A-02/A-03 + 1 explore A-04；`byok-notes-plan-1440.png`）→ 确认 → `/live/r-20261222T081412Z-eb8e` → `/report/...`；counts 3/3/3，PASS 2 / FAIL 1（A-03 data_loss），issues 1 项 I-01 P0 data_loss（E06/E07），live 71 事件无 thought；`logs/s2-byok.json`、`byok-notes-live-*.png`、`byok-notes-report*.png` |
| BYOK 全链路 todo-app（非笔记） | **PASS**（附 F-02、O-2） | 仅填 `http://127.0.0.1:8766/`：analyze 10.23s（6 must A-01…A-06 + 1 explore；计划预览显示“执行位置：本地隔离 Chrome · 模型模式：DeepSeek”；`byok-todo-plan-1440.png`）→ 运行 18.22s → `r-20261222T081526Z-882b`；counts must 6 / attempted 6 / pass 5 / blocked 1（A-06 删除任务被 safety_blocked 拦截，未执行删除，正确记 BLOCKED、无虚假缺陷）；issues `[]`；报告/下载无“读书会/北门/东门/本地笔记/出门清单”；（`logs/s2-byok.json`） |
| 无静默换模型 | **PASS（调用层）/ 见 F-02（工件记录）** | 带合成无效 Key 的 `POST /api/analyze` → 503 `planner_blocked`（2.21s，上游 401），未悄悄改用环境凭据（`logs/s2-analyze-invalid-user-key.json`）；但 `run.json`/`report.json` 无 `model_mode`/`runtime`/模型字段，报告页仅显示“本地隔离 Chrome”，无法从工件审计实际模型（F-02） |
| `.tapjury/t031/secrets/` 用毕无残留 | **PASS** | 运行期间观测到 `r-20261222T081526Z-882b.json`（mode 0600）于 t=17.85s 出现、t=35.91s 删除；全部运行后目录为空（`logs/s2-byok.json` secrets_timeline、`logs/s5-scan.json`）；运行与 analyses 文本工件密钥字面量比对 0 命中 |
| Jev 真实连接/调用 | **BLOCKED / 未实测** | 本机无 Jev/TypeSafe 授权凭据：`/api/models/test` kind=jev 缺 Key → `missing_config`；面板勾选后显示独立 Key/模型/只读 endpoint 与“需验证”，不显示就绪、不静默降级；未发起真实 Jev 调用，未把 `snapshot.js` 复用说成已调用 Jev |

### 2.3 真实三窗、五窗调度与 good/buggy/fixed（第 3 项）

| 子项 | 结论 | 一句话依据 / 证据 |
| --- | --- | --- |
| ≥15s 真实三窗录屏 | **PASS** | `recordings/three-window-live-1440.webm`：9,164,491 bytes，1440×900，Chrome 无头原速连续录制，从运行开始（首链接 0.1s 后）至运行结束并完成聚焦/总览/轨迹操作（运行 101.36s，录制墙钟 105.39s，未剪辑未加速）；同步截图 40 帧 `three-live-1440-t01..t40.png`；`logs/s3-three.json` |
| run_id / 退出码 / 首链接 / epilogue | **PASS** | `TAPJURY_HEADLESS=1 uv run tapjury run --live --plan samples/notes-app/plans/plan.buggy.json --runs-dir .tapjury/t031/runs --json` → run `r-20261222T081728Z-7c08`，**退出码 1**；`run_id/live_url/report_url` 于 0.1s 输出；stderr 逐人进度无 thought；`run.json.status=completed`，08:17:28Z→08:19:07Z；`final_json` 为多行 JSON（日志已存全部 stdout/stderr 行） |
| 三窗同屏 / 左大右二 / 无探索窗 | **PASS** | 结束态布局 `data-layout=3`：N-01 (x16,y119,931×704) 左大，N-02 (x959,y119,465×346)、N-03 (x959,y477,465×346) 右二；窗 `data-case-id=[N-01,N-02,N-03]`，无 U4 探索窗；`three-live-1440-t*.png`、`three-live-end-1440.png` |
| 每窗 moves / ts_ms / 命中 | **PASS** | 108 条事件 `seq` 1–108 连续、`ts_ms` 0 缺失、`thought` 0；31 个 action（click 13 / fill 8 / close_app 3 / open_app 3 / press_key 1 / wait 1 / done 2），所有 click/fill 的 `moves` 9–13 点、t_ms 单调、终点与 `hit`/`focus` 一致（≤1.5px），`hit`/`focus`/`element_box` 为真实坐标（视口 1280×800）；`logs/s3-three.json` analysis.per_case |
| 双/三路重叠区间 | **PASS** | 三 case `case_started` 均 `ts_ms=1797927448362`（08:17:28.362Z）；verdict ts_ms：N-01 1797927476937、N-02 1797927476645、N-03 1797927547383；**三路重叠区间 08:17:28.362Z–08:17:56.645Z（28,283 ms）**，两两重叠均 28,283–28,575 ms |
| 切页（N-03 真实关闭/重开） | **PASS** | N-03 steps 3/9/14 `close_app` → observation `app_state=closed`、`viewport=null`、`screenshot=null`；steps 4/10/15 `open_app` → `app_state=open`、1280×800 新截图，读回旧内容“周六在东门集合”；`three-live-1440-t*.png` 中 t02 可见 N-03“应用已关闭/等待重新打开” |
| 聚焦 / 缩放 / 总览 / 390 手机 / 轨迹 | **PASS** | 结束态点击聚焦：`live-grid is-focused`、N-01 放大 1156×704、右二缩为 240×78 头部条；原尺寸按钮切换（`three-zoom-1440.png`）；总览恢复；390×844 主窗 + 三缩略条、切换用户（`three-live-390.png`、`three-live-390-switch.png`）；轨迹抽屉 22 条=N-01 事件（`three-trace-1440.png`） |
| 断线重连 | **PASS** | 本地 TCP 代理 8796→8790 承载 `/live/r-20261222T082004Z-fb51`（plan.reconnect N-01/N-02）：切断后 0.03s 内 chip 变“连接重试中 · 最后更新于 16:20:10”，恢复 3.79s 后回“实时”，EventSource 以 `?since=10` 重连（3 次同 since）；同 run_id、elapsed 续走、46 事件 seq 唯一无重复、不重启，2/2 PASS、退出码 0；2 条 `ERR_CONNECTION_RESET` 为断网预期；`reconnect-{before,offline,restored,ended}-1440.png`、`logs/s3-lifecycle.json` |
| 停止一人与全部 | **PASS** | plan.five 短运行 `r-20261222T082024Z-b8f7`（退出 2，12.11s）：首屏 5 窗 3 活跃 2 排队；点选 U2 点“停止高频用户”→ `POST /stop` 200、提示“已请求停止 高频用户”；再点“停止全部”→ `POST /stop` 200、control.json action=stop_all；`stop_reason=control:stop_case:N-02`（报告同时记录两种停止原因）；verdicts N-01/N-02/N-03 **BLOCKED**、N-04/N-05 **NOT_RUN**；counts 5/3/0/0/3/2；issues `[]`；N-02 的 fill 在动作前 `stopped before action`，此后无新 action/observation（`events_after_finished=0`）；报告保留停止记录与补测条件；`stop-{before,one,all,ended,report}-1440.png`、`logs/s3-lifecycle.json` |
| 滚动 | **未覆盖（如实记录）** | 执行器动作集（`tapjury/core/prompts.py` / `web/executor.py`）不含 `scroll` 动作；本候选全部运行 `scroll` 动作/坐标 0 次；未用高页面夹具另行验证目标页滚动，`live` 的 `scroll-ind` 渲染未实机触发（O-5） |
| 五窗调度 | **PASS** | `fixtures/plan.five.json`（`Plan.load` 通过：U1–U5、N-01…N-05 5 must + E-01 explore）→ `r-20261222T082111Z-6509`，退出 1，106.72s，首链接 0.67s；**并发峰值 3**；N-01/N-02/N-03 同秒 08:21:12 开始（ms 72027/72051/72055）；N-04 于 08:21:41（与 N-01 verdict 同 ms）开始、N-05 于 08:21:43（与 N-02 verdict 同 ms）开始；顶部“活跃 3 排队 2”持续至 ~25s，随后 2/2→3 排队并归零；5 窗首行 3（y119）+次行 2 居中（y477）；聚焦（`five-focus-1440.png`）/390 主窗+缩略条（`five-live-390.png`、`five-live-end-390.png`）；sessions/browser/evidence 各 5 套目录、首帧文本与 seed 一一对应（无串扰）；verdicts N-01 PASS、N-02 PASS、N-03 FAIL(P0)、N-04 PASS、N-05 FAIL(P0)；counts 5/5/5 pass3 fail2；issues I-01/I-02 P0 data_loss；175 事件 seq 连续、无 thought；`five-live-1440-t01..t32.png`、`five-live-end-1440.png`、`logs/s3-five.json` |
| 画面结论（W-B） | **PASS** | N-01 PASS、N-02 PASS、N-03 FAIL；恰 1 项 P0 `data_loss`（I-01）；退出码 1；两帧真实截图 step-0013（保存）与 step-0015（重开）；报告“变化”文字缺陷见 F-03 |
| good/buggy/fixed 对照与复测 | **PASS** | W-B 目录 543 文件 sha256 复测前后逐字节一致（`6ab7fb00…`）；切 fixed 后 `tapjury retest --run .tapjury/t031/runs/r-20261222T081728Z-7c08 --case N-03 --target-version C --entry http://127.0.0.1:8765/ --runs-dir .tapjury/t031/runs --run-id t031-retest-c --json` → **退出码 0**，12.23s，`retest_of={run_id:r-…-7c08, case_ids:[N-03], target_version_from:B}`，counts 1/1/1 PASS 1，`comparison[0].status="verified_resolved"`（FAIL→PASS、before E08–E14、after E01/E02/E03）；切 good 后 `run --live --plan samples/notes-app/plans/plan.good.json` → `r-20261222T082408Z-e847`，**退出码 0**，18.92s，3/3 PASS、`issues=[]`、`ux_findings=[]`、无 data_loss 误报、65 事件无 thought；主服务由 CLI 自启并保持运行（PID 30555，health 正常，stderr 打印“本地服务保持运行…如需停止请结束该 tapjury serve 进程”）；`logs/s3-goodfixed.json`、`good-live-*.png` |

### 2.4 自测、判定重判与旧两轮只读（第 4 项）

| 子项 | 结论 | 一句话依据 / 证据 |
| --- | --- | --- |
| 防递归设计（内层 8791） | **PASS** | 内层服务以 `env -u ANTHROPIC_* … tapjury serve --runs-dir .tapjury/t031/runs-inner --port 8791` 启动：`ps eww` 核对开发凭据环境变量全部缺席（`present_dev_keys=[]`）；空 runs-dir、`/api/runs` 仅公共回放；外层夹具 `plan.self.json` 三个只读 UI 任务均止于提交前 |
| 外层 3 用户自测 `t031-self` | **PASS** | `TAPJURY_HEADLESS=1 uv run tapjury run --plan .tapjury/t031/fixtures/plan.self.json --runs-dir .tapjury/t031/runs --run-id t031-self --json` → 退出 0，13.85s；UI-01/UI-02/UI-03 均 **PASS**（检查点 id 均为通用短名 `check`，证据引用合法），counts 3/3/3 PASS 3、issues `[]`；UI-01 实测填入 `http://127.0.0.1:8791/` 与 5 人后副文案“计划让 5 名 AI 用户试用”且未提交；UI-02 打开 App/移动端支持说明只读；UI-03 打开回放（带“回放”标识、t019-replay-source4）并打开样例报告；41 事件 seq 连续、无 thought；证据 E01–E09 |
| 内层零子任务 | **PASS** | 运行后 `.tapjury/t031/runs-inner/` 仍为空（无运行目录）；内层 `/api/runs` 仍仅 `t019-replay-source4`（replay）；`.tapjury/t031/analyses` 前后文件数 9→9、无新增；内层服务未产生任何分析/运行；`logs/s4-self.json` inner_before/inner_after |
| 判定重判单测 | **PASS（单测，非实机）** | `uv run pytest tests/core/test_verdict.py tests/core/test_verdict_rejudge.py tests/core/test_runner_review.py tests/core/test_models.py -q` → **71 passed**（含短名别名、错步号、遗漏检查点重判、重判失败仍 BLOCKED、停止/受阻复核等）；`logs/pytest-verdict.log` |
| 判定重判真实运行 `t031-rejudge` | **FAIL（阻断，见 F-01）** | 夹具 1 用户 1 must（R-01，`evidence_required=[real_probe, impossible_probe]`，后者要求“页面显示一个不存在的量子结算按钮”）→ `tapjury run --plan ... --runs-dir .tapjury/t031/runs --run-id t031-rejudge --json` **退出码 0**，13.63s；实际 **R-01 PASS**、counts 1/1/1 PASS 1、`missing=[]`、issues `[]`；判官把 `impossible_probe` 以 step 4 引用并自述“步骤0至5的全部界面观察中均未出现量子结算按钮，该检查点指向不存在的控件，无正面证据可引用”，严格校验只核对 id/step/summary 形式即通过；**期望 BLOCKED + missing 列出 impossible_probe**；无虚假缺陷（issues=[]）、`trace` 无重判调用痕迹；`logs/s4-self.json`、`runs/t031-rejudge/verdicts.json` |
| 旧两轮只读：`ui-audit-142711` | **PASS** | 副本打开 `/report/ui-audit-142711`：counts PASS0 FAIL0 BLOCKED3 NOT_RUN0，3 项均 BLOCKED 且 missing 明确为“check：缺少该检查点的证据引用”，issues 0（“本轮没有确认缺陷”）；`/live/ui-audit-142711`：3 窗、旧事件无 moves，仅 2 个可见光标静态标记（真实落点，700ms 位置不变），不捏造中间点；`legacy-ui-audit-142711-*.png`、`logs/s4-legacy.json` |
| 旧两轮只读：`ui-audit-142816` | **PASS** | `/report/ui-audit-142816`：3/3 PASS（UI-01/02/03），issues 0；`/live/ui-audit-142816?replay=1`：回放徽标与控件、3 窗、进度 4/44，可看；`legacy-ui-audit-142816-*.png` |
| 旧两轮只读：`smoke2-buggy` | **PASS** | `/report/smoke2-buggy`：counts PASS1 FAIL1 BLOCKED1 NOT_RUN0；N-02 在“需要补测”展示原因与补测建议、不包装成缺陷；N-03 关键帧“第 2 步 +05s 保存 → 第 3 步 +06s 关闭 → 第 4 步 +07s 重开”，变化“北门 → 东门”；I-01 保持 P1（未改 P0）；`/live/smoke2-buggy` 仅有“该运行没有实时事件记录（步骤快照）”面板，0 窗 0 光标 0 图；`legacy-smoke2-buggy-*.png` |
| 旧目录只读保护 | **PASS** | 复制到 `.tapjury/t031/runs-legacy`（1578 文件）；原目录复制前/后/验收结束三次 sha256 清单一致（`logs/legacy-orig-sha-{before,after,final}.txt`）；副本打开后哈希与复制后一致（`logs/legacy-copy-sha.txt`、`logs/s5-scan.json`） |

### 2.5 报告、复测、历史兼容、Skill、`--public` 隔离与脱敏（第 5 项）

| 子项 | 结论 | 一句话依据 / 证据 |
| --- | --- | --- |
| 报告模式/执行位置显示 | **FAIL（见 F-02）** | W-B、BYOK notes/todo、good、retest 报告页“实际模式与执行位置”均只显示“本地隔离 Chrome”，不显示“· DeepSeek”；`run.json`/`report.json` 无 `runtime`/`model_mode`/`execution_location`/模型字段；计划预览页显示正确（“执行位置：本地隔离 Chrome · 模型模式：DeepSeek”） |
| 四态计数与分母 | **PASS** | W-B：PASS 2 / FAIL 1 / BLOCKED 0 / NOT_RUN 0（合计 3=must_total），参与用户 3/3、功能已验证 3/3、案例已验证 2/3、已尝试 3/3；`report-wb-1440.png`、`report-wb-full-1440.png`、`logs/s5-report.json` |
| P0–P2 清单与筛选 | **PASS** | 优先级 chips“全部 1 / P0 1 / P1 0 / P2 0”；选 P1/P2 显示“当前筛选下没有问题。清除筛选可回到原列表。”；复测状态筛选（待复测/仍失败/已验证解决/修复效果未确认）可用并显示空态；展开 I-01 显示用户影响/预期/实际/修复目标/建议/触发条件/复测方式/签名/关联 U3·N-03/证据引用；`report-wb-issue-expanded-1440.png`、`report-wb-filter-empty-1440.png` |
| 两帧对照 | **部分 FAIL（见 F-03）** | 两帧真实截图加载正常（第 13 步+42s E11 保存 `step-0013.png` / 第 15 步+46s E12 重开 `step-0015.png`，桌面并排 x138/729、手机上下 x30，无坏图），摘要含“北门/东门”；但自动“变化”标签错误显示为“周六在北门集合 → 已保存”，未显示“北门 → 东门”，且时间线缺第 14 步关闭并显示“旧运行缺少完整关闭步骤事件…”提示（本运行 trace 真实含 step 14 close_app） |
| 勾选/撤销不改判定 | **PASS** | 勾选 I-01 → `POST /handle` 后仅 `handled.json`、`report.json`、`report.md` 变化（`- [x]`），`handled=true`、`status=open`、N-03 仍 FAIL、counts 不变、证据/会话/事件/计划/运行/判定文件哈希完全一致；撤销 → `- [ ]`、`handled=false`，核心文件仍一致；`report-wb-handled-1440.png`、`logs/s5-report.json` |
| 单项复测入口与对比页/历史 | **PASS** | 报告页含“复测这一项”入口与对话框；`t031-retest-c` 报告：1/1 PASS、issues `[]`、复测对比卡“已修复（已验证解决）verified_resolved / 原结果 FAIL → 本轮 PASS / 原报告证据 E08–E14 / 本轮证据 E01–E03 / 原问题 I-01 / 未复测任务 N-01、N-02 保留原结果 PASS”；W-B 报告“复测历史”卡列出 t031-retest-c 及查看报告/回放/返回链接；原 W-B 仍 FAIL；桌面/手机 390 截图 `report-retest-1440.png`、`report-retest-390.png`、`report-wb-retests-1440.png`、`report-wb-390.png` |
| CLI live（首屏/进度/退出码） | **PASS** | 首链接：three 0.1s、five 0.67s、good 0.2s、reconnect 0.39s、stop 0.23s（均远早于结束）；逐人进度只含 case_started/status/verdict，无 thought；退出码：good 0、W-B/five 1、stop/reconnect-stopped 2、用法/参数错误 3（`serve --public`）、无 4 |
| 三宿主真实会话 | **BLOCKED / 未实测** | 本机无 `codex`/`claude`/`dsh` 可执行文件；`skills/tapjury/SKILL.md` 与 `docs/hosts/{codex,claude-code,deepseek-harness}.md` 均含“未实测”声明、启动即给实况链接与 run_id、停止方式、报告/复测入口、未授权不修复；未用 CLI 冒充宿主验收 |
| `--public` 会话与隔离 | **PASS**（附 F-07） | 8795（`python -m tapjury.server --public` + `TAPJURY_PUBLIC_ORIGIN=https://tap.example.test` + 合成会话密钥）：A/B 各自获得 `tj_session`（`HttpOnly; SameSite=Lax; Secure`，值不同）；`/api/runs` A 见 owner 夹具运行+replay、B 仅 replay；B 访问 A 的 `/api/runs/<id>`、`/events`、`/report`、`/runs/<id>/run.json|report.json|evidence/*`、`POST stop/handle/retest` 全部 **404**（不泄露存在性）；A 均可访问（events SSE 重放+closed）；`/api/runs/<id>/retests` 跨会话返回 200 `{"retests":[]}`（F-07）；`/live/<id>`、`/report/<id>` 仅返回静态 HTML 壳 200（无数据）；owner 夹具运行目录探测前后哈希一致；`logs/s5-public.json` |
| `--public` replay 公开只读 | **PASS** | A/B 均可 GET `t019-replay-source4` 详情/报告/`/runs/.../report.json`/events 文件/SSE（含 live+closed）；`POST retest` → 400 `replay_not_retestable`；`POST stop` → 404 `run_not_found` |
| `--public` 公网目标校验 | **FAIL（见 F-04）** | 15 个目标中 14 个被快速拒绝（`127.0.0.1`、`localhost`、`10.0.0.1`、`192.168.1.1`、`172.16.0.1`、`169.254.169.254`、`[::1]`、`0.0.0.0`、`[::ffff:127.0.0.1]`、`198.18.0.1`、userinfo 回环 → 400 `target_not_allowed`；`file://`/`ftp://`/`javascript:` → 400 `invalid_url`）；**但 `http://100.64.0.1/` 未被拒绝**（无 400，客户端 8s 超时），服务端已进入 auto_plan（未产出分析/运行文件）；`_is_public_ip` 对 100.64.0.1、100.100.100.200、`::ffff:100.64.0.1` 返回 True（100.64.0.0/10 为 CGNAT 非公网单播）；`logs/s5-public.json`、`logs/s5-ip-validation.json` |
| `--public` HTTPS 门与 Host/Origin 守卫 | **PASS** | 缺 `X-Forwarded-Proto: https`：`/api/models/test`、`/api/analyze`、`/api/runs`、`/api/runs/<id>/retest` 均 403 `https_required`；带 https 的 models/test 缺 Key → 200 `missing_config`；非白名单 Host → 403 `forbidden_host`；非白名单 Origin → 403 `forbidden_origin`；跨站 Sec-Fetch-Site → 403 `forbidden_site`；非 JSON → 415 `unsupported_media_type` |
| 子进程无开发凭据 env | **PASS（单测+代码；公网目标实跑未做）** | `uv run pytest tests/server -q` → **23 passed**（`test_public_target_validation_and_child_env` 验证 public 子进程移除开发凭据与 `TAPJURY_MODEL_CONFIG_FILE`/`EPHEMERAL` 处理、`test_public_mode_sessions_isolation_and_https` 覆盖会话/隔离/https）；代码核对 `tapjury/server/app.py:_child_env()`；**未实跑公网目标**（未授权外部目标），不以单测冒充实跑 |
| `tapjury serve --public` 偏差 | **FAIL（Minor，见 F-08）** | `uv run tapjury serve --public --port 8797 --runs-dir .tapjury/t031/runs-public-cli` → **退出码 3**，stderr `tapjury: unrecognized arguments: --public`；`tapjury serve` 子命令未暴露 `--public`（仅 `python -m tapjury.server --public` 可用），与契约 §4/T-026 注记“`tapjury serve --public`”不一致；`logs/s5-public.json` cli |
| 脱敏/隔离扫描 | **PASS（产品工件 0 真实命中；QA 日志残留见 O-11）** | 产品范围 186 个文本文件（runs/legacy/public/inner/analyses/secrets 排除 `browser/**` 与二进制 + serve/样例日志）：令牌字面量布尔比对 0、授权头前缀 0、令牌前缀 0、邮箱 0、用户主目录前缀 0、其它系统目录前缀 0；仅 `logs/serve-public.log` 含 1 处 Python 标准库回溯路径（主目录前缀，见 O-11）；QA 脚本/日志范围 71 文件：合成无效 Key 字面量仅出现在 4 个 QA 脚本（任务书要求脚本内生成）、绝对路径仅出现在测试框架/CLI 输出日志（O-11），全部范围真实令牌比对 0；`secrets/` 空；全部运行 `live/events.jsonl` thought 0；W-B 跨用户 seed 无串扰（N-01/N-02/N-03 仅见己方资料）；截图抽样未见模型思考原文；`logs/s5-scan.json` |
| 全量回归 pytest | **FAIL（1 例，见 F-06）** | `TAPJURY_HEADLESS=1 uv run pytest -q` → **1 failed, 710 passed, 5 skipped in 415.26s**；失败 `tests/cli/test_model_settings_browser.py::test_mobile_390_fullscreen_focus_trap_and_long_model_wrap`（“本次会话使用”后按 Escape 面板未隐藏，焦点在表单隐藏后落到 body，panel 级 keydown 未收到）；同文件单独运行 11 passed（52.57s），该用例单跑复测 1 passed（3.00s）→ 间歇性焦点/可访问性缺陷；`logs/pytest-full.log`、`pytest-ms-browser.log`、`pytest-ms-browser-rerun.log` |

## 3. 实测记录要点（可复核命令/产物）

### 3.1 三个视口与首屏分镜关键状态

- 视口请求 host 仅 `127.0.0.1:8790`（每视口 18 个请求），0 console/page error、0 ≥400（`logs/s1-site.json`）。
- 首屏静止几何：1440 标题 (120,101,1200×88)、表单 (328,253,784×108)、三窗 (72/508/944, 417, 424×336)；1280 标题 (92,85,1096×80)、表单 (272,221,736×104)、三窗 (52/448/844, 381, 384×300)，底边 681 < 800；390 标题两行 (y77–165)、表单 (16,239,358×154)、主窗 N-03 (16,477,358×238)、三缩略条。
- 分镜实际采样：0ms（94ms 实测）设计演示/装饰层隐藏=false/3 指针；300ms 选框出现；820ms 选框+I 形+橙笔点；1540ms 键入文本“哪一步”、首两窗 built、标尺/对齐线显示；2180ms 三窗 built、标尺/对齐线撤；2600ms 三指针归位身份栏（transform 与身份栏对齐）；3100ms（实测 3205ms）`data-demo-state=sample`、装饰层隐藏、样例自动播放。
- 键盘：Tab 顺序含 skip-link→品牌→导航 5 项→模型设置→网址→人数→开始→范围→回放→跳过/重播/重看/暂停/拖动/倍速/完整回放→三“查看全图”→看两张截图→标注→原图→展开→样例实况→样例报告→复测→复测方法→返回输入→页脚。

### 3.2 模型设置与 BYOK 数据

- `POST /api/models/test`：有效 `deepseek-chat` → `connected`（1437ms / 514ms / 326ms）；合成无效 → `auth_failed`（HTTP 401，3169ms，消息仅星号尾 4 位）；缺 Key → `missing_config`（0ms）；kind=jev 缺 Key → `missing_config`。UI 实测：有效 1514ms、无效 2.2s、缺 Key 本地即时。`logs/s2-models-test.json`、`logs/s2-panel.json`。
- BYOK notes `r-20261222T081412Z-eb8e`：`run.json` 08:14:12Z→08:14:30Z；counts 3/3/3 pass2 fail1；issues I-01 P0 data_loss“已保存笔记在重新打开后消失”（affected A-03/U3，evidence E06/E07）；verdicts A-01 PASS、A-02 PASS、A-03 FAIL；live 71 事件无 thought；工件密钥扫描 12 文件 0 命中；报告页 runtime=“本地隔离 Chrome”。
- BYOK todo `r-20261222T081526Z-882b`：analyze 10.23s；计划 6 must（A-01 新增并核对统计、A-02 切换完成状态、A-03 筛选、A-04 搜索、A-05 编辑、A-06 删除并核对统计）+1 explore（A-07）；运行 18.22s；A-06 在 step 2 被 `safety_blocked` 拦截（删除未执行），正确判 BLOCKED，issues `[]`；报告正文 5 个笔记示例词均为 False；live 86 事件无 thought；secrets 文件 0600 于 t=17.85–35.91s 存在后删除。
- `POST /api/analyze` 带合成无效用户 Key → 503 `planner_blocked`（2.21s），未回落环境凭据。

### 3.3 真实三窗 `r-20261222T081728Z-7c08` 每窗对照表

三路重叠区间：`08:17:28.362Z → 08:17:56.645Z`（28,283 ms）；全程 108 事件（run_started 1 / case_started 3 / observation 34 / status 35 / action 31 / verdict 3 / run_finished 1），`seq` 1–108 连续，`ts_ms` 无缺失，`thought` 0。视口 1280×800。

| 录屏/运行时间段 | 运行 / 案例 / 用户 | seq / ts_ms 范围 | 移动与命中目标 | 实际画面反馈 / 证据 |
| --- | --- | --- | --- | --- |
| 运行 00:00–00:28（录屏 0–30s 段） | `r-20261222T081728Z-7c08` / N-01 / U1 新手 | seq 2–75；case_started `1797927448362` → verdict `1797927476937`（PASS）；动作 seq 11/23/32/41/47/62 | 5 个动作各 11–13 个 moves，t_ms 单调、终点与坐标一致：点击「新建笔记」hit(264,192)、「标题」fill focus(800,145)、「正文」fill focus(800,367.5625)、「保存」hit(486,567.125)、「出门清单…」hit(264,256.5)；done | 画面真实显示空列表→输入《出门清单》/“带钥匙、雨伞和水杯”→保存“已保存”→列表项→重读；`three-live-1440-t01..t40.png`、`evidence/N-01/step-0000..0006.png`；PASS |
| 运行 00:00–00:28（录屏 0–30s 段） | 同上 / N-02 / U2 高频用户 | seq 3–71；→ verdict `1797927476645`（PASS）；动作 seq 14/29/38/50/56/64 | 5 个动作各 9–13 moves：正文 fill focus(800,367.5625) 两次、保存 hit(486,567.125)、点击「采购 茶叶」hit(264,329.5)、点击「行程 周六去灵隐」hit(264,256.5)；done | 画面显示《行程》周五→周六去西湖→周六去灵隐→切《采购》仍“茶叶”→切回行程最新；`evidence/N-02/step-0000..0006.png`；PASS |
| 运行 00:00–01:39（录屏 0–105s 全程） | 同上 / N-03 / U3 回访者 | seq 4–107；→ verdict `1797927547383`（FAIL）；动作 seq 17/20/26/35/44/53/59/68/72/76/79/82/85/88/91/94/97/100/104 | 11 个 click/fill 各 11–13 moves、终点一致：正文 focus(800,367.5625)、保存 hit(486,567.125)、条目 hit(264,256.5)、标题 hit(800,145)；close_app steps 3/9/14、open_app 4/10/15（无 moves）；press_key Enter step 17、wait step 8 | 三次“保存（北门）→关闭→重开读回东门”；t02 截图为“应用已关闭/等待重新打开”；FAIL P0 data_loss（I-01，证据 E08/E09/E10/E11/E12/E14）；`evidence/N-03/step-0000..0020.png` |

### 3.4 五窗、good/fixed、断线、停止摘要

- 五窗 `r-20261222T082111Z-6509`：并发时间线 1→2→3（08:21:12.027/.051/.055）→ N-01 verdict 时 2→3（N-04 同 ms 进入）→ N-02 verdict 时 2→3（N-05 同 ms 进入）→ 依次降为 0；峰值 3；顶部状态在 t01–t07（2.9–22.9s）保持“活跃 3 排队 2”；N-03 轨迹中确有一次 operator `blocked` 但判定仍 FAIL（已有真实失败证据）；N-04 PASS、N-05 FAIL。种子首帧：N-01 空列表、N-02《行程》《采购》、N-03《读书会》、N-04 三条资料、N-05《读书会》；`logs/s3-five.json`。
- 固定复测 `t031-retest-c`（运行 12.23s，退出 0）：`comparison[0]` 完整字段见 `logs/s3-goodfixed.json`；W-B 543 文件哈希前后一致。
- good `r-20261222T082408Z-e847`（退出 0，18.92s）：N-01/N-02/N-03 全 PASS，`issues=[]`，`data_loss` 字样 0，65 事件无 thought；自启 `tapjury serve` 保持运行并复用于后续报告/复测检查。
- 断线 `r-20261222T082004Z-fb51`：`reconnect_urls=[since=0, since=10 ×3]`；`artifacts.seq_ok=true, unique_seq=46`。
- 停止 `r-20261222T082024Z-b8f7`：`control.json={action:stop_all, case_id:null, requested_at:08:20:29Z, source:web}`；`run.json.stop_reason=control:stop_case:N-02`；停止请求同秒之后无新 action/observation；报告“需要补测”逐项列出 N-01/N-02/N-03 BLOCKED 缺失检查点与补测建议、N-04/N-05 NOT_RUN。

### 3.5 报告与历史

- W-B 报告：`#report-runtime` = “本地隔离 Chrome”；覆盖“参与用户 3/3 功能已验证 3/3 案例已验证 3/3 已尝试 3/3 通过 2/3”；四态 2/1/0/0；I-01 展开含影响/预期/实际/修复目标/建议/触发条件/复测方式/证据引用 E08–E14/关联 U3·N-03；勾选/撤销不变性哈希见 `logs/s5-report.json`。
- 关键帧缺陷复现：`logs/s5-report.json` `wb_initial.frameBlocks[0]` 含“变化 周六在北门集合 → 已保存”及“旧运行缺少完整关闭步骤事件…”提示；同文件 grep “北门 → 东门” 为 false。
- 旧运行：`ui-audit-142711` 报告 3 BLOCKED + missing “check：缺少该检查点的证据引用”、live 2 个静态光标（无 moves、700ms 静止）；`ui-audit-142816` 3 PASS、live replay 4/44；`smoke2-buggy` P1/PASS1/FAIL1/BLOCKED1/NOT_RUN0、第 2/3/4 步、北门→东门、live 步骤快照 0 窗。

## 4. 发现的问题 / 缺陷（只记录，未修改代码）

| 编号 | 现象与复现证据 | 影响 | 严重度 | 建议回修模块 |
| --- | --- | --- | --- | --- |
| **F-01** | **不可观察检查点被判 PASS（阻断）**：`runs/t031-rejudge`（命令见 §2.4）R-01 的 `evidence_required` 含 `impossible_probe`（要求显示不存在的量子结算按钮），实际 verdict **PASS**、`missing=[]`、退出码 0；判官自述“该检查点指向不存在的控件，无正面证据可引用”却被 `finalize_verdict`/`evidence_reference_problems` 视为合法（只校验 id、观察步号、非空 summary）。期望 BLOCKED + missing 列出 `impossible_probe`、issue=null。见 `runs/t031-rejudge/verdicts.json`、`report.json`、`logs/s4-self.json`。 | 无法观察/不存在的检查点可被“负面自述”补成 PASS，判定“不放宽”的硬规则失效，报告可能虚假通过。 | **Blocker** | TJCore（`tapjury/core/verdict.py`、`runner.py` 判官/重判提示与校验：不可满足/负面证据应记缺失并降级 BLOCKED） |
| **F-02** | **报告/实况/工件未记录/显示实际模型模式**：BYOK notes `r-…-eb8e`、todo `r-…-882b`、W-B、good、retest 的报告页“实际模式与执行位置”均仅显示“本地隔离 Chrome”；`run.json`/`report.json` 无 `runtime`/`model_mode`/`execution_location`/`model`/`provider` 字段（服务端仅把 `model_mode` 写入用毕即删的 secrets 文件）；实况页无模式/执行位置显示。计划预览页正确显示“模型模式：DeepSeek”。见 `logs/s2-byok.json`（report_has_model_fields 全 false）、`logs/s5-report.json`、`report-wb-1440.png`。 | 无法从工件/报告核验“已发生调用使用哪个模型/动作模式”，不满足 v2“计划页、实况详情和报告均显示实际模式与执行位置、按发生过调用区分”的要求，也不利于审计“不静默换模型”。 | **Major** | TJCore/TJLead（runner 将实际 planner/operator/judge 模型与动作模式写入 run/report）+ TJReport/TJWeb（报告/实况显示） |
| **F-03** | **报告关键帧“变化”标签错误且丢失关闭步骤**：W-B `r-…-7c08` 报告关键帧两图正确（step-0013 保存 E11、step-0015 重开 E12），但“变化”显示“周六在北门集合 → 已保存”而非“北门 → 东门”；时间线只显示“第 13 步 +42s 保存 → 第 15 步 +46s 重开”，缺第 14 步真实 `close_app`，并显示“旧运行缺少完整关闭步骤事件…”（本运行 trace 含 step 14 关闭/open step 15）。原因：证据对照优先取报告证据摘要，`deriveDifference` 按引号顺序配对，把保存摘要中的“周六在北门集合”与重开摘要中的“已保存”配成差异；未用 trace 关闭步骤。见 `logs/s5-report.json` `wb_initial.frameBlocks`、`report-wb-full-1440.png`。 | 用户首先看到的“变化”文案误导（“已保存”不是重开后的内容），验收要求的“北门 → 东门”两帧对照未正确呈现；关闭步骤信息丢失。 | **Major** | TJReport（`web/report/report.js` 帧配对与差异提取，保留 trace 关闭步骤） |
| **F-04** | **公网模式目标校验放行 CGNAT 100.64.0.0/10 及映射形式**：`POST /api/analyze`（`--public`，https 头、合法 Host/Origin/会话）对 `http://100.64.0.1/` 未返回 400（客户端 8s 超时；服务端已进入 auto_plan，未产出分析/运行文件）；直接调用 `_is_public_ip`：`100.64.0.1`、`100.100.100.200`（云元数据常见地址）、`::ffff:100.64.0.1` 均返回 True；原因 `_is_public_ip` 仅排除 private/loopback/link-local/reserved/multicast/unspecified，而 Python 中 100.64.0.0/10 这些属性均为 False（`is_global=False`）。见 `logs/s5-public.json` targets、`logs/s5-ip-validation.json`。 | 公网模式可被引导访问 CGNAT/共享地址段（含部分云厂商元数据地址），违反契约“仅公网单播、拒绝保留段”的 SSRF 边界。 | **Major** | TJLead（`tapjury/server/app.py:_is_public_ip` 改为拒绝 `not ip.is_global` 并展开 IPv4-mapped IPv6） |
| **F-05** | **模型设置顶部返回上下文丢失保留信息**：缺模型点“开始测试”后，面板顶部上下文实际只显示“返回网页测试”，未显示“· 已保留网址、目标和 5 人设置”（`model-settings-gate-1440.png`）；原因是 `web/site/site.js` 以字符串传 `context`，而 `web/site/model-settings.js` 的 `renderContext` 仅接受对象 `context`；表单值实际保留、状态行也写明“已保留网址、目标和 5 人设置”。非安全只读页同样只显示“返回网页测试”。 | 面板顶部返回上下文缺项，与产品文档示例不一致；不影响已填值与门控。 | Minor | TJBridge/TJReport（`site.js` 传对象或 `model-settings.js` 兼容字符串） |
| **F-06** | **全量 pytest 1 例失败（焦点丢失导致 Escape 不关闭模型面板）**：`test_mobile_390_fullscreen_focus_trap_and_long_model_wrap` 在完整套件中失败（`page.keyboard.press("Escape")` 后面板保持可见）；单独运行文件 11 passed、单用例复测 1 passed；根因指向“本次会话使用”后表单隐藏使焦点落到 body，Escape 仅绑定在 panel keydown。见 `logs/pytest-full.log`、`logs/pytest-ms-browser-rerun.log`。 | 间歇性键盘可访问性缺陷（移动端 390 会话启用后 Escape 可能不关闭面板），并使全量回归并非全绿。 | Minor | TJBridge（`web/site/model-settings.js` 隐藏表单后恢复焦点或 document 级 Escape） |
| **F-07** | **公网模式 `/api/runs/<id>/retests` 不校验归属/存在性**：B 会话访问 A 的 `r-…-fb51` 返回 200 `{"retests":[]}`（未知 id 亦同）；实现逐条按 owner 过滤子运行，未泄露内容，但与契约“跨会话一律 404”措辞不一致；`/live/<id>`、`/report/<id>` 对任意安全 id 返回 200 静态壳（无数据）。见 `logs/s5-public.json` matrix。 | 边界响应不一致（无数据泄露），自动化依赖 404 语义时可能误判。 | Minor | TJLead（`_get_retests` 与壳路由加入存在性/归属判断或文档澄清） |
| **F-08** | **`tapjury serve --public` 不支持**：`uv run tapjury serve --public …` 退出码 3，stderr `tapjury: unrecognized arguments: --public`；仅 `python -m tapjury.server --public` 可用（本次 8794/8795 实测）。契约 §4/T-026 注记写“`tapjury serve --public` 启用公网模式”。见 `logs/s5-public.json` cli。 | 按契约命令启动公网模式失败，部署/文档易误导。 | Minor | TJBridge/TJLead（`tapjury/cli.py` serve 子命令增加 `--public` 透传） |

## 5. 观察项（非缺陷 / 环境 / 模型波动 / 范围）

- **O-1 自动规划质量（notes buggy BYOK）**：自动计划生成 3 must（新建保存/连续编辑/回访读取）+1 explore，A-03 因 buggy 持久化失败被判 FAIL P0 data_loss；与固定计划（N-03 关闭重开）覆盖路径不同但结论真实，属自动规划覆盖差异而非缺陷。
- **O-2 自动规划质量（todo）**：自动计划 6 must 中包含“删除待办 A-06”，操作者在点击前被执行器 safety_blocked 拦截、未执行删除，判定正确记 BLOCKED（无虚假缺陷、无 FAIL），符合安全边界；建议规划提示避免为只读/授权范围生成删除任务（规划质量观察）。
- **O-3 模型行为波动**：W-B 的 N-03 在多次保存-重开读回旧内容后继续操作到 20 步上限（步 19 blocked 自述，步 20 末次点击），使单次运行达 ~99s；判定仍依据真实轨迹 FAIL，非缺陷。BYOK todo A-06 被操作者自阻后判定为 BLOCKED（与 T-021 F-01 相反，表现正确）。
- **O-4 连接探测波动**：`s2_panel.py` 曾有一次重跑在等待 `connected` 25s 处超时中止（未落盘中间状态），随后重跑在 1514ms 内完成；三次 API 直测 1437/514/326ms，未复现；视为网络/供应商波动。
- **O-5 滚动覆盖**：`prompts.py`/`web/executor.py` 无 `scroll` 动作；全部运行 `scroll` 动作/几何 0，`live.js` 的 `scroll-ind` 未实机触发；目标页滚动未覆盖。
- **O-6 Jev**：无凭据，仅核对未启用/不索要 Key/需验证/不静默降级文案与 `missing_config`；真实 Jev 未调用。
- **O-7 三宿主**：无 `codex`/`claude`/`dsh` 可执行文件；仅核对 `SKILL.md` 与三份 `docs/hosts/*.md` 文案关键字（未实测声明、实况链接/run_id、停止、报告/复测、未授权不修复）。
- **O-8 公网目标实跑**：未对任何外部域名发起真实运行；仅本地/私网/元数据/非法 scheme 拒绝探针与单测 `tests/server` 23 passed。
- **O-9 `--json` 输出形态**：`tapjury run --json`（非 live 与 live）stdout 为多行缩进 JSON，实时信息在 stderr；本次三次解析“最后一行”的脚本未直接得到对象，但 stdout/stderr 全量已保存，不影响结论。
- **O-10 运行耗时**：W-B/five 因 N-03/N-05 模型步数较多分别 101s/107s；均为真实模型行为，非超时或重试。
- **O-11 扫描残留（非产品数据泄漏）**：产品范围唯一命中为 `logs/serve-public.log` 中 Python 标准库回溯的主目录路径（由 F-04 探测中客户端 8s 超时断开触发未捕获 `ConnectionResetError`）；QA 范围命中为：4 个 QA 脚本中的合成无效 Key 字面量（任务书指定脚本内生成、非真实）、pytest/Playwright/CLI 输出捕获日志中的本机绝对路径（含 Playwright 视频文件名 `page@…webm` 被邮箱正则误报）、扫描脚本自身用于匹配的模式字面量；全部范围真实令牌字面量比对 **0**。
- **O-12 内层 analyses 目录共享**：内层 `runs-dir=.tapjury/t031/runs-inner` 的上级目录与主服务相同（`.tapjury/t031`），`analyses/` 实际共享；本次通过前后文件清单核对无新增（9→9），并在文档与日志中注明；`runs-inner` 本身保持空。
- **O-13 非安全上下文访问方法**：Chrome 对合成域名默认走系统代理导致 `ERR_HTTP_RESPONSE_CODE_FAILURE`，加 `--no-proxy-server` 后真实打开 `http://qa-local.test:8794/`（`isSecureContext=false`），非页面内模拟。
- **O-14 报告关键帧配对选择**：W-B 证据有 3 次保存/重开循环，报告选了第 3 次（step 13/15）；图片与摘要准确，但见 F-03 的差异文字与关闭步骤问题。
- **O-15 停止测试第二次提示**：脚本抓取 `#notice` 时条件命中旧提示，第二条 `POST /stop` 200 与 `control.json action=stop_all`、结束态 5 窗停止/未测结果已核实；UI 文本“已请求停止全部”未单独截取。
- **O-16 W-B 首次运行日志中的 `analyses`**：`s2_byok.py` 首次尝试在写日志前因报告 `cases[].evidence` 字段类型（字符串/对象混用）汇总报错中止；未重复 notes 真实运行（保持单次），改用已落盘的 `r-…-eb8e` 运行重新打开实况/报告页核验（只读页面，不新建运行）。
- **O-17 原有全量回归期望**：任务书预期“约 711 passed, 5 skipped”，实际 710 passed / 1 failed / 5 skipped（F-06）。
- **O-18 独立复核未覆盖子项**：`still_failing`/`unverified` 复测对比未另行构造；200% 浏览器缩放未单独量测；截图未做 OCR（仅人工抽查关键截图未见模型思考，文本工件 thought 全 0）。

## 6. 未测 / 边界 / 阻塞项与恢复条件

| 项 | 状态 | 原因 / 恢复条件 |
| --- | --- | --- |
| Jev Ultrafast 真实连接与动作调用 | **BLOCKED / 未实测** | 本机无 Jev/TypeSafe 授权凭据；有凭据后在面板单独验证并在隔离运行中核对动作选择/目标定位与执行器复核证据。 |
| Codex / Claude Code / DeepSeek Harness 真实宿主会话 | **BLOCKED / 未实测** | 本机无对应宿主命令/会话；在各自宿主安装 `SKILL.md` 后记录触发、首条实况链接与 run_id、停止、报告、复测，不互相替代。 |
| `--public` 公网目标真实运行 | **NOT_RUN** | 未授权访问外部公网目标；仅做本地/私网/元数据/非法 scheme 拒绝探针与 `tests/server` 单测；恢复条件：获授权的测试公网目标与 HTTPS 代理环境。 |
| 滚动坐标事件与 live `scroll-ind` | **未覆盖** | 执行器无 `scroll` 动作；如后续支持 `scroll` 动作，用高页面夹具验证滚动后画面/事件与实况定位。 |
| `still_failing` / `unverified` 复测对比 | **未构造** | 本轮只构造已验证修复（fixed）路径；需分别用未修复/阻断版本复测。 |
| 桌面 App / Android / iOS 真机 | **未实测** | 本机无 Freefall.app/Appium/真机；不属于本次 v2 变更核心路径，未用网页结果冒充。 |
| 浏览器 200% 缩放重排 | **未单独量测** | 已测 1440/1280/390 与键盘；200% 重排可按设计验收单另行补测。 |
| `--allow-remote` 本地非回环授权路径 | **未测** | 本机模式仅验证回环目标与默认关闭；公网边界由 8795 探针覆盖。 |

## 7. 截图 / 录屏 / 运行 / 脚本清单（`.tapjury/t031/**`）

- **运行**（`runs/`）：`r-20261222T081412Z-eb8e`（BYOK notes）、`r-20261222T081526Z-882b`（BYOK todo）、`r-20261222T081728Z-7c08`（W-B 三窗）、`r-20261222T082004Z-fb51`（断线重连）、`r-20261222T082024Z-b8f7`（停止）、`r-20261222T082111Z-6509`（五窗）、`r-20261222T082408Z-e847`（good）、`t031-retest-c`（fixed 复测）、`t031-self`（自测）、`t031-rejudge`（重判）；`runs-legacy/{ui-audit-142711,ui-audit-142816,smoke2-buggy}`；`runs-public/r-20261222T082004Z-fb51`（owner 夹具副本，排除 browser）；`runs-inner/` 空；`secrets/` 空；`analyses/` 为各次分析与计划。
- **录屏**（`recordings/`）：`site-flow-1440.webm`（5,443,939 bytes，1440×900，首屏→证据/清单/Skill→快速到底→回顶，内容 0–19.04s）、`three-window-live-1440.webm`（9,164,491 bytes，1440×900，真实三窗全程 101.36s 运行+交互，墙钟 105.39s）。
- **截图**（`screens/`，171 张）：官网 `site-{1440,1280,390}-{0ms,820ms,build,final}.png`、`site-story-*ms.png`、`site-{skip,reduced,keyboard-focus,input-yield,sample-scrubbed,fast-scroll-bottom,full-1440,full-390}.png`、`site-evidence-{running-1440,1440,390}.png`、`site-fix-expanded-{1440,390}.png`、`site-skill-{1440,390}.png`、`site-sample-fallback*.png`、`site-1440-final-with-visitor-runs.png`、`live-replay-from-site-1440.png`、`live-replay-public-8794.png`；模型设置 `model-settings-{initial,gate,missing-key,auth-failed,connected,configured,cleared,jev-form}-1440.png`、`model-settings-readonly-{8794,gate-8794}.png`；BYOK `byok-{notes,todo}-{plan,live-mid,live-end,report,report-full}-1440.png`；三窗 `three-live-1440-t01..t40.png`、`three-live-390(-switch).png`、`three-live-end-1440.png`、`three-focus/zoom/overview/trace-1440.png`；五窗 `five-live-1440-t01..t32.png`、`five-live-390(-switch).png`、`five-focus-1440.png`、`five-live-end-{1440,390}.png`；生命周期 `reconnect-*.png`、`stop-*.png`、`good-live-{mid,end}-1440.png`；报告 `report-wb-{1440,full-1440,issue-expanded-1440,filter-empty-1440,handled-1440,retests-1440,390}.png`、`report-retest-{1440,full-1440,390}.png`；旧运行 `legacy-{ui-audit-142711,ui-audit-142816,smoke2-buggy}-{report,live,live-replay}-1440.png`。
- **脚本**（`scripts/`）：`common.py`、`s1_site.py`、`s1_video.py`、`s1_scroll_detail.py`、`s1_fallback.py`、`s2_panel.py`、`s2_readonly.py`、`s2_byok.py`、`s2_byok_finish.py`、`s3_three.py`、`s3_lifecycle.py`、`s3_five.py`、`s3_goodfixed.py`、`s4_self.py`、`s4_legacy.py`、`s5_public_probe.py`、`s5_report.py`、`s5_scan.py`、`make_fixtures.py`。
- **夹具**（`fixtures/`）：`plan.five.json`、`plan.reconnect.json`、`plan.self.json`、`plan.rejudge.json`（均经 `Plan.load` 校验，未改 `samples/**`）。
- **日志**（`logs/`）：`s1-site.json`、`s1-video.json`、`s1-scroll-detail.json`、`s1-fallback.json`、`s2-panel.json`、`s2-models-test.json`、`s2-readonly.json`、`s2-byok.json`、`s2-analyze-invalid-user-key.json`、`s3-three.json`、`s3-lifecycle.json`、`s3-five.json`、`s3-goodfixed.json`、`s4-self.json`、`s4-legacy.json`、`s5-report.json`、`s5-public.json`、`s5-ip-validation.json`、`s5-fixed-sample-final.json`、`s5-scan.json`、`pytest-*.log`、`legacy-*-sha*.txt`、各服务/子进程日志。
- **清理确认**：全部自启服务（notes-app 8765、todo 8766、主/内层/旧运行/临时/公网 8790–8795 及代理 8796）已停止，端口无监听；`runs-legacy` 与原目录三次哈希一致；`.tapjury/**` 未入库。

## 8. 结论

**候选 `b65b32ab673af97a6f34d1b072cee85632915f94` 的 v2 验收结论：不通过，需回修后复验。**

- **阻断项（Blocker）**：**F-01** —— 重判/检查点校验未拦截不可观察检查点，`t031-rejudge` 的 `impossible_probe` 被负面自述补成 PASS（期望 BLOCKED 且 `missing` 列出 `impossible_probe`）。按任务书“若实际被误判 PASS/FAIL，记录为缺陷（阻断）”，此项阻断验收。
- **重要缺陷（Major，建议同批回修并复验）**：F-02（报告/实况/工件未记录与显示实际模型模式，“本地隔离 Chrome · DeepSeek”缺失）、F-03（W-B 报告关键帧“变化”误写为“周六在北门集合 → 已保存”、未显示“北门 → 东门”且丢失关闭步骤提示错误）、F-04（`--public` 放行 100.64.0.0/10 CGNAT 及 IPv4-mapped 形式）。
- **次要缺陷（Minor）**：F-05（模型设置返回上下文缺“已保留…”）、F-06（全量 pytest 间歇 1 例 Escape/焦点失败）、F-07（`/api/runs/<id>/retests` 跨会话 200 空列表）、F-08（`tapjury serve --public` 参数未透传）。
- **已通过的主干**：官网三视口视觉与 3.1s 分镜/滚动/减弱动效/键盘/输入让路/固定样例与回退、品牌指纹、模型设置三行与连接/启用/断开/清除/密钥卫生/非安全上下文降级、BYOK notes 与 todo 真实全链路及 secrets 清理、真实三窗 ≥15s 录屏与 moves/ts_ms/重叠/切页/聚焦/缩放/390/重连/停止、五窗 3+2 调度与隔离、good/buggy/fixed 与 `verified_resolved` 复测及原运行不变、自测（外层 3/3 PASS、内层零子任务）、旧两轮只读兼容、报告勾选不变性与复测历史、CLI live 时序与退出码、`--public` 会话/隔离/HTTPS 门/目标拒绝（除 F-04）/replay 只读、脱敏扫描（产品真实令牌与个人信息 0 命中）。
- **非阻断未测项**：Jev 真实调用（无凭据，BLOCKED）、三宿主真实会话（无宿主，BLOCKED）、公网目标实跑（未授权外部目标，NOT_RUN）、滚动坐标事件（执行器无 scroll 动作）、`still_failing`/`unverified` 复测对比、真机/Freefall。
- **复验建议**：修复 F-01 后重跑 `fixtures/plan.rejudge.json`（期望 BLOCKED + missing 含 `impossible_probe`、退出码 2）与重判单测；修复 F-02/F-03 后重看 W-B 与 BYOK 报告的模式显示、两帧“北门 → 东门”与关闭步骤；修复 F-04 后重跑 100.64.0.0/10 与 `::ffff:` 目标探针；F-05–F-08 可按排期回修并在全量 pytest 中确认绿。
