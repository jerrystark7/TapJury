# T-085 独立复审报告（视觉优化 v3 候选 `683a445`，T-082 / T-083）

| 项 | 值 |
| --- | --- |
| 任务编号 | T-085（TJReview 执行 worker） |
| 被审 SHA | `683a445b6df7582ba693e6a22da06e436dd8b7da`（`main`；`git rev-parse HEAD` = `git rev-parse main`，`git merge --ff-only main` → `Already up to date.`） |
| 设计/实现来源 | 设计 `89df5af` / `docs/product/v2/design-optimization-v3.md`（T-080）；实现 `21e1aeb`（T-082 官网/令牌）、`487e79d`（T-083 实况/回放） |
| 审查工作树 | `~/orca/workspaces/TapJury/tjreview`（分支 `role/tjreview`；开始与提交前 `git status --short` 为空） |
| 审查日期 | 2026-12-25 |
| 修改范围 | 仅新增本文件 `docs/reviews/T-085-visual-v3-review.md`；只读审查与 `/tmp` 临时探针，未改任何代码/测试/其他文档，未推送 |
| 结论 | **不通过（需修复后复审）** —— 自动化全量 `955 passed, 5 skipped`（退出码 0），范围/品牌/tokens/报告兼容/安全/静态部署门禁均通过；但独立探针确认 3 项阻断项：**B-01** 实况/回放 6 秒时间线用秒级 `ts` 覆盖毫秒级 `ts_ms`，真实样例与实况的时间位置、锚点错误（最多约 1 秒 / 10+ 个百分点）；**B-02** 官网 390 手机版小岚窗（N-03）在放大其它窗后永远无法再放大，展开按钮可见但无效；**B-03** 官网 3320 ms 搭建进行中发生 resize（旋转/窗口缩放/移动端地址栏伸缩）时锚点测量读到残留内联尺寸，窗口与指针错位/越出视口。另列 15 项非阻断建议 |

## 1. 范围、方法与环境

- 工作树/候选：`git status --short` 空；`HEAD` = `main` = `683a445b6df7582ba693e6a22da06e436dd8b7da`；`git merge --ff-only main` 输出 `Already up to date.`。
- 差异范围（`git diff --stat 89df5af..683a445`，16 文件 `+11027/−2513`）：
  - 运行时静态资源：`web/assets/tokens.css`（+226/−41）、`web/site/index.html`（+388/−255）、`web/site/site.css`（+2565/−927）、`web/site/site.js`（+2161/−574）、`web/site/model-settings.css`（+52/−39）、`web/live/live.html`（+13/−11）、`web/live/live.css`（+967/−413）、`web/live/live.js`（+1264/−110）。
  - 测试：新增 `tests/report/test_visual_v3.py`（1128）、`tests/web/test_live_v3.py`（1739）；修改 `tests/report/test_web_assets_static.py`（+129/−42）、`tests/report/test_web_browser_smoke.py`（+170/−75）、`tests/web/test_live_page.py`（+73/−19）、`tests/web/live_stub_server.py`（+4/−1）。
  - 文档：`docs/web/live-b1-b4.md`（+58）、`web/live/README.md`（+90/−6）。
  - 范围复核：`git diff --name-only 89df5af..683a445 | grep -vE '^(web/assets/tokens\.css|web/site/|web/live/|tests/(report|web)/|docs/)'` 无输出；`web/report/**`、`web/assets/brand/**`、`tapjury/**`、服务端/部署配置、`samples/**` 均未改。
- 品牌基线：`shasum -a 256 -c docs/v2/brand-baseline.sha256` → **4/4 OK**（favicon/logo-mark/logo-mark-dark/logo 与 `89df5af` 逐字节一致）。
- 方法：逐文件/逐行阅读全部前端差异与新增测试；运行全量/目标 pytest；用独立 Playwright 探针（`/tmp`，未入库）在真实 Chrome 中验证真实样例回放、390 手机交互、搭建中 resize、200% 重排、实况可访问性等测试未覆盖的路径。未做人工录屏/截图视觉签收（T-080 §6 的 TJProduct/QA 实录验收仍需另行完成）。

## 2. tokens（`web/assets/tokens.css`）复核

