/* TapJury 官网 v2（原生 JS，无外部依赖）。
   - 首屏 3.1s 设计演示（装饰层 pointer-events:none / aria-hidden，不进入无障碍树）
   - 固定样例回放（只读取 source === "replay" 的 samples/replay-demo 快照）
   - 滚动叙事三段（IntersectionObserver，约 1/3 视口触发一次，离屏即停）
   - 模型设置钩子（window.TapJuryModelSettings，缺失时降级）
   所有 API 文本以 textContent 写入 DOM；密钥只随请求体发送，不写入 DOM / 日志 / 存储。 */
(function () {
  "use strict";

  const $ = (selector, root) => (root || document).querySelector(selector);
  const $$ = (selector, root) => Array.from((root || document).querySelectorAll(selector));

  const API = {
    health: "/api/health",
    analyze: "/api/analyze",
    runs: "/api/runs",
  };

  const SAMPLE_SOURCE = "samples/replay-demo";
  const SAMPLE_RUN_FALLBACK = "r-20261222T123852Z-b13f";
  const SVG_NS = "http://www.w3.org/2000/svg";
  const DEMO_MS = 3100;
  const DEMO_SWITCH_MS = 2820;
  const SCROLL_DURATIONS = { evidence: 1340, fix: 680, agent: 900 };
  const SAMPLE_RIPPLE_LIFETIME_MS = 700;

  const SHOWCASE = [
    {
      caseId: "N-01",
      slot: 1,
      name: "Mia",
      role: "新手",
      action: "创建中文笔记",
      alt: "样例回放：01 Mia 新手创建中文笔记《出门清单》",
    },
    {
      caseId: "N-02",
      slot: 2,
      name: "Kai",
      role: "高频用户",
      action: "连改两处，切走再回来",
      alt: "样例回放：02 Kai 高频用户连改两处，切走再回来",
    },
    {
      caseId: "N-03",
      slot: 3,
      name: "Lin",
      role: "回访者",
      action: "保存后关闭并重开",
      alt: "样例回放：03 Lin 回访者保存后关闭并重开《读书会》",
    },
  ];

  const MODEL_STATUS_LABELS = {
    unconfigured: "待配置",
    attention: "需处理",
    ready: "本次已就绪",
  };

  const PLAN_COUNT_COPY = {
    1: "计划让 1 名 AI 用户试用",
    2: "计划让 2 名 AI 用户试用",
    3: "计划让 3 名 AI 用户试用",
    4: "计划让 4 名 AI 用户试用",
    5: "计划让 5 名 AI 用户试用",
  };

  const state = {
    connected: false,
    health: null,
    healthChecked: false,
    healthPromise: null,
    busy: false,
    runBusy: false,
    analysis: null,
    baselinePlan: null,
    selectedCaseIds: new Set(),
    customCases: [],
    lastModelConfig: null,
    modelGate: null,
    mode: "demo",
    collapsed: false,
    sample: null,
    sampleRunId: null,
    sampleTime: 0,
    sampleShowingStill: true,
    sampleLoading: false,
    sampleError: false,
    sampleAutoplayPending: false,
    samplePlaying: false,
    samplePlayStart: 0,
    samplePlayTime: 0,
    sampleSpeed: 1,
    sampleDrag: false,
    sampleFrameSizes: {},
    sampleTagSizes: {},
    sampleImages: {},
    sampleResizeRaf: 0,
    demo: { raf: 0, running: false, start: 0, elapsed: 0, hiddenPaused: false, geo: null, skipped: false },
    demoEls: null,
    scrollControllers: [],
    rmQuery: null,
  };

  /* ------------------------------------------------------------------ */
  /* Generic helpers                                                     */
  /* ------------------------------------------------------------------ */

  function h(tag, props, ...children) {
    const node = document.createElement(tag);
    const attrs = props || {};
    Object.keys(attrs).forEach((key) => {
      const value = attrs[key];
      if (value === undefined || value === null) return;
      if (key === "class") {
        node.className = value;
      } else if (key === "text") {
        node.textContent = String(value);
      } else if (key === "dataset") {
        Object.assign(node.dataset, value);
      } else if (key.startsWith("on") && typeof value === "function") {
        node.addEventListener(key.slice(2).toLowerCase(), value);
      } else if (["checked", "disabled", "hidden", "required", "selected"].includes(key)) {
        node[key] = Boolean(value);
      } else if (key === "value") {
        node.value = value;
      } else {
        node.setAttribute(key, String(value));
      }
    });
    children.flat().forEach((child) => {
      if (child === undefined || child === null) return;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    });
    return node;
  }

  function clear(node) {
    while (node && node.firstChild) node.removeChild(node.firstChild);
  }

  function clamp(value, min, max) {
    return Math.max(min, Math.min(max, value));
  }

  function clamp01(value) {
    return clamp(value, 0, 1);
  }

  function lerp(a, b, p) {
    return a + (b - a) * p;
  }

  function easeInOut(p) {
    return p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
  }

  function easeOutCubic(p) {
    return 1 - Math.pow(1 - p, 3);
  }

  function prefersReducedMotion() {
    if (state.rmQuery) return state.rmQuery.matches;
    if (window.matchMedia) return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    return false;
  }

  function displayError(box, options) {
    if (!box) return;
    clear(box);
    const opts = options || {};
    box.hidden = false;
    box.dataset.code = opts.code || "";
    box.append(h("strong", { text: opts.title || "请求失败" }));
    if (opts.detail) box.append(h("p", { text: opts.detail }));
    if (opts.hint) box.append(h("p", { class: "field-help", text: opts.hint }));
    if (opts.retry) {
      const button = h(
        "button",
        { type: "button", class: "secondary-button", id: opts.retryId || "retry-action-button" },
        opts.retryLabel || "重试"
      );
      button.addEventListener("click", opts.retry);
      box.append(h("p", {}, button));
    }
  }

  function clearError(box) {
    if (!box) return;
    clear(box);
    box.hidden = true;
    delete box.dataset.code;
  }

  function parseList(text) {
    return String(text || "")
      .split(/[\n,，;；]+/)
      .map((item) => item.trim())
      .filter(Boolean);
  }

  function userColorToken(userId, fallbackIndex) {
    const match = /(\d+)/.exec(String(userId || ""));
    let number = match ? parseInt(match[1], 10) : Number(fallbackIndex || 1);
    if (!Number.isFinite(number) || number < 1) number = 1;
    return "c" + (((number - 1) % 5) + 1);
  }

  function userChip(userId, name, index) {
    const label = [userId, name].filter(Boolean).join(" ");
    return h(
      "span",
      { class: "user-chip", dataset: { userColor: userColorToken(userId, index) } },
      label || "用户"
    );
  }

  async function fetchJSON(url, options) {
    const response = await fetch(url, Object.assign({ cache: "no-store" }, options || {}));
    let data = null;
    const text = await response.text();
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (err) {
        data = null;
      }
    }
    return { response, data };
  }

  function apiErrorDetail(data, response) {
    if (data && typeof data.error === "string" && data.error.trim()) return data.error.trim();
    if (data && typeof data.message === "string" && data.message.trim()) return data.message.trim();
    return "请求失败（HTTP " + (response ? response.status : 0) + "）";
  }

  /* ------------------------------------------------------------------ */
  /* Brand pointers                                                      */
  /* ------------------------------------------------------------------ */

  function pointerSvg() {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("width", "20");
    svg.setAttribute("height", "24");
    svg.setAttribute("viewBox", "-2 -2 20 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(SVG_NS, "path");
    path.setAttribute("d", "M0 0 L0 16 L4.8 12.2 L7.4 18.5 L10.4 17.2 L7.8 11 L13.4 11 Z");
    path.setAttribute("stroke", "#FFFFFF");
    path.setAttribute("stroke-width", "2");
    path.setAttribute("stroke-linejoin", "round");
    path.style.fill = "var(--p-color)";
    svg.append(path);
    return svg;
  }

  function fillPointer(el, userIndex, name) {
    if (!el) return;
    if (!el.childElementCount) {
      el.append(pointerSvg());
      const tag = document.createElement("span");
      tag.className = "ptr-tag";
      tag.textContent = name || "";
      el.append(tag);
    }
    el.style.setProperty("--p-color", "var(--user-c" + userIndex + ")");
  }

  function makePointer(userIndex, name) {
    const el = document.createElement("div");
    el.className = "demo-pointer";
    el.dataset.user = String(userIndex);
    fillPointer(el, userIndex, name);
    return el;
  }

  function positionDemoPointer(el, point, stageWidth, opacity) {
    if (!el) return;
    el.style.transform = "translate(" + point.x.toFixed(2) + "px, " + point.y.toFixed(2) + "px)";
    el.classList.toggle("flip", point.x > stageWidth - 96);
    el.style.opacity = opacity === undefined ? "1" : String(opacity);
  }

  function createIBeamSvg() {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("width", "11");
    svg.setAttribute("height", "20");
    svg.setAttribute("viewBox", "0 0 11 20");
    svg.setAttribute("aria-hidden", "true");
    const d = document.createElementNS(SVG_NS, "path");
    d.setAttribute("d", "M3 1 H8 M3 19 H8 M5.5 1 V19");
    d.setAttribute("fill", "none");
    d.setAttribute("stroke-width", "1.6");
    d.setAttribute("stroke-linecap", "square");
    d.style.stroke = "var(--user-c1)";
    svg.append(d);
    return svg;
  }

  /* ------------------------------------------------------------------ */
  /* Health / execution location                                         */
  /* ------------------------------------------------------------------ */

  async function loadHealth() {
    try {
      const { response, data } = await fetchJSON(API.health);
      if (!response.ok || !data || data.ok !== true) {
        throw new Error(apiErrorDetail(data, response));
      }
      state.connected = true;
      state.health = data;
      const panel = $("#connection-panel");
      if (panel) panel.hidden = true;
    } catch (err) {
      state.connected = false;
      state.health = null;
    }
    state.healthChecked = true;
    return state.connected;
  }

  function ensureHealth() {
    if (state.healthChecked) return Promise.resolve(state.connected);
    if (!state.healthPromise) {
      state.healthPromise = loadHealth().finally(() => {
        state.healthPromise = null;
      });
    }
    return state.healthPromise;
  }

  /* ------------------------------------------------------------------ */
  /* Model settings hooks (optional /site/model-settings.js)             */
  /* ------------------------------------------------------------------ */

  function modelSettingsApi() {
    const api = window.TapJuryModelSettings;
    return api && (typeof api === "object" || typeof api === "function") ? api : null;
  }

  function setModelStatus(key) {
    const span = $("#tj-model-settings-status");
    if (!span) return;
    const resolved = MODEL_STATUS_LABELS[key] ? key : "unconfigured";
    span.textContent = MODEL_STATUS_LABELS[resolved];
    span.dataset.state = resolved;
    const button = $("#tj-model-settings-open");
    if (button) button.dataset.modelState = resolved;
  }

  function modelSettingsReady() {
    if (!(window.TapJuryModelSettings && typeof window.TapJuryModelSettings.isReady === "function")) {
      return false;
    }
    try {
      return Boolean(window.TapJuryModelSettings.isReady());
    } catch (err) {
      return false;
    }
  }

  function applyModelStatusValue(raw) {
    if (raw && typeof raw === "object") {
      if (raw.status !== undefined) return applyModelStatusValue(raw.status);
      if (raw.state !== undefined) return applyModelStatusValue(raw.state);
      if (typeof raw.ready === "boolean") {
        setModelStatus(raw.ready ? "ready" : "unconfigured");
        return raw.ready ? "ready" : "unconfigured";
      }
      return refreshModelStatusFromApi();
    }
    const value = String(raw === undefined || raw === null ? "" : raw).trim().toLowerCase();
    if (!value) return refreshModelStatusFromApi();
    if (value.includes("已就绪") || ["ready", "ready_now", "session_ready", "ok"].includes(value)) {
      setModelStatus("ready");
      return "ready";
    }
    if (
      value.includes("需处理") ||
      ["attention", "needs_attention", "needs-attention", "needs_action", "error", "invalid", "failed"].includes(value)
    ) {
      setModelStatus("attention");
      return "attention";
    }
    if (
      value.includes("待配置") ||
      ["unconfigured", "missing", "none", "idle", "pending", "needs-config", "needs_config"].includes(value)
    ) {
      setModelStatus("unconfigured");
      return "unconfigured";
    }
    return refreshModelStatusFromApi();
  }

  function refreshModelStatusFromApi() {
    const api = modelSettingsApi();
    if (!api) {
      setModelStatus("unconfigured");
      return "unconfigured";
    }
    try {
      if (typeof api.getStatus === "function") {
        const raw = api.getStatus();
        if (raw !== undefined && raw !== null) return applyModelStatusValue(raw);
      } else if (typeof api.status === "string") {
        return applyModelStatusValue(api.status);
      }
    } catch (err) {
      /* fall through to isReady */
    }
    const ready = modelSettingsReady();
    setModelStatus(ready ? "ready" : "unconfigured");
    return ready ? "ready" : "unconfigured";
  }

  function onModelSettingsChange(event) {
    const detail = event ? event.detail : null;
    let ready = null;
    if (typeof detail === "string") {
      const key = applyModelStatusValue(detail);
      ready = key ? key === "ready" : modelSettingsReady();
    } else if (detail && typeof detail === "object") {
      let key = null;
      if (detail.status !== undefined) key = applyModelStatusValue(detail.status);
      else if (detail.state !== undefined) key = applyModelStatusValue(detail.state);
      else if (typeof detail.ready === "boolean") {
        setModelStatus(detail.ready ? "ready" : "unconfigured");
        key = detail.ready ? "ready" : "unconfigured";
      } else {
        key = refreshModelStatusFromApi();
      }
      if (typeof detail.ready === "boolean") ready = detail.ready;
      else if (key) ready = key === "ready";
      else ready = modelSettingsReady();
    } else {
      const key = refreshModelStatusFromApi();
      ready = key ? key === "ready" : modelSettingsReady();
    }
    updateModelGateNotice(ready);
  }

  function showModelSettingsFallback() {
    const note = $("#model-settings-note");
    if (!note) return;
    note.hidden = false;
    note.textContent =
      "模型设置模块暂未加载（/site/model-settings.js 由本地服务提供）。已填写的网址与范围会保留；配置完成前不会发送分析请求或创建运行。";
  }

  function hideModelSettingsFallback() {
    const note = $("#model-settings-note");
    if (note) note.hidden = true;
  }

  function modelGatePromptText(userCount) {
    return (
      "尚未开始：请先在“模型设置”中完成并验证测试用户模型；已保留网址、目标和 " +
      userCount +
      " 人设置。"
    );
  }

  function modelReadyPromptText(userCount) {
    return "模型已就绪。网址和 " + userCount + " 人设置已保留，可开始规划。";
  }

  function showModelGatePrompt(userCount) {
    const text = modelGatePromptText(userCount);
    state.modelGate = { userCount: userCount, gateText: text, readyText: "", phase: "blocked" };
    const status = $("#analyze-status");
    if (status) status.textContent = text;
    return text;
  }

  function clearStaleModelGateError() {
    const box = $("#analyze-error");
    if (!box || box.hidden) return;
    const code = box.dataset.code || "";
    if (code === "need_model" || code === "missing_model_config") clearError(box);
  }

  function updateModelGateNotice(ready) {
    const status = $("#analyze-status");
    const gate = state.modelGate;
    if (!status) return;
    const current = status.textContent || "";
    if (ready) {
      const staleGate =
        (gate && gate.phase === "blocked" && current === gate.gateText) ||
        (!gate && current.indexOf("尚未开始：请先在“模型设置”") === 0);
      if (!staleGate) {
        if (gate && gate.phase === "blocked") gate.phase = "cleared";
        return;
      }
      const userCount = selectedUserCount();
      const readyText = modelReadyPromptText(userCount);
      if (gate) {
        gate.phase = "ready-notice";
        gate.readyText = readyText;
      } else {
        state.modelGate = {
          userCount: userCount,
          gateText: modelGatePromptText(userCount),
          readyText: readyText,
          phase: "ready-notice",
        };
      }
      status.textContent = readyText;
      clearStaleModelGateError();
    } else if (gate && gate.phase === "ready-notice" && current === gate.readyText) {
      gate.phase = "blocked";
      status.textContent = gate.gateText;
    }
  }

  function openModelSettings(reason, context) {
    const api = modelSettingsApi();
    if (api && typeof api.open === "function") {
      try {
        if (reason) api.open({ reason: reason, context: context || "" });
        else api.open({ reason: "manual" });
        return true;
      } catch (err) {
        /* fall through to graceful note */
      }
    }
    showModelSettingsFallback();
    return false;
  }

  function readModelConfig() {
    if (!(window.TapJuryModelSettings && typeof window.TapJuryModelSettings.isReady === "function")) {
      return null;
    }
    if (typeof window.TapJuryModelSettings.getModelConfig !== "function") return null;
    try {
      const config = window.TapJuryModelSettings.getModelConfig();
      return config && typeof config === "object" ? config : null;
    } catch (err) {
      return null;
    }
  }

  function describeModelConfig(config) {
    if (!config || typeof config !== "object") return "未配置";
    const deepseek = config.deepseek;
    let hasDeepseek = false;
    if (deepseek && typeof deepseek === "object") {
      hasDeepseek = Object.keys(deepseek).some(
        (key) => deepseek[key] !== undefined && deepseek[key] !== null && deepseek[key] !== ""
      );
    } else if (typeof deepseek === "string") {
      hasDeepseek = Boolean(deepseek.trim());
    }
    const jev = config.jev;
    let hasJev = false;
    if (jev && typeof jev === "object") {
      hasJev = Object.keys(jev).some(
        (key) => jev[key] !== undefined && jev[key] !== null && jev[key] !== false && jev[key] !== ""
      );
    } else if (typeof jev === "string") {
      hasJev = Boolean(jev.trim());
    }
    if (hasDeepseek && hasJev) return "DeepSeek + Jev";
    if (hasDeepseek) return "DeepSeek";
    if (hasJev) return "Jev";
    return "未配置";
  }

  /* ------------------------------------------------------------------ */
  /* Start flow: URL -> execution location -> model -> analyze -> plan   */
  /* ------------------------------------------------------------------ */

  function validateUrlInput(rawUrl) {
    const value = String(rawUrl || "").trim();
    if (!value) return { error: "请输入获准的测试网址。" };
    let parsed;
    try {
      parsed = new URL(value);
    } catch (err) {
      return { error: "网址格式无效，请输入 http(s) 网址。" };
    }
    if (!["http:", "https:"].includes(parsed.protocol)) {
      return { error: "仅支持 http(s) 地址。" };
    }
    if (parsed.username || parsed.password) {
      return {
        error: "网址包含凭据，请移除账号密码后重试，并在本机私密窗口完成登录。",
      };
    }
    return { value: value };
  }

  function selectedUserCount() {
    const select = $("#user-count");
    let count = select ? parseInt(select.value, 10) : 3;
    if (!Number.isFinite(count) || count < 1 || count > 5) count = 3;
    return count;
  }

  function updatePlanCountCopy() {
    const line = $("#plan-count-line");
    if (!line) return;
    const count = selectedUserCount();
    line.textContent = PLAN_COUNT_COPY[count] || "计划让 " + count + " 名 AI 用户试用";
    const gate = state.modelGate;
    if (gate) {
      const status = $("#analyze-status");
      const current = status ? status.textContent || "" : "";
      const showingGate = current === gate.gateText || current === gate.readyText;
      gate.userCount = count;
      gate.gateText = modelGatePromptText(count);
      gate.readyText = modelReadyPromptText(count);
      if (status && showingGate) {
        status.textContent = gate.phase === "ready-notice" ? gate.readyText : gate.gateText;
      }
    }
  }

  function currentAnalyzePayload(modelConfig) {
    const urlValue = $("#url-input") ? $("#url-input").value : "";
    const checked = validateUrlInput(urlValue);
    if (checked.error) {
      displayError($("#analyze-error"), {
        title: "请检查测试网址",
        detail: checked.error,
        hint: "示例地址只作提示，不会自动提交；请填写获准的本地或测试地址。",
      });
      const input = $("#url-input");
      if (input) input.focus();
      return null;
    }
    const include = parseList($("#include-input") ? $("#include-input").value : "").concat(
      parseList($("#feature-input") ? $("#feature-input").value : "")
    );
    return {
      url: checked.value,
      user_count: selectedUserCount(),
      include: include,
      exclude: parseList($("#exclude-input") ? $("#exclude-input").value : ""),
      app: null,
      model_config: modelConfig,
    };
  }

  function setAnalyzeBusy(busy) {
    state.busy = busy;
    const start = $("#start-button");
    if (start) start.disabled = busy;
    const status = $("#analyze-status");
    if (status && busy) status.textContent = "正在检查目标并整理计划…";
  }

  function showAnalyzeError(response, data) {
    const code = response ? response.status : 0;
    const errorCode = data && typeof data.code === "string" ? data.code : "";
    const detail = response
      ? apiErrorDetail(data, response)
      : (data && data.error) || "网络请求失败，请确认本机执行器已连接";
    const box = $("#analyze-error");
    const status = $("#analyze-status");
    if (status) status.textContent = "未开始测试，已保留已填写的网址和范围，可修改后重试。";
    if (errorCode === "missing_model_config") {
      displayError(box, {
        code: "missing_model_config",
        title: "需要配置模型",
        detail: detail,
        hint: "请先在“模型设置”中完成并验证测试用户模型；已填写的网址与范围已保留。",
        retry: () => startTest(),
        retryId: "retry-analyze-button",
      });
    } else if (code === 503) {
      displayError(box, {
        code: "503",
        title: "模型不可用",
        detail: detail,
        hint: "请检查本机模型配置后重试；已填写的网址与范围不会丢失。",
        retry: () => startTest(),
        retryId: "retry-analyze-button",
      });
    } else if (code === 403) {
      displayError(box, {
        code: "403",
        title: "目标未获授权",
        detail: detail,
        hint: "默认只允许本机回环地址。远端测试域名需在本机明确授权（--allow-remote）后再试；已保留填写内容。",
        retry: () => startTest(),
        retryId: "retry-analyze-button",
      });
    } else if (code === 400 || code === 422) {
      displayError(box, {
        code: String(code),
        title: code === 422 ? "规划失败" : "检查目标失败",
        detail: detail,
        hint: "请修改网址或范围后重试；已保留填写内容。",
        retry: () => startTest(),
        retryId: "retry-analyze-button",
      });
    } else if (code === 501) {
      displayError(box, {
        code: "501",
        title: "自动规划暂不可用",
        detail: detail,
        hint: "请查看本地文档中的启动与模型配置说明后重试。",
      });
    } else {
      displayError(box, {
        code: String(code || ""),
        title: "无法分析目标",
        detail: detail,
        hint: "请确认本机执行器已连接并检查网址后重试。",
        retry: () => startTest(),
        retryId: "retry-analyze-button",
      });
    }
  }

  async function startTest(event) {
    if (event) event.preventDefault();
    if (state.busy) return;
    clearError($("#analyze-error"));

    // 1. URL format / credential check (keeps input on failure).
    const urlValue = $("#url-input") ? $("#url-input").value : "";
    const checked = validateUrlInput(urlValue);
    if (checked.error) {
      currentAnalyzePayload(null);
      return;
    }

    // 2. Execution location check.
    const status = $("#analyze-status");
    if (status) status.textContent = "正在确认本机执行位置…";
    const connected = await ensureHealth();
    if (!connected) {
      const panel = $("#connection-panel");
      if (panel) panel.hidden = false;
      displayError($("#analyze-error"), {
        code: "connection",
        title: "本机执行器未连接",
        detail: "未能读取 /api/health。远端页面不能直接访问访客本机；已保留网址、人数与范围。",
        hint: "请在本机启动 TapJury 后点击“重新检查连接”。",
      });
      if (status) status.textContent = "尚未开始：本机执行器未连接。";
      return;
    }

    // 3. Model readiness gate.
    const userCount = selectedUserCount();
    const api = modelSettingsApi();
    const ready = modelSettingsReady();
    if (!ready) {
      const context = "返回网页测试 · 已保留网址、目标和 " + userCount + " 人设置";
      if (window.TapJuryModelSettings && typeof window.TapJuryModelSettings.open === "function") {
        try {
          window.TapJuryModelSettings.open({ reason: "need-model", context: context });
        } catch (err) {
          showModelSettingsFallback();
        }
      } else {
        showModelSettingsFallback();
      }
      if (!api) {
        /* fallback note already shown */
      }
      const statusSpan = $("#tj-model-settings-status");
      if (!statusSpan || statusSpan.dataset.state !== "attention") refreshModelStatusFromApi();
      showModelGatePrompt(userCount);
      return;
    }

    const modelConfig = readModelConfig();
    if (!modelConfig) {
      displayError($("#analyze-error"), {
        code: "missing_model_config",
        title: "无法读取模型配置",
        detail: "模型设置尚未返回可用的本次会话配置。",
        hint: "请重新打开“模型设置”，验证并启用测试用户模型；已保留网址、人数与范围。",
      });
      if (status) status.textContent = "尚未开始：模型配置未就绪。";
      return;
    }
    hideModelSettingsFallback();
    if (state.modelGate) state.modelGate = null;
    state.lastModelConfig = modelConfig;
    setModelStatus("ready");

    const payload = currentAnalyzePayload(modelConfig);
    if (!payload) {
      if (status) status.textContent = "";
      return;
    }

    setAnalyzeBusy(true);
    try {
      const { response, data } = await fetchJSON(API.analyze, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        showAnalyzeError(response, data);
        return;
      }
      if (!data || typeof data !== "object" || !data.plan || typeof data.plan !== "object") {
        showAnalyzeError({ status: 422 }, { error: "分析结果缺少可执行计划，请重试或修改网址。" });
        return;
      }
      const statusEl = $("#analyze-status");
      if (statusEl) statusEl.textContent = "已生成计划，请核对必测项、人数与预计用量后确认开始测试。";
      state.analysis = data;
      state.baselinePlan = JSON.parse(JSON.stringify(data.plan));
      state.customCases = [];
      state.selectedCaseIds = new Set(
        (state.baselinePlan.cases || [])
          .filter((item) => item && item.scope === "must")
          .map((item) => String(item.case_id))
      );
      clearError($("#plan-error"));
      renderPlanPreview();
      const preview = $("#plan-preview");
      if (preview) {
        preview.hidden = false;
        preview.scrollIntoView({ block: "start" });
        const heading = $("#plan-title");
        if (heading) heading.focus({ preventScroll: true });
      }
    } catch (err) {
      showAnalyzeError(null, { error: "网络请求失败，请确认本机执行器已连接。" });
    } finally {
      setAnalyzeBusy(false);
    }
  }

  /* ------------------------------------------------------------------ */
  /* Plan preview                                                        */
  /* ------------------------------------------------------------------ */

  function planUsers() {
    const plan = state.baselinePlan || {};
    return Array.isArray(plan.users) ? plan.users : [];
  }

  function userLabel(userId) {
    const users = planUsers();
    const found = users.find((item) => item && String(item.user_id) === String(userId));
    if (!found) return String(userId || "未指定用户");
    return [found.user_id, found.name].filter(Boolean).join(" ");
  }

  function selectedMustCases() {
    const plan = state.baselinePlan || {};
    const baseCases = Array.isArray(plan.cases) ? plan.cases : [];
    const caseIds = new Set(baseCases.map((item) => String(item.case_id)));
    const must = baseCases.filter(
      (item) => item && item.scope === "must" && state.selectedCaseIds.has(String(item.case_id))
    );
    const promoted = baseCases.filter(
      (item) => item && item.scope !== "must" && state.selectedCaseIds.has(String(item.case_id))
    );
    const custom = state.customCases.filter(
      (item) => item && state.selectedCaseIds.has(String(item.case_id)) && !caseIds.has(String(item.case_id))
    );
    return { must, promoted, custom };
  }

  function usageTextForPlan(total) {
    const data = state.analysis || {};
    const preview = data.preview && typeof data.preview === "object" ? data.preview : {};
    const plan = state.baselinePlan || {};
    const raw =
      preview.usage ||
      preview.estimated_usage ||
      data.usage ||
      data.estimated_usage ||
      plan.usage ||
      plan.estimated_usage ||
      null;
    const userCount = planUsers().length || selectedUserCount();
    if (raw && typeof raw === "object") {
      const parts = [];
      if (raw.summary) parts.push(String(raw.summary));
      if (raw.estimated_steps !== undefined) parts.push("预计步数 " + raw.estimated_steps);
      if (raw.estimated_calls !== undefined) parts.push("预计调用 " + raw.estimated_calls);
      if (raw.estimated_cost !== undefined) parts.push("预计费用 " + raw.estimated_cost);
      if (raw.budget !== undefined) parts.push("预算上限 " + raw.budget);
      if (!parts.length) parts.push("服务返回用量字段：" + Object.keys(raw).join("、"));
      return parts.join(" · ");
    }
    if (typeof raw === "string" && raw.trim()) return raw.trim();
    return (
      "按 " +
      total +
      " 项必测 × " +
      userCount +
      " 名 AI 用户估算：每人使用独立隔离浏览器会话，实际步数与调用随界面变化；金额暂无法估算（服务未提供价格与步数上限）。" +
      "规划分析本身可能产生模型用量。"
    );
  }

  function updatePlanCounts() {
    if (!state.baselinePlan) return;
    const selected = selectedMustCases();
    const total = selected.must.length + selected.promoted.length + selected.custom.length;
    const baseCases = (state.baselinePlan && state.baselinePlan.cases) || [];
    const exploreCount = baseCases.filter((item) => item && item.scope !== "must").length;
    const plan = state.baselinePlan || {};
    const target = plan.target || {};
    const userCount = planUsers().length || selectedUserCount();
    const summary = $("#plan-summary");
    if (summary) {
      summary.textContent =
        "目标 " +
        (target.name || "本地产品") +
        " · 计划让 " +
        userCount +
        " 名 AI 用户试用 · 已选必测 " +
        total +
        " 项 · 探索 " +
        exploreCount +
        " 项 · 默认仅使用测试数据。";
    }
    const usage = $("#plan-usage-text");
    if (usage) usage.textContent = usageTextForPlan(total);
    const confirm = $("#confirm-run-button");
    if (confirm) confirm.disabled = state.runBusy || total === 0;
    const status = $("#plan-status");
    if (status && total === 0) status.textContent = "至少保留或添加一个必测任务后才能开始测试。";
    else if (status && status.textContent.startsWith("至少保留")) status.textContent = "";
  }

  function caseDetails(caseItem) {
    const acceptance = caseItem.acceptance || {};
    return h(
      "details",
      {},
      h("summary", { text: "查看目标与判据" }),
      h(
        "dl",
        { class: "plan-case-criteria" },
        h("div", {}, h("dt", { text: "目标" }), h("dd", { text: caseItem.goal || "" })),
        h("div", {}, h("dt", { text: "起点" }), h("dd", { text: caseItem.preconditions || "" })),
        h("div", {}, h("dt", { text: "通过" }), h("dd", { text: acceptance.pass_when || "" })),
        h("div", {}, h("dt", { text: "失败" }), h("dd", { text: acceptance.fail_when || "" })),
        h("div", {}, h("dt", { text: "阻塞" }), h("dd", { text: acceptance.blocked_when || "" }))
      )
    );
  }

  function renderCaseCard(caseItem, options) {
    const opts = options || {};
    const caseId = String(caseItem.case_id);
    const checked = state.selectedCaseIds.has(caseId);
    const checkboxId = "case-include-" + caseId.replace(/[^A-Za-z0-9_-]/g, "_");
    const checkbox = h("input", {
      type: "checkbox",
      id: checkboxId,
      class: "case-include",
      checked: checked,
      dataset: { caseId: caseId },
    });
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) state.selectedCaseIds.add(caseId);
      else state.selectedCaseIds.delete(caseId);
      updatePlanCounts();
      const card = checkbox.closest(".plan-case");
      if (card) card.classList.toggle("excluded", !checkbox.checked);
    });
    const head = h(
      "div",
      { class: "plan-case-head" },
      checkbox,
      h(
        "label",
        { for: checkboxId },
        h("span", { class: "mono", text: caseId }),
        h("span", { text: caseItem.title || "" })
      ),
      h("span", { class: "badge", text: opts.scopeLabel || caseItem.priority || "P1" }),
      opts.explore ? h("span", { class: "badge", text: "探索" }) : null,
      opts.remove
        ? h(
            "button",
            {
              type: "button",
              class: "text-button",
              onclick: () => {
                state.customCases = state.customCases.filter((item) => String(item.case_id) !== caseId);
                state.selectedCaseIds.delete(caseId);
                renderPlanPreview();
              },
            },
            "移除"
          )
        : null
    );
    const meta = h(
      "p",
      { class: "plan-case-meta" },
      userLabel(caseItem.user_id) + " · " + (caseItem.feature || "") + " · 优先级 " + (caseItem.priority || "P1")
    );
    const card = h(
      "article",
      {
        class: "plan-case" + (checked ? "" : " excluded"),
        dataset: { caseId: caseId },
      },
      head,
      meta,
      h("p", { class: "plan-case-goal", text: caseItem.goal || "" }),
      caseDetails(caseItem)
    );
    if (opts.explore && !checked) {
      const label = head.querySelector("label");
      if (label) label.lastChild.textContent = (caseItem.title || "") + "（勾选补选为必测）";
    }
    return card;
  }

  function renderPlanPreview() {
    if (!state.baselinePlan) return;
    const plan = state.baselinePlan;
    const target = plan.target || {};
    const targetLabel = $("#plan-target");
    if (targetLabel) {
      targetLabel.textContent = [target.name, target.version, target.entry].filter(Boolean).join(" · ");
    }
    const modeEl = $("#plan-mode");
    if (modeEl) {
      modeEl.textContent =
        "执行位置：本地隔离 Chrome · 拟使用模型：" + describeModelConfig(state.lastModelConfig);
    }
    const usersEl = $("#plan-users");
    if (usersEl) {
      clear(usersEl);
      planUsers().forEach((user, index) => {
        usersEl.append(
          h(
            "li",
            {},
            userChip(user.user_id, user.name, index + 1),
            h("span", { class: "muted", text: user.persona || "" }),
            h("span", { class: "muted", text: "目标：按角色完成本次计划中的任务" })
          )
        );
      });
    }
    const casesEl = $("#plan-cases");
    if (casesEl) {
      clear(casesEl);
      const baseCases = Array.isArray(plan.cases) ? plan.cases : [];
      baseCases
        .filter((item) => item && item.scope === "must")
        .forEach((item) => casesEl.append(renderCaseCard(item)));
      state.customCases
        .filter((item) => state.selectedCaseIds.has(String(item.case_id)))
        .forEach((item) =>
          casesEl.append(renderCaseCard(item, { scopeLabel: "新增 · " + (item.priority || "P1"), remove: true }))
        );
      if (!casesEl.childNodes.length) {
        casesEl.append(h("p", { class: "muted", text: "已排除全部必测任务；请重新勾选或添加任务。" }));
      }
    }
    const exploreEl = $("#plan-explore");
    if (exploreEl) {
      clear(exploreEl);
      const exploreCases = (Array.isArray(plan.cases) ? plan.cases : []).filter(
        (item) => item && item.scope !== "must"
      );
      exploreCases.forEach((item) => {
        const caseId = String(item.case_id);
        const checkboxId = "explore-include-" + caseId.replace(/[^A-Za-z0-9_-]/g, "_");
        const checkbox = h("input", {
          type: "checkbox",
          id: checkboxId,
          class: "case-promote",
          checked: state.selectedCaseIds.has(caseId),
          dataset: { caseId: caseId },
        });
        checkbox.addEventListener("change", () => {
          if (checkbox.checked) state.selectedCaseIds.add(caseId);
          else state.selectedCaseIds.delete(caseId);
          updatePlanCounts();
        });
        const li = h(
          "li",
          { dataset: { caseId: caseId } },
          checkbox,
          h("label", { for: checkboxId }, h("span", { class: "mono", text: caseId }), " ", item.title || ""),
          h("span", { class: "badge", text: "探索 · 默认不计入必测" }),
          h("span", { class: "muted", text: item.goal || "" })
        );
        exploreEl.append(li);
      });
      if (!exploreCases.length) exploreEl.append(h("li", { class: "muted", text: "没有探索项。" }));
    }
    const userSelect = $("#new-case-user");
    if (userSelect) {
      clear(userSelect);
      planUsers().forEach((user) => {
        userSelect.append(h("option", { value: user.user_id, text: userLabel(user.user_id) }));
      });
    }
    updatePlanCounts();
  }

  function buildPlanForRun() {
    const base = JSON.parse(JSON.stringify(state.baselinePlan || {}));
    const baseCases = Array.isArray(base.cases) ? base.cases : [];
    const selected = selectedMustCases();
    const output = [];
    baseCases.forEach((item) => {
      if (!item) return;
      const caseId = String(item.case_id);
      if (item.scope === "must") {
        if (state.selectedCaseIds.has(caseId)) output.push(item);
      } else if (state.selectedCaseIds.has(caseId)) {
        const promoted = JSON.parse(JSON.stringify(item));
        promoted.scope = "must";
        if (!["P0", "P1", "P2"].includes(promoted.priority)) promoted.priority = "P1";
        output.push(promoted);
      } else {
        output.push(item);
      }
    });
    selected.custom.forEach((item) => output.push(JSON.parse(JSON.stringify(item))));
    base.cases = output;
    return base;
  }

  function addCustomCase(event) {
    if (event) event.preventDefault();
    const errorBox = $("#add-case-error");
    clearError(errorBox);
    const title = ($("#new-case-title") ? $("#new-case-title").value : "").trim();
    const goal = ($("#new-case-goal") ? $("#new-case-goal").value : "").trim();
    const userId = $("#new-case-user") ? $("#new-case-user").value : "";
    const passWhen = ($("#new-case-pass") ? $("#new-case-pass").value : "").trim();
    const failWhen = ($("#new-case-fail") ? $("#new-case-fail").value : "").trim();
    const blockedWhen = ($("#new-case-blocked") ? $("#new-case-blocked").value : "").trim();
    const priority = $("#new-case-priority") ? $("#new-case-priority").value : "P1";
    const missing = [];
    if (!title) missing.push("任务标题");
    if (!goal) missing.push("自然目标");
    if (!userId) missing.push("执行用户");
    if (!passWhen) missing.push("成功条件");
    if (!failWhen) missing.push("失败反例");
    if (!blockedWhen) missing.push("阻塞条件");
    if (missing.length) {
      displayError(errorBox, {
        title: "请补全任务信息",
        detail: "缺少：" + missing.join("、") + "。",
        hint: "缺少可观察标准的任务不能作为必测任务。",
      });
      return;
    }
    const existingIds = new Set(
      ((state.baselinePlan && state.baselinePlan.cases) || [])
        .map((item) => String(item && item.case_id))
        .concat(state.customCases.map((item) => String(item.case_id)))
    );
    let n = 1;
    let caseId = "A-" + String(n).padStart(2, "0");
    while (existingIds.has(caseId)) {
      n += 1;
      caseId = "A-" + String(n).padStart(2, "0");
    }
    const newCase = {
      case_id: caseId,
      title: title,
      feature: title,
      priority: ["P0", "P1", "P2"].includes(priority) ? priority : "P1",
      scope: "must",
      user_id: userId,
      goal: goal,
      preconditions: "使用独立合成测试资料",
      acceptance: { pass_when: passWhen, fail_when: failWhen, blocked_when: blockedWhen },
      evidence_required: [{ id: "custom_result", when: "最终可见结果画面" }],
    };
    state.customCases.push(newCase);
    state.selectedCaseIds.add(caseId);
    const form = $("#add-case-form");
    if (form) form.reset();
    const userSelect = $("#new-case-user");
    if (userSelect && userId) userSelect.value = userId;
    renderPlanPreview();
    const status = $("#plan-status");
    if (status) status.textContent = "已添加必测任务 " + caseId + "：" + title;
  }

  function resetPlanToBaseline() {
    if (!state.analysis || !state.analysis.plan) return;
    state.baselinePlan = JSON.parse(JSON.stringify(state.analysis.plan));
    state.customCases = [];
    state.selectedCaseIds = new Set(
      (state.baselinePlan.cases || [])
        .filter((item) => item && item.scope === "must")
        .map((item) => String(item.case_id))
    );
    clearError($("#add-case-error"));
    clearError($("#plan-error"));
    renderPlanPreview();
    const status = $("#plan-status");
    if (status) status.textContent = "已恢复自动分析结果。";
  }

  async function confirmRun() {
    if (state.runBusy) return;
    const selected = selectedMustCases();
    const total = selected.must.length + selected.promoted.length + selected.custom.length;
    if (total === 0) {
      displayError($("#plan-error"), {
        title: "没有必测任务",
        detail: "至少保留或添加一个可观察的必测任务，才能开始测试。",
        hint: "可重新勾选任务或添加一个带明确成功条件的任务。",
      });
      return;
    }
    clearError($("#plan-error"));

    const ready = modelSettingsReady();
    if (!ready) {
      openModelSettings("need-model", "返回计划确认 · 已保留 " + planUsers().length + " 人设置和必测任务");
      displayError($("#plan-error"), {
        code: "need_model",
        title: "模型设置已失效",
        detail: "本次会话的测试用户模型未就绪，尚未创建运行。",
        hint: "请重新在“模型设置”中验证并启用模型；测试计划已保留。",
      });
      refreshModelStatusFromApi();
      return;
    }
    const modelConfig = readModelConfig() || state.lastModelConfig;
    if (!modelConfig) {
      displayError($("#plan-error"), {
        code: "missing_model_config",
        title: "无法读取模型配置",
        detail: "模型设置尚未返回可用的本次会话配置。",
        hint: "请重新打开“模型设置”完成验证；当前计划已保留。",
      });
      return;
    }
    state.lastModelConfig = modelConfig;
    setModelStatus("ready");

    state.runBusy = true;
    updatePlanCounts();
    const status = $("#plan-status");
    if (status) status.textContent = "正在启动本轮测试…";
    const plan = buildPlanForRun();
    try {
      const { response, data } = await fetchJSON(API.runs, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ plan: plan, model_config: modelConfig }),
      });
      if (!response.ok) {
        displayError($("#plan-error"), {
          title: "无法启动本轮测试",
          detail: apiErrorDetail(data, response),
          hint: "请检查计划范围后重试；已保留当前选择。",
        });
        if (status) status.textContent = "";
        return;
      }
      if (!data || !data.run_id) {
        displayError($("#plan-error"), {
          title: "无法启动本轮测试",
          detail: "服务未返回运行编号，请重试。",
        });
        if (status) status.textContent = "";
        return;
      }
      const target = data.live_url || "/live/" + encodeURIComponent(data.run_id);
      if (status) status.textContent = "已创建运行 " + data.run_id + "，正在进入实况…";
      window.location.assign(target);
    } catch (err) {
      displayError($("#plan-error"), {
        title: "无法启动本轮测试",
        detail: "网络请求失败，请确认本机执行器已连接后重试。",
        hint: "已保留当前范围选择。",
      });
      if (status) status.textContent = "";
    } finally {
      state.runBusy = false;
      updatePlanCounts();
    }
  }

  /* ------------------------------------------------------------------ */
  /* Fixed sample replay (samples/replay-demo only)                      */
  /* ------------------------------------------------------------------ */

  function stripSamplePrefix(path) {
    const raw = String(path || "");
    if (raw.startsWith(SAMPLE_SOURCE + "/")) return raw.slice(SAMPLE_SOURCE.length + 1);
    return raw;
  }

  function sampleAssetUrl(relPath) {
    const runId = state.sampleRunId;
    if (!runId) return null;
    const safe = stripSamplePrefix(relPath);
    const encoded = String(safe)
      .split("/")
      .filter(Boolean)
      .map((part) => encodeURIComponent(part))
      .join("/");
    return "/runs/" + encodeURIComponent(runId) + "/" + encoded;
  }

  function parseJsonLines(text) {
    const events = [];
    String(text || "")
      .split(/\r?\n/)
      .forEach((line) => {
        const trimmed = line.trim();
        if (!trimmed) return;
        try {
          const parsed = JSON.parse(trimmed);
          if (parsed && typeof parsed === "object") events.push(parsed);
        } catch (err) {
          /* tolerate partial tail lines */
        }
      });
    return events;
  }

  function eventTimeRaw(event) {
    if (event && event.ts_ms !== undefined && event.ts_ms !== null) {
      const numeric = Number(event.ts_ms);
      if (Number.isFinite(numeric)) return numeric;
    }
    const parsed = Date.parse(event && event.ts ? event.ts : "");
    return Number.isFinite(parsed) ? parsed : 0;
  }

  function normalizeElementBox(raw) {
    if (!raw || typeof raw !== "object") return null;
    const x = Number(raw.x);
    const y = Number(raw.y);
    const width = Number(raw.width);
    const height = Number(raw.height);
    if (![x, y, width, height].every(Number.isFinite)) return null;
    if (width <= 0 || height <= 0) return null;
    return {
      left: x,
      top: y,
      right: x + width,
      bottom: y + height,
      width: width,
      height: height,
      cx: x + width / 2,
      cy: y + height / 2,
    };
  }

  function normalizeMoves(raw) {
    if (!Array.isArray(raw)) return [];
    const moves = [];
    let lastT = -1;
    for (const item of raw) {
      if (!Array.isArray(item) || item.length < 3) continue;
      const x = Number(item[0]);
      const y = Number(item[1]);
      const t = Number(item[2]);
      if (![x, y, t].every(Number.isFinite)) continue;
      const tInt = Math.max(lastT, Math.round(t));
      lastT = tInt;
      moves.push({ x: x, y: y, t: tInt });
    }
    return moves;
  }

  function sampleMoveAt(moves, elapsedMs) {
    if (!moves || !moves.length) return null;
    if (elapsedMs <= moves[0].t) return { x: moves[0].x, y: moves[0].y };
    for (let i = 1; i < moves.length; i += 1) {
      const a = moves[i - 1];
      const b = moves[i];
      if (elapsedMs <= b.t) {
        const span = b.t - a.t;
        if (span <= 0) return { x: b.x, y: b.y };
        const frac = (elapsedMs - a.t) / span;
        return { x: a.x + (b.x - a.x) * frac, y: a.y + (b.y - a.y) * frac };
      }
    }
    const last = moves[moves.length - 1];
    return { x: last.x, y: last.y };
  }

  /* Old events have only second-resolution `ts`; when several events share the
     same timestamp keep their journal order (seq) by spreading them inside that
     second. High-resolution `ts_ms` events keep their real millisecond timing. */
  function assignEventTimeline(events) {
    const times = new Map();
    const items = events
      .map((event, index) => ({
        event: event,
        index: index,
        raw: eventTimeRaw(event),
        seq: Number.isFinite(Number(event.seq)) ? Number(event.seq) : index,
        highRes:
          event.ts_ms !== undefined && event.ts_ms !== null && Number.isFinite(Number(event.ts_ms)),
      }))
      .sort((a, b) => a.raw - b.raw || a.seq - b.seq || a.index - b.index);
    let i = 0;
    while (i < items.length) {
      let j = i + 1;
      while (j < items.length && items[j].raw === items[i].raw) j += 1;
      const group = items.slice(i, j);
      const count = group.length;
      group.forEach((item, index) => {
        let offset = 0;
        if (count > 1) {
          offset = item.highRes ? index * 0.5 : index * (900 / (count + 1));
        }
        times.set(item.event, item.raw + offset);
      });
      i = j;
    }
    return times;
  }

  function resolveStepAction(step, actions, seq) {
    if (!Number.isInteger(step)) return null;
    const matches = actions.filter((action) => Number.isInteger(action.step) && action.step === step);
    if (!matches.length) return null;
    const ordered = matches.slice().sort((a, b) => a.seq - b.seq || a.time - b.time);
    let pick = ordered[0];
    for (const action of ordered) {
      if (action.seq <= seq) pick = action;
      else break;
    }
    return pick;
  }

  /* The runner can emit events in the old order (frames captured while an
     action ran may precede the action event) or the T-058 order (action →
     buffered frames → observation). In both cases an observation/frame whose
     step, capture time or position in the action window belongs to an action
     is owned by that action and must wait for its pointer animation to land. */
  function resolveEventOwner(item, actions) {
    const byStep = resolveStepAction(item.step, actions, item.seq);
    if (byStep) return byStep;
    const times = [item.time];
    if (Number.isFinite(item.captureMs)) times.push(item.captureMs);
    let best = null;
    actions.forEach((action) => {
      if (!(action.seq < item.seq)) return;
      const duration = action.hasMoves ? action.moveDurationMs : 0;
      const from = action.time - duration - 0.5;
      const to = action.time + duration + 0.5;
      if (!times.some((value) => value >= from && value <= to)) return;
      if (
        !best ||
        action.seq > best.seq ||
        (action.seq === best.seq && action.time >= best.time)
      ) {
        best = action;
      }
    });
    return best;
  }

  function resolveFrameOwner(frame, actions) {
    const byStep = resolveStepAction(frame.step, actions, frame.seq);
    if (byStep) return byStep;
    const times = [frame.time, frame.capturedMs];
    let prior = null;
    let later = null;
    actions.forEach((action) => {
      const duration = action.hasMoves ? action.moveDurationMs : 0;
      const from = action.time - duration - 0.5;
      const to = action.time + duration + 0.5;
      if (!times.some((value) => Number.isFinite(value) && value >= from && value <= to)) return;
      if (action.seq < frame.seq) {
        if (!prior || action.seq > prior.seq) prior = action;
      } else if (!later || action.seq < later.seq) {
        later = action;
      }
    });
    return prior || later || null;
  }

  function observationIsSuperseded(entry, obs) {
    const actions = entry.actions || [];
    const owner = obs.ownerAction || null;
    let startIndex = 0;
    if (owner) {
      const idx = actions.indexOf(owner);
      startIndex = idx >= 0 ? idx + 1 : 0;
    }
    for (let i = startIndex; i < actions.length; i += 1) {
      const action = actions[i];
      if (action === owner) continue;
      // Actions are ordered by replay time. A newer action that starts before
      // this observation could be displayed drops it as stale pending state:
      // never paint an old result on top of the new action's frame.
      if (action.relT >= obs.displayAt - 0.0001) break;
      const newer =
        Number.isInteger(action.step) && Number.isInteger(obs.step)
          ? action.step > obs.step
          : action.seq > (owner ? owner.seq : obs.seq);
      if (newer) return true;
    }
    return false;
  }

  function buildSampleModel(runId, events) {
    const runStarted = events.find((event) => event && event.type === "run_started");
    const target =
      runStarted && runStarted.data && runStarted.data.target && typeof runStarted.data.target === "object"
        ? runStarted.data.target
        : {};
    const productName = typeof target.name === "string" && target.name.trim() ? target.name.trim() : "本地笔记";
    const showcaseIds = new Set(SHOWCASE.map((item) => item.caseId));
    const relevant = events.filter(
      (event) =>
        event &&
        (event.type === "action" || event.type === "observation") &&
        showcaseIds.has(event.case_id)
    );
    const times = assignEventTimeline(relevant);
    const cases = [];
    let hasAnyMoves = false;
    SHOWCASE.forEach((spec, index) => {
      const caseEvents = events
        .filter((event) => event && event.case_id === spec.caseId)
        .map((event, order) => ({
          event: event,
          order: order,
          seq: Number.isFinite(Number(event.seq)) ? Number(event.seq) : order,
          time: times.has(event) ? times.get(event) : eventTimeRaw(event),
        }))
        .sort((a, b) => a.seq - b.seq || a.order - b.order);
      const actions = [];
      const rawObservations = [];
      const rawFrames = [];
      caseEvents.forEach((item) => {
        const event = item.event;
        if (!event || !event.data || typeof event.data !== "object") return;
        const data = event.data;
        if (event.type === "frame") {
          const capturedRaw = Number(data.ts_ms);
          rawFrames.push({
            seq: item.seq,
            time: item.time,
            captureMs: Number.isFinite(capturedRaw) ? capturedRaw : null,
            path: typeof data.path === "string" ? data.path : "",
            step:
              data.step !== undefined && data.step !== null && Number.isFinite(Number(data.step))
                ? Number(data.step)
                : null,
          });
          return;
        }
        if (event.type === "action") {
          const moves = normalizeMoves(data.moves);
          const hit =
            data.hit &&
            typeof data.hit === "object" &&
            Number.isFinite(Number(data.hit.x)) &&
            Number.isFinite(Number(data.hit.y))
              ? { x: Number(data.hit.x), y: Number(data.hit.y), kind: "hit" }
              : null;
          const focus =
            data.focus &&
            typeof data.focus === "object" &&
            Number.isFinite(Number(data.focus.x)) &&
            Number.isFinite(Number(data.focus.y))
              ? { x: Number(data.focus.x), y: Number(data.focus.y), kind: "focus" }
              : null;
          let landing = hit || focus;
          if (!landing && moves.length) {
            const last = moves[moves.length - 1];
            landing = { x: last.x, y: last.y, kind: "move" };
          }
          const hasMoves = moves.length >= 2;
          if (hasMoves) hasAnyMoves = true;
          actions.push({
            step: data.step,
            seq: item.seq,
            time: item.time,
            type: data.type ? String(data.type) : "",
            description: data.description ? String(data.description) : "",
            hit: hit,
            focus: focus,
            landing: landing,
            elementBox: normalizeElementBox(data.element_box),
            moves: moves,
            hasMoves: hasMoves,
            moveDurationMs: moves.length ? moves[moves.length - 1].t : 0,
            relT: 0,
            arriveRelT: 0,
          });
          return;
        }
        if (event.type !== "observation") return;
        if (data.app_state !== "open") return;
        if (typeof data.screenshot !== "string" || !data.screenshot) return;
        const viewport =
          data.viewport &&
          typeof data.viewport === "object" &&
          Number(data.viewport.width) > 0 &&
          Number(data.viewport.height) > 0
            ? { width: Number(data.viewport.width), height: Number(data.viewport.height) }
            : { width: 1280, height: 800 };
        const captureRaw = Number(data.ts_ms);
        rawObservations.push({
          step: data.step,
          seq: item.seq,
          time: item.time,
          captureMs: Number.isFinite(captureRaw) ? captureRaw : null,
          screenshot: data.screenshot,
          text: String(data.text || ""),
          viewport: viewport,
        });
      });
      actions.sort((a, b) => a.time - b.time || a.seq - b.seq);
      const observations = rawObservations.map((obs) => {
        const ownerAction = resolveEventOwner(obs, actions);
        const stepAction = resolveStepAction(obs.step, actions, obs.seq);
        const action = stepAction || ownerAction;
        const hasMoves = Boolean(action && action.hasMoves);
        return {
          step: obs.step,
          seq: obs.seq,
          time: obs.time,
          captureMs: obs.captureMs,
          screenshot: obs.screenshot,
          text: obs.text,
          viewport: obs.viewport,
          actionDescription: action ? action.description : "",
          landing: action ? action.landing : null,
          elementBox: action ? action.elementBox : null,
          moves: action ? action.moves : [],
          hasMoves: hasMoves,
          snapshot: !hasMoves,
          action: action,
          ownerAction: ownerAction,
          relT: 0,
          captureRelT: 0,
          displayAt: 0,
          cancelled: false,
        };
      });
      if (!observations.length) return;
      observations.sort((a, b) => a.time - b.time || a.seq - b.seq);
      cases.push({
        caseId: spec.caseId,
        slot: spec.slot,
        name: spec.name,
        role: spec.role,
        userId: "U" + (index + 1),
        observations: observations,
        actions: actions,
        rawFrames: rawFrames,
        frames: [],
      });
    });
    if (cases.length !== SHOWCASE.length) return null;
    const obsTimes = [];
    cases.forEach((entry) => entry.observations.forEach((obs) => obsTimes.push(obs.time)));
    const baseT = Math.min.apply(null, obsTimes);
    let durationMs = Math.max.apply(null, obsTimes) - baseT;
    cases.forEach((entry) => {
      entry.actions.forEach((action) => {
        action.relT = Math.max(0, action.time - baseT);
        action.arriveRelT = action.relT + (action.hasMoves ? action.moveDurationMs : 0);
        durationMs = Math.max(durationMs, action.relT + (action.moveDurationMs || 0));
      });
      entry.actions.sort((a, b) => a.relT - b.relT || a.seq - b.seq);
      entry.observations.forEach((obs) => {
        obs.relT = Math.max(0, obs.time - baseT);
        obs.captureRelT = Number.isFinite(obs.captureMs) ? Math.max(0, obs.captureMs - baseT) : obs.relT;
        // A step observation captured while its action was still moving (old
        // sample order or T-058 action → frames → observation) is owned by that
        // action and only becomes displayable once the pointer reaches hit/focus.
        const owner = obs.ownerAction;
        const gate = owner ? owner.relT + (owner.hasMoves ? owner.moveDurationMs : 0) : 0;
        obs.displayAt = Math.max(obs.relT, gate);
        durationMs = Math.max(durationMs, obs.displayAt);
      });
      entry.observations.sort(
        (a, b) => a.displayAt - b.displayAt || a.seq - b.seq || a.relT - b.relT
      );
      entry.observations.forEach((obs) => {
        obs.cancelled = observationIsSuperseded(entry, obs);
      });
      // Real activity frames are never painted as step pictures by the site
      // sample; keep their ownership/gated display time so a future frame view
      // follows the same hit-before-frame rule instead of showing early.
      entry.frames = (entry.rawFrames || []).map((frame) => {
        const owner = resolveFrameOwner(frame, entry.actions);
        const relT = Math.max(0, frame.time - baseT);
        const captureRelT = Number.isFinite(frame.captureMs)
          ? Math.max(0, frame.captureMs - baseT)
          : relT;
        const gate = owner ? owner.relT + (owner.hasMoves ? owner.moveDurationMs : 0) : 0;
        return {
          seq: frame.seq,
          time: frame.time,
          path: frame.path,
          step: frame.step,
          relT: relT,
          captureRelT: captureRelT,
          ownerAction: owner,
          displayAt: Math.max(relT, captureRelT, gate),
        };
      });
      delete entry.rawFrames;
    });
    return {
      runId: runId,
      productName: productName,
      cases: cases,
      durationMs: Math.max(1, durationMs),
      hasAnyMoves: hasAnyMoves,
    };
  }

  function latestActionAt(entry, timeMs) {
    let latest = null;
    (entry.actions || []).forEach((action) => {
      if (action.relT <= timeMs + 0.0001) {
        if (
          !latest ||
          action.relT > latest.relT + 1e-9 ||
          (Math.abs(action.relT - latest.relT) <= 1e-9 && action.seq > latest.seq)
        ) {
          latest = action;
        }
      }
    });
    return latest;
  }

  function selectObservationAt(entry, timeMs) {
    const observations = entry.observations || [];
    if (!observations.length) return null;
    const now = timeMs + 0.0001;
    const active = latestActionAt(entry, timeMs);
    const moving = Boolean(
      active && active.hasMoves && Math.max(0, timeMs - active.relT) < active.moveDurationMs
    );
    let chosen = null;
    for (let i = 0; i < observations.length; i += 1) {
      const obs = observations[i];
      if (obs.cancelled) continue;
      if (obs.displayAt > now) continue;
      // While an action's pointer is still moving, never show a frame or step
      // text that became pending after that action started (pre-action only).
      if (moving && active && obs.displayAt > active.relT + 0.0001) continue;
      if (
        !chosen ||
        obs.displayAt > chosen.displayAt + 1e-9 ||
        (Math.abs(obs.displayAt - chosen.displayAt) <= 1e-9 && obs.seq >= chosen.seq)
      ) {
        chosen = obs;
      }
    }
    if (chosen) return chosen;
    return observations.find((obs) => !obs.cancelled) || observations[0];
  }

  function actionIsSupersededBeforeArrival(entry, action) {
    const actions = entry.actions || [];
    const idx = actions.indexOf(action);
    if (idx < 0) return false;
    const arriveAt = action.relT + (action.hasMoves ? action.moveDurationMs : 0);
    for (let i = idx + 1; i < actions.length; i += 1) {
      const later = actions[i];
      if (later.relT >= arriveAt - 0.0001) break;
      const newer =
        Number.isInteger(later.step) && Number.isInteger(action.step)
          ? later.step > action.step
          : later.seq > action.seq;
      if (newer) return true;
    }
    return false;
  }

  function feedbackForTime(entry, timeMs) {
    const latest = latestActionAt(entry, timeMs);
    let focus = null;
    if (latest && latest.type === "fill" && latest.focus) {
      const elapsed = Math.max(0, timeMs - latest.relT);
      const arrived = !latest.hasMoves || elapsed >= latest.moveDurationMs;
      if (arrived) {
        const box =
          latest.elementBox ||
          {
            left: latest.focus.x - 32,
            top: latest.focus.y - 14,
            width: 64,
            height: 28,
          };
        focus = { box: box, step: latest.step, action: latest };
      }
    }
    const ripples = [];
    (entry.actions || []).forEach((action) => {
      if (!(action.type === "click" || action.type === "select")) return;
      if (!action.hit) return;
      if (actionIsSupersededBeforeArrival(entry, action)) return;
      const arriveAt = action.relT + (action.hasMoves ? action.moveDurationMs : 0);
      if (timeMs + 0.0001 < arriveAt) return;
      const age = timeMs - arriveAt;
      if (age > SAMPLE_RIPPLE_LIFETIME_MS) return;
      ripples.push({
        key: "step:" + String(action.step) + ":seq:" + String(action.seq),
        step: action.step,
        point: action.hit,
        arriveAt: arriveAt,
      });
    });
    return { focus: focus, ripples: ripples };
  }

  function sampleViewStateAt(entry, timeMs) {
    const obs = selectObservationAt(entry, timeMs);
    const active = latestActionAt(entry, timeMs);
    const moving = Boolean(
      active && active.hasMoves && Math.max(0, timeMs - active.relT) < active.moveDurationMs
    );
    return {
      obs: obs,
      activeAction: active,
      moving: moving,
      pointerState: pointerStateForTime(entry, obs, timeMs),
      feedback: feedbackForTime(entry, timeMs),
    };
  }

  function pointerStateForTime(entry, obs, timeMs) {
    const latest = latestActionAt(entry, timeMs);
    if (latest && latest.hasMoves) {
      const elapsed = Math.max(0, timeMs - latest.relT);
      const point = sampleMoveAt(latest.moves, elapsed);
      if (point) {
        return {
          point: point,
          moving: elapsed < latest.moveDurationMs,
          hasMoves: true,
          snapshot: false,
          kind: latest.landing ? latest.landing.kind : "hit",
        };
      }
    }
    if (latest && latest.landing) {
      return {
        point: { x: latest.landing.x, y: latest.landing.y },
        moving: false,
        hasMoves: false,
        snapshot: true,
        kind: latest.landing.kind,
      };
    }
    if (obs && obs.landing) {
      return {
        point: { x: obs.landing.x, y: obs.landing.y },
        moving: false,
        hasMoves: false,
        snapshot: true,
        kind: obs.landing.kind,
      };
    }
    return null;
  }

  function applyPointerFlip(ptr, win) {
    if (!ptr || !win) return;
    ptr.classList.remove("flip-x", "flip-y");
    const frame = win.querySelector(".sample-frame");
    const tag = ptr.querySelector(".ptr-tag");
    if (!frame) return;
    const frameRect = frame.getBoundingClientRect();
    if (frameRect.width <= 0 || frameRect.height <= 0) return;
    const ptrRect = ptr.getBoundingClientRect();
    if (ptrRect.width <= 0 || ptrRect.height <= 0) return;
    const tagW = tag ? tag.offsetWidth : 36;
    const tagH = tag ? tag.offsetHeight : 20;
    const pad = 4;
    const tipX = ptrRect.left + 2;
    if (ptrRect.left + 16 + tagW > frameRect.right - pad && tipX + 2 - tagW >= frameRect.left + pad) {
      ptr.classList.add("flip-x");
    }
    if (ptrRect.top + 14 + tagH > frameRect.bottom - pad && ptrRect.top - 4 - tagH >= frameRect.top + pad) {
      ptr.classList.add("flip-y");
    }
  }

  let pointerFlipRaf = 0;
  let pointerFlipTimer = 0;
  function refreshSamplePointerFlips() {
    if (!state.sample || state.mode !== "sample") return;
    state.sample.cases.forEach((entry) => {
      const win = document.querySelector('.sample-window[data-case-id="' + entry.caseId + '"]');
      if (!win) return;
      const ptr = win.querySelector('[data-landing="' + entry.caseId + '"]');
      if (!ptr || ptr.hidden) return;
      applyPointerFlip(ptr, win);
    });
  }

  function schedulePointerFlipRefresh() {
    if (!pointerFlipRaf) {
      pointerFlipRaf = requestAnimationFrame(() => {
        pointerFlipRaf = 0;
        refreshSamplePointerFlips();
        // One more frame after async image decode/layout settles.
        pointerFlipRaf = requestAnimationFrame(() => {
          pointerFlipRaf = 0;
          refreshSamplePointerFlips();
        });
      });
    }
    if (!pointerFlipTimer) {
      pointerFlipTimer = window.setTimeout(() => {
        pointerFlipTimer = 0;
        refreshSamplePointerFlips();
      }, 80);
    }
  }

  function positionSamplePointer(ptr, win, viewport, point, pointerState) {
    ptr.hidden = false;
    const xPct = (point.x / viewport.width) * 100;
    const yPct = (point.y / viewport.height) * 100;
    ptr.style.left = xPct.toFixed(3) + "%";
    ptr.style.top = yPct.toFixed(3) + "%";
    ptr.dataset.x = point.x.toFixed(1);
    ptr.dataset.y = point.y.toFixed(1);
    ptr.dataset.kind = pointerState.kind || "hit";
    ptr.dataset.snapshot = pointerState.snapshot ? "1" : "0";
    ptr.dataset.moving = pointerState.moving ? "1" : "0";
    applyPointerFlip(ptr, win);
  }

  /* Dynamic local crop: follow the current step's real target geometry
     (element_box + landing point + pointer tag bounds) with padding. If the
     target/pointer/tag cannot fit inside a local crop, fall back to the whole
     frame (never moving the real landing/pointer coordinates). */
  const SAMPLE_CROP = {
    padding: 40,
    minVisibleWidth: 480,
    maxIterations: 8,
    tagFallbackWidth: 44,
    tagFallbackHeight: 22,
    pointerWidth: 20,
    pointerHeight: 24,
    tagOffsetX: 16,
    tagOffsetY: 14,
    flipPad: 4,
  };

  function sampleFrameSizeKey(frame) {
    return Math.round(frame.clientWidth) + "x" + Math.round(frame.clientHeight);
  }

  function computeSampleCrop(win, obs, pointerState, tagSize, extraBox) {
    const frame = win ? win.querySelector(".sample-frame") : null;
    if (!frame) return null;
    const frameRect = frame.getBoundingClientRect();
    const frameW = frame.clientWidth || frameRect.width;
    const frameH = frame.clientHeight || frameRect.height;
    if (!(frameW > 0 && frameH > 0)) return null;
    const W = obs && obs.viewport ? Number(obs.viewport.width) : 0;
    const H = obs && obs.viewport ? Number(obs.viewport.height) : 0;
    if (!(W > 0 && H > 0)) return null;
    const aspect = frameW / frameH;
    const fullCrop = () => {
      const scale = Math.min(1, (frameH * W) / (frameW * H));
      const canvasW = scale * frameW;
      const canvasH = (canvasW * H) / W;
      return {
        mode: "full",
        viewport: { width: W, height: H },
        frame: { width: frameW, height: frameH },
        region: { x: 0, y: 0, width: W, height: H },
        scale: scale,
        offsetX: (frameW - canvasW) / 2,
        offsetY: (frameH - canvasH) / 2,
      };
    };
    let minL = Infinity;
    let minT = Infinity;
    let maxR = -Infinity;
    let maxB = -Infinity;
    let hasTarget = false;
    const include = (l, t, r, b) => {
      if (![l, t, r, b].every(Number.isFinite)) return;
      hasTarget = true;
      minL = Math.min(minL, Math.min(l, r));
      minT = Math.min(minT, Math.min(t, b));
      maxR = Math.max(maxR, Math.max(l, r));
      maxB = Math.max(maxB, Math.max(t, b));
    };
    if (obs && obs.elementBox) {
      const box = obs.elementBox;
      include(box.left, box.top, box.right, box.bottom);
    }
    if (obs && obs.landing) {
      include(obs.landing.x, obs.landing.y, obs.landing.x, obs.landing.y);
    }
    if (extraBox) {
      include(extraBox.left, extraBox.top, extraBox.right, extraBox.bottom);
    }
    const pointerPoint = pointerState && pointerState.point ? pointerState.point : null;
    if (pointerPoint) {
      include(pointerPoint.x, pointerPoint.y, pointerPoint.x, pointerPoint.y);
    }
    if (!hasTarget) return fullCrop();
    if (maxR < 0 || maxB < 0 || minL > W || minT > H) return fullCrop();
    const base = { l: minL, t: minT, r: maxR, b: maxB };
    const pad = SAMPLE_CROP.padding;
    const tagW =
      tagSize && Number(tagSize.width) > 0 ? Number(tagSize.width) : SAMPLE_CROP.tagFallbackWidth;
    const tagH =
      tagSize && Number(tagSize.height) > 0 ? Number(tagSize.height) : SAMPLE_CROP.tagFallbackHeight;
    let tagRect = null;
    let iconRect = null;
    let region = null;
    let k = 0;
    const sameRect = (a, b) => {
      if (!a || !b) return a === b;
      return (
        Math.abs(a.l - b.l) <= 0.25 &&
        Math.abs(a.t - b.t) <= 0.25 &&
        Math.abs(a.r - b.r) <= 0.25 &&
        Math.abs(a.b - b.b) <= 0.25
      );
    };
    let converged = false;
    for (let iter = 0; iter < SAMPLE_CROP.maxIterations; iter += 1) {
      let l = base.l;
      let t = base.t;
      let r = base.r;
      let b = base.b;
      if (tagRect) {
        l = Math.min(l, tagRect.l);
        t = Math.min(t, tagRect.t);
        r = Math.max(r, tagRect.r);
        b = Math.max(b, tagRect.b);
      }
      if (iconRect) {
        l = Math.min(l, iconRect.l);
        t = Math.min(t, iconRect.t);
        r = Math.max(r, iconRect.r);
        b = Math.max(b, iconRect.b);
      }
      l -= pad;
      t -= pad;
      r += pad;
      b += pad;
      const bw = r - l;
      const bh = b - t;
      if (!(bw > 0 && bh > 0) || bw > W || bh > H) return fullCrop();
      const minWidth = Math.min(W, SAMPLE_CROP.minVisibleWidth);
      const rw = Math.max(bw, bh * aspect, minWidth);
      const rh = rw / aspect;
      if (rw > W + 0.001 || rh > H + 0.001) return fullCrop();
      const cx = (l + r) / 2;
      const cy = (t + b) / 2;
      const rx = clamp(cx - rw / 2, 0, W - rw);
      const ry = clamp(cy - rh / 2, 0, H - rh);
      const nextK = frameW / rw;
      let nextTag = null;
      let nextIcon = null;
      if (pointerPoint) {
        const fx = (pointerPoint.x - rx) * nextK;
        const fy = (pointerPoint.y - ry) * nextK;
        const flipX =
          fx + SAMPLE_CROP.tagOffsetX + tagW > frameW - SAMPLE_CROP.flipPad &&
          fx + 4 - tagW >= SAMPLE_CROP.flipPad;
        const flipY =
          fy + SAMPLE_CROP.tagOffsetY + tagH > frameRect.height - SAMPLE_CROP.flipPad &&
          fy - 4 - tagH >= SAMPLE_CROP.flipPad;
        const tagScreenLeft = flipX ? fx + 4 - tagW : fx + SAMPLE_CROP.tagOffsetX;
        const tagScreenTop = flipY ? fy - 4 - tagH : fy + SAMPLE_CROP.tagOffsetY;
        nextTag = {
          l: pointerPoint.x + (tagScreenLeft - fx) / nextK,
          t: pointerPoint.y + (tagScreenTop - fy) / nextK,
          r: pointerPoint.x + (tagScreenLeft - fx + tagW) / nextK,
          b: pointerPoint.y + (tagScreenTop - fy + tagH) / nextK,
        };
        nextIcon = {
          l: pointerPoint.x,
          t: pointerPoint.y,
          r: pointerPoint.x + SAMPLE_CROP.pointerWidth / nextK,
          b: pointerPoint.y + SAMPLE_CROP.pointerHeight / nextK,
        };
      }
      const stableRegion =
        region &&
        Math.abs(region.x - rx) <= 0.25 &&
        Math.abs(region.y - ry) <= 0.25 &&
        Math.abs(region.width - rw) <= 0.25;
      const stableExtras = sameRect(tagRect, nextTag) && sameRect(iconRect, nextIcon);
      region = { x: rx, y: ry, width: rw, height: rh };
      k = nextK;
      tagRect = nextTag;
      iconRect = nextIcon;
      if (stableRegion && stableExtras) {
        converged = true;
        break;
      }
    }
    if (!region) return fullCrop();
    const eps = 0.75;
    const inside = (rect) =>
      !rect ||
      (rect.l >= region.x - eps &&
        rect.t >= region.y - eps &&
        rect.r <= region.x + region.width + eps &&
        rect.b <= region.y + region.height + eps);
    if (!converged || !inside(base) || !inside(tagRect) || !inside(iconRect)) return fullCrop();
    return {
      mode: "target",
      viewport: { width: W, height: H },
      frame: { width: frameW, height: frameH },
      region: region,
      scale: W / region.width,
      offsetX: -region.x * k,
      offsetY: -region.y * k,
    };
  }

  function applySampleCrop(win, crop) {
    if (!win || !crop) return;
    const canvas = win.querySelector(".frame-canvas");
    if (!canvas) return;
    const widthValue = (crop.scale * 100).toFixed(4) + "%";
    const transformValue =
      "translate(" + crop.offsetX.toFixed(2) + "px, " + crop.offsetY.toFixed(2) + "px)";
    if (canvas.style.width !== widthValue) canvas.style.width = widthValue;
    if (canvas.style.transform !== transformValue) canvas.style.transform = transformValue;
    win.dataset.cropMode = crop.mode;
    win.dataset.cropViewport = crop.viewport.width + "x" + crop.viewport.height;
    win.dataset.cropFrame = crop.frame.width + "x" + crop.frame.height;
    win.dataset.cropRegion = [crop.region.x, crop.region.y, crop.region.width, crop.region.height]
      .map((value) => value.toFixed(2))
      .join(",");
  }

  function sampleTextForObservation(obs) {
    const parts = [obs.hasMoves ? "活动画面" : "步骤快照"];
    if (Number.isInteger(obs.step)) parts.push("第 " + obs.step + " 步");
    if (obs.actionDescription) parts.push(obs.actionDescription);
    return parts.join(" · ");
  }

  function resetSampleRuntime() {
    if (!state.sample) return;
    state.sample.cases.forEach((entry) => {
      entry.runtime = {
        committed: null,
        token: 0,
        pendingObs: null,
        ripplesShown: new Set(),
      };
    });
  }

  function ensureSampleImageLoaded(url, callback) {
    if (!url) {
      callback(false);
      return;
    }
    if (!state.sampleImages) state.sampleImages = {};
    const cache = state.sampleImages;
    let record = cache[url];
    if (!record) {
      record = { status: "loading", waiters: [] };
      cache[url] = record;
      const pre = new Image();
      const finish = (ok) => {
        record.status = ok ? "loaded" : "error";
        const waiters = record.waiters.splice(0);
        waiters.forEach((fn) => {
          try {
            fn(ok);
          } catch (err) {
            /* keep playback running even if a callback fails */
          }
        });
      };
      pre.onload = () => {
        if (typeof pre.decode === "function") {
          pre.decode().then(
            () => finish(true),
            () => finish(true)
          );
        } else {
          finish(true);
        }
      };
      pre.onerror = () => finish(false);
      pre.src = url;
    }
    if (record.status === "loaded") {
      callback(true);
      return;
    }
    if (record.status === "error") {
      callback(false);
      return;
    }
    record.waiters.push(callback);
  }

  function prefetchSampleImages(model) {
    if (!model) return;
    model.cases.forEach((entry) => {
      entry.observations.forEach((obs) => {
        const url = sampleAssetUrl(obs.screenshot);
        if (url) ensureSampleImageLoaded(url, () => {});
      });
    });
  }

  function ensureSampleFeedbackNodes(win) {
    const canvas = win.querySelector(".frame-canvas");
    if (!canvas) return null;
    let focus = canvas.querySelector(".sample-focus");
    if (!focus) {
      focus = document.createElement("div");
      focus.className = "sample-focus";
      focus.setAttribute("aria-hidden", "true");
      focus.hidden = true;
      canvas.append(focus);
    }
    return { canvas: canvas, focus: focus };
  }

  function commitSampleObservation(entry, obs) {
    if (!entry || !obs) return;
    const win = document.querySelector('.sample-window[data-case-id="' + entry.caseId + '"]');
    if (!win) return;
    const runtime = entry.runtime;
    if (runtime) {
      runtime.committed = obs;
      runtime.pendingObs = null;
    }
    const url = sampleAssetUrl(obs.screenshot);
    const img = win.querySelector("[data-sample-img]");
    if (img && url) {
      if (!img.dataset.errorBound) {
        img.addEventListener("error", onSampleImageError);
        img.addEventListener("load", () => {
          refreshSamplePointerFlips();
          schedulePointerFlipRefresh();
        });
        img.dataset.errorBound = "1";
      }
      if (img.getAttribute("src") !== url) {
        img.dataset.samplePath = SAMPLE_SOURCE + "/" + obs.screenshot;
        img.src = url;
        schedulePointerFlipRefresh();
      }
    }
    const fullLink = win.querySelector("[data-full-link]");
    if (fullLink && url) fullLink.href = url;
    const stepEl = win.querySelector('[data-step-text="' + entry.caseId + '"]');
    if (stepEl) stepEl.textContent = sampleTextForObservation(obs);
    const thumb = document.querySelector('[data-thumb-img="' + entry.caseId + '"]');
    if (thumb && url && thumb.getAttribute("src") !== url) {
      thumb.dataset.samplePath = SAMPLE_SOURCE + "/" + obs.screenshot;
      thumb.src = url;
    }
  }

  function applySampleFeedback(entry, win, canvas, viewport, feedback) {
    if (!canvas) return;
    const runtime = entry.runtime;
    if (!runtime) return;
    const focusEl = canvas.querySelector(".sample-focus");
    const fb = feedback || { focus: null, ripples: [] };
    const vp =
      viewport && viewport.width > 0 && viewport.height > 0
        ? viewport
        : { width: 1280, height: 800 };
    if (focusEl) {
      if (fb.focus && fb.focus.box) {
        const box = fb.focus.box;
        focusEl.hidden = false;
        focusEl.dataset.step = Number.isInteger(fb.focus.step) ? String(fb.focus.step) : "";
        focusEl.style.left = ((box.left / vp.width) * 100).toFixed(3) + "%";
        focusEl.style.top = ((box.top / vp.height) * 100).toFixed(3) + "%";
        focusEl.style.width = ((box.width / vp.width) * 100).toFixed(3) + "%";
        focusEl.style.height = ((box.height / vp.height) * 100).toFixed(3) + "%";
      } else {
        focusEl.hidden = true;
        delete focusEl.dataset.step;
        focusEl.style.left = "";
        focusEl.style.top = "";
        focusEl.style.width = "";
        focusEl.style.height = "";
      }
    }
    const activeKeys = new Set(fb.ripples.map((item) => item.key));
    $$(".sample-ripple", canvas).forEach((node) => {
      if (!activeKeys.has(node.dataset.rippleKey)) {
        if (node.parentNode) node.parentNode.removeChild(node);
      }
    });
    const shown = runtime.ripplesShown || (runtime.ripplesShown = new Set());
    Array.from(shown).forEach((key) => {
      if (!activeKeys.has(key)) shown.delete(key);
    });
    fb.ripples.forEach((ripple) => {
      if (shown.has(ripple.key)) return;
      shown.add(ripple.key);
      const ring = document.createElement("span");
      ring.className = "sample-ripple";
      ring.setAttribute("aria-hidden", "true");
      ring.dataset.rippleKey = ripple.key;
      if (Number.isInteger(ripple.step)) ring.dataset.step = String(ripple.step);
      ring.style.left = ((ripple.point.x / vp.width) * 100).toFixed(3) + "%";
      ring.style.top = ((ripple.point.y / vp.height) * 100).toFixed(3) + "%";
      canvas.append(ring);
      window.setTimeout(() => {
        if (ring.parentNode) ring.parentNode.removeChild(ring);
      }, SAMPLE_RIPPLE_LIFETIME_MS + 50);
    });
  }

  function renderWindowObservation(entry, viewState, timeMs) {
    if (!state.sample || !viewState || !viewState.obs) return;
    const targetObs = viewState.obs;
    const win = document.querySelector('.sample-window[data-case-id="' + entry.caseId + '"]');
    if (!win) return;
    const runtime =
      entry.runtime ||
      (entry.runtime = { committed: null, token: 0, pendingObs: null, ripplesShown: new Set() });
    if (Number.isInteger(targetObs.step)) win.dataset.step = String(targetObs.step);
    else delete win.dataset.step;
    win.dataset.snapshot = targetObs.snapshot ? "1" : "0";
    win.dataset.viewport = targetObs.viewport.width + "x" + targetObs.viewport.height;
    const frame = win.querySelector(".sample-frame");
    if (frame) state.sampleFrameSizes[entry.caseId] = sampleFrameSizeKey(frame);
    const ptr = win.querySelector('[data-landing="' + entry.caseId + '"]');
    const pointerState = viewState.pointerState;
    let tagSize = state.sampleTagSizes[entry.caseId] || null;
    if (ptr && pointerState) {
      fillPointer(ptr, entry.slot, entry.name);
      ptr.hidden = false;
      const tag = ptr.querySelector(".ptr-tag");
      if (tag) {
        const width = tag.offsetWidth;
        const height = tag.offsetHeight;
        if (width > 0 && height > 0) {
          tagSize = { width: width, height: height };
          state.sampleTagSizes[entry.caseId] = tagSize;
        }
      }
    }
    // Arrival comes first: pointer at hit/focus and one feedback ring/focus
    // frame appear before the pending new frame/text is committed below.
    if (ptr) {
      if (pointerState) {
        positionSamplePointer(
          ptr,
          win,
          targetObs.viewport,
          pointerState.point,
          pointerState
        );
      } else {
        ptr.hidden = true;
      }
    }
    const feedbackNodes = ensureSampleFeedbackNodes(win);
    if (feedbackNodes) {
      applySampleFeedback(
        entry,
        win,
        feedbackNodes.canvas,
        targetObs.viewport,
        viewState.feedback
      );
    }
    const targetUrl = sampleAssetUrl(targetObs.screenshot);
    const committed = runtime.committed;
    const committedUrl = committed ? sampleAssetUrl(committed.screenshot) : null;
    if (!committed || !targetUrl || targetUrl === committedUrl) {
      runtime.token += 1;
      runtime.pendingObs = null;
      if (committed !== targetObs) commitSampleObservation(entry, targetObs);
    } else if (runtime.pendingObs !== targetObs) {
      const model = state.sample;
      const token = ++runtime.token;
      runtime.pendingObs = targetObs;
      ensureSampleImageLoaded(targetUrl, (ok) => {
        if (state.sample !== model || entry.runtime !== runtime) return;
        if (runtime.token !== token || runtime.pendingObs !== targetObs) return;
        runtime.pendingObs = null;
        if (!ok) {
          onSampleImageError();
          return;
        }
        commitSampleObservation(entry, targetObs);
        if (state.sample && state.mode === "sample") renderSampleAt(state.sampleTime);
      });
    }
    const visualObs = runtime.committed || targetObs;
    const extraBox =
      viewState.activeAction && viewState.activeAction.elementBox
        ? viewState.activeAction.elementBox
        : null;
    const crop = computeSampleCrop(win, visualObs, pointerState, tagSize, extraBox);
    if (crop) applySampleCrop(win, crop);
  }

  function renderSampleAt(timeMs) {
    if (!state.sample || state.mode !== "sample") return;
    state.sampleShowingStill = false;
    const t = clamp(timeMs, 0, state.sample.durationMs);
    state.sampleTime = t;
    const heroDemo = $("#hero-demo");
    if (heroDemo) heroDemo.dataset.sampleTime = String(Math.round(t));
    state.sample.cases.forEach((entry) => {
      renderWindowObservation(entry, sampleViewStateAt(entry, t), t);
    });
    updateScrub(t);
    schedulePointerFlipRefresh();
  }

  function updateScrub(timeMs) {
    const scrub = $("#sample-scrub");
    if (!scrub || !state.sample) return;
    if (!state.sampleDrag) {
      const ratio = state.sample.durationMs > 0 ? timeMs / state.sample.durationMs : 0;
      scrub.value = String(Math.round(clamp(ratio, 0, 1) * 1000));
    }
  }

  function updateSampleToggle() {
    const toggle = $("#sample-toggle");
    if (!toggle) return;
    const visible = state.mode === "sample" && Boolean(state.sample);
    toggle.hidden = !visible;
    if (!visible) return;
    if (state.samplePlaying) toggle.textContent = "暂停";
    else if (state.sample && state.sampleTime >= state.sample.durationMs - 1 && !state.sampleShowingStill) {
      toggle.textContent = "重看";
    } else {
      toggle.textContent = "继续";
    }
  }

  function updateSampleStatusUi() {
    const loading = $("#sample-loading");
    const error = $("#sample-error");
    const quality = $("#sample-quality-badge");
    const title = $("#sample-title");
    if (loading) loading.hidden = !(state.sampleLoading && !state.sample);
    if (error) error.hidden = !state.sampleError;
    if (title) {
      if (state.sample) {
        title.textContent = "样例回放 · " + state.sample.productName + " · 3 个独立浏览器";
      }
      title.hidden = state.mode !== "sample";
    }
    if (quality) {
      const show = state.mode === "sample" && Boolean(state.sample);
      quality.hidden = !show;
      quality.textContent = state.sample && state.sample.hasAnyMoves ? "活动画面" : "步骤快照";
    }
    $$(".frame-placeholder").forEach((ph) => {
      if (state.sampleError) ph.textContent = "样例暂不可用";
      else if (state.sampleLoading && !state.sample) ph.textContent = "正在读取样例";
      else if (state.mode === "demo") ph.textContent = "已预留窗口";
      else ph.textContent = "已预留窗口";
    });
    const scrub = $("#sample-scrub");
    const speed = $("#sample-speed");
    const controlsVisible = state.mode === "sample" && Boolean(state.sample);
    if (scrub) scrub.hidden = !controlsVisible;
    if (speed) {
      speed.hidden = !controlsVisible;
      speed.textContent = state.sampleSpeed + "×";
    }
    updateSampleToggle();
  }

  function onSampleImageError() {
    if (!state.sample && !state.sampleLoading) return;
    state.sampleError = true;
    const error = $("#sample-error");
    if (error) error.hidden = false;
    const replayStatus = $("#replay-status");
    if (replayStatus) replayStatus.textContent = "样例暂不可用 · 重试";
  }

  function applySampleMedia() {
    if (!state.sample) return;
    const liveHref = "/live/" + encodeURIComponent(state.sampleRunId) + "?replay=1";
    const reportHref = "/report/" + encodeURIComponent(state.sampleRunId);
    const fullReplay = $("#sample-full-replay-link");
    if (fullReplay) fullReplay.href = liveHref;
    const liveLink = $("#sample-live-link");
    if (liveLink) liveLink.href = liveHref;
    const reportLink = $("#sample-report-link");
    if (reportLink) reportLink.href = reportHref;
    const retestLink = $("#sample-retest-link");
    if (retestLink) retestLink.href = reportHref + "#issues-section";

    $$("[data-evidence-img]").forEach((img) => {
      const samplePath = img.dataset.evidenceImg;
      if (!samplePath) return;
      const url = sampleAssetUrl(samplePath);
      if (!url) return;
      img.dataset.samplePath = samplePath;
      img.addEventListener("error", onSampleImageError);
      img.src = url;
    });
    $$("[data-evidence-thumb]").forEach((img) => {
      const samplePath = img.dataset.evidenceThumb;
      if (!samplePath) return;
      const url = sampleAssetUrl(samplePath);
      if (!url) return;
      img.dataset.samplePath = samplePath;
      img.addEventListener("error", onSampleImageError);
      img.src = url;
    });
    $$("[data-evidence-original]").forEach((link) => {
      const samplePath = link.dataset.evidenceOriginal;
      if (!samplePath) return;
      const url = sampleAssetUrl(samplePath);
      if (url) link.href = url;
    });
  }

  function setSampleErrorState() {
    state.sampleError = true;
    state.sampleLoading = false;
    updateSampleStatusUi();
    const replayStatus = $("#replay-status");
    if (replayStatus) replayStatus.textContent = "样例暂不可用 · 重试";
  }

  async function loadSample() {
    if (state.sampleLoading) return false;
    state.sampleLoading = true;
    state.sampleError = false;
    updateSampleStatusUi();
    const replayStatus = $("#replay-status");
    if (replayStatus) replayStatus.textContent = "正在读取固定样例…";
    try {
      const { response, data } = await fetchJSON(API.runs);
      if (!response.ok || !data || !Array.isArray(data.runs)) {
        throw new Error("runs unavailable");
      }
      // Forbidden: never pick the visitor's recent run. Only the fixed replay sample.
      const replay = data.runs.find(
        (item) => item && item.source === "replay" && typeof item.run_id === "string" && item.run_id
      );
      if (!replay) throw new Error("no replay sample");
      const runId = replay.run_id;
      const eventsResponse = await fetch(
        "/runs/" + encodeURIComponent(runId) + "/live/events.jsonl",
        { cache: "no-store" }
      );
      if (!eventsResponse.ok) throw new Error("sample events unavailable");
      const eventsText = await eventsResponse.text();
      const events = parseJsonLines(eventsText);
      const model = buildSampleModel(runId, events);
      if (!model) throw new Error("sample frames unavailable");
      state.sample = model;
      state.sampleRunId = runId;
      state.sampleImages = {};
      resetSampleRuntime();
      prefetchSampleImages(model);
      const heroDemo = $("#hero-demo");
      if (heroDemo) heroDemo.dataset.sampleDuration = String(model.durationMs);
      state.sampleLoading = false;
      state.sampleError = false;
      applySampleMedia();
      if (replayStatus) {
        replayStatus.textContent =
          "固定样例 · " + model.productName + " · 已就绪（非实时，只读；文件来自 " + SAMPLE_SOURCE + "）";
      }
      updateSampleStatusUi();
      if (state.mode === "sample") {
        renderSampleAt(0);
        const shouldAuto =
          state.sampleAutoplayPending && !prefersReducedMotion() && !state.collapsed && !state.demo.skipped;
        state.sampleAutoplayPending = false;
        if (shouldAuto) startSamplePlayback(true);
      }
      return true;
    } catch (err) {
      state.sample = null;
      state.sampleRunId = null;
      setSampleErrorState();
      return false;
    }
  }

  function startSamplePlayback(fromStart) {
    if (!state.sample) return;
    stopSampleRaf();
    if (state.mode !== "sample") setModeSample();
    if (fromStart || state.sampleTime >= state.sample.durationMs - 1) {
      state.sampleTime = 0;
    }
    state.sampleShowingStill = false;
    state.samplePlaying = true;
    state.samplePlayTime = state.sampleTime;
    state.samplePlayStart = performance.now();
    renderSampleAt(state.sampleTime);
    updateSampleToggle();
    state.samplePlayerRaf = requestAnimationFrame(sampleTick);
  }

  function sampleTick(now) {
    if (!state.samplePlaying || !state.sample) return;
    if (document.hidden) {
      pauseSamplePlayback();
      return;
    }
    const elapsed = (now - state.samplePlayStart) * state.sampleSpeed;
    const time = state.samplePlayTime + elapsed;
    if (time >= state.sample.durationMs) {
      renderSampleAt(state.sample.durationMs);
      pauseSamplePlayback();
      updateSampleToggle();
      return;
    }
    renderSampleAt(time);
    state.samplePlayerRaf = requestAnimationFrame(sampleTick);
  }

  function stopSampleRaf() {
    if (state.samplePlayerRaf) {
      cancelAnimationFrame(state.samplePlayerRaf);
      state.samplePlayerRaf = 0;
    }
  }

  function pauseSamplePlayback() {
    if (!state.samplePlaying) {
      stopSampleRaf();
      return;
    }
    stopSampleRaf();
    state.samplePlaying = false;
    updateSampleToggle();
  }

  function stopSamplePlayback() {
    stopSampleRaf();
    state.samplePlaying = false;
    updateSampleToggle();
  }

  function setSampleSpeed(next) {
    const speeds = [1, 2, 4];
    state.sampleSpeed = speeds.includes(next) ? next : 1;
    if (state.samplePlaying) {
      state.samplePlayTime = state.sampleTime;
      state.samplePlayStart = performance.now();
    }
    const speed = $("#sample-speed");
    if (speed) speed.textContent = state.sampleSpeed + "×";
  }

  function navigateFullReplay() {
    if (state.sampleRunId) {
      window.location.assign("/live/" + encodeURIComponent(state.sampleRunId) + "?replay=1");
      return;
    }
    const replayStatus = $("#replay-status");
    if (replayStatus) replayStatus.textContent = "样例暂不可用 · 重试";
    const error = $("#sample-error");
    if (error) error.hidden = false;
    if (!state.sampleLoading) loadSample();
  }

  /* ------------------------------------------------------------------ */
  /* Hero design demo (0–3100 ms storyboard)                             */
  /* ------------------------------------------------------------------ */

  function setupDemoLayer() {
    const layer = $("#tj-demo-layer");
    if (!layer) return;
    layer.setAttribute("aria-hidden", "true");
    clear(layer);
    const els = {};
    els.layer = layer;
    els.Mia = makePointer(1, "Mia");
    els.Kai = makePointer(2, "Kai");
    els.Lin = makePointer(3, "Lin");
    layer.append(els.Mia, els.Kai, els.Lin);

    els.selection = document.createElement("div");
    els.selection.className = "demo-selection";
    ["nw", "ne", "sw", "se"].forEach((pos) => {
      const handle = document.createElement("span");
      handle.className = "sel-handle " + pos;
      els.selection.append(handle);
    });
    els.selection.hidden = true;
    layer.append(els.selection);

    els.typed = document.createElement("div");
    els.typed.className = "demo-typed";
    els.typedText = document.createElement("span");
    els.caret = document.createElement("span");
    els.caret.className = "demo-caret";
    els.typed.append(els.typedText, els.caret);
    els.typed.hidden = true;
    layer.append(els.typed);

    els.ibeam = document.createElement("div");
    els.ibeam.className = "demo-ibeam";
    els.ibeam.append(createIBeamSvg());
    els.ibeam.hidden = true;
    layer.append(els.ibeam);

    els.ruler = document.createElement("div");
    els.ruler.className = "demo-ruler";
    els.ruler.hidden = true;
    layer.append(els.ruler);

    els.alignLine = document.createElement("div");
    els.alignLine.className = "demo-align-line";
    els.alignLine.hidden = true;
    layer.append(els.alignLine);

    els.hintAlign = document.createElement("div");
    els.hintAlign.className = "demo-hint";
    els.hintAlign.textContent = "对齐上沿";
    els.hintAlign.hidden = true;
    layer.append(els.hintAlign);

    els.hintSpacing = document.createElement("div");
    els.hintSpacing.className = "demo-hint";
    els.hintSpacing.textContent = "间距 12";
    els.hintSpacing.hidden = true;
    layer.append(els.hintSpacing);

    els.spacing = document.createElement("div");
    els.spacing.className = "demo-spacing-line";
    els.spacing.hidden = true;
    layer.append(els.spacing);

    els.ring = document.createElement("div");
    els.ring.className = "demo-click-ring";
    els.ring.hidden = true;
    layer.append(els.ring);

    els.penDot = document.createElement("div");
    els.penDot.className = "demo-pen-dot";
    els.penDot.hidden = true;
    layer.append(els.penDot);

    layer.hidden = true;
    state.demoEls = els;
  }

  function textRangeRect(element, subText) {
    if (!element) return null;
    const fullText = element.textContent || "";
    const startIndex = subText ? fullText.indexOf(subText) : 0;
    if (startIndex < 0) return null;
    const endIndex = startIndex + (subText ? subText.length : fullText.length);
    if (endIndex <= startIndex) return null;
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    let node;
    let offset = 0;
    let startNode = null;
    let startOffset = 0;
    let endNode = null;
    let endOffset = 0;
    while ((node = walker.nextNode())) {
      const value = node.nodeValue || "";
      const next = offset + value.length;
      if (!startNode && startIndex >= offset && startIndex < next) {
        startNode = node;
        startOffset = startIndex - offset;
      }
      if (startNode && endIndex > offset && endIndex <= next) {
        endNode = node;
        endOffset = endIndex - offset;
        break;
      }
      offset = next;
    }
    if (!startNode || !endNode) return null;
    try {
      const range = document.createRange();
      range.setStart(startNode, startOffset);
      range.setEnd(endNode, endOffset);
      const rect = range.getBoundingClientRect();
      const stage = $("#test").getBoundingClientRect();
      if (!rect || rect.width <= 0 || rect.height <= 0) return null;
      return {
        left: rect.left - stage.left,
        top: rect.top - stage.top,
        right: rect.right - stage.left,
        bottom: rect.bottom - stage.top,
        width: rect.width,
        height: rect.height,
        cx: rect.left - stage.left + rect.width / 2,
        cy: rect.top - stage.top + rect.height / 2,
      };
    } catch (err) {
      return null;
    }
  }

  function measureDemoGeometry() {
    const stage = $("#test");
    const base = stage.getBoundingClientRect();
    const rel = (el) => {
      const r = el.getBoundingClientRect();
      return {
        left: r.left - base.left,
        top: r.top - base.top,
        right: r.right - base.left,
        bottom: r.bottom - base.top,
        width: r.width,
        height: r.height,
        cx: r.left - base.left + r.width / 2,
        cy: r.top - base.top + r.height / 2,
      };
    };
    const titleEl = $("#hero-title");
    const full = textRangeRect(titleEl, null);
    const sub = textRangeRect(titleEl, "哪一步") || full;
    const wins = $$(".sample-window").map(rel);
    const headers = $$(".sample-window .window-head").map(rel);
    const logoEl = $(".v2-header .brand-link img");
    let logo = logoEl ? rel(logoEl) : null;
    if (!logo && wins.length) {
      logo = { left: wins[0].left, top: -20, right: wins[0].left + 24, bottom: 0, cx: wins[0].left + 12, cy: -10 };
    }
    if (!logo) logo = { left: 24, top: 0, right: 48, bottom: 24 };
    return { full: full, sub: sub, wins: wins, headers: headers, logo: logo, stageWidth: base.width };
  }

  function sampleKeys(keys, time) {
    if (!keys.length) return { x: 0, y: 0 };
    if (time <= keys[0].t) return { x: keys[0].x, y: keys[0].y };
    for (let i = 1; i < keys.length; i += 1) {
      if (time <= keys[i].t) {
        const a = keys[i - 1];
        const b = keys[i];
        const p = b.t === a.t ? 1 : (time - a.t) / (b.t - a.t);
        const e = easeInOut(p);
        return { x: lerp(a.x, b.x, e), y: lerp(a.y, b.y, e) };
      }
    }
    const last = keys[keys.length - 1];
    return { x: last.x, y: last.y };
  }

  function setWindowsBuiltFinal() {
    $$(".sample-window").forEach((win) => {
      win.dataset.built = "true";
      win.style.transform = "";
      const canvas = win.querySelector(".frame-canvas");
      if (canvas) canvas.style.clipPath = "";
    });
  }

  function hideDemoLayer() {
    const layer = $("#tj-demo-layer");
    if (layer) layer.hidden = true;
  }

  function setModeDemo() {
    state.mode = "demo";
    const badge = $("#demo-mode-badge");
    if (badge) {
      badge.hidden = false;
      badge.textContent = "设计演示";
      badge.dataset.mode = "demo";
    }
    const title = $("#sample-title");
    if (title) title.hidden = true;
    const demoRoot = $("#hero-demo");
    if (demoRoot) demoRoot.dataset.demoState = "running";
    updateSampleStatusUi();
  }

  function setModeSample() {
    state.mode = "sample";
    const badge = $("#demo-mode-badge");
    if (badge) badge.hidden = true;
    const title = $("#sample-title");
    if (title) {
      if (state.sample) title.textContent = "样例回放 · " + state.sample.productName + " · 3 个独立浏览器";
      title.hidden = false;
    }
    const demoRoot = $("#hero-demo");
    if (demoRoot) demoRoot.dataset.demoState = "sample";
    updateSampleStatusUi();
  }

  function prepareDemoWindows() {
    // Replaying the build starts from empty placeholder windows: no sample
    // frames, landing points, step text or completed feedback may remain.
    state.sampleTime = 0;
    state.sampleShowingStill = false;
    state.sampleFrameSizes = {};
    state.sampleTagSizes = {};
    $$(".sample-window").forEach((win) => {
      win.dataset.built = "false";
      win.style.transform = "";
      delete win.dataset.step;
      delete win.dataset.snapshot;
      delete win.dataset.cropMode;
      delete win.dataset.cropRegion;
      delete win.dataset.cropViewport;
      delete win.dataset.cropFrame;
      delete win.dataset.viewport;
      const canvas = win.querySelector(".frame-canvas");
      if (canvas) {
        canvas.style.clipPath = "inset(0 100% 0 0)";
        canvas.style.width = "";
        canvas.style.transform = "";
        $$(".sample-ripple", canvas).forEach((node) => {
          if (node.parentNode) node.parentNode.removeChild(node);
        });
        const focus = canvas.querySelector(".sample-focus");
        if (focus) {
          focus.hidden = true;
          delete focus.dataset.step;
          focus.style.left = "";
          focus.style.top = "";
          focus.style.width = "";
          focus.style.height = "";
        }
      }
      const img = win.querySelector("[data-sample-img]");
      if (img) img.removeAttribute("src");
      const ptr = win.querySelector("[data-landing]");
      if (ptr) {
        ptr.hidden = true;
        ptr.classList.remove("flip-x", "flip-y");
      }
      const step = win.querySelector(".window-step");
      if (step) step.textContent = "";
    });
    $$("[data-thumb-img]").forEach((img) => img.removeAttribute("src"));
    resetSampleRuntime();
    updateScrub(0);
  }

  function cancelDemo() {
    if (state.demo.raf) {
      cancelAnimationFrame(state.demo.raf);
      state.demo.raf = 0;
    }
    state.demo.running = false;
    state.demo.hiddenPaused = false;
  }

  function applyDemoFrame(t) {
    const els = state.demoEls;
    if (!els) return;
    if (t >= DEMO_SWITCH_MS) {
      // 2820–3100 ms: design pointers have settled and exited; windows stay
      // as final placeholder outlines until the 3100 ms handoff.
      els.layer.hidden = true;
      setWindowsBuiltFinal();
      return;
    }
    const geo = state.demo.geo || (state.demo.geo = measureDemoGeometry());
    const full = geo.full;
    const sub = geo.sub;
    const wins = geo.wins;
    const headers = geo.headers;
    if (!full || wins.length < 3 || headers.length < 3) return;
    const w1 = wins[0];
    const w2 = wins[1];
    const w3 = wins[2];
    const h1r = headers[0];
    const h2r = headers[1];
    const h3r = headers[2];
    const logo = geo.logo;
    const origin = (i) => ({ x: logo.left + i * 18, y: 6 + i * 6 });
    const titlePress = { x: full.left - 18, y: full.top + 12 };
    const titleEnd = { x: full.right + 4, y: full.bottom - 4 };
    const rightBlank = { x: w3.right + 8, y: w3.top - 18 };
    const leftCanvas = { x: w1.left - 26, y: w1.top - 26 };
    const fadeOut = t > 2660 ? 1 - clamp01((t - 2660) / 160) : 1;

    // Mia: gather near mark -> title drag -> I-beam typing -> settle into left header.
    let miaPoint;
    let miaOpacity = 1;
    if (t < 240) {
      miaPoint = {
        x: lerp(origin(0).x, titlePress.x, easeInOut(clamp01(t / 240))),
        y: lerp(origin(0).y, titlePress.y, easeInOut(clamp01(t / 240))),
      };
    } else if (t < 680) {
      const p = easeInOut(clamp01((t - 240) / 440));
      miaPoint = { x: lerp(titlePress.x, titleEnd.x, p), y: lerp(titlePress.y, titleEnd.y, p) };
    } else if (t < 2120) {
      miaPoint = { x: sub ? sub.left - 2 : titlePress.x, y: sub ? sub.top + 10 : titlePress.y };
      miaOpacity = 0;
    } else {
      const start = { x: w1.left - 22, y: w1.top + 12 };
      const p = easeOutCubic(clamp01((t - 2120) / 320));
      miaPoint = { x: lerp(start.x, h1r.left + 28, p), y: lerp(start.y, h1r.top + 20, p) };
      miaOpacity = fadeOut;
    }
    positionDemoPointer(els.Mia, miaPoint, geo.stageWidth, miaOpacity);

    // Kai: gather -> left canvas -> pull three frames -> settle into middle header.
    const kaiKeys = [
      { t: 0, x: origin(1).x, y: origin(1).y },
      { t: 80, x: origin(1).x, y: origin(1).y },
      { t: 240, x: leftCanvas.x, y: leftCanvas.y },
      { t: 720, x: w1.left, y: w1.top },
      { t: 1000, x: w1.right, y: w1.bottom },
      { t: 1040, x: w2.left, y: w2.top },
      { t: 1320, x: w2.right, y: w2.bottom },
      { t: 1360, x: w3.left, y: w3.top },
      { t: 1780, x: w3.right, y: w3.bottom },
      { t: 2120, x: w3.right, y: w3.bottom },
      { t: 2440, x: h2r.left + 28, y: h2r.top + 20 },
    ];
    const kaiPoint = sampleKeys(kaiKeys, t);
    positionDemoPointer(els.Kai, kaiPoint, geo.stageWidth, fadeOut);

    // Lin: gather -> right blank -> around to third window -> ruler -> snap -> right header.
    const linKeys = [
      { t: 0, x: origin(2).x, y: origin(2).y },
      { t: 160, x: origin(2).x, y: origin(2).y },
      { t: 240, x: rightBlank.x, y: rightBlank.y },
      { t: 820, x: w3.right - 8, y: w3.top + 18 },
      { t: 1240, x: w1.left, y: w1.top - 12 },
      { t: 1540, x: w3.right, y: w1.top - 12 },
      { t: 1780, x: w3.right, y: w1.top - 12 },
      { t: 2120, x: w3.right, y: w1.top - 12 },
      { t: 2440, x: h3r.left + 28, y: h3r.top + 20 },
    ];
    const linPoint = sampleKeys(linKeys, t);
    positionDemoPointer(els.Lin, linPoint, geo.stageWidth, fadeOut);

    // Text selection box around the title, then around "哪一步".
    let box = null;
    if (t >= 240 && t < 680) {
      const p = easeInOut(clamp01((t - 240) / 580));
      box = { left: full.left, top: full.top, width: full.width * p, height: full.height * p };
    } else if (t >= 680 && t < 820 && sub) {
      const p = easeInOut(clamp01((t - 680) / 140));
      box = {
        left: lerp(full.left, sub.left, p),
        top: lerp(full.top, sub.top, p),
        width: lerp(full.width, sub.width, p),
        height: lerp(full.height, sub.height, p),
      };
    } else if (t >= 820 && t < 1540 && sub) {
      box = { left: sub.left, top: sub.top, width: sub.width, height: sub.height };
    }
    if (box) {
      els.selection.hidden = false;
      els.selection.style.left = box.left.toFixed(2) + "px";
      els.selection.style.top = box.top.toFixed(2) + "px";
      els.selection.style.width = Math.max(0, box.width).toFixed(2) + "px";
      els.selection.style.height = Math.max(0, box.height).toFixed(2) + "px";
    } else {
      els.selection.hidden = true;
    }

    // Typing overlay over "哪一步" (never alters the real heading or layout).
    if (sub && t >= 820 && t < 1540) {
      els.typed.hidden = false;
      const titleStyle = window.getComputedStyle($("#hero-title"));
      els.typed.style.left = sub.left.toFixed(2) + "px";
      els.typed.style.top = sub.top.toFixed(2) + "px";
      els.typed.style.width = sub.width.toFixed(2) + "px";
      els.typed.style.height = sub.height.toFixed(2) + "px";
      els.typed.style.fontSize = titleStyle.fontSize;
      els.typed.style.lineHeight = titleStyle.lineHeight;
      els.typed.style.fontFamily = titleStyle.fontFamily;
      els.typed.style.fontWeight = titleStyle.fontWeight;
      const chars = clamp(Math.floor((t - 820) / 110), 0, 3);
      els.typedText.textContent = "哪一步".slice(0, chars);
      let caretVisible = false;
      if (t >= 1150 && t < 1350) {
        const phase = Math.floor((t - 1150) / 90);
        caretVisible = phase !== 1;
      }
      els.caret.style.visibility = caretVisible ? "visible" : "hidden";
      els.typed.style.opacity = t > 1480 ? String(1 - clamp01((t - 1480) / 60)) : "1";
    } else {
      els.typed.hidden = true;
    }

    // I-beam cursor for Mia.
    if (t >= 680 && t < 1460 && sub) {
      els.ibeam.hidden = false;
      const p = t < 820 ? easeInOut(clamp01((t - 680) / 140)) : 1;
      const baseX = lerp(full.left, sub.left, p) - 3;
      const chars = clamp(Math.floor((t - 820) / 110), 0, 3);
      let dx = t >= 820 ? (sub.width * chars) / 3 : 0;
      if (t > 1400) dx += easeOutCubic(clamp01((t - 1400) / 60)) * 36;
      const opacity = t > 1400 ? 1 - clamp01((t - 1400) / 100) : 1;
      els.ibeam.style.transform = "translate(" + (baseX + dx).toFixed(2) + "px, " + (sub.top + 10).toFixed(2) + "px)";
      els.ibeam.style.opacity = String(opacity);
    } else {
      els.ibeam.hidden = true;
    }

    // Kai pulls out three browser frames at 720 / 1040 / 1360 ms (420 ms each).
    const starts = [720, 1040, 1360];
    $$(".sample-window").forEach((win, index) => {
      const p = clamp01((t - starts[index]) / 420);
      win.dataset.built = p >= 1 ? "true" : "false";
      const canvas = win.querySelector(".frame-canvas");
      if (canvas) {
        canvas.style.clipPath = p >= 1 ? "" : "inset(0 " + ((1 - p) * 100).toFixed(2) + "% 0 0)";
      }
      win.style.transform = "";
    });
    const win3El = $$(".sample-window")[2];
    if (win3El && t >= starts[2] && t < 1780) {
      const snapP = easeInOut(clamp01((t - 1560) / 220));
      win3El.style.transform = "translateY(" + (6 * (1 - snapP)).toFixed(2) + "px)";
    }

    // Lin's ruler, alignment and spacing hints (1240–2180 ms).
    if (t >= 1240 && t < 2180) {
      const grow = easeOutCubic(clamp01((t - 1240) / 300));
      const opacity = t > 2020 ? 1 - clamp01((t - 2020) / 160) : 1;
      els.ruler.hidden = false;
      els.ruler.style.left = w1.left.toFixed(2) + "px";
      els.ruler.style.top = (w1.top - 12).toFixed(2) + "px";
      els.ruler.style.width = Math.max(0, (w3.right - w1.left) * grow).toFixed(2) + "px";
      els.ruler.style.opacity = String(opacity);
    } else {
      els.ruler.hidden = true;
    }
    if (t >= 1480 && t < 2100) {
      const opacity = t > 1980 ? 1 - clamp01((t - 1980) / 120) : 1;
      els.alignLine.hidden = false;
      els.alignLine.style.left = w1.left.toFixed(2) + "px";
      els.alignLine.style.top = (w1.top - 2).toFixed(2) + "px";
      els.alignLine.style.width = Math.max(0, w3.right - w1.left).toFixed(2) + "px";
      els.alignLine.style.opacity = String(opacity);
      els.hintAlign.hidden = false;
      els.hintAlign.style.left = (w2.left + 8).toFixed(2) + "px";
      els.hintAlign.style.top = (w1.top - 44).toFixed(2) + "px";
      els.hintAlign.style.opacity = String(opacity);
    } else {
      els.alignLine.hidden = true;
      els.hintAlign.hidden = true;
    }
    if (t >= 1600 && t < 2020) {
      els.spacing.hidden = false;
      els.spacing.style.left = (w1.right + 6).toFixed(2) + "px";
      els.spacing.style.top = (w1.top + 24).toFixed(2) + "px";
      els.spacing.style.height = "64px";
      els.hintSpacing.hidden = false;
      els.hintSpacing.style.left = (w1.right + 14).toFixed(2) + "px";
      els.hintSpacing.style.top = (w1.top + 102).toFixed(2) + "px";
    } else {
      els.spacing.hidden = true;
      els.hintSpacing.hidden = true;
    }

    // Single illustrative click ring when Kai releases the first frame at 1140 ms.
    if (t >= 1140 && t < 1320) {
      const p = clamp01((t - 1140) / 180);
      const size = lerp(10, 28, p);
      els.ring.hidden = false;
      els.ring.style.left = (w1.right - 8).toFixed(2) + "px";
      els.ring.style.top = (w1.bottom - 8).toFixed(2) + "px";
      els.ring.style.width = size.toFixed(2) + "px";
      els.ring.style.height = size.toFixed(2) + "px";
      els.ring.style.opacity = String(1 - p);
    } else {
      els.ring.hidden = true;
    }

    // Orange starting pen dot at 820 ms.
    if (t >= 820 && t < 1080) {
      els.penDot.hidden = false;
      const p = clamp01((t - 820) / 260);
      const penPos = { x: lerp(w1.left, w1.right, p), y: lerp(w1.top, w1.bottom, p) };
      els.penDot.style.left = penPos.x.toFixed(2) + "px";
      els.penDot.style.top = penPos.y.toFixed(2) + "px";
    } else {
      els.penDot.hidden = true;
    }
  }

  function demoTick(now) {
    if (!state.demo.running) return;
    if (document.hidden) {
      state.demo.elapsed = Math.max(0, now - state.demo.start);
      state.demo.hiddenPaused = true;
      state.demo.raf = 0;
      return;
    }
    const elapsed = Math.max(0, now - state.demo.start);
    state.demo.elapsed = elapsed;
    applyDemoFrame(elapsed);
    if (elapsed >= DEMO_MS) {
      finishDemo(true);
      return;
    }
    state.demo.raf = requestAnimationFrame(demoTick);
  }

  function finishDemo(autoAdvance) {
    cancelDemo();
    hideDemoLayer();
    setWindowsBuiltFinal();
    setModeSample();
    if (state.sample) {
      renderSampleAt(0);
      const shouldPlay =
        autoAdvance && !state.demo.skipped && !state.collapsed && !prefersReducedMotion();
      state.sampleAutoplayPending = shouldPlay;
      if (shouldPlay) {
        state.sampleAutoplayPending = false;
        startSamplePlayback(true);
      }
    } else {
      state.sampleAutoplayPending = Boolean(
        autoAdvance && !state.demo.skipped && !state.collapsed && !prefersReducedMotion()
      );
    }
    updateSampleStatusUi();
  }

  function startDemo() {
    cancelDemo();
    stopSamplePlayback();
    state.collapsed = false;
    state.demo.skipped = false;
    state.demo.elapsed = 0;
    state.demo.geo = null;
    state.sampleAutoplayPending = false;
    prepareDemoWindows();
    setModeDemo();
    if (prefersReducedMotion()) {
      state.demo.skipped = true;
      finishDemo(false);
      return;
    }
    const layer = $("#tj-demo-layer");
    if (layer) layer.hidden = false;
    state.demo.running = true;
    state.demo.geo = measureDemoGeometry();
    state.demo.start = performance.now();
    applyDemoFrame(0);
    state.demo.raf = requestAnimationFrame(demoTick);
  }

  function collapseDecoration() {
    if (state.collapsed) return;
    state.collapsed = true;
    state.sampleAutoplayPending = false;
    if (state.demo.running || state.mode === "demo") {
      state.demo.skipped = true;
      finishDemo(false);
    } else {
      if (state.samplePlaying) pauseSamplePlayback();
      if (state.sample) renderSampleAt(state.sampleTime);
      updateSampleStatusUi();
    }
    state.scrollControllers.forEach((ctrl) => {
      if (ctrl.running) finishScrollAnimation(ctrl);
    });
  }

  /* ------------------------------------------------------------------ */
  /* Scroll narrative sections                                           */
  /* ------------------------------------------------------------------ */

  function makeSectionPointer(layer, userIndex, name) {
    const el = makePointer(userIndex, name);
    el.hidden = true;
    layer.append(el);
    return el;
  }

  function createScrollController(section) {
    const layer = section.querySelector("[data-scroll-layer]");
    if (layer) {
      layer.setAttribute("aria-hidden", "true");
      layer.hidden = true;
      clear(layer);
    }
    const ctrl = {
      section: section,
      kind: section.dataset.scrollSection,
      layer: layer,
      played: false,
      running: false,
      raf: 0,
      start: 0,
      elapsed: 0,
      visible: false,
      geo: null,
      pointers: {},
      duration: SCROLL_DURATIONS[section.dataset.scrollSection] || 800,
    };
    if (layer) {
      ctrl.pointers.Mia = makeSectionPointer(layer, 1, "Mia");
      ctrl.pointers.Kai = makeSectionPointer(layer, 2, "Kai");
      ctrl.pointers.Lin = makeSectionPointer(layer, 3, "Lin");
    }
    return ctrl;
  }

  function measureScrollGeometry(ctrl) {
    const section = ctrl.section;
    const container = section.querySelector(".v2-container");
    const base = container.getBoundingClientRect();
    const rel = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return {
        left: r.left - base.left,
        top: r.top - base.top,
        right: r.right - base.left,
        bottom: r.bottom - base.top,
        width: r.width,
        height: r.height,
        cx: r.left - base.left + r.width / 2,
        cy: r.top - base.top + r.height / 2,
      };
    };
    if (ctrl.kind === "evidence") {
      const crops = $$(".evidence-figure .evidence-crop", section).map(rel);
      return { crops: crops, width: base.width };
    }
    if (ctrl.kind === "fix") {
      return { tag: rel($("#evidence-tag")), row: rel($("#p0-row")), width: base.width };
    }
    return {
      message: rel($("#schematic-message")),
      live: rel($("#agent-live-step")),
      liveLink: rel($("#sample-live-link")),
      report: rel($("#agent-report-step")),
      reportLink: rel($("#sample-report-link")),
      width: base.width,
    };
  }

  function hideSectionPointers(ctrl) {
    Object.keys(ctrl.pointers).forEach((key) => {
      const el = ctrl.pointers[key];
      if (el) el.hidden = true;
    });
  }

  function showSectionPointer(ctrl, name, point, opacity) {
    const el = ctrl.pointers[name];
    if (!el) return;
    el.hidden = false;
    const width = ctrl.geo ? ctrl.geo.width : window.innerWidth;
    positionDemoPointer(el, point, width, opacity === undefined ? 1 : opacity);
  }

  function applyScrollFrame(ctrl, t) {
    const section = ctrl.section;
    const geo = ctrl.geo;
    if (!geo) return;
    if (ctrl.kind === "evidence") {
      const crops = $$(".evidence-figure .evidence-crop", section);
      const p0 = clamp01(t / 480);
      const p1 = clamp01((t - 180) / 480);
      if (crops[0]) crops[0].style.clipPath = p0 >= 1 ? "" : "inset(0 " + ((1 - p0) * 100).toFixed(2) + "% 0 0)";
      if (crops[1]) crops[1].style.clipPath = p1 >= 1 ? "" : "inset(0 " + ((1 - p1) * 100).toFixed(2) + "% 0 0)";
      const pAnnot = clamp01((t - 940) / 400);
      const compare = $("#evidence-compare");
      if (compare && !compare.classList.contains("annotations-hidden")) {
        $$(".diff-annotation", section).forEach((node) => {
          node.style.opacity = String(pAnnot);
        });
      }
      const fade = t > 1180 ? 1 - clamp01((t - 1180) / 160) : 1;
      const c0 = geo.crops[0];
      const c1 = geo.crops[1];
      if (c0 && c1) {
        const saveStart = { x: c0.left - 40, y: c0.top + 20 };
        const saveEnd = { x: c0.left + c0.width * 0.45, y: c0.top + c0.height * 0.4 };
        const linP = easeOutCubic(clamp01((t - 0) / 480));
        let linPoint = { x: lerp(saveStart.x, saveEnd.x, linP), y: lerp(saveStart.y, saveEnd.y, linP) };
        if (t > 940) {
          const back = easeOutCubic(clamp01((t - 940) / 300));
          linPoint = { x: lerp(saveEnd.x, c0.left - 50, back), y: lerp(saveEnd.y, c0.bottom - 20, back) };
        }
        showSectionPointer(ctrl, "Lin", linPoint, fade);

        const reopenStart = { x: c1.right + 40, y: c1.top + 20 };
        const reopenEnd = { x: c1.left + c1.width * 0.55, y: c1.top + c1.height * 0.4 };
        const kaiP = easeOutCubic(clamp01((t - 180) / 480));
        let kaiPoint = { x: lerp(reopenStart.x, reopenEnd.x, kaiP), y: lerp(reopenStart.y, reopenEnd.y, kaiP) };
        if (t > 940) {
          const back = easeOutCubic(clamp01((t - 940) / 300));
          kaiPoint = { x: lerp(reopenEnd.x, c1.right + 50, back), y: lerp(reopenEnd.y, c1.bottom - 20, back) };
        }
        showSectionPointer(ctrl, "Kai", kaiPoint, t < 180 ? 0 : fade);

        const alignP = easeInOut(clamp01((t - 660) / 280));
        const midGap = { x: (c0.right + c1.left) / 2, y: (c0.top + c1.top) / 2 };
        let miaPoint = { x: lerp(midGap.x, c0.left + 24, alignP), y: lerp(midGap.y, c0.top + 24, alignP) };
        if (t > 940) {
          const back = easeOutCubic(clamp01((t - 940) / 300));
          miaPoint = { x: lerp(miaPoint.x, midGap.x, back), y: lerp(miaPoint.y, midGap.y + 40, back) };
        }
        showSectionPointer(ctrl, "Mia", miaPoint, t < 660 ? 0 : fade);
      }
    } else if (ctrl.kind === "fix") {
      const tag = $("#evidence-tag");
      const row = $("#p0-row");
      if (tag && geo.tag && geo.row) {
        const p = easeOutCubic(clamp01(t / 460));
        tag.style.transform = "translate(" + (-(1 - p) * 140).toFixed(2) + "px, " + (-(1 - p) * 22).toFixed(2) + "px)";
        tag.style.opacity = String(0.35 + 0.65 * p);
        if (row) row.classList.toggle("is-highlighted", t < 680);
        const startPt = { x: geo.tag.left - 130, y: geo.tag.top - 16 };
        const endPt = { x: geo.tag.left + 22, y: geo.tag.top + 14 };
        const linPoint = { x: lerp(startPt.x, endPt.x, p), y: lerp(startPt.y, endPt.y, p) };
        if (t < 460) showSectionPointer(ctrl, "Lin", linPoint, 1);
        else hidePointer(ctrl, "Lin");
      }
      if (geo.row) {
        const q = clamp01((t - 460) / 220);
        const gather = q <= 0.5 ? q * 2 : (1 - q) * 2;
        const dir = t >= 460 ? 1 : 0;
        if (dir) {
          const miaStart = { x: geo.row.left - 20, y: geo.row.top + 34 };
          const kaiStart = { x: geo.row.right + 20, y: geo.row.top + 34 };
          const center = { x: geo.row.cx, y: geo.row.top + 18 };
          const miaPoint = { x: lerp(miaStart.x, center.x - 26, gather), y: lerp(miaStart.y, center.y, gather) };
          const kaiPoint = { x: lerp(kaiStart.x, center.x + 26, gather), y: lerp(kaiStart.y, center.y, gather) };
          const opacity = 1 - clamp01((q - 0.75) / 0.25);
          showSectionPointer(ctrl, "Mia", miaPoint, opacity);
          showSectionPointer(ctrl, "Kai", kaiPoint, opacity);
        } else {
          hidePointer(ctrl, "Mia");
          hidePointer(ctrl, "Kai");
        }
      }
    } else if (ctrl.kind === "agent") {
      const textEl = $("#schematic-message-text");
      if (textEl) {
        const fullText = textEl.dataset.fullText || "测试这个网页";
        const p = clamp01(t / 320);
        const chars = Math.floor(p * fullText.length + 0.00001);
        textEl.textContent = fullText.slice(0, chars);
      }
      const message = $("#schematic-message");
      const live = $("#agent-live-step");
      const report = $("#agent-report-step");
      if (message) message.classList.toggle("is-typing", t < 320);
      if (live) live.classList.toggle("is-highlighted", t >= 320 && t < 680);
      if (report) report.classList.toggle("is-highlighted", t >= 620);
      if (geo.message) {
        const miaPoint = { x: geo.message.right - 24, y: geo.message.top + 16 };
        showSectionPointer(ctrl, "Mia", miaPoint, t < 320 ? 1 : 0);
      }
      if (geo.live) {
        const targetPt = geo.liveLink
          ? { x: geo.liveLink.left + 18, y: geo.liveLink.top + 16 }
          : { x: geo.live.left + 24, y: geo.live.top + 24 };
        const p = easeOutCubic(clamp01((t - 320) / 300));
        const startPt = { x: geo.width - 20, y: geo.live.top + 10 };
        showSectionPointer(
          ctrl,
          "Kai",
          { x: lerp(startPt.x, targetPt.x, p), y: lerp(startPt.y, targetPt.y, p) },
          t < 320 ? 0 : t > 820 ? 1 - clamp01((t - 820) / 80) : 1
        );
      }
      if (geo.report) {
        const targetPt = geo.reportLink
          ? { x: geo.reportLink.left + 18, y: geo.reportLink.top + 16 }
          : { x: geo.report.left + 24, y: geo.report.top + 24 };
        const p = easeOutCubic(clamp01((t - 620) / 280));
        const startPt = { x: geo.width - 20, y: geo.report.bottom - 10 };
        showSectionPointer(
          ctrl,
          "Lin",
          { x: lerp(startPt.x, targetPt.x, p), y: lerp(startPt.y, targetPt.y, p) },
          t < 620 ? 0 : t > 880 ? 1 - clamp01((t - 880) / 20) : 1
        );
      }
    }
  }

  function hidePointer(ctrl, name) {
    const el = ctrl.pointers[name];
    if (el) el.hidden = true;
  }

  function applyScrollFinal(ctrl) {
    const section = ctrl.section;
    hideSectionPointers(ctrl);
    if (ctrl.layer) ctrl.layer.hidden = true;
    $$(".evidence-figure .evidence-crop", section).forEach((node) => {
      node.style.clipPath = "";
    });
    $$(".diff-annotation", section).forEach((node) => {
      node.style.opacity = "";
    });
    const tag = $("#evidence-tag", section);
    if (tag) {
      tag.style.transform = "";
      tag.style.opacity = "";
    }
    const row = $("#p0-row", section);
    if (row) row.classList.remove("is-highlighted");
    const textEl = $("#schematic-message-text", section);
    if (textEl) textEl.textContent = textEl.dataset.fullText || "测试这个网页";
    const message = $("#schematic-message", section);
    if (message) message.classList.remove("is-typing");
    const live = $("#agent-live-step", section);
    if (live) live.classList.remove("is-highlighted");
    const report = $("#agent-report-step", section);
    if (report) report.classList.remove("is-highlighted");
  }

  function markScrollFinal(ctrl) {
    cancelAnimationFrame(ctrl.raf);
    ctrl.raf = 0;
    ctrl.running = false;
    ctrl.played = true;
    ctrl.section.dataset.state = "done";
    applyScrollFinal(ctrl);
  }

  function finishScrollAnimation(ctrl) {
    if (ctrl.raf) cancelAnimationFrame(ctrl.raf);
    ctrl.raf = 0;
    ctrl.running = false;
    ctrl.played = true;
    applyScrollFinal(ctrl);
    ctrl.section.dataset.state = "done";
  }

  function scrollTick(ctrl, now) {
    if (!ctrl.running) return;
    const elapsed = Math.max(0, now - ctrl.start);
    ctrl.elapsed = elapsed;
    if (document.hidden) {
      finishScrollAnimation(ctrl);
      return;
    }
    applyScrollFrame(ctrl, elapsed);
    if (elapsed >= ctrl.duration) {
      finishScrollAnimation(ctrl);
      return;
    }
    ctrl.raf = requestAnimationFrame((time) => scrollTick(ctrl, time));
  }

  function startScrollAnimation(ctrl) {
    if (ctrl.played) return;
    if (prefersReducedMotion()) {
      markScrollFinal(ctrl);
      return;
    }
    ctrl.played = true;
    ctrl.running = true;
    const current = parseInt(ctrl.section.dataset.playCount || "0", 10) || 0;
    ctrl.section.dataset.playCount = String(current + 1);
    ctrl.section.dataset.state = "running";
    ctrl.geo = measureScrollGeometry(ctrl);
    if (ctrl.layer) ctrl.layer.hidden = false;
    ctrl.start = performance.now();
    applyScrollFrame(ctrl, 0);
    ctrl.raf = requestAnimationFrame((now) => scrollTick(ctrl, now));
  }

  function initScrollSections() {
    const sections = $$(".scroll-section");
    sections.forEach((section) => {
      const ctrl = createScrollController(section);
      state.scrollControllers.push(ctrl);
      if (prefersReducedMotion()) markScrollFinal(ctrl);
    });
    if (prefersReducedMotion() || !("IntersectionObserver" in window)) {
      state.scrollControllers.forEach((ctrl) => {
        if (!ctrl.played) markScrollFinal(ctrl);
      });
      return;
    }
    let scrollScheduled = false;
    let lastScrollY = window.scrollY || 0;
    const markReachedSectionsFinal = () => {
      state.scrollControllers.forEach((ctrl) => {
        if (ctrl.played) return;
        const rect = ctrl.section.getBoundingClientRect();
        if (rect.bottom < 0 || rect.top < window.innerHeight) {
          // Fast-jumped past or onto: show the finished state directly, never replay later.
          markScrollFinal(ctrl);
        }
      });
    };
    const checkPassedSections = () => {
      scrollScheduled = false;
      state.scrollControllers.forEach((ctrl) => {
        if (ctrl.played) return;
        const rect = ctrl.section.getBoundingClientRect();
        if (rect.bottom < 0) {
          // Fast-scrolled past: jump straight to the final state, never replay later.
          markScrollFinal(ctrl);
        }
      });
    };
    window.addEventListener(
      "scroll",
      () => {
        const currentY = window.scrollY || 0;
        const delta = Math.abs(currentY - lastScrollY);
        lastScrollY = currentY;
        if (delta > window.innerHeight * 1.2) {
          // A large jump (scrollbar drag, End key, anchor jump, programmatic jump) lands on final states.
          markReachedSectionsFinal();
          return;
        }
        if (scrollScheduled) return;
        scrollScheduled = true;
        requestAnimationFrame(checkPassedSections);
      },
      { passive: true }
    );
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          const ctrl = state.scrollControllers.find((item) => item.section === entry.target);
          if (!ctrl) return;
          if (entry.isIntersecting && entry.intersectionRatio >= 0.33) {
            ctrl.visible = true;
            if (!ctrl.played) startScrollAnimation(ctrl);
          } else if (!entry.isIntersecting) {
            ctrl.visible = false;
            if (entry.boundingClientRect && entry.boundingClientRect.bottom < 0 && !ctrl.played) {
              markScrollFinal(ctrl);
            } else if (ctrl.running) {
              finishScrollAnimation(ctrl);
            }
          }
        });
        checkPassedSections();
      },
      { threshold: [0, 0.33, 0.34] }
    );
    sections.forEach((section) => observer.observe(section));
  }

  /* ------------------------------------------------------------------ */
  /* Static bindings                                                     */
  /* ------------------------------------------------------------------ */

  function activateHostMenuOpen(open) {
    const nav = $("#site-nav");
    const button = $("#mobile-menu-button");
    if (!nav || !button) return;
    nav.classList.toggle("open", open);
    button.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function sampleWindowsResized() {
    let changed = false;
    $$(".sample-window").forEach((win) => {
      const cid = win.dataset.caseId;
      const frame = win.querySelector(".sample-frame");
      if (!frame) return;
      const key = sampleFrameSizeKey(frame);
      if (state.sampleFrameSizes[cid] !== key) {
        state.sampleFrameSizes[cid] = key;
        changed = true;
      }
    });
    return changed;
  }

  function bindEvents() {
    if (window.ResizeObserver) {
      const pointerResizeObserver = new ResizeObserver(() => {
        if (state.sample && state.mode === "sample" && sampleWindowsResized()) {
          if (!state.sampleResizeRaf) {
            state.sampleResizeRaf = requestAnimationFrame(() => {
              state.sampleResizeRaf = 0;
              if (state.sample && state.mode === "sample") renderSampleAt(state.sampleTime);
            });
          }
          return;
        }
        schedulePointerFlipRefresh();
      });
      $$(".sample-window .frame-canvas, .sample-window .sample-frame").forEach((el) => {
        pointerResizeObserver.observe(el);
      });
      state.pointerResizeObserver = pointerResizeObserver;
    }
    const form = $("#url-form");
    if (form) {
      form.addEventListener("submit", startTest);
    }
    const retryAnalyze = $("#retry-analyze-button");
    if (retryAnalyze) retryAnalyze.addEventListener("click", startTest);

    const userCount = $("#user-count");
    if (userCount) {
      userCount.addEventListener("change", updatePlanCountCopy);
      userCount.addEventListener("input", updatePlanCountCopy);
    }

    const confirm = $("#confirm-run-button");
    if (confirm) confirm.addEventListener("click", confirmRun);
    const reset = $("#plan-reset-button");
    if (reset) reset.addEventListener("click", resetPlanToBaseline);
    const addForm = $("#add-case-form");
    if (addForm) addForm.addEventListener("submit", addCustomCase);

    const modelButton = $("#tj-model-settings-open");
    if (modelButton) {
      modelButton.addEventListener("click", () => {
        if (!openModelSettings()) {
          /* fallback note is shown */
        }
      });
    }
    window.addEventListener("tj-model-settings-change", onModelSettingsChange);
    document.addEventListener("tj-model-settings-change", onModelSettingsChange);

    const retryHealth = $("#retry-health-button");
    if (retryHealth) {
      retryHealth.addEventListener("click", async () => {
        state.healthChecked = false;
        const ok = await loadHealth();
        const panel = $("#connection-panel");
        if (ok && panel) panel.hidden = true;
        const box = $("#analyze-error");
        if (ok && box && box.dataset.code === "connection") clearError(box);
      });
    }

    const replayButton = $("#replay-button");
    if (replayButton) replayButton.addEventListener("click", navigateFullReplay);
    const sampleRetry = $("#sample-retry");
    if (sampleRetry) sampleRetry.addEventListener("click", () => loadSample());
    const demoSkip = $("#demo-skip");
    if (demoSkip) {
      demoSkip.addEventListener("click", () => {
        state.demo.skipped = true;
        finishDemo(false);
      });
    }
    const demoReplay = $("#demo-replay");
    if (demoReplay) {
      demoReplay.addEventListener("click", () => startDemo());
    }
    const sampleReplay = $("#sample-replay");
    if (sampleReplay) {
      sampleReplay.addEventListener("click", () => {
        if (state.mode === "demo") {
          state.demo.skipped = true;
          finishDemo(false);
        }
        if (!state.sample) {
          loadSample();
          return;
        }
        if (prefersReducedMotion()) {
          stopSamplePlayback();
          renderSampleAt(0);
          return;
        }
        startSamplePlayback(true);
      });
    }
    const sampleToggle = $("#sample-toggle");
    if (sampleToggle) {
      sampleToggle.addEventListener("click", () => {
        if (!state.sample) return;
        if (state.samplePlaying) {
          pauseSamplePlayback();
        } else {
          startSamplePlayback(state.sampleTime >= state.sample.durationMs - 1);
        }
      });
    }
    const sampleScrub = $("#sample-scrub");
    if (sampleScrub) {
      const onScrub = () => {
        if (!state.sample) return;
        if (state.samplePlaying) pauseSamplePlayback();
        const ratio = Number(sampleScrub.value) / 1000;
        renderSampleAt(clamp01(ratio) * state.sample.durationMs);
      };
      sampleScrub.addEventListener("pointerdown", () => {
        state.sampleDrag = true;
      });
      sampleScrub.addEventListener("pointerup", () => {
        state.sampleDrag = false;
      });
      sampleScrub.addEventListener("input", onScrub);
    }
    const sampleSpeed = $("#sample-speed");
    if (sampleSpeed) {
      sampleSpeed.addEventListener("click", () => {
        const order = [1, 2, 4];
        const index = order.indexOf(state.sampleSpeed);
        setSampleSpeed(order[(index + 1) % order.length]);
      });
    }

    const annotationToggle = $("#evidence-annotations-toggle");
    if (annotationToggle) {
      annotationToggle.addEventListener("click", () => {
        const compare = $("#evidence-compare");
        if (!compare) return;
        const hidden = compare.classList.toggle("annotations-hidden");
        annotationToggle.setAttribute("aria-pressed", hidden ? "true" : "false");
        annotationToggle.textContent = hidden ? "显示标注" : "隐藏标注";
        if (hidden) {
          $$(".diff-annotation", compare).forEach((node) => {
            node.style.opacity = "";
          });
        }
      });
    }

    const issueToggle = $("#issue-toggle");
    if (issueToggle) {
      issueToggle.addEventListener("click", () => {
        const detail = $("#issue-detail");
        if (!detail) return;
        const willOpen = detail.hidden;
        detail.hidden = !willOpen;
        issueToggle.setAttribute("aria-expanded", willOpen ? "true" : "false");
        issueToggle.textContent = willOpen ? "收起" : "展开";
      });
    }

    $$(".mobile-thumb").forEach((button) => {
      button.addEventListener("click", () => {
        const slot = button.dataset.thumbSlot;
        $$(".sample-window").forEach((win) => {
          win.dataset.mobileActive = win.dataset.slot === slot ? "true" : "false";
        });
        $$(".mobile-thumb").forEach((item) => {
          item.setAttribute("aria-selected", item === button ? "true" : "false");
        });
        if (state.sample && state.mode === "sample") renderSampleAt(state.sampleTime);
        else schedulePointerFlipRefresh();
      });
    });
    window.addEventListener("resize", schedulePointerFlipRefresh);

    // Decoration yields immediately to user input; never changes values or focus.
    document.addEventListener("focusin", (event) => {
      const target = event.target;
      if (target && target.matches && target.matches("input, textarea, select")) {
        collapseDecoration();
      }
    });
    if (form) {
      form.addEventListener("input", collapseDecoration);
      form.addEventListener("compositionstart", collapseDecoration);
      form.addEventListener("pointerdown", (event) => {
        const target = event.target;
        if (target && target.matches && target.matches("input, textarea, select")) collapseDecoration();
      });
      form.addEventListener("touchstart", collapseDecoration, { passive: true });
    }

    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        if (state.demo.running) {
          const now = performance.now();
          state.demo.elapsed = Math.max(0, now - state.demo.start);
          state.demo.hiddenPaused = true;
          if (state.demo.raf) cancelAnimationFrame(state.demo.raf);
          state.demo.raf = 0;
        }
        pauseSamplePlayback();
      } else if (state.demo.running && state.demo.hiddenPaused) {
        state.demo.hiddenPaused = false;
        state.demo.start = performance.now() - state.demo.elapsed;
        state.demo.raf = requestAnimationFrame(demoTick);
      }
    });

    const menuButton = $("#mobile-menu-button");
    const nav = $("#site-nav");
    if (menuButton && nav) {
      menuButton.addEventListener("click", () => {
        activateHostMenuOpen(!nav.classList.contains("open"));
      });
      $$("a", nav).forEach((link) => {
        link.addEventListener("click", () => activateHostMenuOpen(false));
      });
      document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && nav.classList.contains("open")) {
          activateHostMenuOpen(false);
          menuButton.focus();
        }
      });
    }
  }

  function bindReducedMotion() {
    if (!window.matchMedia) return;
    state.rmQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = () => {
      if (!prefersReducedMotion()) return;
      if (state.demo.running) {
        state.demo.skipped = true;
        finishDemo(false);
      }
      stopSamplePlayback();
      state.scrollControllers.forEach((ctrl) => {
        if (!ctrl.played || ctrl.running) markScrollFinal(ctrl);
      });
    };
    if (state.rmQuery.addEventListener) state.rmQuery.addEventListener("change", onChange);
    else if (state.rmQuery.addListener) state.rmQuery.addListener(onChange);
  }

  function init() {
    setupDemoLayer();
    bindReducedMotion();
    bindEvents();
    updatePlanCountCopy();
    refreshModelStatusFromApi();
    loadHealth();
    initScrollSections();
    loadSample();
    if (prefersReducedMotion()) {
      state.demo.skipped = true;
      finishDemo(false);
    } else {
      startDemo();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
