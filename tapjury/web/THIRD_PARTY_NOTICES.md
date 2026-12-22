# Third-party notices — `tapjury.web`

本文件记录 `tapjury/web/` 核对、复用或依赖的第三方组件、固定版本与许可证。
许可证信息于 2026-12-22 联网核对（上游仓库原始 `LICENSE`、PyPI wheel 内
`dist-info`），此前 T-009 审查离线进行未独立核对。

## 1. browser-use/jev-ultrafast（复用观察脚本，MIT）

- 来源：<https://github.com/browser-use/jev-ultrafast>
- 固定提交：`86e0096bf086cc327dccfc365e6cf06af38ac7e6`（2026-11-30，仓库 `main`）
- 许可证：MIT（`pyproject.toml`: `license = "MIT"`；仓库根 `LICENSE` 原文见下）
- 版权声明：`Copyright (c) 2026 Browser Use`
- 复用范围（T-023 补充）：
  1. `jev_ultrafast/snapshot.js` 的可见性判定、安全输入过滤、无障碍名解析与
     角色推断语义；派生产物为 `tapjury/web/snapshot.js`，其文件头保留本许可证
     与版权声明并注明 TapJury 的修改。
  2. `jev_ultrafast/model.py` 的 TypeSafe System One 请求/响应协议形状、
     `validate_choice` 校验规则、重试状态码与退避、`field_text` 文字模型请求
     语义；`jev_ultrafast/questions.py` 的 `NEXT_ACTION` / `TARGET` /
     `TEXT_VALUE` 指令原文；在 `tapjury/web/jev.py` 中以标准库
     `urllib` 独立实现（未引入 `httpx` 依赖，文件头注明来源与 MIT 许可）。
     上游 `validate_choice` 的校验条件已按原实现逐条保留。
- 未复用：`jev_ultrafast/browser.py`、`agent.py` 等上游 Agent、daemon 与
  云执行路径均未复制、未调用、未依赖；上游自带的开发/云端模型不作为
  TapJury 的实现或执行模型。

上游 `LICENSE` 原文：

```text
MIT License

Copyright (c) 2026 Browser Use

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 2. browser-harness（仅核对，未采用、未再分发，MIT）

- 来源：<https://github.com/browser-use/browser-harness>
- 版本：`browser-harness==0.1.13.1`
  （wheel sha256 `f4028ddf1f8e579a37113a6c1d09b1371fbf0258f0cd7d0f9777dfea45816587`）
- 许可证：MIT（wheel `dist-info` 中 `License-Expression: MIT` 并附 `LICENSE`）
- 版权声明：`Copyright (c) 2026 Browser Use`
- 使用情况：只读核对 daemon/CDP 行为；因 daemon 附着本机日常 Chrome 的共享
  profile、无隔离的每用户 profile 入口，未采用、未复制代码、未加入依赖。
  其自身声明的依赖（`cdp-use==1.4.5`、`fetch-use==0.4.0`、`pillow==13.0.0`、
  `websockets==15.0.1`，可选 `mcp==2.2.0`）同样未引入。

## 3. playwright（运行时依赖，Apache-2.0）

- 来源：<https://pypi.org/project/playwright/1.66.1/>
- 版本：`playwright==1.66.1`（根 `pyproject.toml` / `uv.lock` 冻结；未在
  `tapjury/web/` 内再分发或修改）
- 许可证：Apache License 2.0（包元数据 `License-Expression: Apache-2.0`，
  `Author: Microsoft Corporation`）
- 使用情况：`tapjury/web/executor.py` 通过 `playwright.sync_api` 启动真实
  Google Chrome 的独立持久化上下文并执行真实鼠标/键盘/表单动作。完整
  Apache-2.0 文本随已安装的 `playwright-1.66.1.dist-info/licenses/LICENSE`
  分发，见 <https://www.apache.org/licenses/LICENSE-2.0>。
