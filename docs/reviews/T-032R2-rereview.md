# T-032R2 复审报告（候选 `7a2c001`，T-048 / T-032R2）

| 项 | 值 |
| --- | --- |
| 任务编号 | T-048 / T-032R2（TJReview 执行 worker） |
| 被审 SHA | `7a2c0010fb7bd8775f3a37f3fcc62d2cceac312a`（`main`；`git rev-parse HEAD` 与 `main` 一致，`git merge --ff-only main` 无更新） |
| 上一次审查 | `docs/reviews/T-032R-rereview.md`（候选 `2cad14b`，不通过：N-01..N-04 Major + N-05..N-13 非阻断） |
| 回修提交 | `1c8709c`（N-02/N-03/N-04/N-08/N-09/N-11/N-13）、`9cd9643`/`e3cf6d9`（N-01）、`e89391a`/`ca71025`（N-06）、`5ab26c9`/`7a2c001`（N-05/N-07/N-10） |
| 审查工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`；开始与结束时 `git status --short` 为空） |
| 审查日期 | 2026-12-22 |
| 修改范围 | 仅新增本文件 `docs/reviews/T-032R2-rereview.md`；只读审查与本地探针，未改任何代码/测试/其他文档，未推送 |
| 结论 | **不通过（不可发布）** —— N-02/N-04（有 Minor 残余）/N-05（有 Minor 残余）/N-06/N-07/N-08/N-09/N-10/N-11/N-13 复核通过；但 **N-01 仅对指定 6+3 措辞生效，同类换词绕过与新增误伤仍可复现**（Major，阻断）；**N-03 的按 IP 限流信任客户端可伪造的 `X-Real-IP`/`X-Forwarded-For`，而文档中的 nginx 配置未覆盖这两个头**（Major，部署门禁阻断）；另发现 **上一版复审文档复述了 023b7ad 已脱敏的字面量**（Major，发布卫生阻断） |

## 1. 范围与方法

- 工作树/候选：`git status` 干净；`HEAD` = `main` = `7a2c0010fb7bd8775f3a37f3fcc62d2cceac312a`；`git diff --stat 2cad14b..7a2c001` 共 18 文件 +1123/−53（`tapjury/core/{verdict,prompts,runner}.py`、`tapjury/server/app.py`、`tapjury/web/{jev.py,README.md}`、`web/live/live.js`、`web/report/report.js`、`docs/{v2/cloud-plan.md,web/cursor-and-jev.md}`、上一版复审与 T-042 QA 记录、对应测试）。
- 代码审查：逐 hunk 审阅上述全部改动，并通读 `tapjury/server/app.py` 的限流/并发/pending/TTL/URL 校验、`tapjury/core/verdict.py` 的归一化与否定判定、`web/report/report.js` 的 runtime 派生、`web/live/live.js` 的身份解析、`tapjury/web/jev.py` 的有界读取与异常映射。
- 测试（真实 Chrome 无头，未访问外网、未调用真实模型、未使用真实密钥）：
  - 指定范围：`TAPJURY_HEADLESS=1 uv run pytest tests/core tests/server tests/report tests/cli tests/shared -q` → **614 passed, 4 skipped in 64.46s**（退出码 0）。
  - 全量：`TAPJURY_HEADLESS=1 uv run pytest -q -rs` → **836 passed, 5 skipped in 225.92s**（退出码 0）；5 项 skip 仍为 `TAPJURY_LIVE_TESTS=1` 门控 4 项 + `tests/web/test_jev.py:1345` 真实 Jev 缺凭据 1 项，理由如实。
  - 品牌：`shasum -a 256 -c docs/v2/brand-baseline.sha256` → 4/4 OK。
- 本地探针（`/tmp` 临时脚本，未改仓库）：`finalize_verdict`/`evidence_reference_problems` 词句矩阵（§2 N-01）；进程内 `create_server(public_mode=True)` 的回环 HTTP 探针（pending、限流头、analyze 并发槽、retest、max_steps、TTL、`_validate_public_target`）；Chrome 内 `resolveIdentity` 原型链探测；`_negative_evidence_reason` 长文本耗时。
- 敏感面扫描：`git ls-files`（228 项）、定向 `git grep`（见 §5）。

## 2. N-01..N-13 复核表

| 编号 | 原级别 | 结论 | 文件:行号与证据 |
| --- | --- | --- | --- |
| **N-01** | Major | **FAIL（阻断）** | 指定项均通过：`tapjury/core/verdict.py:89-126,131-163,206-229,252-308`；探针 6 条绕过（未渲染出/absent/不可见/没有正面观察/无法提供有效证据/缺席）全部 `result=BLOCKED`、`missing` 含 `cp`、`issue=None`；3 条缺失型条件（不应出现错误/不弹出错误提示/不崩溃且显示成功提示）+ 合法正面观察全部 `PASS`、`problems=[]`；`tests/core/test_verdict_negative_evidence.py:483-579` 通过。**但同类问题仍可稳定复现**：(a) 常见换词仍判 `PASS`——存在型条件“页面显示一个不存在的量子结算按钮”下，`界面不显示量子结算按钮。`/`界面未加载出量子结算按钮。`/`量子结算按钮渲染失败。`/`该按钮不在页面中。`/`该控件在截图中完全缺失。`/`按钮没能呈现出来。`/`页面未出现报错。`/`界面未出现任何异常。`/`The button is not there.`/`The button isn't visible.`/`The button wasn't rendered in any screenshot.`/`I did not see the quantum checkout button.`/`I could not find the button in any screenshot.`/`The button is missing.`/`There is no quantum checkout button on the page.`/`No such button exists.`/`The button failed to render.`/`The screenshots don't show the button.` 均 `PASS`、`problems=[]`（词表未含“不显示/不在…中/缺失/没…呈现/渲染失败/加载失败”，EN 未含 `isn't/wasn't`、`did not see`、`could not find`、裸 `missing`、`no such … exists`、`don't show`）；结构性缺口在 `verdict.py:294-298`：条件未含缺陷词时 `not condition_mentions_defect` 直接放行“未出现报错/无异常”类陈述，故“页面未出现报错。”可作为任何存在型检查点的“正面证据”；(b) **新增误伤回归**：`verdict.py:116-118` 新增元自述词 `未满足/无法满足/未达成` 为纯子串匹配，合法正面观察 `输入未满足格式要求的邮箱后，页面显示“邮箱格式不正确”提示。`、`填写未达成条件的表单并点击提交，页面显示“请完善必填项”提示。`、`输入无法满足库存的数量，页面显示“库存不足”提示。` 均被判 **BLOCKED**（命中“未满足/未达成/无法满足”）；(c) 性能：`_negation_scope`（`:240-249`）对每个匹配向后重扫至下一标点，逗号缺失的长摘要呈平方退化（5k 字符 56ms、10k 254ms、20k 1194ms），且 summary 无长度上限（见 N-18）。只补词表未绑定轨迹可见内容，无法闭合 F-01 同类缺陷 |
| N-02 | Major | **PASS** | `tapjury/server/app.py:756-767` `reconcile_pending`（run 目录出现或 `queued_ts` 超 `public_pending_timeout` 回收）、`:769-783` `count_active_runs` 先回收再计数、`:785-839` `cleanup_expired` 与 `:959-964` `queued_ts`。探针：`register_pending`→1；写入 completed `run.json` 不 GET→`count=0` 且 pending 清空；伪造 10000s 前 `queued_ts`→0 且清空；同 id running 目录+pending→`count=1`（不双计）。`tests/server/test_server.py:1204-1234` 通过 |
| N-03 | Major | **FAIL（阻断，见 N-14）** | 代码已实现：`app.py:710-743` `allow_rate_client`（会话+IP 双键）、`:684-696` `_prune_rate_locked`（过期清理+4096 上限）、`:745-754,1621-1663` analyze 并发槽（`try/finally` 释放）、`:1559-1560` `/api/models/test` 限流；探针：同 IP 第二次 429、换 Cookie 仍 429、不同 `X-Real-IP` 200；analyze 忙时 429 `too_many_analyze`，PlannerError/PlannerBlocked 后 `_active_analyzes=0`（不漏槽）；`tests/server/test_server.py:1236-1259` 通过。**但信任边界不成立**：`_client_ip`（`:1010-1036`）在 public 模式无条件信任 `X-Real-IP`（优先）与最右 `X-Forwarded-For`；而部署文档 `docs/v2/cloud-plan.md:28` 的 nginx 配置只写 `Host`/`X-Forwarded-Proto`/`X-Forwarded-Host`，未覆盖这两个头，nginx 默认透传客户端请求头。探针：同一客户端仅轮换 `X-Real-IP` 即每次获得新桶（200），轮换 Cookie+该头可完全绕过限流；无头时回退 peer `127.0.0.1`（所有用户共享一桶）；还可伪造任意 IP 头消耗他人配额（桶投毒）。详见 N-14 |
| N-04 | Major | **PASS（Minor 残余见 N-16）** | `app.py:1999-2003` 公网 `/retest` 的 `entry` 校验 `_validate_public_target` + `hostname in cfg.public_hosts`；`:2036-2047` 原 `plan.target.entry` 与逐个 `allowed_origins` 公网/自身目标校验。探针（公网模式、自有 run）：`https://tap.example.com/`、大写 `https://TAP.EXAMPLE.COM/`、带 userinfo/反斜杠、`allowed_origins=["https://tap.example.com"]` 均 400 `target_not_allowed` 且未 spawn；正常 `https://public.test/` 202。`tests/server/test_server.py:1261-1275` 通过。残余：尾点 FQDN `https://tap.example.com./`（及 IDNA 等价的全角句点）不在 `public_hosts` 字符串集合中，`_validate_public_target` 解析到公网 IP 后放行，`entry` 与 `allowed_origins` 均实测 202 spawn（N-16；实际后续 HTTP 被执行器/服务端 `_host_ok` 以 `Host` 403 拦截，未触达 API） |
| N-05 | Minor | **PASS（Minor 残余见 N-17）** | `web/live/live.js:70-82` 未知 id 且无品牌映射时返回 `{short: raw, role: ''}`，与 `tapjury/report/identity.py:49-64` 及 `web/report/report.js:128-156` 一致；U1..U5 与含“·”名字行为保持；`tests/web/test_live_page.py:1464-1515`（真实 Chrome，含 X9 “外部访客”不重复角色）在全量中通过。残余：`BRAND_SHORT_NAMES[uid]` 未做自有属性判断，未知 id 为 `constructor`/`toString`/`__proto__`/`hasOwnProperty` 时取到原型属性（Chrome 探针返回函数源码/`[object Object]`），与 Python/report.js 不一致（N-17） |
| N-06 | Minor | **PASS** | `web/report/report.js:863-881` `safeRecordedModelMode`（与 `tapjury/report/build.py:1193-1196` 同 `[A-Za-z0-9_.+-]{1,40}` 校验 + 凭据样值过滤）、`:884-1000` `deriveRuntimeDisplay` 未知合法值原值显示、`sk-*`/超长/含空格/缺失仍“模型模式未记录”；`tests/report/test_report_runtime.py:52-59`、`tests/report/test_web_browser_smoke.py:1774-1858`（真实 Chrome 覆盖安全值/缺失/短长 `sk-`/非法注入/云执行器）通过 |
| N-07 | Minor | **PASS** | `tapjury/web/jev.py:70` `MAX_RESPONSE_BYTES = 2 MiB`；`:255-290` `_read_response_limited`（`Content-Length` 预检 + `read(limit+1)` 有界读取，超限抛 `JevProtocolError`，错误不含响应体/密钥）；`:322-323` `_post_json` 使用；`JevProtocolError(RuntimeError)` 不被 `_post_json` 的 `OSError` 分支捕获→不重试，`probe_connection` 映射 `incompatible`（`:678-679`）。`tests/web/test_jev.py:1164-1255`（真实超限体/声明超大 `Content-Length`/无 Content-Length 有界读取、selector 与 text helper 均失败关闭、无重试、无密钥）通过。备注：`except TypeError` 回退无界 `read()` 仅面向无 amt 的测试替身，生产 `HTTPResponse` 走有界分支 |
| N-08 | Minor | **PASS** | `app.py:1805-1809`（`/api/runs`）与 `:2059-2063`（`/retest`）在省略 `max_steps` 且 `public_max_steps < 20` 时显式取 env 上限。探针：`public_max_steps=5` 时省略→spawn `max_steps=5`；显式 5→5；显式 6→400 `invalid_max_steps`；上限 30 省略→`None`（子进程默认 20 ≤ 30）。`tests/server/test_server.py:1277-1283` 通过 |
| N-09 | Minor | **PASS** | `app.py:806-808` 运行中目录 1h 宽限保护；`:823-828` 清理 `analyses/r-*.plan.json` 与 `logs/*.log`；`:1874-1878` spawn 失败删除 `r-<id>.plan.json`。探针（TTL 12h）：过期 completed 目录删除；`running` 且超 TTL 0.5h 保留；`running` 且超 TTL 2h 删除；过期 `old.log` 删除、新 `new.log` 保留、孤儿 `r-*.plan.json` 删除。`tests/server/test_server.py:1284-1312` 通过。备注：运行中判定放宽为固定 1h 宽限，长于 TTL+1h 且目录 mtime 不更新的运行仍可能被清理，默认 TTL 下风险低 |
| N-10 | Minor | **PASS** | 代码未改；`docs/web/cursor-and-jev.md:268-276` 与 `tapjury/web/README.md:137-145` 已如实记录 DNS check-then-use 竞争窗口、未绑定已校验 IP、测试仅模拟第二次解析及部署层出站限制建议。观察：`docs/contracts-v3.md:39` 仍写“DNS 解析结果校验，防重绑定”，可后续与残余说明对齐（非阻断） |
| N-11 | Nit | **PASS** | `app.py:330-349` `_validate_public_target` 拒绝首尾空白（`raw != url`）、反斜杠、控制字符（<0x20 与 0x7f）、userinfo/任意 `@`、非 http(s)、缺 hostname、端口 0/越界；探针 26 例（含 `%5c`/`%2f` 变体、`127。0。0。1`、`2130706433`、`[::1]`、`localhost`、`https://public.test./`）全部符合预期；真实 `getaddrinfo("2130706433")→127.0.0.1` 被公网判定拒绝；`tests/server/test_server.py:1304-1332` 通过。尾点主机作为公网目标本身可接受（SSRF 安全），仅影响 N-04 自身目标字符串比对（见 N-16） |
| N-12 | Nit | **未变（非阻断）** | Jev `provider/operation/element/model/latency_ms` 仍仅拼接进 trace `decision.thought` 文本（`tapjury/core/runner.py:520-544`），live `action.data` 与 `report.json` 无结构化字段；维持原 Nit，可后续处理 |
| N-13 | Nit | **PASS** | `docs/v2/cloud-plan.md:9-13,17-19` 已改为概括描述（主机名、面板/数据库/本地服务端口、Python 进程端口均移除），全仓（除上一版复审文档，见 N-19）无主机名/端口盘点残留 |

