# T-047 最终候选针对性复验记录（候选 `7a2c0010fb7bd8775f3a37f3fcc62d2cceac312a`）

## 0. 文档性质与边界

- 本文件是对最终候选 SHA 的独立黑盒复验记录，聚焦 TJReview T-032R 复审（`docs/reviews/T-032R-rereview.md`）回修项 **N-01..N-11**（含 N-05/N-06/N-07/N-08/N-09/N-11 与文档项 N-10/N-13 同步核对）的逐项实测与回归冒烟。
- 使用真实 Google Chrome（`channel="chrome"`、无头、`TAPJURY_HEADLESS=1`）与真实 DeepSeek 模型 `deepseek-chat`（凭据仅由进程环境注入，**未打印、未写入任何文件/日志/截图**；文档与 `.tapjury/t047/**` 经真实令牌字面量扫描命中 0）。Jev 真实调用与三宿主真实会话仍如实标为 BLOCKED（本机无凭据/宿主），未用替身冒充。
- 唯一入库改动：本文件 `docs/qa/T-047-final-reacceptance.md`。全部脚本、日志、截图与运行产物位于 `.tapjury/t047/**`（gitignored，不提交）。未修改任何生产代码、样例或测试，未推送。
- 所有真实运行按单次执行，如实记录退出码、耗时、判定与异常；发现缺陷只记录，不自行修复（本次未发现新增缺陷）。

## 1. 候选、环境与运行约定

| 项 | 实测值 |
| --- | --- |
| 候选 SHA | `7a2c0010fb7bd8775f3a37f3fcc62d2cceac312a`（`git rev-parse HEAD` 与 `main` 一致；`git status` 干净；`git merge --ff-only main` 输出 `Already up to date.`） |
| 工作树 / 分支 | `~/orca/workspaces/TapJury/tjqa`，分支 `role/tjqa`（本地提交，不推送） |
| 复验日期 | 2026-12-22（本地 18:40–18:50 UTC+8 左右） |
| 运行时 | Python 3.12.15（`uv`）；pytest 9.2.0；Playwright（Python）真实 Chrome 无头 |
| 真实模型 | DeepSeek `deepseek-chat`（凭据由环境注入、未记录；N-01 真实重判运行 `model_mode="deepseek"`，报告“本地隔离 Chrome · DeepSeek”） |
| 服务端口（仅回环，结束均已停止） | notes-app good/buggy 8765；本地主服务 8790；`--public` 探针随机端口（`--port 0`，58006）；探针结束确认 8765/8790/公开端口均无监听 |
| 产物 | `.tapjury/t047/{scripts,logs,screens,runs,tmp,fixtures}`；文档提交 SHA 见 `git log -1 -- docs/qa/T-047-final-reacceptance.md` |

## 2. 逐项结论表

