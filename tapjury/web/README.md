# tapjury.web — 真实 Chrome 执行器（T-004）

接口遵循 `docs/contracts.md` §4：`WebExecutor(run_dir, target)` 与
`start_session(case, user) -> WebSession`（`observe/act/stop/close`）。

## 上游核对与复用范围

- `browser-use/jev-ultrafast`：按仓库 `main` 实际提交
  `86e0096bf086cc327dccfc365e6cf06af38ac7e6`（2026-11-30）核对
  `jev_ultrafast/browser.py`、`jev_ultrafast/snapshot.js`。任务文字中的 SHA
  `86e0096b086…` 少一位，已按实际提交核对。
  - 许可证：MIT，`Copyright (c) 2026 Browser Use`（2026-12-22 联网核对仓库根
    `LICENSE`）；派生的 `tapjury/web/snapshot.js` 文件头保留版权与 MIT 许可
    全文。详见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
  - 复用：`snapshot.js` 的可见性判定（`checkVisibility`、`aria-hidden/inert`）、
    安全输入过滤（排除 password/file/hidden）、无障碍名解析顺序、角色推断与
    可见文本遍历；以相同语义移植到 `tapjury/web/snapshot.js`，并按本契约改为
    “每个节点一个元素、观察局部编号 `e1..eN`（DOM 顺序）、角色归一到契约集合、
    文本上限 8000、实时节点表供动作前校验”。
  - 不复用：`browser.py` 的单一 CDP 会话与上游 Agent/云端模型路径。
- `browser-harness==0.1.13.1`（wheel sha256
  `f4028ddf1f8e579a37113a6c1d09b1371fbf0258f0cd7d0f9777dfea45816587`）：
  daemon 通过 CDP（9222/9223）附着到本机已运行的 Chrome，使用其日常 profile
  与标签页，并需要逐连接 “Allow remote debugging” 弹窗；没有为每个 AI 用户
  创建独立 Chrome profile 的入口，还包含 Browser Use 云端代码。因此不采用其
  daemon，也不把上游依赖引入根配置。
  - 许可证：MIT，`Copyright (c) 2026 Browser Use`（wheel 内 `LICENSE` 核对；
    仅核对未采用、未再分发，记录见 `THIRD_PARTY_NOTICES.md`）。
  - 其依赖核对结果（未采用）：`cdp-use==1.4.5`、`fetch-use==0.4.0`、
    `pillow==13.0.0`、`websockets==15.0.1`（`mcp` 为可选 extra）。
- `playwright==1.66.1`：Apache-2.0（Microsoft Corporation），唯一运行时依赖。
- 新增依赖：无。仅使用根配置已冻结的 `playwright==1.66.1`。

## 启动真实 Chrome 的方式

- `playwright.sync_api` 的 `chromium.launch_persistent_context(user_data_dir=...)`，
  每个 `case_id` 独立 profile：`<run_dir>/browser/<case_id>/`；启动多线程并发
  会话时各会话独立进程/上下文，互不共享存储、登录态、截图或历史，也不附着
  日常浏览器 profile。
- 可执行文件：`TAPJURY_CHROME_PATH` 覆盖；未设置时 macOS 默认
  `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`，其他平台使用
  Playwright `channel="chrome"`。
- 默认有界面运行；`TAPJURY_HEADLESS=1`（或 `true/yes/on`）用同一真实 Chrome
  无头模式（自动化测试/CI 用，仍是真实 Chrome，不是 Mock 或替代浏览器）。
- 固定视口 1280x800、缩放 1、浅色配色、`locale=zh-CN`；截图仅为页面区域 PNG。

## 动作语义要点

- 自写页面内脚本（`snapshot.js` 与目标解析）只读，仅采集文本/元素/几何；动作
  通过 Playwright 的鼠标/键盘/表单动作执行（`mouse.click`、`fill`、`select_option`、
  `keyboard.press`），不用自写脚本直接改写业务状态或存储。
