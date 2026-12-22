# TapJury × DeepSeek Harness 接入说明

> **状态声明**
>
> - **已准备**：统一 CLI（`tapjury serve/run/retest/report/handle/stop/status`，含 `run --live` / `retest --live`）、Agent Skill 源文件 `skills/tapjury/SKILL.md`（含 `name`/`description` frontmatter）、本接入说明与可复制安装/撤销命令。
> - **本仓库已自动验证（非宿主实测）**：`tests/cli/**` 使用本地 stub HTTP 服务、假执行器/假模型/假报告构建器以及真实本地 `tapjury serve`（未配置模型的阻塞路径）验证 `serve` 参数转发与退出码、`run --live` 立即输出 `run_id`/`live_url`/`report_url` 与轮询进度、退出码映射、`retest --live` 请求体、已有服务 `runs_dir` 与 `--runs-dir` 一致性校验、`--max-steps` 透传与服务端 400 映射、m-02 拒绝规则，以及自启服务在 CLI 结束（成功/失败/中断）后保持运行并可继续访问 `/api/health`、实况页与报告页、启动前失败时清理与外部已有服务不受影响；`uv run pytest tests/cli -q` 通过不代表真实 Chrome、真实模型或 DeepSeek Harness 宿主已验收。
> - **真实 Chrome + 真实模型端到端 CLI（非宿主实测）**：2026-12-22 在本机运行 `TAPJURY_LIVE_TESTS=1 uv run pytest tests/cli/test_e2e_pending.py -q` 通过（2 passed，59.83s；真实 Chrome 无头模式 `TAPJURY_HEADLESS=1` + 本机默认模型，本地 `samples/notes-app` 的 `run --live` 与 `retest --live`，含退出码 0/1 与报告/对比生成）。该记录证明 CLI live 流程与本地服务/Chrome/模型可联调，**不等于**该宿主的真实会话实测。
> - **宿主内实测：未实测**。本机没有在 DeepSeek Harness 真实会话中记录到 Skill 自动发现/触发、按 Skill 调用 CLI 或内嵌实况页面的实际调用记录，因此 DeepSeek Harness 宿主接入**未实测/未验收**，不能宣称已验收。
> - **实况页前端说明**：`tapjury serve` 的 `/live/<run_id>` 路由按冻结契约提供实况页静态文件；若候选仓库尚未包含 `web/live/**`，该页面路由可能返回 404。此时 CLI 仍会立即输出 `run_id` 与 `live_url`、持续打印终端逐人进度，并在结束后给出报告链接与结构化结果；不得把页面未就绪当作测试通过或失败。

## 1. 统一 CLI 调用方式

在 TapJury 仓库根目录使用 `uv run tapjury ...`；若执行环境已安装 TapJury 命令，则直接使用 `tapjury ...`。默认 `--runs-dir` 为当前工作目录下的 `.tapjury/runs`，跨项目调用时建议显式指定 `--runs-dir`。

```sh
uv run tapjury --version
uv run tapjury --help

# 本地 Web 服务（实况页、报告页与 /api/*）；默认仅绑定回环地址 127.0.0.1:8790
uv run tapjury serve [--host 127.0.0.1] [--port 8790] [--runs-dir DIR] [--allow-remote] \
  [--replay-dir samples/replay-demo]

# 实时实况运行（自动检查/拉起本地服务；立即输出 run_id 与可点击地址）
uv run tapjury run --plan <plan.json> [--runs-dir DIR] --live [--max-steps N] [--json]

# 非 live 运行（不启动服务，直接调用 runner 与报告构建器）
uv run tapjury run --plan <plan.json> [--runs-dir DIR] [--run-id ID] [--max-steps N] [--json]

# live 复测（由 --run 目录 basename 取原 run_id，经本地服务创建新运行；每次一个 --case）
uv run tapjury retest --run <原 run 目录> --case <case_id> --target-version <VER> \
  [--entry URL] [--runs-dir DIR] --live [--max-steps N] [--json]

# 非 live 复测（可重复 --case；原运行目录不被修改）
uv run tapjury retest --run <原 run 目录> --case <case_id> [--case <case_id> ...] \
  --target-version <VER> [--entry URL] [--runs-dir DIR] [--run-id ID] [--max-steps N] [--json]

uv run tapjury report --run <run 目录> [--json]
uv run tapjury handle --run <run 目录> --issue <I-01|U-01> [--undo] [--json]
uv run tapjury stop   --run <run 目录> [--case <case_id>] [--json]
uv run tapjury status --run <run 目录> [--json]
```

### 1.1 `serve` 与 `--live` 行为