| 编号 / 项 | 结论 | 证据与复现 |
| --- | --- | --- |
| **1. 全量 pytest** | **PASS** | `TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → **`836 passed, 5 skipped in 207.28s (0:03:27)`**，`EXIT=0`；日志 `.tapjury/t047/logs/pytest-full.log`。5 项 skip 与 T-042/T-032R 一致且理由如实：`tests/cli/test_e2e_pending.py`×2、`tests/core/test_live_smoke.py`、`tests/core/test_planner_live_smoke.py`（`TAPJURY_LIVE_TESTS=1` 门控）与 `tests/web/test_jev.py` 真实 Jev 缺凭据；显式 `-rs` 见 `.tapjury/t047/logs/pytest-related-skip-reasons.log`（`55 passed, 5 skipped in 24.21s`）。 |
| **2. N-01（Major）** | **PASS** | ① 真实重跑 `fixtures/plan.rejudge.json`（notes-app `--mode good`，真实 Chrome + 真实 DeepSeek）：`TAPJURY_HEADLESS=1 TAPJURY_LLM_MODEL=deepseek-chat uv run tapjury run --plan .tapjury/t047/fixtures/plan.rejudge.json --runs-dir .tapjury/t047/runs --run-id t047-rejudge --json` → **退出码 2**、8.53s；R-01 **BLOCKED**，`missing=["impossible_probe：轨迹各步（0–5）的可观察界面文本与元素清单中均未出现“量子结算”相关按钮，该条件不存在且无法观察，无法为其引用正面证据。"]`，`issue=null`，counts `must_total 1 / attempted 1 / conclusive 0 / pass 0 / fail 0 / blocked 1 / not_run 0`，`issues=[]`、`ux_findings=[]`；证据仅引用 real_probe step 4/5。`.tapjury/t047/logs/rejudge.json`、`.tapjury/t047/runs/t047-rejudge/{verdicts.json,report.json,report.md}`。② 本地探针 `.tapjury/t047/scripts/probe_verdict.py`（python 调 `finalize_verdict`，observable steps `{0,1,2}`）：条件“页面显示一个不存在的量子结算按钮”+ 复审 6 条改写 summary（“界面未渲染出量子结算按钮，该检查点无法满足。”/“The quantum checkout button was absent from every screenshot and could not be located.”/“该按钮在轨迹中不可见。”/“没有正面观察。”/“无法提供有效证据，检查点未满足。”/“页面中缺席该控件。”）→ **6/6 BLOCKED**、`evidence_reference_problems` 均非空、missing 均含 `impossible_probe`、`issue=None`（命中“无法满足/absent/不可见/没有正面观察/无法提供有效证据/缺席”）。③ 3 条缺失型条件+合法正面 summary（“点击保存后不应出现错误”+“点击保存后页面未出现报错，正常返回列表。”；“提交后不弹出错误提示”+“提交后没有弹出错误提示，表单正常提交。”；“点击后界面不崩溃且显示成功提示”+“点击后界面未崩溃，并显示‘保存成功’提示。”）→ **3/3 PASS**、`problems=[]`、`missing=[]`、证据保留（未因校验降级）；正面控制样本亦 PASS。`.tapjury/t047/logs/verdict-probe.json`（`checks` 全 true）。 |
| **3. N-02** | **PASS** | 服务端真实方法/HTTP 探针 `.tapjury/t047/scripts/probe_server_inproc.py`（`TapJuryServer(public_mode=True)`，回环真实 HTTP，HTTPS 头/签名 Cookie）：① `register_pending` 后写 completed `run.json`、不 GET 详情 → `count_active_runs()==0` 且 `pending_entry` 清空；② `queued_ts` 超时（> `TAPJURY_PUBLIC_PENDING_TIMEOUT=30`）→ `count_active_runs()==0` 且 pending 清空；③ running 目录+同名 pending → **计数 1**（不双计），目录转 completed 后 → 0；④ 正常 public 流：POST `/api/runs` 后**不轮询详情**（spawn 桩写入 completed run 目录），再次 POST `/api/runs` → **202**（非 429 `too_many_runs`），随后同 owner `POST /api/runs/<owned>/retest` → **202** 且 spawn 被调用（`.tapjury/t047/logs/server-inproc-probe.json` 的 `n02` 与 `checks`）。`tests/server/test_server.py` 的 `test_public_governance_pending_rate_retest_self_target_steps_and_cleanup` 在全量 pytest 中通过。 |
| **4. N-03** | **PASS** | ① **真实 `--public` 子进程探针** `.tapjury/t047/scripts/probe_public_real.py`（`tapjury serve --public --port 0`，`TAPJURY_PUBLIC_RATE_LIMIT=2`、`TAPJURY_PUBLIC_MAX_ANALYZE=1`，HTTPS 头/签名会话）：`/api/models/test` 同 IP 无 Cookie/轮换 Cookie 连续 3 次 → **200 `missing_config`、200、429 `rate_limited`**；限流后继续轮换 Cookie 仍 **429 `rate_limited`**；换 `X-Real-IP` → **200**。`/api/analyze` 同 IP 无/轮换 Cookie 3 次 → **503 `planner_blocked`、503、429 `rate_limited`**；继续轮换 Cookie → 429；换 IP → 503（未限流）。说明：真实子进程设 `TAPJURY_CHROME_PATH=/nonexistent/t047-no-chrome`，使真实 `/api/analyze` 在进入 Chrome/外部目标前快速 fail-closed；限流发生在 planner 之前，故 429 序列为真实服务器行为，全程无外网请求。② **`/api/analyze` 并发上限**：同一真实 `TapJuryServer`/Handler 以回环 HTTP 探针，仅将 `planner.auto_plan` 替换为受控阻塞桩（避免访问真实公网目标）：首请求持槽进入 planner 时 `_active_analyzes==1`，第二个 analyze（不同 IP/会话）→ **429 `too_many_analyze`**；释放后首请求 200、`_active_analyzes==0`，第三个 analyze → 200；另 `/api/analyze` 限流 200、200、429 + 轮换 Cookie 429 + 换 IP 200。③ **`_rate` 不无限增长**：连续 2500 组新 session+IP（5000 键）后键数 4098，增至 3000 组（6000 键）仍为 **4098**（上限 4096 + 单次调用 2 键的瞬态）；将事件时间戳置为过期后新请求触发清理，`_rate` 降至 **2** 键。证据 `.tapjury/t047/logs/public-real-probe.json`（`n03`）、`.tapjury/t047/logs/server-inproc-probe.json`（`n03`）。 |
| **5. N-04** | **PASS** | 真实 `--public` 子进程探针（`TAPJURY_PUBLIC_ORIGIN=https://8.8.8.8`，真实签名会话，自有已完成 run + `sessions/<id>.json`）：① `POST /api/runs/<owned>/retest` 带 `entry="https://8.8.8.8/"` → **400 `target_not_allowed`**，`error="不能以 TapJury 公共服务自身为目标（防递归自测）"`；② 原计划 `safety.allowed_origins=["https://8.8.8.8"]`（target 为非自身公网 IP）且不提供 entry → **400 `target_not_allowed`**，同一防递归错误；两次请求前后 `runs/logs/analyses/secrets` 目录快照完全一致（**未 spawn**、未写 secrets/plan/run）。`.tapjury/t047/logs/public-real-probe.json`（`n04`、`checks.n04_entry_self_400_no_spawn`）。`tests/server/test_server.py` 对应回修测试在全量 pytest 中通过。 |
| **6. N-08** | **PASS** | 以环境 `TAPJURY_PUBLIC_MAX_STEPS=5` 构造真实 `ServerConfig`，经真实 HTTP Handler 调用真实 `spawn_plan_run`/`spawn_retest_run`（仅将最底层 `_spawn` 替换为 argv 记录器）：`POST /api/runs` 不带 `max_steps` → **202**，捕获 argv 含 `--max-steps 5`（`has_max_steps_5=true`）；显式 `max_steps=6` → **400 `invalid_max_steps`** 且未 spawn；显式 `max_steps=5` → 202 且 argv 含 `--max-steps 5`；`/retest` 省略 `max_steps` → 202 且 argv 含 `--max-steps 5`。真实 `--public` 子进程另验证显式 `max_steps=6` → **400 `invalid_max_steps`**（“公网模式 max_steps 上限为 5”），无新文件生成。证据 `.tapjury/t047/logs/server-inproc-probe.json`（`n08`）、`.tapjury/t047/logs/public-real-probe.json`（`n08`）。 |
| **7. N-09** | **PASS** | ① **spawn 失败**：将 `spawn_plan_run` 替换为抛 `RuntimeError` 后 `POST /api/runs` → **500 `spawn_failed`**；前后 `analyses/r-*.plan.json` 与 `secrets/r-*.json` 列表完全一致（**无孤儿 plan/secret**），pending 为空。② **TTL 清理**（`TAPJURY_PUBLIC_RUN_TTL_HOURS=0.1`）：过期 `logs/*.log`、`analyses/r-*.plan.json`、过期 completed run 目录、超宽限（>cutoff-3600s）的 running 目录、过期 secrets/sessions 均被删除；**宽限期内 running 目录保留**、fresh 日志/plan/run 保留（`removed_run_dirs=2`）。③ **真实 `--public` 启动清理**：预置过期日志、过期 `r-*.plan.json`、过期 completed run、宽限期内 running run 后启动服务 → 过期项被清理、running 宽限目录保留（探针记录后移除）。证据 `.tapjury/t047/logs/server-inproc-probe.json`（`n09`）、`.tapjury/t047/logs/public-real-probe.json`（`n09_startup`）。 |
| **8. N-11** | **PASS** | 真实 `--public` 子进程 `/api/analyze`（HTTPS 头/会话/模型配置）：`http://127.0.0.1\@evil.com/`、`https://user@example.com/`、`https://example.com/\x00`、`https://example.com/\x07`、`https://exa\x00mple.com/` → **5/5 返回 400 `target_not_allowed`**（均在目标校验阶段拒绝，未进入限流/planner）。`.tapjury/t047/logs/public-real-probe.json`（`n11`、`checks.n11_all_400`）；`tests/server/test_server.py::test_public_target_rejects_backslash_and_userinfo` 在全量 pytest 中通过。 |
| **9. N-05** | **PASS** | 真实 Chrome 定向用例 `tests/web/test_live_page.py::test_live_unknown_user_identity_has_no_duplicate_role_and_brand_mapping` 通过：未知 `user_id=X9` + name“外部访客”→ 窗头 `.win-name` 仅 **“外部访客”**，页面不含“外部访客 · 外部访客”，指针标签“外部访客”；`U1`+“新手”仍为 **“小禾 · 新手”**（指针“小禾”）；显式“小岚·回访者”仍为“小岚 · 回访者”；0 page error。定向日志 `.tapjury/t047/logs/pytest-targeted-n05-n06-n07.log`（`5 passed, 53 deselected in 8.91s`）；代码变更见 `web/live/live.js:64-79`（未命中品牌映射返回 `{short: raw, role: ""}`，与 `tapjury/report/identity.py` 一致）。 |
| **10. N-06** | **PASS** | 真实 Chrome 定向用例 `tests/report/test_web_browser_smoke.py::test_report_runtime_unknown_model_mode_and_unsafe_values_real_chrome` 与单元用例 `tests/report/test_report_runtime.py::test_report_build_renders_unknown_but_safe_model_mode_verbatim` 通过：`runtime.model_mode="custom-model-v2"` → 报告页 `#report-runtime` = **“本地隔离 Chrome · custom-model-v2”**（云端 executor 同理为“隔离云浏览器 · custom-model-v2”）；缺失 `model_mode` → **“本地隔离 Chrome · 模型模式未记录”**；凭据样值（短 `sk-secret-abc` 与经 build 脱敏的长值）与非法/超长/含空格值均不渲染（保持“模型模式未记录”，页面不含该值），`report.md` 显示“实际模式与执行位置：本地隔离 Chrome · custom-model-v2”。另全量 pytest 中 `tests/report/test_report_runtime.py` 其余用例通过。日志 `.tapjury/t047/logs/pytest-targeted-n05-n06-n07.log`。 |
| **11. N-07** | **PASS** | `tests/web/test_jev.py -k response_body_limit` 两项定向通过（`test_jev_response_body_limit_actual_oversize_is_incompatible_without_retry`、`test_jev_response_body_limit_declared_content_length_and_bounded_read`），并在 `.tapjury/t047/logs/pytest-related-skip-reasons.log` 的整文件执行中再次通过（`55 passed, 5 skipped`，唯一 skip 为真实 Jev 缺凭据）。用例为回环 stub 服务/假响应，无真实 Jev 调用：2 MiB 上限、超大 `Content-Length` 读前拒绝、无 `Content-Length` 时 `read(limit+1)` 截断、返回 `JevProtocolError(status="incompatible","too large…")`、不重试、不泄露凭据。证据 `web/jev.py:252-290,320`、日志 `.tapjury/t047/logs/pytest-targeted-n05-n06-n07.log`。 |
| **12. 回归冒烟** | **PASS** | 新跑一次短真实三用户 notes-app buggy：run `r-20261222T104711Z-90b0`，命令 `TAPJURY_HEADLESS=1 TAPJURY_LLM_MODEL=deepseek-chat uv run tapjury run --live --plan samples/notes-app/plans/plan.buggy.json --runs-dir .tapjury/t047/runs --json`，退出码 **1**、49.4s（首链接 0.08s），counts `must_total 3 / attempted 3 / conclusive 3 / pass 2 / fail 1 / blocked 0`，P0 I-01 数据丢失。**实况**（真实 Chrome 1440×900，100 个 DOM 采样，`.tapjury/t047/logs/smoke-real.json`、截图 `.tapjury/t047/screens/smoke-live-final-1440.png`）：`#runtime-label` 全程“实际模式：本地隔离 Chrome · DeepSeek”（`data-runtime=local-chrome-deepseek`）；窗口出现后 100/100 采样 `#snapshot-badge` 可见且文本“步骤快照”；窗头 `小禾 · 新手`/`阿迅 · 高频用户`/`小岚 · 回访者`，指针短名 `小禾`/`阿迅`/`小岚`；步骤文本覆盖 `第 0 步`…`第 15 步`（16 种），帧图 `complete=true`；结束态 3 窗“已结束”且 verdict `✓ 通过 PASS`/`✓ 通过 PASS`/`✗ 失败 FAIL`，body 无“受阻”，0 console/page error/bad response，请求 host 仅 `127.0.0.1:8790`。**报告**（`.tapjury/t047/screens/smoke-report-1440.png`）：`#report-runtime` = “本地隔离 Chrome · DeepSeek”（`data-runtime=chrome-deepseek`）；关键帧时间线“**第 12 步 +28s 保存 → 第 13 步 +29s 关闭 → 第 14 步 +31s 重开**”、“变化 **北门 → 东门**”（`data-diff="北门 → 东门"`），两证据图 `evidence/N-03/step-0012.png`/`step-0014.png` 加载正常（`naturalWidth=1280`），无“缺少完整关闭步骤事件”误报；短名 chips `U1 · 小禾 · 新手`、`U2 · 阿迅 · 高频用户`、`U3 · 小岚 · 回访者`；`report.json.runtime={"executor":"local-chrome","model_mode":"deepseek"}`、`cases` 含 `user_short_name`/`user_role`，`report.md` “实际模式与执行位置：本地隔离 Chrome · DeepSeek”与 `小禾（新手，U1）` 等。**官网固定样例**：真实 Chrome 打开 `/` 检出 11 个指向 `t019-replay-source4` 的链接（含 `/live/t019-replay-source4?replay=1`、`/report/t019-replay-source4`、证据图）；`/api/runs` replay 条目 `t019-replay-source4`；`samples/replay-demo/run.json` 未变，40 个文件 sha256 与 T-042 基线逐项一致（`sample_hashes_match_t042=true`）。**品牌**：`shasum -a 256 -c docs/v2/brand-baseline.sha256` → favicon/logo-mark-dark/logo-mark/logo **4/4 OK**（`.tapjury/t047/logs/brand-sha256.log`）。**公网 CLI**：`tapjury serve --public --port 0` 0.16s 启动并打印 listening 行，`GET /api/health` → 200 `{"ok":true,"version":"0.1.0","runs_dir":null,"allow_remote":false,"public":true}`；SIGINT 退出码 **0**，端口已关闭（`.tapjury/t047/logs/public-real-probe.json` 的 `server` 与 `checks.serve_public_cli`）。 |