- **§2.1 色值逐项一致**：`canvas/surface/recess` `#F7FAFF/#FFFFFF/#EDF3FF`；`ink/secondary/muted` `#121C38/#4C5A72/#5A6980`；`hairline/boundary` `#DAE2F0/#697996`；`action/hover/pressed` `#2045F5/#1837D1/#142B9F`；`focus/selection/align` `#2045F5/#DBE6FF/#DA466C`；`pass/fail/blocked/not-run` 与四组底色一致；`night/night-text/night-dim` `#101A32/#F7FAFF/#B9C8E2`。
- **身份五色与配对字色/线色**：`#2651FA/#FFFFFF/#2045F5`、`#FF6B3D/#24120A/#BD3810`、`#08C49B/#06271F/#00725A`、`#7A48E5/#FFFFFF/#6537BF`、`#F25298/#22091C/#9A2662`；计算对比度分别为 5.77/6.37/7.12/5.40/5.73（与设计表一致，全部 ≥4.5∶1）；主色白字 6.50；四状态在对应底色 5.20/5.63/5.99/5.46；`boundary` 白底 4.40（≥3）；`muted` 在白/画布/凹底 5.57/5.33/5.01（≥4.5）。
- **字阶/间距/圆角/材质/缓动**：display 76/84/750、68/76/750、42/48/700、54/62、36/42；title 44/54/700、40/50/700、30/38/700；lede 19/30/450、18/28/450、16/24/450；body/control/field/window-title/name/caption 均与 §2.2 一致。间距 4/8/12/16/24/32/48/64/96/128；圆角 16/11/9/7/2、窗 16/手机 12/主按钮 11/次按钮 9/姓名 7+角 2；阴影/焦点/缓动 `cubic-bezier(.36,0,.16,1)`、`(.28,.06,.26,1)`、`(.16,1,.3,1)`、`(.4,0,1,1)` 与时长 180/110/180/100/280/140/120/320ms 均与 §2/§3.2 一致。
- **报告页兼容**：`web/report/report.html:13` 为 `<body class="report-page">`；`body.report-page` 作用域覆盖 canvas/ink/secondary/muted/hairline/boundary/action/focus/selection/align/状态四色及底色、焦点环、hero 52/64/600、radius 8 与全部 `--color-*` 兼容别名。`web/report/report.css` 只消费 `--text/--paper/--canvas/--divider/--input-border/--radius/--space-*` 等旧令牌，未使用新字阶/新圆角；报告页测试与报告视觉 smoke 全绿。身份色按设计在报告/实况/官网共用新配对色；报告 `.user-chip[data-user-color]` 使用 `--user-cN-text`，对比度仍 ≥4.5。
- **向后兼容**：`--color-*`、`--paper`、`--text*`、`--divider`、`--input-border`、`--status-*`、`--user-text`、`--font-size-*`、`--radius/--radius-md`、`--content-max` 等别名保留；旧 `--user-c*` 仅在报告兼容作用域外按 v3 更新（设计要求的共享契约）。
- **发现**：`live.css:17-18` 使用 `var(--hover, #1837D1)` / `var(--pressed, #142B9F)`，而 tokens 定义的是 `--action-hover` / `--action-pressed`；当前回退值与 v3 相同、视觉无偏差，但主题覆盖不会生效（见 N-05）。

## 3. 官网（`web/site/**`）复核

### 3.1 首屏构图与响应式

- 结构：`index.html` 导航为 网页测试/App/Skill/文档 + 模型设置；GitHub 仅在页脚；`#hero-title` 单份，固定两行且“哪一步”带 `.title-accent` 钴蓝上扬笔画（桌面 `--ink` 裁剪绘制，390 首帧即 100%）；表单为常驻网址 + 人数 + 开始 + 范围/计划/真实回放入口；三窗为两个上窗 + 全宽下窗；播放栏主操作按阶段切换；更多菜单收纳重看/重播搭建/手机倍速/看全图；右侧独立“3 人样例”。静态资源无外链/CDN/字体/图片请求（`https://` 仅既有 GitHub 链接；SVG 命名空间与既有 `model-settings.js` JEV 端点外无 URL）。
- 实测几何（独立探针 + `test_v3_hero_composition_three_viewports`）：1440×900 边距 72/导航 72/左列 x72 宽 496/标题 y196/导语 y388/标签 y484/输入组 y512 高 64/演示 x632 宽 736/阶段栏 y112/上排 y164 360×260 间距 16/下窗 y440 736×324/控制栏 y776；1280×800 边距 56/导航 64/左 448/标题 y166/导语 y342/标签 y430/输入组 y458 高 60/演示 x552 宽 672/阶段栏 y88/上排 140 328×240/下窗 396 672×288/控制栏 692；390×844 边距 16/导航 56/标题 y76/导语 y184/网址条 y248 高 52/按钮行 y308 高 48/阶段栏 y412/上排 464 174×120 间距 10/下窗 594 358×188/控制栏 790；三档均与 §3.1 数值表一致。
- 额外探针：1024×768（左列 40% 378、列间 32、标题 54/62、表单两行 108 高、三窗 534 宽、无横向溢出）；768×1024（纵排、演示区 704 ≤736、标题 54/62）；360×800（标题 42/48、无横向溢出）；390 下 `#mobile-thumbs` 保持隐藏，三窗同屏且下窗 N-03 默认 `data-mobile-active="true"`。
- **阻断项 B-02/B-03 见 §7**；另见 N-04（195 CSS px 头部溢出）、N-07/N-08/N-14/N-15 的视觉/可访问性建议。

### 3.2 3320 ms 搭建动画（§3.2）

