# T-029 v2：App 状态数据结构与本地执行器连接语义

实现：`tapjury/device/capabilities.py`（由 `tapjury/device/__init__.py` 导出 `capabilities()`）。
数据源：`GET /api/apps/capabilities`（`docs/contracts-live.md` §8）。
页面要求：`docs/product/v2/flows-v2.md` §6（平台 / 当前状态 / 缺什么 / 下一步；技术细节折叠且脱敏；网页可用不能证明 App 可用）。
单测：`tests/device/test_capabilities_unit.py`（**仅单元测试，使用假探测快照与假后端标记，不是真实设备或桌面运行证据**）。

## 1. 返回结构

`capabilities()` 返回 4 个顶层键：`desktop`、`android`、`ios`、`local_executor`。三个平台条目在 T-018 的旧字段基础上**只增不改**：

```json
{
  "desktop": {
    "status": "blocked|not_verified|ready",
    "via": "freefall",
    "reason": "…",
    "recovery": "…",
    "missing": ["…"],
    "next_step": "…",
    "details": "…",
    "verified": false
  },
  "android": {"status": "not_verified", "via": "appium", "reason": "…", "recovery": "…", "missing": ["…"], "next_step": "…", "details": "…", "verified": false},
  "ios": {"status": "not_verified", "via": "appium", "reason": "…", "recovery": "…", "missing": ["…"], "next_step": "…", "details": "…", "verified": false},
  "local_executor": {
    "required": true,
    "note": "访客的 localhost、桌面 App 与真机只经访客本人连接的本地 TapJury 执行器运行；云服务不代访客访问本机目标",
    "detect": "local serve /api/health public=false → 本地执行器；public=true → 云端执行器"
  }
}
```

### 1.1 平台条目字段

| 字段 | 类型 | 语义 |
| --- | --- | --- |
| `status` | `str` ∈ `{"blocked","not_verified","ready"}` | 旧字段，语义不变；见 §2。 |
| `via` | `str` | 旧字段：桌面固定 `"freefall"`，Android/iOS 固定 `"appium"`。 |
| `reason` | `str`（非空） | 旧字段：面向用户的阻塞/未验证原因。 |
| `recovery` | `str`（非空） | 旧字段：恢复/继续入口说明。 |
| `missing` | `list[str]` | 具体缺失项，供页面“缺什么”直接渲染；元素为非空字符串，不含个人绝对路径或密钥。无阻塞项时为 `[]`（例如桌面 `ready` 或文件齐全但后端未验证的 `not_verified`）。 |
| `next_step` | `str`（非空） | “下一步”可执行动作；`blocked`/`not_verified` 时非空且可操作，`ready` 时为“无需操作……”说明。 |
| `details` | `str`（非空） | 折叠区技术诊断摘要：app 是否安装、`readiness.json` 状态、Screen Recording / Accessibility / Input Monitoring 状态、problems、后端验证标记、探测阻塞项与提示。**已脱敏**：只出现标准 `~/Library/Application Support/Freefall/readiness.json`、`/Applications`、`~/Applications` 等通用引用，不输出探测到的个人主目录绝对路径、CLI 绝对路径或任何密钥。 |
| `verified` | `bool` | 是否已通过真实设备/真机运行证据验证。**生产必须为 `false`**；仅真实证据可置 `true`。单测可注入假探测 + `backend_verified=True, input_monitoring=True` 覆盖桌面 `ready` 分支（该分支 `verified=True`），明确标注为单元测试注入，**不是实机证据**，且不改变生产默认。 |

向后兼容：旧字段（`status`/`via`/`reason`/`recovery`）的类型、取值与语义与 T-018 完全一致；新字段为新增键，消费方可忽略。每次调用返回全新的字典与列表（修改返回值不会污染后续调用）。`local_executor` 为纯数据（`required: bool`、`note: str`、`detect: str`），不包含函数/网络对象。

### 1.2 `local_executor` 与云/本机边界

