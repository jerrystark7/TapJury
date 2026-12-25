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
  /* T-080 §3.2: 3320 ms collaborative build, then hand off to the fixed sample. */
  const DEMO_MS = 3320;
  const DEMO_SWITCH_MS = 3320;
  const SCROLL_DURATIONS = { evidence: 1400, fix: 1100, agent: 1160 };
  const SAMPLE_RIPPLE_LIFETIME_MS = 700;

  const SHOWCASE = [
    {
      caseId: "N-01",
      slot: 1,
      name: "小禾",
      role: "新手",
      action: "新建笔记",
      alt: "样例回放：01 小禾 新手新建笔记《出门清单》",
    },
    {
      caseId: "N-02",
      slot: 2,
      name: "阿迅",
      role: "高频用户",
      action: "连续编辑",
      alt: "样例回放：02 阿迅 高频用户连续编辑《行程》",
    },
    {
      caseId: "N-03",
      slot: 3,
      name: "小岚",
      role: "回访者",
      action: "保存后重开",
      alt: "样例回放：03 小岚 回访者保存后关闭并重开《读书会》",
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
    samplePointerSizes: {},
    sampleMetricsMobile: null,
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

  /* T-080 §3.2 easing curves: travel, draw, snap and exit. */
  function cubicBezier(x1, y1, x2, y2) {
    const cx = 3 * x1;
    const bx = 3 * (x2 - x1) - cx;
    const ax = 1 - cx - bx;
    const cy = 3 * y1;
    const by = 3 * (y2 - y1) - cy;
    const ay = 1 - cy - by;
    const sampleX = (t) => ((ax * t + bx) * t + cx) * t;
    const sampleY = (t) => ((ay * t + by) * t + cy) * t;
    const sampleDX = (t) => (3 * ax * t + 2 * bx) * t + cx;
    return function (progress) {
      const p = clamp01(progress);
      if (p === 0 || p === 1) return p;
      let t = p;
      for (let i = 0; i < 6; i += 1) {
        const x = sampleX(t) - p;
        if (Math.abs(x) < 1e-5) break;
        const dx = sampleDX(t);
        if (Math.abs(dx) < 1e-6) break;
        t -= x / dx;
      }
      if (t < 0 || t > 1) {
        let lo = 0;
        let hi = 1;
        t = p;
        for (let i = 0; i < 18; i += 1) {
          const x = sampleX(t);
          if (Math.abs(x - p) < 1e-5) break;
          if (x < p) lo = t;
          else hi = t;
          t = (lo + hi) / 2;
        }
      }
      return sampleY(clamp(t, 0, 1));
    };
  }

  const easeTravel = cubicBezier(0.36, 0, 0.16, 1);
  const easeDraw = cubicBezier(0.28, 0.06, 0.26, 1);
  const easeSnap = cubicBezier(0.16, 1, 0.3, 1);
  const easeExit = cubicBezier(0.4, 0, 1, 1);

  function segment(t, start, end) {
    if (end <= start) return t >= end ? 1 : 0;
    return clamp01((t - start) / (end - start));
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

  const POINTER_PATH = "M0 0 L0 21 L6.8 16 L10.6 24 L14.8 22.2 L11 13.9 L18.6 13.9 Z";

  function pointerSvg() {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("width", "26");
    svg.setAttribute("height", "30");
    svg.setAttribute("viewBox", "0 0 26 30");
    svg.setAttribute("aria-hidden", "true");
    /* §4.2 26 px pointer: 2 px white inner stroke + 1 px deep-ink outer stroke.
       Centered SVG strokes: outer 6 leaves 1 px ink outside inner 4 (2 px white). */
    const outer = document.createElementNS(SVG_NS, "path");
    outer.setAttribute("d", POINTER_PATH);
    outer.setAttribute("fill", "#121C38");
    outer.setAttribute("stroke", "#121C38");
    outer.setAttribute("stroke-width", "6");
    outer.setAttribute("stroke-linejoin", "round");
    const inner = document.createElementNS(SVG_NS, "path");
    inner.setAttribute("d", POINTER_PATH);
    inner.setAttribute("stroke", "#FFFFFF");
    inner.setAttribute("stroke-width", "4");
    inner.setAttribute("stroke-linejoin", "round");
    inner.style.fill = "var(--p-color)";
    svg.append(outer, inner);
    return svg;
  }

  function pointerTextColor(userIndex) {
    const n = Number(userIndex) || 1;
    return "var(--user-c" + n + "-text, #FFFFFF)";
  }

  function pointerLineColor(userIndex) {
    const n = Number(userIndex) || 1;
    return "var(--user-c" + n + "-line, var(--user-c" + n + "))";
  }

  function fillPointer(el, userIndex, name) {
    if (!el) return;
    if (!el.querySelector(".ptr-arrow")) {
      const arrow = document.createElement("span");
      arrow.className = "ptr-arrow";
      arrow.append(pointerSvg());
      el.append(arrow);
      const tag = document.createElement("span");
      tag.className = "ptr-tag";
      tag.textContent = name || "";
      el.append(tag);
    }
    el.style.setProperty("--p-color", "var(--user-c" + userIndex + ")");
    el.style.setProperty("--p-text", pointerTextColor(userIndex));
    el.style.setProperty("--p-line", pointerLineColor(userIndex));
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
    el.classList.toggle("flip-x", point.x > stageWidth - 96);
    el.style.opacity = opacity === undefined ? "1" : String(opacity);
  }

  function svgEl(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    Object.keys(attrs || {}).forEach((key) => {
      if (key === "style") Object.assign(node.style, attrs[key]);
      else node.setAttribute(key, String(attrs[key]));
    });
    return node;
  }

  function createIBeamSvg(userIndex) {
    const line = pointerLineColor(userIndex || 1);
    const svg = svgEl("svg", { width: "14", height: "24", viewBox: "-7 -12 14 24", "aria-hidden": "true" });
    svg.classList.add("tool-svg");
    svg.append(
      svgEl("path", {
        d: "M-4 -9 H4 M-4 9 H4 M0 -9 V9",
        fill: "none",
        stroke: "#FFFFFF",
        "stroke-width": "4",
        "stroke-linecap": "square",
      }),
      svgEl("path", {
        d: "M-4 -9 H4 M-4 9 H4 M0 -9 V9",
        fill: "none",
        stroke: line,
        "stroke-width": "1.8",
        "stroke-linecap": "square",
      })
    );
    return svg;
  }

  function createCrossSvg(userIndex) {
    const line = pointerLineColor(userIndex || 2);
    const svg = svgEl("svg", { width: "24", height: "24", viewBox: "-12 -12 24 24", "aria-hidden": "true" });
    svg.classList.add("tool-svg");
    svg.append(
      svgEl("path", { d: "M-8 0 H8 M0 -8 V8", fill: "none", stroke: "#FFFFFF", "stroke-width": "4.4", "stroke-linecap": "round" }),
      svgEl("path", { d: "M-8 0 H8 M0 -8 V8", fill: "none", stroke: line, "stroke-width": "2", "stroke-linecap": "round" }),
      svgEl("circle", { cx: 0, cy: 0, r: "2.2", fill: line, stroke: "#FFFFFF", "stroke-width": "1" })
    );
    return svg;
  }

  function createPenSvg(userIndex) {
    const color = "var(--user-c" + (Number(userIndex) || 1) + ")";
    const line = pointerLineColor(userIndex || 1);
    const svg = svgEl("svg", { width: "26", height: "26", viewBox: "0 0 26 26", "aria-hidden": "true" });
    svg.classList.add("tool-svg");
    svg.append(
      svgEl("path", {
        d: "M0 0 L7.6 3.2 L19.6 15.2 L16.4 18.4 L4.4 6.4 Z",
        fill: color,
        stroke: "#FFFFFF",
        "stroke-width": "2",
        "stroke-linejoin": "round",
      }),
      svgEl("path", {
        d: "M0 0 L7.6 3.2 L19.6 15.2 L16.4 18.4 L4.4 6.4 Z",
        fill: "none",
        stroke: line,
        "stroke-width": "1",
        "stroke-linejoin": "round",
      })
    );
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
    updatePlanModeLine();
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

  function modelConfigEntry(value) {
    if (value === undefined || value === null || value === false) return null;
    if (typeof value === "string") {
      const model = value.trim();
      return model ? { model: model } : null;
    }
    if (typeof value !== "object") return null;
    let model = "";
    for (const key of ["model", "model_name", "name", "id"]) {
      if (typeof value[key] === "string" && value[key].trim()) {
        model = value[key].trim();
        break;
      }
    }
    const hasAny =
      Boolean(model) ||
      Object.keys(value).some(
        (key) => value[key] !== undefined && value[key] !== null && value[key] !== false && value[key] !== ""
      );
    return hasAny ? { model: model } : null;
  }

  /* V3-02: show the actual intended model name(s), including the model selected
     in this session. Only an empty/absent config produces an empty label. */
  function describeModelConfig(config) {
    if (!config || typeof config !== "object") return "";
    const deepseek = modelConfigEntry(config.deepseek);
    const jev = modelConfigEntry(config.jev);
    if (!deepseek && !jev) return "";
    const label = (name, entry) => (entry.model ? name + " · " + entry.model : name);
    if (deepseek && jev) return label("DeepSeek", deepseek) + " + " + label("Jev", jev);
    if (deepseek) return label("DeepSeek", deepseek);
    return label("Jev", jev);
  }

  function describePlanModelValue(value) {
    if (typeof value === "string") return value.trim();
    if (Array.isArray(value)) {
      return value.map(describePlanModelValue).filter(Boolean).join(" + ");
    }
    if (!value || typeof value !== "object") return "";
    if (
      Object.prototype.hasOwnProperty.call(value, "deepseek") ||
      Object.prototype.hasOwnProperty.call(value, "jev")
    ) {
      const nested = describeModelConfig(value);
      if (nested) return nested;
    }
    let model = "";
    for (const key of ["model", "model_name", "name", "id"]) {
      if (typeof value[key] === "string" && value[key].trim()) {
        model = value[key].trim();
        break;
      }
    }
    const rawProvider = typeof value.provider === "string" ? value.provider.trim() : "";
    let provider = rawProvider;
    if (rawProvider.toLowerCase() === "deepseek") provider = "DeepSeek";
    else if (rawProvider.toLowerCase() === "jev") provider = "Jev";
    if (model) return provider ? provider + " · " + model : model;
    return provider;
  }

  function planDeclaredModelLabel(plan, analysis) {
    const modelKeys = [
      "model",
      "model_name",
      "model_config",
      "models",
      "llm_model",
      "planner_model",
      "planning_model",
    ];
    for (const source of [plan, analysis]) {
      if (!source || typeof source !== "object") continue;
      for (const key of modelKeys) {
        const label = describePlanModelValue(source[key]);
        if (label) return label;
      }
      for (const nested of [source.preview, source.runtime]) {
        if (!nested || typeof nested !== "object") continue;
        for (const key of modelKeys) {
          const label = describePlanModelValue(nested[key]);
          if (label) return label;
        }
      }
    }
    return "";
  }

  /* V3-02: the plan's actual model first, then the model selected in this
     session. A generated plan without any model field is "计划未注明模型"
     (never "未配置" while the session reports ready / env-provided planning).
     The configuration prompt only appears when the session genuinely lacks a
     ready model. */
  function describePlanModel() {
    const declared = planDeclaredModelLabel(state.baselinePlan, state.analysis);
    if (declared) return declared;
    const ready = modelSettingsReady();
    const liveConfig = readModelConfig();
    const sessionConfig = liveConfig || (ready ? state.lastModelConfig : null);
    const sessionLabel = describeModelConfig(sessionConfig);
    if (sessionLabel) return sessionLabel;
    if (state.baselinePlan || state.analysis) {
      if (ready) return "计划未注明模型";
      return "未配置 · 请先在“模型设置”中配置测试用户模型";
    }
    return ready ? "计划未注明模型" : "未配置";
  }

  function updatePlanModeLine() {
    if (!state.baselinePlan) return;
    const modeEl = $("#plan-mode");
    if (!modeEl) return;
    modeEl.textContent = "执行位置：本地隔离 Chrome · 拟使用模型：" + describePlanModel();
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
    updatePlanModeLine();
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
    const tagW = tag ? tag.offsetWidth : 52;
    const tagH = tag ? tag.offsetHeight : 24;
    const pad = SAMPLE_CROP.margin;
    if (ptrRect.left + 14 + tagW > frameRect.right - pad && ptrRect.left + 4 - tagW >= frameRect.left + pad) {
      ptr.classList.add("flip-x");
    }
    if (ptrRect.top + 16 + tagH > frameRect.bottom - pad && ptrRect.top - 4 - tagH >= frameRect.top + pad) {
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

  /* V3-01: action-segment framing.
     One real operation (start point, sampled path, landing, focus/click feedback,
     first stable result image) keeps one crop/zoom/pan. The frame is precomputed
     from the action's real target box, moves, landing, pointer, name tag and
     feedback with 16 px tolerance on all four sides. If the local frame cannot
     hold all of it, the whole action uses the full frame — decided before the
     move starts, never switched at hit/feedback/result. Only a stationary gap
     after the previous result is stable and before the next action starts may
     proportionally reframe (<= 140 ms). Real moves/hit/result order is unchanged. */
  const SAMPLE_CROP = {
    margin: 16,
    minVisibleWidth: 480,
    minVisibleHeight: 320,
    maxIterations: 32,
    fitEps: 0.25,
    tagFallbackWidth: 52,
    tagFallbackHeight: 24,
    pointerFallbackWidth: 26,
    pointerFallbackHeight: 30,
    tagOffsetX: 14,
    tagOffsetY: 16,
    tagFlipInset: 4,
    transitionMs: 140,
    rippleRadius: 19,
    rippleRadiusMobile: 10,
  };

  function sampleFrameSizeKey(frame) {
    return Math.round(frame.clientWidth) + "x" + Math.round(frame.clientHeight);
  }

  function sampleMetricsMobile() {
    try {
      return Boolean(window.matchMedia && window.matchMedia("(max-width: 767px)").matches);
    } catch (err) {
      return typeof window.innerWidth === "number" && window.innerWidth <= 767;
    }
  }

  function sampleRippleRadius() {
    return sampleMetricsMobile() ? SAMPLE_CROP.rippleRadiusMobile : SAMPLE_CROP.rippleRadius;
  }

  function ensureSampleMetrics(entry, win) {
    const empty = { tag: null, pointer: null };
    if (!entry || !win) return empty;
    const mobile = sampleMetricsMobile();
    if (state.sampleMetricsMobile !== mobile) {
      state.sampleMetricsMobile = mobile;
      state.sampleTagSizes = {};
      state.samplePointerSizes = {};
    }
    const cachedTag = state.sampleTagSizes[entry.caseId] || null;
    const cachedPtr = state.samplePointerSizes[entry.caseId] || null;
    if (cachedTag && cachedPtr) return { tag: cachedTag, pointer: cachedPtr };
    const ptr = win.querySelector('[data-landing="' + entry.caseId + '"]');
    if (!ptr) return { tag: cachedTag, pointer: cachedPtr };
    fillPointer(ptr, entry.slot, entry.name);
    const tag = ptr.querySelector(".ptr-tag");
    const wasHidden = ptr.hidden;
    const prevVisibility = ptr.style.visibility;
    if (wasHidden) {
      ptr.hidden = false;
      ptr.style.visibility = "hidden";
    }
    const pr = ptr.getBoundingClientRect();
    const tr = tag ? tag.getBoundingClientRect() : null;
    if (wasHidden) {
      ptr.hidden = true;
      ptr.style.visibility = prevVisibility;
    }
    const pointer =
      pr.width > 0 && pr.height > 0
        ? { width: pr.width, height: pr.height }
        : {
            width: mobile ? 18 : SAMPLE_CROP.pointerFallbackWidth,
            height: mobile ? 20.8 : SAMPLE_CROP.pointerFallbackHeight,
          };
    const tagSize =
      tr && tr.width > 0 && tr.height > 0
        ? { width: tr.width, height: tr.height }
        : cachedTag || { width: SAMPLE_CROP.tagFallbackWidth, height: SAMPLE_CROP.tagFallbackHeight };
    state.samplePointerSizes[entry.caseId] = pointer;
    state.sampleTagSizes[entry.caseId] = tagSize;
    return { tag: tagSize, pointer: pointer };
  }

  function buildActionStageSpec(entry, action, results) {
    const boxes = [];
    const points = [];
    const pointerPoints = [];
    const ripplePoints = [];
    const addBox = (box) => {
      if (!box) return;
      const l = Number(box.left !== undefined ? box.left : box.x);
      const t = Number(box.top !== undefined ? box.top : box.y);
      const r = Number(box.right !== undefined ? box.right : l + Number(box.width));
      const b = Number(box.bottom !== undefined ? box.bottom : t + Number(box.height));
      if (![l, t, r, b].every(Number.isFinite)) return;
      boxes.push([Math.min(l, r), Math.min(t, b), Math.max(l, r), Math.max(t, b)]);
    };
    const addPoint = (point, list) => {
      if (!point) return;
      const x = Number(point.x);
      const y = Number(point.y);
      if (![x, y].every(Number.isFinite)) return;
      (list || points).push([x, y]);
    };
    addBox(action.elementBox);
    (action.moves || []).forEach((move) => addPoint(move, points));
    (results || []).forEach((obs) => {
      addBox(obs.elementBox);
      addPoint(obs.landing, points);
    });
    addPoint(action.landing, points);
    addPoint(action.hit, points);
    addPoint(action.focus, points);
    if (action.type === "fill" && action.focus && !action.elementBox) {
      addBox({
        left: action.focus.x - 32,
        top: action.focus.y - 14,
        right: action.focus.x + 32,
        bottom: action.focus.y + 14,
      });
    }
    if (action.hasMoves && action.moves && action.moves.length) {
      action.moves.forEach((move) => addPoint(move, pointerPoints));
      for (let i = 1; i < action.moves.length; i += 1) {
        const a = action.moves[i - 1];
        const b = action.moves[i];
        const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
        addPoint(mid, pointerPoints);
        addPoint(mid, points);
      }
      if (action.landing) addPoint(action.landing, pointerPoints);
    } else if (action.landing) {
      addPoint(action.landing, pointerPoints);
    } else {
      (results || []).forEach((obs) => addPoint(obs.landing, pointerPoints));
    }
    if ((action.type === "click" || action.type === "select") && action.hit) {
      if (!actionIsSupersededBeforeArrival(entry, action)) addPoint(action.hit, ripplePoints);
    }
    return {
      hasTarget: boxes.length > 0 || points.length > 0,
      boxes: boxes,
      points: points,
      pointerPoints: pointerPoints,
      ripplePoints: ripplePoints,
    };
  }

  function buildSampleStages(entry) {
    if (entry._stages) return entry._stages;
    const stages = [];
    let order = 0;
    const fallbackViewport = { width: 1280, height: 800 };
    const firstObs = (entry.observations || [])[0] || null;
    stages.push({
      id: "initial",
      kind: "static",
      start: 0,
      order: order++,
      resultStableAt: 0,
      viewport: (firstObs && firstObs.viewport) || fallbackViewport,
      spec: null,
    });
    const observations = entry.observations || [];
    const resultsFor = (action) =>
      observations
        .filter((obs) => !obs.cancelled && (obs.action === action || obs.ownerAction === action))
        .sort((a, b) => a.displayAt - b.displayAt || a.seq - b.seq);
    (entry.actions || []).forEach((action) => {
      const results = resultsFor(action);
      const visual = Boolean(action.hasMoves || action.landing || action.elementBox);
      if (visual) {
        const start = Math.max(0, action.relT || 0);
        const arrive = Math.max(start, action.arriveRelT !== undefined ? action.arriveRelT : start);
        let stable = arrive;
        results.forEach((obs) => {
          stable = Math.max(stable, obs.displayAt || obs.relT || 0);
        });
        if ((action.type === "click" || action.type === "select") && action.hit) {
          stable = Math.max(stable, arrive + SAMPLE_RIPPLE_LIFETIME_MS);
        }
        stages.push({
          id: "action:" + String(action.step) + ":" + String(action.seq),
          kind: "action",
          action: action,
          resultObs: results,
          start: start,
          resultStableAt: stable,
          order: order++,
          viewport: (results[0] && results[0].viewport) || (firstObs && firstObs.viewport) || fallbackViewport,
          spec: buildActionStageSpec(entry, action, results),
        });
      } else {
        results.forEach((obs) => {
          const at = Math.max(0, obs.displayAt || obs.relT || 0);
          stages.push({
            id: "obs:" + String(obs.step) + ":" + String(obs.seq),
            kind: "static",
            resultObs: [obs],
            start: at,
            resultStableAt: at,
            order: order++,
            viewport: obs.viewport || fallbackViewport,
            spec: null,
          });
        });
      }
    });
    let skippedInitial = false;
    observations.forEach((obs) => {
      if (obs.cancelled) return;
      if (obs.action || obs.ownerAction) return;
      if (!skippedInitial) {
        skippedInitial = true;
        return;
      }
      const at = Math.max(0, obs.displayAt || obs.relT || 0);
      stages.push({
        id: "obs:" + String(obs.step) + ":" + String(obs.seq),
        kind: "static",
        resultObs: [obs],
        start: at,
        resultStableAt: at,
        order: order++,
        viewport: obs.viewport || fallbackViewport,
        spec: null,
      });
    });
    stages.sort((a, b) => a.start - b.start || a.order - b.order);
    entry._stages = stages;
    return stages;
  }

  function sampleFullCrop(viewport, frameW, frameH) {
    if (!(frameW > 0 && frameH > 0)) return null;
    const W = viewport && Number(viewport.width) > 0 ? Number(viewport.width) : 1280;
    const H = viewport && Number(viewport.height) > 0 ? Number(viewport.height) : 800;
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
  }

  /* Fit the whole action segment into a local window. Boxes, path points
     (start..landing), the ripple/focus feedback and the full name tag keep a
     16 px margin on all four sides; the pointer glyph stays inside the frame.
     Unfit geometry returns null so the caller uses the full frame for the whole
     segment (decided when the stage is resolved, before any movement). */
  function computeSampleCrop(spec, viewport, frameW, frameH, tagSize, pointerSize, rippleRadius) {
    if (!spec || !spec.hasTarget) return null;
    const W = viewport && Number(viewport.width) > 0 ? Number(viewport.width) : 0;
    const H = viewport && Number(viewport.height) > 0 ? Number(viewport.height) : 0;
    if (!(W > 0 && H > 0 && frameW > 0 && frameH > 0)) return null;
    const margin = SAMPLE_CROP.margin;
    const usableW = frameW - margin * 2;
    const usableH = frameH - margin * 2;
    if (!(usableW > 0 && usableH > 0)) return null;
    const aspect = frameW / frameH;
    const tagW = tagSize && tagSize.width > 0 ? tagSize.width : SAMPLE_CROP.tagFallbackWidth;
    const tagH = tagSize && tagSize.height > 0 ? tagSize.height : SAMPLE_CROP.tagFallbackHeight;
    const ptrW = pointerSize && pointerSize.width > 0 ? pointerSize.width : SAMPLE_CROP.pointerFallbackWidth;
    const ptrH = pointerSize && pointerSize.height > 0 ? pointerSize.height : SAMPLE_CROP.pointerFallbackHeight;
    const rippleR = Number(rippleRadius) > 0 ? Number(rippleRadius) : SAMPLE_CROP.rippleRadius;
    let L = Infinity;
    let T = Infinity;
    let R = -Infinity;
    let B = -Infinity;
    const include = (l, t, r, b) => {
      if (![l, t, r, b].every(Number.isFinite)) return;
      L = Math.min(L, Math.min(l, r));
      T = Math.min(T, Math.min(t, b));
      R = Math.max(R, Math.max(l, r));
      B = Math.max(B, Math.max(t, b));
    };
    spec.boxes.forEach((rect) => include(rect[0], rect[1], rect[2], rect[3]));
    spec.points.forEach((pt) => include(pt[0], pt[1], pt[0], pt[1]));
    if (![L, T, R, B].every(Number.isFinite)) return null;
    const eps = SAMPLE_CROP.fitEps;
    const minW = Math.min(
      W,
      Math.max(SAMPLE_CROP.minVisibleWidth, SAMPLE_CROP.minVisibleHeight * aspect)
    );
    for (let iter = 0; iter < SAMPLE_CROP.maxIterations; iter += 1) {
      const spanW = Math.max(R - L, 1e-6);
      const spanH = Math.max(B - T, 1e-6);
      const needW = (spanW * frameW) / usableW;
      const needH = (spanH * frameW) / usableH;
      const rw = Math.max(needW, needH, minW);
      const rh = rw / aspect;
      if (rw > W + 1e-6 || rh > H + 1e-6) return null;
      const cx = (L + R) / 2;
      const cy = (T + B) / 2;
      const rx = clamp(cx - rw / 2, 0, W - rw);
      const ry = clamp(cy - rh / 2, 0, H - rh);
      const k = frameW / rw;
      let eL = 0;
      let eT = 0;
      let eR = 0;
      let eB = 0;
      let impossible = false;
      const checkRect = (rect, marginPx) => {
        const l = rect[0];
        const t = rect[1];
        const r = rect[2];
        const b = rect[3];
        if (l < marginPx - eps) {
          if (rx > 0.05) eL = Math.max(eL, (marginPx - l) / k);
          else impossible = true;
        }
        if (r > frameW - marginPx + eps) {
          if (rx < W - rw - 0.05) eR = Math.max(eR, (r - (frameW - marginPx)) / k);
          else impossible = true;
        }
        if (t < marginPx - eps) {
          if (ry > 0.05) eT = Math.max(eT, (marginPx - t) / k);
          else impossible = true;
        }
        if (b > frameH - marginPx + eps) {
          if (ry < H - rh - 0.05) eB = Math.max(eB, (b - (frameH - marginPx)) / k);
          else impossible = true;
        }
      };
      spec.boxes.forEach((rect) => {
        checkRect(
          [
            (rect[0] - rx) * k,
            (rect[1] - ry) * k,
            (rect[2] - rx) * k,
            (rect[3] - ry) * k,
          ],
          margin
        );
      });
      spec.points.forEach((pt) => {
        const fx = (pt[0] - rx) * k;
        const fy = (pt[1] - ry) * k;
        checkRect([fx, fy, fx, fy], margin);
        checkRect([fx, fy, fx + ptrW, fy + ptrH], 0);
      });
      spec.pointerPoints.forEach((pt) => {
        const fx = (pt[0] - rx) * k;
        const fy = (pt[1] - ry) * k;
        const flipX =
          fx + SAMPLE_CROP.tagOffsetX + tagW > frameW - margin &&
          fx + SAMPLE_CROP.tagFlipInset - tagW >= margin;
        const flipY =
          fy + SAMPLE_CROP.tagOffsetY + tagH > frameH - margin &&
          fy - SAMPLE_CROP.tagFlipInset - tagH >= margin;
        const tl = flipX ? fx + SAMPLE_CROP.tagFlipInset - tagW : fx + SAMPLE_CROP.tagOffsetX;
        const tt = flipY ? fy - SAMPLE_CROP.tagFlipInset - tagH : fy + SAMPLE_CROP.tagOffsetY;
        checkRect([tl, tt, tl + tagW, tt + tagH], margin);
      });
      spec.ripplePoints.forEach((pt) => {
        const fx = (pt[0] - rx) * k;
        const fy = (pt[1] - ry) * k;
        checkRect([fx - rippleR, fy - rippleR, fx + rippleR, fy + rippleR], margin);
      });
      if (impossible) return null;
      if (eL <= 0 && eT <= 0 && eR <= 0 && eB <= 0) {
        return {
          mode: "target",
          viewport: { width: W, height: H },
          frame: { width: frameW, height: frameH },
          region: { x: rx, y: ry, width: rw, height: rh },
          scale: W / rw,
          offsetX: -rx * k,
          offsetY: -ry * k,
          zoom: k,
        };
      }
      L -= eL;
      R += eR;
      T -= eT;
      B += eB;
    }
    return null;
  }

  function sampleFramingKey(frameW, frameH, metrics) {
    const tag = (metrics && metrics.tag) || {};
    const ptr = (metrics && metrics.pointer) || {};
    return [
      Math.round(frameW),
      Math.round(frameH),
      Number(tag.width || 0).toFixed(1),
      Number(tag.height || 0).toFixed(1),
      Number(ptr.width || 0).toFixed(1),
      Number(ptr.height || 0).toFixed(1),
      sampleRippleRadius(),
    ].join(":");
  }

  function sampleStageCrops(entry, runtime, frameW, frameH, metrics) {
    const stages = buildSampleStages(entry);
    const key = sampleFramingKey(frameW, frameH, metrics);
    if (runtime.cropCache && runtime.cropCache.key === key) return runtime.cropCache;
    const crops = stages.map((stage) => {
      const viewport =
        stage.viewport ||
        (entry.observations && entry.observations[0] && entry.observations[0].viewport) ||
        { width: 1280, height: 800 };
      if (stage.kind !== "action" || !stage.spec || !stage.spec.hasTarget) {
        return sampleFullCrop(viewport, frameW, frameH);
      }
      return (
        computeSampleCrop(stage.spec, viewport, frameW, frameH, metrics.tag, metrics.pointer, sampleRippleRadius()) ||
        sampleFullCrop(viewport, frameW, frameH)
      );
    });
    runtime.cropCache = { key: key, stages: stages, crops: crops };
    return runtime.cropCache;
  }

  function sampleStageTransition(stages, index) {
    if (index <= 0 || index >= stages.length) return null;
    const prev = stages[index - 1];
    const next = stages[index];
    const prevStable =
      prev.kind === "action" ? Math.max(prev.start, prev.resultStableAt || prev.start) : prev.start;
    const available = next.start - prevStable;
    const duration = Math.min(SAMPLE_CROP.transitionMs, Math.max(0, available));
    if (!(duration > 0.001)) return null;
    return { start: next.start - duration, end: next.start, duration: duration };
  }

  function sampleCropMapping(crop) {
    const W = crop.viewport.width;
    const canvasW = crop.scale * crop.frame.width;
    return {
      W: W,
      canvasW: canvasW,
      offsetX: crop.offsetX,
      offsetY: crop.offsetY,
      k: canvasW / W,
    };
  }

  function interpolateSampleCrop(prev, next, progress, frameW, frameH) {
    const a = sampleCropMapping(prev);
    const b = sampleCropMapping(next);
    const p = clamp01(progress);
    const canvasW = a.canvasW + (b.canvasW - a.canvasW) * p;
    const offsetX = a.offsetX + (b.offsetX - a.offsetX) * p;
    const offsetY = a.offsetY + (b.offsetY - a.offsetY) * p;
    const viewport = prev.viewport || next.viewport;
    const W = viewport.width;
    const H = viewport.height;
    const k = canvasW / W;
    return {
      mode: "transition",
      viewport: { width: W, height: H },
      frame: { width: frameW, height: frameH },
      region: {
        x: k > 0 ? -offsetX / k : 0,
        y: k > 0 ? -offsetY / k : 0,
        width: k > 0 ? frameW / k : W,
        height: k > 0 ? frameH / k : H,
      },
      scale: canvasW / frameW,
      offsetX: offsetX,
      offsetY: offsetY,
      zoom: k,
    };
  }

  function resolveSampleCrop(entry, win, timeMs, frame, metrics) {
    if (!win || !frame) return null;
    const frameRect = frame.getBoundingClientRect();
    const frameW = frame.clientWidth || frameRect.width;
    const frameH = frame.clientHeight || frameRect.height;
    if (!(frameW > 0 && frameH > 0)) return null;
    const runtime = entry.runtime;
    if (!runtime) return null;
    const cache = sampleStageCrops(entry, runtime, frameW, frameH, metrics || {});
    const stages = cache.stages;
    const crops = cache.crops;
    if (!stages.length || !crops.length) return null;
    let index = 0;
    for (let i = 0; i < stages.length; i += 1) {
      if (stages[i].start <= timeMs + 0.0001) index = i;
      else break;
    }
    const active = stages[index];
    const activeCrop = crops[index];
    let transitioning = false;
    let transition = null;
    let nextStage = null;
    let nextCrop = null;
    if (index + 1 < stages.length) {
      transition = sampleStageTransition(stages, index + 1);
      if (
        transition &&
        timeMs > transition.start + 0.0001 &&
        timeMs < transition.end - 0.0001
      ) {
        transitioning = true;
        nextStage = stages[index + 1];
        nextCrop = crops[index + 1];
      }
    }
    let crop;
    if (transitioning && activeCrop && nextCrop) {
      const progress = clamp01((timeMs - transition.start) / transition.duration);
      crop = interpolateSampleCrop(activeCrop, nextCrop, progress, frameW, frameH);
      crop.mode = activeCrop.mode === nextCrop.mode ? activeCrop.mode : "transition";
      crop.meta = {
        stageId: active.id,
        locked: "0",
        transition: "1",
        transitionMs: String(Math.round(transition.duration)),
        transitionSpan: transition.start.toFixed(1) + "-" + transition.end.toFixed(1),
      };
    } else if (activeCrop) {
      crop = Object.assign({}, activeCrop);
      crop.meta = {
        stageId: active.id,
        locked: active.kind === "action" ? "1" : "0",
        transition: "0",
        transitionMs: "0",
        transitionSpan: "",
      };
    } else {
      return null;
    }
    return crop;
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
    const meta = crop.meta || {};
    win.dataset.cropMode = crop.mode;
    win.dataset.cropViewport = crop.viewport.width + "x" + crop.viewport.height;
    win.dataset.cropFrame = crop.frame.width + "x" + crop.frame.height;
    win.dataset.cropRegion = [crop.region.x, crop.region.y, crop.region.width, crop.region.height]
      .map((value) => value.toFixed(2))
      .join(",");
    win.dataset.cropStage = meta.stageId || "";
    win.dataset.cropLocked = meta.locked || "0";
    win.dataset.cropTransition = meta.transition || "0";
    win.dataset.cropTransitionMs = meta.transitionMs || "0";
    win.dataset.cropTransitionSpan = meta.transitionSpan || "";
    win.dataset.cropZoom = ((crop.scale * crop.frame.width) / crop.viewport.width).toFixed(4);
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
    if (entry.caseId === "N-03") updateFullImageLink();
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
    const metrics = ensureSampleMetrics(entry, win);
    // Arrival comes first: pointer at hit/focus and one feedback ring/focus
    // frame appear before the pending new frame/text is committed below.
    if (ptr) {
      if (pointerState) {
        fillPointer(ptr, entry.slot, entry.name);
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
    const crop = resolveSampleCrop(entry, win, timeMs, frame, metrics);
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
      const value = Math.round(clamp(ratio, 0, 1) * 1000);
      scrub.value = String(value);
      scrub.style.setProperty("--scrub-pct", (value / 10).toFixed(2) + "%");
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
    const badge = $("#demo-mode-badge");
    const stageStatus = $("#demo-stage-status");
    const demoSkip = $("#demo-skip");
    const inSample = state.mode === "sample";
    const hasSample = Boolean(state.sample);
    if (loading) loading.hidden = !(state.sampleLoading && !hasSample);
    if (error) error.hidden = !state.sampleError;
    if (badge) badge.hidden = inSample;
    if (stageStatus) stageStatus.hidden = inSample;
    if (demoSkip) demoSkip.hidden = inSample;
    if (title) {
      if (hasSample) {
        title.textContent = "样例回放 · 3 人 · " + state.sample.productName;
      }
      title.hidden = !(inSample && hasSample);
    }
    if (quality) {
      const show = inSample && hasSample;
      quality.hidden = !show;
      quality.textContent = state.sample && state.sample.hasAnyMoves ? "活动画面" : "步骤快照";
    }
    const scrub = $("#sample-scrub");
    const speed = $("#sample-speed");
    const speedMobile = $("#sample-speed-mobile");
    const fullImage = $("#sample-full-image-link");
    const controlsVisible = inSample && hasSample;
    if (scrub) scrub.hidden = !controlsVisible;
    if (speed) {
      speed.hidden = !controlsVisible;
      speed.textContent = state.sampleSpeed + "×";
    }
    if (speedMobile) {
      speedMobile.hidden = !controlsVisible;
      speedMobile.textContent = "倍速 " + state.sampleSpeed + "×";
    }
    if (fullImage) fullImage.hidden = !controlsVisible;
    updateSampleToggle();
  }

  function updateFullImageLink() {
    const link = $("#sample-full-image-link");
    if (!link || !state.sample) return;
    const entry = state.sample.cases.find((item) => item.caseId === "N-03") || state.sample.cases[0];
    const runtime = entry ? entry.runtime : null;
    const obs = runtime && runtime.committed;
    const url = obs ? sampleAssetUrl(obs.screenshot) : null;
    if (url) link.href = url;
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
    const fullImage = $("#sample-full-image-link");
    if (fullImage) fullImage.href = liveHref;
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
    const speedMobile = $("#sample-speed-mobile");
    if (speedMobile) speedMobile.textContent = "倍速 " + state.sampleSpeed + "×";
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
  /* Hero design demo (T-080 §3.2: 3320 ms collaborative build)          */
  /* ------------------------------------------------------------------ */

  function addPointerTools(el, userIndex) {
    if (!el || el.querySelector(".ptr-tool")) return;
    const cross = document.createElement("span");
    cross.className = "ptr-tool tool-cross";
    cross.append(createCrossSvg(userIndex));
    const ibeam = document.createElement("span");
    ibeam.className = "ptr-tool tool-ibeam";
    ibeam.append(createIBeamSvg(userIndex));
    const pen = document.createElement("span");
    pen.className = "ptr-tool tool-pen";
    pen.append(createPenSvg(userIndex));
    el.append(cross, ibeam, pen);
  }

  function expandRect(rect, padding) {
    return {
      left: rect.left - padding,
      top: rect.top - padding,
      right: rect.right + padding,
      bottom: rect.bottom + padding,
      width: rect.width + padding * 2,
      height: rect.height + padding * 2,
      cx: rect.cx,
      cy: rect.cy,
    };
  }

  function rectsIntersect(a, b) {
    return !(a.right <= b.left || a.left >= b.right || a.bottom <= b.top || a.top >= b.bottom);
  }

  function setupDemoLayer() {
    const layer = $("#tj-demo-layer");
    if (!layer) return;
    layer.setAttribute("aria-hidden", "true");
    clear(layer);
    const els = { layer: layer, tails: {}, pointers: {}, tailPaths: {} };
    els.layer = layer;
    layer.append(
      (() => {
        const ring = document.createElement("div");
        ring.className = "demo-origin-ring";
        ring.hidden = true;
        els.originRing = ring;
        return ring;
      })()
    );

    const users = [
      { key: "c1", index: 1, name: "小禾" },
      { key: "c2", index: 2, name: "阿迅" },
      { key: "c3", index: 3, name: "小岚" },
    ];
    users.forEach((user) => {
      const tail = svgEl("svg", { class: "demo-tail", "aria-hidden": "true" });
      layer.append(tail);
      const paths = [];
      for (let i = 0; i < 6; i += 1) {
        const p = svgEl("path", { d: "", fill: "none" });
        p.style.stroke = "var(--user-" + user.key + ")";
        p.style.display = "none";
        tail.append(p);
        paths.push(p);
      }
      els.tails[user.key] = tail;
      els.tailPaths[user.key] = paths;

      const ptr = makePointer(user.index, user.name);
      ptr.dataset.key = user.key;
      addPointerTools(ptr, user.index);
      layer.append(ptr);
      els.pointers[user.key] = ptr;
    });

    function makeBox(className, handles) {
      const box = document.createElement("div");
      box.className = className;
      box.hidden = true;
      if (handles) {
        ["nw", "ne", "sw", "se"].forEach((pos) => {
          const handle = document.createElement("span");
          handle.className = "sel-handle " + pos;
          box.append(handle);
        });
      }
      layer.append(box);
      return box;
    }
    els.selection = makeBox("demo-selection", true);
    els.dimBox = makeBox("demo-selection is-dim", true);

    function makeDiv(className, text) {
      const node = document.createElement("div");
      node.className = className;
      if (text !== undefined) node.textContent = text;
      node.hidden = true;
      layer.append(node);
      return node;
    }
    els.guideOrange = makeDiv("demo-guide-line");
    els.alignV = makeDiv("demo-align-line is-vertical");
    els.alignH = makeDiv("demo-align-line is-horizontal");
    els.rulerV = makeDiv("demo-ruler is-vertical");
    els.rulerH = makeDiv("demo-ruler");
    els.spacingX = makeDiv("demo-spacing-line is-horizontal");
    els.spacingY = makeDiv("demo-spacing-line");
    els.hintSpacingX = makeDiv("demo-hint");
    els.hintSpacingY = makeDiv("demo-hint");
    els.hintSize = makeDiv("demo-hint");
    els.baseline = makeDiv("demo-baseline");
    els.dividerHandle = makeDiv("demo-divider-handle");
    els.mobileStroke = null;
    els.rings = [];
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
    const stageEl = $("#test");
    const base = stageEl.getBoundingClientRect();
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
    const titleEl = $("#hero-title");
    const full = textRangeRect(titleEl, null);
    const sub = textRangeRect(titleEl, "哪一步") || full;
    const titleStyle = titleEl ? window.getComputedStyle(titleEl) : null;
    const lineH = titleStyle ? parseFloat(titleStyle.lineHeight) || 84 : 84;
    const winEls = $$(".sample-window");
    const wins = winEls.map(rel);
    const headers = winEls.map((el) => rel(el.querySelector(".window-head")));
    const winBox = rel($("#sample-windows"));
    const mobile = Boolean(window.matchMedia && window.matchMedia("(max-width: 767px)").matches);
    const w1 = wins[0];
    const w2 = wins[1];
    const w3 = wins[2];
    if (!w1 || !w2 || !w3) return null;
    const A = { x: w1.left, y: w1.top };
    const B = { x: w2.right, y: w2.top };
    const C = { x: w3.left, y: w3.bottom };
    const D = { x: w3.right, y: w3.bottom };
    const O = { x: (w1.right + w2.left) / 2, y: (w1.bottom + w3.top) / 2 };
    const gapX = w2.left - w1.right;
    const gapY = w3.top - w1.bottom;
    const formEl = $(".hero-form-wrap");
    const form = formEl ? rel(formEl) : null;
    const avoids = [];
    if (form) avoids.push(expandRect(form, 24));
    /* Sticky navigation sits above the stage (stage y=0 is the header bottom). */
    avoids.push({ left: -4000, top: -8000, right: base.width + 4000, bottom: 24 });
    if (sub) avoids.push(expandRect(sub, 10));
    return {
      stage: { left: 0, top: 0, right: base.width, bottom: base.height, width: base.width, height: base.height },
      base: { left: base.left, top: base.top },
      mobile: mobile,
      wins: wins,
      headers: headers,
      winBox: winBox,
      w1: w1,
      w2: w2,
      w3: w3,
      A: A,
      B: B,
      C: C,
      D: D,
      O: O,
      gapX: gapX,
      gapY: gapY,
      sub: sub,
      lineH: lineH,
      avoids: avoids,
      gridHeight: winBox ? winBox.height : w3.bottom - w1.top,
      canvas: { left: w1.left, top: w1.top, right: w2.right, bottom: w3.bottom },
      headH: mobile ? 28 : 36,
      R: mobile ? 9 : 16,
      scale: mobile ? 0.55 : 1,
      bow: mobile ? 0.06 : 0.12,
      divInit: O.x + (mobile ? 12 : 24),
      lowerInitTop: w3.top + gapY,
      topGrabX: w3.left + w3.width * 0.28,
    };
  }

  function demoFlight(from, to, p, bow) {
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    const len = Math.hypot(dx, dy) || 1;
    const nx = -dy / len;
    const ny = dx / len;
    const arc = Math.sin(Math.PI * p) * bow;
    return { x: from.x + dx * p + nx * arc, y: from.y + dy * p + ny * arc };
  }

  function demoFlightAngle(from, to, p, bow) {
    const a = demoFlight(from, to, Math.max(0, p - 0.01), bow);
    const b = demoFlight(from, to, Math.min(1, p + 0.01), bow);
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    if (Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6) return 0;
    let angle = (Math.atan2(dy, dx) * 180) / Math.PI + 135;
    while (angle > 180) angle -= 360;
    while (angle < -180) angle += 360;
    return angle;
  }

  function demoFlightRotation(from, to, p, bow, t, startT, endT) {
    const angle = demoFlightAngle(from, to, p, bow);
    const settle = easeInOut(clamp01((endT - t) / 90));
    const lift = easeInOut(clamp01((t - startT) / 70));
    return angle * settle * lift;
  }

  function demoTypedText(t, chunks) {
    let text = "";
    for (let i = 0; i < chunks.length; i += 1) {
      const chunk = chunks[i];
      const start = chunk[0];
      const word = chunk[1];
      const step = chunk[2] || 65;
      if (t < start) break;
      const count = Math.min(word.length, Math.floor((t - start) / step) + 1);
      text += word.slice(0, count);
      if (count < word.length) break;
    }
    return text;
  }

  function demoDividerAt(t, g) {
    if (t < 1420) return g.divInit;
    if (t < 1700) return lerp(g.divInit, g.O.x, easeTravel(segment(t, 1420, 1700)));
    return g.O.x;
  }

  function demoHalfGapAt(t, g) {
    if (t < 1700) return 0;
    if (t < 1810) return (g.gapX / 2) * easeSnap(segment(t, 1700, 1810));
    return g.gapX / 2;
  }

  function demoWindowsAt(t, g) {
    const headH = g.headH;
    const divX = demoDividerAt(t, g);
    const half = demoHalfGapAt(t, g);
    const edge = t >= 2120 ? "final" : "draft";

    /* N-01 小禾：从标题右沿经 A 拉出左上窗，右下角收至偏右 24 px 分界线。 */
    let n1;
    if (t < 1040) {
      n1 = { left: g.A.x, top: g.A.y, right: g.A.x, bottom: g.A.y, started: false, headReady: false, dragging: false };
    } else if (t < 1400) {
      const p = easeTravel(segment(t, 1040, 1400));
      const cur = demoFlight(g.A, { x: g.divInit, y: g.w1.bottom }, p, 0);
      n1 = {
        left: g.A.x,
        top: g.A.y,
        right: cur.x,
        bottom: cur.y,
        started: true,
        headReady: false,
        dragging: true,
      };
    } else {
      const right = t < 1420 ? g.divInit : divX - half;
      n1 = {
        left: g.w1.left,
        top: g.w1.top,
        right: right,
        bottom: g.w1.bottom,
        started: true,
        headReady: t >= 1400,
        dragging: t >= 1420 && t < 1810,
      };
    }
    n1.edge = edge;

    /* N-02 阿迅：向 B 拖出右上窗；1430 起夹住分界线向左回拖 24 px 至 O。 */
    let n2;
    if (t < 410) {
      n2 = { left: g.divInit, top: g.w1.bottom, right: g.divInit, bottom: g.w1.bottom, started: false, headReady: false, dragging: false };
    } else if (t < 780) {
      const p = easeTravel(segment(t, 410, 780));
      const cur = demoFlight({ x: g.divInit, y: g.w1.bottom }, g.B, p, 0);
      n2 = {
        left: g.divInit,
        top: cur.y,
        right: cur.x,
        bottom: g.w1.bottom,
        started: true,
        headReady: false,
        dragging: true,
      };
    } else {
      const left = t < 1420 ? g.divInit : divX + half;
      n2 = {
        left: left,
        top: g.w2.top,
        right: g.B.x,
        bottom: g.w1.bottom,
        started: true,
        headReady: t >= 780,
        dragging: t >= 1420 && t < 1810,
      };
    }
    n2.edge = edge;

    /* N-03 小岚：向 C 拖出下窗左半边，接过橙线拖右缘至 D（6 px 吸附），再上沿抬高 16 px。 */
    let n3;
    if (t < 460) {
      n3 = { left: g.w3.left, top: g.lowerInitTop, right: g.w3.left, bottom: g.w3.bottom, started: false, headReady: false, dragging: false };
    } else if (t < 820) {
      const p = easeTravel(segment(t, 460, 820));
      const cur = demoFlight({ x: g.O.x, y: g.lowerInitTop }, g.C, p, 0);
      n3 = {
        left: cur.x,
        top: g.lowerInitTop,
        right: g.O.x,
        bottom: cur.y,
        started: true,
        headReady: false,
        dragging: true,
      };
    } else if (t < 960) {
      n3 = { left: g.w3.left, top: g.lowerInitTop, right: g.O.x, bottom: g.w3.bottom, started: true, headReady: false, dragging: false };
    } else if (t < 1410) {
      const p = easeTravel(segment(t, 960, 1410));
      const right = lerp(g.O.x, g.w3.right - 6, p);
      n3 = { left: g.w3.left, top: g.lowerInitTop, right: right, bottom: g.w3.bottom, started: true, headReady: false, dragging: true };
    } else if (t < 1520) {
      const p = easeSnap(segment(t, 1410, 1520));
      const right = lerp(g.w3.right - 6, g.w3.right, p);
      n3 = { left: g.w3.left, top: g.lowerInitTop, right: right, bottom: g.w3.bottom, started: true, headReady: false, dragging: true };
    } else if (t < 1650) {
      n3 = { left: g.w3.left, top: g.lowerInitTop, right: g.w3.right, bottom: g.w3.bottom, started: true, headReady: true, dragging: false };
    } else if (t < 1760) {
      const p = easeSnap(segment(t, 1650, 1760));
      const top = lerp(g.lowerInitTop, g.w3.top, p);
      n3 = { left: g.w3.left, top: top, right: g.w3.right, bottom: g.w3.bottom, started: true, headReady: true, dragging: true };
    } else {
      n3 = { left: g.w3.left, top: g.w3.top, right: g.w3.right, bottom: g.w3.bottom, started: true, headReady: true, dragging: false };
    }
    n3.edge = edge;

    /* Window header typing (§3.2): user names stay ink; only the task is typed. */
    const task1 = demoTypedText(t, [[1500, "新建", 65], [1690, "笔记", 65]]);
    const task2 = demoTypedText(t, [[840, "连续", 65], [1050, "编辑", 65]]);
    const task3 = demoTypedText(t, [[2150, "保存后", 65], [2360, "重开", 65]]);
    const shiftP = easeTravel(segment(t, 2080, 2330));
    const taskShift = t < 2080 ? 6 : 6 * (1 - shiftP);
    n1.task = task1;
    n1.caret = n1.headReady && ((t >= 1500 && t < 2080) || (t >= 1400 && t < 1500));
    n1.taskShift = taskShift;
    n2.task = task2;
    n2.caret = n2.headReady && t >= 840 && t < 1380;
    n3.task = task3;
    n3.caret = n3.headReady && t >= 2150 && t < 2650;
    return { n1: n1, n2: n2, n3: n3 };
  }

  function demoGatherSlots(g) {
    const R = g.R;
    return {
      c1: { x: g.O.x - R * 0.707, y: g.O.y - R * 0.707 },
      c2: { x: g.O.x + R * 0.707, y: g.O.y - R * 0.707 },
      c3: { x: g.O.x, y: g.O.y + R },
    };
  }

  function demoGatherStarts(g) {
    const s = g.scale;
    return {
      c1: { x: g.O.x - 84 * s, y: g.O.y - 52 * s },
      c2: { x: g.O.x + 94 * s, y: g.O.y - 48 * s },
      c3: { x: g.O.x, y: g.O.y + 86 * s },
    };
  }

  function setTitleInk(progress) {
    const accent = $(".title-accent");
    if (accent) accent.style.setProperty("--ink", (clamp01(progress) * 100).toFixed(2) + "%");
  }

  function clearTitleInk() {
    const accent = $(".title-accent");
    if (accent) accent.style.removeProperty("--ink");
  }

  function demoTaskStart(rect, g) {
    return rect.left + (g.mobile ? 76 : 92);
  }

  function demoCharWidth(g) {
    return g.mobile ? 12 : 14;
  }

  function demoPointerAt(key, t, g, rects) {
    const headH = g.headH;
    const R = g.R;
    const charW = demoCharWidth(g);
    const slots = demoGatherSlots(g);
    const starts = demoGatherStarts(g);
    let x = g.O.x;
    let y = g.O.y;
    let rot = 0;
    let tool = "arrow";
    let phase = "hold";
    let visible = true;
    let fade = 1;

    if (key === "c1") {
      const sub = g.sub;
      const titleStart = sub ? { x: sub.left + 2, y: sub.bottom + 2 } : { x: g.w1.left, y: g.w1.top };
      const titleEnd = sub ? { x: sub.right + 2, y: sub.bottom - 2 } : titleStart;
      const headStart = { x: g.w1.left + (g.mobile ? 10 : 12), y: g.w1.top + headH - 2 };
      const headEnd = { x: g.w1.right - (g.mobile ? 10 : 12), y: g.w1.top + headH - 2 };
      const gestureStart = g.mobile ? headStart : titleStart;
      const gestureEnd = g.mobile ? headEnd : titleEnd;
      const n1 = rects.n1;
      const taskX = (text) => demoTaskStart(n1, g) + text.length * charW;
      const inner = g.mobile ? { x: g.w1.left + 18, y: g.w1.top + 70 } : { x: g.w1.left + 28, y: g.w1.top + 110 };
      const headMark = { x: g.w1.left + (g.mobile ? 30 : 42), y: g.w1.top + headH / 2 };

      if (t < 300) {
        const p = easeTravel(segment(t, 0, 280));
        const pos = demoFlight(starts.c1, slots.c1, p, 0);
        x = pos.x;
        y = pos.y;
        rot = demoFlightRotation(starts.c1, slots.c1, p, 0, t, 0, 280);
        phase = "gather";
      } else if (t < 460) {
        const p = easeTravel(segment(t, 300, 460));
        const bow = Math.hypot(gestureStart.x - slots.c1.x, gestureStart.y - slots.c1.y) * g.bow;
        const pos = demoFlight(slots.c1, gestureStart, p, bow);
        x = pos.x;
        y = pos.y;
        rot = demoFlightRotation(slots.c1, gestureStart, p, bow, t, 300, 460);
        phase = "fly";
      } else if (t < 540) {
        x = gestureStart.x;
        y = gestureStart.y;
      } else if (t < 920) {
        const p = easeDraw(segment(t, 540, 920));
        x = lerp(gestureStart.x, gestureEnd.x, p);
        y = lerp(gestureStart.y, gestureEnd.y, p);
        phase = "draw";
      } else if (t < 940) {
        x = gestureEnd.x;
        y = gestureEnd.y;
      } else if (t < 1040) {
        const p = easeTravel(segment(t, 940, 1040));
        const bow = Math.hypot(g.A.x - gestureEnd.x, g.A.y - gestureEnd.y) * g.bow;
        const pos = demoFlight(gestureEnd, g.A, p, bow);
        x = pos.x;
        y = pos.y;
        rot = demoFlightRotation(gestureEnd, g.A, p, bow, t, 940, 1040);
        phase = "fly";
      } else if (t < 1400) {
        const p = easeTravel(segment(t, 1040, 1400));
        const pos = demoFlight(g.A, { x: g.divInit, y: g.w1.bottom }, p, 0);
        x = pos.x;
        y = pos.y;
        phase = "drag";
      } else if (t < 1500) {
        const from = { x: g.divInit, y: g.w1.bottom };
        const to = { x: demoTaskStart(n1, g), y: n1.top + headH / 2 };
        const p = easeTravel(segment(t, 1400, 1500));
        const bow = Math.hypot(to.x - from.x, to.y - from.y) * g.bow;
        const pos = demoFlight(from, to, p, bow);
        x = pos.x;
        y = pos.y;
        rot = demoFlightRotation(from, to, p, bow, t, 1400, 1500);
        phase = "fly";
      } else if (t < 2080) {
        const text = demoTypedText(t, [[1500, "新建", 65], [1690, "笔记", 65]]);
        x = taskX(text) + 1;
        y = n1.top + headH / 2;
        tool = "ibeam";
      } else if (t < 2330) {
        const text = "新建笔记";
        const p = easeTravel(segment(t, 2080, 2330));
        const from = { x: taskX(text) + 1, y: n1.top + headH / 2 };
        const to = { x: demoTaskStart(n1, g) + text.length * charW * 0.72, y: n1.top + headH / 2 };
        /* p is already easeTravel()-eased; match the task's translateY curve. */
        const shift = 6 * (1 - p);
        x = lerp(from.x, to.x, p);
        y = lerp(from.y, to.y, p) + shift;
        phase = "drag";
      } else if (t < 2380) {
        x = demoTaskStart(n1, g) + 4 * charW * 0.72;
        y = n1.top + headH / 2;
      } else if (t < 2650) {
        const from = { x: demoTaskStart(n1, g) + 4 * charW * 0.72, y: n1.top + headH / 2 };
        const p = easeTravel(segment(t, 2380, 2640));
        const bow = Math.hypot(inner.x - from.x, inner.y - from.y) * g.bow;
        const pos = demoFlight(from, inner, p, bow);
        x = pos.x;
        y = pos.y;
        rot = t < 2640 ? demoFlightRotation(from, inner, p, bow, t, 2380, 2640) : 0;
        phase = t < 2640 ? "fly" : "hold";
      } else if (t < 2980) {
        const to = { x: g.O.x - R, y: g.O.y };
        const p = easeTravel(segment(t, 2650, 2850));
        const bow = Math.hypot(to.x - inner.x, to.y - inner.y) * g.bow;
        const pos = demoFlight(inner, to, p, bow);
        x = pos.x;
        y = pos.y;
        rot = t < 2850 ? demoFlightRotation(inner, to, p, bow, t, 2650, 2850) : 0;
        phase = t < 2850 ? "fly" : "hold";
      } else if (t < 3140) {
        const from = { x: g.O.x - R, y: g.O.y };
        const p = easeExit(segment(t, 2980, 3140));
        const bow = Math.hypot(headMark.x - from.x, headMark.y - from.y) * g.bow;
        const pos = demoFlight(from, headMark, p, bow);
        x = pos.x;
        y = pos.y;
        rot = demoFlightRotation(from, headMark, p, bow, t, 2980, 3140);
        phase = "exit";
      } else {
        x = headMark.x;
        y = headMark.y;
        visible = false;
      }
      if (t >= 430 && t < 940) tool = "pen";
      else if (t >= 1460 && t < 2080) tool = "ibeam";
      fade = t < 3080 ? 1 : 1 - segment(t, 3080, 3140);
      if (t >= 3140) visible = false;
    } else if (key === "c2") {
      const n2 = rects.n2;
      const midY = g.w1.top + (g.w1.bottom - g.w1.top) / 2;
      const task0 = demoTaskStart(n2, g);
      const headY = n2.top + headH / 2;
      const clickPt = { x: g.w2.left + g.w2.width * 0.55, y: g.w2.top + headH / 2 };
      const inner = g.mobile ? { x: g.w2.right - 18, y: g.w2.top + 70 } : { x: g.w2.right - 28, y: g.w2.top + 110 };
      const headMark = { x: g.w2.left + (g.mobile ? 30 : 42), y: g.w2.top + headH / 2 };
      const divPoint = { x: g.divInit, y: midY };

      if (t < 365) {
        const p = easeTravel(segment(t, 65, 340));
        const pos = demoFlight(starts.c2, slots.c2, p, 0);
        x = pos.x;
        y = pos.y;
        rot = demoFlightRotation(starts.c2, slots.c2, p, 0, t, 65, 340);
        phase = "gather";
      } else if (t < 410) {
        const to = { x: g.divInit, y: g.w1.bottom };
        const p = easeTravel(segment(t, 365, 410));
        const pos = demoFlight(slots.c2, to, p, 0);
        x = pos.x;
        y = pos.y;
        phase = "fly";
      } else if (t < 780) {
        const p = easeTravel(segment(t, 410, 780));
        const pos = demoFlight({ x: g.divInit, y: g.w1.bottom }, g.B, p, 0);
        x = pos.x;
        y = pos.y;
        phase = "drag";
      } else if (t < 840) {
        const from = g.B;
        const to = { x: task0, y: g.w2.top + headH / 2 };
        const p = easeTravel(segment(t, 780, 840));
        const bow = 8;
        const pos = demoFlight(from, to, p, bow);
        x = pos.x;
        y = pos.y;
        rot = demoFlightRotation(from, to, p, bow, t, 780, 840);
        phase = "fly";
      } else if (t < 1230) {
        const text = demoTypedText(t, [[840, "连续", 65], [1050, "编辑", 65]]);
        x = task0 + text.length * charW + 1;
        y = headY;
        tool = "ibeam";
      } else if (t < 1400) {
        const from = { x: task0 + 4 * charW + 1, y: headY };
        const p = easeTravel(segment(t, 1230, 1400));
        const bow = Math.hypot(divPoint.x - from.x, divPoint.y - from.y) * g.bow;
        const pos = demoFlight(from, divPoint, p, bow);
        x = pos.x;
        y = pos.y;
        rot = demoFlightRotation(from, divPoint, p, bow, t, 1230, 1400);
        tool = "ibeam";
        phase = "fly";
      } else if (t < 1810) {
        x = demoDividerAt(t, g);
        y = midY;
        tool = "cross";
        phase = "drag";
      } else if (t < 1840) {
        x = g.O.x;
        y = midY;
        tool = "cross";
      } else if (t < 2060) {
        const from = { x: g.O.x, y: midY };
        const p = easeTravel(segment(t, 1840, 2000));
        const bow = Math.hypot(clickPt.x - from.x, clickPt.y - from.y) * g.bow;
        const pos = demoFlight(from, clickPt, p, bow);
        x = pos.x;
        y = pos.y;
        rot = t < 2000 ? demoFlightRotation(from, clickPt, p, bow, t, 1840, 2000) : 0;
        phase = t < 2000 ? "fly" : "hold";
      } else if (t < 2220) {
        x = clickPt.x;
        y = clickPt.y;
      } else if (t < 2650) {
        const from = clickPt;
        const p = easeTravel(segment(t, 2220, 2600));
        const bow = Math.hypot(inner.x - from.x, inner.y - from.y) * g.bow;
        const pos = demoFlight(from, inner, p, bow);
        x = pos.x;
        y = pos.y;
        rot = t < 2600 ? demoFlightRotation(from, inner, p, bow, t, 2220, 2600) : 0;
        phase = t < 2600 ? "fly" : "hold";
      } else if (t < 2980) {
        const from = inner;
        const to = { x: g.O.x + R, y: g.O.y };
        const p = easeTravel(segment(t, 2700, 2900));
        const bow = Math.hypot(to.x - from.x, to.y - from.y) * g.bow;
        const pos = demoFlight(from, to, p, bow);
        x = pos.x;
        y = pos.y;
        rot = t < 2900 ? demoFlightRotation(from, to, p, bow, t, 2700, 2900) : 0;
        phase = t < 2900 ? "fly" : "hold";
      } else if (t < 3170) {
        const from = { x: g.O.x + R, y: g.O.y };
        const p = easeExit(segment(t, 3040, 3170));
        const bow = Math.hypot(headMark.x - from.x, headMark.y - from.y) * g.bow;
        const pos = demoFlight(from, headMark, p, bow);
        x = pos.x;
        y = pos.y;
        rot = demoFlightRotation(from, headMark, p, bow, t, 3040, 3170);
        phase = "exit";
      } else {
        x = headMark.x;
        y = headMark.y;
        visible = false;
      }
      if (t >= 370 && t < 800) tool = "cross";
      else if (t >= 800 && t < 1340) tool = "ibeam";
      else if (t >= 1340 && t < 1830) tool = "cross";
      else tool = "arrow";
      fade = t < 3110 ? 1 : 1 - segment(t, 3110, 3170);
      if (t >= 3170) visible = false;
    } else {
      /* c3 小岚 */
      const n3 = rects.n3;
      const headY = n3.top + headH / 2;
      const bottomInner = { x: g.O.x, y: g.w3.bottom - 14 };
      const headMark = { x: g.w3.left + (g.mobile ? 30 : 42), y: g.w3.top + headH / 2 };
      const topGrab = { x: g.topGrabX, y: g.lowerInitTop };

      if (t < 425) {
        const p = easeTravel(segment(t, 125, 380));
        const pos = demoFlight(starts.c3, slots.c3, p, 0);
        x = pos.x;
        y = pos.y;
        rot = demoFlightRotation(starts.c3, slots.c3, p, 0, t, 125, 380);
        phase = "gather";
      } else if (t < 460) {
        const to = { x: g.O.x, y: g.lowerInitTop };
        const p = easeTravel(segment(t, 425, 460));
        const pos = demoFlight(slots.c3, to, p, 0);
        x = pos.x;
        y = pos.y;
        phase = "fly";
      } else if (t < 820) {
        const p = easeTravel(segment(t, 460, 820));
        const pos = demoFlight({ x: g.O.x, y: g.lowerInitTop }, g.C, p, 0);
        x = pos.x;
        y = pos.y;
        phase = "drag";
      } else if (t < 960) {
        const p = easeTravel(segment(t, 820, 960));
        const pos = demoFlight(g.C, { x: g.O.x, y: g.w3.bottom }, p, 0);
        x = pos.x;
        y = pos.y;
        phase = "drag";
      } else if (t < 1410) {
        const p = easeTravel(segment(t, 960, 1410));
        x = lerp(g.O.x, g.w3.right - 6, p);
        y = g.w3.bottom;
        phase = "drag";
      } else if (t < 1520) {
        const p = easeSnap(segment(t, 1410, 1520));
        x = lerp(g.w3.right - 6, g.w3.right, p);
        y = g.w3.bottom;
        phase = "drag";
      } else if (t < 1650) {
        const p = easeTravel(segment(t, 1520, 1650));
        const bow = Math.hypot(topGrab.x - g.D.x, topGrab.y - g.D.y) * g.bow;
        const pos = demoFlight(g.D, topGrab, p, bow);
        x = pos.x;
        y = pos.y;
        rot = demoFlightRotation(g.D, topGrab, p, bow, t, 1520, 1650);
        phase = "fly";
      } else if (t < 1760) {
        const p = easeSnap(segment(t, 1650, 1760));
        x = g.topGrabX;
        y = lerp(g.lowerInitTop, g.w3.top, p);
        phase = "drag";
      } else if (t < 1800) {
        x = g.topGrabX;
        y = g.w3.top;
      } else if (t < 2150) {
        const from = { x: g.topGrabX, y: g.w3.top };
        const to = { x: demoTaskStart(n3, g), y: headY };
        const p = easeTravel(segment(t, 1800, 1940));
        const bow = Math.hypot(to.x - from.x, to.y - from.y) * g.bow;
        const pos = demoFlight(from, to, p, bow);
        x = pos.x;
        y = pos.y;
        rot = t < 1940 ? demoFlightRotation(from, to, p, bow, t, 1800, 1940) : 0;
        phase = t < 1940 ? "fly" : "hold";
      } else if (t < 2650) {
        const text = demoTypedText(t, [[2150, "保存后", 65], [2360, "重开", 65]]);
        x = demoTaskStart(n3, g) + text.length * charW + 1;
        y = headY;
        tool = "ibeam";
      } else if (t < 2700) {
        const from = { x: demoTaskStart(n3, g) + 5 * charW + 1, y: headY };
        const p = easeTravel(segment(t, 2650, 2700));
        const pos = demoFlight(from, bottomInner, p, 0);
        x = pos.x;
        y = pos.y;
        phase = "fly";
      } else if (t < 2980) {
        const to = { x: g.O.x, y: g.O.y + R };
        const p = easeTravel(segment(t, 2750, 2950));
        const bow = Math.hypot(to.x - bottomInner.x, to.y - bottomInner.y) * g.bow;
        const pos = demoFlight(bottomInner, to, p, bow);
        x = pos.x;
        y = pos.y;
        rot = t < 2950 ? demoFlightRotation(bottomInner, to, p, bow, t, 2750, 2950) : 0;
        phase = t < 2950 ? "fly" : "hold";
      } else if (t < 3200) {
        const from = { x: g.O.x, y: g.O.y + R };
        const p = easeExit(segment(t, 3100, 3200));
        const bow = Math.hypot(headMark.x - from.x, headMark.y - from.y) * g.bow;
        const pos = demoFlight(from, headMark, p, bow);
        x = pos.x;
        y = pos.y;
        rot = demoFlightRotation(from, headMark, p, bow, t, 3100, 3200);
        phase = "exit";
      } else {
        x = headMark.x;
        y = headMark.y;
        visible = false;
      }
      if (t >= 1840 && t < 2660) tool = "ibeam";
      fade = t < 3140 ? 1 : 1 - segment(t, 3140, 3200);
      if (t >= 3200) visible = false;
    }

    const fan = t < 430 || (t >= 2650 && t < 2980);
    return {
      x: x,
      y: y,
      rotation: rot,
      tool: tool,
      phase: phase,
      visible: visible,
      opacity: visible ? fade : 0,
      fan: fan,
    };
  }

  function demoPointerPositionOnly(key, t, g) {
    const rects = demoWindowsAt(t, g);
    return demoPointerAt(key, t, g, rects);
  }

  function demoTailsFor(key, t, g) {
    const bounds = g.mobile ? g.canvas : g.stage;
    const maxLen = g.mobile ? 32 : 64;
    const span = 140;
    const points = [];
    for (let i = 0; i <= 6; i += 1) {
      const ti = Math.max(0, t - span + (span * i) / 6);
      const st = demoPointerPositionOnly(key, ti, g);
      points.push({ t: ti, x: st.x, y: st.y, visible: st.visible });
    }
    const tailFade = (() => {
      const now = demoPointerPositionOnly(key, t, g);
      const recent = points[points.length - 1];
      const prev = points[points.length - 2];
      if (!now.visible) return 0;
      if (Math.hypot(recent.x - prev.x, recent.y - prev.y) > 0.35) return 1;
      /* Stopped: fade out over 120 ms from the last real movement. */
      for (let i = points.length - 2; i >= 0; i -= 1) {
        if (Math.hypot(points[i].x - now.x, points[i].y - now.y) > 2) {
          const stopAge = Math.max(0, t - points[i].t);
          return clamp01(1 - stopAge / 120);
        }
      }
      return 0;
    })();
    if (tailFade <= 0.01 || !points[points.length - 1].visible) return { segments: [], tailFade: 0 };
    /* Clamp to maxLen measured backwards from the arrow end. */
    let acc = 0;
    const kept = [points[points.length - 1]];
    for (let i = points.length - 2; i >= 0; i -= 1) {
      const a = kept[0];
      const b = points[i];
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      if (d < 0.01) {
        kept.unshift(b);
        continue;
      }
      if (acc + d > maxLen) {
        const remain = maxLen - acc;
        const frac = remain / d;
        kept.unshift({ t: b.t, x: a.x + (b.x - a.x) * frac, y: a.y + (b.y - a.y) * frac });
        acc = maxLen;
        break;
      }
      acc += d;
      kept.unshift(b);
    }
    const segments = [];
    let total = 0;
    for (let i = 1; i < kept.length; i += 1) {
      total += Math.hypot(kept[i].x - kept[i - 1].x, kept[i].y - kept[i - 1].y);
    }
    if (total < 1.5) return { segments: [], tailFade: 0 };
    let walked = 0;
    for (let i = 1; i < kept.length; i += 1) {
      const a = kept[i - 1];
      const b = kept[i];
      const d = Math.hypot(b.x - a.x, b.y - a.y);
      if (d < 0.2) continue;
      walked += d;
      const ratio = walked / total;
      segments.push({
        x1: a.x,
        y1: a.y,
        x2: b.x,
        y2: b.y,
        width: 0.6 + 2.4 * ratio,
        opacity: 0.36 * ratio * tailFade,
      });
    }
    return { segments: segments, tailFade: tailFade };
  }

  function computeDemoTagFlip(el, key, state, point, allStates, g) {
    const tag = el.querySelector(".ptr-tag");
    if (!tag) return;
    if (state.fan) {
      if (key === "c1") el.classList.add("flip-x", "flip-y");
      else if (key === "c2") {
        el.classList.remove("flip-x");
        el.classList.add("flip-y");
      } else {
        el.classList.remove("flip-x", "flip-y");
      }
      return;
    }
    const tagW = tag.offsetWidth || 52;
    const tagH = tag.offsetHeight || 24;
    const bounds = g.mobile ? g.canvas : g.stage;
    const avoids = g.avoids.slice();
    /* Avoid other demo pointers by 24 px. */
    Object.keys(allStates).forEach((other) => {
      if (other === key) return;
      const s = allStates[other];
      if (!s || !s.visible) return;
      avoids.push({ left: s.x - 24, top: s.y - 24, right: s.x + 24, bottom: s.y + 24 });
    });
    /* Keep 24 px clear of the visitor's real pointer while decorating. */
    if (state.visitorPointer && g.base) {
      const vx = state.visitorPointer.x - g.base.left;
      const vy = state.visitorPointer.y - g.base.top;
      avoids.push({ left: vx - 24, top: vy - 24, right: vx + 24, bottom: vy + 24 });
    }
    const candidates = [
      { fx: false, fy: false, left: point.x + 14, top: point.y + 16 },
      { fx: true, fy: false, left: point.x + 4 - tagW, top: point.y + 16 },
      { fx: false, fy: true, left: point.x + 14, top: point.y - 4 - tagH },
      { fx: true, fy: true, left: point.x + 4 - tagW, top: point.y - 4 - tagH },
    ];
    let chosen = null;
    for (let i = 0; i < candidates.length; i += 1) {
      const c = candidates[i];
      const box = { left: c.left, top: c.top, right: c.left + tagW, bottom: c.top + tagH };
      const inside = box.left >= bounds.left && box.top >= bounds.top && box.right <= bounds.right && box.bottom <= bounds.bottom;
      if (!inside) continue;
      if (avoids.some((a) => rectsIntersect(box, a))) continue;
      chosen = c;
      break;
    }
    if (!chosen) {
      /* Fall back to the candidate with the least out-of-bounds/overlap. */
      let bestScore = Infinity;
      candidates.forEach((c) => {
        const box = { left: c.left, top: c.top, right: c.left + tagW, bottom: c.top + tagH };
        let score = 0;
        if (box.left < bounds.left) score += bounds.left - box.left;
        if (box.right > bounds.right) score += box.right - bounds.right;
        if (box.top < bounds.top) score += bounds.top - box.top;
        if (box.bottom > bounds.bottom) score += box.bottom - bounds.bottom;
        avoids.forEach((a) => {
          if (rectsIntersect(box, a)) score += 8;
        });
        if (score < bestScore) {
          bestScore = score;
          chosen = c;
        }
      });
    }
    el.classList.toggle("flip-x", Boolean(chosen && chosen.fx));
    el.classList.toggle("flip-y", Boolean(chosen && chosen.fy));
  }

  function placeDemoNode(node, rect, opacity, extra) {
    if (!node) return;
    if (!rect || (extra && extra.hidden)) {
      node.hidden = true;
      return;
    }
    node.hidden = false;
    node.style.left = rect.left.toFixed(2) + "px";
    node.style.top = rect.top.toFixed(2) + "px";
    node.style.width = Math.max(0, rect.width).toFixed(2) + "px";
    node.style.height = Math.max(0, rect.height).toFixed(2) + "px";
    node.style.opacity = opacity === undefined ? "1" : String(opacity);
  }

  function demoBoxAround(rect, pad) {
    return {
      left: rect.left - pad,
      top: rect.top - pad,
      width: rect.width + pad * 2,
      height: rect.height + pad * 2,
    };
  }

  function spawnDemoRing(layer, point, userKey) {
    if (!layer) return;
    const ring = document.createElement("div");
    ring.className = "demo-click-ring";
    ring.dataset.user = userKey;
    ring.style.left = point.x.toFixed(2) + "px";
    ring.style.top = point.y.toFixed(2) + "px";
    layer.append(ring);
    requestAnimationFrame(() => ring.classList.add("is-ringing"));
    window.setTimeout(() => {
      if (ring.parentNode) ring.parentNode.removeChild(ring);
    }, 340);
  }

  function applyDemoFrame(t) {
    const els = state.demoEls;
    if (!els) return;
    const g = state.demo.geo || (state.demo.geo = measureDemoGeometry());
    if (!g) return;
    const heroDemo = $("#hero-demo");
    if (heroDemo) heroDemo.dataset.demoTime = String(Math.round(t));
    const rects = demoWindowsAt(t, g);
    const mobile = g.mobile;
    const headH = g.headH;

    /* Windows: absolute build geometry, header reveal, typed task, edge state. */
    const windowEls = $$(".sample-window");
    const keys = ["n1", "n2", "n3"];
    windowEls.forEach((win, index) => {
      const r = rects[keys[index]];
      if (!r) return;
      win.dataset.buildStarted = r.started ? "true" : "false";
      win.dataset.buildEdge = r.edge;
      win.classList.toggle("is-dragging", Boolean(r.dragging));
      win.classList.toggle("head-ready", Boolean(r.headReady));
      win.style.left = (r.left - g.winBox.left).toFixed(2) + "px";
      win.style.top = (r.top - g.winBox.top).toFixed(2) + "px";
      win.style.width = Math.max(0, r.right - r.left).toFixed(2) + "px";
      win.style.height = Math.max(0, r.bottom - r.top).toFixed(2) + "px";
      const taskEl = win.querySelector(".window-task");
      if (taskEl) {
        if (taskEl.textContent !== r.task) taskEl.textContent = r.task;
        taskEl.dataset.empty = r.task ? "false" : "true";
        taskEl.style.transform = r.taskShift ? "translateY(" + r.taskShift.toFixed(2) + "px)" : "";
      }
      let caret = win.querySelector(".task-caret");
      if (!caret && r.caret && taskEl) {
        caret = document.createElement("span");
        caret.className = "task-caret";
        caret.setAttribute("aria-hidden", "true");
        taskEl.after(caret);
      }
      if (caret) caret.hidden = !r.caret;
    });

    /* Title ink (desktop) is drawn by 小禾's pen; mobile title is final at frame 0. */
    if (mobile) {
      setTitleInk(1);
    } else {
      setTitleInk(t >= 540 ? easeDraw(segment(t, 540, 920)) : 0);
    }

    /* Pointers + tails. */
    const states = {};
    ["c1", "c2", "c3"].forEach((key) => {
      states[key] = demoPointerAt(key, t, g, rects);
    });
    ["c1", "c2", "c3"].forEach((key) => {
      const el = els.pointers[key];
      if (!el) return;
      const st = states[key];
      el.hidden = !st.visible;
      el.style.transform = "translate(" + st.x.toFixed(2) + "px, " + st.y.toFixed(2) + "px)";
      el.style.opacity = String(st.opacity);
      el.dataset.tool = st.tool;
      el.classList.toggle("is-collapsing", t >= (key === "c1" ? 3080 : key === "c2" ? 3110 : 3140));
      const arrow = el.querySelector(".ptr-arrow");
      if (arrow) arrow.style.transform = "rotate(" + st.rotation.toFixed(2) + "deg)";
      if (st.visible) computeDemoTagFlip(el, key, st, st, states, g);
      const tailInfo = st.visible ? demoTailsFor(key, t, g) : { segments: [] };
      const paths = els.tailPaths[key] || [];
      for (let i = 0; i < 6; i += 1) {
        const node = paths[i];
        if (!node) continue;
        const seg = tailInfo.segments[i];
        if (!seg || seg.opacity <= 0.005) {
          node.style.display = "none";
          continue;
        }
        node.style.display = "";
        node.setAttribute(
          "d",
          "M" + seg.x1.toFixed(2) + " " + seg.y1.toFixed(2) + " L" + seg.x2.toFixed(2) + " " + seg.y2.toFixed(2)
        );
        node.setAttribute("stroke-width", seg.width.toFixed(2));
        node.setAttribute("stroke-opacity", seg.opacity.toFixed(3));
      }
    });

    /* Origin circle: gathered twice around O (diameter 32 desktop, scaled mobile). */
    const ringR = g.R;
    const ringAlpha =
      t < 520
        ? Math.min(segment(t, 0, 100), 1 - segment(t, 380, 520))
        : t >= 2650 && t < 3000
          ? Math.min(segment(t, 2650, 2720), 1 - segment(t, 2880, 3000))
          : 0;
    if (els.originRing) {
      els.originRing.hidden = ringAlpha <= 0.01;
      els.originRing.style.left = (g.O.x - ringR).toFixed(2) + "px";
      els.originRing.style.top = (g.O.y - ringR).toFixed(2) + "px";
      els.originRing.style.width = (ringR * 2).toFixed(2) + "px";
      els.originRing.style.height = (ringR * 2).toFixed(2) + "px";
      els.originRing.style.opacity = String(ringAlpha);
    }

    /* Selection: title "哪一步" (desktop) or left window head (mobile). */
    if (els.selection) {
      let sel = null;
      if (mobile) {
        if (t >= 440 && t < 1400) {
          const p = easeDraw(segment(t, 440, 580));
          const fade = 1 - segment(t, 1340, 1400);
          const box = {
            left: g.w1.left,
            top: g.w1.top,
            width: (g.w1.right - g.w1.left) * p,
            height: headH,
          };
          sel = { box: box, opacity: fade };
        }
      } else if (g.sub && t >= 440 && t < 940) {
        const p = easeDraw(segment(t, 440, 580));
        const fade = 1 - segment(t, 900, 940);
        const glyph = {
          left: g.sub.left,
          top: g.sub.cy - g.lineH / 2,
          width: g.sub.width,
          height: g.lineH,
        };
        const base = demoBoxAround(glyph, 5);
        sel = { box: { left: base.left, top: base.top, width: base.width * p, height: base.height }, opacity: fade };
      }
      if (sel) {
        placeDemoNode(els.selection, sel.box, sel.opacity);
        $$(".sel-handle", els.selection).forEach((h) => {
          h.style.opacity = sel.box.width >= (g.sub ? g.sub.width + 9 : 100) * 0.98 ? "1" : "0";
        });
      } else {
        els.selection.hidden = true;
      }
    }

    /* Mobile head underline (desktop uses the real title ink). */
    if (mobile) {
      if (!els.mobileStroke) {
        const svg = svgEl("svg", { class: "demo-underlinestroke", "aria-hidden": "true" });
        svg.style.left = "0";
        svg.style.top = "0";
        svg.style.width = "1px";
        svg.style.height = "1px";
        svg.setAttribute("overflow", "visible");
        const path = svgEl("path", { d: "", pathLength: "1" });
        path.style.stroke = "var(--user-c1)";
        path.style.strokeWidth = "3";
        path.style.strokeDasharray = "1";
        svg.append(path);
        els.layer.append(svg);
        els.mobileStroke = { svg: svg, path: path };
      }
      const show = t >= 540 && t < 1400;
      els.mobileStroke.svg.hidden = !show;
      if (show) {
        const p = easeDraw(segment(t, 540, 920));
        const y = g.w1.top + headH - 2;
        const x1 = g.w1.left + 10;
        const x2 = g.w1.right - 10;
        els.mobileStroke.path.setAttribute(
          "d",
          "M" + x1.toFixed(2) + " " + y.toFixed(2) + " L" + (x1 + (x2 - x1) * p).toFixed(2) + " " + (y - 4 * p).toFixed(2)
        );
        els.mobileStroke.path.style.opacity = String(1 - segment(t, 1340, 1400));
      }
    } else if (els.mobileStroke) {
      els.mobileStroke.svg.hidden = true;
    }

    /* Orange right edge guide from N-02 down to D. */
    const guideAlpha = Math.min(segment(t, 780, 820), 1 - segment(t, 980, 1060));
    placeDemoNode(
      els.guideOrange,
      { left: g.B.x, top: g.w1.bottom, width: 0, height: Math.max(0, g.D.y - g.w1.bottom) },
      guideAlpha * 0.85,
      { hidden: guideAlpha <= 0.01 }
    );

    /* Alignment / ruler / spacing guides (only around landings). */
    const alignVAlpha = Math.min(segment(t, 1510, 1560), 1 - segment(t, 1700, 1800));
    placeDemoNode(
      els.alignV,
      { left: g.D.x, top: g.w1.top - 12, width: 0, height: g.D.y - g.w1.top + 24 },
      alignVAlpha,
      { hidden: alignVAlpha <= 0.01 }
    );
    const crossAlpha = Math.min(segment(t, 1400, 1460), 1 - segment(t, 2040, 2140));
    placeDemoNode(
      els.rulerH,
      { left: g.O.x - 64, top: g.O.y - 9, width: 128, height: 9 },
      crossAlpha,
      { hidden: crossAlpha <= 0.01 }
    );
    placeDemoNode(
      els.rulerV,
      { left: g.O.x - 9, top: g.O.y - 64, width: 9, height: 128 },
      crossAlpha,
      { hidden: crossAlpha <= 0.01 }
    );
    const spacingAlpha = Math.min(segment(t, 1810, 1850), 1 - segment(t, 2020, 2120));
    placeDemoNode(
      els.spacingX,
      { left: g.w1.right, top: g.w1.top + 54, width: g.gapX, height: 0 },
      spacingAlpha,
      { hidden: spacingAlpha <= 0.01 }
    );
    placeDemoNode(
      els.spacingY,
      { left: g.w3.left + 40, top: g.w1.bottom, width: 0, height: g.gapY },
      spacingAlpha,
      { hidden: spacingAlpha <= 0.01 }
    );
    const spacingLabel = "间距 " + Math.round(g.gapX);
    if (els.hintSpacingX) {
      const show = !mobile && spacingAlpha > 0.05;
      els.hintSpacingX.hidden = !show;
      if (show) {
        els.hintSpacingX.textContent = spacingLabel;
        els.hintSpacingX.style.left = (g.O.x - 28).toFixed(2) + "px";
        els.hintSpacingX.style.top = (g.w1.top + 28).toFixed(2) + "px";
        els.hintSpacingX.style.opacity = String(spacingAlpha);
      }
    }
    if (els.hintSpacingY) {
      const show = !mobile && spacingAlpha > 0.05;
      els.hintSpacingY.hidden = !show;
      if (show) {
        els.hintSpacingY.textContent = "间距 " + Math.round(g.gapY);
        els.hintSpacingY.style.left = (g.w3.left + 56).toFixed(2) + "px";
        els.hintSpacingY.style.top = (g.O.y - 13).toFixed(2) + "px";
        els.hintSpacingY.style.opacity = String(spacingAlpha);
      }
    }

    /* Divider handle while 阿迅 holds and drags the upper divider. */
    const divAlpha = Math.min(segment(t, 1400, 1430), 1 - segment(t, 1810, 1870));
    if (divAlpha > 0.01) {
      const midY = g.w1.top + (g.w1.bottom - g.w1.top) / 2;
      placeDemoNode(els.dividerHandle, { left: demoDividerAt(t, g), top: midY, width: 0, height: 0 }, divAlpha);
    } else {
      els.dividerHandle.hidden = true;
    }

    /* Size box around the right upper window (1810–2120, removed by 阿迅). */
    const dimAlpha = Math.min(segment(t, 1810, 1850), 1 - segment(t, 2120, 2220));
    if (dimAlpha > 0.01) {
      placeDemoNode(els.dimBox, { left: g.w2.left, top: g.w2.top, width: g.w2.width, height: g.w2.height }, dimAlpha);
      if (els.hintSize) {
        const show = !mobile && dimAlpha > 0.1;
        els.hintSize.hidden = !show;
        if (show) {
          els.hintSize.textContent = Math.round(g.w2.width) + " × " + Math.round(g.w2.height);
          els.hintSize.style.left = g.w2.left.toFixed(2) + "px";
          els.hintSize.style.top = Math.max(4, g.w2.top - 30).toFixed(2) + "px";
          els.hintSize.style.opacity = String(dimAlpha);
        }
      }
    } else {
      els.dimBox.hidden = true;
      if (els.hintSize) els.hintSize.hidden = true;
    }

    /* Shared baseline guide while 小禾 settles the left task name. */
    const baseAlpha = Math.min(segment(t, 2240, 2280), 1 - segment(t, 2420, 2520));
    placeDemoNode(
      els.baseline,
      { left: g.w1.left - 12, top: g.w1.top + headH / 2 + 7, width: g.w2.right - g.w1.left + 24, height: 0 },
      baseAlpha,
      { hidden: baseAlpha <= 0.01 }
    );

    /* One-shot rings on release / click. */
    const ringEvents = [
      { key: "c1-n1", at: 1400, user: "c1", point: { x: g.divInit, y: g.w1.bottom } },
      { key: "c1-base", at: 2330, user: "c1", point: { x: demoTaskStart(g.w1, g) + 40, y: g.w1.top + headH / 2 } },
      { key: "c2-n2", at: 780, user: "c2", point: g.B },
      { key: "c2-divider", at: 1810, user: "c2", point: { x: g.O.x, y: g.w1.top + (g.w1.bottom - g.w1.top) / 2 } },
      { key: "c2-head", at: 2060, user: "c2", point: { x: g.w2.left + g.w2.width * 0.55, y: g.w2.top + headH / 2 } },
      { key: "c3-right", at: 1520, user: "c3", point: g.D },
      { key: "c3-lift", at: 1760, user: "c3", point: { x: g.topGrabX, y: g.w3.top } },
    ];
    state.demo.fired = state.demo.fired || {};
    ringEvents.forEach((ev) => {
      if (state.demo.fired[ev.key] || t < ev.at) return;
      state.demo.fired[ev.key] = true;
      spawnDemoRing(els.layer, ev.point, ev.user);
    });
  }

  function resetDemoElements() {
    const els = state.demoEls;
    if (!els) return;
    if (els.layer) {
      $$(".demo-click-ring", els.layer).forEach((node) => node.remove());
    }
    ["c1", "c2", "c3"].forEach((key) => {
      const el = els.pointers[key];
      if (el) {
        el.hidden = true;
        el.classList.remove("flip-x", "flip-y", "is-collapsing");
        el.style.opacity = "";
        el.style.transform = "";
      }
      (els.tailPaths[key] || []).forEach((node) => {
        node.style.display = "none";
      });
    });
    [
      els.originRing,
      els.selection,
      els.dimBox,
      els.guideOrange,
      els.alignV,
      els.alignH,
      els.rulerV,
      els.rulerH,
      els.spacingX,
      els.spacingY,
      els.hintSpacingX,
      els.hintSpacingY,
      els.hintSize,
      els.baseline,
      els.dividerHandle,
    ].forEach((node) => {
      if (node) node.hidden = true;
    });
    if (els.mobileStroke) els.mobileStroke.svg.hidden = true;
    clearTitleInk();
  }

  /* Clear per-frame inline geometry so the CSS grid can lay the three windows
     out again (build prepare, finish and mid-build resize all reuse this). */
  function resetDemoWindowGeometry() {
    $$(".sample-window").forEach((win) => {
      win.style.left = "";
      win.style.top = "";
      win.style.width = "";
      win.style.height = "";
      win.style.transform = "";
    });
  }

  function setWindowsBuiltFinal() {
    const heroDemo = $("#hero-demo");
    if (heroDemo) heroDemo.classList.remove("demo-building");
    const winsEl = $("#sample-windows");
    if (winsEl) winsEl.style.height = "";
    resetDemoWindowGeometry();
    $$(".sample-window").forEach((win) => {
      win.dataset.built = "true";
      win.dataset.buildStarted = "true";
      win.dataset.buildEdge = "final";
      win.classList.remove("is-dragging");
      win.classList.add("head-ready");
      const taskEl = win.querySelector(".window-task");
      if (taskEl) {
        taskEl.textContent = win.dataset.task || taskEl.textContent || "";
        taskEl.dataset.empty = taskEl.textContent ? "false" : "true";
        taskEl.style.transform = "";
      }
      $$(".task-caret", win).forEach((node) => node.remove());
      const canvas = win.querySelector(".frame-canvas");
      if (canvas) canvas.style.clipPath = "";
    });
    clearTitleInk();
  }

  function hideDemoLayer() {
    const layer = $("#tj-demo-layer");
    if (layer) layer.hidden = true;
    resetDemoElements();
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
    const demoRoot = $("#hero-demo");
    if (demoRoot) demoRoot.dataset.demoState = "sample";
    updateSampleStatusUi();
  }

  function prepareDemoWindows() {
    // Replaying the build starts from empty geometry: no sample frames, landing
    // points, step text or completed feedback may remain.
    state.sampleTime = 0;
    state.sampleShowingStill = false;
    state.sampleFrameSizes = {};
    state.sampleTagSizes = {};
    state.samplePointerSizes = {};
    state.sampleMetricsMobile = null;
    const heroDemo = $("#hero-demo");
    if (heroDemo) heroDemo.dataset.demoTime = "0";
    state.demo.fired = {};
    resetDemoWindowGeometry();
    $$(".sample-window").forEach((win) => {
      win.dataset.built = "false";
      win.dataset.buildStarted = "false";
      win.dataset.mobileActive = win.dataset.caseId === "N-03" ? "true" : "false";
      delete win.dataset.buildEdge;
      win.classList.remove("is-dragging", "head-ready");
      delete win.dataset.step;
      delete win.dataset.snapshot;
      delete win.dataset.cropMode;
      delete win.dataset.cropRegion;
      delete win.dataset.cropViewport;
      delete win.dataset.cropFrame;
      delete win.dataset.cropStage;
      delete win.dataset.cropLocked;
      delete win.dataset.cropTransition;
      delete win.dataset.cropTransitionMs;
      delete win.dataset.cropTransitionSpan;
      delete win.dataset.cropZoom;
      delete win.dataset.viewport;
      const taskEl = win.querySelector(".window-task");
      if (taskEl) {
        taskEl.textContent = "";
        taskEl.dataset.empty = "true";
        taskEl.style.transform = "";
      }
      $$(".task-caret", win).forEach((node) => node.remove());
      const canvas = win.querySelector(".frame-canvas");
      if (canvas) {
        canvas.style.clipPath = "";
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
    $$(".mobile-thumb").forEach((item) => {
      item.setAttribute("aria-selected", item.dataset.caseId === "N-03" ? "true" : "false");
    });
    $$("[data-thumb-img]").forEach((img) => img.removeAttribute("src"));
    resetSampleRuntime();
    updateScrub(0);
    setTitleInk(0);
  }

  function cancelDemo() {
    if (state.demo.raf) {
      cancelAnimationFrame(state.demo.raf);
      state.demo.raf = 0;
    }
    state.demo.running = false;
    state.demo.hiddenPaused = false;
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
    const heroDemo = $("#hero-demo");
    if (heroDemo) heroDemo.classList.remove("demo-building");
    setModeDemo();
    prepareDemoWindows();
    if (prefersReducedMotion()) {
      state.demo.skipped = true;
      finishDemo(false);
      return;
    }
    const layer = $("#tj-demo-layer");
    if (layer) {
      layer.hidden = false;
      $$(".demo-click-ring", layer).forEach((node) => node.remove());
    }
    const g = measureDemoGeometry();
    state.demo.geo = g;
    if (!g) {
      state.demo.skipped = true;
      finishDemo(false);
      return;
    }
    const winsEl = $("#sample-windows");
    if (winsEl) winsEl.style.height = g.gridHeight.toFixed(2) + "px";
    if (heroDemo) heroDemo.classList.add("demo-building");
    state.demo.running = true;
    state.demo.start = performance.now();
    state.demo.fired = {};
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
  /* Scroll narrative sections — §3.3 pointer relays                     */
  /* ------------------------------------------------------------------ */

  function makeSectionPointer(layer, userIndex, name, key) {
    const el = makePointer(userIndex, name);
    el.dataset.key = key || "c" + userIndex;
    addPointerTools(el, userIndex);
    el.classList.add("section-pointer");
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
      ctrl.pointers.c1 = makeSectionPointer(layer, 1, "小禾", "c1");
      ctrl.pointers.c2 = makeSectionPointer(layer, 2, "阿迅", "c2");
      ctrl.pointers.c3 = makeSectionPointer(layer, 3, "小岚", "c3");
    }
    return ctrl;
  }

  function scrollRel(base) {
    return (el) => {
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
  }

  function measureScrollGeometry(ctrl) {
    const section = ctrl.section;
    const parent = ctrl.layer ? ctrl.layer.parentElement : section;
    const base = parent.getBoundingClientRect();
    const rel = scrollRel(base);
    if (ctrl.kind === "evidence") {
      const figs = $$(".evidence-figure", section);
      const signs = $$("[data-evidence-sign]", section);
      const closeMark = $("[data-close-mark]", section);
      return {
        width: base.width,
        height: base.height,
        mobile: window.matchMedia && window.matchMedia("(max-width: 767px)").matches,
        figs: figs.map(rel),
        crops: $$(".evidence-figure .evidence-crop", section).map(rel),
        rings: $$(".evidence-figure .diff-ring", section).map(rel),
        signs: signs.map(rel),
        closeMark: rel(closeMark),
        closeLine: rel(closeMark ? closeMark.querySelector(".close-line") : null),
      };
    }
    if (ctrl.kind === "fix") {
      return {
        width: base.width,
        height: base.height,
        mobile: window.matchMedia && window.matchMedia("(max-width: 767px)").matches,
        row: rel($("#p0-row", section)),
        tag: rel($("#evidence-tag", section)),
        fixTags: $$(".fix-tag", section).map(rel),
        cueStrong: rel($("[data-retest-cue] strong", section)),
        cue: rel($("[data-retest-cue]", section)),
      };
    }
    return {
      width: base.width,
      height: base.height,
      message: rel($("#schematic-message", section)),
      messageText: rel($("#schematic-message-text", section)),
      live: rel($("#agent-live-step", section)),
      liveLink: rel($("#sample-live-link", section)),
      report: rel($("#agent-report-step", section)),
      issueNum: rel($("#sample-issue-number", section)),
      retest: rel($("#agent-retest-step", section)),
      retestLink: rel($("#sample-retest-link", section)),
    };
  }

  function hideSectionPointers(ctrl) {
    Object.keys(ctrl.pointers).forEach((key) => {
      const el = ctrl.pointers[key];
      if (el) el.hidden = true;
    });
  }

  function showSectionPointer(ctrl, key, point, opacity, tool) {
    const el = ctrl.pointers[key];
    if (!el) return;
    if (opacity !== undefined && opacity <= 0.001) {
      el.hidden = true;
      return;
    }
    el.hidden = false;
    el.dataset.tool = tool || "arrow";
    elemsSetPointer(el, point, ctrl.geo ? ctrl.geo.width : window.innerWidth, opacity === undefined ? 1 : opacity);
  }

  function elemsSetPointer(el, point, stageWidth, opacity) {
    el.style.transform = "translate(" + point.x.toFixed(2) + "px, " + point.y.toFixed(2) + "px)";
    el.classList.toggle("flip-x", point.x > stageWidth - 84);
    el.classList.toggle("flip-y", false);
    el.style.opacity = opacity === undefined ? "1" : String(opacity);
  }

  function hidePointer(ctrl, key) {
    const el = ctrl.pointers[key];
    if (el) el.hidden = true;
  }

  function ensureScrollNode(ctrl, role, className) {
    if (!ctrl.layer) return null;
    let node = ctrl.layer.querySelector('[data-scroll-role="' + role + '"]');
    if (!node) {
      node = document.createElement("div");
      node.dataset.scrollRole = role;
      node.className = className;
      node.hidden = true;
      ctrl.layer.append(node);
    }
    return node;
  }

  function ensureScrollSvg(ctrl, role, className) {
    if (!ctrl.layer) return null;
    let svg = ctrl.layer.querySelector('[data-scroll-role="' + role + '"]');
    if (!svg) {
      svg = svgEl("svg", { class: className, "data-scroll-role": role, "aria-hidden": "true" });
      svg.style.position = "absolute";
      svg.style.left = "0";
      svg.style.top = "0";
      svg.style.width = "1px";
      svg.style.height = "1px";
      svg.style.overflow = "visible";
      svg.hidden = true;
      ctrl.layer.append(svg);
    }
    return svg;
  }

  function applyScrollFrame(ctrl, t) {
    const section = ctrl.section;
    const geo = ctrl.geo;
    if (!geo) return;
    if (ctrl.kind === "evidence") {
      const figs = $$(".evidence-figure", section);
      const signs = $$("[data-evidence-sign]", section);
      const closeLine = $("[data-close-mark] .close-line", section);
      const mobile = geo.mobile;
      /* 0–460 E09 sign (小岚) / 240–720 E10 sign (小禾). */
      const applySign = (sign, signRect, fig, startT, endT, pointerKey) => {
        if (!sign || !signRect || !fig) return;
        const p = easeTravel(segment(t, startT, endT));
        const dx = fig.left + 24 - signRect.left;
        const dy = -(signRect.top + 32);
        sign.style.transform = "translate(" + (dx * (1 - p)).toFixed(2) + "px, " + (dy * (1 - p)).toFixed(2) + "px)";
        sign.style.opacity = String(0.35 + 0.65 * p);
        const sx = fig.left + 28;
        const sy = fig.top + 6;
        const start = { x: fig.left + 24, y: -30 };
        const pos = demoFlight(start, { x: sx, y: sy }, p, 0);
        const fade = t > 1200 ? 1 - segment(t, 1200, 1340) : 1;
        return { pos: pos, fade: fade, end: { x: sx, y: sy } };
      };
      const s0 = applySign(signs[0], geo.signs[0], geo.figs[0], 0, 460, "c3");
      const s1 = applySign(signs[1], geo.signs[1], geo.figs[1], 240, 720, "c1");

      /* 540–940 orange pen draws the close tick between the two images. */
      const closeP = easeDraw(segment(t, 540, 940));
      if (closeLine) {
        closeLine.style.transformOrigin = mobile ? "left center" : "center top";
        closeLine.style.transform = mobile ? "scaleX(" + closeP.toFixed(3) + ")" : "scaleY(" + closeP.toFixed(3) + ")";
      }
      const mark = geo.closeMark;
      const lineBox = geo.closeLine;
      let c2Point;
      if (mobile && lineBox) {
        const from = { x: lineBox.left - 16, y: lineBox.cy };
        const to = { x: lineBox.right, y: lineBox.cy };
        const approach = { x: lineBox.left - 40, y: lineBox.cy - 20 };
        if (t < 540) {
          const p = easeTravel(segment(t, 400, 540));
          c2Point = demoFlight(approach, from, p, 0);
        } else {
          c2Point = { x: lerp(from.x, to.x, closeP), y: lineBox.cy };
        }
        const c2Fade = t > 960 ? 1 - segment(t, 960, 1080) : 1;
        if (c2Point) showSectionPointer(ctrl, "c2", c2Point, c2Fade, "pen");
      } else if (mark) {
        const crop0 = geo.crops[0];
        const from = { x: mark.cx, y: crop0.top + 8 };
        const to = { x: mark.cx, y: crop0.bottom - 8 };
        const approach = { x: mark.cx, y: crop0.top - 26 };
        if (t < 540) {
          const p = easeTravel(segment(t, 380, 540));
          c2Point = demoFlight(approach, from, p, 0);
        } else {
          c2Point = { x: mark.cx, y: lerp(from.y, to.y, closeP) };
        }
        const c2Fade = t > 960 ? 1 - segment(t, 960, 1080) : 1;
        if (c2Point) showSectionPointer(ctrl, "c2", c2Point, c2Fade, "pen");
      }

      /* 820–1240 小岚 + 小禾 frame one changed word together. */
      const pickAlpha = Math.min(segment(t, 820, 900), 1 - segment(t, 1180, 1280));
      const frames = geo.rings.map((r) => (r ? demoBoxAround(r, 4) : null));
      ["pick0", "pick1"].forEach((role, i) => {
        const node = ensureScrollNode(ctrl, role, "demo-pick-frame");
        if (!node) return;
        const base = frames[i];
        if (!base || pickAlpha <= 0.01) {
          node.hidden = true;
          return;
        }
        const grow = easeDraw(segment(t, 820, 900));
        node.dataset.user = i === 0 ? "c3" : "c1";
        node.hidden = false;
        node.style.left = (base.left + (base.width * (1 - grow)) / 2).toFixed(2) + "px";
        node.style.top = (base.top + (base.height * (1 - grow)) / 2).toFixed(2) + "px";
        node.style.width = (base.width * grow).toFixed(2) + "px";
        node.style.height = (base.height * grow).toFixed(2) + "px";
        node.style.opacity = String(pickAlpha);
      });

      /* Ruler segments outside both figures at the changed row centre. */
      const ring0 = geo.rings[0];
      const ring1 = geo.rings[1];
      const rulerAlpha = Math.min(segment(t, 900, 960), 1 - segment(t, 1180, 1280));
      const rulerGrow = easeDraw(segment(t, 900, 1040));
      const rulerLeft = ensureScrollNode(ctrl, "ruler-left", "demo-align-line is-horizontal");
      const rulerRight = ensureScrollNode(ctrl, "ruler-right", "demo-align-line is-horizontal");
      if (ring0 && ring1 && rulerAlpha > 0.01) {
        const y = ring0.cy;
        if (rulerLeft) {
          rulerLeft.hidden = false;
          rulerLeft.style.left = (geo.figs[0].left - 28).toFixed(2) + "px";
          rulerLeft.style.top = y.toFixed(2) + "px";
          rulerLeft.style.width = (26 * rulerGrow).toFixed(2) + "px";
          rulerLeft.style.height = "1px";
          rulerLeft.style.opacity = String(rulerAlpha);
        }
        if (rulerRight) {
          rulerRight.hidden = false;
          rulerRight.style.left = (geo.figs[1].right + 2).toFixed(2) + "px";
          rulerRight.style.top = y.toFixed(2) + "px";
          rulerRight.style.width = (26 * rulerGrow).toFixed(2) + "px";
          rulerRight.style.height = "1px";
          rulerRight.style.opacity = String(rulerAlpha);
        }
      } else {
        if (rulerLeft) rulerLeft.hidden = true;
        if (rulerRight) rulerRight.hidden = true;
      }

      /* Pointer positions: after pulling signs, move to the changed word. */
      const fadeAll = t > 1200 ? 1 - segment(t, 1200, 1340) : 1;
      if (s0 && frames[0]) {
        let pos = s0.pos;
        if (t >= 820) {
          const p = easeTravel(segment(t, 820, 1040));
          const target = { x: frames[0].left + frames[0].width + 10, y: frames[0].top + frames[0].height / 2 };
          pos = demoFlight(s0.end, target, p, 0);
        }
        if (t < 400) {
          /* Approach the top edge before pulling the sign. */
          const p = easeTravel(segment(t, 0, 60));
          pos = { x: pos.x, y: lerp(-30, pos.y, p) };
        }
        showSectionPointer(ctrl, "c3", pos, (t < 60 ? segment(t, 0, 60) : 1) * fadeAll, "arrow");
      } else {
        hidePointer(ctrl, "c3");
      }
      if (s1 && frames[1]) {
        let pos = s1.pos;
        if (t < 240) {
          const approach = { x: geo.figs[1].right - 24, y: -30 };
          const p = easeTravel(segment(t, 140, 240));
          pos = { x: approach.x, y: lerp(-52, -30, p) };
          showSectionPointer(ctrl, "c1", pos, p, "arrow");
        } else if (t >= 820) {
          const p = easeTravel(segment(t, 820, 1040));
          const target = { x: frames[1].left - 10, y: frames[1].top + frames[1].height / 2 };
          pos = demoFlight(s1.end, target, p, 0);
          showSectionPointer(ctrl, "c1", pos, fadeAll, "arrow");
        } else {
          showSectionPointer(ctrl, "c1", pos, 1, "arrow");
        }
      } else {
        hidePointer(ctrl, "c1");
      }
      if (t < 380 || t > 1080) hidePointer(ctrl, "c2");
      return;
    }

    if (ctrl.kind === "fix") {
      const row = geo.row;
      const fixTags = $$(".fix-tag", section);
      const steps = $$(".repro-steps li", section);
      const cue = $("[data-retest-cue]", section);
      const cueStrong = $("[data-retest-cue] strong", section);
      const mobile = geo.mobile;
      const carryP = easeTravel(segment(t, 0, 500));
      const targets = geo.fixTags;
      /* 0–500 小岚 (E09) + 小禾 (E10) carry the numbered signs to the row end. */
      [0, 1].forEach((i) => {
        const node = fixTags[i];
        const target = targets[i];
        if (!node || !target || !row) return;
        const start = { x: row.left - 48, y: row.top + (i === 0 ? 8 : 42) };
        const dx = start.x - target.left;
        const dy = start.y - target.top;
        node.style.transform = "translate(" + (dx * (1 - carryP)).toFixed(2) + "px, " + (dy * (1 - carryP)).toFixed(2) + "px)";
        node.style.opacity = String(0.35 + 0.65 * carryP);
        const key = i === 0 ? "c3" : "c1";
        const from = { x: start.x - 8, y: start.y - 4 };
        const to = { x: target.left - 8, y: target.top - 4 };
        const pos = demoFlight(from, to, easeTravel(segment(t, i === 0 ? 0 : 40, i === 0 ? 460 : 500)), 0);
        const fade = t > 460 ? 1 - segment(t, 460, 560) : 1;
        showSectionPointer(ctrl, key, pos, fade, "arrow");
      });

      /* 320–760 阿迅 pulls the row bottom edge; steps reveal one by one. */
      if (row) {
        const pullP = easeTravel(segment(t, 320, 760));
        const from = { x: row.left - 16, y: row.bottom + 28 };
        const startEdge = { x: row.left, y: row.bottom };
        const endEdge = { x: row.right, y: row.bottom };
        let c2Pos;
        if (t < 320) {
          c2Pos = demoFlight(from, startEdge, easeTravel(segment(t, 240, 320)), 0);
        } else if (t < 760) {
          c2Pos = demoFlight(startEdge, endEdge, pullP, 0);
        } else {
          c2Pos = endEdge;
        }
        const c2Fade = t < 240 ? 0 : t > 800 ? 1 - segment(t, 800, 900) : 1;
        const edgeLine = ensureScrollNode(ctrl, "row-edge", "demo-align-line is-horizontal");
        if (edgeLine) {
          const edgeAlpha = Math.min(segment(t, 320, 360), 1 - segment(t, 760, 820));
          if (edgeAlpha > 0.01) {
            edgeLine.hidden = false;
            edgeLine.style.left = row.left.toFixed(2) + "px";
            edgeLine.style.top = row.bottom.toFixed(2) + "px";
            edgeLine.style.width = Math.max(0, c2Pos.x - row.left).toFixed(2) + "px";
            edgeLine.style.height = "2px";
            edgeLine.style.background = "var(--user-c2-line)";
            edgeLine.style.opacity = String(edgeAlpha);
          } else {
            edgeLine.hidden = true;
          }
        }
        showSectionPointer(ctrl, "c2", c2Pos, c2Fade, "arrow");
        $$("#p0-row", section)[0].classList.toggle("is-highlighted", t >= 320 && t < 760);
      }
      steps.forEach((li, i) => {
        const p = easeTravel(segment(t, 320 + i * 90, 520 + i * 90));
        li.style.opacity = String(0.35 + 0.65 * p);
        li.style.transform = "translateY(" + (6 * (1 - p)).toFixed(2) + "px)";
      });

      /* 760–1040 小岚 draws a short line under "再试这一项" (never checks/triggers). */
      if (geo.cueStrong && cueStrong) {
        const mark = ensureScrollNode(ctrl, "retest-line", "demo-align-line is-horizontal");
        const drawP = easeDraw(segment(t, 760, 1040));
        const start = { x: geo.cueStrong.left, y: geo.cueStrong.bottom + 4 };
        const end = { x: geo.cueStrong.right, y: geo.cueStrong.bottom + 4 };
        const from = { x: geo.cueStrong.left - 30, y: geo.cueStrong.bottom + 26 };
        let c3Pos;
        if (t < 760) {
          const approach = easeTravel(segment(t, 660, 760));
          const prev = t < 660 ? { x: row ? row.right : start.x, y: row ? row.top + 20 : start.y } : null;
          c3Pos = prev ? demoFlight(prev, from, approach, 0) : from;
        } else {
          c3Pos = { x: lerp(start.x, end.x, drawP), y: start.y - 1 };
        }
        if (mark) {
          const alpha = Math.min(segment(t, 760, 790), 1 - segment(t, 1040, 1100));
          if (alpha > 0.01) {
            mark.hidden = false;
            mark.style.left = start.x.toFixed(2) + "px";
            mark.style.top = start.y.toFixed(2) + "px";
            mark.style.width = Math.max(0, (end.x - start.x) * drawP).toFixed(2) + "px";
            mark.style.height = "2px";
            mark.style.background = "var(--user-c3-line)";
            mark.style.opacity = String(alpha);
          } else {
            mark.hidden = true;
          }
        }
        const c3Fade = t < 660 ? 0 : t > 1040 ? 1 - segment(t, 1040, 1100) : 1;
        showSectionPointer(ctrl, "c3", c3Pos, c3Fade, "pen");
      }
      return;
    }

    /* Agent section: 调用示意 */
    const textEl = $("#schematic-message-text", section);
    const bubble = $("#schematic-message", section);
    const live = $("#agent-live-step", section);
    const report = $("#agent-report-step", section);
    const retest = $("#agent-retest-step", section);
    if (textEl) {
      const fullText = textEl.dataset.fullText || "试用笔记的保存与重开";
      const p = clamp01(t / 420);
      const chars = Math.min(fullText.length, Math.floor(p * fullText.length + 0.00001));
      textEl.textContent = fullText.slice(0, chars);
    }
    if (bubble) bubble.classList.toggle("is-typing", t < 420);
    if (live) live.classList.toggle("is-highlighted", t >= 300 && t < 820);
    if (report) report.classList.toggle("is-highlighted", t >= 680 && t < 1100);
    if (retest) retest.classList.toggle("is-highlighted", t >= 800 && t < 1100);

    /* 0–420 小禾 I-beam types the request. */
    if (geo.message && geo.messageText) {
      const fullText = (textEl && textEl.dataset.fullText) || "试用笔记的保存与重开";
      const typed = textEl ? textEl.textContent || "" : fullText;
      const startSpot = { x: geo.messageText.left + 4, y: geo.messageText.top + 10 };
      const flyIn = easeTravel(segment(t, 0, 80));
      const pos = demoFlight({ x: geo.message.right - 10, y: geo.message.top + 14 }, { x: startSpot.x + typed.length * 15, y: startSpot.y }, flyIn, 0);
      const fade = t < 420 ? 1 : 1 - segment(t, 420, 500);
      if (t < 500) showSectionPointer(ctrl, "c1", pos, t < 80 ? flyIn : fade, "ibeam");
      else hidePointer(ctrl, "c1");
    }

    /* 300–820 阿迅 pulls out the live link row. */
    if (geo.live && geo.liveLink) {
      const target = { x: geo.liveLink.left + 22, y: geo.liveLink.top + 14 };
      const start = { x: geo.live.left + 4, y: geo.live.top - 22 };
      const p = easeTravel(segment(t, 300, 820));
      const pos = demoFlight(start, target, p, 24);
      const fade = t < 300 ? 0 : t > 820 ? 1 - segment(t, 820, 900) : 1;
      if (t < 900) showSectionPointer(ctrl, "c2", pos, fade, "arrow");
      else hidePointer(ctrl, "c2");
    }

    /* 680–1100 小岚 pen connects issue number to the single retest entry. */
    const linkSvg = ensureScrollSvg(ctrl, "link-line", "demo-link-line");
    if (geo.issueNum && geo.retestLink && linkSvg) {
      const a = { x: geo.issueNum.right, y: geo.issueNum.cy };
      const b = { x: geo.retestLink.left, y: geo.retestLink.cy };
      const ctrlPt = { x: (a.x + b.x) / 2 - 18, y: Math.min(a.y, b.y) - 26 };
      const p = easeDraw(segment(t, 680, 1100));
      let path = linkSvg.querySelector("path");
      if (!path) {
        path = svgEl("path", { d: "", pathLength: "1", fill: "none" });
        path.style.stroke = "var(--user-c3-line)";
        path.style.strokeWidth = "1.6";
        path.style.strokeLinecap = "round";
        path.style.strokeDasharray = "1";
        linkSvg.append(path);
      }
      path.setAttribute(
        "d",
        "M" + a.x.toFixed(2) + " " + a.y.toFixed(2) + " Q" + ctrlPt.x.toFixed(2) + " " + ctrlPt.y.toFixed(2) + " " + b.x.toFixed(2) + " " + b.y.toFixed(2)
      );
      path.style.strokeDashoffset = String(1 - p);
      const alpha = Math.min(segment(t, 680, 720), 1 - segment(t, 1080, 1160));
      linkSvg.hidden = alpha <= 0.01;
      linkSvg.style.opacity = String(alpha);
      /* pointer follows the quadratic curve while drawing. */
      const quad = (u) => ({
        x: (1 - u) * (1 - u) * a.x + 2 * (1 - u) * u * ctrlPt.x + u * u * b.x,
        y: (1 - u) * (1 - u) * a.y + 2 * (1 - u) * u * ctrlPt.y + u * u * b.y,
      });
      const from = { x: a.x - 26, y: a.y - 20 };
      let pos;
      if (t < 680) {
        const approach = easeTravel(segment(t, 600, 680));
        pos = demoFlight(from, a, approach, 0);
      } else {
        pos = quad(p);
      }
      const fade = t < 600 ? 0 : t > 1100 ? 1 - segment(t, 1100, 1160) : 1;
      if (t < 1160) showSectionPointer(ctrl, "c3", pos, fade, "pen");
      else hidePointer(ctrl, "c3");
    } else if (linkSvg) {
      linkSvg.hidden = true;
    }
  }

  function applyScrollFinal(ctrl) {
    const section = ctrl.section;
    hideSectionPointers(ctrl);
    if (ctrl.layer) ctrl.layer.hidden = true;
    $$(".evidence-sign", section).forEach((node) => {
      node.style.transform = "";
      node.style.opacity = "";
    });
    $$(".evidence-figure", section).forEach((fig) => fig.classList.add("is-annotated"));
    $$(".diff-annotation", section).forEach((node) => {
      node.style.opacity = "";
    });
    $$(".evidence-close-mark .close-line", section).forEach((node) => {
      node.style.transform = "";
    });
    const tag = $("#evidence-tag", section);
    if (tag) {
      tag.style.transform = "";
      tag.style.opacity = "";
    }
    $$(".fix-tag", section).forEach((node) => {
      node.style.transform = "";
      node.style.opacity = "";
    });
    $$(".repro-steps li", section).forEach((node) => {
      node.style.opacity = "";
      node.style.transform = "";
    });
    const row = $("#p0-row", section);
    if (row) row.classList.remove("is-highlighted");
    const cue = $("[data-retest-cue]", section);
    if (cue) cue.classList.add("is-marked");
    const textEl = $("#schematic-message-text", section);
    if (textEl) textEl.textContent = textEl.dataset.fullText || "试用笔记的保存与重开";
    const message = $("#schematic-message", section);
    if (message) message.classList.remove("is-typing");
    ["#agent-live-step", "#agent-report-step", "#agent-retest-step"].forEach((sel) => {
      const node = $(sel, section);
      if (node) node.classList.remove("is-highlighted");
    });
    $$("[data-scroll-role]", section).forEach((node) => {
      if (node.parentNode === ctrl.layer) node.remove();
    });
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

  function markVisibleFiguresAnnotated(section) {
    if (!section || section.dataset.scrollSection !== "evidence") return;
    $$(".evidence-figure", section).forEach((fig) => {
      const r = fig.getBoundingClientRect();
      if (r.top < window.innerHeight * 0.9 && r.bottom > 0) fig.classList.add("is-annotated");
    });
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
    markVisibleFiguresAnnotated(ctrl.section);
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
    const figures = $$(".evidence-figure");
    if (prefersReducedMotion() || !("IntersectionObserver" in window)) {
      state.scrollControllers.forEach((ctrl) => {
        if (!ctrl.played) markScrollFinal(ctrl);
      });
      figures.forEach((fig) => fig.classList.add("is-annotated"));
      return;
    }
    /* Single-figure annotation reveal: only when that figure enters the viewport. */
    const figureObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          const fig = entry.target;
          const minVisible = 0.35 * Math.min(entry.boundingClientRect.height, window.innerHeight);
          if (entry.isIntersecting && entry.intersectionRect.height >= minVisible) {
            fig.classList.add("is-annotated");
          }
        });
      },
      { threshold: Array.from({ length: 21 }, (_, i) => i / 20) }
    );
    figures.forEach((fig) => figureObserver.observe(fig));

    let scrollScheduled = false;
    let lastScrollY = window.scrollY || 0;
    const markReachedSectionsFinal = () => {
      state.scrollControllers.forEach((ctrl) => {
        if (ctrl.played) return;
        const rect = ctrl.section.getBoundingClientRect();
        if (rect.bottom < 0 || rect.top < window.innerHeight) {
          markScrollFinal(ctrl);
        }
      });
    };
    const checkPassedSections = () => {
      scrollScheduled = false;
      state.scrollControllers.forEach((ctrl) => {
        if (ctrl.played) return;
        const rect = ctrl.section.getBoundingClientRect();
        if (rect.bottom < 0) markScrollFinal(ctrl);
      });
    };
    window.addEventListener(
      "scroll",
      () => {
        const currentY = window.scrollY || 0;
        const delta = Math.abs(currentY - lastScrollY);
        lastScrollY = currentY;
        if (delta > window.innerHeight * 1.2) {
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
          const rect = entry.boundingClientRect;
          const minVisible = 0.35 * Math.min(rect.height, window.innerHeight);
          if (entry.isIntersecting && entry.intersectionRect.height >= minVisible) {
            ctrl.visible = true;
            if (!ctrl.played) startScrollAnimation(ctrl);
          } else if (!entry.isIntersecting) {
            ctrl.visible = false;
            if (rect && rect.bottom < 0 && !ctrl.played) {
              markScrollFinal(ctrl);
            } else if (ctrl.running) {
              finishScrollAnimation(ctrl);
            }
          }
        });
        checkPassedSections();
      },
      { threshold: Array.from({ length: 21 }, (_, i) => i / 20) }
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
      form.addEventListener("submit", (event) => {
        collapseDecoration();
        startTest(event);
      });
    }
    const retryAnalyze = $("#retry-analyze-button");
    if (retryAnalyze) retryAnalyze.addEventListener("click", startTest);

    const userCount = $("#user-count");
    if (userCount) {
      userCount.addEventListener("change", () => {
        collapseDecoration();
        updatePlanCountCopy();
      });
      userCount.addEventListener("input", () => {
        collapseDecoration();
        updatePlanCountCopy();
      });
    }

    const optionsPanel = $("#options-panel");
    if (optionsPanel) {
      optionsPanel.addEventListener("toggle", () => collapseDecoration());
    }

    const confirm = $("#confirm-run-button");
    if (confirm) {
      confirm.addEventListener("click", () => {
        collapseDecoration();
        confirmRun();
      });
    }
    const reset = $("#plan-reset-button");
    if (reset) {
      reset.addEventListener("click", () => {
        collapseDecoration();
        resetPlanToBaseline();
      });
    }
    const addForm = $("#add-case-form");
    if (addForm) {
      addForm.addEventListener("submit", (event) => {
        collapseDecoration();
        addCustomCase(event);
      });
    }

    const modelButton = $("#tj-model-settings-open");
    if (modelButton) {
      modelButton.addEventListener("click", () => {
        collapseDecoration();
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
    if (replayButton) {
      replayButton.addEventListener("click", () => {
        collapseDecoration();
        navigateFullReplay();
      });
    }
    const sampleRetry = $("#sample-retry");
    if (sampleRetry) sampleRetry.addEventListener("click", () => loadSample());
    const skipBuild = () => {
      if (!state.demo.running && state.mode !== "demo") return;
      state.demo.skipped = true;
      finishDemo(false);
    };
    const demoSkip = $("#demo-skip");
    if (demoSkip) demoSkip.addEventListener("click", skipBuild);
    const demoStageStatus = $("#demo-stage-status");
    if (demoStageStatus) demoStageStatus.addEventListener("click", skipBuild);
    const sampleWindows = $("#sample-windows");
    if (sampleWindows) {
      sampleWindows.addEventListener("click", (event) => {
        const target = event.target;
        if (target && target.closest && target.closest("a,button,input,select,textarea")) return;
        if (state.demo.running) skipBuild();
      });
    }
    const closeMoreMenu = () => {
      const more = $("#demo-more");
      if (more) more.open = false;
    };
    const demoReplay = $("#demo-replay");
    if (demoReplay) {
      demoReplay.addEventListener("click", () => {
        closeMoreMenu();
        window.scrollTo(0, 0);
        startDemo();
      });
    }
    const sampleReplay = $("#sample-replay");
    if (sampleReplay) {
      sampleReplay.addEventListener("click", () => {
        closeMoreMenu();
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
        closeMoreMenu();
        if (!state.sample) return;
        if (state.samplePlaying) {
          pauseSamplePlayback();
        } else {
          startSamplePlayback(state.sampleTime >= state.sample.durationMs - 1);
        }
      });
    }
    const cycleSpeed = () => {
      const order = [1, 2, 4];
      const index = order.indexOf(state.sampleSpeed);
      setSampleSpeed(order[(index + 1) % order.length]);
    };
    const sampleSpeedMobile = $("#sample-speed-mobile");
    if (sampleSpeedMobile) sampleSpeedMobile.addEventListener("click", cycleSpeed);
    const mobileQuery = window.matchMedia ? window.matchMedia("(max-width: 767px)") : null;
    const activateMobileWindow = (win) => {
      if (!win || !mobileQuery || !mobileQuery.matches) return;
      if (state.demo.running || state.mode !== "sample") return;
      if (win.dataset.mobileActive === "true") return;
      const caseId = win.dataset.caseId;
      /* Any of the three windows may take the expanded slot (including N-03). */
      $$(".sample-window").forEach((item) => {
        item.dataset.mobileActive = item === win ? "true" : "false";
      });
      $$(".mobile-thumb").forEach((item) => {
        item.setAttribute("aria-selected", item.dataset.caseId === caseId ? "true" : "false");
      });
      win.setAttribute("tabindex", "-1");
      if (typeof win.focus === "function") win.focus({ preventScroll: true });
      if (state.sample) {
        requestAnimationFrame(() => {
          renderSampleAt(state.sampleTime);
          schedulePointerFlipRefresh();
        });
      }
    };
    $$(".sample-window").forEach((win) => {
      win.addEventListener("click", (event) => {
        const target = event.target;
        if (target && target.closest && target.closest("a")) return;
        activateMobileWindow(win);
      });
      win.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          activateMobileWindow(win);
        }
      });
    });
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
      sampleSpeed.addEventListener("click", cycleSpeed);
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
    document.addEventListener(
      "pointermove",
      (event) => {
        if (event.pointerType === "touch") return;
        state.visitorPointer = { x: event.clientX, y: event.clientY };
      },
      { passive: true }
    );
    window.addEventListener("resize", () => {
      if (state.demo.running) {
        const hero = $("#hero-demo");
        const winsEl = $("#sample-windows");
        const elapsed = state.demo.elapsed || 0;
        if (hero) hero.classList.remove("demo-building");
        if (winsEl) winsEl.style.height = "";
        /* Drop the previous frame's inline left/top/width/height so the grid
           restores the new viewport's anchors before measuring; progress,
           easing, fired rings and data-build-* state stay intact. */
        resetDemoWindowGeometry();
        state.demo.geo = measureDemoGeometry();
        if (state.demo.geo && winsEl) winsEl.style.height = state.demo.geo.gridHeight.toFixed(2) + "px";
        if (hero) hero.classList.add("demo-building");
        applyDemoFrame(elapsed);
      } else if (state.sample && state.mode === "sample") {
        renderSampleAt(state.sampleTime);
      }
      schedulePointerFlipRefresh();
    });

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
    /* "试试我的网址" returns to the existing input without clearing it. */
    $$("a.footer-cta, a.agent-cta").forEach((link) => {
      link.addEventListener("click", () => {
        window.setTimeout(() => {
          const input = $("#url-input");
          if (input) input.focus({ preventScroll: true });
        }, 0);
      });
    });
    /* Keyboard skip: Esc collapses the build at any time; buttons stay focusable. */
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      if (!state.demo.running) return;
      state.demo.skipped = true;
      finishDemo(false);
    });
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
