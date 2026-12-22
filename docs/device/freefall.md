# T-010 Freefall 桌面执行器核对与接入报告（TJDevice）

**状态：桌面平台 `not_verified`（当前环境 `blocked`，未验证）。T-010 / T-018 均没有进行真实桌面操作，也没有桌面实机证据。**
本机环境被未安装 Freefall.app 与权限条件阻塞，因此按任务要求交付：

- 符合冻结 Executor/Session 协议的**适配器骨架**：`tapjury/device/freefall.py`、`tapjury/device/__init__.py`
- 仅使用假后端（fake backend）的**单元测试**：`tests/device/test_freefall_adapter_unit.py`（测试名均以 `_unit` 结尾，测试文件头明确标注不是实机证据）
- T-018 增量：设备能力状态接口 `tapjury/device/capabilities.py`（`capabilities()`，供 `GET /api/apps/capabilities` 使用）与假探测单元测试 `tests/device/test_capabilities_unit.py`（见第 10 节）
- T-029 v2 增量：在 T-018 字段基础上新增 `missing` / `next_step` / `details` / `verified` 与顶层 `local_executor` 纯数据（见第 10.6 节与 `docs/device/capabilities.md`）
- 本核对报告

v0.1 只有 Web 在真实 Chrome 中实测（`tested_in_this_run`）；桌面 / Android / iOS 一律保持 `not_verified`（桌面当前为 `blocked`）。本报告、代码、测试均不声称桌面已验证。

---

## 1. 上游版本锁定

| 项目 | 值 |
| --- | --- |
| 仓库 | `walidboulanouar/freefall`（MIT） |
| 锁定的 commit SHA | `67d375713405aab12cea4bc5eadab121d822af71` |
| commit 时间 / 标题 | 2026-12-18T07:10:24Z，"Background open tells the model the app stays behind; an everyday requests bench" |
| 分支状态 | GitHub API `refs/heads/main` 在该 SHA；`main` 领先于 tag `v0.3.0`（`8fc22dd0255aebf05d1aa777dd2920ebdcdd472a`，2026-12-17） |
| 源码包 | `https://codeload.github.com/walidboulanouar/freefall/tar.gz/67d375713405aab12cea4bc5eadab121d822af71`，11,616,195 bytes，sha256 `610b2b115532f8505d6ded6236ee02cfb08aa01fb0e1cf83bee3fc30f3a61d9e` |
| 声明版本 | `pyproject.toml`：`freefall` 0.3.0，`requires-python >= 3.11` |

检查方式（2026-12-22）：GitHub API 读取 `commits/main`、`git/refs/heads`、`git/trees?recursive=1` 与部分文件；源码包下载到仓库外的临时目录解压后核对 `README.md`、`pyproject.toml`、`app/`（Swift）、`src/freefall/`（Python brain）、`protocol/`、`clients/`、`.env.example` 等。**未把上游代码放入仓库，未修改全局 git 配置。**

> 网络备注：本机 `git ls-remote https://github.com/...` 连接 `github.com:443` 超时（75 s），`api.github.com`、`raw.githubusercontent.com`、`codeload.github.com`、`github.io` 与 release 下载 URL（HEAD，HTTP 200）可达；GitHub API 在多次查询后出现 `403 rate limit exceeded`。这影响直接 `git clone`，不影响按 SHA 获取源码与核对。

---

## 2. 上游结构与运行方式

### 2.1 组件

- **Freefall.app（macOS 菜单栏应用，Swift 6.0 package，`app/`）**：仅 Apple Silicon，macOS 14+（Intel 不支持）。`Freefall-Info.plist`：bundle id `ai.freefall.app`，`LSUIElement=true`，未启用 App Sandbox（`Freefall.entitlements`），说明需要向其他应用发送 CGEvents 与通过 Accessibility 驱动。README 指出尚未使用 Apple Developer ID 签名，首次打开需在“隐私与安全性”中“仍要打开”；从源码构建若无稳定签名（`make app-stable` / 本地自签名身份），每次重建都会丢权限授权。
- **`freefall-client`（无界面 Swift 客户端）**：与 app 同一套 FreefallClient 栈，可 `connect --mode background|dry-run|guide --target-app NAME --capture app|screen`、`act`、`elements`、`ax`、`locate`、`read`、`doctor`（只做 preflight，不提示权限）。
- **FixtureApp**：上游自带的原生测试小应用（bundle id `ai.freefall.fixture`），用于上游 e2e（`app/scripts/e2e_background.sh`）与 benchmark。
- **Python brain（`src/freefall/`，`freefall` CLI）**：`freefall serve` 在 `ws://127.0.0.1:8765/v1/session` 监听 app 会话，并在 `~/.freefall/control-<port>.sock`（目录 0700）提供 owner-only 本地控制通道；`freefall mcp` 通过该控制通道把 MCP 工具调用转发给唯一已连接的 app 会话。**app 是唯一的实时输入后端**；没有 app 连接时 brain 控制通道返回 `{"offline": true}`，MCP 回退到进程内本地 `Session`（`modes = {"dry-run"}`，自己用本地 `Capturer` 抓全屏），只能 dry-run。多个 app 会话时 MCP 控制报错 `connect only one app for MCP control`。
- **单执行者锁**：`src/freefall/safety/acting.py` 用 `~/.freefall/acting.lock`（flock）保证“同一时间只有一个 agent 在本机操作”；同时有 `freefall ensure...` 风格的提示 "Another Freefall agent is acting on this computer"。

### 2.2 MCP 操作层（`src/freefall/mcp/__init__.py`）

`freefall mcp` 支持 stdio，或 `--http 127.0.0.1:8766` + `FREEFALL_MCP_TOKEN`（≥32 位可打印 ASCII）Bearer 鉴权。工具（源码与实际 `tools/list` 一致）：