- `required` 恒为 `true`：访客的 localhost、私有测试环境、桌面 App 与真机只在访客本人明确连接并授权的**本地 TapJury 执行器**中运行；云服务只服务云端隔离执行器与公网授权目标，**不得访问访客本机目标**，也不能用云服务器本机页面冒充访客设备。
- `note` 与 `detect` 为固定中文文案（见 §1 示例）。`detect` 描述后续检测语义：本地 `serve` 的 `GET /api/health` 返回 `public=false` 视为本地执行器，`public=true` 视为云端执行器。
- 设备层**只提供纯数据**：不做探测、不发起网络请求、不实现云端—本地自动互联或任何连接逻辑。页面展示 App 状态时应先看本人真实连接状态，再展示缺项与下一步；网页可用不能证明桌面/移动 App 可用。

## 2. 状态语义与 `verified`

- **`blocked`**（桌面）：本机缺少必要前提——未安装 Freefall.app、`readiness.json` 缺失/不可读、Screen Recording / Accessibility 未授予、app 报告 problems、或确认 Input Monitoring 未授予。`missing` 逐项列出这些缺项，`next_step` 给出具体动作。
- **`not_verified`**（桌面）：本机文件前提看起来满足，但真实 Freefall MCP 后端尚未实现/未验证（或 Input Monitoring 未确认）；`missing` 为空，`next_step` 指向确认权限与实现/验证后端。当前生产常量 `FREE_FALL_BACKEND_VERIFIED = False`，因此生产调用不会返回 `ready`。
- **`ready`**（桌面）：仅当 Freefall.app 已安装、`readiness.json` 记录 Screen Recording + Accessibility 正常且 problems 为空、Input Monitoring 已确认，且真实后端已完成实机验证时才可能返回；此时 `missing=[]`、`next_step` 为“无需操作……”、`verified=true`。当前生产不可能达到。
- **Android / iOS**：固定 `not_verified`、`via="appium"`、`verified=false`；`missing` 列出真实设备与调试/信任授权、已签名并可信任的测试构建、Appium/驱动（iOS 含 WebDriverAgent）环境、真机执行器未接入；`next_step` 分别给出连接设备与准备环境的下一步。Web 结果不冒充移动端，Android 不代替 iOS。

`verified` 与 `status` 独立记录“是否有真实设备证据”：生产默认所有平台 `verified=false`；桌面 `blocked`/`not_verified` 一律 `verified=false`；移动端即使注入桌面假后端标记也恒为 `verified=false`。

## 3. 只读、幂等、无副作用

- 仅复用 `probe_freefall_readiness()` 的**只读文件系统/进程检查**（`/Applications/Freefall.app`、`~/Applications/Freefall.app`、freefall CLI 路径与 `~/Library/Application Support/Freefall/readiness.json`），不创建文件/目录、不改配置、不触发权限提示、不改系统授权。
- 不启动 Freefall.app、freefall CLI 或任何子进程；不调用任何 Freefall MCP 工具（包括本地全屏回退）或桌面动作；不抓屏、不访问网络、不做模型/云调用。
- 幂等、快速；每次返回独立结构。`capabilities.py` 源码不含子进程/网络/抓屏引用（单测做源码扫描防回归）。

## 4. 验证状态（如实记录）

- **真实设备未测试**：本机未安装 Freefall.app、无授权权限、无真实 Android/iOS 设备与测试构建；桌面与移动端均未执行真实设备操作。当前机器生产 `capabilities()` 输出：`desktop.status="blocked"`（缺 Freefall.app、`readiness.json` 与权限）、`android.status="not_verified"`、`ios.status="not_verified"`，三平台 `verified=false`。
- 单测覆盖：旧字段与新字段的结构/类型、`local_executor` 精确键值与纯数据/新鲜副本、假探测下的阻塞缺项与 `next_step`、假就绪分支（仅单元测试注入，非实机证据）、生产 `verified` 恒为 `false`、脱敏（不泄露个人绝对路径）、幂等与无副作用源码扫描。`uv run pytest tests/device -q` 结果见 T-029 交付报告与 `docs/device/freefall.md` §10.6。