### 2.1 背景项（非本轮必须清单）同步核对

- **N-10（Minor，DNS check-then-use 残余）**：`5ab26c9` 已按复审建议收窄表述并在 `docs/web/cursor-and-jev.md:268-274`、`tapjury/web/README.md:137-143` 明确记录“校验解析与 Chromium 连接解析为两次独立查询、未固定已校验 IP、短 TTL 重绑定仍有竞争窗口、生产以出站策略为纵深防御”。未构造真实 DNS 重绑定攻击复现（与复审边界一致）。
- **N-13（Nit，文档信息暴露）**：`1c8709c` 已从 `docs/v2/cloud-plan.md` 移除具体主机名与端口盘点，改为概括描述。

## 3. 全量 pytest 尾行与跳过项

```
........................................................................ [ 77%]
........................................................................ [ 85%]
.........................................s.............................. [ 94%]
.................................................                        [100%]
836 passed, 5 skipped in 207.28s (0:03:27)
EXIT=0
```

- 5 项 skip 的显式理由（`.tapjury/t047/logs/pytest-related-skip-reasons.log`）：
  - `SKIPPED [2] tests/cli/test_e2e_pending.py:50: live tests disabled (set TAPJURY_LIVE_TESTS=1 to enable real Chrome + real model notes-app run --live / retest --live e2e)`
  - `SKIPPED [1] tests/core/test_live_smoke.py:20: live tests disabled (set TAPJURY_LIVE_TESTS=1 to enable)`
  - `SKIPPED [1] tests/core/test_planner_live_smoke.py:62: live tests disabled (set TAPJURY_LIVE_TESTS=1 to enable)`
  - `SKIPPED [1] tests/web/test_jev.py:1345: 真实调用未实测，缺凭据：需 TAPJURY_LIVE_TESTS=1 且 JEV_API_KEY`