## 3. 新发现问题

| 编号 | 严重级别 | 类型/位置 | 现象、复现与影响 | 建议 |
| --- | --- | --- | --- | --- |
| **N-14** | **Major（部署门禁）** | 公网限流信任边界 · `tapjury/server/app.py:1010-1036,710-743`；`docs/v2/cloud-plan.md:28` | `_client_ip` 优先取 `X-Real-IP`、其次最右 `X-Forwarded-For`，但部署文档的 nginx 片段只覆盖 `Host`/`X-Forwarded-Proto`/`X-Forwarded-Host`，客户端自带这两个头会被原样透传。探针：同 IP 第 2 次 429；仅把 `X-Real-IP` 改成新值即 200（新桶）；无这两个头时全部回退 peer `127.0.0.1` 共用一桶，且可伪造任意 IP 头耗尽他人配额。实际效果：**按文档部署时，攻击者轮换 Cookie + `X-Real-IP` 可完全绕过 N-03 的按 IP 限流** | 在 `cloud-plan.md:28` 明确要求 nginx 覆盖：`proxy_set_header X-Real-IP $remote_addr; proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`；代码侧可进一步仅在请求来自本机反代地址时采用这些头（或统一只取 `X-Forwarded-For` 最右跳），并补“客户端自带 X-Real-IP 被反代覆盖”的部署说明与测试 |
| **N-15** | **Major（回归）** | N-01 误伤 · `tapjury/core/verdict.py:116-118,252-270` | 新增元自述词 `未满足`/`无法满足`/`未达成` 全局子串命中，把描述表单校验/库存等正常业务的正面观察判为“无正面证据”：探针 3 例（`输入未满足格式要求的邮箱后，页面显示“邮箱格式不正确”提示。` 等）均 `BLOCKED`。影响：合法检查点被降级为 BLOCKED，需要人工补测 | 去掉这三个宽泛词或改为限定语境（如仅匹配 `检查点…未满足`/`证据…不足` 且不在 `未满足条件/格式/库存` 语境）；补对应正面用例 |
| N-16 | Minor | N-04 残余 · `tapjury/server/app.py:138-139,993-997,2002,2038-2046,332-349` | 尾点 FQDN `https://tap.example.com./`（及 IDNA 映射的全角句点 `。`）与 `public_hosts` 的字符串比较不相等，`_validate_public_target` 解析到公网 IP 后放行；探针 `/retest` 的 `entry` 与 `allowed_origins` 均 202 并调用 spawn。实际请求因浏览器发送 `Host: tap.example.com.` 被 `_host_ok` 403 拦截，未触达 API，但绕过防递归校验并消耗运行名额/启动 Chromium | `public_hosts` 与各 `hostname` 比较前统一 `rstrip(".").lower()` 并做 IDNA/UTS46 规范化（或同时比对解析后 IP 与 `TAPJURY_PUBLIC_ORIGIN` 解析结果） |
| N-17 | Minor | N-05 残余 · `web/live/live.js:76,80` | `BRAND_SHORT_NAMES[uid]` 未判自有属性（`report.js:131` 用 `hasOwnProperty`，Python 用 `dict.get`）；Chrome 探针：未知 `user_id` 为 `constructor`/`toString`/`hasOwnProperty` 时 `short` 变成函数源码、`__proto__` 变成 `[object Object]`，且与 `raw` 重复拼接角色；`Plan` 的 `is_safe_identifier` 允许这些 id。非 XSS（全 `textContent`），但违反 N-05 的一致性目标 | 改用 `Object.prototype.hasOwnProperty.call(BRAND_SHORT_NAMES, uid)` 与 `Object.create(null)` 查表 |
| N-18 | Minor | 性能 · `tapjury/core/verdict.py:240-249,252-308` | `_negation_scope` 对每个否定匹配向后 `search` 至下一个标点；无标点的长摘要呈平方退化（5k 字 56ms / 10k 254ms / 20k 1194ms），summary 无长度上限（LLM 输出受 8 MiB 上限约束）。正常短摘要 <1KB 为毫秒级；异常长的 judge 输出可拖慢/卡住该 run 判定 | 对 summary 设合理上限（如 2–4k 字符）或预计算边界/限定扫描范围；补长文本性能用例 |
| **N-19** | **Major（发布卫生）** | 脱敏回归 · `docs/reviews/T-032R-rereview.md:37,77,81,124`（随 `2eb33e9`/`9e08b02` 进入 `2cad14b..7a2c001`） | 023b7ad 从 5 个文档移除的内容（服务器公网 IP、SSH 密钥文件名、主机指纹目录名、主机名、本机主目录绝对路径、部署/审计目录名）在上一版复审文档的“未见 …”否定式扫描清单与 N-13 行中被原样复述，`git grep` 可命中；即 023b7ad 自身的 5 个文件改动保持有效，但仓库对这些字面量的发布前脱敏被该复审文档抵消 | 发布前对 `docs/reviews/T-032R-rereview.md` 相关行做脱敏/改写（不要复述字面量）；本复审文档未复述这些值 |

