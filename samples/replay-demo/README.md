# 真实回放快照（本地笔记 · 版本 B · 3 名 AI 用户）

本目录是一份**真实完成运行的真实工件快照**，用于官网“看一次真实回放”与交互式报告/实况回放演示。本版由 T-054 重新生成，替换旧的 `t019-replay-source4` 步骤快照样例：新样例包含真实移动采样（`moves`）、真实 Chrome 活动帧（`live/frames/**`）与 `frame` 实况事件（T-030R R2/R4）。

- **非实时**：数据是已结束运行 `r-20261222T112158Z-97db`（T-054-WB）的只读快照，不是正在运行的测试。服务端以 `source: "replay"` 列出本目录，实况页自动带“回放”徽标；任何“正在测试/直播中”的措辞都不适用于本目录。
- **来源运行**：`run_id = r-20261222T112158Z-97db`，`plan_id = notes-local-B`，目标“本地笔记”版本标签 `B`，入口 `http://127.0.0.1:8765/`，平台 `web`，环境 `local`。
- **真实执行**：2026-12-22T11:21:58Z → 2026-12-22T11:22:28Z（约 31 秒），真实 Google Chrome 无头模式（`TAPJURY_HEADLESS=1`）+ 真实 DeepSeek 模型 `deepseek-chat`（`model_mode = "deepseek"`；凭据仅由进程环境注入，未记录任何令牌或端点值）。三个用户会话各自独立 Chrome profile；`live/events.jsonl` 中的 `hit`/`focus`/`element_box`/`viewport`/`moves` 均由真实执行位置采集，不含模型思考或原始回复。
- **合成数据与脱敏**：仅使用样例的合成测试资料（《读书会》《出门清单》《采购》《行程》等）；全部 13 个文本工件（含本 README）已扫描，主目录绝对路径、邮箱、`sk-` 密钥与 `Bearer` 令牌命中均为 0，环境令牌字面量命中文件数为 0。**不含 `browser/**`**（隔离 Chrome profile 及其日志不会进入本目录）。活动帧与证据截图均为样例页面的真实画面，仅含回环地址与合成文本。
- **结果摘要**：N-01 PASS、N-02 PASS、N-03 FAIL；`counts` = `must_total 3 / attempted 3 / conclusive 3 / pass 2 / fail 1 / blocked 0 / not_run 0`；`issues` 恰 1 项 `I-01`（P0 · `data_loss` · 标题“笔记保存后关闭重开数据回退”，影响 N-03 / U3 · 证据 E08/E09/E11，对应“保存显示已保存但重开后正文回退为旧地点”）；另有 1 条体验观察 `U-01`（保存成功反馈与实际持久化不一致，N-03 第 7 步，证据 E10，不改变判定）。N-01/N-02 操作者以 `done` 结束，N-03 操作者以 `blocked` 结束后由判定为 FAIL。`scope.explore` 列出 E-01 且 `selected=false`（未计入必测）。
- **真实移动（T-030R R4）**：`live/events.jsonl` 共 24 个动作，其中 **16 个动作带非空 `moves`**（共 194 个移动采样点，如点击/输入前的指针轨迹）；旧样例的 0 个 moves 已替换。
- **真实活动画面（T-049/T-051）**：执行器经 CDP `Page.startScreencast`（JPEG q55、≤1280×800、同内容去重、约 200ms 节流、每会话上限 400 帧）在真实页面变化时采集并落盘 `live/frames/<case>/f-0000NN.jpg`，随后写入 `type:"frame"` 实况事件（`data.path` 指向相对帧路径、`data.ts_ms` 为采集 epoch ms）。本样例含 **30 个 `frame` 事件**（N-01 10、N-02 8、N-03 12），对应 **30 个真实 JPEG 帧文件**（全部 1280×800、约 0.64 MiB，位于 `live/frames/N-01/`、`N-02/`、`N-03/`），采集间隔 204–2949 ms（相邻帧无重复内容；等待/静止时不补造帧）。实况页回放收到 `frame` 事件后显示“活动画面”徽标与真实活动帧；`live/events.jsonl` 仍保留观测步骤快照（`evidence/**`）作为步骤级画面。
- **不可用于复测**：回放快照只读，不能发起复测或停止；服务端对回放目录的 `POST /api/runs/<id>/retest` 返回 `400`（`replay_not_retestable`），`/stop` 返回 `404`（非真实运行目录）。本样例已在干净 `runs-dir` 的 `tapjury serve` 上实测核对。

## 目录内容

| 路径 | 说明 |
| --- | --- |
| `plan.json` | 本轮计划快照（`notes-local-B`，3 个必测 N-01–N-03 + 1 个探索 E-01，4 名用户定义，U1–U3 参与本轮） |
| `run.json` | 运行元数据（`run_id=r-20261222T112158Z-97db`、`status=completed`、`model_mode=deepseek`、started/finished） |
| `verdicts.json` | 三个必测案例的判定（N-01 PASS、N-02 PASS、N-03 FAIL + `data_loss` issue） |
| `report.json` / `report.md` | 由真实运行生成的报告（`runtime={"executor":"local-chrome","model_mode":"deepseek"}`；交互式报告页共用同一份数据与证据） |
| `sessions/<case>/{trace.jsonl,session.json}` | 每个用户会话的真实轨迹与结束状态（3 个 case 共 6 个文件；仅供审计；实况/报告界面不展示模型思考） |
| `evidence/<case>/step-XXXX.png` | 真实页面截图（1280×800，合成数据，25 张，共约 0.66 MiB） |
| `live/events.jsonl` | 真实实况事件流（116 条：`run_started` 1 / `case_started` 3 / `status` 27 / `observation` 27 / `action` 24 / `frame` 30 / `verdict` 3 / `run_finished` 1；`seq` 1–116 连续；`run_id` 全部一致；无 `thought`） |
| `live/frames/<case>/f-0000NN.jpg` | 真实 Chrome 活动帧（30 张真实 JPEG，1280×800，N-01 10 / N-02 8 / N-03 12，共约 0.64 MiB；全部由同次真实运行采集，未补造） |