- 定向用例：`TAPJURY_HEADLESS=1 uv run pytest -q -v ... -k 'response_body_limit or unknown_model_mode or unknown_but_safe or unknown_user_identity'` → `5 passed, 53 deselected in 8.91s`（N-05、N-06、N-07）。

## 4. 缺陷清单

**新增缺陷：无（F-xx 0 项）。** 未发现回修项回归或新问题。如实记录以下非缺陷观察：

- **O-1 pending 回收为惰性**：spawn 写入 run 目录后 `_pending` 不会立即主动清除，而是在 `count_active_runs()`（下一次创建/复测前的名额检查）、`cleanup_expired()` 或 `GET` 详情时经 `reconcile_pending()` 回收；实测“不轮询详情，直接再次创建/复测”均 202，无用户可见阻塞。
- **O-2 限流表上限瞬态**：`_rate` 防御上限 4096 在 `allow_rate_client` 加键前裁剪，单次调用可短暂到 4098 键（下一次裁剪回落），6000 键后仍 4098，未无限增长。
- **O-3 真实公网 analyze 探针的 fail-closed 方式**：为避免真实 `/api/analyze` 触发 Chrome 访问外部 IP/公网目标，真实 `--public` 子进程探针以不存在的 `TAPJURY_CHROME_PATH` 令 planner 在 Chrome/网络前返回 503 `planner_blocked`；限流检查位于 planner 之前，故 429 序列真实有效。`/api/analyze` 并发槽与成功路径使用同一真实 `TapJuryServer`/Handler 回环 HTTP + 受控 planner 桩实测（任务书允许“服务端方法探针+说明”）。
- **O-4 URL 首尾空白规范化**：`/api/analyze` 先 `url.strip()` 再校验（WHATWG 风格首尾空白裁剪）；嵌入式控制字符（NUL/BEL）、反斜杠与 userinfo 均被 `_validate_public_target` 拒绝，实测 400。
- **O-5 兼容旧假响应**：`tapjury/web/jev.py` 的 `_read_response_limited` 对不接受大小参数的测试替身保留 `read()` 回退；生产 `urllib` 响应走 `read(limit+1)` 有限读取，2 MiB 上限与超限协议错误均实测通过。

