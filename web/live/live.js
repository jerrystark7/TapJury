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
  // T-083 (T-080 v3) visual timings — exposed for real-Chrome checks.
  const TRAIL_WINDOW_MS = 160;
  const TRAIL_MAX_PX = Object.freeze({ big: 80, small: 52, mini: 28 });
  const TAG_IDLE_MS = 700;
  const RIPPLE_MS = 320;
  const FOCUS_ENTER_MS = 100;
  const FOCUS_HOLD_MS = 420;
  const FOCUS_DIM = 0.45;
  const PRESS_DOWN_MS = 70;
  const PRESS_RETURN_MS = 110;
  const TIMELINE_WINDOW_MS = 6000;
  let preloadSeq = 0;
  let trailGradSeq = 0;
  if (typeof window !== 'undefined') {
    window.__tjLiveTiming = Object.freeze({
      MIN_ACTIVITY_DWELL_MS,
      TRAIL_WINDOW_MS,
      TRAIL_MAX_PX,
      TAG_IDLE_MS,
      RIPPLE_MS,
      FOCUS_ENTER_MS,
      FOCUS_HOLD_MS,
      FOCUS_DIM,
      PRESS_DOWN_MS,
      PRESS_RETURN_MS,
      TIMELINE_WINDOW_MS,
    });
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
    const box = { x, y, width: w, height: h };
    const radius = Number(b.radius);
    if (Number.isFinite(radius) && radius >= 0) box.radius = radius;
    return box;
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

  // T-080 §4.2: one geometry for the picture and every overlay (arrows, focus
  // box, trails, hit rings). Full frame uses the viewport; a crop subtracts its
  // origin before mapping by its own size.
  function viewGeometry(c) {
    const view = c ? c.view : null;
    const vp = (view && view.viewport) || viewViewport(c) || null;
    let w = vp ? vp.width : 0;
    let h = vp ? vp.height : 0;
    let ox = 0;
    let oy = 0;
    const crop = view && view.crop && typeof view.crop === 'object' ? view.crop : null;
    if (crop) {
      const cx = Number(crop.x);
      const cy = Number(crop.y);
      const cw = Number(crop.width);
      const ch = Number(crop.height);
      if ([cx, cy, cw, ch].every(Number.isFinite) && cw > 0 && ch > 0) {
        ox = cx;
        oy = cy;
        w = cw;
        h = ch;
      }
    }
    if (!(w > 0 && h > 0)) return null;
    return { w, h, ox, oy };
  }

  function pctInView(c, point) {
    const g = viewGeometry(c);
    if (!g || !point) return { left: '0%', top: '0%' };
    return {
      left: `${((point.x - g.ox) / g.w) * 100}%`,
      top: `${((point.y - g.oy) / g.h) * 100}%`,
    };
  }

  function isReducedMotion() {
    if (document.documentElement.dataset.reducedMotion === 'true') return true;
    return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  function isMobileLayout() {
    return !!(window.matchMedia && window.matchMedia('(max-width: 820px)').matches);
  }

  // T-086 (T-085 B-01): real live/replay events carry whole-second `ts`
  // (utc_now()) plus millisecond `ts_ms`. Prefer ts_ms → data.ts_ms → ts,
  // matching site.js eventTimeRaw so the 6s timeline and trace offsets keep
  // real millisecond timing.
  function eventTimeMs(ev, d) {
    if (ev && ev.ts_ms !== undefined && ev.ts_ms !== null) {
      const ms = Number(ev.ts_ms);
      if (Number.isFinite(ms)) return ms;
    }
    if (d && d.ts_ms !== undefined && d.ts_ms !== null) {
      const ms = Number(d.ts_ms);
      if (Number.isFinite(ms)) return ms;
    }
    return parseTs(ev && ev.ts);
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
    runStartedMs: null,
    runFinished: null,
    runFinishedTs: null,
    runFinishedMs: null,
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
    eventsRev: 0,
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
    lastDisplayedMs: null,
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
      eventsRev: 0,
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
      feed: [],
      trustedView: null,
      mismatchSrc: null,
      visual: {
        cursor: null,
        focus: null,
        scroll: null,
        pageKey: null,
        moveToken: 0,
        trail: null,
        trailToken: 0,
        idleTimer: null,
        pressTimer: null,
        focusTimer: null,
      },
    };
  }

  function clearCaseTimers(c) {
    if (!c) return;
    if (c.activityDwellTimer) {
      clearTimeout(c.activityDwellTimer);
      c.activityDwellTimer = null;
    }
    const v = c.visual;
    if (!v) return;
    if (v.idleTimer) { clearTimeout(v.idleTimer); v.idleTimer = null; }
    if (v.pressTimer) { clearTimeout(v.pressTimer); v.pressTimer = null; }
    if (v.focusTimer) { clearTimeout(v.focusTimer); v.focusTimer = null; }
    v.trailToken = (v.trailToken || 0) + 1;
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
      if (!c) continue;
      clearCaseTimers(c);
      if (c.visual) c.visual.moveToken = (c.visual.moveToken || 0) + 1;
    }
    S.users = new Map();
    S.userOrder = [];
    S.windowOrder = [];
    S.cases = new Map();
    S.mustTotal = null;
    S.exploreTotal = 0;
    S.runStartedTs = null;
    S.runStartedMs = null;
    S.runFinished = null;
    S.runFinishedTs = null;
    S.runFinishedMs = null;
    S.selectedCaseId = null;
    S.focusedCaseId = null;
    S.zoomedCaseId = null;
    S.events = [];
    S.eventsRev = 0;
    S.lastEventTs = null;
    S.lastDisplayedMs = null;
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
    const startedMs = eventTimeMs(ev, d);
    if (Number.isFinite(startedMs)) S.runStartedMs = startedMs;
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
    if (!caseId) return false;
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
    return true;
  }

  function applyStatus(ev, d, caseId) {
    if (!caseId) return false;
    const c = S.cases.get(caseId);
    if (!c) return false;
    const state = String(d.state || '');
    if (state) c.state = state;
    c.label = String(d.label || DEFAULT_LABELS[state] || state || c.label);
    c.lastStatusSeq = Number.isFinite(Number(ev.seq)) ? Number(ev.seq) : c.lastStatusSeq + 1;
    c.lastUpdateTs = ev.ts || c.lastUpdateTs;
    return true;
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
    if (c.visual) {
      c.visual.trail = null;
      c.visual.trailToken = (c.visual.trailToken || 0) + 1;
    }
    const win = windowEl(caseId);
    if (!win) return;
    const ripples = win.querySelector('.ripples');
    if (ripples) ripples.textContent = '';
    const trailPath = win.querySelector('.trail-path');
    if (trailPath) {
      trailPath.setAttribute('d', '');
      trailPath.dataset.lenPx = '0';
      trailPath.dataset.points = '0';
    }
    const trailSvg = win.querySelector('.trail-svg');
    if (trailSvg) setSvgHidden(trailSvg, true);
    const past = win.querySelector('.past-trails');
    if (past) {
      setSvgHidden(past, true);
      past.textContent = '';
      past.dataset.count = '0';
    }
    win._pastSig = null;
  }

  // T-083: an image whose intrinsic size disagrees with its declared viewport
  // must not be stretched to fake a full frame; keep the last trusted picture
  // and hide pointers until a valid image arrives (R11 defence).
  function frameMatchesView(img, view) {
    const w = Number(img && img.naturalWidth) || 0;
    const h = Number(img && img.naturalHeight) || 0;
    if (!(w > 0 && h > 0)) return false;
    const vp = view && view.viewport ? view.viewport : null;
    if (!vp || !(vp.width > 0) || !(vp.height > 0)) return true;
    const tolW = Math.max(1, vp.width * 0.02);
    const tolH = Math.max(1, vp.height * 0.02);
    return Math.abs(w - vp.width) <= tolW && Math.abs(h - vp.height) <= tolH;
  }

  function hideUnmatchedPointer(c) {
    if (!c || !c.visual) return;
    const v = c.visual;
    if (v.idleTimer) { clearTimeout(v.idleTimer); v.idleTimer = null; }
    if (v.pressTimer) { clearTimeout(v.pressTimer); v.pressTimer = null; }
    if (v.focusTimer) { clearTimeout(v.focusTimer); v.focusTimer = null; }
    v.trailToken = (v.trailToken || 0) + 1;
    v.cursor = null;
    v.focus = null;
    v.scroll = null;
    v.trail = null;
  }

  function handleImageMismatch(caseId, src) {
    const c = S.cases.get(caseId);
    if (!c) return;
    const win = windowEl(caseId);
    hideUnmatchedPointer(c);
    c.mismatchSrc = src;
    c.imgState = { src, status: 'mismatch' };
    const trusted = c.trustedView;
    if (trusted && trusted.src && trusted.src !== src) {
      c.view = { ...trusted };
      if (win) {
        const img = win.querySelector('.frame-img');
        if (img) img.setAttribute('src', trusted.src);
      }
    } else {
      c.view = null;
    }
    renderWindow(caseId);
    if (win) layoutFrame(win);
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
    if (c.visual.focus && obs.step > c.visual.focus.step) clearFocusFrame(c);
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
      hideUnmatchedPointer(c);
      clearOverlayDom(caseId);
      c.visual.pageKey = key;
    } else if (!c.visual.pageKey) {
      c.visual.pageKey = key;
    }
    // F-04: a focus frame only belongs to the step whose fill action produced
    // it; a newer observation clears any older focus frame.
    if (c.visual.focus && obs.step > c.visual.focus.step) clearFocusFrame(c);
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
        if (oldFinal) setCursorPos(c, oldFinal, evTs || '');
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
    if (!caseId) return false;
    const c = S.cases.get(caseId);
    if (!c) return false;
    const obs = normalizeObservation(d, ev, c.step);
    const newStep = stepNum(obs.step);
    if (c.obs && newStep < stepNum(c.obs.step)) return false; // never regress to an older frame
    if (!c.inFlight && c.lastAction && newStep < stepNum(c.lastAction.step)) return false;
    if (c.inFlight) {
      if (newStep > c.inFlight.step) {
        // Newer step arrived before the in-flight move finished (backlog /
        // catch-up): drop the stale animation and its ripple and jump to the
        // latest valid state: latest frame + pointer at the latest real landing.
        const oldFinal = c.inFlight.finalPoint;
        cancelInFlightAnimation(caseId, { clearPending: true });
        if (oldFinal) setCursorPos(c, oldFinal, ev.ts || '');
        presentObservation(caseId, obs, ev.ts || '', { animate: true });
        return true;
      }
      if (newStep === c.inFlight.step) {
        // Normal live order: action(moves) then its own observation. Keep
        // displaying the pre-action frame; the new frame switches only after
        // the pointer has reached hit/focus and feedback fired once.
        stashPendingObservation(c, obs, ev.ts || '');
        return true;
      }
      return false; // older observation during animation: ignore
    }
    presentObservation(caseId, obs, ev.ts || '', { animate });
    return true;
  }

  function normalizeFrameEvent(d, ev) {
    let capturedMs = Number(d && d.ts_ms);
    if (!Number.isFinite(capturedMs)) {
      const evMs = eventTimeMs(ev, d);
      capturedMs = Number.isFinite(evMs) ? evMs : Date.now();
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
        if (oldFinal) setCursorPos(c, oldFinal, ev.ts || '');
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
        if (oldFinal) setCursorPos(c, oldFinal, ev.ts || '');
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
    let tsMs = eventTimeMs(ev, ev && ev.data && typeof ev.data === 'object' ? ev.data : null);
    if (!Number.isFinite(tsMs)) tsMs = Date.now();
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
    const pos = pctInView(c, point);
    const ring = el('span', 'ripple');
    ring.setAttribute('aria-hidden', 'true');
    if (step !== undefined && step !== null) ring.dataset.step = String(step);
    ring.dataset.durationMs = String(RIPPLE_MS);
    ring.style.left = pos.left;
    ring.style.top = pos.top;
    layer.appendChild(ring);
    const reduced = isReducedMotion();
    const lifetime = reduced ? 900 : RIPPLE_MS + 600;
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
    const pos = pctInView(c, point);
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

  /* --------------------------------------------- T-083 pointer / feedback */

  function touchCursorIdle(c) {
    if (!c || !c.visual) return;
    const v = c.visual;
    if (v.idleTimer) { clearTimeout(v.idleTimer); v.idleTimer = null; }
    if (isReducedMotion() || !v.cursor) return;
    v.idleTimer = setTimeout(() => {
      v.idleTimer = null;
      if (S.cases.get(c.caseId) !== c || c.inFlight) return;
      if (!v.cursor) return;
      v.cursor.idle = true;
      renderWindow(c.caseId);
    }, TAG_IDLE_MS);
  }

  function setCursorPos(c, point, ts) {
    if (!c || !point || !c.visual) return;
    const v = c.visual;
    if (!v.cursor) {
      v.cursor = {
        x: point.x,
        y: point.y,
        ts: ts || '',
        idle: false,
        press: false,
        placement: null,
        placementKey: null,
      };
    } else {
      v.cursor.x = point.x;
      v.cursor.y = point.y;
      v.cursor.ts = ts || '';
      v.cursor.idle = false;
    }
    touchCursorIdle(c);
  }

  function triggerPress(c) {
    if (!c || !c.visual || !c.visual.cursor || isReducedMotion()) return;
    const v = c.visual;
    v.cursor.press = true;
    if (v.pressTimer) clearTimeout(v.pressTimer);
    renderWindow(c.caseId);
    v.pressTimer = setTimeout(() => {
      v.pressTimer = null;
      if (S.cases.get(c.caseId) !== c) return;
      if (v.cursor) v.cursor.press = false;
      renderWindow(c.caseId);
    }, PRESS_DOWN_MS);
  }

  function clearFocusTimer(c) {
    const v = c && c.visual;
    if (!v) return;
    if (v.focusTimer) { clearTimeout(v.focusTimer); v.focusTimer = null; }
  }

  function clearFocusFrame(c) {
    if (!c || !c.visual) return;
    clearFocusTimer(c);
    c.visual.focus = null;
  }

  function setFocusFrame(c, point, box, step, ts) {
    if (!c || !c.visual) return;
    clearFocusTimer(c);
    const reduced = isReducedMotion();
    c.visual.focus = {
      point,
      box: box || null,
      ts: ts || '',
      step,
      dim: false,
      shownAt: performance.now(),
    };
    if (reduced) return;
    c.visual.focusTimer = setTimeout(() => {
      if (S.cases.get(c.caseId) !== c) return;
      const f = c.visual.focus;
      if (!f) return;
      c.visual.focusTimer = null;
      f.dim = true;
      renderWindow(c.caseId);
    }, FOCUS_ENTER_MS + FOCUS_HOLD_MS);
  }

  // N-12 (T-086): cache the name-tag box size per window (keyed by tier and
  // text) so per-frame renders never read offsetWidth/offsetHeight.
  function tagBoxSize(win, tagEl, tier) {
    const key = `${tier || ''}|${tagEl ? tagEl.textContent || '' : ''}`;
    if (win && win._tagSize && win._tagSize.key === key) return win._tagSize;
    const w = (tagEl && tagEl.offsetWidth) || 40;
    const h = (tagEl && tagEl.offsetHeight) || 22;
    const box = { key, w, h };
    if (win) win._tagSize = box;
    return box;
  }

  function computeTagPlacement(c, win, point, vp) {
    const tagEl = win && win.querySelector('.cursor-tag');
    if (!tagEl) return null;
    const fit = win._fit;
    if (!fit || !(fit.w > 0) || !(fit.h > 0) || !vp || !(vp.width > 0) || !(vp.height > 0)) return null;
    const geom = viewGeometry(c) || { w: vp.width, h: vp.height, ox: 0, oy: 0 };
    const scaleX = fit.w / geom.w;
    const scaleY = fit.h / geom.h;
    const fitW = fit.w;
    const fitH = fit.h;
    const tier = windowTier(c.caseId);
    const size = tagBoxSize(win, tagEl, tier);
    const w = size.w;
    const h = size.h;
    const tipX = (point.x - fit.ox) * scaleX;
    const tipY = (point.y - fit.oy) * scaleY;
    const offX = tier === 'big' ? 14 : 10;
    const offY = tier === 'big' ? 16 : 12;
    const margin = 6;
    const boxRaw = (c.visual && c.visual.focus && c.visual.focus.box) ||
      (c.lastAction && c.lastAction.data && c.lastAction.data.element_box) || null;
    let box = null;
    if (boxRaw && boxRaw.width > 0 && boxRaw.height > 0) {
      box = {
        left: (boxRaw.x - geom.ox) * scaleX,
        top: (boxRaw.y - geom.oy) * scaleY,
        right: (boxRaw.x + boxRaw.width - geom.ox) * scaleX,
        bottom: (boxRaw.y + boxRaw.height - geom.oy) * scaleY,
      };
    }
    let focusRect = null;
    const fpt = c.visual && c.visual.focus ? c.visual.focus.point : null;
    if (fpt) {
      const fx = (fpt.x - geom.ox) * scaleX;
      const fy = (fpt.y - geom.oy) * scaleY;
      focusRect = { left: fx - 8, top: fy - 10, right: fx + 8, bottom: fy + 14 };
    }
    const rect = (left, top) => ({ left, top, right: left + w, bottom: top + h });
    const fits = (r) => r.left >= margin && r.top >= margin && r.right <= fitW - margin && r.bottom <= fitH - margin;
    const overlaps = (r, b) => !!(b && r.left < b.right && r.right > b.left && r.top < b.bottom && r.bottom > b.top);
    const ok = (r) => fits(r) && !overlaps(r, box) && !overlaps(r, focusRect);
    const cands = [
      { ...rect(tipX + offX, tipY + offY), side: 'right', vside: 'below' },
      { ...rect(tipX + offX, tipY - offY - h), side: 'right', vside: 'above' },
      { ...rect(tipX - offX - w, tipY + offY), side: 'left', vside: 'below' },
      { ...rect(tipX - offX - w, tipY - offY - h), side: 'left', vside: 'above' },
    ];
    if (box) {
      const px = Math.max(margin, Math.min(tipX + offX, fitW - margin - w));
      const py = Math.max(margin, Math.min(tipY + offY, fitH - margin - h));
      const leftOfBox = box.left - 6 - w;
      const rightOfBox = box.right + 6;
      cands.push({ ...rect(px, box.bottom + 6), side: 'right', vside: 'below' });
      cands.push({ ...rect(px, box.top - 6 - h), side: 'right', vside: 'above' });
      cands.push({ ...rect(leftOfBox, py), side: 'left', vside: 'below' });
      cands.push({ ...rect(rightOfBox, py), side: 'right', vside: 'below' });
    }
    if (fpt && focusRect) {
      const fx = (fpt.x - geom.ox) * scaleX;
      const fy = (fpt.y - geom.oy) * scaleY;
      cands.push({ ...rect(fx + 12, fy + 10), side: 'right', vside: 'below' });
      cands.push({ ...rect(fx - 12 - w, fy - 10 - h), side: 'left', vside: 'above' });
    }
    for (const cand of cands) {
      if (!ok(cand)) continue;
      let nearClass = 'near-tl';
      if (cand.side === 'right' && cand.vside === 'below') nearClass = 'near-tl';
      else if (cand.side === 'right' && cand.vside === 'above') nearClass = 'near-bl';
      else if (cand.side === 'left' && cand.vside === 'below') nearClass = 'near-tr';
      else nearClass = 'near-br';
      return {
        dx: cand.left - tipX,
        dy: cand.top - tipY,
        side: cand.side,
        vside: cand.vside,
        tagLeft: cand.side === 'left',
        tagAbove: cand.vside === 'above',
        nearClass,
      };
    }
    return null;
  }

  function tagPlacementRect(c, win, point, vp, pl) {
    const fit = win._fit;
    const geom = viewGeometry(c) || { w: vp.width, h: vp.height, ox: 0, oy: 0 };
    const sx = fit.w / geom.w;
    const sy = fit.h / geom.h;
    const tipX = (point.x - fit.ox) * sx;
    const tipY = (point.y - fit.oy) * sy;
    const tagEl = win.querySelector('.cursor-tag');
    const size = tagBoxSize(win, tagEl, windowTier(c.caseId));
    const w = size.w;
    const h = size.h;
    return { left: tipX + pl.dx, top: tipY + pl.dy, right: tipX + pl.dx + w, bottom: tipY + pl.dy + h };
  }

  function tagPlacementFits(c, win, point, vp, pl) {
    const fit = win._fit;
    if (!fit || !(fit.w > 0) || !(fit.h > 0)) return false;
    const r = tagPlacementRect(c, win, point, vp, pl);
    const m = 6;
    if (r.left < m || r.top < m || r.right > fit.w - m || r.bottom > fit.h - m) return false;
    const geom = viewGeometry(c) || { w: vp.width, h: vp.height, ox: 0, oy: 0 };
    const sx = fit.w / geom.w;
    const sy = fit.h / geom.h;
    const boxRaw = (c.visual && c.visual.focus && c.visual.focus.box) ||
      (c.lastAction && c.lastAction.data && c.lastAction.data.element_box) || null;
    if (boxRaw && boxRaw.width > 0 && boxRaw.height > 0) {
      const bl = (boxRaw.x - geom.ox) * sx;
      const bt = (boxRaw.y - geom.oy) * sy;
      const br = bl + boxRaw.width * sx;
      const bb = bt + boxRaw.height * sy;
      if (r.left < br && r.right > bl && r.top < bb && r.bottom > bt) return false;
    }
    return true;
  }

  function computeTrailPoints(moves, tEnd, tier, fit, vp) {
    if (!moves || moves.length < 2 || !fit || !vp) return null;
    const span = moves[moves.length - 1].t - moves[0].t;
    if (span <= 0) return null;
    if (tEnd - moves[0].t < 16) return null;
    const maxCss = TRAIL_MAX_PX[tier] || 80;
    const geom = fit;
    const scale = geom.w > 0 && geom.vw > 0 ? geom.w / geom.vw : 1;
    const maxView = maxCss / scale;
    const tStart = Math.max(moves[0].t, tEnd - TRAIL_WINDOW_MS);
    const head = sampleMoveAt(moves, tEnd);
    const startPt = sampleMoveAt(moves, tStart);
    if (!head || !startPt) return null;
    let pts = [{ x: startPt.x, y: startPt.y }];
    for (const m of moves) {
      if (m.t > tStart && m.t < tEnd) pts.push({ x: m.x, y: m.y });
    }
    pts.push({ x: head.x, y: head.y });
    const dedup = [pts[0]];
    for (let i = 1; i < pts.length; i += 1) {
      const last = dedup[dedup.length - 1];
      if (Math.hypot(pts[i].x - last.x, pts[i].y - last.y) > 0.5) dedup.push(pts[i]);
    }
    if (dedup.length < 2) return null;
    pts = dedup;
    let acc = 0;
    let keepFrom = 0;
    let cutPoint = null;
    for (let i = pts.length - 1; i > 0; i -= 1) {
      const a = pts[i - 1];
      const b = pts[i];
      const seg = Math.hypot(a.x - b.x, a.y - b.y);
      if (acc + seg > maxView) {
        const remain = Math.max(0, maxView - acc);
        const frac = seg > 0 ? remain / seg : 0;
        cutPoint = { x: b.x + (a.x - b.x) * frac, y: b.y + (a.y - b.y) * frac };
        keepFrom = i;
        break;
      }
      acc += seg;
      keepFrom = i - 1;
    }
    let out = pts.slice(keepFrom).map((p) => ({ x: p.x, y: p.y }));
    if (cutPoint) out = [cutPoint, ...out];
    if (out.length < 2) return null;
    return out;
  }

  function updateTrailForMove(c, inFlight, actionElapsed) {
    const v = c && c.visual;
    if (!v) return;
    if (isReducedMotion()) { v.trail = null; return; }
    const win = windowEl(c.caseId);
    const vp = viewViewport(c);
    if (!win || !win._fit || !vp) { v.trail = null; return; }
    const pts = computeTrailPoints(inFlight.moves, actionElapsed, windowTier(c.caseId), win._fit, {
      width: win._fit.vw,
      height: win._fit.vh,
    });
    if (pts && pts.length >= 2) v.trail = { pts, opacity: 1, key: inFlight.token };
    else v.trail = null;
  }

  function fadeTrail(caseId, c) {
    const v = c && c.visual;
    const trail = v && v.trail;
    if (!trail || !trail.pts || trail.pts.length < 2 || isReducedMotion()) {
      if (v) v.trail = null;
      return;
    }
    const token = (v.trailToken || 0) + 1;
    v.trailToken = token;
    const startAt = performance.now();
    const step = (now) => {
      if (S.cases.get(caseId) !== c || v.trailToken !== token) return;
      const p = Math.min(1, (now - startAt) / TRAIL_WINDOW_MS);
      if (v.trail) {
        v.trail.opacity = 1 - p;
        renderWindow(caseId);
      }
      if (p < 1) requestAnimationFrame(step);
      else {
        v.trail = null;
        renderWindow(caseId);
      }
    };
    requestAnimationFrame(step);
  }

  function pushFeed(c, data, step, ev) {
    if (!c || !data) return;
    const ts = (ev && ev.ts) || '';
    const last = c.feed.length ? c.feed[c.feed.length - 1] : null;
    if (last && last.step === step && last.ts === ts && last.type === data.type) return;
    c.feed.push({
      step,
      type: data.type,
      text: data.description || describeAction(data),
      ok: data.ok,
      ts,
    });
    if (c.feed.length > 6) c.feed.splice(0, c.feed.length - 6);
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
      const actionElapsed = samples[0].t + elapsed * speed;
      const point = sampleMoveAt(samples, actionElapsed);
      if (point) {
        setCursorPos(c, point, '');
        updateTrailForMove(c, inFlight, actionElapsed);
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
    setCursorPos(c, finalPoint, inFlight.evTs || '');
    // Arrival feedback fires exactly once, at hit/focus, still on the
    // pre-action frame; the new observation frame switches after this.
    if (data.type === 'fill' && data.focus) {
      setFocusFrame(c, data.focus, data.element_box || null, step, inFlight.evTs || '');
    } else if (data.type === 'fill') {
      clearFocusFrame(c);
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
    if ((data.type === 'click' || data.type === 'select') && data.hit) triggerPress(c);
    fadeTrail(caseId, c);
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
    c.visual.trail = null;
    c.visual.trailToken = (c.visual.trailToken || 0) + 1;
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
    pushFeed(c, data, step, ev);
    // F-04: only the latest fill action may own a focus frame; every other
    // action (click/wait/open_app/close_app/press_key/select/done/blocked)
    // clears the old one immediately.
    if (data.type === 'fill' && data.focus) {
      setFocusFrame(c, data.focus, data.element_box || null, step, ev.ts || '');
    } else {
      clearFocusFrame(c);
    }
    const frameReady = hasReadyFrame(c);
    const moves = data.moves || [];
    const finalPoint = actionFinalPoint(data);
    noteHit(c, data, step, ev);
    if (finalPoint && (moves.length || data.hit)) {
      setCursorPos(c, finalPoint, ev.ts || '');
      if (spawn && (data.type === 'click' || data.type === 'select') && data.hit) {
        spawnRippleOnce(c.caseId, step, data.hit);
        triggerPress(c);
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
    if (!caseId) return false;
    const c = S.cases.get(caseId);
    if (!c) return false;
    const hasStep = d && d.step !== undefined && d.step !== null && Number.isFinite(Number(d.step));
    const step = hasStep ? Number(d.step) : c.step;
    const data = normalizeActionData(d);
    // A delayed/duplicate action for a frame step already displayed must never
    // be painted on that newer frame.
    if (hasStep && c.obs && step <= stepNum(c.obs.step)) return false;
    if (hasStep && c.lastAction && step === stepNum(c.lastAction.step) && !c.inFlight) return false;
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
          setCursorPos(c, oldFinal, ev.ts || '');
        }
        return true;
      }
      if (hasStep && step === c.inFlight.step) return false; // same-step duplicate while moving
      if (hasStep && step < c.inFlight.step) return false; // older action during a newer animation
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
      pushFeed(c, data, step, ev);
      // Clear the old focus frame immediately; a fill's new focus frame
      // appears only when the pointer reaches the field centre.
      clearFocusFrame(c);
      c.visual.trail = null;
      c.visual.trailToken = (c.visual.trailToken || 0) + 1;
      const durationMs = Math.max(0, moves[moves.length - 1].t - moves[0].t);
      const playbackSpeed = S.replayMode ? Math.max(0.1, Number(S.replaySpeed) || 1) : 1;
      const inFlight = {
        step,
        data,
        moves,
        finalPoint,
        token,
        evTs: ev.ts || '',
        evTsMs: eventTimeMs(ev, d || {}),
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
      setCursorPos(c, moves[0], '');
      renderWindow(caseId);
      if (durationMs <= 0) finishInFlightAnimation(caseId, inFlight);
      else startMoveAnimation(caseId, inFlight);
      return true;
    }
    // Static path: old events without moves, reduced-motion, fold/seek, or
    // no current frame to overlay. Keep the pointer on the real landing point.
    if (c.inFlight) cancelInFlightAnimation(caseId, { clearPending: false });
    applyActionStatic(c, ev, data, step, { animate, spawnRipple: animate, invalidatePendingFrame: true });
    return true;
  }

  function applyVerdict(ev, d, caseId) {
    if (!caseId) return false;
    const c = S.cases.get(caseId);
    if (!c) return false;
    const result = String(d.result || 'BLOCKED');
    c.verdict = {
      result,
      reason: String(d.reason || ''),
      issue: d.issue && typeof d.issue === 'object' ? d.issue : null,
      missing: Array.isArray(d.missing) ? d.missing.map(String) : [],
    };
    c.result = result;
    c.lastUpdateTs = ev.ts || c.lastUpdateTs;
    return true;
  }

  // T-086: record accepted events and bump a per-case revision so cached
  // overlays (past trails / feedback / tag placement) only refresh when that
  // case's data actually changed.
  function recordEvent(ev) {
    S.events.push(ev);
    S.eventsRev = (S.eventsRev || 0) + 1;
    const cid = ev && (ev.case_id || (ev.data && ev.data.case_id));
    const c = cid ? S.cases.get(cid) : null;
    if (c) c.eventsRev = (c.eventsRev || 0) + 1;
  }

  function applyEvent(ev, opts = {}) {
    if (!ev || typeof ev !== 'object') return false;
    if (ev.ts) S.lastEventTs = ev.ts;
    const d = ev.data && typeof ev.data === 'object' ? ev.data : {};
    const evMs = eventTimeMs(ev, d);
    const caseId = ev.case_id || d.case_id || null;
    let record = true;
    let accepted = true;
    switch (ev.type) {
      case 'run_started':
        applyRunStarted(ev, d);
        break;
      case 'case_started':
        accepted = applyCaseStarted(ev, d, caseId);
        break;
      case 'status':
        accepted = applyStatus(ev, d, caseId);
        break;
      case 'observation':
        accepted = applyObservation(ev, d, caseId, opts.animate !== false);
        break;
      case 'frame':
        record = applyFrame(ev, d, caseId, opts.animate !== false);
        accepted = record;
        break;
      case 'action':
        accepted = applyAction(ev, d, caseId, opts.animate !== false);
        break;
      case 'verdict':
        accepted = applyVerdict(ev, d, caseId);
        break;
      case 'run_finished':
        S.runFinished = String(d.status || 'completed');
        S.runFinishedTs = ev.ts || new Date().toISOString();
        if (Number.isFinite(evMs)) S.runFinishedMs = evMs;
        break;
      default:
        break;
    }
    if (record && !opts.fold) recordEvent(ev);
    // T-086 (B-01 / N-03): only accepted/displayed events advance the live
    // timeline anchor, and it never moves backwards (late or rejected frames
    // and observations cannot pull the 6s window back).
    if (accepted && Number.isFinite(evMs)) {
      S.lastDisplayedMs = Number.isFinite(S.lastDisplayedMs) ? Math.max(S.lastDisplayedMs, evMs) : evMs;
    }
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

  // T-083 size tier (T-080 §4.2): 总览 26px / 小窗 22px / 手机次窗 16px.
  function windowTier(caseId) {
    const order = S.windowOrder;
    if (isMobileLayout()) {
      const mainId = S.focusedCaseId || order[0] || null;
      return caseId === mainId ? 'small' : 'mini';
    }
    if (S.focusedCaseId) return caseId === S.focusedCaseId ? 'big' : 'small';
    if (order.length === 3) return caseId === order[0] ? 'big' : 'small';
    if (order.length === 1 || order.length === 2) return 'big';
    return 'small';
  }

  function isCompactTier(tier) {
    if (tier === 'mini') return true;
    if (tier === 'small') return !isMobileLayout();
    return false;
  }

  function applyWindowRole(win, caseId) {
    if (!win) return { tier: 'big', compact: false };
    const c = S.cases.get(caseId);
    const order = S.windowOrder;
    const tier = windowTier(caseId);
    const compact = isCompactTier(tier);
    const mainCase = S.focusedCaseId || order[0] || null;
    const isMain = caseId === mainCase;
    const queued = !!(c && !c.started && !(c && c.verdict));
    win.classList.toggle('is-main', isMain);
    win.classList.toggle('is-compact', compact);
    win.classList.toggle('is-queued', queued);
    win.dataset.arrowSize = tier;
    win.dataset.tier = tier;
    win.dataset.compact = compact ? 'true' : 'false';
    win.dataset.main = isMain ? 'true' : 'false';
    return { tier, compact, isMain, queued };
  }

  const WINDOW_TEMPLATE = `
    <header class="win-head">
      <span class="win-id">
        <svg class="win-arrow" viewBox="0 0 12 14" aria-hidden="true" focusable="false"><path d="M1.2 1 L1.2 11 L4.1 8.3 L6.1 12.4 L8 11.5 L6 7.5 L9.8 7.3 Z"></path></svg>
        <span class="win-badge" aria-hidden="true"></span>
      </span>
      <span class="win-name"><span class="win-name-short"></span><span class="win-name-sep"></span><span class="win-name-role"></span></span>
      <span class="win-case mono"></span>
      <span class="win-goal"></span>
      <span class="win-summary" hidden></span>
      <span class="win-source" data-source="snapshot">步骤快照</span>
      <span class="win-state"></span>
      <span class="win-verdict-slot"></span>
      <span class="spacer" aria-hidden="true"></span>
      <button class="win-focus btn btn-ghost btn-small" type="button" aria-pressed="false">聚焦</button>
      <button class="win-zoom btn btn-ghost btn-small" type="button" hidden aria-pressed="false">原尺寸</button>
    </header>
    <div class="stage">
      <div class="frame-fit" hidden>
        <img class="frame-img" alt="" draggable="false">
        <div class="overlay">
          <svg class="past-trails" aria-hidden="true" preserveAspectRatio="none" hidden></svg>
          <svg class="trail-svg" aria-hidden="true" preserveAspectRatio="none" hidden>
            <defs>
              <linearGradient class="trail-grad" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="0">
                <stop offset="0" class="trail-stop-head"></stop>
                <stop offset="0.5" class="trail-stop-mid"></stop>
                <stop offset="1" class="trail-stop-tail"></stop>
              </linearGradient>
            </defs>
            <path class="trail-path" d=""></path>
          </svg>
          <div class="focus-box" hidden></div>
          <div class="focus-corners" hidden aria-hidden="true"><i></i><i></i><i></i><i></i></div>
          <div class="ripples"></div>
          <div class="scroll-ind" hidden></div>
          <div class="cursor" hidden>
            <svg class="cursor-arrow" viewBox="0 0 26 26" aria-hidden="true" focusable="false">
              <path class="arrow-dark" d="M3 3 L3 21.4 L8 17 L11.3 23.2 L14.4 21.8 L11.3 15 L18.4 14.6 Z"></path>
              <path class="arrow-body" d="M3 3 L3 21.4 L8 17 L11.3 23.2 L14.4 21.8 L11.3 15 L18.4 14.6 Z"></path>
            </svg>
            <span class="cursor-tag"></span>
            <span class="cursor-sign" tabindex="-1" aria-hidden="true"></span>
          </div>
        </div>
      </div>
      <div class="stage-empty">
        <span class="stage-empty-main"></span>
        <span class="stage-empty-sub"></span>
      </div>
    </div>
    <footer class="win-foot">
      <div class="win-now">
        <span class="win-step"></span>
        <span class="win-action"></span>
        <span class="win-time mono"></span>
        <span class="win-verdict" hidden></span>
        <button class="win-verdict-link" type="button" hidden></button>
        <button class="win-trace btn btn-ghost btn-small" type="button">轨迹 ›</button>
      </div>
      <div class="win-feedback" hidden></div>
    </footer>
  `;

  function createWindow(caseId) {
    const win = document.createElement('article');
    win.dataset.caseId = caseId;
    win.tabIndex = -1;
    win.innerHTML = WINDOW_TEMPLATE;
    const grad = win.querySelector('.trail-grad');
    const trailPath = win.querySelector('.trail-path');
    if (grad && trailPath) {
      const id = `trail-grad-${trailGradSeq += 1}`;
      grad.id = id;
      trailPath.setAttribute('fill', `url(#${id})`);
      win._trailGrad = grad;
    }
    win.querySelector('.win-focus').addEventListener('click', (event) => {
      event.stopPropagation();
      focusCase(caseId);
    });
    win.querySelector('.win-trace').addEventListener('click', (event) => {
      event.stopPropagation();
      S.selectedCaseId = caseId;
      openTrace(caseId);
    });
    win.querySelector('.win-verdict-link').addEventListener('click', (event) => {
      event.stopPropagation();
      S.selectedCaseId = caseId;
      openTrace(caseId);
    });
    win.querySelector('.win-zoom').addEventListener('click', (event) => {
      event.stopPropagation();
      toggleZoom(caseId);
    });
    const stage = win.querySelector('.stage');
    stage.addEventListener('click', () => activateWindow(caseId));
    const img = win.querySelector('.frame-img');
    img.addEventListener('load', () => {
      const srcNow = img.getAttribute('src') || '';
      const c = S.cases.get(caseId);
      if (!c) return;
      const viewNow = c.view && c.view.src === srcNow ? c.view : null;
      if (!srcNow || !viewNow) return;
      if (!frameMatchesView(img, viewNow)) {
        handleImageMismatch(caseId, srcNow);
        return;
      }
      c.mismatchSrc = null;
      c.imgState = { src: srcNow, status: 'loaded' };
      c.trustedView = {
        kind: viewNow.kind,
        src: viewNow.src,
        app_state: viewNow.app_state,
        seq: viewNow.seq,
        step: viewNow.step,
        viewport: viewNow.viewport,
        capturedMs: viewNow.capturedMs,
        frame: viewNow.frame || null,
        crop: viewNow.crop || null,
      };
      renderWindow(caseId);
      layoutFrame(win);
    });
    img.addEventListener('error', () => {
      const c = S.cases.get(caseId);
      if (c) c.imgState = { src: img.getAttribute('src'), status: 'error' };
      renderWindow(caseId);
    });
    const softSign = win.querySelector('.cursor-sign');
    const cursorEl = win.querySelector('.cursor');
    if (softSign && cursorEl) {
      const peek = (on) => cursorEl.classList.toggle('is-peek', on);
      softSign.addEventListener('mouseenter', () => peek(true));
      softSign.addEventListener('mouseleave', () => peek(false));
      softSign.addEventListener('focus', () => peek(true));
      softSign.addEventListener('blur', () => peek(false));
      softSign.addEventListener('click', (event) => event.stopPropagation());
    }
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
      applyWindowRole(win, caseId);
      const slot = ordered.length;
      win.style.order = String(slot);
      win.dataset.slot = String(slot);
      if (win.parentNode !== grid) grid.appendChild(win);
      ordered.push(win);
    }
    // N-13 (T-086): never move existing window nodes in the DOM (moving them
    // restarted in-flight ripple/focus CSS animations, T-030R R1). Display
    // order is expressed with CSS `order` (+ data-slot for the 5-window grid).
    const n = order.length;
    grid.dataset.layout = n <= 5 ? String(n) : 'many';
    grid.classList.toggle('is-focused', !!S.focusedCaseId && wanted.has(S.focusedCaseId));
  }

  function windowStateInfo(c) {
    if (!c) return { stateText: '等待下一步', detail: '等待分配任务', cls: 'queued' };
    if (!c.started) {
      if (S.runFinished) {
        return { stateText: '未运行', detail: '本轮未运行', cls: 'queued' };
      }
      return { stateText: '等待空位', detail: '等待执行资源', cls: 'queued' };
    }
    const st = c.state || 'acting';
    if (c.verdict) {
      // The final verdict badge is the only primary result; the process state
      // is hidden in the window header when a verdict exists.
      return { stateText: '已结束', detail: c.verdict.reason || '已结束', cls: 'done' };
    }
    if (TERMINAL_STATES.has(st)) {
      // Operator stopped/ended, but the independent verdict has not arrived yet.
      // Do not present blocked/stopped as a final conclusion or show "受阻" here.
      return { stateText: '操作已停，正在核验', detail: '等待最终判定', cls: 'active' };
    }
    if (c.view && c.view.app_state === 'closed') {
      return { stateText: '浏览器已关闭', detail: '等待重新打开', cls: 'closed' };
    }
    if (c.inFlight) {
      return { stateText: '操作中', detail: inflightDescription(c.inFlight.data), cls: 'active' };
    }
    if (st === 'waiting' || st === 'thinking') {
      return { stateText: '等待下一步', detail: c.label || DEFAULT_LABELS[st] || '等待下一步', cls: 'waiting' };
    }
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
    if (!c) return '等待空位';
    if (!c.started) {
      let idleLine = S.runFinished ? '未运行' : '等待空位';
      const extraIdle = missingVerification(c);
      if (extraIdle) idleLine = `${idleLine} · ${extraIdle}`;
      return idleLine;
    }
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
    if (!c) return { main: '等待空位', sub: '尚未分配必测案例' };
    const view = c.view || null;
    if (!c.started && !c.obs && !view) {
      if (S.runFinished) return { main: '未运行', sub: '本轮未运行' };
      return { main: '等待空位', sub: '排队中，尚未开始' };
    }
    if (!c.obs && !view) return { main: '正在打开页面', sub: '等待真实画面' };
    if (view && view.app_state === 'closed') return { main: '应用已关闭', sub: '等待重新打开' };
    if (!view && c.imgState && c.imgState.status === 'mismatch') {
      return { main: '画面比例不一致', sub: '等待有效画面' };
    }
    if (imgFailed) {
      return { main: '画面暂不可用', sub: c.lastUpdateTs ? `最后更新于 ${clock(c.lastUpdateTs)}` : '未能加载真实截图' };
    }
    return { main: '正在打开页面', sub: '等待真实画面' };
  }

  function arrangeChildren(parent, nodes) {
    if (!parent) return;
    let ref = parent.firstElementChild;
    for (const node of nodes) {
      if (!node) continue;
      if (ref === node) {
        ref = ref.nextElementSibling;
        continue;
      }
      parent.insertBefore(node, ref);
    }
  }

  function toCssPoint(fit, p) {
    const ox = fit.ox || 0;
    const oy = fit.oy || 0;
    const vw = fit.vw || fit.w || 1;
    const vh = fit.vh || fit.h || 1;
    return {
      x: ((p.x - ox) / vw) * fit.w,
      y: ((p.y - oy) / vh) * fit.h,
    };
  }

  function trailPolyline(fit, trail) {
    const pts = trail.pts.map((p) => toCssPoint(fit, p));
    if (pts.length < 2) return { d: '', len: 0, head: pts[0] || null, tail: pts[0] || null };
    const lens = [0];
    for (let i = 1; i < pts.length; i += 1) {
      lens.push(lens[i - 1] + Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y));
    }
    const total = lens[lens.length - 1];
    if (total < 0.5) return { d: '', len: 0, head: pts[pts.length - 1], tail: pts[0] };
    const n = pts.length;
    const left = [];
    const right = [];
    for (let i = 0; i < n; i += 1) {
      const prev = pts[Math.max(0, i - 1)];
      const next = pts[Math.min(n - 1, i + 1)];
      let tx = next.x - prev.x;
      let ty = next.y - prev.y;
      const mag = Math.hypot(tx, ty);
      if (mag < 1e-6) { tx = 1; ty = 0; } else { tx /= mag; ty /= mag; }
      const nx = -ty;
      const ny = tx;
      const frac = total > 0 ? lens[i] / total : 0; // 0 at tail, 1 at head
      const hw = 1.5 * frac; // 3px wide at the arrow head, tapering to 0
      left.push({ x: pts[i].x + nx * hw, y: pts[i].y + ny * hw });
      right.push({ x: pts[i].x - nx * hw, y: pts[i].y - ny * hw });
    }
    const poly = [];
    for (let i = 0; i < n; i += 1) poly.push(left[i]);
    for (let i = n - 1; i >= 0; i -= 1) poly.push(right[i]);
    const d = `M${poly.map((p) => `${p.x.toFixed(2)} ${p.y.toFixed(2)}`).join(' L')} Z`;
    return { d, len: total, head: pts[n - 1], tail: pts[0] };
  }

  function setSvgHidden(svg, hidden) {
    if (!svg) return;
    if (hidden) svg.setAttribute('hidden', '');
    else svg.removeAttribute('hidden');
  }

  function drawTrail(c, win) {
    if (!c || !win) return;
    const svg = win.querySelector('.trail-svg');
    const path = win.querySelector('.trail-path');
    if (!svg || !path) return;
    const v = c.visual;
    const view = c.view;
    const fit = win._fit;
    const show = !!(v && v.trail && v.trail.pts && v.trail.pts.length >= 2 &&
      view && view.app_state === 'open' && fit && !isReducedMotion());
    if (!show) {
      setSvgHidden(svg, true);
      path.setAttribute('d', '');
      path.dataset.lenPx = '0';
      path.dataset.points = '0';
      return;
    }
    svg.setAttribute('viewBox', `0 0 ${Math.max(1, fit.w)} ${Math.max(1, fit.h)}`);
    const pl = trailPolyline(fit, v.trail);
    if (!pl.d) {
      setSvgHidden(svg, true);
      path.setAttribute('d', '');
      path.dataset.lenPx = '0';
      path.dataset.points = '0';
      return;
    }
    setSvgHidden(svg, false);
    path.setAttribute('d', pl.d);
    path.dataset.lenPx = pl.len.toFixed(2);
    path.dataset.windowMs = String(TRAIL_WINDOW_MS);
    path.dataset.maxPx = String(TRAIL_MAX_PX[windowTier(c.caseId)] || 80);
    path.dataset.points = String(v.trail.pts.length);
    if (win._trailGrad) {
      win._trailGrad.setAttribute('x1', pl.head.x.toFixed(2));
      win._trailGrad.setAttribute('y1', pl.head.y.toFixed(2));
      win._trailGrad.setAttribute('x2', pl.tail.x.toFixed(2));
      win._trailGrad.setAttribute('y2', pl.tail.y.toFixed(2));
    }
    svg.style.opacity = v.trail.opacity === undefined ? '1' : String(v.trail.opacity);
  }

  // N-01 (T-086): past-step trails only overlay the page they belong to.
  // Page identity uses the owning observation's app_state/url/title/viewport;
  // the current action's own path is always kept.
  function obsPageIdentity(obs) {
    if (!obs) return '';
    const vp = obs.viewport ? `${obs.viewport.width}x${obs.viewport.height}` : 'no-vp';
    return `${obs.app_state || 'open'}|${obs.url || ''}|${obs.title || ''}|${vp}`;
  }

  function observationPageIdentity(d) {
    const vp = normalizeViewport(d && d.viewport);
    const app = String((d && d.app_state) || 'open');
    const url = String((d && d.url) || '');
    const title = String((d && d.title) || '');
    return `${app}|${url}|${title}|${vp ? `${vp.width}x${vp.height}` : 'no-vp'}`;
  }

  function currentTrailPageIdentity(c, dispStep) {
    const obs = c && c.obs;
    if (!obs) return '';
    // A newer activity frame shown before its observation arrives has not
    // confirmed the current page yet; never overlay the old page's trails.
    if (c.view && c.view.kind === 'frame' && stepNum(obs.step) < stepNum(dispStep)) return '';
    return obsPageIdentity(obs);
  }

  function actionOwningObservationPage(events, actionIndex) {
    const ev = events[actionIndex];
    const d = ev && ev.data && typeof ev.data === 'object' ? ev.data : {};
    const step = d.step !== undefined && d.step !== null && Number.isFinite(Number(d.step)) ? Number(d.step) : null;
    if (step === null) return '';
    for (let i = actionIndex + 1; i < events.length; i += 1) {
      const next = events[i];
      if (!next || next.case_id !== ev.case_id || next.type !== 'observation') continue;
      const nd = next.data && typeof next.data === 'object' ? next.data : {};
      const nstep = nd.step !== undefined && nd.step !== null && Number.isFinite(Number(nd.step)) ? Number(nd.step) : null;
      if (nstep !== null && nstep < step) continue;
      return observationPageIdentity(nd);
    }
    return '';
  }

  function drawPastTrails(c, win) {
    if (!c || !win) return;
    const svg = win.querySelector('.past-trails');
    if (!svg) return;
    const active = !!(S.traceOpen && S.traceCaseId === c.caseId && c.view &&
      c.view.app_state === 'open' && c.view.src && win._fit && !isReducedMotion());
    if (!active) {
      if (win._pastSig === 'inactive' && svg.hasAttribute('hidden') &&
          !svg.childNodes.length && svg.dataset.count === '0') return;
      win._pastSig = 'inactive';
      setSvgHidden(svg, true);
      if (svg.childNodes.length) svg.textContent = '';
      svg.dataset.count = '0';
      return;
    }
    const fit = win._fit;
    const dispStep = c.view.kind === 'frame'
      ? Math.max(stepNum(c.step), c.view.frame && c.view.frame.step !== null && c.view.frame.step !== undefined ? stepNum(c.view.frame.step) : 0)
      : (c.view.step !== undefined && c.view.step !== null ? c.view.step : c.step);
    const currentPage = currentTrailPageIdentity(c, dispStep);
    // N-12: the overlay only rebuilds when this case's events, displayed step,
    // current page or frame geometry change (not on every animation frame).
    const sig = [
      fit.w, fit.h, fit.vw, fit.vh, fit.ox, fit.oy,
      dispStep, currentPage, c.view.kind || '', c.view.src || '',
      c.view.step === undefined || c.view.step === null ? '' : c.view.step,
      c.eventsRev || 0,
    ].join('|');
    if (win._pastSig === sig) return;
    win._pastSig = sig;
    svg.setAttribute('viewBox', `0 0 ${Math.max(1, fit.w)} ${Math.max(1, fit.h)}`);
    svg.textContent = '';
    const caseEvents = S.events.filter((ev) => ev && ev.case_id === c.caseId);
    let count = 0;
    for (let i = 0; i < caseEvents.length; i += 1) {
      const ev = caseEvents[i];
      if (ev.type !== 'action') continue;
      const d = ev.data || {};
      const moves = normalizeMoves(d.moves);
      if (moves.length < 2) continue;
      const step = d.step !== undefined && d.step !== null && Number.isFinite(Number(d.step)) ? Number(d.step) : null;
      if (step !== null && dispStep && step > stepNum(dispStep)) continue;
      const isCurrentStep = step !== null && step === stepNum(dispStep);
      if (!isCurrentStep) {
        if (!currentPage) continue;
        const owningPage = actionOwningObservationPage(caseEvents, i);
        if (!owningPage || owningPage !== currentPage) continue;
      }
      const pts = moves.map((m) => toCssPoint(fit, m));
      const dAttr = `M${pts.map((p) => `${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' L')}`;
      const path = document.createElementNS(svg.namespaceURI, 'path');
      path.setAttribute('d', dAttr);
      path.setAttribute('class', 'past-trail');
      if (step !== null) path.dataset.step = String(step);
      svg.appendChild(path);
      count += 1;
    }
    svg.dataset.count = String(count);
    setSvgHidden(svg, count === 0);
  }

  function renderFeedback(c, win, compact) {
    const wrap = win.querySelector('.win-feedback');
    if (!wrap) return;
    const hide = () => {
      if (wrap.hidden && !wrap.childNodes.length && wrap._fbSig === '') return;
      wrap.hidden = true;
      wrap.textContent = '';
      wrap._fbSig = '';
    };
    if (compact || isMobileLayout() || !c.started) {
      hide();
      return;
    }
    const lines = [];
    const v = c.verdict;
    if (v) {
      if (v.result === 'FAIL' && v.reason) {
        lines.push({ step: '', text: `问题：${v.reason}`, cls: 'is-fail is-verdict' });
      } else if (v.result === 'BLOCKED' && ((v.missing && v.missing.length) || v.reason)) {
        const missing = v.missing && v.missing.length ? `未验证：${v.missing[0]}` : `阻塞原因：${v.reason}`;
        lines.push({ step: '', text: missing, cls: 'is-blocked is-verdict' });
      } else if (v.reason) {
        lines.push({ step: '', text: `判定：${v.reason}`, cls: 'is-verdict' });
      }
    }
    const feed = c.feed || [];
    let idx = feed.length - 1;
    if (idx >= 0 && c.lastAction && feed[idx].step === c.lastAction.step && feed[idx].ts === c.lastAction.ts) idx -= 1;
    for (let i = idx; i >= 0 && lines.length < 2; i -= 1) {
      const f = feed[i];
      lines.push({
        step: f.step !== undefined && f.step !== null ? `第 ${f.step} 步` : '',
        text: `${f.text}${f.ok === false ? ' · 未成功' : ''}`,
        cls: f.ok === false ? 'is-fail' : '',
      });
    }
    if (c.view && c.view.app_state === 'closed' && lines.length < 2) {
      lines.push({ step: '', text: '浏览器已关闭，等待重新打开', cls: '' });
    }
    if (!lines.length) {
      hide();
      return;
    }
    const shown = lines.slice(0, 2);
    const sig = shown.map((line) => `${line.step}|${line.cls}|${line.text}`).join('\n');
    if (!wrap.hidden && wrap._fbSig === sig && wrap.childNodes.length === shown.length) return;
    wrap.hidden = false;
    wrap.textContent = '';
    for (const line of shown) {
      const row = el('div', `win-fb ${line.cls || ''}`.trim());
      if (line.step) row.appendChild(el('span', 'win-fb-step', line.step));
      row.appendChild(el('span', 'win-fb-text', line.text));
      wrap.appendChild(row);
    }
    wrap._fbSig = sig;
  }

  function renderWindow(caseId) {
    const c = S.cases.get(caseId);
    const win = windowEl(caseId);
    if (!c || !win) return;
    const user = identityForCase(c);
    const multi = mustCountForUser(user.userId) > 1;
    const parts = userParts(user);
    const num = pad2(user.order + 1);
    const role = applyWindowRole(win, caseId);
    const tier = role.tier;
    const compact = role.compact;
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
    stateEl.title = info.stateText;
    stateEl.hidden = !!c.verdict;
    const goalEl = win.querySelector('.win-goal');
    goalEl.textContent = c.title || c.goal || '等待任务';
    goalEl.title = c.goal ? `${c.caseId} · ${c.goal}` : c.caseId;
    const isFocused = S.focusedCaseId === caseId;
    const focusBtn = win.querySelector('.win-focus');
    focusBtn.setAttribute('aria-pressed', String(isFocused));
    focusBtn.hidden = !c.started;
    const zoomBtn = win.querySelector('.win-zoom');
    zoomBtn.hidden = !isFocused;
    const zoomed = isFocused && S.zoomedCaseId === caseId;
    zoomBtn.textContent = zoomed ? '适配画面' : '原尺寸';
    zoomBtn.setAttribute('aria-pressed', String(zoomed));

    // Header summary (step + current action) + verdict placement depend on
    // the window role so compact windows keep a footer-free 16:10 frame.
    const headEl = win.querySelector('.win-head');
    const summaryEl = win.querySelector('.win-summary');
    const nowEl = win.querySelector('.win-now');
    const verdictSlot = win.querySelector('.win-verdict-slot');
    const stepEl = win.querySelector('.win-step');
    const actionEl = win.querySelector('.win-action');
    const timeEl = win.querySelector('.win-time');
    const verdictEl = win.querySelector('.win-verdict');
    const vlinkEl = win.querySelector('.win-verdict-link');
    const traceBtn = win.querySelector('.win-trace');
    if (compact) {
      summaryEl.hidden = !c.started;
      arrangeChildren(summaryEl, [stepEl, actionEl]);
      arrangeChildren(verdictSlot, [verdictEl, vlinkEl]);
    } else {
      summaryEl.hidden = true;
      arrangeChildren(nowEl, [stepEl, actionEl, timeEl, verdictEl, vlinkEl, traceBtn]);
    }

    const view = c.view || null;
    const vp = viewViewport(c);
    const src = view ? view.src : '';
    const img = win.querySelector('.frame-img');
    const fit = win.querySelector('.frame-fit');
    const empty = win.querySelector('.stage-empty');
    const imgFailed = !!(c.imgState && c.imgState.src === src && c.imgState.status === 'error');
    const srcMismatch = !!(c.imgState && c.imgState.status === 'mismatch' && c.imgState.src === src);
    const showFrame = !!(view && view.app_state === 'open' && view.src && !imgFailed && !srcMismatch);
    const displayStep = view && view.kind === 'frame'
      ? Math.max(stepNum(c.step), view.frame && view.frame.step !== null && view.frame.step !== undefined ? stepNum(view.frame.step) : 0)
      : (view && view.step !== undefined && view.step !== null ? view.step : c.step);
    const visibleActivity = !!(showFrame && view.kind === 'frame');
    const sourceEl = win.querySelector('.win-source');
    if (sourceEl) {
      sourceEl.textContent = visibleActivity ? '活动画面' : '步骤快照';
      sourceEl.dataset.source = visibleActivity ? 'activity' : 'snapshot';
      sourceEl.hidden = !c.started;
    }
    win.dataset.source = visibleActivity ? 'activity' : 'snapshot';
    win.dataset.pointerHidden = (srcMismatch || !!(c.mismatchSrc && !(c.visual && c.visual.cursor))) ? 'true' : 'false';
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
    const tagEl = win.querySelector('.cursor-tag');
    const signEl = win.querySelector('.cursor-sign');
    const focusBox = win.querySelector('.focus-box');
    const focusCorners = win.querySelector('.focus-corners');
    const scrollEl = win.querySelector('.scroll-ind');
    const canOverlay = !!(showFrame && vp);
    const vis = c.visual;
    const staticVisual = isReducedMotion();
    if (canOverlay && vis && vis.cursor) {
      cursorEl.hidden = false;
      const pos = pctInView(c, vis.cursor);
      cursorEl.style.left = pos.left;
      cursorEl.style.top = pos.top;
      const fullLabel = `${num} ${parts.short}`;
      if (tagEl.textContent !== parts.short) tagEl.textContent = parts.short;
      tagEl.title = fullLabel;
      if (signEl.textContent !== num) signEl.textContent = num;
      signEl.title = fullLabel;
      signEl.setAttribute('aria-label', `${fullLabel} 的指针`);
      cursorEl.setAttribute('aria-label', `${fullLabel} 的指针`);
      tagBoxSize(win, tagEl, tier);
      const pkey = `${c.lastAction ? c.lastAction.step : ''}|${c.lastAction ? c.lastAction.ts : ''}|${parts.short}|${tier}`;
      const fitReady = !!(win._fit && win._fit.w > 0 && win._fit.h > 0);
      if (fitReady) {
        const focusSig = vis.focus
          ? `${vis.focus.step}|${vis.focus.point ? 'p' : ''}|${vis.focus.box ? 'b' : ''}`
          : 'n';
        const checkKey = `${vis.cursor.x}|${vis.cursor.y}|${tier}|${win._fit.w}|${win._fit.h}|${win._fit.ox}|${win._fit.oy}|${focusSig}`;
        const placementStale = vis.cursor.placementKey !== pkey || !vis.cursor.placement;
        if (placementStale) {
          vis.cursor.placement = computeTagPlacement(c, win, vis.cursor, vp);
          vis.cursor.placementKey = pkey;
          vis.cursor.placementCheckKey = checkKey;
        } else if (vis.cursor.placementCheckKey !== checkKey) {
          if (!tagPlacementFits(c, win, vis.cursor, vp, vis.cursor.placement)) {
            vis.cursor.placement = computeTagPlacement(c, win, vis.cursor, vp);
          }
          vis.cursor.placementCheckKey = checkKey;
        }
      }
      const pl = fitReady ? vis.cursor.placement : null;
      cursorEl.classList.toggle('tag-left', !!(pl && pl.tagLeft));
      cursorEl.classList.toggle('tag-above', !!(pl && pl.tagAbove));
      cursorEl.classList.toggle('tag-in-head', !pl);
      for (const cn of ['near-tl', 'near-tr', 'near-bl', 'near-br']) {
        tagEl.classList.toggle(cn, !!pl && pl.nearClass === cn);
      }
      if (pl && fitReady) {
        // Locked relative to the tip so the tag travels with the arrow.
        tagEl.style.left = `${pl.dx}px`;
        tagEl.style.top = `${pl.dy}px`;
        signEl.style.left = `${pl.dx}px`;
        signEl.style.top = `${pl.dy}px`;
      } else {
        tagEl.style.left = '';
        tagEl.style.top = '';
        signEl.style.left = '';
        signEl.style.top = '';
      }
      const idle = !staticVisual && !c.inFlight && !!vis.cursor.idle;
      cursorEl.classList.toggle('is-idle', idle);
      cursorEl.classList.toggle('is-press', !staticVisual && !!vis.cursor.press);
      cursorEl.dataset.tier = tier;
      // N-02 (T-086): the numeric sign is only keyboard-focusable while it is
      // actually idle and visible (not tag-in-head, not mini, not reduced/hidden).
      const signInteractive = idle && !!(pl && fitReady) && tier !== 'mini';
      if (signInteractive) {
        signEl.tabIndex = 0;
        signEl.removeAttribute('aria-hidden');
      } else {
        signEl.tabIndex = -1;
        signEl.setAttribute('aria-hidden', 'true');
        if (document.activeElement === signEl) signEl.blur();
      }
    } else {
      cursorEl.hidden = true;
      cursorEl.classList.remove('is-press', 'is-idle', 'tag-left', 'tag-above', 'tag-in-head', 'is-peek');
      signEl.tabIndex = -1;
      signEl.setAttribute('aria-hidden', 'true');
      if (document.activeElement === signEl) signEl.blur();
    }
    // F-04: focus frame is shown only while the latest action is a fill with focus.
    const focusValid = !!(canOverlay && vis && vis.focus && c.lastAction && c.lastAction.type === 'fill');
    const geom = viewGeometry(c);
    if (focusValid && vis.focus.box && (vis.focus.box.width > 0 || vis.focus.box.height > 0)) {
      focusBox.hidden = false;
      focusCorners.hidden = true;
      const b = vis.focus.box;
      const ex = 3;
      const gw = geom ? geom.w : vp.width;
      const gh = geom ? geom.h : vp.height;
      const gx = geom ? geom.ox : 0;
      const gy = geom ? geom.oy : 0;
      focusBox.style.left = `${((b.x - ex - gx) / gw) * 100}%`;
      focusBox.style.top = `${((b.y - ex - gy) / gh) * 100}%`;
      focusBox.style.width = `${((b.width + ex * 2) / gw) * 100}%`;
      focusBox.style.height = `${((b.height + ex * 2) / gh) * 100}%`;
      const baseRadius = Number.isFinite(Number(b.radius)) ? Number(b.radius) : 4;
      const radius = Math.min(10, Math.max(0, baseRadius + 3));
      focusBox.style.borderRadius = `${radius}px`;
      focusBox.dataset.radius = String(radius);
      focusBox.dataset.expandPx = String(ex);
      focusBox.classList.toggle('is-dim', !!vis.focus.dim && !staticVisual);
    } else if (focusValid && vis.focus.point) {
      focusBox.hidden = true;
      focusCorners.hidden = false;
      const pos = pctInView(c, vis.focus.point);
      focusCorners.style.left = pos.left;
      focusCorners.style.top = pos.top;
      focusCorners.classList.toggle('is-dim', !!vis.focus.dim && !staticVisual);
    } else {
      focusBox.hidden = true;
      focusCorners.hidden = true;
    }
    if (canOverlay && vis && vis.scroll) {
      scrollEl.hidden = false;
      const pos = pctInView(c, vis.scroll);
      scrollEl.style.left = pos.left;
      scrollEl.style.top = pos.top;
    } else {
      scrollEl.hidden = true;
    }

    stepEl.textContent = c.started || c.step > 0 || c.obs || view ? `第 ${c.step} 步` : (S.runFinished ? '未运行' : '等待空位');
    const line = windowFooterLine(c);
    actionEl.textContent = line;
    actionEl.title = line;
    actionEl.classList.toggle('is-error', !!(c.lastAction && !c.lastAction.ok));
    timeEl.textContent = c.lastUpdateTs ? clock(c.lastUpdateTs) : '';
    if (c.verdict) {
      const result = c.verdict.result;
      verdictEl.hidden = false;
      verdictEl.textContent = `${RESULT_SYMBOL[result] || ''} ${RESULT_TEXT[result] || result}`.trim();
      verdictEl.className = `win-verdict result-${result}`;
      verdictEl.title = c.verdict.reason || '';
      if (result === 'FAIL') {
        vlinkEl.hidden = false;
        vlinkEl.dataset.result = result;
        vlinkEl.textContent = '看问题';
        vlinkEl.title = c.verdict.reason || '查看问题';
        vlinkEl.setAttribute('aria-label', '看问题');
      } else if (result === 'BLOCKED') {
        vlinkEl.hidden = false;
        vlinkEl.dataset.result = result;
        vlinkEl.textContent = '看缺少的证据';
        vlinkEl.title = (c.verdict.missing && c.verdict.missing.length ? c.verdict.missing.join('；') : c.verdict.reason) || '看缺少的证据';
        vlinkEl.setAttribute('aria-label', '看缺少的证据');
      } else {
        vlinkEl.hidden = true;
        vlinkEl.textContent = '';
        vlinkEl.title = '';
        vlinkEl.removeAttribute('data-result');
      }
    } else {
      verdictEl.hidden = true;
      verdictEl.textContent = '';
      verdictEl.title = '';
      vlinkEl.hidden = true;
      vlinkEl.textContent = '';
      vlinkEl.title = '';
      vlinkEl.removeAttribute('data-result');
    }
    renderFeedback(c, win, compact);
    drawTrail(c, win);
    drawPastTrails(c, win);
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
    const geom = viewGeometry(c);
    let vw = geom ? geom.w : 0;
    let vh = geom ? geom.h : 0;
    if (!vw || !vh) {
      vw = img.naturalWidth || 0;
      vh = img.naturalHeight || 0;
    }
    if (!vw || !vh) return;
    const zoomed = S.focusedCaseId === caseId && S.zoomedCaseId === caseId;
    stage.classList.toggle('zoomed', zoomed);
    let w;
    let h;
    if (zoomed) {
      fit.style.left = '0px';
      fit.style.top = '0px';
      fit.style.width = `${vw}px`;
      fit.style.height = `${vh}px`;
      w = vw;
      h = vh;
    } else {
      const cw = stage.clientWidth;
      const ch = stage.clientHeight;
      if (!cw || !ch) return;
      const scale = Math.min(cw / vw, ch / vh);
      w = Math.max(1, vw * scale);
      h = Math.max(1, vh * scale);
      fit.style.width = `${w}px`;
      fit.style.height = `${h}px`;
      fit.style.left = `${Math.max(0, (cw - w) / 2)}px`;
      fit.style.top = `${Math.max(0, (ch - h) / 2)}px`;
    }
    const ox = geom ? geom.ox : 0;
    const oy = geom ? geom.oy : 0;
    const prev = win._fit;
    const changed = !prev || Math.abs(prev.w - w) > 0.25 || Math.abs(prev.h - h) > 0.25 ||
      prev.vw !== vw || prev.vh !== vh || prev.ox !== ox || prev.oy !== oy;
    win._fit = { w, h, vw, vh, ox, oy };
    const trailSvg = win.querySelector('.trail-svg');
    if (trailSvg) trailSvg.setAttribute('viewBox', `0 0 ${Math.max(1, w)} ${Math.max(1, h)}`);
    const pastSvg = win.querySelector('.past-trails');
    if (pastSvg) pastSvg.setAttribute('viewBox', `0 0 ${Math.max(1, w)} ${Math.max(1, h)}`);
    if (changed && c) {
      if (c.visual && c.visual.cursor) c.visual.cursor.placementKey = null;
      drawTrail(c, win);
      drawPastTrails(c, win);
      const cursorEl = win.querySelector('.cursor');
      if (c.visual && c.visual.cursor && cursorEl && !cursorEl.hidden) renderWindow(caseId);
    }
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
        text = '已就绪';
        cls = 'chip-replay';
      } else if (S.stream === 'replay-loading-retry') {
        text = '正在重连…';
        cls = 'chip-retry';
      } else {
        text = '载入中…';
        cls = 'chip-connecting';
      }
    } else if (S.stream === 'live') {
      text = '实时';
      cls = 'chip-live';
    } else if (S.stream === 'retry') {
      const stamp = clock(S.lastEventTs || new Date().toISOString());
      text = `正在重连 · 最后更新于 ${stamp}`;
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

  function normalizeRuntimeExecutor(raw, explicit) {
    const value = sanitizeRuntimeText(raw);
    if (!value) {
      if (explicit) return { label: '执行位置未记录', key: 'unrecorded' };
      return { label: '本地隔离 Chrome', key: 'local-chrome' };
    }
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
    const executor = normalizeRuntimeExecutor(runtime ? runtime.executor : null, !!runtime);
    const location = runtime ? sanitizeRuntimeText(runtime.location) : '';
    const executorLabel = executor.key === 'cloud-browser' && location
      ? truncateRuntimeText(location)
      : executor.label;
    const model = normalizeRuntimeModel(runtime ? runtime.model_mode : null);
    return {
      label: `实际模式：${executorLabel} · ${model.label}`,
      detail: `执行位置：${executorLabel} · 模型：${model.label}`,
      key: `${executor.key}-${model.key}`,
    };
  }

  function renderRuntimeLabel() {
    const node = $('#runtime-label');
    if (!node) return;
    const runtime = deriveRuntimeDisplay(S.meta);
    node.textContent = runtime.label;
    node.title = runtime.detail;
    node.dataset.runtime = runtime.key;
    const detail = $('#runtime-detail');
    if (detail) detail.textContent = runtime.detail;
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
    const stageLabel = $('#stage-label');
    if (stageLabel) stageLabel.hidden = !!S.replayMode;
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
    const start = Number.isFinite(S.runStartedMs) ? S.runStartedMs : parseTs(S.runStartedTs);
    if (!Number.isFinite(start)) {
      elEl.textContent = '00:00';
      return;
    }
    let end;
    if (S.replayMode) {
      const last = S.events.length ? S.events[S.events.length - 1] : null;
      const lastMs = last ? eventTimeMs(last, last.data && typeof last.data === 'object' ? last.data : {}) : NaN;
      end = Number.isFinite(lastMs) ? lastMs : start;
    } else if (S.runFinishedTs) {
      end = Number.isFinite(S.runFinishedMs) ? S.runFinishedMs : parseTs(S.runFinishedTs);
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
        setStatePanel('正在载入…', '正在读取这次运行的真实事件记录，载入后可按时间回放。', []);
      } else {
        setStatePanel('暂无内容', '这次运行没有可用的事件记录。', []);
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

  // T-080 §4.1: shared 6-second per-user timeline. The right edge is the
  // current replay time or the latest displayed live moment; positions are
  // computed from real event timestamps only (never from event counts).
  function timelineAnchorMs() {
    if (S.replayMode && S.replayIndex >= 0 && S.replayEvents[S.replayIndex]) {
      const ev = S.replayEvents[S.replayIndex];
      const ms = eventTimeMs(ev, ev.data || {});
      if (Number.isFinite(ms)) return ms;
    }
    return Number.isFinite(S.lastDisplayedMs) ? S.lastDisplayedMs : null;
  }

  function caseTimelineActions(caseId) {
    const out = [];
    for (const ev of S.events) {
      if (!ev || ev.case_id !== caseId || ev.type !== 'action') continue;
      const d = ev.data && typeof ev.data === 'object' ? ev.data : {};
      const endMs = eventTimeMs(ev, d);
      const type = String(d.type || '');
      const step = d.step !== undefined && d.step !== null && Number.isFinite(Number(d.step)) ? Number(d.step) : null;
      const moves = normalizeMoves(d.moves);
      const span = moves.length >= 2 ? Math.max(0, moves[moves.length - 1].t - moves[0].t) : 0;
      const startMs = Number.isFinite(endMs) && span > 0 ? endMs - span : NaN;
      out.push({
        endMs,
        startMs,
        type,
        step,
        ok: !!d.ok,
        description: d.description || describeAction(d),
      });
    }
    return out;
  }

  function makeTimelineMarker(a, pct, phase) {
    const kind = a.type === 'fill' ? 'tick' : 'dot';
    const node = el('span', kind === 'tick' ? 'tl-tick' : 'tl-dot');
    node.dataset.step = a.step !== null ? String(a.step) : '';
    node.dataset.type = a.type || '';
    node.dataset.phase = phase;
    node.dataset.left = Number(pct).toFixed(2);
    node.style.left = `${Number(pct).toFixed(2)}%`;
    return node;
  }

  function renderUserTimeline(btn, caseId) {
    const tl = btn.querySelector('.user-tl');
    if (!tl) return;
    tl.textContent = '';
    tl.dataset.windowMs = String(TIMELINE_WINDOW_MS);
    const actions = caseTimelineActions(caseId);
    const timed = actions.filter((a) => Number.isFinite(a.endMs));
    const track = el('span', 'tl-track');
    const endTick = el('span', 'tl-end');
    tl.appendChild(track);
    tl.appendChild(endTick);
    const tips = [];
    if (!timed.length || !Number.isFinite(timelineAnchorMs())) {
      // Missing comparable time: list only the most recent step at the end.
      tl.dataset.mode = 'latest';
      if (actions.length) {
        const last = actions[actions.length - 1];
        tl.appendChild(makeTimelineMarker(last, 97, 'latest'));
        tips.push(`${last.step !== null ? `第 ${last.step} 步 ` : ''}${last.description}`);
        tl.dataset.count = '1';
      } else {
        tl.dataset.count = '0';
      }
      tl.dataset.anchor = '';
      btn.title = tips.length ? `最近一步：${tips[0]}` : '暂无动作';
      return;
    }
    const anchor = timelineAnchorMs();
    const windowStart = anchor - TIMELINE_WINDOW_MS;
    let shown = 0;
    for (const a of timed) {
      if (a.endMs < windowStart || a.endMs > anchor + 1) continue;
      const endPct = Math.max(0, Math.min(100, ((a.endMs - windowStart) / TIMELINE_WINDOW_MS) * 100));
      if (Number.isFinite(a.startMs) && a.endMs > a.startMs) {
        const sClamped = Math.max(windowStart, a.startMs);
        const startPct = Math.max(0, Math.min(100, ((sClamped - windowStart) / TIMELINE_WINDOW_MS) * 100));
        const seg = el('span', 'tl-seg');
        seg.dataset.step = a.step !== null ? String(a.step) : '';
        seg.dataset.type = a.type;
        seg.dataset.start = startPct.toFixed(2);
        seg.dataset.end = endPct.toFixed(2);
        seg.dataset.left = startPct.toFixed(2);
        seg.dataset.width = Math.max(0.5, endPct - startPct).toFixed(2);
        seg.style.left = `${startPct.toFixed(2)}%`;
        seg.style.width = `${Math.max(0.5, endPct - startPct).toFixed(2)}%`;
        tl.appendChild(seg);
      }
      tl.appendChild(makeTimelineMarker(a, endPct, 'time'));
      shown += 1;
      tips.push(`${a.step !== null ? `第 ${a.step} 步 ` : ''}${a.description}`);
    }
    tl.dataset.mode = 'time';
    tl.dataset.anchor = String(Math.round(anchor));
    tl.dataset.count = String(shown);
    btn.title = tips.length ? `最近 6 秒：${tips.join('；')}` : '最近 6 秒：无动作';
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
        const top = el('span', 'user-btn-top');
        const dot = el('span', 'u-dot');
        dot.setAttribute('aria-hidden', 'true');
        top.appendChild(dot);
        top.appendChild(el('span', 'user-btn-label'));
        btn.appendChild(top);
        const tl = el('span', 'user-tl');
        tl.setAttribute('aria-hidden', 'true');
        tl.dataset.windowMs = String(TIMELINE_WINDOW_MS);
        btn.appendChild(tl);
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
      renderUserTimeline(btn, caseId);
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
        btn.addEventListener('click', () => selectCase(caseId));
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
      const failed = !!(c.imgState && c.imgState.src === src && (c.imgState.status === 'error' || c.imgState.status === 'mismatch'));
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
    const runStartMs = Number.isFinite(S.runStartedMs) ? S.runStartedMs : parseTs(S.runStartedTs);
    let frameIndex = 0;
    let prevCapturedMs = null;
    let landingCount = 0;
    const displayedStep = stepNum(c.step);
    for (const ev of events) {
      const d = ev.data && typeof ev.data === 'object' ? ev.data : {};
      const item = el('div', 'trace-item');
      if (ev.type === 'action' && d.step !== undefined && d.step !== null &&
          Number.isFinite(Number(d.step)) && Number(d.step) === displayedStep) {
        item.classList.add('is-current');
      }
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
        if (!Number.isFinite(capturedMs)) {
          const fallbackMs = eventTimeMs(ev, d);
          capturedMs = Number.isFinite(fallbackMs) ? fallbackMs : NaN;
        }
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
      if (ev.type === 'action') {
        const moves = normalizeMoves(d.moves);
        const hitPt = validPoint(d.hit);
        const focusPt = validPoint(d.focus);
        const landing = hitPt || focusPt || (moves.length ? { x: moves[moves.length - 1].x, y: moves[moves.length - 1].y } : null);
        let landingNo = 0;
        if (landing) {
          landingCount += 1;
          landingNo = landingCount;
          const landEl = el('div', 'trace-landing', `落点 #${landingNo} · (${Math.round(landing.x)}, ${Math.round(landing.y)})`);
          landEl.dataset.landing = String(landingNo);
          item.appendChild(landEl);
        }
        if (moves.length) {
          const det = document.createElement('details');
          det.className = 'trace-samples';
          det.dataset.step = d.step !== undefined && d.step !== null ? String(d.step) : '';
          det.dataset.sampleCount = String(moves.length);
          if (landingNo) det.dataset.landing = String(landingNo);
          const sum = document.createElement('summary');
          sum.textContent = `本步骤原始采样 ${moves.length} 点${landingNo ? ` · 落点 #${landingNo}` : ''}`;
          det.appendChild(sum);
          const list = document.createElement('ol');
          list.className = 'trace-sample-list';
          moves.forEach((m) => {
            const li = document.createElement('li');
            li.textContent = `+${m.t}ms (${Math.round(m.x)}, ${Math.round(m.y)})`;
            li.dataset.t = String(m.t);
            list.appendChild(li);
          });
          det.appendChild(list);
          item.appendChild(det);
        }
      }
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
    renderWindows();
    const closeBtn = $('#btn-trace-close');
    if (closeBtn) closeBtn.focus();
  }

  function closeTrace() {
    if (!S.traceOpen) return;
    S.traceOpen = false;
    $('#trace-drawer').hidden = true;
    $('#trace-scrim').hidden = true;
    renderWindows();
    const target = S.traceTrigger && document.contains(S.traceTrigger) ? S.traceTrigger : windowEl(S.selectedCaseId);
    if (target && typeof target.focus === 'function') target.focus();
    S.traceTrigger = null;
  }

  function swapToMain(caseId) {
    if (!S.windowOrder.includes(caseId)) return;
    if (S.windowOrder[0] === caseId) return;
    S.windowOrder = [caseId, ...S.windowOrder.filter((id) => id !== caseId)];
  }

  function selectCase(caseId) {
    if (!S.windowOrder.includes(caseId)) return;
    S.selectedCaseId = caseId;
    if (S.focusedCaseId) {
      S.focusedCaseId = caseId;
    } else {
      // User-initiated switch: one swap to the main slot, keeping timing and identity.
      swapToMain(caseId);
    }
    S.zoomedCaseId = null;
    renderAll();
  }

  function activateWindow(caseId) {
    if (!S.windowOrder.includes(caseId)) return;
    if (S.focusedCaseId) {
      selectCase(caseId);
      return;
    }
    const n = S.windowOrder.length;
    if (isMobileLayout() || n === 3) {
      selectCase(caseId);
      return;
    }
    if (n >= 4) {
      focusCase(caseId);
      return;
    }
    S.selectedCaseId = caseId;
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
    if (S.windowOrder.length) S.selectedCaseId = S.windowOrder[0];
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
      if (applyEvent(ev, { animate: true, fold: true }) !== false) recordEvent(ev);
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
      if (applyEvent(ev, { animate: false, fold: true }) !== false) recordEvent(ev);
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
    const runtimeBtn = $('#runtime-label');
    if (runtimeBtn) {
      runtimeBtn.addEventListener('click', (event) => {
        event.stopPropagation();
        const detail = $('#runtime-detail');
        if (!detail) return;
        const open = detail.hidden;
        detail.hidden = !open;
        runtimeBtn.setAttribute('aria-expanded', String(open));
      });
      document.addEventListener('click', (event) => {
        const detail = $('#runtime-detail');
        if (!detail || detail.hidden) return;
        if (event.target === runtimeBtn || detail.contains(event.target)) return;
        detail.hidden = true;
        runtimeBtn.setAttribute('aria-expanded', 'false');
      });
    }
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
    window.addEventListener('resize', () => {
      ensureWindows();
      renderAll();
    });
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