- **锚点动态计算**：`measureDemoGeometry()`（`site.js:3005-3080`）每次从实时 `getBoundingClientRect()` 计算 A（上左外角）、B（上右外角）、C（下左底角）、D（下右底角）、O（三窗十字空隙中心），标题锚点用 `document.createRange()` 取“哪一步”字面矩形，避让区含表单外扩 24px、顶部导航、标题；非整页截图等比缩放。390 下 `R=9`（0.55×16）、`bow=0.06`（0.5×0.12）、分界偏移 +12、手柄 5px、间距 10px、标题首帧 100%、小禾改为选中左窗头并划线（`site.js:3309-3318,3886-3889,3948-4016`）。
- **时间/缓动/对象关系**：`DEMO_MS=3320`；聚集/飞入/拉框/输入/回拖/吸附/抬高/退场对应 0/65/125、300/410/460、780/820/1040/1400/1420/1700/1810/2080/2330/2650-3200 的节点与 `easeTravel/easeDraw/easeSnap/easeExit`；真实 Chrome 关键帧测试在 300/650/850/1350/1550/1900/2550/3100/3200/3400ms 验证：三箭头汇于直径 32 空圆、两人同时拖 N-02/N-03、小禾选框+笔迹、N-02 输入“连续编辑”、N-03 右缘 6px 吸附后 110ms 到位、N-01/N-02 分界线回拖 24px、16px 列/行间距与“360 × 260”尺寸框、共同基线、三人第二次聚拢与 60ms 错峰退场、最后 120ms 只剩窗体/墨迹；拖动阶段指针与窗边误差 ≤2px（650/1350 测试）。
- **细节**：选框外扩 5px/1.5px 边/6×6 白底手柄；标题笔画 3px、移动端尾端抬高 4px；对齐线 1px、超出 12px、180ms 停留 + 100ms 淡出；间距提示写实测“间距 16/10”，手机隐藏数字只留间距线；松手环 8→32px/280ms/72%→0；短尾 140ms/≤64px（手机 32px）/3→0/36%→0、停后 120ms 退净；无粒子；移动端/桌面聚集姓名错开三侧（`computeDemoTagFlip` 避开表单、导航、其他指针、访客鼠标）。
- **让路/跳过/重播/减弱动效/滚动**：`focusin`、表单 `input/compositionstart/pointerdown/touchstart`、人数 `input/change`、范围 `toggle`、模型设置/提交/确认等均同步调用 `collapseDecoration()`（实测 focus 后同帧 hidden、state=sample、输入值与焦点/scrollY 保持）；Esc/跳过按钮/点击窗面可跳过；`visibilitychange` 仅暂停/续播且不自动重播；`prefers-reduced-motion` 直达定稿 + 静止样例并允许主动播放；`重播搭建` 先退出回放、回顶并清空样例帧/指针/步骤；滚动三段在 35% 可见时启动一次，退出即定稿，快速滚过/回滚不重复，无 wheel/touch 拦截，保留系统滚动/锚点/查找。
- **性能/清理**：`cancelDemo()`/`finishDemo()` 取消 rAF；`stopSampleRaf()`/`document.hidden` 暂停；滚动 controller 结束即取消 rAF；演示尾迹 SVG 路径 6 段复用；未发现隐藏页持续 rAF 或定时器泄漏。
- **发现**：B-03 搭建中 resize 破坏锚点（§7）；N-08 基线拖拽指针纵向位移套了两层 `easeTravel`，与任务名最大误差 1.83px（<2px 验收线但偏紧）；N-07 演示/样例箭头描边宽度；N-14 全局焦点环规格。

### 3.3 滚动叙事、证据、问题、Skill、模型设置与页尾（§3.3）

- **保存前后**：E09/E10 均为 1280×800 原图，共用同一 `.evidence-canvas` 缩放/裁切（x 420–1200、y 90–630），“北门/东门”圈注坐标落在正文词位（实测 step-0007 文本像素 x467–576/y222–235，圈注 x509–566/y218–251），E09 裁切仍含“保存/已保存”，E10 含“东门”；顶部时间线 第7步 +15s 保存、第8步 +16s 关闭、第9步 +17s 重开；原图入口 `data-evidence-original` 由 JS 指向 `/runs/r-.../evidence/N-03/step-0007.png` / `step-0009.png`，可键盘打开；390 先 E09+save-proof 再关闭刻度再 E10，单图 35% 进入视口后才 `is-annotated`（测试验证第二图未进入时不显示圈注）；隐藏标注只切覆盖层。
- **问题与复测**：P0 默认展开，预期/实际/影响、复现步骤 0/7/8/9、保存→关闭→重开、原证据两链接、只读未勾选“已处理”、单项复测说明与“再试这一项”均存在；滚动动画只画行下拉/步骤露出/复测下划线，不代勾选不发起复测。
- **Skill**：深墨蓝通栏 `#101A32`，三宿主说明折叠，`调用示意` 明确无真实宿主成功标志，仅链接固定公开样例与 `#url-input`；文字输入/高亮/连线时序与 §3.3 一致。
- **模型设置/计划预览**：`model-settings.css` 仅换 v3 材质（surface/hairline/boundary/action/pass/fail/blocked 背景与圆角），`model-settings.js` 未改；独立状态、授权说明、清除/返回路径保留；`tests/cli` 73 条模型设置相关用例与面板真实 Chrome 测试全绿；计划预览复用白底/16px 圆角/钴蓝 11px 主按钮，验证标题不被 sticky header 遮挡。
- **样例数据真实性/交接**：`loadSample()` 只取 `source==="replay"` 的运行（绝不取访客运行），`buildSampleModel()` 从 `events.jsonl` 读取真实 action/observation/frame，R9 的 `action → frames → observation` 顺序/命中前不提前换图的逻辑未改（旧 smoke 测试全绿）；初始/后续图预加载后原子切换，R9 顺序与身份（小禾/阿迅/小岚，角色 新手/高频用户/回访者）与报告/实况一致；交接时隐藏设计层、移除 sketch、仅在真实图就绪后显示，无样例指针/步骤文字与设计指针同台。搭建期 `.sketch` 是 §3.1 线框的静态示意（含“已保存/北门”等关键时刻文案，`index.html:138-155,177-195,217-233`），`aria-hidden` 且仅 `data-demo-state="running"` 显示；无样例 `<img src>`、无样例指针、无 window-step 文字（测试逐断言）；旧 smoke 中“已保存不得出现于 hero-demo”断言被替换为 sketch 可见断言（见 N-09，建议设计/QA 确认该示意是否允许出现结果词）。
- **加载/失败/访客保护**：正在载入/样例暂不可用·重试状态可见，重试复用 `loadSample`；未载入不影响起测；访客私有记录不进入；提交/模型门禁/告知/状态逻辑未偏离（`model-settings.css` 仅外观）。
- **可访问性/XSS/200%**：跳转链接、表单标签、按钮 aria-expanded/controls、详情 summary、状态 aria-live、装饰层 aria-hidden + pointer-events none 完整；样例/证据/问题/页尾可键盘操作；`site.js` 无 `innerHTML/outerHTML/insertAdjacentHTML/eval`，所有 API 文本走 `textContent`/文本节点，SVG 走 `createElementNS` 数值属性。200% 重排探针：宽度 720（1440@200%）、640（1280@200%）、320 均 `scrollWidth==innerWidth` 且开始/网址/模型/菜单在视口内；390@200% 的 195 CSS px 下头部模型设置+菜单越界（scrollWidth 299）被 `overflow-x:hidden` 裁切（N-04）。