## 4. 安全、密钥与部署门禁结论

- **密钥/仓库卫生：FAIL（N-19）**。跟踪文件 228 个；无 `.env/.pem/.key`/证书/浏览器 profile/`.tapjury/**` 入库；`sk-*` 命中均为测试合成值（如 `sk-USER-*`、`sk-TESTSECRET*`、`sk-SECRET*` 与 `tests/core/test_llm.py:463` 的合成 token）；023b7ad 的 5 个文件脱敏改动保持、`docs/v2/cloud-plan.md` 端口/主机名已按 N-13 概括；但 `docs/reviews/T-032R-rereview.md` 复述了 023b7ad 已移除的服务器 IP/密钥文件名/主机指纹/主机名/本机目录字面量（4 处，见 N-19），公开发布前须脱敏。
- **公网凭据与日志卫生：通过**（无新改动）；公网子进程凭据隔离、secrets 权限、脱敏与 `web/` 无外链/无动态 `innerHTML`（仅 `web/live/live.js:1014` 静态模板）保持。
- **会话/隔离：通过**（无新改动）。
- **公网资源治理：部分通过（N-14 阻断）**。`_pending` 自动回收、并发槽（异常路径不漏）、`/api/models/test` 限流、`_rate` 清理与上限、`max_steps` 省略上限、TTL 清理（logs/孤儿 plan/运行中宽限）、`/retest` 自身目标与 `allowed_origins`、URL 校验均经代码与探针确认（N-02/N-04/N-08/N-09/N-11）；但反代头信任边界未在文档部署配置中落实，按现文档上线时限流可被伪造头绕过（N-14）。
- **SSRF 边界：通过（N-10 残余已如实记录）**；F-01 证据校验：**不通过（N-01/N-15）**。

