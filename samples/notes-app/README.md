# 本地笔记样例应用（A / B / C）

TapJury 的本地测试样例：一个纯 Python 标准库服务端 + 原生 HTML/CSS/JS 的中文笔记 Web 应用。**仅使用合成测试数据**（如“带钥匙、雨伞和水杯”“周六在东门集合”），只绑定本机回环地址（默认 `127.0.0.1`），不访问外部网络（无 CDN、无外部字体、无远程请求），不做登录、删除或自动保存。

## 三版本与 `--mode` 对照

| 版本标签 | `--mode` | 行为 |
| --- | --- | --- |
| A | `good` | 正常版：新建和编辑保存后持久化，刷新或关闭重开可读到最新标题与正文 |
| B | `buggy` | 缺陷版：保存已有笔记时界面提示“已保存”且本页显示最新，但关闭或刷新后读回旧内容（详见“缺陷说明”） |
| C | `fixed` | 修复版：持久化行为与 A 一致，用于对 B 的 N-03 做单项复测 |

三个版本共用同一套界面 HTML/CSS/JS 与中文文案；差异只在服务端按模式下发的保存策略 `/assets/policy.js`（`writeLatestOnUpdate` 布尔值）。可见文本、页面标题、按钮/输入框的可访问名称、占位符、`aria-label` 与可见 `data-` 属性中都不出现模式名或版本性质提示。

## 启动

```sh
# 正常版 A（默认 http://127.0.0.1:8765/）
uv run python samples/notes-app/server.py --mode good --port 8765

# 缺陷版 B
uv run python samples/notes-app/server.py --mode buggy --port 8765

# 修复版 C
uv run python samples/notes-app/server.py --mode fixed --port 8765

# 系统分配空闲端口；首行打印实际 URL 并立即 flush
uv run python samples/notes-app/server.py --mode good --port 0
```

- 启动后 stdout 首行形如 `notes-app listening on http://127.0.0.1:8765/`。
- 只绑定回环地址（`--host` 仅允许 `127.0.0.1` 或 `localhost`，默认 `127.0.0.1`）。
- 非法 `--mode` 或端口已被占用时退出非 0（非法参数退出码 2，绑定失败退出码 1）。

## 界面与持久化行为

- **列表**（左侧）：显示每条笔记的标题与正文简短预览；点击列表项打开该笔记；保存后的新笔记立即出现在列表。
- **新建笔记**：清空编辑器并准备一条新笔记（标题输入框 + 正文 textarea）。
- **编辑器**：标题（label“标题”）、正文（label“正文”）、保存按钮；点击“保存”后显示持久状态文案“已保存”（不会自动消失；切换笔记或再次编辑时清除/变为“未保存”）。保存后最新内容立即反映在编辑器和列表中。
- **搜索框**（label“搜索笔记”）：按标题/正文子串过滤列表，为空时显示全部。
- **持久化**：浏览器 `localStorage`，键 `local-notes-v1`，页面加载时读取。只有点击“保存”触发写入；`input`/`change`/`blur`/`unload` 不写存储（不做自动保存）。
- 页面加载时，若已有笔记则默认打开列表第一条；无 seed 且无存储时列表为空（“还没有笔记”）。

## Seed 机制

`?seed=<base64url(无填充, 紧凑 UTF-8 JSON)>`，JSON 形如 `{"notes":[{"title":"...","body":"..."}]}`。

页面加载时若有 `seed` 参数：解码（补齐 padding、按 UTF-8 解码）→ 覆盖写入 localStorage 作为初始笔记 → **立即**用 `history.replaceState` 把地址栏清理为 `/` → 再渲染列表。无 seed 时从 localStorage 读取。seed 非法（非 base64url、非法 UTF-8、非法 JSON、缺少 `notes` 数组）时忽略 seed、不修改存储、不崩溃，页面正常渲染。清理地址栏后刷新不会重复注入。

手工构造 seed URL 的示例命令（实测可运行）：

```sh
uv run python - <<'PY'
import base64, json

seed = {"notes": [{"title": "读书会", "body": "周六在东门集合"}]}
raw = json.dumps(seed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
token = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
print(f"http://127.0.0.1:8765/?seed={token}")
PY
```

先启动对应模式的 server，再在浏览器打开打印出的 URL 即可看到预置笔记、地址栏变为 `http://127.0.0.1:8765/`。四名用户的完整预置资料见 `plans/plan.good.json` 的 `users[].seed`。

## 缺陷说明（仅 `--mode buggy`）

缺陷真实位于持久化逻辑，不是界面伪装或测试替身：