## 4. 实况/回放（`web/live/**`）复核

### 4.1 视觉实现（§4）

- **布局**：1440×900（顶栏 68、边距 24、窗区 y84、左 862 + 右 514、右列窗高约 316/画幅 514×321、底栏 64）；1280×800（顶栏 64、边距 20、窗区 y76、左 780 + 右 448、底栏 60）；390×844（顶栏 96、主窗 358 + 头 36/画幅 224/动作行 44、两小窗 174 + 头 32/画幅 109、间隙 10、三窗同屏）；1 窗居中、2 窗等宽、4 窗 2×2、5 窗 3+2、821–1023 主窗在上、聚焦主窗+右栏；均通过真实 Chrome 几何测试。小窗/缩略条一次换位保持时间/身份且不进入聚焦；排队位隐藏来源/动作行/指针/焦点并显示“等待空位”。
- **顶栏与模式**：只写一次“实况”（`#stage-label`）或“回放”（`#replay-badge`），回放时 `#stream-chip` 为已就绪/载入中/正在重连；`#runtime-label` 保持“实际模式：执行位置 · 模型”，支持 runtime 存在但 executor 空 → “执行位置未记录”、云端 location 优先、缺模型记录 → “模型模式未记录”，不推断“DeepSeek + Jev”；断线显示“正在重连 · 最后更新于 …”并保留画面/指针/步骤。
- **窗头/状态/判定**：姓名墨色、深线色小箭头+序号、任务名、固定同宽来源（仅实际可见活动帧写“活动画面”，否则“步骤快照”）、单一状态（等待下一步/操作中/浏览器已关闭/操作已停，正在核验）；verdict 出现后隐藏过程状态并由唯一判定徽标替代，FAIL 提供“看问题”、BLOCKED 提供“看缺少的证据”；排队显示“等待空位”。`#snapshot-badge` 作为既有运行级标识保留（与每窗来源并存，B1/T-049 兼容）。
- **箭头/姓名牌/短尾/命中/焦点**：三档箭头 26/22/16px、身份色 + 白色内描边 2/1.5/1 + 深墨外描边 1 + `drop-shadow(0 2px 4px #121C3840)`，热点取尖端，按下 70ms 92% / 110ms 回正；姓名牌 13/18 或 12/16、内边距 7/3、偏移 14/16 或 10/12，按右下→右上→左下→左上避让目标框/焦点/窗缘 6px，动作内锁定方向，放不下留在窗头，700ms 收数字签且悬停/聚焦显示全名，手机次窗姓名在窗头；短尾仅当前动作连续 `moves`、160ms/80/52/28px、3→0、46/20/0、停后 160ms 消隐、动作/切页/seek/关闭清空；命中按 `(case,step)` 单次、圆形 38/30/20px、深线色 2 + 白衬 1、320ms `.16,1,.3,1`、84%→0，节点保留约 920ms 仅作自动化观测且不重挂；焦点框外扩 3px、2px 线+1px 白衬、圆角+3 封顶 10、100ms 进入/420ms 保持/45% 衰减，仅 `fill` 有效，仅坐标时画四角定位角；全部有真实 Chrome 断言（含 `data-arrow-size`、公式/压力/涟漪/焦点/减弱动效）。
- **坐标/错位图/轨迹/降低动效**：`viewGeometry()` 统一完整画幅与 `view.crop`（先减裁切原点）、`layoutFrame()` 在 resize/zoom/focus 时重算并同步指针/焦点/轨迹/涟漪；`frameMatchesView`（≤2%）+ 旧预检双层拒绝错位图，保留最后可信图、隐去指针、无图显示“画面比例不一致 / 等待有效画面”，验证 640×400 活动帧/快照均被拒且可恢复；轨迹详情列出落点 `#n (x,y)` 与逐点原始采样（`textContent`），打开时叠加过去轨迹层，关闭清空；减弱动效（系统或按钮）下指针直接落真实落点、无短尾/按压/数字签/渐隐、命中为静态环、焦点固定、轨迹层隐藏，保留暂停/seek/轨迹/证据。
- **真实样例**：`r-20261222T123852Z-b13f` 的 109 事件/29 帧/3 个必测窗、身份映射、R9 顺序、R10 底栏每窗唯一按钮且 ≤1 高亮、T-066 500ms 停留→快照接替、B1/B4 运行模式/判定等既有测试全部通过；真实样例回放不再补造中间帧/随机运动/惯性/跨动作连线/吸附粒子（代码仅线性采样真实 `moves`）。

### 4.2 真实语义保持