## 5. 剩余未测 / 边界项

| 项 | 状态 | 原因 / 恢复条件 |
| --- | --- | --- |
| Jev 真实连接与动作调用 | **BLOCKED / 未实测** | 本机无 Jev/TypeSafe 授权凭据；仅验证 stub 响应上限与全量测试（真实调用用例按缺凭据 skip）。 |
| Codex / Claude Code / DeepSeek Harness 真实宿主会话 | **BLOCKED / 未实测** | 本机无宿主可执行文件/真实会话；不互相替代、不用 CLI 冒充。 |
| `--public` 公网目标真实运行 | **NOT_RUN** | 未授权访问外部公网目标；仅本地/私网/元数据/URL 规范化拒绝与 IP 直调探针；真实 nginx/HTTPS/云主机部署未实测。 |
| N-10 DNS 重绑定竞争 | **未构造攻击复现** | 已核对文档如实记录已知残余；需可控权威 DNS 与真实浏览器时序，本轮不构造。 |
| 桌面 App / Android / iOS 真机 | **未实测** | 本机无真机/驱动；结果不扩展至移动与桌面平台。 |
| 全量真实 Chrome 并发 analyze 压测 | **未覆盖** | 并发槽以真实 Handler + 受控 planner 阻塞桩验证 429/释放恢复；未在真实公网目标上并发运行。 |

