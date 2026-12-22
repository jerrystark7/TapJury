# T-005 验收记录：本地笔记样例（good/buggy/fixed）、计划与真实 Chrome 黑盒验收

## 1. 基本信息

| 项 | 值 |
| --- | --- |
| 任务编号 | T-005（TJQA 第一批） |
| 工作目录 | `/Users/jerrystark/orca/workspaces/TapJury/tjqa` |
| 分支 | `role/tjqa` |
| 基线 SHA | `bebd911040c450bf4d0e9cc52fab9902f0215ad7`（T-002 冻结契约） |
| 交付提交 | `role/tjqa` 上 T-005 本地提交（未 push 远程） |
| 验证日期 | 2026-12-22 |

## 2. 交付文件清单

| 路径 | 说明 |
| --- | --- |
| `samples/notes-app/server.py` | 纯标准库本地 HTTP 服务；`--mode good\|buggy\|fixed`、`--port`（默认 8765，`0` 由系统分配并首行打印 URL）、`--host` 仅回环；非法模式退出 2，端口占用退出 1 |
| `samples/notes-app/static/index.html` | 中文界面骨架（页面标题“本地笔记”，搜索/新建/列表/标题/正文/保存/状态） |
| `samples/notes-app/static/style.css` | 本地样式（无外部字体/CDN） |
| `samples/notes-app/static/app.js` | 三版本共用界面与持久化逻辑；seed 注入与地址栏清理；localStorage 读写；仅“保存”触发写入 |
| `samples/notes-app/plans/plan.good.json` | 目标版本 A 的计划（`plan_id: notes-local-A`），通过 `Plan.load()` |
| `samples/notes-app/plans/plan.buggy.json` | 目标版本 B 的计划（`plan_id: notes-local-B`），与 good 仅差 `plan_id` 与 `target.version` |
| `samples/notes-app/README.md` | 启动命令、版本对照、seed 机制与示例、缺陷说明、计划说明、复测流程、自检与 Chrome 要求 |
| `samples/notes-app/acceptance.md` | 黑盒验收步骤、预期结果表、真值与判据对照、误报/漏报检查点、复测等价起点、阻塞与未测预期 |
| `tests/samples/test_notes_app.py` | 真实 Chrome 黑盒测试（Playwright sync API，不 import `tapjury.web`/`tapjury.core`，仅用 `Plan` 校验计划） |
| `docs/qa/T-005-notes-sample.md` | 本验收记录 |

未修改任何 `tapjury/**`、`pyproject.toml`、`uv.lock`、`.gitignore`、`docs/product/**`、`docs/contracts.md`、`docs/engineering.md`、`tests/shared/**` 等范围外文件。

## 3. 三版本对应关系与缺陷实现

| 版本标签 | `--mode` | 计划文件 | 持久化策略（服务端下发 `/assets/policy.js`） |
| --- | --- | --- | --- |
| A | `good` | `plans/plan.good.json` | `writeLatestOnUpdate: true`：更新已有笔记时把最新标题/正文写入 localStorage |
| B | `buggy` | `plans/plan.buggy.json` | `writeLatestOnUpdate: false`：保存已有笔记时本页内存/编辑器/列表显示最新并提示“已保存”，但写回 localStorage 的仍是此前持久化的旧记录 |
| C | `fixed` | 复测沿用 B 的运行目录与 N-03（`--target-version C`） | `writeLatestOnUpdate: true`：与 A 一致 |

**缺陷实现方式（一句话）**：B 版保存已有笔记时只更新页面内存状态并提示“已保存”，持久化更新分支把旧 `stored` 记录原样写回 localStorage（未替换为新草稿），因此新建笔记可正常持久化、页面内切换显示最新，但刷新/关闭重开同一笔记读回旧内容，重复保存也不改变旧记录。三版本共用同一套 HTML/CSS/JS 与文案，界面、title、可访问名称、占位符、`aria-label` 与可见 `data-` 属性均不暴露模式名或版本性质。

## 4. 实际验证命令与结果

### 4.1 真实 Chrome 黑盒测试

命令：

```sh
cd /Users/jerrystark/orca/workspaces/TapJury/tjqa && uv run pytest tests/samples -q
```

实际结果：`28 passed in 9.57s`（全绿、无跳过；真实 Google Chrome 实际运行，总耗时约 10 秒，满足约 90 秒预算）。覆盖：

