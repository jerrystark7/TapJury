/* TapJury 交互式报告前端（原生 JS，无外部依赖）。
   读取 /api/runs/<id>/report、/api/runs/<id>、/api/runs/<id>/retests；
   证据图片走 /runs/<id>/<path>。所有 API 文本以 textContent 写入 DOM。 */
(function () {
  "use strict";

  const $ = (selector, root) => (root || document).querySelector(selector);
  const $$ = (selector, root) => Array.from((root || document).querySelectorAll(selector));

  const CATEGORY_LABELS = {
    data_loss: "数据丢失",
    functional: "功能失败",
    ux: "体验问题",
  };
  const RESULT_LABELS = {
    PASS: "PASS 通过",
    FAIL: "FAIL 失败",
    BLOCKED: "BLOCKED 阻塞",
    NOT_RUN: "NOT_RUN 未测",
  };
  const RESULT_ORDER = ["PASS", "FAIL", "BLOCKED", "NOT_RUN"];
  const PRIORITY_ORDER = { P0: 0, P1: 1, P2: 2 };
  const ISSUE_STATUS_LABELS = {
    open: "待复测",
    still_failing: "仍失败",
    verified_resolved: "已验证解决",
    unverified: "修复效果未确认",
  };
  const COMPARISON_STATUS_LABELS = {
    verified_resolved: "已修复（已验证解决）",
    still_failing: "仍失败",
    unverified: "无法确认（保留前次失败）",
  };
  const PLATFORM_LABELS = {
    web: "Web",
    desktop: "桌面",
    android: "Android",
    ios: "iOS",
  };
  const CAPABILITY_LABELS = {
    desktop: "桌面 App",
    android: "Android 真机",
    ios: "iOS 真机",
  };
  const BRAND_SHORT_NAMES = { U1: "小禾", U2: "阿迅", U3: "小岚", U4: "阿简", U5: "安安" };

  const state = {
    runId: null,
    report: null,
    runInfo: null,
    runMeta: null,
    runInfoError: null,
    retests: [],
    retestsError: null,
    evidenceById: new Map(),
    casesById: new Map(),
    issuesSorted: [],
    framesByCase: new Map(),
    framesList: [],
    unavailableEvidence: new Set(),
    resultFilter: null,
    priorityFilter: "all",
    statusFilter: "",
    expandedIssues: new Set(),
    retestIssue: null,
    toastTimer: null,
  };

  /* ------------------------------------------------------------------ */
  /* DOM helpers                                                         */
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
      } else if (["checked", "disabled", "hidden", "required", "selected", "open"].includes(key)) {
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

  function textOrDash(value) {
    return value === undefined || value === null || value === "" ? "—" : String(value);
  }

  function toast(message) {
    const el = $("#toast");
    if (!el) return;
    el.textContent = message;
    el.hidden = false;
    if (state.toastTimer) window.clearTimeout(state.toastTimer);
    state.toastTimer = window.setTimeout(() => {
      el.hidden = true;
    }, 4500);
  }

  function userColorToken(userId, fallbackIndex) {
    const match = /(\d+)/.exec(String(userId || ""));
    let number = match ? parseInt(match[1], 10) : Number(fallbackIndex || 1);
    if (!Number.isFinite(number) || number < 1) number = 1;
    return "c" + (((number - 1) % 5) + 1);
  }

  function brandShortName(userId) {
    const key = String(userId || "").trim().toUpperCase();
    if (!key) return "";
    return Object.prototype.hasOwnProperty.call(BRAND_SHORT_NAMES, key) ? BRAND_SHORT_NAMES[key] : "";
  }

  function splitUserName(rawName) {
    const text = String(rawName || "").trim();
    const index = text.search(/[·•]/);
    if (index > 0) {
      return { short: text.slice(0, index).trim(), role: text.slice(index + 1).trim() };
    }
    return { short: text, role: "" };
  }

  function computeUserIdentity(userId, rawName) {
    const uid = String(userId || "").trim();
    const raw = String(rawName || "").trim();
    if (raw) {
      const parts = splitUserName(raw);
      if (parts.short && parts.role) return { short: parts.short, role: parts.role };
      const mapped = brandShortName(uid);
      if (mapped) return { short: mapped, role: raw };
      return { short: raw, role: "" };
    }
    const mapped = brandShortName(uid);
    if (mapped) return { short: mapped, role: "" };
    return { short: uid, role: "" };
  }

  // T-039: builder-provided fields win; legacy report.json (without
  // user_short_name / user_role) falls back to the same stable mapping as
  // the live page (resolveIdentity in web/live/live.js).
  function resolveUserIdentity(userId, rawName, shortName, roleName) {
    const uid = String(userId || "").trim();
    const raw = String(rawName || "").trim();
    if (typeof shortName === "string") {
      return {
        id: uid,
        short: shortName.trim(),
        role: typeof roleName === "string" ? roleName.trim() : "",
      };
    }
    const computed = computeUserIdentity(uid, raw);
    return { id: uid, short: computed.short, role: computed.role };
  }

  function recordIdentity(record) {
    if (!record || typeof record !== "object") return { id: "", short: "", role: "" };
    return resolveUserIdentity(
      record.user_id,
      record.user_name,
      typeof record.user_short_name === "string" ? record.user_short_name : undefined,
      typeof record.user_role === "string" ? record.user_role : undefined
    );
  }

  function userLabel(parts) {
    const id = parts && parts.id ? String(parts.id) : "";
    const short = parts && parts.short ? String(parts.short) : "";
    const role = parts && parts.role ? String(parts.role) : "";
    return [id, short, role].filter(Boolean).join(" · ");
  }

  function userLabelFromRecord(record) {
    return userLabel(recordIdentity(record));
  }

  function caseForUser(userId, caseId) {
    if (caseId && state.casesById && state.casesById.has(String(caseId))) {
      return state.casesById.get(String(caseId));
    }
    const uid = String(userId || "");
    if (!uid) return null;
    const cases = state.report && Array.isArray(state.report.cases) ? state.report.cases : [];
    return cases.find((item) => item && item.user_id === uid) || null;
  }

  function userPartsForId(userId, caseId) {
    const caseItem = caseForUser(userId, caseId);
    if (caseItem) return recordIdentity(caseItem);
    const sessions = state.report && Array.isArray(state.report.sessions) ? state.report.sessions : [];
    const session = sessions.find((item) => item && item.user_id === userId);
    if (session) return recordIdentity(session);
    return resolveUserIdentity(userId, "", undefined, undefined);
  }

  function userChipForUser(userId, caseId, index) {
    const record = caseForUser(userId, caseId);
    if (record) {
      return userChip(
        record.user_id || userId,
        record.user_name || "",
        index,
        record.user_short_name,
        record.user_role
      );
    }
    const sessions = state.report && Array.isArray(state.report.sessions) ? state.report.sessions : [];
    const session = sessions.find((item) => item && item.user_id === userId);
    if (session) {
      return userChip(
        session.user_id || userId,
        session.user_name || "",
        index,
        session.user_short_name,
        session.user_role
      );
    }
    return userChip(userId, "", index);
  }

  function userChip(userId, userName, index, shortName, roleName) {
    const parts = resolveUserIdentity(userId, userName, shortName, roleName);
    const chip = h("span", {
      class: "user-chip",
      dataset: { userColor: userColorToken(userId || parts.id, index) },
    });
    const segments = [];
    if (parts.id) segments.push(["user-chip-id", parts.id]);
    if (parts.short) segments.push(["user-chip-short", parts.short]);
    if (parts.role) segments.push(["user-chip-role", parts.role]);
    if (!segments.length) {
      chip.textContent = "用户";
      return chip;
    }
    segments.forEach((segment, segIndex) => {
      if (segIndex > 0) chip.append(h("span", { class: "user-chip-sep", text: " · " }));
      chip.append(h("span", { class: segment[0], text: segment[1] }));
    });
    return chip;
  }

  function resultClass(result) {
    if (result === "PASS") return "badge-pass";
    if (result === "FAIL") return "badge-fail";
    if (result === "BLOCKED") return "badge-blocked";
    return "badge-not-run";
  }

  function categoryLabel(category) {
    return CATEGORY_LABELS[category] || category || "未分类";
  }

  function priorityClass(priority) {
    if (priority === "P0") return "badge-p0";
    if (priority === "P1") return "badge-p1";
    return "badge-p2";
  }

  function safeRelativePath(value) {
    if (typeof value !== "string") return null;
    const raw = value.trim();
    if (!raw || raw.length > 512) return null;
    if (/[\u0000-\u001f\\]/.test(raw)) return null;
    if (raw.startsWith("/") || raw.includes("://")) return null;
    if (/^[A-Za-z]:/.test(raw)) return null;
    const parts = raw.split("/");
    if (parts.some((part) => !part || part === "." || part === "..")) return null;
    return raw;
  }

  function runFileUrl(relativePath) {
    const safe = safeRelativePath(relativePath);
    if (!safe) return null;
    const encoded = safe.split("/").map((part) => encodeURIComponent(part)).join("/");
    return "/runs/" + encodeURIComponent(state.runId) + "/" + encoded;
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

  async function fetchText(url) {
    const response = await fetch(url, { cache: "no-store" });
    if (!response.ok) throw new Error("HTTP " + response.status);
    return await response.text();
  }

  function apiErrorDetail(data, response) {
    if (data && typeof data.error === "string" && data.error.trim()) return data.error.trim();
    if (response) return "请求失败（HTTP " + response.status + "）";
    return "请求失败";
  }

  function parseRunId() {
    const match = /^\/report\/([^/]+)\/?$/.exec(window.location.pathname);
    let raw = match ? match[1] : null;
    if (!raw) raw = new URLSearchParams(window.location.search).get("run_id");
    if (!raw) return null;
    try {
      return decodeURIComponent(raw);
    } catch (err) {
      return raw;
    }
  }

  /* ------------------------------------------------------------------ */
  /* Text difference and snapshots                                       */
  /* ------------------------------------------------------------------ */

  function parseIso(value) {
    if (!value || typeof value !== "string") return null;
    const ms = Date.parse(value);
    return Number.isFinite(ms) ? ms : null;
  }

  function offsetText(offsetSeconds) {
    if (typeof offsetSeconds !== "number" || !Number.isFinite(offsetSeconds)) return "";
    const sign = offsetSeconds >= 0 ? "+" : "-";
    const rounded = Math.round(Math.abs(offsetSeconds));
    return sign + String(rounded).padStart(2, "0") + "s";
  }

  function offsetForTimestamp(startMs, tsValue) {
    const ms = parseIso(tsValue);
    if (ms === null || startMs === null) return null;
    return (ms - startMs) / 1000;
  }

  function quoteMatches(text) {
    const matches = [];
    const source = String(text || "");
    const regex = /[“「"]([^”」"]+)[”」"]/g;
    let match;
    while ((match = regex.exec(source)) !== null) {
      if (match[1] && match[1].trim()) matches.push(match[1].trim());
    }
    return matches;
  }

  function contrastPhrase(aText, bText) {
    const a = String(aText || "").trim();
    const b = String(bText || "").trim();
    if (!a || !b || a === b) return null;
    let prefix = 0;
    while (prefix < a.length && prefix < b.length && a[prefix] === b[prefix]) prefix += 1;
    let suffix = 0;
    while (
      suffix < a.length - prefix &&
      suffix < b.length - prefix &&
      a[a.length - 1 - suffix] === b[b.length - 1 - suffix]
    ) {
      suffix += 1;
    }
    let left = a.slice(prefix, a.length - suffix).trim();
    let right = b.slice(prefix, b.length - suffix).trim();
    if (!left || !right) return null;
    if (left.length === 1 && right.length === 1 && suffix > 0) {
      const shared = a[a.length - suffix];
      if (shared && /[\u4e00-\u9fffA-Za-z0-9]/.test(shared)) {
        left += shared;
        right += shared;
      }
    }
    if (left.length > 36) left = left.slice(0, 36) + "…";
    if (right.length > 36) right = right.slice(0, 36) + "…";
    return {
      text: left + " → " + right,
      context: prefix + suffix,
      length: left.length + right.length,
    };
  }

  function bestContrast(candidates) {
    let best = null;
    (candidates || []).forEach((pair) => {
      const result = contrastPhrase(pair[0], pair[1]);
      if (!result) return;
      if (!best || result.context > best.context || (result.context === best.context && result.length < best.length)) {
        best = result;
      }
    });
    return best ? best.text : null;
  }

  function deriveDifference(aText, bText) {
    const sourceA = String(aText || "");
    const sourceB = String(bText || "");
    if (!sourceA.trim() || !sourceB.trim()) return null;
    const quotesA = quoteMatches(sourceA);
    const quotesB = quoteMatches(sourceB);
    const quotePairs = [];
    // Compare every quoted fragment from frame A against frame B: summaries often
    // mention several quotes (e.g. both old/new body text and "已保存"), so
    // index-aligned pairing can match the wrong fragments.
    quotesA.forEach((quoteA) => {
      quotesB.forEach((quoteB) => {
        if (quoteA !== quoteB) quotePairs.push([quoteA, quoteB]);
      });
    });
    const quotedBest = bestContrast(quotePairs);
    if (quotedBest) return quotedBest;
    const linesA = sourceA.split(/\n+/).map((line) => line.trim()).filter(Boolean);
    const linesB = sourceB.split(/\n+/).map((line) => line.trim()).filter(Boolean);
    const linePairs = [];
    linesB.forEach((lineB) => {
      if (linesA.includes(lineB)) return;
      linesA.forEach((lineA) => {
        if (lineA !== lineB) linePairs.push([lineA, lineB]);
      });
    });
    const lineBest = bestContrast(linePairs);
    if (lineBest) return lineBest;
    if (linesA.length === 1 && linesB.length === 1) {
      return bestContrast([[linesA[0], linesB[0]]]);
    }
    return bestContrast([[sourceA, sourceB]]);
  }

  function compactText(text, limit) {
    const collapsed = String(text || "").replace(/\s+/g, " ").trim();
    const max = limit || 240;
    if (collapsed.length <= max) return collapsed;
    return collapsed.slice(0, max) + "…";
  }

  function parseTrace(text) {
    const events = [];
    String(text || "").split(/\r?\n/).forEach((line) => {
      if (!line.trim()) return;
      try {
        const parsed = JSON.parse(line);
        if (parsed && typeof parsed === "object") events.push(parsed);
      } catch (err) {
        /* tolerate partial tail lines */
      }
    });
    return events;
  }

  function traceObservationAt(events, step) {
    if (!Array.isArray(events)) return null;
    let found = null;
    events.forEach((event) => {
      if (event && event.kind === "observation" && event.step === step) found = event;
    });
    return found;
  }

  function traceStepTime(events, step) {
    const obs = traceObservationAt(events, step);
    if (obs && parseIso(obs.ts) !== null) return obs.ts;
    for (const event of events || []) {
      if (event && event.step === step && parseIso(event.ts) !== null) return event.ts;
    }
    return null;
  }

  function findTraceCloseStep(events, saveStep, reopenStep) {
    if (!Array.isArray(events)) return null;
    if (!Number.isInteger(saveStep) || !Number.isInteger(reopenStep)) return null;
    const actions = new Map();
    const observations = new Map();
    const steps = new Set();
    events.forEach((event) => {
      if (!event || !Number.isInteger(event.step)) return;
      steps.add(event.step);
      if (event.kind === "action" && event.action && typeof event.action === "object") {
        actions.set(event.step, event.action);
      } else if (event.kind === "observation") {
        observations.set(event.step, event);
      }
    });
    const between = Array.from(steps)
      .filter((step) => step > saveStep && step < reopenStep)
      .sort((a, b) => a - b);
    for (const step of between) {
      const action = actions.get(step);
      const obs = observations.get(step);
      if ((action && action.type === "close_app") || (obs && obs.app_state === "closed")) {
        return step;
      }
    }
    return null;
  }

  // Evidence pairs keep the report's evidence ids/paths, but the trace carries
  // the real observation text and close_app step needed for an accurate diff
  // and complete 保存 → 关闭 → 重开 timeline.
  function enrichFramesFromTrace(frames, events, startMs) {
    if (!frames || !Array.isArray(events) || !events.length) return frames;
    const saveStep = frames.save && Number.isInteger(frames.save.step) ? frames.save.step : null;
    const reopenStep = frames.reopen && Number.isInteger(frames.reopen.step) ? frames.reopen.step : null;
    if (saveStep === null || reopenStep === null) return frames;
    const saveObs = traceObservationAt(events, saveStep);
    if (saveObs && typeof saveObs.text === "string" && saveObs.text.trim()) {
      frames.save.observationText = saveObs.text;
      if (!frames.save.path && typeof saveObs.screenshot === "string") {
        frames.save.path = saveObs.screenshot;
      }
    }
    const reopenObs = traceObservationAt(events, reopenStep);
    if (reopenObs && typeof reopenObs.text === "string" && reopenObs.text.trim()) {
      frames.reopen.observationText = reopenObs.text;
      if (!frames.reopen.path && typeof reopenObs.screenshot === "string") {
        frames.reopen.path = reopenObs.screenshot;
      }
    }
    if (!frames.close) {
      const closeStep = findTraceCloseStep(events, saveStep, reopenStep);
      if (closeStep !== null) {
        const offset = offsetForTimestamp(startMs, traceStepTime(events, closeStep));
        frames.close = {
          step: closeStep,
          offsetSeconds: offset,
          offsetText: offsetText(offset),
        };
      }
    }
    return frames;
  }

  function traceFramePair(events, caseItem, startMs) {
    if (!Array.isArray(events) || !events.length) return null;
    const observations = new Map();
    const actions = new Map();
    const eventTimes = new Map();
    events.forEach((event) => {
      if (!event || typeof event !== "object") return;
      const step = Number.isInteger(event.step) ? event.step : null;
      if (step === null) return;
      if (!eventTimes.has(step) && parseIso(event.ts) !== null) eventTimes.set(step, event.ts);
      if (event.kind === "observation") {
        observations.set(step, event);
      } else if (event.kind === "action" && event.action && typeof event.action === "object") {
        actions.set(step, event);
      }
    });
    const obsSteps = Array.from(observations.keys()).sort((a, b) => a - b);
    const actionSteps = Array.from(actions.keys()).sort((a, b) => a - b);
    const timeForStep = (step) => {
      const obs = observations.get(step);
      if (obs && parseIso(obs.ts) !== null) return obs.ts;
      if (eventTimes.has(step)) return eventTimes.get(step);
      for (const event of events) {
        if (event && event.step === step && parseIso(event.ts) !== null) return event.ts;
      }
      return null;
    };
    const findEvidenceAt = (step) =>
      (state.report.evidence || []).find(
        (item) => item && item.case_id === caseItem.case_id && item.step === step
      ) || null;
    const frameFromObs = (step) => {
      const obs = observations.get(step) || {};
      const evidence = findEvidenceAt(step);
      const offset = offsetForTimestamp(startMs, timeForStep(step));
      return {
        step: step,
        offsetSeconds: offset,
        offsetText: offsetText(offset),
        path: typeof obs.screenshot === "string" ? obs.screenshot : null,
        observationText: String(obs.text || ""),
        evidenceSummary: evidence ? String(evidence.summary || "") : "",
        evidenceId: evidence ? evidence.id : null,
      };
    };
    for (const saveStep of obsSteps) {
      const saveObs = observations.get(saveStep);
      if (!saveObs || saveObs.app_state === "closed") continue;
      const saveText = String(saveObs.text || "");
      if (!saveText.includes("已保存")) continue;
      let closeStep = null;
      for (const step of Array.from(new Set(obsSteps.concat(actionSteps))).sort((a, b) => a - b)) {
        if (step <= saveStep) continue;
        const actionEvent = actions.get(step);
        const actionType = actionEvent && actionEvent.action ? actionEvent.action.type : null;
        const obs = observations.get(step);
        if (actionType === "close_app" || (obs && obs.app_state === "closed")) {
          closeStep = step;
          break;
        }
      }
      if (closeStep === null) continue;
      const reopenStep = obsSteps.find((step) => {
        if (step <= closeStep) return false;
        const obs = observations.get(step);
        return obs && obs.app_state !== "closed";
      });
      if (reopenStep === undefined) continue;
      const closeOffset = offsetForTimestamp(startMs, timeForStep(closeStep));
      return {
        source: "trace",
        save: frameFromObs(saveStep),
        close: {
          step: closeStep,
          offsetSeconds: closeOffset,
          offsetText: offsetText(closeOffset),
        },
        reopen: frameFromObs(reopenStep),
      };
    }
    return null;
  }

  function evidenceFramePair(caseItem) {
    const caseEvidence = (state.report.evidence || []).filter(
      (item) => item && item.case_id === caseItem.case_id
    );
    const saves = caseEvidence
      .filter((item) => item.checkpoint === "save_feedback")
      .sort((a, b) => (a.step || 0) - (b.step || 0));
    const reopens = caseEvidence
      .filter((item) => item.checkpoint === "reopen_view")
      .sort((a, b) => (a.step || 0) - (b.step || 0));
    if (!saves.length || !reopens.length) return null;
    const issue = (state.report.issues || []).find(
      (item) => item && Array.isArray(item.affected_cases) && item.affected_cases.includes(caseItem.case_id)
    );
    const reproSteps = issue && Array.isArray(issue.repro_steps) ? issue.repro_steps : [];
    const offsetForEvidence = (evidenceId) => {
      const step = reproSteps.find((item) => item && item.evidence_id === evidenceId);
      return step && typeof step.offset_s === "number" ? step.offset_s : null;
    };
    for (const saveEv of saves) {
      for (const reopenEv of reopens) {
        const saveStep = Number.isInteger(saveEv.step) ? saveEv.step : null;
        const reopenStep = Number.isInteger(reopenEv.step) ? reopenEv.step : null;
        if (saveStep !== null && reopenStep !== null && saveStep > reopenStep) {
          continue; // Never stitch a later save to an earlier reopen.
        }
        const saveOffset = offsetForEvidence(saveEv.id);
        const reopenOffset = offsetForEvidence(reopenEv.id);
        return {
          source: "evidence",
          save: {
            step: saveEv.step,
            offsetSeconds: saveOffset,
            offsetText: offsetText(saveOffset),
            path: saveEv.path || null,
            observationText: "",
            evidenceSummary: String(saveEv.summary || ""),
            evidenceId: saveEv.id,
          },
          close: null,
          reopen: {
            step: reopenEv.step,
            offsetSeconds: reopenOffset,
            offsetText: offsetText(reopenOffset),
            path: reopenEv.path || null,
            observationText: "",
            evidenceSummary: String(reopenEv.summary || ""),
            evidenceId: reopenEv.id,
          },
        };
      }
    }
    return null;
  }

  async function buildFramesForCase(caseItem) {
    if (!caseItem || caseItem.result !== "FAIL") return null;
    const issue = (state.report.issues || []).find(
      (item) => item && Array.isArray(item.affected_cases) && item.affected_cases.includes(caseItem.case_id)
    );
    // Prefer the report's own save_feedback / reopen_view evidence pair when it
    // is in forward order; this keeps the page tied to report.json and avoids
    // guessing. The trace is still read (when available) to enrich those frames
    // with the real observation text and close_app step, and is the fallback
    // for historical records whose evidence pair is missing/reversed (e.g.
    // smoke2-buggy).
    let frames = evidenceFramePair(caseItem);
    let events = [];
    let startMs = null;
    if (caseItem.trace) {
      const traceUrl = runFileUrl(caseItem.trace);
      if (traceUrl) {
        try {
          const text = await fetchText(traceUrl);
          events = parseTrace(text);
        } catch (err) {
          events = [];
        }
      }
      if (events.length) {
        const firstTs = events.map((event) => parseIso(event && event.ts)).find((ms) => ms !== null);
        const runStarted = parseIso((state.report.run || {}).started_at);
        startMs = runStarted !== null ? runStarted : (firstTs === undefined ? null : firstTs);
        const sessionUrl = runFileUrl("sessions/" + caseItem.case_id + "/session.json");
        if (sessionUrl) {
          try {
            const { response, data } = await fetchJSON(sessionUrl);
            if (response.ok && data && parseIso(data.started_at) !== null) {
              startMs = parseIso(data.started_at);
            }
          } catch (err) {
            /* fall back to first trace timestamp */
          }
        }
      }
    }
    if (frames) {
      frames = enrichFramesFromTrace(frames, events, startMs);
    } else if (events.length) {
      frames = traceFramePair(events, caseItem, startMs);
    }
    if (!frames) return null;
    const saveText = frames.save.observationText || frames.save.evidenceSummary;
    const reopenText = frames.reopen.observationText || frames.reopen.evidenceSummary;
    let diff = deriveDifference(saveText, reopenText);
    if (!diff) {
      diff = deriveDifference(frames.save.evidenceSummary, frames.reopen.evidenceSummary);
    }
    if (!diff && issue) {
      diff = deriveDifference(issue.expected || "", issue.actual || "");
    }
    const timelineParts = [];
    const saveLabel = ["第 " + textOrDash(frames.save.step) + " 步", frames.save.offsetText].filter(Boolean).join(" ");
    timelineParts.push(saveLabel + " 保存");
    if (frames.close) {
      const closeLabel = ["第 " + textOrDash(frames.close.step) + " 步", frames.close.offsetText].filter(Boolean).join(" ");
      timelineParts.push(closeLabel + " 关闭");
    }
    const reopenLabel = ["第 " + textOrDash(frames.reopen.step) + " 步", frames.reopen.offsetText].filter(Boolean).join(" ");
    timelineParts.push(reopenLabel + " 重开");
    return {
      caseId: caseItem.case_id,
      caseTitle: caseItem.title || "",
      userId: caseItem.user_id || "",
      userName: caseItem.user_name || "",
      userShortName: typeof caseItem.user_short_name === "string" ? caseItem.user_short_name : undefined,
      userRole: typeof caseItem.user_role === "string" ? caseItem.user_role : undefined,
      save: frames.save,
      close: frames.close,
      reopen: frames.reopen,
      diff: diff || null,
      source: frames.source,
      timeline: timelineParts.join(" → "),
    };
  }

  async function prepareFrames() {
    const failedCases = (state.report.cases || []).filter((item) => item && item.result === "FAIL");
    const results = await Promise.all(failedCases.map((item) => buildFramesForCase(item)));
    state.framesByCase = new Map();
    state.framesList = [];
    results.forEach((item) => {
      if (!item) return;
      state.framesByCase.set(item.caseId, item);
      state.framesList.push(item);
    });
  }

  /* ------------------------------------------------------------------ */
  /* Errors and header                                                   */
  /* ------------------------------------------------------------------ */

  function showErrorState(options) {
    const opts = options || {};
    const loading = $("#loading-state");
    const content = $("#report-content");
    const errorBox = $("#error-state");
    if (loading) loading.hidden = true;
    if (content) content.hidden = true;
    if (!errorBox) return;
    clear(errorBox);
    errorBox.hidden = false;
    errorBox.append(h("strong", { text: opts.title || "无法显示报告" }));
    if (opts.detail) errorBox.append(h("p", { text: opts.detail }));
    if (opts.hint) errorBox.append(h("p", { class: "field-help", text: opts.hint }));
    const actions = h("div", { class: "hero-actions" });
    actions.append(
      h(
        "button",
        { type: "button", class: "primary-button", id: "report-retry-button", onclick: () => window.location.reload() },
        "重新读取"
      )
    );
    if (state.runId) {
      actions.append(
        h(
          "a",
          { class: "secondary-button", href: "/live/" + encodeURIComponent(state.runId) + "?replay=1" },
          "查看运行与回放"
        )
      );
    }
    actions.append(h("a", { class: "text-button", href: "/" }, "返回首页"));
    errorBox.append(actions);
    const crumb = $("#crumb-product");
    if (crumb) crumb.textContent = "报告不可用";
    const crumbRun = $("#crumb-run-id");
    if (crumbRun) crumbRun.textContent = state.runId || "";
    document.title = "报告不可用 · TapJury";
  }

  function hasRuntimeFields(value) {
    if (!value || typeof value !== "object") return false;
    return ["runtime", "model_mode", "execution_location", "execution", "mode"].some(
      (key) => value[key] !== undefined && value[key] !== null && value[key] !== ""
    );
  }

  function hasRuntimeModelRecord(value) {
    if (!value || typeof value !== "object") return false;
    if (typeof value.model_mode === "string" && value.model_mode.trim()) return true;
    const runtime = value.runtime;
    if (typeof runtime === "string" && /deepseek|jev/i.test(runtime)) return true;
    if (runtime && typeof runtime === "object") {
      if (typeof runtime.model_mode === "string" && runtime.model_mode.trim()) return true;
      if (runtime.jev === true || runtime.jev_enabled === true || runtime.jev_used === true) return true;
      const mode = runtime.mode || runtime.model_mode;
      if (typeof mode === "string" && /deepseek|jev/i.test(mode)) return true;
    }
    return false;
  }

  function normalizeRuntimeLocation(raw) {
    if (typeof raw !== "string" || !raw.trim()) return null;
    const value = raw.trim();
    const low = value.toLowerCase();
    if (/云端|隔离云|cloud|remote/.test(low)) return "隔离云浏览器";
    if (/已连接的本机|connected.?local|local.?browser/.test(low)) return "已连接的本机浏览器";
    if (/本地隔离|local.?isolated|isolated.?chrome|local.?chrome|本地.*chrome|chrome/.test(low)) return "本地隔离 Chrome";
    return value;
  }

  function runtimeKeyFor(label) {
    return String(label || "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "runtime";
  }

  function isCredentialLikeRuntimeText(text) {
    if (typeof text !== "string") return false;
    const value = text.trim();
    if (!value) return false;
    if (/^sk-/i.test(value)) return true;
    return /(?:sk-[A-Za-z0-9_-]{6,}|bearer\s+[A-Za-z0-9._~+/=-]{8,}|api[_-]?key\s*[:=]|secret\s*[:=]|password\s*[:=]|token\s*[:=])/i.test(value);
  }

  // A recorded model_mode outside the known DeepSeek/Jev modes is shown as-is
  // only when it passes the same identifier check as report build; unsafe,
  // overlong or credential-like values stay "模型模式未记录".
  function safeRecordedModelMode(raw) {
    if (typeof raw !== "string") return "";
    const value = raw.trim();
    if (!value || !/^[A-Za-z0-9_.+-]{1,40}$/.test(value)) return "";
    if (isCredentialLikeRuntimeText(value)) return "";
    const low = value.toLowerCase();
    if (low.includes("deepseek") || low.includes("jev") || low.includes("ultrafast")) return "";
    return value;
  }

  function deriveRuntimeDisplay() {
    const report = state.report && typeof state.report === "object" ? state.report : {};
    const runMeta = state.runMeta && typeof state.runMeta === "object" ? state.runMeta : {};
    const runInfo = state.runInfo && typeof state.runInfo === "object" ? state.runInfo : {};
    const sources = [report, runMeta, runInfo];
    const runtimeValues = sources
      .map((source) => source.runtime)
      .filter((value) => value !== undefined && value !== null);
    for (const value of runtimeValues) {
      if (typeof value === "string" && value.trim()) {
        const trimmed = value.trim();
        // Only an already-composed label ("本地隔离 Chrome · DeepSeek") is shown verbatim;
        // identifier-like strings go through normalization below.
        if (trimmed.length <= 120 && trimmed.includes("·")) {
          return { label: trimmed, key: runtimeKeyFor(trimmed) };
        }
      }
    }
    let location = null;
    let deepseek = false;
    let jev = false;
    let jevExplicitFalse = false;
    let fallbackText = "";
    let recordedModelMode = "";
    const visitString = (text) => {
      if (typeof text !== "string") return;
      const value = text.trim();
      if (!value) return;
      if (isCredentialLikeRuntimeText(value)) return;
      const low = value.toLowerCase();
      if (!location) {
        const normalized = normalizeRuntimeLocation(value);
        if (normalized && /chrome|云|browser|本地|本机|cloud|isolated/i.test(low)) location = normalized;
      }
      if (low.includes("deepseek")) deepseek = true;
      if (low.includes("jev") || low.includes("ultrafast")) {
        const negated = /未启用|未调用|without|no.?jev|not.?used|disabled|\boff\b/.test(low);
        if (!negated) jev = true;
      }
    };
    const visitModelModeString = (text) => {
      if (typeof text !== "string") return;
      const value = text.trim();
      if (!value || isCredentialLikeRuntimeText(value)) return;
      const low = value.toLowerCase();
      if (low.includes("deepseek")) deepseek = true;
      if (low.includes("jev") || low.includes("ultrafast")) {
        const negated = /未启用|未调用|without|no.?jev|not.?used|disabled|\boff\b/.test(low);
        if (!negated) jev = true;
      }
    };
    const visit = (value, depth, modelField) => {
      if (value === undefined || value === null || depth > 4) return;
      if (typeof value === "string") {
        if (modelField) visitModelModeString(value);
        else visitString(value);
        return;
      }
      if (Array.isArray(value)) {
        value.forEach((item) => visit(item, depth + 1, modelField));
        return;
      }
      if (typeof value !== "object") return;
      if (typeof value.label === "string" && value.label.trim()) {
        fallbackText = fallbackText || value.label.trim();
      }
      if (value.jev === true) jev = true;
      else if (value.jev === false) jevExplicitFalse = true;
      else if (value.jev !== undefined) visit(value.jev, depth + 1, false);
      if (value.jev_enabled === true || value.jev_used === true || value.jev_called === true) jev = true;
      if (value.deepseek === true) deepseek = true;
      else if (value.deepseek !== undefined && value.deepseek !== false) visit(value.deepseek, depth + 1, false);
      Object.keys(value).forEach((key) => {
        if (["jev", "deepseek", "run_id", "id", "schema_version"].includes(key)) return;
        if (value[key] !== undefined && value[key] !== null) visit(value[key], depth + 1, key === "model_mode");
      });
    };
    const captureModelMode = (source) => {
      if (!source || typeof source !== "object" || recordedModelMode) return;
      const runtime = source.runtime && typeof source.runtime === "object" ? source.runtime : null;
      const candidates = [];
      if (runtime) candidates.push(runtime.model_mode);
      candidates.push(source.model_mode);
      for (const candidate of candidates) {
        const safe = safeRecordedModelMode(candidate);
        if (safe) {
          recordedModelMode = safe;
          return;
        }
      }
    };
    sources.forEach((source) => {
      if (!source || typeof source !== "object") return;
      captureModelMode(source);
      ["runtime", "model_mode", "execution_location", "execution", "mode", "model", "models", "provider", "action_model"].forEach((key) => {
        if (source[key] !== undefined && source[key] !== null) visit(source[key], 0, key === "model_mode");
      });
    });
    if (jevExplicitFalse) jev = false;
    let modelLabel = "";
    if (jev && deepseek) modelLabel = "DeepSeek + Jev";
    else if (jev) modelLabel = "Jev";
    else if (deepseek) modelLabel = "DeepSeek";
    else if (recordedModelMode) modelLabel = recordedModelMode;
    const locLabel = location || "本地隔离 Chrome";
    // Missing model-mode record is shown as unknown; never inferred from the plan.
    const modelText = modelLabel || "模型模式未记录";
    const label = locLabel + " · " + modelText;
    return { label: label, key: runtimeKeyFor(label) };
  }

  function renderRuntimeDisplay() {
    const el = $("#report-runtime");
    if (!el) return;
    const runtime = deriveRuntimeDisplay();
    el.textContent = runtime.label;
    el.dataset.runtime = runtime.key;
  }

  function renderHeader() {
    const report = state.report;
    const product = report.product || {};
    const version = product.version ? " " + product.version : "";
    const platform = PLATFORM_LABELS[product.platform] || product.platform || "";
    const productLabel = [product.name, version.trim(), platform].filter(Boolean).join(" · ");
    const crumb = $("#crumb-product");
    if (crumb) crumb.textContent = productLabel || "报告";
    const crumbRun = $("#crumb-run-id");
    if (crumbRun) crumbRun.textContent = state.runId;
    document.title = [product.name, product.version, "报告"].filter(Boolean).join(" ") + " · TapJury";

    const encodedRun = encodeURIComponent(state.runId);
    const liveHref = "/live/" + encodedRun + "?replay=1";
    const liveLink = $("#live-link");
    if (liveLink) liveLink.setAttribute("href", liveHref);
    const topReplay = $("#top-replay-link");
    if (topReplay) topReplay.setAttribute("href", liveHref);
    const md = $("#download-md");
    if (md) md.setAttribute("href", "/runs/" + encodedRun + "/report.md");
    const json = $("#download-json");
    if (json) json.setAttribute("href", "/runs/" + encodedRun + "/report.json");
  }

  /* ------------------------------------------------------------------ */
  /* Coverage and hero                                                   */
  /* ------------------------------------------------------------------ */

  function countsData() {
    const counts = state.report.counts;
    if (!counts || typeof counts !== "object") return null;
    const keys = ["must_total", "attempted", "conclusive", "pass", "fail", "blocked", "not_run"];
    const out = {};
    for (const key of keys) {
      if (typeof counts[key] !== "number" || !Number.isFinite(counts[key])) return null;
      out[key] = counts[key];
    }
    return out;
  }

  function casesData() {
    return (state.report.cases || []).filter((item) => item && typeof item === "object");
  }

  function sessionsData() {
    return (state.report.sessions || []).filter((item) => item && typeof item === "object");
  }

  function featureCoverageData(counts) {
    if (!counts) return null;
    const raw = state.report.feature_coverage;
    if (Array.isArray(raw) && raw.length) {
      return raw
        .filter((item) => item && typeof item === "object")
        .map((item) => ({
          feature: item.feature || "未命名功能",
          must_total: Number(item.must_total) || 0,
          pass: Number(item.pass) || 0,
          fail: Number(item.fail) || 0,
          blocked: Number(item.blocked) || 0,
          not_run: Number(item.not_run) || 0,
          case_ids: Array.isArray(item.case_ids) ? item.case_ids : [],
        }));
    }
    const cases = casesData();
    if (!cases.length) {
      return counts && counts.must_total === 0 ? [] : null;
    }
    const groups = new Map();
    cases.forEach((caseItem) => {
      const feature = caseItem.feature || "未命名功能";
      if (!groups.has(feature)) {
        groups.set(feature, {
          feature: feature,
          must_total: 0,
          pass: 0,
          fail: 0,
          blocked: 0,
          not_run: 0,
          case_ids: [],
        });
      }
      const group = groups.get(feature);
      group.must_total += 1;
      if (Object.prototype.hasOwnProperty.call(group, caseItem.result)) group[caseItem.result] += 1;
      group.case_ids.push(caseItem.case_id);
    });
    return Array.from(groups.values());
  }

  function participantData() {
    const cases = casesData();
    const sessions = sessionsData();
    if (!cases.length && !sessions.length) return null;
    const plannedIds = [];
    cases.forEach((item) => {
      if (item.user_id && !plannedIds.includes(item.user_id)) plannedIds.push(item.user_id);
    });
    const startedIds = [];
    if (sessions.length) {
      sessions.forEach((session) => {
        if (session.user_id && !startedIds.includes(session.user_id)) startedIds.push(session.user_id);
      });
    } else {
      cases.forEach((item) => {
        if (item.user_id && item.result !== "NOT_RUN" && !startedIds.includes(item.user_id)) {
          startedIds.push(item.user_id);
        }
      });
    }
    return {
      planned: plannedIds.length,
      started: startedIds.filter((id) => plannedIds.includes(id)).length,
      startedIds: startedIds,
      plannedIds: plannedIds,
      sessions: sessions,
      cases: cases,
    };
  }

  function deriveExitCode(counts) {
    if (!counts) return null;
    if (counts.fail > 0) return 1;
    if (counts.must_total > 0 && counts.pass === counts.must_total) return 0;
    if (counts.blocked > 0 || counts.not_run > 0 || counts.must_total === 0) return 2;
    return null;
  }

  function renderHero(counts) {
    renderRuntimeDisplay();
    const report = state.report;
    const product = report.product || {};
    const run = report.run || {};
    const issues = state.issuesSorted;
    const cases = casesData();
    const eyebrow = $("#report-eyebrow");
    const productLine = [product.name, product.version, PLATFORM_LABELS[product.platform] || product.platform]
      .filter(Boolean)
      .join(" / ");
    if (eyebrow) eyebrow.textContent = productLine + (state.runId ? "  /  " + state.runId : "");

    const conclusion = $("#report-conclusion");
    const narrative = $("#report-narrative");
    const impact = $("#report-impact");
    let headline = "报告";
    let narrativeText = "";
    let impactText = "";
    if (!counts) {
      headline = "报告缺少计数记录";
      narrativeText = "原记录未提供完整计数；不会据此显示零缺陷或全通过。";
    } else if (counts.must_total === 0) {
      headline = "未选择必测任务";
      narrativeText = "尚未选择必测任务，请确认至少一个可观察的目标，才能判断覆盖情况。";
    } else {
      const features = [];
      casesData().forEach((item) => {
        if (item.feature && !features.includes(item.feature)) features.push(item.feature);
      });
      const participants = participantData();
      const userCount = participants ? participants.started : 0;
      const featureText = features.length ? features.join("、") : "本轮必测功能";
      narrativeText = userCount + " 名用户参与了 " + featureText + " 的试用。";
      const gaps = counts.blocked + counts.not_run;
      if (issues.length > 0) {
        headline = "先修 " + issues.length + " 项 · " + (issues[0].title || "未命名问题");
        impactText = issues[0].impact || issues[0].actual || "";
        if (gaps > 0) impactText += (impactText ? " " : "") + "另有 " + gaps + " 项需要补测。";
      } else if (counts.fail === 0 && gaps > 0) {
        headline = "已验证 " + counts.conclusive + "/" + counts.must_total + "。另 " + gaps + " 项缺少证据，仍需补测。";
      } else if (counts.fail === 0) {
        headline = counts.pass + "/" + counts.must_total + " 项必测通过。本轮未发现确认缺陷。";
      } else {
        headline = "本轮有 " + counts.fail + " 项 FAIL，但缺少可聚合的问题记录。";
      }
    }
    if (conclusion) conclusion.textContent = headline;
    if (narrative) narrative.textContent = narrativeText;
    if (impact) {
      impact.textContent = impactText;
      impact.hidden = !impactText;
    }

    const badges = $("#report-badges");
    if (badges) {
      clear(badges);
      if (report.retest_of && typeof report.retest_of === "object") {
        badges.append(h("span", { class: "badge badge-replay", text: "复测报告" }));
        if (report.retest_of.run_id) {
          badges.append(
            h(
              "a",
              { class: "badge", href: "/report/" + encodeURIComponent(report.retest_of.run_id) },
              "原运行 " + report.retest_of.run_id
            )
          );
        }
      }
      if (run.status) badges.append(h("span", { class: "badge", text: "运行状态 " + run.status }));
      if (run.interrupted) badges.append(h("span", { class: "badge badge-blocked", text: "已中断" }));
      if (run.stop_reason) badges.append(h("span", { class: "badge", text: "停止记录 " + run.stop_reason }));
      if (counts && counts.must_total > 0) {
        badges.append(
          h("span", { class: "badge " + (counts.fail > 0 ? "badge-fail" : counts.blocked + counts.not_run > 0 ? "badge-blocked" : "badge-pass") , text: counts.fail > 0 ? "有确认缺陷" : counts.blocked + counts.not_run > 0 ? "有补测缺口" : "未发现确认缺陷" })
        );
      }
    }

    const topFrames = $("#top-key-evidence-link");
    if (topFrames) topFrames.hidden = state.framesList.length === 0;
    const needsLink = $("#top-reject-link");
    if (needsLink) {
      const needs = report.needs_retest || {};
      const hasNeeds = (needs.blocked && needs.blocked.length) || (needs.not_run && needs.not_run.length);
      needsLink.hidden = !hasNeeds;
    }
  }

  function renderCoverage(counts) {
    const summary = $("#coverage-summary");
    const bar = $("#segmented-bar");
    const filters = $("#result-filters");
    const countsRow = $("#counts-row");
    const platformNote = $("#platform-note");
    const detailsBody = $("#coverage-details-body");
    const denominatorNote = $("#coverage-denominator-note");
    if (summary) clear(summary);
    if (bar) clear(bar);
    if (filters) clear(filters);
    if (countsRow) clear(countsRow);
    if (detailsBody) clear(detailsBody);

    const participants = counts ? participantData() : null;
    const coverage = featureCoverageData(counts);
    const featureTotal = coverage ? coverage.length : null;
    const featureVerified = coverage
      ? coverage.filter((item) => item.must_total > 0 && item.pass + item.fail === item.must_total).length
      : null;

    if (summary) {
      if (!counts) {
        summary.append(h("span", { class: "muted", text: "计数记录原记录未提供；不从截图数量猜测人数或功能数。" }));
      } else if (counts.must_total === 0) {
        summary.append(h("span", { class: "muted", text: "未选择必测任务（不显示通过率）。" }));
      } else {
        const metric = (label, value) =>
          h("span", { class: "coverage-metric" }, label + " ", h("strong", { text: value }));
        if (participants) {
          summary.append(metric("参与用户", participants.started + "/" + participants.planned));
        } else {
          summary.append(metric("参与用户", "原记录未提供"));
        }
        summary.append(
          metric(
            "功能已验证",
            featureTotal === null ? "原记录未提供" : featureVerified + "/" + featureTotal
          )
        );
        summary.append(metric("案例已验证", counts.conclusive + "/" + counts.must_total));
        summary.append(metric("已尝试", counts.attempted + "/" + counts.must_total));
        summary.append(metric("通过", counts.pass + "/" + counts.must_total));
      }
    }
    if (denominatorNote) {
      denominatorNote.textContent =
        counts && counts.must_total > 0
          ? "分母：本轮必测任务 " + counts.must_total + " 项；每个 case_id 只计一次"
          : "";
    }

    if (counts && counts.must_total > 0) {
      RESULT_ORDER.forEach((result) => {
        const count = counts[result.toLowerCase()] || 0;
        if (bar) {
          if (count > 0) {
            const pct = (count / counts.must_total) * 100;
            const seg = h("div", {
              class: "segment segment-" + result.toLowerCase().replace("_", "-").replace("not-run", "not-run"),
              style: "width:" + pct.toFixed(4) + "%",
              dataset: { result: result, count: String(count) },
              title: RESULT_LABELS[result] + " " + count,
            });
            if (result === "NOT_RUN") seg.className = "segment segment-not-run";
            bar.append(seg);
          } else if (bar) {
            bar.append(h("div", { class: "segment segment-zero", dataset: { result: result } }));
          }
        }
        if (filters) {
          const active = state.resultFilter === result;
          const filterButton = h("button", {
            type: "button",
            class: "result-filter",
            "aria-pressed": active ? "true" : "false",
            dataset: { result: result },
            onclick: () => setResultFilter(result),
          }, RESULT_LABELS[result] + " " + count);
          filters.append(filterButton);
        }
        if (countsRow) {
          const countItem = h(
            "span",
            { class: "count-item", dataset: { result: result } },
            h("span", { class: "count-label", text: result }),
            h("span", { text: String(count) })
          );
          countsRow.append(countItem);
        }
      });
      if (filters) {
        if (state.resultFilter) {
          filters.append(
            h("button", {
              type: "button",
              class: "result-filter clear-filter",
              id: "clear-result-filter",
              onclick: () => setResultFilter(null),
            }, "清除筛选")
          );
        }
      }
    } else if (filters) {
      filters.append(h("span", { class: "muted", text: "无可筛选的必测结果。" }));
    }

    if (platformNote) {
      const ps = state.report.platform_support;
      if (ps && typeof ps === "object") {
        const tested = [];
        const unverified = [];
        ["web", "desktop", "android", "ios"].forEach((key) => {
          const label = PLATFORM_LABELS[key] || key;
          if (ps[key] === "tested_in_this_run") tested.push(label);
          else unverified.push(label);
        });
        platformNote.textContent =
          (tested.length
            ? "本轮实测：" + tested.join("、") + " · "
            : "本轮没有可宣称已验证的平台 · ") +
          (unverified.length ? unverified.join("、") + " 未验证" : "其他平台无记录") +
          "；平台实测不代表全部功能通过。";
      } else {
        platformNote.textContent = "平台支持信息：原记录未提供。";
      }
    }

    if (detailsBody) {
      if (!counts) {
        detailsBody.append(h("p", { class: "muted", text: "计数与分母：原记录未提供，不从截图数量猜测人数或功能数。" }));
      } else if (coverage && coverage.length) {
        const table = h(
          "table",
          { class: "coverage-table" },
          h(
            "thead",
            {},
            h("tr", {}, ["功能", "必测（分母）", "PASS", "FAIL", "BLOCKED", "NOT_RUN", "验证状态"].map((t) => h("th", { scope: "col", text: t })))
          ),
          h(
            "tbody",
            {},
            coverage.map((item) => {
              const conclusive = item.pass + item.fail;
              const status = item.must_total === 0
                ? "无必测"
                : conclusive === item.must_total
                ? (item.fail > 0 ? "已验证（有失败）" : "已验证")
                : "部分验证";
              return h(
                "tr",
                {},
                h("td", { text: item.feature }),
                h("td", { text: String(item.must_total) }),
                h("td", { text: String(item.pass) }),
                h("td", { text: String(item.fail) }),
                h("td", { text: String(item.blocked) }),
                h("td", { text: String(item.not_run) }),
                h("td", { text: status })
              );
            })
          )
        );
        detailsBody.append(h("div", { class: "table-wrap" }, table));
      } else {
        detailsBody.append(h("p", { class: "muted", text: counts && counts.must_total === 0 ? "未选择必测任务。" : "功能覆盖：原记录未提供。" }));
      }
      const participantsHeading = h("h3", { text: "参与用户与关联任务" });
      detailsBody.append(participantsHeading);
      if (!counts) {
        detailsBody.append(h("p", { class: "muted", text: "参与用户：原记录未提供。" }));
      } else if (participants && (participants.plannedIds.length || participants.sessions.length)) {
        const list = h("ul", {});
        participants.plannedIds.forEach((userId) => {
          const caseItem = participants.cases.find((item) => item.user_id === userId) || {};
          const session = participants.sessions.find((item) => item.user_id === userId);
          const started = participants.startedIds.includes(userId);
          const tasks = participants.cases
            .filter((item) => item.user_id === userId)
            .map((item) => item.case_id + "（" + item.result + "）")
            .join("、");
          const identityRecord =
            caseItem.user_name || typeof caseItem.user_short_name === "string"
              ? caseItem
              : session || caseItem;
          const detail = [
            started ? "已开始" : "未开始",
            session ? "会话 " + (session.status || "未知") + " · " + (session.steps || 0) + " 步" : "无会话记录",
            tasks ? "任务 " + tasks : "无关联任务",
          ].filter(Boolean);
          list.append(
            h(
              "li",
              {},
              userChip(
                userId,
                identityRecord.user_name || "",
                participants.plannedIds.indexOf(userId) + 1,
                identityRecord.user_short_name,
                identityRecord.user_role
              ),
              " " + detail.join(" · ")
            )
          );
        });
        detailsBody.append(list);
      } else {
        detailsBody.append(h("p", { class: "muted", text: "参与用户：原记录未提供。" }));
      }
    }
  }

  function setResultFilter(result) {
    state.resultFilter = result;
    renderCoverage(countsData());
    renderCaseList();
  }

  /* ------------------------------------------------------------------ */
  /* Issue list                                                          */
  /* ------------------------------------------------------------------ */

  function sortIssues(rawIssues) {
    const list = (rawIssues || [])
      .filter((item) => item && typeof item === "object")
      .map((item, index) => ({ item: item, index: index }));
    list.sort((a, b) => {
      const pa = PRIORITY_ORDER[a.item.priority];
      const pb = PRIORITY_ORDER[b.item.priority];
      const ra = pa === undefined ? 9 : pa;
      const rb = pb === undefined ? 9 : pb;
      if (ra !== rb) return ra - rb;
      return a.index - b.index;
    });
    return list.map((entry) => entry.item);
  }

  function evidenceChip(evidenceId) {
    const id = String(evidenceId || "");
    const evidence = state.evidenceById.get(id);
    const chip = h("button", {
      type: "button",
      class: "evidence-chip" + (!evidence || !evidence.path ? " unavailable" : ""),
      dataset: { evidenceId: id },
      title: evidence && evidence.path ? "跳转到证据 " + id : "证据 " + id + "（证据不可用）",
      onclick: () => jumpToEvidence(id),
    }, id);
    return chip;
  }

  function jumpToEvidence(evidenceId) {
    const target = document.getElementById("evidence-" + evidenceId);
    if (!target) {
      toast("未找到证据 " + evidenceId);
      return;
    }
    target.scrollIntoView({ block: "start" });
    target.classList.add("highlight");
    window.setTimeout(() => target.classList.remove("highlight"), 2200);
  }

  function frameCard(frame, roleLabel) {
    const card = h("figure", { class: "frame-card", dataset: { frameRole: roleLabel } });
    const stepBits = ["第 " + textOrDash(frame.step) + " 步", frame.offsetText, frame.evidenceId ? "证据 " + frame.evidenceId : "步骤快照"]
      .filter(Boolean)
      .join(" · ");
    card.append(
      h(
        "div",
        { class: "frame-card-head" },
        h("strong", { text: roleLabel }),
        h("span", { class: "mono", text: stepBits })
      )
    );
    const imageWrap = h("div", { class: "frame-image-wrap" });
    const url = frame.path ? runFileUrl(frame.path) : null;
    if (url) {
      const img = h("img", {
        src: url,
        alt: roleLabel + " · 第 " + textOrDash(frame.step) + " 步真实截图",
      });
      img.addEventListener("error", () => {
        clear(imageWrap);
        imageWrap.append(
          h("div", { class: "frame-placeholder", text: "证据不可用（图像无法读取）" })
        );
      });
      imageWrap.append(img);
    } else {
      imageWrap.append(h("div", { class: "frame-placeholder", text: "证据不可用" }));
    }
    card.append(imageWrap);
    const caption = h("figcaption", {});
    if (frame.observationText) {
      caption.append(
        h("div", { class: "frame-summary", text: "可见文本：" + compactText(frame.observationText, 260) })
      );
    }
    if (frame.evidenceSummary) {
      caption.append(
        h("div", { class: "frame-summary", text: "证据摘要：" + compactText(frame.evidenceSummary, 260) })
      );
    }
    if (!frame.observationText && !frame.evidenceSummary) {
      caption.append(h("div", { class: "frame-summary", text: "证据不可用或缺少文字摘要。" }));
    }
    card.append(caption);
    return card;
  }

  function renderFrameBlock(frames) {
    const block = h("div", { class: "frame-block", dataset: { caseId: frames.caseId } });
    const head = h(
      "div",
      { class: "frame-block-head" },
      h("h3", { text: frames.caseId + " · " + (frames.caseTitle || "失败任务") }),
      frames.userName || frames.userShortName || frames.userId
        ? userChip(frames.userId, frames.userName, 1, frames.userShortName, frames.userRole)
        : null,
      h("span", { class: "badge", text: frames.source === "trace" ? "步骤快照 · 来自轨迹" : "证据对照" })
    );
    block.append(head);
    block.append(h("p", { class: "frame-timeline", text: "步骤：" + frames.timeline }));
    const compare = h("div", { class: "frame-compare" });
    compare.append(frameCard(frames.save, "保存时"));
    compare.append(frameCard(frames.reopen, "重开后"));
    block.append(compare);
    if (frames.diff) {
      block.append(
        h(
          "div",
          { class: "frame-diff", dataset: { diff: frames.diff } },
          h("strong", { text: "变化 " }),
          h("span", { text: frames.diff })
        )
      );
    } else {
      block.append(
        h("p", { class: "field-help", text: "未能从两帧可见文字中提取可靠差异；已保留两帧摘要与原始截图，请对照原图。" })
      );
    }
    if (!frames.close) {
      block.append(
        h("p", { class: "field-help", text: "此对照来自报告证据编号；旧运行缺少完整关闭步骤事件时只显示保存与重开两帧。" })
      );
    }
    return block;
  }

  function renderIssueDetail(issue) {
    const detail = h("div", {
      class: "issue-detail",
      id: "issue-detail-" + String(issue.id || "").replace(/[^A-Za-z0-9_-]/g, "_"),
      hidden: !state.expandedIssues.has(issue.id),
    });
    const affectedCases = Array.isArray(issue.affected_cases) ? issue.affected_cases : [];
    const affectedUsers = Array.isArray(issue.affected_users) ? issue.affected_users : [];
    const caseLabels = affectedCases.map((caseId) => {
      const caseItem = state.casesById.get(caseId);
      if (!caseItem) return String(caseId);
      const label = userLabel(recordIdentity(caseItem));
      return caseId + (label ? "（" + label + "，" + caseItem.result + "）" : "");
    });
    const field = (label, value, full) => {
      if (!value) return null;
      return h(
        "div",
        { class: "detail-field" + (full ? " detail-full" : "") },
        h("dt", { text: label }),
        h("dd", { text: value })
      );
    };
    const dl = h(
      "dl",
      { class: "detail-grid" },
      field("用户影响", issue.impact || ""),
      field("预期", issue.expected || ""),
      field("实际", issue.actual || ""),
      field("修复目标", issue.fix_goal || ""),
      field("建议", issue.recommendation || "", true),
      field("触发条件", issue.trigger_condition || ""),
      field("复测方式", issue.retest_method || "", true)
    );
    detail.append(dl);

    const metaStrip = h("div", { class: "issue-meta-strip" });
    metaStrip.append(
      h("span", { text: "影响：" + affectedUsers.length + " 名用户 / " + affectedCases.length + " 个任务 / 本轮观察到 " + (issue.observation_count || 0) + " 次" })
    );
    if (issue.signature) metaStrip.append(h("span", { class: "mono", text: "签名：" + issue.signature }));
    if (issue.retest && typeof issue.retest === "object") {
      metaStrip.append(
        h("span", { text: "复测：" + (issue.retest.of_run_id || "") + " · 原结果 " + (issue.retest.original_result || "") + " · " + (COMPARISON_STATUS_LABELS[issue.retest.status] || issue.retest.status || "") })
      );
    } else if (issue.new_in_retest) {
      metaStrip.append(h("span", { text: "复测：新增问题（原运行未记录）" }));
    }
    detail.append(metaStrip);

    if (affectedUsers.length) {
      const chips = h("div", { class: "chip-list" }, h("span", { class: "muted", text: "关联用户：" }));
      affectedUsers.forEach((userId, index) => {
        chips.append(userChipForUser(userId, "", index + 1));
      });
      chips.append(h("span", { class: "muted", text: "关联任务：" + (caseLabels.join("、") || "无") }));
      detail.append(chips);
    }

    const evidenceIds = Array.isArray(issue.evidence) ? issue.evidence : [];
    const evRow = h("div", { class: "chip-list" }, h("span", { class: "muted", text: "证据引用：" }));
    if (evidenceIds.length) {
      evidenceIds.forEach((id) => evRow.append(evidenceChip(id)));
    } else {
      evRow.append(h("span", { class: "muted", text: "无" }));
    }
    detail.append(evRow);

    const steps = Array.isArray(issue.repro_steps) ? issue.repro_steps : [];
    detail.append(h("h3", { class: "detail-subtitle", text: "复现步骤与时间线" }));
    if (steps.length) {
      const timeline = h("ol", { class: "timeline" });
      steps.forEach((step) => {
        const offset = offsetText(step.offset_s);
        const timeLabel = [offset, "第 " + textOrDash(step.step) + " 步"].filter(Boolean).join(" · ");
        timeline.append(
          h(
            "li",
            {},
            h("span", { class: "step-time mono", text: timeLabel }),
            h(
              "span",
              { class: "step-text" },
              step.evidence_id ? evidenceChip(step.evidence_id) : null,
              " " + (step.text || "")
            )
          )
        );
      });
      detail.append(timeline);
    } else {
      detail.append(h("p", { class: "muted", text: "没有可用的复现步骤记录。" }));
    }

    affectedCases.forEach((caseId) => {
      const frames = state.framesByCase.get(caseId);
      if (frames) {
        const jump = h(
          "button",
          {
            type: "button",
            class: "secondary-button",
            dataset: { jumpFrames: caseId },
            onclick: () => {
              const target = document.querySelector('.frame-block[data-case-id="' + caseId + '"]');
              if (target) {
                target.scrollIntoView({ block: "start" });
                target.classList.add("highlight");
                window.setTimeout(() => target.classList.remove("highlight"), 2200);
              }
            },
          },
          "查看 " + caseId + " 保存与重开对照"
        );
        detail.append(h("div", { class: "chip-list" }, jump));
      }
    });
    return detail;
  }

  function renderIssues() {
    const list = $("#issue-list");
    const empty = $("#issue-empty");
    const filters = $("#issue-filters");
    if (!list) return;
    if (filters) {
      clear(filters);
      const allIssues = state.issuesSorted;
      const counts = { P0: 0, P1: 0, P2: 0 };
      allIssues.forEach((issue) => {
        if (counts[issue.priority] !== undefined) counts[issue.priority] += 1;
      });
      const options = [["all", "全部", allIssues.length], ["P0", "P0", counts.P0], ["P1", "P1", counts.P1], ["P2", "P2", counts.P2]];
      options.forEach(([value, label, count]) => {
        filters.append(
          h("button", {
            type: "button",
            class: "chip",
            "aria-pressed": state.priorityFilter === value ? "true" : "false",
            dataset: { priority: value },
            onclick: () => {
              state.priorityFilter = value;
              renderIssues();
            },
          }, label + " " + count)
        );
      });
    }
    clear(list);
    const filtered = state.issuesSorted.filter((issue) => {
      if (state.priorityFilter !== "all" && issue.priority !== state.priorityFilter) return false;
      if (state.statusFilter && issue.status !== state.statusFilter) return false;
      return true;
    });
    if (!filtered.length) {
      if (empty) {
        empty.hidden = false;
        empty.textContent = state.issuesSorted.length
          ? "当前筛选下没有问题。清除筛选可回到原列表。"
          : "本轮没有确认缺陷。";
      }
      return;
    }
    if (empty) empty.hidden = true;
    filtered.forEach((issue) => {
      const issueId = String(issue.id || "");
      const detailId = "issue-detail-" + issueId.replace(/[^A-Za-z0-9_-]/g, "_");
      const expanded = state.expandedIssues.has(issueId);
      const checkbox = h("input", {
        type: "checkbox",
        class: "handle-toggle",
        checked: Boolean(issue.handled),
        dataset: { key: issueId },
        "aria-label": "标记 " + issueId + " 为已处理",
      });
      const handleStatus = h("span", { class: "muted handle-status", dataset: { key: issueId } });
      checkbox.addEventListener("change", () => toggleHandled(issueId, checkbox, handleStatus, "issue"));
      const toggle = h(
        "button",
        {
          type: "button",
          class: "issue-toggle",
          id: "issue-toggle-" + issueId.replace(/[^A-Za-z0-9_-]/g, "_"),
          "aria-expanded": expanded ? "true" : "false",
          "aria-controls": detailId,
        },
        issueId + " · " + (issue.title || "未命名问题")
      );
      const detail = renderIssueDetail(issue);
      toggle.addEventListener("click", () => {
        const open = detail.hidden;
        detail.hidden = !open;
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
        if (open) state.expandedIssues.add(issueId);
        else state.expandedIssues.delete(issueId);
      });
      const evidenceButton = h("button", {
        type: "button",
        class: "secondary-button issue-evidence-button",
        onclick: () => {
          if (detail.hidden) {
            detail.hidden = false;
            toggle.setAttribute("aria-expanded", "true");
            state.expandedIssues.add(issueId);
          }
          const firstFrames = (issue.affected_cases || []).find((caseId) => state.framesByCase.has(caseId));
          if (firstFrames) {
            const section = $("#key-frames");
            if (section) section.scrollIntoView({ block: "start" });
          } else {
            detail.scrollIntoView({ block: "start" });
          }
        },
      }, "查看证据");
      const retestButton = h("button", {
        type: "button",
        class: "secondary-button retest-button",
        dataset: { issueId: issueId },
        onclick: () => openRetestDialog(issue),
      }, "复测这一项");
      const status = h("span", {
        class: "badge",
        dataset: { issueStatus: issue.status || "open" },
        text: ISSUE_STATUS_LABELS[issue.status] || issue.status || "待复测",
      });
      const category = h("span", { class: "badge", text: categoryLabel(issue.category) });
      const priority = h("span", {
        class: "badge badge-priority " + priorityClass(issue.priority),
        text: issue.priority || "P?",
      });
      const summary = h(
        "div",
        { class: "issue-summary" },
        h("label", { class: "handle-label" }, checkbox, " 已处理"),
        priority,
        category,
        toggle,
        status
      );
      const meta = h(
        "p",
        { class: "issue-meta-line" },
        h("span", { text: (issue.affected_users || []).length + " 名用户 · " + (issue.affected_cases || []).length + " 个任务 · " + (issue.observation_count || 0) + " 次观察" }),
        h("span", {}, handleStatus),
        h("span", { class: "chip-list" }, evidenceButton, retestButton)
      );
      const card = h(
        "article",
        {
          class: "issue-card",
          id: "issue-" + issueId.replace(/[^A-Za-z0-9_-]/g, "_"),
          dataset: { issueId: issueId, priority: issue.priority || "" },
        },
        summary,
        meta,
        detail
      );
      list.append(card);
    });
  }

  function renderKeyFrames() {
    const section = $("#key-frames");
    const list = $("#key-frames-list");
    if (!section || !list) return;
    clear(list);
    if (!state.framesList.length) {
      section.hidden = true;
      return;
    }
    section.hidden = false;
    state.framesList.forEach((frames) => list.append(renderFrameBlock(frames)));
  }

  /* ------------------------------------------------------------------ */
  /* Handled                                                             */
  /* ------------------------------------------------------------------ */

  async function toggleHandled(key, checkbox, statusEl, kind) {
    const desired = checkbox.checked;
    checkbox.disabled = true;
    if (statusEl) statusEl.textContent = "正在保存处理标记…";
    try {
      const { response, data } = await fetchJSON(
        "/api/runs/" + encodeURIComponent(state.runId) + "/handle",
        {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({ issue_id: key, handled: desired }),
        }
      );
      if (!response.ok || !data || data.ok !== true) {
        throw new Error(apiErrorDetail(data, response));
      }
      const finalHandled = typeof data.handled === "boolean" ? data.handled : desired;
      checkbox.checked = finalHandled;
      if (kind === "ux") {
        const item = (state.report.ux_findings || []).find((u) => u && u.id === key);
        if (item) item.handled = finalHandled;
      } else {
        const item = (state.report.issues || []).find((i) => i && i.id === key);
        if (item) item.handled = finalHandled;
      }
      if (statusEl) {
        statusEl.textContent = finalHandled
          ? "已记录为已处理（不改变失败结论与复测状态）"
          : "已取消处理标记（不改变失败结论与复测状态）";
      }
      toast(key + (finalHandled ? " 已标记为已处理" : " 已取消处理标记"));
    } catch (err) {
      checkbox.checked = !desired;
      const detail = err instanceof Error ? err.message : String(err);
      if (statusEl) statusEl.textContent = "更新失败：" + detail + "；已恢复原勾选。";
      toast("处理标记更新失败：" + detail);
    } finally {
      checkbox.disabled = false;
    }
  }

  /* ------------------------------------------------------------------ */
  /* UX, needs retest, explore                                           */
  /* ------------------------------------------------------------------ */

  function renderUx() {
    const list = $("#ux-list");
    const empty = $("#ux-empty");
    if (!list) return;
    clear(list);
    const findings = (state.report.ux_findings || []).filter((item) => item && typeof item === "object");
    if (!findings.length) {
      if (empty) empty.hidden = false;
      return;
    }
    if (empty) empty.hidden = true;
    findings.forEach((finding) => {
      const key = String(finding.id || "");
      const checkbox = h("input", {
        type: "checkbox",
        class: "handle-toggle",
        checked: Boolean(finding.handled),
        dataset: { key: key },
        "aria-label": "标记体验观察 " + key + " 为已处理",
      });
      const statusEl = h("span", { class: "muted handle-status", dataset: { key: key } });
      checkbox.addEventListener("change", () => toggleHandled(key, checkbox, statusEl, "ux"));
      const stepLabel = Number.isInteger(finding.step) ? "第 " + finding.step + " 步" : "步骤未记录";
      const head = h(
        "div",
        { class: "ux-head" },
        h("label", { class: "handle-label" }, checkbox, " 已处理"),
        h("span", { class: "badge", text: key }),
        h("h3", { text: finding.title || "体验观察" }),
        finding.evidence_id ? evidenceChip(finding.evidence_id) : null
      );
      const meta = h(
        "p",
        { class: "ux-meta" },
        "任务 " + String(finding.case_id || "") + " · " + stepLabel + " · 单列体验观察，不计入确认缺陷",
        h("span", {}, " "),
        statusEl
      );
      list.append(
        h(
          "article",
          { class: "ux-card", id: "ux-" + key.replace(/[^A-Za-z0-9_-]/g, "_"), dataset: { uxId: key } },
          head,
          meta,
          h("p", { class: "ux-detail", text: finding.detail || "" })
        )
      );
    });
  }

  function renderNeedsRetest() {
    const body = $("#needs-retest-body");
    if (!body) return;
    clear(body);
    const needs = state.report.needs_retest && typeof state.report.needs_retest === "object"
      ? state.report.needs_retest
      : {};
    const blocked = Array.isArray(needs.blocked) ? needs.blocked.filter(Boolean) : [];
    const notRun = Array.isArray(needs.not_run) ? needs.not_run.filter(Boolean) : [];
    if (!blocked.length && !notRun.length) {
      body.append(h("p", { class: "empty-note", text: "没有受阻或未开始的必测任务。" }));
      return;
    }
    if (blocked.length) {
      const group = h("div", { class: "needs-group" }, h("h3", { text: "BLOCKED · 已尝试，证据不足或受阻（" + blocked.length + "）" }));
      blocked.forEach((item) => {
        const caseItem = state.casesById.get(item.case_id) || {};
        const missing = Array.isArray(item.missing) ? item.missing.filter(Boolean) : [];
        const suggestion = missing.length ? missing.join("；") : (item.reason || "缺少判定所需的证据或条件");
        const card = h(
          "article",
          { class: "needs-item", dataset: { caseId: item.case_id || "", result: "BLOCKED" } },
          h(
            "div",
            { class: "case-summary" },
            h("h4", { text: item.case_id + " · " + (caseItem.title || "受阻任务") }),
            caseItem.user_id
              ? userChip(caseItem.user_id, caseItem.user_name || "", 1, caseItem.user_short_name, caseItem.user_role)
              : null,
            h("span", { class: "badge badge-blocked", text: "BLOCKED" })
          ),
          h("p", { text: "原因：" + (item.reason || "无法验证") }),
          missing.length ? h("ul", {}, missing.map((text) => h("li", { text }))) : null,
          h("p", { class: "detail-field" }, h("strong", { text: "补测建议：" }), suggestion),
          h("p", { class: "field-help", text: "不生成缺陷，不因部分可见结果改判通过；满足恢复条件后复测 " + item.case_id + "。" })
        );
        group.append(card);
      });
      body.append(group);
    }
    if (notRun.length) {
      const group = h("div", { class: "needs-group" }, h("h3", { text: "NOT_RUN · 计划中尚未开始（" + notRun.length + "）" }));
      notRun.forEach((item) => {
        const caseItem = state.casesById.get(item.case_id) || {};
        group.append(
          h(
            "article",
            { class: "needs-item", dataset: { caseId: item.case_id || "", result: "NOT_RUN" } },
            h(
              "div",
              { class: "case-summary" },
              h("h4", { text: item.case_id + " · " + (caseItem.title || "未测任务") }),
              caseItem.user_id
                ? userChip(caseItem.user_id, caseItem.user_name || "", 1, caseItem.user_short_name, caseItem.user_role)
                : null,
              h("span", { class: "badge badge-not-run", text: "NOT_RUN" })
            ),
            h("p", { text: "原因：" + (item.reason || "停止时尚未开始") }),
            h("p", { class: "field-help", text: "启动条件：确认测试范围后可重新发起；未测项不生成虚构截图。" })
          )
        );
      });
      body.append(group);
    }
  }

  function renderExplore() {
    const body = $("#explore-body");
    if (!body) return;
    clear(body);
    const scope = state.report.scope && typeof state.report.scope === "object" ? state.report.scope : {};
    const explore = Array.isArray(scope.explore) ? scope.explore.filter(Boolean) : [];
    const findings = Array.isArray(state.report.explore_findings)
      ? state.report.explore_findings.filter(Boolean)
      : [];
    if (!explore.length && !findings.length) {
      body.append(h("p", { class: "empty-note", text: "本轮没有探索任务；没有新增候选。" }));
      return;
    }
    const list = h("ul", { class: "docs-links" });
    explore.forEach((item) => {
      const finding = findings.find((f) => f && f.case_id === item.case_id);
      let text = String(item.case_id || "") + " · " + (item.title || "") + " · " + (item.selected ? "本轮已选" : "本轮未选") + "，不计入必测。";
      if (finding) {
        text += " 探索结果：" + (finding.result || "") + " · " + (finding.reason || "") + "（探索发现单列，不计入确认缺陷清单和必测分母）";
      } else {
        text += " 没有新增候选。";
      }
      list.append(h("li", { text }));
    });
    findings.forEach((finding) => {
      if (explore.some((item) => item.case_id === finding.case_id)) return;
      list.append(
        h("li", { text: (finding.case_id || "") + " · " + (finding.title || "") + " · 探索发现：" + (finding.reason || "") })
      );
    });
    body.append(list);
  }

  /* ------------------------------------------------------------------ */
  /* Cases, evidence, comparison, retests, details                       */
  /* ------------------------------------------------------------------ */

  function renderCaseList() {
    const list = $("#case-list");
    const status = $("#task-filter-status");
    if (!list) return;
    clear(list);
    const cases = casesData();
    if (!cases.length) {
      list.append(h("p", { class: "empty-note", text: "尚未选择必测任务。" }));
      if (status) status.textContent = "";
      return;
    }
    const filtered = state.resultFilter
      ? cases.filter((item) => item.result === state.resultFilter)
      : cases;
    const order = { FAIL: 0, BLOCKED: 1, NOT_RUN: 2, PASS: 3 };
    const ordered = filtered.slice().sort((a, b) => (order[a.result] ?? 9) - (order[b.result] ?? 9));
    if (status) {
      status.textContent = state.resultFilter
        ? "筛选：" + state.resultFilter + "（" + ordered.length + " 项）；分母仍为 " + (countsData() ? countsData().must_total : cases.length) + " 项"
        : "共 " + cases.length + " 项必测";
    }
    if (!ordered.length) {
      list.append(h("p", { class: "empty-note", text: "当前筛选下没有任务。清除筛选可回到原列表。" }));
      return;
    }
    ordered.forEach((caseItem) => {
      const caseId = String(caseItem.case_id || "");
      const evidenceIds = Array.isArray(caseItem.evidence) ? caseItem.evidence : [];
      const issueIds = Array.isArray(caseItem.issue_ids) ? caseItem.issue_ids : [];
      const uxIds = Array.isArray(caseItem.ux_finding_ids) ? caseItem.ux_finding_ids : [];
      const session = sessionsData().find((item) => item.case_id === caseId);
      const result = caseItem.result || "UNKNOWN";
      const summary = h(
        "div",
        { class: "case-summary" },
        h("h3", { text: caseId + " · " + (caseItem.title || "") }),
        userChip(caseItem.user_id, caseItem.user_name, 1, caseItem.user_short_name, caseItem.user_role),
        h("span", { class: "badge " + resultClass(result), text: result })
      );
      const metaBits = [
        "功能：" + (caseItem.feature || "未记录"),
        "优先级：" + (caseItem.priority || "未记录"),
        "尝试：" + textOrDash(caseItem.attempts),
      ];
      if (session) metaBits.push("会话：" + (session.status || "未知") + " · " + (session.steps || 0) + " 步 · 截图 " + (session.screenshot_count || 0) + " 张");
      const meta = h("p", { class: "case-meta", text: metaBits.join(" · ") });
      const reason = h("p", {}, h("strong", { text: "判定原因：" }), caseItem.reason || "未记录");
      const chips = h("div", { class: "chip-list" });
      chips.append(h("span", { class: "muted", text: "证据：" }));
      if (evidenceIds.length) evidenceIds.forEach((id) => chips.append(evidenceChip(id)));
      else chips.append(h("span", { class: "muted", text: result === "NOT_RUN" ? "无（未测项不生成虚构截图）" : "无" }));
      if (issueIds.length) {
        chips.append(h("span", { class: "muted", text: "关联问题：" }));
        issueIds.forEach((id) => chips.append(h("span", { class: "badge", text: id })));
      }
      if (uxIds.length) {
        chips.append(h("span", { class: "muted", text: "体验观察：" }));
        uxIds.forEach((id) => chips.append(h("span", { class: "badge", text: id })));
      }
      const details = h("details", { class: "case-details" }, h("summary", { text: "查看任务详情、判据与轨迹" }));
      const acceptance = caseItem.acceptance && typeof caseItem.acceptance === "object" ? caseItem.acceptance : {};
      const missing = Array.isArray(caseItem.missing) ? caseItem.missing.filter(Boolean) : [];
      const detailGrid = h(
        "dl",
        { class: "case-detail-grid" },
        h("div", {}, h("dt", { text: "目标" }), h("dd", { text: caseItem.goal || "—" })),
        h("div", {}, h("dt", { text: "前置条件" }), h("dd", { text: caseItem.preconditions || "—" })),
        h("div", {}, h("dt", { text: "可见预期" }), h("dd", { text: acceptance.pass_when || "—" })),
        h("div", {}, h("dt", { text: "失败反例" }), h("dd", { text: acceptance.fail_when || "—" })),
        h("div", {}, h("dt", { text: "阻塞条件" }), h("dd", { text: acceptance.blocked_when || "—" })),
        h("div", {}, h("dt", { text: "缺失条件" }), h("dd", { text: missing.length ? missing.join("；") : "无" })),
        h("div", {}, h("dt", { text: "操作者结束" }), h("dd", { text: caseItem.operator ? [(caseItem.operator.finished_by || ""), caseItem.operator.summary || ""].filter(Boolean).join(" · ") || "—" : "—" })),
        h("div", {}, h("dt", { text: "轨迹（步骤快照）" }), h("dd", {}, caseItem.trace ? h("a", { href: runFileUrl(caseItem.trace) || "#", target: "_blank", rel: "noopener" }, caseItem.trace) : "无轨迹记录"))
      );
      details.append(detailGrid);
      list.append(
        h(
          "article",
          { class: "case-card", id: "case-" + caseId.replace(/[^A-Za-z0-9_-]/g, "_"), dataset: { caseId: caseId, result: result } },
          summary,
          meta,
          reason,
          chips,
          details
        )
      );
    });
  }

  function markEvidenceUnavailable(evidenceId) {
    state.unavailableEvidence.add(evidenceId);
    const item = state.evidenceById.get(evidenceId);
    if (item) item.path = null;
    renderEvidenceGap();
    const existing = document.getElementById("evidence-" + evidenceId);
    if (existing) existing.classList.add("unavailable");
  }

  function renderEvidenceGap() {
    const gap = $("#evidence-gap");
    if (!gap) return;
    const evidence = (state.report.evidence || []).filter((item) => item && typeof item === "object");
    const missing = evidence.filter((item) => !item.path || state.unavailableEvidence.has(item.id));
    if (!missing.length) {
      gap.hidden = true;
      clear(gap);
      return;
    }
    gap.hidden = false;
    clear(gap);
    gap.textContent =
      "证据缺口：" + missing.map((item) => item.id).join("、") + "（截图缺失或无法读取，显示“证据不可用”，不提供未脱敏原件）";
  }

  function renderEvidence() {
    const list = $("#evidence-list");
    if (!list) return;
    clear(list);
    const evidence = (state.report.evidence || []).filter((item) => item && typeof item === "object");
    if (!evidence.length) {
      list.append(h("p", { class: "empty-note", text: "本轮没有证据条目。" }));
      renderEvidenceGap();
      return;
    }
    evidence.forEach((item) => {
      const evidenceId = String(item.id || "");
      const safePath = typeof item.path === "string" && item.path ? safeRelativePath(item.path) : null;
      const url = safePath ? runFileUrl(safePath) : null;
      const article = h(
        "article",
        {
          class: "evidence-item" + (url ? "" : " unavailable"),
          id: "evidence-" + evidenceId,
          dataset: { evidenceId: evidenceId, caseId: item.case_id || "" },
        }
      );
      if (!url) state.unavailableEvidence.add(evidenceId);
      const identityLabel = userLabel(userPartsForId(item.user_id, item.case_id));
      const head = h(
        "div",
        { class: "case-summary" },
        h("h3", { class: "mono", text: evidenceId }),
        h("span", { class: "badge", text: item.checkpoint || "observation" }),
        h("span", {
          class: "muted",
          text: [String(item.case_id || ""), identityLabel, "第 " + textOrDash(item.step) + " 步"]
            .filter(Boolean)
            .join(" · "),
        })
      );
      const body = h("div", { class: "evidence-body" });
      const thumb = h("div", { class: "evidence-thumb" });
      if (url) {
        const img = h("img", {
          src: url,
          alt: "证据 " + evidenceId + " 第 " + textOrDash(item.step) + " 步截图",
        });
        img.addEventListener("error", () => {
          clear(thumb);
          thumb.append(h("div", { class: "frame-placeholder", text: "证据不可用（图像无法读取）" }));
          article.classList.add("unavailable");
          markEvidenceUnavailable(evidenceId);
        });
        thumb.append(img);
      } else {
        thumb.append(h("div", { class: "frame-placeholder", text: "证据不可用" }));
      }
      const info = h("div", {});
      const summary = h("p", { class: "evidence-summary", text: item.summary || "（无摘要）" });
      info.append(summary);
      info.append(
        h(
          "p",
          { class: "evidence-meta" },
          url
            ? h("a", { href: url, target: "_blank", rel: "noopener" }, "查看原图")
            : h("span", { class: "muted", text: "证据不可用（不提供未脱敏原件）" }),
          h("span", { class: "muted", text: "脱敏：" + (item.redacted ? "是" : "记录未标注") })
        )
      );
      body.append(thumb, info);
      article.append(head, body);
      list.append(article);
    });
    renderEvidenceGap();
  }

  function comparisonStatusLabel(status) {
    return COMPARISON_STATUS_LABELS[status] || status || "未记录";
  }

  function renderComparison() {
    const section = $("#comparison-section");
    const body = $("#comparison-body");
    if (!section || !body) return;
    clear(body);
    const comparison = Array.isArray(state.report.comparison)
      ? state.report.comparison.filter((item) => item && typeof item === "object")
      : [];
    if (!comparison.length) {
      section.hidden = true;
      return;
    }
    section.hidden = false;
    comparison.forEach((item) => {
      const caseId = String(item.case_id || "");
      const origRun = String(item.original_run_id || "");
      const status = String(item.status || "");
      const beforeIds = Array.isArray(item.evidence_before) ? item.evidence_before.map(String) : [];
      const afterIds = Array.isArray(item.evidence_after) ? item.evidence_after.map(String) : [];
      const card = h("article", { class: "comparison-card", dataset: { caseId: caseId, status: status } });
      const head = h(
        "div",
        { class: "case-summary" },
        h("h3", { text: caseId + " · 复测对比" }),
        h("span", { class: "badge " + (status === "verified_resolved" ? "badge-pass" : status === "still_failing" ? "badge-fail" : "badge-blocked"), text: comparisonStatusLabel(status) }),
        h("span", { class: "muted mono", text: status })
      );
      card.append(head);
      const meta = h(
        "p",
        { class: "comparison-meta" },
        "原运行：",
        origRun ? h("a", { href: "/report/" + encodeURIComponent(origRun) }, origRun) : "未记录",
        " · 原结果 " + textOrDash(item.original_result) + " → 本轮结果 " + textOrDash(item.current_result)
      );
      card.append(meta);
      const evWrap = h("div", { class: "comparison-evidence" });
      const beforeLine = h(
        "div",
        { class: "before-evidence", dataset: { originalRunId: origRun } },
        "原报告证据（原运行 " + (origRun || "未记录") + "）：" + (beforeIds.length ? beforeIds.join("、") : "无")
      );
      evWrap.append(beforeLine);
      const afterRow = h("div", { class: "after-evidence" }, "本轮证据：");
      if (afterIds.length) {
        const chipList = h("span", { class: "chip-list" });
        afterIds.forEach((id) => {
          if (state.evidenceById.has(id)) {
            chipList.append(evidenceChip(id));
          } else {
            const evidence = state.evidenceById.get(id);
            chipList.append(
              h("span", { class: "evidence-chip unavailable", text: id + "（证据不可用）" })
            );
          }
        });
        afterRow.append(" ", chipList);
      } else {
        afterRow.append(" 无");
      }
      evWrap.append(afterRow);
      if (Array.isArray(item.original_issue_ids) && item.original_issue_ids.length) {
        evWrap.append(
          h("div", { class: "muted", text: "原问题：" + item.original_issue_ids.join("、") + "（原报告编号，不按编号跨轮认作同一问题）" })
        );
      }
      card.append(evWrap);
      if (item.note) card.append(h("p", { class: "comparison-note", text: item.note }));
      body.append(card);
    });
    const context = state.report.comparison_context;
    if (context && typeof context === "object" && Array.isArray(context.not_retested_cases) && context.not_retested_cases.length) {
      const block = h("div", { class: "needs-group" });
      block.append(h("h3", { text: "未复测任务（保留原报告结果，不宣称新版本已通过）" }));
      const list = h("ul", {});
      context.not_retested_cases.forEach((item) => {
        const issueIds = Array.isArray(item.issue_ids) ? item.issue_ids : [];
        const label = userLabelFromRecord(item);
        list.append(
          h("li", {
            text: [item.case_id, label, "原结果 " + (item.result || "未记录"), "原问题 " + (issueIds.length ? issueIds.join("、") : "无")]
              .filter(Boolean)
              .join(" · "),
          })
        );
      });
      block.append(list);
      body.append(block);
    }
  }

  function renderRetests() {
    const body = $("#retests-body");
    if (!body) return;
    clear(body);
    if (state.retestsError) {
      body.append(
        h("p", { class: "error-box", text: "无法读取复测历史：" + state.retestsError + "。报告其余内容仍可查看。" })
      );
      return;
    }
    const retests = Array.isArray(state.retests) ? state.retests.filter((item) => item && typeof item === "object") : [];
    if (!retests.length) {
      body.append(h("p", { class: "empty-note", text: "尚无复测记录。可在问题详情中点击“复测这一项”发起单项复测。" }));
      return;
    }
    retests.forEach((retest) => {
      const runId = String(retest.run_id || "");
      const comparison = Array.isArray(retest.comparison) ? retest.comparison : [];
      const card = h("article", { class: "retest-card", dataset: { runId: runId } });
      card.append(
        h(
          "div",
          { class: "case-summary" },
          h("h3", { text: "复测运行 " + runId }),
          h("span", { class: "badge", text: retest.status || "未记录状态" })
        )
      );
      card.append(
        h(
          "div",
          { class: "retest-links" },
          h("a", { href: "/report/" + encodeURIComponent(runId) }, "查看本次报告"),
          h("a", { href: "/live/" + encodeURIComponent(runId) + "?replay=1" }, "查看本次回放"),
          h("a", { href: "/report/" + encodeURIComponent(state.runId) }, "返回原报告")
        )
      );
      if (comparison.length) {
        const list = h("ul", {});
        comparison.forEach((item) => {
          list.append(
            h(
              "li",
              { text: (item.case_id || "") + "：" + textOrDash(item.original_result) + " → " + textOrDash(item.current_result) + " · " + comparisonStatusLabel(item.status) + (item.note ? " · " + item.note : "") }
            )
          );
        });
        card.append(list);
      } else {
        card.append(h("p", { class: "muted", text: "该复测记录未提供比较条目。" }));
      }
      body.append(card);
    });
  }

  function renderDetails(counts) {
    const body = $("#details-body");
    if (!body) return;
    clear(body);
    const report = state.report;
    const product = report.product || {};
    const run = report.run || {};
    const safe = report.safety && typeof report.safety === "object" ? report.safety : null;
    const scope = report.scope && typeof report.scope === "object" ? report.scope : {};
    const exitCode = deriveExitCode(counts);
    const field = (label, value) => h("div", { class: "detail-field" }, h("dt", { text: label }), h("dd", { text: value }));
    const dl = h(
      "dl",
      { class: "details-grid" },
      field("产品与版本", [product.name, product.version].filter(Boolean).join(" · ") || "未记录"),
      field("平台与环境", [PLATFORM_LABELS[product.platform] || product.platform, product.environment].filter(Boolean).join(" · ") || "未记录"),
      field("入口", product.entry || "未记录"),
      field("运行编号", state.runId),
      field("运行状态", [run.status || "未记录", run.interrupted ? "已中断" : "未中断"].join(" · ")),
      field("起止时间", (run.started_at || "未知") + " → " + (run.finished_at || "未知")),
      field("停止记录", run.stop_reason || "无"),
      field("必测范围", String(scope.must_cases !== undefined ? scope.must_cases : "未记录") + " 项必测 · " + String(scope.explore_cases !== undefined ? scope.explore_cases : "未记录") + " 项探索"),
      field("退出码（由计数推导）", exitCode === null ? "无法推导" : String(exitCode)),
      field("许可与脱敏", safe ? ["环境 " + (safe.environment || product.environment || ""), safe.allow_irreversible ? "允许不可逆操作" : "禁止不可逆操作", "证据已脱敏", safe.redact_literal_count ? "额外脱敏字面量 " + safe.redact_literal_count + " 项" : ""].filter(Boolean).join(" · ") : "本地测试资料 · 证据已脱敏")
    );
    body.append(dl);
    const ps = report.platform_support;
    if (ps && typeof ps === "object") {
      body.append(h("h3", { text: "平台支持" }));
      const ul = h("ul", {});
      ["web", "desktop", "android", "ios"].forEach((key) => {
        ul.append(h("li", { text: (PLATFORM_LABELS[key] || key) + "：" + (ps[key] || "未记录") }));
      });
      body.append(ul);
    }
    const sessions = sessionsData();
    if (sessions.length) {
      body.append(h("h3", { text: "会话与轨迹" }));
      const ul = h("ul", {});
      sessions.forEach((session) => {
        const link = session.trace ? runFileUrl(session.trace) : null;
        const sessionCase = state.casesById.get(String(session.case_id || ""));
        const identityRecord =
          session.user_name || typeof session.user_short_name === "string"
            ? session
            : sessionCase || session;
        const identityLabel = userLabel(recordIdentity(identityRecord));
        const li = h(
          "li",
          {},
          [
            String(session.case_id || ""),
            identityLabel,
            String(session.status || ""),
            String(session.steps || 0) + " 步",
            "截图 " + String(session.screenshot_count || 0) + " 张",
          ]
            .filter(Boolean)
            .join(" · ") + (link ? " · " : "")
        );
        if (link) li.append(h("a", { href: link, target: "_blank", rel: "noopener" }, "查看轨迹"));
        ul.append(li);
      });
      body.append(ul);
    }
    body.append(
      h("p", {
        class: "field-help",
        text: "报告网页、report.md、report.json 与 CLI 使用同一份事实与编号。旧轨迹没有坐标或连续帧时只显示步骤快照，不补造指针、路径或虚构帧。",
      })
    );
  }

  /* ------------------------------------------------------------------ */
  /* Retest dialog                                                       */
  /* ------------------------------------------------------------------ */

  function setRetestSelectedSummary() {
    const select = $("#retest-case");
    const summary = $("#retest-selected-summary");
    if (!select || !summary) return;
    const caseItem = state.casesById.get(select.value);
    if (!caseItem) {
      summary.textContent = "未找到可选任务。";
      return;
    }
    const acceptance = caseItem.acceptance && typeof caseItem.acceptance === "object" ? caseItem.acceptance : {};
    summary.textContent =
      "用户 " + (userLabelFromRecord(caseItem) || "未记录") +
      " · 目标：" + (caseItem.goal || "未记录") +
      " · 等价起点：" + (caseItem.preconditions || "沿用原测试资料") +
      " · 通过依据：" + (acceptance.pass_when || "沿用原验收判据");
  }

  function openRetestDialog(issue) {
    const dialog = $("#retest-dialog");
    if (!dialog) return;
    state.retestIssue = issue;
    const select = $("#retest-case");
    const context = $("#retest-context");
    const version = $("#retest-version");
    const entry = $("#retest-entry");
    const errorBox = $("#retest-error");
    const status = $("#retest-status");
    const product = state.report.product || {};
    if (context) {
      context.textContent =
        "原运行 " + state.runId + " · 原版本 " + (product.version || "未记录") +
        " · 问题 " + (issue.id || "") + " · " + (issue.title || "");
    }
    if (select) {
      clear(select);
      const affected = Array.isArray(issue.affected_cases) ? issue.affected_cases : [];
      const candidates = affected
        .map((caseId) => state.casesById.get(caseId))
        .filter((caseItem) => caseItem && caseItem.result === "FAIL");
      if (!candidates.length) {
        state.casesById.forEach((caseItem) => {
          if (caseItem && caseItem.result === "FAIL") candidates.push(caseItem);
        });
      }
      candidates.forEach((caseItem) => {
        select.append(
          h("option", {
            value: caseItem.case_id,
            text: [caseItem.case_id, userLabelFromRecord(caseItem), caseItem.title || ""]
              .filter(Boolean)
              .join(" · "),
          })
        );
      });
      if (!candidates.length) {
        select.append(h("option", { value: "", text: "没有可复测的失败任务" }));
      }
      select.onchange = setRetestSelectedSummary;
      setRetestSelectedSummary();
    }
    if (version) version.value = "";
    if (entry) {
      entry.value = "";
      entry.placeholder = product.entry ? "默认沿用原入口：" + product.entry : "默认沿用原入口";
    }
    if (errorBox) {
      clear(errorBox);
      errorBox.hidden = true;
    }
    if (status) status.textContent = "";
    const submit = $("#retest-submit");
    if (submit) submit.disabled = false;
    if (typeof dialog.showModal === "function") {
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.setAttribute("open", "");
    }
    if (version) version.focus();
  }

  function closeRetestDialog() {
    const dialog = $("#retest-dialog");
    if (!dialog) return;
    if (typeof dialog.close === "function" && dialog.open) dialog.close();
    else dialog.removeAttribute("open");
  }

  async function submitRetest(event) {
    if (event) event.preventDefault();
    if (!state.retestIssue) return;
    const select = $("#retest-case");
    const versionInput = $("#retest-version");
    const entryInput = $("#retest-entry");
    const errorBox = $("#retest-error");
    const status = $("#retest-status");
    const submit = $("#retest-submit");
    const caseId = select ? select.value : "";
    const targetVersion = versionInput ? versionInput.value.trim() : "";
    const entry = entryInput ? entryInput.value.trim() : "";
    if (errorBox) {
      clear(errorBox);
      errorBox.hidden = true;
    }
    if (!caseId) {
      if (errorBox) {
        errorBox.hidden = false;
        errorBox.append(h("strong", { text: "请选择关联失败任务" }));
      }
      return;
    }
    if (!targetVersion) {
      if (errorBox) {
        errorBox.hidden = false;
        errorBox.append(h("strong", { text: "请填写新版本标签" }), h("p", { text: "复测需要明确的新版本标签，例如 C。" }));
      }
      if (versionInput) versionInput.focus();
      return;
    }
    if (submit) submit.disabled = true;
    if (status) status.textContent = "正在创建复测运行…";
    try {
      const { response, data } = await fetchJSON(
        "/api/runs/" + encodeURIComponent(state.runId) + "/retest",
        {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({
            case_id: caseId,
            target_version: targetVersion,
            entry: entry || null,
          }),
        }
      );
      if (!response.ok || !data || typeof data !== "object") {
        throw new Error(apiErrorDetail(data, response));
      }
      if (status) status.textContent = "已创建复测运行 " + (data.run_id || "") + "，正在打开…";
      toast("已创建复测运行 " + (data.run_id || ""));
      const target =
        data.live_url ||
        data.report_url ||
        (data.run_id ? "/live/" + encodeURIComponent(data.run_id) : null);
      if (target) {
        window.location.assign(target);
      } else {
        if (errorBox) {
          errorBox.hidden = false;
          errorBox.append(h("strong", { text: "复测已创建但未返回跳转地址" }), h("p", { text: "请回到首页或运行列表查找新运行。" }));
        }
        if (submit) submit.disabled = false;
      }
    } catch (err) {
      const detail = err instanceof Error ? err.message : String(err);
      if (errorBox) {
        errorBox.hidden = false;
        clear(errorBox);
        errorBox.append(
          h("strong", { text: "无法创建复测运行" }),
          h("p", { text: detail }),
          h("p", { class: "field-help", text: "请检查版本标签与入口后重试；原运行目录不会被修改。" })
        );
      }
      if (status) status.textContent = "";
      if (submit) submit.disabled = false;
    }
  }

  /* ------------------------------------------------------------------ */
  /* Init                                                                */
  /* ------------------------------------------------------------------ */

  function bindStaticEvents() {
    const statusFilter = $("#issue-status-filter");
    if (statusFilter) {
      statusFilter.addEventListener("change", () => {
        state.statusFilter = statusFilter.value;
        renderIssues();
      });
    }
    const retestForm = $("#retest-form");
    if (retestForm) retestForm.addEventListener("submit", submitRetest);
    const cancel = $("#retest-cancel");
    if (cancel) cancel.addEventListener("click", closeRetestDialog);
    const dialog = $("#retest-dialog");
    if (dialog) {
      dialog.addEventListener("click", (event) => {
        if (event.target === dialog) closeRetestDialog();
      });
      dialog.addEventListener("close", () => {
        state.retestIssue = null;
      });
    }
  }

  async function init() {
    bindStaticEvents();
    state.runId = parseRunId();
    if (!state.runId) {
      showErrorState({
        title: "缺少运行编号",
        detail: "报告地址应为 /report/<run_id>。",
        hint: "请从本机运行列表或实况结束页进入报告。",
      });
      return;
    }
    const encoded = encodeURIComponent(state.runId);
    document.body.dataset.runId = state.runId;
    const [reportResult, runResult, retestsResult] = await Promise.allSettled([
      fetchJSON("/api/runs/" + encoded + "/report"),
      fetchJSON("/api/runs/" + encoded),
      fetchJSON("/api/runs/" + encoded + "/retests"),
    ]);

    let report = null;
    let reportError = null;
    if (reportResult.status === "fulfilled") {
      const { response, data } = reportResult.value;
      if (response.ok && data && typeof data === "object" && !Array.isArray(data)) {
        report = data;
      } else {
        reportError = apiErrorDetail(data, response) + "（HTTP " + response.status + "）";
      }
    } else {
      reportError = "网络请求失败，请确认本机执行器已连接。";
    }

    let runInfo = null;
    if (runResult.status === "fulfilled") {
      const { response, data } = runResult.value;
      if (response.ok && data && typeof data === "object") runInfo = data;
      else state.runInfoError = apiErrorDetail(data, response);
    } else {
      state.runInfoError = "网络请求失败";
    }
    state.runInfo = runInfo;

    if (retestsResult.status === "fulfilled") {
      const { response, data } = retestsResult.value;
      if (response.ok && data && Array.isArray(data.retests)) {
        state.retests = data.retests;
        state.retestsError = null;
      } else if (response.status === 404) {
        state.retests = [];
        state.retestsError = null;
      } else {
        state.retests = [];
        state.retestsError = apiErrorDetail(data, response);
      }
    } else {
      state.retests = [];
      state.retestsError = "网络请求失败";
    }

    if (!report) {
      const loading = $("#loading-state");
      if (loading) loading.hidden = true;
      const pending = runInfo && (runInfo.pending || ["queued", "running"].includes(runInfo.status));
      if (pending) {
        showErrorState({
          title: "报告尚未生成",
          detail: "运行 " + state.runId + " 尚未结束或报告仍在生成中（状态：" + (runInfo.status || "queued") + "）。",
          hint: "本页不会把未生成的报告显示成零缺陷；请先查看实况，结束后再打开报告。",
        });
      } else {
        showErrorState({
          title: "无法读取报告",
          detail: "运行 " + state.runId + " 的报告不可用：" + (reportError || "未知错误"),
          hint: "报告可能尚未生成、文件缺失或已损坏；不会显示零缺陷。请重新读取，或先查看该运行的实况/恢复信息。",
        });
      }
      return;
    }

    state.report = report;
    if (!hasRuntimeModelRecord(report) && !hasRuntimeModelRecord(runInfo)) {
      try {
        const metaResult = await fetchJSON("/runs/" + encoded + "/run.json");
        if (metaResult.response.ok && metaResult.data && typeof metaResult.data === "object") {
          state.runMeta = metaResult.data;
        }
      } catch (err) {
        state.runMeta = null;
      }
    }
    state.evidenceById = new Map(
      (Array.isArray(report.evidence) ? report.evidence : [])
        .filter((item) => item && typeof item === "object" && item.id)
        .map((item) => [String(item.id), item])
    );
    state.casesById = new Map(
      (Array.isArray(report.cases) ? report.cases : [])
        .filter((item) => item && typeof item === "object" && item.case_id)
        .map((item) => [String(item.case_id), item])
    );
    state.issuesSorted = sortIssues(report.issues);
    state.expandedIssues = new Set();

    await prepareFrames();

    const loading = $("#loading-state");
    if (loading) loading.hidden = true;
    const content = $("#report-content");
    if (content) content.hidden = false;
    const counts = countsData();
    renderHeader();
    renderHero(counts);
    renderCoverage(counts);
    renderIssues();
    renderKeyFrames();
    renderUx();
    renderNeedsRetest();
    renderExplore();
    renderCaseList();
    renderComparison();
    renderRetests();
    renderEvidence();
    renderDetails(counts);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