| 工具 | 输入 | 作用 |
| --- | --- | --- |
| `freefall_observe` | 无 | 返回最新帧 JPEG（`ImageContent`，`image/jpeg`）+ JSON：`seq`、`label`、`mode`、`tasks` |
| `freefall_act` | `lines: list[str]` | 按顺序把经过校验的命令行送入当前模式的安全门；坐标是 JPEG 像素 |
| `freefall_stop` | 无 | 取消当前任务与待执行命令；恢复需要新帧 |
| `freefall_set_mode` | `mode: dry-run|background|drive|guide` | 仅在空闲时切换模式；drive 同意权限只能由 app 授予 |
| `freefall_run_task` | `text, mode?, provider?, decider?` | 启动模型任务（会调用模型；**TapJury 适配器不得使用**） |
| `freefall_task_status` / `freefall_tasks` | `id` / 无 | 查询任务状态 |
| `freefall_point` | `instruction` | 交给可选的 Dexter 指针模型/服务（**不得使用**） |
| `freefall_decide` | `questions` | 让决策模型对当前屏幕作答（可能调用云端模型；**不得使用**） |

### 2.3 模式（README 与 `server/session.py`）

| 模式 | 行为 | 指针 | 说明 |
| --- | --- | --- | --- |
| `dry-run`（默认） | 规划并展示将执行的输入，**不投递任何输入** | 不动 | CLI 默认 dry-run，必须 `--live` 才实际执行 |
| `background`（app 默认） | 通过 Accessibility 在目标 app 内按/聚焦/输入，否则只向该 app 发送输入 | 不动 | 需要 `target_app`（Private 模式）与 Accessibility；本机无 app 时不可用 |
| `drive` | 使用真实鼠标键盘 | 移动 | 需要 app 显式同意（`drive_consent`）与 Input Monitoring |
| `guide` | 只解释/指示/画图 | 不动 | 客户端在代码层拒绝一切 acting 命令（`GUIDE_VERBS`） |

### 2.4 命令语法与安全门

命令语法（`src/freefall/commands.py`）：`move / click / double / drag / scroll / type / press / hold / release / wait / inspect / say / done / task / note / point / focus / open / copy`、`ink` 绘图与 `#N` 元素命令（`press #N`、`click #N`、`type #N "..."`、`focus #N`）。**没有 shell / exec 动词**；`open` 仅接受应用名/文件夹/`http(s)`/`mailto:` 链接（`open_links.py` 过滤）。坐标命令会被 `commands.MAX_TYPE_CHARS=2000`、`MAX_WAIT_MS=10000`、`MAX_OPEN_CHARS=200` 等限制；`raw()` 拒绝包含换行的命令行。

安全门（`src/freefall/safety/gate.py`，顺序）：

1. **硬拒绝**：危险 shell 文本（如 `curl … | sh`）、向终端输入 `sudo` 类内容、带关闭检查启动 Freefall agent；`text_rules` 覆盖多种混淆（ANSI-C、续行、大小写/引号拆分等）——用于 `type` 输入的文本检查。
2. **始终确认**：删除类组合键、退出 app / 关闭窗口或标签（`CLOSE_COMBOS`，即使 `confirmations=false` 仍确认）、发送快捷键、含换行的输入文本（会在中途按 Return，可能发送消息）。
3. **决策器风险分**：仅针对变更类命令；超时/失败由离线启发式 `decide/local.py` 兜底；只询问不可逆高风险动作（发送消息/邮件、删除、购买支付、输入凭据）。
4. **目标名称底线**：元素名/对话框按钮名含 `Delete`/`Send`/`Submit`/`Pay` 等风险词时即使低分也确认（取消/关闭类按钮除外）。

- 确认流程：brain 向 app 发 `confirm.request`（60 s 倒计时，app 显示带 Cancel/Now 的胶囊）；**无 UI 的客户端拒绝所有 `confirm.request`**（protocol/README）。`confirmations: false` 仅当会话由启动 brain 的 owner app 证明（HMAC owner token）时才能设置。Headless 客户端有 `--confirm yes`（自动同意，本任务**不使用**）。
- 停止与接管：Esc 两次（1 秒内）触发 killswitch 停止一切（`safety/killswitch.py`）；app 的 Stop 按钮；MCP `freefall_stop` 取消当前任务和待执行命令；Drive/Dry-run 下移动鼠标或键盘会中断（listen-only input tap 需要 Accessibility 或 Input Monitoring）；每次动作后等待新帧确认。
- 权限（README 与 Swift `InputReadiness.swift`）：**Screen Recording 与 Accessibility 在所有模式都必须**；无 Accessibility 时客户端会 hold 帧（无法隐藏密码框），模型什么都看不到；Microphone 仅语音；Input Monitoring 仅在系统拒绝 listen-only input tap 时需要（Drive 需要；Esc 两次/接管检测需要 tap）。macOS 27.3+ 把 Accessibility 页面更名为 **System & App Protection Override**（`ControlPermission.swift`）；本机是 macOS 27.2.1，页面名仍是 Accessibility。
- 隐私：密码/安全输入框值不读取；Private 模式只捕获并读取 target app 的窗口，其余遮黑；`--exclude-app` 可按 bundle id 排除；全屏模式（默认）会捕获整个显示器。

### 2.5 模型 / 云端依赖

- Freefall 与模型无关；默认配置 `provider = openrouter:anthropic/claude-haiku-5.5`、`decider = openai:gpt-6-luna`、`stt = openai:gpt-4o-mini-transcribe`，有云 API 路径（OpenAI/Anthropic/Gemini/OpenRouter/DeepSeek/Codex 等）。无 key 时安全决策器回退到离线 `local` 启发式。
- `freefall_act` 路径（`Session.call("act")` → `SessionBrain.raw(lines)`）只做命令行解析、安全门与发送，**不调用 planner provider**；用 `freefall serve --provider fake:demo --decider local` 时全程离线、无云调用。
- `freefall_run_task` / `freefall_decide` / `freefall_point` 会调用模型或外部指针服务；适配器**只允许** `freefall_observe`、`freefall_act`、`freefall_stop`（以及必要时 `freefall_set_mode`），不得调用上述三个工具，也不得写全局配置或使用未授权模型。
- 本任务所有验证均在隔离 `HOME=/tmp/tj-freefall-home*`、无任何 API key 的环境下进行，未向任何模型/云服务发送数据。