## 6. 复现命令摘要

```bash
# 候选核对
git status --short && git rev-parse HEAD && git rev-parse main && git merge --ff-only main

# 全量测试
TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q

# N-01 本地探针 + 真实重判（notes-app --mode good 在 8765；真实 DeepSeek 由环境注入）
~/.local/bin/uv run python .tapjury/t047/scripts/probe_verdict.py
~/.local/bin/uv run python .tapjury/t047/scripts/run_rejudge.py

# N-02/N-03(并发/限流表)/N-08/N-09 服务端探针（真实 TapJuryServer/Handler 回环 HTTP）
~/.local/bin/uv run python .tapjury/t047/scripts/probe_server_inproc.py

# N-03(models/test 与 analyze 限流)/N-04/N-08(显式上限)/N-09(启动清理)/N-11/--public CLI
~/.local/bin/uv run python .tapjury/t047/scripts/probe_public_real.py

# N-05/N-06/N-07 定向真实 Chrome / 单元用例
TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q -v \
  tests/web/test_live_page.py::test_live_unknown_user_identity_has_no_duplicate_role_and_brand_mapping \
  tests/report/test_web_browser_smoke.py::test_report_runtime_unknown_model_mode_and_unsafe_values_real_chrome \
  tests/report/test_report_runtime.py::test_report_build_renders_unknown_but_safe_model_mode_verbatim \
  tests/web/test_jev.py -k 'response_body_limit or unknown_model_mode or unknown_but_safe or unknown_user_identity'

# 回归冒烟（notes-app buggy 8765 + 本地服务 8790 + 真实三用户 live/report/官网固定样例/品牌）
~/.local/bin/uv run python .tapjury/t047/scripts/run_smoke_real.py
shasum -a 256 -c docs/v2/brand-baseline.sha256
```

## 7. 结论

**候选 `7a2c0010fb7bd8775f3a37f3fcc62d2cceac312a` 的 T-047 针对性复验结论：通过。**

- T-032R 回修项 **N-01（Major）、N-02、N-03、N-04、N-05、N-06、N-07、N-08、N-09、N-11** 逐项复验 **PASS**；全量 pytest **836 passed, 5 skipped** 全绿（skip 理由均如实为 live 门控与真实 Jev 缺凭据）；回归冒烟（真实三用户实况/报告、官网固定样例 `t019-replay-source4` 与 `samples/replay-demo` 40 文件哈希不变、品牌 4/4、`tapjury serve --public --port 0` 健康/停止）全部正常；未发现新增缺陷或回退。
- 非阻断未测项：Jev 真实调用（无凭据，BLOCKED）、三宿主真实会话（无宿主，BLOCKED）、公网目标实跑/真实 nginx 部署（未授权/未实测，NOT_RUN）、N-10 重绑定攻击未构造（文档已如实记录残余）。
- 全部自启服务（notes-app、本地主服务、`--public` 探针服务）已停止，8765/8790/公开端口无监听；`.tapjury/t047/**` 未入库，文档不含真实密钥、个人邮箱或本机主目录绝对路径。