- 对比 `89df5af..683a445` 的 `live.js`：`applyObservation`/`presentObservation`/`queueObservationDisplay`/`finishObservationPreload`/`commitObservationDisplay`/`applyFrame`/`stashPendingActivity`/`releasePendingActivity`/`finishInFlightAnimation` 的事件顺序、500ms dwell、新 step 抛弃旧动画/旧帧、`closed` 立即占位、静态 seek 不补演、页面键变化立即换页等核心分支未改；仅将直接赋值替换为 `setCursorPos`/`setFocusFrame`/`clearFocusFrame`/`hideUnmatchedPointer`（额外清定时器/尾迹，语义加强），并新增错位图加载后校验与视觉层。全量旧用例（R1/R2/R9/R10/R11/B1/B4、T-058/59/62/66/69）通过。
- **阻断项 B-01**：新增 6 秒时间线读取错误的时间戳字段（见 §7）。

## 5. 测试与工作树证据

- 全量（任务要求命令）：`TAPJURY_HEADLESS=1 ~/.local/bin/uv run pytest -q` → **`955 passed, 5 skipped in 422.87s (0:07:02)`**，退出码 0。
- 5 项 skip 均为 live/凭据门控，**无 Chrome 跳过**：`tests/core/test_live_smoke.py:20`（TAPJURY_LIVE_TESTS=0）、`tests/core/test_planner_live_smoke.py:62`（同上）、`tests/web/test_jev.py:1345`（缺 TAPJURY_LIVE_TESTS=1 + JEV_API_KEY）、`tests/cli/test_e2e_pending.py:50`（2 项，同上）；复跑这些文件 `55 passed, 5 skipped in 24.01s`。
- 目标测试：`tests/report/test_visual_v3.py tests/web/test_live_v3.py tests/report/test_web_assets_static.py tests/web/test_live_page.py` → **`84 passed in 121.55s`**；`tests/cli -k model` → **`73 passed, 105 deselected in 11.68s`**；`tests/cli` 全目录 → **`176 passed, 2 skipped in 14.65s`**。
- 测试变更评估：
  - `tests/report/test_visual_v3.py`（8 项真实 Chrome）覆盖 tokens/报告兼容、三视口构图、3320ms 关键帧、390 画布约束、输入让路/键盘跳过/减弱动效/重播、滚动三段、390 证据顺序/单图圈注、模型/计划面板；均为真实 Chrome，无跳过/弱化。
  - `tests/web/test_live_v3.py`（16 项：15 真实 Chrome + 1 单元）覆盖身份对比/三档箭头、布局/换位、姓名牌/数字签/窗头回退、短尾、单次命中/减弱、焦点、6 秒时间线、窗头来源/状态/判定、轨迹采样/过去轨迹、减弱、坐标/错位图、运行模式/单一回放标签、断线保留；均为真实 Chrome。
  - `tests/web/test_live_page.py` 仅按新设计更新颜色/320ms 涟漪/焦点外扩 3px/排队“等待空位”/判定替代状态/390 三窗与换位；R1/R2/R9/R10/R11/B1/B4 断言未删弱。
  - `tests/report/test_web_browser_smoke.py` 整体加强了几何/文案/滚动/移动端断言；唯一语义替换是移除旧“设计演示期间不得出现‘已保存’”断言（因新 `.sketch` 示意包含该词，现断言 `data-build-started=true` 与 `.sketch:visible`），见 N-09。
- **测试盲区（导致阻断项漏检）**：`live_stub_server.make_event()` 不带 `ts_ms`，`test_v3_bottom_bar...` 只用整秒 ISO，未覆盖真实事件的毫秒精度；`test_web_browser_smoke.py` 仅放大 N-01，未验证 N-03 再次放大；搭建 resize 无测试；`view.crop` 无生产者/测试。
- 工作树：审查开始时 `git status --short` 为空；提交本报告前仅新增本文件；未推送。

## 6. 安全、性能与发布门禁

- **外部资源/网络/遥测**：变更文件内无 CDN/外链字体/外部图片/CSS `@import`/新增 `url(http…)`；HTML 仅既有 GitHub 链接，SVG `http://www.w3.org/2000/svg` 为命名空间；`site.js` 只请求既有 `/api/health`、`/api/analyze`、`/api/runs`、固定样例 `/runs/<id>/live/events.jsonl`；`live.js` 只连既有 SSE/停止/元数据接口；无新增网络请求或遥测。
- **密钥/敏感信息**：对 `89df5af..683a445` 全部新增行扫描 `sk-`/`ghp_`/`AKIA`/`Bearer`/`PRIVATE KEY`/`password`/`secret`/`api_key`/`token=` 等，仅命中变量名 `trailToken` 与 CSS `mask-composite`（误报），无真实密钥/凭据；新增文档/测试/样例/前端不含密钥或私有运行信息（测试夹具中的 `test-key`/`sk-live-secret-…` 为既有合成值且未出现在新增行）。
- **XSS/DOM**：`site.js` 无 HTML 字符串拼接/`innerHTML`/`eval`；`live.js` 仅 `WINDOW_TEMPLATE` 静态模板使用 `innerHTML`，其余用 `textContent`/`createElement`/`createElementNS`，坐标/SVG 属性均为数值；`safeRelPath` 与既有 `encodeURIComponent` 路径编码保持不变。
- **服务端/部署边界**：差异仅在静态前端（CSS/JS/HTML）与测试/文档；未改 `tapjury/**`、服务端路由/鉴权/SSE/隔离、nginx/systemd/证书/部署脚本；无新 API、权限或数据面变化。线上重部署沿用既有 nginx/systemd/IP 证书/回滚方案即可；`tokens.css` 的 `body.report-page` 作用域保证报告页 T-011 外观不被站点视觉改动破坏；品牌 4/4 原样。
- **性能/定时器**：官网演示 rAF/滚动 rAF/样例 rAF 均可取消并在隐藏页停止；实况 `clearCaseTimers`/`hideUnmatchedPointer`/`clearFocusFrame`/`trailToken` 清理 idle/press/focus/尾迹与 dwell 定时器，seek/reset 清理全部 case，无明显泄漏。实况每帧 `renderWindow` 重算姓名牌避让（含 `offsetWidth` 读取）并在轨迹抽屉打开时逐帧重建 SVG（N-12，3–5 窗量级可接受，建议缓存）。
- **发布门禁结论**：范围、品牌、无外部资源、无密钥、报告兼容、静态部署面**通过**；因 B-01/B-02/B-03 功能正确性问题，整体发布结论**不通过**。