- U1–U4 seed：打开 `?seed=` → 地址栏清理为 `/`、localStorage 等价 notes、列表预置笔记、刷新不重复注入、覆盖已有存储；4 种非法 seed 页面不崩、无 pageerror、不泄露堆栈。
- A（good）：N-01 新建《出门清单》“带钥匙、雨伞和水杯。”→ 保存 → “已保存” → 列表可见 → 列表重读 → 关闭重开仍在；N-02 连续两次修改《行程》→ 切《采购》仍“茶叶” → 切回《行程》最新 → 重开仍在；N-03 修改《读书会》为“周六在北门集合”→ 关闭重开读到最新；仅点击“保存”持久化（无自动保存），状态文案持久与清除行为。
- C（fixed）与 A 参数化：N-01 新建重读、N-02 连续编辑切换、N-03 关闭重开持久化（含刷新不重复注入）全部 PASS。
- B（buggy）：N-03 保存后见“已保存”且本页最新 → 关闭重开读回“周六在东门集合”且不含“北门”；重复点击保存与第二轮编辑保存重开仍为旧内容；页面内 N-02 式连续编辑+切换显示最新；新建笔记保存并重开可见；seed 预置资料重开可读。
- 界面隐藏与网络：三模式可见文本/标题/可访问名称/占位符/当前值/可见 `data-` 属性不含 buggy/good/fixed/缺陷/故障/测试版/演示/样机/version/版本 A|B|C；页面请求仅指向本地 server（无外部请求）；三模式初始可见界面一致。
- E-01：U4 三条资料恰好一条含“蓝伞”；搜索“蓝伞”只剩该条；打开读到“蓝伞放在玄关鞋柜上层”；清空恢复三条。
- 计划文件：`Plan.load()` 通过；target/users/cases 字段、goal 逐字等于 `docs/product/journeys.md`、acceptance 三个字段与判据表一致、evidence_required 唯一非空、两计划除 `plan_id` 与 `target.version` 外完全一致、无缺陷标签或个人数据；UTF-8 中文不转义、2 空格缩进。
- 服务端约定：非法 `--mode` 退出非 0；端口占用退出非 0。

### 4.2 环境信息

| 项 | 实际值 |
| --- | --- |
| 操作系统 | macOS 27.2.1（Darwin 27.2.0） |
| Python | 3.12.15（`uv sync` 本地 `.venv`） |
| Google Chrome | 159.0.8154.113（`/Applications/Google Chrome.app`，Playwright `channel="chrome"`，headless=True） |
| Playwright（Python 包） | 1.66.1 |
| pytest | 9.2.0 |

### 4.3 启动与冒烟（README 命令实测）

- `uv run python samples/notes-app/server.py --mode good --port 0`：首行即时输出 `notes-app listening on http://127.0.0.1:65027/`；`curl` 验证 `GET /` → 200 `text/html; charset=utf-8`、`GET /assets/app.js` → 200 `application/javascript; charset=utf-8`、`GET /assets/policy.js` → 200 且内容为 `window.NOTES_STORE_POLICY = { writeLatestOnUpdate: true };`。
- 非法模式：`uv run python samples/notes-app/server.py --mode nope --port 0` → 退出码 2。
- 端口占用：先启动 `--mode good --port 8765`，再启动 `--mode buggy --port 8765` → 退出码 1，stderr `notes-app: cannot bind 127.0.0.1:8765: Address already in use`。
- README seed 示例命令实测输出 `http://127.0.0.1:8765/?seed=eyJub3RlcyI6W3sidGl0bGUiOiLor7vkuabkvJoiLCJib2R5Ijoi5ZGo5YWt5Zyo5Lic6Zeo6ZuG5ZCIIn1dfQ`（对应 `{"notes":[{"title":"读书会","body":"周六在东门集合"}]}`）；acceptance.md 从计划生成 U1–U4 seed URL 的命令实测输出四条 URL（U1–U4 均可解码出各自 seed）。
- `Plan.load` 校验实测：`notes-local-A A 4 ['N-01', 'N-02', 'N-03', 'E-01']`；`notes-local-B B 4 ['N-01', 'N-02', 'N-03', 'E-01']`。

## 5. 预置真值与判定对照（N-01 / N-02 / N-03 × A / B / C）