---

## 3. 依赖与安装核对

上游 `pyproject.toml` 对运行时依赖做了精确 pin（因会注入输入，刻意锁定）。在仓库外的临时 venv 中验证可安装（**未修改根配置 `pyproject.toml` / `uv.lock`**）：

```text
uv venv /tmp/tj-freefall-venv --python 3.12          # CPython 3.12.15
uv pip install --python /tmp/tj-freefall-venv/bin/python /tmp/tj-freefall-src/freefall-67d3757...
```

结果：安装成功，共 44 个发行包（含 freefall 0.3.0）。关键精确版本：

- `mcp==1.30.0`、`pydantic==2.14.4`、`pydantic-core==2.50.5`、`pydantic-settings==2.16.4`
- `websockets==15.0.1`、`starlette==1.10.0`、`uvicorn==0.57.0`、`httpx==0.29.0`、`anyio==4.16.0`
- `pillow==13.0.0`、`mss==10.2.0`、`msgpack==1.2.4`
- `pyobjc-core==13.1`、`pyobjc-framework-{Cocoa,Quartz,ScreenCaptureKit,ApplicationServices,AVFoundation,CoreMedia,CoreAudio,CoreText}==13.1`（darwin）
- `cryptography==51.0.1`、`cffi==2.1.1`、`PyJWT==2.15.1`、`jsonschema==4.26.0`、`click==8.5.1`、`python-dotenv==1.2.4`、`python-multipart==0.0.34`、`python-socks==3.2.2`、`sse-starlette==3.8.0`、`httpx-sse==0.4.3`、`attrs==26.1.0`、`referencing==0.37.0`、`rpds-py==2026.9.1`、`typing-inspection==0.4.5`、`typing_extensions==4.16.0`、`certifi==2026.11.20`、`h11==0.16.0`、`httpcore==1.0.9`、`idna==3.20`、`annotated-types==0.8.0`、`pycparser==3.12`
- 仅 Windows：`pywin32==312`；可选 extras（本任务未装）：`voice`（`sounddevice==0.5.6`）、`local-stt`（`onnx-asr==0.13.0` 等）。
- Swift / 构建工具：本机已安装 Command Line Tools，`swift --version` 为 Apple Swift 6.4.2（`arm64-apple-macosx27.2.0`）；`app/Package.swift` 要求 Swift tools 6.0、macOS 14+，产物为 `FreefallApp`、`freefall-client`、`FixtureApp`。

**依赖结论**：Python brain 依赖可在临时 venv 安装；但 TapJury 当前根依赖只有 `playwright==1.66.1`，若后续接入真实 MCP 客户端/JPEG→PNG 证据，需要 TJLead 决定新增依赖（例如 `pillow==13.0.0`；MCP 客户端可用 `mcp==1.30.0` 或无依赖的 stdlib JSON-RPC + macOS `sips` 转换）。本任务**未**把任何上游依赖写入根配置。

**TJLead 决定（T-018）**：真实桌面后端被环境阻塞期间**不新增 `pillow` / `mcp` 依赖**；`target.entry` 语义、MCP 观察缺口（文本/元素表/app_state）、无人值守敏感确认、串行调度等子契约定项继续记录在本文件第 4/5/7 节，本阶段只暴露设备能力状态，不实现真实桌面后端。

---

## 4. 本机可行性与阻塞证据

环境：Apple Silicon（`uname -m` = `arm64`），macOS **27.2.1**（Build 26B131；任务文本写 27.2），Darwin 27.2.0，存在 GUI 登录会话（`launchctl print gui/501` active）；显示器 1（主）`1470x956 pt @2x`。所有检查为只读，未改动系统授权/全局配置，未启动 Freefall.app / 未触发 onboarding 或权限弹窗，未操作任何个人窗口或个人文档。

### 4.1 已执行的只读检查与输出

1. **Freefall 未安装**
   - `ls /Applications` / `ls ~/Applications`：无 `Freefall.app`、无 `FixtureApp.app`。
   - `mdfind -name freefall`：无结果。
   - `~/Library/Application Support/Freefall`、`~/.config/freefall`、`~/.freefall`、`~/Library/Logs/Freefall` 均不存在；`command -v freefall` 无结果；无 freefall/FixtureApp 进程。
2. **TCC 权限库只读查询**
   - `sqlite3 -readonly ~/Library/Application Support/com.apple.TCC/TCC.db "select … where client like '%Freefall%'"` → `unable to open database file`（无完全磁盘访问权限，属于受保护数据库；未绕过）。
   - `sqlite3 -readonly "/Library/Application Support/com.apple.TCC/TCC.db" "select … where client like '%Freefall%'"` → 无行（系统库中无 Freefall 记录）。
   - 因 Freefall.app 不存在，macOS 按应用代码签名授予的 Screen Recording / Accessibility 权限也无从存在；app 自身也没写过 `readiness.json`。
3. **`freefall doctor`（隔离 HOME、清空环境变量、无 key；只做 preflight，不提示权限）**

   ```text
   freefall 0.3.0 doctor

   Permissions of your terminal app, the app that runs this terminal (only for
   freefall run here):
     Screen Recording  ok             capture
     Input Monitoring  MISSING        user-input interrupt, Esc x2
     Post events       MISSING        --live injection
     Accessibility     MISSING        AX inspect, --live injection
     Microphone        not asked yet  --voice

   Freefall.app: not found in /Applications or ~/Applications (CLI only).
   ```

   其余输出：无 provider key（全部 missing）；无本地模型服务（ollama/lmstudio/vllm 未运行）；默认 provider `openrouter:anthropic/claude-haiku-5.5` 缺 key；离线 `local` 安全决策器可用。**注意**：这些是运行该终端/宿主应用的权限，不是 Freefall.app 的权限；上游 README 明确说明授予终端的权限对 Freefall.app 无效。当前宿主进程：Screen Recording ok，但 Accessibility、Input Monitoring、Post events 均 MISSING。