## 7. 问题清单

### 7.1 阻断项

| 编号 | 级别 | 位置 | 问题与证据 | 建议修复 |
| --- | --- | --- | --- | --- |
| **B-01** | 高（阻断） | `web/live/live.js:213-223`（`eventTimeMs`）→ `:2094-2095`、`:3376-3383`、`:3385-3396`；真实事件格式 `tapjury/shared/live.py:142-143`、`samples/replay-demo/live/events.jsonl:14,22,39,52` | **6 秒底栏时间线丢弃真实毫秒时间**：`eventTimeMs()` 先 `parseTs(ev.ts)`，仅在其不可解析时才用 `ev.ts_ms`/`d.ts_ms`；但真实运行与固定样例的 `ts` 都是整秒（`utc_now()`），毫秒在 `ts_ms`。探针（真实样例回放 seek 至索引 51，事件 seq52 `ts_ms=1797943142332`）：时间线 `data-anchor` 为 `1797943142000`（早 332ms），且动作按整秒截断——N-03 step1 fill `13.70–16.67%`（真值 `19.25–22.22%`）、step2 click `30.00–33.33%`（真值 `36.12–39.45%`）、step3 close `50.00%`（真值 `52.63%`）、step4 open `66.67%`（真值 `72.47%`）；N-02 step1 fill `80.50–83.33%`（真值 `74.97–77.80%`）；N-01 step1 click `13.23–16.67%`（真值 `20.45–23.88%`）、step2/3 也右移约 2.8–3.9pp。结果：同秒不同毫秒的动作被压到同一刻度（如 N-03 open 与 N-01 fill 末点重合），三人并发关系与“最右端代表当前回放/实况时刻”失真，且直播模式 `lastDisplayedMs` 走同一函数同受影响。测试未检出因 `live_stub_server.make_event` 无 `ts_ms`。 | `eventTimeMs()` 改为优先 `ev.ts_ms` → `d.ts_ms` → `parseTs(ev.ts)`（与 `site.js:eventTimeRaw` 一致）；`S.lastDisplayedMs` 仅在事件被接受/显示后更新并防止乱序回退；补真实样例/带 `ts_ms` stub 的锚点与分段位置测试（含真实 `r-20261222T123852Z-b13f` 的已验证位置）。 |
| **B-02** | 高（阻断） | `web/site/site.js:5311-5331`（`activateMobileWindow`，`:5316`） | **390 手机版小岚窗（N-03）无法再次放大**：守卫 `if (caseId !== "N-01" && caseId !== "N-02") return;` 永久排除 N-03，而 `#mobile-thumbs` 在 v3 永久 `hidden` 且 CSS `display:none !important`（`index.html:245`、`site.css:1492`），没有其它入口。真实 Chrome 390×844 探针：初始 active=N-03 → 展开 N-01 后 active=N-01 → 点击可见的 N-03 展开按钮、窗头、窗体中心，active 始终 N-01（N-03 展开按钮可见但无效）。用户一旦切走就无法再放大保存/重开对照的关键下窗，违反 §3.1“手机点小窗可原位放大到下窗位”。 | 移除 `:5316` 白名单（允许任意小窗进入 active），或按 active 状态动态允许全部三窗；补测“N-01 放大 → 点击 N-03 再放大 → N-01/N-02 恢复小窗”及键盘/触控路径。 |
| **B-03** | 高（阻断） | `web/site/site.js:5415-5429`（resize 处理器）、`:3866-3869`（写内联 left/top/width/height）、`:4251-4255`/`:4190-4194`（仅 start/prepare/finish 清理） | **3320ms 搭建中发生 resize/旋转/移动端地址栏伸缩时锚点与窗口几何损坏**：resize 处理器移除 `.demo-building` 与容器高度后直接 `measureDemoGeometry()`，但没有清除上一帧写在每个 `.sample-window` 上的内联 `left/top/width/height`；它们在新视口下覆盖 grid 布局，导致测量把“旧内联尺寸+相对偏移”当最终排版。真实 Chrome + fake clock 探针：1440×900 @1900ms → resize 1280×800 @1980ms：N-01 `(552,140,360×260)`（应 328×240）、N-02 `(1272,140,360×260)`（应 `896,140,328×240`，大半越出 1280 视口）、N-03 `(552,672,736×324)`（应 `552,396,672×288`）；直到 3320ms 交接 `setWindowsBuiltFinal()` 才跳回正确位置。违反 §3.2“锚点跟随排版/不能按整页截图等比缩放”及 390/1024/1280 适配。 | resize 重新测量前对 `.sample-window` 清除内联 `left/top/width/height`（复用 `prepareDemoWindows` 的几何复位逻辑）/清空 `style` 后让 grid 还原，再测量并重新 `applyDemoFrame(state.demo.elapsed)`；补由 1440→1280、1440→390 与仅高度变化的真实 Chrome 用例。 |

