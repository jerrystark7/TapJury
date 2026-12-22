/* TapJury 实况页（web/live/live.js）
 * 原生 JS，无外部依赖、无随机动画。所有光标、涟漪、焦点框、状态与计数
 * 都只来自 /api/runs/<run_id>/events 的真实 live 事件与真实页面截图。
 */
(() => {
  'use strict';

  const RESULT_TEXT = { PASS: '通过 PASS', FAIL: '失败 FAIL', BLOCKED: '阻塞 BLOCKED', NOT_RUN: '未测 NOT_RUN' };
  const RESULT_SYMBOL = { PASS: '✓', FAIL: '✗', BLOCKED: '⏸', NOT_RUN: '○' };
  const PLATFORM_TEXT = { web: 'Web', desktop: '桌面', android: 'Android', ios: 'iOS' };
  const TERMINAL_STATES = new Set(['done', 'blocked', 'stopped', 'error']);
  const DEFAULT_LABELS = {
    thinking: '正在判断下一步',
    acting: '操作中',
    waiting: '等待中',
    done: '已完成',
    blocked: '操作已停',
    stopped: '已停止',
    error: '出错',
  };
  const BRAND_SHORT_NAMES = { U1: '小禾', U2: '阿迅', U3: '小岚', U4: '阿简', U5: '安安' };
  // T-066 (B-01): an activity frame shown after hit/focus must stay visible
  // for at least this long before the same action's authoritative observation
  // snapshot takes over (perceptible dwell; static seek bypasses it).
  const MIN_ACTIVITY_DWELL_MS = 500;
  let preloadSeq = 0;
  if (typeof window !== 'undefined') {
    window.__tjLiveTiming = Object.freeze({ MIN_ACTIVITY_DWELL_MS });
  }

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function pad2(n) {
    return String(n).padStart(2, '0');
  }

  function formatDuration(seconds) {
    const s = Math.max(0, Math.floor(seconds));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = s % 60;
    return h > 0 ? `${pad2(h)}:${pad2(m)}:${pad2(sec)}` : `${pad2(m)}:${pad2(sec)}`;
  }

  function parseTs(ts) {
    const v = Date.parse(ts || '');
    return Number.isFinite(v) ? v : NaN;
  }

  function clock(ts) {
    const v = parseTs(ts);
    if (!Number.isFinite(v)) return '';
    const d = new Date(v);
    return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
  }

  function splitName(raw) {
    const s = String(raw || '').trim();
    const idx = s.search(/[·•]/);
    if (idx > 0) return { short: s.slice(0, idx).trim(), role: s.slice(idx + 1).trim() };
    return { short: s, role: '' };
  }

  // T-036 B4: stable short name + role. Names containing "·" keep their
  // explicit split; otherwise map known user ids to brand short names and
  // keep the original name as the role. Unknown ids use the original name as
  // the short name with no role (same as tapjury/report/identity.py and
  // web/report/report.js), so a single-token name is never shown twice.
  function brandShortName(userId) {
    const uid = String(userId || '').trim();
    if (!uid) return '';
    const upper = uid.toUpperCase();
    if (Object.prototype.hasOwnProperty.call(BRAND_SHORT_NAMES, uid)) return BRAND_SHORT_NAMES[uid];
    if (Object.prototype.hasOwnProperty.call(BRAND_SHORT_NAMES, upper)) return BRAND_SHORT_NAMES[upper];
    return '';
  }

  function resolveIdentity(userId, rawName) {
    const uid = String(userId || '').trim();
    const raw = String(rawName || '').trim();
    if (raw) {
      const parts = splitName(raw);
      if (parts.role && parts.short) return { short: parts.short, role: parts.role };
      const mapped = brandShortName(uid);
      if (mapped) return { short: mapped, role: raw };
      return { short: raw, role: '' };
    }
    const mapped = brandShortName(uid) || uid;
    return { short: mapped, role: '' };
  }

  function userParts(user) {
    if (!user) return { short: '', role: '' };
    if (user.shortName !== undefined) {
      return { short: user.shortName || '', role: user.roleName || '' };
    }
    return splitName(user.name || '');
  }

  function validPoint(p) {
    if (!p || typeof p !== 'object') return null;
    const x = Number(p.x);
    const y = Number(p.y);
    if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
    return { x, y };
  }

  function validBox(b) {
    if (!b || typeof b !== 'object') return null;
    const x = Number(b.x);
    const y = Number(b.y);
    const w = Number(b.width);
    const h = Number(b.height);
    if (![x, y, w, h].every(Number.isFinite) || w < 0 || h < 0) return null;
    return { x, y, width: w, height: h };
  }

  function normalizeViewport(v) {
    if (!v || typeof v !== 'object') return null;
    const w = Number(v.width);
    const h = Number(v.height);
    if (!Number.isFinite(w) || !Number.isFinite(h) || w <= 0 || h <= 0) return null;
    return { width: Math.round(w), height: Math.round(h) };
  }

  function pct(point, viewport) {
    return {
      left: `${(point.x / viewport.width) * 100}%`,
      top: `${(point.y / viewport.height) * 100}%`,
    };
  }

  function isReducedMotion() {
    if (document.documentElement.dataset.reducedMotion === 'true') return true;
    return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  function parseRunId() {
    const m = location.pathname.match(/\/live\/([^/]+)\/?$/);
    if (m) {
      try {
        return decodeURIComponent(m[1]);
      } catch (_) {
        return m[1];
      }
    }
    return new URLSearchParams(location.search).get('run') || '';
  }

  const params = new URLSearchParams(location.search);
  const S = {
    runId: parseRunId(),
    meta: null,
    source: 'run',
    product: null,
    users: new Map(),
    userOrder: [],
    windowOrder: [],
    cases: new Map(),
    mustTotal: null,
    exploreTotal: 0,
    runStartedTs: null,
    runFinished: null,
    runFinishedTs: null,
    selectedCaseId: null,
    focusedCaseId: null,
    zoomedCaseId: null,
    replayMode: params.get('replay') === '1',
    replayEvents: [],
    replayIndex: -1,
    replayPlaying: false,
    replayTimer: null,
    replaySpeed: 1,
    lastSeq: 0,
    seenSeqs: new Set(),
    events: [],
    hasFrames: false,
    replayHasFrames: false,
    stream: 'init',
    lastEventTs: null,
    reportAvailable: false,
    pendingRun: false,
    error: null,
    unavailableReason: '',
    noticeTimer: null,
    stopRequested: new Set(),
    stopRequestedAll: false,
    traceOpen: false,
    traceCaseId: null,
    traceTrigger: null,
    planTrigger: null,
  };

  const stripEls = new Map();
  const switchEls = new Map();

  /* ------------------------------------------------------------- state folds */

  function makeCaseState(caseId, item = {}) {
    return {
      caseId: String(caseId),
      userId: item.user_id ? String(item.user_id) : '',
      userName: String(item.user_name || ''),
      title: String(item.title || ''),
      priority: String(item.priority || ''),
      scope: String(item.scope || 'must'),
      goal: String(item.goal || ''),
      started: false,
      startedTs: null,
      state: null,
      label: '等待开始',
      step: 0,
      obs: null,
      imgState: null,
      lastAction: null,
      lastActionSeq: -1,
      lastStatusSeq: -1,
      verdict: null,
      result: null,
      lastUpdateTs: null,
      inFlight: null,
      pendingObs: null,
      pendingActivity: null,
      awaitingActivity: null,
      pendingArrival: 0,
      pendingFrame: null,
      frameToken: 0,
      view: null,
      frame: null,
      frameCount: 0,
      lastFrameSeq: null,
      hasFrames: false,
      framePending: null,
      activityToken: 0,
      activityShownAt: 0,
      activityDwellTimer: null,
      activityDwellToken: 0,
      lastHit: null,
      ripplesShown: new Set(),
      visual: { cursor: null, focus: null, scroll: null, pageKey: null, moveToken: 0 },
    };
  }

  function resetDerived() {
    const grid = $('#live-grid');
    if (grid) {
      for (const win of $$('.window', grid)) {
        if (win._ro) {
          try { win._ro.disconnect(); } catch (_) {}
        }
      }
      grid.textContent = '';
      grid.classList.remove('is-focused');
      grid.dataset.layout = '0';
    }
    for (const c of S.cases.values()) {
      if (c && c.activityDwellTimer) {
        clearTimeout(c.activityDwellTimer);
        c.activityDwellTimer = null;
      }
      if (c && c.visual) c.visual.moveToken = (c.visual.moveToken || 0) + 1;
    }
    S.users = new Map();
    S.userOrder = [];
    S.windowOrder = [];
    S.cases = new Map();
    S.mustTotal = null;
    S.exploreTotal = 0;
    S.runStartedTs = null;
    S.runFinished = null;
    S.runFinishedTs = null;
    S.selectedCaseId = null;
    S.focusedCaseId = null;
    S.zoomedCaseId = null;
    S.events = [];
    S.lastEventTs = null;
    S.hasFrames = false;
    S.stopRequested = new Set();
    S.stopRequestedAll = false;
    // R10: replay seek/restart clears the derived state; the bottom user
    // buttons and mobile strip must be cleared with their maps or stale
    // buttons stay in the DOM and duplicate on the next render.
    const userSwitch = $('#user-switch');
    if (userSwitch) userSwitch.textContent = '';
    const mobileStrip = $('#mobile-strip');
    if (mobileStrip) {
      mobileStrip.textContent = '';
      mobileStrip.hidden = true;
    }
    stripEls.clear();
    switchEls.clear();
  }

  function identityForCase(c) {
    if (!c) return null;
    const existing = c.userId ? S.users.get(c.userId) : null;
    if (existing) return existing;
    const rawName = c.userName || c.caseId;
    const resolved = resolveIdentity(c.userId, rawName);
    return {
      userId: c.userId || `case:${c.caseId}`,
      name: rawName,
      shortName: resolved.short,
      roleName: resolved.role,
      colorIndex: 0,
      order: 0,
    };
  }

  function mustCountForUser(userId) {
    let count = 0;
    for (const caseId of S.windowOrder) {
      const c = S.cases.get(caseId);
      if (c && c.userId === userId) count += 1;
    }
    return count;
  }

  function applyRunStarted(ev, d) {
    S.runStartedTs = ev.ts || new Date().toISOString();
    if (Number.isFinite(Number(d.must_total))) S.mustTotal = Number(d.must_total);
    if (Number.isFinite(Number(d.explore_total))) S.exploreTotal = Number(d.explore_total);
    if (d.target && typeof d.target === 'object') S.product = d.target;
    const cases = Array.isArray(d.cases) ? d.cases : [];
    for (const item of cases) {
      if (!item || !item.case_id) continue;
      const c = makeCaseState(item.case_id, item);
      S.cases.set(c.caseId, c);
      // Windows are must-test sessions (one window per must case), not users.
      if (c.scope === 'must' && !S.windowOrder.includes(c.caseId)) S.windowOrder.push(c.caseId);
    }
    const users = Array.isArray(d.users) ? d.users : [];
    users.forEach((item, idx) => {
      if (!item || !item.user_id) return;
      const rawIdx = Number.isInteger(item.color_index) ? item.color_index : idx;
      const colorIndex = ((rawIdx % 5) + 5) % 5;
      const rawName = String(item.name || item.user_id);
      const resolved = resolveIdentity(item.user_id, rawName);
      const user = {
        userId: String(item.user_id),
        name: rawName,
        shortName: resolved.short,
        roleName: resolved.role,
        colorIndex,
        order: idx,
      };
      S.users.set(user.userId, user);
      S.userOrder.push(user.userId);
    });
    if (!S.selectedCaseId && S.windowOrder.length) S.selectedCaseId = S.windowOrder[0];
  }

  function applyCaseStarted(ev, d, caseId) {
    if (!caseId) return;
    let c = S.cases.get(caseId);
    if (!c) {
      c = makeCaseState(caseId, d);
      c.scope = String(d.scope || 'must');
      S.cases.set(caseId, c);
    }
    c.started = true;
    c.startedTs = ev.ts || c.startedTs;
    if (d.user_id) c.userId = String(d.user_id);
    if (d.user_name) c.userName = String(d.user_name);
    if (d.title) c.title = String(d.title);
    if (d.goal) c.goal = String(d.goal);
    if (d.priority) c.priority = String(d.priority);
    if (!c.state) {
      c.state = 'acting';
      if (c.label === '等待开始') c.label = '操作中';
    }
    c.lastUpdateTs = ev.ts || c.lastUpdateTs;
    if (c.scope !== 'explore' && !S.windowOrder.includes(caseId)) S.windowOrder.push(caseId);
    if (c.userId && !S.users.has(c.userId)) {
      const colorIndex = S.userOrder.length % 5;
      const rawName = c.userName || c.userId;
      const resolved = resolveIdentity(c.userId, rawName);
      const user = {
        userId: c.userId,
        name: rawName,
        shortName: resolved.short,
        roleName: resolved.role,
        colorIndex,
        order: S.userOrder.length,
      };
      S.users.set(user.userId, user);
      S.userOrder.push(user.userId);
    }
    if (!S.selectedCaseId && S.windowOrder.includes(caseId)) S.selectedCaseId = caseId;
  }

  function applyStatus(ev, d, caseId) {
    if (!caseId) return;
    const c = S.cases.get(caseId);
    if (!c) return;
    const state = String(d.state || '');
    if (state) c.state = state;
    c.label = String(d.label || DEFAULT_LABELS[state] || state || c.label);
    c.lastStatusSeq = Number.isFinite(Number(ev.seq)) ? Number(ev.seq) : c.lastStatusSeq + 1;
    c.lastUpdateTs = ev.ts || c.lastUpdateTs;
  }

  function frameSrc(obs) {
    if (!obs || !obs.screenshot) return '';
    const rel = String(obs.screenshot).split('/').map(encodeURIComponent).join('/');
    return `/runs/${encodeURIComponent(S.runId)}/${rel}`;
  }

  const DEFAULT_FRAME_VIEWPORT = { width: 1280, height: 800 };

  // Safe relative run-file path for real activity frames (no absolute path,
  // scheme, backslash, empty segment or ".." traversal).
  function safeRelPath(raw) {
    const text = String(raw || '').trim();
    if (!text || text.startsWith('/') || text.includes('\\')) return '';
    if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(text)) return '';
    const parts = text.split('/');
    if (!parts.length || parts.some((p) => !p || p === '.' || p === '..')) return '';
    return parts.join('/');
  }

  function activityFrameLoc(d) {
    const path = safeRelPath(d && d.path);
    if (!path) return null;
    const rel = path.split('/').map(encodeURIComponent).join('/');
    return { path, src: `/runs/${encodeURIComponent(S.runId)}/${rel}` };
  }

  function viewViewport(c) {
    if (!c) return null;
    if (c.view && c.view.viewport) return c.view.viewport;
    if (c.obs && c.obs.viewport) return c.obs.viewport;
    if (c.view && c.view.kind === 'frame') return DEFAULT_FRAME_VIEWPORT;
    return null;
  }

  function frameExpectedViewport(c) {
    const obsVp = c && c.obs ? c.obs.viewport : null;
    if (obsVp && obsVp.width > 0 && obsVp.height > 0) return obsVp;
    const vp = viewViewport(c);
    if (vp && vp.width > 0 && vp.height > 0) return vp;
    return DEFAULT_FRAME_VIEWPORT;
  }

  // T-069 (T-030R3 R11): reject an activity frame whose intrinsic pixel
  // dimensions clearly disagree with the expected viewport (wrong scale /
  // size); the previous picture stays until a valid frame or snapshot arrives.
  function frameImageMatchesViewport(img, c) {
    const vp = frameExpectedViewport(c);
    const w = Number(img && img.naturalWidth) || 0;
    const h = Number(img && img.naturalHeight) || 0;
    if (!(w > 0 && h > 0)) return false;
    const tolW = Math.max(1, vp.width * 0.02);
    const tolH = Math.max(1, vp.height * 0.02);
    return Math.abs(w - vp.width) <= tolW && Math.abs(h - vp.height) <= tolH;
  }

  function hasReadyFrame(c) {
    if (!c) return false;
    const v = c.view;
    if (v) {
      const vp = viewViewport(c);
      return !!(v.app_state === 'open' && v.src && vp && vp.width > 0 && vp.height > 0);
    }
    const obs = c.obs;
    return !!(obs && obs.app_state === 'open' && obs.screenshot && obs.viewport && obs.viewport.width > 0 && obs.viewport.height > 0);
  }

  function clearOverlayDom(caseId) {
    const c = S.cases.get(caseId);
    if (!c) return;
    const win = windowEl(caseId);
    if (!win) return;
    const ripples = win.querySelector('.ripples');
    if (ripples) ripples.textContent = '';
  }

  function normalizeObservation(d, ev, fallbackStep) {
    const hasStep = d && d.step !== undefined && d.step !== null && Number.isFinite(Number(d.step));
    const step = hasStep ? Number(d.step) : fallbackStep;
    const seq = Number.isFinite(Number(ev && ev.seq)) ? Number(ev.seq) : null;
    return {
      step,
      seq,
      app_state: String((d && d.app_state) || 'open'),
      url: String((d && d.url) || ''),
      title: String((d && d.title) || ''),
      screenshot: d && typeof d.screenshot === 'string' && d.screenshot ? d.screenshot : null,
      viewport: normalizeViewport(d && d.viewport),
      text: String((d && d.text) || ''),
      ts: (ev && ev.ts) || '',
    };
  }

  function obsPageKey(obs) {
    return `${obs.app_state}|${obs.url}|${obs.viewport ? `${obs.viewport.width}x${obs.viewport.height}` : 'no-vp'}|${obs.screenshot ? 'frame' : 'noframe'}`;
  }

  function obsFrameSrc(obs) {
    return obs && obs.app_state === 'open' && obs.screenshot ? frameSrc(obs) : '';
  }

  // T-030R2 R9: held activity frames / promoted result preloads are only valid
  // while the in-flight action that produced them still owns the window.
  function clearPendingActivity(c) {
    if (!c) return;
    c.pendingActivity = null;
    c.awaitingActivity = null;
    c.framePending = null;
    c.activityToken = ++preloadSeq;
    clearActivityDwell(c);
  }

  function activityFrameIsNewer(prevInfo, info) {
    if (!prevInfo) return true;
    if (info.seq !== null && prevInfo.seq !== null && info.seq <= prevInfo.seq) return false;
    if (info.capturedMs <= prevInfo.capturedMs) return false;
    return true;
  }

  function nextPendingArrival(c) {
    c.pendingArrival = (c.pendingArrival || 0) + 1;
    return c.pendingArrival;
  }

  // T-066 (B-01): "activity frame first, then authoritative snapshot".
  // An open observation is authoritative for the activity frame on screen when
  // it is not older than that frame (step >= frame step and event seq >=
  // frame event seq). Older observations never roll a newer frame back.
  function isOpenFrameView(c) {
    const v = c && c.view;
    return !!(v && v.kind === 'frame' && v.app_state === 'open' && v.src);
  }

  function observationIsNewerThanFrame(c, obs) {
    if (!c || !obs) return false;
    const v = c.view;
    if (!v || v.kind !== 'frame' || v.app_state !== 'open' || !v.src) return false;
    if (obs.app_state === 'closed') return false;
    if (!obsFrameSrc(obs)) return false;
    if (stepNum(obs.step) < stepNum(v.step)) return false;
    if (v.seq !== null && v.seq !== undefined && obs.seq !== null && obs.seq !== undefined &&
        obs.seq < v.seq) return false;
    return true;
  }

  function clearActivityDwell(c) {
    if (!c) return;
    c.activityDwellToken = (c.activityDwellToken || 0) + 1;
    if (c.activityDwellTimer) {
      clearTimeout(c.activityDwellTimer);
      c.activityDwellTimer = null;
    }
  }

  // N-04: only an open->open url/viewport change makes the current activity
  // frame obsolete (closed<->open is the app itself reopening/closing and the
  // new frame already shows the new page).
  function pageKeyChangedForFrame(c, obs) {
    const prevKey = c && c.visual ? c.visual.pageKey : '';
    if (!prevKey) return false;
    const key = obsPageKey(obs);
    if (prevKey === key) return false;
    return prevKey.startsWith('open|') && key.startsWith('open|');
  }

  // T-066 (B-01): keep the activity frame visible for at least the minimum
  // perceptible dwell, then preload and swap in the action's authoritative
  // observation snapshot (no white flash). A page-key change (N-04) or an
  // already elapsed dwell reveals right away.
  function scheduleAuthorityReveal(caseId) {
    const c = S.cases.get(caseId);
    if (!c) return;
    if (!isOpenFrameView(c) || !observationIsNewerThanFrame(c, c.obs)) {
      clearActivityDwell(c);
      return;
    }
    const pageChanged = pageKeyChangedForFrame(c, c.obs);
    const shownAt = c.activityShownAt || 0;
    const elapsed = shownAt ? performance.now() - shownAt : Infinity;
    const remaining = pageChanged ? 0 : Math.max(0, MIN_ACTIVITY_DWELL_MS - elapsed);
    if (remaining <= 0) {
      revealAuthorityObservation(caseId);
      return;
    }
    const token = (c.activityDwellToken || 0) + 1;
    c.activityDwellToken = token;
    if (c.activityDwellTimer) {
      clearTimeout(c.activityDwellTimer);
      c.activityDwellTimer = null;
    }
    const viewSeq = c.view.seq;
    const capturedMs = c.view.capturedMs;
    c.activityDwellTimer = setTimeout(() => {
      c.activityDwellTimer = null;
      if (c.activityDwellToken !== token) return;
      if (S.cases.get(caseId) !== c) return;
      if (!isOpenFrameView(c) || !c.view || c.view.seq !== viewSeq || c.view.capturedMs !== capturedMs) return;
      revealAuthorityObservation(caseId);
    }, Math.max(1, remaining));
  }

  function revealAuthorityObservation(caseId) {
    const c = S.cases.get(caseId);
    if (!c) return;
    clearActivityDwell(c);
    if (!isOpenFrameView(c) || !observationIsNewerThanFrame(c, c.obs)) return;
    const pageChanged = pageKeyChangedForFrame(c, c.obs);
    queueObservationDisplay(caseId, c.obs, c.obs.ts || '', pageChanged
      ? { animate: true, overrideActivity: true }
      : { animate: true });
  }

  function observationStepAccepted(c, obs) {
    if (!c || !obs) return false;
    return c.obs ? stepNum(obs.step) >= stepNum(c.obs.step) : true;
  }

  // Fold an observation's metadata without touching the visible picture
  // (used when it arrives together with the action's activity frame, or while
  // the activity frame is still within its minimum dwell).
  function applyObservationMetadata(caseId, evTs, obs) {
    const c = S.cases.get(caseId);
    if (!c || !obs || !observationStepAccepted(c, obs)) return;
    c.obs = obs;
    c.step = Math.max(c.step, obs.step);
    c.lastUpdateTs = evTs || c.lastUpdateTs;
    if (c.visual.focus && obs.step > c.visual.focus.step) c.visual.focus = null;
  }

  // Commit a new observation to window state. The visible <img> is only
  // switched by renderWindow; callers preload first when replacing a frame.
  function commitObservationDisplay(caseId, evTs, obs, opts = {}) {
    const c = S.cases.get(caseId);
    if (!c || !obs) return;
    if (!observationStepAccepted(c, obs)) return;
    const isClosed = obs.app_state === 'closed';
    // T-066 (B-01): never swap away a freshly shown activity frame before the
    // minimum dwell; fold metadata and wait for the dwell timer instead.
    if (!isClosed && opts.immediate !== true && opts.overrideActivity !== true &&
        isOpenFrameView(c) && observationIsNewerThanFrame(c, obs)) {
      const shownAt = c.activityShownAt || 0;
      const elapsed = shownAt ? performance.now() - shownAt : Infinity;
      if (elapsed < MIN_ACTIVITY_DWELL_MS) {
        applyObservationMetadata(caseId, evTs, obs);
        renderAll();
        scheduleAuthorityReveal(caseId);
        return;
      }
    }
    clearActivityDwell(c);
    const key = obsPageKey(obs);
    const prevKey = c.visual.pageKey;
    c.obs = obs;
    c.step = Math.max(c.step, obs.step);
    c.lastUpdateTs = evTs || c.lastUpdateTs;
    if (prevKey !== key) {
      // Switching page / closed<->open / viewport clears the pointer and
      // overlays and cancels any animation. A newer activity frame replaces
      // the old picture instead of being cancelled.
      c.visual.moveToken = (c.visual.moveToken || 0) + 1;
      c.inFlight = null;
      c.pendingObs = null;
      if (isClosed) clearPendingActivity(c);
      c.visual.cursor = null;
      c.visual.focus = null;
      c.visual.scroll = null;
      clearOverlayDom(caseId);
      c.visual.pageKey = key;
    } else if (!c.visual.pageKey) {
      c.visual.pageKey = key;
    }
    // F-04: a focus frame only belongs to the step whose fill action produced
    // it; a newer observation clears any older focus frame.
    if (c.visual.focus && obs.step > c.visual.focus.step) c.visual.focus = null;
    const newSrc = obsFrameSrc(obs);
    if (opts.preloaded === 'error') {
      c.imgState = { src: newSrc, status: 'error' };
    } else if (opts.preloaded === 'loaded') {
      c.imgState = { src: newSrc, status: 'loaded' };
    } else if (c.imgState && c.imgState.src !== newSrc) {
      c.imgState = null;
    }
    // Newest event wins: a newer activity frame already on screen must not be
    // rolled back by an older observation snapshot. A closed observation is a
    // placeholder and always replaces the picture.
    const displaySeq = c.view ? c.view.seq : null;
    if (isClosed || displaySeq === null || obs.seq === null || obs.seq >= displaySeq) {
      c.view = {
        kind: 'obs',
        src: newSrc,
        app_state: obs.app_state,
        seq: obs.seq,
        step: obs.step,
        viewport: obs.viewport,
        capturedMs: null,
      };
    }
  }

  function stashPendingObservation(c, obs, evTs) {
    const seq = obs && obs.seq !== null && obs.seq !== undefined && Number.isFinite(Number(obs.seq))
      ? Number(obs.seq)
      : null;
    if (!c.pendingObs) {
      c.pendingObs = { obs, evTs: evTs || '', seq, arrival: nextPendingArrival(c) };
      return;
    }
    const oldStep = Number.isFinite(Number(c.pendingObs.obs.step)) ? Number(c.pendingObs.obs.step) : -1;
    const newStep = Number.isFinite(Number(obs.step)) ? Number(obs.step) : -1;
    if (newStep >= oldStep) {
      c.pendingObs = { obs, evTs: evTs || '', seq, arrival: nextPendingArrival(c) };
    }
  }

  function finishObservationPreload(caseId, token, obs, evTs, status) {
    const c = S.cases.get(caseId);
    if (!c) return;
    if (c.frameToken !== token || !c.pendingFrame || c.pendingFrame.token !== token) return;
    const overrideActivity = !!c.pendingFrame.overrideActivity;
    if (c.inFlight) {
      if (Number.isFinite(Number(obs.step)) && Number(obs.step) > c.inFlight.step) {
        const oldFinal = c.inFlight.finalPoint;
        cancelInFlightAnimation(caseId, { clearPending: true });
        c.pendingFrame = null;
        if (oldFinal) c.visual.cursor = { x: oldFinal.x, y: oldFinal.y, ts: evTs || '' };
        commitObservationDisplay(caseId, evTs, obs, { preloaded: status, overrideActivity, immediate: true });
        renderAll();
      } else {
        c.pendingFrame = null;
        stashPendingObservation(c, obs, evTs);
      }
      return;
    }
    const isClosed = obs.app_state === 'closed';
    if (!isClosed && !overrideActivity) {
      // A real activity frame is still loading: fold metadata and let that
      // frame display first; its commit schedules the dwell reveal.
      const actPending = c.framePending && c.activityToken === c.framePending.token ? c.framePending : null;
      if (actPending && (actPending.info.step === null || stepNum(obs.step) >= stepNum(actPending.info.step))) {
        c.pendingFrame = null;
        applyObservationMetadata(caseId, evTs, obs);
        renderAll();
        return;
      }
      // A newer activity frame took over while this preload was in flight:
      // respect its minimum dwell instead of swapping the snapshot right away.
      if (isOpenFrameView(c) && observationIsNewerThanFrame(c, obs)) {
        const shownAt = c.activityShownAt || 0;
        const elapsed = shownAt ? performance.now() - shownAt : Infinity;
        if (elapsed < MIN_ACTIVITY_DWELL_MS) {
          c.pendingFrame = null;
          applyObservationMetadata(caseId, evTs, obs);
          renderAll();
          scheduleAuthorityReveal(caseId);
          return;
        }
      }
    }
    c.pendingFrame = null;
    commitObservationDisplay(caseId, evTs, obs, {
      preloaded: status,
      overrideActivity,
      immediate: overrideActivity || status === 'error',
    });
    renderAll();
  }

  // Switch frame only after the new PNG is preloaded (old <img> stays visible
  // until then; never clear src / opacity while loading). First observations
  // and closed placeholders commit immediately; fold/seek commits immediately.
  function queueObservationDisplay(caseId, obs, evTs, opts = {}) {
    const c = S.cases.get(caseId);
    if (!c || !obs) return;
    const animate = opts.animate !== false;
    if (!c.obs) {
      clearActivityDwell(c);
      c.pendingFrame = null;
      c.frameToken = ++preloadSeq;
      commitObservationDisplay(caseId, evTs, obs, { ...opts, immediate: !animate });
      return;
    }
    // T-066 (B-01): never swap away a fresh activity frame before the minimum
    // dwell (fold metadata and schedule the authoritative reveal instead).
    if (animate && obs.app_state !== 'closed' && opts.overrideActivity !== true &&
        isOpenFrameView(c) && observationIsNewerThanFrame(c, obs)) {
      const shownAt = c.activityShownAt || 0;
      const elapsed = shownAt ? performance.now() - shownAt : Infinity;
      if (elapsed < MIN_ACTIVITY_DWELL_MS) {
        applyObservationMetadata(caseId, evTs, obs);
        renderAll();
        scheduleAuthorityReveal(caseId);
        return;
      }
    }
    const newSrc = obsFrameSrc(obs);
    const displayedSrc = c.view ? c.view.src : '';
    const immediate = !animate || !newSrc || newSrc === displayedSrc;
    if (immediate) {
      clearActivityDwell(c);
      c.frameToken = ++preloadSeq;
      c.pendingFrame = null;
      commitObservationDisplay(caseId, evTs, obs, { ...opts, immediate: !animate });
      return;
    }
    clearActivityDwell(c);
    const token = ++preloadSeq;
    c.frameToken = token;
    c.pendingFrame = { token, obs, evTs: evTs || '', src: newSrc, overrideActivity: opts.overrideActivity === true };
    const pre = new Image();
    pre.onload = () => finishObservationPreload(caseId, token, obs, evTs || '', 'loaded');
    pre.onerror = () => finishObservationPreload(caseId, token, obs, evTs || '', 'error');
    pre.src = newSrc;
  }

  // T-066 (B-01): route every accepted observation through the dwell rule.
  // Static seek/fold (animate=false) commits the authoritative snapshot at
  // once; closed placeholders replace the picture immediately; open
  // observations arriving behind an activity frame wait for the dwell before
  // preloading and taking over.
  function presentObservation(caseId, obs, evTs, opts = {}) {
    const c = S.cases.get(caseId);
    if (!c || !obs) return;
    const animate = opts.animate !== false;
    if (!animate) {
      clearActivityDwell(c);
      queueObservationDisplay(caseId, obs, evTs, { ...opts, animate: false, immediate: true });
      return;
    }
    if (!observationStepAccepted(c, obs)) return;
    if (obs.app_state === 'closed') {
      clearActivityDwell(c);
      queueObservationDisplay(caseId, obs, evTs, opts);
      return;
    }
    // A real activity frame is still loading: fold metadata and let that
    // frame display first; its commit schedules the dwell reveal.
    const actPending = c.framePending && c.activityToken === c.framePending.token ? c.framePending : null;
    if (actPending && (actPending.info.step === null || stepNum(obs.step) >= stepNum(actPending.info.step))) {
      applyObservationMetadata(caseId, evTs, obs);
      renderAll();
      return;
    }
    if (isOpenFrameView(c) && observationIsNewerThanFrame(c, obs)) {
      // N-04: a page-key change (url/viewport) must not keep an obsolete
      // activity frame; reveal the authoritative snapshot right away.
      if (pageKeyChangedForFrame(c, obs)) {
        clearActivityDwell(c);
        queueObservationDisplay(caseId, obs, evTs, { ...opts, overrideActivity: true });
        return;
      }
      applyObservationMetadata(caseId, evTs, obs);
      renderAll();
      scheduleAuthorityReveal(caseId);
      return;
    }
    queueObservationDisplay(caseId, obs, evTs, opts);
  }

  function applyObservation(ev, d, caseId, animate = true) {
    if (!caseId) return;
    const c = S.cases.get(caseId);
    if (!c) return;
    const obs = normalizeObservation(d, ev, c.step);
    const newStep = stepNum(obs.step);
    if (c.obs && newStep < stepNum(c.obs.step)) return; // never regress to an older frame
    if (!c.inFlight && c.lastAction && newStep < stepNum(c.lastAction.step)) return;
    if (c.inFlight) {
      if (newStep > c.inFlight.step) {
        // Newer step arrived before the in-flight move finished (backlog /
        // catch-up): drop the stale animation and its ripple and jump to the
        // latest valid state: latest frame + pointer at the latest real landing.
        const oldFinal = c.inFlight.finalPoint;
        cancelInFlightAnimation(caseId, { clearPending: true });
        if (oldFinal) c.visual.cursor = { x: oldFinal.x, y: oldFinal.y, ts: ev.ts || '' };
        presentObservation(caseId, obs, ev.ts || '', { animate: true });
        return;
      }
      if (newStep === c.inFlight.step) {
        // Normal live order: action(moves) then its own observation. Keep
        // displaying the pre-action frame; the new frame switches only after
        // the pointer has reached hit/focus and feedback fired once.
        stashPendingObservation(c, obs, ev.ts || '');
        return;
      }
      return; // older observation during animation: ignore
    }
    presentObservation(caseId, obs, ev.ts || '', { animate });
  }

  function normalizeFrameEvent(d, ev) {
    let capturedMs = Number(d && d.ts_ms);
    if (!Number.isFinite(capturedMs)) {
      const evMs = Number(ev && ev.ts_ms);
      if (Number.isFinite(evMs)) capturedMs = evMs;
      else {
        const parsed = parseTs(ev && ev.ts);
        capturedMs = Number.isFinite(parsed) ? parsed : Date.now();
      }
    }
    const hasStep = d && d.step !== undefined && d.step !== null && Number.isFinite(Number(d.step));
    return {
      capturedMs: Math.round(capturedMs),
      seq: ev && ev.seq !== undefined && Number.isFinite(Number(ev.seq)) ? Number(ev.seq) : null,
      step: hasStep ? Number(d.step) : null,
      seqInCase: d && d.seq_in_case !== undefined && Number.isFinite(Number(d.seq_in_case))
        ? Number(d.seq_in_case)
        : null,
      evTs: (ev && ev.ts) || '',
    };
  }

  function frameIsStale(c, info) {
    if (!c || !info) return true;
    if (info.seq !== null) {
      if (c.lastFrameSeq !== null && info.seq <= c.lastFrameSeq) return true;
    }
    if (c.frame) {
      // Ignore out-of-order frames by capture timestamp: an older capture must
      // never roll the window picture back.
      if (info.capturedMs <= c.frame.capturedMs) return true;
    }
    // T-062 (F-01): never compare a frame's seq with the observation view's
    // seq. Under the T-058 order (action -> frames -> observation) the action's
    // observation always has a higher seq than the real activity frames it
    // follows (initial frame, open_app/done frames, mid-action frames); those
    // frames are the primary picture, so only frame-vs-frame order and step
    // order decide staleness.
    if (info.step !== null) {
      if (c.obs && info.step < stepNum(c.obs.step)) return true;
      if (c.lastAction && info.step < stepNum(c.lastAction.step)) return true;
    }
    return false;
  }

  function frameStepContext(c) {
    if (!c) return null;
    if (c.inFlight && Number.isFinite(Number(c.inFlight.step))) return Number(c.inFlight.step);
    if (c.lastAction && Number.isFinite(Number(c.lastAction.step))) {
      const actionStep = Number(c.lastAction.step);
      const obsStep = c.obs ? stepNum(c.obs.step) : 0;
      if (actionStep >= obsStep) return actionStep;
    }
    return null;
  }

  function commitFrameDisplay(caseId, info, loc, ev, opts = {}) {
    const c = S.cases.get(caseId);
    if (!c || frameIsStale(c, info)) return;
    const nowMs = Date.now();
    const prevFrame = c.frame;
    const intervalMs = prevFrame ? Math.max(0, info.capturedMs - prevFrame.capturedMs) : 0;
    const latencyMs = Math.max(0, nowMs - info.capturedMs);
    const index = (c.frameCount || 0) + 1;
    const frame = {
      index,
      path: loc.path,
      src: loc.src,
      seq: info.seq,
      seqInCase: info.seqInCase,
      capturedMs: info.capturedMs,
      displayAtMs: nowMs,
      intervalMs,
      latencyMs,
      ts: info.evTs || (Number.isFinite(info.capturedMs) ? new Date(info.capturedMs).toISOString() : ''),
      step: info.step !== null ? info.step : null,
    };
    c.frameCount = index;
    c.frame = frame;
    c.hasFrames = true;
    S.hasFrames = true;
    if (info.seq !== null) c.lastFrameSeq = info.seq;
    if (info.step !== null) c.step = Math.max(c.step, info.step);
    const vp = viewViewport(c) || DEFAULT_FRAME_VIEWPORT;
    c.view = {
      kind: 'frame',
      src: loc.src,
      app_state: 'open',
      seq: info.seq,
      step: info.step !== null ? info.step : c.step,
      viewport: vp,
      capturedMs: info.capturedMs,
      frame,
    };
    c.lastUpdateTs = info.evTs || (Number.isFinite(info.capturedMs) ? new Date(info.capturedMs).toISOString() : c.lastUpdateTs);
    c.activityShownAt = performance.now();
    clearActivityDwell(c);
    if (opts.preloaded === 'error') {
      c.imgState = { src: loc.src, status: 'error' };
    } else if (opts.preloaded === 'loaded') {
      c.imgState = { src: loc.src, status: 'loaded' };
    } else if (c.imgState && c.imgState.src !== loc.src) {
      c.imgState = null;
    }
    // T-066 (B-01): once the activity frame is on screen, schedule the
    // authoritative observation snapshot to take over after the minimum dwell
    // (never in static seek/fold, which must stay stable at the seeked time).
    if (opts.staticMode !== true) scheduleAuthorityReveal(caseId);
    renderAll();
  }

  // T-030R2 R9: hold the newest activity frame captured while an action is
  // playing. It may be preloaded in the background, but must never replace the
  // visible pre-action picture until hit/focus feedback has fired once.
  function stashPendingActivity(caseId, inFlight, ev, info, loc, opts = {}) {
    const c = S.cases.get(caseId);
    if (!c) return false;
    if (c.pendingActivity && !activityFrameIsNewer(c.pendingActivity.info, info)) return false;
    const inflightStep = inFlight && Number.isFinite(Number(inFlight.step)) ? Number(inFlight.step) : null;
    const effectiveInfo = info.step === null && inflightStep !== null ? { ...info, step: inflightStep } : info;
    const token = ++preloadSeq;
    c.activityToken = token;
    c.awaitingActivity = null;
    const entry = {
      token,
      info: effectiveInfo,
      loc,
      ev,
      seq: effectiveInfo.seq,
      arrival: nextPendingArrival(c),
      state: opts.preloaded ? 'loaded' : 'loading',
      pre: null,
      fallbackObs: null,
    };
    if (!opts.preloaded) {
      const pre = new Image();
      entry.pre = pre;
      const failEntry = () => {
        entry.state = 'error';
        if (c.awaitingActivity === entry) {
          c.awaitingActivity = null;
          const fb = entry.fallbackObs;
          entry.fallbackObs = null;
          if (fb) queueObservationDisplay(caseId, fb.obs, fb.evTs, { animate: true, overrideActivity: true });
        }
      };
      pre.onload = () => {
        if (!frameImageMatchesViewport(pre, c)) {
          failEntry();
          return;
        }
        entry.state = 'loaded';
        if (c.awaitingActivity === entry) {
          c.awaitingActivity = null;
          if (c.activityToken === token) {
            commitFrameDisplay(caseId, entry.info, entry.loc, entry.ev, { preloaded: 'loaded' });
          } else if (entry.fallbackObs) {
            const fb = entry.fallbackObs;
            entry.fallbackObs = null;
            queueObservationDisplay(caseId, fb.obs, fb.evTs, { animate: true, overrideActivity: true });
          }
        }
      };
      pre.onerror = failEntry;
      pre.src = loc.src;
    }
    c.pendingActivity = entry;
    return true;
  }

  function releasePendingActivity(caseId, entry, fallbackObs) {
    const c = S.cases.get(caseId);
    if (!c || !entry) return;
    const token = entry.token;
    const fallback = fallbackObs || null;
    const fallbackToObs = () => {
      if (!fallback) return;
      queueObservationDisplay(caseId, fallback.obs, fallback.evTs, { animate: true, overrideActivity: true });
    };
    if (entry.state === 'loaded') {
      // Defer one frame so the arrival ripple/focus is already painted and
      // recorded before the result frame becomes visible (T-030R2 R9).
      c.awaitingActivity = entry;
      requestAnimationFrame(() => {
        if (c.awaitingActivity !== entry) return;
        c.awaitingActivity = null;
        if (c.activityToken !== token) {
          fallbackToObs();
          return;
        }
        commitFrameDisplay(caseId, entry.info, entry.loc, entry.ev, { preloaded: 'loaded' });
      });
      return;
    }
    if (entry.state === 'error') {
      fallbackToObs();
      return;
    }
    entry.fallbackObs = fallback;
    c.awaitingActivity = entry;
  }

  function finishFramePreload(caseId, token, info, loc, ev) {
    const c = S.cases.get(caseId);
    if (!c) return;
    if (c.framePending && c.framePending.token === token) c.framePending = null;
    if (c.activityToken !== token) return;
    if (c.inFlight) {
      const inflightStep = Number.isFinite(Number(c.inFlight.step)) ? Number(c.inFlight.step) : null;
      if (info.step !== null && inflightStep !== null && info.step < inflightStep) return;
      if (info.step !== null && inflightStep !== null && info.step > inflightStep) {
        const oldFinal = c.inFlight.finalPoint;
        cancelInFlightAnimation(caseId, { clearPending: true });
        if (oldFinal) c.visual.cursor = { x: oldFinal.x, y: oldFinal.y, ts: ev.ts || '' };
        c.activityToken = ++preloadSeq;
        commitFrameDisplay(caseId, info, loc, ev, { preloaded: 'loaded' });
        return;
      }
      stashPendingActivity(caseId, c.inFlight, ev, info, loc, { preloaded: true });
      return;
    }
    commitFrameDisplay(caseId, info, loc, ev, { preloaded: 'loaded' });
  }

  // Keep the previous picture when an activity frame fails to load or fails
  // the T-069 viewport-dimension check; fall back to a folded observation or
  // schedule the authoritative reveal exactly like an image load error.
  function rejectFramePreload(caseId, token, pending) {
    const c = S.cases.get(caseId);
    if (!c) return;
    if (c.framePending === pending) c.framePending = null;
    if (c.activityToken !== token) return;
    if (c.obs && c.obs.app_state === 'open' &&
        !(c.view && c.view.kind === 'frame' && c.view.app_state === 'open' && c.view.src)) {
      queueObservationDisplay(caseId, c.obs, c.obs.ts || '', { animate: true, overrideActivity: true });
    } else {
      scheduleAuthorityReveal(caseId);
    }
  }

  // Real browser activity frames (contracts-v3 section 7): preload then swap,
  // never clear the current picture, newest event/ts wins, no fabricated frames.
  function applyFrame(ev, d, caseId, animate = true) {
    if (!caseId) return false;
    const c = S.cases.get(caseId);
    if (!c) return false;
    const loc = activityFrameLoc(d);
    if (!loc) return false;
    let info = normalizeFrameEvent(d, ev);
    if (info.step === null) {
      const ctxStep = frameStepContext(c);
      if (ctxStep !== null) info = { ...info, step: ctxStep };
    }
    if (frameIsStale(c, info)) return false;
    if (info.step !== null && c.lastAction && info.step < stepNum(c.lastAction.step)) return false;
    c.hasFrames = true;
    if (!animate) {
      clearActivityDwell(c);
      c.pendingActivity = null;
      c.awaitingActivity = null;
      c.framePending = null;
      c.activityToken = ++preloadSeq;
      commitFrameDisplay(caseId, info, loc, ev, { staticMode: true });
      return true;
    }
    if (c.inFlight) {
      const inflightStep = Number.isFinite(Number(c.inFlight.step)) ? Number(c.inFlight.step) : null;
      if (info.step !== null && inflightStep !== null && info.step < inflightStep) return false;
      if (info.step !== null && inflightStep !== null && info.step > inflightStep) {
        // A frame from a newer step supersedes the stale in-flight animation.
        const oldFinal = c.inFlight.finalPoint;
        cancelInFlightAnimation(caseId, { clearPending: true });
        if (oldFinal) c.visual.cursor = { x: oldFinal.x, y: oldFinal.y, ts: ev.ts || '' };
      } else {
        return stashPendingActivity(caseId, c.inFlight, ev, info, loc);
      }
    }
    if (c.pendingActivity || c.awaitingActivity) clearPendingActivity(c);
    clearActivityDwell(c);
    // A newer real activity frame supersedes any observation preload still in
    // flight (e.g. a snapshot reveal or an older observation's preload).
    if (c.pendingFrame) {
      c.pendingFrame = null;
      c.frameToken = ++preloadSeq;
    }
    const token = ++preloadSeq;
    c.activityToken = token;
    const pending = { token, info, loc, ev };
    c.framePending = pending;
    const pre = new Image();
    pre.onload = () => {
      if (!frameImageMatchesViewport(pre, c)) {
        rejectFramePreload(caseId, token, pending);
        return;
      }
      finishFramePreload(caseId, token, info, loc, ev);
    };
    pre.onerror = () => rejectFramePreload(caseId, token, pending);
    pre.src = loc.src;
    return true;
  }

  function describeAction(d) {
    const name = d && d.target && d.target.name ? d.target.name : '';
    const type = d ? d.type : '';
    if (type === 'click') return name ? `点击「${name}」` : '点击';
    if (type === 'fill') return name ? `在「${name}」输入` : '输入内容';
    if (type === 'select') return name ? `选择「${name}」` : '选择';
    if (type === 'press_key') return '按键';
    if (type === 'wait') return '等待';
    if (type === 'done') return '操作结束';
    if (type === 'blocked') return '操作已停';
    if (type === 'close_app') return '关闭应用';
    if (type === 'open_app') return '重新打开应用';
    return type || '动作';
  }

  function inflightDescription(data) {
    const type = data ? data.type : '';
    const name = data && data.target && data.target.name ? data.target.name : '';
    const desc = data && data.description ? String(data.description) : describeAction(data || {});
    if (type === 'click') return name ? `正在点击「${name}」` : (/^正在/.test(desc) ? desc : `正在${desc}`);
    if (type === 'fill') return name ? `正在输入「${name}」` : (/^正在/.test(desc) ? desc : `正在${desc}`);
    if (type === 'select') return name ? `正在选择「${name}」` : (/^正在/.test(desc) ? desc : `正在${desc}`);
    if (type === 'press_key') return '正在按键';
    if (type === 'wait') return '正在等待';
    if (type === 'open_app') return '正在重新打开应用';
    if (type === 'close_app') return '正在关闭应用';
    return /^正在/.test(desc) ? desc : `正在${desc}`;
  }

  function stepNum(value) {
    const n = Number(value);
    return Number.isFinite(n) ? n : 0;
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
      moves.push({ x, y, t: tInt });
    }
    return moves;
  }

  function sampleMoveAt(samples, elapsedMs) {
    if (!samples.length) return null;
    if (elapsedMs <= samples[0].t) return samples[0];
    for (let i = 1; i < samples.length; i += 1) {
      const a = samples[i - 1];
      const b = samples[i];
      if (elapsedMs <= b.t) {
        const span = b.t - a.t;
        if (span <= 0) return b;
        const frac = (elapsedMs - a.t) / span;
        return { x: a.x + (b.x - a.x) * frac, y: a.y + (b.y - a.y) * frac };
      }
    }
    return samples[samples.length - 1];
  }

  function normalizeActionData(d) {
    return {
      type: String((d && d.type) || ''),
      ok: !!(d && d.ok),
      error: d && d.error ? String(d.error) : null,
      description: String((d && d.description) || ''),
      target: d && d.target && typeof d.target === 'object'
        ? { id: d.target.id || '', role: d.target.role || '', name: d.target.name || '' }
        : null,
      hit: validPoint(d && d.hit),
      focus: validPoint(d && d.focus),
      scroll: validPoint(d && d.scroll),
      element_box: validBox(d && d.element_box),
      moves: normalizeMoves(d && d.moves),
      blocked_requests: d && Array.isArray(d.blocked_requests) ? d.blocked_requests.map(String) : [],
    };
  }

  function actionFinalPoint(data) {
    const moves = data && data.moves ? data.moves : [];
    return (data && (data.hit || data.focus)) || (moves.length ? moves[moves.length - 1] : null);
  }

  function noteHit(c, data, step, ev) {
    if (!c || !data) return;
    if (!((data.type === 'click' || data.type === 'select') && data.hit)) return;
    let tsMs = Number(ev && ev.ts_ms);
    if (!Number.isFinite(tsMs)) {
      const parsed = parseTs(ev && ev.ts);
      tsMs = Number.isFinite(parsed) ? parsed : Date.now();
    }
    c.lastHit = {
      x: data.hit.x,
      y: data.hit.y,
      step,
      tsMs: Math.round(tsMs),
      ts: (ev && ev.ts) || '',
    };
  }

  function makeLastAction(data, step, ev) {
    return {
      type: data.type,
      ok: data.ok,
      error: data.error,
      description: data.description || describeAction(data),
      step,
      ts: (ev && ev.ts) || '',
      data,
    };
  }

  function cancelInFlightAnimation(caseId, opts = {}) {
    const c = S.cases.get(caseId);
    if (!c) return null;
    const old = c.inFlight;
    if (old) {
      c.visual.moveToken = (c.visual.moveToken || 0) + 1;
      c.inFlight = null;
    }
    if (opts.clearPending !== false) c.pendingObs = null;
    clearPendingActivity(c);
    clearOverlayDom(caseId);
    return old;
  }

  function spawnRipple(caseId, point, step) {
    const c = S.cases.get(caseId);
    const vp = viewViewport(c);
    if (!c || !vp) return;
    const win = windowEl(caseId);
    if (!win) return;
    const layer = win.querySelector('.ripples');
    if (!layer) return;
    const pos = pct(point, vp);
    const ring = el('span', 'ripple');
    ring.setAttribute('aria-hidden', 'true');
    if (step !== undefined && step !== null) ring.dataset.step = String(step);
    ring.style.left = pos.left;
    ring.style.top = pos.top;
    layer.appendChild(ring);
    const lifetime = isReducedMotion() ? 900 : 700;
    setTimeout(() => {
      if (ring.parentNode) ring.parentNode.removeChild(ring);
    }, lifetime);
  }

  function spawnScrollIndicator(caseId, point) {
    const c = S.cases.get(caseId);
    const vp = viewViewport(c);
    if (!c || !vp) return;
    const win = windowEl(caseId);
    if (!win) return;
    const layer = win.querySelector('.ripples');
    if (!layer) return;
    const pos = pct(point, vp);
    const tag = el('span', 'scroll-ind', '滚动');
    tag.setAttribute('aria-hidden', 'true');
    tag.style.left = pos.left;
    tag.style.top = pos.top;
    layer.appendChild(tag);
    setTimeout(() => {
      if (tag.parentNode) tag.parentNode.removeChild(tag);
    }, 900);
  }

  function spawnRippleOnce(caseId, step, point) {
    const c = S.cases.get(caseId);
    if (!c || !point) return;
    const key = String(step);
    if (c.ripplesShown.has(key)) return;
    c.ripplesShown.add(key);
    spawnRipple(caseId, point, step);
  }

  function startMoveAnimation(caseId, inFlight) {
    const c = S.cases.get(caseId);
    if (!c || !inFlight) return;
    const token = inFlight.token;
    const samples = inFlight.moves;
    const startPerf = inFlight.startedAt;
    const speed = inFlight.playbackSpeed || 1;
    const duration = inFlight.durationMs / speed;
    const frame = (now) => {
      if (S.cases.get(caseId) !== c) return;
      if ((c.visual.moveToken || 0) !== token) return;
      if (c.inFlight !== inFlight) return;
      const elapsed = now - startPerf;
      if (elapsed >= duration) {
        finishInFlightAnimation(caseId, inFlight);
        return;
      }
      const point = sampleMoveAt(samples, samples[0].t + elapsed * speed);
      if (point) {
        c.visual.cursor = { x: point.x, y: point.y, ts: '' };
        renderWindow(caseId);
      }
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }

  function finishInFlightAnimation(caseId, inFlight) {
    const c = S.cases.get(caseId);
    if (!c || c.inFlight !== inFlight) return;
    if ((c.visual.moveToken || 0) !== inFlight.token) return;
    c.visual.moveToken = (c.visual.moveToken || 0) + 1;
    c.inFlight = null;
    const data = inFlight.data;
    const step = inFlight.step;
    const finalPoint = inFlight.finalPoint;
    c.visual.cursor = { x: finalPoint.x, y: finalPoint.y, ts: inFlight.evTs || '' };
    // Arrival feedback fires exactly once, at hit/focus, still on the
    // pre-action frame; the new observation frame switches after this.
    if (data.type === 'fill' && data.focus) {
      c.visual.focus = { point: data.focus, box: data.element_box || null, ts: inFlight.evTs || '', step };
    } else if (data.type === 'fill') {
      c.visual.focus = null;
    }
    noteHit(c, data, step, { ts_ms: inFlight.evTsMs, ts: inFlight.evTs || '' });
    if ((data.type === 'click' || data.type === 'select') && data.hit) {
      spawnRippleOnce(caseId, step, data.hit);
    }
    if (data.scroll) {
      c.visual.scroll = { x: data.scroll.x, y: data.scroll.y, ts: inFlight.evTs || '' };
      spawnScrollIndicator(caseId, data.scroll);
    }
    renderWindow(caseId);
    const pendingObs = c.pendingObs;
    const pendingAct = c.pendingActivity;
    c.pendingObs = null;
    c.pendingActivity = null;
    // T-030R2 R9 + T-066 (B-01): after the arrival feedback fired once, the
    // newest real activity frame captured during this action is shown first;
    // the same action's authoritative observation snapshot takes over after
    // the minimum dwell (commitFrameDisplay schedules it). Only fall back to
    // the snapshot path right away when no frame was captured. A closed
    // observation always shows the placeholder immediately.
    if (pendingObs && pendingObs.obs && pendingObs.obs.app_state === 'closed') {
      clearPendingActivity(c);
      clearActivityDwell(c);
      queueObservationDisplay(caseId, pendingObs.obs, pendingObs.evTs, { animate: true });
      return;
    }
    if (pendingAct) {
      if (pendingObs) applyObservationMetadata(caseId, pendingObs.evTs, pendingObs.obs);
      releasePendingActivity(caseId, pendingAct, pendingObs);
    } else if (pendingObs) {
      presentObservation(caseId, pendingObs.obs, pendingObs.evTs, { animate: true });
    }
  }

  function applyActionStatic(c, ev, data, step, opts = {}) {
    const animate = opts.animate !== false;
    const spawn = opts.spawnRipple !== false && animate;
    clearPendingActivity(c);
    if (opts.invalidatePendingFrame !== false && c.pendingFrame) {
      const pendingStep = stepNum(c.pendingFrame.obs.step);
      if (pendingStep < step) {
        c.frameToken = ++preloadSeq;
        c.pendingFrame = null;
      }
    }
    c.lastUpdateTs = ev.ts || c.lastUpdateTs;
    c.lastAction = makeLastAction(data, step, ev);
    c.lastActionSeq = Number.isFinite(Number(ev.seq)) ? Number(ev.seq) : c.lastActionSeq + 1;
    // F-04: only the latest fill action may own a focus frame; every other
    // action (click/wait/open_app/close_app/press_key/select/done/blocked)
    // clears the old one immediately.
    if (data.type === 'fill' && data.focus) {
      c.visual.focus = { point: data.focus, box: data.element_box || null, ts: ev.ts || '', step };
    } else {
      c.visual.focus = null;
    }
    const frameReady = hasReadyFrame(c);
    const moves = data.moves || [];
    const finalPoint = actionFinalPoint(data);
    noteHit(c, data, step, ev);
    if (finalPoint && (moves.length || data.hit)) {
      c.visual.cursor = { x: finalPoint.x, y: finalPoint.y, ts: ev.ts || '' };
      if (spawn && (data.type === 'click' || data.type === 'select') && data.hit) {
        spawnRippleOnce(c.caseId, step, data.hit);
      }
    }
    if (data.scroll) {
      c.visual.scroll = { x: data.scroll.x, y: data.scroll.y, ts: ev.ts || '' };
      if (frameReady && animate) spawnScrollIndicator(caseIdOf(c), data.scroll);
    }
  }

  function caseIdOf(c) {
    return c ? c.caseId : '';
  }

  function applyAction(ev, d, caseId, animate = true) {
    if (!caseId) return;
    const c = S.cases.get(caseId);
    if (!c) return;
    const hasStep = d && d.step !== undefined && d.step !== null && Number.isFinite(Number(d.step));
    const step = hasStep ? Number(d.step) : c.step;
    const data = normalizeActionData(d);
    // A delayed/duplicate action for a frame step already displayed must never
    // be painted on that newer frame.
    if (hasStep && c.obs && step <= stepNum(c.obs.step)) return;
    if (hasStep && c.lastAction && step === stepNum(c.lastAction.step) && !c.inFlight) return;
    if (c.inFlight) {
      if (hasStep && step > c.inFlight.step) {
        // Overlapping/newer step arrived while an animation is still running:
        // cancel the expired motion + ripple (and the old step's queued frame)
        // and jump to the latest valid state: pointer at the newest real landing,
        // then the newest observation frame; no stale action on a new frame.
        const oldFinal = c.inFlight.finalPoint;
        cancelInFlightAnimation(caseId, { clearPending: true });
        applyActionStatic(c, ev, data, step, { animate: false, spawnRipple: false, invalidatePendingFrame: true });
        if (oldFinal && !actionFinalPoint(data)) {
          c.visual.cursor = { x: oldFinal.x, y: oldFinal.y, ts: ev.ts || '' };
        }
        return;
      }
      if (hasStep && step === c.inFlight.step) return; // same-step duplicate while moving
      if (hasStep && step < c.inFlight.step) return; // older action during a newer animation
      cancelInFlightAnimation(caseId, { clearPending: false });
    }
    const frameReady = hasReadyFrame(c);
    const reduced = isReducedMotion();
    const moves = data.moves || [];
    const finalPoint = actionFinalPoint(data);
    const canAnimate = !!(animate && !reduced && moves.length >= 2 && finalPoint && frameReady);
    if (canAnimate) {
      if (c.pendingFrame) {
        const pendingStep = stepNum(c.pendingFrame.obs.step);
        if (pendingStep < step) {
          c.frameToken = ++preloadSeq;
          c.pendingFrame = null;
        }
      }
      c.visual.moveToken = (c.visual.moveToken || 0) + 1;
      const token = c.visual.moveToken;
      c.lastUpdateTs = ev.ts || c.lastUpdateTs;
      c.lastAction = makeLastAction(data, step, ev);
      c.lastActionSeq = Number.isFinite(Number(ev.seq)) ? Number(ev.seq) : c.lastActionSeq + 1;
      // Clear the old focus frame immediately; a fill's new focus frame
      // appears only when the pointer reaches the field centre.
      c.visual.focus = null;
      const durationMs = Math.max(0, moves[moves.length - 1].t - moves[0].t);
      const playbackSpeed = S.replayMode ? Math.max(0.1, Number(S.replaySpeed) || 1) : 1;
      const inFlight = {
        step,
        data,
        moves,
        finalPoint,
        token,
        evTs: ev.ts || '',
        evTsMs: Number.isFinite(Number(ev.ts_ms)) ? Number(ev.ts_ms) : parseTs(ev.ts),
        startedAt: performance.now(),
        durationMs,
        playbackSpeed,
      };
      c.inFlight = inFlight;
      c.pendingObs = null;
      c.pendingActivity = null;
      c.awaitingActivity = null;
      c.framePending = null;
      c.activityToken = ++preloadSeq;
      clearActivityDwell(c);
      c.visual.cursor = { x: moves[0].x, y: moves[0].y, ts: '' };
      renderWindow(caseId);
      if (durationMs <= 0) finishInFlightAnimation(caseId, inFlight);
      else startMoveAnimation(caseId, inFlight);
      return;
    }
    // Static path: old events without moves, reduced-motion, fold/seek, or
    // no current frame to overlay. Keep the pointer on the real landing point.
    if (c.inFlight) cancelInFlightAnimation(caseId, { clearPending: false });
    applyActionStatic(c, ev, data, step, { animate, spawnRipple: animate, invalidatePendingFrame: true });
  }

  function applyVerdict(ev, d, caseId) {
    if (!caseId) return;
    const c = S.cases.get(caseId);
    if (!c) return;
    const result = String(d.result || 'BLOCKED');
    c.verdict = {
      result,
      reason: String(d.reason || ''),
      issue: d.issue && typeof d.issue === 'object' ? d.issue : null,
      missing: Array.isArray(d.missing) ? d.missing.map(String) : [],
    };
    c.result = result;
    c.lastUpdateTs = ev.ts || c.lastUpdateTs;
  }

  function applyEvent(ev, opts = {}) {
    if (!ev || typeof ev !== 'object') return false;
    if (ev.ts) S.lastEventTs = ev.ts;
    const d = ev.data && typeof ev.data === 'object' ? ev.data : {};
    const caseId = ev.case_id || d.case_id || null;
    let record = true;
    switch (ev.type) {
      case 'run_started':
        applyRunStarted(ev, d);
        break;
      case 'case_started':
        applyCaseStarted(ev, d, caseId);
        break;
      case 'status':
        applyStatus(ev, d, caseId);
        break;
      case 'observation':
        applyObservation(ev, d, caseId, opts.animate !== false);
        break;
      case 'frame':
        record = applyFrame(ev, d, caseId, opts.animate !== false);
        break;
      case 'action':
        applyAction(ev, d, caseId, opts.animate !== false);
        break;
      case 'verdict':
        applyVerdict(ev, d, caseId);
        break;
      case 'run_finished':
        S.runFinished = String(d.status || 'completed');
        S.runFinishedTs = ev.ts || new Date().toISOString();
        break;
      default:
        break;
    }
    if (record && !opts.fold) S.events.push(ev);
    return record;
  }

  function computeStats() {
    // F-02: every top metric counts must-test sessions (windows) only;
    // explore-only users/cases never enter the active/queued/verified denominator.
    let active = 0;
    let queued = 0;
    const issueKeys = new Set();
    let verified = 0;
    let blocked = 0;
    const mustCases = [];
    for (const caseId of S.windowOrder) {
      const c = S.cases.get(caseId);
      if (c) mustCases.push(c);
    }
    for (const c of mustCases) {
      const terminalState = !!(c.state && TERMINAL_STATES.has(c.state));
      const terminal = !!(c.verdict || terminalState || S.runFinished);
      if (c.started) {
        if (!terminal && c.state !== 'waiting') active += 1;
      } else if (!S.runFinished && !c.verdict) {
        queued += 1;
      }
      if (c.verdict) {
        const r = c.verdict.result;
        if (r === 'PASS' || r === 'FAIL') verified += 1;
        if (r === 'BLOCKED') blocked += 1;
        if (r === 'FAIL') {
          const issue = c.verdict.issue;
          issueKeys.add(issue ? `${issue.category || ''}|${issue.priority || ''}|${issue.title || ''}` : `case:${c.caseId}`);
        }
      }
    }
    return {
      active,
      queued,
      verified,
      mustTotal: S.mustTotal,
      issues: issueKeys.size,
      blocked,
    };
  }

  /* -------------------------------------------------------------------- DOM */

  function windowEl(caseId) {
    const grid = $('#live-grid');
    if (!grid) return null;
    return $$('.window', grid).find((w) => w.dataset.caseId === caseId) || null;
  }

  const WINDOW_TEMPLATE = `
    <header class="win-head">
      <span class="win-badge" aria-hidden="true"></span>
      <span class="win-name"><span class="win-name-short"></span><span class="win-name-sep"></span><span class="win-name-role"></span></span>
      <span class="win-case mono"></span>
      <span class="win-state"></span>
      <button class="win-zoom btn btn-ghost btn-small" type="button" hidden aria-pressed="false">原尺寸</button>
      <button class="win-focus btn btn-ghost btn-small" type="button" aria-pressed="false">聚焦</button>
    </header>
    <div class="win-goal"></div>
    <div class="stage">
      <div class="frame-fit" hidden>
        <img class="frame-img" alt="" draggable="false">
        <div class="overlay">
          <div class="focus-box" hidden></div>
          <div class="ripples"></div>
          <div class="scroll-ind" hidden></div>
          <div class="cursor" hidden>
            <svg class="cursor-arrow" viewBox="0 0 16 22" width="20" height="25" aria-hidden="true" focusable="false"><path d="M0 0 L0 17 L5.2 12.6 L8.4 19.6 L11.2 18.3 L8 11.2 L14.5 10.8 Z"/></svg>
            <span class="cursor-tag"></span>
          </div>
        </div>
      </div>
      <div class="stage-empty">
        <span class="stage-empty-main"></span>
        <span class="stage-empty-sub"></span>
      </div>
    </div>
    <footer class="win-foot">
      <span class="win-step"></span>
      <span class="win-action"></span>
      <span class="win-time mono"></span>
      <span class="win-verdict" hidden></span>
      <button class="win-trace btn btn-ghost btn-small" type="button">轨迹</button>
    </footer>
  `;

  function createWindow(caseId) {
    const win = document.createElement('article');
    win.dataset.caseId = caseId;
    win.tabIndex = -1;
    win.innerHTML = WINDOW_TEMPLATE;
    win.querySelector('.win-focus').addEventListener('click', (event) => {
      event.stopPropagation();
      focusCase(caseId);
    });
    win.querySelector('.win-trace').addEventListener('click', (event) => {
      event.stopPropagation();
      S.selectedCaseId = caseId;
      openTrace(caseId);
    });
    win.querySelector('.win-zoom').addEventListener('click', (event) => {
      event.stopPropagation();
      toggleZoom(caseId);
    });
    const stage = win.querySelector('.stage');
    stage.addEventListener('click', () => {
      if (S.focusedCaseId === caseId && !S.zoomedCaseId) return;
      S.selectedCaseId = caseId;
      S.focusedCaseId = caseId;
      S.zoomedCaseId = null;
      renderAll();
    });
    const img = win.querySelector('.frame-img');
    img.addEventListener('load', () => {
      const c = S.cases.get(caseId);
      if (c) c.imgState = { src: img.getAttribute('src'), status: 'loaded' };
      renderWindow(caseId);
      layoutFrame(win);
    });
    img.addEventListener('error', () => {
      const c = S.cases.get(caseId);
      if (c) c.imgState = { src: img.getAttribute('src'), status: 'error' };
      renderWindow(caseId);
    });
    if (typeof ResizeObserver === 'function') {
      const ro = new ResizeObserver(() => layoutFrame(win));
      ro.observe(stage);
      win._ro = ro;
    }
    return win;
  }

  function ensureWindows() {
    S.windowOrder = S.windowOrder.filter((caseId) => S.cases.has(caseId));
    const order = S.windowOrder;
    const wanted = new Set(order);
    if (S.selectedCaseId && !wanted.has(S.selectedCaseId)) S.selectedCaseId = order[0] || null;
    if (S.focusedCaseId && !wanted.has(S.focusedCaseId)) S.focusedCaseId = null;
    if (!S.selectedCaseId && order.length) S.selectedCaseId = order[0];
    if (S.zoomedCaseId && S.focusedCaseId !== S.zoomedCaseId) S.zoomedCaseId = null;
    const grid = $('#live-grid');
    if (!grid) return;
    for (const win of $$('.window', grid)) {
      if (!wanted.has(win.dataset.caseId)) {
        if (win._ro) {
          try { win._ro.disconnect(); } catch (_) {}
        }
        win.remove();
      }
    }
    const ordered = [];
    for (const caseId of order) {
      const c = S.cases.get(caseId);
      const user = identityForCase(c);
      if (!c || !user) continue;
      let win = windowEl(caseId);
      if (!win) win = createWindow(caseId);
      win.dataset.caseId = caseId;
      win.dataset.userId = user.userId;
      win.className = `window u-c${user.colorIndex + 1}` +
        (caseId === S.selectedCaseId ? ' is-selected' : '') +
        (caseId === S.focusedCaseId ? ' is-focused' : '');
      ordered.push(win);
    }
    // Reconcile order without moving windows that are already in place.
    // Re-inserting a node restarts CSS animations on its descendants, which
    // made an already-finished .ripple replay on every unrelated event/render
    // (T-030R R1). Only insert nodes that are new or out of order.
    let ref = grid.firstElementChild;
    for (const win of ordered) {
      if (ref === win) {
        ref = ref.nextElementSibling;
        continue;
      }
      grid.insertBefore(win, ref);
    }
    const n = order.length;
    grid.dataset.layout = n <= 5 ? String(n) : 'many';
    grid.classList.toggle('is-focused', !!S.focusedCaseId && wanted.has(S.focusedCaseId));
  }

  function windowStateInfo(c) {
    if (!c) return { stateText: '等待中', detail: '等待分配任务', cls: 'queued' };
    if (!c.started) {
      if (S.runFinished) {
        return { stateText: '未运行', detail: '本轮未运行', cls: 'queued' };
      }
      return { stateText: '排队中', detail: '等待执行资源', cls: 'queued' };
    }
    const st = c.state || 'acting';
    if (c.verdict) {
      // The final verdict is the only primary result badge; the state chip is neutral.
      return { stateText: '已结束', detail: c.verdict.reason || '已结束', cls: 'done' };
    }
    if (TERMINAL_STATES.has(st)) {
      // Operator stopped/ended, but the independent verdict has not arrived yet.
      // Do not present blocked/stopped as a final conclusion or show "受阻" here.
      return { stateText: '操作已停，正在核验', detail: '等待最终判定', cls: 'active' };
    }
    if (st === 'waiting') return { stateText: '等待中', detail: c.label || '等待中', cls: 'waiting' };
    return { stateText: '操作中', detail: c.label || DEFAULT_LABELS[st] || '操作中', cls: 'active' };
  }

  function missingVerification(c) {
    if (!c) return '';
    if (c.verdict && c.verdict.result === 'BLOCKED') {
      const missing = c.verdict.missing || [];
      for (const item of missing) {
        const text = String(item || '').trim();
        if (!text) continue;
        return /^未验证/.test(text) ? text : `未验证：${text}`;
      }
      if (c.verdict.reason) return `阻塞原因：${c.verdict.reason}`;
      return '阻塞 BLOCKED';
    }
    if (!c.verdict && (c.state === 'stopped' || c.state === 'blocked')) {
      const label = String(c.label || '').trim();
      if (!label || label === '等待开始' || label.includes('受阻')) return '';
      return label === '已停止' ? label : `停止原因：${label}`;
    }
    return '';
  }

  function windowFooterLine(c) {
    if (!c) return '等待分配任务';
    let line;
    if (c.inFlight) {
      line = inflightDescription(c.inFlight.data);
    } else {
      // While the user is thinking or waiting with no newer action, show the real status label.
      if (c.state === 'thinking' || c.state === 'waiting') {
        if (!c.lastAction || c.lastStatusSeq > c.lastActionSeq) {
          line = c.label || DEFAULT_LABELS[c.state] || (c.state === 'waiting' ? '等待中' : '正在判断下一步');
        }
      }
      if (line === undefined && c.lastAction) {
        const a = c.lastAction;
        if (a.type === 'blocked') {
          line = '操作已停';
        } else if (a.type === 'done') {
          // "done" here is the operator ending its trail, not a task verdict.
          line = '操作结束';
        } else {
          const desc = a.description || describeAction(a.data || {});
          if (a.ok) {
            const blockedReqs = a.data && a.data.blocked_requests ? a.data.blocked_requests : [];
            line = blockedReqs.length ? `${desc} · 已拦截越界请求：${blockedReqs[0]}` : desc;
          } else {
            const err = a.error || '未成功';
            line = a.type === 'click' && !(a.data && a.data.hit)
              ? `未点击 · ${desc} · ${err}`
              : `${desc} · ${err}`;
          }
        }
      }
      if (line === undefined) {
        const info = windowStateInfo(c);
        if (c.started && TERMINAL_STATES.has(c.state || '') && !c.verdict) line = info.stateText;
        else line = info.detail;
      }
    }
    const extra = missingVerification(c);
    if (extra && !line.includes(extra)) line = `${line} · ${extra}`;
    return line;
  }

  function stagePlaceholder(c, imgFailed) {
    if (!c) return { main: '等待分配任务', sub: '尚未分配必测案例' };
    const view = c.view || null;
    if (!c.started && !c.obs && !view) {
      if (S.runFinished) return { main: '未运行', sub: '本轮未运行' };
      return { main: '排队中', sub: '等待执行资源' };
    }
    if (!c.obs && !view) return { main: '正在打开页面', sub: '等待真实画面' };
    if (view && view.app_state === 'closed') return { main: '应用已关闭', sub: '等待重新打开' };
    if (imgFailed) {
      return { main: '画面暂不可用', sub: c.lastUpdateTs ? `最后更新于 ${clock(c.lastUpdateTs)}` : '未能加载真实截图' };
    }
    return { main: '正在打开页面', sub: '等待真实画面' };
  }

  function renderWindow(caseId) {
    const c = S.cases.get(caseId);
    const win = windowEl(caseId);
    if (!c || !win) return;
    const user = identityForCase(c);
    const multi = mustCountForUser(user.userId) > 1;
    const parts = userParts(user);
    const num = pad2(user.order + 1);
    win.dataset.userId = user.userId;
    win.querySelector('.win-badge').textContent = num;
    const nameEl = win.querySelector('.win-name');
    if (nameEl) {
      const shortEl = nameEl.querySelector('.win-name-short');
      const sepEl = nameEl.querySelector('.win-name-sep');
      const roleEl = nameEl.querySelector('.win-name-role');
      if (shortEl && roleEl) {
        shortEl.textContent = parts.short;
        if (sepEl) sepEl.textContent = parts.role ? ' · ' : '';
        roleEl.textContent = parts.role || '';
      } else {
        nameEl.textContent = parts.role ? `${parts.short} · ${parts.role}` : parts.short;
      }
    }
    const caseEl = win.querySelector('.win-case');
    if (caseEl) caseEl.textContent = c.caseId;
    const info = windowStateInfo(c);
    const stateEl = win.querySelector('.win-state');
    stateEl.textContent = info.stateText;
    stateEl.dataset.state = info.cls;
    const goalEl = win.querySelector('.win-goal');
    goalEl.textContent = c.title || c.goal || '等待任务';
    goalEl.title = c.goal ? `${c.caseId} · ${c.goal}` : c.caseId;
    const isFocused = S.focusedCaseId === caseId;
    const focusBtn = win.querySelector('.win-focus');
    focusBtn.setAttribute('aria-pressed', String(isFocused));
    const zoomBtn = win.querySelector('.win-zoom');
    zoomBtn.hidden = !isFocused;
    const zoomed = isFocused && S.zoomedCaseId === caseId;
    zoomBtn.textContent = zoomed ? '适配画面' : '原尺寸';
    zoomBtn.setAttribute('aria-pressed', String(zoomed));

    const view = c.view || null;
    const vp = viewViewport(c);
    const src = view ? view.src : '';
    const img = win.querySelector('.frame-img');
    const fit = win.querySelector('.frame-fit');
    const empty = win.querySelector('.stage-empty');
    const imgFailed = !!(c.imgState && c.imgState.src === src && c.imgState.status === 'error');
    const showFrame = !!(view && view.app_state === 'open' && view.src && !imgFailed);
    const displayStep = view && view.kind === 'frame'
      ? Math.max(stepNum(c.step), view.frame && view.frame.step !== null && view.frame.step !== undefined ? stepNum(view.frame.step) : 0)
      : (view && view.step !== undefined && view.step !== null ? view.step : c.step);
    if (showFrame) {
      fit.hidden = false;
      empty.hidden = true;
      if (img.getAttribute('src') !== src) {
        if (c.imgState && c.imgState.src !== src) c.imgState = null;
        img.setAttribute('src', src);
        img.alt = `真实浏览器画面：${parts.short} ${c.caseId} 第 ${displayStep} 步`;
      } else if (img.alt !== `真实浏览器画面：${parts.short} ${c.caseId} 第 ${displayStep} 步`) {
        img.alt = `真实浏览器画面：${parts.short} ${c.caseId} 第 ${displayStep} 步`;
      }
      img.dataset.frameStep = String(displayStep);
      win.dataset.frameStep = String(displayStep);
    } else {
      fit.hidden = true;
      empty.hidden = false;
      const ph = stagePlaceholder(c, imgFailed);
      win.querySelector('.stage-empty-main').textContent = ph.main;
      win.querySelector('.stage-empty-sub').textContent = ph.sub;
    }
    // Activity frame timing evidence per window (T-030R R2): capture ts,
    // interval from previous displayed frame, display latency and last hit;
    // stamped on both the window (persistent) and the current frame image.
    const af = c.frame || null;
    const isFrameView = !!(showFrame && view && view.kind === 'frame' && af && view.frame === af);
    if (af) {
      win.dataset.frameTs = String(af.capturedMs);
      win.dataset.frameIntervalMs = String(af.intervalMs);
      win.dataset.frameDisplayLatencyMs = String(af.latencyMs);
      win.dataset.frameIndex = String(af.index);
      win.dataset.frameCount = String(c.frameCount || af.index);
      win.dataset.framePath = af.path;
    } else {
      delete win.dataset.frameTs;
      delete win.dataset.frameIntervalMs;
      delete win.dataset.frameDisplayLatencyMs;
      delete win.dataset.frameIndex;
      delete win.dataset.frameCount;
      delete win.dataset.framePath;
    }
    if (isFrameView && af) {
      img.dataset.frameTs = String(af.capturedMs);
      img.dataset.frameIntervalMs = String(af.intervalMs);
      img.dataset.frameDisplayLatencyMs = String(af.latencyMs);
      img.dataset.frameIndex = String(af.index);
      img.dataset.framePath = af.path;
    } else {
      delete img.dataset.frameTs;
      delete img.dataset.frameIntervalMs;
      delete img.dataset.frameDisplayLatencyMs;
      delete img.dataset.frameIndex;
      delete img.dataset.framePath;
    }
    const hit = c.lastHit || null;
    if (hit) {
      win.dataset.lastHitTs = String(hit.tsMs);
      win.dataset.hitTs = String(hit.tsMs);
      if (isFrameView) {
        img.dataset.lastHitTs = String(hit.tsMs);
        img.dataset.hitTs = String(hit.tsMs);
      } else {
        delete img.dataset.lastHitTs;
        delete img.dataset.hitTs;
      }
    } else {
      delete win.dataset.lastHitTs;
      delete win.dataset.hitTs;
      delete img.dataset.lastHitTs;
      delete img.dataset.hitTs;
    }

    const cursorEl = win.querySelector('.cursor');
    const focusBox = win.querySelector('.focus-box');
    const scrollEl = win.querySelector('.scroll-ind');
    const canOverlay = !!(showFrame && vp);
    const vis = c.visual;
    if (canOverlay && vis && vis.cursor) {
      cursorEl.hidden = false;
      const pos = pct(vis.cursor, vp);
      cursorEl.style.transition = 'none';
      cursorEl.style.left = pos.left;
      cursorEl.style.top = pos.top;
      cursorEl.classList.toggle('tag-left', vis.cursor.x > vp.width * 0.78);
      cursorEl.classList.toggle('tag-above', vis.cursor.y > vp.height * 0.82);
      cursorEl.querySelector('.cursor-tag').textContent = parts.short;
    } else {
      cursorEl.hidden = true;
    }
    // F-04: focus frame is shown only while the latest action is a fill with focus.
    const focusValid = !!(canOverlay && vis && vis.focus && vis.focus.box &&
      c.lastAction && c.lastAction.type === 'fill');
    if (focusValid) {
      focusBox.hidden = false;
      const b = vis.focus.box;
      focusBox.style.left = `${(b.x / vp.width) * 100}%`;
      focusBox.style.top = `${(b.y / vp.height) * 100}%`;
      focusBox.style.width = `${(b.width / vp.width) * 100}%`;
      focusBox.style.height = `${(b.height / vp.height) * 100}%`;
    } else {
      focusBox.hidden = true;
    }
    if (canOverlay && vis && vis.scroll) {
      scrollEl.hidden = false;
      const pos = pct(vis.scroll, vp);
      scrollEl.style.left = pos.left;
      scrollEl.style.top = pos.top;
    } else {
      scrollEl.hidden = true;
    }

    const stepEl = win.querySelector('.win-step');
    stepEl.textContent = c.started || c.step > 0 || c.obs || view ? `第 ${c.step} 步` : '等待开始';
    const actionEl = win.querySelector('.win-action');
    const line = windowFooterLine(c);
    actionEl.textContent = line;
    actionEl.title = line;
    actionEl.classList.toggle('is-error', !!(c.lastAction && !c.lastAction.ok));
    win.querySelector('.win-time').textContent = c.lastUpdateTs ? clock(c.lastUpdateTs) : '';
    const verdictEl = win.querySelector('.win-verdict');
    if (c.verdict) {
      const result = c.verdict.result;
      verdictEl.hidden = false;
      verdictEl.textContent = `${RESULT_SYMBOL[result] || ''} ${RESULT_TEXT[result] || result}`.trim();
      verdictEl.className = `win-verdict result-${result}`;
      verdictEl.title = c.verdict.reason || '';
    } else {
      verdictEl.hidden = true;
      verdictEl.textContent = '';
      verdictEl.title = '';
    }
    win.setAttribute('aria-label', `${num} ${parts.short}${multi ? ` · ${c.caseId}` : ''} 的浏览器窗口`);
  }

  function renderWindows() {
    for (const caseId of S.windowOrder) renderWindow(caseId);
  }

  function layoutFrame(win) {
    if (!win) return;
    const caseId = win.dataset.caseId;
    const c = S.cases.get(caseId);
    const view = c && (c.view || null);
    const stage = win.querySelector('.stage');
    const fit = win.querySelector('.frame-fit');
    const img = win.querySelector('.frame-img');
    if (!view || view.app_state !== 'open' || !view.src || fit.hidden) return;
    let vw = view.viewport ? view.viewport.width : 0;
    let vh = view.viewport ? view.viewport.height : 0;
    if (!vw || !vh) {
      vw = img.naturalWidth || 0;
      vh = img.naturalHeight || 0;
    }
    if (!vw || !vh) return;
    const zoomed = S.focusedCaseId === caseId && S.zoomedCaseId === caseId;
    stage.classList.toggle('zoomed', zoomed);
    if (zoomed) {
      fit.style.left = '0px';
      fit.style.top = '0px';
      fit.style.width = `${vw}px`;
      fit.style.height = `${vh}px`;
      return;
    }
    const cw = stage.clientWidth;
    const ch = stage.clientHeight;
    if (!cw || !ch) return;
    const scale = Math.min(cw / vw, ch / vh);
    const w = Math.max(1, vw * scale);
    const h = Math.max(1, vh * scale);
    fit.style.width = `${w}px`;
    fit.style.height = `${h}px`;
    fit.style.left = `${Math.max(0, (cw - w) / 2)}px`;
    fit.style.top = `${Math.max(0, (ch - h) / 2)}px`;
  }

  function layoutAllFrames() {
    for (const win of $$('.window', $('#live-grid'))) layoutFrame(win);
  }

  function renderStreamChip() {
    const chip = $('#stream-chip');
    if (!chip) return;
    let text = '连接中…';
    let cls = 'chip-connecting';
    if (S.error === 'not-found') {
      text = '找不到运行';
      cls = 'chip-error';
    } else if (S.error) {
      text = '连接失败';
      cls = 'chip-error';
    } else if (S.stream === 'unavailable') {
      text = '步骤快照';
      cls = 'chip-muted';
    } else if (S.replayMode) {
      if (S.stream === 'replay-ready') {
        text = '回放';
        cls = 'chip-replay';
      } else if (S.stream === 'replay-loading-retry') {
        text = '连接重试中…';
        cls = 'chip-retry';
      } else {
        text = '回放载入中…';
        cls = 'chip-connecting';
      }
    } else if (S.stream === 'live') {
      text = '实时';
      cls = 'chip-live';
    } else if (S.stream === 'retry') {
      const stamp = clock(S.lastEventTs || new Date().toISOString());
      text = `连接重试中 · 最后更新于 ${stamp}`;
      cls = 'chip-retry';
    } else if (S.stream === 'closed') {
      text = S.runFinished ? '已结束' : '连接已关闭';
      cls = 'chip-closed';
    } else if (S.stream === 'connecting' || S.stream === 'init') {
      text = '连接中…';
      cls = 'chip-connecting';
    }
    chip.textContent = text;
    chip.className = `chip ${cls}`;
  }

  /* T-041 (F-02): actual runtime facts from run meta only, never inferred
   * from plan.json or the plan preview. Missing model-mode record stays
   * "模型模式未记录"; credential-like values are never rendered. */
  function sanitizeRuntimeText(raw) {
    if (typeof raw !== 'string') return '';
    let text = raw
      .replace(/[\u0000-\u001f\u007f]+/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
    if (!text) return '';
    if (/(?:sk-[A-Za-z0-9_-]{8,}|bearer\s+[A-Za-z0-9._~+/=-]{8,}|api[_-]?key\s*[:=]|secret\s*[:=]|password\s*[:=]|token\s*[:=])/i.test(text)) {
      return '';
    }
    return text;
  }

  function truncateRuntimeText(text, maxChars) {
    const limit = maxChars || 40;
    const chars = Array.from(text);
    if (chars.length <= limit) return text;
    return `${chars.slice(0, limit).join('')}…`;
  }

  function normalizeRuntimeExecutor(raw) {
    const value = sanitizeRuntimeText(raw);
    if (!value) return { label: '本地隔离 Chrome', key: 'local-chrome' };
    const low = value.toLowerCase();
    if (low === 'local-chrome' || low === 'local_chrome' || low === 'localchrome') {
      return { label: '本地隔离 Chrome', key: 'local-chrome' };
    }
    if (/云端|隔离云|cloud|remote/.test(low)) {
      return { label: '隔离云浏览器', key: 'cloud-browser' };
    }
    return { label: truncateRuntimeText(value), key: 'other' };
  }

  function normalizeRuntimeModel(raw) {
    const value = sanitizeRuntimeText(raw);
    if (!value) return { label: '模型模式未记录', key: 'unrecorded' };
    const low = value.toLowerCase();
    if (low === 'deepseek') return { label: 'DeepSeek', key: 'deepseek' };
    if (low === 'deepseek+jev') return { label: 'DeepSeek + Jev', key: 'deepseek-jev' };
    return { label: truncateRuntimeText(value), key: 'other' };
  }

  function deriveRuntimeDisplay(meta) {
    const runtime = meta && typeof meta === 'object' && meta.runtime && typeof meta.runtime === 'object'
      ? meta.runtime
      : null;
    const executor = normalizeRuntimeExecutor(runtime ? runtime.executor : null);
    const model = normalizeRuntimeModel(runtime ? runtime.model_mode : null);
    return {
      label: `实际模式：${executor.label} · ${model.label}`,
      key: `${executor.key}-${model.key}`,
    };
  }

  function renderRuntimeLabel() {
    const node = $('#runtime-label');
    if (!node) return;
    const runtime = deriveRuntimeDisplay(S.meta);
    node.textContent = runtime.label;
    node.dataset.runtime = runtime.key;
  }

  function renderTop() {
    $('#run-id').textContent = S.runId ? `运行编号 ${S.runId}` : '';
    const product = S.product || (S.meta && S.meta.product) || null;
    if (product && product.name) {
      const plat = PLATFORM_TEXT[product.platform] || product.platform || '';
      $('#product-label').textContent = plat ? `${product.name} · ${plat}` : String(product.name);
    } else {
      $('#product-label').textContent = S.stream === 'init' ? '加载中…' : '正在规划';
    }
    $('#replay-badge').hidden = !S.replayMode;
    renderRuntimeLabel();
    renderStreamChip();
    const snapshotBadge = $('#snapshot-badge');
    if (snapshotBadge) {
      const stepLevelOnly = !S.error && S.stream !== 'unavailable' && (
        S.replayMode ||
        S.stream === 'live' || S.stream === 'retry' || S.stream === 'closed'
      );
      snapshotBadge.hidden = !stepLevelOnly;
      const hasActivity = !!S.hasFrames;
      snapshotBadge.textContent = hasActivity ? '活动画面' : '步骤快照';
      snapshotBadge.classList.toggle('badge-activity', hasActivity);
      snapshotBadge.classList.toggle('badge-snapshot', !hasActivity);
    }
    const stats = computeStats();
    $('#stat-active').textContent = `活跃 ${stats.active}`;
    $('#stat-queued').textContent = `排队 ${stats.queued}`;
    $('#stat-verified').textContent = stats.mustTotal === null ? '正在规划' : `已验证 ${stats.verified}/${stats.mustTotal}`;
    $('#stat-issues').textContent = `已发现问题 ${stats.issues}`;
    $('#stat-blocked').textContent = `阻塞 ${stats.blocked}`;
    const showReport = !!S.runId && (!!S.runFinished || S.reportAvailable || !!(S.meta && S.meta.report_available));
    const link = $('#report-link');
    link.href = `/report/${encodeURIComponent(S.runId || '')}`;
    link.hidden = !showReport;
    const productName = product && product.name ? product.name : 'TapJury';
    document.title = `${S.replayMode ? '回放' : '实况'} · ${productName} · TapJury`;
    const motionBtn = $('#btn-motion');
    const reduced = isReducedMotion();
    motionBtn.textContent = `减弱动效：${reduced ? '开' : '关'}`;
    motionBtn.setAttribute('aria-pressed', String(reduced));
  }

  function renderElapsed() {
    const elEl = $('#elapsed');
    if (!elEl) return;
    const start = parseTs(S.runStartedTs);
    if (!Number.isFinite(start)) {
      elEl.textContent = '00:00';
      return;
    }
    let end;
    if (S.replayMode) {
      const last = S.events.length ? S.events[S.events.length - 1] : null;
      const lastTs = last ? parseTs(last.ts) : NaN;
      end = Number.isFinite(lastTs) ? lastTs : start;
    } else if (S.runFinishedTs) {
      end = parseTs(S.runFinishedTs);
    } else {
      end = Date.now();
    }
    elEl.textContent = formatDuration((Number.isFinite(end) ? end - start : 0) / 1000);
  }

  function setStatePanel(title, detail, actions) {
    const panel = $('#state-panel');
    panel.hidden = false;
    $('#state-title').textContent = title;
    $('#state-detail').textContent = detail || '';
    const wrap = $('#state-actions');
    wrap.textContent = '';
    for (const action of actions || []) {
      if (action.href) {
        const a = el('a', action.className || 'btn btn-ghost', action.label);
        a.href = action.href;
        wrap.appendChild(a);
      } else {
        const b = el('button', action.className || 'btn btn-ghost', action.label);
        b.type = 'button';
        b.addEventListener('click', action.onClick);
        wrap.appendChild(b);
      }
    }
  }

  function renderStatePanel() {
    if (S.windowOrder.length > 0) {
      $('#state-panel').hidden = true;
      return;
    }
    if (!S.runId) {
      setStatePanel('缺少运行编号', '请从报告或运行入口打开实况页。', [{ href: '/', label: '返回首页', className: 'btn btn-primary' }]);
      return;
    }
    if (S.error === 'not-found') {
      setStatePanel('找不到这次运行', '请确认运行编号是否正确，或回到首页重新开始测试。', [{ href: '/', label: '返回首页', className: 'btn btn-primary' }]);
      return;
    }
    if (S.error) {
      setStatePanel('无法载入运行信息', '本机服务可能暂时不可用，请检查服务后重试。', [
        { label: '重试', className: 'btn btn-primary', onClick: retryAll },
      ]);
      return;
    }
    if (S.stream === 'unavailable') {
      const detail = S.unavailableReason && S.unavailableReason !== '该运行没有实时事件记录（步骤快照）'
        ? S.unavailableReason
        : '旧版本运行没有坐标与实时事件，不会补造鼠标位置；可在报告中查看步骤快照与证据。';
      const actions = S.reportAvailable
        ? [{ href: `/report/${encodeURIComponent(S.runId)}`, label: '查看报告', className: 'btn btn-primary' }]
        : [];
      setStatePanel('该运行没有实时事件记录（步骤快照）', detail, actions);
      return;
    }
    if (S.replayMode) {
      if (S.stream === 'replay-loading' || S.stream === 'replay-loading-retry') {
        setStatePanel('正在载入回放…', '正在读取这次运行的真实事件记录，载入后可按时间回放。', []);
      } else {
        setStatePanel('回放暂无内容', '这次回放没有可用的事件记录。', []);
      }
      return;
    }
    if (S.meta && (S.meta.pending || S.meta.status === 'queued')) {
      setStatePanel('排队中 · 正在准备运行', '确认测试任务后会启动真实浏览器，这里将出现每位 AI 用户的窗口。', []);
      return;
    }
    setStatePanel('正在连接…', '正在等待真实执行事件；如有运行在启动，窗口会在第一批事件到达后出现。', []);
  }

  function renderControls() {
    const replay = S.replayMode;
    const liveGroup = $('.bar-live');
    const replayGroup = $('.bar-replay');
    if (liveGroup) liveGroup.hidden = replay;
    if (replayGroup) replayGroup.hidden = !replay;
    const hasWindows = S.windowOrder.length > 0;
    const selectedCase = S.selectedCaseId ? S.cases.get(S.selectedCaseId) : null;
    const selectedUser = identityForCase(selectedCase);
    const liveRunning = !replay && !S.runFinished && S.stream !== 'unavailable' && S.stream !== 'error' && !!S.runId;
    const overview = $('#btn-overview');
    overview.disabled = !hasWindows;
    overview.setAttribute('aria-pressed', String(!S.focusedCaseId));
    const focusBtn = $('#btn-focus');
    focusBtn.disabled = !selectedCase;
    focusBtn.setAttribute('aria-pressed', String(!!S.focusedCaseId && S.focusedCaseId === S.selectedCaseId));
    $('#btn-trace').disabled = !selectedCase;
    const stopUser = $('#btn-stop-user');
    stopUser.disabled = !selectedCase || !liveRunning;
    if (selectedCase && selectedUser) {
      const short = userParts(selectedUser).short;
      const multi = mustCountForUser(selectedUser.userId) > 1;
      stopUser.textContent = `停止${short}`;
      stopUser.setAttribute('aria-label', `停止 ${short}${multi ? `（${selectedCase.caseId}）` : ''} 的用例`);
    } else {
      stopUser.textContent = '停止此人';
      stopUser.setAttribute('aria-label', '停止当前会话的用例');
    }
    const stopAll = $('#btn-stop-all');
    stopAll.disabled = !liveRunning || !S.runId;
  }

  function renderUserSwitch() {
    const wrap = $('#user-switch');
    if (!wrap) return;
    const wanted = new Set(S.windowOrder);
    for (const [caseId, btn] of Array.from(switchEls.entries())) {
      if (!wanted.has(caseId)) {
        btn.remove();
        switchEls.delete(caseId);
      }
    }
    // R10: reconcile by case_id so each participant/window keeps exactly one
    // button (no duplicates after seek/restart, at most one pressed highlight).
    const keep = new Set();
    let ref = wrap.firstElementChild;
    for (const caseId of S.windowOrder) {
      const c = S.cases.get(caseId);
      const user = identityForCase(c);
      if (!c || !user) continue;
      let btn = switchEls.get(caseId);
      if (!btn) {
        btn = document.createElement('button');
        btn.type = 'button';
        const dot = el('span', 'u-dot');
        dot.setAttribute('aria-hidden', 'true');
        btn.appendChild(dot);
        btn.appendChild(el('span', 'user-btn-label'));
        btn.addEventListener('click', () => selectCase(caseId));
        switchEls.set(caseId, btn);
      }
      btn.className = `user-btn u-c${user.colorIndex + 1}`;
      btn.dataset.switchUser = user.userId;
      btn.dataset.switchCase = caseId;
      const parts = userParts(user);
      const multi = mustCountForUser(user.userId) > 1;
      const label = `${pad2(user.order + 1)} ${parts.short}${multi ? ` · ${caseId}` : ''}`;
      btn.querySelector('.user-btn-label').textContent = label;
      btn.setAttribute('aria-pressed', String(S.selectedCaseId === caseId));
      btn.setAttribute('aria-label', `查看 ${label} 的窗口`);
      keep.add(btn);
      if (ref === btn) {
        ref = ref.nextElementSibling;
      } else {
        wrap.insertBefore(btn, ref);
      }
    }
    for (const child of Array.from(wrap.children)) {
      if (!keep.has(child)) child.remove();
    }
  }

  function renderMobileStrip() {
    const strip = $('#mobile-strip');
    if (!strip) return;
    if (!S.windowOrder.length) {
      strip.hidden = true;
      strip.textContent = '';
      stripEls.clear();
      return;
    }
    strip.hidden = false;
    const wanted = new Set(S.windowOrder);
    for (const [caseId, btn] of Array.from(stripEls.entries())) {
      if (!wanted.has(caseId)) {
        btn.remove();
        stripEls.delete(caseId);
      }
    }
    const keepStrip = new Set();
    let stripRef = strip.firstElementChild;
    for (const caseId of S.windowOrder) {
      const c = S.cases.get(caseId);
      const user = identityForCase(c);
      if (!c || !user) continue;
      let btn = stripEls.get(caseId);
      if (!btn) {
        btn = document.createElement('button');
        btn.type = 'button';
        const top = el('span', 'thumb-top');
        const dot = el('span', 'thumb-dot');
        dot.setAttribute('aria-hidden', 'true');
        top.appendChild(dot);
        top.appendChild(el('span', 'thumb-label'));
        const shot = el('span', 'thumb-shot');
        shot.dataset.src = '';
        const state = el('span', 'thumb-state');
        btn.appendChild(top);
        btn.appendChild(shot);
        btn.appendChild(state);
        btn.addEventListener('click', () => {
          if (!S.windowOrder.includes(caseId)) return;
          S.selectedCaseId = caseId;
          if (S.focusedCaseId) S.focusedCaseId = caseId;
          S.zoomedCaseId = null;
          renderAll();
        });
        stripEls.set(caseId, btn);
      }
      btn.className = `thumb u-c${user.colorIndex + 1}`;
      btn.dataset.thumbCase = caseId;
      btn.dataset.thumbUser = user.userId;
      const parts = userParts(user);
      const multi = mustCountForUser(user.userId) > 1;
      const selected = S.selectedCaseId === caseId;
      btn.querySelector('.thumb-label').textContent = `${pad2(user.order + 1)} ${parts.short}${multi ? ` · ${caseId}` : ''}${selected ? ' · 已选' : ''}`;
      const view = c.view || null;
      const src = view ? view.src : '';
      const failed = !!(c.imgState && c.imgState.src === src && c.imgState.status === 'error');
      const wantImg = !!(view && view.app_state === 'open' && view.src && !failed);
      const shot = btn.querySelector('.thumb-shot');
      if (wantImg) {
        if (shot.dataset.src !== src || !shot.querySelector('img')) {
          shot.textContent = '';
          const img = document.createElement('img');
          img.alt = '';
          img.src = src;
          shot.appendChild(img);
          shot.dataset.src = src;
        }
      } else {
        const emptyText = c.started ? '等待画面' : (S.runFinished ? '未运行' : '等待');
        let span = shot.querySelector('.thumb-shot-empty');
        if (shot.dataset.src !== '' || !span) {
          shot.textContent = '';
          span = el('span', 'thumb-shot-empty');
          shot.appendChild(span);
          shot.dataset.src = '';
        }
        span.textContent = emptyText;
      }
      const info = windowStateInfo(c);
      btn.querySelector('.thumb-state').textContent = info.stateText;
      btn.setAttribute('aria-pressed', String(selected));
      keepStrip.add(btn);
      if (stripRef === btn) {
        stripRef = stripRef.nextElementSibling;
      } else {
        strip.insertBefore(btn, stripRef);
      }
    }
    for (const child of Array.from(strip.children)) {
      if (!keepStrip.has(child)) child.remove();
    }
  }

  function renderReplayControls() {
    const slider = $('#replay-slider');
    if (!slider) return;
    const total = S.replayEvents.length;
    slider.min = '0';
    slider.max = String(Math.max(0, total - 1));
    slider.value = String(Math.max(0, S.replayIndex));
    slider.disabled = total === 0;
    $('#replay-progress').textContent = `${total ? Math.max(0, S.replayIndex + 1) : 0} / ${total}`;
    const toggle = $('#btn-replay-toggle');
    toggle.textContent = S.replayPlaying ? '暂停' : (total > 0 && S.replayIndex >= total - 1 ? '重播' : '播放');
    $('#replay-speed').value = String(S.replaySpeed);
  }

  function renderPlanDialog() {
    const body = $('#plan-body');
    if (!body) return;
    body.textContent = '';
    if (!S.runStartedTs && !S.users.size) {
      body.appendChild(el('p', 'plan-meta', '计划尚未生成，正在分析产品界面。'));
      return;
    }
    const product = S.product || {};
    const targetSec = el('section', 'plan-section');
    targetSec.appendChild(el('h3', 'plan-h3', '目标产品'));
    const meta = el('p', 'plan-meta');
    meta.textContent = `${product.name || '未命名产品'} · ${PLATFORM_TEXT[product.platform] || product.platform || 'Web'}${product.version ? ` · 版本 ${product.version}` : ''}`;
    targetSec.appendChild(meta);
    if (product.entry) targetSec.appendChild(el('p', 'plan-entry mono', String(product.entry)));
    targetSec.appendChild(el('p', 'plan-meta', `必测 ${S.mustTotal === null ? '—' : S.mustTotal} 项 · 探索 ${S.exploreTotal} 项`));
    body.appendChild(targetSec);

    const usersSec = el('section', 'plan-section');
    usersSec.appendChild(el('h3', 'plan-h3', `AI 用户（${S.userOrder.length}）`));
    const ul = el('ul', 'plan-list');
    for (const uid of S.userOrder) {
      const u = S.users.get(uid);
      if (!u) continue;
      const li = el('li');
      const head = el('div', 'plan-item-head');
      const dot = el('span', `plan-user-dot u-dot-c${u.colorIndex + 1}`);
      dot.setAttribute('aria-hidden', 'true');
      head.appendChild(dot);
      head.appendChild(el('span', '', `${pad2(u.order + 1)} ${u.name}`));
      head.appendChild(el('span', 'plan-pill', u.userId));
      li.appendChild(head);
      const mine = [...S.cases.values()].filter((c) => c.userId === uid);
      const goals = mine.map((c) => `${c.caseId}${c.scope === 'explore' ? '（探索）' : ''}：${c.goal || c.title || ''}`).join('；');
      li.appendChild(el('div', 'plan-item-goal', goals || '等待分配任务'));
      ul.appendChild(li);
    }
    usersSec.appendChild(ul);
    body.appendChild(usersSec);

    const casesSec = el('section', 'plan-section');
    casesSec.appendChild(el('h3', 'plan-h3', `测试案例（必测 ${S.mustTotal === null ? '—' : S.mustTotal} · 探索 ${S.exploreTotal}）`));
    const cul = el('ul', 'plan-list');
    for (const c of S.cases.values()) {
      const li = el('li');
      const head = el('div', 'plan-item-head');
      head.appendChild(el('span', 'plan-pill', c.priority || '—'));
      head.appendChild(el('span', '', `${c.caseId} · ${c.title || '未命名案例'}`));
      head.appendChild(el('span', 'plan-pill', c.scope === 'explore' ? '探索' : '必测'));
      if (c.userName) head.appendChild(el('span', 'plan-meta', c.userName));
      li.appendChild(head);
      if (c.goal) li.appendChild(el('div', 'plan-item-goal', c.goal));
      cul.appendChild(li);
    }
    casesSec.appendChild(cul);
    body.appendChild(casesSec);
  }

  function traceKindLabel(type) {
    const map = {
      run_started: '运行开始',
      case_started: '开始任务',
      status: '状态',
      observation: '观察',
      action: '动作',
      frame: '活动帧',
      verdict: '判定',
      run_finished: '结束',
    };
    return map[type] || String(type || '事件');
  }

  function traceEventText(ev, d) {
    switch (ev.type) {
      case 'case_started':
        return `开始任务：${d.title || d.case_id || ''}`;
      case 'status':
        return `状态：${d.label || DEFAULT_LABELS[d.state] || d.state || ''}`;
      case 'action': {
        const actionDesc = d.type === 'done' ? '操作结束' : (d.type === 'blocked' ? '操作已停' : (d.description || describeAction(d)));
        const base = `第 ${d.step ?? ''} 步 ${actionDesc}`;
        if (d.ok === false) return `${base} · 未成功：${d.error || ''}`;
        if (Array.isArray(d.blocked_requests) && d.blocked_requests.length) {
          return `${base} · 已拦截越界请求：${d.blocked_requests[0]}`;
        }
        return base;
      }
      case 'observation':
        return d.app_state === 'closed'
          ? `第 ${d.step ?? ''} 步 应用已关闭`
          : `第 ${d.step ?? ''} 步 真实画面${d.title ? ` · ${d.title}` : ''}`;
      case 'frame': {
        return '活动帧';
      }
      case 'verdict':
        return d.reason || '';
      case 'run_finished':
        return `运行结束：${d.status || ''}`;
      default:
        return '';
    }
  }

  function renderTraceDrawer() {
    if (!S.traceOpen) return;
    const caseId = S.traceCaseId;
    const c = caseId ? S.cases.get(caseId) : null;
    const user = c ? identityForCase(c) : null;
    const parts = user ? userParts(user) : { short: '' };
    const multi = user ? mustCountForUser(user.userId) > 1 : false;
    $('#trace-title').textContent = (c && user)
      ? `${pad2(user.order + 1)} ${parts.short}${multi ? ` · ${caseId}` : ''} 的操作轨迹`
      : '操作轨迹';
    $('#btn-trace-close').textContent = S.replayMode ? '关闭' : '返回实时';
    const body = $('#trace-body');
    body.textContent = '';
    if (!c || !user) {
      body.appendChild(el('p', 'trace-empty', '暂无操作记录'));
      return;
    }
    const events = S.events.filter((ev) => ev && ev.case_id === caseId);
    if (!events.length) {
      body.appendChild(el('p', 'trace-empty', '暂无操作记录'));
      return;
    }
    const runStartMs = parseTs(S.runStartedTs);
    let frameIndex = 0;
    let prevCapturedMs = null;
    for (const ev of events) {
      const d = ev.data && typeof ev.data === 'object' ? ev.data : {};
      const item = el('div', 'trace-item');
      const head = el('div', 'trace-head');
      head.appendChild(el('span', 'trace-time', clock(ev.ts)));
      head.appendChild(el('span', 'trace-kind', traceKindLabel(ev.type)));
      if (d.step !== undefined && d.step !== null) head.appendChild(el('span', 'mono', `第 ${d.step} 步`));
      if (ev.type === 'verdict') {
        const res = String(d.result || '');
        head.appendChild(el('span', `trace-result result-${res}`, `${RESULT_SYMBOL[res] || ''} ${RESULT_TEXT[res] || res}`.trim()));
      }
      item.appendChild(head);
      let text = traceEventText(ev, d);
      if (ev.type === 'frame') {
        let capturedMs = Number(d.ts_ms);
        if (!Number.isFinite(capturedMs)) capturedMs = parseTs(ev.ts);
        frameIndex += 1;
        const offsetS = Number.isFinite(runStartMs) && Number.isFinite(capturedMs)
          ? Math.max(0, (capturedMs - runStartMs) / 1000)
          : 0;
        const intervalMs = Number.isFinite(prevCapturedMs) && Number.isFinite(capturedMs)
          ? Math.max(0, Math.round(capturedMs - prevCapturedMs))
          : 0;
        if (Number.isFinite(capturedMs)) prevCapturedMs = capturedMs;
        text = `活动帧 #${frameIndex} · 采集 +${offsetS.toFixed(2)}s · 间隔 ${intervalMs}ms`;
      }
      const textEl = el('div', `trace-text${ev.type === 'action' && d.ok === false ? ' is-error' : ''}`, text);
      item.appendChild(textEl);
      if (ev.type === 'observation' && d.screenshot) {
        const link = el('a', 'trace-link', '打开真实快照');
        const rel = String(d.screenshot).split('/').map(encodeURIComponent).join('/');
        link.href = `/runs/${encodeURIComponent(S.runId)}/${rel}`;
        link.target = '_blank';
        link.rel = 'noopener';
        item.appendChild(link);
      }
      if (ev.type === 'frame' && activityFrameLoc(d)) {
        const link = el('a', 'trace-link', '打开活动画面');
        link.href = activityFrameLoc(d).src;
        link.target = '_blank';
        link.rel = 'noopener';
        item.appendChild(link);
      }
      body.appendChild(item);
    }
  }

  function openPlanDialog() {
    S.planTrigger = document.activeElement;
    renderPlanDialog();
    const dlg = $('#plan-dialog');
    if (!dlg) return;
    if (typeof dlg.showModal === 'function') {
      if (!dlg.open) dlg.showModal();
    } else {
      dlg.setAttribute('open', '');
    }
  }

  function openTrace(caseId) {
    if (!caseId || !S.cases.has(caseId) || !S.windowOrder.includes(caseId)) return;
    S.traceOpen = true;
    S.traceCaseId = caseId;
    S.traceTrigger = document.activeElement;
    $('#trace-drawer').hidden = false;
    $('#trace-scrim').hidden = false;
    renderTraceDrawer();
    const closeBtn = $('#btn-trace-close');
    if (closeBtn) closeBtn.focus();
  }

  function closeTrace() {
    if (!S.traceOpen) return;
    S.traceOpen = false;
    $('#trace-drawer').hidden = true;
    $('#trace-scrim').hidden = true;
    const target = S.traceTrigger && document.contains(S.traceTrigger) ? S.traceTrigger : windowEl(S.selectedCaseId);
    if (target && typeof target.focus === 'function') target.focus();
    S.traceTrigger = null;
  }

  function selectCase(caseId) {
    if (!S.windowOrder.includes(caseId)) return;
    S.selectedCaseId = caseId;
    if (S.focusedCaseId) S.focusedCaseId = caseId;
    S.zoomedCaseId = null;
    renderAll();
  }

  function focusCase(caseId) {
    if (!S.windowOrder.includes(caseId)) return;
    S.selectedCaseId = caseId;
    S.focusedCaseId = caseId;
    S.zoomedCaseId = null;
    renderAll();
  }

  function clearFocus() {
    if (!S.focusedCaseId) return;
    S.focusedCaseId = null;
    S.zoomedCaseId = null;
    renderAll();
    const win = windowEl(S.selectedCaseId);
    if (win && typeof win.focus === 'function') win.focus({ preventScroll: true });
  }

  function toggleZoom(caseId) {
    if (S.focusedCaseId !== caseId) return;
    S.zoomedCaseId = S.zoomedCaseId === caseId ? null : caseId;
    renderAll();
  }

  function renderAll() {
    ensureWindows();
    renderTop();
    renderStatePanel();
    renderControls();
    renderWindows();
    renderUserSwitch();
    renderMobileStrip();
    renderReplayControls();
    const dlg = $('#plan-dialog');
    if (dlg && dlg.open) renderPlanDialog();
    if (S.traceOpen) renderTraceDrawer();
    layoutAllFrames();
    renderElapsed();
  }

  /* --------------------------------------------------------------- notices */

  function showNotice(text, kind) {
    const elNotice = $('#notice');
    if (!elNotice) return;
    elNotice.textContent = text;
    elNotice.className = `notice${kind === 'error' ? ' notice-error' : ''}`;
    elNotice.hidden = false;
    if (S.noticeTimer) clearTimeout(S.noticeTimer);
    S.noticeTimer = setTimeout(() => {
      elNotice.hidden = true;
      S.noticeTimer = null;
    }, kind === 'error' ? 8000 : 4500);
  }

  async function requestStop(caseId) {
    const id = caseId || null;
    let name = '';
    if (id) {
      const c = S.cases.get(id);
      const u = c ? S.users.get(c.userId) : null;
      name = u ? userParts(u).short : id;
    }
    try {
      const res = await fetch(`/api/runs/${encodeURIComponent(S.runId)}/stop`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ case_id: id }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      if (id) S.stopRequested.add(id);
      else S.stopRequestedAll = true;
      showNotice(id ? `已请求停止 ${name}` : '已请求停止全部', 'ok');
      renderControls();
    } catch (err) {
      showNotice(`停止请求未送达，请重试（${err && err.message ? err.message : '网络错误'}）`, 'error');
    }
  }

  /* ------------------------------------------------------------ live stream */

  let liveEs = null;
  let liveReconnectTimer = null;
  let liveRetryDelay = 1000;

  function closeLiveEs() {
    if (liveEs) {
      const old = liveEs;
      liveEs = null;
      try { old.close(); } catch (_) {}
    }
    if (liveReconnectTimer) {
      clearTimeout(liveReconnectTimer);
      liveReconnectTimer = null;
    }
  }

  function scheduleLiveReconnect() {
    if (liveReconnectTimer) return;
    const delay = liveRetryDelay;
    liveRetryDelay = Math.min(liveRetryDelay * 2, 5000);
    liveReconnectTimer = setTimeout(() => {
      liveReconnectTimer = null;
      connectLive();
    }, delay);
  }

  function connectLive() {
    if (S.replayMode || S.stream === 'unavailable' || S.stream === 'error') return;
    closeLiveEs();
    const url = `/api/runs/${encodeURIComponent(S.runId)}/events?since=${S.lastSeq}`;
    let source;
    try {
      source = new EventSource(url);
    } catch (_) {
      S.stream = 'retry';
      renderStreamChip();
      scheduleLiveReconnect();
      return;
    }
    liveEs = source;
    source.addEventListener('open', () => {
      if (liveEs !== source) return;
      liveRetryDelay = 1000;
      if (S.stream !== 'closed' && S.stream !== 'unavailable' && S.stream !== 'error') {
        S.stream = 'live';
        renderAll();
      }
    });
    source.addEventListener('live', (event) => {
      if (liveEs !== source) return;
      let ev;
      try { ev = JSON.parse(event.data); } catch (_) { return; }
      handleLiveEvent(ev);
    });
    source.addEventListener('closed', (event) => {
      if (liveEs !== source) return;
      let data = {};
      try { data = JSON.parse(event.data || '{}'); } catch (_) {}
      handleLiveClosed(data);
    });
    source.addEventListener('unavailable', (event) => {
      if (liveEs !== source) return;
      let data = {};
      try { data = JSON.parse(event.data || '{}'); } catch (_) {}
      S.stream = 'unavailable';
      S.unavailableReason = String(data.reason || '该运行没有实时事件记录（步骤快照）');
      closeLiveEs();
      renderAll();
    });
    source.onerror = () => {
      if (liveEs !== source) return;
      try { source.close(); } catch (_) {}
      liveEs = null;
      if (S.stream === 'closed' || S.stream === 'unavailable' || S.stream === 'error') return;
      S.stream = 'retry';
      renderStreamChip();
      scheduleLiveReconnect();
    };
  }

  function handleLiveEvent(ev) {
    if (!ev || !ev.type) return;
    const seq = ev.seq;
    if (typeof seq === 'number') {
      if (seq <= S.lastSeq || S.seenSeqs.has(seq)) return;
      S.seenSeqs.add(seq);
      S.lastSeq = seq;
    }
    applyEvent(ev, { animate: true });
    if (ev.type === 'run_finished') {
      S.reportAvailable = true;
      refreshMetaSoft();
    }
    renderAll();
  }

  function handleLiveClosed(data) {
    const last = typeof data.last_seq === 'number' ? data.last_seq : S.lastSeq;
    closeLiveEs();
    if (last > S.lastSeq && S.stream !== 'unavailable') {
      S.stream = 'retry';
      renderStreamChip();
      liveReconnectTimer = setTimeout(() => {
        liveReconnectTimer = null;
        connectLive();
      }, 30);
      return;
    }
    S.stream = 'closed';
    S.reportAvailable = true;
    refreshMetaSoft();
    renderAll();
  }

  async function refreshMetaSoft() {
    try {
      const res = await fetch(`/api/runs/${encodeURIComponent(S.runId)}`, {
        headers: { Accept: 'application/json' },
        cache: 'no-store',
      });
      if (!res.ok) return;
      const meta = await res.json();
      S.meta = meta;
      if (meta.report_available) S.reportAvailable = true;
      if (meta.product && !S.product) S.product = meta.product;
      renderTop();
    } catch (_) {}
  }

  /* ----------------------------------------------------------- replay stream */

  let replayEs = null;
  let replayReconnectTimer = null;
  let replayRetryDelay = 1000;
  let replayCollectedSeq = 0;
  const replaySeen = new Set();
  const replayMap = new Map();

  function closeReplayEs() {
    if (replayEs) {
      const old = replayEs;
      replayEs = null;
      try { old.close(); } catch (_) {}
    }
    if (replayReconnectTimer) {
      clearTimeout(replayReconnectTimer);
      replayReconnectTimer = null;
    }
  }

  function scheduleReplayReconnect() {
    if (replayReconnectTimer) return;
    const delay = replayRetryDelay;
    replayRetryDelay = Math.min(replayRetryDelay * 2, 5000);
    replayReconnectTimer = setTimeout(() => {
      replayReconnectTimer = null;
      connectReplay();
    }, delay);
  }

  function startReplayCollection() {
    S.stream = 'replay-loading';
    replayCollectedSeq = 0;
    replaySeen.clear();
    replayMap.clear();
    S.replayEvents = [];
    S.replayHasFrames = false;
    renderAll();
    connectReplay();
  }

  function connectReplay() {
    if (S.stream === 'unavailable' || S.stream === 'error' || S.stream === 'replay-ready') return;
    closeReplayEs();
    const url = `/api/runs/${encodeURIComponent(S.runId)}/events?since=${replayCollectedSeq}`;
    let source;
    try {
      source = new EventSource(url);
    } catch (_) {
      S.stream = 'replay-loading-retry';
      renderStreamChip();
      scheduleReplayReconnect();
      return;
    }
    replayEs = source;
    source.addEventListener('open', () => {
      if (replayEs !== source) return;
      replayRetryDelay = 1000;
    });
    source.addEventListener('live', (event) => {
      if (replayEs !== source) return;
      let ev;
      try { ev = JSON.parse(event.data); } catch (_) { return; }
      if (!ev || typeof ev.seq !== 'number' || replaySeen.has(ev.seq)) return;
      replaySeen.add(ev.seq);
      replayMap.set(ev.seq, ev);
      if (ev.seq > replayCollectedSeq) replayCollectedSeq = ev.seq;
    });
    source.addEventListener('closed', (event) => {
      if (replayEs !== source) return;
      let data = {};
      try { data = JSON.parse(event.data || '{}'); } catch (_) {}
      const last = typeof data.last_seq === 'number' ? data.last_seq : replayCollectedSeq;
      closeReplayEs();
      if (last > replayCollectedSeq) {
        replayReconnectTimer = setTimeout(() => {
          replayReconnectTimer = null;
          connectReplay();
        }, 30);
        return;
      }
      S.replayEvents = Array.from(replayMap.values()).sort((a, b) => a.seq - b.seq);
      S.replayHasFrames = S.replayEvents.some((ev) => ev && ev.type === 'frame' && activityFrameLoc(ev.data || {}));
      if (!S.replayEvents.length) {
        S.stream = 'unavailable';
        S.unavailableReason = '这次回放没有可用事件（步骤快照）';
        renderAll();
        return;
      }
      startReplayPlayback();
    });
    source.addEventListener('unavailable', (event) => {
      if (replayEs !== source) return;
      let data = {};
      try { data = JSON.parse(event.data || '{}'); } catch (_) {}
      S.stream = 'unavailable';
      S.unavailableReason = String(data.reason || '该运行没有实时事件记录（步骤快照）');
      closeReplayEs();
      renderAll();
    });
    source.onerror = () => {
      if (replayEs !== source) return;
      try { source.close(); } catch (_) {}
      replayEs = null;
      if (S.stream === 'unavailable' || S.stream === 'replay-ready' || S.stream === 'error') return;
      S.stream = 'replay-loading-retry';
      renderStreamChip();
      scheduleReplayReconnect();
    };
  }

  function startReplayPlayback() {
    S.stream = 'replay-ready';
    resetDerived();
    S.hasFrames = !!S.replayHasFrames;
    S.replayIndex = -1;
    S.replayPlaying = true;
    stepReplayTo(0);
    scheduleReplayNext();
  }

  function pauseReplay() {
    S.replayPlaying = false;
    if (S.replayTimer) {
      clearTimeout(S.replayTimer);
      S.replayTimer = null;
    }
    renderReplayControls();
  }

  function toggleReplayPlayback() {
    if (!S.replayEvents.length) return;
    if (S.replayPlaying) {
      pauseReplay();
      return;
    }
    if (S.replayIndex >= S.replayEvents.length - 1) seekReplay(0);
    S.replayPlaying = true;
    renderReplayControls();
    scheduleReplayNext();
  }

  function scheduleReplayNext() {
    if (S.replayTimer) {
      clearTimeout(S.replayTimer);
      S.replayTimer = null;
    }
    if (!S.replayPlaying) return;
    const nextIndex = S.replayIndex + 1;
    if (nextIndex >= S.replayEvents.length) {
      S.replayPlaying = false;
      renderReplayControls();
      return;
    }
    const cur = S.replayEvents[S.replayIndex];
    const nxt = S.replayEvents[nextIndex];
    let delay = 350;
    if (cur && nxt) {
      const a = parseTs(cur.ts);
      const b = parseTs(nxt.ts);
      if (Number.isFinite(a) && Number.isFinite(b)) delay = Math.min(Math.max(b - a, 120), 1200);
    }
    delay = Math.max(60, delay / (S.replaySpeed || 1));
    S.replayTimer = setTimeout(() => {
      S.replayTimer = null;
      if (!S.replayPlaying) return;
      stepReplayTo(nextIndex);
      scheduleReplayNext();
    }, delay);
  }

  function stepReplayTo(index) {
    if (!S.replayEvents.length) return;
    const target = Math.max(0, Math.min(index, S.replayEvents.length - 1));
    while (S.replayIndex < target) {
      S.replayIndex += 1;
      const ev = S.replayEvents[S.replayIndex];
      if (applyEvent(ev, { animate: true, fold: true }) !== false) S.events.push(ev);
    }
    renderAll();
    renderReplayControls();
  }

  function seekReplay(index) {
    if (S.replayTimer) {
      clearTimeout(S.replayTimer);
      S.replayTimer = null;
    }
    resetDerived();
    S.hasFrames = !!S.replayHasFrames;
    S.replayIndex = -1;
    const target = Math.max(-1, Math.min(index, S.replayEvents.length - 1));
    for (let i = 0; i <= target; i += 1) {
      const ev = S.replayEvents[i];
      if (applyEvent(ev, { animate: false, fold: true }) !== false) S.events.push(ev);
    }
    S.replayIndex = target;
    renderAll();
    renderReplayControls();
  }

  /* --------------------------------------------------------------- bootstrap */

  async function loadMeta() {
    try {
      const res = await fetch(`/api/runs/${encodeURIComponent(S.runId)}`, {
        headers: { Accept: 'application/json' },
        cache: 'no-store',
      });
      if (res.status === 404) {
        S.error = 'not-found';
        S.stream = 'error';
        renderAll();
        return false;
      }
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const meta = await res.json();
      S.meta = meta;
      if (meta && meta.source === 'replay') S.replayMode = true;
      S.source = meta && meta.source === 'replay' ? 'replay' : 'run';
      if (meta && meta.product) S.product = meta.product;
      S.reportAvailable = !!(meta && meta.report_available);
      S.pendingRun = !!(meta && (meta.pending || meta.status === 'queued'));
      S.error = null;
      if (!S.replayMode && meta && meta.live && meta.live.available === false && !S.pendingRun) {
        S.stream = 'unavailable';
        S.unavailableReason = '该运行没有实时事件记录（步骤快照）';
        renderAll();
        return false;
      }
      if (S.replayMode) {
        renderAll();
        return true;
      }
      S.stream = 'connecting';
      renderAll();
      return true;
    } catch (_) {
      S.error = 'meta-failed';
      S.stream = 'error';
      renderAll();
      return false;
    }
  }

  async function bootstrap() {
    if (!S.runId) {
      S.error = 'no-run';
      S.stream = 'error';
      renderAll();
      return;
    }
    S.error = null;
    S.stream = S.replayMode ? 'replay-loading' : 'connecting';
    renderAll();
    const ok = await loadMeta();
    if (!ok) return;
    if (S.replayMode) {
      startReplayCollection();
      return;
    }
    connectLive();
  }

  function retryAll() {
    closeLiveEs();
    closeReplayEs();
    liveRetryDelay = 1000;
    replayRetryDelay = 1000;
    bootstrap();
  }

  function bind() {
    $('#btn-plan').addEventListener('click', openPlanDialog);
    const closeDlgBtn = $('[data-close-dialog]');
    if (closeDlgBtn) {
      closeDlgBtn.addEventListener('click', () => {
        const dlg = $('#plan-dialog');
        if (dlg.open) dlg.close();
        else dlg.removeAttribute('open');
      });
    }
    const dlg = $('#plan-dialog');
    if (dlg) {
      dlg.addEventListener('close', () => {
        const trigger = S.planTrigger;
        S.planTrigger = null;
        if (trigger && document.contains(trigger) && typeof trigger.focus === 'function') trigger.focus();
      });
    }
    $('#btn-overview').addEventListener('click', clearFocus);
    $('#btn-focus').addEventListener('click', () => {
      if (S.selectedCaseId) focusCase(S.selectedCaseId);
    });
    $('#btn-trace').addEventListener('click', () => {
      if (S.selectedCaseId) openTrace(S.selectedCaseId);
    });
    $('#btn-stop-user').addEventListener('click', () => {
      if (S.selectedCaseId && S.cases.has(S.selectedCaseId)) requestStop(S.selectedCaseId);
    });
    $('#btn-stop-all').addEventListener('click', () => requestStop(null));
    $('#btn-motion').addEventListener('click', () => {
      const next = !isReducedMotion();
      document.documentElement.dataset.reducedMotion = next ? 'true' : 'false';
      renderAll();
    });
    $('#btn-trace-close').addEventListener('click', closeTrace);
    $('#trace-scrim').addEventListener('click', closeTrace);
    $('#btn-replay-toggle').addEventListener('click', toggleReplayPlayback);
    $('#replay-slider').addEventListener('input', (event) => {
      const value = Number(event.target.value);
      pauseReplay();
      seekReplay(value);
    });
    $('#replay-speed').addEventListener('change', (event) => {
      const v = Number(event.target.value);
      S.replaySpeed = Number.isFinite(v) && v > 0 ? v : 1;
      if (S.replayPlaying) scheduleReplayNext();
    });
    document.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape') return;
      if (S.traceOpen) {
        event.preventDefault();
        closeTrace();
        return;
      }
      const planDlg = $('#plan-dialog');
      if (planDlg && planDlg.open) return;
      if (S.focusedCaseId) {
        event.preventDefault();
        clearFocus();
      }
    });
    window.addEventListener('resize', layoutAllFrames);
    if (window.matchMedia) {
      const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
      const onChange = () => renderAll();
      if (typeof mq.addEventListener === 'function') mq.addEventListener('change', onChange);
      else if (typeof mq.addListener === 'function') mq.addListener(onChange);
    }
  }

  bind();
  setInterval(renderElapsed, 500);
  bootstrap();
})();