## 新样例关键帧对照（供官网/测试更新）

- 新运行报告的关键帧（N-03）为：**第 7 步 +11s 保存 → 第 8 步 +12s 关闭 → 第 9 步 +13s 重开**；差异 **北门 → 东门**；对应证据 `evidence/N-03/step-0000.png`（E08，初始）、`evidence/N-03/step-0007.png`（E09/E10，保存后“周六在北门集合”+“已保存”）、`evidence/N-03/step-0009.png`（E11，重开后“周六在东门集合”）。
- **待 TJReport 同步**：当前 `web/site/index.html`（以及相关测试）仍硬编码旧样例路径 `samples/replay-demo/evidence/N-03/step-0002.png` 与 `samples/replay-demo/evidence/N-03/step-0014.png`，以及旧文案“保存后 · E13 · +03 秒”“重开后 · E14 · +17 秒”和页面回退 id `t019-replay-source4`。新样例中 `step-0014.png` 不存在（N-03 仅到第 12 步），因此官网证据段会有一个图片 404 并触发“样例暂不可用 · 重试”；`step-0002.png` 虽仍存在且画面与 `step-0007.png` 相同（首次保存反馈，北门+已保存），官方关键帧应改用 `step-0007.png` 与 `step-0009.png`、更新 E 编号与时间，并同步测试与回放回退链接。
- 在实际 `tapjury serve` 上核对（干净 `runs-dir`，详见 `docs/qa/T-054-r2-r4-acceptance.md`）：`/api/runs` 将本目录列为唯一 `source:"replay"` 条目 `r-20261222T112158Z-97db`；官网样例回放动态使用新 `run_id`（链接指向 `/live/r-20261222T112158Z-97db?replay=1` 与 `/report/r-20261222T112158Z-97db`，样例标题“活动画面”）；`/live/r-20261222T112158Z-97db?replay=1` 正常回放 116 条事件（含 30 个真实活动帧），`/report/r-20261222T112158Z-97db` 正常渲染（“本地隔离 Chrome · DeepSeek”）。仅上述官网硬编码证据路径/文案需 TJReport 更新后复拍。

## 本地查看方式

本地 Web 服务默认把本目录作为 `--replay-dir samples/replay-demo`（存在时在 `GET /api/runs` 中以 `source:"replay"` 条目列出）。可直接启动本地服务：

```sh
uv run tapjury serve --port 8790 --runs-dir .tapjury/runs --replay-dir samples/replay-demo
# 官网首页：http://127.0.0.1:8790/
# 回放实况：http://127.0.0.1:8790/live/r-20261222T112158Z-97db?replay=1
# 报告页：  http://127.0.0.1:8790/report/r-20261222T112158Z-97db
```

也可只读取工件文件（`report.md`、`report.json`、`verdicts.json`）离线核对；所有文件均为相对路径引用，不含本机绝对路径。

## 生成与校验方式

本快照由以下真实运行流程生成（T-054；候选 `7b0cb980c5b49914707dff70f53b570013c232ba`）：

1. 启动缺陷样例：`uv run python samples/notes-app/server.py --mode buggy --port 8765`。
2. 启动真实本地服务：`uv run tapjury serve --port 8790 --runs-dir .tapjury/t054/runs --replay-dir samples/replay-demo`。
3. 真实运行（三用户 notes buggy，实况 + 真实 Chrome 无头 + 真实 DeepSeek，源运行即 T-054-WB）：`TAPJURY_HEADLESS=1 TAPJURY_LLM_MODEL=deepseek-chat uv run tapjury run --live --plan samples/notes-app/plans/plan.buggy.json --runs-dir .tapjury/t054/runs --json`（退出码 1；N-01/N-02 PASS、N-03 FAIL；`run_id=r-20261222T112158Z-97db`）。
4. 校验来源运行：`live/events.jsonl` `seq` 1–116 连续、全部 `run_id` 一致、无 `thought`、含真实 `hit`/`focus`/`element_box`/`viewport`/`moves` 与 30 个 `frame` 事件；30 个帧文件均为真实 JPEG（1280×800）且与事件 `data.path` 一一对应；`verdicts.json` / `report.json` / `report.md` 与退出码一致；`run.json.model_mode == "deepseek"`、`report.json.runtime.model_mode == "deepseek"`。
5. 脱敏扫描（13 个文本工件含本 README：主目录绝对路径、邮箱、`sk-`、`Bearer`、环境令牌字面量命中 0）后，仅复制 `plan.json`、`run.json`、`verdicts.json`、`report.json`、`report.md`、`sessions/**`、`evidence/**`、`live/events.jsonl`、`live/frames/**`，排除 `browser/**`；共 68 个文件（67 个工件文件 + 本 README），约 1.4 MiB。

如需重新生成，请使用新的 `--run-id` 在独立运行目录中真实执行后按同样步骤复制；不要手工修改本目录内的工件、帧文件或伪造事件/坐标。验收记录见 `docs/qa/T-054-r2-r4-acceptance.md`。
