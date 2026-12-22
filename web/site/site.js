/* TapJury 官网与启动台前端（原生 JS，无外部依赖）。
   所有 API 内容以 textContent 写入 DOM，不拼接 HTML。 */
(function () {
  "use strict";

  const $ = (selector, root) => (root || document).querySelector(selector);
  const $$ = (selector, root) => Array.from((root || document).querySelectorAll(selector));

  const API = {
    health: "/api/health",
    analyze: "/api/analyze",
    runs: "/api/runs",
    capabilities: "/api/apps/capabilities",
  };

  const state = {
    connected: false,
    health: null,
    runs: [],
    runsLoaded: false,
    replay: null,
    realRun: null,
    capabilities: null,
    capabilitiesError: null,
    analysis: null,
    baselinePlan: null,
    plan: null,
    selectedCaseIds: new Set(),
    customCases: [],
    busy: false,
    runBusy: false,
    lastAnalyzePayload: null,
  };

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
    return "请求失败（HTTP " + response.status + "）";
  }

  /* ------------------------------------------------------------------ */
  /* Health / local connection                                           */
  /* ------------------------------------------------------------------ */

  async function loadHealth() {
    const status = $("#connection-status");
    const panel = $("#connection-panel");
    if (status) {
      status.textContent = "正在检查本机执行器…";
      delete status.dataset.state;
    }
    try {
      const { response, data } = await fetchJSON(API.health);
      if (!response.ok || !data || data.ok !== true) {
        throw new Error(apiErrorDetail(data, response));
      }
      state.connected = true;
      state.health = data;
      if (status) {
        status.dataset.state = "connected";
        const version = data.version ? " · v" + data.version : "";
        status.textContent = "本机执行器已连接" + version;
      }
      if (panel) panel.hidden = true;
    } catch (err) {
      state.connected = false;
      state.health = null;
      if (status) {
        status.dataset.state = "disconnected";
        status.textContent = "本机执行器未连接";
      }
      if (panel) panel.hidden = false;
    }
  }

  /* ------------------------------------------------------------------ */
  /* Device capabilities                                                 */
  /* ------------------------------------------------------------------ */

  const CAPABILITY_LABELS = {
    desktop: "桌面 App",
    android: "Android 真机",
    ios: "iOS 真机",
  };
  const CAPABILITY_STATUS_LABELS = {
    ready: "可用",
    blocked: "阻塞 / 缺少条件",
    not_verified: "未验证",
  };

  function capabilityRow(key, info) {
    const cap = info && typeof info === "object" ? info : {};
    const rawStatus = ["ready", "blocked", "not_verified"].includes(cap.status)
      ? cap.status
      : "not_verified";
    const statusLabel = CAPABILITY_STATUS_LABELS[rawStatus] || "未验证";
    const classNames =
      rawStatus === "ready"
        ? "status-pill status-ready"
        : rawStatus === "blocked"
        ? "status-pill status-blocked"
        : "status-pill status-not-verified";
    const body = h(
      "div",
      { class: "capability-body" },
      h("h3", { text: CAPABILITY_LABELS[key] || key }),
      h("p", {
        text: cap.reason || (rawStatus === "not_verified" ? "尚无该平台实测证据，不显示为可用。" : "未提供更多说明。"),
      })
    );
    if (cap.recovery) {
      body.append(h("p", { class: "capability-meta", text: "恢复条件：" + cap.recovery }));
    }
    if (cap.via) {
      body.append(h("p", { class: "capability-meta mono", text: "通道：" + cap.via }));
    }
    return h(
      "div",
      { class: "capability-row", dataset: { capabilityKey: key, status: rawStatus } },
      body,
      h("span", { class: classNames, text: statusLabel })
    );
  }

  function renderCapabilitiesInto(container, data, error) {
    if (!container) return;
    clear(container);
    if (error) {
      container.append(
        h("p", {
          class: "error-box",
          text: "未能读取本机设备能力：" + error + "。桌面、Android、iOS 均未验证，请在本机启动 tapjury serve 后重试。",
        })
      );
    }
    ["desktop", "android", "ios"].forEach((key) => {
      const info = data && typeof data === "object" ? data[key] : null;
      container.append(capabilityRow(key, error ? { status: "not_verified", reason: "未能读取本机能力状态" } : info));
    });
  }

  async function loadCapabilities() {
    try {
      const { response, data } = await fetchJSON(API.capabilities);
      if (!response.ok || !data || typeof data !== "object") {
        throw new Error(apiErrorDetail(data, response));
      }
      state.capabilities = data;
      state.capabilitiesError = null;
    } catch (err) {
      state.capabilities = null;
      state.capabilitiesError = err instanceof Error ? err.message : String(err);
    }
    renderCapabilitiesInto($("#app-capabilities"), state.capabilities, state.capabilitiesError);
    renderCapabilitiesInto($("#capabilities-list"), state.capabilities, state.capabilitiesError);
  }

  /* ------------------------------------------------------------------ */
  /* Runs, replay and real case                                          */
  /* ------------------------------------------------------------------ */

  function productLabel(product) {
    if (!product || typeof product !== "object") return "本地产品";
    const bits = [product.name, product.version].filter(Boolean);
    return bits.join(" ") || "本地产品";
  }

  function runResultLine(run) {
    const counts = run && run.counts && typeof run.counts === "object" ? run.counts : null;
    if (!counts) return "计数记录未提供";
    const total = counts.must_total;
    if (!total) return "未选择必测任务";
    return (
      "PASS " + (counts.pass || 0) +
      " · FAIL " + (counts.fail || 0) +
      " · BLOCKED " + (counts.blocked || 0) +
      " · NOT_RUN " + (counts.not_run || 0)
    );
  }

  function newestFirst(runs) {
    return runs
      .map((run, index) => ({ run: run, index: index }))
      .sort((a, b) => {
        const ta = Date.parse((a.run && a.run.started_at) || "");
        const tb = Date.parse((b.run && b.run.started_at) || "");
        if (Number.isFinite(ta) && Number.isFinite(tb) && ta !== tb) return tb - ta;
        return a.index - b.index;
      })
      .map((entry) => entry.run);
  }

  function chooseReplayRun(runs) {
    const replay = runs.find((run) => run && run.source === "replay");
    if (replay) return replay;
    const completed = newestFirst(
      runs.filter(
        (run) =>
          run &&
          run.source !== "replay" &&
          run.status === "completed" &&
          (run.has_live || run.has_report || run.counts)
      )
    );
    return completed[0] || null;
  }

  function chooseRealRun(runs) {
    const realWithReport = newestFirst(
      runs.filter(
        (run) => run && run.source !== "replay" && run.status === "completed" && run.has_report
      )
    );
    if (realWithReport[0]) return realWithReport[0];
    const replayWithReport = newestFirst(
      runs.filter((run) => run && run.source === "replay" && run.status === "completed" && run.has_report)
    );
    if (replayWithReport[0]) return replayWithReport[0];
    const anyWithReport = newestFirst(
      runs.filter((run) => run && run.status === "completed" && run.has_report)
    );
    return anyWithReport[0] || null;
  }

  function renderReplayState() {
    const label = $("#replay-label");
    const status = $("#replay-status");
    if (!status) return;
    clear(status);
    if (state.replay) {
      if (label) label.hidden = false;
      const run = state.replay;
      const kind = run.source === "replay" ? "真实回放" : "真实回放（已结束运行）";
      status.append(
        document.createTextNode(
          "可回放：" + productLabel(run.product) + " · " + run.run_id + " · " + kind + "，非实时。"
        )
      );
    } else {
      if (label) label.hidden = true;
      status.append(document.createTextNode("暂无可回放的真实运行。"));
    }
  }

  function navigateReplay() {
    if (state.replay) {
      const runId = encodeURIComponent(state.replay.run_id);
      window.location.assign("/live/" + runId + "?replay=1");
      return;
    }
    const status = $("#replay-status");
    if (!status) return;
    clear(status);
    const reportRun = state.runs.find((run) => run && run.has_report) || null;
    status.append(
      document.createTextNode(
        "还没有可回放的真实运行记录。请先完成一次试用；回放只展示已有真实运行，不会启动新的测试。"
      )
    );
    if (reportRun) {
      status.append(document.createTextNode(" 可先查看已有报告："));
      status.append(
        h(
          "a",
          { href: "/report/" + encodeURIComponent(reportRun.run_id) },
          "查看报告 " + reportRun.run_id
        )
      );
    } else {
      status.append(document.createTextNode(" 当前也没有可打开的报告。"));
    }
  }

  function safeImage(src, alt) {
    const img = h("img", { src: src, alt: alt });
    img.addEventListener("error", () => {
      const placeholder = h("div", { class: "case-frame-placeholder", text: "证据不可用（图像无法读取）" });
      if (img.parentNode) img.parentNode.replaceChild(placeholder, img);
      img.dataset.failed = "1";
    });
    return img;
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
    return { text: left + " → " + right, context: prefix + suffix, length: left.length + right.length };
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
    for (let i = 0; i < Math.min(quotesA.length, quotesB.length); i += 1) {
      quotePairs.push([quotesA[i], quotesB[i]]);
    }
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
    if (linesA.length === 1 && linesB.length === 1) return bestContrast([[linesA[0], linesB[0]]]);
    return bestContrast([[sourceA, sourceB]]);
  }

  function findSnapshotFrames(report) {
    if (!report || !Array.isArray(report.evidence) || !Array.isArray(report.cases)) return null;
    const failedCase = report.cases.find((item) => item && item.result === "FAIL");
    if (!failedCase) return null;
    const caseEvidence = report.evidence.filter((item) => item && item.case_id === failedCase.case_id);
    const save = caseEvidence.find((item) => item.checkpoint === "save_feedback" && item.path);
    const reopen = caseEvidence.find((item) => item.checkpoint === "reopen_view" && item.path);
    if (!save || !reopen) return null;
    return {
      case: failedCase,
      save: save,
      reopen: reopen,
      diff: deriveDifference(save.summary || "", reopen.summary || ""),
    };
  }

  async function renderRealCase() {
    const container = $("#real-case-content");
    const badge = $("#real-case-badge");
    if (!container) return;
    clear(container);
    if (!state.runsLoaded) {
      container.append(h("p", { class: "muted", text: "正在读取本机真实运行记录…" }));
      if (badge) badge.textContent = "加载中";
      return;
    }
    const run = state.realRun;
    if (!run) {
      if (badge) badge.textContent = "暂无已完成运行";
      container.append(
        h("p", {
          text: "还没有已完成的真实运行。完成一次试用后，这里会出现可打开的报告与步骤快照。",
        })
      );
      const anyRun = state.runs[0];
      if (anyRun) {
        container.append(
          h(
            "p",
            {},
            "最近一次运行：",
            h("a", { href: "/live/" + encodeURIComponent(anyRun.run_id) + "?replay=1" }, anyRun.run_id),
            "（" + (anyRun.status || "未知状态") + "）"
          )
        );
      }
      return;
    }
    if (badge) badge.textContent = run.source === "replay" ? "回放" : "已完成";
    const head = h(
      "div",
      { class: "case-narrative-head" },
      h("h3", { text: productLabel(run.product) + " / " + run.run_id }),
      run.source === "replay" ? h("span", { class: "badge badge-replay", text: "回放" }) : null,
      h("a", { href: "/report/" + encodeURIComponent(run.run_id) }, "打开完整报告")
    );
    const narrative = h("div", { class: "case-narrative" }, head);
    container.append(narrative);

    let report = null;
    try {
      const { response, data } = await fetchJSON("/api/runs/" + encodeURIComponent(run.run_id) + "/report");
      if (response.ok && data && typeof data === "object") report = data;
    } catch (err) {
      report = null;
    }
    if (!report) {
      narrative.append(
        h("p", {
          class: "error-box",
          text: "暂时无法读取该运行的报告文件；仍可打开报告页查看恢复信息。",
        })
      );
      narrative.append(
        h(
          "p",
          { class: "case-actions" },
          h("a", { href: "/report/" + encodeURIComponent(run.run_id) }, "打开报告页"),
          h("a", { href: "/live/" + encodeURIComponent(run.run_id) + "?replay=1" }, "查看回放")
        )
      );
      return;
    }

    const reportHead = h(
      "div",
      { class: "case-narrative-head" },
      h("h3", { text: productLabel(report.product) + " · 真实回放 · 步骤快照" }),
      h("span", { class: "badge", text: "真实运行" }),
      h("span", { class: "badge", text: "回放" })
    );
    narrative.append(reportHead);
    const counts = report.counts || {};
    if (counts.must_total) {
      narrative.append(
        h(
          "ul",
          { class: "case-counts" },
          h("li", { text: "必测 " + counts.must_total }),
          h("li", { text: "PASS " + (counts.pass || 0) }),
          h("li", { text: "FAIL " + (counts.fail || 0) }),
          h("li", { text: "BLOCKED " + (counts.blocked || 0) }),
          h("li", { text: "NOT_RUN " + (counts.not_run || 0) })
        )
      );
    } else {
      narrative.append(h("p", { class: "muted", text: "报告未提供必测计数（原记录未提供）。" }));
    }

    const issues = Array.isArray(report.issues) ? report.issues : [];
    if (issues.length) {
      const top = issues[0];
      narrative.append(
        h(
          "p",
          {},
          h("strong", { text: "先修 " + issues.length + " 项 · " + (top.title || "") }),
          top.impact ? h("span", { text: " " + top.impact }) : null
        )
      );
    } else if ((report.counts || {}).fail === 0 && ((report.counts || {}).blocked || 0) + ((report.counts || {}).not_run || 0) > 0) {
      narrative.append(h("p", { text: "已验证的部分未发现确认缺陷；仍有未验证任务，查看报告了解缺口。" }));
    } else if ((report.counts || {}).fail === 0) {
      narrative.append(h("p", { text: "本轮未发现确认缺陷。" }));
    }

    const frames = findSnapshotFrames(report);
    if (frames) {
      const grid = h("div", { class: "case-narrative-frames" });
      const makeFrame = (item, label) => {
        const path = item.path;
        const fig = h("figure", { class: "case-frame" });
        if (path) {
          fig.append(safeImage("/runs/" + encodeURIComponent(run.run_id) + "/" + path, label + "快照"));
        } else {
          fig.append(h("div", { class: "case-frame-placeholder", text: "证据不可用" }));
        }
        const captionBits = [label, "第 " + item.step + " 步", item.id ? "证据 " + item.id : "步骤快照"];
        fig.append(h("figcaption", { text: captionBits.join(" · ") }));
        return fig;
      };
      grid.append(makeFrame(frames.save, "保存时"));
      grid.append(makeFrame(frames.reopen, "重开后"));
      narrative.append(grid);
      if (frames.diff) {
        narrative.append(h("p", { class: "mono", text: "变化：" + frames.diff }));
      }
      narrative.append(
        h("p", { class: "field-help", text: "仅有离散证据截图时展示并排关键帧（步骤快照），不拼接虚假并发画面，不补造指针坐标。" })
      );
    }
    narrative.append(
      h(
        "p",
        { class: "case-actions" },
        h("a", { class: "primary-button", href: "/report/" + encodeURIComponent(run.run_id) }, "打开完整报告"),
        h("a", { href: "/live/" + encodeURIComponent(run.run_id) + "?replay=1" }, "查看回放")
      )
    );
  }

  async function loadRuns() {
    const container = $("#real-case-content");
    if (container) {
      clear(container);
      container.append(h("p", { class: "muted", text: "正在读取本机真实运行记录…" }));
    }
    try {
      const { response, data } = await fetchJSON(API.runs);
      if (!response.ok || !data || !Array.isArray(data.runs)) {
        throw new Error(apiErrorDetail(data, response));
      }
      state.runs = data.runs.filter((item) => item && typeof item === "object");
      state.runsLoaded = true;
    } catch (err) {
      state.runs = [];
      state.runsLoaded = true;
      state.replay = null;
      state.realRun = null;
      renderReplayState();
      const badge = $("#real-case-badge");
      if (badge) badge.textContent = "运行列表不可用";
      if (container) {
        clear(container);
        container.append(
          h("p", {
            class: "error-box",
            text: "无法读取本机运行列表：" + (err instanceof Error ? err.message : String(err)) + "。请确认本机执行器已连接后重试。",
          })
        );
      }
      return;
    }
    state.replay = chooseReplayRun(state.runs);
    state.realRun = chooseRealRun(state.runs);
    renderReplayState();
    await renderRealCase();
  }

  /* ------------------------------------------------------------------ */
  /* Analyze + plan preview                                              */
  /* ------------------------------------------------------------------ */

  function setAnalyzeBusy(busy) {
    state.busy = busy;
    const start = $("#start-button");
    if (start) start.disabled = busy;
    const status = $("#analyze-status");
    if (status) status.textContent = busy ? "正在检查目标并整理计划…" : status.textContent;
  }

  function showAnalyzeError(response, data) {
    const code = response ? response.status : 0;
    const detail = response ? apiErrorDetail(data, response) : (data && data.error) || "网络请求失败，请确认本机执行器已连接";
    const box = $("#analyze-error");
    const status = $("#analyze-status");
    if (status) status.textContent = "未开始测试，已保留已填写的网址和范围，可修改后重试。";
    if (code === 503) {
      displayError(box, {
        code: "503",
        title: "模型不可用",
        detail: detail,
        hint: "请检查本机模型配置后重试；已填写的网址与范围不会丢失。",
        retry: () => analyzeCurrentInput(),
        retryId: "retry-analyze-button",
      });
    } else if (code === 403) {
      displayError(box, {
        code: "403",
        title: "目标未获授权",
        detail: detail,
        hint: "默认只允许本机回环地址。远端测试域名需在本机明确授权（--allow-remote）后再试；已保留填写内容。",
        retry: () => analyzeCurrentInput(),
        retryId: "retry-analyze-button",
      });
    } else if (code === 400 || code === 422) {
      displayError(box, {
        code: String(code),
        title: code === 422 ? "规划失败" : "检查目标失败",
        detail: detail,
        hint: "请修改网址或范围后重试；已保留填写内容。",
        retry: () => analyzeCurrentInput(),
        retryId: "retry-analyze-button",
      });
    } else if (code === 501) {
      displayError(box, {
        code: "501",
        title: "App 入口暂不可用",
        detail: detail,
        hint: "请查看平台支持中的设备条件与恢复入口。",
      });
    } else {
      displayError(box, {
        code: String(code || ""),
        title: "无法分析目标",
        detail: detail,
        hint: "请确认本机执行器已连接并检查网址后重试。",
        retry: () => analyzeCurrentInput(),
        retryId: "retry-analyze-button",
      });
    }
  }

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

  function currentAnalyzePayload() {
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
    const countSelect = $("#user-count");
    let userCount = countSelect ? parseInt(countSelect.value, 10) : 3;
    if (!Number.isFinite(userCount)) userCount = 3;
    return {
      url: checked.value,
      user_count: userCount,
      include: parseList($("#include-input") ? $("#include-input").value : ""),
      exclude: parseList($("#exclude-input") ? $("#exclude-input").value : ""),
      app: null,
    };
  }

  async function analyzeCurrentInput() {
    if (state.busy) return;
    const payload = currentAnalyzePayload();
    if (!payload) return;
    clearError($("#analyze-error"));
    state.lastAnalyzePayload = payload;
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
      const status = $("#analyze-status");
      if (status) status.textContent = "已生成计划，请核对后确认开始测试。";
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

  function updatePlanCounts() {
    const selected = selectedMustCases();
    const total = selected.must.length + selected.promoted.length + selected.custom.length;
    const baseCases = (state.baselinePlan && state.baselinePlan.cases) || [];
    const exploreCount = baseCases.filter((item) => item && item.scope !== "must").length;
    const summary = $("#plan-summary");
    if (summary) {
      const plan = state.baselinePlan || {};
      const target = plan.target || {};
      summary.textContent =
        "目标 " + (target.name || "本地产品") + " · 已选必测 " + total + " 项 · 探索 " + exploreCount + " 项 · 默认仅使用测试数据。";
    }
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
        .forEach((item) => casesEl.append(renderCaseCard(item, { scopeLabel: "新增 · " + (item.priority || "P1"), remove: true })));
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
        userSelect.append(
          h("option", { value: user.user_id, text: userLabel(user.user_id) })
        );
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
    state.runBusy = true;
    updatePlanCounts();
    const status = $("#plan-status");
    if (status) status.textContent = "正在启动本轮测试…";
    const plan = buildPlanForRun();
    try {
      const { response, data } = await fetchJSON(API.runs, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ plan: plan }),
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
      const target =
        data.live_url ||
        "/live/" + encodeURIComponent(data.run_id);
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
  /* Tabs and menus                                                      */
  /* ------------------------------------------------------------------ */

  function activateMode(mode) {
    $$(".mode-tab").forEach((tab) => {
      const active = tab.dataset.mode === mode;
      tab.setAttribute("aria-selected", active ? "true" : "false");
    });
    const urlPanel = $("#url-panel");
    const appPanel = $("#app-panel");
    if (urlPanel) urlPanel.hidden = mode !== "url";
    if (appPanel) appPanel.hidden = mode !== "app";
    if (mode === "app") loadCapabilities();
  }

  function activateHost(host) {
    $$(".host-tab").forEach((tab) => {
      const active = tab.dataset.host === host;
      tab.setAttribute("aria-selected", active ? "true" : "false");
      tab.tabIndex = active ? 0 : -1;
    });
    $$(".host-panel").forEach((panel) => {
      panel.hidden = panel.dataset.host !== host;
    });
  }

  function bindEvents() {
    const form = $("#url-form");
    if (form) {
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        analyzeCurrentInput();
      });
    }
    const retryAnalyze = $("#retry-analyze-button");
    if (retryAnalyze) retryAnalyze.addEventListener("click", analyzeCurrentInput);
    const confirm = $("#confirm-run-button");
    if (confirm) confirm.addEventListener("click", confirmRun);
    const reset = $("#plan-reset-button");
    if (reset) reset.addEventListener("click", resetPlanToBaseline);
    const addForm = $("#add-case-form");
    if (addForm) addForm.addEventListener("submit", addCustomCase);
    const replay = $("#replay-button");
    if (replay) replay.addEventListener("click", navigateReplay);
    const retryHealth = $("#retry-health-button");
    if (retryHealth) retryHealth.addEventListener("click", loadHealth);
    const checkEnv = $("#check-environment-button");
    if (checkEnv) {
      checkEnv.addEventListener("click", async () => {
        await loadHealth();
        await loadCapabilities();
        const panel = $("#platform-support");
        if (panel) panel.scrollIntoView({ block: "start" });
        if (!state.connected) {
          const help = $("#connection-panel");
          if (help) help.scrollIntoView({ block: "center" });
        }
      });
    }
    const appCheck = $("#app-check-button");
    if (appCheck) {
      appCheck.addEventListener("click", async () => {
        await loadHealth();
        await loadCapabilities();
      });
    }
    $$(".mode-tab").forEach((tab) => {
      tab.addEventListener("click", () => activateMode(tab.dataset.mode));
    });
    $$(".host-tab").forEach((tab) => {
      tab.addEventListener("click", () => activateHost(tab.dataset.host));
      tab.addEventListener("keydown", (event) => {
        if (!["ArrowRight", "ArrowLeft"].includes(event.key)) return;
        const tabs = $$(".host-tab");
        const index = tabs.indexOf(tab);
        const next = event.key === "ArrowRight"
          ? tabs[(index + 1) % tabs.length]
          : tabs[(index - 1 + tabs.length) % tabs.length];
        if (next) {
          next.focus();
          activateHost(next.dataset.host);
        }
      });
    });
    const menuButton = $("#mobile-menu-button");
    const nav = $("#site-nav");
    if (menuButton && nav) {
      menuButton.addEventListener("click", () => {
        const open = !nav.classList.contains("open");
        nav.classList.toggle("open", open);
        menuButton.setAttribute("aria-expanded", open ? "true" : "false");
      });
      $$("a", nav).forEach((link) => {
        link.addEventListener("click", () => {
          nav.classList.remove("open");
          menuButton.setAttribute("aria-expanded", "false");
        });
      });
      document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && nav.classList.contains("open")) {
          nav.classList.remove("open");
          menuButton.setAttribute("aria-expanded", "false");
          menuButton.focus();
        }
      });
    }
  }

  function init() {
    bindEvents();
    activateMode("url");
    activateHost("codex");
    loadHealth();
    loadCapabilities();
    loadRuns();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