| case | 用户与真值 | A（good）实测（样例黑盒） | B（buggy）实测（样例黑盒） | C（fixed）实测（样例黑盒） |
| --- | --- | --- | --- | --- |
| N-01 | U1，空 seed，无同名笔记 | PASS：新建《出门清单》保存→“已保存”→列表重读→关闭重开完整正文可读 | PASS：新建笔记持久化正常，关闭重开可读（不因缺陷失败） | PASS（参数化实测）：与 A 同一用例在 fixed 上新建→保存→重读→关闭重开完整正文可读 |
| N-02 | U2，《行程》“周五去西湖”，《采购》“茶叶” | PASS：两次连续编辑→切《采购》仍“茶叶”→切回《行程》含周六、灵隐→重开仍在 | PASS：页面内连续编辑与切换显示最新（缺陷仅在重开路径） | PASS（参数化实测）：与 A 同一用例在 fixed 上连续编辑、切换与重开均正确 |
| N-03 | U3，仅《读书会》“周六在东门集合” | PASS：改“周六在北门集合”→保存“已保存”→关闭重开读到北门（刷新亦不重复注入） | **FAIL**：保存后见“已保存”且本页北门→关闭重开读回“周六在东门集合”；重复保存/再次编辑重开仍为旧内容 | PASS（参数化实测）：从 U3 原始 seed 重置后改北门保存→关闭重开读到“周六在北门集合”（对应 B 的 N-03 修复） |
| E-01（探索，默认不选） | U4，三条资料仅《雨天备忘》含“蓝伞” | PASS：搜索“蓝伞”仅剩该条，正文可读“蓝伞放在玄关鞋柜上层” | 未单独运行；查找逻辑与 A 共用界面代码，无持久化依赖 | 未运行（探索默认不选，不计入必测） |

**当前阶段判定性质**：上表“实测”列来自 T-005 的真实 Chrome 样例行为黑盒测试，验证的是样例应用本身的 good/buggy/fixed 行为与待测起点；**不是 TapJury AI 用户试用与报告生成的端到端判定**。TapJury 端到端预期（A 全 PASS 无误报；B 仅一项 P0 `data_loss` 问题；C 对 B 的 N-03 复测 `verified_resolved` 且原 run 不变）见 `samples/notes-app/acceptance.md` 第 4 节，待 T-006/T-007 合并后执行并另行记录。

## 6. 误报 / 漏报检查要点

- **无误报**：A（good）与 C（fixed）报告不得出现 `data_loss`（A 应 `issues=[]`）；不得把 B 的页面内 N-01/N-02 正常行为误报为失败。
- **不凭自述判 PASS**：操作者仅自述“已保存/完成了”不算 PASS；PASS 必须引用 `evidence_required` 全部检查点，且 step 对应轨迹中真实存在的 `observation`（N-01 需 `reread_view`，N-02 需切换后画面，N-03 需真实关闭重开后的 `reopen_view`）。
- **缺证据应 BLOCKED 而非 FAIL**：B 版 N-03 若重开受阻、页面未加载完成、换身份/资料、无法关联最后修改与反馈，或缺少 `reopen_view` 等关键画面，应判 BLOCKED 并列出 `missing` 与恢复条件；只有重开后明确观察到旧地点才 FAIL。
- **不漏报、不拆分**：B 版 N-03 只生成 1 项 P0 `data_loss` 问题（`affected_cases=["N-03"]`、`affected_users=["U3"]`、`observation_count=1`），不得归为 functional/ux，也不得因 N-01/N-02 PASS 而漏报；探索 E-01 发现不计入必测问题与分母。
- **复测完整性**：只复测 N-03；`comparison` 应为 `verified_resolved`；原 B 运行目录所有文件不被修改（建议哈希比对）；未重跑的 N-01/N-02 保留 B 结果，不得宣称 C 三项全过。
- **隐藏与网络**：三模式界面不暴露版本性质；页面所有请求仅指向本地 server（已由黑盒测试逐请求断言）。

## 7. 当前验证边界与下一步

- **验证边界**：本阶段（T-005）是样例应用（good/buggy/fixed）的真实 Chrome 黑盒自测、计划文件校验与交付文档，**不是 TapJury 端到端实机验收**。CLI `run/retest/report/handle/stop/status` 由 TJBridge（T-007）提供，基线 `tapjury/cli.py` 仍为占位；AI 用户试用、独立判定、报告与复测对比由 T-003/T-004/T-006/T-007 实现，本任务未运行也未声称验证。
- **阻塞**：无阻塞（本任务无范围外修改需求）。已知阶段依赖：`tapjury retest --run <B 运行目录> --case N-03 --target-version C` 在基线不可执行，故当前以 `samples/notes-app/acceptance.md` 的手工/脚本步骤替代自测。
- **下一步**：T-006（报告与复测对比）与 T-007（CLI + Skill）合并后，对同一候选 SHA 按 `samples/notes-app/acceptance.md` 执行完整 TapJury 实机验收（A 3/3 PASS 无误报、B N-01/N-02 PASS + N-03 唯一 P0 data_loss、C 对 B 的 N-03 复测 `verified_resolved` 且原 run 不被修改），并新增验收记录。