- `tapjury serve` 参数：`--host`（仅回环 `127.0.0.1`/`localhost`/`::1`，默认 `127.0.0.1`）、`--port`（默认 `8790`）、`--runs-dir`（默认 `.tapjury/runs`）、`--allow-remote`（仅显式授权非回环目标时使用）、`--replay-dir`（默认仓库内 `samples/replay-demo`）。非回环 `--host` 或参数错误退出码 3，端口绑定失败退出码 4。
- `--live` 服务基址取 `TAPJURY_SERVER_URL`，否则默认 `http://127.0.0.1:${TAPJURY_SERVER_PORT:-8790}`。CLI 先 `GET /api/health`；若已有健康服务，会核对 health 返回的 `runs_dir`（服务端解析后的绝对路径）与本次 `--runs-dir`（`~` 展开并 `resolve()` 后的路径）：一致才复用；不一致、缺少 `runs_dir` 或无法比较时，不复用也不另起第二个服务，直接以退出码 3 报错并提示统一 `--runs-dir` 或设置 `TAPJURY_SERVER_URL` 指向匹配服务（`--json` 时错误只写 stderr，stdout 保持为空/纯 JSON）。不可用时在后台用同一 `--runs-dir` 拉起 `tapjury serve`（独立会话/进程组，stdin/stdout/stderr 不与 CLI 共享）并等待最多 5 秒。
- **自启服务保持运行（T-021 F-05）**：运行结束（成功、失败退出码 1/2/4 或用户中断 SIGINT）后，CLI **不会关闭**自己拉起的 `tapjury serve`；它继续运行以便已打开的实况页看到结束态并直接通过“查看报告”打开报告页与 `/api/runs/<id>/report`。结束时 CLI 打印服务地址（如 `http://127.0.0.1:8790/`）与提示：“本地服务保持运行以便查看实况/报告；如需停止请结束该 tapjury serve 进程”。如需停止，请结束对应的 `tapjury serve` 进程（例如按端口找到 PID 后结束，或查看命令行含 `tapjury serve` 的进程）。下次 `--live` 会先 `GET /api/health` 并复用同一 `runs_dir` 的既有服务，不会重复启动。若自启服务后在启动运行之前即失败（如计划 400、退出码 3），CLI 会关闭该自启服务避免残留；原本已在运行且 `runs_dir` 匹配的外部服务保持不动、不会被终止。
- `run --live` 读取 `--plan` 内容并 `POST /api/runs {"plan": …, "max_steps": N}`；`retest --live` 由 `--run <目录>` basename 取原 `run_id` 并 `POST /api/runs/<原 run_id>/retest {"case_id","target_version","entry","max_steps": N}`。`--max-steps`（默认 20）在 live 下同样生效：CLI 侧与非 live 一致校验为正整数（非正数退出码 3，不联系服务），服务端接受 1–200 并透传给运行子进程；服务端返回 400（如 `invalid_max_steps`）时 CLI 映射为退出码 3 且不重试。
- 请求被受理后 CLI **立即**输出 `run_id`、完整可点击 `live_url`（`{base}/live/<run_id>`）与 `report_url`（`{base}/report/<run_id>`），不等待运行结束；随后轮询 `GET /api/runs/<id>`（≤1 秒）并从 `<runs_dir>/<id>/live/events.jsonl` 输出逐人一行式进度（仅 `case_started`/`status`/`verdict`，不打印任何模型思考或原始输出）；结束后按 `GET /api/runs/<id>/report` 的 `counts` 返回退出码并打印报告路径与 URL。
- `--json` 摘要字段：`run_id`、`run_dir`、`report_json`、`report_md`、`counts`、`exit_code`、`live_url`、`report_url`（非 live 时后两项为 `null`）；`--live --json` 时 stdout 只输出最终 JSON，即时行、逐人进度与结束时的服务保持运行提示（服务地址与停止方式）写到 stderr。
- 退出码（`run`/`retest`，含 `--live`）：`0` 全部必测 PASS；`1` 至少一个必测 FAIL；`2` 无 FAIL 但有 BLOCKED/NOT_RUN；`3` 用法/计划/配置/服务错误（含 `--runs-dir` 位于原运行目录内、已有服务 `runs_dir` 与 `--runs-dir` 不一致或无法比较、`--max-steps` 被服务端拒绝、非回环 `serve --host`）；`4` 运行期基础设施错误（运行 error 且无终态、报告无法生成等）。
- 实况地址只在本机/有权访问的环境有效；不部署公网、不推送、不发布。真实行为与判据以 `report.json` 为准；模拟、Mock、dry-run、测试替身、AI 自述均不能算实机通过。