4. **MCP 客户端连通性（只做握手与列工具，未调用 observe/act）**
   - 启动 `/tmp/tj-freefall-venv/bin/freefall mcp`（stdio，隔离 HOME），发送 `initialize` + `tools/list`：
     - `serverInfo` = `{"name": "freefall", "version": "1.30.0"}`，`protocolVersion` = `2025-06-18`；
     - 工具列表与源码一致：`freefall_observe`, `freefall_run_task`, `freefall_task_status`, `freefall_tasks`, `freefall_act`, `freefall_point`, `freefall_decide`, `freefall_stop`, `freefall_set_mode`；
     - 输入 schema：`freefall_act` 仅 `lines`；`freefall_set_mode` 仅 `mode`；`freefall_observe`/`freefall_stop`/`freefall_tasks` 无参数。
   - 结论：**MCP 客户端可以连通 Freefall 操作层的 MCP 服务端**（进程启动、握手、工具发现正常）。
5. **本地 brain + 无 app 连接（隔离 HOME；`freefall serve --host 127.0.0.1 --port 18765 --provider fake:demo --decider local`）**
   - 输出 `brain listening on ws://127.0.0.1:18765/v1/session (provider=fake:demo decider=local)`；`~/.freefall/control-18765.sock` 在 0700 目录中创建。
   - 通过 MCP 调用 `freefall_tasks`（`FREEFALL_PORT=18765`）→ 返回 `[]`（hub 无 app 会话，`offline` 后回退本地 dry-run Session）。
   - 调用 `freefall_set_mode("background")` → MCP `isError: true`，文本 `Error executing tool freefall_set_mode: mode unavailable on this client`。
   - 结论：**没有 app 连接时 brain 只支持 dry-run**，不存在可用的真实桌面输入执行层。
6. **安全说明（一次误触的本地全屏抓取）**：探测 `freefall_observe` 在“无 app 的本地回退”路径时，brain 启动了本地 `Capturer` 并返回了一帧**全屏 JPEG**（`seq: 1`，`mode: dry-run`）。这帧是用户桌面的整屏画面，我们**没有保存、没有解码检查、没有用作证据**，随即停止该方向探测。该路径会捕获用户私人窗口，隐私上不可接受；TapJury 不得使用本地全屏回退，真实使用必须走 Freefall.app（或 headless client）绑定单一目标 app 的 Private 模式（`--capture app --target-app`）。
   **TJLead 决定（T-018）**：后续任何就绪/能力探测只允许**只读文件系统/进程检查**，不得再调用 `freefall_observe` 等本地全屏回退路径，不得调用 `freefall_run_task` / `freefall_decide` / `freefall_point`，不得启动 Freefall.app、`freefall` CLI 桌面动作、模型/云调用或触发权限提示。
7. **适配器骨架单测**：T-010 时 `uv run pytest tests/device -q` → `28 passed`（仅假后端单元测试，见第 6 节）；T-018 新增 capabilities 单测后为 `45 passed`（见第 10 节）。

### 4.2 阻塞结论（具体原因）

1. **缺少唯一实时输入后端**：Freefall.app 未安装（`/Applications`、`~/Applications` 均无）；`freefall_act` 通过 MCP 到达的 brain 在无 app 会话时仅 dry-run（`set_mode background` 报 `mode unavailable on this client`），因此不存在可用的真实桌面操作路径。
2. **关键权限未授予 Freefall.app**：Screen Recording 与 Accessibility 在所有模式都必需（无 Accessibility 时客户端 hold 帧，模型无画面，不能按/输入）；Input Monitoring 影响 Esc 两次紧急停止与接管检测（Drive 直接要求）；Voice 才需要 Microphone。当前宿主终端进程 Accessibility / Input Monitoring / Post events 均 MISSING，且这些授权不能转给 Freefall.app；Freefall.app 不存在，无法读取其 `readiness.json`。本任务不得更改系统授权、不得触发无关权限弹窗，也无法代替 owner 点击授权/完成 onboarding。
3. **无法进行真实桌面交互的安全前提**：任务要求“同一时间只有一个 AI 用户在桌面”“只操作自建独立原生测试窗口”“避开用户私人窗口”。在未安装 app、无权限、且无法确认 Private 模式/target app 绑定的情况下，任何真实桌面操作都会越过安全边界。
4. **上游确认机制对自动化的限制（未解决）**：Freefall 对退出/关闭窗口或标签**始终弹确认**（即使关闭 confirmations 也询问），`confirm.request` 需要 app UI 批准，无 UI 客户端一律拒绝。`close_app`（以及任何触发敏感确认的步骤）在无人值守的 TapJury 运行中如何获批、如何保留“敏感动作确认”而不绕过，需要 TJLead/TJDevice 进一步设计（例如仅由 owner 在场执行，或有限测试目标 + 明确批准的确认通道）。
5. **MCP 观察层缺口**：`freefall_observe` 只返回 JPEG + `seq/label/mode/tasks`，**不返回可见文本、可交互元素表/坐标、URL/标题、app 开关状态**；`freefall_act` 的 `#N` 元素引用依赖 brain 侧元素表（客户端经 AX 上报），MCP 客户端拿不到该表；而 TapJury 契约要求 `elements`、`text`、`app_state` 与 **PNG** 截图（`evidence/<case_id>/step-<step:04d>.png`）。因此适配器需要额外来源或上游扩展（元素表/文本暴露、JPEG→PNG 转换），当前只能标记未验证。
6. **桌面计划约定缺口**：`target.entry` 对桌面应表示应用名/bundle id（如 `FixtureApp` / `ai.freefall.fixture`）还是启动路径，`seed_scheme`（桌面不支持 `url-query-b64json`，应为 `none` 且无 `user.seed`）等需 TJLead 明确；适配器骨架选择拒绝任何 seed。
   （T-018 更新：该子契约与其余桌面子契约项仍保留为待决文档项，本阶段不实现；依赖新增亦暂缓，见第 3 节 TJLead 决定。）