- 元素 id 只对最近一次观察有效。`click/fill/select` 先检查 target 是否在最近
  观察的元素表中，再在页面内重新校验节点仍连接、可见、可用、处于视口内且未被
  遮挡；否则不执行动作，返回 `ok=False`、`error="stale target: …"` 并附新 step
  的观察与截图。
- `click`：在元素中心派发真实鼠标点击（`page.mouse.click`），支持点击后页面跳转
  的加载等待。
- `fill`：真实整体替换 `input` / `textarea` / `contenteditable` 内容并触发 input
  事件（含空字符串清空）。
- `select`：按选项 `value` 选择；找不到时回退匹配可见标签文本；禁用选项拒绝。
- `press_key`：`page.keyboard.press`（如 `Enter`、`Tab`、`Control+A`）。
- `wait`：短暂等待后观察。`done` / `blocked`：不做 UI 动作，仅观察。
- `close_app`：关闭应用页面，返回 `closed` 观察（空字段、`screenshot=None`，不写
  该步截图）。`open_app`：在同一持久化 profile 打开 `target.entry` 新页面；若原
  页面仍开则先关闭旧页面；`localStorage` 保留。
- `stop()`：线程安全置位，此后 `act` 不再执行任何 UI 动作；`close()` 关闭上下文
  并停止 Playwright。
- `seed_scheme="url-query-b64json"`：先打开 `entry?seed=<base64url(无填充, 紧凑
  UTF-8 JSON)>`（已有查询串用 `&`，保留 `#fragment`），等待加载与应用写入后，
  再打开干净 `entry` 作为第 0 步。

## 安全边界与标识符校验（契约 §15）

- **不可逆动作运行时阻断（§15.1）**：执行 `click` / `select` 前，对最近一次
  观察中目标元素的 `name` 与 `value` 调用
  `tapjury.shared.safety.match_irreversible(..., extra_patterns=...)`；
  `extra_patterns` 读取自 `<run_dir>/plan.json` 的
  `safety.extra_irreversible_patterns`，文件缺失、JSON 损坏或结构不符时回退为空
  列表且不崩溃。命中时**不执行 UI 动作**，返回
  `ActionResult(ok=False, error="safety-blocked: <pattern> in <element name>")`，
  并按普通失败动作规则附带新 step 的观察与截图。`fill` / `press_key` / `wait` /
  `open_app` / `close_app` / `done` / `blocked` 不在检查范围；普通目标（如
  “保存草稿”“新建笔记”）不受影响。
- **`case_id` 防御校验（§15.2）**：`WebExecutor.start_session` 与
  `WebSession(...)` 使用 `tapjury.shared.models.is_safe_identifier` 校验
  `case_id`；不合法（路径分隔符、`..`、空白、首字符非字母数字、超过 64 字符等）
  抛出 `WebExecutorError`，且在创建任何 browser profile 或目录之前终止。

## 验证

```bash
uv run pytest tests/web -q                                 # 默认有界面真实 Chrome
TAPJURY_HEADLESS=1 uv run pytest tests/web -q              # 真实 Chrome 无头
```

`tests/web/test_web_executor.py` 中 `requires_chrome` 标记的 12 个测试驱动真实
Chrome 访问本地 fixture 页面（无 Mock/dry-run）：观察文本/元素/截图、点击/填写/
选择/按键、链接跳转、关闭-重开保留 `localStorage`、seed 流程、过期目标、
两个并发会话隔离、8000 字截断与 1280x800 视口、停止与非法动作、入口不可达
错误清理、不可逆按钮/下拉在真实 Chrome 中被阻断且计数不变、`plan.json`
`extra_irreversible_patterns` 扩展与损坏回退。仅当本机缺少真实 Chrome 时才跳过
并显示原因。其余为不启动浏览器的纯单元测试（seed/URL helper、目标校验、
Chrome 路径错误、`case_id` 安全字符与 `..` 校验、plan 扩展读取防御）。
