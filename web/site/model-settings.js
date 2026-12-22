/* TapJury v2 模型设置面板（T-028，原生 JS，无外部依赖）。
 *
 * 挂载于 #tj-model-settings-root；若页面顶栏存在 #tj-model-settings-open 与
 * #tj-model-settings-status 则自动联动。三行独立状态：
 *   1. 浏览器执行器（GET /api/health，不涉及任何凭据）
 *   2. 测试用户模型 DeepSeek（必需；POST /api/models/test {kind:"deepseek"}）
 *   3. 浏览器动作模型 Jev Ultrafast（可选；仅勾选后显示，POST /api/models/test {kind:"jev"}）
 *
 * 安全边界：
 *   - 凭据在页面内只驻留于页面 JS 内存（及用户正在输入的密码框）——本页不保存到
 *     浏览器存储、cookie、网址、日志、DOM 属性或错误回显；关闭面板不丢失，页面刷新 /
 *     beforeunload / pagehide / clear() 立即抹除。测试连接与运行时凭据须交给服务端：
 *     运行期间服务端以仅属主可读的临时文件临时存放，运行结束后清理；页面内清除不会
 *     撤回已发出的测试连接或运行请求。测试连接与运行可能产生模型费用。
 *   - 非安全上下文（非 https 且非 localhost/127.0.0.1）显示“仅浏览样例”，
 *     禁用输入并拒绝接收凭据。
 *   - 不自动发起真实测试；仅“本次会话使用”确认后才启用配置。
 *
 * 公开 API（window.TapJuryModelSettings）：
 *   open(options?)    options 可为 {reason, context} 或直接传 context 对象；
 *                     context 也可为字符串（如“返回网页测试 · 已保留…”）
 *   close()
 *   isReady()         DeepSeek 已连接且已“本次会话使用”；勾选 Jev 时 Jev 也须已验证启用
 *   getModelConfig()  就绪时返回 {deepseek:{api_key, model}, jev:{api_key, model, endpoint}|null}，
 *                     未就绪时返回 null
 *   clear()           全局清除全部内存凭据、输入框与进行中的验证
 *   onChange(cb)      订阅变化，cb 收到 {ready, status, mode}；返回取消订阅函数
 *
 * 事件（window 上派发）：
 *   tj-model-settings-change  detail {ready, status, mode}；每次状态变化触发
 *   tj-model-settings-ready   detail {ready, status, mode}；ready 由 false 变为 true 时触发
 *
 * detail.status 取值：ready | needs-config | needs-attention | verifying | readonly
 * detail.mode 取值：none | deepseek | deepseek+jev
 */