7. **并发限制**：TapJury 运行器默认最多 3 个 case 并发；Freefall 只有一个 app 会话可供 MCP 控制（`connect only one app for MCP control`）且有 `acting.lock` 单执行者锁。桌面 case 必须串行化（“同一时间一个 AI 用户”）；这需要执行器/运行器层调度约定（本任务未改 core）。
8. **TCC 状态读取受限**：用户 TCC 数据库不可只读打开（无完全磁盘访问），无法直接列举 Freefall 授权；只能依赖 Freefall.app 写入的 `readiness.json`（当前不存在）。

---

## 5. 恢复条件（需要 owner / TJLead 做什么）

1. **安装并首次启动 Freefall.app**（任选其一，均需 owner 操作；本任务未执行）：
   - 官方 DMG / 一行安装脚本（`https://walidboulanouar.github.io/freefall/install.sh`，release 下载 URL HEAD 可达 200）；或
   - 从锁定 commit 源码构建：`make app`（需要 Swift CLT，本机已有 6.4.2；`make app` 会创建本地签名身份，避免重建丢权限）→ `open app/build/Freefall.app`。
   - 首次打开若被 Gatekeeper 拦截，需 owner 在“隐私与安全性”点“仍要打开”；完成 onboarding（选择模型/key 或 Demo/Local；接受数据披露）。**不要用未授权云模型**：TapJury 场景建议 offline `local` 决策器 + 仅用 MCP `observe/act/stop`。
2. **向 `Freefall`（不是终端）授予权限**（System Settings > Privacy & Security）：
   - Screen & System Audio Recording（授予后需 Quit & Reopen）；
   - Accessibility（macOS 27.3+ 名为 System & App Protection Override；本机 27.2 为 Accessibility）；
   - Input Monitoring（若系统拒绝 listen-only tap；Esc 两次停止与 Drive 需要）；
   - Microphone 仅语音需要；T-010 的 `freefall_act` 纯文本命令可不需要。
3. **验证 app 自身就绪**：`cat ~/Library/Application\ Support/Freefall/readiness.json` 中 `screen_recording: true`、`accessibility: true`、`problems: []`（且 `freefall doctor` 的 “Freefall.app's own permissions” 均 ok）。app 会写 `readiness.json`，字段格式：
   `{"version":1,"checked_at":"…","app_path":"/Applications/Freefall.app","screen_recording":true,"screen_frames_seen":true,"accessibility":true,"microphone":"allowed","model_key":"…","provider":"…","talk_shortcut_problem":null,"problems":[]}`。
4. **连接唯一 app 会话并限定目标 app**：启动 Freefall.app（或 `freefall serve --provider fake:demo --decider local` 后让 app 连接）；确保只连接一个 app 会话；目标限定为自建本地测试窗口（如 FixtureApp 或 TapJury 自建窗口），使用 Private 模式 / `--target-app`，不得使用全屏捕获与个人窗口。
5. **架构与依赖决策（TJLead）**：
   - 是否批准为真实 MCP 后端新增依赖：`pillow==13.0.0`（JPEG→PNG，或改用 macOS 自带 `sips` 避免新依赖）、MCP 客户端方案（`mcp==1.30.0` 或 stdlib JSON-RPC stdio）；
   - 是否推动上游/本地扩展以暴露元素表、可见文本、app 状态、坐标；或由 TJDevice 另建最小观察通道（如 `freefall-client ax/elements` 无 UI 客户端 + Accessibility，但仍需权限）；
   - 敏感动作确认（退出/关闭 app）在自动化中如何获得 owner 批准；
   - 桌面 `target.entry` 语义与串行调度；桌面平台状态从 `not_verified` 升为 `tested_in_this_run` 需要真实运行证据、TJLead 修改 `docs/contracts.md`（§12 禁止未经实测宣称），报告 `tapjury/report/build.py` 目前固定把 desktop 标为 `not_verified`，修改超出 TJDevice 范围。
   - **T-018 决定（TJLead）**：上述依赖新增（`pillow`/`mcp`）暂缓；`target.entry` 语义、观察缺口、敏感动作确认、串行调度继续作为文档化子契约项；本阶段只暴露设备能力状态，不实现真实桌面后端；Freefall.app 安装与 TCC 授权只能由 owner 操作，任何探测不得绕过或更改系统授权。

---

## 6. 交付的适配器骨架

文件：`tapjury/device/__init__.py`、`tapjury/device/freefall.py`（标准库实现，**无新增依赖**）；测试：`tests/device/test_freefall_adapter_unit.py`。

- **`FREEFALL_PINNED_COMMIT` / `FREEFALL_UPSTREAM_REPO` / `FREEFALL_MCP_TOOLS` / `FREEFALL_MODES`**：锁定上游事实，便于回归核对。
- **`DESKTOP_PLATFORM_STATUS = "not_verified"`**、`platform_support_declaration()`：桌面/Android/iOS 保持 `not_verified`；不含 `tested_in_this_run`。
- **`probe_freefall_readiness()`**：只读探测 `/Applications/Freefall.app`、`~/Applications/Freefall.app`（可用 `TAPJURY_FREEFALL_APP` 覆盖）、`freefall` CLI（`TAPJURY_FREEFALL_BIN`）、`~/Library/Application Support/Freefall/readiness.json`（按上游 `app_status.py` 相同的 version 1 校验）；不启动 app、不抓屏、不提示权限、不改配置。输出 `blockers`（未装 app、未记录权限、Screen Recording/Accessibility 未授权、app 报告的 problems）。
- **`FreefallExecutor(run_dir, target)`**：符合冻结 `Executor` 形状；拒绝 `platform != "desktop"`、空 `target.entry`、任何 seed（`seed_scheme != "none"` 或 `user.seed` 非空，抛 `FreefallUnavailableError`）。`start_session(case, user)`：
  - readiness 未就绪 → 抛 `FreefallUnavailableError`，消息包含具体 blockers（运行器会记为 `executor_error` → BLOCKED，原因可见）；
  - 即使本地就绪 → 仍抛 `FreefallUnavailableError` 说明真实 MCP 后端未实现且桌面未验证。**永远不会用假会话冒充真实执行**。
