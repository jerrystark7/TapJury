# TapJury v2 云端与发布勘察（T-025，只读盘点）

日期：2026-12-22 · TJLead · 目标主机：腾讯云 `175.178.94.207`（Orca 已连接主机「腾讯云服务器」，`root@`，密钥 `~/Downloads/jerry.pem` 已收紧 0600，未读取/未输出/未上传密钥；主机密钥按 Orca `ssh-host-keys.json` 记录指纹校验：`SHA256:6L7Qd9tBYcTsCbtTpHlGZvxq3Y/8E1c0whFe82z+iQo`）。

## 1. 只读盘点结果

| 项 | 事实 |
| --- | --- |
| 主机/系统 | OpenCloudOS 9.6（Linux 6.6 x86_64），主机名 VM-0-13-opencloudos，登录身份 root |
| 资源 | 磁盘 `/` 50G，已用 8.3G，可用 42G；内存 ~1.9G（当前可用 ~0.86G） |
| 监听端口 | nginx `0.0.0.0:80` 与 `0.0.0.0:888`；宝塔面板 `*:8888`；mysqld `*:3306`；postfix `127.0.0.1:25`；一个 Python `MainThread` 仅监听 `127.0.0.1:6800` 与 `127.0.0.1:46811`；sshd 22。**未见 443 监听** |
| 工具 | nginx、python3（3.11.6）、git 已装；**无 node、无 uv、无 certbot、无 docker、无 pm2、无 caddy** |
| 现有业务 | 宝塔面板管理（`/www` 等目录未在首轮列出，需二轮只读盘点 `/www/wwwroot`、`nginx -T`、证书与数据库用途）；部署时必须保留、不得改动其站点/端口/配置 |

## 2. 约束与风险（部署前必须处理）

1. **内存仅 ~1.9G**：云端执行器若运行真实 Chrome（每实例数百 MB × 最多 3 并发用户）有 OOM 风险。云上方案需限流：公共云实例并发运行上限 1、单运行并发用户上限按实测（先 1–2，或提高主机内存后再放开 3）；实机三用户并发演示保留在本机/本地执行器路径。上线验收前需实测内存与稳定性。
2. **无 443/证书**：公网模式要求可信 HTTPS 后才允许密钥输入与真实任务；需为选定域名申请证书（宝塔面板 SSL 或 acme.sh/Let's Encrypt；需确认域名解析与安全组 443 放行），并以 nginx 反向代理到仅监听 127.0.0.1 的 TapJury 服务（新端口，非 80/888，避免影响现有站点；不得直接暴露 8790）。
3. **Python 运行时**：使用独立目录（如 `/opt/tapjury/current` + `/opt/tapjury/releases/<sha>`）与非特权用户（如 `tapjury`），项目自带 `.venv`（uv 或 python3.12 独立安装）；不改系统 Python 与现有 Python 进程（6800/46811）。
4. **Playwright/Chrome 安装**：云主机需安装依赖与真实 Chrome（或项目锁定浏览器）；若无法安装/权限受限则记录缺口，云端仅开放不需要云执行器的能力并在验收中如实标注。
5. **数据隔离**：public 模式使用会话 Cookie + owner 校验 + 私有运行 TTL 清理，演示回放只读；不得将本机 `.tapjury` 历史、原始轨迹或开发者密钥环境变量带入云端。
6. **回滚**：保留上一 release 目录与 nginx 站点配置备份；部署失败切回并重启服务、复核现有业务未受影响。

## 2.1 T-032 审查后的部署检查项（必须全部满足再开放公网）

- 使用主 CLI `tapjury serve --public --host 127.0.0.1 --port <私有端口> --runs-dir <独立目录> --replay-dir <release>/samples/replay-demo`（V-01 修复后可用）；不得以非 public 模式挂在公网反代之后。
- 环境变量：`TAPJURY_PUBLIC_ORIGIN=https://<线上域名>`、`TAPJURY_SESSION_SECRET=<随机 64hex>`（仅存 systemd EnvironmentFile，0600）、`TAPJURY_PUBLIC_MAX_RUNS=1`（2G 内存主机先 1）、`TAPJURY_PUBLIC_RUN_TTL_HOURS=12`、`TAPJURY_PUBLIC_MAX_USERS=3`（云端内存实测后可调 5）；**不设置**任何 `ANTHROPIC_*`/`TAPJURY_LLM_*`/`DEEPSEEK_API_KEY`/`JEV_API_KEY` 开发者变量。
- nginx：仅 443 TLS（可信证书），`proxy_set_header Host $host; proxy_set_header X-Forwarded-Proto https; proxy_set_header X-Forwarded-Host $host;` 反代到 `127.0.0.1:<私有端口>`；不暴露 8790；限制请求体（如 1m）与连接数；`/api/runs/<id>/events` 关闭 `proxy_buffering`、放宽读超时。
- 公网目标限制（V-08）：首轮上线验收使用自包含、单源静态资源的公网测试页（无第三方 CDN/跨域 iframe/Service Worker）；对含大量第三方资源的站点，公网执行会因 origin 白名单拦截而呈现不完整——须在线上说明与验收记录中如实标注，后续再评估受控 `allowed_origins`。
- 部署后从外部验证：入口/首屏分镜、模型设置（用户自带 DeepSeek Key 测试连接→analyze→实况→报告）、跨会话隔离、公网目标拒绝私网/回环/元数据、速率与并发上限、`.tapjury/secrets` 无残留、停止与回滚。

## 3. 待办（部署阶段执行）

- 二轮只读盘点：`nginx -T`、`/www/wwwroot`、已有证书/域名、安全组 80/443、`systemctl` 现有站点服务、磁盘 inode、`free -h`。
- 确定线上域名与 HTTPS 方案；创建 `tapjury` 非特权用户与 `/opt/tapjury` 目录；部署同一审核候选 SHA 的 release；配置 systemd 服务（`tapjury serve --public --host 127.0.0.1 --port <私有端口>`，环境仅含 `TAPJURY_SESSION_SECRET` 等非第三方密钥配置，不注入开发者模型凭据）；nginx 反代 + HTTPS + 限流与上传/请求体限制；日志脱敏与轮转。
- 外部验证：正式入口、首屏动效、模型设置（用户自带 Key 测试连接）、真实运行/三窗实况（按云端内存上限）、报告、回放、隔离与停止；失败回滚并再次核验。
- 最终回报：GitHub 提交链接、远端 SHA、线上地址、实际运行版本、测试证据、未完成项、回滚方式。