### 1.2 宿主内实况流程

1. 启动 `run --live`（或 `retest --live`）后，**第一响应立即**在对话中给出：真实 `run_id`、可点击 `live_url`、结束后的 `report_url`、查看进度与停止方式；不得等结束才发链接。
2. 运行中可查看：若 DeepSeek Harness 支持可点击链接或宿主内浏览器，展示同一实况页；否则提供外部浏览器链接与终端逐人进度。**DeepSeek Harness 内嵌实况未实测。** 终端同时输出逐人 `case_started`/`status`/`verdict` 进度；无图形环境仍可读 `--json`/`status`/报告文件。
3. 可停止：`POST /api/runs/<run_id>/stop`（body `{"case_id": null}` 或 `{"case_id":"N-03"}`）或 `uv run tapjury stop --run <runs_dir>/<run_id> [--case <case_id>]`；停止后不再发起新动作，已成立结果保留，未完成记 BLOCKED/NOT_RUN。
4. 结束或中断后回复：可点击报告地址、同一 `run_id`、结构化计数、首要问题与证据、未测范围与恢复条件、单项复测入口（`uv run tapjury retest --run <run 目录> --case <case_id> --target-version <新标签> --runs-dir <runs_dir> --live`）。若服务是本次自启的，它会保持运行：实况页结束后显示“查看报告”，因服务未停止可直接打开；下次 `--live` 会复用同一 `runs_dir` 的服务，停止方式见 CLI 打印的提示（结束对应 `tapjury serve` 进程）。
5. 未获明确修复授权不得修改被测产品；获授权后只改授权范围并按原 `case_id` 复测，再给出新实况与报告，注明原运行与前后结论。
6. 平台声明边界：Web 结论仅限本轮真实 Chrome 实测范围；桌面/Android/iOS 一律 `not_verified`/未支持，不以网页结果或模拟器冒充。

## 2. Skill 源文件与安装位置

- 源文件：本仓库 `skills/tapjury/SKILL.md`。
- DeepSeek Harness 项目内安装路径：`<project>/.agents/skills/tapjury/SKILL.md`（即 Skill 目录 `.agents/skills/tapjury/`）。

### 2.1 复制安装（推荐，最易撤销）

在**目标项目根目录**执行（先把 `TAPJURY_HOME` 改为本仓库检出目录的绝对路径）：

```sh
TAPJURY_HOME="/path/to/TapJury"   # 修改为 TapJury 仓库检出目录
DEST=".agents/skills/tapjury"

if [ -e "$DEST" ] || [ -L "$DEST" ]; then
  echo "已存在 $DEST，未覆盖。请让用户选择：先备份再安装、手动合并，或取消安装。"
else
  mkdir -p "$(dirname "$DEST")"
  cp -R "$TAPJURY_HOME/skills/tapjury" "$DEST"
  echo "已安装到 $DEST"
fi
```

撤销：

```sh
DEST=".agents/skills/tapjury"
if [ -L "$DEST" ]; then
  rm "$DEST"
elif [ -d "$DEST" ]; then
  rm -rf "$DEST"
fi
```

> 撤销只删除安装到项目的 skill 副本；若复制后你手动修改过该目录，先在删除前备份。安装前已存在的同名 skill 本流程从未覆盖。

### 2.2 符号链接安装（与源文件同步，撤销只删链接）

```sh
TAPJURY_HOME="/path/to/TapJury"   # 修改为 TapJury 仓库检出目录
DEST=".agents/skills/tapjury"

if [ -e "$DEST" ] || [ -L "$DEST" ]; then
  echo "已存在 $DEST，未覆盖。请让用户选择：先备份再安装、手动合并，或取消安装。"
else
  mkdir -p "$(dirname "$DEST")"
  ln -s "$TAPJURY_HOME/skills/tapjury" "$DEST"
  echo "已链接到 $DEST"
fi
```

撤销：

```sh
DEST=".agents/skills/tapjury"
if [ -L "$DEST" ]; then
  rm "$DEST"          # 只删除符号链接本身，不删除 TapJury 源文件
elif [ -d "$DEST" ]; then
  echo "$DEST 不是符号链接；确认内容与归属后再手动处理"
fi
```

注意：不要对符号链接使用带尾斜杠的 `rm -rf "$DEST/"`。若目标路径已存在同名目录/链接，上述脚本只提示、不静默覆盖；如需替换，先经用户确认并备份，例如：

```sh
# 经用户明确同意后备份（示例）
mv "$DEST" "$DEST.bak-$(date +%Y%m%d%H%M%S)"
```

### 2.3 读取方式