- **`FreefallFrame` / `FreefallBackend`（Protocol）**：真实 MCP 后端的边界，仅映射 `freefall_observe` / `freefall_act` / `freefall_stop`；明确要求 PNG 截图字节（拒绝 JPEG 冒充 PNG），并把文本/元素/app_state 的缺口写在契约里，等待真实后端补齐。
- **`FreefallSession(run_dir, target, case_id, backend)`**：符合冻结 `Session` 形状（`case_id`、`observe`、`act`、`stop`、`close`）：
  - `observe`: 开放状态必须保存 PNG 到 `evidence/<case_id>/step-<step:04d>.png`（`RunPaths`），校验 PNG 魔数，`text` 截断到 8000；closed 帧返回空字段、`screenshot=None`；
  - `act`: 先 `Action.validate()`；`done`/`blocked` 不调 `act` 仅观察；**Dry-run / Guide 模式下任何 UI 动作返回 `ok=False` 且 error 说明没有真实 UI 动作**（dry-run 永不当作通过）；元素目标必须属于最近一次观察（否则 `stale target:` 且不调用后端）；`close_app` 映射 `press cmd+q`（上游总会确认；未关闭则 `ok=False` 说明），`open_app` 映射 `open "<target.entry>"`（要求 Private/目标 app）；后端异常/用户级失败返回 `ok=False` 不抛；
  - `stop()`：设置停止标志并调用后端 `freefall_stop`；之后 `act` 返回 `ok=False, error="session stopped"`；
  - `close()`：幂等释放。
- **`action_to_freefall_lines(action, app_entry)` / `element_ref` / `normalize_freefall_key`**：严格单步映射，只产生允许的动词 `{click, type, press, wait, open}`；`eN → #N`；`fill → type #N "…"`（转义 `\` 和 `"`，拒绝换行/控制字符/超过 2000 字符）；`select` 无经验证映射直接拒绝；`press_key` 映射常用键与修饰键组合（Enter→return、Backspace→delete、Cmd+A→cmd+a、`+`→plus 等）；所有输出行不得含换行。Freefall 语法本身没有 shell 动词，映射层也用白名单兜底，**不产生任意 shell**。
- **单测（假后端，仅单元测试）**：28 个用例，覆盖 readiness 探测（缺失/权限缺失/就绪/损坏 JSON）、executor 拒绝路径（非 desktop、空 entry、seed、未就绪、即使就绪也不返回假会话）、平台声明、映射白名单/转义/换行拒绝/键名、observe PNG 证据与文本截断、closed 帧、JPEG 冒充 PNG 拒绝、dry-run/guide 不报告真实动作、stale target、click/fill/press_key/wait/select、close/reopen、确认未获批、后端异常、done/blocked、stop、close 幂等。测试文件头与类 docstring 明确标注是 **fake、非实机证据**。

---

## 7. 接入清单（全部待真实环境逐项完成并留证）

- [ ] Freefall.app 已安装（记录来源、版本、签名方式）且 `readiness.json` 显示 `screen_recording: true`、`accessibility: true`、`problems: []`。
- [ ] `freefall doctor` 的 “Freefall.app's own permissions” 全部 ok；记录权限页面名称（27.2 为 Accessibility；27.3+ 为 System & App Protection Override）。
- [ ] 确认单一 app 会话、单一 AI 用户；记录实际启动参数（建议 `--provider fake:demo --decider local`，无云模型、无全局配置修改）；确认 `freefall_set_mode` 可进入 `background`。
- [ ] 实现真实 MCP 后端（仅 `freefall_observe` / `freefall_act` / `freefall_stop`；绝不用 `run_task` / `decide` / `point`；校验返回的 mode 与 target app 作用域）。
- [ ] 解决 MCP 观察缺口：获取可见文本/可交互元素/坐标/app_state（上游扩展或 `freefall-client elements` 等），把 `freefall_observe` 的 JPEG 转成契约 PNG（决定依赖）。
- [ ] 验证动作映射与坐标/元素编号一致；验证敏感动作确认（发送/删除/支付/凭据/退出关闭）始终保留且不会被绕过；验证 `freefall_stop` 与 Esc 两次紧急停止、手动中断。
- [ ] 自建独立原生测试窗口（非个人文档）：验证 observe / click / type / close-reopen / screenshot；验证错误窗口保护、无权限场景、运行中停止；每步检查目标、焦点、显示缩放（本机 2x）与动作后可见状态。
- [ ] 记录真实运行证据（轨迹、截图、命令输出）；**只有真实证据存在后**，才可由 TJLead 更新报告/契约中的平台状态（当前 `tapjury/report/build.py` 固定 desktop=`not_verified`，超出 TJDevice 范围）。
- [ ] 确定桌面 case 串行调度、`target.entry` 约定与 seed 拒绝规则。

---

## 8. 明确未验证 / 未做的事情

- 未运行任何真实桌面操作；未做 observe/click/type/close-reopen/screenshot 实机验证；未运行 FixtureApp 或任何真实测试窗口；未保留桌面截图证据。
- 未安装 Freefall.app、未构建/启动 Freefall.app 或 `freefall-client`、未修改系统授权或全局配置、未触发权限弹窗、未操作个人窗口或文档、未使用任何云模型/API key/外部服务。
- 未验证 `freefall_mcp` 与真实 app 会话的端到端路径（只验证了无 app 时的握手/tools-list 与 dry-run 回退）。
- 未验证 Freefall 在 macOS 27.2.1 上的真实捕获/输入兼容性、Esc 两次停止、确认胶囊、Private 模式窗口范围、显示缩放 2x 下的坐标映射。
- 桌面（及 Android/iOS）平台状态保持 `not_verified`；`tests/device` 中的假后端测试不是实机证据。