## 5. 结论与回修要求

**结论：不通过（不可发布）。** 指定修复项中 N-02、N-04（含 N-16 Minor 残余）、N-05（含 N-17 Minor 残余）、N-06、N-07、N-08、N-09、N-10、N-11、N-13 均已闭合或有如实记录的轻微残余；全量 `836 passed, 5 skipped`，工作树干净。但以下阻断项未闭合：

1. **N-01（Major，F-01 残余）**：6 条指定绕过已 BLOCKED、3 条缺失型条件已放行，但常见换词（“不显示/不在页面中/缺失/未加载/渲染失败/页面未出现报错”、英文 `isn't/wasn't rendered`、`did not see`、`could not find`、`is missing`、`no such … exists`、`don't show` 等）仍把不可观察检查点判 `PASS`；根因之一是 `verdict.py:294-298` 对不含缺陷词的条件放行“未出现报错/无异常”。同时新增 `未满足/无法满足/未达成` 误伤合法正面观察（N-15）。需真正把证据与轨迹 observation 绑定（或显著收紧语义/否定/条件判定）并补齐正反参数化用例（含长文本保护，N-18）。
2. **N-03 / N-14（Major，部署门禁）**：按 IP 限流依赖 `X-Real-IP`/`X-Forwarded-For`，但 `docs/v2/cloud-plan.md:28` 的 nginx 配置未覆盖这两个头，客户端可伪造/轮换绕过并投毒他人桶。需在部署配置中强制 `proxy_set_header X-Real-IP $remote_addr;`（及 `X-Forwarded-For` 覆盖），并建议代码侧限制信任来源/只取可信跳。
3. **N-19（Major，发布卫生）**：上一版复审文档复述了 023b7ad 已脱敏的服务器 IP、密钥文件名、主机指纹、主机名与本机目录字面量，公开发布前须脱敏。