(function () {
  "use strict";

  const ENDPOINTS = {
    health: "/api/health",
    modelsTest: "/api/models/test",
  };

  const DEEPSEEK_DEFAULT_MODEL = "deepseek-chat";
  const DEEPSEEK_CUSTOM_VALUE = "__custom__";
  const JEV_MODEL = "jev-latest";
  const JEV_ENDPOINT = "https://api.typesafe.ai/v1/systemone";
  const CLIENT_PROBE_TIMEOUT_MS = 10500;
  const REDACTED = "[已脱敏]";
  const CREDENTIAL_NOTICE_BASE =
    "本页不保存到浏览器存储。测试连接和运行需将凭据交给服务端；运行期间服务端会临时存放（仅属主可读临时文件），运行结束后清理。测试连接与运行可能产生模型费用。";
  const JEV_CREDENTIAL_HINT =
    "本页不保存到浏览器存储。测试连接和启用 Jev 后的运行需将凭据交给服务端；运行期间服务端会临时存放（仅属主可读临时文件），运行结束后清理。测试连接与运行可能产生模型费用。";
  const PUBLIC_CREDENTIAL_NOTICE_PREFIX = "当前为公网部署模式。";

  const PROBE_STATUS = {
    missing_config: {
      label: "缺配置",
      message: "还没选择模型 / 请提供此模型的凭据。",
    },
    auth_failed: {
      label: "授权失败",
      message: "供应商拒绝了本次访问，请检查凭据和模型权限。",
    },
    insufficient_balance: {
      label: "余额不足",
      message: "供应商提示可用余额不足。",
    },
    rate_limited: {
      label: "限流",
      message: "请求过于频繁，请稍后再试。",
    },
    timeout: {
      label: "超时",
      message: "未及时收到验证结果，连接状态未知。",
    },
    incompatible: {
      label: "不兼容",
      message: "当前模型未返回所需的结果格式。",
    },
    error: {
      label: "无法确认",
      message: "暂时无法确认连接，请重新配置或重试。",
    },
  };

  const TOPBAR_TEXT = {
    ready: "本次已就绪",
    "needs-config": "待配置",
    "needs-attention": "需处理",
    verifying: "正在验证…",
    readonly: "仅浏览样例",
  };

  let initialized = false;
  let rootEl = null;
  let panelEl = null;
  let titleEl = null;
  const ui = {};
  let lastTrigger = null;
  let documentKeydownBound = false;
  let lastReady = false;
  let lastEmittedKey = "";
  let healthToken = 0;
  const subscribers = [];

  const state = {
    secure: true,
    open: false,
    reason: null,
    context: null,
    health: null,
    healthState: "loading",
    deepseek: createRowState(DEEPSEEK_DEFAULT_MODEL, true),
    jev: createRowState(JEV_MODEL, false),
  };

  function createRowState(model, isDeepseek) {
    return {
      model: model,
      customModel: "",
      endpoint: isDeepseek ? "" : JEV_ENDPOINT,
      session: null,
      pending: null,
      status: "idle",
      resultState: "",
      resultText: "",
      detail: "",
      latencyMs: null,
      verifying: false,
      controller: null,
      timer: null,
      requestToken: 0,
      timedOut: false,
      userCancelled: false,
    };
  }

  function isSecureLocation() {
    try {
      if (window.location.protocol === "https:") return true;
      const host = String(window.location.hostname || "").toLowerCase();
      return (
        host === "localhost" ||
        host === "127.0.0.1" ||
        host === "::1" ||
        host === "[::1]"
      );
    } catch (error) {
      return false;
    }
  }

  /* ------------------------------------------------------------------ */
  /* DOM helpers (textContent only; no HTML string assembly)            */
  /* ------------------------------------------------------------------ */

  function node(tag, props, children) {
    const el = document.createElement(tag);
    const attrs = props || {};
    Object.keys(attrs).forEach((key) => {
      const value = attrs[key];
      if (value === undefined || value === null) return;
      if (key === "class") {
        el.className = value;
      } else if (key === "text") {
        el.textContent = String(value);
      } else if (key === "hidden") {
        el.hidden = Boolean(value);
      } else if (key === "disabled") {
        el.disabled = Boolean(value);
      } else if (key === "checked") {
        el.checked = Boolean(value);
      } else if (key.startsWith("on") && typeof value === "function") {
        el.addEventListener(key.slice(2).toLowerCase(), value);
      } else {
        el.setAttribute(key, String(value));
      }
    });
    (children || []).forEach((child) => {
      if (child === undefined || child === null) return;
      el.append(child instanceof Node ? child : document.createTextNode(String(child)));
    });
    return el;
  }

  function passwordInput(id, describedBy, placeholder) {
    return node("input", {
      type: "password",
      id: id,
      class: "tj-ms-input",
      autocomplete: "off",
      autocapitalize: "off",
      autocorrect: "off",
      spellcheck: "false",
      placeholder: placeholder || "",
      "aria-describedby": describedBy,
    });
  }

  function buildPanel() {
    rootEl = document.getElementById("tj-model-settings-root");
    if (!rootEl) {
      rootEl = document.createElement("div");
      rootEl.id = "tj-model-settings-root";
      (document.body || document.documentElement).append(rootEl);
    }
    rootEl.className = "tj-ms-root";
    rootEl.hidden = true;
    rootEl.setAttribute("aria-hidden", "true");
    rootEl.setAttribute("data-tj-model-settings-mounted", "1");
    while (rootEl.firstChild) rootEl.removeChild(rootEl.firstChild);

    titleEl = node(
      "h2",
      {
        id: "tj-model-settings-title",
        class: "tj-ms-title",
        tabindex: "-1",
        text: "模型设置",
      },
      []
    );
    const closeBtn = node(
      "button",
      {
        type: "button",
        id: "tj-model-settings-close",
        class: "tj-ms-close",
        "aria-label": "关闭模型设置",
        text: "关闭",
      },
      []
    );
    ui.close = closeBtn;

    const header = node("header", { class: "tj-ms-header" }, [titleEl, closeBtn]);

    ui.context = node("p", {
      id: "tj-model-settings-context",
      class: "tj-ms-context",
      hidden: true,
    });
    ui.readonly = node("p", {
      id: "tj-model-settings-readonly",
      class: "tj-ms-readonly",
      role: "note",
      text: "仅浏览样例 · 当前连接不是 HTTPS 或 localhost/127.0.0.1，不接收模型凭据。",
      hidden: true,
    });

    /* ---------------- Row 1: browser executor ---------------- */
    ui.executorStatus = node("span", {
      id: "tj-model-settings-executor-status",
      class: "tj-ms-pill",
      text: "正在检查…",
    });
    ui.executorDetail = node("p", {
      id: "tj-model-settings-executor-detail",
      class: "tj-ms-row-detail",
      text: "正在读取 /api/health…",
    });
    ui.executorRetry = node("button", {
      type: "button",
      id: "tj-model-settings-executor-retry",
      class: "tj-ms-btn tj-ms-btn-secondary",
      text: "连接本机",
      hidden: true,
    });
    const executorRow = node(
      "section",
      {
        id: "tj-model-settings-executor",
        class: "tj-ms-row",
        "aria-labelledby": "tj-model-settings-executor-title",
      },
      [
        node("div", { class: "tj-ms-row-head" }, [
          node("h3", {
            id: "tj-model-settings-executor-title",
            class: "tj-ms-row-title",
            text: "浏览器执行器",
          }),
          ui.executorStatus,
        ]),
        ui.executorDetail,
        node("div", { class: "tj-ms-actions" }, [ui.executorRetry]),
      ]
    );

    /* ---------------- Row 2: DeepSeek test user model ---------------- */
    ui.deepseekStatus = node("span", {
      id: "tj-model-settings-deepseek-status",
      class: "tj-ms-pill",
      text: "待配置",
    });
    ui.deepseekModel = node("select", {
      id: "tj-model-settings-deepseek-model",
      class: "tj-ms-input",
      "aria-describedby": "tj-model-settings-deepseek-help",
    });
    [
      [DEEPSEEK_DEFAULT_MODEL, "deepseek-chat（默认）"],
      ["deepseek-reasoner", "deepseek-reasoner"],
      [DEEPSEEK_CUSTOM_VALUE, "自定义模型名…"],
    ].forEach(([value, label]) => {
      ui.deepseekModel.append(node("option", { value: value, text: label }));
    });
    ui.deepseekModel.value = DEEPSEEK_DEFAULT_MODEL;

    ui.deepseekCustom = node("input", {
      type: "text",
      id: "tj-model-settings-deepseek-model-custom",
      class: "tj-ms-input",
      autocomplete: "off",
      autocapitalize: "off",
      spellcheck: "false",
      placeholder: "例如 deepseek-chat",
    });
    ui.deepseekKey = passwordInput(
      "tj-model-settings-deepseek-key",
      "tj-model-settings-deepseek-hint tj-model-settings-deepseek-help",
      "API Key（本页不保存到浏览器存储）"
    );
    ui.deepseekTest = node("button", {
      type: "button",
      id: "tj-model-settings-deepseek-test",
      class: "tj-ms-btn tj-ms-btn-primary",
      text: "测试连接",
    });
    ui.deepseekCancel = node("button", {
      type: "button",
      id: "tj-model-settings-deepseek-cancel",
      class: "tj-ms-btn tj-ms-btn-secondary",
      text: "取消验证",
      hidden: true,
    });
    ui.deepseekUse = node("button", {
      type: "button",
      id: "tj-model-settings-deepseek-use",
      class: "tj-ms-btn tj-ms-btn-secondary",
      text: "本次会话使用",
      disabled: true,
    });

    ui.deepseekHint = node("p", {
      id: "tj-model-settings-deepseek-hint",
      class: "tj-ms-hint",
      text: CREDENTIAL_NOTICE_BASE,
    });

    ui.deepseekForm = node("div", { id: "tj-model-settings-deepseek-form", class: "tj-ms-form" }, [
      node("label", { class: "tj-ms-label", for: "tj-model-settings-deepseek-model", text: "模型" }),
      ui.deepseekModel,
      node(
        "div",
        { id: "tj-model-settings-deepseek-custom-wrap", class: "tj-ms-subfield", hidden: true },
        [
          node("label", {
            class: "tj-ms-label",
            for: "tj-model-settings-deepseek-model-custom",
            text: "自定义模型名",
          }),
          ui.deepseekCustom,
        ]
      ),
      ui.deepseekHint,
      node("label", {
        class: "tj-ms-label",
        for: "tj-model-settings-deepseek-key",
        text: "API Key",
      }),
      ui.deepseekKey,
      node("div", { class: "tj-ms-actions" }, [ui.deepseekTest, ui.deepseekCancel, ui.deepseekUse]),
    ]);

    ui.deepseekConfiguredText = node("span", {
      id: "tj-model-settings-deepseek-configured-text",
      class: "tj-ms-configured-text",
      text: "本次已配置",
    });
    ui.deepseekReplace = node("button", {
      type: "button",
      id: "tj-model-settings-deepseek-replace",
      class: "tj-ms-link-btn",
      text: "替换",
    });
    ui.deepseekDisconnect = node("button", {
      type: "button",
      id: "tj-model-settings-deepseek-disconnect",
      class: "tj-ms-link-btn",
      text: "断开",
    });
    ui.deepseekClear = node("button", {
      type: "button",
      id: "tj-model-settings-deepseek-clear",
      class: "tj-ms-link-btn",
      "aria-label": "立即清除 DeepSeek 配置",
      text: "立即清除",
    });
    ui.deepseekConfigured = node(
      "div",
      {
        id: "tj-model-settings-deepseek-configured",
        class: "tj-ms-configured",
        hidden: true,
      },
      [
        ui.deepseekConfiguredText,
        node("span", { class: "tj-ms-sep", "aria-hidden": "true", text: " · " }),
        ui.deepseekReplace,
        node("span", { class: "tj-ms-sep", "aria-hidden": "true", text: " / " }),
        ui.deepseekDisconnect,
        node("span", { class: "tj-ms-sep", "aria-hidden": "true", text: " / " }),
        ui.deepseekClear,
      ]
    );

    ui.deepseekResult = node("div", {
      id: "tj-model-settings-deepseek-result",
      class: "tj-ms-result",
      role: "status",
      "aria-live": "polite",
    });
    ui.deepseekHelp = node("p", {
      id: "tj-model-settings-deepseek-help",
      class: "tj-ms-hint",
      text: "页面内凭据仅用于本次页面会话，测试连接和运行时交给服务端处理。",
    });

    const deepseekRow = node(
      "section",
      {
        id: "tj-model-settings-deepseek",
        class: "tj-ms-row",
        "aria-labelledby": "tj-model-settings-deepseek-title",
      },
      [
        node("div", { class: "tj-ms-row-head" }, [
          node("h3", {
            id: "tj-model-settings-deepseek-title",
            class: "tj-ms-row-title",
            text: "测试用户模型",
          }),
          ui.deepseekStatus,
        ]),
        node("p", {
          class: "tj-ms-row-desc",
          text: "DeepSeek 负责规划、决策、文字输入和判定（必需）。",
        }),
        ui.deepseekForm,
        ui.deepseekConfigured,
        ui.deepseekResult,
        ui.deepseekHelp,
      ]
    );

    /* ---------------- Row 3: optional Jev action model ---------------- */
    ui.jevStatus = node("span", {
      id: "tj-model-settings-jev-status",
      class: "tj-ms-pill",
      text: "未启用",
    });
    ui.jevEnabled = node("input", {
      type: "checkbox",
      id: "tj-model-settings-jev-enabled",
    });
    ui.jevMode = node("p", {
      id: "tj-model-settings-mode",
      class: "tj-ms-mode",
      text: "当前由 DeepSeek 决策，独立 Chrome 执行并复核。",
    });
    ui.jevKey = passwordInput(
      "tj-model-settings-jev-key",
      "tj-model-settings-jev-hint tj-model-settings-jev-help",
      "Jev / TypeSafe API Key（本页不保存到浏览器存储）"
    );
    ui.jevModel = node("select", {
      id: "tj-model-settings-jev-model",
      class: "tj-ms-input",
    });
    ui.jevModel.append(
      node("option", { value: JEV_MODEL, text: "jev-latest（TypeSafe System One）" })
    );
    ui.jevModel.value = JEV_MODEL;
    ui.jevEndpoint = node("input", {
      type: "url",
      id: "tj-model-settings-jev-endpoint",
      class: "tj-ms-input",
      readonly: "readonly",
      "aria-readonly": "true",
      autocomplete: "off",
      spellcheck: "false",
    });
    ui.jevEndpoint.value = JEV_ENDPOINT;
    ui.jevTest = node("button", {
      type: "button",
      id: "tj-model-settings-jev-test",
      class: "tj-ms-btn tj-ms-btn-primary",
      text: "测试连接",
    });
    ui.jevCancel = node("button", {
      type: "button",
      id: "tj-model-settings-jev-cancel",
      class: "tj-ms-btn tj-ms-btn-secondary",
      text: "取消验证",
      hidden: true,
    });
    ui.jevUse = node("button", {
      type: "button",
      id: "tj-model-settings-jev-use",
      class: "tj-ms-btn tj-ms-btn-secondary",
      text: "本次会话使用",
      disabled: true,
    });

    ui.jevHint = node("p", {
      id: "tj-model-settings-jev-hint",
      class: "tj-ms-hint",
      text: JEV_CREDENTIAL_HINT,
    });

    ui.jevForm = node("div", { id: "tj-model-settings-jev-form", class: "tj-ms-form", hidden: true }, [
      ui.jevHint,
      node("label", { class: "tj-ms-label", for: "tj-model-settings-jev-key", text: "Jev API Key" }),
      ui.jevKey,
      node("label", { class: "tj-ms-label", for: "tj-model-settings-jev-model", text: "Jev 模型" }),
      ui.jevModel,
      node("label", {
        class: "tj-ms-label",
        for: "tj-model-settings-jev-endpoint",
        text: "Jev endpoint（仅可信供应商地址）",
      }),
      ui.jevEndpoint,
      node("div", { class: "tj-ms-actions" }, [ui.jevTest, ui.jevCancel, ui.jevUse]),
    ]);

    ui.jevConfiguredText = node("span", {
      id: "tj-model-settings-jev-configured-text",
      class: "tj-ms-configured-text",
      text: "本次已配置",
    });
    ui.jevReplace = node("button", {
      type: "button",
      id: "tj-model-settings-jev-replace",
      class: "tj-ms-link-btn",
      text: "替换",
    });
    ui.jevDisconnect = node("button", {
      type: "button",
      id: "tj-model-settings-jev-disconnect",
      class: "tj-ms-link-btn",
      text: "断开",
    });
    ui.jevClear = node("button", {
      type: "button",
      id: "tj-model-settings-jev-clear",
      class: "tj-ms-link-btn",
      "aria-label": "立即清除 Jev 配置",
      text: "立即清除",
    });
    ui.jevConfigured = node(
      "div",
      {
        id: "tj-model-settings-jev-configured",
        class: "tj-ms-configured",
        hidden: true,
      },
      [
        ui.jevConfiguredText,
        node("span", { class: "tj-ms-sep", "aria-hidden": "true", text: " · " }),
        ui.jevReplace,
        node("span", { class: "tj-ms-sep", "aria-hidden": "true", text: " / " }),
        ui.jevDisconnect,
        node("span", { class: "tj-ms-sep", "aria-hidden": "true", text: " / " }),
        ui.jevClear,
      ]
    );

    ui.jevResult = node("div", {
      id: "tj-model-settings-jev-result",
      class: "tj-ms-result",
      role: "status",
      "aria-live": "polite",
    });
    ui.jevHelp = node("p", {
      id: "tj-model-settings-jev-help",
      class: "tj-ms-hint",
      text: "Jev 失败或未验证时不会显示就绪，也不会静默降级到其他动作模型。",
    });

    const jevToggleLabel = node(
      "label",
      { class: "tj-ms-check", for: "tj-model-settings-jev-enabled" },
      [ui.jevEnabled, node("span", { text: "使用 Jev Ultrafast 选择动作和目标" })]
    );

    const jevRow = node(
      "section",
      {
        id: "tj-model-settings-jev",
        class: "tj-ms-row",
        "aria-labelledby": "tj-model-settings-jev-title",
      },
      [
        node("div", { class: "tj-ms-row-head" }, [
          node("h3", {
            id: "tj-model-settings-jev-title",
            class: "tj-ms-row-title",
            text: "浏览器动作模型（可选）",
          }),
          ui.jevStatus,
        ]),
        jevToggleLabel,
        ui.jevMode,
        ui.jevForm,
        ui.jevConfigured,
        ui.jevResult,
        ui.jevHelp,
      ]
    );

    ui.credentialNotice = node("p", {
      id: "tj-model-settings-credential-notice",
      class: "tj-ms-credential-notice",
      role: "note",
      text: CREDENTIAL_NOTICE_BASE,
    });

    const body = node("div", { id: "tj-model-settings-body", class: "tj-ms-body" }, [
      executorRow,
      deepseekRow,
      jevRow,
      ui.credentialNotice,
    ]);

    /* ---------------- Footer ---------------- */
    ui.globalClear = node("button", {
      type: "button",
      id: "tj-model-settings-global-clear",
      class: "tj-ms-btn tj-ms-btn-secondary",
      text: "全局清除",
    });
    ui.announcer = node("span", {
      id: "tj-model-settings-announcer",
      class: "tj-ms-announcer",
      role: "status",
      "aria-live": "polite",
    });
    ui.primaryHint = node("span", {
      id: "tj-model-settings-primary-hint",
      class: "tj-ms-footer-hint",
      hidden: true,
    });
    ui.primary = node("button", {
      type: "button",
      id: "tj-model-settings-primary",
      class: "tj-ms-btn tj-ms-btn-primary",
      text: "完成",
    });
    const footer = node("footer", { class: "tj-ms-footer" }, [
      node("div", { class: "tj-ms-footer-left" }, [ui.globalClear, ui.announcer]),
      node("div", { class: "tj-ms-footer-right" }, [ui.primaryHint, ui.primary]),
    ]);

    panelEl = node(
      "div",
      {
        id: "tj-model-settings-panel",
        class: "tj-ms-panel",
        role: "dialog",
        "aria-modal": "true",
        "aria-labelledby": "tj-model-settings-title",
      },
      [header, ui.context, ui.readonly, body, footer]
    );
    rootEl.append(panelEl);
  }

  /* ------------------------------------------------------------------ */
  /* Rendering                                                           */
  /* ------------------------------------------------------------------ */

  function sanitizeText(value, extraSecrets) {
    let text = value === undefined || value === null ? "" : String(value);
    const secrets = [];
    [state.deepseek, state.jev].forEach((row) => {
      if (row.session && row.session.api_key) secrets.push(row.session.api_key);
      if (row.pending && row.pending.api_key) secrets.push(row.pending.api_key);
    });
    if (ui.deepseekKey && ui.deepseekKey.value) secrets.push(ui.deepseekKey.value.trim());
    if (ui.jevKey && ui.jevKey.value) secrets.push(ui.jevKey.value.trim());
    if (Array.isArray(extraSecrets)) {
      extraSecrets.forEach((item) => {
        if (typeof item === "string" && item) secrets.push(item);
      });
    }
    secrets.forEach((secret) => {
      if (typeof secret === "string" && secret) {
        text = text.split(secret).join(REDACTED);
      }
    });
    return text;
  }

  function deepseekModelValue() {
    if (!ui.deepseekModel) return DEEPSEEK_DEFAULT_MODEL;
    const selected = ui.deepseekModel.value;
    if (selected === DEEPSEEK_CUSTOM_VALUE) {
      return ui.deepseekCustom ? ui.deepseekCustom.value.trim() : "";
    }
    return selected;
  }

  function jevKeyValue() {
    return ui.jevKey ? ui.jevKey.value.trim() : "";
  }

  function jevEndpointValue() {
    if (!ui.jevEndpoint) return JEV_ENDPOINT;
    const value = String(ui.jevEndpoint.value || "").trim();
    return value || JEV_ENDPOINT;
  }

  function isReady() {
    if (!state.secure) return false;
    if (!state.deepseek.session) return false;
    if (state.jev.enabled && !state.jev.session) return false;
    return true;
  }

  function currentMode() {
    if (!state.deepseek.session) return "none";
    return state.jev.enabled ? "deepseek+jev" : "deepseek";
  }

  function hasProbeError(row) {
    if (!row || !row.status || row.status === "idle" || row.status === "cleared" || row.status === "disconnected") {
      return false;
    }
    return Boolean(row.resultState) && row.resultState !== "connected" && row.resultState !== "verifying";
  }

  function computeStatus() {
    if (!state.secure) return "readonly";
    if (state.deepseek.verifying || state.jev.verifying) return "verifying";
    if (isReady()) return "ready";
    let attention = false;
    if (
      hasProbeError(state.deepseek) ||
      state.deepseek.status === "disconnected" ||
      (state.deepseek.pending && state.deepseek.status === "connected")
    ) {
      attention = true;
    }
    if (state.jev.enabled) {
      if (!state.jev.session) attention = true;
      else if (hasProbeError(state.jev) || state.jev.status === "disconnected") attention = true;
    }
    if (state.jev.verifying) attention = true;
    return attention ? "needs-attention" : "needs-config";
  }

  function normalizeContext(value) {
    if (typeof value === "string") {
      const trimmed = value.trim();
      return trimmed ? trimmed : null;
    }
    if (value && typeof value === "object") return value;
    return null;
  }

  function renderContext() {
    if (!ui.context) return;
    const hasString = typeof state.context === "string" && state.context.trim() !== "";
    const ctx =
      state.context && typeof state.context === "object" ? state.context : null;
    const show = Boolean(ctx) || hasString || state.reason === "need-model";
    if (!show) {
      ui.context.hidden = true;
      ui.context.textContent = "";
      return;
    }
    if (hasString) {
      const value = state.context.trim();
      ui.context.textContent = value.indexOf("返回网页测试") === 0
        ? value
        : "返回网页测试 · " + value;
      ui.context.hidden = false;
      return;
    }
    const bits = [];
    let countText = "";
    if (ctx) {
      const hasText = (value) => typeof value === "string" && value.trim() !== "";
      if (hasText(ctx.url)) bits.push("网址");
      let hasGoal = false;
      ["goal", "target", "include", "exclude"].forEach((key) => {
        const value = ctx[key];
        if (Array.isArray(value)) {
          if (value.some((item) => hasText(item))) hasGoal = true;
        } else if (hasText(value)) {
          hasGoal = true;
        }
      });
      if (hasGoal) bits.push("目标");
      let count = ctx.userCount;
      if (count === undefined || count === null) count = ctx.user_count;
      if (count === undefined || count === null) count = ctx.count;
      if (count === undefined || count === null) count = ctx.users;
      if (Array.isArray(count)) count = count.length;
      if (typeof count === "string" && /^\d+$/.test(count.trim())) {
        count = parseInt(count.trim(), 10);
      }
      if (typeof count === "number" && Number.isFinite(count) && count > 0) {
        countText = Math.round(count) + " 人设置";
      }
    }
    let text = "返回网页测试";
    let phrase = bits.join("、");
    if (countText) {
      phrase = bits.length > 0 ? phrase + "和 " + countText : countText;
    }
    if (phrase) {
      text += " · 已保留" + phrase;
    }
    ui.context.textContent = text;
    ui.context.hidden = false;
  }

  function executorLocation(health) {
    if (!health || typeof health !== "object") return "local";
    let cloud =
      health.cloud === true ||
      health.public === true ||
      health.public_mode === true ||
      health.is_cloud === true;
    const candidates = [
      health.executor,
      health.executor_mode,
      health.executor_location,
      health.location,
      health.mode,
      health.environment,
      health.deployment,
    ];
    if (health.executor && typeof health.executor === "object") {
      if (health.executor.cloud === true || health.executor.public === true) cloud = true;
      candidates.push(
        health.executor.mode,
        health.executor.location,
        health.executor.environment,
        health.executor.kind
      );
    }
    candidates.forEach((value) => {
      if (typeof value === "string") {
        const lowered = value.toLowerCase();
        if (
          lowered.includes("cloud") ||
          lowered.includes("public") ||
          lowered.includes("remote") ||
          lowered.includes("云端")
        ) {
          cloud = true;
        }
      }
    });
    return cloud ? "cloud" : "local";
  }

  function executorConcurrency(health) {
    if (!health || typeof health !== "object") return null;
    const nodes = [health];
    if (health.executor && typeof health.executor === "object") nodes.push(health.executor);
    if (health.browser && typeof health.browser === "object") nodes.push(health.browser);
    const keys = [
      "max_concurrency",
      "available_concurrency",
      "concurrency",
      "max_concurrent",
      "max_concurrent_users",
      "max_concurrent_runs",
      "concurrent_users",
      "concurrent_runs",
      "available_slots",
      "capacity",
      "slots",
    ];
    for (const source of nodes) {
      for (const key of keys) {
        let value = source[key];
        if (value && typeof value === "object" && !Array.isArray(value)) {
          value =
            value.available !== undefined
              ? value.available
              : value.max !== undefined
                ? value.max
                : value.total !== undefined
                  ? value.total
                  : value.count;
        }
        if (typeof value === "string" && /^\d+$/.test(value.trim())) {
          value = parseInt(value.trim(), 10);
        }
        if (typeof value === "number" && Number.isFinite(value) && value >= 0) {
          return value;
        }
      }
    }
    return null;
  }

  function renderExecutor() {
    if (!ui.executorStatus) return;
    if (state.healthState === "connected") {
      ui.executorStatus.textContent = "可用";
      ui.executorStatus.dataset.state = "connected";
      const location = executorLocation(state.health);
      const locationText = location === "cloud" ? "隔离 Chrome · 云端" : "隔离 Chrome · 本机";
      const concurrency = executorConcurrency(state.health);
      const concurrencyText =
        concurrency !== null ? "可用并发 " + concurrency : "可用并发未提供";
      ui.executorDetail.textContent = locationText + " · " + concurrencyText;
      ui.executorRetry.hidden = true;
      return;
    }
    if (state.healthState === "loading") {
      ui.executorStatus.textContent = "正在检查…";
      ui.executorStatus.dataset.state = "loading";
      ui.executorDetail.textContent = "正在读取 /api/health…";
      ui.executorRetry.hidden = true;
      return;
    }
    ui.executorStatus.textContent = "未连接";
    ui.executorStatus.dataset.state = "disconnected";
    ui.executorDetail.textContent = "本机执行器未连接（/api/health 不可用）。";
    ui.executorRetry.hidden = false;
  }

  function probePillText(row, configuredText) {
    if (!state.secure) return "仅浏览样例";
    if (row.session) return configuredText;
    if (row.verifying) return "正在验证…";
    if (row.pending && row.status === "connected") return "待确认";
    if (row.status === "disconnected") return "已断开";
    if (row.status === "cleared") return "已清除";
    if (row.resultState && PROBE_STATUS[row.resultState]) {
      return PROBE_STATUS[row.resultState].label;
    }
    if (row.resultText) return "待验证";
    return null;
  }

  function renderResult(el, row) {
    if (!el) return;
    el.textContent = "";
    const line = state.secure ? row.resultText : "";
    const detail = state.secure ? row.detail : "";
    if (line) {
      el.append(node("strong", { class: "tj-ms-result-line", text: line }));
    }
    if (detail) {
      el.append(node("p", { class: "tj-ms-result-detail", text: detail }));
    }
    el.hidden = !line && !detail;
    el.dataset.state = row.resultState || row.status || "";
  }

  function renderDeepseek() {
    if (!ui.deepseekStatus) return;
    const row = state.deepseek;
    const secure = state.secure;
    const configured = Boolean(row.session);
    const verifying = row.verifying;

    ui.deepseekStatus.textContent = probePillText(row, "已就绪") || "待配置";
    ui.deepseekStatus.dataset.state = configured
      ? "ready"
      : verifying
        ? "verifying"
        : row.pending && row.status === "connected"
          ? "pending"
          : row.resultState || row.status || "idle";

    ui.deepseekForm.hidden = configured;
    ui.deepseekConfigured.hidden = !configured;
    if (configured) {
      ui.deepseekConfiguredText.textContent = "本次已配置 · " + row.session.model;
    } else {
      if (ui.deepseekModel.value !== row.model) ui.deepseekModel.value = row.model;
      const custom = row.model === DEEPSEEK_CUSTOM_VALUE;
      const customWrap = document.getElementById("tj-model-settings-deepseek-custom-wrap");
      if (customWrap) customWrap.hidden = !custom;
      if (custom && ui.deepseekCustom.value !== row.customModel) {
        ui.deepseekCustom.value = row.customModel;
      }
    }

    ui.deepseekModel.disabled = !secure || verifying;
    ui.deepseekCustom.disabled = !secure || verifying;
    ui.deepseekKey.disabled = !secure || verifying;
    ui.deepseekTest.disabled = !secure || verifying;
    ui.deepseekCancel.hidden = !verifying;
    ui.deepseekCancel.disabled = !verifying;
    ui.deepseekUse.disabled =
      !secure || verifying || !(row.pending && row.status === "connected");
    ui.deepseekReplace.disabled = !secure;
    ui.deepseekDisconnect.disabled = !secure;
    ui.deepseekClear.disabled = !secure;
    renderResult(ui.deepseekResult, row);
  }

  function jevModeText() {
    if (!state.secure) return "仅浏览样例 · 不接收模型凭据。";
    const row = state.jev;
    if (!row.enabled) return "当前由 DeepSeek 决策，独立 Chrome 执行并复核";
    if (row.session) return "已启用 Jev Ultrafast · 选择动作与目标";
    if (row.verifying) return "Jev Ultrafast 正在验证 · 未就绪（不会静默降级）";
    if (row.pending && row.status === "connected") {
      return "Jev Ultrafast 待确认 · 点击“本次会话使用”后启用（不会静默降级）";
    }
    if (hasProbeError(row) || row.status === "disconnected" || row.status === "cleared") {
      return "动作模型未就绪 · 本次未执行该动作（不会静默降级）";
    }
    return "Jev Ultrafast 待验证 · 未就绪（不会静默降级）";
  }

  function renderJev() {
    if (!ui.jevStatus) return;
    const row = state.jev;
    const secure = state.secure;
    const enabled = Boolean(row.enabled);
    const configured = Boolean(enabled && row.session);
    const verifying = row.verifying;

    ui.jevEnabled.checked = enabled;
    ui.jevEnabled.disabled = !secure;

    ui.jevStatus.textContent = !enabled
      ? secure
        ? "未启用"
        : "仅浏览样例"
      : probePillText(row, "已启用") || "需验证";
    ui.jevStatus.dataset.state = configured
      ? "ready"
      : verifying
        ? "verifying"
        : enabled
          ? row.pending && row.status === "connected"
            ? "pending"
            : row.resultState || row.status || "idle"
          : "idle";

    ui.jevMode.textContent = jevModeText();
    ui.jevForm.hidden = !enabled || configured;
    ui.jevConfigured.hidden = !configured;
    if (configured) {
      ui.jevConfiguredText.textContent = "本次已配置 · " + row.session.model;
    }

    ui.jevKey.disabled = !secure || !enabled || verifying;
    ui.jevModel.disabled = !secure || !enabled || verifying;
    ui.jevEndpoint.disabled = !secure || !enabled || verifying;
    ui.jevTest.disabled = !secure || !enabled || verifying;
    ui.jevCancel.hidden = !verifying;
    ui.jevCancel.disabled = !verifying;
    ui.jevUse.disabled =
      !secure || !enabled || verifying || !(row.pending && row.status === "connected");
    ui.jevReplace.disabled = !secure;
    ui.jevDisconnect.disabled = !secure;
    ui.jevClear.disabled = !secure;
    renderResult(ui.jevResult, enabled ? row : { resultText: "", detail: "", resultState: "", status: "idle" });
  }

  function renderCredentialNotice() {
    if (!ui.credentialNotice) return;
    const isPublic = executorLocation(state.health) === "cloud";
    ui.credentialNotice.textContent =
      (isPublic ? PUBLIC_CREDENTIAL_NOTICE_PREFIX : "") + CREDENTIAL_NOTICE_BASE;
    ui.credentialNotice.dataset.deployment = isPublic ? "public" : "local";
  }

  function renderFooter() {
    const hasContext = Boolean(state.context) || state.reason === "need-model";
    if (hasContext) {
      ui.primary.textContent = "返回并继续规划";
      ui.primary.disabled = !isReady();
      let hint = "";
      if (!state.secure) hint = "仅浏览样例 · 不接收模型凭据";
      else if (!state.deepseek.session) hint = "请先验证并启用测试用户模型";
      else if (state.jev.enabled && !state.jev.session) {
        hint = "Jev Ultrafast 已勾选但尚未验证启用；请完成验证或关闭 Jev";
      } else if (state.deepseek.verifying || state.jev.verifying) hint = "正在验证…";
      ui.primaryHint.textContent = hint;
      ui.primaryHint.hidden = !hint;
    } else {
      ui.primary.textContent = "完成";
      ui.primary.disabled = false;
      ui.primaryHint.textContent = "";
      ui.primaryHint.hidden = true;
    }
    ui.globalClear.disabled = false;
  }

  function focusIsInsidePanel() {
    const active = document.activeElement;
    if (!active || !panelEl || !panelEl.contains(active)) return false;
    if (active.closest("[hidden]")) return false;
    return true;
  }

  function render() {
    if (!initialized || !rootEl) return;
    const restoreFocus =
      state.open && panelEl && panelEl.contains(document.activeElement);
    rootEl.hidden = !state.open;
    rootEl.setAttribute("aria-hidden", state.open ? "false" : "true");
    ui.readonly.hidden = state.secure;
    renderContext();
    renderExecutor();
    renderDeepseek();
    renderJev();
    renderCredentialNotice();
    renderFooter();
    renderTopbar({ ready: isReady(), status: computeStatus(), mode: currentMode() });
    if (restoreFocus && !focusIsInsidePanel() && titleEl) {
      try {
        titleEl.focus();
      } catch (error) {
        /* ignore focus failures */
      }
    }
  }

  function updateTopbar(payload) {
    const statusEl = document.getElementById("tj-model-settings-status");
    if (statusEl) {
      statusEl.textContent = TOPBAR_TEXT[payload.status] || "待配置";
      statusEl.dataset.state = payload.status;
    }
    const openBtn = document.getElementById("tj-model-settings-open");
    if (openBtn) {
      if (!openBtn.hasAttribute("aria-haspopup")) openBtn.setAttribute("aria-haspopup", "dialog");
      if (!openBtn.hasAttribute("aria-controls")) openBtn.setAttribute("aria-controls", "tj-model-settings-panel");
    }
  }

  function renderTopbar(payload) {
    updateTopbar(payload);
  }

  function announce(message) {
    if (ui.announcer) ui.announcer.textContent = message || "";
  }

  function emitChange(force) {
    if (!initialized) return;
    const payload = { ready: isReady(), status: computeStatus(), mode: currentMode() };
    const key = JSON.stringify(payload);
    updateTopbar(payload);
    subscribers.forEach((callback) => {
      try {
        callback({ ready: payload.ready, status: payload.status, mode: payload.mode });
      } catch (error) {
        /* subscriber errors must not break the panel */
      }
    });
    if (!force && key === lastEmittedKey) {
      lastReady = payload.ready;
      return;
    }
    lastEmittedKey = key;
    if (payload.ready && !lastReady) {
      lastReady = true;
      dispatch("tj-model-settings-ready", payload);
    } else {
      lastReady = payload.ready;
    }
    dispatch("tj-model-settings-change", payload);
  }

  function dispatch(name, payload) {
    const detail = { ready: payload.ready, status: payload.status, mode: payload.mode };
    try {
      window.dispatchEvent(new CustomEvent(name, { detail: detail }));
    } catch (error) {
      /* ignore environments without CustomEvent */
    }
  }

  /* ------------------------------------------------------------------ */
  /* Health (browser executor row)                                       */
  /* ------------------------------------------------------------------ */

  async function fetchHealth() {
    const token = ++healthToken;
    if (!state.health) {
      state.healthState = "loading";
      render();
    }
    try {
      const response = await fetch(ENDPOINTS.health, {
        method: "GET",
        headers: { Accept: "application/json" },
        cache: "no-store",
        credentials: "same-origin",
      });
      let data = null;
      try {
        data = await response.json();
      } catch (error) {
        data = null;
      }
      if (token !== healthToken) return;
      if (response.ok && data && typeof data === "object" && data.ok === true) {
        state.health = data;
        state.healthState = "connected";
      } else {
        state.health = null;
        state.healthState = "disconnected";
      }
    } catch (error) {
      if (token !== healthToken) return;
      state.health = null;
      state.healthState = "disconnected";
    }
    render();
  }

  /* ------------------------------------------------------------------ */
  /* Model probes (DeepSeek / Jev independent)                           */
  /* ------------------------------------------------------------------ */

  function classifyProbeResult(data, submittedKey) {
    const rawStatus = typeof data.status === "string" ? data.status.trim().toLowerCase() : "";
    let status = rawStatus;
    if (!status) status = data.ok === true ? "connected" : "error";
    if (status === "connected" && data.ok === false) status = "error";
    const latencyRaw = data.latency_ms;
    const latency =
      typeof latencyRaw === "number" && Number.isFinite(latencyRaw) && latencyRaw >= 0
        ? Math.round(latencyRaw)
        : null;
    const serverMessage = typeof data.message === "string" ? data.message.trim() : "";
    if (status === "connected") {
      const resultText = latency !== null ? "已连接 · 耗时 " + latency + " ms" : "已连接";
      return {
        kind: "connected",
        resultStatus: "connected",
        resultText: resultText,
        serverMessage: serverMessage,
        latencyMs: latency,
        submittedKey: submittedKey,
      };
    }
    const known = Object.prototype.hasOwnProperty.call(PROBE_STATUS, status) ? status : "error";
    return {
      kind: "error",
      resultStatus: known,
      label: PROBE_STATUS[known].label,
      detail: PROBE_STATUS[known].message,
      serverMessage: serverMessage,
      latencyMs: latency,
      submittedKey: submittedKey,
    };
  }

  function focusMissing(kind) {
    if (!state.secure) return;
    if (kind === "deepseek") {
      const model = deepseekModelValue();
      if (!model) {
        if (state.deepseek.model === DEEPSEEK_CUSTOM_VALUE) ui.deepseekCustom.focus();
        else ui.deepseekModel.focus();
        return;
      }
      ui.deepseekKey.focus();
      return;
    }
    if (!jevKeyValue()) {
      ui.jevKey.focus();
      return;
    }
    if (!jevEndpointValue()) {
      ui.jevEndpoint.focus();
      return;
    }
    ui.jevModel.focus();
  }

  function applyLocalMissing(kind, message) {
    const row = state[kind];
    row.verifying = false;
    row.pending = null;
    row.status = "missing_config";
    row.resultState = "missing_config";
    row.resultText = PROBE_STATUS.missing_config.label;
    row.detail = message || PROBE_STATUS.missing_config.message;
    row.latencyMs = null;
    render();
    emitChange();
    focusMissing(kind);
  }

  function startProbe(kind, config, modelForSession) {
    const row = state[kind];
    if (!state.secure || row.verifying) return;
    const token = ++row.requestToken;
    row.verifying = true;
    row.status = "verifying";
    row.resultState = "verifying";
    row.resultText = "正在验证…";
    row.detail =
      kind === "deepseek"
        ? "正在向 DeepSeek 发起一次最小真实请求…"
        : "正在向 Jev 发起一次最小真实请求…";
    row.latencyMs = null;
    row.pending = null;
    row.timedOut = false;
    row.userCancelled = false;
    announce("");
    if (row.timer) {
      clearTimeout(row.timer);
      row.timer = null;
    }
    const controller = new AbortController();
    row.controller = controller;
    row.timer = setTimeout(() => {
      if (token !== row.requestToken) return;
      row.timedOut = true;
      try {
        controller.abort();
      } catch (error) {
        /* ignore abort errors */
      }
    }, CLIENT_PROBE_TIMEOUT_MS);
    render();
    emitChange();
    runProbe(row, kind, token, config, controller, modelForSession).catch(function () {
      /* runProbe handles its own failures; never surface raw errors */
    });
  }

  async function runProbe(row, kind, token, config, controller) {
    let outcome;
    const submittedKey = typeof config.api_key === "string" ? config.api_key : "";
    try {
      const response = await fetch(ENDPOINTS.modelsTest, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({ kind: kind, config: config }),
        cache: "no-store",
        credentials: "same-origin",
        signal: controller.signal,
      });
      let data = null;
      try {
        const text = await response.text();
        if (text) {
          try {
            data = JSON.parse(text);
          } catch (error) {
            data = null;
          }
        }
      } catch (error) {
        data = null;
      }
      if (token !== row.requestToken) return;
      if (!response.ok) {
        let serverMsg = "";
        if (data && typeof data === "object") {
          if (typeof data.error === "string") serverMsg = data.error;
          else if (typeof data.message === "string") serverMsg = data.message;
        }
        outcome = {
          kind: "error",
          resultStatus: "error",
          label: PROBE_STATUS.error.label,
          detail: PROBE_STATUS.error.message,
          serverMessage: "HTTP " + response.status + (serverMsg ? "：" + serverMsg : ""),
          latencyMs: null,
          submittedKey: submittedKey,
        };
      } else if (!data || typeof data !== "object") {
        outcome = {
          kind: "error",
          resultStatus: "incompatible",
          label: PROBE_STATUS.incompatible.label,
          detail: PROBE_STATUS.incompatible.message,
          serverMessage: "",
          latencyMs: null,
          submittedKey: submittedKey,
        };
      } else {
        outcome = classifyProbeResult(data, submittedKey);
      }
    } catch (error) {
      if (token !== row.requestToken) return;
      if (row.userCancelled) {
        outcome = { kind: "cancelled" };
      } else if (row.timedOut || (error && error.name === "AbortError")) {
        outcome = {
          kind: "error",
          resultStatus: "timeout",
          label: PROBE_STATUS.timeout.label,
          detail: PROBE_STATUS.timeout.message,
          serverMessage: "",
          latencyMs: null,
          submittedKey: submittedKey,
        };
      } else {
        outcome = {
          kind: "error",
          resultStatus: "error",
          label: PROBE_STATUS.error.label,
          detail: "暂时无法确认连接，请检查本机服务后重试。",
          serverMessage: "",
          latencyMs: null,
          submittedKey: submittedKey,
        };
      }
    }
    if (token !== row.requestToken) return;
    finishProbe(row, kind, token, outcome, config);
  }

  function finishProbe(row, kind, token, outcome, config) {
    if (token !== row.requestToken) return;
    if (row.timer) {
      clearTimeout(row.timer);
      row.timer = null;
    }
    row.controller = null;
    row.verifying = false;
    const extra = [];
    if (config && typeof config.api_key === "string" && config.api_key) extra.push(config.api_key);
    if (outcome && outcome.submittedKey) extra.push(outcome.submittedKey);
    if (!outcome || outcome.kind === "cancelled") {
      row.status = "idle";
      row.resultState = "";
      row.resultText = "待验证";
      row.detail = "已取消验证，可重新测试连接。";
      row.pending = null;
      render();
      emitChange();
      return;
    }
    if (outcome.kind === "connected") {
      row.status = "connected";
      row.resultState = "connected";
      row.resultText = outcome.resultText;
      row.latencyMs = outcome.latencyMs;
      const pending = {
        api_key: config.api_key,
        model: config.model,
      };
      if (kind === "jev") pending.endpoint = config.endpoint;
      row.pending = pending;
      let detail = "验证通过；点击“本次会话使用”后生效。";
      if (outcome.serverMessage) {
        detail += "（" + sanitizeText(outcome.serverMessage, extra) + "）";
      }
      row.detail = detail;
      if (kind === "deepseek") ui.deepseekKey.value = "";
      else ui.jevKey.value = "";
      render();
      emitChange();
      return;
    }
    row.status = outcome.resultStatus || "error";
    row.resultState = row.status;
    row.resultText = outcome.label || PROBE_STATUS.error.label;
    let detail = outcome.detail || PROBE_STATUS.error.message;
    if (outcome.serverMessage) {
      const safe = sanitizeText(outcome.serverMessage, extra);
      if (safe) detail += "（" + safe + "）";
    }
    row.detail = detail;
    row.latencyMs = outcome.latencyMs === undefined ? null : outcome.latencyMs;
    row.pending = null;
    render();
    emitChange();
    if (row.status === "missing_config") focusMissing(kind);
  }

  function cancelProbe(kind) {
    const row = state[kind];
    if (!row.verifying) return;
    row.requestToken += 1;
    row.userCancelled = true;
    if (row.controller) {
      try {
        row.controller.abort();
      } catch (error) {
        /* ignore abort errors */
      }
      row.controller = null;
    }
    if (row.timer) {
      clearTimeout(row.timer);
      row.timer = null;
    }
    row.verifying = false;
    row.status = "idle";
    row.resultState = "";
    row.resultText = "待验证";
    row.detail = "已取消验证，可重新测试连接。";
    row.pending = null;
    render();
    emitChange();
  }

  function submitDeepseekTest() {
    const row = state.deepseek;
    if (!state.secure || row.verifying) return;
    const model = deepseekModelValue();
    const apiKey = ui.deepseekKey.value.trim();
    row.pending = null;
    if (!model) {
      applyLocalMissing("deepseek", "还没选择模型 / 请选择或填写模型名。");
      return;
    }
    if (!apiKey) {
      applyLocalMissing("deepseek", "请提供此模型的凭据。");
      return;
    }
    startProbe("deepseek", { api_key: apiKey, model: model }, model);
  }

  function submitJevTest() {
    const row = state.jev;
    if (!state.secure || !row.enabled || row.verifying) return;
    const apiKey = jevKeyValue();
    const model = ui.jevModel.value || JEV_MODEL;
    const endpoint = jevEndpointValue();
    row.pending = null;
    if (!model) {
      applyLocalMissing("jev", "还没选择模型 / 请提供 Jev 模型。");
      return;
    }
    if (!apiKey) {
      applyLocalMissing("jev", "请提供 Jev 的凭据。");
      return;
    }
    if (!endpoint) {
      applyLocalMissing("jev", "请提供 Jev endpoint。");
      return;
    }
    startProbe(
      "jev",
      { api_key: apiKey, model: model, endpoint: endpoint },
      model
    );
  }

  /* ------------------------------------------------------------------ */
  /* Enabling, replacing, disconnecting and clearing                     */
  /* ------------------------------------------------------------------ */

  function wipeRowMemory(row, kind) {
    if (row.controller) {
      try {
        row.controller.abort();
      } catch (error) {
        /* ignore abort errors */
      }
      row.controller = null;
    }
    if (row.timer) {
      clearTimeout(row.timer);
      row.timer = null;
    }
    row.requestToken += 1;
    row.verifying = false;
    row.session = null;
    row.pending = null;
    row.timedOut = false;
    row.userCancelled = false;
    row.latencyMs = null;
    if (kind === "deepseek") {
      if (ui.deepseekKey) ui.deepseekKey.value = "";
    } else if (ui.jevKey) {
      ui.jevKey.value = "";
    }
  }

  function onDeepseekEdited() {
    const row = state.deepseek;
    if (row.verifying) return;
    const changed = Boolean(row.pending) || row.status !== "idle" || Boolean(row.resultText);
    row.pending = null;
    if (changed) {
      row.status = "idle";
      row.resultState = "";
      row.resultText = "待验证";
      row.detail = "配置已修改，请重新测试连接。";
      row.latencyMs = null;
      render();
      emitChange();
    }
  }

  function onJevEdited() {
    const row = state.jev;
    if (row.verifying) return;
    const changed = Boolean(row.pending) || row.status !== "idle" || Boolean(row.resultText);
    row.pending = null;
    if (changed) {
      row.status = "idle";
      row.resultState = "";
      row.resultText = "待验证";
      row.detail = "配置已修改，请重新测试连接。";
      row.latencyMs = null;
      render();
      emitChange();
    }
  }

  function useDeepseek() {
    const row = state.deepseek;
    if (!state.secure || row.verifying) return;
    if (!row.pending || row.status !== "connected") return;
    row.session = { api_key: row.pending.api_key, model: row.pending.model };
    row.pending = null;
    row.status = "configured";
    row.resultState = "";
    row.resultText = "";
    row.detail = "";
    row.latencyMs = null;
    if (ui.deepseekKey) ui.deepseekKey.value = "";
    announce("已启用测试用户模型（本次会话）");
    render();
    emitChange();
    const preferred = ui.deepseekReplace && !ui.deepseekReplace.disabled ? ui.deepseekReplace : null;
    focusPanelTarget(preferred);
  }

  function useJev() {
    const row = state.jev;
    if (!state.secure || !row.enabled || row.verifying) return;
    if (!row.pending || row.status !== "connected") return;
    row.session = {
      api_key: row.pending.api_key,
      model: row.pending.model,
      endpoint: row.pending.endpoint || JEV_ENDPOINT,
    };
    row.pending = null;
    row.status = "configured";
    row.resultState = "";
    row.resultText = "";
    row.detail = "";
    row.latencyMs = null;
    if (ui.jevKey) ui.jevKey.value = "";
    announce("已启用 Jev Ultrafast（本次会话）");
    render();
    emitChange();
    const preferred = ui.jevReplace && !ui.jevReplace.disabled ? ui.jevReplace : null;
    focusPanelTarget(preferred);
  }

  function replaceDeepseek() {
    if (!state.secure) return;
    const row = state.deepseek;
    wipeRowMemory(row, "deepseek");
    row.status = "idle";
    row.resultState = "";
    row.resultText = "待验证";
    row.detail = "请重新输入凭据并测试连接。";
    announce("");
    render();
    emitChange();
    if (ui.deepseekModel.value === DEEPSEEK_CUSTOM_VALUE) ui.deepseekCustom.focus();
    else ui.deepseekKey.focus();
  }

  function disconnectDeepseek() {
    if (!state.secure) return;
    const row = state.deepseek;
    wipeRowMemory(row, "deepseek");
    row.status = "disconnected";
    row.resultState = "";
    row.resultText = "已断开";
    row.detail = "保留模型选择，重新连接需重新验证。";
    announce("已断开");
    render();
    emitChange();
  }

  function clearDeepseek() {
    if (!state.secure) return;
    const row = state.deepseek;
    wipeRowMemory(row, "deepseek");
    row.status = "cleared";
    row.resultState = "";
    row.resultText = "已清除";
    row.detail = "";
    announce("已清除");
    render();
    emitChange();
  }

  function replaceJev() {
    if (!state.secure) return;
    const row = state.jev;
    wipeRowMemory(row, "jev");
    row.status = "idle";
    row.resultState = "";
    row.resultText = "待验证";
    row.detail = "请重新输入凭据并测试连接。";
    announce("");
    render();
    emitChange();
    if (ui.jevKey) ui.jevKey.focus();
  }

  function disconnectJev() {
    if (!state.secure) return;
    const row = state.jev;
    wipeRowMemory(row, "jev");
    row.status = "disconnected";
    row.resultState = "";
    row.resultText = "已断开";
    row.detail = "保留 Jev 选择，重新连接需重新验证。";
    announce("已断开");
    render();
    emitChange();
  }

  function clearJev() {
    if (!state.secure) return;
    const row = state.jev;
    wipeRowMemory(row, "jev");
    row.status = "cleared";
    row.resultState = "";
    row.resultText = "已清除";
    row.detail = "需重新验证后才能启用 Jev。";
    announce("已清除");
    render();
    emitChange();
  }

  function clearAll(options) {
    // 全局清除（docs/product/v2/model-settings.md §3.7）：同时使 DeepSeek 与
    // Jev 的会话凭据失效、中止进行中的验证与待发启用、清空输入框并恢复默认
    // 模式（取消 Jev 勾选）。不删除任何已生成报告；契约 v3 §3 未另行定义
    // “全局”，此处以产品文档语义为准。
    const opts = options || {};
    wipeRowMemory(state.deepseek, "deepseek");
    wipeRowMemory(state.jev, "jev");
    state.jev.enabled = false;
    state.jev.status = "idle";
    state.jev.resultState = "";
    state.jev.resultText = "";
    state.jev.detail = "";
    state.jev.model = JEV_MODEL;
    state.jev.endpoint = JEV_ENDPOINT;
    state.deepseek.status = "cleared";
    state.deepseek.resultState = "";
    state.deepseek.resultText = "已清除";
    state.deepseek.detail = "";
    state.deepseek.model = DEEPSEEK_DEFAULT_MODEL;
    state.deepseek.customModel = "";
    if (ui.deepseekKey) ui.deepseekKey.value = "";
    if (ui.deepseekCustom) ui.deepseekCustom.value = "";
    if (ui.deepseekModel) ui.deepseekModel.value = DEEPSEEK_DEFAULT_MODEL;
    if (ui.jevKey) ui.jevKey.value = "";
    if (ui.jevModel) ui.jevModel.value = JEV_MODEL;
    if (ui.jevEndpoint) ui.jevEndpoint.value = JEV_ENDPOINT;
    if (ui.jevEnabled) ui.jevEnabled.checked = false;
    if (opts.announce === false) {
      render();
    } else {
      announce("已清除");
      render();
      emitChange(true);
    }
  }

  function handleUnload() {
    clearAll({ announce: false });
  }

  /* ------------------------------------------------------------------ */
  /* Open / close and keyboard accessibility                             */
  /* ------------------------------------------------------------------ */

  function focusDeepseekForNeed() {
    if (!state.secure) {
      if (titleEl) titleEl.focus();
      return;
    }
    if (state.deepseek.session) {
      if (titleEl) titleEl.focus();
      return;
    }
    const model = deepseekModelValue();
    if (!model) {
      if (state.deepseek.model === DEEPSEEK_CUSTOM_VALUE) ui.deepseekCustom.focus();
      else ui.deepseekModel.focus();
    } else {
      ui.deepseekKey.focus();
    }
  }

  function open(options) {
    ensureInitialized();
    if (!initialized) return;
    const raw = options;
    const opts = raw && typeof raw === "object" ? raw : null;
    const wasOpen = state.open;
    if (!wasOpen) {
      const active = document.activeElement;
      lastTrigger = active && active !== document.body && active !== document.documentElement ? active : null;
    }
    if (opts && ("reason" in opts || "context" in opts)) {
      state.reason = typeof opts.reason === "string" ? opts.reason : null;
      state.context = normalizeContext(opts.context);
    } else if (opts && Object.keys(opts).length > 0) {
      state.reason = null;
      state.context = opts;
    } else if (typeof raw === "string") {
      state.reason = null;
      state.context = normalizeContext(raw);
    } else {
      state.reason = null;
      state.context = null;
    }
    state.open = true;
    attachDocumentKeydown();
    render();
    fetchHealth();
    if (state.reason === "need-model") {
      focusDeepseekForNeed();
    } else if (titleEl) {
      titleEl.focus();
    }
  }

  function close(options) {
    if (!initialized || !state.open) return;
    const opts = options || {};
    state.open = false;
    detachDocumentKeydown();
    render();
    const trigger = lastTrigger;
    lastTrigger = null;
    if (!opts.silent && trigger && typeof trigger.focus === "function" && document.contains(trigger)) {
      try {
        trigger.focus();
      } catch (error) {
        /* ignore focus failures */
      }
    }
  }

  function focusableElements() {
    if (!panelEl) return [];
    const nodes = Array.from(
      panelEl.querySelectorAll(
        'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
      )
    );
    return nodes.filter((el) => {
      if (el.disabled) return false;
      if (el.hidden) return false;
      if (el.closest("[hidden]")) return false;
      const style = window.getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden") return false;
      return true;
    });
  }

  function focusPanelTarget(preferred) {
    if (preferred && typeof preferred.focus === "function") {
      try {
        preferred.focus();
      } catch (error) {
        /* ignore focus failures */
      }
      if (focusIsInsidePanel()) return;
    }
    if (titleEl) {
      try {
        titleEl.focus();
      } catch (error) {
        /* ignore focus failures */
      }
    }
  }

  function attachDocumentKeydown() {
    if (documentKeydownBound) return;
    document.addEventListener("keydown", handleKeydown, true);
    documentKeydownBound = true;
  }

  function detachDocumentKeydown() {
    if (!documentKeydownBound) return;
    document.removeEventListener("keydown", handleKeydown, true);
    documentKeydownBound = false;
  }

  function handleKeydown(event) {
    if (!state.open || event.isComposing) return;
    if (event.key === "Escape") {
      event.preventDefault();
      close();
      return;
    }
    if (event.key !== "Tab") return;
    const focusables = focusableElements();
    if (focusables.length === 0) {
      event.preventDefault();
      if (titleEl) titleEl.focus();
      return;
    }
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    const active = document.activeElement;
    if (!panelEl.contains(active)) {
      event.preventDefault();
      first.focus();
      return;
    }
    if (event.shiftKey && (active === first || active === titleEl)) {
      event.preventDefault();
      last.focus();
      return;
    }
    if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function bindEvents() {
    ui.close.addEventListener("click", function () {
      close();
    });
    ui.executorRetry.addEventListener("click", function () {
      state.healthState = "loading";
      state.health = null;
      render();
      fetchHealth();
    });
    ui.primary.addEventListener("click", function () {
      if (ui.primary.disabled) return;
      close();
    });
    ui.globalClear.addEventListener("click", function () {
      clearAll({ announce: true });
    });

    ui.deepseekModel.addEventListener("change", function () {
      state.deepseek.model = ui.deepseekModel.value;
      const customWrap = document.getElementById("tj-model-settings-deepseek-custom-wrap");
      if (customWrap) customWrap.hidden = state.deepseek.model !== DEEPSEEK_CUSTOM_VALUE;
      onDeepseekEdited();
      render();
      if (state.deepseek.model === DEEPSEEK_CUSTOM_VALUE) ui.deepseekCustom.focus();
    });
    ui.deepseekCustom.addEventListener("input", function () {
      state.deepseek.customModel = ui.deepseekCustom.value;
      onDeepseekEdited();
    });
    ui.deepseekKey.addEventListener("input", function () {
      onDeepseekEdited();
    });
    ui.deepseekTest.addEventListener("click", submitDeepseekTest);
    ui.deepseekCancel.addEventListener("click", function () {
      cancelProbe("deepseek");
    });
    ui.deepseekUse.addEventListener("click", useDeepseek);
    ui.deepseekReplace.addEventListener("click", replaceDeepseek);
    ui.deepseekDisconnect.addEventListener("click", disconnectDeepseek);
    ui.deepseekClear.addEventListener("click", clearDeepseek);

    ui.jevEnabled.addEventListener("change", function () {
      const checked = Boolean(ui.jevEnabled.checked);
      state.jev.enabled = checked;
      wipeRowMemory(state.jev, "jev");
      state.jev.status = "idle";
      state.jev.resultState = "";
      state.jev.resultText = "";
      state.jev.detail = "";
      announce("");
      render();
      emitChange(true);
      if (checked && state.secure) ui.jevKey.focus();
    });
    ui.jevKey.addEventListener("input", function () {
      onJevEdited();
    });
    ui.jevModel.addEventListener("change", function () {
      state.jev.model = ui.jevModel.value;
      onJevEdited();
    });
    ui.jevTest.addEventListener("click", submitJevTest);
    ui.jevCancel.addEventListener("click", function () {
      cancelProbe("jev");
    });
    ui.jevUse.addEventListener("click", useJev);
    ui.jevReplace.addEventListener("click", replaceJev);
    ui.jevDisconnect.addEventListener("click", disconnectJev);
    ui.jevClear.addEventListener("click", clearJev);

    rootEl.addEventListener("click", function (event) {
      if (event.target === rootEl) close();
    });

    const openButton = document.getElementById("tj-model-settings-open");
    if (openButton) {
      openButton.addEventListener("click", function () {
        Promise.resolve().then(function () {
          if (!state.open) open();
        });
      });
    }
  }

  function init() {
    if (initialized) return;
    if (!document.body) return;
    initialized = true;
    state.secure = isSecureLocation();
    buildPanel();
    bindEvents();
    render();
    emitChange(true);
    fetchHealth();
    window.addEventListener("beforeunload", handleUnload);
    window.addEventListener("pagehide", handleUnload);
  }

  function ensureInitialized() {
    if (!initialized) init();
  }

  /* ------------------------------------------------------------------ */
  /* Public API                                                          */
  /* ------------------------------------------------------------------ */

  function getModelConfig() {
    if (!initialized) return null;
    if (!isReady()) return null;
    const deepseek = state.deepseek.session;
    const jev = state.jev.enabled ? state.jev.session : null;
    if (!deepseek) return null;
    return {
      deepseek: {
        api_key: deepseek.api_key,
        model: deepseek.model,
      },
      jev: jev
        ? {
            api_key: jev.api_key,
            model: jev.model,
            endpoint: jev.endpoint,
          }
        : null,
    };
  }

  function clear() {
    ensureInitialized();
    if (!initialized) return;
    clearAll({ announce: true });
  }

  function onChange(callback) {
    if (typeof callback !== "function") return function () {};
    subscribers.push(callback);
    return function unsubscribe() {
      const index = subscribers.indexOf(callback);
      if (index >= 0) subscribers.splice(index, 1);
    };
  }

  const api = {
    open: open,
    close: close,
    isReady: function () {
      return initialized ? isReady() : false;
    },
    getModelConfig: getModelConfig,
    clear: clear,
    onChange: onChange,
  };
  window.TapJuryModelSettings = api;

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