---

## 9. 复现命令（只读 / 临时目录）

```bash
# 取源码（仓库外临时目录）
mkdir -p /tmp/tj-freefall-inspect && cd /tmp/tj-freefall-inspect
curl -sSL -o freefall.tar.gz \
  https://codeload.github.com/walidboulanouar/freefall/tar.gz/67d375713405aab12cea4bc5eadab121d822af71
shasum -a 256 freefall.tar.gz   # 610b2b115532f8505d6ded6236ee02cfb08aa01fb0e1cf83bee3fc30f3a61d9e
mkdir -p /tmp/tj-freefall-src && tar -xzf freefall.tar.gz -C /tmp/tj-freefall-src

# 临时 venv 安装（不改仓库根配置）
uv venv /tmp/tj-freefall-venv --python 3.12
uv pip install --python /tmp/tj-freefall-venv/bin/python \
  /tmp/tj-freefall-src/freefall-67d375713405aab12cea4bc5eadab121d822af71

# 只读权限/环境核对（隔离 HOME，无 key）
mkdir -p /tmp/tj-freefall-home
env -i HOME=/tmp/tj-freefall-home PATH=/usr/bin:/bin:/usr/sbin:/sbin \
  FREEFALL_DATA_DIR=/tmp/tj-freefall-home/.freefall \
  /tmp/tj-freefall-venv/bin/freefall doctor

# MCP 握手与工具列表（不调用 observe/act）
/tmp/tj-freefall-venv/bin/freefall mcp   # 发送 initialize + tools/list（见 tests 外的探测脚本；临时文件已清理）

# TapJury 单测
uv run pytest tests/device -q
```

临时源码/venv 均在仓库外；验证结束后清理。仓库内只包含允许范围内的文件。

---

## 10. T-018：设备能力状态接口 `tapjury.device.capabilities()`

契约来源：`docs/contracts-live.md` §8（`GET /api/apps/capabilities` 的数据源）。
实现：`tapjury/device/capabilities.py`，由 `tapjury/device/__init__.py` 导出 `capabilities()`；单测：`tests/device/test_capabilities_unit.py`。

### 10.1 返回结构与字段

`capabilities()` 返回三个平台条目，每个条目严格只有 `status`、`via`、`reason`、`recovery` 四个字符串字段（T-029 v2 在此之上新增字段，旧字段保持不变；见第 10.6 节与 `docs/device/capabilities.md`）：

```json
{
  "desktop": {"status": "blocked|not_verified|ready", "via": "freefall", "reason": "…", "recovery": "…"},
  "android": {"status": "not_verified", "via": "appium", "reason": "…", "recovery": "…"},
  "ios": {"status": "not_verified", "via": "appium", "reason": "…", "recovery": "…"}
}
```

- `status ∈ {blocked, not_verified, ready}`（`CAPABILITY_STATUSES`）；`via` 桌面固定 `freefall`，Android/iOS 固定 `appium`；`reason` 与 `recovery` 恒为非空中文说明，供官网/启动台如实展示缺失条件与继续入口。
- `CAPABILITY_PLATFORMS = ("desktop", "android", "ios")`；每次调用返回新字典，调用方修改不会污染后续结果。

### 10.2 状态语义（如实区分，不夸大）

- **`blocked`**：本机缺少必要前提——未安装 Freefall.app、`readiness.json` 缺失/不可读、`readiness.json` 记录 Screen Recording 或 Accessibility 为 false、app 报告 problems、或确认 Input Monitoring 未授予。`reason` 逐项列出缺失条件，`recovery` 给出需要 owner 安装/授权的步骤。
- **`not_verified`**：
  - 本机 Freefall 前提看起来已满足（app 存在、`readiness.json` 显示 Screen Recording + Accessibility 为 true 且无 problems），但真实 Freefall MCP 后端尚未实现、没有真实桌面运行验证证据（这是当前代码的默认：`FREE_FALL_BACKEND_VERIFIED = False`）；
  - 或后端已标记验证但 Input Monitoring 尚未确认（Esc 两次紧急停止/接管检测需要）。
  - **不会仅凭文件存在就返回 `ready`**；`ready` 必须同时满足：app 已安装 + readiness.json 权限记录正常（Screen Recording/Accessibility/无 problems）+ Input Monitoring 已确认 + 真实后端已实现并验证。
- **`ready`**：仅上述全部条件满足时才返回。当前阶段 `FREE_FALL_BACKEND_VERIFIED = False`，生产调用 `capabilities()` **不可能**返回 `ready`；单测通过注入假 readiness 快照与 `backend_verified=True, input_monitoring=True` 覆盖 `ready` 分支，明确标注为单元测试、**不是实机证据**。
- **Android / iOS**：固定 `not_verified`（Appium 真机执行器未接入与验证；缺真实设备/硬件/签名/授权），`reason`/`recovery` 分别说明各自条件；Web 结果不冒充移动端，Android 结果也不能代替 iOS。

### 10.3 本机实际输出（2026-12-22，只读探测）