### 7.2 非阻断建议

| 编号 | 级别/类型 | 位置 | 现象/影响 | 建议 |
| --- | --- | --- | --- | --- |
| **N-01** | Minor（语义边界） | `web/live/live.js:2637-2674`（`drawPastTrails`） | 轨迹抽屉“过去轨迹”只按 `case_id` 与 `step<=dispStep` 过滤，不校验所属页面/URL，旧页面路径会叠到当前证据图上；且包含当前步完整 `moves` 路径。设计 §4.2 要求“旧页面轨迹只叠在对应证据图上”。仅影响用户展开轨迹详情的叠加层，不改真实数据。 | 按 owning observation 的 `url/title/viewport` 分组过滤，或只在当前 pageKey 匹配时叠加；补跨页切换用例。 |
| **N-02** | Minor（可访问性） | `web/live/live.js:2260`（`.cursor-sign tabindex="0"`）、`:2886-2920` | 数字签在非 idle/`tag-in-head`/隐藏时仍可 Tab 聚焦：探针 `sign.focus()` 成功且 `activeElement===sign`，但 `opacity:0`，2px focus outline 也随之不可见（隐形焦点）。 | 仅在 `.is-idle` 且未 `tag-in-head`/非 mini 时设 `tabindex=0`，否则 `tabindex=-1`/`aria-hidden=true`；或提供可见的键盘焦点样式。 |
| **N-03** | Minor（时间线稳健性） | `web/live/live.js:2094-2095` | `S.lastDisplayedMs` 在 `applyEvent` 任何类型事件进入时即更新（早于 `applyObservation/applyAction/applyFrame` 是否被接受/丢弃）；迟到/过期的 frame/observation 可能把实况时间线锚点往回拉。 | 仅对实际显示/接受的事件更新时间，或用 `Math.max` 保持单调；与 B-01 一并修复测试。 |
| **N-04** | Minor（极窄宽/无障碍） | `web/site/site.css:11`、`:3538-3552`；`site.js:5310` 相关 | 390×844 在 200% 重排（195 CSS px）时 `scrollWidth=299>195`，模型设置（r249）与菜单（r299）越出并被 `body{overflow-x:hidden}` 裁切；720/640/320 与 1024/768 均无溢出。 | 在 `<360px` 允许 header 换行/隐藏部分状态或缩小按钮；补 200% 重排探针测试（至少 720/640 与 195 边界）。 |
| **N-05** | Nit（令牌一致性） | `web/live/live.css:17-18` | 使用不存在的 `--hover`/`--pressed`，靠回退值得到正确的 `#1837D1/#142B9F`；若将来主题覆盖 tokens 的 `--action-hover/--action-pressed`，实况主按钮不会跟随。 | 改为 `var(--action-hover, #1837D1)` / `var(--action-pressed, #142B9F)`。 |
| **N-06** | Minor（视觉规格） | `web/live/live.css:460`、`:493-496` | 所有实况窗仍带 `--shadow-window` 浮动阴影；设计 §2.2 规定“实况仅选中窗有 2px 深蓝外环，其他窗不加浮动阴影”。 | 实况普通窗改为无/极轻阴影，仅 `.is-selected/.is-focused` 加外环与阴影（需同步几何/视觉测试）。 |
| **N-07** | Minor（视觉规格） | `web/site/site.js:293-314`；`site.css:1355-1360,3754-3761` | 官网指针外描边 4 / 内描边 2 实际为深墨 1px + 白 1px，而 §4.2 指针 26px 规格为白内 2px + 深墨外 1px（应为 stroke 6/4）；手机 18×20 对 26×30 viewBox 也略有非等比/留白。 | 对齐 §4.2 描边宽度（outer 6/inner 4，26px；按档位缩放或 vector-effect），手机按 18×20.8 保持比例。 |
| **N-08** | Nit（精度/同步） | `web/site/site.js:3375-3383`（`shift = 6 * (1 - easeTravel(p))`，`p` 已是 `easeTravel` 结果） | 基线拖拽时指针纵向位移套了两层缓动，与 `taskShift = 6*(1-shiftP)` 最大差 6×max|e−e∘e|≈1.83px；虽在 2px 验收线内但已接近上限。 | 指针用 `6 * (1 - p)`（与任务同曲线）或统一用 segment 值；加 2080–2330ms 同步断言。 |
| **N-09** | Minor（演示示意/测试变更） | `web/site/index.html:138-155,177-195,217-233`；`tests/report/test_web_browser_smoke.py:963-1060` | 搭建期 `.sketch` 为静态线框示意，含“周六在北门集合/已保存/周六去灵隐”等关键时刻文案；旧 smoke 的“设计演示期间不得出现‘已保存’”断言被移除并改为 `.sketch:visible` 断言。按 §3.1 线框“三窗内容表示各自的关键时刻”可解释，且搭建期无样例 img src/指针/步骤文字；但若验收将“已保存”等结果词视为“真实结果提前”，需设计/QA 明确。 | 建议请 T-080 设计/QA 确认示意允许结果词；若不允许，将示意改为中性骨架或不在下窗写“已保存”；在测试注释中记录判定依据。 |
| **N-10** | Nit（文档） | `web/live/README.md:77-82,171` 等 | README 主体仍写旧版“约 220ms、8→28px 涟漪”“收到 verdict 后窗头显示‘已结束’”“旧焦点框”等，与文末 T-083 增补（320ms、38px、判定替代过程态、焦点外扩 3px 等）矛盾，易误导后续维护。 | 将旧段落更新/标注“已被 T-083 增补取代”。 |
| **N-11** | Minor（覆盖缺口） | `web/live/live.js:171-193`（`viewGeometry` 的 `crop` 分支）、`web/live/README.md:301` | `view.crop` 坐标裁切分支已实现但当前无任何事件/状态生产者写入 `crop`，也无测试；设计 §4.2“局部取景”当前不可达。 | 明确保留为未来契约并补单元测试（或记录为暂不启用）；否则 README 不应宣称已支持。 |
| **N-12** | Minor（性能） | `web/live/live.js:2733-2734,2884-2920,2637-2674` | 每帧 `renderWindow` 重建 `.win-feedback`、`drawPastTrails`（轨迹抽屉打开时逐帧重建全部 SVG 路径），且 `tagPlacementFits` 每帧读取 `offsetWidth` 触发布局；3–5 窗下未观察到卡顿，但动作多时开销上升。 | 缓存标签尺寸/仅变化时计算避让；`drawPastTrails` 只在轨迹/步数/布局变化时更新；反馈区按内容签名更新。 |
| **N-13** | Nit（R1 边界） | `web/live/live.js:2398-2409`（`ensureWindows` 的 DOM 重排） | 用户主动换位时窗口节点被 `insertBefore` 移动，可能重启其内正在播放的 ripple/focus CSS 动画（既有代码特意避免无关事件重挂以保 R1）；仅发生在换位瞬间且为真实用户动作。 | 布局用 CSS `order`/grid 区域而非移动 DOM，或移动前暂停/忽略已播放动画。 |
| **N-14** | Minor（可访问性一致性） | `web/assets/tokens.css:351-355`、`web/site/site.css:360-364,425-429` | 通用 `:focus-visible` 为 2px 外环 + 4px 白影（视觉深环 2px），而输入/按钮自定义为白间隔 2px + 外环 3px；§2.1 统一要求白 2 + 外环 3。 | 将全局焦点环统一为 `0 0 0 2px var(--focus-halo), 0 0 0 5px var(--focus-ring)` 或等价 outline 规格（报告页保持 `body.report-page` 旧环）。 |
| **N-15** | Nit（视觉/文案待确认） | `web/site/site.css:3041-3044,3655-3658,2531-2546` | ① 桌面 Skill 问题/复测两行并排（2 列），设计 §3.3 写“三行依次标出观看、问题、复测”；② 390 隐藏 `#url-help`“先看测试计划和预计用量”，设计 390 写“下方 44 高一行放范围和用量说明”；③ 桌面 `.evidence-close-mark .close-label` 永远 `opacity:0`（仅手机显示），但顶部时间线已列出第 8 步关闭。 | 请 TJProduct 确认布局/文案是否按实现为准；若否，调整为三行纵排、保留移动端用量说明并明确桌面关闭刻度是否带文字。 |