非阻断建议：N-16（尾点/IDNA 规范化自身目标比较）、N-17（live.js 自有属性判断）、N-18（verdict 长文本性能）、N-12（Jev 结构化元数据）、`docs/contracts-v3.md:39` 措辞与 N-10 残余对齐。

## 6. 未验证项与边界

1. 未访问外网、未调用真实 DeepSeek/Jev/TypeSafe、未使用真实凭据、未连接云主机或 GitHub；公网验证基于进程内 `create_server(public_mode=True)` 回环探针与假 DNS，未在真实 nginx/HTTPS/云主机执行（N-14 的结论来自 nginx 默认透传请求头的行为与文档配置核对，未启动真实 nginx 复现）。
2. 真实 Chrome 测项均在 `TAPJURY_HEADLESS=1` 下运行（836 passed）；JS 身份探针为 Chrome 无头内直接执行同逻辑函数。
3. 真实 Jev 调用、三宿主真实会话仍无凭据未实测（skip 理由如实）；N-10 的 DNS check-then-use 竞争未构造真实攻击时序；N-01 残余为本地探针复现，未接入真实模型判定链路。

## 7. 证据索引

- 工作树/候选：`git status --short` 空；`git rev-parse HEAD` = `git rev-parse main` = `7a2c0010fb7bd8775f3a37f3fcc62d2cceac312a`；`git merge --ff-only main` → `Already up to date.`。
- 测试：指定范围 `TAPJURY_HEADLESS=1 uv run pytest tests/core tests/server tests/report tests/cli tests/shared -q` → `614 passed, 4 skipped in 64.46s`；全量 `TAPJURY_HEADLESS=1 uv run pytest -q -rs` → `836 passed, 5 skipped in 225.92s`（skip：e2e_pending×2、live_smoke、planner_live_smoke、`tests/web/test_jev.py:1345` 缺 Jev 凭据）。
- 品牌：`shasum -a 256 -c docs/v2/brand-baseline.sha256` → 4/4 OK。
- N-01 探针：6 条指定绕过全 BLOCKED；3 条缺失型条件全 PASS；§2 N-01 列出的 18 条新绕过全 PASS；`未满足/未达成/无法满足` 3 条合法摘要全 BLOCKED；`_negative_evidence_reason` 5k/10k/20k 字符 56/254/1194ms。
- N-02/N-03/N-04/N-08/N-09/N-11 探针：pending 回收/超时/不双计；限流（同 IP 429、换 `X-Real-IP` 200、无头回退 127.0.0.1、换 Cookie 仍受 IP 限制）；analyze 槽并发 429 与异常释放（422/503 后 active=0）；retest 自身/大写/userinfo/反斜杠/allowed_origins 自身 400，尾点 FQDN/allowed_origins 尾点 202 spawn；`max_steps` 省略=5/显式 6→400/上限 30 省略→None；TTL 清理运行中宽限与 logs/孤儿 plan；`_validate_public_target` 26 例全部符合预期。
- N-05 探针：Chrome 内 `resolveIdentity("X9","外部访客")→{short:"外部访客",role:""}`，`constructor/toString/__proto__/hasOwnProperty`→函数源码/对象。
- 密钥/卫生扫描：`git ls-files` 228 项；定向 `git grep`（服务器 IP/密钥文件名/主机指纹/本机目录/部署目录/私钥块/主机名）唯一命中为 `docs/reviews/T-032R-rereview.md:37,77,81,124`（N-19）；其余跟踪文件零命中。
- 主要代码位置：`tapjury/core/verdict.py:89-308,311-366,450-566`；`tapjury/core/prompts.py:72,311`；`tapjury/core/runner.py:520-544,1167-1174`；`tapjury/server/app.py:131-139,330-349,684-839,959-997,1010-1036,1559-1560,1621-1663,1805-1809,1874-1878,1999-2063`；`tapjury/web/jev.py:70,255-290,321-323,678-679`；`web/live/live.js:70-82`；`web/report/report.js:128-156,863-1000`；`tapjury/report/identity.py:49-64`；`tapjury/report/build.py:1193-1196`；`docs/v2/cloud-plan.md:9-28`；`docs/web/cursor-and-jev.md:268-276`；`tapjury/web/README.md:137-145`。
- 本报告文件：`docs/reviews/T-032R2-rereview.md`（`role/tjreview` 本地提交，未推送）。