```json
{
  "desktop": {
    "status": "blocked",
    "via": "freefall",
    "reason": "桌面执行器被阻塞：未安装 Freefall.app（/Applications 或 ~/Applications 不存在；Freefall.app 是 Freefall 唯一的实时输入后端）；无法确认 Freefall.app 的 Screen Recording、Accessibility（macOS 27.3+ 名为 System & App Protection Override）与 Input Monitoring 授权：readiness.json 不存在（Freefall.app 未安装，权限无从授予）。",
    "recovery": "请由设备 owner 安装并首次启动 Freefall.app（官方 DMG/install.sh 或从锁定提交源码 make app），在“系统设置 > 隐私与安全性”中向 Freefall（不是终端）授予 Screen Recording、Accessibility（macOS 27.3+ 名为 System & App Protection Override）与 Input Monitoring（Esc 两次紧急停止/接管检测需要）；授予 Screen Recording 后退出并重新打开 Freefall.app，确认 ~/Library/Application Support/Freefall/readiness.json 的 screen_recording 与 accessibility 为 true 且 problems 为空，再实现并验证真实 Freefall MCP 后端（详见 docs/device/freefall.md）。"
  },
  "android": {
    "status": "not_verified",
    "via": "appium",
    "reason": "Android 真机执行器尚未接入与验证（Appium，未验证）：当前没有已连接并授权的真实 Android 设备、目标 App/测试构建与签名条件；Web 结果不能代替 Android 真机验证。",
    "recovery": "准备真实 Android 设备并开启开发者选项/USB 调试，安装并授权 Appium 与目标 App（或可安装的签名测试构建），在 tapjury/device 接入 Appium 执行器并完成真实设备运行验证与实机证据后，才可标为已验证；详见后续 Appium 验证报告（docs/device/）。"
  },
  "ios": {
    "status": "not_verified",
    "via": "appium",
    "reason": "iOS 真机执行器尚未接入与验证（Appium，未验证）：当前没有已连接并授权的真实 iPhone/iPad、已签名目标 App/测试构建与信任配置；Web 或 Android 结果不能代替 iOS 真机验证。",
    "recovery": "准备真实 iOS 设备、已签名并可信任的测试构建与 Appium/WebDriverAgent 环境，在 tapjury/device 接入 Appium 执行器并完成真实设备运行验证与实机证据后，才可标为已验证；详见后续 Appium 验证报告（docs/device/）。"
  }
}
```

### 10.4 只读、幂等、无副作用

- 仅复用 `probe_freefall_readiness()` 做**只读文件系统/进程检查**：`/Applications/Freefall.app`、`~/Applications/Freefall.app`（可用 `TAPJURY_FREEFALL_APP` 覆盖）、`freefall` CLI 路径（`TAPJURY_FREEFALL_BIN` / `PATH` 查找）与 `~/Library/Application Support/Freefall/readiness.json`。不创建文件/目录，不改配置。
- 不启动 Freefall.app、`freefall` CLI 或任何子进程；不调用 Freefall MCP 工具（不调用本地全屏回退 `freefall_observe`，也不调用 `freefall_run_task` / `freefall_decide` / `freefall_point` / `freefall_set_mode`）；不抓屏、不访问网络、不做模型/云调用、不触发权限提示、不改系统授权。`capabilities.py` 源码不含 subprocess/urllib/socket/桌面捕获路径（单测做源码扫描防回归）。
- 幂等、快速；连续调用结果一致且返回独立字典；当前机器无 Freefall.app 时结果稳定为 desktop=`blocked`、Android/iOS=`not_verified`。

### 10.5 验证结果

- T-018 后 `uv run pytest tests/device -q` → `45 passed`（T-010 适配器骨架 28 个 + T-018 capabilities 17 个；全部为假后端/假探测单元测试，**不是实机或真实设备证据**）。
- `uv run pytest tests/shared -q` → `35 passed`（未修改共享契约，无回归）。
- T-018 未新增依赖（无 `pillow`/`mcp`），未修改根配置，未进行任何真实桌面/移动设备操作；桌面状态 `blocked`/`not_verified`，Android/iOS `not_verified`。

### 10.6 T-029 v2：App / 设备状态结构化与本地执行器连接语义

完整数据契约见 `docs/device/capabilities.md`；此处仅记录与 T-018 的差异：

- 三个平台条目在保留旧字段 `status` / `via` / `reason` / `recovery`（类型、取值、语义完全不变）的基础上新增：
  - `missing: list[str]`：可渲染的具体缺项列表；桌面复用真实缺失前提（未安装 Freefall.app、缺少 readiness.json、Screen Recording / Accessibility / Input Monitoring 权限），Android/iOS 列出真实设备与授权、已签名并可信任的测试构建、Appium/驱动环境、真机执行器未接入；无阻塞项时为 `[]`。
  - `next_step: str`：下一步可执行动作（`blocked`/`not_verified` 非空；`ready` 为“无需操作……”）。
  - `details: str`：折叠区技术诊断（app 是否安装、readiness.json 状态、权限状态、problems、后端验证标记、探测阻塞项、提示），已脱敏，不含个人绝对路径或密钥。
  - `verified: bool`：是否已有真实设备/真机运行证据；生产默认恒为 `false`（`FREE_FALL_BACKEND_VERIFIED=False`，Android/iOS 恒 `false`），仅单测注入的桌面假就绪分支为 `true`（明确标注为单元测试注入，**不是实机证据**）。
- 新增顶层 `local_executor` 纯数据（与 `desktop`/`android`/`ios` 同级）：
  - `required: true`、`note`、`detect` 使用 TJLead 指定文案：访客的 localhost、桌面 App 与真机只经访客本人连接的本地 TapJury 执行器运行，云服务不代访客访问本机目标；检测语义为本地 serve `GET /api/health` 的 `public=false` → 本地执行器、`public=true` → 云端执行器。
  - 设备层只返回数据：不做网络检测、不实现云端—本地互联、不访问任何本机目标。
- 仍为只读、幂等、无副作用；不启动 Freefall.app/freefall CLI、不调用任何 Freefall MCP 工具、不抓屏、不联网、不触发权限提示、不改系统授权。
- 单测 `tests/device/test_capabilities_unit.py` 已覆盖新字段结构与类型、`local_executor` 精确键值/纯数据、假探测阻塞缺项与 `next_step`、假就绪分支、生产 `verified=False`、脱敏与新鲜副本；全部为假探测单元测试，**未进行真实桌面或真实设备验证**。本机生产输出仍为 desktop=`blocked`、Android/iOS=`not_verified`、三平台 `verified=false`。