DeepSeek Harness 是否自动发现并触发 `.agents/skills/tapjury/SKILL.md` 取决于宿主版本与配置；**尚未在 DeepSeek Harness 中实测（未实测）**。若未自动触发，在任务提示中明确要求 Agent：“先读取本项目 `.agents/skills/tapjury/SKILL.md` 并按其流程使用 `tapjury` CLI”。

### 2.4 可选：项目交付规则样例（选择加入，不强制）

以下片段**仅在用户明确同意后**追加到项目自己的规则文件（该 Harness 版本实际支持的项目规则/交付约定文件），不是安装脚本的一部分，也不会由本仓库自动写入用户项目。**自动触发仍依赖 DeepSeek Harness 对 skill/规则的支持，尚未在 DeepSeek Harness 实测。**

```markdown
## TapJury（可选规则样例）
当用户要求用 TapJury 测试本地产品、观看实况/停止运行、查看 TapJury 报告或复测修复时：
1. 先读取本项目的 `.agents/skills/tapjury/SKILL.md` 并遵循其中流程。
2. 启动 `tapjury run --plan <plan.json> --live` 后，第一响应立即给出真实 run_id、可点击实况地址与报告地址；不得等待运行结束才给链接。
3. 运行中提供查看与停止方式（`POST /api/runs/<id>/stop` 或 `tapjury stop`）；结束后汇报报告链接、主要问题、未测范围、恢复条件与单项复测入口。
4. 只有获得明确修复授权后才修改被测产品；按原 case_id 用 `tapjury retest --live` 复测并对比前后证据。
5. 只把真实 Chrome 与真实模型产生的实机证据当作通过依据；模拟、Mock、dry-run、测试替身、脚本回放与 AI 自述不算通过；平台声明不越界。
6. 不覆盖或改动项目已有规则；范围仅限本地测试环境与合成测试数据。
```

## 3. 验证清单

- [ ] `uv run tapjury --version` 输出 `tapjury 0.1.0`。
- [ ] `uv run tapjury --help` 列出 `run`、`retest`、`report`、`handle`、`stop`、`status`、`serve`。
- [ ] `uv run tapjury serve --help` 展示 `--host`、`--port`、`--runs-dir`、`--allow-remote`、`--replay-dir`；非回环 `--host` 返回 3，绑定失败返回 4。
- [ ] Skill 已安装到 `<project>/.agents/skills/tapjury/SKILL.md`；内容与 `TAPJURY_HOME/skills/tapjury/SKILL.md` 一致（复制安装可用 `shasum -a 256` 比对；符号链接可用 `readlink .agents/skills/tapjury` 确认）。
- [ ] 安装前若已存在同名 skill，已由用户选择备份/合并/取消，未静默覆盖。
- [ ] 撤销命令只移除本次安装的副本或链接，重新安装可恢复；源仓库文件不受影响。
- [ ] `uv run pytest tests/cli -q` 通过（**仅为单元/stub/本地服务测试，非宿主实测、非真实模型实机证据**，不得据此宣称 DeepSeek Harness 宿主或实机验收）。
- [x] 真实 Chrome + 真实模型端到端（显式开启，默认 skip）：本机已运行 `TAPJURY_LIVE_TESTS=1 uv run pytest tests/cli/test_e2e_pending.py -q` → `2 passed in 59.83s`（真实 Chrome 无头 + 本机默认模型，notes-app；仍非宿主会话实测）。
- [ ] 在真实 DeepSeek Harness 会话中人工验证 skill 是否被自动发现/触发、是否立即给出实况链接、运行中能否查看/停止并正确读取报告与复测；**当前未实测，待补测并记录**。
- [ ] DeepSeek Harness 内实况页面内嵌/外链行为与外部浏览器链接的访问条件**未实测**。

## 4. 当前未验证与遗留

- DeepSeek Harness 宿主内的实际 Skill 加载、自动触发、实况内嵌与 CLI 调用**尚未实测/未验收**；本页只准备接入说明。
- DeepSeek Harness 的具体项目规则文件位置与自动加载规则未在本次验证中确认；该宿主对 `.agents/skills/` 的自动发现与触发也未实测，请以实际 Harness 版本文档为准且不得覆盖用户已有规则。
- 符号链接在 Windows 或受权限限制环境中的行为未验证，优先使用复制安装。
- 实况页前端 `web/live/**` 由独立任务交付；若候选仓库尚未包含该前端，`live_url` 页面可能暂不可打开，但 CLI 立即输出的链接、终端逐人进度、报告链接与结构化结果仍按契约工作，不得以静态页面或脚本回放冒充实况。