- 服务端为 B 版下发 `writeLatestOnUpdate: false`（`/assets/policy.js`）。保存**已有笔记**时，页面把修改后的标题/正文写入内存并显示“已保存”、更新编辑器与列表，但写回 localStorage 的仍是此前持久化的旧记录（更新分支未把旧记录替换成新草稿）。
- 因此刷新页面，或关闭页面后在同一浏览器上下文重新打开入口，同一笔记读回旧标题与旧正文；重复点击“保存”或再次修改保存后重开仍是旧内容（缺陷稳定）。
- 新建笔记会同时写入未修改的记录与存储，因此 B 版中新建笔记可正常保存并在重开后可读。
- 页面内切换笔记读取的是内存状态，所以 N-01/N-02 在 B 版不会因重开以外的原因失败；缺陷只在“保存已有笔记后重开/刷新”路径出现。

## 计划文件

- `plans/plan.good.json`：目标版本 `A`，`plan_id: notes-local-A`。
- `plans/plan.buggy.json`：目标版本 `B`，`plan_id: notes-local-B`。
- 两份计划均通过 `tapjury.shared.models.Plan.load()` 校验，除 `plan_id` 与 `target.version` 外逐字段一致：相同的用户 U1–U4 与初始资料、相同的 case（N-01/N-02/N-03 必测，E-01 探索）、相同的权限与验收判据。`target.entry` 为 `http://127.0.0.1:8765/`，`platform: web`，`environment: local`，`seed_scheme: url-query-b64json`，`safety` 为仅本地、禁止不可逆、禁止远程、无额外脱敏字面量。
- `target.name` 为“本地笔记”，`target.notes` 留空；计划的目标与用户可见字段中不含缺陷/版本性质标签或真实个人数据。

校验命令：

```sh
uv run python -c "from tapjury.shared.models import Plan; a=Plan.load('samples/notes-app/plans/plan.good.json'); b=Plan.load('samples/notes-app/plans/plan.buggy.json'); print(a.plan_id, a.target.version, len(a.users), [c.case_id for c in a.cases]); print(b.plan_id, b.target.version, len(b.users), [c.case_id for c in b.cases])"
```

## 修复后复测流程

1. 保持入口 `http://127.0.0.1:8765/`，切换到修复候选版 C：

   ```sh
   uv run python samples/notes-app/server.py --mode fixed --port 8765
   ```

2. 用 B 版（缺陷版）运行目录执行单项复测，沿用原 case_id `N-03`：

   ```sh
   uv run tapjury retest --run <B 版运行目录> --case N-03 --target-version C --entry http://127.0.0.1:8765/
   ```

3. 预期结果：产生新的运行目录（`retest_of` 指向原 B 运行），原运行目录的任何文件都不被修改；新报告的 `comparison` 中 N-03 为 `current_result: PASS`、`status: verified_resolved`，原 FAIL 证据与结论保留；未重跑的 N-01/N-02 不更新。

说明：`tapjury` CLI（`run/retest/report/handle/stop/status`）、core、web 执行器与 report 已合入 `main`；T-008 对候选 `ebe1e7d` 的独立端到端实机验收记录见 `docs/qa/T-008-acceptance.md`（PASS）。升级后的 Web 流程已合入：`tapjury serve`、`/api/analyze` 自动规划、`/live/<id>` 实况、`/report/<id>` 报告、`run/retest --live` 与三宿主 Skill 文档（T-017）；`--live` 自启的本地服务在运行结束后保持运行以便查看实况/报告（停止方式见 CLI 结束提示），行为以 `docs/contracts-live.md` 与 `docs/product/upgrade/*` 为准；升级验收记录见 `docs/qa/T-019-upgrade-acceptance.md`、`docs/qa/T-021-upgrade-acceptance.md`、`docs/qa/T-021R-retest.md`。三宿主真实会话内的 Skill 调用仍未实测/未验收（不夸大）。

## 自检（真实 Chrome 黑盒测试）

```sh
uv run pytest tests/samples -q
```

- 测试用 Playwright sync API 直接驱动本机真实 Google Chrome（`channel="chrome"`），默认无头（`headless=True`）；设置 `TAPJURY_HEADED=1` 可切换有界面运行；设置 `TAPJURY_CHROME_PATH` 可覆盖为指定 Chrome 可执行文件路径。
- 不使用 Playwright 自带 Chromium 或任何 Mock/测试替身顶替真实 Chrome；只有本机确实找不到 Chrome 时才 `pytest.skip` 并写明原因（跳过的测试不计为实机通过）。
- 测试内以 `sys.executable` 子进程启动 `samples/notes-app/server.py --port 0`（模块级 fixture 分别启动 good/buggy/fixed），每个测试使用独立 browser context（localStorage 隔离），断言均为真实浏览器操作与可见结果。

相关文档：[acceptance.md](acceptance.md)（黑盒验收步骤与预期结果）、`docs/qa/T-005-notes-sample.md`（T-005 验收记录）、`docs/qa/T-008-acceptance.md`（T-008 端到端实机验收记录）、`docs/qa/T-019-upgrade-acceptance.md`（升级验收计划与基线初测）、`docs/qa/T-021-upgrade-acceptance.md`（升级正式验收记录）、`docs/qa/T-021R-retest.md`（候选 `0b94114` 复测记录）。
