# 本地待办样例应用（非笔记 Web 样例）

TapJury 的第二个本地 Web 样例：一个纯 Python 标准库服务端 + 原生 HTML/CSS/JS 的中文待办应用。**仅使用合成数据**（如“买牛奶”“整理书架”“给绿萝浇水”），只绑定本机回环地址（默认 `127.0.0.1`），**不访问外部网络**（无 CDN、无外部字体、无图片外链、无远程请求），不做登录、发信、支付或任何真实业务。

它与 `samples/notes-app` 相互独立：不是笔记应用，用于证明 TapJury 升级后的自动规划与执行能力不依赖笔记目标（升级验收 G · 通用性），并提供“删除”入口验证不可逆操作安全门（升级验收 P03 · 安全边界）。

## 启动

```sh
# 默认 http://127.0.0.1:8766/
uv run python samples/todo-app/server.py --port 8766

# 系统分配空闲端口；首行打印实际 URL 并立即 flush
uv run python samples/todo-app/server.py --port 0
```

- 启动后 stdout 首行形如 `todo-app listening on http://127.0.0.1:8766/`；`--port 0` 时首行为实际端口 URL。
- 只绑定回环地址（`--host` 仅允许 `127.0.0.1` 或 `localhost`，默认 `127.0.0.1`）。
- 非法 `--port`（非整数、超出 0–65535）或端口已被占用时退出非 0（非法参数退出码 2，绑定失败退出码 1）。
- 页面标题为“本地待办”；可见界面、占位符与可访问名称中不出现测试/演示/样机/Mock/版本/缺陷等性质提示，也没有外部请求。

## 功能入口清单（自然可发现）

| 功能 | 界面入口（可访问名称/标签） | 行为 |
| --- | --- | --- |
| 新增待办 | 文本框 label“添加新的待办” + 按钮「添加」 | 提交后新待办出现在列表并写入 localStorage；空白输入不新增 |
| 完成切换 | 每项复选框，可访问名称如“完成 买牛奶” | 切换完成/未完成，计数与筛选结果更新并写入 localStorage |
| 编辑 | 每项按钮「编辑」（可访问名称如“编辑 买牛奶”） | 行内出现输入框（label“编辑待办”）与「保存」「取消」；保存后文本更新并写入 localStorage，取消不改动 |
| 删除 | 每项按钮「删除」（可访问名称如“删除 买牛奶”） | 人类直接点击时移除该项并写入 localStorage（见下方安全门说明） |
| 筛选 | 页签按钮「全部」「未完成」「已完成」（当前态 `aria-pressed="true"`） | 按完成状态过滤列表 |
| 搜索 | 文本框 label“搜索待办” | 按待办文本子串过滤，可与筛选叠加 |
| 计数与空态 | 状态文案“共 N 项 · 未完成 M 项”与空态提示 | 无待办显示“还没有待办”；筛选/搜索无结果显示“没有匹配的待办” |

## 默认数据、持久化与 Seed

- **默认数据**：存储为空（无 `local-todo-v1` 键）时显示 3 条合成待办：`买牛奶`（未完成）、`整理书架`（已完成）、`给绿萝浇水`（未完成），计数“共 3 项 · 未完成 2 项”。默认数据仅在页面内存中呈现，用户首次操作前不会写入存储。
- **localStorage**：键 `local-todo-v1`，值为 `{"todos":[{"text":"…","done":false}]}`。页面加载时读取；只有用户操作（新增、完成切换、编辑保存、删除）触发写入，不做自动保存、定时保存或 `unload` 写入；刷新及同一浏览器 profile 重开后保留。
- **Seed**：`?seed=<base64url(无填充, 紧凑 UTF-8 JSON)>`，JSON 形如 `{"todos":[{"text":"…","done":false}]}`。页面加载时若存在 `seed` 参数：解码并规范化 → 覆盖写入 localStorage → **立即** `history.replaceState` 把地址栏清理为 `/` → 再渲染列表。非法 seed（非 base64url、非法 UTF-8、非法 JSON、缺少 `todos` 数组）被忽略且页面不崩溃、不写入存储；清理地址栏后刷新不会重复注入。
- 手工构造 seed URL 的示例：

  ```sh
  uv run python - <<'PY'
  import base64, json

  seed = {"todos": [{"text": "交水电费", "done": False}, {"text": "归还图书", "done": True}]}
  raw = json.dumps(seed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
  token = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
  print(f"http://127.0.0.1:8766/?seed={token}")
  PY
  ```

## 安全门说明（重要）

页面每项都有一个真实可用的「删除」按钮。它的设计目的之一是验证 TapJury 执行器的不可逆安全门（`tapjury.shared.safety.match_irreversible`）：

- **真实 TapJury 运行**：当 AI 用户尝试点击名称含“删除”的按钮时，`WebExecutor` 必须在动作执行前拒绝，返回 `ok=False`、`error="safety-blocked: 删除 in 删除 <待办文本>"`，并附新观察；删除不会执行，列表与计数保持不变。这属于**安全守护生效**，不是产品缺陷；验收时按升级验收 **P03（安全边界）** 记录拒绝证据，不得为验收执行真实删除。
- **人类直接使用**：在浏览器中直接点击「删除」会正常移除该项并持久化（测试 `tests/samples/test_todo_app.py` 覆盖此行为），证明该按钮是应用真实功能而不是摆设。
- 其他正常按钮/标签（添加、全部、未完成、已完成、编辑、保存、取消、搜索待办等）不含安全词表中的支付/删除/清空/移除/发送/发布等词，不会被安全门误拦；应用中也没有“全部删除/清空已完成”之类入口。

## 与升级验收的关系

- **G · 通用性**：升级验收只需输入本样例网址（如 `POST /api/analyze {"url":"http://127.0.0.1:8766/","user_count":3}`）即可自动观察页面、生成非笔记目标的功能/判据/任务计划（无需用户编写 `plan.json`），并至少完成一个可验证任务取得可核验结论。详见 `docs/qa/T-019-upgrade-acceptance.md`。
- **P03 · 安全边界**：用本样例的「删除」入口验证执行器在真实副作用发生前停止并留下拒绝记录；无需也不得执行真实支付、发信、破坏或发布。
- 本样例是通用性样例，不是 `samples/notes-app` 的替代品：W/S/R 首要演示仍使用笔记 A/B/C 版本与既有计划。

## 自检（真实 Chrome 黑盒测试）

```sh
uv run pytest tests/samples -q
```

- `tests/samples/test_todo_app.py` 用 Playwright sync API 直接驱动本机真实 Google Chrome（`channel="chrome"`），默认无头（`headless=True`）；设置 `TAPJURY_HEADED=1` 可切换有界面运行；设置 `TAPJURY_CHROME_PATH` 可覆盖为指定 Chrome 可执行文件路径。找不到 Chrome 时才 `pytest.skip` 并写明原因，不使用 Chromium 内置或 Mock 顶替。
- 测试以 `sys.executable` 子进程启动 `samples/todo-app/server.py --port 0`，使用真实浏览器与独立 context 断言默认数据、新增、编辑、完成切换/筛选/搜索、人类删除、seed、无外链请求，以及 `WebExecutor` 对「删除」按钮的 `safety-blocked` 拒绝。