## 8. 结论、未验证项与证据索引

**最终结论：不通过（需修复后复审）。** 自动化全量 `955 passed, 5 skipped` 与目标测试全绿，范围/品牌/tokens/报告兼容/安全/静态部署门禁通过；但 B-01（真实 `ts_ms` 被秒级 `ts` 覆盖导致 6 秒时间线与锚点错误）、B-02（390 下 N-03 无法再次放大）、B-03（3320ms 搭建中 resize 破坏锚点/窗口几何）均是可复现的功能正确性缺陷，且违背 T-080 §3.1/§3.2/§4.1 的明确验收项，应先修复并补对应真实数据/真实 Chrome 用例后复审。修复后建议同时处理 N-01..N-15 中适合本轮的项（尤其 N-01/N-02/N-03/N-04）。

- **未验证/待补视觉验收**：T-080 §6 要求的三视口录屏/截图（0.30/0.85/1.35/1.90/2.55/3.10/3.40s）、15 秒真实三人并发原速实录、R2/R9/R11 复看、断线/缺模型/样例不可用真实截图等，本报告仅做代码/测试/探针核对，未替代 TJProduct/QA 视觉签收。
- **证据索引**：
  - 设计：`docs/product/v2/design-optimization-v3.md`（§2.1、§2.2、§3.1-3.3、§4.1-4.3、§6）。
  - 差异：`git diff --stat 89df5af..683a445`；`git diff --name-status 89df5af..683a445`；品牌 `docs/v2/brand-baseline.sha256`。
  - 真实样例事件：`samples/replay-demo/live/events.jsonl`（seq 14/22/39/52 等，`ts` 整秒 + `ts_ms` 毫秒）；事件写入：`tapjury/shared/live.py:142-143`。
  - 时间线探针：真实样例回放索引 51（seq52）输出 `data-anchor=1797943142000`、N-01/N-02/N-03 分段见 §7 B-01。
  - 官网探针：390×844 初始 active N-03 → 展开 N-01 → 点击 N-03 展开/窗头/中心仍 N-01；1440→1280 搭建 @1900ms resize 后窗口几何 `(552,140,360×260)/(1272,140,360×260)/(552,672,736×324)`，交接后恢复 `(552,140,328×240)/(896,140,328×240)/(552,396,672×288)`。
  - 测试输出：全量 `955 passed, 5 skipped in 422.87s`；目标 `84 passed in 121.55s`；`tests/cli` `176 passed, 2 skipped in 14.65s`；`tests/cli -k model` `73 passed, 105 deselected in 11.68s`；跳因复跑 `55 passed, 5 skipped in 24.01s`。
