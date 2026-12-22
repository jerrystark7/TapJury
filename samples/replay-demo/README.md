# 真实回放快照（本地笔记 · 版本 B · 3 名 AI 用户）

本目录是一份**真实完成运行的真实工件快照**，用于官网“看一次真实回放”与交互式报告/实况回放演示。

- **非实时**：数据是已结束运行 `t019-replay-source4` 的只读快照，不是正在运行的测试。服务端以 `source: "replay"` 列出本目录，实况页自动带“回放”徽标；任何“正在测试/直播中”的措辞都不适用于本目录。
- **来源运行**：`run_id = t019-replay-source4`，`plan_id = notes-local-B`，目标“本地笔记”版本标签 `B`，入口 `http://127.0.0.1:8765/`，平台 `web`，环境 `local`。
- **真实执行**：2026-12-22T04:08:11Z → 2026-12-22T04:08:37Z（约 26 秒），真实 Google Chrome 159.0.8154.113（`TAPJURY_HEADLESS=1` 无头模式）+ 真实模型 `deepseek-flash[1m]`（经本机已配置的 Anthropic 兼容端点；未记录任何令牌或端点值）。三个用户会话各自独立 Chrome profile，`live/events.jsonl` 中的 `hit`/`focus`/`element_box`/`viewport` 坐标均由真实执行位置采集，不含模型思考或原始回复。
- **合成数据与脱敏**：仅使用样例的合成测试资料（如《读书会》《出门清单》《采购》）；全部文本工件已扫描，主目录绝对路径、邮箱、`sk-` 密钥与 `Bearer` 令牌命中均为 0。**不含 `browser/**`**（隔离 Chrome profile 及其日志不会进入本目录）。
- **结果摘要**：N-01 PASS、N-02 PASS、N-03 FAIL；`counts` = `must_total 3 / attempted 3 / conclusive 3 / pass 2 / fail 1 / blocked 0 / not_run 0`；`issues` 恰 1 项 `I-01`（P0 · `data_loss` · 影响 N-03 / U3 · 证据 E12/E13/E14，对应“保存显示已保存但重开后正文回退为旧地点”）；另有 2 条体验观察 `U-01`、`U-02`（不改变判定）。`scope.explore` 列出 E-01 且 `selected=false`（未计入必测）。
- **不可用于复测**：回放快照只读，不能发起复测或停止；服务端对回放目录的 `POST /api/runs/<id>/retest` 返回 `400`（`replay_not_retestable`），`/stop` 返回 `404`（非真实运行目录）。

## 目录内容

| 路径 | 说明 |
| --- | --- |
| `plan.json` | 本轮计划快照（`notes-local-B`，3 个必测 N-01–N-03 + 1 个探索 E-01，4 名用户定义，U1–U3 参与本轮） |
| `run.json` | 运行元数据（`run_id=t019-replay-source4`、`status=completed`、started/finished） |
| `verdicts.json` | 三个必测案例的判定（N-01 PASS、N-02 PASS、N-03 FAIL + `data_loss` issue） |
| `report.json` / `report.md` | 由真实运行生成的报告（交互式报告页共用同一份数据与证据） |
| `sessions/<case>/{trace.jsonl,session.json}` | 每个用户会话的真实轨迹与结束状态（仅供审计；实况/报告界面不展示模型思考） |
| `evidence/<case>/step-XXXX.png` | 真实页面截图（1280×800，合成数据，27 张，共约 0.7 MB） |
| `live/events.jsonl` | 真实实况事件流（96 条：`run_started` → 各 case `case_started`/`status`/`observation`/`action`/`verdict` → `run_finished`；`seq` 1–96 连续；`run_id` 全部一致；无 `thought`） |

## 本地查看方式

本地 Web 服务默认把本目录作为 `--replay-dir samples/replay-demo`（存在时在 `GET /api/runs` 中以 `source:"replay"` 条目列出）。在当前基线（`tapjury serve` 子命令尚未合入时）可直接启动本地服务：

```sh
uv run python -m tapjury.server --runs-dir .tapjury/runs --port 8790
# 官网首页：http://127.0.0.1:8790/
# 回放实况：http://127.0.0.1:8790/live/t019-replay-source4?replay=1
# 报告页：  http://127.0.0.1:8790/report/t019-replay-source4
```

也可只读取工件文件（`report.md`、`report.json`、`verdicts.json`）离线核对；所有文件均为相对路径引用，不含本机绝对路径。

## 生成与校验方式

本快照由以下真实运行流程生成（T-015 实况页与执行器几何采集合入 main 后）：

1. 启动缺陷样例：`uv run python samples/notes-app/server.py --mode buggy --port 8765`。
2. 真实运行：`TAPJURY_HEADLESS=1 uv run tapjury run --plan samples/notes-app/plans/plan.buggy.json --run-id t019-replay-source4 --json`（退出码 1；N-01/N-02 PASS、N-03 FAIL）。
3. 核对 `live/events.jsonl`：完整事件序列、真实 `hit`/`focus`/`element_box`/`viewport`、无 `thought`；`verdicts.json` / `report.json` / `report.md` 与退出码一致。
4. 脱敏扫描（文本工件：主目录绝对路径、邮箱、`sk-`、`Bearer` 命中 0）后，仅复制 `plan.json`、`run.json`、`verdicts.json`、`report.json`、`report.md`、`sessions/**`、`evidence/**`、`live/events.jsonl`，排除 `browser/**`。

如需重新生成，请使用新的 `--run-id` 在独立运行目录中真实执行后按同样步骤复制；不要手工修改本目录内的工件或伪造事件/坐标。说明与验收计划见 `docs/qa/T-019-upgrade-acceptance.md`。
